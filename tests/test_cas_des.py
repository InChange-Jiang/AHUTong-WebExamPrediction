import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))

from cas_des import str_enc  # noqa: E402

VECTORS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vectors.jsonl")


class CipherVectors(unittest.TestCase):
    def test_reference_vectors(self):
        with open(VECTORS, encoding="utf-8") as handle:
            cases = [json.loads(line) for line in handle if line.strip()]
        self.assertGreaterEqual(len(cases), 3)
        for case in cases:
            self.assertEqual(str_enc(case["data"], "1", "2", "3"), case["hex"], case["data"])


if __name__ == "__main__":
    unittest.main()
