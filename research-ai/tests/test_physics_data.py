"""Physics corpora: identifiability of the new one, reproducibility and known defect of the old one."""

import hashlib
import json
import math
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartesian_ai import pde_data, physics_data  # noqa: E402
from cartesian_ai.data_factory import iter_dataset_records, parse_prefix_ids, verify_grammar_sequence  # noqa: E402
from cartesian_ai.drive_vault import CartesianVault  # noqa: E402
from cartesian_ai.identification import reconstruct_field, refit_law  # noqa: E402
from cartesian_ai.physics_data import FIELD_SYSTEMS, PHYSICS_SYSTEMS_V1, TRAJECTORY_SYSTEMS  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

TOK = CartesianMathTokenizer()


def sample(system, seed=0, noise=0.0, coefficients=None):
    return physics_data.generate_physics_sample(0, random.Random(seed), TOK, system, noise, coefficients)


def spec_of(system):
    return FIELD_SYSTEMS.get(system) or TRAJECTORY_SYSTEMS[system]


def model_input(rec):
    """Everything the network sees, and nothing else."""
    return {k: rec[k] for k in ("task", "points", "raster_u8_b64", "raster_shape")}


def recovery_error(rec):
    fit = refit_law(model_input(rec), parse_prefix_ids(rec["token_ids"], TOK))
    return max(abs(a - b) / abs(b) for a, b in zip(fit.refined, fit.initial))


class IdentifiabilityTests(unittest.TestCase):
    def test_unidentifiable_draws_are_rejected(self):
        limit = physics_data.IDENTIFIABILITY_TOLERANCE
        errors = [2.0 * limit, math.inf, 0.5 * limit]
        with mock.patch.object(physics_data, "_identified", lambda *_a: errors.pop(0)):
            rec = sample("heat")
        self.assertEqual((errors, rec["clean_least_squares_error"]), ([], round(0.5 * limit, 6)))
        with mock.patch.object(physics_data, "_identified", lambda *_a: math.inf):
            with self.assertRaisesRegex(RuntimeError, "no identifiable heat record"):
                sample("heat")

    def test_changing_one_coefficient_changes_the_input(self):
        """Same RNG state, one coefficient raised by 20%: the points must move by more than 1% of
        their range. The old heat and wave generators give exactly zero here."""
        for system in PHYSICS_SYSTEMS_V1:
            spec = spec_of(system)
            mid = {name: 0.5 * (lo + hi) for name, lo, hi in spec.coefficients}
            base = sample(system, 3, coefficients=mid)
            for name in mid:
                moved = sample(system, 3, coefficients={**mid, name: 1.2 * mid[name]})
                values = [p[-1] for p in base["points"]]
                shift = max(abs(a[-1] - b[-1]) for a, b in zip(base["points"], moved["points"]))
                self.assertGreater(shift, 0.01 * (max(values) - min(values)), f"{system}.{name}")
                # Not asserted for the raster: it is normalized, and the coefficients of u*u_x in
                # Burgers and KdV only rescale u, so the scale in the points is what identifies them.
                self.assertEqual(base["points"][-1][0], moved["points"][-1][0])

    def test_window_does_not_depend_on_the_coefficients(self):
        for system in PHYSICS_SYSTEMS_V1:
            spec = spec_of(system)
            lows = sample(system, 1, coefficients={n: lo for n, lo, _ in spec.coefficients})
            highs = sample(system, 2, coefficients={n: hi for n, _, hi in spec.coefficients})
            self.assertEqual(lows["window"], highs["window"], system)

    def test_least_squares_recovers_coefficients_from_the_model_input(self):
        """Labels are never passed to the estimator; it gets the input fields and the structure."""
        for system in PHYSICS_SYSTEMS_V1:
            errors = sorted(recovery_error(sample(system, s)) for s in range(5))
            self.assertLess(errors[2], 0.02, f"{system}: median error {errors[2]}")

    def test_recovery_degrades_gracefully_with_noise(self):
        for system in FIELD_SYSTEMS:
            errors = sorted(recovery_error(sample(system, s, noise=0.01)) for s in range(5))
            self.assertLess(errors[2], 0.05, f"{system}: median error {errors[2]} at 1% noise")

    def test_noise_reaches_points_and_raster(self):
        for system in ("heat", "duffing"):
            clean, noisy = sample(system, 4), sample(system, 4, noise=0.03)
            self.assertEqual(clean["coefficients"], noisy["coefficients"])
            self.assertNotEqual(clean["points"], noisy["points"])
            self.assertNotEqual(clean["raster_u8_b64"], noisy["raster_u8_b64"])

    def test_noise_level_is_relative_to_the_standard_deviation_of_each_channel(self):
        def deviation(values):
            mean = sum(values) / len(values)
            return math.sqrt(sum((v - mean) ** 2 for v in values) / len(values))

        for system, channels in (("heat", (2,)), ("harmonic", (1, 2))):
            for level in (0.005, 0.03):
                for ch in channels:
                    ratios = []
                    for seed in range(6):
                        clean, noisy = sample(system, seed), sample(system, seed, noise=level)
                        self.assertEqual([p[0] for p in clean["points"]], [p[0] for p in noisy["points"]])
                        diff = [a[ch] - b[ch] for a, b in zip(noisy["points"], clean["points"])]
                        ratios.append(deviation(diff) / deviation([p[ch] for p in clean["points"]]) / level)
                    # 384 draws; the 64 points of a field only estimate the deviation of the whole field
                    self.assertAlmostEqual(sum(ratios) / len(ratios), 1.0, delta=0.15, msg=f"{system} {level} {ch}")

    def test_wrong_structure_fits_worse(self):
        rec = sample("heat_decay", 5)
        right = refit_law(rec, spec_of("heat_decay").target({"D": 1.0, "g": 1.0}))
        wrong = refit_law(rec, spec_of("wave").target({"c2": 1.0}))
        self.assertGreater(right.r2, 0.999)
        self.assertLess(wrong.r2, 0.99)

    def test_two_column_points_are_rejected(self):
        rec = pde_data.generate_heat_pde_sample(0, random.Random(1), TOK)
        with self.assertRaisesRegex(ValueError, "time axis"):
            reconstruct_field(rec)


class DatasetTests(unittest.TestCase):
    def test_records_are_valid_and_independent_of_sharding(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = CartesianVault(root=tmp)
            physics_data.generate_physics_dataset(vault, "a", 32, shard_size=32, seed=9)
            manifest = physics_data.generate_physics_dataset(vault, "b", 32, shard_size=9, seed=9, workers=2)
            a = list(iter_dataset_records(vault.root / "datasets" / "a"))
            b = list(iter_dataset_records(vault.root / "datasets" / "b"))
        self.assertEqual(a, b)
        self.assertEqual(manifest["num_numeric_dims"], 3)
        self.assertEqual({r["sample_type"] for r in a}, {f"phys_{s}" for s in PHYSICS_SYSTEMS_V1})
        for r in a:
            self.assertEqual(TOK.encode_prefix(r["prefix_tokens"], task=r["task"]), r["token_ids"])
            self.assertTrue(verify_grammar_sequence(r["token_ids"], TOK))
            self.assertEqual({len(p) for p in r["points"]}, {3})

    def test_heat_and_wave_targets_differ_in_structure(self):
        heat, wave = sample("heat"), sample("wave")
        self.assertEqual(heat["prefix_tokens"][1:3], ["OP:diff_t", "VAR:y"])
        self.assertEqual(wave["prefix_tokens"][1:4], ["OP:diff_t", "OP:diff_t", "VAR:y"])


class LegacyCorpusTests(unittest.TestCase):
    def test_generator_0_2_targets_are_frozen(self):
        """evaluate.py regenerates the released training sets, so these generators must not change.

        The digest was computed with the code at commit 20a6c0b."""
        with tempfile.TemporaryDirectory() as tmp:
            vault = CartesianVault(root=tmp)
            pde_data.generate_pde_dataset(vault, "a", num_samples=60, shard_size=60, seed=2026)
            recs = [[r["id"], r["token_ids"]] for r in iter_dataset_records(vault.root / "datasets" / "a")]
        self.assertEqual(
            hashlib.sha256(json.dumps(recs).encode()).hexdigest(),
            "084e2d76ab0fdc10eb46d3a642ca7a3b1d581a364e1556ab53eebcf8a2d3bf0b",
        )

    def test_old_heat_and_wave_inputs_do_not_depend_on_the_coefficient(self):
        """Documents the defect that `pde_data.py` warns about."""
        original = pde_data._sample_quantized
        try:
            for gen, values in ((pde_data.generate_heat_pde_sample, (0.3, 1.2)), (pde_data.generate_wave_pde_sample, (1.0, 2.0))):
                recs = []
                for v in values:
                    pde_data._sample_quantized = lambda rng, *_a, v=v: (rng.random(), v)[1]
                    recs.append(gen(0, random.Random(11), TOK))
                self.assertEqual(recs[0]["points"], recs[1]["points"])
                self.assertEqual(recs[0]["raster_u8_b64"], recs[1]["raster_u8_b64"])
                self.assertNotEqual(recs[0]["token_ids"], recs[1]["token_ids"])
        finally:
            pde_data._sample_quantized = original


if __name__ == "__main__":
    unittest.main()
