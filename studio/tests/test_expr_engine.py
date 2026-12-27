"""Tests of the Python expression engine, including exact checks of the interval enclosures."""

import decimal
import math
import random
import sys
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import expr_engine as ee  # noqa: E402


def exact(node, x):
    """Exact rational value, or None where undefined.  Only for the algebraic operators."""
    kind = node[0]
    if kind == "num":
        return Fraction(node[1])
    if kind == "var":
        return x
    a = exact(node[1], x)
    if a is None:
        return None
    if kind == "neg":
        return -a
    if kind == "abs":
        return abs(a)
    if kind == "sq":
        return a * a
    b = exact(node[2], x)
    if b is None:
        return None
    if kind == "+":
        return a + b
    if kind == "-":
        return a - b
    if kind == "*":
        return a * b
    if kind == "/":
        return a / b if b else None
    if kind == "min":
        return min(a, b)
    if kind == "max":
        return max(a, b)
    if kind == "^":
        n = int(b)
        return a**n if a or n >= 0 else None
    raise AssertionError(kind)


PI_60 = decimal.Decimal("3.14159265358979323846264338327950288419716939937510582097494459")


def high_precision_sin(x):
    """Taylor series after reduction by multiples of 2 pi, in the current decimal context."""
    x -= 2 * PI_60 * (x / (2 * PI_60)).to_integral_value()
    term, total, n = x, x, 1
    while abs(term) > decimal.Decimal("1e-55"):
        term *= -x * x / ((n + 1) * (n + 2))
        total += term
        n += 2
    return total


def random_algebraic(rng, depth):
    if depth == 0 or rng.random() < 0.15:
        return ("var", "x") if rng.random() < 0.6 else ("num", round(rng.uniform(-3, 3), rng.choice([0, 1, 3])))
    kind = rng.choice(["neg", "abs", "sq", "+", "-", "*", "/", "min", "max", "^"])
    a = random_algebraic(rng, depth - 1)
    if kind in ("neg", "abs", "sq"):
        return (kind, a)
    if kind == "^":
        return (kind, a, ("num", float(rng.choice([-3, -2, -1, 0, 1, 2, 3, 4, 5]))))
    return (kind, a, random_algebraic(rng, depth - 1))


def contains(box, value):
    lo_ok = box.lo == -math.inf or Fraction(box.lo) <= value
    hi_ok = box.hi == math.inf or value <= Fraction(box.hi)
    return lo_ok and hi_ok


class EnclosureSoundness(unittest.TestCase):
    def test_algebraic_expressions_against_exact_arithmetic(self):
        rng = random.Random(20261226)
        checked = 0
        for _ in range(4000):
            node = random_algebraic(rng, 4)
            a, b = sorted((rng.uniform(-3, 3), rng.uniform(-3, 3)))
            if rng.random() < 0.5:
                b = a + abs(b - a) * 1e-12  # narrow boxes expose missing outward rounding
            box = ee.enclose(node, a, b)
            for t in (Fraction(0), Fraction(1), Fraction(rng.random()), Fraction(rng.random())):
                x = Fraction(a) + (Fraction(b) - Fraction(a)) * t
                value = exact(node, x)
                if value is None:
                    self.assertTrue(box is None or not box.total, (node, a, b))
                    continue
                self.assertIsNotNone(box, (node, a, b))
                self.assertTrue(contains(box, value), (node, a, b, float(x), box))
                checked += 1
        self.assertGreater(checked, 10000)

    def test_single_product_needs_outward_rounding(self):
        # 0.1 * 3 rounds up to 0.30000000000000004: plain double endpoints exclude the true value.
        node = ("*", ("num", 0.1), ("var", "x"))
        true = Fraction(0.1) * 3
        self.assertNotEqual(Fraction(0.1 * 3.0), true)
        self.assertTrue(contains(ee.enclose(node, 3.0, 3.0), true))

    def test_transcendental_expressions_contain_dense_samples(self):
        rng = random.Random(7)
        cases = ["sin(16*(4*x))", "cos(5*x)", "exp(sin(3*x))", "ln(x^2+1)", "sqrt(abs(x))", "sin(x)^3*cos(x)",
                 "x^0.5", "2^x", "abs(x)^x", "exp(-x^2)", "sin(1/x)", "max(sin(x), cos(x))"]
        for text in cases:
            node = ee.parse_infix(text)
            for _ in range(60):
                a, b = sorted((rng.uniform(-6, 6), rng.uniform(-6, 6)))
                box = ee.enclose(node, a, b)
                for i in range(101):
                    v = ee.evaluate(node, min(b, a + (b - a) * i / 100))
                    if v is None:
                        self.assertTrue(box is None or not box.total, (text, a, b))
                        continue
                    self.assertLessEqual(box.lo, v, (text, a, b))
                    self.assertGreaterEqual(box.hi, v, (text, a, b))

    def test_point_boxes_contain_high_precision_values(self):
        # A box of one point leaves no room to hide: without widening for the libm error, or with a constant
        # taken as a double, many of these fail.
        rng = random.Random(12)
        with decimal.localcontext(decimal.Context(prec=60)):
            for name, value in (("pi", PI_60), ("e", decimal.Decimal(1).exp())):
                box = ee.enclose(("var", name), 0.0, 0.0)
                self.assertTrue(decimal.Decimal(box.lo) < value < decimal.Decimal(box.hi), name)
            for _ in range(1500):
                x = rng.choice([rng.uniform(-30, 30), rng.uniform(-1, 1)])
                d = decimal.Decimal(x)
                cases = [(("sin", ("var", "x")), high_precision_sin(d)), (("exp", ("var", "x")), d.exp()),
                         (("cos", ("var", "x")), high_precision_sin(PI_60 / 2 - d)),
                         (("*", ("var", "pi"), ("var", "x")), PI_60 * d), (("*", ("var", "e"), ("var", "x")), decimal.Decimal(1).exp() * d)]
                if x > 0:
                    cases += [(("ln", ("var", "x")), d.ln()), (("sqrt", ("var", "x")), d.sqrt()), (("^", ("var", "x"), ("num", 0.3)), d ** decimal.Decimal(0.3))]
                for node, value in cases:
                    box = ee.enclose(node, x, x)
                    self.assertTrue(decimal.Decimal(box.lo) <= value <= decimal.Decimal(box.hi), (node, x))

    def test_partially_defined_expressions(self):
        self.assertFalse(ee.enclose(ee.parse_infix("sqrt(x)"), -1.0, 4.0).total)
        self.assertTrue(ee.enclose(ee.parse_infix("sqrt(x)"), 0.0, 4.0).total)
        # (-2)^x is defined at the integers only, where it takes both signs.
        box = ee.enclose(ee.parse_infix("(-2)^x"), 1.0, 3.0)
        self.assertTrue(box.lo <= -8.0 and box.hi >= 4.0 and not box.total, box)
        self.assertIsNone(ee.enclose(ee.parse_infix("1/x"), 0.0, 0.0))
        box = ee.enclose(ee.parse_infix("1/x"), -2.0, 0.0)
        self.assertTrue(box.lo == -math.inf and -0.5 <= box.hi < -0.49, box)

    def test_trigonometric_extrema_are_exact(self):
        sin, cos = ee.parse_infix("sin(x)"), ee.parse_infix("cos(x)")
        self.assertEqual(ee.enclose(sin, 1.5, 1.6).hi, 1.0)
        self.assertLess(ee.enclose(sin, 1.5, 1.57).hi, 1.0)
        # pi/2 lies strictly between math.pi/2 and the next double, so both one-point boxes stay below
        # or at 1 and the two-point box must contain the maximum.
        self.assertEqual(ee.enclose(sin, math.pi / 2, math.nextafter(math.pi / 2, 2)).hi, 1.0)
        self.assertEqual(ee.enclose(cos, 3.0, 3.3).lo, -1.0)
        self.assertGreater(ee.enclose(cos, 3.2, 3.3).lo, -1.0)
        box = ee.enclose(sin, 0.0, 6.5)
        self.assertEqual((box.lo, box.hi), (-1.0, 1.0))

    def test_audit_cases(self):
        box = ee.enclose(ee.parse_infix("sin(16*(4*x))"), 0.0, 2 * math.pi)
        self.assertEqual((box.lo, box.hi), (-1.0, 1.0))
        box = ee.enclose(ee.parse_infix("1/x"), -1.0, 1.0)
        self.assertEqual((box.lo, box.hi, box.total), (-math.inf, math.inf, False))
        self.assertIsNone(ee.enclose(ee.parse_infix("ln(x)"), -2.0, -1.0))
        self.assertFalse(ee.enclose(ee.parse_infix("1/(x-x*1)"), 0.0, 0.0).total)

    def test_enclosures_are_not_vacuous(self):
        for text, lo, hi, want in [("x^2+1", -1, 2, (0.99, 5.01)), ("exp(x)", 0, 1, (0.99, 2.72)),
                                   ("sin(x)", 0, 1, (-0.01, 0.842)), ("x^3", -2, 1, (-8.01, 1.01))]:
            box = ee.enclose(ee.parse_infix(text), lo, hi)
            self.assertGreater(box.lo, want[0] - 1e-9)
            self.assertLess(box.hi, want[1])


class Derivatives(unittest.TestCase):
    def test_audit_cases(self):
        for text, x, want in [("x^3", 2, 12), ("abs(x)", 2, 1), ("abs(x)", -2, -1), ("max(x,0)", 2, 1),
                              ("max(x,0)", -2, 0), ("min(x,0)", 2, 0), ("min(x, x^2)", 0.5, 1.0), ("x^-1", 2, -0.25)]:
            self.assertEqual(ee.evaluate(ee.differentiate(ee.parse_infix(text)), x), want, text)

    def test_nested_min_max_stay_small(self):
        # Writing du and dv twice doubled the derivative at every level: 2^60 nodes here.
        text = "x"
        for k in range(60):
            text = f"{'min' if k % 3 == 2 else 'max'}({text}, {'x^2' if k % 2 else k})"
        deriv = ee.differentiate(ee.parse_infix(text))
        count, stack = 0, [deriv]
        while stack and count <= 100_000:
            node = stack.pop()
            count += 1
            if node[0] not in ("num", "var"):
                stack.extend(node[1:])
        self.assertLessEqual(count, 100_000)

    def test_unselected_branch_leaves_no_rounding_error(self):
        # (du + dv - |du - dv|) / 2 evaluated in double precision gives 0 here.
        for text, x, want in [("max(1e20*x, x)", -1.0, 1.0), ("min(1e20*x, x)", 1.0, 1.0), ("max(x, 1e20*x)", 1.0, 1e20)]:
            self.assertEqual(ee.evaluate(ee.differentiate(ee.parse_infix(text)), x), want, text)

    def test_undefined_at_kinks(self):
        for text in ("abs(x)", "max(x, 0)", "min(x, -x)", "sqrt(x)"):
            self.assertIsNone(ee.evaluate(ee.differentiate(ee.parse_infix(text)), 0.0), text)

    def test_against_central_differences(self):
        cases = ["sin(x)*x", "cos(x^2)", "exp(2*x)/x", "ln(x+3)", "sqrt(x+4)", "x^2.5", "2^x", "x^x", "(x^2+1)^(-2)",
                 "abs(sin(x))", "max(x^2, sin(x))", "min(x^3, x)", "-x^2", "x/(1+x^2)", "pi*x^2 - e*x"]
        for text in cases:
            node = ee.parse_infix(text)
            deriv = ee.differentiate(node)
            for x in (0.4, 1.3, 2.7):
                h = 1e-6
                numeric = (ee.evaluate(node, x + h) - ee.evaluate(node, x - h)) / (2 * h)
                self.assertAlmostEqual(ee.evaluate(deriv, x) / max(1, abs(numeric)), numeric / max(1, abs(numeric)), 6, (text, x))


class Parsing(unittest.TestCase):
    def test_precedence_matches_abscissa(self):
        for text, x, want in [("-x^2", 3, -9), ("2^3^2", 0, 512), ("-2*3", 0, -6), ("2^-1*4", 0, 2), ("8/4/2", 0, 1), ("1-2-3", 0, -4)]:
            self.assertEqual(ee.evaluate(ee.parse_infix(text), x), want, text)

    def test_infix_and_prefix_round_trip(self):
        rng = random.Random(3)
        for _ in range(500):
            node = random_algebraic(rng, 3)
            for x in (-1.7, 0.3, 2.0):
                want = ee.evaluate(node, x)
                self.assertEqual(ee.evaluate(ee.parse_infix(ee.to_infix(node)), x), want)
                self.assertEqual(ee.evaluate(ee.parse_prefix(ee.to_prefix(node)), x), want)

    def test_scientific_micro_tokens(self):
        self.assertEqual(ee.parse_prefix(["F:-", "MH:31", "ML:42", "E:-2"]), ("num", -0.03142))

    def test_rejections(self):
        for text in ("", "y", "x+", "(x", "sin(x, x)", "foo(x)", "x x", "1e999", "x;1", "__import__(x)"):
            with self.assertRaises(ee.ExpressionError, msg=text):
                ee.parse_infix(text)
        for tokens in ([], ["OP:+", "VAR:x"], ["VAR:x", "VAR:x"], ["VAR:y"], ["OP:diff_x", "VAR:x"], ["NUM:nan"], [1], "x",
                       ["F:+", "MH:123", "ML:00", "E:+0"], ["F:+", "MH:" + "1" * 5000, "ML:00", "E:+0"], ["F:+", "MH:10", "ML:00", "E:+10"]):
            with self.assertRaises(ee.ExpressionError, msg=str(tokens)):
                ee.parse_prefix(tokens)
        with self.assertRaises(ee.ExpressionError):
            ee.parse_infix("(" * 900 + "x" + ")" * 900)
        with self.assertRaises(ee.ExpressionError):
            ee.parse_infix("+".join(["x"] * 300))


if __name__ == "__main__":
    unittest.main()
