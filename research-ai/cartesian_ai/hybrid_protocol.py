"""The new test of the hybrid method: answers from inputs alone, and one judgement under a registered protocol.

    hybrid_protocol.py answer --method classical --inputs inputs.jsonl --state hybrid_state.txt --out classical.jsonl
    hybrid_protocol.py answer --method hybrid    --inputs inputs.jsonl --state hybrid_state.txt --hypotheses h.jsonl --weight W --out hybrid.jsonl
    hybrid_protocol.py answer --method network   --inputs inputs.jsonl --hypotheses h.jsonl --out network.jsonl
    hybrid_protocol.py answer --method lists     --inputs inputs.jsonl --corpora DATASET ... --out lists.jsonl
    hybrid_protocol.py answer --method pysindy|operon --inputs inputs.jsonl --out pysindy.jsonl
    hybrid_protocol.py register --draft protocol_draft.json --state hybrid_state.txt --weight W --out protocol.json
    hybrid_protocol.py judge  --protocol protocol.json --folder FOLDER --answers hybrid=... classical=... --out result.json

`answer` reads the exported inputs, which hold no law, type or group; the kind of a record follows from its task token. Methods:

  classical   hybrid.py without proposals
  hybrid      the same with the hypotheses of the network and the weight W
  network     the hypothesis that `reranking.choose` takes under the rule of the registered run
  lists       the earlier methods without a network, trained on the same corpora: `reranking.training_structures_ic` for trajectories and
              fields, `closed_list_constants` for functions, derivatives and curves, each with its published rule
  pysindy, operon   `external_baselines.answer` with the settings of benchmarks/external_tools/protocol.json

The first line of the answers says how they were made: checksums of inputs, state, hypotheses, weights of the network and code. Hypotheses
are refused if they belong to other inputs, to other weights than those of the registered run, or to other settings.

`register` fills in what the judgement compares and refuses a draft with open points. `judge` opens the laws. It works once, and only if
the protocol has the status "registered" and records, state, weight, code and the first line of every file of answers are those of the
protocol. Before it reads a law it leaves a mark beside the records and one beside the protocol; with either of them only the same
judgement can be repeated, after an interruption. The checks prevent mistakes. They cannot prevent somebody from writing a false first line
or from deleting the marks.

Two marks are computed for every answer: `recovered_own` with the constants of the method and `recovered` after the common refit
(hybrid_eval.py). A missing answer counts as a failure.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import multiprocessing
import sys
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

_RESEARCH_AI_ROOT = Path(__file__).resolve().parent.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai.data_factory import Binary, Const, Expr, Unary, Var, parse_prefix_ids, sha256_file, verify_grammar_sequence  # noqa: E402
from cartesian_ai.decode_hypotheses import REGISTERED_SHA256, check_run, read_hypotheses, read_inputs  # noqa: E402
from cartesian_ai.evaluate import wilson_interval  # noqa: E402
from cartesian_ai.prereg import mcnemar_p  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

#: task token -> a sample type of this kind, for the functions that ask for one
TYPE_OF_TASK = {"<TASK:DATA_REG>": "explicit_1d", "<TASK:SYMBOLIC_DIFF>": "symbolic_diff", "<TASK:IMPLICIT_2D>": "implicit_2d",
                "<TASK:PDE_DISCOVER>": "phys_field", "<TASK:LAGRANGIAN>": "phys_trajectory"}
MARKS = ("recovered_own", "recovered")
FORMAT = "cartesian-answers-1"
METHODS = ("classical", "hybrid", "network", "lists", "pysindy", "operon")
_REPOSITORY = _RESEARCH_AI_ROOT.parent
_MODULES = ("canonical", "closed_list", "data_factory", "decode_hypotheses", "eval_closed_loop", "evaluate", "external_baselines", "external_laws", "hybrid", "hybrid_eval", "hybrid_protocol",
            "identification", "pde_data", "prereg", "reranking", "scoring", "splits", "tokenizer", "trajectory_list")
#: files on which the answers and the marks depend
CODE = tuple(f"research-ai/cartesian_ai/{m}.py" for m in _MODULES) + ("benchmarks/external_tools/protocol.json",)
INPUTS, ANSWERS, METADATA = "inputs/inputs.jsonl", "sealed/answers.jsonl", "sealed/metadata.jsonl"


def code_sha256() -> Dict[str, str]:
    return {name: sha256_file(_REPOSITORY / name) for name in CODE}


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


def _by_hybrid(rec: Dict[str, Any]) -> Dict[str, Any]:
    from cartesian_ai.hybrid import problem_of_record, rank

    tok = _CONTEXT["tok"]
    pairs = [(p, parse_prefix_ids(ids, tok)) for p, ids in _CONTEXT["hypotheses"].get(rec["id"], ()) if verify_grammar_sequence(ids, tok)]
    result = rank(problem_of_record(rec), _CONTEXT["state"], pairs, _CONTEXT["weight"], keep=5)
    return {"laws": [to_list(r.expression) for r in result.ranked], "scores": [round(r.j, 4) for r in result.ranked],
            "structures": [r.structure for r in result.ranked], "origins": [r.origin for r in result.ranked], "close": result.close,
            "described": result.described}


def _by_ids(ids: Optional[Sequence[int]]) -> Dict[str, Any]:
    tok = _CONTEXT["tok"]
    return {"laws": [to_list(parse_prefix_ids(ids, tok))] if ids and verify_grammar_sequence(list(ids), tok) else []}


def _by_network(rec: Dict[str, Any]) -> Dict[str, Any]:
    from cartesian_ai.reranking import SelectionRule, choose, describe

    # the selection rule of implicate_v3, chosen on validation records before its test
    rule, tok = SelectionRule(beam_size=5, kappa=1.0, lam=1.0, floor=1e-9), _CONTEXT["tok"]
    return _by_ids(choose(rec, describe(rec, _CONTEXT["hypotheses"][rec["id"]][: rule.beam_size], tok), rule).ids)


def _by_lists(rec: Dict[str, Any]) -> Dict[str, Any]:
    from cartesian_ai.closed_list import METHODS as LISTS
    from cartesian_ai.reranking import DEFAULT_RULES, training_structures_ic
    from cartesian_ai.scoring import record_kind

    structures, closed = _CONTEXT["lists"]
    if record_kind(rec) in ("trajectory", "field"):
        return _by_ids(training_structures_ic(rec, structures, _CONTEXT["tok"], DEFAULT_RULES))  # its rule is that of the registered run
    m = LISTS["closed_list_constants"]
    return _by_ids(closed.choose(rec, closed.candidates(rec), m.rule, m.type_known, m.constants))


def _by_tool(rec: Dict[str, Any]) -> Dict[str, Any]:
    from cartesian_ai import external_baselines as eb
    from cartesian_ai.scoring import record_kind

    kind = record_kind(rec)
    choice = _CONTEXT["settings"].get(kind)
    if choice is None:  # the tool has no form for this kind
        return {"laws": []}
    law = eb.answer(rec, _CONTEXT["method"], choice["chosen"]["setting"], choice["chosen"]["kappa"])
    return {"laws": [] if law is None else [to_list(law.expression(kind))]}


_ANSWER = {"classical": _by_hybrid, "hybrid": _by_hybrid, "network": _by_network, "lists": _by_lists, "pysindy": _by_tool, "operon": _by_tool}


def _answer(index: int) -> Dict[str, Any]:
    rec = with_type(_CONTEXT["inputs"][index])
    return {"id": rec["id"], **_ANSWER[_CONTEXT["method"]](rec)}


def earlier_lists(corpora: Sequence[Path], tok: CartesianMathTokenizer) -> Tuple[Any, Any]:
    """(structures of trajectories and fields, closed list of the mathematics types) of the training part of the registered run."""
    from cartesian_ai.closed_list import ClosedList
    from cartesian_ai.data_factory import iter_dataset_records
    from cartesian_ai.reranking import TrainingStructures
    from cartesian_ai.splits import TRAIN, SplitConfig, place_record

    cfg, structures = SplitConfig(val_ratio=0.02, test_ratio=0.02), TrainingStructures(tok)

    def training() -> Iterator[Dict[str, Any]]:
        for d in corpora:
            for rec in iter_dataset_records(d):
                if place_record(rec, cfg, tok).tier == TRAIN:
                    structures.add(rec)
                    yield rec

    return structures, ClosedList(training(), tok)


def answer(method: str, inputs: Path, out: Path, state: Optional[Path] = None, hypotheses: Optional[Path] = None, weight: Optional[float] = None,
           lists: Optional[Tuple[Any, Any]] = None, workers: int = 1, other_weights: bool = False) -> int:
    """Write the answers of one method, after a first line that says how they were made."""
    global _CONTEXT
    given = {"state": state is not None, "hypotheses": hypotheses is not None, "weight": weight is not None, "lists": lists is not None}
    needed = {"classical": {"state"}, "hybrid": {"state", "hypotheses", "weight"}, "network": {"hypotheses"}, "lists": {"lists"}}.get(method, set())
    if {k for k, v in given.items() if v} != needed:
        raise ValueError(f"the method {method} needs {', '.join(sorted(needed)) or 'the inputs alone'}, and nothing else")
    rows, tok = read_inputs(inputs), CartesianMathTokenizer()
    header: Dict[str, Any] = {"format": FORMAT, "method": method, "inputs_sha256": sha256_file(inputs), "code_sha256": code_sha256()}
    _CONTEXT = {"inputs": rows, "method": method, "weight": 0.0, "tok": tok, "hypotheses": {}, "lists": lists}
    if hypotheses is not None:
        run, found = read_hypotheses(hypotheses)
        check_run(hypotheses, run, other_weights)
        if run["inputs_sha256"] != header["inputs_sha256"] or set(found) != {r["id"] for r in rows}:
            raise ValueError(f"{hypotheses} does not belong to {inputs}, or is not finished")
        header.update(hypotheses_sha256=sha256_file(hypotheses), checkpoint_sha256=run["checkpoint_sha256"])
        _CONTEXT["hypotheses"] = found
    if state is not None:
        from cartesian_ai.hybrid import read_state

        _CONTEXT["state"] = read_state(state)
        header["state_sha256"] = sha256_file(state)
    if weight is not None:
        header["weight"] = _CONTEXT["weight"] = weight
    if method in ("pysindy", "operon"):
        from cartesian_ai import external_baselines as eb

        settings = eb.load_protocol(_REPOSITORY / "benchmarks" / "external_tools" / "protocol.json")["settings"][method]
        eb.require(method if method == "pysindy" else "pyoperon")
        header["versions"], _CONTEXT["settings"] = {method: eb.VERSIONS["pysindy" if method == "pysindy" else "pyoperon"]}, settings
    pool = multiprocessing.get_context("fork").Pool(workers) if workers > 1 else None
    with out.open("w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(header) + "\n")
        for i, row in enumerate(pool.imap(_answer, range(len(rows)), chunksize=4) if pool else map(_answer, range(len(rows))), 1):
            f.write(json.dumps(row) + "\n")
            if i % 200 == 0:
                print(f"[Answer] {i}/{len(rows)}", flush=True)
    if pool:
        pool.close()
    return len(rows)


def read_answers(path: Path) -> Tuple[Dict[str, Any], Dict[str, List[Any]]]:
    """(first line, identifier -> laws, best first)"""
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    if not lines or lines[0].get("format") != FORMAT:
        raise ValueError(f"{path} was not written by hybrid_protocol.py answer")
    laws = {row["id"]: row["laws"] for row in lines[1:]}
    if len(laws) != len(lines) - 1:
        raise ValueError(f"{path} answers an input twice")
    return lines[0], laws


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
    if row["sample_type"] in spec.get("without_types", ()):
        return False
    return all(row[key] in spec[name] for name, key in (("groups", "group"), ("kinds", "kind"), ("sample_types", "sample_type")) if name in spec)


def verdict(rows: Sequence[Dict[str, Any]], protocol: Dict[str, Any]) -> Dict[str, Any]:
    """Primary comparison, corrected secondary ones, those with external tools, and the criteria without a comparison.

    `external` comparisons describe only: they decide nothing and are not in the family of the correction.
    """
    alpha = protocol["alpha"]

    def met(found: Dict[str, Any], spec: Dict[str, Any], p: str = "p") -> bool:
        return bool(found[p] < alpha and found["points"] > 0.0 and found["points"] >= spec.get("at_least_points", 0.0))

    primary = compared(rows, protocol["primary"])
    primary["met"] = met(primary, protocol["primary"])
    secondary = {s["id"]: compared(rows, s) for s in protocol["secondary"]}
    for name, p in holm({k: v["p"] for k, v in secondary.items()}).items():
        spec = next(s for s in protocol["secondary"] if s["id"] == name)
        secondary[name].update(p_holm=p, difference_shown=bool(p < alpha))
        secondary[name]["met"] = met(secondary[name], spec, "p_holm")
    external = {s["id"]: compared(rows, s) for s in protocol.get("external", ())}
    criteria: Dict[str, Any] = {}
    for c in protocol["criteria"]:
        chosen = [r for r in rows if selected(r, c)]
        count = sum(bool(r["marks"][c["method"]][c["mark"]]) for r in chosen)
        criteria[c["id"]] = {"count": count, "n": len(chosen), "interval_95": wilson_interval(count, len(chosen)), "at_least": c["at_least"],
                             "met": bool(chosen) and count >= c["at_least"] * len(chosen)}
    return {"primary": primary, "secondary": secondary, "external": external, "criteria": criteria}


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


def comparisons(protocol: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [protocol["primary"], *protocol["secondary"], *protocol.get("external", ())]


def needed_methods(protocol: Dict[str, Any]) -> set:
    return {m for s in comparisons(protocol) for m in (s["method"], s["against"])} | {c["method"] for c in protocol["criteria"]}


def check_protocol(protocol: Dict[str, Any], folder: Path) -> None:
    """ValueError unless this protocol may be used now, with these files."""
    if protocol.get("status") != "registered":
        raise ValueError(f"the protocol has the status {protocol.get('status')!r}. Only a registered protocol may open the answers.")
    if protocol.get("open_before_registration"):
        raise ValueError("the protocol still has open points")
    bound = protocol.get("bound") or {}
    if set(bound.get("code_sha256") or ()) != set(CODE):
        raise ValueError("the protocol does not hold the checksums of exactly the files on which the result depends; write it with `register`")
    if not isinstance(bound.get("state_sha256"), str) or not isinstance(bound.get("weight"), float) or bound.get("checkpoint_sha256") != REGISTERED_SHA256:
        raise ValueError("the protocol does not bind the state, the weight of the proposals and the weights of the network")
    if set(protocol["records"]["files"]) != {INPUTS, ANSWERS, METADATA}:
        raise ValueError("the protocol does not name the three files of the records")
    for name, digest in protocol["records"]["files"].items():
        if sha256_file(folder / name) != digest:
            raise ValueError(f"{folder / name} is not the file of the protocol")
    changed = [name for name, digest in code_sha256().items() if bound["code_sha256"][name] != digest]
    if changed:
        raise ValueError(f"changed since the registration: {', '.join(changed)}")


def check_answers(protocol: Dict[str, Any], method: str, path: Path) -> Dict[str, List[Any]]:
    """The laws of one method; ValueError if its first line does not fit the protocol."""
    header, laws = read_answers(path)
    bound = protocol["bound"]
    wanted = {"method": method, "inputs_sha256": protocol["records"]["files"][INPUTS], "code_sha256": bound["code_sha256"]}
    if method in ("classical", "hybrid"):
        wanted["state_sha256"] = bound["state_sha256"]
    if method in ("network", "hybrid"):
        wanted["checkpoint_sha256"] = bound["checkpoint_sha256"]
    if method == "hybrid":
        wanted["weight"] = bound["weight"]
    different = [k for k, v in wanted.items() if header.get(k) != v]
    if different:
        raise ValueError(f"{path} was not made as the protocol says: {', '.join(different)}")
    return laws


def register(draft: Path, state: Path, weight: float, out: Path) -> Dict[str, Any]:
    """The protocol with all checksums. The draft may not have open points; the file has to be committed before a method answers."""
    protocol = json.loads(draft.read_text(encoding="utf-8"))
    if protocol.get("open_before_registration"):
        raise ValueError("the draft has open points: " + "; ".join(protocol["open_before_registration"]))
    if not 0.0 <= weight < 1.0:
        raise ValueError("the weight of the proposals must be in [0, 1)")
    if out.exists():
        raise ValueError(f"{out} exists; a registered protocol is not written again")
    protocol.update(status="registered", registered_at_utc=dt.datetime.now(dt.timezone.utc).isoformat(), draft_sha256=sha256_file(draft),
                    bound={"state_sha256": sha256_file(state), "weight": float(weight), "checkpoint_sha256": REGISTERED_SHA256, "code_sha256": code_sha256()})
    protocol.pop("note", None)
    out.write_text(json.dumps(protocol, indent=1) + "\n", encoding="utf-8")
    return protocol


def leave_marks(places: Sequence[Path], judgement: Dict[str, Any]) -> None:
    """Write the marks of the judgement, before a law is read. With a mark of another judgement nothing is opened."""
    for place in places:
        if place.exists():
            earlier = json.loads(place.read_text(encoding="utf-8"))
            if {k: earlier.get(k) for k in judgement} != judgement or earlier.get("finished"):
                raise ValueError(f"{place}: these records have been judged, and this happens once")
    for place in places:
        place.write_text(json.dumps({**judgement, "finished": False}, indent=1) + "\n", encoding="utf-8")


def judge(protocol_path: Path, folder: Path, answers: Dict[str, Path], out: Path) -> Dict[str, Any]:
    from cartesian_ai.scoring import record_kind

    protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
    check_protocol(protocol, folder)
    if out.exists():
        raise ValueError(f"{out} exists")
    if set(answers) != needed_methods(protocol):
        raise ValueError(f"the protocol needs answers of exactly {sorted(needed_methods(protocol))}")
    given = {m: check_answers(protocol, m, path) for m, path in answers.items()}
    judgement = {"protocol_sha256": sha256_file(protocol_path), "answers_sha256": {m: sha256_file(p) for m, p in sorted(answers.items())}}
    places = [folder / "sealed" / "judged.json", protocol_path.with_suffix(".judged.json")]
    leave_marks(places, judgement)

    tok = CartesianMathTokenizer()
    read = lambda name: [json.loads(line) for line in (folder / name).read_text(encoding="utf-8").splitlines()]  # noqa: E731
    inputs, metadata = ({r["id"]: r for r in read(name)} for name in (INPUTS, METADATA))
    if any(set(laws) - set(inputs) for laws in given.values()):
        raise ValueError("an answer belongs to no input")
    rows = []
    for law in read(ANSWERS):
        rec = {**inputs[law["id"]], **law}
        rows.append({"id": rec["id"], "group": metadata[rec["id"]]["group"], "sample_type": rec["sample_type"], "kind": record_kind(rec),
                     "noise_level": metadata[rec["id"]]["noise_level"], "marks": {m: score_answer(rec, a.get(rec["id"], []), tok) for m, a in given.items()}})
    result = {**judgement, "judged_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(), **verdict(rows, protocol),
              "counts": tables(rows, sorted(answers)), "rows": rows}
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    for place in places:
        place.write_text(json.dumps({**judgement, "finished": True, "result_sha256": sha256_file(out)}, indent=1) + "\n", encoding="utf-8")
    return result


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Answers and judgement for the new test of the hybrid method.")
    sub = p.add_subparsers(dest="command", required=True)
    a = sub.add_parser("answer")
    a.add_argument("--method", choices=METHODS, required=True)
    a.add_argument("--inputs", type=Path, required=True)
    a.add_argument("--state", type=Path, default=None)
    a.add_argument("--hypotheses", type=Path, default=None)
    a.add_argument("--weight", type=float, default=None)
    a.add_argument("--corpora", type=Path, nargs="+", default=None, help="lists: the datasets of the registered run.")
    a.add_argument("--other-weights", action="store_true", help="Accept hypotheses of another network, for a trial; `judge` refuses the answers.")
    a.add_argument("--workers", type=int, default=1)
    a.add_argument("--out", type=Path, required=True)
    r = sub.add_parser("register")
    r.add_argument("--draft", type=Path, required=True)
    r.add_argument("--state", type=Path, required=True)
    r.add_argument("--weight", type=float, required=True)
    r.add_argument("--out", type=Path, required=True)
    j = sub.add_parser("judge")
    j.add_argument("--protocol", type=Path, required=True)
    j.add_argument("--folder", type=Path, required=True)
    j.add_argument("--answers", nargs="+", required=True, metavar="METHOD=FILE")
    j.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    try:
        if args.command == "answer":
            lists = earlier_lists(args.corpora, CartesianMathTokenizer()) if args.corpora else None
            n = answer(args.method, args.inputs, args.out, args.state, args.hypotheses, args.weight, lists, args.workers, args.other_weights)
            print(f"[Answer] {n} answers -> {args.out}, SHA-256 {sha256_file(args.out)}")
        elif args.command == "register":
            register(args.draft, args.state, args.weight, args.out)
            print(f"[Register] {args.out}, SHA-256 {sha256_file(args.out)}. Commit it before a method answers the new inputs.")
        else:
            pairs: List[Tuple[str, str]] = [tuple(v.split("=", 1)) for v in args.answers]  # type: ignore[misc]
            result = judge(args.protocol, args.folder, {m: Path(f) for m, f in pairs}, args.out)
            print(json.dumps({k: result[k] for k in ("primary", "secondary", "external", "criteria")}, indent=1))
    except (ValueError, FileNotFoundError, RuntimeError) as exc:
        print(f"hybrid_protocol.py: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
