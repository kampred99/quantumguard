#!/usr/bin/env python3
"""Operational health check for the deployed QuantumGuard account.

Checks, in one pass:
  - RPC reachable and returning a recent finalized block
  - contract code exists at the recorded address
  - local state current/next public hashes match the chain
  - account is not locked
  - no unresolved pending_tx in local state
  - gas wallet balance is above the configured floor
  - contract balance (informational)

Exit codes: 0 healthy, 1 alert, 2 check failed (RPC or state error).
Alerts can be posted as JSON to QMS_ALERT_WEBHOOK or --webhook.

Usage:
    python monitor.py
    python monitor.py --json --min-balance 0.5
    python monitor.py --account 0x...
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

import keystore
import qg

ROOT = Path(__file__).parent


def norm(h) -> str:
    if isinstance(h, (bytes, bytearray)):
        h = h.hex()
    return str(h).lower().replace("0x", "")


def check(account_addr: str | None, state_path: Path, min_balance: float) -> tuple[dict, int]:
    report: dict = {"timestamp": int(time.time()), "alerts": [], "checks": {}}
    alerts = report["alerts"]

    state = None
    if state_path.exists():
        state, encrypted = keystore.load_state(state_path)
        report["state_encrypted"] = encrypted
        account_addr = account_addr or state.get("account")
    elif not account_addr:
        report["checks"]["state"] = "missing"
        alerts.append("account_state.json not found and --account not given")
        return report, 2

    report["account"] = account_addr

    try:
        w3 = qg.w3conn(None)
        latest = w3.eth.block_number
        finalized = w3.eth.get_block("finalized").number
        report["checks"]["rpc"] = "ok"
        report["block"] = latest
        report["finalized_block"] = finalized
        if finalized <= 0:
            alerts.append("finalized block is still genesis; finality looks unavailable")
    except Exception as exc:
        report["checks"]["rpc"] = f"error: {exc}"
        return report, 2

    try:
        code = w3.eth.get_code(qg.Web3.to_checksum_address(account_addr))
        report["checks"]["contract_code_bytes"] = len(code)
        if len(code) == 0:
            alerts.append("no contract code at the recorded account address")
            return report, 1

        c = w3.eth.contract(address=qg.Web3.to_checksum_address(account_addr), abi=qg.ABI)
        on_cur = norm(c.functions.currentKeyHash().call())
        on_next = norm(c.functions.nextKeyHash().call())
        nonce = c.functions.nonce().call()
        locked = c.functions.locked().call()
        deployer = c.functions.deployer().call()
        report["nonce"] = nonce
        report["locked"] = locked
        report["deployer"] = deployer
        report["account_balance_qms"] = w3.eth.get_balance(qg.Web3.to_checksum_address(account_addr)) / 1e18
        report["checks"]["contract"] = "ok"

        if locked:
            alerts.append("account is locked")
        if state is not None:
            loc_cur = norm(state.get("current", {}).get("public_hash", ""))
            loc_next = norm(state.get("next", {}).get("public_hash", ""))
            report["checks"]["state_current_matches"] = loc_cur == on_cur
            report["checks"]["state_next_matches"] = loc_next == on_next
            if loc_cur != on_cur:
                alerts.append("local current key hash does not match currentKeyHash()")
            if loc_next != on_next:
                alerts.append("local next key hash does not match nextKeyHash()")
            if state.get("pending_tx"):
                report["checks"]["pending_tx"] = state["pending_tx"].get("hash")
                alerts.append("state has an unresolved pending_tx")

        relayer = os.environ.get("QG_RELAYER_ADDRESS", deployer)
        bal = w3.eth.get_balance(qg.Web3.to_checksum_address(relayer)) / 1e18
        report["gas_wallet"] = relayer
        report["gas_balance_qms"] = bal
        if bal < min_balance:
            alerts.append(f"gas wallet {relayer} holds {bal:.4f} QMS, below floor {min_balance}")
    except Exception as exc:
        report["checks"]["contract"] = f"error: {exc}"
        return report, 2

    return report, (1 if alerts else 0)


def notify(webhook: str, report: dict) -> None:
    payload = json.dumps({"text": "QuantumGuard alert: " + "; ".join(report["alerts"]), "report": report}).encode()
    req = urllib.request.Request(webhook, data=payload, headers={"content-type": "application/json"}, method="POST")
    try:
        urllib.request.urlopen(req, timeout=10).read()
    except Exception as exc:
        print(f"webhook failed: {exc}", file=sys.stderr)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--account", default=None)
    ap.add_argument("--state", default=str(ROOT / "account_state.json"))
    ap.add_argument("--min-balance", type=float, default=0.5)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--webhook", default=os.environ.get("QMS_ALERT_WEBHOOK", ""))
    args = ap.parse_args()

    report, code = check(args.account, Path(args.state), args.min_balance)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = {0: "OK", 1: "ALERT", 2: "ERROR"}[code]
        print(f"[{status}] account={report.get('account')} nonce={report.get('nonce')} "
              f"block={report.get('block')} gas={report.get('gas_balance_qms')}")
        for alert in report["alerts"]:
            print(f"  alert: {alert}")
    if code != 0 and args.webhook:
        notify(args.webhook, report)
    return code


if __name__ == "__main__":
    sys.exit(main())
