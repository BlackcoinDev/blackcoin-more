# Changelog

## v29.5.0-pre_20270102 (2027-01-02)
- **Validation, policy & P2P:**
  - Ported upstream `#33105` `SpendsNonAnchorWitnessProg()` (`be5aec04d3`), replacing the witness-stripped retry loop in `PolicyScriptChecks()` with the single-pass helper and adding `spends_witness_prog` tests
  - Tightened `OP_RETURN` standardness (M-03, `0f52ff6959`) from `nDataOut > 1 && nDataOut > tx.vout.size()/2` to `nDataOut > 1` (single `OP_RETURN` allowed; Blackcoin's `MAX_OP_RETURN_RELAY = 223` retained) with ratio-bypass regression coverage
  - Removed dead `PayToAnchor` and `TxoutType::ANCHOR` scaffolding (`5276c4f13e`) while retaining low-level `CScript::IsPayToAnchor()` for `#33105`
  - Fixed orphan/package relay edge cases (M-04, M-05, `5e1c5cfb04`): preserve orphans across `TX_RECONSIDERABLE`, replace `MEMPOOL_ENTRY` `Assume(false)` in `ProcessPackageResult()` with `MempoolAcceptedTx()` cleanup, and make the second `AcceptPackage()` trim path return `TX_RECONSIDERABLE` / `"mempool full"` with an optional-value `FeeFailure` guard
  - Added `TxRequestTracker::ForgetTxHashOfType(const GenTxid&)` (`c008b24d3a`, matching upstream `d8c1eb7e8d`), using it only at the main wtxid rejection site in `MempoolRejectedTx()` while keeping `TX_INPUTS_NOT_STANDARD` and `DIFFERENT_WITNESS` cleanup untyped; skipped `ProcessInvalidTx()` for `TX_RECONSIDERABLE` package failures in `ProcessPackageResult()` (matching upstream `a0545eb857`)
  - Updated `Find1P1CPackage()` (`2c530ec81f`, matching upstream `9e8e61ae8e`) to skip and erase orphan children whose txid (`GenTxid::Txid`) is already in the mempool, covering both exact and different-witness variants while keeping defensive `MEMPOOL_ENTRY` cleanup in `ProcessPackageResult()`
  - Evicted stale mempool entries on `IsProtocolV3_1`/`IsProtocolV3_2` boundary transitions in `ConnectTip()` via `EvictMempoolEntriesInvalidAtProtocolTime()` (M-08, `4f08ea5800`)
  - Backported surgical `v30–v32` security & safety fixes (`54955da7eb`, `b77cffcd35`): owned `FastRandomContext` in `TxDownloadManagerImpl` (`80eaa6cabf`) + mined-parent orphan reconsideration in `BlockConnected()` (`9cc7dc50bd`), `HeadersSyncState` lagging-clock `SystemClockError`/`std::abort()` guard (`58dfcf29f6`/`ff3e2e4ebd`), one orphan per `ProcessOrphanTx()` call (CVE-2024-52914 residual, `28a41e61ab`), IBD skip before `m_txdownloadman.BlockConnected()` (`af99643454`), and `BlockManager::AddUnlinkedBlock()` deduplication with `CheckBlockIndex()` uniqueness assert (`6b58eb6d51`)
- **Wallet, RPC & indexing:**
  - Changed `CWallet::CommitTransaction()` to return `bool` with defaulted `std::string* err_out = nullptr` (M-07, `ea79c795a0`), keeping persisted txs retryable/abandonable while all 4 RPC call sites (`FinishTransaction`, `SendMoney`, `burnwallet`, `optimizeutxoset`) throw `RPC_WALLET_ERROR` (`-4`) with the txid and broadcast reason
  - Hardened `RestoreWallet()` cleanup in pre-existing directories (Finding 5, `2c530ec81f`): snapshot `.walletlock`, `db.log`, and `database/` existence before `LoadWallet()`, removing `wallet.dat` plus only newly-created BDB sidecar artifacts on failure (never `remove_all()` on a pre-existing directory)
  - Fixed reversed `DB_MUHASH` mismatch log arguments in `CoinStatsIndex::CustomInit()` (`c008b24d3a`) so stored prints `entry.muhash` and block prints computed `out`
  - Fixed a `SIGSEGV` in `BaseIndex::Rewind(..., nullptr)` (`c634761dda`) by guarding `BaseIndex::BlockConnected()` against `!pindex->pprev` when `best_block_index` is already non-null (genesis) after Blackcoin's `#22` locator fallback, and removed the wrong `assert(current_tip == m_best_block_index)` in `BaseIndex::Rewind()` (`b77cffcd35`, upstream `acf50233cd`)
  - Backported surgical `v30–v32` wallet/RPC/parser hardening (`54955da7eb`, `b77cffcd35`): literal `util::ReplaceAll()` fixing `-walletnotify` shell expansion (`b811aeabad`), BDB read-only parser bounds/LSN/B-tree cycle checks (`e2b0984f99`, `dc3a2b9c3b`, `b2de59d486`; preserving BTree v9 for old `v1.2.x` BDB 5.3 wallets + v10 for BDB 6.2.38), `CWallet::RemoveTxs()` erasing only the removed txid from `mapTxSpends` (`290526bc6d`), `PSBTInputSignedAndVerified()` off-by-one assert (`2f5b1c5f80`), `gethdkeys(private=true)` partial-xprv guard (`6e3a0afc2f`), `AutomaticCoinSelection()` precedence fix (`0026b330c4`), `-nosettings` `WriteSettingsFile()` guard (`013b0b2de4`), and `descriptor.cpp` `Clone()` `std::back_inserter` fix (`f2f0a0ca4c`)
- **Build, crypto & kernel library:**
  - Renamed scrypt `be32` helpers to `scrypt_be32dec()` / `scrypt_be32enc()` (`44469a7c74`) to fix FreeBSD builds
  - Bumped `COPYRIGHT_YEAR` to `"2027"` (`d6f2d5f441`)
  - Removed global `Params()` dependencies from `libbitcoinkernel` (`e81518f389`, fixing shared-library link failures under `dev-mode` / `BUILD_SHARED_LIBS=ON` + `BUILD_KERNEL_LIB=ON`): threaded `const Consensus::Params&` explicitly through `GetMinFee()`, `Consensus::CheckTxInputs()`, sequence-lock helpers (`CalculateSequenceLocks()`, `EvaluateSequenceLocks()`, `SequenceLocks()`), PoS/stake-cache helpers (`CheckCoinStakeTimestamp()`, `CheckStakeBlockTimestamp()`, `CheckKernel()`, `CacheKernel()`), `CTxMemPool::check()`, `FutureDrift()` (and `db915c446a` in `CheckBlock()`), `CheckFinalTxAtTip()`, `CalculateLockPointsAtTip()`, `CheckSequenceLocksAtTip()`, and a new `CBlockIndex::GetMedianTimePast(const Consensus::Params&)` overload (keeping the 0-arg wrapper for non-kernel callers); switched `CheckProofOfStake()` to `chainman.GetConsensus()`, `AutoSelectSyncCheckpoint()` to `BlockManager::GetConsensus()`, and `pow.cpp`'s regtest mindiff check to `params.fPowNoRetargeting`; updated wallet, test, bench, and fuzz callers (including initializing `TestingSetup` in `bench/coin_selection.cpp` so `wallet.chain().chainman()` is non-null); and added missing `BLOCK_HEADER_SPAM`, `BLOCK_HEADER_REJECT`, and `BLOCK_HEADER_SYNC` switch cases in `src/bitcoin-chainstate.cpp`
  - Updated `cmake/module/FindBerkeleyDB.cmake` (`0fd9947066`) to keep BDB `6.2` as the primary version with `18.1 > 5.3 > 4.8` optional fallbacks (non-`6.2` portability warning preserved)
- **Tests, benchmarks & CI:**
  - Ported bench fixtures to Blackcoin (`block3345093.raw`) and implemented `MockableDatabase::Backup()` for `WalletMigration` (`eec114d2f1`)
  - Added PoS compact-block tests in `blockencodings_tests` (`b7e999f2a9`), converted the high-S signature test to a real negated PoS block signature (`c008b24d3a`), added `ForgetTxHashOfTypeTest` (`c008b24d3a`), added `find1p1c_skips_mempool_entry_orphan` (`2c530ec81f`, incl. different-witness case), and added `p2p_package_reconsiderable.py` (`2c530ec81f`)
  - Ported `wallet_backup.py` to Blackcoin (`10000` BLK subsidy, `(14 + COINBASE_MATURITY) * 10000` total, `-staking=0`, disabled-pruning skip) and added standalone `wallet_restore_cleanup.py` (`c634761dda`)
  - Ported the remaining 7 core unit test suites (`879f28c818`) and expanded `ci/blackcoin/run-tests.sh` (plus `ci/blackcoin/Dockerfile` comments) to **41 core / 43 BDB unit suites** (incl. `txrequest_tests`, `remove_txs_preserves_conflicting_spends`, `blockmanager_add_unlinked_dedup`, `system_clock_lagging_behind_chain_start`), **40 SQLite / 12 BDB / 52 total functional tests** (adding `p2p_package_reconsiderable.py`, `wallet_backup.py --descriptors`/`--legacy-wallet`, `wallet_restore_cleanup.py`, `wallet_notify_escape.py`, `p2p_ibd_txrelay.py`, `p2p_orphan_parent_confirmed.py`, `wallet_migrate_bdb_ro.py`, `wallet_legacy_v26_fixture.py` with sanitized `v26.2.2` BDB 6.2.38 fixture, and non-BDB `_test_restart_after_chainstate_reset()` in `feature_coinstatsindex.py`) (`c634761dda`, `54955da7eb`, `b77cffcd35`)
  - Added a `kernel` mode to `ci/blackcoin/run-tests.sh` and a `kernel-link` job in `.github/workflows/ci-tests.yml` (`832d567657`) that builds and links both `bitcoinkernel` and `blackmore-chainstate` (shared with `-Wl,--no-undefined` and static)

## v29.5.0-pre_20270101 (2027-01-01)
- **Crypto & RPC:**
  - Renamed scrypt endian helpers to `scrypt_le32dec()` / `scrypt_le32enc()` (`471dc08410`, cherry-pick of `c5ebe53dcc` from 26.2.2) to avoid collisions with newer macOS SDK `<sys/endian.h>`
  - Guarded `simulaterawtransaction()` balance-change accumulation with `CheckedAdd()` (`496e5c6d56`), rejecting overflowing raw-transaction output sums instead of signed overflow, and ported `wallet_simulaterawtx.py` to Blackcoin's 10,000 BLK PoW subsidy with an overflow regression case
- **Overflow hardening:**
  - Added `SaturatingSub()` to `src/util/overflow.h` with unit coverage and hardened remaining `CAmount` aggregate arithmetic (non-consensus): `optimizeutxoset()` and `sendall()` input/available totals (`src/wallet/rpc/spend.cpp`), `getAvailableBalance()` (`src/wallet/interfaces.cpp`), `PreSelectedInputs::Insert()` (`src/wallet/spend.h`), `listreceivedbyaddress()` tallies (`src/wallet/rpc/transactions.cpp`), `summed_bump_fees` (`src/wallet/spend.cpp`), `COutput::ApplyBumpFee()` and effective values (`src/wallet/coinselection.h`), `SelectionResult` selected/effective/bump totals, waste, change, and target merge (`src/wallet/coinselection.cpp`), `MiniMiner` ancestor fees and bump-fee subtraction (`src/node/mini_miner.{h,cpp}`), and `TxGetCredit()`/`TxGetChange()`/`CachedTxGetAvailableCredit()`/`CachedTxGetCredit()`/`CachedTxGetDebit()`/`GetBalance()`/`GetAddressBalances()` (`src/wallet/receive.cpp`)
- **Tests & CI:**
  - Enabled `wallet_simulaterawtx.py` in both descriptor and legacy-wallet modes in `ci/blackcoin/run-tests.sh` (`4b8249c71d`, **32 → 33** SQLite / **41 → 43** BDB functional tests) and updated the corresponding CI counts/comments in `ci/blackcoin/run-tests.sh` and `ci/blackcoin/Dockerfile`
- **Documentation:**
  - Updated the PoS v3.2 whitepaper and added Waystone updates to `BIP360_P2MR` (`fbc3876807`, `0f6742ba4c`)

## v29.5.0-pre_20261230 (2026-12-30)
- **Wallet & staking:**
  - Handled missing `MiniMiner` bump-fee entries (`dd9d25c9b3`, e.g., when >500 unconfirmed txids hit `GatherClusters()`'s limit, upstream `#29711`) by changing `AvailableCoins()` to return `util::Result<CoinsResult>`, replacing unchecked `.at()` calls in `FetchSelectedInputs()` and `AvailableCoins()` with `find()` returning a descriptive wallet error (propagated through `CreateTransactionInternal()`, `optimizeutxoset`, and `sendall`), and adding a 501-unconfirmed-tx regression test in `test/functional/wallet_create_tx.py`
  - Restored `avoid_reuse` enforcement across all six standard send/fund RPCs (`a8a7156d8a`): added optional `avoid_reuse` at arg index `6` of `sendtoaddress` and `sendmany` (preserving positional indices `0..5`), wired `GetAvoidReuseFlag()` + `m_avoid_partial_spends |= m_avoid_address_reuse` in `FundTxDoc()`/`FundTransaction()` (`fundrawtransaction`, `send`, `walletcreatefundedpsbt`) and `sendall` (matching its help text), and added matching `CRPCConvertParam` entries in `src/rpc/client.cpp`
  - Hard-disabled Proof-of-Stake staking for wallets with `avoid_reuse` enabled (`5c76ee454b`, `4e82a04513`; fixes the P1 silent staking stall found on testnet at height `3094425` caused by `GetStakeWeight()` and `CreateCoinStake()` calling `GetBalance()` with default `avoid_reuse=true`). Added `inline` `CanWalletStake()` / `GetStakingDisabledReason()` helpers in `src/wallet/staking.h` (keeping `libbitcoin_wallet` decoupled so `bin/blackmore-wallet` links cleanly) covering `DISABLE_PRIVATE_KEYS`, `BLANK_WALLET`, `AVOID_REUSE`, and empty keypools; guarded `StartStake()`, `GetStakeWeight()` (returns `0`), `CreateCoinStake()` (returns `false`), `GetBalance(..., /*avoid_reuse=*/false)` in both staking paths, `interfaces.cpp` `setEnabledStaking(true)` / `setWalletUnlockStakingOnly(true)`, `staking true`, `getstakinginfo` (`error` field), `createwallet avoid_reuse=true` (`warnings`), `WALLET_FLAG_CAVEATS`, and `setwalletflag avoid_reuse true` (rejected while staking is active). Existing `avoid_reuse` staking wallets must run `setwalletflag avoid_reuse false` before staking again
  - Closed ineligible staking-only unlock paths (`da492d3c3d`, `ae2a4f3195`): added `interfaces::Wallet::canStake(std::string& reason)`, pre-checked it in `AskPassphraseDialog` before decrypting, changed `setWalletUnlockStakingOnly()` to return `bool` and call `m_wallet->Lock()` on rejection (fail-closed across races and `UnlockContext` restore), and rejected `walletpassphrase(..., stakingonly=true)` in `src/wallet/rpc/encrypt.cpp` when `!CanWalletStake()`
  - Fixed `GetBalance()` hiding previously marked-used outputs after running `setwalletflag avoid_reuse false` (`5b9d1f64af`, caught live on upgraded testnet `stress_avoidreuse` at height `3094578` where `getwalletinfo.balance` and `getbalances.mine.trusted` showed `0.0` while `getbalance` and `getstakinginfo.weight` showed `10,006.5 BLK`) by gating `ISMINE_NO` on `avoid_reuse && wallet.IsWalletFlagSet(WALLET_FLAG_AVOID_REUSE)` in `src/wallet/receive.cpp`, and added `test_toggle_balance_consistency()` in `test/functional/wallet_avoidreuse.py` covering `true → false → true`
  - Restored `hasAssumedValidChain()` rescan/`importdescriptors` diagnostics in `src/wallet/rpc/backup.cpp` and `src/wallet/rpc/transactions.cpp` (`e2ceca1a97`, since regtest still defines `m_assumeutxo_data` snapshot heights) and removed the contradicting grep check from `.github/workflows/ci-tests.yml`
- **Tests & CI:**
  - Ported `test/functional/wallet_sendall.py` to Blackcoin rules (`265b029600`, `a2176ee3e6`: `-staking=0`, `0.001 BLK/kvB` fee floor / `DUST_RELAY_TX_FEE = 100000`, `settxfee`, and `sendall_uses_size_based_fee_without_ancestor_bump()` asserting `out_high == out_low`), expanded `test/functional/wallet_avoidreuse.py` with `-staking=0`, `test_rpc_avoid_reuse_wiring()`, `test_staking_incompatibility()` (incl. `-staking=1` auto-start, recovery, and encrypted `walletpassphrase` checks), and `test_toggle_balance_consistency()` (`5b9d1f64af`), and enabled both modes of each test in `ci/blackcoin/run-tests.sh` (`97304c44e0`, **30 → 32** SQLite / **37 → 41** BDB functional tests; `ci/blackcoin/Dockerfile` comments updated)
  - Added `compress_tests` to `UNIT_SUITES` (**32 → 33** core / **35** BDB) and `fee_rate` + `integer` to `FUZZ_TARGETS` (**17 → 19**) in `ci/blackcoin/run-tests.sh` (`a2176ee3e6`; verified locally on macOS ARM64 with Homebrew LLVM 23 + SQLite `3.55.0`: `fee_rate` `18,005` runs, `integer` `5,028` runs, zero sanitizer findings)
  - Switched `.github/workflows/ci-tests.yml` to manual-only `workflow_dispatch` with optional `run_macos` input (`default: false`) (`53b2fd6eed`)

## v29.5.0-pre_20261229 (2026-12-29)
- **Upgrade & build system:**
  - Merged Bitcoin Core `v29.5` (`16ca532c82`, 1,679 upstream commits from `v28.4..v29.5`) into `v29.x-dev`, replacing Autotools with CMake (`>= 3.22`) and C++20 across all binaries (`blackmored`, `blackmore-qt`, `blackmore-cli`, `blackmore-tx`, `blackmore-util`, `blackmore-wallet`, `bench_blackmore`, `fuzz`, `test_blackmore`, `test_blackmore-qt`)
  - Decoupled `bitcoin_wallet` from `bitcoin_node` (fixing GNU `ld` unresolved symbols and circular linkage for `blackmore-wallet` and fuzz targets) by moving consensus `GetMinFee()` into `src/consensus/minfee.cpp` (compiled into `bitcoin_common` and `bitcoinkernel`) and `MIN_TX_FEE`/`TX_FEE_PER_KB` into `src/consensus/consensus.h`, moving staking sources back into `bitcoin_node` with private `bitcoin_wallet` linkage, and guarding `ProcessBlockFound()` with `ENABLE_WALLET` so `-DENABLE_WALLET=OFF` builds cleanly
  - Preserved BDB `6.2.38` support (`WITH_BDB=ON` default) via `FindBerkeleyDB.cmake` (searching 6.2 first, warning via `WARN_INCOMPATIBLE_BDB`) and upgraded `depends/` to Qt `5.15.16` and Boost `>= 1.91` compatibility
  - Added explicit `ENABLE_SSE2` option (`OFF` by default; `ON` for x86_64 release/CI builds) with `PUBLIC` `USE_SSE2=1` propagation for Scrypt, standardized Windows NSIS installer output to `blackcoin-more-win64-setup.{nsi,exe}`, and migrated `contrib/guix/libexec/build.sh` to CMake
  - Operator-facing changes from `v29.x`: UPnP / `libnatpmp` replaced by built-in PCP/NAT-PMP (`-natpmp`, hidden `-upnp` compatibility warning); Tor onion listen port derived as `default_bind_port + 3` (`x+3`, `15717` on mainnet) when `-port` is set without `-bind=...=onion`; `dumptxoutset` now requires a `type` argument; disk logs rate-limited to `1 MiB/hr` per source location (`[*]` prefix); `-rpcthreads` default `4 → 16` / `-rpcworkqueue` `16 → 64`; `-blockreservedweight` startup bounds (`2000..4,000,000` WU); 32-bit default caps (`1 GiB` `-dbcache`, `500 MB` `-maxmempool`)
- **Validation, mempool & policy:**
  - Confirmed Taproot (BIPs 340–342) is active on mainnet at height `6165000` (and testnet at `2865000`), verified via `getdeploymentinfo` alongside buried CSV (`4908715`) and SegWit (`5805000`); updated mainnet `checkpointData`, `defaultAssumeValid`, `nMinimumChainWork`, and `chainTxData` to `6165000` (`a1964059...`), regenerated `headerssync` `REDOWNLOAD_BUFFER_SIZE` (`10885 → 10880`, `HEADER_COMMITMENT_PERIOD{617}`), documented heights in `doc/bips.md`, and kept BIP-9 deployment parameters unchanged in `src/kernel/chainparams.cpp`
  - Preserved Blackcoin PoS v1–v3.2 rules, `MAX_MONEY = INT64_MAX`, `100 sat/vB` fee floor (`TX_FEE_PER_KB = 100000`), `IsStandard()` `WITNESS_UNKNOWN` rejection, `TRDescriptor` max-satisfaction fix, and `BaseIndex` flush gate (`#34897`/`#36948`), while keeping RBF, TRUC, P2A, ephemeral dust, BIP-54, BIP-94 (`enforce_BIP94 = false`, GBT `mintime = MTP + 1`), pruning, and AssumeUTXO disabled/quarantined
  - Adopted `v29.x` fixes including LevelDB seek-compaction disabled + periodic chainstate compaction (`#35465`), precomputed tx data lifetime fix (`#35209`), `BaseIndex::Rewind` fix (`#33212`), `SpendsNonAnchorWitnessProg()` witness-stripping DoS check (`#33105`), `TX_CONFLICT`/`DIFFERENT_WITNESS` reject-filter exemption, and `64-bit` `flatfile` positions (`#36669`), plus initialized `CompactionState::Output::file_size = 0` in vendored LevelDB (`src/leveldb/db/db_impl.cc`, fixing an uninitialized read on early-abort compaction paths caught by `-ftrivial-auto-var-init=pattern`)
  - Defaulted `CMutableTransaction::nTime` to `0` (`a78abf542a`, fixing the original F-04 root cause so v2+ transactions match wire serialization and avoid non-deterministic wall-clock reads), added guarded `SetLegacyTransactionTime()` for v1 creation paths (`wallet/spend.cpp`, `rpc/rawtransaction_util.cpp`), preserved v1 `nTime` (including all-zero `0`) in `joinpsbts()` (`has_legacy_input`, copied to `shuffled_psbt.tx`) and across `1 → 2 → 1` toggles in `blackmore-tx` (`std::optional<uint32_t> explicit_time`), and removed the now-unnecessary `SetMockTime(1610000000)` workarounds from 5 of 6 fuzz targets (keeping `coins_view.cpp:48` for `CheckTxInputs()`)
  - Extended `AmountCompression` local UTXO/undo storage (`4abc9c897c`, no P2P wire or consensus change) with `TryCompressAmount(uint64_t)` per-branch checked arithmetic and a `VARINT(AMOUNT_COMPRESSION_ESCAPE = UINT64_MAX) + VARINT(raw)` escape for amounts where legacy `CompressAmount()` overflows `uint64_t` (e.g., `>= 2,049,638,230,412,172,403` sat on `e = 0`; legacy encodings remain byte-identical, old binaries cannot read escaped records), mirrored `read_compressed_amount()` in `contrib/utxo-tools/utxo_to_sqlite.py`, and lifted the `2e18` cap in `src/test/coins_tests.cpp` to `[0, MAX_MONEY]`
  - Hardened remaining `MAX_MONEY` / signed `CAmount` aggregate arithmetic and sentinels (non-consensus for valid amounts): checked `CCoinsViewCache::GetValueIn()` (`CheckedAdd()` + `Assert(MoneyRange(...))`), made `CFeeRate::operator+=` / `operator*` saturating (`SaturatingAdd()` / 4-quadrant `SaturatingMul()`), guarded `GenerateChangeTarget()`, stored `CTxMemPool::m_total_fee` in `arith_uint256` (clamped in `GetTotalFee()`), rejected overflowing subpackage modified fees with `PCKG_POLICY` / `package-fee-out-of-range` in `src/validation.cpp`, switched `MiniMiner::m_total_fees` to `std::optional<CAmount>` (`52ace99ef2`); guarded `getblockstats` (`CheckedAdd` + `arith_uint256` `feerate`/`avgfeerate`), `scantxoutset`, `GetReceived()`, `CoinsResult` (`Clear()` reset + saturation flags + shared `arith_uint256` `RecomputeEffectiveTotal()`), `src/wallet/staking.cpp` (`CreateCoinStake()`, `GetStakeWeight()`, `AvailableCoinsForStaking()`, `SelectCoinsForStaking()`), and `src/index/coinstatsindex.cpp` (checked add/sub returning `false` on overflow, persisted `DBVal` unchanged) (`6a9a5ec6e7`); and replaced `MAX_MONEY` "unset" sentinels with `std::optional<CAmount>` in `getblockstats` (`minfee`/`minfeerate`) and `CoinFilterParams` plus explicit `missing_amounts` tracking across `ParsePrevouts()`, `SignTransaction()`, wallet `ScriptPubKeyMan` paths, and `bitcoin-tx.cpp` (`f472ecd733`)
  - Hardened `MAX_MONEY` / signed `CAmount` and sanitizer-flagged arithmetic (non-consensus): replaced `CFeeRate(nFeePaid, num_bytes)` and `CFeeRate::GetFee()` with portable `uint64_t` `divmod` math + `CFeeRate::GetFeeChecked()` (fixing `settxfee 184467440.73809552` wrapping `nFeePaid * 1000` to `100000 sat/kvB` instead of rejecting, preserving exact `TX_FEE_PER_KB` consensus parity, avoiding `int64_t` multiplication overflow for `num_bytes >= 2`, handling `INT64_MIN` safely via `~static_cast<uint64_t>(x) + uint64_t{1}`, and saturating to `±MAX_MONEY`), guarded `GetMinFee(size_t, uint32_t)` against implicit `size_t → uint32_t` truncation (`> UINT32_MAX` returns `MAX_MONEY`), avoided implicit `int → uint32_t` sign change when masking `pblock->nTime` with `nStakeTimestampMask` in `src/node/miner.cpp`, changed `CalculateOutputValue()` to return `std::optional<CAmount>`, and replaced post-add `MoneyRange(a + b)` checks with pre-add `b > MAX_MONEY - a` bounds in PSBT and RPC analysis (`src/node/psbt.cpp`, `src/rpc/rawtransaction.cpp`)
- **P2P & networking:**
  - Adopted built-in PCP/NAT-PMP with IPv6 pinholing, multi-peer orphan parent fetching (`#31397`), invalid-tx peer-punishment fix (`#33050`), paused-send timeout (`#36667`), `poll()`/`select()` alignment (`#36665`), inbound Tor whitelist isolation (`#33395`), witness mutation check in `FillBlock` (`#32646`), DNS-seed `v2transport` preference (`#35766`), and macOS `pipe2` workaround (`#36218`)
  - Guarded `MaybeSendFeefilter()` against signed overflow when fee filters exceed `MAX_MONEY / 4`, and switched both relay `FEEFILTER` checks in `src/net_processing.cpp` to `GetFeeChecked()` so overflowing thresholds (including `FEEFILTER(MAX_MONEY)`) suppress relay unconditionally
  - Made `NextEmptyBlockIndex()` (`getmininginfo.next`) PoS-aware with explicit `fProofOfStake` `UpdateTime()` and `GetNextTargetRequired()` calls
- **Wallet & staking:**
  - Adopted `v29.3` BDB → SQLite `migratewallet` and `createfromdump` fixes (`#34156`, `#34123`, `#34215`, `#34226`, `#34370`), wallet double-block-disconnect crash fix (`#31757`), and input-size estimation fix (`#35228`), preserving BTree version `9`/`10` support for BDB `6.2.38` legacy wallets
  - Fixed a `v29.5` + Blackcoin BDB → SQLite P2PK address-book transfer bug in `CWallet::ApplyMigrationData()`, and replaced the `get_p2pk_dests` lambda with `CWallet::GetMigratedP2PKDests()` (`EXCLUSIVE_LOCKS_REQUIRED(cs_wallet)`) to resolve Clang `-Wthread-safety-precise` warnings
  - Added pre-add `MAX_MONEY` overflow guards and direct `GetFeeChecked()` error returns across `src/wallet/spend.cpp` (`recipients_sum`, `m_cost_of_change`, `change_spend_fee + 1`, `selection_target`, `fee_needed`, `fee_refund`, safe `Assume()`, checked `CalculateOutputValue()`) and `sendall` (`src/wallet/rpc/spend.cpp`)
- **RPC, tools & Qt:**
  - Added `getdescriptoractivity` RPC, `target`/`nBits`/`next` fields in mining/chain/block RPCs and REST (with `getblock`/`getblockheader` tip target fix `#33446`), restored `blackmore-cli` help branding in `src/rpc/blockchain.cpp`, removed stale BIP-94 timewarp / `replaceable` help text from `getblocktemplate`/`send`/`sendall`, and removed the unwired `bip94` `-test=<option>` entry from `src/common/args.cpp`
  - Ported `contrib/utxo-tools/utxo_to_sqlite.py` to Blackcoin network magics, 2-bit `Coin` flags + `VARINT(nTime)`, and `TxOutSer` MuHash layout; removed `[testnet4]` and `[signet]` sections from `contrib/devtools/gen-blackmore-conf.sh`
  - Removed the UPnP checkbox from Qt (keeping `-natpmp`) and aligned `OptionTests::reserveBalance()` `FormatMoney` expectations
- **Tests & CI:**
  - Added 9-job CI workflow (`.github/workflows/ci-tests.yml` + `ci/blackcoin/run-tests.sh`): `lint` (incl. Blackcoin-compatible `test/lint/` checks), `no-wallet`, `gui` (`test_blackmore-qt`), `native-sqlite`, `depends-bdb62`, `macos-native` (`macos-15` arm64 SQLite + Cocoa `test_blackmore-qt` + `security-check.py` + install check), `fuzz-asan-ubsan`, `asan-ubsan` (`integer,float-divide-by-zero`, `-ftrivial-auto-var-init=pattern`, `ARENA_DEBUG`, `DEBUG_LOCKORDER`, `timeout-minutes: 60`), and scheduled/manual `tsan` (`timeout-minutes: 120`, host `vm.mmap_rnd_bits=28` without `seccomp=unconfined`/`setarch -R`, running all **30** SQLite functional tests; initial 8-test run green in `20m36s`) — running **32** core / **34** BDB unit suites, **30** SQLite / **37** BDB functional tests, and **17** fuzz targets
  - Migrated `.github/workflows/build_push_docker_images.yml` to CMake across all 7 release platforms (`cmake --install --strip`, pinned self-healing Xcode `15.0-15A240d` SDK SHA-256) with GHCR/Docker Hub publishing and draft-release / missing-tag handling for rolling pre-releases
  - Ported and enabled Blackcoin-native test suites (`amount_tests`, `bip324_tests`, `bloom_tests`, `blockencodings_tests`, `blockmanager_tests`, `coins_tests`, `coinselector_tests` aligned to `GetMinFee()`, `compress_tests` escape + `e = 9` bounds, `minfee_tests`, `peerman_tests`, `pos_tests` Taproot coinstake gate, `script_tests` with regenerated `v1` `nTime` `script_build` vectors in `script_tests.json`, `versionbits_tests` Protocol V2 MTP, `wallet_tests` sentinel-separation checks, `feature_nulldummy.py` Protocol V3 `NULLDUMMY` gate, `feature_taproot_activation.py`, `feature_utxo_set_hash.py`, `p2p_addr_relay.py`, `rpc_createmultisig.py`, `rpc_getdescriptoractivity.py`, `rpc_net.py`, `rpc_signrawtransactionwithkey.py`, `tool_utxo_to_sqlite.py` incl. escaped dump check, `p2p_feefilter.py`, `wallet_create_tx.py`, `wallet_listreceivedby.py`, `wallet_sendmany.py`, `wallet_signrawtransactionwithwallet.py`, `rpc_psbt.py` incl. `joinpsbts()` v1 `nTime` checks, `mining_basic.py` Taproot GBT rule assertion), switched 6 test/fuzz mining loops from `GetHash()` to `GetPoWHash()`, fixed the `blackmore-util` FORTIFY exemption in `contrib/devtools/security-check.py`, and fixed fuzz targets (`block` null-pointer `g_setup` init, `pow` `uint32_t` timestamp bound, `integer` `AmountCompression` fuzzing, `fee_rate` overflow guard, `coins_view` mock time, and `p2p_headers_presync` Blackcoin mainnet target bounds)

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
