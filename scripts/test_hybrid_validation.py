#!/usr/bin/env python3
"""scripts/hybrid_validation.py: counts are copied faithfully, and reports that do not belong together are refused."""

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hybrid_validation  # noqa: E402

RULE = {"kappa": 1.0, "lam": 0.5, "unseen": 0.3}


def cell(n, recovered):
    return {"n": n, "structure": n, "recovered": recovered, "recovered_own": n, "law_agrees_own": n, "close_over_1": 0}


def reports():
    rules = {"field": RULE, "trajectory": RULE}
    score = {"records": 840, "ids_sha256": "a", "weight": 0.0, "rules": rules}
    return {
        "tuning.json": {"kinds": {k: {"rule": RULE, "records": 60, "known": 59, "withheld": 40, "grid": [1, 2]} for k in rules}},
        "known.json": {**score, "withheld": False, "results": {"field": cell(540, 535), "trajectory": cell(300, 261)}},
        "withheld.json": {**score, "withheld": True, "results": {"field": cell(540, 500), "trajectory": cell(300, 190)}},
        "closed.json": {"ids_sha256": "b", "results": {"closed_list": {"function": {"n": 60, "recovered": 50, "recovered_own": 50}}}},
        "native.json": {"records": 840, "kinds": {"field": {"records": 540, "first_equal": 540, "median_seconds": 0.1}}, "different": [{"id": "a", "seconds": 1.0}]},
    }


class HybridValidationTests(unittest.TestCase):
    def build(self, data, check=False):
        with tempfile.TemporaryDirectory() as folder:
            for name, content in data.items():
                (Path(folder) / name).write_text(json.dumps(content))
            selection = Path(folder) / "selection.json"
            cell = {"recovered": {"count": 5, "n": 6}}
            types = {"explicit_1d": cell, "phys_duffing": cell, "phys_harmonic": cell, "phys_wave": cell}
            selection.write_text(json.dumps({"results": {m: {"by_sample_type": types} for m in ("model_selected", "training_structures_ic")}}))
            if check:
                return hybrid_validation.build(Path(folder), selection, "c0ffee")
            digest = mock.Mock(hexdigest=lambda: json.loads((hybrid_validation.ROOT / "benchmarks/results/implicate_v3_physics.json").read_text())["sha256"]["selection.json"])
            with mock.patch.object(hybrid_validation.hashlib, "sha256", return_value=digest):
                return hybrid_validation.build(Path(folder), selection, "c0ffee")

    def test_gates_use_the_common_refit_and_can_fail(self):
        report = self.build(reports())
        self.assertEqual({k: (v["count"], v["met"]) for k, v in report["gates"].items()},
                         {"field": (535, True), "trajectory_known": (261, False), "trajectory_own_structure_withheld": (190, True)})
        self.assertNotIn("grid", report["development"]["field"])
        self.assertEqual(report["native"], {"records": 840, "kinds": {"field": {"records": 540, "first_equal": 540}}, "different": [{"id": "a"}]})
        self.assertEqual(report["earlier_methods"]["closed_list"]["function"]["recovered"], 50)
        self.assertEqual(report["earlier_methods"]["operon"]["function"]["n"], 60)

    def test_counts_of_the_network_come_from_the_registered_run(self):
        self.assertEqual(self.build(reports())["earlier_methods"]["network"],
                         {"function": {"recovered": 5, "n": 6}, "trajectory": {"recovered": 10, "n": 12}, "field": {"recovered": 5, "n": 6}})
        with self.assertRaisesRegex(ValueError, "registered"):
            self.build(reports(), check=True)

    def test_reports_of_different_runs_are_refused(self):
        def changed(name, key, value):
            data = copy.deepcopy(reports())
            data[name][key] = value
            return data

        for data in (changed("withheld.json", "ids_sha256", "b"), changed("withheld.json", "withheld", False), changed("known.json", "weight", 0.5),
                     changed("native.json", "records", 5), changed("known.json", "rules", {"field": {**RULE, "kappa": 2.0}, "trajectory": RULE}),
                     changed("known.json", "results", {"field": cell(500, 500), "trajectory": cell(300, 300)})):
            with self.assertRaises(ValueError):
                self.build(data)


if __name__ == "__main__":
    unittest.main()
