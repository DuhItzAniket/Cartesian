#!/usr/bin/env python3
"""Tests of scripts/implicate_v3_heldout.py and of the published file.  Standard library only."""

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import implicate_v3_heldout as v3  # noqa: E402
from cartesian_ai import prereg  # noqa: E402
from released_models_heldout import METRICS, mcnemar, sha256  # noqa: E402

PUBLISHED = Path(__file__).resolve().parents[1] / "benchmarks" / "results" / "implicate_v3_physics.json"
WELL, HEAT, CURVE = "phys_double_well", "phys_heat", "implicit_2d"
RULE = {"beam_size": 5, "kappa": 5.0, "lam": 0.0, "floor": 1e-9}


def row(tier, method, st, i, right, law=True):
    curve = st == CURVE
    return {"group": tier, "method": method, "id": f"{tier}_{st}_{i}", "sample_type": st, "noise_level": None if curve else (0.0, 0.01)[i % 2],
            "exact_canonical": False, "skeleton_match": right, "recovered": right, "r2_refined": None if curve else 1.0 if law else "-inf",
            "r2_raw": None if curve else 0.9995 if i == 0 else 0.5}


def write_inputs(root, change=lambda files: None):
    """Two records per type and tier. The network is always right; the registered list misses the noisy double well, the new lists do not."""
    methods = {**{m: True for m in v3.NETWORK}, "true_structure_fit": True, "nearest_neighbour": False, "sparse_regression_ic": False,
               "training_structures_ic": False, "training_terms_ic": False}
    rows = [row(t, m, st, i, good or (i == 0 and m != "nearest_neighbour")) for t in (v3.KNOWN, v3.NEW_STRUCTURE, v3.NEW_FAMILY) for m, good in methods.items()
            for st in (WELL, HEAT, CURVE) for i in range(2) if st != CURVE or m not in v3.REGISTERED[:3]]
    listed_rows = [row(t, m, WELL, i, True) for t in (v3.KNOWN, v3.NEW_STRUCTURE, v3.NEW_FAMILY) for m in v3.LISTS for i in range(2)]

    def summary(rs):
        return {k: {"count": sum(r[k] for r in rs), "n": len(rs)} for k in METRICS.values()}

    results = {}
    for t, by_method in v3.group_rows(rows).items():
        results[t] = {m: {"overall": summary(rs), "by_sample_type": {st: summary([r for r in rs if r["sample_type"] == st]) for st in {r["sample_type"] for r in rs}},
                          "by_noise_level": {f"{v:g}": summary([r for r in rs if r["noise_level"] == v]) for v in (0.0, 0.01)}} for m, rs in by_method.items()}
    rules = {k: RULE for k in ("select", "known")}
    structures = [{"terms": "q^2 + q^4", "training_records": 3}]
    chosen = {name: {"kappa": 1.0, "lam": 0.5} for name in v3.LISTS}
    item = {"id": f"{v3.KNOWN}_{WELL}_1", "sample_type": WELL, "noise_level": 0.01, "true": "q^2 + q^4", "registered": "cos(q) + q^4", "registered_right": False,
            "constants_true": 2, "constants_registered": 2, "deviance_true_minus_registered_energy": 1.0, "deviance_true_minus_registered_trajectory": -2.0,
            "constant_error_energy": 0.1, "constant_error_trajectory": 0.01, "energy_fit": False, "trajectory_fit": True}
    files = {
        "run/heldout_rows.jsonl": rows, "lists/lists_rows.jsonl": listed_rows,
        "run/selection.json": {"checkpoint_sha256": "c", "rules": rules, "num_validation_records": 4, "recovered_by_any_hypothesis": {"5": 4}},
        "run/metrics.jsonl": [{"event": "session", "utc": "2026-01-01T00:00:00+00:00", "from_step": 0},
                              *({"event": "evaluation", "utc": f"2026-01-01T00:{10 * k}:00+00:00", "step": k,
                                 "last_metrics": {"val_loss": 2.0 - k / 2, "train_loss": 1.0, "token_accuracy": 0.5}} for k in (1, 2))],
        "run/native_parity.json": {"checkpoint": {"sha256": "c"}},
        "run/heldout_eval.json": {"results": results, "checkpoint": {"sha256": "c", "num_parameters": 1, "step": 2}, "selection_rules": {**rules, "source": "s"},
                                  "evaluated_at_utc": "d", "decoding": {}, "split": {}, "selection": {},
                                  "sr_bench": {"num_problems": 3, "not_run": [1], "targets_in_training": 1, "problems": [{"id": "p", "recovered": True}, {"id": "r", "recovered": False}],
                                               "other_methods": {"model_selected": {"recovered_ids": ["p", "r"]}}}},
        "lists/tuning.json": {"tuning": {"records": 4, "rules": chosen, "grids": {}}, "structures": structures, "registered_list_on_the_same_records": {}},
        "lists/lists.json": {"comparison_with_rows": {"records": 18, "ids_equal": True, "baselines": {"constant_guess": {"rows": 18, "different": []}}},
                             "rules": chosen, "structures": structures, "primary": v3.PRIMARY, "methods": {}, "corpus": {}, "seconds_per_record": {}, "finished_at_utc": "d",
                             "diagnosis": [item, {**item, "noise_level": 0.0}, {**item, "id": f"{v3.KNOWN}_{WELL}_0", "registered": "q^2 + q^4", "registered_right": True}]},
    }
    distance = {WELL: 0.0004, HEAT: 0.02, CURVE: 0.5}
    files["audit.json"] = {"records": {r["id"]: {
        "group": r["group"], "target_in_training": False, "points_in_training": r["sample_type"] == CURVE and r["id"].endswith("0"), "nearest_of_all": r["id"].endswith("1"),
        **({"distance": distance[r["sample_type"]], "digits": 3 if r["sample_type"] == WELL else 1} if r["group"] == v3.KNOWN else {})} for r in rows if r["method"] == "model"}}
    change(files)
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(r) + "\n" for r in data) if name.endswith("jsonl") else json.dumps(data))
    lists = files["lists/lists.json"]
    lists["comparison_with_rows"].setdefault("sha256", sha256(root / "run/heldout_rows.jsonl"))
    lists.setdefault("rows_sha256", sha256(root / "lists/lists_rows.jsonl"))
    (root / "lists/lists.json").write_text(json.dumps(lists))
    (root / "audit.json").write_text(json.dumps({"rows_sha256": sha256(root / "run/heldout_rows.jsonl"), **files["audit.json"]}))
    plan = {"question": "q", "selection_rule": "r", "evaluation": {}, "seed": 1, "datasets": [["d", 1.0]],
            "config": {"experiment_name": "e", "model": {}, "training": {}}}
    prereg.register(root / "run/preregistration.json", plan)
    prereg.judge(root / "run/preregistration.json", root / "run/heldout_rows.jsonl", root / "run/verdict.json")


class CollectTests(unittest.TestCase):
    def collect(self, change=lambda files: None, after=lambda root: None):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_inputs(root, change)
            after(root)
            v3.main(["--run", str(root / "run"), "--lists", str(root / "lists"), "--audit", str(root / "audit.json"), "--commit", "abc", "--out", str(root / "out.json")])
            return json.loads((root / "out.json").read_text())

    def test_counts_and_pairs(self):
        d = self.collect()
        self.assertEqual(d["run"]["repository_commit"], "abc")
        self.assertEqual([g["id"] for g in d["verdict"]["gates"]], [f"G{i}" for i in range(1, 8)])
        known = d["results"][v3.KNOWN]
        self.assertEqual((known["model"]["all"]["recovered"]["n"], known["model"]["physics"]["recovered"]["n"], known["model"]["trajectories"]["recovered"]["n"]), (6, 4, 2))
        self.assertEqual(known["training_structures_ic"]["physics"]["recovered"]["count"], 2)
        self.assertEqual(known["model"]["trajectories"]["recovered_own_constants"]["count"], 1)
        self.assertNotIn("recovered_own_constants", known["model"]["by_type"][CURVE])
        p = d["pairs"][v3.KNOWN]["model_selected"]["training_structures_ic"]
        self.assertEqual((p["recovered"]["physics"]["only_method"], p["recovered"]["by_noise"]["0.01"]["only_method"], p["recovered"]["by_noise"]["0"]["only_method"]), (2, 2, 0))
        self.assertEqual(p["law_agrees"]["physics"]["both"], 4)
        self.assertEqual(d["sr_bench"]["recovered"]["model_selected"]["count"], 2)

    def test_fields_noise_and_training_log(self):
        d = self.collect()
        known = d["results"][v3.KNOWN]
        self.assertEqual({k: known["training_structures_ic"][k]["recovered"]["count"] for k in ("physics", "trajectories", "fields")}, {"physics": 2, "trajectories": 1, "fields": 1})
        self.assertEqual({k: v["recovered"]["count"] for k, v in known["training_structures_ic"]["trajectories_by_noise"].items()}, {"0": 1, "0.01": 0})
        self.assertEqual(d["pairs"][v3.KNOWN]["model_selected"]["training_structures_ic"]["recovered"]["fields"]["only_method"], 1)
        log = d["training"]["log"]
        self.assertEqual((log["sessions"], log["evaluations"], log["best_step"], log["best_validation_loss"], log["minutes"]), (1, 2, 2, 1.0, 20.0))

    def test_lists_keep_the_registered_answers_on_fields(self):
        d = self.collect()["post_hoc"]
        r = d["results"][v3.KNOWN][v3.PRIMARY]
        self.assertEqual((r["by_type"][WELL]["recovered"]["count"], r["by_type"][HEAT]["recovered"]["count"]), (2, 1))
        self.assertEqual(d["pairs"][v3.KNOWN]["model_selected"][v3.PRIMARY]["recovered"]["physics"]["only_method"], 1)
        self.assertEqual(d["by_type_and_noise"][v3.KNOWN]["training_structures_ic"][WELL]["0.01"], {"recovered": 0, "law_agrees": 1, "n": 1})
        why = d["why_the_registered_list_fails"]
        self.assertEqual((why["records"], why["wrong_structure"], why["wrong"]["all"]["same_number_of_constants"]), (2, 1, 1))
        self.assertEqual(why["chosen_instead"], {WELL: {"q^2 + q^4 -> cos(q) + q^4": 1}})
        self.assertEqual({k: v["all"]["count"] for k, v in why["right_structure_by_criterion"].items()},
                         {"model_selected": 2, "registered": 1, "energy_fit": 0, "trajectory_fit": 2})
        self.assertEqual(why["wrong"]["all"]["median_deviance_true_minus_chosen_if_same_number"], {"energy": 1.0, "trajectory": -2.0})

    def test_distance_from_training(self):
        d = self.collect()["post_hoc"]["distance_from_training"]
        self.assertEqual(d["overlap"][v3.KNOWN], {"n": 6, "target_in_training": 0, "points_in_training": 1})
        self.assertEqual(d["nearest_training_constants"][WELL], {"n": 2, "median_distance": 0.0004, "largest_distance": 0.0004, "equal_to_3_digits": 2})
        self.assertEqual({k: v["n"] for k, v in d["pairs_by_distance"]["physics"].items()}, {"below_0.001": 2, "below_0.01": 0, "below_0.1": 2, "from_0.1": 0})
        well = d["pairs_by_distance"]["trajectories"]["below_0.001"]
        self.assertEqual((well["recovered"]["model_selected"], well["recovered"]["training_structures_ic"], well["recovered"][v3.PRIMARY]), (2, 1, 2))
        self.assertEqual((d["nearest_of_all"]["all"]["recovered"]["count"], d["nearest_of_all"]["all"]["model_selected_against"]["only_method"]), (3, 3))

    def test_disagreements_stop_the_program(self):
        def report(files):
            files["run/heldout_eval.json"]["results"][v3.KNOWN]["model"]["by_noise_level"]["0.01"]["recovered"]["count"] -= 1

        def rules(files):
            files["lists/lists.json"]["rules"] = {**files["lists/lists.json"]["rules"], v3.PRIMARY: {"kappa": 9.0, "lam": 9.0}}

        def other_rows(files):
            files["lists/lists.json"]["comparison_with_rows"]["sha256"] = "0"

        def missing(files):
            files["lists/lists_rows.jsonl"].pop()

        def checkpoint(files):
            files["run/native_parity.json"]["checkpoint"]["sha256"] = "x"

        def baseline(files):
            files["lists/lists.json"]["comparison_with_rows"]["baselines"]["constant_guess"]["different"] = ["a"]

        def audit(files):
            files["audit.json"]["rows_sha256"] = "0"

        def log(files):
            files["run/metrics.jsonl"][1]["last_metrics"]["val_loss"] = 0.1

        for change, message in ((log, "lowest validation loss"), (audit, "audit of the split"), (report, "report"), (rules, "other rules"), (other_rows, "other rows"), (missing, "not run on the records"),
                                (checkpoint, "different checkpoints"), (baseline, "differ")):
            with self.subTest(change.__name__), self.assertRaisesRegex(ValueError, message):
                self.collect(change)

    def test_an_edited_verdict_or_registration_is_refused(self):
        def edit(name, fn):
            def after(root):
                path = root / "run" / name
                data = json.loads(path.read_text())
                fn(data)
                path.write_text(json.dumps(data))
            return after

        with self.assertRaisesRegex(ValueError, "does not follow"):
            self.collect(after=edit("verdict.json", lambda d: d["gates"][3].update(met=True, count=99)))
        with self.assertRaisesRegex(ValueError, "edited"):
            self.collect(after=edit("preregistration.json", lambda d: d["gates"][3].update(threshold=0.0)))


@unittest.skipUnless(PUBLISHED.exists(), "no published file")
class PublishedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(PUBLISHED.read_text(encoding="utf-8"))

    def test_verdict_agrees_with_the_tables(self):
        gates = {g["id"]: g for g in self.data["verdict"]["gates"]}
        registered = {g["id"]: g for g in self.data["registration"]["gates"]}
        self.assertEqual({i for i, g in gates.items() if g["met"]}, set(self.data["verdict"]["met"]))
        self.assertEqual(set(self.data["verdict"]["negative_results"]), {"G4", "G7"})
        for i in ("G5", "G6", "G7"):
            g, r = gates[i], registered[i]
            p = self.data["pairs"][r["group"]][r["method"]][r["versus"]]["recovered"]["physics"]
            self.assertEqual((p["both"] + p["only_method"], p["both"] + p["only_other"], p["only_method"], p["only_other"]),
                             (g["count"], g["versus_count"], g["only_method"], g["only_versus"]))

    def test_every_pair_adds_up(self):
        seen = 0
        for source in (self.data, self.data["post_hoc"]):
            for tier, methods in source["pairs"].items():
                for a, others in methods.items():
                    for b, marks in others.items():
                        for part in marks.values():
                            for p in (part["physics"], part["trajectories"], *part["by_type"].values(), *part["by_noise"].values()):
                                self.assertEqual(p["both"] + p["only_method"] + p["only_other"] + p["neither"], p["n"])
                                self.assertAlmostEqual(p["mcnemar_p"], mcnemar(p["only_method"], p["only_other"]), delta=0.006 * p["mcnemar_p"])
                                seen += 1
                            self.assertEqual(sum(p["n"] for p in part["by_type"].values()), part["physics"]["n"])
        self.assertGreater(seen, 100)

    def test_post_hoc_lists_are_labelled_and_leave_the_verdict_alone(self):
        self.assertTrue(self.data["post_hoc"]["status"].startswith("exploratory"))
        self.assertFalse(set(v3.LISTS) & {m for t in self.data["results"].values() for m in t})
        self.assertFalse(set(v3.LISTS) & {g.get("versus") for g in self.data["registration"]["gates"]})
        self.assertLess(PUBLISHED.stat().st_size, 500_000)

    def test_caveats_of_the_ledger_lead_to_the_lists_on_the_same_records(self):
        claims = {c["id"]: c for c in json.loads((PUBLISHED.parents[1] / "claims.json").read_text(encoding="utf-8"))["claims"] if c["id"].startswith("v3.")}
        self.assertGreater(len(claims), 100)
        for ident, claim in claims.items():
            for other in re.findall(r"v3\.[a-z0-9_.]+[a-z0-9]", claim["caveat"]):
                self.assertTrue(other in claims or any(c.startswith(other + ".") for c in claims), f"{ident}: {other}")
            if re.fullmatch(r"v3\.known\.model(_\w+)?\.\w+\.recovered", ident):
                self.assertIn("v3.known.list_trajectory_prior.physics.recovered", claim["caveat"])
            if claim["path"].startswith("post_hoc."):
                self.assertRegex(claim["caveat"] + claim["statement"], "Exploratory|Validation tier|Baseline rows", ident)
        self.assertIn("vs_list_prior", claims["v3.gate.g6.count"]["caveat"])


if __name__ == "__main__":
    unittest.main()
