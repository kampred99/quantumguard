#!/usr/bin/env python3
"""Build a JSON history ledger for a QuantumGuard account.

Reads the QMSScan (Blockscout compatible) `txlist` endpoint and normalizes every
transaction into a stable schema. No API key is required for the public testnet
explorer. Useful for dashboards, status pages, and cross-checking docs against
what the chain actually recorded.

Usage:
    python indexer.py
    python indexer.py --account 0x... --out history.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import keystore

ROOT = Path(__file__).parent
EXPLORER_API = os.environ.get("QMS_EXPLORER_API", "https://testnet.qmsscan.io/api")
CHAIN_ID = 19480


def normalize(tx: dict) -> dict:
    status = tx.get("txreceipt_status")
    if status in (None, ""):
        status = "0" if tx.get("isError") == "1" else "1"
    return {
        "hash": tx["hash"],
        "block": int(tx["blockNumber"]),
        "timestamp": int(tx.get("timeStamp") or 0),
        "from": tx.get("from", "").lower(),
        "to": (tx.get("to") or "").lower(),
        "value_wei": str(tx.get("value", "0")),
        "gas_used": int(tx.get("gasUsed") or 0),
        "status": int(status),
        "nonce": int(tx["nonce"]) if tx.get("nonce") else None,
    }


def fetch_txs(account: str, api: str = EXPLORER_API, timeout: int = 20) -> list[dict]:
    query = urllib.parse.urlencode(
        {"module": "account", "action": "txlist", "address": account, "sort": "asc"}
    )
    req = urllib.request.Request(f"{api}?{query}", headers={"User-Agent": "quantumguard-indexer/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        payload = json.load(res)
    status = str(payload.get("status"))
    result = payload.get("result")
    if status != "1":
        if isinstance(result, str) and "no transactions found" in result.lower():
            return []
        raise RuntimeError(f"explorer error: {payload.get('message')} {result}")
    if not isinstance(result, list):
        raise RuntimeError("explorer returned a non-list result")
    return [normalize(tx) for tx in result]


def build_ledger(account: str, api: str = EXPLORER_API) -> dict:
    txs = fetch_txs(account, api=api)
    return {
        "account": account,
        "chain_id": CHAIN_ID,
        "source": api,
        "fetched_at": int(time.time()),
        "count": len(txs),
        "total_gas_used": sum(tx["gas_used"] for tx in txs),
        "failed": sum(1 for tx in txs if tx["status"] != 1),
        "transactions": txs,
    }


def default_state_path() -> Path:
    env = os.environ.get("QG_FINAL_STATE")
    if env:
        return Path(env)
    final = ROOT / "final_state.json"
    return final if final.exists() else ROOT / "account_state.json"


def account_from_state(path: str | Path | None = None) -> str:
    state, _ = keystore.load_state(Path(path) if path else default_state_path())
    return state["account"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--account", default=None)
    ap.add_argument("--state", default=None, help="state file (default: final_state.json if present, else account_state.json)")
    ap.add_argument("--api", default=EXPLORER_API)
    ap.add_argument("--out", default=None, help="write the ledger JSON to this file")
    args = ap.parse_args()

    account = args.account or account_from_state(args.state)
    ledger = build_ledger(account, api=args.api)
    print(f"account : {ledger['account']}")
    print(f"txs     : {ledger['count']} ({ledger['failed']} failed)")
    print(f"gas     : {ledger['total_gas_used']:,}")
    for tx in ledger["transactions"]:
        print(f"  block {tx['block']:>7}  nonce {str(tx['nonce']):>3}  gas {tx['gas_used']:>9,}  status {tx['status']}  {tx['hash']}")
    if args.out:
        Path(args.out).write_text(json.dumps(ledger, indent=2) + "\n")
        print(f"written -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
