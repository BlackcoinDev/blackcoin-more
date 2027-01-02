#!/usr/bin/env python3
# Copyright (c) 2020-2021 The Bitcoin Core developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Test transaction relay behavior during IBD:
- Set fee filters to MAX_MONEY
- Don't request transactions
- Ignore all transaction messages
- Don't populate the recently-confirmed tx filter while in IBD (af99643454)
"""

from decimal import Decimal
import time

from test_framework.messages import (
    CInv,
    COIN,
    COutPoint,
    CTransaction,
    CTxIn,
    CTxOut,
    MAX_MONEY,
    MSG_WTX,
    msg_inv,
    msg_tx,
)
from test_framework.p2p import (
    NONPREF_PEER_TX_DELAY,
    P2PDataStore,
    P2PInterface,
    p2p_lock,
)
from test_framework.script import (
    CScript,
    OP_TRUE,
)
from test_framework.test_framework import BitcoinTestFramework
from test_framework.wallet import getnewdestination

MAX_FEE_FILTER = Decimal(MAX_MONEY) / COIN
NORMAL_FEE_FILTER = Decimal("0.001")


class P2PIBDTxRelayTest(BitcoinTestFramework):
    def set_test_params(self):
        self.setup_clean_chain = True
        self.num_nodes = 2
        self.extra_args = [
            ["-minrelaytxfee={:.8f}".format(NORMAL_FEE_FILTER)],
            ["-minrelaytxfee={:.8f}".format(NORMAL_FEE_FILTER)],
        ]

    def run_test(self):
        self.log.info("Check that nodes set minfilter to MAX_MONEY while still in IBD")
        for node in self.nodes:
            assert node.getblockchaininfo()['initialblockdownload']
            self.wait_until(lambda: all(peer['minfeefilter'] == MAX_FEE_FILTER for peer in node.getpeerinfo()))

        now = int(time.time())
        self.nodes[0].setmocktime(now)
        self.log.info("Mine one old block on node 1 and submit to node 0 so node 0 stays in IBD, then remember its coinbase wtxid")
        self.disconnect_nodes(0, 1)
        self.nodes[1].setmocktime(now - 2 * 24 * 60 * 60)
        ibd_block = self.generatetoaddress(self.nodes[1], 1, getnewdestination()[2], sync_fun=self.no_op)[0]
        raw_ibd_block = self.nodes[1].getblock(ibd_block, 0)
        self.nodes[0].submitblock(raw_ibd_block)
        assert self.nodes[0].getblockchaininfo()['initialblockdownload']
        ibd_wtxid = int(self.nodes[0].getblock(ibd_block, 2)["tx"][0]["hash"], 16)
        self.nodes[1].setmocktime(now)
        self.connect_nodes(0, 1)

        self.log.info("Check that nodes don't send getdatas for transactions while still in IBD")
        peer_inver = self.nodes[0].add_p2p_connection(P2PDataStore())
        txid = 0xdeadbeef
        peer_inver.send_and_ping(msg_inv([CInv(t=MSG_WTX, h=txid)]))
        # The node should not send a getdata, but if it did, it would first delay 2 seconds
        now += NONPREF_PEER_TX_DELAY
        self.nodes[0].setmocktime(now)
        peer_inver.sync_with_ping()
        with p2p_lock:
            assert txid not in peer_inver.getdata_requests
        self.nodes[0].disconnect_p2ps()

        self.log.info("Check that nodes don't process unsolicited transactions while still in IBD")
        # Construct a syntactically valid Blackcoin v2 transaction (missing inputs, no UTXOs yet).
        tx = CTransaction()
        tx.version = 2
        tx.vin = [CTxIn(COutPoint(0xdeadbeef, 0), CScript([b'\x00' * 2]), 0xffffffff)]
        tx.vout = [CTxOut(100000, CScript([OP_TRUE]))]
        tx.rehash()
        assert self.nodes[1].decoderawtransaction(tx.serialize().hex())  # returns a dict, should not throw
        peer_txer = self.nodes[0].add_p2p_connection(P2PInterface())
        with self.nodes[0].assert_debug_log(expected_msgs=["received: tx"], unexpected_msgs=["was not accepted"]):
            peer_txer.send_and_ping(msg_tx(tx))
        self.nodes[0].disconnect_p2ps()

        # Come out of IBD by generating a block at current mocktime
        self.generate(self.nodes[0], 1)

        self.log.info("Check that nodes reset minfilter after coming out of IBD")
        for node in self.nodes:
            assert not node.getblockchaininfo()['initialblockdownload']
            self.wait_until(lambda: all(peer['minfeefilter'] == NORMAL_FEE_FILTER for peer in node.getpeerinfo()))

        self.log.info("Check that txs confirmed during IBD are not in the recently-confirmed filter once out of IBD")
        peer_inver = self.nodes[0].add_p2p_connection(P2PDataStore())
        peer_inver.send_and_ping(msg_inv([CInv(t=MSG_WTX, h=ibd_wtxid)]))
        now += NONPREF_PEER_TX_DELAY
        self.nodes[0].setmocktime(now)
        peer_inver.wait_for_getdata([ibd_wtxid])
        self.nodes[0].disconnect_p2ps()

        self.log.info("Check that nodes process the same transaction, even when unsolicited, when no longer in IBD")
        peer_txer = self.nodes[0].add_p2p_connection(P2PInterface())
        with self.nodes[0].assert_debug_log(expected_msgs=["was not accepted"]):
            peer_txer.send_and_ping(msg_tx(tx))


if __name__ == '__main__':
    P2PIBDTxRelayTest(__file__).main()
