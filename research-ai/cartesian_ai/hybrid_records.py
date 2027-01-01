"""New test records for the hybrid method: generated and stored here, scored by nobody before the protocol is registered.

    hybrid_records.py earlier --datasets DATASET ... --records development.jsonl ... --out earlier.npy
    hybrid_records.py fresh   --table table.pkl --earlier earlier.npy --folder FOLDER --manifest benchmarks/hybrid/fresh_records.json

`earlier` collects the hashes of the targets of all earlier corpora, in every tier. `fresh` draws new records with a seed of its own
and drops every target that occurs among them, so that no law of the new test has been seen by a training, a tuning or a test.

Groups:

  known               structure in the training part of the registered run, constants new
  withheld_structure  structures that the split of the registered run withheld
  withheld_family     families that it withheld: Korteweg-de Vries, radial Kepler, derivatives of logarithms
  further_system      two systems that were in no corpus and no test: diffusion of fourth order, pendulum under a constant torque

Two parts of the registered test cannot be repeated with new laws: the withheld derivative x cos x + c sin x and the lemniscates have a
single constant with two decimals, and the earlier corpora hold all or nearly all of its values.

Two folders outside git, so that the inputs can be sent without the answers: `inputs/inputs.jsonl` holds what a method may read, under
identifiers that are hashes of the input, `sealed/answers.jsonl` the laws and `sealed/metadata.jsonl` type, group and noise level. The
manifest in git has counts, seeds and checksums and no law. A program or a machine that answers gets the folder `inputs` only.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import pickle
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

_RESEARCH_AI_ROOT = Path(__file__).resolve().parent.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

import numpy as np  # noqa: E402

from cartesian_ai.data_factory import GENERATOR_VERSION, iter_dataset_records, sha256_file  # noqa: E402
from cartesian_ai.decode_hypotheses import export_inputs, input_id  # noqa: E402
from cartesian_ai.hybrid_eval import KNOWN_SYSTEMS, MATH_TYPES, new_records, structure_of  # noqa: E402
from cartesian_ai.physics_data import FURTHER_SYSTEMS, PHYSICS_GENERATOR_VERSION  # noqa: E402
from cartesian_ai.scoring import record_kind  # noqa: E402
from cartesian_ai.splits import TEST_SKELETON, SplitConfig, place_record, target_hash  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

FRESH_SEED = 20270111
KNOWN, STRUCTURE, FAMILY, FURTHER = "known", "withheld_structure", "withheld_family", "further_system"
#: the split of the registered run: 2 % validation and 2 % test
SPLIT = SplitConfig(val_ratio=0.02, test_ratio=0.02)
WITHHELD_STRUCTURES = ("phys_klein_gordon", "phys_pendulum_spring", "phys_composite_field", "phys_composite_potential", "explicit_1d", "implicit_2d")
WITHHELD_FAMILIES = {"phys_kdv": "kdv_1d", "phys_kepler_radial": "kepler_radial", "symbolic_diff": "log_diff"}
ANSWER_KEYS = ("sample_type", "family", "task", "token_ids", "expression_infix", "target_is_equation")


def earlier_targets(datasets: Sequence[Path], records: Sequence[Path]) -> Tuple[List[int], Dict[str, int]]:
    """Hashes of all targets of finished datasets and of files of records, with the number of records of each."""
    tok, found, counts = CartesianMathTokenizer(), set(), {}
    for d in datasets:
        n = 0
        for rec in iter_dataset_records(d):
            found.add(target_hash(rec, tok))
            n += 1
        counts[d.name] = n
        print(f"[Earlier] {d.name}: {n} records, {len(found)} targets so far", flush=True)
    for path in records:
        lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
        found.update(target_hash(rec, tok) for rec in lines)
        counts[path.name] = len(lines)
    return sorted(found), counts


def fresh_records(table: Dict[str, Any], used: set, known: int, others: int, tok: CartesianMathTokenizer, seed: int = FRESH_SEED) -> List[Dict[str, Any]]:
    """The records of all groups with their group; `known` and `others` are numbers per type."""
    out: List[Dict[str, Any]] = []

    def add(group: str, sample_type: str, count: int, wanted: Callable[[Dict[str, Any]], bool]) -> None:
        # a type can occur in several groups: each group draws from a sequence of its own
        for rec in new_records(sample_type, seed + (0, 1, 2, 3)[(KNOWN, STRUCTURE, FAMILY, FURTHER).index(group)], count, wanted, used, tok):
            out.append({**rec, "group": group})
        print(f"[Fresh] {group:18} {sample_type:26} {count}", flush=True)

    for st in [f"phys_{s}" for s in KNOWN_SYSTEMS] + list(MATH_TYPES):
        add(KNOWN, st, known, lambda r: structure_of(r, tok) in table[record_kind(r)])
    for st in WITHHELD_STRUCTURES:
        add(STRUCTURE, st, others, lambda r: place_record(r, SPLIT, tok).tier == TEST_SKELETON)
    for st, family in WITHHELD_FAMILIES.items():
        add(FAMILY, st, others, lambda r, family=family: r["family"] == family)
    for system in FURTHER_SYSTEMS:
        add(FURTHER, f"phys_{system}", others, lambda r: True)
    seen = {name for rows in table.values() for name in rows}
    for rec in out:
        if rec["group"] != KNOWN and structure_of(rec, tok) in seen:
            raise RuntimeError(f"{rec['id']} of the group {rec['group']} has a structure of the training part")
    return out


def store(records: Sequence[Dict[str, Any]], folder: Path) -> Dict[str, Dict[str, Any]]:
    """Write inputs, answers and metadata; returns names, sizes and checksums."""
    names = [folder / n for n in ("inputs/inputs.jsonl", "sealed/answers.jsonl", "sealed/metadata.jsonl")]
    for p in names:
        p.parent.mkdir(parents=True, exist_ok=True)
    if any(p.exists() for p in names):
        raise FileExistsError(f"{folder} already holds records; they are not written twice")
    if export_inputs(records, names[0]) != len(records):
        raise RuntimeError("two records have the same input")
    rows = sorted(records, key=input_id)
    with names[1].open("w", encoding="utf-8", newline="\n") as answers, names[2].open("w", encoding="utf-8", newline="\n") as metadata:
        for rec in rows:
            answers.write(json.dumps({"id": input_id(rec), **{k: rec[k] for k in ANSWER_KEYS if k in rec}}) + "\n")
            metadata.write(json.dumps({"id": input_id(rec), "group": rec["group"], "sample_type": rec["sample_type"], "record": rec["id"],
                                       "noise_level": rec.get("noise_level")}) + "\n")
    return {p.relative_to(folder).as_posix(): {"bytes": p.stat().st_size, "sha256": sha256_file(p)} for p in names}


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="New test records, disjoint from all earlier ones.")
    sub = p.add_subparsers(dest="command", required=True)
    e = sub.add_parser("earlier")
    e.add_argument("--datasets", type=Path, nargs="+", required=True)
    e.add_argument("--records", type=Path, nargs="*", default=[])
    e.add_argument("--out", type=Path, required=True)
    f = sub.add_parser("fresh")
    f.add_argument("--table", type=Path, required=True)
    f.add_argument("--earlier", type=Path, required=True)
    f.add_argument("--known", type=int, default=120, help="Records per type of the group known.")
    f.add_argument("--others", type=int, default=100, help="Records per type of the other groups.")
    f.add_argument("--folder", type=Path, required=True, help="Outside git.")
    f.add_argument("--manifest", type=Path, required=True)
    args = p.parse_args(argv)
    if args.command == "earlier":
        targets, counts = earlier_targets(args.datasets, args.records)
        np.save(args.out, np.array(targets, dtype=np.uint64))
        args.out.with_suffix(".json").write_text(json.dumps({"targets": len(targets), "records": counts}, indent=1) + "\n", encoding="utf-8")
        return 0
    stored, tok = pickle.loads(args.table.read_bytes()), CartesianMathTokenizer()
    earlier = np.load(args.earlier)
    used = {int(v) for v in earlier}
    if not set(stored["targets"]) <= used:
        raise RuntimeError("the earlier targets do not contain those of the registered run")
    records = fresh_records(stored["table"], used, args.known, args.others, tok)
    files = store(records, args.folder)
    counts: Dict[str, Dict[str, int]] = {}
    for rec in records:
        group = counts.setdefault(rec["group"], {})
        group[rec["sample_type"]] = group.get(rec["sample_type"], 0) + 1
    manifest = {
        "status": "generated, not scored; no method has answered these inputs",
        "created_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "seed": FRESH_SEED,
        "generators": {"physics_data.py": PHYSICS_GENERATOR_VERSION, "data_factory.py": GENERATOR_VERSION},
        "records": len(records), "groups": counts, "files": files,
        "disjoint_from": {"distinct_targets": len(earlier), "sha256_of_the_hashes": hashlib.sha256(earlier.tobytes()).hexdigest(),
                          "records": json.loads(args.earlier.with_suffix(".json").read_text(encoding="utf-8"))["records"]},
    }
    args.manifest.parent.mkdir(parents=True, exist_ok=True)
    args.manifest.write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    print(f"[Fresh] {len(records)} records -> {args.folder}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
