#!/usr/bin/env python3
"""Acceptance tests for the `axioma-check` executable (standard library only).

Covers every rule in both directions and at interior positions, the number format, the
uninterpreted heads, malformed input, mutated certificates and batch mode.

Usage: python3 tests/test_axioma_check.py [path/to/axioma-check]
"""

from __future__ import annotations

import math
import random
import struct
import subprocess
import sys
import threading
import unittest
from fractions import Fraction
from pathlib import Path

BIN = Path(__file__).resolve().parent.parent / ".lake" / "build" / "bin" / "axioma-check"

X, Y, Z = "(var x)", "(var y)", "(var z)"


def run(text, *args):
    proc = subprocess.run([str(BIN), *args], input=text, capture_output=True, text=True, timeout=120)
    return proc.returncode, proc.stdout, proc.stderr


def batch(records):
    """Verdict and full answer line for each record, from one process."""
    out = run("".join(r + "END\n" for r in records), "--batch")[1].splitlines()
    assert len(out) == len(records) + 1, "batch answers do not match the records"
    return [(line.split(" ")[1], line) for line in out[:-1]]


def cert(orig, opt, steps):
    lines = [f"ORIG {orig}", f"OPT {opt}", f"STEPS {len(steps)}"]
    lines += [f"STEP {rule} {direction} {path} | {a} | {b}" for rule, direction, path, a, b in steps]
    return "\n".join(lines) + "\n"


def one(rule, before, after, direction="fwd", path="-"):
    return cert(before, after, [(rule, direction, path, before, after)])


def num(value):
    """Canonical spelling of a finite float."""
    q = Fraction(value)
    if q.denominator == 1 and abs(q.numerator) <= 2**53:
        return f"(int {q.numerator})"
    return f"(rat {q.numerator} {q.denominator})"


# One instance of every rule: name -> (lhs, rhs).
S = "(sin (div x_ y_))".replace("x_", X).replace("y_", Y)
RULES = {
    "add_zero_r": (f"(add {S} (int 0))", S),
    "add_zero_l": (f"(add (int 0) {S})", S),
    "sub_zero_r": (f"(sub {S} (int 0))", S),
    "sub_self": (f"(sub {S} {S})", "(int 0)"),
    "mul_one_r": (f"(mul {S} (int 1))", S),
    "mul_one_l": (f"(mul (int 1) {S})", S),
    "mul_zero_r": (f"(mul {S} (int 0))", "(int 0)"),
    "mul_zero_l": (f"(mul (int 0) {S})", "(int 0)"),
    "add_comm": (f"(add {S} {Y})", f"(add {Y} {S})"),
    "mul_comm": (f"(mul {S} {Y})", f"(mul {Y} {S})"),
    "add_assoc": (f"(add (add {X} {S}) {Y})", f"(add {X} (add {S} {Y}))"),
    "mul_assoc": (f"(mul (mul {X} {S}) {Y})", f"(mul {X} (mul {S} {Y}))"),
    "distrib_l": (f"(mul {S} (add {X} {Y}))", f"(add (mul {S} {X}) (mul {S} {Y}))"),
    "distrib_r": (f"(mul (add {X} {Y}) {S})", f"(add (mul {X} {S}) (mul {Y} {S}))"),
    "neg_neg": (f"(neg (neg {S}))", S),
    "sub_def": (f"(sub {S} {Y})", f"(add {S} (neg {Y}))"),
    "add_neg_self": (f"(add {S} (neg {S}))", "(int 0)"),
    "pow_one": (f"(pow {S} (int 1))", S),
    "pow_two_sq": (f"(pow {S} (int 2))", f"(sq {S})"),
    "sq_def": (f"(sq {S})", f"(mul {S} {S})"),
    "add_same": (f"(add {S} {S})", f"(mul (int 2) {S})"),
    "const_fold": ("(mul (rat 1 2) (rat 3 4))", "(rat 3 8)"),
    "neg_add_dist": (f"(neg (add {S} {Y}))", f"(add (neg {S}) (neg {Y}))"),
    "neg_sub_flip": (f"(neg (sub {S} {Y}))", f"(sub {Y} {S})"),
    "sq_neg": (f"(sq (neg {S}))", f"(sq {S})"),
    "mul_neg_l": (f"(mul (neg {S}) {Y})", f"(neg (mul {S} {Y}))"),
    "mul_neg_r": (f"(mul {S} (neg {Y}))", f"(neg (mul {S} {Y}))"),
    "diff_squares": (f"(sub (sq {S}) (sq {Y}))", f"(mul (sub {S} {Y}) (add {S} {Y}))"),
}

# Contexts with one hole: (template, path of the hole).
UNARY = ["neg", "sq", "sin", "cos", "exp", "ln", "sqrt", "abs"]
BINARY = ["add", "sub", "mul", "div", "min", "max", "rpow"]
CONTEXTS = [(f"({h} @)", "L") for h in UNARY]
CONTEXTS += [(f"({h} @ {Z})", "L") for h in BINARY] + [(f"({h} {Z} @)", "R") for h in BINARY]
CONTEXTS += [("(pow @ (int 5))", "L")]


class AxiomaCheck(unittest.TestCase):
    def accept(self, text):
        code, out, err = run(text)
        self.assertEqual((code, err), (0, ""), text)
        self.assertTrue(out.startswith("AXIOMA_VERIFIED"), text)
        return out

    def reject(self, text):
        code, out, err = run(text)
        self.assertEqual(code, 1, (text, out, err))
        self.assertNotIn("AXIOMA_VERIFIED", out)
        self.assertIn("AXIOMA_REJECTED", err)

    def malformed(self, text):
        code, out, err = run(text)
        self.assertEqual(code, 2, (text, out, err))
        self.assertNotIn("AXIOMA_VERIFIED", out)
        self.assertIn("AXIOMA_PARSE_ERROR", err)

    def test_rule_names(self):
        code, out, _ = run("", "--rules")
        self.assertEqual(code, 0)
        self.assertEqual(sorted(out.split()), sorted(RULES))

    def test_every_rule_in_both_directions(self):
        self.assertEqual(len(RULES), 28)
        for rule, (lhs, rhs) in RULES.items():
            with self.subTest(rule=rule):
                self.accept(one(rule, lhs, rhs))
                self.accept(one(rule, rhs, lhs, "bwd"))
                if rule not in ("add_comm", "mul_comm"):
                    self.reject(one(rule, rhs, lhs))

    def test_every_context(self):
        lhs, rhs = RULES["add_zero_r"]
        records, expected = [], []
        for outer, p in CONTEXTS:
            for inner, q in CONTEXTS:
                a = outer.replace("@", inner.replace("@", lhs))
                b = outer.replace("@", inner.replace("@", rhs))
                for path, verdict in [(p + q, "AXIOMA_VERIFIED"), (p, "AXIOMA_REJECTED"),
                                      (p + q + "R", "AXIOMA_REJECTED")]:
                    records.append(one("add_zero_r", a, b, path=path))
                    expected.append(verdict)
        self.assertEqual([v for v, _ in batch(records)], expected)

    def test_success_output_names_the_verified_pair(self):
        out = self.accept(one("add_zero_r", f"(add {X} (int 0))", X))
        self.assertEqual(
            out.splitlines(),
            ["AXIOMA_VERIFIED (1 formally checked rewrite steps)",
             f"VERIFIED_ORIG (add {X} (int 0))", f"VERIFIED_OPT {X}"])

    def test_constants(self):
        values = [0.1, -0.1, 0.5, 1.5, 1e-12, 1.0000000000001e-12, 5e-324, -5e-324, 2.0**53,
                  -(2.0**53), 2.0**53 + 2, 1e22, 1e300, 1.7976931348623157e308,
                  2.2250738585072014e-308, 3.141592653589793]
        for value in values:
            with self.subTest(value=value):
                self.accept(one("add_zero_r", f"(add {num(value)} (int 0))", num(value)))
        # Distinct constants that agree to twelve decimals stay distinct.
        self.reject(cert(num(1e-13), num(2e-13), []))

    def test_const_fold_is_exact(self):
        self.accept(one("const_fold", f"(add {num(0.5)} {num(0.25)})", num(0.75)))
        self.accept(one("const_fold", f"(sub {num(0.5)} {num(0.5)})", "(int 0)"))
        self.accept(one("const_fold", f"(sq {num(1.5)})", num(2.25)))
        self.accept(one("const_fold", f"(neg {num(0.1)})", num(-0.1)))
        # 0.1 + 0.2 is inexact in binary64: the f64 result is not the exact sum.
        self.reject(one("const_fold", f"(add {num(0.1)} {num(0.2)})", num(0.1 + 0.2)))
        self.reject(one("const_fold", f"(mul {num(0.1)} {num(3.0)})", num(0.1 * 3.0)))
        self.reject(one("const_fold", f"(div (int 1) (int 2))", num(0.5)))
        self.reject(one("const_fold", f"(pow (int 2) (int 3))", "(int 8)"))

    def test_number_spelling(self):
        bad = ["(int 007)", "(int +5)", "(int -0)", "(int 1_000)", "(int 9007199254740993)",
               "(int 9007199254740994)", "(int 1.0)", "(int )", "(int 1 2)", "(rat 2 4)",
               "(rat 1 1)", "(rat 0 1)", "(rat 5 1)", "(rat 1 3)", "(rat 1 -2)", "(rat 1 0)",
               "(rat -0 2)", "(rat 9007199254740993 1)", "(rat 9007199254740993 2)",
               f"(rat 1 {2**1075})", f"(rat {2**1024} 1)", "(num 0.5)", "(rat nan 1)", "(rat inf 1)"]
        for text in bad:
            with self.subTest(number=text):
                self.malformed(cert(text, text, []))

    def test_random_constants(self):
        """The checker accepts exactly the finite binary64 values, in their canonical spelling."""
        rng = random.Random(20260302)
        pairs = []
        for _ in range(1500):
            bits = rng.getrandbits(64)
            value = struct.unpack("d", struct.pack("Q", bits))[0]
            if math.isfinite(value):
                pairs.append(Fraction(value).as_integer_ratio())
            pairs.append((rng.choice([1, -1]) * (rng.getrandbits(rng.randrange(1, 56)) | 1),
                          2 ** rng.randrange(1, 1080)))
            pairs.append((rng.getrandbits(rng.randrange(1, 60)) << rng.randrange(980), 1))
            pairs.append((rng.randrange(-50, 50), rng.randrange(1, 50)))
        expected = []
        for p, q in pairs:
            try:
                representable = Fraction(float(Fraction(p, q))) == Fraction(p, q)
            except OverflowError:
                representable = False
            canonical = math.gcd(p, q) == 1 and (q > 1 or abs(p) > 2**53)
            expected.append("AXIOMA_VERIFIED" if representable and canonical
                            else "AXIOMA_PARSE_ERROR")
        self.assertGreater(min(map(expected.count, set(expected))), 1000)
        records = [cert(f"(rat {p} {q})", f"(rat {p} {q})", []) for p, q in pairs]
        for (p, q), (verdict, _), want in zip(pairs, batch(records), expected):
            self.assertEqual(verdict, want, (p, q))

    def test_bytes_that_are_not_utf8(self):
        """Such names differ in the input, so they must not be read as the same variable."""
        good = cert(X, X, []).encode()
        for a, b in [(b"\xff", b"\xfe"), (b"\xc0\xaf", b"\xc0\xae"), (b"\xed\xa0\x80", b"\xe2")]:
            text = b"ORIG (var %b)\nOPT (var %b)\nSTEPS 0\n" % (a, b)
            with self.subTest(names=(a, b)):
                one_shot = subprocess.run([str(BIN)], input=text, capture_output=True, timeout=120)
                self.assertEqual((one_shot.returncode, one_shot.stdout), (2, b""))
                self.assertIn(b"AXIOMA_PARSE_ERROR", one_shot.stderr)
                many = subprocess.run([str(BIN), "--batch"], input=text + b"END\n" + good + b"END\n",
                                      capture_output=True, timeout=120)
                lines = many.stdout.splitlines()
                self.assertEqual(many.returncode, 2)
                self.assertTrue(lines[0].startswith(b"0 AXIOMA_PARSE_ERROR"), lines[0])
                self.assertEqual(lines[1], b"1 AXIOMA_VERIFIED 0")

    def test_large_input(self):
        """Deep nesting is handled, and an oversized number is refused without being converted."""
        for n in (1000, 100_000):
            deep = "(neg " * n + X + ")" * n
            self.accept(cert(deep, deep, []))
            chain = f"(add {X} " * n + X + ")" * n
            self.accept(cert(chain, chain, []))
            self.malformed(cert("(neg " * n, X, []))
        digits = "9" * 1_000_000
        self.malformed(cert(f"(int {digits})", X, []))
        self.malformed(cert(f"(rat 1 {digits})", X, []))
        self.malformed(f"ORIG {X}\nOPT {X}\nSTEPS {digits}\n")

    def test_powers(self):
        self.accept(cert(f"(pow {X} (int 0))", f"(pow {X} (int 0))", []))
        for text in [f"(pow {X} (int -1))", f"(pow {X} {Y})", f"(pow {X} (sub (int 0) (int 1)))",
                     f"(pow {X} (rat 1 2))", f"(rpow {X} (int 2))", f"(rpow {X} (int 0))"]:
            with self.subTest(power=text):
                self.malformed(cert(text, text, []))
        for exponent in ["(int -1)", "(rat 1 2)", Y]:
            self.accept(cert(f"(rpow {X} {exponent})", f"(rpow {X} {exponent})", []))
        # No rule may treat an uninterpreted power as an interpreted one.
        half = "(rpow (var x) (rat 1 2))"
        self.reject(one("pow_one", half, X))
        self.reject(one("sq_def", half, f"(mul {X} {X})"))

    def test_heads_are_not_simplified(self):
        for before, after in [("(sin (int 0))", "(int 0)"), ("(exp (int 0))", "(int 1)"),
                              ("(ln (int 1))", "(int 0)"), ("(sqrt (int 4))", "(int 2)"),
                              ("(abs (int -3))", "(int 3)"), (f"(div {X} {X})", "(int 1)"),
                              ("(min (int 1) (int 2))", "(int 1)"),
                              (f"(sin {X})", f"(cos {X})"), (f"(min {X} {Y})", f"(max {X} {Y})"),
                              (f"(min {X} {Y})", f"(min {Y} {X})")]:
            for rule in RULES:
                with self.subTest(before=before, rule=rule):
                    self.reject(one(rule, before, after))

    def test_malformed_structure(self):
        good = one("add_zero_r", f"(add {X} (int 0))", X)
        orig, opt, steps, step, _ = good.split("\n")
        self.accept(good)
        self.accept(good + "\n\n")
        self.accept(good[:-1])
        for name, text in {
            "empty": "",
            "duplicate ORIG": "\n".join([orig, opt, steps, step, orig]),
            "duplicate OPT": "\n".join([orig, opt, opt, steps, step]),
            "duplicate STEPS": "\n".join([orig, opt, steps, steps, step]),
            "overriding ORIG": f"ORIG {X}\nOPT (int 0)\nSTEPS 0\nORIG (int 0)\n",
            "overriding OPT": f"ORIG {Y}\nOPT (int 7)\nSTEPS 0\nOPT {Y}\n",
            "missing ORIG": "\n".join([opt, steps, step]),
            "missing OPT": "\n".join([orig, steps, step]),
            "missing STEPS": "\n".join([orig, opt, step]),
            "large count": "\n".join([orig, opt, "STEPS 2", step]),
            "small count": "\n".join([orig, opt, "STEPS 0", step]),
            "text count": "\n".join([orig, opt, "STEPS banana", step]),
            "padded count": "\n".join([orig, opt, "STEPS 01", step]),
            "trailing line": good + "junk\n",
            "interior blank line": "\n".join([orig, "", opt, steps, step]),
            "tab after STEP": good.replace("STEP ", "STEP\t"),
            "unknown rule": good.replace("add_zero_r", "add_zero_q"),
            "unknown direction": good.replace(" fwd ", " forward "),
            "bad path": good.replace(" fwd - ", " fwd X "),
            "empty path": good.replace(" fwd - ", " fwd  "),
            "missing field": good.replace(f" | {X}", ""),
            "extra field": good.rstrip("\n") + f" | {X}\n",
            "carriage returns": good.replace("\n", "\r\n"),
            "unbalanced": cert("(add (var x) (int 0)", X, []),
            "two expressions": cert(f"{X} {Y}", X, []),
            "unknown head": cert("(tan (var x))", "(tan (var x))", []),
            "unary add": cert("(add (var x))", "(add (var x))", []),
            "binary sin": cert(f"(sin {X} {Y})", f"(sin {X} {Y})", []),
            "empty name": cert("(var )", "(var )", []),
            "name )": cert("(var ))", "(var ))", []),
            "name (": cert("(var ()", "(var ()", []),
            "name with |": cert("(var a|b)", "(var a|b)", []),
            "name with NUL": cert("(var a\0b)", "(var a\0b)", []),
            "replacement character": cert("(var \ufffd)", "(var \ufffd)", []),
        }.items():
            with self.subTest(case=name):
                self.malformed(text)

    def test_broken_chains(self):
        a, b = f"(add (mul {X} (int 1)) (int 0))", f"(mul {X} (int 1))"
        steps = [("add_zero_r", "fwd", "-", a, b), ("mul_one_r", "fwd", "-", b, X)]
        self.accept(cert(a, X, steps))
        self.reject(cert(a, X, steps[:1]))
        self.reject(cert(a, X, steps[1:]))
        self.reject(cert(a, X, steps[::-1]))
        self.reject(cert(a, Y, steps))
        self.reject(cert(X, X, steps))
        self.reject(cert(a, X, []))

    def test_batch(self):
        good = one("add_zero_r", f"(add {X} (int 0))", X)
        wrong = one("add_zero_r", f"(add {X} (int 1))", X)
        junk = "ORIG nonsense\n"
        code, out, _ = run("END\n".join([good, wrong, junk, good, ""]), "--batch")
        lines = out.splitlines()
        self.assertEqual(code, 2)
        self.assertEqual(lines[0], "0 AXIOMA_VERIFIED 1")
        self.assertTrue(lines[1].startswith("1 AXIOMA_REJECTED "))
        self.assertTrue(lines[2].startswith("2 AXIOMA_PARSE_ERROR "))
        self.assertEqual(lines[3], "3 AXIOMA_VERIFIED 1")
        self.assertEqual(lines[4], "AXIOMA_BATCH total=4 verified=2 rejected=1 malformed=1")
        self.assertEqual(run("END\n".join([good] * 3 + [""]), "--batch")[0], 0)
        self.assertEqual(run("END\n".join([good, wrong, ""]), "--batch")[0], 1)
        code, out, _ = run(good + "END\n" + good, "--batch")
        self.assertEqual(code, 2)
        self.assertIn("1 AXIOMA_PARSE_ERROR input ends before END", out)
        self.assertEqual(run("", "--bogus")[0], 2)

    def test_batch_answers_before_end_of_input(self):
        good = one("add_zero_r", f"(add {X} (int 0))", X)
        proc = subprocess.Popen([str(BIN), "--batch"], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, text=True)
        watchdog = threading.Timer(30, proc.kill)
        watchdog.start()
        try:
            for i in range(3):
                proc.stdin.write(good + "END\n")
                proc.stdin.flush()
                self.assertEqual(proc.stdout.readline(), f"{i} AXIOMA_VERIFIED 1\n")
            proc.stdin.close()
            self.assertIn("total=3", proc.stdout.readline())
            self.assertEqual(proc.wait(timeout=60), 0)
        finally:
            watchdog.cancel()
            proc.stdout.close()
            proc.kill()
            proc.wait()

    def test_token_mutations(self):
        """No mutation of a valid certificate is accepted unless it is numerically valid."""
        rng = random.Random(20260301)
        tokens = ["x", "y", "0", "1", "2", "add", "sub", "mul", "neg", "sq", "sin", "cos", "div",
                  "min", "fwd", "bwd", "-", "L", "R"] + list(RULES)
        records = []
        for _ in range(4000):
            rule = rng.choice(list(RULES))
            lhs, rhs = RULES[rule]
            outer, p = rng.choice(CONTEXTS)
            text = one(rule, outer.replace("@", lhs), outer.replace("@", rhs), path=p)
            lines = text.splitlines()
            row = rng.randrange(len(lines))
            parts = lines[row].replace("(", "( ").replace(")", " )").split(" ")
            i = rng.randrange(len(parts))
            parts[i] = rng.choice(tokens)
            lines[row] = " ".join(parts).replace("( ", "(").replace(" )", ")")
            records.append("\n".join(lines) + "\n")
        accepted = 0
        for mutant, (verdict, _) in zip(records, batch(records)):
            if verdict == "AXIOMA_VERIFIED":
                accepted += 1
                self.assertTrue(same_value(mutant), mutant)
        self.assertLess(accepted, len(records) // 4)
        self.assertGreater(len(records) - accepted, 0)


def tokens_of(text):
    return text.replace("(", " ( ").replace(")", " ) ").split()


def evaluate(ts, env):
    """Evaluate over the integers modulo a prime, with hash-like functions for the heads."""
    p = 2**61 - 1
    assert ts.pop(0) == "("
    head = ts.pop(0)
    if head in ("int", "var", "rat"):
        args = []
        while ts[0] != ")":
            args.append(ts.pop(0))
        ts.pop(0)
        if head == "var":
            return env.setdefault(args[0], random.Random(args[0]).randrange(p))
        value = int(args[0]) % p
        return value * pow(int(args[1]), p - 2, p) % p if head == "rat" else value
    args = []
    while ts[0] != ")":
        args.append(evaluate(ts, env))
    ts.pop(0)
    a, b = args[0], args[-1]
    table = {"neg": -a, "sq": a * a, "add": a + b, "sub": a - b, "mul": a * b}
    if head in table:
        return table[head] % p
    if head == "pow":
        return pow(a, b, p)
    return random.Random(repr((head, args))).randrange(p)


def same_value(text):
    orig, opt = text.split("\n")[:2]
    return evaluate(tokens_of(orig[5:]), {}) == evaluate(tokens_of(opt[4:]), {})


if __name__ == "__main__":
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-"):
        BIN = Path(sys.argv.pop(1)).resolve()
    if not BIN.exists():
        sys.exit(f"axioma-check not found at {BIN}; run `lake build` in engines/axioma")
    unittest.main()
