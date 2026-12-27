#!/usr/bin/env python3
"""Read the shards written by `cartesian-cli export-dataset` with the Python tokenizer.

    python3 scripts/check_export.py --shards DIR --summary SUMMARY.json

SUMMARY.json is the output of the exporter's --json-summary.  The counts of this check are added to it:

  python_shards_parsed, python_records_parsed   files and records read
  tokenizer_parity_checked, _valid, _rate       records whose token ids are those the Python tokenizer assigns
                                                to the same prefix tokens, and which the grammar mask accepts

The exit status is 1 if a record is missing or fails.  Standard library only.
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path
from typing import Any, Dict

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "research-ai"))

from cartesian_ai.tokenizer import CartesianMathTokenizer, GrammarState  # noqa: E402


def grammatical(tok: CartesianMathTokenizer, ids: list) -> bool:
    """The mask applies after <BOS> and the task token, as in decoding."""
    state = GrammarState()
    for i, t in enumerate(ids[2:]):
        if not tok.valid_next_token_mask(state, len(ids) - i)[t]:
            return False
        state = tok.step_grammar(state, t)
    return state.done


def check(shards: Path, tok: CartesianMathTokenizer) -> Dict[str, Any]:
    files = sorted(shards.glob("shard_*.jsonl.gz"))
    records = valid = 0
    for path in files:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            for line in fh:
                rec = json.loads(line)
                records += 1
                ids = rec["token_ids"]
                valid += ids == tok.encode_prefix(rec["prefix_tokens"], rec["task"]) and grammatical(tok, ids)
    return {
        "python_shards_parsed": len(files),
        "python_records_parsed": records,
        "tokenizer_parity_checked": records,
        "tokenizer_parity_valid": valid,
        "tokenizer_parity_rate": valid / records if records else 0.0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--shards", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    args = parser.parse_args()
    summary = json.loads(args.summary.read_text(encoding="utf-8"))
    found = check(args.shards, CartesianMathTokenizer())
    args.summary.write_text(json.dumps({**summary, **found}, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(found))
    ok = found["python_records_parsed"] == summary["num_samples"] == found["tokenizer_parity_valid"]
    return 0 if ok and found["python_shards_parsed"] == summary["num_shards"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
