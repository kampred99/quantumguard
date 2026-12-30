#!/usr/bin/env python3
"""End-to-end test on a local Anvil chain (chain id 19480) using qg_final CLI."""
import json, os, shutil, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
ANVIL = shutil.which("anvil") or str(Path.home() / ".foundry/bin/anvil")
PORT = 8546
RPC = f"http://127.0.0.1:{PORT}"
# anvil default mnemonic accounts
KEYS = [
 "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80",
 "0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d",
 "0x5de4111afa1a4b94908f83103eb1f1706367c2e68ca870fc3fb9a804cdab365a",
]
ADDRS = ["0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266","0x70997970C51812dc3A010C7d01b50e0d17dc79C8","0x3C44CdDdB6a900fa2b585dd299e03d12FA4293BC"]
def rpc(method, params=[]):
    req = urllib.request.Request(RPC, data=json.dumps({"jsonrpc":"2.0","id":1,"method":method,"params":params}).encode(), headers={"content-type":"application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=10).read())["result"]
def main():
    proc = subprocess.Popen([ANVIL, "--port", str(PORT), "--chain-id", "19480", "--silent"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                if rpc("eth_chainId") == "0x4c18": break
            except Exception: time.sleep(0.2)
        else: raise SystemExit("anvil did not start")
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            env = {**os.environ, "QMS_RPC": RPC, "QG_FINAL_STATE": str(td/"state.json")}
            env.pop("QG_PASSPHRASE", None); env.pop("QG_PASSPHRASE_FILE", None)
            k0, k1, k2 = td/"k0", td/"k1", td/"k2"
            k0.write_text(KEYS[0]); k1.write_text(KEYS[1]); k2.write_text(KEYS[2])
            run = lambda args: subprocess.run([sys.executable, str(ROOT/"qg_final.py"), *args], cwd=ROOT, env=env, capture_output=True, text=True)
            r = run(["deploy", "--keyfile", str(k0), "--height", "2", "--guardian1", ADDRS[1], "--guardian2", ADDRS[2], "--recovery-delay", "5"])
            assert r.returncode == 0, r.stderr
            out = json.loads(r.stdout); print("deploy:", out["account"])
            r = run(["verify", "--keyfile", str(k0)]); assert r.returncode == 0, r.stdout + r.stderr
            for i in range(4):
                r = run(["execute", "--keyfile", str(k0), "--to", ADDRS[2], "--data", "0x"])
                assert r.returncode == 0, r.stderr
                out = json.loads(r.stdout); print(f"leaf {i}: nonce {out['nonce']} leaf {out['leaf_index']} root {out['root'][:12]}")
            r = run(["verify", "--keyfile", str(k0)]); assert r.returncode == 0, r.stdout + r.stderr
            # recovery flow: guardian1 propose, guardian2 approve, wait delay, anyone execute
            dummy = "0x" + "ab" * 32
            r = run(["recover-propose", "--guardian-keyfile", str(k1), "--current-root", dummy, "--next-root", "0x" + "cd"*32])
            assert r.returncode == 0, r.stderr
            r = run(["recover-approve", "--guardian-keyfile", str(k2)]); assert r.returncode == 0, r.stderr
            rpc("evm_increaseTime", [10]); rpc("evm_mine")
            r = run(["recover-execute", "--keyfile", str(k0)]); assert r.returncode == 0, r.stdout + r.stderr
            r = run(["verify", "--keyfile", str(k0)]); assert r.returncode == 0, r.stdout + r.stderr
            print("ANVIL PYTHON E2E PASS")
            return 0
    finally:
        proc.terminate()
if __name__ == "__main__":
    sys.exit(main())
