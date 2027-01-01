"""The hybrid method: trees, state file, fits, priors, proposals, measured points and the choice of the rule."""

import dataclasses
import math
import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    import numpy as np
except ImportError:
    np = None  # type: ignore

from cartesian_ai.canonical import canonical_form  # noqa: E402
from cartesian_ai.data_factory import Binary, Const, Unary, Var, parse_prefix_ids  # noqa: E402
from cartesian_ai.scoring import build_hamiltonian, record_kind  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

if np is not None:
    from cartesian_ai import hybrid, hybrid_eval
    from cartesian_ai.hybrid import Rule, measured_points, problem_of_record, rank, tree_of
    from cartesian_ai.hybrid_state import build_state, library_atom, table_of_records

TOK = CartesianMathTokenizer()
X = Var("x")
SEED = 4711  # of no other set of records


def bell(a, b, c):
    return Binary("+", Binary("*", Const(a), Unary("exp", Binary("*", Const(b), Unary("sq", X)))), Const(c))


@unittest.skipIf(np is None, "needs NumPy")
class HybridTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = {}
        for st in [f"phys_{s}" for s in hybrid_eval.KNOWN_SYSTEMS] + list(hybrid_eval.MATH_TYPES):
            n = 60 if st in hybrid_eval.MATH_TYPES else 40 if "composite" in st else 12
            cls.records[st] = [hybrid_eval.draw_record(st, SEED, i, TOK) for i in range(n)]
        cls.table = table_of_records((r for rs in cls.records.values() for r in rs), TOK)
        cls.state = build_state(cls.table, "test")

    def fresh(self, sample_type, noise=None):
        """A record that is not in the table."""
        for i in range(1000, 2000):
            rec = hybrid_eval.draw_record(sample_type, SEED, i, TOK)
            if (noise is None or rec["noise_level"] == noise) and hybrid_eval.structure_of(rec, TOK) in self.table[record_kind(rec)]:
                return rec
        self.fail("no such record")

    def test_state_file_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            a, b = Path(folder) / "a.txt", Path(folder) / "b.txt"
            hybrid.write_state(self.state, a)
            hybrid.write_state(hybrid.read_state(a), b)
            self.assertEqual(a.read_bytes(), b.read_bytes())
            text = a.read_text()
            a.write_text(text.replace("cartesian-hybrid-state 1", "cartesian-hybrid-state 2"))
            with self.assertRaises(ValueError):
                hybrid.read_state(a)

    def test_state_of_the_repository_has_the_chosen_rules(self):
        import json

        root = Path(__file__).resolve().parents[2]
        state = hybrid.read_state(root / "engines" / "implicate-laws" / "data" / "hybrid_state.txt")
        chosen = json.loads((root / "benchmarks" / "hybrid" / "tuning.json").read_text(encoding="utf-8"))["kinds"]
        self.assertEqual({k: v.rule._asdict() for k, v in state.kinds.items()}, {k: v["rule"] for k, v in chosen.items()})
        rule = json.loads((root / "benchmarks" / "hybrid" / "selection_rule.json").read_text(encoding="utf-8"))
        grid = rule["tuned"]["grid"]
        for kind, v in chosen.items():
            self.assertIn(v["rule"]["unseen"], grid["e"])
            self.assertIn(v["rule"]["lam"], grid["lam"])
            self.assertIn(v["rule"]["kappa"], grid["kappa"]["trajectory" if kind == "trajectory" else "others"])
            if kind != "measured":  # the choice follows from the counts of the grid
                counts = [{Rule(c["kappa"], c["lam"], c["unseen"]): c[name] for c in v["grid"]} for name in ("known", "withheld")]
                self.assertEqual(hybrid_eval.choose_rule(*counts, v["records"]), Rule(**v["rule"]))

    def test_known_laws_of_every_kind(self):
        for sample_type in ("phys_pendulum", "phys_duffing", "phys_heat_decay", "phys_burgers", "explicit_1d", "symbolic_diff", "implicit_2d"):
            rec = self.fresh(sample_type, 0.0 if sample_type.startswith("phys") else None)
            result = rank(problem_of_record(rec), self.state)
            row = hybrid_eval.score_result(rec, result, TOK)
            self.assertTrue(row["recovered_own"], (sample_type, row["structure"], rec["expression_infix"]))
            self.assertLessEqual(result.ranked[0].j, result.ranked[1].j)

    def test_the_label_is_not_read(self):
        rec = self.fresh("phys_duffing", 0.01)
        bare = {k: rec[k] for k in ("sample_type", "task", "points", "raster_u8_b64", "raster_shape")}
        a, b = rank(problem_of_record(rec), self.state), rank(problem_of_record(bare), self.state)
        self.assertEqual([(r.structure, r.j) for r in a.ranked], [(r.structure, r.j) for r in b.ranked])

    def test_withheld_structure_loses_its_share_and_is_still_found(self):
        rec = self.fresh("phys_duffing", 0.0)
        less = build_state(self.table, "test", without=("trajectory", "q^2+q^4"), kinds=("trajectory",))
        shares = {columns for _, columns, _, _ in less.kinds["trajectory"].structures}
        self.assertEqual(len(shares), len(self.table["trajectory"]) - 1)
        first = rank(problem_of_record(rec), less).ranked[0]
        self.assertEqual((first.structure, first.origin), ("V = q^2 + q^4", "terms"))

    def test_constant_outside_its_training_range_in_a_new_structure(self):
        # without the double wells and Duffing oscillators no training record has a negative coefficient of q^2
        rec = self.fresh("phys_double_well", 0.0)
        less = build_state(self.table, "test", without=("trajectory", "q^2+q^4"), kinds=("trajectory",))
        data = less.kinds["trajectory"]
        self.assertGreater(data.densities[data.terms.index("q^2")].centres.min(), 0.0)
        first = rank(problem_of_record(rec), less).ranked[0]
        self.assertEqual(first.structure, "V = q^2 + q^4")
        self.assertLess(first.constants[0], 0.0)

    def test_waves_with_many_periods_but_not_beyond_the_sampling(self):
        x = [0.013 * i for i in range(60)]
        first = rank(measured_points(x, [3.0 * math.sin(65.0 * v + 0.3) for v in x]), self.state).ranked[0]
        self.assertEqual(first.structure, "C*sin(C*x+C)")
        self.assertAlmostEqual(abs(first.constants[1]), 65.0, places=3)
        rng = random.Random(4)
        for law in rank(measured_points(range(10), [rng.gauss(0.0, 1.0) for _ in range(10)]), self.state).ranked:
            tree, constants = tree_of(law.expression, False)
            self.assertLessEqual(hybrid.highest_frequency(tree.terms, np.array([constants]))[0], math.pi * (1.0 + 1e-9))

    def test_library_reaches_the_radial_kepler_problem(self):
        rec = hybrid_eval.draw_record("phys_kepler_radial", SEED, 0, TOK)
        first = rank(problem_of_record({**rec, "noise_level": None}), self.state).ranked[0]
        self.assertEqual((first.structure, first.origin), ("V = 1/q + 1/q^2", "library"))

    def test_priors_sum_to_one(self):
        for kind, leads in (("trajectory", ("",)), ("field", hybrid.LEADS)):
            entries = hybrid.linear_entries(self.state.kinds[kind], leads, 0.3, {})
            self.assertAlmostEqual(sum(e.prior for e in entries), 1.0, places=12)
            self.assertTrue(all(e.prior > 0.0 for e in entries))
        for kind in ("function", "derivative", "curve"):
            rec = self.fresh({"function": "explicit_1d", "derivative": "symbolic_diff", "curve": "implicit_2d"}[kind])
            old, seen = hybrid._log_prior, []
            hybrid._log_prior = lambda prior, q, w: seen.append(prior) or old(prior, q, w)
            try:
                rank(problem_of_record(rec), self.state)
            finally:
                hybrid._log_prior = old
            self.assertAlmostEqual(sum(seen), 1.0, places=12)

    def test_proposals(self):
        # a structure outside all lists is found if and only if it is proposed
        law = Binary("*", Const(1.4), Unary("exp", Binary("*", Const(0.6), Unary("sin", Binary("*", Const(1.1), X)))))
        x = [-4.0 + 8.0 * (i + 0.5) / 64 for i in range(64)]
        problem = hybrid.Problem("function", np.array([[v, round(law.eval_scalar(v), 5)] for v in x]))
        name = tree_of(law, False)[0].name
        self.assertNotIn(name, [r.structure for r in rank(problem, self.state).ranked])
        rough = Binary("*", Const(1.0), Unary("exp", Binary("*", Const(0.4), Unary("sin", Binary("*", Const(1.0), X)))))
        result = rank(problem, self.state, [(-2.0, rough), (-3.0, Var("y"))])
        self.assertEqual((result.ranked[0].structure, result.ranked[0].origin, result.unused_proposals), (name, "proposal", 1))
        self.assertLess(result.ranked[0].misfit, 1e-5)
        # weight 0 gives the classical list, and a proposal lowers the others by no more than ln(1 - w)
        plain, zero = rank(problem, self.state), rank(problem, self.state, [(-2.0, rough)], weight=0.0)
        self.assertEqual([r.structure for r in plain.ranked], [r.structure for r in zero.ranked])
        rec = self.fresh("phys_harmonic", 0.01)
        wrong = build_hamiltonian([1.0], [Unary("cos", Var("q"))])
        a, b = rank(problem_of_record(rec), self.state), rank(problem_of_record(rec), self.state, [(-0.01, wrong)])
        self.assertAlmostEqual(b.ranked[0].log_prior - a.ranked[0].log_prior, math.log(0.5), places=9)
        self.assertEqual(a.ranked[0].structure, b.ranked[0].structure)

    def test_measured_points_do_not_depend_on_units_or_order(self):
        rng = random.Random(3)
        x = [rng.uniform(0.2, 9.0) for _ in range(30)]
        y = [7.0 / v * (1.0 + 0.01 * rng.gauss(0.0, 1.0)) for v in x]
        a = rank(measured_points(x, y), self.state)
        b = rank(measured_points([1e4 * v for v in reversed(x)], [1e-3 * v for v in reversed(y)]), self.state)
        self.assertEqual(a.ranked[0].structure, "C*x^-1")
        self.assertEqual([r.structure for r in a.ranked[:3]], [r.structure for r in b.ranked[:3]])
        self.assertAlmostEqual(b.ranked[0].constants[0] / (10.0 * a.ranked[0].constants[0]), 1.0, places=6)
        self.assertAlmostEqual(a.ranked[0].j, b.ranked[0].j, places=3)

    def test_uncertainties_weigh_the_points(self):
        x = [0.2 + 0.1 * i for i in range(25)]
        y = [3.0 * math.exp(-0.9 * v) for v in x]
        y[5] += 2.0
        good = rank(measured_points(x, y, [0.01] * 5 + [5.0] + [0.01] * 19), self.state).ranked[0]
        self.assertEqual(good.structure, "C*exp(C*x)")
        self.assertAlmostEqual(good.constants[1], -0.9, places=3)
        # without them no law may place a pole beside the wrong point
        self.assertGreater(rank(measured_points(x, y), self.state).ranked[0].misfit, 0.1)

    def test_refused_measurements(self):
        for args in (([1, 2, 3], [1, 2, 3]), ([1] * 6, range(6)), (range(6), [0] * 6), (range(6), [1, 2, 3, math.nan, 5, 6]),
                     (range(6), range(6), [1, 1, 1, 1, 1, 0]), (range(6), range(6), [1, 1]), ([1e100 * v for v in range(6)], range(6)),
                     (range(6), [1e-90 * v for v in range(6)])):
            with self.assertRaises(ValueError):
                measured_points(*args)

    def test_notice_names_laws_that_the_data_do_not_separate(self):
        rng = random.Random(8)
        x = [i / 10 for i in range(12)]
        flat = rank(measured_points(x, [1.0 + 0.2 * v + rng.gauss(0.0, 0.1) for v in x]), self.state)
        self.assertGreater(flat.close, 1)
        self.assertIn(str(flat.close), flat.notice)
        exact = rank(problem_of_record(self.fresh("phys_pendulum", 0.0)), self.state)
        self.assertEqual((exact.close, exact.notice), (1, ""))

    def oscillation(self, change):
        """64 points of H = p^2/2 + 1.5 q^2, changed."""
        t = 0.1 * np.arange(64)
        w = math.sqrt(3.0)
        return hybrid.Problem("trajectory", change(np.stack([t, np.round(np.cos(w * t), 5), np.round(-w * np.sin(w * t), 5)], 1)))

    def test_a_trajectory_outside_the_form_is_not_presented_as_a_law(self):
        self.assertTrue(rank(self.oscillation(lambda d: d * np.array([1.0, 1e6, 1e6])), self.state).described)
        good = rank(self.oscillation(lambda d: d), self.state)
        self.assertTrue(good.described)
        self.assertEqual(good.ranked[0].structure, "V = q^2")
        for scale in ([1000.0, 1.0, 1.0], [1.0, 1.0, 2.0]):  # time in milliseconds; p = m v with m = 2
            r = rank(self.oscillation(lambda d, s=scale: d * np.array(s)), self.state)
            self.assertFalse(r.described)
            self.assertLess(r.ranked[0].explained, 0.8)
            self.assertIn("p = dq/dt", r.notice)
        damped = rank(self.oscillation(lambda d: d * np.exp(-0.3 * d[:, :1] * np.array([0.0, 1.0, 1.0]))), self.state)
        self.assertFalse(damped.described)
        with self.assertRaisesRegex(ValueError, "8 points"):
            rank(self.oscillation(lambda d: d[:7]), self.state)

    def test_measured_data_without_a_law_of_the_list(self):
        x = np.linspace(-3.0, 3.0, 40)
        y = np.sin(x * x) * np.tanh(x)
        known = rank(measured_points(x, y, [0.001] * 40), self.state)
        self.assertFalse(known.described)
        self.assertGreater(known.ranked[0].chi_squared, 100.0)
        self.assertIn("given uncertainties", known.notice)
        self.assertIsNone(known.suspect)
        x = np.linspace(-3.0, 3.0, 100)
        unknown = rank(measured_points(x, 1.0 / (1.0 + (3.0 * (x - 0.7)) ** 2)), self.state)
        self.assertFalse(unknown.described)
        self.assertIn("pattern", unknown.notice)
        self.assertIsNone(unknown.suspect)

    def test_a_constant_is_a_law(self):
        rng = random.Random(6)
        x = range(1, 16)
        for y, sigma in (([5.0] * 15, None), ([9.81 + rng.gauss(0.0, 0.02) for _ in x], None), ([9.81 + rng.gauss(0.0, 0.02) for _ in x], [0.02] * 15)):
            r = rank(measured_points(x, y, sigma), self.state)
            self.assertEqual(r.ranked[0].structure, "C")
            self.assertAlmostEqual(r.ranked[0].constants[0], sum(y) / 15, places=9)
            self.assertIn("no clear dependence", r.notice)

    def test_one_wrong_point_is_named(self):
        rng = random.Random(7)
        x = [rng.uniform(0.2, 6.0) for _ in range(25)]
        y = [2.0 * v + 1.0 + rng.gauss(0.0, 0.05) for v in x]
        self.assertIsNone(rank(measured_points(x, y), self.state).suspect)
        for index in (0, 13):
            wrong = [v + 15.0 * (i == index) for i, v in enumerate(y)]
            r = rank(measured_points(x, wrong), self.state)
            self.assertEqual((r.suspect.index, r.suspect.y, r.suspect.structure), (index, wrong[index], "C*x+C"))
            self.assertAlmostEqual(r.suspect.expression.eval_scalar(3.0), 7.0, places=1)
            self.assertIn("Check the point", r.notice)
            self.assertIsNone(rank(measured_points(x, wrong), self.state, check=False).suspect)

    def test_no_law_is_listed_twice(self):
        x = np.linspace(0.3, 5.0, 25)
        r = rank(measured_points(x, x * x - 3.0 * x + 1.0), self.state)
        self.assertEqual((r.ranked[0].structure, r.ranked[0].explained), ("C*x+C*x^2+C", 1.0))
        grid = np.linspace(0.3, 5.0, 97)
        values = [np.array([law.expression.eval_scalar(v) for v in grid]) for law in r.ranked]
        for i, a in enumerate(values):
            for b in values[:i]:
                self.assertGreater(np.abs(a - b).max(), 1e-6)

    def test_many_points_are_thinned_for_the_search_only(self):
        rng = np.random.default_rng(5)
        x = np.sort(rng.uniform(0.1, 9.0, 3000))
        y = 4.0 * np.exp(-0.6 * x) + 1.0 + rng.normal(0.0, 0.05, 3000)
        problem = measured_points(x, y)
        self.assertEqual((hybrid._Fitter(problem, thin=True).n, hybrid._Fitter(problem, scaled=False).n), (hybrid.SEARCHED, 3000))
        first = rank(problem, self.state).ranked[0]
        self.assertEqual(first.structure, "C*exp(C*x)+C")
        self.assertAlmostEqual(first.constants[2], -0.6, delta=0.01)

    def test_statistics_of_the_deviations(self):
        rng = np.random.default_rng(2)
        self.assertLess(max(abs(hybrid._deviate(rng.normal(size=50))) for _ in range(200)), 4.0)
        self.assertGreater(hybrid._deviate(np.sin(np.linspace(0.0, 9.0, 50))), 6.0)
        # tabulated points of chi squared: 1 % for 9 and 25 degrees of freedom, 5 % for 1
        for chi, degrees, z in ((21.67, 9, 2.326), (44.31, 25, 2.326), (3.841, 1, 1.645)):
            self.assertAlmostEqual(hybrid._excess(chi, degrees), z, delta=0.05)

    def test_unequal_times(self):
        steps = hybrid.time_steps(np.array([0.0, 0.1, 0.3, 0.35]))
        self.assertEqual([round(float(v), 9) for v in steps], [0.1, 0.2, 0.05])
        self.assertEqual(len(set(hybrid.time_steps(np.round(np.linspace(0.0, 6.3, 64), 5)))), 1)
        with self.assertRaises(ValueError):
            hybrid.time_steps(np.array([0.0, 0.2, 0.1]))

    def test_trees_keep_values_and_names(self):
        rng = np.random.default_rng(1)
        x, y = rng.uniform(0.3, 3.0, 9), rng.uniform(0.3, 3.0, 9)
        for sample_type in hybrid_eval.MATH_TYPES:
            for rec in self.records[sample_type][:25]:
                expr = parse_prefix_ids(rec["token_ids"], TOK)
                equation = sample_type == "implicit_2d"
                tree, constants = tree_of(expr, equation)
                f, fx, fy = hybrid._with_slopes(tree.terms, np.array([constants]), x, y)
                want = np.array([expr.eval_scalar(a, b) for a, b in zip(x, y)])
                scale = np.median(want / np.broadcast_to(f, (1, 9))[0]) if equation else 1.0
                np.testing.assert_allclose(np.broadcast_to(f, (1, 9))[0] * scale, want, rtol=1e-6, atol=1e-9)
                h = 1e-6
                up, down = (hybrid._with_slopes(tree.terms, np.array([constants]), x + d, y)[0] for d in (h, -h))
                np.testing.assert_allclose(np.broadcast_to((up - down) / (2 * h), (1, 9)), np.broadcast_to(fx, (1, 9)), rtol=1e-4, atol=1e-5)
                self.assertEqual(canonical_form(hybrid.expression_of(tree, constants), equation).skeleton, tree.name)

    def test_change_of_units_inside_a_tree(self):
        x = np.linspace(0.5, 4.0, 11)
        for name, c in (("sin(a*x+b)", (1.3, 0.4)), ("ln(x^2+a)", (2.0,)), ("sqrt(x+a)", (1.0,)), ("1/(x+a)", (0.7,)), ("exp(a*|x|)*sin(b*x)", (-0.3, 2.0)),
                        ("1/(1+exp(a*x+b))", (-1.2, 0.5)), ("x/(x^2+a)^2", (1.5,)), ("exp(a/x)", (-0.8,))):
            ranges = [("lin", 1.0, 2.0)] * len(c)
            tree = library_atom(name, ranges, False).tree
            constants = np.array([1.0, *c])
            moved = np.array(hybrid.rescaled(tree, constants, 250.0))
            a, b = (hybrid._values(tree.terms, k[None], v, None, False)[0][0] for k, v in ((constants, x), (moved, 250.0 * x)))
            ratio = b / a if not name.startswith("ln") else b - a  # the outermost coefficient, or a constant, takes the rest
            np.testing.assert_allclose(ratio, np.full(11, ratio[0]), rtol=1e-9, err_msg=name)

    def test_least_squares_refuses_dependent_columns(self):
        x = np.linspace(0.0, 1.0, 20)
        c, r, ok = hybrid.orthogonalize(np.array([[x, x * x], [x, 2.0 * x], [x, x * np.nan]]), 3.0 * x - x * x)
        self.assertEqual(list(ok), [True, False, False])
        np.testing.assert_allclose(c[0], [3.0, -1.0], atol=1e-12)
        self.assertLess(np.abs(r[0]).max(), 1e-12)

    def test_choice_of_the_rule(self):
        a, b, c, d = Rule(1.0, 0.5, 0.1), Rule(1.0, 0.5, 0.3), Rule(1.0, 1.0, 0.3), Rule(1.0, 0.5, 0.5)
        # d has the largest sum but loses more than 1 % of the known records; among b and c lam nearest to 1 decides
        self.assertEqual(hybrid_eval.choose_rule({a: 200, b: 199, c: 199, d: 190}, {a: 50, b: 60, c: 60, d: 100}, 200), c)
        self.assertEqual(hybrid_eval.choose_rule({a: 200, b: 200}, {a: 60, b: 60}, 200), a)

    def test_own_constants_are_scored_without_a_refit(self):
        rec = self.fresh("explicit_1d")
        truth = parse_prefix_ids(rec["token_ids"], TOK)
        self.assertTrue(hybrid_eval.score_own(rec, truth, TOK)["recovered_own"])
        tree, constants = tree_of(truth, False)
        far = hybrid.expression_of(tree, [1.5 * v for v in constants])
        self.assertEqual({k: hybrid_eval.score_own(rec, far, TOK)[k] for k in ("skeleton_own", "recovered_own")},
                         {"skeleton_own": True, "recovered_own": False})

    def test_new_records_avoid_earlier_targets(self):
        used = set()
        first = hybrid_eval.new_records("explicit_1d", SEED, 5, lambda r: True, used, TOK)
        again = hybrid_eval.new_records("explicit_1d", SEED, 5, lambda r: True, used, TOK)
        self.assertEqual(len(used), 10)
        self.assertFalse({r["expression_infix"] for r in first} & {r["expression_infix"] for r in again})

    def test_result_is_a_plain_record(self):
        result = rank(measured_points(range(1, 13), [2.0 * v + 0.3 * math.sin(7.0 * v) for v in range(1, 13)]), self.state, keep=2)
        self.assertEqual(len(result.ranked), 2)
        self.assertEqual({f.name for f in dataclasses.fields(result)} >= {"kind", "ranked", "close", "fitted"}, True)


if __name__ == "__main__":
    unittest.main()
