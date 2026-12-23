#!/usr/bin/env python3
"""Record the QuantumGuard demo video.

Drives demo/index.html in a real Chromium viewport while executing a live
WOTS-authorised transaction on QMS Testnet, and captures the whole run to
demo/quantumguard-demo.webm.

    python demo/record.py [--execute]

--execute   send a real transaction (needs QG_KEY or deployer.key); without it
            the recording reuses the last known state and labels it as cached.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import keystore  # noqa: E402
import qg  # noqa: E402
import qg_final  # noqa: E402

DEMO = Path(__file__).parent / "index.html"
OUT_DIR = Path(__file__).parent / "video"


def short(h: str, n: int = 20) -> str:
    h = h.replace("0x", "")
    return f"0x{h[:n]}…"


def read_state() -> dict:
    acct, encrypted = qg_final.load_state()
    acct["_encrypted"] = encrypted
    w3 = qg.w3conn()
    _, abi = qg_final.compile_final()
    c = w3.eth.contract(address=qg.Web3.to_checksum_address(acct["account"]), abi=abi)
    acct["_nonce"] = c.functions.nonce().call()
    acct["_leaf"] = c.functions.leafIndex().call()
    acct["_keyhash"] = c.functions.currentRoot().call().hex()
    acct["_nexthash"] = c.functions.nextRoot().call().hex()
    acct["_locked"] = c.functions.locked().call()
    return acct


def save_state(state: dict) -> None:
    clean = {k: v for k, v in state.items() if not k.startswith("_")}
    keystore.save_state(qg_final.STATE, clean, encrypted=bool(state.get("_encrypted")))


def _norm(h) -> str:
    return str(h).lower().replace("0x", "")


def assert_state_synced(state: dict) -> None:
    if state.get("_locked"):
        raise SystemExit("account is locked")
    if (_norm(state["_keyhash"]) != _norm(state["root"])
            or _norm(state["_nexthash"]) != _norm(state["next_root"])
            or state["_leaf"] != state["leaf_index"]
            or state["_nonce"] != state["nonce"]):
        raise SystemExit("final_state.json is out of sync with chain")


def reconcile_pending(state: dict) -> dict:
    if state.get("pending_tx") or state.get("pending_deploy"):
        raise SystemExit("pending transaction in final_state.json; reconcile with qg_final first")
    return state


def run(execute: bool):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    state = read_state()
    n_before = state["_nonce"]
    if execute:
        state = reconcile_pending(state)
        assert_state_synced(state)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--hide-scrollbars"])
        ctx = browser.new_context(
            viewport={"width": 1600, "height": 900},
            device_scale_factor=1.5,
            record_video_dir=str(OUT_DIR),
            record_video_size={"width": 1600, "height": 900},
        )
        page = ctx.new_page()
        page.goto(DEMO.as_uri())
        page.wait_for_timeout(1200)
        hold = 3400

        # 1 — title
        page.wait_for_timeout(hold)

        # 2 — problem
        page.evaluate("window.slide(2)")
        page.wait_for_timeout(hold)

        # 3 — design constraint
        page.evaluate("window.slide(3)")
        page.wait_for_timeout(hold + 800)

        # 4 — live contract, fill real values
        page.evaluate("window.slide(4)")
        page.evaluate(
            """([n, k]) => {
                document.getElementById('nonce').textContent = n;
                document.getElementById('keyhash').textContent = k;
            }""",
            [state["_nonce"], "0x" + state["_keyhash"]],
        )
        page.wait_for_timeout(hold)

        # 5 — execute flow
        page.evaluate("window.slide(5)")
        keyhash_before = "0x" + state["_keyhash"]

        def mark(step: str, done: bool = False):
            page.evaluate(
                """([id, cls]) => {
                    const el = document.getElementById(id);
                    el.classList.add(cls);
                }""",
                [step, "done" if done else "active"],
            )

        mark("f1")
        page.wait_for_timeout(900)
        mark("f1", True)
        mark("f2")
        page.wait_for_timeout(1100)
        mark("f2", True)

        if execute:
            key = os.environ.get("QG_KEY") or (ROOT / "deployer.key").read_text().strip()
            w3 = qg.w3conn()
            _, abi = qg_final.compile_final()
            c = w3.eth.contract(address=qg.Web3.to_checksum_address(state["account"]), abi=abi)
            target = qg.Web3.to_checksum_address("0x000000000000000000000000000000000000dEaD")
            n = c.functions.nonce().call()
            n_before = n
            idx = c.functions.leafIndex().call()
            height = state["height"]
            leaves = 1 << height
            last = idx == leaves - 1
            next_after = qg_final.new_batch(height) if last else None
            new_next_root = qg_final.batch_roots(next_after) if last else bytes(32)
            deadline = int(time.time()) + 3600
            digest = bytes(c.functions.actionDigest(target, 0, b"", n, deadline, idx, new_next_root).call())
            cur_key = state["current_keys"][idx]
            sig = qg.w16_sign(cur_key, digest)
            pub = bytes.fromhex(cur_key["public"])
            roots = [qg_final.leaf(k["public"]) for k in state["current_keys"]]
            proof = qg_final.merkle_proof(roots, idx)
            sender = state["admin"]
            tx = c.functions.execute(
                target, 0, b"", n, deadline, idx, sig, pub, proof, new_next_root
            ).build_transaction({
                "from": sender, "nonce": w3.eth.get_transaction_count(sender),
                "chainId": qg.CHAIN_ID, "gas": 1_200_000,
            })
            from eth_account import Account as _Acct
            tx["maxPriorityFeePerGas"] = w3.to_wei(2, "gwei")
            base = w3.eth.get_block("latest").get("baseFeePerGas") or 0
            tx["maxFeePerGas"] = base * 2 + w3.to_wei(2, "gwei")
            try:
                w3.eth.call({"from": tx["from"], "to": tx["to"], "data": tx["data"], "value": 0, "gas": tx["gas"]}, block_identifier="latest")
            except Exception as exc:
                raise SystemExit(f"preflight simulation reverted: {exc}")
            signed = _Acct.sign_transaction(tx, key)
            txh = w3.eth.send_raw_transaction(signed.raw_transaction)
            page.evaluate("([h]) => { document.getElementById('tx').textContent = h; }", [short(txh.hex(), 24)])
            seen = 0
            deadline_t = time.time() + 150
            rcpt = None
            while time.time() < deadline_t:
                try:
                    rcpt = w3.eth.get_transaction_receipt(txh)
                except Exception:
                    rcpt = None
                if rcpt:
                    break
                page.wait_for_timeout(700)
                seen += 1
            gas = rcpt.gasUsed if rcpt else 0
            page.evaluate("([g]) => { document.getElementById('gas').textContent = g.toLocaleString('en-US'); }", [gas])
            if rcpt and rcpt.status == 1:
                state["nonce"] = n + 1
                if last:
                    state["current_keys"] = state["next_keys"]
                    state["next_keys"] = next_after
                    state["root"] = state["next_root"]
                    state["next_root"] = "0x" + new_next_root.hex()
                    state["leaf_index"] = 0
                else:
                    state["leaf_index"] = idx + 1
                save_state(state)
                state["_nonce"] = n + 1
                state["_keyhash"] = c.functions.currentRoot().call().hex()
                page.evaluate("() => document.getElementById('exec-note').textContent = 'Status 1 — verified on-chain, root advanced.'")
            else:
                page.evaluate("() => document.getElementById('exec-note').textContent = 'reverted — see log'")
        else:
            page.evaluate(
                "() => { document.getElementById('tx').textContent = 'cached run';"
                " document.getElementById('gas').textContent = '~0.35M'; }"
            )

        mark("f3")
        page.wait_for_timeout(1100)
        mark("f3", True)
        mark("f4")
        page.wait_for_timeout(1200)
        mark("f4", True)
        page.wait_for_timeout(2200)

        # 6 — rotation proof
        after = read_state()
        page.evaluate("window.slide(6)")
        page.evaluate(
            """([b, a]) => {
                document.getElementById('kb').textContent = b;
                document.getElementById('ka').textContent = a;
            }""",
            [keyhash_before, "0x" + after["_keyhash"]],
        )
        page.wait_for_timeout(hold + 600)

        # 7 — roadmap
        page.evaluate("window.slide(7)")
        page.wait_for_timeout(hold + 1200)

        page.evaluate("window.slide(1)")
        page.wait_for_timeout(1400)

        video = page.video
        ctx.close()
        path = video.path() if video else None
        browser.close()

    if not path:
        print("no video produced")
        return
    src = Path(path)
    final = OUT_DIR / "quantumguard-demo.webm"
    if final.exists():
        final.unlink()
    src.rename(final)
    print(f"video -> {final} ({final.stat().st_size/1024/1024:.1f} MB)")
    print(f"nonce {n_before} -> {after['_nonce']}")
    print(f"key   {keyhash_before[:18]}… -> 0x{after['_keyhash'][:16]}…")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--execute", action="store_true", help="send a real testnet transaction")
    run(ap.parse_args().execute)
