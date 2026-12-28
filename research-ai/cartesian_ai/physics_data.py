"""Physics corpus v1: PDE fields and Hamiltonian trajectories with identifiable coefficients.

`pde_data.py` (generator 0.2) scaled the simulated time with the coefficient, t_max = 0.65/D for the
heat equation and 1.6/c for the wave equation, and gave the model no time axis. The field depends
only on D*t or c*t, so records with different labels had byte-identical inputs. This module replaces
it for new training runs:

  * the space-time window is a constant of the system, never a function of the coefficients;
  * points are (x, t, u) sampled over space-time for fields and (t, q, p) for trajectories, in
    physical units (`num_numeric_dims: 3` in the model config). The first and last field points are
    the window corners, so the window itself is part of the input;
  * PDE targets are full equations, `diff_t(y) - rhs` or `diff_t(diff_t(y)) - rhs`, so the target
    distinguishes u_t = c u_xx from u_tt = c u_xx;
  * optional Gaussian observation noise, relative to the standard deviation of each observed channel,
    is added before both the raster and the points are formed;
  * every record is checked with the estimator in `identification.py`, which sees only the network
    input: on the noise-free input it must return the coefficients in the label.

Systems (family: systems):
  diffusion_1d:           heat, heat_decay, advection_diffusion       exact Fourier solutions
  wave_1d:                wave, klein_gordon, damped_wave             exact Fourier solutions
  burgers_1d:             burgers                                     exact Cole-Hopf solutions
  kdv_1d:                 kdv                                         exact two-soliton solutions
  reaction_diffusion_1d:  fisher_kpp, allen_cahn                      6th-order differences + RK4
  polynomial_oscillator:  harmonic, duffing, double_well              Yoshida-4
  pendulum:               pendulum, pendulum_spring                   Yoshida-4
  kepler_radial:          kepler_radial                               Yoshida-4

Composite laws (`--systems composite_field,composite_potential`, not part of the default corpus):

  composite_1d:           u_t = D u_xx + 0 to 2 terms, u_tt = c2 u_xx + 0 to 2 terms   6th-order differences + RK4
  composite_potential:    1 to 3 terms of q, q^2, q^3, q^4, 1 - cos q                  Yoshida-4

The named systems give the network fewer than a dozen distinct physical structures, which it learns to
tell apart as classes. Composite records draw the set of terms at random. Their structures pass through
the same hash split as every other record, so held-out structures stay held out.

Coupled oscillators are not included: one trajectory needs (t, q1, q2, p1, p2), five columns.

Standard library only (NumPy is not used). Each record has its own seed, so the output does not
depend on the number of workers.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import math
import multiprocessing
import os
import random
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

_RESEARCH_AI_ROOT = Path(__file__).resolve().parent.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai.data_factory import (  # noqa: E402
    DEFAULT_NUM_POINTS,
    DEFAULT_RASTER_SIZE,
    Binary,
    Const,
    Expr,
    Unary,
    Var,
    encode_raster_u8,
    iter_dataset_records,
    parse_prefix_ids,
    quantize_const,
    sha256_file,
    verify_grammar_sequence,
)
from cartesian_ai.drive_vault import CartesianVault  # noqa: E402
from cartesian_ai.identification import refit_law  # noqa: E402
from cartesian_ai.pde_data import (  # noqa: E402
    _integrate_yoshida4,
    rasterize_field_2d,
    rasterize_phase_trajectory,
)
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

PHYSICS_GENERATOR_VERSION = "1.2.0"  # 1.1.0 added composite systems, 1.2.0 FURTHER_SYSTEMS; the output of the others is unchanged
MAX_TOKEN_LEN = 120
NOISE_LEVELS = (0.0, 0.005, 0.01, 0.03)
# Largest relative coefficient error tolerated on the noise-free input of an accepted record.
IDENTIFIABILITY_TOLERANCE = 0.05
MAX_ATTEMPTS = 64

TWO_PI = 2.0 * math.pi
Coefs = Dict[str, float]
Grid = List[List[float]]

# ---------------------------------------------------------------------------
# Targets
# ---------------------------------------------------------------------------

_Y, _Q, _P = Var("y"), Var("q"), Var("p")
_YX = Unary("diff_x", _Y)
_YXX = Unary("diff_x", _YX)
_YXXX = Unary("diff_x", _YXX)
_YT = Unary("diff_t", _Y)
_YTT = Unary("diff_t", _YT)
_KINETIC = Binary("*", Const(0.5), Unary("sq", _P))


def _c(v: float, e: Expr) -> Expr:
    return Binary("*", Const(v), e)


def _eq(lhs: Expr, rhs: Expr) -> Expr:
    return Binary("-", lhs, rhs)


def _hamiltonian(*potential: Expr) -> Expr:
    total = potential[0]
    for term in potential[1:]:
        total = Binary("+", total, term)
    return Binary("+", _KINETIC, total)


# ---------------------------------------------------------------------------
# Fields: exact solutions where they exist
# ---------------------------------------------------------------------------


def _signed(rng: random.Random, lo: float, hi: float) -> float:
    return rng.uniform(lo, hi) * rng.choice((-1.0, 1.0))


def _separable(modes: Sequence[Tuple[Callable[[float], float], Callable[[float], float]]],
               xs: Sequence[float], ts: Sequence[float], offset: float = 0.0) -> Grid:
    tab = [([f(x) for x in xs], [g(t) for t in ts]) for f, g in modes]
    return [[offset + sum(fx[i] * gt[j] for fx, gt in tab) for i in range(len(xs))] for j in range(len(ts))]


def _diffusion(rng: random.Random, xs: Sequence[float], ts: Sequence[float],
               d: float, decay: float = 0.0, v: float = 0.0) -> Grid:
    """u = sum_k A_k cos(k (x - v t) + phi_k) exp(-(D k^2 + g) t); three modes separate D from g."""
    modes = [(k, _signed(rng, 0.4, 1.2), rng.uniform(0.0, TWO_PI)) for k in (1, 2, 3)]
    return [
        [sum(a * math.exp(-(d * k * k + decay) * t) * math.cos(k * (x - v * t) + ph) for k, a, ph in modes) for x in xs]
        for t in ts
    ]


def _waves(rng: random.Random, xs: Sequence[float], ts: Sequence[float],
           c2: float, m2: float = 0.0, damping: float = 0.0) -> Grid:
    """Standing modes with random time phase; w_k^2 = c2 k^2 + m2 - damping^2/4."""
    modes = []
    for k in (1, 2, 3):
        a, ph, th = _signed(rng, 0.4, 1.2), rng.uniform(0.0, TWO_PI), rng.uniform(0.0, TWO_PI)
        w = math.sqrt(c2 * k * k + m2 - 0.25 * damping * damping)
        modes.append((
            lambda x, a=a, k=k, ph=ph: a * math.cos(k * x + ph),
            lambda t, w=w, th=th: math.exp(-0.5 * damping * t) * math.cos(w * t + th),
        ))
    return _separable(modes, xs, ts)


def _burgers(rng: random.Random, xs: Sequence[float], ts: Sequence[float], nu: float, lam: float) -> Grid:
    """Cole-Hopf: w = -2 nu f_x / f with f_t = nu f_xx solves w_t + w w_x = nu w_xx; u = w / lam.

    A uniform drift is added by a Galilean boost. A single tanh front would not do: it also solves
    the linear advection equation u_t = -s u_x, so the structure would be ambiguous.
    """
    modes = [(k, rng.uniform(0.2, 0.42) / math.sqrt(k), rng.uniform(0.0, TWO_PI)) for k in (1, 2, 3)]
    drift = rng.uniform(-1.0, 1.0)
    out: Grid = []
    for t in ts:
        amps = [(k, a * math.exp(-nu * k * k * t), ph) for k, a, ph in modes]
        row = []
        for x in xs:
            z = x - drift * t
            f = 1.0 + sum(a * math.cos(k * z + ph) for k, a, ph in amps)
            fx = -sum(a * k * math.sin(k * z + ph) for k, a, ph in amps)
            row.append((drift - 2.0 * nu * fx / f) / lam)
        out.append(row)
    return out


def _kdv(rng: random.Random, xs: Sequence[float], ts: Sequence[float], alpha: float, beta: float) -> Grid:
    """Two-soliton solution v = 2 (ln F)_xx of v_s + 6 v v_x + v_xxx = 0, mapped to
    u_t = -alpha u u_x - beta u_xxx by u(x, t) = (6 beta / alpha) v(x, beta t)."""
    k1, k2 = rng.uniform(1.15, 1.6), rng.uniform(0.7, 1.0)
    x1, x2 = rng.uniform(-6.0, -1.5), rng.uniform(-1.0, 4.0)
    a12 = ((k1 - k2) / (k1 + k2)) ** 2
    out: Grid = []
    for t in ts:
        s = beta * t
        row = []
        for x in xs:
            e1 = math.exp(k1 * (x - x1) - k1 ** 3 * s)
            e2 = math.exp(k2 * (x - x2) - k2 ** 3 * s)
            e12 = a12 * e1 * e2
            f = 1.0 + e1 + e2 + e12
            fx = k1 * e1 + k2 * e2 + (k1 + k2) * e12
            fxx = k1 * k1 * e1 + k2 * k2 * e2 + (k1 + k2) ** 2 * e12
            row.append(12.0 * beta / alpha * (fxx / f - (fx / f) ** 2))
        out.append(row)
    return out


def _reaction_diffusion(u0: List[float], dx: float, ts: Sequence[float], d: float,
                        reaction: Callable[[float], float]) -> Grid:
    """u_t = D u_xx + reaction(u), periodic: 6th-order central differences in x, RK4 in t."""
    n = len(u0)
    c0, c1, c2, c3 = (d / (dx * dx) * w for w in (-49.0 / 18.0, 1.5, -0.15, 1.0 / 90.0))

    def rate(u: List[float]) -> List[float]:
        e = u[-3:] + u + u[:3]
        return [
            c0 * v + c1 * (e[i + 2] + e[i + 4]) + c2 * (e[i + 1] + e[i + 5]) + c3 * (e[i] + e[i + 6]) + reaction(v)
            for i, v in enumerate(u)
        ]

    # RK4 is stable on the negative real axis up to 2.78; the stencil's largest eigenvalue is 6.05 D/dx^2.
    frame = ts[1] - ts[0]
    sub = max(1, math.ceil(frame * 6.05 * d / (dx * dx) / 1.8))
    h = frame / sub
    out = [list(u0)]
    u = list(u0)
    for _ in range(len(ts) - 1):
        for _ in range(sub):
            k1 = rate(u)
            k2 = rate([u[i] + 0.5 * h * k1[i] for i in range(n)])
            k3 = rate([u[i] + 0.5 * h * k2[i] for i in range(n)])
            k4 = rate([u[i] + h * k3[i] for i in range(n)])
            u = [u[i] + h / 6.0 * (k1[i] + 2.0 * k2[i] + 2.0 * k3[i] + k4[i]) for i in range(n)]
        out.append(list(u))
    return out


def _composite_solution(u0: List[float], v0: Optional[List[float]], dx: float, ts: Sequence[float],
                        coefs: Sequence[Tuple[str, float]]) -> Grid:
    """u_t = f or u_tt = f (when v0 is given), f = sum of `coefs` over _COMPOSITE_TERMS; periodic, RK4."""
    n = len(u0)
    c = dict(coefs)
    d, adv, burg, damp = (c.get(k, 0.0) for k in ("u_xx", "u_x", "u u_x", "u_t"))
    r1, r2, r3 = (c.get(k, 0.0) for k in ("u", "u^2", "u^3"))
    a0, a1, a2, a3 = (d / (dx * dx) * w for w in (-49.0 / 18.0, 1.5, -0.15, 1.0 / 90.0))
    b1, b2, b3 = 0.75 / dx, -0.15 / dx, 1.0 / (60.0 * dx)

    def force(u: List[float]) -> List[float]:
        e = u[-3:] + u + u[:3]
        out = []
        for i, w in enumerate(u):
            lm3, lm2, lm1, rp1, rp2, rp3 = e[i], e[i + 1], e[i + 2], e[i + 4], e[i + 5], e[i + 6]
            ux = b1 * (rp1 - lm1) + b2 * (rp2 - lm2) + b3 * (rp3 - lm3)
            out.append(a0 * w + a1 * (rp1 + lm1) + a2 * (rp2 + lm2) + a3 * (rp3 + lm3)
                       + (adv + burg * w) * ux + w * (r1 + w * (r2 + w * r3)))
        return out

    def rate(y: List[float]) -> List[float]:
        if v0 is None:
            return force(y)
        v = y[n:]
        return v + [f + damp * w for f, w in zip(force(y[:n]), v)]

    frame = ts[1] - ts[0]
    speed = abs(adv) + 3.0 * abs(burg)
    # RK4 is stable up to 2.78 on the negative real axis and 2.82 on the imaginary axis.
    stiff = 6.05 * d / (dx * dx) if v0 is None else math.sqrt(6.05 * d) / dx
    sub = max(2, math.ceil(frame * (stiff + 1.59 * speed / dx) / 1.8))
    h = frame / sub
    y = list(u0) + (list(v0) if v0 is not None else [])
    out = [list(u0)]
    m = len(y)
    for _ in range(len(ts) - 1):
        for _ in range(sub):
            k1 = rate(y)
            k2 = rate([y[i] + 0.5 * h * k1[i] for i in range(m)])
            k3 = rate([y[i] + 0.5 * h * k2[i] for i in range(m)])
            k4 = rate([y[i] + h * k3[i] for i in range(m)])
            y = [y[i] + h / 6.0 * (k1[i] + 2.0 * k2[i] + 2.0 * k3[i] + k4[i]) for i in range(m)]
        if max(abs(w) for w in y[:n]) > 50.0:
            raise OverflowError("the solution leaves the range of the corpus")
        out.append(y[:n])
    return out


def _smooth_profile(rng: random.Random, xs: Sequence[float], lo: float, hi: float) -> List[float]:
    modes = [(k, _signed(rng, 0.4, 1.0) / k, rng.uniform(0.0, TWO_PI)) for k in (1, 2, 3)]
    raw = [sum(a * math.cos(k * x + ph) for k, a, ph in modes) for x in xs]
    a, b = min(raw), max(raw)
    return [lo + (hi - lo) * (v - a) / (b - a) for v in raw]


# ---------------------------------------------------------------------------
# System table
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FieldSystem:
    family: str
    coefficients: Tuple[Tuple[str, float, float], ...]
    window: Tuple[float, float, float, float]  # x0, x_length, periodic (1 or 0), t_length
    target: Callable[[Coefs], Expr]
    solve: Callable[[random.Random, Coefs, Sequence[float], Sequence[float]], Grid]
    lhs: str = "u_t"


@dataclass(frozen=True)
class TrajectorySystem:
    family: str
    coefficients: Tuple[Tuple[str, float, float], ...]
    target: Callable[[Coefs], Expr]
    force: Callable[[Coefs], Callable[[float], float]]
    start: Callable[[random.Random, Coefs], Tuple[float, float]]


TRAJECTORY_TIME = 6.3
TRAJECTORY_SUBSTEPS = 8


def _fisher(rng: random.Random, c: Coefs, xs: Sequence[float], ts: Sequence[float]) -> Grid:
    u0 = _smooth_profile(rng, xs, rng.uniform(0.02, 0.1), rng.uniform(0.6, 0.95))
    return _reaction_diffusion(u0, xs[1] - xs[0], ts, c["D"], lambda u, r=c["r"]: r * (u - u * u))


def _allen_cahn(rng: random.Random, c: Coefs, xs: Sequence[float], ts: Sequence[float]) -> Grid:
    u0 = _smooth_profile(rng, xs, -rng.uniform(0.6, 0.95), rng.uniform(0.6, 0.95))
    return _reaction_diffusion(u0, xs[1] - xs[0], ts, c["D"], lambda u, r=c["r"]: r * (u - u * u * u))


_PERIODIC = (0.0, TWO_PI, 1.0)

FIELD_SYSTEMS: Dict[str, FieldSystem] = {
    "heat": FieldSystem(
        "diffusion_1d", (("D", 0.1, 1.5),), (*_PERIODIC, 1.0),
        lambda c: _eq(_YT, _c(c["D"], _YXX)),
        lambda rng, c, xs, ts: _diffusion(rng, xs, ts, c["D"]),
    ),
    "heat_decay": FieldSystem(
        "diffusion_1d", (("D", 0.1, 1.5), ("g", 0.3, 2.0)), (*_PERIODIC, 1.0),
        lambda c: _eq(_YT, Binary("-", _c(c["D"], _YXX), _c(c["g"], _Y))),
        lambda rng, c, xs, ts: _diffusion(rng, xs, ts, c["D"], decay=c["g"]),
    ),
    "advection_diffusion": FieldSystem(
        "diffusion_1d", (("D", 0.1, 1.0), ("v", 0.3, 2.0)), (*_PERIODIC, 1.0),
        lambda c: _eq(_YT, Binary("-", _c(c["D"], _YXX), _c(c["v"], _YX))),
        lambda rng, c, xs, ts: _diffusion(rng, xs, ts, c["D"], v=c["v"]),
    ),
    "wave": FieldSystem(
        "wave_1d", (("c2", 0.25, 6.25),), (*_PERIODIC, 1.5),
        lambda c: _eq(_YTT, _c(c["c2"], _YXX)),
        lambda rng, c, xs, ts: _waves(rng, xs, ts, c["c2"]),
        "u_tt",
    ),
    "klein_gordon": FieldSystem(
        "wave_1d", (("c2", 0.25, 4.0), ("m2", 0.5, 4.0)), (*_PERIODIC, 1.5),
        lambda c: _eq(_YTT, Binary("-", _c(c["c2"], _YXX), _c(c["m2"], _Y))),
        lambda rng, c, xs, ts: _waves(rng, xs, ts, c["c2"], m2=c["m2"]),
        "u_tt",
    ),
    "damped_wave": FieldSystem(
        "wave_1d", (("c2", 0.5, 5.0), ("g", 0.3, 1.2)), (*_PERIODIC, 1.5),
        lambda c: _eq(_YTT, Binary("-", _c(c["c2"], _YXX), _c(c["g"], _YT))),
        lambda rng, c, xs, ts: _waves(rng, xs, ts, c["c2"], damping=c["g"]),
        "u_tt",
    ),
    "burgers": FieldSystem(
        "burgers_1d", (("nu", 0.15, 0.8), ("lam", 0.5, 2.0)), (*_PERIODIC, 1.0),
        lambda c: _eq(_YT, Binary("-", _c(c["nu"], _YXX), _c(c["lam"], Binary("*", _Y, _YX)))),
        lambda rng, c, xs, ts: _burgers(rng, xs, ts, c["nu"], c["lam"]),
    ),
    "kdv": FieldSystem(
        "kdv_1d", (("alpha", 1.0, 6.0), ("beta", 0.3, 1.0)), (-10.0, 20.0, 0.0, 2.0),
        lambda c: _eq(_YT, Unary("neg", Binary("+", _c(c["alpha"], Binary("*", _Y, _YX)), _c(c["beta"], _YXXX)))),
        lambda rng, c, xs, ts: _kdv(rng, xs, ts, c["alpha"], c["beta"]),
    ),
    "fisher_kpp": FieldSystem(
        "reaction_diffusion_1d", (("D", 0.1, 0.8), ("r", 0.5, 3.0)), (*_PERIODIC, 1.0),
        lambda c: _eq(_YT, Binary("+", _c(c["D"], _YXX), _c(c["r"], Binary("-", _Y, Unary("sq", _Y))))),
        _fisher,
    ),
    "allen_cahn": FieldSystem(
        "reaction_diffusion_1d", (("D", 0.1, 0.8), ("r", 0.5, 3.0)), (*_PERIODIC, 1.0),
        lambda c: _eq(_YT, Binary("+", _c(c["D"], _YXX), _c(c["r"], Binary("-", _Y, Binary("^", _Y, Const(3.0)))))),
        _allen_cahn,
    ),
}


def _kepler_start(rng: random.Random, c: Coefs) -> Tuple[float, float]:
    circular = 2.0 * c["a"] / c["b"]
    return circular / (1.0 + rng.uniform(0.25, 0.55)), 0.0


TRAJECTORY_SYSTEMS: Dict[str, TrajectorySystem] = {
    "harmonic": TrajectorySystem(
        "polynomial_oscillator", (("a", 0.5, 5.0),),
        lambda c: _hamiltonian(_c(c["a"], Unary("sq", _Q))),
        lambda c: lambda q: -2.0 * c["a"] * q,
        lambda rng, c: (_signed(rng, 0.8, 2.2), rng.uniform(-1.5, 1.5)),
    ),
    "duffing": TrajectorySystem(
        "polynomial_oscillator", (("a", 0.5, 4.0), ("b", 0.3, 2.0)),
        lambda c: _hamiltonian(_c(c["a"], Unary("sq", _Q)), _c(c["b"], Binary("^", _Q, Const(4.0)))),
        lambda c: lambda q: -(2.0 * c["a"] * q + 4.0 * c["b"] * q ** 3),
        lambda rng, c: (_signed(rng, 1.0, 1.6), rng.uniform(-1.0, 1.0)),
    ),
    "double_well": TrajectorySystem(
        "polynomial_oscillator", (("a", 0.8, 2.5), ("b", 0.3, 1.5)),
        lambda c: Binary("+", _KINETIC, Binary("-", _c(c["b"], Binary("^", _Q, Const(4.0))), _c(c["a"], Unary("sq", _Q)))),
        lambda c: lambda q: 2.0 * c["a"] * q - 4.0 * c["b"] * q ** 3,
        lambda rng, c: (_signed(rng, 1.45, 1.8) * math.sqrt(0.5 * c["a"] / c["b"]), rng.uniform(-0.5, 0.5)),
    ),
    "pendulum": TrajectorySystem(
        "pendulum", (("w2", 1.0, 9.0),),
        lambda c: _hamiltonian(_c(c["w2"], Binary("-", Const(1.0), Unary("cos", _Q)))),
        lambda c: lambda q: -c["w2"] * math.sin(q),
        lambda rng, c: (_signed(rng, 0.8, 2.4), rng.uniform(-1.0, 1.0)),
    ),
    "pendulum_spring": TrajectorySystem(
        "pendulum", (("w2", 1.0, 6.0), ("a", 0.3, 2.0)),
        lambda c: _hamiltonian(_c(c["w2"], Binary("-", Const(1.0), Unary("cos", _Q))), _c(c["a"], Unary("sq", _Q))),
        lambda c: lambda q: -c["w2"] * math.sin(q) - 2.0 * c["a"] * q,
        lambda rng, c: (_signed(rng, 1.6, 2.6), rng.uniform(-1.0, 1.0)),
    ),
    "kepler_radial": TrajectorySystem(
        # Reduced radial motion of the two-body problem: a = L^2 / 2, b = G M (unit mass), q = r.
        "kepler_radial", (("a", 0.6, 3.0), ("b", 1.5, 4.0)),
        lambda c: Binary("+", _KINETIC, Binary("-", Binary("/", Const(c["a"]), Unary("sq", _Q)),
                                               Binary("/", Const(c["b"]), _Q))),
        lambda c: lambda q: 2.0 * c["a"] / q ** 3 - c["b"] / (q * q),
        _kepler_start,
    ),
}

PHYSICS_SYSTEMS_V1: Tuple[str, ...] = tuple(FIELD_SYSTEMS) + tuple(TRAJECTORY_SYSTEMS)


def _fourth_order_diffusion(rng: random.Random, xs: Sequence[float], ts: Sequence[float], d: float, kappa: float) -> Grid:
    """u = sum_k A_k cos(k x + phi_k) exp(-(D k^2 + K k^4) t); three modes separate D from K."""
    modes = [(k, _signed(rng, 0.4, 1.2), rng.uniform(0.0, TWO_PI)) for k in (1, 2, 3)]
    return [[sum(a * math.exp(-(d * k * k + kappa * k ** 4) * t) * math.cos(k * x + ph) for k, a, ph in modes) for x in xs] for t in ts]


# Systems for new test records only. They were in no corpus and in no earlier test, and `PHYSICS_SYSTEMS_V1` does not name them.
FURTHER_SYSTEMS: Dict[str, Any] = {
    "fourth_order_diffusion": FieldSystem(
        "fourth_order_diffusion_1d", (("D", 0.1, 0.8), ("K", 0.02, 0.15)), (*_PERIODIC, 1.0),
        lambda c: _eq(_YT, Binary("-", _c(c["D"], _YXX), _c(c["K"], Unary("diff_x", _YXXX)))),
        lambda rng, c, xs, ts: _fourth_order_diffusion(rng, xs, ts, c["D"], c["K"]),
    ),
    # A pendulum under a constant torque, or a Josephson junction with a constant current and without damping.
    "tilted_pendulum": TrajectorySystem(
        "tilted_pendulum", (("w2", 1.5, 8.0), ("a", 0.3, 1.2)),
        lambda c: Binary("+", _KINETIC, Binary("-", _c(c["w2"], Binary("-", Const(1.0), Unary("cos", _Q))), _c(c["a"], _Q))),
        lambda c: lambda q: -c["w2"] * math.sin(q) + c["a"],
        lambda rng, c: (_signed(rng, 0.8, 1.8), rng.uniform(-0.8, 0.8)),
    ),
}

# Composite laws: a random set of terms with random coefficients.
_COMPOSITE_TERMS: Dict[str, Expr] = {
    "u_xx": _YXX, "u_x": _YX, "u u_x": Binary("*", _Y, _YX), "u_t": _YT,
    "u": _Y, "u^2": Unary("sq", _Y), "u^3": Binary("^", _Y, Const(3.0)),
}
# Ranges of the coefficient on the right-hand side; signs that let the solution grow without bound are left out.
_FIRST_ORDER_TERMS = (("u", -2.0, 1.5), ("u^2", -1.5, 1.5), ("u^3", -2.0, -0.3), ("u_x", -2.0, 2.0), ("u u_x", -1.5, 1.5))
_SECOND_ORDER_TERMS = (("u", -4.0, -0.5), ("u^3", -2.0, -0.3), ("u_x", -1.0, 1.0), ("u_t", -1.2, -0.3))
_POTENTIAL_TERMS: Dict[str, Tuple[Expr, Callable[[float], float], float, float]] = {
    # basis function, -d/dq of it, coefficient range
    "q": (_Q, lambda q: -1.0, -2.0, 2.0),
    "q^2": (Unary("sq", _Q), lambda q: -2.0 * q, 0.3, 4.0),
    "q^3": (Binary("^", _Q, Const(3.0)), lambda q: -3.0 * q * q, -0.5, 0.5),
    "q^4": (Binary("^", _Q, Const(4.0)), lambda q: -4.0 * q ** 3, 0.3, 1.5),
    # Written with its constant, as in the named pendulums. Without it, cos q + q^2 would get another
    # skeleton than the held-out pendulum_spring although the two laws are the same.
    "1 - cos q": (Binary("-", Const(1.0), Unary("cos", _Q)), lambda q: -math.sin(q), -6.0, 6.0),
}
COMPOSITE_SYSTEMS: Tuple[str, ...] = ("composite_field", "composite_potential")
_MIN_COEFFICIENT = 0.25


def _draw(rng: random.Random, lo: float, hi: float, tokenizer: CartesianMathTokenizer) -> float:
    while True:
        v = quantize_const(rng.uniform(lo, hi), tokenizer)
        if abs(v) >= _MIN_COEFFICIENT:
            return v


def _signed_sum(terms: Sequence[Tuple[float, Expr]]) -> Expr:
    """c1 e1 + c2 e2 - c3 e3: a negative coefficient after the first becomes a subtraction."""
    total = _c(*terms[0])
    for v, e in terms[1:]:
        total = Binary("+" if v >= 0.0 else "-", total, _c(abs(v), e))
    return total


def _composite_field(rng: random.Random, tokenizer: CartesianMathTokenizer) -> FieldSystem:
    second = rng.random() < 0.4
    menu = _SECOND_ORDER_TERMS if second else _FIRST_ORDER_TERMS
    extra = sorted(rng.sample(menu, rng.randint(0, 2)))
    lead = ("u_xx", quantize_const(rng.uniform(*((0.25, 5.0) if second else (0.1, 1.2))), tokenizer))
    coefs = [lead] + [(name, _draw(rng, lo, hi, tokenizer)) for name, lo, hi in extra]
    target = _eq(_YTT if second else _YT, _signed_sum([(v, _COMPOSITE_TERMS[name]) for name, v in coefs]))

    def solve(r: random.Random, _c0: Coefs, xs: Sequence[float], ts: Sequence[float]) -> Grid:
        def profile() -> List[float]:
            modes = [(k, _signed(r, 0.3, 0.9), r.uniform(0.0, TWO_PI)) for k in (1, 2, 3)]
            shift = r.uniform(-0.5, 0.5)
            return [shift + sum(a * math.cos(k * x + ph) for k, a, ph in modes) for x in xs]

        return _composite_solution(profile(), profile() if second else None, xs[1] - xs[0], ts, coefs)

    return FieldSystem("composite_1d", tuple((n, v, v) for n, v in coefs), (*_PERIODIC, 1.5 if second else 1.0),
                       lambda _c0: target, solve, "u_tt" if second else "u_t")


def _composite_potential(rng: random.Random, tokenizer: CartesianMathTokenizer) -> TrajectorySystem:
    confining = rng.choice((("q^2",), ("q^4",), ("q^2", "q^4")))
    others = [n for n in ("q", "q^3", "1 - cos q") if n != "q^3" or "q^4" in confining]
    names = sorted(confining + tuple(rng.sample(others, rng.randint(0, min(3 - len(confining), 2)))))
    coefs = [(n, _draw(rng, *_POTENTIAL_TERMS[n][2:], tokenizer)) for n in names]
    target = Binary("+", _KINETIC, _signed_sum([(v, _POTENTIAL_TERMS[n][0]) for n, v in coefs]))
    slopes = [(v, _POTENTIAL_TERMS[n][1]) for n, v in coefs]
    return TrajectorySystem("composite_potential", tuple((n, v, v) for n, v in coefs), lambda _c0: target,
                            lambda _c0: lambda q: sum(v * f(q) for v, f in slopes),
                            lambda r, _c0: (_signed(r, 0.8, 2.2), r.uniform(-1.5, 1.5)))


# ---------------------------------------------------------------------------
# Records
# ---------------------------------------------------------------------------


def _add_noise(values: Sequence[float], level: float, rng: random.Random) -> List[float]:
    if level <= 0.0:
        return list(values)
    mean = sum(values) / len(values)
    sigma = level * math.sqrt(sum((v - mean) ** 2 for v in values) / len(values))
    return [v + rng.gauss(0.0, sigma) for v in values]


def _field_points(grid: Grid, xs: Sequence[float], ts: Sequence[float], num_points: int,
                  rng: random.Random) -> List[List[float]]:
    """One random pixel from each cell of a square partition; the two extreme cells give corners."""
    side = math.isqrt(num_points)
    n = len(xs)
    if side * side != num_points or side < 2 or side > n:
        raise ValueError(f"num_points must be a perfect square between 4 and {n * n}, got {num_points}")
    pts = []
    for r in range(side):
        for c in range(side):
            j = rng.randrange(r * n // side, (r + 1) * n // side)
            i = rng.randrange(c * n // side, (c + 1) * n // side)
            if r == c == 0:
                j = i = 0
            elif r == c == side - 1:
                j = i = n - 1
            pts.append([round(xs[i], 5), round(ts[j], 5), round(grid[j][i], 5)])
    return pts


def _identified(rec: Dict[str, Any], expr: Expr) -> float:
    """Largest relative error of the coefficients least squares recovers from the model input."""
    fit = refit_law(rec, expr)
    if fit is None:
        return math.inf
    return max(abs(a - b) / abs(b) for a, b in zip(fit.refined, fit.initial))


def generate_physics_sample(
    sample_idx: int,
    rng: random.Random,
    tokenizer: CartesianMathTokenizer,
    system: str,
    noise_level: float = 0.0,
    coefficients: Optional[Coefs] = None,
    num_points: int = DEFAULT_NUM_POINTS,
    raster_size: int = DEFAULT_RASTER_SIZE,
) -> Dict[str, Any]:
    """Draw one record of `system`; `coefficients` overrides the random draw."""
    composite = {"composite_field": _composite_field, "composite_potential": _composite_potential}.get(system)
    spec: Any = FIELD_SYSTEMS.get(system) or TRAJECTORY_SYSTEMS.get(system) or FURTHER_SYSTEMS.get(system)
    if spec is None and composite is None:
        raise ValueError(f"unknown system {system!r}; choose from {PHYSICS_SYSTEMS_V1 + COMPOSITE_SYSTEMS}")
    if composite is not None and coefficients is not None:
        raise ValueError("composite systems draw their own terms and coefficients")
    for _ in range(MAX_ATTEMPTS):
        if composite is not None:
            spec = composite(rng, tokenizer)
        coefs = {
            name: quantize_const(rng.uniform(lo, hi) if coefficients is None else coefficients[name], tokenizer)
            for name, lo, hi in spec.coefficients
        }
        expr = spec.target(coefs)
        prefix = expr.to_prefix()
        if isinstance(spec, FieldSystem):
            x0, length, periodic, t_len = spec.window
            step = length / (raster_size if periodic else raster_size - 1)
            xs = [x0 + i * step for i in range(raster_size)]
            ts = [t_len * j / (raster_size - 1) for j in range(raster_size)]
            try:
                clean = spec.solve(rng, coefs, xs, ts)
            except OverflowError:
                continue
            pick = rng.random()

            def observe(level: float) -> Dict[str, Any]:
                flat = _add_noise([v for row in clean for v in row], level, rng)
                grid = [flat[j * raster_size : (j + 1) * raster_size] for j in range(raster_size)]
                return {
                    "task": "<TASK:PDE_DISCOVER>",
                    "points": _field_points(grid, xs, ts, num_points, random.Random(pick)),
                    "raster_u8_b64": encode_raster_u8(rasterize_field_2d(grid, size=raster_size)),
                    "raster_shape": [raster_size, raster_size],
                }

            meta = {
                "point_columns": ["x", "t", "u"],
                "target_is_equation": True,
                "governing_lhs": spec.lhs,
                "expression_infix": f"{expr.to_infix()} = 0",
                "window": {"x": [xs[0], xs[-1]], "t": [0.0, t_len]},
            }
        else:
            q0, p0 = spec.start(rng, coefs)
            h = TRAJECTORY_TIME / (num_points - 1)
            phase = rng.randrange(TRAJECTORY_SUBSTEPS * num_points // 4)
            total = phase + TRAJECTORY_SUBSTEPS * (num_points - 1) + 1
            qs, ps = _integrate_yoshida4(q0, p0, h / TRAJECTORY_SUBSTEPS, total, spec.force(coefs))
            qs, ps = qs[phase::TRAJECTORY_SUBSTEPS], ps[phase::TRAJECTORY_SUBSTEPS]

            def observe(level: float) -> Dict[str, Any]:
                q_obs, p_obs = _add_noise(qs, level, rng), _add_noise(ps, level, rng)
                return {
                    "task": "<TASK:LAGRANGIAN>",
                    "points": [[round(i * h, 5), round(q, 5), round(p, 5)] for i, (q, p) in enumerate(zip(q_obs, p_obs))],
                    "raster_u8_b64": encode_raster_u8(rasterize_phase_trajectory(q_obs, p_obs, size=raster_size)),
                    "raster_shape": [raster_size, raster_size],
                }

            meta = {
                "point_columns": ["t", "q", "p"],
                "target_is_equation": False,
                "governing_lhs": "H(q,p)",
                "expression_infix": f"H(q, p) = {expr.to_infix()}",
                "window": {"t": [0.0, TRAJECTORY_TIME]},
            }

        # Independent check: solver, target and input agree if least squares on the input finds the label.
        error = _identified(observe(0.0), expr)
        if error > IDENTIFIABILITY_TOLERANCE:
            continue
        observed = observe(noise_level)
        token_ids = tokenizer.encode_prefix(prefix, task=observed["task"])
        if len(token_ids) > MAX_TOKEN_LEN or not verify_grammar_sequence(token_ids, tokenizer):
            raise RuntimeError(f"target of {system} is not representable: {prefix}")
        return {
            "id": f"phys_{system}_{sample_idx:07d}",
            "sample_type": f"phys_{system}",
            "family": spec.family,
            **observed,
            **meta,
            "prefix_tokens": prefix,
            "token_ids": token_ids,
            "coefficients": coefs,
            "noise_level": noise_level,
            "clean_least_squares_error": round(error, 6),
            "verified": True,
        }
    raise RuntimeError(f"no identifiable {system} record after {MAX_ATTEMPTS} attempts (coefficients={coefficients})")


# ---------------------------------------------------------------------------
# Sharded dataset
# ---------------------------------------------------------------------------


def _record_for_index(idx: int, seed: int, systems: Sequence[str], noise_levels: Sequence[float],
                      num_points: int, raster_size: int) -> Dict[str, Any]:
    rng = random.Random(f"physics-v1:{seed}:{idx}")
    noise = noise_levels[rng.randrange(len(noise_levels))]
    return generate_physics_sample(
        idx, rng, CartesianMathTokenizer(), systems[idx % len(systems)], noise, None, num_points, raster_size
    )


def _write_shard(job: Tuple[Any, ...]) -> Dict[str, Any]:
    path, start, count, seed, systems, noise_levels, num_points, raster_size = job
    tmp = path.with_name(f".{path.name}.tmp")
    counts: Dict[str, int] = {}
    try:
        # mtime=0 and no filename, so equal records give equal checksums
        with tmp.open("wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=6, mtime=0) as gz:
            for idx in range(start, start + count):
                rec = _record_for_index(idx, seed, systems, noise_levels, num_points, raster_size)
                counts[rec["sample_type"]] = counts.get(rec["sample_type"], 0) + 1
                gz.write((json.dumps(rec, separators=(",", ":")) + "\n").encode("utf-8"))
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()
    return {
        "meta": {
            "filename": path.name,
            "num_samples": count,
            "size_bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        },
        "counts": counts,
    }


def generate_physics_dataset(
    vault: CartesianVault,
    dataset_id: str,
    num_samples: int,
    shard_size: int = 1000,
    seed: int = 2026,
    systems: Sequence[str] = PHYSICS_SYSTEMS_V1,
    noise_levels: Sequence[float] = NOISE_LEVELS,
    num_points: int = DEFAULT_NUM_POINTS,
    raster_size: int = DEFAULT_RASTER_SIZE,
    workers: int = 1,
) -> Dict[str, Any]:
    if num_samples < 1 or shard_size < 1:
        raise ValueError("num_samples and shard_size must be positive")
    unknown = sorted(set(systems) - set(PHYSICS_SYSTEMS_V1 + COMPOSITE_SYSTEMS))
    if unknown or not systems:
        raise ValueError(f"unknown systems {unknown}; choose from {PHYSICS_SYSTEMS_V1 + COMPOSITE_SYSTEMS}")
    if not noise_levels or min(noise_levels) < 0.0:
        raise ValueError("noise levels must be non-negative")
    dataset_dir = vault.root / "datasets" / dataset_id
    dataset_dir.mkdir(parents=True, exist_ok=True)
    jobs = [
        (dataset_dir / f"shard_{k:05d}.jsonl.gz", start, min(shard_size, num_samples - start), seed,
         tuple(systems), tuple(noise_levels), num_points, raster_size)
        for k, start in enumerate(range(0, num_samples, shard_size))
    ]
    if workers > 1:
        with multiprocessing.get_context("spawn").Pool(workers) as pool:
            results = pool.map(_write_shard, jobs, chunksize=1)
    else:
        results = [_write_shard(j) for j in jobs]
    counts: Dict[str, int] = {}
    for res in results:
        for k, v in res["counts"].items():
            counts[k] = counts.get(k, 0) + v
    manifest: Dict[str, Any] = {
        "dataset_id": dataset_id,
        "generator": "physics_data.py",
        "generator_version": PHYSICS_GENERATOR_VERSION,
        "created_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "seed": seed,
        "vocab_size": CartesianMathTokenizer().vocab_size,
        "num_points_per_sample": num_points,
        "num_numeric_dims": 3,
        "noise_levels": list(noise_levels),
        "raster_resolution": raster_size,
        "total_samples": num_samples,
        "system_counts": counts,
        "shards": [res["meta"] for res in results],
    }
    vault.write_json_atomic(dataset_dir / "manifest.json", manifest)
    return manifest


def run_smoke_test() -> None:
    """Two records per system, one clean and one at 1% noise, through the full write/read path."""
    tokenizer = CartesianMathTokenizer()
    n = 2 * len(PHYSICS_SYSTEMS_V1)
    with tempfile.TemporaryDirectory(prefix="cartesian_physics_v1_") as tmp:
        vault = CartesianVault(root=tmp)
        generate_physics_dataset(vault, "smoke", n, shard_size=20, seed=2026, noise_levels=(0.0, 0.01))
        worst = {0.0: 0.0, 0.01: 0.0}
        seen = set()
        for rec in iter_dataset_records(vault.root / "datasets" / "smoke", verify_checksums=True):
            seen.add(rec["sample_type"])
            if tokenizer.encode_prefix(rec["prefix_tokens"], task=rec["task"]) != rec["token_ids"]:
                raise RuntimeError(f"token round trip failed on {rec['id']}")
            if len(rec["points"]) != DEFAULT_NUM_POINTS or any(len(p) != 3 for p in rec["points"]):
                raise RuntimeError(f"bad points on {rec['id']}")
            error = _identified(rec, parse_prefix_ids(rec["token_ids"], tokenizer))
            worst[rec["noise_level"]] = max(worst[rec["noise_level"]], error)
        if len(seen) != len(PHYSICS_SYSTEMS_V1) or worst[0.0] > IDENTIFIABILITY_TOLERANCE:
            raise RuntimeError(f"smoke test failed: systems={len(seen)}, worst clean error={worst[0.0]}")
    print(
        f"[Physics Data v1] SMOKE-TEST OK: {n} records, {len(seen)} systems; largest relative coefficient error of "
        f"least squares on the model input: {worst[0.0]:.4f} (no noise), {worst[0.01]:.4f} (1% noise)"
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Physics corpus with identifiable coefficients.")
    parser.add_argument("--smoke-test", action="store_true", help="Generate and check two records per system.")
    parser.add_argument("--dataset-id", default="physics_v1", help="Dataset identifier in the vault.")
    parser.add_argument("--num-samples", type=int, default=1600)
    parser.add_argument("--shard-size", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--vault-root", default=None)
    parser.add_argument("--systems", default=",".join(PHYSICS_SYSTEMS_V1), help="Comma-separated system names.")
    parser.add_argument("--noise-levels", default=",".join(f"{v:g}" for v in NOISE_LEVELS),
                        help="Comma-separated relative noise levels; each record draws one uniformly.")
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args(argv)
    if args.smoke_test:
        run_smoke_test()
        return 0
    vault = CartesianVault(root=args.vault_root)
    manifest = generate_physics_dataset(
        vault, args.dataset_id, args.num_samples, args.shard_size, args.seed,
        systems=[s for s in args.systems.split(",") if s],
        noise_levels=[float(v) for v in args.noise_levels.split(",") if v],
        workers=args.workers,
    )
    print(
        f"[Physics Data v1] {manifest['total_samples']} records -> {vault.root / 'datasets' / args.dataset_id} "
        f"({manifest['system_counts']})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
