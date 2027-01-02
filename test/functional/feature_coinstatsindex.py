#!/usr/bin/env python3
# Copyright (c) 2020-2022 The Bitcoin Core developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Test coinstatsindex across nodes.

Test that the values returned by gettxoutsetinfo are consistent
between a node running the coinstatsindex and a node without
the index.
"""

from decimal import Decimal
import platform
import shutil

from test_framework.blocktools import (
    COINBASE_MATURITY,
    create_block,
    create_coinbase,
)
from test_framework.messages import (
    COIN,
    CTxOut,
)
from test_framework.script import (
    CScript,
    OP_FALSE,
    OP_RETURN,
)
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import (
    assert_equal,
    assert_raises_rpc_error,
)
from test_framework.wallet import (
    MiniWallet,
    getnewdestination,
)


POW_SUBSIDY = 10000


class CoinStatsIndexTest(BitcoinTestFramework):
    def set_test_params(self):
        self.setup_clean_chain = True
        self.num_nodes = 2
        self.supports_cli = False
        self.extra_args = [
            [],
            ["-coinstatsindex"]
        ]

    def run_test(self):
        self.wallet = MiniWallet(self.nodes[0])
        self._test_coin_stats_index()
        self._test_use_index_option()
        self._test_reorg_index()
        self._test_index_rejects_hash_serialized()
        self._test_init_index_after_reorg()
        self._test_rewind_after_kill()
        self._test_restart_after_chainstate_reset()

    def block_sanity_check(self, block_info, block_subsidy=POW_SUBSIDY):
        assert_equal(
            block_info['prevout_spent'] + block_subsidy,
            block_info['new_outputs_ex_coinbase'] + block_info['coinbase'] + block_info['unspendable']
        )

    def sync_index_node(self):
        self.wait_until(lambda: self.nodes[1].getindexinfo()['coinstatsindex']['synced'] is True)

    def _test_coin_stats_index(self):
        node = self.nodes[0]
        index_node = self.nodes[1]
        # Both none and muhash options allow the usage of the index
        index_hash_options = ['none', 'muhash']

        # Generate a normal transaction and mine it
        self.generate(self.wallet, COINBASE_MATURITY + 1)
        self.wallet.send_self_transfer(from_node=node)
        self.generate(node, 1)
        tx_block_height = node.getblockcount()

        self.log.info("Test that gettxoutsetinfo() output is consistent with or without coinstatsindex option")
        res0 = node.gettxoutsetinfo('none')

        # The fields 'disk_size' and 'transactions' do not exist on the index
        del res0['disk_size'], res0['transactions']

        for hash_option in index_hash_options:
            res1 = index_node.gettxoutsetinfo(hash_option)
            # The fields 'block_info' and 'total_unspendable_amount' only exist on the index
            del res1['block_info'], res1['total_unspendable_amount']
            res1.pop('muhash', None)

            # Everything left should be the same
            assert_equal(res1, res0)

        self.log.info("Test that gettxoutsetinfo() can get fetch data on specific heights with index")

        # Generate a new tip
        self.generate(node, 5)

        for hash_option in index_hash_options:
            # Fetch old stats by height
            res2 = index_node.gettxoutsetinfo(hash_option, tx_block_height)
            del res2['block_info'], res2['total_unspendable_amount']
            res2.pop('muhash', None)
            assert_equal(res0, res2)

            # Fetch old stats by hash
            res3 = index_node.gettxoutsetinfo(hash_option, res0['bestblock'])
            del res3['block_info'], res3['total_unspendable_amount']
            res3.pop('muhash', None)
            assert_equal(res0, res3)

            # It does not work without coinstatsindex
            assert_raises_rpc_error(-8, "Querying specific block heights requires coinstatsindex", node.gettxoutsetinfo, hash_option, tx_block_height)

        self.log.info("Test gettxoutsetinfo() with index and verbose flag")

        for hash_option in index_hash_options:
            # Genesis block reward is 0 on Blackcoin
            res4 = index_node.gettxoutsetinfo(hash_option, 0)
            assert_equal(res4['total_unspendable_amount'], 0)
            assert_equal(res4['block_info'], {
                'unspendable': 0,
                'prevout_spent': 0,
                'new_outputs_ex_coinbase': 0,
                'coinbase': 0,
                'coinstake': 0,
                'unspendables': {
                    'genesis_block': 0,
                    'scripts': 0,
                    'unclaimed_rewards': 0
                }
            })
            self.block_sanity_check(res4['block_info'], block_subsidy=0)

            # Test an older block height that included a normal tx
            res5 = index_node.gettxoutsetinfo(hash_option, tx_block_height)
            assert_equal(res5['total_unspendable_amount'], 0)
            assert_equal(res5['block_info'], {
                'unspendable': 0,
                'prevout_spent': POW_SUBSIDY,
                'new_outputs_ex_coinbase': Decimal('9999.99968800'),
                'coinbase': Decimal('10000.00031200'),
                'coinstake': 0,
                'unspendables': {
                    'genesis_block': 0,
                    'scripts': 0,
                    'unclaimed_rewards': 0,
                }
            })
            self.block_sanity_check(res5['block_info'])

        # Generate and send a normal tx with two outputs.
        # Pass an explicit fee meeting Blackcoin's enforced DEFAULT_MIN_RELAY_TX_FEE
        # (100000 sat/kvB); MiniWallet.send_to() defaults to 1000 sat.
        tx1_fee = 100_000
        tx1 = self.wallet.send_to(
            from_node=node,
            scriptPubKey=self.wallet.get_output_script(),
            amount=21 * COIN,
            fee=tx1_fee,
        )

        # Find the right position of the 21 BLK output
        tx1_out_21 = self.wallet.get_utxo(txid=tx1["txid"], vout=tx1["sent_vout"])

        # Generate and send another tx with an OP_RETURN output (which is unspendable)
        tx2 = self.wallet.create_self_transfer(utxo_to_spend=tx1_out_21)['tx']
        tx2_val = '20.99'
        tx2.vout = [CTxOut(int(Decimal(tx2_val) * COIN), CScript([OP_RETURN] + [OP_FALSE] * 30))]
        tx2_hex = tx2.serialize().hex()
        self.nodes[0].sendrawtransaction(tx2_hex, 0, tx2_val)

        # Include both txs in a block
        self.generate(self.nodes[0], 1)
        scripts_block_height = node.getblockcount()

        for hash_option in index_hash_options:
            # Check all amounts were registered correctly
            res6 = index_node.gettxoutsetinfo(hash_option, scripts_block_height)
            assert_equal(res6['total_unspendable_amount'], Decimal('20.99000000'))
            assert_equal(res6['block_info'], {
                'unspendable': Decimal('20.99000000'),
                'prevout_spent': POW_SUBSIDY + 21,
                'new_outputs_ex_coinbase': Decimal('9999.99900000'),
                'coinbase': Decimal('10000.01100000'),
                'coinstake': 0,
                'unspendables': {
                    'genesis_block': 0,
                    'scripts': Decimal('20.99000000'),
                    'unclaimed_rewards': 0,
                }
            })
            self.block_sanity_check(res6['block_info'])

        # Create a coinbase that does not claim full subsidy (underclaims 10 BLK)
        # and also has two outputs
        custom_height = node.getblockcount() + 1
        cb = create_coinbase(custom_height, nValue=POW_SUBSIDY - 15)
        cb.vout.append(CTxOut(5 * COIN, CScript([OP_FALSE])))
        cb.rehash()

        # Generate a block that includes previous coinbase
        tip = self.nodes[0].getbestblockhash()
        block_time = self.nodes[0].getblock(tip)['time'] + 1
        block = create_block(int(tip, 16), cb, block_time, version=0x20000000)
        block.solve()
        assert_equal(self.nodes[0].submitblock(block.serialize(with_posmarker=False).hex()), None)
        self.sync_all()

        for hash_option in index_hash_options:
            res7 = index_node.gettxoutsetinfo(hash_option, custom_height)
            assert_equal(res7['total_unspendable_amount'], Decimal('30.99000000'))
            assert_equal(res7['block_info'], {
                'unspendable': 10,
                'prevout_spent': 0,
                'new_outputs_ex_coinbase': 0,
                'coinbase': POW_SUBSIDY - 10,
                'coinstake': 0,
                'unspendables': {
                    'genesis_block': 0,
                    'scripts': 0,
                    'unclaimed_rewards': 10
                }
            })
            self.block_sanity_check(res7['block_info'])

        self.log.info("Test that the index is robust across restarts")

        res8 = index_node.gettxoutsetinfo('muhash')
        self.restart_node(1, extra_args=self.extra_args[1])
        res9 = index_node.gettxoutsetinfo('muhash')
        assert_equal(res8, res9)

        self.generate(index_node, 1, sync_fun=self.no_op)
        res10 = index_node.gettxoutsetinfo('muhash')
        assert res8['txouts'] < res10['txouts']

        self.log.info("Test that the index works with -reindex")

        self.restart_node(1, extra_args=["-coinstatsindex", "-reindex"])
        self.sync_index_node()
        res11 = index_node.gettxoutsetinfo('muhash')
        assert_equal(res11, res10)

        self.log.info("Test that the index works with -reindex-chainstate")

        self.restart_node(1, extra_args=["-coinstatsindex", "-reindex-chainstate"])
        self.sync_index_node()
        res12 = index_node.gettxoutsetinfo('muhash')
        assert_equal(res12, res10)

        self.log.info("Test obtaining info for a non-existent block hash")
        assert_raises_rpc_error(-5, "Block not found", index_node.gettxoutsetinfo, hash_type="none", hash_or_height="ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff", use_index=True)

    def _test_use_index_option(self):
        self.log.info("Test use_index option for nodes running the index")

        self.connect_nodes(0, 1)
        expected_height = self.nodes[1].getblockcount()
        self.nodes[0].waitforblockheight(expected_height)
        res = self.nodes[0].gettxoutsetinfo('muhash')
        option_res = self.nodes[1].gettxoutsetinfo(hash_type='muhash', hash_or_height=None, use_index=False)
        del res['disk_size'], option_res['disk_size']
        assert_equal(res, option_res)

    def _test_reorg_index(self):
        self.log.info("Test that index can handle reorgs")

        # Generate two block, let the index catch up, then invalidate the blocks
        index_node = self.nodes[1]
        base_height = index_node.getblockcount()
        reorg_blocks = self.generatetoaddress(index_node, 2, getnewdestination()[2])
        reorg_block = reorg_blocks[1]
        self.sync_index_node()
        res_invalid = index_node.gettxoutsetinfo('muhash')
        index_node.invalidateblock(reorg_blocks[0])
        assert_equal(index_node.gettxoutsetinfo('muhash')['height'], base_height)

        # Add two new blocks
        block = self.generate(index_node, 2, sync_fun=self.no_op)[1]
        new_tip_height = index_node.getblockcount()
        res = index_node.gettxoutsetinfo(hash_type='muhash', hash_or_height=None, use_index=False)

        # Test that the result of the reorged block is not returned for its old block height
        res2 = index_node.gettxoutsetinfo(hash_type='muhash', hash_or_height=new_tip_height)
        assert_equal(res["bestblock"], block)
        assert_equal(res["muhash"], res2["muhash"])
        assert res["muhash"] != res_invalid["muhash"]

        # Test that requesting reorged out block by hash is still returning correct results
        res_invalid2 = index_node.gettxoutsetinfo(hash_type='muhash', hash_or_height=reorg_block)
        assert_equal(res_invalid2["muhash"], res_invalid["muhash"])
        assert res["muhash"] != res_invalid2["muhash"]

        # Add another block, so we don't depend on reconsiderblock remembering which
        # blocks were touched by invalidateblock
        self.generate(index_node, 1)

        # Ensure that removing and re-adding blocks yields consistent results
        block = index_node.getblockhash(max(1, base_height - 10))
        index_node.invalidateblock(block)
        index_node.reconsiderblock(block)
        res3 = index_node.gettxoutsetinfo(hash_type='muhash', hash_or_height=new_tip_height)
        assert_equal(res2, res3)

    def _test_index_rejects_hash_serialized(self):
        self.log.info("Test that the rpc raises if the legacy hash is passed with the index")

        tip_height = self.nodes[1].getblockcount()
        msg = "hash_serialized_3 hash type cannot be queried for a specific block"
        assert_raises_rpc_error(-8, msg, self.nodes[1].gettxoutsetinfo, hash_type='hash_serialized_3', hash_or_height=tip_height)

        for use_index in {True, False, None}:
            assert_raises_rpc_error(-8, msg, self.nodes[1].gettxoutsetinfo, hash_type='hash_serialized_3', hash_or_height=tip_height, use_index=use_index)

    def _test_init_index_after_reorg(self):
        self.log.info("Test a reorg while the index is deactivated")
        index_node = self.nodes[1]
        block = self.nodes[0].getbestblockhash()
        self.generate(index_node, 2, sync_fun=self.no_op)
        self.sync_index_node()

        # Restart without index
        self.restart_node(1, extra_args=[])
        self.connect_nodes(0, 1)
        index_node.invalidateblock(block)
        self.generatetoaddress(index_node, 5, getnewdestination()[2])
        res = index_node.gettxoutsetinfo(hash_type='muhash', hash_or_height=None, use_index=False)

        # Restart with index that still has its best block on the old chain
        self.restart_node(1, extra_args=self.extra_args[1])
        self.sync_index_node()
        res1 = index_node.gettxoutsetinfo(hash_type='muhash', hash_or_height=None, use_index=True)
        assert_equal(res["muhash"], res1["muhash"])

        self.log.info("Test index with an unclean restart after a reorg")
        self.restart_node(1, extra_args=self.extra_args[1])
        committed_height = index_node.getblockcount()
        self.generate(index_node, 2, sync_fun=self.no_op)
        self.sync_index_node()
        block2 = index_node.getbestblockhash()
        index_node.invalidateblock(block2)
        self.generatetoaddress(index_node, 1, getnewdestination()[2], sync_fun=self.no_op)
        self.sync_index_node()
        index_node.kill_process()
        self.start_node(1, extra_args=self.extra_args[1])
        self.sync_index_node()
        # Because of the unclean shutdown above, indexes reset to the point we last committed them to disk.
        assert_equal(index_node.getindexinfo()['coinstatsindex']['best_block_height'], committed_height)

    def _test_rewind_after_kill(self):
        self.log.info("Test that coinstatsindex restarts cleanly after a reorg and SIGKILL before flush")
        index_node = self.nodes[1]

        # Ensure the current block index tip is cleanly persisted on disk.
        self.restart_node(1, extra_args=self.extra_args[1])
        self.sync_index_node()
        base_height = index_node.getblockcount()

        # Mine two new blocks (in memory only until the next periodic flush),
        # then invalidate the top block and mine two competing blocks to reach
        # base_height + 3. Waiting for base_height + 3 guarantees BaseIndex::Rewind()
        # ran without calling gettxoutsetinfo() (which calls ForceFlushStateToDisk()).
        reorg_blocks = self.generatetoaddress(index_node, 2, getnewdestination()[2], sync_fun=self.no_op)
        self.wait_until(lambda: index_node.getindexinfo()['coinstatsindex']['best_block_height'] == base_height + 2)
        index_node.invalidateblock(reorg_blocks[1])
        self.generatetoaddress(index_node, 2, getnewdestination()[2], sync_fun=self.no_op)
        self.wait_until(lambda: index_node.getindexinfo()['coinstatsindex']['best_block_height'] == base_height + 3)

        # Simulate SIGKILL / power loss before the hourly block-index flush.
        index_node.process.kill()
        index_node.wait_until_stopped(expected_ret_code=1 if platform.system() == "Windows" else -9)

        # Restarting must succeed (previously failed CustomInit with DB_MUHASH mismatch).
        self.start_node(1, extra_args=self.extra_args[1])
        self.sync_index_node()
        res_indexed = index_node.gettxoutsetinfo(hash_type='muhash', use_index=True)
        res_live = index_node.gettxoutsetinfo(hash_type='muhash', use_index=False)
        assert_equal(res_indexed['muhash'], res_live['muhash'])

    def _test_restart_after_chainstate_reset(self):
        self.log.info("Test BaseIndex restart after blocks/chainstate reset with persisted txindex (non-BDB Rewind(nullptr) regression)")
        index_node = self.nodes[1]
        # Ensure txindex is active and synced beyond genesis before reset.
        self.restart_node(1, extra_args=["-txindex", "-coinstatsindex"])
        self.wait_until(lambda: index_node.getindexinfo()['txindex']['synced'] is True)
        self.wait_until(lambda: index_node.getindexinfo()['coinstatsindex']['synced'] is True)
        self.stop_node(1)

        # Wipe blocks/ and chainstate/ while keeping indexes/txindex intact.
        # On restart, BaseIndex::Init() falls back to height 0 (genesis) and
        # BlockConnected() is invoked for genesis (pindex->pprev == nullptr),
        # which previously crashed with SIGSEGV in BaseIndex::Rewind(..., nullptr).
        shutil.rmtree(index_node.blocks_path)
        shutil.rmtree(index_node.chain_path / 'chainstate')
        shutil.rmtree(index_node.chain_path / 'indexes' / 'coinstats', ignore_errors=True)

        self.start_node(1, extra_args=["-txindex", "-coinstatsindex"])
        assert_equal(index_node.getblockcount(), 0)
        self.wait_until(lambda: index_node.getindexinfo()['txindex']['synced'] is True)
        self.wait_until(lambda: index_node.getindexinfo()['coinstatsindex']['synced'] is True)
        assert_equal(index_node.getindexinfo()['txindex']['best_block_height'], 0)
        assert_equal(index_node.getindexinfo()['coinstatsindex']['best_block_height'], 0)

        blocks = self.generatetoaddress(index_node, 2, getnewdestination()[2], sync_fun=self.no_op)
        self.wait_until(lambda: index_node.getindexinfo()['txindex']['best_block_height'] == 2)
        self.wait_until(lambda: index_node.getindexinfo()['coinstatsindex']['best_block_height'] == 2)
        coinbase_txid = index_node.getblock(blocks[-1])['tx'][0]
        assert_equal(index_node.getrawtransaction(coinbase_txid, True)['blockhash'], blocks[-1])


if __name__ == '__main__':
    CoinStatsIndexTest(__file__).main()
