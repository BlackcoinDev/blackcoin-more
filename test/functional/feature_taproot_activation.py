#!/usr/bin/env python3
# Copyright (c) 2026 The Blackcoin More developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Test BIP9 Taproot activation transitions on Blackcoin regtest.

Verifies:
- getdeploymentinfo() progresses through defined -> started -> locked_in -> active
  using Blackcoin's regtest BIP9 parameters (period=150, threshold=120, bit=2).
- getblocktemplate() exposes taproot in vbavailable while started/locked_in and
  in rules once active.
- Consensus validation treats a 32-byte witness v1 (P2TR) spend with an empty
  witness as anyone-can-spend while taproot is started or locked_in, and rejects
  it once taproot is active.
"""

from test_framework.blocktools import (
    COINBASE_MATURITY,
    NORMAL_GBT_REQUEST_PARAMS,
    TIME_GENESIS_BLOCK,
    add_witness_commitment,
    create_block,
    create_coinbase,
)
from test_framework.messages import (
    COIN,
    COutPoint,
    CTransaction,
    CTxIn,
    CTxOut,
    SEQUENCE_FINAL,
)
from test_framework.script import (
    CScript,
    OP_1,
    OP_TRUE,
)
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import (
    assert_equal,
)

PERIOD = 150
THRESHOLD = 120
TAPROOT_BIT = 2
VERSIONBITS_TOP_BITS = 0x20000000
VERSIONBITS_TAPROOT_SIGNAL = VERSIONBITS_TOP_BITS | (1 << TAPROOT_BIT)
START_TIME = TIME_GENESIS_BLOCK + 20_000
TIMEOUT = TIME_GENESIS_BLOCK + 2_000_000
TX_FEE = 100_000  # Well above Blackcoin's 100 sat/vB consensus floor


class TaprootActivationTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.setup_clean_chain = True
        self.extra_args = [[
            "-staking=0",
            f"-vbparams=taproot:{START_TIME}:{TIMEOUT}",
        ]]
        self.supports_cli = False

    def mine_custom_block(self, node, *, ntime, version=VERSIONBITS_TOP_BITS, txlist=None, fees=0):
        tmpl = node.getblocktemplate(NORMAL_GBT_REQUEST_PARAMS)
        coinbase = create_coinbase(height=tmpl["height"], nValue=0)
        coinbase.vout[0].nValue = tmpl["coinbasevalue"] + fees
        coinbase.rehash()
        block = create_block(
            int(tmpl["previousblockhash"], 16),
            coinbase,
            ntime,
            version=version,
            tmpl=tmpl,
            txlist=txlist,
        )
        add_witness_commitment(block)
        block.solve()
        res = node.submitblock(block.serialize(with_posmarker=False).hex())
        return res

    def mine_to_height(self, node, target_height, *, start_time, version=VERSIONBITS_TOP_BITS):
        t = start_time
        while node.getblockcount() < target_height:
            res = self.mine_custom_block(node, ntime=t, version=version)
            assert_equal(res, None)
            t += 1
        return t

    def get_taproot_info(self, node):
        return node.getdeploymentinfo()["deployments"]["taproot"]

    def make_empty_witness_p2tr_spend(self, fund_tx, vout_index):
        tx = CTransaction()
        tx.version = 2
        tx.vin = [CTxIn(COutPoint(fund_tx.sha256, vout_index), b"", SEQUENCE_FINAL)]
        tx.vout = [CTxOut(COIN - TX_FEE, CScript([OP_TRUE]))]
        tx.rehash()
        return tx

    def run_test(self):
        node = self.nodes[0]
        t = TIME_GENESIS_BLOCK + 100
        node.setmocktime(t)

        # Mine coinbase block 1 (OP_TRUE) and mature it through COINBASE_MATURITY.
        tmpl = node.getblocktemplate(NORMAL_GBT_REQUEST_PARAMS)
        fund_cb_value = tmpl["coinbasevalue"]
        fund_cb = create_coinbase(height=tmpl["height"], nValue=0)
        fund_cb.vout[0].nValue = fund_cb_value
        fund_cb.rehash()
        block1 = create_block(int(tmpl["previousblockhash"], 16), fund_cb, t, version=VERSIONBITS_TOP_BITS, tmpl=tmpl)
        add_witness_commitment(block1)
        block1.solve()
        assert_equal(node.submitblock(block1.serialize(with_posmarker=False).hex()), None)
        t += 1

        t = self.mine_to_height(node, COINBASE_MATURITY + 1, start_time=t)

        # Create 3 identical 32-byte witness v1 (P2TR) outputs to test spend
        # enforcement across STARTED, LOCKED_IN, and ACTIVE.
        p2tr_spk = CScript([OP_1, b"\x01" * 32])
        fund_tx = CTransaction()
        fund_tx.version = 2
        fund_tx.vin = [CTxIn(COutPoint(fund_cb.sha256, 0), b"", SEQUENCE_FINAL)]
        fund_tx.vout = [
            CTxOut(COIN, p2tr_spk),
            CTxOut(COIN, p2tr_spk),
            CTxOut(COIN, p2tr_spk),
            CTxOut(fund_cb_value - 3 * COIN - TX_FEE, CScript([OP_TRUE])),
        ]
        fund_tx.rehash()

        assert_equal(
            self.mine_custom_block(node, ntime=t, txlist=[fund_tx], fees=TX_FEE),
            None,
        )
        t += 1

        # DEFINED period (0..149) with MTP still below START_TIME.
        info = self.get_taproot_info(node)
        assert_equal(info["type"], "bip9")
        assert_equal(info["active"], False)
        assert_equal(info["bip9"]["status"], "defined")

        t = self.mine_to_height(node, PERIOD - 1, start_time=t)
        info = self.get_taproot_info(node)
        assert_equal(info["bip9"]["status"], "defined")
        assert_equal(info["bip9"]["status_next"], "defined")

        # Advance mocktime past START_TIME and mine period 150..299 so MTP(299) >= START_TIME.
        t = START_TIME + 100
        node.setmocktime(t + PERIOD + 100)
        t = self.mine_to_height(node, 2 * PERIOD - 1, start_time=t)
        info = self.get_taproot_info(node)
        assert_equal(info["bip9"]["status"], "defined")
        assert_equal(info["bip9"]["status_next"], "started")

        # Block 300 enters STARTED.
        assert_equal(self.mine_custom_block(node, ntime=t), None)
        t += 1
        info = self.get_taproot_info(node)
        assert_equal(node.getblockcount(), 2 * PERIOD)
        assert_equal(info["active"], False)
        assert_equal(info["bip9"]["status"], "started")
        assert_equal(info["bip9"]["since"], 2 * PERIOD)

        tmpl = node.getblocktemplate(NORMAL_GBT_REQUEST_PARAMS)
        assert_equal(tmpl["vbavailable"]["taproot"], TAPROOT_BIT)
        assert "taproot" not in tmpl["rules"]

        # While STARTED, an empty-witness P2TR spend in a block must be accepted.
        spend_started = self.make_empty_witness_p2tr_spend(fund_tx, 0)
        assert_equal(
            self.mine_custom_block(node, ntime=t, txlist=[spend_started], fees=TX_FEE),
            None,
        )
        t += 1

        # Signal on exactly THRESHOLD (120) blocks to reach LOCKED_IN, then finish period non-signaling.
        node.setmocktime(t + 4 * PERIOD)
        t = self.mine_to_height(node, node.getblockcount() + THRESHOLD, start_time=t, version=VERSIONBITS_TAPROOT_SIGNAL)
        t = self.mine_to_height(node, 3 * PERIOD - 1, start_time=t, version=VERSIONBITS_TOP_BITS)
        info = self.get_taproot_info(node)
        assert_equal(info["bip9"]["status"], "started")
        assert_equal(info["bip9"]["status_next"], "locked_in")
        assert_equal(info["bip9"]["statistics"]["count"], THRESHOLD)

        # Block 450 enters LOCKED_IN.
        assert_equal(self.mine_custom_block(node, ntime=t), None)
        t += 1
        info = self.get_taproot_info(node)
        assert_equal(node.getblockcount(), 3 * PERIOD)
        assert_equal(info["active"], False)
        assert_equal(info["bip9"]["status"], "locked_in")
        assert_equal(info["bip9"]["since"], 3 * PERIOD)

        tmpl = node.getblocktemplate(NORMAL_GBT_REQUEST_PARAMS)
        assert_equal(tmpl["vbavailable"]["taproot"], TAPROOT_BIT)
        assert "taproot" not in tmpl["rules"]

        # While LOCKED_IN, an empty-witness P2TR spend in a block must still be accepted.
        spend_locked_in = self.make_empty_witness_p2tr_spend(fund_tx, 1)
        assert_equal(
            self.mine_custom_block(node, ntime=t, txlist=[spend_locked_in], fees=TX_FEE),
            None,
        )
        t += 1

        t = self.mine_to_height(node, 4 * PERIOD - 1, start_time=t)
        info = self.get_taproot_info(node)
        assert_equal(info["bip9"]["status"], "locked_in")
        assert_equal(info["bip9"]["status_next"], "active")

        # Block 600 enters ACTIVE.
        assert_equal(self.mine_custom_block(node, ntime=t), None)
        t += 1
        info = self.get_taproot_info(node)
        assert_equal(node.getblockcount(), 4 * PERIOD)
        assert_equal(info["active"], True)
        assert_equal(info["height"], 4 * PERIOD)
        assert_equal(info["bip9"]["status"], "active")
        assert_equal(info["bip9"]["since"], 4 * PERIOD)
        assert_equal(info["bip9"]["status_next"], "active")

        tmpl = node.getblocktemplate(NORMAL_GBT_REQUEST_PARAMS)
        assert_equal(tmpl["rules"], ["csv", "!segwit", "taproot"])
        assert "taproot" not in tmpl["vbavailable"]

        # Once ACTIVE, an empty-witness P2TR spend in a block must be rejected.
        spend_active = self.make_empty_witness_p2tr_spend(fund_tx, 2)
        res = self.mine_custom_block(node, ntime=t, txlist=[spend_active], fees=TX_FEE)
        assert_equal(res, "mandatory-script-verify-flag-failed (Witness program was passed an empty witness)")
        assert_equal(node.getblockcount(), 4 * PERIOD)


if __name__ == "__main__":
    TaprootActivationTest(__file__).main()
