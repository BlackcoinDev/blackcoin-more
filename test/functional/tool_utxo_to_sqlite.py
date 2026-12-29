#!/usr/bin/env python3
# Copyright (c) 2024-present The Bitcoin Core developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Test utxo-to-sqlite conversion tool"""
import os.path
try:
    import sqlite3
except ImportError:
    pass
import subprocess
import sys

from test_framework.key import ECKey
from test_framework.messages import (
    COutPoint,
    CTxOut,
    ser_compact_size,
)
from test_framework.crypto.muhash import MuHash3072
from test_framework.script import (
    CScript,
    CScriptOp,
)
from test_framework.script_util import (
    PAY_TO_ANCHOR,
    key_to_p2pk_script,
    key_to_p2pkh_script,
    key_to_p2wpkh_script,
    keys_to_multisig_script,
    output_key_to_p2tr_script,
    script_to_p2sh_script,
    script_to_p2wsh_script,
)
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import (
    assert_equal,
)
from test_framework.wallet import MiniWallet


def write_varint(n):
    """Equivalent of `WriteVarInt()` (see serialize.h)."""
    tmp = bytearray()
    i = 0
    while True:
        tmp.append((n & 0x7f) | (0x80 if i > 0 else 0x00))
        if n <= 0x7f:
            break
        n = (n >> 7) - 1
        i += 1
    tmp.reverse()
    return bytes(tmp)


def compress_amount_legacy(n):
    """Equivalent of legacy `CompressAmount()` for non-overflowing values."""
    if n == 0:
        return 0
    e = 0
    while (n % 10 == 0) and e < 9:
        n //= 10
        e += 1
    if e < 9:
        d = n % 10
        n //= 10
        return 1 + (n * 9 + d - 1) * 10 + e
    return 1 + (n - 1) * 10 + 9


def serialize_amount_compression(n):
    """Equivalent of `AmountCompression::Ser()` (see compressor.h)."""
    escape = (1 << 64) - 1
    compressed = compress_amount_legacy(n)
    if compressed < escape:
        return write_varint(compressed)
    return write_varint(escape) + write_varint(n)


def calculate_muhash_from_sqlite_utxos(filename):
    muhash = MuHash3072()
    con = sqlite3.connect(filename)
    cur = con.cursor()
    for (txid_hex, vout, value, coinbase, coinstake, _ntime, height, spk_hex) in cur.execute("SELECT * FROM utxos"):
        # serialize UTXO for MuHash (see function `TxOutSer` in the coinstats module;
        # Blackcoin packs coinbase in bit 0, coinstake in bit 1, and excludes nTime).
        utxo_ser = COutPoint(int(txid_hex, 16), vout).serialize()
        utxo_ser += ((height << 2) | coinbase | (coinstake << 1)).to_bytes(4, 'little')
        utxo_ser += CTxOut(value, bytes.fromhex(spk_hex)).serialize()
        muhash.insert(utxo_ser)
    con.close()
    return muhash.digest()[::-1].hex()


class UtxoToSqliteTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        # we want to create some UTXOs with non-standard output scripts
        self.extra_args = [['-acceptnonstdtxn=1']]

    def skip_test_if_missing_module(self):
        self.skip_if_no_py_sqlite3()

    def run_test(self):
        node = self.nodes[0]
        wallet = MiniWallet(node)
        key = ECKey()

        self.log.info('Create UTXOs with various output script types')
        for i in range(1, 10+1):
            key.generate(compressed=False)
            uncompressed_pubkey = key.get_pubkey().get_bytes()
            key.generate(compressed=True)
            pubkey = key.get_pubkey().get_bytes()

            # add output scripts for compressed script type 0 (P2PKH), type 1 (P2SH),
            # types 2-3 (P2PK compressed), types 4-5 (P2PK uncompressed) and
            # for uncompressed scripts (bare multisig, segwit, etc.)
            output_scripts = (
                key_to_p2pkh_script(pubkey),
                script_to_p2sh_script(key_to_p2pkh_script(pubkey)),
                key_to_p2pk_script(pubkey),
                key_to_p2pk_script(uncompressed_pubkey),

                keys_to_multisig_script([pubkey]*i),
                keys_to_multisig_script([uncompressed_pubkey]*i),
                key_to_p2wpkh_script(pubkey),
                script_to_p2wsh_script(key_to_p2pkh_script(pubkey)),
                output_key_to_p2tr_script(pubkey[1:]),
                PAY_TO_ANCHOR,
                CScript([CScriptOp.encode_op_n(i)]*(1000*i)),  # large script (up to 10000 bytes)
            )

            # create outputs and mine them in a block (fee scaled for Blackcoin's 100 sat/vB floor, including large scripts)
            for output_script in output_scripts:
                wallet.send_to(from_node=node, scriptPubKey=output_script, amount=i, fee=max(40000, 100 * (len(output_script) + 250)))
            self.generate(wallet, 1)

        self.log.info('Dump UTXO set via `dumptxoutset` RPC')
        input_filename = os.path.join(self.options.tmpdir, "utxos.dat")
        node.dumptxoutset(input_filename, "latest")

        self.log.info('Convert UTXO set from compact-serialized format to sqlite format')
        output_filename = os.path.join(self.options.tmpdir, "utxos.sqlite")
        base_dir = self.config["environment"]["SRCDIR"]
        utxo_to_sqlite_path = os.path.join(base_dir, "contrib", "utxo-tools", "utxo_to_sqlite.py")
        subprocess.run([sys.executable, utxo_to_sqlite_path, input_filename, output_filename],
                       check=True, stderr=subprocess.STDOUT)

        self.log.info('Verify that both UTXO sets match by comparing their MuHash')
        muhash_sqlite = calculate_muhash_from_sqlite_utxos(output_filename)
        muhash_compact_serialized = node.gettxoutsetinfo('muhash')['muhash']
        assert_equal(muhash_sqlite, muhash_compact_serialized)

        self.log.info('Verify utxo_to_sqlite.py decodes legacy and escaped AmountCompression records')
        escaped_values = [
            0,
            21_000_000 * 100_000_000,
            2_049_638_230_412_172_402,  # last legacy e = 0 value
            2_049_638_230_412_172_403,  # first escaped e = 0 value
            2_049_638_230_412_172_410,  # legacy e >= 1 value
            (1 << 63) - 2,              # MAX_MONEY - 1 (escaped)
            (1 << 63) - 1,              # MAX_MONEY (escaped)
        ]
        # Verify legacy vector encoding matches existing CompressAmount() output byte-for-byte.
        assert_equal(serialize_amount_compression(21_000_000 * 100_000_000), write_varint(0x1406f40))
        escaped_dump = os.path.join(self.options.tmpdir, "utxos_escaped.dat")
        escaped_sqlite = os.path.join(self.options.tmpdir, "utxos_escaped.sqlite")
        with open(escaped_dump, "wb") as f:
            f.write(b"utxo\xff")
            f.write((2).to_bytes(2, "little"))
            f.write(b"\x70\x35\x22\x06")  # regtest magic
            f.write(b"\x01" * 32)         # block hash
            f.write(len(escaped_values).to_bytes(8, "little"))
            f.write(b"\x02" * 32)         # prevout txid
            f.write(ser_compact_size(len(escaped_values)))
            for vout, val in enumerate(escaped_values):
                f.write(ser_compact_size(vout))
                f.write(write_varint(1 << 2))  # height 1, not coinbase/coinstake
                f.write(write_varint(0))       # nTime = 0
                f.write(serialize_amount_compression(val))
                f.write(write_varint(6 + 1))   # uncompressed script of length 1
                f.write(b"\x51")               # OP_1
        subprocess.run([sys.executable, utxo_to_sqlite_path, escaped_dump, escaped_sqlite],
                       check=True, stderr=subprocess.STDOUT)
        con = sqlite3.connect(escaped_sqlite)
        rows = con.execute("SELECT vout, value FROM utxos ORDER BY vout").fetchall()
        con.close()
        assert_equal(rows, list(enumerate(escaped_values)))


if __name__ == "__main__":
    UtxoToSqliteTest(__file__).main()
