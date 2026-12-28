#!/usr/bin/env python3
"""Collect the registered experiment implicate_v3_physics_identifiable in one file.  Standard library only.

    python3 scripts/implicate_v3_heldout.py --run DIR --lists DIR --audit FILE --commit COMMIT --out benchmarks/results/implicate_v3_physics.json

--run holds what notebook 10 wrote: preregistration.json, metrics.jsonl, selection.json, heldout_eval.json,
heldout_rows.jsonl, verdict.json and native_parity.json.  --lists holds what research-ai/cartesian_ai/trajectory_list.py wrote for the
same records: tuning.json, lists.json and lists_rows.jsonl.  --audit is what research-ai/cartesian_ai/split_audit.py wrote.

Every count is taken from the rows, one per record and method.  The program stops if a count differs from the report of
the notebook, if the verdict does not follow from the registered gates and the rows, if the registration was edited, or
if the lists were run on other records or with other rules than those chosen on the validation tier.

  registration, verdict      as registered and judged; nothing below post_hoc changes them
  training.log               from metrics.jsonl: the log of the trainer, one line per evaluation.  Losses are those of the validation tier
  results.TIER.METHOD.{all,physics,trajectories,fields,by_type.TYPE,by_noise.LEVEL}.METRIC    count, n and 95 % Wilson interval
      exact, skeleton, recovered, law_agrees   as in scripts/released_models_heldout.py
      recovered_own_constants                  equal skeleton, and the law as the method wrote it, before the common refitting,
                                               agrees with the true one (R^2 >= 0.999); not for curves
      by_noise counts physics records; trajectories_by_noise and fields_by_noise count its two parts
      (exact and recovered only; no fields_by_noise in pairs and post_hoc)
  pairs.TIER.METHOD.OTHER.{physics,trajectories,fields,by_type.TYPE,by_noise.LEVEL}    paired by record; exact two-sided McNemar p
      value of the discordant pairs, not adjusted for their number.  Marks: recovered, law_agrees
  post_hoc                   everything added after the test scores had been seen: exploratory
      lists                  the closed lists of trajectory_list.py, with results and pairs as above.  They answer trajectories;
                             PDE records keep the answer of training_structures_ic, for terms_trajectory_prior of training_terms_ic
      by_type_and_noise      recovered and law_agrees of trajectories by system and noise level
      why_the_registered_list_fails   from the diagnosis of trajectory_list.py: noisy trajectories with known structures.
                             right_structure_by_criterion uses kappa = lam = 1, no tuned constant: the fit alone, with the shares of the
                             structures in training, with the distribution of their constants, and with both
      distance_from_training   from split_audit.py: records whose target or points occur in training; the relative distance of
                             the constants to the nearest training record of the same skeleton; nearest_of_all, the nearest
                             of all training records instead of 20,000; and pairs by that distance.  In pairs_by_distance
                             below_0.01 means 0.001 <= distance < 0.01, and so on
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research-ai"))
from released_models_heldout import METRICS, R2, dump, metrics, number, pair, rate, read_rows, recovered, same_law, sha256  # noqa: E402

from cartesian_ai import prereg  # noqa: E402
from cartesian_ai.metrics_log import read_metrics  # noqa: E402

KNOWN, NEW_STRUCTURE, NEW_FAMILY = "test_unseen_constants", "test_unseen_skeleton", "test_unseen_family"
NETWORK = ("model", "model_reranked", "model_selected", "model_recombined")
REGISTERED = ("training_structures_ic", "training_terms_ic", "sparse_regression_ic", "nearest_neighbour")
PRIMARY = "list_trajectory_prior"
#: list -> registered list whose answers it keeps on PDE records
LISTS = {"list_prior": "training_structures_ic", "list_trajectory": "training_structures_ic", PRIMARY: "training_structures_ic",
         "terms_trajectory_prior": "training_terms_ic"}
#: post hoc comparisons: tier -> [(method, other)]
POST_HOC_PAIRS = {
    KNOWN: [("model_selected", name) for name in LISTS] + [("model_recombined", PRIMARY), ("model_recombined", "terms_trajectory_prior"),
                                                           (PRIMARY, "training_structures_ic")],
    NEW_STRUCTURE: [("model_recombined", "terms_trajectory_prior"), ("model_selected", "terms_trajectory_prior"),
                    ("terms_trajectory_prior", "training_terms_ic")],
}
#: upper ends of the ranges of the distance to the nearest training constants
DISTANCES = (0.001, 0.01, 0.1, float("inf"))
MARKS = {"recovered": recovered, "law_agrees": same_law}
Row = Dict[str, Any]
Rows = Dict[str, Dict[str, List[Row]]]  # tier -> method -> rows


def is_physics(r: Row) -> bool:
    return r["sample_type"] not in prereg.MATH_TYPES


def is_trajectory(r: Row) -> bool:
    return r["sample_type"] in prereg.ODE_TYPES


def all_metrics(rows: Sequence[Row]) -> Dict[str, Any]:
    out = metrics(rows)
    own = [bool(r["skeleton_match"]) and number(r["r2_raw"]) >= R2 for r in rows if r["r2_raw"] is not None]
    if own:
        out["recovered_own_constants"] = rate(own)
    return out


def by_noise(rows: Sequence[Row], fn: Callable[[Sequence[Row]], Any]) -> Dict[str, Any]:
    return {f"{v:g}": fn([r for r in rows if r["noise_level"] == v]) for v in sorted({r["noise_level"] for r in rows})}


def parts(rows: Sequence[Row], fn: Callable[[Sequence[Row]], Any], whole: bool = False) -> Dict[str, Any]:
    physics = [r for r in rows if is_physics(r)]
    out = {"all": fn(rows)} if whole else {}
    halves = {"trajectories": [r for r in physics if is_trajectory(r)], "fields": [r for r in physics if not is_trajectory(r)]}
    out["physics"] = fn(physics)
    out.update({name: fn(half) for name, half in halves.items()})
    typed = rows if whole else physics
    out["by_type"] = {t: fn([r for r in typed if r["sample_type"] == t]) for t in sorted({r["sample_type"] for r in typed})}
    out["by_noise"] = by_noise(physics, fn)
    # Two metrics only, to keep the published file small. The lists do not answer fields themselves.
    for name in ("trajectories", "fields") if whole else ("trajectories",):
        out[f"{name}_by_noise"] = {v: {k: q[k] for k in ("exact", "recovered")} if "exact" in q else q for v, q in by_noise(halves[name], fn).items()}
    return out


def paired(rows: Rows, tier: str, a: str, b: str) -> Dict[str, Any]:
    left, right = ({r["id"]: r for r in rows[tier][m]} for m in (a, b))
    common = [r for r in rows[tier][b] if is_physics(r)]
    if {r["id"] for r in common} != {i for i, r in left.items() if is_physics(r)}:
        raise ValueError(f"{tier}: {a} and {b} were not scored on the same records")
    return {name: parts(common, lambda rs, mark=mark: pair(left, right, [r["id"] for r in rs], mark)) for name, mark in MARKS.items()}


def group_rows(rows: Sequence[Row]) -> Rows:
    out: Rows = {}
    for r in rows:
        out.setdefault(r["group"], {}).setdefault(r["method"], []).append(r)
    return out


def check_report(report: Dict[str, Any], rows: Rows) -> int:
    """Compare every count of the report with the rows; returns the number of compared counts."""
    compared = 0
    if set(report["results"]) != set(rows):
        raise ValueError("rows and report hold different tiers")
    for tier, methods in report["results"].items():
        if set(methods) != set(rows[tier]):
            raise ValueError(f"{tier}: rows and report hold different methods")
        for method, summary in methods.items():
            mine = rows[tier][method]
            cells = [("", summary["overall"], mine)]
            cells += [(st, s, [r for r in mine if r["sample_type"] == st]) for st, s in summary["by_sample_type"].items()]
            cells += [(v, s, [r for r in mine if r["noise_level"] is not None and f"{r['noise_level']:g}" == v])
                      for v, s in summary.get("by_noise_level", {}).items()]
            for where, s, selected in cells:
                for key in METRICS.values():
                    flags = [bool(r[key]) for r in selected if r[key] is not None]
                    want = (s[key]["count"], s[key]["n"]) if key in s else (0, 0)
                    if (sum(flags), len(flags)) != want:
                        raise ValueError(f"{tier} {method} {where} {key}: rows {sum(flags)}/{len(flags)}, report {want}")
                    compared += 1
    return compared


def check_verdict(run: Path, rows: Sequence[Row]) -> Dict[str, Any]:
    """The stored verdict must follow from the registered gates and the rows."""
    stored = json.loads((run / "verdict.json").read_text(encoding="utf-8"))
    registration = prereg.load(run / "preregistration.json")  # fails if it was edited
    if stored["preregistration_sha256"] != registration["sha256"]:
        raise ValueError("the verdict belongs to another registration")
    for gate, old in zip(registration["gates"], stored["gates"]):
        new = prereg.judge_gate(gate, rows)
        if new != old:
            raise ValueError(f"{gate['id']}: the stored verdict {old} does not follow from the rows: {new}")
    if len(registration["gates"]) != len(stored["gates"]):
        raise ValueError("gates are missing in the verdict")
    return registration


def diagnosis(items: Sequence[Dict[str, Any]], network: Dict[str, bool]) -> Dict[str, Any]:
    """Noisy trajectories with known structures: what the registered list chose and which part of a criterion repairs it.

    A deviance is -2 ln(likelihood).  `network` says for every record whether model_selected names the right skeleton.
    """
    noisy = [d for d in items if d["noise_level"] > 0]
    wrong = [d for d in noisy if not d["registered_right"]]
    systems = sorted({d["sample_type"] for d in noisy})

    def confusion(part: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
        equal = [d for d in part if d["constants_true"] == d["constants_registered"]]

        def median(key: str) -> Any:
            values = [d[key] for d in equal if key in d]
            return round(statistics.median(values), 2) if values else None

        return {
            "n": len(part),
            "same_number_of_constants": len(equal),
            "more_constants_than_true": sum(d["constants_true"] < d["constants_registered"] for d in part),
            "fewer_constants_than_true": sum(d["constants_true"] > d["constants_registered"] for d in part),
            "true_structure_fits_the_energy_worse": sum(d.get("deviance_true_minus_registered_energy", 0.0) > 0 for d in part),
            "true_structure_fits_the_trajectory_worse": sum(d.get("deviance_true_minus_registered_trajectory", 0.0) > 0 for d in part),
            "median_deviance_true_minus_chosen_if_same_number": {k: median(f"deviance_true_minus_registered_{k}") for k in ("energy", "trajectory")},
        }

    chosen: Dict[str, Dict[str, int]] = {}
    for d in wrong:
        key = f"{d['true']} -> {d['registered']}"
        chosen.setdefault(d["sample_type"], {}).setdefault(key, 0)
        chosen[d["sample_type"]][key] += 1
    criteria = [k for k in noisy[0] if k.startswith(("energy_", "trajectory_"))]
    levels = sorted({d["noise_level"] for d in noisy})
    return {
        "records": len(noisy), "wrong_structure": len(wrong),
        "wrong": {"all": confusion(wrong), "by_type": {t: confusion([d for d in wrong if d["sample_type"] == t]) for t in systems if any(d["sample_type"] == t for d in wrong)}},
        "chosen_instead": {t: dict(sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[:6]) for t, c in sorted(chosen.items())},
        "right_structure_by_criterion": {
            name: {"all": rate([right(d) for d in noisy]), "by_type": {t: rate([right(d) for d in noisy if d["sample_type"] == t]) for t in systems}}
            for name, right in {"model_selected": lambda d: network[d["id"]], "registered": lambda d: d["registered_right"],
                                **{c: lambda d, c=c: d[c] for c in criteria}}.items()
        },
        "median_largest_error_of_the_constants_of_the_true_structure": {
            f"{v:g}": {k: float(f"{statistics.median([d[f'constant_error_{k}'] for d in noisy if d['noise_level'] == v and f'constant_error_{k}' in d]):.3g}")
                       for k in ("energy", "trajectory")} for v in levels},
    }


def post_hoc(rows: Rows, lists: Path, run_paths: Dict[str, Path]) -> Dict[str, Any]:
    listed, tuning = (json.loads((lists / name).read_text(encoding="utf-8")) for name in ("lists.json", "tuning.json"))
    if listed["comparison_with_rows"]["sha256"] != sha256(run_paths["heldout_rows.jsonl"]) or listed["rows_sha256"] != sha256(lists / "lists_rows.jsonl"):
        raise ValueError("the lists were run against other rows")
    if listed["rules"] != tuning["tuning"]["rules"] or listed["structures"] != tuning["structures"] or listed["primary"] != PRIMARY:
        raise ValueError("the lists were scored with other rules, structures or another primary method than those of the tuning")
    baselines = listed["comparison_with_rows"]["baselines"]
    if not listed["comparison_with_rows"]["ids_equal"] or any(b["different"] for b in baselines.values()):
        raise ValueError("records or baselines of the lists differ from the rows")
    extra = group_rows(read_rows(lists / "lists_rows.jsonl"))
    for tier, methods in rows.items():
        for name, fallback in LISTS.items():
            kept = [r for r in methods[fallback] if not is_trajectory(r)]
            mine = extra[tier][name]
            if {r["id"] for r in mine} != {r["id"] for r in methods[fallback] if is_trajectory(r)} or len({r["id"] for r in mine}) != len(mine):
                raise ValueError(f"{tier}: {name} was not run on the records of the network")
            methods[name] = kept + mine
    levels = sorted({r["noise_level"] for r in rows[KNOWN]["model"] if is_trajectory(r)})
    shown = ("model_selected", "model_recombined", "true_structure_fit", "training_structures_ic", "training_terms_ic", *LISTS)
    cells = {
        tier: {m: {st: {f"{v:g}": {k: sum(mark(r) for r in at) for k, mark in MARKS.items()} | {"n": len(at)}
                        for v in levels for at in [[r for r in methods[m] if r["sample_type"] == st and r["noise_level"] == v]]}
                   for st in sorted({r["sample_type"] for r in methods[m] if is_trajectory(r)})} for m in shown}
        for tier, methods in rows.items() if tier != NEW_FAMILY
    }
    return {
        "status": "exploratory: written after the test scores of the network and of the registered lists had been seen; changes no gate",
        "lists": {
            "primary": PRIMARY, "methods": listed["methods"], "rules": listed["rules"],
            "tuning": {**tuning["tuning"], "tier": "validation", "registered_list_on_the_same_records": tuning["registered_list_on_the_same_records"]},
            "structures": listed["structures"], "corpus": listed["corpus"],
            "comparison_with_rows": {"records": listed["comparison_with_rows"]["records"],
                                     "baseline_rows": {k: {"rows": b["rows"], "different": len(b["different"])} for k, b in baselines.items()}},
            "seconds_per_record": listed["seconds_per_record"], "finished_at_utc": listed["finished_at_utc"],
        },
        "results": {tier: {name: parts(methods[name], all_metrics) for name in LISTS} for tier, methods in rows.items()},
        "pairs": {tier: {a: {b: paired(rows, tier, a, b) for x, b in pairs if x == a} for a in dict.fromkeys(a for a, _ in pairs)}
                  for tier, pairs in POST_HOC_PAIRS.items()},
        "by_type_and_noise": cells,
        "why_the_registered_list_fails": diagnosis(listed["diagnosis"], {r["id"]: bool(r["skeleton_match"]) for r in rows[KNOWN]["model_selected"]}),
    }


def distance_from_training(rows: Rows, path: Path, rows_sha256: str) -> Dict[str, Any]:
    audit = json.loads(path.read_text(encoding="utf-8"))
    records = audit["records"]
    if audit["rows_sha256"] != rows_sha256 or {(r["group"], i) for i, r in records.items()} != {(t, r["id"]) for t, m in rows.items() for r in m["model"]}:
        raise ValueError("the audit of the split belongs to other rows")
    known = rows[KNOWN]
    by_id = {m: {r["id"]: r for r in known[m]} for m in ("model_selected", "nearest_neighbour", "training_structures_ic", "list_prior", PRIMARY, "true_structure_fit")}
    by_id["nearest_of_all"] = {i: {"recovered": r["nearest_of_all"]} for i, r in records.items() if r["group"] == KNOWN}

    def ranges(selected: Sequence[Row]) -> Dict[str, Any]:
        out, low = {}, 0.0
        for high in DISTANCES:
            ids = [r["id"] for r in selected if low <= records[r["id"]]["distance"] < high]
            name = f"below_{high:g}" if high < float("inf") else f"from_{low:g}"
            low = high
            out[name] = {
                "n": len(ids), "types": len({by_id["model_selected"][i]["sample_type"] for i in ids}),
                "recovered": {m: sum(recovered(of[i]) for i in ids) for m, of in by_id.items()},
                "model_selected_against": {m: pair(by_id["model_selected"], by_id[m], ids) for m in ("nearest_of_all", "training_structures_ic", "list_prior", PRIMARY)},
            }
        return out

    def nearest(selected: Sequence[Row]) -> Dict[str, Any]:
        ids = [r["id"] for r in selected]
        return {"recovered": rate([records[i]["nearest_of_all"] for i in ids]), "model_selected_against": pair(by_id["model_selected"], by_id["nearest_of_all"], ids)}

    model = known["model_selected"]
    types = {t: [records[r["id"]] for r in model if r["sample_type"] == t] for t in sorted({r["sample_type"] for r in model})}
    return {
        "overlap": {t: {"n": len(rs), **{k: sum(r[k] for r in rs) for k in ("target_in_training", "points_in_training")}}
                    for t in rows for rs in [[r for r in records.values() if r["group"] == t]]},
        "nearest_training_constants": {t: {"n": len(rs), "median_distance": float(f"{statistics.median(r['distance'] for r in rs):.3g}"),
                                           "largest_distance": float(f"{max(r['distance'] for r in rs):.3g}"),
                                           "equal_to_3_digits": sum(r["digits"] >= 3 for r in rs)} for t, rs in types.items()},
        "nearest_of_all": {"all": nearest(model), "physics": nearest([r for r in model if is_physics(r)]), "trajectories": nearest([r for r in model if is_trajectory(r)])},
        "pairs_by_distance": {"physics": ranges([r for r in model if is_physics(r)]), "trajectories": ranges([r for r in model if is_trajectory(r)])},
    }


def training_log(path: Path, step: int) -> Dict[str, Any]:
    """Summary of the log of the trainer; ValueError unless the scored checkpoint is the evaluation with the lowest loss."""
    sessions = [e for e in map(json.loads, path.read_text(encoding="utf-8").splitlines()) if e.get("event") == "session"]
    evaluations = read_metrics(path)
    best, last = min(evaluations, key=lambda e: e["last_metrics"]["val_loss"]), evaluations[-1]
    if best["step"] != step:
        raise ValueError(f"the scored checkpoint is step {step}, the lowest validation loss is at step {best['step']}")
    minutes = (datetime.fromisoformat(last["utc"]) - datetime.fromisoformat(sessions[0]["utc"])).total_seconds() / 60
    return {"sessions": len(sessions), "evaluations": len(evaluations), "first_evaluated_step": evaluations[0]["step"], "last_step": last["step"],
            "best_step": best["step"], "best_validation_loss": best["last_metrics"]["val_loss"], "last_training_loss": last["last_metrics"]["train_loss"],
            "last_validation_token_accuracy": last["last_metrics"]["token_accuracy"], "started_utc": sessions[0]["utc"], "finished_utc": last["utc"],
            "minutes": round(minutes, 1)}


def bench(report: Dict[str, Any]) -> Dict[str, Any]:
    problems = report["problems"]
    solved = {"model": [p["id"] for p in problems if p["recovered"]], **{m: s["recovered_ids"] for m, s in report["other_methods"].items()}}
    return {
        "num_problems": report["num_problems"], "run": len(problems), "not_run": len(report["not_run"]), "targets_in_training": report["targets_in_training"],
        "recovered": {m: {**rate([p["id"] in ids for p in problems]), "ids": sorted(ids)} for m, ids in solved.items()},
    }


def collect(run: Path, lists: Path, audit: Path) -> Dict[str, Any]:
    names = ("preregistration.json", "metrics.jsonl", "selection.json", "heldout_eval.json", "heldout_rows.jsonl", "verdict.json", "native_parity.json")
    paths = {n: run / n for n in names}
    selection, report, verdict, parity = (json.loads(paths[n].read_text(encoding="utf-8")) for n in ("selection.json", "heldout_eval.json", "verdict.json", "native_parity.json"))
    flat = read_rows(paths["heldout_rows.jsonl"])
    registration, rows = check_verdict(run, flat), group_rows(flat)
    compared = check_report(report, rows)
    config = registration["plan"]["config"]
    checkpoints = {report["checkpoint"]["sha256"], selection["checkpoint_sha256"], parity["checkpoint"]["sha256"]}
    if len(checkpoints) != 1:
        raise ValueError(f"the reports belong to different checkpoints: {checkpoints}")
    if {k: v for k, v in report["selection_rules"].items() if k != "source"} != selection["rules"]:
        raise ValueError("the test was scored with other rules than those of selection.json")
    pairs = {
        KNOWN: {"model_selected": REGISTERED, "model_recombined": REGISTERED[:3]},
        NEW_STRUCTURE: {"model_selected": REGISTERED[:3], "model_recombined": REGISTERED[:3]},
    }
    out = {
        "registration": {k: registration[k] for k in ("sha256", "registered_at_utc", "gates", "negative_result")}
        | {"question": registration["plan"]["question"], "selection_rule": registration["plan"]["selection_rule"], "evaluation": registration["plan"]["evaluation"]},
        "training": {"experiment": config["experiment_name"], "seed": registration["plan"]["seed"], "datasets": [d for d, _ in registration["plan"]["datasets"]],
                     "num_parameters": report["checkpoint"]["num_parameters"], "checkpoint_step": report["checkpoint"]["step"],
                     "model": config["model"], "settings": config["training"],
                     "log": training_log(paths["metrics.jsonl"], report["checkpoint"]["step"])},
        "verdict": {k: verdict[k] for k in ("gates", "met", "negative_results", "not_judged")},
        "scoring": {"evaluated_at_utc": report["evaluated_at_utc"], "decoding": report["decoding"], "split": report["split"], "selection": report["selection"],
                    "selection_rules": selection["rules"], "validation_records": selection["num_validation_records"],
                    "recovered_by_any_hypothesis_on_validation": selection["recovered_by_any_hypothesis"], "counts_compared_with_the_report": compared},
        "results": {tier: {m: parts(r, all_metrics, whole=True) for m, r in sorted(methods.items())} for tier, methods in rows.items()},
        "pairs": {tier: {a: {b: paired(rows, tier, a, b) for b in others} for a, others in p.items()} for tier, p in pairs.items()},
        "sr_bench": bench(report["sr_bench"]),
        "native_parity": parity,
        "checkpoint": report["checkpoint"],
    }
    out["post_hoc"] = post_hoc(rows, lists, paths)
    out["post_hoc"]["distance_from_training"] = distance_from_training(rows, audit, sha256(paths["heldout_rows.jsonl"]))
    out["sha256"] = {n: sha256(p) for n, p in paths.items()} | {f"lists/{n}": sha256(lists / n) for n in ("tuning.json", "lists.json", "lists_rows.jsonl")} | {"audit.json": sha256(audit)}
    return out


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--run", type=Path, required=True)
    p.add_argument("--lists", type=Path, required=True)
    p.add_argument("--audit", type=Path, required=True)
    p.add_argument("--commit", required=True, help="Commit of the repository that notebook 10 ran.")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    result = {
        "schema": "cartesian.implicate_v3_physics.v1",
        "description": "Registered training run implicate_v3_physics_identifiable: gates, verdict, held-out scores and, apart from them, post hoc "
                       "comparisons with stronger closed lists. Fields: scripts/implicate_v3_heldout.py. Metrics: research-ai/cartesian_ai/scoring.py.",
        "commands": [
            "research-ai/notebooks/10_l4_physics_identifiable_v3.ipynb",
            "python3 research-ai/cartesian_ai/trajectory_list.py --vault-root VAULT --split RUN/heldout_eval.json --selection RUN/selection.json "
            "--tune --out LISTS/tuning.json",
            "python3 research-ai/cartesian_ai/trajectory_list.py --vault-root VAULT --split RUN/heldout_eval.json --selection RUN/selection.json "
            "--rows RUN/heldout_rows.jsonl --out LISTS/lists.json --rows-out LISTS/lists_rows.jsonl",
            "python3 research-ai/cartesian_ai/split_audit.py --vault-root VAULT --split RUN/heldout_eval.json --rows RUN/heldout_rows.jsonl --out AUDIT",
            "python3 scripts/implicate_v3_heldout.py --run RUN --lists LISTS --audit AUDIT --commit COMMIT --out benchmarks/results/implicate_v3_physics.json",
        ],
        "run": {"repository_commit": args.commit, "gpu": "NVIDIA L4 (Google Colab)"},
        **collect(args.run, args.lists, args.audit),
    }
    args.out.write_text(dump(result) + "\n", encoding="utf-8")
    print(f"{args.out}: {args.out.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
