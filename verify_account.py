#!/usr/bin/env python3
"""Check that account_state.json matches the chain before spending gas.

Exits non-zero when the local key no longer controls the deployed account,
which happens if a rotation was never persisted. In that case the account is
unrecoverable by design (one-time keys) and a new account must be deployed.
"""
import json
import sys
from pathlib import Path

import keystore
import qg

ROOT = Path(__file__).parent


def main() -> int:
    if not (ROOT / "account_state.json").exists():
        print("no account_state.json — run: python qg.py deploy")
        return 2
    st, _encrypted = keystore.load_state(ROOT / "account_state.json")
    w3 = qg.w3conn()
    c = w3.eth.contract(address=qg.Web3.to_checksum_address(st["account"]), abi=qg.ABI)
    def norm(h):
        return h.lower().replace("0x", "")

    on_chain = norm(c.functions.currentKeyHash().call().hex())
    local = norm(st["current"]["public_hash"])
    on_next = norm(c.functions.nextKeyHash().call().hex())
    local_next = norm(st["next"]["public_hash"])
    nonce = c.functions.nonce().call()
    locked = c.functions.locked().call()
    cur_ok = on_chain == local
    next_ok = on_next == local_next
    ok = cur_ok and next_ok and not locked
    print(f"account : {st['account']}")
    print(f"nonce   : {nonce}")
    print(f"locked  : {locked}")
    print(f"chain   : current 0x{on_chain}")
    print(f"local   : current 0x{local}")
    print(f"chain   : next    0x{on_next}")
    print(f"local   : next    0x{local_next}")
    if locked:
        print("status  : LOCKED — deployer froze the account")
    elif not cur_ok:
        print("status  : OUT OF SYNC (currentKeyHash) — deploy a new account")
    elif not next_ok:
        print("status  : OUT OF SYNC (nextKeyHash) — do not transact; reconcile or deploy a new account")
    else:
        print("status  : OK")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
