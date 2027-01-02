#!/usr/bin/env python3
# Copyright (c) 2026 The Bitcoin Core developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Test that -walletnotify treats wallet names containing regex/shell metacharacters literally (#36048)."""

import os
import platform

from test_framework.test_framework import BitcoinTestFramework


def notify_outputname(walletname, txid):
    return txid if platform.system() == 'Windows' else f'{walletname}_{txid}'


class WalletNotifyEscapeTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 2
        self.setup_clean_chain = True
        self.uses_wallet = None
        self.wallet_names = [self.default_wallet_name, False]

    def add_options(self, parser):
        self.add_wallet_options(parser)

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()
        if platform.system() == 'Windows':
            self.skip_test("Windows -walletnotify does not expand %w")

    def setup_network(self):
        self.walletnotify_dir = os.path.join(self.options.tmpdir, 'walletnotify')
        os.mkdir(self.walletnotify_dir)
        self.extra_args = [
            [],
            [
                f"-walletnotify=echo %w_%s > {os.path.join(self.walletnotify_dir, '%w_%s')}",
            ],
        ]
        super().setup_network()

    def run_test(self):
        self.generate(self.nodes[0], 110)

        self.log.info("Test -walletnotify replacement metacharacters in wallet name")
        command_marker = os.path.join(self.options.tmpdir, "walletnotify_injected")
        # Previous regex ReplaceAll() expanded `$'` to the command suffix, breaking ShellEscape quoting.
        wallet_name = self.nodes[1].createwallet(f"$'$'; echo Pwned > {os.path.basename(command_marker)}; #")["name"]
        addr = self.nodes[1].get_wallet_rpc(wallet_name).getnewaddress()
        txid = self.nodes[0].sendtoaddress(addr, 1)
        self.sync_mempools()

        notify_path = os.path.join(self.walletnotify_dir, notify_outputname(wallet_name, txid))
        self.wait_until(lambda: os.path.exists(command_marker) or os.path.exists(notify_path), timeout=10)
        assert not os.path.exists(command_marker), "Shell injection occurred via -walletnotify wallet name!"
        assert os.path.exists(notify_path), f"Expected notification file {notify_path} not found"


if __name__ == '__main__':
    WalletNotifyEscapeTest(__file__).main()
