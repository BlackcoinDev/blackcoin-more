// Copyright (c) 2009-2010 Satoshi Nakamoto
// Copyright (c) 2009-2022 The Bitcoin Core developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#ifndef BITCOIN_POLICY_FEERATE_H
#define BITCOIN_POLICY_FEERATE_H

#include <consensus/amount.h>
#include <serialize.h>
#include <util/overflow.h>

#include <cstdint>
#include <limits>
#include <optional>
#include <string>
#include <type_traits>

const std::string CURRENCY_UNIT = "BLK"; // One formatted unit
const std::string CURRENCY_ATOM = "sat"; // One indivisible minimum value unit

/* Used to determine type of fee estimation requested */
enum class FeeEstimateMode {
    UNSET,        //!< Use default settings based on other criteria
    ECONOMICAL,   //!< Force estimateSmartFee to use non-conservative estimates
    CONSERVATIVE, //!< Force estimateSmartFee to use conservative estimates
    BTC_KVB,      //!< Use BTC/kvB fee rate unit
    SAT_VB,       //!< Use sat/vB fee rate unit
};

/**
 * Fee rate in satoshis per kilovirtualbyte: CAmount / kvB
 */
class CFeeRate
{
private:
    /** Fee rate in sat/kvB (satoshis per 1000 virtualbytes) */
    CAmount nSatoshisPerK;

public:
    /** Fee rate of 0 satoshis per kvB */
    CFeeRate() : nSatoshisPerK(0) { }
    template<std::integral I> // Disallow silent float -> int conversion
    explicit CFeeRate(const I _nSatoshisPerK): nSatoshisPerK(_nSatoshisPerK) {
    }

    /**
     * Construct a fee rate from a fee in satoshis and a vsize in vB.
     *
     */
    CFeeRate(const CAmount& nFeePaid, uint32_t num_bytes);

    /**
     * Return the fee in satoshis for the given vsize in vbytes, or std::nullopt
     * if the result cannot be represented in [-MAX_MONEY, MAX_MONEY].
     * If the calculated fee would have fractional satoshis, then the
     * returned fee will always be rounded up to the nearest satoshi.
     */
    std::optional<CAmount> GetFeeChecked(uint32_t num_bytes) const;

    /**
     * Return the fee in satoshis for the given vsize in vbytes.
     * If the calculated fee would have fractional satoshis, then the
     * returned fee will always be rounded up to the nearest satoshi.
     * Out-of-range results saturate to [-MAX_MONEY, MAX_MONEY].
     */
    CAmount GetFee(uint32_t num_bytes) const;

    /**
     * Return the fee in satoshis for a vsize of 1000 vbytes
     */
    CAmount GetFeePerK() const { return nSatoshisPerK; }
    friend bool operator<(const CFeeRate& a, const CFeeRate& b) { return a.nSatoshisPerK < b.nSatoshisPerK; }
    friend bool operator>(const CFeeRate& a, const CFeeRate& b) { return a.nSatoshisPerK > b.nSatoshisPerK; }
    friend bool operator==(const CFeeRate& a, const CFeeRate& b) { return a.nSatoshisPerK == b.nSatoshisPerK; }
    friend bool operator<=(const CFeeRate& a, const CFeeRate& b) { return a.nSatoshisPerK <= b.nSatoshisPerK; }
    friend bool operator>=(const CFeeRate& a, const CFeeRate& b) { return a.nSatoshisPerK >= b.nSatoshisPerK; }
    friend bool operator!=(const CFeeRate& a, const CFeeRate& b) { return a.nSatoshisPerK != b.nSatoshisPerK; }
    CFeeRate& operator+=(const CFeeRate& a) { nSatoshisPerK = SaturatingAdd(nSatoshisPerK, a.nSatoshisPerK); return *this; }
    std::string ToString(const FeeEstimateMode& fee_estimate_mode = FeeEstimateMode::BTC_KVB) const;
    friend CFeeRate operator*(const CFeeRate& f, int a) { return CFeeRate(SaturatingMul(f.nSatoshisPerK, a)); }
    friend CFeeRate operator*(int a, const CFeeRate& f) { return CFeeRate(SaturatingMul(f.nSatoshisPerK, a)); }

    SERIALIZE_METHODS(CFeeRate, obj) { READWRITE(obj.nSatoshisPerK); }

private:
    static CAmount SaturatingMul(const CAmount fee, const int a) noexcept
    {
        if (fee == 0 || a == 0) return 0;
        const int64_t mult{a};
        constexpr CAmount max_amt{std::numeric_limits<CAmount>::max()};
        constexpr CAmount min_amt{std::numeric_limits<CAmount>::min()};
        if (fee > 0) {
            if (mult > 0) {
                return fee > max_amt / mult ? max_amt : fee * mult;
            }
            return mult < min_amt / fee ? min_amt : fee * mult;
        }
        if (mult > 0) {
            return fee < min_amt / mult ? min_amt : fee * mult;
        }
        if (fee == min_amt || mult < max_amt / fee) {
            return max_amt;
        }
        return fee * mult;
    }
};

#endif // BITCOIN_POLICY_FEERATE_H
