#!/usr/bin/env python3
"""Tests of scripts/released_models_heldout.py and of the published file."""

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import released_models_heldout as rmh  # noqa: E402

PUBLISHED = rmh.Path(__file__).resolve().parents[1] / "benchmarks" / "results" / "released_models_heldout.json"
GROUP = "val_target_not_seen_in_training"


def row(method, i, recovered, st="explicit_1d", group=GROUP, **more):
    return {"group": group, "method": method, "id": f"{st}_{i}", "sample_type": st, "exact_canonical": False,
            "skeleton_match": recovered, "recovered": recovered, "r2_refined": 1.0 if recovered else "-inf", **more}


def counts(rows):
    out = {}
    for key in rmh.METRICS.values():
        flags = [r[key] for r in rows if r[key] is not None]
        if flags:
            out[key] = {"count": sum(flags), "n": len(flags)}
    return out


def write_inputs(root, change=lambda report, listed: None):
    """Two records per type; the network recovers both functions, the closed list one."""
    methods = {
        "model": [row("model", 0, True), row("model", 1, True), row("model", 0, None, "pde_heat"), row("model", 0, False, "harmonic_oscillator")],
        "model_selected": [row("model_selected", 0, True), row("model_selected", 1, False), row("model_selected", 0, True, "harmonic_oscillator")],
        "nearest_neighbour": [row("nearest_neighbour", 0, False), row("nearest_neighbour", 1, True), row("nearest_neighbour", 0, None, "pde_heat"),
                              row("nearest_neighbour", 0, True, "harmonic_oscillator")],
        "training_structures_ic": [row("training_structures_ic", 0, True, "harmonic_oscillator")],
    }
    summary = {m: {"overall": counts(rs), "by_sample_type": {st: counts([r for r in rs if r["sample_type"] == st])
                                                              for st in {r["sample_type"] for r in rs}}} for m, rs in methods.items()}
    bench = {"num_problems": 3, "not_run": [{"id": "z", "reason": "no time"}], "problems": [{"id": "a", "recovered": True}, {"id": "b", "recovered": False}],
             "other_methods": {"model_selected": {"recovered_ids": []}}}
    for preset in rmh.PRESETS:
        rows_path = root / f"implicate_{preset}_rows.jsonl"
        rows_path.write_text("".join(json.dumps(r) + "\n" for rs in methods.values() for r in rs))
        report = {"dry_run": False, "repository_commit": "c", "gpu": "g", "torch": "t", "finished_at_utc": "d", "minutes": 1, "native_parity": {},
                  "evaluation": {"results": {GROUP: copy.deepcopy(summary)}, "sr_bench": bench, "checkpoint": {}, "split": {}, "selection": {}, "decoding": {},
                                 "selection_rules": {}}}
        listed = {"rule": {"kappa": 2.0, "lam": 1.0, "floor": 1e-9}, "structures": [{"task": "T", "sample_type": "explicit_1d", "skeleton": "C*x", "training_records": 2}], "starts": {},
                  "comparison_with_rows": {"sha256": rmh.sha256(rows_path), "records": 4}, "seconds_per_record": {},
                  "tuning": {"records_per_type": 1, "grid": [{"type_known": t, "kappa": k, "lam": 1.0, "floor": 1e-9, "recovered": n}
                                                             for t in (True, False) for k, n in ((1.0, 2), (2.0, 3))]}, "finished_at_utc": "d",
                  "skeleton_in_training": {GROUP: {"explicit_1d": {"count": 1, "n": 2}, "pde_heat": {"count": 1, "n": 1}}},
                  "sr_bench": {"num_problems": 2, "skeleton_in_training": ["a"], **{m: {"recovered_ids": ["a", "b"]} for m in (*rmh.CLOSED, *rmh.VARIANTS)}}}
        change(report, listed)
        (root / f"implicate_{preset}.json").write_text(json.dumps(report))
        for name in (f"{preset}.json", f"{preset}_tuning.json"):
            (root / name).write_text(json.dumps(listed))
        extra = [row(m, i, i == 0, task="<TASK:DATA_REG>", skeleton_in_training=i == 0) for m in (*rmh.CLOSED, *rmh.VARIANTS) for i in range(2)]
        extra += [{**r, "method": "nearest_of_all", "task": "T", "skeleton_in_training": r["id"] != "explicit_1d_1"} for r in methods["nearest_neighbour"]]
        (root / f"{preset}_rows.jsonl").write_text("".join(json.dumps(r) + "\n" for r in extra))


class StatisticsTests(unittest.TestCase):
    def test_exact_mcnemar(self):
        for b, c, p in ((0, 0, 1.0), (1, 0, 1.0), (5, 0, 0.0625), (0, 6, 0.03125), (3, 3, 1.0), (1, 9, 22 / 1024)):
            self.assertAlmostEqual(rmh.mcnemar(b, c), p)
        self.assertAlmostEqual(rmh.mcnemar(600, 600), 1.0)  # more than 1023 discordant pairs
        self.assertLess(rmh.mcnemar(17, 1180), 1e-300)

    def test_dump_keeps_the_data(self):
        data = {"a": {"b": {"count": 1, "ci95": [0.1, 0.2]}, "c": []}, "d": [{"x": 1}, {"y": {"z": None}}], "e": {}, "f": "ü"}
        self.assertEqual(json.loads(rmh.dump(data)), data)


class CollectTests(unittest.TestCase):
    def run_main(self, change=lambda report, listed: None):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_inputs(root, change)
            out = root / "out.json"
            rmh.main(["--reports", tmp, "--closed", tmp, "--out", str(out)])
            return json.loads(out.read_text())["models"]["v0"]

    def test_counts_and_pairs(self):
        m = self.run_main()
        g = "target_not_in_training"
        self.assertEqual({k: m["results"][g]["model"]["overall"][k]["n"] for k in ("exact", "recovered")}, {"exact": 4, "recovered": 3})
        closed = m["results"][g]["closed_list"]
        self.assertEqual((closed["overall"]["recovered"]["count"], closed["overall"]["recovered"]["n"]), (2, 3))
        p = m["pairs"][g]["model"]["closed_list"]
        self.assertEqual([p["overall"][k] for k in ("n", "both", "only_method", "only_other", "neither")], [3, 1, 1, 1, 0])
        self.assertEqual(p["by_type"]["explicit_1d"]["only_method"], 1)
        self.assertEqual(m["structure_not_in_training"][g], {"ids": ["explicit_1d_1"], "recovered": {
            "model": 1, "model_selected": 0, "closed_list": 0, "closed_list_token_only": 0, "nearest_neighbour": 1}})
        self.assertEqual(m["sr_bench"]["recovered"]["closed_list"]["count"], 2)

    def test_the_same_law_under_another_skeleton_counts_in_its_own_table(self):
        a = {"x": row("model", 0, False, r2_refined=0.9995), "y": row("model", 1, False, "implicit_2d", r2_refined=None), "z": row("model", 2, True)}
        b = {"x": row("closed_list", 0, True), "y": row("closed_list", 1, True), "z": row("closed_list", 2, False, r2_refined=0.99)}
        self.assertEqual([rmh.pair(a, b, a)[k] for k in ("both", "only_method", "only_other", "neither")], [0, 1, 2, 0])
        self.assertEqual([rmh.pair(a, b, a, rmh.same_law)[k] for k in ("both", "only_method", "only_other", "neither")], [1, 1, 1, 0])

    def test_disagreement_with_the_report_is_an_error(self):
        def wrong(report, listed):
            report["evaluation"]["results"][GROUP]["model"]["overall"]["recovered"]["count"] += 1

        def dry(report, listed):
            report["dry_run"] = True

        def other(report, listed):
            listed["comparison_with_rows"]["sha256"] = "0"

        def badly_tuned(report, listed):
            listed["rule"]["kappa"] = 1.0

        for change, message in ((badly_tuned, "recovers 8 tuning records, the best of the grid 12"), (wrong, "rows 2/3"), (dry, "dry run"), (other, "other rows")):
            with self.assertRaisesRegex(ValueError, message):
                self.run_main(change)


@unittest.skipUnless(PUBLISHED.is_file(), "no published file")
class PublishedTests(unittest.TestCase):
    def test_every_pairing_agrees_with_the_rates_and_the_records_were_the_same(self):
        models = json.loads(PUBLISHED.read_text(encoding="utf-8"))["models"]
        self.assertEqual(tuple(models), rmh.PRESETS)
        for name, m in models.items():
            check = m["closed_list"]["same_records_as_the_network"]
            self.assertTrue(check["ids_equal"] and check["truths_equal"], name)
            self.assertEqual(check["baseline_rows_different"], 0, name)
            for g, methods in m["pairs"].items():
                for a, others in methods.items():
                    for b, result in others.items():
                        parts = {None: result["overall"], **result["by_type"]}
                        for st, p in parts.items():
                            rates = [m["results"][g][x]["overall"] if st is None else m["results"][g][x]["by_type"][st] for x in (a, b)]
                            self.assertEqual([r["recovered"]["count"] for r in rates], [p["both"] + p["only_method"], p["both"] + p["only_other"]])
                            self.assertEqual(p["mcnemar_p"], float(f"{rmh.mcnemar(p['only_method'], p['only_other']):.3g}"))
        self.assertLess(PUBLISHED.stat().st_size, 500_000)

    def test_scores_of_the_network_name_the_closed_list(self):
        """The caveat of every recovery count of the network leads to an entry of the list on the same records."""
        ledger = json.loads((PUBLISHED.parents[1] / "claims.json").read_text(encoding="utf-8"))["claims"]
        claims = {c["id"]: c for c in ledger if c["file"] == PUBLISHED.name}
        scores = [c for i, c in claims.items() if i.endswith(".recovered") and (".model." in i or ".model_selected." in i)]
        self.assertGreater(len(scores), 50)
        for c in scores:
            named = [w.rstrip(".") for w in c["caveat"].replace(",", " ").split() if ".closed_list." in w]
            self.assertEqual(len(named), 1, c["id"])
            self.assertEqual(claims[named[0]]["total"], c["total"], c["id"])


if __name__ == "__main__":
    unittest.main()
