// Copyright (c) 2009-2010 Satoshi Nakamoto
// Copyright (c) 2009-2022 The Bitcoin Core developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#include <consensus/amount.h>
#include <policy/feerate.h>
#include <tinyformat.h>

#include <cstdint>
#include <optional>

CFeeRate::CFeeRate(const CAmount& nFeePaid, uint32_t num_bytes)
{
    if (num_bytes == 0) {
        nSatoshisPerK = 0;
        return;
    }

    const bool negative{nFeePaid < 0};
    const uint64_t abs_fee{negative ? (~static_cast<uint64_t>(nFeePaid) + uint64_t{1}) : static_cast<uint64_t>(nFeePaid)};
    const uint64_t q{abs_fee / num_bytes};
    const uint64_t r{abs_fee % num_bytes};
    // num_bytes is uint32_t, so r * 1000 fits in uint64_t without overflow.
    const uint64_t rem{(r * 1000) / num_bytes};
    constexpr uint64_t max_money{static_cast<uint64_t>(MAX_MONEY)};

    if (q > (max_money - rem) / 1000) {
        nSatoshisPerK = negative ? -MAX_MONEY : MAX_MONEY;
        return;
    }

    const CAmount rate{static_cast<CAmount>(q * 1000 + rem)};
    nSatoshisPerK = negative ? -rate : rate;
}

std::optional<CAmount> CFeeRate::GetFeeChecked(uint32_t num_bytes) const
{
    if (num_bytes == 0 || nSatoshisPerK == 0) {
        return CAmount{0};
    }

    const bool negative{nSatoshisPerK < 0};
    const uint64_t abs_rate{negative ? (~static_cast<uint64_t>(nSatoshisPerK) + uint64_t{1}) : static_cast<uint64_t>(nSatoshisPerK)};
    const uint64_t q{abs_rate / 1000};
    const uint64_t r{abs_rate % 1000};
    const uint64_t size{num_bytes};
    // r < 1000 and size <= UINT32_MAX, so r * size + 999 fits in uint64_t.
    // For positive rates ceil(a*n/1000); for negative rates ceil(-a*n/1000) == -floor(a*n/1000).
    const uint64_t rem{negative ? ((r * size) / 1000) : ((r * size + 999) / 1000)};
    constexpr uint64_t max_money{static_cast<uint64_t>(MAX_MONEY)};

    if (q > (max_money - rem) / size) {
        return std::nullopt;
    }

    CAmount nFee{static_cast<CAmount>(q * size + rem)};
    if (negative) {
        nFee = -nFee;
    }

    if (nFee == 0) {
        nFee = negative ? CAmount{-1} : CAmount{1};
    }

    return nFee;
}

CAmount CFeeRate::GetFee(uint32_t num_bytes) const
{
    if (const auto fee = GetFeeChecked(num_bytes)) {
        return *fee;
    }
    return nSatoshisPerK < 0 ? -MAX_MONEY : MAX_MONEY;
}

std::string CFeeRate::ToString(const FeeEstimateMode& fee_estimate_mode) const
{
    switch (fee_estimate_mode) {
    case FeeEstimateMode::SAT_VB: return strprintf("%d.%03d %s/vB", nSatoshisPerK / 1000, nSatoshisPerK % 1000, CURRENCY_ATOM);
    default:                      return strprintf("%d.%08d %s/kvB", nSatoshisPerK / COIN, nSatoshisPerK % COIN, CURRENCY_UNIT);
    }
}
