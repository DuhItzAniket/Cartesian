"""How far are the held-out records of a run from its training records? Exploratory; changes no registered gate.

    split_audit.py --vault-root VAULT --split heldout_eval.json --rows heldout_rows.jsonl --out audit.json

The hash split separates records by their canonical target. It does not keep constants apart: a held-out 1.234 may have
a training neighbour 1.235. For every scored record this program writes

  target_in_training   the canonical target, compared as text and not as hash, occurs in training
  points_in_training   a training record, of any task, has the same points
  distance             test_unseen_constants only: the largest relative difference of the constants to those of a training
                       record with the same skeleton, for the training record where it is smallest; 0 without constants
  digits               the same: number of significant digits, at most 5, to which all constants equal those of one training record
  nearest_of_all       recovered by the answer of the nearest training record, `evaluate.NearestNeighbour` over the whole
                       training part instead of a sample of 20,000 records (the registered baseline nearest_neighbour)

The corpora are regenerated; `trajectory_list.read_corpus` stops if they are not those of the run. Needs NumPy, no checkpoint.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing
import sys
from pathlib import Path
from typing import Any, Dict, Iterator, List, NamedTuple, Optional, Sequence, Set, Tuple

try:
    import numpy as np
except ImportError:
    np = None  # type: ignore

_RESEARCH_AI_ROOT = Path(__file__).resolve().parent.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai.canonical import record_canonical_form  # noqa: E402
from cartesian_ai.data_factory import iter_dataset_records, sha256_file  # noqa: E402
from cartesian_ai.splits import TEST_CONSTANTS, TRAIN, SplitConfig, place_record  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

DIGITS = (5, 4, 3, 2, 1)


class Seen(NamedTuple):
    """What the comparison needs of a record."""

    ident: str
    key: str
    skeleton: str
    constants: Tuple[float, ...]
    points: bytes


def describe(rec: Dict[str, Any], tok: CartesianMathTokenizer) -> Seen:
    form = record_canonical_form(rec, tok)
    return Seen(rec["id"], form.key, form.skeleton, form.constants, hashlib.sha256(json.dumps(rec["points"]).encode("utf-8")).digest()[:16])


def rounded(constants: Sequence[float], digits: int) -> Tuple[float, ...]:
    return tuple(float(f"{c:.{digits - 1}e}") for c in constants)


class Training:
    """Targets, points and constants of the training part."""

    def __init__(self, records: Sequence[Seen]) -> None:
        self.keys: Set[str] = {r.key for r in records}
        self.points: Set[bytes] = {r.points for r in records}
        by_skeleton: Dict[str, Set[Tuple[float, ...]]] = {}
        for r in records:
            by_skeleton.setdefault(r.skeleton, set()).add(r.constants)
        self.constants = {s: np.array(sorted(c)) for s, c in by_skeleton.items()}
        self.rounded = {(s, d): {rounded(c, d) for c in cs} for s, cs in by_skeleton.items() for d in DIGITS}

    def compare(self, rec: Seen, distance: bool) -> Dict[str, Any]:
        out: Dict[str, Any] = {"target_in_training": rec.key in self.keys, "points_in_training": rec.points in self.points}
        if distance:
            mine = np.array(rec.constants)
            out["distance"] = float((np.abs(self.constants[rec.skeleton] - mine) / np.abs(mine)).max(1).min()) if len(mine) else 0.0
            out["digits"] = next((d for d in DIGITS if rounded(rec.constants, d) in self.rounded[(rec.skeleton, d)]), 0)
        return out


def _scan(job: Tuple[Path, Dict[str, Any], Set[str]]) -> Tuple[List[Seen], List[Tuple[str, Seen]]]:
    import gzip

    path, config, scored = job
    cfg, tok = SplitConfig.from_dict(config), CartesianMathTokenizer()
    trained, held = [], []
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            rec = json.loads(line)
            tier = place_record(rec, cfg, tok).tier
            if tier == TRAIN:
                trained.append(describe(rec, tok))
            elif rec["id"] in scored:
                held.append((tier, describe(rec, tok)))
    return trained, held


def training_part(dirs: Sequence[Path], config: Dict[str, Any]) -> Iterator[Dict[str, Any]]:
    cfg, tok = SplitConfig.from_dict(config), CartesianMathTokenizer()
    return (rec for d in dirs for rec in iter_dataset_records(d) if place_record(rec, cfg, tok).tier == TRAIN)


_STATE: Tuple[Any, ...] = ()


def _nearest(index: int) -> Tuple[str, bool]:
    from cartesian_ai.scoring import score_prediction

    records, nearest, tok = _STATE
    rec = records[index]
    return rec["id"], bool(score_prediction(rec, nearest(rec) or [], tok)["recovered"])


def audit(vault_root: Optional[str], split: Dict[str, Any], rows: Path, workers: int, per_type: int) -> Dict[str, Any]:
    from cartesian_ai.closed_list import nearest_of_all
    from cartesian_ai.evaluate import select_hash_split
    from cartesian_ai.trajectory_list import read_corpus

    global _STATE
    tok = CartesianMathTokenizer()
    corpus = read_corpus(vault_root, split, workers)
    scored = {(r["group"], r["id"]) for r in map(json.loads, rows.read_text(encoding="utf-8").splitlines())}
    shards = [d / s["filename"] for d in corpus.dirs for s in json.loads((d / "manifest.json").read_text(encoding="utf-8"))["shards"]]
    trained: List[Seen] = []
    held: List[Tuple[str, Seen]] = []
    ids = {i for _, i in scored}
    with multiprocessing.get_context("fork").Pool(workers) as pool:
        for a, b in pool.imap(_scan, [(s, split["config"], ids) for s in shards]):
            trained += a
            held += b
    if {(tier, r.ident) for tier, r in held} != scored or len(held) != len(scored):
        raise RuntimeError("the regenerated corpus does not hold the scored records")
    training = Training(trained)
    out = {r.ident: {"group": tier, **training.compare(r, tier == TEST_CONSTANTS)} for tier, r in held}
    del trained, training
    groups, _, _ = select_hash_split(corpus.dirs, corpus.split, per_type, 1, tok)
    records = [r for g in groups.values() for r in g]
    if {r["id"] for r in records} != ids:
        raise RuntimeError("the records are not those of the rows")
    _STATE = (records, nearest_of_all(training_part(corpus.dirs, split["config"])), tok)
    # Two processes at most: each holds a table of the features of all training records of a task.
    with multiprocessing.get_context("fork").Pool(min(workers, 2)) as pool:
        for ident, right in pool.imap(_nearest, range(len(records)), chunksize=20):
            out[ident]["nearest_of_all"] = right
    return {"report": "distance of the scored records from the training part", "corpus": corpus.check, "rows_sha256": sha256_file(rows),
            "records": dict(sorted(out.items()))}


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Compare the scored held-out records with the training records.")
    p.add_argument("--vault-root", default=None, help="Holds the regenerated datasets.")
    p.add_argument("--split", type=Path, required=True, help="heldout_eval.json of the run.")
    p.add_argument("--rows", type=Path, required=True, help="Rows of evaluate.py.")
    p.add_argument("--per-type", type=int, default=200)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    if np is None:
        raise RuntimeError("split_audit.py needs NumPy")
    report = audit(args.vault_root, json.loads(args.split.read_text(encoding="utf-8"))["split"], args.rows, args.workers, args.per_type)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    known = [r for r in report["records"].values() if "distance" in r]
    print(f"{len(report['records'])} records; target in training {sum(r['target_in_training'] for r in report['records'].values())}, points in training "
          f"{sum(r['points_in_training'] for r in report['records'].values())}; median distance {np.median([r['distance'] for r in known]):.4g}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
