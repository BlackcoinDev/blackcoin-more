# Staking Probabilities and UTXO Analysis

**Last Updated:** 2027-01-02 (v29.5.0 audit)
**Reference implementation:** `blackcoin-more` v29.5.0 (`v29.x-dev` `ddace50e82`); historical v28.4.2 baseline retained where noted. **Note:** `WALLET_FLAG_AVOID_REUSE` now hard-disables staking (`GetStakeWeight()` returns `0` at `src/wallet/staking.cpp:104-108`; `CreateCoinStake()` returns false at `:302-306`), so clean up `avoid_reuse` before evaluating staking weight.

For Blackcoin More PoS staking, the expected reward rate depends on **total wallet weight relative to network weight**. UTXO distribution only affects variance, cooldown dynamics, and CPU overhead — not long-term expected rewards.

---

## 1. Kernel Hash Probability

The PoS kernel check (`pos.cpp:CheckStakeKernelHash`):

```text
SHA256d(nStakeModifier + blockFromTime + prevout.hash + prevout.n + nTimeTx) <= bnTarget * amount
```

For a single UTXO of `amount` in one 16-second window:

```text
P(success per window) ≈ amount * target / 2^256
```

Where `target` is derived from current `nBits`, `amount` is in satoshis, each UTXO gets one hash attempt per 16-second window, and `blockFromTime = coinPrev.nTime ? coinPrev.nTime : blockFrom->nTime` (`src/pos.cpp:77-104,190`) — not literally `txPrev.nTime` for v2+ UTXOs.

### 1.1 Minimum Input Size (historical mainnet snapshot)

This table is a **historical snapshot** (`nBits` = `1a0efc08`, PoS difficulty ≈ `1,119,621` around the mid-December 2026 audit), not current difficulty. At the later snapshot recorded in `agent/plan_29x_dev_merge.md` (mainnet `6167456`, difficulty ~`217,158.90`), the 0.001% row scales to roughly ~93 BLK:

| Chance per 16s window | Required BLK    |
| --------------------- | --------------- |
| 0.001%                | ~481 BLK        |
| 0.01%                 | ~4,809 BLK      |
| 0.1%                  | ~48,088 BLK     |
| 1%                    | ~480,881 BLK    |
| 50%                   | ~24,044,048 BLK |

UTXOs below ~100-200 BLK have near-zero practical chance at that difficulty.

---

## 2. Total Wallet Weight vs Per-UTXO Chances

Total probability in one window is the sum of per-UTXO probabilities:

```text
P(total) ≈ Σ (amount_i * target / 2^256) = total_weight * target / 2^256
```

**Total weight** determines expected reward rate. UTXO distribution only affects:

- **Variance** (fewer large UTXOs = higher variance)
- **Cooldown impact** (UTXO locked ~500 blocks after staking)
- **CPU load** (more UTXOs = more hash attempts per window)
- **Coinstake tx size** (split behavior)

---

## 3. Expected Time to Find a Block

`getstakinginfo` example:

```json
{
  "difficulty": 801060.5454231506,
  "weight": 79557355306641,
  "netstakeweight": 1086262969416965,
  "expectedtime": 913,
  "search-interval": 16
}
```

### 3.1 Formula

Implemented in `src/wallet/rpc/staking.cpp:90-95`:

```cpp
uint64_t nNetworkWeight = 1.1429 * GetPoSKernelPS(chainman);
uint64_t nExpectedTime = staking ? 1.0455 * nTargetSpacing * nNetworkWeight / nWeight : 0;
```

Where:

- `nTargetSpacing = 64` seconds (`src/kernel/chainparams.cpp:114`)
- `1.1429` = network-weight scaling multiplier applied to `GetPoSKernelPS()` (`src/wallet/rpc/staking.cpp:86`)
- `1.0455` = hardcoded effective-spacing/orphan correction factor (~4.55%)
- `nNetworkWeight / nWeight` = inverse of your network share

For the example: `1.0455 * 64 * (1086262969416965 / 79557355306641) ≈ 913.6` seconds (truncated to `uint64_t`: `913`) — matches RPC output.

### 3.2 Observed Network Orphan Rate (historical snapshot)

From a `chainz.cryptoid.info/blk/orphans.dws` snapshot: ~40 stale/orphan blocks/day, ~1,280 successful/day.

- **Observed orphan rate**: 40 / 1,320 ≈ **3.0%**
- **Effective block time**: 86,400 / 1,280 ≈ **67.5 seconds**

The hardcoded 1.0455 (4.55%) overestimates orphans because it also lumps in network propagation latency, clock drift, and stake modifier timing variance.

### 3.3 Why 16 s Slots and a 64 s Target Produce ~66–68 s Chain Spacing

The three values measure different things:

- **16 s is timestamp granularity, not the target block time.** Under Protocol V2+, `nStakeTimestampMask = 0xf` (`src/kernel/chainparams.cpp:141`) requires PoS timestamps to be multiples of 16 seconds, and timestamps must be strictly increasing. At most one block can occupy a slot, so block gaps are integer multiples of 16 s: 16, 32, 48, 64, 80, 96 s, etc. `getstakinginfo`'s `"search-interval": 16` is the wallet timer delta between 16-second staking searches (`m_last_coin_stake_search_interval`), not a consensus spacing target.
- **64 s is the difficulty retarget parameter.** Mainnet has `nTargetSpacing = 64` and `nTargetTimespan = 960` → `nInterval = 15` (`src/kernel/chainparams.cpp:112-114`). `CalculateNextTargetRequired()` (`src/pow.cpp:55-87`) updates the target from the previous block gap `a`:

  ```text
  new_target = old_target * ((14 * 64) + 2 * a) / (16 * 64)
             = old_target * (1 + (a - 64) / 512)
  ```

- **Why realized chain spacing settles around 66–68 s instead of exactly 64 s:**
  1. **Discrete slots plus EMA feedback bias the mean upward.** Ordinary gaps are geometric multiples of 16 s rather than a fixed 64 s. Because an easier target (larger target) produces shorter next gaps and a harder target produces longer next gaps, target size and next gap are negatively correlated. At stationarity `E[target * (a - 64)] = 0` therefore requires `E[a] > 64`; a simple 16-second-slot kernel model with this exact update settles around **~67 s**.
  2. **Stale/orphan blocks are absent from chain timestamps.** From the historical snapshot in §3.2, ~1,280 accepted blocks/day gives **86,400 / 1,280 ≈ 67.5 s**, while ~40 stale blocks/day are found but do not appear in the active chain. The RPC/GUI expected-time formula carries `1.0455` explicitly for this effective-spacing/orphan adjustment: `1.0455 * 64 ≈ 66.9 s` (`src/wallet/rpc/staking.cpp:89-94`).
  3. **Clamps and compact target rounding add small upward pressure.** Under Protocol V3+, gaps greater than `10 * nTargetSpacing = 640 s` are clamped before easing difficulty (`src/pow.cpp:71-72`), and `nBits` compact rounding introduces minor quantization.

Thus 64 s is the nominal retarget target, while **~66–68 s is the expected effective main-chain block interval** once 16-second quantization, per-block EMA feedback, and stale-block losses are included. Individual intervals and single-day averages have high variance; 66–68 s is not evidence that the 64-second target is broken.

### 3.4 Qt GUI vs RPC

Both use the same formulas (`src/qt/bitcoingui.cpp:1596-1599` vs `src/wallet/rpc/staking.cpp:90-95`): `nNetworkWeight = 1.1429 * getPoSKernelPS()` (line 90) and `1.0455 * nTargetSpacing * nNetworkWeight / nWeight` (line 95). RPC returns `uint64_t seconds`; GUI formats as human-readable string. Estimates are identical.

---

## 4. UTXO Selection Behavior

### 4.1 Why some UTXOs are reused and others never stake

The wallet selects eligible UTXOs in `SelectCoinsForStaking` and `AvailableCoinsForStaking`:

- `AvailableCoinsForStaking` walks `mapWallet`, and `SelectCoinsForStaking` inserts selected coins into `std::set<std::pair<const CWalletTx*, unsigned int>>` (ordered by `CWalletTx*` pointer address, not sorted by value)
- `CreateCoinStake` iterates `setCoins` in that order
- Each UTXO's kernel hash is tested against the current 16-second window

Combined with 16-second timer guard and 500-block cooldown:

- **Large UTXOs** have higher per-attempt chance to clear `bnTarget * amount`, so they win more often
- **Small UTXOs** rarely clear the threshold
- **Repeated UTXOs** in logs are typically those that passed the kernel check in consecutive windows

### 4.2 Coin selection is local

Other wallets only affect difficulty and stake modifier — they don't influence which of your UTXOs is tested.

---

## 5. StakeCombineThreshold and Split Behavior

`GetStakeCombineThreshold()` is defined in `src/wallet/staking.cpp:19-20`:

```cpp
static int64_t GetStakeCombineThreshold() { return 250 * COIN; }
static int64_t GetStakeSplitThreshold() { return 2 * GetStakeCombineThreshold(); }
```

The **combine** logic at `src/wallet/staking.cpp:491` stops adding more inputs once `nCredit >= GetStakeCombineThreshold()` (and `:498` skips individual inputs `>= GetStakeCombineThreshold()`). The **split** logic at line `540` uses the split threshold: `if (nCredit >= GetStakeSplitThreshold()) { split reward into 2 outputs }`. So splitting happens at **500 BLK** (and at most 10 inputs, `:488`).

Splitting preserves total weight — it doesn't change expected rewards.

### 5.1 Input Combining Guard (`COutPoint` fix, `57d605d415`, 2026-07-01)

The combining loop at `src/wallet/staking.cpp:483-485` matches UTXOs by script and excludes the kernel input:

```cpp
if (txNew.vout.size() == 3 && (pcoin.first->tx->vout[pcoin.second].scriptPubKey == scriptPubKeyKernel
    || (combineAlt && pcoin.first->tx->vout[pcoin.second].scriptPubKey == scriptPubKeyAlt))
    && COutPoint(pcoin.first->GetHash(), pcoin.second) != txNew.vin[0].prevout)
```

**Bug fixed in `57d605d415` (2026-07-01)**: the guard was `pcoin.first->GetHash() != txNew.vin[0].prevout.hash`, comparing only the transaction hash. This rejected **all** other outputs from the kernel's parent transaction. Real-world impact: an `optimizeutxoset` transaction creating 42 × 50 BLK P2WPKH outputs to the same address would only have 1 combined with the kernel — all 41 siblings from the same tx were skipped because they shared the same txid. Only UTXOs from **different** transactions could be combined. Fixed to compare the full `COutPoint` (txid + vout index).

### 5.2 `optimizeutxoset` RPC

The `optimizeutxoset` RPC (`src/wallet/rpc/spend.cpp:324-325`) consolidates wallet UTXOs into uniform outputs:

```text
optimizeutxoset <address> <amount> [transmit=false] [fromAddress]
```

- Rejects non-stakeable target addresses (e.g., P2SH-SegWit, P2SH, P2WSH) via `IsStakingSupportedScript()` (`src/wallet/rpc/spend.cpp:385`)
- Selects all available coins (optionally filtered by `fromAddress`)
- Calculates fee based on estimated total vsize (inputs + N outputs), enforcing the standard-weight/fee guards (`src/wallet/rpc/spend.cpp:458-466`)
- Creates as many outputs of `amount` BLK as possible: `while (remaining > amount + fee) { recipients.push_back(recipient); remaining -= amount; }` (`:467-470`)
- Change goes to the same address (`coin_control.destChange = dest`)
- Output type is determined by the address format: Bech32 → P2WPKH, Bech32m → P2TR, legacy → P2PKH

Example: `optimizeutxoset blk1qzam... 50` with 2159 BLK creates **42 × 50 BLK = 2,100 BLK** in P2WPKH outputs plus **~59 BLK minus fee** in change (all to the same address); the previous “42 × 50 + 9.89542” arithmetic was inconsistent. These uniform outputs are ideal for staking kernel selection. After the COutPoint fix, siblings can be considered for combining, but **not all 42 in one coinstake**: the combining loop stops at `nCredit >= 250 BLK` or 10 inputs (`src/wallet/staking.cpp:488,491`), so 50-BLK siblings combine at most ~5 per coinstake.

---

## 6. Network Timing Edge Cases

### 6.1 Clock drift advantage

`FutureDrift` (`src/validation.cpp:156-168`, `const Consensus::Params&` argument) accepts blocks up to **15 seconds in the future** on mainnet/testnet/signet V2+ (`+10 minutes` pre-V2; regtest PoW exception `+24h`, omitted from the abbreviated snippet):

```cpp
return consensus.IsProtocolV2(nTime) ? nTime + 15 : nTime + 10 * 60;
```

A staker with +14s clock drift can hash the next 16s boundary ~14s before honest nodes, gaining a head start.

### 6.2 Multi-node staking with same wallet

Two nodes staking the same wallet can produce competing blocks for the same kernel (due to different `SignKey`s, mempool transactions, `-reservebalance`, or `-donatetodevfund` settings). Only one can win. To avoid self-competition: run one staker per wallet, or partition UTXOs across separate wallets.

---

## 7. Key Takeaways

1. **Total wallet weight** determines expected reward rate, not UTXO count.
2. **Minimum effective stake** at the historical snapshot difficulty (`1,119,621`) is ~480 BLK for 0.001% chance per 16s window; at current ~217k difficulty it is roughly ~93 BLK (recheck live `getstakinginfo`/`getmininginfo` difficulty).
3. **Orphan rate** affects expected time between blocks but not per-attempt probability.
4. **Expected time formula** uses hardcoded ~4.55% orphan estimate; actual observed rate is ~3% + latency.
5. **Deterministic coin selection** walks `mapWallet` and stores selected coins in `std::set<std::pair<const CWalletTx*, unsigned int>>`, i.e. **pointer-address order** (`CWalletTx*` pointer), not wallet order; large UTXOs have higher per-window chance.
6. **Clock drift up to 15s** is valid and exploitable for staking advantage.
7. **Multi-node setups** with mismatched settings cause self-orphans.
8. **Staker timing**: uses single-responsibility design entirely inside `miner.cpp` via `MsUntilNextWindow()`, with the wallet acting purely as a wake trigger. See `agent/SafetyBump.md`.

---

## 8. Useful RPCs

```bash
blackmore-cli getstakinginfo
blackmore-cli getdifficulty
blackmore-cli gettxoutsetinfo muhash false
blackmore-cli getindexinfo
```
