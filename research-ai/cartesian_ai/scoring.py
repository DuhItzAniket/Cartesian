"""Score one predicted expression against the true law of a record, and refine its constants.

Metrics (all per record; `evaluate.py` aggregates them):

  exact_tokens      predicted token ids equal the target ids
  exact_canonical   equal canonical keys: same law, possibly written differently
  skeleton_match    equal canonical skeletons (sign and value of coefficients ignored)
                    Hamiltonians are compared up to an additive constant, here and above.
  coefficient_error median relative error over the constants, only when the skeleton matches.
                    PDEs are scaled so that the leading time derivative has coefficient 1; implicit
                    curves so that the first term of the canonical form has.
                    Outside PDEs, constants equal to +-1 in the truth and the kinetic coefficient 0.5
                    are skipped: they are structure, not measurements.
  r2                agreement of predicted and true law, not of prediction and noisy data:
                      functions        f(x) on a grid that avoids the input abscissae
                      PDEs             the right-hand side, in weak form on the observed field
                      Hamiltonians     the force -dV/dq over the observed range of q
  curve_distance    implicit curves only: RMS first-order distance |F|/|grad F| of the observed
                    points to the predicted curve
  recovered         skeleton_match, and after refinement r2 >= 0.999 (curve_distance <= 1e-3)

Refinement keeps the predicted structure and refits its constants to the model input by least
squares. It never sees the true structure or constants. In functions, derivatives and curves only
constants that are written out are refitted: a predicted `sin(x)` keeps its unit coefficients although
its skeleton equals that of `1.3*sin(0.7*x)`, so `recovered` is a conservative count there.

Standard library only.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

_RESEARCH_AI_ROOT = Path(__file__).resolve().parent.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai.canonical import CanonicalForm, canonical_form, is_equation_record  # noqa: E402
from cartesian_ai.data_factory import (  # noqa: E402
    DOMAIN_MAX,
    DOMAIN_MIN,
    Binary,
    Const,
    Expr,
    Unary,
    Var,
    diff_expr,
    parse_prefix_ids,
    quantize_expr,
    verify_grammar_sequence,
)
from cartesian_ai.eval_closed_loop import levenberg_marquardt  # noqa: E402
from cartesian_ai.identification import (  # noqa: E402
    ObservedField,
    equation_structure,
    evaluate_scalar,
    fit_potential,
    r_squared,
    reconstruct_field,
    refit_law,
    split_potential,
    weak_column,
)
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

FUNCTION_TYPES = ("explicit_1d", "symbolic_diff")
R2_THRESHOLD = 0.999
CURVE_THRESHOLD = 1e-3
_GRID = [DOMAIN_MIN + (DOMAIN_MAX - DOMAIN_MIN) * i / 200.0 for i in range(201)]


def record_kind(rec: Dict[str, Any]) -> str:
    """function | derivative | curve | field | trajectory | field_without_time"""
    st = rec["sample_type"]
    if st == "explicit_1d":
        return "function"
    if st == "symbolic_diff":
        return "derivative"
    if st == "implicit_2d":
        return "curve"
    if rec["task"] == "<TASK:LAGRANGIAN>":
        return "trajectory"
    if rec["task"] == "<TASK:PDE_DISCOVER>":
        return "field" if len(rec["points"][0]) == 3 else "field_without_time"
    raise ValueError(f"no scoring rule for sample type {st!r}")


def encode_expression(expr: Expr, task: str, tokenizer: CartesianMathTokenizer) -> List[int]:
    """Token ids of `expr` with constants rounded to the tokenizer's grid."""
    return tokenizer.encode_prefix(quantize_expr(expr, tokenizer).to_prefix(), task=task)


# ---------------------------------------------------------------------------
# Constant refinement for functions and curves (nonlinear least squares)
# ---------------------------------------------------------------------------


def extract_and_bind_constants(
    expr: Expr, anchor_last_const: bool = False
) -> Tuple[List[float], Callable[[Sequence[float]], Expr]]:
    """Return `(initial values, rebuild(values) -> Expr)` for the free constants of `expr`.

    Exponents in `base ^ const` are structure and stay fixed. With `anchor_last_const`, one nonzero
    constant is also fixed, so that a residual F(x, y) cannot be reduced by scaling F to zero. The fit
    then cannot reach curves in which that constant differs (`eval_neural_plus_lm.py` has this limit).
    """
    found: List[float] = []

    def collect(node: Expr, exponent: bool) -> None:
        if isinstance(node, Const):
            if not exponent:
                found.append(float(node.value))
        elif isinstance(node, Unary):
            collect(node.arg, False)
        elif isinstance(node, Binary):
            collect(node.left, False)
            collect(node.right, node.op == "^")

    collect(expr, False)
    anchor = -1
    if anchor_last_const and len(found) >= 2:
        anchor = next((i for i in range(len(found) - 1, -1, -1) if abs(found[i]) > 1e-3), -1)
    initial = [v for i, v in enumerate(found) if i != anchor]

    def rebuild(values: Sequence[float]) -> Expr:
        index, cursor = 0, 0

        def walk(node: Expr, exponent: bool) -> Expr:
            nonlocal index, cursor
            if isinstance(node, Const):
                if exponent:
                    return node
                here, index = index, index + 1
                if here == anchor:
                    return node
                cursor += 1
                return Const(float(values[cursor - 1]))
            if isinstance(node, Unary):
                return Unary(node.op, walk(node.arg, False))
            if isinstance(node, Binary):
                left = walk(node.left, False)
                return Binary(node.op, left, walk(node.right, node.op == "^"))
            return node

        return walk(expr, False)

    return initial, rebuild


def _least_squares_refine(expr: Expr, residuals: Callable[[Expr], List[float]]) -> Expr:
    initial, rebuild = extract_and_bind_constants(expr)
    if not initial:
        return expr

    def fn(p: List[float]) -> List[float]:
        r = residuals(rebuild(p))
        if not all(math.isfinite(v) and abs(v) < 1e6 for v in r):
            raise ValueError("non-finite residual")
        return r

    try:
        before = sum(v * v for v in fn(initial))
        best, _ = levenberg_marquardt(fn, initial, max_iters=60, tol=1e-18)
        after = sum(v * v for v in fn(best))
    except (ValueError, OverflowError, ZeroDivisionError):
        return expr
    return rebuild(best) if after < before else expr


def _simpson_residuals(points: Sequence[Sequence[float]]) -> Callable[[Expr], List[float]]:
    """f(x_{k+1}) - f(x_{k-1}) minus Simpson's rule for the predicted derivative on the same nodes."""

    def fn(e: Expr) -> List[float]:
        d = [e.eval_scalar(x) for x, _ in points]
        return [
            (points[k + 1][0] - points[k - 1][0]) / 6.0 * (d[k - 1] + 4.0 * d[k] + d[k + 1])
            - (points[k + 1][1] - points[k - 1][1])
            for k in range(1, len(points) - 1)
        ]

    return fn


def _curve_distances(expr: Expr, points: Sequence[Sequence[float]]) -> List[float]:
    eps = 1e-5
    out = []
    for x, y in points:
        gx = (expr.eval_scalar(x + eps, y) - expr.eval_scalar(x - eps, y)) / (2.0 * eps)
        gy = (expr.eval_scalar(x, y + eps) - expr.eval_scalar(x, y - eps)) / (2.0 * eps)
        g = math.hypot(gx, gy)
        # A vanishing gradient gives no distance; NaN marks the prediction as failed.
        out.append(expr.eval_scalar(x, y) / g if g > 1e-9 else math.nan)
    return out


def _monomial_expr(mono: Sequence[Tuple[str, int]]) -> Optional[Expr]:
    out: Optional[Expr] = None
    for atom, power in mono:
        e: Expr = Var("y") if atom.startswith("y") else Var(atom)
        for v in atom[2:]:
            e = Unary(f"diff_{v}", e)
        if power != 1:
            e = Binary("^", e, Const(float(power)))
        out = e if out is None else Binary("*", out, e)
    return out


def build_equation(lead: Sequence[Tuple[str, int]], monos: Sequence[Any], coefs: Sequence[float]) -> Expr:
    """lead - sum_i coefs_i * monos_i as an expression."""
    lead_expr = _monomial_expr(lead)
    assert lead_expr is not None
    rhs: Expr = Const(0.0)
    for i, (m, c) in enumerate(zip(monos, coefs)):
        e = _monomial_expr(m)
        term: Expr = Const(c) if e is None else Binary("*", Const(c), e)
        rhs = term if i == 0 else Binary("+", rhs, term)
    return Binary("-", lead_expr, rhs)


def build_hamiltonian(coefs: Sequence[float], basis: Sequence[Expr]) -> Expr:
    out: Expr = Binary("*", Const(0.5), Unary("sq", Var("p")))
    for c, phi in zip(coefs, basis):
        out = Binary("+", out, Binary("*", Const(c), phi))
    return out


def _trajectory_points(rec: Dict[str, Any]) -> List[List[float]]:
    # The old corpus stores (q, p) without time; the energy regression does not use the time.
    return [p if len(p) == 3 else [0.0, p[0], p[1]] for p in rec["points"]]


def refine(rec: Dict[str, Any], expr: Expr, field: Optional[ObservedField] = None) -> Optional[Expr]:
    """Refit the constants of `expr` to the model input; None if the structure cannot be refitted."""
    kind = record_kind(rec)
    if kind == "function":
        pts = rec["points"]
        return _least_squares_refine(expr, lambda e: [e.eval_scalar(x) - y for x, y in pts])
    if kind == "derivative":
        return _least_squares_refine(expr, _simpson_residuals(rec["points"]))
    if kind == "curve":
        # The distance F/|grad F| does not change when F is scaled, so no constant has to be held fixed.
        # Holding one would freeze, for example, the radius of a circle at its predicted value.
        return _least_squares_refine(expr, lambda e: _curve_distances(e, rec["points"]))
    if kind == "field":
        parts = equation_structure(expr)
        fit = refit_law(rec, expr, field)
        return build_equation(parts[0], parts[1], fit.refined) if parts and fit else None
    if kind == "trajectory":
        split = split_potential(expr)
        fit_v = fit_potential(_trajectory_points(rec), split[1]) if split else None
        return build_hamiltonian(fit_v.coefficients, split[1]) if split and fit_v else None
    return None


def data_misfit(rec: Dict[str, Any], expr: Expr, field: Optional[ObservedField] = None) -> float:
    """Unexplained fraction of the model input after refitting the constants of `expr`; no truth used.

    Comparable between expressions for one record only. inf if the expression cannot be evaluated.
    """
    kind = record_kind(rec)
    try:
        if kind in ("field", "trajectory"):
            fit = refit_law({**rec, "points": _trajectory_points(rec)} if kind == "trajectory" else rec, expr, field)
            return 1.0 - fit.r2 if fit is not None else math.inf
        best = refine(rec, expr, field)
        if best is None:
            return math.inf
        if kind == "function":
            truth = [y for _, y in rec["points"]]
            errors = [best.eval_scalar(x) - y for x, y in rec["points"]]
        elif kind == "derivative":
            pts = rec["points"]
            truth = [pts[k + 1][1] - pts[k - 1][1] for k in range(1, len(pts) - 1)]
            errors = _simpson_residuals(pts)(best)
        else:
            truth, errors = [1.0], _curve_distances(best, rec["points"])
        value = sum(e * e for e in errors) / max(sum(v * v for v in truth), 1e-300)
        return value if math.isfinite(value) else math.inf
    except (ValueError, TypeError, OverflowError, ZeroDivisionError):
        return math.inf


# ---------------------------------------------------------------------------
# Agreement with the true law
# ---------------------------------------------------------------------------


def _finite_r2(pred: Sequence[float], truth: Sequence[float]) -> float:
    if not all(math.isfinite(v) for v in pred):
        return -math.inf
    return r_squared(pred, truth)


def law_r2(rec: Dict[str, Any], pred: Expr, truth: Expr, field: Optional[ObservedField] = None) -> Optional[float]:
    """R^2 of the predicted against the true law; -inf if it cannot be evaluated, None if undefined."""
    kind = record_kind(rec)
    try:
        if kind in ("function", "derivative"):
            y = [truth.eval_scalar(x) for x in _GRID]
            keep = [i for i, v in enumerate(y) if math.isfinite(v)]
            return _finite_r2([pred.eval_scalar(_GRID[i]) for i in keep], [y[i] for i in keep])
        if kind == "field":
            obs = field if field is not None else reconstruct_field(rec)
            gold, cand = equation_structure(truth), equation_structure(pred)
            if gold is None:
                raise ValueError(f"true equation of {rec['id']} has no weak form")
            if cand is None or cand[0] != gold[0]:
                return -math.inf
            sides = []
            for _, monos, coefs in (cand, gold):
                cols = [weak_column(obs, m) for m in monos]
                if any(c is None for c in cols):
                    return -math.inf
                n = len(weak_column(obs, gold[0]) or [])
                sides.append([sum(c * col[i] for c, col in zip(coefs, cols)) for i in range(n)])  # type: ignore[index]
            return _finite_r2(sides[0], sides[1])
        if kind == "trajectory":
            q = [p[1] for p in _trajectory_points(rec)]
            grid = [min(q) + (max(q) - min(q)) * i / 100.0 for i in range(101)]
            forces = []
            for e in (pred, truth):
                split = split_potential(e)
                if split is None:
                    return -math.inf
                slope = [diff_expr(phi, "q") for phi in split[1]]
                forces.append([sum(c * evaluate_scalar(s, {"q": v}) for c, s in zip(split[0], slope)) for v in grid])
            return _finite_r2(forces[0], forces[1])
    except (ValueError, TypeError, OverflowError, ZeroDivisionError):
        return -math.inf
    return None


def _median_relative_error(pairs: Sequence[Tuple[float, float]]) -> Optional[float]:
    errs = sorted(abs(a - b) / abs(b) for a, b in pairs)
    if not errs:
        return None
    mid = len(errs) // 2
    return errs[mid] if len(errs) % 2 else 0.5 * (errs[mid - 1] + errs[mid])


def coefficient_error(pred: CanonicalForm, truth: CanonicalForm, hamiltonian: bool) -> Optional[float]:
    """Median relative error over the measured constants; None unless the skeletons are equal."""
    if pred.skeleton != truth.skeleton:
        return None
    return _median_relative_error([
        (a, b) for a, b, label in zip(pred.constants, truth.constants, truth.labels)
        if abs(b) != 1.0 and not (hamiltonian and label == "p^2")
    ])


def equation_coefficient_error(pred: Expr, truth: Expr) -> Optional[float]:
    """The same for an evolution equation, with its leading time derivative scaled to 1.

    Canonical forms divide by whichever term sorts first. In u_t = D u_xx - g u that is g, and the
    error would refer to 1/g and D/g instead of D and g.
    """
    a, b = equation_structure(pred), equation_structure(truth)
    if a is None or b is None or a[:2] != b[:2]:
        return None
    return _median_relative_error(list(zip(a[2], b[2])))


def score_prediction(
    rec: Dict[str, Any],
    pred_ids: Sequence[int],
    tokenizer: CartesianMathTokenizer,
    field: Optional[ObservedField] = None,
) -> Dict[str, Any]:
    """All metrics for one prediction."""
    kind = record_kind(rec)
    ids = [int(t) for t in pred_ids if int(t) != tokenizer.pad_id]
    truth = parse_prefix_ids(rec["token_ids"], tokenizer)
    out: Dict[str, Any] = {
        "valid": verify_grammar_sequence(ids, tokenizer),
        "exact_tokens": ids[2:] == list(rec["token_ids"])[2:],
        "exact_canonical": False,
        "skeleton_match": False,
        "coefficient_error_raw": None,
        "coefficient_error_refined": None,
        "r2_raw": None,
        "r2_refined": None,
        "curve_distance_refined": None,
        "recovered": False,
    }
    has_r2 = kind in ("function", "derivative", "field", "trajectory")
    if not out["valid"]:
        if has_r2:
            out["r2_raw"] = out["r2_refined"] = -math.inf
        return out
    pred = parse_prefix_ids(ids, tokenizer)
    equation, hamiltonian = is_equation_record(rec), kind == "trajectory"
    gold_form, pred_form = (canonical_form(e, equation, up_to_constant=hamiltonian) for e in (truth, pred))
    out["exact_canonical"] = pred_form.key == gold_form.key
    out["skeleton_match"] = pred_form.skeleton == gold_form.skeleton

    def error_of(e: Expr) -> Optional[float]:
        if kind == "field":
            return equation_coefficient_error(e, truth)
        return coefficient_error(canonical_form(e, equation, up_to_constant=hamiltonian), gold_form, hamiltonian)

    if out["skeleton_match"]:  # refitting can also reach the true skeleton by making two terms merge
        out["coefficient_error_raw"] = error_of(pred)
    out["predicted"] = pred.to_infix()
    if kind == "field_without_time":
        out["recovered"] = None  # the input does not determine the coefficient, so nothing can be refined
        return out

    if kind == "field" and field is None:
        field = reconstruct_field(rec)
    refined = refine(rec, pred, field)
    best = refined if refined is not None else pred
    if out["skeleton_match"]:
        out["coefficient_error_refined"] = error_of(best)
    out["refined"] = best.to_infix()
    if has_r2:
        out["r2_raw"] = law_r2(rec, pred, truth, field)
        out["r2_refined"] = law_r2(rec, best, truth, field)
        matched = out["r2_refined"] is not None and out["r2_refined"] >= R2_THRESHOLD
    else:
        try:
            d = _curve_distances(best, rec["points"])
            rms = math.sqrt(sum(v * v for v in d) / len(d))
        except (ValueError, OverflowError):  # a variable other than x and y, or an overflow
            rms = math.inf
        out["curve_distance_refined"] = rms if math.isfinite(rms) else math.inf
        matched = out["curve_distance_refined"] <= CURVE_THRESHOLD
    out["recovered"] = bool(out["skeleton_match"] and matched)
    return out

