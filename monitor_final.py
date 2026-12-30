#!/usr/bin/env python3
"""Health check for a deployed PQAccountFinal (v3) account.

Checks: RPC, code, currentRoot/nextRoot/leafIndex/nonce vs final_state.json,
locked, unreconciled pending_deploy/pending_tx, pending recovery, admin balance.
Exit 0 healthy, 1 alert, 2 error. QG_FINAL_STATE / QG_PASSPHRASE_FILE supported.
"""
from __future__ import annotations
import argparse, json, os, sys, time, urllib.request
from pathlib import Path
from web3 import Web3

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))
import keystore, qg, qg_final

ABI = [
 {"name":"currentRoot","type":"function","stateMutability":"view","inputs":[],"outputs":[{"type":"bytes32"}]},
 {"name":"nextRoot","type":"function","stateMutability":"view","inputs":[],"outputs":[{"type":"bytes32"}]},
 {"name":"leafIndex","type":"function","stateMutability":"view","inputs":[],"outputs":[{"type":"uint256"}]},
 {"name":"nonce","type":"function","stateMutability":"view","inputs":[],"outputs":[{"type":"uint256"}]},
 {"name":"locked","type":"function","stateMutability":"view","inputs":[],"outputs":[{"type":"bool"}]},
 {"name":"admin","type":"function","stateMutability":"view","inputs":[],"outputs":[{"type":"address"}]},
 {"name":"height","type":"function","stateMutability":"view","inputs":[],"outputs":[{"type":"uint8"}]},
 {"name":"guardian1","type":"function","stateMutability":"view","inputs":[],"outputs":[{"type":"address"}]},
 {"name":"guardian2","type":"function","stateMutability":"view","inputs":[],"outputs":[{"type":"address"}]},
 {"name":"recoveryProposedAt","type":"function","stateMutability":"view","inputs":[],"outputs":[{"type":"uint256"}]},
 {"name":"recoveryDelay","type":"function","stateMutability":"view","inputs":[],"outputs":[{"type":"uint256"}]},
]

def norm(h): return str(h).lower().replace("0x","")

def check_relayer(url: str, expected_account: str | None = None,
                  max_queued: int = 100, timeout: float = 5.0) -> dict:
    out = {"url": url, "alerts": []}
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/health", timeout=timeout) as res:
            body = json.loads(res.read())
        out["health"] = body
        if not body.get("ok"):
            out["alerts"].append("relayer health is not ok")
        if expected_account and str(body.get("account", "")).lower() != expected_account.lower():
            out["alerts"].append("relayer account does not match live account")
        jobs = body.get("jobs") or {}
        if int(jobs.get("failed", 0)) > 0:
            out["alerts"].append(f"relayer has {int(jobs['failed'])} failed job(s)")
        if int(jobs.get("queued", 0)) > max_queued:
            out["alerts"].append(f"relayer queue has {int(jobs['queued'])} queued jobs (max {max_queued})")
    except Exception as exc:
        out["error"] = str(exc)
        out["alerts"].append(f"relayer health check failed: {exc}")
    return out


def check(state_path, min_balance, relayer_url: str | None = None, max_queued: int = 100):
    report={"timestamp":int(time.time()),"alerts":[],"checks":{}}
    try:
        state,_=keystore.load_state(state_path)
    except Exception as e:
        report["checks"]["state"]=f"error: {e}"; return report,2
    report["account"]=state["account"]
    if state.get("pending_deploy"): report["alerts"].append("unreconciled pending_deploy")
    if state.get("pending_tx"): report["alerts"].append("unreconciled pending_tx")
    try:
        w3=qg.w3conn(None)
        report["block"]=w3.eth.block_number
        acc=Web3.to_checksum_address(state["account"])
        if len(w3.eth.get_code(acc))==0:
            report["alerts"].append("no code at account address"); return report,1
        c=w3.eth.contract(address=acc,abi=ABI)
        cur=c.functions.currentRoot().call().hex(); nxt=c.functions.nextRoot().call().hex()
        leaf=c.functions.leafIndex().call(); nonce=c.functions.nonce().call()
        locked=c.functions.locked().call(); admin=c.functions.admin().call()
        height=c.functions.height().call()
        g1=c.functions.guardian1().call(); g2=c.functions.guardian2().call()
        rec=c.functions.recoveryProposedAt().call()
        delay=c.functions.recoveryDelay().call()
        report.update({"leaf_index":leaf,"nonce":nonce,"locked":locked,"admin":admin,
                       "height":height,"guardian1":g1,"guardian2":g2,
                       "recovery_proposed_at":rec,"recovery_delay":delay})
        config_checks = {
            "admin": ("admin", str(admin).lower()),
            "height": ("height", height),
            "guardian1": ("guardian1", str(g1).lower()),
            "guardian2": ("guardian2", str(g2).lower()),
            "recovery_delay": ("recovery_delay", delay),
        }
        for label, (state_key, chain_value) in config_checks.items():
            expected = state.get(state_key)
            if expected is None:
                continue
            ok = str(expected).lower() == str(chain_value).lower() if isinstance(chain_value, str) else expected == chain_value
            report["checks"][label] = ok
            if not ok:
                report["alerts"].append(f"{label} mismatch")
        if rec:
            report["recovery_ready_at"]=rec+delay
            report["recovery_ready"]=int(time.time())>=rec+delay
        report["checks"]["current_root"]=norm(cur)==norm(state["root"])
        report["checks"]["next_root"]=norm(nxt)==norm(state["next_root"])
        report["checks"]["leaf_index"]=leaf==state["leaf_index"]
        report["checks"]["nonce"]=nonce==state["nonce"]
        if not report["checks"]["current_root"]: report["alerts"].append("currentRoot mismatch")
        if not report["checks"]["next_root"]: report["alerts"].append("nextRoot mismatch")
        if leaf!=state["leaf_index"]: report["alerts"].append("leafIndex mismatch")
        if nonce!=state["nonce"]: report["alerts"].append("nonce mismatch")
        if locked: report["alerts"].append("account locked")
        if rec: report["alerts"].append("recovery proposal pending")
        bal=w3.eth.get_balance(acc)/1e18
        abal=w3.eth.get_balance(Web3.to_checksum_address(admin))/1e18
        report["account_balance_qms"]=bal; report["admin_balance_qms"]=abal
        if abal<min_balance: report["alerts"].append(f"admin gas balance {abal:.4f} below {min_balance}")
    except Exception as e:
        report["checks"]["rpc"]=f"error: {e}"; return report,2
    if relayer_url:
        relayer_report = check_relayer(relayer_url, state.get("account"), max_queued)
        report["relayer"] = relayer_report
        report["alerts"].extend(relayer_report["alerts"])
    return report,(1 if report["alerts"] else 0)

def notify(webhook: str, report: dict) -> None:
    payload = json.dumps({
        "text": "QuantumGuard final alert: " + "; ".join(report.get("alerts", [])),
        "report": report,
    }).encode()
    req = urllib.request.Request(webhook, data=payload,
                                 headers={"content-type": "application/json"}, method="POST")
    try:
        urllib.request.urlopen(req, timeout=10).read()
    except Exception as exc:
        print(f"webhook failed: {exc}", file=sys.stderr)


def build_parser() -> argparse.ArgumentParser:
    ap=argparse.ArgumentParser()
    ap.add_argument("--state", default=os.environ.get("QG_FINAL_STATE", str(ROOT/"final_state.json")))
    ap.add_argument("--min-balance", type=float, default=0.5)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--webhook", default=os.environ.get("QMS_ALERT_WEBHOOK", ""))
    ap.add_argument("--relayer-url", default=os.environ.get("QG_RELAYER_URL", ""))
    ap.add_argument("--max-queued", type=int, default=100)
    return ap


def main():
    args=build_parser().parse_args()
    rep,code=check(args.state,args.min_balance,args.relayer_url or None,args.max_queued)
    if args.json: print(json.dumps(rep,indent=2))
    else:
        label = {0: "OK", 1: "ALERT", 2: "ERROR"}[code]
        print(f"[{label}] account={rep.get('account')} nonce={rep.get('nonce')} leaf={rep.get('leaf_index')} block={rep.get('block')}")
        for a in rep["alerts"]: print("  alert:",a)
    if code != 0 and args.webhook:
        notify(args.webhook, rep)
    return code
if __name__=="__main__": sys.exit(main())
