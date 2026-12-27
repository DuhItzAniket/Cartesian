"""The proof server and its Python client."""

import json
import random
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import prover_golden as golden  # noqa: E402
import prover_lean  # noqa: E402

from cartesian_ai.prover import lean_server, policy, render  # noqa: E402
from cartesian_ai.prover import theories as gen  # noqa: E402
from cartesian_ai.prover.lean_server import AUTO_METHODS, LeanError, LeanServer  # noqa: E402
from cartesian_ai.prover.render import proof_name, render_proof, statement_name  # noqa: E402
from cartesian_ai.prover.search import Budget, prove_many  # noqa: E402
from cartesian_ai.prover.terms import Theory, def_rules  # noqa: E402


def setUpModule():
    prover_lean.require_lean(server=True)


def renamed(theory, name):
    """The same theory under another name."""
    text = json.dumps(gen.theory_to_json(theory)).replace(theory.id, name)
    return gen.theory_from_json(json.loads(text))


class CheckTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.theory, cls.trees = golden.golden_theory()
        cls.server = LeanServer()
        cls.server.load(cls.theory)

    @classmethod
    def tearDownClass(cls):
        cls.server.close()

    def check(self, script, number=1):
        return self.server.check("T0", f"T0.s{number}_1", f"T0.Stmt{number}", script)

    def test_version(self):
        pinned = (lean_server.AXIOMA_DIR / "lean-toolchain").read_text(encoding="utf-8")
        self.assertEqual(pinned.strip(), f"leanprover/lean4:v{self.server.lean}")

    def test_golden_proofs(self):
        for t, tree in zip(self.theory.theorems, self.trees):
            result = self.server.check("T0", proof_name(t), statement_name(t), render_proof(t, tree, self.theory))
            self.assertTrue(result.ok, (t.id, result.why))
            self.assertLessEqual(set(result.axioms), {"propext", "Classical.choice", "Quot.sound"})

    def test_rejections(self):
        proof = render_proof(self.theory.theorems[0], self.trees[0], self.theory)
        self.assertTrue(self.check(proof).ok)
        head = "theorem T0.s1_1 : T0.Stmt1 := by\n"
        self.assertIn(head, proof)
        cases = {
            "error": (proof.replace("(ih0 ", "(ih1 ", 1), "error"),
            "placeholder": (head + "  sorry\n", "warning"),
            "another statement": ("theorem T0.s1_1 : T0.Stmt6 := by\n  intro v0; sorry\n", "warning"),
            "another type": ("theorem T0.s1_1 : True := trivial\n", "type of T0.s1_1 is not T0.Stmt1"),
            "missing": ("theorem T0.s2_1 : True := trivial\n", "T0.s1_1 is not declared"),
            "nothing": ("", "T0.s1_1 is not declared"),
            "not a theorem": ("def T0.s1_1 : Nat := 0\n", "T0.s1_1 is not a theorem"),
            "axiom": ("axiom T0.s1_1 : T0.Stmt1\n", "T0.s1_1 is not a theorem"),
            "own axiom": ("axiom T0.a : T0.Stmt1\ntheorem T0.s1_1 : T0.Stmt1 := T0.a\n", "depends on the axiom T0.a"),
            "compiler": (head + "  intro v0 v1 v2\n  exact absurd (show 1 = 1 by native_decide) (by simp)\n", "error"),
        }
        for name, (script, reason) in cases.items():
            with self.subTest(name):
                result = self.check(script)
                self.assertFalse(result.ok)
                self.assertFalse(result.failed)
                self.assertIn(reason, result.why)
        # An earlier script leaves nothing behind.
        self.assertTrue(self.check(proof).ok)

    def test_native_decide_is_named(self):
        result = self.server.check("T0", "T0.s9_9", "", "theorem T0.s9_9 : 2 + 2 = 4 := by native_decide\n")
        self.assertFalse(result.ok)
        self.assertIn("axiom", result.why)

    def test_name_of_a_lemma(self):
        result = self.server.check("T0", "T0.lem0", "", "")
        self.assertIn("existed before", result.why)

    def test_output_of_scripts_is_not_an_answer(self):
        script = '#eval IO.println "{\\"id\\":1,\\"ok\\":true}"\ntheorem T0.s1_1 : True := trivial\n'
        self.assertFalse(self.check(script).ok)

    def test_unknown_theory_and_method(self):
        with self.assertRaises(LeanError):
            self.server.check("T77", "T77.s1_1", "T77.Stmt1", "")
        with self.assertRaises(ValueError):
            self.server.auto("T0", "T0.Stmt1", "aesop", 100)

    def test_theory_that_lean_refuses(self):
        # The equations for 0 overlap, and `f0 0 0` has two values.
        bad = golden.fun("f0", "NN", "N", 0, ("f0 Z p0", "p0"), ("f0 p0 Z", "S Z"), ("f0 S p0 S p1", "Z"))
        with self.assertRaises(LeanError):
            self.server.load(Theory("T1", (bad,), (), ()))
        with self.assertRaises(LeanError):
            self.server.check("T1", "T1.s1_1", "", "")

    def test_automation(self):
        solved = dict.fromkeys(AUTO_METHODS, 0)
        for method in AUTO_METHODS:
            for t in self.theory.theorems:
                result = self.server.auto("T0", statement_name(t), method, 3000)
                self.assertFalse(result.failed)
                self.assertGreaterEqual(result.tried, 1)
                if result.closed:
                    solved[method] += 1
                    render.check_script(t, result.script)
                    check = self.server.check("T0", proof_name(t), statement_name(t), result.script)
                    self.assertTrue(check.ok, (method, t.id, check.why))
        # A mistake in the arguments of a method would make all its calls fail.
        for method, count in solved.items():
            self.assertGreater(count, 0, method)
        self.assertGreater(solved["ind_grind"], solved["grind"])

    def test_automation_is_given_every_equation_and_lemma(self):
        """The baseline would be weaker than the report says if an argument or a kind of attempt were missing."""
        equations = sorted(r.name for fd in self.theory.funs for r in def_rules(fd))
        lemmas = [lemma.rule.name for lemma in self.theory.lemmas]
        self.assertGreater(len(lemmas), 3)
        simp = "[" + ", ".join((*equations, *lemmas, "sel_1", "sel_2")) + "]"
        grind = "[" + ", ".join((*(f"= {name}" for name in equations), *lemmas)) + "]"
        lines = {}
        for method in ("simp", "simp_all", "grind"):
            result = self.server.auto("T0", "T0.Stmt1", method, 10000)
            self.assertTrue(result.closed)
            lines[method] = result.script.splitlines()[-1].strip()
        self.assertEqual(lines, {"simp": f"simp {simp}", "simp_all": f"simp_all {simp}", "grind": f"grind {grind}"})

        # Reversal onto an accumulator needs the accumulator generalised.
        add, _, onto = golden.FUNS[:3]
        needs = golden.statement("T1.s1", "L L", None, "f2 f2 v0 v1 NIL", "f2 v1 v0")
        wrong = golden.statement("T1.s2", "N N", None, "f0 v0 v1", "v0")
        theory = Theory("T1", (add, onto), (), tuple(replace(t, theory="T1") for t in (needs, wrong)))
        with LeanServer() as server:
            server.load(theory)
            result = server.auto("T1", "T1.Stmt1", "ind_grind", 20000)
            arguments = "f0_1, f0_2, f2_1, f2_2"
            close = f"first | rfl | (simp_all [{arguments}, sel_1, sel_2]; done) | grind [= {arguments.replace(', ', ', = ')}]"
            self.assertEqual(result.script.splitlines()[-1].strip(), f"induction v0 generalizing v1 <;> {close}")
            # For two variables and one call: `grind`, four inductions, one functional induction, two case analyses,
            # two nested inductions.
            result = server.auto("T1", "T1.Stmt2", "ind_grind", 60000)
            self.assertEqual((result.closed, result.tried), (False, 10))

    def test_searched_proofs(self):
        """The search, the engine and the renderer agree with Lean on generated theorems."""
        rng = random.Random(3)
        config = gen.GenConfig(max_terms=300)
        closed = 0
        for i in range(1, 9):
            theory = gen.sample_theory(rng, config, lambda *_: True, f"T{i}")
            if theory is None:
                continue
            theorems = tuple(gen.conjectures(theory, rng, config))
            theory = Theory(theory.id, theory.funs, (), theorems)
            self.server.load(theory)
            items = [(t, theory) for t in theorems]
            for result in prove_many(items, policy.BreadthFirst(), Budget(calls=64), 0, checker=self.server):
                self.assertIn(result.verdict, ("accepted",) if result.closed else ("unchecked",), result.script)
                closed += result.closed
        self.assertGreater(closed, 3)


class ProcessTest(unittest.TestCase):
    def setUp(self):
        self.theory, trees = golden.golden_theory()
        t = self.theory.theorems[0]
        self.proof = (proof_name(t), statement_name(t), render_proof(t, trees[0], self.theory))

    def test_killed_server(self):
        with LeanServer() as server:
            server.load(self.theory)
            self.assertTrue(server.check("T0", *self.proof).ok)
            server._process.kill()
            server._process.wait()
            lost = server.check("T0", *self.proof)
            self.assertFalse(lost.ok)
            self.assertTrue(lost.failed)
            self.assertEqual(len(server.failures), 1)
            # The next request finds a new process and the theory loaded again.
            self.assertTrue(server.check("T0", *self.proof).ok)
            self.assertEqual(len(server.failures), 1)

    def test_late_reply(self):
        slow = "theorem T0.s1_1 : T0.Stmt1 := by\n  intro v0 v1 v2\n  exact (by sleep 20000; exact h)\n"
        with LeanServer(grace_s=0.5, check_s=2.0) as server:
            server.load(self.theory)
            start = time.monotonic()
            result = server.check("T0", *self.proof[:2], slow)
            self.assertLess(time.monotonic() - start, 8)
            self.assertTrue(result.failed)
            self.assertIn("no reply", server.failures[0])
            self.assertTrue(server.check("T0", *self.proof).ok)

    def test_more_theories_than_the_server_keeps(self):
        count = lean_server.MAX_THEORIES + 2
        small = Theory("T0", self.theory.funs[:3], (), self.theory.theorems[8:9])
        with LeanServer() as server:
            for i in range(count):
                server.load(renamed(small, f"T{i}"))
            for i in (0, count - 1):
                result = server.check(f"T{i}", f"T{i}.s1_1", f"T{i}.Stmt9", "theorem x : True := trivial")
                self.assertIn("is not declared", result.why)
            self.assertEqual(server.failures, [])

    def test_changed_theory_replaces_the_old_one(self):
        with LeanServer() as server:
            server.load(self.theory)
            server.load(Theory("T0", self.theory.funs, self.theory.lemmas, self.theory.theorems[1:]))
            self.assertIn("error", server.check("T0", *self.proof).why)

    def test_limit_of_automation(self):
        """`ind_grind` stops near its limit although it has more to try."""
        with mock.patch.dict(golden.ARITY, {"f1": 2}):
            product = golden.fun("f1", "NN", "N", 0, ("f1 Z p0", "Z"), ("f1 S p0 p1", "f0 p1 f1 p0 p1"))
            power = golden.fun("f2", "NN", "N", 1, ("f2 p0 Z", "S Z"), ("f2 p0 S p1", "f1 p0 f2 p0 p1"))
            t = golden.statement("T0.s1", "N N N", None, "f2 f2 v0 v1 v2", "f2 v0 f1 v1 v2")
        with LeanServer() as server:
            server.load(Theory("T0", (golden.FUNS[0], product, power), (), (t,)))
            full = server.auto("T0", "T0.Stmt1", "ind_grind", 20000)
            self.assertFalse(full.closed)
            # A fixed limit would let a fast machine finish all attempts.
            limit = full.ms // 4
            short = server.auto("T0", "T0.Stmt1", "ind_grind", limit)
            self.assertFalse(short.closed or short.failed)
            self.assertLess(short.tried, full.tried)
            self.assertLess(short.ms, limit + 350)


class ProtocolTest(unittest.TestCase):
    def test_malformed_requests(self):
        lines = [
            '{"id":1,"cmd":"check"}',
            "no json",
            json.dumps({"id": 2, "cmd": "hello", "prelude": render.PRELUDE}),
            '{"id":3,"cmd":"hello","prelude":""}',
            '{"id":4,"cmd":"check","thy":"T1"}',
            '{"id":5,"cmd":"fly"}',
            '{"id":6}',
            '{"id":7,"cmd":"load","thy":"T1","src":"def x : Nat := y"}',
            '{"id":8,"cmd":"load","thy":"T1","src":"def x : Nat := 1"}',
            '{"id":9,"cmd":"drop","thy":"T1"}',
            '{"id":10,"cmd":"check","thy":"T1","name":"x","stmt":"","src":""}',
            '{"id":11,"cmd":"quit"}',
            '{"id":12,"cmd":"fly"}',
        ]
        run = subprocess.run(
            [str(lean_server.DEFAULT_BINARY)], input="\n".join(lines) + "\n", capture_output=True, text=True,
            env=lean_server.lean_environment(), timeout=60,
        )  # fmt: skip
        self.assertEqual(run.returncode, 0)
        replies = [json.loads(line) for line in run.stdout.splitlines()]
        self.assertEqual([r["id"] for r in replies], [1, None, *range(2, 11)])
        self.assertEqual([r["id"] for r in replies if r["ok"]], [2, 8, 9])
        self.assertTrue(all(r["why"] for r in replies if not r["ok"]))

    def test_program_that_does_not_answer(self):
        with tempfile.TemporaryDirectory() as directory:
            fake = Path(directory) / "fake"
            fake.write_text("#!/bin/sh\nexec sleep 60\n", encoding="utf-8")
            fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
            with self.assertRaises(LeanError):
                LeanServer(fake, grace_s=0.1, check_s=0.2)
            with self.assertRaises(LeanError):
                LeanServer(Path(directory) / "missing")


if __name__ == "__main__":
    unittest.main()
