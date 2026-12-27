"""A closed list of training structures for functions, derivatives and curves: a baseline without a network.

    closed_list.py --legacy-preset v1 --vault-root VAULT --rows implicate_v1_rows.jsonl --out v1.json --rows-out v1_rows.jsonl
    closed_list.py --legacy-preset v1 --vault-root VAULT --tune --out v1_tuning.json

`reranking.training_structures_ic` answers a physics record with the best law of the short list of structures
that occur in training. This module does the same for explicit_1d, symbolic_diff and implicit_2d of the
released models (v0, v1, v2, physics-45m), whose constants also sit inside sin, exp, sqrt and quotients:

  1. Every canonical skeleton of the training part of the corpus (all records, not a sample) is one structure.
  2. Each structure is fitted to the points of the record by nonlinear least squares from NUM_STARTS starts.
     Starts are constants of training records of this structure: up to SCREENED of them, drawn at random with a
     fixed seed, are compared with the points; the best NUM_BEST and the first NUM_SPREAD of the draw are fitted.
     Nothing about the true law is used.
  3. The structure with the smallest J = n ln(max(misfit, floor)) + kappa ln(n) k - 2 lam log p is returned, as in
     `reranking.criterion`. k counts the constants of the canonical skeleton, as there; p is the share of the
     structure among the training records of the same task token (the network's prior takes this place there).

What is fitted. The network receives 64 points (and a raster of the same graph) and a task token.
  explicit_1d     points (x, f(x)), answer f. Residual y - f(x).
  symbolic_diff   points (x, f(x)) as well, but the answer is f'. Residual y - (c + integral of f'), with the best c.
  implicit_2d     points on F(x, y) = 0, answer F. Residual F / |grad F|, the distance used by `scoring.refine`; it
                  does not change when F is scaled. The first coefficient of the canonical form is fixed at 1,
                  so the zero function is not among the candidates.

Task tokens. In v0 and v1 half of the explicit_1d records and all symbolic_diff records carry <TASK:DATA_REG>, so
the input does not say whether f or f' is wanted. In v2 and physics-45m each type has its own token. Hence two methods:

  closed_list             knows the type of the record, as the refinement constants and `model_selected`
                          do (their misfit is that of the record's type)
  closed_list_token_only  receives exactly the input of the network. If several types share the token, it first
                          decides which type the record has: the structures of the inputs f of these types in training
                          are fitted to the points, and J is minimized with p the share of (type, structure). The
                          structure of the input of a symbolic_diff record is known from the expression f that the
                          corpus stores with it; the network saw only its points. Then it goes on as closed_list.

They differ only for <TASK:DATA_REG> in v0 and v1. Two further methods know the type like closed_list and use the
same fits; they show how far the comparison depends on the rule:

  closed_list_network_rule  the rule of `model_selected` (reranking.DEFAULT_RULES.select). RULE was tuned on the
                            generators of the scored records, the rule of the network was not
  closed_list_constants     RULE, and a prior on the constants: J - 2 sum_i log p_i. The generators round
                            most constants to 0.01, which closed_list ignores. p_i = q_i 0.01 / (2 ROUND) if the
                            fitted constant is within ROUND of a multiple of 0.01, else 1 - q_i, with q_i the share of
                            such multiples among the training constants at this place. Of equal fits of one
                            structure the largest sum counts. Exploratory: it was added
                            after the scores of the network and of closed_list had been seen. ROUND was set once.

nearest_of_all is `NearestNeighbour` of evaluate.py over the whole training part instead of a sample of it.

A quadratic with a shared token remains undecidable: f and f' are both plausible answers, for the list and for the
network. For symbolic_diff a cos(b x + c) and a sin(b x + c + pi/2) are one function with two skeletons; `recovered`
counts one of them. The points do not tell them apart, but the constants can: only one phase has two decimals.

The answer is scored by `scoring.score_prediction` like every other. kappa, lam and floor were chosen by --tune on new
records drawn from the old generators with a seed of their own (TUNING_SEED), the same 300 laws for every preset; no
scored record was used. RULE is the best cell of the grid summed over the four presets, for both methods.
Needs NumPy, no PyTorch and no checkpoint.
"""

from __future__ import annotations

import argparse
import datetime as dt
import itertools
import json
import math
import multiprocessing
import random
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, List, NamedTuple, Optional, Sequence, Tuple

try:
    import numpy as np
except ImportError:
    np = None  # type: ignore

_RESEARCH_AI_ROOT = Path(__file__).resolve().parent.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai import canonical  # noqa: E402
from cartesian_ai.canonical import canonical_form, is_equation_record  # noqa: E402
from cartesian_ai.data_factory import Binary, Const, Expr, Unary, Var, iter_dataset_records, parse_prefix_ids  # noqa: E402
from cartesian_ai.drive_vault import CartesianVault  # noqa: E402
from cartesian_ai.reranking import DEFAULT_RULES, GRID_KAPPA_BASELINE, SelectionRule, criterion  # noqa: E402
from cartesian_ai.scoring import encode_expression, record_kind, score_prediction  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

TYPES = ("explicit_1d", "implicit_2d", "symbolic_diff")
RULE = SelectionRule(kappa=3.0, lam=1.0, floor=1e-12)
ROUND = 2e-4  # the points fix a constant to about 1e-5 to 1e-4


class Method(NamedTuple):
    type_known: bool = True
    rule: SelectionRule = RULE
    constants: bool = False  # with the prior on the constants


METHODS = {
    "closed_list": Method(),
    "closed_list_token_only": Method(type_known=False),
    "closed_list_network_rule": Method(rule=DEFAULT_RULES.select),
    "closed_list_constants": Method(constants=True),
}
NEAREST = "nearest_of_all"
GRID_LAMBDA = (0.0, 1.0)
GRID_FLOOR = (1e-9, 1e-10, 1e-11, 1e-12)  # the rounding of the points leaves a misfit of about 1e-12 to 1e-10
TUNING_SEED = 20261227
SCREENED = 1024
NUM_BEST = 8
NUM_SPREAD = 8
NUM_STARTS = NUM_BEST + NUM_SPREAD
MAX_ITERATIONS = 80


# ---------------------------------------------------------------------------
# A canonical skeleton as a function of its constants
# ---------------------------------------------------------------------------


class Structure:
    """Evaluates and prints one canonical skeleton; the constants are in the order of `CanonicalForm.constants`."""

    def __init__(self, expr: Expr, equation: bool) -> None:
        terms = canonical._nf(expr)
        if equation:
            terms = canonical._scale(terms, 1.0 / terms[0][0])
        self.equation = equation
        form = canonical_form(expr, equation)
        self.skeleton = form.skeleton
        self.count = 0
        self.tree = self._index(terms, equation)
        assert self.count == len(form.constants)

    def _index(self, terms: Any, skip_lead: bool) -> List[Any]:
        """[(index of the coefficient or None for a fixed 1, [(base, exponent)])] in the order of canonical._collect."""
        out = []
        for i, (_, factors) in enumerate(terms):
            index = None
            if not (skip_lead and i == 0):
                index, self.count = self.count, self.count + 1
            parts = []
            for base, exponent in factors:
                if base[0] == "var":
                    parts.append((base, exponent))
                elif base[0] == "sum":
                    parts.append((("sum", self._index(base[1], True)), exponent))
                elif base[1] in _FUNCTIONS and len(base) == 3:
                    parts.append((("fn", base[1], self._index(base[2], False)), exponent))
                else:
                    raise ValueError(f"no closed-list form for {base[1]!r}")
            out.append((index, parts))
        return out

    def evaluate(self, constants: Any, variables: Dict[str, Any]) -> Tuple[Any, Dict[str, Any]]:
        """Values and derivatives by each variable; constants (batch, count), variables (points,)."""
        with np.errstate(all="ignore"):
            return self._sum(self.tree, constants, variables)

    def _sum(self, tree: List[Any], c: Any, variables: Dict[str, Any]) -> Tuple[Any, Dict[str, Any]]:
        value: Any = 0.0
        slope: Dict[str, Any] = {v: 0.0 for v in variables}
        for index, parts in tree:
            scale = 1.0 if index is None else c[:, index, None]
            term: Any = 1.0
            d_term: Dict[str, Any] = {v: 0.0 for v in variables}
            for base, n in parts:
                if base[0] == "var":
                    u, du = variables[base[1]], {v: float(v == base[1]) for v in variables}
                elif base[0] == "sum":
                    u, du = self._sum(base[1], c, variables)
                else:
                    arg, d_arg = self._sum(base[2], c, variables)
                    u, first = _FUNCTIONS[base[1]](arg)
                    du = {v: first * d for v, d in d_arg.items()}
                if n != 1:
                    du = {v: n * u ** (n - 1.0) * d for v, d in du.items()}
                    u = u ** float(n)
                d_term = {v: d_term[v] * u + term * du[v] for v in variables}
                term = term * u
            value = value + scale * term
            slope = {v: slope[v] + scale * d_term[v] for v in variables}
        return value, slope

    def expression(self, constants: Sequence[float]) -> Expr:
        """The law with all constants written out, so that a later refinement can move each of them."""

        def total(tree: List[Any]) -> Expr:
            out: Optional[Expr] = None
            for index, parts in tree:
                term: Optional[Expr] = None if index is None else Const(float(constants[index]))
                for base, n in parts:
                    e: Expr = Var(base[1]) if base[0] == "var" else total(base[1]) if base[0] == "sum" else Unary(base[1], total(base[2]))
                    if abs(n) != 1:
                        e = Binary("^", e, Const(float(abs(n))))
                    if n < 0:
                        term = Binary("/", term if term is not None else Const(1.0), e)
                    else:
                        term = e if term is None else Binary("*", term, e)
                assert term is not None
                out = term if out is None else Binary("+", out, term)
            assert out is not None
            return out

        return total(self.tree)


def _exp(u: Any) -> Tuple[Any, Any]:
    v = np.where(u <= 30.0, np.exp(np.minimum(u, 30.0)), np.nan)  # the same limit as Expr.eval_scalar
    return v, v


#: name -> (value, derivative)
_FUNCTIONS: Dict[str, Callable[[Any], Tuple[Any, Any]]] = {
    "sin": lambda u: (np.sin(u), np.cos(u)),
    "cos": lambda u: (np.cos(u), -np.sin(u)),
    "exp": _exp,
    "ln": lambda u: (np.log(u), 1.0 / u),
    "sqrt": lambda u: (np.sqrt(u), 0.5 / np.sqrt(u)),
    "abs": lambda u: (np.abs(u), np.sign(u)),
}


# ---------------------------------------------------------------------------
# Fitting one structure to one record
# ---------------------------------------------------------------------------


class Fit(NamedTuple):
    constants: List[float]
    misfit: float
    ties: Tuple[Any, ...] = ()  # all end points that fit equally well, `constants` among them


def _residuals(structure: Structure, sample_type: str, points: Sequence[Sequence[float]]) -> Tuple[Callable[[Any], Any], float]:
    """(constants (batch, k) -> residuals (batch, points), sum of squares that a misfit of 1 stands for)."""
    pts = np.asarray(points, dtype=np.float64)
    if sample_type == "implicit_2d":
        env = {"x": pts[:, 0], "y": pts[:, 1]}

        def curve(c: Any) -> Any:
            f, d = structure.evaluate(c, env)
            with np.errstate(all="ignore"):
                g = np.hypot(d["x"], d["y"])
                return np.where(g > 1e-9, f / g, np.nan)

        return curve, 1.0
    pts = pts[np.argsort(pts[:, 0], kind="stable")]
    x, y = pts[:, 0], pts[:, 1]
    total = max(float((y * y).sum()), 1e-300)
    if sample_type == "explicit_1d":
        return lambda c: structure.evaluate(c, {"x": x})[0] - y, total
    # Gauss-Legendre with 4 nodes per interval: the error is far below the rounding of the points.
    nodes, weights = np.polynomial.legendre.leggauss(4)
    half = 0.5 * np.diff(x)
    inner = (0.5 * (x[1:] + x[:-1])[:, None] + half[:, None] * nodes).ravel()

    def derivative(c: Any) -> Any:
        f = np.broadcast_to(structure.evaluate(c, {"x": inner})[0], (len(c), len(inner)))
        steps = (f.reshape(len(c), len(half), 4) * weights).sum(2) * half
        r = np.concatenate([np.zeros((len(c), 1)), np.cumsum(steps, axis=1)], axis=1) - y
        return r - r.mean(1, keepdims=True)

    return derivative, total


def _cost(r: Any) -> Any:
    with np.errstate(all="ignore"):
        c = (r * r).sum(1)
    return np.where(np.isfinite(c), c, np.inf)


def least_squares(fn: Callable[[Any], Any], starts: Any, scale: Any, enough: float) -> Tuple[Any, float]:
    """Levenberg-Marquardt from all starts at once, with a central-difference Jacobian. Returns the best end points.

    On equidistant points sin(b x) equals sin((b - 2 pi / dx) x), so several end points can fit equally well. Among
    those below `enough` or within 0.1% of the best the one with the smallest constants in units of `scale` comes first.
    """
    p = np.array(starts, dtype=np.float64)
    k = p.shape[1]
    r = fn(p)
    cost = _cost(r)
    lam = np.full(len(p), 1e-3)
    active = np.isfinite(cost)
    if not active.any():
        return p[:1], math.inf
    if k == 0:
        return p[:1], float(cost[0])
    stalled = np.zeros(len(p), dtype=int)
    for _ in range(MAX_ITERATIONS):
        active &= cost > enough
        i = np.flatnonzero(active)
        if not len(i):
            break
        h = 1e-6 * np.maximum(1.0, np.abs(p[i]))
        steps = np.eye(k)[None] * h[:, None, :]
        moved = np.concatenate([p[i, None] + steps, p[i, None] - steps], axis=1).reshape(-1, k)
        values = fn(moved).reshape(len(i), 2, k, -1)
        jac = (values[:, 0] - values[:, 1]) / (2.0 * h[:, :, None])
        usable = np.isfinite(jac).all((1, 2))
        jac = np.where(usable[:, None, None], jac, 0.0)
        normal = jac @ jac.transpose(0, 2, 1)
        gradient = (jac @ r[i][:, :, None])[:, :, 0]
        diagonal = np.einsum("bjj->bj", normal)
        damping = lam[i, None] * (diagonal + 1e-9 * (1.0 + diagonal.max(1, keepdims=True)))
        step = np.linalg.solve(normal + np.eye(k)[None] * damping[:, None, :], -gradient[:, :, None])[:, :, 0]
        candidate = p[i] + step
        r_new = fn(candidate)
        new = _cost(r_new)
        better = new < cost[i]
        gain = np.where(better, cost[i] - np.where(better, new, 0.0), 0.0)
        stalled[i] = np.where(better & (gain > 1e-9 * cost[i]), 0, stalled[i] + 1)
        j = i[better]
        p[j], r[j], cost[j] = candidate[better], r_new[better], new[better]
        lam[i] = np.where(better, np.maximum(lam[i] * 0.2, 1e-12), lam[i] * 6.0)
        active[i] = usable & (stalled[i] < 12) & (lam[i] < 1e12)
    size = np.where(cost <= max(enough, 1.001 * float(cost.min())), (np.abs(p) / scale).sum(1), np.inf)
    order = np.argsort(size, kind="stable")[: int(np.isfinite(size).sum())]
    return p[order], float(cost[order[0]])


# ---------------------------------------------------------------------------
# The list
# ---------------------------------------------------------------------------


@dataclass
class Entry:
    structure: Structure
    sample_type: str
    residual: str  # the sample type whose residual is fitted; explicit_1d for the input f of a derivative
    count: int  # training records with this structure
    constants: Any  # (at most SCREENED, k): constants of a fixed random draw of these records

    def round_shares(self) -> Any:
        """Per constant, the share of multiples of 0.01 in the draw; never 0 or 1."""
        return (_is_round(self.constants, 1e-8).sum(0) + 0.5) / (len(self.constants) + 1.0)


def _is_round(values: Any, tolerance: float) -> Any:
    return np.abs(values - np.round(values, 2)) < tolerance


def log_prior_of_constants(entry: Entry, constants: Sequence[float]) -> float:
    if not len(constants):
        return 0.0
    q = entry.round_shares()
    p = np.where(_is_round(np.array(constants), ROUND), q * 0.01 / (2.0 * ROUND), 1.0 - q)
    return float(np.log(p).sum())


class Candidates(NamedTuple):
    answers: List[Tuple[Entry, Fit]]
    inputs: List[Tuple[Entry, Fit]]


class _Table:
    """Constants of the training records by (task token, type, skeleton)."""

    def __init__(self) -> None:
        self.constants: Dict[Tuple[str, str, str], List[Tuple[float, ...]]] = {}
        self.first: Dict[Tuple[str, str, str], Structure] = {}

    def add(self, rec: Dict[str, Any], expr: Expr, equation: bool) -> None:
        form = canonical_form(expr, equation)
        key = (rec["task"], rec["sample_type"], form.skeleton)
        self.constants.setdefault(key, []).append(form.constants)
        if key not in self.first:
            self.first[key] = Structure(expr, equation)

    def entries(self, residual: Callable[[str], str]) -> Dict[str, List[Entry]]:
        out: Dict[str, List[Entry]] = {}
        for key in sorted(self.constants):
            members = self.constants[key]
            drawn = random.Random("closed-list:" + "|".join(key)).sample(members, min(SCREENED, len(members)))
            table = np.array(drawn, dtype=np.float64).reshape(len(drawn), -1)
            out.setdefault(key[0], []).append(Entry(self.first[key], key[1], residual(key[1]), len(members), table))
        return out


def _ranked(pool: Sequence[Tuple[Entry, Fit]], n: int, rule: SelectionRule, constants: bool = False) -> List[Tuple[Entry, Fit]]:
    """By J; ties go to the more frequent structure, then to the first by name."""
    total = sum(e.count for e, _ in pool)

    def order(ef: Tuple[Entry, Fit]) -> Tuple[Any, ...]:
        e, f = ef
        j = criterion(f.misfit, e.structure.skeleton.count("C"), math.log(e.count / total), n, rule)
        if constants:
            # a sin(b x + c) is -a sin(b x + c + pi): of equal fits the one with the best constants counts.
            j -= 2.0 * max(log_prior_of_constants(e, c) for c in f.ties or (f.constants,))
        return (j, -e.count, e.sample_type, e.structure.skeleton)

    return sorted(pool, key=order)


class ClosedList:
    """Task token -> structures of the training records with that token."""

    def __init__(self, records: Iterable[Dict[str, Any]], tok: CartesianMathTokenizer) -> None:
        self.tok = tok
        answers = _Table()
        inputs = _Table()
        for rec in records:
            if rec["sample_type"] not in TYPES:
                continue
            expr, equation = parse_prefix_ids(rec["token_ids"], tok), is_equation_record(rec)
            answers.add(rec, expr, equation)
            if rec["sample_type"] == "symbolic_diff":
                source = parse_prefix_ids(rec["source_token_ids"], tok)
                assert isinstance(source, Unary) and source.op == "diff_x"
                inputs.add(rec, source.arg, False)
            elif rec["sample_type"] == "explicit_1d":
                inputs.add(rec, expr, False)
        self.entries = answers.entries(lambda st: st)
        self.inputs = {task: es for task, es in inputs.entries(lambda st: "explicit_1d").items()
                       if len({e.sample_type for e in es}) > 1}

    def fit(self, entry: Entry, rec: Dict[str, Any]) -> Fit:
        fn, total = _residuals(entry.structure, entry.residual, rec["points"])
        cost = _cost(fn(entry.constants))
        chosen = list(dict.fromkeys([int(i) for i in np.argsort(cost, kind="stable")[:NUM_BEST]]
                                    + list(range(min(NUM_SPREAD, len(cost))))))
        scale = np.maximum(np.abs(entry.constants).max(0, initial=0.0), 1e-9)
        ends, best = least_squares(fn, entry.constants[chosen], scale, 1e-13 * total)
        return Fit([float(v) for v in ends[0]], best / total, tuple(ends))

    def candidates(self, rec: Dict[str, Any]) -> "Candidates":
        """Every structure of the record's task token, fitted; the inputs only if the token leaves the type open."""
        return Candidates([(e, self.fit(e, rec)) for e in self.entries.get(rec["task"], [])],
                          [(e, self.fit(e, rec)) for e in self.inputs.get(rec["task"], [])])

    def choose(self, rec: Dict[str, Any], fits: "Candidates", rule: SelectionRule, type_known: bool,
               constants: bool = False) -> Optional[List[int]]:
        """Token ids of the structure with the smallest J among those of the type; None if none can be fitted."""
        n, sample_type = len(rec["points"]), rec["sample_type"] if type_known else None
        if sample_type is None and fits.inputs:
            sample_type = _ranked(fits.inputs, n, rule)[0][0].sample_type
        pool = [(e, f) for e, f in fits.answers if sample_type in (None, e.sample_type)]
        for entry, fit in _ranked(pool, n, rule, constants):
            if not math.isfinite(fit.misfit):
                break
            try:
                return encode_expression(entry.structure.expression(fit.constants), rec["task"], self.tok)
            except ValueError:  # a constant outside the tokenizer's range: the next structure
                continue
        return None

    def counts(self) -> Dict[str, Dict[str, int]]:
        out: Dict[str, Dict[str, int]] = {}
        for task, entries in self.entries.items():
            for e in entries:
                out.setdefault(task, {}).setdefault(e.sample_type, 0)
                out[task][e.sample_type] += 1
        return out


# ---------------------------------------------------------------------------
# Records, runs and reports
# ---------------------------------------------------------------------------


def training_records(dirs: Sequence[Path], val_ratio: float = 0.1, seed: int = 2026) -> Iterator[Dict[str, Any]]:
    """The training part of the random split of the released runs, as in `evaluate.select_legacy_split`."""
    from cartesian_ai.train import legacy_split_indices

    total = sum(json.loads((d / "manifest.json").read_text(encoding="utf-8"))["total_samples"] for d in dirs)
    held = set(legacy_split_indices(total, val_ratio, seed)[0])
    for i, rec in enumerate(r for d in dirs for r in iter_dataset_records(d)):
        if i not in held:
            yield rec


def nearest_of_all(records: Iterable[Dict[str, Any]]) -> Callable[[Dict[str, Any]], Optional[List[int]]]:
    """`evaluate.NearestNeighbour` over a stream: only the features and the answers stay in memory."""
    from cartesian_ai.evaluate import NearestNeighbour

    features: Dict[int, List[Any]] = {}
    answers: Dict[int, List[Dict[str, Any]]] = {}
    for rec in records:
        task = rec["token_ids"][1]
        features.setdefault(task, []).append(NearestNeighbour._features(rec))
        answers.setdefault(task, []).append({"token_ids": rec["token_ids"]})
    out = NearestNeighbour([])
    for task in list(features):
        x = np.stack(features.pop(task))
        mean, std = x.mean(0, dtype=np.float64).astype(np.float32), x.std(0, dtype=np.float64).astype(np.float32) + 1e-6
        out.tables[task] = ((x - mean) / std, mean, std, answers[task])
    return out


_STATE: Tuple[Any, ...] = ()


def _score(index: int) -> Tuple[List[Dict[str, Any]], float]:
    records, closed = _STATE
    rec, out = records[index], []
    start = time.perf_counter()
    fits = closed.candidates(rec)
    seconds = time.perf_counter() - start
    for name, m in METHODS.items():
        out.append(_row(name, rec, closed.choose(rec, fits, m.rule, m.type_known, m.constants), closed.tok))
    return out, seconds


def _row(method: str, rec: Dict[str, Any], ids: Optional[Sequence[int]], tok: CartesianMathTokenizer) -> Dict[str, Any]:
    row = score_prediction(rec, ids or [], tok)
    row.update(id=rec["id"], sample_type=rec["sample_type"], noise_level=None, truth=rec["expression_infix"], task=rec["task"])
    return {"method": method, **row}


def _tune(index: int) -> List[Tuple[Tuple[bool, float, float, float], str, bool]]:
    """((type known, kappa, lam, floor), sample type, recovered) over the grid, for one record."""
    records, closed = _STATE
    rec = records[index]
    fits = closed.candidates(rec)
    known: Dict[Tuple[int, ...], bool] = {}
    out = []
    for type_known in (True, False):
        for kappa, lam, floor in itertools.product(GRID_KAPPA_BASELINE, GRID_LAMBDA, GRID_FLOOR):
            ids = tuple(closed.choose(rec, fits, SelectionRule(kappa=kappa, lam=lam, floor=floor), type_known) or ())
            if ids not in known:
                known[ids] = bool(score_prediction(rec, ids, closed.tok)["recovered"])
            out.append(((type_known, kappa, lam, floor), rec["sample_type"], known[ids]))
    return out


def _run(worker: Callable[[int], Any], records: Sequence[Dict[str, Any]], closed: ClosedList, workers: int) -> List[Any]:
    global _STATE
    _STATE = (records, closed)
    if workers < 2:
        return [worker(i) for i in range(len(records))]
    with multiprocessing.get_context("fork").Pool(workers) as pool:
        return pool.map(worker, range(len(records)), chunksize=1)


def compare_rows(path: Path, groups: Dict[str, List[Dict[str, Any]]], baselines: Dict[str, Callable[[Any], Any]],
                 tok: CartesianMathTokenizer) -> Dict[str, Any]:
    """Check that the records are those of a rows file of evaluate.py: ids, true laws and baseline scores."""
    from cartesian_ai.evaluate import _json_number

    stored: Dict[Tuple[str, str], Dict[str, Dict[str, Any]]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        stored.setdefault((row["group"], row["method"]), {})[row["id"]] = row
    out: Dict[str, Any] = {"records": 0, "ids_equal": True, "truths_equal": True, "baseline_rows_compared": 0,
                           "baseline_rows_different": 0}
    for group, records in groups.items():
        out["records"] += len(records)
        for name, predict in baselines.items():
            rows = stored[(group, name)]
            out["ids_equal"] &= set(rows) == {r["id"] for r in records}
            for rec in records:
                row = rows.get(rec["id"], {})
                out["truths_equal"] &= row.get("truth") == rec["expression_infix"]
                new = score_prediction(rec, predict(rec) or [], tok)
                # The fitted numbers may differ in the last digits between processors; the answer and its marks may not.
                keys = ("valid", "exact_tokens", "exact_canonical", "skeleton_match", "recovered", "predicted")
                out["baseline_rows_compared"] += 1
                out["baseline_rows_different"] += any(
                    (_json_number(new[k]) if isinstance(new.get(k), float) else new.get(k)) != row.get(k) for k in keys)
    return out


def main(argv: Optional[Sequence[str]] = None) -> int:
    from cartesian_ai import evaluate as ev
    from cartesian_ai.data_factory import sha256_file

    p = argparse.ArgumentParser(description="Closed list of training structures on the held-out records of a released model.")
    p.add_argument("--legacy-preset", choices=sorted(ev.LEGACY_PRESETS), required=True)
    p.add_argument("--vault-root", default=None, help="Holds or receives the regenerated corpus.")
    p.add_argument("--per-type", type=int, default=100, help="As in the evaluate.py run to compare with.")
    p.add_argument("--baseline-train-limit", type=int, default=20000, help="As in evaluate.py; used for --rows only.")
    p.add_argument("--rows", type=Path, default=None, help="Rows file of evaluate.py; stop unless the records are the same.")
    p.add_argument("--tune", action="store_true", help="Score the grid of rules on new records instead of the held-out ones.")
    p.add_argument("--tuning-seed", type=int, default=TUNING_SEED)
    p.add_argument("--sr-bench", type=Path, default=None, help="Also answer the problems of this cartesian_sr_bench.json.")
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--rows-out", type=Path, default=None)
    args = p.parse_args(argv)
    if args.per_type < 1 or args.workers < 1:
        p.error("--per-type and --workers must be positive")
    if np is None:
        raise RuntimeError("closed_list.py needs NumPy")

    started = time.time()
    tok = CartesianMathTokenizer()
    dirs = ev.preset_directories(CartesianVault(root=args.vault_root), args.legacy_preset)
    skeletons: Dict[str, set] = {}

    def watched() -> Iterator[Dict[str, Any]]:
        for rec in training_records(dirs):
            skeletons.setdefault(rec["sample_type"], set()).add(_skeleton(rec, tok))
            yield rec

    closed = ClosedList(watched(), tok)
    report: Dict[str, Any] = {
        "report": "Closed list of training structures, fitted without a network",
        "preset": args.legacy_preset,
        "rule": {k: v for k, v in asdict(RULE).items() if k != "beam_size"},
        "round": ROUND,
        "starts": {"best_of_screened_training_constants": NUM_BEST, "random_training_constants": NUM_SPREAD, "screened": SCREENED},
        "structures": [
            {"task": task, "sample_type": e.sample_type, "skeleton": e.structure.skeleton, "training_records": e.count}
            for task, entries in closed.entries.items() for e in entries
        ],
    }
    if args.tune:
        fresh = [r for r in ev.fresh_legacy_records(args.legacy_preset, args.tuning_seed, args.per_type) if r["sample_type"] in TYPES]
        cells: Dict[Tuple[bool, float, float, float], Dict[str, int]] = {}
        for result in _run(_tune, fresh, closed, args.workers):
            for cell, st, recovered in result:
                cells.setdefault(cell, dict.fromkeys(TYPES, 0))[st] += recovered
        report["tuning"] = {
            "generator_seed": args.tuning_seed, "records_per_type": args.per_type,
            "grid": [{"type_known": t, "kappa": k, "lam": lam, "floor": floor, "recovered": sum(c.values()), **c}
                     for (t, k, lam, floor), c in cells.items()],
        }
    else:
        groups, train_sample, info = ev.select_legacy_split(
            dirs, ev.LEGACY_PRESETS[args.legacy_preset]["known"], args.per_type, args.baseline_train_limit if args.rows else 0, tok)
        report["selection"] = {"max_records_per_group_and_sample_type": args.per_type, **info}
        if args.rows:
            constant, nearest = ev.ConstantGuess(train_sample, tok), ev.NearestNeighbour(train_sample)
            check = compare_rows(args.rows, groups, {"constant_guess": constant, "nearest_neighbour": nearest}, tok)
            report["comparison_with_rows"] = {"sha256": sha256_file(args.rows), **check}
            print(f"[ClosedList] comparison with {args.rows.name}: {check}", flush=True)
            if not (check["ids_equal"] and check["truths_equal"]) or check["baseline_rows_different"]:
                raise RuntimeError(f"the records differ from those of {args.rows}")
            nearest_all = nearest_of_all(training_records(dirs))
        seen = {g: {r["id"]: _skeleton(r, tok) in skeletons[r["sample_type"]] for r in records} for g, records in groups.items()}
        report["skeleton_in_training"] = {
            g: {st: {"count": sum(seen[g][r["id"]] for r in records if r["sample_type"] == st),
                     "n": sum(r["sample_type"] == st for r in records)} for st in sorted({r["sample_type"] for r in records})}
            for g, records in groups.items()
        }
        rows: List[Dict[str, Any]] = []
        report["results"], seconds = {}, []
        for group, records in groups.items():
            scored = [r for r in records if r["sample_type"] in TYPES]
            by_method: Dict[str, List[Dict[str, Any]]] = {m: [] for m in METHODS}
            for result, spent in _run(_score, scored, closed, args.workers):
                seconds.append(spent)
                for row in result:
                    by_method[row["method"]].append(row)
                    rows.append({"group": group, "skeleton_in_training": seen[group][row["id"]], **row})
            if args.rows:
                by_method[NEAREST] = [_row(NEAREST, rec, nearest_all(rec), tok) for rec in records]
                rows += [{"group": group, "skeleton_in_training": seen[group][row["id"]], **row} for row in by_method[NEAREST]]
            report["results"][group] = {m: ev.summarize_groups(r, 200) for m, r in by_method.items()}
        if args.sr_bench:
            problems, _ = ev.sr_bench_records(args.sr_bench, num_dims=2)  # the released models have two input columns
            answers = [row for result, _ in _run(_score, problems, closed, args.workers) for row in result]
            report["sr_bench"] = {
                "num_problems": len(problems),
                "skeleton_in_training": [r["id"] for r in problems if _skeleton(r, tok) in skeletons[r["sample_type"]]],
                **{m: {"recovered_ids": [r["id"] for r in answers if r["method"] == m and r["recovered"]]} for m in METHODS},
            }
        report["seconds_per_record"] = {"mean": round(sum(seconds) / len(seconds), 3), "max": round(max(seconds), 3)}
        if args.rows_out:
            args.rows_out.parent.mkdir(parents=True, exist_ok=True)
            with args.rows_out.open("w", encoding="utf-8") as f:
                for row in rows:
                    f.write(json.dumps({k: ev._json_number(v) if isinstance(v, float) else v for k, v in row.items()}) + "\n")
        for group, methods in report["results"].items():
            for name, r in methods.items():
                print(f"  {group} {name:24} " + "  ".join(
                    f"{st} {s['recovered']['count']}/{s['recovered']['n']}" for st, s in r["by_sample_type"].items() if "recovered" in s))
    report["finished_at_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
    report["minutes"] = round((time.time() - started) / 60, 1)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    return 0


def _skeleton(rec: Dict[str, Any], tok: CartesianMathTokenizer) -> str:
    """The skeleton as `scoring.skeleton_match` compares it: Hamiltonians up to an additive constant."""
    return canonical_form(parse_prefix_ids(rec["token_ids"], tok), is_equation_record(rec),
                          up_to_constant=record_kind(rec) == "trajectory").skeleton


if __name__ == "__main__":
    raise SystemExit(main())
