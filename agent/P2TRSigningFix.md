# P2TR Signing Fix — Missing `SCRIPT_VERIFY_TAPROOT`

**Branch:** `v29.x-dev` (`v29.5.0`; originally `v28.x-dev`/`v28.4.2` on `v28-SEGWIT`, backported to `26.x_bdev`/`v26.2.2` as `4da383d3f2`)
**Date:** 2026-06-26 _(reviewed & cross-verified against `v29.5.0`, `v28.4.3`, `v26.2.2`, and Bitcoin Core `29.5` on 2027-01-02)_
**Status:** ✅ **Shipped & live-verified** (`v28.4.2`+, `v28.4.3`, `v29.5.0`, and `v26.2.2`); mainnet Taproot is active since height `6,165,000` (`src/kernel/chainparams.cpp:197`)

---

## TL;DR (30-Second Overview)

- **Symptom:** Taproot (`P2TR`) sends and coinstakes were created with **empty witnesses**, triggering:
  ```text
  BUG! PLEASE REPORT THIS! CheckInputScripts failed against latest-block but not STANDARD flags
  ... non-mandatory-script-verify-flag (Witness program was passed an empty witness)
  ```
- **Root cause:** `SCRIPT_VERIFY_TAPROOT` was missing from `STANDARD_SCRIPT_VERIFY_FLAGS` in `src/policy/policy.h`. Without it, `VerifyScript()` treated P2TR as a no-op (`return true`), so the wallet's very first (non-Taproot) `ScriptPubKeyMan` falsely claimed signing succeeded and exited before ever reaching the real Taproot descriptor!
- **Fix:** Added `SCRIPT_VERIFY_TAPROOT` to `STANDARD_SCRIPT_VERIFY_FLAGS` (standard-only so pre-activation mainnet peers aren't banned) in `v28.4.2` and backported it to `v26.2.x` (`4da383d3f2`). Current `src/policy/policy.h:112-125` has it in standard flags only; `CHECKSEQUENCEVERIFY` and `WITNESS` are in `MANDATORY_SCRIPT_VERIFY_FLAGS` (`:98-104`).

---

## 1. Why Empty Witnesses Happened (Step-by-Step)

When signing an input, `src/script/sign.cpp:572` tests whether the script is already satisfied using `STANDARD_SCRIPT_VERIFY_FLAGS`:

```cpp
sigdata.complete = solved && VerifyScript(sigdata.scriptSig, fromPubKey, &sigdata.scriptWitness, STANDARD_SCRIPT_VERIFY_FLAGS, creator.Checker());
```

Inside `VerifyWitnessProgram()` (`src/script/interpreter.cpp:1959-1962`):

```cpp
} else if (witversion == 1 && program.size() == WITNESS_V1_TAPROOT_SIZE && !is_p2sh) {
    if (!(flags & SCRIPT_VERIFY_TAPROOT)) return set_success(serror);
    if (stack.size() == 0) return set_error(serror, SCRIPT_ERR_WITNESS_PROGRAM_WITNESS_EMPTY);
```

### The Bug Chain (Before Fix)

```text
1. Descriptor wallet loops through its 8 ScriptPubKeyMans (Taproot is #8)
2. ScriptPubKeyMan #1 has NO P2TR key -> leaves witness EMPTY
3. sign.cpp:572 runs VerifyScript(..., STANDARD_SCRIPT_VERIFY_FLAGS)
4. SCRIPT_VERIFY_TAPROOT is missing -> interpreter.cpp gateway returns TRUE (no-op!)
5. ScriptPubKeyMan #1 falsely reports "signing complete!" -> loop exits early
6. Real Taproot ScriptPubKeyMan #8 is NEVER called -> tx submitted with empty witness
7. Mempool PolicyScriptChecks passes (no TAPROOT flag) -> block script check FAILS -> "BUG! PLEASE REPORT THIS!"
```

**Why `P2WPKH` worked the whole time:** `SCRIPT_VERIFY_WITNESS` was already in `STANDARD_SCRIPT_VERIFY_FLAGS`, so `P2WPKH` empty witnesses were caught immediately at step 3. Only `P2TR` was affected.

---

## 2. The Fix & Why `TAPROOT` Remains Standard-Only (Not Mandatory)

In current `src/policy/policy.h:98-125`:

- **In `MANDATORY_SCRIPT_VERIFY_FLAGS` (`:98-104`):** `SCRIPT_VERIFY_CHECKSEQUENCEVERIFY` (BIP112) and `SCRIPT_VERIFY_WITNESS` (BIP141) — both active across all networks.
- **In `STANDARD_SCRIPT_VERIFY_FLAGS` only (`:112-125`):** `SCRIPT_VERIFY_TAPROOT` (BIP341/342), along with `SCRIPT_VERIFY_DISCOURAGE_OP_SUCCESS` and `SCRIPT_VERIFY_DISCOURAGE_UPGRADABLE_PUBKEYTYPE`.

### Why Not `MANDATORY`?

On **Mainnet**, Taproot activated at height `6,165,000` (checkpoint at `src/kernel/chainparams.cpp:197`; `defaultAssumeValid` at `:133`); Testnet at `2,865,000` (`:305`); Regtest is `ALWAYS_ACTIVE`. Block validation applies `SCRIPT_VERIFY_TAPROOT` through `GetBlockScriptFlags()`/deployment activation (`src/validation.cpp:2188-2190`), while Blackcoin's transaction-standardness policy still keeps `TAPROOT` out of `MANDATORY_SCRIPT_VERIFY_FLAGS`.

Current `CheckInputScripts()` (`src/validation.cpp:1938-2011`) does **not** re-run scripts with flags cleared; it classifies the failure directly (`:1996-2000`):

```cpp
if (flags & STANDARD_NOT_MANDATORY_VERIFY_FLAGS) {
    return state.Invalid(TxValidationResult::TX_NOT_STANDARD, ...);
} else {
    return state.Invalid(TxValidationResult::TX_CONSENSUS, ...);
}
```

Separately, `MemPoolAccept::PolicyScriptChecks()` now calls `SpendsNonAnchorWitnessProg(tx, m_view)` (`src/validation.cpp:1065-1072`, `#33105` committed as `be5aec04d3` on `v29.x-dev` / `9e81de7e3a` on `v28.x-dev`) to emit `TX_WITNESS_STRIPPED` without re-running `CheckInputScripts()`.

| Layer                       | Effect with `TAPROOT` in `STANDARD` only                                                 |
| --------------------------- | ---------------------------------------------------------------------------------------- |
| **Wallet signing**          | ✅ `sign.cpp:572` enforces Taproot — real Schnorr witnesses are always created           |
| **Mempool policy**          | ✅ Rejects empty-witness / invalid-Schnorr P2TR txs (`TX_NOT_STANDARD`)                  |
| **P2P DoS / Banning**       | ✅ Peers sending pre-activation invalid P2TR are **NOT banned**                          |
| **Post-activation upgrade** | Mainnet is now past `6,165,000`; promoting `SCRIPT_VERIFY_TAPROOT` to `MANDATORY` remains a possible future policy tightening |

---

## 3. Flag Parity: `v29.5.0` vs. `v26.2.2` vs. Bitcoin Core `29.5`

Verified against current `src/policy/policy.h:98-125`; the `v26.2.2` column is historical and Bitcoin Core `29.5` is the current upstream comparison baseline (upstream policy also uses `MAX_OP_RETURN_RELAY` 83, `TX_MAX_STANDARD_VERSION` 3, and TAPROOT mandatory; Blackcoin retains `MAX_OP_RETURN_RELAY` 223 and `TX_MAX_STANDARD_VERSION` 2):

| Script Flag                         | `v29.5.0` (`policy.h:98-125`) | `v26.2.2` (`policy.h:89-116`, historical) | Bitcoin Core `29.5` | Notes                                 |
| ----------------------------------- | ----------------------------- | ----------------------------------------- | ------------------- | ------------------------------------- |
| `SCRIPT_VERIFY_DERKEY`              | ❌ Removed (`f9cbaf030e`)     | ❌ Removed (`f3984f08dc`)                 | ❌ Does not exist    | Dead flag cleaned up Dec 2026         |
| `SCRIPT_VERIFY_LOW_S`               | **MANDATORY**                 | **MANDATORY**                             | STANDARD            | Blackcoin bans high-S txs             |
| `SCRIPT_VERIFY_CHECKSEQUENCEVERIFY` | **MANDATORY**                 | **MANDATORY**                             | **MANDATORY**       | Active on all networks                |
| `SCRIPT_VERIFY_WITNESS`             | **MANDATORY**                 | **MANDATORY**                             | **MANDATORY**       | Active on all networks                |
| `SCRIPT_VERIFY_TAPROOT`             | **STANDARD**                  | **STANDARD** (`4da383d3f2`)               | **MANDATORY**       | Standard-only policy in Blackcoin    |
| `SCRIPT_VERIFY_DISCOURAGE_OP_SUCCESS` | **STANDARD**                | —                                         | **STANDARD**        | Added upstream, carried in Blackcoin  |
| `SCRIPT_VERIFY_DISCOURAGE_UPGRADABLE_PUBKEYTYPE` | **STANDARD**      | —                                         | **STANDARD**        | Added upstream, carried in Blackcoin  |

---

## 4. Verification Results (Regtest)

### Initial Fix Verification (June 25, 2026 — `v28.4.0`)

- **P2TR regular send (`efc91de8da...`, `H=1087`):** 64-byte Schnorr key-path witness accepted in mempool with zero `"BUG!"` error.
- **P2WPKH staking (`f102b54d...`, `H=1088`):** 2-item `[DER sig + 01, compressed pubkey]` coinstake witness connected cleanly (`state=Valid`).
- **P2TR staking (`aaffff37...`, `H=1186`, 12 confirmations):** 65-byte Schnorr (`SIGHASH_ALL`) coinstake witness, `OP_RETURN` SignKey carrier + timestamp in `vout[1]`, split `5000.75 BLK` P2TR outputs in `vout[2]` & `vout[3]`, ECDSA block signature `vchBlockSig`.

### Post-Audit Live Parity Re-Verification (December 9, 2026 — `v28.4.2` & `v26.2.1`)

- **Empty-witness & invalid 64B Schnorr P2TR spends (`TestBlockValidity.md` Test 2B):** Both `v28.4.2` (`192.168.0.207`) and `v26.2.1` (`192.168.0.208`) rejected identically in `testmempoolaccept` (`non-mandatory-script-verify-flag`) with zero `"BUG! PLEASE REPORT THIS!"` error.
- **Real P2TR PoS block with BIP-340 Schnorr witness (`TestOlderCommits.md` Test A4):** Accepted on `v28.4.2`, synced cleanly to `v26.2.1`, and `CheckProofOfStake()` (`src/pos.cpp:130-194`; script flags `:169-187`, commit `902a3372f2`) rejected corrupted P2TR witnesses on both versions (`stake-verify-signature-failed`).

_(Related later staking fixes: bidirectional same-key `P2PK`↔`P2PKH` combining via `combineAlt` in `f8b2f45064`, `nTimeSmart` guard at `staking.cpp:503`, and `v2+` `coin.nTime = 0` normalization in `55768746c0` — see [P2PKMigration.md](P2PKMigration.md).)_

---

## 5. `libsecp256k1` Build Configuration Reference

The `v29.5` CMake migration removed `configure.ac`; settings now live in `src/CMakeLists.txt:27-39` (overriding `src/secp256k1/CMakeLists.txt:59-64` defaults):

```cmake
set(SECP256K1_DISABLE_SHARED ON CACHE BOOL "" FORCE)
set(SECP256K1_ENABLE_MODULE_ECDH OFF CACHE BOOL "" FORCE)
set(SECP256K1_ENABLE_MODULE_RECOVERY ON CACHE BOOL "" FORCE)
set(SECP256K1_ENABLE_MODULE_MUSIG OFF CACHE BOOL "" FORCE)
set(SECP256K1_BUILD_BENCHMARK OFF CACHE BOOL "" FORCE)
set(SECP256K1_BUILD_TESTS ${BUILD_TESTS} CACHE BOOL "" FORCE)
```

| Module       | Enabled | Used By Blackcoin                                                                                                                                                                  |
| ------------ | ------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `recovery`   | ✅ Yes  | `CKey::SignCompact()` / `CPubKey::RecoverCompact()` (`signmessagewithprivkey` / `verifymessage`; historical P2PKH block-signing option in [P2PKMigration.md](P2PKMigration.md) §8) |
| `extrakeys`  | ✅ Yes  | X-only pubkeys (required by `schnorrsig`)                                                                                                                                          |
| `schnorrsig` | ✅ Yes  | BIP340 Schnorr signing & verification (`CKey::SignSchnorr`, P2TR sends & staking)                                                                                                  |
| `ellswift`   | ✅ Yes  | BIP324 P2P v2 encrypted transport (`ComputeBIP324ECDHSecret()` at `src/key.cpp:327` calls `secp256k1_ellswift_xdh()`, self-contained)                                              |
| `ecdh`       | ❌ No   | Disabled in `src/CMakeLists.txt:29` (upstream default ON at `src/secp256k1/CMakeLists.txt:59`) — `secp256k1_ecdh()` is unused; disabling shrinks binary & attack surface             |
| `musig`      | ❌ No   | Disabled in `src/CMakeLists.txt:31` (upstream default ON at `src/secp256k1/CMakeLists.txt:63`); not used by Blackcoin                                                                                    |

---

## Appendix: Source Code References

- `src/policy/policy.h:98-125` — `MANDATORY_SCRIPT_VERIFY_FLAGS` & `STANDARD_SCRIPT_VERIFY_FLAGS`
- `src/script/sign.cpp:572` — wallet signing completeness check (`VerifyScript` with `STANDARD_SCRIPT_VERIFY_FLAGS`)
- `src/script/interpreter.cpp:1959-1962` — `VerifyWitnessProgram()` Taproot `SCRIPT_VERIFY_TAPROOT` gate and empty-stack check
- `src/validation.cpp:1938-2011` (`:1996-2000`) — `CheckInputScripts()` direct `TX_NOT_STANDARD`/`TX_CONSENSUS` classification (old retry logic removed)
- `src/validation.cpp:1065-1072` — `PolicyScriptChecks()` `#33105` `SpendsNonAnchorWitnessProg()` check (`TX_WITNESS_STRIPPED`; committed `be5aec04d3` / `9e81de7e3a`)
- `src/pos.cpp:130-194` (`:169-187`) — `CheckProofOfStake()` deployment-gated `P2SH | WITNESS | TAPROOT` verification
- `src/CMakeLists.txt:27-39`, `src/secp256k1/CMakeLists.txt:59-64`, `src/key.cpp:327`, `src/bip324.cpp:41` — `libsecp256k1` module configuration
