"""Lean text of the prover: golden proofs, random steps, refused input, and the port of the TIP problems."""

import collections
import itertools
import random
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import prover_golden as golden  # noqa: E402
import prover_lean  # noqa: E402

from cartesian_ai.prover import engine, render, tip  # noqa: E402
from cartesian_ai.prover import theories as gen  # noqa: E402
from cartesian_ai.prover.engine import Action, Goal  # noqa: E402
from cartesian_ai.prover.render import (  # noqa: E402
    ProofTree,
    RenderError,
    check_script,
    ident,
    render_proof,
    render_step,
    theory_source,
)
from cartesian_ai.prover.terms import Lemma, Rule, TermError, Theorem, Theory, evaluate  # noqa: E402


def nodes(tree):
    yield tree
    for kid in tree.kids:
        yield from nodes(kid)


def theory_with(**changes):
    theory, _ = golden.golden_theory()
    fields = {"id": theory.id, "funs": theory.funs, "lemmas": theory.lemmas, "theorems": theory.theorems}
    return Theory(**(fields | changes))


class GoldenTest(unittest.TestCase):
    def test_every_template_is_used(self):
        theory, trees = golden.golden_theory()
        self.assertGreaterEqual(len(trees), 30)
        all_nodes = [n for tree in trees for n in nodes(tree)]
        self.assertEqual({n.closer for n in all_nodes if n.closer}, set(engine.CLOSERS))
        actions = [n.action for n in all_nodes if n.action]
        self.assertEqual({a.kind for a in actions}, set(engine.ACTION_KINDS))
        text = "\n".join(render_proof(t, tree, theory) for t, tree in zip(theory.theorems, trees))
        for template in (
            r"^  +revert h0$",
            r"^  +clear ih0$",
            r"^  +clear q1 q2$",
            r"^  +refine Eq\.trans e1 \?_$",
            r"^  +refine Eq\.trans \?_ e1\.symm$",
            r"^  +replace h0 : .* := e1\.symm\.trans h0$",
            r"^  +replace h0 : .* := h0\.trans e1$",
            r"\)\.symm$",  # a rule from right to left
            r"^  +refine Or\.elim \(boolCases ",
            r"^  +exact \(\(\(congrArg .*\)\.trans ",  # congruence with three arguments
            r"^  +exact h0\.symm$",
            r"^  +exact ih0$",
            r"^  +exact nomatch h0$",
            r"^  +\| succ v[0-9]+ ih0 =>$",
            r"^  +\| node v[0-9]+ v[0-9]+ v[0-9]+ ih0 ih1 =>$",
            r"^  +\| node v[0-9]+ v[0-9]+ v[0-9]+ =>$",
            r"^  +\| cons v[0-9]+ v[0-9]+ =>$",
            r"^  +\| true =>$",
        ):
            self.assertRegex(text, re.compile(template, re.M))

    def test_lean_accepts_golden_proofs(self):
        prover_lean.require_lean()
        theory, trees = golden.golden_theory()
        proofs = [render_proof(t, tree, theory) for t, tree in zip(theory.theorems, trees)]
        with tempfile.TemporaryDirectory() as directory:
            modules = [
                ("Theory", "import Prelude\n\n" + theory_source(theory)),
                ("Proofs", "import Theory\n\n" + "\n".join(proofs)),
            ]
            for name, output in prover_lean.compile_modules(directory, modules).items():
                self.assertEqual(output, "", name)


def random_steps(rng, wanted, per_kind):
    """Pairs of a theory and its steps `(goal, action, outcome)`: at least `wanted`, and `per_kind` of each kind.

    The steps come from random walks. At each goal the kinds that are still rare are preferred, and one action of a kind
    is chosen at random, so that most steps lie on no proof. No kind exceeds a quarter of `wanted`.
    """
    count = collections.Counter({kind: 0 for kind in engine.ACTION_KINDS})
    config = gen.GenConfig(max_terms=300)
    found = []
    pool = [golden.golden_theory()[0]]
    for i in itertools.count(1):
        if count.total() >= wanted and min(count.values()) >= per_kind:
            return found
        theory = pool.pop() if pool else gen.sample_theory(rng, config, lambda *_: True, f"T{i}")
        theorems = theory and (theory.theorems or gen.explore(theory, rng, config)[0])
        if not theorems:
            continue
        rules = gen.theory_rules(theory, [lemma.rule.name for lemma in theory.lemmas])
        steps = {}
        for _ in range(60):
            goals = [(engine.initial_goal(rng.choice(theorems))[0], 0)]
            while goals:
                goal, depth = goals.pop(rng.randrange(len(goals)))
                actions = engine.legal_actions(goal, rules)
                if not actions or depth > 6:
                    break
                kinds = sorted({a.kind for a in actions})  # the order of a set differs from run to run
                kind = min(kinds, key=lambda k: (count[k] >= per_kind, rng.random()))
                action = rng.choice([a for a in actions if a.kind == kind])
                outcome = engine.apply(goal, action, rules)
                if (goal, action) not in steps and count[kind] < wanted // 4:
                    steps[goal, action] = outcome
                    count[kind] += 1
                goals += [(kid, depth + 1) for kid, closer in zip(outcome.kids, outcome.done) if closer is None]
        found.append((theory, [(g, a, out) for (g, a), out in steps.items()]))


class StepTest(unittest.TestCase):
    def test_lean_accepts_random_steps(self):
        prover_lean.require_lean()
        found = random_steps(random.Random(7), 2000, 200)
        kinds = collections.Counter(a.kind for _, steps in found for _, a, _ in steps)
        self.assertGreaterEqual(kinds.total(), 2000)
        self.assertGreaterEqual(min(kinds[k] for k in engine.ACTION_KINDS), 200, kinds)
        sources = "\n".join(["import Prelude\n", *(theory_source(theory) for theory, _ in found)])
        texts = []
        for theory, steps in found:
            for goal, action, outcome in steps:
                text = render_step(goal, action, outcome, theory)
                texts.append(text.replace(f"{theory.id}.{render.STEP_NAME}", f"{theory.id}.s0_{len(texts)}", 1))
        with tempfile.TemporaryDirectory() as directory:
            # Lean keeps the state after each theorem, so one large file would need several gigabytes.
            modules = [("Theories", sources)]
            modules += [
                (f"Steps{i}", "\n".join(["import Theories\n", *texts[i : i + 200]])) for i in range(0, len(texts), 200)
            ]
            for name, output in prover_lean.compile_modules(directory, modules).items():
                self.assertEqual(output, "", name)

    def test_lean_rejects_wrong_steps(self):
        """A step whose outcome was changed must not pass, otherwise the audit of steps would show nothing."""
        prover_lean.require_lean()
        theory, trees = golden.golden_theory()
        texts = []
        for node in (n for tree in trees for n in nodes(tree) if n.action):
            outcome = golden.outcome(node)
            kid = outcome.kids[-1]
            if outcome.done[-1] is not None:
                continue
            # The last subgoal becomes 5 = 5, which does not imply the goal. No side of these goals computes to 5; with a
            # smaller number the step could still be valid.
            five = golden.term("S S S S S Z")
            changed = Goal(kid.vars, kid.hyps, kid.ihs, five, five)
            outcome = engine.Outcome((*outcome.kids[:-1], changed), outcome.done)
            if node.action.kind in ("norm", "cong"):
                with self.assertRaises(RenderError):
                    render_step(node.goal, node.action, outcome, theory)
            else:
                texts.append(render_step(node.goal, node.action, outcome, theory))
        self.assertGreater(len(texts), 20)
        with tempfile.TemporaryDirectory() as directory:
            modules = [("Theory", "import Prelude\n\n" + theory_source(theory))]
            text = "\n".join(t.replace("s0_1", f"s0_{i}", 1) for i, t in enumerate(texts))
            modules.append(("Steps", "import Theory\n\n" + text))
            output = prover_lean.compile_modules(directory, modules)["Steps"]
        lines = text.split("\n")
        starts = [i for i, line in enumerate(lines, 3) if line.startswith("theorem ")]
        errors = [int(m) for m in re.findall(r"^Steps\.lean:(\d+):\d+: error", output, re.M)]
        failed = {max(i for i, start in enumerate(starts) if start <= line) for line in errors}
        self.assertEqual(failed, set(range(len(texts))))


class RefusedInputTest(unittest.TestCase):
    ATTACKS = (
        "s1\nset_option debug.skipKernelTC true",
        "h0 := by simp",
        "v0\n",
        "v0 ",
        "sorry",
        "h",
        "T1.s1",
        "\u0660",
        "v\u0661",
        "",
    )

    def test_identifiers(self):
        for name in ("v0", "h12", "ih3", "f0_1", "lem2", "sel_1", "s3_1", "Stmt3", "T12", "q1", "e1", "p7"):
            self.assertEqual(ident(name), name)
        for name in (*self.ATTACKS, None, 3):
            with self.assertRaises(RenderError):
                ident(name)

    def test_names_in_goals(self):
        """A name with foreign text is refused wherever a proof can contain a name."""
        lhs, rhs = golden.term("f0 v0 Z"), golden.term("v0")
        theory = theory_with(theorems=())
        good = Goal((("v0", "N"),), (Rule("h0", "hyp", (), lhs, rhs),), (), lhs, rhs)
        tree = ProofTree(good, "hyp", None, ())
        theorem = Theorem("T0.s1", "T0", good.vars, (lhs, rhs), lhs, rhs, ())
        self.assertIn("exact h0", render_proof(theorem, tree, theory))
        rw = Action("rw", src="lem1", pos=0, args=(rhs,))
        after = Goal(good.vars, good.hyps, (), rhs, rhs)
        self.assertIn("(lem1 v0)", render_step(good, rw, engine.Outcome((after,), ("rfl",)), theory))
        for bad in self.ATTACKS:
            var = Goal(((bad, "N"),), (), (), rhs, rhs)
            hyp = Goal(good.vars, (Rule(bad, "hyp", (), lhs, rhs),), (), lhs, rhs)
            steps = [
                (good, Action("rw", src=bad, pos=0, args=(rhs,)), after),
                (good, Action("rw", src="lem1", pos=0, args=((bad,),)), after),
                (good, Action("rw", src="lem1", place=bad, pos=0, args=(rhs,)), after),
                (good, Action("ind", src=bad), after),
                (good, Action(bad), after),
                (var, Action("cong"), after),
                (hyp, rw, after),
            ]
            for goal, action, kid in steps:
                with self.subTest(bad=bad, action=action), self.assertRaises((RenderError, TermError)):
                    render_step(goal, action, engine.Outcome((kid,), ("rfl",)), theory)
            with self.assertRaises(RenderError):
                render_proof(Theorem(f"T0.{bad}", "T0", good.vars, None, lhs, rhs, ()), tree, theory)
            with self.assertRaises(RenderError):
                render_proof(theorem, ProofTree(good, bad, None, ()), theory)

    def test_theories(self):
        fd = golden.FUNS[0]
        lemma = golden.golden_theory()[0].lemmas[1]
        renamed = Rule("lem0 : True", "lem", lemma.rule.binders, lemma.rule.lhs, lemma.rule.rhs)
        statement = golden.statement("T0.s1", "N", None, "f0 v0 Z", "v0")
        cases = [
            {"id": "T0\nend T0"},
            {"funs": (fd, fd)},
            {"funs": (type(fd)("f0 := 1", fd.args, fd.ret, 0, fd.eqs),)},
            {"lemmas": (Lemma(renamed, lemma.proof),)},
            {"theorems": (Theorem("T1.s1", "T1", statement.vars, None, statement.lhs, statement.rhs, ()),)},
            {"theorems": (Theorem("T1.s1", "T0", statement.vars, None, statement.lhs, statement.rhs, ()),)},
            {"theorems": (Theorem("T0.s1", "T0", (("v0", "L"),), None, statement.lhs, statement.rhs, ()),)},
        ]
        for proof in (
            "", "  \n", "sorry", "intro v0\nsimp", "exact rfl\nset_option maxHeartbeats 0", "exact rfl -- x",
            "exact rfl\n@[simp] theorem s0 : True := trivial", "native_decide", "exact lem1 v0; rfl", 'exact "rfl"',
            "exact h0.elim", "exact \u00abh0\u00bb", "open Classical in exact rfl", "exact #0",
        ):  # fmt: skip
            cases.append({"lemmas": (Lemma(lemma.rule, proof),)})
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises((RenderError, TermError)):
                theory_source(theory_with(**changes))
        self.assertIn("theorem lem1", theory_source(theory_with()))

    def test_scripts(self):
        """Every form that `attempts` in Prover/Server.lean gives a script passes, and so do the golden proofs."""
        theory, trees = golden.golden_theory()
        for t, tree in zip(theory.theorems, trees):
            check_script(t, render_proof(t, tree, theory))
        t = theory.theorems[0]
        close = "first | rfl | (simp_all [f0_1, lem1, sel_1]; done) | grind [= f0_1, lem1]"
        for tactic in (
            "simp [f0_1, sel_2]", "simp_all []", "grind [= f0_1, = f0_2, lem1]", "omega", "decide +revert",
            f"induction v0 <;> {close}", f"induction v0 generalizing v1 v2 <;> {close}",
            f"fun_induction f0 v0 v1 <;> {close}", f"cases v0 <;> {close}",
            f"induction v0 <;> induction v1 <;> {close}",
        ):  # fmt: skip
            check_script(
                t, "set_option linter.all false in\ntheorem T0.s1_1 : T0.Stmt1 := by\n  intro v0 h0\n  " + tactic
            )
        for script in (
            "theorem T0.s1_1 : T0.Stmt1 := by\n",
            "  exact rfl\n",
            "theorem T0.s1_1 : T0.Stmt1 := by  exact rfl",
            "theorem T0.s1_1 : T0.Stmt1 := by\n  exact rfl\nexact rfl",
            "set_option linter.all true in\ntheorem T0.s1_1 : T0.Stmt1 := by\n  exact rfl",
            "\ntheorem T0.s1_1 : T0.Stmt1 := by\n  exact rfl",
        ):
            with self.subTest(script=script), self.assertRaises(RenderError):
                check_script(t, script)

    def test_text_of_statements(self):
        """The statements of the challenge, written out by hand."""
        term = golden.term
        items = (
            Theorem("T0.s1", "T0", (("v0", "N"), ("v1", "N")), (term("f5 v0 v1"), ("FALSE",)), term("f0 v0 v1"), term("S v1"), ()),
            Theorem("T0.s2", "T0", (("v0", "L"), ("v1", "B")), None, term("f3 v0 NIL"), term("f3 NIL v0"), ("lem1",)),
            Theorem("T0.s3", "T0", (), None, term("f4 NODE LEAF Z LEAF"), ("LEAF",), ()),
        )  # fmt: skip
        source = theory_source(theory_with(theorems=items))
        self.assertEqual(
            [line for line in source.split("\n") if line.startswith("def Stmt")],
            [
                "def Stmt1 : Prop := ∀ (v0 : Nat) (v1 : Nat), (f5 v0 v1) = false → (f0 v0 v1) = (v1 + 1)",
                "def Stmt2 : Prop := ∀ (v0 : List Nat) (_ : Bool), (f3 v0 ([] : List Nat)) = (f3 ([] : List Nat) v0)",
                "def Stmt3 : Prop := (f4 (Tree.node Tree.leaf (0 : Nat) Tree.leaf)) = Tree.leaf",
            ],
        )

    def test_a_step_assumes_open_subgoals_only(self):
        """A subgoal that the engine reports as closed is proved in the audited step, not assumed."""
        term = golden.term
        g = Goal((("v0", "N"),), (), (), term("f0 v0 Z"), term("v0"))
        after = Goal(g.vars, (), (), term("v0"), term("v0"))
        rw = Action("rw", src="lem1", args=(term("v0"),))
        first = {}
        for closer in ("rfl", None):
            lines = render_step(g, rw, engine.Outcome((after,), (closer,)), theory_with()).splitlines()
            first[closer] = lines[0]
            self.assertEqual(lines[-1].strip(), "exact rfl" if closer else "exact s1 v0")
        self.assertEqual(first["rfl"], "theorem T0.s0_1 : ∀ (v0 : Nat), (f0 v0 (0 : Nat)) = v0 := by")
        self.assertEqual(
            first[None], "theorem T0.s0_1 : ∀ (v0 : Nat), (∀ (v0 : Nat), v0 = v0) → (f0 v0 (0 : Nat)) = v0 := by"
        )
        with self.assertRaises(RenderError):
            render_step(g, rw, engine.Outcome((g,), ("rfl",)), theory_with())

    def test_proof_of_another_statement(self):
        theory, trees = golden.golden_theory()
        with self.assertRaises(RenderError):
            render_proof(theory.theorems[1], trees[0], theory)

    def test_closer_that_does_not_apply(self):
        goal = Goal((("v0", "N"),), (), (), ("v0",), ("Z",))
        for closer in engine.CLOSERS:
            tree = ProofTree(goal, closer, None, ())
            theorem = Theorem("T0.s1", "T0", goal.vars, None, goal.lhs, goal.rhs, ())
            with self.assertRaises(RenderError):
                render_proof(theorem, tree, theory_with())


class TipTest(unittest.TestCase):
    # Names of the SMT-LIB files, which the TIP tools derive from the Haskell names.
    NAMES = {"+2": "add", "|-2|": "sub", "<=2": "le", "<2": "lt", "==": "eq", "++": "app"}
    WORDS = {"cons": "CONS", "nil": "NIL"}
    TYPES = {"Nat": "N", "a": "N", "(list Nat)": "L", "(list a)": "L", "(Tree a)": "T"}

    @staticmethod
    def read(text):
        stack = [[]]
        for token in re.findall(r"[()]|[^\s()]+", text):
            if token == "(":
                stack.append([])
            elif token == ")":
                done = stack.pop()
                stack[-1].append(done)
            else:
                stack[-1].append(token)
        return stack[0][0]

    def show(self, e):
        return e if isinstance(e, str) else f"({' '.join(map(self.show, e))})"

    def words(self, e):
        """The source expression in the prefix notation of `tip.py`."""
        if isinstance(e, str):
            return self.WORDS.get(e, e)
        if e[0] == "_":
            return self.words(e[1])
        if e[0] == "match":
            self.assertRegex(self.show(e), r"^\(match \w+ \(\(nil true\) \(\(cons \w+ \w+\) false\)\)\)$")
            return f"isNil {e[1]}"
        return " ".join([self.NAMES.get(e[0], self.WORDS.get(e[0], e[0])), *map(self.words, e[1:])])

    def sides(self, e):
        """An equation, or a proposition `b` or `not b`."""
        if e[0] == "=":
            return self.words(e[1]), self.words(e[2])
        if e[0] == "not":
            return self.words(e[1]), "FALSE"
        return self.words(e), "TRUE"

    def test_statements_follow_the_source(self):
        """Translates every quoted source text by rule and compares the result with the port written by hand."""
        for number, problem in tip.PROBLEMS.items():
            with self.subTest(number=number):
                source = self.read(problem.source)
                if source[0] == "par":
                    source = source[2]
                self.assertEqual(source[0], "forall")
                variables = " ".join(f"{name}:{self.TYPES[self.show(ty)]}" for name, ty in source[1])
                body, condition = source[2], ""
                if body[0] == "=>":
                    condition, body = " = ".join(self.sides(body[1])), body[2]
                self.assertEqual(
                    (variables, condition, *self.sides(body)),
                    (problem.variables, problem.condition, problem.lhs, problem.rhs),
                )

    def test_selection(self):
        self.assertEqual(len(tip.PROBLEMS), 70)
        self.assertEqual(set(tip.PROBLEMS) | set(tip.NOT_PORTED), set(range(1, tip.TOTAL + 1)))
        self.assertFalse(set(tip.PROBLEMS) & set(tip.NOT_PORTED))

    def test_problems_hold_on_small_values(self):
        """All 70 statements are theorems, so a counterexample is a mistake of the port."""
        values = {
            "N": range(4),
            "L": [x for n in range(4) for x in itertools.product(range(2), repeat=n)] + [(2, 0, 1), (3, 1, 2, 0)],
            "B": (False, True),
            "T": [None, (None, 0, None), ((None, 1, None), 0, None), (None, 2, ((None, 0, None), 1, None))],
        }
        for theory in tip.theories():
            funs = {fd.name: fd for fd in theory.funs}
            (t,) = theory.theorems
            satisfied = 0
            for choice in itertools.product(*(values[ty] for _, ty in t.vars)):
                env = {name: value for (name, _), value in zip(t.vars, choice)}
                if t.hyp and evaluate(t.hyp[0], env, funs) != evaluate(t.hyp[1], env, funs):
                    continue
                satisfied += 1
                self.assertEqual(evaluate(t.lhs, env, funs), evaluate(t.rhs, env, funs), (t.id, env))
            self.assertGreater(satisfied, 0)

    def test_lean_accepts_the_definitions(self):
        """Compiles definitions and statements. It does not try to prove any of them."""
        prover_lean.require_lean()
        text = "import Prelude\n\n" + "\n".join(map(theory_source, tip.theories()))
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(prover_lean.compile_modules(directory, [("Tip", text)])["Tip"], "")


if __name__ == "__main__":
    unittest.main()
