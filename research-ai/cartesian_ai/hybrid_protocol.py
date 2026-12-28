"""The new test of the hybrid method: answers from inputs alone, and one judgement under a registered protocol.

    hybrid_protocol.py answer --inputs inputs.jsonl --state hybrid_state.txt --out answers_classical.jsonl
    hybrid_protocol.py answer --inputs inputs.jsonl --state hybrid_state.txt --hypotheses h.jsonl --weight W --out answers_hybrid.jsonl
    hybrid_protocol.py answer --inputs inputs.jsonl --hypotheses h.jsonl --out answers_network.jsonl
    hybrid_protocol.py judge  --protocol protocol.json --folder FOLDER --answers hybrid=... classical=... --out result.json

`answer` reads the exported inputs, which hold no law, type or group; the kind of a record follows from its task token. The third form
is the network alone: the hypothesis that `reranking.choose` takes under the rule of the registered run.

`judge` opens the laws. It works once, and only if the protocol has the status "registered" and the checksums of the records, the state
and the code are those of the protocol. With a draft it stops. Two marks are computed for every answer: `recovered_own` with the
constants of the method and `recovered` after the common refit (hybrid_eval.py). A missing answer counts as a failure.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import multiprocessing
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

_RESEARCH_AI_ROOT = Path(__file__).resolve().parent.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai.data_factory import Binary, Const, Expr, Unary, Var, parse_prefix_ids, sha256_file, verify_grammar_sequence  # noqa: E402
from cartesian_ai.decode_hypotheses import read_hypotheses, read_inputs  # noqa: E402
from cartesian_ai.evaluate import wilson_interval  # noqa: E402
from cartesian_ai.prereg import mcnemar_p  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

#: task token -> a sample type of this kind, for the functions that ask for one
TYPE_OF_TASK = {"<TASK:DATA_REG>": "explicit_1d", "<TASK:SYMBOLIC_DIFF>": "symbolic_diff", "<TASK:IMPLICIT_2D>": "implicit_2d",
                "<TASK:PDE_DISCOVER>": "phys_field", "<TASK:LAGRANGIAN>": "phys_trajectory"}
MARKS = ("recovered_own", "recovered")


def to_list(e: Expr) -> Any:
    if isinstance(e, Const):
        return float(e.value)
    if isinstance(e, Var):
        return e.name
    if isinstance(e, Unary):
        return [e.op, to_list(e.arg)]
    assert isinstance(e, Binary)
    return [e.op, to_list(e.left), to_list(e.right)]


def from_list(v: Any) -> Expr:
    if isinstance(v, (int, float)):
        return Const(float(v))
    if isinstance(v, str):
        return Var(v)
    return Unary(v[0], from_list(v[1])) if len(v) == 2 else Binary(v[0], from_list(v[1]), from_list(v[2]))


def with_type(row: Dict[str, Any]) -> Dict[str, Any]:
    """An input as a record without a label."""
    return {**row, "sample_type": TYPE_OF_TASK[row["task"]], "target_is_equation": row["task"] == "<TASK:PDE_DISCOVER>"}


_CONTEXT: Dict[str, Any] = {}


def _answer(index: int) -> Dict[str, Any]:
    from cartesian_ai.hybrid import problem_of_record, rank

    rec, state, hypotheses, tok = with_type(_CONTEXT["inputs"][index]), _CONTEXT["state"], _CONTEXT["hypotheses"], _CONTEXT["tok"]
    laws: List[Any] = []
    if state is None:
        from cartesian_ai.reranking import choose, describe

        rule = _CONTEXT["rule"]
        best = choose(rec, describe(rec, hypotheses[rec["id"]][: rule.beam_size], tok), rule)
        if verify_grammar_sequence(best.ids, tok):
            laws = [to_list(parse_prefix_ids(best.ids, tok))]
        return {"id": rec["id"], "laws": laws}
    pairs = [(p, parse_prefix_ids(ids, tok)) for p, ids in hypotheses[rec["id"]] if verify_grammar_sequence(ids, tok)] if hypotheses else ()
    result = rank(problem_of_record(rec), state, pairs, _CONTEXT["weight"], keep=5)
    return {"id": rec["id"], "laws": [to_list(r.expression) for r in result.ranked], "scores": [round(r.j, 4) for r in result.ranked],
            "structures": [r.structure for r in result.ranked], "origins": [r.origin for r in result.ranked], "close": result.close}


def answer(inputs: Path, out: Path, state: Optional[Path], hypotheses: Optional[Path], weight: float, workers: int = 1) -> int:
    from cartesian_ai.reranking import SelectionRule

    global _CONTEXT
    rows = read_inputs(inputs)
    found = read_hypotheses(hypotheses)[1] if hypotheses else {}
    if hypotheses and set(found) != {r["id"] for r in rows}:
        raise ValueError(f"{hypotheses} does not belong to {inputs}, or is not finished")
    if state is None and not hypotheses:
        raise ValueError("give a state, hypotheses, or both")
    trained = None
    if state is not None:
        from cartesian_ai.hybrid import read_state

        trained = read_state(state)
    # the selection rule of implicate_v3, chosen on validation records before its test
    _CONTEXT = {"inputs": rows, "state": trained, "hypotheses": found, "weight": weight, "tok": CartesianMathTokenizer(),
                "rule": SelectionRule(beam_size=5, kappa=1.0, lam=1.0, floor=1e-9)}
    pool = multiprocessing.get_context("fork").Pool(workers) if workers > 1 else None
    with out.open("w", encoding="utf-8", newline="\n") as f:
        for i, row in enumerate(pool.imap(_answer, range(len(rows)), chunksize=4) if pool else map(_answer, range(len(rows))), 1):
            f.write(json.dumps(row) + "\n")
            if i % 200 == 0:
                print(f"[Answer] {i}/{len(rows)}", flush=True)
    if pool:
        pool.close()
    return len(rows)


# ---------------------------------------------------------------------------
# Judgement
# ---------------------------------------------------------------------------


def score_answer(rec: Dict[str, Any], laws: Sequence[Any], tok: CartesianMathTokenizer) -> Dict[str, bool]:
    """Both marks of the first law; a constant that the tokenizer cannot write fails the common refit only."""
    from cartesian_ai.hybrid_eval import score_own
    from cartesian_ai.scoring import encode_expression, score_prediction

    if not laws:
        return dict.fromkeys(MARKS, False)
    law = from_list(laws[0])
    marks = {"recovered_own": bool(score_own(rec, law, tok)["recovered_own"]), "recovered": False}
    try:
        marks["recovered"] = bool(score_prediction(rec, encode_expression(law, rec["task"], tok), tok)["recovered"])
    except ValueError:
        pass
    return marks


def holm(p_values: Dict[str, float]) -> Dict[str, float]:
    """Adjusted p values of a family of comparisons."""
    out, largest = {}, 0.0
    for i, (name, p) in enumerate(sorted(p_values.items(), key=lambda t: (t[1], t[0]))):
        largest = max(largest, min(1.0, (len(p_values) - i) * p))
        out[name] = largest
    return out


def compared(rows: Sequence[Dict[str, Any]], spec: Dict[str, Any]) -> Dict[str, Any]:
    """Paired comparison of two methods on the records that `spec` selects."""
    chosen = [r for r in rows if selected(r, spec)]
    a, b = spec["method"], spec["against"]
    first, second = ([bool(r["marks"][m][spec["mark"]]) for r in chosen] for m in (a, b))
    only_a, only_b = sum(x and not y for x, y in zip(first, second)), sum(y and not x for x, y in zip(first, second))
    n = len(chosen)
    return {"n": n, a: sum(first), b: sum(second), "only_" + a: only_a, "only_" + b: only_b, "p": mcnemar_p(only_a, only_b),
            "points": 100.0 * (sum(first) - sum(second)) / n if n else math.nan}


def selected(row: Dict[str, Any], spec: Dict[str, Any]) -> bool:
    return all(row[key] in spec[name] for name, key in (("groups", "group"), ("kinds", "kind"), ("sample_types", "sample_type")) if name in spec)


def verdict(rows: Sequence[Dict[str, Any]], protocol: Dict[str, Any]) -> Dict[str, Any]:
    """Primary comparison, corrected secondary ones, and the criteria without a comparison."""
    primary = compared(rows, protocol["primary"])
    alpha = protocol["alpha"]
    primary["met"] = bool(primary["p"] < alpha and primary["points"] >= protocol["primary"]["at_least_points"])
    secondary = {s["id"]: compared(rows, s) for s in protocol["secondary"]}
    for name, p in holm({k: v["p"] for k, v in secondary.items()}).items():
        spec = next(s for s in protocol["secondary"] if s["id"] == name)
        secondary[name].update(p_holm=p, difference_shown=bool(p < alpha), in_the_expected_direction=secondary[name][spec["method"]] > secondary[name][spec["against"]])
    criteria = {}
    for c in protocol["criteria"]:
        chosen = [r for r in rows if selected(r, c)]
        count = sum(bool(r["marks"][c["method"]][c["mark"]]) for r in chosen)
        criteria[c["id"]] = {"count": count, "n": len(chosen), "interval_95": wilson_interval(count, len(chosen)), "at_least": c["at_least"],
                             "met": bool(chosen) and count >= c["at_least"] * len(chosen)}
    return {"primary": primary, "secondary": secondary, "criteria": criteria}


def tables(rows: Sequence[Dict[str, Any]], methods: Sequence[str]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for r in rows:
        for cell in (f"{r['group']}/{r['kind']}", f"{r['group']}/{r['sample_type']}"):
            c = out.setdefault(cell, {"n": 0, **{m: dict.fromkeys(MARKS, 0) for m in methods}})
            c["n"] += 1
            for m in methods:
                for mark in MARKS:
                    c[m][mark] += bool(r["marks"][m][mark])
    return out


def check_protocol(protocol: Dict[str, Any], folder: Path, repository: Path) -> None:
    """ValueError unless this protocol may be used now, with these files."""
    if protocol.get("status") != "registered":
        raise ValueError(f"the protocol has the status {protocol.get('status')!r}. Only a registered protocol may open the answers.")
    for name, digest in protocol["records"]["files"].items():
        if sha256_file(folder / name) != digest:
            raise ValueError(f"{folder / name} is not the file of the protocol")
    for name, digest in protocol["code_sha256"].items():
        if sha256_file(repository / name) != digest:
            raise ValueError(f"{name} has changed since the registration")


def judge(protocol_path: Path, folder: Path, answers: Dict[str, Path], out: Path) -> Dict[str, Any]:
    from cartesian_ai.scoring import record_kind

    protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
    check_protocol(protocol, folder, Path(__file__).resolve().parents[2])
    if out.exists():
        raise ValueError(f"{out} exists: these records have been judged, and this happens once")
    needed = {m for s in [protocol["primary"], *protocol["secondary"]] for m in (s["method"], s["against"])} | {c["method"] for c in protocol["criteria"]}
    if set(answers) != needed:
        raise ValueError(f"the protocol needs answers of exactly {sorted(needed)}")
    tok = CartesianMathTokenizer()
    lines = {name: [json.loads(line) for line in (folder / name).read_text(encoding="utf-8").splitlines()] for name in protocol["records"]["files"]}
    given = {m: {r["id"]: r["laws"] for r in map(json.loads, path.read_text(encoding="utf-8").splitlines())} for m, path in answers.items()}
    inputs = {r["id"]: r for r in lines["inputs.jsonl"]}
    metadata = {r["id"]: r for r in lines["metadata.jsonl"]}
    rows = []
    for law in lines["answers.jsonl"]:
        rec = {**inputs[law["id"]], **law}
        rows.append({"id": rec["id"], "group": metadata[rec["id"]]["group"], "sample_type": rec["sample_type"], "kind": record_kind(rec),
                     "noise_level": metadata[rec["id"]]["noise_level"], "marks": {m: score_answer(rec, a.get(rec["id"], []), tok) for m, a in given.items()}})
    result = {"protocol_sha256": sha256_file(protocol_path), "answers_sha256": {m: sha256_file(p) for m, p in answers.items()},
              "judged_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(), **verdict(rows, protocol), "counts": tables(rows, sorted(answers)), "rows": rows}
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    return result


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Answers and judgement for the new test of the hybrid method.")
    sub = p.add_subparsers(dest="command", required=True)
    a = sub.add_parser("answer")
    a.add_argument("--inputs", type=Path, required=True)
    a.add_argument("--state", type=Path, default=None)
    a.add_argument("--hypotheses", type=Path, default=None)
    a.add_argument("--weight", type=float, default=0.5)
    a.add_argument("--workers", type=int, default=1)
    a.add_argument("--out", type=Path, required=True)
    j = sub.add_parser("judge")
    j.add_argument("--protocol", type=Path, required=True)
    j.add_argument("--folder", type=Path, required=True)
    j.add_argument("--answers", nargs="+", required=True, metavar="METHOD=FILE")
    j.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    try:
        if args.command == "answer":
            print(f"[Answer] {answer(args.inputs, args.out, args.state, args.hypotheses, args.weight, args.workers)} answers -> {args.out}")
        else:
            pairs: List[Tuple[str, str]] = [tuple(v.split("=", 1)) for v in args.answers]  # type: ignore[misc]
            result = judge(args.protocol, args.folder, {m: Path(f) for m, f in pairs}, args.out)
            print(json.dumps({k: result[k] for k in ("primary", "secondary", "criteria")}, indent=1))
    except ValueError as exc:
        print(f"hybrid_protocol.py: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
