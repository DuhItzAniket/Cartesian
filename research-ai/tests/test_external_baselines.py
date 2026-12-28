"""Adapters of PySINDy and Operon. The translation and the selection are tested always, the tools only where they are installed."""

import json
import math
import random
import sys
import tempfile
import unittest
import unittest.mock
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartesian_ai import external_baselines as eb  # noqa: E402
from cartesian_ai import external_diagnosis as ed  # noqa: E402
from cartesian_ai.canonical import canonical_form  # noqa: E402
from cartesian_ai.data_factory import (  # noqa: E402
    Binary,
    Const,
    Unary,
    Var,
    _sample_diff_pair,
    _sample_explicit_1d_expr,
    diff_expr,
    generate_explicit_1d_sample,
    generate_symbolic_diff_sample,
    parse_prefix_ids,
    simplify,
)
from cartesian_ai.external_laws import (  # noqa: E402
    Node,
    Untranslatable,
    count_constants,
    infix_node,
    normal_form,
    same_up_to_phase,
    sum_expr,
    without_negligible,
)
from cartesian_ai.identification import equation_structure, evaluate_scalar, split_potential  # noqa: E402
from cartesian_ai.physics_data import generate_physics_sample  # noqa: E402
from cartesian_ai.scoring import record_kind, score_prediction  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

try:
    import numpy as np
except ImportError:
    np = None

TOK = CartesianMathTokenizer()


def missing(package):
    try:
        found = version(package)
    except PackageNotFoundError:
        return f"{package} is not installed (requirements-external.txt)"
    return None if found == eb.VERSIONS[package] else f"{package} {found} is not the pinned version {eb.VERSIONS[package]}"


def var(weight=1.0):
    return Node("variable", weight)


def const(value):
    return Node("constant", value)


def op(name, *args):
    return Node(name, 1.0, args)


def tree(e):
    """An expression of the project as the tree of a tool."""
    if isinstance(e, Const):
        return const(e.value)
    if isinstance(e, Var):
        return var()
    if isinstance(e, Unary):
        return op({"neg": "sub", "sq": "square", "ln": "log"}.get(e.op, e.op), tree(e.arg))
    if e.op == "^":
        return op("mul", *[tree(e.left)] * int(e.right.value))
    return op({"+": "add", "-": "sub", "*": "mul", "/": "div"}[e.op], tree(e.left), tree(e.right))


class TranslationTests(unittest.TestCase):
    def skeleton(self, node, name="q"):
        return canonical_form(sum_expr(normal_form(node, name)), up_to_constant=True).skeleton

    def value(self, node, x, name="q"):
        return evaluate_scalar(sum_expr(normal_form(node, name)), {name: x})

    def test_the_functions_of_the_generators_keep_structure_and_values(self):
        rng, sines = random.Random(3), 0
        for _ in range(300):
            e, family = _sample_explicit_1d_expr(rng, TOK)
            f, df, diff_family = _sample_diff_pair(rng, TOK)
            back = sum_expr(normal_form(tree(e), "x"))
            slope = simplify(diff_expr(sum_expr(normal_form(tree(f), "x"))))
            for x in (-3.1, -1.2, 0.3, 2.2):
                self.assertAlmostEqual(e.eval_scalar(x), back.eval_scalar(x), delta=2e-2, msg=e.to_infix())
                self.assertAlmostEqual(df.eval_scalar(x), slope.eval_scalar(x), delta=2e-2, msg=f.to_infix())
            if family != "sinusoid":  # a phase of 1.57 is a cosine
                self.assertEqual(canonical_form(e).skeleton, canonical_form(back).skeleton, e.to_infix())
            if diff_family != "trig_diff":
                self.assertEqual(canonical_form(df).skeleton, canonical_form(slope).skeleton, f.to_infix())
            sines += diff_family == "trig_diff"
        self.assertGreater(sines, 10)

    def test_sine_and_cosine_with_a_phase_become_one_form(self):
        for name, phase in (("sin", 0.7), ("cos", 0.7 - math.pi / 2), ("sin", 0.7 + math.pi)):
            node = op(name, op("add", var(1.3), const(phase)))
            self.assertEqual(self.skeleton(node), "C*sin(C*q+C)")
            exact = math.sin(1.3 * 0.9 + phase) if name == "sin" else math.cos(1.3 * 0.9 + phase)
            self.assertAlmostEqual(self.value(node, 0.9), exact, places=3)

    def test_identities_of_potentials(self):
        square = op("square", op("add", const(-0.84), op("square", var(1.04))))
        self.assertEqual(self.skeleton(square), "C*q^2+C*q^4")
        half = op("mul", const(2.0), op("square", op("sin", var(0.5))))
        self.assertEqual(self.skeleton(half), "C*cos(C*q)")
        self.assertAlmostEqual(self.value(half, 0.8), 1.0 - math.cos(0.8), places=9)
        shifted = op("sin", op("add", var(-1.0), const(3 * math.pi / 2 + 2e-4)))
        self.assertEqual(self.skeleton(shifted), "C*cos(C*q)")
        self.assertAlmostEqual(self.value(shifted, 0.8), math.sin(-0.8 + 3 * math.pi / 2), places=3)
        kepler = op("div", op("add", const(2.0), var(-3.0)), op("square", var(1.0)))
        self.assertEqual(self.skeleton(kepler), canonical_form(parse("2/q^2-3/q")).skeleton)
        product = op("mul", op("sin", var(2.0)), op("cos", var(0.5)))
        self.assertAlmostEqual(self.value(product, 0.8), math.sin(1.6) * math.cos(0.4), places=9)

    def test_identities_of_functions(self):
        x = 1.7
        cases = {
            "exp": (op("mul", op("exp", op("add", var(0.3), const(0.5))), op("exp", var(0.4))), math.exp(0.7 * x + 0.5)),
            "sqrt": (op("sqrt", op("add", op("square", var(2.0)), const(3.0))), math.sqrt(4 * x * x + 3)),
            "log": (op("log", op("add", op("square", var(2.0)), const(3.0))), math.log(4 * x * x + 3)),
            "square of a root": (op("square", op("sqrt", op("add", var(1.0), const(3.0)))), x + 3),
            "root of a square": (op("sqrt", op("square", var(-2.0))), 2 * x),
            "absolute value": (op("square", op("abs", var(-2.0))), 4 * x * x),
            "quotient": (op("div", const(2.0), op("add", op("square", var(2.0)), const(3.0))), 2 / (4 * x * x + 3)),
        }
        for name, (node, exact) in cases.items():
            self.assertAlmostEqual(self.value(node, x), exact, places=3, msg=name)
        self.assertEqual(self.skeleton(cases["exp"][0]), "C*exp(C*q)")
        self.assertEqual(self.skeleton(cases["absolute value"][0]), "C*q^2")

    def test_exponentials_leave_roots_logarithms_and_absolute_values(self):
        x = 1.3
        for text, skeleton in (("sqrt(exp((-2 * (x)^2)))", "C*exp(C*x^2)"), ("ln((5 * exp((2 * x))))", "C*x+C"), ("abs((-2 * exp(x)))", "C*exp(C*x)"),
                               ("sqrt((3 * (exp(x) * (x)^2)))", None), ("ln((exp(x) * (x)^2))", None), ("sqrt((exp(x) + 1))", None)):
            e = sum_expr(normal_form(infix_node(text), "x"))
            exact = eval(text.replace("^", "**"), {"exp": math.exp, "ln": math.log, "sqrt": math.sqrt, "abs": abs, "x": x})
            self.assertAlmostEqual(evaluate_scalar(e, {"x": x}), exact, delta=2e-3 * abs(exact), msg=text)
            if skeleton is not None:
                self.assertEqual(canonical_form(e).skeleton, skeleton, text)

    def test_written_functions_are_read_back(self):
        rng = random.Random(5)
        for _ in range(200):
            e = _sample_explicit_1d_expr(rng, TOK)[0]
            back = sum_expr(normal_form(infix_node(e.to_infix()), "x"))
            for x in (-2.1, 0.4, 1.9):
                self.assertAlmostEqual(e.eval_scalar(x), back.eval_scalar(x), delta=2e-2, msg=e.to_infix())
        for text in ("(x", "(x ^ 0.5)", "tanh(x)", "y"):
            with self.assertRaises(Untranslatable):
                normal_form(infix_node(text), "x")

    def test_one_structure_up_to_the_phase(self):
        cosine = "(-5.085 * cos(((2.26 * x) + 1)))"
        self.assertTrue(same_up_to_phase(cosine, "(5.09 * sin(((2.26 * x) + -0.5708)))"))
        self.assertTrue(same_up_to_phase(cosine, "(3 * sin(((1.1 * x) + 0.2)))"))  # a structure, whatever the constants
        for other in ("(5.09 * sin((2.26 * x)))", "((5.09 * sin(((2.26 * x) + 1))) + x)", "x", "tanh(x)"):
            self.assertFalse(same_up_to_phase(cosine, other), other)

    def test_no_answer_instead_of_a_wrong_one(self):
        with self.assertRaises(Untranslatable):
            normal_form(op("log", const(-1.0)), "q")
        with self.assertRaises(Untranslatable):
            normal_form(op("tanh", var()), "q")
        with self.assertRaises(Untranslatable):
            normal_form(op("div", var(), const(0.0)), "q")

    def test_constants_that_are_counted(self):
        for node, count in ((op("cos", var(1.0)), 1), (op("cos", var(1.2)), 2), (op("sqrt", op("add", op("square", var(2.0)), const(3.0))), 2),
                            (op("add", op("square", var(2.0)), const(3.0)), 1), (op("sin", op("add", var(1.2), const(0.3))), 3)):
            self.assertEqual(count_constants(normal_form(node, "q")), count)

    def test_only_negligible_terms_are_left_out(self):
        s = normal_form(op("add", op("square", var(1.0)), var(1e-6), op("sin", var(0.01)), const(3.0)), "q")
        points = [i / 10 for i in range(-20, 21)]
        kept = without_negligible(s, lambda e: [evaluate_scalar(e, {"q": v}) for v in points], 1.0)
        self.assertEqual(canonical_form(sum_expr(kept)).skeleton, "C*q^2+C*sin(C*q)+C")
        offset = without_negligible({**s, (): 3e-6}, lambda e: [evaluate_scalar(e, {"q": v}) for v in points], 1.0)
        self.assertEqual(canonical_form(sum_expr(offset)).skeleton, "C*q^2+C*sin(C*q)")

    def test_postfix_order_of_operon(self):
        # q - 2, then its square, then 3 / that: the first argument stands next to the operator.
        nodes = [("constant", 2.0, 0, 0), ("variable", 1.5, 0, 0), ("-", 1.0, 2, 2), ("square", 1.0, 1, 3), ("constant", 3.0, 0, 0), ("/", 1.0, 2, 5)]
        s = normal_form(eb.tree_node(nodes), "q")
        self.assertAlmostEqual(evaluate_scalar(sum_expr(s), {"q": 0.4}), 3.0 / (1.5 * 0.4 - 2.0) ** 2, places=3)
        self.assertEqual(eb.tree_node([("cos q", -1.5, 0, 0)]).args[0].value, -1.5)


def parse(text):
    q = Var("q")
    assert text == "2/q^2-3/q"
    return Binary("-", Binary("/", Const(2.0), Unary("sq", q)), Binary("/", Const(3.0), q))


class SelectionTests(unittest.TestCase):
    def row(self, i, own, path, recovered):
        return {"id": f"r{i}", "sample_type": "t", "kind": "field", "noise_level": 0.0, "fixed": {"a": own}, "paths": {"b": [64, path]}, "recovered": recovered}

    def test_criterion_is_that_of_the_internal_lists(self):
        from cartesian_ai.reranking import SelectionRule, criterion

        self.assertEqual(eb.criterion(1e-4, 3, 81, 5.0), criterion(1e-4, 3, 0.0, 81, SelectionRule(kappa=5.0, lam=0.0)))
        self.assertEqual(eb.criterion(0.0, 1, 81, 5.0), eb.criterion(1e-12, 1, 81, 5.0))

    def test_most_recoveries_then_the_simpler_setting(self):
        path = [[1e-3, 1, 0], [9e-4, 3, 1]]
        rows = [self.row(i, 1, path, [True, False]) for i in range(3)]
        chosen = eb.tune(rows)["chosen"]
        self.assertEqual((chosen["setting"], chosen["kappa"], chosen["recovered"]), ("b", 1.0, 3))
        self.assertEqual(eb.pick(rows[0], "b", 0.0), 1)
        same = eb.tune([self.row(i, 0, path, [True, False]) for i in range(3)])["chosen"]
        self.assertEqual((same["setting"], same["kappa"]), ("a", None))
        small, large = ({"kind": "function", "id": "r", "sample_type": "t", "noise_level": None, "recovered": [True], "fixed": {},
                         "paths": {f"{b} | all | front": [64, [[1e-9, 1, 0]]] for b in names}} for names in (["medium"], ["large", "medium"]))
        self.assertEqual(eb.tune([large])["chosen"]["setting"], eb.tune([small])["chosen"]["setting"])
        self.assertIsNone(eb.pick(self.row(0, None, [], []), "a", None))
        self.assertIsNone(eb.pick(self.row(0, None, [], []), "b", 1.0))

    def test_a_library_without_a_training_term_is_not_chosen(self):
        rows = [{"id": "r", "sample_type": "t", "kind": "trajectory", "noise_level": 0.0, "recovered": [True, False],
                 "fixed": {"small | polynomial | BIC": 0, "small | columns | BIC": 1, "weak0.2 | general | sr3 0.1": 0}, "paths": {}}]
        found = eb.tune(rows)
        self.assertEqual(found["grid"][0]["setting"], "small | polynomial | BIC")
        self.assertEqual((found["chosen"]["setting"], found["best_fixed"]["setting"]), ("small | columns | BIC",) * 2)

    def test_second_order_must_be_clearly_better(self):
        first, second = (eb.Law(lead, (), (), m, 1) for lead, m in (("t", 0.30), ("tt", 0.11)))
        self.assertIs(eb._order_in_time(first, second), first)
        self.assertEqual(eb._order_in_time(first, second._replace(misfit=0.09)).lead, "tt")
        self.assertIs(eb._order_in_time(None, second), second)

    def test_a_run_is_resumed_without_repeating_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "rows.jsonl"
            records = [{"id": f"r{i}"} for i in range(5)]
            self.assertEqual(eb.resume(_echo, records[:3], out, 1, ()), 3)
            with out.open("a", encoding="utf-8") as f:
                f.write('{"id": "r3", "unfin')
            self.assertEqual(eb.resume(_echo, records, out, 1, ()), 2)
            self.assertEqual([r["id"] for r in eb.read_rows(out)], [f"r{i}" for i in range(5)])

    def test_sample_takes_the_first_records_of_every_type(self):
        groups = {"g": [{"id": f"{t}{i}", "sample_type": t} for t in "ab" for i in range(4)]}
        self.assertEqual([r["id"] for r in eb.sampled(groups, 2)], ["a0", "a1", "b0", "b1"])
        self.assertEqual(len(eb.sampled(groups, None)), 8)

    def test_protocol_belongs_to_its_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "protocol.json"
            here = Path(eb.__file__).parent
            good = {name: eb.sha256_text(here / name) for name in eb.CODE}
            path.write_text(json.dumps({"code_sha256": good}), encoding="utf-8")
            eb.load_protocol(path)
            path.write_text(json.dumps({"code_sha256": {**good, eb.CODE[1]: "0"}}), encoding="utf-8")
            with self.assertRaises(RuntimeError):
                eb.load_protocol(path)

    def test_an_answer_longer_than_any_target_is_not_refitted(self):
        rec = generate_explicit_1d_sample(0, random.Random("long"), TOK)
        true = parse_prefix_ids(rec["token_ids"], TOK)
        padded = true
        for i in range(1, 25):  # nothing but length: sin(i x) - sin(i x)
            wave = Unary("sin", Binary("*", Const(float(i)), Var("x")))
            padded = Binary("-", Binary("+", padded, wave), wave)
        ids = eb.encode_expression(padded, rec["task"], TOK)
        self.assertGreater(len(ids), eb.MAX_TOKEN_LEN)
        row = eb.score_answer(rec, ids, TOK)
        self.assertEqual((row["valid"], row["recovered"], row["refitted"]), (True, False, False))
        self.assertGreater(row["r2_refined"], 0.999)
        short = eb.score_answer(rec, rec["token_ids"], TOK)
        self.assertEqual((short["recovered"], short["refitted"]), (True, True))
        self.assertFalse(eb.score_answer(rec, [], TOK)["recovered"])

    def test_recovered_up_to_phase(self):
        row = {"recovered": False, "valid": True, "r2_refined": 1.0, "predicted": "(2 * sin(((1.5 * x) + -0.5708)))", "truth": "(-2 * cos(((1.5 * x) + 1)))"}
        self.assertTrue(eb.recovered_up_to_phase(row))
        for change in ({"r2_refined": 0.99}, {"r2_refined": "-inf"}, {"r2_refined": None}, {"valid": False}, {"truth": "(-2 * cos((1.5 * x)))"}):
            self.assertFalse(eb.recovered_up_to_phase({**row, **change}), change)
        self.assertTrue(eb.recovered_up_to_phase({"recovered": True, "valid": True}))

    def test_the_energy_relation_has_its_own_choice(self):
        rows = [{"id": "r", "sample_type": "t", "kind": "trajectory", "noise_level": 0.0, "recovered": [True, False], "fixed": {},
                 "paths": {"weak0.2 | q | frols": [64, [[0.1, 1, 0]]], "energy | q | frols": [64, [[0.1, 1, 1]]]}}]
        found = eb.tune(rows)
        self.assertEqual((found["chosen"]["setting"], found["energy"]["setting"]), ("weak0.2 | q | frols", "energy | q | frols"))

    def test_judge_marks_the_true_structure_only(self):
        rec = generate_physics_sample(0, random.Random("judge"), TOK, "duffing", 0.0)
        coefs, basis = split_potential(parse_prefix_ids(rec["token_ids"], TOK))
        judge = eb.Judge(rec, TOK)
        right = judge(eb.Law(None, tuple(basis), tuple(0.5 * c for c in coefs), 0.0, 2))  # wrong constants are refitted
        wrong = judge(eb.Law(None, tuple(basis[:1]), (1.0,), 0.0, 1))
        none = judge(None)
        self.assertEqual([judge.recovered[i] for i in (right, wrong, none)], [True, False, False])

    def test_judge_tells_frequencies_apart(self):
        rec = generate_physics_sample(0, random.Random("judge"), TOK, "pendulum", 0.0)
        judge = eb.Judge(rec, TOK)
        laws = [eb.Law(None, (Unary("cos", Binary("*", Const(w), Var("q"))),), (-1.0,), 0.0, 2) for w in (0.8, 1.0)]
        self.assertEqual([judge.recovered[judge(law)] for law in laws], [False, True])


    def test_cause_of_a_miss(self):
        rec = generate_physics_sample(0, random.Random("judge"), TOK, "duffing", 0.0)
        coefs, basis = split_potential(parse_prefix_ids(rec["token_ids"], TOK))
        judge = eb.Judge(rec, TOK)
        right = eb.Law(None, tuple(basis), tuple(coefs), 1e-6, 2)
        smaller, same, larger = (eb.Law(None, terms, (1.0,) * len(terms), 1e-9, len(terms)) for terms in (
            tuple(basis[:1]), (basis[0], Unary("cos", Var("q"))), (*basis, Unary("cos", Var("q")))))
        self.assertIsNone(ed.cause(judge, 64, [right], 1.0))
        self.assertEqual([ed.cause(judge, 64, laws, 1.0) for laws in ([], [same], [smaller, right], [same, right], [larger, right])],
                         ["no_answer", "not_proposed", "other_smaller", "other_same_size", "other_larger"])
        judge.recovered[judge(right)] = False
        self.assertEqual(ed.cause(judge, 64, [right], 1.0), "refit")


#: What is left of a record for the tools; the type only names the kind of record.
INPUT = ("task", "points", "raster_u8_b64", "raster_shape")
SAME_KIND = {"field": "phys_heat", "trajectory": "phys_harmonic", "function": "explicit_1d", "derivative": "symbolic_diff"}


def without_labels(rec):
    return {"id": "x", "sample_type": SAME_KIND[record_kind(rec)], **{k: rec[k] for k in INPUT if k in rec}}


def _echo(rec):
    return dict(rec)


@unittest.skipIf(np is None, "NumPy is not installed")
class LibraryTests(unittest.TestCase):
    def test_force_and_potential_are_the_same_terms(self):
        q = np.array([0.4, 1.1, 2.3])
        for name, (force, term, factor) in eb.FORCE.items():
            for i, v in enumerate(q):
                self.assertAlmostEqual(eb.POTENTIAL[name](q)[i], evaluate_scalar(term, {"q": v}), places=12)
                # dp/dt = c f(q) belongs to V = factor c term(q).
                self.assertAlmostEqual(force(q)[i], -factor * evaluate_scalar(diff_expr(term, "q"), {"q": v}), places=12, msg=name)

    def test_libraries_hold_the_terms_of_the_internal_library(self):
        from cartesian_ai.identification import FIELD_LIBRARY, POTENTIAL_LIBRARY

        self.assertEqual({eb.FIELD_TERMS[n] for n in eb.MATCHED}, set(FIELD_LIBRARY))
        self.assertEqual({t for _, t, _ in eb.FORCE.values()}, set(POTENTIAL_LIBRARY))

    def test_prediction_prefers_the_true_law(self):
        for system in ("duffing", "pendulum", "kepler_radial"):
            rec = generate_physics_sample(0, random.Random(f"external:{system}"), TOK, system, 0.0)
            coefs, basis = split_potential(parse_prefix_ids(rec["token_ids"], TOK))
            points = np.asarray(rec["points"], dtype=float)
            true = eb.Law(None, tuple(basis), tuple(coefs), 0.0, len(basis))
            wrong = true._replace(coefficients=tuple(1.1 * c for c in coefs))
            near, far = eb.prediction_misfits(points, true), eb.prediction_misfits(points, wrong)
            self.assertLess(max(near), 1e-6, system)
            self.assertTrue(all(b > 100 * a for a, b in zip(near, far)), (system, near, far))
            paths = eb.with_predictions(points, {"p": (64, [wrong, true])})
            self.assertEqual(paths["p"], (64, [wrong, true]))
            rows, laws = paths["p | prediction 4"]
            self.assertEqual((rows, eb.choose_law(rows, laws, 1.0).coefficients), (128, true.coefficients))
        away = eb.Law(None, (Binary("/", Const(1.0), Var("q")),), (1e9,), 0.0, 1)
        self.assertEqual(eb.prediction_misfits(points, away), [eb.UNPREDICTABLE] * 3)

    def test_noise_estimate(self):
        rec = generate_physics_sample(0, random.Random("noise"), TOK, "harmonic", 0.0)
        noisy = generate_physics_sample(0, random.Random("noise"), TOK, "harmonic", 0.03)
        self.assertLess(eb.noise_estimate(rec), 1e-3)
        self.assertGreater(eb.noise_estimate(noisy), 1e-2)
        self.assertEqual(eb.noise_estimate(generate_explicit_1d_sample(0, random.Random(1), TOK)), 1e-5)


@unittest.skipIf(np is None or missing("pysindy"), missing("pysindy") or "NumPy is not installed")
class PySINDyTests(unittest.TestCase):
    def test_noise_free_fields(self):
        setting = "K200 H0.22 p6 | matched | ssr residual 1e-09"
        for system in ("heat", "heat_decay", "advection_diffusion", "wave", "klein_gordon", "damped_wave", "burgers", "kdv", "fisher_kpp", "allen_cahn"):
            rec = generate_physics_sample(0, random.Random(f"external:{system}"), TOK, system, 0.0)
            law = eb.answer(rec, "pysindy", setting, 8.0)
            lead, terms, true = equation_structure(parse_prefix_ids(rec["token_ids"], TOK))
            self.assertEqual((law.lead, set(law.terms)), (lead, set(terms)), system)
            found = dict(zip(law.terms, law.coefficients))
            for t, c in zip(terms, true):
                self.assertAlmostEqual(found[t] / c, 1.0, delta=0.05, msg=system)
            self.assertTrue(score_prediction(rec, eb.encode(law, rec, TOK), TOK)["recovered"], system)

    def test_noise_free_trajectories(self):
        cases = (("energy | q | pooled", 0.01, ("harmonic", "duffing", "double_well", "pendulum", "kepler_radial")),
                 ("resampled0.012 | q | frols", 0.02, ("harmonic", "duffing", "double_well", "pendulum")))
        for form, delta, systems in cases:
            for system in systems:
                rec = generate_physics_sample(1, random.Random(f"external:{system}"), TOK, system, 0.0)
                law = eb.answer(rec, "pysindy", form, 8.0)
                coefs, basis = split_potential(parse_prefix_ids(rec["token_ids"], TOK))
                self.assertEqual(set(law.terms), set(basis), (form, system))
                found = dict(zip(law.terms, law.coefficients))
                for t, c in zip(basis, coefs):
                    self.assertAlmostEqual(found[t] / c, 1.0, delta=delta, msg=f"{form} {system}")

    def test_the_answer_does_not_depend_on_labels(self):
        for system, setting in (("kdv", "K200 H0.22 p6 | matched | ssr value 1e-09"), ("double_well", "resampled0.1 | nested | stlsq | prediction 8")):
            rec = generate_physics_sample(0, random.Random(f"external:{system}"), TOK, system, 0.01)
            law = eb.answer(rec, "pysindy", setting, 8.0)
            self.assertIsNotNone(law)
            self.assertEqual(eb.answer(without_labels(rec), "pysindy", setting, 8.0), law)

    def test_a_finer_grid_keeps_the_field_and_reduces_the_error_of_the_weak_form(self):
        rec = generate_physics_sample(0, random.Random("external:kdv"), TOK, "kdv", 0.0)
        field = eb.reconstruct_field(rec)
        fine = ed.finer_field(field)
        self.assertEqual((len(fine.values), len(fine.values[0]), fine.dx), (127, 127, field.dx / 2))
        self.assertLess(np.abs(np.array(fine.values)[::2, ::2] - np.array(field.values)).max(), 1e-9)
        setting, (_, terms, true) = "K200 H0.22 p6 | matched | ssr value 1e-09", equation_structure(parse_prefix_ids(rec["token_ids"], TOK))
        errors = []
        for f in (field, fine):
            law = next(law for law in ed.field_proposals(rec, setting, f)[1] if set(law.terms) == set(terms) and law.lead == eb.FIRST_ORDER)
            errors.append(abs(dict(zip(law.terms, law.coefficients))[terms[-1]] / true[-1] - 1.0))
        self.assertLess(errors[1], 0.5 * errors[0])
        rows, laws = ed.field_proposals(rec, setting, field)
        self.assertEqual(eb.choose_law(rows, laws, 12.0), eb.answer(rec, "pysindy", setting, 12.0))

    def test_one_setting_alone_gives_what_the_whole_grid_gives(self):
        rec = generate_physics_sample(0, random.Random("external:alone"), TOK, "double_well", 0.01)
        settings = (("energy | nested | pooled | prediction 4", 3.0), ("resampled0.04 | q | frols", 8.0), ("energy | q | ssr kappa 1e-06", None),
                    ("difference2 | q | stlsq normalized 0.1", None))
        with unittest.mock.patch.object(eb, "TRAJECTORY_FORMS", ("energy", "difference2", "resampled0.04")):
            fixed, paths = eb.pysindy_answers(rec)
        for setting, kappa in settings:
            whole = fixed[setting] if kappa is None else eb.choose_law(*paths[setting], kappa)
            self.assertIsNotNone(whole, setting)
            self.assertEqual(eb.answer(rec, "pysindy", setting, kappa), whole, setting)

    def test_nested_proposals_contain_the_polynomial_potential(self):
        found = 0
        for i in range(6):
            rec = generate_physics_sample(i, random.Random(f"external:nested:{i}"), TOK, "duffing", 0.01)
            true = set(split_potential(parse_prefix_ids(rec["token_ids"], TOK))[1])
            _, laws = eb.pysindy_answers(rec, "energy | nested | frols")[1]["energy | nested | frols"]
            self.assertEqual(len(laws), len({law.terms for law in laws}))
            found += any(set(law.terms) == true for law in laws)
        self.assertGreaterEqual(found, 5)

    def test_regression_is_that_of_the_sindy_class(self):
        import pysindy as ps

        rec = generate_physics_sample(0, random.Random("external:class"), TOK, "duffing", 0.0)
        points = np.asarray(rec["points"])
        r = eb.trajectory_regression(points, "difference2", general=True)
        library = ps.PolynomialLibrary(degree=3) + ps.CustomLibrary([lambda s: np.sin(s), lambda s: np.cos(s)], [lambda s: f"sin({s})", lambda s: f"cos({s})"])
        model = ps.SINDy(optimizer=ps.STLSQ(threshold=0.1, alpha=1e-5), feature_library=library, differentiation_method=ps.FiniteDifference(order=2))
        model.fit(points[:, 1:], t=points[:, 0])
        self.assertTrue(np.allclose(model.coefficients()[1], eb.fixed_fits(r)["stlsq 0.1 alpha 1e-05"], rtol=1e-6, atol=1e-6))

    def test_a_force_that_depends_on_p_has_no_potential(self):
        r = eb.Regression(["q", "x1"], np.zeros((3, 2)), np.array([1.0, 2.0, 4.0]))
        self.assertIsNone(eb.trajectory_law(r, "difference2", np.array([1.0, 0.1])))
        self.assertIsNotNone(eb.trajectory_law(r, "difference2", np.array([1.0, 0.0])))
        self.assertIsNone(eb.trajectory_law(r, "difference2", np.zeros(2)))


@unittest.skipIf(np is None or missing("pyoperon"), missing("pyoperon") or "NumPy is not installed")
class OperonTests(unittest.TestCase):
    BUDGET = (300, 40, 30)

    def fronts(self, rec, sets):
        return {f"small | {s}": eb.operon_front(rec, s, self.BUDGET) for s in sets}

    def test_translation_has_the_residual_of_the_tool(self):
        rec = generate_physics_sample(0, random.Random("external:residual"), TOK, "pendulum_spring", 0.01)
        q, y, _ = eb.operon_data(rec)
        checked = 0
        for primitives in eb.OPERON_SETS["trajectory"]:
            for model in eb.operon_front(rec, primitives, self.BUDGET):
                law = eb.operon_law(rec, model)
                if law is None:
                    continue
                v = np.array([evaluate_scalar(law.expression("trajectory"), {"q": float(a), "p": 0.0}) for a in q])
                self.assertAlmostEqual(float((y + v).var() / y.var()), model["misfit"], delta=0.05 * model["misfit"] + 1e-4, msg=model["text"])
                checked += 1
        self.assertGreater(checked, 10)

    def test_noise_free_potentials(self):
        for system in ("harmonic", "double_well", "pendulum", "kepler_radial"):
            right = 0
            for i in range(3):
                rec = generate_physics_sample(i, random.Random(f"external:{system}:{i}"), TOK, system, 0.0)
                _, paths = eb.operon_answers(rec, self.fronts(rec, ("polynomial", "columns")))
                law = eb.choose_law(*paths["small | library | front"], 5.0)
                right += score_prediction(rec, eb.encode(law, rec, TOK), TOK)["recovered"]
            self.assertGreaterEqual(right, 2, system)  # a random search may miss one

    def test_functions_and_derivatives(self):
        right = {"function": 0, "derivative": 0}
        for i in range(6):
            for make in (generate_explicit_1d_sample, generate_symbolic_diff_sample):
                rec = make(i, random.Random(f"external:{i}"), TOK, disambiguate_tasks=True)
                _, paths = eb.operon_answers(rec, self.fronts(rec, ("all",)))
                law = eb.choose_law(*paths["small | all | front"], 5.0)
                right[record_kind(rec)] += bool(score_prediction(rec, eb.encode(law, rec, TOK), TOK)["recovered"])
        self.assertGreaterEqual(right["function"], 2)
        self.assertGreaterEqual(right["derivative"], 2)

    def test_the_front_does_not_depend_on_labels(self):
        rec = generate_physics_sample(0, random.Random("external:labels"), TOK, "double_well", 0.01)
        a, b = (eb.operon_front(r, "columns", (100, 10, 20)) for r in (rec, without_labels(rec)))
        self.assertEqual([m["nodes"] for m in a], [m["nodes"] for m in b])

    def test_same_seed_same_answer(self):
        rec = generate_physics_sample(0, random.Random("external:seed"), TOK, "duffing", 0.01)
        a, b = (eb.operon_front(rec, "columns", (100, 10, 20)) for _ in range(2))
        self.assertEqual([m["nodes"] for m in a], [m["nodes"] for m in b])


if __name__ == "__main__":
    unittest.main()
