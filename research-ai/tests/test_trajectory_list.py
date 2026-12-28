"""The closed lists with priors and a trajectory fit."""

import json
import math
import random
import sys
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartesian_ai.data_factory import Binary, Const, Unary, Var, parse_prefix_ids  # noqa: E402
from cartesian_ai.identification import evaluate_scalar, fit_potential, split_potential  # noqa: E402
from cartesian_ai.pde_data import _integrate_yoshida4  # noqa: E402
from cartesian_ai.physics_data import TRAJECTORY_TIME, generate_physics_sample  # noqa: E402
from cartesian_ai.reranking import DEFAULT_RULES, SelectionRule  # noqa: E402
from cartesian_ai.scoring import score_prediction  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

try:
    import numpy as np

    from cartesian_ai import evaluate as ev
    from cartesian_ai import trajectory_list as tl
except ImportError:
    np = None

TOK = CartesianMathTokenizer()
SYSTEMS = ("harmonic", "duffing", "double_well", "pendulum")


def records(count, noise, salt="a", systems=SYSTEMS):
    return [generate_physics_sample(i, random.Random(f"{salt}:{i}"), TOK, systems[i % len(systems)], noise) for i in range(count)]


@unittest.skipIf(np is None, "NumPy or PyTorch is not installed")
class FitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.knowledge = tl.Knowledge([tl.potential_constants(r, TOK) for r in records(120, 0.0, "train")])

    def columns(self, rec):
        law = tl.potential_constants(rec, TOK)
        index = {t: j for j, t in enumerate(self.knowledge.terms.terms)}
        pairs = sorted((index[t], c) for t, c in law.items())
        return tuple(j for j, _ in pairs), np.array([c for _, c in pairs])

    def test_terms_and_derivatives(self):
        q = Var("q")
        terms = [q, Unary("sq", q), Binary("^", q, Const(3.0)), Binary("^", q, Const(4.0)), Unary("cos", q), Unary("sin", q), Binary("/", Const(1.0), q)]
        t, x, h = tl.Terms(terms), np.array([-1.3, 0.4, 2.2]), 1e-5
        for j, term in enumerate(terms):
            for i, v in enumerate(x):
                self.assertAlmostEqual(np.broadcast_to(t.value[j](x), 3)[i], evaluate_scalar(term, {"q": v}), delta=1e-12)
            self.assertTrue(np.allclose(t.first[j](x), (t.value[j](x + h) - t.value[j](x - h)) / (2 * h), atol=1e-6), term)
            self.assertTrue(np.allclose(t.second[j](x), (t.first[j](x + h) - t.first[j](x - h)) / (2 * h), atol=1e-6), term)

    def test_curve_and_sensitivities(self):
        terms, step = self.knowledge.terms, TRAJECTORY_TIME / 63
        theta = np.random.default_rng(1).uniform(0.3, 1.2, (2, 2 + len(terms.terms)))
        q, p, dq, dp = tl.integrate(terms, theta, step, 20)

        def force(x):
            return -sum(float(theta[1, 2 + j]) * terms.first[j](x) for j in range(len(terms.terms)))

        qs, ps = _integrate_yoshida4(theta[1, 0], theta[1, 1], step / tl.SUBSTEPS, 19 * tl.SUBSTEPS + 1, force)
        self.assertTrue(np.allclose(q[1], qs[:: tl.SUBSTEPS], atol=1e-12) and np.allclose(p[1], ps[:: tl.SUBSTEPS], atol=1e-12))
        for k in range(theta.shape[1]):
            shift = np.zeros_like(theta)
            shift[:, k] = 1e-6
            up, down = tl.integrate(terms, theta + shift, step, 20), tl.integrate(terms, theta - shift, step, 20)
            self.assertTrue(np.allclose(dq[:, :, k], (up[0] - down[0]) / 2e-6, atol=1e-5))
            self.assertTrue(np.allclose(dp[:, :, k], (up[1] - down[1]) / 2e-6, atol=1e-5))

    def test_names(self):
        q = Var("q")
        k = tl.Knowledge([{q: 1.0, Unary("sq", q): 1.0, Binary("^", q, Const(4.0)): 1.0, Unary("cos", q): 1.0}])
        self.assertEqual(tl._name(k, (0, 1, 2, 3)), "cos(q) + q + q^2 + q^4")

    def test_energy_fit_is_the_registered_regression(self):
        for rec in records(8, 0.01):
            cols, _ = self.columns(rec)
            fit = tl.energy_fit(self.knowledge.terms, cols, np.array(rec["points"]))
            old = fit_potential(rec["points"], [self.knowledge.terms.terms[j] for j in cols])
            self.assertTrue(np.allclose(fit.constants, old.coefficients, rtol=1e-6))
            self.assertAlmostEqual(fit.deviance, 64 * math.log(1.0 - old.r2), delta=1e-4)

    def test_trajectory_fit_reaches_the_noise_and_beats_the_regression(self):
        ratio = []
        for rec in records(12, 0.01):
            pts, (cols, truth) = np.array(rec["points"]), self.columns(rec)
            energy = tl.energy_fit(self.knowledge.terms, cols, pts)
            fit = tl.trajectory_fits(self.knowledge.terms, [cols], [energy.constants], pts)[0]
            expected = 64 * sum(math.log((0.01 * pts[:, i].std()) ** 2) for i in (1, 2))
            self.assertLess(abs(fit.deviance - expected), 60, rec["id"])  # a chi-square with 128 degrees of freedom: sd 16
            z = np.linalg.solve(np.linalg.cholesky(fit.covariance), fit.constants - truth)
            self.assertLess(float(z @ z), 30.0, rec["id"])
            ratio.append(np.abs(fit.constants / truth - 1).max() / np.abs(energy.constants / truth - 1).max())
        self.assertLess(float(np.median(ratio)), 0.6)

    def test_a_curve_that_leaves_every_bound_is_rejected(self):
        rec = records(1, 0.0)[0]
        cols = tuple(j for j, t in enumerate(self.knowledge.terms.terms) if t.to_infix() == "(q ^ 4)")
        self.assertEqual(tl.trajectory_fits(self.knowledge.terms, [cols], [np.array([-1e6])], np.array(rec["points"])), [None])


@unittest.skipIf(np is None, "NumPy or PyTorch is not installed")
class CriterionTests(unittest.TestCase):
    def test_mixture_density(self):
        centres, cov = np.array([[0.0], [1.0]]), np.array([[0.25]])
        want = np.mean([math.exp(-0.5 * (0.3 - c) ** 2 / 0.25) / math.sqrt(2 * math.pi * 0.25) for c in (0.0, 1.0)])
        self.assertAlmostEqual(tl._log_mixture(np.array([0.3]), centres, cov), math.log(want), delta=1e-12)

    def test_occam_term_is_the_integral_of_likelihood_times_prior(self):
        q2 = Unary("sq", Var("q"))
        knowledge = tl.Knowledge([{q2: 1.0 + 0.05 * i} for i in range(20)])
        fit = tl.Fit(np.array([1.4]), 0.0, np.array([[0.04]]), 0.5 * math.log(0.04))
        x = np.linspace(-3, 6, 20001)
        d = knowledge.densities[(0,)]
        prior = np.mean([np.exp(-0.5 * (x - c) ** 2 / d.covariance[0, 0]) for c in d.centres[:, 0]], axis=0) / math.sqrt(2 * math.pi * d.covariance[0, 0])
        integral = float((np.exp(-0.5 * (x - 1.4) ** 2 / 0.04) * prior).sum() * (x[1] - x[0]))
        for per_term in (False, True):
            self.assertAlmostEqual(tl._occam(knowledge, (0,), fit, per_term), -2 * math.log(integral), delta=1e-6)

    def test_constants_outside_the_training_range_and_rare_structures_cost(self):
        q2, cos = Unary("sq", Var("q")), Unary("cos", Var("q"))
        knowledge = tl.Knowledge([{q2: 1.0 + 0.01 * i} for i in range(90)] + [{cos: -1.0 - 0.1 * i} for i in range(10)])
        cov = np.array([[1e-4]])
        inside, outside = (tl._occam(knowledge, (1,), tl.Fit(np.array([c]), 0.0, cov, 0.5 * math.log(1e-4)), False) for c in (1.5, 4.0))
        self.assertEqual(knowledge.terms.terms[1], q2)
        self.assertLess(inside + 20, outside)
        same = tl.Fit(np.array([0.0]), 0.0, cov, 0.0)
        made = [tl.Candidate(c, same, 1.0, 1.0, 1.0, math.log(knowledge.shares[c])) for c in ((0,), (1,))]
        found = {True: made, False: made}
        self.assertEqual(tl.ranked(found, tl.METHODS[tl.PRIMARY], 1.0, 1.0)[0].columns, (1,))
        self.assertAlmostEqual(tl.score_of(made[0], tl.METHODS[tl.PRIMARY], 1.0, 1.0) - tl.score_of(made[1], tl.METHODS[tl.PRIMARY], 1.0, 1.0),
                               2 * math.log(9), delta=1e-12)

    def test_only_combinations_may_answer_with_an_unseen_structure(self):
        fit = tl.Fit(np.array([1.0]), 0.0, np.eye(1), 0.0)
        found = {t: [tl.Candidate((0,), fit, 1.0, math.inf, 1.0, -math.inf)] for t in (False, True)}
        for name, method in tl.METHODS.items():
            self.assertEqual(len(tl.ranked(found, method, 1.0, 1.0)), int(method.combinations), name)

    def test_only_lists_with_a_prior_tune_the_weight_of_the_shares(self):
        self.assertEqual({name: len(tl.grid(m)[1]) > 1 for name, m in tl.METHODS.items()},
                         {"list_prior": True, "list_trajectory": False, "list_trajectory_prior": True, "terms_trajectory_prior": False})
        self.assertIn(tl.PRIMARY, tl.METHODS)
        self.assertEqual(set(tl.RULES), set(tl.METHODS))
        for name, (kappa, lam) in tl.RULES.items():
            self.assertIn(kappa, tl.grid(tl.METHODS[name])[0])
            self.assertIn(lam, tl.grid(tl.METHODS[name])[1])


@unittest.skipIf(np is None, "NumPy or PyTorch is not installed")
class RunTests(unittest.TestCase):
    """Tuning and scoring from a small corpus on disk, as after notebook 10."""

    @classmethod
    def setUpClass(cls):
        from cartesian_ai.drive_vault import CartesianVault
        from cartesian_ai.physics_data import generate_physics_dataset
        from cartesian_ai.splits import SplitConfig, unpack_hashes
        from cartesian_ai.train import load_training_split

        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        vault = CartesianVault(root=cls.root)
        generate_physics_dataset(vault, "tiny", 240, 60, 5, systems=(*SYSTEMS, "heat"), noise_levels=(0.0, 0.01))
        dirs = [cls.root / "datasets" / "tiny"]
        config = SplitConfig(val_ratio=0.2, test_ratio=0.2, skeleton_ratio=0.0).to_dict()
        _, _, info = load_training_split(dirs, {"scheme": "canonical_target_hash_v1", "config": config})
        hashes = info.pop("train_target_hashes")
        assert unpack_hashes(hashes)
        cls.split = cls.root / "heldout_eval.json"
        cls.split.write_text(json.dumps({"split": info}))
        corpus = tl.read_corpus(str(cls.root), info, 2)
        cls.val = tl.validation_trajectories(corpus, 3)
        knowledge = tl.Knowledge(corpus.laws)
        counts = {}
        for i, rec in enumerate(cls.val):
            with mock.patch.object(tl, "_STATE", (cls.val, knowledge, DEFAULT_RULES.known, TOK)):
                counts.setdefault(rec["sample_type"], []).append(tl._registered(i))
        cls.selection = cls.root / "selection.json"
        cls.selection.write_text(json.dumps({"rules": asdict(DEFAULT_RULES), "results": {"training_structures_ic": {"by_sample_type": {
            st: {"recovered": {"count": sum(v), "n": len(v)}} for st, v in counts.items()}}}}))
        groups, train, _ = ev.select_hash_split(dirs, {**info, "train_target_hashes": hashes}, 2, 500, TOK)
        predictors = {**tl.baseline_predictors(train, DEFAULT_RULES, TOK), "model": lambda r, f: r["token_ids"]}
        cls.rows = cls.root / "rows.jsonl"
        with cls.rows.open("w") as f:
            for group, recs in groups.items():
                for name, row in ev.score_all(recs, predictors, TOK, group):
                    f.write(json.dumps({"group": group, "method": name, **{k: ev._json_number(v) if isinstance(v, float) else v for k, v in row.items()}}) + "\n")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def main(self, *more, split=None, rows=None):
        out = self.root / "out.json"
        out.unlink(missing_ok=True)
        args = ["--vault-root", str(self.root), "--split", str(split or self.split), "--selection", str(self.selection), "--workers", "2", "--out", str(out)]
        if "--tune" not in more:
            args += ["--rows", str(rows or self.rows), "--rows-out", str(self.root / "lists_rows.jsonl"), "--baseline-train-limit", "500"]
        tl.main(args + list(more))
        return json.loads(out.read_text())

    def test_tune(self):
        r = self.main("--tune", "--per-type", "3")
        self.assertEqual(r["tuning"]["records"], len(self.val))
        for name in tl.METHODS:
            rule, cells = r["tuning"]["rules"][name], r["tuning"]["grids"][name]
            mine = next(c for c in cells if (c["kappa"], c["lam"]) == (rule["kappa"], rule["lam"]))
            self.assertEqual(mine["recovered"], max(c["recovered"] for c in cells))
            self.assertGreaterEqual(mine["recovered"], len(self.val) - 2)

    def test_score(self):
        with mock.patch.object(tl, "RULES", {name: (1.0, 1.0) for name in tl.METHODS}):
            r = self.main("--per-type", "2")
            rows = [json.loads(line) for line in (self.root / "lists_rows.jsonl").read_text().splitlines()]
            baselines = [json.loads(line) for line in self.rows.read_text().splitlines()]
            trajectories = {x["id"] for x in baselines if x["method"] == "training_structures_ic" and x["sample_type"] != "phys_heat"}
            for name in tl.METHODS:
                self.assertEqual({x["id"] for x in rows if x["method"] == name}, trajectories)
            self.assertGreaterEqual(sum(x["recovered"] for x in rows if x["method"] == tl.PRIMARY), len(trajectories) - 1)
            registered = {x["id"]: x["skeleton_match"] for x in baselines if x["method"] == "training_structures_ic"}
            self.assertEqual({d["id"]: d["registered_right"] for d in r["diagnosis"]}, {d["id"]: registered[d["id"]] for d in r["diagnosis"]})
            self.assertTrue(all(not v["different"] for v in r["comparison_with_rows"]["baselines"].values()))

            changed = self.root / "changed.jsonl"
            first = next(x for x in baselines if x["method"] == "training_structures_ic")
            first["recovered"] = not first["recovered"]
            changed.write_text("".join(json.dumps(x) + "\n" for x in baselines))
            with self.assertRaisesRegex(RuntimeError, "differ"):
                self.main("--per-type", "2", rows=changed)

    def test_another_corpus_is_refused(self):
        run = json.loads(self.split.read_text())
        run["split"]["train_targets_sha256"] = "0" * 64
        other = self.root / "other.json"
        other.write_text(json.dumps(run))
        with self.assertRaisesRegex(RuntimeError, "not the corpus"):
            self.main("--tune", split=other)


if __name__ == "__main__":
    unittest.main()
