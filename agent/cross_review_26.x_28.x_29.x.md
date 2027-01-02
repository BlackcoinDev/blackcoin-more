# Cross-version review: 26.2.2 / 28.4.3 / 29.5.0

The initial audit was read-only against `v26.2.2`, `v28.4.2`, and `v29.x-dev` (`0f6742ba4c`). Both `v29.x-dev` (`651b1b96d7` + test/CI wrap-up) and `v28.x-dev` (`d3ba903774` + test wrap-up) now include all 2027-01-02 fixes, audit Batches 1 & 2, `BaseIndex::Rewind(nullptr)` crash fix, surgical `v30–v32` safety Batches 1 & 2 (`54955da7eb`/`b77cffcd35` on `v29`; `34d140319a`/`d3ba903774` on `v28`), full functional/BDB-fixture/RO-parser test coverage, and `agent/plan_30x_32x_upgrade.md`. **Neither release branch (`origin/29.x` `ab3b6063d0`, `blackcoindev/28.x` `705fd75755`) is synced yet**, and tags `v29.5.0` / `v28.4.3` remain **on hold** pending live testnet/mainnet checks (especially `v28.x-dev`) and final review. **`26.2.3` is deferred** (see §5 EOL triage — no confirmed consensus-split, inflation, or unauthenticated remote-exploit bugs remain in `26.2.2`).

| Version | Ref | Commit |
|---|---|---|
| 26.2.2 | tag `v26.2.2` / `origin/26.x` | `6a6ae993ef` (`26.2.3` deferred — see §5 EOL triage) |
| 28.4.2 (baseline) | tag `v28.4.2` | `307c844edf` (historical baseline) |
| 28.4.3 pre-release base | `origin/28.x` prior tip | `f7664c98ba` (11 commits ahead of `v28.4.2`) |
| `v28.x-dev` current HEAD | `blackcoindev/v28.x-dev` | `d3ba903774` (through surgical `v30–v32` Batch 1 `34d140319a` + Batch 2 `d3ba903774`; **67 commits / 84 `src/`+`test/` files ahead of `28.x`**; **not yet synced to `28.x`**) |
| 28 release branch | `blackcoindev/28.x` | `705fd75755` (`src/` & `test/` differ from `v28.x-dev` by **84 files, 2032 insertions / 690 deletions** at `d3ba903774`; **unsynced**, tag `v28.4.3` **on hold**) |
| 29.5.0 candidate (audit baseline) | `v29.x-dev` | `0f6742ba4c` |
| `v29.x-dev` current HEAD | `origin/v29.x-dev` | `651b1b96d7` (**45 commits ahead of `origin/29.x`** through Batch 1 `54955da7eb` + Batch 2 `b77cffcd35` + docs `651b1b96d7`; CI **41/43** unit, **40/12/52** functional, **19** fuzz targets; **not yet synced to `29.x`**) |
| `v29.x-dev-latest` tag | tag `v29.x-dev-latest` | `db915c446a` (not the current HEAD; predates `eec114d2f1..651b1b96d7`) |
| 29 release branch | `origin/29.x` | `ab3b6063d0` (`src/` & `test/` differ from `v29.x-dev` by **107 files, 2162 insertions / 664 deletions** at `651b1b96d7`; **unsynced**, tag `v29.5.0` **on hold**) |

Important ref facts verified:

- `git merge-base 6a6ae993ef 307c844edf` = `de3e0738` (26 and 28 diverged long ago).
- `git merge-base 307c844edf 0f6742ba4c` = `4ce31e3b`; `v28.4.2` is **not** an ancestor of `v29.x-dev`.
- `v28.x-dev` (`eb198769ad`) **is** an ancestor of `v29.x-dev`, so most 28.x-dev fixes are already in 29.
- The Bitcoin Core tag `v29.5` (`16ca532c82`) is **not** the Blackcoin release; the Blackcoin 29.5.0 pre-release is `v29.x-dev` (`ddace50e82`; earlier audit baseline `741fda8c95`) / `29.x` (`ab3b6063d0`; release-branch sync pending).
- `f7664c98ba` (prior `28.x` tip) is 11 commits ahead of tag `v28.4.2`:
  `c39a355ae6`, `e8669e36ac`, `8a70d32316`, `d91f3c5e58`, `80a538e3bf`, `bc19d92f40`, `23db438459`, `322917a358`, `25bfbd9abb`, `20c7062d6e`, `f7664c98ba`.
  All 11 are present in `v28.x-dev` (`12255030f7`) and `28.x` (`16e2d76836`).
- `git diff --stat blackcoindev/28.x v28.x-dev -- src/ test/` is **NOT empty**: **69 files changed, 1724 insertions(+), 638 deletions(-)** (all 2027-01-02 commits `9e81de7e3a..773f3966c0` are on `v28.x-dev` only; **release branch `28.x` is unsynced**).
- `git diff --stat origin/29.x v29.x-dev -- src/ test/` is **NOT empty**: **88 files changed, 1799 insertions(+), 596 deletions(-)** (all post-audit commits `0fd9947066..c634761dda` are on `v29.x-dev` only; **release branch `29.x` is unsynced**).

## Status update — `29.5.0` (DONE on `v29.x-dev`; `29.x` release-branch sync + tag pending)

The audit baseline was `0f6742ba4c`. The earlier 8-commit sequence (`471dc08410`..`a63ef56c62`) was replaced by **4 clean code/test-only commits** plus separate CI and doc commits, pushed to `blackcoindev/v29.x-dev` (`0d622dce32`) and synced to `blackcoindev/29.x` (`ab3b6063d0`):

| `v29.x-dev` | `29.x` | Change | Verification |
|---|---|---|---|
| `86625be9aa` | `f3048a4b3f` | Cherry-pick of `c5ebe53dcc`: scrypt helpers renamed to `scrypt_le32dec` / `scrypt_le32enc` across all 3 files | `cmake --build build-nobdb --target blackmored -j 4` passed (on identical earlier tree) |
| `c5bed1f8fe` | `30acf42547` | `simulaterawtransaction` balance-change accumulation uses `CheckedAdd`/safe subtraction and throws `RPC_INVALID_PARAMETER: "Balance change out of range"` on overflow; `wallet_simulaterawtx.py` ported to Blackcoin's 10,000 BLK PoW subsidy with overflow regression test | `wallet_simulaterawtx.py --descriptors` passed; `--legacy-wallet` skipped because `build-nobdb` has no BDB |
| `d7450566bb` | `790b7a6437` | Added `SaturatingSub()` + `TestSubMatrix` tests; hardened all remaining §4A CAmount aggregate arithmetic (sendall/optimizeutxoset totals, getAvailableBalance, PreSelectedInputs, listreceivedbyaddress, summed_bump_fees, COutput::ApplyBumpFee/effective value, SelectionResult totals/waste/change/merge, MiniMiner fees, wallet receive credits/balances) | `build-nobdb` `blackmored` built; `build-asan` `test_blackmore` built; `util_tests/util_overflow`, `coinselector_tests`, `wallet_tests`, `spend_tests`, `miniminer_tests` passed; `wallet_simulaterawtx.py --descriptors` passed |
| `f817f9df28` | `83bf210edc` | Ported `message_sign`/`message_verify` vectors from Bitcoin addresses/signatures to Blackcoin mainnet P2PKH/P2SH addresses and Blackcoin `MESSAGE_MAGIC` signatures; updated `util_ParseMoney` for Blackcoin `MAX_MONEY=INT64_MAX` (100,000,000 BLK valid) | `build-asan` `test_blackmore` built; full `util_tests` (51 cases) passed |
| `ace8b03dd0` | `ab3b6063d0` | `ci: update blackcoin CI files` (added `wallet_simulaterawtx.py` to SQLite/BDB suites: **33 SQLite / 43 total with BDB**) | CI scripts updated on both branches |
| `be09ffc30c` | — | `doc: update CHANGELOG new pre-release` | `v29.x-dev` only |
| `0d622dce32` | — | `doc: add cross-review 26.x - 28.x - 29.x` | `v29.x-dev` only |

### Post-audit updates on `v29.x-dev` (2027-01-02; pending `29.x` sync and tag)

After the `0d622dce32` review commit above, `v29.x-dev` initially advanced to `44469a7c74` (table below) and then through `ddace50e82` (listed in §5). Currently `v29.x-dev` is **39 commits ahead of `origin/29.x`** (`ab3b6063d0`), with an **88-file `src/`+`test/` diff** (`+1799/-596`):

| `v29.x-dev` | Change | Verification |
|---|---|---|
| `9cfd48fc5d` | Updated this cross-review for `29.5.0` / `28.4.3` / `26.2.3` | doc |
| `0fd9947066` | `cmake: prefer BDB 6.2 with 18.1 > 5.3 > 4.8 fallbacks` | CMake configure on macOS with Homebrew BDB `18.1` |
| `832d567657` | `ci: add shared and static bitcoinkernel link check` (`kernel` mode + `kernel-link` job) | CI job definition |
| `e81518f389` | `kernel: remove global Params() dependencies from bitcoinkernel` (explicit `Consensus::Params`); `db915c446a` follows with `FutureDrift(chainstate.m_chain, ..., consensusParams)` in `CheckBlock` | full requested build + 14 unit suites / 11 functional jobs |
| `a8f4204f34` | `doc: update CHANGELOG for kernel link fix, BDB fallbacks, and kernel CI` | doc |
| `eec114d2f1` | `bench,test: port bench fixtures to Blackcoin and fix WalletMigration mock backup` (`block3345093.raw`, bench fixes, `MockableDatabase::Backup`) | full `bench_blackmore` run completes |
| `741fda8c95` | `doc: add Blackcoin benchmark enhancements plan` | doc |
| `44469a7c74` | `crypto: rename scrypt be32 helpers to fix FreeBSD build` (`scrypt_be32dec`/`scrypt_be32enc`) | src; backported to `v28.x-dev` (`28e15a8a26`) |

- `v29.x-dev-latest` tag currently points to `db915c446a`, not `ddace50e82`.
- `v29.5.0` tag is still absent; `origin/29.x` is **39 commits behind `v29.x-dev`** (`ab3b6063d0..ddace50e82`; see §5 for the full 2027-01-02 commit list).
- The 29.5.0 audit conclusions in §1–§4C remain valid; the post-audit commits are non-consensus build/kernel/CI/bench/test changes (the only consensus-adjacent change is passing `consensusParams` explicitly into `FutureDrift()`, which is behavior-preserving).

## Status update — `28.4.3` (`v28.x-dev` & `28.x`) DONE

All 4 backport batches, test ports, changelog entry, and version/copyright bump (`28.4.3`, `2027`) are committed on `v28.x-dev` (`12255030f7`) and cherry-picked to `blackcoindev/28.x` (`16e2d76836`). `src/` and `test/` are 100% identical between `v28.x-dev` and `blackcoindev/28.x`.

| Batch | `v28.x-dev` | `28.x` | Change |
|---|---|---|---|
| 1 | `3f06bdcb08` | `22166ed600` | `crypto: rename scrypt helpers to avoid endian.h collision` |
| 1 | `2a7c82226c` | `a687f9bed2` | `wallet: guard simulaterawtransaction balance-change overflow` |
| 1 | `00aa50dc1c` | `502de68aa5` | `test: port message signing and ParseMoney vectors to Blackcoin` |
| 1 | `2408a236bc` | `539e77c021` | `chainparams: add mainnet Taproot activation checkpoint at 6165000` |
| 1 | `ef5c577c04` | `97da6571da` | `headerssync: regenerate parameters for mainnet minchainwork 6165000` |
| 2 | `a56a07cb64` | `dc76369d27` | `wallet: restore avoid_reuse enforcement across send/fund RPCs` |
| 2 | `a34f75963a` | `4bb7adf699` | `wallet: hard-disable staking when avoid_reuse is enabled` |
| 2 | `865817c730` | `7102393ce7` | `wallet: include previously used outputs in GetBalance() when avoid_reuse is off` |
| 2 | `f9d95692a9` | `2674f4e9e0` | `qt,wallet: fail closed on ineligible staking-only unlock` |
| 2 | `25b562dd4f` | `bd06bbbc68` | `wallet: reject staking-only unlock for ineligible wallets` |
| 2 | `b6e7c327eb` | `f80f21c2d1` | `wallet: return descriptive error when bump fee calculation fails` |
| 2 | `f783ec4a1c` | `de01803be0` | `test: port wallet_sendall.py and wallet_create_tx.py to Blackcoin rules` |
| 3 | `e9d724dfeb` | `7edc2704ae` | `leveldb: initialize CompactionState::Output::file_size to 0` |
| 3 | `aeef6ce444` | `4efdbfdc37` | `net: avoid signed overflow in MaybeSendFeefilter() when feefilter is MAX_MONEY` |
| 3 | `5e4f1bbf09` | `ae9a1ed649` | `miner: avoid implicit sign change when masking PoS block time` |
| 3 | `659d05bc47` | `e2c6c42d05` | `wallet: avoid ODR-use of CTransaction::CURRENT_VERSION in -txversion help` |
| 3 | `96ef5e99e2` | `ab2e924e2f` | `minfee: guard GetMinFee() against size_t -> uint32_t truncation` |
| 4 | `c3cdce8f7b` | `beda1f5d36` | `compressor: escape uint64_t overflow in AmountCompression` |
| 4 | `f5334f8a04` | `dd0b5cd029` | `tx: default CMutableTransaction::nTime to 0 and set explicitly for v1` |
| 4 | `3c1ee5f2e2` | `adc81a4216` | `policy, net, wallet, psbt, test, ci: prevent CAmount overflows and port bloom/peerman tests` (cosmetic: subject says `, ci` although no CI file was modified) |
| 4 | `529542613e` | `fc04610576` | `policy: avoid unsigned overflow wrap in CFeeRate magnitude calc` |
| 4 | `b773e28685` | `c8b0773475` | `policy, coins, mempool, wallet: guard aggregate fee and value sums` |
| 4 | `b2dfb87788` | `510c375a38` | `rpc, wallet, staking, index: guard reporting and running CAmount totals` |
| 4 | `79d75c41a7` | `17b16d9559` | `wallet, rpc, node: harden remaining CAmount aggregate arithmetic` |
| Tests | `28e1bce2cf` | `682a4ac496` | `test: port amount, bloom, coins, peerman, coinselector, and sendmany tests to Blackcoin` |
| Docs | `497a30b539` | `0a27eee6ba` | `doc: add v28.4.3 changelog entry` |
| Build | `12255030f7` | `16e2d76836` | `build: bump version to 28.4.3 and copyright year to 2027` |

**Intentionally deferred / skipped on `28.4.3`:**
- **Deferred:** `f472ecd733` (`MAX_MONEY` sentinel removal) — high-risk / large refactor.
- **Skipped / N/A:** `4e82a04513` (Autotools `blackmore-wallet` links cleanly without inlining `CanWalletStake`), `e2ceca1a97` (pre-AssumeUTXO messages; no `.github/workflows/ci-tests.yml` on `28.x`), `contrib/utxo-tools/utxo_to_sqlite.py` & `test/functional/tool_utxo_to_sqlite.py` (from `4abc9c897c`), `ci/blackcoin/run-tests.sh` (from `bb9e727107`), and C++20 `CheckedLeftShift` / `SaturatingLeftShift` (from `d7450566bb`).
- **Cosmetic note:** `3c1ee5f2e2` / `adc81a4216` commit subject still mentions `, ci` even though no CI file was changed.

**Final sanity verification on `v28.x-dev` (`12255030f7`) — all passed:**
- `blackmored -datadir=/tmp -noconf --version`: `Blackcoin More version v28.4.3` / `Copyright (C) 2018-2027 The Blackcoin More Developers`.
- **Unit tests (14/14 suites, 145/145 cases, 22 s):** `util_tests` (48), `amount_tests` (4), `compress_tests` (7), `minfee_tests` (1), `policy_fee_tests` (1), `coins_tests` (11), `transaction_tests` (11), `bloom_tests` (12), `peerman_tests` (1), `wallet_tests` (23), `coinselector_tests` (13), `miniminer_tests` (5), `spend_tests` (3), `coinstatsindex_tests` (5).
- **Functional tests (14/14 jobs, 84 s wall time):** `feature_coinstatsindex.py` (7s), `p2p_feefilter.py` (7s), `rpc_psbt.py` (17s/23s), `wallet_avoidreuse.py` (15s/44s), `wallet_create_tx.py` (30s/57s), `wallet_sendall.py` (23s/61s), `wallet_sendmany.py` (4s/4s), `wallet_simulaterawtx.py` (2s/4s).

---

# 1. Missing in 29.5.0 (`v29.x-dev` `0f6742ba4c`), present in 26.2.2

Only one confirmed source fix:

| Item | Commit | Evidence |
|---|---|---|
| Rename scrypt helpers to avoid `endian.h` collision (`scrypt_le32dec/enc`) | `c5ebe53dcc` (26-only) | 26 has `scrypt_le32dec/enc` in `src/crypto/scrypt.h`; 28.4.2 and 29 still define `le32dec/enc` at `src/crypto/scrypt.h:35,42`, which collides with newer macOS SDK `<sys/endian.h>` (`HAVE_SYS_ENDIAN_H`). 28.x branch tip `f7664c98ba` also lacks it. |

I checked the other 26-only source fixes against 28/29; they are present under equivalent code/history (e.g. `ad83f68eb8` depends patch exists in all three; `cffa069e5e` txsdata ordering exists in all three; `6ee43768ea` and `f9b42e5bfc` cleanup is present in 28/29). No other reverse source gap was found.

**Action for 29.5.0:** DONE on `v29.x-dev` (`86625be9aa`) and `29.x` (`f3048a4b3f`).
**Action for 28.4.3:** DONE on `v28.x-dev` (`3f06bdcb08`) and `28.x` (`22166ed600`).

---

# 2. Missing in 28.4.2, present in 29.5.0 (and missing in 26.2.2 unless noted)

## 2A. Present in 29.5.0 and in 28.x branch tip, but **not in tag 28.4.2**

These are all present in `28.4.3` (`v28.x-dev` `12255030f7` / `28.x` `16e2d76836`, via prior tip `f7664c98ba`); still missing in `26.2.2` (`26.2.3` deferred).

| Item | 29 commit | 28.x branch equivalent | 26.2.2 |
|---|---|---|---|
| Drop `stakeCache` from `checkkernel`, harden template setup | `7fc4cf4e71` | `c39a355ae6` | missing |
| Fix private-key lookup for odd x-only pubkeys in `tr()` | `c96e5c92f9` | `e8669e36ac` | missing |
| Account for tapscript leaves in `TRDescriptor` max size | `f40c740aec` | `d91f3c5e58` | missing |
| Use `InferXOnlyPubkey` in `FromPKBytes` | `6fa301d25c` | `80a538e3bf` | missing |
| Don't commit state in `BaseIndex::Rewind()` | `2f38ca9397` | `8a70d32316` | missing |
| Don't commit indexes ahead of flushed chainstate | `0a6aabe7c9` | `bc19d92f40` | missing |
| Test ports | `1839692323`, `c1976f1b56`, `d464bf8f06`, `7882f7250b`, `eb198769ad` | matching 28.x commits | missing |

## 2B. 29-only source fixes (present in `0f6742ba4c`; ported to `28.4.3` except `f472ecd733` deferred; still absent in `26.2.2`)

> **Status:** All applicable items below are now **DONE on `28.4.3`** (`v28.x-dev` `12255030f7` / `28.x` `16e2d76836`), except `f472ecd733` (**deferred**), `4e82a04513` (not needed on Autotools), and `e2ceca1a97` (skipped). They are **deferred** for `26.2.3` (see §5 EOL triage). Historical audit evidence below reflects the pre-backport `26.2.2` / `28.4.2` baseline.

### High priority: avoid_reuse / staking correctness cluster

Confirmed code evidence in 26 and 28:

- `GetBalance` defaults to `avoid_reuse=true` (`src/wallet/receive.h:63` in all three).
- Both 26 and 28 staking call `GetBalance(wallet)` with that default:
  - 26: `src/wallet/staking.cpp:59,269`
  - 28: `src/wallet/staking.cpp:130,327`
- 29 passes `avoid_reuse=false` (`src/wallet/staking.cpp:112,322`) and adds `CanWalletStake` / `STAKING_AVOID_REUSE_ERROR`.
- `GetBalance()` in 26/28 lacks the `WALLET_FLAG_AVOID_REUSE` gate (`reuse_filter = avoid_reuse ? ISMINE_NO : ISMINE_USED;`, 26/28 `src/wallet/receive.cpp:307`), so toggling `setwalletflag avoid_reuse false` leaves previously used outputs hidden; 29 fixes this with `avoid_reuse && wallet.IsWalletFlagSet(...)` (`src/wallet/receive.cpp:312`).
- `GetAvoidReuseFlag` is only called from `getbalance` (`src/wallet/rpc/coins.cpp`) in 26/28; none of the send/fund RPCs wire `m_avoid_address_reuse`. Consequently the wallet `avoid_reuse` flag has **no effect on coin selection** in 26/28, and `sendall`'s help claims it respects the flag while not doing so.
- 26/28 `test/functional/wallet_avoidreuse.py` calls `sendtoaddress(..., avoid_reuse=False)` at lines 19 and 217/216, but `sendtoaddress` has no such argument in 26/28 (`src/wallet/rpc/spend.cpp` params only go through `verbose`). `RPCHelpMan` rejects unknown named parameters, so the test cannot pass as written.

Commits ported to `28.4.3` (deferred for `26.2.3`):

| Commit | Item |
|---|---|
| `a8a7156d8a` | Restore `avoid_reuse` enforcement across `sendtoaddress`, `sendmany`, `send`, `sendall`, `fundrawtransaction`, `walletcreatefundedpsbt` + `src/rpc/client.cpp` entries |
| `5c76ee454b` | Hard-disable staking when `avoid_reuse` is enabled; reject `setwalletflag avoid_reuse true` while staking |
| `4e82a04513` | Inline `CanWalletStake` / `GetStakingDisabledReason` |
| `da492d3c3d` | Qt fail-closed for ineligible staking-only unlock (`canStake`, `setWalletUnlockStakingOnly` bool + `Lock()`) |
| `ae2a4f3195` | Reject `walletpassphrase(..., stakingonly=true)` for ineligible wallets |
| `5b9d1f64af` | `GetBalance()` include previously used outputs when `avoid_reuse` flag is off |
| `a2176ee3e6` / `265b029600` / `97304c44e0` | Port/enable `wallet_sendall.py` / `wallet_avoidreuse.py` coverage (tests only) |
| `2c20aad2de` | Disable staking in `wallet_listreceivedby.py` to avoid 0-conf race (test only) |

### High/medium priority: arithmetic and sentinel hardening

| Commit | Item | Applicability to 26/28 |
|---|---|---|
| `a78abf542a` | Default `CMutableTransaction::nTime` to `0`; explicit `SetLegacyTransactionTime()` for v1 | Both 26/28 still have `nTime(GetAdjustedTimeSeconds())` at `src/primitives/transaction.cpp:68` |
| `4abc9c897c` | `TryCompressAmount` + `AMOUNT_COMPRESSION_ESCAPE` for `AmountCompression` | Both 26/28 still use unchecked `CompressAmount` (`src/compressor.cpp`) |
| `72efa955e1` | Initialize LevelDB `CompactionState::Output::file_size = 0` | Both 26/28 lack `out.file_size = 0` in `src/leveldb/db/db_impl.cc` |
| `960f58977c`, `bb9e727107`, `52ace99ef2`, `6a9a5ec6e7`, `f472ecd733` | `CFeeRate` checked/saturating math, `GetFeeChecked`, mempool/mini-miner/wallet/RPC CAmount overflow hardening, `MAX_MONEY` sentinel removal | 26/28 have none of `GetFeeChecked`, `AddCheckedAmount`, checked aggregate helpers. Paths differ in 26/28 (`GetMinFee` not in `src/consensus/minfee.cpp` on 26/28), so porting needs adaptation |
| `d43ae2f63d` | Guard `GetMinFee(size_t, uint32_t)` against `size_t → uint32_t` truncation | Both 26/28 lack the `> UINT32_MAX` guard |
| `5ba39a4514` | Avoid signed overflow in `MaybeSendFeefilter()` when filter exceeds `MAX_MONEY / 4` | 26/28 both still compute `3 * peer.m_fee_filter_sent` / `4 * ...` without the `MAX_MONEY / 4` branch |
| `d567be8cf2` | Avoid implicit sign change when masking PoS block time | 29 uses `~static_cast<uint32_t>(...)`; 26/28 use un-cast mask |
| `15f49aef70` | Fix `-txversion` help `std::to_string(...)` passed to `%u` / ODR-use of `CURRENT_VERSION` | 26 `src/wallet/init.cpp:67` and 28 `:69` still have `strprintf("... %u", std::to_string(CTransaction::CURRENT_VERSION))`; 29 passes `uint32_t{...}` |
| `f472ecd733` | Replace `MAX_MONEY` unset sentinels with explicit state (`missing_amounts`, optional minfee) | 26/28 still use sentinels |

### Chain data / sync

| Commit | Item | 26.2.2 | 28.4.2 (tag) | 28.4.3 (`v28.x-dev`/`28.x`) | 29.x-dev / 29.x |
|---|---|---|---|---|---|
| `a0a1f7f59d` | Mainnet Taproot activation checkpoint at `6165000` (`a1964059...`), update `defaultAssumeValid`/`nMinimumChainWork` | checkpoint `6132000` | `6132000` | `6165000` (`2408a236bc` / `539e77c021`) | `6165000` |
| `b765c785b1` | Regenerate headerssync constants for minchainwork `6165000`: `REDOWNLOAD_BUFFER_SIZE{10880}` | `10885` | `10885` | `10880` (`ef5c577c04` / `97da6571da`) | `10880` (`HEADER_COMMITMENT_PERIOD{617}` all) |

### Wallet/RPC/staking fixes

| Commit | Item |
|---|---|
| `dd9d25c9b3` | `AvailableCoins()` returns `util::Result`; replaces unchecked `map_of_bump_fees.at()` in `FetchSelectedInputs()`/`AvailableCoins()` with descriptive error. **26/28 also have the unchecked `.at()` at `src/wallet/spend.cpp:299/305` and `:425/431`** — >500 unconfirmed txids / missing bump fee can throw uncaught `std::out_of_range` |
| `e2ceca1a97` | Restore AssumeUTXO background-sync diagnostics in `wallet/rpc/backup.cpp` + `transactions.cpp` (29 has them at `backup.cpp:1646`, `transactions.cpp:930-931`; 26/28 only have `hasAssumedValidChain()` in `wallet.cpp`) |
| `f472...`/`bb9e...`/`6a9a...` | Wallet/RPC overflow guards (see above) |
| `4f29e9ea5e` | Remove unused BIP-94 test option/dead AssumeUTXO branch (26/28 have no `bip94` matches, so N/A) |
| `6b47620347` | `GetMigratedP2PKDests()` thread-safety refactor — only 29 migration code has this lambda; N/A for 26/28 |
| `0294edb709` | Guard `ProcessBlockFound()` with `ENABLE_WALLET` — build-only for 29 CMake decoupling; 26/28 have `#ifdef ENABLE_WALLET` around staking already |

---

# 3. Missing in 26.2.2, present in 28.4.2 / 29.x-dev

These are **not** 29-only; 26.2.2 lacks them while 28.4.2 has them (and 29 generally has them). Verify each before 26.2.3.

## 3A. High priority

| Item | 28 fix commit(s) | 26 evidence |
|---|---|---|
| P2PK ↔ P2PKH bidirectional input combining in `CreateCoinStake()` | `f8b2f45064` | No `combineAlt` in 26 `src/wallet/staking.cpp` |
| Persistent `SignKey` / `GetOrCreateSignKey()` hardening; stale non-PKHash signkey untagging | `5ef9087f6b`, `3a7cfa75e7` | 26 has no `GetOrCreateSignKey`; PoSMiner uses "Staking Legacy Address" (`src/node/miner.cpp:648`) and checkkernel creates a fresh `GetNewChangeDestination` (`wallet/rpc/staking.cpp:354`) — template signkey differs from PoSMiner key and consumes keypool |
| `checkkernel` lock order + MTP guard + input validation | `876f6ccbc6`, `7fc4cf4e71` | 26 `wallet/rpc/staking.cpp:261` takes only `LOCK(cs_main)` then calls wallet methods (`TopUpKeyPool`, `GetNewChangeDestination`, `GetSolvingProvider`) that lock `cs_wallet` → lock-order inversion vs `cs_wallet → cs_main`; no `nTime <= pindexPrev->GetMedianTimePast()` guard; no `ParseHashV` normalized input parse |
| `CreateCoinStake` lock-order inversion | `faebc62b7c` / `e5b47181cb` | 26 `src/wallet/staking.cpp:259` uses `LOCK2(cs_main, wallet.cs_wallet)`; 28/29 use `LOCK2(wallet.cs_wallet, cs_main)` |
| `burnwallet` missing sync/lock/balance/change-type validation | `587bf48e2e` / `b1fbc7cb68` | 26 `wallet/rpc/spend.cpp:248-326` has no `BlockUntilSyncedToCurrentChain()`, no `LOCK(pwallet->cs_wallet)`, no `nAmount <= 0` guard, no `m_change_type` set |
| `GetPoSKernelPS` negative `nStakesTime` → huge `netstakeweight` | `445f395e7b` / `dcc5729d29` | 26 `src/rpc/blockchain.cpp:98-131`: `int nStakesTime = 0`, `if (nStakesTime)`; non-monotonic timestamps produce negative double cast to `uint64_t` in `getstakinginfo` |
| Staking start/stop synchronization + PoSMiner state machine races | `8517ad7dd9`, `135dd362ba`, `3c262014ce`, `7052eb589a`, `88aef72004`, `d36cd5670f`, `043b7600cb`, `e8dfca6e8a`, `de38387524` | 26 `wallet/staking.cpp:23-53` has no `m_stake_thread_mutex`/condition variable; `node/miner.cpp:712` reads `pindexPrev` outside `cs_main`; 26 has no `MsUntilNextWindow`/wake-on-block, no `m_staker_active`, no `m_last_coin_stake_search_time` guard (so `search-interval` can show raw Unix timestamp), fixed `16+GetRand(4)` rest |
| Qt `WalletModel` / `WalletWorker` data race + memory leak | `135dd362ba` | 26 `src/qt/walletmodel.h:202` `uint64_t nWeight;` non-atomic; `walletmodel.cpp` uses `worker->walletModel = nullptr` and never deletes `WalletWorker` |
| `getblocktemplate` off-by-one + longpoll PoW cutoff | `2d2e2e96eb`, `f2f2743f13`/`d06477f3ac` | 26 `src/rpc/mining.cpp:655` uses `Tip()->nHeight > nLastPOWBlock` (28/29 use `>=`), and 26 has no re-check after longpoll wait (`mining.cpp:675-720`) |
| `MaybeSendFeefilter` MAX_MONEY/floor behavior | `d11c18bc68`/`a3f4c9830e`, `4953d3a088` | 26 `src/net_processing.cpp:5771` sends rounded filter, compares against `MAX_FILTER`, no `TX_FEE_PER_KB` floor, old overflow-prone comparison |
| Pre-PoSv3 `coinstatsindex` effective subsidy accounting | `2671d02492` / `f9acb58b83` | 26 `src/index/coinstatsindex.cpp:116,394` always uses fixed `GetBlockSubsidy(is_pos)=1.5 BLK` for PoS, lacks `effective_subsidy` / `unspendables_scripts` delta path. Port needs adaptation because 26 lacks `m_total_coinstake_*` fields |
| `getblock(verbosity=0)` redundant disk read | `ba2889cb63` | 26 still deserializes block before returning hex; 28/29 return `HexStr(block_data)` (`28 src/rpc/blockchain.cpp:805-808`) |
| `28.4.2` `optimizeutxoset` staking-address validation | `5ef9087f6b` (`src/wallet/rpc/spend.cpp`) | 26 lacks `IsStakingSupportedScript(...)` check, so it can create outputs at non-staking address types |

## 3B. Medium / low priority missing in 26

| Item | 28/29 fix | Notes |
|---|---|---|
| Skip mempool lock on empty PoS compact block | `8b2d592204` | 26 `src/blockencodings.cpp` still unconditionally `LOCK(pool->cs)`; perf, not consensus |
| `HeaderSpamFilter` `maxCount` in log | `b216088e32` | 26 has clamp + memory/TTL/replay fix (`da0d5cf384`) but not `maxCount` logging |
| Defensive null check on `pcheckpoint` in `ProcessNetBlock`/validation | `2c1e104430` etc. | 26 `net_processing.cpp:1739-1740` and `validation.cpp:4171-4172` dereference without `pcheckpoint &&` (currently `tip != nullptr` implies non-null, so defensive) |
| `checkkernel` inputs validated once / cap stakeCache | `876f6ccbc6` | 26 doesn't use `stakeCache` in checkkernel (only dead declaration `wallet.h:328`), so cap not applicable; pre-parse/MTP/SignKey still missing as above |
| `optimizeutxoset` fail-fast / output count validation | `a4bdcd4203` / `ca7969c578` | 26 already has most (`amount <=0`, `max_vsize`, `remaining <= fee`, `remaining - fee <= amount`), but check destination validation missing |
| `stakeCache` reorg validation | `de5b92e15c` | 26 declares `stakeCache` (`wallet.h:328`) but never uses it in `CreateCoinStake`/checkkernel; not an active bug until cache is wired, but 28 implements cache + reorg validation |
| `GetStakeCombineThreshold` 250 vs 500 | changed in 28.4.0 | 26 still `500 * COIN` (`wallet/staking.cpp:14`); 28/29 `250 * COIN`. Behavior difference, not a bug unless 26 intended parity |
| `GetBalance` avoid_reuse flag gate + RPC wiring + staking hard-disable | `28.4.3` / `29.5.0` (see §2B) | Missing in `26.2.2` only (`26.2.3` deferred); fixed in `28.4.3` and `29.5.0` |
| `TX_RECONSIDERABLE`/package-validation hardening | `68c6259417`/`7e813e0711`; `5f8c321039`/`30e213c1f6` | 26 has no `TX_RECONSIDERABLE`/`ProcessPackageResult` (older package-relay shape); 26 has only the `TX_CONFLICT` half (`4e8f9cdec4`), not the `DIFFERENT_WITNESS` package branch. Confirm whether 26's package path exposes the same reject-filter poisoning before deciding whether to port |

## 3C. Things verified to be **already equivalent** in 26 (not missing)

To avoid false positives:

- 26 already has `MaybeUpdateBestInvalid`, hardened checkpoint handling, fork-warning ignore below checkpoint, `nStakeModifier` `!fJustCheck` + dirty index, `FutureDrift` move, v2+ `coin.nTime=0`, `tx.nVersion` nTime guards, `MAX_STANDARD_WITNESS_SIZE` removal, `SCRIPT_VERIFY_TAPROOT` in standard flags, buried SegWit cleanup, `-rpcserialversion` removal, `CheckTxInputs` deterministic block time, next-block time passed to `CTxMemPool::check()` (`validation.cpp:3128-3130`), P2A removal where applicable, `nMaxReorganizationDepth` checkpoint, header-spam memory/replay/isolation, compact-block `vchBlockSig` fallback, GBT fPreSegWit/wtxid fix (`f1c04cdefb`), checkkernel mainnet template setup, BDB cleanup backports, SLIP-44 `/10h` (`scriptpubkeyman.cpp:2333`), and `wallet_descriptor` empty-passphrase text.
- 26's `ProcessNetBlock` `nFlags` vs `IsProofOfStake()` check is equivalent to 28's later change (`e5382dfbbf`), and 26's old `Misbehaving(*peer,1,...)` for `BLOCK_HEADER_SYNC` is what 28's `HEADER_SYNC_DISCOURAGEMENT_THRESHOLD{100}` commit was matching — 26 does **not** have that regression.

---

# 4. Bugs/flaws still present that were not in the prior fix lists

## 4A. 29.x-dev residual unguarded overflows

These survived `bb9e727107`/`6a9a5ec6e7` in the audit baseline `0f6742ba4c`:

1. **`simulaterawtransaction` unguarded CAmount arithmetic** — **FIXED** on `v29.x-dev` (`c5bed1f8fe`), `29.x` (`30acf42547`), `v28.x-dev` (`2a7c82226c`), and `28.x` (`a687f9bed2`). CI list edit committed on `v29.x-dev` (`ace8b03dd0`) and `29.x` (`ab3b6063d0`). Original issue at `src/wallet/rpc/wallet.cpp:738,744,758`:
   ```cpp
   changes -= new_utxos.at(outpoint);
   changes -= wallet.GetDebit(txin, filter);
   changes += new_utxos[COutPoint(hash, i)] = is_mine ? txout.nValue : 0;
   ```
   Decoded raw transactions can contain multiple outputs each up to `MAX_MONEY = INT64_MAX`; summing outputs to wallet-owned scripts can overflow signed `CAmount` (wrong `balance_change`, UB/sanitizer failure). This was reachable through a normal local RPC with arbitrary hex; now guarded with `CheckedAdd` and safe negation.

2. **Other missed aggregate sums in 29 — FIXED** on `v29.x-dev` (`d7450566bb`), `29.x` (`790b7a6437`), `v28.x-dev` (`79d75c41a7`), and `28.x` (`17b16d9559`) (original list retained for reference):
   - `src/wallet/rpc/spend.cpp:1461,1476` — `sendall` `total_input_value +=` (output sum at `:1513` is guarded, input sum is not; wallet input supply-bounded but inconsistent hardening).
   - `src/wallet/rpc/spend.cpp:406,418` — `optimizeutxoset` `availableCoins +=`.
   - `src/wallet/interfaces.cpp:424,431` — `getAvailableBalance` `total_amount += res->total_amount` / `res->GetTotalAmount()`; two saturating `CoinsResult` totals can still overflow when combined.
   - `src/wallet/spend.h:169,171` — `PreSelectedInputs::Insert` raw/effective totals unguarded.
   - `src/wallet/rpc/transactions.cpp:118,148` — `listreceivedbyaddress` `item.nAmount +=`; `src/wallet/rpc/wallet.cpp:758` etc.
   - `src/wallet/spend.cpp:848` — `summed_bump_fees += coin->ancestor_bump_fees`.
   - `src/wallet/coinselection.cpp:890,895,900` — `std::accumulate` raw/effective/bump totals.
   - `src/node/mini_miner.h:56` — `fee_with_ancestors += fee_change`; `src/node/mini_miner.cpp:432` — `ancestor_package_fee` `std::accumulate`. Modified fees can be influenced via `prioritisetransaction` / mempool.dat import; `CTxMemPoolEntry::UpdateAncestorState` itself uses `SaturatingAdd`, but MiniMiner recomputes without saturation.
   - `src/wallet/coinselection.h:117` — `ApplyBumpFee` `*fee += bump_fee` (no checked add).

   Most wallet sums are bounded by chain supply on mainnet, but PSBT/raw-RPC/importmempool paths can carry arbitrary `CAmount` values and should be checked if the goal is sanitizer-clean hardening.

3. **`GetBalance` / receive.cpp — FIXED** on `v29.x-dev` (`d7450566bb`), `29.x` (`790b7a6437`), `v28.x-dev` (`79d75c41a7`), and `28.x` (`17b16d9559`): `CachedTxGetCredit()`/`CachedTxGetDebit()` now assign directly; `TxGetCredit()`, `TxGetChange()`, and `CachedTxGetAvailableCredit()` use `CheckedAdd`; `GetBalance()` and `GetAddressBalances()` use `SaturatingAdd`.

## 4B. 26.2.2 (and historical 28.4.2) concrete functional flaws already visible in source

> **Status:** All `28.4.2` items below are **FIXED in `28.4.3`** (`v28.x-dev` `12255030f7` / `28.x` `16e2d76836`). All items remain unported in `26.2.2` (**`26.2.3` deferred** — see §5 EOL triage).

- **avoid_reuse is effectively dead in 26/28** (details in 2B): `sendtoaddress` rejects `avoid_reuse`, `fundrawtransaction`/`send`/`sendall`/`walletcreatefundedpsbt` don't set `m_avoid_address_reuse`, `sendall` help lies, `wallet_avoidreuse.py` cannot pass. This is both a missing backport and a currently broken test/feature in both releases.
- **Silent staking stall with `avoid_reuse` wallet flag in 26/28** (P1): `GetStakeWeight()` and `CreateCoinStake()` call `GetBalance(wallet)` with default `avoid_reuse=true`, so used staked outputs disappear from balance/weight; 29 verified this on testnet (changelog `5c76ee454b`/`5b9d1f64af`). 29's fix explicitly returns 0 weight / refuses staking while the flag is set.
- **28.4.2 `wallet_sendall.py`/`wallet_avoidreuse.py` test mismatch** is the same argument mismatch as 26.2.2 (`test/functional/wallet_avoidreuse.py:19,216` vs `src/wallet/rpc/spend.cpp` `sendtoaddress` params); 28.4.2 test suite cannot pass that test unless the RPC arg is restored (29 restored it).
- **29 `sendall` help vs behavior in 26**: in 26/28 `sendall` says it will respect `avoid_reuse`, but `src/wallet/rpc/spend.cpp` never sets `coin_control.m_avoid_address_reuse` in `sendall` (only 29 added at `spend.cpp:1426`).
- **`GetStakeWeight` in 26/28 uses `GetBalance(wallet)` without lock**? 26's `GetStakeWeight` has no `LOCK(wallet.cs_wallet)` at start (28 added `LOCK(wallet.cs_wallet);` at line128); `getstakinginfo` calls it under `cs_wallet` but other callers (Qt `tryGetStakeWeight` takes lock; check) — 26 28 difference.
- **26 `GetPoSKernelPS` negative/overflow** verified: `int nStakesTime` + `if (nStakesTime)` -> negative double -> `uint64_t nNetworkWeight` conversion in `getstakinginfo` (`26 src/rpc/blockchain.cpp:98-131`, `wallet/rpc/staking.cpp:76`).
- **26 `getblocktemplate` boundary** `>` vs `>=` at `src/rpc/mining.cpp:655`; can return a PoW template at height where PoW is no longer allowed; 28 fixed with `>=` (`2d2e2e96eb`).

## 4C. 29-specific things verified to be **not** bugs (from earlier automated checks)

- `setWalletUnlockStakingOnly(unlock=true)` on an ineligible wallet sets `m_wallet_unlock_staking_only = false` **and calls `m_wallet->Lock()`** (`src/wallet/interfaces.cpp:542-551` in current HEAD), so it fails closed; it does not leave a spend unlock.
- `walletpassphrase(..., stakingonly=true)` **does** check `CanWalletStake()` at `src/wallet/rpc/encrypt.cpp:76-80` and throws `RPC_WALLET_ERROR` for ineligible wallets.
- AssumeUTXO sync diagnostics **are present** in current 29 HEAD (`src/wallet/rpc/backup.cpp:1646`, `src/wallet/rpc/transactions.cpp:930-931`).
- 29 CI includes `compress_tests`, `fee_rate`/`integer`, `txrequest_tests`, `p2p_package_reconsiderable.py`, `wallet_backup.py`, `wallet_restore_cleanup.py`, and `wallet_sendall.py`/`wallet_avoidreuse.py`/`wallet_simulaterawtx.py` in both descriptor and legacy suites (`ci/blackcoin/run-tests.sh`: **41 core / 43 BDB unit suites**, **36 SQLite / 11 BDB / 47 total functional tests**, **19 `FUZZ_TARGETS`**; earlier baseline in `ace8b03dd0` / `ab3b6063d0` was 33 SQLite / 43 total). The `sendall` test call is not commented in current HEAD.
- The earlier `util_tests/message_sign` and `message_verify` failures were test-vector mismatches (Bitcoin mainnet addresses and Bitcoin `MESSAGE_MAGIC` signatures), not runtime signing/verification bugs; `MESSAGE_MAGIC` is already `"BlackCoin Signed Message:\n"` and `MessageVerify`/`MessageSign` logic is correct. Fixed on `v29.x-dev` (`f817f9df28`), `29.x` (`83bf210edc`), `v28.x-dev` (`00aa50dc1c`), and `28.x` (`502de68aa5`); the same stale vectors still exist on `26.2.2` and need porting for `26.2.3`.

---

# 5. Recommended release actions

**For 29.5.0 (`v29.x-dev` `ddace50e82` / `origin/29.x` `ab3b6063d0`) — dev complete; release-branch sync + tag ON HOLD:**
1. DONE on both `v29.x-dev` and `29.x` (prior batch): scrypt helper rename (`86625be9aa` / `f3048a4b3f`), `simulaterawtransaction` overflow guard + test (`c5bed1f8fe` / `30acf42547`), §4A aggregate overflow hardening + `SaturatingSub` tests (`d7450566bb` / `790b7a6437`), Blackcoin message-signing and `ParseMoney` test vectors (`f817f9df28` / `83bf210edc`), and prior CI suite update (`ace8b03dd0` / `ab3b6063d0`).
2. **2027-01-02 commits on `v29.x-dev` (not yet synced to `29.x`):**
   - `0fd9947066` BDB `6.2 > 18.1 > 5.3 > 4.8` CMake fallbacks; `832d567657` kernel-link CI; `e81518f389` / `db915c446a` explicit `Consensus::Params` in `libbitcoinkernel` & `CheckBlock`; `eec114d2f1` Blackcoin bench fixtures + `MockableDatabase::Backup()`; `44469a7c74` FreeBSD `scrypt_be32dec`/`scrypt_be32enc`; `d6f2d5f441` `COPYRIGHT_YEAR "2027"`.
   - `be5aec04d3` `#33105` `SpendsNonAnchorWitnessProg()` (M-02); `0f52ff6959` single `OP_RETURN` standardness with 223-byte limit retained (M-03); `5276c4f13e` dead `PayToAnchor`/`TxoutType::ANCHOR` cleanup (keeping `CScript::IsPayToAnchor()`).
   - `5e1c5cfb04` M-04/M-05 orphan preservation, `MEMPOOL_ENTRY` cleanup, second `AcceptPackage()` trim path; `b7e999f2a9` PoS compact-block tests; `ea79c795a0` M-07 `CommitTransaction()` bool + `err_out`; `4f08ea5800` M-08 `EvictMempoolEntriesInvalidAtProtocolTime()`.
   - `879f28c818` remaining 7 core unit suites ported (**40/42**); `c008b24d3a` **Batch 1** (`DB_MUHASH` reversed log fix, `ForgetTxHashOfType()` matching upstream `d8c1eb7e8d` at main wtxid rejection site only, package `TX_RECONSIDERABLE` skip matching upstream `a0545eb857`, `ForgetTxHashOfTypeTest`, real high-S PoS sig test); `2c530ec81f` **Batch 2** (`Find1P1CPackage()` txid skip/erase matching upstream `9e8e61ae8e` + `find1p1c_skips_mempool_entry_orphan` incl. different-witness, Finding 5 `RestoreWallet()` BDB sidecar cleanup, `p2p_package_reconsiderable.py`); `c634761dda` `BaseIndex::Rewind(..., nullptr)` `SIGSEGV` guard + ported `wallet_backup.py` + standalone `wallet_restore_cleanup.py` + CI expanded to **41 core / 43 BDB unit suites** (incl. `txrequest_tests`), **36 SQLite / 11 BDB / 47 total functional tests**, and updated `ci/blackcoin/Dockerfile` comments.
   - **API-change note:** `e81518f389` changed kernel/public signatures (`CheckTxInputs`, `GetMinFee`, sequence-lock helpers, `GetMedianTimePast`, `CheckKernel`/`CacheKernel`); `db915c446a` changed `FutureDrift` in `CheckBlock()`.
3. **Hold sync & tag:** `origin/29.x` (`ab3b6063d0`, 88 `src/`+`test/` files behind) and tag `v29.5.0` remain **on hold** until live testnet/mainnet checks and final review close (`832d567657` touches `.github/workflows/ci-tests.yml`, absent on `origin/29.x`). `v29.x-dev-latest` tag still points to `db915c446a`.

**For 28.4.3 (`blackcoindev/v28.x-dev` `e5cee1da1f` / `blackcoindev/28.x` `705fd75755`) — dev complete; release-branch sync + tag ON HOLD:**
1. Prior 27 commits (`28.4.3` Batches 1–4, test ports, changelog, copyright `2027`) remain synced on `28.x` (`705fd75755`).
2. **2027-01-02 commits on `v28.x-dev` (not yet synced to `28.x`, 69 `src/`+`test/` files behind):**
   - `9e81de7e3a` `#33105` (M-02); `28e15a8a26` FreeBSD scrypt `be32`; `01006db24a` M-03; `3063b08cb0` dead P2A cleanup; `662ca6410e` M-04/M-05; `a5653ac647` PoS compact-block tests + `GetPoWHash()`; `57ea7276a7` M-07; `e065b5d5e0` M-08; `d0956aa90b` / `4174b11302` / `d642001a7f` unit/Qt/functional/bench ports.
   - `9367dab4ef` **Batch 1** (`DB_MUHASH` log fix, `ForgetTxHashOfType()`, package `TX_RECONSIDERABLE` skip, `ForgetTxHashOfTypeTest`, real high-S PoS sig test).
   - `d4cf2418d4` **Batch 2** (`Find1P1CPackage()` txid skip/erase in both `same_peer` and `different_peer` loops, Finding 5 `RestoreWallet()` BDB sidecar cleanup, `p2p_package_reconsiderable.py`).
   - `773f3966c0` `BaseIndex::Rewind(..., nullptr)` `SIGSEGV` guard + ported `wallet_backup.py` + standalone `wallet_restore_cleanup.py`.
3. **Hold sync & tag:** awaiting user's `v28.x-dev` live testnet/mainnet reports before syncing `28.x` and tagging `v28.4.3`.
4. **Deferred/skipped on `28.4.3`:** `f472ecd733` (`MAX_MONEY` sentinel removal), `4e82a04513` (not needed on Autotools), `e2ceca1a97` (skipped), `utxo_to_sqlite.py` / `tool_utxo_to_sqlite.py`, `ci/blackcoin/run-tests.sh` (absent on `28.x`), and C++20 left-shift helpers.

**Strategic notes for upcoming `30.x` catch-up (not blockers for `28.4.3` / `29.5.0`):**
- **Hard `30.x` requirement — retain full BDB/legacy wallet support (`#28710`, `04a7a7a28c` must NOT be merged as-is):** upstream `v30.6`/`v31.4`/`v32.2` removed `src/wallet/bdb.{cpp,h}` and BDB build deps, leaving only read-only migration. For Blackcoin, continuing to load, stake with, back up, restore, and migrate long-lived legacy BDB `wallet.dat` files is a non-negotiable requirement — dropping BDB or relegating `29.x` to a separate BDB-only LTS is not the plan. The remaining design decision ahead of `30.x` is **how** to carry and maintain the BDB backend and legacy wallet paths on top of `30.x+`.
- **Dead P2A removal (`5276c4f13e` / `3063b08cb0`)** will be a significant semantic conflict point in `30.x+` (whereas keeping AssumeUTXO dormant minimizes conflicts).
- **M-03 (single `OP_RETURN`)** aligns with `v29.5` (with Blackcoin's 223-byte cap); `30.x` relaxes datacarrier policy further, so re-confirm policy explicitly during `30.x` merge.
- **Confirmed already fixed across maintained branches:** Bitcoin Core `#34156` (unnamed legacy wallet migration `remove_all` bug) is already backported in `v28.x-dev`/`v28.4.2` (`#34223` / `0578a6ddf6`), `v29.x-dev`/`29.x` (`#34222` / `3af199531b`), and `26.2.2` (`6ee43768ea`).
- **Low-risk follow-up ideas (after freezing `28.x`/`29.x`):** standalone non-BDB `BaseIndex::Rewind(nullptr)` index-restart test (currently exercised on BDB builds/CI via `wallet_backup.py --legacy-wallet`), old-format `wallet.dat` load+stake fixture test, and Qt GUI warning for M-07 `CommitTransaction()` broadcast failures.

**For 26.2.3 — DEFERRED (26.2.x EOL / upgrade to `28.4.3+` or `29.5.0`):**

Direct source verification of `26.2.2` (`6a6ae993ef`) found **no known consensus-split, inflation, or unauthenticated remote-exploit bugs** remaining:

- **Already protected in `26.2.2`:** PoS v3.2 block-level conservation-of-money invariant (`src/validation.cpp:2463`), overflow-checked `nFees` / `nValueIn` / `txout.nValue` (`src/validation.cpp:2361,2397,2440,2453`, `src/consensus/tx_verify.cpp:209`, `src/consensus/tx_check.cpp:34`), `RestoreWallet` BDB cleanup, V1 `PRESYNC` gate, `TX_CONFLICT` reject-filter fix, `m_unbroadcast_txids` memory accounting, and `scrypt_le32dec` (`src/crypto/scrypt.h:32`).
- **Checkpoint `6132000` / `REDOWNLOAD_BUFFER_SIZE{10885}`:** Valid, just older than `6165000` — **not** a sync blocker.

Remaining gaps in `26.2.2` (none are network-wide blockers):

| Issue | Severity / Exposure | Location in `26.2.2` |
|---|---|---|
| `checkkernel` / `CreateCoinStake` lock-order inversion (`cs_main` ↔ `cs_wallet`) | Possible deadlock under concurrent staking + RPC | `src/wallet/rpc/staking.cpp:261`, `src/wallet/staking.cpp:259` |
| `MaybeSendFeefilter()` signed overflow on `3 * m_fee_filter_sent` / `4 * ...` during IBD (`MAX_MONEY`) | Signed-overflow UB (no consensus impact, not remotely triggered) | `src/net_processing.cpp:5808` |
| `DIFFERENT_WITNESS` half of `5f8c321039` missing | Minor tx-relay reject-filter poisoning edge case (no crash/split) | `src/net_processing.cpp:3367,4672` |
| `simulaterawtransaction` unchecked `CAmount` arithmetic | Local RPC only, crafted raw tx hex | `src/wallet/rpc/wallet.cpp:721,727` |
| `map_of_bump_fees.at()` uncaught `std::out_of_range` | Local RPC crash (>500 unconfirmed txids / missing bump fee) | `src/wallet/spend.cpp:299,429` |
| `CFeeRate(nFeePaid, num_bytes)` `nFeePaid * 1000` overflow | Local/extreme values (`> INT64_MAX / 1000`, unreachable with mainnet supply) | `src/policy/feerate.cpp:17` |
| `avoid_reuse` flag ignored in send/fund RPCs and stalls staking | User-config footgun only (silent stall if enabled) | `src/wallet/staking.cpp:59,269` |
| `BaseIndex::Rewind()` early commit / index flush order (`bc19d92f40`) | Optional-index corruption risk on crash during reorg (recoverable via `-reindex`) | `src/index/base.cpp:265` |
| `burnwallet`, `GetPoSKernelPS`, `getblocktemplate` `>` | Local RPC / display bug / irrelevant post-block `10,000` | `src/wallet/rpc/spend.cpp`, `src/rpc/blockchain.cpp:102,125`, `src/rpc/mining.cpp:655` |

**Decision & advisory guidance:**
- **Skip `26.2.3`** while phasing out `26.2.x`; focus release effort on `28.4.3` and `29.5.0`.
- Note in the EOL/upgrade notice that `26.2.2` users should **not enable `avoid_reuse`** on staking wallets and should upgrade to `28.4.3+` / `29.5.0` for staking lock-order and overflow hardening.
- **If an emergency `26.2.3` is ever forced**, touch only the first 5 rows above: lock-order fixes (`checkkernel` + `CreateCoinStake`), `MaybeSendFeefilter` overflow, `DIFFERENT_WITNESS` reject-filter guard, `simulaterawtransaction` overflow, and `map_of_bump_fees.at()` crash.
- **Full parity backlog (only if ever revived):** backport 29/28.4.3 items in §2B (excluding `c5ebe53dcc`, already in `26.2.2`, and keeping `f472ecd733` deferred unless planned) plus §3A/§3B items and `wallet_avoidreuse.py` RPC wiring.

**Key verification commands used:**

```bash
git merge-base 6a6ae993ef 307c844edf
git merge-base 307c844edf 0f6742ba4c
git merge-base --is-ancestor 307c844edf 0f6742ba4c   # false
git log --oneline 307c844edf..f7664c98ba              # 11 post-28.4.2 fixes
git show 6a6ae993ef:src/wallet/receive.cpp | sed -n '304,310p'
git show 6a6ae993ef:src/wallet/staking.cpp | grep -n 'GetBalance(wallet'
git show 307c844edf:src/wallet/staking.cpp | grep -n 'GetBalance(wallet'
git grep -n 'scrypt_le32dec\|le32dec' <rev> -- src/crypto/scrypt.h
git show 6a6ae993ef:src/net_processing.cpp | sed -n '5771,5815p'
git show 6a6ae993ef:src/index/coinstatsindex.cpp | sed -n '116p;394p'
```
