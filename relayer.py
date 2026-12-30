#!/usr/bin/env python3
"""Minimal relay service for pre-signed WOTS execute requests.

The account's execute() is permissionless: anyone who holds a valid WOTS
signature can submit it. This service pays gas from a relayer key and exposes a
small HTTP API for clients that do not hold QMS.

    POST /relay   {"target","value","data","nonce","signature","publicKey","newNextHash"}
    GET  /health

Security controls:
  - binds to 127.0.0.1 by default
  - optional API key (RELAYER_API_KEY or --api-key)
  - strict payload shape and 1088-byte signature/public key checks
  - eth_call simulation before spending gas
  - only targets the configured PQAccount
  - per-IP rate limit and body size cap
  - never sees or stores the owner's WOTS secret
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from eth_account import Account
from web3 import Web3

import qg
from qg import CHAIN_ID, ABI

HEX_RE = re.compile(r"^[0-9a-fA-F]*$")
MAX_BODY = 32_768
GAS_LIMIT = 2_500_000


def _hex_bytes(value: str, name: str, length: int | None = None) -> bytes:
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a hex string")
    clean = value[2:] if value.startswith(("0x", "0X")) else value
    if len(clean) % 2 or not HEX_RE.match(clean):
        raise ValueError(f"{name} is not valid hex")
    raw = bytes.fromhex(clean)
    if length is not None and len(raw) != length:
        raise ValueError(f"{name} must be {length} bytes")
    return raw


def validate_request(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("body must be a JSON object")
    target = payload.get("target")
    if not isinstance(target, str) or not re.fullmatch(r"0x[0-9a-fA-F]{40}", target):
        raise ValueError("target must be a 20-byte address")
    try:
        value = int(payload.get("value", 0))
        nonce = int(payload.get("nonce", -1))
    except Exception as exc:
        raise ValueError("value and nonce must be integers") from exc
    if value < 0 or nonce < 0:
        raise ValueError("value and nonce must be non-negative")
    signature = _hex_bytes(payload.get("signature", ""), "signature", 1088)
    public_key = _hex_bytes(payload.get("publicKey", ""), "publicKey", 1088)
    new_next = _hex_bytes(payload.get("newNextHash", ""), "newNextHash", 32)
    data_hex = payload.get("data", "0x")
    data = _hex_bytes(data_hex, "data") if data_hex not in ("0x", "0X", "") else b""
    return {
        "target": Web3.to_checksum_address(target),
        "value": value,
        "data": data,
        "nonce": nonce,
        "signature": signature,
        "public_key": public_key,
        "new_next": new_next,
    }


class Relayer:
    def __init__(self, account: str, key: str, proxy: str | None = None,
                 private_rpc: str | None = None, topup_key: str | None = None,
                 topup_min: float = 0.5, topup_amount: float = 1.0, mode: str = "v2"):
        self.mode = mode
        self.account = Web3.to_checksum_address(account)
        self.w3 = qg.w3conn(proxy)
        self.acct = Account.from_key(key)
        self.private_rpc = private_rpc
        self.topup_key = topup_key
        self.topup_min = topup_min
        self.topup_amount = topup_amount
        if mode == "final":
            import qg_final
            _, abi = qg_final.compile_final()
            self.contract = self.w3.eth.contract(address=self.account, abi=abi)
        else:
            self.contract = self.w3.eth.contract(address=self.account, abi=ABI)

    def maybe_topup(self) -> float:
        if not self.topup_key:
            return 0.0
        bal = self.w3.eth.get_balance(self.acct.address) / 1e18
        amount = plan_topup(bal, self.topup_min, self.topup_amount)
        if amount <= 0:
            return 0.0
        src = Account.from_key(self.topup_key)
        tx = {"from": src.address, "to": self.acct.address,
              "value": self.w3.to_wei(amount, "ether"), "nonce": self.w3.eth.get_transaction_count(src.address),
              "chainId": CHAIN_ID, "gas": 21000}
        qg.send(self.w3, tx, self.topup_key)
        return amount

    def _broadcast(self, raw_hex: str) -> str:
        if self.private_rpc:
            if not raw_hex.startswith('0x'):
                raw_hex = '0x' + raw_hex
            payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "eth_sendRawTransaction", "params": [raw_hex]}).encode()
            req = urllib.request.Request(self.private_rpc, data=payload, headers={"content-type": "application/json"})
            body = json.loads(urllib.request.urlopen(req, timeout=30).read())
            if body.get("error"):
                raise RuntimeError(body["error"].get("message", "private rpc error"))
            return body["result"]
        return self.w3.eth.send_raw_transaction(raw_hex).hex()

    def relay(self, payload: dict) -> dict:
        if self.mode == "final":
            req = validate_final_request(payload)
            proof = [p.to_bytes(32, "big") for p in req["proof"]]
            tx = self.contract.functions.execute(
                req["target"], req["value"], req["data"], req["nonce"], req["deadline"], req["idx"],
                req["signature"], req["public_key"], proof, req["new_next"],
            ).build_transaction({
                "from": self.acct.address,
                "nonce": self.w3.eth.get_transaction_count(self.acct.address),
                "chainId": CHAIN_ID, "value": 0, "gas": GAS_LIMIT,
            })
        else:
            req = validate_request(payload)
            tx = self.contract.functions.execute(
                req["target"], req["value"], req["data"], req["nonce"],
                req["signature"], req["public_key"], req["new_next"],
            ).build_transaction({
                "from": self.acct.address,
                "nonce": self.w3.eth.get_transaction_count(self.acct.address),
                "chainId": CHAIN_ID,
                "value": 0,
                "gas": GAS_LIMIT,
            })
        try:
            self.w3.eth.call({
                "from": self.acct.address, "to": self.account,
                "data": tx["data"], "value": 0, "gas": GAS_LIMIT,
            }, block_identifier="latest")
        except Exception as exc:
            raise ValueError(f"simulation reverted: {exc}") from exc
        tx.setdefault("nonce", self.w3.eth.get_transaction_count(self.acct.address, "pending"))
        base = self.w3.eth.get_block("latest").get("baseFeePerGas") or 0
        tx.setdefault("maxPriorityFeePerGas", self.w3.to_wei(2, "gwei"))
        tx.setdefault("maxFeePerGas", base * 2 + self.w3.to_wei(2, "gwei"))
        signed = Account.sign_transaction(tx, self.acct.key.hex())
        txh = self._broadcast(signed.raw_transaction.hex())
        rcpt = self.w3.eth.wait_for_transaction_receipt(txh, timeout=180)
        return {"hash": txh, "status": rcpt.status, "block": rcpt.blockNumber, "gasUsed": rcpt.gasUsed}


def validate_final_request(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("body must be a JSON object")
    target = payload.get("target")
    if not isinstance(target, str) or not re.fullmatch(r"0x[0-9a-fA-F]{40}", target):
        raise ValueError("target must be a 20-byte address")
    try:
        value = int(payload.get("value", 0)); nonce = int(payload.get("nonce", -1))
        deadline = int(payload.get("deadline", 0)); idx = int(payload.get("idx", -1))
    except Exception as exc:
        raise ValueError("value, nonce, deadline and idx must be integers") from exc
    if min(value, nonce, deadline, idx) < 0:
        raise ValueError("numeric fields must be non-negative")
    sig = _hex_bytes(payload.get("signature", ""), "signature", 2144)
    pub = _hex_bytes(payload.get("publicKey", ""), "publicKey", 2144)
    nn = _hex_bytes(payload.get("newNextRoot", ""), "newNextRoot", 32)
    proof_raw = payload.get("proof")
    if not isinstance(proof_raw, list) or not (1 <= len(proof_raw) <= 8):
        raise ValueError("proof must be a list of 1..8 bytes32")
    proof = [int.from_bytes(_hex_bytes(x, "proof", 32), "big") for x in proof_raw]
    data_hex = payload.get("data", "0x")
    data = _hex_bytes(data_hex, "data") if data_hex not in ("0x", "0X", "") else b""
    return {"target": Web3.to_checksum_address(target), "value": value, "data": data,
            "nonce": nonce, "deadline": deadline, "idx": idx, "signature": sig,
            "public_key": pub, "proof": proof, "new_next": nn}


class JobQueue:
    """Durable job queue backed by SQLite."""
    def __init__(self, path: str):
        self.path = path
        self._init()

    def _connect(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _init(self):
        with self._connect() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                payload TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'queued',
                hash TEXT, error TEXT, created_at REAL, updated_at REAL,
                attempts INTEGER NOT NULL DEFAULT 0, next_at REAL NOT NULL DEFAULT 0)""")
            cols = {r[1] for r in c.execute("PRAGMA table_info(jobs)")}
            if "attempts" not in cols:
                c.execute("ALTER TABLE jobs ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0")
            if "next_at" not in cols:
                c.execute("ALTER TABLE jobs ADD COLUMN next_at REAL NOT NULL DEFAULT 0")

    def enqueue(self, payload: dict) -> int:
        now = time.time()
        with self._connect() as c:
            cur = c.execute(
                "INSERT INTO jobs(payload,status,created_at,updated_at,attempts,next_at) VALUES(?,?,?,?,0,0)",
                (json.dumps(payload), 'queued', now, now))
            return int(cur.lastrowid)

    def next_queued(self, now: float | None = None):
        now = time.time() if now is None else now
        with self._connect() as c:
            row = c.execute(
                "SELECT * FROM jobs WHERE status='queued' AND next_at<=? ORDER BY id LIMIT 1",
                (now,)).fetchone()
            return dict(row) if row else None

    def update(self, job_id: int, status: str, tx_hash: str | None = None, error: str | None = None):
        with self._connect() as c:
            c.execute("UPDATE jobs SET status=?, hash=?, error=?, updated_at=? WHERE id=?",
                      (status, tx_hash, error, time.time(), job_id))

    def retry_or_fail(self, job_id: int, error: str, max_attempts: int = 3,
                      base_delay: float = 1.0, now: float | None = None) -> str:
        now = time.time() if now is None else now
        with self._connect() as c:
            row = c.execute("SELECT attempts FROM jobs WHERE id=?", (job_id,)).fetchone()
            if not row:
                return "missing"
            attempts = int(row["attempts"] or 0) + 1
            if attempts >= max_attempts:
                c.execute(
                    "UPDATE jobs SET status='failed', error=?, attempts=?, next_at=0, updated_at=? WHERE id=?",
                    (error, attempts, now, job_id))
                return "failed"
            next_at = now + base_delay * (2 ** (attempts - 1))
            c.execute(
                "UPDATE jobs SET status='queued', error=?, attempts=?, next_at=?, updated_at=? WHERE id=?",
                (error, attempts, next_at, now, job_id))
            return "queued"

    def stats(self) -> dict:
        with self._connect() as c:
            rows = c.execute("SELECT status, COUNT(*) AS n FROM jobs GROUP BY status").fetchall()
        out = {"total": 0}
        for row in rows:
            out[row["status"]] = row["n"]
            out["total"] += row["n"]
        return out

    def get(self, job_id: int):
        with self._connect() as c:
            row = c.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            return dict(row) if row else None


def default_account_path(mode: str = "v2") -> Path:
    if mode == "final":
        env = os.environ.get("QG_FINAL_STATE")
        return Path(env) if env else Path(__file__).parent / "final_state.json"
    return Path(__file__).parent / "account_state.json"


def default_account(mode: str = "v2") -> str:
    import keystore
    state, _ = keystore.load_state(default_account_path(mode))
    return state["account"]


def plan_topup(balance: float, minimum: float, amount: float) -> float:
    return amount if balance < minimum and amount > 0 else 0.0


class RateLimiter:
    def __init__(self, max_per_minute: int = 10):
        self.max = max_per_minute
        self.hits: dict[str, list[float]] = {}
        self.lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.time()
        with self.lock:
            recent = [t for t in self.hits.get(key, []) if now - t < 60]
            if len(recent) >= self.max:
                self.hits[key] = recent
                return False
            recent.append(now)
            self.hits[key] = recent
            return True


class RelayerHTTPServer(ThreadingHTTPServer):
    request_queue_size = 128
    daemon_threads = True
    allow_reuse_address = True


def make_handler(relayer: Relayer, api_key: str | None, limiter: RateLimiter, queue: JobQueue | None = None):
    class Handler(BaseHTTPRequestHandler):
        def _json(self, status: int, body: dict) -> None:
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, fmt, *args):
            return

        def do_GET(self):
            if self.path == "/health":
                body = {"ok": True, "account": relayer.account, "chainId": CHAIN_ID,
                        "queue": bool(queue)}
                if queue is not None:
                    body["jobs"] = queue.stats()
                self._json(200, body)
            elif self.path.startswith("/job/") and queue is not None:
                try:
                    job = queue.get(int(self.path.rsplit("/", 1)[1]))
                except Exception:
                    job = None
                if job:
                    self._json(200, job)
                else:
                    self._json(404, {"error": "no such job"})
            else:
                self._json(404, {"error": "not found"})

        def do_POST(self):
            if self.path != "/relay":
                self._json(404, {"error": "not found"})
                return
            if api_key and self.headers.get("X-API-Key") != api_key:
                self._json(401, {"error": "bad api key"})
                return
            if not limiter.allow(self.client_address[0]):
                self._json(429, {"error": "rate limit"})
                return
            if int(self.headers.get("Content-Length") or 0) > MAX_BODY:
                self._json(413, {"error": "body too large"})
                return
            try:
                payload = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
                if relayer.mode == "final":
                    validate_final_request(payload)
                else:
                    validate_request(payload)
                if queue is not None:
                    job_id = queue.enqueue(payload)
                    self._json(202, {"job": job_id, "status": "queued"})
                    return
                result = relayer.relay(payload)
            except ValueError as exc:
                self._json(400, {"error": str(exc)})
                return
            except Exception as exc:
                self._json(502, {"error": f"relay failed: {exc}"})
                return
            self._json(200, result)

    return Handler


def process_job(relayer: Relayer, queue: JobQueue, job: dict, max_attempts: int = 3,
                retry_delay: float = 1.0) -> str:
    try:
        relayer.maybe_topup()
        res = relayer.relay(json.loads(job["payload"]))
        queue.update(job["id"], "sent", tx_hash=res.get("hash"))
        return "sent"
    except ValueError as exc:
        queue.update(job["id"], "failed", error=str(exc)[:300])
        return "failed"
    except Exception as exc:
        return queue.retry_or_fail(job["id"], str(exc)[:300],
                                   max_attempts=max_attempts, base_delay=retry_delay)


def worker_loop(relayer: Relayer, queue: JobQueue, stop_event=None, poll: float = 1.0,
                max_attempts: int = 3, retry_delay: float = 1.0) -> None:
    while not (stop_event and stop_event.is_set()):
        job = queue.next_queued()
        if not job:
            if stop_event:
                stop_event.wait(poll)
            else:
                time.sleep(poll)
            continue
        process_job(relayer, queue, job, max_attempts=max_attempts, retry_delay=retry_delay)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--account", default=None)
    ap.add_argument("--keyfile", default="deployer.key")
    ap.add_argument("--proxy", default=None)
    ap.add_argument("--api-key", default=os.environ.get("RELAYER_API_KEY", ""))
    ap.add_argument("--rate", type=int, default=10)
    ap.add_argument("--private-rpc", default=os.environ.get("RELAYER_PRIVATE_RPC", ""))
    ap.add_argument("--queue", default=os.environ.get("RELAYER_QUEUE", "relayer_queue.sqlite"))
    ap.add_argument("--topup-keyfile", default=os.environ.get("RELAYER_TOPUP_KEYFILE", ""))
    ap.add_argument("--topup-min", type=float, default=0.5)
    ap.add_argument("--topup-amount", type=float, default=1.0)
    ap.add_argument("--mode", choices=["v2", "final"], default="v2")
    ap.add_argument("--max-attempts", type=int, default=3)
    ap.add_argument("--retry-delay", type=float, default=2.0)
    args = ap.parse_args()
    account = args.account
    if not account:
        account = default_account(args.mode)
    topup_key = None
    if args.topup_keyfile:
        topup_key = qg._load_key(args.topup_keyfile)
    relayer = Relayer(account, qg._load_key(args.keyfile), args.proxy,
                      private_rpc=args.private_rpc or None, topup_key=topup_key,
                      topup_min=args.topup_min, topup_amount=args.topup_amount, mode=args.mode)
    queue = JobQueue(args.queue)
    stop_event = threading.Event()
    threading.Thread(
        target=worker_loop,
        args=(relayer, queue, stop_event),
        kwargs={"max_attempts": args.max_attempts, "retry_delay": args.retry_delay},
        daemon=True,
    ).start()
    server = RelayerHTTPServer((args.host, args.port), make_handler(relayer, args.api_key or None, RateLimiter(args.rate), queue))
    print(f"relayer for {relayer.account} on http://{args.host}:{args.port} (gas wallet {relayer.acct.address}, queue {args.queue})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
