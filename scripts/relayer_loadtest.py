#!/usr/bin/env python3
"""HTTP + queue load test for relayer.py with fault injection.

Starts a local relayer server backed by a fake relayer (no chain, no keys),
posts valid-looking payloads concurrently, restarts the queue halfway through,
and injects transient top-up/relay faults to exercise retry logic.

    python scripts/relayer_loadtest.py --jobs 200 --workers 20
    python scripts/relayer_loadtest.py --jobs 100 --fault-topup 2 --fault-relay 2
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import tempfile
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import relayer  # noqa: E402


def payload(nonce: int) -> dict:
    return {
        "target": "0x000000000000000000000000000000000000dEaD",
        "value": 0, "data": "0x", "nonce": nonce,
        "signature": "00" * 1088, "publicKey": "11" * 1088, "newNextHash": "22" * 32,
    }


class FakeRelayer:
    mode = "v2"
    account = "0x000000000000000000000000000000000000dEaD"

    def __init__(self, fault_topup: int = 0, fault_relay: int = 0):
        self.fault_topup = fault_topup
        self.fault_relay = fault_relay
        self.calls = 0
        self.lock = threading.Lock()

    def maybe_topup(self):
        with self.lock:
            if self.fault_topup > 0:
                self.fault_topup -= 1
                raise TimeoutError("injected topup RPC timeout")
        return 0.0

    def relay(self, data: dict):
        with self.lock:
            if self.fault_relay > 0:
                self.fault_relay -= 1
                raise RuntimeError("injected relay RPC timeout")
            self.calls += 1
            n = self.calls
        return {"hash": "0x" + f"{n:064x}", "status": 1, "block": 1, "gasUsed": 1}


def start_server(queue_path: str, fake: FakeRelayer, rate: int, start_worker: bool):
    queue = relayer.JobQueue(queue_path)
    handler = relayer.make_handler(fake, None, relayer.RateLimiter(rate), queue)
    server = relayer.RelayerHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    stop = threading.Event()
    worker = None
    if start_worker:
        worker = threading.Thread(
            target=relayer.worker_loop,
            args=(fake, queue, stop),
            kwargs={"poll": 0.02, "max_attempts": 6, "retry_delay": 0.05},
            daemon=True,
        )
        worker.start()
    return server, queue, port, stop, worker


def post_one(port: int, body: dict) -> tuple[int, float]:
    raw = json.dumps(body).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{port}/relay", data=raw,
                                 headers={"content-type": "application/json"}, method="POST")
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=15) as res:
            res.read()
            return res.status, time.perf_counter() - t0
    except urllib.error.HTTPError as exc:
        exc.read()
        return exc.code, time.perf_counter() - t0
    except Exception:
        return 0, time.perf_counter() - t0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=200)
    ap.add_argument("--workers", type=int, default=20)
    ap.add_argument("--rate", type=int, default=100000)
    ap.add_argument("--fault-topup", type=int, default=1)
    ap.add_argument("--fault-relay", type=int, default=1)
    ap.add_argument("--timeout", type=float, default=30.0)
    args = ap.parse_args()

    with tempfile.TemporaryDirectory(prefix="qg-relayer-load-") as td:
        qpath = str(Path(td) / "queue.sqlite")
        fake = FakeRelayer(args.fault_topup, args.fault_relay)
        server1, q1, port1, _, _ = start_server(qpath, fake, args.rate, start_worker=False)

        first = args.jobs // 2
        statuses: list[int] = []
        latencies: list[float] = []
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futs = [pool.submit(post_one, port1, payload(i)) for i in range(first)]
            for f in as_completed(futs):
                status, dt = f.result()
                statuses.append(status)
                latencies.append(dt)
        server1.shutdown()
        server1.server_close()
        persisted = q1.stats().get("queued", 0)

        # Simulate process restart on the same SQLite queue and drain in background.
        server2, q2, port2, stop, worker = start_server(qpath, fake, args.rate, start_worker=True)
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futs = [pool.submit(post_one, port2, payload(i)) for i in range(first, args.jobs)]
            for f in as_completed(futs):
                status, dt = f.result()
                statuses.append(status)
                latencies.append(dt)

        deadline = time.monotonic() + args.timeout
        while time.monotonic() < deadline:
            s = q2.stats()
            if s.get("queued", 0) == 0 and s.get("total", 0) >= args.jobs:
                break
            time.sleep(0.05)
        stats = q2.stats()
        stop.set()
        if worker:
            worker.join(timeout=2)
        server2.shutdown()
        server2.server_close()

        bad_http = [s for s in statuses if s != 202]
        latencies.sort()
        p95 = latencies[int(len(latencies) * 0.95) - 1] if latencies else 0.0
        print(f"requests      : {len(statuses)} (HTTP 202: {statuses.count(202)}, other: {len(bad_http)})")
        print(f"persisted mid : {persisted} queued across restart")
        print(f"queue stats   : {stats}")
        print(f"fake relay ok : {fake.calls}")
        print(f"latency ms    : p50={statistics.median(latencies)*1000:.1f} p95={p95*1000:.1f}")
        ok = (not bad_http and persisted == first and stats.get("sent") == args.jobs
              and stats.get("failed", 0) == 0 and fake.calls == args.jobs)
        print("RESULT:", "PASS" if ok else "FAIL")
        return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
