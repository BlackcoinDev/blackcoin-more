#!/usr/bin/env python3
# Copyright (c) 2027 The Blackcoin More developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Test migrating an unloaded checked-in BDB 6.2.38 (BTree v10) encrypted
wallet.dat fixture from Blackcoin More v26.2.2 into a SQLite descriptor wallet
WITHOUT loading it as a writable BDB wallet first.

This test does not require writable BDB (runs on WITH_BDB=OFF / SQLite-only
builds) so it directly exercises BerkeleyRODatabase in src/wallet/migrate.cpp
(including Blackcoin's BTree v9+v10 acceptance and parser hardening).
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
)
from test_framework.wallet import getnewdestination

FIXTURE_NAME = "wallet_v26_bdb62_encrypted.dat"
FIXTURE_PASS = "testpass-v26-fixture"
FIXTURE_ADDR1 = "muu6eBiRo1Luu7KaNNg9C6CDAqZ8xQLhHk"
FIXTURE_ADDR2 = "mjUbqa3XRDoon6KgSJKAhuK8WiNseFDiLX"
BDB_BTREE_MAGIC = 0x53162
BDB_BTREE_VERSION_10 = 10


class WalletMigrateBdbROTest(BitcoinTestFramework):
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

    def setup_nodes(self):
        self.add_nodes(self.num_nodes, self.extra_args)
        self.start_nodes()

    def run_test(self):
        node = self.nodes[0]
        fixture_src = Path(__file__).resolve().parent / "data" / FIXTURE_NAME
        assert fixture_src.is_file(), f"Missing fixture {fixture_src}"

        # Confirm the fixture is BDB 6.2 BTree v10 and dump_bdb_kv() parses it.
        raw_header = fixture_src.read_bytes()[:20]
        magic, btree_ver = struct.unpack_from("<II", raw_header, 12)
        assert_equal(magic, BDB_BTREE_MAGIC)
        assert_equal(btree_ver, BDB_BTREE_VERSION_10)
        bdb_kv = dump_bdb_kv(fixture_src)
        assert b'\x07version' in bdb_kv
        assert any(k.startswith(b'\x04mkey') for k in bdb_kv)

        self.log.info("Fund fixture address before migration so rescan discovers mature balance")
        self.generatetoaddress(node, 1, FIXTURE_ADDR1)
        self.generatetoaddress(node, COINBASE_MATURITY, getnewdestination()[2])

        self.log.info("Copy unloaded v26.2.2 BDB 6.2 (BTree v10) fixture and migrate via RO parser")
        wallet_dir = node.wallets_path / "v26_ro"
        wallet_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(fixture_src, wallet_dir / "wallet.dat")

        # Do NOT call loadwallet() first; invoke migratewallet() directly so
        # WITH_BDB=OFF builds exercise BerkeleyRODatabase in src/wallet/migrate.cpp.
        mig = node.migratewallet("v26_ro", FIXTURE_PASS)
        assert_equal(mig["wallet_name"], "v26_ro")
        assert os.path.isfile(mig["backup_path"])

        w = node.get_wallet_rpc("v26_ro")
        info = w.getwalletinfo()
        assert_equal(info["format"], "sqlite")
        assert_equal(info["descriptors"], True)
        assert_equal(info["private_keys_enabled"], True)
        assert_equal(w.getbalance(), Decimal("10000"))

        addr1_info = w.getaddressinfo(FIXTURE_ADDR1)
        assert_equal(addr1_info["ismine"], True)
        assert_equal(addr1_info["labels"], ["v26_staking_label"])
        addr2_info = w.getaddressinfo(FIXTURE_ADDR2)
        assert_equal(addr2_info["ismine"], True)
        assert_equal(addr2_info["labels"], ["v26_secondary_label"])

        self.log.info("Verify migrated SQLite descriptor wallet unlocks and spends funds")
        w.walletpassphrase(FIXTURE_PASS, 60, False)
        txid = w.sendtoaddress(getnewdestination()[2], 2)
        self.generatetoaddress(node, 1, getnewdestination()[2])
        assert_equal(w.gettransaction(txid)["confirmations"], 1)
        assert_greater_than(w.getbalance(), Decimal("9997"))


if __name__ == "__main__":
    WalletMigrateBdbROTest(__file__).main()
