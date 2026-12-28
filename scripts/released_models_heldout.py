#!/usr/bin/env python3
"""Collect the held-out scores of the released models in one file.  Standard library only.

    python3 scripts/released_models_heldout.py --reports DIR --closed DIR --out benchmarks/results/released_models_heldout.json

--reports holds what notebook 09 wrote for each checkpoint: implicate_PRESET.json and implicate_PRESET_rows.jsonl.
--closed holds what research-ai/cartesian_ai/closed_list.py wrote for the same records: PRESET.json,
PRESET_rows.jsonl and PRESET_tuning.json.

Every count is taken from the rows, one per record and method.  The program stops if a count differs from the
report of the notebook, if the two sets of records differ, or if a report belongs to a dry run.

  results.GROUP.METHOD.{overall,by_type.TYPE}.METRIC   count, n and 95 % Wilson interval.  Metrics:
      exact       equal canonical form, constants included, before any refitting
      skeleton    equal canonical skeleton
      recovered   equal skeleton, and the refitted law agrees with the true one (research-ai/cartesian_ai/scoring.py)
      law_agrees  the refitted law agrees with the true one (R^2 >= 0.999), whatever its skeleton; not for curves
  pairs.GROUP.METHOD.OTHER.{overall,by_type.TYPE}      paired by record: both, only_method, only_other, neither
      recovered, and the exact two-sided McNemar p value of the discordant pairs, not adjusted for their number
  pairs_same_law.GROUP.METHOD.closed_list...           the same if a function, derivative or Hamiltonian also counts when
      only law_agrees holds; curves count as in recovered
  by_task_token.GROUP.TOKEN.TYPE.METHOD                recovered, by the task token of the record
  skeleton_in_training.GROUP                           scored records whose canonical skeleton occurs in training

The method closed_list is the list of training structures without a network: closed_list.py for explicit_1d, implicit_2d
and symbolic_diff, training_structures_ic of evaluate.py for the oscillators and pendulums.  closed_list_token_only
is the same without knowledge of the type of the record.  closed_list_network_rule uses the selection rule of the
network, closed_list_constants a prior on constants with two decimals; the latter was added after the scores were
seen and is exploratory.  nearest_of_all searches all training records, nearest_neighbour 20,000 of them.  Heat, wave and Burgers records have no "recovered".
closed_list_rule holds the grid from which the rule of the closed list was chosen, on records that are not scored.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_claims import wilson  # noqa: E402

PRESETS = ("v0", "v1", "v2", "physics-45m")
GROUPS = {"val_target_not_seen_in_training": "target_not_in_training", "val_target_seen_in_training": "target_in_training"}
CLOSED = ("closed_list", "closed_list_token_only")
VARIANTS = ("closed_list_network_rule", "closed_list_constants")
NEAREST = ("nearest_neighbour", "nearest_of_all")
PAIRED = {m: (*CLOSED, *VARIANTS, *NEAREST) for m in ("model", "model_selected")}
METRICS = {"exact": "exact_canonical", "skeleton": "skeleton_match", "recovered": "recovered"}
R2 = 0.999
Row = Dict[str, Any]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_rows(path: Path) -> List[Row]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def rate(flags: Sequence[bool]) -> Dict[str, Any]:
    k, n = sum(flags), len(flags)
    return {"count": k, "n": n, "ci95": [round(v, 4) for v in wilson(k, n)]}


def number(v: Any) -> float:
    return float(v)  # "-inf" stands for a law that cannot be evaluated


def metrics(rows: Sequence[Row]) -> Dict[str, Any]:
    out = {}
    for name, key in METRICS.items():
        flags = [bool(r[key]) for r in rows if r[key] is not None]
        if flags:
            out[name] = rate(flags)
    r2 = [number(r["r2_refined"]) >= R2 for r in rows if r["r2_refined"] is not None]
    if r2:
        out["law_agrees"] = rate(r2)
    return out


def split_types(rows: Sequence[Row], fn: Callable[[Sequence[Row]], Any]) -> Dict[str, Any]:
    types = sorted({r["sample_type"] for r in rows})
    return {"overall": fn(rows), "by_type": {t: fn([r for r in rows if r["sample_type"] == t]) for t in types}}


def mcnemar(b: int, c: int) -> float:
    """Exact two-sided p value: the smaller of b and c under a fair coin with b + c throws, doubled."""
    n = b + c
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n)  # integers: 2.0 ** 1024 overflows


def recovered(r: Row) -> bool:
    return bool(r["recovered"])


def same_law(r: Row) -> bool:
    return bool(r["recovered"]) or (r["r2_refined"] is not None and number(r["r2_refined"]) >= R2)


def pair(a: Dict[str, Row], b: Dict[str, Row], ids: Iterable[str], mark: Callable[[Row], bool] = recovered) -> Dict[str, Any]:
    marks = [(mark(a[i]), mark(b[i])) for i in ids]
    only_a, only_b = marks.count((True, False)), marks.count((False, True))
    return {"n": len(marks), "both": marks.count((True, True)), "only_method": only_a, "only_other": only_b,
            "neither": marks.count((False, False)), "mcnemar_p": float(f"{mcnemar(only_a, only_b):.3g}")}


def check_report(report: Dict[str, Any], rows: Dict[str, Dict[str, List[Row]]], preset: str) -> None:
    if report["dry_run"]:
        raise ValueError(f"{preset}: the report is that of a dry run")
    for group, methods in report["evaluation"]["results"].items():
        if set(methods) != set(rows[group]):
            raise ValueError(f"{preset}: rows and report hold different methods")
        for method, summary in methods.items():
            parts = {None: summary["overall"], **summary["by_sample_type"]}
            for st, s in parts.items():
                mine = [r for r in rows[group][method] if st in (None, r["sample_type"])]
                for key in METRICS.values():
                    flags = [bool(r[key]) for r in mine if r[key] is not None]
                    want = (s[key]["count"], s[key]["n"]) if key in s else (0, 0)
                    if (sum(flags), len(flags)) != want:
                        raise ValueError(f"{preset} {group} {method} {st} {key}: rows {sum(flags)}/{len(flags)}, report {want}")


def collect(preset: str, reports: Path, closed: Path) -> Dict[str, Any]:
    paths = {"report": reports / f"implicate_{preset}.json", "rows": reports / f"implicate_{preset}_rows.jsonl",
             "closed_list": closed / f"{preset}.json", "closed_list_rows": closed / f"{preset}_rows.jsonl",
             "closed_list_tuning": closed / f"{preset}_tuning.json"}
    report, listed, tuning = (json.loads(paths[k].read_text(encoding="utf-8")) for k in ("report", "closed_list", "closed_list_tuning"))
    if listed["comparison_with_rows"]["sha256"] != sha256(paths["rows"]):
        raise ValueError(f"{preset}: closed_list.py was run against other rows")
    if listed["structures"] != tuning["structures"]:
        raise ValueError(f"{preset}: the closed list was tuned with other structures")
    rows: Dict[str, Dict[str, List[Row]]] = {}
    for r in read_rows(paths["rows"]):
        rows.setdefault(r["group"], {}).setdefault(r["method"], []).append(r)
    check_report(report, rows, preset)

    extra = read_rows(paths["closed_list_rows"])
    tokens = {r["id"]: r["task"] for r in extra if r["method"] == CLOSED[0]}
    known_skeleton = {r["id"]: r["skeleton_in_training"] for r in extra}
    for group, methods in rows.items():
        methods[NEAREST[1]] = [r for r in extra if r["group"] == group and r["method"] == NEAREST[1]]
        if {r["id"] for r in methods[NEAREST[1]]} != {r["id"] for r in methods["model"]}:
            raise ValueError(f"{preset} {group}: {NEAREST[1]} was not run on the records of the network")
        for name in (*CLOSED, *VARIANTS):
            methods[name] = [r for r in extra if r["group"] == group and r["method"] == name] + methods["training_structures_ic"]
            ids = {r["id"] for r in methods["model"] if r["recovered"] is not None}
            if {r["id"] for r in methods[name]} != ids or len(methods[name]) != len(ids):
                raise ValueError(f"{preset} {group}: {name} was not run on the records of the network")

    out: Dict[str, Any] = {"results": {}, "pairs": {}, "pairs_same_law": {}, "by_task_token": {}, "skeleton_in_training": {}, "structure_not_in_training": {}}
    for group, methods in rows.items():
        g = GROUPS[group]
        out["results"][g] = {m: split_types(r, metrics) for m, r in sorted(methods.items())}
        by_id = {m: {r["id"]: r for r in r_} for m, r_ in methods.items()}
        out["pairs"][g] = {
            a: {b: split_types(methods[CLOSED[0]], lambda rs, a=a, b=b: pair(by_id[a], by_id[b], [r["id"] for r in rs])) for b in others}
            for a, others in PAIRED.items()
        }
        out["pairs_same_law"][g] = {
            a: {CLOSED[0]: split_types(methods[CLOSED[0]], lambda rs, a=a: pair(by_id[a], by_id[CLOSED[0]], [r["id"] for r in rs], same_law))}
            for a in PAIRED
        }
        share = listed["skeleton_in_training"][group]
        out["skeleton_in_training"][g] = {
            "overall": {"count": sum(s["count"] for s in share.values()), "n": sum(s["n"] for s in share.values())}, "by_type": share}
        new = [i for i, known in known_skeleton.items() if not known and i in by_id["model"]]
        out["structure_not_in_training"][g] = {
            "ids": sorted(new), "recovered": {m: sum(bool(by_id[m][i]["recovered"]) for i in new) for m in (*PAIRED, *CLOSED, "nearest_neighbour")}}
        by_token: Dict[str, Any] = {}
        for r in methods[CLOSED[0]]:
            if r["id"] in tokens:
                by_token.setdefault(tokens[r["id"]].strip("<>").removeprefix("TASK:"), {}).setdefault(r["sample_type"], []).append(r["id"])
        out["by_task_token"][g] = {
            t: {st: {m: rate([bool(by_id[m][i]["recovered"]) for i in ids]) for m in (*PAIRED, *CLOSED, "nearest_neighbour")}
                for st, ids in sorted(types.items())} for t, types in sorted(by_token.items())}

    evaluation, bench = report["evaluation"], report["evaluation"]["sr_bench"]
    solved = {"model": [p["id"] for p in bench["problems"] if p["recovered"]],
              **{m: s["recovered_ids"] for m, s in bench["other_methods"].items()},
              **{m: listed["sr_bench"][m]["recovered_ids"] for m in (*CLOSED, *VARIANTS)}}
    run = len(bench["problems"])
    if run != listed["sr_bench"]["num_problems"]:
        raise ValueError(f"{preset}: closed_list.py answered {listed['sr_bench']['num_problems']} benchmark problems, the network {run}")
    out["sr_bench"] = {
        "num_problems": bench["num_problems"], "run": run, "not_run": len(bench["not_run"]),
        "not_run_reason": sorted({p["reason"] for p in bench["not_run"]}),
        "structure_in_training": len(listed["sr_bench"]["skeleton_in_training"]),
        "recovered": {m: {"count": len(ids), "n": run, "ci95": [round(v, 4) for v in wilson(len(ids), run)], "ids": sorted(ids)}
                      for m, ids in solved.items()},
    }
    out["native_parity"] = report["native_parity"]
    out["checkpoint"] = evaluation["checkpoint"]
    out["run"] = {k: report[k] for k in ("repository_commit", "gpu", "torch", "finished_at_utc", "minutes")}
    out["split"], out["selection"] = evaluation["split"], evaluation["selection"]
    out["decoding"], out["selection_rules"] = evaluation["decoding"], evaluation["selection_rules"]
    check = {k: v for k, v in listed["comparison_with_rows"].items() if k != "sha256"}
    per_type: Dict[str, set] = {}
    for s in listed["structures"]:
        per_type.setdefault(s["sample_type"], set()).add(s["skeleton"])
    out["closed_list"] = {
        "rule": listed["rule"], "starts": listed["starts"],
        "num_structures": {t: len(s) for t, s in sorted(per_type.items())},
        "structures": listed["structures"], "seconds_per_record": listed["seconds_per_record"],
        "same_records_as_the_network": check, "finished_at_utc": listed["finished_at_utc"], "tuning": tuning["tuning"],
    }
    out["sha256"] = {k: sha256(p) for k, p in paths.items()}
    return out


def check_rule(models: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """The rule of the closed list must be one of the best on the tuning records, summed over the models.

    Moves the grids of the models into one table of the counts of recovered records per model.
    """
    rules = [m["closed_list"]["rule"] for m in models.values()]
    if any(r != rules[0] for r in rules):
        raise ValueError("the closed lists were scored with different rules")
    counts: Dict[Any, Dict[str, int]] = {}
    for preset, m in models.items():
        for cell in m["closed_list"]["tuning"].pop("grid"):
            counts.setdefault((cell["type_known"], cell["kappa"], cell["lam"], cell["floor"]), {})[preset] = cell["recovered"]
    pooled = {key: sum(by_preset.values()) for key, by_preset in counts.items()}
    out: Dict[str, Any] = {"rule": rules[0], "records": sum(3 * m["closed_list"]["tuning"]["records_per_type"] for m in models.values())}
    for name, type_known in zip(CLOSED, (True, False)):
        cells = {k[1:]: v for k, v in pooled.items() if k[0] is type_known}
        mine = cells[(rules[0]["kappa"], rules[0]["lam"], rules[0]["floor"])]
        if mine != max(cells.values()):
            raise ValueError(f"{name}: the rule recovers {mine} tuning records, the best of the grid {max(cells.values())}")
        out[name] = {"recovered": mine, "smallest_of_grid": min(cells.values()), "rules_with_the_same_count": sum(v == mine for v in cells.values())}
    out["grid"] = [{"method": CLOSED[0 if k[0] else 1], "kappa": k[1], "lam": k[2], "floor": k[3], "recovered": v} for k, v in counts.items()]
    return out


def dump(node: Any, depth: int = 0) -> str:
    """JSON with short containers on one line, to keep the file small and its differences readable."""
    line = json.dumps(node)
    if not node or not isinstance(node, (dict, list)) or len(line) <= 200:
        return line
    pad = " " * (depth + 1)
    if isinstance(node, dict):
        body = [f"{pad}{json.dumps(k)}: {dump(v, depth + 1)}" for k, v in node.items()]
        return "{\n" + ",\n".join(body) + "\n" + " " * depth + "}"
    return "[\n" + ",\n".join(pad + dump(v, depth + 1) for v in node) + "\n" + " " * depth + "]"


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--reports", type=Path, required=True)
    p.add_argument("--closed", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    models = {preset: collect(preset, args.reports, args.closed) for preset in PRESETS}
    result = {
        "schema": "cartesian.released_models_heldout.v1",
        "description": "Held-out scores of the released neural models with baselines on the same records. "
                       "Fields: scripts/released_models_heldout.py. Metrics: research-ai/cartesian_ai/scoring.py.",
        "commands": [
            "research-ai/notebooks/09_rescore_released_checkpoints.ipynb",
            "python3 research-ai/cartesian_ai/closed_list.py --legacy-preset PRESET --vault-root VAULT --tune --per-type 100 "
            "--out CLOSED/PRESET_tuning.json",
            "python3 research-ai/cartesian_ai/closed_list.py --legacy-preset PRESET --vault-root VAULT --per-type 100 "
            "--rows REPORTS/implicate_PRESET_rows.jsonl --sr-bench benchmarks/cartesian_sr_bench.json --out CLOSED/PRESET.json "
            "--rows-out CLOSED/PRESET_rows.jsonl",
            "python3 scripts/released_models_heldout.py --reports REPORTS --closed CLOSED --out "
            "benchmarks/results/released_models_heldout.json",
        ],
        "closed_list_rule": check_rule(models),
        "models": models,
    }
    args.out.write_text(dump(result) + "\n", encoding="utf-8")
    print(f"{args.out}: {args.out.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
