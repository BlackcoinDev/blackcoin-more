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
- **Wallet** — `CWallet::CommitTransaction()` (`src/wallet/wallet.cpp:2427-2465`)
  - Calls `AddToWallet()` **before** trying to enter the mempool.
  - Calls `SubmitTxMemoryPoolAndRelay()` (`wallet.cpp:2113-2141`).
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

| Area                 | Behavior in 28.4.2                                                                                                                                                               |
| -------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Fee floor            | `MIN_TX_FEE = 10000` sat for ≤100 vbytes; `TX_FEE_PER_KB = DEFAULT_MIN_RELAY_TX_FEE = 100000` sat/kvB (0.001 BLK/kvB)                                                            |
| Consensus fee check  | `CheckTxInputs()` enforces `bad-txns-fee-not-enough` under Protocol V3.1; `PreChecks()` repeats it                                                                               |
| Rolling mempool fee  | Disabled/commented out; fixed `GetMinFee()` + `min_relay_feerate`; trim removes worst descendant score without raising a rolling fee                                             |
| Mempool expiry       | Default 48 hours (`mempool_options.h:24`), not upstream 336 hours                                                                                                                |
| RBF                  | Disabled; any input conflict returns `txn-mempool-conflict`; no replacement checks, no package RBF, no TRUC                                                                      |
| TRUC                 | Disabled/omitted                                                                                                                                                                 |
| Coinbase/coinstake   | Rejected as loose mempool transactions; coinstake only constructed by staking and inserted at block `vtx[1]`                                                                     |
| v1 vs v2 time        | v1 has serialized `nTime`; v2+ uses adjusted time / block time; future-drift and v1 block timestamp checks enforced                                                              |
| PoS block time       | Masked by `nStakeTimestampMask` before mempool selection; extra 12,000 WU reserved for coinstake; coinstake inserted after mempool tx selection with fee/sigops vector alignment |
| Witness policy       | Taproot standard; `WITNESS_UNKNOWN` and P2A rejected by policy; Protocol V3.2 block flags add `SCRIPT_VERIFY_DISCOURAGE_UPGRADABLE_WITNESS_PROGRAM`                              |
| Contextual consensus | Coinbase/coinstake maturity under V3.1/V3.2; V3.2 `nBlockTime` drives rule time; V3.2 `bad-unknown-witness-version` enforced in block validation, not mempool                    |
| Package support      | Child-with-parents packages, 1p1c P2P package relay, package policies/fees; package RBF disabled                                                                                 |
| Fee estimation       | `CBlockPolicyEstimator` not present/disabled; no dynamic fee estimation in this path                                                                                             |

---

## 10. Practical consequence for troubleshooting

- A transaction rejected **before `Finalize()`** never enters `mapTx`, never gets a mempool entry, never triggers `TransactionAddedToMempool`, and is not relayed.
- A wallet tx can still be in `wallet.dat`/`mapWallet` and show as unconfirmed even if mempool admission failed, because `CWallet::CommitTransaction()` persists it first and only logs `CommitTransaction(): Transaction cannot be broadcast immediately, ...`.
- A tx with `TX_RECONSIDERABLE` (fee-related failure) may still be accepted via a package/CPFP child; a tx with `TX_MEMPOOL_POLICY` such as `min relay fee not met` cannot be rescued by package feerate (`validation.cpp:955-969`).
- A tx in the mempool is not removed when a block template is constructed; it is removed only when a block containing it is connected via `removeForBlock()`, or by expiry/trim/reorg/conflict.
- PoS blocks select mempool txs using the masked block timestamp before coinstake creation; if you change staking/block timestamp handling, keep the extra 12,000 WU coinstake headroom and `vTxFees`/`vTxSigOpsCost` alignment in `miner.cpp:189-204, 232-282` in sync.

---

## 11. Security review: flaws, bugs and exploits

**Scope:** Historical `28.4.2` baseline (2026-12-19) with **2027-01-02 `v28.x-dev` (`773f3966c0`) status updated inline below**. This section separates remaining/live issues from historical bugs that are already fixed in this tree, and from intentional policy trade-offs. It complements `agent/audits/security_audit_28.4.2.md`, `agent/audits/pos_security_audit_28.4.2.md`, `agent/audits/v2842_network_audit_report.md`, and `agent/double-fee-bug.md`.

### 11.1 Issue status in the current `v28.x-dev` tree (`773f3966c0`; release branch `28.x` not yet synced)

| ID       | Severity                     | Area                                | Location                                                                                  | Summary                                                                                                                                                                                                                                                                                       |
| -------- | ---------------------------- | ----------------------------------- | ----------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **M-01** | **Closed (active at `6,165,000`)** | Consensus / Taproot activation | `validation.cpp:2181-2184`, `script/interpreter.cpp:1920-1922`, `policy/policy.h:105-118` | Mainnet Taproot is active at `6,165,000` (checkpoint `2408a236bc`), closing the pre-activation P2TR anyone-can-spend window. |
| **M-02** | **Fixed (`9e81de7e3a`)**     | Mempool script validation / P2P DoS | `policy/policy.{h,cpp}`, `validation.cpp`, `test/transaction_tests.cpp`                   | Upstream `#33105` `SpendsNonAnchorWitnessProg()` is ported on `v28.x-dev` (`9e81de7e3a`) with `spends_witness_prog` tests (`transaction_tests`, `txvalidationcache_tests` 14/14). |
| **M-03** | **Fixed (`01006db24a`)**     | Standardness / datacarrier policy   | `policy/policy.cpp`, `policy/policy.h`, `test/transaction_tests.cpp`                      | Tightened to `nDataOut > 1` (single `OP_RETURN` allowed; `MAX_OP_RETURN_RELAY = 223` retained) with ratio-bypass regression coverage (`transaction_tests` 12/12). |
| **M-04** | **Fixed (`662ca6410e`, `9367dab4ef`, `d4cf2418d4`)** | Package / 1p1c relay liveness | `net_processing.cpp:3614,3636-3643,3706-3740,3767-3806`, `txrequest.{h,cpp}` | Fixed completely on `v28.x-dev`: orphan preservation on `TX_RECONSIDERABLE` + `MEMPOOL_ENTRY` cleanup (`662ca6410e`), typed `ForgetTxHashOfType()` at main wtxid rejection site only (`d8c1eb7e8d`) + skipping `ProcessInvalidTx()` for package `TX_RECONSIDERABLE` (`a0545eb857`) (`9367dab4ef`), and `Find1P1CPackage()` txid skip/erase in both same-peer and different-peer loops (`9e8e61ae8e`) (`d4cf2418d4`). Verified by `txrequest_tests`, `txpackage_tests`, and `p2p_package_reconsiderable.py`. |
| **M-05** | **Fixed (`662ca6410e`)**     | Package trim result (both paths)    | `validation.cpp:1616-1629`                                                                | Both `AcceptPackage()` trim paths now return `TX_RECONSIDERABLE` / `"mempool full"` (`txpackage_tests` 9/9 incl. `package_evicted_already_in_mempool`). |
| **M-06** | **Medium economic / design** | Fixed fee / no rolling fee          | `txmempool.cpp:1101-1189`, `policy/policy.h:57`, `kernel/mempool_options.h:19,22-24,41`   | Static 300 MB pool, 48h expiry, no rolling minimum fee, and no RBF: pool-fill/trim at the floor fee is an economic DoS surface, and individual min-relay checks make much of the CPFP/package fee logic inert. |
| **M-07** | **Fixed (`57ea7276a7`)**     | Wallet / RPC                        | `wallet/wallet.{h,cpp}`, `wallet/rpc/spend.cpp`, `wallet/test/wallet_tests.cpp`           | `CWallet::CommitTransaction()` returns `bool` + defaulted `err_out`; all 4 RPC call sites throw `RPC_WALLET_ERROR` (`-4`) with persisted txid + broadcast reason (`wallet_tests` 24/24 + live regtest check). Qt GUI warning deferred. |
| **M-08** | **Fixed (`e065b5d5e0`)**     | Consensus-upgrade mempool hygiene   | `validation.{h,cpp}`, `test/mempool_tests.cpp`                                            | Added `EvictMempoolEntriesInvalidAtProtocolTime()` in `ConnectTip()` on `V3_1`/`V3_2` boundary flips (`mempool_tests` 7/7, `validation_chainstate_tests` 2/2). Residual boundaries match `v29.x-dev` (v1 `bad-tx-time`, `WITNESS_UNKNOWN`, backward reorg). |
| **M-09** | **Info / Low**               | Robustness (`SubmitPackage`)        | `validation.cpp:1150-1187`                                                                | `SubmitPackage()` continues after assumed-impossible failures (M-09c; obsolete in `v29.x-dev` changeset path). _(M-09a comparator fix `cf32f171aa`/`f35b60429c` and M-09b `m_unbroadcast_txids` accounting `e08cf9596e`/`439194e58b` are committed in both `28.4.2` and `26.2.2`.)_ |

> **Adjacent `2027-01-02` fixes on `v28.x-dev`:** Finding 5 `RestoreWallet()` sidecar cleanup (`d4cf2418d4`, covered by standalone `wallet_restore_cleanup.py` `773f3966c0`), reversed `CoinStatsIndex::CustomInit()` `DB_MUHASH` log args (`9367dab4ef`), high-S PoS compact-block signature test (`9367dab4ef`), `BaseIndex::Rewind(..., nullptr)` `SIGSEGV` guard (`773f3966c0`, caught by ported `wallet_backup.py --legacy-wallet`; non-BDB restart test noted as follow-up), and dead P2A scaffolding removal (`3063b08cb0`, keeping `CScript::IsPayToAnchor()`). Detailed M-01..M-09 write-ups below are kept as the historical `28.4.2` baseline.
>
> **Hard `30.x` requirement (`#28710`, `04a7a7a28c`):** upstream `30.x` removes BDB completely and **must NOT be merged as-is**. Retaining full BDB/legacy wallet support (load, stake, backup, restore, and migrate) is a hard Blackcoin requirement; the open design question is how to carry and maintain the BDB backend and legacy wallet paths on top of `30.x+`.

#### M-01: Pre-activation Taproot anyone-can-spend window

- `GetBlockScriptFlags()` only adds `SCRIPT_VERIFY_TAPROOT` when the BIP9 Taproot deployment is active (`validation.cpp:2181-2184`). Before activation, `VerifyWitnessProgram()` returns success for a 32-byte v1 program when the Taproot flag is absent (`interpreter.cpp:1920-1922`).
- Honest nodes' mempools are stricter because `STANDARD_SCRIPT_VERIFY_FLAGS` always includes `SCRIPT_VERIFY_TAPROOT` (`policy.h:112`), and `ConsensusScriptChecks()` also enforces it only if active. So a normal node will not relay an invalid pre-activation P2TR spend.
- A miner can bypass the mempool and place the spend directly in a block; pre-activation block consensus treats it as anyone-can-spend. This applies to `blk1p...` outputs created before activation.
- Audit F-05 tracks this as closing at height `6,165,000` (`agent/audits/security_audit_28.4.2.md`). The audit's 2026-12-15 observation was height `6,150,220`; unless the chain has already reached `6,165,000`, the window is still open (roughly late December 2026 at 64s spacing). After activation, Taproot consensus rules close it automatically.
- Not a mempool-admission bug, but a live exploit path that terminates in block validation and bypasses mempool policy.

#### M-02: CVE-2025-46598 CPU DoS

- `PolicyScriptChecks()` calls `CheckInputScripts()` with standard flags; on failure for a non-witness tx, it retries with two weaker flag combinations to classify witness stripping (`validation.cpp:1052-1067`). `ConsensusScriptChecks()` later runs `CheckInputScripts()` again (`validation.cpp:1096-1098`). Inside `CheckInputScripts()`, a non-mandatory script failure also re-runs the input check with `STANDARD_NOT_MANDATORY_VERIFY_FLAGS` cleared (`validation.cpp:1971-1984`).
- The branch does not contain the CVE-2025-46598 mitigations that landed for Bitcoin Core 30.0:
  - no `SpendsNonAnchorWitnessProg` witness-stripping detection (upstream PR #33105 / `SpendsNonAnchorWitnessProg` helper);
  - no `SigHashCache` per-input legacy/P2SH/SegWit-v0 sighash midstate cache (upstream PR #32473, `92af9f74d7`);
  - no single-script-check validation path / removal of tx-relay peer punishment (upstream PR #33050 / #33788).
- **Attack:** A peer repeatedly sends crafted invalid/non-standard unconfirmed transactions; each costs significant script/sighash CPU. Non-standard failures do not trigger peer discouragement, so the peer can repeat the traffic. This consumes validation time and delays block/tx propagation.
- Upstream rates the CVE **Low**; on Blackcoin's 64-second target spacing, a multi-second validation cost per tx is relatively more disruptive to block propagation. Port the upstream mitigations carefully, keeping consensus script behavior identical.

#### M-03: Multiple `OP_RETURN` outputs bypass standardness/datacarrier limits

- Current condition (`policy.cpp:154-159` in 28.4.2; `policy.cpp:155-160` in 26.2.2):
  ```cpp
  // not more than one data txout per non-data txout is permitted
  // only one data txout is permitted too
  if (nDataOut > 1 && nDataOut > tx.vout.size()/2) {
      reason = "multi-op-return";
      return false;
  }
  ```
- A transaction with 2 data outputs and 2 normal outputs passes (`2 > 1` true, `2 > 4/2` false). More generally, up to half of the outputs can be `OP_RETURN`.
- Each data output is checked individually against `max_datacarrier_bytes` in `IsStandard()` (`policy.cpp:86-90`), so `-datacarriersize` does not limit the transaction's aggregate data bytes. At the default 223 bytes per output, a standard-weight 400k transaction can carry hundreds of `OP_RETURN` outputs and tens of KB of data.
- **History — deliberate in 2014, fossilized by later rollback:**
  - Bitcoin Core 2013 (`a79342479f`) originally allowed only one `OP_RETURN` output (`if (nDataOut > 1)`).
  - Blackcoin's then-maintainer Pavel Vasin deliberately changed this in 2014 (`971f5ada`, "permit one data txout per non-data txout") to allow multiple data outputs bounded to at most one per non-data output. The intended shape was "multiple small records allowed; an all-data multi-output transaction rejected"; no deeper design document exists in the repo.
  - Blackcoin later made zero-value data outputs standard (`39291ef9`, 2017) and raised the old v1.2.5 default `-datacarriersize` to 15,000 bytes (`c1297b17`, 2017), showing an intentional data-carrier-friendly policy in that era.
  - The 2017 "Blackcoin Lore" commit `2fdd12b2ea` replaced newer Core policy code with older Blackcoin v1.2.5-era code, restoring the old condition after the parent tree had Core's `if (nDataOut > 1)`. Later rebases to Core 22/25/26/28 kept this block while modernizing the surrounding policy, leaving a mixed-era rule: old 2014 ratio + modern per-output `datacarriersize` (223) + modern weight limits.
  - `burn` (`b0bf9eb7`, 2017-03-14) and `burnwallet` (`884b05ae`, 2018-07-03) are **not** the reason for the 2014 rule; both create exactly one `OP_RETURN` output, and both RPCs are unaffected by fixing the multiple-output loophole.
  - Commit message and comment say "only one data txout is permitted too", and tests say "Only one TxoutType::NULL_DATA permitted in all cases", but tests (`src/test/transaction_tests.cpp:883-897` in 28.4.2; `851-865` in 26.2.2) only cover the all-data case, not mixed data/non-data outputs.
- **Why it matters now:** the old ratio bound was reasonable with tiny 40-byte data outputs; with modern per-output 223-byte limits, no aggregate cap, and modern weight limits, it permits far more total data than the stated policy intends. This is a policy/spam/block-fill issue, not a theft or consensus-split issue.
- **Burn/data RPC compatibility:** `burn` and `burnwallet` each build a single `scriptPubKey = CScript() << OP_RETURN << data` (or bare `OP_RETURN`) and let wallet change add normal outputs; neither emits multiple data outputs. Larger single-output burn data is a `-datacarriersize` limit question, not a multiple-output question.
- **Use cases:** genuine reasons to preserve multiple data outputs are _independent, separately indexable records_: batch payment receipts/memos, protocol marker + payload fields, batch timestamping/attestations with per-document lookup, or multiple independent applications sharing one transaction. Multiple outputs are **not** a good capacity, fee, privacy, or UTXO-bloat optimization — extra outputs cost more weight, `OP_RETURN` is already public and unspendable/pruned, and capacity should be bounded by total bytes.
- **Gating:** policy-only; no consensus activation gate is needed. A block containing multiple `OP_RETURN` outputs remains consensus-valid under old and new nodes; only relay/mining policy changes.

**M-03 remediation options — keep compatibility, tighten the limit:**

The current rule limits only the **ratio** of data outputs to normal outputs, not **total data bytes**. A fix must add a real limit. Options:

| Option                                | Rule                                                                     | Compatibility                                     | Tightening                                    | Complexity                          |
| ------------------------------------- | ------------------------------------------------------------------------ | ------------------------------------------------- | --------------------------------------------- | ----------------------------------- |
| **A. Aggregate byte budget**          | Total `OP_RETURN` script bytes across the tx must fit one budget         | Multiple data outputs still allowed if total fits | Strong; matches modern Bitcoin Core direction | Low                                 |
| **B. Per-output cap + aggregate cap** | Each output ≤ current `-datacarriersize`; total ≤ new/second cap         | Best for existing multi-output behavior           | Good                                          | Medium                              |
| **C. Keep ratio + add aggregate cap** | Keep current `nDataOut` ratio rule and add total-byte check              | Preserves old shape                               | Good, but two overlapping rules               | Low–Medium                          |
| **D. Cap output count only**          | Allow at most N `OP_RETURN` outputs (e.g. 4), keep per-output size limit | Simple                                            | Partial; max data becomes `N × limit`         | Very low                            |
| **E. Opt-in flag**                    | Default one data output; allow multiple only with a new config flag      | Maximum compatibility                             | Strong locally                                | Medium; inconsistent network policy |

- **Option A — Aggregate byte budget (recommended if no legacy total-data requirement):**
  - Make `-datacarriersize` mean **total `OP_RETURN` script bytes per transaction**, not per output.
  - With default 223: one 223-byte `OP_RETURN` allowed; two 100-byte outputs allowed (total 200); two 200-byte outputs rejected (total 400); many tiny outputs rejected once total exceeds 223.
  - Implementation shape: keep the existing per-output `scriptPubKey.size() > *max_datacarrier_bytes` check in `IsStandard()`; it is redundant under a correct aggregate budget and preserves the contract for direct callers (including fuzz/tests that pass `std::nullopt`). In `IsStandardTx()`, track `unsigned int datacarrier_bytes_left = max_datacarrier_bytes.value_or(0);`, reject each `NULL_DATA` output if `!max_datacarrier_bytes || scriptPubKey.size() > datacarrier_bytes_left` (reason `"datacarrier"`), then subtract its `scriptPubKey.size()` from `datacarrier_bytes_left`; drop `nDataOut` / the old ratio check. Alternatively, remove the `max_datacarrier_bytes` parameter from `IsStandard()` and update all direct callers if that API change is intended.
  - Update `-datacarriersize` help text/man pages/example config to say "aggregate size of data-carrying scriptPubKeys"; update tests that expect `scriptpubkey` vs `datacarrier` reason. Trade-off: a tx with two 200-byte data outputs becomes nonstandard even though it was allowed before, but total data is strictly bounded and operators can raise the limit.
- **Option B — Per-output cap + aggregate cap (best if compatibility means several medium outputs):**
  - Keep current `-datacarriersize` meaning per-output (223 each) and add a transaction-wide limit: fixed total cap (e.g. `4 * MAX_OP_RETURN_RELAY` = 892 bytes), new `-datacarriertotal`, or `N × max_datacarrier_bytes` with constant N (2–4).
  - Pros: existing tools expecting a few medium data outputs keep working; cons: more knobs/docs and total grows if per-output limit is raised unless separately capped.
- **Option C — Keep ratio rule, add byte cap:**
  - Minimal shape change to old policy, but two overlapping rules and an arbitrary total cap; if total cap defaults to 223 the ratio rule adds little. Not recommended unless exact ratio behavior matters.
- **Option D — Cap number of data outputs:**
  - For example `if (nDataOut > 4) reject` while keeping per-output 223-byte cap. Trivial to explain and test, but worst case remains `4 × per_output_limit`; if `-datacarriersize` is raised, total grows. Acceptable stopgap, not a true byte cap.
- **Option E — Opt-in compatibility flag:**
  - Default one `OP_RETURN`; optional new flag allows up to N multiple data outputs. Maximum compatibility but network policy divergence and more settings/testing; overkill unless an active external protocol requires it.
- **Unchanged under any option:** no consensus activation gate; `burn`/`burnwallet` work unchanged; existing blocks remain consensus-valid; only relay/mining standardness changes.
- **Recommendation:** choose **A** for the clean modern rule (aggregate budget via `-datacarriersize`, default 223 total), or **B** if strong compatibility for 2–4 medium data outputs is required. Avoid **C** and **E** for a release fix.

#### M-04: 1p1c/package relay liveness and reject-filter poisoning

This branch predates several upstream package/orphan fixes. Current concrete issues:

1. **`TX_CONFLICT` poisons `RecentRejectsFilter()` — FIXED & COMMITTED (`30e213c1f6` on `28.4.2`; `4e8f9cdec4` on `26.2.2`)**
   - `ProcessInvalidTx()` (`28.4.2` `net_processing.cpp:3609-3613`) and the `ProcessOrphanTx()` / `TX` reject paths (`26.2.2` `net_processing.cpp:3366-3367, 4672-4676`) now exempt `TX_CONFLICT` from reject-filter insertion while still forgetting tx requests.

2. **`DIFFERENT_WITNESS` is passed to `ProcessInvalidTx()` — FIXED & COMMITTED (`30e213c1f6` on `28.4.2`; N/A `26.2.2`)**
   - `ProcessPackageResult()` (`28.4.2` `net_processing.cpp:3713-3721`) now splits `DIFFERENT_WITNESS` out of `INVALID`, skipping `ProcessInvalidTx()` (and reject-filter insertion) while calling `m_txrequest.ForgetTxHash(...)` and `m_orphanage.EraseTx(...)`.

3. **`ForgetTxHash()` cancels txid announcements too**
   - `ProcessInvalidTx()` calls `m_txrequest.ForgetTxHash(ptx->GetWitnessHash())` (`net_processing.cpp:3614`). For witnessless transactions, wtxid == txid, so this cancels txid-typed requests for missing parents from other peers (e.g., orphan resolution / 1p1c).
   - Upstream fix `d8c1eb7e8d` uses typed forgetting, keeping txid announcements when only a wtxid was rejected.

4. **Package `TX_RECONSIDERABLE` erases the orphan child**
   - Invalid package members go through `ProcessInvalidTx()`, which erases the orphan at `net_processing.cpp:3638`.
   - A package feerate failure is specific to that parent/child wtxid pair, not the child itself; another parent version from another peer can still make the package valid. Upstream fix `a0545eb857` keeps the orphan after a package feerate failure.
   - On Blackcoin's default fixed fee floor this path is narrower than on Bitcoin because many low-fee parents fail the individual `minrelay` check as `TX_MEMPOOL_POLICY`; the erasure bug remains for cases that do emit `TX_RECONSIDERABLE`.

5. **`MEMPOOL_ENTRY` hits `Assume(false)`**
   - `ProcessPackageResult()` case `MEMPOOL_ENTRY` calls `Assume(false)` (`net_processing.cpp:3722-3726`). An orphan child that entered the mempool via local RPC/package can later be selected by `Find1P1CPackage()`.
   - Upstream fix `9e8e61ae8e` / #36578 removes children already in the mempool from the orphanage before package selection. Production release builds generally treat `Assume` as a no-op, but debug and `ABORT_ON_FAILED_ASSUME` builds can abort.

#### M-05: Buggy package-trim failure classification

- **First path (newly accepted package tx trimmed) — FIXED & COMMITTED (`7e813e0711` on `28.4.2`; N/A `26.2.2`):** `AcceptPackage()` (`validation.cpp:1598-1603`) now returns `TX_RECONSIDERABLE` via `MempoolAcceptResult::FeeFailure(mempool_full_state, txresult.m_effective_feerate.value(), txresult.m_wtxids_fee_calculations.value())` (matching upstream #36328 / `47c9070b9d`), leaving the `"mempool full"` error string unchanged.
- **Second path (already-in-mempool tx trimmed) — deferred (`28.4.3`):** `validation.cpp:1612-1618` still returns `TX_MEMPOOL_POLICY` because `MempoolTx` does not carry effective-feerate metadata (also deferred upstream).

#### M-06: Fixed-fee/no-rolling-fee mempool model is an economic DoS surface

This is a deliberate design choice (audit M2 marks it WontFix), not an unnoticed bug, but it affects the threat model:

- `CTxMemPool::TrimToSize()` and `Expire()` never raise a rolling minimum fee; `GetMinFee()`/`trackPackageRemoved()` are commented out (`txmempool.cpp:1101-1134, 1136-1189`; `txmempool.h:309-327, 613-618`).
- `min_relay_feerate` defaults to `DEFAULT_MIN_RELAY_TX_FEE = 100000` sat/kvB (`policy.h:57`), equal to `TX_FEE_PER_KB` under V3.1 (0.001 BLK/kvB).
- Default pool limit is 300 MB (`mempool_options.h:19,41`), default expiry is 48 hours (`mempool_options.h:22-24`), versus upstream 336 hours.
- An attacker can fill the pool with floor-fee transactions; because trimming uses descendant score and no rolling fee raises admission requirements, honest floor-fee transactions can be squeezed out at that static cost. With no RBF (`validation.cpp:848-856`; `Finalize` has no conflict eviction), users cannot fee-bump a stuck/conflicting tx individually.
- There is a subtle interaction with package/CPFP policy: `PreChecks()` enforces the individual `min_relay_feerate` floor as `TX_MEMPOOL_POLICY` (`validation.cpp:955-965`) and cannot be rescued by package feerate aggregation. Since `CheckFeeRate()` uses the same static `GetMinFee()` floor with rolling fees disabled, most low-fee parent scenarios never reach the `TX_RECONSIDERABLE` package path; the package/1p1c machinery is mainly useful around temporary mempool-full/trim conditions.
- **Assessment:** If the fixed-fee model is intentional, document the pool-fill cost and avoid relying on package/CPFP fee bumps for low-fee-parent relay. If dynamic fee markets are expected, the rolling-fee removal and package-fee logic need to be redesigned together.

#### M-07: Wallet persists before mempool acceptance

- `CWallet::CommitTransaction()` adds/commits the tx to the wallet first (`wallet.cpp:2434-2447`), then calls `SubmitTxMemoryPoolAndRelay()` (`2462`).
- If mempool admission fails, `CommitTransaction()` only logs:
  `CommitTransaction(): Transaction cannot be broadcast immediately, ...` (`2463`); it does not roll back the wallet tx or return failure to the RPC caller.
- Result: an RPC can report success while the wallet shows an unconfirmed transaction that was not broadcast immediately. Transient failures (for example, a full pool that later drains) are retried by periodic wallet resubmission (`MaybeResendWalletTxs()` -> `ResubmitWalletTransactions(relay=true, force=false)` every 12–24h) and by startup/import resubmission to the local mempool; permanent fee/policy/conflict failures can remain stuck until the user abandons or rebuilds the transaction. This was the operational mechanism behind the earlier unsupported/unknown-witness send issue, and still applies to fee/policy/full-pool/conflict failures.

#### M-08: Mempool is not globally revalidated on consensus activation

- `ConnectTip()` only removes transactions included in or conflicting with the connected block (`validation.cpp:2957-2961`); it does not re-run `PreChecks`/policy/consensus checks over the whole mempool when a time- or height-based rule activates.
- For future consensus changes (or time-gated rule activations), transactions accepted under the old rules can remain in the pool until expiry/trim/restart. A staker could then assemble a template containing a now-invalid transaction, producing a block that peers reject — a block-production liveness risk.
- Current V3.2 is already active on mainnet/testnet/signet, and regtest has `nProtocolV3_2Time = 0`; this is a latent future-fork hygiene issue rather than a current exploit. Note the V3.2 upgrade path also meant a pre-upgrade mempool could contain F-02-style v1 fee/maturity-bypass txs; restarting with the fixed binary reloads `mempool.dat` through `AcceptToMemoryPool` and rejects them, but in-place activation without restart would not revalidate old entries.

#### M-09: Minor correctness / hygiene findings

- **M-09a — Non-strict comparator (FIXED & COMMITTED):** `CompareTxMemPoolEntryByDescendantScore::operator()` previously returned `a.GetTime() >= b.GetTime()` when fee rates tied (`txmempool.h:105-107`); changed to strict `>` to satisfy C++ strict weak ordering (`cf32f171aa` on `28.4.2`, `f35b60429c` on `26.2.2`).
- **M-09b — Unbroadcast memory accounting (FIXED & COMMITTED):** `CTxMemPool::DynamicMemoryUsage()` (`txmempool.cpp:1033-1037`) now includes `memusage::DynamicUsage(m_unbroadcast_txids)` (backport of upstream #35923; `e08cf9596e` on `28.4.2`, `439194e58b` on `26.2.2`).
- **M-09c — `SubmitPackage()` continues after assumed-impossible failures (deferred to `28.4.3`/`26.2.3`):** if `ConsensusScriptChecks()` fails or `CalculateMemPoolAncestors()` fails inside `SubmitPackage()`, the code records an error and `Assume(false)` but does not skip `Finalize()` (`validation.cpp:1150-1187`). The fix must explicitly skip `Finalize()` (and roll back any already-submitted workspace state) on both failure paths so a failed tx never enters the mempool, and the post-loop notification pass (`1203-1219`) also needs an `if (!results.emplace(...).second) continue;` guard so failed txs never emit `TransactionAddedToMempool`. Latent; deferred to the next point release.

#### Deferred non-mainnet issue

- **POS-03 — 256-bit target multiplication overflow on test chains:** `bnTarget *= bnWeight` can overflow in `CheckStakeKernelHash()` on regtest/low-difficulty testnet. This is a medium staking issue on test chains, deferred to a future scheduled fork; it is not reachable on mainnet under normal mainnet difficulty and is not a mempool-admission issue.

### 11.2 Upstream issues adjacent to the mempool-to-block path

These are not all mempool admission bugs, but they affect the same block/tx processing path and were not addressed by the local audit docs:

- **CVE-2025-62859 — compact-block witness-malleation stall:** `PartiallyDownloadedBlock::FillBlock()` (`blockencodings.cpp:204-254`) still calls `CheckBlock()` rather than the upstream witness-mutation check from PR #32646, and `ProcessCompactBlockTxns()` clears download state before `ProcessNewBlock()` (`net_processing.cpp:4025-4078`). A malicious peer with high-bandwidth influence, or `-blocksonly`, can stall block processing.
- **CVE-2026-117346 — 32-bit undo-file position overflow:** `FlatFilePos::nPos` is still `unsigned int` (`flatfile.h:14-19`), while block files are capped at 128 MiB (`node/blockstorage.h:74`). Exploitation is highly impractical (requires a miner producing many nonstandard blocks plus precisely placed reorgs), but the fix from upstream PR #36669 is not in this base.
- **CVE-2025-62861 — TRUC sibling eviction during reorg:** likely **not applicable** here because Blackcoin disables RBF/TRUC and package RBF. Confirm if TRUC remnants are ever re-enabled.

### 11.3 Historical findings and dispositions in this tree

The table records major historical findings along the mempool/validation path and their disposition in the current tree. Fixed entries are not live regressions; the F-05 row is closed by the activation schedule and its residual window is tracked as M-01. Deferred test-chain and accepted-risk/won't-fix items are listed below and in section 11.1.

| ID                                        | Historical exploit / bug                                                                                                                                                                                                                                                       | Impact                                                    | Fix / status                                                                                                                                                                                                                                             |
| ----------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Double-fee bug**                        | `ConnectBlock()` added regular tx fees twice (once via `CheckTxInputs()` and again via `value_in - value_out`), letting a coinstake claim `2× fees + 1.5 BLK`. Mainnet had 7 pre-V3.2 exploit blocks; net unbacked inflation `+24,801.26 BLK` (see `agent/double-fee-bug.md`). | Inflation / broken conservation                           | Fixed and active at Protocol V3.2 (`f2e0730f4f`, `e5ef59148c`). Current code keeps the legacy pre-V3.2 branch at `validation.cpp:2418-2424` and enforces block-level conservation at `2487-2495`.                                                        |
| **F-01**                                  | Header `nFlags` was not covered by the hash; PoW block past `nLastPOWBlock` could claim 10,000 BLK subsidy, and testnet/regtest PoS difficulty checks could be bypassed.                                                                                                       | Critical inflation / chain split                          | Fixed (`ba608efa72` / `e5382dfbbf`): body-derived PoS/PoW checks in `ContextualCheckBlock`/`ConnectBlock` and bidirectional P2P check.                                                                                                                   |
| **F-02**                                  | `Params().nCoinbaseMaturity` accidentally resolved to value-initialized `Consensus::Params{}` with maturity 0; v1 `tx.nTime` could bypass V3.1 maturity and min-fee rules.                                                                                                     | Critical premature spend / zero-fee bypass                | Fixed (`c051adec3a` / `1e4114855a`): explicit pre-V3.1 maturity 0 and V3.2 block-time-based fee/maturity; current `tx_verify.cpp:181-188`, `validation.cpp:913-916`. On all active networks V3.2 is now active.                                          |
| **F-03**                                  | 28.4.1 treated P2A (`51024e73`) as standard/anyone-can-spend while 26.2.1 rejected it; guaranteed chain split on first post-V3.2 P2A spend.                                                                                                                                    | Critical chain split                                      | Fixed (`645cce07db`); Solver maps P2A to `WITNESS_UNKNOWN`, policy rejects it. 26.2.2 also enables Bech32m in descriptor wallets (`5e71e95343`) and intentionally differs only in `DEFAULT_ADDRESS_TYPE` (`LEGACY` vs `BECH32`).                         |
| **F-04**                                  | v2+ tx outputs stored nonzero in-memory `coin.nTime`; local stakers' PoS kernel hash/coin-time checks diverged from peers.                                                                                                                                                     | High local self-fork / UTXO divergence                    | Fixed (`55768746c0` / `1c833d3b3b`): normalize v2+ `coin.nTime = 0` in `AddCoins`/`CCoinsViewMemPool`, guard v1 timestamp handling.                                                                                                                      |
| **F-05**                                  | Pre-activation mainnet Taproot `blk1p...` outputs remain anyone-can-spend in blocks post-V3.2 until Taproot activates.                                                                                                                                                         | High theft of pre-activation P2TR outputs                 | **Closed by deployment schedule**, not code change: resolves at height `6,165,000`. See M-01 for the residual time window.                                                                                                                               |
| **F-06**                                  | PoS block time was masked after mempool tx selection, so v1 txs with timestamps above masked time made stakers produce `bad-tx-time` blocks; tight coinstake weight headroom.                                                                                                  | High staker block-production DoS                          | Fixed (`9a20f60ed9` / `fcff422b42`): mask PoS time before selecting txs, reserve 12,000 WU headroom, align `vTxFees`/`vTxSigOpsCost`; current `miner.cpp:189-204, 232-282`.                                                                              |
| **F-07 / F-09**                           | Wallet change reduction could create negative/dust change; `AvailableCoins()` missed `nDepth < 0` guard.                                                                                                                                                                       | Medium/low wallet send failure / conflicted UTXO exposure | Fixed (`ab207d3b8c` / `1945b5557a`).                                                                                                                                                                                                                     |
| **F-08 / R-02**                           | `checkkernel` with `createblocktemplate=true` always failed on mainnet (`reject-pow`); template missed masked PoS time/weight guard and emitted a PoW-shaped skeleton.                                                                                                         | Medium broken RPC                                         | Fixed on `28.4.2` (`8efa77a43d`, `65e483c0fd`, `5ef9087f6b`); backported to `26.2.2` (`b04868c4a9`, `88ca2d4f9f`, plus final PoS-template backport ready to commit).                                                                                     |
| **POS-01 / POS-02 / POS-04 / POS-07**     | Fake PoS kernel/headers DoS, PoS difficulty presync bounds, sync checkpoint span using `nCoinbaseMaturity`, stale `nStakeModifier` dirty flag.                                                                                                                                 | High/medium PoS/P2P DoS                                   | Fixed in this tree; see `agent/audits/pos_security_audit_28.4.2.md`. `PermittedDifficultyTransition()` further tightened in both branches to gate the `posLimitV2` clamp strictly to mainnet block `319,002` (verified via live scan `10,001..325,000`). |
| **NET-4 / NET-5 / NET-6 / NET-7 / NET-9** | Header-spam map unbounded/lookup bug; feefilter ignored `MAX_MONEY`; 64s block timeout too tight; cached-invalid headers bypassed checkpoint; INV presync fan-out.                                                                                                             | Medium P2P / IBD issues                                   | Fixed in this tree; see `agent/audits/v2842_network_audit_report.md`. NET-9 still has noted residual inbound-only caveats (zero preferred-download peers, slow Tor peers).                                                                               |
| **M-04(1)/(2) / M-05 (1st path)**         | `TX_CONFLICT` / `DIFFERENT_WITNESS` reject-filter poisoning; trimmed package tx misclassified as `TX_MEMPOOL_POLICY`.                                                                                                                                                          | Low P2P / package liveness                                | Fixed & committed (`30e213c1f6` / `7e813e0711` on `28.4.2`; `4e8f9cdec4` on `26.2.2`). Remaining M-04(3)–(5) and M-05 2nd path deferred to `28.4.3`.                                                                                                     |
| **M-09a / M-09b**                         | Non-strict `>=` tie-breaker in `CompareTxMemPoolEntryByDescendantScore`; `m_unbroadcast_txids` omitted from `DynamicMemoryUsage()`.                                                                                                                                            | Info / Low                                                | Fixed in both branches (`cf32f171aa` / `e08cf9596e` on `28.4.2`; `f35b60429c` / `439194e58b` on `26.2.2`). M-09c (`SubmitPackage` fallthrough) deferred to `28.4.3`/`26.2.3`.                                                                            |

#### Accepted-risk / won't-fix dispositions

- **POS-05 — PoS v3 stake-modifier grinding surface using `prevout.hash`:** inherent PoS v3 design; accepted risk, not a code bug.
- **POS-06 — `CheckCanonicalBlockSignature()` not enforced in `CheckBlock()`:** low severity; closed as won't-fix, with enforcement at all live P2P/RPC entry points.

### 11.4 Verified-clean areas in the current mempool path

- **RBF/TRUC are cleanly disabled:** conflicts return `txn-mempool-conflict` (`validation.cpp:848-856`); `ReplacementChecks()` and package RBF are omitted; `Finalize()` does not evict conflicts; TRUC checks are omitted and `TX_MAX_STANDARD_VERSION = 2`.
- **Loose coinbase/coinstake rejection:** both are rejected in `PreChecks()` (`validation.cpp:804-810`); coinstakes are only constructed by staking and inserted at PoS block index 1.
- **V3.2 fee/maturity behavior:** once V3.2 is active, `CheckTxInputs()` and `PreChecks()` use the block/next-block time so v1 `nTime`/`nTime=0` cannot bypass maturity or minimum-fee rules (`tx_verify.cpp:181-188, 227-230`; `validation.cpp:913-916`).
- **Script-flag consistency:** `STANDARD_SCRIPT_VERIFY_FLAGS` is a superset of block consensus flags, so `ConsensusScriptChecks()` is not expected to fail after `PolicyScriptChecks()` under correct code (the remaining `Assume(false)` is tracked as a latent robustness issue in M-09).
- **Block cleanup:** `removeForBlock()`/`removeConflicts()` properly remove included and conflicting txs, update descendants, clear prioritisation, and suppress `TransactionRemovedFromMempool` for `BLOCK` removals; reorg resurrection skips coinbase/coinstake and rechecks finality/maturity.
- **PoS assembly:** masked PoS time is applied before mempool tx selection; the coinstake weight headroom, timestamp equality, and `vTxFees`/`vTxSigOpsCost` alignment are in place; coinstake insertion happens after selection with the expected vectors.

### 11.5 Suggested priority order

1. **If before height `6,165,000`:** treat pre-activation `blk1p...` outputs as unsafe until activation; verify current chain height. No code patch is needed if activation is imminent; otherwise the only fix is the deployed consensus activation.
2. **Backport/implement CVE-2025-46598 mitigations** (M-02) carefully, preserving consensus script results on all networks and keeping 26.2/28.4 compatibility in mind.
3. **Fix the multi-OP_RETURN standardness rule** (M-03): choose a tightening model from M-03 options A–E — recommended A (aggregate `-datacarriersize` byte budget) or B (per-output cap plus aggregate cap) if compatibility for several medium outputs is required; update unit/functional tests and `-datacarriersize` help/man pages accordingly.
4. **Port the remaining package/1p1c liveness fixes** (M-04(3)–(5), deferred to `28.4.3`): add typed `ForgetTxHash`, keep orphans after package feerate failures, and handle `MEMPOOL_ENTRY` without `Assume(false)`. _(M-04(1)/(2) and M-05 first path are already committed in `30e213c1f6` / `7e813e0711` / `4e8f9cdec4`.)_
5. **Decide on the fee-market design** (M-06): either explicitly accept the static-floor 300 MB/48h pool-fill exposure, or redesign rolling fees/package fee handling together rather than re-enabling rolling fees in isolation.
6. **Address wallet broadcast reporting** (M-07) if users need immediate confirmation that mempool admission succeeded, and add future-fork mempool revalidation notes/tests (M-08).
