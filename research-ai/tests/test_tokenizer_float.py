"""Float codec: mantissa carry, representable range and worst-case rounding error."""

import math
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartesian_ai.tokenizer import MAX_FLOAT_MAGNITUDE, MIN_FLOAT_MAGNITUDE, CartesianMathTokenizer  # noqa: E402


class FloatCodecTests(unittest.TestCase):
    def setUp(self):
        self.tok = CartesianMathTokenizer()

    def roundtrip(self, v):
        toks = self.tok.encode_float(v)
        return float(toks[0][4:]) if len(toks) == 1 else self.tok.decode_float(*toks)

    def test_carry_moves_into_the_exponent(self):
        self.assertEqual(self.tok.encode_float(9.9996), ["F:+", "MH:10", "ML:00", "E:+1"])
        self.assertEqual(self.tok.encode_float(-0.099996), ["F:-", "MH:10", "ML:00", "E:-1"])
        for e in range(-5, 6):
            self.assertAlmostEqual(self.roundtrip(9.9996 * 10.0 ** e) / 10.0 ** (e + 1), 1.0, places=12)
            self.assertAlmostEqual(self.roundtrip(9.9994 * 10.0 ** e) / 10.0 ** e, 9.999, places=9)

    def test_relative_error_bound(self):
        rng = random.Random(1)
        values = [rng.choice((-1, 1)) * 10.0 ** rng.uniform(-6, 6.9999) for _ in range(20000)]
        values += [10.0 ** e * m for e in range(-6, 7) for m in (1.0, 1.0005, 1.00049, 1.0015, 9.9989)]
        worst = max(abs(self.roundtrip(v) - v) / abs(v) for v in values if abs(v) <= MAX_FLOAT_MAGNITUDE)
        self.assertLessEqual(worst, 5.0e-4)
        self.assertGreater(worst, 4.5e-4)

    def test_unrepresentable_values_raise(self):
        self.assertEqual(self.roundtrip(MAX_FLOAT_MAGNITUDE), MAX_FLOAT_MAGNITUDE)
        self.assertAlmostEqual(self.roundtrip(MIN_FLOAT_MAGNITUDE) / MIN_FLOAT_MAGNITUDE, 1.0, places=9)
        for v in (1e8, 9.9996e6, -1e7, 5e-324, 1e-10, math.inf, -math.inf, math.nan):
            with self.assertRaises(ValueError, msg=repr(v)):
                self.tok.encode_float(v)

    def test_small_integers_keep_their_own_tokens(self):
        self.assertEqual(self.tok.encode_float(-16.0), ["INT:-16"])
        self.assertEqual(self.tok.encode_float(0.0), ["INT:0"])
        self.assertEqual(len(self.tok.encode_float(17.0)), 4)


if __name__ == "__main__":
    unittest.main()
