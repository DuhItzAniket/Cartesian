"""Preregistration cannot be changed or added late, and the gates are judged as written."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartesian_ai import prereg  # noqa: E402


def row(i, method, ok, group="test_unseen_constants", st="phys_heat", noise=0.01):
    return {"id": f"r{i}", "method": method, "group": group, "sample_type": st, "noise_level": noise,
            "recovered": ok, "skeleton_match": ok}


class RegistrationTests(unittest.TestCase):
    def test_fixed_before_training(self):
        with tempfile.TemporaryDirectory() as tmp:
            path, ckpt = Path(tmp) / "p.json", Path(tmp) / "latest.pt"
            first = prereg.register(path, {"seed": 1}, [ckpt])
            ckpt.write_bytes(b"x")
            self.assertEqual(prereg.register(path, {"seed": 1}, [ckpt]), first)  # a resumed session
            with self.assertRaises(ValueError):
                prereg.register(path, {"seed": 2}, [ckpt])
            with self.assertRaises(ValueError):
                prereg.register(Path(tmp) / "late.json", {"seed": 1}, [ckpt])
            stored = json.loads(path.read_text())
            stored["gates"][0]["threshold"] = 0.1
            path.write_text(json.dumps(stored))
            with self.assertRaises(ValueError):
                prereg.load(path)

    def test_mcnemar(self):
        self.assertEqual(prereg.mcnemar_p(0, 0), 1.0)
        self.assertAlmostEqual(prereg.mcnemar_p(10, 0), 2 / 1024)
        self.assertAlmostEqual(prereg.mcnemar_p(8, 2), 2 * (1 + 10 + 45) / 1024)
        self.assertLess(prereg.mcnemar_p(3000, 0), 1e-300)


class JudgeTests(unittest.TestCase):
    gate = {g["id"]: g for g in prereg.DEFAULT_GATES}

    def test_rate_gate_selects_kind_and_noise(self):
        rows = [row(i, "model_selected", i < 8) for i in range(10)]
        rows += [row(100 + i, "model_selected", False, noise=0.03) for i in range(5)]
        rows += [row(200 + i, "model_selected", False, st="phys_duffing") for i in range(5)]
        rows += [row(300 + i, "model_selected", False, st="explicit_1d") for i in range(5)]
        rows += [row(400 + i, "model", False) for i in range(5)]
        v = prereg.judge_gate(self.gate["G2"], rows)
        self.assertEqual((v["n"], v["count"], v["met"]), (10, 8, True))
        self.assertFalse(prereg.judge_gate(self.gate["G2"], rows[1:])["met"])  # 7 of 9
        self.assertEqual(prereg.judge_gate(self.gate["G1"], rows)["count"], 0)

    def test_lower_bound_gate(self):
        rows = [row(i, "model_selected", i < 8, group="test_unseen_skeleton") for i in range(100)]
        self.assertFalse(prereg.judge_gate(self.gate["G4"], rows)["met"])  # 8%, lower bound 4.1%
        rows = [row(i, "model_selected", i < 12, group="test_unseen_skeleton") for i in range(100)]
        self.assertTrue(prereg.judge_gate(self.gate["G4"], rows)["met"])

    def test_paired_gate_needs_the_right_direction(self):
        for better, met in (("model_selected", True), ("nearest_neighbour", False)):
            worse = "nearest_neighbour" if met else "model_selected"
            rows = [row(i, better, True) for i in range(20)] + [row(i, worse, i < 8) for i in range(20)]
            self.assertEqual(prereg.judge_gate(self.gate["G3"], rows)["met"], met)
        with self.assertRaises(ValueError):
            prereg.judge_gate(self.gate["G3"], rows[1:])

    def test_judge_reports_negative_results_and_missing_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            path, rows = Path(tmp) / "p.json", Path(tmp) / "rows.jsonl"
            prereg.register(path, {})
            data = [row(i, m, False) for i in range(20) for m in
                    ("model_selected", "nearest_neighbour", "model_recombined", "sparse_regression_ic",
                     "training_structures_ic", "training_terms_ic")]
            rows.write_text("\n".join(json.dumps(r) for r in data) + "\n")
            out = prereg.judge(path, rows, Path(tmp) / "v.json")
            self.assertEqual((out["met"], out["negative_results"], out["not_judged"]), ([], ["G2", "G3", "G5", "G6"], ["G1", "G4", "G7"]))


if __name__ == "__main__":
    unittest.main()
