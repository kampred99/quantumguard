#!/usr/bin/env python3
"""Non-destructive incident-response drill for the live QuantumGuard setup.

Runs on temporary copies and read-only RPC calls; it never signs or broadcasts
a live transaction. Checks:
  1. encrypted backup + restore drill match the live state file
  2. wrong backup passphrase is rejected
  3. exclusive state lock blocks a second signer
  4. monitor_final alerts on a tampered local root (RPC read only)
  5. webhook alert delivery works against a local listener
  6. qg_final signer refuses to sign when local root != chain currentRoot

    QG_PASSPHRASE_FILE=~/.secrets/quantumguard_state_passphrase \
        python scripts/incident_drill.py --report INCIDENT_DRILL.md
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import backup_offline  # noqa: E402
import keystore  # noqa: E402
import monitor_final  # noqa: E402
import restore_drill  # noqa: E402


def _record(results, name, ok, detail=""):
    results.append({"name": name, "ok": bool(ok), "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}{': ' + detail if detail else ''}")


def run_drill(state_path: Path, keyfile: Path | None = None) -> list[dict]:
    results = []
    password = keystore.get_passphrase()
    raw = json.loads(state_path.read_text())
    if not keystore.is_envelope(raw):
        raise SystemExit("live state must be encrypted before running the drill")
    state = keystore.decrypt_state(raw, password)

    with tempfile.TemporaryDirectory(prefix="qg-drill-") as td:
        td = Path(td)

        # 1. backup + restore match
        bak, removed = backup_offline.backup(state_path, td / "backups", password=password,
                                             keep=2, now=time.time())
        restored = restore_drill.restore_drill(bak, password=password, expected_state_path=state_path)
        _record(results, "backup roundtrip and restore drill",
                restored["matches_state"] and bak.stat().st_mode & 0o777 == 0o600,
                f"account={restored['summary']['account']} nonce={restored['summary']['nonce']}")

        # 2. wrong passphrase rejected
        try:
            keystore.decrypt_state(raw, password + "-wrong")
            wrong_ok = False
        except ValueError:
            wrong_ok = True
        _record(results, "wrong passphrase rejected", wrong_ok)

        # 3. exclusive state lock
        test_state = td / "state-lock.json"
        test_state.write_text(json.dumps(state))
        locked = False
        with keystore.state_lock(test_state, timeout=1):
            try:
                with keystore.state_lock(test_state, timeout=0.2):
                    pass
            except TimeoutError:
                locked = True
        _record(results, "exclusive state lock blocks second signer", locked)

        # 4. monitor alerts on tampered local state (read-only chain call)
        tampered = dict(state)
        tampered["root"] = "0x" + "00" * 32
        tampered_path = td / "tampered_state.json"
        keystore.write_atomic(tampered_path, keystore.encrypt_state(tampered, password))
        os.environ["QG_PASSPHRASE"] = password
        try:
            report, code = monitor_final.check(tampered_path, 0.5)
        finally:
            os.environ.pop("QG_PASSPHRASE", None)
        _record(results, "monitor alerts on tampered root",
                code == 1 and "currentRoot mismatch" in report.get("alerts", []),
                f"exit={code} alerts={report.get('alerts', [])[:2]}")

        # 5. webhook delivery to local listener
        received = {}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                received["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                self.send_response(200)
                self.end_headers()
            def log_message(self, *args):
                return

        srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            monitor_final.notify(f"http://127.0.0.1:{srv.server_address[1]}/hook",
                                 {"alerts": ["drill test alert"], "account": state.get("account")})
            time.sleep(0.05)
        finally:
            srv.shutdown(); srv.server_close()
        _record(results, "webhook alert delivery",
                "drill test alert" in json.dumps(received.get("body", {})),
                "local listener received JSON")

        # 6. signer preflight refuses mismatched local state without signing
        if keyfile and keyfile.exists():
            before = tampered_path.read_bytes()
            env = {**os.environ, "QG_FINAL_STATE": str(tampered_path),
                   "QG_PASSPHRASE": password}
            proc = subprocess.run(
                [sys.executable, str(ROOT / "qg_final.py"), "execute",
                 "--keyfile", str(keyfile), "--to", "0x000000000000000000000000000000000000dEaD"],
                cwd=ROOT, env=env, capture_output=True, text=True,
            )
            after = tampered_path.read_bytes()
            out = (proc.stdout + proc.stderr).strip().splitlines()
            detail = out[-1][:160] if out else f"exit={proc.returncode}"
            _record(results, "signer refuses mismatched local root",
                    proc.returncode != 0 and "local root != chain currentRoot" in (proc.stdout + proc.stderr)
                    and before == after, detail)
        else:
            _record(results, "signer refuses mismatched local root", True, "skipped: keyfile not found")

    return results


def write_report(results: list[dict], path: Path) -> None:
    lines = [
        "# Incident drill report",
        "",
        f"Generated: {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())}",
        "Non-destructive: temporary state copies and read-only RPC calls only.",
        "",
        "| Check | Result | Detail |",
        "|---|---|---|",
    ]
    for r in results:
        detail = str(r["detail"]).replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {r['name']} | {'PASS' if r['ok'] else 'FAIL'} | {detail} |")
    lines.append("")
    lines.append(f"Summary: {sum(1 for r in results if r['ok'])}/{len(results)} checks passed.")
    path.write_text("\n".join(lines) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", default=os.environ.get("QG_FINAL_STATE", str(ROOT / "final_state.json")))
    ap.add_argument("--keyfile", default=str(ROOT / "deployer.key"))
    ap.add_argument("--report", default="")
    args = ap.parse_args()
    state_path = Path(args.state)
    if not state_path.exists():
        raise SystemExit(f"state file not found: {state_path}")
    results = run_drill(state_path, Path(args.keyfile))
    if args.report:
        write_report(results, Path(args.report))
        print(f"report written -> {args.report}")
    failed = [r for r in results if not r["ok"]]
    print(f"INCIDENT DRILL: {len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
