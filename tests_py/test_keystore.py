import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import keystore


def sample_state():
    return {
        "account": "0x3588AF81E32Aa1522Fe1dB0F7d28160b3B0303Fe",
        "deployer": "0x82a1379cE01fa8f6876C42cC046141C08a7F6C8B",
        "current": {"seed": "aa" * 32, "private": ["bb" * 32], "public": "cc" * 1088,
                    "public_hash": "dd" * 32},
        "next": {"seed": "ee" * 32, "private": ["ff" * 32], "public": "11" * 1088,
                 "public_hash": "22" * 32},
        "deploy_hash": "33" * 32,
    }


class KeystoreTests(unittest.TestCase):
    def test_roundtrip_encrypt_decrypt(self):
        state = sample_state()
        env = keystore.encrypt_state(state, "correct horse battery staple")
        self.assertTrue(keystore.is_envelope(env))
        self.assertNotIn("aa" * 32, str(env))
        self.assertEqual(keystore.decrypt_state(env, "correct horse battery staple"), state)

    def test_wrong_passphrase_fails(self):
        env = keystore.encrypt_state(sample_state(), "right")
        with self.assertRaises(ValueError):
            keystore.decrypt_state(env, "wrong")

    def test_tampered_ciphertext_fails(self):
        env = keystore.encrypt_state(sample_state(), "secret")
        raw = bytearray(keystore._unb64(env["ciphertext"]))
        raw[0] ^= 0x01
        env["ciphertext"] = keystore._b64(bytes(raw))
        with self.assertRaises(ValueError):
            keystore.decrypt_state(env, "secret")

    def test_tampered_nonce_fails(self):
        env = keystore.encrypt_state(sample_state(), "secret")
        raw = bytearray(keystore._unb64(env["nonce"]))
        raw[0] ^= 0x01
        env["nonce"] = keystore._b64(bytes(raw))
        with self.assertRaises(ValueError):
            keystore.decrypt_state(env, "secret")

    def test_salt_differs_between_encryptions(self):
        a = keystore.encrypt_state(sample_state(), "secret")
        b = keystore.encrypt_state(sample_state(), "secret")
        self.assertNotEqual(a["kdfparams"]["salt"], b["kdfparams"]["salt"])
        self.assertNotEqual(a["ciphertext"], b["ciphertext"])

    def test_encrypt_file_and_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "account_state.json"
            keystore.write_atomic(p, sample_state())
            keystore.encrypt_file(p, "secret")
            raw = p.read_text()
            self.assertNotIn("aa" * 32, raw)
            state, encrypted = keystore.load_state(p, "secret")
            self.assertTrue(encrypted)
            self.assertEqual(state["account"], sample_state()["account"])
            self.assertEqual(oct(p.stat().st_mode & 0o777), "0o600")

    def test_plaintext_still_loads(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "account_state.json"
            keystore.write_atomic(p, sample_state())
            state, encrypted = keystore.load_state(p)
            self.assertFalse(encrypted)
            self.assertEqual(state, sample_state())

    def test_backup_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "account_state.json"
            bak = Path(tmp) / "backup.json"
            dst = Path(tmp) / "restored.json"
            keystore.write_atomic(src, sample_state())
            keystore.export_backup(src, bak, "backup-pass")
            raw = bak.read_text()
            self.assertNotIn("aa" * 32, raw)
            keystore.import_backup(bak, dst, "backup-pass", force=False)
            restored, encrypted = keystore.load_state(dst, "backup-pass")
            self.assertEqual(restored, sample_state())
            with self.assertRaises(SystemExit):
                keystore.import_backup(bak, dst, "backup-pass", force=False)

    def test_bad_backup_password(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "account_state.json"
            bak = Path(tmp) / "backup.json"
            keystore.write_atomic(src, sample_state())
            keystore.export_backup(src, bak, "backup-pass")
            with self.assertRaises(ValueError):
                keystore.import_backup(bak, Path(tmp) / "x.json", "nope")



class LockAndPassphraseFileTests(unittest.TestCase):
    def test_state_lock_excludes_second_holder(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "account_state.json"
            with keystore.state_lock(state, timeout=1):
                with self.assertRaises(TimeoutError):
                    with keystore.state_lock(state, timeout=0.2):
                        pass
            with keystore.state_lock(state, timeout=1):
                pass

    def test_passphrase_file(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "pass.txt"
            p.write_text("file-secret\n")
            old_env = os.environ.pop("QG_PASSPHRASE", None)
            old_file = os.environ.get("QG_PASSPHRASE_FILE")
            try:
                os.environ["QG_PASSPHRASE_FILE"] = str(p)
                self.assertEqual(keystore.get_passphrase(), "file-secret")
            finally:
                os.environ.pop("QG_PASSPHRASE_FILE", None)
                if old_env is not None:
                    os.environ["QG_PASSPHRASE"] = old_env
                if old_file is not None:
                    os.environ["QG_PASSPHRASE_FILE"] = old_file


if __name__ == "__main__":
    unittest.main()
