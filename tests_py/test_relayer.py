import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import relayer


def good():
    return {
        "target": "0x000000000000000000000000000000000000dEaD",
        "value": 0,
        "data": "0x",
        "nonce": 1,
        "signature": "00" * 1088,
        "publicKey": "11" * 1088,
        "newNextHash": "22" * 32,
    }


class RelayerValidationTests(unittest.TestCase):
    def test_accepts_valid_payload(self):
        req = relayer.validate_request(good())
        self.assertEqual(req["target"], "0x000000000000000000000000000000000000dEaD")
        self.assertEqual(len(req["signature"]), 1088)
        self.assertEqual(req["new_next"], b"\x22" * 32)

    def test_rejects_short_signature(self):
        p = good(); p["signature"] = "00" * 1087
        with self.assertRaises(ValueError):
            relayer.validate_request(p)

    def test_rejects_bad_public_key_length(self):
        p = good(); p["publicKey"] = "11" * 10
        with self.assertRaises(ValueError):
            relayer.validate_request(p)

    def test_rejects_bad_target(self):
        p = good(); p["target"] = "0x123"
        with self.assertRaises(ValueError):
            relayer.validate_request(p)

    def test_rejects_negative_nonce(self):
        p = good(); p["nonce"] = -1
        with self.assertRaises(ValueError):
            relayer.validate_request(p)

    def test_rejects_bad_hex(self):
        p = good(); p["data"] = "0xzz"
        with self.assertRaises(ValueError):
            relayer.validate_request(p)

    def test_rate_limiter(self):
        lim = relayer.RateLimiter(max_per_minute=2)
        self.assertTrue(lim.allow("a"))
        self.assertTrue(lim.allow("a"))
        self.assertFalse(lim.allow("a"))
        self.assertTrue(lim.allow("b"))


if __name__ == "__main__":
    unittest.main()
