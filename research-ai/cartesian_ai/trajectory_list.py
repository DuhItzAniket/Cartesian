"""Closed lists for Hamiltonian records with priors and a fit of the trajectory: stronger baselines without a network.

    trajectory_list.py --vault-root VAULT --split heldout_eval.json --selection selection.json --tune --out tuning.json
    trajectory_list.py --vault-root VAULT --split heldout_eval.json --selection selection.json --rows heldout_rows.jsonl \\
        --out lists.json --rows-out lists_rows.jsonl

`reranking.training_structures_ic` answers a trajectory (t, q, p) with the best structure of the training part under

    J = n ln(misfit) + kappa ln(n) k.

It leaves out two things. The misfit is that of a regression of p^2/2 on functions of the measured q, which is biased
if q is noisy and does not use the time. And it does not know how often a structure occurs in training or which
constants it has there, both of which a trained network has seen. The lists of this module add one or both:

  method                          fit                       prior of structures and constants
  training_structures_ic          energy regression         none                          (the registered list, unchanged)
  list_prior                      energy regression         yes
  list_trajectory                 trajectory                none
  list_trajectory_prior           trajectory                yes                           PRIMARY, named before it was tuned
  terms_trajectory_prior          trajectory                constants only                all combinations of training terms

The criterion, with n scalar observations and k constants of the potential:

    J = D + kappa P - 2 lam ln s

  D  energy regression: 64 ln(max(misfit, floor)), as in the registered list.
     Trajectory: 64 ln(v_q) + 64 ln(v_p), which is -2 ln(likelihood) of independent Gaussian noise of unknown size in q
     and in p, v being the mean squared residual plus the variance of rounding to 5 decimals. The curve is the solution
     of q' = p, p' = -V'(q), with q(0), p(0) and the constants of V free. The noise level of the record is not used.
  P  without prior: k ln(n), n = 64 or 128.
     With prior: -2 ln of the integral of likelihood times prior over the constants, divided by the largest likelihood
     (Laplace approximation). The prior is the distribution of the constants of the structure in the training part, a
     sum of Gaussians around the training values with the bandwidth of Scott's rule.
  s  the share of the structure among the training trajectories; 1 without prior and for combinations.

kappa = lam = 1 is Bayes' rule for this prior. (kappa, lam) are chosen by --tune on the validation tier, on the same
records and by the same rule (`reranking.select_rule`) as those of the registered lists, and stored in RULES before
these lists were run on a test tier. For combinations of terms the training part holds no share of an unseen structure, so lam = 0; a
constant has the training distribution of its term, independent of the others, and up to 3 terms are combined, the
largest number in training (training_terms_ic combines up to 2).

What the lists know: the training part of the corpus (all records, not the sample of evaluate.py) and that the noise is
independent and Gaussian. Not known: the noise level, the true structure, the system. The integrator and its step are
those of the generator. This matters for records without noise only, where the misfit is that of rounding: the same
scheme with a third of the step changes no result of the lists of known structures there, velocity Verlet with half the step, whose
error exceeds the rounding, loses many records without noise and next to none with noise. list_prior does not
integrate. The lists answer trajectories only. PDE records keep the answer of the registered lists.

These lists were written after the test scores of the network and of the registered lists, and the structures that the
registered list confuses, had been seen. Their results are exploratory and change no registered gate. Needs NumPy, no PyTorch and no checkpoint.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import json
import math
import multiprocessing
import sys
import time
from dataclasses import asdict, dataclass
from itertools import combinations
from pathlib import Path
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple

try:
    import numpy as np
except ImportError:
    np = None  # type: ignore

_RESEARCH_AI_ROOT = Path(__file__).resolve().parent.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai.data_factory import Binary, Const, Expr, Unary, Var, diff_expr, iter_dataset_records, parse_prefix_ids  # noqa: E402
from cartesian_ai.identification import split_potential  # noqa: E402
from cartesian_ai.pde_data import _YOSHIDA_C, _YOSHIDA_D  # noqa: E402
from cartesian_ai.reranking import GRID_KAPPA_BASELINE, GRID_LAMBDA, SelectionRule, select_rule  # noqa: E402
from cartesian_ai.scoring import build_hamiltonian, encode_expression, record_kind, score_prediction  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

SUBSTEPS = 8
ROUNDING = 1e-5 / math.sqrt(12.0)  # standard deviation of rounding to 5 decimals
FLOOR = 1e-9  # of the misfit of the energy regression, as in SelectionRule
STAGES = (16, 32, 64)  # the trajectory is fitted to its first 16, 32 and all 64 points in turn
MAX_ITERATIONS = 40
MAX_COMBINED = 3


class Method(NamedTuple):
    trajectory: bool
    prior: bool
    combinations: bool = False


METHODS = {
    "list_prior": Method(trajectory=False, prior=True),
    "list_trajectory": Method(trajectory=True, prior=False),
    "list_trajectory_prior": Method(trajectory=True, prior=True),
    "terms_trajectory_prior": Method(trajectory=True, prior=True, combinations=True),
}
PRIMARY = "list_trajectory_prior"
#: (kappa, lam), chosen by --tune on 300 trajectories of the validation tier, before these lists were run on a test tier.
RULES: Dict[str, Tuple[float, float]] = {
    "list_prior": (1.0, 0.5),
    "list_trajectory": (2.0, 0.0),
    "list_trajectory_prior": (1.0, 0.5),
    "terms_trajectory_prior": (0.5, 0.0),
}


# ---------------------------------------------------------------------------
# Terms of the potential as array functions
# ---------------------------------------------------------------------------


def compile_scalar(expr: Expr) -> Callable[[Any], Any]:
    """The function q -> expr(q) on arrays."""
    if isinstance(expr, Const):
        value = float(expr.value)
        return lambda q: value
    if isinstance(expr, Var) and expr.name == "q":
        return lambda q: q
    if isinstance(expr, Unary):
        inner = compile_scalar(expr.arg)
        ops = {"sq": lambda u: u * u, "neg": lambda u: -u, "sin": np.sin, "cos": np.cos, "exp": np.exp, "ln": np.log, "sqrt": np.sqrt, "abs": np.abs}
        op = ops[expr.op]
        return lambda q: op(inner(q))
    if isinstance(expr, Binary):
        left = compile_scalar(expr.left)
        if expr.op == "^" and isinstance(expr.right, Const):
            n = float(expr.right.value)
            if n in (2.0, 3.0, 4.0):

                def power(q: Any) -> Any:
                    u = left(q)
                    square = u * u
                    return square if n == 2.0 else square * u if n == 3.0 else square * square

                return power
            return lambda q: left(q) ** n
        right = compile_scalar(expr.right)
        return {"+": lambda q: left(q) + right(q), "-": lambda q: left(q) - right(q), "*": lambda q: left(q) * right(q),
                "/": lambda q: left(q) / right(q)}[expr.op]
    raise ValueError(f"not a function of q: {expr!r}")


class Terms:
    """The distinct terms phi_j(q) of the training potentials with their first two derivatives."""

    def __init__(self, terms: Sequence[Expr]) -> None:
        self.terms = list(terms)
        self.value = [compile_scalar(t) for t in terms]
        first = [diff_expr(t, "q") for t in terms]
        self.first = [compile_scalar(t) for t in first]
        self.second = [compile_scalar(diff_expr(t, "q")) for t in first]


# ---------------------------------------------------------------------------
# What the training part says
# ---------------------------------------------------------------------------


@dataclass
class Structure:
    columns: Tuple[int, ...]  # indices into Terms.terms, ascending
    constants: Any  # (training records, k)

    @property
    def count(self) -> int:
        return len(self.constants)


def potential_constants(rec: Dict[str, Any], tok: CartesianMathTokenizer) -> Dict[Expr, float]:
    """term -> coefficient of the potential of a trajectory record's label."""
    split = split_potential(parse_prefix_ids(rec["token_ids"], tok))
    if split is None:
        raise ValueError(f"{rec['id']}: the label is not p^2/2 + V(q)")
    return dict(zip(split[1], split[0]))


class Bandwidth(NamedTuple):
    centres: Any  # (m, k)
    covariance: Any  # (k, k)


def scott(constants: Any) -> Bandwidth:
    m, k = constants.shape
    centred = constants - constants.mean(0)
    cov = centred.T @ centred / max(m - 1, 1)
    return Bandwidth(constants, m ** (-2.0 / (k + 4)) * cov + 1e-12 * np.eye(k))


class Knowledge:
    """Structures, their shares and the distributions of their constants in the training part."""

    def __init__(self, laws: Sequence[Dict[Expr, float]]) -> None:
        self.terms = Terms(sorted({t for law in laws for t in law}, key=repr))
        index = {t: j for j, t in enumerate(self.terms.terms)}
        table: Dict[Tuple[int, ...], List[List[float]]] = {}
        for law in laws:
            pairs = sorted((index[t], c) for t, c in law.items())
            table.setdefault(tuple(j for j, _ in pairs), []).append([c for _, c in pairs])
        self.structures = [Structure(key, np.array(table[key])) for key in sorted(table)]
        self.total = sum(s.count for s in self.structures)
        self.densities = {s.columns: scott(s.constants) for s in self.structures}
        by_term: Dict[int, List[float]] = {}
        for s in self.structures:
            for pos, j in enumerate(s.columns):
                by_term.setdefault(j, []).extend(s.constants[:, pos])
        # The smallest and largest kernels of a term with many records add nothing to its density: 2,000 quantiles do.
        self.term_densities = {}
        for j, values in by_term.items():
            v = np.array(values)
            width = scott(v[:, None]).covariance
            self.term_densities[j] = Bandwidth(np.quantile(v, (np.arange(2000) + 0.5) / 2000)[:, None] if len(v) > 2000 else v[:, None], width)
        self.shares = {s.columns: s.count / self.total for s in self.structures}
        self.combined = [c for k in range(1, MAX_COMBINED + 1) for c in combinations(range(len(self.terms.terms)), k)]

    def candidates(self) -> List[Tuple[int, ...]]:
        """Every structure that some method needs: combinations and training structures."""
        return sorted(set(self.combined) | set(self.shares))

    def log_density(self, columns: Tuple[int, ...], constants: Any, covariance: Any, per_term: bool) -> float:
        """ln of the prior density of the constants, averaged over a Gaussian with this covariance around them."""
        if not per_term:
            d = self.densities[columns]
            return _log_mixture(constants, d.centres, d.covariance + covariance)
        return sum(_log_mixture(constants[i : i + 1], self.term_densities[j].centres, self.term_densities[j].covariance + covariance[i : i + 1, i : i + 1])
                   for i, j in enumerate(columns))


def _log_mixture(x: Any, centres: Any, covariance: Any) -> float:
    """ln of the mean over the centres of the normal density of x."""
    factor = np.linalg.cholesky(covariance)
    z = np.linalg.solve(factor, (x - centres).T)
    e = -0.5 * (z * z).sum(0)
    top = float(e.max())
    return top + math.log(float(np.exp(e - top).mean())) - float(np.log(np.diag(factor)).sum()) - 0.5 * len(x) * math.log(2.0 * math.pi)


# ---------------------------------------------------------------------------
# The two fits
# ---------------------------------------------------------------------------


class Fit(NamedTuple):
    constants: Any  # (k,)
    deviance: float  # D
    covariance: Any  # (k, k), of the constants
    log_volume: float  # half ln of the determinant of the covariance of all free parameters


def energy_fit(terms: Terms, columns: Tuple[int, ...], points: Any) -> Optional[Fit]:
    """p^2/2 = E - sum_j c_j phi_j(q) by least squares, the regression of `identification.fit_potential`."""
    q, y = points[:, 1], 0.5 * points[:, 2] ** 2
    x = np.stack([np.ones(len(q))] + [-np.broadcast_to(terms.value[j](q), q.shape) for j in columns], axis=1)
    total = float(((y - y.mean()) ** 2).sum())
    scale = np.sqrt((x * x).sum(0))
    normal = (x / scale).T @ (x / scale)
    if total <= 0.0 or np.linalg.cond(normal) > 1e12:
        return None
    inverse = np.linalg.inv(normal) / np.outer(scale, scale)
    beta = np.linalg.lstsq(x / scale, y, rcond=None)[0] / scale
    misfit = max(float(((x @ beta - y) ** 2).sum()) / total, FLOOR)
    cov = misfit * total / len(q) * inverse
    return Fit(beta[1:], len(q) * math.log(misfit), cov[1:, 1:], 0.5 * float(np.linalg.slogdet(cov)[1]))


def integrate(terms: Terms, theta: Any, step: float, count: int) -> Tuple[Any, Any, Any, Any]:
    """q and p at `count` times `step` apart and their derivatives by the parameters.

    theta: (lanes, 2 + number of terms), columns q(0), p(0), c_1, ... Returns arrays (lanes, count) and (lanes, count, columns).
    """
    lanes, size = theta.shape
    c = theta[:, 2:]
    q, p = theta[:, 0].copy(), theta[:, 1].copy()
    dq, dp = np.zeros((lanes, size)), np.zeros((lanes, size))
    dq[:, 0] = dp[:, 1] = 1.0
    out = np.empty((lanes, count)), np.empty((lanes, count)), np.empty((lanes, count, size)), np.empty((lanes, count, size))
    h = step / SUBSTEPS
    slopes, curvatures = np.empty((lanes, size - 2)), np.empty((lanes, size - 2))
    for i in range(count):
        if i:
            for _ in range(SUBSTEPS):
                for a, b in zip(_YOSHIDA_C, _YOSHIDA_D):
                    q += a * h * p
                    dq += a * h * dp
                    if b != 0.0:
                        for j in range(size - 2):
                            slopes[:, j] = terms.first[j](q)
                            curvatures[:, j] = terms.second[j](q)
                        p -= b * h * (c * slopes).sum(1)
                        dp -= b * h * (c * curvatures).sum(1)[:, None] * dq
                        dp[:, 2:] -= b * h * slopes
        out[0][:, i], out[1][:, i], out[2][:, i], out[3][:, i] = q, p, dq, dp
    return out


class _State(NamedTuple):
    deviance: Any  # (lanes,)
    normal: Any  # (lanes, size, size)
    gradient: Any  # (lanes, size)


def _evaluate(terms: Terms, theta: Any, points: Any, count: int, free: Any) -> _State:
    """D over the first `count` points, with the Gauss-Newton matrix and gradient of D / 2. points: (lanes, 64, 3)."""
    with np.errstate(all="ignore"):
        q, p, dq, dp = integrate(terms, theta, float(points[0, -1, 0] - points[0, 0, 0]) / (points.shape[1] - 1), count)
        deviance, normal, gradient = 0.0, 0.0, 0.0
        for value, slope, column in ((q, dq, 1), (p, dp, 2)):
            r = value - points[:, :count, column]
            variance = (r * r).mean(1) + ROUNDING ** 2
            j = slope * free[:, None, :]
            deviance = deviance + count * np.log(variance)
            normal = normal + j.transpose(0, 2, 1) @ j / variance[:, None, None]
            gradient = gradient + (j.transpose(0, 2, 1) @ r[:, :, None])[:, :, 0] / variance[:, None]
        ok = np.isfinite(deviance) & np.isfinite(normal).all((1, 2)) & np.isfinite(gradient).all(1)
    return _State(np.where(ok, deviance, np.inf), np.where(ok[:, None, None], normal, 0.0), np.where(ok[:, None], gradient, 0.0))


def trajectory_fits(terms: Terms, columns: Sequence[Tuple[int, ...]], starts: Sequence[Any], points: Any) -> List[Optional[Fit]]:
    """Maximum likelihood fit of every potential to one trajectory, by Levenberg-Marquardt from the given constants."""
    size = 2 + len(terms.terms)
    theta, free = np.zeros((len(columns), size)), np.zeros((len(columns), size))
    theta[:, :2], free[:, :2] = points[0, 1:], 1.0
    for i, (cols, start) in enumerate(zip(columns, starts)):
        for j, c in zip(cols, start):
            theta[i, 2 + j], free[i, 2 + j] = c, 1.0
    data = np.broadcast_to(points, (len(columns), *points.shape))
    fixed = np.eye(size)[None] * (1.0 - free)[:, None, :]

    def copy(state: _State) -> _State:
        return _State(*(a.copy() for a in state))

    state = None
    for count in STAGES:
        state = copy(_evaluate(terms, theta, data, count, free))
        damping, stalled = np.full(len(theta), 1e-3), np.zeros(len(theta), dtype=int)
        active = np.isfinite(state.deviance)
        for _ in range(MAX_ITERATIONS):
            i = np.flatnonzero(active)
            if not len(i):
                break
            diagonal = np.einsum("bjj->bj", state.normal[i])
            damped = state.normal[i] + fixed[i] + np.eye(size)[None] * (damping[i, None] * (diagonal + 1e-12))[:, None, :]
            step = np.linalg.solve(damped, -state.gradient[i][:, :, None])[:, :, 0]
            new = _evaluate(terms, theta[i] + step, data[i], count, free[i])
            better = new.deviance < state.deviance[i]
            gain = np.where(better, state.deviance[i] - np.where(better, new.deviance, 0.0), 0.0)
            j = i[better]
            theta[j] += step[better]
            for old, fresh in zip(state, new):
                old[j] = fresh[better]
            damping[i] = np.where(better, np.maximum(damping[i] * 0.1, 1e-10), damping[i] * 10.0)
            stalled[i] = np.where(gain > 1e-4, 0, stalled[i] + 1)
            active[i] = (stalled[i] < 3) & (damping[i] < 1e8)
    out: List[Optional[Fit]] = []
    assert state is not None
    for i, cols in enumerate(columns):
        keep = [0, 1] + [2 + j for j in cols]
        if not math.isfinite(state.deviance[i]):
            out.append(None)
            continue
        normal = state.normal[i][np.ix_(keep, keep)]
        scale = np.sqrt(np.maximum(np.diag(normal), 1e-300))
        cov = np.linalg.pinv(normal / np.outer(scale, scale), hermitian=True) / np.outer(scale, scale)
        sign, logdet = np.linalg.slogdet(normal / np.outer(scale, scale))
        volume = -0.5 * float(logdet) - float(np.log(scale).sum()) if sign > 0 else math.inf
        out.append(Fit(theta[i, [2 + j for j in cols]].copy(), float(state.deviance[i]), cov[2:, 2:], volume))
    return out


# ---------------------------------------------------------------------------
# The criterion
# ---------------------------------------------------------------------------


class Candidate(NamedTuple):
    columns: Tuple[int, ...]
    fit: Fit
    plain: float  # k ln(n)
    occam: float  # -2 ln(evidence / largest likelihood), prior of the structure
    occam_terms: float  # the same with a prior per term
    log_share: float  # -inf if the structure does not occur in training


def _occam(knowledge: Knowledge, columns: Tuple[int, ...], fit: Fit, per_term: bool) -> float:
    """-2 ln of the integral of likelihood / largest likelihood times prior, without factors common to all structures."""
    try:
        value = -2.0 * (knowledge.log_density(columns, fit.constants, fit.covariance, per_term) + fit.log_volume
                        + 0.5 * len(columns) * math.log(2.0 * math.pi))
    except np.linalg.LinAlgError:
        return math.inf
    return value if math.isfinite(value) else math.inf


def candidates(knowledge: Knowledge, points: Sequence[Sequence[float]]) -> Dict[bool, List[Candidate]]:
    """{False: energy regression, True: trajectory fit} of every structure to one record."""
    pts = np.asarray(points, dtype=np.float64)
    columns = knowledge.candidates()
    energy = [energy_fit(knowledge.terms, c, pts) for c in columns]
    fitted = [(c, f) for c, f in zip(columns, energy) if f is not None]
    curves = trajectory_fits(knowledge.terms, [c for c, _ in fitted], [f.constants for _, f in fitted], pts)

    def describe(cols: Tuple[int, ...], fit: Fit, n: int) -> Candidate:
        share = knowledge.shares.get(cols)
        return Candidate(cols, fit, len(cols) * math.log(n), _occam(knowledge, cols, fit, False) if share else math.inf,
                         _occam(knowledge, cols, fit, True), math.log(share) if share else -math.inf)

    return {False: [describe(c, f, len(pts)) for c, f in fitted],
            True: [describe(c, f, 2 * len(pts)) for (c, _), f in zip(fitted, curves) if f is not None]}


def score_of(c: Candidate, method: Method, kappa: float, lam: float) -> float:
    if method.combinations:
        return c.fit.deviance + kappa * (c.occam_terms if method.prior else c.plain) if len(c.columns) <= MAX_COMBINED else math.inf
    if c.log_share == -math.inf:
        return math.inf
    return c.fit.deviance + kappa * (c.occam if method.prior else c.plain) - 2.0 * lam * c.log_share


def ranked(found: Dict[bool, List[Candidate]], method: Method, kappa: float, lam: float) -> List[Candidate]:
    pairs = [(score_of(c, method, kappa, lam), c.columns, c) for c in found[method.trajectory]]
    return [c for j, _, c in sorted(pairs, key=lambda t: t[:2]) if j < math.inf]


def answer(knowledge: Knowledge, order: Sequence[Candidate], rec: Dict[str, Any], tok: CartesianMathTokenizer) -> Optional[List[int]]:
    for c in order:
        try:
            law = build_hamiltonian([float(v) for v in c.fit.constants], [knowledge.terms.terms[j] for j in c.columns])
            return encode_expression(law, rec["task"], tok)
        except ValueError:  # a constant outside the tokenizer's range
            continue
    return None


# ---------------------------------------------------------------------------
# The corpus and its split
# ---------------------------------------------------------------------------


def _scan_shard(job: Tuple[Path, Dict[str, Any]]) -> List[Tuple[str, int, bytes, Optional[Dict[Expr, float]]]]:
    """(tier, target hash, hash of input for training records, potential of a training trajectory) of every record."""
    from cartesian_ai.splits import TRAIN, SplitConfig, _input_hash, place_record

    path, config = job
    cfg, tok, out = SplitConfig.from_dict(config), CartesianMathTokenizer(), []
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            rec = json.loads(line)
            place = place_record(rec, cfg, tok)
            trained = place.tier == TRAIN
            law = potential_constants(rec, tok) if trained and record_kind(rec) == "trajectory" else None
            out.append((place.tier, place.target_hash, _input_hash(rec) if trained else b"", law))
    return out


class Corpus(NamedTuple):
    dirs: List[Path]
    split: Dict[str, Any]  # with train_target_hashes
    laws: List[Dict[Expr, float]]
    check: Dict[str, Any]


def read_corpus(vault_root: Optional[str], split: Dict[str, Any], workers: int) -> Corpus:
    """Regenerated corpus of a run, accepted only with the training targets, counts and duplicates that its report records.

    The digest of the shards is reported, not required: data_factory.py writes the time of creation into the gzip header
    of the mathematics shards, so it changes with every generation.
    """
    from cartesian_ai.drive_vault import CartesianVault
    from cartesian_ai.splits import TRAIN, pack_hashes
    from cartesian_ai.train import corpus_digest

    dirs = [CartesianVault(root=vault_root).root / "datasets" / name for name in split["dataset_ids"]]
    shards = [d / s["filename"] for d in dirs for s in json.loads((d / "manifest.json").read_text(encoding="utf-8"))["shards"]]
    seen: Dict[str, set] = {tier: set() for tier in split["counts"]}
    dropped = dict.fromkeys(seen, 0)
    laws: List[Dict[Expr, float]] = []
    with multiprocessing.get_context("fork").Pool(workers) as pool:
        for part in pool.imap(_scan_shard, [(s, split["config"]) for s in shards]):
            for tier, target, content, law in part:
                known = seen.setdefault(tier, set())
                if (target, content) in known:  # as in splits.split_records
                    dropped[tier] = dropped.get(tier, 0) + 1
                    continue
                known.add((target, content))
                if law is not None:
                    laws.append(law)
    packed = pack_hashes(target for target, _ in seen[TRAIN])
    counts = {tier: len(v) for tier, v in seen.items()}
    check = {
        "train_targets_sha256_equal": hashlib.sha256(packed).hexdigest() == split["train_targets_sha256"],
        "counts_equal": counts == split["counts"], "duplicates_equal": dropped == split["duplicates_dropped"],
        "corpus_sha256_equal": corpus_digest(dirs) == split["corpus_sha256"],
        "training_records": counts[TRAIN], "training_trajectories": len(laws),
    }
    if not (check["train_targets_sha256_equal"] and check["counts_equal"] and check["duplicates_equal"]):
        raise RuntimeError(f"this is not the corpus of the run: {check}")
    return Corpus(dirs, {**split, "train_target_hashes": packed}, laws, check)


def validation_trajectories(corpus: Corpus, per_type: int) -> List[Dict[str, Any]]:
    """The trajectories among the validation records of `reranking.tune`."""
    from cartesian_ai.evaluate import RecordPool
    from cartesian_ai.splits import VAL, SplitConfig, place_record

    cfg, pool, tok = SplitConfig.from_dict(corpus.split["config"]), RecordPool(per_type), CartesianMathTokenizer()
    for d in corpus.dirs:
        for rec in iter_dataset_records(d):
            if record_kind(rec) != "trajectory":
                continue
            place = place_record(rec, cfg, tok)
            if place.tier == VAL:
                pool.add(rec["sample_type"], place.target_hash, rec, unique=True)
    return [r for st in sorted(pool.items) for r in pool.records(st)]


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------

_STATE: Tuple[Any, ...] = ()


def _run(worker: Callable[[int], Any], count: int, state: Tuple[Any, ...], workers: int) -> List[Any]:
    global _STATE
    _STATE = state
    if workers < 2:
        return [worker(i) for i in range(count)]
    with multiprocessing.get_context("fork").Pool(workers) as pool:
        return pool.map(worker, range(count), chunksize=1)


def grid(method: Method) -> Tuple[Tuple[float, ...], Tuple[float, ...]]:
    """(kappas, lams) of a method; lam weighs the share of a structure, which only the lists with a prior know."""
    return GRID_KAPPA_BASELINE, GRID_LAMBDA if method.prior and not method.combinations else (0.0,)


def _tune(index: int) -> Dict[Tuple[str, float, float], bool]:
    records, knowledge, tok = _STATE
    rec = records[index]
    found = candidates(knowledge, rec["points"])
    known: Dict[Tuple[int, ...], bool] = {}
    out = {}
    for name, method in METHODS.items():
        kappas, lams = grid(method)
        for kappa in kappas:
            for lam in lams:
                ids = tuple(answer(knowledge, ranked(found, method, kappa, lam), rec, tok) or ())
                if ids not in known:
                    known[ids] = bool(score_prediction(rec, ids, tok)["recovered"])
                out[(name, kappa, lam)] = known[ids]
    return out


def tune(records: Sequence[Dict[str, Any]], knowledge: Knowledge, tok: CartesianMathTokenizer, workers: int) -> Dict[str, Any]:
    marks = _run(_tune, len(records), (records, knowledge, tok), workers)
    out: Dict[str, Any] = {"records": len(records), "rules": {}, "grids": {}}
    for name, method in METHODS.items():
        kappas, lams = grid(method)
        rule, cells = select_rule(lambda r, name=name: sum(m[(name, r.kappa, r.lam)] for m in marks), beams=(1,), lams=lams, kappas=kappas)
        out["rules"][name] = {"kappa": rule.kappa, "lam": rule.lam}
        out["grids"][name] = [{k: c[k] for k in ("kappa", "lam", "recovered")} for c in cells]
    return out


#: Criteria without a tuned constant (kappa = lam = 1), to tell the parts of the criterion apart.
PARTS = {
    "fit": lambda c: c.fit.deviance + c.plain,
    "fit_and_shares": lambda c: c.fit.deviance + c.plain - 2.0 * c.log_share,
    "fit_and_constants": lambda c: c.fit.deviance + c.occam,
    "fit_shares_and_constants": lambda c: c.fit.deviance + c.occam - 2.0 * c.log_share,
}


def diagnose(knowledge: Knowledge, found: Dict[bool, List[Candidate]], rec: Dict[str, Any], rule: SelectionRule,
             tok: CartesianMathTokenizer) -> Dict[str, Any]:
    """Why the registered list chooses another structure than the true one, for one record with a known structure."""
    law = potential_constants(rec, tok)
    index = {t: j for j, t in enumerate(knowledge.terms.terms)}
    columns = tuple(sorted(index[t] for t in law))
    truth = np.array([law[knowledge.terms.terms[j]] for j in columns])
    pools = {t: [c for c in cs if c.log_share > -math.inf] for t, cs in found.items()}
    registered = min(pools[False], key=lambda c: c.fit.deviance + rule.kappa * c.plain)
    out: Dict[str, Any] = {
        "id": rec["id"], "sample_type": rec["sample_type"], "noise_level": rec["noise_level"], "true": _name(knowledge, columns),
        "registered": _name(knowledge, registered.columns), "registered_right": registered.columns == columns,
        "constants_true": len(columns), "constants_registered": len(registered.columns),
    }
    for label, trajectory in (("energy", False), ("trajectory", True)):
        by_columns = {c.columns: c for c in pools[trajectory]}
        mine, other = by_columns.get(columns), by_columns.get(registered.columns)
        if mine is not None and other is not None:
            out[f"deviance_true_minus_registered_{label}"] = round(mine.fit.deviance - other.fit.deviance, 3)
        if mine is not None:
            out[f"constant_error_{label}"] = round(float(np.abs(mine.fit.constants / truth - 1.0).max()), 6)
        for part, criterion in PARTS.items():
            out[f"{label}_{part}"] = min(pools[trajectory], key=criterion).columns == columns
    return out


def _name(knowledge: Knowledge, columns: Sequence[int]) -> str:
    """Sum of the terms without coefficients, such as cos(q) + q^4."""
    names = []
    for j in columns:
        text = knowledge.terms.terms[j].to_infix().replace("(q)^", "q^").replace(" ^ ", "^")
        names.append(text[1:-1] if text.startswith("(") and text.endswith(")") else text)
    return " + ".join(sorted(names))


def _score(index: int) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]], float]:
    records, knowledge, tok, rules, registered = _STATE
    group, rec = records[index]
    start = time.perf_counter()
    found = candidates(knowledge, rec["points"])
    seconds = time.perf_counter() - start
    rows = []
    for name, method in METHODS.items():
        row = score_prediction(rec, answer(knowledge, ranked(found, method, *rules[name]), rec, tok) or [], tok)
        row.update(id=rec["id"], sample_type=rec["sample_type"], noise_level=rec["noise_level"], truth=rec["expression_infix"])
        rows.append({"group": group, "method": name, **row})
    return rows, diagnose(knowledge, found, rec, registered, tok) if group == "test_unseen_constants" else None, seconds


COMPARED = ("valid", "exact_tokens", "exact_canonical", "skeleton_match", "recovered", "predicted")


def _compare(index: int) -> List[Tuple[str, str]]:
    """Baselines of evaluate.py whose answer or marks differ from the stored row."""
    from cartesian_ai import evaluate as ev

    records, predictors, tok, stored = _STATE
    group, rec = records[index]
    out = []
    for name, row in ev.score_all([rec], predictors, tok, group):
        old = stored.get((group, name, rec["id"]), {})
        same = old.get("truth") == row["truth"] and old.get("noise_level") == row["noise_level"] and all(row.get(k) == old.get(k) for k in COMPARED)
        out.append((name, "" if same else rec["id"]))
    return out


def baseline_predictors(train_records: Sequence[Dict[str, Any]], rules: Any, tok: CartesianMathTokenizer) -> Dict[str, Callable[..., Any]]:
    """The baselines of `evaluate.run_evaluation`."""
    from cartesian_ai import evaluate as ev
    from cartesian_ai.reranking import TrainingStructures, sparse_regression_ic, training_structures_ic, training_terms_ic

    constant, nearest, structures = ev.ConstantGuess(train_records, tok), ev.NearestNeighbour(train_records), TrainingStructures(tok)
    for rec in train_records:
        structures.add(rec)
    return {
        "constant_guess": lambda r, f: constant(r),
        "nearest_neighbour": lambda r, f: nearest(r),
        "training_structures_ic": lambda r, f: training_structures_ic(r, structures, tok, rules, f),
        "training_terms_ic": lambda r, f: training_terms_ic(r, structures, tok, rules, f),
        "sparse_regression": lambda r, f: ev.sparse_regression_ids(r, tok, f),
        "sparse_regression_ic": lambda r, f: sparse_regression_ic(r, tok, rules, f),
        "true_structure_fit": lambda r, f: ev.true_structure_ids(r, tok, f),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    from cartesian_ai import evaluate as ev
    from cartesian_ai.data_factory import sha256_file
    from cartesian_ai.reranking import load_rules

    p = argparse.ArgumentParser(description="Closed lists with priors and a trajectory fit on the records of a scored run.")
    p.add_argument("--vault-root", default=None, help="Holds the regenerated datasets.")
    p.add_argument("--split", type=Path, required=True, help="heldout_eval.json of the run: corpus and split.")
    p.add_argument("--selection", type=Path, required=True, help="selection.json of the run: rules of the registered lists.")
    p.add_argument("--tune", action="store_true", help="Choose the rules on the validation tier; reads no test record.")
    p.add_argument("--per-type", type=int, default=None, help="Default: 60 validation or 200 test records, as in the run.")
    p.add_argument("--rows", type=Path, default=None, help="Rows of evaluate.py; stop unless records and baselines agree.")
    p.add_argument("--baseline-train-limit", type=int, default=20000)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--rows-out", type=Path, default=None)
    args = p.parse_args(argv)
    if np is None:
        raise RuntimeError("trajectory_list.py needs NumPy")
    if not args.tune and (args.rows is None or args.rows_out is None):
        p.error("scoring needs --rows and --rows-out")
    if not args.tune and set(RULES) != set(METHODS):
        p.error("RULES are not set: run --tune first")

    started = time.time()
    tok = CartesianMathTokenizer()
    run = json.loads(args.split.read_text(encoding="utf-8"))
    registered = load_rules(args.selection)
    corpus = read_corpus(args.vault_root, run["split"], args.workers)
    print(f"[Lists] corpus {corpus.check} after {time.time() - started:.0f} s", flush=True)
    knowledge = Knowledge(corpus.laws)
    report: Dict[str, Any] = {
        "report": "Closed lists with priors and a trajectory fit, without a network",
        "corpus": corpus.check,
        "methods": {k: m._asdict() for k, m in METHODS.items()}, "primary": PRIMARY,
        "structures": [{"terms": _name(knowledge, s.columns), "training_records": s.count,
                        "constants_1_50_99_percent": [[round(float(v), 3) for v in np.percentile(c, (1, 50, 99))] for c in s.constants.T]}
                       for s in knowledge.structures],
    }
    if args.tune:
        records = validation_trajectories(corpus, args.per_type or 60)
        stored = json.loads(args.selection.read_text(encoding="utf-8"))["results"]["training_structures_ic"]["by_sample_type"]
        report["registered_list_on_the_same_records"] = _check_validation(records, knowledge, registered.known, stored, tok, args.workers)
        report["tuning"] = tune(records, knowledge, tok, args.workers)
        for name, rule in report["tuning"]["rules"].items():
            best = max(c["recovered"] for c in report["tuning"]["grids"][name])
            print(f"  {name:24} {rule} recovered {best}/{len(records)}")
    else:
        groups, train_records, info = ev.select_hash_split(corpus.dirs, corpus.split, args.per_type or 200, args.baseline_train_limit, tok)
        records = [(g, r) for g, rs in groups.items() for r in rs]
        lines = [json.loads(line) for line in args.rows.read_text(encoding="utf-8").splitlines()]
        stored_rows = {(r["group"], r["method"], r["id"]): r for r in lines}
        predictors = baseline_predictors(train_records, registered, tok)
        differences: Dict[str, Dict[str, Any]] = {}
        for part in _run(_compare, len(records), (records, predictors, tok, stored_rows), args.workers):
            for name, bad in part:
                d = differences.setdefault(name, {"rows": 0, "different": []})
                d["rows"] += 1
                d["different"] += [bad] if bad else []
        ids_equal = {(g, r["id"]) for g, r in records} == {(r["group"], r["id"]) for r in lines}
        report["comparison_with_rows"] = {"sha256": sha256_file(args.rows), "records": len(records), "ids_equal": ids_equal, "baselines": differences}
        print(f"[Lists] ids equal {ids_equal}, baselines { {k: (v['rows'], len(v['different'])) for k, v in differences.items()} } "
              f"after {time.time() - started:.0f} s", flush=True)
        if not ids_equal or any(d["different"] for d in differences.values()):
            raise RuntimeError(f"the records or baselines differ from {args.rows}: {differences}")
        report["selection"] = info
        report["rules"] = {k: {"kappa": r[0], "lam": r[1]} for k, r in RULES.items()}
        trajectories = [(g, r) for g, r in records if record_kind(r) == "trajectory"]
        results = _run(_score, len(trajectories), (trajectories, knowledge, tok, RULES, registered.known), args.workers)
        args.rows_out.parent.mkdir(parents=True, exist_ok=True)
        with args.rows_out.open("w", encoding="utf-8") as f:
            for rows, _, _ in results:
                for row in rows:
                    f.write(json.dumps({k: ev._json_number(v) if isinstance(v, float) else v for k, v in row.items()}) + "\n")
        report["rows_sha256"] = sha256_file(args.rows_out)
        report["diagnosis"] = [d for _, d, _ in results if d is not None]
        seconds = [s for _, _, s in results]
        report["seconds_per_record"] = {"mean": round(sum(seconds) / len(seconds), 2), "max": round(max(seconds), 2)}
    report["registered_rule"] = {k: v for k, v in asdict(registered.known).items() if k != "beam_size"}
    report["finished_at_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
    report["minutes"] = round((time.time() - started) / 60, 1)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    return 0


def _check_validation(records: Sequence[Dict[str, Any]], knowledge: Knowledge, rule: SelectionRule, stored: Dict[str, Any],
                      tok: CartesianMathTokenizer, workers: int) -> Dict[str, Any]:
    """The registered list must score on these records what selection.json says."""
    counts: Dict[str, List[int]] = {}
    for rec, right in zip(records, _run(_registered, len(records), (records, knowledge, rule, tok), workers)):
        counts.setdefault(rec["sample_type"], []).append(right)
    out = {st: {"recovered": sum(v), "n": len(v)} for st, v in sorted(counts.items())}
    want = {st: {"recovered": stored[st]["recovered"]["count"], "n": stored[st]["recovered"]["n"]} for st in out}
    if out != want:
        raise RuntimeError(f"the validation records are not those of the run: {out} instead of {want}")
    return out


def _registered(index: int) -> bool:
    records, knowledge, rule, tok = _STATE
    rec, pts = records[index], np.asarray(records[index]["points"])
    fits = [(c, energy_fit(knowledge.terms, c, pts)) for c in knowledge.shares]
    order = sorted((f.deviance + rule.kappa * len(c) * math.log(len(pts)), c, f) for c, f in fits if f is not None)
    law = build_hamiltonian([float(v) for v in order[0][2].constants], [knowledge.terms.terms[j] for j in order[0][1]])
    return bool(score_prediction(rec, encode_expression(law, rec["task"], tok), tok)["recovered"])


if __name__ == "__main__":
    raise SystemExit(main())
