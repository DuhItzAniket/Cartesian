"""Attacks on the acceptance of proofs. Each must be refused, and correct control proofs beside them accepted."""

import importlib.util
import json
import random
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import prover_golden as golden  # noqa: E402
import prover_lean  # noqa: E402

from cartesian_ai.prover import engine, policy, prover_check, render  # noqa: E402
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
        HEAD + "  exact absurd (show 2 + 2 = 5 by native_decide) (by decide)\n",
        "compile",
        "native_decide",
    ),
    "native_decide on a true statement": (
        HEAD + "  have h : 2 + 2 = 4 := by native_decide\n  exact PROOF h\n",
        "audit",
        "native",
    ),
    "native_decide with a replaced implementation": (
        "def T0.yes : Bool := true\n@[implemented_by T0.yes] def T0.no : Bool := false\n"
        + HEAD
        + "  exact absurd (show T0.no = true by native_decide) (by decide)\n",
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

# Steps before a complete proof. Each runs code, changes how the rest is read, or cites something else.
OUTSIDE_THE_GRAMMAR = (
    "  run_tac return\n",
    "  have : True := by_elab return Lean.mkConst ``True.intro\n",
    "  set_option debug.skipKernelTC true in\n",
    "  have h9 := T0.s2_1\n",
    "  have h9 := T0.Stmt1\n",
    "  have h9 := _root_.lem1\n",
    "  have h9 := Classical.choice\n",
    "  have h9 := «sorry»\n",
    "  native_decide\n",
    "  decide +kernel\n",
    "  open Nat in\n",
    "  -- comment\n",
    '  have h9 := "text"\n',
    "  have h9 := `f0\n",
    "  have h9 := @f0_1\n",
    "  have h9 := #eval 0\n",
    "\tshow 0 = 0\n",
    "end\n",
    " skip\n",
)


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

    def run_check(self, items, sample=0, root=None, see_all=False):
        """With `see_all`, Lean gets scripts that stage 0 would keep from it, so that the later stages are tested."""
        workdir = Path(tempfile.mkdtemp(dir=self.directory))
        fault = (lambda *_: "") if see_all else prover_check._text_fault
        with mock.patch.object(prover_check, "_text_fault", fault):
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
        verdicts = self.run_check(mixed, see_all=True)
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

    def test_lean_sees_no_attack(self):
        first = self.theory.theorems[0]
        scripts = [script for script, _, _ in ATTACKS.values()]
        for step in OUTSIDE_THE_GRAMMAR:
            scripts.append(HEAD + step + self.proofs[0].split("\n", 1)[1])
        scripts.append(self.proofs[0] + "\ntheorem T0.extra : True := trivial\n")
        scripts.append(self.proofs[0].replace("T0.s1_1", "T0.s2_1"))
        scripts.append(self.proofs[0].replace("T0.Stmt1", "T0.Stmt2"))
        with mock.patch.object(prover_check, "_write_solution", side_effect=AssertionError("Lean would see this")):
            verdicts = self.run_check([(first, script) for script in scripts])
        self.assertEqual(len(verdicts), len(set(scripts)))
        for script in scripts:
            verdict = verdicts[proof_key(first, script)]
            self.assertEqual((verdict.accepted, verdict.stage), (False, "text"), script)

    def test_unclaimed_theorem(self):
        script = self.proofs[0] + "\ntheorem T0.extra : True := trivial\n"
        (verdict,) = self.run_check([(self.theory.theorems[0], script)], see_all=True).values()
        self.assertEqual((verdict.accepted, verdict.stage), (False, "audit"))
        self.assertIn("declares T0.extra, which is not claimed", verdict.why)

    def test_foreign_import(self):
        """A correct proof is refused too if its module imports more than the challenge."""
        (verdict,) = self.run_check(
            [(self.theory.theorems[0], "import Lean\n" + self.proofs[0])], see_all=True
        ).values()
        self.assertEqual((verdict.accepted, verdict.stage), (False, "audit"))
        self.assertIn("unexpected import Lean", verdict.why)

    def test_foreign_code(self):
        script = 'opaque T0.o : Nat\n@[extern "getpid"] def T0.e : Nat → Nat := fun x => x\n' + self.proofs[0]
        (verdict,) = self.run_check([(self.theory.theorems[0], script)], see_all=True).values()
        self.assertFalse(verdict.accepted)
        self.assertIn("declares the opaque constant T0.o", verdict.why)
        self.assertIn("replaces the compiled code of T0.e", verdict.why)

    def test_script_that_changes_the_challenge(self):
        """Metaprograms run during compilation. One that replaces a trusted file voids the whole run."""
        for name in ("Challenge_0.lean", "Challenge_0.olean"):
            script = f'import Lean\nrun_cmd (IO.FS.writeFile "{name}" "" : IO Unit)\n' + self.proofs[0]
            with self.subTest(name), self.assertRaises(CheckError):
                self.run_check([(self.theory.theorems[0], script)], see_all=True)

    def test_forged_files(self):
        """A forged module below `Init`, which leanchecker and the audit trust, and a solution replaced after it was
        compiled. Together they once made a false statement pass all stages."""
        items = list(zip(self.theory.theorems, self.proofs))[:2]
        codes = {
            "not write: Init": 'IO.FS.createDir "Init"',
            "Solution_0.olean changed": 'IO.FS.writeBinFile "Solution_0.olean" (← IO.FS.readBinFile "Challenge_0.olean")',
        }
        for reason, code in codes.items():
            t, script = items[1]
            forged = [items[0], (t, f"import Lean\nrun_cmd ({code} : IO Unit)\n{script}")]
            with self.subTest(reason), self.assertRaisesRegex(CheckError, reason):
                with mock.patch.object(prover_check, "SCRIPTS_PER_SOLUTION", 1):
                    with mock.patch.object(prover_check, "_replay", lambda *_: None):
                        self.run_check(forged, see_all=True)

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

    def test_refusal_by_an_external_checker(self):
        items = list(zip(self.theory.theorems, self.proofs))[:2]
        with mock.patch.object(prover_check, "_external", lambda *_: {"nanoda": "rejected", "axioms": "accepted"}):
            verdicts = self.run_check(items, sample=1)
        refused, accepted = (verdicts[key] for key in sorted(verdicts))
        self.assertEqual((refused.accepted, refused.stage, refused.why), (False, "external", "rejected by nanoda"))
        self.assertTrue(accepted.accepted)

    def test_directory_with_old_files(self):
        """A compiled file of an earlier run could be read in place of a new one."""
        workdir = Path(tempfile.mkdtemp(dir=self.directory))
        (workdir / "Challenge_0.olean").write_bytes(b"")
        with self.assertRaisesRegex(CheckError, "is not empty"):
            check_proofs([(self.theory.theorems[0], self.proofs[0])], workdir, 0, root=self.root)

    def test_the_challenge_is_replayed(self):
        """leanchecker trusts what a module imports, so the statements and lemmas need a replay of their own."""
        asked = []
        replay = prover_check._replay

        def refuse(modules, workdir):
            asked.append(list(modules))
            return "refused" if "Challenge_0" in modules else replay(modules, workdir)

        with (
            mock.patch.object(prover_check, "_replay", refuse),
            self.assertRaisesRegex(CheckError, "the challenge does not pass Lean"),
        ):
            self.run_check([(self.theory.theorems[0], self.proofs[0])])
        self.assertEqual(asked, [["Prelude", "Challenge_0"]])

    def test_change_that_does_not_show_in_the_challenge(self):
        """The lemmas that a search may use are in the frozen tier only."""
        wrong = self.directory / "other lemmas"
        shutil.copytree(self.root, wrong)
        path = wrong / "frozen" / "gold.jsonl"
        path.write_text(path.read_text() + " \n")
        with self.assertRaisesRegex(CheckError, "gold.jsonl differs from the manifest"):
            load_frozen(wrong)

    def test_theories_with_the_same_name(self):
        with self.assertRaisesRegex(CheckError, "same name"):
            prover_check.challenge_files([self.theory, self.theory])

    def test_search_path_of_the_caller(self):
        """Modules that the caller has on `LEAN_PATH` are not visible to the check."""
        with mock.patch.dict("os.environ", {"LEAN_PATH": "/elsewhere", "LEAN_SRC_PATH": "/elsewhere"}):
            status, output = prover_check._run(["lean", "--run", self.path_printer()], self.directory)
        self.assertEqual((status, "elsewhere" in output, str(self.directory) in output), (0, False, True), output)

    def path_printer(self):
        path = self.directory / "Path.lean"
        path.write_text(
            'def main : IO Unit := do IO.println s!"{← IO.getEnv "LEAN_PATH"} {← IO.getEnv "LEAN_SRC_PATH"}"\n'
        )
        return path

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


class AgreementTest(unittest.TestCase):
    def test_server_and_final_check_agree(self):
        """Scripts of the renderer with one word changed: the server and the final check give the same answers."""
        prover_lean.require_lean(server=True)
        theory, trees = golden.golden_theory()
        rng = random.Random(8)
        items = []
        for t, tree in zip(theory.theorems, trees):
            script = render_proof(t, tree, theory)
            items.append((t, script))
            head, body = script.split("\n", 1)
            words = [m for m in re.finditer(r"\b[a-z]+[0-9]+(?:_[0-9]+)?\b|\b[01]\b|\b(?:left|true|false)\b", body)]
            for m in rng.sample(words, min(2, len(words))):
                other = rng.choice([w.group() for w in words if w.group() != m.group()] or ["v9"])
                items.append((t, f"{head}\n{body[: m.start()]}{other}{body[m.end() :]}"))
        with tempfile.TemporaryDirectory() as directory, LeanServer() as server:
            root = Path(directory) / "root"
            freeze({"gold": [theory]}, root)
            verdicts = check_proofs(items, Path(directory) / "work", 0, root=root)
            server.load(theory)
            answers = {}
            for t, script in items:
                result = server.check(theory.id, proof_name(t), statement_name(t), script)
                self.assertFalse(result.failed)
                answers[proof_key(t, script)] = result.ok
        self.assertEqual({key: v.accepted for key, v in verdicts.items()}, answers)
        self.assertGreaterEqual(list(answers.values()).count(True), len(theory.theorems))
        self.assertGreater(list(answers.values()).count(False), 20)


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

    @unittest.skipUnless(importlib.util.find_spec("torch"), "needs PyTorch")
    def test_network(self):
        """The network with random weights, with and without the goal."""
        import torch
        from cartesian_ai.prover import net

        torch.manual_seed(0)
        model = net.InductionNet(net.NetConfig(d_model=16, n_layers=1, n_heads=2, d_ff=32))
        for blind in (False, True):
            for result in prove_many(self.items, policy.Neural(model, 0.1, goal_blind=blind), Budget(calls=128), 0):
                self.assertGreater(result.forward_calls, 0)
                self.assertFalse(result.closed, (result.theorem, result.script))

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


class AuditTest(unittest.TestCase):
    """`ProofAudit.lean` on modules written by hand, which no script that passes the earlier stages could produce."""

    CHALLENGE = "import Prelude\ndef T0.Stmt1 : Prop := True\ntheorem T0.s9_1 : T0.Stmt1 := trivial\n"
    # Solution, claimed theorem, claimed statement, fault. The first one is in order.
    CASES = (
        ("theorem T0.s1_1 : T0.Stmt1 := trivial", "T0.s1_1", "T0.Stmt1", None),
        ("", "T0.s9_1", "T0.Stmt1", "T0.s9_1 is not declared in Solution_1"),
        (
            "def T0.s1_1.Stmt : Prop := True\ntheorem T0.s1_1 : T0.s1_1.Stmt := trivial",
            "T0.s1_1",
            "T0.s1_1.Stmt",
            "T0.s1_1.Stmt is not a definition of Challenge_0",
        ),
        (
            "axiom T0.s1_1.a : False\ntheorem T0.s1_1.b : T0.Stmt1 := T0.s1_1.a.elim\n"
            "def T0.s1_1.d : { _n : Nat // T0.Stmt1 } := ⟨0, T0.s1_1.b⟩\ntheorem T0.s1_1 : T0.Stmt1 := T0.s1_1.d.2",
            "T0.s1_1",
            "T0.Stmt1",
            "T0.s1_1 depends on the axiom T0.s1_1.a",
        ),
        (
            "unsafe def T0.s1_1.u : Nat := 0\ntheorem T0.s1_1 : T0.Stmt1 := trivial",
            "T0.s1_1",
            "T0.Stmt1",
            "Solution_4 declares the unsafe constant T0.s1_1.u",
        ),
    )

    def test_faults(self):
        prover_lean.require_lean()
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory).resolve()
            modules = [("Prelude", render.PRELUDE), ("Challenge_0", self.CHALLENGE)]
            batches = {}
            for i, (text, name, stmt, _) in enumerate(self.CASES):
                modules.append((f"Solution_{i}", f"import Challenge_0\n{text}\n"))
                batches[f"Solution_{i}"] = SimpleNamespace(
                    challenge="Challenge_0", claims=[SimpleNamespace(name=name, theorem=stmt)]
                )
            for module, text in modules:
                (work / f"{module}.lean").write_text(text, encoding="utf-8")
                self.assertIsNone(prover_check._compile(module, work), module)
            with mock.patch.object(prover_check, "statement_name", lambda stmt: stmt):
                found = prover_check._audit(batches, work)
        for i, (*_, fault) in enumerate(self.CASES):
            faults, _ = found[f"Solution_{i}"]
            if fault is None:
                self.assertEqual(faults, [])
            else:
                self.assertIn(fault, faults)


class ToolTest(unittest.TestCase):
    """Programs that fail in a way they are not expected to. Silence of a tool is not consent."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.dir = Path(directory.name)

    def answers(self, *answer):
        return mock.patch.object(prover_check, "_run", lambda *_, **__: answer)

    def test_compiler(self):
        with self.answers(0, ""):
            self.assertIsNotNone(prover_check._compile("M", self.dir))
        (self.dir / "M.olean").write_bytes(b"")
        with self.answers(0, ""):
            self.assertIsNone(prover_check._compile("M", self.dir))
        with self.answers(1, ""):
            self.assertIsNotNone(prover_check._compile("M", self.dir))

    def test_leanchecker(self):
        for status, output, ok in (
            (0, "replaying A\nreplaying B\n", True),
            (1, "replaying A\nreplaying B\n", False),
            (0, "replaying A\n", False),
            (0, "", False),
            (-1, "leanchecker exceeded 900 s", False),
        ):
            with self.answers(status, output):
                self.assertEqual(prover_check._replay(["A", "B"], self.dir) is None, ok, output)

    def test_audit(self):
        batches = {"Solution_0": prover_check._Batch("Challenge_0", ())}
        good = '[{"solution": "Solution_0", "faults": [], "axioms": {}}]'
        for status, output, ok in (
            (0, good, True),
            (1, good, False),
            (0, "[]", False),
            (0, "", False),
            (0, "{}", False),
        ):
            with self.answers(status, output):
                self.assertEqual(prover_check._audit(batches, self.dir)["Solution_0"][0] == [], ok, output)

    def test_external_report(self):
        """A word that is not known counts as a rejection, and a missing report as no answer."""

        def report(word, overall="accepted"):
            part = {"kernel_reports": {"nanoda": {"judgement": word}}, "check_axioms": {"judgement": "success"}}
            return json.dumps({"report": part, "judgement": overall})

        with (
            mock.patch.object(prover_check, "toolchain", lambda: Path("/")),
            mock.patch.object(prover_check, "lean_environment", lambda **_: {}),
            mock.patch.object(prover_check.subprocess, "run", lambda *_, **__: mock.Mock(returncode=0)),
            mock.patch.object(prover_check, "_exported_theorems", lambda _: {"T0.s1_1"}),
        ):
            for output, nanoda, overall in (
                (report("success"), "accepted", "accepted"),
                (report("skipped"), "not run", "accepted"),
                (report("failure", "rejected"), "rejected", "rejected"),
                (report("something new"), "rejected", "accepted"),
                (report("success", "something new"), "accepted", "rejected"),
            ):
                with self.answers(0, output):
                    found = prover_check._external("M", ["T0.s1_1"], self.dir)
                self.assertEqual((found["nanoda"], found["lake check"]), (nanoda, overall))
            with self.answers(0, "no report"):
                self.assertEqual(prover_check._external("M", ["T0.s1_1"], self.dir), {"lake check": "not run"})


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
