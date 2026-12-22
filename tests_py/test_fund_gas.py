import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import fund_gas


class FundGasTests(unittest.TestCase):
    def test_skips_when_above_floor(self):
        self.assertEqual(fund_gas.plan_topup(0.8, 0.5, 1.0), 0.0)

    def test_sends_configured_amount_below_floor(self):
        self.assertEqual(fund_gas.plan_topup(0.2, 0.5, 1.5), 1.5)

    def test_rejects_zero_amount(self):
        with self.assertRaises(ValueError):
            fund_gas.plan_topup(0.1, 0.5, 0)


if __name__ == "__main__":
    unittest.main()
