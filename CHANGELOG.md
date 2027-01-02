# Changelog

## v28.4.3-pre_20270102 (2027-01-02)
- **Validation, policy & P2P:**
  - Ported upstream `#33105` `SpendsNonAnchorWitnessProg()` (`9e81de7e3a`), replacing the witness-stripped retry loop in `PolicyScriptChecks()` with the single-pass helper and adding `spends_witness_prog` tests
  - Tightened `OP_RETURN` standardness (M-03, `01006db24a`) from `nDataOut > 1 && nDataOut > tx.vout.size()/2` to `nDataOut > 1` (single `OP_RETURN` allowed; Blackcoin's `MAX_OP_RETURN_RELAY = 223` retained) with ratio-bypass regression coverage
  - Removed dead `PayToAnchor` and `TxoutType::ANCHOR` scaffolding (`3063b08cb0`) while retaining low-level `CScript::IsPayToAnchor()` for `#33105`
  - Fixed orphan/package relay edge cases (M-04, M-05, `662ca6410e`): preserve orphans across `TX_RECONSIDERABLE`, replace `MEMPOOL_ENTRY` `Assume(false)` in `ProcessPackageResult()` with inline download/orphan cleanup, and make the second `AcceptPackage()` trim path return `TX_RECONSIDERABLE` / `"mempool full"`
  - Added `TxRequestTracker::ForgetTxHashOfType(const GenTxid&)` (`9367dab4ef`, matching upstream `d8c1eb7e8d`), using it only at the main wtxid rejection site in `ProcessInvalidTx()` while keeping `TX_INPUTS_NOT_STANDARD` and `DIFFERENT_WITNESS` cleanup untyped; skipped `ProcessInvalidTx()` for `TX_RECONSIDERABLE` package failures in `ProcessPackageResult()` (matching upstream `a0545eb857`)
  - Updated both `same_peer` and `different_peer` loops of `Find1P1CPackage()` (`d4cf2418d4`, matching upstream `9e8e61ae8e`) to skip and erase orphan children whose txid (`GenTxid::Txid`) is already in the mempool, covering both exact and different-witness variants while keeping defensive `MEMPOOL_ENTRY` cleanup in `ProcessPackageResult()`
  - Evicted stale mempool entries on `IsProtocolV3_1`/`IsProtocolV3_2` boundary transitions in `ConnectTip()` via `EvictMempoolEntriesInvalidAtProtocolTime()` (M-08, `e065b5d5e0`)
  - Backported surgical `v30–v32` security & safety fixes (`34d140319a`, `d3ba903774`): `HeadersSyncState` lagging-clock `SystemClockError`/`std::abort()` guard (`58dfcf29f6`/`ff3e2e4ebd`), one orphan per `ProcessOrphanTx()` call (CVE-2024-52914 residual, `28a41e61ab`), IBD skip in `BlockConnected()` orphan/recently-confirmed filter updates (`af99643454`), and `BlockManager::AddUnlinkedBlock()` deduplication with `CheckBlockIndex()` uniqueness assert (`6b58eb6d51`)
- **Wallet, RPC & indexing:**
  - Changed `CWallet::CommitTransaction()` to return `bool` with defaulted `std::string* err_out = nullptr` (M-07, `57ea7276a7`), keeping persisted txs retryable/abandonable while all 4 RPC call sites (`FinishTransaction`, `SendMoney`, `burnwallet`, `optimizeutxoset`) throw `RPC_WALLET_ERROR` (`-4`) with the txid and broadcast reason
  - Hardened `RestoreWallet()` cleanup in pre-existing directories (Finding 5, `d4cf2418d4`): snapshot `.walletlock`, `db.log`, and `database/` existence before `LoadWallet()`, removing `wallet.dat` plus only newly-created BDB sidecar artifacts on failure (never `remove_all()` on a pre-existing directory)
  - Fixed reversed `DB_MUHASH` mismatch log arguments in `CoinStatsIndex::CustomInit()` (`9367dab4ef`) so stored prints `entry.muhash` and block prints computed `out`
  - Fixed a `SIGSEGV` in `BaseIndex::Rewind(..., nullptr)` (`773f3966c0`) by guarding `BaseIndex::BlockConnected()` against `!pindex->pprev` when `best_block_index` is already non-null (genesis) after Blackcoin's `#22` locator fallback, and removed the wrong `assert(current_tip == m_best_block_index)` in `BaseIndex::Rewind()` (`d3ba903774`, upstream `acf50233cd`)
  - Backported surgical `v30–v32` wallet/RPC/parser hardening (`34d140319a`, `d3ba903774`): literal `util::ReplaceAll()` fixing `-walletnotify` shell expansion (`b811aeabad`), BDB read-only parser bounds/LSN/B-tree cycle checks (`e2b0984f99`, `dc3a2b9c3b`, `b2de59d486`; preserving BTree v9 for old `v1.2.x` BDB 5.3 wallets + v10 for BDB 6.2.38), `CWallet::RemoveTxs()` erasing only the removed txid from `mapTxSpends` (`290526bc6d`), `PSBTInputSignedAndVerified()` off-by-one assert (`2f5b1c5f80`), `gethdkeys(private=true)` partial-xprv guard (`6e3a0afc2f`), `AutomaticCoinSelection()` precedence fix (`0026b330c4`), and `-nosettings` `WriteSettingsFile()` guard (`013b0b2de4`)
- **Build & crypto:**
  - Renamed scrypt `be32` helpers to `scrypt_be32dec()` / `scrypt_be32enc()` (`28e15a8a26`) to fix FreeBSD builds
- **Tests & benchmarks:**
  - Added PoS compact-block tests and aligned `CheckProofOfWork(block.GetPoWHash(), ...)` in `blockencodings_tests` (`a5653ac647`), converted the high-S signature test to a real negated PoS block signature (`9367dab4ef`), added `ForgetTxHashOfTypeTest` (`9367dab4ef`), and added `p2p_package_reconsiderable.py` (`d4cf2418d4`)
  - Backported Blackcoin unit, Qt (`OptionTests::reserveBalance()`), functional (`feature_nulldummy.py`), and bench fixture (`block3345093.raw`, `blrt1` unspendable address, `GetPoWHash()` mining helper) fixes from `v29.x-dev` (`d0956aa90b`, `4174b11302`, `d642001a7f`)
  - Ported `wallet_backup.py` to Blackcoin (`10000` BLK subsidy, `(14 + COINBASE_MATURITY) * 10000` total, `-staking=0`), added standalone `wallet_restore_cleanup.py` (`773f3966c0`), `wallet_notify_escape.py` (`34d140319a`), unit tests `remove_txs_preserves_conflicting_spends` & `blockmanager_add_unlinked_dedup` (`d3ba903774`), `p2p_ibd_txrelay.py` Blackcoin port, non-BDB `_test_restart_after_chainstate_reset()` in `feature_coinstatsindex.py`, and `v26.2.2` BDB 6.2.38 fixture tests (`wallet_legacy_v26_fixture.py`, `wallet_migrate_bdb_ro.py`)

## v28.4.3-pre_20270101 (2027-01-01)
- **Checkpoints & chain data:**
  - Added hardened mainnet Taproot activation checkpoint at block `6165000` (`a196405909924e47f8bd0f0dd29da2dbce3975673a3bd2b12965857152874b84`) and updated `defaultAssumeValid`, `nMinimumChainWork`, and `chainTxData` (`2408a236bc`)
  - Regenerated headers presync `REDOWNLOAD_BUFFER_SIZE` (`10885` → `10880`) in `src/headerssync.cpp` and `contrib/devtools/headerssync-params.py` for the new mainnet minimum chain work (`ef5c577c04`)
- **Wallet, staking & RPC:**
  - Restored `avoid_reuse` enforcement across `sendtoaddress`, `sendmany`, `send`, `sendall`, `fundrawtransaction`, and `walletcreatefundedpsbt`, with matching `CRPCConvertParam` entries (`a56a07cb64`)
  - Hard-disabled staking while `WALLET_FLAG_AVOID_REUSE` is set (`GetStakingDisabledReason()`, `CanWalletStake()`, `GetStakeWeight()`, `CreateCoinStake()`, and `setwalletflag avoid_reuse true` rejected while staking is active), passing `avoid_reuse=false` defensively in staking balance checks (`a34f75963a`)
  - Restored previously used outputs in `GetBalance()` when `WALLET_FLAG_AVOID_REUSE` is disabled (`865817c730`)
  - Rejected `walletpassphrase(..., stakingonly=true)` for ineligible wallets and made the Qt staking-only unlock path fail closed by calling `Lock()` on rejection (`f9d95692a9`, `25b562dd4f`)
  - Returned a descriptive error from `AvailableCoins()` (`util::Result<CoinsResult>`) and replaced unchecked `map_of_bump_fees.at()` lookups with `find()` when bump-fee calculation fails (`b6e7c327eb`)
  - Guarded `simulaterawtransaction()` balance-change accumulation with `CheckedAdd()` and safe negation, rejecting overflowing output sums with `RPC_INVALID_PARAMETER` (`2a7c82226c`)
  - Avoided ODR-use of `CTransaction::CURRENT_VERSION` in the `-txversion` help string by wrapping it in `uint32_t{...}` (`659d05bc47`)
- **Arithmetic, storage & build hardening:**
  - Renamed scrypt internal helpers to `scrypt_le32dec()` / `scrypt_le32enc()` and removed the FreeBSD-only `#ifdef` guard to avoid `<sys/endian.h>` collisions on newer macOS SDKs (`3f06bdcb08`, from `26.2.2` `c5ebe53dcc`)
  - Initialized LevelDB `CompactionState::Output::file_size` to `0` (`e9d724dfeb`)
  - Avoided signed overflow in `MaybeSendFeefilter()` when the filter exceeds `MAX_MONEY / 4` (`aeef6ce444`)
  - Avoided implicit sign change when masking PoS block timestamps in the miner (`5e4f1bbf09`)
  - Guarded `GetMinFee(size_t, uint32_t)` in `src/consensus/tx_verify.cpp` against `size_t` → `uint32_t` truncation, returning `MAX_MONEY` above `UINT32_MAX` (`96ef5e99e2`)
  - Added checked/saturating `CFeeRate` math and prevented unsigned overflow wrap in `CFeeRate` magnitude calculations (`3c1ee5f2e2`, `529542613e`)
  - Guarded aggregate fee/value and reporting/running `CAmount` totals across `coins`, `mempool`, `mini_miner`, `validation`, `coinstatsindex`, `rpc/blockchain`, and wallet/coinselection/receive/RPC paths, and added `SaturatingSub()` to `src/util/overflow.h` with unit coverage (`b773e28685`, `b2dfb87788`, `79d75c41a7`)
  - Added `TryCompressAmount()` and `AMOUNT_COMPRESSION_ESCAPE` in `AmountCompression` for local UTXO/undo storage while keeping all legacy encodings byte-identical (`c3cdce8f7b`)
  - Defaulted `CMutableTransaction::nTime` to `0` and set legacy `v1` timestamps explicitly via `SetLegacyTransactionTime()` across wallet, raw-tx, `joinpsbts()`, and `blackmore-tx` paths (`f5334f8a04`)
- **Tests:**
  - Ported `message_sign`, `message_verify`, and `util_ParseMoney` vectors to Blackcoin (`00aa50dc1c`)
  - Ported `wallet_simulaterawtx.py`, `wallet_sendall.py`, `wallet_create_tx.py`, `wallet_sendmany.py`, `amount_tests`, `bloom_tests`, `coins_tests`, `peerman_tests`, and `coinselector_tests` to Blackcoin fee/dust/serialization rules (`2a7c82226c`, `f783ec4a1c`, `28e1bce2cf`)
  - Added and updated `wallet_avoidreuse.py` coverage for `avoid_reuse` RPC and staking rules (`a56a07cb64`, `a34f75963a`, `865817c730`, `25b562dd4f`)

## v28.4.2 (2026-12-20)
- **Checkpoints & chain data:**
  - Updated hardened Protocol V3.2 checkpoints, `defaultAssumeValid`, `nMinimumChainWork`, and `chainTxData` on mainnet (`6132000`) and testnet (`3056000`), and enforced hardened checkpoints in `AcceptBlockHeader()` so peers on pre-V3.2 forks are disconnected and discouraged immediately during header sync
  - Ignored invalid chains that fork below the last checkpoint in the large-work fork warning, so nodes upgraded from v28.4.1 with the pre-V3.2 fork's headers in their block index no longer warn "We do not appear to fully agree with our peers!" on every block
- **Validation & mempool:**
  - Enforced PoW/PoS `nBits` bounds and post-V2 stake timestamp masking in `HasValidProofOfWork()`, validated PoS/PoW header rules against block bodies, and fixed `PermittedDifficultyTransition()` for single-block PoS difficulty jumps and compact-rounded `posLimitV2` (eliminating IBD header presync stalls)
  - Normalized `coin.nTime` to `0` for v2+ transactions, guarded remaining `tx.nTime` reads (`CheckBlock()`, `GetMaxTransactionTime()`, `BlockAssembler`) to v1 transactions only, and enforced coinbase maturity and minimum fee using block time under Protocol V3.2
  - Moved the wall-clock `FutureDrift` check to `ContextualCheckBlockHeader()` (`BLOCK_TIME_FUTURE`), preventing honest peer bans on slight clock skew and `BLOCK_FAILED_VALID` poisoning during `-reindex-chainstate`
  - Guarded `nStakeModifier` updates in `ConnectBlock()` on `!fJustCheck` with dirty-index tracking, fixed null-tip crashes in `AutoSelectSyncCheckpoint()` / `CheckSyncCheckpoint()`, aligned rolling checkpoint depth with `nMaxReorganizationDepth` on testnet/regtest, and passed next-block time to `CTxMemPool::check()`
  - Disabled leftover RBF/TRUC checks, removed Pay-to-Anchor (P2A) and dead `SCRIPT_VERIFY_DERKEY`, and clamped `MaybeSendFeefilter()` / `-minrelaytxfee` to at least `TX_FEE_PER_KB` (`0.001 BLK/kB`)
  - Fixed strict weak ordering in `CompareTxMemPoolEntryByDescendantScore`, included `m_unbroadcast_txids` in `DynamicMemoryUsage()`, exempted `TX_CONFLICT` / `DIFFERENT_WITNESS` from reject-filter poisoning, and returned `TX_RECONSIDERABLE` for trimmed package transactions
- **P2P & networking:**
  - Re-enabled 2 block-relay-only outbound peers while staking (additive to the 16 full-relay slots), restoring anchor reconnection and anti-eclipse protection
  - Hardened `HeaderSpamFilter` with TTL/size-cap eviction, single-height repetition capping, and port-isolated buckets for local/inbound Tor (`127.0.0.1:<port>`) peers; discouraged peers relaying invalid PoS kernels (`BLOCK_INVALID_HEADER`)
  - Added PoS recent-block compact-block caching in `BlockConnected()`, canonical block signature checks in `PartiallyDownloadedBlock::FillBlock()` (with `GETDATA` fallback), and a 73-byte `vchBlockSig` cap in `InitData()`
  - Tuned sync parameters for Blackcoin's 64s block spacing: scaled block download timeouts, regenerated `HEADER_COMMITMENT_PERIOD` (`617`) and `REDOWNLOAD_BUFFER_SIZE` (`10885`), restored `STALE_CHECK_INTERVAL` (`10min`), limited `INV` header-sync fan-out, and fast-forwarded stale presync peers
- **Wallet & staking:**
  - Rejected unsupported Bech32/Bech32m witness versions (`v2–v16`) and non-32-byte `v1` programs in `DecodeDestination()` (preventing `validateaddress` false positives and stuck wallet sends to incompatible fork addresses while preserving historical display), fell back to `raw(...)` descriptors in `InferScript()`, guarded address-book load/write against invalid destinations, and added `TransactionChangeType()` fallback for descriptor wallets without legacy keys
  - Fixed `DecodeDestination()` rejecting valid mainnet Base58 addresses starting with `[bB]L[kK]` (`CoinBlack/blackcoin-more#55`)
  - Restored Blackcoin's SLIP-44 coin type (`/10h`) for mainnet descriptor wallets, fixed P2PK solving / PSBT signing / explicit `pk(...)` signing in descriptor wallets, and fixed bidirectional `P2PK` ↔ `P2PKH` input combining in `CreateCoinStake()`
  - Enforced staking-only unlock inside `CWallet::FillPSBT()` (blocking `send` / `sendall` / `walletprocesspsbt` when unlocked for staking only), closed `walletpassphrase` / `StopStake()` / multi-wallet staking races, and fixed negative `-donatetodevfund`, `-paytxfee` startup warning, and `-txversion` parsing
  - Masked PoS block timestamps before `addPackageTxs()` with `12,000` WU coinstake reservation, applied CLI `BlockAssembler` options in `PoSMiner()`, validated `stakeCache` on reorgs, hardened `SignKey` / `checkkernel` filtering and `RestoreWallet()` BDB failure cleanup, guarded `GetMinFee()` change reduction, and excluded conflicted transactions in `AvailableCoins()`
- **RPC & indexing:**
  - Fixed `send` / `sendall` `options`, `sendmany` / `sendtoaddress` parameters, `FundTransaction()` `minconf`/`maxconf`, `getblockstats` PoS accounting, `getblocktemplate` SegWit/PoW and longpoll cutoff handling, and `checkkernel` mainnet template creation and input/cache hardening
  - Avoided redundant disk read in `getblock(verbosity=0)`, aligned `RPCResult` help schemas (`getblock`, `getblockheader`, `getdifficulty`, `getdeploymentinfo`, `getstakinginfo`, `checkkernel`, `staking`), added `.isNull()` optional-parameter guards, allowed `p2sh-segwit` in `getnewaddress`, and made `optimizeutxoset()` fail fast
  - Fixed pre-PoSv3 `coinstatsindex` fee double-counting in `effective_subsidy` / `unclaimed_rewards` (nodes upgrading from `v28.4.1` with `-coinstatsindex=1` should delete and rebuild `indexes/coinstats`)
- **Qt:**
  - Fixed `OptionsModel` `ReserveBalance` unit conversion (resolving 10^8× inflation and spurious restart prompts), restored staking-only unlock state in `UnlockContext`, fixed 32-bit overflow in `updateStakingIcon()`, included `watch_only_stake` in Overview watch-only totals, restored watch-only/external-signer send buttons, initialized `Intro` required space warning, and hid staking options under `-disablewallet`
- **CI & packaging:**
  - Published multi-arch Docker images to GHCR (`ghcr.io`) alongside Docker Hub (`28.4.2`), added rolling GitHub pre-release zip uploads with `SHA256SUMS`, and restricted default workflow `GITHUB_TOKEN` permissions

## v28.4.2-pre_20261215 (2026-12-15)
- **RPC:**
  - Avoided redundant disk read and re-serialization in `getblock(verbosity=0)` by returning `HexStr(block_data)` directly from `GetRawBlockChecked()`
  - Documented `flags`, `modifier`, and optional `signature` fields in `getblock` and `getblockheader` `RPCResult` help schemas

## v28.4.2-pre_20261214 (2026-12-14)
- **Wallet & staking:**
  - Fixed `StopStake()` condition-variable lost-wakeup race by updating stop flags under `cv_block_mutex` before notifying and joining, and checked `IsStakeClosing()` before consuming pending `m_new_block_arrived` notifications in `SleepStaker()`
  - Fixed multi-wallet and RPC staking data races: made `IncrementExtraNonce()`'s `hashPrevBlock` `thread_local`, guarded `reservebalance` under `cs_wallet` (throwing `JSONRPCError(RPC_INVALID_PARAMETER)` on invalid inputs), and converted `m_last_coin_stake_search_interval` to `std::atomic<int64_t>`
  - Fixed negative `-donatetodevfund` values wrapping to `MAX_DONATION_PERCENTAGE` (95%) via `std::clamp<int64_t>`, restored the dropped `-paytxfee` high-fee startup warning, read `-minstakingamount` and `-reservebalance` from passed-in `args` instead of `gArgs`, and formatted their CLI help defaults with `FormatMoney()`
  - Replaced uncaught `std::stoi` on `-txversion` with `gArgs.GetIntArg("-txversion", CTransaction::CURRENT_VERSION)` in `ConstructTransaction()` and `CreateTransactionInternal()`
- **RPC:**
  - Validated `checkkernel` inputs once via `ParseHashV` + non-negative `vout` check and capped `pwallet->stakeCache` growth at `10,000` entries; made `optimizeutxoset()` fail fast with `RPC_INVALID_PARAMETER` when no output fits after fees; and returned `"error"` in `staking(true)` when node-level staking is disabled instead of calling `StopStake()`
  - Added `.isNull()` guards on optional parameters in `burn`, `burnwallet`, `staking`, `reservebalance`, and `checkkernel` so explicit JSON `null` and skipped `-named` arguments behave as omitted
  - Allowed `p2sh-segwit` in `getnewaddress` for consistency with `getrawchangeaddress`, `createwalletdescriptor`, and `-addresstype` (keeping `P2SH_SEGWIT` hidden in the Qt Receive dialog) and restored `p2sh-segwit` checks in `test/functional/wallet_descriptor.py`
  - Aligned `RPCResult` help schemas with runtime output for `getdifficulty`, `getdeploymentinfo` (`timeout`), `getstakinginfo`, `checkkernel` (`blocktemplatesignkey` & optional fields), and `staking` (optional `error`)
- **Validation & mempool:**
  - Added an optional `nBlockTime` parameter to `CTxMemPool::check()` and passed the next-block timestamp (`max(tip->GetBlockTime() + 1, now)`) from `validation.cpp`, aligning `-checkmempool` / regtest consistency checks with `MemPoolAccept`
- **Qt:**
  - Restored `if (!relock)` staking-only restoration in `WalletModel::UnlockContext::~UnlockContext()` so staking-only wallets do not remain fully unlocked after `requestUnlock()` flows
  - Initialized `Intro::m_required_space_gb` from `blockchain_size_gb` and populated `sizeWarningLabel` in the Welcome dialog
  - Hid `reserveBalance` and `donationPercentage` controls in `OptionsDialog` when `-disablewallet` is active

## v28.4.2-pre_20261213 (2026-12-13)
- **Wallet & RPC:**
  - Enforced staking-only unlock inside `CWallet::FillPSBT()` (blocking `send` / `sendall` / `walletprocesspsbt` from signing on a staking-only wallet), moved `m_wallet_unlock_staking_only` updates inside `CWallet::Unlock()` under `cs_wallet` (closing the `walletpassphrase` race and handling `null` third args), locked `cs_wallet` before `EnsureWalletIsUnlocked()` in `listdescriptors`, gated `newkeypool` on `EnsureWalletIsUnlocked()` with return-value checking, and masked stale `unlocked_staking_only` in `getwalletinfo` when locked
  - Fixed P2PK output solving (`CWallet::GetSolvingProvider()`), PSBT signing (`DescriptorScriptPubKeyMan::FillPSBT()`), and explicit `pk(...)` signing (`DescriptorScriptPubKeyMan::SignTransaction()`) in descriptor wallets — resolving `sendall` `CHECK_NONFATAL` failures, incomplete `send` / `walletprocesspsbt` results for P2PK UTXOs in `pkh(...)` wallets, and broken `pk(...)` spending/coinstake signing
  - Removed leftover CLI conversion entries (`fee_rate`, `conf_target`, `replaceable`) for `fundrawtransaction` and `walletcreatefundedpsbt` in `src/rpc/client.cpp`
- **Validation & miner:**
  - Guarded remaining `tx.nTime` reads (`BlockAssembler::TestPackageTransactions()`, `GetMaxTransactionTime()`, and `CheckBlock()`'s `bad-cb-time` check) on `version < 2` so locally created v2 transactions and coinbases match wire behavior (`nTime == 0`) without affecting v1 transactions or coinstake handling
- **P2P & networking:**
  - Isolated local and inbound Tor/onion peers in `HeaderSpamFilter` (`ServiceHeaders()` now preserves the port when `address.IsLocal()`, preventing inbound onion peers on `127.0.0.1:<ephemeral>` from colliding in one `127.0.0.1:0` spam bucket, and `MaybeDiscourageAndDisconnect()` erases only that disconnected peer's exact entry), clamped negative `-headerspamfiltermaxsize` / `-headerspamfiltermaxavg` args to `0`, and logged `maxCount` alongside `headers`/`maxSize` in `CNodeHeaders::updateState()`
  - Restored `STALE_CHECK_INTERVAL` from `256s` to `10min`, eliminating excessive stale-tip extra-outbound peer churn during steady state and initial header presync
  - Updated `contrib/devtools/headerssync-params.py` for Blackcoin's chain parameters (64s spacing, 6.132M headers, 52B `CompressedHeader`) and regenerated `HEADER_COMMITMENT_PERIOD` (`617`) and `REDOWNLOAD_BUFFER_SIZE` (`10885`) in `src/headerssync.cpp`
- **Qt:**
  - Fixed `OptionsModel` `ReserveBalance` unit conversion (`qlonglong` satoshis vs. `FormatMoney()` BLK strings in `settings.json`) and legacy `nReserveBalance` `QSettings` migration, fixing the 10^8× inflated reserve balance, zeroed Reserve field display, and spurious restart-required prompt on every Options OK click

## v28.4.2-pre_20261212 (2026-12-12)
- **Validation & mempool:**
  - Guarded `nStakeModifier` updates in `ConnectBlock()` on `!fJustCheck` and marked updated block-index entries dirty so they flush cleanly to disk
  - Guarded `AutoSelectSyncCheckpoint()` / `CheckSyncCheckpoint()` against null tips (fixing a `-loadblock=` crash on fresh datadirs) and aligned `AutoSelectSyncCheckpoint()` with `nMaxReorganizationDepth` on testnet/regtest
  - Disabled leftover RBF/TRUC checks (`m_allow_sibling_eviction`, `PackageTRUCChecks`, `TRUC_VERSION`) and clamped `MaybeSendFeefilter()` / `-minrelaytxfee` to at least `TX_FEE_PER_KB` (`0.001 BLK/kB`)
- **P2P & networking:**
  - Re-enabled 2 block-relay-only outbound peers while staking (additive to the 16 full-relay slots), restoring anchor reconnection and anti-eclipse protection
  - Prevented header-spam double-counting in `ProcessNetBlock()` for already-indexed headers and respected BIP 152 compact-block punishment rules
- **Staking & miner:**
  - Applied CLI `BlockAssembler` options (`-blockmaxweight`, `-blockmintxfee`, `-printpriority`) in `PoSMiner()`, guarded `MsUntilNextWindow()` tip lookup under `cs_main`, and untagged stale non-PKHash `SignKey` entries without leaking keys on restart
- **RPC:**
  - Fixed `send` / `sendall` ignoring the `options` parameter (`params[1]` vs `params[4]`), fixed `sendmany` / `sendtoaddress` `verbose` and CLI parameter indices (removing dead `fee_rate` and PoS-incompatible `avoid_reuse`), and restored `minconf`/`maxconf` checks in `FundTransaction()`
  - Fixed `getblockstats` UTXO deltas, input count, and averages for PoS blocks
  - Fixed `getblocktemplate` SegWit initialization crash, `wtxid` `"hash"` field, and `nLastPOWBlock` boundary check (testnet/regtest PoW)
- **Qt:**
  - Fixed 32-bit unsigned overflow in `BitcoinGUI::updateStakingIcon()` estimated stake time, included `watch_only_stake` in `OverviewPage` watch-only totals, and restored watch-only / external-signer send buttons in `SendCoinsDialog`

## v28.4.2-pre_20261209 (2026-12-09)
- **Validation:**
  - Moved the wall-clock `FutureDrift` (`+15s` under Protocol V2+, `+10m` pre-V2, `+24h` on regtest) header check out of `CheckBlockHeader()` into `ContextualCheckBlockHeader()` returning `BLOCK_TIME_FUTURE`, preventing honest peer bans on slight clock skew and eliminating `BLOCK_FAILED_VALID` poisoning in `ConnectBlock()` on backward clock steps or `-reindex-chainstate` while keeping the `+15s` cutoff strictly enforced
  - Clarified the `SCRIPT_VERIFY_DISCOURAGE_UPGRADABLE_WITNESS_PROGRAM` comment in `GetBlockScriptFlags()` to document that native 32-byte `v1` (P2TR) spends are governed by `SCRIPT_VERIFY_TAPROOT`
- **P2P compact blocks (PoS):**
  - Added a `CheckCanonicalBlockSignature(const CBlock&)` overload and checked it inside `PartiallyDownloadedBlock::FillBlock()` (guarded by `!m_check_block_mock` for fuzz-target compatibility) so compact blocks with high-S or lax-DER `vchBlockSig` return `READ_STATUS_FAILED` and fall back to `GETDATA(MSG_BLOCK)` instead of disconnecting the peer
- **Script, mempool & policy cleanup:**
  - Removed the dead `SCRIPT_VERIFY_DERKEY` flag from `src/script/interpreter.h`, `src/validation.cpp`, and `src/policy/policy.h` (hybrid pubkeys remain rejected in mempool via `SCRIPT_VERIFY_STRICTENC`, matching Bitcoin Core, Qtum, and Peercoin)
  - Removed the unreachable `TRUC_VERSION` zero-fee exemption in `MemPoolAccept::PreChecks()` and leftover `prevScript.IsPayToAnchor()` branch in `IsWitnessStandard()`
- **Staking & wallet:**
  - Guarded `m_last_coin_stake_search_interval` updates in `CreateNewBlock()` against uninitialized `m_last_coin_stake_search_time == 0`, preventing `getstakinginfo`'s `search-interval` from reporting a raw Unix timestamp on a newly loaded wallet's first stake tick
  - Fixed legacy P2PK input combining in `CreateCoinStake()` to derive the counterpart P2PK/P2PKH script from the staked kernel's own pubkey instead of the `OP_RETURN` `SignKey` pubkey (`minterPubKey`), enabling bidirectional same-key `P2PK` ↔ `P2PKH` consolidation
  - Restored Blackcoin's SLIP-44 coin type (`/10h`) for mainnet descriptor wallet derivation paths in `GenerateWalletDescriptor()` (`src/wallet/walletutil.cpp`), matching v26.2.x (testnet/regtest remain `/1h`; existing `wallet.dat` files are unaffected)

## v28.4.2-pre_20261206 (2026-12-06)
- Fixed `DecodeDestination()` rejecting valid mainnet Base58 P2PKH/P2SH addresses starting with `[bB]L[kK]` due to case-insensitive collision with the `"blk"` Bech32 HRP (`CoinBlack/blackcoin-more#55`)
- **Validation:**
  - Normalized `coin.nTime` to `0` for v2+ transactions in `AddCoins()`, `CCoinsViewMemPool::GetCoin()`, and `PackageAddTransaction()`, and guarded the Protocol V3.2 `bad-tx-time` check in `CheckBlock()` to v1 transactions only
  - Moved pre-checkpoint and max-reorg-depth fork header rejection logs in `AcceptBlockHeader()` and `ContextualCheckBlockHeader()` from unconditional `LogPrintf` to `BCLog::VALIDATION` (with block hash included)
- **Staking, miner & wallet:**
  - Masked `pblock->nTime` with `nStakeTimestampMask` before `addPackageTxs()` when assembling PoS blocks and reserved `12,000` weight units for the coinstake transaction
  - Fixed `checkkernel` (`createblocktemplate=true`) on mainnet by skipping `TestBlockValidity()` and passing its masked `pos_block_time` into `CreateNewBlock()`
  - Guarded `GetMinFee()` change reduction in `wallet/spend.cpp` against zero, negative, or dust change, and restored the `nDepth < 0` filter in `AvailableCoins()` to exclude conflicted transactions
- **P2P compact blocks (PoS):**
  - Populated recent-block caches (`m_most_recent_block`, `m_most_recent_compact_block`, `m_most_recent_block_hash`, `m_most_recent_block_txs`) in `PeerManagerImpl::BlockConnected()` for validated PoS blocks (outside IBD/background chainstates) and guaranteed `BLOCK_PROOF_OF_STAKE` on `CBlockHeaderAndShortTxIDs::header.nFlags`, eliminating redundant `ReadBlockFromDisk()` calls under `cs_main` while keeping `NewPoWValidBlock()` PoW-only
  - Treated `"bad-blk-signature"` as `READ_STATUS_FAILED` in `PartiallyDownloadedBlock::FillBlock()` so mutated `vchBlockSig` compact blocks fall back to `GETDATA(MSG_BLOCK)`, and capped `cmpctblock.vchBlockSig` at 73 bytes (`READ_STATUS_INVALID`) in `InitData()`
- **Tests & fuzzing:**
  - Updated `partially_downloaded_block` fuzz harness to mark index `1` as available for PoS blocks with prefilled coinstakes
  - Updated `src/test/data/key_io_valid.json` test vectors to Blackcoin Base58 prefixes and Bech32 HRPs

## v28.4.2-pre_20261205 (2026-12-05)
- **Checkpoints & chain data:** Updated mainnet (`6132000`) and testnet (`3056000`) checkpoints, `defaultAssumeValid`, `nMinimumChainWork`, and `chainTxData` for Protocol V3.2
- **Validation:**
  - Enforced hardened checkpoints on cached invalid and new headers in `AcceptBlockHeader()` so peers on pre-V3.2 forks are disconnected and discouraged immediately during header sync
  - Enforced PoW/PoS `nBits` bounds and post-V2 stake timestamp masking in `HasValidProofOfWork()`, and validated PoS/PoW header rules against the block body
  - Fixed `PermittedDifficultyTransition()` to allow single-block PoS difficulty jumps and compact-round `posLimitV2`, eliminating header presync stalls during IBD
  - Enforced coinbase maturity and minimum fee using block time under Protocol V3.2
  - Removed Pay-to-Anchor (P2A) handling from the script interpreter and solver
- **P2P & networking hardening:**
  - Returned `BLOCK_INVALID_HEADER` on `stake-check-kernel-failed` in `CheckProofOfStake()` to discourage peers relaying invalid PoS kernels
  - Bounded the header spam filter (`m_service_headers`) memory with TTL and size-cap eviction, capped single-height header repetition (`maxAvg * 2`), and fixed `CNodeHeaders::addPoint()` replay reset
  - Scaled block download timeouts (`BLOCK_DOWNLOAD_TIMEOUT_BASE` / `BLOCK_DOWNLOAD_TIMEOUT_PER_PEER`) for 64-second block spacing
  - Limited `INV` header-sync fan-out to preferred download peers and fast-forwarded stale `HeadersSyncState` presync peers
  - Honored `MAX_MONEY` feefilter during IBD in `MaybeSendFeefilter()`
  - Removed redundant rolling-checkpoint timestamp check and unused `ProcessNetBlock` declaration
- **Indexing & tests:**
  - Fixed pre-PoSv3 `coinstatsindex` fee double-counting in `effective_subsidy` / `unclaimed_rewards` (`CustomAppend` and `ReverseBlock`), cleaned up dead `ApplyStats` code, and expanded `coinstatsindex_coinstake_awareness` unit tests
  - Fixed `TestChain100Setup` block creation (merkle root commitment and Scrypt PoW)
- **CI & packaging:** Published multi-arch Docker images to GHCR (`ghcr.io`) alongside Docker Hub (`28.4.2`), added rolling GitHub pre-release zip uploads with `SHA256SUMS`, and restricted default workflow `GITHUB_TOKEN` permissions to `contents: read`

## v28.4.1 (2026-11-27)
- **Protocol V3.2 activation:** Scheduled for **Monday, November 30, 2026 at 13:00:00 UTC** (`nProtocolV3_2Time = 1796043600`) — mandatory upgrade before activation
- Fixed transaction fee double-counting bug in `ConnectBlock()` (Protocol V3.2)
- Added block-level conservation-of-money invariant (`bad-blk-inflation`) ensuring net block emission never exceeds the block subsidy (Protocol V3.2)
- Gated unknown witness version (`v > 1`) creation and spend rejection (`bad-unknown-witness-version` and `SCRIPT_VERIFY_DISCOURAGE_UPGRADABLE_WITNESS_PROGRAM`) on Protocol V3.2
- Aligned `bad-tx-time` check under Protocol V3.2 across v26.2 and v28.4
- Used deterministic block timestamp in `Consensus::CheckTxInputs()` for v2+ transactions (Protocol V3.2) and next-block timestamp in mempool `PreChecks()`
- Rejected coinstake transactions at index `>= 2` in proof-of-work blocks (`CheckBlock()`)
- Required `fCheckSig` before caching `block.fChecked` in `CheckBlock()`
- Prevented signed `int64_t` overflow UB in `CAmount` additions across consensus validation (`MAX_MONEY == INT64_MAX`)
- Gated `SCRIPT_VERIFY_WITNESS` and `SCRIPT_VERIFY_TAPROOT` in `CheckProofOfStake()` on active deployments
- Aligned `tx.version` signed comparison for `nTime` serialization and `CheckBlockSignature()` `OP_RETURN` handling with v26.2
- Fixed staker 16s window phase drift (`MsUntilNextWindow()` millisecond alignment) and `search-interval` resetting to `0` on mid-slot wakeups
- Hardened staking, P2P, RPC, and Qt stability: standardized `cs_wallet -> cs_main` lock order, gated `NewPoWValidBlock()` on PoW blocks, prevented `ThreadStakeMiner` spin loop on keypool failure, guarded `StartStake`/`StopStake` with a mutex, fixed `PoSMiner`/`CreateCoinStake` tip race, stopped `BLOCK_HEADER_SYNC` instant-banning peers, evicted immature coinstake spends on reorg, hardened `checkkernel`/`burnwallet`/`optimizeutxoset`/`submitblock` RPCs, and fixed Qt `WalletModel`/`WalletWorker` data races and memory leak
- Updated mainnet `defaultAssumeValid`, `nMinimumChainWork`, and `chainTxData` to block `6119546`

## v28.4.0 (2026-09-21)
- Complete integration of Bitcoin Core 28.4.0
- Modernized build system with updated dependencies (secp256k1, leveldb, etc.)
- Header spam protection: Enhanced qtum header spam filter
- Rolling checkpoints: Enhanced qtum rolling checkpoint validation
- V2 transaction support: Proper handling of tx.version v2 
- Time handling: Migrated from `GetAdjustedTime()` to `GetAdjustedTimeSeconds()`
- COutPoint modernization: COutPoint::hash now typed as Txid
- Script validation: Enhanced P2SH and witness script handling
- Bury SegWit Deployment: start BIP-9 for Taproot deployment, July 12th
- SignKey carrier: `OP_RETURN` output with block-signing pubkey and masked timestamp (for block signing and v2 coinstake txid uniqueness)
- Input combining: Fixed COutPoint comparison (was comparing only tx hash, now full `COutPoint`)
- P2PK legacy support: Automatic upgrade of P2PK kernels to P2PKH rewards. Support SegWit v0/v1 staking.
- Staking thresholds: Reduced `GetStakeCombineThreshold` from 500 to 250 BLK
- Cache management: Automatic stake cache clearing when size grows too large
- Burn RPC modernization: Migrated to native `SendMoney` (Bitcoin Core 28.x style)
- Fee handling: Updated minimum and relay fee logic for Bitcoin Core 28.4
- OptimizeUTXO: Fixed weight checking to prevent oversized transactions
- SendMoneyToScript: Replaced with modern Bitcoin Core transaction building
- and many many more changes, and bugfixes


## v26.2.2 (2026-12-20)
### Security & Protocol Validation
- Fixed header `nFlags` vs. block `IsProofOfStake()` desync (`nLastPOWBlock` and PoS difficulty parity enforced across `ProcessNetBlock`, `ContextualCheckBlock`, `AcceptBlock`, and `ConnectBlock`; `CheckMerkleRoot` runs before `CheckBlockHeader`)
- Fixed `CheckTxInputs()` maturity and minimum-fee enforcement under Protocol V3.2 using deterministic block time
- Fixed CVE-2024-52911 (`txsdata` declared before `CCheckQueueControl` in `ConnectBlock()`)
- Normalized v2+ `coin.nTime` to `0` in `AddCoins()` and `CCoinsViewMemPool`, and guarded `tx.nTime` checks to v1 transactions (`nVersion < 2`) across validation and miner
- Guarded `nStakeModifier` persistence on `!fJustCheck` and marked `pindex` dirty on change; removed dead `fInstantBan` variable
- Moved `FutureDrift` header check to `ContextualCheckBlockHeader()` (`BLOCK_TIME_FUTURE`), null-guarded `AutoSelectSyncCheckpoint()` / `CheckSyncCheckpoint()`, and switched `AutoSelectSyncCheckpoint()` to use `nMaxReorganizationDepth`
- Completed buried-SegWit cleanup: moved `SCRIPT_VERIFY_CHECKSEQUENCEVERIFY` and `SCRIPT_VERIFY_WITNESS` into `MANDATORY_SCRIPT_VERIFY_FLAGS`, included `SCRIPT_VERIFY_TAPROOT` in `STANDARD_SCRIPT_VERIFY_FLAGS`, removed `fIncludeWitness` / `-prematurewitness`, dead `SCRIPT_VERIFY_DERKEY`, and `MAX_STANDARD_WITNESS_SIZE`, and enforced `TX_FEE_PER_KB` floor parity with `DEFAULT_MIN_RELAY_TX_FEE`
- Updated hardened checkpoints for mainnet (`6,132,000`, locking nodes onto the Protocol V3.2 chain) and testnet (`3,056,000`), along with `defaultAssumeValid`, `nMinimumChainWork`, and `chainTxData`
- Ignored invalid chains that fork below the last checkpoint in the large-work fork warning, so nodes upgraded from v26.2.1 with the pre-V3.2 fork's headers in their block index no longer warn "We do not appear to fully agree with our peers!" on every block
- Passed next-block time to `CTxMemPool::check()` from `validation.cpp`
- Fixed strict weak ordering in `CompareTxMemPoolEntryByDescendantScore`, included `m_unbroadcast_txids` in `DynamicMemoryUsage()`, and exempted `TX_CONFLICT` from reject-filter poisoning

### P2P & Networking
- Hardened PoS headers-first sync (`PRESYNC`/`REDOWNLOAD`): validated PoW/PoS `nBits` and post-V2 stake timestamp masking in `HasValidProofOfWork()`, bounded single-block PoS difficulty jumps in `PermittedDifficultyTransition()`, and regenerated `headerssync-params.py` constants for Blackcoin
- Stopped zero-penalty fake PoS block/header spam: penalized invalid PoS kernels (`BLOCK_INVALID_HEADER`), enforced hardened checkpoints on cached invalid headers, fixed `HeaderSpamFilter` peer keying/memory bounds/single-height replay/negative-arg clamping/onion isolation, and avoided double-counting on BIP-152 compact blocks
- Improved compact blocks for PoS: populated compact caches in `BlockConnected()`, capped `vchBlockSig` size, and fell back to `GETDATA` on mutated/non-canonical block signatures
- Scaled block download timeouts for 64s block spacing, limited `INV` header-sync fan-out, fast-forwarded stale presync peers, dropped legacy `OLD_VERSION` (70015) compatibility, restored `NODE_WITNESS` in `GetDesirableServiceFlags()`, and re-enabled pre-SegWit peer rejection in `FetchBlock()`

### Wallet & Staking
- Hardened staking-only wallet unlock across `FillPSBT()`, `walletpassphrase`, `newkeypool`, and `listdescriptors`, and fixed multi-wallet/RPC staking data races
- Masked PoS block time before mempool transaction selection in `CreateNewBlock()` and reserved coinstake weight headroom (`+12,000`)
- Checked `SignTransaction()` return value in `CreateCoinStake()`, guarded change reduction against negative/dust outputs, and skipped conflicted transactions (`nDepth < 0`) in `AvailableCoins()`
- Backported safe failure cleanup for wallet dump, restore, and migration plus BDB `Files()` safety check (`#34370`)
- Fixed P2PK solving, PSBT, and `pk()` signing in descriptor wallets, Base58Check address decoding when matching Bech32 HRP prefix, negative `-donatetodevfund` clamping, `-minstakingamount`/`-reservebalance` arg/help formatting, and `-paytxfee` high-fee warning
- Rejected unsupported Bech32/Bech32m witness versions (`v2–v16`) and non-32-byte `v1` programs in `DecodeDestination()` (preventing `validateaddress` false positives and stuck wallet sends to incompatible fork addresses while preserving historical display), fell back to `raw(...)` descriptors in `InferScript()`, guarded address-book load/write against invalid destinations, and added `TransactionChangeType()` fallback for descriptor wallets without legacy keys
- Replaced uncaught `std::stoi` with `GetIntArg` for `-txversion`

### RPC & Qt GUI
- **Breaking:** Removed `-rpcserialversion` for v28.4.2 parity — RPC, REST, ZMQ, and `checkkernel` now always include witness data; any config or CLI option specifying `-rpcserialversion` (`0` or `1`) will fail startup
- Fixed `checkkernel` on mainnet (`test_block_validity = false`, masked `pos_block_time`, safe 20-byte key-hash derivation), `getblocktemplate` stale `fPreSegWit` / `wtxid` handling, `submitblock` PoS `nFlags` + `cs_main` lock, `optimizeutxoset` (`amount <= 0`, `max_vsize`, empty-output guards), and `getblockstats` PoS accounting
- Fixed RPC parameter indices/CLI conversions (`send`, `sendall`, `sendtoaddress`, `FundTransaction` `minconf`/`maxconf`), added `.isNull()` checks on optional Blackcoin RPC params, fixed `staking(true)` error handling when `!CanStake()`, and enabled post-Taproot `bech32m` addresses, `tr()` descriptor imports, and Qt Receive Bech32m in descriptor wallets (matching v28.4.2 while keeping `LEGACY` default)
- Aligned `RPCResult` schemas for `getdifficulty`, `getdeploymentinfo`, `getblock`, `getstakinginfo`, `checkkernel`, and `staking`
- Fixed Qt `ReserveBalance` unit conversion & QSettings migration, `BitcoinGUI::updateStakingIcon` 32-bit overflow, `OverviewPage` `watch_only_stake` total, `SendCoinsDialog` watch-only button, `Intro` required-space initialization, and hiding staking options when `-disablewallet` is set

## v26.2.1 (2026-11-27)
- **Protocol V3.2 activation:** Scheduled for **Monday, November 30, 2026 at 13:00:00 UTC** (`nProtocolV3_2Time = 1796043600`) — mandatory upgrade before activation
- Fixed transaction fee double-counting bug in `ConnectBlock()` (Protocol V3.2)
- Added block-level conservation-of-money invariant (`bad-blk-inflation`) ensuring net block emission never exceeds the block subsidy (Protocol V3.2)
- Blocked creation and spending of unknown witness versions (`v > 1`) under Protocol V3.2 (`bad-unknown-witness-version` and `SCRIPT_VERIFY_DISCOURAGE_UPGRADABLE_WITNESS_PROGRAM`), and rejected `WITNESS_UNKNOWN` in mempool standardness
- Aligned `bad-tx-time` check under Protocol V3.2 across v26.2 and v28.4
- Used deterministic block timestamp in `Consensus::CheckTxInputs()` for v2+ transactions (Protocol V3.2) and next-block timestamp in mempool `PreChecks()`
- Rejected coinstake transactions at index `>= 2` in proof-of-work blocks (`CheckBlock()`)
- Required `fCheckSig` before caching `block.fChecked` in `CheckBlock()`
- Prevented signed `int64_t` overflow UB in `CAmount` additions across consensus validation (`MAX_MONEY == INT64_MAX`)
- Backported deployment-gated `CheckProofOfStake()` script verification (`P2SH` + SegWit/Taproot when active)
- Hardened PoS relay and reorg handling: gated `NewPoWValidBlock()` on PoW blocks, evicted immature coinstake spends in `MaybeUpdateMempoolForReorg()`, and fixed the PoS coinstake check in `ProcessNetBlock()`
- Buried SegWit deployment (`SegwitHeight`), added BIP-9 Taproot deployment parameters, and updated checkpoints, DNS seeds, `defaultAssumeValid`, `nMinimumChainWork`, and `chainTxData`

## v26.2.0 (2024-12-18)
- Begin signalling for SegWit activation on mainnet on June 20, 2025

## v26.2.0-beta-2 (2024-11-20)
- Activated SegWit on testnet on Sep 23, 2024
- Changed miner activation window parameters for BIP9 soft fork deployment
- Updated derivation path with the BIP44 coin type for descriptor wallets
- Abandon coinstake transactions when orphaned (Peercoin commit `f6896a4`)
- Show P2PK addresses for coinstake transactions in RPC
- Show the reward value for coinstake transactions in RPC

## v26.2.0-beta-1 (2024-08-07)
- Updated to Bitcoin Core 26.2
- Activated Segwit on regtest
- New mempool.dat format (backport of Core's PR28207)

## v26.1.0-beta-1 (2024-05-24)
- Updated to Bitcoin Core 26.1
- Create V2 transactions by default
- Disconnect from peers older than version 70015
- Increased `DUST_RELAY_TX_FEE` and `DEFAULT_MIN_RELAY_TX_FEE` to 100000
- Eliminated segfault occurring after a power outage
- Enabled V2 P2P transport by default (backport of Core's PR29347 and 29058)
- Enabled `checkkernel` RPC call
- Only delete the PID file if we created it (backport of Core's PR28946)
- Set minimum UTXO value to be used for staking to 0.1 BLK (can be overridden with `-minstakingamount` parameter)

## v26.0.0-beta-1 (2024-02-12)
- Updated to Bitcoin Core 26.0
- Fixed a bug that prevented adding more inputs in the coinstake transaction for legacy wallets
- Fixed a bug causing inability to connect to fixed seeds
- Fixed reindexing

## v25.1.0-alpha-3 (2024-01-30)
- Set mainnet hard fork date to April 24, 2024
- Use virtual transaction size in minimum fee calculation
- Fixed a bug with header syncing between More 25.1 nodes
- Fixed windows build
- Enabled flushing of orphaned stakes also on wallet start
- Enabled staking with P2WPKH inputs

## v25.1.0-alpha-2 (2023-11-24)
- Fixed a bug with segfault on wallet close when staking is enabled
- Added full support for descriptor wallets, including staking
- Added support for staking with multiple wallets simultaneously
- Removed GUI staking warnings due to incompatibility with multiple staking threads
- Enabled `staking` RPC call
- Multiple minor changes to ThreadStakeMiner() algorithm

## v25.1.0-alpha-1 (2023-10-24)
- Updated to Bitcoin Core 25.1
- Removed OpenSSL
- Implemented maximum witness size policy (Peercoin RFC-0027)
- Added `optimizeutxoset` RPC method to simplify splitting coins for efficient staking (Peercoin PR711)
- Added a GUI warning if unable to stake

## v22.1.0-alpha-2 (2023-01-24)
- Flush orphaned stakes prior to each staking attempt
- Enabled checkpoints by default
- Added rolling checkpoints checks

## v22.1.0-alpha-1 (2023-01-20)
- Updated to Bitcoin Core 22.1

## v13.2.3 (2024-05-18)
- Create V2 transactions by default
- Disconnect from peers older than version 70015
- Increased `DEFAULT_MIN_RELAY_TX_FEE` to 100000

## v13.2.2 (2024-01-24)
- Set mainnet hard fork date to April 24, 2024
- Adjusted minimum fee calculations

## v13.2.1 (2023-07-04)
- Reduced the minimum fee after a fork
- Fixed a bug in the derivation of TxTime that could potentially lead to unplanned hard forks
- Fixed a segfault issue occurring during the initial sync

## v13.2.0 (2022-11-24)
- Changed versioning (backport of Core's PR20223)
- Testnet hard fork: Removed transaction timestamp
- Testnet hard fork: Increased transaction fees and set minimum transaction fee of 0.001 BLK
- Testnet hard fork: Enabled relative timelocks (OP_CHECKSEQUENCEVERIFY, BIP62, 112 and 113)
- Enabled compact block relay protocol (BIP152)
- Added an option to donate the specified percentage of staking rewards to the dev fund (20% by default)
- Set default `MAX_OP_RETURN_RELAY` to 223
- Removed `sendfreetransactions` argument
- Get rid of `AA_EnableHighDpiScaling` warning (backport of Core's PR16254)
- Updated multiple dependencies

## v2.13.2.9 (2022-02-24)
- Updated leveldb, which should resolve the "missing UTXO" staking issue
- Updated dependencies and ported build system from Bitcoin Core 0.20+
- Updated crypto and added CRC32 for ARM64
- Updated univalue to v1.0.3
- Updated to Qt v5.12.11
- Updated to OpenSSL v1.1.1m
- Added `getstakereport` RPC call
- Added `--use-sse2` to enable SSE2
- Code cleanup (headers, names, etc)

## v2.13.2.8 (2021-02-24)
- Immediately ban clients operating on forked chains older than nMaxReorganizationDepth
- Fixed IsDust() policy to allow atomic swaps
- Updated fixed seeds for mainnet and testnet
- Updated dependencies for MacOS

## v2.13.2.7 (2020-11-24)
- Dust mitigation in mempool (by JJ12880 from Radium Core) 
- Compile on MacOS Catalina
- Cross-compile MacOS with Xcode 11.3.1
- Updated dependencies for Windows x64, Linux x64, MacOS, ARM64, ARMv7
- Sign/verify compatibility with legacy clients 
- Increased dbcache to 450MB
- Disabled stake cache for now
- Updated fixed seeds for mainnet and testnet

## v2.13.2.6 (2020-07-21)
- Fix staking memory leak (by JJ12880 from Radium Core)
- Updated fixed seeds
- Added secondary Blackcoin DNS seeder

## v2.13.2.5 (2020-04-28)
- Updated Berkeley DB to 6.2.38
- Updated OpenSSL to 1.0.2u
- Updated fixed seeds
- Changed default port on regtest to 35714

## v2.13.2.4 (2019-11-11)
- Updated fixed seeds
- Added `burn` RPC call
- Set default `MAX_OP_RETURN_RELAY` to 15000
- Removed unit selector from status bar

## v2.13.2.3 (2019-04-02)
- Updated fixed seeds
- Some small fixes and refactorings
- Fixed wrongly displayed balances in GUI and RPC
- Added header spam filter (fake stake vulnerability fix)
- Added total balance in RPC call `getwalletinfo`

## v2.13.2.2 (2019-03-13)
- Updated dependencies
- Updated fixed seeds
- Some small fixes and updates
- Fixed `walletpassphrase` RPC call (wallet now can be unlocked for staking only)
- Allowed connections from peers with protocol version 60016
- Disabled BIP 152

## v2.13.2.1 (2018-12-03)
- Updated to Bitcoin Core 0.13.2
- Some small fixes and updates from Bitcoin Core 0.14.x branch
- Fixed testnet and regtest
- Added Qt 5.9 support for cross-compile
- Added Qt support for ARMv7
- Added out-of-sync modal window (backport of Core's PR8371, PR8802, PR8805, PR8906, PR8985, PR9088, PR9461, PR9462)
- Added support for nested commands and simple value queries in RPC console (backport of Core's PR7783)
- Added `abortrescan` RPC call (backport of Core's PR10208)
- Added `reservebalance` RPC call
- Removed SegWit
- Removed replace-by-fee
- Removed address indexes
- Removed relaying of double-spends
- Removed drivechain support using OP_COUNT_ACKS
- Proof-of-stake related code optimized and refactored

## v2.12.1.1 (2018-10-01)
- Rebranded to Blackcoin More
- Some small fixes and updates from Bitcoin Core 0.13.x branch
- Added "Use available balance" button in send coins dialog (backport of Core's PR11316)
- Added a button to open the config file in a text editor (backport of Core's PR9890)
- Added `uptime` RPC call (backport of Core's PR10400)
- Removed P2P alert system (backport of Core's PR7692)
