#!/usr/bin/env python3
"""Test multiple nSequence values for a CSV P2SH spend via testmempoolaccept."""
import argparse
import json
from blackmore_p2sh import (
    DEFAULT_FEE_BLK,
    add_rpc_args,
    build_p2sh_signed_tx,
    client_from_args,
    csv_config_from_setup,
    fetch_utxo_sats,
    min_fee_sats,
    parse_blk_amount,
    parse_tx,
    resolve_spend_amounts,
    sats_to_blk,
    sign_p2sh_input,
    write_private_text,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_rpc_args(parser)
    parser.add_argument("--setup", required=True, help="Setup JSON path")
    parser.add_argument("--txid", required=True, help="CSV funding txid")
    parser.add_argument("--vout", type=int, default=0, help="CSV funding vout (default: 0)")
    parser.add_argument("--return-addr", required=True, help="Destination address for returned funds")
    parser.add_argument("--amount", type=parse_blk_amount, default=None, help="Output amount in BLK (default: UTXO value minus --fee)")
    parser.add_argument("--fee", type=parse_blk_amount, default=DEFAULT_FEE_BLK, help=f"Fee in BLK when --amount is omitted (default: {DEFAULT_FEE_BLK})")
    parser.add_argument("--out", default=None, help="Path to write first passing tx hex (default: private mkstemp file, mode 0600)")
    args = parser.parse_args()

    rpc = client_from_args(args)
    with open(args.setup) as f:
        setup = json.load(f)

    csv_cfg = csv_config_from_setup(setup)
    input_sats = fetch_utxo_sats(rpc, args.txid, args.vout)
    output_sats, fee_sats = resolve_spend_amounts(input_sats, args.amount, args.fee)
    print(f"Input: {sats_to_blk(input_sats)} BLK, Output: {sats_to_blk(output_sats)} BLK, Fee: {sats_to_blk(fee_sats)} BLK")

    csv_wif = rpc.wallet_call("dumpprivkey", [csv_cfg["pubkey_address"]])
    csv_redeem = csv_cfg["redeem_script_hex"]

    for seq_label, seq in [
        ("0", 0),
        ("1", 1),
        ("0x40000001", 0x40000001),
        ("0x40000000", 0x40000000),
        ("0x00010000", 0x00010000),
    ]:
        raw = rpc.wallet_call(
            "createrawtransaction",
            [[{"txid": args.txid, "vout": args.vout, "sequence": seq}], [{args.return_addr: float(sats_to_blk(output_sats))}], 0],
        )
        tx = parse_tx(raw)
        sig = sign_p2sh_input(csv_wif, tx, 0, csv_redeem)
        signed = build_p2sh_signed_tx(tx, 0, sig, csv_redeem)
        test = rpc.call("testmempoolaccept", [[signed]])
        print(f"nSequence={seq_label} ({seq}): allowed={test[0]['allowed']} reason={test[0].get('reject-reason', '')}")
        if test[0]["allowed"]:
            vsize = test[0]["vsize"]
            if fee_sats < min_fee_sats(vsize):
                raise RuntimeError(
                    f"Fee {sats_to_blk(fee_sats)} BLK is below minimum {sats_to_blk(min_fee_sats(vsize))} BLK for vsize {vsize}"
                )
            out_path = write_private_text(args.out, signed + "\n", prefix="blackmore_csv_final_tx_", suffix=".txt")
            print(f"  SIGNED TX: {signed}")
            print(f"  Saved to {out_path} (mode 0600)")
            break


if __name__ == "__main__":
    main()
