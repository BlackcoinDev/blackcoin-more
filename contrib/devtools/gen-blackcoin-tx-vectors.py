#!/usr/bin/env python3
# Copyright (c) 2026 The Blackcoin More developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Deterministically generate native Blackcoin transaction unit-test fixtures:
  - src/test/data/tx_valid.json
  - src/test/data/tx_invalid.json

Blackcoin differs from Bitcoin Core in three transaction-layer consensus rules:
  1. Legacy transactions (signed int32 version < 2) include a 4-byte uint32
     nTime field on the wire and in both BASE and WITNESS_V0 SignatureHash().
  2. Non-coinbase/non-coinstake transactions reject empty outputs
     (nValue == 0 && scriptPubKey.empty()) with bad-txns-vout-empty.
  3. MAX_MONEY == INT64_MAX (0x7fffffffffffffff) instead of 21_000_000 * COIN.

This script preserves the entire upstream script/flag test matrix (120 valid
vectors + 94 invalid vectors, including all non-signature v1/v2 rows, all
BADTX checks adapted to Blackcoin's rules plus empty-output BADTX, and
deterministic Blackcoin-signed replacements for every signed v1 vector).

Usage:
  python3 contrib/devtools/gen-blackcoin-tx-vectors.py
"""

import hashlib
import json
import os
import struct
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "test" / "functional"))

from test_framework.crypto import secp256k1  # noqa: E402
from test_framework.key import ECKey, ORDER  # noqa: E402
from test_framework.messages import (  # noqa: E402
    COutPoint,
    CTransaction,
    CTxIn,
    CTxInWitness,
    CTxOut,
    hash256,
    sha256,
)
from test_framework.script import (  # noqa: E402
    CScript,
    FindAndDelete,
    LegacySignatureHash,
    OP_0,
    OP_1,
    OP_1NEGATE,
    OP_2,
    OP_3,
    OP_6,
    OP_CHECKMULTISIG,
    OP_CHECKMULTISIGVERIFY,
    OP_CHECKSIG,
    OP_CHECKSIGVERIFY,
    OP_CODESEPARATOR,
    OP_DROP,
    OP_DUP,
    OP_ENDIF,
    OP_EQUAL,
    OP_EQUALVERIFY,
    OP_HASH160,
    OP_IF,
    OP_NOP,
    OP_NOT,
    OP_PUSHDATA1,
    OP_RETURN,
    OP_TRUE,
    OP_VERIFY,
    SIGHASH_ALL,
    SIGHASH_ANYONECANPAY,
    SIGHASH_NONE,
    SIGHASH_SINGLE,
    SegwitV0SignatureHash,
    hash160,
)

INT64_MAX = (1 << 63) - 1
INT64_MIN = -(1 << 63)
HASH_ONE = b"\x01" + b"\x00" * 31
ORDER_HALF = secp256k1.GE.ORDER_HALF
DEFAULT_NTIME = 0


# ---------------------------------------------------------------------------
# Deterministic keys & ECDSA helpers
# ---------------------------------------------------------------------------

def make_key(seed: int, compressed: bool = True) -> ECKey:
    k = ECKey()
    k.set(hashlib.sha256(f"blackcoin-tx-vector-key-{seed}".encode()).digest(), compressed)
    return k


def encode_der_int(val: int, allow_negative: bool = False) -> bytes:
    if allow_negative:
        # Strip leading 0x00 sign byte so MSB >= 0x80 violates strict DER
        b = val.to_bytes((val.bit_length() + 7) // 8, "big")
        assert b[0] >= 0x80, "value does not have high bit set for negative-ASN.1 test"
        return b
    return val.to_bytes((val.bit_length() + 8) // 8, "big")


def parse_der_rs(der: bytes) -> tuple[int, int]:
    assert der[0] == 0x30 and der[2] == 0x02
    rlen = der[3]
    r = int.from_bytes(der[4:4 + rlen], "big")
    assert der[4 + rlen] == 0x02
    slen = der[5 + rlen]
    s = int.from_bytes(der[6 + rlen:6 + rlen + slen], "big")
    return r, s


def encode_der_rs(r: int, s: int, neg_r: bool = False, neg_s: bool = False, extra_tail: bytes = b"") -> bytes:
    rb = encode_der_int(r, allow_negative=neg_r)
    sb = encode_der_int(s, allow_negative=neg_s)
    seq = b"\x30" + bytes([4 + len(rb) + len(sb), 2, len(rb)]) + rb + bytes([2, len(sb)]) + sb
    return seq + extra_tail


def sign_hash(
    key: ECKey,
    sighash: bytes,
    hashtype: int = SIGHASH_ALL,
    *,
    high_s: bool = False,
    neg_s: bool = False,
    extra_tail: bytes = b"",
) -> bytes:
    der = key.sign_ecdsa(sighash, low_s=True, rfc6979=True)
    r, s = parse_der_rs(der)
    if high_s or neg_s:
        if s <= ORDER_HALF:
            s = ORDER - s
        assert s > ORDER_HALF
    if neg_s:
        # High-S on secp256k1 is > 0x7fff..., so MSB >= 0x80 (except tiny edge near half-order)
        assert (s >> 255) == 1
    sig_bytes = encode_der_rs(r, s, neg_s=neg_s, extra_tail=extra_tail)
    return sig_bytes + bytes([hashtype])


def sign_legacy(
    key: ECKey,
    script_code: CScript,
    tx: CTransaction,
    in_idx: int,
    hashtype: int = SIGHASH_ALL,
    *,
    high_s: bool = False,
    neg_s: bool = False,
    extra_tail: bytes = b"",
) -> bytes:
    h, _ = LegacySignatureHash(script_code, tx, in_idx, hashtype)
    return sign_hash(key, h, hashtype, high_s=high_s, neg_s=neg_s, extra_tail=extra_tail)


def sign_segwit_v0(
    key: ECKey,
    script_code: CScript,
    tx: CTransaction,
    in_idx: int,
    amount: int,
    hashtype: int = SIGHASH_ALL,
    *,
    high_s: bool = False,
) -> bytes:
    h = SegwitV0SignatureHash(script_code, tx, in_idx, hashtype, amount)
    return sign_hash(key, h, hashtype, high_s=high_s)


def recover_compressed_pubkey(sig_with_hashtype: bytes, sighash: bytes) -> bytes:
    """Recover a compressed secp256k1 pubkey Q such that Verify(Q, sighash, sig) == True."""
    r, s = parse_der_rs(sig_with_hashtype[:-1])
    z = int.from_bytes(sighash, "big")
    R = secp256k1.GE.from_bytes_xonly(r.to_bytes(32, "big"))
    assert R is not None
    r_inv = pow(r, -1, ORDER)
    Q = (r_inv * s % ORDER) * R + (ORDER - (r_inv * z % ORDER)) * secp256k1.G
    assert not Q.infinity
    return Q.to_bytes_compressed()


# ---------------------------------------------------------------------------
# Script / Transaction construction helpers
# ---------------------------------------------------------------------------

def p2pkh_str(pk: bytes) -> str:
    return f"DUP HASH160 0x14 0x{hash160(pk).hex()} EQUALVERIFY CHECKSIG"


def p2pkh_script(pk: bytes) -> CScript:
    return CScript([OP_DUP, OP_HASH160, hash160(pk), OP_EQUALVERIFY, OP_CHECKSIG])


def p2sh_str(redeem: CScript) -> str:
    return f"HASH160 0x14 0x{hash160(redeem).hex()} EQUAL"


def p2wpkh_str(pk: bytes) -> str:
    return f"0x00 0x14 0x{hash160(pk).hex()}"


def p2wsh_str(wit_script: CScript) -> str:
    return f"0x00 0x20 0x{sha256(wit_script).hex()}"


def p2pk_str(pk: bytes) -> str:
    return f"0x{len(pk):02x} 0x{pk.hex()} CHECKSIG"


def p2pk_script(pk: bytes) -> CScript:
    return CScript([pk, OP_CHECKSIG])


def txid_int(hex_be: str) -> int:
    return int(hex_be, 16)


def make_tx(
    inputs: list[tuple[str, int, bytes, int]],
    outputs: list[tuple[int, bytes]],
    *,
    version: int = 1,
    ntime: int = DEFAULT_NTIME,
    locktime: int = 0,
    witnesses: list[list[bytes]] | None = None,
) -> CTransaction:
    tx = CTransaction()
    tx.version = version
    tx.nTime = ntime
    tx.nLockTime = locktime
    tx.vin = [
        CTxIn(COutPoint(txid_int(h), idx), bytes(ssig), seq)
        for h, idx, ssig, seq in inputs
    ]
    tx.vout = [CTxOut(val, bytes(spk)) for val, spk in outputs]
    if witnesses is not None:
        tx.wit.vtxinwit = []
        for stack in witnesses:
            w = CTxInWitness()
            w.scriptWitness.stack = [bytes(item) for item in stack]
            tx.wit.vtxinwit.append(w)
    return tx


def ser_tx(tx: CTransaction, force_witness: bool = False) -> str:
    raw = tx.serialize_with_witness() if (force_witness or not tx.wit.is_null()) else tx.serialize_without_witness()
    # Round-trip sanity check under Blackcoin wire format
    check = CTransaction()
    check.deserialize(io_bytes(raw))
    assert check.version == tx.version
    assert len(check.vin) == len(tx.vin)
    assert len(check.vout) == len(tx.vout)
    return raw.hex()


def io_bytes(b: bytes):
    import io
    return io.BytesIO(b)


def btc_hex_to_blk(
    btc_hex: str,
    *,
    ntime: int = DEFAULT_NTIME,
    fix_empty_vout: bool = True,
) -> str:
    """Convert a Bitcoin wire-format transaction hex (no nTime) to Blackcoin wire format."""
    b = bytes.fromhex(btc_hex)
    pos = 0
    version_u32 = struct.unpack_from("<I", b, pos)[0]
    version_i32 = struct.unpack_from("<i", b, pos)[0]
    pos += 4

    def read_vi() -> int:
        nonlocal pos
        v = b[pos]
        pos += 1
        if v < 0xFD:
            return v
        if v == 0xFD:
            v = struct.unpack_from("<H", b, pos)[0]
            pos += 2
            return v
        if v == 0xFE:
            v = struct.unpack_from("<I", b, pos)[0]
            pos += 4
            return v
        v = struct.unpack_from("<Q", b, pos)[0]
        pos += 8
        return v

    segwit = False
    if pos + 1 < len(b) and b[pos] == 0 and b[pos + 1] == 1:
        segwit = True
        pos += 2

    nin = read_vi()
    tx = CTransaction()
    tx.version = version_u32
    tx.nTime = ntime
    for _ in range(nin):
        prev_hash = int.from_bytes(b[pos:pos + 32], "little")
        pos += 32
        prev_n = struct.unpack_from("<I", b, pos)[0]
        pos += 4
        slen = read_vi()
        ssig = b[pos:pos + slen]
        pos += slen
        seq = struct.unpack_from("<I", b, pos)[0]
        pos += 4
        tx.vin.append(CTxIn(COutPoint(prev_hash, prev_n), ssig, seq))

    nout = read_vi()
    for _ in range(nout):
        val = struct.unpack_from("<q", b, pos)[0]
        pos += 8
        slen = read_vi()
        spk = b[pos:pos + slen]
        pos += slen
        if fix_empty_vout and val == 0 and len(spk) == 0:
            spk = bytes(CScript([OP_TRUE]))
        tx.vout.append(CTxOut(val, spk))

    if segwit:
        tx.wit.vtxinwit = []
        for _ in range(nin):
            nw = read_vi()
            w = CTxInWitness()
            for _ in range(nw):
                wl = read_vi()
                w.scriptWitness.stack.append(b[pos:pos + wl])
                pos += wl
            tx.wit.vtxinwit.append(w)

    tx.nLockTime = struct.unpack_from("<I", b, pos)[0]
    pos += 4
    assert pos == len(b), f"unexpected trailing bytes: {len(b) - pos}"
    assert (version_i32 < 2) == tx._has_legacy_time()
    return ser_tx(tx, force_witness=segwit)


def compact_push(data: bytes) -> bytes:
    """Canonical script push for data."""
    return bytes(CScript([data]))


def non_minimal_pushdata1(data: bytes) -> bytes:
    """Non-minimal OP_PUSHDATA1 push for data of length <= 75."""
    assert len(data) <= 75
    return bytes([OP_PUSHDATA1, len(data)]) + data


# ---------------------------------------------------------------------------
# Standard prevout hashes used across fixtures
# ---------------------------------------------------------------------------
TXID_1 = "0000000000000000000000000000000000000000000000000000000000000100"
TXID_2 = "0000000000000000000000000000000000000000000000000000000000000200"
TXID_3 = "0000000000000000000000000000000000000000000000000000000000000300"
TXID_NULL = "0000000000000000000000000000000000000000000000000000000000000000"
TXID_A = "1111111111111111111111111111111111111111111111111111111111111111"
TXID_B = "2222222222222222222222222222222222222222222222222222222222222222"
TXID_C = "3333333333333333333333333333333333333333333333333333333333333333"
OUT_OP1 = (0, bytes(CScript([OP_TRUE])))
OUT_OPRET = (0, bytes(CScript([OP_RETURN])))


def build_vectors() -> tuple[list, list]:
    valid: list = [
        ["The following are deserialized Blackcoin transactions which are valid."],
        ["Generated deterministically by contrib/devtools/gen-blackcoin-tx-vectors.py"],
        ["They are in the form"],
        ["[[[prevout hash, prevout index, prevout scriptPubKey, amount?], [input 2], ...],"],
        ["serializedTransaction, excluded verifyFlags]"],
        ["Objects that are only a single string (like this one) are ignored"],
    ]
    invalid: list = [
        ["The following are deserialized Blackcoin transactions which are invalid."],
        ["Generated deterministically by contrib/devtools/gen-blackcoin-tx-vectors.py"],
        ["They are in the form"],
        ["[[[prevout hash, prevout index, prevout scriptPubKey, amount?], [input 2], ...],"],
        ["serializedTransaction, verifyFlags]"],
        ["Use BADTX for verifyFlags if it is expected to fail CheckTransaction()"],
        ["Objects that are only a single string (like this one) are ignored"],
    ]

    # Deterministic keys
    ku1 = make_key(1, compressed=False)
    ku2 = make_key(2, compressed=False)
    k1 = make_key(11, compressed=True)
    k2 = make_key(12, compressed=True)
    k3 = make_key(13, compressed=True)
    k4 = make_key(14, compressed=True)
    k5 = make_key(15, compressed=True)
    k6 = make_key(16, compressed=True)
    ksw = make_key(20, compressed=True)  # SegWit test key

    pku1, pku2 = ku1.get_pubkey().get_bytes(), ku2.get_pubkey().get_bytes()
    pk1, pk2, pk3 = k1.get_pubkey().get_bytes(), k2.get_pubkey().get_bytes(), k3.get_pubkey().get_bytes()
    pk4, pk5, pk6 = k4.get_pubkey().get_bytes(), k5.get_pubkey().get_bytes(), k6.get_pubkey().get_bytes()
    pksw = ksw.get_pubkey().get_bytes()

    # ------------------------------------------------------------------
    # Group 1: Bare 1-of-2 OP_CHECKMULTISIG (non-DER, high-S, NULLDUMMY)
    # ------------------------------------------------------------------
    ms_script = CScript([OP_1, pku1, pku2, OP_2, OP_CHECKMULTISIG])
    ms_str = f"1 0x41 0x{pku1.hex()} 0x41 0x{pku2.hex()} 2 OP_CHECKMULTISIG"
    ms_out = (1000000, bytes(p2pkh_script(pk1)))

    tx_ms = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [ms_out])
    sig_ms_nonder = sign_legacy(ku1, ms_script, tx_ms, 0, SIGHASH_ALL, high_s=True, neg_s=True)
    sig_ms_extra = sign_legacy(ku1, ms_script, tx_ms, 0, SIGHASH_ALL, high_s=True, neg_s=True, extra_tail=b"\xab")
    sig_ms_clean = sign_legacy(ku1, ms_script, tx_ms, 0, SIGHASH_ALL, high_s=False)

    valid.append(["Bare 1-of-2 OP_CHECKMULTISIG with negative-ASN.1 non-DER high-S signature"])
    tx_ms.vin[0].scriptSig = bytes(CScript([OP_0, sig_ms_nonder]))
    valid.append([[[TXID_1, 0, ms_str]], ser_tx(tx_ms), "DERSIG,LOW_S,STRICTENC"])

    valid.append(["OP_CHECKMULTISIG with an arbitrary extra byte stuffed into the signature at pos length - 2"])
    tx_ms.vin[0].scriptSig = bytes(CScript([OP_0, sig_ms_extra]))
    valid.append([[[TXID_1, 0, ms_str]], ser_tx(tx_ms), "DERSIG,LOW_S,STRICTENC"])

    valid.append(["OP_CHECKMULTISIG with non-empty dummy byte (0xff)"])
    tx_ms.vin[0].scriptSig = bytes(CScript([b"\xff", sig_ms_nonder]))
    valid.append([[[TXID_1, 0, ms_str]], ser_tx(tx_ms), "DERSIG,LOW_S,STRICTENC,NULLDUMMY"])

    valid.append(["OP_CHECKMULTISIG with OP_1 dummy"])
    tx_ms.vin[0].scriptSig = bytes(CScript([OP_1, sig_ms_nonder]))
    valid.append([[[TXID_1, 0, ms_str]], ser_tx(tx_ms), "DERSIG,LOW_S,STRICTENC,NULLDUMMY"])

    valid.append(["OP_CHECKMULTISIG with OP_1NEGATE dummy"])
    tx_ms.vin[0].scriptSig = bytes(CScript([OP_1NEGATE, sig_ms_nonder]))
    valid.append([[[TXID_1, 0, ms_str]], ser_tx(tx_ms), "DERSIG,LOW_S,STRICTENC,NULLDUMMY"])

    # Invalid counterpart for extra-junk scriptPubKey (upstream tx_invalid [7])
    tx_p2pk_orig = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [(5000000000, bytes(p2pkh_script(pk2)))])
    sig_p2pk_orig = sign_legacy(ku1, p2pk_script(pku1), tx_p2pk_orig, 0, SIGHASH_ALL)
    tx_p2pk_orig.vin[0].scriptSig = bytes(CScript([sig_p2pk_orig]))
    invalid.append(["Valid P2PK transaction with extra VERIFY 1 appended to scriptPubKey"])
    invalid.append([[[TXID_1, 0, f"0x41 0x{pku1.hex()} CHECKSIG VERIFY 1"]], ser_tx(tx_p2pk_orig), "NONE"])

    # ------------------------------------------------------------------
    # Group 2: 0-sequence P2PKH with SIGHASH type 0x00 and high-S DER
    # ------------------------------------------------------------------
    valid.append(["0-sequence P2PKH transaction with SIGHASH type 0 (not a defined hashtype) and high-S DER"])
    tx_sh0 = make_tx([(TXID_1, 0, b"", 0)], [(4000000, bytes(p2pkh_script(pk2)))])
    sig_sh0 = sign_legacy(ku2, p2pkh_script(pku2), tx_sh0, 0, 0x00, high_s=True)
    tx_sh0.vin[0].scriptSig = bytes(CScript([sig_sh0, pku2]))
    valid.append([[[TXID_1, 0, p2pkh_str(pku2)]], ser_tx(tx_sh0), "LOW_S,STRICTENC"])

    # ------------------------------------------------------------------
    # Group 3: CHECKSIGVERIFY 1 + FindAndDelete duplicated signature
    # ------------------------------------------------------------------
    spk_csv1 = CScript([OP_DUP, OP_HASH160, hash160(pk1), OP_EQUALVERIFY, OP_CHECKSIGVERIFY, OP_1])
    spk_csv1_str = f"DUP HASH160 0x14 0x{hash160(pk1).hex()} EQUALVERIFY CHECKSIGVERIFY 1"
    tx_csv1 = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [OUT_OP1])
    sig_csv1 = sign_legacy(k1, spk_csv1, tx_csv1, 0, SIGHASH_ALL)
    tx_csv1.vin[0].scriptSig = bytes(CScript([sig_csv1, pk1]))

    valid.append(["A nearly-standard transaction with CHECKSIGVERIFY 1 instead of CHECKSIG"])
    valid.append([[[TXID_1, 0, spk_csv1_str]], ser_tx(tx_csv1), "NONE"])

    valid.append(["Same as above, with the signature duplicated in scriptPubKey with standard pushdata prefix"])
    spk_csv1_dup = f"{spk_csv1_str} 0x{len(sig_csv1):02x} 0x{sig_csv1.hex()}"
    valid.append([[[TXID_1, 0, spk_csv1_dup]], ser_tx(tx_csv1), "CLEANSTACK,CONST_SCRIPTCODE"])

    # Invalid FindAndDelete variants of Group 3
    invalid.append(["CHECKSIGVERIFY 1 with duplicated sig using non-standard OP_PUSHDATA1 in scriptPubKey"])
    spk_csv1_badpush = f"{spk_csv1_str} 0x4c 0x{len(sig_csv1):02x} 0x{sig_csv1.hex()}"
    invalid.append([[[TXID_1, 0, spk_csv1_badpush]], ser_tx(tx_csv1), "NONE"])

    invalid.append(["Same as above, with sig in scriptSig also pushed with non-standard OP_PUSHDATA1"])
    tx_csv1_badpush = make_tx([(TXID_1, 0, non_minimal_pushdata1(sig_csv1) + compact_push(pk1), 0xFFFFFFFF)], [OUT_OP1])
    invalid.append([[[TXID_1, 0, spk_csv1_badpush]], ser_tx(tx_csv1_badpush), "NONE"])

    invalid.append(["CHECKSIGVERIFY 1 with duplicated sig using different hashtype suffix (0x81)"])
    sig_csv1_acp = sig_csv1[:-1] + bytes([SIGHASH_ALL | SIGHASH_ANYONECANPAY])
    spk_csv1_diffht = f"{spk_csv1_str} 0x{len(sig_csv1_acp):02x} 0x{sig_csv1_acp.hex()}"
    invalid.append([[[TXID_1, 0, spk_csv1_diffht]], ser_tx(tx_csv1), "NONE"])

    # Invalid P2SH (non-sig, upstream tx_invalid [19])
    invalid.append(["An invalid P2SH Transaction"])
    invalid.append([
        [[TXID_1, 0, "HASH160 0x14 0x7a052c840ba73af26755de42cf01cc9e0a49fef0 EQUAL"]],
        btc_hex_to_blk("010000000100010000000000000000000000000000000000000000000000000000000000000000000009085768617420697320ffffffff010000000000000000015100000000"),
        "P2SH",
    ])

    # ------------------------------------------------------------------
    # Group 4: 2-input P2PKH with negative ASN.1 integer in DER sig
    # ------------------------------------------------------------------
    valid.append(["2-input P2PKH containing a negative ASN.1 integer (non-strict-DER) and high-S"])
    tx_negasn = make_tx(
        [(TXID_1, 0, b"", 0xFFFFFFFF), (TXID_2, 1, b"", 0xFFFFFFFF)],
        [(5430000, bytes(p2pkh_script(pk3)))],
    )
    sig_na0 = sign_legacy(ku1, p2pkh_script(pku1), tx_negasn, 0, SIGHASH_ALL, high_s=True, neg_s=True)
    sig_na1 = sign_legacy(ku1, p2pkh_script(pku1), tx_negasn, 1, SIGHASH_ALL, high_s=True, neg_s=True)
    tx_negasn.vin[0].scriptSig = bytes(CScript([sig_na0, pku1]))
    tx_negasn.vin[1].scriptSig = bytes(CScript([sig_na1, pku1]))
    valid.append([[[TXID_1, 0, p2pkh_str(pku1)], [TXID_2, 1, p2pkh_str(pku1)]], ser_tx(tx_negasn), "DERSIG,LOW_S,STRICTENC"])

    # ------------------------------------------------------------------
    # Group 5: SIGHASH_SINGLE bug (input index >= vout.size -> signs 0x01)
    # ------------------------------------------------------------------
    valid.append(["SIGHASH_SINGLE bug: input index >= output count signs constant 1"])
    tx_ssbug = make_tx([(TXID_2, 0, bytes(CScript([OP_1])), 0xFFFFFFFF), (TXID_1, 0, b"", 0xFFFFFFFF)], [OUT_OP1])
    sig_ssbug = sign_hash(k2, HASH_ONE, SIGHASH_SINGLE)
    tx_ssbug.vin[1].scriptSig = bytes(CScript([sig_ssbug, pk2]))
    valid.append([[[TXID_2, 0, "1"], [TXID_1, 0, p2pkh_str(pk2)]], ser_tx(tx_ssbug), "CLEANSTACK"])

    # ------------------------------------------------------------------
    # Group 6: SIGHASH_SINGLE|SIGHASH_ANYONECANPAY (3 inputs, 2 outputs)
    # ------------------------------------------------------------------
    valid.append(["SIGHASH_SINGLE|SIGHASH_ANYONECANPAY inputs (including out-of-range 3rd input)"])
    tx_ssacp = make_tx(
        [(TXID_1, 1, b"", 0xFFFFFFFF), (TXID_2, 1, b"", 0xFFFFFFFF), (TXID_3, 1, b"", 0xFFFFFFFF)],
        [(650000000, bytes(p2pkh_script(pk1))), (29000000, bytes(p2pkh_script(pk2)))],
    )
    for idx, (k, pk) in enumerate([(k1, pk1), (k2, pk2), (k3, pk3)]):
        sig = sign_legacy(k, p2pkh_script(pk), tx_ssacp, idx, SIGHASH_SINGLE | SIGHASH_ANYONECANPAY)
        tx_ssacp.vin[idx].scriptSig = bytes(CScript([sig, pk]))
    valid.append([
        [[TXID_1, 1, p2pkh_str(pk1)], [TXID_2, 1, p2pkh_str(pk2)], [TXID_3, 1, p2pkh_str(pk3)]],
        ser_tx(tx_ssacp),
        "NONE",
    ])

    # ------------------------------------------------------------------
    # Group 7: P2SH + CheckTransaction() valid & BADTX tests
    # ------------------------------------------------------------------
    redeem_p2pk = p2pk_script(pk1)
    tx_p2sh = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [OUT_OP1])
    sig_p2sh = sign_legacy(k1, redeem_p2pk, tx_p2sh, 0, SIGHASH_ALL, high_s=True)
    tx_p2sh.vin[0].scriptSig = bytes(CScript([sig_p2sh, bytes(redeem_p2pk)]))
    valid.append(["A valid P2SH transaction using BIP 16"])
    valid.append([[[TXID_1, 0, p2sh_str(redeem_p2pk)]], ser_tx(tx_p2sh), "LOW_S"])

    valid.append(["Tests for CheckTransaction()"])
    valid.append(["MAX_MONEY output (Blackcoin MAX_MONEY == INT64_MAX)"])
    tx_max = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [(INT64_MAX, bytes(CScript([OP_TRUE])))])
    sig_max = sign_legacy(k1, redeem_p2pk, tx_max, 0, SIGHASH_ALL, high_s=True)
    tx_max.vin[0].scriptSig = bytes(CScript([sig_max, bytes(redeem_p2pk)]))
    valid.append([[[TXID_1, 0, p2sh_str(redeem_p2pk)]], ser_tx(tx_max), "LOW_S"])

    valid.append(["MAX_MONEY output + 0-value non-empty output"])
    tx_max0 = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [(INT64_MAX, bytes(CScript([OP_TRUE]))), OUT_OP1])
    sig_max0 = sign_legacy(k1, redeem_p2pk, tx_max0, 0, SIGHASH_ALL, high_s=True)
    tx_max0.vin[0].scriptSig = bytes(CScript([sig_max0, bytes(redeem_p2pk)]))
    valid.append([[[TXID_1, 0, p2sh_str(redeem_p2pk)]], ser_tx(tx_max0), "LOW_S"])

    valid.append(["Coinbase of size 2"])
    tx_cb2 = make_tx([(TXID_NULL, 0xFFFFFFFF, b"\x51\x51", 0xFFFFFFFF)], [OUT_OP1])
    valid.append([[[TXID_NULL, -1, "1"]], ser_tx(tx_cb2), "CLEANSTACK"])

    valid.append(["Coinbase of size 100"])
    tx_cb100 = make_tx([(TXID_NULL, 0xFFFFFFFF, b"\x51" * 100, 0xFFFFFFFF)], [OUT_OP1])
    valid.append([[[TXID_NULL, -1, "1"]], ser_tx(tx_cb100), "CLEANSTACK"])

    # BADTX vectors (all 9 upstream cases adapted to Blackcoin + Blackcoin empty-output case)
    invalid.append(["Tests for CheckTransaction()"])
    invalid.append(["No outputs"])
    tx_bad_noout = make_tx([(TXID_1, 0, bytes(CScript([sig_p2sh, bytes(redeem_p2pk)])), 0xFFFFFFFF)], [])
    invalid.append([[[TXID_1, 0, p2sh_str(redeem_p2pk)]], ser_tx(tx_bad_noout), "BADTX"])

    invalid.append(["Blackcoin: empty output (nValue == 0 && scriptPubKey.empty()) fails bad-txns-vout-empty"])
    tx_bad_empty_vout = make_tx([(TXID_1, 0, bytes(CScript([sig_p2sh, bytes(redeem_p2pk)])), 0xFFFFFFFF)], [(0, b"")])
    invalid.append([[[TXID_1, 0, p2sh_str(redeem_p2pk)]], ser_tx(tx_bad_empty_vout), "BADTX"])

    invalid.append(["Negative output"])
    tx_bad_neg = make_tx([(TXID_1, 0, bytes(CScript([sig_p2sh, bytes(redeem_p2pk)])), 0xFFFFFFFF)], [(-1, bytes(CScript([OP_TRUE])))])
    invalid.append([[[TXID_1, 0, p2sh_str(redeem_p2pk)]], ser_tx(tx_bad_neg), "BADTX"])

    invalid.append(["MAX_MONEY + 1 output (INT64_MIN boundary on Blackcoin where MAX_MONEY == INT64_MAX)"])
    tx_bad_i64min = make_tx([(TXID_1, 0, bytes(CScript([sig_p2sh, bytes(redeem_p2pk)])), 0xFFFFFFFF)], [(INT64_MIN, bytes(CScript([OP_TRUE])))])
    invalid.append([[[TXID_1, 0, p2sh_str(redeem_p2pk)]], ser_tx(tx_bad_i64min), "BADTX"])

    invalid.append(["MAX_MONEY output + 1 output (overflows Blackcoin INT64_MAX total)"])
    tx_bad_sum = make_tx(
        [(TXID_1, 0, bytes(CScript([sig_p2sh, bytes(redeem_p2pk)])), 0xFFFFFFFF)],
        [(INT64_MAX, bytes(CScript([OP_TRUE]))), (1, bytes(CScript([OP_TRUE])))],
    )
    invalid.append([[[TXID_1, 0, p2sh_str(redeem_p2pk)]], ser_tx(tx_bad_sum), "BADTX"])

    invalid.append(["Duplicate inputs"])
    tx_bad_dup = make_tx(
        [
            (TXID_1, 0, bytes(CScript([sig_p2sh, bytes(redeem_p2pk)])), 0xFFFFFFFF),
            (TXID_1, 0, bytes(CScript([sig_p2sh, bytes(redeem_p2pk)])), 0xFFFFFFFF),
        ],
        [OUT_OP1],
    )
    invalid.append([[[TXID_1, 0, p2sh_str(redeem_p2pk)]], ser_tx(tx_bad_dup), "BADTX"])

    invalid.append(["Coinbase of size 1"])
    tx_bad_cb1 = make_tx([(TXID_NULL, 0xFFFFFFFF, b"\x51", 0xFFFFFFFF)], [OUT_OP1])
    invalid.append([[[TXID_NULL, -1, "1"]], ser_tx(tx_bad_cb1), "BADTX"])

    invalid.append(["Coinbase of size 101"])
    tx_bad_cb101 = make_tx([(TXID_NULL, 0xFFFFFFFF, b"\x51" * 101, 0xFFFFFFFF)], [OUT_OP1])
    invalid.append([[[TXID_NULL, -1, "1"]], ser_tx(tx_bad_cb101), "BADTX"])

    invalid.append(["Null txin, but without being a coinbase (two inputs)"])
    tx_bad_null0 = make_tx([(TXID_NULL, 0xFFFFFFFF, b"", 0xFFFFFFFF), (TXID_1, 0, b"", 0xFFFFFFFF)], [OUT_OP1])
    invalid.append([[[TXID_NULL, -1, "1"], [TXID_1, 0, "1"]], ser_tx(tx_bad_null0), "BADTX"])
    tx_bad_null1 = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF), (TXID_NULL, 0xFFFFFFFF, b"", 0xFFFFFFFF)], [OUT_OP1])
    invalid.append([[[TXID_1, 0, "1"], [TXID_NULL, -1, "1"]], ser_tx(tx_bad_null1), "BADTX"])

    # ------------------------------------------------------------------
    # Group 8: SIGHASH_ALL + SIGHASH_ANYONECANPAY sequence tests
    # ------------------------------------------------------------------
    tx_acp = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF), (TXID_2, 0, b"", 0xFFFFFFFF)], [(1, bytes(CScript([OP_TRUE])))])
    sig_acp0 = sign_legacy(k1, p2pk_script(pk1), tx_acp, 0, SIGHASH_ALL)
    sig_acp1 = sign_legacy(k1, p2pk_script(pk1), tx_acp, 1, SIGHASH_ALL | SIGHASH_ANYONECANPAY)
    tx_acp.vin[0].scriptSig = bytes(CScript([sig_acp0]))
    tx_acp.vin[1].scriptSig = bytes(CScript([sig_acp1]))
    valid.append(["First input signed with SIGHASH_ALL, second with SIGHASH_ALL|SIGHASH_ANYONECANPAY"])
    valid.append([[[TXID_1, 0, p2pk_str(pk1)], [TXID_2, 0, p2pk_str(pk1)]], ser_tx(tx_acp), "NONE"])

    tx_acp_seq = make_tx([(TXID_1, 0, b"", 1), (TXID_2, 0, b"", 0xFFFFFFFF)], [(1, bytes(CScript([OP_TRUE])))])
    sig_acp0_hi = sign_legacy(k1, p2pk_script(pk1), tx_acp_seq, 0, SIGHASH_ALL, high_s=True)
    tx_acp_seq.vin[0].scriptSig = bytes(CScript([sig_acp0_hi]))
    tx_acp_seq.vin[1].scriptSig = bytes(CScript([sig_acp1]))  # unchanged ANYONECANPAY sig!
    valid.append(["Same as above with input 0 sequence changed; input 1 ANYONECANPAY sig stays valid"])
    valid.append([[[TXID_1, 0, p2pk_str(pk1)], [TXID_2, 0, p2pk_str(pk1)]], ser_tx(tx_acp_seq), "LOW_S"])

    # Invalid counterpart: change input 1 sequence, invalidating input 0's SIGHASH_ALL sig
    tx_acp_bad = make_tx([(TXID_1, 0, bytes(CScript([sig_acp0_hi])), 1), (TXID_2, 0, b"", 1)], [(1, bytes(CScript([OP_TRUE])))])
    sig_acp1_new = sign_legacy(k1, p2pk_script(pk1), tx_acp_bad, 1, SIGHASH_ALL | SIGHASH_ANYONECANPAY)
    tx_acp_bad.vin[1].scriptSig = bytes(CScript([sig_acp1_new]))
    invalid.append(["Changing ANYONECANPAY input sequence invalidates input 0's SIGHASH_ALL signature"])
    invalid.append([[[TXID_1, 0, p2pk_str(pk1)], [TXID_2, 0, p2pk_str(pk1)]], ser_tx(tx_acp_bad), "NONE"])

    # ------------------------------------------------------------------
    # Group 9: 3-input 3-output SIGHASH_SINGLE
    # ------------------------------------------------------------------
    valid.append(["3-input 3-output transaction with SIGHASH_SINGLE signatures"])
    tx_ss3 = make_tx(
        [(TXID_1, 0, b"", 0xFFFFFFFF), (TXID_2, 1, b"", 0xFFFFFFFF), (TXID_3, 1, b"", 0xFFFFFFFF)],
        [(2000000, bytes(p2pkh_script(pk1))), (2000000, bytes(p2pkh_script(pk2))), (1900000, bytes(p2pkh_script(pk3)))],
    )
    for idx, hi in [(0, False), (1, False), (2, True)]:
        s = sign_legacy(k1, p2pkh_script(pk1), tx_ss3, idx, SIGHASH_SINGLE, high_s=hi)
        tx_ss3.vin[idx].scriptSig = bytes(CScript([s, pk1]))
    valid.append([
        [[TXID_1, 0, p2pkh_str(pk1)], [TXID_2, 1, p2pkh_str(pk1)], [TXID_3, 1, p2pkh_str(pk1)]],
        ser_tx(tx_ss3),
        "LOW_S",
    ])

    # ------------------------------------------------------------------
    # Group 10: OP_PUSHDATA1 with length 0xae (174, negative if signed)
    # ------------------------------------------------------------------
    valid.append(["Spends an input pushing via OP_PUSHDATA1 with length 0xae (negative when read as signed)"])
    blob174 = bytes([0x61 + (i % 26) for i in range(174)])
    spk_pd1 = CScript([blob174, OP_DROP, OP_DUP, OP_HASH160, hash160(pku1), OP_EQUALVERIFY, OP_CHECKSIG])
    spk_pd1_str = f"0x4c 0xae 0x{blob174.hex()} DROP {p2pkh_str(pku1)}"
    tx_pd1 = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [(10000000, bytes(p2pkh_script(pk1)))])
    sig_pd1 = sign_legacy(ku1, spk_pd1, tx_pd1, 0, SIGHASH_ALL)
    tx_pd1.vin[0].scriptSig = bytes(CScript([sig_pd1, pku1]))
    valid.append([[[TXID_1, 0, spk_pd1_str]], ser_tx(tx_pd1), "NONE"])

    # ------------------------------------------------------------------
    # Group 11: P2SH 2-of-3 CHECKMULTISIG (correct vs swapped order)
    # ------------------------------------------------------------------
    redeem_2of3 = CScript([OP_2, pk1, pk2, pk3, OP_3, OP_CHECKMULTISIG])
    tx_2of3 = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [(80000, bytes(p2pkh_script(pk1)))])
    sig_2of3_1 = sign_legacy(k1, redeem_2of3, tx_2of3, 0, SIGHASH_ALL)
    sig_2of3_3 = sign_legacy(k3, redeem_2of3, tx_2of3, 0, SIGHASH_ALL, high_s=True)
    tx_2of3.vin[0].scriptSig = bytes(CScript([OP_0, sig_2of3_1, sig_2of3_3, bytes(redeem_2of3)]))
    valid.append(["P2SH 2-of-3 CHECKMULTISIG with correct signature order"])
    valid.append([[[TXID_1, 0, p2sh_str(redeem_2of3)]], ser_tx(tx_2of3), "LOW_S"])

    tx_2of3_bad = make_tx([(TXID_1, 0, bytes(CScript([OP_0, sig_2of3_3, sig_2of3_1, bytes(redeem_2of3)])), 0xFFFFFFFF)], [(80000, bytes(p2pkh_script(pk1)))])
    invalid.append(["CHECKMULTISIG with incorrect signature order"])
    invalid.append([[[TXID_1, 0, p2sh_str(redeem_2of3)]], ser_tx(tx_2of3_bad), "P2SH"])

    # Invalid bare CHECKMULTISIG NULLDUMMY tests (clean low-S DER sig so NULLDUMMY is minimal!)
    invalid.append(["OP_CHECKMULTISIG with the dummy value missing"])
    tx_ms_nodummy = make_tx([(TXID_1, 0, bytes(CScript([sig_ms_clean])), 0xFFFFFFFF)], [ms_out])
    invalid.append([[[TXID_1, 0, ms_str]], ser_tx(tx_ms_nodummy), "NONE"])

    invalid.append(["CHECKMULTISIG SCRIPT_VERIFY_NULLDUMMY tests:"])
    invalid.append(["OP_CHECKMULTISIG with non-empty dummy (0x01 0x00)"])
    tx_ms_d0 = make_tx([(TXID_1, 0, bytes(CScript([b"\x00", sig_ms_clean])), 0xFFFFFFFF)], [ms_out])
    invalid.append([[[TXID_1, 0, ms_str]], ser_tx(tx_ms_d0), "NULLDUMMY"])

    invalid.append(["As above, using OP_1"])
    tx_ms_d1 = make_tx([(TXID_1, 0, bytes(CScript([OP_1, sig_ms_clean])), 0xFFFFFFFF)], [ms_out])
    invalid.append([[[TXID_1, 0, ms_str]], ser_tx(tx_ms_d1), "NULLDUMMY"])

    invalid.append(["As above, using OP_1NEGATE"])
    tx_ms_dm1 = make_tx([(TXID_1, 0, bytes(CScript([OP_1NEGATE, sig_ms_clean])), 0xFFFFFFFF)], [ms_out])
    invalid.append([[[TXID_1, 0, ms_str]], ser_tx(tx_ms_dm1), "NULLDUMMY"])

    invalid.append(["As above, with dummy byte missing"])
    invalid.append([[[TXID_1, 0, ms_str]], ser_tx(tx_ms_nodummy), "NONE"])

    # ------------------------------------------------------------------
    # Group 12: OP_CHECKSIG returning 0 on empty 0-length sig + valid sig (CLEANSTACK)
    # ------------------------------------------------------------------
    valid.append(["Relies on OP_CHECKSIG returning 0 on empty 0-length sig alongside a valid sig"])
    spk_empty_zero = CScript([pk1, OP_CHECKSIG, OP_NOT, OP_VERIFY, pk2, OP_CHECKSIG])
    spk_empty_zero_str = f"0x21 0x{pk1.hex()} CHECKSIG NOT VERIFY 0x21 0x{pk2.hex()} CHECKSIG"
    tx_ez = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [(7960000, bytes(p2pk_script(pk3)))])
    sig_ez = sign_legacy(k2, spk_empty_zero, tx_ez, 0, SIGHASH_ALL)
    tx_ez.vin[0].scriptSig = bytes(CScript([OP_1, sig_ez, OP_0]))
    valid.append([[[TXID_1, 0, spk_empty_zero_str]], ser_tx(tx_ez), "CLEANSTACK"])

    # ------------------------------------------------------------------
    # Group 13: Empty pubkey / empty signature / NULLFAIL / STRICTENC
    # ------------------------------------------------------------------
    valid.append(["Empty pubkey"])
    tx_epk = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [(1, bytes(p2pk_script(pk1)))])
    sig_epk = sign_legacy(k1, CScript([b"", OP_CHECKSIG, OP_NOT]), tx_epk, 0, SIGHASH_ALL)
    tx_epk.vin[0].scriptSig = bytes(CScript([sig_epk]))
    valid.append([[[TXID_1, 0, "0x00 CHECKSIG NOT"]], ser_tx(tx_epk), "STRICTENC,NULLFAIL"])

    valid.append(["Empty signature"])
    tx_esig = make_tx([(TXID_1, 0, bytes(CScript([OP_0])), 0xFFFFFFFF)], [(1, bytes(p2pk_script(pk1)))])
    valid.append([[[TXID_1, 0, f"0x21 0x{pk1.hex()} CHECKSIG NOT"]], ser_tx(tx_esig), "NONE"])

    # 1 0x00 <pk1> 2 CHECKMULTISIG (valid sig matches pk1 first; 0x00 never checked)
    spk_m_0pk = CScript([OP_1, b"", pk1, OP_2, OP_CHECKMULTISIG])
    tx_m_0pk = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [(1, bytes(p2pk_script(pk2)))])
    sig_m_0pk = sign_legacy(k1, spk_m_0pk, tx_m_0pk, 0, SIGHASH_ALL)
    tx_m_0pk.vin[0].scriptSig = bytes(CScript([OP_0, sig_m_0pk]))
    valid.append([[[TXID_1, 0, f"1 0x00 0x21 0x{pk1.hex()} 2 CHECKMULTISIG"]], ser_tx(tx_m_0pk), "NONE"])

    # 1 <pk1> 0x00 2 CHECKMULTISIG (0x00 checked first -> STRICTENC fails, then pk1 matches)
    spk_m_pk0 = CScript([OP_1, pk1, b"", OP_2, OP_CHECKMULTISIG])
    tx_m_pk0 = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [(1, bytes(p2pk_script(pk1)))])
    sig_m_pk0 = sign_legacy(k1, spk_m_pk0, tx_m_pk0, 0, SIGHASH_ALL)
    tx_m_pk0.vin[0].scriptSig = bytes(CScript([OP_0, sig_m_pk0]))
    valid.append([[[TXID_1, 0, f"1 0x21 0x{pk1.hex()} 0x00 2 CHECKMULTISIG"]], ser_tx(tx_m_pk0), "STRICTENC"])

    # 2 <pk1> <pk2> 2 CHECKMULTISIG NOT with [0, sig, 0] -> NULLFAIL
    spk_m_nf = CScript([OP_2, pk1, pk2, OP_2, OP_CHECKMULTISIG, OP_NOT])
    spk_m_nf_str = f"2 0x21 0x{pk1.hex()} 0x21 0x{pk2.hex()} 2 CHECKMULTISIG NOT"
    tx_nf1 = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [(1, bytes(p2pk_script(pk1)))])
    sig_nf1 = sign_legacy(k1, spk_m_nf, tx_nf1, 0, SIGHASH_ALL)
    tx_nf1.vin[0].scriptSig = bytes(CScript([OP_0, sig_nf1, OP_0]))
    valid.append([[[TXID_1, 0, spk_m_nf_str]], ser_tx(tx_nf1), "NULLFAIL"])

    tx_nf2 = make_tx([(TXID_2, 0, b"", 0xFFFFFFFF)], [(1, bytes(p2pk_script(pk1)))])
    sig_nf2 = sign_legacy(k2, spk_m_nf, tx_nf2, 0, SIGHASH_ALL)
    tx_nf2.vin[0].scriptSig = bytes(CScript([OP_0, OP_0, sig_nf2]))
    valid.append([[[TXID_2, 0, spk_m_nf_str]], ser_tx(tx_nf2), "NULLFAIL"])

    # Empty stack when running CHECKSIG (invalid)
    invalid.append(["Empty stack when we try to run CHECKSIG"])
    tx_estack = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [(1, bytes(p2pk_script(pk1)))])
    invalid.append([[[TXID_1, 0, f"0x21 0x{pk1.hex()} CHECKSIG NOT"]], ser_tx(tx_estack), "NONE"])

    # ------------------------------------------------------------------
    # Group 14: OP_CODESEPARATOR & FindAndDelete (12 valid + 12 CONST_SCRIPTCODE invalid + 2 inverted IF)
    # ------------------------------------------------------------------
    const_sc_invalid: list = []
    valid.append(["OP_CODESEPARATOR tests"])

    # 14.1 CODESEPARATOR <pk> CHECKSIG
    valid.append(["Test that SignatureHash() removes OP_CODESEPARATOR with FindAndDelete()"])
    s_cs1 = CScript([OP_CODESEPARATOR, pk1, OP_CHECKSIG])
    s_cs1_str = f"CODESEPARATOR 0x21 0x{pk1.hex()} CHECKSIG"
    tx_cs1 = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [OUT_OPRET])
    tx_cs1.vin[0].scriptSig = bytes(CScript([sign_legacy(k1, CScript([pk1, OP_CHECKSIG]), tx_cs1, 0, high_s=True)]))
    valid.append([[[TXID_1, 0, s_cs1_str]], ser_tx(tx_cs1), "CONST_SCRIPTCODE,LOW_S"])
    const_sc_invalid.append((None, [[[TXID_1, 0, s_cs1_str]], ser_tx(tx_cs1), "CONST_SCRIPTCODE"]))

    # 14.2 CODESEPARATOR CODESEPARATOR <pk> CHECKSIG
    s_cs2_str = f"CODESEPARATOR CODESEPARATOR 0x21 0x{pk1.hex()} CHECKSIG"
    tx_cs2 = make_tx([(TXID_2, 0, b"", 0xFFFFFFFF)], [OUT_OPRET])
    tx_cs2.vin[0].scriptSig = bytes(CScript([sign_legacy(k1, CScript([pk1, OP_CHECKSIG]), tx_cs2, 0, high_s=True)]))
    valid.append([[[TXID_2, 0, s_cs2_str]], ser_tx(tx_cs2), "CONST_SCRIPTCODE,LOW_S"])
    const_sc_invalid.append((None, [[[TXID_2, 0, s_cs2_str]], ser_tx(tx_cs2), "CONST_SCRIPTCODE"]))

    # 14.3 <pk> CODESEPARATOR CHECKSIG
    valid.append(["Hashed data starts at the CODESEPARATOR"])
    s_cs3_str = f"0x21 0x{pk1.hex()} CODESEPARATOR CHECKSIG"
    tx_cs3 = make_tx([(TXID_3, 0, b"", 0xFFFFFFFF)], [OUT_OPRET])
    tx_cs3.vin[0].scriptSig = bytes(CScript([sign_legacy(k1, CScript([OP_CHECKSIG]), tx_cs3, 0, high_s=True)]))
    valid.append([[[TXID_3, 0, s_cs3_str]], ser_tx(tx_cs3), "CONST_SCRIPTCODE,LOW_S"])
    const_sc_invalid.append((None, [[[TXID_3, 0, s_cs3_str]], ser_tx(tx_cs3), "CONST_SCRIPTCODE"]))

    # 14.4 <pk> CHECKSIGVERIFY CODESEPARATOR <pk> CHECKSIGVERIFY CODESEPARATOR 1
    valid.append(["But only if execution has reached it"])
    s_cs4 = CScript([pk1, OP_CHECKSIGVERIFY, OP_CODESEPARATOR, pk1, OP_CHECKSIGVERIFY, OP_CODESEPARATOR, OP_1])
    s_cs4_str = f"0x21 0x{pk1.hex()} CHECKSIGVERIFY CODESEPARATOR 0x21 0x{pk1.hex()} CHECKSIGVERIFY CODESEPARATOR 1"
    tx_cs4 = make_tx([(TXID_A, 0, b"", 0xFFFFFFFF)], [OUT_OPRET])
    # First CHECKSIGVERIFY runs before any CODESEPARATOR (full script with CODESEPARATORs stripped)
    sig_cs4_first = sign_legacy(k1, s_cs4, tx_cs4, 0, high_s=True)
    # Second CHECKSIGVERIFY runs after first CODESEPARATOR
    s_cs4_after = CScript([pk1, OP_CHECKSIGVERIFY, OP_CODESEPARATOR, OP_1])
    sig_cs4_second = sign_legacy(k1, s_cs4_after, tx_cs4, 0, high_s=True)
    # Stack order: top is consumed by first CHECKSIGVERIFY
    tx_cs4.vin[0].scriptSig = bytes(CScript([sig_cs4_second, sig_cs4_first]))
    valid.append([[[TXID_A, 0, s_cs4_str]], ser_tx(tx_cs4), "CONST_SCRIPTCODE,LOW_S"])
    const_sc_invalid.append((None, [[[TXID_A, 0, s_cs4_str]], ser_tx(tx_cs4), "CONST_SCRIPTCODE"]))

    # 14.5 & 14.6 IF CODESEPARATOR ENDIF <pk2> CHECKSIGVERIFY CODESEPARATOR 1
    s_cs_if = CScript([OP_IF, OP_CODESEPARATOR, OP_ENDIF, pk2, OP_CHECKSIGVERIFY, OP_CODESEPARATOR, OP_1])
    s_cs_if_str = f"IF CODESEPARATOR ENDIF 0x21 0x{pk2.hex()} CHECKSIGVERIFY CODESEPARATOR 1"
    tx_cs_if0 = make_tx([(TXID_A, 0, b"", 0xFFFFFFFF)], [OUT_OPRET])
    sig_if_unexec = sign_legacy(k2, s_cs_if, tx_cs_if0, 0, high_s=True)
    tx_cs_if0.vin[0].scriptSig = bytes(CScript([sig_if_unexec, OP_0]))
    valid.append(["CODESEPARATOR in an unexecuted IF block does not change what is hashed"])
    valid.append([[[TXID_A, 0, s_cs_if_str]], ser_tx(tx_cs_if0), "CONST_SCRIPTCODE,LOW_S"])
    const_sc_invalid.append(("CODESEPARATOR in an unexecuted IF block is still invalid", [[[TXID_A, 0, s_cs_if_str]], ser_tx(tx_cs_if0), "CONST_SCRIPTCODE"]))

    tx_cs_if1 = make_tx([(TXID_A, 0, b"", 0xFFFFFFFF)], [OUT_OPRET])
    s_cs_if_after = CScript([OP_ENDIF, pk2, OP_CHECKSIGVERIFY, OP_CODESEPARATOR, OP_1])
    sig_if_exec = sign_legacy(k2, s_cs_if_after, tx_cs_if1, 0, high_s=False)
    tx_cs_if1.vin[0].scriptSig = bytes(CScript([sig_if_exec, OP_1]))
    valid.append(["As above, with the IF block executed"])
    valid.append([[[TXID_A, 0, s_cs_if_str]], ser_tx(tx_cs_if1), "CONST_SCRIPTCODE"])
    const_sc_invalid.append(("CODESEPARATOR in an executed IF block is invalid", [[[TXID_A, 0, s_cs_if_str]], ser_tx(tx_cs_if1), "CONST_SCRIPTCODE"]))

    # Inverted IF-block invalid tests
    invalid.append(["Inverted versions of tx_valid CODESEPARATOR IF block tests"])
    tx_cs_if0_inv = make_tx([(TXID_A, 0, bytes(CScript([sig_if_unexec, OP_1])), 0xFFFFFFFF)], [OUT_OPRET])
    invalid.append(["CODESEPARATOR in an unexecuted IF block does not change what is hashed"])
    invalid.append([[[TXID_A, 0, s_cs_if_str]], ser_tx(tx_cs_if0_inv), "NONE"])
    tx_cs_if1_inv = make_tx([(TXID_A, 0, bytes(CScript([sig_if_exec, OP_0])), 0xFFFFFFFF)], [OUT_OPRET])
    invalid.append(["As above, with the IF block executed"])
    invalid.append([[[TXID_A, 0, s_cs_if_str]], ser_tx(tx_cs_if1_inv), "NONE"])

    # 14.7 CHECKSIG is legal in scriptSigs
    valid.append(["CHECKSIG is legal in scriptSigs"])
    tx_ss_cs = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [OUT_OPRET])
    sig_outer = sign_legacy(k1, p2pkh_script(pk1), tx_ss_cs, 0, high_s=False)
    sc_inner = CScript([OP_NOP, pk1, OP_CHECKSIG, sig_outer, pk1])
    sig_inner = sign_legacy(k1, sc_inner, tx_ss_cs, 0, high_s=True)
    tx_ss_cs.vin[0].scriptSig = bytes(CScript([OP_NOP, sig_inner, pk1, OP_CHECKSIG, sig_outer, pk1]))
    valid.append([[[TXID_1, 0, p2pkh_str(pk1)]], ser_tx(tx_ss_cs), "SIGPUSHONLY,CONST_SCRIPTCODE,LOW_S,CLEANSTACK"])
    const_sc_invalid.append(("Using CHECKSIG with signatures in scriptSigs will trigger FindAndDelete, which is invalid", [[[TXID_1, 0, p2pkh_str(pk1)]], ser_tx(tx_ss_cs), "CONST_SCRIPTCODE"]))

    # 14.8 Same semantics for OP_CODESEPARATOR in scriptSig
    valid.append(["Same semantics for OP_CODESEPARATOR"])
    tx_ss_csep = make_tx([(TXID_2, 1, b"", 0xFFFFFFFF)], [OUT_OPRET])
    sig_outer2 = sign_legacy(k1, p2pkh_script(pk1), tx_ss_csep, 0, high_s=True)
    sc_inner2 = CScript([OP_NOP, pk1, OP_CHECKSIG, sig_outer2, OP_CODESEPARATOR, pk1])
    sig_inner2 = sign_legacy(k1, sc_inner2, tx_ss_csep, 0, high_s=True)
    tx_ss_csep.vin[0].scriptSig = bytes(
        CScript([b"deadbeef", OP_DROP, OP_CODESEPARATOR, OP_NOP, sig_inner2, pk1, OP_CHECKSIG, sig_outer2, OP_CODESEPARATOR, pk1])
    )
    valid.append([[[TXID_2, 1, p2pkh_str(pk1)]], ser_tx(tx_ss_csep), "SIGPUSHONLY,CONST_SCRIPTCODE,LOW_S,CLEANSTACK"])
    const_sc_invalid.append(("OP_CODESEPARATOR in scriptSig is invalid", [[[TXID_2, 1, p2pkh_str(pk1)]], ser_tx(tx_ss_csep), "CONST_SCRIPTCODE"]))

    # 14.9 Multiple instances of one signature removed by FindAndDelete in scriptSig (all low-S!)
    valid.append(["Signatures are removed from the script they are in by FindAndDelete(); even multiple instances"])
    tx_ss_dup = make_tx([(TXID_3, 0, b"", 0xFFFFFFFF)], [OUT_OPRET])
    sig_outer3 = sign_legacy(k1, p2pkh_script(pk1), tx_ss_dup, 0, high_s=False)
    sc_inner3 = CScript([pk1, OP_CHECKSIG, sig_outer3, pk1])
    sig_inner3 = sign_legacy(k1, sc_inner3, tx_ss_dup, 0, high_s=False)
    tx_ss_dup.vin[0].scriptSig = bytes(CScript([sig_inner3, sig_inner3, pk1, OP_CHECKSIG, sig_outer3, pk1]))
    valid.append([[[TXID_3, 0, p2pkh_str(pk1)]], ser_tx(tx_ss_dup), "SIGPUSHONLY,CONST_SCRIPTCODE,CLEANSTACK"])
    const_sc_invalid.append(("Again, FindAndDelete() in scriptSig", [[[TXID_3, 0, p2pkh_str(pk1)]], ser_tx(tx_ss_dup), "CONST_SCRIPTCODE"]))

    # 14.10 FindAndDelete also removes instances ahead of the opcode being executed
    valid.append(["That also includes ahead of the opcode being executed"])
    tx_ss_ahead = make_tx([(TXID_B, 1, b"", 0xFFFFFFFF)], [OUT_OPRET])
    sig_outer4 = sign_legacy(k1, p2pkh_script(pk1), tx_ss_ahead, 0, high_s=True)
    sc_inner4 = CScript([pk1, OP_DROP, OP_CHECKSIG, sig_outer4, OP_DROP, pk1])
    sig_inner4 = sign_legacy(k1, sc_inner4, tx_ss_ahead, 0, high_s=True)
    tx_ss_ahead.vin[0].scriptSig = bytes(
        CScript([sig_inner4, sig_inner4, pk1, sig_inner4, OP_DROP, OP_CHECKSIG, sig_outer4, sig_inner4, OP_DROP, pk1])
    )
    valid.append([[[TXID_B, 1, p2pkh_str(pk1)]], ser_tx(tx_ss_ahead), "SIGPUSHONLY,CONST_SCRIPTCODE,LOW_S,CLEANSTACK"])
    const_sc_invalid.append((None, [[[TXID_B, 1, p2pkh_str(pk1)]], ser_tx(tx_ss_ahead), "CONST_SCRIPTCODE"]))

    # 14.11 CHECKMULTISIG FindAndDelete in P2SH redeemScript using SIGHASH_SINGLE bug (uint256::ONE)
    valid.append(["CHECKMULTISIG removes all signatures prior to hashing (P2SH redeemScript + SIGHASH_SINGLE bug)"])
    sig_one_hi = sign_hash(k2, HASH_ONE, SIGHASH_SINGLE, high_s=True)
    redeem_fad = CScript([OP_2, sig_one_hi, pk2, pk2, OP_3, OP_CHECKMULTISIG])
    tx_cm_p2sh = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF), (TXID_2, 0, b"", 0xFFFFFFFF)], [(100000, bytes(CScript([OP_HASH160, hash160(redeem_fad), OP_EQUAL])))])
    sig_in0 = sign_legacy(k3, p2pkh_script(pk3), tx_cm_p2sh, 0, SIGHASH_ALL)
    redeem_fad_cleaned = FindAndDelete(redeem_fad, CScript([sig_one_hi]))
    sig_in1_all = sign_legacy(k2, redeem_fad_cleaned, tx_cm_p2sh, 1, SIGHASH_ALL, high_s=True)
    tx_cm_p2sh.vin[0].scriptSig = bytes(CScript([sig_in0, pk3]))
    tx_cm_p2sh.vin[1].scriptSig = bytes(CScript([OP_0, sig_one_hi, sig_in1_all, bytes(redeem_fad)]))
    valid.append([[[TXID_1, 0, p2pkh_str(pk3)], [TXID_2, 0, p2sh_str(redeem_fad)]], ser_tx(tx_cm_p2sh), "CONST_SCRIPTCODE,LOW_S"])
    const_sc_invalid.append(("FindAndDelete() in redeemScript", [[[TXID_1, 0, p2pkh_str(pk3)], [TXID_2, 0, p2sh_str(redeem_fad)]], ser_tx(tx_cm_p2sh), "P2SH,CONST_SCRIPTCODE"]))

    # 14.12 Same idea with bare CHECKMULTISIG
    valid.append(["Same idea, with bare CHECKMULTISIG"])
    bare_fad_str = f"2 0x{len(sig_one_hi):02x} 0x{sig_one_hi.hex()} 0x21 0x{pk2.hex()} 0x21 0x{pk2.hex()} 3 CHECKMULTISIG"
    tx_cm_bare = make_tx([(TXID_3, 0, b"", 0xFFFFFFFF), (TXID_3, 1, b"", 0xFFFFFFFF)], [(100000, bytes(p2pkh_script(pk1)))])
    sig_bare0 = sign_legacy(k3, p2pkh_script(pk3), tx_cm_bare, 0, SIGHASH_ALL)
    tx_cm_bare.vin[0].scriptSig = bytes(CScript([sig_bare0, pk3]))
    tx_cm_bare.vin[1].scriptSig = bytes(CScript([OP_0, sig_one_hi, sig_one_hi]))
    valid.append([[[TXID_3, 0, p2pkh_str(pk3)], [TXID_3, 1, bare_fad_str]], ser_tx(tx_cm_bare), "CONST_SCRIPTCODE,LOW_S"])
    const_sc_invalid.append(("FindAndDelete() in bare CHECKMULTISIG", [[[TXID_3, 0, p2pkh_str(pk3)], [TXID_3, 1, bare_fad_str]], ser_tx(tx_cm_bare), "CONST_SCRIPTCODE"]))

    # ------------------------------------------------------------------
    # Group 15: CHECKLOCKTIMEVERIFY valid & invalid (exact upstream non-sig rows with Blackcoin nTime & OP_TRUE vout)
    # ------------------------------------------------------------------
    valid.append(["CHECKLOCKTIMEVERIFY tests"])
    cltv_valid_rows = [
        ("By-height locks, with argument == 0 and == tx nLockTime", "0 CHECKLOCKTIMEVERIFY 1", 0, 0, b"", "CLEANSTACK"),
        (None, "499999999 CHECKLOCKTIMEVERIFY", 0, 499999999, b"", "NONE"),
        (None, "0 CHECKLOCKTIMEVERIFY 1", 0, 499999999, b"", "CLEANSTACK"),
        ("By-time locks, with argument == tx nLockTime", "500000000 CHECKLOCKTIMEVERIFY", 0, 500000000, b"", "NONE"),
        (None, "4294967295 CHECKLOCKTIMEVERIFY", 0, 4294967295, b"", "NONE"),
        (None, "500000000 CHECKLOCKTIMEVERIFY", 0, 4294967295, b"", "NONE"),
        ("Any non-maxint nSequence is fine", "0 CHECKLOCKTIMEVERIFY 1", 0xFFFFFFFE, 0, b"", "CLEANSTACK"),
        ("The argument can be calculated rather than created directly by a PUSHDATA", "499999999 1ADD CHECKLOCKTIMEVERIFY", 0, 500000000, b"", "NONE"),
        ("Perhaps even by an ADD producing a 5-byte result", "2147483647 2147483647 ADD CHECKLOCKTIMEVERIFY", 0, 4294967294, b"", "NONE"),
        ("5 byte non-minimally-encoded arguments are valid", "0x05 0x0000000000 CHECKLOCKTIMEVERIFY 1", 0, 0, b"", "CLEANSTACK,MINIMALDATA"),
        ("Valid CHECKLOCKTIMEVERIFY in scriptSig", "1", 0, 1, b"\x51\xb1", "SIGPUSHONLY,CLEANSTACK"),
        ("Valid CHECKLOCKTIMEVERIFY in redeemScript", "HASH160 0x14 0xc5b93064159b3b2d6ab506a41b1f50463771b988 EQUAL", 0, 1, b"\x02\x51\xb1", "NONE"),
    ]
    for comment, spk, seq, lt, ssig, fl in cltv_valid_rows:
        if comment:
            valid.append([comment])
        tx = make_tx([(TXID_1, 0, ssig, seq)], [OUT_OP1], version=1, locktime=lt)
        valid.append([[[TXID_1, 0, spk]], ser_tx(tx), fl])

    invalid.append(["CHECKLOCKTIMEVERIFY tests"])
    cltv_invalid_rows = [
        ("By-height locks, with argument just beyond tx nLockTime", [[TXID_1, 0, "1 CHECKLOCKTIMEVERIFY"]], [(TXID_1, 0, b"", 0)], 0, "CHECKLOCKTIMEVERIFY"),
        (None, [[TXID_1, 0, "499999999 CHECKLOCKTIMEVERIFY"]], [(TXID_1, 0, b"", 0)], 499999998, "CHECKLOCKTIMEVERIFY"),
        ("By-time locks, with argument just beyond tx nLockTime", [[TXID_1, 0, "500000001 CHECKLOCKTIMEVERIFY"]], [(TXID_1, 0, b"", 0)], 500000000, "CHECKLOCKTIMEVERIFY"),
        (None, [[TXID_1, 0, "4294967295 CHECKLOCKTIMEVERIFY"]], [(TXID_1, 0, b"", 0)], 4294967294, "CHECKLOCKTIMEVERIFY"),
        ("Argument missing", [[TXID_1, 0, "CHECKLOCKTIMEVERIFY 1"]], [(TXID_1, 0, b"", 0)], 0, "CHECKLOCKTIMEVERIFY"),
        (None, [[TXID_1, 0, "1"]], [(TXID_1, 0, b"\xb1", 1)], 0, "CHECKLOCKTIMEVERIFY"),
        ("Argument negative with by-blockheight nLockTime=0", [[TXID_1, 0, "-1 CHECKLOCKTIMEVERIFY"]], [(TXID_1, 0, b"", 0)], 0, "CHECKLOCKTIMEVERIFY"),
        ("Argument negative with by-blocktime nLockTime=500,000,000", [[TXID_1, 0, "-1 CHECKLOCKTIMEVERIFY"]], [(TXID_1, 0, b"", 0)], 500000000, "CHECKLOCKTIMEVERIFY"),
        (None, [[TXID_1, 0, "1"]], [(TXID_1, 0, b"\x00\x51\x94\xb1", 1)], 2, "CHECKLOCKTIMEVERIFY"),
        ("Input locked", [[TXID_1, 0, "0 CHECKLOCKTIMEVERIFY 1"]], [(TXID_1, 0, b"", 0xFFFFFFFF)], 0, "CHECKLOCKTIMEVERIFY"),
        (None, [[TXID_1, 0, "0"]], [(TXID_1, 0, b"\x51\xb1", 0xFFFFFFFF)], 2, "NONE"),
        ("Another input being unlocked isn't sufficient", [[TXID_1, 0, "0 CHECKLOCKTIMEVERIFY 1"], [TXID_2, 1, "1"]], [(TXID_1, 0, b"", 0xFFFFFFFF), (TXID_2, 1, b"", 0)], 0, "CHECKLOCKTIMEVERIFY"),
        ("Argument/tx height/time mismatch, both versions", [[TXID_1, 0, "0 CHECKLOCKTIMEVERIFY 1"]], [(TXID_1, 0, b"", 0)], 500000000, "CHECKLOCKTIMEVERIFY"),
        (None, [[TXID_1, 0, "0"]], [(TXID_1, 0, b"\x51\xb1", 0)], 500000000, "NONE"),
        (None, [[TXID_1, 0, "499999999 CHECKLOCKTIMEVERIFY"]], [(TXID_1, 0, b"", 0)], 500000000, "CHECKLOCKTIMEVERIFY"),
        (None, [[TXID_1, 0, "500000000 CHECKLOCKTIMEVERIFY"]], [(TXID_1, 0, b"", 0)], 0, "CHECKLOCKTIMEVERIFY"),
        (None, [[TXID_1, 0, "500000000 CHECKLOCKTIMEVERIFY"]], [(TXID_1, 0, b"", 0)], 499999999, "CHECKLOCKTIMEVERIFY"),
        ("Argument 2^32 with nLockTime=2^32-1", [[TXID_1, 0, "0x050000000001 CHECKLOCKTIMEVERIFY"]], [(TXID_1, 0, b"", 0)], 0xFFFFFFFF, "CHECKLOCKTIMEVERIFY"),
        ("Same, with nLockTime=2^31-1", [[TXID_1, 0, "2147483648 CHECKLOCKTIMEVERIFY"]], [(TXID_1, 0, b"", 0)], 0x7FFFFFFF, "CHECKLOCKTIMEVERIFY"),
        ("6 byte non-minimally-encoded arguments are invalid", [[TXID_1, 0, "0x06 0x000000000000 CHECKLOCKTIMEVERIFY 1"]], [(TXID_1, 0, b"", 0)], 0, "CHECKLOCKTIMEVERIFY"),
        ("Failure due to failing CHECKLOCKTIMEVERIFY in scriptSig", [[TXID_1, 0, "1"]], [(TXID_1, 0, b"\x51\xb1", 0)], 0, "CHECKLOCKTIMEVERIFY"),
        ("Failure due to failing CHECKLOCKTIMEVERIFY in redeemScript", [[TXID_1, 0, "HASH160 0x14 0xc5b93064159b3b2d6ab506a41b1f50463771b988 EQUAL"]], [(TXID_1, 0, b"\x02\x51\xb1", 0)], 0, "P2SH,CHECKLOCKTIMEVERIFY"),
    ]
    for comment, prevs, ins, lt, fl in cltv_invalid_rows:
        if comment:
            invalid.append([comment])
        tx = make_tx(ins, [OUT_OP1], version=1, locktime=lt)
        invalid.append([prevs, ser_tx(tx), fl])

    # ------------------------------------------------------------------
    # Group 16: Non-standard DER signature (trailing 0x00 before hashtype)
    # ------------------------------------------------------------------
    tx_nonder = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [(0, bytes(p2pkh_script(pk2)))])
    sig_nonder = sign_legacy(k1, p2pkh_script(pk1), tx_nonder, 0, SIGHASH_ALL, high_s=False, extra_tail=b"\x00")
    tx_nonder.vin[0].scriptSig = bytes(CScript([sig_nonder, pk1]))
    valid.append(["A transaction with a non-standard DER signature"])
    valid.append([[[TXID_1, 0, p2pkh_str(pk1)]], ser_tx(tx_nonder), "DERSIG,LOW_S,STRICTENC"])
    invalid.append(["A transaction with a non-standard DER signature"])
    invalid.append([[[TXID_1, 0, p2pkh_str(pk1)]], ser_tx(tx_nonder), "DERSIG"])

    # ------------------------------------------------------------------
    # Group 17: CHECKSEQUENCEVERIFY valid (31 rows) & invalid (16 rows)
    # ------------------------------------------------------------------
    valid.append(["CHECKSEQUENCEVERIFY tests"])
    csv_valid_rows = [
        ("By-height locks, with argument == 0 and == txin.nSequence", 2, "0 CHECKSEQUENCEVERIFY 1", 0x00000000, b"", "CLEANSTACK"),
        (None, 2, "65535 CHECKSEQUENCEVERIFY", 0x0000FFFF, b"", "NONE"),
        (None, 2, "65535 CHECKSEQUENCEVERIFY", 0x7FBFFFFF, b"", "NONE"),
        (None, 2, "0 CHECKSEQUENCEVERIFY 1", 0x7FBFFFFF, b"", "CLEANSTACK"),
        ("By-time locks, with argument == 0 and == txin.nSequence", 2, "4194304 CHECKSEQUENCEVERIFY", 0x00400000, b"", "NONE"),
        (None, 2, "4259839 CHECKSEQUENCEVERIFY", 0x0040FFFF, b"", "NONE"),
        (None, 2, "4259839 CHECKSEQUENCEVERIFY", 0x7FFFFFFF, b"", "NONE"),
        (None, 2, "4194304 CHECKSEQUENCEVERIFY", 0x7FFFFFFF, b"", "NONE"),
        ("Upper sequence with upper sequence is fine", 2, "2147483648 CHECKSEQUENCEVERIFY", 0x80000000, b"", "NONE"),
        (None, 2, "4294967295 CHECKSEQUENCEVERIFY", 0x80000000, b"", "NONE"),
        (None, 2, "2147483648 CHECKSEQUENCEVERIFY", 0xFFFFFFFE, b"", "NONE"),
        (None, 2, "4294967295 CHECKSEQUENCEVERIFY", 0xFFFFFFFE, b"", "NONE"),
        (None, 2, "2147483648 CHECKSEQUENCEVERIFY", 0xFFFFFFFF, b"", "NONE"),
        (None, 2, "4294967295 CHECKSEQUENCEVERIFY", 0xFFFFFFFF, b"", "NONE"),
        ("Argument 2^31 with various nSequence", 2, "2147483648 CHECKSEQUENCEVERIFY", 0x7FBFFFFF, b"", "NONE"),
        (None, 2, "2147483648 CHECKSEQUENCEVERIFY", 0x7FFFFFFF, b"", "NONE"),
        (None, 2, "2147483648 CHECKSEQUENCEVERIFY", 0xFFFFFFFF, b"", "NONE"),
        ("Argument 2^32-1 with various nSequence", 2, "4294967295 CHECKSEQUENCEVERIFY", 0x7FBFFFFF, b"", "NONE"),
        (None, 2, "4294967295 CHECKSEQUENCEVERIFY", 0x7FFFFFFF, b"", "NONE"),
        (None, 2, "4294967295 CHECKSEQUENCEVERIFY", 0xFFFFFFFF, b"", "NONE"),
        ("Argument 3<<31 with various nSequence", 2, "0x050000008001 CHECKSEQUENCEVERIFY", 0x7FBFFFFF, b"", "NONE"),
        (None, 2, "0x050000008001 CHECKSEQUENCEVERIFY", 0x7FFFFFFF, b"", "NONE"),
        (None, 2, "0x050000008001 CHECKSEQUENCEVERIFY", 0xFFFFFFFF, b"", "NONE"),
        ("5 byte non-minimally-encoded operands are valid", 2, "0x05 0x0000000000 CHECKSEQUENCEVERIFY 1", 0x00000000, b"", "MINIMALDATA,CLEANSTACK"),
        ("The argument can be calculated rather than created directly by a PUSHDATA", 2, "4194303 1ADD CHECKSEQUENCEVERIFY", 0x00400000, b"", "NONE"),
        (None, 2, "4194304 1SUB CHECKSEQUENCEVERIFY", 0x0000FFFF, b"", "NONE"),
        ("An ADD producing a 5-byte result that sets CTxIn::SEQUENCE_LOCKTIME_DISABLE_FLAG", 2, "2147483647 65536 ADD CHECKSEQUENCEVERIFY", 0x00000000, b"", "NONE"),
        (None, 2, "2147483647 4259840 ADD CHECKSEQUENCEVERIFY", 0x00400000, b"", "NONE"),
        ("Valid CHECKSEQUENCEVERIFY in scriptSig", 2, "1", 1, b"\x51\xb2", "SIGPUSHONLY,CLEANSTACK"),
        ("Valid CHECKSEQUENCEVERIFY in redeemScript", 2, "HASH160 0x14 0x7c17aff532f22beb54069942f9bf567a66133eaf EQUAL", 1, b"\x02\x51\xb2", "NONE"),
        ("Valid CHECKSEQUENCEVERIFY even with negative tx version number (0xffffffff)", 0xFFFFFFFF, "HASH160 0x14 0x7c17aff532f22beb54069942f9bf567a66133eaf EQUAL", 1, b"\x02\x51\xb2", "NONE"),
    ]
    for comment, ver, spk, seq, ssig, fl in csv_valid_rows:
        if comment:
            valid.append([comment])
        tx = make_tx([(TXID_1, 0, ssig, seq)], [OUT_OP1], version=ver)
        valid.append([[[TXID_1, 0, spk]], ser_tx(tx), fl])

    invalid.append(["CHECKSEQUENCEVERIFY tests"])
    csv_invalid_rows = [
        ("By-height locks, with argument just beyond txin.nSequence", 2, "1 CHECKSEQUENCEVERIFY", 0x00000000, b"", "CHECKSEQUENCEVERIFY"),
        (None, 2, "4259839 CHECKSEQUENCEVERIFY", 0x0040FFFE, b"", "CHECKSEQUENCEVERIFY"),
        ("By-time locks, with argument just beyond txin.nSequence", 2, "4194305 CHECKSEQUENCEVERIFY", 0x00400000, b"", "CHECKSEQUENCEVERIFY"),
        (None, 2, "4259839 CHECKSEQUENCEVERIFY", 0x0040FFFE, b"", "CHECKSEQUENCEVERIFY"),
        ("Argument missing", 2, "CHECKSEQUENCEVERIFY 1", 0x00000000, b"", "CHECKSEQUENCEVERIFY"),
        ("Argument negative with by-blockheight txin.nSequence=0", 2, "-1 CHECKSEQUENCEVERIFY", 0x00000000, b"", "CHECKSEQUENCEVERIFY"),
        ("Argument negative with by-blocktime txin.nSequence=SEQUENCE_LOCKTIME_TYPE_FLAG", 2, "-1 CHECKSEQUENCEVERIFY", 0x00400000, b"", "CHECKSEQUENCEVERIFY"),
        ("Argument/tx height/time mismatch, both versions", 2, "0 CHECKSEQUENCEVERIFY 1", 0x00400000, b"", "CHECKSEQUENCEVERIFY"),
        (None, 2, "65535 CHECKSEQUENCEVERIFY", 0x00400000, b"", "CHECKSEQUENCEVERIFY"),
        (None, 2, "4194304 CHECKSEQUENCEVERIFY", 0x00000000, b"", "CHECKSEQUENCEVERIFY"),
        (None, 2, "4259839 CHECKSEQUENCEVERIFY", 0x00000000, b"", "CHECKSEQUENCEVERIFY"),
        ("6 byte non-minimally-encoded arguments are invalid", 2, "0x06 0x000000000000 CHECKSEQUENCEVERIFY 1", 0x0000FFFF, b"", "CHECKSEQUENCEVERIFY"),
        ("Failure due to failing CHECKSEQUENCEVERIFY in scriptSig", 2, "1", 0, b"\x51\xb2", "CHECKSEQUENCEVERIFY"),
        ("Failure due to failing CHECKSEQUENCEVERIFY in redeemScript", 2, "HASH160 0x14 0x7c17aff532f22beb54069942f9bf567a66133eaf EQUAL", 0, b"\x02\x51\xb2", "P2SH,CHECKSEQUENCEVERIFY"),
        ("Failure due to insufficient tx.version (<2)", 1, "0 CHECKSEQUENCEVERIFY 1", 0, b"", "CHECKSEQUENCEVERIFY"),
        (None, 1, "4194304 CHECKSEQUENCEVERIFY", 0x00400000, b"", "CHECKSEQUENCEVERIFY"),
    ]
    for comment, ver, spk, seq, ssig, fl in csv_invalid_rows:
        if comment:
            invalid.append([comment])
        tx = make_tx([(TXID_1, 0, ssig, seq)], [OUT_OP1], version=ver)
        invalid.append([[[TXID_1, 0, spk]], ser_tx(tx), fl])

    # ------------------------------------------------------------------
    # Group 18: SegWit v0 + BIP143 + FindAndDelete + long outputs (Blackcoin v1 nTime)
    # ------------------------------------------------------------------
    sw_p2pkh = p2pkh_script(pksw)
    sw_p2wpkh_script = CScript([OP_0, hash160(pksw)])
    sw_witscript = p2pk_script(pksw)
    sw_p2wsh_script = CScript([OP_0, sha256(sw_witscript)])

    # 18.1 Valid P2WPKH
    tx_wpkh = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [(1000, bytes(sw_p2pkh))])
    sig_wpkh = sign_segwit_v0(ksw, sw_p2pkh, tx_wpkh, 0, 1000, SIGHASH_ALL)
    tx_wpkh = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [(1000, bytes(sw_p2pkh))], witnesses=[[sig_wpkh, pksw]])
    valid.append(["Valid P2WPKH"])
    valid.append([[[TXID_1, 0, p2wpkh_str(pksw), 1000]], ser_tx(tx_wpkh), "NONE"])

    # 18.2 Valid P2WSH
    tx_wsh = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [(1000, bytes(sw_p2pkh))])
    sig_wsh = sign_segwit_v0(ksw, sw_witscript, tx_wsh, 0, 1000, SIGHASH_ALL)
    tx_wsh = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [(1000, bytes(sw_p2pkh))], witnesses=[[sig_wsh, bytes(sw_witscript)]])
    valid.append(["Valid P2WSH"])
    valid.append([[[TXID_1, 0, p2wsh_str(sw_witscript), 1000]], ser_tx(tx_wsh), "NONE"])

    # 18.3 Valid P2SH(P2WPKH)
    tx_sh_wpkh = make_tx([(TXID_1, 0, bytes(CScript([bytes(sw_p2wpkh_script)])), 0xFFFFFFFF)], [(1000, bytes(sw_p2pkh))], witnesses=[[sig_wpkh, pksw]])
    valid.append(["Valid P2SH(P2WPKH)"])
    valid.append([[[TXID_1, 0, p2sh_str(sw_p2wpkh_script), 1000]], ser_tx(tx_sh_wpkh), "NONE"])

    # 18.4 Valid P2SH(P2WSH)
    tx_sh_wsh = make_tx([(TXID_1, 0, bytes(CScript([bytes(sw_p2wsh_script)])), 0xFFFFFFFF)], [(1000, bytes(sw_p2pkh))], witnesses=[[sig_wsh, bytes(sw_witscript)]])
    valid.append(["Valid P2SH(P2WSH)"])
    valid.append([[[TXID_1, 0, p2sh_str(sw_p2wsh_script), 1000]], ser_tx(tx_sh_wsh), "NONE"])

    # Reusable 3-in 3-out witness template for SIGHASH tests
    prevs_3 = [[TXID_1, 0, "0x51", 1000], [TXID_1, 1, p2wpkh_str(pksw), 2000], [TXID_1, 2, "0x51", 3000]]
    ins_3 = [(TXID_1, 0, b"", 0xFFFFFFFF), (TXID_1, 1, b"", 0xFFFFFFFF), (TXID_1, 2, b"", 0xFFFFFFFF)]
    outs_3 = [(1000, bytes(CScript([OP_1]))), (2000, bytes(CScript([OP_1]))), (3000, bytes(CScript([OP_1])))]

    # 18.5-18.6 Witness Single|AnyoneCanPay (4-in/5-out and 3-in/3-out sharing same sig)
    prevs_sacp4 = [[TXID_1, 2, "0x51", 3100], [TXID_1, 1, p2wpkh_str(pksw), 2000], [TXID_1, 0, "0x51", 1100], [TXID_1, 3, "0x51", 4100]]
    ins_sacp4 = [(TXID_1, 2, b"", 0xFFFFFFFF), (TXID_1, 1, b"", 0xFFFFFFFF), (TXID_1, 0, b"", 0xFFFFFFFF), (TXID_1, 3, b"", 0xFFFFFFFF)]
    outs_sacp5 = [(2900, bytes(CScript([OP_1]))), (2000, bytes(CScript([OP_1]))), (900, bytes(CScript([OP_1]))), (3900, bytes(CScript([OP_1]))), (300, bytes(CScript([OP_1])))]
    tx_sw_sacp1 = make_tx(ins_sacp4, outs_sacp5)
    sig_sw_sacp = sign_segwit_v0(ksw, sw_p2pkh, tx_sw_sacp1, 1, 2000, SIGHASH_SINGLE | SIGHASH_ANYONECANPAY)
    tx_sw_sacp1 = make_tx(ins_sacp4, outs_sacp5, witnesses=[[], [sig_sw_sacp, pksw], [], []])
    valid.append(["Witness with SigHash Single|AnyoneCanPay"])
    valid.append([prevs_sacp4, ser_tx(tx_sw_sacp1), "NONE"])

    tx_sw_sacp2 = make_tx(ins_3, outs_3, witnesses=[[], [sig_sw_sacp, pksw], []])
    valid.append(["Witness with SigHash Single|AnyoneCanPay (same signature as previous)"])
    valid.append([prevs_3, ser_tx(tx_sw_sacp2), "NONE"])

    # Invalid: same-index output value changed
    outs_3_bad1 = [(1000, bytes(CScript([OP_1]))), (1900, bytes(CScript([OP_1]))), (3000, bytes(CScript([OP_1])))]
    tx_sw_sacp_bad = make_tx(ins_3, outs_3_bad1, witnesses=[[], [sig_sw_sacp, pksw], []])

    # 18.7-18.8 Witness Single
    outs_s4 = [(900, bytes(CScript([OP_1]))), (2000, bytes(CScript([OP_1]))), (2900, bytes(CScript([OP_1]))), (200, bytes(CScript([OP_1])))]
    tx_sw_s1 = make_tx(ins_3, outs_s4)
    sig_sw_s = sign_segwit_v0(ksw, sw_p2pkh, tx_sw_s1, 1, 2000, SIGHASH_SINGLE)
    tx_sw_s1 = make_tx(ins_3, outs_s4, witnesses=[[], [sig_sw_s, pksw], []])
    valid.append(["Witness with SigHash Single"])
    valid.append([prevs_3, ser_tx(tx_sw_s1), "NONE"])

    tx_sw_s2 = make_tx(ins_3, outs_3, witnesses=[[], [sig_sw_s, pksw], []])
    valid.append(["Witness with SigHash Single (same signature as previous)"])
    valid.append([prevs_3, ser_tx(tx_sw_s2), "NONE"])

    # 18.9-18.10 Witness None|AnyoneCanPay
    prevs_nacp4 = [[TXID_1, 2, "0x51", 3100], [TXID_1, 0, "0x51", 1100], [TXID_1, 1, p2wpkh_str(pksw), 2000], [TXID_1, 3, "0x51", 4100]]
    ins_nacp4 = [(TXID_1, 2, b"", 0xFFFFFFFF), (TXID_1, 0, b"", 0xFFFFFFFF), (TXID_1, 1, b"", 0xFFFFFFFF), (TXID_1, 3, b"", 0xFFFFFFFF)]
    outs_n4 = [(950, bytes(CScript([OP_1]))), (1950, bytes(CScript([OP_1]))), (2950, bytes(CScript([OP_0]))), (150, bytes(CScript([OP_1])))]
    tx_sw_nacp1 = make_tx(ins_nacp4, outs_n4)
    sig_sw_nacp = sign_segwit_v0(ksw, sw_p2pkh, tx_sw_nacp1, 2, 2000, SIGHASH_NONE | SIGHASH_ANYONECANPAY)
    tx_sw_nacp1 = make_tx(ins_nacp4, outs_n4, witnesses=[[], [], [sig_sw_nacp, pksw], []])
    valid.append(["Witness with SigHash None|AnyoneCanPay"])
    valid.append([prevs_nacp4, ser_tx(tx_sw_nacp1), "NONE"])

    tx_sw_nacp2 = make_tx(ins_3, outs_3, witnesses=[[], [sig_sw_nacp, pksw], []])
    valid.append(["Witness with SigHash None|AnyoneCanPay (same signature as previous)"])
    valid.append([prevs_3, ser_tx(tx_sw_nacp2), "NONE"])

    # Invalid: input sequence changed for None|AnyoneCanPay
    ins_3_badseq = [(TXID_1, 0, b"", 0xFFFFFFFF), (TXID_1, 1, b"", 1), (TXID_1, 2, b"", 0xFFFFFFFF)]
    tx_sw_nacp_bad = make_tx(ins_3_badseq, outs_3, witnesses=[[], [sig_sw_nacp, pksw], []])

    # 18.11-18.13 Witness None (3 variants sharing same sig)
    tx_sw_n1 = make_tx(ins_3, outs_n4)
    sig_sw_n = sign_segwit_v0(ksw, sw_p2pkh, tx_sw_n1, 1, 2000, SIGHASH_NONE)
    tx_sw_n1 = make_tx(ins_3, outs_n4, witnesses=[[], [sig_sw_n, pksw], []])
    valid.append(["Witness with SigHash None"])
    valid.append([prevs_3, ser_tx(tx_sw_n1), "NONE"])

    tx_sw_n2 = make_tx(ins_3, outs_3, witnesses=[[], [sig_sw_n, pksw], []])
    valid.append(["Witness with SigHash None (same signature as previous)"])
    valid.append([prevs_3, ser_tx(tx_sw_n2), "NONE"])

    ins_3_nseq = [(TXID_1, 0, b"", 2), (TXID_1, 1, b"", 0xFFFFFFFF), (TXID_1, 2, b"", 2)]
    tx_sw_n3 = make_tx(ins_3_nseq, outs_3, witnesses=[[], [sig_sw_n, pksw], []])
    valid.append(["Witness with SigHash None (same signature, only other sequences changed)"])
    valid.append([prevs_3, ser_tx(tx_sw_n3), "NONE"])

    # 18.14-18.15 Witness All|AnyoneCanPay
    tx_sw_aacp1 = make_tx(ins_nacp4, outs_3)
    sig_sw_aacp = sign_segwit_v0(ksw, sw_p2pkh, tx_sw_aacp1, 2, 2000, SIGHASH_ALL | SIGHASH_ANYONECANPAY)
    tx_sw_aacp1 = make_tx(ins_nacp4, outs_3, witnesses=[[], [], [sig_sw_aacp, pksw], []])
    valid.append(["Witness with SigHash All|AnyoneCanPay"])
    valid.append([prevs_nacp4, ser_tx(tx_sw_aacp1), "NONE"])

    tx_sw_aacp2 = make_tx(ins_3, outs_3, witnesses=[[], [sig_sw_aacp, pksw], []])
    valid.append(["Witness with SigHash All|AnyoneCanPay (same signature as previous)"])
    valid.append([prevs_3, ser_tx(tx_sw_aacp2), "NONE"])

    # Invalid: third output value changed
    outs_3_bad2 = [(1000, bytes(CScript([OP_1]))), (2000, bytes(CScript([OP_1]))), (2900, bytes(CScript([OP_1])))]
    tx_sw_aacp_bad = make_tx(ins_3, outs_3_bad2, witnesses=[[], [sig_sw_aacp, pksw], []])

    # 18.16 Unknown witness program version (valid without DISCOURAGE_UPGRADABLE_WITNESS_PROGRAM)
    prevs_unk_wit = [[TXID_1, 0, "0x51", 1000], [TXID_1, 1, f"0x60 0x14 0x{hash160(pksw).hex()}", 2000], [TXID_1, 2, "0x51", 3000]]
    tx_unk_wit = make_tx(ins_3, outs_3, witnesses=[[], [sig_sw_aacp, pksw], []])
    valid.append(["Unknown witness program version (without DISCOURAGE_UPGRADABLE_WITNESS_PROGRAM)"])
    valid.append([prevs_unk_wit, ser_tx(tx_unk_wit), "DISCOURAGE_UPGRADABLE_WITNESS_PROGRAM"])

    # 18.17 Witness with a push of 520 bytes (non-sig, OP_DROP OP_1)
    wit_drop1 = CScript([OP_DROP, OP_1])
    tx_w520 = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [OUT_OP1], witnesses=[[b"\x00" * 520, bytes(wit_drop1)]])
    valid.append(["Witness with a push of 520 bytes"])
    valid.append([[[TXID_1, 0, p2wsh_str(wit_drop1), 1000]], ser_tx(tx_w520), "NONE"])

    # 18.18 Transaction mixing all SigHash types, segwit and legacy inputs (12 inputs, 12 outputs)
    mix_modes = [
        ("sw", SIGHASH_ALL),
        ("sw", SIGHASH_NONE),
        ("leg", SIGHASH_ALL),
        ("leg", SIGHASH_NONE),
        ("leg", SIGHASH_SINGLE),
        ("leg", SIGHASH_ALL | SIGHASH_ANYONECANPAY),
        ("leg", SIGHASH_NONE | SIGHASH_ANYONECANPAY),
        ("sw", SIGHASH_SINGLE),
        ("sw", SIGHASH_ALL | SIGHASH_ANYONECANPAY),
        ("sw", SIGHASH_NONE | SIGHASH_ANYONECANPAY),
        ("sw", SIGHASH_SINGLE | SIGHASH_ANYONECANPAY),
        ("leg", SIGHASH_SINGLE | SIGHASH_ANYONECANPAY),
    ]
    mix_prevs = [
        [TXID_1, i, p2wpkh_str(pksw) if kind == "sw" else p2pkh_str(pksw), 1000 + i]
        for i, (kind, _) in enumerate(mix_modes)
    ]
    mix_ins = [(TXID_1, i, b"", 0xFFFFFFFF) for i in range(12)]
    mix_outs = [(1000 + i, bytes(CScript([OP_1]))) for i in range(12)]
    tx_mix = make_tx(mix_ins, mix_outs)
    mix_wits: list[list[bytes]] = [[] for _ in range(12)]
    for i, (kind, ht) in enumerate(mix_modes):
        if kind == "sw":
            s = sign_segwit_v0(ksw, sw_p2pkh, tx_mix, i, 1000 + i, ht)
            mix_wits[i] = [s, pksw]
        else:
            s = sign_legacy(ksw, sw_p2pkh, tx_mix, i, ht)
            tx_mix.vin[i].scriptSig = bytes(CScript([s, pksw]))
    tx_mix.wit.vtxinwit = []
    for stack in mix_wits:
        w = CTxInWitness()
        w.scriptWitness.stack = stack
        tx_mix.wit.vtxinwit.append(w)
    valid.append(["Transaction mixing all SigHash, segwit and normal inputs"])
    valid.append([mix_prevs, ser_tx(tx_mix), "NONE"])

    # 18.19 Unknown version witness program with empty witness
    valid.append(["Unknown version witness program with empty witness"])
    tx_unk_empty = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [(1000, bytes(CScript([OP_1])))])
    valid.append([[[TXID_1, 0, f"0x60 0x14 0x{hash160(pksw).hex()}", 1000]], ser_tx(tx_unk_empty), "DISCOURAGE_UPGRADABLE_WITNESS_PROGRAM"])

    # 18.20 Witness SIGHASH_SINGLE with output out of bound
    tx_ws_oob = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF), (TXID_1, 1, b"", 0xFFFFFFFF)], [(2000, bytes(CScript([OP_1])))])
    sig_ws_oob = sign_segwit_v0(ksw, sw_p2pkh, tx_ws_oob, 1, 1000, SIGHASH_SINGLE)
    tx_ws_oob = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF), (TXID_1, 1, b"", 0xFFFFFFFF)], [(2000, bytes(CScript([OP_1])))], witnesses=[[], [sig_ws_oob, pksw, bytes(sw_p2pkh)]])
    valid.append(["Witness SIGHASH_SINGLE with output out of bound"])
    valid.append([[[TXID_1, 0, "0x51", 1000], [TXID_1, 1, p2wsh_str(sw_p2pkh), 1000]], ser_tx(tx_ws_oob), "NONE"])

    # 18.21-18.24 Non-witness-program edge cases
    tx_w_edge = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [(1000, bytes(CScript([OP_1])))])
    tx_w_edge_hex = ser_tx(tx_w_edge)
    valid.append(["1 byte push should not be considered a witness scriptPubKey"])
    valid.append([[[TXID_1, 0, "0x60 0x01 0x01", 1000]], tx_w_edge_hex, "MINIMALDATA,CLEANSTACK"])
    valid.append(["41 bytes push should not be considered a witness scriptPubKey"])
    valid.append([[[TXID_1, 0, "0x60 0x29 0xff25429251b5a84f452230a3c75fd886b7fc5a7865ce4a7bb7a9d7c5be6da3dbff0000000000000000", 1000]], tx_w_edge_hex, "CLEANSTACK"])
    valid.append(["The witness version must use OP_1 to OP_16 only"])
    valid.append([[[TXID_1, 0, "0x01 0x10 0x02 0x0001", 1000]], tx_w_edge_hex, "MINIMALDATA,CLEANSTACK"])
    valid.append(["The witness program push must be canonical"])
    valid.append([[[TXID_1, 0, "0x60 0x4c02 0x0001", 1000]], tx_w_edge_hex, "MINIMALDATA,CLEANSTACK"])

    # 18.25-18.27 Witness vs non-witness Single|AnyoneCanPay permutation
    tx_wperm = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF), (TXID_1, 1, b"", 0xFFFFFFFF)], [(1000, bytes(CScript([OP_1]))), (1001, bytes(CScript([OP_1])))])
    sig_wp0 = sign_segwit_v0(ksw, sw_p2pkh, tx_wperm, 0, 1000, SIGHASH_SINGLE | SIGHASH_ANYONECANPAY)
    sig_wp1 = sign_segwit_v0(ksw, sw_p2pkh, tx_wperm, 1, 1001, SIGHASH_SINGLE | SIGHASH_ANYONECANPAY)
    tx_wperm_a = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF), (TXID_1, 1, b"", 0xFFFFFFFF)], [(1000, bytes(CScript([OP_1]))), (1001, bytes(CScript([OP_1])))], witnesses=[[sig_wp0, pksw], [sig_wp1, pksw]])
    tx_wperm_b = make_tx([(TXID_1, 1, b"", 0xFFFFFFFF), (TXID_1, 0, b"", 0xFFFFFFFF)], [(1001, bytes(CScript([OP_1]))), (1000, bytes(CScript([OP_1])))], witnesses=[[sig_wp1, pksw], [sig_wp0, pksw]])
    valid.append(["Witness Single|AnyoneCanPay does not hash input's position"])
    valid.append([[[TXID_1, 0, p2wpkh_str(pksw), 1000], [TXID_1, 1, p2wpkh_str(pksw), 1001]], ser_tx(tx_wperm_a), "NONE"])
    valid.append(["Witness Single|AnyoneCanPay does not hash input's position (permutation)"])
    valid.append([[[TXID_1, 1, p2wpkh_str(pksw), 1001], [TXID_1, 0, p2wpkh_str(pksw), 1000]], ser_tx(tx_wperm_b), "NONE"])

    tx_lperm = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF), (TXID_1, 1, b"", 0xFFFFFFFF)], [(1000, bytes(CScript([OP_1]))), (1001, bytes(CScript([OP_1])))])
    sig_lp0 = sign_legacy(ksw, p2pk_script(pksw), tx_lperm, 0, SIGHASH_SINGLE | SIGHASH_ANYONECANPAY)
    sig_lp1 = sign_legacy(ksw, p2pk_script(pksw), tx_lperm, 1, SIGHASH_SINGLE | SIGHASH_ANYONECANPAY)
    tx_lperm.vin[0].scriptSig = bytes(CScript([sig_lp0]))
    tx_lperm.vin[1].scriptSig = bytes(CScript([sig_lp1]))
    valid.append(["Non witness Single|AnyoneCanPay hashes input's position"])
    valid.append([[[TXID_1, 0, p2pk_str(pksw), 1000], [TXID_1, 1, p2pk_str(pksw), 1001]], ser_tx(tx_lperm), "NONE"])

    # Invalid permutation for non-witness Single|AnyoneCanPay
    tx_lperm_bad = make_tx(
        [(TXID_1, 1, bytes(CScript([sig_lp1])), 0xFFFFFFFF), (TXID_1, 0, bytes(CScript([sig_lp0])), 0xFFFFFFFF)],
        [(1001, bytes(CScript([OP_1]))), (1000, bytes(CScript([OP_1])))],
    )

    # 18.28-18.31 BIP143 examples (Blackcoin v1 with nTime)
    valid.append(["BIP143 examples (Blackcoin v1 with nTime)"])
    # BIP143 ex 1: P2WSH with OP_CODESEPARATOR and out-of-range SIGHASH_SINGLE
    bip143_ws1 = CScript([pk2, OP_CHECKSIGVERIFY, OP_CODESEPARATOR, pk3, OP_CHECKSIG])
    tx_b143_1 = make_tx([(TXID_A, 0, b"", 0xFFFFFFFF), (TXID_B, 0, b"", 0xFFFFFFFF)], [(5000000000, bytes(p2pkh_script(pk1)))])
    sig_b143_1_in0 = sign_legacy(k1, p2pk_script(pk1), tx_b143_1, 0, SIGHASH_ALL)
    tx_b143_1.vin[0].scriptSig = bytes(CScript([sig_b143_1_in0]))
    sig_b143_1_w1 = sign_segwit_v0(k2, bip143_ws1, tx_b143_1, 1, 4900000000, SIGHASH_SINGLE)
    sig_b143_1_w2 = sign_segwit_v0(k3, CScript([pk3, OP_CHECKSIG]), tx_b143_1, 1, 4900000000, SIGHASH_SINGLE)
    tx_b143_1 = make_tx(
        [(TXID_A, 0, bytes(CScript([sig_b143_1_in0])), 0xFFFFFFFF), (TXID_B, 0, b"", 0xFFFFFFFF)],
        [(5000000000, bytes(p2pkh_script(pk1)))],
        witnesses=[[], [sig_b143_1_w2, sig_b143_1_w1, bytes(bip143_ws1)]],
    )
    valid.append(["BIP143 example: P2WSH with OP_CODESEPARATOR and out-of-range SIGHASH_SINGLE"])
    valid.append([[[TXID_A, 0, p2pk_str(pk1), 156250000], [TXID_B, 0, p2wsh_str(bip143_ws1), 4900000000]], ser_tx(tx_b143_1), "NONE"])

    # BIP143 ex 2 & 3: P2WSH with unexecuted/executed OP_CODESEPARATOR and SINGLE|ANYONECANPAY (+ swapped)
    ws_if0 = CScript([OP_0, OP_IF, OP_CODESEPARATOR, OP_ENDIF, pk4, OP_CHECKSIG])
    ws_if1 = CScript([OP_1, OP_IF, OP_CODESEPARATOR, OP_ENDIF, pk4, OP_CHECKSIG])
    ws_if1_after = CScript([OP_ENDIF, pk4, OP_CHECKSIG])
    out_a = (10000000, bytes(p2pkh_script(pk1)))
    out_b = (10000000, bytes(p2pkh_script(pk2)))
    tx_b143_2 = make_tx([(TXID_A, 0, b"", 0xFFFFFFFF), (TXID_B, 0, b"", 0xFFFFFFFF)], [out_a, out_b])
    sig_if0_w = sign_segwit_v0(k4, ws_if0, tx_b143_2, 0, 16777215, SIGHASH_SINGLE | SIGHASH_ANYONECANPAY)
    sig_if1_w = sign_segwit_v0(k4, ws_if1_after, tx_b143_2, 1, 16777215, SIGHASH_SINGLE | SIGHASH_ANYONECANPAY)
    tx_b143_2 = make_tx(
        [(TXID_A, 0, b"", 0xFFFFFFFF), (TXID_B, 0, b"", 0xFFFFFFFF)],
        [out_a, out_b],
        witnesses=[[sig_if0_w, bytes(ws_if0)], [sig_if1_w, bytes(ws_if1)]],
    )
    valid.append(["BIP143 example: P2WSH with unexecuted OP_CODESEPARATOR and SINGLE|ANYONECANPAY"])
    valid.append([[[TXID_A, 0, p2wsh_str(ws_if0), 16777215], [TXID_B, 0, p2wsh_str(ws_if1), 16777215]], ser_tx(tx_b143_2), "NONE"])

    tx_b143_3 = make_tx(
        [(TXID_B, 0, b"", 0xFFFFFFFF), (TXID_A, 0, b"", 0xFFFFFFFF)],
        [out_b, out_a],
        witnesses=[[sig_if1_w, bytes(ws_if1)], [sig_if0_w, bytes(ws_if0)]],
    )
    valid.append(["BIP143 example: Same as previous with input-output pairs swapped"])
    valid.append([[[TXID_B, 0, p2wsh_str(ws_if1), 16777215], [TXID_A, 0, p2wsh_str(ws_if0), 16777215]], ser_tx(tx_b143_3), "NONE"])

    # BIP143 ex 4: P2SH-P2WSH 6-of-6 multisig signed with 6 different SIGHASH types
    ws_6of6 = CScript([OP_6, pk1, pk2, pk3, pk4, pk5, pk6, OP_6, OP_CHECKMULTISIG])
    p2wsh_6of6 = CScript([OP_0, sha256(ws_6of6)])
    tx_b143_4 = make_tx(
        [(TXID_C, 1, bytes(CScript([bytes(p2wsh_6of6)])), 0xFFFFFFFF)],
        [(900000000, bytes(p2pkh_script(pk1))), (87000000, bytes(p2pkh_script(pk2)))],
    )
    ht6 = [
        SIGHASH_ALL,
        SIGHASH_NONE,
        SIGHASH_SINGLE,
        SIGHASH_ALL | SIGHASH_ANYONECANPAY,
        SIGHASH_NONE | SIGHASH_ANYONECANPAY,
        SIGHASH_SINGLE | SIGHASH_ANYONECANPAY,
    ]
    sigs_6of6 = [sign_segwit_v0(k, ws_6of6, tx_b143_4, 0, 987654321, ht) for k, ht in zip([k1, k2, k3, k4, k5, k6], ht6)]
    tx_b143_4 = make_tx(
        [(TXID_C, 1, bytes(CScript([bytes(p2wsh_6of6)])), 0xFFFFFFFF)],
        [(900000000, bytes(p2pkh_script(pk1))), (87000000, bytes(p2pkh_script(pk2)))],
        witnesses=[[b""] + sigs_6of6 + [bytes(ws_6of6)]],
    )
    valid.append(["BIP143 example: P2SH-P2WSH 6-of-6 multisig signed with 6 different SIGHASH types"])
    valid.append([[[TXID_C, 1, p2sh_str(p2wsh_6of6), 987654321]], ser_tx(tx_b143_4), "NONE"])

    # ------------------------------------------------------------------
    # Group 19: FindAndDelete non-segwit vs BIP143 (single-sig + 2-of-2 multisig, pubkey recovery)
    # ------------------------------------------------------------------
    fixed_sig1 = sign_hash(k5, sha256(b"blackcoin-fad-sig1"), SIGHASH_ALL, high_s=True)
    fixed_sig2 = sign_hash(k6, sha256(b"blackcoin-fad-sig2"), SIGHASH_ALL, high_s=True)

    # Single-sig script: CHECKSIGVERIFY <fixed_sig1>
    fad_s1 = CScript([OP_CHECKSIGVERIFY, fixed_sig1])
    fad_s1_deleted = FindAndDelete(fad_s1, CScript([fixed_sig1]))
    tx_fad_base = make_tx([(TXID_A, 7000, b"", 0xFFFFFFFF)], [(1, b"")])
    tx_fad_wit = make_tx([(TXID_A, 7500, b"", 0xFFFFFFFF)], [(1, b"")])

    h_base_fad, _ = LegacySignatureHash(fad_s1_deleted, tx_fad_base, 0, SIGHASH_ALL)
    h_base_nofad, _ = LegacySignatureHash(fad_s1, tx_fad_base, 0, SIGHASH_ALL)
    h_wit_nofad = SegwitV0SignatureHash(fad_s1, tx_fad_wit, 0, SIGHASH_ALL, 200000)
    h_wit_fad = SegwitV0SignatureHash(fad_s1_deleted, tx_fad_wit, 0, SIGHASH_ALL, 200000)

    pk_base_ok = recover_compressed_pubkey(fixed_sig1, h_base_fad)
    pk_base_bad = recover_compressed_pubkey(fixed_sig1, h_base_nofad)
    pk_wit_ok = recover_compressed_pubkey(fixed_sig1, h_wit_nofad)
    pk_wit_bad = recover_compressed_pubkey(fixed_sig1, h_wit_fad)

    valid.append(["FindAndDelete tests: applied only to non-segwit scripts (single-sig)"])
    tx_fb_ok = make_tx([(TXID_A, 7000, bytes(CScript([fixed_sig1, pk_base_ok, bytes(fad_s1)])), 0xFFFFFFFF)], [(1, b"")])
    valid.append([[[TXID_A, 7000, p2sh_str(fad_s1), 200000]], ser_tx(tx_fb_ok), "CONST_SCRIPTCODE,LOW_S"])
    tx_fw_ok = make_tx([(TXID_A, 7500, b"", 0xFFFFFFFF)], [(1, b"")], witnesses=[[fixed_sig1, pk_wit_ok, bytes(fad_s1)]])
    valid.append([[[TXID_A, 7500, p2wsh_str(fad_s1), 200000]], ser_tx(tx_fw_ok), "LOW_S"])

    # Multisig script: 2 CHECKMULTISIGVERIFY <fixed_sig1> <fixed_sig2> DROP
    fad_m = CScript([OP_2, OP_CHECKMULTISIGVERIFY, fixed_sig1, fixed_sig2, OP_DROP])
    fad_m_deleted = FindAndDelete(FindAndDelete(fad_m, CScript([fixed_sig1])), CScript([fixed_sig2]))
    tx_fadm_base = make_tx([(TXID_B, 7000, b"", 0xFFFFFFFF)], [(1, b"")])
    tx_fadm_wit = make_tx([(TXID_B, 7500, b"", 0xFFFFFFFF)], [(1, b"")])

    hm_base_fad, _ = LegacySignatureHash(fad_m_deleted, tx_fadm_base, 0, SIGHASH_ALL)
    hm_base_nofad, _ = LegacySignatureHash(fad_m, tx_fadm_base, 0, SIGHASH_ALL)
    hm_wit_nofad = SegwitV0SignatureHash(fad_m, tx_fadm_wit, 0, SIGHASH_ALL, 200000)
    hm_wit_fad = SegwitV0SignatureHash(fad_m_deleted, tx_fadm_wit, 0, SIGHASH_ALL, 200000)

    pkm_b1_ok, pkm_b2_ok = recover_compressed_pubkey(fixed_sig1, hm_base_fad), recover_compressed_pubkey(fixed_sig2, hm_base_fad)
    pkm_b1_bad, pkm_b2_bad = recover_compressed_pubkey(fixed_sig1, hm_base_nofad), recover_compressed_pubkey(fixed_sig2, hm_base_nofad)
    pkm_w1_ok, pkm_w2_ok = recover_compressed_pubkey(fixed_sig1, hm_wit_nofad), recover_compressed_pubkey(fixed_sig2, hm_wit_nofad)
    pkm_w1_bad, pkm_w2_bad = recover_compressed_pubkey(fixed_sig1, hm_wit_fad), recover_compressed_pubkey(fixed_sig2, hm_wit_fad)

    valid.append(["FindAndDelete tests: multisig version (non-segwit vs BIP143)"])
    tx_fmb_ok = make_tx([(TXID_B, 7000, bytes(CScript([OP_0, fixed_sig1, fixed_sig2, OP_2, pkm_b1_ok, pkm_b2_ok, bytes(fad_m)])), 0xFFFFFFFF)], [(1, b"")])
    valid.append([[[TXID_B, 7000, p2sh_str(fad_m), 200000]], ser_tx(tx_fmb_ok), "CONST_SCRIPTCODE,LOW_S"])
    tx_fmw_ok = make_tx([(TXID_B, 7500, b"", 0xFFFFFFFF)], [(1, b"")], witnesses=[[b"", fixed_sig1, fixed_sig2, b"\x02", pkm_w1_ok, pkm_w2_ok, bytes(fad_m)]])
    valid.append([[[TXID_B, 7500, p2wsh_str(fad_m), 200000]], ser_tx(tx_fmw_ok), "LOW_S"])

    # 18.32 Long output (> 252 bytes) P2WPKH
    valid.append(["Test long outputs (> 252 bytes) streamed with compact-size length prefix"])
    long_spk = bytes(CScript([b"\x11" * 220, OP_DROP, pk1, OP_CHECKSIG]))
    assert len(long_spk) > 252
    tx_long = make_tx([(TXID_A, 0, b"", 0xFFFFFFFF)], [(5000000, long_spk)])
    sig_long = sign_segwit_v0(k1, p2pkh_script(pk1), tx_long, 0, 5000000, SIGHASH_ALL)
    tx_long = make_tx([(TXID_A, 0, b"", 0xFFFFFFFF)], [(5000000, long_spk)], witnesses=[[sig_long, pk1]])
    valid.append([[[TXID_A, 0, p2wpkh_str(pk1), 5000000]], ser_tx(tx_long), "NONE"])

    # ------------------------------------------------------------------
    # Remaining SegWit invalid vectors (exact upstream parity + Blackcoin nTime)
    # ------------------------------------------------------------------
    invalid.append(["Unknown witness program version (with DISCOURAGE_UPGRADABLE_WITNESS_PROGRAM)"])
    invalid.append([prevs_unk_wit, ser_tx(tx_unk_wit), "P2SH,WITNESS,DISCOURAGE_UPGRADABLE_WITNESS_PROGRAM"])

    invalid.append(["Unknown length for witness program v0"])
    prevs_bad_v0len = [[TXID_1, 0, "0x51", 1000], [TXID_1, 1, f"0x00 0x15 0x{hash160(pksw).hex()}ff", 2000], [TXID_1, 2, "0x51", 3000]]
    invalid.append([prevs_bad_v0len, ser_tx(tx_sw_n1), "P2SH,WITNESS"])

    invalid.append(["Witness with SigHash Single|AnyoneCanPay (same index output value changed)"])
    invalid.append([prevs_3, ser_tx(tx_sw_sacp_bad), "P2SH,WITNESS"])

    invalid.append(["Witness with SigHash None|AnyoneCanPay (input sequence changed)"])
    invalid.append([prevs_3, ser_tx(tx_sw_nacp_bad), "P2SH,WITNESS"])

    invalid.append(["Witness with SigHash All|AnyoneCanPay (third output value changed)"])
    invalid.append([prevs_3, ser_tx(tx_sw_aacp_bad), "P2SH,WITNESS"])

    invalid.append(["Witness with a push of 521 bytes"])
    tx_w521 = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [OUT_OP1], witnesses=[[b"\x00" * 521, bytes(wit_drop1)]])
    invalid.append([[[TXID_1, 0, p2wsh_str(wit_drop1), 1000]], ser_tx(tx_w521), "P2SH,WITNESS"])

    invalid.append(["Witness with unknown version which pushes false on stack should be invalid"])
    tx_w_false = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [OUT_OP1], witnesses=[[b"\x01"]])
    invalid.append([[[TXID_1, 0, "0x60 0x02 0x0000", 2000]], ser_tx(tx_w_false), "NONE"])

    invalid.append(["Witness program should leave clean stack"])
    ws_two1 = CScript([OP_1, OP_1])
    tx_w_dirty = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [OUT_OP1], witnesses=[[bytes(ws_two1)]])
    invalid.append([[[TXID_1, 0, p2wsh_str(ws_two1), 2000]], ser_tx(tx_w_dirty), "P2SH,WITNESS"])

    invalid.append(["Witness v0 with a push of 2 bytes"])
    tx_w_2b = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [OUT_OP1], witnesses=[[b"\x00\x02\x00\x01"]])
    invalid.append([[[TXID_1, 0, "0x00 0x02 0x0001", 2000]], ser_tx(tx_w_2b), "P2SH,WITNESS"])

    invalid.append(["Unknown witness version with non-empty scriptSig"])
    tx_w_nonempty_ss = make_tx([(TXID_1, 0, bytes(CScript([OP_1])), 0xFFFFFFFF)], [OUT_OP1])
    invalid.append([[[TXID_1, 0, "0x60 0x02 0x0001", 2000]], ser_tx(tx_w_nonempty_ss), "P2SH,WITNESS"])

    invalid.append(["Non witness Single|AnyoneCanPay hashes input's position (permutation)"])
    invalid.append([[[TXID_1, 0, p2pk_str(pksw), 1000], [TXID_1, 1, p2pk_str(pksw), 1001]], ser_tx(tx_lperm_bad), "NONE"])

    invalid.append(["P2WSH with a redeem representing a witness scriptPubKey fails due to too many stack items"])
    ws_nested_w = CScript([OP_1, b"\x01\x01"])
    tx_w_nested = make_tx([(TXID_1, 0, b"", 0xFFFFFFFF)], [(1000, bytes(CScript([OP_1])))], witnesses=[[bytes(ws_nested_w)]])
    invalid.append([[[TXID_1, 0, p2wsh_str(ws_nested_w), 1000]], ser_tx(tx_w_nested), "P2SH,WITNESS"])

    invalid.append(["P2WSH with an empty redeem should fail due to empty stack"])
    tx_w_empty_redeem = make_tx([(TXID_A, 0, b"", 0xFFFFFFFF)], [(1337, bytes(CScript([OP_0, sha256(b"")])))], version=2, witnesses=[[b""]])
    invalid.append([[[TXID_A, 0, p2wsh_str(CScript(b"")), 1337]], ser_tx(tx_w_empty_redeem), "P2SH,WITNESS"])

    invalid.append(["33 bytes push should be considered a witness scriptPubKey"])
    invalid.append([[[TXID_1, 0, "0x60 0x21 0xff25429251b5a84f452230a3c75fd886b7fc5a7865ce4a7bb7a9d7c5be6da3dbff", 1000]], tx_w_edge_hex, "P2SH,WITNESS,DISCOURAGE_UPGRADABLE_WITNESS_PROGRAM"])

    # FindAndDelete invalid counterparts (4 rows)
    invalid.append(["FindAndDelete tests: non-segwit without FindAndDelete and BIP143 with FindAndDelete"])
    tx_fb_bad = make_tx([(TXID_A, 7000, bytes(CScript([fixed_sig1, pk_base_bad, bytes(fad_s1)])), 0xFFFFFFFF)], [(1, b"")])
    invalid.append([[[TXID_A, 7000, p2sh_str(fad_s1), 200000]], ser_tx(tx_fb_bad), "P2SH"])
    tx_fw_bad = make_tx([(TXID_A, 7500, b"", 0xFFFFFFFF)], [(1, b"")], witnesses=[[fixed_sig1, pk_wit_bad, bytes(fad_s1)]])
    invalid.append([[[TXID_A, 7500, p2wsh_str(fad_s1), 200000]], ser_tx(tx_fw_bad), "P2SH,WITNESS"])

    tx_fmb_bad = make_tx([(TXID_B, 7000, bytes(CScript([OP_0, fixed_sig1, fixed_sig2, OP_2, pkm_b1_bad, pkm_b2_bad, bytes(fad_m)])), 0xFFFFFFFF)], [(1, b"")])
    invalid.append([[[TXID_B, 7000, p2sh_str(fad_m), 200000]], ser_tx(tx_fmb_bad), "P2SH"])
    tx_fmw_bad = make_tx([(TXID_B, 7500, b"", 0xFFFFFFFF)], [(1, b"")], witnesses=[[b"", fixed_sig1, fixed_sig2, b"\x02", pkm_w1_bad, pkm_w2_bad, bytes(fad_m)]])
    invalid.append([[[TXID_B, 7500, p2wsh_str(fad_m), 200000]], ser_tx(tx_fmw_bad), "P2SH,WITNESS"])

    # CONST_SCRIPTCODE invalid copies of all 12 OP_CODESEPARATOR / FindAndDelete tests
    invalid.append(["SCRIPT_VERIFY_CONST_SCRIPTCODE tests (copied from OP_CODESEPARATOR / FindAndDelete tests)"])
    for comment, entry in const_sc_invalid:
        if comment:
            invalid.append([comment])
        invalid.append(entry)

    valid.append(["Make diffs cleaner by leaving a comment here without comma at the end"])
    invalid.append(["Make diffs cleaner by leaving a comment here without comma at the end"])
    return valid, invalid


def format_json_fixture(entries: list) -> str:
    lines = ["["]
    for i, item in enumerate(entries):
        comma = "," if i + 1 < len(entries) else ""
        lines.append(json.dumps(item) + comma)
    lines.append("]")
    return "\n".join(lines) + "\n"


def main() -> None:
    valid, invalid = build_vectors()
    n_valid = sum(1 for x in valid if isinstance(x[0], list))
    n_invalid = sum(1 for x in invalid if isinstance(x[0], list))
    n_badtx = sum(1 for x in invalid if isinstance(x[0], list) and x[2] == "BADTX")
    assert n_valid == 120, f"expected 120 valid vectors, got {n_valid}"
    assert n_invalid == 94, f"expected 94 invalid vectors, got {n_invalid}"
    assert n_badtx == 10, f"expected 10 BADTX vectors, got {n_badtx}"

    # Verify no non-BADTX vector has an empty output (nValue == 0 && scriptPubKey.empty())
    for label, dataset in [("tx_valid", valid), ("tx_invalid", invalid)]:
        for idx, item in enumerate(dataset):
            if not isinstance(item[0], list):
                continue
            tx = CTransaction()
            tx.deserialize(io_bytes(bytes.fromhex(item[1])))
            if item[2] != "BADTX":
                for o in tx.vout:
                    assert not (o.nValue == 0 and len(o.scriptPubKey) == 0), f"{label}[{idx}] has empty output"

    data_dir = REPO_ROOT / "src" / "test" / "data"
    (data_dir / "tx_valid.json").write_text(format_json_fixture(valid), encoding="utf-8")
    (data_dir / "tx_invalid.json").write_text(format_json_fixture(invalid), encoding="utf-8")
    print(f"Generated {n_valid} tx_valid vectors and {n_invalid} tx_invalid vectors ({n_badtx} BADTX).")


if __name__ == "__main__":
    main()
