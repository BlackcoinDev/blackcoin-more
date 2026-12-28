Blackcoin More version 29.5.0 is now available from:

  <https://blackcoinmore.org/>

This release merges Bitcoin Core v29.5 into Blackcoin More, migrating the build
system from Autotools to CMake (C++20) while preserving Blackcoin Proof-of-Stake
consensus rules, staking wallet functionality, BDB 6.2 legacy wallet support,
and protocol fee policies.

Please report bugs using the issue tracker at GitHub:

  <https://github.com/CoinBlack/blackcoin-more/issues>

How to Upgrade
==============

If you are running an older version, shut it down. Wait until it has completely
shut down (which might take a few minutes in some cases), then run the
installer (on Windows) or just copy over `/Applications/Blackmore-Qt` (on macOS)
or `blackmored`/`blackmore-qt` (on Linux).

Notable changes
===============

### Build System
- Autotools (`./autogen.sh`, `./configure`, `make`) has been removed and
  replaced by CMake (`>= 3.22`) with C++20.
- `WITH_BDB` defaults to `ON` targeting Berkeley DB `6.2.38` for portable legacy
  wallet compatibility and migration.

### P2P and Network Changes
- UPnP (`libminiupnpc`) and `libnatpmp` have been replaced by built-in
  PCP/NAT-PMP port mapping (`-natpmp`). `-upnp` now warns and maps to `-natpmp`.
- Setting `-port=X` without `-bind=...=onion` derives the Tor onion listen
  port as `X + 3` (avoiding collision with Blackcoin's RPC port `X + 1`).
- Peers from DNS seeds now attempt BIP324 v2transport first with automatic v1
  fallback.

### Updated RPCs
- `dumptxoutset` now requires a `type` parameter (e.g., `"latest"`).
- `getmininginfo`, `getblockchaininfo`, `getchainstates`, `getblock`, and
  `getblockheader` expose `target`, `nBits`, and `next` fields.
- New `getdescriptoractivity` RPC.
- Default `-rpcthreads` increased from `4` to `16` and `-rpcworkqueue` from `16` to `64`.

### Logging & Storage
- Disk log messages are rate-limited to `1 MiB/hr` per source location (`[*]` prefix).
- LevelDB seek compaction disabled and periodic chainstate compaction added.
