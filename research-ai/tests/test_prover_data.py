"""Generator, keys, splits, labels and leakage audit of the prover corpus. Only `LeanTest` needs Lean."""

import json
import random
import re
import shutil
import sys
import tempfile
import unittest
from collections import Counter
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import prover_golden as golden  # noqa: E402
import prover_lean  # noqa: E402
from cartesian_ai.prover import engine, keys, policy, search  # noqa: E402
from cartesian_ai.prover import prover_data as pd  # noqa: E402
from cartesian_ai.prover import theories as th  # noqa: E402
from cartesian_ai.prover.lean_server import LeanServer  # noqa: E402
from cartesian_ai.prover.prover_check import check_proofs, freeze  # noqa: E402
from cartesian_ai.prover.render import STEP_NAME, render_step  # noqa: E402
from cartesian_ai.prover.terms import (  # noqa: E402
    FunDef,
    Rule,
    Theorem,
    Theory,
    evaluate,
    parse,
    subterms,
    type_of,
    value_size,
)

GEN = replace(th.GenConfig(), max_terms=500)
TINY = pd.CorpusConfig(
    train_theories=24, val_theories=2, test_theories=2, a_items=2, b_items=2, false_items=2, a_share=0.1, b_share=0.15,
    teacher_calls=48, shard_theories=10, gen=GEN,
)  # fmt: skip


def anything(fd, earlier):
    return True


def sampled(count):
    out = []
    for i in range(count):
        theory = th.sample_theory(random.Random(f"data tests {i}"), GEN, anything, f"T{i}")
        if theory is not None:
            out.append(theory)
    return out


THEORIES = sampled(40)
ARITY = {"f0": 2, "f1": 2, "f2": 1, "f3": 2}


def fun(name, args, ret, rec_arg, *eqs):
    return FunDef(name, tuple(args), ret, rec_arg, tuple((parse(a, ARITY), parse(b, ARITY)) for a, b in eqs))


ADD = fun("f0", "NN", "N", 0, ("f0 Z p0", "p0"), ("f0 S p0 p1", "S f0 p0 p1"))
ADD_RIGHT = fun("f0", "NN", "N", 1, ("f0 p0 Z", "p0"), ("f0 p0 S p1", "S f0 p0 p1"))
COUNT = fun("f0", "NL", "N", 1, ("f0 p0 NIL", "p0"), ("f0 p0 CONS p1 p2", "S f0 p0 p2"))
COUNT_FLIPPED = fun("f0", "LN", "N", 0, ("f0 NIL p0", "p0"), ("f0 CONS p0 p1 p2", "S f0 p1 p2"))
LESS = fun("f0", "NN", "B", 0, ("f0 Z p0", "TRUE"), ("f0 S p0 Z", "FALSE"), ("f0 S p0 S p1", "f0 p0 p1"))


def skeleton(fd):
    return keys.skeleton(fd, {}).skeleton


def output(fd):
    return keys.behaviours([fd])["f0"]


class GeneratorTest(unittest.TestCase):
    def test_compiled_functions_agree_with_the_evaluator(self):
        checked = 0
        for theory in [golden.golden_theory()[0], *THEORIES]:
            funs = {fd.name: fd for fd in theory.funs}
            compiled = th.compile_funs(theory.funs)
            for fd in theory.funs:
                for x in th.fixed_inputs(fd.args)[:20]:
                    env = {f"v{i}": value for i, value in enumerate(x)}
                    call = (fd.name, *((v,) for v in env))
                    try:
                        value = compiled[fd.name](*x)
                    except th.ValueLimit:
                        continue
                    self.assertEqual(value, evaluate(call, env, funs))
                    self.assertEqual(value, th.eval_compiled(call, env, compiled))
                    checked += 1
        self.assertGreater(checked, 1000)

    def test_value_limits(self):
        double = fun("f2", "N", "N", 0, ("f2 Z", "S Z"), ("f2 S p0", "f0 f2 p0 f2 p0"))
        compiled = th.compile_funs([ADD, double])
        self.assertEqual(compiled["f2"](5), 32)
        with self.assertRaises(th.ValueLimit):
            compiled["f2"](9)
        with self.assertRaises(th.ValueLimit):
            th.compile_funs([ADD], max_calls=50)["f0"](60, 1)
        fourfold = fun("f2", "N", "N", 0, ("f2 Z", "S Z"), ("f2 S p0", "f0 f0 f2 p0 f2 p0 f0 f2 p0 f2 p0"))
        self.assertFalse(th.is_degenerate(double, [ADD]))
        self.assertTrue(th.is_degenerate(fourfold, [ADD]))

    def test_theories_follow_the_configuration(self):
        returns, functions = Counter(), 0
        for theory in THEORIES:
            self.assertTrue(GEN.min_funs <= len(theory.funs) <= GEN.max_funs)
            earlier = []
            for fd in theory.funs:
                self.assertFalse(th.is_degenerate(fd, earlier))
                self.assertTrue(any(fd.name in str(rhs) for _, rhs in fd.eqs), "no recursion")
                earlier.append(fd)
                returns[fd.ret] += 1
                functions += 1
            for fd in theory.funs:
                self.assertTrue(all(value_size(v, fd.ret) <= 200 for v in self.outputs(fd, theory)))
        self.assertGreater(returns["N"], returns["B"])
        self.assertGreater(min(returns[ty] for ty in "NLB"), 0.05 * functions)

    @staticmethod
    def outputs(fd, theory):
        compiled = th.compile_funs(theory.funs)
        return [compiled[fd.name](*x) for x in th.fixed_inputs(fd.args)]

    def test_bool_functions_may_test_their_own_result(self):
        """Without this, functions such as `even` cannot occur, and few theories have side conditions."""
        found = 0
        for i in range(120):
            fd = th._sample_fun(random.Random(i), "f0", "B", "single", (), GEN)
            found += fd is not None and any(s[0] == "SEL" and s[1][0] == "f0" for _, r in fd.eqs for s in subterms(r))
        self.assertGreater(found, 3)

    def test_share_of_conditional_items(self):
        plain = Theorem("T1.s1", "T1", (("v0", "N"),), None, ("v0",), ("v0",), ())
        with_condition = replace(plain, hyp=(("v0",), ("Z",)))
        offers = [[plain]] * 12 + [[plain, with_condition] * 3] * 8 + [[]] * 5
        rate = pd.conditional_rate(offers, 0.15)
        self.assertAlmostEqual(rate, 0.375)
        self.assertEqual(pd.conditional_rate(offers[:12], 0.15), 0.0)
        self.assertEqual(pd.conditional_rate([*offers[:12], offers[12]], 0.15), 1.0)
        rng = random.Random(0)
        chosen = [t for _ in range(100) for ts in offers for t in th.select(ts, rng, 1, rate)]
        self.assertAlmostEqual(sum(t.hyp is not None for t in chosen) / len(chosen), 0.15, delta=0.03)

    def test_degenerate_functions(self):
        for eqs in (
            (("f0 Z p0", "Z"), ("f0 S p0 p1", "f0 p0 p1")),  # constant
            (("f0 Z p0", "p0"), ("f0 S p0 p1", "f0 p0 p1")),  # projection
            (("f0 Z p0", "S Z"), ("f0 S p0 p1", "S f0 p0 p1")),  # ignores its second argument
        ):
            self.assertTrue(th.is_degenerate(fun("f0", "NN", "N", 0, *eqs), []))
        copy = fun("f1", "NN", "N", 1, ("f1 p0 Z", "p0"), ("f1 p0 S p1", "S f1 p0 p1"))
        self.assertTrue(th.is_degenerate(copy, [ADD]))
        self.assertFalse(th.is_degenerate(ADD, []))
        self.assertFalse(th.is_degenerate(LESS, []))

    def test_conjectures(self):
        conditional = total = 0
        for theory in THEORIES[:15]:
            rng = random.Random(theory.id)
            found, refuted = th.explore(theory, rng, GEN)
            again, _ = th.explore(theory, random.Random(theory.id), GEN)
            self.assertEqual(found, again)
            funs = {fd.name: fd for fd in theory.funs}
            compiled = th.compile_funs(theory.funs)
            rules = th.theory_rules(theory)
            for i, t in enumerate(found):
                types = dict(t.vars)
                self.assertEqual(type_of(t.lhs, types, funs), type_of(t.rhs, types, funs))
                self.assertFalse(th.is_trivial(t, rules))
                self.assertFalse(any(th.is_instance(t, old) for old in found[:i]))
                self.assertEqual(th.refute(t, compiled)[0], None)
                conditional += t.hyp is not None
                total += 1
            for wrong in refuted[:20]:
                t, env = wrong.theorem, {v: evaluate(value, {}, {}) for v, value in wrong.env}
                if t.hyp is not None:
                    self.assertEqual(evaluate(t.hyp[0], env, funs), evaluate(t.hyp[1], env, funs))
                self.assertNotEqual(evaluate(t.lhs, env, funs), evaluate(t.rhs, env, funs))
            self.assertLessEqual(len(th.select(found, rng, 3, 0.15)), 3)
        self.assertGreater(total, 100)
        self.assertGreater(conditional, 10)

    def test_instances(self):
        def theorem(types, lhs, rhs, hyp=None):
            vs = tuple((f"v{i}", ty) for i, ty in enumerate(types))
            hyp = None if hyp is None else tuple(parse(s, ARITY) for s in hyp)
            return Theorem("T0.s1", "T0", vs, hyp, parse(lhs, ARITY), parse(rhs, ARITY), ())

        swap = theorem("NN", "f0 v0 v1", "f0 v1 v0")
        self.assertTrue(th.is_instance(theorem("N", "f0 S v0 Z", "f0 Z S v0"), swap))
        self.assertTrue(th.is_instance(theorem("NN", "f0 v1 v0", "f0 v0 v1", ("f1 v0 v1", "Z")), swap))
        self.assertFalse(th.is_instance(theorem("N", "f0 v0 Z", "v0"), swap))
        self.assertFalse(th.is_instance(swap, theorem("NN", "f0 v0 v1", "f0 v1 v0", ("f1 v0 v1", "Z"))))

    def test_json_round_trip(self):
        theory, _ = golden.golden_theory()
        self.assertEqual(th.theory_from_json(json.loads(json.dumps(th.theory_to_json(theory)))), theory)
        ((found, _),) = search.search_many([(theory.theorems[1], theory)], pd.GoalSize(), pd.Budget(40), 0)
        for n in found.nodes:
            back = th.goal_from_json(json.loads(json.dumps(th.goal_to_json(n.goal))), th.arities(theory.funs))
            self.assertEqual(back, n.goal)


class KeyTest(unittest.TestCase):
    def test_skeleton(self):
        moved = fun("f0", "NN", "N", 0, ("f0 Z p0", "S S p0"), ("f0 S p0 p1", "S S S f0 p0 p1"))
        self.assertEqual(skeleton(ADD), skeleton(moved), "constants and successors are erased")
        self.assertEqual(skeleton(COUNT), skeleton(COUNT_FLIPPED), "the order of arguments does not matter")
        self.assertEqual(skeleton(ADD), skeleton(ADD_RIGHT))
        accumulate = fun("f0", "NN", "N", 0, ("f0 Z p0", "p0"), ("f0 S p0 p1", "f0 p0 S p1"))
        self.assertNotEqual(output(ADD), output(LESS))
        self.assertEqual(output(ADD), output(accumulate))
        self.assertNotEqual(skeleton(ADD), skeleton(LESS))

    def test_skeleton_follows_called_functions(self):
        twice = fun("f2", "N", "N", 0, ("f2 Z", "Z"), ("f2 S p0", "f0 f2 p0 p0"))
        a = keys.skeletons([ADD, twice])["f2"]
        flipped = fun("f2", "N", "N", 0, ("f2 Z", "Z"), ("f2 S p0", "f0 p0 f2 p0"))
        b = keys.skeletons([ADD_RIGHT, flipped])["f2"]
        c = keys.skeletons([replace(LESS, ret="N"), twice])["f2"]
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)

    def test_behaviour(self):
        self.assertEqual(output(ADD), output(ADD_RIGHT))
        self.assertEqual(output(COUNT), output(COUNT_FLIPPED))
        self.assertNotEqual(output(ADD), output(COUNT))

    def test_statement_keys(self):
        flip = {"f0": lambda a, b: ("f0", b, a)}

        def swap_calls(t):
            args = [swap_calls(a) for a in t[1:]]
            return flip[t[0]](*args) if t[0] in flip else (t[0], *args)

        t = Theorem("T0.s1", "T0", (("v0", "N"), ("v1", "L")), None, parse("f0 v0 CONS Z v1", ARITY), ("v0",), ())
        key = keys.statement_key(t, keys.skeletons([COUNT]))
        turned = replace(t, vars=(("v3", "L"), ("v1", "N")), lhs=("v1",), rhs=parse("f0 v1 CONS Z v3", ARITY))
        self.assertEqual(key, keys.statement_key(turned, keys.skeletons([COUNT])))
        other = replace(t, lhs=swap_calls(t.lhs))
        self.assertEqual(key, keys.statement_key(other, keys.skeletons([COUNT_FLIPPED])))
        changed = replace(t, lhs=parse("f0 v0 CONS S Z v1", ARITY))
        self.assertNotEqual(key, keys.statement_key(changed, keys.skeletons([COUNT])))
        self.assertEqual(keys.shape(t, [COUNT]), keys.shape(changed, [COUNT]))
        self.assertEqual(keys.shape(t, [COUNT]), keys.shape(turned, [COUNT]))
        self.assertNotEqual(keys.shape(t, [COUNT]), keys.shape(replace(t, hyp=(("v0",), ("Z",))), [COUNT]))
        # The same statement, written with a function whose arguments are exchanged, has the same shape.
        self.assertEqual(keys.shape(t, [COUNT]), keys.shape(other, [COUNT_FLIPPED]))

    def test_split_shares(self):
        sides = Counter(keys.side_of(keys.digest(str(i)), "salt") for i in range(20000))
        for side, share in (("test", 0.15), ("val", 0.05), ("train", 0.80)):
            self.assertAlmostEqual(sides[side] / 20000, share, delta=0.01)


class CorpusTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.directory.cleanup)
        cls.root = Path(cls.directory.name) / "corpus"
        cls.meta = pd.build_corpus(TINY, cls.root, workers=1, lean=False, log=lambda *_: None)

    def planted(self):
        root = Path(self.directory.name) / f"copy-{self.id().rpartition('.')[2]}"
        shutil.rmtree(root, ignore_errors=True)
        shutil.copytree(self.root, root)
        return root

    def change_training(self, root, edit):
        path = root / "theories" / "train.jsonl"
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        edit(rows)
        path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

    def test_audit_of_a_clean_corpus(self):
        self.assertEqual(set(pd.audit_leakage(self.root).values()), {0})
        self.assertFalse(self.meta["lean_checked"])
        self.assertGreater(self.meta["counts"]["training states"], 50)

    def test_tiers(self):
        for tier, items in (("val_defs", 4), ("C_defs", 4), ("A_theorem", 2), ("B_shape", 2)):
            found = pd.load_theories(self.root, tier)
            self.assertEqual(sum(len(t.theorems) for t in found), items)
            self.assertEqual(sum(bool(t.lemmas) for t in found), len(found) // 2)
            for theory in found:
                self.assertLessEqual(len(theory.lemmas), 4)
                for t in theory.theorems:
                    self.assertEqual(t.lemmas, tuple(lemma.rule.name for lemma in theory.lemmas))
                side = {"val_defs": "val", "C_defs": "test"}.get(tier, "train")
                for k in keys.skeletons(theory.funs).values():
                    self.assertEqual(keys.side_of(k.skeleton, TINY.salt), side)
        rows = [json.loads(s) for s in (self.root / "theories" / "F_false.jsonl").read_text().splitlines()]
        self.assertEqual(len(rows), 2)
        for row in rows:
            theory = th.theory_from_json(row)
            funs = {fd.name: fd for fd in theory.funs}
            (t,) = theory.theorems
            env = {v: evaluate(parse(value, {}), {}, {}) for v, value in row["counterexamples"][t.id]}
            self.assertNotEqual(evaluate(t.lhs, env, funs), evaluate(t.rhs, env, funs))

    def test_states_and_labels(self):
        solved = failed = 0
        for split in ("train", "val"):
            for state, record in pd.load_states(self.root, split):
                if record["size"] is None:
                    self.assertEqual(record["good"], [])
                    self.assertGreaterEqual(record["calls"], TINY.unsolved_after)
                    failed += 1
                    continue
                solved += 1
                self.assertTrue(record["good"])
                # Some good action leaves goals whose known proofs have one call less in total.
                for i in record["good"]:
                    out = engine.apply(state.goal, state.actions[i], state.rules)
                    self.assertEqual(record["size"] == 1, all(out.done), record)
        self.assertGreater(solved, 50)
        self.assertGreater(failed, 5)

    def test_goals_of_one_norm_are_limited(self):
        theory = pd.load_theories(self.root, "train")[0]
        most = 0
        for t in theory.theorems:
            taught = pd.teach(t, theory, 256)
            kept = {}
            for limit in (0, 4, 10**6):
                cfg = replace(TINY, easy_states=limit, states_per_theorem=10**6)
                records = pd.state_records(taught, t, random.Random(0), cfg)
                easy = [
                    n
                    for n, r in enumerate(records)
                    if n and r["size"] == 1 and r["good"][0] == 0 and self.starts_with_norm(r, theory, t)
                ]
                kept[limit] = len(records) - len(easy), len(easy)
            self.assertEqual(len({rest for rest, _ in kept.values()}), 1)
            self.assertEqual([kept[0][1], kept[4][1]], [0, min(4, kept[10**6][1])])
            most = max(most, kept[10**6][1])
        self.assertGreater(most, 4)

    def starts_with_norm(self, record, theory, t):
        return pd.load_state(record, theory, th.theory_rules(theory, t.lemmas), t).actions[0].kind == "norm"

    def test_labels_of_short_proofs_are_complete(self):
        """Every action that starts a proof of the stored size, and only those, for sizes up to 3. The sizes are computed
        here by plain recursion, without the memory and the bounds of `ShortProofs`."""

        def least(goal, rules, inductions, limit):
            return min((after(goal, a, rules, inductions, limit) for a in pd.listed_actions(goal, rules, inductions)[0]), default=99) if limit else 99  # fmt: skip

        def after(goal, a, rules, inductions, limit):
            out = engine.apply(goal, a, rules)
            inductions += a.kind == "ind"
            return 1 + sum(least(k, rules, inductions, limit - 1) for k, done in zip(out.kids, out.done) if not done)

        checked = more = 0
        for state, record in pd.load_states(self.root, "train"):
            if record["size"] is None or record["size"] > 3 or len(state.actions) > 12:
                continue
            found = [after(state.goal, a, state.rules, record["inductions"], record["size"]) for a in state.actions]
            self.assertEqual(min(found), record["size"])
            self.assertEqual([i for i, n in enumerate(found) if n == record["size"]], record["good"])
            checked += 1
            more += len(record["good"]) > 1
        self.assertGreater(checked, 50)
        self.assertGreater(more, 10)

    def test_functions_and_statements_do_not_crowd_a_tier(self):
        cfg = replace(TINY, function_share=0.0)
        with pd._Workers(1, {"cfg": cfg, "withheld": {"test": pd.tip_withheld()}}) as pool:
            sampled, tries = pd._sample_side(pool, "test", 12, cfg)
        uses = Counter(b for e in sampled for b in set(e.behaviours))
        self.assertEqual(len(sampled), 20)
        self.assertGreater(tries, 20)
        self.assertEqual(max(uses.values()), 2)
        e = sampled[0]
        known = set()
        first = pd._new_items(e, "test", random.Random(0), 2, 0.0, known)
        self.assertEqual(len(known), 2)
        second = pd._new_items(e, "test", random.Random(0), 2, 0.0, known)
        self.assertFalse({t.id for t in first} & {t.id for t in second})
        canon = keys.skeletons(e.theory.funs)
        known |= {keys.statement_key(t, canon) for t in e.items("test")}
        self.assertEqual(pd._new_items(e, "test", random.Random(0), 2, 0.0, known), [])

    def test_labels_start_shortest_known_proofs(self):
        theory = pd.load_theories(self.root, "train")[0]
        t = theory.theorems[0]
        for t in theory.theorems:
            taught = pd.teach(t, theory, 128)
            sizes = taught.search.proof_sizes()
            for n in taught.search.nodes:
                if n.proved and n.actions is not None:
                    self.assertEqual(sizes[n.index], self.shortest(n))
                    self.assertTrue(taught.search.shortest_actions(n, sizes))

    def shortest(self, node):
        if node.closer is not None:
            return 0
        options = [ks for ks in node.executed.values() if ks is not None and all(k.proved for k in ks)]
        return min(1 + sum(self.shortest(k) for k in ks) for ks in options)

    def test_result_does_not_depend_on_the_number_of_workers(self):
        root = Path(self.directory.name) / "two"
        meta = pd.build_corpus(TINY, root, workers=2, lean=False, log=lambda *_: None)
        self.assertEqual(meta["sha256"], self.meta["sha256"])

    def test_existing_directory_is_not_overwritten(self):
        with self.assertRaises(FileExistsError):
            pd.build_corpus(TINY, self.root, lean=False)

    def test_one_step_items_can_be_left_out(self):
        def one_step(root, tier):
            return [
                th.is_one_step(t, th.theory_rules(theory))
                for theory in pd.load_theories(root, tier)
                for t in theory.theorems
            ]

        root = Path(self.directory.name) / "harder"
        meta = pd.build_corpus(replace(TINY, skip_one_step=True), root, lean=False, log=lambda *_: None)
        self.assertTrue(any(any(one_step(self.root, tier)) for tier in pd.EVAL_TIERS))
        for tier in pd.EVAL_TIERS:
            self.assertFalse(any(one_step(root, tier)), tier)
        self.assertTrue(any(one_step(root, "train")))
        self.assertEqual(set(pd.audit_leakage(root).values()), {0})
        self.assertNotEqual(meta["sha256"], self.meta["sha256"])

    def test_one_step_theorems(self):
        theory = Theory("T1", (ADD,), (), ())
        x, y, z = ("v0",), ("v1",), ("v2",)
        rules = th.theory_rules(theory)

        def theorem(lhs, rhs, count):
            return Theorem("T1.s1", "T1", tuple((f"v{i}", "N") for i in range(count)), None, lhs, rhs, ())

        # x + 0 = x and associativity still need the induction hypothesis after `norm`.
        self.assertFalse(th.is_one_step(theorem(("f0", x, ("Z",)), x, 1), rules))
        self.assertFalse(th.is_one_step(theorem(("f0", ("f0", x, y), z), ("f0", x, ("f0", y, z)), 3), rules))
        is_zero = fun("f2", "N", "B", 0, ("f2 Z", "TRUE"), ("f2 S p0", "FALSE"))
        both = th.theory_rules(Theory("T1", (ADD, is_zero), (), ()))
        self.assertTrue(th.is_one_step(theorem(("f2", ("f0", x, ("S", y))), ("FALSE",), 2), both))

    # Planted leaks

    def plant_statement(self, tier, change):
        """Copies an evaluation theorem with its functions into the training file, after `change`."""
        root = self.planted()
        theory = next(t for t in pd.load_theories(root, tier) if t.theorems)
        row = th.theory_to_json(replace(theory, id="T77", lemmas=(), theorems=theory.theorems[:1]))
        row["theorems"][0]["id"] = "T77.s1"
        row["theorems"][0]["lemmas"] = []
        change(row["theorems"][0], row)
        self.change_training(root, lambda rows: rows.append(row))
        return pd.audit_leakage(root)

    def test_renamed_theorem(self):
        def rename(t, row):
            t.update(json.loads(re.sub(r"v([0-9])", r"v1\1", json.dumps(t))))

        found = self.plant_statement("A_theorem", rename)
        self.assertEqual((found["theorems"], found["skeletons"]), (1, 0))
        self.assertGreater(found["tier A instances"], 0)

    def test_swapped_sides(self):
        def swap(t, row):
            t["lhs"], t["rhs"] = t["rhs"], t["lhs"]

        self.assertEqual(self.plant_statement("A_theorem", swap)["theorems"], 1)
        self.assertEqual(self.plant_statement("B_shape", swap)["tier B shapes"], 1)

    def test_theorem_as_a_lemma(self):
        root = self.planted()
        theory = pd.load_theories(root, "A_theorem")[0]
        rule = th.lemma_rule(theory.theorems[0], "lem0")
        row = th.theory_to_json(replace(theory, id="T77", lemmas=(), theorems=()))
        row["lemmas"] = [{"rule": th.rule_to_json(rule), "proof": "exact rfl"}]
        self.change_training(root, lambda rows: rows.append(row))
        self.assertEqual(pd.audit_leakage(root)["theorems"], 1)

    def test_changed_constant(self):
        """An extra successor in a statement keeps its shape, and one in a definition keeps its skeleton."""

        def statement(t, row):
            t["rhs"] = t["rhs"].replace("Z", "S Z") if "Z" in t["rhs"] else t["rhs"]
            t["lhs"] = t["lhs"].replace("Z", "S Z")

        self.assertEqual(self.plant_statement("B_shape", statement)["tier B shapes"], 1)

        def definition(t, row):
            for f in row["funs"]:
                for eq in f["eqs"]:
                    eq[1] = eq[1].replace("Z", "S Z")

        self.assertGreater(self.plant_statement("C_defs", definition)["skeletons"], 0)

    def test_addition_by_recursion_on_the_other_argument(self):
        """A held-out function in another formulation is found by its behaviour."""
        root = self.planted()
        path = root / "theories" / "C_defs.jsonl"
        held = th.theory_to_json(th.Theory("T200099", (ADD,), (), ()))
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(held) + "\n")
        # Addition by recursion on the other argument alone would already have the same skeleton. This one takes a
        # successor from both arguments at once.
        other = fun("f0", "NN", "N", 1, ("f0 p0 Z", "p0"), ("f0 Z S p0", "S p0"), ("f0 S p0 S p1", "S S f0 p0 p1"))
        self.assertNotEqual(skeleton(other), skeleton(ADD))
        row = th.theory_to_json(th.Theory("T77", (other,), (), ()))
        self.change_training(root, lambda rows: rows.append(row))
        # `max` of the external problems has the skeleton of this definition, so only the behaviour is compared here.
        self.assertEqual(pd.audit_leakage(root)["behaviours"], 1)

    def test_evaluation_goal_as_a_training_subgoal(self):
        root = self.planted()
        theory = pd.load_theories(root, "A_theorem")[0]
        t = theory.theorems[0]
        self.change_training(root, lambda rows: rows.append(th.theory_to_json(replace(theory, id="T77", theorems=()))))
        goal = th.goal_to_json(engine.mirrored(engine.initial_goal(t)[0]))
        ih = {"name": "ih0", "kind": "ih", "binders": [], "lhs": goal["lhs"], "rhs": goal["rhs"]}
        extra = {"name": "h1", "kind": "hyp", "binders": [], "lhs": "TRUE", "rhs": "TRUE"}
        record = {
            "theory": "T77", "lemmas": [], "theorem": "T77.s1", "inductions": 1, "actions": 1, "good": [0], "size": 1,
            "calls": 1, "goal": {**goal, "ihs": [ih], "hyps": [*goal["hyps"], extra]},
        }  # fmt: skip
        with (root / "states" / "train-00000.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
        found = pd.audit_leakage(root)
        self.assertEqual(found["states"], 1)
        with self.assertRaises(pd.HeldOutLeakError):
            pd.require_clean(root)

    def test_shape_of_an_evaluation_item_as_a_training_subgoal(self):
        """The statement is about other functions, so only its shape gives it away."""
        root = self.planted()
        theory = pd.load_theories(root, "B_shape")[0]
        goal = engine.initial_goal(theory.theorems[0])[0]
        held = pd.held_out(root)
        canon = {fd.name: keys.FunKey(f"other {fd.name}", tuple(range(len(fd.args)))) for fd in theory.funs}
        self.assertFalse(held.statements.intersection(keys.goal_keys(goal, canon)))
        self.assertTrue(pd.gives_away(goal, theory.funs, canon, held))
        shapeless = replace(held, shapes=frozenset())
        self.assertFalse(pd.gives_away(goal, theory.funs, canon, shapeless))

        row = th.theory_to_json(replace(theory, id="T77", lemmas=(), theorems=()))
        self.change_training(root, lambda rows: rows.append(row))
        record = {"theory": "T77", "goal": th.goal_to_json(goal)}
        with (root / "states" / "train-00000.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
        self.assertEqual(pd.audit_leakage(root)["tier B shapes of states"], 1)

    def test_generalisation_of_a_tier_a_item_as_a_training_subgoal(self):
        """The item is an instance of the goal, so proving the goal proves the item."""
        theory = Theory("T1", (ADD,), (), ())
        canon = keys.skeletons(theory.funs)
        types = tuple((f"v{i}", "N") for i in range(3))
        x, y = ("v0",), ("v1",)
        item = Theorem("T300000.s1", "T300000", types[:2], None, ("f0", ("S", x), y), ("f0", y, ("S", x)), ())
        held = pd.HeldOut(*[frozenset()] * 4, pd._by_functions([keys.canonical_theorem(item, canon)]))
        # The third variable of the goal does not occur in it.
        general = engine.Goal(types, (), (), ("f0", x, y), ("f0", y, x))
        self.assertTrue(pd.gives_away(general, theory.funs, canon, held))
        self.assertTrue(pd.gives_away(engine.mirrored(general), theory.funs, canon, held))
        self.assertFalse(pd.gives_away(replace(general, rhs=x), theory.funs, canon, held))
        instance = replace(general, lhs=("f0", ("S", ("Z",)), y), rhs=("f0", y, ("S", ("Z",))))
        self.assertFalse(pd.gives_away(instance, theory.funs, canon, held))
        # A goal that holds only under a hypothesis is not more general than a statement without one.
        hyp = Rule("h0", "hyp", (), ("f0", x, y), ("Z",))
        self.assertFalse(pd.gives_away(replace(general, hyps=(hyp,)), theory.funs, canon, held))

        root = self.planted()
        with (root / "theories" / "A_theorem.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(th.theory_to_json(Theory("T300000", (ADD,), (), (item,)))) + "\n")
        self.change_training(root, lambda rows: rows.append(th.theory_to_json(replace(theory, id="T77"))))
        with (root / "states" / "train-00000.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"theory": "T77", "goal": th.goal_to_json(general)}) + "\n")
        found = pd.audit_leakage(root)
        self.assertEqual((found["states above tier A"], found["states"]), (1, 0))

    def test_overlaps_among_the_evaluation_tiers(self):
        root = self.planted()
        tested = pd.load_theories(root, "C_defs")[0]
        path = root / "theories" / "val_defs.jsonl"
        clean = path.read_text(encoding="utf-8")
        for funs in (tested.funs, (ADD,)):  # addition occurs in the external problems
            path.write_text(clean + json.dumps(th.theory_to_json(Theory("T100099", funs, (), ()))) + "\n")
            self.assertGreater(pd.audit_leakage(root)["validation functions in a test tier"], 0)
        path.write_text(clean, encoding="utf-8")
        t = replace(tested.theorems[0], id="T200099.s1", theory="T200099", lemmas=())
        with (root / "theories" / "C_defs.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(th.theory_to_json(Theory("T200099", tested.funs, (), (t,)))) + "\n")
        self.assertEqual(pd.audit_leakage(root)["repeated items"], 1)

    def test_configuration(self):
        cfg = pd.CorpusConfig.from_mapping({"train_theories": 7, "gen": {"term_size": 6, "ret_weights": [["N", 1]]}})
        self.assertEqual((cfg.train_theories, cfg.gen.term_size, cfg.gen.ret_weights), (7, 6, (("N", 1),)))
        with self.assertRaises(TypeError):
            pd.CorpusConfig.from_mapping({"train_theoreis": 7})


class LeanTest(unittest.TestCase):
    """The engine, the renderer and both Lean checks on the theories of a corpus, lemmas included."""

    @classmethod
    def setUpClass(cls):
        prover_lean.require_lean(server=True)
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.directory = Path(directory.name)
        cls.root = cls.directory / "corpus"
        cls.meta = pd.build_corpus(replace(TINY, train_theories=16), cls.root, lean=True, log=lambda *_: None)

    def test_teacher_proofs_are_checked(self):
        counts = self.meta["counts"]
        self.assertTrue(self.meta["lean_checked"])
        self.assertGreater(counts["proved"], 5)
        self.assertEqual(counts["proved"], counts["closed"], counts)
        self.assertFalse([k for k in counts if "refused" in k or "rejected" in k], counts)

    def test_steps_and_proofs_of_searches(self):
        theories = pd.load_theories(self.root, "train")
        self.assertTrue(any(theory.lemmas for theory in theories))
        steps, proofs = [], []
        with LeanServer() as server:
            for theory in theories:
                server.load(theory)
                found = {}
                results = search.prove_many(
                    [(t, theory) for t in theory.theorems], policy.Uniform(), search.Budget(64), 0,
                    checker=server, on_step=lambda t, g, a, out: found.setdefault((g, a), out),
                )  # fmt: skip
                self.assertFalse([r.theorem for r in results if r.closed and not r.solved])
                proofs += [(t, r.script) for t, r in zip(theory.theorems, results) if r.solved]
                chosen = random.Random(theory.id).sample(list(found.items()), min(12, len(found)))
                for (goal, action), out in chosen:
                    text = render_step(goal, action, out, theory)
                    verdict = server.check(theory.id, f"{theory.id}.{STEP_NAME}", "", text)
                    self.assertTrue(verdict.ok, f"{verdict.why}\n{text}")
                    steps.append(action.kind)
            self.assertEqual(server.failures, [])
        self.assertGreater(len(steps), 100)
        self.assertGreater(len(proofs), 5)
        frozen, workdir = self.directory / "frozen", self.directory / "work"
        freeze({"train": theories}, frozen)
        verdicts = check_proofs(proofs, workdir, 0, root=frozen)
        self.assertEqual([v.why for v in verdicts.values() if not v.accepted], [])


if __name__ == "__main__":
    unittest.main()
