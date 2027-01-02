#!/usr/bin/env bash
# Shared Blackcoin More CI test runner (used by GitHub Actions and local Docker runs).
#
# Usage:
#   ./ci/blackcoin/run-tests.sh <native|macos-native|no-wallet|kernel|gui|depends-bdb|fuzz|asan-ubsan|tsan>
#
# Optional environment variables:
#   JOBS              Parallelism (default: nproc / hw.ncpu)
#   BUILD_DIR         Out-of-source CMake build dir (default: /tmp/blackmore-ci-<mode>)
#   CI_PYTHON         Python interpreter with lief installed (default: /opt/ci-venv/bin/python)
#   CMAKE_PREFIX_PATH Extra CMake prefix path (e.g., Homebrew qt@5 on macOS)
#   HOST              depends/ host triplet override for depends-bdb (default: ./depends/config.guess)
#   FUZZ_SECONDS      Seconds per fuzz target in fuzz mode (default: 10)

export LC_ALL=C.UTF-8

set -euo pipefail

MODE="${1:-}"
if [ -z "$MODE" ]; then
  echo "Usage: $0 <native|macos-native|no-wallet|kernel|gui|depends-bdb|fuzz|asan-ubsan|tsan>" >&2
  exit 2
fi

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO_ROOT"

JOBS="${JOBS:-$(nproc 2>/dev/null || sysctl -n hw.ncpu)}"
BUILD_DIR="${BUILD_DIR:-/tmp/blackmore-ci-${MODE}}"
CI_PYTHON="${CI_PYTHON:-/opt/ci-venv/bin/python}"
FUZZ_SECONDS="${FUZZ_SECONDS:-10}"
if ! [[ "$FUZZ_SECONDS" =~ ^[1-9][0-9]*$ ]]; then
  echo "ERROR: FUZZ_SECONDS must be a positive integer, got: ${FUZZ_SECONDS}" >&2
  exit 2
fi

if [ ! -x "$CI_PYTHON" ]; then
  echo "ERROR: CI_PYTHON not executable: $CI_PYTHON" >&2
  exit 1
fi

ARCH="$(uname -m)"
SSE2_OPT="-DENABLE_SSE2=OFF"
if [ "$ARCH" = "x86_64" ] || [ "$ARCH" = "amd64" ]; then
  SSE2_OPT="-DENABLE_SSE2=ON"
fi

# 41 verified Blackcoin core C++ unit-test suites (43 with UNIT_SUITES_BDB).
UNIT_SUITES=(
  amount_tests
  minfee_tests
  pow_tests
  validation_tests
  validation_block_tests
  validation_chainstate_tests
  validation_chainstatemanager_tests
  transaction_tests
  miner_tests
  pos_tests
  scrypt_tests
  v2_transaction_tests
  key_io_tests
  descriptor_tests
  coinstatsindex_tests
  policy_fee_tests
  mempool_tests
  wallet_tests
  spend_tests
  txvalidationcache_tests
  walletload_tests
  txdownload_tests
  txpackage_tests
  txrequest_tests
  bip324_tests
  coins_tests
  blockencodings_tests
  blockmanager_tests
  bloom_tests
  peerman_tests
  versionbits_tests
  script_tests
  coinselector_tests
  compress_tests
  blockfilter_tests
  hash_tests
  headers_sync_chainwork_tests
  key_tests
  rpc_tests
  script_standard_tests
  sighash_tests
)
UNIT_SUITES_BDB=(
  db_tests
  walletdb_tests
)

# 40 verified SQLite / descriptor / non-BDB functional tests (zero skipped with WITH_BDB=OFF).
FUNCTIONAL_TESTS_SQLITE=(
  "feature_block.py"
  "feature_coinstatsindex.py"
  "feature_nulldummy.py"
  "feature_segwit.py --descriptors --v1transport"
  "feature_segwit.py --descriptors --v2transport"
  "feature_taproot.py"
  "feature_taproot_activation.py"
  "feature_utxo_set_hash.py"
  "mining_basic.py"
  "p2p_addr_relay.py"
  "p2p_feefilter.py"
  "p2p_ibd_txrelay.py"
  "p2p_orphan_parent_confirmed.py"
  "p2p_package_reconsiderable.py"
  "p2p_invalid_block.py --v1transport"
  "p2p_invalid_block.py --v2transport"
  "rpc_blockchain.py --v1transport"
  "rpc_blockchain.py --v2transport"
  "rpc_createmultisig.py"
  "rpc_psbt.py --descriptors"
  "rpc_signrawtransactionwithkey.py"
  "tool_utxo_to_sqlite.py"
  "wallet_avoidreuse.py --descriptors"
  "wallet_backup.py --descriptors"
  "wallet_notify_escape.py"
  "wallet_restore_cleanup.py"
  "wallet_migrate_bdb_ro.py"
  "wallet_create_tx.py --descriptors"
  "wallet_descriptor.py --descriptors"
  "wallet_listreceivedby.py --descriptors"
  "wallet_sendall.py --descriptors"
  "wallet_sendmany.py --descriptors"
  "wallet_simulaterawtx.py --descriptors"
  "wallet_signrawtransactionwithwallet.py --descriptors"
  "wallet_taproot.py --descriptors"
  "rpc_net.py --v1transport"
  "rpc_net.py --v2transport"
  "rpc_orphans.py"
  "rpc_getdescriptoractivity.py"
  "p2p_seednode.py"
)

# 12 additional legacy-wallet / BDB 6.2 -> SQLite migration functional tests (52 total with WITH_BDB=ON).
FUNCTIONAL_TESTS_BDB=(
  "feature_segwit.py --legacy-wallet"
  "rpc_psbt.py --legacy-wallet"
  "rpc_rawtransaction.py --legacy-wallet"
  "wallet_avoidreuse.py --legacy-wallet"
  "wallet_backup.py --legacy-wallet"
  "wallet_create_tx.py --legacy-wallet"
  "wallet_legacy_v26_fixture.py"
  "wallet_migration.py"
  "wallet_sendall.py --legacy-wallet"
  "wallet_sendmany.py --legacy-wallet"
  "wallet_simulaterawtx.py --legacy-wallet"
  "wallet_signrawtransactionwithwallet.py --legacy-wallet"
)

# Note: tsan now runs all FUNCTIONAL_TESTS_SQLITE tests.

setup_sanitizer_env() {
  SYMBOLIZER="${LLVM_SYMBOLIZER_PATH:-$(command -v llvm-symbolizer-16 || command -v llvm-symbolizer || true)}"
  UBSAN_OPTS="suppressions=${REPO_ROOT}/test/sanitizer_suppressions/ubsan:print_stacktrace=1:halt_on_error=1:report_error_type=1"
  ASAN_OPTS="detect_leaks=1:detect_stack_use_after_return=1:check_initialization_order=1:strict_init_order=1"
  LSAN_OPTS="suppressions=${REPO_ROOT}/test/sanitizer_suppressions/lsan"
  TSAN_OPTS="suppressions=${REPO_ROOT}/test/sanitizer_suppressions/tsan:halt_on_error=1:second_deadlock_stack=1:history_size=7:detect_deadlocks=1"
  SYMBOLIZER_ENV=()
  if [ -n "$SYMBOLIZER" ]; then
    echo "==> Using LLVM symbolizer: ${SYMBOLIZER}"
    SYMBOLIZER_ENV=(
      "UBSAN_SYMBOLIZER_PATH=${SYMBOLIZER}"
      "ASAN_SYMBOLIZER_PATH=${SYMBOLIZER}"
      "MSAN_SYMBOLIZER_PATH=${SYMBOLIZER}"
      "TSAN_SYMBOLIZER_PATH=${SYMBOLIZER}"
    )
  else
    echo "WARNING: llvm-symbolizer not found; sanitizer stack traces will be unsymbolized" >&2
  fi
}

# 19 high-value Blackcoin fuzz targets.
FUZZ_TARGETS=(
  block
  block_header
  pow
  transaction
  primitives_transaction
  script
  script_interpreter
  sighash_cache
  txdownloadman
  process_message
  p2p_handshake
  p2p_headers_presync
  psbt
  descriptor_parse
  key_io
  fees
  fee_rate
  integer
  coins_view
)

run_unit_tests() {
  local extra_suites=("$@")
  local suites=("${UNIT_SUITES[@]}" ${extra_suites[@]+"${extra_suites[@]}"})
  local suites_csv
  suites_csv="$(IFS=,; echo "${suites[*]}")"
  echo "==> Running ${#suites[@]} core C++ unit test suites"
  "${BUILD_DIR}/bin/test_blackmore" --run_test="${suites_csv}"
}

verify_install() {
  local prefix="/tmp/blackmore-install-check-${MODE}"
  rm -rf "$prefix"
  echo "==> Verifying cmake --install into ${prefix}"
  cmake --install "$BUILD_DIR" --prefix "$prefix"

  for bin in blackmored blackmore-cli blackmore-tx blackmore-util blackmore-wallet; do
    if [ ! -x "${prefix}/bin/${bin}" ]; then
      echo "ERROR: missing installed executable ${prefix}/bin/${bin}" >&2
      exit 1
    fi
    if [ ! -f "${prefix}/share/man/man1/${bin}.1" ]; then
      echo "ERROR: missing installed manpage ${prefix}/share/man/man1/${bin}.1" >&2
      exit 1
    fi
  done
  echo "==> Verified all installed binaries and manpages"
  rm -rf "$prefix"
}

case "$MODE" in
  native)
    echo "==> [native] arch=${ARCH} jobs=${JOBS} build_dir=${BUILD_DIR} ${SSE2_OPT}"
    cmake -S . -B "$BUILD_DIR" -G Ninja \
      -DCMAKE_BUILD_TYPE=RelWithDebInfo \
      -DWITH_BDB=OFF \
      -DWITH_SQLITE=ON \
      -DWITH_ZMQ=ON \
      -DBUILD_GUI=OFF \
      -DBUILD_TESTS=ON \
      -DBUILD_BENCH=OFF \
      -DBUILD_FUZZ_BINARY=OFF \
      -DENABLE_HARDENING=ON \
      -DWITH_CCACHE=ON \
      -DPython3_EXECUTABLE="$CI_PYTHON" \
      "$SSE2_OPT"

    cmake --build "$BUILD_DIR" -j "$JOBS"
    run_unit_tests

    # When libevent is dynamically linked from Debian, the thin blackmore-cli
    # binary does not import any *_chk symbol directly (libevent's own fortified
    # calls stay inside libevent.so), so security-check.py flags FORTIFY on it.
    # The full 6-binary check-security target (including blackmore-cli) runs in
    # depends-bdb, where libevent is statically linked like release/Guix builds.
    echo "==> Running binary security checks (native; blackmore-cli checked in depends-bdb)"
    "$CI_PYTHON" "${REPO_ROOT}/contrib/devtools/security-check.py" \
      "${BUILD_DIR}/bin/blackmored" \
      "${BUILD_DIR}/bin/blackmore-tx" \
      "${BUILD_DIR}/bin/blackmore-util" \
      "${BUILD_DIR}/bin/blackmore-wallet" \
      "${BUILD_DIR}/bin/test_blackmore"

    verify_install

    echo "==> Running ${#FUNCTIONAL_TESTS_SQLITE[@]} SQLite/descriptor functional tests"
    "$CI_PYTHON" "${BUILD_DIR}/test/functional/test_runner.py" \
      -j "$JOBS" \
      --tmpdirprefix "/tmp/blackmore-func-native" \
      --failfast \
      --combinedlogslen=4000 \
      "${FUNCTIONAL_TESTS_SQLITE[@]}"
    ;;

  macos-native)
    echo "==> [macos-native] arch=${ARCH} jobs=${JOBS} build_dir=${BUILD_DIR} ${SSE2_OPT}"
    CMAKE_EXTRA=()
    if [ -n "${CMAKE_PREFIX_PATH:-}" ]; then
      CMAKE_EXTRA+=("-DCMAKE_PREFIX_PATH=${CMAKE_PREFIX_PATH}")
    fi
    cmake -S . -B "$BUILD_DIR" -G Ninja \
      -DCMAKE_BUILD_TYPE=RelWithDebInfo \
      -DWITH_BDB=OFF \
      -DWITH_SQLITE=ON \
      -DWITH_ZMQ=ON \
      -DBUILD_GUI=ON \
      -DBUILD_GUI_TESTS=ON \
      -DBUILD_TESTS=ON \
      -DBUILD_BENCH=OFF \
      -DBUILD_FUZZ_BINARY=OFF \
      -DENABLE_HARDENING=ON \
      -DWITH_CCACHE=ON \
      -DPython3_EXECUTABLE="$CI_PYTHON" \
      -DENABLE_SSE2=OFF \
      ${CMAKE_EXTRA[@]+"${CMAKE_EXTRA[@]}"}

    cmake --build "$BUILD_DIR" -j "$JOBS"
    run_unit_tests

    echo "==> Running Qt GUI unit tests on Cocoa (test_blackmore-qt)"
    QT_QPA_PLATFORM=cocoa "${BUILD_DIR}/bin/test_blackmore-qt"

    echo "==> Running macOS binary security checks (security-check.py)"
    "$CI_PYTHON" "${REPO_ROOT}/contrib/devtools/security-check.py" \
      "${BUILD_DIR}/bin/blackmored" \
      "${BUILD_DIR}/bin/blackmore-cli" \
      "${BUILD_DIR}/bin/blackmore-tx" \
      "${BUILD_DIR}/bin/blackmore-util" \
      "${BUILD_DIR}/bin/blackmore-wallet" \
      "${BUILD_DIR}/bin/blackmore-qt" \
      "${BUILD_DIR}/bin/test_blackmore" \
      "${BUILD_DIR}/bin/test_blackmore-qt"

    verify_install

    echo "==> Running ${#FUNCTIONAL_TESTS_SQLITE[@]} SQLite/descriptor functional tests"
    "$CI_PYTHON" "${BUILD_DIR}/test/functional/test_runner.py" \
      -j "$JOBS" \
      --tmpdirprefix "/tmp/blackmore-func-macos-native" \
      --failfast \
      --combinedlogslen=4000 \
      "${FUNCTIONAL_TESTS_SQLITE[@]}"
    ;;

  depends-bdb)
    HOST="${HOST:-$(./depends/config.guess)}"
    echo "==> [depends-bdb] host=${HOST} arch=${ARCH} jobs=${JOBS} build_dir=${BUILD_DIR} ${SSE2_OPT}"
    make -j "$JOBS" -C depends HOST="$HOST" NO_QT=1

    cmake -S . -B "$BUILD_DIR" -G Ninja \
      --toolchain "$PWD/depends/${HOST}/toolchain.cmake" \
      -DWITH_BDB=ON \
      -DWITH_SQLITE=ON \
      -DBUILD_GUI=OFF \
      -DBUILD_TESTS=ON \
      -DBUILD_BENCH=OFF \
      -DBUILD_FUZZ_BINARY=OFF \
      -DENABLE_HARDENING=ON \
      -DREDUCE_EXPORTS=ON \
      -DWITH_CCACHE=ON \
      -DPython3_EXECUTABLE="$CI_PYTHON" \
      "$SSE2_OPT"

    cmake --build "$BUILD_DIR" -j "$JOBS"
    run_unit_tests "${UNIT_SUITES_BDB[@]}"

    echo "==> Running binary security checks (check-security)"
    cmake --build "$BUILD_DIR" -j 1 --target check-security

    ALL_FUNC_TESTS=("${FUNCTIONAL_TESTS_SQLITE[@]}" "${FUNCTIONAL_TESTS_BDB[@]}")
    echo "==> Running all ${#ALL_FUNC_TESTS[@]} functional tests (including BDB 6.2 -> SQLite migration)"
    "$CI_PYTHON" "${BUILD_DIR}/test/functional/test_runner.py" \
      -j "$JOBS" \
      --tmpdirprefix "/tmp/blackmore-func-bdb" \
      --failfast \
      --combinedlogslen=4000 \
      "${ALL_FUNC_TESTS[@]}"
    ;;

  fuzz)
    echo "==> [fuzz] arch=${ARCH} jobs=${JOBS} build_dir=${BUILD_DIR} ${SSE2_OPT} seconds_per_target=${FUZZ_SECONDS}"
    cmake -S . -B "$BUILD_DIR" -G Ninja \
      -DCMAKE_C_COMPILER=clang-16 \
      -DCMAKE_CXX_COMPILER=clang++-16 \
      -DBUILD_FOR_FUZZING=ON \
      -DSANITIZERS=fuzzer,address,undefined \
      -DWITH_BDB=OFF \
      -DWITH_SQLITE=ON \
      -DWITH_CCACHE=ON \
      -DPython3_EXECUTABLE="$CI_PYTHON" \
      "$SSE2_OPT"

    cmake --build "$BUILD_DIR" -j "$JOBS" --target fuzz

    setup_sanitizer_env

    CORPUS_ROOT="${BUILD_DIR}/fuzz-corpus"
    for target in "${FUZZ_TARGETS[@]}"; do
      corpus_dir="${CORPUS_ROOT}/${target}"
      mkdir -p "$corpus_dir"
      echo "==> Fuzzing target: ${target} (${FUZZ_SECONDS}s)"
      env \
        "FUZZ=${target}" \
        "UBSAN_OPTIONS=${UBSAN_OPTS}" \
        "ASAN_OPTIONS=${ASAN_OPTS}" \
        "LSAN_OPTIONS=${LSAN_OPTS}" \
        ${SYMBOLIZER_ENV[@]+"${SYMBOLIZER_ENV[@]}"} \
        "${BUILD_DIR}/bin/fuzz" -max_total_time="$FUZZ_SECONDS" -print_final_stats=1 "$corpus_dir"
    done
    ;;

  no-wallet)
    echo "==> [no-wallet] arch=${ARCH} jobs=${JOBS} build_dir=${BUILD_DIR} ${SSE2_OPT}"
    cmake -S . -B "$BUILD_DIR" -G Ninja \
      -DCMAKE_BUILD_TYPE=RelWithDebInfo \
      -DENABLE_WALLET=OFF \
      -DWITH_BDB=OFF \
      -DWITH_SQLITE=OFF \
      -DWITH_ZMQ=OFF \
      -DBUILD_GUI=OFF \
      -DBUILD_TESTS=ON \
      -DBUILD_BENCH=OFF \
      -DBUILD_FUZZ_BINARY=OFF \
      -DENABLE_HARDENING=ON \
      -DWITH_CCACHE=ON \
      -DPython3_EXECUTABLE="$CI_PYTHON" \
      "$SSE2_OPT"

    cmake --build "$BUILD_DIR" -j "$JOBS"
    ;;

  kernel)
    echo "==> [kernel] arch=${ARCH} jobs=${JOBS} build_dir=${BUILD_DIR} ${SSE2_OPT}"
    cmake -S . -B "${BUILD_DIR}-shared" -G Ninja \
      -DCMAKE_BUILD_TYPE=RelWithDebInfo \
      -DBUILD_SHARED_LIBS=ON \
      -DBUILD_KERNEL_LIB=ON \
      -DBUILD_UTIL_CHAINSTATE=ON \
      -DBUILD_DAEMON=OFF \
      -DBUILD_CLI=OFF \
      -DBUILD_TX=OFF \
      -DBUILD_UTIL=OFF \
      -DBUILD_WALLET_TOOL=OFF \
      -DENABLE_WALLET=OFF \
      -DWITH_BDB=OFF \
      -DWITH_SQLITE=OFF \
      -DWITH_ZMQ=OFF \
      -DBUILD_GUI=OFF \
      -DBUILD_TESTS=OFF \
      -DBUILD_BENCH=OFF \
      -DBUILD_FUZZ_BINARY=OFF \
      -DCMAKE_SHARED_LINKER_FLAGS="-Wl,--no-undefined" \
      -DWITH_CCACHE=ON \
      -DPython3_EXECUTABLE="$CI_PYTHON" \
      "$SSE2_OPT"
    cmake --build "${BUILD_DIR}-shared" -j "$JOBS" --target bitcoinkernel blackmore-chainstate

    cmake -S . -B "${BUILD_DIR}-static" -G Ninja \
      -DCMAKE_BUILD_TYPE=RelWithDebInfo \
      -DBUILD_SHARED_LIBS=OFF \
      -DBUILD_KERNEL_LIB=ON \
      -DBUILD_UTIL_CHAINSTATE=ON \
      -DBUILD_DAEMON=OFF \
      -DBUILD_CLI=OFF \
      -DBUILD_TX=OFF \
      -DBUILD_UTIL=OFF \
      -DBUILD_WALLET_TOOL=OFF \
      -DENABLE_WALLET=OFF \
      -DWITH_BDB=OFF \
      -DWITH_SQLITE=OFF \
      -DWITH_ZMQ=OFF \
      -DBUILD_GUI=OFF \
      -DBUILD_TESTS=OFF \
      -DBUILD_BENCH=OFF \
      -DBUILD_FUZZ_BINARY=OFF \
      -DWITH_CCACHE=ON \
      -DPython3_EXECUTABLE="$CI_PYTHON" \
      "$SSE2_OPT"
    cmake --build "${BUILD_DIR}-static" -j "$JOBS" --target bitcoinkernel blackmore-chainstate
    ;;

  gui)
    echo "==> [gui] arch=${ARCH} jobs=${JOBS} build_dir=${BUILD_DIR} ${SSE2_OPT}"
    cmake -S . -B "$BUILD_DIR" -G Ninja \
      -DCMAKE_BUILD_TYPE=RelWithDebInfo \
      -DWITH_BDB=OFF \
      -DWITH_SQLITE=ON \
      -DWITH_ZMQ=OFF \
      -DWITH_DBUS=OFF \
      -DWITH_QRENCODE=ON \
      -DBUILD_GUI=ON \
      -DBUILD_GUI_TESTS=ON \
      -DBUILD_TESTS=ON \
      -DBUILD_BENCH=OFF \
      -DBUILD_FUZZ_BINARY=OFF \
      -DENABLE_HARDENING=ON \
      -DWITH_CCACHE=ON \
      -DPython3_EXECUTABLE="$CI_PYTHON" \
      "$SSE2_OPT"

    cmake --build "$BUILD_DIR" -j "$JOBS" --target blackmore-qt test_blackmore-qt
    echo "==> Running Qt GUI unit tests (test_blackmore-qt)"
    QT_QPA_PLATFORM=offscreen "${BUILD_DIR}/bin/test_blackmore-qt"
    ;;

  asan-ubsan)
    echo "==> [asan-ubsan] arch=${ARCH} jobs=${JOBS} build_dir=${BUILD_DIR} ${SSE2_OPT}"
    cmake -S . -B "$BUILD_DIR" -G Ninja \
      -DCMAKE_BUILD_TYPE=RelWithDebInfo \
      -DCMAKE_C_COMPILER=clang-16 \
      -DCMAKE_CXX_COMPILER=clang++-16 \
      -DCMAKE_C_FLAGS="-ftrivial-auto-var-init=pattern" \
      -DCMAKE_CXX_FLAGS="-ftrivial-auto-var-init=pattern" \
      -DSANITIZERS=address,undefined,integer,float-divide-by-zero \
      -DAPPEND_CPPFLAGS="-DARENA_DEBUG -DDEBUG_LOCKORDER" \
      -DENABLE_WALLET=ON \
      -DWITH_BDB=OFF \
      -DWITH_SQLITE=ON \
      -DWITH_ZMQ=OFF \
      -DBUILD_GUI=OFF \
      -DBUILD_TESTS=ON \
      -DBUILD_BENCH=OFF \
      -DBUILD_FUZZ_BINARY=OFF \
      -DENABLE_HARDENING=ON \
      -DWITH_CCACHE=ON \
      -DPython3_EXECUTABLE="$CI_PYTHON" \
      "$SSE2_OPT"

    cmake --build "$BUILD_DIR" -j "$JOBS"
    setup_sanitizer_env

    export UBSAN_OPTIONS="${UBSAN_OPTS}"
    export ASAN_OPTIONS="${ASAN_OPTS}"
    export LSAN_OPTIONS="${LSAN_OPTS}"
    if [ -n "$SYMBOLIZER" ]; then
      export UBSAN_SYMBOLIZER_PATH="${SYMBOLIZER}"
      export ASAN_SYMBOLIZER_PATH="${SYMBOLIZER}"
      export MSAN_SYMBOLIZER_PATH="${SYMBOLIZER}"
    fi

    run_unit_tests

    echo "==> Running ${#FUNCTIONAL_TESTS_SQLITE[@]} SQLite functional tests under ASan/LSan/UBSan"
    "$CI_PYTHON" "${BUILD_DIR}/test/functional/test_runner.py" \
      -j "$JOBS" \
      --timeout-factor=4 \
      --tmpdirprefix "/tmp/blackmore-func-asan" \
      --failfast \
      --combinedlogslen=4000 \
      "${FUNCTIONAL_TESTS_SQLITE[@]}"
    ;;

  tsan)
    echo "==> [tsan] arch=${ARCH} jobs=${JOBS} build_dir=${BUILD_DIR} ${SSE2_OPT}"
    cmake -S . -B "$BUILD_DIR" -G Ninja \
      -DCMAKE_BUILD_TYPE=RelWithDebInfo \
      -DCMAKE_C_COMPILER=clang-16 \
      -DCMAKE_CXX_COMPILER=clang++-16 \
      -DSANITIZERS=thread \
      -DAPPEND_CPPFLAGS=-DDEBUG_LOCKORDER \
      -DENABLE_WALLET=ON \
      -DWITH_BDB=OFF \
      -DWITH_SQLITE=ON \
      -DWITH_ZMQ=OFF \
      -DBUILD_GUI=OFF \
      -DBUILD_TESTS=ON \
      -DBUILD_BENCH=OFF \
      -DBUILD_FUZZ_BINARY=OFF \
      -DENABLE_HARDENING=ON \
      -DWITH_CCACHE=ON \
      -DPython3_EXECUTABLE="$CI_PYTHON" \
      "$SSE2_OPT"

    cmake --build "$BUILD_DIR" -j "$JOBS"
    setup_sanitizer_env

    export TSAN_OPTIONS="${TSAN_OPTS}"
    if [ -n "$SYMBOLIZER" ]; then
      export TSAN_SYMBOLIZER_PATH="${SYMBOLIZER}"
    fi

    # Host kernel parameter vm.mmap_rnd_bits=28 (set on the CI runner before
    # launching Docker) avoids Clang 16 TSan "unexpected memory mapping" aborts
    # without needing seccomp=unconfined or setarch -R.
    suites_csv="$(IFS=,; echo "${UNIT_SUITES[*]}")"
    echo "==> Running ${#UNIT_SUITES[@]} core C++ unit test suites under TSan"
    "${BUILD_DIR}/bin/test_blackmore" --run_test="${suites_csv}"

    echo "==> Running ${#FUNCTIONAL_TESTS_SQLITE[@]} SQLite functional tests under TSan"
    "$CI_PYTHON" "${BUILD_DIR}/test/functional/test_runner.py" \
      -j "$JOBS" \
      --timeout-factor=6 \
      --tmpdirprefix "/tmp/blackmore-func-tsan" \
      --failfast \
      --combinedlogslen=4000 \
      "${FUNCTIONAL_TESTS_SQLITE[@]}"
    ;;

  *)
    echo "ERROR: Unknown mode '${MODE}'. Expected: native | macos-native | no-wallet | kernel | gui | depends-bdb | fuzz | asan-ubsan | tsan" >&2
    exit 2
    ;;
esac

if command -v ccache >/dev/null 2>&1; then
  ccache -s || true
fi
