# BIP152 Compact Block Prefill Fix for PoS

**v29.5.0 audit (2027-01-02):** Re-verified against `v29.x-dev` `ddace50e82` (unprefixed line anchors refer to `v29.x-dev`, not `v28.x-dev`) and Bitcoin Core 29.5. PoS prefill remains in `src/blockencodings.cpp:20-44`. Two follow-up items below were later fixed or superseded by upstream hardening: Priority 4 is fixed in current source (`if (!shorttxids.empty())`), and Priority 2's old `CheckBlock()`/`bad-blk-signature` mechanism was replaced by `IsBlockMutated()` + `CheckCanonicalBlockSignature()` in `FillBlock()`. Historical v28.4.2/v26.2.2 details are retained where still useful.

## Problem

BIP152 compact block relay (`blockencodings.cpp`) prefills only `vtx[0]` — the coinbase for PoW blocks, or the empty marker for PoS blocks. The coinstake at `vtx[1]` is assigned a short ID, like any regular transaction.

The coinstake is **never in any peer's mempool** — it is freshly created by the staker in `CreateCoinStake` and submitted directly via `ProcessBlockFound`. This means the short ID always misses during `PartiallyDownloadedBlock::InitData`, forcing a `getblocktxn` → `blocktxn` round-trip for every PoS compact block.

Before the fix, compact blocks gave **zero round-trip benefit** for minimal PoS blocks (marker + coinstake only, no regular txs). The sequence was:

```
cmpctblock received → coinstake short ID misses → send getblocktxn (34 bytes)
→ receive blocktxn (316 bytes) → FillBlock reconstructs → block connects
```

Log evidence (before fix):

```
Successfully reconstructed block ... with 1 txn prefilled, 0 txn from mempool, 1 txn requested
```

## Fix

**File:** `src/blockencodings.cpp:20-44`

The constructor `CBlockHeaderAndShortTxIDs` now checks `block.IsProofOfStake()`. For PoS blocks, it prefills both `vtx[0]` (marker) and `vtx[1]` (coinstake), matching how Bitcoin Core always prefills the coinbase for PoW. PoW blocks are unchanged.

```cpp
if (block.IsProofOfStake()) {
    prefilledtxn = {{0, block.vtx[0]}, {0, block.vtx[1]}};
    shorttxids.resize(block.vtx.size() - 2);
    for (size_t i = 2; i < block.vtx.size(); i++) {
        shorttxids[i - 2] = GetShortID(block.vtx[i]->GetWitnessHash());
    }
} else {
    prefilledtxn = {{0, block.vtx[0]}};
    shorttxids.resize(block.vtx.size() - 1);
    for (size_t i = 1; i < block.vtx.size(); i++) {
        shorttxids[i - 1] = GetShortID(block.vtx[i]->GetWitnessHash());
    }
}
```

### Differential index encoding

The `PrefilledTransaction.index` field uses **differential encoding** (BIP152 spec): each entry's index is the number of shorttxid slots since the last prefilled entry. Since the marker (block index 0) and coinstake (block index 1) are adjacent with zero shorttxids between them, the second entry carries `index=0`, not `index=1`.

In `InitData`, `lastprefilledindex` starts at -1:

- Entry 0: `lastprefilledindex = -1 + 0 + 1 = 0` → `txn_available[0]` = marker
- Entry 1: `lastprefilledindex = 0 + 0 + 1 = 1` → `txn_available[1]` = coinstake

Shorttxids then map to positions 2, 3, 4, ... via `index_offset` that skips filled slots.

### Verification (after fix)

Log evidence:

```
Successfully reconstructed block ... with 2 txn prefilled, 0 txn from mempool, 0 txn requested
```

Zero round-trips. The `cmpctblock` (599 bytes) arrives, reconstructs immediately, block connects in <1ms. No `getblocktxn`/`blocktxn` exchange needed.

## Network Impact

### Orphan reduction

Before the fix, every PoS compact block needed a round-trip (50-500ms per hop) during which the receiving node was still on the old tip and could find a competing block. Eliminating the round-trip on every hop reduces total propagation latency, directly shrinking the window where competing blocks emerge.

For minimal PoS blocks (the majority — most blocks have 0 regular txs), compact blocks previously gave **zero benefit** over regular `inv → getdata → block` relay (same round-trip count). Now they are single-message, same as PoW coinbase blocks.

### BIP152 peer limits (context)

- **High-bandwidth (to):** max 3 outbound peers receive unsolicited `cmpctblock` announcements (`lNodesAnnouncingHeaderAndIDs` capped at 3, `net_processing.cpp:1410-1467`). Comment: "As per BIP152, we only get 3 of our peers to announce blocks using compact encodings."
- **High-bandwidth (from):** any number of inbound peers can request HB mode from us; no cap.
- **In-flight per block:** max 3 (`MAX_CMPCTBLOCKS_INFLIGHT_PER_BLOCK`, `net_processing.h:36`).
- **Outbound full-relay limit:** 16 (`MAX_OUTBOUND_FULL_RELAY_CONNECTIONS`, `net.h:67` — raised by Blackcoin from Bitcoin Core's default of 8).
- The code protects against evicting the last outbound HB peer in favor of an inbound one (`net_processing.cpp:1410-1467`).

With 3 HB peers per node, a block reaches N nodes in ~log₃(N) hops. For ~1000 staking nodes, ~7 hops. Each hop now saves one round-trip for PoS blocks.

### `NewPoWValidBlock` is PoW-only; PoS relays via `UpdatedBlockTip` / `SendMessages`

`NewPoWValidBlock` in `validation.cpp:4577-4580` is explicitly gated on `block.IsProofOfWork()` (commit `769e46230d`):

```cpp
if (block.IsProofOfWork() && !IsInitialBlockDownload() && ActiveTip() == pindex->pprev && m_options.signals) {
    m_options.signals->NewPoWValidBlock(pindex, pblock);
}
```

PoS blocks are not kernel-verified until `CheckProofOfStake()` runs in `ConnectBlock()`, so they are intentionally not fast-relayed before full validation. Once connected, PoS blocks are announced via `UpdatedBlockTip()` → `SendMessages()` (`net_processing.cpp:5972` for HB peers) and served on `getdata(MSG_CMPCT_BLOCK)` (`net_processing.cpp:2488` / `:4416-4430` for LB peers), both of which construct compact blocks with the 2-tx PoS prefill.

### Wire compatibility

`prefilledtxn` is a generic vector on the wire. `BlockTxCount()` is unchanged (`shorttxids.size() + prefilledtxn.size()`). Older nodes (including `26.2`) receiving a compact block with 2 prefilled entries reconstruct it cleanly via `InitData` — they just only prefill 1 tx when sending. No fork risk.

### Construction paths covered

All three compact block construction paths use the same `CBlockHeaderAndShortTxIDs` constructor:

1. `net_processing.cpp:2276-2325` — `NewPoWValidBlock` fast announcement (PoW blocks on testnet/regtest only; mainnet is 100% PoS after height 10,000)
2. `net_processing.cpp:2488` (and `FindTxForGetData` at `:2656-2674`) — `getdata` response with `MSG_CMPCT_BLOCK` (low-bandwidth PoW & PoS)
3. `net_processing.cpp:5972` — `SendMessages` compact-block announcement (high-bandwidth PoW & PoS after `ConnectBlock`)

## Follow-up Audit & Edge Cases (Zero Consensus Impact)

A full audit of BIP152 compact block handling across `blockencodings.*`, `primitives/block.h`, `primitives/transaction.*`, `node/blockstorage.cpp`, `net_processing.cpp`, `validation.cpp`, and `pos.cpp` (in both `v28.4.2` and `v26.2.2`) confirmed that **all core Blackcoin block and transaction types are safe** and **none of the follow-up items below touch consensus rules or wire formats**.

### Verified Safe

- **Empty 2-tx PoS blocks (`vtx[0]` + `vtx[1]`):** Differential indexes `{0, vtx[0]}, {0, vtx[1]}` decode cleanly to slots `0` and `1`; `shorttxids` and `req.indexes` are empty → 0-RTT reconstruction.
- **PoS blocks with user transactions (`vtx[2..]`):** `InitData()` skips prefilled slots `0` and `1` via `index_offset` and maps `shorttxids` to indices `2..N-1`.
- **Legacy v1 txs (`nTime`) & v2 txs (no `nTime`, Protocol V3.2):** `PrefilledTransaction` (`blockencodings.h:81`) and `BlockTransactions` (`blockencodings.h:70`) both serialize with `TX_WITH_WITNESS`; `SerializeTransaction`/`ComputeWitnessHash()` consistently include `nTime` iff `static_cast<int32_t>(version) < 2`.
- **SegWit / Taproot coinstakes & user txs:** Coinbase witness commitment + 32-byte witness reserved value (`vtx[0]`) and coinstake witness stack (`vtx[1]`) are preserved via `TX_WITH_WITNESS`; `CheckBlockSignature()` handles both P2PK and `OP_RETURN <pubkey>` carriers.
- **`header.nFlags` & SipHash short-ID key:** Wire streams use `SER_NETWORK | SER_POSMARKER` (`netmessagemaker.h:18`, `net_processing.cpp:3726`); `BlockManager::ReadBlock()` (formerly `ReadBlockFromDisk`) restores `BLOCK_PROOF_OF_STAKE` (`src/node/blockstorage.cpp:846-848`); `FillShortTxIDSelector()` hashes the 80-byte header without `SER_POSMARKER` + `nonce` identically in `28.4.2` and `26.2.2`.
- **`v26.2.2` wire interoperability:** Identical `CBlockHeaderAndShortTxIDs` wire layout and `CMPCTBLOCKS_VERSION = 2`. `26.2.2` reconstructs `28.4.2` PoS compact blocks in 0 RTT; `28.4.2` reconstructs `26.2.2` PoS compact blocks with 1 `getblocktxn` round-trip for `vtx[1]`.
- **PoW blocks (testnet/regtest; no live PoW on mainnet after height 10,000):** `block.IsProofOfStake()` is `false` → 1 prefilled tx (`vtx[0]`), empty `vchBlockSig` (`size() == 0`), `NewPoWValidBlock` active; unaffected by the `vchBlockSig` size cap and fallback.

### Standard BIP152 Prefill Tradeoff (By Design)

- **Duplicate HB announcements:** Just like PoW compact blocks always prefill the coinbase (`vtx[0]`) — which is why BIP152 caps high-bandwidth peers at 3 — PoS compact blocks now prefill the coinstake (`vtx[1]`). When a node already has a block (`BLOCK_HAVE_DATA`) and receives a redundant HB `cmpctblock` from another peer milliseconds later (redundant `cmpctblock` guard, current `net_processing.cpp` around `:3560-3615`), the discarded duplicate carries `vtx[1]` (~250–400 B for a standard coinstake, or a few KB for a multi-input/split coinstake), mirroring Bitcoin Core's PoW coinbase prefill tradeoff.

### Follow-up Items (Prioritized, Non-Consensus)

#### Priority 1 — Fix `partially_downloaded_block` fuzz harness _(Fixed in `28.4.2`; directly caused by PoS prefill fix)_

- **File:** `src/test/fuzz/partially_downloaded_block.cpp:64-68` (guarded assertion at `:102-104`; fuzz inputs also cover `segwit_active` and mocked `IsBlockMutated` at `:114-133`)
- **Issue:** The harness previously only inserted index `0` into `available` (`available.insert(0);`) and asserted `!pdb.IsTxAvailable(i) || available.count(i) > 0`; for PoS blocks with `vtx[1]` unavailable this aborted. Current setup inserts `1` when `block->IsProofOfStake()`. When the fuzzer generates a block with `block->IsProofOfStake() == true` and skips adding `vtx[1]` to mempool/`extra_txn`, `pdb.IsTxAvailable(1)` is `true` while `available.count(1) == 0`, triggering an assertion abort.
- **Fix:**
  ```cpp
  available.insert(0);
  if (block->IsProofOfStake()) {
      available.insert(1);
  }
  ```

#### Priority 2 — Handle `vchBlockSig` malleation fallback in `FillBlock` _(Superseded/hardened in current `29.5.0`; historical fix in `28.4.2` & `26.2.2`)_

- **Current files:** `src/blockencodings.cpp:230-239` (`IsBlockMutated` + `CheckCanonicalBlockSignature` in `FillBlock`); `src/net_processing.cpp:3627-3712` (`ProcessCompactBlockTxns`, `READ_STATUS_FAILED` handling at `:3675-3683`).
- **Original issue:** Unlike Bitcoin PoW (where everything non-witness is committed to by `hashMerkleRoot`) and Qtum (where `vchBlockSigDlgt` is hashed into `CBlockHeader::GetHash()`), Peercoin/Blackcoin keeps `vchBlockSig` outside the 80-byte header and merkle root. A peer could send a valid PoS block via `CMPCTBLOCK` with a wrong-key **canonical low-S DER** `vchBlockSig`; the old path failed via `CheckBlockSignature()` with `BLOCK_CONSENSUS`/`"bad-blk-signature"` and returned `READ_STATUS_CHECKBLOCK_FAILED` instead of `READ_STATUS_FAILED`, clearing `mapBlocksInFlight` without an immediate `GETDATA(MSG_BLOCK)` fallback.
- **Current behavior (v29.5.0):** `FillBlock()` no longer calls `CheckBlock()`. It uses `IsBlockMutated()` (implementation `src/validation.cpp:4005-4034`) with the explicit `segwit_active` flag, then `CheckCanonicalBlockSignature()` (`src/validation.cpp:4672`; invoked at `:237-239`), returning `READ_STATUS_FAILED` on either failure. `ProcessCompactBlockTxns()` on `READ_STATUS_FAILED` sends `GETDATA(MSG_BLOCK)` for the first in-flight request while retaining the failed partial block to block duplicate announcements (`:3675-3683`); otherwise it removes the request and waits on the first download. The earlier `InitData()` 73-byte `vchBlockSig` cap (`src/blockencodings.cpp:68-70`) remains as defense against oversized signatures.
- **PoW safety (testnet/regtest):** Valid PoW blocks have `vchBlockSig.empty()` (`size() == 0`), so both checks are transparent to valid PoW blocks and also protect them against a peer attaching a bogus `vchBlockSig`.

#### Priority 3 — Restore recent-block caches for PoS blocks in `BlockConnected()` _(Fixed in `28.4.2` & `26.2.2`; preserves `769e46230d` / `dea4b49fed`)_

- **Files:** `src/blockencodings.cpp:35-42`, `src/net_processing.cpp:621-622, 2407-2463` (`26.2.2`: `src/blockencodings.cpp:26`, `src/net_processing.cpp:597-598, 2221-2239`)
- **Issue:** Commits `769e46230d` (`28.4`) and `dea4b49fed` (`26.2`) rightly gated `NewPoWValidBlock()` in `AcceptBlock()` on `block.IsProofOfWork()` so 0-BLK forged PoS blocks cannot be fast-relayed before `CheckProofOfStake()`. Because `NewPoWValidBlock()` was the only place that populated `m_most_recent_block_hash`, `m_most_recent_block`, `m_most_recent_compact_block`, and `m_most_recent_block_txs`, all four caches were permanently empty for PoS blocks:
  - `SendMessages()` (`net_processing.cpp:6399-6412`) missed the cache and called `ReadBlockFromDisk()` + rebuilt `CBlockHeaderAndShortTxIDs` **under `cs_main`** separately for every HB peer.
  - `ProcessGetBlockData()`, `GETBLOCKTXN`, and `FindTxForGetData()` also always missed (in `26.2.2`, every PoS `CMPCTBLOCK` peer also sent `GETBLOCKTXN` for `vtx[1]`, causing two disk reads per peer).
- **Implemented fix (preserves `769e46230d` / `dea4b49fed` security fix 100%):**
  1. Left `AcceptBlock()` and `NewPoWValidBlock()` untouched — unvalidated PoS blocks are still never fast-relayed or cached.
  2. `CBlockHeaderAndShortTxIDs` constructor always sets `BLOCK_PROOF_OF_STAKE` on `header.nFlags` for PoS blocks.
  3. `PeerManagerImpl::BlockConnected()` (annotated `EXCLUSIVE_LOCKS_REQUIRED(..., !m_most_recent_block_mutex)`) builds `pcmpctblock` and `most_recent_block_txs` outside any lock when `pblock->IsProofOfStake() && !m_chainman.IsInitialBlockDownload()` (after `CheckProofOfStake()` has passed and `m_tx_download_mutex` / `cs_main` are released) and updates all four caches under `LOCK(m_most_recent_block_mutex)`. Because `ActivateBestChain()` enqueues `BlockConnected()` before `UpdatedBlockTip()` on the single-threaded `ValidationSignals` queue, the cache is warm when `SendMessages()` wakes up.

#### Priority 4 — Skip mempool lock & map allocation on empty 2-tx PoS blocks _(Fixed in `8b2d592204`; present in current `29.5.0` and `28.4.3`/`26.2` lines)_

- **File:** `src/blockencodings.cpp:126-189` (`if (!shorttxids.empty())` guard in `InitData()`)
- **Resolution:** On ~95%+ of PoS blocks (`vtx.size() == 2`), `cmpctblock.shorttxids` is empty, so `InitData()` now skips allocating `shorttxids` (`unordered_map`) / `have_txn` (`vector<bool>`), avoids `LOCK(pool->cs)`, and skips the `pool->txns_randomized` + `extra_txn` scan loop. The earlier deferred micro-optimization is retained here only as historical context.

#### Priority 5 — Add PoS unit tests in `blockencodings_tests.cpp` _(Done — verified 11/11 on both `v29.x-dev` and `v28.x-dev`)_

- **File:** `src/test/blockencodings_tests.cpp`
- **Status:** Added 3 PoS compact-block tests (`PosBlockRoundTripTest`, `PosEmptyBlockRoundTripTest`, `PosBlockSignatureValidationTest`) covering 2-tx marker+coinstake prefill, `header.nFlags` (`BLOCK_PROOF_OF_STAKE`), `SER_NETWORK` round-trip, `P2PK` `vchBlockSig` preservation, empty PoS fast path, 73-byte `vchBlockSig` cap (`READ_STATUS_INVALID`), and non-canonical DER `CheckCanonicalBlockSignature()` fallback (`READ_STATUS_FAILED`). Also aligned `v28.x-dev` `CheckProofOfWork(block.GetPoWHash(), ...)` calls (lines 56, 292) with `v29.x-dev`. Verified `11/11` `blockencodings_tests` pass on both branches. (Earlier v1/v2/SegWit user-tx and legacy `26.2` interop items remain separate optional coverage.)
- **Planned tests (passing real `CheckBlock()` on `RegTestingSetup`, `nVersion = 7`, 16s-aligned `nTime = 1700000000`, real `CKey` ECDSA signing, `SER_NETWORK | SER_POSMARKER`):**
  1. `PoSEmptyBlockRoundTripTest` — 2-tx PoS block (both P2PK and `OP_RETURN` carrier), verifying `nFlags` restoration, `vchBlockSig`, and 0-RTT `FillBlock(..., {}, /*segwit_active=*/true) == READ_STATUS_OK` (current `FillBlock` signature `src/blockencodings.h:156` takes `bool segwit_active`).
  2. `PoSBlockWithUserTxsRoundTripTest` — PoS block with v1 (`nTime`), v2, and SegWit user txs matched via mempool `GetWitnessHash()`.
  3. `PoSMutatedBlockSigTest` — mutated block / non-canonical `vchBlockSig` → `READ_STATUS_FAILED` (`FillBlock`), and 74-byte `vchBlockSig` → `READ_STATUS_INVALID` (`InitData`).
  4. `PoSLegacyOnePrefillInteropTest` — 1-prefill (`26.2.2`-style) PoS `CMPCTBLOCK` requesting `vtx[1]` via `vtx_missing`.

### Branch & Reference Matrix

| Item | `v26.2.2` (historical) | `v28.4.2` (historical) | Current `28.4.3` / `29.5.0` |
| --- | --- | --- | --- |
| PoS coinstake (`vtx[1]`) prefill | Not backported | Implemented | Implemented |
| Priority 1 — Fuzz harness `available.insert(1)` | N/A | Fixed | Fixed |
| Priority 2 — mutation/signature fallback | Old fix | Old fix | Superseded by `IsBlockMutated()` + `CheckCanonicalBlockSignature()` + `GETDATA` fallback; 73-byte cap retained |
| Priority 3 — Populate `m_most_recent_*` in `BlockConnected()` | Fixed | Fixed | Present |
| Priority 4 — `if (!shorttxids.empty())` in `InitData()` | Fixed later | Fixed later | Fixed (`8b2d592204`) |
| Priority 5 — PoS unit tests in `blockencodings_tests.cpp` | Done (`11/11`) | Done (`11/11`) | Verified on both |

## Relevant Files

- `src/blockencodings.cpp:20-44` — constructor prefill logic & `BLOCK_PROOF_OF_STAKE` `nFlags` guard
- `src/blockencodings.cpp:46-55` — `FillShortTxIDSelector()` (hashes `SER_NETWORK` header without `SER_POSMARKER`/`nFlags`)
- `src/blockencodings.cpp:64-191` — `InitData` (receiver-side reconstruction, 73-byte `vchBlockSig` cap, optional short-ID scan at `:126-189`)
- `src/blockencodings.cpp:204-249` — `FillBlock` (now takes `bool segwit_active`; uses `IsBlockMutated()` and `CheckCanonicalBlockSignature()` at `:230-239`)
- `src/blockencodings.h:148-156` — mutable-check mock and current `FillBlock` signature
- `src/blockencodings.h:75-82` — `PrefilledTransaction` struct with differential `index`
- `src/validation.cpp:4577-4580` — `NewPoWValidBlock` gated on `block.IsProofOfWork()` (`769e46230d`)
- `src/validation.cpp:4005-4034` — `IsBlockMutated()` used by `FillBlock()`
- `src/net_processing.cpp:2217-2264` — `BlockConnected` (post-`CheckProofOfStake` PoS tip cache population)
- `src/net_processing.cpp:2276-2325` — `NewPoWValidBlock` fast announcement & PoW tip cache population
- `src/net_processing.cpp:3627-3712` — `ProcessCompactBlockTxns` (reconstruction failure and `GETDATA` fallback)
- `src/net_processing.cpp:1410-1467` — HB peer selection (max 3, LRU eviction)
- `src/net_processing.h:36` — `MAX_CMPCTBLOCKS_INFLIGHT_PER_BLOCK = 3`
- `src/net.h:67` — `MAX_OUTBOUND_FULL_RELAY_CONNECTIONS = 16`
- `src/primitives/block.h:132-135` — `IsProofOfStake()` (checks `vtx.size() > 1 && vtx[1]->IsCoinStake()`)
- `src/test/fuzz/partially_downloaded_block.cpp:64-133` — fuzz harness (updated with `available.insert(1)` for PoS; assertion at `:102-104`)
- `src/test/blockencodings_tests.cpp` — unit tests (8 PoW + 3 PoS tests; verified `11/11` on both `v29.x-dev` and `v28.x-dev`)
