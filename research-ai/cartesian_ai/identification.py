"""Least-squares identification of physical laws from exactly what the model is shown.

Every function here reads only `points`, `raster_u8_b64`, `raster_shape` and `task` of a record,
that is, the network input. It never reads coefficients, noise level or generator metadata. Two uses:

  * a proof that the coefficient can be recovered from the input (`physics_data.py`, tests);
  * the least-squares baseline and the constant-refinement step in `evaluate.py`.

Fields u(x, t) use the weak form: the equation is multiplied by compactly supported test functions
phi and integrated by parts, so derivatives fall on phi instead of on noisy, 8-bit quantized data
(Messenger and Bortz, "Weak SINDy for partial differential equations", J. Comput. Phys. 443, 2021).
Trajectories (t, q, p) use energy conservation, 0.5 p^2 = E - V(q), linear in E and in the
coefficients of V.

Standard library only.
"""

from __future__ import annotations

import base64
import math
import sys
from functools import lru_cache
from itertools import combinations
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional, Sequence, Tuple

_RESEARCH_AI_ROOT = Path(__file__).resolve().parent.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai.canonical import polynomial_terms  # noqa: E402
from cartesian_ai.data_factory import Binary, Const, Expr, Unary, Var  # noqa: E402

Monomial = Tuple[Tuple[str, int], ...]

# Test functions phi(s) = (1 - s^2)^BUMP_POWER on |s| < 1, half-width in pixels, centre spacing.
BUMP_POWER = 6
BUMP_HALF_WIDTH = 14
BUMP_STRIDE = 4

LEADING_TERMS: Tuple[Monomial, ...] = ((("y_tt", 1),), (("y_t", 1),))


class LinearFit(NamedTuple):
    coefficients: List[float]
    r2: float  # in-sample coefficient of determination of the regression
    num_equations: int


# ---------------------------------------------------------------------------
# Small dense least squares
# ---------------------------------------------------------------------------


def solve_least_squares(rows: Sequence[Sequence[float]], rhs: Sequence[float]) -> Optional[List[float]]:
    """min ||A c - b|| by column-scaled normal equations; None when A is numerically rank deficient."""
    if not rows:
        return None
    n = len(rows[0])
    if n == 0:
        return []
    if len(rows) < n:
        return None
    norms = [math.sqrt(sum(r[j] * r[j] for r in rows)) for j in range(n)]
    if min(norms) <= 0.0 or not all(math.isfinite(v) for v in norms):
        return None
    m = [
        [sum(r[i] * r[j] for r in rows) / (norms[i] * norms[j]) for j in range(n)]
        + [sum(r[i] * b for r, b in zip(rows, rhs)) / norms[i]]
        for i in range(n)
    ]
    for col in range(n):
        piv = max(range(col, n), key=lambda k: abs(m[k][col]))
        if abs(m[piv][col]) < 1e-10:
            return None
        m[col], m[piv] = m[piv], m[col]
        for k in range(col + 1, n):
            f = m[k][col] / m[col][col]
            for j in range(col, n + 1):
                m[k][j] -= f * m[col][j]
    out = [0.0] * n
    for i in range(n - 1, -1, -1):
        out[i] = (m[i][n] - sum(m[i][j] * out[j] for j in range(i + 1, n))) / m[i][i]
    return [out[j] / norms[j] for j in range(n)]


def r_squared(pred: Sequence[float], truth: Sequence[float]) -> float:
    mean = sum(truth) / len(truth)
    tss = sum((t - mean) ** 2 for t in truth)
    rss = sum((p - t) ** 2 for p, t in zip(pred, truth))
    if tss <= 0.0:
        return 1.0 if rss <= 0.0 else -math.inf
    return 1.0 - rss / tss


def _fit(columns: Sequence[Sequence[float]], rhs: Sequence[float]) -> Optional[LinearFit]:
    rows = list(zip(*columns)) if columns else [() for _ in rhs]
    coefs = solve_least_squares(rows, rhs)
    if coefs is None or not all(math.isfinite(c) for c in coefs):
        return None
    pred = [sum(c * v for c, v in zip(coefs, row)) for row in rows]
    return LinearFit(coefs, r_squared(pred, rhs), len(rhs))


# ---------------------------------------------------------------------------
# Fields: reconstruct u(x, t) in physical units, then integrate against test functions
# ---------------------------------------------------------------------------


class ObservedField(NamedTuple):
    values: List[List[float]]  # [time row][space column], physical units
    dx: float
    dt: float


def reconstruct_field(rec: Dict[str, Any]) -> ObservedField:
    """Combine the normalized raster (shape) with the (x, t, u) points (window and scale)."""
    pts = rec["points"]
    if len(pts[0]) != 3:
        raise ValueError("a time axis is required: these points have no t column, so coefficients are not identifiable")
    nt, nx = rec["raster_shape"]
    raw = base64.b64decode(rec["raster_u8_b64"])
    x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
    t0, t1 = min(p[1] for p in pts), max(p[1] for p in pts)
    dx, dt = (x1 - x0) / (nx - 1), (t1 - t0) / (nt - 1)
    if dx <= 0.0 or dt <= 0.0:
        raise ValueError("points do not span a space-time window")
    # u = lo + span * pixel, by least squares over the observed points
    rows, rhs = [], []
    for x, t, u in pts:
        c, r = int(round((x - x0) / dx)), int(round((t - t0) / dt))
        rows.append((1.0, float(raw[r * nx + c])))
        rhs.append(u)
    fit = solve_least_squares(rows, rhs)
    if fit is None:
        raise ValueError("constant field: the raster scale cannot be recovered")
    lo, gain = fit
    lut = [lo + gain * v for v in range(256)]
    return ObservedField([[lut[raw[r * nx + c]] for c in range(nx)] for r in range(nt)], dx, dt)


@lru_cache(maxsize=None)
def _bump(order: int, half_width: int) -> Tuple[float, ...]:
    """d^order/ds^order (1 - s^2)^BUMP_POWER sampled at s = i / half_width."""
    poly = [0.0] * (2 * BUMP_POWER + 1)
    for k in range(BUMP_POWER + 1):
        poly[2 * k] = float(math.comb(BUMP_POWER, k)) * (-1.0) ** k
    for _ in range(order):
        poly = [i * poly[i] for i in range(1, len(poly))]
    out = []
    for i in range(-half_width, half_width + 1):
        s = i / half_width
        acc = 0.0
        for c in reversed(poly):
            acc = acc * s + c
        out.append(acc)
    return tuple(out)


def _split_monomial(mono: Monomial) -> Optional[Tuple[float, int, int, int]]:
    """Write a monomial as factor * d_x^a d_t^b (y^n); None if it is not such a total derivative."""
    powers = dict(mono)
    if any(p < 1 for p in powers.values()):
        return None
    n = powers.pop("y", 0)
    if not powers:
        return (1.0, n, 0, 0)  # n = 0 is a constant source term
    if len(powers) != 1:
        return None
    atom, p = next(iter(powers.items()))
    if p != 1 or not atom.startswith("y_"):
        return None
    a, b = atom.count("x"), atom.count("t")
    if n == 0:
        return (1.0, 1, a, b)
    if a + b == 1:  # y^n y_x = (y^(n+1))_x / (n+1)
        return (1.0 / (n + 1), n + 1, a, b)
    return None


def weak_column(field: ObservedField, mono: Monomial, half_width: int = BUMP_HALF_WIDTH) -> Optional[List[float]]:
    """Integrals of one term against every test function (up to the common factor dx*dt)."""
    parts = _split_monomial(mono)
    if parts is None:
        return None
    factor, n, a, b = parts
    if a > 4 or b > 4:
        return None
    m = half_width
    wx, wt = _bump(a, m), _bump(b, m)
    sign = (-1.0) ** (a + b)
    scale = factor * sign / ((m * field.dx) ** a * (m * field.dt) ** b)
    grid = field.values if n == 1 else [[v ** n for v in row] for row in field.values]
    nt, nx = len(grid), len(grid[0])
    x_centres = range(m, nx - m, BUMP_STRIDE)
    partial = [[sum(w * v for w, v in zip(wx, row[c - m : c + m + 1])) for c in x_centres] for row in grid]
    out = []
    for tc in range(m, nt - m, BUMP_STRIDE):
        window = partial[tc - m : tc + m + 1]
        for j in range(len(x_centres)):
            out.append(scale * sum(w * row[j] for w, row in zip(wt, window)))
    return out


def equation_structure(expr: Expr) -> Optional[Tuple[Monomial, List[Monomial], List[float]]]:
    """Read `lhs - rhs` as (leading time derivative, other terms, their coefficients on the rhs)."""
    terms = polynomial_terms(expr)
    if not terms:
        return None
    lead = next((m for m in LEADING_TERMS if m in terms), None)
    if lead is None:
        return None
    k = terms.pop(lead)
    monos = sorted(terms)
    return lead, monos, [-terms[m] / k for m in monos]


def fit_field_law(field: ObservedField, lead: Monomial, monos: Sequence[Monomial]) -> Optional[LinearFit]:
    """Regress the leading time derivative on the given terms in weak form."""
    rhs = weak_column(field, lead)
    cols = [weak_column(field, m) for m in monos]
    if rhs is None or any(c is None for c in cols):
        return None
    return _fit(cols, rhs)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Trajectories: 0.5 p^2 = E - sum_i c_i phi_i(q)
# ---------------------------------------------------------------------------


def evaluate_scalar(expr: Expr, env: Dict[str, float]) -> float:
    """Evaluate `expr` with named variables; NaN outside its domain."""
    if isinstance(expr, Const):
        return float(expr.value)
    if isinstance(expr, Var):
        if expr.name in env:
            return env[expr.name]
        return expr.eval_scalar(0.0)  # pi and e; anything else raises ValueError
    if isinstance(expr, Unary):
        return Unary(expr.op, Const(evaluate_scalar(expr.arg, env))).eval_scalar(0.0)
    if isinstance(expr, Binary):
        a, b = evaluate_scalar(expr.left, env), evaluate_scalar(expr.right, env)
        return Binary(expr.op, Const(a), Const(b)).eval_scalar(0.0)
    raise TypeError(f"unsupported expression node {type(expr)}")


def split_potential(expr: Expr) -> Optional[Tuple[List[float], List[Expr]]]:
    """Split H(q, p) = 0.5 p^2 + sum_i c_i phi_i(q) + const into (c_i, phi_i).

    Returns None unless the kinetic term is exactly 0.5 p^2 and everything else depends on q only.
    The additive constant is dropped: it does not affect the motion.
    """
    coefs: List[float] = []
    basis: List[Expr] = []
    kinetic = 0.0

    def variables(e: Expr) -> set:
        if isinstance(e, Var):
            return {e.name} - {"pi", "e"}
        if isinstance(e, Unary):
            return variables(e.arg)
        if isinstance(e, Binary):
            return variables(e.left) | variables(e.right)
        return set()

    def is_p_squared(e: Expr) -> bool:
        if isinstance(e, Unary):
            return e.op == "sq" and e.arg == Var("p")
        if isinstance(e, Binary) and e.op == "^":
            return e.left == Var("p") and isinstance(e.right, Const) and e.right.value == 2.0
        return isinstance(e, Binary) and e.op == "*" and e.left == Var("p") and e.right == Var("p")

    def walk(e: Expr, scale: float) -> bool:
        nonlocal kinetic
        if not variables(e):
            return True
        if isinstance(e, Unary) and e.op == "neg":
            return walk(e.arg, -scale)
        if isinstance(e, Binary):
            if e.op in ("+", "-"):
                return walk(e.left, scale) and walk(e.right, scale if e.op == "+" else -scale)
            if e.op == "*" and not variables(e.left):
                return walk(e.right, scale * evaluate_scalar(e.left, {}))
            if e.op == "*" and not variables(e.right):
                return walk(e.left, scale * evaluate_scalar(e.right, {}))
            if e.op == "/" and not variables(e.right):
                d = evaluate_scalar(e.right, {})
                return d != 0.0 and walk(e.left, scale / d)
            if e.op == "/" and not variables(e.left):
                scale *= evaluate_scalar(e.left, {})
                e = Binary("/", Const(1.0), e.right)
        if is_p_squared(e):
            kinetic += scale
            return True
        if variables(e) != {"q"}:
            return False
        for i, phi in enumerate(basis):
            if phi == e:
                coefs[i] += scale
                return True
        coefs.append(scale)
        basis.append(e)
        return True

    if not walk(expr, 1.0) or abs(kinetic - 0.5) > 1e-9 or not basis:
        return None
    if not all(math.isfinite(c) for c in coefs):
        return None
    return coefs, basis


def fit_potential(points: Sequence[Sequence[float]], basis: Sequence[Expr]) -> Optional[LinearFit]:
    """Regress 0.5 p^2 on 1 and phi_i(q); returned coefficients are those of V, without the energy."""
    if len(points[0]) != 3:
        raise ValueError("expected (t, q, p) points")
    cols: List[List[float]] = [[1.0] * len(points)]
    for phi in basis:
        col = [-evaluate_scalar(phi, {"q": q}) for _, q, _ in points]
        if not all(math.isfinite(v) for v in col):
            return None
        cols.append(col)
    fit = _fit(cols, [0.5 * p * p for _, _, p in points])
    if fit is None:
        return None
    return LinearFit(fit.coefficients[1:], fit.r2, fit.num_equations)


# ---------------------------------------------------------------------------
# One entry point per record
# ---------------------------------------------------------------------------


class LawFit(NamedTuple):
    """Coefficients refitted for a fixed structure, next to the ones the expression carried."""

    terms: List[str]
    initial: List[float]
    refined: List[float]
    r2: float
    num_equations: int


def refit_law(rec: Dict[str, Any], expr: Expr, field: Optional[ObservedField] = None) -> Optional[LawFit]:
    """Refit the linear coefficients of `expr` to the record's input, keeping its structure.

    Returns None if the structure is outside the scope above (no time derivative, terms that are not
    total derivatives, a non-standard kinetic term) or the regression is rank deficient.
    """
    if rec["task"] == "<TASK:PDE_DISCOVER>":
        parts = equation_structure(expr)
        if parts is None:
            return None
        lead, monos, initial = parts
        fit = fit_field_law(field if field is not None else reconstruct_field(rec), lead, monos)
        names = ["*".join(a if p == 1 else f"{a}^{p}" for a, p in m) or "1" for m in monos]
    elif rec["task"] == "<TASK:LAGRANGIAN>":
        split = split_potential(expr)
        if split is None:
            return None
        initial, basis = split
        fit = fit_potential(rec["points"], basis)
        names = [b.to_infix() for b in basis]
    else:
        raise ValueError(f"refit_law does not handle task {rec['task']}")
    if fit is None:
        return None
    return LawFit(names, list(initial), fit.coefficients, fit.r2, fit.num_equations)


# ---------------------------------------------------------------------------
# Structure search by sparse regression (baseline without a network)
# ---------------------------------------------------------------------------

FIELD_LIBRARY: Tuple[Monomial, ...] = (
    (("y", 1),), (("y", 2),), (("y", 3),), (("y_x", 1),), (("y_xx", 1),), (("y_xxx", 1),), (("y", 1), ("y_x", 1)),
)
FIRST_ORDER: Monomial = (("y_t", 1),)
_Q = Var("q")
POTENTIAL_LIBRARY: Tuple[Expr, ...] = (
    _Q, Unary("sq", _Q), Binary("^", _Q, Const(3.0)), Binary("^", _Q, Const(4.0)), Unary("cos", _Q), Unary("sin", _Q),
    Binary("/", Const(1.0), _Q), Binary("/", Const(1.0), Unary("sq", _Q)),
)
# A larger subset must cut the unexplained variance by this factor to be preferred. Fixed by hand,
# not tuned on held-out data.
SPARSITY_FACTOR = 3.0
UNEXPLAINED_FLOOR = 1e-6


class SparseLaw(NamedTuple):
    lead: Optional[Monomial]  # None for a Hamiltonian
    terms: List[Any]  # monomials for a field, expressions in q for a potential
    coefficients: List[float]
    r2: float


def _best_subset(columns: Sequence[Sequence[float]], rhs: Sequence[float], always: Sequence[int],
                 max_terms: int) -> Optional[Tuple[Tuple[int, ...], LinearFit]]:
    """Exhaustive best subset per size, then the smallest size that a larger one does not clearly beat."""
    free = [i for i in range(len(columns)) if i not in always]
    chosen: Optional[Tuple[Tuple[int, ...], LinearFit]] = None
    for size in range(1, max_terms + 1):
        best = None
        for subset in combinations(free, size):
            idx = tuple(always) + subset
            fit = _fit([columns[i] for i in idx], rhs)
            if fit is not None and (best is None or fit.r2 > best[1].r2):
                best = (idx, fit)
        if best is None:
            continue
        if chosen is None or (1.0 - best[1].r2 + UNEXPLAINED_FLOOR) * SPARSITY_FACTOR < 1.0 - chosen[1].r2:
            chosen = best
    return chosen


def sparse_regression(rec: Dict[str, Any], max_terms: int = 3, field: Optional[ObservedField] = None) -> Optional[SparseLaw]:
    """Select the terms of the law, as well as their coefficients, from the model input alone."""
    if rec["task"] == "<TASK:PDE_DISCOVER>":
        obs = field if field is not None else reconstruct_field(rec)
        columns = {m: weak_column(obs, m) for m in FIELD_LIBRARY + (FIRST_ORDER,) + LEADING_TERMS[:1]}
        candidates = []
        for lead in LEADING_TERMS:
            library = list(FIELD_LIBRARY) + ([FIRST_ORDER] if lead != FIRST_ORDER else [])
            sel = _best_subset([columns[m] or [] for m in library], columns[lead] or [], (), max_terms)
            if sel is not None:
                candidates.append((sel[1].r2, SparseLaw(lead, [library[i] for i in sel[0]], sel[1].coefficients, sel[1].r2)))
        if not candidates:
            return None
        # First order in time wins unless second order explains the data clearly better.
        by_lead = {c[1].lead: c[1] for c in candidates}
        first, second = by_lead.get(FIRST_ORDER), by_lead.get(LEADING_TERMS[0])
        if first is None or second is None:
            return first or second
        better = (1.0 - second.r2 + UNEXPLAINED_FLOOR) * SPARSITY_FACTOR < 1.0 - first.r2
        return second if better else first
    if rec["task"] == "<TASK:LAGRANGIAN>":
        pts = [p if len(p) == 3 else [0.0, p[0], p[1]] for p in rec["points"]]
        cols: List[List[float]] = [[1.0] * len(pts)]
        basis: List[Expr] = []
        for phi in POTENTIAL_LIBRARY:
            col = [-evaluate_scalar(phi, {"q": q}) for _, q, _ in pts]
            if all(math.isfinite(v) for v in col):
                cols.append(col)
                basis.append(phi)
        sel = _best_subset(cols, [0.5 * p * p for _, _, p in pts], (0,), 2)
        if sel is None:
            return None
        return SparseLaw(None, [basis[i - 1] for i in sel[0][1:]], sel[1].coefficients[1:], sel[1].r2)
    return None
