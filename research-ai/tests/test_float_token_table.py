"""The float encoder agrees with the table that the Rust encoder is tested against."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

TABLE = Path(__file__).resolve().parents[2] / "engines" / "abscissa" / "testdata" / "float_tokens.txt"


class FloatTokenTable(unittest.TestCase):
    def test_every_case(self):
        tok = CartesianMathTokenizer()
        cases = [line.split() for line in TABLE.read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]
        self.assertGreater(len(cases), 40)
        for literal, *expected in cases:
            with self.subTest(value=literal):
                if expected == ["error"]:
                    with self.assertRaises(ValueError):
                        tok.encode_float(float(literal))
                else:
                    self.assertEqual(tok.encode_float(float(literal)), expected)


if __name__ == "__main__":
    unittest.main()
