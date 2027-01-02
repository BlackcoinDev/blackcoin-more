#!/usr/bin/env python3
"""Manually sign CLTV/CSV-style P2SH outputs with low-S enforcement and test via testmempoolaccept."""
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
    write_private_json,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_rpc_args(parser)
    parser.add_argument("--setup", required=True, help="Setup JSON path")
    parser.add_argument("--return-addr", required=True, help="Destination address for returned funds")
    parser.add_argument("--amount", type=parse_blk_amount, default=None, help="Output amount in BLK (default: UTXO value minus --fee)")
    parser.add_argument("--fee", type=parse_blk_amount, default=DEFAULT_FEE_BLK, help=f"Fee in BLK when --amount is omitted (default: {DEFAULT_FEE_BLK})")
    parser.add_argument("--cltv-txid", help="CLTV funding txid")
    parser.add_argument("--cltv-vout", type=int, default=0, help="CLTV funding vout (default: 0)")
    parser.add_argument("--csv-txid", help="CSV funding txid")
    parser.add_argument("--csv-vout", type=int, default=0, help="CSV funding vout (default: 0)")
    parser.add_argument("--out", default=None, help="Output JSON path (default: private mkstemp file, mode 0600)")
    args = parser.parse_args()

    if not args.cltv_txid and not args.csv_txid:
        parser.error("Provide at least one of --cltv-txid or --csv-txid")

    rpc = client_from_args(args)
    with open(args.setup) as f:
        setup = json.load(f)

    tests = {}
    if args.cltv_txid:
        tests["cltv"] = {
            "txid": args.cltv_txid,
            "vout": args.cltv_vout,
            "redeem": setup["cltv"]["redeem_script_hex"],
            "sequence": 0xFFFFFFFE,
            "locktime": setup["cltv"]["lock_height"],
            "wif": rpc.wallet_call("dumpprivkey", [setup["cltv"]["pubkey_address"]]),
        }
    if args.csv_txid:
        csv_cfg = csv_config_from_setup(setup)
        tests["csv"] = {
            "txid": args.csv_txid,
            "vout": args.csv_vout,
            "redeem": csv_cfg["redeem_script_hex"],
            "sequence": csv_cfg.get("delay", 0),
            "locktime": 0,
            "wif": rpc.wallet_call("dumpprivkey", [csv_cfg["pubkey_address"]]),
        }

    final_txs = {}
    for name, cfg in tests.items():
        print(f"\n=== {name.upper()} ===")
        input_sats = fetch_utxo_sats(rpc, cfg["txid"], cfg["vout"])
        output_sats, fee_sats = resolve_spend_amounts(input_sats, args.amount, args.fee)
        print(f"Input: {sats_to_blk(input_sats)} BLK, Output: {sats_to_blk(output_sats)} BLK, Fee: {sats_to_blk(fee_sats)} BLK")

        inputs = [{"txid": cfg["txid"], "vout": cfg["vout"], "sequence": cfg["sequence"]}]
        outputs = [{args.return_addr: float(sats_to_blk(output_sats))}]
        raw_hex = rpc.wallet_call("createrawtransaction", [inputs, outputs, cfg["locktime"]])

        tx = parse_tx(raw_hex)
        sig_hex = sign_p2sh_input(cfg["wif"], tx, 0, cfg["redeem"])
        signed_hex = build_p2sh_signed_tx(tx, 0, sig_hex, cfg["redeem"])
        print(f"Signed tx: {signed_hex}")

        test = rpc.call("testmempoolaccept", [[signed_hex]])
        print(f"Mempool accept: {test[0]['allowed']}")
        if not test[0]["allowed"]:
            print(f"  reject-reason: {test[0].get('reject-reason', 'unknown')}")
        else:
            vsize = test[0]["vsize"]
            if fee_sats < min_fee_sats(vsize):
                raise RuntimeError(
                    f"Fee {sats_to_blk(fee_sats)} BLK is below minimum {sats_to_blk(min_fee_sats(vsize))} BLK for vsize {vsize}"
                )
            print(f"  vsize: {vsize}, fees: {test[0]['fees']}")
            final_txs[name] = signed_hex

    out_path = write_private_json(args.out, final_txs, prefix="blackmore_scripttest_manual_signed_v2_")
    print(f"\nSaved passing txs to {out_path} (mode 0600)")


if __name__ == "__main__":
    main()
