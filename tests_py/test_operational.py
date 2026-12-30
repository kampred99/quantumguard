import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import backup_offline
import fund_gas
import indexer
import monitor_final
import relayer
import restore_drill


def final_state():
    return {
        "account": "0x998CD3e6540bd9EdF2eaD2216B25203d1E15017f",
        "root": "0x" + "11" * 32,
        "next_root": "0x" + "22" * 32,
        "leaf_index": 2,
        "nonce": 18,
        "admin": "0x5c567443D6C63Db7403Ee023070312b0ff1A5561",
        "current_keys": [{"pub": "aa"}],
        "next_keys": [{"pub": "bb"}],
    }


class BackupAndRestoreTests(unittest.TestCase):
    def test_backup_rotates_and_verifies(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            src = tmp / "final_state.json"
            src.write_text(json.dumps(final_state()))
            out = tmp / "backups"
            paths = []
            for ts in (1000, 2000, 3000):
                dest, removed = backup_offline.backup(src, out, password="pw", keep=2, now=ts)
                paths.append(dest)
                self.assertEqual(removed, [paths[-3]] if len(paths) > 2 else [])
            files = sorted(p.name for p in out.glob("final_state-*.json"))
            self.assertEqual(len(files), 2)
            self.assertNotIn(paths[0].name, files)
            self.assertEqual(oct(paths[-1].stat().st_mode & 0o777), "0o600")
            self.assertNotIn("11" * 32, paths[-1].read_text())

    def test_restore_drill_matches_state_and_detects_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            src = tmp / "final_state.json"
            src.write_text(json.dumps(final_state()))
            bak, _ = backup_offline.backup(src, tmp / "b", password="pw", keep=2, now=1000)
            result = restore_drill.restore_drill(bak, password="pw", expected_state_path=src)
            self.assertTrue(result["matches_state"])
            self.assertEqual(result["summary"]["nonce"], 18)
            other = tmp / "other.json"
            changed = final_state(); changed["nonce"] = 19
            other.write_text(json.dumps(changed))
            result2 = restore_drill.restore_drill(bak, password="pw", expected_state_path=other)
            self.assertFalse(result2["matches_state"])


class MonitorWebhookTests(unittest.TestCase):
    def test_notify_posts_alert_payload(self):
        received = {}
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                received["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                self.send_response(200); self.end_headers()
            def log_message(self, *args):
                return
        srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        t = threading.Thread(target=srv.serve_forever, daemon=True); t.start()
        try:
            monitor_final.notify(f"http://127.0.0.1:{srv.server_address[1]}/hook",
                                 {"alerts": ["nonce mismatch"], "account": "0xabc"})
            time.sleep(0.05)
        finally:
            srv.shutdown(); srv.server_close()
        self.assertIn("nonce mismatch", received["body"]["text"])
        self.assertEqual(received["body"]["report"]["account"], "0xabc")


class RelayerMonitorTests(unittest.TestCase):
    def _server(self, body):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                data = json.dumps(body).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            def log_message(self, *args):
                return
        srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        self.addCleanup(lambda: (srv.shutdown(), srv.server_close()))
        return f"http://127.0.0.1:{srv.server_address[1]}"

    def test_healthy_relayer_has_no_alerts(self):
        url = self._server({"ok": True, "account": "0xABC", "jobs": {"queued": 2, "failed": 0, "sent": 7}})
        out = monitor_final.check_relayer(url, "0xabc", max_queued=10)
        self.assertEqual(out["alerts"], [])
        self.assertEqual(out["health"]["jobs"]["sent"], 7)

    def test_relayer_failed_jobs_and_queue_alert(self):
        url = self._server({"ok": True, "account": "0xABC", "jobs": {"queued": 25, "failed": 2}})
        out = monitor_final.check_relayer(url, "0xabc", max_queued=10)
        joined = " | ".join(out["alerts"])
        self.assertIn("2 failed", joined)
        self.assertIn("25 queued", joined)

    def test_relayer_unreachable_alerts(self):
        out = monitor_final.check_relayer("http://127.0.0.1:9", "0xabc", timeout=0.5)
        self.assertTrue(out["alerts"])
        self.assertIn("relayer health", out["alerts"][0])


class TargetResolutionTests(unittest.TestCase):
    def test_fund_gas_uses_final_admin_and_v2_deployer(self):
        old = os.environ.pop("QG_RELAYER_ADDRESS", None)
        try:
            with tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                final = tmp / "final_state.json"; final.write_text(json.dumps(final_state()))
                self.assertEqual(fund_gas.resolve_target(None, final),
                                 "0x5c567443D6C63Db7403Ee023070312b0ff1A5561")
                v2 = tmp / "account_state.json"
                v2.write_text(json.dumps({"account": "0x0000000000000000000000000000000000000001",
                                          "deployer": "0x82a1379cE01fa8f6876C42cC046141C08a7F6C8B"}))
                self.assertEqual(fund_gas.resolve_target(None, v2),
                                 "0x82a1379cE01fa8f6876C42cC046141C08a7F6C8B")
                self.assertEqual(fund_gas.resolve_target("0x000000000000000000000000000000000000dEaD", final),
                                 "0x000000000000000000000000000000000000dEaD")
        finally:
            if old is not None:
                os.environ["QG_RELAYER_ADDRESS"] = old

    def test_indexer_state_env_and_path(self):
        old = os.environ.get("QG_FINAL_STATE")
        try:
            with tempfile.TemporaryDirectory() as td:
                p = Path(td) / "final_state.json"; p.write_text(json.dumps(final_state()))
                os.environ["QG_FINAL_STATE"] = str(p)
                self.assertEqual(indexer.default_state_path(), p)
                self.assertEqual(indexer.account_from_state(), final_state()["account"])
                self.assertEqual(indexer.account_from_state(p), final_state()["account"])
        finally:
            if old is None: os.environ.pop("QG_FINAL_STATE", None)
            else: os.environ["QG_FINAL_STATE"] = old


class RelayerRetryTests(unittest.TestCase):
    def test_queue_migrates_legacy_schema(self):
        with tempfile.TemporaryDirectory() as td:
            path = str(Path(td) / "q.sqlite")
            c = sqlite3.connect(path)
            c.execute("CREATE TABLE jobs (id INTEGER PRIMARY KEY AUTOINCREMENT, payload TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'queued', hash TEXT, error TEXT, created_at REAL, updated_at REAL)")
            c.commit(); c.close()
            q = relayer.JobQueue(path)
            jid = q.enqueue({"nonce": 1})
            job = q.next_queued()
            self.assertEqual(job["id"], jid)
            self.assertEqual(job["attempts"], 0)
            self.assertEqual(job["next_at"], 0)

    def test_transient_fault_requeues_then_sends(self):
        class Flaky:
            def __init__(self):
                self.topups = 0
            def maybe_topup(self):
                self.topups += 1
                if self.topups == 1:
                    raise TimeoutError("rpc timeout")
            def relay(self, payload):
                return {"hash": "0xabc"}
        with tempfile.TemporaryDirectory() as td:
            q = relayer.JobQueue(str(Path(td) / "q.sqlite"))
            jid = q.enqueue({"nonce": 1})
            fake = Flaky()
            job = q.next_queued()
            self.assertEqual(relayer.process_job(fake, q, job, max_attempts=3, retry_delay=5), "queued")
            row = q.get(jid)
            self.assertEqual(row["attempts"], 1)
            self.assertIsNone(q.next_queued())
            next_job = q.next_queued(now=row["next_at"] + 0.01)
            self.assertEqual(next_job["id"], jid)
            self.assertEqual(relayer.process_job(fake, q, next_job, max_attempts=3, retry_delay=5), "sent")
            self.assertEqual(q.stats().get("sent"), 1)

    def test_repeated_fault_fails_after_max_attempts(self):
        class Broken:
            def maybe_topup(self): return 0
            def relay(self, payload): raise RuntimeError("rpc down")
        with tempfile.TemporaryDirectory() as td:
            q = relayer.JobQueue(str(Path(td) / "q.sqlite"))
            jid = q.enqueue({"nonce": 1})
            self.assertEqual(relayer.process_job(Broken(), q, q.next_queued(), max_attempts=2, retry_delay=0), "queued")
            row = q.get(jid)
            self.assertEqual(relayer.process_job(Broken(), q, q.next_queued(now=row["next_at"]), max_attempts=2, retry_delay=0), "failed")
            self.assertEqual(q.stats().get("failed"), 1)

    def test_default_account_prefers_final_state(self):
        old = os.environ.get("QG_FINAL_STATE")
        try:
            with tempfile.TemporaryDirectory() as td:
                p = Path(td) / "final_state.json"
                p.write_text(json.dumps(final_state()))
                os.environ["QG_FINAL_STATE"] = str(p)
                self.assertEqual(relayer.default_account_path("final"), p)
                self.assertEqual(relayer.default_account("final"), final_state()["account"])
        finally:
            if old is None:
                os.environ.pop("QG_FINAL_STATE", None)
            else:
                os.environ["QG_FINAL_STATE"] = old

    def test_validation_error_fails_without_retry(self):
        class Reject:
            def maybe_topup(self): return 0
            def relay(self, payload): raise ValueError("simulation reverted")
        with tempfile.TemporaryDirectory() as td:
            q = relayer.JobQueue(str(Path(td) / "q.sqlite"))
            jid = q.enqueue({"nonce": 1})
            self.assertEqual(relayer.process_job(Reject(), q, q.next_queued()), "failed")
            self.assertEqual(q.get(jid)["attempts"], 0)


if __name__ == "__main__":
    unittest.main()
