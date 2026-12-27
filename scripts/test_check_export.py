"""Tests of check_export.py and physics45m_baselines.py.  Run: python3 scripts/test_check_export.py"""

import contextlib
import gzip
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_export as ce  # noqa: E402

TASK = "<TASK:DATA_REG>"


class Export(unittest.TestCase):
    def run_check(self, change=lambda rec: rec, announced=3, shards=2, drop=0):
        tok = ce.CartesianMathTokenizer()
        with tempfile.TemporaryDirectory() as tmp:
            out, summary = Path(tmp), Path(tmp) / "summary.json"
            for i in range(shards):
                with gzip.open(out / f"shard_{i:03d}.jsonl.gz", "wt", encoding="utf-8") as fh:
                    for j, prefix in enumerate((["VAR:x"], ["OP:+", "VAR:x", "VAR:x"], ["OP:sin", "VAR:x"])):
                        rec = {"task": TASK, "prefix_tokens": prefix, "token_ids": tok.encode_prefix(prefix, TASK)}
                        if i == 0 and j == 1:
                            rec = change(rec)
                        if not (i == 0 and j < drop):
                            fh.write(json.dumps(rec) + "\n")
            summary.write_text(json.dumps({"num_samples": announced * shards, "num_shards": 2}))
            argv = ["check_export.py", "--shards", str(out), "--summary", str(summary)]
            with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
                return ce.main(), json.loads(summary.read_text())

    def test_records_that_agree_pass_and_are_counted(self):
        code, summary = self.run_check()
        self.assertEqual((code, summary["num_samples"]), (0, 6))
        self.assertEqual((summary["python_shards_parsed"], summary["python_records_parsed"]), (2, 6))
        self.assertEqual((summary["tokenizer_parity_checked"], summary["tokenizer_parity_valid"], summary["tokenizer_parity_rate"]), (6, 6, 1.0))

    def test_one_wrong_token_id_fails(self):
        tok = ce.CartesianMathTokenizer()

        def wrong(rec):
            rec["token_ids"][3] = tok.tok_to_id["VAR:y"]  # grammatical, but not the exported expression
            return rec

        code, summary = self.run_check(wrong)
        self.assertEqual((code, summary["tokenizer_parity_valid"]), (1, 5))

    def test_a_record_outside_the_grammar_fails_although_its_ids_agree(self):
        tok = ce.CartesianMathTokenizer()
        for prefix in (["OP:+", "VAR:x"], ["VAR:x", "VAR:x"]):  # an operand missing, one too many
            def ungrammatical(rec, prefix=prefix):
                return {**rec, "prefix_tokens": prefix, "token_ids": tok.encode_prefix(prefix, TASK)}

            code, summary = self.run_check(ungrammatical)
            self.assertEqual((code, summary["tokenizer_parity_valid"]), (1, 5), prefix)

    def test_missing_records_or_shards_fail(self):
        self.assertEqual(self.run_check(drop=1)[0], 1)
        self.assertEqual(self.run_check(announced=4)[0], 1)
        self.assertEqual(self.run_check(shards=1)[0], 1)


@unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("torch"), "needs NumPy and PyTorch")
class Baselines(unittest.TestCase):
    def test_metrics_are_those_of_the_published_evaluation(self):
        import physics45m_baselines as pb

        self.assertEqual(pb.overlap([1, 2, 3], [1, 2, 3]), (3, 3))
        self.assertEqual(pb.overlap([1, 2, 3], [1, 9, 3, 4]), (2, 4))  # a token too many counts as an error
        self.assertEqual(pb.overlap([1, 2, 3], []), (0, 3))
        records = [{"token_ids": [1, 2, 3, 4]}, {"token_ids": [1, 2]}]
        got = pb.score(records, lambda r: [1, 2])
        # Tokens are summed over the records before dividing: (2 + 2) / (4 + 2).
        self.assertEqual(got, {"num_samples": 2, "exact_match_count": 1, "token_overlap_accuracy": 0.6667})
        self.assertEqual(sum(pb.QUOTA.values()), 66)
        self.assertEqual(sum(pb.QUOTA[k] for k in pb.PHYSICS), 48)


if __name__ == "__main__":
    unittest.main()
