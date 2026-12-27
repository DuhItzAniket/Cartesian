"""The closed list of training structures for functions, derivatives and curves."""

import json
import math
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartesian_ai.canonical import canonical_form, is_equation_record  # noqa: E402
from cartesian_ai.data_factory import (  # noqa: E402
    generate_explicit_1d_sample,
    generate_implicit_2d_sample,
    generate_symbolic_diff_sample,
    parse_prefix_ids,
)
from cartesian_ai.reranking import SelectionRule  # noqa: E402
from cartesian_ai.scoring import data_misfit, encode_expression, score_prediction  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

try:
    import numpy as np

    from cartesian_ai import closed_list, evaluate
except ImportError:
    np = None

TOK = CartesianMathTokenizer()


def corpus(seed, per_type, disambiguate=True, start=0):
    rng = random.Random(seed)
    out = []
    for i in range(start, start + per_type):
        out.append(generate_explicit_1d_sample(i, rng, TOK, disambiguate_tasks=disambiguate))
        out.append(generate_implicit_2d_sample(i, rng, TOK))
        out.append(generate_symbolic_diff_sample(i, rng, TOK, disambiguate_tasks=disambiguate))
    return out


@unittest.skipIf(np is None, "NumPy is not installed")
class StructureTests(unittest.TestCase):
    def test_evaluation_printing_and_slopes_agree_with_the_expression(self):
        for rec in corpus(1, 60):
            expr, equation = parse_prefix_ids(rec["token_ids"], TOK), is_equation_record(rec)
            form = canonical_form(expr, equation)
            s = closed_list.Structure(expr, equation)
            c = np.array([form.constants])
            x, y = np.array([-1.3, 0.4, 2.2]), np.array([0.7, -1.1, 0.3])
            value, slope = s.evaluate(c, {"x": x, "y": y})
            printed = s.expression(form.constants)
            truth = [expr.eval_scalar(a, b) for a, b in zip(x, y)]
            ratio = value[0][0] / truth[0] if equation else 1.0  # an equation is scaled to leading coefficient 1
            for i in range(3):
                self.assertAlmostEqual(value[0][i], ratio * truth[i], delta=1e-8 * (1 + abs(value[0][i])), msg=rec["id"])
                self.assertAlmostEqual(printed.eval_scalar(x[i], y[i]), value[0][i], delta=1e-8 * (1 + abs(value[0][i])))
                h = 1e-5
                numeric = (printed.eval_scalar(x[i] + h, y[i]) - printed.eval_scalar(x[i] - h, y[i])) / (2 * h)
                self.assertAlmostEqual(np.broadcast_to(slope["x"], (1, 3))[0][i], numeric, delta=1e-4 * (1 + abs(numeric)))
            self.assertEqual(canonical_form(printed, equation).skeleton, form.skeleton, rec["id"])
            self.assertEqual(s.skeleton, form.skeleton)

    def test_the_misfit_is_that_of_the_scoring_module(self):
        for rec in corpus(2, 4):
            if rec["sample_type"] == "symbolic_diff":  # there the residual is an integral instead of Simpson's rule
                continue
            expr = parse_prefix_ids(rec["token_ids"], TOK)
            form = canonical_form(expr, is_equation_record(rec))
            s = closed_list.Structure(expr, is_equation_record(rec))
            fn, total = closed_list._residuals(s, rec["sample_type"], rec["points"])
            moved = [1.02 * v for v in form.constants]
            with mock.patch("cartesian_ai.scoring.refine", lambda _r, e, _f=None: e):
                self.assertAlmostEqual(float(closed_list._cost(fn(np.array([moved])))[0]) / total,
                                       data_misfit(rec, s.expression(moved)), delta=1e-6)

    def test_the_derivative_is_fitted_to_the_function_it_was_drawn_from(self):
        """The input of symbolic_diff is f; the true f' must explain it up to the rounding of the points."""
        for rec in corpus(3, 40):
            if rec["sample_type"] != "symbolic_diff":
                continue
            expr = parse_prefix_ids(rec["token_ids"], TOK)
            s = closed_list.Structure(expr, False)
            fn, total = closed_list._residuals(s, "symbolic_diff", rec["points"])
            # The target is rounded to four digits, which leaves an error of up to 5e-4 relative.
            self.assertLess(float(closed_list._cost(fn(np.array([canonical_form(expr).constants])))[0]) / total, 1e-6, rec["id"])


@unittest.skipIf(np is None, "NumPy is not installed")
class ClosedListTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.closed = closed_list.ClosedList(corpus(10, 400), TOK)
        cls.shared = closed_list.ClosedList(corpus(10, 400, disambiguate=False), TOK)

    def answer(self, closed, rec, type_known=True, rule=closed_list.RULE if np is not None else None):
        return closed.choose(rec, closed.candidates(rec), rule, type_known)

    def test_records_it_has_not_seen_are_recovered(self):
        records = corpus(11, 12)
        marks = [(rec, score_prediction(rec, self.answer(self.closed, rec) or [], TOK)) for rec in records]
        for st, least in (("explicit_1d", 11), ("implicit_2d", 11)):
            self.assertGreaterEqual(sum(m["recovered"] for r, m in marks if r["sample_type"] == st), least, st)
        # a cos(b x + c) and a sin(b x + c') are one function and two skeletons, so agreement is asked for here.
        self.assertGreaterEqual(sum(m["r2_refined"] >= 0.999 for r, m in marks if r["sample_type"] == "symbolic_diff"), 11)

    def test_the_answer_does_not_depend_on_the_true_law(self):
        for rec in corpus(12, 3):
            hidden = {k: rec[k] for k in ("id", "sample_type", "task", "points")}
            self.assertEqual(self.answer(self.closed, rec), self.answer(self.closed, hidden))

    def test_a_smaller_structure_is_preferred_if_it_fits(self):
        """x^2 + b x is contained in x^2 + b x + c; without a penalty the larger one may win, with it it must not."""
        rec = dict(corpus(13, 1)[0])
        xs = [p[0] for p in rec["points"]]
        rec["points"] = [[x, round(0.7 * x * x - 1.3 * x, 5)] for x in xs]
        ids = self.answer(self.closed, rec)
        self.assertEqual(canonical_form(parse_prefix_ids(ids, TOK)).skeleton, "C*x+C*x^2")

    def test_of_equal_fits_the_one_with_ordinary_constants_is_returned(self):
        """sin(b x) and sin((b - 2 pi / dx) x) agree on the 64 points."""
        x = np.linspace(-4, 4, 65)[:-1] + 0.0625
        y = 1.3 * np.sin(1.7 * x)

        def fn(c):
            return c[:, :1] * np.sin(c[:, 1:2] * x) - y

        alias = 1.7 - 2 * math.pi / 0.125
        for starts in ([[1.3, alias], [1.2, 1.6]], [[1.2, 1.6], [1.3, alias]]):
            ends, cost = closed_list.least_squares(fn, starts, np.array([3.0, 2.5]), 1e-13)
            self.assertEqual(len(ends), 2)
            self.assertAlmostEqual(ends[0][1], 1.7, places=6)
            self.assertLess(cost, 1e-12)

    def test_the_list_holds_the_structures_of_the_task_token(self):
        self.assertEqual(set(self.closed.counts()["<TASK:DATA_REG>"]), {"explicit_1d"})
        self.assertEqual(set(self.shared.counts()["<TASK:DATA_REG>"]), {"explicit_1d", "symbolic_diff"})
        self.assertEqual(set(self.shared.counts()["<TASK:SKETCH_2D>"]), {"explicit_1d"})

    def test_the_type_is_read_from_the_input_where_it_can_be(self):
        """A shared token: of all functions only a quadratic, a sinusoid or a Gaussian can be the input of either type."""
        records = [r for r in corpus(17, 24, disambiguate=False) if r["task"] == "<TASK:DATA_REG>"]
        self.assertEqual({r["sample_type"] for r in records}, {"explicit_1d", "symbolic_diff"})
        for rec in records:
            if rec["family"] in ("quadratic", "sinusoid", "gaussian", "poly_diff", "trig_diff", "gauss_diff"):
                continue
            fits = self.shared.candidates(rec)
            self.assertEqual(self.shared.choose(rec, fits, closed_list.RULE, False),
                             self.shared.choose(rec, fits, closed_list.RULE, True), rec["id"])

    def test_an_ambiguous_token_makes_a_quadratic_a_derivative(self):
        """With the shared token the input of f and f' is the same; the derivative is the more frequent answer."""
        rec = next(r for r in corpus(14, 40, disambiguate=False)
                   if r["sample_type"] == "explicit_1d" and r["family"] == "quadratic" and r["task"] == "<TASK:DATA_REG>"
                   and canonical_form(parse_prefix_ids(r["token_ids"], TOK)).skeleton == "C*x+C*x^2+C")
        known, unknown = self.answer(self.shared, rec), self.answer(self.shared, rec, type_known=False)
        self.assertTrue(score_prediction(rec, known, TOK)["recovered"])
        self.assertEqual(canonical_form(parse_prefix_ids(unknown, TOK)).skeleton, "C*x+C")

    def test_the_zero_function_is_not_an_answer_for_a_curve(self):
        rec = next(r for r in corpus(15, 5) if r["sample_type"] == "implicit_2d")
        for entry, fit in self.closed.candidates(rec).answers:
            value, _ = entry.structure.evaluate(np.array([fit.constants]), {"x": np.array([1.7]), "y": np.array([-0.9])})
            self.assertGreater(abs(float(np.broadcast_to(value, (1, 1))[0, 0])), 1e-9, entry.structure.skeleton)

    def test_two_decimals_tell_a_sine_from_a_shifted_cosine(self):
        """One function, two skeletons: closed_list follows their frequency, the prior on the constants the phase."""
        right = {name: 0 for name in ("closed_list", "closed_list_constants")}
        listed = {e.structure.skeleton for e in self.closed.entries["<TASK:SYMBOLIC_DIFF>"]}
        records = [r for r in corpus(18, 90) if r["family"] == "trig_diff"
                   and canonical_form(parse_prefix_ids(r["token_ids"], TOK)).skeleton in listed]
        self.assertGreater(len(records), 10)
        for rec in records:
            fits = self.closed.candidates(rec)
            for name in right:
                m = closed_list.METHODS[name]
                right[name] += score_prediction(rec, self.closed.choose(rec, fits, m.rule, m.type_known, m.constants), TOK)["recovered"]
        self.assertGreaterEqual(right["closed_list_constants"], len(records) - 2)  # cos(b x) has few starts in this small list
        self.assertLess(right["closed_list"], right["closed_list_constants"])

    def test_the_prior_of_a_constant(self):
        entry = closed_list.Entry(None, "explicit_1d", "explicit_1d", 3, np.array([[0.5, 1.2345], [1.25, 0.1], [2.0, 3.3333]]))
        q = entry.round_shares()
        self.assertEqual(q.tolist(), [3.5 / 4, 1.5 / 4])
        spike = 0.01 / (2 * closed_list.ROUND)
        self.assertAlmostEqual(closed_list.log_prior_of_constants(entry, [0.70001, 0.1234]), math.log(q[0] * spike * (1 - q[1])))
        self.assertEqual(closed_list.log_prior_of_constants(entry, []), 0.0)

    def test_the_network_rule_is_that_of_model_selected(self):
        self.assertEqual(closed_list.METHODS["closed_list_network_rule"].rule, evaluate.SelectionRules().select)

    def test_nearest_of_all_is_the_baseline_of_evaluate_without_a_sample(self):
        train = corpus(19, 40)
        a, b = evaluate.NearestNeighbour(train), closed_list.nearest_of_all(iter(train))
        for rec in corpus(20, 10):
            self.assertEqual(a(rec), b(rec))

    def test_unknown_task_and_impossible_fit_give_no_answer(self):
        rec = corpus(16, 1)[0]
        self.assertIsNone(self.answer(self.closed, {**rec, "task": "<TASK:LAGRANGIAN>"}))
        fits = [(e, closed_list.Fit(f.constants, math.inf)) for e, f in self.closed.candidates(rec).answers]
        self.assertIsNone(self.closed.choose(rec, closed_list.Candidates(fits, []), SelectionRule(), True))


@unittest.skipIf(np is None, "NumPy is not installed")
class CommandTests(unittest.TestCase):
    def test_command_checks_the_rows_and_scores_the_same_records(self):
        spec = {"dataset_id": "tiny", "disambiguate": False, "math": (300, 5), "physics": (60, 6), "known": {}}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(evaluate.LEGACY_PRESETS, {"tiny": spec}):
            root = Path(tmp)
            dirs = evaluate.preset_directories(evaluate.CartesianVault(root=tmp), "tiny")
            groups, train, _ = evaluate.select_legacy_split(dirs, {}, 3, 20000, TOK)
            methods = {"constant_guess": evaluate.ConstantGuess(train, TOK), "nearest_neighbour": evaluate.NearestNeighbour(train)}
            rows = [{"group": g, "method": m, **row} for g, records in groups.items()
                    for m, row in evaluate.score_all(records, {k: (lambda r, f, h=h: h(r)) for k, h in methods.items()}, TOK, g)]
            dump = lambda rs: "".join(json.dumps(  # noqa: E731
                {k: evaluate._json_number(v) if isinstance(v, float) else v for k, v in r.items()}) + "\n" for r in rs)
            (root / "rows.jsonl").write_text(dump(rows), encoding="utf-8")
            command = ["--legacy-preset", "tiny", "--vault-root", tmp, "--per-type", "3", "--rows", str(root / "rows.jsonl"),
                       "--out", str(root / "out.json"), "--rows-out", str(root / "closed.jsonl")]
            with mock.patch("builtins.print"):
                self.assertEqual(closed_list.main(command), 0)
            report = json.loads((root / "out.json").read_text(encoding="utf-8"))
            self.assertEqual(report["comparison_with_rows"]["baseline_rows_different"], 0)
            answers = [json.loads(line) for line in (root / "closed.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual({a["method"] for a in answers}, {*closed_list.METHODS, closed_list.NEAREST})
            # Here the sample of nearest_neighbour is the whole training part.
            self.assertEqual({a["id"]: a.get("predicted") for a in answers if a["method"] == closed_list.NEAREST},
                             {r["id"]: r.get("predicted") for r in rows if r["method"] == "nearest_neighbour"})
            scored = {a["id"] for a in answers if a["method"] != closed_list.NEAREST}
            self.assertEqual(scored, {r["id"] for rs in groups.values() for r in rs if r["sample_type"] in closed_list.TYPES})
            # The training part is the one the split leaves over.
            held = {r["id"] for r in evaluate.iter_dataset_records(dirs[0])} - {r["id"] for r in closed_list.training_records(dirs)}
            self.assertLessEqual(scored, held)
            rows[0]["truth"] = "something else"
            (root / "rows.jsonl").write_text(dump(rows), encoding="utf-8")
            with mock.patch("builtins.print"), self.assertRaisesRegex(RuntimeError, "differ"):
                closed_list.main(command)


if __name__ == "__main__":
    unittest.main()
