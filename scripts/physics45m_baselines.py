#!/usr/bin/env python3
"""Model-free baselines on the 66 records of the published physics-45m beam evaluation.

    python3 scripts/physics45m_baselines.py --vault-root DIR --out benchmarks/results/l4_physics_45m_baselines.json

benchmarks/results/l4_physics_45m_eval_report.json reports a token overlap of 86.9 % and an exact-match rate
per system.  Neither says how much of that a predictor without a network obtains, so this program scores such
predictors on the same records with the same two metrics (copied from notebook 06):

  constant_guess_per_task    one fixed answer per task token: the most frequent training skeleton with typical
                             constants (evaluate.ConstantGuess)
  constant_guess_per_system  the same, but chosen per physical system, as if the system were known
  nearest_neighbour          the target of the closest training record

It also counts how many of the 66 records belong to the training part of the recorded split and how many
have a target that occurs there.  The corpus is regenerated from the published seeds (200,000 records, about
half an hour on one core) unless the vault already has it, and is accepted only if all published ground truths are
found in it.  Needs NumPy and PyTorch (imported by the evaluation module), but no GPU and no trained weights.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "research-ai"))

from cartesian_ai import evaluate as ev  # noqa: E402
from cartesian_ai.data_factory import iter_dataset_records  # noqa: E402
from cartesian_ai.drive_vault import CartesianVault  # noqa: E402
from cartesian_ai.splits import target_hash  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402
from cartesian_ai.train import legacy_split_indices  # noqa: E402

PUBLISHED = REPO_ROOT / "benchmarks" / "results" / "l4_physics_45m_eval_report.json"
#: Notebook 06: every 29th record of shards 39 and 15 (5,000 records each) until each system has its quota.
QUOTA = {
    "pde_heat": 8, "pde_wave": 8, "pde_burgers": 8,
    "nonlinear_pendulum": 8, "harmonic_oscillator": 8, "anharmonic_oscillator": 8,
    "explicit_1d": 6, "implicit_2d": 6, "symbolic_diff": 6,
}
PHYSICS = [k for k, n in QUOTA.items() if n == 8]
SHARDS, SHARD_SIZE, STRIDE = (39, 15), 5000, 29


def overlap(gold: Sequence[int], pred: Sequence[int]) -> tuple[int, int]:
    """Equal tokens at equal positions, and the length of the longer sequence."""
    return sum(a == b for a, b in zip(gold, pred)), max(len(gold), len(pred))


def score(records: Sequence[Dict[str, Any]], predict: Callable[[Dict[str, Any]], Sequence[int]]) -> Dict[str, Any]:
    exact = same = total = 0
    for rec in records:
        pred = list(predict(rec) or [])
        m, t = overlap(rec["token_ids"], pred)
        exact += pred == list(rec["token_ids"])
        same, total = same + m, total + t
    return {"num_samples": len(records), "exact_match_count": exact, "token_overlap_accuracy": round(same / total, 4)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--vault-root", type=Path, required=True, help="holds or receives the regenerated corpus")
    parser.add_argument("--train-limit", type=int, default=40000, help="training records given to the baselines")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    tok = CartesianMathTokenizer()
    dirs = ev.preset_directories(CartesianVault(args.vault_root), "physics-45m")
    total = sum(json.loads((d / "manifest.json").read_text(encoding="utf-8"))["total_samples"] for d in dirs)
    held_out = set(legacy_split_indices(total, 0.1, 2026)[0])

    buckets: Dict[tuple, List[Dict[str, Any]]] = {}
    train = ev.RecordPool(args.train_limit)
    trained_targets = set()
    chosen_in_training = {}
    pos = 0
    for d in dirs:
        for rec in iter_dataset_records(d):
            shard, row = divmod(pos, SHARD_SIZE)
            if shard in SHARDS and row % STRIDE == 0:
                buckets.setdefault((SHARDS.index(shard), rec["sample_type"]), []).append(rec)
                chosen_in_training[rec["id"]] = pos not in held_out
            if pos not in held_out:
                trained_targets.add(target_hash(rec, tok))
                train.add("train", ev._id_key(rec), rec, unique=False)
            pos += 1

    chosen: List[Dict[str, Any]] = []
    for system, quota in QUOTA.items():
        found = [r for i in range(len(SHARDS)) for r in buckets.get((i, system), [])]
        chosen += found[:quota]

    published = json.loads(PUBLISHED.read_text(encoding="utf-8"))["physics_and_math_beam_eval"]
    by_id = {r["id"]: r for r in chosen}
    for row in published["sample_predictions"]:
        if row["id"] not in by_id or by_id[row["id"]]["expression_infix"] != row["ground_truth"]:
            print(f"FAIL: published record {row['id']} was not reproduced", file=sys.stderr)
            return 1
    if len(chosen) != published["num_samples"]:
        print(f"FAIL: {len(chosen)} records selected, {published['num_samples']} published", file=sys.stderr)
        return 1

    pool = train.records("train")
    per_system = {s: ev.ConstantGuess([r for r in pool if r["sample_type"] == s], tok) for s in QUOTA}
    methods = {
        "constant_guess_per_task": ev.ConstantGuess(pool, tok),
        "constant_guess_per_system": lambda r: per_system[r["sample_type"]](r),
        "nearest_neighbour": ev.NearestNeighbour(pool),
    }

    def group(records: List[Dict[str, Any]]) -> Dict[str, Any]:
        return {name: score(records, f) for name, f in methods.items()}

    report = {
        "report": "Model-free baselines on the records of the published physics-45m beam evaluation",
        "evaluated_report": "benchmarks/results/l4_physics_45m_eval_report.json",
        "metric": "token_overlap_accuracy: equal tokens at equal positions divided by the longer length, summed over records",
        "baseline_training_records": len(pool),
        "records": {
            "num_samples": len(chosen),
            "published_ground_truths_confirmed": len(published["sample_predictions"]),
            "in_training_split": sum(chosen_in_training[r["id"]] for r in chosen),
            "target_occurs_in_training": sum(target_hash(r, tok) in trained_targets for r in chosen),
        },
        "overall_66": group(chosen),
        "physics_48": group([r for r in chosen if r["sample_type"] in PHYSICS]),
        "by_system": {s: group([r for r in chosen if r["sample_type"] == s]) for s in QUOTA},
    }
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("records", "overall_66", "physics_48")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
