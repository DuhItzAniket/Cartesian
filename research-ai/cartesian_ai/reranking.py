"""Hypothesis search and parsimony-aware selection for a CartesiaNet model.

The CPU reference model answered heat and wave records with a larger law: a decay, advection or damping
term was added whose refitted coefficient is near zero. Two causes, measured on 40 validation records each:

  1. `train.beam_hypotheses` compares unfinished sequences of equal length and counts the digits. In prefix
     form a one-term law reaches its first number earlier than a two-term law, pays for several uncertain
     digits at once and drops out of the beam before the longer law has paid. The right structure came
     first for 0 heat and 10 wave records; with digits left out of the search it was 24 and 34. Ranking by
     the sum of log-probabilities instead of their average makes no difference with digits (0 and 10) and
     a small one without (24 and 34 against 16 and 31).
  2. The rerankers compared only the misfit. A law that contains the true one never fits worse.

`structure_beam` branches on structure tokens only, completes every number greedily and ranks by the sum of
the log-probabilities of the structure tokens. The probabilities of all digits at a position sum to 1, so
leaving them out scores the structure and not one choice of constants. `choose` then minimizes, over the
hypotheses,

    J = n ln(max(misfit, floor)) + kappa ln(n) k - 2 lam log p

with n equations or points, k constants in the canonical skeleton, and p the probability of the structure
tokens under the network. kappa = 1, lam = 0 is the Bayesian information criterion; kappa = lam = 1 adds the
network as a prior. The residuals (8-bit raster, overlapping test functions) are correlated, so n overstates
the evidence and kappa above 1 is reasonable. (beam, kappa, lam) are chosen on the validation tier only, by
the command below.

`recombine` goes one step further for fields and trajectories: terms are taken from all hypotheses and the
best subset under the same criterion is returned. Its answer need not be a structure the network wrote, or
one that occurs in training. It has at most 3 terms for fields and 2 for potentials, like the baseline, so
composite potentials with 3 terms are out of its reach. `sparse_regression_ic` applies the criterion to the
fixed library without a network. Two further controls without a network know what the network has seen:
`training_structures_ic` chooses from the closed list of structures that occur in training (the control for
records with known structures), and `training_terms_ic` combines the terms that occur in training (the
control for `recombine` on unseen structures).

Everything reads the model input only, never the true law.

    reranking.py --checkpoint best.pt --vault-root VAULT --out selection.json

writes the chosen rules, the whole grid and the validation scores before and after. `evaluate.py
--selection selection.json` applies it to the test tiers.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import asdict, dataclass, fields
from itertools import combinations
from pathlib import Path
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple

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


@dataclass(frozen=True)
class SelectionRules:
    """One rule per method. Each baseline gets its own, so that it is not judged with constants tuned for the network."""

    select: SelectionRule = SelectionRule()
    recombine: SelectionRule = SelectionRule(lam=0.5)
    library: SelectionRule = SelectionRule(kappa=8.0, lam=0.0)
    known: SelectionRule = SelectionRule(kappa=5.0, lam=0.0)
    terms: SelectionRule = SelectionRule(kappa=5.0, lam=0.0)


# Chosen on the validation tier of configs/implicate_v3_cpu_small.yaml (600 records) by `tune`.
DEFAULT_RULES = SelectionRules()

GRID_BEAM = (3, 5, 8)
GRID_KAPPA = (0.0, 0.5, 1.0, 2.0, 3.0, 5.0)
GRID_LAMBDA = (0.0, 0.5, 1.0, 2.0)
# The baselines rank many more laws, so their best kappa can lie beyond the grid of the network's rule.
GRID_KAPPA_BASELINE = GRID_KAPPA + (8.0, 12.0, 20.0)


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
    """Up to `beam_size` (log-probability of the structure, sequence) pairs, best first."""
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
                if state.float_phase:
                    digit = int(logp.argmax())
                    candidates.append((score, seq + [digit], tok.step_grammar(state, digit)))
                    continue
                values, ids = torch.topk(logp, min(beam_size, int(mask.sum())))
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


class CandidateLaw(NamedTuple):
    lead: Any  # leading time derivative; None for a Hamiltonian
    terms: Tuple[Any, ...]
    coefficients: List[float]
    misfit: float
    log_prob: float

    def expression(self) -> Expr:
        if self.lead is None:
            return build_hamiltonian(self.coefficients, self.terms)
        return build_equation(self.lead, self.terms, self.coefficients)


def _fit_laws(rec: Dict[str, Any], candidates: Sequence[Tuple[Any, Tuple[Any, ...], float]],
              field: Optional[ObservedField]) -> List[CandidateLaw]:
    """Fit every (leading derivative, terms, log-probability); laws that cannot be fitted are left out."""
    kind = record_kind(rec)
    parts = {t for lead, terms, _ in candidates for t in (*terms, lead) if t is not None}
    if kind == "field":
        obs = field if field is not None else reconstruct_field(rec)
        columns = {t: weak_column(obs, t) for t in parts}
    else:
        pts = _trajectory_points(rec)
        columns = {t: [-evaluate_scalar(t, {"q": p[1]}) for p in pts] for t in parts}
        columns = {t: c if all(math.isfinite(v) for v in c) else None for t, c in columns.items()}
        energy, ones = [0.5 * p[2] * p[2] for p in pts], [1.0] * len(pts)
    out = []
    for lead, terms, log_prob in candidates:
        if any(columns[t] is None for t in terms):
            continue
        if kind == "field":
            fit: Optional[LinearFit] = _fit([columns[t] for t in terms], columns[lead])
        else:
            fit = _fit([ones] + [columns[t] for t in terms], energy)
        if fit is not None:
            coefficients = fit.coefficients if kind == "field" else fit.coefficients[1:]
            out.append(CandidateLaw(lead, terms, coefficients, 1.0 - fit.r2, log_prob))
    return out


def _candidate_laws(rec: Dict[str, Any], leads: Dict[Any, float], terms: Dict[Any, float], known: Dict[Any, float],
                    field: Optional[ObservedField]) -> List[CandidateLaw]:
    """Fit every subset of `terms`. `leads` and `terms` map to log-probabilities.

    The log-probability of a combination the network did not write is that of its least likely part.
    """
    candidates = []
    for lead, lead_lp in leads.items():
        free = [t for t in terms if t != lead]
        for size in range(1, min(MAX_TERMS[record_kind(rec)], len(free)) + 1):
            for subset in combinations(free, size):
                lp = known.get((lead, frozenset(subset)), min([lead_lp] + [terms[t] for t in subset]))
                candidates.append((lead, subset, lp))
    return _fit_laws(rec, candidates, field)


def _best_law(rec: Dict[str, Any], laws: Sequence[CandidateLaw], rule: SelectionRule) -> Optional[CandidateLaw]:
    n = num_observations(rec)
    return min(laws, key=lambda c: criterion(c.misfit, len(c.terms) + 1, c.log_prob, n, rule), default=None)


def law_structure(kind: str, expr: Expr) -> Optional[Tuple[Any, List[Any]]]:
    """(leading derivative or None, terms) of a PDE or Hamiltonian; None if it is not a sum of such terms."""
    if kind == "field":
        parts = equation_structure(expr)
        return None if parts is None else (parts[0], parts[1])
    split = split_potential(expr)
    return None if split is None else (None, split[1])


def proposed_laws(rec: Dict[str, Any], hyps: Sequence[Hypothesis], tok: CartesianMathTokenizer,
                  field: Optional[ObservedField] = None) -> List[CandidateLaw]:
    """All combinations of the leading derivatives and terms that occur in the hypotheses."""
    kind = record_kind(rec)
    leads: Dict[Any, float] = {}
    terms: Dict[Any, float] = {}
    known: Dict[Any, float] = {}
    for h in hyps:
        if kind not in MAX_TERMS or not verify_grammar_sequence(h.ids, tok):
            continue
        structure = law_structure(kind, parse_prefix_ids(h.ids, tok))
        if structure is None:
            continue
        lead, monos = structure
        leads[lead] = max(leads.get(lead, -math.inf), h.log_prob)
        for m in monos:
            terms[m] = max(terms.get(m, -math.inf), h.log_prob)
        key = (lead, frozenset(monos))
        known[key] = max(known.get(key, -math.inf), h.log_prob)
    return _candidate_laws(rec, leads, terms, known, field) if leads else []


def library_laws(rec: Dict[str, Any], field: Optional[ObservedField] = None) -> List[CandidateLaw]:
    """All combinations of the fixed library of `identification.py`, without a network."""
    if record_kind(rec) == "field":
        leads, library = LEADING_TERMS, FIELD_LIBRARY + (FIRST_ORDER,)
    else:
        leads, library = (None,), POTENTIAL_LIBRARY
    return _candidate_laws(rec, {k: 0.0 for k in leads}, {t: 0.0 for t in library}, {}, field)


class TrainingStructures:
    """The physical structures of a set of training records, for the baselines that know the training data."""

    def __init__(self, tok: CartesianMathTokenizer) -> None:
        self.tok = tok
        self.structures: Dict[str, Dict[Any, Tuple[Any, Tuple[Any, ...], float]]] = {k: {} for k in MAX_TERMS}

    def add(self, rec: Dict[str, Any]) -> None:
        kind = record_kind(rec)
        structure = law_structure(kind, parse_prefix_ids(rec["token_ids"], self.tok)) if kind in MAX_TERMS else None
        if structure is not None:
            self.structures[kind].setdefault((structure[0], frozenset(structure[1])), (structure[0], tuple(structure[1]), 0.0))

    def laws(self, rec: Dict[str, Any], field: Optional[ObservedField] = None) -> List[CandidateLaw]:
        # Sorted, so that ties do not depend on the order of the training records.
        return _fit_laws(rec, sorted(self.structures[record_kind(rec)].values(), key=repr), field)

    def combinations(self, rec: Dict[str, Any], field: Optional[ObservedField] = None) -> List[CandidateLaw]:
        """Every combination of the leading derivatives and terms of these structures."""
        known = sorted(self.structures[record_kind(rec)].values(), key=repr)
        leads = {lead: 0.0 for lead, _, _ in known}
        return _candidate_laws(rec, leads, {t: 0.0 for _, terms, _ in known for t in terms}, {}, field)

    def counts(self) -> Dict[str, int]:
        return {kind: len(v) for kind, v in self.structures.items()}


def _encode(law: Optional[CandidateLaw], rec: Dict[str, Any], tok: CartesianMathTokenizer) -> Optional[List[int]]:
    try:
        return encode_expression(law.expression(), rec["task"], tok) if law is not None else None
    except ValueError:  # a coefficient outside the tokenizer's range
        return None


def recombine(rec: Dict[str, Any], hyps: Sequence[Hypothesis], tok: CartesianMathTokenizer, rules: "SelectionRules",
              field: Optional[ObservedField] = None) -> List[int]:
    """Best subset of the terms the hypotheses contain; other record kinds fall back to `choose`."""
    laws = proposed_laws(rec, hyps[: rules.recombine.beam_size], tok, field)
    return _encode(_best_law(rec, laws, rules.recombine), rec, tok) or choose(rec, hyps, rules.select).ids


def sparse_regression_ic(rec: Dict[str, Any], tok: CartesianMathTokenizer, rules: "SelectionRules",
                         field: Optional[ObservedField] = None) -> Optional[List[int]]:
    """The criterion J on the full term library, without a network."""
    return _encode(_best_law(rec, library_laws(rec, field), rules.library), rec, tok)


def training_structures_ic(rec: Dict[str, Any], structures: TrainingStructures, tok: CartesianMathTokenizer,
                           rules: "SelectionRules", field: Optional[ObservedField] = None) -> Optional[List[int]]:
    """The criterion J over the structures that occur in training, without a network."""
    return _encode(_best_law(rec, structures.laws(rec, field), rules.known), rec, tok)


def training_terms_ic(rec: Dict[str, Any], structures: TrainingStructures, tok: CartesianMathTokenizer,
                      rules: "SelectionRules", field: Optional[ObservedField] = None) -> Optional[List[int]]:
    """The criterion J over all combinations of terms that occur in training, without a network."""
    return _encode(_best_law(rec, structures.combinations(rec, field), rules.terms), rec, tok)


# ---------------------------------------------------------------------------
# Choosing the rule on the validation tier
# ---------------------------------------------------------------------------


def select_rule(wins: Callable[[SelectionRule], int], beams: Sequence[int] = GRID_BEAM,
                lams: Sequence[float] = GRID_LAMBDA, kappas: Sequence[float] = GRID_KAPPA) -> Tuple[SelectionRule, List[Dict[str, Any]]]:
    """Most recoveries over the grid; ties go to the smaller beam, then lam and kappa nearest to 1."""
    grid = [{"beam_size": b, "kappa": k, "lam": lam, "recovered": wins(SelectionRule(b, k, lam))}
            for b in beams for k in kappas for lam in lams]
    best = min(grid, key=lambda g: (-g["recovered"], g["beam_size"], abs(g["lam"] - 1.0), abs(g["kappa"] - 1.0)))
    return SelectionRule(best["beam_size"], best["kappa"], best["lam"]), grid


def load_rules(path: Path) -> SelectionRules:
    stored = json.loads(path.read_text(encoding="utf-8"))["rules"]
    names = [f.name for f in fields(SelectionRules)]
    if sorted(stored) != sorted(names):
        raise ValueError(f"{path} holds rules for {sorted(stored)}, expected {sorted(names)}; run reranking.py again")
    return SelectionRules(**{name: SelectionRule(**stored[name]) for name in names})


def tune(checkpoint: Path, vault_root: Optional[str], per_type: int, dataset_id: Optional[str] = None,
         device_name: Optional[str] = None) -> Dict[str, Any]:
    """Score the validation tier of a hash-split checkpoint and choose the rule there."""
    from cartesian_ai.data_factory import iter_dataset_records, sha256_file
    from cartesian_ai.drive_vault import CartesianVault
    from cartesian_ai.evaluate import ModelPredictor, RecordPool, load_model, summarize_groups
    from cartesian_ai.scoring import score_prediction
    from cartesian_ai.splits import SCHEME_HASH, TRAIN, VAL, SplitConfig, place_record
    from cartesian_ai.train import grammar_constrained_greedy_decode

    device = torch.device(device_name or ("cuda" if torch.cuda.is_available() else "cpu"))
    tok = CartesianMathTokenizer()
    model, cfg, ckpt = load_model(checkpoint, device)
    split = ckpt.get("split")
    if split is None or split["scheme"] != SCHEME_HASH:
        raise ValueError("the rule can be tuned only for a checkpoint that records a hash split")
    split_cfg, pool = SplitConfig.from_dict(split["config"]), RecordPool(per_type)
    structures = TrainingStructures(tok)
    root = CartesianVault(root=vault_root).root / "datasets"
    ids = dataset_id.split(",") if dataset_id else split["dataset_ids"]
    for name in ids:
        for rec in iter_dataset_records(root / name.strip()):
            place = place_record(rec, split_cfg, tok)
            if place.tier == VAL:
                pool.add(rec["sample_type"], place.target_hash, rec, unique=True)
            elif place.tier == TRAIN:
                structures.add(rec)
    records = [r for st in sorted(pool.items) for r in pool.records(st)]
    if not records:
        raise RuntimeError("the validation tier is empty")

    network = ModelPredictor(model, cfg, tok, device, beam_size=3)
    rows: Dict[str, List[Dict[str, Any]]] = {}
    hypotheses: Dict[int, List[List[Hypothesis]]] = {b: [] for b in GRID_BEAM}
    proposed: List[List[CandidateLaw]] = []
    library: List[List[CandidateLaw]] = []
    known: List[List[CandidateLaw]] = []
    combined: List[List[CandidateLaw]] = []
    observed: List[Optional[ObservedField]] = []
    known_scores: Dict[Tuple[int, Tuple[int, ...]], Dict[str, Any]] = {}

    def score(i: int, ids: Optional[Sequence[int]]) -> Dict[str, Any]:
        key = (i, tuple(ids or ()))
        if key not in known_scores:
            known_scores[key] = score_prediction(records[i], list(key[1]), tok, observed[i])
        return known_scores[key]

    def add(method: str, i: int, ids: Optional[Sequence[int]]) -> None:
        rec = records[i]
        rows.setdefault(method, []).append(
            {**score(i, ids), "id": rec["id"], "sample_type": rec["sample_type"], "noise_level": rec.get("noise_level")})

    for i, rec in enumerate(records):
        field = reconstruct_field(rec) if record_kind(rec) == "field" else None
        observed.append(field)
        done: Dict[Tuple[int, ...], Hypothesis] = {}
        for beam in GRID_BEAM:
            pairs = network.structure_hypotheses(rec, beam)
            fresh = [p for p in pairs if tuple(p[1]) not in done]
            done.update((tuple(h.ids), h) for h in describe(rec, fresh, tok, field))
            hypotheses[beam].append([done[tuple(ids)]._replace(log_prob=lp) for lp, ids in pairs])
        proposed.append([])
        library.append(library_laws(rec, field) if record_kind(rec) in MAX_TERMS else [])
        known.append(structures.laws(rec, field) if record_kind(rec) in MAX_TERMS else [])
        combined.append(structures.combinations(rec, field) if record_kind(rec) in MAX_TERMS else [])
        add("model", i, network.first(rec))
        add("model_reranked", i, network.reranked(rec, field))
        points, raster = network.tensors(rec)
        add("model_greedy", i, grammar_constrained_greedy_decode(
            model, tok, points.unsqueeze(0), raster.unsqueeze(0), [rec["token_ids"][1]], cfg.max_seq_len)[0])
        if (i + 1) % 100 == 0:
            print(f"[Rerank] validation {i + 1}/{len(records)}", flush=True)

    every = range(len(records))
    physics = [i for i in every if record_kind(records[i]) in MAX_TERMS]

    def wins_selected(rule: SelectionRule) -> int:
        return sum(bool(score(i, choose(records[i], hypotheses[rule.beam_size][i], rule).ids)["recovered"]) for i in every)

    def wins_law(laws: Sequence[Sequence[CandidateLaw]]) -> Callable[[SelectionRule], int]:
        return lambda rule: sum(
            bool(score(i, _encode(_best_law(records[i], laws[i], rule), records[i], tok))["recovered"]) for i in physics)

    select, grid = select_rule(wins_selected, beams=GRID_BEAM)
    for i in physics:
        proposed[i] = proposed_laws(records[i], hypotheses[select.beam_size][i], tok, observed[i])
    baselines = {
        name: select_rule(wins_law(laws), beams=(select.beam_size,), lams=(0.0,), kappas=GRID_KAPPA_BASELINE)
        for name, laws in (("library", library), ("known", known), ("terms", combined))
    }
    rules = SelectionRules(
        select=select,
        recombine=select_rule(wins_law(proposed), beams=(select.beam_size,))[0],
        **{name: rule for name, (rule, _) in baselines.items()},
    )
    for i in every:
        hyps = hypotheses[select.beam_size][i]
        add("model_selected", i, choose(records[i], hyps, select).ids)
        add("model_recombined", i, recombine(records[i], hyps, tok, rules, observed[i]))
        if record_kind(records[i]) in MAX_TERMS:
            add("sparse_regression_ic", i, _encode(_best_law(records[i], library[i], rules.library), records[i], tok))
            add("training_structures_ic", i, _encode(_best_law(records[i], known[i], rules.known), records[i], tok))
            add("training_terms_ic", i, _encode(_best_law(records[i], combined[i], rules.terms), records[i], tok))
    return {
        "report": "selection rules chosen on the validation tier",
        "checkpoint_sha256": sha256_file(checkpoint),
        "dataset_ids": ids,
        "rules": asdict(rules),
        "num_validation_records": len(records),
        "recovered_by_any_hypothesis": {
            str(b): sum(any(score(i, h.ids)["recovered"] for h in hypotheses[b][i]) for i in every) for b in GRID_BEAM},
        "grid": grid,
        "baseline_grids": {name: g for name, (_, g) in baselines.items()},
        "training_structures": structures.counts(),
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
    print(f"[Rerank] rules {report['rules']}")
    for name, r in report["results"].items():
        o = r["overall"]
        print(f"  {name:22} skeleton {o['skeleton_match']['count']}/{o['skeleton_match']['n']}  "
              f"recovered {o['recovered']['count']}/{o['recovered']['n']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
