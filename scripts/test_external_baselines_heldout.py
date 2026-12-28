#!/usr/bin/env python3
"""Tests of scripts/external_baselines_heldout.py and of the published file.  Standard library only; the tools are not needed."""

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import external_baselines_heldout as ext  # noqa: E402
from external_baselines_heldout import KNOWN, NEW_FAMILY, NEW_STRUCTURE  # noqa: E402
from implicate_v3_heldout import LISTS  # noqa: E402
from released_models_heldout import mcnemar, rate, sha256  # noqa: E402

PUBLISHED = ext.ROOT / "benchmarks" / "results" / "external_baselines.json"
WELL, HEAT, CURVE, FUNCTION, DERIVATIVE = "phys_double_well", "phys_heat", "implicit_2d", "explicit_1d", "symbolic_diff"
TIERS = (KNOWN, NEW_STRUCTURE, NEW_FAMILY)
INTERNAL = ("model", "model_selected", "model_recombined", "true_structure_fit", "sparse_regression_ic", "training_structures_ic", "training_terms_ic")


def row(tier, method, st, i, right=True, valid=True, law=True):
    physics = st.startswith("phys_")
    return {"group": tier, "method": method, "id": f"{tier}_{st}_{i}", "sample_type": st, "noise_level": (0.0, 0.01)[i % 2] if physics else None,
            "truth": "sin((2.0 * x))", "predicted": "sin((2.0 * x))" if right else "cos(((2.0 * x) + -1.571))", "refined": "cos(((2.0 * x) + -1.571))", "valid": valid, "exact_canonical": False,
            "skeleton_match": right and valid, "recovered": None if st == CURVE else right and valid, "r2_refined": 1.0 if law and valid else "-inf",
            "r2_raw": 0.9995 if i == 0 and valid else 0.5, "coefficient_error_raw": 0.01, "coefficient_error_refined": 0.001}


def write_inputs(root, change=lambda files: None):
    """Three records per type and tier. The internal methods are right. PySINDy misses the noisy double well and gives no answer to one heat record.

    Operon misses one double well whose law it still finds, and writes one derivative with a phase.
    """
    types = (WELL, HEAT, CURVE, FUNCTION, DERIVATIVE)
    rows = [row(t, m, st, i) for t in TIERS for m in INTERNAL for st in types for i in range(3) if st != CURVE or m == "model"]
    listed = [row(t, m, WELL, i) for t in TIERS for m in LISTS for i in range(3)]
    scored = []
    for t in TIERS:
        for st, n in ((WELL, 3), (HEAT, 3), (FUNCTION, 2), (DERIVATIVE, 2)):
            for i in range(n):
                answers = []
                for m, kinds in ext.KINDS.items():
                    if st == HEAT and "fields" in kinds:
                        answers.append(row(t, m, st, i, right=i != 2, valid=i != 2))
                    elif st == WELL:
                        answers.append(row(t, m, st, i, right=i != (1 if m.startswith("pysindy") else 2), law=not m.startswith("pysindy") or i != 1))
                    elif st in (FUNCTION, DERIVATIVE) and "functions" in kinds:
                        answers.append({**row(t, m, st, i, right=st == FUNCTION or i == 0), "recovered_up_to_phase": True})
                scored.append({"group": t, "id": f"{t}_{st}_{i}", "rows": answers})
    cell = {"chosen": {"setting": "s", "kappa": 1.0, "recovered": 3}, "own_rule": {"setting": "o", "kappa": None, "recovered": 2}, "records": 4}
    protocol = json.loads(ext.PROTOCOL.read_text(encoding="utf-8"))
    protocol.update(sample_per_type={"field": None, "trajectory": None, "function": 2, "derivative": 2},
                    settings={"pysindy": {"field": cell, "trajectory": {**cell, "energy": cell["chosen"]}}, "operon": {"trajectory": cell, "function": cell, "derivative": cell}})
    table = {p: {k: {"count": n, "n": n} for k in ext.MARKS} for p, n in (("physics", 6), ("trajectories", 3), ("fields", 3))}
    published = {"results": {t: {m: table for m in INTERNAL} for t in TIERS}, "post_hoc": {"results": {t: {m: table for m in LISTS} for t in TIERS}}}
    files = {"run/heldout_rows.jsonl": rows, "lists/lists_rows.jsonl": listed, "scored.jsonl": scored, "protocol.json": protocol, "published.json": published}
    change(files)
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(r) + "\n" for r in data) if name.endswith("jsonl") else json.dumps(data))


class CollectTests(unittest.TestCase):
    def collect(self, change=lambda files: None):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_inputs(root, change)
            ext.main(["--scored", str(root / "scored.jsonl"), "--run", str(root / "run"), "--lists", str(root / "lists"), "--commit", "abc",
                      "--protocol", str(root / "protocol.json"), "--published", str(root / "published.json"), "--out", str(root / "out.json")])
            return json.loads((root / "out.json").read_text())

    def test_counts(self):
        d = self.collect()
        self.assertEqual(d["records"][KNOWN], {"trajectories": {"scored": 3, "in_the_tier": 3}, "fields": {"scored": 3, "in_the_tier": 3},
                                               "functions": {"scored": 2, "in_the_tier": 3}, "derivatives": {"scored": 2, "in_the_tier": 3}})
        known = d["results"][KNOWN]
        self.assertEqual({k: known["pysindy"][k]["recovered"]["count"] for k in ("physics", "trajectories", "fields")}, {"physics": 4, "trajectories": 2, "fields": 2})
        self.assertEqual({k: v["recovered"]["count"] for k, v in known["pysindy"]["by_noise"].items()}, {"0": 3, "0.01": 1})
        self.assertEqual({k: v["count"] for k, v in known["pysindy"]["trajectories"].items()},
                         {"exact": 0, "skeleton": 2, "recovered": 2, "recovered_own_constants": 1, "law_agrees": 2, "law_agrees_own_constants": 1})
        self.assertNotIn("physics", known["operon"])
        self.assertNotIn("physics", known["pysindy_energy"])
        self.assertEqual({k: known["operon"]["derivatives"][k]["count"] for k in ("recovered", "recovered_up_to_phase")}, {"recovered": 1, "recovered_up_to_phase": 2})
        self.assertEqual(known["model_selected"]["derivatives"]["recovered"]["n"], 2)
        self.assertEqual(d["by_type_and_noise"][KNOWN]["pysindy"][WELL]["0.01"], {"recovered": 0, "law_agrees": 0, "n": 1})
        self.assertEqual(d["constants"][KNOWN]["pysindy"]["fields"], {"right_structure": 2, "as_written": 0.01, "refitted": 0.001})

    def test_kinds_of_failure(self):
        d = self.collect()["failures"][KNOWN]
        self.assertEqual(d["pysindy"]["fields"], {"n": 3, "not_recovered": 1, "no_answer": 1, "right_structure": 0, "other_structure_law_agrees": 0, "other_structure_law_differs": 0})
        self.assertEqual(d["pysindy"]["trajectories"]["other_structure_law_differs"], 1)
        self.assertEqual(d["operon"]["trajectories"]["other_structure_law_agrees"], 1)

    def test_pairs(self):
        d = self.collect()
        p = d["pairs"][KNOWN]
        self.assertEqual(d["primary"]["pair"], {"n": 6, "both": 4, "only_method": 0, "only_other": 2, "neither": 0, "mcnemar_p": 0.5})
        self.assertEqual((d["primary"]["pysindy"]["count"], d["primary"]["model_selected"]["count"]), (4, 6))
        self.assertEqual({k: p["operon"]["pysindy"]["recovered"]["trajectories"][k] for k in ("both", "only_method", "only_other")}, {"both": 1, "only_method": 1, "only_other": 1})
        self.assertEqual(p["operon"]["list_prior"]["law_agrees"]["trajectories"]["both"], 3)
        self.assertNotIn("physics", p["operon"]["list_prior"]["recovered"])
        symbolic = p["operon_on_functions_and_derivatives"]["model_selected"]
        self.assertEqual((symbolic["recovered"]["derivatives"]["only_other"], symbolic["recovered_up_to_phase"]["derivatives"]["both"]), (1, 2))

    def test_agreement_on_twice_the_interval(self):
        def agrees(truth, refined, valid=True):
            return ext.agrees_on_twice_the_interval({"truth": truth, "refined": refined, "valid": valid})

        self.assertTrue(agrees("(1.18 / ((x)^2 + 3))", "(1.18 * abs((1 / ((-1 * (x)^2) + -3))))"))
        self.assertTrue(agrees("(sqrt(x) + ln(x))", "(ln(x) + sqrt(x))"))
        self.assertFalse(agrees("sin(x)", "(x - (0.1667 * (x ^ 3)))"))
        self.assertFalse(agrees("x", "sqrt((x)^2)"))
        self.assertFalse(agrees("x", "ln(x)"))  # outside its domain for x < 0
        self.assertFalse(agrees("x", "x", valid=False))
        self.assertTrue(ext.agrees_on_twice_the_interval({"truth": "x", "raw": "x", "valid": True}))
        d = self.collect()["post_hoc"]
        self.assertIn("after the test counts", d["status"])
        cell = d["agrees_on_twice_the_interval"][KNOWN]["operon"]
        self.assertEqual((cell["derivatives"]["all"]["count"], cell["derivatives"]["not_recovered"]["count"], cell["functions"]["not_recovered"]), (2, 1, None))

    def test_disagreements_stop_the_program(self):
        def missing(files):
            files["scored.jsonl"].pop()

        def twice(files):
            files["scored.jsonl"].append(files["scored.jsonl"][0])

        def noise(files):
            files["scored.jsonl"][0]["rows"][0]["noise_level"] = 0.03

        def published(files):
            files["published.json"]["results"][KNOWN]["model"] = {p: {k: {"count": 0, "n": 3} for k in ext.MARKS} for p in ("physics", "trajectories", "fields")}

        def primary(files):
            files["protocol.json"]["primary_comparison"]["against"] = "sparse_regression_ic"

        for change, message in ((missing, "records of the protocol"), (twice, "records of the protocol"), (noise, "differ from the stored rows"),
                                (published, "published file"), (primary, "another primary")):
            with self.subTest(change.__name__), self.assertRaisesRegex(ValueError, message):
                self.collect(change)


@unittest.skipUnless(PUBLISHED.exists(), "no published file")
class PublishedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(PUBLISHED.read_text(encoding="utf-8"))
        cls.v3 = json.loads(ext.PUBLISHED.read_text(encoding="utf-8"))
        cls.claims = {c["id"]: c for c in json.loads((ext.ROOT / "benchmarks" / "claims.json").read_text(encoding="utf-8"))["claims"] if c["file"] == PUBLISHED.name}

    def test_it_is_the_result_of_the_committed_protocol(self):
        self.assertEqual(self.data["sha256"]["protocol.json"], sha256(ext.PROTOCOL))
        self.assertEqual(self.data["sha256"]["heldout_rows.jsonl"], self.v3["sha256"]["heldout_rows.jsonl"])
        self.assertTrue(self.data["status"].startswith("exploratory"))
        self.assertLess(PUBLISHED.stat().st_size, 600_000)

    def test_the_verdict_of_the_run_is_unchanged(self):
        self.assertEqual(set(self.v3["verdict"]["met"]), {"G1", "G2", "G3", "G5", "G6"})
        self.assertEqual(set(self.v3["verdict"]["negative_results"]), {"G4", "G7"})

    def test_every_pair_adds_up_to_the_tables(self):
        seen = 0
        for tier, methods in self.data["pairs"].items():
            for a, others in methods.items():
                for b, marks in others.items():
                    for mark, part in marks.items():
                        for name, p in part.items():
                            for key, q in ({"": p} if "n" in p else p).items():
                                self.assertEqual(q["both"] + q["only_method"] + q["only_other"] + q["neither"], q["n"])
                                self.assertAlmostEqual(q["mcnemar_p"], mcnemar(q["only_method"], q["only_other"]), delta=0.006 * q["mcnemar_p"])
                                mine = self.data["results"][tier]["operon" if a.startswith("operon") else a][name]
                                mine = (mine[key] if key else mine)[mark]
                                self.assertEqual((q["both"] + q["only_method"], q["n"]), (mine["count"], mine["n"]))
                                source = next((s[tier][b] for s in (self.v3["results"], self.v3["post_hoc"]["results"]) if b in s[tier]), None)
                                if source and name in ("physics", "trajectories", "fields") and mark in source[name]:
                                    self.assertEqual((q["both"] + q["only_other"], q["n"]), (source[name][mark]["count"], source[name][mark]["n"]))
                                seen += 1
        self.assertGreater(seen, 500)

    def test_failures_and_intervals_belong_to_the_counts(self):
        for tier, methods in self.data["failures"].items():
            for method, kinds in methods.items():
                for kind, f in kinds.items():
                    cell = self.data["results"][tier][method][kind]["recovered"]
                    self.assertEqual((f["n"], f["n"] - f["not_recovered"]), (cell["n"], cell["count"]))
                    self.assertEqual(f["no_answer"] + f["right_structure"] + f["other_structure_law_agrees"] + f["other_structure_law_differs"], f["not_recovered"])
                    self.assertEqual(cell, rate([True] * cell["count"] + [False] * (cell["n"] - cell["count"])))

    def test_ledger_labels_every_entry_as_exploratory(self):
        self.assertGreater(len(self.claims), 100)
        for ident, claim in self.claims.items():
            self.assertTrue(ident.startswith("external."), ident)
            self.assertRegex(claim["caveat"], "Exploratory", ident)
            if ".vs_" in ident:
                self.assertIn("not adjusted", claim["caveat"], ident)
            for other in re.findall(r"external\.[a-z0-9_.]+[a-z0-9]", claim["caveat"]):
                self.assertIn(other, self.claims, ident)


if __name__ == "__main__":
    unittest.main()
