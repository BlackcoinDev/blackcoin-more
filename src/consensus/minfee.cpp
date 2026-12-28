// Copyright (c) 2014-present The Blackcoin More developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#include <consensus/tx_verify.h>

#include <chainparams.h>
#include <consensus/amount.h>
#include <consensus/consensus.h>
#include <policy/feerate.h>
#include <policy/policy.h>
#include <primitives/transaction.h>

// Blackcoin: consensus minimum fee for Protocol V3.1+ transactions (see CheckTxInputs).
// Compiled in bitcoin_common (like pow.cpp) because it depends on Params() and GetVirtualTransactionSize().
CAmount GetMinFee(const CTransaction& tx, uint32_t nTimeTx)
{
    size_t nBytes = GetVirtualTransactionSize(tx);
    return GetMinFee(nBytes, nTimeTx);
}

CAmount GetMinFee(size_t nBytes, uint32_t nTime)
{
    CAmount nMinFee;
    CFeeRate nMinFeeRate;

    if (Params().GetConsensus().IsProtocolV3_1(nTime)) {
        nMinFeeRate = CFeeRate{TX_FEE_PER_KB};
        nMinFee = (nBytes <= 100) ? MIN_TX_FEE : nMinFeeRate.GetFee(nBytes);
    } else {
        nMinFeeRate = CFeeRate{DEFAULT_MIN_RELAY_TX_FEE};
        nMinFee = nMinFeeRate.GetFee(nBytes);
    }

    if (!MoneyRange(nMinFee)) {
        nMinFee = MAX_MONEY;
    }
    return nMinFee;
}
