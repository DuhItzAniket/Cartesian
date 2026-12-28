"""PySINDy and Operon on the records of the run implicate_v3, scored like the internal methods. EXPLORATORY.

    external_baselines.py validation --vault-root VAULT --split heldout_eval.json --out validation.jsonl
    external_baselines.py run  --tool pysindy|operon --records validation.jsonl --out raw.jsonl
    external_baselines.py tune --records validation.jsonl --selection selection.json --pysindy raw.jsonl --operon raw.jsonl --out tuning.json
    external_baselines.py score --protocol PROTOCOL --vault-root VAULT --split heldout_eval.json --rows heldout_rows.jsonl --out rows.jsonl

The records of the test tiers had been scored for the registered run before this comparison was planned. Its results are
exploratory and change no registered gate. PySR is not compared: its Julia packages could not be downloaded where this
was written. Versions: requirements-external.txt. PySINDy and Operon are both under the MIT licence.

What a tool sees. The points and the raster of a record, never its label, system or noise level. Fields go through
`identification.reconstruct_field`, the same reconstruction that `sparse_regression` uses. Operon gets no field record,
because it regresses a value on columns and has no weak form; neither tool gets implicit curves F(x, y) = 0, for which
both have the trivial answer F = 0.

What the libraries and settings encode, beyond the tool:

  pysindy, fields        weak form (WeakPDELibrary). Terms u, u^2, u^3, u_x, u_xx, u_xxx, u u_x (`matched`, the library of
                         sparse_regression) or with all products of u, u^2, u^3 with u_x, u_xx, u_xxx (`products`, the
                         library that the tool builds by default). The leading term is u_t or u_tt; for u_tt the library
                         also has u_t. The tool does not choose between the two, so the adapter does (see below).
  pysindy, trajectories  that the kinetic energy is p^2/2 and the force depends on q only. Terms of the potential: those of
                         sparse_regression: q, q^2, q^3, q^4, cos q, sin q, 1/q, 1/q^2, the last two only if q keeps its sign.
                         They are fitted through dp/dt = -V'(q) (differences, smoothed differences, or the weak form on the
                         points, on a cubic spline through them or on a smoothing spline) or through the energy relation
                         p^2/2 = E - V(q). `nested` adds the proposals from the polynomials alone.
                         `general` is the usual SINDy library in q and p without the knowledge that the force depends on q
                         only; an answer with a term in p is not a potential.
  operon, trajectories   the energy relation; functions + - * / square sin cos. The frequency of a sine or cosine is free. The
                         runs `columns` get cos q, sin q and 1/q as inputs, so they know the unit frequency as PySINDy does.
  operon, functions      + - * / square sin cos exp log sqrt abs, the functions of the generators. For derivative records the
                         function is fitted to the points and differentiated symbolically.

How one law is chosen. `fixed` settings use the tool's own rule: one threshold for all records, or for Operon its own
criterion (description length, BIC, AIC) on its Pareto front. For PySINDy the adapter then takes the order in time by the
rule of sparse_regression: first order unless second order leaves less than a third of the unexplained variance. `path`
settings let the tool propose supports (thresholds, backward elimination, forward selection, or `pooled` all of them;
Operon: the models of its Pareto fronts) and choose among them, order in time included, by
J = n ln(max(misfit, 1e-9)) + kappa ln(n) k, the criterion of the internal lists, with the tool's own misfit. For trajectories
`prediction h` puts the error of integrated trajectories, h points ahead of every point, in the place of the misfit. That uses
the times of the points, as the post hoc lists of trajectory_list.py do and the network's own selection does not. All settings
are chosen on the validation records of `reranking.tune` by most recoveries, one choice per kind of record.

Translation: `external_laws.py`. The score contains the constants as the tool wrote them (exact, coefficient_error_raw,
r2_raw) and after the refit that every method gets (`scoring.refine`; recovered, r2_refined). For functions and derivatives
`recovered_up_to_phase` also accepts a sine where the corpus writes a cosine with another phase.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import multiprocessing
import re
import sys
import warnings
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple

try:
    import numpy as np
except ImportError:
    np = None  # type: ignore

_RESEARCH_AI_ROOT = Path(__file__).resolve().parent.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai.canonical import canonical_form, is_equation_record  # noqa: E402
from cartesian_ai.data_factory import (  # noqa: E402
    MAX_TOKEN_LEN,
    Binary,
    Const,
    Expr,
    Unary,
    Var,
    diff_expr,
    parse_prefix_ids,
    simplify,
    verify_grammar_sequence,
)
from cartesian_ai.external_laws import (  # noqa: E402
    Node,
    Untranslatable,
    count_constants,
    factors_expr,
    normal_form,
    same_up_to_phase,
    sum_expr,
    without_negligible,
)
from cartesian_ai.identification import (  # noqa: E402
    FIRST_ORDER,
    LEADING_TERMS,
    SPARSITY_FACTOR,
    UNEXPLAINED_FLOOR,
    evaluate_scalar,
    reconstruct_field,
)
from cartesian_ai.scoring import (  # noqa: E402
    R2_THRESHOLD,
    build_equation,
    build_hamiltonian,
    encode_expression,
    law_r2,
    record_kind,
    score_prediction,
)
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402
from cartesian_ai.trajectory_list import compile_scalar  # noqa: E402

VERSIONS = {"pysindy": "2.1.0", "pyoperon": "0.6.2"}
KINDS = {"pysindy": ("field", "trajectory"), "operon": ("trajectory", "function", "derivative")}
FLOOR = 1e-9
KAPPAS = (0.5, 1.0, 2.0, 3.0, 5.0, 8.0, 12.0, 20.0, 30.0, 50.0, 80.0, 120.0)
SEED = 0


def require(name: str) -> Any:
    """Import a tool; a version other than the pinned one is an error, because its answers may differ."""
    import importlib

    try:
        module = importlib.import_module(name)
        from importlib.metadata import version

        found = version(name)
    except ImportError as exc:
        raise RuntimeError(f"{name} is not installed; see research-ai/requirements-external.txt") from exc
    if found != VERSIONS[name]:
        raise RuntimeError(f"{name} {found} is installed, the protocol uses {VERSIONS[name]}")
    warnings.filterwarnings("ignore", module=r"pysindy\.")  # one line per call about the labels of array axes
    return module


class Law(NamedTuple):
    """One answer of a tool in terms of the project."""

    lead: Any  # leading time derivative of a field, None otherwise
    terms: Tuple[Any, ...]  # monomials of a field, expressions in q, or the whole function
    coefficients: Tuple[float, ...]
    misfit: float  # unexplained fraction of the variance in the tool's own regression
    constants: int

    def expression(self, kind: str) -> Expr:
        if kind == "field":
            return build_equation(self.lead, self.terms, self.coefficients)
        if kind == "trajectory":
            return build_hamiltonian(self.coefficients, self.terms)
        return self.terms[0]


def criterion(misfit: float, constants: int, n: int, kappa: float) -> float:
    return n * math.log(max(misfit, FLOOR)) + kappa * math.log(n) * constants


# ---------------------------------------------------------------------------
# PySINDy: regression on a library
# ---------------------------------------------------------------------------

_Q = Var("q")
_ONE_OVER = Binary("/", Const(1.0), _Q)

#: name of the term of dp/dt -> (function of q, term of V, factor from the coefficient of the force to that of V)
FORCE: Dict[str, Tuple[Callable[[Any], Any], Expr, float]] = {
    "1": (lambda q: np.ones_like(q), _Q, -1.0),
    "q": (lambda q: q, Unary("sq", _Q), -1.0 / 2.0),
    "q^2": (lambda q: q ** 2, Binary("^", _Q, Const(3.0)), -1.0 / 3.0),
    "q^3": (lambda q: q ** 3, Binary("^", _Q, Const(4.0)), -1.0 / 4.0),
    "sin q": (lambda q: np.sin(q), Unary("cos", _Q), 1.0),
    "cos q": (lambda q: np.cos(q), Unary("sin", _Q), -1.0),
    "q^-2": (lambda q: q ** -2.0, _ONE_OVER, 1.0),
    "q^-3": (lambda q: q ** -3.0, Binary("/", Const(1.0), Unary("sq", _Q)), 1.0 / 2.0),
}
SINGULAR = ("q^-2", "q^-3")
POLYNOMIAL = ("1", "q", "q^2", "q^3")
#: value of the term of V at q, for the energy relation
POTENTIAL: Dict[str, Callable[[Any], Any]] = {
    "1": lambda q: q, "q": lambda q: q ** 2, "q^2": lambda q: q ** 3, "q^3": lambda q: q ** 4,
    "sin q": lambda q: np.cos(q), "cos q": lambda q: np.sin(q), "q^-2": lambda q: 1.0 / q, "q^-3": lambda q: q ** -2.0,
}

#: name in WeakPDELibrary with input "u" -> monomial of the project
FIELD_TERMS = {
    "u": (("y", 1),), "u^2": (("y", 2),), "u^3": (("y", 3),), "u_1": (("y_x", 1),), "u_11": (("y_xx", 1),),
    "u_111": (("y_xxx", 1),), "uu_1": (("y", 1), ("y_x", 1)), "u_t": (("y_t", 1),),
    **{f"{a}{b}": (("y", n), (d, 1)) for a, n in (("u^2", 2), ("u^3", 3), ("u", 1))
       for b, d in (("u_1", "y_x"), ("u_11", "y_xx"), ("u_111", "y_xxx"))},
}
MATCHED = ("u", "u^2", "u^3", "u_1", "u_11", "u_111", "uu_1")
LEADS = {"u_t": FIRST_ORDER, "u_tt": LEADING_TERMS[0]}

#: (number of test functions, half-width as a fraction of the window, exponent of the test function); the first is the tool's default
FIELD_WEAK = ((100, 0.05, 4), (200, 0.125, 6), (200, 0.22, 6), (200, 0.3, 6))
#: how dp/dt is obtained for a trajectory. `resampled` interpolates the points by a cubic spline before the weak form, `denoised`
#: smooths them by a cubic smoothing spline whose penalty generalized cross-validation chooses for every record.
TRAJECTORY_FORMS = ("energy", "energy7", "difference2", "difference4", "smooth7", "smooth11", "weak0.2",
                    "resampled0.012", "resampled0.02", "resampled0.04", "resampled0.07", "resampled0.1", "resampled0.2",
                    "denoised0.02", "denoised0.1")
GENERAL_FORMS = ("difference2", "smooth7", "weak0.2", "resampled0.1")  # `general` cannot be chosen (INCOMPLETE), so a few forms show what it gives
RESAMPLING = 8  # the weak form of the tool integrates piecewise linear functions; a cubic spline through the points gives it a finer grid

THRESHOLDS = (0.02, 0.05, 0.1, 0.15, 0.2, 0.3, 0.5, 0.7, 1.0, 1.5, 2.0, 3.0)
RELATIVE = (0.003, 0.01, 0.02, 0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.6)
PENALTIES = (1e-7, 3e-7, 1e-6, 3e-6, 1e-5, 3e-5, 1e-4, 3e-4, 1e-3)  # of the L0 term of SSR, which multiplies it by the condition number

PROPOSERS = ("stlsq", "stlsq normalized", "ssr residual 1e-06", "ssr residual 1e-09", "ssr value 1e-06", "ssr value 1e-09", "frols", "pooled")

#: Points ahead for which a law is integrated from every measured point, for the misfit `prediction`.
HORIZONS = (2, 4, 8)
SUBSTEPS = 4
UNPREDICTABLE = 1e6


class Regression(NamedTuple):
    names: List[str]
    theta: Any  # (rows, terms)
    target: Any  # (rows,)


def fixed_fits(r: Regression, only: Optional[str] = None) -> Dict[str, Any]:
    """Coefficient vectors of the optimizers with one setting each, chosen by the rule of the tool; `only` computes one.

    `normalized`: columns and target have norm 1, so that one threshold means the same for every record. The rule of FROLS
    is not used: `loss_` of PySINDy 2.1.0 adds its penalty to the explained instead of the unexplained variance.
    """
    import pysindy as ps

    size = float(np.linalg.norm(r.target)) or 1.0
    plain = {f"stlsq {t:g} alpha {a:g}": lambda t=t, a=a: ps.STLSQ(threshold=t, alpha=a)
             for t in THRESHOLDS for a in ((0.05, 1e-5) if t == 0.1 else (1e-5,))}
    plain.update({f"sr3 {t:g}": lambda t=t: ps.SR3(reg_weight_lam=ps.SR3.calculate_l0_weight(t, 1.0), regularizer="l0", relax_coeff_nu=1.0)
                  for t in (0.1, 0.2, 0.3)})
    plain.update({f"ensemble {t:g}": lambda t=t: ps.EnsembleOptimizer(ps.STLSQ(threshold=t, alpha=1e-5), bagging=True, n_models=10)
                  for t in (0.1, 0.2)})
    plain["ssr inflection"] = lambda: ps.SSR(alpha=1e-9, max_iter=len(r.names), criteria="model_residual", normalize_columns=True)
    normalized = {f"stlsq normalized {t:g}": lambda t=t: ps.STLSQ(threshold=t, alpha=1e-6, normalize_columns=True) for t in RELATIVE}
    normalized.update({f"ensemble normalized {t:g}": lambda t=t: ps.EnsembleOptimizer(
        ps.STLSQ(threshold=t, alpha=1e-6, normalize_columns=True), bagging=True, n_models=20) for t in (0.05, 0.1, 0.3)})
    normalized.update({f"ssr kappa {k:g}": lambda k=k: ps.SSR(
        alpha=1e-9, max_iter=len(r.names), criteria="model_residual", normalize_columns=True, kappa=k) for k in PENALTIES})
    out = {}
    for settings, scale in ((plain, 1.0), (normalized, size)):
        for name, make in settings.items():
            if only is not None and name != only:
                continue
            np.random.seed(SEED)
            found = _coefficients(make, r.theta, r.target / scale)
            if found is not None:
                out[name] = found * scale
    return out


def _coefficients(make: Callable[[], Any], theta: Any, target: Any) -> Optional[Any]:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return np.asarray(make().fit(theta, target).coef_)[0]
    except (ValueError, np.linalg.LinAlgError):  # too few rows, or a rank-deficient library
        return None


def path_fits(r: Regression, only: Optional[str] = None) -> Dict[str, List[Any]]:
    """Per proposer, the coefficient vectors of its supports, refitted by least squares (the tool's `unbias` step)."""
    import pysindy as ps

    if only is not None and only not in PROPOSERS:
        return {}

    size = float(np.linalg.norm(r.target))
    scaled = r.target / size if size > 0.0 else r.target
    proposals: Dict[str, List[Any]] = {
        "stlsq": [_coefficients(lambda t=t: ps.STLSQ(threshold=t, alpha=1e-5), r.theta, r.target) for t in THRESHOLDS],
        "stlsq normalized": [_coefficients(lambda t=t: ps.STLSQ(threshold=t, alpha=1e-6, normalize_columns=True), r.theta, scaled) for t in RELATIVE],
    }
    # The ridge matters where columns are nearly collinear, as q^2, q^4 and cos q over a short range: 1e-6 already bends the
    # elimination on records without noise.
    makers = {f"ssr {name} {a:g}": lambda c=c, a=a: ps.SSR(alpha=a, max_iter=len(r.names), criteria=c, normalize_columns=True)
              for name, c in (("residual", "model_residual"), ("value", "coefficient_value")) for a in (1e-6, 1e-9)}
    makers["frols"] = lambda: ps.FROLS(alpha=1e-9, max_iter=len(r.names), normalize_columns=True)
    for name, make in makers.items():
        opt = make()
        found = _coefficients(lambda opt=opt: opt, r.theta, scaled)
        proposals[name] = [np.asarray(h)[0] for h in opt.history_] if found is not None else []
    proposals["pooled"] = [v for vectors in proposals.values() for v in vectors]
    out = {}
    assert tuple(proposals) == PROPOSERS
    for name, vectors in proposals.items():
        supports = sorted({tuple(np.flatnonzero(np.abs(v) > 1e-14)) for v in vectors if v is not None} - {()})
        out[name] = [_least_squares(r, s) for s in supports]
    return out


def nested_fits(r: Regression, only: Optional[str] = None) -> Dict[str, List[Any]]:
    """Proposals from the whole library and from its polynomials alone, the default library of the tool.

    Over a short range cos q is close to 1 - q^2/2 + q^4/24, so a greedy optimizer that took it never proposes q^2 + q^4.
    """
    inside = [i for i, name in enumerate(r.names) if name in POLYNOMIAL]
    out = path_fits(r, only)
    for name, vectors in path_fits(Regression([r.names[i] for i in inside], r.theta[:, inside], r.target), only).items():
        known = {tuple(np.flatnonzero(v)) for v in out[name]}
        for v in vectors:
            full = np.zeros(len(r.names))
            full[inside] = v
            if tuple(np.flatnonzero(full)) not in known:
                out[name].append(full)
    return out


def _least_squares(r: Regression, support: Tuple[int, ...]) -> Any:
    out = np.zeros(len(r.names))
    x = r.theta[:, support]
    scale = np.linalg.norm(x, axis=0)
    out[list(support)] = np.linalg.lstsq(x / scale, r.target, rcond=None)[0] / scale
    return out


def _misfit(r: Regression, coefficients: Any) -> float:
    residual = r.target - r.theta @ coefficients
    return float((residual ** 2).sum() / ((r.target - r.target.mean()) ** 2).sum())


@lru_cache(maxsize=16)
def _weak_library(shape: Tuple[int, int], dx: float, dt: float, k: int, h: float, p: int) -> Any:
    """The library depends on the window only, so records of one window share its weights."""
    import pysindy as ps

    x, t = np.arange(shape[0]) * dx, np.arange(shape[1]) * dt
    np.random.seed(SEED)  # the tool draws the centres of its test functions from the global generator
    # implicit_terms adds the time derivatives as columns, so u_tt is in weak form too. Mixed derivatives are left out later.
    return ps.WeakPDELibrary(ps.PolynomialLibrary(degree=3, include_bias=False), derivative_order=3, implicit_terms=True,
                             spatiotemporal_grid=np.stack(np.meshgrid(x, t, indexing="ij"), -1), K=k, H_xt=[h * x[-1], h * t[-1]], p=p)


def field_regressions(rec: Dict[str, Any], weak: Tuple[int, float, int], field: Any = None) -> Dict[Tuple[str, str], Regression]:
    """{(library, leading term): regression} in the weak form of PySINDy."""
    f = field if field is not None else reconstruct_field(rec)
    u = np.array(f.values).T[:, :, None]  # space, time, component
    library = _weak_library(u.shape[:2], f.dx, f.dt, *weak)
    theta = np.asarray(library.fit(u).transform(u))
    columns = dict(zip(library.get_feature_names(["u"]), theta.T))
    out = {}
    for lead in LEADS:
        for name, terms in (("matched", MATCHED), ("products", tuple(n for n in FIELD_TERMS if n != "u_t"))):
            names = list(terms) + (["u_t"] if lead == "u_tt" else [])
            out[(name, lead)] = Regression(names, np.stack([columns[n] for n in names], 1), columns[lead])
    return out


def smoothed(values: Any, window: int) -> Any:
    """Savitzky-Golay filter of third order, the smoother of PySINDy's SmoothedFiniteDifference; window 1 changes nothing."""
    if window == 1:
        return values
    from scipy.signal import savgol_filter

    return savgol_filter(values, window, 3, axis=0)


def trajectory_regression(points: Any, form: str, general: bool = False) -> Regression:
    """dp/dt on functions of q (`general`: of q and p), or p^2/2 on the terms of V, centred so that E drops out."""
    import pysindy as ps

    t, z = points[:, 0], points[:, 1:]
    names = [n for n in FORCE if n not in SINGULAR or (z[:, 0] > 0.0).all() or (z[:, 0] < 0.0).all()]
    if form.startswith("energy"):
        z = smoothed(z, int(form[6:] or 1))
        theta = np.stack([-POTENTIAL[n](z[:, 0]) for n in names], 1)
        y = 0.5 * z[:, 1] ** 2
        return Regression(names, theta - theta.mean(0), y - y.mean())
    if general:
        waves = ps.CustomLibrary([lambda s: np.sin(s), lambda s: np.cos(s)], [lambda s: f"sin({s})", lambda s: f"cos({s})"])
        library: Any = ps.PolynomialLibrary(degree=3) + waves
    else:
        library = ps.CustomLibrary([FORCE[n][0] for n in names], [lambda s, n=n: n for n in names])
    if form.startswith(("weak", "resampled", "denoised")):
        weak_on_points = form.startswith("weak")
        if not weak_on_points:
            from scipy.interpolate import CubicSpline, make_smoothing_spline

            fine = np.linspace(t[0], t[-1], RESAMPLING * (len(t) - 1) + 1)
            spline = CubicSpline(t, z) if form.startswith("resampled") else make_smoothing_spline(t, z)
            t, z = fine, spline(fine)
        np.random.seed(SEED)
        width = float(form.lstrip("abcdefghijklmnopqrstuvwxyz")) * (t[-1] - t[0])
        weak = ps.WeakPDELibrary(library, spatiotemporal_grid=t, K=100 if weak_on_points else 300, H_xt=width, p=6)
        x = z if general else z[:, :1]
        theta = np.asarray(weak.fit(x).transform(x))
        target = np.asarray(weak.convert_u_dot_integral(z))[:, 1]
    else:
        if form.startswith("difference"):
            method = ps.FiniteDifference(order=int(form[10:]))
        else:
            method = ps.SmoothedFiniteDifference(smoother_kws={"window_length": int(form[6:]), "polyorder": 3})
        slope = np.asarray(method(z, t))
        if form.startswith("smooth"):
            z = np.asarray(method.smoothed_x_)
        x = z if general else z[:, :1]
        theta, target = np.asarray(library.fit(x).transform(x)), slope[:, 1]
    if general:
        renamed = {"1": "1", "x0": "q", "x0^2": "q^2", "x0^3": "q^3", "sin(x0)": "sin q", "cos(x0)": "cos q"}
        names = [renamed.get(n, n) for n in library.get_feature_names()]
    return Regression(names, theta, target)


def field_law(r: Regression, lead: str, coefficients: Any) -> Optional[Law]:
    kept = [i for i, c in enumerate(coefficients) if c != 0.0]
    if not kept:
        return None
    return Law(LEADS[lead], tuple(FIELD_TERMS[r.names[i]] for i in kept), tuple(float(coefficients[i]) for i in kept), _misfit(r, coefficients), len(kept))


def trajectory_law(r: Regression, form: str, coefficients: Any) -> Optional[Law]:
    """None if nothing was selected or if a selected term depends on p: such a force has no potential V(q)."""
    kept = [i for i, c in enumerate(coefficients) if c != 0.0]
    if not kept or any(r.names[i] not in FORCE for i in kept):
        return None
    factor = {i: 1.0 if form.startswith("energy") else FORCE[r.names[i]][2] for i in kept}
    return Law(None, tuple(FORCE[r.names[i]][1] for i in kept), tuple(float(coefficients[i]) * factor[i] for i in kept), _misfit(r, coefficients), len(kept))


@lru_cache(maxsize=4096)
def _slope(term: Expr) -> Callable[[Any], Any]:
    return compile_scalar(diff_expr(term, "q"))


def prediction_misfits(points: Any, law: Law) -> List[float]:
    """Per horizon, the unexplained fraction of the variance of q and p when the law predicts them from every measured point.

    Ranking the proposals of SINDy by the error of integrated trajectories is the procedure of Mangan, Kutz, Brunton and Proctor,
    "Model selection for dynamical systems via sparse regression and information criteria", Proc. R. Soc. A 473, 2017.
    """
    z = points[:, 1:]
    n, h = len(z), float(points[-1, 0] - points[0, 0]) / (len(z) - 1) / SUBSTEPS
    errors: List[Any] = []
    try:
        slopes = [_slope(term) for term in law.terms]
        with np.errstate(all="ignore"):

            def force(q: Any) -> Any:
                return -sum(c * f(q) for c, f in zip(law.coefficients, slopes))

            q, p = z[:, 0].copy(), z[:, 1].copy()
            for step in range(1, max(HORIZONS) + 1):
                for _ in range(SUBSTEPS):  # the classical Runge-Kutta step
                    a1 = force(q)
                    a2 = force(q + h / 2 * p)
                    a3 = force(q + h / 2 * p + h * h / 4 * a1)
                    a4 = force(q + h * p + h * h / 2 * a2)
                    q, p = q + h * p + h * h / 6 * (a1 + a2 + a3), p + h / 6 * (a1 + 2 * a2 + 2 * a3 + a4)
                errors.append((np.stack([q, p], 1)[: n - step] - z[step:]) ** 2)
    except (ValueError, OverflowError, ZeroDivisionError):
        return [UNPREDICTABLE] * len(HORIZONS)
    out = []
    for horizon in HORIZONS:
        misfit = float((np.concatenate(errors[:horizon]).mean(0) / z.var(0)).mean())
        out.append(min(misfit, UNPREDICTABLE) if math.isfinite(misfit) else UNPREDICTABLE)
    return out


def with_predictions(points: Any, paths: Dict[str, Tuple[int, List[Law]]]) -> Dict[str, Tuple[int, List[Law]]]:
    """Every pool again with the misfit of the prediction, from 2 x 64 numbers, in the place of that of the regression."""
    known: Dict[Law, List[float]] = {}
    out = dict(paths)
    for name, (_, laws) in paths.items():
        for law in laws:
            if law not in known:
                known[law] = prediction_misfits(points, law)
        for i, horizon in enumerate(HORIZONS):
            out[f"{name} | prediction {horizon}"] = (2 * len(points), [law._replace(misfit=known[law][i]) for law in laws])
    return out


def pysindy_answers(rec: Dict[str, Any], only: Optional[str] = None) -> Tuple[Dict[str, Optional[Law]], Dict[str, Tuple[int, List[Law]]]]:
    """({fixed setting: law}, {path setting: (rows of the regression, proposed laws)}); `only` leaves out what it does not need."""
    fixed: Dict[str, Optional[Law]] = {}
    paths: Dict[str, Tuple[int, List[Law]]] = {}
    wanted = None if only is None else only.split(" | ")[2]
    if record_kind(rec) == "field":
        field = reconstruct_field(rec)
        for weak in FIELD_WEAK:
            head = "K{} H{:g} p{}".format(*weak)
            if only is not None and not only.startswith(head + " | "):
                continue
            regressions = field_regressions(rec, weak, field)
            for library in ("matched", "products"):
                key = f"{head} | {library} | "
                if only is not None and not only.startswith(key):
                    continue
                first, second = (fixed_fits(regressions[(library, lead)], wanted) for lead in LEADS)
                for name in {**first, **second}:
                    laws = [field_law(regressions[(library, lead)], lead, fits[name]) if name in fits else None for lead, fits in zip(LEADS, (first, second))]
                    fixed[key + name] = _order_in_time(*laws)
                pools = [path_fits(regressions[(library, lead)], wanted) for lead in LEADS]
                for name in pools[0]:
                    found = [field_law(regressions[(library, lead)], lead, c) for lead, pool in zip(LEADS, pools) for c in pool[name]]
                    paths[key + name] = (weak[0], [law for law in found if law is not None])
        return fixed, paths
    points = np.asarray(rec["points"], dtype=float)
    for form in TRAJECTORY_FORMS:
        for library in ("q", "nested", "general"):
            key = f"{form} | {library} | "
            if (only is not None and not only.startswith(key)) or (library == "general" and form not in GENERAL_FORMS):
                continue
            r = trajectory_regression(points, form, library == "general")
            for name, c in fixed_fits(r, wanted).items() if library != "nested" else ():
                fixed[key + name] = trajectory_law(r, form, c)
            if library == "nested":
                pools = nested_fits(r, wanted)
            else:
                pools = path_fits(r, wanted)
            for name, pool in pools.items():
                laws = [trajectory_law(r, form, c) for c in pool]
                paths[key + name] = (len(r.target), [law for law in laws if law is not None])
    return fixed, with_predictions(points, paths)


def _order_in_time(first: Optional[Law], second: Optional[Law]) -> Optional[Law]:
    """The rule of `identification.sparse_regression`."""
    if first is None or second is None:
        return first or second
    return second if (second.misfit + UNEXPLAINED_FLOOR) * SPARSITY_FACTOR < first.misfit else first


# ---------------------------------------------------------------------------
# Operon: genetic programming
# ---------------------------------------------------------------------------

#: Primitive sets by kind of record. Each is one run; the Pareto fronts of the runs named in a setting are pooled.
OPERON_SETS = {
    "trajectory": {"polynomial": "add,sub,mul,square", "waves": "add,sub,mul,square,sin,cos", "quotients": "add,sub,mul,div,square,sin,cos",
                   "columns": "add,sub,mul,square"},
    "function": {"waves": "add,sub,mul,square,sin,cos", "no waves": "add,sub,mul,div,square,exp,log,sqrt,abs",
                 "all": "add,sub,mul,div,square,sin,cos,exp,log,sqrt,abs"},
}
OPERON_SETS["derivative"] = OPERON_SETS["function"]
#: Settings that pool the fronts of several runs. `library` leaves out the runs with a free frequency.
OPERON_POOLS = {
    "trajectory": {"pooled": tuple(OPERON_SETS["trajectory"]), "library": ("polynomial", "columns")},
    "function": {"pooled": tuple(OPERON_SETS["function"])},
}
OPERON_POOLS["derivative"] = OPERON_POOLS["function"]
#: Second part of settings that cannot write a term of the training tier (`polynomial`: cos q) or of the internal library
#: (`waves` and `general`: 1/q). They are part of pools and of the reported grid, but a setting that uses nothing else is not
#: eligible, whatever it recovers: a library has to contain the terms of both.
INCOMPLETE = {"trajectory": ("polynomial", "waves", "general"), "function": ("waves", "no waves"), "derivative": ("waves", "no waves")}
#: Input columns of the set `columns` beside q, as trees; the last one only if q keeps its sign.
OPERON_COLUMNS = {"cos q": Node("cos", 1.0, (Node("variable"),)), "sin q": Node("sin", 1.0, (Node("variable"),)),
                  "1/q": Node("div", 1.0, (Node("constant"), Node("variable")))}
#: (population, generations, maximal tree length, runs); the fronts of several runs, with seeds 1, 2, ..., are pooled
OPERON_BUDGETS = {"small": (300, 40, 20, 1), "medium": (500, 60, 30, 1), "large": (500, 200, 30, 1), "wide": (2000, 60, 30, 1), "restarts": (2000, 60, 30, 3)}
RESTARTED_SETS = ("all",)  # three runs of every set would take minutes per record
OPERON_RUNS = {"trajectory": ("small", "medium"), "function": ("medium", "large", "wide", "restarts"), "derivative": ("medium", "large", "wide")}
OPERON_FIXED = {"description length": "minimum_description_length", "BIC": "bayesian_information_criterion", "AIC": "akaike_information_criterion"}
_OPERON_NODES = {"+": "add", "-": "sub", "*": "mul", "/": "div"}


def operon_data(rec: Dict[str, Any]) -> Tuple[Any, Any, str]:
    """(x, y, name of the variable)"""
    points = np.asarray(rec["points"], dtype=float)
    if record_kind(rec) == "trajectory":
        return points[:, 1], 0.5 * points[:, 2] ** 2, "q"
    return points[:, 0], points[:, 1], "x"


def noise_estimate(rec: Dict[str, Any]) -> float:
    """Standard deviation of the target around a smooth curve, from the record alone, for Operon's description length."""
    x, y, _ = operon_data(rec)
    if record_kind(rec) == "trajectory":
        design = np.polynomial.chebyshev.chebvander(2.0 * (x - x.min()) / (x.max() - x.min()) - 1.0, 8)
        residual = y - design @ np.linalg.lstsq(design, y, rcond=None)[0]
        value = math.sqrt(float((residual ** 2).sum()) / (len(y) - 9))
    else:  # equally spaced: sixth differences remove a smooth curve
        value = math.sqrt(float((np.diff(y, 6) ** 2).mean()) / math.comb(12, 6))
    return max(value, 1e-5)


def tree_node(nodes: Sequence[Tuple[str, float, int, int]]) -> Node:
    """Operon's postfix list (name, value, arity, number of descendants) as nested nodes; the first argument is adjacent."""

    def build(i: int) -> Node:
        name, value, arity, _ = nodes[i]
        if name in OPERON_COLUMNS:
            return Node("mul", 1.0, (Node("constant", float(value)), OPERON_COLUMNS[name]))
        args, j = [], i - 1
        for _ in range(arity):
            args.append(build(j))
            j -= nodes[j][3] + 1
        node = Node(_OPERON_NODES.get(name, name), float(value), tuple(args))
        # Operon multiplies the result of a function by the value of its node.
        return node if arity == 0 or value == 1.0 else Node("mul", 1.0, (Node("constant", float(value)), node))

    return build(len(nodes) - 1)


def operon_front(rec: Dict[str, Any], primitives: str, budget: Tuple[int, ...], seed: int = 1) -> List[Dict[str, Any]]:
    """The Pareto front (fit, length) of one run with a primitive set of OPERON_SETS."""
    from pyoperon.sklearn import SymbolicRegressor

    x, y, _ = operon_data(rec)
    names, inputs = ["variable"], [x]
    if primitives == "columns":
        values = {"cos q": np.cos(x), "sin q": np.sin(x), **({"1/q": 1.0 / x} if (x > 0.0).all() or (x < 0.0).all() else {})}
        names, inputs = names + list(values), inputs + list(values.values())
    population, generations, length = budget[:3]
    model = SymbolicRegressor(
        allowed_symbols=OPERON_SETS[record_kind(rec)][primitives] + ",constant,variable", objectives=["r2", "length"], optimizer="lm", optimizer_iterations=5,
        population_size=population, generations=generations, max_evaluations=10 ** 9, max_length=length, max_depth=10, epsilon=1e-6,
        uncertainty=[noise_estimate(rec)], random_state=seed, n_threads=1)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        model.fit(np.stack(inputs, 1), y)
    column = dict(zip(model.variables_, names))
    out = []
    for m in model.pareto_front_:
        nodes = [(column[n.HashValue] if n.IsVariable else "square" if n.Type == n.Type.Square else n.Name,
                  float(n.Value), int(n.Arity), int(n.Length)) for n in m["tree"].Nodes]
        row = {"nodes": nodes, "misfit": float(m["mean_squared_error"] / y.var()), "text": m["model"]}
        row.update({short: float(m[long]) for short, long in OPERON_FIXED.items()})
        out.append(row)
    return out


def operon_law(rec: Dict[str, Any], model: Dict[str, Any]) -> Optional[Law]:
    """The translated model; None if it is constant or has no counterpart in the project's grammar."""
    kind = record_kind(rec)
    x, y, name = operon_data(rec)
    try:
        s = normal_form(tree_node(model["nodes"]), name)

        def values(e: Expr) -> List[float]:
            v = [evaluate_scalar(e, {name: float(t)}) for t in x]
            if not all(math.isfinite(a) for a in v):
                raise Untranslatable("not finite on the observed points")
            return v

        s = without_negligible(s, values, float(y.std()))
        terms = [f for f in sorted(s, key=repr) if f]
        if not terms or not math.isfinite(model["misfit"]):
            return None
        constants = count_constants(s)
        if kind == "trajectory":  # the tool fitted p^2/2 = E - V(q)
            return Law(None, tuple(factors_expr(f) for f in terms), tuple(-s[f] for f in terms), model["misfit"], constants)
        expr = sum_expr(s)
        return Law(None, (simplify(diff_expr(expr)) if kind == "derivative" else expr,), (1.0,), model["misfit"], constants)
    except (Untranslatable, ValueError, OverflowError, ZeroDivisionError, RecursionError):
        return None


def operon_answers(rec: Dict[str, Any], fronts: Dict[str, List[Dict[str, Any]]]) -> Tuple[Dict[str, Optional[Law]], Dict[str, Tuple[int, List[Law]]]]:
    """Like `pysindy_answers`, from the fronts {"budget | set": models} of `operon_front`."""
    fixed: Dict[str, Optional[Law]] = {}
    paths: Dict[str, Tuple[int, List[Law]]] = {}
    laws = {key: [operon_law(rec, m) for m in front] for key, front in fronts.items()}
    budgets = sorted({key.split(" | ")[0] for key in fronts})
    for budget in budgets:
        names = [key for key in fronts if key.startswith(budget + " | ")]
        for key in names:
            for rule in OPERON_FIXED:
                best = min(range(len(fronts[key])), key=lambda i: _finite(fronts[key][i][rule]))
                fixed[f"{key} | {rule}"] = laws[key][best]
            paths[f"{key} | front"] = (len(rec["points"]), [law for law in laws[key] if law is not None])
        for pool, members in OPERON_POOLS[record_kind(rec)].items():
            keys = [f"{budget} | {m}" for m in members]
            if all(k in fronts for k in keys):
                paths[f"{budget} | {pool} | front"] = (len(rec["points"]), [law for k in keys for law in laws[k] if law is not None])
    if record_kind(rec) == "trajectory":
        paths = with_predictions(np.asarray(rec["points"], dtype=float), paths)
    return fixed, paths


def _finite(v: float) -> float:
    return v if math.isfinite(v) else math.inf


def run_fronts(rec: Dict[str, Any], budgets: Sequence[str], sets: Optional[Sequence[str]] = None) -> Dict[str, List[Dict[str, Any]]]:
    sets = tuple(OPERON_SETS[record_kind(rec)]) if sets is None else sets
    done: Dict[Any, List[Dict[str, Any]]] = {}
    out: Dict[str, List[Dict[str, Any]]] = {}
    for b in budgets:
        for s in RESTARTED_SETS if b == "restarts" else sets:
            out[f"{b} | {s}"] = []
            for seed in range(1, OPERON_BUDGETS[b][3] + 1):
                key = (OPERON_BUDGETS[b][:3], s, seed)
                if key not in done:
                    done[key] = operon_front(rec, s, OPERON_BUDGETS[b], seed)
                out[f"{b} | {s}"] += done[key]
    return out


# ---------------------------------------------------------------------------
# Choosing a law and a setting
# ---------------------------------------------------------------------------


def choose_law(rows: int, laws: Sequence[Law], kappa: float) -> Optional[Law]:
    """Smallest J; ties go to fewer constants, then to the order of the tool."""
    return min(laws, key=lambda law: (criterion(law.misfit, law.constants, rows, kappa), law.constants), default=None)


def encode(law: Optional[Law], rec: Dict[str, Any], tok: CartesianMathTokenizer) -> List[int]:
    if law is None:
        return []
    try:
        return encode_expression(law.expression(record_kind(rec)), rec["task"], tok)
    except ValueError:  # a constant outside the tokenizer's range, or a power outside its grammar
        return []


class Judge:
    """`recovered` of the answers to one record, computed once per answer that can differ.

    For functions and derivatives it is `recovered_up_to_phase`, the main mark there.
    """

    def __init__(self, rec: Dict[str, Any], tok: CartesianMathTokenizer) -> None:
        self.rec, self.tok, self.kind = rec, tok, record_kind(rec)
        self.field = reconstruct_field(rec) if self.kind == "field" else None
        self.gold = ""
        self.gold = self._skeleton(rec["token_ids"])
        self.structures: Dict[str, int] = {}
        self.recovered: List[bool] = []
        self.known: Dict[Any, int] = {}

    def _skeleton(self, ids: Sequence[int]) -> str:
        expr = parse_prefix_ids(ids, self.tok)
        found = canonical_form(expr, is_equation_record(self.rec), up_to_constant=self.kind == "trajectory").skeleton
        if self.gold and found != self.gold and self.kind in ("function", "derivative") and same_up_to_phase(expr.to_infix(), self.rec["expression_infix"]):
            return self.gold
        return found

    def __call__(self, law: Optional[Law]) -> int:
        """Index of the structure in `structures`."""
        written = None if law is None else law[:3]
        if written not in self.known:
            self.known[written] = self._index(law)
        return self.known[written]

    def _index(self, law: Optional[Law]) -> int:
        ids = encode(law, self.rec, self.tok)
        skeleton = self._skeleton(ids) if ids else ""
        # The refit of a field depends on the structure only. That of a potential keeps the frequency in cos(w q), and that of a
        # function starts from the constants of the tool, so equal structures may end differently there.
        key = skeleton if self.kind == "field" or skeleton != self.gold else f"{skeleton} {ids}"
        if key not in self.structures:
            self.structures[key] = len(self.recovered)
            self.recovered.append(skeleton == self.gold and self._recovers(ids))
        return self.structures[key]

    def _recovers(self, ids: Sequence[int]) -> bool:
        row = score_answer(self.rec, ids, self.tok, self.field)
        return bool(row.get("recovered_up_to_phase", row["recovered"]))


def marks(rec: Dict[str, Any], fixed: Dict[str, Optional[Law]], paths: Dict[str, Tuple[int, List[Law]]], tok: CartesianMathTokenizer) -> Dict[str, Any]:
    """The answers of all settings to one record, as indices into its structures."""
    judge = Judge(rec, tok)
    out = {
        "id": rec["id"], "sample_type": rec["sample_type"], "kind": judge.kind, "noise_level": rec.get("noise_level"),
        "fixed": {k: judge(law) for k, law in fixed.items()},
        "paths": {k: [rows, [[float(f"{law.misfit:.6g}"), law.constants, judge(law)] for law in laws]] for k, (rows, laws) in paths.items()},
    }
    return {**out, "gold": judge.gold, "structures": list(judge.structures), "recovered": judge.recovered}


def pick(row: Dict[str, Any], setting: str, kappa: Optional[float]) -> Optional[int]:
    """Index of the structure a setting answers with; None without an answer."""
    if kappa is None:
        return row["fixed"].get(setting)
    rows, laws = row["paths"].get(setting, (1, []))
    best = min(laws, key=lambda m: (criterion(m[0], m[1], rows, kappa), m[1]), default=None)
    return None if best is None else best[2]


def tune(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Recoveries of every setting on the records of one kind, and the best one.

    A setting whose library lacks a term of the training tier or of the internal library is counted but not chosen (INCOMPLETE).
    Ties go to a fixed setting before a path, then to the smaller search budget and to kappa nearest to 1, as in
    `reranking.select_rule`, then to the first in alphabetical order.
    """
    cells = []
    for name in sorted({k for r in rows for k in r["fixed"]}):
        cells.append((name, None))
    for name in sorted({k for r in rows for k in r["paths"]}):
        cells += [(name, kappa) for kappa in KAPPAS]
    grid = []
    for name, kappa in cells:
        answers = [(r, pick(r, name, kappa)) for r in rows]
        grid.append({"setting": name, "kappa": kappa, "recovered": sum(i is not None and r["recovered"][i] for r, i in answers)})
    budgets = list(OPERON_BUDGETS)

    def order(g: Dict[str, Any]) -> Tuple[Any, ...]:
        head = g["setting"].split(" | ")[0]
        budget = budgets.index(head) if head in budgets else 0
        return (-g["recovered"], g["kappa"] is not None, budget, abs((g["kappa"] or 1.0) - 1.0), g["setting"])

    grid.sort(key=order)
    incomplete = INCOMPLETE.get(rows[0]["kind"], ()) if rows else ()
    eligible = [g for g in grid if g["setting"].split(" | ")[1:2] not in [[name] for name in incomplete]]
    best_fixed = next((g for g in eligible if g["kappa"] is None), None)
    energy = next((g for g in eligible if g["setting"].startswith("energy")), None)
    return {"records": len(rows), "chosen": eligible[0], "best_fixed": best_fixed, "energy": energy, "grid": grid}


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------

_WORK: Tuple[Any, ...] = ()


def read_rows(path: Path) -> List[Dict[str, Any]]:
    """Rows of a JSON-lines file; an unfinished last line, left by an interrupted run, is dropped."""
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").split("\n")
    return [json.loads(line) for line in lines[:-1] if line]


def resume(worker: Callable[[Dict[str, Any]], Dict[str, Any]], records: Sequence[Dict[str, Any]], out: Path, workers: int, state: Tuple[Any, ...]) -> int:
    """Append one row per record that `out` does not have yet, in the order of the records."""
    global _WORK
    _WORK = state
    rows = read_rows(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    known = {(r.get("group"), r["id"]) for r in rows}
    todo = [r for r in records if (r.get("group"), r["id"]) not in known]
    with multiprocessing.get_context("fork").Pool(workers) as pool, out.open("a", encoding="utf-8") as f:
        for i, row in enumerate(pool.imap(worker, todo, chunksize=1)):
            f.write(json.dumps(row) + "\n")
            f.flush()
            if (i + 1) % 50 == 0:
                print(f"[External] {i + 1}/{len(todo)}", flush=True)
    return len(todo)


def _run_pysindy(rec: Dict[str, Any]) -> Dict[str, Any]:
    import sklearn

    with sklearn.config_context(assume_finite=True, skip_parameter_validation=True):  # saves time and changes no number
        return marks(rec, *pysindy_answers(rec), _WORK[0])


def _run_operon(rec: Dict[str, Any]) -> Dict[str, Any]:
    return {"id": rec["id"], "fronts": run_fronts(rec, OPERON_RUNS[record_kind(rec)])}


def _judge_fronts(job: Tuple[Dict[str, Any], Dict[str, Any]]) -> Dict[str, Any]:
    rec, fronts = job
    return marks(rec, *operon_answers(rec, fronts), CartesianMathTokenizer())


# ---------------------------------------------------------------------------
# Records, protocol and scoring
# ---------------------------------------------------------------------------

CODE = ("external_baselines.py", "external_laws.py")
METHODS = {
    "pysindy": ("pysindy", "chosen"), "pysindy_own_rule": ("pysindy", "own_rule"),
    "pysindy_energy": ("pysindy", "energy"),
    "operon": ("operon", "chosen"), "operon_own_rule": ("operon", "own_rule"),
}


#: Test records per tier and type by kind, None for all; the first ones in the order of the target hash.
SAMPLE_PER_TYPE: Dict[str, Optional[int]] = {"field": None, "trajectory": None, "function": 100, "derivative": 100}

#: Written before a tool was run on a test record. `tune` copies it into the protocol together with the chosen settings.
PLAN: Dict[str, Any] = {
    "status": "exploratory: the test records had been scored for the registered run implicate_v3 before this comparison was planned; "
              "no registered gate or verdict changes",
    "tools": {"pysindy": {"version": VERSIONS["pysindy"], "licence": "MIT"}, "pyoperon": {"version": VERSIONS["pyoperon"], "licence": "MIT"}},
    "not_compared": {
        "PySR": "its Julia packages could not be downloaded, so it was not run",
        "PySINDy MIOSR": "needs the solver Gurobi",
        "Operon on fields": "it regresses values on columns and has no weak form",
        "implicit curves": "F(x, y) = 0 has the trivial answer F = 0 for both tools",
        "PySINDy on functions and derivatives": "its answer is linear in a fixed library; the frequencies and widths of these functions are free",
    },
    "input": "points and raster of the record; fields as rebuilt by identification.reconstruct_field; no label, system or noise level",
    "methods": {
        "pysindy": "setting of the grid with the most recoveries on the validation records, one per kind of record",
        "pysindy_own_rule": "the same among settings that use the selection rule of the tool only (`fixed`)",
        "pysindy_energy": "the same among settings that fit p^2/2 = E - V(q), the relation that the internal methods and Operon use; trajectories only",
        "operon": "as pysindy", "operon_own_rule": "as pysindy_own_rule: description length, BIC or AIC of Operon on one Pareto front, or on those of three runs",
    },
    "knowledge": {
        "pysindy, fields": "the terms u, u^2, u^3, u_x, u_xx, u_xxx, u u_x (matched) or also all products of the powers with the derivatives (products); "
                           "u_t for equations of second order in time; no constant term",
        "pysindy, trajectories": "kinetic energy p^2/2; force depends on q only (not in `general`); potential terms q, q^2, q^3, q^4, cos q, sin q, 1/q, 1/q^2 "
                                 "with unit frequency, the last two only if q keeps its sign",
        "both, trajectories": "settings `prediction` rank the laws by integrating q' = p, p' = -V'(q) from the measured points and so use the times "
                              "of the points; the registered internal methods do not, list_trajectory, list_trajectory_prior and "
                              "terms_trajectory_prior do",
        "operon, trajectories": "p^2/2 = E - V(q); operators + - * / square sin cos; the runs `columns` get cos q, sin q and, "
                                "if q keeps its sign, 1/q as inputs",
        "operon, functions": "operators + - * / square sin cos exp log sqrt abs; derivative records: the function is fitted and differentiated",
        "not given to a tool": "which structures, terms, shares or constants occur in training, which the network and the training lists know",
        "internal, for comparison": "sparse_regression and sparse_regression_ic have the terms of `matched` and of the potential list and at most 3 "
                                    "(fields) or 2 (potentials) terms; the tools have no such limit",
    },
    "notation": "a cos(b x + c) is a sine with another phase; the translation writes the sine, the corpus either, so about half of the derivative "
                "records of the family trig_diff cannot count as recovered for Operon. recovered_up_to_phase takes the two as one structure. It is "
                "computed for every method alike, for the network from its stored rows, and is the main mark for functions and derivatives; "
                "recovered is reported beside it",
    "translation": "external_laws.py: identities, phases within 1e-3 of a multiple of pi/2, and terms below 1e-4 standard deviations of the target left out; "
                   "then the common encoding and refit of scoring.py, except that a function or derivative of more than 120 tokens, longer than "
                   "any target, is scored without a refit. raw, coefficient_error_raw and r2_raw keep the constants of the tool",
    "primary_comparison": {"method": "pysindy", "against": "model_selected", "tier": "test_unseen_constants", "records": "physics", "mark": "recovered"},
    "marks_of_the_secondary_comparisons": "recovered; for functions and derivatives recovered_up_to_phase first",
    "secondary_comparisons": {
        "test_unseen_constants": {"pysindy, physics": ["sparse_regression_ic", "training_structures_ic"],
                                  "pysindy, trajectories": ["model_selected", "list_trajectory", "list_trajectory_prior"],
                                  "operon, trajectories": ["model_selected", "sparse_regression_ic", "training_structures_ic",
                                                           "list_trajectory", "list_trajectory_prior", "pysindy"],
                                  "operon, functions and derivatives": ["model_selected"]},
        "test_unseen_skeleton": {"pysindy, physics": ["model_recombined", "sparse_regression_ic", "training_terms_ic"],
                                 "pysindy, trajectories": ["model_recombined", "terms_trajectory_prior"],
                                 "operon, trajectories": ["model_recombined", "sparse_regression_ic", "terms_trajectory_prior", "pysindy"],
                                 "operon, functions and derivatives": ["model_selected"]},
        "test_unseen_family": {"pysindy, physics": ["sparse_regression_ic", "model_recombined"], "pysindy_energy, trajectories": ["sparse_regression_ic", "pysindy"],
                               "operon, trajectories": ["sparse_regression_ic", "pysindy"],
                               "operon, derivatives": ["model_selected"]},
    },
    "known_before_the_test": "on 20 synthetic Kepler records without noise, made for the adapter and not part of a tier, the setting first chosen "
                             "for PySINDy on trajectories (resampled0.012 | q | frols, since replaced on validation records) found 6 laws, the "
                             "energy relation with pooled proposals 20. pysindy_energy was added for this reason, as a secondary method; the family "
                             "is withheld and did not enter the choice. On 1 % noise some settings were also tried on such records of "
                             "kepler_radial and pendulum_spring while the ridge of the elimination was corrected; the choice was left to the "
                             "validation records",
    "review": {
        "what": "a second look at the settings by validation records alone, before a test tier was scored. First protocol: commit 4373e38",
        "changed": {
            "own rule of PySINDy": "SSR with its L0 penalty, thresholds on normalized columns and above 0.5 were missing from the grid: "
                                   "fields 473 before, trajectories 103 before",
            "ranking by prediction": "for the trajectories of both tools: Operon 211 before; the integration was used by the post hoc internal lists only",
            "nested": "proposals from the polynomials alone, as Operon's run `polynomial` gives: PySINDy on trajectories 210 before",
            "recovered_up_to_phase": "11 of 60 validation derivatives were misses of Operon by notation only",
            "sqrt(exp(u)) = exp(u/2)": "was missing from the translation; one validation function",
            "restarts and larger populations of Operon": "for functions: 50 of 60 before; for the own rule on derivatives 43 of 60 before, phases accepted",
        },
        "tried_without_gain": {
            "best subset of every size": "the optimum that MIOSR looks for, by enumeration: 533 of 540 fields; on trajectories not above the pooled proposals",
            "integration from the first point only": "at most 203 of 300 trajectories with proposals from the whole library, against 215 from every point",
            "Operon with 200 generations or three seeds on trajectories": "on the first 150 validation records, by type in turn: 118 with 300 x 40, "
                                                                          "117 with 500 x 60, 118 with 500 x 200, 118 with three runs of 500 x 60",
            "Operon with the budget of its defaults": "population 1000, 1000 generations, 10^6 evaluations, length 50, all operators: 47 of the 58 "
                                                      "validation functions tried, against 53 with population 2000 and 60 generations",
        },
    },
    "sample": "all fields and trajectories; of functions and derivatives the first 100 per tier and type in the order of the target hash, fixed here, "
              "because genetic programming on all 1,000 would take more than the 90 minutes set as the limit",
    "statistics": "counts with 95 % Wilson intervals, by tier, system and noise level; exact two-sided McNemar test on the discordant pairs of common "
                  "records, not adjusted for the number of comparisons; marks recovered, recovered_up_to_phase, "
                  "law_agrees (r2_refined >= 0.999), the same with the constants of the tool, exact; every answer that is missing or cannot be translated is a failure",
    "tuning": "validation records of reranking.tune, 60 per type; most recoveries (functions and derivatives: up to the phase) "
              "among the settings whose library has every term of the "
              "training tier and of the internal library (not eligible, but in the grid: the runs `polynomial` and `waves` of Operon alone, "
              "`no waves` for functions, and the library `general` of PySINDy); ties: own rule of the tool before J, then the smaller search "
              "budget, then kappa nearest to 1, then the alphabet. A test tier is scored once, after this file is committed",
}


def sha256_text(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ids_digest(records: Sequence[Dict[str, Any]]) -> str:
    return hashlib.sha256("\n".join(f"{r.get('group', 'val')} {r['id']}" for r in records).encode()).hexdigest()


def _scan_validation(job: Tuple[Path, Dict[str, Any]]) -> List[Tuple[int, Dict[str, Any]]]:
    import gzip

    from cartesian_ai.splits import VAL, SplitConfig, place_record

    path, config = job
    cfg, tok, out = SplitConfig.from_dict(config), CartesianMathTokenizer(), []
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            rec = json.loads(line)
            place = place_record(rec, cfg, tok)
            if place.tier == VAL:
                out.append((place.target_hash, rec))
    return out


def validation_records(vault_root: str, split: Dict[str, Any], per_type: int, workers: int) -> List[Dict[str, Any]]:
    """The records of `reranking.tune`: per type the smallest target hashes of the validation tier."""
    from cartesian_ai.evaluate import RecordPool

    pool = RecordPool(per_type)
    root = Path(vault_root) / "datasets"
    shards = [root / d / s["filename"] for d in split["dataset_ids"] for s in json.loads((root / d / "manifest.json").read_text(encoding="utf-8"))["shards"]]
    with multiprocessing.get_context("fork").Pool(workers) as workers_pool:
        for part in workers_pool.imap(_scan_validation, [(s, split["config"]) for s in shards]):
            for target, rec in part:
                pool.add(rec["sample_type"], target, rec, unique=True)
    return [r for st in sorted(pool.items) for r in pool.records(st)]


def _internal(rec: Dict[str, Any]) -> Dict[str, Any]:
    """The two internal methods that need neither the network nor the training part."""
    from cartesian_ai.evaluate import sparse_regression_ids
    from cartesian_ai.reranking import sparse_regression_ic

    tok, rules = _WORK
    field = reconstruct_field(rec) if record_kind(rec) == "field" else None
    answers = {"sparse_regression": sparse_regression_ids(rec, tok, field), "sparse_regression_ic": sparse_regression_ic(rec, tok, rules, field)}
    return {"id": rec["id"], **{k: bool(score_prediction(rec, v or [], tok, field)["recovered"]) for k, v in answers.items()}}


def internal_counts(records: Sequence[Dict[str, Any]], selection: Dict[str, Any], marks_of: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, int]]:
    """Validation recoveries by type of the internal methods. Stops unless sparse_regression_ic scores what the run recorded."""
    out = {m: {st: c["recovered"]["count"] for st, c in r["by_sample_type"].items()} for m, r in selection["results"].items()}
    sizes = {st: c["recovered"]["n"] for st, c in selection["results"]["model_selected"]["by_sample_type"].items()}
    mine: Dict[str, int] = {}
    for r in records:
        mine[r["sample_type"]] = mine.get(r["sample_type"], 0) + 1
    by_id = {r["id"]: r["sample_type"] for r in records}
    out = {m: {st: n for st, n in c.items() if st != "implicit_2d"} for m, c in out.items()}  # curves are not compared
    counts: Dict[str, Dict[str, int]] = {}
    for row in marks_of:
        for m in ("sparse_regression", "sparse_regression_ic"):
            cell = counts.setdefault(m, {})
            cell[by_id[row["id"]]] = cell.get(by_id[row["id"]], 0) + row[m]
    if mine != sizes or counts["sparse_regression_ic"] != out["sparse_regression_ic"]:
        raise RuntimeError(f"these are not the validation records of the run: {counts['sparse_regression_ic']} instead of {out['sparse_regression_ic']}")
    return {**out, "sparse_regression": counts["sparse_regression"]}


def _tables(rows: Sequence[Dict[str, Any]], choice: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for part in ("sample_type", "noise_level"):
        cells: Dict[str, List[int]] = {}
        for r in rows:
            if r[part] is None:
                continue
            i = pick(r, choice["setting"], choice["kappa"])
            cell = cells.setdefault(str(r[part]), [0, 0])
            cell[0] += i is not None and r["recovered"][i]
            cell[1] += 1
        if cells:
            out["by_" + part] = {k: {"recovered": int(v[0]), "n": v[1]} for k, v in sorted(cells.items())}
    return out


def build_tuning(rows: Dict[str, Sequence[Dict[str, Any]]]) -> Dict[str, Any]:
    """{tool: {kind: chosen setting, best setting with the tool's own rule, counts, grid}}

    The grid keeps for every setting its best kappa; `kappas` has all of them for the chosen setting.
    """
    out: Dict[str, Any] = {}
    for tool, kinds in KINDS.items():
        for kind in kinds:
            mine = [r for r in rows.get(tool, ()) if r["kind"] == kind]
            if not mine:
                continue
            t = tune(mine)
            best: Dict[str, Dict[str, Any]] = {}
            for g in t["grid"]:
                best.setdefault(g["setting"], g)
            out.setdefault(tool, {})[kind] = {
                "records": t["records"], "right_structure_in_some_answer": sum(any(r["recovered"]) for r in mine),
                "chosen": {**t["chosen"], **_tables(mine, t["chosen"])},
                "own_rule": {**t["best_fixed"], **_tables(mine, t["best_fixed"])},
                **({"energy": {**t["energy"], **_tables(mine, t["energy"])}} if t["energy"] else {}),
                "kappas": {f"{g['kappa']:g}": g["recovered"] for g in t["grid"] if g["setting"] == t["chosen"]["setting"] and g["kappa"] is not None},
                "grid": [[g["setting"], g["kappa"], g["recovered"]] for g in best.values()],
            }
    return out


def load_protocol(path: Path) -> Dict[str, Any]:
    """The protocol; stops if the code is not the code it was written with."""
    protocol = json.loads(path.read_text(encoding="utf-8"))
    here = Path(__file__).resolve().parent
    changed = [name for name in CODE if sha256_text(here / name) != protocol["code_sha256"][name]]
    if changed:
        raise RuntimeError(f"{changed} changed after the protocol was written")
    return protocol


def answer(rec: Dict[str, Any], tool: str, setting: str, kappa: Optional[float], known: Optional[Dict[str, Any]] = None) -> Optional[Law]:
    """The law of one tool with one setting. `known` keeps the work for other settings on the same record."""
    known = {} if known is None else known
    head = " | ".join(setting.split(" | ")[:3 if tool == "pysindy" else 2])
    if f"{tool} {head}" not in known:
        if tool == "pysindy":
            known[f"{tool} {head}"] = pysindy_answers(rec, setting)
        else:
            budget, name = setting.split(" | ")[:2]
            fronts = known.setdefault("fronts", {})
            wanted = OPERON_POOLS[record_kind(rec)].get(name, (name,))
            fronts.update(run_fronts(rec, [budget], [n for n in wanted if f"{budget} | {n}" not in fronts]))
            known[f"{tool} {head}"] = operon_answers(rec, {f"{budget} | {n}": fronts[f"{budget} | {n}"] for n in wanted})
    fixed, paths = known[f"{tool} {head}"]
    if kappa is None:
        return fixed.get(setting)
    rows, laws = paths.get(setting, (1, []))
    return choose_law(rows, laws, kappa)


def score_answer(rec: Dict[str, Any], ids: Sequence[int], tok: CartesianMathTokenizer, field: Any = None) -> Dict[str, Any]:
    """`scoring.score_prediction`, except for functions and derivatives longer than any target can be (MAX_TOKEN_LEN).

    Expanding an overfitted model can give hundreds of constants, whose nonlinear refit would not end in useful time. Such an
    answer cannot be the true structure. It is scored with the constants of the tool, so it can still agree with the law.
    """
    if record_kind(rec) not in ("function", "derivative"):
        return {**score_prediction(rec, ids, tok, field), "refitted": bool(ids)}
    if len(ids) <= MAX_TOKEN_LEN:
        row = score_prediction(rec, ids, tok)
        return {**row, "refitted": bool(ids), "recovered_up_to_phase": recovered_up_to_phase({**row, "truth": rec["expression_infix"]})}
    valid = verify_grammar_sequence(list(ids), tok)
    pred = parse_prefix_ids(ids, tok) if valid else None
    r2 = law_r2(rec, pred, parse_prefix_ids(rec["token_ids"], tok)) if pred is not None else -math.inf
    return {**score_prediction(rec, [], tok), "valid": valid, "r2_raw": r2, "r2_refined": r2, "refitted": False, "recovered_up_to_phase": False}


def recovered_up_to_phase(row: Dict[str, Any]) -> bool:
    """`recovered` of a function or derivative with a cos(b x + c) and a sin(b x + c) taken as one structure.

    Reads a row as stored, so it applies to the answers of the network in heldout_rows.jsonl as well.
    """
    if row["recovered"] or not row["valid"]:
        return bool(row["recovered"])
    r2 = row["r2_refined"]
    return isinstance(r2, float) and r2 >= R2_THRESHOLD and same_up_to_phase(row["predicted"], row["truth"])


def _score(rec: Dict[str, Any]) -> Dict[str, Any]:
    from cartesian_ai.evaluate import _json_number

    protocol, tok, group = _WORK
    kind = record_kind(rec)
    field = reconstruct_field(rec) if kind == "field" else None
    rows: List[Dict[str, Any]] = []
    known: Dict[str, Any] = {}
    for method, (tool, which) in METHODS.items():
        if kind not in KINDS[tool]:
            continue
        choice = protocol["settings"][tool][kind].get(which)
        if choice is None:
            continue
        law = answer(rec, tool, choice["setting"], choice["kappa"], known)
        row = score_answer(rec, encode(law, rec, tok), tok, field)
        row.update(id=rec["id"], sample_type=rec["sample_type"], noise_level=rec.get("noise_level"), truth=rec["expression_infix"],
                   raw=None if law is None else law.expression(kind).to_infix(), misfit=None if law is None else law.misfit)
        rows.append({"group": rec.get("group", group), "method": method, **{k: _json_number(v) if isinstance(v, float) else v for k, v in row.items()}})
    return {"group": rec.get("group", group), "id": rec["id"], "rows": rows}


def sampled(groups: Dict[str, List[Dict[str, Any]]], per_type: Optional[int]) -> List[Dict[str, Any]]:
    """The first records of every tier and type in the order of the target hash; all if per_type is None."""
    out = []
    for group, records in groups.items():
        seen: Dict[str, int] = {}
        for r in records:
            seen[r["sample_type"]] = seen.get(r["sample_type"], 0) + 1
            if per_type is None or seen[r["sample_type"]] <= per_type:
                out.append({**r, "group": group})
    return out


def test_records(args: argparse.Namespace, protocol: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The test records of the run in the kinds that a tool answers; stops unless they are the scored ones."""
    from cartesian_ai import evaluate as ev
    from cartesian_ai.trajectory_list import read_corpus

    corpus = read_corpus(args.vault_root, json.loads(args.split.read_text(encoding="utf-8"))["split"], args.workers)
    groups, _, _ = ev.select_hash_split(corpus.dirs, corpus.split, 200, 1, CartesianMathTokenizer())
    stored = {(r["group"], r["id"]) for r in read_rows(args.rows)}
    if {(g, r["id"]) for g, rs in groups.items() for r in rs} != stored:
        raise RuntimeError(f"these are not the records of {args.rows}")
    wanted = {kind for kinds in KINDS.values() for kind in kinds}
    out = []
    for kind in sorted(wanted):
        part = {g: [r for r in rs if record_kind(r) == kind] for g, rs in groups.items()}
        out += sampled(part, protocol["sample_per_type"][kind])
    return out


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="PySINDy and Operon on the records of the run implicate_v3 (exploratory).")
    p.add_argument("command", choices=("validation", "run", "tune", "score"))
    p.add_argument("--vault-root", default=None, help="Holds the regenerated datasets.")
    p.add_argument("--split", type=Path, help="heldout_eval.json of the run: corpus and split.")
    p.add_argument("--selection", type=Path, help="selection.json of the run: rules and validation scores of the internal methods.")
    p.add_argument("--records", type=Path, help="Validation records written by `validation`. With `score`: score these instead of the test tiers.")
    p.add_argument("--tool", choices=tuple(KINDS))
    p.add_argument("--kinds", nargs="+", default=None)
    p.add_argument("--pysindy", type=Path, help="Rows of `run --tool pysindy`.")
    p.add_argument("--operon", type=Path, help="Rows of `run --tool operon`.")
    p.add_argument("--protocol", type=Path)
    p.add_argument("--rows", type=Path, help="heldout_rows.jsonl of the run, to check the records.")
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    if np is None:
        raise RuntimeError("external_baselines.py needs NumPy")
    tok = CartesianMathTokenizer()

    if args.command == "validation":
        split = json.loads(args.split.read_text(encoding="utf-8"))["split"]
        records = validation_records(args.vault_root, split, 60, args.workers)
        args.out.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
        print(f"[External] {len(records)} validation records")
        return 0
    if args.command == "run":
        require({"pysindy": "pysindy", "operon": "pyoperon"}[args.tool])
        kinds = args.kinds or KINDS[args.tool]
        records = [r for r in read_rows(args.records) if record_kind(r) in kinds]
        worker = _run_pysindy if args.tool == "pysindy" else _run_operon
        resume(worker, records, args.out, args.workers, (tok,))
        return 0
    if args.command == "tune":
        from cartesian_ai.reranking import load_rules

        global _WORK
        records = read_rows(args.records)
        by_id = {r["id"]: r for r in records}
        physics = [r for r in records if record_kind(r) in ("field", "trajectory")]
        rows: Dict[str, List[Dict[str, Any]]] = {"pysindy": read_rows(args.pysindy)}
        _WORK = (tok, load_rules(args.selection))
        with multiprocessing.get_context("fork").Pool(args.workers) as pool:
            internal = pool.map(_internal, physics, chunksize=8)
            rows["operon"] = pool.map(_judge_fronts, [(by_id[r["id"]], r["fronts"]) for r in read_rows(args.operon)], chunksize=4)
        settings = build_tuning(rows)
        for tool, kinds in settings.items():
            for kind, cell in kinds.items():
                expected = sum(record_kind(r) == kind for r in records)
                if cell["records"] != expected:
                    raise RuntimeError(f"{tool} has rows for {cell['records']} of {expected} {kind} records")
        report = {
            **PLAN, "sample_per_type": SAMPLE_PER_TYPE, "validation_records": len(records), "validation_ids_sha256": ids_digest(records), "settings": settings,
            "internal_recovered_by_type": internal_counts(records, json.loads(args.selection.read_text(encoding="utf-8")), internal),
            "code_sha256": {name: sha256_text(Path(__file__).resolve().parent / name) for name in CODE},
        }
        text = re.sub(r"\[[^][{}]*\]", lambda m: " ".join(m[0].split()), json.dumps(report, indent=1))  # lists of values on one line
        assert json.loads(text) == report
        args.out.write_text(text + "\n", encoding="utf-8")
        for tool, kinds in settings.items():
            for kind, cell in kinds.items():
                print(f"  {tool:8} {kind:11} {cell['chosen']['recovered']}/{cell['records']}  {cell['chosen']['setting']}  kappa {cell['chosen']['kappa']}")
        return 0

    protocol = load_protocol(args.protocol)
    for name in VERSIONS:
        require(name)
    if args.records is not None:
        records, group = [r for r in read_rows(args.records) if any(record_kind(r) in k for k in KINDS.values())], "val"
    else:
        records, group = test_records(args, protocol), ""
    done = resume(_score, records, args.out, args.workers, (protocol, tok, group))
    print(f"[External] {done} records scored")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
