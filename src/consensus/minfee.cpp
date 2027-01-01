// Copyright (c) 2014-present The Blackcoin More developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#include <consensus/tx_verify.h>

#include <consensus/amount.h>
#include <consensus/consensus.h>
#include <consensus/params.h>
#include <policy/feerate.h>
#include <policy/policy.h>
#include <primitives/transaction.h>

#include <cstdint>
#include <limits>

// Blackcoin: consensus minimum fee for Protocol V3.1+ transactions (see CheckTxInputs).
CAmount GetMinFee(const CTransaction& tx, uint32_t nTimeTx, const Consensus::Params& consensus)
{
    size_t nBytes = GetVirtualTransactionSize(tx);
    return GetMinFee(nBytes, nTimeTx, consensus);
}

CAmount GetMinFee(size_t nBytes, uint32_t nTime, const Consensus::Params& consensus)
{
    if (nBytes > std::numeric_limits<uint32_t>::max()) {
        return MAX_MONEY;
    }
    const uint32_t clamped_bytes{static_cast<uint32_t>(nBytes)};
    CAmount nMinFee;
    CFeeRate nMinFeeRate;

    if (consensus.IsProtocolV3_1(nTime)) {
        nMinFeeRate = CFeeRate{TX_FEE_PER_KB};
        nMinFee = (clamped_bytes <= 100) ? MIN_TX_FEE : nMinFeeRate.GetFee(clamped_bytes);
    } else {
        nMinFeeRate = CFeeRate{DEFAULT_MIN_RELAY_TX_FEE};
        nMinFee = nMinFeeRate.GetFee(clamped_bytes);
    }

    if (!MoneyRange(nMinFee)) {
        nMinFee = MAX_MONEY;
    }
    return nMinFee;
}
