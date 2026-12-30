#!/usr/bin/env python3
"""Top up the gas wallet when its QMS balance falls below a floor.

Intended for cron together with monitor.py. The funding key is separate from
the deployer/relayer key and read from --keyfile or QG_FUND_KEY.

    python scripts/fund_gas.py --min 0.5 --amount 1.0 --dry-run
    python scripts/fund_gas.py --min 0.5 --amount 1.0
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import keystore  # noqa: E402
import qg  # noqa: E402
from eth_account import Account  # noqa: E402


def plan_topup(balance: float, minimum: float, amount: float) -> float:
    """Return the amount to send, or 0 when no top-up is needed."""
    if amount <= 0:
        raise ValueError("amount must be positive")
    if balance >= minimum:
        return 0.0
    return float(amount)


def default_state_path() -> Path:
    env = os.environ.get("QG_FUND_STATE") or os.environ.get("QG_FINAL_STATE")
    if env:
        return Path(env)
    final = ROOT / "final_state.json"
    return final if final.exists() else ROOT / "account_state.json"


def resolve_target(explicit: str | None = None, state_path: str | Path | None = None) -> str:
    """Pick the gas wallet: explicit/env address, else state admin (final) or deployer (v2)."""
    target = explicit or os.environ.get("QG_RELAYER_ADDRESS")
    if not target:
        path = Path(state_path) if state_path else default_state_path()
        state, _ = keystore.load_state(path)
        target = state.get("admin") or state.get("deployer")
        if not target:
            raise SystemExit(f"no admin/deployer in {path}; pass --to or set QG_RELAYER_ADDRESS")
    return qg.Web3.to_checksum_address(target)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--to", default=None, help="gas wallet (default: state admin/deployer or QG_RELAYER_ADDRESS)")
    ap.add_argument("--state", default=None, help="state file (default: final_state.json if present, else account_state.json)")
    ap.add_argument("--min", type=float, default=0.5)
    ap.add_argument("--amount", type=float, default=1.0)
    ap.add_argument("--keyfile", default="treasury.key")
    ap.add_argument("--proxy", default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    target = resolve_target(args.to, args.state)

    w3 = qg.w3conn(args.proxy)
    balance = w3.eth.get_balance(target) / 1e18
    amount = plan_topup(balance, args.min, args.amount)
    print(f"gas wallet {target}: {balance:.4f} QMS (floor {args.min})")
    if amount == 0:
        print("no top-up needed")
        return 0
    print(f"top-up needed: {amount:.4f} QMS")
    if args.dry_run:
        return 0

    key = os.environ.get("QG_FUND_KEY") or qg._load_key(args.keyfile)
    acct = Account.from_key(key)
    if acct.address.lower() == target.lower():
        raise SystemExit("funding key equals target wallet")
    tx = {
        "from": acct.address,
        "to": target,
        "value": w3.to_wei(amount, "ether"),
        "nonce": w3.eth.get_transaction_count(acct.address),
        "chainId": qg.CHAIN_ID,
        "gas": 21000,
    }
    res = qg.send(w3, tx, key)
    print(f"top-up tx: {res['hash']} status={res['status']} block={res['block']}")
    return 0 if res.get("status") == 1 else 1


if __name__ == "__main__":
    sys.exit(main())
