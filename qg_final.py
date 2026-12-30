#!/usr/bin/env python3
"""CLI wiring for the PQAccountFinal draft (w=16 WOTS + Merkle tree + deadline
+ admin + guardian recovery). Separate from the live v2 account_state.json.

State lives in final_state.json (encrypted with the same keystore/passphrase).

    python qg_final.py deploy --height 2
    python qg_final.py verify
    python qg_final.py execute --to 0x... --data 0x...
    python qg_final.py recover-propose --current-root 0x.. --next-root 0x.. --guardian-keyfile g1.key
    python qg_final.py recover-approve --guardian-keyfile g2.key
    python qg_final.py recover-execute
    python qg_final.py lock
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import solcx
from eth_account import Account
from web3 import Web3

import keystore
import qg

ROOT = Path(__file__).parent
STATE = Path(os.environ.get("QG_FINAL_STATE", str(ROOT / "final_state.json")))
CHAIN_ID = qg.CHAIN_ID
N = 32
W16_LEN = 67


def compile_final() -> tuple[str, list]:
    forge = shutil.which("forge") or str(Path.home() / ".foundry/bin/forge")
    if Path(forge).exists():
        subprocess.run([forge, "build", "--silent"], cwd=ROOT, check=True, capture_output=True)
        art = json.loads((ROOT / "out" / "PQAccountFinal.sol" / "PQAccountFinal.json").read_text())
        return "0x" + art["bytecode"]["object"].removeprefix("0x"), art["abi"]
    solcx.set_solc_version("0.8.26")
    files = ["WOTS16Verifier.sol", "PQAccountFinal.sol"]
    src = {f: (ROOT / "contracts" / f).read_text() for f in files}
    std = {
        "language": "Solidity",
        "sources": {k: {"content": v} for k, v in src.items()},
        "settings": {
            "optimizer": {"enabled": True, "runs": 200},
            "evmVersion": "cancun",
            "viaIR": True,
            "outputSelection": {"*": {"*": ["abi", "evm.bytecode"]}},
        },
    }
    out = solcx.compile_standard(std, allow_paths=str(ROOT / "contracts"))
    c = out["contracts"]["PQAccountFinal.sol"]["PQAccountFinal"]
    return "0x" + c["evm"]["bytecode"]["object"], c["abi"]


def keccak(data: bytes) -> bytes:
    return qg.keccak(data)


def leaf(pub_hex: str) -> bytes:
    """Merkle leaf = keccak256(raw publicKey bytes), matching the contract."""
    return keccak(bytes.fromhex(pub_hex.removeprefix('0x')))


def merkle_root(leaves: list[bytes]) -> bytes:
    level = list(leaves)
    while len(level) > 1:
        level = [keccak(level[i] + level[i + 1]) for i in range(0, len(level), 2)]
    return level[0]


def merkle_proof(leaves: list[bytes], idx: int) -> list[bytes]:
    level = list(leaves)
    proof = []
    i = idx
    while len(level) > 1:
        proof.append(level[i ^ 1])
        level = [keccak(level[j] + level[j + 1]) for j in range(0, len(level), 2)]
        i //= 2
    return proof


def new_batch(height: int) -> list[dict]:
    return [qg.w16_keygen() for _ in range(1 << height)]


def batch_roots(keys: list[dict]) -> bytes:
    return merkle_root([leaf(k["public"]) for k in keys])


def load_state(passphrase: str | None = None) -> tuple[dict, bool]:
    return keystore.load_state(STATE, passphrase)


def save_state(state: dict, encrypted: bool, passphrase: str | None = None) -> None:
    keystore.save_state(STATE, state, encrypted=encrypted, password=passphrase)


def make_pending_deploy(root: bytes, next_root: bytes, height: int, admin: str, g1: str, g2: str,
                        delay: int, cur: list, nxt: list) -> dict:
    return {
        "root": "0x" + root.hex(), "next_root": "0x" + next_root.hex(), "height": height,
        "admin": admin, "guardian1": g1, "guardian2": g2, "recovery_delay": delay,
        "current_keys": cur, "next_keys": nxt,
    }


def apply_deploy_receipt(pending: dict, receipt_status: int | None, contract: str | None) -> dict:
    """Build the live state from a pending deploy and its receipt; raise if not confirmed."""
    if receipt_status is None:
        raise RuntimeError("pending deploy is not confirmed yet")
    if receipt_status != 1 or not contract:
        raise RuntimeError("pending deploy reverted")
    state = dict(pending)
    state.pop("pending_deploy", None)
    state.update({"account": contract, "chain_id": CHAIN_ID, "leaf_index": 0, "nonce": 0})
    return state


def reconcile_pending_deploy(w3, state: dict) -> tuple[dict, bool]:
    """Resolve state['pending_deploy'] via receipt. Returns (state, changed)."""
    p = state.get("pending_deploy")
    if not p:
        return state, False
    rc = w3.eth.get_transaction_receipt(p["hash"])
    if rc is None:
        raise SystemExit("pending deploy not confirmed yet; refusing to deploy again")
    merged = {**state, **p["state"], "deploy_hash": p["hash"]}
    merged["pending_deploy"] = p
    new_state = apply_deploy_receipt(merged, rc.status, rc.contractAddress)
    return new_state, True


def cmd_deploy(args) -> None:
    with keystore.state_lock(STATE):
        key = qg._load_key(args.keyfile)
        acct = Account.from_key(key)
        w3 = qg.w3conn(args.proxy)
        encrypted = bool(os.environ.get("QG_PASSPHRASE_FILE") or os.environ.get("QG_PASSPHRASE"))
        if STATE.exists():
            existing, encrypted = load_state()
            if existing.get("pending_deploy"):
                existing, changed = reconcile_pending_deploy(w3, existing)
                if changed:
                    save_state(existing, encrypted)
                    print("reconciled pending deploy ->", existing["account"])
                return
            raise SystemExit("final_state.json already exists; remove it before deploying another account")
        height = args.height
        cur = new_batch(height)
        nxt = new_batch(height)
        root = batch_roots(cur)
        next_root = batch_roots(nxt)
        bc, abi = compile_final()
        factory = w3.eth.contract(abi=abi, bytecode=bc)
        admin = Web3.to_checksum_address(args.admin or acct.address)
        g1 = Web3.to_checksum_address(args.guardian1)
        g2 = Web3.to_checksum_address(args.guardian2)
        tx = factory.constructor(root, next_root, height, admin, g1, g2, args.recovery_delay).build_transaction({
            "from": acct.address, "gas": 4_000_000, "chainId": CHAIN_ID,
        })
        tx["nonce"] = w3.eth.get_transaction_count(acct.address)
        pending_state = make_pending_deploy(root, next_root, height, admin, g1, g2,
                                            args.recovery_delay, cur, nxt)
        hub = {}

        def remember_pending(tx_hash):
            hub["state"] = {"pending_deploy": {"hash": tx_hash, "state": pending_state}}
            save_state(hub["state"], encrypted)

        try:
            res = qg.send(w3, tx, key, on_signed=remember_pending)
        except SystemExit:
            raise
        if res.get("pending"):
            raise SystemExit(f"deploy tx {res['hash']} pending; pending_deploy saved in final_state.json, rerun deploy to reconcile")
        if res.get("status") != 1 or not res.get("contract"):
            raise SystemExit(f"deploy failed: {res}")
        state = apply_deploy_receipt(pending_state, res["status"], res["contract"])
        state["deploy_hash"] = res["hash"]
        save_state(state, encrypted)
        print(json.dumps({"account": state["account"], "root": state["root"], "next_root": state["next_root"],
                          "height": height, "tx": res["hash"]}, indent=2))


def cmd_verify(args) -> int:
    state, _ = load_state()
    w3 = qg.w3conn(args.proxy)
    c = w3.eth.contract(address=Web3.to_checksum_address(state["account"]), abi=compile_final()[1])
    checks = {
        "code": len(w3.eth.get_code(Web3.to_checksum_address(state["account"]))) > 0,
        "root": c.functions.currentRoot().call().hex().replace("0x", "") == state["root"].replace("0x", "").lower(),
        "next_root": c.functions.nextRoot().call().hex().replace("0x", "") == state["next_root"].replace("0x", "").lower(),
        "leaf_index": c.functions.leafIndex().call() == state["leaf_index"],
        "nonce": c.functions.nonce().call() == state["nonce"],
        "unlocked": not c.functions.locked().call(),
    }
    print(json.dumps(checks, indent=2))
    return 0 if all(checks.values()) else 1


def cmd_execute(args) -> None:
    with keystore.state_lock(STATE):
        _cmd_execute(args)


def _cmd_execute(args) -> None:
    state, encrypted = load_state()
    key = qg._load_key(args.keyfile)
    acct = Account.from_key(key)
    w3 = qg.w3conn(args.proxy)
    _, abi = compile_final()
    c = w3.eth.contract(address=Web3.to_checksum_address(state["account"]), abi=abi)
    if state.get("pending_tx"):
        ptx = state["pending_tx"]
        rc = w3.eth.get_transaction_receipt(ptx["hash"])
        if rc is None or rc.status != 1:
            raise SystemExit("pending_tx unresolved or reverted; refusing to sign")
        state["nonce"] = ptx["nonce_used"] + 1
        if ptx["last"]:
            state["current_keys"] = state["next_keys"]
            state["next_keys"] = ptx["next_after"]
            state["root"] = state["next_root"]
            state["next_root"] = ptx["new_next_root"]
            state["leaf_index"] = 0
        else:
            state["leaf_index"] = ptx["idx"] + 1
        state.pop("pending_tx", None)
        save_state(state, encrypted, os.environ.get("QG_PASSPHRASE") or None)
        print("reconciled pending_tx")
    if c.functions.locked().call():
        raise SystemExit("account locked")
    root = c.functions.currentRoot().call().hex().replace("0x", "").lower()
    if root != state["root"].replace("0x", "").lower():
        raise SystemExit("local root != chain currentRoot")
    idx = c.functions.leafIndex().call()
    if idx != state["leaf_index"]:
        raise SystemExit("local leaf_index != chain leafIndex")
    n = c.functions.nonce().call()
    if n != state["nonce"]:
        raise SystemExit("local nonce != chain nonce")
    height = state["height"]
    leaves_n = 1 << height
    cur_keys = state["current_keys"]
    last = idx == leaves_n - 1
    new_next_root = bytes([0]) * 32
    next_after = None
    if last:
        next_after = new_batch(height)
        new_next_root = batch_roots(next_after)
    target = Web3.to_checksum_address(args.to)
    data = bytes.fromhex(args.data.replace("0x", ""))
    deadline = int(time.time()) + args.deadline
    digest = c.functions.actionDigest(target, args.value, data, n, deadline, idx, new_next_root).call()
    digest = bytes(digest)
    pub = bytes.fromhex(cur_keys[idx]["public"])
    sig = qg.w16_sign(cur_keys[idx], digest)
    roots = [leaf(k["public"]) for k in cur_keys]
    proof = merkle_proof(roots, idx)
    tx = c.functions.execute(
        target, args.value, data, n, deadline, idx, sig, pub, proof, new_next_root
    ).build_transaction({"from": acct.address, "gas": args.gas, "chainId": CHAIN_ID, "value": 0})
    try:
        w3.eth.call({"from": acct.address, "to": state["account"], "data": tx["data"], "value": 0, "gas": args.gas}, block_identifier="latest")
    except Exception as exc:
        raise SystemExit(f"simulation reverted: {exc}")
    def remember_pending(tx_hash):
        state["pending_tx"] = {
            "hash": tx_hash, "nonce_used": n, "idx": idx, "last": last,
            "next_after": next_after, "new_next_root": "0x" + new_next_root.hex(),
        }
        save_state(state, encrypted, os.environ.get("QG_PASSPHRASE") or None)

    res = qg.send(w3, tx, key, on_signed=remember_pending)
    if res.get("status") != 1:
        raise SystemExit(f"execute failed; pending_tx kept: {res}")
    state.pop("pending_tx", None)
    if last:
        state["current_keys"] = state["next_keys"]
        state["next_keys"] = next_after
        state["root"] = state["next_root"]
        state["next_root"] = "0x" + new_next_root.hex()
        state["leaf_index"] = 0
    else:
        state["leaf_index"] = idx + 1
    state["nonce"] = n + 1
    save_state(state, encrypted, os.environ.get("QG_PASSPHRASE") or None)
    print(json.dumps({"hash": res["hash"], "status": res["status"], "leaf_index": state["leaf_index"],
                      "nonce": state["nonce"], "root": state["root"]}, indent=2))


def cmd_recover_propose(args) -> None:
    state, _ = load_state()
    key = qg._load_key(args.guardian_keyfile)
    acct = Account.from_key(key)
    if acct.address.lower() not in (state["guardian1"].lower(), state["guardian2"].lower()):
        raise SystemExit("key is not a recorded guardian")
    w3 = qg.w3conn(args.proxy)
    c = w3.eth.contract(address=Web3.to_checksum_address(state["account"]), abi=compile_final()[1])
    tx = c.functions.proposeRecovery(bytes.fromhex(args.current_root.replace("0x", "")), bytes.fromhex(args.next_root.replace("0x", ""))).build_transaction({
        "from": acct.address, "gas": 400_000, "chainId": CHAIN_ID,
    })
    res = qg.send(w3, tx, key)
    print(json.dumps(res, indent=2, default=str))


def cmd_recover_approve(args) -> None:
    state, _ = load_state()
    key = qg._load_key(args.guardian_keyfile)
    acct = Account.from_key(key)
    if acct.address.lower() not in (state["guardian1"].lower(), state["guardian2"].lower()):
        raise SystemExit("key is not a recorded guardian")
    w3 = qg.w3conn(args.proxy)
    c = w3.eth.contract(address=Web3.to_checksum_address(state["account"]), abi=compile_final()[1])
    tx = c.functions.approveRecovery().build_transaction({"from": acct.address, "gas": 200_000, "chainId": CHAIN_ID})
    print(json.dumps(qg.send(w3, tx, key), indent=2, default=str))


def cmd_recover_execute(args) -> None:
    with keystore.state_lock(STATE):
        _cmd_recover_execute(args)


def _cmd_recover_execute(args) -> None:
    state, encrypted = load_state()
    key = qg._load_key(args.keyfile)
    acct = Account.from_key(key)
    w3 = qg.w3conn(args.proxy)
    c = w3.eth.contract(address=Web3.to_checksum_address(state["account"]), abi=compile_final()[1])
    if c.functions.locked().call():
        raise SystemExit("account locked")
    rec_cur = c.functions.recoveryCurrentRoot().call()
    rec_next = c.functions.recoveryNextRoot().call()
    tx = c.functions.executeRecovery().build_transaction({"from": acct.address, "gas": 250_000, "chainId": CHAIN_ID})
    res = qg.send(w3, tx, key)
    if res.get("status") == 1:
        state["root"] = "0x" + bytes(rec_cur).hex().removeprefix("0x")
        state["next_root"] = "0x" + bytes(rec_next).hex().removeprefix("0x")
        state["leaf_index"] = 0
        state.pop("recovery_proposed", None)
        save_state(state, encrypted, os.environ.get("QG_PASSPHRASE") or None)
        res["recovered_root"] = state["root"]
    print(json.dumps(res, indent=2, default=str))
    if res.get("status") != 1:
        raise SystemExit(f"recovery execute failed: {res}")


def cmd_lock(args) -> None:
    state, _ = load_state()
    key = qg._load_key(args.keyfile)
    acct = Account.from_key(key)
    if acct.address.lower() != state["admin"].lower():
        raise SystemExit("key does not match recorded admin")
    w3 = qg.w3conn(args.proxy)
    c = w3.eth.contract(address=Web3.to_checksum_address(state["account"]), abi=compile_final()[1])
    tx = c.functions.lock().build_transaction({"from": acct.address, "gas": 100_000, "chainId": CHAIN_ID})
    print(json.dumps(qg.send(w3, tx, key), indent=2, default=str))


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--keyfile", default="deployer.key")
        p.add_argument("--proxy", default=None)

    p = sub.add_parser("deploy"); common(p)
    p.add_argument("--height", type=int, default=2)
    p.add_argument("--admin", default=None)
    p.add_argument("--guardian1", required=True)
    p.add_argument("--guardian2", required=True)
    p.add_argument("--recovery-delay", type=int, default=2 * 86400)
    p.set_defaults(fn=cmd_deploy)

    p = sub.add_parser("verify"); common(p); p.set_defaults(fn=cmd_verify)

    p = sub.add_parser("execute"); common(p)
    p.add_argument("--to", default="0x000000000000000000000000000000000000dEaD")
    p.add_argument("--data", default="0x")
    p.add_argument("--value", type=int, default=0)
    p.add_argument("--deadline", type=int, default=3600)
    p.add_argument("--gas", type=int, default=1_200_000)
    p.set_defaults(fn=cmd_execute)

    for name, fn in (("recover-propose", cmd_recover_propose), ("recover-approve", cmd_recover_approve)):
        p = sub.add_parser(name); p.add_argument("--guardian-keyfile", required=True); p.add_argument("--proxy", default=None)
        if name == "recover-propose":
            p.add_argument("--current-root", required=True); p.add_argument("--next-root", required=True)
        p.set_defaults(fn=fn)

    p = sub.add_parser("recover-execute"); common(p); p.set_defaults(fn=cmd_recover_execute)
    p = sub.add_parser("lock"); common(p); p.set_defaults(fn=cmd_lock)

    args = ap.parse_args()
    rc = args.fn(args)
    raise SystemExit(rc or 0)


if __name__ == "__main__":
    main()
