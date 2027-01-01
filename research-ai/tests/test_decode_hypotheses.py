"""The network's part of the hybrid method: export without answers, decoding, continuation of an interrupted run."""

import json
import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartesian_ai import decode_hypotheses as dh  # noqa: E402
from cartesian_ai.data_factory import generate_explicit_1d_sample  # noqa: E402
from cartesian_ai.physics_data import generate_physics_sample  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

try:
    import numpy  # noqa: F401
    import torch
except ImportError:
    torch = None

TOK = CartesianMathTokenizer()


def records():
    out = [generate_physics_sample(i, random.Random(f"decode:{s}"), TOK, s, 0.01) for i, s in enumerate(("heat", "duffing", "wave", "pendulum"))]
    return out + [generate_explicit_1d_sample(9, random.Random(9), TOK, disambiguate_tasks=True)]


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "inputs.jsonl"

    def test_export_holds_the_input_only(self):
        recs = records()
        self.assertEqual(dh.export_inputs(recs, self.path), 5)
        text = self.path.read_text()
        for word in ("heat", "duffing", "phys_", "noise", "token_ids", "expression", "family"):
            self.assertNotIn(word, text)
        rows = dh.read_inputs(self.path)
        self.assertEqual([r["id"] for r in rows], sorted(dh.input_id(r) for r in recs))
        by_id = {dh.input_id(r): r for r in recs}
        for row in rows:
            for key in ("points", "raster_u8_b64", "raster_shape", "task"):
                self.assertEqual(row[key], by_id[row["id"]][key])

    def test_files_with_answers_or_changes_are_refused(self):
        rec = records()[0]
        self.path.write_text(json.dumps(rec) + "\n")
        with self.assertRaisesRegex(ValueError, "answers"):
            dh.read_inputs(self.path)
        row = {"id": dh.input_id(rec), **{k: rec[k] for k in dh.INPUT_KEYS if k != "id"}}
        self.path.write_text(json.dumps({**row, "token_ids": rec["token_ids"]}) + "\n")
        with self.assertRaisesRegex(ValueError, "answers"):
            dh.read_inputs(self.path)
        row["points"][0][2] += 0.1
        self.path.write_text(json.dumps(row) + "\n")
        with self.assertRaisesRegex(ValueError, "identifier"):
            dh.read_inputs(self.path)
        self.path.write_text("")
        with self.assertRaises(ValueError):
            dh.read_inputs(self.path)


@unittest.skipIf(torch is None, "needs PyTorch and NumPy")
class DecodeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from cartesian_ai.model_spec import CartesiaNetV0
        from cartesian_ai.train import build_model_config

        cls.folder = tempfile.TemporaryDirectory()
        cls.root = Path(cls.folder.name)
        config = {"model": {"d_model": 32, "n_heads": 2, "enc_layers": 1, "dec_layers": 1, "d_ff": 64, "dropout": 0.0, "max_seq_len": 48,
                            "num_numeric_dims": 3}, "data": {"raster_resolution": 64}}
        torch.manual_seed(5)
        model = CartesiaNetV0(build_model_config(config, TOK))
        torch.save({"config": config, "model_state_dict": model.state_dict()}, cls.root / "best.pt")
        cls.records = records()
        dh.export_inputs(cls.records, cls.root / "inputs.jsonl")

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def run_decode(self, name, **kwargs):
        return dh.decode(self.root / "inputs.jsonl", self.root / "best.pt", self.root / name, "cpu", other_weights=True, **kwargs)

    def test_same_hypotheses_as_the_evaluation(self):
        from cartesian_ai.evaluate import ModelPredictor, load_model

        self.assertTrue(self.run_decode("a.jsonl")["complete"])
        header, found = dh.read_hypotheses(self.root / "a.jsonl")
        self.assertEqual((header["beam_size"], header["precision"], header["inputs"]), (5, "float32", 5))
        model, cfg, _ = load_model(self.root / "best.pt", torch.device("cpu"))
        predictor = ModelPredictor(model, cfg, TOK, torch.device("cpu"), 5)
        for rec in self.records:
            self.assertEqual(found[dh.input_id(rec)], [(p, list(ids)) for p, ids in predictor.structure_hypotheses(rec, 5)])

    def test_interrupted_run_continues_with_the_same_file(self):
        self.run_decode("whole.jsonl")
        self.assertFalse(self.run_decode("parts.jsonl", limit=2)["complete"])
        path = self.root / "parts.jsonl"
        with path.open("a") as f:
            f.write('{"id": "not finis')
        self.assertEqual(len(dh.read_hypotheses(path)[1]), 2)
        self.assertEqual(self.run_decode("parts.jsonl")["decoded"], 3)
        self.assertEqual(path.read_bytes(), (self.root / "whole.jsonl").read_bytes())
        self.assertEqual(self.run_decode("parts.jsonl")["decoded"], 0)

    def test_another_run_is_not_continued(self):
        self.run_decode("b.jsonl", limit=1)
        before = (self.root / "b.jsonl").read_bytes()
        with self.assertRaisesRegex(ValueError, "beam_size"):
            self.run_decode("b.jsonl", beam_size=3)
        self.assertEqual((self.root / "b.jsonl").read_bytes(), before)
        (self.root / "foreign.jsonl").write_text('{"a": 1}\n')
        with self.assertRaises(ValueError):
            self.run_decode("foreign.jsonl")

    def test_other_weights_need_a_word(self):
        with self.assertRaisesRegex(ValueError, "registered"):
            dh.decode(self.root / "inputs.jsonl", self.root / "best.pt", self.root / "c.jsonl", "cpu")
        self.assertFalse((self.root / "c.jsonl").exists())
        self.assertEqual(dh.main(["decode", "--inputs", str(self.root / "inputs.jsonl"), "--checkpoint", str(self.root / "best.pt"),
                                  "--out", str(self.root / "c.jsonl"), "--device", "cpu"]), 2)


if __name__ == "__main__":
    unittest.main()
