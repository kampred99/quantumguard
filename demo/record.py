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

DEMO = Path(__file__).parent / "index.html"
OUT_DIR = Path(__file__).parent / "video"


def short(h: str, n: int = 20) -> str:
    h = h.replace("0x", "")
    return f"0x{h[:n]}…"


def read_state() -> dict:
    acct, encrypted = keystore.load_state(ROOT / "account_state.json")
    acct["_encrypted"] = encrypted
    w3 = qg.w3conn()
    c = w3.eth.contract(address=qg.Web3.to_checksum_address(acct["account"]), abi=qg.ABI)
    acct["_nonce"] = c.functions.nonce().call()
    acct["_keyhash"] = c.functions.currentKeyHash().call().hex()
    acct["_nexthash"] = c.functions.nextKeyHash().call().hex()
    acct["_locked"] = c.functions.locked().call()
    return acct


def save_state(state: dict) -> None:
    """Persist rotation keys only; helper fields prefixed with _ stay in memory."""
    clean = {k: v for k, v in state.items() if not k.startswith("_")}
    keystore.save_state(ROOT / "account_state.json", clean, encrypted=bool(state.get("_encrypted")))


def _norm(h) -> str:
    return str(h).lower().replace("0x", "")


def assert_state_synced(state: dict) -> None:
    """Fail fast when the local keys do not match the chain.

    Both currentKeyHash and nextKeyHash must match, otherwise the next execute
    would promote the wrong key and lock the account out.
    """
    if state.get("_locked"):
        raise SystemExit("account is locked — deploy a new account before recording")
    on_cur = _norm(state["_keyhash"])
    loc_cur = _norm(state["current"]["public_hash"])
    on_next = _norm(state["_nexthash"])
    loc_next = _norm(state["next"]["public_hash"])
    if on_cur != loc_cur or on_next != loc_next:
        raise SystemExit(
            "account_state.json is out of sync with the chain:\n"
            f"  chain currentKeyHash : 0x{on_cur}\n"
            f"  local current key    : 0x{loc_cur}\n"
            f"  chain nextKeyHash    : 0x{on_next}\n"
            f"  local next key       : 0x{loc_next}\n"
            "Reconcile a pending_tx (qg.py execute) or deploy a new account before recording."
        )


def reconcile_pending(state: dict) -> dict:
    """Resolve a previously broadcast-but-unconfirmed execute before signing again."""
    ptx = state.get("pending_tx")
    if not ptx:
        return state
    ok = (_norm(state["_keyhash"]) == _norm(ptx["next"]["public_hash"])
          and _norm(state["_nexthash"]) == _norm(ptx["new_next"]["public_hash"]))
    if not ok:
        raise SystemExit(
            f"pending_tx {ptx.get('hash')} unresolved (chain current 0x{_norm(state['_keyhash'])[:16]}.., "
            f"next 0x{_norm(state['_nexthash'])[:16]}..); refusing to reuse a WOTS key"
        )
    state["current"] = ptx["next"]
    state["next"] = ptx["new_next"]
    state.pop("pending_tx", None)
    save_state(state)
    print(f"reconciled pending_tx {ptx.get('hash')} -> state synced")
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
            c = w3.eth.contract(
                address=qg.Web3.to_checksum_address(state["account"]), abi=qg.ABI
            )
            target = qg.Web3.to_checksum_address("0x000000000000000000000000000000000000dEaD")
            n = c.functions.nonce().call()
            n_before = n
            nxt = qg.keygen()
            digest = qg.action_digest(
                qg.CHAIN_ID, state["account"], target, 0, b"", n, nxt["public_hash"]
            )
            sig = qg.sign(state["current"], digest)
            tx = c.functions.execute(
                target, 0, b"", n, sig,
                bytes.fromhex(state["current"]["public"]),
                bytes.fromhex(nxt["public_hash"]),
            ).build_transaction({
                "from": state["deployer"],
                "nonce": w3.eth.get_transaction_count(state["deployer"]),
                "chainId": qg.CHAIN_ID,
                "gas": 2_500_000,
            })

            # Broadcast, but keep rendering while the receipt is pending so the
            # recording shows progress instead of a frozen frame.
            from eth_account import Account as _Acct
            tx["maxPriorityFeePerGas"] = w3.to_wei(2, "gwei")
            base = w3.eth.get_block("latest").get("baseFeePerGas") or 0
            tx["maxFeePerGas"] = base * 2 + w3.to_wei(2, "gwei")
            # Simulate before signing/broadcast so a revert never publishes a
            # one-time signature.
            try:
                w3.eth.call(
                    {"from": tx["from"], "to": tx["to"], "data": tx["data"], "value": 0, "gas": tx["gas"]},
                    block_identifier="latest",
                )
            except Exception as exc:
                raise SystemExit(f"preflight simulation reverted; nothing was broadcast: {exc}")

            signed = _Acct.sign_transaction(tx, key)
            tx_hash_hex = w3.keccak(signed.raw_transaction).hex()
            # Persist pending key material BEFORE broadcast: a mempool copy or
            # a timeout must still leave the committed new_next recoverable.
            state["pending_tx"] = {
                "hash": tx_hash_hex,
                "nonce_used": n,
                "digest": digest.hex(),
                "next": state["next"],
                "new_next": nxt,
            }
            save_state(state)
            txh = w3.eth.send_raw_transaction(signed.raw_transaction)
            page.evaluate(
                "([h]) => { document.getElementById('tx').textContent = h; }",
                [short(txh.hex(), 24)],
            )

            seen = 0
            deadline = time.time() + 150
            rcpt = None
            while time.time() < deadline:
                try:
                    rcpt = w3.eth.get_transaction_receipt(txh)
                except Exception:
                    rcpt = None
                if rcpt:
                    break
                dots = "." * (seen % 4)
                page.evaluate(
                    "(d) => document.getElementById('exec-note').textContent = d",
                    f"waiting for inclusion{dots}"
                )
                seen += 1
                page.wait_for_timeout(700)

            gas = rcpt.gasUsed if rcpt else 0
            page.evaluate(
                "([g]) => { document.getElementById('gas').textContent = g.toLocaleString('en-US'); }",
                [gas],
            )
            if rcpt and rcpt.status == 1:
                # Persist the rotation immediately: the key that just signed is
                # burned on-chain, so losing this state makes the account
                # unusable (the pre-committed next key cannot be recovered).
                # chain promotes the pre-committed next key; the fresh key
                # becomes the new next (same order as qg.py cmd_execute)
                state["current"] = state["next"]
                state["next"] = nxt
                state.pop("pending_tx", None)
                save_state(state)
                state["_nonce"] = n + 1
                state["_keyhash"] = c.functions.currentKeyHash().call().hex()
                page.evaluate(
                    "() => document.getElementById('exec-note').textContent ="
                    " 'Status 1 — verified on-chain, key rotated.'"
                )
            elif rcpt is None:
                # pending_tx was already written before broadcast; keep it so the
                # next run reconciles instead of reusing the one-time key.
                print(f"WARNING: tx {txh.hex()} still pending after timeout; pending_tx was saved before broadcast")
                page.evaluate(
                    "() => document.getElementById('exec-note').textContent = 'pending — state saved'"
                )
            else:
                page.evaluate(
                    "() => document.getElementById('exec-note').textContent = 'reverted — see log'"
                )
        else:
            page.evaluate(
                "() => { document.getElementById('tx').textContent = 'cached run';"
                " document.getElementById('gas').textContent = '~1.8M'; }"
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
