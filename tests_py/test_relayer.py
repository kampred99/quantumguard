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


class RelayerQueueAndTopupTests(unittest.TestCase):
    def test_queue_persists_jobs(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            q = relayer.JobQueue(str(Path(td) / "q.sqlite"))
            jid = q.enqueue({"nonce": 1})
            q2 = relayer.JobQueue(str(Path(td) / "q.sqlite"))
            job = q2.next_queued()
            self.assertEqual(job["id"], jid)
            self.assertEqual(job["status"], "queued")
            q2.update(jid, "sent", tx_hash="0xabc")
            self.assertEqual(q2.get(jid)["status"], "sent")
            self.assertIsNone(q2.next_queued())

    def test_topup_plan(self):
        self.assertEqual(relayer.plan_topup(0.2, 0.5, 1.0), 1.0)
        self.assertEqual(relayer.plan_topup(0.8, 0.5, 1.0), 0.0)
        self.assertEqual(relayer.plan_topup(0.1, 0.5, 0.0), 0.0)


class FinalValidationTests(unittest.TestCase):
    def good(self):
        return {"target": "0x000000000000000000000000000000000000dEaD", "value": 0, "data": "0x",
                "nonce": 1, "deadline": 1999999999, "idx": 0, "signature": "00" * 2144,
                "publicKey": "11" * 2144, "proof": ["22" * 32, "33" * 32], "newNextRoot": "44" * 32}

    def test_final_accepts_valid(self):
        import relayer as rl
        out = rl.validate_final_request(self.good())
        self.assertEqual(len(out["signature"]), 2144)
        self.assertEqual(out["proof"], [int("22" * 32, 16), int("33" * 32, 16)])

    def test_final_rejects_bad_proof(self):
        import relayer as rl
        p = self.good(); p["proof"] = []
        with self.assertRaises(ValueError):
            rl.validate_final_request(p)

    def test_final_rejects_short_signature(self):
        import relayer as rl
        p = self.good(); p["signature"] = "00" * 1088
        with self.assertRaises(ValueError):
            rl.validate_final_request(p)
