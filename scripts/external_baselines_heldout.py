#!/usr/bin/env python3
"""Collect the exploratory comparison of PySINDy and Operon with the methods of the run implicate_v3.  Standard library only.

    python3 scripts/external_baselines_heldout.py --scored FILE --run DIR --lists DIR --commit COMMIT --out benchmarks/results/external_baselines.json

--scored is what research-ai/cartesian_ai/external_baselines.py score wrote.  --run and --lists are the folders that
scripts/implicate_v3_heldout.py reads; heldout_rows.jsonl and lists_rows.jsonl are used.  The protocol is
benchmarks/external_tools/protocol.json: settings and comparisons, fixed on validation records before a test record was scored.

Every count is taken from the rows, one per record and method.  The program stops if the tools were not scored on exactly the
records of the protocol, if type, noise or truth of a record differ from the stored rows, or if a count of an internal method on
physics records differs from the published file of the run.

  primary                    the comparison fixed as the primary one
  results.TIER.METHOD.PART.METRIC     count, n and 95 % Wilson interval.  A missing or untranslatable answer is a failure in every metric
      PART     physics (methods that answer both kinds), trajectories, fields, functions, derivatives, by_type.TYPE,
               by_noise.LEVEL (physics), trajectories_by_noise.LEVEL, fields_by_noise.LEVEL
      exact, skeleton, recovered, law_agrees   as in scripts/implicate_v3_heldout.py: after the refit common to all methods
      recovered_up_to_phase                    functions and derivatives: a cos(b x + c) and a sin(b x + c) count as one structure
      recovered_own_constants, law_agrees_own_constants    the same marks with the constants that the tool wrote, before the refit
      The methods of the network appear here for functions and derivatives only, on the sample that the tools were scored on
  failures.TIER.METHOD.KIND  the records that are not recovered: no_answer; right_structure, refuted by the law after the refit;
                             other_structure_law_agrees (R^2 >= 0.999); other_structure_law_differs
  constants.TIER.METHOD.KIND median largest relative error of the constants where the structure is right, as written and refitted
  pairs.TIER.METHOD.OTHER.MARK.PART   paired by record: both, only_method, only_other, neither, exact two-sided McNemar p value of
                             the discordant pairs, not adjusted for their number.  pairs_of_the_protocol names those fixed in advance
  by_type_and_noise.TIER.METHOD.TYPE.LEVEL    recovered, law_agrees and n
  post_hoc.agrees_on_twice_the_interval.TIER.METHOD.KIND.{all,not_recovered}    written after the test counts were known.  Functions and
                             derivatives are given on (-4, 4).  Counts the answers whose refitted form, as stored with 4 digits, has
                             R^2 >= 0.999 on (-8, 8), whatever its notation.  The truth in another notation passes; an approximation
                             that is good on the given interval only does not, a very good one may pass, so passing is no proof of identity
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research-ai"))
from implicate_v3_heldout import KNOWN, LISTS, NEW_FAMILY, NEW_STRUCTURE, PRIMARY, group_rows, is_trajectory  # noqa: E402
from released_models_heldout import R2, dump, number, pair, rate, read_rows, recovered, same_law, sha256  # noqa: E402

from cartesian_ai.external_baselines import recovered_up_to_phase  # noqa: E402
from cartesian_ai.external_laws import Node, Untranslatable, infix_node  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "benchmarks" / "external_tools" / "protocol.json"
PUBLISHED = ROOT / "benchmarks" / "results" / "implicate_v3_physics.json"
Row = Dict[str, Any]
Rows = Dict[str, Dict[str, List[Row]]]

#: kinds of records each method of the tools answers
KINDS = {"pysindy": ("fields", "trajectories"), "pysindy_own_rule": ("fields", "trajectories"), "pysindy_energy": ("trajectories",),
         "operon": ("trajectories", "functions", "derivatives"), "operon_own_rule": ("trajectories", "functions", "derivatives")}
PLURAL = {"field": "fields", "trajectory": "trajectories", "function": "functions", "derivative": "derivatives"}
#: internal methods shown for functions and derivatives, on the sample of the tools
SHOWN = ("model", "model_selected", "true_structure_fit")
INTERNAL = ("model_selected", "sparse_regression_ic", "training_structures_ic", "list_prior", PRIMARY)
#: tier -> method -> methods it is paired with, on physics records
PAIRS = {
    KNOWN: {"pysindy": (*INTERNAL, "list_trajectory"), "pysindy_energy": ("sparse_regression_ic", "pysindy"), "operon": (*INTERNAL, "list_trajectory", "pysindy")},
    NEW_STRUCTURE: {"pysindy": (*INTERNAL, "model_recombined", "training_terms_ic", "terms_trajectory_prior"), "pysindy_energy": ("sparse_regression_ic", "pysindy"),
                    "operon": (*INTERNAL, "model_recombined", "terms_trajectory_prior", "pysindy")},
    NEW_FAMILY: {"pysindy": (*INTERNAL, "model_recombined"), "pysindy_energy": ("sparse_regression_ic", "pysindy"), "operon": (*INTERNAL, "pysindy")},
}


def kind(r: Row) -> str:
    known = {"explicit_1d": "functions", "symbolic_diff": "derivatives", "implicit_2d": "curves"}
    return known.get(r["sample_type"]) or ("trajectories" if is_trajectory(r) else "fields")


def up_to_phase(r: Row) -> bool:
    return bool(r["recovered_up_to_phase"]) if "recovered_up_to_phase" in r else recovered_up_to_phase(r)


def own_law(r: Row) -> bool:
    return bool(r["valid"]) and number(r["r2_raw"]) >= R2


METRICS: Dict[str, Callable[[Row], bool]] = {
    "exact": lambda r: bool(r["exact_canonical"]), "skeleton": lambda r: bool(r["skeleton_match"]), "recovered": recovered,
    "recovered_own_constants": lambda r: bool(r["skeleton_match"]) and own_law(r), "law_agrees": same_law, "law_agrees_own_constants": own_law,
}
MARKS = {"recovered": recovered, "law_agrees": same_law}


def metrics(rows: Sequence[Row]) -> Dict[str, Any]:
    out = {name: rate([mark(r) for r in rows]) for name, mark in METRICS.items()}
    if rows and all(kind(r) in ("functions", "derivatives") for r in rows):
        out["recovered_up_to_phase"] = rate([up_to_phase(r) for r in rows])
    return out


def by_noise(rows: Sequence[Row], fn: Callable[[Sequence[Row]], Any]) -> Dict[str, Any]:
    return {f"{v:g}": fn([r for r in rows if r["noise_level"] == v]) for v in sorted({r["noise_level"] for r in rows})}


def parts(rows: Sequence[Row], fn: Callable[[Sequence[Row]], Any]) -> Dict[str, Any]:
    halves = {k: [r for r in rows if kind(r) == k] for k in PLURAL.values()}
    halves = {k: rs for k, rs in halves.items() if rs}
    out: Dict[str, Any] = {}
    if "fields" in halves and "trajectories" in halves:
        physics = [r for r in rows if kind(r) in ("fields", "trajectories")]
        out["physics"], out["by_noise"] = fn(physics), by_noise(physics, fn)
    out.update({k: fn(rs) for k, rs in halves.items()})
    out["by_type"] = {t: fn([r for r in rows if r["sample_type"] == t]) for t in sorted({r["sample_type"] for r in rows})}
    out.update({f"{k}_by_noise": by_noise(rs, fn) for k, rs in halves.items() if k in ("fields", "trajectories")})
    return out


def failures(rows: Sequence[Row]) -> Dict[str, int]:
    wrong = [r for r in rows if not recovered(r)]
    right = [r for r in wrong if r["valid"] and r["skeleton_match"]]
    other = [r for r in wrong if r["valid"] and not r["skeleton_match"]]
    agree = sum(same_law(r) for r in other)
    return {"n": len(rows), "not_recovered": len(wrong), "no_answer": sum(not r["valid"] for r in wrong), "right_structure": len(right),
            "other_structure_law_agrees": agree, "other_structure_law_differs": len(other) - agree}


def constant_errors(rows: Sequence[Row]) -> Dict[str, Any]:
    right = [r for r in rows if r["skeleton_match"]]
    out: Dict[str, Any] = {"right_structure": len(right)}
    for name, key in (("as_written", "coefficient_error_raw"), ("refitted", "coefficient_error_refined")):
        values = [number(r[key]) for r in right if r[key] is not None]
        out[name] = float(f"{statistics.median(values):.3g}") if values else None
    return out


OPERATORS: Dict[str, Callable[..., float]] = {
    "add": lambda *a: sum(a), "sub": lambda a, b: a - b, "mul": lambda *a: math.prod(a), "div": lambda a, b: a / b, "sin": math.sin, "cos": math.cos,
    "exp": math.exp, "log": math.log, "sqrt": math.sqrt, "abs": abs,
}


def value(node: Node, x: float) -> float:
    """NaN outside the domain of the function."""
    if node.op in ("constant", "variable"):
        return x if node.op == "variable" else node.value
    args = [value(a, x) for a in node.args]
    if len(args) == 1 and node.op == "sub":
        return -args[0]
    try:
        return OPERATORS[node.op](*args)
    except (ValueError, OverflowError, ZeroDivisionError):
        return math.nan


def agrees_on_twice_the_interval(r: Row) -> bool:
    text = r.get("refined") or r.get("raw")  # an answer longer than any target is not refitted
    if not r["valid"] or text is None:
        return False
    try:
        truth, answer = infix_node(r["truth"]), infix_node(text)
    except Untranslatable:
        return False
    points = [(value(truth, x), value(answer, x)) for x in (0.08 * i - 7.96 for i in range(200))]  # x = 0 is left out
    points = [(t, a) for t, a in points if math.isfinite(t)]
    mean = sum(t for t, _ in points) / len(points)
    spread = sum((t - mean) ** 2 for t, _ in points)
    return sum((t - a) ** 2 for t, a in points) <= (1 - R2) * spread  # false for NaN


def paired(rows: Rows, tier: str, a: str, b: str, kinds: Sequence[str], marks: Dict[str, Callable[[Row], bool]]) -> Dict[str, Any]:
    left, right = ({r["id"]: r for r in rows[tier][m] if kind(r) in kinds} for m in (a, b))
    if kinds[0] not in ("functions", "derivatives") and set(left) != set(right) or not set(left) <= set(right):
        raise ValueError(f"{tier}: {a} and {b} were not scored on the same records")
    return {name: parts(list(left.values()), lambda rs, mark=mark: pair(left, right, [r["id"] for r in rs], mark)) for name, mark in marks.items()}


def check_records(tools: Rows, stored: Rows, sample: Dict[str, Optional[int]]) -> Dict[str, Any]:
    """The tools must have been scored on the records of the protocol; returns the numbers of records."""
    limit = {PLURAL[k]: n for k, n in sample.items()}
    out: Dict[str, Any] = {}
    if set(tools) != set(stored):
        raise ValueError("the tools were not scored on every tier")
    for tier, methods in stored.items():
        wanted: Dict[str, List[Row]] = {}
        for r in methods["model"]:  # in the order of the target hash within a type
            if kind(r) != "curves":
                wanted.setdefault(r["sample_type"], []).append(r)
        counts: Dict[str, Dict[str, int]] = {}
        for method, kinds in KINDS.items():
            scored = {r["id"]: r for r in tools[tier].get(method, [])}
            expected = {r["id"]: r for rs in wanted.values() if kind(rs[0]) in kinds for r in rs[: limit[kind(rs[0])]]}
            if set(scored) != set(expected) or len(scored) != len(tools[tier].get(method, [])):
                raise ValueError(f"{tier}: {method} was not scored on the records of the protocol")
            for i, r in scored.items():
                if any(r[k] != expected[i][k] for k in ("sample_type", "noise_level", "truth")):
                    raise ValueError(f"{tier} {i}: type, noise or truth differ from the stored rows")
        for rs in wanted.values():
            cell = counts.setdefault(kind(rs[0]), {"scored": 0, "in_the_tier": 0})
            cell["scored"] += len(rs[: limit[kind(rs[0])]])
            cell["in_the_tier"] += len(rs)
        out[tier] = counts
    return out


def check_published(rows: Rows, published: Dict[str, Any]) -> int:
    """Counts of the internal methods must be those of the published file; returns the number of compared counts."""
    compared = 0
    for tier, methods in rows.items():
        for source in (published["results"], published["post_hoc"]["results"]):
            for method, table in source[tier].items():
                for part in ("physics", "trajectories", "fields"):
                    mine = [r for r in methods[method] if kind(r) == part or part == "physics" and kind(r) in ("fields", "trajectories")]
                    for name, mark in MARKS.items():
                        want = (table[part][name]["count"], table[part][name]["n"])
                        if (sum(map(mark, mine)), len(mine)) != want:
                            raise ValueError(f"{tier} {method} {part} {name}: the rows disagree with the published file {want}")
                        compared += 1
    return compared


def setting(cell: Dict[str, Any], which: str, records: int) -> Dict[str, Any]:
    return {k: cell[which][k] for k in ("setting", "kappa")} | {"recovered_on_validation": rate([True] * cell[which]["recovered"] + [False] * (records - cell[which]["recovered"]))}


def collect(scored: Path, run: Path, lists: Path, protocol_path: Path, published_path: Path) -> Dict[str, Any]:
    protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
    tools = group_rows([row for record in read_rows(scored) for row in record["rows"]])
    rows = group_rows(read_rows(run / "heldout_rows.jsonl"))
    extra = group_rows(read_rows(lists / "lists_rows.jsonl"))
    records = check_records(tools, rows, protocol["sample_per_type"])
    for tier, methods in rows.items():
        for name, fallback in LISTS.items():
            methods[name] = [r for r in methods[fallback] if not is_trajectory(r)] + extra[tier][name]
    compared = check_published(rows, json.loads(published_path.read_text(encoding="utf-8")))

    results: Dict[str, Any] = {}
    for tier, methods in tools.items():
        mine = {m: list(rs) for m, rs in methods.items()}
        ids = {r["id"] for r in methods["operon"] if kind(r) in ("functions", "derivatives")}
        mine.update({m: [r for r in rows[tier][m] if r["id"] in ids] for m in SHOWN})
        results[tier] = {m: parts(rs, metrics) for m, rs in mine.items()}
        rows[tier].update(methods)
    kinds = tuple(PLURAL.values())
    wider: Dict[str, Any] = {}
    for tier, methods in tools.items():
        ids = {r["id"] for r in methods["operon"]}
        answers = {**{m: methods[m] for m in ("operon", "operon_own_rule")}, **{m: rows[tier][m] for m in SHOWN}}
        wider[tier] = {m: {k: {"all": rate([agrees_on_twice_the_interval(r) for r in rs]),
                               "not_recovered": rate([agrees_on_twice_the_interval(r) for r in rs if not recovered(r)]) if not all(map(recovered, rs)) else None}
                           for k in ("functions", "derivatives") for rs in [[r for r in all_rows if kind(r) == k and r["id"] in ids]] if rs}
                       for m, all_rows in answers.items()}

    def split(fn: Callable[[Sequence[Row]], Any]) -> Dict[str, Any]:
        return {tier: {m: {k: fn(rs) for k in kinds for rs in [[r for r in rows_ if kind(r) == k]] if rs} for m, rows_ in methods.items()} for tier, methods in tools.items()}

    pairs: Dict[str, Any] = {}
    for tier, by_method in PAIRS.items():
        pairs[tier] = {a: {b: paired(rows, tier, a, b, [k for k in ("fields", "trajectories") if k in KINDS[a]], MARKS) for b in others}
                       for a, others in by_method.items()}
        symbolic = [k for k in ("functions", "derivatives") if any(kind(r) == k for r in tools[tier]["operon"])]
        pairs[tier]["operon_on_functions_and_derivatives"] = {
            "model_selected": paired(rows, tier, "operon", "model_selected", symbolic, {"recovered_up_to_phase": up_to_phase, **MARKS})}
    main = protocol["primary_comparison"]
    if (main["method"], main["against"], main["tier"], main["records"], main["mark"]) != ("pysindy", "model_selected", KNOWN, "physics", "recovered"):
        raise ValueError("the protocol has another primary comparison")
    physics = [r for r in rows[KNOWN]["model_selected"] if kind(r) in ("fields", "trajectories")]
    return {
        "status": protocol["status"],
        "protocol": {
            "file": "benchmarks/external_tools/protocol.json", "code_sha256": protocol["code_sha256"],
            **{k: protocol[k] for k in ("tools", "not_compared", "input", "methods", "knowledge", "sample", "statistics")},
            "settings": {tool: {PLURAL[k]: {which: setting(cell, which, cell["records"]) for which in ("chosen", "own_rule", "energy") if cell.get(which)}
                                for k, cell in by_kind.items()} for tool, by_kind in protocol["settings"].items()},
        },
        "records": records,
        "internal_counts_compared_with_the_published_file": compared,
        "primary": {**main, "pysindy": results[KNOWN]["pysindy"]["physics"]["recovered"], "model_selected": rate([recovered(r) for r in physics]),
                    "pair": pairs[KNOWN]["pysindy"]["model_selected"]["recovered"]["physics"]},
        "results": results, "failures": split(failures), "constants": split(constant_errors),
        "pairs_of_the_protocol": protocol["secondary_comparisons"], "pairs": pairs,
        "by_type_and_noise": {tier: {m: {t: by_noise([r for r in rs if r["sample_type"] == t], lambda at: {k: sum(map(mark, at)) for k, mark in MARKS.items()} | {"n": len(at)})
                                         for t in sorted({r["sample_type"] for r in rs if kind(r) in ("fields", "trajectories")})} for m, rs in methods.items()}
                              for tier, methods in tools.items()},
        "post_hoc": {"status": "written after the test counts of the tools were known; not among the marks of the protocol", "agrees_on_twice_the_interval": wider},
        "sha256": {"protocol.json": sha256(protocol_path), "scored rows": sha256(scored), "heldout_rows.jsonl": sha256(run / "heldout_rows.jsonl"),
                   "lists/lists_rows.jsonl": sha256(lists / "lists_rows.jsonl"), "implicate_v3_physics.json": sha256(published_path)},
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--scored", type=Path, required=True)
    p.add_argument("--run", type=Path, required=True)
    p.add_argument("--lists", type=Path, required=True)
    p.add_argument("--commit", required=True, help="Commit of the repository that scored the tools.")
    p.add_argument("--protocol", type=Path, default=PROTOCOL)
    p.add_argument("--published", type=Path, default=PUBLISHED, help="Published file of the run, to check the counts of the internal methods.")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    result = {
        "schema": "cartesian.external_baselines.v1",
        "description": "Exploratory comparison of PySINDy and Operon with the methods of the registered run implicate_v3 on the same held-out records and with "
                       "the same scoring. The records had been scored for that run before; no gate or verdict changes. Fields: scripts/external_baselines_heldout.py.",
        "commands": [
            "python3 research-ai/cartesian_ai/external_baselines.py score --protocol benchmarks/external_tools/protocol.json --vault-root VAULT "
            "--split RUN/heldout_eval.json --rows RUN/heldout_rows.jsonl --out SCORED",
            "python3 scripts/external_baselines_heldout.py --scored SCORED --run RUN --lists LISTS --commit COMMIT --out benchmarks/results/external_baselines.json",
        ],
        "repository_commit": args.commit,
        **collect(args.scored, args.run, args.lists, args.protocol, args.published),
    }
    args.out.write_text(dump(result) + "\n", encoding="utf-8")
    print(f"{args.out}: {args.out.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
