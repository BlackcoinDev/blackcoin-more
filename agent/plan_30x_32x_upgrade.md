# Blackcoin More Upstream Catch-Up Plan: `30.x → 31.x → 32.x`

**Last Updated:** 2027-01-02
**Baseline:** Start from current `v29.x-dev` (after `9fc4eb061d` + narrow safety Batch 2 and release sync of `29.x` / `28.x`).
**Do NOT base on stale `origin/v30.x-dev` (`bb5fc3f37a`):** that branch is a single commit over the old `29.x` baseline and lacks all post-`ab3b6063d0` PoS, mempool, wallet, CI, and security work. Start fresh from current `v29.x-dev`.

---

## 1. Non-Negotiable Blackcoin Requirements

1. **Legacy BDB Wallet & Staking Support (Hard Requirement — Do NOT Merge `#28710` / `04a7a7a28c` As-Is)**
   - Upstream Bitcoin Core `30.0` removes not only writable BDB (`src/wallet/bdb.{h,cpp}`), but the **entire legacy wallet layer**: `salvage.{h,cpp}`, `LegacyScriptPubKeyMan`, legacy creation/loading/import/dump RPCs, legacy wallet-tool commands, `test_framework/bdb.py`, `FindBerkeleyDB`, and `depends/packages/bdb.mk`.
   - Blackcoin users hold long-lived legacy BDB `wallet.dat` files and stake directly with them (`src/wallet/staking.cpp:567` calls `wallet.GetLegacyScriptPubKeyMan()`). Forced migration is not acceptable; loading, staking, backup, restore, and opt-in migration of legacy BDB wallets must remain first-class.
   - **BDB RO parser version 9 + version 10 requirement:** Blackcoin's historical BDB lineage is **BDB 5.3** (old Blackcoin `v1.2.x` wallets, BTree metadata **version 9**) → **BDB 6.2.38** (current Blackcoin `v26+`/`v28+`/`v29+` wallets, BTree metadata **version 10**); Blackcoin never used BDB 4.8 (which is upstream Bitcoin Core's format). Upstream `30.x–32.x` retains a read-only parser (`BerkeleyRODatabase` in `src/wallet/migrate.cpp`) that accepts **only version 9** (`v32.2` `src/wallet/migrate.cpp:184-187`). Both **v9** (old `v1.2.x` BDB 5.3 wallets) and **v10** (current BDB 6.2.38 wallets) are required for real Blackcoin users, so Blackcoin must preserve its `version != 9 && version != 10` patch (`src/wallet/migrate.cpp:182`) alongside the `#34959` / `#35227` parser hardening (`e2b0984f99`, `dc3a2b9c3b`, `b2de59d486` — already backported in `54955da7eb` / `34d140319a`).
   - **Unnamed wallet support:** Upstream `v31+` (`5875a9c502` / `75b704df9d`) disallows unnamed wallet creation/restore. Keep unnamed legacy wallet loading/restore deliberate if old unnamed `wallet.dat` files remain supported.
   - **Implementation design required before merging `30.0`:** Maintain a clearly isolated Blackcoin BDB/legacy-wallet patch set (`bdb.{h,cpp}`, `salvage.{h,cpp}`, `LegacyScriptPubKeyMan`, legacy RPCs, `bdb.mk`, `FindBerkeleyDB.cmake`, `test_framework/bdb.py`, and CI BDB build/test matrix including `wallet_backup.py --legacy-wallet`, `wallet_restore_cleanup.py`, and an old-format `wallet.dat` staking fixture test).

2. **Hardened Checkpoints (`3c5d1a4681` / `#31649` in `30.0`)**
   - Upstream `30.0` removes checkpoints entirely.
   - Blackcoin hardened checkpoints (including `319,002`, `6,132,000` Protocol V3.2, and `6,165,000` Taproot in `src/kernel/chainparams.cpp`) are load-bearing PoS anti-long-range-attack and fork-rejection code across `chainparams.cpp`, `node/blockstorage.cpp`, and `validation.cpp`. **Keep checkpoints.**

3. **Consensus & Protocol Invariants**
   - Preserve PoS v3 / v3.1 / v3.2 rules, Scrypt PoW/PoS hashing, `nFlags`/`vchBlockSig`, compact-block coinstake prefill, v1 `nTime` / v2 no-`nTime` serialization, and Blackcoin chainparams.
   - **Taproot BIP9 deployment (`74f71c5054` / `#26201` in `32.0`):** Upstream removes BIP9 Taproot activation logic; Blackcoin still gates Taproot via `vDeployments[DEPLOYMENT_TAPROOT]` and tests historical activation. Decide explicitly whether to keep `DEPLOYMENT_TAPROOT` or convert to a fixed activation height only after verifying all regtest/testnet/mainnet historical paths.
   - **BIP323 (`32.0`/`32.2`) & BIP54 Murch–Zawy (`32.2`):** Review BIP323 versionbits semantics against Blackcoin block versions (`nVersion`), and explicitly **skip/disable** BIP54's `GetMinimumTime()` miner rule (Blackcoin retargets every block via EMA and intentionally keeps GBT `mintime = MTP + 1`).

---

## 2. Major Upstream Architectural & Policy Decisions (`30.x → 32.x`)

Each upstream milestone introduces breaking changes that require an explicit **Keep Blackcoin**, **Adopt Upstream**, or **Adapt** decision before merging:

| Target | Upstream Change | Conflict with Blackcoin | Planned Decision / Action |
| :--- | :--- | :--- | :--- |
| **`30.0`** | `#28710` (`04a7a7a28c`) Remove BDB & legacy wallet layer | Breaks legacy BDB staking wallets (`staking.cpp:567`) | **Keep Blackcoin BDB/legacy layer** (see §1.1); preserve BTree v9+v10 in `migrate.cpp`. |
| **`30.0`** | `#31649` (`3c5d1a4681`) Remove checkpoints | PoS long-range / double-fee fork defense relies on checkpoints | **Keep checkpoints** in `chainparams.cpp`, `blockstorage.cpp`, `validation.cpp`. |
| **`30.0`** | `#32406` (`9f36962b07`) Multiple `OP_RETURN` & `MAX_OP_RETURN_RELAY` → 100k; v3/TRUC wallet support (note: `#33106` / `9dd7efc8c3` fee-lowering already landed in `v29.1` and is handled by Blackcoin's existing `v29` policy guard) | Blackcoin M-03 keeps single `OP_RETURN` + 223-byte cap, `TX_MAX_STANDARD_VERSION = 2`, `100 sat/vB` floor, no RBF/TRUC/P2A | **Keep Blackcoin policy** (single `OP_RETURN` 223B, `100 sat/vB` floor, TRUC/P2A disabled) unless explicitly changed by community/dev consensus. |
| **`30.0`** | `#30469` (`1861030bea`) `CoinStatsIndex` DB path `indexes/coinstats` → `indexes/coinstatsindex` + `arith_uint256` totals + mandatory rebuild | Blackcoin keeps `indexes/coinstats` (`src/index/coinstatsindex.cpp:152`) and 14-field PoS `DBVal` (`total_coinstake*`) | **Adopt `arith_uint256` + new path** while porting Blackcoin's `total_coinstake_amount` / `total_coinstake_input_amount` & pre-PoSv3 accounting; document mandatory index rebuild in release notes. |
| **`30.0`** | Qt 6 migration; IPC / `bitcoin` wrapper / `libexec` layout | Blackcoin is Qt 5.15 with legacy `WITH_MULTIPROCESS` | **Adopt Qt 6** (update depends, CI, macOS/Linux/Windows builds, and staking Qt widgets); evaluate `blackmore` wrapper / IPC packaging separately. |
| **`31.0`** | Cluster mempool (`txgraph`) | Removes ancestor/descendant limits & CPFP carveout; rewrites RBF/TRUC/policy/miner chunking | **Major design milestone:** adapt `txgraph` / block assembler to Blackcoin's disabled RBF/TRUC/ephemeral dust and fixed-fee PoS/PoW mining (`CreateNewBlock` / coinstake assembly), keeping M-03/M-04/M-05/M-08 invariants intact. |
| **`31.0`** | Remove `settxfee` / `-paytxfee` & fee-estimator changes | Blackcoin uses fixed minimum fee floor (`100 sat/vB`); verify wallet RPC/GUI compatibility | **Evaluate** keeping or deprecating cleanly with clear release notes for staking/wallet users. |
| **`32.0`** | `#26201` (`74f71c5054`) Remove BIP9 Taproot deployment; BIP323 versionbits | Blackcoin still uses `DEPLOYMENT_TAPROOT` and custom PoS block version bits | **Audit carefully** before dropping `DEPLOYMENT_TAPROOT`; verify BIP323 bitmask compatibility with PoS block versions. |
| **`32.1`** | PSBTv2 default; libevent → custom HTTP server | RPC/PSBT callers & custom build deps | **Adopt** custom HTTP server (simplifies depends) and PSBTv2 default; re-verify Blackcoin v1 `nTime` / v2 PSBT serialization & signing tests. |
| **`32.2`** | BIP54 Murch–Zawy `GetMinimumTime()` miner rule; `txindex` format / `txospenderindex`; `30–32` AssumeUTXO / pruning / coins-overlay refactors | Blackcoin EMA per-block retarget (`mintime = MTP + 1`); AssumeUTXO & pruning disabled | **Disable BIP54 `GetMinimumTime()`**; keep AssumeUTXO/pruning disabled; check `txindex` migration/rebuild notes and coins-overlay `Coin.fCoinStake`/`Coin.nTime` preservation. |

---

## 3. Code-Fix Accounting (What Was Backported vs. Deferred to `30.x → 32.x`)

### 3.1 Already Backported to `v29.x-dev` and `v28.x-dev`

- **Batch 1 (`v29.x-dev` `54955da7eb`, `v28.x-dev` `34d140319a`):**
  - `-walletnotify` / literal `util::ReplaceAll()` (`b811aeabad` / `469b0e59a2` + `1f9dfabef6`)
  - BDB RO parser hardening (`e2b0984f99`, `dc3a2b9c3b`, `b2de59d486`; v9+v10 preserved)
  - `TxDownloadManager` owned RNG (`80eaa6cabf`) + mined-parent orphan reconsideration (`9cc7dc50bd`) (`v29.x-dev`)
  - `HeadersSyncState` lagging-clock guard (`58dfcf29f6` / `ff3e2e4ebd`)
  - `-nosettings` crash (`013b0b2de4`), `PSBTInputSignedAndVerified` off-by-one (`2f5b1c5f80`), `gethdkeys(private=true)` partial-xprv (`6e3a0afc2f`), `AutomaticCoinSelection` precedence (`0026b330c4`), `descriptor.cpp` `Clone()` UB (`f2f0a0ca4c`, `v29.x-dev`)
- **Narrow Safety Batch 2 (applied to both `v29.x-dev` and `v28.x-dev`):**
  - `28a41e61ab` — `ProcessOrphanTx()` at most one orphan per call (CVE-2024-52914 residual)
  - `acf50233cd` — remove wrong `BaseIndex::Rewind()` `assert(current_tip == m_best_block_index)`
  - `290526bc6d` — `CWallet::RemoveTxs()` erase only removed txid from `mapTxSpends`
  - `af99643454` — skip `BlockConnected()` orphan/recently-confirmed filter work during IBD
  - `6b58eb6d51` — `BlockManager::AddUnlinkedBlock()` deduplication & `CheckBlockIndex()` duplicate assert

### 3.2 Deferred Upstream Fixes (Arrive with `30.x → 31.x → 32.x` — Verify During Merge)

Track this list explicitly during each upstream merge pass so none are lost during conflict resolution (especially in Blackcoin-modified wallet, RPC, validation, and P2P files):

#### Wallet Encryption & Passphrase Safety
- `cf36df070b` (`v32.2`) + master series `8b23fa4773`, `2daa2f94f4`, `5bc0be16fe`, `6d2414542b`, `593554622e`: `EncryptWallet()` / `ChangeWalletPassphrase()` error checks, lock-state preservation on failure, avoiding in-memory key-map mutation before DB commit (`src/wallet/wallet.cpp`, `src/wallet/scriptpubkeyman.cpp`).

#### BDB / Legacy Migration Safety & Edge Cases
- `0e8f70a863` (`#34193`, master): failure-safe `MigrateToSQLite()` (temp DB, journal check, backup restore on exception, non-writable wallet handling) — **must integrate cleanly with Blackcoin's retained writable BDB layer**.
- `fd44d48b24` (`#34198`, `v32.2`): ancient BDB wallet migration when `BESTBLOCK` locator is absent.
- `b789907346` / `0f602c5693` (`v30.x`): watch-only / empty legacy wallet migration should not create fresh spendable descriptor wallets or crash.
- `70f1c99c90` / `f6ee59b6e2` (`v30.x`): backup path handling for path-named wallets during migration.
- `af041c4057` (`v32.0`): rewrite local tx records after in-memory migration mutation.
- `0301c758ea` (`v32.0`): duplicate HD-chain seed migration fix.

#### Wallet, Descriptor & RPC Hardening
- `5e77072fa6` / `f3bf63ec4f` (`#34451`, `v32.0`): `gettxoutsetinfo()` stale `pindex` race after unlock.
- `544c15ff4e` (`#34759`, `v31.0`): `walletdb` one-shot pubkey/privkey hashing to avoid leaking secret key material through heap vectors.
- `654a92a9d3` (`#36344`, master): `sendall` reject duplicate inputs.
- `3983b5823b` (`#36339`, master): `listtransactions` signed int overflow in `nCount + nFrom` / slice arithmetic.
- `acdb326934` (`#35989`), `457c9e8999`, `867ad9bffb` (master): `importdescriptors` range `2^31 - 1` overflow / keypool top-up overflow.
- `2b0dc0d228` (`#34544`, `v32.0`): `GetWalletPath()` reject unnormalized `./..` components and root path.
- `e36c4b76e1`, `264555af3c` (`v32.2`/master): `ParseHDKeypath()` reject `>= 2^31` and descriptor range counter overflow.
- `bab030a6fe` (`#35859`, `v32.0`): BIP32/KDF iteration count hardening (`crypter.cpp`, `wallet.cpp`).
- `bc0090f1d6` (`#34176`, `v32.0`): non-writable SQLite DB directory check.
- `d25470d992` (`#35975`, `v32.0`): `CWalletTx::SyncMetaData()` malleated-variant cleanup.
- `7e19ce200b`: `descriptorprocesspsbt` verify all inputs instead of relying only on `PSBTInputSigned()`.
- `1fca81960a`: `decodepsbt` sighash type truncation.
- `7b15e2cb44`: descriptor `KeyCompare()` false hardened-key collision.
- `fef99e6563`: Qt RPC console OOB on empty argument frame.
- `4200f8163a`: negative `CFeeRate::ToString()` formatting.

#### Validation, P2P, Compact Block & Infrastructure Hardening
- `256482ab56` (`v32.0`): `AcceptBlock()` avoid passing block-validation `state` into `FlushStateToDisk()`.
- `d7c9d6c291`: `CCoinsViewCache::AddCoin()` `cachedCoinsUsage` underflow before overwrite check.
- `326292c00b` (`#36906`, master): P2P deserialization memory amplification on empty-input/output transactions.
- `9c5dd2926a`, `8313591715`: reject unsolicited `CMPCTBLOCK` from non-HB / non-`SENDCMPCT` peers.
- `2d0dce0af5`: `SENDCMPCT` reject first-integer values `> 1` with `Misbehaving`.
- `6aa5d8d948`: compact-block `extra_count` miscount on collided transactions.
- `28641fd195`: reject empty `GETBLOCKTXN`.
- `9871fb726c`: reject filtered-block `INV` before fetching when bloom is disabled.
- `65a10fc3c5`: strict monotonicity assertion for `BlockTransactionsRequest` indexes.
- `4afbabdcef` (`v32.0`): handle `RLIM_INFINITY` fd limit cleanly on startup (`fs_helpers.cpp`).
- `167df7a98c`: shutdown use-after-free via `CConnman::m_reconnections` semaphore grants.
- `45930a7941`: catch HTTP handler exceptions to prevent worker/process termination.
- `ca00827fab` / `0654511e1b`: atomic settings write/rename failure safety.

### 3.3 Intentionally Not Adopted
- `5875a9c502` / `75b704df9d` (`v31+`): disallows unnamed wallet creation/restore (conflicts with legacy unnamed `wallet.dat` support).
- Upstream `v32.2` `MempoolRejectedTx` erasing `TX_RECONSIDERABLE` orphans: Blackcoin intentionally retains `TX_RECONSIDERABLE` orphans at `src/node/txdownloadman_impl.cpp:519-525` (see `agent/MempoolPath.md`).

---

## 4. Open Blackcoin-Specific Backlog (Separate from Upstream Merges)

- **`agent/PreSyncHeaderOptimization.md` Options 1–3:** 6 IBD/peer-eviction/Scrypt header-sync bugs remain unimplemented.
- **`POS-03`, `MEM-1`, `H2c`:** documented deferred PoS/mempool audit items.
- **Test coverage gaps:**
  - ✅ Non-BDB `BaseIndex::Rewind(nullptr)` genesis-restart regression test added as `_test_restart_after_chainstate_reset()` in `test/functional/feature_coinstatsindex.py` (runs in `v29` `FUNCTIONAL_TESTS_SQLITE` on every `WITH_BDB=OFF` CI job).
  - ✅ Blackcoin port of `test/functional/p2p_ibd_txrelay.py` with `af99643454` IBD-skip recently-confirmed filter regression check (added to `v29` `FUNCTIONAL_TESTS_SQLITE` CI).
  - ✅ `v26.2.2` BDB 6.2.38 (BTree v10) encrypted regtest fixture (`test/functional/data/wallet_v26_bdb62_encrypted.dat`, 24 KB) covered by both `test/functional/wallet_legacy_v26_fixture.py` (writable BDB load, staking-only unlock, spend, backup/restore, migration; `FUNCTIONAL_TESTS_BDB`) and `test/functional/wallet_migrate_bdb_ro.py` (`WITH_BDB=OFF` `BerkeleyRODatabase` RO parser migration; `FUNCTIONAL_TESTS_SQLITE`).
  - ❌ **Still open — historical `v1.2.x` BDB 5.3 (BTree v9) fixture:** generate a dummy regtest `wallet.dat` from a real Blackcoin `v1.2.x` binary (BDB 5.3, BTree v9; no compiled `v1.2.x` binary currently on disk) and extend both `wallet_migrate_bdb_ro.py` and the writable BDB fixture test to cover v9 (`v1.2.x`) alongside v10 (`v26.2.2`).
- **Optional post-`#30469` optimization:**
  - `agent/CoinStatsIndexOptimization.md` sync-speed optimizations (batch inversion / LevelDB cache / batched writes) if needed after `#30469`.

---

## 5. Recommended Merge Sequence

1. **Freeze & ship `v29.5.0` / `v28.4.3`** after live testnet/mainnet checks and release-branch sync (`v29.x-dev → 29.x`, `v28.x-dev → 28.x`).
2. **Branch `v30.x-dev-fresh` from synced `v29.x-dev`** (retire stale `origin/v30.x-dev` `bb5fc3f37a`).
3. **Stage 1 (`29.5 → 30.x`):** Merge upstream `30.x`, re-apply/preserve BDB+legacy wallet layer (§1.1), checkpoints (§1.2), Blackcoin policy (§2), Qt 6, and `#30469` PoS `CoinStatsIndex`; run full unit + SQLite + BDB + Qt + fuzz CI.
4. **Stage 2 (`30.x → 31.x`):** Adapt cluster mempool (`txgraph`) to Blackcoin's fixed-fee non-RBF/non-TRUC PoS/PoW model; verify fee/wallet RPCs and all mempool/package tests.
5. **Stage 3 (`31.x → 32.x`):** Audit Taproot BIP9 / BIP323, disable BIP54 `GetMinimumTime()`, adopt custom HTTP server & PSBTv2, reconcile `txindex`/coins-overlay, and check off every deferred fix in §3.2.
