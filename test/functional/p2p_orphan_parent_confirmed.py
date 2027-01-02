#!/usr/bin/env python3
# Copyright (c) 2023-2027 The Bitcoin Core & Blackcoin More developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Test orphan reconsideration when its missing parent is confirmed in a block
(upstream 9cc7dc50bd + 80eaa6cabf).

Split out from p2p_orphan_handling.py so CI runs this regression test cleanly
without being blocked by unrelated unported subtests in p2p_orphan_handling.py.
"""

import time

from test_framework.mempool_util import tx_in_orphanage
from test_framework.messages import (
    CInv,
    MSG_WITNESS_TX,
    MSG_WTX,
    msg_inv,
    msg_tx,
)
from test_framework.p2p import (
    NONPREF_PEER_TX_DELAY,
    OVERLOADED_PEER_TX_DELAY,
    P2PTxInvStore,
    TXID_RELAY_DELAY,
)
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal
from test_framework.wallet import MiniWallet

TXREQUEST_TIME_SKIP = NONPREF_PEER_TX_DELAY + TXID_RELAY_DELAY + OVERLOADED_PEER_TX_DELAY + 1


class PeerTxRelayer(P2PTxInvStore):
    def wait_for_parent_requests(self, txids):
        def test_function():
            last_getdata = self.last_message.get('getdata')
            if not last_getdata:
                return False
            return len(last_getdata.inv) == len(txids) and all(
                item.type == MSG_WITNESS_TX and item.hash in txids for item in last_getdata.inv
            )
        self.wait_until(test_function, timeout=10)


class OrphanParentConfirmedTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.extra_args = [[]]

    def relay_transaction(self, peer, tx):
        wtxid = int(tx.getwtxid(), 16)
        peer.send_and_ping(msg_inv([CInv(t=MSG_WTX, h=wtxid)]))
        self.nodes[0].bumpmocktime(TXREQUEST_TIME_SKIP)
        peer.wait_for_getdata([wtxid])
        peer.send_and_ping(msg_tx(tx))

    def run_test(self):
        node = self.nodes[0]
        node.setmocktime(int(time.time()))
        self.wallet = MiniWallet(node)
        peer = node.add_p2p_connection(PeerTxRelayer())

        # Use a valid fee for Blackcoin Protocol V3.1 block consensus (bad-txns-fee-not-enough).
        parent = self.wallet.create_self_transfer()
        child = self.wallet.create_self_transfer(utxo_to_spend=parent["new_utxo"])

        self.log.info("Relay orphan child whose parent is not yet in mempool or chain")
        self.relay_transaction(peer, child["tx"])
        assert tx_in_orphanage(node, child["tx"])

        # Withhold the requested parent so it can only become available via a block.
        node.bumpmocktime(NONPREF_PEER_TX_DELAY + TXID_RELAY_DELAY)
        peer.wait_for_parent_requests([int(parent["txid"], 16)])
        assert_equal(node.getrawmempool(), [])

        self.log.info("Mine parent directly in a block and verify orphan child is reconsidered into mempool")
        self.generateblock(
            node,
            output=self.wallet.get_address(),
            transactions=[parent["hex"]],
        )
        self.wait_until(lambda: child["txid"] in node.getrawmempool())
        assert not tx_in_orphanage(node, child["tx"])


if __name__ == '__main__':
    OrphanParentConfirmedTest(__file__).main()
