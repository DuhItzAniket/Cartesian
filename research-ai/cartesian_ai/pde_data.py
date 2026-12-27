"""Physics corpus v0 (generator 0.2): the data behind the released v0/v1/v2/physics-45m weights.

KNOWN DEFECT. Heat and wave coefficients cannot be recovered from these records. The simulated time
window was scaled with the coefficient (t_max = 0.65/max(D, 0.25) for heat, 1.6/max(c, 0.5) for
wave), the fields depend only on D*t or c*t, and the model input has no time axis. Two records that
differ only in D (for D >= 0.25) or only in c have byte-identical points and rasters. Heat and wave
targets also share the skeleton `c*diff_x(diff_x(y))`; whether u_t or u_tt is on the left is kept in
`governing_lhs` only, which is never tokenized.

The generators are kept unchanged, byte for byte, so that the exact train/validation split of the
released checkpoints can be regenerated and re-scored (`evaluate.py --legacy-preset`). For new
training runs use `physics_data.py`, or `--identifiable` here, which forwards to it.

Systems (`<TASK:PDE_DISCOVER>` and `<TASK:LAGRANGIAN>`):
  1. 1D heat equation:        u_t = D * u_xx                     (exact Fourier solution)
  2. 1D linear wave equation: u_tt = c^2 * u_xx                  (exact standing modes)
  3. 1D viscous Burgers:      u_t = nu * u_xx - u * u_x          (exact travelling tanh front)
  4. Nonlinear pendulum:      H = 0.5*p^2 + w^2*(1 - cos(q))     (Yoshida-4 trajectory)
  5. Harmonic oscillator:     H = 0.5*p^2 + 0.5*k*q^2            (Yoshida-4 trajectory)
  6. Duffing oscillator:      H = 0.5*p^2 + 0.5*k*q^2 + c0*q^4   (Yoshida-4 trajectory)
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import math
import os
import random
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    import numpy as np
except ImportError:
    np = None  # type: ignore

_THIS_DIR = Path(__file__).resolve().parent
_RESEARCH_AI_ROOT = _THIS_DIR.parent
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
    decode_raster_u8,
    encode_raster_u8,
    iter_dataset_records,
    parse_prefix_ids,
    quantize_const,
    quantize_expr,
    sha256_file,
    simplify,
    verify_grammar_sequence,
)
from cartesian_ai.drive_vault import CartesianVault  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402


PDE_GENERATOR_VERSION = "0.2.0"
MAX_TOKEN_LEN = 120

# 4th-order Yoshida symplectic integrator coefficients
_CBRT2 = 2.0 ** (1.0 / 3.0)
_W1 = 1.0 / (2.0 - _CBRT2)
_W0 = -_CBRT2 / (2.0 - _CBRT2)
_YOSHIDA_C = (0.5 * _W1, 0.5 * (_W0 + _W1), 0.5 * (_W0 + _W1), 0.5 * _W1)
_YOSHIDA_D = (_W1, _W0, _W1, 0.0)


# ---------------------------------------------------------------------------
# FoundPDE-Style Spectral DFT & Field Rasterization Helpers
# ---------------------------------------------------------------------------


def compute_dft_top_features(signal: Sequence[float], top_k: int = 8) -> List[Dict[str, float]]:
    """Compute top-k normalized discrete Fourier transform modes (pure Python + NumPy fast path)."""
    n = len(signal)
    if n == 0:
        return []
    if np is not None:
        arr = np.asarray(signal, dtype=np.float64)
        spec = np.abs(np.fft.rfft(arr)) / float(n)
        mags = spec.tolist()
    else:
        half = n // 2 + 1
        mags = []
        two_pi_over_n = 2.0 * math.pi / float(n)
        for k in range(half):
            re = 0.0
            im = 0.0
            for j, val in enumerate(signal):
                ang = two_pi_over_n * k * j
                re += val * math.cos(ang)
                im -= val * math.sin(ang)
            mags.append(math.hypot(re, im) / float(n))

    peak = max(max(mags), 1e-12)
    indexed = sorted(enumerate(mags), key=lambda kv: kv[1], reverse=True)[:top_k]
    return [
        {"mode": int(k), "magnitude": round(m, 6), "rel_amplitude": round(m / peak, 6)}
        for k, m in indexed
    ]


def rasterize_field_2d(grid: Sequence[Sequence[float]], size: int = DEFAULT_RASTER_SIZE) -> bytes:
    """Resample and normalize a 2D space-time field `grid[nt][nx]` to a `size x size` uint8 raster."""
    nt = len(grid)
    nx = len(grid[0])
    lo = min(min(row) for row in grid)
    hi = max(max(row) for row in grid)
    span = max(hi - lo, 1e-9)
    inv_span = 255.0 / span

    out = bytearray(size * size)
    for r in range(size):
        ti = min(nt - 1, int(round(r * (nt - 1) / max(1, size - 1))))
        row = grid[ti]
        row_off = r * size
        for c in range(size):
            xi = min(nx - 1, int(round(c * (nx - 1) / max(1, size - 1))))
            v = int(round((row[xi] - lo) * inv_span))
            out[row_off + c] = max(0, min(255, v))
    return bytes(out)


def rasterize_phase_trajectory(
    qs: Sequence[float],
    ps: Sequence[float],
    size: int = DEFAULT_RASTER_SIZE,
) -> bytes:
    """Rasterize a symplectic phase-space trajectory `(q(t), p(t))` onto a `size x size` canvas."""
    q_max = max(max(abs(v) for v in qs), 1e-3) * 1.15
    p_max = max(max(abs(v) for v in ps), 1e-3) * 1.15
    buf = [0.0] * (size * size)
    for q, p in zip(qs, ps):
        col = int(round(((q + q_max) / (2.0 * q_max)) * (size - 1)))
        row = int(round(((p_max - p) / (2.0 * p_max)) * (size - 1)))
        for dr in (-1, 0, 1):
            rr = row + dr
            if 0 <= rr < size:
                for dc in (-1, 0, 1):
                    cc = col + dc
                    if 0 <= cc < size:
                        w = 1.0 if (dr == 0 and dc == 0) else 0.45
                        idx = rr * size + cc
                        if w > buf[idx]:
                            buf[idx] = w
    return bytes(min(255, int(round(v * 255.0))) for v in buf)


def _sample_quantized(
    rng: random.Random,
    tokenizer: CartesianMathTokenizer,
    lo: float,
    hi: float,
) -> float:
    return quantize_const(round(rng.uniform(lo, hi), 3), tokenizer)


def _rmse(vals: Sequence[float]) -> float:
    if not vals:
        return 0.0
    return math.sqrt(sum(v * v for v in vals) / len(vals))


# ---------------------------------------------------------------------------
# PDE Generators (1D Heat, 1D Wave, 1D Viscous Burgers)
# ---------------------------------------------------------------------------


def generate_heat_pde_sample(
    sample_idx: int,
    rng: random.Random,
    tokenizer: CartesianMathTokenizer,
    num_points: int = DEFAULT_NUM_POINTS,
    raster_size: int = DEFAULT_RASTER_SIZE,
) -> Dict[str, Any]:
    """1D Heat Equation: u_t = D * u_xx on [0, 2*pi] x [0, T] via exact Fourier decay."""
    diffusivity = _sample_quantized(rng, tokenizer, 0.15, 1.8)
    a1 = rng.uniform(0.6, 1.8) * rng.choice([-1.0, 1.0])
    a2 = rng.uniform(0.3, 1.0) * rng.choice([-1.0, 1.0])
    k1 = rng.choice([1, 2])
    k2 = rng.choice([2, 3])
    if k2 == k1:
        k2 = k1 + 1

    nx, nt = 64, 48
    L = 2.0 * math.pi
    t_max = 0.65 / max(diffusivity, 0.25)
    dx = L / nx
    dt_step = t_max / (nt - 1)
    xs = [i * dx for i in range(nx)]
    ts = [j * dt_step for j in range(nt)]

    grid: List[List[float]] = []
    for t in ts:
        e1 = math.exp(-diffusivity * (k1 * k1) * t)
        e2 = math.exp(-diffusivity * (k2 * k2) * t)
        row = [a1 * e1 * math.sin(k1 * x) + a2 * e2 * math.cos(k2 * x) for x in xs]
        grid.append(row)

    # FoundPDE finite-difference stencil + residual check on interior points
    resids: List[float] = []
    ut_samples: List[float] = []
    uxx_samples: List[float] = []
    for j in range(1, nt - 1):
        for i in range(1, nx - 1):
            u_t = (grid[j + 1][i] - grid[j - 1][i]) / (2.0 * dt_step)
            u_xx = (grid[j][i + 1] - 2.0 * grid[j][i] + grid[j][i - 1]) / (dx * dx)
            resids.append(u_t - diffusivity * u_xx)
            ut_samples.append(u_t)
            uxx_samples.append(u_xx)

    rel_resid = _rmse(resids) / max(_rmse(ut_samples), 1e-9)
    assert rel_resid < 0.05, f"Heat PDE FD residual too large: {rel_resid}"

    # Governing symbolic RHS: D * diff_x(diff_x(y))
    y = Var("y")
    rhs: Expr = quantize_expr(
        simplify(Binary("*", Const(diffusivity), Unary("diff_x", Unary("diff_x", y)))),
        tokenizer,
    )
    prefix_tokens = rhs.to_prefix()
    task = "<TASK:PDE_DISCOVER>"
    token_ids = tokenizer.encode_prefix(prefix_tokens, task=task)
    assert len(token_ids) <= MAX_TOKEN_LEN and verify_grammar_sequence(token_ids, tokenizer)

    mid_t = nt // 2
    points = [[round(xs[i], 5), round(grid[mid_t][i], 5)] for i in range(num_points)]
    raster = rasterize_field_2d(grid, size=raster_size)

    return {
        "id": f"pde_heat_{sample_idx:06d}",
        "sample_type": "pde_heat",
        "family": "heat_1d",
        "task": task,
        "governing_lhs": "u_t",
        "expression_infix": f"u_t = {rhs.to_infix()}",
        "prefix_tokens": prefix_tokens,
        "token_ids": token_ids,
        "points": points,
        "raster_u8_b64": encode_raster_u8(raster),
        "raster_shape": [raster_size, raster_size],
        "foundpde_features": {
            "dx": round(dx, 6),
            "dt": round(dt_step, 6),
            "u_t_rms": round(_rmse(ut_samples), 6),
            "u_xx_rms": round(_rmse(uxx_samples), 6),
            "fd_relative_residual": round(rel_resid, 6),
            "spectral_dft_t0": compute_dft_top_features(grid[0], top_k=6),
            "spectral_dft_tmid": compute_dft_top_features(grid[mid_t], top_k=6),
        },
        "verified": True,
    }


def generate_wave_pde_sample(
    sample_idx: int,
    rng: random.Random,
    tokenizer: CartesianMathTokenizer,
    num_points: int = DEFAULT_NUM_POINTS,
    raster_size: int = DEFAULT_RASTER_SIZE,
) -> Dict[str, Any]:
    """1D Linear Wave Equation: u_tt = c^2 * u_xx via exact standing Fourier superposition."""
    c_speed = _sample_quantized(rng, tokenizer, 0.5, 2.5)
    c2 = quantize_const(c_speed * c_speed, tokenizer)
    c_exact = math.sqrt(c2)
    a1 = rng.uniform(0.6, 1.6) * rng.choice([-1.0, 1.0])
    a2 = rng.uniform(0.3, 1.0) * rng.choice([-1.0, 1.0])
    k1 = rng.choice([1, 2])
    k2 = k1 + 1

    nx, nt = 64, 56
    L = 2.0 * math.pi
    t_max = 1.6 / max(c_exact, 0.5)
    dx = L / nx
    dt_step = t_max / (nt - 1)
    xs = [i * dx for i in range(nx)]
    ts = [j * dt_step for j in range(nt)]

    grid: List[List[float]] = []
    for t in ts:
        c1_t = math.cos(c_exact * k1 * t)
        c2_t = math.cos(c_exact * k2 * t)
        row = [a1 * math.sin(k1 * x) * c1_t + a2 * math.sin(k2 * x) * c2_t for x in xs]
        grid.append(row)

    resids: List[float] = []
    utt_samples: List[float] = []
    uxx_samples: List[float] = []
    for j in range(1, nt - 1):
        for i in range(1, nx - 1):
            u_tt = (grid[j + 1][i] - 2.0 * grid[j][i] + grid[j - 1][i]) / (dt_step * dt_step)
            u_xx = (grid[j][i + 1] - 2.0 * grid[j][i] + grid[j][i - 1]) / (dx * dx)
            resids.append(u_tt - c2 * u_xx)
            utt_samples.append(u_tt)
            uxx_samples.append(u_xx)

    rel_resid = _rmse(resids) / max(_rmse(utt_samples), 1e-9)
    assert rel_resid < 0.05, f"Wave PDE FD residual too large: {rel_resid}"

    y = Var("y")
    rhs: Expr = quantize_expr(
        simplify(Binary("*", Const(c2), Unary("diff_x", Unary("diff_x", y)))),
        tokenizer,
    )
    prefix_tokens = rhs.to_prefix()
    task = "<TASK:PDE_DISCOVER>"
    token_ids = tokenizer.encode_prefix(prefix_tokens, task=task)
    assert len(token_ids) <= MAX_TOKEN_LEN and verify_grammar_sequence(token_ids, tokenizer)

    mid_t = nt // 2
    points = [[round(xs[i], 5), round(grid[mid_t][i], 5)] for i in range(num_points)]
    raster = rasterize_field_2d(grid, size=raster_size)

    return {
        "id": f"pde_wave_{sample_idx:06d}",
        "sample_type": "pde_wave",
        "family": "wave_1d",
        "task": task,
        "governing_lhs": "u_tt",
        "expression_infix": f"u_tt = {rhs.to_infix()}",
        "prefix_tokens": prefix_tokens,
        "token_ids": token_ids,
        "points": points,
        "raster_u8_b64": encode_raster_u8(raster),
        "raster_shape": [raster_size, raster_size],
        "foundpde_features": {
            "dx": round(dx, 6),
            "dt": round(dt_step, 6),
            "u_tt_rms": round(_rmse(utt_samples), 6),
            "u_xx_rms": round(_rmse(uxx_samples), 6),
            "fd_relative_residual": round(rel_resid, 6),
            "spectral_dft_t0": compute_dft_top_features(grid[0], top_k=6),
            "spectral_dft_tmid": compute_dft_top_features(grid[mid_t], top_k=6),
        },
        "verified": True,
    }


def generate_burgers_pde_sample(
    sample_idx: int,
    rng: random.Random,
    tokenizer: CartesianMathTokenizer,
    num_points: int = DEFAULT_NUM_POINTS,
    raster_size: int = DEFAULT_RASTER_SIZE,
) -> Dict[str, Any]:
    """1D Viscous Burgers PDE: u_t = nu * u_xx - u * u_x via exact Cole-Hopf tanh shock."""
    nu = _sample_quantized(rng, tokenizer, 0.25, 1.2)
    amp = rng.uniform(0.5, 1.1)
    speed = rng.uniform(0.4, 1.3) * rng.choice([-1.0, 1.0])
    x0 = rng.uniform(-0.8, 0.8)

    nx, nt = 64, 48
    x_min, x_max = -4.0, 4.0
    t_max = 1.2
    dx = (x_max - x_min) / (nx - 1)
    dt_step = t_max / (nt - 1)
    xs = [x_min + i * dx for i in range(nx)]
    ts = [j * dt_step for j in range(nt)]

    grid: List[List[float]] = []
    scale = amp / (2.0 * nu)
    for t in ts:
        row = [speed - amp * math.tanh(scale * (x - speed * t - x0)) for x in xs]
        grid.append(row)

    resids: List[float] = []
    ut_samples: List[float] = []
    ux_samples: List[float] = []
    uxx_samples: List[float] = []
    for j in range(1, nt - 1):
        for i in range(1, nx - 1):
            u = grid[j][i]
            u_t = (grid[j + 1][i] - grid[j - 1][i]) / (2.0 * dt_step)
            u_x = (grid[j][i + 1] - grid[j][i - 1]) / (2.0 * dx)
            u_xx = (grid[j][i + 1] - 2.0 * grid[j][i] + grid[j][i - 1]) / (dx * dx)
            resids.append(u_t - (nu * u_xx - u * u_x))
            ut_samples.append(u_t)
            ux_samples.append(u_x)
            uxx_samples.append(u_xx)

    rel_resid = _rmse(resids) / max(_rmse(ut_samples), 1e-9)
    assert rel_resid < 0.05, f"Burgers PDE FD residual too large: {rel_resid}"

    y = Var("y")
    rhs: Expr = quantize_expr(
        simplify(
            Binary(
                "-",
                Binary("*", Const(nu), Unary("diff_x", Unary("diff_x", y))),
                Binary("*", y, Unary("diff_x", y)),
            )
        ),
        tokenizer,
    )
    prefix_tokens = rhs.to_prefix()
    task = "<TASK:PDE_DISCOVER>"
    token_ids = tokenizer.encode_prefix(prefix_tokens, task=task)
    assert len(token_ids) <= MAX_TOKEN_LEN and verify_grammar_sequence(token_ids, tokenizer)

    mid_t = nt // 2
    points = [[round(xs[i], 5), round(grid[mid_t][i], 5)] for i in range(num_points)]
    raster = rasterize_field_2d(grid, size=raster_size)

    return {
        "id": f"pde_burgers_{sample_idx:06d}",
        "sample_type": "pde_burgers",
        "family": "burgers_1d",
        "task": task,
        "governing_lhs": "u_t",
        "expression_infix": f"u_t = {rhs.to_infix()}",
        "prefix_tokens": prefix_tokens,
        "token_ids": token_ids,
        "points": points,
        "raster_u8_b64": encode_raster_u8(raster),
        "raster_shape": [raster_size, raster_size],
        "foundpde_features": {
            "dx": round(dx, 6),
            "dt": round(dt_step, 6),
            "u_t_rms": round(_rmse(ut_samples), 6),
            "u_x_rms": round(_rmse(ux_samples), 6),
            "u_xx_rms": round(_rmse(uxx_samples), 6),
            "fd_relative_residual": round(rel_resid, 6),
            "spectral_dft_t0": compute_dft_top_features(grid[0], top_k=6),
            "spectral_dft_tmid": compute_dft_top_features(grid[mid_t], top_k=6),
        },
        "verified": True,
    }


# ---------------------------------------------------------------------------
# Symplectic ODE / Hamiltonian Generators (Pendulum, Harmonic, Anharmonic)
# ---------------------------------------------------------------------------


def _integrate_yoshida4(
    q0: float,
    p0: float,
    dt_step: float,
    n_steps: int,
    force_fn: Any,
) -> Tuple[List[float], List[float]]:
    q, p = q0, p0
    qs, ps = [q], [p]
    for _ in range(n_steps - 1):
        for c, d in zip(_YOSHIDA_C, _YOSHIDA_D):
            q += c * dt_step * p
            if d != 0.0:
                p += d * dt_step * force_fn(q)
        qs.append(q)
        ps.append(p)
    return qs, ps


def generate_hamiltonian_ode_sample(
    sample_idx: int,
    rng: random.Random,
    tokenizer: CartesianMathTokenizer,
    system: str,
    num_points: int = DEFAULT_NUM_POINTS,
    raster_size: int = DEFAULT_RASTER_SIZE,
) -> Dict[str, Any]:
    """Generate a symplectic ODE trajectory (pendulum / harmonic / anharmonic) + Hamiltonian AST."""
    q_var = Var("q")
    p_var = Var("p")
    half = Const(0.5)
    kinetic = Binary("*", half, Unary("sq", p_var))

    if system == "nonlinear_pendulum":
        w2 = _sample_quantized(rng, tokenizer, 1.5, 12.0)
        q0 = rng.uniform(0.5, 2.3) * rng.choice([-1.0, 1.0])
        p0 = rng.uniform(-1.0, 1.0)
        dt_step = 0.025
        force_fn = lambda q: -w2 * math.sin(q)
        ham_fn = lambda q, p: 0.5 * p * p + w2 * (1.0 - math.cos(q))
        potential = Binary("*", Const(w2), Binary("-", Const(1.0), Unary("cos", q_var)))
    elif system == "harmonic_oscillator":
        k = _sample_quantized(rng, tokenizer, 1.0, 10.0)
        q0 = rng.uniform(0.5, 2.5) * rng.choice([-1.0, 1.0])
        p0 = rng.uniform(-1.5, 1.5)
        dt_step = 0.025
        force_fn = lambda q: -k * q
        ham_fn = lambda q, p: 0.5 * p * p + 0.5 * k * q * q
        potential = Binary("*", Const(quantize_const(0.5 * k, tokenizer)), Unary("sq", q_var))
        k_eff = 2.0 * quantize_const(0.5 * k, tokenizer)
        force_fn = lambda q: -k_eff * q
        ham_fn = lambda q, p: 0.5 * p * p + 0.5 * k_eff * q * q
    else:  # anharmonic_oscillator (Duffing)
        k_half = _sample_quantized(rng, tokenizer, 0.5, 4.0)
        c4 = _sample_quantized(rng, tokenizer, 0.25, 2.0)
        q0 = rng.uniform(0.5, 1.6) * rng.choice([-1.0, 1.0])
        p0 = rng.uniform(-1.0, 1.0)
        dt_step = 0.02
        force_fn = lambda q: -(2.0 * k_half * q + 4.0 * c4 * (q ** 3))
        ham_fn = lambda q, p: 0.5 * p * p + k_half * q * q + c4 * (q ** 4)
        potential = Binary(
            "+",
            Binary("*", Const(k_half), Unary("sq", q_var)),
            Binary("*", Const(c4), Binary("^", q_var, Const(4.0))),
        )

    n_total = 256
    qs, ps = _integrate_yoshida4(q0, p0, dt_step, n_total, force_fn)
    e0 = ham_fn(qs[0], ps[0])
    max_energy_drift = max(abs(ham_fn(q, p) - e0) for q, p in zip(qs, ps))
    assert max_energy_drift < 1e-3, f"Symplectic energy drift exceeded threshold: {max_energy_drift}"

    # Verify finite-difference ODE residual: q_tt == F(q)
    resids: List[float] = []
    acc_samples: List[float] = []
    for i in range(1, n_total - 1):
        q_tt = (qs[i + 1] - 2.0 * qs[i] + qs[i - 1]) / (dt_step * dt_step)
        f_val = force_fn(qs[i])
        resids.append(q_tt - f_val)
        acc_samples.append(f_val)
    rel_resid = _rmse(resids) / max(_rmse(acc_samples), 1e-9)
    assert rel_resid < 0.05, f"ODE FD residual too large for {system}: {rel_resid}"

    ham_expr = quantize_expr(simplify(Binary("+", kinetic, potential)), tokenizer)
    prefix_tokens = ham_expr.to_prefix()
    task = "<TASK:LAGRANGIAN>"
    token_ids = tokenizer.encode_prefix(prefix_tokens, task=task)
    assert len(token_ids) <= MAX_TOKEN_LEN and verify_grammar_sequence(token_ids, tokenizer)

    stride = max(1, n_total // num_points)
    points = [[round(qs[i * stride], 5), round(ps[i * stride], 5)] for i in range(num_points)]
    raster = rasterize_phase_trajectory(qs, ps, size=raster_size)

    return {
        "id": f"ode_{system}_{sample_idx:06d}",
        "sample_type": system,
        "family": system,
        "task": task,
        "governing_lhs": "H(q,p)",
        "expression_infix": f"H(q, p) = {ham_expr.to_infix()}",
        "prefix_tokens": prefix_tokens,
        "token_ids": token_ids,
        "points": points,
        "raster_u8_b64": encode_raster_u8(raster),
        "raster_shape": [raster_size, raster_size],
        "foundpde_features": {
            "dt": dt_step,
            "initial_energy": round(e0, 6),
            "max_symplectic_energy_drift": round(max_energy_drift, 9),
            "fd_relative_residual": round(rel_resid, 6),
            "q_spectral_dft": compute_dft_top_features(qs, top_k=6),
        },
        "verified": True,
    }


# ---------------------------------------------------------------------------
# Sharded Dataset Generator + Smoke Test
# ---------------------------------------------------------------------------


PHYSICS_SYSTEMS = (
    "pde_heat",
    "pde_wave",
    "pde_burgers",
    "nonlinear_pendulum",
    "harmonic_oscillator",
    "anharmonic_oscillator",
)


def generate_pde_dataset(
    vault: CartesianVault,
    dataset_id: str = "physics_pde_v0_nano",
    num_samples: int = 600,
    shard_size: int = 200,
    seed: int = 2026,
    num_points: int = DEFAULT_NUM_POINTS,
    raster_size: int = DEFAULT_RASTER_SIZE,
) -> Dict[str, Any]:
    rng = random.Random(seed)
    tokenizer = CartesianMathTokenizer()
    dataset_dir = vault.root / "datasets" / dataset_id
    dataset_dir.mkdir(parents=True, exist_ok=True)

    counts: Dict[str, int] = {name: 0 for name in PHYSICS_SYSTEMS}
    shard_meta: List[Dict[str, Any]] = []
    num_shards = max(1, math.ceil(num_samples / shard_size))
    cursor = 0
    rejected_attempts = 0
    max_attempts = 32

    for shard_idx in range(num_shards):
        count_this = min(shard_size, num_samples - cursor)
        if count_this <= 0:
            break
        shard_name = f"shard_{shard_idx:05d}.jsonl.gz"
        shard_path = dataset_dir / shard_name
        tmp_path = dataset_dir / f".{shard_name}.tmp"
        try:
            with gzip.open(tmp_path, "wt", encoding="utf-8", compresslevel=6) as gz:
                for _ in range(count_this):
                    sys_name = PHYSICS_SYSTEMS[cursor % len(PHYSICS_SYSTEMS)]
                    rec: Optional[Dict[str, Any]] = None
                    last_err: Optional[Exception] = None
                    for _attempt in range(max_attempts):
                        try:
                            if sys_name == "pde_heat":
                                rec = generate_heat_pde_sample(cursor, rng, tokenizer, num_points, raster_size)
                            elif sys_name == "pde_wave":
                                rec = generate_wave_pde_sample(cursor, rng, tokenizer, num_points, raster_size)
                            elif sys_name == "pde_burgers":
                                rec = generate_burgers_pde_sample(cursor, rng, tokenizer, num_points, raster_size)
                            else:
                                rec = generate_hamiltonian_ode_sample(
                                    cursor, rng, tokenizer, sys_name, num_points, raster_size
                                )
                            break
                        except (AssertionError, ValueError, ZeroDivisionError, OverflowError) as exc:
                            rejected_attempts += 1
                            last_err = exc
                    if rec is None:
                        raise RuntimeError(
                            f"Failed to generate verified {sys_name} sample at cursor={cursor} "
                            f"after {max_attempts} attempts: {last_err}"
                        )
                    gz.write(json.dumps(rec, separators=(",", ":")) + "\n")
                    counts[sys_name] += 1
                    cursor += 1
            os.replace(tmp_path, shard_path)
        finally:
            if tmp_path.exists():
                tmp_path.unlink()

        shard_meta.append(
            {
                "filename": shard_name,
                "num_samples": count_this,
                "size_bytes": shard_path.stat().st_size,
                "sha256": sha256_file(shard_path),
            }
        )

    manifest: Dict[str, Any] = {
        "dataset_id": dataset_id,
        "generator_version": PDE_GENERATOR_VERSION,
        "created_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "seed": seed,
        "vocab_size": tokenizer.vocab_size,
        "num_points_per_sample": num_points,
        "raster_resolution": raster_size,
        "total_samples": cursor,
        "rejected_attempts": rejected_attempts,
        "system_counts": counts,
        "shards": shard_meta,
    }
    vault.write_json_atomic(dataset_dir / "manifest.json", manifest)
    return manifest


def run_smoke_test() -> None:
    tokenizer = CartesianMathTokenizer()
    with tempfile.TemporaryDirectory(prefix="cartesian_pde_data_") as tmpdir:
        vault = CartesianVault(root=tmpdir)
        manifest = generate_pde_dataset(
            vault=vault,
            dataset_id="pde_smoke_60",
            num_samples=60,
            shard_size=25,
            seed=2026,
        )
        assert manifest["total_samples"] == 60
        dataset_dir = vault.root / "datasets" / "pde_smoke_60"

        checked = 0
        max_fd_resid = 0.0
        max_symp_drift = 0.0
        for rec in iter_dataset_records(dataset_dir, verify_checksums=True):
            checked += 1
            re_enc = tokenizer.encode_prefix(rec["prefix_tokens"], task=rec["task"])
            assert re_enc == rec["token_ids"], f"Token roundtrip mismatch on {rec['id']}"
            assert verify_grammar_sequence(re_enc, tokenizer), f"Grammar mask rejected {rec['id']}"
            parsed = parse_prefix_ids(re_enc, tokenizer)
            assert parsed.to_prefix(), f"Empty AST on {rec['id']}"

            feats = rec["foundpde_features"]
            fd_r = float(feats["fd_relative_residual"])
            assert fd_r < 0.05, f"FD residual too high on {rec['id']}: {fd_r}"
            max_fd_resid = max(max_fd_resid, fd_r)
            if "max_symplectic_energy_drift" in feats:
                max_symp_drift = max(max_symp_drift, float(feats["max_symplectic_energy_drift"]))

            assert len(rec["points"]) == DEFAULT_NUM_POINTS
            raster = decode_raster_u8(rec["raster_u8_b64"], DEFAULT_RASTER_SIZE)
            assert len(raster) == DEFAULT_RASTER_SIZE and len(raster[0]) == DEFAULT_RASTER_SIZE

        assert checked == 60
        backend = f"NumPy {np.__version__}" if np is not None else "Pure Python"
        print(
            f"[Implicate PDE Data Factory] SMOKE-TEST OK ({backend}) — "
            f"60/60 samples verified across 6 PDE/Hamiltonian systems, "
            f"syntax_validity=100.0%, max_fd_rel_residual={max_fd_resid:.5f}, "
            f"max_symplectic_drift={max_symp_drift:.2e}, sha256=VERIFIED"
        )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Physics corpus v0 behind the released checkpoints (see the module docstring for its known defect)."
    )
    parser.add_argument("--smoke-test", action="store_true", help="Run 60-sample verified PDE/ODE smoke test.")
    parser.add_argument("--dataset-id", default="physics_pde_v0_nano", help="Dataset identifier in vault.")
    parser.add_argument("--num-samples", type=int, default=600, help="Number of verified PDE/ODE samples.")
    parser.add_argument("--shard-size", type=int, default=200, help="Samples per compressed .jsonl.gz shard.")
    parser.add_argument("--seed", type=int, default=2026, help="Deterministic RNG seed.")
    parser.add_argument("--vault-root", default=None, help="Optional vault root override.")
    parser.add_argument(
        "--identifiable", action="store_true",
        help="Generate the corrected corpus of physics_data.py (3-column points, fixed time windows) instead.",
    )
    args = parser.parse_args(argv)

    if args.identifiable:
        from cartesian_ai import physics_data  # imported here: the workstation bundle ships without it

        forwarded = ["--dataset-id", args.dataset_id, "--num-samples", str(args.num_samples),
                     "--shard-size", str(args.shard_size), "--seed", str(args.seed)]
        forwarded += ["--vault-root", args.vault_root] if args.vault_root else []
        return physics_data.main(["--smoke-test"] if args.smoke_test else forwarded)
    if args.smoke_test:
        run_smoke_test()
        return 0
    print(
        "[Implicate PDE Data Factory] WARNING: heat and wave coefficients are not identifiable from this corpus "
        "(see the module docstring); use --identifiable for new training runs.",
        file=sys.stderr,
    )

    vault = CartesianVault(root=args.vault_root)
    manifest = generate_pde_dataset(
        vault=vault,
        dataset_id=args.dataset_id,
        num_samples=args.num_samples,
        shard_size=args.shard_size,
        seed=args.seed,
    )
    print(
        f"[Implicate PDE Data Factory] Generated {manifest['total_samples']} verified PDE/ODE samples "
        f"into {vault.root / 'datasets' / args.dataset_id} ({manifest['system_counts']})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
