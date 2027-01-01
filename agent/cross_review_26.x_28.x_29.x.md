# Cross-version review: 26.2.2 / 28.4.2 / 29.x-dev (29.5.0 pre-release)

The initial audit was read-only. Follow-up 29.5.0 fixes are recorded in the status update below.

| Version | Ref | Commit |
|---|---|---|
| 26.2.2 | tag `v26.2.2` / `origin/26.x` | `6a6ae993ef` |
| 28.4.2 | tag `v28.4.2` | `307c844edf` |
| 28.4.3 base candidate | `origin/28.x` tip | `f7664c98ba` (11 commits ahead of the tag) |
| 29.5.0 candidate (audit baseline) | `v29.x-dev` | `0f6742ba4c` |
| `v29.x-dev` current HEAD | `v29.x-dev` | `f817f9df28` |
| 29 release branch | `29.x` tip | `16d05b6a79` (same `src/` as audit baseline; differs in release cleanup/docs; not yet updated with post-audit fixes) |

Important ref facts verified:

- `git merge-base 6a6ae993ef 307c844edf` = `de3e0738` (26 and 28 diverged long ago).
- `git merge-base 307c844edf 0f6742ba4c` = `4ce31e3b`; `v28.4.2` is **not** an ancestor of `v29.x-dev`.
- `v28.x-dev` (`eb198769ad`) **is** an ancestor of `v29.x-dev`, so most 28.x-dev fixes are already in 29.
- The Bitcoin Core tag `v29.5` (`16ca532c82`) is **not** the Blackcoin release; the Blackcoin 29.5.0 pre-release is `v29.x-dev` (audit baseline `0f6742ba4c`, current HEAD `f817f9df28`).
- `origin/28.x` tip `f7664c98ba` is 11 commits ahead of tag `v28.4.2`:
  `c39a355ae6`, `e8669e36ac`, `8a70d32316`, `d91f3c5e58`, `80a538e3bf`, `bc19d92f40`, `23db438459`, `322917a358`, `25bfbd9abb`, `20c7062d6e`, `f7664c98ba`.
  If 28.4.3 is cut from `origin/28.x` tip, these are already present; if cut from tag `307c844edf`, they must be added.

## Status update (post-audit fixes applied to `v29.x-dev`)

The audit baseline was `0f6742ba4c`. The earlier 8-commit sequence (`471dc08410`..`a63ef56c62`) was replaced by **4 clean code/test-only commits** (CI and docs intentionally kept out of commits), and pushed to `blackcoindev/v29.x-dev` at HEAD `f817f9df28`:

| Commit | Change | Verification |
|---|---|---|
| `86625be9aa` | Cherry-pick of `c5ebe53dcc`: scrypt helpers renamed to `scrypt_le32dec` / `scrypt_le32enc` across all 3 files | `cmake --build build-nobdb --target blackmored -j 4` passed (on identical earlier tree) |
| `c5bed1f8fe` | `simulaterawtransaction` balance-change accumulation uses `CheckedAdd`/safe subtraction and throws `RPC_INVALID_PARAMETER: "Balance change out of range"` on overflow; `wallet_simulaterawtx.py` ported to Blackcoin's 10,000 BLK PoW subsidy with overflow regression test | `wallet_simulaterawtx.py --descriptors` passed; `--legacy-wallet` skipped because `build-nobdb` has no BDB |
| `d7450566bb` | Added `SaturatingSub()` + `TestSubMatrix` tests; hardened all remaining §4A CAmount aggregate arithmetic (sendall/optimizeutxoset totals, getAvailableBalance, PreSelectedInputs, listreceivedbyaddress, summed_bump_fees, COutput::ApplyBumpFee/effective value, SelectionResult totals/waste/change/merge, MiniMiner fees, wallet receive credits/balances) | `build-nobdb` `blackmored` built; `build-asan` `test_blackmore` built; `util_tests/util_overflow`, `coinselector_tests`, `wallet_tests`, `spend_tests`, `miniminer_tests` passed; `wallet_simulaterawtx.py --descriptors` passed |
| `f817f9df28` | Ported `message_sign`/`message_verify` vectors from Bitcoin addresses/signatures to Blackcoin mainnet P2PKH/P2SH addresses and Blackcoin `MESSAGE_MAGIC` signatures; updated `util_ParseMoney` for Blackcoin `MAX_MONEY=INT64_MAX` (100,000,000 BLK valid) | `build-asan` `test_blackmore` built; full `util_tests` (51 cases) passed |

Left **uncommitted** on `v29.x-dev` by choice (CI & docs): `CHANGELOG.md`, `ci/blackcoin/Dockerfile`, and `ci/blackcoin/run-tests.sh` (adding `wallet_simulaterawtx.py` to SQLite/BDB suites: **33 SQLite / 43 total with BDB**). `29.x` release branch is still at `16d05b6a79` and does **not** yet contain these four commits.

---

# 1. Missing in 29.5.0 (`v29.x-dev` `0f6742ba4c`), present in 26.2.2

Only one confirmed source fix:

| Item | Commit | Evidence |
|---|---|---|
| Rename scrypt helpers to avoid `endian.h` collision (`scrypt_le32dec/enc`) | `c5ebe53dcc` (26-only) | 26 has `scrypt_le32dec/enc` in `src/crypto/scrypt.h`; 28.4.2 and 29 still define `le32dec/enc` at `src/crypto/scrypt.h:35,42`, which collides with newer macOS SDK `<sys/endian.h>` (`HAVE_SYS_ENDIAN_H`). 28.x branch tip `f7664c98ba` also lacks it. |

I checked the other 26-only source fixes against 28/29; they are present under equivalent code/history (e.g. `ad83f68eb8` depends patch exists in all three; `cffa069e5e` txsdata ordering exists in all three; `6ee43768ea` and `f9b42e5bfc` cleanup is present in 28/29). No other reverse source gap was found.

**Action for 29.5.0:** DONE on `v29.x-dev` as `86625be9aa` (cherry-pick of `c5ebe53dcc`); still needs cherry-pick to `29.x` release branch when preparing the tag. Also still needed in 28.4.3.

---

# 2. Missing in 28.4.2, present in 29.5.0 (and missing in 26.2.2 unless noted)

## 2A. Present in 29.5.0 and in 28.x branch tip, but **not in tag 28.4.2**

These will already be in 28.4.3 if released from `f7664c98ba`; still missing in 26.2.2.

| Item | 29 commit | 28.x branch equivalent | 26.2.2 |
|---|---|---|---|
| Drop `stakeCache` from `checkkernel`, harden template setup | `7fc4cf4e71` | `c39a355ae6` | missing |
| Fix private-key lookup for odd x-only pubkeys in `tr()` | `c96e5c92f9` | `e8669e36ac` | missing |
| Account for tapscript leaves in `TRDescriptor` max size | `f40c740aec` | `d91f3c5e58` | missing |
| Use `InferXOnlyPubkey` in `FromPKBytes` | `6fa301d25c` | `80a538e3bf` | missing |
| Don't commit state in `BaseIndex::Rewind()` | `2f38ca9397` | `8a70d32316` | missing |
| Don't commit indexes ahead of flushed chainstate | `0a6aabe7c9` | `bc19d92f40` | missing |
| Test ports | `1839692323`, `c1976f1b56`, `d464bf8f06`, `7882f7250b`, `eb198769ad` | matching 28.x commits | missing |

## 2B. 29-only source fixes (present in `0f6742ba4c`; absent in 28.4.2 tag, 28.x branch tip, and 26.2.2)

### High priority: avoid_reuse / staking correctness cluster

Confirmed code evidence in 26 and 28:

- `GetBalance` defaults to `avoid_reuse=true` (`src/wallet/receive.h:63` in all three).
- Both 26 and 28 staking call `GetBalance(wallet)` with that default:
  - 26: `src/wallet/staking.cpp:59,269`
  - 28: `src/wallet/staking.cpp:130,327`
- 29 passes `avoid_reuse=false` (`src/wallet/staking.cpp:112,322`) and adds `CanWalletStake` / `STAKING_AVOID_REUSE_ERROR`.
- `GetBalance()` in 26/28 lacks the `WALLET_FLAG_AVOID_REUSE` gate (`reuse_filter = avoid_reuse ? ISMINE_NO : ISMINE_USED;`, 26/28 `src/wallet/receive.cpp:307`), so toggling `setwalletflag avoid_reuse false` leaves previously used outputs hidden; 29 fixes this with `avoid_reuse && wallet.IsWalletFlagSet(...)` (`src/wallet/receive.cpp:310`).
- `GetAvoidReuseFlag` is only called from `getbalance` (`src/wallet/rpc/coins.cpp`) in 26/28; none of the send/fund RPCs wire `m_avoid_address_reuse`. Consequently the wallet `avoid_reuse` flag has **no effect on coin selection** in 26/28, and `sendall`'s help claims it respects the flag while not doing so.
- 26/28 `test/functional/wallet_avoidreuse.py` calls `sendtoaddress(..., avoid_reuse=False)` at lines 19 and 217/216, but `sendtoaddress` has no such argument in 26/28 (`src/wallet/rpc/spend.cpp` params only go through `verbose`). `RPCHelpMan` rejects unknown named parameters, so the test cannot pass as written.

Commits to port to 26.2.3 and 28.4.3:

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

| Commit | Item | 26.2.2 | 28.4.2 | 29.x-dev |
|---|---|---|---|---|
| `a0a1f7f59d` | Mainnet Taproot activation checkpoint at `6165000` (`a1964059...`), update `defaultAssumeValid`/`nMinimumChainWork` | checkpoint `6132000` | `6132000` | `6165000` |
| `b765c785b1` | Regenerate headerssync constants for minchainwork `6165000`: `REDOWNLOAD_BUFFER_SIZE{10880}` | `10885` | `10885` | `10880` (`HEADER_COMMITMENT_PERIOD{617}` all) |

### Wallet/RPC/staking fixes

| Commit | Item |
|---|---|
| `dd9d25c9b3` | `AvailableCoins()` returns `util::Result`; replaces unchecked `map_of_bump_fees.at()` in `FetchSelectedInputs()`/`AvailableCoins()` with descriptive error. **26/28 also have the unchecked `.at()` at `src/wallet/spend.cpp:299/305` and `:425/431`** — >500 unconfirmed txids / missing bump fee can throw uncaught `std::out_of_range` |
| `e2ceca1a97` | Restore AssumeUTXO background-sync diagnostics in `wallet/rpc/backup.cpp` + `transactions.cpp` (29 has them at `backup.cpp:1646`, `transactions.cpp:921`; 26/28 only have `hasAssumedValidChain()` in `wallet.cpp`) |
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
| 28.4.2 `optimizeutxoset` staking-address validation | `f8b2...`? line `28 src/wallet/rpc/spend.cpp:377-380` | 26 lacks `IsStakingSupportedScript(...)` check, so it can create outputs at non-staking address types |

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
| `GetBalance` avoid_reuse flag gate + RPC wiring + staking hard-disable | 29-only (see 2B) | 26 and 28 both missing |
| `TX_RECONSIDERABLE`/package-validation hardening | `68c6259417`/`7e813e0711`; `5f8c321039`/`30e213c1f6` | 26 has no `TX_RECONSIDERABLE`/`ProcessPackageResult` (older package-relay shape); 26 has only the `TX_CONFLICT` half (`4e8f9cdec4`), not the `DIFFERENT_WITNESS` package branch. Confirm whether 26's package path exposes the same reject-filter poisoning before deciding whether to port |

## 3C. Things verified to be **already equivalent** in 26 (not missing)

To avoid false positives:

- 26 already has `MaybeUpdateBestInvalid`, hardened checkpoint handling, fork-warning ignore below checkpoint, `nStakeModifier` `!fJustCheck` + dirty index, `FutureDrift` move, v2+ `coin.nTime=0`, `tx.nVersion` nTime guards, `MAX_STANDARD_WITNESS_SIZE` removal, `SCRIPT_VERIFY_TAPROOT` in standard flags, buried SegWit cleanup, `-rpcserialversion` removal, `CheckTxInputs` deterministic block time, next-block time passed to `CTxMemPool::check()` (`validation.cpp:3128-3130`), P2A removal where applicable, `nMaxReorganizationDepth` checkpoint, header-spam memory/replay/isolation, compact-block `vchBlockSig` fallback, GBT fPreSegWit/wtxid fix (`f1c04cdefb`), checkkernel mainnet template setup, BDB cleanup backports, SLIP-44 `/10h` (`scriptpubkeyman.cpp:2333`), and `wallet_descriptor` empty-passphrase text.
- 26's `ProcessNetBlock` `nFlags` vs `IsProofOfStake()` check is equivalent to 28's later change (`e5382dfbbf`), and 26's old `Misbehaving(*peer,1,...)` for `BLOCK_HEADER_SYNC` is what 28's `HEADER_SYNC_DISCOURAGEMENT_THRESHOLD{100}` commit was matching — 26 does **not** have that regression.

---

# 4. Bugs/flaws still present that were not in the prior fix lists

## 4A. 29.x-dev residual unguarded overflows

These survived `bb9e727107`/`6a9a5ec6e7` in the audit baseline `0f6742ba4c`:

1. **`simulaterawtransaction` unguarded CAmount arithmetic** — **FIXED on `v29.x-dev` by `c5bed1f8fe`** (CI list edit in `ci/blackcoin/run-tests.sh` currently uncommitted). Original issue at `src/wallet/rpc/wallet.cpp:738,744,758`:
   ```cpp
   changes -= new_utxos.at(outpoint);
   changes -= wallet.GetDebit(txin, filter);
   changes += new_utxos[COutPoint(hash, i)] = is_mine ? txout.nValue : 0;
   ```
   Decoded raw transactions can contain multiple outputs each up to `MAX_MONEY = INT64_MAX`; summing outputs to wallet-owned scripts can overflow signed `CAmount` (wrong `balance_change`, UB/sanitizer failure). This was reachable through a normal local RPC with arbitrary hex; now guarded with `CheckedAdd` and safe negation.

2. **Other missed aggregate sums in 29 — FIXED on `v29.x-dev` by `d7450566bb`** (original list retained for reference):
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

3. **`GetBalance` / receive.cpp — FIXED on `v29.x-dev` by `d7450566bb`**: `CachedTxGetCredit()`/`CachedTxGetDebit()` now assign directly; `TxGetCredit()`, `TxGetChange()`, and `CachedTxGetAvailableCredit()` use `CheckedAdd`; `GetBalance()` and `GetAddressBalances()` use `SaturatingAdd`.

## 4B. 26.2.2 / 28.4.2 concrete functional flaws already visible in source

- **avoid_reuse is effectively dead in 26/28** (details in 2B): `sendtoaddress` rejects `avoid_reuse`, `fundrawtransaction`/`send`/`sendall`/`walletcreatefundedpsbt` don't set `m_avoid_address_reuse`, `sendall` help lies, `wallet_avoidreuse.py` cannot pass. This is both a missing backport and a currently broken test/feature in both releases.
- **Silent staking stall with `avoid_reuse` wallet flag in 26/28** (P1): `GetStakeWeight()` and `CreateCoinStake()` call `GetBalance(wallet)` with default `avoid_reuse=true`, so used staked outputs disappear from balance/weight; 29 verified this on testnet (changelog `5c76ee454b`/`5b9d1f64af`). 29's fix explicitly returns 0 weight / refuses staking while the flag is set.
- **28.4.2 `wallet_sendall.py`/`wallet_avoidreuse.py` test mismatch** is the same argument mismatch as 26.2.2 (`test/functional/wallet_avoidreuse.py:19,216` vs `src/wallet/rpc/spend.cpp` `sendtoaddress` params); 28.4.2 test suite cannot pass that test unless the RPC arg is restored (29 restored it).
- **29 `sendall` help vs behavior in 26**: in 26/28 `sendall` says it will respect `avoid_reuse`, but `src/wallet/rpc/spend.cpp` never sets `coin_control.m_avoid_address_reuse` in `sendall` (only 29 added at `spend.cpp:1416`).
- **`GetStakeWeight` in 26/28 uses `GetBalance(wallet)` without lock**? 26's `GetStakeWeight` has no `LOCK(wallet.cs_wallet)` at start (28 added `LOCK(wallet.cs_wallet);` at line128); `getstakinginfo` calls it under `cs_wallet` but other callers (Qt `tryGetStakeWeight` takes lock; check) — 26 28 difference.
- **26 `GetPoSKernelPS` negative/overflow** verified: `int nStakesTime` + `if (nStakesTime)` -> negative double -> `uint64_t nNetworkWeight` conversion in `getstakinginfo` (`26 src/rpc/blockchain.cpp:98-131`, `wallet/rpc/staking.cpp:76`).
- **26 `getblocktemplate` boundary** `>` vs `>=` at `src/rpc/mining.cpp:655`; can return a PoW template at height where PoW is no longer allowed; 28 fixed with `>=` (`2d2e2e96eb`).

## 4C. 29-specific things verified to be **not** bugs (from earlier automated checks)

- `setWalletUnlockStakingOnly(unlock=true)` on an ineligible wallet sets `m_wallet_unlock_staking_only = false` **and calls `m_wallet->Lock()`** (`src/wallet/interfaces.cpp:537-545` in current HEAD), so it fails closed; it does not leave a spend unlock.
- `walletpassphrase(..., stakingonly=true)` **does** check `CanWalletStake()` at `src/wallet/rpc/encrypt.cpp:76-81` and throws `RPC_WALLET_ERROR` for ineligible wallets.
- AssumeUTXO sync diagnostics **are present** in current 29 HEAD (`src/wallet/rpc/backup.cpp:1646`, `src/wallet/rpc/transactions.cpp:921`).
- 29 CI already includes `compress_tests` (`ci/blackcoin/run-tests.sh:82`), `fee_rate`/`integer` (`:178-179`), and `wallet_sendall.py`/`wallet_avoidreuse.py` in both descriptor and legacy suites; `wallet_simulaterawtx.py` is staged as an uncommitted edit in `ci/blackcoin/run-tests.sh` (both modes, 33 SQLite / 43 total with BDB). The `sendall` test call is not commented in current HEAD.
- The earlier `util_tests/message_sign` and `message_verify` failures were test-vector mismatches (Bitcoin mainnet addresses and Bitcoin `MESSAGE_MAGIC` signatures), not runtime signing/verification bugs; `MESSAGE_MAGIC` is already `"BlackCoin Signed Message:\n"` and `MessageVerify`/`MessageSign` logic is correct. Fixed in `f817f9df28`; the same stale vectors also exist on 26.2.2 and 28.4.2 and may need porting later.

---

# 5. Recommended release actions

**For 29.5.0 (`v29.x-dev` current HEAD `f817f9df28` / `29.x`):**
1. DONE on `v29.x-dev` (pushed to `blackcoindev/v29.x-dev`): `86625be9aa` (scrypt helper rename, from `c5ebe53dcc`).
2. DONE on `v29.x-dev` (pushed to `blackcoindev/v29.x-dev`): `c5bed1f8fe` (`simulaterawtransaction` overflow guard + test), `d7450566bb` (all §4A aggregate overflow hardening + `SaturatingSub` tests), `f817f9df28` (Blackcoin message-signing and ParseMoney test vectors).
3. Ready to cherry-pick onto `29.x` release branch (still at `16d05b6a79`): `86625be9aa`, `c5bed1f8fe`, `d7450566bb`, `f817f9df28` (all code/test-only — zero CI or doc changes).
4. Optional uncommitted CI/doc edits left on `v29.x-dev`: `CHANGELOG.md`, `ci/blackcoin/Dockerfile`, and `ci/blackcoin/run-tests.sh` (note: local `CHANGELOG.md` draft still mentions old hashes `471dc08410` / `496e5c6d56` / `4b8249c71d` and should be updated if committed later).
5. No known residual §4A overflow items remain for 29.5.0; no consensus/sync changes pending.
6. If using `29.x` tip `16d05b6a79`, note that `src/` is identical to the audit baseline, but `29.x..v29.x-dev` also includes the intentional release-branch cleanup (`agent/`, `.github/workflows/ci-tests.yml`, Docker `:latest` tags, `README.md`, `doc/release-notes.md`, `libbitcoinconsensus.pc`, `share/examples/blackmore.conf`) plus the 2 whitepaper doc commits (`fbc3876807`, `0f6742ba4c`).

**For 28.4.3:**
- If cutting from `origin/28.x` tip `f7664c98ba`, the 11 post-28.4.2 commits are already present; still need:
  - `c5ebe53dcc` / `86625be9aa` (scrypt rename) — **not in 28.x tip**.
  - `c5bed1f8fe` (`simulaterawtransaction` overflow guard + test) and `d7450566bb` (remaining aggregate `CAmount` overflow hardening / `SaturatingSub`) — also apply to 28.4.3.
  - `f817f9df28` (Blackcoin `message_sign`/`message_verify` and `util_ParseMoney` test vectors).
  - all 29-only items in 2B: avoid_reuse/staking cluster, CAmount/overflow hardening, `a78abf`/`4abc`/`72efa`, `a0a1f7f`/`b765c7` chainparams/headerssync, `dd9d25c9b3` bump-fee crash, `15f49aef70` txversion help, etc.
- If cutting from tag `307c844edf`, additionally add the 11 commits listed at the top (descriptor/index/checkkernel stakeCache fixes).

**For 26.2.3:**
1. Backport 29-only items in 2B (avoid_reuse cluster is P1; CAmount hardening; nTime/compressor/leveldb; checkpoint/headerssync; `dd9d` bump-fee `.at()` crash; `15f49` txversion help; `e2ce` diagnostics; staking-only eligibility guard) plus `c5bed1f8fe` / `d7450566bb` (overflow hardening) and `f817f9df28` (stale Bitcoin test vectors).
2. Backport 28.4.2 items in 3A/3B: P2PK/P2PKH combine, persistent SignKey + checkkernel/burnwallet/lock-order/MTP fixes, staking start/stop + tip/window/search-interval fixes, `GetPoSKernelPS` negative-time fix, Qt WalletModel race/leak, `MaybeSendFeefilter` fixes, coinstatsindex pre-PoSv3 fix, GBT `>=`/longpoll fix, compact-block skip lock, getblock verbosity=0, optimizeutxoset address validation.
3. Do **not** expect `c5ebe53dcc` to need backport to 26 — 26 already has it.
4. Add/fix the 26 `wallet_avoidreuse.py` test wiring together with the RPC restore from 29 so it actually exercises the wallet flag instead of failing with unknown named parameter.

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
