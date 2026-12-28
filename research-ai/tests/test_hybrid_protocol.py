"""New test records and the judgement of the hybrid method: nothing is opened early, the tests of the protocol can fail."""

import ast
import json
import random
import shutil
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
    from cartesian_ai.decode_hypotheses import FORMAT, REGISTERED_SHA256, input_id, read_inputs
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
        cls.corpus, cls.table = corpus, table_of_records(corpus, TOK)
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
        self.assertEqual([p.name for p in (folder / "inputs").iterdir()], ["inputs.jsonl"])  # this folder can be sent as it is
        inputs = read_inputs(folder / hp.INPUTS)
        text = (folder / hp.INPUTS).read_text()
        for word in ("known", "withheld", "phys_", "token_ids", "noise", "duffing"):
            self.assertNotIn(word, text)
        answers = [json.loads(line) for line in (folder / hp.ANSWERS).read_text().splitlines()]
        self.assertEqual([r["id"] for r in inputs], [r["id"] for r in answers])
        by_id = {input_id(r): r for r in self.records}
        self.assertTrue(all(by_id[a["id"]]["token_ids"] == a["token_ids"] for a in answers))
        self.assertEqual(self.files[hp.INPUTS]["sha256"], sha256_file(folder / hp.INPUTS))
        with self.assertRaises(FileExistsError):
            hr.store(self.records, folder)

    def draft(self, **changes):
        return {"status": "draft", "alpha": 0.05, "records": {"files": {k: v["sha256"] for k, v in self.files.items()}},
                "primary": {"method": "hybrid", "against": "classical", "mark": "recovered_own"},
                "secondary": [{"id": "S1", "method": "hybrid", "against": "classical", "mark": "recovered", "kinds": ["function"]}],
                "criteria": [{"id": "C1", "method": "classical", "mark": "recovered_own", "groups": ["known"], "at_least": 0.5}], **changes}

    def hypotheses(self, name, laws=True, **changes):
        """A file as decode_hypotheses.py writes it, whose proposer knows the laws."""
        path, inputs = self.root / name, self.root / "records" / hp.INPUTS
        header = {"format": FORMAT, "checkpoint_sha256": REGISTERED_SHA256, "inputs_sha256": sha256_file(inputs), "inputs": len(self.records), "beam_size": 5,
                  "max_seq_len": 192, "precision": "float32", **changes}
        lines = [{"id": input_id(r), "hypotheses": [{"log_prob": -0.1, "token_ids": r["token_ids"]}] if laws else []} for r in self.records]
        path.write_text("".join(json.dumps(v) + "\n" for v in [header, *lines]))
        return path

    def registered(self, name, **changes):
        draft, path = self.root / "draft.json", self.root / name
        draft.write_text(json.dumps(self.draft(**changes)))
        path.unlink(missing_ok=True)
        hp.register(draft, self.root / "state.txt", 0.5, path)
        return path

    def test_answers_and_judgement(self):
        inputs, state = self.root / "records" / hp.INPUTS, self.root / "state.txt"
        given = {m: self.root / f"{m}.jsonl" for m in ("classical", "hybrid")}
        self.assertEqual(hp.answer("classical", inputs, given["classical"], state), len(self.records))
        hp.answer("hybrid", inputs, given["hybrid"], state, self.hypotheses("h.jsonl"), 0.5)
        self.assertEqual(hp.read_answers(given["hybrid"])[0]["checkpoint_sha256"], REGISTERED_SHA256)
        folder, out = self.root / "judged", self.root / "result.json"
        shutil.copytree(self.root / "records", folder)
        mark = folder / "sealed" / "judged.json"
        good = json.loads(self.registered("protocol.json").read_text())

        def refused(protocol, message, answers=given):
            path = self.root / "bad.json"
            path.write_text(json.dumps(protocol))
            with self.assertRaisesRegex(ValueError, message):
                hp.judge(path, folder, answers, out)
            self.assertFalse(out.exists() or mark.exists() or path.with_suffix(".judged.json").exists())

        bound = good["bound"]
        refused({**good, "status": "draft"}, "draft")
        refused({**good, "open_before_registration": ["something"]}, "open points")
        refused({k: v for k, v in good.items() if k != "bound"}, "checksums")
        refused({**good, "bound": {**bound, "code_sha256": {}}}, "checksums")
        refused({**good, "bound": {**bound, "code_sha256": {**bound["code_sha256"], hp.CODE[0]: "0"}}}, "changed since")
        refused({**good, "bound": {**bound, "checkpoint_sha256": "0"}}, "weights of the network")
        refused({**good, "bound": {**bound, "state_sha256": "0"}}, "state_sha256")
        refused({**good, "bound": {**bound, "weight": 0.1}}, "weight")
        refused({**good, "records": {"files": {**good["records"]["files"], hp.ANSWERS: "0"}}}, "not the file")
        refused(good, "exactly", {"classical": given["classical"]})
        refused(good, "method", {"classical": given["classical"], "hybrid": given["classical"]})
        plain = self.root / "plain.jsonl"
        plain.write_text("".join(given["hybrid"].read_text().splitlines(True)[1:]))
        refused(good, "was not written by", {**given, "hybrid": plain})

        path = self.root / "protocol.json"
        result = hp.judge(path, folder, given, out)
        self.assertGreater(result["criteria"]["C1"]["count"], 25)
        self.assertTrue(result["criteria"]["C1"]["met"])
        self.assertGreater(result["primary"]["hybrid"], result["primary"]["classical"] - 3)
        self.assertTrue(json.loads(mark.read_text())["finished"])
        # once: neither another name of the result, nor other answers, nor another protocol or a copy of the records opens them again
        fewer = self.root / "fewer.jsonl"
        fewer.write_text("".join(given["hybrid"].read_text().splitlines(True)[:-1]))
        elsewhere = self.root / "copy"
        shutil.copytree(self.root / "records", elsewhere)
        other = self.registered("other.json", alpha=0.01)
        for protocol, where, answers in ((path, folder, given), (path, folder, {**given, "hybrid": fewer}), (path, elsewhere, given), (other, folder, given)):
            with self.assertRaisesRegex(ValueError, "once"):
                hp.judge(protocol, where, answers, self.root / "second.json")
        self.assertFalse((self.root / "second.json").exists())

    def test_an_interrupted_judgement_can_be_finished_but_not_changed(self):
        places = [self.root / "a.json", self.root / "b.json"]
        hp.leave_marks(places, {"protocol_sha256": "1", "answers_sha256": {"m": "2"}})
        hp.leave_marks(places, {"protocol_sha256": "1", "answers_sha256": {"m": "2"}})
        with self.assertRaisesRegex(ValueError, "once"):
            hp.leave_marks(places, {"protocol_sha256": "1", "answers_sha256": {"m": "3"}})

    def test_hypotheses_of_other_runs_are_refused(self):
        inputs, state, out = self.root / "records" / hp.INPUTS, self.root / "state.txt", self.root / "refused.jsonl"
        for change in ({"checkpoint_sha256": "0"}, {"beam_size": 3}, {"precision": "float16"}, {"inputs_sha256": "0"}):
            for args in (("hybrid", inputs, out, state, self.hypotheses("wrong.jsonl", **change), 0.5), ("network", inputs, out, None, self.hypotheses("wrong.jsonl", **change))):
                with self.assertRaises(ValueError):
                    hp.answer(*args)
        for args in (("classical", inputs, out, state, self.hypotheses("h2.jsonl")), ("hybrid", inputs, out, state), ("network", inputs, out, state), ("lists", inputs, out)):
            with self.assertRaisesRegex(ValueError, "needs"):
                hp.answer(*args)
        self.assertFalse(out.exists())
        from cartesian_ai.hybrid_eval import load_proposals

        with self.assertRaisesRegex(ValueError, "checkpoint"):
            load_proposals(self.hypotheses("wrong.jsonl", checkpoint_sha256="0"), self.records, TOK)
        self.assertEqual(len(load_proposals(self.hypotheses("wrong.jsonl", checkpoint_sha256="0"), self.records, TOK, True)), len({r["id"] for r in self.records}))

    def test_open_points_and_weights_stop_the_registration(self):
        draft = self.root / "open.json"
        for changes, weight in (({"open_before_registration": ["W"]}, 0.5), ({}, 1.0)):
            draft.write_text(json.dumps(self.draft(**changes)))
            with self.assertRaises(ValueError):
                hp.register(draft, self.root / "state.txt", weight, self.root / "never.json")

    def test_earlier_lists_answer_inputs(self):
        """The toy corpus stands in for the corpora; on known structures the lists find most laws."""
        from cartesian_ai.closed_list import ClosedList
        from cartesian_ai.reranking import TrainingStructures

        structures = TrainingStructures(TOK)
        for rec in self.corpus:
            structures.add(rec)
        out, inputs = self.root / "lists.jsonl", self.root / "records" / hp.INPUTS
        hp.answer("lists", inputs, out, lists=(structures, ClosedList(self.corpus, TOK)))
        laws = hp.read_answers(out)[1]
        known = [r for r in self.records if r["group"] == hr.KNOWN]
        right = sum(hp.score_answer(r, laws[input_id(r)], TOK)["recovered"] for r in known)
        self.assertGreaterEqual(right, 0.8 * len(known))

    def test_external_tools_get_only_what_they_can_answer(self):
        from cartesian_ai import external_baselines as eb

        hp._CONTEXT = {"method": "operon", "settings": eb.load_protocol(REPO / "benchmarks" / "external_tools" / "protocol.json")["settings"]["operon"]}
        row = next(r for r in read_inputs(self.root / "records" / hp.INPUTS) if r["task"] == "<TASK:PDE_DISCOVER>")
        self.assertEqual(hp._by_tool(hp.with_type(row)), {"laws": []})

    def test_the_code_of_the_result_is_bound(self):
        """Every module that hybrid_protocol.py imports, directly or through another, is in CODE or in the list below."""
        folder = REPO / "research-ai" / "cartesian_ai"
        unbound = {"checkpoint_io", "drive_vault", "hybrid_state", "model_spec", "physics_data", "train", "closed_list_data", "__init__"}  # training and files
        found, todo = set(), ["hybrid_protocol"]
        while todo:
            name = todo.pop()
            if name in found or name in unbound:
                continue
            found.add(name)
            for node in ast.walk(ast.parse((folder / f"{name}.py").read_text(encoding="utf-8"))):
                if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("cartesian_ai"):
                    todo += [node.module.split(".")[1]] if "." in node.module else [a.name for a in node.names]
        self.assertLessEqual({f"research-ai/cartesian_ai/{n}.py" for n in found}, set(hp.CODE))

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

    def test_without_a_size_the_direction_still_counts(self):
        protocol = {**self.PROTOCOL, "primary": {"method": "a", "against": "b", "mark": "recovered_own"}}
        for only_a, only_b, met in ((6, 0, True), (5, 0, False), (0, 6, False), (12, 3, True)):
            data = rows([(True, False)] * only_a + [(False, True)] * only_b + [(True, True)] * 2000)
            self.assertEqual(hp.verdict(data, protocol)["primary"]["met"], met)

    def test_types_can_be_left_out(self):
        data = rows([(True, True)] * 3) + rows([(True, True)] * 2, sample_type="phys_x")
        found = hp.verdict(data, {**self.PROTOCOL, "external": [{"id": "E", "method": "a", "against": "b", "mark": "recovered_own", "without_types": ["phys_x"]}]})
        self.assertEqual(found["external"]["E"]["n"], 3)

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
        with self.assertRaisesRegex(ValueError, "open points"):
            hp.register(self.path, Path("no such state"), 0.5, Path("no such file"))

    def test_records_are_those_of_the_manifest(self):
        self.assertEqual(self.draft["records"]["files"], {k: v["sha256"] for k, v in self.manifest["files"].items()})
        self.assertEqual(self.draft["records"]["number"], sum(sum(g.values()) for g in self.manifest["groups"].values()))

    def test_the_estimate_of_the_headroom_is_that_of_the_validation_counts(self):
        counts = json.loads((REPO / "benchmarks" / "results" / "hybrid_validation.json").read_text())["results"]["known"]
        new = self.manifest["groups"]["known"]
        misses = sum((counts[t]["n"] - counts[t]["recovered_own"]) / counts[t]["n"] * n for t, n in new.items())
        headroom = self.draft["headroom"]
        self.assertAlmostEqual(misses, headroom["expected_misses_of_classical_on_known"], delta=0.5)
        self.assertEqual(sum(new.values()), headroom["of"])
        self.assertAlmostEqual(100.0 * misses / headroom["of"], headroom["largest_possible_gain_in_points"], delta=0.05)
        needed = headroom["needed_for_p_below_0.05"]
        for lost, gained in zip(needed["laws_lost_to_the_proposals"], needed["laws_gained_at_least"]):
            self.assertLess(hp.mcnemar_p(gained, lost), 0.05)
            self.assertGreaterEqual(hp.mcnemar_p(gained - 1, lost), 0.05)
        self.assertLess(needed["laws_gained_at_least"][0], misses)  # the comparison can go either way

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
            self.assertTrue(all(c["n"] >= 100 for c in found["external"].values()))
        self.assertEqual(hp.needed_methods(self.draft), methods)
        self.assertLessEqual(methods, set(hp.METHODS))


if __name__ == "__main__":
    unittest.main()
