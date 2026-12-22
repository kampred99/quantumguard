import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import qg_final


class TreeTests(unittest.TestCase):
    def test_merkle_root_and_proofs_all_leaves(self):
        leaves = [qg_final.keccak(b"leaf" + bytes([i])) for i in range(4)]
        root = qg_final.merkle_root(leaves)
        for idx in range(4):
            proof = qg_final.merkle_proof(leaves, idx)
            node = leaves[idx]
            i = idx
            for sibling in proof:
                if i % 2 == 0:
                    node = qg_final.keccak(node + sibling)
                else:
                    node = qg_final.keccak(sibling + node)
                i //= 2
            self.assertEqual(node, root, f"proof failed for leaf {idx}")

    def test_batch_root_matches_leaves(self):
        keys = [{"public_hash": ("%02x" % (i + 1)) * 32} for i in range(4)]
        leaves = [qg_final.leaf(k["public_hash"]) for k in keys]
        self.assertEqual(qg_final.batch_roots(keys), qg_final.merkle_root(leaves))

    def test_tree_height_counts(self):
        self.assertEqual(len(qg_final.merkle_proof([b"\x01" * 32] * 8, 5)), 3)


if __name__ == "__main__":
    unittest.main()
