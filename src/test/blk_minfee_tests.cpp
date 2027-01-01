// Copyright (c) 2018-2023 The Blackcoin More developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#include <boost/test/unit_test.hpp>

#include <chainparams.h>
#include <consensus/tx_verify.h>

#include <cstdint>
#include <limits>

BOOST_AUTO_TEST_SUITE(minfee_tests)

BOOST_AUTO_TEST_CASE(minfee_test)
{
    SelectParams(ChainType::MAIN);
    const Consensus::Params& consensus = Params().GetConsensus();

    // Check minimum fees before V3_1 fork (DEFAULT_MIN_RELAY_TX_FEE = 100000 sat/kvB = 100 sat/B)
    BOOST_CHECK_EQUAL(GetMinFee(0, 0, consensus), 0);
    BOOST_CHECK_EQUAL(GetMinFee(99, 0, consensus), 9900);
    BOOST_CHECK_EQUAL(GetMinFee(100, 0, consensus), 10000);
    BOOST_CHECK_EQUAL(GetMinFee(101, 0, consensus), 10100);
    BOOST_CHECK_EQUAL(GetMinFee(10000, 0, consensus), 1000000);

    BOOST_CHECK_EQUAL(GetMinFee(std::numeric_limits<uint32_t>::max(), 0, consensus), CAmount{429496729500});
    if constexpr (sizeof(size_t) > sizeof(uint32_t)) {
        BOOST_CHECK_EQUAL(GetMinFee(size_t{std::numeric_limits<uint32_t>::max()} + 1, 0, consensus), MAX_MONEY);
        BOOST_CHECK_EQUAL(GetMinFee(std::numeric_limits<size_t>::max(), 0, consensus), MAX_MONEY);
    }

    // Check minimum fees after V3_1 fork
    BOOST_CHECK_EQUAL(GetMinFee(0, consensus.nProtocolV3_1Time + 1, consensus), 10000);
    BOOST_CHECK_EQUAL(GetMinFee(99, consensus.nProtocolV3_1Time + 1, consensus), 10000);
    BOOST_CHECK_EQUAL(GetMinFee(100, consensus.nProtocolV3_1Time + 1, consensus), 10000);
    BOOST_CHECK_EQUAL(GetMinFee(101, consensus.nProtocolV3_1Time + 1, consensus), 10100);
    BOOST_CHECK_EQUAL(GetMinFee(10000, consensus.nProtocolV3_1Time + 1, consensus), 1000000);

    BOOST_CHECK_EQUAL(GetMinFee(std::numeric_limits<uint32_t>::max(), consensus.nProtocolV3_1Time + 1, consensus), CAmount{429496729500});
    if constexpr (sizeof(size_t) > sizeof(uint32_t)) {
        BOOST_CHECK_EQUAL(GetMinFee(size_t{std::numeric_limits<uint32_t>::max()} + 1, consensus.nProtocolV3_1Time + 1, consensus), MAX_MONEY);
        BOOST_CHECK_EQUAL(GetMinFee(std::numeric_limits<size_t>::max(), consensus.nProtocolV3_1Time + 1, consensus), MAX_MONEY);
    }
}

BOOST_AUTO_TEST_SUITE_END()
