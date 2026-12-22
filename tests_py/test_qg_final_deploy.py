import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import qg_final


class PendingDeployTests(unittest.TestCase):
    def pending(self):
        return qg_final.make_pending_deploy(b"\x01" * 32, b"\x02" * 32, 2, "0xadmin", "0xg1", "0xg2", 100,
                                            [{"priv": ["aa"], "pub": "bb"}], [{"priv": ["cc"], "pub": "dd"}])

    def test_apply_receipt_confirmed(self):
        p = self.pending()
        state = qg_final.apply_deploy_receipt({**p, "pending_deploy": {"x": 1}}, 1, "0xContract")
        self.assertEqual(state["account"], "0xContract")
        self.assertEqual(state["leaf_index"], 0)
        self.assertEqual(state["nonce"], 0)
        self.assertNotIn("pending_deploy", state)
        self.assertEqual(state["root"], "0x" + "01" * 32)

    def test_apply_receipt_pending_or_reverted(self):
        p = self.pending()
        with self.assertRaises(RuntimeError):
            qg_final.apply_deploy_receipt(p, None, None)
        with self.assertRaises(RuntimeError):
            qg_final.apply_deploy_receipt(p, 0, None)


if __name__ == "__main__":
    unittest.main()
