# Blackcoin Transaction `nTime` Default Constructor Bug

**Date:** 2026-12-28 (fixed in `a78abf542a`, 2026-12-29; **v29.5.0 audit:** refreshed 2027-01-02 against `v29.x-dev` `ddace50e82`)
**Relevant files:** `src/primitives/transaction.cpp`, `src/primitives/transaction.h`, `src/test/fuzz/`, `src/wallet/`, `src/rpc/rawtransaction_util.cpp`

## Summary

Bitcoin has no transaction timestamp. Blackcoin inherited Peercoin's v1 transaction `nTime` field for historical consensus compatibility, and v2+ transactions omit `nTime` from serialization.

The historical problem was that `CMutableTransaction::CMutableTransaction()` initialized `nTime` from wall-clock time even though `CTransaction::CURRENT_VERSION` is `2`:

```cpp
// Historical pre-fix form (v29.x-dev before a78abf542a; v28.4.2, v26.2.2)
CMutableTransaction::CMutableTransaction()
    : version(CTransaction::CURRENT_VERSION), nTime(GetAdjustedTimeSeconds()), nLockTime(0) {}

// Current v29.5.0 form (src/primitives/transaction.cpp:67)
CMutableTransaction::CMutableTransaction()
    : version(CTransaction::CURRENT_VERSION), nTime(0), nLockTime(0) {}
```

In `v13.2.3`, the equivalent constructor uses the older `GetAdjustedTime()` helper:

```cpp
// blackcoin-more-132/src/primitives/transaction.cpp:65
CMutableTransaction::CMutableTransaction()
    : nVersion(CTransaction::CURRENT_VERSION), nTime(GetAdjustedTime()), nLockTime(0) {}
```

Before `a78abf542a`, a newly constructed v2 transaction was:

```text
in memory:      version = 2, nTime = current wall-clock time
after wire I/O: version = 2, nTime = 0
```

because `SerializeTransaction()` omits `nTime` for legacy versions and `UnserializeTransaction()` sets `nTime = 0` for v2+. The exact check is signed: `tx.nVersion < 2` (`int32_t`) in `v13.2.3`/`v26.2.2`, and `static_cast<int32_t>(tx.version) < 2` in `v28.4.2`/`v29.x-dev` (preserving the legacy int32 wire format for high-bit versions).

## Why this is a bug / latent hazard

- A default-constructed v2 transaction violates the intended invariant that v2+ transactions have `nTime == 0`.
- It introduces a wall-clock read into a primitive constructor, making transaction construction non-deterministic for tests and fuzzing.
- It was the original root cause behind audit finding **F-04**: v2 in-memory `tx.nTime != 0` could corrupt local `Coin.nTime` and PoS kernel hashing.
- Existing mitigations in `AddCoins()` and `CCoinsViewMemPool` / package mempool paths normalize v2+ coin times to zero, while `CheckBlock()` only guards the v1 `bad-tx-time` check by version (`src/validation.cpp:3995`). Those prevent the known consensus divergence, but the constructor remains a latent hazard for any new code that reads `tx.nTime` without checking `tx.version`.

## History

- Commit `049c6f556e` ("Future hard fork deployment: remove transaction timestamp, increase transaction fees", 2022-04-29) changed **both** default constructors from `nTime(0)` to wall-clock time:
  - `CMutableTransaction::CMutableTransaction()` → `nTime(GetAdjustedTime())`
  - `CTransaction::CTransaction()` → `nTime(GetAdjustedTime())` (in the legacy Core 0.13 code)
  At that point `CURRENT_VERSION` was still `1`, where `nTime` is serialized and meaningful. The parent of `049c6f556e` verifies `CURRENT_VERSION=1` and `nTime(0)`.
- The change to default transaction version `2` happened later on 2024-04-27:
  - `92b970d147` (*policy: Make V2 transactions default*) for the `v26.2+` / `v28.4` line (`CURRENT_VERSION` 1 → 2).
  - `0321e66b08` (*backports: Make V2 transactions default*) for the `v13.2.3` line (`CURRENT_VERSION` 1 → 2).
  Since then, default-constructed v2 transactions have a wall-clock `nTime` that is never serialized.
- `blackcoin-more-132` at `v13.2.3` has the same behavior using the older `GetAdjustedTime()` API: `src/primitives/transaction.cpp:65` for `CMutableTransaction()` and line 83 for `CTransaction()`. Note that `v13.2.0`–`v13.2.2` still had `CURRENT_VERSION=1`; the wall-clock `nTime` was serialized there, so the v2 mismatch started at `v13.2.3` with `0321e66b08`. Its Bitcoin Core 0.13.2 base has no `src/test/fuzz` framework or `CheckGlobals` wall-clock detector, so the issue was never surfaced by fuzzing.
- Upstream Bitcoin Core has no `nTime` field at all, so there is no analogous default-constructor time read.

## Affected versions cross-check

| Version | `CMutableTransaction()` default ctor | Default `CTransaction()` ctor | `CURRENT_VERSION` | Serialization check |
|---|---|---|---|---|
| `v13.2.3` (`blackcoin-more-132`) | `transaction.cpp:65`, `nTime(GetAdjustedTime())` | **Yes** — `transaction.cpp:83`, `nTime(GetAdjustedTime())` | `2` (`transaction.h:251`) | `tx.nVersion < 2` (`int32_t`) |
| `v26.2.2` (`blackcoin-more-262`) | `transaction.cpp:68`, `nTime(GetAdjustedTimeSeconds())` | No | `2` (`transaction.h:318`) | `tx.nVersion < 2` (`int32_t`) |
| `v28.4.2` (`blackcoin-more-284`) | `transaction.cpp:68`, `nTime(GetAdjustedTimeSeconds())` | No | `2` (`transaction.h:319`) | `static_cast<int32_t>(tx.version) < 2` |
| `v29.x-dev` / `v29.5.0` (this tree — **fixed** in `a78abf542a`) | `transaction.cpp:67`, `nTime(0)` _(was `:68`, `GetAdjustedTimeSeconds()`)_ | No | `2` (`transaction.h:328`) | `static_cast<int32_t>(tx.version) < 2` |

### What is `CTransaction::CTransaction()` in `v13.2.3`?

In the old Bitcoin Core 0.13-era design (`blackcoin-more-132`), `CTransaction` exposed a public **default constructor** at `src/primitives/transaction.cpp:83`:

```cpp
CTransaction::CTransaction()
    : nVersion(CTransaction::CURRENT_VERSION), nTime(GetAdjustedTime()),
      vin(), vout(), nLockTime(0) { }
```

It creates an empty transaction with the default version and initializes `nTime` from wall-clock time. That constructor existed because `CTransaction` in that era was populated by assignment/deserialization (e.g. a default-constructed object followed by `operator=` from a parsed transaction or `CMutableTransaction`). The assignment operator at line 89 copies `nTime` and copies `tx.hash` directly (it does not call `UpdateHash()`).

By `v26.2.2`, `v28.4.2`, and `v29.x-dev`, `CTransaction` has no default constructor: it is immutable with a precomputed hash and is constructed only from `CMutableTransaction` (see `src/primitives/transaction.cpp:96-97` in `v29.x-dev`). In those versions, `CMutableTransaction()` is the only default-constructed transaction path affected. If the root fix is ever backported to `v13.2.3`, both `CMutableTransaction()` and the default `CTransaction()` constructor must be updated.

### Is the older tree safer?

**No. `v13.2.3` is more exposed, not safer.**

| Factor | `v13.2.3` | `v26.2.2` / `v28.4.2` / `v29.x-dev` |
|---|---|---|
| Default wall-clock constructors | **Two**: `CMutableTransaction()` + `CTransaction()` | One: `CMutableTransaction()` |
| v2+ coin-time normalization | **Missing** — `CCoins::FromTx()` (`coins.h:98-106`, called at `main.cpp:1969`) copies `tx.nTime` directly | Present — `AddCoins()` (`src/coins.cpp`) and `CCoinsViewMemPool` (`src/txmempool.cpp`) force `0` for v2+ (`nVersion >= 2` in `v26.2.2`; `static_cast<int32_t>(version) >= 2` in `v28.4.2`/`v29.x-dev`) |
| v1 timestamp checks gated by version | **Missing in `CheckBlock()`** (`main.cpp:3595`: `block.GetBlockTime() < (int64_t)tx.nTime`, so a local v2 tx with wall-clock `nTime > block.GetBlockTime()` can fail `bad-tx-time`; `main.cpp:1230-1232,2003-2005` already fall back to `GetAdjustedTime()` when `nTime == 0 && nVersion >= 2`) | Present in `CheckBlock()` (gated on `IsProtocolV3_2` and version `< 2`: `tx->nVersion < 2` in `v26.2.2:3835`, `static_cast<int32_t>(tx->version) < 2` in `v28.4.2`/`v29.x-dev`) and miner paths |
| Fuzz `CheckGlobals` time detector | Absent (no fuzzing framework) | Present |
| Consensus impact | Nonzero local v2 `nTime` can flow into `CCoins.nTime` and PoS/input checks | Defense-in-depth prevents the known local/peer divergence; latent constructor bug remains |

The bug appeared in two stages:

1. `049c6f556e` (2022) added wall-clock `nTime` defaults while `CURRENT_VERSION=1`; `nTime` was still serialized, so it was meaningful.
2. `0321e66b08` / `92b970d147` (2024-04-27) changed the default to `v2`; now the wall-clock value is no longer serialized. `v13.2.3` received that change **without** the newer F-04 normalization defenses.

## Fuzzing symptom / workaround

`CheckGlobalsImpl` (in `src/test/fuzz/util/check_globals.cpp`) resets mock time to `0` before every fuzz input and aborts if the target accesses system time. Before the root fix, `CMutableTransaction()` called `GetAdjustedTimeSeconds()`, so targets that default-constructed or deserialized into a default-constructed transaction aborted unless they set mock time first.

Workaround previously applied in affected fuzz targets (now removed everywhere except `coins_view.cpp:49`, which still calls `Consensus::CheckTxInputs()`; line 48 is the explanatory comment):

```cpp
FUZZ_TARGET(...)
{
    SeedRandomStateForTest(SeedRand::ZEROS);
    SetMockTime(1610000000);
    ...
}
```

Important details:

- `SetMockTime()` must be called **inside each `FUZZ_TARGET` body**, not only once in an `initialize_*()` function, because `CheckGlobals` resets mock time before every input.
- Files with multiple `FUZZ_TARGET`s need the call in every target that constructs transactions. For example, `src/test/fuzz/script_interpreter.cpp` has both `script_interpreter` and `sighash_cache`; `sighash_cache` calls `ConsumeTransaction()`, which constructs a `CMutableTransaction`, so it needs the same handling.
- A fixed value such as `1610000000` is sufficient for targets that only need deterministic construction. Targets that intentionally fuzz time-dependent behavior should continue using `SetMockTime(ConsumeTime(...))`.
- This `SetMockTime` change is a **workaround for the symptom**, not the root fix.

## Is changing the default constructor a consensus change?

No — provided all v1 creation paths are updated explicitly.

The consensus rules remain unchanged:

- v1 transactions still serialize and validate `nTime`;
- v2+ transactions still omit `nTime` on the wire and deserialize with `nTime == 0`;
- `CheckTxInputs()`, `CheckBlock()`, mempool checks, and `ConnectBlock()` rules are untouched;
- historical chain validation and reorg/IBD behavior are untouched.

The constructor is not part of consensus; it only affects locally constructed in-memory transactions. For any transaction received from the network or read from historical blocks, validation behaves identically.

However, this is **not a purely cosmetic cleanup**:

- For v1 transactions, `nTime` is consensus-relevant and serialized. If a v1 creation path relied on the constructor's wall-clock value, it must explicitly set `nTime`; otherwise it would produce a different v1 transaction, possibly with `nTime == 0`.
- In-memory consumers must be audited so that no v2 path depends on the default constructor's nonzero `nTime` before serialization. In particular, PoS coinstakes use transient `nTime` for block time construction and must continue setting it explicitly.
- Existing F-04 mitigations in `AddCoins()`, mempool coin views, and `CheckBlock()` must remain in place.

## Proposed root fix

### 1. Default `CMutableTransaction` timestamps to zero

```cpp
// src/primitives/transaction.cpp
CMutableTransaction::CMutableTransaction()
    : version(CTransaction::CURRENT_VERSION), nTime(0), nLockTime(0) {}
```

This aligns the default v2 in-memory representation with the v2 wire representation and removes the wall-clock read from the constructor.

### 2. Explicitly initialize time for created v1 transactions

Audit and update every transaction creation path that can produce version < 2. The main known paths are:

- `CreateTransactionInternal()` in `src/wallet/spend.cpp`, after resolving `-txversion` / `coin_control.m_version`:

  ```cpp
  if (static_cast<int32_t>(txNew.version) < 2) {
      txNew.nTime = GetAdjustedTimeSeconds();
  }
  ```

- `ConstructTransaction()` in `src/rpc/rawtransaction_util.cpp`, after setting `rawTx.version` from `-txversion`.
- `src/bitcoin-tx.cpp` / offline raw-transaction creation paths that support `-txversion` or version mutation.
- Any other code that creates a transaction and can end up with `version < 2`.

Mining and staking paths already assign `nTime` explicitly where required (coinbase and coinstake constructors set `nTime` from the block context).

A helper can centralize the rule once the final version is known:

```cpp
// Example
void SetTransactionTimeForVersion(CMutableTransaction& tx, int64_t now)
{
    tx.nTime = static_cast<int32_t>(tx.version) < 2
        ? static_cast<uint32_t>(now)
        : 0;
}
```

### 3. Keep validation normalization defensive

Do not remove the existing F-04 defenses:

- `AddCoins()` stores `coin.nTime = 0` for v2+ transactions.
- `CCoinsViewMemPool::GetCoin()` / package mempool paths normalize v2+ coin times to zero.
- `CheckBlock()` applies v1 timestamp checks only when `static_cast<int32_t>(tx->version) < 2`.

Also search for any remaining direct `tx.nTime` reads and ensure they are version-gated or explicitly set in the relevant creation path.

### 4. Add tests

Recommended regression coverage:

- Default-constructed `CMutableTransaction` has `version == 2` and `nTime == 0`.
- v2 serialization/deserialization preserves `nTime == 0`.
- v1 creation paths with mocked time produce the expected nonzero `nTime` and serialize it.
- v1 transaction creation with `-txversion=1` / `coin_control.m_version=1` still produces a valid timestamped transaction.
- Fuzz targets no longer depend on the constructor's wall-clock read; keep `SetMockTime` only where other time-dependent code is exercised.

## Implementation audit notes

Verified against the current `v29.x-dev` tree:

- **PoW coinbase construction:** `src/node/miner.cpp:218-236` does not assign `coinbaseTx.nTime` on the PoW path (only the PoS branches assign it). With the default constructor changed to `nTime(0)`, v2 PoW coinbases will have `nTime == 0` in memory as intended.
- **`src/bitcoin-tx.cpp` (implemented):** `MutateTxVersion()` (`:212-233`), `MutateTx()` (`:711-723`), and `CommandLineRawTx()` (`:810-855`) track `std::optional<uint32_t> explicit_time`. An explicit `time=N` (including `0`) or decoded transaction timestamp is preserved regardless of argument order and across `1 → 2 → 1` version toggles; wall-clock time is filled only for a blank v1 transaction without an explicit time, and switching to v2 clears `tx.nTime = 0` without discarding `explicit_time`.
- **Wallet coinstake `nTime` recovery (verified safe):** `src/wallet/wallet.cpp:1143-1147` (assignment on `1145`) and `:1268-1274` (assignment on `1271`) explicitly repopulate `nTime` for v2 coinstakes loaded from disk/wallet threads. Both are gated by `IsCoinStake() && nTime == 0 && version == 2` and only affect wallet-local `CWalletTx` in-memory state (coinstakes are block-only and are not accepted as loose mempool transactions). `AddCoins()` and `CCoinsViewMemPool` still clamp `coin_time = 0` for v2+, so these assignments do not reintroduce the F-04 consensus-path divergence. Minor note: the checks use `version == 2` rather than `static_cast<int32_t>(version) >= 2`, harmless while `TX_MAX_STANDARD_VERSION == 2`.
- **No default `CTransaction()` constructor in v26.2.2/v28.4.2/v29.5:** `src/primitives/transaction.cpp:96-97` in `v29.x-dev` (and the equivalent only-converting constructors in `v26.2.2`/`v28.4.2`) defines `CTransaction` only from `CMutableTransaction`; unlike `v13.2.3` (`blackcoin-more-132`, line 83), there is no default `CTransaction()` to update in the newer trees.
- **Genesis block:** `src/kernel/chainparams.cpp:60-61` already sets `txNew.nTime = nTime` explicitly for the v1 genesis transaction.
- **Existing F-04 defenses verified:**
  - `AddCoins()` (`src/coins.cpp`): stores `coin_time = 0` for version >= 2.
  - `CCoinsViewMemPool::GetCoin()` / package mempool paths (`src/txmempool.cpp`): normalize v2+ coin times to 0.
  - `CheckBlock()` (`src/validation.cpp`): v1 timestamp check gated on `static_cast<int32_t>(tx->version) < 2`.
  - `GetMaxTransactionTime()` and `TestPackageTransactions()` (`src/node/miner.cpp`): v1-only handling.
  - `PreChecks()` and `CheckTxInputs()` already fall back correctly when a v2 transaction has `nTime == 0`.
- **Fuzz workaround status:** Previously applied across 6 target-level calls in 5 fuzz files (`2c2552709f` added `transaction`; `a723da1a30` added the other 5). After applying the `CMutableTransaction()` `nTime(0)` fix, 5 calls (4 files) were removed; only `src/test/fuzz/coins_view.cpp:49` retains `SetMockTime(1610000000)` (line 48 is the explanatory comment) because `Consensus::CheckTxInputs()` falls back to `GetAdjustedTimeSeconds()` when `nTime == 0` for v2 transactions.

## Workaround inventory

### Status after the `CMutableTransaction()` `nTime(0)` fix

| File                                       | Fuzz target(s)                        | Original commit | Current status |
| ------------------------------------------ | ------------------------------------- | --------------- | -------------- |
| `src/test/fuzz/transaction.cpp`            | `transaction`                         | `2c2552709f`    | **Removed** (with unused `<util/time.h>`) |
| `src/test/fuzz/primitives_transaction.cpp` | `primitives_transaction`              | `a723da1a30`    | **Removed** (with unused `<util/time.h>`) |
| `src/test/fuzz/script_interpreter.cpp`     | `script_interpreter`, `sighash_cache` | `a723da1a30`    | **Removed** (2 calls + unused `<util/time.h>`) |
| `src/test/fuzz/psbt.cpp`                   | `psbt`                                | `a723da1a30`    | **Removed** (with unused `<util/time.h>`) |
| `src/test/fuzz/coins_view.cpp`             | `coins_view`                          | `a723da1a30`    | **Kept** — `Consensus::CheckTxInputs()` fallback for v2 `nTime == 0` |

### Previously affected non-CI targets (6 targets)

None of these are in the 19-target CI `FUZZ_TARGETS` list (`ci/blackcoin/run-tests.sh:162-183`). With the root `CMutableTransaction()` `nTime(0)` fix applied, they no longer hit `CheckGlobalsImpl` from the default constructor itself (targets calling `CheckTxInputs()` or other clock APIs may still need mock time independently):

- `src/test/fuzz/decode_tx.cpp` — constructs `CMutableTransaction mtx` and `no_witness_mtx` directly.
- `src/test/fuzz/bloom_filter.cpp` — calls `ConsumeDeserializable<CMutableTransaction>()`, which default-constructs `T obj` before deserialization.
- `src/test/fuzz/script_sigcache.cpp` — calls `ConsumeDeserializable<CMutableTransaction>()` and has a `CMutableTransaction{}` fallback.
- `src/test/fuzz/script_sign.cpp` — deserializes `CMutableTransaction` and default-constructs `CMutableTransaction tx_to`.
- `src/test/fuzz/utxo_total_supply.cpp` — default-constructs `CMutableTransaction tx{}`.
- `src/test/fuzz/script_assets_test_minimizer.cpp` — hidden target; `TxFromHex()` default-constructs `CMutableTransaction tx`.

_(Unrelated pre-existing `SetMockTime(...)` calls in targets such as `process_message`, `p2p_handshake`, `tx_pool`, and `addrman` are not part of this count.)_

## Why not remove `nTime` entirely?

Removing `nTime` from Blackcoin transactions would be a consensus change:

- Historical v1 transactions and blocks contain serialized `nTime`.
- Consensus checks still inspect `nTime` for v1 transactions (`coin.nTime > nTimeTx`, block/tx time constraints).
- Replaying or validating historical chain data requires the existing v1 rules.

The correct model is:

- **v2+ transactions:** `nTime` is a non-serialized legacy field and defaults to `0` for ordinary constructed/serialized and deserialized network transactions. PoS block-template coinbase/coinstake objects intentionally retain a transient masked block time in memory (omitted on the wire for v2; see below).
- **v1 transactions:** `nTime` is serialized and must be explicitly populated at creation time.

## `-txversion=1` and mining/coinstake paths

`-txversion` is a wallet option (`src/wallet/init.cpp:69`) read by:

- `CreateTransactionInternal()` (`src/wallet/spend.cpp:1104`) after
  `coin_control.m_version` overrides, covering wallet spends and
  `FundTransaction()`.
- `ConstructTransaction()` (`src/rpc/rawtransaction_util.cpp:147`), covering
  `createrawtransaction`, `createpsbt`, `send`, `sendall`, and related
  raw-transaction RPC paths.

With the constructor fix, both paths call `SetLegacyTransactionTime()` only
when `static_cast<int32_t>(version) < 2`, so:

- `-txversion=1` creates v1 transactions with `nTime = GetAdjustedTimeSeconds()`
  at creation time.
- Default v2 transactions leave `nTime == 0` and do not read the clock in these
  paths.

v1 consequences:

- v1 is still standard: `IsStandardTx()` accepts versions `1` and `2`
  (`src/policy/policy.cpp:109`).
- `nTime` is serialized after the version field, is covered by the txid and
  legacy signature hashes, and adds 4 bytes to size/fee estimation.
- BIP68 relative locktimes are disabled for v1
  (`src/consensus/tx_verify.cpp:53`), and `OP_CHECKSEQUENCEVERIFY` fails for
  version `< 2` (`src/script/interpreter.cpp:1802`). Absolute `nLockTime`
  still works.
- v1 outputs retain `coin.nTime = tx.nTime` instead of normalizing it to zero
  (`src/coins.cpp:122-134` (coin_time at `:128`)), so later spends remain subject to the
  `coin.nTime > nTimeTx` check.
- `fundrawtransaction` takes the version from its supplied raw transaction;
  PSBT workflows preserve/merge PSBT versions instead of force-applying
  `-txversion`. `blackmore-tx` does not read `-txversion`.

### Coinstake and coinbase are not affected by `-txversion=1`

`src/node/miner.cpp` does not read `-txversion`:

- **Coinstake:** `BlockAssembler::CreateNewBlock()` default-constructs
  `txCoinStake`, so it remains version 2 (`CURRENT_VERSION`). Its in-memory
  `nTime` is explicitly set to the masked block time
  (`src/node/miner.cpp:247`) for kernel search and block construction, and
  `CreateCoinStake()` saves/restores it around signing
  (`src/wallet/staking.cpp:583,590`). For v2 it is omitted on the wire;
  validation falls back to the block timestamp.
- **Coinbase (PoW, including testnet/regtest):** the PoW coinbase is
  default-constructed and remains version 2. It does not assign `nTime`, so
  after the constructor fix it has `nTime == 0` in memory and on the wire.
  Testnet/regtest permit PoW blocks (`nLastPOWBlock = 0x7fffffff`) and
  use this same path for `generatetoaddress`.
- **Coinbase (PoS):** default-constructed version 2; the wallet PoS path
  propagates `txCoinStake.nTime` into both coinbase and block time
  (`src/node/miner.cpp:277-282`, assignment at `:281`; `:229-234` is the
  external template branch).
- **Genesis coinbase:** explicitly version 1 with `nTime = nTime` for every
  network, including testnet and regtest (`src/kernel/chainparams.cpp:39-87`).

Thus `-txversion=1` only selects v1 for wallet/raw-transaction construction; it
does not turn coinstake, PoW testnet/regtest coinbases, or PoS coinbases into v1
transactions.

## Action checklist — what has to be done

### A. Current tree (`v29.x-dev`) — committed in `a78abf542a`

- [x] **Fix the constructor** (`src/primitives/transaction.cpp:67`): defaulted `CMutableTransaction::CMutableTransaction()` to `nTime(0)` and dropped unused `<util/time.h>`.
- [x] **Add `SetLegacyTransactionTime()` helper** (`src/primitives/transaction.h:460-465`) using signed `static_cast<int32_t>(tx.version) < 2`.
- [x] **Set explicit time only behind `static_cast<int32_t>(version) < 2` guards:**
  - `CreateTransactionInternal()` (`src/wallet/spend.cpp:1115-1122`, covering `-txversion`, `coin_control.m_version`, and `FundTransaction()` at `:1592` (version assignment `:1602`))
  - `ConstructTransaction()` (`src/rpc/rawtransaction_util.cpp:148-150`, `-txversion`)
  - `joinpsbts()` (`src/rpc/rawtransaction.cpp:1722-1752,1786-1790` (copy at `:1789`), tracking `bool has_legacy_input` and preserving the max input v1 `nTime` including all-zero `0`, falling back to `GetAdjustedTimeSeconds()` only when `!has_legacy_input`, and copying `nTime` onto `shuffled_psbt.tx`)
  - `blackmore-tx` (`src/bitcoin-tx.cpp:212-233,711-723,810-855`) with `std::optional<uint32_t> explicit_time`
  - Existing explicit `coinbaseTx.nTime` / `txCoinStake.nTime` assignments in mining/staking kept unchanged.
- [x] **Keep F-04 defenses unchanged** (`AddCoins()`, `CCoinsViewMemPool`, version-gated `CheckBlock()`/`GetMaxTransactionTime()`/`TestPackageTransactions()`, `PreChecks()`/`CheckTxInputs()` fallback).
- [x] **Add regression tests:** `transaction_default_time` (`src/test/transaction_tests.cpp`), `create_tx_v1_sets_legacy_time_v2_stays_zero` (`src/wallet/test/spend_tests.cpp`), and `joinpsbts()` non-zero + all-zero v1 `nTime` preservation (`test/functional/rpc_psbt.py:694-729`). _(Automated harness for `ConstructTransaction(-txversion=1)` and `blackmore-tx` remains optional; `blackmore-tx` manual checks passed.)_
- [x] **Remove unnecessary fuzz mock-time workarounds:** dropped `SetMockTime(1610000000)` + unused `<util/time.h>` from `transaction`, `primitives_transaction`, `script_interpreter` (both targets), and `psbt`; kept in `coins_view.cpp:49` for `Consensus::CheckTxInputs()`.

### B. `v28.4.2` and `v26.2.2` — same fix, adapted to old field names

- Apply the same `CMutableTransaction()` `nTime(0)` change.
- Add explicit v1 creation-path times.
- Keep existing F-04 normalization.
- Note: `v26.2.2` uses `nVersion` / `CURRENT_VERSION`; serialize check is `tx.nVersion < 2`.

### C. `v13.2.3` — more work required

1. Fix **both** default constructors:
   - `CMutableTransaction::CMutableTransaction()` (`transaction.cpp:65`) → `nTime(0)`
   - `CTransaction::CTransaction()` (`transaction.cpp:83`) → `nTime(0)`
2. Audit/set explicit timestamps for v1 creation paths.
3. Add v2+ normalization where the old tree copies `tx.nTime` directly:
   - `CCoins::FromTx()` (`coins.h:98-106`): store `nTime = (tx.nVersion >= 2) ? 0 : tx.nTime`
   - Check `UpdateCoins` / undo paths for direct `nTime` copies.
4. Add regression tests for default constructors, v2 round-trip, and `CCoins::FromTx` normalization.
5. No fuzz `CheckGlobals` exists here; test with unit/functional checks instead.

### D. Post-fix verification (current tree)

- `a78abf542a` is committed (14 files); local `transaction_tests`, `v2_transaction_tests`, `spend_tests` (16/16) and `rpc_psbt.py --descriptors` passed.
- CI `fuzz-asan-ubsan` coverage remains governed by the 19-target `FUZZ_TARGETS` list (`ci/blackcoin/run-tests.sh:162-183`).

## Status

- The `CMutableTransaction()` `nTime(0)` root fix, guarded v1 creation paths (`wallet/spend.cpp`, `rpc/rawtransaction_util.cpp`, `joinpsbts()` `has_legacy_input`, `blackmore-tx` `explicit_time`), and regression tests (`transaction_tests`, `spend_tests`, `rpc_psbt.py`) are committed in `a78abf542a`.
- 5 of 6 `SetMockTime(1610000000)` fuzz workarounds were removed (`transaction`, `primitives_transaction`, `script_interpreter`/`sighash_cache`, `psbt`); only `coins_view.cpp:49` retains it for `Consensus::CheckTxInputs()` (which since `e81518f389` takes an explicit `const Consensus::Params&` in its 7-argument signature at `src/consensus/tx_verify.h:31`).
- Verified locally against the pre-audit build (`transaction_tests`, `v2_transaction_tests`, `spend_tests` 16/16; `rpc_psbt.py --descriptors` passed; `blackmore-tx` order-independence passed). The fix is committed; no further pending commit step.
