// Copyright (c) 2020-2022 The Bitcoin Core developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#include <chainparams.h>
#include <coins.h>
#include <crypto/muhash.h>
#include <index/coinstatsindex.h>
#include <interfaces/chain.h>
#include <kernel/coinstats.h>
#include <primitives/transaction.h>
#include <script/script.h>
#include <test/util/index.h>
#include <test/util/setup_common.h>
#include <test/util/validation.h>
#include <uint256.h>
#include <validation.h>
#include <validationinterface.h>

#include <boost/test/unit_test.hpp>

BOOST_AUTO_TEST_SUITE(coinstatsindex_tests)

BOOST_FIXTURE_TEST_CASE(coinstatsindex_initial_sync, TestChain100Setup)
{
    CoinStatsIndex coin_stats_index{interfaces::MakeChain(m_node), 1 << 20, true};
    BOOST_REQUIRE(coin_stats_index.Init());

    const CBlockIndex* block_index;
    {
        LOCK(cs_main);
        block_index = m_node.chainman->ActiveChain().Tip();
    }

    // CoinStatsIndex should not be found before it is started.
    BOOST_CHECK(!coin_stats_index.LookUpStats(*block_index));

    // BlockUntilSyncedToCurrentChain should return false before CoinStatsIndex
    // is started.
    BOOST_CHECK(!coin_stats_index.BlockUntilSyncedToCurrentChain());

    BOOST_REQUIRE(coin_stats_index.StartBackgroundSync());

    IndexWaitSynced(coin_stats_index, *Assert(m_node.shutdown_signal));

    // Check that CoinStatsIndex works for genesis block.
    const CBlockIndex* genesis_block_index;
    {
        LOCK(cs_main);
        genesis_block_index = m_node.chainman->ActiveChain().Genesis();
    }
    BOOST_CHECK(coin_stats_index.LookUpStats(*genesis_block_index));

    // Check that CoinStatsIndex updates with new blocks.
    BOOST_CHECK(coin_stats_index.LookUpStats(*block_index));

    const CScript script_pub_key{CScript() << ToByteVector(coinbaseKey.GetPubKey()) << OP_CHECKSIG};
    std::vector<CMutableTransaction> noTxns;
    CreateAndProcessBlock(noTxns, script_pub_key);

    // Let the CoinStatsIndex to catch up again.
    BOOST_CHECK(coin_stats_index.BlockUntilSyncedToCurrentChain());

    const CBlockIndex* new_block_index;
    {
        LOCK(cs_main);
        new_block_index = m_node.chainman->ActiveChain().Tip();
    }
    BOOST_CHECK(coin_stats_index.LookUpStats(*new_block_index));

    BOOST_CHECK(block_index != new_block_index);

    // It is not safe to stop and destroy the index until it finishes handling
    // the last BlockConnected notification. The BlockUntilSyncedToCurrentChain()
    // call above is sufficient to ensure this, but the
    // SyncWithValidationInterfaceQueue() call below is also needed to ensure
    // TSAN always sees the test thread waiting for the notification thread, and
    // avoid potential false positive reports.
    m_node.validation_signals->SyncWithValidationInterfaceQueue();

    // Shutdown sequence (c.f. Shutdown() in init.cpp)
    coin_stats_index.Stop();
}

// Test shutdown between BlockConnected and ChainStateFlushed notifications,
// make sure index is not corrupted and is able to reload.
BOOST_FIXTURE_TEST_CASE(coinstatsindex_unclean_shutdown, TestChain100Setup)
{
    Chainstate& chainstate = Assert(m_node.chainman)->ActiveChainstate();
    const CChainParams& params = Params();
    {
        CoinStatsIndex index{interfaces::MakeChain(m_node), 1 << 20};
        BOOST_REQUIRE(index.Init());
        BOOST_REQUIRE(index.StartBackgroundSync());
        IndexWaitSynced(index, *Assert(m_node.shutdown_signal));
        std::shared_ptr<const CBlock> new_block;
        CBlockIndex* new_block_index = nullptr;
        {
            const CScript script_pub_key{CScript() << ToByteVector(coinbaseKey.GetPubKey()) << OP_CHECKSIG};
            const CBlock block = this->CreateBlock({}, script_pub_key, chainstate);

            new_block = std::make_shared<CBlock>(block);

            LOCK(cs_main);
            BlockValidationState state;
            BOOST_CHECK(CheckBlock(block, state, params.GetConsensus(), chainstate));
            BOOST_CHECK(m_node.chainman->AcceptBlock(new_block, state, &new_block_index, true, nullptr, nullptr, true));
            CCoinsViewCache view(&chainstate.CoinsTip());
            BOOST_CHECK(chainstate.ConnectBlock(block, state, new_block_index, view));
        }
        // Send block connected notification, then stop the index without
        // sending a chainstate flushed notification. Prior to #24138, this
        // would cause the index to be corrupted and fail to reload.
        ValidationInterfaceTest::BlockConnected(ChainstateRole::NORMAL, index, new_block, new_block_index);
        index.Stop();
    }

    {
        CoinStatsIndex index{interfaces::MakeChain(m_node), 1 << 20};
        BOOST_REQUIRE(index.Init());
        // Make sure the index can be loaded.
        BOOST_REQUIRE(index.StartBackgroundSync());
        index.Stop();
    }
}

// Test that ApplyCoinHash / RemoveCoinHash distinguish fCoinBase and fCoinStake
// while intentionally excluding nTime (which differs across v1/v2 txs and undo data).
BOOST_AUTO_TEST_CASE(coinstatsindex_coinstake_awareness)
{
    const CScript spk{CScript() << OP_TRUE};
    const CTxOut txout{COIN, spk};
    const COutPoint outpoint{Txid::FromUint256(uint256::ONE), 0};

    auto finalize_coin = [&](const Coin& coin) {
        MuHash3072 mh;
        kernel::ApplyCoinHash(mh, outpoint, coin);
        uint256 out;
        mh.Finalize(out);
        return out;
    };

    // Same outpoint, amount, script, and height, differing only by flags.
    const Coin coin_cb{txout, 100, /*fCoinBaseIn=*/true, /*fCoinStakeIn=*/false, /*nTimeIn=*/0};
    const Coin coin_cs{txout, 100, /*fCoinBaseIn=*/false, /*fCoinStakeIn=*/true, /*nTimeIn=*/0};
    const Coin coin_reg{txout, 100, /*fCoinBaseIn=*/false, /*fCoinStakeIn=*/false, /*nTimeIn=*/0};

    const uint256 hash_cb{finalize_coin(coin_cb)};
    const uint256 hash_cs{finalize_coin(coin_cs)};
    const uint256 hash_reg{finalize_coin(coin_reg)};

    BOOST_CHECK(hash_cb != hash_cs);
    BOOST_CHECK(hash_cb != hash_reg);
    BOOST_CHECK(hash_cs != hash_reg);

    // Same property holds at height 0.
    const Coin h0_cb{txout, 0, true, false, 0};
    const Coin h0_cs{txout, 0, false, true, 0};
    BOOST_CHECK(finalize_coin(h0_cb) != finalize_coin(h0_cs));

    // nTime must NOT affect the MuHash digest, and RemoveCoinHash with a
    // different nTime (e.g. v2 coin added in-memory vs loaded from undo data)
    // must cleanly cancel out back to the empty MuHash identity.
    const Coin coin_cs_timed{txout, 100, false, true, 1700000000};
    BOOST_CHECK_EQUAL(hash_cs, finalize_coin(coin_cs_timed));

    MuHash3072 empty_mh;
    uint256 empty_hash;
    empty_mh.Finalize(empty_hash);

    MuHash3072 roundtrip_mh;
    kernel::ApplyCoinHash(roundtrip_mh, outpoint, coin_cs_timed);
    kernel::RemoveCoinHash(roundtrip_mh, outpoint, coin_cs);
    uint256 roundtrip_hash;
    roundtrip_mh.Finalize(roundtrip_hash);
    BOOST_CHECK_EQUAL(roundtrip_hash, empty_hash);

    // Verify GetBogoSize accounts for 4 bytes of height + coinbase + coinstake.
    BOOST_CHECK_EQUAL(kernel::GetBogoSize(spk), 32 + 4 + 4 + 8 + 2 + spk.size());
}

// Test that BaseIndex does not commit ahead of the chainstate's last flushed
// block. If it did, a subsequent unclean shutdown could corrupt indexes with
// running state (e.g. coinstatsindex) because rolling back would require
// blocks that were never flushed to disk.
BOOST_FIXTURE_TEST_CASE(baseindex_no_commit_ahead_of_flush, TestChain100Setup)
{
    Chainstate& chainstate = Assert(m_node.chainman)->ActiveChainstate();
    auto sync_index = [&](bool do_flush, int expected_sync_height, int expected_commit_height) {
        CoinStatsIndex index{interfaces::MakeChain(m_node), /*n_cache_size=*/1 << 20};
        BOOST_REQUIRE(index.Init());
        index.Sync();
        if (do_flush) {
            chainstate.ForceFlushStateToDisk();
            m_node.validation_signals->SyncWithValidationInterfaceQueue();
        }
        BOOST_CHECK_EQUAL(index.GetSummary().best_block_height, expected_sync_height);
        index.Stop();
        // Reload index to see which block data was actually committed.
        BOOST_REQUIRE(index.Init());
        BOOST_CHECK_EQUAL(index.GetSummary().best_block_height, expected_commit_height);
        index.Stop();
    };

    // Part 1: Sync, then "crash" (stop without flushing). Models a node that
    // started up, had its index catch up, but never flushed before going down.
    // The end-of-sync Commit() runs at chain tip (height 100) but
    // m_last_flushed_block is null, so it is skipped.
    sync_index(false, 100, 0);

    // Part 2: Restart cleanly. Sync, force a chainstate flush, and drain the
    // validation queue so the index's ChainStateFlushed callback runs.
    // Now m_last_flushed_block == tip == 100 and the index can commit.
    sync_index(true, 100, 100);

    // Part 3: Connect a new block on the chain without flushing
    // (m_last_flushed_block stays at 100). For a real node this would happen
    // in parallel with Sync(). Here we do it before Sync() to make the race
    // state deterministic.
    CreateAndProcessBlock({}, CScript() << OP_TRUE);
    sync_index(false, 101, 100);
}

// A chainstate flush during ConnectTip() is notified before the BlockConnected
// notification for the same block, so the index receives a ChainStateFlushed
// locator that is ahead of its best block.
BOOST_FIXTURE_TEST_CASE(baseindex_commit_when_flush_ahead_of_index, TestChain100Setup)
{
    Chainstate& chainstate = Assert(m_node.chainman)->ActiveChainstate();
    ValidationSignals& signals{*Assert(m_node.validation_signals)};
    chainstate.ForceFlushStateToDisk();
    signals.SyncWithValidationInterfaceQueue();
    const int tip_height{WITH_LOCK(cs_main, return chainstate.m_chain.Height())};

    // The index syncs to the flushed tip and commits it.
    CoinStatsIndex index{interfaces::MakeChain(m_node), /*n_cache_size=*/1 << 20};
    BOOST_REQUIRE(index.Init());
    index.Sync();

    // The index connects the next block, which isn't flushed yet.
    CreateAndProcessBlock({}, CScript() << OP_TRUE);
    signals.SyncWithValidationInterfaceQueue();
    BOOST_CHECK_EQUAL(index.GetSummary().best_block_height, tip_height + 1);

    // Connect and flush another block, and notify the index of the flush
    // before it has connected that block.
    signals.UnregisterValidationInterface(&index);
    CreateAndProcessBlock({}, CScript() << OP_TRUE);
    signals.SyncWithValidationInterfaceQueue();
    signals.RegisterValidationInterface(&index);
    chainstate.ForceFlushStateToDisk();
    signals.SyncWithValidationInterfaceQueue();
    BOOST_CHECK_EQUAL(index.GetSummary().best_block_height, tip_height + 1);

    // Reload the index to see which block was committed. The index commits
    // its best block, which the chainstate has flushed past.
    index.Stop();
    BOOST_REQUIRE(index.Init());
    BOOST_CHECK_EQUAL(index.GetSummary().best_block_height, tip_height + 1);
    index.Stop();
}

BOOST_AUTO_TEST_SUITE_END()
