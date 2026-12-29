// Copyright (c) 2012-2021 The Bitcoin Core developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#include <compressor.h>
#include <consensus/amount.h>
#include <script/script.h>
#include <serialize.h>
#include <streams.h>
#include <test/util/random.h>
#include <test/util/setup_common.h>
#include <util/strencodings.h>

#include <cstdint>
#include <limits>

#include <boost/test/unit_test.hpp>

// amounts 0.00000001 .. 0.00100000
#define NUM_MULTIPLES_UNIT 100000

// amounts 0.01 .. 100.00
#define NUM_MULTIPLES_CENT 10000

// amounts 1 .. 10000
#define NUM_MULTIPLES_1BTC 10000

// amounts 50 .. 21000000
#define NUM_MULTIPLES_50BTC 420000

BOOST_FIXTURE_TEST_SUITE(compress_tests, BasicTestingSetup)

bool static TestEncode(uint64_t in) {
    return in == DecompressAmount(CompressAmount(in));
}

bool static TestDecode(uint64_t in) {
    return in == CompressAmount(DecompressAmount(in));
}

bool static TestPair(uint64_t dec, uint64_t enc) {
    return CompressAmount(dec) == enc &&
           DecompressAmount(enc) == dec;
}

BOOST_AUTO_TEST_CASE(compress_amounts)
{
    BOOST_CHECK(TestPair(            0,       0x0));
    BOOST_CHECK(TestPair(            1,       0x1));
    BOOST_CHECK(TestPair(         CENT,       0x7));
    BOOST_CHECK(TestPair(         COIN,       0x9));
    BOOST_CHECK(TestPair(      50*COIN,      0x32));
    BOOST_CHECK(TestPair(21000000*COIN, 0x1406f40));

    for (uint64_t i = 1; i <= NUM_MULTIPLES_UNIT; i++)
        BOOST_CHECK(TestEncode(i));

    for (uint64_t i = 1; i <= NUM_MULTIPLES_CENT; i++)
        BOOST_CHECK(TestEncode(i * CENT));

    for (uint64_t i = 1; i <= NUM_MULTIPLES_1BTC; i++)
        BOOST_CHECK(TestEncode(i * COIN));

    for (uint64_t i = 1; i <= NUM_MULTIPLES_50BTC; i++)
        BOOST_CHECK(TestEncode(i * 50 * COIN));

    for (uint64_t i = 0; i < 100000; i++)
        BOOST_CHECK(TestDecode(i));
}

BOOST_AUTO_TEST_CASE(compress_amounts_escape_and_bounds)
{
    // Exact e = 0 overflow boundary for uint64_t legacy CompressAmount().
    constexpr uint64_t last_legacy_e0{2'049'638'230'412'172'402ULL};
    constexpr uint64_t first_escaped_e0{2'049'638'230'412'172'403ULL};
    // Multiple of 10 at e = 1 still fits in legacy uint64_t encoding.
    constexpr uint64_t legacy_e1{2'049'638'230'412'172'410ULL};
    // Arbitrary uint64_t max (ends in 5, so takes the e = 0 overflow path).
    constexpr uint64_t max_u64{std::numeric_limits<uint64_t>::max()};

    // Verify TryCompressAmount() boundaries across e = 0 and e = 1.
    const auto enc_last_legacy = TryCompressAmount(last_legacy_e0);
    BOOST_REQUIRE(enc_last_legacy.has_value());
    BOOST_CHECK(*enc_last_legacy != AMOUNT_COMPRESSION_ESCAPE);
    BOOST_CHECK_EQUAL(DecompressAmount(*enc_last_legacy), last_legacy_e0);
    BOOST_CHECK_EQUAL(CompressAmount(last_legacy_e0), *enc_last_legacy);

    BOOST_CHECK(!TryCompressAmount(first_escaped_e0).has_value());
    BOOST_CHECK_EQUAL(CompressAmount(first_escaped_e0), AMOUNT_COMPRESSION_ESCAPE);

    const auto enc_legacy_e1 = TryCompressAmount(legacy_e1);
    BOOST_REQUIRE(enc_legacy_e1.has_value());
    BOOST_CHECK(*enc_legacy_e1 != AMOUNT_COMPRESSION_ESCAPE);
    BOOST_CHECK_EQUAL(DecompressAmount(*enc_legacy_e1), legacy_e1);

    // Exercise the e = 9 legacy branch (for any uint64_t input, n / 10^9 cannot overflow
    // 1 + (n - 1)*10 + 9 = 10*n in uint64_t, and e = 9 outputs are always 0 mod 10 != 5).
    for (const uint64_t val_e9 : {1'000'000'000ULL,
                                  1'000'000'000'000'000'000ULL,
                                  9'000'000'000'000'000'000ULL,
                                  18'000'000'000'000'000'000ULL}) {
        const auto enc_e9 = TryCompressAmount(val_e9);
        BOOST_REQUIRE(enc_e9.has_value());
        BOOST_CHECK(*enc_e9 != AMOUNT_COMPRESSION_ESCAPE);
        BOOST_CHECK_EQUAL(*enc_e9 % 10, 0U);
        BOOST_CHECK_EQUAL(DecompressAmount(*enc_e9), val_e9);
        BOOST_CHECK_EQUAL(CompressAmount(val_e9), *enc_e9);
    }

    BOOST_CHECK(!TryCompressAmount(static_cast<uint64_t>(MAX_MONEY) - 1).has_value());
    BOOST_CHECK(!TryCompressAmount(static_cast<uint64_t>(MAX_MONEY)).has_value());
    BOOST_CHECK(!TryCompressAmount(max_u64).has_value());

    // In C++ uint64_t, DecompressAmount(UINT64_MAX) wraps mod 2^64 (to 2,049,638,230,412,174,624);
    // verify the real invariant that no valid uint64_t amount round-trips to AMOUNT_COMPRESSION_ESCAPE.
    const auto wrapped_escape_roundtrip = TryCompressAmount(DecompressAmount(AMOUNT_COMPRESSION_ESCAPE));
    BOOST_CHECK(!wrapped_escape_roundtrip.has_value() || *wrapped_escape_roundtrip != AMOUNT_COMPRESSION_ESCAPE);

    // Legacy amounts must serialize byte-identically to raw VARINT(CompressAmount(val)).
    for (const CAmount val : {CAmount{0}, CAmount{1}, CENT, COIN, 50 * COIN, 21'000'000 * COIN,
                              static_cast<CAmount>(last_legacy_e0), static_cast<CAmount>(legacy_e1)}) {
        DataStream actual{};
        DataStream expected{};
        actual << Using<AmountCompression>(val);
        expected << VARINT(CompressAmount(static_cast<uint64_t>(val)));
        BOOST_CHECK_EQUAL(HexStr(actual), HexStr(expected));

        CAmount decoded{-1};
        actual >> Using<AmountCompression>(decoded);
        BOOST_CHECK_EQUAL(decoded, val);
        BOOST_CHECK(actual.empty());
    }

    // Overflowing amounts use VARINT(AMOUNT_COMPRESSION_ESCAPE) + VARINT(raw) and round-trip losslessly.
    for (const CAmount val : {static_cast<CAmount>(first_escaped_e0),
                              MAX_MONEY - 1,
                              MAX_MONEY}) {
        DataStream actual{};
        DataStream expected{};
        actual << Using<AmountCompression>(val);
        expected << VARINT(AMOUNT_COMPRESSION_ESCAPE) << VARINT(static_cast<uint64_t>(val));
        BOOST_CHECK_EQUAL(HexStr(actual), HexStr(expected));

        CAmount decoded{-1};
        actual >> Using<AmountCompression>(decoded);
        BOOST_CHECK_EQUAL(decoded, val);
        BOOST_CHECK(actual.empty());
    }

    // Verify arbitrary uint64_t escaped round-trip (above MAX_MONEY).
    DataStream ds_u64{};
    ds_u64 << Using<AmountCompression>(max_u64);
    uint64_t decoded_u64{0};
    ds_u64 >> Using<AmountCompression>(decoded_u64);
    BOOST_CHECK_EQUAL(decoded_u64, max_u64);
    BOOST_CHECK(ds_u64.empty());
}

BOOST_AUTO_TEST_CASE(compress_script_to_ckey_id)
{
    // case CKeyID
    CKey key = GenerateRandomKey();
    CPubKey pubkey = key.GetPubKey();

    CScript script = CScript() << OP_DUP << OP_HASH160 << ToByteVector(pubkey.GetID()) << OP_EQUALVERIFY << OP_CHECKSIG;
    BOOST_CHECK_EQUAL(script.size(), 25U);

    CompressedScript out;
    bool done = CompressScript(script, out);
    BOOST_CHECK_EQUAL(done, true);

    // Check compressed script
    BOOST_CHECK_EQUAL(out.size(), 21U);
    BOOST_CHECK_EQUAL(out[0], 0x00);
    BOOST_CHECK_EQUAL(memcmp(out.data() + 1, script.data() + 3, 20), 0); // compare the 20 relevant chars of the CKeyId in the script
}

BOOST_AUTO_TEST_CASE(compress_script_to_cscript_id)
{
    // case CScriptID
    CScript script, redeemScript;
    script << OP_HASH160 << ToByteVector(CScriptID(redeemScript)) << OP_EQUAL;
    BOOST_CHECK_EQUAL(script.size(), 23U);

    CompressedScript out;
    bool done = CompressScript(script, out);
    BOOST_CHECK_EQUAL(done, true);

    // Check compressed script
    BOOST_CHECK_EQUAL(out.size(), 21U);
    BOOST_CHECK_EQUAL(out[0], 0x01);
    BOOST_CHECK_EQUAL(memcmp(out.data() + 1, script.data() + 2, 20), 0); // compare the 20 relevant chars of the CScriptId in the script
}

BOOST_AUTO_TEST_CASE(compress_script_to_compressed_pubkey_id)
{
    CKey key = GenerateRandomKey(); // case compressed PubKeyID

    CScript script = CScript() << ToByteVector(key.GetPubKey()) << OP_CHECKSIG; // COMPRESSED_PUBLIC_KEY_SIZE (33)
    BOOST_CHECK_EQUAL(script.size(), 35U);

    CompressedScript out;
    bool done = CompressScript(script, out);
    BOOST_CHECK_EQUAL(done, true);

    // Check compressed script
    BOOST_CHECK_EQUAL(out.size(), 33U);
    BOOST_CHECK_EQUAL(memcmp(out.data(), script.data() + 1, 1), 0);
    BOOST_CHECK_EQUAL(memcmp(out.data() + 1, script.data() + 2, 32), 0); // compare the 32 chars of the compressed CPubKey
}

BOOST_AUTO_TEST_CASE(compress_script_to_uncompressed_pubkey_id)
{
    CKey key = GenerateRandomKey(/*compressed=*/false); // case uncompressed PubKeyID
    CScript script =  CScript() << ToByteVector(key.GetPubKey()) << OP_CHECKSIG; // PUBLIC_KEY_SIZE (65)
    BOOST_CHECK_EQUAL(script.size(), 67U);                   // 1 char code + 65 char pubkey + OP_CHECKSIG

    CompressedScript out;
    bool done = CompressScript(script, out);
    BOOST_CHECK_EQUAL(done, true);

    // Check compressed script
    BOOST_CHECK_EQUAL(out.size(), 33U);
    BOOST_CHECK_EQUAL(memcmp(out.data() + 1, script.data() + 2, 32), 0); // first 32 chars of CPubKey are copied into out[1:]
    BOOST_CHECK_EQUAL(out[0], 0x04 | (script[65] & 0x01)); // least significant bit (lsb) of last char of pubkey is mapped into out[0]
}

BOOST_AUTO_TEST_CASE(compress_p2pk_scripts_not_on_curve)
{
    XOnlyPubKey x_not_on_curve;
    do {
        x_not_on_curve = XOnlyPubKey(g_insecure_rand_ctx.randbytes(32));
    } while (x_not_on_curve.IsFullyValid());

    // Check that P2PK script with uncompressed pubkey [=> OP_PUSH65 <0x04 .....> OP_CHECKSIG]
    // which is not fully valid (i.e. point is not on curve) can't be compressed
    std::vector<unsigned char> pubkey_raw(65, 0);
    pubkey_raw[0] = 4;
    std::copy(x_not_on_curve.begin(), x_not_on_curve.end(), &pubkey_raw[1]);
    CPubKey pubkey_not_on_curve(pubkey_raw);
    assert(pubkey_not_on_curve.IsValid());
    assert(!pubkey_not_on_curve.IsFullyValid());
    CScript script = CScript() << ToByteVector(pubkey_not_on_curve) << OP_CHECKSIG;
    BOOST_CHECK_EQUAL(script.size(), 67U);

    CompressedScript out;
    bool done = CompressScript(script, out);
    BOOST_CHECK_EQUAL(done, false);

    // Check that compressed P2PK script with uncompressed pubkey that is not fully
    // valid (i.e. x coordinate of the pubkey is not on curve) can't be decompressed
    CompressedScript compressed_script(x_not_on_curve.begin(), x_not_on_curve.end());
    for (unsigned int compression_id : {4, 5}) {
        CScript uncompressed_script;
        bool success = DecompressScript(uncompressed_script, compression_id, compressed_script);
        BOOST_CHECK_EQUAL(success, false);
    }
}

BOOST_AUTO_TEST_SUITE_END()
