"""Distance of held-out records from the training part."""

import json
import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartesian_ai.physics_data import generate_physics_sample  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

try:
    import numpy as np

    from cartesian_ai import evaluate as ev
    from cartesian_ai import split_audit as sa
except ImportError:
    np = None

TOK = CartesianMathTokenizer()


def harmonic(a, seed=0):
    rec = generate_physics_sample(0, random.Random(seed), TOK, "harmonic", 0.0, {"a": a})
    return {**rec, "id": f"h_{a}_{seed}"}


@unittest.skipIf(np is None, "NumPy or PyTorch is not installed")
class CompareTests(unittest.TestCase):
    def compare(self, rec, *trained):
        return sa.Training([sa.describe(r, TOK) for r in trained]).compare(sa.describe(rec, TOK), True)

    def test_distance_and_digits(self):
        out = self.compare(harmonic(2.0), harmonic(2.002), harmonic(3.0))
        self.assertAlmostEqual(out["distance"], 0.001, delta=1e-9)
        self.assertEqual((out["digits"], out["target_in_training"], out["points_in_training"]), (3, False, False))
        self.assertEqual(self.compare(harmonic(2.0), harmonic(3.0))["digits"], 0)

    def test_overlap_is_found(self):
        out = self.compare(harmonic(2.0), harmonic(2.0, seed=1))
        self.assertEqual((out["distance"], out["digits"], out["target_in_training"], out["points_in_training"]), (0.0, 5, True, False))
        self.assertTrue(self.compare(harmonic(2.0), harmonic(2.0))["points_in_training"])

    def test_all_constants_must_come_from_one_record(self):
        def seen(*constants):
            return sa.Seen("i", str(constants), "C*a+C*b", constants, b"")

        out = sa.Training([seen(1.0, 5.0), seen(4.0, 2.0)]).compare(seen(1.0, 2.0), True)
        self.assertEqual((out["distance"], out["digits"]), (1.5, 0))


@unittest.skipIf(np is None, "NumPy or PyTorch is not installed")
class RunTests(unittest.TestCase):
    def test_program(self):
        from cartesian_ai.drive_vault import CartesianVault
        from cartesian_ai.physics_data import generate_physics_dataset
        from cartesian_ai.splits import SplitConfig
        from cartesian_ai.train import load_training_split

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            generate_physics_dataset(CartesianVault(root=root), "tiny", 120, 60, 5, systems=("harmonic", "duffing", "heat"), noise_levels=(0.0,))
            dirs = [root / "datasets" / "tiny"]
            config = SplitConfig(val_ratio=0.2, test_ratio=0.2, skeleton_ratio=0.0).to_dict()
            train, _, info = load_training_split(dirs, {"scheme": "canonical_target_hash_v1", "config": config})
            hashes = info.pop("train_target_hashes")
            groups, _, _ = ev.select_hash_split(dirs, {**info, "train_target_hashes": hashes}, 3, 1, TOK)
            split, rows, out = root / "heldout_eval.json", root / "rows.jsonl", root / "audit.json"
            split.write_text(json.dumps({"split": info}))
            rows.write_text("".join(json.dumps({"group": g, "id": r["id"]}) + "\n" for g, rs in groups.items() for r in rs))
            args = ["--vault-root", str(root), "--split", str(split), "--rows", str(rows), "--per-type", "3", "--workers", "2", "--out", str(out)]
            sa.main(args)
            report = json.loads(out.read_text())["records"]
            nearest = ev.NearestNeighbour(train)
            for rs in groups.values():
                for r in rs:
                    self.assertFalse(report[r["id"]]["target_in_training"])
                    self.assertGreater(report[r["id"]]["distance"], 0.0)
                    self.assertEqual(report[r["id"]]["nearest_of_all"], ev.score_prediction(r, nearest(r), TOK)["recovered"])
            rows.write_text(rows.read_text() + json.dumps({"group": "test_unseen_constants", "id": "x"}) + "\n")
            with self.assertRaisesRegex(RuntimeError, "scored records"):
                sa.main(args)


if __name__ == "__main__":
    unittest.main()
