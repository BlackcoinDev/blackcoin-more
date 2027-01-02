#!/usr/bin/env python3
"""Spend a minimal-encoding CSV P2SH test output (dry-run via testmempoolaccept unless --broadcast)."""
import argparse
import json
import sys
from blackmore_p2sh import (
    DEFAULT_FEE_BLK,
    add_rpc_args,
    build_p2sh_signed_tx,
    client_from_args,
    fetch_utxo_sats,
    min_fee_sats,
    parse_blk_amount,
    parse_tx,
    resolve_spend_amounts,
    sats_to_blk,
    sign_p2sh_input,
    validate_csv_block_delay,
    write_private_json,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_rpc_args(parser)
    parser.add_argument("--setup", required=True, help="Setup JSON from csv_correct_setup.py")
    parser.add_argument("--txid", required=True, help="Funding transaction ID")
    parser.add_argument("--vout", type=int, required=True, help="Funding output index")
    parser.add_argument("--return-addr", required=True, help="Destination address for returned funds")
    parser.add_argument("--amount", type=parse_blk_amount, default=None, help="Output amount in BLK (default: UTXO value minus --fee)")
    parser.add_argument("--fee", type=parse_blk_amount, default=DEFAULT_FEE_BLK, help=f"Fee in BLK when --amount is omitted (default: {DEFAULT_FEE_BLK})")
    parser.add_argument("--sequence", type=int, default=None, help="Input nSequence (default: delay from setup JSON)")
    parser.add_argument("--broadcast", action="store_true", help="Broadcast via sendrawtransaction after testmempoolaccept passes")
    parser.add_argument("--out", default=None, help="Output result JSON path (default: private mkstemp file, mode 0600)")
    args = parser.parse_args()

    rpc = client_from_args(args)
    with open(args.setup) as f:
        setup = json.load(f)

    cfg = setup["csv_correct"]
    redeem = cfg["redeem_script_hex"]
    pubkey_addr = cfg["pubkey_address"]
    try:
        sequence = validate_csv_block_delay(cfg["delay"] if args.sequence is None else args.sequence)
    except ValueError as e:
        parser.error(str(e))

    input_sats = fetch_utxo_sats(rpc, args.txid, args.vout)
    output_sats, fee_sats = resolve_spend_amounts(input_sats, args.amount, args.fee)
    wif = rpc.wallet_call("dumpprivkey", [pubkey_addr])

    print(f"CSV redeem script: {redeem}")
    print(f"Funding UTXO:      {args.txid}:{args.vout} (nSequence={sequence})")
    print(f"Input:             {sats_to_blk(input_sats)} BLK, Output: {sats_to_blk(output_sats)} BLK, Fee: {sats_to_blk(fee_sats)} BLK")

    raw = rpc.wallet_call(
        "createrawtransaction",
        [[{"txid": args.txid, "vout": args.vout, "sequence": sequence}], [{args.return_addr: float(sats_to_blk(output_sats))}], 0],
    )
    tx = parse_tx(raw)
    sig_hex = sign_p2sh_input(wif, tx, 0, redeem)
    signed = build_p2sh_signed_tx(tx, 0, sig_hex, redeem)
    print(f"Signed tx:         {signed}")

    test = rpc.call("testmempoolaccept", [[signed]])
    print(f"\nMempool accept: {test[0]['allowed']}")
    if not test[0]["allowed"]:
        print(f"  reject-reason: {test[0].get('reject-reason', 'unknown')}")
        sys.exit(1)
    vsize = test[0]["vsize"]
    if fee_sats < min_fee_sats(vsize):
        raise RuntimeError(
            f"Fee {sats_to_blk(fee_sats)} BLK is below minimum {sats_to_blk(min_fee_sats(vsize))} BLK for vsize {vsize}"
        )
    print(f"  vsize: {vsize}, fees: {test[0]['fees']}")

    txid = None
    if args.broadcast:
        print("\nBroadcasting...")
        txid = rpc.call("sendrawtransaction", [signed])
        print(f"Broadcast txid: {txid}")
    else:
        print("\nDry run only (pass --broadcast to call sendrawtransaction).")

    result = {
        "funding_txid": args.txid,
        "funding_vout": args.vout,
        "spending_txid": txid,
        "spending_hex": signed,
        "redeem_script": redeem,
        "nSequence": sequence,
        "fee": float(sats_to_blk(fee_sats)),
        "return_address": args.return_addr,
    }
    out_path = write_private_json(args.out, result, prefix="blackmore_csv_correct_result_")
    print(f"Result saved to {out_path} (mode 0600)")


if __name__ == "__main__":
    main()
