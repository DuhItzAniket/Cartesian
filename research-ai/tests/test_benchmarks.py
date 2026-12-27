"""Benchmark entry points: honest labels, and a non-zero exit status when a gate fails."""

import contextlib
import copy
import io
import json
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartesian_ai import bench_ai, eval_closed_loop, feynman_bench  # noqa: E402
from cartesian_ai.eval_closed_loop import eval_template_prefix  # noqa: E402

try:
    import numpy as np
except ImportError:
    np = None


def run_main(module, *argv):
    """(exit status, stdout, parsed JSON output)"""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out.json"
        text = io.StringIO()
        with contextlib.redirect_stdout(text), contextlib.redirect_stderr(text):
            rc = module.main(["--out", str(out), *argv])
        return rc, text.getvalue(), json.loads(out.read_text())


def no_op_solver(residual_fn, p_init, **_kw):
    return list(p_init), 0


class RefinementBenchTests(unittest.TestCase):
    def test_sr_bench_passes_and_says_what_it_measures(self):
        rc, text, res = run_main(eval_closed_loop)
        self.assertEqual(rc, 0)
        self.assertIn("from the true structure", text)
        self.assertEqual(res["evaluation_type"], "constant_refinement_from_true_structure")
        self.assertIsNone(res["neural_model"])
        self.assertEqual(res["overall"]["exact_recovery_count"], 24)

    def test_sr_bench_fails_when_the_solver_does_nothing(self):
        with mock.patch.object(eval_closed_loop, "levenberg_marquardt", no_op_solver):
            rc, text, res = run_main(eval_closed_loop)
            self.assertEqual((rc, res["overall"]["exact_recovery_count"]), (1, 0))
            self.assertIn("FAILED", text)
            self.assertEqual(run_main(eval_closed_loop, "--min-recovery", "0")[0], 0)

    def test_feynman_bench_gate(self):
        rc, text, res = run_main(feynman_bench)
        self.assertEqual(rc, 0)
        self.assertIn("from the true structure", text)
        self.assertEqual((res["clean_0pct"]["recovered_count"], res["noisy_1pct"]["recovered_count"]), (30, 30))
        with mock.patch.object(feynman_bench, "levenberg_marquardt", no_op_solver):
            rc, text, _ = run_main(feynman_bench)
        self.assertEqual(rc, 1)
        self.assertIn("FAILED", text)

    def test_feynman_prefixes_evaluate_to_the_stated_formula(self):
        rng = random.Random(0)
        for eq in feynman_bench._make_feynman_30():
            self.assertEqual(len(eq.variables), len(eq.var_ranges), eq.feynman_id)
            for _ in range(5):
                p = [rng.uniform(lo, hi) for lo, hi in eq.var_ranges]
                env = {**dict(zip(eq.variables, p)), **{f"c{i}": c for i, c in enumerate(eq.true_params)}}
                want = eq.eval_fn(p, eq.true_params)
                self.assertAlmostEqual(eval_template_prefix(eq.prefix_tokens, env) / want, 1.0, places=9, msg=eq.feynman_id)

    def test_bench_ai_gates(self):
        rc, _, res = run_main(bench_ai, "--num-sequences", "3", "--num-expressions", "8")
        self.assertEqual((rc, bench_ai.failed_gates(res)), (0, []))
        broken = []
        for path, value in (
            (("grammar_masking_ablation", "by_temperature", 0, "masked_syntax_validity_pct"), 99.0),
            (("tokenizer_ablation", "scientific_float_precision_1e-5_to_1e5", "max_rel_error"), 0.01),
            (("throughput_benchmarks", "ctsn_binary_serialization", "roundtrip_bit_exact"), False),
        ):
            bad = copy.deepcopy(res)
            node = bad
            for key in path[:-1]:
                node = node[key]
            node[path[-1]] = value
            broken.append(len(bench_ai.failed_gates(bad)))
        self.assertEqual(broken, [1, 1, 1])


@unittest.skipUnless(np is not None, "requires NumPy")
class StructureSearchTests(unittest.TestCase):
    def equations(self, *ids):
        return [e for e in feynman_bench._make_feynman_30() if e.feynman_id in ids]

    def test_equal_candidates_do_not_depend_on_rounding(self):
        """(2/k) exp(b) and (1/k) exp(b + ln 2) are one function. Processors differ in the last digit of their scores."""
        from cartesian_ai import structure_search

        eq = self.equations("I.6.2")[0]
        rng = random.Random(3)
        xs = [[rng.uniform(lo, hi) for lo, hi in eq.var_ranges] for _ in range(64)]
        ys = [eq.eval_fn(p, eq.true_params) * (1.0 + rng.gauss(0.0, 0.01)) for p in xs]
        found = set()
        for _ in range(8):
            shaken = [y * (1.0 + rng.uniform(-1e-13, 1e-13)) for y in ys]
            template = structure_search.search_structure(eq.variables, xs, shaken, max_size=4, max_prefactor_size=3).template
            found.add((template[2].to_infix(), template[3].to_infix()))
        self.assertEqual(found, {("(1 / k)", "((x / k))^2")})

    def test_finds_structures_from_data_alone(self):
        from cartesian_ai import structure_search

        eqs = self.equations("I.12.1", "I.25.13", "I.6.2a", "I.15.10")
        res = structure_search.run_feynman_search(eqs, max_size=4)
        noisy = [r for r in res["noisy_1pct"]["equations"] if r["feynman_id"] != "I.15.10"]
        for row in res["clean_0pct"]["equations"] + noisy:  # at 1% noise a rival of I.15.10 fits as well
            self.assertTrue(row["found"], row)
            self.assertTrue(row["grammar_valid"], row)
        self.assertFalse(res["structure_given"])

    def test_search_mode_fails_when_nothing_is_found(self):
        from cartesian_ai import structure_search

        with mock.patch.object(structure_search, "search_structure", lambda *_a, **_k: None):
            rc, text, res = run_main(feynman_bench, "--mode", "search")
        self.assertEqual((rc, res["clean_0pct"]["found_count"]), (1, 0))
        self.assertIn("FAILED", text)

    def test_reports_failure_outside_the_search_space(self):
        from cartesian_ai import structure_search

        res = structure_search.run_feynman_search(self.equations("I.30.3"), max_size=3)
        self.assertEqual(res["clean_0pct"]["found_count"], 0)

    def test_search_never_receives_the_truth(self):
        """The search sees names, X and y only; shuffled targets must not lead to the formula."""
        from cartesian_ai import structure_search

        eq = self.equations("I.25.13")[0]
        rng = random.Random(3)
        xs = [[rng.uniform(lo, hi) for lo, hi in eq.var_ranges] for _ in range(48)]
        ys = [eq.eval_fn(p, eq.true_params) for p in xs]
        good = structure_search.search_structure(eq.variables, xs, ys, max_size=3, max_prefactor_size=3)
        truth_check = (xs, ys)
        self.assertTrue(structure_search.structure_represents(good.template, good.constants, eq.variables, *truth_check))
        shuffled = ys[:]
        rng.shuffle(shuffled)
        bad = structure_search.search_structure(eq.variables, xs, shuffled, max_size=3, max_prefactor_size=3)
        self.assertGreater(bad.score, good.score + 100.0)


if __name__ == "__main__":
    unittest.main()
