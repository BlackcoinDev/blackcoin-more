#!/usr/bin/env python3
# Copyright (c) 2027 The Blackcoin More developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Test that package TX_RECONSIDERABLE failures skip ProcessInvalidTx().

When a 1p1c package is evicted by LimitMempoolSize() on a full mempool,
AcceptPackage() returns INVALID / TX_RECONSIDERABLE / "mempool full".
ProcessPackageResult() must skip ProcessInvalidTx() for TX_RECONSIDERABLE so
the orphan child is kept in the orphanage and is NOT inserted into
RecentRejectsReconsiderableFilter().
"""

from decimal import Decimal
import time

from test_framework.blocktools import COINBASE_MATURITY
from test_framework.mempool_util import tx_in_orphanage
from test_framework.messages import (
    CInv,
    MSG_WTX,
    msg_inv,
    msg_tx,
)
from test_framework.p2p import (
    NONPREF_PEER_TX_DELAY,
    OVERLOADED_PEER_TX_DELAY,
    P2PInterface,
    TXID_RELAY_DELAY,
    p2p_lock,
)
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import (
    assert_equal,
    assert_greater_than,
)
from test_framework.wallet import MiniWallet

TXREQUEST_TIME_SKIP = NONPREF_PEER_TX_DELAY + TXID_RELAY_DELAY + OVERLOADED_PEER_TX_DELAY + 1
MIN_RELAY_FEERATE = Decimal("0.001")
FILLER_BASE_FEERATE = Decimal("0.005")
FILLER_TARGET_VSIZE = 90_000
NUM_FILLER_TXS = 62


class P2PPackageReconsiderableTest(BitcoinTestFramework):
    def set_test_params(self):
        self.setup_clean_chain = True
        self.num_nodes = 1
        self.extra_args = [[
            "-datacarriersize=100000",
            "-maxmempool=5",
            "-staking=0",
            "-debug=txpackages",
        ]]
        self.supports_cli = False

    def run_test(self):
        node = self.nodes[0]
        wallet = MiniWallet(node)
        filler_wallet = MiniWallet(node, tag_name="filler")

        # Mine mature coinbases for the filler txs and for our 1p1c parent+child.
        self.generate(filler_wallet, NUM_FILLER_TXS)
        self.generate(wallet, 1)
        self.generate(node, COINBASE_MATURITY)

        # Fill the 5 MB mempool with txs strictly above Blackcoin's 0.001 BLK/kvB floor
        # while staying under DEFAULT_TRANSACTION_MAXFEE (1 BLK).
        self.log.info("Filling the 5 MB mempool above the fixed relay fee floor")
        filler_utxos = [filler_wallet.get_utxo(confirmed_only=True) for _ in range(NUM_FILLER_TXS)]
        for i, utxo in enumerate(filler_utxos):
            fee_rate = FILLER_BASE_FEERATE + i * Decimal("0.00005")
            tx = filler_wallet.create_self_transfer(
                utxo_to_spend=utxo,
                fee_rate=fee_rate,
                target_vsize=FILLER_TARGET_VSIZE,
            )
            node.sendrawtransaction(tx["hex"])
        info = node.getmempoolinfo()
        assert_greater_than(NUM_FILLER_TXS, info["size"])
        assert_greater_than(info["usage"], 4_000_000)

        # Create a 1p1c pair at the minimum relay feerate so both pass PreChecks().
        # Pad parent to the filler size so adding it always exceeds -maxmempool=5
        # and triggers LimitMempoolSize() eviction with TX_RECONSIDERABLE ("mempool full").
        parent = wallet.create_self_transfer(fee_rate=MIN_RELAY_FEERATE, target_vsize=FILLER_TARGET_VSIZE)
        child = wallet.create_self_transfer(utxo_to_spend=parent["new_utxo"], fee_rate=MIN_RELAY_FEERATE)
        parent_wtxid_int = int(parent["tx"].getwtxid(), 16)
        child_wtxid_int = int(child["tx"].getwtxid(), 16)

        peer1 = node.add_p2p_connection(P2PInterface())

        # 1. Relay child first so it enters the orphanage (missing parent).
        peer1.send_and_ping(msg_tx(child["tx"]))
        assert tx_in_orphanage(node, child["tx"])

        # 2. Relay parent. It is trimmed with TX_RECONSIDERABLE, triggering 1p1c package
        # validation of {parent, child}, which is also trimmed with TX_RECONSIDERABLE.
        with node.assert_debug_log(expected_msgs=[
            f"tx {parent['txid']} (wtxid={parent['tx'].getwtxid()}) failed but reconsiderable, looking for child in orphanage",
            f"package evaluation for parent {parent['txid']} (wtxid={parent['tx'].getwtxid()}",
            f"child {child['txid']} (wtxid={child['tx'].getwtxid()}",
        ]):
            peer1.send_and_ping(msg_tx(parent["tx"]))
        mempool = node.getrawmempool()
        assert parent["txid"] not in mempool
        assert child["txid"] not in mempool

        # ProcessPackageResult() must keep child in the orphanage for TX_RECONSIDERABLE.
        assert tx_in_orphanage(node, child["tx"])

        # 3. Disconnect peer1 so its orphanage entry is removed WITHOUT clearing
        # RecentRejectsReconsiderableFilter().
        peer1.peer_disconnect()
        self.wait_until(lambda: len(node.getpeerinfo()) == 0)
        self.wait_until(lambda: not tx_in_orphanage(node, child["tx"]))

        # 4. From peer2, parent must still be suppressed by RecentRejectsReconsiderableFilter(),
        # while child must NOT be suppressed and must be requested via getdata(MSG_WTX).
        node.setmocktime(int(time.time()))
        peer2 = node.add_p2p_connection(P2PInterface())
        peer2.send_and_ping(msg_inv([CInv(t=MSG_WTX, h=parent_wtxid_int)]))
        node.bumpmocktime(TXREQUEST_TIME_SKIP)
        peer2.sync_with_ping()
        with p2p_lock:
            parent_requested = any(
                item.hash == parent_wtxid_int
                for msg in ([peer2.last_message["getdata"]] if "getdata" in peer2.last_message else [])
                for item in msg.inv
            )
        assert_equal(parent_requested, False)

        peer2.send_and_ping(msg_inv([CInv(t=MSG_WTX, h=child_wtxid_int)]))
        node.bumpmocktime(TXREQUEST_TIME_SKIP)
        peer2.wait_for_getdata([child_wtxid_int], timeout=10)


if __name__ == "__main__":
    P2PPackageReconsiderableTest(__file__).main()
