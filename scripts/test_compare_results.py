"""Tests of compare_results.py: it must fail when a result regresses.  Run: python3 scripts/test_compare_results.py"""

import contextlib
import copy
import fnmatch
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import compare_results as cr  # noqa: E402

RESULTS = cr.REPO_ROOT / "benchmarks" / "results"


class CompareResults(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.published = self.dir / "published"
        shutil.copytree(RESULTS, self.published)
        for s in cr.SOURCES:  # files that will first be written by the next reproduce_paper.sh --update
            if not (self.published / s.published).is_file():
                (self.published / s.published).write_text(json.dumps({"placeholder_count": 7}))
        self.data = {}
        for s in cr.SOURCES:  # regenerated output identical to the published files
            pub = cr.descend(json.loads((self.published / s.published).read_text()), s.published_path)
            pub = {k: v for k, v in pub.items() if k not in s.not_generated}
            for key in reversed(s.generated_path):
                pub = {key: pub}
            self.data[s.id] = pub

    def run_compare(self, *only):
        for s in cr.SOURCES:
            if self.data[s.id] is not None:
                (self.dir / s.generated).write_text(json.dumps(self.data[s.id]))
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = cr.main(["--generated", str(self.dir), "--published", str(self.published), *(["--only", *only] if only else [])])
        return code, out.getvalue()

    def test_identical_results_pass(self):
        self.assertEqual(self.run_compare()[0], 0)

    def test_every_published_section_is_compared_or_listed(self):
        for path in sorted(RESULTS.glob("*.json")):
            if path.name == "PROVENANCE.json":
                continue
            listed = [section for pattern, section, _ in cr.NOT_REPRODUCED if fnmatch.fnmatch(path.name, pattern)]
            for key in json.loads(path.read_text()):
                compared = any(
                    s.published == path.name and (s.published_path[0] == key if s.published_path else key not in s.not_generated)
                    for s in cr.SOURCES
                )
                label = key in ("benchmark_suite", "evaluated_at_utc")
                self.assertTrue(compared or label or None in listed or key in listed, f"{path.name}: {key} is neither compared nor listed")

    def test_dataset_and_proof_counts_are_compared(self):
        self.data["proof-factory"]["shards"] = []  # hashes of records that contain measured times
        self.assertEqual(self.run_compare("proof-factory")[0], 0)
        self.data["proof-factory"]["verified_samples"] = 99
        self.assertEqual(self.run_compare("proof-factory")[0], 1)
        for section in ("exporter", "sharded-exporter"):
            self.data[section]["total_bytes"] += 1
            self.assertEqual(self.run_compare(section)[0], 1)

    def test_lost_recoveries_fail(self):
        self.data["sr-bench"]["overall"]["exact_recovery_count"] = 0
        self.assertEqual(self.run_compare("sr-bench")[0], 1)
        self.data["feynman"]["clean_0pct"]["recovered_count"] = 29
        self.assertEqual(self.run_compare("feynman")[0], 1)

    def test_tolerance_is_half_a_percent(self):
        heat = self.data["wave10"]["heat2d_manufactured_convergence"]
        value = heat["empirical_order_l2_mean"]
        heat["empirical_order_l2_mean"] = value * 1.004
        self.assertEqual(self.run_compare("wave10")[0], 0)
        heat["empirical_order_l2_mean"] = value * 1.006
        self.assertEqual(self.run_compare("wave10")[0], 1)

    def test_rounding_level_fields_are_upper_bounds(self):
        wave = self.data["physics"]["pde_wave2d_klein_gordon"]["linear_periodic"]
        value = wave["rel_shadow_energy_drift"]
        for factor, code in ((0.01, 0), (50, 0), (1000, 1)):
            wave["rel_shadow_energy_drift"] = value * factor
            self.assertEqual(self.run_compare("physics")[0], code, factor)

    def test_missing_field_or_file_fails(self):
        broken = copy.deepcopy(self.data["wave10"])
        del broken["gray_scott_rd2d"]["v_mean"]
        self.data["wave10"] = broken
        code, out = self.run_compare("wave10")
        self.assertEqual(code, 1)
        self.assertIn("published, but not regenerated", out)
        self.data["wave10"]["gray_scott_rd2d"]["v_mean"] = 0.160514811591
        self.data["wave10"]["new_metric"] = 1
        self.assertIn("regenerated, but not published", self.run_compare("wave10")[1])
        (self.dir / "physics.json").unlink(missing_ok=True)
        self.data["physics"] = None
        self.assertEqual(self.run_compare("physics")[0], 1)

    def test_update_replaces_only_the_regenerated_section(self):
        published = self.published
        self.data["feynman"]["clean_0pct"]["recovered_count"] = 29
        self.data["wave15-gr"]["benchmark_suite"] = "changed"
        for s in cr.SOURCES:
            (self.dir / s.generated).write_text(json.dumps(self.data[s.id]))
        base = ["--generated", str(self.dir), "--published", str(published)]
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cr.main(base), 1)
            self.assertEqual(cr.main([*base, "--update"]), 0)
            self.assertEqual(cr.main(base), 0)
        new = json.loads((published / "wave13_feynman_prover_workstation.json").read_text())
        self.assertEqual(new["ai_feynman_30"]["clean_0pct"]["recovered_count"], 29)
        self.assertIn("lean4_proof_tree_factory_100", new)
        gr = json.loads((published / "wave15_formal_gr_sharding_bench.json").read_text())
        self.assertEqual(gr["benchmark_suite"], "changed")
        self.assertIn("rust_sharded_dataset_100k", gr)
        self.assertEqual((published / "wave10_physics_geometry_bench.json").read_bytes(),
                         (RESULTS / "wave10_physics_geometry_bench.json").read_bytes())

    def test_update_also_replaces_times_and_fields_that_are_not_compared(self):
        """Otherwise PROVENANCE.json would attribute old values to the new run."""
        self.data["wave10"]["polytope4d_ana_kata"]["five_slices_total_us"] = 123.0
        score = {"count": 5}
        self.data["cpu-model"] = {"results": {"t": {"model": score}}, "n": 1}
        (self.published / "implicate_cpu_small_eval.json").write_text(json.dumps({"results": {"t": {"model": {"count": 4}}}, "n": 1}))
        code, out = self.run_compare("wave10", "cpu-model")
        self.assertEqual(code, 0, out)  # nothing that is compared differs
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cr.main(["--generated", str(self.dir), "--published", str(self.published), "--only", "wave10", "cpu-model", "--update"]), 0)
        for name in ("wave10", "cpu-model"):
            source = next(s for s in cr.SOURCES if s.id == name)
            self.assertEqual(json.loads((self.published / source.published).read_text()), self.data[name])
            self.assertTrue(cr.is_published(source, self.dir, self.published))

    def test_a_result_that_is_not_published_yet_fails_until_update(self):
        (self.published / "certificate_fuzz.json").unlink()
        code, out = self.run_compare("certificate-fuzz")
        self.assertEqual(code, 1)
        self.assertIn("not published", out)
        base = ["--generated", str(self.dir), "--published", str(self.published), "--only", "certificate-fuzz"]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cr.main([*base, "--update"]), 0)
            self.assertEqual(cr.main(base), 0)

    def test_files_that_need_pytorch_are_optional_unless_requested(self):
        models = [s for s in cr.SOURCES if s.group == "models"]
        self.assertTrue(models)
        for s in models:
            self.data[s.id] = None
        code, out = self.run_compare()
        self.assertEqual(code, 0)
        self.assertEqual(out.count("needs PyTorch"), len(models))
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cr.main(["--generated", str(self.dir), "--published", str(self.published), "--with-models"]), 1)

    def test_scores_of_the_trained_network_are_skipped_and_baselines_are_not(self):
        source = next(s for s in cr.SOURCES if s.id == "cpu-model")
        for path, skipped in (
            ("results.test_unseen_constants.model.overall.recovered.count", True),
            ("results.test_unseen_constants.model_reranked.overall.recovered.count", True),
            ("results.test_unseen_constants.nearest_neighbour.overall.recovered.count", False),
            ("split.corpus_sha256", True),
            ("split.train_targets_sha256", False),
            ("split.counts.train", False),
        ):
            self.assertEqual(bool(re.search(source.skip, path)), skipped, path)

    def test_every_method_of_the_small_model_is_a_baseline_or_depends_on_training(self):
        """A method that is added to evaluate.py must be put on one of the two sides."""
        baselines = {"constant_guess", "nearest_neighbour", "true_structure_fit", "training_structures_ic", "training_terms_ic",
                     "sparse_regression", "sparse_regression_ic"}
        source = next(s for s in cr.SOURCES if s.id == "cpu-model")
        results = json.loads((RESULTS / source.published).read_text())["results"]
        for tier, methods in results.items():
            for method in methods:
                skipped = re.search(source.skip, f"results.{tier}.{method}.overall.recovered.count") is not None
                self.assertEqual(skipped, method not in baselines, f"{tier}.{method}")
        self.assertTrue({"model", "model_selected", "model_recombined"} <= set(results["test_unseen_constants"]))

    def test_parity_of_the_runtime_compares_the_set_up_and_the_gate_only(self):
        """The logits belong to a model that is trained anew. The threshold and the outcome of the gate do not."""
        source = next(s for s in cr.SOURCES if s.id == "rt-parity")
        data = json.loads((RESULTS / source.published).read_text())
        paths = [f"{k}.{q}" if isinstance(v, dict) else k for k, v in data.items() for q in (v if isinstance(v, dict) else [""])]
        compared = {p for p in paths if not re.search(source.skip, p)}
        self.assertEqual(compared, {"parameters", "fp32.prompts", "fp32.positions", "int8.prompts", "int8.positions",
                                    "fp32_gate.max_abs_dlogit_below", "fp32_gate.met"})

    def test_times_are_ignored(self):
        self.data["physics"]["quantum_ssfm_1d"]["elapsed_ms"] = 1e9
        self.assertEqual(self.run_compare("physics")[0], 0)

    def test_counts_inside_timed_groups_are_compared(self):
        group = self.data["ablation"]["throughput_benchmarks"]["pde_hamiltonian_factory"]
        group["ms_per_sample"] = 1e9
        self.assertEqual(self.run_compare("ablation")[0], 0)
        group["max_fd_relative_residual"] *= 2
        self.assertEqual(self.run_compare("ablation")[0], 1)

    def test_nan_boolean_and_null_changes_fail(self):
        for section, key, value in (("wave10", "v_mean", float("nan")), ("wave10", "v_mean", None), ("wave10", "steps", True)):
            saved = self.data[section]["gray_scott_rd2d"][key]
            self.data[section]["gray_scott_rd2d"][key] = value
            self.assertEqual(self.run_compare(section)[0], 1, (key, value))
            self.data[section]["gray_scott_rd2d"][key] = saved


if __name__ == "__main__":
    unittest.main()
