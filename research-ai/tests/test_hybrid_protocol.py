"""New test records and the judgement of the hybrid method: nothing is opened early, the tests of the protocol can fail."""

import json
import random
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "research-ai"))

from cartesian_ai import physics_data  # noqa: E402
from cartesian_ai.data_factory import parse_prefix_ids, sha256_file  # noqa: E402
from cartesian_ai.identification import refit_law  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

try:
    import numpy as np
except ImportError:
    np = None  # type: ignore

if np is not None:
    from cartesian_ai import hybrid_protocol as hp
    from cartesian_ai import hybrid_records as hr
    from cartesian_ai.decode_hypotheses import input_id, read_inputs
    from cartesian_ai.splits import target_hash

TOK = CartesianMathTokenizer()


def rows(pairs, **extra):
    """Rows with the marks of methods a and b."""
    return [{"group": "known", "kind": "function", "sample_type": "explicit_1d", "marks": {"a": {"recovered_own": x}, "b": {"recovered_own": y}}, **extra}
            for x, y in pairs]


class FurtherSystemTests(unittest.TestCase):
    def test_they_are_in_no_corpus_and_solve_their_equation(self):
        self.assertFalse(set(physics_data.FURTHER_SYSTEMS) & set(physics_data.PHYSICS_SYSTEMS_V1 + physics_data.COMPOSITE_SYSTEMS))
        for system in physics_data.FURTHER_SYSTEMS:
            for i in range(4):
                rec = physics_data.generate_physics_sample(i, random.Random(f"further:{i}"), TOK, system)
                fit = refit_law(rec, parse_prefix_ids(rec["token_ids"], TOK))
                self.assertLess(max(abs(a / b - 1.0) for a, b in zip(fit.refined, fit.initial)), 0.05, system)


@unittest.skipIf(np is None, "needs NumPy")
class RecordTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from cartesian_ai.hybrid_eval import KNOWN_SYSTEMS, MATH_TYPES, draw_record
        from cartesian_ai.hybrid_state import build_state, table_of_records, write_state
        from cartesian_ai.splits import TRAIN, place_record

        cls.folder = tempfile.TemporaryDirectory()
        cls.root = Path(cls.folder.name)
        corpus = [draw_record(st, 1, i, TOK) for st in [f"phys_{s}" for s in KNOWN_SYSTEMS] + list(MATH_TYPES) for i in range(40)]
        corpus = [r for r in corpus if place_record(r, hr.SPLIT, TOK).tier == TRAIN]
        cls.table = table_of_records(corpus, TOK)
        cls.used = {target_hash(r, TOK) for r in corpus}
        cls.before = set(cls.used)
        cls.records = hr.fresh_records(cls.table, cls.used, 2, 1, TOK, seed=5)
        cls.files = hr.store(cls.records, cls.root / "records")
        write_state(build_state(cls.table, "test"), cls.root / "state.txt")

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_groups_are_new_and_withheld(self):
        from cartesian_ai.hybrid_eval import structure_of
        from cartesian_ai.scoring import record_kind

        groups = {}
        for rec in self.records:
            groups[rec["group"]] = groups.get(rec["group"], 0) + 1
            self.assertNotIn(target_hash(rec, TOK), self.before)
            self.assertEqual(structure_of(rec, TOK) in self.table[record_kind(rec)], rec["group"] == hr.KNOWN)
        self.assertEqual(groups, {hr.KNOWN: 34, hr.STRUCTURE: 6, hr.FAMILY: 3, hr.FURTHER: 2})
        self.assertEqual(len({target_hash(r, TOK) for r in self.records}), len(self.records))

    def test_inputs_tell_neither_law_nor_group(self):
        folder = self.root / "records"
        inputs = read_inputs(folder / "inputs.jsonl")
        text = (folder / "inputs.jsonl").read_text()
        for word in ("known", "withheld", "phys_", "token_ids", "noise", "duffing"):
            self.assertNotIn(word, text)
        answers = [json.loads(line) for line in (folder / "answers.jsonl").read_text().splitlines()]
        self.assertEqual([r["id"] for r in inputs], [r["id"] for r in answers])
        by_id = {input_id(r): r for r in self.records}
        self.assertTrue(all(by_id[a["id"]]["token_ids"] == a["token_ids"] for a in answers))
        self.assertEqual(self.files["inputs.jsonl"]["sha256"], sha256_file(folder / "inputs.jsonl"))
        with self.assertRaises(FileExistsError):
            hr.store(self.records, folder)

    def protocol(self, **changes):
        return {"status": "registered", "alpha": 0.05, "records": {"files": {k: v["sha256"] for k, v in self.files.items()}}, "code_sha256": {},
                "primary": {"method": "hybrid", "against": "classical", "mark": "recovered_own", "at_least_points": 2.0},
                "secondary": [{"id": "S1", "method": "hybrid", "against": "classical", "mark": "recovered", "kinds": ["function"]}],
                "criteria": [{"id": "C1", "method": "classical", "mark": "recovered_own", "groups": ["known"], "at_least": 0.5}], **changes}

    def test_answers_and_judgement(self):
        folder, classical = self.root / "records", self.root / "classical.jsonl"
        n = hp.answer(folder / "inputs.jsonl", classical, self.root / "state.txt", None, 0.5)
        self.assertEqual(n, len(self.records))
        empty = self.root / "none.jsonl"
        empty.write_text("")  # a method without answers fails every record
        path, out = self.root / "protocol.json", self.root / "result.json"
        given = {"hybrid": empty, "classical": classical}
        for bad in ({"status": "draft"}, {"code_sha256": {"README.md": "0"}}, {"records": {"files": {**self.protocol()["records"]["files"], "inputs.jsonl": "0"}}}):
            path.write_text(json.dumps(self.protocol(**bad)))
            with self.assertRaises(ValueError):
                hp.judge(path, folder, given, out)
            self.assertFalse(out.exists())
        path.write_text(json.dumps(self.protocol()))
        with self.assertRaises(ValueError):
            hp.judge(path, folder, {"classical": classical}, out)
        result = hp.judge(path, folder, given, out)
        self.assertEqual(result["primary"]["hybrid"], 0)
        self.assertFalse(result["primary"]["met"])
        self.assertGreater(result["criteria"]["C1"]["count"], 25)
        self.assertTrue(result["criteria"]["C1"]["met"])
        with self.assertRaisesRegex(ValueError, "once"):
            hp.judge(path, folder, given, out)

    def test_laws_survive_the_file(self):
        for rec in self.records:
            law = parse_prefix_ids(rec["token_ids"], TOK)
            again = hp.from_list(json.loads(json.dumps(hp.to_list(law))))
            self.assertEqual(again.to_prefix(), law.to_prefix())
            self.assertEqual(hp.score_answer(rec, [hp.to_list(law)], TOK)["recovered_own"], True)


@unittest.skipIf(np is None, "needs NumPy")
class VerdictTests(unittest.TestCase):
    PROTOCOL = {"alpha": 0.05, "primary": {"method": "a", "against": "b", "mark": "recovered_own", "at_least_points": 2.0}, "secondary": [], "criteria": []}

    def primary(self, only_a, only_b, both):
        return hp.verdict(rows([(True, False)] * only_a + [(False, True)] * only_b + [(True, True)] * both), self.PROTOCOL)["primary"]

    def test_primary_needs_significance_and_size(self):
        self.assertTrue(self.primary(30, 2, 968)["met"])
        self.assertFalse(self.primary(12, 0, 988)["met"])  # significant, but 1.2 points
        self.assertFalse(self.primary(5, 0, 95)["met"])  # 5 points, p = 0.0625
        self.assertFalse(self.primary(2, 30, 968)["met"])
        self.assertEqual(self.primary(0, 0, 10)["p"], 1.0)

    def test_holm(self):
        adjusted = hp.holm({"x": 0.01, "y": 0.04, "z": 0.03})
        self.assertAlmostEqual(adjusted["x"], 0.03)
        self.assertAlmostEqual(adjusted["z"], 0.06)
        self.assertAlmostEqual(adjusted["y"], 0.06)

    def test_criteria_count_the_selected_records(self):
        data = rows([(True, True)] * 9 + [(False, True)]) + rows([(False, True)] * 5, kind="curve")
        protocol = {**self.PROTOCOL, "criteria": [{"id": "f", "method": "a", "mark": "recovered_own", "kinds": ["function"], "at_least": 0.9},
                                                  {"id": "c", "method": "a", "mark": "recovered_own", "kinds": ["curve"], "at_least": 0.1},
                                                  {"id": "none", "method": "a", "mark": "recovered_own", "kinds": ["field"], "at_least": 0.0}]}
        found = hp.verdict(data, protocol)["criteria"]
        self.assertEqual({k: (v["count"], v["n"], v["met"]) for k, v in found.items()}, {"f": (9, 10, True), "c": (0, 5, False), "none": (0, 0, False)})


@unittest.skipIf(np is None, "needs NumPy")
class DraftTests(unittest.TestCase):
    """The draft in the repository: refused by the program, consistent with the manifest, and usable once it is registered."""

    def setUp(self):
        self.path = REPO / "benchmarks" / "hybrid" / "protocol_draft.json"
        self.draft = json.loads(self.path.read_text())
        self.manifest = json.loads((REPO / "benchmarks" / "hybrid" / "fresh_records.json").read_text())

    def test_a_draft_opens_nothing(self):
        self.assertEqual(self.draft["status"], "draft")
        with self.assertRaisesRegex(ValueError, "draft"):
            hp.judge(self.path, Path("no such folder"), {}, Path("no such file"))

    def test_records_are_those_of_the_manifest(self):
        self.assertEqual(self.draft["records"]["files"], {k: v["sha256"] for k, v in self.manifest["files"].items()})
        self.assertEqual(self.draft["records"]["number"], sum(sum(g.values()) for g in self.manifest["groups"].values()))

    def test_every_comparison_selects_records_and_can_fail(self):
        kinds = {"explicit_1d": "function", "symbolic_diff": "derivative", "implicit_2d": "curve"}
        trajectories = {"phys_" + s for s in physics_data.TRAJECTORY_SYSTEMS} | {"phys_composite_potential", "phys_tilted_pendulum"}
        methods = set(self.draft["methods"])
        for right in (True, False):
            data = [{"group": g, "sample_type": st, "kind": kinds.get(st) or ("trajectory" if st in trajectories else "field"),
                     "marks": {m: dict.fromkeys(hp.MARKS, right) for m in methods}} for g, types in self.manifest["groups"].items() for st, n in types.items() for _ in range(n)]
            found = hp.verdict(data, self.draft)
            self.assertFalse(found["primary"]["met"])  # equal methods show nothing
            self.assertTrue(all(c["n"] >= 100 and c["met"] is right for c in found["criteria"].values()))
            self.assertTrue(all(c["n"] >= 100 and not c["difference_shown"] for c in found["secondary"].values()))
        self.assertLessEqual({m for s in self.draft["secondary"] for m in (s["method"], s["against"])}, methods)


if __name__ == "__main__":
    unittest.main()
