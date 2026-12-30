// Copyright (c) 2014-2023 The Blackcoin developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

// Staking start/stop algos by Qtum
// Copyright (c) 2016-2023 The Qtum developers

#ifndef BLACKCOIN_WALLET_STAKE_H
#define BLACKCOIN_WALLET_STAKE_H

#include <script/solver.h>
#include <wallet/spend.h>
#include <wallet/wallet.h>

#include <optional>
#include <string>
#include <vector>

namespace wallet {
inline constexpr const char* STAKING_AVOID_REUSE_ERROR{
    "avoid_reuse is incompatible with Proof-of-Stake staking; disable avoid_reuse with setwalletflag before staking"};

/* Return a human-readable reason if the wallet cannot stake, or std::nullopt if eligible.
 * Internally locks wallet.cs_wallet (a RecursiveMutex) to inspect keypool size. */
std::optional<std::string> GetStakingDisabledReason(const CWallet& wallet);

/* Return true if the wallet is eligible to stake; optionally populates reason when false.
 * Internally locks wallet.cs_wallet (a RecursiveMutex) to inspect keypool size. */
bool CanWalletStake(const CWallet& wallet, std::string* reason = nullptr);

/* Start staking */
void StartStake(CWallet& wallet);

/* Stop staking */
void StopStake(CWallet& wallet);

uint64_t GetStakeWeight(const CWallet& wallet);
// blackcoin: returns true if whichType / scriptPubKey is a kernel script type supported by CreateCoinStake()
inline bool IsStakingSupportedKernelType(TxoutType whichType)
{
    return whichType == TxoutType::PUBKEY ||
           whichType == TxoutType::PUBKEYHASH ||
           whichType == TxoutType::WITNESS_V0_KEYHASH ||
           whichType == TxoutType::WITNESS_V1_TAPROOT;
}
inline bool IsStakingSupportedScript(const CScript& scriptPubKey)
{
    std::vector<std::vector<unsigned char>> vSolutions;
    return IsStakingSupportedKernelType(Solver(scriptPubKey, vSolutions));
}
// blackcoin: look up or create the wallet's persistent legacy PKHash SignKey
// (untagging any stale non-PKHash SIGNKEY address-book entries back to RECEIVE)
util::Result<CTxDestination> GetOrCreateSignKey(CWallet& wallet) EXCLUSIVE_LOCKS_REQUIRED(wallet.cs_wallet);
void AvailableCoinsForStaking(const CWallet& wallet,
                           std::vector<std::pair<const CWalletTx*, unsigned int> >& vCoins,
                           const CCoinControl* coinControl = nullptr,
                           const CoinFilterParams& params = {}) EXCLUSIVE_LOCKS_REQUIRED(wallet.cs_wallet);
bool SelectCoinsForStaking(const CWallet& wallet, CAmount& nTargetValue, std::set<std::pair<const CWalletTx *, unsigned int> > &setCoinsRet, CAmount& nValueRet) EXCLUSIVE_LOCKS_REQUIRED(wallet.cs_wallet);
bool CreateCoinStake(CWallet& wallet, unsigned int nBits, int64_t nSearchInterval, CMutableTransaction& tx, CAmount& nFees, CTxDestination destination); 

} // namespace wallet

#endif // BLACKCOIN_WALLET_STAKE_H
