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
import threading
import time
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
    def __init__(self, account: str, key: str, proxy: str | None = None):
        self.account = Web3.to_checksum_address(account)
        self.w3 = qg.w3conn(proxy)
        self.acct = Account.from_key(key)
        self.contract = self.w3.eth.contract(address=self.account, abi=ABI)

    def relay(self, payload: dict) -> dict:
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
        res = qg.send(self.w3, tx, self.acct.key.hex())
        return {"hash": res["hash"], "status": res["status"], "block": res["block"], "gasUsed": res["gasUsed"]}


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


def make_handler(relayer: Relayer, api_key: str | None, limiter: RateLimiter):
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
                self._json(200, {"ok": True, "account": relayer.account, "chainId": CHAIN_ID})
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
                result = relayer.relay(payload)
            except ValueError as exc:
                self._json(400, {"error": str(exc)})
                return
            except Exception as exc:
                self._json(502, {"error": f"relay failed: {exc}"})
                return
            self._json(200, result)

    return Handler


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--account", default=None)
    ap.add_argument("--keyfile", default="deployer.key")
    ap.add_argument("--proxy", default=None)
    ap.add_argument("--api-key", default=os.environ.get("RELAYER_API_KEY", ""))
    ap.add_argument("--rate", type=int, default=10)
    args = ap.parse_args()
    account = args.account
    if not account:
        import keystore
        state, _ = keystore.load_state(Path(__file__).parent / "account_state.json")
        account = state["account"]
    relayer = Relayer(account, qg._load_key(args.keyfile), args.proxy)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(relayer, args.api_key or None, RateLimiter(args.rate)))
    print(f"relayer for {relayer.account} on http://{args.host}:{args.port} (gas wallet {relayer.acct.address})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
