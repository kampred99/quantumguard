import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import indexer


class IndexerTests(unittest.TestCase):
    def test_normalize(self):
        tx = {
            "hash": "0xabc",
            "blockNumber": "187624",
            "timeStamp": "1797890000",
            "from": "0xABCDEF",
            "to": "0x123456",
            "value": "0",
            "gasUsed": "609418",
            "txreceipt_status": "1",
            "nonce": "44",
        }
        row = indexer.normalize(tx)
        self.assertEqual(row["hash"], "0xabc")
        self.assertEqual(row["block"], 187624)
        self.assertEqual(row["from"], "0xabcdef")
        self.assertEqual(row["gas_used"], 609418)
        self.assertEqual(row["status"], 1)

    def test_normalize_failed_without_status_field(self):
        tx = {"hash": "0x1", "blockNumber": "1", "from": "0xA", "to": "0xB",
              "gasUsed": "1", "isError": "1", "nonce": ""}
        row = indexer.normalize(tx)
        self.assertEqual(row["status"], 0)
        self.assertIsNone(row["nonce"])
        self.assertEqual(row["to"], "0xb")


if __name__ == "__main__":
    unittest.main()
