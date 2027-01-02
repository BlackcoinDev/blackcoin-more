#!/usr/bin/env python3
"""Spend a legacy 2-of-3 multisig P2SH output using signrawtransactionwithkey."""
import argparse
import json
import sys
from blackmore_p2sh import (
    DEFAULT_FEE_BLK,
    add_rpc_args,
    blk_to_sats,
    client_from_args,
    fetch_utxo_sats,
    min_fee_sats,
    p2sh_script_pubkey,
    parse_blk_amount,
    resolve_spend_amounts,
    sats_to_blk,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_rpc_args(parser)
    parser.add_argument("--setup", required=True, help="Setup JSON path from legacy_scripts_setup.py")
    parser.add_argument("--txid", required=True, help="Funding transaction ID")
    parser.add_argument("--vout", type=int, required=True, help="Funding output index")
    parser.add_argument("--return-addr", required=True, help="Destination address for returned funds")
    parser.add_argument("--amount", type=parse_blk_amount, default=None, help="Output amount in BLK (default: UTXO value minus --fee)")
    parser.add_argument("--fee", type=parse_blk_amount, default=DEFAULT_FEE_BLK, help=f"Fee in BLK when --amount is omitted (default: {DEFAULT_FEE_BLK})")
    parser.add_argument("--input-amount", type=parse_blk_amount, default=None, help="Optional sanity-check override for funding output amount in BLK")
    parser.add_argument("--broadcast", action="store_true", help="Broadcast via sendrawtransaction after testmempoolaccept passes")
    args = parser.parse_args()

    rpc = client_from_args(args)
    with open(args.setup) as f:
        setup = json.load(f)
    multisig = setup["multisig"]
    redeem = multisig["redeem_script_hex"]

    input_sats = fetch_utxo_sats(rpc, args.txid, args.vout)
    if args.input_amount is not None and blk_to_sats(args.input_amount) != input_sats:
        raise RuntimeError(
            f"--input-amount {args.input_amount} BLK does not match actual UTXO value {sats_to_blk(input_sats)} BLK"
        )
    output_sats, fee_sats = resolve_spend_amounts(input_sats, args.amount, args.fee)
    wif_keys = [rpc.wallet_call("dumpprivkey", [addr]) for addr in multisig["pubkey_addresses"]]

    raw = rpc.wallet_call(
        "createrawtransaction",
        [[{"txid": args.txid, "vout": args.vout}], [{args.return_addr: float(sats_to_blk(output_sats))}]],
    )
    prevtx = {
        "txid": args.txid,
        "vout": args.vout,
        "scriptPubKey": p2sh_script_pubkey(redeem),
        "redeemScript": redeem,
        "amount": float(sats_to_blk(input_sats)),
    }
    signed_result = rpc.wallet_call("signrawtransactionwithkey", [raw, wif_keys, [prevtx]])
    if not signed_result.get("complete"):
        raise RuntimeError(f"signrawtransactionwithkey did not complete: {signed_result.get('errors', 'incomplete')}")
    signed_hex = signed_result["hex"]
    print(f"Input:  {sats_to_blk(input_sats)} BLK, Output: {sats_to_blk(output_sats)} BLK, Fee: {sats_to_blk(fee_sats)} BLK")
    print(f"Signed tx: {signed_hex}")

    test = rpc.call("testmempoolaccept", [[signed_hex]])
    print(f"Mempool accept: {test[0]['allowed']}")
    if not test[0]["allowed"]:
        print(f"  reject-reason: {test[0].get('reject-reason', 'unknown')}")
        sys.exit(1)
    vsize = test[0]["vsize"]
    if fee_sats < min_fee_sats(vsize):
        raise RuntimeError(
            f"Fee {sats_to_blk(fee_sats)} BLK is below minimum {sats_to_blk(min_fee_sats(vsize))} BLK for vsize {vsize}"
        )
    print(f"  vsize: {vsize}, fees: {test[0]['fees']}")

    if args.broadcast:
        txid = rpc.call("sendrawtransaction", [signed_hex])
        print(f"Broadcast txid: {txid}")
    else:
        print("Dry run only (pass --broadcast to call sendrawtransaction).")


if __name__ == "__main__":
    main()
