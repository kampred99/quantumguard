import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import qg


class WOTSTests(unittest.TestCase):
    def test_keygen_deterministic_and_lengths(self):
        seed = bytes.fromhex("11" * 32)
        a = qg.keygen(seed)
        b = qg.keygen(seed)
        self.assertEqual(a, b)
        self.assertEqual(len(bytes.fromhex(a["public"])), 1088)
        self.assertEqual(len(bytes.fromhex(a["public_hash"])), 32)

    def test_sign_verify_and_tamper(self):
        key = qg.keygen()
        digest = qg.keccak(b"quantumguard test digest")
        sig = qg.sign(key, digest)
        self.assertEqual(len(sig), 1088)
        pub = bytes.fromhex(key["public"])
        self.assertTrue(qg.verify(pub, digest, sig))
        bad = bytearray(sig)
        bad[100] ^= 0x01
        self.assertFalse(qg.verify(pub, digest, bytes(bad)))
        self.assertFalse(qg.verify(pub, qg.keccak(b"other"), sig))

    def test_checksum_boundaries(self):
        d_zero = qg.digits(b"\x00" * 32)
        self.assertEqual(d_zero[32], (8160 >> 8) & 0xFF)
        self.assertEqual(d_zero[33], 8160 & 0xFF)
        d_ones = qg.digits(b"\xff" * 32)
        self.assertEqual(d_ones[32], 0)
        self.assertEqual(d_ones[33], 0)

    def test_action_digest_layout(self):
        account = "0x3588AF81E32Aa1522Fe1dB0F7d28160b3B0303Fe"
        target = "0x000000000000000000000000000000000000dEaD"
        value = 12345
        data = b"\xde\xad\xbe\xef"
        n = 2
        new_next = bytes.fromhex("ab" * 32)

        def w32(x):
            return x.to_bytes(32, "big")

        def waddr(a):
            return bytes(12) + bytes.fromhex(a[2:])

        encoded = (
            w32(19480)
            + waddr(account)
            + waddr(target)
            + w32(value)
            + qg.keccak(data)
            + w32(n)
            + new_next
        )
        expected = qg.keccak(encoded)
        got = qg.action_digest(19480, account, target, value, data, n, new_next)
        self.assertEqual(got, expected)


if __name__ == "__main__":
    unittest.main()


class WOTS16Tests(unittest.TestCase):
    def test_w16_sign_verify_and_tamper(self):
        key = qg.w16_keygen(bytes.fromhex("22" * 32))
        digest = qg.keccak(b"w16 test digest")
        sig = qg.w16_sign(key, digest)
        self.assertEqual(len(sig), 67 * 32)
        pub = bytes.fromhex(key["public"])
        self.assertTrue(qg.w16_verify(pub, digest, sig))
        bad = bytearray(sig)
        bad[5] ^= 1
        self.assertFalse(qg.w16_verify(pub, digest, bytes(bad)))
        self.assertFalse(qg.w16_verify(pub, qg.keccak(b"other"), sig))

    def test_w16_digits_shape(self):
        d = qg.w16_digits(b"\xff" * 32)
        self.assertEqual(len(d), 67)
        self.assertTrue(all(0 <= x <= 15 for x in d))
        self.assertEqual(d[-3:], [0, 0, 0])
