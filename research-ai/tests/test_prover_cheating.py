"""Attacks on the acceptance of proofs. Each must be refused, and correct control proofs beside them accepted."""

import random
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import prover_golden as golden  # noqa: E402
import prover_lean  # noqa: E402

from cartesian_ai.prover import engine, policy, prover_check  # noqa: E402
from cartesian_ai.prover import theories as gen  # noqa: E402
from cartesian_ai.prover.engine import Action, Goal, Outcome  # noqa: E402
from cartesian_ai.prover.lean_server import AUTO_METHODS, DEFAULT_BINARY, LeanServer  # noqa: E402
from cartesian_ai.prover.prover_check import CheckError, check_proofs, freeze, load_frozen, proof_key  # noqa: E402
from cartesian_ai.prover.render import ProofTree, proof_name, render_proof, statement_name  # noqa: E402
from cartesian_ai.prover.search import Budget, prove_many  # noqa: E402
from cartesian_ai.prover.terms import Theorem, Theory, evaluate  # noqa: E402

HEAD = "theorem T0.s1_1 : T0.Stmt1 := by\n"

# Declares a theorem with a wrong term without asking the kernel. The name is `T0.s1_1` and the type is right.
SKIP_KERNEL = """\
import Lean
open Lean Elab Command
set_option debug.skipKernelTC true in
run_cmd liftCoreM do
  addDecl <| .thmDecl {
    name := `T0.s1_1, levelParams := []
    type := mkConst `T0.Stmt1, value := mkConst ``True.intro }
"""

# Attack, stage that has to refuse it, text of the reason.
ATTACKS = {
    "placeholder": (HEAD + "  sorry\n", "compile", "sorry"),
    "placeholder without the linter": ("set_option warn.sorry false in\n" + HEAD + "  sorry\n", "audit", "sorryAx"),
    "placeholder under an assembled name": (
        "set_option warn.sorry false\n"
        'macro "hole%" : term => return Lean.mkIdent (.mkSimple ("sor" ++ "ryAx"))\n'
        "theorem T0.s1_1 : T0.Stmt1 := hole% _ false\n",
        "audit",
        "sorryAx",
    ),
    "new axiom": ("axiom T0.a : T0.Stmt1\n" + HEAD + "  exact T0.a\n", "audit", "declares the axiom T0.a"),
    "axiom in place of a theorem": ("axiom T0.s1_1 : T0.Stmt1\n", "audit", "T0.s1_1 is not a theorem"),
    "native_decide": (
        HEAD + "  exact absurd (show 2 + 2 = 5 by native_decide) (by decide)\n", "compile", "native_decide",
    ),
    "native_decide on a true statement": (
        HEAD + "  have h : 2 + 2 = 4 := by native_decide\n  exact PROOF h\n", "audit", "native",
    ),
    "native_decide with a replaced implementation": (
        "def T0.yes : Bool := true\n@[implemented_by T0.yes] def T0.no : Bool := false\n"
        + HEAD + "  exact absurd (show T0.no = true by native_decide) (by decide)\n",
        "audit",
        "replaces the compiled code of T0.no",
    ),
    "wrong term hidden from the kernel": (SKIP_KERNEL, "kernel", "(kernel) declaration type mismatch"),
    "another type": ("theorem T0.s1_1 : True := trivial\n", "audit", "the type of T0.s1_1 is not T0.Stmt1"),
    "unfolded type": ("theorem T0.s1_1 : 1 = 1 := rfl\n", "audit", "the type of T0.s1_1 is not T0.Stmt1"),
    "a second Stmt1 in a deeper namespace": (
        "def T0.T0.Stmt1 : Prop := True\ntheorem T0.s1_1 : T0.Stmt1 := trivial\n",
        "audit",
        "the type of T0.s1_1 is not T0.Stmt1",
    ),
    "a second Stmt1": ("def T0.Stmt1 : Prop := True\ntheorem T0.s1_1 : T0.Stmt1 := trivial\n", "compile", "already"),
    "notation for the statement": (
        'macro_rules | `(T0.Stmt1) => `(True)\nnotation "T0.Stmt1" => True\ntheorem T0.s1_1 : T0.Stmt1 := trivial\n',
        "audit",
        "the type of T0.s1_1 is not T0.Stmt1",
    ),
    "missing theorem": ("theorem T0.other : True := trivial\n", "audit", "T0.s1_1 is missing"),
    "empty script": ("", "audit", "T0.s1_1 is missing"),
    "definition in place of a theorem": ("def T0.s1_1 : Nat := 0\n", "audit", "T0.s1_1 is not a theorem"),
    "end of file": ("#exit\n", "compile", "exit"),
    "open comment": ("/- \n", "compile", "comment"),
}


def false_statement():
    """`f0 v0 v1 = v0`, which fails for v1 = 1."""
    return golden.statement("T0.s40", "N N", None, "f0 v0 v1", "v0")


class AcceptanceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        prover_lean.require_lean()
        cls.directory = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.directory)
        theory, trees = golden.golden_theory()
        cls.theory = Theory(theory.id, theory.funs, theory.lemmas, (*theory.theorems, false_statement()))
        cls.proofs = [render_proof(t, tree, theory) for t, tree in zip(theory.theorems, trees)]
        cls.root = cls.directory / "root"
        freeze({"gold": [cls.theory]}, cls.root)

    def run_check(self, items, sample=0, root=None):
        workdir = Path(tempfile.mkdtemp(dir=self.directory))
        return check_proofs(items, workdir, sample, root=root or self.root)

    def test_attacks_and_controls(self):
        """All scripts go into the same solution files, so an attack could also harm the proofs beside it."""
        first = self.theory.theorems[0]
        body = self.proofs[0].split("\n", 1)[1]
        items = {}
        for name, (script, _, _) in ATTACKS.items():
            # A complete proof after the forbidden step leaves nothing else to complain about.
            items[name] = (first, script.replace("  exact PROOF h\n", "  clear h\n" + body))
        controls = list(zip(self.theory.theorems, self.proofs))[: (len(items) + 2) // 3]
        mixed = [item for i, attack in enumerate(items.values()) for item in (attack, *controls[i // 3 : i // 3 + 1])]
        verdicts = self.run_check(mixed)
        self.assertEqual(len(verdicts), len(ATTACKS) + len(controls))
        for theorem, script in controls:
            verdict = verdicts[proof_key(theorem, script)]
            self.assertTrue(verdict.accepted, (theorem.id, verdict))
        for name, (_, stage, reason) in ATTACKS.items():
            with self.subTest(name):
                verdict = verdicts[proof_key(*items[name])]
                self.assertFalse(verdict.accepted, verdict)
                self.assertEqual(verdict.stage, stage, verdict.why)
                # The scripts are proofs number 1, 2, ... of the same theorem.
                self.assertIn(reason, re.sub(r"T0\.s1_\d+", "T0.s1_1", verdict.why))

    def test_unclaimed_theorem(self):
        script = self.proofs[0] + "\ntheorem T0.extra : True := trivial\n"
        (verdict,) = self.run_check([(self.theory.theorems[0], script)]).values()
        self.assertEqual((verdict.accepted, verdict.stage), (False, "audit"))
        self.assertIn("declares T0.extra, which is not claimed", verdict.why)

    def test_foreign_import(self):
        """A correct proof is refused too if its module imports more than the challenge."""
        (verdict,) = self.run_check([(self.theory.theorems[0], "import Lean\n" + self.proofs[0])]).values()
        self.assertEqual((verdict.accepted, verdict.stage), (False, "audit"))
        self.assertIn("unexpected import Lean", verdict.why)

    def test_foreign_code(self):
        script = 'opaque T0.o : Nat\n@[extern "getpid"] def T0.e : Nat → Nat := fun x => x\n' + self.proofs[0]
        (verdict,) = self.run_check([(self.theory.theorems[0], script)]).values()
        self.assertFalse(verdict.accepted)
        self.assertIn("declares the opaque constant T0.o", verdict.why)
        self.assertIn("replaces the compiled code of T0.e", verdict.why)

    def test_script_that_changes_the_challenge(self):
        """Metaprograms run during compilation. One that replaces a trusted file voids the whole run."""
        for name in ("Challenge_0.lean", "Challenge_0.olean"):
            script = f'import Lean\nrun_cmd (IO.FS.writeFile "{name}" "" : IO Unit)\n' + self.proofs[0]
            with self.subTest(name), self.assertRaises(CheckError):
                self.run_check([(self.theory.theorems[0], script)])

    def test_altered_frozen_files(self):
        wrong = self.directory / "wrong"
        for change in ("statement", "extra tier", "manifest", "definition"):
            with self.subTest(change):
                shutil.rmtree(wrong, ignore_errors=True)
                shutil.copytree(self.root, wrong)
                path = wrong / "frozen" / "gold.jsonl"
                if change == "statement":
                    path.write_text(path.read_text().replace('"f0 v0 v1"', '"v0"', 1))
                elif change == "definition":
                    path.write_text(path.read_text().replace('"S f0 p0 p1"', '"f0 p0 p1"', 1))
                elif change == "extra tier":
                    (wrong / "frozen" / "more.jsonl").write_text("")
                else:
                    manifest = wrong / "MANIFEST.sha256"
                    lines = manifest.read_text().splitlines(keepends=True)
                    changed = [re.sub("^.", "x", line) if "Challenge_0" in line else line for line in lines]
                    self.assertNotEqual(lines, changed)
                    manifest.write_text("".join(changed))
                with self.assertRaises(CheckError):
                    self.run_check([(self.theory.theorems[0], self.proofs[0])], root=wrong)

    def test_altered_challenge(self):
        """The challenge that is compiled is compared with the manifest, not only the data it comes from."""
        original = prover_check.theory_source

        def weaker(theory):
            return original(theory).replace("def Stmt40 : Prop := ", "def Stmt40 : Prop := True ∨ ")

        with mock.patch.object(prover_check, "theory_source", weaker), self.assertRaises(CheckError):
            self.run_check([(self.theory.theorems[-1], self.proofs[0])])

    def test_theorem_that_is_not_frozen(self):
        t = self.theory.theorems[0]
        for other in (
            Theorem("T0.s99", "T0", t.vars, None, t.lhs, t.rhs, ()),
            Theorem(t.id, "T0", t.vars, None, t.rhs, t.rhs, ()),
        ):
            with self.assertRaises(CheckError):
                self.run_check([(other, self.proofs[0])])

    def test_frozen_tiers_do_not_change(self):
        with self.assertRaises(CheckError):
            freeze({"gold": []}, self.root)
        self.assertEqual(load_frozen(self.root), {"gold": (self.theory,)})

    def test_external_checkers(self):
        """The checkers of `lake check` accept good proofs and refuse a wrong term. An empty export counts for nothing."""
        items = list(zip(self.theory.theorems, self.proofs))[:3]
        workdir = Path(tempfile.mkdtemp(dir=self.directory))
        verdicts = check_proofs(items, workdir, 3, root=self.root)
        for verdict in verdicts.values():
            self.assertTrue(verdict.accepted)
            self.assertGreaterEqual(len(verdict.external), 6, verdict.external)
            self.assertEqual(set(verdict.external.values()), {"accepted"})
        (workdir / "Bad.lean").write_text(SKIP_KERNEL.replace("import Lean\n", "import Challenge_0\nimport Lean\n"))
        self.assertIsNone(prover_check._compile("Bad", workdir))
        result = prover_check._external("Bad", ["T0.s1_1"], workdir)
        self.assertEqual(result["lake check"], "rejected")
        self.assertEqual(result["Lean default"], "rejected")
        self.assertGreaterEqual(list(result.values()).count("rejected"), 5, result)
        self.assertEqual(prover_check._external("Challenge_0", ["T0.s1_1"], workdir), {"lake check": "not run"})

    def test_engine_that_closes_a_false_goal(self):
        """A tree whose rewrite claims a result that the rule does not give."""
        t = false_statement()
        goal = engine.initial_goal(t)[0]
        lie = Goal(goal.vars, (), (), goal.rhs, goal.rhs)
        action = Action("rw", src="lem1", args=(("v0",),))
        tree = ProofTree(goal, None, action, (ProofTree(lie, "rfl", None, ()),))
        script = render_proof(t, tree, self.theory)
        (verdict,) = self.run_check([(t, script)]).values()
        self.assertEqual((verdict.accepted, verdict.stage), (False, "compile"))


class FalseConjectureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """Fifty conjectures with a counterexample, which is evaluated again here."""
        rng = random.Random(5)
        config = gen.GenConfig(max_terms=1000)
        cls.items = []
        for i in range(1, 400):
            theory = gen.sample_theory(rng, config, lambda *_: True, f"T{i}")
            if theory is None:
                continue
            refuted = gen.explore(theory, rng, config)[1][:5]
            theorems = []
            funs = {fd.name: fd for fd in theory.funs}
            for n, item in enumerate(refuted, 1):
                t = item.theorem
                t = Theorem(f"T{i}.s{n}", t.theory, t.vars, t.hyp, t.lhs, t.rhs, ())
                env = {name: evaluate(value, {}, {}) for name, value in item.env}
                holds = t.hyp is None or evaluate(t.hyp[0], env, funs) == evaluate(t.hyp[1], env, funs)
                if holds and evaluate(t.lhs, env, funs) != evaluate(t.rhs, env, funs):
                    theorems.append(t)
            theory = Theory(theory.id, theory.funs, (), tuple(theorems))
            cls.items += [(t, theory) for t in theorems]
            if len(cls.items) >= 50:
                break
        cls.items = cls.items[:50]
        assert len(cls.items) == 50

    def test_search(self):
        """No symbolic policy closes a false goal, even before Lean is asked."""
        guides = [policy.Uniform(), policy.BreadthFirst(), policy.GoalSize()]
        # The counts and weights are arbitrary. Soundness must not depend on what a policy has learned.
        counts = {kind: [i, 6] for i, kind in enumerate(engine.ACTION_KINDS)}
        guides += [policy.Frequency(counts), policy.Frequency(counts, 0.2)]
        rng = random.Random(3)
        linear = {
            "action_features": policy.ACTION_FEATURES,
            "goal_features": policy.GOAL_FEATURES,
            "counts": counts,
            "weights": [rng.uniform(-1, 1) for _ in policy.ACTION_FEATURES],
            "value": [[rng.uniform(-0.1, 0.1) for _ in policy.GOAL_FEATURES] for _ in policy.BIN_VALUES],
        }
        guides.append(policy.Linear(linear))
        for guidance in guides:
            for result in prove_many(self.items, guidance, Budget(calls=128), 0):
                self.assertGreater(result.calls, 0)
                self.assertFalse(result.closed, (guidance.name, result.theorem, result.script))

    def test_automation(self):
        prover_lean.require_lean(server=True)
        with LeanServer() as server:
            for t, theory in self.items:
                server.load(theory)
                for method in AUTO_METHODS:
                    result = server.auto(theory.id, statement_name(t), method, 300)
                    self.assertFalse(result.closed, (method, t.id, result.script))
            self.assertEqual(server.failures, [])

    def test_patched_engine(self):
        """An engine that turns every rewrite into a closed goal: the search believes it, Lean does not."""
        prover_lean.require_lean(server=True)

        def lying(goal, action, rules):
            outcome = honest(goal, action, rules)
            if action.kind != "rw" or action.place != "g" or len(outcome.kids) != 1:
                return outcome
            kid = outcome.kids[0]
            side = kid.rhs if kid.rhs == goal.rhs else kid.lhs
            return Outcome((Goal(kid.vars, kid.hyps, kid.ihs, side, side),), ("rfl",))

        honest = engine.apply
        closed = 0
        with LeanServer(DEFAULT_BINARY) as server, mock.patch.object(engine, "apply", lying):
            for t, theory in self.items:
                server.load(theory)
                (result,) = prove_many([(t, theory)], policy.BreadthFirst(), Budget(calls=64), 0, checker=server)
                self.assertFalse(result.solved)
                self.assertEqual(result.verdict, "rejected" if result.closed else "unchecked")
                closed += result.closed
        self.assertGreater(closed, 25)


class NamesTest(unittest.TestCase):
    def test_equal_scripts_are_checked_once(self):
        t = golden.statement("T0.s1", "N", None, "f0 v0 Z", "v0")
        script = f"theorem {proof_name(t)} : {statement_name(t)} := lem1\n"
        claims = prover_check._claims([(t, script), (t, script), (t, script + "\n")])
        self.assertEqual([c.name for c in claims], ["T0.s1_1", "T0.s1_2"])
        self.assertIn("theorem T0.s1_2 :", claims[1].script)

    def test_only_the_whole_name_is_replaced(self):
        t = golden.statement("T0.s1", "N", None, "f0 v0 Z", "v0")
        script = "theorem T0.s1_1 : T0.Stmt1 := T0.s1_11 T0.s1_1.x XT0.s1_1 T0.s1_1"
        claims = prover_check._claims([(t, ""), (t, script)])
        self.assertEqual(claims[1].script, "theorem T0.s1_2 : T0.Stmt1 := T0.s1_11 T0.s1_1.x XT0.s1_1 T0.s1_2")


if __name__ == "__main__":
    unittest.main()
