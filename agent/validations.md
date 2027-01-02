# Blackcoin More v29.5.0 — Validation Architecture

**Last Updated:** 2027-01-02 (v29.5.0 audit refreshed against `v29.x-dev` `ddace50e82`; originally 2026-12-20 against v28.4.2)
All validation checks traced directly from Blackcoin More **`v29.5.0`** (`v29.x-dev` `ddace50e82`; unprefixed line anchors refer to `v29.x-dev`, not `v28.x-dev`) source code (including Protocol V3.2, `nProtocolV3_2Time = 1796043600` / `2026-11-30 13:00:00 UTC`). Historical v28.4.2 line numbers in the tables below have shifted after the v29.5 merge, `e81518f389` Params refactor, and the 2027-01-02 `validation.cpp` additions (`+49` after `:307`, `+50` after `:1628`, `+65` after `:2986`); the current v29.5.0 anchors are listed here and used in the corrected prose:

- `CheckBlockHeader` `validation.cpp:3810` (`:3814`, `:3818`); `HasValidProofOfWork` `:4051-4068`; `ContextualCheckBlockHeader` `:4120` (`:4129`, `:4133-4135`, `:4139-4140`, `:4143-4144`, `:4151-4154`, `:4156-4157`, `:4163-4164`, `:4167-4168`, `:4176-4177`, `:4185-4186`).
- `AcceptBlockHeader` `:4292` (gates `:4308-4314`, `:4318` `duplicate-invalid`, `:4324-4332`, `:4338-4344`, `:4347`, `:4355-4358`, `:4361-4363`, `:4365`).
- `CheckBlock` `:3905` (`fChecked` early return `:3909`; merkle `:3824-3848`; rows `:3920`, `:3924`, `:3935`, `:3939`, `:3941-3943`, `:3945-3949` v1 coinbase time, `:3953`, `:3960-3964`, `:3968`, `:3973`, `:3978`, `:3994-3995`, `:4002`; cache `:4006-4007`).
- `ContextualCheckBlock` `:4198` (rows `:4207`, `:4211-4213`, `:4215-4217`, `:4221-4230`, `:4234-4236`, `:4245-4246`, `:4257`, `:4267-4269`, `:4282-4284`); `CheckWitnessMalleation` `:3857`; `CheckCanonicalBlockSignature` helpers `:4737-4751`, `ProcessNewBlock` call `:4635`; `FillBlock` canonical check `blockencodings.cpp:237-239`; P2P canonical check `net_processing.cpp:1780`.
- `CheckTxInputs` `src/consensus/tx_verify.cpp:166` (rows `:169`, `:182-187` maturity, `:189-192` rule time, `:196-198`, `:203-204`, `:207-208`, `:216-218`, `:223-225`, `:228-229`); mempool caller `validation.cpp:966`; `AddCoins` `coins.cpp:122-134` (`:128`).
- `ConnectBlock` `validation.cpp:2260` (anchors `:2275`, `:2292`, `:2308`, `:2312`, `:2323`, `:2381`, `:2409-2410`, `:2433`, `:2441-2445`, `:2456-2459`, `:2467-2470`, `:2477-2485`, `:2490`/`:2559`, `:2499-2557`, `:2522`/`:2527-2529`, `:2537`/`:2542-2544`, `:2551-2556`, `:2580`); `GetBlockScriptFlags` `:2194` (flags `:2213`, `:2222-2224`, `:2227-2230`, `:2233-2235`, `:2238-2240`, `:2249-2251`).
- `CheckProofOfStake` `src/pos.cpp:130` (`:132`, `:140-143`, `:147-149`, `:151-153`, `:160-164`, `:176-185`, `:184-186`, `:190-191`); `CheckStakeKernelHash` `:77-126` (target comparison `:115`).
- `CheckCoinStakeTimestamp`/`CheckStakeBlockTimestamp` `pos.cpp:44-56`; `AutoSelectSyncCheckpoint` `src/node/blockstorage.cpp:456-478`; `validation.cpp` tx/block definitions `primitives/transaction.h:386-395`, `primitives/block.h:132-140`.


---

## 1. Transaction Validation (`CheckTransaction` in `src/consensus/tx_check.cpp`)

Context-free checks applied to every transaction.

| #   | Check                                                                                                                         | Reject reason                  | Line |
| --- | ----------------------------------------------------------------------------------------------------------------------------- | ------------------------------ | ---- |
| 1   | `vin` is not empty                                                                                                            | `bad-txns-vin-empty`           | 15   |
| 2   | `vout` is not empty                                                                                                           | `bad-txns-vout-empty`          | 17   |
| 3   | Non-witness serialized size × `WITNESS_SCALE_FACTOR` ≤ `MAX_BLOCK_WEIGHT`                                                     | `bad-txns-oversize`            | 20   |
| 4   | Empty outputs (`txout.IsEmpty()`) forbidden unless tx is coinbase or coinstake                                                | `bad-txns-vout-empty`          | 28   |
| 5   | Each `txout.nValue` ≥ 0                                                                                                       | `bad-txns-vout-negative`       | 30   |
| 6   | Each `txout.nValue` ≤ `MAX_MONEY` (`INT64_MAX` in Blackcoin)                                                                  | `bad-txns-vout-toolarge`       | 32   |
| 7   | Cumulative sum of all output values ≤ `MAX_MONEY` (overflow-safe pre-addition check: `txout.nValue <= MAX_MONEY - nValueOut`) | `bad-txns-txouttotal-toolarge` | 35   |
| 8   | No duplicate inputs (same `COutPoint`, CVE-2018-17144)                                                                        | `bad-txns-inputs-duplicate`    | 47   |
| 9   | If coinbase: `scriptSig` size must be 2–100 bytes                                                                             | `bad-cb-length`                | 53   |
| 10  | If non-coinbase: no input may have a null `prevout`                                                                           | `bad-txns-prevout-null`        | 59   |

---

## 2. Block Header Validation & Acceptance (`src/validation.cpp`)

### A. Context-Free Header Checks (`CheckBlockHeader` at current `src/validation.cpp:3810`; historical v28.4.2 `:3708`)

| #   | Check                                                                                       | Reject reason | Line |
| --- | ------------------------------------------------------------------------------------------- | ------------- | ---- |
| 1   | `nVersion` ≥ 7 if `IsProtocolV2(block.GetBlockTime())`                                      | `bad-version` | current 3814 |
| 2   | PoW hash (`GetPoWHash()` — scrypt) satisfies `nBits` target (`fCheckPOW` — PoW blocks only) | `high-hash`   | current 3818 |

**Blackcoin note on `FutureDrift` (`src/validation.cpp:156-168`, current signature takes `const CChain&`, `int64_t`, `const Consensus::Params&`):** Returns `nTime + 15` seconds under Protocol V2+, or `nTime + 10 minutes` pre-V2. When `fPowNoRetargeting && height <= nLastPOWBlock` (regtest), it returns `nTime + 24 hours`. Enforced in `ContextualCheckBlockHeader()` (current `src/validation.cpp:4185-4186`; `CheckBlock()` passes `consensusParams` after `db915c446a`) with `BLOCK_TIME_FUTURE`, keeping `CheckBlockHeader()` free of wall-clock checks.

**Blackcoin note on block hashing (`src/primitives/block.cpp:14-26`):** `GetPoWHash()` always uses `scrypt_1024_1_1_256`. For `nVersion > 6`, `GetHash()` uses SHA-256d; for `nVersion <= 6`, `GetHash()` returns `GetPoWHash()`.

### B. Header-Sync Pre-Validation (`HasValidProofOfWork` at current `src/validation.cpp:4051-4068`; historical `:3949`)

Applied to incoming header batches during header sync:

- **PoS-flagged headers (`header.nFlags & BLOCK_PROOF_OF_STAKE`):** Enforces `(header.GetBlockTime() & nStakeTimestampMask) == 0` under Protocol V2+ (`validation.cpp:4056-4058`), and checks that compact `nBits` decodes to a non-negative, non-overflow, non-zero target ≤ `max(posLimit, powLimit)` (`:4060-4064`).
- **PoW headers:** Runs `CheckProofOfWork(header.GetPoWHash(), header.nBits, consensusParams)` (`:4065`).

### C. Header Acceptance Gates (`AcceptBlockHeader` at current `src/validation.cpp:4292`; historical `:4190`)

Before and around calling `CheckBlockHeader` and `ContextualCheckBlockHeader`:

| #   | Check                                                                                                                                                     | Reject reason                                                   | Line |
| --- | --------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------- | ---- |
| 1   | Cached invalid header at or below last hardened checkpoint                                                                                                | `bad-fork-hardened-checkpoint` / `bad-fork-prior-to-checkpoint` | 4210 |
| 2   | Cached invalid header above last hardened checkpoint                                                                                                      | `duplicate-invalid` (`BLOCK_CACHED_INVALID`)                    | current 4318 |
| 3   | New header whose known parent puts `nHeight` ≤ last hardened checkpoint (checked before rolling timestamp guard)                                          | `bad-fork-hardened-checkpoint` / `bad-fork-prior-to-checkpoint` | 4227 |
| 4   | Rolling sync-checkpoint timestamp guard for off-tip headers: `block.GetBlockTime() >= AutoSelectSyncCheckpoint(tip)->nTime` (returns `BLOCK_HEADER_SYNC`) | `older-than-checkpoint`                                         | 4242 |
| 5   | `CheckBlockHeader()` passes (`fCheckPOW = !fProofOfStake`)                                                                                                | _(propagated)_                                                  | 4245 |
| 6   | Previous block exists in `m_block_index`                                                                                                                  | `prev-blk-not-found`                                            | 4256 |
| 7   | Previous block is not marked invalid (`BLOCK_FAILED_MASK`)                                                                                                | `bad-prevblk`                                                   | 4261 |
| 8   | `ContextualCheckBlockHeader()` passes                                                                                                                     | _(propagated)_                                                  | 4263 |

---

## 3. Contextual Header Validation (`ContextualCheckBlockHeader` in `src/validation.cpp:4018`)

Contextual checks that depend on `pindexPrev` and the active chain.

| #   | Check                                                                                                                                     | Reject reason                        | Line |
| --- | ----------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------ | ---- |
| 1   | `nBits` == `GetNextTargetRequired(pindexPrev, ..., fProofOfStake)`                                                                        | `bad-diffbits`                       | 4028 |
| 2   | Fork depth (`chain.Height() - nHeight`) < `nMaxReorganizationDepth` (500 mainnet/testnet/signet; 50 regtest)                              | `older-than-maxreorg-depth`          | 4033 |
| 3   | If `nHeight > nLastPOWBlock` (10,000 on mainnet): block must be PoS (`fProofOfStake`)                                                     | `reject-pow`                         | 4038 |
| 4   | If `nHeight > nLastPOWBlock`: `CheckStakeBlockTimestamp(block.GetBlockTime())` passes                                                     | `bad-pos-time`                       | 4042 |
| 5   | If checkpoints enabled: `nHeight >= pcheckpoint->nHeight` (no fork older than last hardened checkpoint)                                   | `bad-fork-prior-to-checkpoint`       | 4052 |
| 6   | If checkpoints enabled: hardened checkpoint hash matches (`CheckHardened`)                                                                | `bad-fork-hardened-checkpoint`       | 4055 |
| 7   | Synchronized (rolling) checkpoint passes (`CheckSyncCheckpoint`: `nHeight > AutoSelectSyncCheckpoint(tip)->nHeight`)                      | `bad-fork-prior-to-synch-checkpoint` | 4062 |
| 8   | Block timestamp > `pindexPrev->GetMedianTimePast()`                                                                                       | `time-too-old`                       | 4066 |
| 9   | If `enforce_BIP94`: first block of difficulty period has `block.GetBlockTime() >= pindexPrev->GetBlockTime() - MAX_TIMEWARP`              | `time-timewarp-attack`               | 4075 |
| 10  | Block timestamp ≤ `FutureDrift(chain, GetAdjustedTimeSeconds())` (`+15s` V2+, `+10m` pre-V2, `+24h` regtest; returns `BLOCK_TIME_FUTURE`) | `time-too-new`                       | 4084 |

**Blackcoin note on MTP (`src/chain.h:312-334`):** `GetMedianTimePast(const Consensus::Params&)` (`:312-329`; legacy no-arg overload `:331-334`) returns `GetBlockTime()` since Protocol V2 (the exact previous block timestamp), NOT the median of 11 blocks. This enforces strictly monotonically increasing block timestamps.

**Blackcoin note on timestamps (`src/pos.cpp:44–57`):** `CheckStakeBlockTimestamp(nTimeBlock)` calls `CheckCoinStakeTimestamp(nTimeBlock, nTimeBlock)`. Under Protocol V2+, this requires `(nTimeBlock == nTimeTx) && ((nTimeTx & nStakeTimestampMask) == 0)`. Since `nStakeTimestampMask = 0xf` (15), PoS block timestamps must be multiples of 16 seconds.

**Blackcoin note on rolling checkpoints (`src/node/blockstorage.cpp:456-478`):** `AutoSelectSyncCheckpoint()` walks back **`GetConsensus().nMaxReorganizationDepth`** blocks from the active tip (`blockstorage.cpp:456-465`), i.e. **500** on mainnet/testnet/signet (testnet4 scaffolding) and **50** on regtest — **not `nCoinbaseMaturity`**. `CheckSyncCheckpoint()` rejects any non-genesis block at height ≤ that sync checkpoint (`validation.cpp:4163-4164`).

**Blackcoin note on difficulty adjustment (`src/pow.cpp:54–97`):** Difficulty is recalculated **every block** on separate PoW and PoS tracks (`GetLastBlockIndex` walks back to the previous block of the same type). `CalculateNextTargetRequired` uses an exponential moving average:
`bnNew *= ((nInterval - 1) * nTargetSpacing + 2 * nActualSpacing) / ((nInterval + 1) * nTargetSpacing)`
where `nTargetTimespan = 960s` (16 minutes), `nTargetSpacing = 64s` (60s in V1), and `nInterval = 960 / 64 = 15`. Negative `nActualSpacing` is clamped to `nTargetSpacing` (Protocol V1 retarget fix, `pow.cpp:68`), and `nActualSpacing > 10 * nTargetSpacing` is clamped to `10 * nTargetSpacing` (Protocol V3+, `pow.cpp:70`).

**Blackcoin note on `PermittedDifficultyTransition` (`src/pow.cpp:91-125`, historical `:90-123`):** Active during PRESYNC for pure-PoS heights (`height > nLastPOWBlock + 1`, skipped when `fPoSNoRetargeting` is true or during mixed PoW/PoS eras, which includes testnet/signet/regtest where `nLastPOWBlock = 0x7fffffff`). On mainnet (`height > 10001`), it rejects negative/overflow/zero targets and `new_target > posLimit`, and bounds single-block difficulty increases to prevent forged-work PRESYNC chains:

- When `old_target <= posLimitV2` (Protocol V2/V3): requires `new_target >= 0.75 * old_target` (safe margin below the exact `14/16 = 0.875` minimum).
- When `old_target > posLimitV2` (Protocol V1): requires `new_target >= old_target / 8`, with the `min(old_target / 8, posLimitV2)` clamp gated strictly to the single mainnet V1→V2 transition block (`height == 319002`, hardened in `c1c73953c0`).

**BIP94 status:** `enforce_BIP94 = false` on **all** networks in `src/kernel/chainparams.cpp` (mainnet `:116`, testnet `:237`, testnet4 `:344`, signet `:477`, regtest `:561`). **Correction (v29.5.0 audit):** `src/pow.cpp` contains **no BIP94 period-baseline calculation** — `pow.cpp:78-87` is the ordinary EMA retarget. `enforce_BIP94` appears only in chainparams, `src/validation.cpp:4172-4179`, and `src/node/miner.cpp:75-81`; the `MAX_TIMEWARP = 600` (`src/consensus/consensus.h:33`) check is inactive everywhere.

---

## 4. Block Validation (`CheckBlock` in current `src/validation.cpp:3905`; historical v28.4.2 `:3803`)

Context-free checks on the full block (header + transactions). If `block.fChecked` is already `true`, returns immediately (`current :3909`). The table's line column is the historical v28.4.2 baseline; current v29.5.0 row anchors are in the header map above.

| #   | Check                                                                                                                                                                                                   | Reject reason                            | Line       |
| --- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------- | ---------- |
| 1   | `CheckMerkleRoot()` passes: Merkle root matches AND no Merkle tree malleability (CVE-2012-2459). Runs **before** header checks so a mutated body cannot mark a valid PoS header as `BLOCK_FAILED_VALID` | `bad-txnmrklroot` / `bad-txns-duplicate` | 3731, 3741 |
| 2   | `CheckBlockHeader()` passes (PoW checked only when `fCheckPOW && block.IsProofOfWork()`)                                                                                                                | _(propagated)_                           | 3818       |
| 3   | **Signet only:** `CheckSignetBlockSolution()` passes (when `signet_blocks && fCheckPOW`)                                                                                                                | `bad-signet-blksig`                      | 3823       |
| 4   | Block not empty, tx count × `WITNESS_SCALE_FACTOR` ≤ `MAX_BLOCK_WEIGHT`, non-witness serialized size × `WITNESS_SCALE_FACTOR` ≤ `MAX_BLOCK_WEIGHT`                                                      | `bad-blk-length`                         | 3834       |
| 5   | `vtx[0]` is coinbase                                                                                                                                                                                    | `bad-cb-missing`                         | 3838       |
| 6   | No other tx (`i >= 1`) is a coinbase                                                                                                                                                                    | `bad-cb-multiple`                        | 3841       |
| 7   | Coinbase timestamp (only when `vtx[0]->version < 2` and `vtx[0]->nTime != 0`; current `validation.cpp:3945-3949`): `block.GetBlockTime() <= FutureDrift(..., vtx[0]->nTime ? vtx[0]->nTime : block.GetBlockTime())` | `bad-cb-time` | 3848 |
| 8   | **PoS only:** Coinstake timestamp: `CheckCoinStakeTimestamp(block.GetBlockTime(), vtx[1]->nTime ? vtx[1]->nTime : block.GetBlockTime())`                                                                | `bad-cs-time`                            | 3852       |
| 9   | **PoS only, no SegWit commitment:** coinbase has exactly 1 output and `vout[0].IsEmpty()`                                                                                                               | `bad-cb-not-empty`                       | 3859       |
| 10  | **PoS only, with SegWit commitment:** coinbase has exactly 2 outputs, `vout[0].IsEmpty()`, and `vout[1].nValue == 0`                                                                                    | `bad-cb-not-empty`                       | 3862       |
| 11  | **PoS only:** `vtx.size() >= 2` and `vtx[1]->IsCoinStake()`                                                                                                                                             | `bad-cs-missing`                         | 3867       |
| 12  | **All blocks (PoS and PoW):** No tx at index `i >= 2` is a coinstake                                                                                                                                    | `bad-cs-multiple`                        | 3873       |
| 13  | `fCheckSig && CheckBlockSignature()` passes (see below)                                                                                                                                                 | `bad-blk-signature`                      | 3877       |
| 14  | `CheckTransaction()` passes for every tx                                                                                                                                                                | _(propagated)_                           | 3884       |
| 15  | **Protocol V3.2, v1 txs only (`static_cast<int32_t>(tx->version) < 2`; current `validation.cpp:3994-3995`):** if `tx->nTime != 0`, `block.GetBlockTime() >= tx->nTime`                                          | `bad-tx-time`                            | current 3995 |
| 16  | Legacy SigOps × `WITNESS_SCALE_FACTOR` ≤ `MAX_BLOCK_SIGOPS_COST`                                                                                                                                        | `bad-blk-sigops`                         | 3901       |

**Note on `fChecked` caching (current `src/validation.cpp:4006-4007`; historical `3905`):** `block.fChecked` is only set to `true` when `fCheckPOW && fCheckMerkleRoot && fCheckSig` are all `true`, preventing partial callers (e.g., `submitblock`) from caching a block without verifying `CheckBlockSignature()`.

### `CheckCanonicalBlockSignature` (`src/validation.cpp:4737-4751` current; `ProcessNewBlock` call `:4635`) & `CheckBlockSignature` (`src/validation.cpp:3770-3808` current; historical `:3668`)

Before `CheckBlock()`, `ProcessNewBlock()` (current `:4635-4637`) and P2P block receipt (`src/net_processing.cpp:1780`) call `CheckCanonicalBlockSignature()` (`validation.cpp:4737-4751`; helper `IsCanonicalBlockSignature()`); `PartiallyDownloadedBlock::FillBlock()` (`src/blockencodings.cpp:237-239`) also calls the `const CBlock&` overload so non-canonical compact-block signatures fall back to `GETDATA`:

- **PoW:** `vchBlockSig` must be empty.
- **PoS:** `vchBlockSig` must satisfy both strict DER (`IsDERSignature`) and low-S (`IsLowDERSignature`) without hashtype byte (`haveHashType = false`). Failure sets `BLOCK_INVALID_HEADER` (`bad-signature-encoding`). _(Not called inside `CheckBlock()`, `TestBlockValidity()`, or `ConnectBlock()`.)_

Inside `CheckBlock()`, `CheckBlockSignature()` checks cryptographic validity (using `CPubKey::Verify()`, which uses lax DER parsing and normalizes S):

| Block type                         | Rule                                                                                                                                                                                                                                                   |
| ---------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **PoW**                            | `vchBlockSig` must be **empty** (`3670–3671`)                                                                                                                                                                                                          |
| **PoS**                            | `vchBlockSig` must be **non-empty** (`3673–3674`)                                                                                                                                                                                                      |
| **PoS with P2PK `vout[1]`**        | Extract pubkey from `vout[1]` via `Solver()`, verify `CPubKey(vchPubKey).Verify(block.GetHash(), vchBlockSig)` (`3680–3683`)                                                                                                                           |
| **PoS with `OP_RETURN` `vout[1]`** | Used for SegWit / Taproot / non-P2PK coinstakes (handled in the `else` branch for `v26.2` parity): read first push after `OP_RETURN`, verify `IsCompressedOrUncompressedPubKey()`, verify `CPubKey.Verify(block.GetHash(), vchBlockSig)` (`3684–3701`) |

---

## 5. Contextual Block Validation (`ContextualCheckBlock` in `src/validation.cpp:4096`)

Contextual checks on the full block before writing to disk or connecting to the UTXO set.

| #   | Check                                                                                                                                                                                | Reject reason                                         | Line |
| --- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------- | ---- |
| 1   | Body-derived PoS/PoW target check (`pindexPrev != nullptr`): `block.nBits == GetNextTargetRequired(pindexPrev, ..., block.IsProofOfStake())`                                         | `bad-diffbits`                                        | 4106 |
| 2   | Body-derived PoW cutoff (`nHeight > nLastPOWBlock`): `block.IsProofOfStake()` must be true                                                                                           | `reject-pow`                                          | 4110 |
| 3   | Body-derived PoS timestamp (`nHeight > nLastPOWBlock`): `CheckStakeBlockTimestamp(block.GetBlockTime())`                                                                             | `bad-pos-time`                                        | 4114 |
| 4   | All transactions are final: `IsFinalTx(tx, nHeight, nLockTimeCutoff)`                                                                                                                | `bad-txns-nonfinal`                                   | 4133 |
| 5   | Coinbase `scriptSig` starts with serialized block height (BIP34 — always active)                                                                                                     | `bad-cb-height`                                       | 4143 |
| 6   | `CheckWitnessMalleation()` (`3755`): if SegWit active and witness commitment exists, coinbase witness stack must be 1 item of 32 bytes and witness Merkle root must match commitment | `bad-witness-nonce-size` / `bad-witness-merkle-match` | 4155 |
| 7   | `CheckWitnessMalleation()` (`3755`): if SegWit not active (or no commitment), no transaction may contain witness data                                                                | `unexpected-witness`                                  | 4155 |
| 8   | Full block weight (`GetBlockWeight(block)`) ≤ `MAX_BLOCK_WEIGHT`                                                                                                                     | `bad-blk-weight`                                      | 4166 |
| 9   | **Protocol V3.2:** No output in any transaction may be a witness program with `witness_version > 1` (only v0 SegWit and v1 Taproot allowed)                                          | `bad-unknown-witness-version`                         | 4180 |

**Why checks #1–#3 repeat header checks:** `CBlockHeader::nFlags` is not covered by the block hash, so `ContextualCheckBlock` re-validates difficulty, PoW cutoff, and PoS timestamp against `block.IsProofOfStake()` from the actual block body. `AcceptBlock` (`src/validation.cpp:4464–4470`) then reconciles `pindex->nFlags` with the validated body.

**Blackcoin note on MTP cutoff (`4126–4132`):** `nLockTimeCutoff` uses `pindexPrev->GetMedianTimePast()` when BIP113 (`DEPLOYMENT_CSV`) is active, and `block.GetBlockTime()` otherwise. Because Blackcoin's MTP returns the exact previous block timestamp under Protocol V2+, time-based `nLockTime` evaluates against `pindexPrev->GetBlockTime()`.

---

## 6. Coinbase vs. Coinstake Structural Definitions

Defined in `src/primitives/transaction.h:377–386` and `src/primitives/block.h:132–140`.

| Property         | `IsCoinBase()` (`transaction.h:377`) | `IsCoinStake()` (`transaction.h:382`)                 |
| ---------------- | ------------------------------------ | ----------------------------------------------------- |
| Input count      | Exactly 1                            | ≥ 1                                                   |
| `vin[0].prevout` | Must be null (all zeros)             | Must NOT be null (real UTXO)                          |
| Output count     | Any                                  | ≥ 2                                                   |
| `vout[0]`        | No constraint                        | Must be empty (`nValue == 0 && scriptPubKey.empty()`) |

A block is classified as Proof-of-Stake (`CBlock::IsProofOfStake()`) iff `vtx.size() > 1 && vtx[1]->IsCoinStake()`.

---

## 7. Input Validation (`Consensus::CheckTxInputs` in `src/consensus/tx_verify.cpp:165`)

Called from `ConnectBlock` for every non-coinbase transaction (passing `pindex->GetBlockTime()` under Protocol V3.2, `0` pre-V3.2) and from `MemPoolAccept::PreChecks` (passing `max(tip->GetBlockTime() + 1, GetAdjustedTimeSeconds())`, `validation.cpp:907–909`).

| #   | Check                                                                                                                                                                                                                                                                  | Reject reason                          | Line |
| --- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------- | ---- |
| 1   | All inputs exist and are unspent in the UTXO set (`inputs.HaveInputs(tx)`)                                                                                                                                                                                             | `bad-txns-inputs-missingorspent`       | 169  |
| 2   | If prev output is coinbase or coinstake: must be matured (`nSpendHeight - coin.nHeight >= nMaturity`). `nMaturity` is `nCoinbaseMaturity` (500 mainnet; 10 testnet/signet/regtest) when `is_v3_2 \|\| IsProtocolV3_1(nTimeTx)`, and `0` for pre-V3.1 historical replay | `bad-txns-premature-spend-of-coinbase` | 197  |
| 3   | Each input's coin timestamp ≤ transaction timestamp (`coin.nTime <= nTimeTx`)                                                                                                                                                                                          | `bad-txns-time-earlier-than-input`     | 204  |
| 4   | All input values in `MoneyRange` and overflow-safe cumulative sum (`coin.out.nValue <= MAX_MONEY - nValueIn`)                                                                                                                                                          | `bad-txns-inputvalues-outofrange`      | 208  |
| 5   | **Non-coinstake only:** `nValueIn >= tx.GetValueOut()`                                                                                                                                                                                                                 | `bad-txns-in-belowout`                 | 217  |
| 6   | **Non-coinstake only:** `txfee_aux = nValueIn - value_out` is in `MoneyRange`                                                                                                                                                                                          | `bad-txns-fee-outofrange`              | 224  |
| 7   | **Non-coinstake only (Protocol V3.1+):** `txfee_aux >= GetMinFee(tx, nRuleTime, consensus)` (`tx_verify.cpp:228`)                                                                                                                                                       | `bad-txns-fee-not-enough`              | 229  |

**Blackcoin note on `nTimeTx` & `nRuleTime` (`tx_verify.cpp:177–187`):**

- `v2+` transactions (`static_cast<int32_t>(tx.version) >= 2`) do not serialize `nTime`. When `tx.nTime == 0`, `nTimeTx` uses the caller-provided deterministic `nBlockTime` when non-zero (Protocol V3.2 blocks and `MemPoolAccept`), falling back to `GetAdjustedTimeSeconds()` only when `nBlockTime == 0` (pre-V3.2 `ConnectBlock` / default callers).
- `nRuleTime` is `nBlockTime` under Protocol V3.2 (`nBlockTime && IsProtocolV3_2(nBlockTime)`), and `nTimeTx` otherwise.
- `AddCoins()` (`src/coins.cpp:128`) normalizes `coin.nTime = 0` for all `v2+` transactions so UTXOs are identical across peers regardless of local clock.

**Blackcoin note on `GetMinFee` (`src/consensus/minfee.cpp:18-45`, declarations `src/consensus/tx_verify.h:83-84`; constants `src/consensus/consensus.h:38-39`):**

- Uses `GetVirtualTransactionSize(tx)` (`vsize`).
- Under Protocol V3.1+: `TX_FEE_PER_KB` (`100,000` sat = `0.001 BLK/kvB`), with a flat floor of `MIN_TX_FEE` (`10,000` sat = `0.0001 BLK`) when `vsize <= 100`.
- For coinstakes, outputs may exceed inputs (net gain is the stake reward) and fee checks are skipped here.

---

## 8. Execution Validation (`ConnectBlock` in current `src/validation.cpp:2260`; historical v28.4.2 `:2204`)

Final step: validates against the UTXO set and applies the block.

| #   | Check                                                                                                                                                                  | Reject reason                                    | Line       |
| --- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------ | ---------- |
| 1   | If checkpoints enabled: re-check hardened checkpoint (`CheckHardened`)                                                                                                 | `bad-fork-hardened-checkpoint`                   | 2220       |
| 2   | `CheckBlock()` passes (re-run inside `ConnectBlock`; `BLOCK_MUTATED` triggers fatal disk-corruption error)                                                             | _(propagated)_                                   | 2236       |
| 3   | Defense-in-depth PoW cutoff (`nHeight > nLastPOWBlock && block.IsProofOfWork()`)                                                                                       | `reject-pow`                                     | 2253       |
| 4   | Header/body PoS parity (`!fJustCheck && pindex->IsProofOfStake() != block.IsProofOfStake()`)                                                                           | `bad-block-type-mismatch`                        | 2257       |
| 5   | **PoS (Protocol V3+):** `CheckProofOfStake()` passes (with `vtx[1]->nTime ? vtx[1]->nTime : block.nTime`)                                                              | _(propagated)_                                   | 2267       |
| 6   | BIP30: no existing unspent outputs with same txid (always active in Blackcoin)                                                                                         | `bad-txns-BIP30`                                 | 2325       |
| 7   | `Consensus::CheckTxInputs()` passes for every non-coinbase tx (passes `pindex->GetBlockTime()` under V3.2, `0` pre-V3.2)                                               | _(propagated)_                                   | 2376       |
| 8   | Accumulated fees remain in `MoneyRange` (`!MoneyRange(txfee) \|\| txfee > MAX_MONEY - nFees`)                                                                          | `bad-txns-accumulated-fee-outofrange`            | 2386       |
| 9   | BIP68 sequence locks satisfied (`SequenceLocks`, enforced when `DEPLOYMENT_CSV` is active)                                                                             | `bad-txns-nonfinal`                              | 2400       |
| 10  | Cumulative `GetTransactionSigOpCost()` (legacy + P2SH + witness) ≤ `MAX_BLOCK_SIGOPS_COST`                                                                             | `bad-blk-sigops`                                 | 2411       |
| 11  | Script verification (`CheckInputScripts` + parallel `control.Wait()`) passes for all non-coinbase txs (unless skipped under `defaultAssumeValid`)                      | _(tx reject reason)_ / `block-validation-failed` | 2431, 2497 |
| 12  | **PoW:** `nFees <= MAX_MONEY - subsidy` (`bad-txns-accumulated-fee-outofrange`) and `vtx[0]->GetValueOut() <= nFees + subsidy`                                         | `bad-cb-amount`                                  | 2465, 2470 |
| 13  | **PoS (Protocol V3+):** `nFees <= MAX_MONEY - subsidy` (`bad-txns-accumulated-fee-outofrange`) and `nActualStakeReward <= nFees + subsidy`                             | `bad-cs-amount`                                  | 2478, 2483 |
| 14  | **Protocol V3.2:** Block-wide conservation-of-money invariant: `total_block_out <= total_block_in + subsidy` (`arith_uint256`, independent of `nFees` / `IsCoinStake`) | `bad-blk-inflation`                              | 2493       |
| 15  | Stake modifier computed: `ComputeStakeModifier(pindex->pprev, kernel_or_blockhash)`                                                                                    | _(stored, no reject)_                            | 2513       |

**Blackcoin note on block subsidy (`src/validation.cpp:1697–1712`):**

- PoW: `GetProofOfWorkSubsidy()` = `10,000 BLK`
- PoS: `GetProofOfStakeSubsidy()` = `1.5 BLK` (`COIN * 3 / 2`)

**Blackcoin note on fee & reward accounting (`2384–2425`, `2474–2494`):**

- `nActualStakeReward = tx.GetValueOut() - view.GetValueIn(tx)` for the coinstake.
- Pre-Protocol V3.2, a historical legacy branch (`2418–2425`) added non-coinstake transaction fees a second time; this branch is kept **only** for pre-V3.2 historical IBD replay and is disabled under Protocol V3.2.
- Under Protocol V3.2, `nFees` is counted exactly once, AND check #14 (`bad-blk-inflation`) enforces the independent block-wide invariant that total block outputs can never exceed total block inputs plus the block subsidy.

### Script Verification Flags (`GetBlockScriptFlags` in current `src/validation.cpp:2194`; historical `:2138`)

| Activation gate                                               | Script flags added                                                                                                                                          | Line      |
| ------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- | --------- |
| Always active (unless overridden in `script_flag_exceptions`) | `SCRIPT_VERIFY_P2SH \| SCRIPT_VERIFY_DERSIG \| SCRIPT_VERIFY_LOW_S` _(dead `SCRIPT_VERIFY_DERKEY` flag removed — see §11.2)_                                | 2157      |
| `DEPLOYMENT_SEGWIT` active (and `P2SH` set)                   | `SCRIPT_VERIFY_WITNESS`                                                                                                                                     | 2167      |
| `IsProtocolV3(blockTime)`                                     | `SCRIPT_VERIFY_CHECKLOCKTIMEVERIFY \| SCRIPT_VERIFY_NULLDUMMY`                                                                                              | 2172–2173 |
| `DEPLOYMENT_CSV` active                                       | `SCRIPT_VERIFY_CHECKSEQUENCEVERIFY`                                                                                                                         | 2178      |
| `DEPLOYMENT_TAPROOT` active                                   | `SCRIPT_VERIFY_TAPROOT`                                                                                                                                     | 2183      |
| `IsProtocolV3_2(blockTime)`                                   | `SCRIPT_VERIFY_DISCOURAGE_UPGRADABLE_WITNESS_PROGRAM` _(rejects spending `v > 1` and non-32-byte/P2SH `v1`; see §11.3 for pre-Taproot 32-byte native `v1`)_ | 2194      |

---

## 9. Proof-of-Stake Kernel Validation (`CheckProofOfStake` in `src/pos.cpp:131`)

Called from `ConnectBlock` for PoS blocks under Protocol V3+. Requires the UTXO set.

| #   | Check                                                                                                                                                                                                                   | Reject reason                     | Line |
| --- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------- | ---- |
| 1   | Transaction is a coinstake (`tx.IsCoinStake()`)                                                                                                                                                                         | _(logged error, returns `false`)_ | 133  |
| 2   | Kernel input (`vin[0].prevout`) exists in `CCoinsViewCache`                                                                                                                                                             | `stake-prevout-not-exist`         | 143  |
| 3   | Kernel coin maturity: `(pindexPrev->nHeight + 1) - coinPrev.nHeight >= nCoinbaseMaturity`                                                                                                                               | `stake-prevout-not-mature`        | 148  |
| 4   | Block at `coinPrev.nHeight` loaded via `pindexPrev->GetAncestor(coinPrev.nHeight)`                                                                                                                                      | `stake-prevout-not-loaded`        | 152  |
| 5   | All coinstake `vin` spent outputs exist in `CCoinsViewCache` (collected into `PrecomputedTransactionData` for SegWit/Taproot sighash)                                                                                   | `stake-prevout-not-exist`         | 163  |
| 6   | `VerifyScript()` passes on coinstake input 0 using deployment-gated flags (`SCRIPT_VERIFY_P2SH`, plus `SCRIPT_VERIFY_WITNESS` when SegWit active and `SCRIPT_VERIFY_TAPROOT` when Taproot active)                       | `stake-verify-signature-failed`   | 185  |
| 7   | `CheckStakeKernelHash()` (`pos.cpp:78`) passes: `nTimeTx >= blockFromTime`, `prevoutValue != 0`, and `hash(nStakeModifier \|\| blockFromTime \|\| prevout.hash \|\| prevout.n \|\| nTimeTx) <= bnTarget * prevoutValue` | `stake-check-kernel-failed`       | 191  |

**Blackcoin note on `blockFromTime` (`pos.cpp:191`):** Passed as `coinPrev.nTime ? coinPrev.nTime : blockFrom->nTime`. Legacy v1 UTXOs carry a non-zero `coinPrev.nTime`; v2+ UTXOs have `coinPrev.nTime == 0` (normalized by `AddCoins`) and deterministically use the birth block's timestamp `blockFrom->nTime`.

**Blackcoin note on kernel hash (`pos.cpp:78–128`):** The target is weight-proportional (`bnTarget *= arith_uint256(prevoutValue)`), so the probability of finding a valid kernel scales linearly with the staked UTXO's value. The check fails when `UintToArith256(hashProofOfStake) > bnTarget` (`116`).

---

## 10. Identified Overlaps & Defense-in-Depth Validations

To fail fast without wasting UTXO/script work and to close edge cases across `-reindex-chainstate` or spoofed headers, the codebase intentionally checks several rules at multiple stages.

### A. Size & Weight Limits

1. **Transaction Level (`CheckTransaction`):** Non-witness serialized tx size × `WITNESS_SCALE_FACTOR` ≤ `MAX_BLOCK_WEIGHT`.
2. **Block Level (`CheckBlock`):** Block tx count × `WITNESS_SCALE_FACTOR` ≤ `MAX_BLOCK_WEIGHT` and non-witness block size × `WITNESS_SCALE_FACTOR` ≤ `MAX_BLOCK_WEIGHT`.
3. **Contextual Block Level (`ContextualCheckBlock`):** Full block weight (`GetBlockWeight(block)`) including witness data ≤ `MAX_BLOCK_WEIGHT`.

### B. SigOps Validation

1. **Context-Free (`CheckBlock`):** Counts legacy SigOps × `WITNESS_SCALE_FACTOR` ≤ `MAX_BLOCK_SIGOPS_COST`.
2. **Contextual (`ConnectBlock`):** Recalculates legacy + P2SH + witness SigOps using UTXO inputs (`GetTransactionSigOpCost`), enforcing `MAX_BLOCK_SIGOPS_COST` again.

### C. Merkle Tree Malleability

1. **Transaction Tree (`CheckMerkleRoot`):** Rejects repeating transaction hash sequences that yield the same Merkle root (CVE-2012-2459).
2. **Witness Tree (`CheckWitnessMalleation`):** Skips the witness-tree malleation flag (`mutated = nullptr`) because transaction-tree malleability is already blocked in `CheckMerkleRoot`.

### D. Time & Sequence Constraints

1. **Future Drift:** Header time ≤ `FutureDrift(chain, now)` (`ContextualCheckBlockHeader`, `BLOCK_TIME_FUTURE`) and block time ≤ `FutureDrift(chainstate, coinbase.nTime)` (`CheckBlock`, falling back to `block.nTime` for v2+ coinbases).
2. **Transaction Pacing (`CheckBlock`):** Under Protocol V3.2, `v1` transactions with non-zero `nTime` must satisfy `block.nTime >= tx.nTime` (`v2+` transactions do not serialize `nTime`).
3. **Input Pacing (`CheckTxInputs`):** Every spent UTXO must satisfy `coin.nTime <= nTimeTx` (with `coin.nTime = 0` for v2+ UTXOs and deterministic `nBlockTime` under Protocol V3.2).
4. **Coinstake Alignment:** PoS blocks require `block.nTime == coinstake.nTime` (falling back to `block.nTime` for v2+ coinstakes) and `(nTime & 0xf) == 0` (Protocol V2+).

### E. PoS/PoW Classification & Cutoff

1. **Header (`ContextualCheckBlockHeader`):** Checks `nBits`, `nLastPOWBlock`, and `CheckStakeBlockTimestamp` against `header.nFlags`.
2. **Block Body (`ContextualCheckBlock`):** Re-checks all three against actual `block.IsProofOfStake()` (since `header.nFlags` is not hashed), and `AcceptBlock` reconciles `pindex->nFlags`.
3. **Execution (`ConnectBlock`):** Re-checks `nLastPOWBlock` (`reject-pow`) and header/body parity (`bad-block-type-mismatch`) for defense-in-depth during `-reindex-chainstate`.

### F. Hardened Checkpoints

1. **Early Header Gate (`AcceptBlockHeader`):** Rejects cached-invalid and new headers at or below the last hardened checkpoint before the rolling timestamp check.
2. **Contextual Header (`ContextualCheckBlockHeader`):** Re-checks `bad-fork-prior-to-checkpoint` and `CheckHardened`.
3. **Execution (`ConnectBlock`):** Re-checks `CheckHardened` because contextual header checks are not re-invoked during `ConnectBlock`.

### G. Unknown Witness Versions (Protocol V3.2)

1. **Creation (`ContextualCheckBlock`):** Rejects any block creating an output with `witness_version > 1` (`bad-unknown-witness-version`).
2. **Spending (`GetBlockScriptFlags`):** Enables `SCRIPT_VERIFY_DISCOURAGE_UPGRADABLE_WITNESS_PROGRAM`, rejecting spends of `v > 1` and non-32-byte/P2SH `v1` outputs so they cannot be treated as anyone-can-spend.

---

## 11. Validation Audit — Edge Cases (Cross-Checked Against Bitcoin Core 28.4, Qtum & Peercoin)

Audited against `v28.4.2` and cross-checked with Bitcoin Core `28.4`, Qtum, Peercoin, and Blackcoin More `13.2` to separate genuine Blackcoin-specific validation gaps from intentional upstream architecture.

### A. Confirmed Blackcoin-Specific Edge Cases

#### 11.1 [HIGH — ✅ FIXED] `FutureDrift` (+15s wall-clock check) moved from `CheckBlockHeader()` to `ContextualCheckBlockHeader()` (current `src/validation.cpp:156-168,4120-4121`; historical `:4083` / `262:3999`)

- **Cross-check:** **Bitcoin Core** (`validation.cpp:3911, 4202`), **Qtum** (`validation.cpp:5532, 5884–5887`), and **Peercoin** (`validation.cpp:3315, 3604–3606`) all keep `CheckBlockHeader()` free of wall-clock time checks and enforce future-time limits **only** in `ContextualCheckBlockHeader()`, returning `BLOCK_TIME_FUTURE`.
- **What was wrong:** Previously, `CheckBlockHeader()` enforced `block.GetBlockTime() > FutureDrift(chainstate, GetAdjustedTimeSeconds())` (+15s) and returned `BLOCK_INVALID_HEADER` (`time-too-new`), causing permanent `BLOCK_FAILED_VALID` poisoning in `ConnectBlock()` on backward clock steps/reindex (Test 1B), false peer bans on >15s clock skew (Test 1A), and masking `BLOCK_TIME_FUTURE`.
- **Fix applied & live-verified (2026-12-09 — both `v28.4.2` and `v26.2.x`):** Removed the wall-clock `FutureDrift` check (and unused `Chainstate&` param) from `CheckBlockHeader()`, added a `const CChain&` overload of `FutureDrift()`, and enforced `FutureDrift()` inside `ContextualCheckBlockHeader()` returning `BLOCK_TIME_FUTURE`. Verified live across Mainnet, Testnet, and Regtest (Test 1A: 6/6 future-drifted PoS headers rejected without peer disconnect; Test 1B: 2/2 backward-clock `reconsiderblock` reconnected cleanly with zero `BLOCK_FAILED_VALID` poisoning).

#### 11.2 [MEDIUM — ✅ CLEANED UP (Option A)] Dead `SCRIPT_VERIFY_DERKEY` flag removed (current anchors `validation.cpp:2163`, `policy.h:98-104`; historical `validation.cpp:2157`, `policy.h:91`)

- **Cross-check:** Neither **Bitcoin Core**, **Qtum**, nor **Peercoin** defines `SCRIPT_VERIFY_DERKEY` (all three enforce `IsCompressedOrUncompressedPubKey()` only via mempool policy `SCRIPT_VERIFY_STRICTENC`). **Blackcoin `v1.2.5`** (`src/script.cpp:331–336, 973, 1037`) checked it unconditionally in `OP_CHECKSIG`/`OP_CHECKMULTISIG`, and **Blackcoin More `13.2`** (`src/script/interpreter.cpp:222`, `src/main.cpp:2472`) explicitly enforced `SCRIPT_VERIFY_DERKEY` inside `CheckPubKeyEncoding()`.
- **What happened:** During the Core 22.x upgrade (`e843e0c1ea`, `2022-10-29`), the check in `interpreter.cpp:224` was dropped while the flag remained defined and set in `GetBlockScriptFlags()` and `MANDATORY_SCRIPT_VERIFY_FLAGS` (confirmed live in Test 2: hybrid `0x06`/`0x07` pubkeys were blocked by mempool `STRICTENC` and accepted in blocks on both `v28.4.2` and `v26.2.1`). _(PoS block signatures are unaffected — `CheckBlockSignature()` at current `validation.cpp:3705-3743` (`:3737`) and `miner.cpp:713` still call `IsCompressedOrUncompressedPubKey()` directly.)_
- **Fix applied & live-verified (2026-12-09 — Option A in both `v28.4.2` and `v26.2.x`):** Removed the dead `SCRIPT_VERIFY_DERKEY` flag from `interpreter.h`, `validation.cpp`, and `policy.h` so the code accurately reflects what is enforced and aligns with Bitcoin Core, Qtum, and Peercoin (zero behavior change, 100% PoS V3.2 compatible; verified live on Regtest that hybrid `0x06` pubkeys remain rejected in mempool via `SCRIPT_VERIFY_STRICTENC`).

#### 11.3 [RESOLVED — Mainnet Taproot Active at `6,165,000`] 32-byte native `v1` (P2TR) pre-activation anyone-can-spend window (current `validation.cpp:2199-2200,4211-4222`; `script/interpreter.cpp:1959-2008`; historical `validation.cpp:2187-2195`, `interpreter.cpp:1920-1969`)

- **Cross-check:** Neither Bitcoin Core nor Qtum puts `SCRIPT_VERIFY_DISCOURAGE_UPGRADABLE_WITNESS_PROGRAM` in `GetBlockScriptFlags()` (upstream treats it as mempool policy only). Blackcoin added it under Protocol V3.2 to block unknown witness versions in blocks.
- **Actual historical behavior:** In `VerifyWitnessProgram()` (historical `src/script/interpreter.cpp:1920-1922`), native 32-byte `v1` matched **before** the `else` branch and returned `set_success(serror)` whenever `SCRIPT_VERIFY_TAPROOT` was off — never reaching `SCRIPT_VERIFY_DISCOURAGE_UPGRADABLE_WITNESS_PROGRAM`. Current `VerifyWitnessProgram()` Taproot branch is `src/script/interpreter.cpp:1959-1961` (empty-stack check `:1962`; unknown-version discourage path `:2002-2008`).
- **Impact & status:**
  - Native P2TR outputs were anyone-can-spend in blocks only until BIP-9 Taproot activated at **`6,165,000`**; current mainnet is active (checkpoint `src/kernel/chainparams.cpp:197`), closing the window. Current `GetBlockScriptFlags()` is `src/validation.cpp:2144-2203` (Taproot flag `:2188-2190`).
  - **`v26.2.x` mempool gap fixed & live-verified (2026-12-09):** `blackcoin-more-262/src/policy/policy.h:111` previously omitted `SCRIPT_VERIFY_TAPROOT` from `STANDARD_SCRIPT_VERIFY_FLAGS` (causing pre-Taproot mempool acceptance of empty-witness P2TR spends AND post-Taproot `Assume(false)` / `"BUG! PLEASE REPORT THIS!"` in `262/src/validation.cpp:1092–1093`); **fixed** by adding `SCRIPT_VERIFY_TAPROOT` to match `v28.4.2` (verified live on Regtest: identical rejections on empty-witness and bad-Schnorr P2TR spends).
  - Non-32-byte `v1` outputs (e.g., `OP_1 <2 bytes>`) are allowed to be _created_ in blocks (`ContextualCheckBlock` only blocks `v > 1`) and permanently unspendable (confirmed live on Regtest).
- **Introduced / merged:** Added in `286b97dd60` (`2026-07-05`, originally gated on `DEPLOYMENT_TAPROOT`), moved to Protocol V3.2 in `f24c57cbcb` (`2026-11-26`).

#### 11.4 [LOW — Blackcoin-Specific Edge Mismatches & Cleanup]

- **Compact block high-S / lax-DER `vchBlockSig` ban — ✅ FIXED & LIVE-VERIFIED (current `blockencodings.cpp:230-239`, `validation.cpp:4663-4686`, `net_processing.cpp:1780`; historical `blockencodings.cpp:243`, `validation.cpp:4626-4649`):** Previously, because `CPubKey::Verify()` uses lax DER parsing and normalizes high-S (`pubkey.cpp:287–293`), a compact block with a mutated high-S/lax-DER `vchBlockSig` passed `CheckBlock()` in `FillBlock()` and then triggered `Misbehaving()` in `ProcessBlock()` (`net_processing.cpp:1948`) without `GETDATA(MSG_BLOCK)` fallback. **Fixed** in both `v28.4.2` and `v26.2.x` by checking `CheckCanonicalBlockSignature(block)` inside `FillBlock()` (current guard `!m_check_block_mutated_mock`; `FillBlock` also takes `bool segwit_active`) and returning `READ_STATUS_FAILED`. Verified live on Regtest (2026-12-09): both nodes send `getdata` and keep the peer connected (`got_pong=True`), while accepting the low-S twin.
- **Explicit `-acceptnonstdtxn=1` (testnet/regtest only) `v > 1` mempool gap:** `DEFAULT_ACCEPT_NON_STD_TXN` is `false` (`mempool_options.h:28`; `mempool_args.cpp:101`), so `require_standard` defaults to `true` on mainnet, testnet, and regtest, and default testnet rejects `v > 1` outputs (`scriptpubkey`). Only when started with `-acceptnonstdtxn=1` does `MemPoolAccept` skip `IsStandard()` (`policy.cpp:92`) and admit a `v2`–`v16` tx that fails `ContextualCheckBlock` (`bad-unknown-witness-version`). _(Since `286b97dd60` / `f24c57cbcb`.)_
- **Pre-V3.2 `v1` UTXO `coin.nTime > masked_block_time` in `TestPackageTransactions` (current `miner.cpp:372-385`; historical `:367`):** `TestPackageTransactions()` filters `tx.nTime` (`1c48ef9daa`, `2023-02-19`) but not spent `coin.nTime`, so a `v2` tx spending a pre-V3.2 confirmed `v1` UTXO with `coin.nTime` above `now & ~0xf` could be included and fail `ConnectBlock` (`bad-txns-time-earlier-than-input`). Static `12000` WU coinstake headroom (current `miner.cpp:203`; historical `:195`, `9a20f60ed9`, `2026-12-05`) also assumes coinstakes fit in 12,000 WU on a full block.
- **Core 28.0 leftovers — ✅ CLEANED UP & LIVE-VERIFIED (`v28.4.2`):** Removed dead `TRUC_VERSION` zero-fee exemption and leftover `prevScript.IsPayToAnchor()`. The explicit `// Blackcoin: Minimum fee check` (`GetMinFee`) in `MemPoolAccept::PreChecks()` (current `validation.cpp:922-924` / historical `913-916`; `262:834-837`) is kept intentionally in both branches for defense-in-depth and cross-version parity (verified live across Mainnet, Testnet, and Regtest: `bad-txns-fee-not-enough`, `version`, and `scriptpubkey` match identically).

---

### B. Verified Intentional (Matches Bitcoin Core / Qtum / Peercoin — Not Bugs)

Cross-checking confirmed these patterns are standard upstream behavior rather than Blackcoin defects:

- **`CreateNewBlock()` skipping `TestBlockValidity()` for PoS (`miner.cpp:326`):** Matches **Qtum** (`qtum/src/node/miner.cpp:329, 444`) — required because `CreateNewBlock()` returns an unsigned PoS block before `SignBlock()` attaches `vchBlockSig`.
- **`CheckCanonicalBlockSignature()` outside `CheckBlock()`/`ConnectBlock()`:** Matches **Qtum** (`qtum/src/validation.cpp:6057`, `net_processing.cpp:6759`).
- **`ContextualCheckBlock()` skipped on `-reindex-chainstate`:** Standard **Bitcoin Core** (`28.4:2422–2433`) and **Qtum** (`3485–3496`) design.
- **`CheckProofOfStake()` unconditional signature check & `BLOCK_INVALID_HEADER`:** Matches **Qtum** (`qtum/src/pos.cpp:128–273`).
- **`CheckBlock()` `nTime ? nTime : block.GetBlockTime()` fallback for coinbase/coinstake (`3844–3852`):** Matches **Peercoin** (`peercoin/src/validation.cpp:3427, 3431`) and `v26.2.2`.
