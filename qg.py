#!/usr/bin/env python3
"""QuantumGuard — off-chain WOTS signer and QMS testnet end-to-end runner.

Implements the exact public hash chain the on-chain verifier expects:

    step(i, v)   = keccak256("QG-WOTS-v2" || uint8(i) || v)
    private base = keccak256(secret_seed || uint8(i))   (off-chain only)
    chain_k(i)   = step applied k times to the private base
    public key   = chain_255(i) for i in 0..33

with n = 32 bytes, w = 8, len_1 = 32, len_2 = 2, len = 34.
The secret seed never leaves the local state file; verification needs only the
public key endpoints.

Usage:
    python qg.py keys                 # generate one WOTS key pair
    python qg.py selftest             # verify sign/verify locally (no chain)
    python qg.py deploy               # deploy PQAccount to QMS testnet
    python qg.py execute --to 0x.. --data 0x..   # send one authorised call
"""
from __future__ import annotations

import argparse
import functools
import json
import os
import secrets
import time
from pathlib import Path

from eth_account import Account
from web3 import Web3
from web3.exceptions import TimeExhausted

import keystore

ROOT = Path(__file__).parent
RPC = os.environ.get("QMS_RPC", "https://rpc.testnet.qms.finance")
CHAIN_ID = 19480

N = 32
LEN1 = 32
LEN2 = 2
LEN = LEN1 + LEN2  # 34
MAX_DIGIT = 255
DOMAIN = b"QG-WOTS-v2"


# ---------------------------------------------------------------- hash chain
def keccak(data: bytes) -> bytes:
    return Web3.keccak(data)


def step(index: int, prev: bytes) -> bytes:
    """One canonical public chain step: keccak256(domain || index || prev)."""
    return keccak(DOMAIN + bytes([index]) + prev)


def chain(priv_base: bytes, index: int, k: int) -> bytes:
    """Advance `priv_base` k steps along chain `index`."""
    v = priv_base
    for _ in range(k):
        v = step(index, v)
    return v


# ------------------------------------------------------------------- key gen
def keygen(seed: bytes | None = None) -> dict:
    """Generate a WOTS key pair.

    Private key = the 34 chain starting values (derived from the secret seed and
    kept off-chain; a used signature reveals them for the consumed positions,
    so a second signature with the same key is unsafe).
    """
    seed = seed or secrets.token_bytes(N)
    priv = [keccak(seed + bytes([i])) for i in range(LEN)]
    pub = [chain(priv[i], i, MAX_DIGIT) for i in range(LEN)]
    pub_bytes = b"".join(pub)
    return {
        "seed": seed.hex(),
        "private": [p.hex() for p in priv],
        "public": pub_bytes.hex(),
        "public_hash": keccak(pub_bytes).hex(),
    }


# -------------------------------------------------------------------- digits
def digits(digest: bytes) -> list[int]:
    d = list(digest[:LEN1])
    csum = sum(MAX_DIGIT - v for v in d)
    d.append((csum >> 8) & 0xFF)
    d.append(csum & 0xFF)
    return d


# ---------------------------------------------------------------------- sign
def sign(key: dict, digest: bytes) -> bytes:
    priv = [bytes.fromhex(p) for p in key["private"]]
    d = digits(digest)
    out = []
    for i in range(LEN):
        # advance the chain starting value d[i] steps
        out.append(chain(priv[i], i, d[i]))
    return b"".join(out)


def verify(public: bytes, digest: bytes, signature: bytes) -> bool:
    d = digits(digest)
    for i in range(LEN):
        v = signature[i * N : (i + 1) * N]
        pk_elem = public[i * N : (i + 1) * N]
        v = chain(v, i, MAX_DIGIT - d[i])
        if v != pk_elem:
            return False
    return True



# ------------------------------------------------- w=16 reference signer
W16_LEN = 67
W16_MAX = 15


def w16_digits(digest: bytes) -> list[int]:
    d = []
    csum = 0
    for b in digest[:32]:
        hi, lo = b >> 4, b & 0x0F
        d.extend([hi, lo])
        csum += (15 - hi) + (15 - lo)
    d.extend([(csum >> 8) & 0xFF, (csum >> 4) & 0x0F, csum & 0x0F])
    return d


def w16_keygen(seed: bytes | None = None) -> dict:
    seed = seed or secrets.token_bytes(N)
    priv = [keccak(seed + bytes([i])) for i in range(W16_LEN)]
    pub = [chain(priv[i], i, W16_MAX) for i in range(W16_LEN)]
    pub_bytes = b"".join(pub)
    return {
        "seed": seed.hex(),
        "private": [p.hex() for p in priv],
        "public": pub_bytes.hex(),
        "public_hash": keccak(pub_bytes).hex(),
    }


def w16_sign(key: dict, digest: bytes) -> bytes:
    priv = [bytes.fromhex(p) for p in key["private"]]
    d = w16_digits(digest)
    return b"".join(chain(priv[i], i, d[i]) for i in range(W16_LEN))


def w16_verify(public: bytes, digest: bytes, signature: bytes) -> bool:
    d = w16_digits(digest)
    for i in range(W16_LEN):
        v = signature[i * N:(i + 1) * N]
        if chain(v, i, W16_MAX - d[i]) != public[i * N:(i + 1) * N]:
            return False
    return True

# ---------------------------------------------------------------------- abi
ABI = [
    {
        "type": "constructor",
        "inputs": [
            {"name": "currentHash", "type": "bytes32"},
            {"name": "nextHash", "type": "bytes32"},
        ],
        "stateMutability": "nonpayable",
    },
    {
        "type": "function",
        "name": "execute",
        "inputs": [
            {"name": "target", "type": "address"},
            {"name": "value", "type": "uint256"},
            {"name": "data", "type": "bytes"},
            {"name": "n", "type": "uint256"},
            {"name": "signature", "type": "bytes"},
            {"name": "publicKey", "type": "bytes"},
            {"name": "newNextHash", "type": "bytes32"},
        ],
        "outputs": [],
        "stateMutability": "nonpayable",
    },
    {
        "type": "function",
        "name": "actionDigest",
        "inputs": [
            {"name": "target", "type": "address"},
            {"name": "value", "type": "uint256"},
            {"name": "data", "type": "bytes"},
            {"name": "n", "type": "uint256"},
            {"name": "newNextHash", "type": "bytes32"},
        ],
        "outputs": [{"name": "", "type": "bytes32"}],
        "stateMutability": "view",
    },
    {
        "type": "function",
        "name": "nonce",
        "inputs": [],
        "outputs": [{"name": "", "type": "uint256"}],
        "stateMutability": "view",
    },
    {
        "type": "function",
        "name": "currentKeyHash",
        "inputs": [],
        "outputs": [{"name": "", "type": "bytes32"}],
        "stateMutability": "view",
    },
    {
        "type": "function",
        "name": "nextKeyHash",
        "inputs": [],
        "outputs": [{"name": "", "type": "bytes32"}],
        "stateMutability": "view",
    },
    {
        "type": "function",
        "name": "deployer",
        "inputs": [],
        "outputs": [{"name": "", "type": "address"}],
        "stateMutability": "view",
    },
    {
        "type": "function",
        "name": "locked",
        "inputs": [],
        "outputs": [{"name": "", "type": "bool"}],
        "stateMutability": "view",
    },
    {"type": "receive", "stateMutability": "payable"},
]


def load_artifact() -> tuple[str, list]:
    out = json.loads((ROOT / "build" / "out.json").read_text())
    acct = out["contracts"]["PQAccount.sol"]["PQAccount"]
    return "0x" + acct["evm"]["bytecode"]["object"], acct["abi"]


def action_digest(
    chain_id: int,
    account: str,
    target: str,
    value: int,
    data: bytes,
    n: int,
    new_next_hash: str | bytes,
) -> bytes:
    """Matches PQAccount.actionDigest.

    keccak256(abi.encode(uint256,address,address,uint256,bytes32,uint256,bytes32))
    — a fixed 7*32 byte layout, built explicitly (solidity_keccak uses packed).
    """
    def w32(x: int) -> bytes:
        return x.to_bytes(32, "big")

    def waddr(a: str) -> bytes:
        return bytes(12) + bytes.fromhex(Web3.to_checksum_address(a)[2:])

    h = bytes.fromhex(new_next_hash.replace("0x", "")) if isinstance(new_next_hash, str) else new_next_hash
    assert len(h) == 32, "newNextHash must be 32 bytes"

    encoded = (
        w32(chain_id)
        + waddr(account)
        + waddr(target)
        + w32(value)
        + keccak(data)
        + w32(n)
        + h
    )
    return keccak(encoded)


def rpc_urls() -> list[str]:
    """Candidate RPC endpoints from QMS_RPC (comma or newline separated)."""
    raw = os.environ.get("QMS_RPC", RPC)
    urls = [u.strip() for u in raw.replace("\n", ",").split(",") if u.strip()]
    return urls or [RPC]


def w3conn(proxy: str | None = None) -> Web3:
    errors = []
    for url in rpc_urls():
        kw = {"timeout": 30}
        if proxy:
            kw["proxies"] = {"http": proxy, "https": proxy}
        try:
            w3 = Web3(Web3.HTTPProvider(url, request_kwargs=kw))
            if not w3.is_connected():
                errors.append(f"{url}: unreachable")
                continue
            chain = w3.eth.chain_id
            if chain != CHAIN_ID:
                errors.append(f"{url}: wrong chain {chain}")
                continue
            return w3
        except Exception as exc:
            errors.append(f"{url}: {exc}")
    raise RuntimeError("no working RPC: " + "; ".join(errors))


def _hnorm(h) -> str:
    """Normalise a hex string/bytes for comparisons (lowercase, no 0x)."""
    if isinstance(h, (bytes, bytearray)):
        h = h.hex()
    return str(h).lower().replace("0x", "")


def _load_key(keyfile: str) -> str:
    env_key = os.environ.get("QG_KEY")
    if env_key:
        return env_key.strip()
    p = Path(keyfile)
    if not p.exists() and not p.is_absolute():
        alt = ROOT / p
        if alt.exists():
            p = alt
    return p.read_text().strip()


def send(w3: Web3, tx: dict, key: str, on_signed=None) -> dict:
    tx.setdefault("chainId", CHAIN_ID)
    tx.setdefault("nonce", w3.eth.get_transaction_count(tx["from"], "pending"))
    blk = w3.eth.get_block("latest")
    base = blk.get("baseFeePerGas")
    if base:
        pri = w3.to_wei(2, "gwei")
        tx.setdefault("maxPriorityFeePerGas", pri)
        tx.setdefault("maxFeePerGas", base * 2 + pri)
    else:
        tx.setdefault("gasPrice", w3.eth.gas_price)
    if "gas" not in tx:
        tx["gas"] = w3.eth.estimate_gas(tx)
    signed = Account.sign_transaction(tx, key)
    # The hash is known before broadcast; callers persist pending key material
    # here so a mempool copy or a timeout cannot strand the next key.
    tx_hash = w3.keccak(signed.raw_transaction).hex()
    if on_signed:
        on_signed(tx_hash)
    h = w3.eth.send_raw_transaction(signed.raw_transaction)
    try:
        rcpt = w3.eth.wait_for_transaction_receipt(h, timeout=180)
    except TimeExhausted as exc:
        return {
            "hash": h.hex(),
            "status": None,
            "pending": True,
            "gasUsed": None,
            "block": None,
            "contract": None,
            "_rcpt": None,
            "error": str(exc),
        }
    return {
        "hash": h.hex(),
        "status": rcpt.status,
        "pending": False,
        "gasUsed": rcpt.gasUsed,
        "block": rcpt.blockNumber,
        "contract": rcpt.contractAddress,
        "_rcpt": rcpt,
    }


# -------------------------------------------------------------------- cmds
def cmd_selftest(_args):
    k = keygen()
    pub = bytes.fromhex(k["public"])
    ok = True
    for _ in range(20):
        digest = keccak(secrets.token_bytes(40))
        sig = sign(k, digest)
        assert verify(pub, digest, sig), "signature did not verify"
        # tamper check
        bad = bytearray(sig)
        bad[0] ^= 0x01
        assert not verify(pub, digest, bytes(bad)), "tampered signature verified"
        # attacker without the seed cannot produce a valid signature
        attacker = keygen()
        assert not verify(pub, digest, sign(attacker, digest)), "foreign signature verified"
    # any string that looks like a public key cannot be used to derive the secret:
    # the public key does not contain the seed or the private base values
    assert k["seed"] not in json.dumps({"public": k["public"], "public_hash": k["public_hash"]})
    print(f"selftest OK: 20/20 signatures verified, tampering + foreign keys rejected | pk {len(pub)} B, sig {len(sig)} B")
    return ok


def cmd_keys(_args):
    k = keygen()
    print(json.dumps({kk: v[:64] if isinstance(v, str) else v for kk, v in k.items()}, indent=2))
    (ROOT / "wots_key.json").write_text(json.dumps(k, indent=2))
    print("written -> wots_key.json")


def locked_state(fn):
    @functools.wraps(fn)
    def wrapper(args):
        with keystore.state_lock(ROOT / "account_state.json"):
            return fn(args)
    return wrapper


@locked_state
def cmd_deploy(args):
    key = _load_key(args.keyfile)
    w3 = w3conn(args.proxy)
    acct = Account.from_key(key)
    bc, _ = load_artifact()
    cur = keygen()
    nxt = keygen()
    factory = w3.eth.contract(abi=ABI, bytecode=bc)
    tx = factory.constructor(
        bytes.fromhex(cur["public_hash"]),
        bytes.fromhex(nxt["public_hash"]),
    ).build_transaction({
        "from": acct.address, "nonce": w3.eth.get_transaction_count(acct.address), "gas": 3_000_000,
        "chainId": CHAIN_ID,
    })
    res = send(w3, tx, key)
    if res.get("pending"):
        raise SystemExit(f"deploy broadcast but receipt timed out (hash {res['hash']}); check explorer before retrying")
    addr = res["contract"]
    if not addr:
        raise SystemExit(f"deploy succeeded but no contract address (hash {res['hash']})")
    print(json.dumps({k: v for k, v in {"account": addr, **res}.items() if k != "_rcpt"}, indent=2))
    state_path = ROOT / "account_state.json"
    if state_path.exists():
        backup = ROOT / f"account_state.backup-{int(time.time())}.json"
        backup.write_text(state_path.read_text())
        os.chmod(backup, 0o600)
        print(f"WARNING: existing account_state.json backed up -> {backup.name}")
    state = {
        "account": addr,
        "deployer": acct.address,
        "current": cur,
        "next": nxt,
        "deploy_hash": res["hash"],
    }
    encrypt = bool(os.environ.get("QG_PASSPHRASE") or os.environ.get("QG_PASSPHRASE_FILE"))
    keystore.save_state(state_path, state, encrypted=encrypt)
    print(f"state -> account_state.json{' (encrypted)' if encrypt else ''}")
    if not encrypt:
        print("note: state holds WOTS secrets; run 'python qg.py encrypt-state' to encrypt it")


@locked_state
def cmd_execute(args):
    key = _load_key(args.keyfile)
    state_path = ROOT / "account_state.json"
    state, encrypted = keystore.load_state(state_path)
    w3 = w3conn(args.proxy)
    acct = Account.from_key(key)
    c = w3.eth.contract(address=Web3.to_checksum_address(state["account"]), abi=ABI)

    if state.get("pending_tx"):
        ptx = state["pending_tx"]
        onchain_hash = _hnorm(c.functions.currentKeyHash().call())
        onchain_next = _hnorm(c.functions.nextKeyHash().call())
        expected_next = _hnorm(ptx.get("next", {}).get("public_hash", ""))
        expected_new_next = _hnorm(ptx.get("new_next", {}).get("public_hash", ""))
        if (expected_next and onchain_hash == expected_next
                and expected_new_next and onchain_next == expected_new_next):
            state["current"] = ptx["next"]
            state["next"] = ptx["new_next"]
            state.pop("pending_tx", None)
            keystore.save_state(state_path, state, encrypted=encrypted)
            print(f"reconciled confirmed pending_tx {ptx.get('hash')} -> rotated keys in account_state.json")
        else:
            raise SystemExit(
                f"pending_tx {ptx.get('hash')} still unresolved (on-chain current {onchain_hash[:16]}.., "
                f"next {onchain_next[:16]}..); refusing to reuse an already-broadcast WOTS key"
            )

    # Preflight: never sign with a key the chain no longer expects. A stale
    # local state must fail here, before the one-time key touches a new digest.
    on_cur = _hnorm(c.functions.currentKeyHash().call())
    on_next = _hnorm(c.functions.nextKeyHash().call())
    loc_cur = _hnorm(state["current"]["public_hash"])
    loc_next = _hnorm(state["next"]["public_hash"])
    if c.functions.locked().call():
        raise SystemExit("account is locked; refusing to sign")
    if on_cur != loc_cur:
        raise SystemExit(
            f"local current key != on-chain currentKeyHash\n  chain: {on_cur}\n  local: {loc_cur}\n"
            "state is stale; refusing to reuse a one-time WOTS key"
        )
    if on_next != loc_next:
        raise SystemExit(
            f"local next key != on-chain nextKeyHash\n  chain: {on_next}\n  local: {loc_next}\n"
            "state is out of sync; reconcile or deploy a new account before signing"
        )

    n = c.functions.nonce().call()
    target = Web3.to_checksum_address(args.to)
    data = bytes.fromhex(args.data.replace("0x", ""))
    new_next = keygen()
    digest = action_digest(
        CHAIN_ID, state["account"], target, args.value, data, n, new_next["public_hash"]
    )

    cur, nxt = state["current"], state["next"]
    sig = sign(cur, digest)

    tx = c.functions.execute(
        target, args.value, data, n, sig, bytes.fromhex(cur["public"]),
        bytes.fromhex(new_next["public_hash"]),
    ).build_transaction({
        "from": acct.address, "nonce": w3.eth.get_transaction_count(acct.address),
        "chainId": CHAIN_ID, "value": 0, "gas": args.gas or 2_500_000,
    })

    # Simulate before anything leaves the machine. A revert here costs nothing
    # and keeps the one-time signature private (a reverted on-chain tx would
    # publish the signature and public key in calldata).
    try:
        w3.eth.call(
            {"from": tx["from"], "to": tx["to"], "data": tx["data"], "value": 0, "gas": tx["gas"]},
            block_identifier="latest",
        )
    except Exception as exc:
        raise SystemExit(f"preflight simulation reverted; nothing was broadcast: {exc}")

    def remember_pending(tx_hash: str) -> None:
        state["pending_tx"] = {
            "hash": tx_hash,
            "nonce_used": n,
            "digest": digest.hex(),
            "next": nxt,
            "new_next": new_next,
        }
        keystore.save_state(state_path, state, encrypted=encrypted)

    try:
        res = send(w3, tx, key, on_signed=remember_pending)
    except Exception as exc:
        raise SystemExit(
            f"broadcast failed ({exc}); pending_tx was saved before sending. "
            "Check the recorded hash on the explorer before signing again."
        )
    if res.get("pending"):
        print(json.dumps({k: v for k, v in {"digest": digest.hex(), "nonce_used": n, **res}.items() if k != "_rcpt"}, indent=2))
        raise SystemExit(
            f"WARNING: execute tx {res['hash']} broadcast but receipt timed out; "
            "pending_tx is saved in account_state.json to prevent WOTS key reuse"
        )
    if res["status"] == 1:
        # persist before anything else: the signing key is now burned on-chain
        state["current"] = nxt
        state["next"] = new_next
        state.pop("pending_tx", None)
        keystore.save_state(state_path, state, encrypted=encrypted)
    print(json.dumps({k: v for k, v in {"digest": digest.hex(), "nonce_used": n, **res}.items() if k != "_rcpt"}, indent=2))
    if res["status"] != 1:
        raise SystemExit(
            "execute reverted after broadcast; the signature and public key are now public, "
            "so the current WOTS key is treated as burned. pending_tx stays in state and "
            "blocks signing until the revert is reviewed (see RUNBOOK)."
        )
    print("keys rotated -> account_state.json")


@locked_state
def cmd_encrypt_state(_args):
    keystore.encrypt_file(ROOT / "account_state.json")
    print("state encrypted with scrypt + AES-256-GCM")


@locked_state
def cmd_backup(args):
    keystore.export_backup(ROOT / "account_state.json", Path(args.out))


@locked_state
def cmd_restore(args):
    keystore.import_backup(Path(args.input), ROOT / "account_state.json", force=args.force)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "cmd",
        choices=["keys", "selftest", "deploy", "execute", "encrypt-state", "backup", "restore"],
    )
    ap.add_argument("--keyfile", default="deployer.key")
    ap.add_argument("--proxy", default=None)
    ap.add_argument("--to", default="0x000000000000000000000000000000000000dEaD")
    ap.add_argument("--data", default="0x")
    ap.add_argument("--value", type=int, default=0)
    ap.add_argument("--gas", type=int, default=0)
    ap.add_argument("--out", default="quantumguard-backup.json")
    ap.add_argument("--in", dest="input", default=None)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    if args.cmd == "restore" and not args.input:
        ap.error("restore needs --in <backup file>")
    {
        "keys": cmd_keys,
        "selftest": cmd_selftest,
        "deploy": cmd_deploy,
        "execute": cmd_execute,
        "encrypt-state": cmd_encrypt_state,
        "backup": cmd_backup,
        "restore": cmd_restore,
    }[args.cmd](args)


if __name__ == "__main__":
    main()
