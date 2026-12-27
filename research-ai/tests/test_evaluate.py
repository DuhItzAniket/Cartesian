"""Scoring rules, statistics and the held-out evaluation driver."""

import contextlib
import copy
import dataclasses
import io
import json
import math
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartesian_ai import physics_data  # noqa: E402
from cartesian_ai.checkpoint_io import load_checkpoint  # noqa: E402
from cartesian_ai.data_factory import (  # noqa: E402
    generate_dataset,
    generate_explicit_1d_sample,
    generate_implicit_2d_sample,
    generate_symbolic_diff_sample,
    iter_dataset_records,
    parse_prefix_ids,
)
from cartesian_ai.drive_vault import CartesianVault  # noqa: E402
from cartesian_ai.identification import sparse_regression  # noqa: E402
from cartesian_ai.pde_data import generate_heat_pde_sample, generate_pde_dataset  # noqa: E402
from cartesian_ai import scoring  # noqa: E402
from cartesian_ai.scoring import (  # noqa: E402
    build_equation,
    encode_expression,
    extract_and_bind_constants,
    score_prediction,
)
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

try:
    import numpy  # noqa: F401
    import torch
except ImportError:
    torch = None

from cartesian_ai import eval_neural_plus_lm, evaluate, reranking, train  # noqa: E402

TOK = CartesianMathTokenizer()


class ScoringTests(unittest.TestCase):
    def records(self):
        rng = random.Random(8)
        recs = [
            generate_explicit_1d_sample(0, rng, TOK),
            generate_implicit_2d_sample(1, rng, TOK),
            generate_symbolic_diff_sample(2, rng, TOK),
        ]
        return recs + [physics_data.generate_physics_sample(i, rng, TOK, s, 0.005)
                       for i, s in enumerate(("heat_decay", "wave", "kdv", "pendulum", "kepler_radial"))]

    def test_truth_scores_perfectly(self):
        for rec in self.records():
            s = score_prediction(rec, rec["token_ids"], TOK)
            for key in ("valid", "exact_tokens", "exact_canonical", "skeleton_match", "recovered"):
                self.assertTrue(s[key], (rec["id"], key, s))
            if s["r2_raw"] is not None:
                self.assertAlmostEqual(s["r2_raw"], 1.0, places=9)
            if s["coefficient_error_raw"] is not None:
                self.assertAlmostEqual(s["coefficient_error_raw"], 0.0, places=9)

    def test_refinement_repairs_constants_but_not_structure(self):
        rec = physics_data.generate_physics_sample(0, random.Random(1), TOK, "heat_decay")
        spec = physics_data.FIELD_SYSTEMS["heat_decay"]
        wrong_numbers = encode_expression(spec.target({"D": 0.9, "g": 0.1}), rec["task"], TOK)
        s = score_prediction(rec, wrong_numbers, TOK)
        self.assertTrue(s["skeleton_match"] and s["recovered"])
        self.assertFalse(s["exact_canonical"])
        self.assertLess(s["r2_raw"], 0.99)
        self.assertGreater(s["coefficient_error_raw"], 0.05)
        self.assertLess(s["coefficient_error_refined"], 0.02)
        wrong_law = encode_expression(physics_data.FIELD_SYSTEMS["wave"].target({"c2": 1.0}), rec["task"], TOK)
        s = score_prediction(rec, wrong_law, TOK)
        self.assertEqual((s["skeleton_match"], s["recovered"], s["coefficient_error_refined"]), (False, False, None))
        self.assertEqual(s["r2_refined"], -math.inf)

    def test_curve_refinement_moves_every_constant(self):
        """All constants off by 15%, the squared radius included, must come back."""
        rng = random.Random(4)
        seen = {}
        while len(seen) < 3:
            rec = generate_implicit_2d_sample(0, rng, TOK)
            if rec["family"] in ("circle", "ellipse", "hyperbola"):
                seen.setdefault(rec["family"], rec)
        for family, rec in seen.items():
            initial, rebuild = extract_and_bind_constants(parse_prefix_ids(rec["token_ids"], TOK))
            moved = rebuild([v * (1.15 if i % 2 else 0.85) for i, v in enumerate(initial)])
            s = score_prediction(rec, encode_expression(moved, rec["task"], TOK), TOK)
            self.assertTrue(s["skeleton_match"] and not s["exact_canonical"], family)
            self.assertTrue(s["recovered"], (family, s))

    def test_a_larger_model_that_fits_is_not_a_recovery(self):
        """u_t = D u_xx - g u fits heat data with g near 0, but it is another law."""
        rec = physics_data.generate_physics_sample(0, random.Random(1), TOK, "heat")
        bigger = physics_data.FIELD_SYSTEMS["heat_decay"].target({"D": 0.9, "g": 1.0})
        s = score_prediction(rec, encode_expression(bigger, rec["task"], TOK), TOK)
        self.assertGreater(s["r2_refined"], 0.9999)
        self.assertEqual((s["skeleton_match"], s["recovered"]), (False, False))

    def test_right_structure_with_a_poor_fit_is_not_a_recovery(self):
        rec = physics_data.generate_physics_sample(0, random.Random(1), TOK, "heat_decay")
        gold = {n: rec["coefficients"][n] for n in ("D", "g")}
        spec = physics_data.FIELD_SYSTEMS["heat_decay"]
        off = {"D": 1.1 * gold["D"], "g": 0.8 * gold["g"]}
        with mock.patch.object(scoring, "refine", lambda _rec, expr, _field=None: expr):
            s = score_prediction(rec, encode_expression(spec.target(off), rec["task"], TOK), TOK)
        self.assertGreater(s["r2_refined"], 0.9)
        self.assertEqual((s["skeleton_match"], s["recovered"]), (True, False))
        self.assertAlmostEqual(s["coefficient_error_raw"], 0.15, delta=0.002)

    def test_wrong_function_is_not_recovered_however_well_it_fits(self):
        rec = generate_explicit_1d_sample(0, random.Random(8), TOK)
        s = score_prediction(rec, TOK.encode_prefix(["VAR:x"], task=rec["task"]), TOK)
        self.assertFalse(s["skeleton_match"] or s["recovered"])
        self.assertLess(s["r2_refined"], 0.999)
        self.assertFalse(score_prediction(rec, [TOK.bos_id, 4, TOK.eos_id], TOK)["valid"])

    def test_equivalent_spelling_counts_as_exact_canonical(self):
        rec = generate_explicit_1d_sample(0, random.Random(8), TOK)
        rec["token_ids"] = TOK.encode_prefix(["OP:+", "VAR:x", "NUM:0.75"])
        s = score_prediction(rec, TOK.encode_prefix(["OP:+", "NUM:0.75", "VAR:x"]), TOK)
        self.assertEqual((s["exact_tokens"], s["exact_canonical"]), (False, True))

    def test_fields_without_time_get_no_constant_score(self):
        rec = generate_heat_pde_sample(0, random.Random(1), TOK)
        s = score_prediction(rec, rec["token_ids"], TOK)
        self.assertTrue(s["exact_tokens"])
        self.assertIsNone(s["recovered"])
        self.assertIsNone(s["r2_refined"])

    def test_sparse_regression_finds_the_law_without_the_label(self):
        found = 0
        systems = ("heat", "klein_gordon", "burgers", "kdv", "fisher_kpp")
        for i, system in enumerate(systems):
            rec = physics_data.generate_physics_sample(i, random.Random(i), TOK, system, 0.01)
            seen = {k: rec[k] for k in ("task", "points", "raster_u8_b64", "raster_shape")}
            law = sparse_regression(seen)
            ids = encode_expression(build_equation(law.lead, law.terms, law.coefficients), rec["task"], TOK)
            found += score_prediction(rec, ids, TOK)["recovered"]
        self.assertGreaterEqual(found, 4)


class StatisticsTests(unittest.TestCase):
    def test_wilson_interval(self):
        lo, hi = evaluate.wilson_interval(0, 48)
        self.assertEqual(lo, 0.0)
        self.assertAlmostEqual(hi, 0.0741, places=3)
        lo, hi = evaluate.wilson_interval(5, 10)
        self.assertAlmostEqual(lo, 0.2366, places=3)
        self.assertAlmostEqual(hi, 0.7634, places=3)

    def test_median_and_bootstrap(self):
        self.assertEqual(evaluate.median([3.0, 1.0, 2.0]), 2.0)
        self.assertEqual(evaluate.median([-math.inf, 1.0]), -math.inf)
        rng = random.Random(0)
        hits = 0
        for trial in range(60):
            lo, hi = evaluate.bootstrap_median_interval([rng.gauss(0, 1) for _ in range(40)], 200, trial)
            hits += lo <= 0.0 <= hi
        self.assertGreaterEqual(hits, 50)  # nominal 57 of 60

    def test_failures_stay_in_the_denominator(self):
        good = {"valid": True, "exact_tokens": False, "exact_canonical": False, "skeleton_match": True, "recovered": True,
                "r2_raw": 0.5, "r2_refined": 1.0, "coefficient_error_raw": 0.1, "coefficient_error_refined": 0.01,
                "curve_distance_refined": None}
        bad = {**good, "skeleton_match": False, "recovered": False, "r2_raw": -math.inf, "r2_refined": -math.inf,
               "coefficient_error_raw": None, "coefficient_error_refined": None}
        s = evaluate.summarize([good, bad, bad], 100)
        self.assertEqual((s["recovered"]["count"], s["recovered"]["n"]), (1, 3))
        self.assertEqual(s["r2_refined"]["median"], "-inf")
        self.assertEqual(s["coefficient_error_refined"]["n"], 1)


TINY = {
    "seed": 2026,
    "experiment_name": "tiny",
    "model": {"pretrained_weights": None, "num_numeric_dims": 3, "d_model": 32, "n_heads": 2, "enc_layers": 1,
              "dec_layers": 1, "d_ff": 32, "dropout": 0.0, "max_seq_len": 48, "patch_size": 16},
    "data": {"dataset_id": "math,phys"},
    "training": {"lr": 1e-3, "warmup_steps": 2, "total_steps": 3, "batch_size": 16, "precision": "fp32"},
}


@unittest.skipUnless(torch is not None, "requires torch and NumPy")
class EvaluateDriverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.vault = CartesianVault(root=cls.root)
        generate_dataset(cls.vault, "math", num_samples=240, shard_size=120, seed=3, disambiguate_tasks=True)
        physics_data.generate_physics_dataset(cls.vault, "phys", 96, shard_size=48, seed=3)
        with contextlib.redirect_stdout(io.StringIO()):
            train.run_training(copy.deepcopy(TINY), cls.vault, "math,phys", "tiny", eval_every=100)
        cls.ckpt = cls.root / "runs" / "tiny" / "checkpoints" / "latest.pt"
        # One structure per record: an untrained network writes long expressions that are slow to refit.
        cls.fast = cls.root / "fast_rules.json"
        one = reranking.SelectionRule(beam_size=1)
        cls.fast.write_text(json.dumps({"rules": dataclasses.asdict(reranking.SelectionRules(one, one, one, one, one))}))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_eval(self, *argv, ckpt=None):
        out, rows = self.root / "report.json", self.root / "rows.jsonl"
        text = io.StringIO()
        with contextlib.redirect_stdout(text), contextlib.redirect_stderr(text):
            rc = evaluate.main(["--checkpoint", str(ckpt or self.ckpt), "--vault-root", str(self.root), "--beam-size", "1",
                                "--per-type", "2", "--bootstrap", "100", "--device", "cpu", "--out", str(out),
                                "--rows-out", str(rows), "--selection", str(self.fast), *argv])
        return rc, json.loads(out.read_text()), [json.loads(line) for line in rows.read_text().splitlines()]

    def test_scores_only_records_outside_the_training_tier(self):
        rc, report, rows = self.run_eval()
        self.assertEqual(rc, 0)
        self.assertTrue(torch.is_grad_enabled(), "evaluation must not switch off gradients for its caller")
        self.assertEqual(set(report["results"]), set(evaluate.TEST_TIERS))
        self.assertTrue(report["selection"]["same_corpus_as_training"])
        split = load_checkpoint(self.ckpt)["split"]
        cfg, trained = evaluate.SplitConfig.from_dict(split["config"]), evaluate.unpack_hashes(split["train_target_hashes"])
        records = {r["id"]: r for d in ("math", "phys") for r in iter_dataset_records(self.root / "datasets" / d)}
        self.assertTrue(rows)
        for row in rows:
            place = evaluate.place_record(records[row["id"]], cfg, TOK)
            self.assertEqual(place.tier, row["group"])
            self.assertNotIn(place.target_hash, trained)
        methods = {r["method"] for r in rows}
        self.assertEqual(methods, {
            "model", "model_selected", "model_recombined", "constant_guess", "nearest_neighbour", "sparse_regression",
            "sparse_regression_ic", "training_structures_ic", "training_terms_ic",
            "true_structure_fit"})
        family = report["results"][evaluate.TEST_TIERS[2]]
        self.assertEqual(family["constant_guess"]["overall"]["skeleton_match"]["count"], 0)

    def test_reranking_picks_the_hypothesis_that_explains_the_input(self):
        rec = physics_data.generate_physics_sample(0, random.Random(2), TOK, "burgers", 0.005)
        heat = encode_expression(physics_data.FIELD_SYSTEMS["heat"].target({"D": 0.4}), rec["task"], TOK)
        burgers = encode_expression(
            physics_data.FIELD_SYSTEMS["burgers"].target({"nu": 0.3, "lam": 0.9}), rec["task"], TOK)
        network = evaluate.ModelPredictor(None, None, TOK, None, 2)
        network._last = (rec["id"], [heat, burgers])
        self.assertEqual((network.first(rec), network.reranked(rec)), (heat, burgers))
        network._last = (rec["id"], [burgers, heat])
        self.assertEqual(network.reranked(rec), burgers)

    def test_rules_are_tuned_on_validation_records_only_and_reach_the_evaluation(self):
        split = load_checkpoint(self.ckpt)["split"]
        cfg, tiers = evaluate.SplitConfig.from_dict(split["config"]), set()
        records = {r["id"]: r for d in ("math", "phys") for r in iter_dataset_records(self.root / "datasets" / d)}
        # Beam 1 and 2 only: an untrained network writes long expressions that are slow to refit.
        with mock.patch.object(scoring, "score_prediction", wraps=scoring.score_prediction) as spy, \
                mock.patch.object(reranking.TrainingStructures, "add", autospec=True) as listed, \
                mock.patch.object(reranking, "GRID_BEAM", (1, 2)):
            report = reranking.tune(self.ckpt, str(self.root), 1, device_name="cpu")
        for call in spy.call_args_list:
            tiers.add(evaluate.place_record(records[call.args[0]["id"]], cfg, TOK).tier)
        self.assertEqual(tiers, {"val"})
        self.assertEqual({evaluate.place_record(c.args[1], cfg, TOK).tier for c in listed.call_args_list}, {"train"})
        self.assertEqual(max(g["recovered"] for g in report["grid"]),
                         report["results"]["model_selected"]["overall"]["recovered"]["count"])
        path = self.root / "selection.json"
        report["rules"]["select"].update(beam_size=1, kappa=5.0)
        path.write_text(json.dumps(report))
        with mock.patch.object(evaluate, "choose", wraps=evaluate.choose) as chosen:
            _, scored, _ = self.run_eval("--no-baselines", "--selection", str(path))
        self.assertEqual({k: v for k, v in scored["selection_rules"].items() if k != "source"}, report["rules"])
        self.assertEqual({dataclasses.asdict(c.args[2]) == report["rules"]["select"] for c in chosen.call_args_list}, {True})
        hypotheses = [tuple(h.ids) for c in chosen.call_args_list for h in c.args[1]]
        self.assertEqual(len(hypotheses), chosen.call_count)
        # Each record is judged on hypotheses decoded for it, not on those of the previous record.
        self.assertEqual({c.args[0]["token_ids"][1] == c.args[1][0].ids[1] for c in chosen.call_args_list}, {True})

    def test_leaked_target_is_an_error(self):
        ckpt = load_checkpoint(self.ckpt)
        cfg = evaluate.SplitConfig.from_dict(ckpt["split"]["config"])
        leaked = next(p.target_hash for r in iter_dataset_records(self.root / "datasets" / "math")
                      for p in [evaluate.place_record(r, cfg, TOK)] if p.tier in evaluate.TEST_TIERS)
        ckpt["split"]["train_target_hashes"] = evaluate.unpack_hashes(ckpt["split"]["train_target_hashes"]) | {leaked}
        from cartesian_ai.splits import pack_hashes

        ckpt["split"]["train_target_hashes"] = pack_hashes(ckpt["split"]["train_target_hashes"])
        path = self.root / "leaked.pt"
        torch.save(ckpt, path)
        with self.assertRaises(evaluate.HeldOutLeakError):
            self.run_eval(ckpt=path)

    def test_gates_set_the_exit_status(self):
        gate = f"{evaluate.TEST_TIERS[0]}/model/overall/valid>="
        rc, report, _ = self.run_eval("--no-baselines", "--require", gate + "1.0")
        self.assertEqual((rc, report["gates"][0]["met"]), (0, True))
        rc, report, _ = self.run_eval(
            "--no-baselines", "--require", f"{evaluate.TEST_TIERS[0]}/model/overall/exact_canonical>=0.99")
        self.assertEqual((rc, report["gates"][0]["met"]), (1, False))

    def test_sr_bench_feeds_observations_to_the_network(self):
        bench = Path(__file__).resolve().parents[2] / "benchmarks" / "cartesian_sr_bench.json"
        records, skipped = evaluate.sr_bench_records(bench, 3)
        self.assertEqual((len(records), skipped), (24, []))
        for rec in records:  # the truth must score as recovered, or the benchmark could not be passed
            self.assertTrue(score_prediction(rec, rec["token_ids"], TOK)["recovered"], rec["id"])
        self.assertEqual(len(evaluate.sr_bench_records(bench, 2)[1]), 8)
        rc, report, _ = self.run_eval("--no-baselines", "--sr-bench", str(bench))
        self.assertEqual(report["sr_bench"]["num_problems"], 24)

    def legacy_checkpoint(self, dataset_id):
        """A 2-column checkpoint in the format written before splits were recorded."""
        cfg = copy.deepcopy(TINY)
        del cfg["model"]["num_numeric_dims"]
        cfg["data"] = {"dataset_id": dataset_id}
        model = train.CartesiaNetV0(train.build_model_config(cfg, TOK))
        path = self.root / "legacy.pt"
        torch.save({"step": 7, "best_val_loss": 1.0, "vocab_size": 292, "config": cfg, "metrics": {},
                    "model_state_dict": model.state_dict(), "optimizer_state_dict": {}, "scaler_state_dict": None}, path)
        return path

    def test_legacy_checkpoint_is_scored_on_its_original_random_split(self):
        path = self.legacy_checkpoint("toy_corpus")
        generate_dataset(self.vault, "toy__math", num_samples=150, shard_size=100, seed=77, disambiguate_tasks=True)
        generate_pde_dataset(self.vault, "toy__physics", num_samples=150, shard_size=100, seed=78)
        ordered = [r for d in ("toy__math", "toy__physics") for r in iter_dataset_records(self.root / "datasets" / d)]
        known = {ordered[5]["id"]: ordered[5]["expression_infix"]}
        preset = {"dataset_id": "toy", "disambiguate": True, "math": (150, 77), "physics": (150, 78), "known": known}
        with mock.patch.dict(evaluate.LEGACY_PRESETS, {"toy": preset}):
            parser_choices = ["--legacy-preset", "toy"]
            rc, report, rows = self.run_eval(*parser_choices, "--per-type", "50", ckpt=path)
            self.assertEqual(rc, 0)
            val_idx, train_idx = train.legacy_split_indices(300, 0.1, 2026)
            self.assertEqual({r["id"] for r in rows}, {ordered[i]["id"] for i in val_idx})
            trained = {evaluate.target_hash(ordered[i], TOK) for i in train_idx}
            by_id = {r["id"]: r for r in ordered}
            for row in rows:
                self.assertEqual(evaluate.target_hash(by_id[row["id"]], TOK) in trained, row["group"] == evaluate.SEEN)
            self.assertEqual(report["selection"]["published_records_confirmed"], 1)

            preset["known"] = {ordered[5]["id"]: "x"}
            with self.assertRaisesRegex(RuntimeError, "not the corpus"):
                self.run_eval(*parser_choices, ckpt=path)
        with self.assertRaisesRegex(ValueError, "not a released preset"):
            self.run_eval(ckpt=path)

    def test_recorded_random_split_is_used_with_its_own_ratio_and_seed(self):
        """A new checkpoint on the random split must not be scored on another random split."""
        cfg = copy.deepcopy(TINY)
        cfg["data"]["split"] = {"scheme": "legacy_random_v0", "val_ratio": 0.25, "seed": 5}
        with contextlib.redirect_stdout(io.StringIO()):
            train.run_training(cfg, self.vault, "math,phys", "tiny_random", eval_every=100)
        path = self.root / "runs" / "tiny_random" / "checkpoints" / "latest.pt"
        ordered = [r["id"] for d in ("math", "phys") for r in iter_dataset_records(self.root / "datasets" / d)]
        val_idx, _ = train.legacy_split_indices(len(ordered), 0.25, 5)
        rc, report, rows = self.run_eval("--no-baselines", "--per-type", "500", ckpt=path)
        self.assertEqual(rc, 0)
        self.assertEqual({r["id"] for r in rows}, {ordered[i] for i in val_idx})
        self.assertEqual((report["split"]["val_ratio"], report["split"]["seed"]), (0.25, 5))
        for other in ("phys,math", "math"):
            with self.assertRaisesRegex(evaluate.HeldOutLeakError, "training targets recorded"):
                self.run_eval("--dataset-id", other, ckpt=path)
        shard = sorted((self.root / "datasets" / "math").glob("shard_*.jsonl.gz"))[:1]
        split = load_checkpoint(path)["split"]
        with self.assertRaisesRegex(ValueError, "not from the corpus"):
            list(eval_neural_plus_lm.heldout_records(shard, split, 2026))

    def test_wrong_preset_for_a_released_checkpoint_is_refused(self):
        path = self.legacy_checkpoint("l4_physics_v1_200k")
        with self.assertRaisesRegex(ValueError, "trained on the physics-45m corpus"):
            self.run_eval("--legacy-preset", "v1", ckpt=path)

    def test_trivial_baselines(self):
        recs = [r for d in ("math", "phys") for r in iter_dataset_records(self.root / "datasets" / d)]
        nearest = evaluate.NearestNeighbour(recs)
        for rec in recs[::20]:
            moved = {**rec, "points": [[*p[:-1], p[-1] + 1e-4] for p in rec["points"]]}
            self.assertEqual(nearest(moved), rec["token_ids"], rec["id"])
        heat = [physics_data.generate_physics_sample(i, random.Random(i), TOK, "heat", 0.0, {"D": d})
                for i, d in enumerate((0.2, 0.5, 0.6, 1.4))]
        waves = [physics_data.generate_physics_sample(9 + i, random.Random(i), TOK, "wave") for i in range(2)]
        guess = evaluate.ConstantGuess(waves + heat, TOK)(waves[0])
        self.assertIn(guess, [heat[1]["token_ids"], heat[2]["token_ids"]])

    def test_fresh_records_for_released_checkpoints(self):
        path = self.legacy_checkpoint("l4_physics_v1_200k")
        rc, report, rows = self.run_eval("--legacy-fresh-seed", "991", "--no-baselines", "--per-type", "1", ckpt=path)
        self.assertEqual((rc, set(report["results"])), (0, {evaluate.FRESH}))
        self.assertEqual(len([r for r in rows if r["method"] == "model"]), 9)
        # Records without a time axis cannot be refitted, so nothing can be selected by misfit there.
        self.assertEqual(len([r for r in rows if r["method"] == "model_selected"]), 6)
        with self.assertRaisesRegex(ValueError, "released training corpus"):
            self.run_eval("--legacy-fresh-seed", "202622", ckpt=path)

    def test_ablation_script_uses_held_out_records_only(self):
        shards = sorted((self.root / "datasets" / "math").glob("shard_*.jsonl.gz"))
        ids = [r["id"] for r in iter_dataset_records(self.root / "datasets" / "math")]
        val_idx, _ = train.legacy_split_indices(240, 0.1, 2026)
        got = [r["id"] for r in eval_neural_plus_lm.heldout_records(shards[1:], None, 2026)]
        self.assertEqual(got, [ids[i] for i in sorted(val_idx) if i >= 120])
        out = self.root / "ablation.json"
        text = io.StringIO()
        with contextlib.redirect_stdout(text):
            rc = eval_neural_plus_lm.main(["--checkpoint", str(self.legacy_checkpoint("math")), "--config",
                                           str(self.write_config()), "--shards", str(shards[1]), "--out", str(out),
                                           "--beam-size", "1"])
        self.assertEqual(rc, 0)
        with contextlib.redirect_stdout(io.StringIO()):
            failing = eval_neural_plus_lm.main(["--checkpoint", str(self.root / "legacy.pt"), "--config",
                                                str(self.root / "legacy.yaml"), "--shards", str(shards[1]), "--out",
                                                str(out), "--beam-size", "1", "--min-high-precision-pct", "101"])
        self.assertEqual(failing, 1)
        report = json.loads(out.read_text())
        self.assertEqual(report["heldout_split"], "legacy_random_v0")
        self.assertEqual(report["overall_all_64"]["num_samples"], len(got))

    def write_config(self):
        path = self.root / "legacy.yaml"
        lines = ["seed: 2026", "model:"]
        lines += [f"  {k}: {'null' if v is None else v}" for k, v in TINY["model"].items() if k != "num_numeric_dims"]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path


if __name__ == "__main__":
    unittest.main()
