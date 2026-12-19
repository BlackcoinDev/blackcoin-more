# Blackcoin More 28.4.2 — Complete Mempool Path: Submission → Mempool → Block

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
        └─ Finalize() → CTxMemPool::addUnchecked()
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

- **`sendrawtransaction` RPC** — `src/rpc/mempool.cpp:38`
  - Decodes the raw tx.
  - Checks unspendable outputs against `maxburnamount` (`mempool.cpp:72-84`).
  - Computes `maxfeerate` as `CFeeRate(maxfeerate).GetFee(vsize)`.
  - Calls `BroadcastTransaction(..., max_raw_tx_fee, relay=true, wait_callback=true)`.
- **Wallet** — `CWallet::CommitTransaction()` (`src/wallet/wallet.cpp:2418-2457`)
  - Calls `AddToWallet()` **before** trying to enter the mempool.
  - Calls `SubmitTxMemoryPoolAndRelay()` (`wallet.cpp:2104-2132`).
  - That calls `broadcastTransaction` through the wallet chain interface.
  - **Important:** if the mempool rejects the tx, `CommitTransaction()` only logs the failure; it does not roll back the wallet tx. This is the stuck-transaction behavior seen when sending to unsupported/unknown-witness destinations before the address-decoding fix.
- **`BroadcastTransaction()`** — `src/node/transaction.cpp:34-124`
  1. Checks whether an output already exists in the UTXO set (`ALREADY_IN_UTXO_SET`).
  2. If a tx with the same txid is already in the mempool, does not resubmit it; it may reannounce it.
  3. If `max_tx_fee > 0`, first runs `ProcessTransaction(tx, test_accept=true)` to reject absurd-fee transactions (`MAX_FEE_EXCEEDED`).
  4. Runs the real `ProcessTransaction(tx, test_accept=false)`.
  5. If accepted and relay enabled, calls `AddUnbroadcastTx(txid)` (`txmempool.h:694-700`).
  6. When `wait_callback=true`, waits for the validation-interface queue so wallet/caller state is updated before returning.
  7. Releases `cs_main`, then calls `peerManager->RelayTransaction(txid, wtxid)`.

### P2P transactions

- **Incoming `TX` message** — `src/net_processing.cpp:4916-5113`
  - Ignored while in IBD (`4923-4926`).
  - Decodes with `TX_WITH_WITNESS` (`4928-4929`).
  - Logs transactions creating outputs with witness version `> 1` (`4938-4950`); this is diagnostic logging, not the rejection point.
  - Checks `AlreadyHaveTx(wtxid)` (`4969`); if already in mempool/recent rejects, it returns. A forcerelay peer can reannounce an existing mempool tx.
  - Calls `m_chainman.ProcessTransaction(ptx)` (`5015`).
  - **Valid:** `ProcessValidTx()` (`3641-3667`) forgets tx requests, removes orphan children, relays.
  - **Missing inputs:** enters orphan handling (`5022-5096`), requests unknown parents, and stores the tx in the orphanage instead of mempool.
  - **Invalid:** `ProcessInvalidTx()` (`5097-5099`) records reject filters and potentially penalizes peer.
  - **Fee-reconsiderable failure:** looks for a 1-parent-1-child package in the orphanage and calls `ProcessNewPackage()` (`5100-5111`).

### Packages

- **`testmempoolaccept` RPC** — `src/rpc/mempool.cpp:105-250`
  - Single tx uses `ProcessTransaction(test_accept=true)`.
  - Multiple txs use `ProcessNewPackage(test_accept=true)`, which calls `AcceptMultipleTransactions` without inserting.
- **`submitpackage` RPC** — `src/rpc/mempool.cpp:814-1013`
  - Requires 2..`MAX_PACKAGE_COUNT` txs and `IsChildWithParentsTree(txns)` (`905-907`).
  - Calls `ProcessNewPackage(test_accept=false)`.
  - Then calls `BroadcastTransaction(..., max_tx_fee=0, relay=true, wait_callback=true)` for each tx that made it into the mempool (`944-960`).
- **P2P package relay** — only 1-parent-1-child package discovery in this code (`net_processing.cpp:4990-4995`, `5105-5109`).

---

## 2. Entry into the validation core

### `ProcessTransaction()`

`src/validation.cpp:4571-4586`

```cpp
ChainstateManager::ProcessTransaction(tx, test_accept)
  → AcceptToMemoryPool(active_chainstate, tx, GetTime(),
                       bypass_limits=false, test_accept)
  → active_chainstate.GetMempool()->check(...)
```

`ProcessTransaction` requires `cs_main` to be held. It calls `AcceptToMemoryPool()` with:

- `bypass_limits = false`
- `test_accept` as requested
- `m_pool.check()` afterward (if `-checkmempool` is enabled) to validate internal mempool consistency.

### `AcceptToMemoryPool()`

`src/validation.cpp:1632-1660`

- Builds an `ATMPArgs::SingleAccept(...)` set.
- Creates `MemPoolAccept(pool, active_chainstate)` and runs `AcceptSingleTransaction()`.
- On failure, removes newly added coin-cache entries (`coins_to_uncache`).
- Flushes chainstate periodically.
- Returns a `MempoolAcceptResult` with either success data (`vsize`, base fees, effective feerate, wtxids) or a `TxValidationState` rejection reason.

### `MemPoolAccept::AcceptSingleTransaction()`

`src/validation.cpp:1223-1285`

1. Acquires `m_pool.cs`.
2. `PreChecks()` — cheap policy/context checks.
3. Checks `m_client_maxfeerate` against modified fees/vsize.
4. No RBF check: Blackcoin has replacement disabled.
5. `PolicyScriptChecks()`.
6. `ConsensusScriptChecks()`.
7. If `test_accept`: returns success without inserting.
8. `Finalize()` — inserts into mempool.
9. Emits `TransactionAddedToMempool` if signals are wired.
10. Returns success.

`ProcessTransaction` does **not** add a tx to the mempool if it fails any step before `Finalize()`.

---

## 3. `PreChecks()` — the main mempool admission filter

`src/validation.cpp:778-1016`

This is the heart of admission. Order matters because the code does cheap checks before script execution.

### 3.1 Transaction time model

```cpp
int64_t nTimeTx = (int64_t)tx.nTime;
if (!nTimeTx && static_cast<int32_t>(tx.version) >= 2)
    nTimeTx = GetAdjustedTimeSeconds();
```

`validation.cpp:795-798`

- On Blackcoin, **v1 transactions serialize `nTime`**; v2+ do not.
- If a v2+ tx has `nTime == 0`, the current adjusted time is used as the logical transaction time for checks such as future drift and pre-V3.2 fee rules.
- Signed comparison is used so high-bit versions preserve the 26.2-compatible interpretation.

### 3.2 Structural and contextual checks

`CheckTransaction(tx, state)` (`800-802`) checks basic transaction validity.

Rejected immediately:

- **Coinbase** — only valid in a block (`804-806`).
- **Coinstake** — only valid in a block (`808-810`). PoS coinstakes never enter mempool.
- **Witness before SegWit activation** — `no-witness-yet` (`812-815`).
- **Non-standard** if `require_standard` and `IsStandardTx()` fails (`819-821`).
  - `IsStandardTx()` (`src/policy/policy.cpp:98-162`) checks:
    - tx version range (`version > TX_MAX_STANDARD_VERSION` / `< 1`);
    - weight limit;
    - scriptSig size and push-only;
    - outputs: standard script, dust, bare multisig, OP_RETURN limits.
  - `IsStandard()` rejects `TxoutType::WITNESS_UNKNOWN` (`policy.cpp:92-94`), so unknown witness versions and non-32-byte v1 outputs are rejected at mempool policy. P2A is disabled in Solver and falls into `WITNESS_UNKNOWN`.
- **Too-small** — non-witness serialized size `< MIN_STANDARD_TX_NONWITNESS_SIZE` (`823-825`).
- **Finality** — `CheckFinalTxAtTip()` uses next block height `tip.Height()+1` and tip median time past (`827-832`).
- **Future timestamp** — `nTimeTx > FutureDrift(...)` gives `time-too-new` (`834-837`).
  - `FutureDrift()` (`validation.cpp:144-156`): Protocol V2 allows 15 seconds; pre-V2 allows 10 minutes; regtest PoW exception allows 24 hours.

### 3.3 Duplicate and conflict checks

- Exact wtxid in mempool: `txn-already-in-mempool` (`839-841`).
- Same txid but different witness/wtxid: `txn-same-nonwitness-data-in-mempool` (`842-846`).
- Conflict with any mempool tx spending the same outpoint:
  - `m_pool.GetConflictTx(txin.prevout)` (`848-856`).
  - **Blackcoin RBF is disabled:** conflicts return `txn-mempool-conflict`; there is no replacement logic.
- `Workspace` and `SubPackageState` contain RBF fields only as compiler/upstream remnants; `ReplacementChecks` and package RBF are omitted (`644`, `682`, `1018`, `1040`, `1115`, `1245`, `1336`).

### 3.4 Input lookup and coins view

`validation.cpp:858-892`

- `m_view` is backed first by `m_viewmempool` (`CCoinsViewMemPool`), which resolves both confirmed UTXO coins and outputs of mempool transactions.
- For each input:
  - If the coin is not in the UTXO cache, its outpoint is recorded in `coins_to_uncache` (for failed-submission cleanup).
  - If `m_view.HaveCoin()` is false:
    - If the tx is already known in the UTXO cache by txid, returns `txn-already-known`.
    - Otherwise returns `bad-txns-inputs-missingorspent` (`TX_MISSING_INPUTS`), which is what leaves a P2P tx in the orphanage.
- Ensures the best block backing the coins view equals the active chain tip (`892`).
- Switches `m_view` backend back to dummy so later code cannot silently read uncached coins (`887-890`).

### 3.5 Locktime / relative locktime

`validation.cpp:894-902`

- `CalculateLockPointsAtTip()` computes BIP68 lock points for inputs.
- `CheckSequenceLocksAtTip()` checks they can be satisfied by the next block.
- Failure: `TX_PREMATURE_SPEND` / `non-BIP68-final`.

### 3.6 Consensus input/value/fee checks

`validation.cpp:904-916`

```cpp
const int64_t nMempoolBlockTime =
    tip ? std::max(tip->GetBlockTime() + 1, GetAdjustedTimeSeconds())
        : GetAdjustedTimeSeconds();

Consensus::CheckTxInputs(tx, state, m_view,
                         chain.Height() + 1,
                         ws.m_base_fees,
                         nMempoolBlockTime)
```

`Consensus::CheckTxInputs()` (`src/consensus/tx_verify.cpp:165-235`) checks:

- Inputs exist.
- v2+ logical time uses block time if supplied.
- **Coinbase/coinstake maturity** under Protocol V3.1/V3.2 (`nCoinbaseMaturity`).
- Input values and range.
- `value_in >= value_out` for non-coinstake.
- Fee range.
- **Protocol V3.1 minimum fee**:
  ```cpp
  if (consensus.IsProtocolV3_1(nRuleTime) &&
      txfee_aux < GetMinFee(tx, nRuleTime))
      return TX_CONSENSUS, "bad-txns-fee-not-enough";
  ```
  (`tx_verify.cpp:227-230`)

Then `PreChecks()` repeats the same minimum-fee rule explicitly at `validation.cpp:913-916` using `nFeeRuleTime`:

```cpp
const int64_t nFeeRuleTime =
    consensus.IsProtocolV3_2(nMempoolBlockTime) ? nMempoolBlockTime : nTimeTx;
if (consensus.IsProtocolV3_1(nFeeRuleTime) &&
    ws.m_base_fees < GetMinFee(tx, nFeeRuleTime))
    return TX_CONSENSUS, "bad-txns-fee-not-enough";
```

#### Blackcoin fee floor

`GetMinFee()` (`src/consensus/tx_verify.cpp:237-256`):

- Under Protocol V3.1:
  - `nBytes <= 100`: `MIN_TX_FEE = 10000` sat
  - otherwise: `CFeeRate(TX_FEE_PER_KB).GetFee(nBytes)`
  - `TX_FEE_PER_KB = 100000` sat/kvB = **0.001 BLK/kvB**
- Otherwise uses `DEFAULT_MIN_RELAY_TX_FEE = 100000` sat/kvB.
- `MIN_TX_FEE = 10000` (`src/validation.h:78`), `TX_FEE_PER_KB = 100000` (`validation.h:80`).

### 3.7 Standardness of inputs/witnesses and sigops

- `AreInputsStandard(tx, m_view)` (`918-920`):
  - Rejects non-standard previous output types, including `WITNESS_UNKNOWN`.
  - Computes P2SH sigops and enforces `MAX_P2SH_SIGOPS`.
- `IsWitnessStandard(tx, m_view)` (`922-925`):
  - Checks witness stack/program standardness for P2WSH / nested P2SH, etc.
- `GetTransactionSigOpCost(tx, m_view, STANDARD_SCRIPT_VERIFY_FLAGS)` (`927`).
- Rejects `nSigOpsCost > MAX_STANDARD_TX_SIGOPS_COST` (`951-953`).

### 3.8 Constructing the mempool entry

`validation.cpp:929-949`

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

`validation.cpp:955-969`

1. **Individual min relay fee** unless `bypass_limits`:
   - `modified_fees < min_relay_feerate.GetFee(vsize)` → `TX_MEMPOOL_POLICY`, `"min relay fee not met"`.
   - Cannot be bypassed by package fee aggregation (`956-965`).
2. **`CheckFeeRate()`** unless `bypass_limits` and unless package-feerate mode:
   - `GetMinFee(package_size, GetAdjustedTimeSeconds())` (Blackcoin fixed fee formula)
   - `min_relay_feerate.GetFee(package_size)`
   - Failure returns `TX_RECONSIDERABLE`, `"min fee not met"` or `"min relay fee not met"`.

`CheckFeeRate()` is at `validation.cpp:713-728`.

### 3.10 Ancestor/descendant limits

`validation.cpp:971-1011`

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
- In `Finalize()` no conflict eviction (`1115`).
- In `AcceptSingleTransaction()` no replacement call (`1245`).
- In `AcceptPackage()` no package RBF (`1040`, `1336`).

---

## 4. Script validation

### 4.1 Policy script checks

`MemPoolAccept::PolicyScriptChecks()` — `validation.cpp:1045-1071`

- Runs `CheckInputScripts()` with `STANDARD_SCRIPT_VERIFY_FLAGS`.
- `STANDARD_SCRIPT_VERIFY_FLAGS` (`src/policy/policy.h:105-118`) includes:
  - P2SH, DERSIG, LOW_S, NULLDUMMY
  - CLTV, CSV, WITNESS
  - strict encoding, minimal data, cleanstack, minimalif, nullfail
  - **Taproot**, discourage upgradable witness programs, witness pubkey type, const script code, etc.
- Special handling on failure: if tx has no witness, it retries without WITNESS/CLEANSTACK to classify failures as `TX_WITNESS_STRIPPED` when only witness validation fails (`1060-1066`).
- This is where scripts actually execute for policy.

### 4.2 Consensus script checks + script cache

`MemPoolAccept::ConsensusScriptChecks()` — `validation.cpp:1073-1104`

- Gets `GetBlockScriptFlags(*tip, chainman)`:
  - `P2SH | DERSIG | LOW_S`
  - WITNESS if SegWit active
  - CLTV + NULLDUMMY if Protocol V3
  - CSV if deployment active
  - TAPROOT if deployment active
  - Protocol V3.2 adds `SCRIPT_VERIFY_DISCOURAGE_UPGRADABLE_WITNESS_PROGRAM` (`validation.cpp:2193-2195`)
- Calls `CheckInputsFromMempoolAndCache()` (`validation.cpp:411-447`):
  - Verifies every input coin matches either mempool parent or UTXO set.
  - Re-runs `CheckInputScripts()` with `cacheSigStore=true`, `cacheFullScriptStore=true`.
  - This populates the validation cache that `ConnectBlock()` will later reuse.
- If this fails after policy checks passed, the node logs `BUG! PLEASE REPORT THIS!` and `Assume(false)` (`1096-1100`). That indicates a bug in the policy flag set, not a normal rejection path.

---

## 5. Final insertion and mempool lifecycle

### 5.1 `Finalize()`

`validation.cpp:1106-1131`

- No conflicting mempool tx eviction (RBF disabled).
- Calls `m_pool.addUnchecked(*entry, ws.m_ancestors)` (`1118`).
- For non-package, non-bypass mode:
  - Calls `LimitMempoolSize()` (`1124-1125`).
  - If tx was immediately evicted by expiry/trim, returns `TX_RECONSIDERABLE` / `"mempool full"` (`1126-1128`).
- For package submission, `Finalize()` does not trim; package trims once at the end to avoid partially evicting package members.

### 5.2 `CTxMemPool::addUnchecked()`

`src/txmempool.cpp:432-485`

- Inserts `CTxMemPoolEntry` into `mapTx` (`437`).
- Applies any pre-existing fee delta from `mapDeltas` (`439-446`).
- Increments memory usage (`451`).
- For each input:
  - Inserts `prevout -> &tx` into `mapNextTx` (`455-458`) — this is the conflict map used by `GetConflictTx()`.
  - Collects parent txids (`457`).
- For each in-mempool parent:
  - Adds parent/child link (`467-469`).
- `UpdateAncestorsOf(true, ...)` updates all ancestors' descendant size/fee/count (`470`).
- `UpdateEntryForAncestors()` computes this entry's ancestor size/fee/count/sigops (`471`).
- Updates:
  - `nTransactionsUpdated`
  - `totalTxSize`
  - `m_total_fee`
  - `txns_randomized`
  - tracepoint (`473-484`)

### 5.3 Notifications

- Single tx: `TransactionAddedToMempool` emitted after `Finalize()` (`validation.cpp:1267-1275`).
- Package: emitted for each successful workspace in `SubmitPackage()` (`1211-1218`).
- Uses `m_pool.GetAndIncrementSequence()`; sequence numbers are visible through mempool sequence RPC/indexing paths.
- `CTxMemPool::removeUnchecked()` increments sequence on removal and emits `TransactionRemovedFromMempool` for non-block removals (`txmempool.cpp:487-499`).
- For block removal (`MemPoolRemovalReason::BLOCK`), it does **not** emit `TransactionRemovedFromMempool`; clients use `BlockConnected` instead (`493-499`, `649-650`).

### 5.4 Size limiting, expiry, and eviction

`LimitMempoolSize()` — `validation.cpp:282-296`

1. `pool.Expire(now - m_opts.expiry)` (`287`)
   - Default expiry in this Blackcoin tree: **48 hours** (`src/kernel/mempool_options.h:22-24`), explicitly changed from upstream 336 hours.
   - Expiration removes the tx and all descendants (`txmempool.cpp:1056-1070`).
2. `pool.TrimToSize(max_size_bytes, ...)` (`293`)
   - Default max mempool size 300 MB (`mempool_options.h:19,41`).
   - While over limit, selects lowest `descendant_score` entry (`txmempool.cpp:1144-1145`), then removes it + descendants (`1159-1172`).
   - `CompareTxMemPoolEntryByDescendantScore` sorts by fee/size, using max(individual modified fee rate, descendant modified fee rate) (`txmempool.h:87-127`).

#### Blackcoin fixed-fee behavior

In `src/txmempool.cpp`:

- Rolling minimum fee state is disabled/commented out (`txmempool.h:309-327`).
- `GetMinFee()` is commented out in `txmempool.h:613-618`.
- `TrimToSize()` does **not** call `trackPackageRemoved()` or raise a rolling min fee (`txmempool.cpp:1136-1189`; comments at `1101-1134`).
- Therefore Blackcoin uses:
  - fixed `GetMinFee()` fee floor,
  - `min_relay_feerate` (default 100000 sat/kvB),
  - static trim based on memory / descendant feerate,
  - no dynamic rolling mempool minimum fee.

### 5.5 Relay and unbroadcast tracking

- Local submission via `BroadcastTransaction()`:
  - Adds to `m_unbroadcast_txids` if accepted and relay requested (`node/transaction.cpp:90-94`).
  - Calls `RelayTransaction()` outside `cs_main` (`119-121`).
- P2P accepted tx: `ProcessValidTx()` calls `RelayTransaction()` (`net_processing.cpp:3662`).
- `RelayTransaction()` uses `CompareTxMemPoolEntryByScore` (base fee/size, not modified fee) to avoid leaking prioritization information (`txmempool.h:129-148`).
- Unbroadcast tx is removed on removal from mempool (`txmempool.cpp:511`).
- On reorg, `removeConflicts()` and `MaybeUpdateMempoolForReorg()` manage pool consistency.

---

## 6. Package submission path

### 6.1 `ProcessNewPackage()`

`validation.cpp:1662-1692`

- `test_accept=true`: `ATMPArgs::PackageTestAccept` → `AcceptMultipleTransactions()`.
  - PreChecks each tx, makes package coins visible via `m_viewmempool.PackageAddTransaction()` (`1333`).
  - Computes aggregate package fee/vsize.
  - Checks package fee rate, package mempool limits, policy scripts.
  - Returns results; does **not** call `ConsensusScriptChecks` or insert.
- Real submission: `PackageChildWithParents` → `AcceptPackage()`.

### 6.2 `AcceptPackage()`

`validation.cpp:1455-1628`

- Enforces well-formed sorted child-with-all-parents topology (`1465-1474`).
- Child inputs must be from package parents or confirmed UTXO (`1486-1507`).
- Acquires `m_pool.cs`.
- For each package tx:
  - If exact wtxid already in mempool: record `MEMPOOL_ENTRY` and de-duplicate (`1528-1539`).
  - If same txid/different wtxid: record `DIFFERENT_WITNESS` (witness replacement not allowed) (`1540-1550`).
  - Otherwise try individual `AcceptSubPackage({tx})` first (`1551-1560`).
  - If individual failure is not fee-reconsiderable or missing inputs, abort package validation (`1561-1574`).
  - Collect remaining txs for multi-tx package evaluation (`1575-1579`).
- `AcceptSubPackage()` (`1429-1453`) delegates single to `AcceptSingleTransaction` with package args, multi to `AcceptMultipleTransactions`.
- `AcceptMultipleTransactions()` (`1288-1398`):
  - PreChecks each tx.
  - `PackageMempoolChecks()` checks package ancestor/descendant limits; package RBF disabled.
  - Computes total package fee/vsize; if package-feerate mode, `CheckFeeRate()` on aggregate.
  - PolicyScriptChecks each tx.
  - If not test accept, `SubmitPackage()`.
- `SubmitPackage()` (`1133-1221`):
  - For each workspace:
    - `ConsensusScriptChecks()` (updates script cache; must see prior package txs in mempool, so submits one-by-one inside loop)
    - Recomputes ancestors for `addUnchecked()`
    - `Finalize()` (no per-tx trimming)
  - After all, `LimitMempoolSize()` at `AcceptPackage:1588`.
  - Then `results_final` checks each tx still exists; evicted package tx becomes `"mempool full"` (`1590-1625`).
  - Signals emitted per successful tx in `SubmitPackage()` (`1211-1218`).

---

## 7. From mempool to block: `BlockAssembler`

### 7.1 Creating a block template

`BlockAssembler::CreateNewBlock()` — `src/node/miner.cpp:159-338`

Callers include:

- PoW mining / `getblocktemplate` (via `src/rpc/mining.cpp` and miner threads)
- PoS staking thread (`PoSMiner()` at `src/node/miner.cpp:780-889`, call at `835-837`)

Steps:

1. `resetBlock()` reserves coinbase weight/sigops (`150-156`).
2. Adds dummy coinbase as `vtx[0]` and placeholder `vTxFees`/`vTxSigOpsCost` (`172-175`).
3. Locks `cs_main`, gets `pindexPrev = tip`, computes height/version (`177-187`).
4. Sets block time:
   - `m_options.pos_block_time` or `GetAdjustedTimeSeconds()` (`189`).
   - For PoS (`pwallet` or `pos_block_time`):
     - Masks block time by `~nStakeTimestampMask` (`193`).
     - Reserves extra 12,000 weight headroom for coinstake (`195`).
5. Sets `m_lock_time_cutoff = pindexPrev->GetMedianTimePast()` (`197`).
6. Locks `m_mempool->cs` and calls `addPackageTxs(*m_mempool, ..., pblock->nTime)` (`201-204`).

### 7.2 `addPackageTxs()` selection algorithm

`miner.cpp:451-588`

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
  - non-final or timestamp-invalid tx via `TestPackageTransactions()` (`367-380`, `562-568`):
    - `IsFinalTx(tx, nHeight, m_lock_time_cutoff)`
    - v1 timestamp:
      - `tx.nTime > GetAdjustedTimeSeconds()` or `(nTime && tx.nTime > nTime)` → fail
    - v2+ has no serialized tx time; no per-tx timestamp check.
  - For PoS, `nTime` is the masked block time passed into `addPackageTxs`; this prevents selecting v1 transactions whose `nTime` exceeds the PoS block time and would later fail `CheckBlock`.
- For selected package:
  - collects ancestors, removes ones already in block with `onlyUnconfirmed()` (`340-350`, `556-559`).
  - `SortForBlock()` sorts by ancestor count (`430-439`) so parents are before children.
  - `AddToBlock()` for each sorted entry (`382-398`):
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
  - `coinbaseTx.nTime` not specifically set here (serialization of coinbase version? `CMutableTransaction` default version 2, no nTime; see `transaction.h` / block validation; actual coinbase tx version maybe default 2)
- **External PoS template** (`!pwallet && pos_block_time`, e.g. `checkkernel`):
  - sets PoS nBits
  - empty coinbase output
  - `coinbaseTx.nTime = pblock->nTime`
  - `pblock->nFlags = BLOCK_PROOF_OF_STAKE`
- **Wallet PoS staking** (`pwallet`):
  - sets `pblock->nBits` PoS target
  - attempts `wallet::CreateCoinStake(..., pblock->nBits, 1, txCoinStake, nFees, destination)` (`miner.cpp:271`)
  - `CreateCoinStake` (`src/wallet/staking.cpp`) selects kernel/coins, adds inputs, builds OP_RETURN carrier + reward outputs, sets `txCoinStake.nTime`, returns false if no kernel; `nFees` from selected mempool txs is incorporated into stake reward (`staking.cpp:512-545`).
  - If coinstake found and `txCoinStake.nTime >= pindexPrev->GetMedianTimePast()+1`:
    - empty coinbase output
    - sets block/coinbase time to coinstake time
    - inserts coinstake at `pblock->vtx.begin() + 1` (`miner.cpp:276`)
    - inserts 0 fee / coinstake sigops into `vTxFees`/`vTxSigOpsCost` to keep arrays aligned (`277-281`)
    - `*pfPoSCancel=false`, logs kernel (`282-287`)
  - If no coinstake: returns `nullptr` (`299-301`), PoS thread sleeps until next window.
  - Sets `pblock->nFlags = BLOCK_PROOF_OF_STAKE` (`302`).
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
  - `ProcessNewBlock` accepts block into block index, validates, then `ActivateBestChain` connects it (`validation.cpp`).
- **PoS staking**:
  - `PoSMiner()` calls `BlockAssembler(...).CreateNewBlock(...)`.
  - If PoS template created, `SignBlock()` signs coinstake/block (`miner.cpp:689-...`), then `ProcessBlockFound()`:
    - verifies `CheckProofOfStake` (`miner.cpp:620`)
    - calls `ProcessNewBlock(shared_pblock, true, true, nullptr)` (`630`).
  - If `ProcessNewBlock` succeeds, block is connected and mempool cleaned.

---

## 8. Block connection: mempool cleanup

`Chainstate::ConnectTip()` / `ConnectBlock()` path:

- At `validation.cpp:2957-2961`, after `ConnectBlock()` succeeds and UTXO view is flushed:
  ```cpp
  if (m_mempool) {
      m_mempool->removeForBlock(blockConnecting.vtx, pindexNew->nHeight);
      disconnectpool.removeForBlock(blockConnecting.vtx);
  }
  ```
- `CTxMemPool::removeForBlock()` (`txmempool.cpp:632-655`):
  - For each tx in block:
    - finds entry in `mapTx`
    - stages and calls `RemoveStaged(stage, true, MemPoolRemovalReason::BLOCK)` (`updateDescendants=true`)
    - calls `removeConflicts(*tx)` to remove any remaining mempool transactions conflicting with the block tx (e.g., same-input spent differently, or descendants spending outputs that block invalidated)
    - clears prioritisation delta
  - Emits `MempoolTransactionsRemovedForBlock(...)` (`649-651`)
  - Resets rolling fee timestamp (though rolling fee is disabled on Blackcoin).
- `RemoveStaged()` (`1048-1054`):
  - Updates ancestors/descendants state (`UpdateForRemoveFromMempool`)
  - Calls `removeUnchecked()` for each entry.
- `removeUnchecked()` (`487-530`):
  - Increments mempool sequence.
  - Does not emit `TransactionRemovedFromMempool` for `BLOCK` reason (clients use `BlockConnected`).
  - Erases inputs from `mapNextTx`.
  - Removes from unbroadcast set.
  - Updates `totalTxSize`, `m_total_fee`, `cachedInnerUsage`, removes from `mapTx`, increments `nTransactionsUpdated`.
- Any mempool tx not included remains in pool if no longer conflicting/invalid; descendants of removed/evicted txs are handled by `RemoveStaged(updateDescendants)` / `removeConflicts` / `removeRecursive`.

### Reorg path

`Chainstate::MaybeUpdateMempoolForReorg()` — `validation.cpp:310-404`

- Disconnected block transactions are iterated in reverse order (earliest first).
- For each non-coinbase/non-coinstake tx:
  - Calls `AcceptToMemoryPool(..., bypass_limits=true, test_accept=false)` (`330-331`).
  - If rejected, removes any dependent transactions recursively (`335`).
  - If accepted, queues txid for `UpdateTransactionsFromBlock()` (`336-338`) to repair parent/child links because reinserted tx may have descendants already in mempool.
- `removeForReorg()` (`txmempool.cpp:592-610`) removes tx that are non-final or spend now-immature coinbase/coinstake outputs and recalculates/updates lock points (`validation.cpp:357-401`).
- Runs `LimitMempoolSize()` again at end (`403`).

---

## 9. Blackcoin-specific behaviors worth remembering

| Area | Behavior in 28.4.2 |
|---|---|
| Fee floor | `MIN_TX_FEE = 10000` sat for ≤100 vbytes; `TX_FEE_PER_KB = DEFAULT_MIN_RELAY_TX_FEE = 100000` sat/kvB (0.001 BLK/kvB) |
| Consensus fee check | `CheckTxInputs()` enforces `bad-txns-fee-not-enough` under Protocol V3.1; `PreChecks()` repeats it |
| Rolling mempool fee | Disabled/commented out; fixed `GetMinFee()` + `min_relay_feerate`; trim removes worst descendant score without raising a rolling fee |
| Mempool expiry | Default 48 hours (`mempool_options.h:24`), not upstream 336 hours |
| RBF | Disabled; any input conflict returns `txn-mempool-conflict`; no replacement checks, no package RBF, no TRUC |
| TRUC | Disabled/omitted |
| Coinbase/coinstake | Rejected as loose mempool transactions; coinstake only constructed by staking and inserted at block `vtx[1]` |
| v1 vs v2 time | v1 has serialized `nTime`; v2+ uses adjusted time / block time; future-drift and v1 block timestamp checks enforced |
| PoS block time | Masked by `nStakeTimestampMask` before mempool selection; extra 12,000 WU reserved for coinstake; coinstake inserted after mempool tx selection with fee/sigops vector alignment |
| Witness policy | Taproot standard; `WITNESS_UNKNOWN` and P2A rejected by policy; Protocol V3.2 block flags add `SCRIPT_VERIFY_DISCOURAGE_UPGRADABLE_WITNESS_PROGRAM` |
| Contextual consensus | Coinbase/coinstake maturity under V3.1/V3.2; V3.2 `nBlockTime` drives rule time; V3.2 `bad-unknown-witness-version` enforced in block validation, not mempool |
| Package support | Child-with-parents packages, 1p1c P2P package relay, package policies/fees; package RBF disabled |
| Fee estimation | `CBlockPolicyEstimator` not present/disabled; no dynamic fee estimation in this path |

---

## 10. Practical consequence for troubleshooting

- A transaction rejected **before `Finalize()`** never enters `mapTx`, never gets a mempool entry, never triggers `TransactionAddedToMempool`, and is not relayed.
- A wallet tx can still be in `wallet.dat`/`mapWallet` and show as unconfirmed even if mempool admission failed, because `CWallet::CommitTransaction()` persists it first and only logs `CommitTransaction(): Transaction cannot be broadcast immediately, ...`.
- A tx with `TX_RECONSIDERABLE` (fee-related failure) may still be accepted via a package/CPFP child; a tx with `TX_MEMPOOL_POLICY` such as `min relay fee not met` cannot be rescued by package feerate (`validation.cpp:955-969`).
- A tx in the mempool is not removed when a block template is constructed; it is removed only when a block containing it is connected via `removeForBlock()`, or by expiry/trim/reorg/conflict.
- PoS blocks select mempool txs using the masked block timestamp before coinstake creation; if you change staking/block timestamp handling, keep the extra 12,000 WU coinstake headroom and `vTxFees`/`vTxSigOpsCost` alignment in `miner.cpp:189-204, 232-282` in sync.
