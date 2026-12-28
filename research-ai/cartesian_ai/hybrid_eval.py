"""Development records, tuning and gates of the hybrid method. No record of a scored test tier is read here.

    hybrid_eval.py develop  --table table.pkl --out development.jsonl
    hybrid_eval.py tune     --table table.pkl --records development.jsonl --out tuning.json
    hybrid_eval.py score    --table table.pkl --rules tuning.json --records validation.jsonl [--withheld] \\
                            [--hypotheses hypotheses.jsonl --weight W] --rows-out rows.jsonl --out report.json
    hybrid_eval.py closed   --records validation.jsonl --corpus VAULT/datasets/math_v1_200k --out closed.json
    hybrid_eval.py weigh    --table table.pkl --rules tuning.json --records validation.jsonl --hypotheses hypotheses.jsonl --out weight.json

Two ways of scoring constants, both with the structure of the true law as a condition:

  recovered       the mark of `scoring.score_prediction`: the constants are written with four digits and refitted by the
                  common refit, which for trajectories is the regression p^2/2 = E - V(q). On noisy trajectories it
                  rejects right answers whose own constants were good
  recovered_own   the constants of the method, as they are: R^2 >= 0.999 against the true law, for curves an RMS distance of
                  at most 1e-3

`--withheld` scores every record with a state in which its own structure was left out of the training part. `weigh` chooses the
weight of the network's hypotheses (decode_hypotheses.py) on validation records; the weight 0, which ignores them, is in its grid
and is always reported. `closed` runs closed_list.py with its published rule on the functions, derivatives and curves among the
records, trained on the training part of the same corpus: the earlier method without a network, for comparison.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import multiprocessing
import pickle
import random
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

_RESEARCH_AI_ROOT = Path(__file__).resolve().parent.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai import data_factory as df  # noqa: E402
from cartesian_ai.canonical import canonical_form, is_equation_record  # noqa: E402
from cartesian_ai.data_factory import Binary, Const, Expr, Unary, Var, parse_prefix_ids, verify_grammar_sequence  # noqa: E402
from cartesian_ai.decode_hypotheses import check_run, input_id, read_hypotheses  # noqa: E402
from cartesian_ai.hybrid import (  # noqa: E402
    KINDS,
    WEIGHT_OF_PROPOSALS,
    Result,
    Rule,
    State,
    measured_points,
    problem_of_record,
    rank,
    tree_of,
)
from cartesian_ai.hybrid_state import RULES, build_state, structure_key  # noqa: E402
from cartesian_ai.physics_data import NOISE_LEVELS, generate_physics_sample  # noqa: E402
from cartesian_ai.scoring import (  # noqa: E402
    CURVE_THRESHOLD,
    R2_THRESHOLD,
    _curve_distances,
    encode_expression,
    law_r2,
    reconstruct_field,
    record_kind,
    score_prediction,
)
from cartesian_ai.splits import target_hash  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

DEVELOPMENT_SEED = 20261229
KNOWN_SYSTEMS = ("harmonic", "duffing", "double_well", "pendulum", "composite_potential", "heat", "heat_decay", "advection_diffusion",
                 "wave", "damped_wave", "burgers", "fisher_kpp", "allen_cahn", "composite_field")
MATH_TYPES = ("explicit_1d", "symbolic_diff", "implicit_2d")

GRID_UNSEEN = (0.05, 0.1, 0.2, 0.3, 0.4, 0.5)
GRID_LAM = (0.5, 1.0)
GRID_KAPPA = {"trajectory": (1.0,)}
GRID_KAPPA_OTHERS = (1.0, 2.0, 3.0, 5.0, 8.0)
GRID_WEIGHT = (0.0, 0.1, 0.25, 0.5, 0.75)
TOLERATED = 0.01  # share of known records that a cell may lose against the best cell


# ---------------------------------------------------------------------------
# New records
# ---------------------------------------------------------------------------


def draw_record(sample_type: str, seed: int, index: int, tok: CartesianMathTokenizer) -> Dict[str, Any]:
    """Record `index` of a type under a seed, from the generators of the registered run."""
    rng = random.Random(f"hybrid-records:{seed}:{sample_type}:{index}")
    if sample_type in MATH_TYPES:
        if sample_type == "implicit_2d":
            return df.generate_implicit_2d_sample(index, rng, tok)
        make = df.generate_explicit_1d_sample if sample_type == "explicit_1d" else df.generate_symbolic_diff_sample
        return make(index, rng, tok, disambiguate_tasks=True)
    noise = NOISE_LEVELS[rng.randrange(len(NOISE_LEVELS))]
    return generate_physics_sample(index, rng, tok, sample_type[len("phys_"):], noise)


def structure_of(rec: Dict[str, Any], tok: CartesianMathTokenizer) -> str:
    """Name of the structure of the true law, as in the table of the training part; "" if the engine has no such term."""
    try:
        return structure_key(record_kind(rec), parse_prefix_ids(rec["token_ids"], tok))[0]
    except ValueError:
        return ""


def new_records(sample_type: str, seed: int, count: int, wanted: Callable[[Dict[str, Any]], bool], used: set,
                tok: CartesianMathTokenizer) -> List[Dict[str, Any]]:
    """`count` records with distinct targets that are not in `used`; `used` grows by their target hashes."""
    out: List[Dict[str, Any]] = []
    for index in range(400 * count):
        if len(out) == count:
            break
        rec = draw_record(sample_type, seed, index, tok)
        h = target_hash(rec, tok)
        if h not in used and wanted(rec):
            used.add(h)
            out.append(rec)
    if len(out) < count:
        raise RuntimeError(f"only {len(out)} of {count} records of type {sample_type}")
    return out


def development_records(stored: Dict[str, Any], per_type: int, tok: CartesianMathTokenizer) -> List[Dict[str, Any]]:
    table, used, out = stored["table"], set(stored["targets"]), []
    for st in [f"phys_{s}" for s in KNOWN_SYSTEMS] + list(MATH_TYPES):
        out += new_records(st, DEVELOPMENT_SEED, per_type, lambda r: structure_of(r, tok) in table[record_kind(r)], used, tok)
    return out


#: Laws of measured pairs: ranges of the constants and the law in prefix form; x runs over (0, 4], for the bell over [-4, 4].
MEASURED_LAWS: Dict[str, Tuple[Tuple[Tuple[float, float], ...], str]] = {
    "line": (((-2, 2), (-2, 2)), "+ * a x b"),
    "inverse": (((0.5, 4),), "/ a x"),
    "power": (((0.5, 3), (-2.5, 2.5)), "* a exp * b ln x"),
    "decay": (((0.5, 3), (-2, -0.4)), "* a exp * b x"),
    "decay to a level": (((0.5, 3), (-2, -0.4), (-1, 1)), "+ * a exp * b x c"),
    "saturation": (((0.5, 3), (0.3, 3)), "/ * a x + x b"),
    "logarithm": (((0.3, 2), (-1, 1)), "+ * a ln x b"),
    "root": (((0.5, 2), (-1, 1)), "+ * a sqrt x b"),
    "parabola": (((-1.5, 1.5), (-2, 2), (-2, 2)), "+ + * a sq x * b x c"),
    "sine": (((0.5, 3), (0.8, 3), (-1.5, 1.5), (-1, 1)), "+ * a sin + * b x c d"),
    "damped sine": (((0.8, 3), (-0.8, -0.15), (1.5, 4)), "* * a exp * b x sin * c x"),
    "bell": (((0.7, 3), (-1.5, -0.3), (-1, 1)), "+ * a exp * b sq x c"),
}


def _prefix(text: str, constants: Sequence[float]) -> Expr:
    words = iter(text.split())

    def read() -> Expr:
        w = next(words)
        if w in "+*/":
            return Binary(w, read(), read())
        if w in "abcd":
            return Const(constants["abcd".index(w)])
        return Var("x") if w == "x" else Unary(w, read())

    return read()


def measured_problem(index: int, seed: int = DEVELOPMENT_SEED) -> Dict[str, Any]:
    """Pairs with noise, random spacing and units that differ by up to six orders of magnitude, with the law behind them."""
    rng = random.Random(f"hybrid-measured:{seed}:{index}")
    name = list(MEASURED_LAWS)[index % len(MEASURED_LAWS)]
    ranges, text = MEASURED_LAWS[name]
    n, noise, sx, sy = rng.choice((12, 20, 35, 60)), rng.choice((0.0, 0.005, 0.01, 0.03)), 10 ** rng.uniform(-3, 3), 10 ** rng.uniform(-3, 3)
    while True:
        c = [rng.uniform(lo, hi) for lo, hi in ranges]
        if min(abs(v) for v in c) > 0.15:
            break
    law = _prefix(text, c)
    x = [rng.uniform(-4, 4) if name == "bell" else rng.uniform(0.1, 4) for _ in range(n)]
    clean = [law.eval_scalar(v) for v in x]
    mean = sum(clean) / n
    sigma = noise * math.sqrt(sum((v - mean) ** 2 for v in clean) / n)
    y = [float(f"{(v + rng.gauss(0.0, sigma)) * sy:.6g}") for v in clean]
    known = noise > 0.0 and rng.random() < 0.4
    return {"id": f"measured_{index:04d}", "law": name, "noise_level": noise, "structure": tree_of(law, False)[0].name, "x": [float(f"{v * sx:.6g}") for v in x],
            "y": y, "sigma": [sigma * sy] * n if known else None, "clean": [v * sy for v in clean]}


def _measured_one(index: int) -> Dict[str, Any]:
    """{cell: (first law right, right law among those not separated, fit agrees with the law)} for one set of pairs."""
    m = measured_problem(index, _CONTEXT["seed"])
    problem = measured_points(m["x"], m["y"], m["sigma"])
    cells, cache = {}, {}
    mean = sum(m["clean"]) / len(m["clean"])
    total = sum((v - mean) ** 2 for v in m["clean"])
    positive = min(m["x"]) > 0.0  # then |x| is x
    plain = lambda name: name.replace("C*abs(C*x)", "C*x") if positive else name  # noqa: E731
    for rule in _CONTEXT["cells"]:
        result = rank(problem, _CONTEXT["state"], rule=rule, cache=cache, check=False)
        if not result.ranked:
            cells[tuple(rule)] = (False, False, False)
            continue
        first = result.ranked[0]
        error = sum((first.expression.eval_scalar(x - result.x_offset) - v) ** 2 for x, v in zip(m["x"], m["clean"]))
        cells[tuple(rule)] = (plain(first.structure) == m["structure"], any(plain(r.structure) == m["structure"] for r in result.ranked[: result.close]),
                              error <= max(0.001, m["noise_level"] ** 2) * total)
    return {"law": m["law"], "noise_level": m["noise_level"], "cells": cells}


def tune_measured(stored: Dict[str, Any], count: int, workers: int, seed: int = DEVELOPMENT_SEED, only: Optional[Rule] = None) -> Dict[str, Any]:
    """The rule for measured pairs: most right first laws; ties: smaller e, then lam and kappa nearest to 1."""
    cells = [only] if only else grid("measured")
    context = {"state": build_state(stored["table"], stored["source"], kinds=("measured",)), "cells": cells, "seed": seed}
    rows = _run(_measured_one, range(count), context, workers, "Measured")
    marks = {r: [sum(m["cells"][tuple(r)][i] for m in rows) for i in range(3)] for r in cells}
    rule = min(cells, key=lambda r: (-marks[r][0], r.unseen, abs(r.lam - 1.0), abs(r.kappa - 1.0)))
    by_law = {law: [sum(m["cells"][tuple(rule)][i] for m in rows if m["law"] == law) for i in range(3)] + [sum(m["law"] == law for m in rows)]
              for law in MEASURED_LAWS}
    names = ("first", "among_not_separated", "values_agree")
    print(f"  measured   {rule} " + ", ".join(f"{n} {v}/{count}" for n, v in zip(names, marks[rule])), flush=True)
    return {"rule": rule._asdict(), "records": count, "seed": seed, **dict(zip(names, marks[rule])),
            "by_law": {k: dict(zip(names + ("n",), v)) for k, v in by_law.items()}, "grid": [{**r._asdict(), **dict(zip(names, marks[r]))} for r in cells]}


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------


def score_own(rec: Dict[str, Any], expr: Expr, tok: CartesianMathTokenizer, field: Any = None) -> Dict[str, Any]:
    """Structure and law with the constants as the method gives them, without rounding and refit."""
    kind, truth = record_kind(rec), parse_prefix_ids(rec["token_ids"], tok)
    equation, free = is_equation_record(rec), kind == "trajectory"
    same = canonical_form(expr, equation, up_to_constant=free).skeleton == canonical_form(truth, equation, up_to_constant=free).skeleton
    if kind == "curve":
        try:
            d = _curve_distances(expr, rec["points"])
            agrees = math.sqrt(sum(v * v for v in d) / len(d)) <= CURVE_THRESHOLD
        except (ValueError, OverflowError):
            agrees = False
    else:
        r2 = law_r2(rec, expr, truth, field)
        agrees = r2 is not None and r2 >= R2_THRESHOLD
    return {"skeleton_own": same, "law_agrees_own": bool(agrees), "recovered_own": bool(same and agrees)}


def score_result(rec: Dict[str, Any], result: Result, tok: CartesianMathTokenizer, field: Any = None) -> Dict[str, Any]:
    """The first law of the list that the tokenizer can write, scored in both ways."""
    row: Dict[str, Any] = {"id": rec["id"], "sample_type": rec["sample_type"], "noise_level": rec.get("noise_level"), "kind": result.kind}
    for r in result.ranked:
        try:
            ids = encode_expression(r.expression, rec["task"], tok)
        except ValueError:  # a constant outside the range of the tokenizer
            continue
        scored = score_prediction(rec, ids, tok, field)
        row.update({k: scored[k] for k in ("skeleton_match", "recovered", "r2_refined", "curve_distance_refined")})
        row.update(score_own(rec, r.expression, tok, field), structure=r.structure, origin=r.origin, j=round(r.j, 3), misfit=r.misfit)
        break
    else:
        row.update(skeleton_match=False, recovered=False, skeleton_own=False, law_agrees_own=False, recovered_own=False, structure=None)
    row.update(close=result.close, fitted=result.fitted)
    return row


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------

_CONTEXT: Dict[str, Any] = {}


def _state_for(rec: Dict[str, Any], withheld: bool, rules: Dict[str, Rule]) -> State:
    """The state for a record; with `withheld` its own structure is left out. States are kept per structure."""
    kind = record_kind(rec)
    key = (kind, structure_of(rec, _CONTEXT["tok"]) if withheld else "")
    states = _CONTEXT.setdefault("states", {})
    if key not in states:
        if len(states) > 60:
            states.clear()
        stored = _CONTEXT["stored"]
        states[key] = build_state(stored["table"], stored["source"], rules, key if withheld else None, (kind,))
    return states[key]


def load_proposals(path: Path, records: Sequence[Dict[str, Any]], tok: CartesianMathTokenizer, other_weights: bool = False) -> Dict[str, List[Tuple[float, Expr]]]:
    """identifier of a record -> [(log-probability, law)]; every record needs a line of the network, with the weights of the registered run."""
    header, found = read_hypotheses(path)
    check_run(path, header, other_weights)
    out = {}
    for rec in records:
        key = input_id(rec)
        if key not in found:
            raise ValueError(f"{path} has no hypotheses for {rec['id']}")
        out[rec["id"]] = [(p, parse_prefix_ids(ids, tok)) for p, ids in found[key] if verify_grammar_sequence(ids, tok)]
    return out


def _weigh_one(job: Tuple[int, bool]) -> Dict[str, Any]:
    """{weight: recovered with the own constants} for one record."""
    index, withheld = job
    rec, tok = _CONTEXT["records"][index], _CONTEXT["tok"]
    kind, problem = record_kind(rec), problem_of_record(rec)
    field = reconstruct_field(rec) if kind == "field" else None
    state, cache = _state_for(rec, withheld, _CONTEXT["rules"]), {}
    marks = {}
    for w in GRID_WEIGHT:
        # a structure that only the network names is no candidate at weight 0
        proposals = _CONTEXT["proposals"][rec["id"]] if w else ()
        ranked = rank(problem, state, proposals, w, keep=1, cache=cache, check=False).ranked
        marks[w] = bool(ranked) and score_own(rec, ranked[0].expression, tok, field)["recovered_own"]
    return {"kind": kind, "withheld": withheld, "marks": marks}


def weigh(stored: Dict[str, Any], records: Sequence[Dict[str, Any]], rules: Dict[str, Rule], proposals: Dict[str, Any], workers: int) -> Dict[str, Any]:
    """One weight for all kinds, by the rule of benchmarks/hybrid/selection_rule.json.

    Only the records with all structures in the training part decide. The other count is reported, but a network has seen the
    structures that are withheld from the classical part there, so it would reward memory.
    """
    context = {"stored": stored, "records": records, "rules": {**RULES, **rules}, "proposals": proposals}
    rows = _run(_weigh_one, _jobs(records, (False, True)), context, workers, "Weigh")
    grid = [{"weight": w, "known": sum(r["marks"][w] for r in rows if not r["withheld"]), "withheld": sum(r["marks"][w] for r in rows if r["withheld"])}
            for w in GRID_WEIGHT]
    chosen = min(grid, key=lambda g: (-g["known"], g["weight"]))
    print(f"  weight {chosen['weight']}: known {chosen['known']}, withheld {chosen['withheld']} of {len(records)}; without the network "
          f"{grid[0]['known']} and {grid[0]['withheld']}", flush=True)
    return {"records": len(records), "ids_sha256": ids_digest(records), "weight": chosen["weight"], "grid": grid}


def _score_one(job: Tuple[int, bool]) -> Dict[str, Any]:
    index, withheld = job
    rec, tok = _CONTEXT["records"][index], _CONTEXT["tok"]
    start = time.perf_counter()
    result = rank(problem_of_record(rec), _state_for(rec, withheld, _CONTEXT["rules"]), _CONTEXT["proposals"].get(rec["id"], ()), _CONTEXT["weight"])
    seconds = time.perf_counter() - start
    field = reconstruct_field(rec) if record_kind(rec) == "field" else None
    row = score_result(rec, result, tok, field)
    row.update(withheld=withheld, seconds=round(seconds, 3), laws=[[r.structure, round(r.j, 3)] for r in result.ranked[:5]])
    return row


def _tune_one(job: Tuple[int, bool]) -> Dict[str, Any]:
    """{cell: recovered with the own constants} for one record."""
    index, withheld = job
    rec, tok = _CONTEXT["records"][index], _CONTEXT["tok"]
    kind, problem = record_kind(rec), problem_of_record(rec)
    field = reconstruct_field(rec) if kind == "field" else None
    state = _state_for(rec, withheld, RULES)
    known: Dict[str, bool] = {}
    cells: Dict[Any, bool] = {}
    cache: Dict[Any, Any] = {}
    for rule in grid(kind):
        result = rank(problem, state, rule=rule, keep=1, cache=cache, check=False)
        if not result.ranked:
            cells[tuple(rule)] = False
            continue
        best = result.ranked[0]
        if best.structure not in known:
            known[best.structure] = score_own(rec, best.expression, tok, field)["recovered_own"]
        cells[tuple(rule)] = known[best.structure]
    return {"kind": kind, "withheld": withheld, "cells": cells, "id": rec["id"], "sample_type": rec["sample_type"]}


def grid(kind: str) -> List[Rule]:
    return [Rule(k, lam, e) for k in GRID_KAPPA.get(kind, GRID_KAPPA_OTHERS) for lam in GRID_LAM for e in GRID_UNSEEN]


def choose_rule(known: Dict[Rule, int], withheld: Dict[Rule, int], records: int) -> Rule:
    """The rule of benchmarks/hybrid/selection_rule.json."""
    best = max(known.values())
    allowed = [r for r in known if known[r] >= best - TOLERATED * records]
    return min(allowed, key=lambda r: (-(known[r] + withheld[r]), r.unseen, abs(r.lam - 1.0), abs(r.kappa - 1.0)))


def _run(worker: Callable[[Any], Dict[str, Any]], jobs: Sequence[Any], context: Dict[str, Any], workers: int, label: str) -> List[Dict[str, Any]]:
    global _CONTEXT
    _CONTEXT = {"tok": CartesianMathTokenizer(), "proposals": {}, "weight": 0.5, **context}
    out, started = [], time.time()
    pool = multiprocessing.get_context("fork").Pool(workers) if workers > 1 else None
    for i, row in enumerate(pool.imap(worker, jobs, chunksize=4) if pool else map(worker, jobs)):
        out.append(row)
        if (i + 1) % 100 == 0:
            print(f"[{label}] {i + 1}/{len(jobs)} after {time.time() - started:.0f} s", flush=True)
    if pool:
        pool.close()
    return out


def read_records(path: Path, kinds: Optional[Sequence[str]] = None) -> List[Dict[str, Any]]:
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return [r for r in records if kinds is None or record_kind(r) in kinds]


def _jobs(records: Sequence[Dict[str, Any]], withheld: Iterable[bool]) -> List[Tuple[int, bool]]:
    """Grouped by structure, so that the states of withheld structures are built once."""
    tok = CartesianMathTokenizer()
    order = sorted(range(len(records)), key=lambda i: (record_kind(records[i]), structure_of(records[i], tok), i))
    return [(i, w) for w in withheld for i in order]


def ids_digest(records: Sequence[Dict[str, Any]]) -> str:
    return hashlib.sha256("\n".join(sorted(r["id"] for r in records)).encode()).hexdigest()


def tune(stored: Dict[str, Any], records: Sequence[Dict[str, Any]], workers: int) -> Dict[str, Any]:
    marks = _run(_tune_one, _jobs(records, (False, True)), {"stored": stored, "records": records}, workers, "Tune")
    report: Dict[str, Any] = {"records": len(records), "ids_sha256": ids_digest(records), "kinds": {}}
    for kind in KINDS:
        rows = [m for m in marks if m["kind"] == kind]
        if not rows:
            continue
        count = {w: {r: sum(m["cells"][tuple(r)] for m in rows if m["withheld"] == w) for r in grid(kind)} for w in (False, True)}
        n = sum(not m["withheld"] for m in rows)
        rule = choose_rule(count[False], count[True], n)
        report["kinds"][kind] = {
            "rule": rule._asdict(), "records": n, "known": count[False][rule], "withheld": count[True][rule],
            "grid": [{**r._asdict(), "known": count[False][r], "withheld": count[True][r]} for r in grid(kind)]}
        print(f"  {kind:10} {rule} known {count[False][rule]}/{n}, own structure withheld {count[True][rule]}/{n}", flush=True)
    return report


def closed_list_counts(records: Sequence[Dict[str, Any]], corpus: Path, tok: CartesianMathTokenizer) -> Dict[str, Any]:
    from cartesian_ai.closed_list import METHODS, ClosedList
    from cartesian_ai.splits import TRAIN, SplitConfig, place_record

    cfg = SplitConfig(val_ratio=0.02, test_ratio=0.02)  # of the registered run
    closed = ClosedList((r for r in df.iter_dataset_records(corpus) if place_record(r, cfg, tok).tier == TRAIN), tok)
    out: Dict[str, Any] = {}
    for rec in records:
        kind = record_kind(rec)
        if kind not in ("function", "derivative", "curve"):
            continue
        fits = closed.candidates(rec)
        for name in ("closed_list", "closed_list_constants"):
            m = METHODS[name]
            ids = closed.choose(rec, fits, m.rule, m.type_known, m.constants) or []
            cell = out.setdefault(name, {}).setdefault(kind, {"n": 0, "recovered": 0, "recovered_own": 0})
            cell["n"] += 1
            cell["recovered"] += bool(score_prediction(rec, ids, tok)["recovered"])
            cell["recovered_own"] += bool(ids) and score_own(rec, parse_prefix_ids(ids, tok), tok)["recovered_own"]
    return out


def summary(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for row in rows:
        for group in (row["kind"], row["sample_type"]):
            cell = out.setdefault(group, {"n": 0, "structure": 0, "recovered": 0, "recovered_own": 0, "law_agrees_own": 0, "close_over_1": 0})
            cell["n"] += 1
            for name, key in (("structure", "skeleton_own"), ("recovered", "recovered"), ("recovered_own", "recovered_own"), ("law_agrees_own", "law_agrees_own")):
                cell[name] += bool(row[key])
            cell["close_over_1"] += row["close"] > 1
    return out


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Development records, tuning and gates of the hybrid method.")
    p.add_argument("command", choices=("develop", "tune", "score", "weigh", "closed"))
    p.add_argument("--table", type=Path, default=None, help="Written by hybrid_state.py; needed by all commands but closed.")
    p.add_argument("--corpus", type=Path, default=None, help="closed: the mathematics corpus of the registered run.")
    p.add_argument("--records", type=Path, default=None)
    p.add_argument("--rules", type=Path, default=None)
    p.add_argument("--withheld", action="store_true")
    p.add_argument("--per-type", type=int, default=60)
    p.add_argument("--kinds", default=None, help="Comma-separated; default: all.")
    p.add_argument("--hypotheses", type=Path, default=None, help="Output of decode_hypotheses.py for these records.")
    p.add_argument("--other-weights", action="store_true", help="Accept hypotheses of another network, for a trial.")
    p.add_argument("--weight", type=float, default=WEIGHT_OF_PROPOSALS)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--rows-out", type=Path, default=None)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    kinds = args.kinds.split(",") if args.kinds else None
    if args.command == "closed":
        if args.records is None or args.corpus is None:
            p.error("closed needs --records and --corpus")
        records = read_records(args.records, kinds)
        report = {"ids_sha256": ids_digest(records), "results": closed_list_counts(records, args.corpus, CartesianMathTokenizer())}
        args.out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
        print(json.dumps(report["results"]))
        return 0
    if args.table is None:
        p.error("--table is missing")
    stored = pickle.loads(args.table.read_bytes())
    if args.command == "develop":
        records = development_records(stored, args.per_type, CartesianMathTokenizer())
        args.out.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
        print(f"[Develop] {len(records)} records, ids {ids_digest(records)}")
        return 0
    if args.records is None:
        p.error("--records is missing")
    records = read_records(args.records, kinds)
    rules = RULES
    if args.rules:
        rules = {k: Rule(**v["rule"]) for k, v in json.loads(args.rules.read_text(encoding="utf-8"))["kinds"].items()}
    proposals = load_proposals(args.hypotheses, records, CartesianMathTokenizer(), args.other_weights) if args.hypotheses else {}
    if args.command == "tune":
        report = tune(stored, records, args.workers)
        if kinds is None or "measured" in kinds:
            report["kinds"]["measured"] = tune_measured(stored, 240, args.workers)
    elif args.command == "weigh":
        if not args.hypotheses:
            p.error("weigh needs --hypotheses")
        report = weigh(stored, records, rules, proposals, args.workers)
    else:
        context = {"stored": stored, "records": records, "rules": {**RULES, **rules}, "proposals": proposals, "weight": args.weight}
        rows = _run(_score_one, _jobs(records, (args.withheld,)), context, args.workers, "Score")
        report = {"records": len(records), "ids_sha256": ids_digest(records), "withheld": args.withheld, "weight": args.weight if proposals else 0.0,
                  "rules": {k: r._asdict() for k, r in rules.items()}, "results": summary(rows)}
        if args.rows_out:
            args.rows_out.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        for name, c in report["results"].items():
            print(f"  {name:26} n {c['n']:4} structure {c['structure']:4} recovered {c['recovered']:4} own constants {c['recovered_own']:4} "
                  f"law {c['law_agrees_own']:4} not separated {c['close_over_1']:4}")
    args.out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
