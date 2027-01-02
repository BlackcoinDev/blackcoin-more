# Blackcoin More Benchmark Enhancements (`src/bench/`)

Source-verified plan for adding Blackcoin-specific benchmarks to `bench_blackmore` (`v29.x-dev`).

## 1. Current Baseline

Running `./build_dev_mode/bin/bench_blackmore -list` currently reports **207** registered benchmarks. All of them are inherited from upstream Bitcoin Core, with only compatibility adjustments:

- **Fee & maturity ports:** `src/bench/block_assemble.cpp` derives `nCoinbaseMaturity` and `GetDustThreshold(...) + 1` from the regtest setup (`DUST_RELAY_TX_FEE = 100000 sat/kvB`).
- **Mainnet block fixture:** `src/bench/data/block3345093.raw` replaces Bitcoin's `block413567.raw` across `CMakeLists.txt`, `checkblock.cpp`, `load_external.cpp`, `readwriteblock.cpp`, `rpc_blockchain.cpp`, and `strencodings.cpp`.
  - Verified fixture metadata: `652,823` bytes, `nVersion = 536870912` (`0x20000000`, `> 6`), `nTime = 1609334080`, `nBits = 0x1a391189`, `nNonce = 0`, `754` transactions, `tx[0].version = 1` (legacy `nTime = 0x5fec7d40`), trailing DER ECDSA `vchBlockSig`.
  - `DeserializeAndCheckBlockTest` therefore exercises PoS block structure, v1 tx parsing, and `CheckBlockSignature()`, **not** `CheckProofOfStake()`, `ConnectBlock()`, or v2+ witness/Taproot transactions.
- **Consensus parameter plumbing:** After `e81518f389`, kernel functions (`GetMinFee`, `CheckTxInputs`, `CheckKernel`, `CacheKernel`, `CheckCoinStakeTimestamp`, `CheckStakeBlockTimestamp`, `GetMedianTimePast`, sequence locks) accept explicit `const Consensus::Params&`. `src/bench/coin_selection.cpp` uses `TestingSetup` so `wallet.chain().chainman()` is non-null.
- **Regtest address & mock backup:** `ADDRESS_BCRT1_UNSPENDABLE` uses Blackcoin's regtest HRP `blrt1...` (`src/wallet/test/util.h:39`). `src/bench/wallet_migration.cpp:36-38` constructs `MockableDatabase` with a path under `test_setup->m_path_root`; `MockableDatabase::Backup(strDest)` itself writes to the supplied destination (`src/wallet/test/util.cpp:189-195`).
- **Known non-Blackcoin noise:** `PrevectorDestructorNontrivial` and `PrevectorDestructorTrivial` print nanobench "iterations overflow" notices under optimization.

**Gap:** There are **zero** dedicated benchmarks for Blackcoin's PoS consensus, staking wallet, `stakeCache`, Scrypt PoW, or v1-vs-v2 transaction wire serialization.

> **CI / `ctest` note:** `src/bench/CMakeLists.txt:80-82` registers:
> ```cmake
> add_test(NAME bench_sanity_check_high_priority
>   COMMAND bench_blackmore -sanity-check -priority-level=high
> )
> ```
> Register lightweight microbenchmarks with `benchmark::PriorityLevel::HIGH` and heavier/setup-intensive benchmarks (e.g., `CreateCoinStake`, full `CheckProofOfStake`, large-wallet scans, repeated Scrypt loops) with `benchmark::PriorityLevel::LOW` so `ctest` stays fast.

---

## 2. Prioritized Benchmark Additions

### Priority 1 — `src/bench/pos.cpp` (PoS Kernel & `stakeCache`)

Link placement: **main `add_executable(bench_blackmore ...)`** (no wallet dependency; links via `bitcoin_node`).

Relevant source functions (current post-`e81518f389` signatures):

- `ComputeStakeModifier(const CBlockIndex* pindexPrev, const uint256& kernel)` — `src/pos.cpp:33`
- `CheckCoinStakeTimestamp(int64_t nTimeBlock, int64_t nTimeTx, const Consensus::Params& params)` — `src/pos.cpp:44`
- `CheckStakeKernelHash(const CBlockIndex* pindexPrev, unsigned int nBits, uint32_t blockFromTime, CAmount prevoutValue, const COutPoint& prevout, unsigned int nTimeTx, bool fPrintProofOfStake = false)` — `src/pos.cpp:77`
- `CheckKernel(CBlockIndex*, unsigned int, uint32_t, const COutPoint&, CCoinsViewCache&, const Consensus::Params&)` — `src/pos.cpp:196`
- `CheckKernel(..., const std::map<COutPoint, CStakeCache>& cache, const Consensus::Params&)` — `src/pos.cpp:201`
- `CacheKernel(std::map<COutPoint, CStakeCache>&, const COutPoint&, CBlockIndex*, CCoinsViewCache&, const Consensus::Params&)` — `src/pos.cpp:247`
- `CheckProofOfStake(CBlockIndex*, const CTransaction&, unsigned int, BlockValidationState&, CCoinsViewCache&, unsigned int, const ChainstateManager&)` — `src/pos.cpp:130`

Proposed benchmarks:

1. **`PosComputeStakeModifier`** (`HIGH`) — single `CHashWriter` SHA-256d baseline (`src/pos.cpp:33-41`).
2. **`PosCheckStakeKernelHash`** (`HIGH`) — pure kernel hash hot path (miss case and hit case, avoiding `BCLog::COINSTAKE` logging overhead).
3. **`PosCheckKernelUncached` vs `PosCheckKernelCached`** (`HIGH` for small N, `LOW` for large N) — modeled directly on `CreateCoinStake()`'s search loop (`src/wallet/staking.cpp:367-374`).
   - Sweep realistic UTXO counts (e.g., `100`, `1,000`, `5,000`) × `nSearchInterval` (up to `nMaxStakeSearchInterval = 60`).
   - Measure **both miss rate (~100% miss)** and **hit case**: on a cache hit, `CheckKernel()` still calls itself recursively **without** the cache (`src/pos.cpp:239-242`) to guard against deep reorgs.
   - **Why this matters:** `-stakecache` defaults to `false` (`DEFAULT_STAKE_CACHE = false`, `src/node/miner.h:51`). These numbers quantify whether enabling `-stakecache` pays off, and at what wallet size / reorg rate.
   - **Code observation to benchmark explicitly:** `CreateCoinStake()` loops `n = 0..std::min(nSearchInterval, 60)` in **1-second steps** (`src/wallet/staking.cpp:368`) while `CheckCoinStakeTimestamp()` enforces `nStakeTimestampMask = 0xf` (16-second slots). Adding a 1-second vs 16-second step comparison shows potential wasted work directly.
4. **`PosCacheKernelPopulate` and `PosCacheKernelReorgRefresh`** (`LOW`) — measures initial cache fill and the ancestor-hash check/refresh path added for reorg safety (`src/pos.cpp:249-258`).
5. **`PosCheckProofOfStake`** (`LOW`) — full validation path (`view.GetCoin` + `spent_outputs` lookup + `PrecomputedTransactionData::Init` + `VerifyScript` + `CheckStakeKernelHash`) parameterized by the four supported kernel script types (`IsStakingSupportedKernelType` in `src/wallet/staking.h:65-71` (`:64-76` with helper)):
   - `TxoutType::PUBKEY` (`P2PK`)
   - `TxoutType::PUBKEYHASH` (`P2PKH`)
   - `TxoutType::WITNESS_V0_KEYHASH` (`P2WPKH`)
   - `TxoutType::WITNESS_V1_TAPROOT` (`P2TR`)

Reuse the synthetic `CBlockIndex` chain and `CoinsViewTest` helper pattern from `src/test/pos_tests.cpp` rather than inventing a second fixture.

---

### Priority 2 — `src/bench/scrypt.cpp` (Scrypt PoW & Header Hashing)

Link placement: **main `add_executable(bench_blackmore ...)`** (no wallet dependency; follow `src/bench/crypto_hash.cpp` style).

Relevant source functions:

- `scrypt_1024_1_1_256(const char* input, char* output)` — `src/crypto/scrypt.h:9`, allocates `SCRYPT_SCRATCHPAD_SIZE` (`131,072 + 63` bytes) per call (`src/crypto/scrypt.cpp:564-568`).
- `scrypt_1024_1_1_256_sp_generic(const char* input, char* output, char* scratchpad)` — `src/crypto/scrypt.h:10`.
- `scrypt_1024_1_1_256_sp_sse2(...)` / `scrypt_1024_1_1_256_sp_detected(...)` — only when `USE_SSE2` is defined (`src/crypto/scrypt.h:12-26`, controlled by `-DENABLE_SSE2=ON` on x86/x86_64).
- `CBlockHeader::GetPoWHash()` — `src/primitives/block.cpp:21-26`.
- `CBlockHeader::GetHash()` — `src/primitives/block.cpp:14-19` (`GetPoWHash()` when `nVersion <= 6`, SHA-256d `CHashWriter` when `nVersion > 6`).

Proposed benchmarks:

1. **`Scrypt_1024_1_1_256`** (`HIGH` with single header per op, or `LOW` if batched) — end-to-end 80-byte block header hash via `scrypt_1024_1_1_256()`, including scratchpad setup cost.
2. **`Scrypt_1024_1_1_256_GenericReusableSP`** (`LOW`) — calls `scrypt_1024_1_1_256_sp_generic()` with a pre-allocated scratchpad to isolate allocation/stack overhead from Salsa20/8 rounds.
3. **`Scrypt_1024_1_1_256_SSE2`** (`#if defined(USE_SSE2)`, `LOW`) — directly compares SSE2 vs generic on x86_64 CI/release builds (`ENABLE_SSE2=ON`).
4. **`BlockHeaderGetHash_LegacyV6` vs `BlockHeaderGetHash_V7Plus`** (`HIGH`) — measures the exact `nVersion > 6` switch in `src/primitives/block.cpp:16-18` (Scrypt vs SHA-256d).
5. **`BlockHeaderGetPoWHash`** (`LOW`) — measures the real historical PoW header path (`CheckBlockHeader` / `CheckProofOfWork`).

Use `bench.batch(1).unit("hash")` (or `batch(N)` for header arrays) and mutate one header byte (`nNonce++`) per iteration so the compiler cannot hoist the result.

---

### Priority 3 — `src/bench/staking.cpp` (Wallet Staking Hot Paths)

Link placement: **inside `if(ENABLE_WALLET)`** in `src/bench/CMakeLists.txt` (depends on `bitcoin_wallet` and `src/wallet/staking.cpp`).

Relevant source functions:

- `GetStakeWeight(const CWallet&)` — `src/wallet/staking.cpp:104-144` (returns `0` immediately for `WALLET_FLAG_AVOID_REUSE` at `:106-108`; otherwise calls `GetBalance(..., avoid_reuse=false)` at `:112`, `SelectCoinsForStaking`, `GetTxDepthInMainChain`, `SaturatingAdd`).
- `AvailableCoinsForStaking(...)` — `src/wallet/staking.cpp:146-249` (scans `wallet.mapWallet`, checks `IsTxImmature`, `CachedTxIsTrusted`, depth, `m_min_staking_amount`, `IsStakingSupportedScript`, `IsMine`).
- `SelectCoinsForStaking(...)` — `src/wallet/staking.h:84` (definition `src/wallet/staking.cpp:252`).
- `CreateCoinStake(...)` — `src/wallet/staking.cpp:302` (combines `SelectCoinsForStaking`, optional `CacheKernel`, `CheckKernel` search loop, `GetStakeCombineThreshold = 250 * COIN` / `GetStakeSplitThreshold = 500 * COIN`, `OP_RETURN` carrier construction, and signing).

Proposed benchmarks (all `LOW` unless tiny):

1. **`StakingAvailableCoins_500` / `_5000`** — measures `AvailableCoinsForStaking()` scaling with wallet size and mixed script types (including unsupported scripts filtered by `IsStakingSupportedScript()`).
2. **`StakingGetStakeWeight`** — measures `getstakinginfo` / UI weight recomputation cost on a populated synced wallet (both `avoid_reuse=false` normal path and `avoid_reuse=true` early-return path).
3. **`StakingSelectCoins`** — measures `SelectCoinsForStaking()` across fragmented dust vs mature large UTXOs.
4. **`StakingCreateCoinStake_NoCache` vs `_WithCache`** — compares `CreateCoinStake()` with `-stakecache=0` vs `-stakecache=1` using a regtest `TestingSetup`, a valid `SignKey` (`GetOrCreateSignKey()`), and a difficulty where kernels reliably miss/hit.
5. **`StakingCombineAndSplit`** (optional) — stresses `GetStakeCombineThreshold()` (`250 * COIN`) and `GetStakeSplitThreshold()` (`500 * COIN`) paths using small P2PK/P2PKH outputs (measuring bidirectional combining).

> **Setup caveat:** `CreateCoinStake()` expects a real `SignKey` destination (`GetOrCreateSignKey()`), mature confirmed coins (`nCoinbaseMaturity = 10` on regtest), and a non-null `chainman` (`wallet.chain().chainman().GetConsensus()`). Use `MakeNoLogFileContext<TestingSetup>()` (default `ChainType::REGTEST`).

---

### Priority 4 — `src/bench/transaction.cpp` (v1 vs v2 Wire Serialization)

Link placement: **main `add_executable(bench_blackmore ...)`** (no wallet dependency).

Relevant source logic:

- `SerializeTransaction` / `UnserializeTransaction` — `src/primitives/transaction.h:229-304`.
  - When `static_cast<int32_t>(tx.version) < 2`: reads/writes 4-byte `nTime` immediately after `version`.
  - When `static_cast<int32_t>(tx.version) >= 2`: omits `nTime` on the wire and sets `tx.nTime = 0` on deserialize.

Proposed benchmarks (`HIGH`):

1. **`TxSerialize_V1_NoWitness` / `TxDeserialize_V1_NoWitness`** — legacy `version = 1` with `nTime`.
2. **`TxSerialize_V2_NoWitness` / `TxDeserialize_V2_NoWitness`** — modern `version = 2` without `nTime`.
3. **`TxSerialize_V2_Witness` / `TxDeserialize_V2_Witness`** — `version = 2` with P2WPKH / P2TR witness stacks (`TX_WITH_WITNESS`).
4. **`TxHighBitVersion_Serialize`** (sanity/edge case, optional) — verifies the signed `static_cast<int32_t>(tx.version) < 2` branch doesn't regress in size/perf.

Use realistic multi-input/multi-output transactions (e.g., 2 inputs / 2 outputs and 10 inputs / 10 outputs) and `bench.batch(tx_size).unit("byte")` for direct throughput comparisons.

---

### Priority 5 — Secondary Blackcoin Consensus / Policy Benchmarks (Optional)

Smaller targeted additions worth considering after Priorities 1–4:

| Benchmark | File | Source target | What it covers |
|---|---|---|---|
| `BlockSignature_P2PK` vs `BlockSignature_OpReturn` | `src/bench/pos.cpp` | `CheckBlockSignature()` (`src/validation.cpp:3705-3743`) | ECDSA block signature verification for bare `P2PK` vs `OP_RETURN` carrier (note `CheckBlockSignature` is currently `static` — either expose for test/bench or invoke via `CheckBlock()`). |
| `GetMedianTimePast_PreV2` vs `_V2Plus` | `src/bench/pos.cpp` | `CBlockIndex::GetMedianTimePast(consensus)` (`src/chain.h:312`) | 11-block sort (pre-V2) vs O(1) `GetBlockTime()` (V2+). |
| `GetMinFee_PreV3_1` vs `_V3_1Plus` | `src/bench/pos.cpp` or `crypto_hash.cpp` | `GetMinFee()` (`src/consensus/minfee.cpp:18-45`) | Consensus minimum fee helper with explicit `Consensus::Params`. |
| `ConnectBlock_PoS` | `src/bench/pos.cpp` | `ConnectBlock()` (`src/validation.cpp:2273,2499-2507`; totals built at `:2449-2454`) | Full PoS block connection including `CheckProofOfStake()` and the v3.2 block-level conservation-of-money invariant (`LOW`). |
| Modern witness block fixture | `src/bench/data/` | post-Taproot block (`> 6,165,000`) | Optional second fixture alongside `block3345093.raw` to measure SegWit/Taproot JSON/deserialization throughput (note recent mainnet blocks are small, e.g., `6172814` is `16,538` bytes / `51` txs). |

---

## 3. CMake Wiring Sketch (`src/bench/CMakeLists.txt`)

```cmake
# Inside add_executable(bench_blackmore ...):
  pos.cpp
  scrypt.cpp
  transaction.cpp

# Inside if(ENABLE_WALLET):
  target_sources(bench_blackmore
    PRIVATE
      ...
      staking.cpp
  )
```

---

## 4. Verification & Usage Checklist

When implementing each file:

1. Check both `ENABLE_WALLET=ON` and `ENABLE_WALLET=OFF` builds (`staking.cpp` must stay inside `if(ENABLE_WALLET)`).
2. On x86_64, test both `-DENABLE_SSE2=OFF` (generic) and `-DENABLE_SSE2=ON` (SSE2) for `src/bench/scrypt.cpp`.
3. Verify `bench_blackmore -sanity-check -priority-level=high` stays fast (keep heavy setup / `scrypt` / `CreateCoinStake` at `PriorityLevel::LOW`).
4. Run targeted filters first:
   ```bash
   ./build_dev_mode/bin/bench_blackmore -filter="Pos.*|Scrypt.*|BlockHeader.*|Staking.*|Tx.*" -min-time=1
   ```
5. Use the `PosCheckKernelUncached` / `PosCheckKernelCached` and `StakingCreateCoinStake_*` results to decide whether `DEFAULT_STAKE_CACHE` (`src/node/miner.h:51`) or the 1-second search loop (`src/wallet/staking.cpp:368`) warrants follow-up optimization.
