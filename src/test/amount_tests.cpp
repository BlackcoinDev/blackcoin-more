// Copyright (c) 2016-2021 The Bitcoin Core developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#include <consensus/amount.h>
#include <consensus/consensus.h>
#include <policy/feerate.h>
#include <validation.h>

#include <limits>
#include <optional>

#include <boost/test/unit_test.hpp>

BOOST_AUTO_TEST_SUITE(amount_tests)

BOOST_AUTO_TEST_CASE(MoneyRangeTest)
{
    BOOST_CHECK_EQUAL(MoneyRange(CAmount(-1)), false);
    BOOST_CHECK_EQUAL(MoneyRange(CAmount(0)), true);
    BOOST_CHECK_EQUAL(MoneyRange(CAmount(1)), true);
    BOOST_CHECK_EQUAL(MoneyRange(MAX_MONEY), true);
    // Use uint64_t to avoid signed overflow warning when MAX_MONEY is at type limit
    BOOST_CHECK_EQUAL(MoneyRange(static_cast<CAmount>(static_cast<uint64_t>(MAX_MONEY) + 1)), false);
}

BOOST_AUTO_TEST_CASE(GetFeeTest)
{
    CFeeRate feeRate, altFeeRate;

    feeRate = CFeeRate(0);
    // Must always return 0
    BOOST_CHECK_EQUAL(feeRate.GetFee(0), CAmount(0));
    BOOST_CHECK_EQUAL(feeRate.GetFee(1e5), CAmount(0));

    feeRate = CFeeRate(1000);
    // Must always just return the arg
    BOOST_CHECK_EQUAL(feeRate.GetFee(0), CAmount(0));
    BOOST_CHECK_EQUAL(feeRate.GetFee(1), CAmount(1));
    BOOST_CHECK_EQUAL(feeRate.GetFee(121), CAmount(121));
    BOOST_CHECK_EQUAL(feeRate.GetFee(999), CAmount(999));
    BOOST_CHECK_EQUAL(feeRate.GetFee(1e3), CAmount(1e3));
    BOOST_CHECK_EQUAL(feeRate.GetFee(9e3), CAmount(9e3));

    feeRate = CFeeRate(-1000);
    // Must always just return -1 * arg
    BOOST_CHECK_EQUAL(feeRate.GetFee(0), CAmount(0));
    BOOST_CHECK_EQUAL(feeRate.GetFee(1), CAmount(-1));
    BOOST_CHECK_EQUAL(feeRate.GetFee(121), CAmount(-121));
    BOOST_CHECK_EQUAL(feeRate.GetFee(999), CAmount(-999));
    BOOST_CHECK_EQUAL(feeRate.GetFee(1e3), CAmount(-1e3));
    BOOST_CHECK_EQUAL(feeRate.GetFee(9e3), CAmount(-9e3));

    feeRate = CFeeRate(123);
    // Rounds up the result, if not integer
    BOOST_CHECK_EQUAL(feeRate.GetFee(0), CAmount(0));
    BOOST_CHECK_EQUAL(feeRate.GetFee(8), CAmount(1)); // Special case: returns 1 instead of 0
    BOOST_CHECK_EQUAL(feeRate.GetFee(9), CAmount(2));
    BOOST_CHECK_EQUAL(feeRate.GetFee(121), CAmount(15));
    BOOST_CHECK_EQUAL(feeRate.GetFee(122), CAmount(16));
    BOOST_CHECK_EQUAL(feeRate.GetFee(999), CAmount(123));
    BOOST_CHECK_EQUAL(feeRate.GetFee(1e3), CAmount(123));
    BOOST_CHECK_EQUAL(feeRate.GetFee(9e3), CAmount(1107));

    feeRate = CFeeRate(-123);
    // Truncates the result, if not integer
    BOOST_CHECK_EQUAL(feeRate.GetFee(0), CAmount(0));
    BOOST_CHECK_EQUAL(feeRate.GetFee(8), CAmount(-1)); // Special case: returns -1 instead of 0
    BOOST_CHECK_EQUAL(feeRate.GetFee(9), CAmount(-1));

    // check alternate constructor
    feeRate = CFeeRate(1000);
    altFeeRate = CFeeRate(feeRate);
    BOOST_CHECK_EQUAL(feeRate.GetFee(100), altFeeRate.GetFee(100));

    // Check full constructor
    BOOST_CHECK(CFeeRate(CAmount(-1), 0) == CFeeRate(0));
    BOOST_CHECK(CFeeRate(CAmount(0), 0) == CFeeRate(0));
    BOOST_CHECK(CFeeRate(CAmount(1), 0) == CFeeRate(0));
    // default value
    BOOST_CHECK(CFeeRate(CAmount(-1), 1000) == CFeeRate(-1));
    BOOST_CHECK(CFeeRate(CAmount(0), 1000) == CFeeRate(0));
    BOOST_CHECK(CFeeRate(CAmount(1), 1000) == CFeeRate(1));
    // lost precision (can only resolve satoshis per kB)
    BOOST_CHECK(CFeeRate(CAmount(1), 1001) == CFeeRate(0));
    BOOST_CHECK(CFeeRate(CAmount(2), 1001) == CFeeRate(1));
    // some more integer checks
    BOOST_CHECK(CFeeRate(CAmount(26), 789) == CFeeRate(32));
    BOOST_CHECK(CFeeRate(CAmount(27), 789) == CFeeRate(34));
    // Maximum size in bytes, should not crash
    BOOST_CHECK_EQUAL(CFeeRate(MAX_MONEY, std::numeric_limits<uint32_t>::max()).GetFeePerK(), CAmount(2147483648499));

    // Constructor overflow protection and boundary checks (avoid nFeePaid * 1000 overflow)
    constexpr CAmount int64_min{std::numeric_limits<CAmount>::min()};
    BOOST_CHECK(CFeeRate(MAX_MONEY, 1000) == CFeeRate(MAX_MONEY));
    BOOST_CHECK(CFeeRate(MAX_MONEY, 999) == CFeeRate(MAX_MONEY));
    BOOST_CHECK(CFeeRate(CAmount(18446744073809552), 1000) == CFeeRate(CAmount(18446744073809552)));
    BOOST_CHECK(CFeeRate(MAX_MONEY / 1000, 1) == CFeeRate((MAX_MONEY / 1000) * 1000));
    BOOST_CHECK(CFeeRate(MAX_MONEY / 1000 + 1, 1) == CFeeRate(MAX_MONEY));
    BOOST_CHECK(CFeeRate(int64_min, 0) == CFeeRate(0));
    BOOST_CHECK(CFeeRate(int64_min, 1000) == CFeeRate(-MAX_MONEY));
    BOOST_CHECK(CFeeRate(int64_min, 999) == CFeeRate(-MAX_MONEY));
    BOOST_CHECK(CFeeRate(-MAX_MONEY, 1000) == CFeeRate(-MAX_MONEY));
    BOOST_CHECK(CFeeRate(MAX_MONEY, 1000000) == CFeeRate(MAX_MONEY / 1000));

    // GetFeeChecked() and saturated GetFee() boundary checks for MAX_MONEY and INT64_MIN
    const CFeeRate max_rate(MAX_MONEY);
    BOOST_CHECK_EQUAL(max_rate.GetFeeChecked(0).value(), CAmount(0));
    BOOST_CHECK_EQUAL(max_rate.GetFeeChecked(1).value(), CAmount(9223372036854776));
    BOOST_CHECK_EQUAL(max_rate.GetFeeChecked(2).value(), CAmount(18446744073709552));
    BOOST_CHECK_EQUAL(max_rate.GetFeeChecked(1000).value(), MAX_MONEY);
    BOOST_CHECK(!max_rate.GetFeeChecked(1001).has_value());
    BOOST_CHECK_EQUAL(max_rate.GetFee(0), CAmount(0));
    BOOST_CHECK_EQUAL(max_rate.GetFee(1), CAmount(9223372036854776));
    BOOST_CHECK_EQUAL(max_rate.GetFee(2), CAmount(18446744073709552));
    BOOST_CHECK_EQUAL(max_rate.GetFee(1000), MAX_MONEY);
    BOOST_CHECK_EQUAL(max_rate.GetFee(1001), MAX_MONEY);

    const CFeeRate min_rate(int64_min);
    BOOST_CHECK_EQUAL(min_rate.GetFeeChecked(0).value(), CAmount(0));
    BOOST_CHECK_EQUAL(min_rate.GetFeeChecked(1).value(), CAmount(-9223372036854775));
    BOOST_CHECK_EQUAL(min_rate.GetFeeChecked(2).value(), CAmount(-18446744073709551));
    BOOST_CHECK(!min_rate.GetFeeChecked(1000).has_value());
    BOOST_CHECK(!min_rate.GetFeeChecked(1001).has_value());
    BOOST_CHECK_EQUAL(min_rate.GetFee(1000), -MAX_MONEY);
    BOOST_CHECK_EQUAL(min_rate.GetFee(1001), -MAX_MONEY);

    // Negative rounding matches std::ceil(-a * n / 1000) with 0 -> -1 special case
    BOOST_CHECK_EQUAL(CFeeRate(-123).GetFeeChecked(0).value(), CAmount(0));
    BOOST_CHECK_EQUAL(CFeeRate(-123).GetFeeChecked(8).value(), CAmount(-1));
    BOOST_CHECK_EQUAL(CFeeRate(-123).GetFeeChecked(9).value(), CAmount(-1));
    BOOST_CHECK_EQUAL(CFeeRate(-123).GetFeeChecked(122).value(), CAmount(-15));
    BOOST_CHECK_EQUAL(CFeeRate(-1000).GetFeeChecked(121).value(), CAmount(-121));

    // Consensus minimum fee rate equivalence (TX_FEE_PER_KB == 100000 sat/kvB -> 100 * nBytes)
    const CFeeRate consensus_rate(TX_FEE_PER_KB);
    for (const uint32_t size : {0U, 100U, 101U, 1000U, MAX_BLOCK_WEIGHT / WITNESS_SCALE_FACTOR, std::numeric_limits<uint32_t>::max()}) {
        const CAmount expected{static_cast<CAmount>(size) * 100};
        BOOST_CHECK_EQUAL(consensus_rate.GetFeeChecked(size).value(), expected);
        BOOST_CHECK_EQUAL(consensus_rate.GetFee(size), expected);
    }

    // check multiplication operator
    // check multiplying by zero
    feeRate = CFeeRate(1000);
    BOOST_CHECK(0 * feeRate == CFeeRate(0));
    BOOST_CHECK(feeRate * 0 == CFeeRate(0));
    // check multiplying by a positive integer
    BOOST_CHECK(3 * feeRate == CFeeRate(3000));
    BOOST_CHECK(feeRate * 3 == CFeeRate(3000));
    // check multiplying by a negative integer
    BOOST_CHECK(-3 * feeRate == CFeeRate(-3000));
    BOOST_CHECK(feeRate * -3 == CFeeRate(-3000));
    // check commutativity
    BOOST_CHECK(2 * feeRate == feeRate * 2);
    // check with large numbers
    int largeNumber = 1000000;
    BOOST_CHECK(largeNumber * feeRate == feeRate * largeNumber);
    // check boundary values
    int maxInt = std::numeric_limits<int>::max();
    feeRate = CFeeRate(maxInt);
    BOOST_CHECK(feeRate * 2 == CFeeRate(static_cast<int64_t>(maxInt) * 2));
    BOOST_CHECK(2 * feeRate == CFeeRate(static_cast<int64_t>(maxInt) * 2));
    // check with zero fee rate
    feeRate = CFeeRate(0);
    BOOST_CHECK(feeRate * 5 == CFeeRate(0));
    BOOST_CHECK(5 * feeRate == CFeeRate(0));
}

BOOST_AUTO_TEST_CASE(BinaryOperatorTest)
{
    CFeeRate a, b;
    a = CFeeRate(1);
    b = CFeeRate(2);
    BOOST_CHECK(a < b);
    BOOST_CHECK(b > a);
    BOOST_CHECK(a == a);
    BOOST_CHECK(a <= b);
    BOOST_CHECK(a <= a);
    BOOST_CHECK(b >= a);
    BOOST_CHECK(b >= b);
    // a should be 0.00000002 BLK/kvB now
    a += a;
    BOOST_CHECK(a == b);

    // CFeeRate operator+= and operator* saturate instead of signed-overflow UB.
    CFeeRate max_rate{MAX_MONEY};
    max_rate += CFeeRate{1};
    BOOST_CHECK_EQUAL(max_rate.GetFeePerK(), MAX_MONEY);

    CFeeRate min_rate{std::numeric_limits<CAmount>::min()};
    min_rate += CFeeRate{-1};
    BOOST_CHECK_EQUAL(min_rate.GetFeePerK(), std::numeric_limits<CAmount>::min());

    BOOST_CHECK_EQUAL((CFeeRate{MAX_MONEY} * 2).GetFeePerK(), MAX_MONEY);
    BOOST_CHECK_EQUAL((2 * CFeeRate{MAX_MONEY}).GetFeePerK(), MAX_MONEY);
    BOOST_CHECK_EQUAL((CFeeRate{MAX_MONEY} * -1).GetFeePerK(), -MAX_MONEY);
    BOOST_CHECK_EQUAL((CFeeRate{std::numeric_limits<CAmount>::min()} * -1).GetFeePerK(), MAX_MONEY);
    BOOST_CHECK_EQUAL((CFeeRate{std::numeric_limits<CAmount>::min()} * 2).GetFeePerK(), std::numeric_limits<CAmount>::min());
    BOOST_CHECK_EQUAL((CFeeRate{MAX_MONEY} * 0).GetFeePerK(), 0);
}

BOOST_AUTO_TEST_CASE(ToStringTest)
{
    CFeeRate feeRate;
    feeRate = CFeeRate(1);
    BOOST_CHECK_EQUAL(feeRate.ToString(), "0.00000001 BLK/kvB");
    BOOST_CHECK_EQUAL(feeRate.ToString(FeeEstimateMode::BTC_KVB), "0.00000001 BLK/kvB");
    BOOST_CHECK_EQUAL(feeRate.ToString(FeeEstimateMode::SAT_VB), "0.001 sat/vB");
}

BOOST_AUTO_TEST_SUITE_END()
