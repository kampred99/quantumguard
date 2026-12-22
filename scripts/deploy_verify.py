#!/usr/bin/env python3
"""Deploy PQAccount and verify its source on QMSScan in one command.

    python scripts/deploy_verify.py            # deploy then verify
    python scripts/deploy_verify.py --verify-only

Uses build/standard-input.json (regenerated if missing) and the constructor
arguments recorded in account_state.json. Prints the explorer API response and
exits non-zero if verification does not pass.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import keystore  # noqa: E402


def prepare_build() -> None:
    if not (ROOT / "build" / "standard-input.json").exists():
        subprocess.run([sys.executable, str(ROOT / "build_compile.py")], cwd=ROOT, check=True)


def constructor_args(state: dict) -> str:
    cur = state["current"]["public_hash"].replace("0x", "")
    nxt = state["next"]["public_hash"].replace("0x", "")
    if len(cur) != 64 or len(nxt) != 64:
        raise SystemExit("state public hashes must be 32-byte hex strings")
    return cur + nxt


def submit_verification(address: str, args_hex: str, compiler: str, api: str) -> str:
    payload = urllib.parse.urlencode({
        "module": "contract",
        "action": "verifysourcecode",
        "apikey": "",
        "contractaddress": address,
        "sourceCode": (ROOT / "build" / "standard-input.json").read_text(),
        "codeformat": "solidity-standard-json-input",
        "contractname": "PQAccount.sol:PQAccount",
        "compilerversion": compiler,
        "constructorArguements": args_hex,
    }).encode()
    req = urllib.request.Request(api, data=payload, headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=60) as res:
        body = json.loads(res.read())
    if str(body.get("status")) != "1" or not body.get("result"):
        raise SystemExit(f"explorer rejected verification: {body}")
    return body["result"]


def poll_verification(guid: str, api: str, attempts: int = 15, delay: float = 4.0) -> str:
    last = None
    for _ in range(attempts):
        time.sleep(delay)
        url = f"{api}?module=contract&action=checkverifystatus&guid={urllib.parse.quote(guid)}"
        with urllib.request.urlopen(url, timeout=30) as res:
            body = json.loads(res.read())
        last = str(body.get("result"))
        if last and "pending" not in last.lower():
            return last
    return last or "unknown"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keyfile", default="deployer.key")
    ap.add_argument("--proxy", default=None)
    ap.add_argument("--explorer-api", default="https://testnet.qmsscan.io/api")
    ap.add_argument("--compiler", default="v0.8.26+commit.8a97fa7a")
    ap.add_argument("--verify-only", action="store_true")
    args = ap.parse_args()

    prepare_build()

    if not args.verify_only:
        cmd = [sys.executable, str(ROOT / "qg.py"), "deploy", "--keyfile", args.keyfile]
        if args.proxy:
            cmd += ["--proxy", args.proxy]
        subprocess.run(cmd, cwd=ROOT, check=True)

    state, _ = keystore.load_state(ROOT / "account_state.json")
    address = state["account"]
    args_hex = constructor_args(state)
    guid = submit_verification(address, args_hex, args.compiler, args.explorer_api)
    result = poll_verification(guid, args.explorer_api)
    print(f"verification: {result}")
    print(f"explorer: https://testnet.qmsscan.io/address/{address}")
    if "pass - verified" not in result.lower():
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
