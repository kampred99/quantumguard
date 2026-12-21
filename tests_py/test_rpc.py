import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import qg


class RpcConfigTests(unittest.TestCase):
    def setUp(self):
        self._old = os.environ.get("QMS_RPC")

    def tearDown(self):
        if self._old is None:
            os.environ.pop("QMS_RPC", None)
        else:
            os.environ["QMS_RPC"] = self._old

    def test_rpc_urls_splits_commas_and_newlines(self):
        os.environ["QMS_RPC"] = "https://a.example, https://b.example\nhttps://c.example"
        self.assertEqual(qg.rpc_urls(), ["https://a.example", "https://b.example", "https://c.example"])

    def test_rpc_urls_default(self):
        os.environ.pop("QMS_RPC", None)
        self.assertEqual(qg.rpc_urls(), [qg.RPC])

    def test_w3conn_fails_over_then_reports_all_errors(self):
        os.environ["QMS_RPC"] = "http://127.0.0.1:9,http://127.0.0.1:10"
        with self.assertRaises(RuntimeError) as ctx:
            qg.w3conn()
        msg = str(ctx.exception)
        self.assertIn("no working RPC", msg)
        self.assertIn("127.0.0.1:9", msg)
        self.assertIn("127.0.0.1:10", msg)


if __name__ == "__main__":
    unittest.main()
