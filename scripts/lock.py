#!/usr/bin/env python3
"""Freeze the deployed PQAccount with lock(). Irreversible.

Only call this when a one-time key is suspected to be compromised or the
account should be retired. Requires the deployer key.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import keystore  # noqa: E402
import qg  # noqa: E402
from eth_account import Account  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keyfile", default="deployer.key")
    ap.add_argument("--proxy", default=None)
    ap.add_argument("--yes", action="store_true", help="skip the interactive confirmation")
    args = ap.parse_args()

    state_path = ROOT / "account_state.json"
    with keystore.state_lock(state_path):
        state, _ = keystore.load_state(state_path)
        key = qg._load_key(args.keyfile)
        acct = Account.from_key(key)
        if acct.address.lower() != state["deployer"].lower():
            raise SystemExit(f"key {acct.address} is not the recorded deployer {state['deployer']}")
        w3 = qg.w3conn(args.proxy)
        c = w3.eth.contract(address=qg.Web3.to_checksum_address(state["account"]), abi=qg.ABI)
        on_deployer = c.functions.deployer().call()
        if on_deployer.lower() != acct.address.lower():
            raise SystemExit(f"on-chain deployer is {on_deployer}, not {acct.address}")
        if c.functions.locked().call():
            print("account is already locked")
            return 0
        if not args.yes and sys.stdin.isatty():
            answer = input(f"Freeze {state['account']} permanently? type LOCK to continue: ")
            if answer.strip() != "LOCK":
                print("cancelled")
                return 1
        tx = c.functions.lock().build_transaction({
            "from": acct.address,
            "nonce": w3.eth.get_transaction_count(acct.address),
            "chainId": qg.CHAIN_ID,
            "gas": 100_000,
        })
        res = qg.send(w3, tx, key)
        print(f"lock tx: {res['hash']} status={res['status']} block={res['block']}")
        if res.get("pending"):
            return 2
        if res["status"] != 1:
            return 1
        print("locked:", c.functions.locked().call())
        return 0


if __name__ == "__main__":
    sys.exit(main())
