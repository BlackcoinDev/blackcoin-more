# Blackcoin More v28.4.0 Release Notes (Historical — current release is 29.5.0)

> **v29.5.0 audit note (2027-01-02):** This file contains **historical v28.4.0 release notes**, not current release notes for `v29.5.0` (see `CHANGELOG.md` and `agent/cross_review_26.x_28.x_29.x.md`). Factual/version claims below have been corrected for historical accuracy where source disproved them, and current-tree status is noted inline.

**Release Date:** 2026-09-21 (tag `v28.4.0`, commit `5756950731`; historical record; previous text incorrectly said 2026-07-29)
**Base Version:** Bitcoin Core 28.4.0 + Blackcoin extensions
**Previous Blackcoin line:** `v26.2.x` (see `CHANGELOG.md`; historical record; earlier text incorrectly dated v26.2.0 to June 2026)

---

## Summary of Changes

This release represents a major architectural upgrade from v262, building on Bitcoin Core 28.4.0 while maintaining Blackcoin's unique Proof-of-Stake consensus. The codebase integrates **complete Bitcoin Core 28.4.0** plus **255+ additional commits** of Blackcoin-specific features and improvements. The codebase has been modernized with enhanced security, performance, and protocol compliance.

---

## Major Architectural Changes

### 1. Bitcoin Core 28.4.0 Foundation

- **Complete integration** of Bitcoin Core 28.4.0 (released January 2025)
- **All upstream security fixes** from Bitcoin Core 28.4.0
- **Modernized build system** with updated dependencies (secp256k1, leveldb, etc.)
- **Full Bitcoin Core 28.4.0 APIs** and infrastructure
- **Blackcoin extensions:** Additional 255+ commits of Blackcoin-specific features

### 2. Network Security Enhancements

- **Anti-sybil protection:** Historical `g_relax_network_mask` was `false` in tag `v28.4.0` (`src/netgroup.cpp:15` in that tag) and the toggle was **removed entirely** in `27a6d189f3`; current source has no such symbol.
- **Header spam protection:** Added Qtum-style header spam filter using `CNodeHeaders::updateState()` thresholds (`DEFAULT_HEADER_SPAM_FILTER_MAX_SIZE=2000`, `MAX_AVG=10`; current `src/net_processing.h:46-49`, `src/net_processing.cpp:545-554`), not an “avg > 2 blocks/sec” heuristic.
- **Peer management:** Increased protected outbound peers from 4 to 8
- **Rolling checkpoints:** Added rolling checkpoint validation for enhanced security

### 3. Consensus Protocol Improvements

#### PoS Validation Modernization

- **Witness version protection:** Rejects unknown witness versions (> 1) at mempool/block level
- **Script verification modernization:**
  - `SCRIPT_VERIFY_TAPROOT` added to `STANDARD_SCRIPT_VERIFY_FLAGS`
  - `SCRIPT_VERIFY_CHECKSEQUENCEVERIFY` and `SCRIPT_VERIFY_WITNESS` moved to `MANDATORY_SCRIPT_VERIFY_FLAGS`
  - Enhanced `VerifyScript` with proper `PrecomputedTransactionData`
- **Stake kernel caching:** The ~100s→<100ms comment in `src/wallet/staking.cpp:364-366` refers to using `CWalletTx`/`mapWallet` instead of `g_txindex->FindTx`; `-stakecache` is an optional optimization defaulting to **false** (`src/node/miner.h:51`, `src/wallet/staking.cpp:345-350`) and should not be credited for that speedup.

#### Transaction Version Handling

- **V2 transaction support:** Proper handling of `tx.version >= 2` (was `tx.nVersion`)
- **Time serialization:** v2+ transactions **omit** `nTime` on the wire and deserialize to `nTime == 0` (`src/primitives/transaction.h:233-238,278-281`); `GetAdjustedTimeSeconds()` is used only as a fallback `nTimeTx` in mempool/pre-V3.2 evaluation (`src/validation.cpp:851-854`, `src/consensus/tx_verify.cpp:178-180`). The earlier claim was incorrect.
- **COutPoint modernization:** `COutPoint::hash` now typed as `Txid` (was `uint256`)
- **Script validation:** Enhanced P2SH and witness script handling

#### Difficulty Adjustment

- **BIP-94 framework:** Added `enforce_BIP94` flag in chainparams (currently disabled)
- **Rolling difficulty:** Special handling for testnet4 when BIP-94 is active
- **Time warp protection:** `MAX_TIMEWARP` checks for PoW blocks

### 4. Wallet & Staking Overhaul

#### Staking Algorithm Rewrite

- **SignKey carrier:** OP_RETURN output with pubkey and timestamp for kernel identification
- **Input combining:** Fixed COutPoint comparison (was comparing only tx hash, now full `COutPoint`)
- **P2PK legacy support:** Automatic upgrade of P2PK kernels to P2PKH rewards
- **Staking thresholds:** Reduced `GetStakeCombineThreshold` from 500 to 250 BLK
- **Time validation:** Rejects coinstakes with timestamp not after MTP (`CreateCoinStake` `src/wallet/staking.cpp:442-446`; block/tx time checks use distinct reasons). `bad-txns-time-earlier-than-input` (`src/consensus/tx_verify.cpp:203-204`) is the input coin-vs-tx timestamp check, not the MTP/coinstake check.
- **Cache management:** Automatic stake cache clearing when size grows too large

#### Key Pool Management

- **Bug #2 fix:** `m_enabled_staking` now properly set to `false` on keypool exhaustion
- **Thread synchronization:** Added `cv_new_block.notify_one()` on staking stop
- **Wallet locking:** Added proper `LOCK(wallet.cs_wallet)` in staking functions

#### Address Type Support

- **New address types:** P2A/`PayToAnchor` is **not** supported: `Solver()` returns `WITNESS_UNKNOWN` (`src/script/solver.cpp:155-172`) and `IsStandard()` rejects it (`src/policy/policy.cpp:101-103`); `DecodeDestination()` rejects non-32-byte v1/P2A (`src/key_io.cpp:191-201`; tests assert P2A is disabled, `src/test/script_standard_tests.cpp:132-136`). Dead `PayToAnchor`/`TxoutType::ANCHOR` scaffolding has been removed on both `v29.x-dev` and `v28.x-dev` (only low-level `CScript::IsPayToAnchor()` remains for `#33105`'s `SpendsNonAnchorWitnessProg()`).
- **Witness types:** Full P2WPKH, P2WSH, P2TR support
- **ExtractDestination hack:** Reinterpretation of P2PK scripts for display consistency

### 5. RPC & API Changes

#### Transaction Sending

- **Burn RPC modernization:** `burnwallet()` still calls `CreateTransaction` directly (`src/wallet/rpc/spend.cpp:243-323`; send call at `:323`, now checking `CommitTransaction()` return value and throwing `RPC_WALLET_ERROR` on broadcast failure after M-07); it was **not** migrated to `SendMoney` (used by other RPCs at `:141`).
- **Fee handling:** Enhanced fee estimation and relay fee logic
- **OptimizeUTXO:** Historical v28.4.0 did **not** contain the max-vsize guard (the fix landed in `f6327747d3`, 2026-12-15, after v28.4.0); current `optimizeutxoset` rejects oversized/fee-impossible plans (`src/wallet/rpc/spend.cpp:467-475`).
- **SendMoneyToScript:** Replaced with modern Bitcoin Core transaction building

#### Blockchain RPCs

- **GetBlockStats:** Updated to use Bitcoin Core 28.x APIs
- **Mempool inspection:** Enhanced mempool policy checking
- **Fee estimation:** Modernized fee rate estimation

### 6. GUI & User Interface

#### Single-Unit Display

- **BLK-only amounts:** Removed currency selector, all amounts shown in BLK
- **Font consistency:** Updated monospace font handling for Bitcoin Core 28.x style
- **Balance display:** Improved balance formatting and transaction list rendering

#### Staking Information

- **Staking status:** Enhanced staking icon and status indicators
- **Transaction details:** Better coinstake transaction descriptions
- **Address book:** Improved address validation and display

### 7. Performance Optimizations

#### Block Validation

- **Header validation:** Reduced header validation overhead
- **Mempool processing:** Optimized transaction acceptance flow
- **Script verification:** Cached script data for repeated validations

#### Network Communication

- **Block relay:** Fixed block relay peer selection for staking nodes
- **Compact blocks:** Enhanced compact block handling for PoS
- **Seed updates:** Updated DNS seeds and peer lists

#### Wallet Operations

- **Coin selection:** Improved coin selection algorithms for staking
- **Transaction signing:** Enhanced signing with proper script validation
- **Database operations:** Optimized wallet database access

### 8. Security Hardening

#### Consensus Security

- **Unknown witness rejection:** Prevents future soft fork ambiguity
- **Time validation:** Strict timestamp validation to prevent time warp attacks
- **Script verification:** Modern script verification with proper flag handling

#### Network Security

- **Eclipse protection:** Enhanced anti-eclipse measures with proper network grouping
- **Peer validation:** Improved peer validation and discouragement logic
- **Header spam:** Added header rate limiting and spam detection

#### Wallet Security

- **Private key handling:** Enhanced private key management and validation
- **Transaction signing:** Proper signing with script verification
- **Backup consistency:** Improved wallet backup and restore reliability

### 9. Compatibility & Migration

#### Forward Compatibility

- **V2 transactions:** Full support for v2 transaction format
- **Witness transactions:** Native witness transaction support
- **Taproot:** Framework for future Taproot activation

#### Backward Compatibility

- **Legacy wallets:** Continued support for legacy wallet formats
- **P2PK rewards:** Legacy P2PK reward handling for input combining
- **Old coinstakes:** Proper validation of historical coinstakes

#### Migration Path

- **Wallet upgrades:** Smooth upgrade path from v262 to v28.4.0
- **Node upgrades:** Non-disruptive node upgrade process
- **Protocol migration:** Gradual protocol migration with proper warnings

---

## Bug Fixes

### Critical Fixes

1. **Bug #2:** Keypool exhaustion no longer leaves staking enabled
2. **COutPoint combining:** Fixed input combining guard (was comparing only tx hash)
3. **P2TR signing:** Added missing `SCRIPT_VERIFY_TAPROOT` in policy flags
4. **Compact blocks:** Fixed compact block prefill for PoS (1→2 prefilled)
5. **Staking wake-up:** Fixed staking guard condition to check tip-hash
6. **Witness kernel verification gap:** Added SegWit/Taproot signature verification to coinstake kernels
7. **GetAncestor Assertion:** Replaced strict upstream `assert(pindexWalk->pprev)` with safe pointer handling in `src/chain.cpp` to prevent node crashes on unlinked/orphan headers.
8. **GetTxDepthInMainChain Assertion:** Updated `src/wallet/wallet.cpp` to safely return depth 0 for orphaned coinstakes with negative heights.
9. **LoadToWallet Memory Leak:** Erased corrupted v2 coinstakes from `mapWallet` on failure, preventing artificially inflated balances.
10. **AbandonOrphanedCoinstakes Assertion:** Gracefully skip corrupted map entries instead of hitting upstream hash-matching assertions.

### Performance Fixes

1. **Staking cache:** Added stake cache to reduce coinstake creation time
2. **Header spam:** Added header spam protection to prevent resource exhaustion
3. **Network grouping:** Fixed network grouping for anti-sybil protection
4. **Script verification:** Optimized script verification with cached data
5. **Descriptor Staking:** Short-circuited expensive `InferDescriptor()->IsSolvable()` checks and removed dead P2SH script fetching in `AvailableCoinsForStaking`.

### UI Fixes

1. **Currency display:** Fixed currency selector to show BLK only
2. **Font handling:** Updated font handling for Bitcoin Core 28-x style
3. **Staking status:** Fixed staking status indicators and icons

---

## Network Changes

### Seed Nodes

- **Updated seed lists:** Removed deprecated electrum seeds, added new ones
- **DNS seeds:** Updated to current operational seed nodes

### Protocol Parameters

- **SegWit activation:** Activated at block `5,805,000` on **2026-03-21 19:38:24 UTC**; signaling began 2025-06-20 (`CHANGELOG.md:290`).
- **Taproot activation:** Framework was implemented in v28.4.0; **current** mainnet Taproot is active at height `6,165,000` (`src/kernel/chainparams.cpp:197`), testnet at `2,865,000`.
- **Difficulty adjustment:** Enhanced difficulty retargeting algorithms

### Mempool Policy

- **Standard transaction rules:** Match Bitcoin Core 28.4.0 standards
- **Fee policies:** Enhanced fee estimation and relay policies
- **Witness policies:** Modern witness transaction policies with Blackcoin extensions

---

## Testing & Quality Assurance

### Test Suite

- **Complete Bitcoin Core 28.4.0 test suite** with Blackcoin-specific enhancements
- **Blackcoin-specific tests:** Enhanced PoS and staking tests
- **Integration tests:** Improved integration with Bitcoin Core 28.4.0 framework

### Test Coverage

- **Staking tests:** Comprehensive staking algorithm testing
- **Script verification:** Enhanced script verification testing
- **Network tests:** Improved network protocol testing

### Known Issues

1. **OptimizeUTXO weight check:** Historical issue; current `optimizeutxoset` rejects oversized/fee-impossible plans (`src/wallet/rpc/spend.cpp:467-475`) with an error rather than constructing an oversized transaction — very large amounts must be batched manually.
2. **Duplicate staking:** Same wallet on multiple nodes produces different coinstakes (user education needed)
3. **nSearchInterval edge case:** Low-difficulty PoS may have rejected blocks (all versions affected)

---

## Upgrade Instructions

### For Users

1. **Backup wallet:** Always backup wallet before upgrading
2. **Shutdown node:** Stop the Blackcoin node
3. **Replace binaries:** Replace old binaries with new v28.4.0 binaries
4. **Start node:** Start the upgraded node
5. **Verify sync:** Allow node to sync and verify staking functionality

### For Operators

1. **Monitor nodes:** Watch for any unusual behavior during upgrade
2. **Check logs:** Review logs for any error messages
3. **Test staking:** Verify staking functionality with test transactions
4. **Update documentation:** Update any custom documentation for API changes

### For Developers

1. **Review API changes:** Update applications to use new RPC endpoints
2. **Test integration:** Test integration with new Bitcoin Core components
3. **Update dependencies:** Update any Bitcoin Core dependencies to compatible versions

---

## Future Development

### Short-term Goals

1. **Taproot activation:** Complete Taproot deployment and testing
2. **Performance optimization:** Further optimize staking and validation performance

### Long-term Goals

1. **Protocol modernization:** Continue protocol modernization with Bitcoin Core updates
2. **Security enhancements:** Implement additional security measures
3. **User experience:** Improve user experience and accessibility

---

## Credits

This release incorporates work from:

- **Bitcoin Core** 28.4.0 development team - complete base integration
- **Blackcoin development team** for 255+ additional commits of Blackcoin-specific features
- **Qtum development team** for header spam protection and other enhancements
- **Community contributors** for testing and feedback

---

## License

This software is released under the MIT License. See the COPYING file for details.

---

_For more information, visit: https://github.com/BlackcoinDev/blackcoin-more_
_Support: https://github.com/BlackcoinDev/blackcoin-more/issues_
