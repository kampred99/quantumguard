#!/usr/bin/env python3
"""End-to-end relayer test on a local Anvil chain (chain id 19480).

Deploys PQAccountFinal, starts relayer.py in --mode final with a SQLite queue,
signs four w=16 execute payloads (covering a full 4-leaf root rotation) and
posts them to POST /relay. Verifies jobs reach sent and on-chain state advances.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

ANVIL = shutil.which("anvil") or str(Path.home() / ".foundry/bin/anvil")
KEYS = [
    "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80",
    "0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d",
    "0x5de4111afa1a4b94908f83103eb1f1706367c2e68ca870fc3fb9a804cdab365a",
]
ADDRS = [
    "0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266",
    "0x70997970C51812dc3A010C7d01b50e0d17dc79C8",
    "0x3C44CdDdB6a900fa2b585dd299e03d12FA4293BC",
]


def rpc_call(rpc: str, method: str, params: list):
    req = urllib.request.Request(
        rpc,
        data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode(),
        headers={"content-type": "application/json"},
    )
    return json.loads(urllib.request.urlopen(req, timeout=10).read())["result"]


def http_json(url: str, body: dict | None = None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, headers={"content-type": "application/json"},
                                 method="GET" if body is None else "POST")
    try:
        with urllib.request.urlopen(req, timeout=15) as res:
            return res.status, json.loads(res.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def main() -> int:
    port = 8547
    rpc = f"http://127.0.0.1:{port}"
    os.environ["QMS_RPC"] = rpc
    os.environ.pop("QG_PASSPHRASE", None)
    os.environ.pop("QG_PASSPHRASE_FILE", None)

    anvil = subprocess.Popen([ANVIL, "--port", str(port), "--chain-id", "19480", "--silent"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    relayer_proc = None
    try:
        for _ in range(60):
            try:
                if rpc_call(rpc, "eth_chainId", []) == "0x4c18":
                    break
            except Exception:
                time.sleep(0.2)
        else:
            raise SystemExit("anvil did not start")

        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            state_path = td / "state.json"
            env = {**os.environ, "QMS_RPC": rpc, "QG_FINAL_STATE": str(state_path)}
            k0, k1 = td / "k0", td / "k1"
            k0.write_text(KEYS[0]); k1.write_text(KEYS[1])

            deploy = subprocess.run(
                [sys.executable, str(ROOT / "qg_final.py"), "deploy", "--keyfile", str(k0),
                 "--height", "2", "--guardian1", ADDRS[1], "--guardian2", ADDRS[2],
                 "--recovery-delay", "5"],
                cwd=ROOT, env=env, capture_output=True, text=True,
            )
            if deploy.returncode != 0:
                raise SystemExit(f"deploy failed: {deploy.stderr}")
            account = json.loads(deploy.stdout)["account"]
            state = json.loads(state_path.read_text())
            print("deploy:", account)

            import qg
            import qg_final
            from web3 import Web3
            _, abi = qg_final.compile_final()
            w3 = qg.w3conn(rpc)
            contract = w3.eth.contract(address=Web3.to_checksum_address(account), abi=abi)

            relay_port = free_port()
            relayer_proc = subprocess.Popen(
                [sys.executable, str(ROOT / "relayer.py"), "--mode", "final",
                 "--account", account, "--keyfile", str(k1),
                 "--host", "127.0.0.1", "--port", str(relay_port),
                 "--queue", str(td / "relayer.sqlite"),
                 "--max-attempts", "3", "--retry-delay", "0.2"],
                cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            )
            base = f"http://127.0.0.1:{relay_port}"
            for _ in range(80):
                try:
                    status, health = http_json(base + "/health")
                    if status == 200 and health.get("ok"):
                        break
                except Exception:
                    time.sleep(0.25)
            else:
                raise SystemExit("relayer did not start")

            # Invalid payload is rejected without queueing.
            bad_status, bad_body = http_json(base + "/relay", {"target": ADDRS[2], "signature": "00"})
            assert bad_status == 400 and "error" in bad_body, (bad_status, bad_body)

            leaves = [qg_final.leaf(k["public"]) for k in state["current_keys"]]
            zero_root = "0x" + "00" * 32
            for idx in range(4):
                nonce = contract.functions.nonce().call()
                if nonce != idx:
                    raise SystemExit(f"unexpected nonce {nonce}, expected {idx}")
                if contract.functions.leafIndex().call() != idx:
                    raise SystemExit("unexpected leaf index")
                deadline = int(time.time()) + 3600
                last = idx == 3
                new_next = qg_final.batch_roots(qg_final.new_batch(2)) if last else bytes(32)
                target = Web3.to_checksum_address(ADDRS[2])
                digest = bytes(contract.functions.actionDigest(
                    target, 0, b"", nonce, deadline, idx, new_next).call())
                key = state["current_keys"][idx]
                signature = qg.w16_sign(key, digest)
                proof = ["0x" + p.hex() for p in qg_final.merkle_proof(leaves, idx)]
                payload = {
                    "target": ADDRS[2], "value": 0, "data": "0x", "nonce": nonce,
                    "deadline": deadline, "idx": idx,
                    "signature": "0x" + signature.hex(),
                    "publicKey": "0x" + key["public"].removeprefix("0x"),
                    "proof": proof,
                    "newNextRoot": "0x" + new_next.hex(),
                }
                status, body = http_json(base + "/relay", payload)
                if status != 202:
                    raise SystemExit(f"relay rejected job {idx}: {status} {body}")
                job_id = body["job"]
                for _ in range(240):
                    _, job = http_json(f"{base}/job/{job_id}")
                    if job["status"] in ("sent", "failed"):
                        break
                    time.sleep(0.25)
                else:
                    raise SystemExit(f"job {job_id} timed out")
                if job["status"] != "sent":
                    raise SystemExit(f"job {job_id} failed: {job}")
                if contract.functions.nonce().call() != idx + 1:
                    raise SystemExit("chain nonce did not advance")
                print(f"leaf {idx}: job {job_id} sent tx {job['hash'][:18]}…")

            if contract.functions.leafIndex().call() != 0:
                raise SystemExit("leaf index did not reset after root rotation")
            if contract.functions.currentRoot().call().hex().lower().removeprefix("0x") != state["next_root"].lower().removeprefix("0x"):
                raise SystemExit("currentRoot did not rotate to nextRoot")
            _, health = http_json(base + "/health")
            assert health["jobs"]["sent"] == 4, health
            print("RELAYER ANVIL E2E PASS")
            return 0
    finally:
        if relayer_proc:
            relayer_proc.terminate()
            try:
                relayer_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                relayer_proc.kill()
        anvil.terminate()
        try:
            anvil.wait(timeout=5)
        except subprocess.TimeoutExpired:
            anvil.kill()


if __name__ == "__main__":
    sys.exit(main())
