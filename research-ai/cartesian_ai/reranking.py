"""Hypothesis search and parsimony-aware selection for a CartesiaNet model.

Two causes made the CPU reference model answer heat and wave records with a larger law (a decay,
advection or damping term whose refitted coefficient is near zero):

  1. `train.beam_hypotheses` ranks by log-probability per token. Extra terms add confident tokens, so
     the average rises although the sequence is less likely. It also spends the beam on digits: the
     hypotheses differ in constants, which least squares refits anyway, not in structure.
  2. The rerankers compared only the misfit. A law that contains the true one never fits worse.

`structure_beam` branches on structure tokens only, completes every number greedily and ranks by the
sum of log-probabilities. `choose` then minimizes, over the hypotheses,

    J = n ln(max(misfit, floor)) + kappa ln(n) k - 2 lam log p

with n equations or points, k constants in the canonical skeleton, and p the probability of the
sequence under the network. kappa = 1, lam = 0 is the Bayesian information criterion; kappa = lam = 1
adds the network as a prior. The residuals (8-bit raster, overlapping test functions, smooth noise) are
correlated, so n overstates the evidence and kappa above 1 is reasonable. (beam, kappa, lam) are
chosen on the validation tier only, by the `tune` command below.

`recombine` goes one step further for fields and trajectories: terms are taken from all hypotheses and
the best subset under the same J is returned. Its answer need not be a structure the network wrote, or
one that occurs in training. `sparse_regression_ic` applies the same criterion to the fixed library
without a network, which shows what the network contributes.

Everything reads the model input only, never the true law.

    reranking.py --checkpoint best.pt --vault-root VAULT --out selection.json

writes the chosen rule, the whole grid and the validation scores before and after. `evaluate.py
--selection selection.json` applies it to the test tiers.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import asdict, dataclass
from itertools import combinations
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional, Sequence, Tuple

try:
    import torch
except ImportError:
    torch = None  # type: ignore

_RESEARCH_AI_ROOT = Path(__file__).resolve().parent.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai.canonical import canonical_form, is_equation_record  # noqa: E402
from cartesian_ai.data_factory import Expr, parse_prefix_ids, verify_grammar_sequence  # noqa: E402
from cartesian_ai.identification import (  # noqa: E402
    FIELD_LIBRARY,
    FIRST_ORDER,
    LEADING_TERMS,
    POTENTIAL_LIBRARY,
    LinearFit,
    ObservedField,
    _fit,
    equation_structure,
    evaluate_scalar,
    reconstruct_field,
    split_potential,
    weak_column,
)
from cartesian_ai.scoring import (  # noqa: E402
    _trajectory_points,
    build_equation,
    build_hamiltonian,
    data_misfit,
    encode_expression,
    record_kind,
)
from cartesian_ai.tokenizer import CartesianMathTokenizer, GrammarState  # noqa: E402

# Least-squares equations of a 64x64 raster in weak form: 9 x 9 test functions.
_FIELD_EQUATIONS = 81
MAX_TERMS = {"field": 3, "trajectory": 2}  # as in identification.sparse_regression


@dataclass(frozen=True)
class SelectionRule:
    beam_size: int = 5
    kappa: float = 3.0
    lam: float = 1.0
    floor: float = 1e-9  # points are rounded to 5 decimals, so smaller misfits carry no information

    def __post_init__(self) -> None:
        if self.beam_size < 1 or self.kappa < 0 or self.lam < 0 or not self.floor > 0:
            raise ValueError(f"invalid selection rule {self}")


# Chosen on the validation tier of configs/implicate_v3_cpu_small.yaml (600 records) by `tune`.
DEFAULT_RULE = SelectionRule()

GRID_BEAM = (3, 5, 8)
GRID_KAPPA = (0.0, 0.5, 1.0, 2.0, 3.0, 5.0)
GRID_LAMBDA = (0.0, 0.5, 1.0, 2.0)


class Hypothesis(NamedTuple):
    ids: List[int]
    log_prob: float
    misfit: float
    num_constants: int


def num_observations(rec: Dict[str, Any]) -> int:
    return _FIELD_EQUATIONS if record_kind(rec) == "field" else len(rec["points"])


def criterion(misfit: float, num_constants: int, log_prob: float, n: int, rule: SelectionRule) -> float:
    if not math.isfinite(misfit):
        return math.inf
    return n * math.log(max(misfit, rule.floor)) + rule.kappa * math.log(n) * num_constants - 2.0 * rule.lam * log_prob


def structure_beam(model: Any, tok: CartesianMathTokenizer, points: Any, raster: Any, task_id: int,
                   max_seq_len: int, beam_size: int) -> List[Tuple[float, List[int]]]:
    """Up to `beam_size` (log-probability, sequence) pairs, best first; numbers are completed greedily."""
    if torch is None:
        raise RuntimeError("structure_beam needs PyTorch")
    model.eval()
    budget = max(4, max_seq_len - 3)
    beams: List[Tuple[float, List[int], GrammarState]] = [(0.0, [tok.bos_id, int(task_id)], GrammarState())]
    with torch.no_grad():
        memory = model.encode(points.unsqueeze(0), raster.unsqueeze(0))
        for step in range(budget + 1):
            active = [b for b in beams if not b[2].done]
            if not active:
                break
            tokens = torch.tensor([b[1] for b in active], dtype=torch.long, device=points.device)
            logits = model.decode(memory.expand(len(active), -1, -1), tokens)[:, -1].float()
            candidates = [b for b in beams if b[2].done]
            for row, (score, seq, state) in zip(logits, active):
                mask = torch.tensor(tok.valid_next_token_mask(state, remaining_budget=budget - step), device=row.device)
                logp = torch.log_softmax(row.masked_fill(~mask, float("-inf")), dim=-1)
                width = 1 if state.float_phase else min(beam_size, int(mask.sum()))
                values, ids = torch.topk(logp, width)
                candidates += [(score + v, seq + [t], tok.step_grammar(state, t))
                               for v, t in zip(values.tolist(), ids.tolist())]
            candidates.sort(key=lambda c: -c[0])
            beams = candidates[:beam_size]
    return [(score, seq) for score, seq, _ in beams]


def _num_constants(rec: Dict[str, Any], expr: Expr) -> int:
    form = canonical_form(expr, is_equation_record(rec), up_to_constant=record_kind(rec) == "trajectory")
    return form.skeleton.count("C")


def describe(rec: Dict[str, Any], pairs: Sequence[Tuple[float, List[int]]], tok: CartesianMathTokenizer,
             field: Optional[ObservedField] = None) -> List[Hypothesis]:
    """Attach misfit and size to every hypothesis."""
    if field is None and record_kind(rec) == "field":
        field = reconstruct_field(rec)
    out = []
    for log_prob, ids in pairs:
        if not verify_grammar_sequence(ids, tok):
            out.append(Hypothesis(ids, log_prob, math.inf, 0))
            continue
        expr = parse_prefix_ids(ids, tok)
        out.append(Hypothesis(ids, log_prob, data_misfit(rec, expr, field), _num_constants(rec, expr)))
    return out


def choose(rec: Dict[str, Any], hyps: Sequence[Hypothesis], rule: SelectionRule) -> Hypothesis:
    """The hypothesis with the smallest J; the most probable one if none can be evaluated."""
    n = num_observations(rec)
    return min(hyps[: rule.beam_size], key=lambda h: criterion(h.misfit, h.num_constants, h.log_prob, n, rule))


# ---------------------------------------------------------------------------
# Best subset of terms under the same criterion
# ---------------------------------------------------------------------------


def _best_law(rec: Dict[str, Any], leads: Dict[Any, float], terms: Dict[Any, float], known: Dict[Any, float],
              rule: SelectionRule, field: Optional[ObservedField]) -> Optional[Expr]:
    """Minimize J over subsets of `terms`. `leads` and `terms` map to log-probabilities.

    The log-probability of a combination the network did not write is that of its least likely part.
    """
    kind, n = record_kind(rec), num_observations(rec)
    if kind == "field":
        obs = field if field is not None else reconstruct_field(rec)
        columns = {t: weak_column(obs, t) for t in {**terms, **leads}}
    else:
        pts = _trajectory_points(rec)
        columns = {t: [-evaluate_scalar(t, {"q": p[1]}) for p in pts] for t in terms}
        columns = {t: c if all(math.isfinite(v) for v in c) else None for t, c in columns.items()}
        energy, ones = [0.5 * p[2] * p[2] for p in pts], [1.0] * len(pts)
    best: Tuple[float, Optional[Expr]] = (math.inf, None)
    for lead, lead_lp in leads.items():
        free = [t for t in terms if t != lead and columns[t] is not None]
        for size in range(1, min(MAX_TERMS[kind], len(free)) + 1):
            for subset in combinations(free, size):
                if kind == "field":
                    fit: Optional[LinearFit] = _fit([columns[t] for t in subset], columns[lead])
                else:
                    fit = _fit([ones] + [columns[t] for t in subset], energy)
                if fit is None:
                    continue
                lp = known.get((lead, frozenset(subset)), min([lead_lp] + [terms[t] for t in subset]))
                j = criterion(1.0 - fit.r2, size + 1, lp, n, rule)
                if j < best[0]:
                    law = (build_equation(lead, subset, fit.coefficients) if kind == "field"
                           else build_hamiltonian(fit.coefficients[1:], subset))
                    best = (j, law)
    return best[1]


def recombine(rec: Dict[str, Any], hyps: Sequence[Hypothesis], tok: CartesianMathTokenizer, rule: SelectionRule,
              field: Optional[ObservedField] = None) -> List[int]:
    """Best subset of the terms the hypotheses contain; other record kinds fall back to `choose`."""
    fallback = choose(rec, hyps, rule).ids
    kind = record_kind(rec)
    if kind not in MAX_TERMS:
        return fallback
    leads: Dict[Any, float] = {}
    terms: Dict[Any, float] = {}
    known: Dict[Any, float] = {}
    for h in hyps[: rule.beam_size]:
        if not verify_grammar_sequence(h.ids, tok):
            continue
        expr = parse_prefix_ids(h.ids, tok)
        if kind == "field":
            parts = equation_structure(expr)
            if parts is None:
                continue
            lead, monos = parts[0], parts[1]
        else:
            split = split_potential(expr)
            if split is None:
                continue
            lead, monos = None, split[1]
        leads[lead] = max(leads.get(lead, -math.inf), h.log_prob)
        for m in monos:
            terms[m] = max(terms.get(m, -math.inf), h.log_prob)
        key = (lead, frozenset(monos))
        known[key] = max(known.get(key, -math.inf), h.log_prob)
    return _encode(_best_law(rec, leads, terms, known, rule, field), rec, tok) or fallback


def _encode(law: Optional[Expr], rec: Dict[str, Any], tok: CartesianMathTokenizer) -> Optional[List[int]]:
    try:
        return encode_expression(law, rec["task"], tok) if law is not None else None
    except ValueError:  # a coefficient outside the tokenizer's range
        return None


def sparse_regression_ic(rec: Dict[str, Any], tok: CartesianMathTokenizer, rule: SelectionRule,
                         field: Optional[ObservedField] = None) -> Optional[List[int]]:
    """The criterion J on the full term library, without a network."""
    if record_kind(rec) == "field":
        leads, library = LEADING_TERMS, FIELD_LIBRARY + (FIRST_ORDER,)
    else:
        leads, library = (None,), POTENTIAL_LIBRARY
    return _encode(_best_law(rec, {k: 0.0 for k in leads}, {t: 0.0 for t in library}, {}, rule, field), rec, tok)


# ---------------------------------------------------------------------------
# Choosing the rule on the validation tier
# ---------------------------------------------------------------------------


def select_rule(cases: Sequence[Tuple[Dict[str, Any], List[Hypothesis], List[bool]]]
                ) -> Tuple[SelectionRule, List[Dict[str, Any]]]:
    """Most recoveries; ties go to the smaller beam, then lam and kappa nearest to 1."""
    grid = []
    for beam in GRID_BEAM:
        for kappa in GRID_KAPPA:
            for lam in GRID_LAMBDA:
                rule = SelectionRule(beam, kappa, lam)
                wins = 0
                for rec, hyps, recovered in cases:
                    wins += recovered[next(i for i, h in enumerate(hyps) if h is choose(rec, hyps, rule))]
                grid.append({"beam_size": beam, "kappa": kappa, "lam": lam, "recovered": wins})
    best = min(grid, key=lambda g: (-g["recovered"], g["beam_size"], abs(g["lam"] - 1.0), abs(g["kappa"] - 1.0)))
    return SelectionRule(best["beam_size"], best["kappa"], best["lam"]), grid


def load_rule(path: Path) -> SelectionRule:
    return SelectionRule(**json.loads(path.read_text(encoding="utf-8"))["rule"])


def tune(checkpoint: Path, vault_root: Optional[str], per_type: int, dataset_id: Optional[str] = None,
         device_name: Optional[str] = None) -> Dict[str, Any]:
    """Score the validation tier of a hash-split checkpoint and choose the rule there."""
    from cartesian_ai.data_factory import iter_dataset_records, sha256_file
    from cartesian_ai.drive_vault import CartesianVault
    from cartesian_ai.evaluate import ModelPredictor, RecordPool, load_model, summarize_groups
    from cartesian_ai.scoring import score_prediction
    from cartesian_ai.splits import SCHEME_HASH, VAL, SplitConfig, place_record
    from cartesian_ai.train import grammar_constrained_greedy_decode

    device = torch.device(device_name or ("cuda" if torch.cuda.is_available() else "cpu"))
    tok = CartesianMathTokenizer()
    model, cfg, ckpt = load_model(checkpoint, device)
    split = ckpt.get("split")
    if split is None or split["scheme"] != SCHEME_HASH:
        raise ValueError("the rule can be tuned only for a checkpoint that records a hash split")
    split_cfg, pool = SplitConfig.from_dict(split["config"]), RecordPool(per_type)
    root = CartesianVault(root=vault_root).root / "datasets"
    ids = dataset_id.split(",") if dataset_id else split["dataset_ids"]
    for name in ids:
        for rec in iter_dataset_records(root / name.strip()):
            place = place_record(rec, split_cfg, tok)
            if place.tier == VAL:
                pool.add(rec["sample_type"], place.target_hash, rec, unique=True)
    records = [r for st in sorted(pool.items) for r in pool.records(st)]
    if not records:
        raise RuntimeError("the validation tier is empty")

    network = ModelPredictor(model, cfg, tok, device, beam_size=3)
    cases, rows = [], {}

    def add(method: str, rec: Dict[str, Any], row: Dict[str, Any]) -> None:
        rows.setdefault(method, []).append(
            {**row, "id": rec["id"], "sample_type": rec["sample_type"], "noise_level": rec.get("noise_level")})

    fields = []
    for i, rec in enumerate(records):
        field = reconstruct_field(rec) if record_kind(rec) == "field" else None
        fields.append(field)
        pairs = network.structure_hypotheses(rec, max(GRID_BEAM))
        hyps = describe(rec, pairs, tok, field)
        scored = [score_prediction(rec, h.ids, tok, field) for h in hyps]
        cases.append((rec, hyps, scored))
        add("model", rec, score_prediction(rec, network.first(rec), tok, field))
        add("model_reranked", rec, score_prediction(rec, network.reranked(rec, field), tok, field))
        points, raster = network.tensors(rec)
        greedy = grammar_constrained_greedy_decode(
            model, tok, points.unsqueeze(0), raster.unsqueeze(0), [rec["token_ids"][1]], cfg.max_seq_len)[0]
        add("model_greedy", rec, score_prediction(rec, greedy, tok, field))
        if (i + 1) % 100 == 0:
            print(f"[Rerank] validation {i + 1}/{len(records)}", flush=True)
    rule, grid = select_rule([(r, h, [bool(s["recovered"]) for s in sc]) for r, h, sc in cases])
    for (rec, hyps, scored), field in zip(cases, fields):
        add("model_selected", rec, scored[next(i for i, h in enumerate(hyps) if h is choose(rec, hyps, rule))])
        add("model_recombined", rec, score_prediction(rec, recombine(rec, hyps, tok, rule, field), tok, field))
        if record_kind(rec) in MAX_TERMS:
            add("sparse_regression_ic", rec, score_prediction(rec, sparse_regression_ic(rec, tok, rule, field) or [], tok, field))
    return {
        "report": "selection rule chosen on the validation tier",
        "checkpoint_sha256": sha256_file(checkpoint),
        "dataset_ids": ids,
        "rule": asdict(rule),
        "num_validation_records": len(records),
        "oracle_recovered": {str(b): sum(any(s["recovered"] for s in sc[:b]) for _, _, sc in cases) for b in GRID_BEAM},
        "grid": grid,
        "results": {name: summarize_groups(r, 1000) for name, r in rows.items()},
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Choose the parsimony-aware selection rule on the validation tier.")
    p.add_argument("--checkpoint", type=Path, required=True)
    p.add_argument("--vault-root", default=None)
    p.add_argument("--dataset-id", default=None, help="Default: the datasets recorded in the checkpoint.")
    p.add_argument("--per-type", type=int, default=40)
    p.add_argument("--device", default=None)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    if args.per_type < 1:
        p.error("--per-type must be positive")
    report = tune(args.checkpoint, args.vault_root, args.per_type, args.dataset_id, args.device)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"[Rerank] rule {report['rule']}")
    for name, r in report["results"].items():
        o = r["overall"]
        print(f"  {name:22} skeleton {o['skeleton_match']['count']}/{o['skeleton_match']['n']}  "
              f"recovered {o['recovered']['count']}/{o['recovered']['n']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
