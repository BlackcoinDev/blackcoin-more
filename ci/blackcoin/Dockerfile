# Blackcoin More CI Docker image (Debian 12 / bookworm, Python 3.11)
#
# Supports seven modes via ci/blackcoin/run-tests.sh:
#   - native       (system libs, WITH_BDB=OFF, SQLite, unit + functional + install + check-security)
#   - no-wallet    (system libs, ENABLE_WALLET=OFF compile check)
#   - gui          (system libs + Qt5, WITH_BDB=OFF, SQLite, blackmore-qt + test_blackmore-qt)
#   - depends-bdb  (depends/ with BDB 6.2.38, unit + full 33/43 functional + wallet_migration + check-security)
#   - fuzz         (Clang 16 + libFuzzer + ASan/UBSan smoke run over core fuzz targets)
#   - asan-ubsan   (Clang 16 + ASan/LSan/UBSan + integer + float-divide-by-zero + ARENA_DEBUG + DEBUG_LOCKORDER, unit + 33 SQLite functional)
#   - tsan         (Clang 16 + ThreadSanitizer + DEBUG_LOCKORDER over unit + 33 SQLite functional tests; requires host vm.mmap_rnd_bits=28)
#
# Local usage:
#   docker build -t blackmore-ci -f ci/blackcoin/Dockerfile ci/blackcoin
#   docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD:/src" -w /src blackmore-ci ./ci/blackcoin/run-tests.sh native
#   docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD:/src" -w /src blackmore-ci ./ci/blackcoin/run-tests.sh no-wallet
#   docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD:/src" -w /src blackmore-ci ./ci/blackcoin/run-tests.sh gui
#   docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD:/src" -w /src blackmore-ci ./ci/blackcoin/run-tests.sh depends-bdb
#   docker run --rm --cap-add=SYS_PTRACE -e HOME=/tmp -v "$PWD:/src:ro" -w /src blackmore-ci ./ci/blackcoin/run-tests.sh fuzz
#   docker run --rm --cap-add=SYS_PTRACE -e HOME=/tmp -v "$PWD:/src:ro" -w /src blackmore-ci ./ci/blackcoin/run-tests.sh asan-ubsan
#   sudo sysctl -w vm.mmap_rnd_bits=28 && docker run --rm --cap-add=SYS_PTRACE -e HOME=/tmp -v "$PWD:/src:ro" -w /src blackmore-ci ./ci/blackcoin/run-tests.sh tsan

FROM debian:12-slim

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    CI_PYTHON=/opt/ci-venv/bin/python

RUN apt-get update && apt-get install -y --no-install-recommends \
    bison \
    bsdextrautils \
    build-essential \
    ca-certificates \
    ccache \
    clang-16 \
    cmake \
    curl \
    file \
    git \
    libboost-dev \
    libclang-rt-16-dev \
    libevent-dev \
    libqrencode-dev \
    libsqlite3-dev \
    libzmq3-dev \
    llvm-16 \
    ninja-build \
    patch \
    pkgconf \
    python3 \
    python3-pip \
    python3-venv \
    qtbase5-dev \
    qttools5-dev \
    qttools5-dev-tools \
    xz-utils \
    && rm -rf /var/lib/apt/lists/*

# Pin lief==0.13.2 in a dedicated Python 3.11 venv (prebuilt cp311 wheels exist
# for both x86_64 and aarch64) so contrib/devtools/security-check.py matches
# upstream expectations without system-package conflicts.
RUN python3 -m venv /opt/ci-venv \
    && /opt/ci-venv/bin/pip install --no-cache-dir lief==0.13.2 \
    && /opt/ci-venv/bin/python -c "import lief; assert lief.__version__.startswith('0.13.2'), lief.__version__" \
    && chmod -R a+rX /opt/ci-venv

WORKDIR /src
