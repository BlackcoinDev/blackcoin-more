#!/usr/bin/env python3
# Copyright (c) 2018-2022 The Bitcoin Core developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.

from test_framework.messages import (
    tx_from_hex,
)
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import (
    assert_equal,
    assert_raises_rpc_error,
)
from test_framework.blocktools import (
    TIME_GENESIS_BLOCK,
)


class CreateTxWalletTest(BitcoinTestFramework):
    def add_options(self, parser):
        self.add_wallet_options(parser)

    def set_test_params(self):
        self.setup_clean_chain = True
        self.num_nodes = 1
        # Disable background PoS staking so a mined block cannot reset the mempool chain test.
        self.extra_args = [["-staking=0"]]

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()

    def run_test(self):
        self.log.info('Create some old blocks')
        self.nodes[0].setmocktime(TIME_GENESIS_BLOCK)
        self.generate(self.nodes[0], 200)
        self.nodes[0].setmocktime(0)

        self.test_anti_fee_sniping()
        self.test_tx_size_too_large()
        self.test_create_too_long_mempool_chain()
        self.test_version3()
        self.test_bump_fee_cluster_limit()

    def test_anti_fee_sniping(self):
        self.log.info('Check that we have some (old) blocks and that anti-fee-sniping is disabled')
        assert_equal(self.nodes[0].getblockchaininfo()['blocks'], 200)
        txid = self.nodes[0].sendtoaddress(self.nodes[0].getnewaddress(), 1)
        tx = self.nodes[0].gettransaction(txid=txid, verbose=True)['decoded']
        assert_equal(tx['locktime'], 0)

        self.log.info('Check that anti-fee-sniping is enabled when we mine a recent block')
        self.generate(self.nodes[0], 1)
        txid = self.nodes[0].sendtoaddress(self.nodes[0].getnewaddress(), 1)
        tx = self.nodes[0].gettransaction(txid=txid, verbose=True)['decoded']
        assert 0 < tx['locktime'] <= 201

    def test_tx_size_too_large(self):
        # More than 10kB of outputs, so that we hit -maxtxfee with a high feerate.
        # Use 0.0001 BLK (10,000 sat) to stay above Blackcoin's P2WPKH dust threshold (9,800 sat).
        outputs = {self.nodes[0].getnewaddress(address_type='bech32'): 0.0001 for _ in range(400)}
        raw_tx = self.nodes[0].createrawtransaction(inputs=[], outputs=outputs)

        for fee_setting in ['-minrelaytxfee=0.1', '-paytxfee=0.1']:
            self.log.info('Check maxtxfee in combination with {}'.format(fee_setting))
            self.restart_node(0, extra_args=[fee_setting, "-staking=0"])
            assert_raises_rpc_error(
                -6,
                "Fee exceeds maximum configured by user (e.g. -maxtxfee, maxfeerate)",
                lambda: self.nodes[0].sendmany(dummy="", amounts=outputs),
            )
            assert_raises_rpc_error(
                -4,
                "Fee exceeds maximum configured by user (e.g. -maxtxfee, maxfeerate)",
                lambda: self.nodes[0].fundrawtransaction(hexstring=raw_tx),
            )

        self.log.info('Check maxtxfee in combination with settxfee')
        self.restart_node(0)
        self.nodes[0].settxfee(0.1)
        assert_raises_rpc_error(
            -6,
            "Fee exceeds maximum configured by user (e.g. -maxtxfee, maxfeerate)",
            lambda: self.nodes[0].sendmany(dummy="", amounts=outputs),
        )
        assert_raises_rpc_error(
            -4,
            "Fee exceeds maximum configured by user (e.g. -maxtxfee, maxfeerate)",
            lambda: self.nodes[0].fundrawtransaction(hexstring=raw_tx),
        )
        self.nodes[0].settxfee(0)
        # Regression check: nAmount * 1000 would overflow int64_t and wrap to 100000 sat/kvB
        assert_raises_rpc_error(
            -8,
            "txfee cannot be more than wallet max tx fee",
            lambda: self.nodes[0].settxfee("184467440.73809552"),
        )

    def test_create_too_long_mempool_chain(self):
        self.log.info('Check too-long mempool chain error')
        df_wallet = self.nodes[0].get_wallet_rpc(self.default_wallet_name)

        self.nodes[0].createwallet("too_long")
        test_wallet = self.nodes[0].get_wallet_rpc("too_long")

        tx_data = df_wallet.send(outputs=[{test_wallet.getnewaddress(): 25}], options={"change_position": 0})
        txid = tx_data['txid']
        vout = 1

        self.nodes[0].syncwithvalidationinterfacequeue()
        options = {"change_position": 0, "add_inputs": False}
        for i in range(1, 25):
            options['inputs'] = [{'txid': txid, 'vout': vout}]
            tx_data = test_wallet.send(outputs=[{test_wallet.getnewaddress(): 25 - i}], options=options)
            txid = tx_data['txid']

        # Sending one more chained transaction will fail
        options = {"minconf": 0, "include_unsafe": True, 'add_inputs': True}
        assert_raises_rpc_error(-4, "Unconfirmed UTXOs are available, but spending them creates a chain of transactions that will be rejected by the mempool",
                                test_wallet.send, outputs=[{test_wallet.getnewaddress(): 0.3}], options=options)

        test_wallet.unloadwallet()

    def test_version3(self):
        self.log.info('Check wallet does not create transactions with version=3 yet')
        wallet_rpc = self.nodes[0].get_wallet_rpc(self.default_wallet_name)

        self.nodes[0].createwallet("version3")
        wallet_v3 = self.nodes[0].get_wallet_rpc("version3")

        tx_data = wallet_rpc.send(outputs=[{wallet_v3.getnewaddress(): 25}], options={"change_position": 0})
        wallet_tx_data = wallet_rpc.gettransaction(tx_data["txid"])
        tx_current_version = tx_from_hex(wallet_tx_data["hex"])

        # While version=3 transactions are standard, the CURRENT_VERSION is 2.
        # This test can be removed if CURRENT_VERSION is changed, and replaced with tests that the
        # wallet handles TRUC rules properly.
        assert_equal(tx_current_version.version, 2)
        wallet_v3.unloadwallet()

    def test_bump_fee_cluster_limit(self):
        self.log.info('Check wallet returns a descriptive error (not map::at) when >500 unconfirmed txids hit GatherClusters limit')
        df_wallet = self.nodes[0].get_wallet_rpc(self.default_wallet_name)
        self.nodes[0].createwallet("cluster_limit")
        w = self.nodes[0].get_wallet_rpc("cluster_limit")

        # Fund 501 independent outputs in one block so we can create 501 unrelated unconfirmed txs
        # without violating the 25-ancestor/descendant mempool chain limit.
        outputs = {w.getnewaddress(): 1 for _ in range(501)}
        df_wallet.sendmany("", outputs)
        self.generate(self.nodes[0], 1)

        dest = w.getnewaddress()
        confirmed = w.listunspent(1)
        assert_equal(len(confirmed), 501)
        # Use raw tx APIs to populate the 501-tx mempool without calling AvailableCoins().
        for utxo in confirmed:
            raw = w.createrawtransaction([{"txid": utxo["txid"], "vout": utxo["vout"]}], [{dest: 0.99}])
            signed = w.signrawtransactionwithwallet(raw)
            assert_equal(signed["complete"], True)
            self.nodes[0].sendrawtransaction(signed["hex"])

        self.nodes[0].syncwithvalidationinterfacequeue()
        unconfirmed = w.listunspent(0, 0)
        assert_equal(len(unconfirmed), 501)
        err_msg = "Unable to calculate bump fee for unconfirmed inputs"

        # 1. Automatic input selection (AvailableCoins -> CreateTransactionInternal)
        assert_raises_rpc_error(-6, err_msg, w.sendtoaddress, dest, 0.5)

        # 2. Preselected inputs (FetchSelectedInputs)
        preselected = [{"txid": u["txid"], "vout": u["vout"]} for u in unconfirmed]
        assert_raises_rpc_error(-4, err_msg, w.send, outputs=[{dest: 10}], options={"inputs": preselected, "add_inputs": False})

        # 3. sendall (AvailableCoins in wallet/rpc/spend.cpp)
        assert_raises_rpc_error(-4, err_msg, w.sendall, [dest], {"minconf": 0})

        self.generate(self.nodes[0], 1)
        w.unloadwallet()


if __name__ == '__main__':
    CreateTxWalletTest(__file__).main()
