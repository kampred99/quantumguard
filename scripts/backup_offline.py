#!/usr/bin/env python3
"""Write a verified encrypted backup and rotate old copies.

Default source is final_state.json (QG_FINAL_STATE overrides), default directory
is ~/quantumguard-backups. The passphrase is read from QG_PASSPHRASE,
QG_PASSPHRASE_FILE, or an interactive prompt, matching keystore.py.

    python scripts/backup_offline.py
    python scripts/backup_offline.py --state final_state.json --out-dir ~/backups --keep 14
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import keystore  # noqa: E402


def default_state_path() -> Path:
    env = os.environ.get("QG_FINAL_STATE")
    if env:
        return Path(env)
    final = ROOT / "final_state.json"
    return final if final.exists() else ROOT / "account_state.json"


def rotate_backups(out_dir: Path, stem: str, keep: int) -> list[Path]:
    if keep < 1:
        raise ValueError("keep must be at least 1")
    files = sorted(out_dir.glob(f"{stem}-*.json"), key=lambda p: (p.stat().st_mtime, p.name))
    old = files[:-keep] if len(files) > keep else []
    for path in old:
        path.unlink()
    return old


def backup(src: str | Path, out_dir: str | Path, password: str | None = None,
           keep: int = 14, now: float | None = None) -> tuple[Path, list[Path]]:
    src = Path(src)
    out_dir = Path(out_dir).expanduser()
    state, _ = keystore.load_state(src, password)
    pw = password or keystore.get_passphrase("Backup passphrase: ", confirm=False)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime(now))
    dest = out_dir / f"{src.stem}-{stamp}.json"
    out_dir.mkdir(parents=True, exist_ok=True)
    keystore.write_atomic(dest, keystore.encrypt_state(state, pw))
    os.chmod(dest, 0o600)
    raw = json.loads(dest.read_text())
    restored = keystore.decrypt_state(raw, pw)
    if restored != state:
        dest.unlink(missing_ok=True)
        raise SystemExit("backup verification failed; new backup removed")
    removed = rotate_backups(out_dir, src.stem, keep)
    return dest, removed


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", default=None, help="state file (default: final_state.json or account_state.json)")
    ap.add_argument("--out-dir", default=str(Path.home() / "quantumguard-backups"))
    ap.add_argument("--keep", type=int, default=14)
    args = ap.parse_args()
    src = Path(args.state) if args.state else default_state_path()
    if not src.exists():
        raise SystemExit(f"state file not found: {src}")
    dest, removed = backup(src, args.out_dir, keep=args.keep)
    print(f"encrypted backup written and verified: {dest}")
    print(f"mode: {oct(dest.stat().st_mode & 0o777)}; kept newest {args.keep}; removed {len(removed)} old")
    return 0


if __name__ == "__main__":
    sys.exit(main())
