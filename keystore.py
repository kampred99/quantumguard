#!/usr/bin/env python3
"""Encrypted state and backup handling for QuantumGuard.

account_state.json holds WOTS private chain values. Storing it in plaintext is
fine on a throwaway testnet account but not for anything of value. This module
wraps the state file in a password-based envelope:

    scrypt(N=32768, r=8, p=1) -> 32-byte key
    AES-256-GCM with a random 12-byte nonce

The file format is self-describing and versioned. Plaintext state files from
earlier versions still load unchanged; pass `--encrypt` to convert one.
"""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import secrets
import sys
import tempfile
import time
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

FORMAT = "quantumguard-state"
VERSION = 1
KDF_N = 2**15
KDF_R = 8
KDF_P = 1
KDF_DKLEN = 32

_session_passphrase: str | None = None


def _b64(data: bytes) -> str:
    import base64

    return base64.b64encode(data).decode("ascii")


def _unb64(text: str) -> bytes:
    import base64

    return base64.b64decode(text)


def _derive(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=KDF_N,
        r=KDF_R,
        p=KDF_P,
        dklen=KDF_DKLEN,
        maxmem=128 * KDF_N * KDF_R * 2,
    )


def get_passphrase(prompt: str = "State passphrase: ", confirm: bool = False) -> str:
    """Passphrase from QG_PASSPHRASE, or an interactive prompt (cached per process)."""
    global _session_passphrase
    env = os.environ.get("QG_PASSPHRASE")
    if env:
        return env
    pfile = os.environ.get("QG_PASSPHRASE_FILE")
    if pfile:
        pw = Path(pfile).read_text(encoding="utf-8").strip()
        if not pw:
            raise SystemExit(f"passphrase file {pfile} is empty")
        return pw
    if _session_passphrase is not None:
        return _session_passphrase
    if not sys.stdin.isatty():
        raise SystemExit("state is encrypted: set QG_PASSPHRASE, QG_PASSPHRASE_FILE or run in a terminal")
    import getpass

    pw = getpass.getpass(prompt)
    if not pw:
        raise SystemExit("empty passphrase")
    if confirm and getpass.getpass("Repeat passphrase: ") != pw:
        raise SystemExit("passphrases do not match")
    _session_passphrase = pw
    return pw


def is_envelope(data: object) -> bool:
    return isinstance(data, dict) and data.get("format") == FORMAT


def encrypt_state(state: dict, password: str) -> dict:
    if not password:
        raise ValueError("passphrase must not be empty")
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(12)
    key = _derive(password, salt)
    plaintext = json.dumps(state, separators=(",", ":")).encode("utf-8")
    aad = f"{FORMAT}:{VERSION}".encode("ascii")
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, aad)
    return {
        "format": FORMAT,
        "version": VERSION,
        "kdf": "scrypt",
        "kdfparams": {"n": KDF_N, "r": KDF_R, "p": KDF_P, "dklen": KDF_DKLEN, "salt": _b64(salt)},
        "cipher": "aes-256-gcm",
        "nonce": _b64(nonce),
        "ciphertext": _b64(ciphertext),
    }


def decrypt_state(envelope: dict, password: str) -> dict:
    if not is_envelope(envelope):
        raise ValueError("not an encrypted QuantumGuard state file")
    if envelope.get("version") != VERSION:
        raise ValueError(f"unsupported state version {envelope.get('version')}")
    if envelope.get("kdf") != "scrypt" or envelope.get("cipher") != "aes-256-gcm":
        raise ValueError("unsupported kdf or cipher")
    params = envelope["kdfparams"]
    if (params.get("n"), params.get("r"), params.get("p")) != (KDF_N, KDF_R, KDF_P):
        raise ValueError("unexpected kdf parameters")
    salt = _unb64(params["salt"])
    nonce = _unb64(envelope["nonce"])
    ciphertext = _unb64(envelope["ciphertext"])
    key = _derive(password, salt)
    aad = f"{FORMAT}:{VERSION}".encode("ascii")
    try:
        plaintext = AESGCM(key).decrypt(nonce, ciphertext, aad)
    except InvalidTag as exc:
        raise ValueError("wrong passphrase or corrupted state file") from exc
    return json.loads(plaintext.decode("utf-8"))


def write_atomic(path: Path, data: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=2) + "\n"
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def load_state(path: str | Path, password: str | None = None) -> tuple[dict, bool]:
    """Return (state, was_encrypted). Prompts for the passphrase when needed."""
    path = Path(path)
    raw = json.loads(path.read_text())
    if is_envelope(raw):
        pw = password or get_passphrase()
        return decrypt_state(raw, pw), True
    return raw, False


def save_state(path: str | Path, state: dict, encrypted: bool, password: str | None = None) -> None:
    if encrypted:
        pw = password or get_passphrase(confirm=False)
        write_atomic(Path(path), encrypt_state(state, pw))
    else:
        write_atomic(Path(path), state)


def encrypt_file(path: str | Path, password: str | None = None) -> None:
    """Convert a plaintext state file to the encrypted envelope in place."""
    path = Path(path)
    state, already = load_state(path, password)
    if already:
        print("state is already encrypted")
        return
    pw = password or get_passphrase("New state passphrase: ", confirm=True)
    save_state(path, state, encrypted=True, password=pw)
    # verify before declaring success
    check, enc = load_state(path, pw)
    if not enc or check.get("account") != state.get("account"):
        raise SystemExit("verification after encryption failed; original file was not modified")


def export_backup(src: str | Path, dest: str | Path, password: str | None = None) -> None:
    """Write an encrypted copy of the state to dest (never a plaintext backup)."""
    state, _ = load_state(src, password)
    pw = password or get_passphrase("Backup passphrase: ", confirm=True)
    write_atomic(Path(dest), encrypt_state(state, pw))
    print(f"encrypted backup written to {dest}")


def import_backup(src: str | Path, dest: str | Path, password: str | None = None, force: bool = False) -> None:
    dest = Path(dest)
    if dest.exists() and not force:
        raise SystemExit(f"{dest} already exists; pass --force to overwrite")
    state, encrypted = load_state(src, password)
    is_v2 = bool(state.get("current") and state.get("next"))
    is_final = bool(state.get("current_keys") and state.get("next_keys"))
    if not (is_v2 or is_final):
        raise SystemExit("backup does not look like a QuantumGuard state file")
    # Backups are re-saved with the local passphrase when one is configured.
    encrypt = bool(password or os.environ.get("QG_PASSPHRASE") or os.environ.get("QG_PASSPHRASE_FILE"))
    save_state(dest, state, encrypted=encrypt, password=password)
    print(f"state restored to {dest}")


@contextlib.contextmanager
def state_lock(state_path: str | Path, timeout: float = 15.0):
    """Exclusive advisory lock around state-mutating signer operations."""
    lock_path = Path(str(state_path) + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(lock_path, "a+", encoding="utf-8")
    try:
        deadline = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"state lock busy: {lock_path}")
                time.sleep(0.1)
        fh.seek(0)
        fh.truncate()
        fh.write(str(os.getpid()))
        fh.flush()
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    finally:
        fh.close()
