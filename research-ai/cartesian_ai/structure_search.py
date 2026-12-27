"""Structure search without a network: enumerate expressions, fit constants in closed form.

A baseline for symbolic regression in the 292-token grammar. Given observations (X, y) and the
variable names it returns an expression; it never sees the true structure or constants.

Method. Constant-free expressions f(X) are enumerated bottom-up by node count over the variables,
the integers 1 and 2, {+, -, *, /} and {sq, sqrt, sin, cos, exp}; expressions equal on the data are
merged. Candidates have the form

    y = g(X) * L(b + a f(X))      or      y = L(g(X) + a f(X)),      L in {u, 1/u, sqrt u, 1/sqrt u, exp u}

whose constants a and b follow from weighted linear least squares after undoing the link L; the
weights are the slope of L, so the fit minimizes the error in y to first order. The best candidates
are polished by Gauss-Newton in y and ranked by a description length: n/2 log(residual variance)
+ 1/2 log(n) per constant + log(12) per node. Of candidates with equal scores, the one that comes first in
the alphabetical order of its parts is returned.

Limits: at most two constants, none inside sin/cos unless it comes from this form, and the size
bounds below. The link family was chosen by the author of the benchmark with the 30 Feynman
formulas in view, so the success rate on them is not an estimate for unseen formulas.

NumPy is required.
"""

from __future__ import annotations

import math
import random
import sys
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional, Sequence, Tuple

try:
    import numpy as np
except ImportError:
    np = None  # type: ignore

_RESEARCH_AI_ROOT = Path(__file__).resolve().parent.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai.data_factory import (  # noqa: E402
    Binary,
    Const,
    Expr,
    Unary,
    Var,
    quantize_expr,
    verify_grammar_sequence,
)
from cartesian_ai.eval_closed_loop import levenberg_marquardt  # noqa: E402
from cartesian_ai.identification import evaluate_scalar  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

UNARY = ("sq", "sqrt", "sin", "cos", "exp")
POLYNOMIAL_UNARY = ("sq",)
BINARY = ("+", "-", "*", "/")
NODE_COST = math.log(12.0)
MAX_SIZE = 6
MAX_PREFACTOR_SIZE = 5
SHORTLIST = 60
# Scores that differ by less are equal: the same function is often reached in two ways, such as (2/k) exp(b) and
# (1/k) exp(b + ln 2), and the last digits of its two scores depend on the processor.
TIE = 1e-6
# Residual variance below this fraction of the data variance counts as an exact fit.
EXACT_FLOOR = 1e-20


class Library(NamedTuple):
    exprs: List[Expr]
    sizes: Any  # [M] node counts
    values: Any  # [M, n]


def _apply_unary(op: str, v: Any) -> Any:
    if op == "sq":
        return v * v
    if op == "sqrt":
        return np.sqrt(v)
    if op == "sin":
        return np.sin(v)
    if op == "cos":
        return np.cos(v)
    return np.exp(v)


def enumerate_expressions(columns: Dict[str, Any], max_size: int, unary: Sequence[str] = UNARY,
                          max_transcendental: int = 1) -> Library:
    """All expressions up to `max_size` nodes that differ on the data, smallest first.

    `max_transcendental` bounds the number of sqrt/sin/cos/exp nodes in one expression.
    """
    n = len(next(iter(columns.values())))
    by_size: List[List[Tuple[Expr, Any, int]]] = [[] for _ in range(max_size + 1)]
    seen: set = set()

    def add(size: int, expr: Expr, v: Any, depth: int) -> None:
        if not np.all(np.isfinite(v)):
            return
        top = float(np.max(np.abs(v)))
        if top > 1e6 or top < 1e-9:
            return
        key = np.round(v / 10.0 ** (math.floor(math.log10(top)) - 9)).astype(np.int64).tobytes()
        if key in seen:
            return
        seen.add(key)
        by_size[size].append((expr, v, depth))

    for name, col in columns.items():
        add(1, Var(name), np.asarray(col, dtype=np.float64), 0)
    for c in (1.0, 2.0):
        add(1, Const(c), np.full(n, c), 0)
    with np.errstate(all="ignore"):
        for size in range(2, max_size + 1):
            for e, v, depth in by_size[size - 1]:
                for op in unary:
                    cost = 0 if op == "sq" else 1
                    if depth + cost <= max_transcendental and not (isinstance(e, Const) and op != "exp"):
                        add(size, Unary(op, e), _apply_unary(op, v), depth + cost)
            for left in range(1, size - 1):
                right = size - 1 - left
                for ea, va, da in by_size[left]:
                    for eb, vb, db in by_size[right]:
                        if da + db > max_transcendental or (isinstance(ea, Const) and isinstance(eb, Const)):
                            continue
                        if left >= right:  # commutative: one order is enough
                            add(size, Binary("+", ea, eb), va + vb, da + db)
                            add(size, Binary("*", ea, eb), va * vb, da + db)
                        add(size, Binary("-", ea, eb), va - vb, da + db)
                        add(size, Binary("/", ea, eb), va / vb, da + db)
    flat = [(e, s, v) for s, items in enumerate(by_size) for e, v, _ in items]
    return Library([f[0] for f in flat], np.array([f[1] for f in flat]), np.stack([f[2] for f in flat]))


class Link(NamedTuple):
    forward: Any  # u -> L(u)
    undo: Any  # L(u) -> u
    slope: Any  # u -> L'(u)
    build: Any  # Expr -> Expr


_LINKS: Dict[str, Link] = {
    "identity": Link(lambda u: u, lambda v: v, lambda u: np.ones_like(u), lambda e: e),
    "reciprocal": Link(lambda u: 1.0 / u, lambda v: 1.0 / v, lambda u: -1.0 / (u * u),
                       lambda e: Binary("/", Const(1.0), e)),
    "sqrt": Link(lambda u: np.sqrt(u), lambda v: np.where(v >= 0.0, v * v, np.nan), lambda u: 0.5 / np.sqrt(u),
                 lambda e: Unary("sqrt", e)),
    "inverse_sqrt": Link(lambda u: 1.0 / np.sqrt(u), lambda v: np.where(v > 0.0, 1.0 / (v * v), np.nan),
                         lambda u: -0.5 * u ** -1.5, lambda e: Binary("/", Const(1.0), Unary("sqrt", e))),
    "exp": Link(lambda u: np.exp(u), lambda v: np.log(np.where(v > 0.0, v, np.nan)), lambda u: np.exp(u),
                lambda e: Unary("exp", e)),
}


class Candidate(NamedTuple):
    score: float
    template: Tuple[str, str, Expr, Expr, bool]  # (form, link, g, f, has intercept)
    constants: Tuple[float, ...]


def build_expression(template: Tuple[str, str, Expr, Expr, bool], constants: Sequence[float]) -> Expr:
    form, link, g, f, intercept = template
    inner: Expr = Binary("*", Const(constants[0]), f)
    if form == "sum":
        inner = Binary("+", g, inner)
    elif intercept:
        inner = Binary("+", Const(constants[1]), inner)
    out = _LINKS[link].build(inner)
    if form == "product" and g != Const(1.0):
        out = Binary("*", g, out)
    return out


def _node_count(e: Expr) -> int:
    if isinstance(e, Unary):
        return 1 + _node_count(e.arg)
    if isinstance(e, Binary):
        return 1 + _node_count(e.left) + _node_count(e.right)
    return 1


def _shortlist(targets: Any, weights: Any, base_cost: Any, lib: Library, variance: float, with_b: bool,
               keep: int) -> List[Tuple[float, int, int]]:
    """Best (score, target row, library index): weighted linear fit of every target on every f."""
    n = targets.shape[1]
    f, f2 = lib.values.T, (lib.values * lib.values).T
    out: List[Tuple[float, int, int]] = []
    for start in range(0, len(targets), 128):
        t, w2 = targets[start : start + 128], weights[start : start + 128] ** 2
        s_ff, s_tf = w2 @ f2, (w2 * t) @ f
        s_tt = (w2 * t * t).sum(1, keepdims=True)
        if with_b:
            s_w, s_t, s_f = w2.sum(1, keepdims=True), (w2 * t).sum(1, keepdims=True), w2 @ f
            raw = s_ff
            s_ff, s_tf, s_tt = s_ff - s_f ** 2 / s_w, s_tf - s_t * s_f / s_w, s_tt - s_t ** 2 / s_w
            s_ff = np.where(s_ff > 1e-10 * raw, s_ff, np.inf)
        rss = np.maximum(s_tt - s_tf ** 2 / s_ff, 0.0)
        score = 0.5 * n * np.log(np.maximum(rss / (n * variance), 1e-14)) + NODE_COST * (
            base_cost[start : start + 128, None] + lib.sizes[None, :]
        )
        score = np.where(np.isfinite(score), score, np.inf)
        limit = np.partition(score, min(keep, score.size) - 1, axis=None)[min(keep, score.size) - 1]
        # All that tie with the last one, in a fixed order; the cut below then does not depend on rounding.
        for i, j in np.argwhere(np.isfinite(score) & (score <= limit + TIE)):
            out.append((round(float(score[i, j]) / TIE) * TIE, start + int(i), int(j)))
    out.sort()
    return out[:keep]


def _polish(link: Link, form: str, g: Any, f: Any, y: Any, with_b: bool) -> Optional[Tuple[Tuple[float, ...], float]]:
    """Gauss-Newton with step halving on the error in y, started from the weighted linear fit."""

    def predict(p: Any) -> Any:
        u = p[0] * f + (p[1] if with_b else 0.0) + (g if form == "sum" else 0.0)
        v = link.forward(u)
        slope = link.slope(u) * (g if form == "product" else 1.0)
        return (g * v if form == "product" else v), slope

    t = link.undo(y / g) if form == "product" else link.undo(y) - g
    w = link.slope(t if form == "product" else t + g) * (g if form == "product" else 1.0)
    design = np.stack([f, np.ones_like(f)], 1) if with_b else f[:, None]
    p = np.linalg.lstsq(design * w[:, None], t * w, rcond=None)[0]
    pred, slope = predict(p)
    rss = float(((pred - y) ** 2).sum())
    if not math.isfinite(rss):
        return None
    for _ in range(12):
        step = np.linalg.lstsq(design * slope[:, None], y - pred, rcond=None)[0]
        for scale in (1.0, 0.5, 0.25, 0.1):
            q = p + scale * step
            pred_q, slope_q = predict(q)
            rss_q = float(((pred_q - y) ** 2).sum())
            if math.isfinite(rss_q) and np.all(np.isfinite(slope_q)) and rss_q < rss:
                gain = rss - rss_q
                p, pred, slope, rss = q, pred_q, slope_q, rss_q
                break
        else:
            break
        if gain <= 1e-9 * rss:
            break
    return tuple(float(v) for v in p), rss


def _text(candidate: Candidate) -> Tuple[str, str, str, str]:
    form, link, g, f, _ = candidate.template
    return form, link, g.to_infix(), f.to_infix()


def search_structure(names: Sequence[str], xs: Sequence[Sequence[float]], ys: Sequence[float],
                     max_size: int = MAX_SIZE, max_prefactor_size: int = MAX_PREFACTOR_SIZE) -> Optional[Candidate]:
    """Best expression for y(X) found within the size bounds, or None."""
    if np is None:
        raise RuntimeError("structure_search.py needs NumPy")
    x = np.asarray(xs, dtype=np.float64)
    y = np.asarray(ys, dtype=np.float64)
    n = len(y)
    variance = float(np.var(y))
    if variance <= 0.0:
        return None
    columns = {name: x[:, i] for i, name in enumerate(names)}
    lib = enumerate_expressions(columns, max_size)
    pre = enumerate_expressions(columns, max_prefactor_size, unary=POLYNOMIAL_UNARY, max_transcendental=0)
    is_one = np.array([e == Const(1.0) for e in pre.exprs])
    found: List[Candidate] = []
    with np.errstate(all="ignore"):
        for name, link in _LINKS.items():
            for form in ("product", "sum"):
                if form == "product":
                    t = link.undo(y[None, :] / pre.values)
                    w = link.slope(t) * pre.values
                    cost = np.where(is_one, 0, pre.sizes + 1)
                else:
                    t = link.undo(y)[None, :] - pre.values
                    w = np.broadcast_to(link.slope(link.undo(y)), t.shape)
                    cost = pre.sizes + 1
                rows = np.flatnonzero(np.all(np.isfinite(t), axis=1) & np.all(np.isfinite(w), axis=1))
                if not len(rows):
                    continue
                for with_b in (False, True) if form == "product" else (False,):
                    for _, i, j in _shortlist(t[rows], w[rows], cost[rows], lib, variance, with_b, SHORTLIST):
                        r = rows[i]
                        fit = _polish(link, form, pre.values[r], lib.values[j], y, with_b)
                        if fit is None or any(c == 0.0 for c in fit[0]):
                            continue
                        template = (form, name, pre.exprs[r], lib.exprs[j], with_b)
                        size = _node_count(build_expression(template, fit[0]))
                        score = (
                            0.5 * n * math.log(max(fit[1] / (n * variance), EXACT_FLOOR))
                            + 0.5 * len(fit[0]) * math.log(n) + NODE_COST * size
                        )
                        found.append(Candidate(score, template, fit[0]))
    if not found:
        return None
    limit = min(c.score for c in found) + TIE
    return min((c for c in found if c.score <= limit), key=_text)


# ---------------------------------------------------------------------------
# Feynman-30
# ---------------------------------------------------------------------------


def structure_represents(template: Any, start: Sequence[float], names: Sequence[str],
                         points: Sequence[Sequence[float]], truth: Sequence[float]) -> bool:
    """True if some choice of the free constants reproduces noise-free data to 1e-6 relative RMS."""
    envs = [dict(zip(names, p)) for p in points]

    def residuals(p: Sequence[float]) -> List[float]:
        e = build_expression(template, p)
        r = [evaluate_scalar(e, env) - v for env, v in zip(envs, truth)]
        if not all(math.isfinite(v) for v in r):
            raise ValueError("non-finite prediction")
        return r

    try:
        best, _ = levenberg_marquardt(residuals, list(start), max_iters=80, tol=1e-28)
        rss = sum(v * v for v in residuals(best))
    except (ValueError, OverflowError, ZeroDivisionError):
        return False
    return rss <= 1e-12 * sum(v * v for v in truth)


def run_feynman_search(equations: Sequence[Any], num_points: int = 64, seed: int = 2026,
                       max_size: int = MAX_SIZE) -> Dict[str, Any]:
    """Search every formula from clean and from 1%-noise data and check the returned structure.

    The check uses 256 fresh noise-free points from a domain widened by 20% on each side, so an
    expression that only fits the sample does not pass. A range of one sign keeps its sign: the data
    cannot tell x from |x| there.
    """
    tok = CartesianMathTokenizer()

    def regime(noise: float, regime_seed: int) -> Dict[str, Any]:
        rows = []
        for eq in equations:
            rng = random.Random(f"feynman-search:{regime_seed}:{eq.feynman_id}")
            names = list(eq.variables)
            xs = [[rng.uniform(lo, hi) for lo, hi in eq.var_ranges] for _ in range(num_points)]
            clean = [eq.eval_fn(p, eq.true_params) for p in xs]
            rms = math.sqrt(sum(v * v for v in clean) / num_points)
            wide = [_widen(lo, hi) for lo, hi in eq.var_ranges]
            ys = [v + (rng.gauss(0.0, noise * rms) if noise else 0.0) for v in clean]
            cand = search_structure(names, xs, ys, max_size=max_size)
            row: Dict[str, Any] = {"feynman_id": eq.feynman_id, "name": eq.name, "truth": eq.infix, "found": False}
            if cand is not None:
                expr = quantize_expr(build_expression(cand.template, cand.constants), tok)
                ids = tok.encode_prefix(expr.to_prefix(), task="<TASK:DATA_REG>")
                fresh, values = [], []
                while len(fresh) < 256:
                    p = [rng.uniform(lo, hi) for lo, hi in wide]
                    v = _safe_eval(eq, p)
                    if v is not None:
                        fresh.append(p)
                        values.append(v)
                # Widening may leave the domain of the candidate itself (a square root, a logarithm).
                usable = [
                    i for i, p in enumerate(fresh)
                    if math.isfinite(evaluate_scalar(build_expression(cand.template, cand.constants), dict(zip(names, p))))
                ]
                row.update(
                    expression=expr.to_infix(),
                    grammar_valid=verify_grammar_sequence(ids, tok),
                    num_constants=len(cand.constants),
                    checked_points=len(usable),
                    found=len(usable) >= 200 and structure_represents(
                        cand.template, cand.constants, names, [fresh[i] for i in usable], [values[i] for i in usable]
                    ),
                )
            rows.append(row)
        found = sum(r["found"] for r in rows)
        return {"noise_level": noise, "num_equations": len(rows), "found_count": found,
                "found_rate_pct": round(100.0 * found / len(rows), 2), "equations": rows}

    return {
        "benchmark_name": "Feynman-30: Structure Search by Enumeration",
        "evaluation_type": "structure_search_from_observations",
        "structure_given": False,
        "neural_model": None,
        "num_points_per_equation": num_points,
        "max_size": max_size,
        "max_prefactor_size": MAX_PREFACTOR_SIZE,
        "criterion": "with its constants refitted, the returned structure reproduces 256 fresh noise-free points "
                     "from a widened domain to 1e-6 relative RMS",
        "caveat": "the candidate family was designed with these formulas in view",
        "clean_0pct": regime(0.0, seed),
        "noisy_1pct": regime(0.01, seed + 1),
    }


def _widen(lo: float, hi: float) -> Tuple[float, float]:
    pad = 0.2 * (hi - lo)
    return (max(lo - pad, 0.5 * lo) if lo > 0.0 else lo - pad, min(hi + pad, 0.5 * hi) if hi < 0.0 else hi + pad)


def _safe_eval(eq: Any, p: Sequence[float]) -> Optional[float]:
    try:
        v = eq.eval_fn(p, eq.true_params)
    except (ValueError, OverflowError, ZeroDivisionError):
        return None
    return v if math.isfinite(v) and abs(v) < 1e6 else None

