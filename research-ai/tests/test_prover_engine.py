"""Engine of the prover: listing, execution and keys. These tests need neither Lean nor PyTorch.

`prover_golden.py` has an independent implementation of the same conventions; the golden proofs are replayed against it.
Lean checks random steps of this engine in `test_prover_render.py`.
"""

import random
import sys
import unittest
from collections import Counter
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import prover_golden as golden  # noqa: E402

from cartesian_ai.prover import engine  # noqa: E402
from cartesian_ai.prover import theories as th  # noqa: E402
from cartesian_ai.prover.engine import (  # noqa: E402
    Action,
    EngineError,
    Goal,
    alpha_key,
    apply,
    exact_key,
    legal_actions,
)
from cartesian_ai.prover.policy import Uniform  # noqa: E402
from cartesian_ai.prover.search import Budget, prove  # noqa: E402
from cartesian_ai.prover.terms import Rule, evaluate, parse, to_wire, type_of  # noqa: E402

THEORY, TREES = golden.golden_theory()
FUNS = {fd.name: fd for fd in THEORY.funs}
RULES = th.theory_rules(THEORY, [lemma.rule.name for lemma in THEORY.lemmas])
ARITY = th.arities(THEORY.funs)


def term(s):
    return parse(s, ARITY)


def goal(types, lhs, rhs, hyps=()):
    vs = tuple((f"v{i}", ty) for i, ty in enumerate(types.split()))
    facts = tuple(Rule(f"h{i}", "hyp", (), term(a), term(b)) for i, (a, b) in enumerate(hyps))
    return Goal(vs, facts, (), term(lhs), term(rhs))


def nodes(tree):
    yield tree
    for kid in tree.kids:
        yield from nodes(kid)


def unordered(g):
    """The goal without the order of its variables, which has no meaning for Lean."""
    return replace(g, vars=frozenset(g.vars))


def random_steps(theories, calls=60):
    """Steps of undirected searches: `(theory, goal, action, outcome)`."""
    steps = []
    rng = random.Random(5)
    for theory in theories:
        for t in theory.theorems:
            names = tuple(lemma.rule.name for lemma in theory.lemmas) if rng.random() < 0.5 else ()
            prove(
                replace(t, lemmas=names), theory, Uniform(), Budget(calls), rng.randrange(100),
                on_step=lambda t, g, a, out, theory=theory: steps.append((theory, t, g, a, out)),
            )  # fmt: skip
    return steps


def sampled_theories(count):
    out = []
    for i in range(count):
        rng = random.Random(f"engine tests {i}")
        theory = th.sample_theory(rng, th.GenConfig(), lambda fd, earlier: True, f"T{i}")
        if theory is not None:
            found, _ = th.explore(theory, rng, replace(th.GenConfig(), max_terms=600))
            out.append(replace(theory, theorems=tuple(th.select(found, rng, 3, 0.5))))
    return out


STEPS = random_steps([THEORY, *sampled_theories(12)])


class GoldenProofs(unittest.TestCase):
    def test_engine_repeats_the_golden_proofs(self):
        kinds = Counter()
        for t, tree in zip(THEORY.theorems, TREES, strict=True):
            first, _ = engine.initial_goal(t)
            self.assertEqual(first, tree.goal)
            for node in nodes(tree):
                if node.action is None:
                    self.assertEqual(engine.close(node.goal), node.closer)
                    continue
                action = node.action
                if action.kind == "ind" and dict(node.goal.vars)[action.src] == "B":
                    # The template allows it, but the engine offers only the case split, which has the same kids.
                    action = engine.Action("cas", action.src)
                if action.kind == "norm":
                    # The golden steps are in another order. The normal form does not depend on it.
                    action = engine.normalise(node.goal, RULES)[1]
                out = apply(node.goal, action, RULES)
                kids = [k.goal for k in node.kids]
                self.assertEqual([unordered(k) for k in out.kids], [unordered(k) for k in kids], (t.id, action))
                self.assertEqual(out.done, tuple(map(engine.close, kids)))
                listed = [replace(a, gen=frozenset(a.gen)) for a in legal_actions(node.goal, RULES, 10_000)]
                self.assertIn(replace(action, gen=frozenset(action.gen)), listed, t.id)
                kinds[node.action.kind] += 1
        self.assertEqual(set(kinds), set(engine.ACTION_KINDS))


class Listing(unittest.TestCase):
    def test_every_listed_action_applies_and_changes_the_goal(self):
        kinds = Counter()
        for theory, t, g, _, _ in STEPS[::4]:
            rules = th.theory_rules(theory, t.lemmas)
            actions = legal_actions(g, rules)
            self.assertEqual(len(actions), len(set(actions)), "an action is listed twice")
            for a in actions:
                out = apply(g, a, rules)
                kinds[a.kind] += 1
                self.assertEqual(len(out.kids), len(out.done))
                self.assertNotIn(exact_key(g), map(exact_key, out.kids), a)
                for kid in out.kids:
                    self.check_types(kid, theory)
        self.assertGreater(min(kinds[k] for k in engine.ACTION_KINDS), 20, kinds)

    def check_types(self, g, theory):
        funs = {fd.name: fd for fd in theory.funs}
        types = dict(g.vars)
        self.assertEqual(len(types), len(g.vars))
        self.assertEqual(type_of(g.lhs, types, funs), type_of(g.rhs, types, funs))
        for r in (*g.hyps, *g.ihs):
            scope = types | {b[1]: b[2] for b in r.binders if b[0] == "var"}
            for a, b in ((r.lhs, r.rhs), *((b[1], b[2]) for b in r.binders if b[0] == "prem")):
                self.assertEqual(type_of(a, scope, funs), type_of(b, scope, funs))
        names = [r.name for r in (*g.hyps, *g.ihs)]
        self.assertEqual(len(names), len(set(names)))

    def test_order_is_fixed_and_the_cap_cuts_its_end(self):
        for theory, t, g, _, _ in STEPS[::50]:
            rules = th.theory_rules(theory, t.lemmas)
            everything = legal_actions(g, rules, 10_000)
            self.assertEqual(everything, legal_actions(g, list(rules), 10_000))
            for cap in (0, 1, 5, 96):
                self.assertEqual(legal_actions(g, rules, cap), everything[:cap])

    def test_generalisation(self):
        g = goal("N N N", "f0 v0 v1", "f0 v1 v0", [("f5 v1 v2", "TRUE")])
        found = [(a.src, a.gen) for a in legal_actions(g, RULES) if a.kind == "ind"]
        # v2 occurs in the hypothesis alone and is therefore not generalised.
        self.assertEqual(
            found, [("v0", ("v1",)), ("v0", ()), ("v1", ("v0",)), ("v1", ()), ("v2", ("v0", "v1")), ("v2", ())]
        )

    def test_right_to_left(self):
        g = goal("N N", "f0 v0 v1", "S v1", [("f1 NIL", "Z"), ("v0", "v1")])
        back = [(a.src, a.pos) for a in legal_actions(g, RULES, 10_000) if a.rev and a.place == "g" and a.src[0] == "h"]
        # `Z` contains neither a function nor a variable; `v1` does.
        self.assertEqual(back, [("h1", 2), ("h1", 4)])

    def test_rewrites_that_change_nothing_are_not_listed(self):
        """Each would cost a call and lead back to the same goal."""
        commute = Rule("lem9", "lem", (("var", "p0", "N"), ("var", "p1", "N")), term("f0 p0 p1"), term("f0 p1 p0"))
        g = goal("N N", "f0 v0 v0", "f0 v0 v1")
        found = [(a.pos, a.rev) for a in legal_actions(g, (*RULES, commute), 10_000) if a.src == "lem9"]
        self.assertEqual(found, [(3, False), (3, True)])

    def test_bare_and_conditional_patterns_respect_types(self):
        rule = Rule("lem9", "lem", (("var", "p0", "L"),), ("p0",), ("f3", ("p0",), ("NIL",)))
        g = goal("L N", "CONS v1 v0", "CONS Z v0")
        found = [a.pos for a in legal_actions(g, (*RULES, rule), 10_000) if a.src == "lem9" and not a.rev]
        self.assertEqual(found, [0, 2, 3, 5])
        choose = Rule("lem9", "lem", (("var", "p0", "B"), ("var", "p1", "L")), term("SEL p0 p1 p1"), ("p1",))
        g = goal("B N L", "SEL v0 v1 v1", "f1 SEL v0 v2 v2")
        found = [a.pos for a in legal_actions(g, (*RULES, choose), 10_000) if a.src == "lem9"]
        self.assertEqual(found, [5])


class Execution(unittest.TestCase):
    def test_illegal_actions_are_refused(self):
        g = goal("N N B", "f0 v0 S v1", "S f0 v0 v1", [("v2", "TRUE")])
        first = legal_actions(g, RULES)[0]
        bad = [
            Action("ind", "v7"),
            Action("ind", "v2"),
            Action("ind", "v0", gen=("v0",)),
            Action("ind", "v0", gen=("v1", "v1")),
            Action("ind", "v0", clear=("ih0",)),
            Action("cas", "v9"),
            Action("split", pos=0),
            Action("split", pos=99),
            Action("cong"),
            Action("norm"),
            Action("rw", "f9_9"),
            Action("rw", "f0_1", pos=0, args=(("v0",),)),
            Action("rw", "f0_2", pos=99, args=(("v0",), ("v1",))),
            Action("rw", "f0_2", pos=-1, args=(("v0",), ("v1",))),
            Action("rw", "f0_2", pos=0, args=()),
            Action("rw", "f0_1", rev=True, pos=1, args=(("v0",),)),
            Action("rw", "h0", place="h0", pos=0),
            Action("rw", "f0_1", place="h5", pos=0, args=(("v0",),)),
            Action("sorry"),
        ]
        for a in bad:
            with self.assertRaises(EngineError, msg=str(a)):
                apply(g, a, RULES)
        apply(g, first, RULES)

    def test_steps_preserve_truth(self):
        """On random closed instances the goal holds exactly if the kids that concern the instance hold."""
        rng = random.Random(3)
        checked = Counter()
        for theory, _, g, a, out in STEPS:
            funs = {fd.name: fd for fd in theory.funs}
            for _ in range(9 if a.kind == "cong" else 3):
                env = {v: th.random_value(rng, ty, 3) for v, ty in g.vars}

                def holds(lhs, rhs, env=env, funs=funs):
                    return evaluate(lhs, env, funs) == evaluate(rhs, env, funs)

                def truth(k, holds=holds):
                    return holds(k.lhs, k.rhs) or not all(holds(h.lhs, h.rhs) for h in k.hyps)

                if a.kind == "norm" or a.kind == "cong":
                    self.assertEqual(truth(g), all(map(truth, out.kids)), a)
                elif a.kind == "rw" and a.src[0] in "fsl":
                    # Definitions and lemmas are true, so a rewrite never changes the truth of the main goal. A premise
                    # can only be false where the lemma is not applicable.
                    if all(holds(k.lhs, k.rhs) for k in out.kids[:-1]):
                        self.assertEqual(truth(g), truth(out.kids[-1]), a)
                elif a.kind == "split":
                    test = out.kids[0].hyps[-1].lhs
                    self.assertEqual(truth(g), truth(out.kids[0 if evaluate(test, env, funs) else 1]), a)
                else:
                    continue
                checked[a.kind] += 1
        for kind in ("rw", "norm", "cong", "split"):
            self.assertGreater(checked[kind], 50, checked)

    def test_case_goals_are_instances(self):
        """Each value of the variable belongs to one kid, whose equation has the same values there."""
        rng = random.Random(4)
        checked = 0
        for theory, _, g, a, out in STEPS:
            if a.kind not in ("ind", "cas"):
                continue
            funs = {fd.name: fd for fd in theory.funs}
            types = dict(g.vars)
            for k, kid in enumerate(out.kids):
                env = {v: th.random_value(rng, ty, 3) for v, ty in kid.vars}
                head = engine.CONSTRUCTORS_OF[types[a.src]][k]
                fresh = [v for v, _ in kid.vars if v not in types or v == a.src]
                whole = evaluate((head, *[(v,) for v in fresh]), env, funs)
                old = {**env, a.src: whole}
                old = {v: old[v] for v, _ in g.vars}
                self.assertEqual(evaluate(g.lhs, old, funs), evaluate(kid.lhs, env, funs))
                self.assertEqual(evaluate(g.rhs, old, funs), evaluate(kid.rhs, env, funs))
                checked += 1
        self.assertGreater(checked, 200)

    def test_induction_hypothesis(self):
        g = goal("N L N", "f0 f1 v1 v0", "f0 v0 f1 v1", [("f5 v2 v0", "TRUE"), ("f5 v2 v2", "TRUE")])
        a = next(a for a in legal_actions(g, RULES) if a.kind == "ind" and a.src == "v1" and a.gen)
        self.assertEqual(a.gen, ("v0",))
        base, step = apply(g, a, RULES).kids
        self.assertEqual(base.ihs, ())
        self.assertEqual(base.vars, (("v0", "N"), ("v2", "N")))
        self.assertEqual(step.vars, (("v0", "N"), ("v3", "N"), ("v4", "L"), ("v2", "N")))
        (ih,) = step.ihs
        # The hypothesis on v0 becomes a premise. The other one depends on no moved variable and stays outside.
        self.assertEqual(ih.binders, (("var", "p0", "N"), ("prem", term("f5 v2 p0"), term("TRUE"))))
        self.assertEqual((ih.name, to_wire(ih.lhs), to_wire(ih.rhs)), ("ih0", "f0 f1 v4 p0", "f0 p0 f1 v4"))

        step = apply(step, legal_actions(step, RULES)[0], RULES).kids[0]
        use = next(a for a in legal_actions(step, RULES, 10_000) if a.src == "ih0")
        kids = apply(step, use, RULES).kids
        self.assertEqual(len(kids), 2)
        self.assertEqual(to_wire(kids[0].lhs), "f5 v2 " + to_wire(use.args[0]))

        # A second induction on v4 drops the hypothesis about v4, whose name becomes free.
        again = next(a for a in legal_actions(step, RULES) if a.kind == "ind" and a.src == "v4" and not a.gen)
        self.assertEqual(again.clear, ("ih0",))
        self.assertEqual([r.name for r in apply(step, again, RULES).kids[1].ihs], ["ih0"])
        kept = next(a for a in legal_actions(step, RULES) if a.kind == "ind" and a.src == "v0" and not a.gen)
        self.assertEqual(kept.clear, ())
        self.assertEqual([r.name for r in apply(step, kept, RULES).kids[1].ihs], ["ih0", "ih1"])

    def test_names_run_out(self):
        g = Goal(tuple((f"v{i}", "N") for i in range(24)), (), (), term("f0 v0 v1"), term("v0"))
        self.assertFalse([a for a in legal_actions(g, RULES) if a.kind in ("ind", "cas")])
        with self.assertRaises(EngineError):
            apply(g, Action("cas", "v0"), RULES)

    def test_norm_stops_at_the_limit(self):
        number = "S " * 80 + "Z"
        g = goal("N", f"f0 {number} v0", "v0")
        (norm,) = [a for a in legal_actions(g, RULES) if a.kind == "norm"]
        self.assertEqual(len(norm.steps), engine.MAX_NORM_STEPS)
        (kid,) = apply(g, norm, RULES).kids
        for step in norm.steps:
            (g,) = apply(g, step, RULES).kids
        self.assertEqual(g, kid)

    def test_closers(self):
        cases = [
            (goal("N", "S v0", "S v0"), "rfl"),
            (goal("N", "S v0", "v0", [("v0", "S v0")]), "hyp"),
            (goal("N", "S v0", "v0", [("S S v0", "S Z")]), "absurd"),
            (goal("N", "S v0", "v0", [("S v0", "v0")]), "hyp"),
            (goal("N", "S v0", "Z"), None),
            (goal("N", "S v0", "Z", [("S v0", "v0"), ("CONS v0 NIL", "CONS Z NIL")]), None),
        ]
        for g, closer in cases:
            self.assertEqual(engine.close(g), closer)


class Keys(unittest.TestCase):
    def test_alpha_key(self):
        g = goal("N L N", "f0 v0 f1 v1", "f0 v2 v0", [("f5 v0 v2", "TRUE")])
        names = {"v0": ("v5",), "v1": ("v0",), "v2": ("v1",)}

        def renamed(t):
            return engine.instantiate(t, names)

        other = Goal(
            (("v9", "T"), ("v0", "L"), ("v1", "N"), ("v5", "N")),
            tuple(Rule("h3", "hyp", (), renamed(h.lhs), renamed(h.rhs)) for h in g.hyps),
            (),
            renamed(g.lhs),
            renamed(g.rhs),
        )
        self.assertEqual(alpha_key(g), alpha_key(other))
        self.assertNotEqual(exact_key(g), exact_key(other))
        self.assertNotEqual(alpha_key(g), alpha_key(engine.mirrored(g)))
        self.assertNotEqual(alpha_key(g), alpha_key(replace(g, hyps=())))
        self.assertNotEqual(alpha_key(goal("N", "f0 v0 Z", "v0")), alpha_key(goal("N", "f0 v0 S Z", "v0")))
        self.assertNotEqual(alpha_key(goal("N N", "f0 v0 v1", "v0")), alpha_key(goal("N N", "f0 v0 v0", "v0")))

    def test_exact_key_separates_goals(self):
        seen = {}
        for _, _, g, _, out in STEPS:
            for k in (g, *out.kids):
                self.assertEqual(seen.setdefault(exact_key(k), k), k)
        self.assertEqual(len(seen), len(set(seen.values())))


if __name__ == "__main__":
    unittest.main()
