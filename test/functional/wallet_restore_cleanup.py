#!/usr/bin/env python3
# Copyright (c) 2027 The Blackcoin More developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Test RestoreWallet() cleanup on failure inside a pre-existing directory.

When RestoreWallet() fails inside a directory that already existed, it must:
- never remove_all() the pre-existing directory itself,
- remove wallet.dat plus only newly-created BDB sidecar artifacts
  (.walletlock, db.log, database/), and
- preserve unrelated files and any pre-existing db.log / database/ entries.
"""

import os

from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import (
    assert_equal,
    assert_raises_rpc_error,
)


class WalletRestoreCleanupTest(BitcoinTestFramework):
    def add_options(self, parser):
        self.add_wallet_options(parser)

    def set_test_params(self):
        self.setup_clean_chain = True
        self.num_nodes = 1
        self.extra_args = [["-deprecatedrpc=create_bdb", "-staking=0"]]

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()

    def run_test(self):
        node = self.nodes[0]
        invalid_backup = node.datadir_path / "invalid_wallet.bak"
        invalid_backup.write_bytes(b"invalid wallet data")

        self.log.info("Case 1: failed restore into empty pre-existing dir leaves it empty")
        empty_dir = node.wallets_path / "empty_dir"
        os.mkdir(empty_dir)
        expected_err = f"Wallet file verification failed. Failed to load database path '{empty_dir}'. Data is not in recognized format."
        assert_raises_rpc_error(-18, expected_err, node.restorewallet, "empty_dir", str(invalid_backup))
        assert empty_dir.is_dir()
        assert_equal(os.listdir(empty_dir), [])

        self.log.info("Case 2: failed restore preserves unrelated files in pre-existing dir")
        sentinel_dir = node.wallets_path / "sentinel_dir"
        os.mkdir(sentinel_dir)
        keep_file = sentinel_dir / "keep_me.txt"
        keep_file.write_text("sentinel", encoding="utf8")
        expected_err = f"Wallet file verification failed. Failed to load database path '{sentinel_dir}'. Data is not in recognized format."
        assert_raises_rpc_error(-18, expected_err, node.restorewallet, "sentinel_dir", str(invalid_backup))
        assert sentinel_dir.is_dir()
        assert_equal(os.listdir(sentinel_dir), ["keep_me.txt"])
        assert_equal(keep_file.read_text(encoding="utf8"), "sentinel")

        self.log.info("Case 3: failed restore preserves pre-existing db.log and database/")
        preexisting_dir = node.wallets_path / "preexisting_sidecars"
        os.mkdir(preexisting_dir)
        (preexisting_dir / "db.log").write_text("keep-log", encoding="utf8")
        os.mkdir(preexisting_dir / "database")
        (preexisting_dir / "database" / "keep").write_text("keep-db", encoding="utf8")
        expected_err = f"Wallet file verification failed. Failed to load database path '{preexisting_dir}'. Data is not in recognized format."
        assert_raises_rpc_error(-18, expected_err, node.restorewallet, "preexisting_sidecars", str(invalid_backup))
        assert preexisting_dir.is_dir()
        assert_equal(sorted(os.listdir(preexisting_dir)), ["database", "db.log"])
        assert_equal((preexisting_dir / "db.log").read_text(encoding="utf8"), "keep-log")
        assert_equal((preexisting_dir / "database" / "keep").read_text(encoding="utf8"), "keep-db")

        if self.is_bdb_compiled():
            self.log.info("Case 4: failed restore of corrupt BDB wallet cleans up wallet.dat and BDB sidecars")
            node.createwallet(wallet_name="leg_src", descriptors=False)
            node.unloadwallet("leg_src")
            src_wallet = node.wallets_path / "leg_src" / "wallet.dat"
            raw = bytearray(src_wallet.read_bytes())
            for i in range(4096, min(len(raw), 4200)):
                raw[i] ^= 0xFF
            corrupt_bdb = node.datadir_path / "corrupt_bdb.bak"
            corrupt_bdb.write_bytes(raw)

            bdb_dir = node.wallets_path / "bdb_empty_dir"
            os.mkdir(bdb_dir)
            assert_raises_rpc_error(-4, "Wallet file verification failed.", node.restorewallet, "bdb_empty_dir", str(corrupt_bdb))
            assert bdb_dir.is_dir()
            assert_equal(os.listdir(bdb_dir), [])
        else:
            self.log.info("Skipping corrupt BDB case (BDB not compiled)")


if __name__ == "__main__":
    WalletRestoreCleanupTest(__file__).main()
