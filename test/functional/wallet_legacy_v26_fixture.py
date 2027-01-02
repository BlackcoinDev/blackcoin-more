#!/usr/bin/env python3
# Copyright (c) 2027 The Blackcoin More developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Test loading, unlocking for staking, backing up, restoring, and migrating
a checked-in encrypted legacy BDB 6.2.38 (BTree v10) wallet.dat created by
Blackcoin More v26.2.2 via writable BDB.

Requires WITH_BDB=ON; see wallet_migrate_bdb_ro.py for the WITH_BDB=OFF
BerkeleyRODatabase parser migration test.
"""

from decimal import Decimal
import os
from pathlib import Path
import shutil
import struct

from test_framework.bdb import dump_bdb_kv
from test_framework.blocktools import COINBASE_MATURITY
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import (
    assert_equal,
    assert_greater_than,
    assert_raises_rpc_error,
)
from test_framework.wallet import getnewdestination

FIXTURE_NAME = "wallet_v26_bdb62_encrypted.dat"
FIXTURE_PASS = "testpass-v26-fixture"
FIXTURE_ADDR1 = "muu6eBiRo1Luu7KaNNg9C6CDAqZ8xQLhHk"
FIXTURE_ADDR2 = "mjUbqa3XRDoon6KgSJKAhuK8WiNseFDiLX"
FIXTURE_HDSEEDID = "00445ae893fe6ca781f640e8d3036504a3b26f66"
BDB_BTREE_MAGIC = 0x53162
BDB_BTREE_VERSION_10 = 10


class WalletLegacyV26FixtureTest(BitcoinTestFramework):
    def add_options(self, parser):
        self.add_wallet_options(parser)

    def set_test_params(self):
        self.setup_clean_chain = True
        self.num_nodes = 1
        self.supports_cli = False
        self.extra_args = [["-staking=0"]]

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()
        self.skip_if_no_sqlite()
        self.skip_if_no_bdb()

    def setup_nodes(self):
        self.add_nodes(self.num_nodes, self.extra_args)
        self.start_nodes()

    def run_test(self):
        node = self.nodes[0]
        fixture_src = Path(__file__).resolve().parent / "data" / FIXTURE_NAME
        assert fixture_src.is_file(), f"Missing fixture {fixture_src}"

        # Confirm the checked-in fixture is genuinely a BDB 6.2 BTree v10 wallet
        # and that test_framework.bdb.dump_bdb_kv() parses v10 cleanly.
        raw_header = fixture_src.read_bytes()[:20]
        magic, btree_ver = struct.unpack_from("<II", raw_header, 12)
        assert_equal(magic, BDB_BTREE_MAGIC)
        assert_equal(btree_ver, BDB_BTREE_VERSION_10)
        bdb_kv = dump_bdb_kv(fixture_src)
        assert b'\x07version' in bdb_kv, "Expected version record in v26 BDB fixture"
        assert any(k.startswith(b'\x04mkey') for k in bdb_kv), "Expected encrypted mkey record in v26 BDB fixture"

        self.log.info("Copy v26.2.2 encrypted BDB 6.2 wallet fixture into node0 wallets dir and load it")
        wallet_dir = node.wallets_path / "v26_fixture"
        wallet_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(fixture_src, wallet_dir / "wallet.dat")

        node.loadwallet("v26_fixture")
        w = node.get_wallet_rpc("v26_fixture")

        info = w.getwalletinfo()
        assert_equal(info["format"], "bdb")
        assert_equal(info["descriptors"], False)
        assert_equal(info["private_keys_enabled"], True)
        assert_equal(info["hdseedid"], FIXTURE_HDSEEDID)
        assert_equal(info["unlocked_until"], 0)

        addr1_info = w.getaddressinfo(FIXTURE_ADDR1)
        assert_equal(addr1_info["ismine"], True)
        assert_equal(addr1_info["labels"], ["v26_staking_label"])
        addr2_info = w.getaddressinfo(FIXTURE_ADDR2)
        assert_equal(addr2_info["ismine"], True)
        assert_equal(addr2_info["labels"], ["v26_secondary_label"])

        self.log.info("Fund the v26.2.2 fixture address and mature the coinbase")
        self.generatetoaddress(node, 1, FIXTURE_ADDR1)
        self.generatetoaddress(node, COINBASE_MATURITY, getnewdestination()[2])
        assert_equal(w.getbalance(), Decimal("10000"))

        self.log.info("Verify locked rejection and staking-only unlock behavior")
        assert_raises_rpc_error(-13, "Please enter the wallet passphrase", w.sendtoaddress, FIXTURE_ADDR2, 1)

        w.walletpassphrase(FIXTURE_PASS, 60, True)
        staking_info = w.getwalletinfo()
        assert_greater_than(staking_info["unlocked_until"], 0)
        assert_equal(staking_info["unlocked_staking_only"], True)
        staking_rpc = w.getstakinginfo()
        assert "staking" in staking_rpc
        assert_raises_rpc_error(None, "staking only", w.sendtoaddress, FIXTURE_ADDR2, 1)
        w.walletlock()
        assert_equal(w.getwalletinfo()["unlocked_until"], 0)

        self.log.info("Verify full unlock and spend from legacy BDB fixture")
        w.walletpassphrase(FIXTURE_PASS, 60, False)
        assert_equal(w.getwalletinfo()["unlocked_staking_only"], False)
        txid = w.sendtoaddress(FIXTURE_ADDR2, 5)
        self.generatetoaddress(node, 1, getnewdestination()[2])
        tx_info = w.gettransaction(txid)
        assert_equal(tx_info["confirmations"], 1)
        balance_after_spend = w.getbalance()
        assert_greater_than(balance_after_spend, Decimal("9999"))
        w.walletlock()

        self.log.info("Verify backupwallet and restorewallet preserve v26.2.2 BDB wallet")
        backup_file = Path(self.options.tmpdir) / "v26_backup.dat"
        w.backupwallet(str(backup_file))
        assert backup_file.is_file()

        node.restorewallet("v26_restored", str(backup_file))
        w_restored = node.get_wallet_rpc("v26_restored")
        restored_info = w_restored.getwalletinfo()
        assert_equal(restored_info["format"], "bdb")
        assert_equal(restored_info["descriptors"], False)
        assert_equal(restored_info["hdseedid"], FIXTURE_HDSEEDID)
        assert_equal(w_restored.getbalance(), balance_after_spend)
        assert_equal(w_restored.getaddressinfo(FIXTURE_ADDR1)["labels"], ["v26_staking_label"])
        w_restored.walletpassphrase(FIXTURE_PASS, 30, True)
        assert_equal(w_restored.getwalletinfo()["unlocked_staking_only"], True)
        w_restored.walletlock()
        node.unloadwallet("v26_restored")

        self.log.info("Verify migratewallet converts v26.2.2 BDB 6.2 (BTree v10) wallet to SQLite descriptor wallet")
        mig = node.migratewallet("v26_fixture", FIXTURE_PASS)
        assert os.path.isfile(mig["backup_path"])

        w_mig = node.get_wallet_rpc("v26_fixture")
        mig_info = w_mig.getwalletinfo()
        assert_equal(mig_info["format"], "sqlite")
        assert_equal(mig_info["descriptors"], True)
        assert_equal(mig_info["private_keys_enabled"], True)
        assert_equal(w_mig.getbalance(), balance_after_spend)
        assert_equal(w_mig.getaddressinfo(FIXTURE_ADDR1)["ismine"], True)
        assert_equal(w_mig.getaddressinfo(FIXTURE_ADDR1)["labels"], ["v26_staking_label"])

        self.log.info("Verify migrated descriptor wallet unlocks and spends cleanly")
        w_mig.walletpassphrase(FIXTURE_PASS, 60, False)
        mig_txid = w_mig.sendtoaddress(getnewdestination()[2], 1)
        self.generatetoaddress(node, 1, getnewdestination()[2])
        assert_equal(w_mig.gettransaction(mig_txid)["confirmations"], 1)


if __name__ == "__main__":
    WalletLegacyV26FixtureTest(__file__).main()
