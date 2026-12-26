"""Cartesian-SR-Bench: constant refinement from the true structure on 24 problems.

This is NOT a symbolic-regression, discovery or closed-loop neural result. For each problem the
harness takes the TRUE expression, moves its constants by about 25%, and measures whether damped
Levenberg-Marquardt brings them back. No network is involved and no structure is searched for. It
tests the refinement step and the grammar encoding of the 24 targets, nothing more. For a run in
which a trained network sees only the observations, use `evaluate.py --sr-bench`; for a structure
search without a network, use `structure_search.py`.

Tracks:
  - Track 1 (8 problems): one-variable physics formulas (`<TASK:DATA_REG>`)
  - Track 2 (8 problems): implicit curves F(x, y) = 0 (`<TASK:IMPLICIT_2D>`)
  - Track 3 (8 problems): PDEs and Hamiltonians (`<TASK:PDE_DISCOVER>`, `<TASK:LAGRANGIAN>`),
    regressed on exact derivatives and energies, not on observed fields

Results go to `benchmarks/results/closed_loop_eval.json`. The exit status is 1 when fewer than
`--min-recovery` problems are recovered (default: all) or a target fails the grammar check.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import platform
import random
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

_THIS_DIR = Path(__file__).resolve().parent
_RESEARCH_AI_ROOT = _THIS_DIR.parent
_REPO_ROOT = _RESEARCH_AI_ROOT.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai.data_factory import (  # noqa: E402
    parse_prefix_ids,
    quantize_const,
    verify_grammar_sequence,
)
from cartesian_ai.pde_data import _integrate_yoshida4  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402


DEFAULT_BENCH_PATH = _REPO_ROOT / "benchmarks" / "cartesian_sr_bench.json"
DEFAULT_RESULTS_PATH = _REPO_ROOT / "benchmarks" / "results" / "closed_loop_eval.json"


# ---------------------------------------------------------------------------
# Curated 24-Problem Suite Specification (`cartesian_sr_bench.json`)
# ---------------------------------------------------------------------------


def build_benchmark_spec(tokenizer: CartesianMathTokenizer) -> Dict[str, Any]:
    """Construct the 24-problem benchmark specification."""

    def _q(v: float) -> float:
        return quantize_const(v, tokenizer)

    def _num(v: float) -> str:
        qv = _q(v)
        if abs(qv) < 1e-9:
            return "INT:0"
        if abs(qv - round(qv)) < 1e-6 and -16 <= int(round(qv)) <= 16:
            return f"INT:{int(round(qv))}"
        return f"NUM:{qv:.6g}"

    problems: List[Dict[str, Any]] = [
        # ---- Track 1: 8 Classical Physics & Feynman Formulas ----
        {
            "id": "phys_01_kinetic_energy",
            "track": "classical_physics",
            "name": "Kinetic Energy E_k = 0.5*m*v^2",
            "task": "<TASK:DATA_REG>",
            "infix": "1.25 * x^2",
            "template_prefix": ["OP:*", "VAR:c0", "OP:sq", "VAR:x"],
            "true_params": [_q(1.25)],
            "domain": [-3.0, 3.0],
        },
        {
            "id": "phys_02_harmonic_potential",
            "track": "classical_physics",
            "name": "Displaced Harmonic Potential V = 0.5*k*(x - x0)^2",
            "task": "<TASK:DATA_REG>",
            "infix": "1.75 * (x - 0.6)^2",
            "template_prefix": ["OP:*", "VAR:c0", "OP:sq", "OP:-", "VAR:x", "VAR:c1"],
            "true_params": [_q(1.75), _q(0.6)],
            "domain": [-2.5, 3.5],
        },
        {
            "id": "phys_03_coulomb_potential",
            "track": "classical_physics",
            "name": "Softened Coulomb Potential V = k / sqrt(x^2 + a^2)",
            "task": "<TASK:DATA_REG>",
            "infix": "3.2 / sqrt(x^2 + 0.8)",
            "template_prefix": ["OP:/", "VAR:c0", "OP:sqrt", "OP:+", "OP:sq", "VAR:x", "VAR:c1"],
            "true_params": [_q(3.2), _q(0.8)],
            "domain": [-3.5, 3.5],
        },
        {
            "id": "phys_04_damped_oscillation",
            "track": "classical_physics",
            "name": "Damped Harmonic Oscillation A*exp(-g*t)*cos(w*t)",
            "task": "<TASK:DATA_REG>",
            "infix": "2.4 * exp(-0.45 * x) * cos(2.1 * x)",
            "template_prefix": [
                "OP:*",
                "OP:*",
                "VAR:c0",
                "OP:exp",
                "OP:neg",
                "OP:*",
                "VAR:c1",
                "VAR:x",
                "OP:cos",
                "OP:*",
                "VAR:c2",
                "VAR:x",
            ],
            "true_params": [_q(2.4), _q(0.45), _q(2.1)],
            "domain": [0.1, 4.0],
        },
        {
            "id": "phys_05_lorentz_gamma",
            "track": "classical_physics",
            "name": "Relativistic Lorentz Factor 1 / sqrt(1 - (v/c)^2)",
            "task": "<TASK:DATA_REG>",
            "infix": "1 / sqrt(1 - 0.8 * x^2)",
            "template_prefix": [
                "OP:/",
                "INT:1",
                "OP:sqrt",
                "OP:-",
                "INT:1",
                "OP:*",
                "VAR:c0",
                "OP:sq",
                "VAR:x",
            ],
            "true_params": [_q(0.8)],
            "domain": [-0.9, 0.9],
        },
        {
            "id": "phys_06_gaussian_packet",
            "track": "classical_physics",
            "name": "Gaussian Wavepacket A*exp(-b*(x - x0)^2)",
            "task": "<TASK:DATA_REG>",
            "infix": "2.2 * exp(-0.75 * (x - (-0.5))^2)",
            "template_prefix": [
                "OP:*",
                "VAR:c0",
                "OP:exp",
                "OP:neg",
                "OP:*",
                "VAR:c1",
                "OP:sq",
                "OP:-",
                "VAR:x",
                "VAR:c2",
            ],
            "true_params": [_q(2.2), _q(0.75), _q(-0.5)],
            "domain": [-3.0, 2.5],
        },
        {
            "id": "phys_07_planck_radiance",
            "track": "classical_physics",
            "name": "Planck Blackbody Radiance a*x^3 / (exp(b*x) - 1)",
            "task": "<TASK:DATA_REG>",
            "infix": "(2.5 * x^3) / (exp(1.2 * x) - 1)",
            "template_prefix": [
                "OP:/",
                "OP:*",
                "VAR:c0",
                "OP:^",
                "VAR:x",
                "INT:3",
                "OP:-",
                "OP:exp",
                "OP:*",
                "VAR:c1",
                "VAR:x",
                "INT:1",
            ],
            "true_params": [_q(2.5), _q(1.2)],
            "domain": [0.4, 4.5],
        },
        {
            "id": "phys_08_hooke_anharmonic",
            "track": "classical_physics",
            "name": "Anharmonic Hooke Restoring Force -(k*x + a*x^3)",
            "task": "<TASK:DATA_REG>",
            "infix": "-(2.6 * x + 0.35 * x^3)",
            "template_prefix": [
                "OP:neg",
                "OP:+",
                "OP:*",
                "VAR:c0",
                "VAR:x",
                "OP:*",
                "VAR:c1",
                "OP:^",
                "VAR:x",
                "INT:3",
            ],
            "true_params": [_q(2.6), _q(0.35)],
            "domain": [-2.5, 2.5],
        },
        # ---- Track 2: 8 Implicit 2D Curves F(x, y) = 0 ----
        {
            "id": "imp_01_double_root_circle",
            "track": "implicit_2d",
            "name": "Zero-Sign-Change Double-Root Circle (x^2 + y^2 - 9)^2 = 0",
            "task": "<TASK:IMPLICIT_2D>",
            "infix": "(x^2 + y^2 - 9)^2 = 0",
            "template_prefix": ["OP:sq", "OP:-", "OP:+", "OP:sq", "VAR:x", "OP:sq", "VAR:y", "VAR:c0"],
            "true_params": [_q(9.0)],
            "domain": [-3.5, 3.5],
        },
        {
            "id": "imp_02_bernoulli_lemniscate",
            "track": "implicit_2d",
            "name": "Bernoulli Lemniscate (x^2 + y^2)^2 - 8*(x^2 - y^2) = 0",
            "task": "<TASK:IMPLICIT_2D>",
            "infix": "(x^2 + y^2)^2 - 8 * (x^2 - y^2) = 0",
            "template_prefix": [
                "OP:-",
                "OP:sq",
                "OP:+",
                "OP:sq",
                "VAR:x",
                "OP:sq",
                "VAR:y",
                "OP:*",
                "VAR:c0",
                "OP:-",
                "OP:sq",
                "VAR:x",
                "OP:sq",
                "VAR:y",
            ],
            "true_params": [_q(8.0)],
            "domain": [-3.2, 3.2],
        },
        {
            "id": "imp_03_ellipse",
            "track": "implicit_2d",
            "name": "Canonical Ellipse 0.25*x^2 + 0.64*y^2 - 1 = 0",
            "task": "<TASK:IMPLICIT_2D>",
            "infix": "0.25 * x^2 + 0.64 * y^2 - 1 = 0",
            "template_prefix": [
                "OP:-",
                "OP:+",
                "OP:*",
                "VAR:c0",
                "OP:sq",
                "VAR:x",
                "OP:*",
                "VAR:c1",
                "OP:sq",
                "VAR:y",
                "INT:1",
            ],
            "true_params": [_q(0.25), _q(0.64)],
            "domain": [-2.5, 2.5],
        },
        {
            "id": "imp_04_hyperbola",
            "track": "implicit_2d",
            "name": "Hyperbola 0.5*x^2 - 0.8*y^2 - 1 = 0",
            "task": "<TASK:IMPLICIT_2D>",
            "infix": "0.5 * x^2 - 0.8 * y^2 - 1 = 0",
            "template_prefix": [
                "OP:-",
                "OP:-",
                "OP:*",
                "VAR:c0",
                "OP:sq",
                "VAR:x",
                "OP:*",
                "VAR:c1",
                "OP:sq",
                "VAR:y",
                "INT:1",
            ],
            "true_params": [_q(0.5), _q(0.8)],
            "domain": [-3.5, 3.5],
        },
        {
            "id": "imp_05_folium_descartes",
            "track": "implicit_2d",
            "name": "Folium of Descartes x^3 + y^3 - 3*x*y = 0",
            "task": "<TASK:IMPLICIT_2D>",
            "infix": "x^3 + y^3 - 3 * x * y = 0",
            "template_prefix": [
                "OP:-",
                "OP:+",
                "OP:^",
                "VAR:x",
                "INT:3",
                "OP:^",
                "VAR:y",
                "INT:3",
                "OP:*",
                "VAR:c0",
                "OP:*",
                "VAR:x",
                "VAR:y",
            ],
            "true_params": [_q(3.0)],
            "domain": [-2.5, 2.5],
        },
        {
            "id": "imp_06_elliptic_curve",
            "track": "implicit_2d",
            "name": "Weierstrass Elliptic Curve y^2 - (x^3 - 2*x + 1.5) = 0",
            "task": "<TASK:IMPLICIT_2D>",
            "infix": "y^2 - (x^3 + (-2)*x + 1.5) = 0",
            "template_prefix": [
                "OP:-",
                "OP:sq",
                "VAR:y",
                "OP:+",
                "OP:+",
                "OP:^",
                "VAR:x",
                "INT:3",
                "OP:*",
                "VAR:c0",
                "VAR:x",
                "VAR:c1",
            ],
            "true_params": [_q(-2.0), _q(1.5)],
            "domain": [-2.2, 2.5],
        },
        {
            "id": "imp_07_trig_contour",
            "track": "implicit_2d",
            "name": "Periodic Trig Contour sin(1.2*x) + cos(1.5*y) - 0.35 = 0",
            "task": "<TASK:IMPLICIT_2D>",
            "infix": "sin(1.2 * x) + cos(1.5 * y) - 0.35 = 0",
            "template_prefix": [
                "OP:-",
                "OP:+",
                "OP:sin",
                "OP:*",
                "VAR:c0",
                "VAR:x",
                "OP:cos",
                "OP:*",
                "VAR:c1",
                "VAR:y",
                "VAR:c2",
            ],
            "true_params": [_q(1.2), _q(1.5), _q(0.35)],
            "domain": [-2.5, 2.5],
        },
        {
            "id": "imp_08_hyperbolic_sine_web",
            "track": "implicit_2d",
            "name": "Hyperbolic Sine Contour sin(0.8*x*y) - 0.25 = 0",
            "task": "<TASK:IMPLICIT_2D>",
            "infix": "sin(0.8 * x * y) - 0.25 = 0",
            "template_prefix": [
                "OP:-",
                "OP:sin",
                "OP:*",
                "VAR:c0",
                "OP:*",
                "VAR:x",
                "VAR:y",
                "VAR:c1",
            ],
            "true_params": [_q(0.8), _q(0.25)],
            "domain": [-2.5, 2.5],
        },
        # ---- Track 3: 8 Differential PDEs & Hamiltonian Physics Laws ----
        {
            "id": "law_01_heat_pde",
            "track": "differential_physics",
            "name": "1D Heat Diffusion PDE u_t = 0.65 * u_xx",
            "task": "<TASK:PDE_DISCOVER>",
            "infix": "u_t = 0.65 * diff_x(diff_x(y))",
            "template_prefix": ["OP:*", "VAR:c0", "OP:diff_x", "OP:diff_x", "VAR:y"],
            "true_params": [_q(0.65)],
            "law_kind": "heat_pde",
        },
        {
            "id": "law_02_wave_pde",
            "track": "differential_physics",
            "name": "1D Linear Wave PDE u_tt = 2.25 * u_xx",
            "task": "<TASK:PDE_DISCOVER>",
            "infix": "u_tt = 2.25 * diff_x(diff_x(y))",
            "template_prefix": ["OP:*", "VAR:c0", "OP:diff_x", "OP:diff_x", "VAR:y"],
            "true_params": [_q(2.25)],
            "law_kind": "wave_pde",
        },
        {
            "id": "law_03_burgers_pde",
            "track": "differential_physics",
            "name": "1D Viscous Burgers PDE u_t = 0.45*u_xx - 1.0*u*u_x",
            "task": "<TASK:PDE_DISCOVER>",
            "infix": "u_t = 0.45 * diff_x(diff_x(y)) - 1.0 * y * diff_x(y)",
            "template_prefix": [
                "OP:-",
                "OP:*",
                "VAR:c0",
                "OP:diff_x",
                "OP:diff_x",
                "VAR:y",
                "OP:*",
                "VAR:c1",
                "OP:*",
                "VAR:y",
                "OP:diff_x",
                "VAR:y",
            ],
            "true_params": [_q(0.45), _q(1.0)],
            "law_kind": "burgers_pde",
        },
        {
            "id": "law_04_klein_gordon_pde",
            "track": "differential_physics",
            "name": "1D Klein-Gordon PDE u_tt = 1.8*u_xx - 1.2*u",
            "task": "<TASK:PDE_DISCOVER>",
            "infix": "u_tt = 1.8 * diff_x(diff_x(y)) - 1.2 * y",
            "template_prefix": [
                "OP:-",
                "OP:*",
                "VAR:c0",
                "OP:diff_x",
                "OP:diff_x",
                "VAR:y",
                "OP:*",
                "VAR:c1",
                "VAR:y",
            ],
            "true_params": [_q(1.8), _q(1.2)],
            "law_kind": "klein_gordon_pde",
        },
        {
            "id": "law_05_pendulum_hamiltonian",
            "track": "differential_physics",
            "name": "Nonlinear Pendulum Hamiltonian H = 0.5*p^2 + 9.81*(1 - cos(q))",
            "task": "<TASK:LAGRANGIAN>",
            "infix": "0.5 * p^2 + 9.81 * (1 - cos(q))",
            "template_prefix": [
                "OP:+",
                "OP:*",
                "NUM:0.5",
                "OP:sq",
                "VAR:p",
                "OP:*",
                "VAR:c0",
                "OP:-",
                "INT:1",
                "OP:cos",
                "VAR:q",
            ],
            "true_params": [_q(9.81)],
            "law_kind": "pendulum_hamiltonian",
        },
        {
            "id": "law_06_harmonic_hamiltonian",
            "track": "differential_physics",
            "name": "Harmonic Oscillator Hamiltonian H = 0.5*p^2 + 2.5*q^2",
            "task": "<TASK:LAGRANGIAN>",
            "infix": "0.5 * p^2 + 2.5 * q^2",
            "template_prefix": [
                "OP:+",
                "OP:*",
                "NUM:0.5",
                "OP:sq",
                "VAR:p",
                "OP:*",
                "VAR:c0",
                "OP:sq",
                "VAR:q",
            ],
            "true_params": [_q(2.5)],
            "law_kind": "harmonic_hamiltonian",
        },
        {
            "id": "law_07_duffing_hamiltonian",
            "track": "differential_physics",
            "name": "Anharmonic Duffing Hamiltonian H = 0.5*p^2 + 1.5*q^2 + 0.6*q^4",
            "task": "<TASK:LAGRANGIAN>",
            "infix": "0.5 * p^2 + 1.5 * q^2 + 0.6 * q^4",
            "template_prefix": [
                "OP:+",
                "OP:*",
                "NUM:0.5",
                "OP:sq",
                "VAR:p",
                "OP:+",
                "OP:*",
                "VAR:c0",
                "OP:sq",
                "VAR:q",
                "OP:*",
                "VAR:c1",
                "OP:^",
                "VAR:q",
                "INT:4",
            ],
            "true_params": [_q(1.5), _q(0.6)],
            "law_kind": "duffing_hamiltonian",
        },
        {
            "id": "law_08_kepler_effective_potential",
            "track": "differential_physics",
            "name": "Kepler Effective Radial Potential V_eff(r) = -4.0/r + 1.8/r^2",
            "task": "<TASK:LAGRANGIAN>",
            "infix": "-(4.0 / x) + 1.8 / x^2",
            "template_prefix": [
                "OP:+",
                "OP:neg",
                "OP:/",
                "VAR:c0",
                "VAR:x",
                "OP:/",
                "VAR:c1",
                "OP:sq",
                "VAR:x",
            ],
            "true_params": [_q(4.0), _q(1.8)],
            "law_kind": "kepler_potential",
            "domain": [0.5, 5.0],
        },
    ]

    # Instantiate concrete ground-truth prefix tokens & verify every problem!
    for prob in problems:
        gt_prefix: List[str] = []
        for tok in prob["template_prefix"]:
            if tok.startswith("VAR:c") and len(tok) == 6 and tok[5].isdigit():
                idx = int(tok[5])
                gt_prefix.append(_num(prob["true_params"][idx]))
            else:
                gt_prefix.append(tok)
        prob["ground_truth_prefix"] = gt_prefix
        tids = tokenizer.encode_prefix(gt_prefix, task=prob["task"])
        assert verify_grammar_sequence(tids, tokenizer), f"Grammar rejected benchmark problem {prob['id']}"
        prob["ground_truth_token_count"] = len(tids)

    return {
        "benchmark_name": "Cartesian-SR-Bench",
        "version": "1.0.0",
        "description": (
            "24 problems with known structure and constants: one-variable physics formulas, "
            "implicit 2D curves (including one without sign change), and PDE/Hamiltonian laws."
        ),
        "vocab_size": tokenizer.vocab_size,
        "num_problems": len(problems),
        "track_counts": {
            "classical_physics": sum(1 for p in problems if p["track"] == "classical_physics"),
            "implicit_2d": sum(1 for p in problems if p["track"] == "implicit_2d"),
            "differential_physics": sum(1 for p in problems if p["track"] == "differential_physics"),
        },
        "problems": problems,
    }


# ---------------------------------------------------------------------------
# Generic Parameterized Prefix AST Evaluator & Damped Levenberg-Marquardt
# ---------------------------------------------------------------------------


def eval_template_prefix(tokens: Sequence[str], env: Dict[str, float]) -> float:
    """Evaluate a prefix token sequence directly against variable bindings in `env`."""
    pos = 0

    def _rec() -> float:
        nonlocal pos
        tok = tokens[pos]
        pos += 1
        if tok.startswith("VAR:"):
            return env[tok[4:]]
        if tok.startswith("INT:"):
            return float(int(tok[4:]))
        if tok.startswith("NUM:"):
            return float(tok[4:])
        if tok.startswith("OP:"):
            op = tok[3:]
            if op == "neg":
                return -_rec()
            if op == "sin":
                return math.sin(_rec())
            if op == "cos":
                return math.cos(_rec())
            if op == "exp":
                return math.exp(max(-50.0, min(50.0, _rec())))
            if op == "ln":
                return math.log(max(1e-12, _rec()))
            if op == "sqrt":
                return math.sqrt(max(0.0, _rec()))
            if op == "abs":
                return abs(_rec())
            if op == "sq":
                u = _rec()
                return u * u
            if op == "+":
                return _rec() + _rec()
            if op == "-":
                return _rec() - _rec()
            if op == "*":
                return _rec() * _rec()
            if op == "/":
                a = _rec()
                b = _rec()
                return a / (b if abs(b) > 1e-12 else 1e-12)
            if op == "^":
                a = _rec()
                b = _rec()
                return a ** b
        raise ValueError(f"Unsupported token in template eval: {tok}")

    return _rec()


def _solve_linear(A: List[List[float]], b: List[float]) -> Optional[List[float]]:
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for col in range(n):
        piv_row = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv_row][col]) < 1e-14:
            return None
        if piv_row != col:
            M[col], M[piv_row] = M[piv_row], M[col]
        piv = M[col][col]
        for r in range(col + 1, n):
            factor = M[r][col] / piv
            for c in range(col, n + 1):
                M[r][c] -= factor * M[col][c]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        s = M[r][n] - sum(M[r][c] * x[c] for c in range(r + 1, n))
        x[r] = s / M[r][r]
    return x


def levenberg_marquardt(
    residual_fn: Callable[[List[float]], List[float]],
    p_init: Sequence[float],
    max_iters: int = 80,
    tol: float = 1e-22,
) -> Tuple[List[float], int]:
    """Damped Levenberg-Marquardt nonlinear least-squares constant refiner."""
    p = list(p_init)
    m = len(p)
    lam = 1e-3
    eps = 1e-6

    r = residual_fn(p)
    cost = 0.5 * sum(v * v for v in r)
    if cost < tol:
        return p, 0

    iters = 0
    for it in range(1, max_iters + 1):
        iters = it
        n = len(r)
        # Central finite-difference Jacobian J[i][j] = dr_i / dp_j
        J: List[List[float]] = [[0.0] * m for _ in range(n)]
        for j in range(m):
            h = eps * max(1.0, abs(p[j]))
            p_plus = p[:]
            p_minus = p[:]
            p_plus[j] += h
            p_minus[j] -= h
            r_plus = residual_fn(p_plus)
            r_minus = residual_fn(p_minus)
            inv_2h = 0.5 / h
            for i in range(n):
                J[i][j] = (r_plus[i] - r_minus[i]) * inv_2h

        # Normal equations: (J^T J + lam * diag) delta = -J^T r
        JTJ = [[0.0] * m for _ in range(m)]
        JTr = [0.0] * m
        for i in range(n):
            ri = r[i]
            ji = J[i]
            for a in range(m):
                JTr[a] -= ji[a] * ri
                for b in range(m):
                    JTJ[a][b] += ji[a] * ji[b]

        accepted = False
        for _ in range(12):
            A = [row[:] for row in JTJ]
            for j in range(m):
                A[j][j] += lam * max(1.0, JTJ[j][j])
            delta = _solve_linear(A, JTr)
            if delta is None:
                lam *= 10.0
                continue
            cand = [p[j] + delta[j] for j in range(m)]
            try:
                r_cand = residual_fn(cand)
            except (ValueError, OverflowError, ZeroDivisionError):
                lam *= 10.0
                continue
            if not all(math.isfinite(v) for v in r_cand):
                lam *= 10.0
                continue
            cost_cand = 0.5 * sum(v * v for v in r_cand)
            if cost_cand < cost:
                improv = cost - cost_cand
                p = cand
                r = r_cand
                cost = cost_cand
                lam = max(1e-9, lam * 0.3)
                accepted = True
                if cost < tol or improv < 1e-24:
                    return p, iters
                break
            lam = min(1e8, lam * 5.0)
        if not accepted:
            break
    return p, iters


# ---------------------------------------------------------------------------
# Per-Track Observation Generation & Evaluation
# ---------------------------------------------------------------------------


def _sample_implicit_roots(prob: Dict[str, Any], rng: random.Random, n_pts: int = 48) -> List[Tuple[float, float]]:
    """Sample verified zero-level-set points F(x, y) = 0 for Track 2 implicit problems."""
    pid = prob["id"]
    params = prob["true_params"]
    pts: List[Tuple[float, float]] = []

    if pid == "imp_01_double_root_circle":
        rad = math.sqrt(params[0])
        for i in range(n_pts):
            th = 2.0 * math.pi * i / n_pts + 0.03
            pts.append((rad * math.cos(th), rad * math.sin(th)))
    elif pid == "imp_02_bernoulli_lemniscate":
        a = params[0]
        for i in range(n_pts):
            # Avoid exact origin (theta = +-pi/4) so points span the figure-8 lobes cleanly
            th = -0.68 + 1.36 * (i / max(1, n_pts - 1))
            if i % 2 == 1:
                th += math.pi
            r2 = a * math.cos(2.0 * th)
            if r2 > 1e-6:
                r = math.sqrt(r2)
                pts.append((r * math.cos(th), r * math.sin(th)))
    elif pid == "imp_03_ellipse":
        rx, ry = 1.0 / math.sqrt(params[0]), 1.0 / math.sqrt(params[1])
        for i in range(n_pts):
            th = 2.0 * math.pi * i / n_pts + 0.05
            pts.append((rx * math.cos(th), ry * math.sin(th)))
    elif pid == "imp_04_hyperbola":
        rx, ry = 1.0 / math.sqrt(params[0]), 1.0 / math.sqrt(params[1])
        for i in range(n_pts):
            t = -1.4 + 2.8 * (i / max(1, n_pts - 1))
            sign = 1.0 if (i % 2 == 0) else -1.0
            pts.append((sign * rx * math.cosh(t), ry * math.sinh(t)))
    elif pid == "imp_05_folium_descartes":
        a = params[0]
        for i in range(n_pts):
            t = -0.75 + 3.2 * (i / max(1, n_pts - 1))
            if abs(1.0 + t ** 3) < 0.25:
                t += 0.35
            denom = 1.0 + t ** 3
            pts.append((a * t / denom, a * t * t / denom))
    elif pid == "imp_06_elliptic_curve":
        c0, c1 = params[0], params[1]
        for i in range(n_pts):
            x = -1.6 + 3.8 * (i / max(1, n_pts - 1))
            rhs = x ** 3 + c0 * x + c1
            if rhs >= 0.0:
                sign = 1.0 if (i % 2 == 0) else -1.0
                pts.append((x, sign * math.sqrt(rhs)))
    elif pid == "imp_07_trig_contour":
        c0, c1, c2 = params[0], params[1], params[2]
        for i in range(n_pts * 2):
            x = -2.2 + 4.4 * (i / max(1, n_pts * 2 - 1))
            val = c2 - math.sin(c0 * x)
            if -0.98 <= val <= 0.98:
                y = (1.0 if (i % 2 == 0) else -1.0) * math.acos(val) / c1
                pts.append((x, y))
                if len(pts) >= n_pts:
                    break
    elif pid == "imp_08_hyperbolic_sine_web":
        c0, c1 = params[0], params[1]
        t1 = math.asin(c1) / c0
        t2 = (math.pi - math.asin(c1)) / c0
        for i in range(n_pts):
            x = 0.6 + 2.4 * (i / max(1, n_pts - 1))
            if i % 2 == 1:
                x = -x
            target = t1 if (i % 4 < 2) else t2
            pts.append((x, target / x))
    else:
        raise ValueError(f"Unknown implicit benchmark id: {pid}")
    return pts


def _make_problem_evaluator(
    prob: Dict[str, Any],
    rng: random.Random,
) -> Tuple[Callable[[List[float]], List[float]], List[float]]:
    """Return `(residual_fn(params), y_targets)` for any of the 24 benchmark problems."""
    track = prob["track"]
    true_p = prob["true_params"]
    tpl = prob["template_prefix"]

    if track == "classical_physics":
        lo, hi = prob["domain"]
        xs = [lo + (hi - lo) * i / 47.0 for i in range(48)]
        y_true = [
            eval_template_prefix(tpl, {"x": x, **{f"c{j}": true_p[j] for j in range(len(true_p))}})
            for x in xs
        ]

        def _res(p: List[float]) -> List[float]:
            p_env = {f"c{j}": p[j] for j in range(len(p))}
            return [eval_template_prefix(tpl, {"x": x, **p_env}) - yt for x, yt in zip(xs, y_true)]

        return _res, y_true

    if track == "implicit_2d":
        pts = _sample_implicit_roots(prob, rng, n_pts=48)
        y_true = [0.0] * len(pts)

        def _res_imp(p: List[float]) -> List[float]:
            p_env = {f"c{j}": p[j] for j in range(len(p))}
            return [eval_template_prefix(tpl, {"x": x, "y": y, **p_env}) for x, y in pts]

        return _res_imp, y_true

    # Track 3: Differential PDEs & Hamiltonian Physics Laws
    kind = prob["law_kind"]
    if kind == "heat_pde":
        D = true_p[0]
        obs: List[Tuple[float, float]] = []
        for i in range(48):
            x = 0.2 + 5.8 * i / 47.0
            t = 0.05 + 0.5 * (i % 6) / 5.0
            e1, e2 = math.exp(-D * t), math.exp(-4.0 * D * t)
            u_xx = -1.2 * e1 * math.sin(x) - 4.0 * 0.7 * e2 * math.cos(2.0 * x)
            u_t = D * u_xx
            obs.append((u_xx, u_t))
        y_true = [ut for _, ut in obs]
        return (lambda p: [p[0] * uxx - ut for uxx, ut in obs]), y_true

    if kind == "wave_pde":
        c2 = true_p[0]
        c = math.sqrt(c2)
        obs = []
        for i in range(48):
            x = 0.15 + 5.9 * i / 47.0
            t = 0.1 + 0.8 * (i % 6) / 5.0
            u_xx = -1.3 * math.sin(x) * math.cos(c * t) - 4.0 * 0.6 * math.sin(2.0 * x) * math.cos(2.0 * c * t)
            u_tt = c2 * u_xx
            obs.append((u_xx, u_tt))
        y_true = [utt for _, utt in obs]
        return (lambda p: [p[0] * uxx - utt for uxx, utt in obs]), y_true

    if kind == "burgers_pde":
        nu, adv = true_p[0], true_p[1]
        amp, speed = 0.8, 0.9
        scale = amp / (2.0 * nu)
        obs3: List[Tuple[float, float, float, float]] = []
        for i in range(48):
            x = -2.2 + 4.4 * i / 47.0
            t = 0.05 + 0.7 * (i % 6) / 5.0
            z = scale * (x - speed * t)
            th = math.tanh(z)
            sech2 = 1.0 - th * th
            u = speed - amp * th
            u_x = -amp * scale * sech2
            u_xx = 2.0 * amp * scale * scale * sech2 * th
            u_t = nu * u_xx - adv * u * u_x
            obs3.append((u, u_x, u_xx, u_t))
        y_true = [ut for _, _, _, ut in obs3]
        return (lambda p: [p[0] * uxx - p[1] * u * ux - ut for u, ux, uxx, ut in obs3]), y_true

    if kind == "klein_gordon_pde":
        c2, m2 = true_p[0], true_p[1]
        w1 = math.sqrt(c2 * 1.0 + m2)
        w2 = math.sqrt(c2 * 4.0 + m2)
        obs_kg: List[Tuple[float, float, float]] = []
        for i in range(48):
            x = 0.1 + 5.9 * i / 47.0
            t = 0.1 + 1.0 * (i % 6) / 5.0
            u = 1.1 * math.sin(x) * math.cos(w1 * t) + 0.7 * math.cos(2.0 * x) * math.cos(w2 * t)
            u_xx = -1.1 * math.sin(x) * math.cos(w1 * t) - 2.8 * math.cos(2.0 * x) * math.cos(w2 * t)
            u_tt = c2 * u_xx - m2 * u
            obs_kg.append((u, u_xx, u_tt))
        y_true = [utt for _, _, utt in obs_kg]
        return (lambda p: [p[0] * uxx - p[1] * u - utt for u, uxx, utt in obs_kg]), y_true

    if kind in ("pendulum_hamiltonian", "harmonic_hamiltonian", "duffing_hamiltonian"):
        # Multi-shell symplectic Yoshida-4 phase-space observations (q, p) -> H(q, p)
        shells: List[Tuple[float, float, float]] = []
        for shell_idx in range(4):
            q0 = 0.4 + 0.45 * shell_idx
            p0 = 0.3 * (shell_idx - 1)
            if kind == "pendulum_hamiltonian":
                w2 = true_p[0]
                force = lambda q: -w2 * math.sin(q)
                ham = lambda q, p: 0.5 * p * p + w2 * (1.0 - math.cos(q))
            elif kind == "harmonic_hamiltonian":
                k_half = true_p[0]
                force = lambda q: -2.0 * k_half * q
                ham = lambda q, p: 0.5 * p * p + k_half * q * q
            else:
                k_half, c4 = true_p[0], true_p[1]
                force = lambda q: -(2.0 * k_half * q + 4.0 * c4 * (q ** 3))
                ham = lambda q, p: 0.5 * p * p + k_half * q * q + c4 * (q ** 4)
            qs, ps = _integrate_yoshida4(q0, p0, 0.02, 48, force)
            for idx in range(0, 48, 4):
                q, pv = qs[idx], ps[idx]
                shells.append((q, pv, ham(q, pv)))
        y_true = [hv for _, _, hv in shells]

        def _res_ham(p: List[float]) -> List[float]:
            p_env = {f"c{j}": p[j] for j in range(len(p))}
            return [
                eval_template_prefix(tpl, {"q": q, "p": pv, **p_env}) - hv
                for q, pv, hv in shells
            ]

        return _res_ham, y_true

    if kind == "kepler_potential":
        lo, hi = prob["domain"]
        xs = [lo + (hi - lo) * i / 47.0 for i in range(48)]
        y_true = [
            eval_template_prefix(tpl, {"x": x, **{f"c{j}": true_p[j] for j in range(len(true_p))}})
            for x in xs
        ]

        def _res_kep(p: List[float]) -> List[float]:
            p_env = {f"c{j}": p[j] for j in range(len(p))}
            return [eval_template_prefix(tpl, {"x": x, **p_env}) - yt for x, yt in zip(xs, y_true)]

        return _res_kep, y_true

    raise ValueError(f"Unsupported law_kind: {kind}")


def _compute_r2(residuals: Sequence[float], targets: Sequence[float]) -> Optional[float]:
    ss_res = sum(r * r for r in residuals)
    mean_y = sum(targets) / max(1, len(targets))
    ss_tot = sum((y - mean_y) ** 2 for y in targets)
    if ss_tot < 1e-12:
        # Implicit zero-level-set targets are identically 0; report None for R^2 and use RMSE/max_resid.
        return None
    return 1.0 - ss_res / ss_tot


def _rmse(vals: Sequence[float]) -> float:
    return math.sqrt(sum(v * v for v in vals) / max(1, len(vals)))


def run_closed_loop_eval(
    bench_path: Path,
    results_path: Path,
    perturbation_scale: float = 0.25,
    seed: int = 2026,
) -> Dict[str, Any]:
    tokenizer = CartesianMathTokenizer()
    bench = json.loads(bench_path.read_text(encoding="utf-8"))
    rng = random.Random(seed)

    per_problem: List[Dict[str, Any]] = []
    track_buckets: Dict[str, List[Dict[str, Any]]] = {
        "classical_physics": [],
        "implicit_2d": [],
        "differential_physics": [],
    }

    for prob in bench["problems"]:
        # 1. Verify ground-truth grammar conformance & AST parse
        gt_ids = tokenizer.encode_prefix(prob["ground_truth_prefix"], task=prob["task"])
        grammar_ok = verify_grammar_sequence(gt_ids, tokenizer)
        ast_parsed = parse_prefix_ids(gt_ids, tokenizer)
        assert grammar_ok and ast_parsed.to_prefix()

        residual_fn, y_targets = _make_problem_evaluator(prob, rng)
        true_p = list(prob["true_params"])

        # 2. Start from the true structure with constants moved by +-perturbation_scale
        init_p: List[float] = []
        for idx, val in enumerate(true_p):
            sign = 1.0 if ((idx + len(per_problem)) % 2 == 0) else -1.0
            delta = sign * perturbation_scale * max(abs(val), 0.4)
            cand = val + delta
            # Guard Lorentz domain 1 - c0*x^2 > 0 on [-0.9, 0.9]
            if prob["id"] == "phys_05_lorentz_gamma":
                cand = min(0.98, max(0.2, cand))
            if prob["id"] == "phys_03_coulomb_potential" and idx == 1:
                cand = max(0.2, cand)
            init_p.append(round(cand, 5))

        r_before = residual_fn(init_p)
        rmse_before = _rmse(r_before)
        r2_before = _compute_r2(r_before, y_targets)
        param_err_before = max(abs(a - b) for a, b in zip(init_p, true_p))

        # 3. Damped Levenberg-Marquardt constant refinement
        t0 = time.perf_counter()
        p_after, lm_iters = levenberg_marquardt(residual_fn, init_p)
        lm_us = (time.perf_counter() - t0) * 1e6

        r_after = residual_fn(p_after)
        rmse_after = _rmse(r_after)
        max_resid_after = max(abs(v) for v in r_after)
        r2_after = _compute_r2(r_after, y_targets)
        param_err_after = max(abs(a - b) for a, b in zip(p_after, true_p))
        recovered = bool(grammar_ok and param_err_after < 1e-4 and rmse_after < 1e-4)

        row = {
            "id": prob["id"],
            "track": prob["track"],
            "name": prob["name"],
            "task": prob["task"],
            "grammar_valid": grammar_ok,
            "num_params": len(true_p),
            "true_params": true_p,
            "init_params": init_p,
            "refined_params": [round(v, 8) for v in p_after],
            "rmse_before": round(rmse_before, 8),
            "rmse_after": float(f"{rmse_after:.3e}"),
            "max_resid_after": float(f"{max_resid_after:.3e}"),
            "r2_before": round(r2_before, 6) if r2_before is not None else None,
            "r2_after": round(r2_after, 10) if r2_after is not None else None,
            "max_param_err_before": round(param_err_before, 6),
            "max_param_err_after": float(f"{param_err_after:.3e}"),
            "lm_iters": lm_iters,
            "lm_time_us": round(lm_us, 2),
            "exact_recovery": recovered,
        }
        per_problem.append(row)
        track_buckets[prob["track"]].append(row)

    def _summarize(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
        r2_b = [r["r2_before"] for r in rows if r["r2_before"] is not None]
        r2_a = [r["r2_after"] for r in rows if r["r2_after"] is not None]
        return {
            "num_problems": len(rows),
            "grammar_validity_pct": round(100.0 * sum(1 for r in rows if r["grammar_valid"]) / len(rows), 2),
            "exact_recovery_count": sum(1 for r in rows if r["exact_recovery"]),
            "exact_recovery_rate_pct": round(100.0 * sum(1 for r in rows if r["exact_recovery"]) / len(rows), 2),
            "mean_rmse_before": round(statistics.mean(r["rmse_before"] for r in rows), 6),
            "max_rmse_after": float(f"{max(r['rmse_after'] for r in rows):.3e}"),
            "max_param_err_after": float(f"{max(r['max_param_err_after'] for r in rows):.3e}"),
            "mean_r2_before": round(statistics.mean(r2_b), 6) if r2_b else None,
            "mean_r2_after": round(statistics.mean(r2_a), 10) if r2_a else None,
            "mean_lm_iters": round(statistics.mean(r["lm_iters"] for r in rows), 2),
            "mean_lm_time_us": round(statistics.mean(r["lm_time_us"] for r in rows), 2),
        }

    try:
        benchmark_file_label = str(bench_path.resolve().relative_to(_REPO_ROOT.resolve()))
    except ValueError:
        benchmark_file_label = str(bench_path)

    payload: Dict[str, Any] = {
        "benchmark_suite": "Cartesian-SR-Bench: Constant Refinement from the True Structure",
        "evaluation_type": "constant_refinement_from_true_structure",
        "structure_given": True,
        "neural_model": None,
        "benchmark_file": benchmark_file_label,
        "timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "environment": {
            "python_version": platform.python_version(),
            "platform": platform.platform(),
        },
        "perturbation_scale": perturbation_scale,
        "seed": seed,
        "overall": _summarize(per_problem),
        "by_track": {track: _summarize(rows) for track, rows in track_buckets.items()},
        "problems": per_problem,
    }

    results_path.parent.mkdir(parents=True, exist_ok=True)
    results_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Cartesian-SR-Bench: constant refinement from the true structure (no model, no search)."
    )
    parser.add_argument("--bench", type=Path, default=DEFAULT_BENCH_PATH, help="Benchmark JSON path.")
    parser.add_argument("--out", type=Path, default=DEFAULT_RESULTS_PATH, help="Results JSON output path.")
    parser.add_argument("--write-bench", action="store_true", help="Write/regenerate cartesian_sr_bench.json first.")
    parser.add_argument("--perturbation", type=float, default=0.25, help="Initial constant perturbation fraction.")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument(
        "--min-recovery", type=int, default=None,
        help="Exit with status 1 if fewer problems are recovered (default: all of them).",
    )
    args = parser.parse_args(argv)

    tokenizer = CartesianMathTokenizer()
    if args.write_bench or not args.bench.exists():
        spec = build_benchmark_spec(tokenizer)
        args.bench.parent.mkdir(parents=True, exist_ok=True)
        args.bench.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
        print(f"[Cartesian-SR-Bench] Wrote {spec['num_problems']}-problem benchmark -> {args.bench}")

    res = run_closed_loop_eval(args.bench, args.out, perturbation_scale=args.perturbation, seed=args.seed)
    ov = res["overall"]
    required = ov["num_problems"] if args.min_recovery is None else args.min_recovery
    passed = ov["exact_recovery_count"] >= required and ov["grammar_validity_pct"] == 100.0
    print(
        f"[Cartesian-SR-Bench] Constant refinement from the true structure (no model, no search) "
        f"{'OK' if passed else 'FAILED'}: "
        f"{ov['exact_recovery_count']}/{ov['num_problems']} constants recovered (required: {required}), "
        f"grammar_valid={ov['grammar_validity_pct']:.1f}%, "
        f"mean_R2: {ov['mean_r2_before']:.4f} -> {ov['mean_r2_after']:.10f}, "
        f"max_param_err={ov['max_param_err_after']:.2e}, "
        f"mean_LM={ov['mean_lm_iters']:.2f} iters ({ov['mean_lm_time_us']:.1f} us)"
    )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
