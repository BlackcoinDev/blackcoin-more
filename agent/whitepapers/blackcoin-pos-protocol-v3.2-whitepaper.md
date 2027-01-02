# Blackcoin's Proof-of-Stake Protocol v3.2

**BlackcoinDev, Lateminer**\
(`dev@blackcoin.dev`, `lateminer@protonmail.com`)\
<https://blackcoinmore.org> · <https://blackcoin.org>\
*December 2026*

---

## Abstract

Blackcoin's Proof-of-Stake (PoS) protocol went through three major revisions before v3.2: PoS v2.0 removed coin-age weighting and moved block hashing to SHA-256d [2]; PoS v3.0 introduced the fixed block subsidy, a 256-bit stake modifier, and the option to carry the block-signing public key in an `OP_RETURN` output [3]; and PoS v3.1 removed the serialized `nTime` field from `v2+` transactions to match Bitcoin's wire format [4].

This paper specifies **Proof-of-Stake Protocol v3.2**, active on mainnet since block `6,131,097` (`2026-11-30 13:00:32 UTC`). Its consensus changes are: (i) single-counted transaction fees plus an independent block-level conservation check, (ii) deterministic block-time evaluation for `v2+` transactions, and (iii) rejection of unactivated witness versions (`v > 1`). The paper also describes the non-consensus `OP_RETURN` SignKey wallet construction used to stake native SegWit and Taproot outputs, and states the security properties and residual assumptions of the resulting protocol.

---

## 1. Introduction

Proof-of-Stake Protocol v3.2 is the current Blackcoin mainnet PoS protocol, built on the Bitcoin transaction and script model [1]. **v29.5.0 audit (2027-01-02):** consensus constants/predicates and wallet/validation references re-verified against `v29.x-dev` `ddace50e82` (mainnet Taproot active at `6,165,000`, `src/kernel/chainparams.cpp:197`). Its consensus changes cover block value accounting, transaction-time evaluation, and witness-version handling. The kernel, stake-modifier, and block-signing rules from earlier versions remain in force.

| Milestone | Activation (UTC)¹ | Trigger | Mainnet Block² | Primary Contribution |
| :--- | :--- | :--- | ---: | :--- |
| **Genesis (PoS v1)** | `2014-02-24 06:00:00` | genesis | `0` | Original Peercoin-derived coin-age PoS; hybrid Scrypt PoW/PoS through block `10,000`, pure PoS thereafter |
| **PoS v2.0** | `2014-08-03 08:13:45` | time | `319,001` | Removed coin-age weight; `16s` timestamp slots; `+15s` future drift; `64s` spacing; SHA-256d block hashing |
| **PoS v3.0** | `2015-10-05 07:00:00` | time | `872,456` | Fixed `1.5 BLK` subsidy; 256-bit per-block stake modifier; `OP_RETURN <pubkey>` signing-key option; CLTV (`BIP65`) and `NULLDUMMY` (`BIP147`) |
| **PoS v3.1** | `2024-04-24 06:00:00` | time | `4,908,715` | Removed `nTime` from `v2+` transactions; minimum-fee and maturity validation updates |
| **CSV (BIP68/112/113)** | `2024-04-24 06:01:20` | height | `4,908,715` | Relative sequence locks and median-time-past lock-time cutoff |
| **SegWit v0 (BIP141/143)** | `2026-03-21 19:38:24` | height | `5,805,000` | Witness v0 (`blk1q...`), witness commitments, and witness script rules (BIP147 `NULLDUMMY` is enabled under Protocol v3, `src/validation.cpp:2227-2230`, not at SegWit activation) |
| **PoS v3.2** | `2026-11-30 13:00:00` | time | `6,131,097` | Single-counted fees; block-level conservation check; deterministic `v2+` time rules; witness `v > 1` gating |
| **Taproot (BIP340–342)** | `2026-12-26 22:23:44` | BIP9 (bit `2`) | `6,165,000` | Schnorr signatures and Taproot v1 (`blk1p...`) |

*Table 1. Protocol upgrades and deployments on mainnet.*

1. For time-triggered rows, the consensus threshold (`nTime > threshold`). For height- and BIP9-triggered rows, the timestamp of the activation block. **Chain-data note:** non-consensus first-block hashes/timestamps, checkpoint `6,132,000`, and measured `67.21s` spacing are chain-data observations not independently verifiable from source alone; source confirms the activation constants/checkpoints (`src/kernel/chainparams.cpp:139,196-197`).
2. The first block at which the rule applies. Blackcoin launched on Peercoin-derived coin-age PoS (hybrid PoW/PoS through `nLastPOWBlock = 10,000`, pure PoS from `10,001` onward). For PoS v2.0, `319,001` is the first block with `nTime > 1407053625`; the hardened checkpoint is at `319,002`.

---

## 2. Background and Motivation

Protocol v3.2 addresses three gaps in earlier consensus rules. Each affected a different invariant: how block value is accounted, which time source governs transaction checks, and how outputs using future witness versions are reserved.

### 2.1 Fee Accounting and Block-Level Conservation

Before v3.2, PoS block validation tracked a running sum of transaction fees (`nFees`) while connecting transactions and checked only that the coinstake paid out no more than `nFees` plus the block subsidy. There was no separate check on the block as a whole. If a transaction's fee was counted twice, `nFees` rose with the error, the allowed coinstake payout rose by the same amount, and the block could mint extra coins without being rejected.

v3.2 fixes this in two layers: each ordinary transaction's fee is counted once, and a separate whole-block check verifies that total outputs across the entire block never exceed total spent inputs plus the block subsidy. Because the second check ignores `nFees` and does not rely on which transaction is the coinstake, a fee-accounting error cannot create unbacked coins.

### 2.2 Deterministic Transaction Time

Legacy `v1` transactions carry their own 4-byte `nTime` field. PoS v3.1 removed `nTime` from `v2+` transactions so they match Bitcoin's wire format [4], following Peercoin's removal of transaction timestamps [6]. Even without `tx.nTime`, block validation still needs a timestamp to select time-activated fee and maturity rules and to verify that a spent coin is not newer than the transaction spending it.

Because a `v2+` transaction carries no timestamp (`tx.nTime == 0`), falling back to the node's own clock would make block validity depend on when and where a block is checked — risking splits between peers or failures during later resyncs. v3.2 removes that ambiguity: inside a block, fee and maturity rules and the `v2+` spending-time check always use the enclosing block header's timestamp (`block.nTime`), and legacy `v1` transactions may not carry a timestamp newer than `block.nTime`. Because `block.nTime` is fixed in the header, every node reaches the same result.

### 2.3 Unused Witness Versions

SegWit outputs start with a witness version (`v0`–`v16`) so new script types can be added later. On Blackcoin, only `v0` (SegWit) and `v1` (Taproot) have defined spending rules; by default, the script interpreter treats unknown witness versions as anyone-can-spend, meaning anyone could take coins sent to them before a future upgrade activates.

Before v3.2, blocks could still create outputs with witness versions above `1`, allowing undefended coins to accumulate on chain. v3.2 closes that gap in blocks by rejecting the creation of any `v > 1` output and rejecting spends of reserved witness programs (`v > 1`, P2SH-wrapped `v1`, and non-32-byte `v1`), while leaving native 32-byte `v1` (`P2TR`) governed by its Taproot activation rules.

---

## 3. Proof-of-Stake Protocol v3.2 Specification

### 3.1 Activation Rule

Protocol v3.2 applies to every block whose header timestamp $t_{\text{block}}$ satisfies:

$$t_{\text{block}} > T_{\text{v3.2}}, \qquad T_{\text{v3.2}} = 1796043600 \;\; (\text{2026-11-30 13:00:00 UTC}) \tag{1}$$

`IsProtocolV3_2()` checks the block header timestamp directly rather than median time past. Because the inequality is strict, mainnet block `6,131,096` ($t = 1796043600$) is the final pre-v3.2 block, and block **`6,131,097`** (`28612872c6c56b9d0cc5ffa428cd6e698f700c3af8e937bae26a56f281bdea68`, $t = 1796043632$) is the first v3.2 block.

### 3.2 Fee Accounting and Block-Level Conservation

Protocol v3.2 enforces monetary conservation with two independent checks. Let $S(h)$ denote `GetBlockSubsidy(h, consensus, isPoS)`: `1.5 BLK` for PoS blocks and `10,000 BLK` for PoW blocks (heights up to `10,000`).

1. **Single-Counted Fees and Coinstake Cap (`bad-cs-amount`):** Each ordinary (non-coinbase, non-coinstake) transaction $tx$ contributes its fee $f(tx) = \sum \text{in}(tx) - \sum \text{out}(tx)$ to the block fee total $F = \sum f(tx)$ exactly once. The coinstake (`vtx[1]`) may claim at most $F + S(h)$ in net value:

   $$R_{\text{coinstake}} = \sum \text{out}(tx_1) - \sum \text{in}(tx_1) \;\le\; F + S(h) \tag{2}$$

2. **Whole-Block Conservation (`bad-blk-inflation`):** Independently of `nFees`, every block (PoS and PoW) must satisfy a block-wide balance check evaluated in unsigned 256-bit arithmetic (`arith_uint256`): total outputs across all transactions in the block must not exceed total spent inputs plus the block subsidy:

   $$\sum_{tx \in B} \sum_{o \in \text{out}(tx)} v(o) \;\le\; \sum_{tx \in B} \sum_{i \in \text{in}(tx)} v(i) + S(h) \tag{3}$$

   Any block violating Equation (3) is rejected, regardless of `nFees` or how individual transactions are classified. Signed `CAmount` additions are also range-checked against `MAX_MONEY` to prevent signed integer overflow.

### 3.3 Deterministic Transaction Time

Protocol v3.2 keeps `v2+` transactions in Bitcoin's timestamp-free format while pinning in-block time checks to the block header:

- **`v2+` format and UTXO storage:** For transactions with signed version $\text{int32}(tx.\text{version}) \ge 2$, the 4-byte `nTime` field is omitted from serialization and from all sighash calculations (legacy, BIP 143 SegWit v0, and BIP 341 Taproot). Outputs created by `v2+` transactions store a coin timestamp of `0` in the UTXO set.
- **Block timestamp governs in-block checks:** Under v3.2, fee and maturity rules for every transaction in a block (`v1` and `v2+`) are evaluated against the enclosing block timestamp $t_{\text{block}}$, never the node's clock. For `v2+` transactions (`tx.nTime == 0`), the spending-time check (`coin.nTime <= nTimeTx`) also uses $t_{\text{block}}$ as `nTimeTx`.
- **Legacy `v1` transactions:** `v1` transactions keep their serialized `nTime` field and remain valid and standard. Inside any v3.2 block, a `v1` transaction with a nonzero `nTime` must satisfy `tx.nTime <= block.nTime` (`bad-tx-time`), enforced both on new blocks and during replay.
- **Where node time still applies:** Local node time is used only outside historical block validity — to enforce the `+15s` future-drift limit when admitting new headers, and in mempool admission (where the prospective block time is the greater of the tip block timestamp plus one second and the node's current time).

### 3.4 Witness Boundaries, Script Rules, and Block Structure

Protocol v3.2 locks down unactivated witness versions alongside Blackcoin's existing script and block-layout rules:

- **Supported witness versions:** Native SegWit v0 (`P2WPKH`, `P2WSH`; buried at mainnet block `5,805,000`) and Taproot v1 (`P2TR`, BIPs 340–342 [7]; BIP9 deployment bit `2`, active at mainnet block `6,165,000`).
- **Reserved witness versions (v3.2):** Creating a block output with witness version $v > 1$ is rejected (`bad-unknown-witness-version`). Block script validation also enables `SCRIPT_VERIFY_DISCOURAGE_UPGRADABLE_WITNESS_PROGRAM`, so spending witness programs with $v > 1$, P2SH-wrapped `v1`, or non-32-byte `v1` fails. Native 32-byte `v1` (`P2TR`) is validated under BIPs 340–342 once Taproot is active.
- **Transaction script rules:** Always active: P2SH, strict DER (`DERSIG`), and Low-S (`LOW_S`) (`src/validation.cpp:2213`). Protocol v3: CLTV and `NULLDUMMY` (`:2227-2230`). CSV, SegWit v0, and Taproot activate by deployment; v3.2 adds witness-program discouragement. `CheckProofOfStake()` performs an earlier check on coinstake input 0 only using P2SH plus the active SegWit and Taproot rules; all transactions in the block are also checked under the full block script flags in `ConnectBlock()`.
- **Block and coinstake layout:** A block is PoS if and only if `vtx[1]` is a coinstake (`IsCoinStake()`: a non-null `vin[0].prevout`, at least two outputs, and an empty `vout[0]`). In a PoS block, the coinbase (`vtx[0]`) must have an empty output (`bad-cb-not-empty`), no transaction at index $\ge 2$ may be a coinstake (`bad-cs-multiple`), and the coinstake timestamp must match the block timestamp and fall on a `16`-second slot (`bad-cs-time`). PoW blocks must carry an empty `vchBlockSig` and are valid only up to height `10,000` (`reject-pow`).

---

## 4. Staking Mechanics and Wallet Construction

### 4.1 Stake Modifier and Kernel Inequality

The PoS kernel check hashes with SHA-256d against a target weighted by coin value, with no coin-age component [5].

1. **Per-Block 256-Bit Stake Modifier:** Recomputed at every height $h$ to prevent long-horizon precomputation:

   $$M_h = \text{SHA256d}\!\left(K_h \parallel M_{h-1}\right), \qquad M_0 = 0 \tag{4}$$

   where $K_h$ is the winning coinstake kernel input's previous transaction hash (`vin[0].prevout.hash`) for PoS blocks, or the block hash for PoW blocks.

2. **Kernel Proof Condition:** A mature UTXO (depth $\ge 500$ blocks, nominally ~8.9 hours; ~9.3 hours at the measured ~67.2 s spacing) with positive value $V$ in satoshis satisfies the kernel condition for a block with timestamp $t$ when $t \bmod 16 = 0$, $t \ge t_{\text{from}}$, $t > \text{MTP}(h-1)$, and $t \le t_{\text{now}} + 15\text{s}$ (where $t_{\text{now}}$ is node time), and:

   $$\text{SHA256d}\!\left(M_{h-1} \parallel t_{\text{from}} \parallel \text{prevout.hash} \parallel \text{prevout.n} \parallel t\right) \;\le\; \text{target}(h) \times V \tag{5}$$

   Here $\text{MTP}(h-1)$ is the median time past of the previous block. $t_{\text{from}}$ is the staked UTXO's stored timestamp, or the timestamp of the block that created it when the stored timestamp is zero (`v2+` outputs store zero; legacy `v1` outputs keep their transaction timestamp). $\text{target}(h)$ is the per-block retargeted target (`16`-minute retargeting timespan, `64`-second target spacing). The coinstake input must also satisfy its spending script and signature.

### 4.2 Decoupled Block-Signing via `OP_RETURN` SignKey Carrier

To stake native `P2PKH`, `P2WPKH`, and `P2TR` outputs, modern wallets decouple the **reward destination** from the **block-signing key** (the `SignKey`, adapted from Peercoin's `mintkey`) by placing an unspendable `OP_RETURN` carrier in `coinstake.vout[1]`. This is a wallet construction policy, not a consensus requirement. `CheckBlockSignature()` accepts either a bare `P2PK` output or an `OP_RETURN` output at `vout[1]`; for the latter it reads the first push after `OP_RETURN` as the public key (compressed 33-byte or uncompressed 65-byte) and ignores any trailing pushes. Consensus does not require transaction version `2`, a timestamp push, or a compressed key.

| Output Index | Legacy Bare-`P2PK` Coinstake | Modern Wallet-Generated Coinstake (`v2` default) |
| :---: | :--- | :--- |
| **`vout[0]`** | Empty marker (`0 BLK`, empty script) | Empty marker (`0 BLK`, empty script) |
| **`vout[1]`** | Spendable bare `P2PK` reward *(raw pubkey in UTXO set)* | **`OP_RETURN <SignKey pubkey> <4B LE timestamp>`** (`0 BLK`, unspendable, never stored in the UTXO set). Wallets write a 33-byte compressed SignKey; the trailing timestamp push is wallet-added and ignored by consensus. |
| **`vout[2]`** | Optional split `P2PK` reward; otherwise dev-fund output when donation applies | **Primary reward output** (kernel's script type for `P2PKH`, `P2WPKH`, or `P2TR`; legacy `P2PK` kernels migrate to `P2PKH`) |
| **`vout[3]`** | Optional dev-fund output when both a split and donation apply | **Conditional:** second split reward output when total coinstake credit excluding dev-fund donation reaches `500 BLK`; otherwise the dev-fund output when donation applies. Omitted if neither applies. |
| **`vout[4]`** | — | Optional dev-fund output **only when both** a split and dev-fund donation apply (`0–95%` of subsidy, default `20%` = `0.30 BLK`, wallet-configurable). |

*Table 2. Legacy bare-`P2PK` and modern wallet-generated coinstake layouts. Consensus continues to accept the legacy layout.*

This construction provides four properties:

1. **Native SegWit and Taproot staking without a new block-signature rule:** `vin[0]` spends under its own script/witness rules (SegWit v0 or Taproot v1), and `vout[2]` uses the same script type.
2. **Legacy `P2PK` kernel migration:** When an upgraded wallet stakes a bare `P2PK` UTXO, it pays the reward to the matching `P2PKH` script and combines same-key `P2PK` and `P2PKH` inputs toward the `250 BLK` threshold. Older or custom stakers can still produce bare-`P2PK` rewards.
3. **Distinct txids across time slots:** `v2` sighashes omit `nTime`, so with deterministic (RFC 6979) signing a coinstake built from the same inputs, outputs, and key would serialize identically in different slots. The 4-byte little-endian timestamp in `vout[1]` changes the serialized bytes every 16 seconds, avoiding duplicate coinstake txids for wallet-generated coinstakes. Consensus does not enforce this push for arbitrary coinstakes.
4. **No UTXO-set entry for the carrier:** `vout[1]` starts with `OP_RETURN` and has value `0 BLK`, so it is never stored as a spendable coin.

### 4.3 Block Signature Verification and UTXO Economics

- **Block signature:** Each PoS block carries an ECDSA signature `vchBlockSig` over the block hash, verified against the public key in `vout[1]` (bare `P2PK` or `OP_RETURN` SignKey). Block validation accepts lax DER encoding and normalizes high-S signatures; strict DER and low-S are enforced at network entry points.
- **Subsidy and fees:** A PoS block may claim at most `1.5 BLK` plus `1×` transaction fees. The nominal issuance at the `64s` target is `739,125 BLK` per year; at the observed `~67.2s` average spacing (Appendix A, note 1) it is about `704,000 BLK` per year. Wallet policy may donate a configured share of the subsidy to the dev fund.
- **UTXO management:** Wallet staking selects only `P2PK`, `P2PKH`, `P2WPKH`, and `P2TR` outputs (`P2SH` and `P2WSH` are skipped) and skips outputs below `0.1 BLK` by default (`-minstakingamount`). Same-key inputs combine toward `250 BLK` (up to `10` inputs; additional inputs of `250 BLK` or more are not added) and split in two once credit reaches `500 BLK` (first output rounded down to `0.01 BLK`, excluding dev-fund donation). The `optimizeutxoset` RPC can consolidate or split UTXOs for staking; newly created outputs must mature for `500` blocks on mainnet before they can stake.

### 4.4 `avoid_reuse` and Staking

Because coinstakes pay back to the staking script, `avoid_reuse` accounting does not work with active staking. As wallet policy (not consensus), updated wallets disable staking and staking-only unlocks while `avoid_reuse` is enabled, and reject enabling `avoid_reuse` while staking is running.

---

## 5. Security Analysis

Protocol v3.2 changes value accounting, transaction-time evaluation, and witness handling. It does not change block production, fork choice, or finality, so it inherits Blackcoin's existing PoS security assumptions. This section separates the properties enforced by v3.2 from the node-level and economic assumptions that remain.

### 5.1 Inflation Checks

Equation (2) caps the coinstake's net claim at actual fees plus subsidy, while Equation (3) independently checks every output in the block against every spent input plus subsidy, for both PoS and PoW blocks. Because Equation (3) does not rely on `nFees` or per-transaction coinstake classification, a fee-accounting error cannot mint coins outside the coinstake path. Block-level totals use unsigned 256-bit arithmetic (`arith_uint256`), and signed `CAmount` additions are range-checked against `MAX_MONEY` to avoid overflow.

### 5.2 Stake-Grinding and Precomputation

Three rules limit grinding and lookahead:

1. **Per-block 256-bit stake modifier ($M_h$):** Every block folds $K_h$ (the kernel input's previous txid for PoS blocks, or the block hash for PoW blocks) into $M_h$ (Equation 4), preventing long-range precomputation.
2. **16-second timestamp grid:** PoS block timestamps must be multiples of `16` seconds and at most `+15` seconds ahead of node time, leaving at most one new candidate timestamp per 16-second slot.
3. **Contextual future-drift checks:** Checking the `+15`-second bound against node time during header acceptance avoids banning honest peers over minor clock skew and avoids invalidating historical blocks when a node's clock changes.

### 5.3 Forks and Header DoS

PoS headers are cheap to build compared to PoW, so Blackcoin combines several checks:

- **Chain work:** Fork choice uses cumulative block work, not height alone.
- **Rolling checkpoints (`500` blocks):** Forks `500` blocks (nominally ~8.9 hours; ~9.3 hours at measured spacing) or more behind the active tip are rejected, capping reorg depth without a central checkpoint server.
- **Hardened checkpoints:** Blocks `6,132,000` (PoS v3.2) and `6,165,000` (Taproot) are pinned in header validation so peers on conflicting chains are rejected immediately.
- **Header presync:** Validates PoS `nBits` limits, timestamp masking, and difficulty bounds, and uses randomized header commitments with bounded memory to reject low-work header floods early. Header spam filtering and peer eviction add node-level protection outside consensus.

### 5.4 Witness Hygiene and Future Upgrades

Separating the SignKey into an unspendable carrier removes the raw-pubkey bare-`P2PK` output from new wallet rewards, while consensus still accepts legacy bare-`P2PK` coinstakes. Blocking creation of $v > 1$ outputs and rejecting spends of $v > 1$, P2SH-wrapped `v1`, and non-32-byte `v1` programs prevents anyone-can-spend coins from accumulating before later upgrades; native 32-byte `v1` (`P2TR`) is validated under BIP340–342 once active. General block validation enforces the full script flags, separate from the narrower `CheckProofOfStake()` check (`P2SH` plus active `WITNESS` and `TAPROOT`). Draft BIP-360 P2MR (witness v2) [8] would remove Taproot's key-path spend and rely on a script tree, but is not a post-quantum signature scheme on its own. Because v3.2 rejects `v2` outputs in blocks, activating P2MR requires a coordinated protocol upgrade rather than a Bitcoin-style soft fork.

### 5.5 Deterministic Validation

Because `v2+` transactions match Bitcoin's wire format and sighashes, and v3.2 evaluates in-block fee, maturity, and `v2+` time rules from the block timestamp, block validity depends only on the block, its ancestors, and the UTXO set. The `+15s` future-drift check against node time applies only when admitting new headers and does not affect historical replay or reindexing. Legacy `v1` transactions keep their timestamp field, bounded by `tx.nTime <= block.nTime` in v3.2 blocks.

### 5.6 Coinstake and Kernel Integrity

A valid PoS block needs more than a low kernel hash. The kernel must spend a mature UTXO (`500` blocks on mainnet) and pass its spending script and signature checks; the coinstake must sit at `vtx[1]` alongside an empty coinbase; and the block must carry a valid signature over the block hash, which commits to the header and Merkle root. Because the header's `nFlags` field is not hashed, validation rechecks it against the actual block body so a peer cannot mislabel PoW and PoS blocks. Spending the kernel also creates new outputs that must mature again before staking.

### 5.7 Assumptions and Limits

Protocol v3.2 is an incremental rule set, not a new finality mechanism. Its guarantees depend on the following assumptions and retain the limits below.

- **Stake majority and active stake:** Block-production probability is proportional to active stake by value. Stake that is offline, immature, or held in unsupported scripts does not participate. Security assumes an honest majority of active stake; an adversary with a majority can produce competing blocks and censor transactions within the reorg window. v3.2 adds no slashing or economic penalty for doing so.
- **Checkpoints and finality:** The `500`-block rolling checkpoint rejects forks that fall `500` blocks or more behind the active tip, but this limits automatic reorg depth within a node's view rather than providing finality. Hardened checkpoints are node policy; nodes running with checkpoints disabled or with a different checkpoint set can follow another chain. Finality beyond this window depends on checkpoint adoption and social consensus.
- **Keys, distribution, and liveness:** Coins are controlled by their signing keys, and staking requires those keys to be available online. How stake is distributed and how keys are protected remain operational assumptions; coin age accumulated offline adds no weight, and sustained loss of online stake slows block production.
- **Hashing and signatures:** Block and kernel hashing use SHA-256d. Block signatures use ECDSA (secp256k1); transaction signatures use ECDSA and BIP340–342 Schnorr/Taproot.
- **Quantum risk:** ECDSA and Schnorr signatures are vulnerable to Shor's algorithm, while SHA-256d is not. Reserved witness versions leave room for future post-quantum script and signature rules, but those rules are not part of v3.2 and would require a coordinated protocol upgrade; until then, key and signature security depends on the hardness of the discrete logarithm problem.

---

## 6. Conclusion

PoS v3.2 enforces block-level monetary conservation independently of fee accounting, makes `v2+` transaction-time evaluation deterministic from block data, and reserves unactivated witness versions. The accompanying `OP_RETURN` SignKey wallet construction lets native SegWit and Taproot outputs stake without new consensus rules, avoids new bare-`P2PK` rewards in upgraded wallets, and keeps wallet-generated `v2` coinstake txids distinct across 16-second slots while remaining compatible with legacy coinstakes. Residual assumptions are stake distribution, checkpoint finality, key management, and future signature migration.

---

## Appendix A: Mainnet Protocol Parameters

| Parameter | Value |
| :--- | :--- |
| **Genesis Block** | `000001faef25dec4fbcf906e6242621df2c183bf232f263d0ba5b101911e4563` (`2014-02-24 06:00:00 UTC`) |
| **Final PoW Block** | Height `10,000` (`0000000000827e4dc601f7310a91c45af8df0dfc1b6fa1dfa5b896cb00c8767c`) |
| **Target Block Spacing / Timestamp Granularity**¹ | `64 seconds` / `16 seconds` (`nStakeTimestampMask = 0xf`) |
| **Future Drift / Past Limit** | `+15 seconds` over node time / strictly greater than the median time past of the previous block |
| **Difficulty Retargeting** | Per-block (`nTargetTimespan = 960s` / `16 minutes`) |
| **PoS Block Subsidy** | Fixed `1.5 BLK` |
| **Coinbase / Stake Maturity** | `500 blocks` (nominally ~8.9 hours; ~9.3 hours at measured ~67.2 s spacing) |
| **Max Reorganization Depth** | `500 blocks` (rolling sync checkpoint) |
| **Address Prefixes (Mainnet)** | P2PKH: `B...` (`25`) · P2SH: `b...` (`85`) · Bech32/Bech32m HRP: `blk` (`blk1q...`, `blk1p...`) *(`P2PK` has no dedicated address format; current `ExtractDestination()` displays it as `PKHash` for UI/RPC compatibility, `src/addresstype.cpp:67-74`)* |
| **Protocol v3.2 Activation**² | `nProtocolV3_2Time = 1796043600` (`2026-11-30 13:00:00 UTC`); strict predicate $t_{\text{block}} > 1796043600$; first block `6,131,097` (`13:00:32 UTC`) |
| **Protocol v3.2 Checkpoint** | Block `6,132,000` (`ee039f515464a3bc12fc539a2591a72dbb48807656fdb4a53a86526bcb3cff70`); pins the post-activation chain so headers from pre-v3.2 forks are rejected |
| **Taproot (BIP340–342)** | BIP9 deployment bit `2`; active at mainnet block `6,165,000` |
| **Taproot Activation Checkpoint** | Block `6,165,000` (`a196405909924e47f8bd0f0dd29da2dbce3975673a3bd2b12965857152874b84`) |

1. `nStakeTimestampMask = 0xf` clears the bottom 4 timestamp bits, so PoS block timestamps fall on `16`-second slots. Per-block retargeting is multiplicative: `bnNew *= (14×64 + 2×s) / (16×64)` in `src/pow.cpp`, where `s` is the previous block's spacing (capped at `640s`). Because successive spacings are multiples of `16s` with a skewed distribution, the retargeting equilibrium balances the expected logarithm of this factor rather than the mean spacing. Modeling each `16s` slot as an independent success yields an equilibrium mean of about `66.9s`; the measured mean over the last `1,000,000` mainnet blocks (as of `2026-12-31`, height ≈ `6.17` million) is `67.21s`.
2. Activation uses a strict `>` comparison, so the block at `13:00:00 UTC` is the last pre-v3.2 block and the block at `13:00:32 UTC` is the first v3.2 block.

---

## References

[1] S. Nakamoto, *Bitcoin: A Peer-to-Peer Electronic Cash System*, 2008.\
[2] P. Vasin, *BlackCoin's Proof-of-Stake Protocol v2*, 2014.\
[3] Blackcoin, *Security Analysis of Proof-of-Stake Protocol v3.0*, October 2016.\
[4] Lateminer and BlackcoinDev, *Blackcoin's Proof-of-Stake Protocol v3.1*, October 2023.\
[5] S. King and S. Nadal, *PPCoin: Peer-to-Peer Crypto-Currency with Proof-of-Stake*, 2012.\
[6] Peercoin RFC-0004 & RFC-0014, *Remove Transaction Timestamp*, 2019–2020.\
[7] Bitcoin Improvement Proposals: BIP 65, BIP 66, BIP 68, BIP 112, BIP 141, BIP 143, BIP 147, BIP 340, BIP 341, BIP 342.\
[8] BIP-360, *Pay-to-Merkle-Root (P2MR)*, draft (not activated).
