# Blackcoin More 29.5.0 — Complete Mempool Path: Submission → Mempool → Block

> **v29.5.0 audit (2027-01-02):** Re-verified through `v29.x-dev` `ddace50e82` (code HEAD `c634761dda`; initial audit baseline `741fda8c95`). Unprefixed source line anchors in this document refer to **`v29.x-dev` (`ddace50e82`)**, not `v28.x-dev` (unless explicitly prefixed `v28.x-dev`). The v29.5 merge brought in the upstream `TxDownloadManager` P2P download state machine and the changeset-based mempool insertion (`ChangeSet::Apply()` / `addNewTransaction()`), replacing the older `TxRequestTracker`/`addUnchecked()` descriptions. Pre-v29 line references and issue dispositions are retained as historical notes where useful; current line references and statuses are updated throughout this document.

## High-level flow

```text
RPC / wallet / P2P / package
        │
        ▼
ProcessTransaction() / ProcessNewPackage()
        │  (cs_main held)
        ▼
AcceptToMemoryPool() → MemPoolAccept
        │
        ├─ PreChecks()          context, standardness, conflicts, inputs, time/locktime, fees, limits
        ├─ PolicyScriptChecks() standard script flags
        ├─ ConsensusScriptChecks() current block script flags + signature cache
        │
        ├─ test_accept? → return result without insertion
        │
        └─ FinalizeSubpackage() → ChangeSet::Apply() → CTxMemPool::addNewTransaction()
                         LimitMempoolSize() (expiry + trim)
                         TransactionAddedToMempool signal
        │
        ▼
Mempool resident
        │
        ├─ relay / unbroadcast tracking / reorg handling / eviction
        │
        ▼
BlockAssembler::CreateNewBlock()
        │  addPackageTxs() picks highest ancestor-feerate packages
        │  TestPackage() / TestPackageTransactions()
        │  SortForBlock() → AddToBlock()
        │  coinbase (+ coinstake for PoS) + witness commitment
        ▼
Mining / PoS staking → ProcessNewBlock()
        │
        ▼
ConnectBlock() → m_mempool->removeForBlock()
```

---

## 1. Entry points — who asks to enter the mempool?

### Single transactions

- **`sendrawtransaction` RPC** — `src/rpc/mempool.cpp:41-105`
  - Decodes the raw tx.
  - Checks unspendable outputs against `maxburnamount` (`src/rpc/mempool.cpp:82-85`).
  - Computes `maxfeerate` as `CFeeRate(maxfeerate).GetFee(vsize)`.
  - Calls `BroadcastTransaction(..., max_raw_tx_fee, relay=true, wait_callback=true)`.
- **Wallet** — `CWallet::CommitTransaction()` (`src/wallet/wallet.cpp:2487-2533`)
  - Calls `AddToWallet()` **before** trying to enter the mempool.
  - Calls `SubmitTxMemoryPoolAndRelay()` (`src/wallet/wallet.cpp:2173-2201`; retry path `MaybeResendWalletTxs()` `:2293-2300`).
  - That calls `broadcastTransaction` through the wallet chain interface.
  - **Important (M-07 fixed, `ea79c795a0` / `57ea7276a7`):** if the mempool rejects the tx, `CommitTransaction()` still keeps the wallet tx persisted (for retry/abandon) rather than rolling it back, **logs** the failure, populates `*err_out`, and returns `false`. All 4 RPC call sites in `src/wallet/rpc/spend.cpp` (`:110`, `:164`, `:323`, `:491`) throw `RPC_WALLET_ERROR` (`-4`) with the persisted txid and broadcast reason.
- **`BroadcastTransaction()`** — `src/node/transaction.cpp:34-124`
  1. Checks whether an output already exists in the UTXO set (`ALREADY_IN_UTXO_SET`).
  2. If a tx with the same txid is already in the mempool, does not resubmit it; it may reannounce it.
  3. If `max_tx_fee > 0`, first runs `ProcessTransaction(tx, test_accept=true)` to reject absurd-fee transactions (`MAX_FEE_EXCEEDED`).
  4. Runs the real `ProcessTransaction(tx, test_accept=false)`.
  5. If accepted and relay enabled, calls `AddUnbroadcastTx(txid)` (`txmempool.h:694-700`).
  6. When `wait_callback=true`, waits for the validation-interface queue so wallet/caller state is updated before returning.
  7. Releases `cs_main`, then calls `peerManager->RelayTransaction(txid, wtxid)`.

### P2P transactions

- **Incoming `TX` message** — `src/net_processing.cpp:4564-4646`
  - Ignored while in IBD (`4567-4569`).
  - Decodes with `TX_WITH_WITNESS` (`4573`).
  - Logs transactions creating outputs with witness version `> 1` (`4586-4598`); this is diagnostic logging, not the rejection point.
  - Delegates download/orphan/package tracking to `m_txdownloadman.ReceivedTx()` (`txdownloadman_impl.cpp:372-535`; orphan request/insertion logic `:372-527`); if it says not to validate, forcerelay peers may still get a reannouncement.
  - Calls `m_chainman.ProcessTransaction(ptx)` and dispatches through `ProcessValidTx()` / `ProcessInvalidTx()` / `ProcessPackageResult()` (`net_processing.cpp:3299-3416`).
  - **Valid:** `ProcessValidTx()` (`3326-3345`) notifies `m_txdownloadman.MempoolAcceptedTx()`, relays, and records replacements as compact extra transactions.
  - **Missing inputs:** `TxDownloadManagerImpl::MempoolRejectedTx()` (`txdownloadman_impl.cpp:372-530`) handles orphan requests, rejects/limits, and `ForgetTxHash()` / `ForgetTxHashOfType(GenTxid::Wtxid(...))` (`:343-344,499,512`).
  - **Invalid:** `ProcessInvalidTx()` (`3299-3325`) / `MempoolRejectedTx()` update reject filters: `TX_CONFLICT` is excluded from reject filters (`:494-498`), `TX_WITNESS_STRIPPED` avoids compact extra txs, and `TX_RECONSIDERABLE` is placed in the reconsiderable filter and triggers `Find1P1CPackage()` (`:307-336,446-486`).
  - **Fee-reconsiderable failure / package result:** 1p1c packages are evaluated and results processed by `ProcessPackageResult()` (`net_processing.cpp:3347-3416`), including `DIFFERENT_WITNESS` cleanup via `MempoolDifferentWitnessTx()` (`txdownloadman_impl.cpp:351-355`), `TX_RECONSIDERABLE` skipping `ProcessInvalidTx()` (`c008b24d3a`), and `MEMPOOL_ENTRY` cleanup via `MempoolAcceptedTx()` (`5e1c5cfb04`); `Find1P1CPackage()` also skips/erases already-in-mempool orphans by txid (`2c530ec81f`).

### Packages

- **`testmempoolaccept` RPC** — `src/rpc/mempool.cpp:108-255`
  - Single tx uses `ProcessTransaction(test_accept=true)`.
  - Multiple txs use `ProcessNewPackage(test_accept=true)`, which calls `AcceptMultipleTransactions` without inserting.
- **`submitpackage` RPC** — `src/rpc/mempool.cpp:922-1122`
  - Requires 2..`MAX_PACKAGE_COUNT` (`src/policy/packages.h:19`) txs and `IsChildWithParentsTree(txns)` (`1014-1016`).
  - Calls `ProcessNewPackage(test_accept=false)`.
  - Then calls `BroadcastTransaction(..., max_tx_fee=0, relay=true, wait_callback=true)` for each tx that made it into the mempool (`944-960`).
- **P2P package relay** — only 1-parent-1-child package discovery in this code (`src/node/txdownloadman_impl.cpp:307-330`; evaluation/results in `net_processing.cpp:3299-3408`).

---

## 2. Entry into the validation core

### `ProcessTransaction()`

`src/validation.cpp:4673+`

```cpp
ChainstateManager::ProcessTransaction(tx, test_accept)
  → AcceptToMemoryPool(active_chainstate, tx, GetTime(),
                       bypass_limits=false, test_accept)
  → active_chainstate.GetMempool()->check(...)
```

`ProcessTransaction` requires `cs_main` to be held. It calls `AcceptToMemoryPool()` with:

- `bypass_limits = false`
- `test_accept` as requested
- `m_pool.check(coins_tip, spendheight, consensus, nBlockTime)` afterward (if `-checkmempool` is enabled) to validate internal mempool consistency (`txmempool.h:455`, `txmempool.cpp:695`; callers `validation.cpp:3176,4621`).

### `AcceptToMemoryPool()`

`src/validation.cpp:1692-1719`

- Builds an `ATMPArgs::SingleAccept(...)` set.
- Creates `MemPoolAccept(pool, active_chainstate)` and runs `AcceptSingleTransaction()`.
- On failure, removes newly added coin-cache entries (`coins_to_uncache`).
- Flushes chainstate periodically.
- Returns a `MempoolAcceptResult` with either success data (`vsize`, base fees, effective feerate, wtxids) or a `TxValidationState` rejection reason.

### `MemPoolAccept::AcceptSingleTransaction()`

`src/validation.cpp:1246-1319`

1. Acquires `m_pool.cs`.
2. `PreChecks()` — cheap policy/context checks.
3. Checks `m_client_maxfeerate` against modified fees/vsize.
4. No RBF check: Blackcoin has replacement disabled.
5. `PolicyScriptChecks()`.
6. `ConsensusScriptChecks()`.
7. If `test_accept`: returns success without inserting.
8. `FinalizeSubpackage()` — applies the staged `ChangeSet` via `ChangeSet::Apply()` to insert into the mempool.
9. Emits `TransactionAddedToMempool` if signals are wired.
10. Returns success.

`ProcessTransaction` does **not** add a tx to the mempool if it fails any step before `FinalizeSubpackage()`.

---

## 3. `PreChecks()` — the main mempool admission filter

`src/validation.cpp:835-1074`

This is the heart of admission. Order matters because the code does cheap checks before script execution.

### 3.1 Transaction time model

```cpp
int64_t nTimeTx = (int64_t)tx.nTime;
if (!nTimeTx && static_cast<int32_t>(tx.version) >= 2)
    nTimeTx = GetAdjustedTimeSeconds();
```

`validation.cpp:802-805`

- On Blackcoin, **v1 transactions serialize `nTime`**; v2+ do not.
- If a v2+ tx has `nTime == 0`, the current adjusted time is used as the logical transaction time for checks such as future drift and pre-V3.2 fee rules.
- Signed comparison is used so high-bit versions preserve the 26.2-compatible interpretation.

### 3.2 Structural and contextual checks

`CheckTransaction(tx, state)` (`800-802`) checks basic transaction validity.

Rejected immediately:

- **Coinbase** — only valid in a block (`804-806`).
- **Coinstake** — only valid in a block (`validation.cpp:815-817`). PoS coinstakes never enter mempool.
- **Witness before SegWit activation** — `no-witness-yet` (`817-821`).
- **Non-standard** if `require_standard` and `IsStandardTx()` fails (`822-824`).
  - `IsStandardTx()` (`src/policy/policy.cpp:107-178`) checks:
    - tx version range (`version > TX_MAX_STANDARD_VERSION` / `< 1`);
    - weight limit;
    - scriptSig size and push-only;
    - outputs: standard script, dust, bare multisig, OP_RETURN limits.
  - `IsStandard()` rejects `TxoutType::WITNESS_UNKNOWN` (`src/policy/policy.cpp:101-103`), so unknown witness versions and non-32-byte v1 outputs are rejected at mempool policy. P2A is disabled in Solver and falls into `WITNESS_UNKNOWN`.
- **Too-small** — non-witness serialized size `< MIN_STANDARD_TX_NONWITNESS_SIZE` (`823-825`).
- **Finality** — `CheckFinalTxAtTip()` uses next block height `tip.Height()+1` and tip median time past (`827-832`).
- **Future timestamp** — `nTimeTx > FutureDrift(...)` gives `time-too-new` (`validation.cpp:836-840`).
  - `FutureDrift()` (`validation.cpp:156-168`): Protocol V2 allows 15 seconds; pre-V2 allows 10 minutes; regtest PoW exception allows 24 hours. Since `db915c446a`, `CheckBlock()` also passes `consensusParams`.

### 3.3 Duplicate and conflict checks

- Exact wtxid in mempool: `txn-already-in-mempool` (`validation.cpp:842-844`).
- Same txid but different witness/wtxid: `txn-same-nonwitness-data-in-mempool` (`845-849`).
- Conflict with any mempool tx spending the same outpoint:
  - `m_pool.GetConflictTx(txin.prevout)` (`851-859`).
  - **Blackcoin RBF is disabled:** conflicts return `txn-mempool-conflict`; there is no replacement logic.
- `Workspace` and `SubPackageState` contain RBF fields only as compiler/upstream remnants; `ReplacementChecks` and package RBF are omitted (`644`, `682`, `1018`, `1040`, `1115`, `1245`, `1336`).

### 3.4 Input lookup and coins view

`validation.cpp:861-895`

- `m_view` is backed first by `m_viewmempool` (`CCoinsViewMemPool`), which resolves both confirmed UTXO coins and outputs of mempool transactions.
- For each input:
  - If the coin is not in the UTXO cache, its outpoint is recorded in `coins_to_uncache` (for failed-submission cleanup).
  - If `m_view.HaveCoin()` is false:
    - If the tx is already known in the UTXO cache by txid, returns `txn-already-known`.
    - Otherwise returns `bad-txns-inputs-missingorspent` (`TX_MISSING_INPUTS`), which is what leaves a P2P tx in the orphanage.
- Ensures the best block backing the coins view equals the active chain tip (`892`).
- Switches `m_view` backend back to dummy so later code cannot silently read uncached coins (`887-890`).

### 3.5 Locktime / relative locktime

`validation.cpp:897-905`

- `CalculateLockPointsAtTip()` computes BIP68 lock points for inputs.
- `CheckSequenceLocksAtTip()` checks they can be satisfied by the next block.
- Failure: `TX_PREMATURE_SPEND` / `non-BIP68-final`.

### 3.6 Consensus input/value/fee checks

`validation.cpp:912-919`

```cpp
const int64_t nMempoolBlockTime =
    tip ? std::max(tip->GetBlockTime() + 1, GetAdjustedTimeSeconds())
        : GetAdjustedTimeSeconds();

Consensus::CheckTxInputs(tx, state, m_view,
                         chain.Height() + 1,
                         ws.m_base_fees,
                         consensus,
                         nMempoolBlockTime)
```

`Consensus::CheckTxInputs()` (`src/consensus/tx_verify.cpp:166-234`, explicit `const Consensus::Params& consensus` since `e81518f389`) checks:

- Inputs exist.
- v2+ logical time uses block time if supplied.
- **Coinbase/coinstake maturity** under Protocol V3.1/V3.2 (`nCoinbaseMaturity`).
- Input values and range.
- `value_in >= value_out` for non-coinstake.
- Fee range.
- **Protocol V3.1 minimum fee**:
  ```cpp
  if (consensus.IsProtocolV3_1(nRuleTime) &&
      txfee_aux < GetMinFee(tx, nRuleTime, consensus))
      return TX_CONSENSUS, "bad-txns-fee-not-enough";
  ```
  (`src/consensus/tx_verify.cpp:228`)

Then `PreChecks()` repeats the same minimum-fee rule explicitly at `validation.cpp:922-924` using `nFeeRuleTime`:

```cpp
const int64_t nFeeRuleTime =
    consensus.IsProtocolV3_2(nMempoolBlockTime) ? nMempoolBlockTime : nTimeTx;
if (consensus.IsProtocolV3_1(nFeeRuleTime) &&
    ws.m_base_fees < GetMinFee(tx, nFeeRuleTime, consensus))
    return TX_CONSENSUS, "bad-txns-fee-not-enough";
```

#### Blackcoin fee floor

`GetMinFee()` (`src/consensus/minfee.cpp:18-45`, declared `src/consensus/tx_verify.h:83-84`):

- Under Protocol V3.1:
  - `nBytes <= 100`: `MIN_TX_FEE = 10000` sat
  - otherwise: `CFeeRate(TX_FEE_PER_KB).GetFee(nBytes)`
  - `TX_FEE_PER_KB = 100000` sat/kvB = **0.001 BLK/kvB**
- Also includes a size-truncation guard (`minfee.cpp:26-29`) and `MoneyRange` clamp (`:41-43`).
- Otherwise uses `DEFAULT_MIN_RELAY_TX_FEE = 100000` sat/kvB.
- `MIN_TX_FEE{10000}` and `TX_FEE_PER_KB{100000}` are in `src/consensus/consensus.h:38-39` (previously `validation.h`).

### 3.7 Standardness of inputs/witnesses and sigops

- `AreInputsStandard(tx, m_view)` (`validation.cpp:927-929`):
  - Rejects non-standard previous output types, including `WITNESS_UNKNOWN`.
  - Computes P2SH sigops and enforces `MAX_P2SH_SIGOPS`.
- `IsWitnessStandard(tx, m_view)` (`validation.cpp:931-934`):
  - Checks witness stack/program standardness for P2WSH / nested P2SH, etc.
- `GetTransactionSigOpCost(tx, m_view, STANDARD_SCRIPT_VERIFY_FLAGS)` (`validation.cpp:937`).
- Rejects `nSigOpsCost > MAX_STANDARD_TX_SIGOPS_COST` (`validation.cpp:961-963`).

### 3.8 Constructing the mempool entry

`validation.cpp:939-959`

- `ws.m_modified_fees = ws.m_base_fees`; applies any `prioritisetransaction` delta via `m_pool.ApplyDelta(hash, ws.m_modified_fees)` (`930-931`).
- Tracks whether the tx spends a coinbase or coinstake output (`fSpendsCoinbase`, `935-942`) so reorgs can recheck maturity.
- Creates `CTxMemPoolEntry` with:
  - tx ref
  - base fee
  - accept time
  - tip height
  - pool sequence number (0 for `bypass_limits` reorg resurrection)
  - `fSpendsCoinbase`
  - sigop cost
  - lock points
- `ws.m_vsize = entry->GetTxSize()` (virtual size, witness-discounted).

### 3.9 Fee-rate and mempool policy checks

`validation.cpp:966-980`

1. **Individual min relay fee** unless `bypass_limits`:
   - `modified_fees < min_relay_feerate.GetFee(vsize)` → `TX_MEMPOOL_POLICY`, `"min relay fee not met"`.
   - Cannot be bypassed by package fee aggregation (`956-965`).
2. **`CheckFeeRate()`** unless `bypass_limits` and unless package-feerate mode:
   - `GetMinFee(package_size, GetAdjustedTimeSeconds())` (Blackcoin fixed fee formula)
   - `min_relay_feerate.GetFee(package_size)`
   - Failure returns `TX_RECONSIDERABLE`, `"min fee not met"` or `"min relay fee not met"`.

`CheckFeeRate()` is at `validation.cpp:771-785`; fee-rate checks are at `:1025-1028`.

### 3.10 Ancestor/descendant limits

`validation.cpp:981-1021`

- Defaults from `src/policy/policy.h:60-67`:
  - max 25 ancestors
  - max 25 descendants
  - ancestor/descendant size limits 101 kvB each
- `CalculateMemPoolAncestors()` checks the tx + all in-mempool ancestors against limits.
- If it fails, Blackcoin allows the upstream **CPFP carve-out** fallback when `m_allow_carveouts` is true (`980-1010`):
  - tx vsize ≤ `EXTRA_DESCENDANT_TX_SIZE_LIMIT` (10,000)
  - at most 2 ancestors including itself
  - parent at descendant limit allowed one extra descendant slot
- Otherwise returns `tx-mempool-policy` / `"too-long-mempool-chain"`.

### 3.11 RBF/TRUC disabled

Blackcoin has explicit omissions:

- `MemPoolAccept::ReplacementChecks` omitted (`validation.cpp:1018`).
- `SingleTRUCChecks` omitted (`1013`).
- package RBF omitted (`1040`).
- Workspace conflict/replacement fields commented out (`644`).
- In `FinalizeSubpackage()` no conflict eviction is possible; it asserts the changeset has no removals (`validation.cpp:1119-1121`).
- In `AcceptSingleTransaction()` no replacement call (`validation.cpp:1325`).
- In `AcceptPackage()` no package RBF (`validation.cpp:1119-1123,1325`).

---

## 4. Script validation

### 4.1 Policy script checks

`MemPoolAccept::PolicyScriptChecks()` — `validation.cpp:1103-1124`

- Runs `CheckInputScripts()` with `STANDARD_SCRIPT_VERIFY_FLAGS`.
- `STANDARD_SCRIPT_VERIFY_FLAGS` (`src/policy/policy.h:112-125`) includes:
  - P2SH, DERSIG, LOW_S, NULLDUMMY
  - CLTV, CSV, WITNESS
  - strict encoding, minimal data, cleanstack, minimalif, nullfail
  - **Taproot**, discourage upgradable witness programs, witness pubkey type, const script code, `DISCOURAGE_OP_SUCCESS`, `DISCOURAGE_UPGRADABLE_PUBKEYTYPE`, etc.
- Special handling on failure: if tx has no witness, it calls `SpendsNonAnchorWitnessProg(tx, m_view)` (`#33105`, **committed** on both `v29.x-dev` `be5aec04d3` and `v28.x-dev` `9e81de7e3a`) to classify witness-stripping failures as `TX_WITNESS_STRIPPED` without re-running `CheckInputScripts()` (`validation.cpp:1116`, helper `src/policy/policy.cpp:315-350`).
- This is where scripts actually execute for policy.

### 4.2 Consensus script checks + script cache

`MemPoolAccept::ConsensusScriptChecks()` — `validation.cpp:1126-1157`

- Gets `GetBlockScriptFlags(*tip, chainman)`:
  - `P2SH | DERSIG | LOW_S`
  - WITNESS if SegWit active
  - CLTV + NULLDUMMY if Protocol V3
  - CSV if deployment active
  - TAPROOT if deployment active
  - Protocol V3.2 adds `SCRIPT_VERIFY_DISCOURAGE_UPGRADABLE_WITNESS_PROGRAM` (`validation.cpp:2250`)
- Calls `CheckInputsFromMempoolAndCache()` (`validation.cpp:471-507`):
  - Verifies every input coin matches either mempool parent or UTXO set.
  - Re-runs `CheckInputScripts()` with `cacheSigStore=true`, `cacheFullScriptStore=true`.
  - This populates the validation cache that `ConnectBlock()` will later reuse.
- If this fails after policy checks passed, the node logs `BUG! PLEASE REPORT THIS!` and `Assume(false)` (`validation.cpp:1152-1153`). That indicates a bug in the policy flag set, not a normal rejection path.

---

## 5. Final insertion and mempool lifecycle

### 5.1 `FinalizeSubpackage()`

`validation.cpp:1159-1168`

- No conflicting mempool tx eviction (RBF disabled); `Assume(m_subpackage.m_changeset->GetRemovals().empty())` (`1163-1165`).
- Calls `m_subpackage.m_changeset->Apply()` (`1166`), which performs the staged insertion/removal in one operation, then resets the changeset.
- Earlier stages populate the `ChangeSet` during acceptance (`validation.cpp:951-959` and related workspace/package logic); there is no direct `Finalize()`/`addUnchecked()` call in current code.
- For non-package single transactions, `AcceptSingleTransaction()` calls `LimitMempoolSize()` after insertion, and if the tx was immediately evicted returns `TX_RECONSIDERABLE` / `"mempool full"`.
- For package submission, `SubmitPackage()` calls `FinalizeSubpackage()` once and does not trim per-tx; `AcceptPackage()` trims once after all package transactions are applied.

### 5.2 `CTxMemPool::Apply()` / `addNewTransaction()`

`src/txmempool.cpp:435-469` (`Apply`), `:477-519` (`addNewTransaction`)

- `Apply()` first calls `RemoveStaged(...)` for staged removals (`437`), then iterates staged entries: calculates ancestors via `ChangeSet::CalculateMemPoolAncestors()` (`447-455`), splices each node into `mapTx` (`456-461`), and calls `addNewTransaction()`.
- `addNewTransaction()` (`477-519`):
  - adds `cachedInnerUsage` (`481`).
  - inserts each input into `mapNextTx` (`487`) — the conflict map used by `GetConflictTx()`.
  - links in-mempool parents (`491-495`).
  - calls `UpdateAncestorsOf(true, newit, setAncestors)` and `UpdateEntryForAncestors()` (`496-497`).
  - increments `nTransactionsUpdated`, updates `totalTxSize` and `m_total_fee`, appends to `txns_randomized`, and emits the tracepoint (`499-514`).
- `removeUnchecked()` (`src/txmempool.cpp:521-565`) increments the mempool sequence, emits `TransactionRemovedFromMempool` only for non-block reasons, removes `mapNextTx` entries, unbroadcast tracking, and updates accounting.

### 5.3 Notifications

- Single tx: `TransactionAddedToMempool` emitted after insertion (`validation.cpp:1267-1275`).
- Package: emitted for each successful workspace at the end of `SubmitPackage()` (`validation.cpp:1180-1198`), after all submissions are applied.
- Uses `m_pool.GetAndIncrementSequence()`; sequence numbers are visible through mempool sequence RPC/indexing paths.
- `removeUnchecked()` increments sequence on removal and emits `TransactionRemovedFromMempool` for non-block removals; block removals do not emit it and clients use `BlockConnected` instead.

### 5.4 Size limiting, expiry, and eviction

`LimitMempoolSize()` — `validation.cpp:292-306`

1. `pool.Expire(now - m_opts.expiry)` (`300`)
   - Default expiry in this Blackcoin tree: **48 hours** (`src/kernel/mempool_options.h:22-24`), explicitly changed from upstream 336 hours.
   - Expiration removes the tx and all descendants (`txmempool.cpp:1080-1100` range; `Expire`/removal logic).
2. `pool.TrimToSize(max_size_bytes, ...)` (`303`)
   - Default max mempool size 300 MB (`mempool_options.h:19,41`).
   - While over limit, selects lowest `descendant_score` entry (`txmempool.cpp:1172-1226`), removes it + descendants.
   - `CompareTxMemPoolEntryByDescendantScore` sorts by fee/size, using max(individual modified fee rate, descendant modified fee rate) (`txmempool.h:93-129`).

#### Blackcoin fixed-fee behavior

In `src/txmempool.cpp`:

- Rolling minimum fee state is disabled/commented out (`txmempool.h:311-329`).
- `GetMinFee()` rolling-fee method is commented out (`txmempool.h:597-602`).
- `TrimToSize()` does **not** call `trackPackageRemoved()` or raise a rolling min fee (`txmempool.cpp:1137-1226`).
- Therefore Blackcoin uses:
  - fixed `GetMinFee()` fee floor (`src/consensus/minfee.cpp:18-45`),
  - `min_relay_feerate` (`src/policy/policy.h:64`, default 100000 sat/kvB),
  - static trim based on memory / descendant feerate,
  - no dynamic rolling mempool minimum fee.

### 5.5 Relay and unbroadcast tracking

- Local submission via `BroadcastTransaction()`:
  - Adds to `m_unbroadcast_txids` if accepted and relay requested (`node/transaction.cpp:90-94`).
  - Calls `RelayTransaction()` outside `cs_main` (`:119-121`).
- P2P accepted tx: `ProcessValidTx()` calls `RelayTransaction()` (`net_processing.cpp:3300-3321`; `AddUnbroadcastTx` accounting in `txmempool.h:694-700`).
- `RelayTransaction()` uses `CompareTxMemPoolEntryByScore` (base fee/size, not modified fee) to avoid leaking prioritization information (`txmempool.h:129-148`).
- Unbroadcast tx is removed on removal from mempool (`txmempool.cpp:511`).
- On reorg, `removeForReorg()` / `MaybeUpdateMempoolForReorg()` manage pool consistency.

---

## 6. Package submission path

### 6.1 `ProcessNewPackage()`

`validation.cpp:1722-1752`

- `test_accept=true`: `ATMPArgs::PackageTestAccept` → `AcceptMultipleTransactions()`.
  - PreChecks each tx, makes package coins visible via `m_viewmempool.PackageAddTransaction()`.
  - Computes aggregate package fee/vsize; checks package fee rate, package mempool limits, policy scripts.
  - Returns results; does **not** call `ConsensusScriptChecks`, trim/insert, or emit mempool signals.
- Real submission: `AcceptPackage()`.

### 6.2 `AcceptPackage()`

`validation.cpp:1496-1688` (`AcceptSubPackage()` `:1470-1494`, `AcceptMultipleTransactions()` `:1321-1439`)

- Enforces well-formed sorted child-with-all-parents topology and child-input availability (`1465-1507`).
- Acquires `m_pool.cs`.
- Handles already-in-mempool wtxid (`MEMPOOL_ENTRY`) and same-txid/different-witness (`DIFFERENT_WITNESS`) cases (`1528-1550`).
- Tries individual `AcceptSubPackage({tx})` first where possible (`1551-1560`); abort/skip rules operate on fee-reconsiderable/missing-input failures (`1561-1579`).
- `AcceptMultipleTransactions()`: PreChecks each tx, `PackageMempoolChecks()`, package fee/vsize computation and `CheckFeeRate()` for package fee mode, `PolicyScriptChecks()` each tx, then `SubmitPackage()` unless test-accept (`1277-1395`).
- `SubmitPackage()` (`validation.cpp:1170-1244`, current changeset implementation):
  - `FinalizeSubpackage()` applies the staged changeset (`1138`).
  - For each workspace: `ConsensusScriptChecks()` (adds to script cache and requires prior package outputs to be visible in mempool); if it fails, it records the result, `Assume(false)`, sets `all_submitted = false`, and **stages removal** (`1153-1155`), then applies cleanup and returns false (`1157-1165`). No `CalculateMemPoolAncestors()` call remains inside `SubmitPackage()` (ancestor calculations live in `ChangeSet::CalculateMemPoolAncestors()` during `CTxMemPool::Apply()`).
  - Emits `TransactionAddedToMempool` for all successful txs after all submissions (`1180-1198`).
- Back in `AcceptPackage()`: `LimitMempoolSize()` runs once (`1642`); `results_final` checks each tx still exists and demotes evicted package txs to `"mempool full"` (`1644-1688`; both trim paths use `TX_RECONSIDERABLE` / `"mempool full"` at `:1655` and `:1669`).

---

## 7. From mempool to block: `BlockAssembler`

### 7.1 Creating a block template

`BlockAssembler::CreateNewBlock()` — `src/node/miner.cpp:166-343`

Callers include:

- PoW mining / `getblocktemplate` (via `src/rpc/mining.cpp` and miner threads)
- PoS staking thread (`PoSMiner()` at `src/node/miner.cpp:755-908`)

Steps:

1. `resetBlock()` reserves coinbase weight/sigops (`miner.cpp:158-159`).
2. Adds dummy coinbase as `vtx[0]` and placeholder `vTxFees`/`vTxSigOpsCost`.
3. Locks `cs_main`, gets `pindexPrev = tip`, computes height/version.
4. Sets block time:
   - `m_options.pos_block_time` or `GetAdjustedTimeSeconds()`.
   - For PoS (`pwallet` or `pos_block_time`, `:197-204`):
     - Masks block time by `~nStakeTimestampMask`.
     - Reserves extra 12,000 weight headroom for coinstake (`:203`).
5. Sets `m_lock_time_cutoff = pindexPrev->GetMedianTimePast(consensus)`.
6. Locks `m_mempool->cs` and calls `addPackageTxs(*m_mempool, ..., pblock->nTime)` (`:331`).

### 7.2 `addPackageTxs()` selection algorithm

`src/node/miner.cpp:456-595`

- Iterates mempool entries ordered by `ancestor_score`:
  - `CompareTxMemPoolEntryByAncestorFee` sorts by **min(individual modified feerate, ancestor-package modified feerate)** (`txmempool.h:159-200`).
- Maintains `mapModifiedTx` to account for ancestors already placed in block.
- Rejects/skips entries:
  - already in block
  - already in `failedTx`
  - package fails `TestPackage()`:
    - `nBlockWeight + WITNESS_SCALE_FACTOR * packageSize >= nBlockMaxWeight`
    - `nBlockSigOpsCost + packageSigOpsCost >= MAX_BLOCK_SIGOPS_COST`
  - package does not meet `blockMinFeeRate`:
    - `packageFees < m_options.blockMinFeeRate.GetFee(packageSize)` → returns immediately (lower entries cannot have better fee rate) (`532-535`).
  - non-final or timestamp-invalid tx via `TestPackageTransactions()` (`src/node/miner.cpp:372-385`, `562-568`):
    - `IsFinalTx(tx, nHeight, m_lock_time_cutoff)`
    - v1 timestamp:
      - `tx.nTime > GetAdjustedTimeSeconds()` or `(nTime && tx.nTime > nTime)` → fail
    - v2+ has no serialized tx time; no per-tx timestamp check.
  - For PoS, `nTime` is the masked block time passed into `addPackageTxs`; this prevents selecting v1 transactions whose `nTime` exceeds the PoS block time and would later fail `CheckBlock`.
- For selected package:
  - collects ancestors, removes ones already in block with `onlyUnconfirmed()` (`340-350`, `556-559`).
  - `SortForBlock()` sorts by ancestor count so parents are before children.
  - `AddToBlock()` for each sorted entry (`miner.cpp:382-398`):
    - appends tx to `pblock->vtx`
    - pushes `vTxFees` (base fee) and `vTxSigOpsCost`
    - adds weight, tx count, sigops, fees
    - records hash in `inBlock`
  - updates descendants in `mapModifiedTx` via `UpdatePackagesForAdded()` (`403-428`, `586`).

### 7.3 Coinbase, coinstake, witness commitment

After selecting transactions:

- **PoW block** (`!pwallet && !pos_block_time`):
  - sets PoW nBits
  - coinbase output = `nFees + GetBlockSubsidy(nHeight, ...)`
  - `CMutableTransaction` defaults `nTime(0)` since `a78abf542a` (`src/primitives/transaction.cpp:67`); no wall-clock `nTime` is stored in coinbase by default.
- **External PoS template** (`!pwallet && pos_block_time`, e.g. `checkkernel`):
  - sets PoS nBits
  - empty coinbase output
  - `coinbaseTx.nTime = pblock->nTime` (`miner.cpp:228-236`)
  - `pblock->nFlags = BLOCK_PROOF_OF_STAKE`
- **Wallet PoS staking** (`pwallet`):
  - sets `pblock->nBits` PoS target
  - attempts `wallet::CreateCoinStake(..., pblock->nBits, 1, txCoinStake, nFees, destination)` (`miner.cpp:277`)
  - `CreateCoinStake` (`src/wallet/staking.cpp:302-602`) selects kernel/coins, adds inputs, builds OP_RETURN carrier + reward outputs, sets `txCoinStake.nTime`, returns false if no kernel; `nFees` from selected mempool txs is incorporated into stake reward (`staking.cpp:512-559`).
  - If coinstake found and `txCoinStake.nTime >= mtp+1`:
    - empty coinbase output
    - sets block/coinbase time to coinstake time (`miner.cpp:277-282`)
    - inserts coinstake at `pblock->vtx[1]`
    - aligns `vTxFees`/`vTxSigOpsCost` (`miner.cpp:284-287`)
  - If no coinstake: returns `nullptr`, PoS thread sleeps until next window.
  - Sets `pblock->nFlags = BLOCK_PROOF_OF_STAKE` (`miner.cpp:311-314`).
- Finalizes coinbase:
  - `coinbaseTx.vin[0].scriptSig = CScript() << nHeight << OP_0` (`306`)
  - assigns `pblock->vtx[0]`
  - `GenerateCoinbaseCommitment(*pblock, pindexPrev)` sets witness commitment (`308`)
  - `vTxFees[0] = -nFees` (`309`)
- For PoW:
  - block time = `max(prev MTP+1, GetMaxTransactionTime(pblock))`
  - `UpdateTime()`
  - `TestBlockValidity()` if `test_block_validity` and not PoS (`325-329`)
- For PoS, block validity is checked when block is processed (`ProcessBlockFound()` / `ProcessNewBlock()`).

### 7.4 Template to actual block

- **PoW mining / submitblock**:
  - Miner runs PoW search; on solution calls `ProcessNewBlock()` (or RPC `submitblock`/`generateblock`).
  - `ProcessNewBlock` accepts block into block index, validates, then `ActivateBestChain` connects it (`validation.cpp:4570+`).
- **PoS staking**:
  - `PoSMiner()` calls `BlockAssembler(...).CreateNewBlock(...)`.
  - If PoS template created, `SignBlock()` signs coinstake/block (`src/node/miner.cpp:696-738`), then `ProcessBlockFound()` (`:617-644`):
    - verifies `CheckProofOfStake`
    - calls `ProcessNewBlock(shared_pblock, true, true, nullptr)`.
  - If `ProcessNewBlock` succeeds, block is connected and mempool cleaned.

---

## 8. Block connection: mempool cleanup

`Chainstate::ConnectTip()` / `ConnectBlock()` path:

- At `validation.cpp:2965-3076` (`ConnectTip`), after `ConnectBlock()` succeeds and UTXO view is flushed (and `EvictMempoolEntriesInvalidAtProtocolTime()` runs on V3.1/V3.2 boundary flips at `:3044`):
  ```cpp
  if (m_mempool) {
      m_mempool->removeForBlock(blockConnecting.vtx, pindexNew->nHeight);
      disconnectpool.removeForBlock(blockConnecting.vtx);
  }
  ```
- `CTxMemPool::removeForBlock()` (`src/txmempool.cpp:669-693`):
  - For each tx in block:
    - finds entry in `mapTx`
    - stages and calls `RemoveStaged(stage, true, MemPoolRemovalReason::BLOCK)` (`updateDescendants=true`)
    - calls `removeConflicts(*tx)` to remove any remaining mempool transactions conflicting with the block tx (e.g., same-input spent differently, or descendants spending outputs that block invalidated)
    - clears prioritisation delta
  - Emits `MempoolTransactionsRemovedForBlock(...)` (`649-651`)
  - Resets rolling fee timestamp (though rolling fee is disabled on Blackcoin).
- `RemoveStaged()` (`txmempool.cpp:559-582`):
  - Updates ancestors/descendants state (`UpdateForRemoveFromMempool`)
  - Calls `removeUnchecked()` for each entry.
- `removeUnchecked()` (`src/txmempool.cpp:521-565`):
  - Increments mempool sequence.
  - Does not emit `TransactionRemovedFromMempool` for `BLOCK` reason (clients use `BlockConnected`).
  - Erases inputs from `mapNextTx`.
  - Removes from unbroadcast set.
  - Updates `totalTxSize`, `m_total_fee`, `cachedInnerUsage`, removes from `mapTx`, increments `nTransactionsUpdated`.
- Any mempool tx not included remains in pool if no longer conflicting/invalid; descendants of removed/evicted txs are handled by `RemoveStaged(updateDescendants)` / `removeConflicts` / `removeRecursive`.

### Reorg path

`Chainstate::MaybeUpdateMempoolForReorg()` — `validation.cpp:369-464`

- Disconnected block transactions are iterated in reverse order (earliest first).
- For each non-coinbase/non-coinstake tx:
  - Calls `AcceptToMemoryPool(..., bypass_limits=true, test_accept=false)` (`330-331`).
  - If rejected, removes any dependent transactions recursively (`335`).
  - If accepted, queues txid for `UpdateTransactionsFromBlock()` (`336-338`) to repair parent/child links because reinserted tx may have descendants already in mempool.
- `removeForReorg()` (`src/txmempool.cpp:610-630` area) removes txs that are non-final or spend now-immature coinbase/coinstake outputs and recalculates/updates lock points (`validation.cpp:357-401`).
- Runs `LimitMempoolSize()` again at end (`validation.cpp:403`).

---

## 9. Blackcoin-specific behaviors worth remembering

| Area                 | Behavior in 29.5.0                                                                                                                                                               |
| -------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Fee floor            | `MIN_TX_FEE{10000}` sat for ≤100 vbytes; `TX_FEE_PER_KB{100000}` sat/kvB (0.001 BLK/kvB), both in `src/consensus/consensus.h:38-39`; `GetMinFee()` in `src/consensus/minfee.cpp:18-45`                                                            |
| Consensus fee check  | `CheckTxInputs()` enforces `bad-txns-fee-not-enough` under Protocol V3.1; `PreChecks()` repeats it                                                                               |
| Rolling mempool fee  | Disabled/commented out; fixed `GetMinFee()` + `min_relay_feerate`; trim removes worst descendant score without raising a rolling fee                                             |
| Mempool expiry       | Default 48 hours (`mempool_options.h:24`), not upstream 336 hours                                                                                                                |
| RBF                  | Disabled; any input conflict returns `txn-mempool-conflict`; no replacement checks, no package RBF, no TRUC                                                                      |
| TRUC                 | Disabled/omitted                                                                                                                                                                 |
| Coinbase/coinstake   | Rejected as loose mempool transactions; coinstake only constructed by staking and inserted at block `vtx[1]`                                                                     |
| v1 vs v2 time        | v1 has serialized `nTime`; v2+ uses adjusted time / block time; future-drift and v1 block timestamp checks enforced                                                              |
| PoS block time       | Masked by `nStakeTimestampMask` before mempool selection; extra 12,000 WU reserved for coinstake (`miner.cpp:203`); coinstake inserted after mempool tx selection with fee/sigops vector alignment |
| Witness policy       | Taproot standard; `WITNESS_UNKNOWN` and P2A rejected by policy; Protocol V3.2 block flags add `SCRIPT_VERIFY_DISCOURAGE_UPGRADABLE_WITNESS_PROGRAM`                              |
| Contextual consensus | Coinbase/coinstake maturity under V3.1/V3.2; V3.2 `nBlockTime` drives rule time; V3.2 `bad-unknown-witness-version` enforced in block validation, not mempool                    |
| Package support      | Child-with-parents packages, 1p1c P2P package relay via `TxDownloadManager`, package policies/fees; package RBF disabled; changeset insertion in `CTxMemPool::Apply()`                                                                                 |
| Fee estimation       | `CBlockPolicyEstimator` not instantly used; `init.cpp:1518-1535` is a large commented-out block (`// Blackcoin: no RBF ...`), so no dynamic fee estimation is wired into this path                                                                                             |

---

## 10. Practical consequence for troubleshooting

- A transaction rejected **before `FinalizeSubpackage()` / `ChangeSet::Apply()`** never enters `mapTx`, never gets a mempool entry, never triggers `TransactionAddedToMempool`, and is not relayed.
- A wallet tx can still be in `wallet.dat`/`mapWallet` and show as unconfirmed even if mempool admission failed, because `CWallet::CommitTransaction()` (`src/wallet/wallet.cpp:2487-2533`) persists it first; after M-07 (`ea79c795a0` / `57ea7276a7`), it logs the error, returns `false` with `*err_out`, and all 4 RPC call sites (`src/wallet/rpc/spend.cpp:110,164,323,491`) throw `RPC_WALLET_ERROR` (`-4`) with the persisted txid and reason.
- A tx with `TX_RECONSIDERABLE` (fee-related failure) may still be accepted via a package/CPFP child; a tx with `TX_MEMPOOL_POLICY` such as `min relay fee not met` cannot be rescued by package feerate (`validation.cpp:966-980`).
- A tx in the mempool is not removed when a block template is constructed; it is removed only when a block containing it is connected via `removeForBlock()`, or by expiry/trim/reorg/conflict.
- PoS blocks select mempool txs using the masked block timestamp before coinstake creation; if you change staking/block timestamp handling, keep the extra 12,000 WU coinstake headroom and `vTxFees`/`vTxSigOpsCost` alignment in `miner.cpp:197-204, 277-287` in sync.

---

## 11. Security review: flaws, bugs and exploits

**Scope:** Current `29.5.0` tree (`v29.x-dev` `ddace50e82`, audited 2027-01-02; initial audit baseline `741fda8c95`). Unprefixed line anchors refer to `v29.x-dev`, not `v28.x-dev`. Historical items are labeled as fixed/resolved; this complements `agent/audits/security_audit_28.4.2.md`, `agent/audits/pos_security_audit_28.4.2.md`, `agent/audits/v2842_network_audit_report.md`, and `agent/double-fee-bug.md`.

### 11.1 Current/live issues

| ID | Severity | Area | Location | Summary |
| --- | --- | --- | --- | --- |
| **M-02** | **Fixed** | Mempool script validation / P2P DoS | `policy/policy.{h,cpp}`, `validation.cpp:1116`, `test/transaction_tests.cpp` | Upstream `#33105` `SpendsNonAnchorWitnessProg()` is ported and committed on both `v29.x-dev` (`be5aec04d3`) and `v28.x-dev` (`9e81de7e3a`), matching `CHANGELOG.md:44`. Replaced the two-check `CheckInputScripts()` retry in `PolicyScriptChecks()` with the single-pass witness-program helper and added `spends_witness_prog` tests (`transaction_tests`, `txvalidationcache_tests` passed 14/14 on both branches). |
| **M-03** | **Fixed** | Standardness / datacarrier policy | `policy/policy.cpp:163-166`, `policy/policy.h:82`, `test/transaction_tests.cpp` | Tightened from `nDataOut > 1 && nDataOut > tx.vout.size()/2` to `nDataOut > 1` on both `v29.x-dev` and `v28.x-dev`, matching Bitcoin Core `v29.5` relay standardness (single `OP_RETURN` allowed; 223-byte per-output limit retained — `MAX_OP_RETURN_RELAY = 223`, upstream 29.5 is 83). Added `transaction_tests` cases for `1 OP_RETURN + 3 normal` (allowed) and `2 OP_RETURN + 5 normal` (rejected with `multi-op-return`); verified 12/12 `transaction_tests` pass on both branches. |
| **M-04** | **Fixed (with noted upstream deltas)** | Package / 1p1c relay liveness | `node/txdownloadman_impl.cpp:102-116,324-337,499,516-526`, `net_processing.cpp:3382-3417`, `txrequest.{h,cpp}` (`v29.x-dev`); `net_processing.cpp:3614,3636-3643,3706-3740,3767-3806`, `txrequest.{h,cpp}` (`v28.x-dev`) | Core M-04 gaps fixed on **both** `v29.x-dev` and `v28.x-dev`: (`5e1c5cfb04` / `662ca6410e`) orphan erasure preserves `TX_RECONSIDERABLE` alongside `TX_MISSING_INPUTS` (**Blackcoin deviation** — upstream `v32.2` only preserves `TX_MISSING_INPUTS`, `txdownloadman_impl.cpp:519-521`), and `ProcessPackageResult()` replaces `MEMPOOL_ENTRY` `Assume(false)` with tracking cleanup only; (`c008b24d3a` / `9367dab4ef`) added `TxRequestTracker::ForgetTxHashOfType(const GenTxid&)` at the main wtxid rejection site only (matching upstream `d8c1eb7e8d`, keeping `TX_INPUTS_NOT_STANDARD` and `DIFFERENT_WITNESS` untyped) and skipped `ProcessInvalidTx()` for package `TX_RECONSIDERABLE` failures (matching upstream `a0545eb857`); (`2c530ec81f` / `d4cf2418d4`) `Find1P1CPackage()` skips and erases orphans whose txid (`GenTxid::Txid`) is already in the mempool (matching upstream `9e8e61ae8e`, incl. different-witness variants). **`v29.x-dev` surgical batch:** ported `9cc7dc50bd` (`AddChildrenToWorkSet()` on mined parents in `BlockConnected()`) paired with `80eaa6cabf` (dedicated `TxDownloadManagerImpl::m_rng`). Verified by `txrequest_tests` (`2/2`), `txdownload_tests` (`4/4`), `rpc_orphans.py` (`1/1`), `p2p_package_reconsiderable.py` (`1/1` on both branches), and `p2p_orphan_handling.py::test_orphan_parent_confirmed` (passing live on `v29.x-dev`; earlier unrelated `test_orphan_multiple_parents` still fails on Blackcoin). |
| **M-05** | **Fixed** | Package trim result | `validation.cpp:1667-1680` (`v29.x-dev`), `validation.cpp:1616-1629` (`v28.x-dev`) | Fixed on **both** `v29.x-dev` (`5e1c5cfb04`) and `v28.x-dev` (`662ca6410e`): second `AcceptPackage()` trim path (already-in-mempool tx evicted by `LimitMempoolSize()`) now returns `TX_RECONSIDERABLE` / `"mempool full"` consistently with the first path, using `FeeFailure(...)` only when both `m_effective_feerate` and `m_wtxids_fee_calculations` are populated and falling back to `Failure(...)` otherwise. Verified by `txpackage_tests` (`10/10` on `v29.x-dev`, `9/9` on `v28.x-dev`, incl. `package_evicted_already_in_mempool`). |
| **M-06** | **Medium economic / design** | Fixed fee / no rolling fee | `mempool_options.h:19,22-24,41`, `policy/policy.h:64`, `txmempool.h:311-329,597-602`, `txmempool.cpp:1137-1226` | Static 300 MB pool, 48h expiry, no rolling minimum fee, no RBF: pool-fill/trim at the floor fee is an economic DoS surface and individual min-relay checks weaken CPFP/package fee logic. |
| **M-07** | **Fixed** | Wallet / RPC | `wallet/wallet.{h,cpp}`, `wallet/rpc/spend.cpp`, `wallet/test/wallet_tests.cpp` | `CWallet::CommitTransaction()` now returns `bool` with defaulted `std::string* err_out = nullptr` on both `v29.x-dev` (`ea79c795a0`) and `v28.x-dev` (`57ea7276a7`): returns `true` when `!fBroadcastTransactions` or `SubmitTxMemoryPoolAndRelay()` succeeds; on failure keeps the tx persisted (for retry/abandon), defaults empty error to `"unknown broadcast error"`, logs it, sets `*err_out`, and returns `false`. All 4 RPC call sites (`FinishTransaction`, `SendMoney`, `burnwallet`, `optimizeutxoset`) throw `RPC_WALLET_ERROR` (`-4`) with the persisted txid + reason (`transmit=false`/`add_to_wallet=false` unaffected; Qt GUI follow-up deferred). Verified `wallet_tests` (`26/26` on `v29.x-dev`, `24/24` on `v28.x-dev`, incl. `commit_transaction_broadcast_result`) and live regtest conflict test. |
| **M-08** | **Fixed** | Consensus-upgrade mempool hygiene | `validation.{h,cpp}`, `test/mempool_tests.cpp` | Added `EvictMempoolEntriesInvalidAtProtocolTime()` on both `v29.x-dev` (`4f08ea5800`) and `v28.x-dev` (`e065b5d5e0`), invoked in `Chainstate::ConnectTip()` only when `m_mempool->size() > 0` and `IsProtocolV3_1` or `IsProtocolV3_2` flips between `pprev` and `pindexNew`. Evicts entries (and descendants) violating V3.1/V3.2 fee-floor or coinbase/coinstake maturity rules via `removeRecursive(..., MemPoolRemovalReason::REORG)` while preserving valid entries. Verified `mempool_tests` (`7/7`, incl. `evict_invalid_on_protocol_transition`) and `validation_chainstate_tests` (`2/2`) on both branches. **Residual boundaries (by design):** v1 `bad-tx-time` is time-transient (evicting would drop valid upcoming txs); `WITNESS_UNKNOWN` (`v > 1`) is already rejected by `IsStandard()` except under `-acceptnonstdtxn`; backward reorg across protocol time loosens fee/maturity rules and `removeForReorg()` handles disconnected maturity. |
| **M-09** | **Resolved / historical** | Robustness (`SubmitPackage`) | `validation.cpp:1126-1200`, `txmempool.cpp:435-519` | M-09a comparator is now strict `>` (`txmempool.h:107-109`); M-09b `DynamicMemoryUsage()` includes `m_unbroadcast_txids` (`txmempool.cpp:1074-1078`); M-09c old fallthrough is obsolete after the changeset rewrite (`FinalizeSubpackage()`/`SubmitPackage()` stage removal on `ConsensusScriptChecks` failure and return before emitting signals at `validation.cpp:1153-1165,1180-1198`). Keep as historical only. |

**Resolved/historical M-01:** Mainnet Taproot is **active** at height `6,165,000` (`kernel/chainparams.cpp:197`; `defaultAssumeValid` `:133`), so the pre-activation P2TR anyone-can-spend window has closed.

### 11.2 Upstream-adjacent CVE status

- **2025-10-24 Bitcoin Core disclosures (verified against source):**
  - **CVE-2025-46597** (32-bit mempool OOM/crash): **Fixed on `v29.x-dev`** (`MAX_32BIT_MEMPOOL_MB` in `src/node/mempool_args.cpp:48-51`); **missing on `v28.x-dev`** (`src/node/mempool_args.cpp:45`).
  - **CVE-2025-46598** (unconfirmed tx CPU DoS): **Fixed on `v29.x-dev`** (`#33105` `SpendsNonAnchorWitnessProg()` `src/validation.cpp:1116` + `SigHashCache` `src/script/interpreter.{h,cpp}` + `#33050` no `MaybePunishNodeForTx`); **partially fixed on `v28.x-dev`** (has `#33105` at `src/validation.cpp:1108`, lacks `SigHashCache` `#32473` and `#33050` — still calls `MaybePunishNodeForTx` at `net_processing.cpp:2307,3634`).
  - **CVE-2025-54604 & CVE-2025-54605** (disk fill from spoofed self-connections / invalid blocks): **Fixed on `v29.x-dev`** (`BCLog::LogRateLimiter` / `-logratelimit`, `src/init.cpp:1394-1395`); **missing on `v28.x-dev`** (lacks `#32604`).
- **CVE-2025-62859 — compact-block witness-malleation stall (resolved/superseded):** `FillBlock()` now runs `IsBlockMutated()` (`src/validation.cpp:4070-4099`) and `CheckCanonicalBlockSignature()` (`src/blockencodings.cpp:230-239`), returning `READ_STATUS_FAILED`; `ProcessCompactBlockTxns()` (`src/net_processing.cpp:3635-3720`) sends a `GETDATA(MSG_BLOCK)` fallback for the first in-flight request on `READ_STATUS_FAILED` (`:3683-3691`) and retains the failed partial block to reject duplicate announcements. The old `CheckBlock()`-inside-`FillBlock()` stall description is stale.
- **CVE-2026-117346 — 32-bit undo-file position overflow (not applicable/fixed in this tree):** `FlatFilePos::nPos` is now `uint64_t` (`src/flatfile.h:14-18`), while block-file chunking remains 128 MiB (`src/node/blockstorage.h:75`). Remove from open issues.
- **CVE-2025-62861 — TRUC sibling eviction during reorg (likely N/A):** Blackcoin keeps `TX_MAX_STANDARD_VERSION = 2` (`src/policy/policy.h:145`) and omits RBF/TRUC and package RBF (`src/validation.cpp:1023,1049,1119-1123,1325`). Confirm if TRUC/RBF remnants are ever re-enabled.

### 11.3 Historical findings and dispositions

| Finding | Historical issue | Disposition in current tree |
| --- | --- | --- |
| **Double-fee bug** | `ConnectBlock()` added regular tx fees twice, letting coinstake claim `2× fees + 1.5 BLK`; mainnet 7 pre-V3.2 exploit blocks, net unbacked inflation `+24,801.26 BLK` (`agent/double-fee-bug.md`). | Fixed/active at Protocol V3.2; guarded legacy branch `validation.cpp:2427-2435`, V3.2 block invariant `:2501-2507`. |
| **F-01** | Header `nFlags` not committed; forged PoS/PoW classification could inflate or bypass difficulty checks. | Fixed: body-derived checks in `ContextualCheckBlock`/`ConnectBlock` and bidirectional P2P check (`net_processing.cpp:1746-1754`, `validation.cpp:2258-2265,4500-4508`). |
| **F-02** | `Params().nCoinbaseMaturity` resolved to zeroed `Consensus::Params`; v1 `tx.nTime` could bypass V3.1 maturity/min-fee. | Fixed: explicit `consensus` param and `nRuleTime`/`nMaturity` in `src/consensus/tx_verify.cpp:165-234`; fee check uses `GetMinFee(..., consensus)`. |
| **F-03** | P2A (`51024e73`) price inconsistency between 28.4.1/26.2.1. | Fixed: `Solver` returns `WITNESS_UNKNOWN` (`script/solver.cpp:155-172`), `IsStandard` rejects it (`policy/policy.cpp:101-103`), no `IsPayToAnchor` interpreter branch (`interpreter.cpp:2003-2004`). Dead `PayToAnchor` / `TxoutType::ANCHOR` scaffolding removed on both `v29.x-dev` and `v28.x-dev` (verified 17/17 targeted P2A tests; only low-level `CScript::IsPayToAnchor()` remains for `#33105`'s `SpendsNonAnchorWitnessProg()`). |
| **F-04** | v2+ outputs had wall-clock `nTime` in memory; local kernel/tx-time divergence. | Root fixed `a78abf542a` (`CMutableTransaction` `nTime(0)`, `transaction.cpp:67`); `AddCoins()` normalizes v2+ `coin.nTime = 0` (`coins.cpp:128`), memo pool view likewise (`txmempool.cpp:1046,1062`), `CheckBlock` gates v1 `bad-tx-time` (`validation.cpp:3929`). |
| **F-05** | Pre-activation mainnet Taproot anyone-can-spend window. | Closed: Taproot active at `6,165,000` (checkpoint `chainparams.cpp:197`). |
| **F-06** | PoS block time masked after mempool tx selection; tight coinstake headroom. | Fixed: masked time before selection, 12k coinstake reserve (`miner.cpp:197-204`), aligned fee/sigops arrays (`:277-287`). Weight defaults now `DEFAULT_BLOCK_MAX_WEIGHT{MAX_BLOCK_WEIGHT}`/`DEFAULT_BLOCK_RESERVED_WEIGHT{8000}`/`MINIMUM_BLOCK_RESERVED_WEIGHT{2000}` in `policy/policy.h:23-30`; `node/types.h:41,46` uses `block_reserved_weight`/`coinbase_output_max_additional_sigops`. |
| **F-07/F-09** | Negative/dust change; `AvailableCoins()` missing `nDepth < 0`. | Fixed: `wallet/spend.cpp:1419-1437` and `:455`; see `agent/audits/security_audit_28.4.2.md`. |
| **F-08/R-02** | `checkkernel` template failures/PoW-shaped skeleton. | Fixed; current `wallet/rpc/staking.cpp:338-344,377-379` (`pos_block_time`), `miner.cpp:197-204,228-235,331`. |
| **POS-01/02/04/07** | PoS header/kernel/checkpoint/dirty-index issues. | Fixed with noted behavior changes: `BLOCK_HEADER_SYNC` now uses 100-point `MisbehavingForHeaderSync()` (`net_processing.cpp:183-184,2037-2053,2095-2097`); `PermittedDifficultyTransition()` exact-height `319002` clamp (`pow.cpp:113-122`); checkpoint span uses `nMaxReorganizationDepth` (`blockstorage.cpp:456-465`). See `agent/audits/pos_security_audit_28.4.2.md`. |
| **NET-1..9** | Network hardening items. | NET-2 `g_relax_network_mask` removed (`27a6d189f3`); remaining fixes present, residual NET-9 caveats remain; see `agent/audits/v2842_network_audit_report.md`. |
| **M-04/M-05/M-09 historical** | Reject-filter/package liveness and changeset robustness. | Superseded by `TxDownloadManager` and changeset insertion; see current table above. |

### 11.4 Verified-clean areas in current path

- **RBF/TRUC cleanly disabled:** conflicts return `txn-mempool-conflict`; replacement checks omitted; no conflict eviction in `FinalizeSubpackage()`; `TX_MAX_STANDARD_VERSION = 2` (`policy/policy.h:145`).
- **Script-policy superset:** `STANDARD_SCRIPT_VERIFY_FLAGS` (`policy/policy.h:112-125`) remains superset of block flags (`validation.cpp:2194-2253`), so `ConsensusScriptChecks()` failures after policy pass are treated as bugs (`Assume(false)` at `validation.cpp:1152-1153`). The `#33105` `SpendsNonAnchorWitnessProg()` port (M-02) is committed on both branches (`be5aec04d3` / `9e81de7e3a`).
- **Mempool cleanup on block connect:** `removeForBlock()` (`txmempool.cpp:669-693`) and `ConnectTip()` (`validation.cpp:2965-3076`) remain correct; coinstake/coinbase rejection is enforced (`validation.cpp:860-866`).
- **Blackcoin V3.2 fee/maturity:** deterministic block-time rule `tx_verify.cpp:182-187,228-229`; block-level conservation `validation.cpp:2549-2557`; PoS assembly/headroom `miner.cpp:197-204,244-290`.
- **Fee estimation:** `CBlockPolicyEstimator` is not instantiated in `init.cpp:1518-1535` (entire block commented out: `/* // Blackcoin: no RBF ... */`).

### 11.5 Adjacent pre-release fixes committed with Batch 1/2 (2027-01-02)

- **Finding 5 (`RestoreWallet()` BDB sidecar cleanup, `2c530ec81f` / `d4cf2418d4`):** snapshots `.walletlock`, `db.log`, and `database/` before `LoadWallet()`; on failure in a pre-existing directory removes `wallet.dat` plus only newly-created sidecars (never `remove_all()` on a pre-existing dir). Covered by standalone `test/functional/wallet_restore_cleanup.py` (`c634761dda` / `773f3966c0`, all 4 cases incl. real corrupt BDB).
- **`CoinStatsIndex::CustomInit()` reversed `DB_MUHASH` log args (`c008b24d3a` / `9367dab4ef`):** fixed to log `entry.muhash` as stored and `out` as computed.
- **`BaseIndex::Rewind(..., nullptr)` `SIGSEGV` (`c634761dda` / `773f3966c0`):** caught by ported `wallet_backup.py --legacy-wallet`; guarded `if (!pindex->pprev)` in `BaseIndex::BlockConnected()` when `best_block_index` is already non-null (genesis) after Blackcoin's `#22` locator fallback. Non-BDB index-restart regression test noted as a follow-up (currently covered by `--legacy-wallet` on BDB builds/CI).
- **`30.x` BDB requirement (`#28710`, `04a7a7a28c`):** upstream `30.x` removes BDB completely and **must NOT be merged as-is**. Retaining full BDB/legacy wallet support (load, stake, backup, restore, and migrate) is a hard Blackcoin requirement; the open design question is how to carry and maintain the BDB backend and legacy wallet paths on top of `30.x+`.
