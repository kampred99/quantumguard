#!/usr/bin/env python3
"""Restore an encrypted backup into a temporary file and compare with state.

    python scripts/restore_drill.py --backup ~/quantumguard-backups/final_state-....json
    python scripts/restore_drill.py --backup backup.json --state final_state.json
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import keystore  # noqa: E402


def summary(state: dict) -> dict:
    return {
        "account": state.get("account"),
        "root": state.get("root") or state.get("current", {}).get("public_hash"),
        "next_root": state.get("next_root") or state.get("next", {}).get("public_hash"),
        "nonce": state.get("nonce"),
        "leaf_index": state.get("leaf_index"),
    }


def restore_drill(backup_path: str | Path, password: str | None = None,
                  expected_state_path: str | Path | None = None) -> dict:
    backup_path = Path(backup_path)
    with tempfile.TemporaryDirectory(prefix="qg-restore-") as td:
        dest = Path(td) / "restored.json"
        keystore.import_backup(backup_path, dest, password=password, force=True)
        restored, _ = keystore.load_state(dest, password)
        os.chmod(dest, 0o600)
        result = {"backup": str(backup_path), "summary": summary(restored), "matches_state": None}
        if expected_state_path:
            expected, _ = keystore.load_state(expected_state_path, password)
            result["matches_state"] = summary(expected) == result["summary"]
        return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backup", required=True)
    ap.add_argument("--state", default=None, help="optional live state to compare")
    args = ap.parse_args()
    result = restore_drill(args.backup, expected_state_path=args.state)
    print(f"restored account: {result['summary']['account']}")
    print(f"nonce: {result['summary']['nonce']} leaf: {result['summary']['leaf_index']}")
    if result["matches_state"] is not None:
        print(f"matches live state: {result['matches_state']}")
    return 0 if result["matches_state"] is not False else 1


if __name__ == "__main__":
    sys.exit(main())
