"""Constant refinement and structure search on 30 formulas from the AI Feynman collection.

The formulas follow Udrescu and Tegmark (Science Advances 6, 2020): five groups of six, with some
variables fixed to a constant and constants set to plain numbers. They are not the 100-equation AI
Feynman benchmark, and results here are not comparable with published AI Feynman or SRBench rates.

Two modes:

  --mode refine (default)  The TRUE structure is given. Its constants are moved by 25% and damped
                           Levenberg-Marquardt refits them on clean and on 1%-noise data. This tests
                           the refinement step and the grammar encoding. It is not symbolic
                           regression: nothing is discovered.
  --mode search            Only (X, y) and the variable names are given. `structure_search.py`
                           enumerates expressions; a formula counts as found if the returned
                           structure can represent the truth. No network is involved.

The exit status is 1 when a rate is below its gate (`--min-clean`, `--min-noisy`).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import random
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

_THIS_DIR = Path(__file__).resolve().parent
_RESEARCH_AI_ROOT = _THIS_DIR.parent
_REPO_ROOT = _RESEARCH_AI_ROOT.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai.data_factory import verify_grammar_sequence  # noqa: E402
from cartesian_ai.eval_closed_loop import levenberg_marquardt  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402


@dataclass(frozen=True)
class FeynmanEquation:
    feynman_id: str
    name: str
    domain: str
    infix: str
    prefix_tokens: Tuple[str, ...]
    var_ranges: Tuple[Tuple[float, float], ...]
    true_params: Tuple[float, ...]
    eval_fn: Callable[[Sequence[float], Sequence[float]], float]

    @property
    def variables(self) -> Tuple[str, ...]:
        """Variable names in the argument order of `eval_fn` (first occurrence in the prefix)."""
        names = (t[4:] for t in self.prefix_tokens if t.startswith("VAR:") and t not in ("VAR:c0", "VAR:c1"))
        return tuple(dict.fromkeys(names))


def _make_feynman_30() -> Tuple[FeynmanEquation, ...]:
    """The 30 formulas with their prefix ASTs in the 292-token vocabulary."""
    return (
        # --- Mechanics (6) ---
        FeynmanEquation(
            "I.12.1", "Coulomb friction", "mechanics", "c0 * x",
            ("OP:*", "VAR:c0", "VAR:x"), ((0.5, 5.0),), (0.35,),
            lambda v, p: p[0] * v[0],
        ),
        FeynmanEquation(
            "I.13.4", "Kinetic energy", "mechanics", "0.5 * m * x^2",
            ("OP:*", "OP:*", "VAR:c0", "VAR:m", "OP:sq", "VAR:x"), ((0.5, 4.0), (0.5, 5.0)), (0.5,),
            lambda v, p: p[0] * v[0] * (v[1] ** 2),
        ),
        FeynmanEquation(
            "I.14.3", "Gravitational potential energy", "mechanics", "c0 * m * x",
            ("OP:*", "OP:*", "VAR:c0", "VAR:m", "VAR:x"), ((0.5, 4.0), (0.5, 6.0)), (9.81,),
            lambda v, p: p[0] * v[0] * v[1],
        ),
        FeynmanEquation(
            "I.14.4", "Hooke elastic potential", "mechanics", "0.5 * k * x^2",
            ("OP:*", "OP:*", "VAR:c0", "VAR:k", "OP:sq", "VAR:x"), ((0.5, 4.0), (-3.0, 3.0)), (0.5,),
            lambda v, p: p[0] * v[0] * (v[1] ** 2),
        ),
        FeynmanEquation(
            "I.18.12", "Mechanical torque", "mechanics", "c0 * x * y * sin(z)",
            ("OP:*", "OP:*", "VAR:c0", "OP:*", "VAR:x", "VAR:y", "OP:sin", "VAR:z"),
            ((0.5, 4.0), (0.5, 4.0), (0.2, 2.8)), (1.0,),
            lambda v, p: p[0] * v[0] * v[1] * math.sin(v[2]),
        ),
        FeynmanEquation(
            "I.39.1", "Monatomic ideal gas internal energy", "mechanics", "1.5 * x * y",
            ("OP:*", "VAR:c0", "OP:*", "VAR:x", "VAR:y"), ((0.5, 4.0), (0.5, 4.0)), (1.5,),
            lambda v, p: p[0] * v[0] * v[1],
        ),
        # --- Electromagnetism (6) ---
        FeynmanEquation(
            "I.12.2", "Coulomb electrostatic force", "electromagnetism", "c0 * q * x / y^2",
            ("OP:/", "OP:*", "VAR:c0", "OP:*", "VAR:q", "VAR:x", "OP:sq", "VAR:y"),
            ((0.5, 3.0), (0.5, 3.0), (1.0, 4.0)), (2.25,),
            lambda v, p: p[0] * v[0] * v[1] / (v[2] ** 2),
        ),
        FeynmanEquation(
            "I.12.4", "Point-charge electric field", "electromagnetism", "c0 * q / x^2",
            ("OP:/", "OP:*", "VAR:c0", "VAR:q", "OP:sq", "VAR:x"), ((0.5, 4.0), (1.0, 5.0)), (3.18,),
            lambda v, p: p[0] * v[0] / (v[1] ** 2),
        ),
        FeynmanEquation(
            "I.12.5", "Electric force on charge", "electromagnetism", "c0 * q * x",
            ("OP:*", "VAR:c0", "OP:*", "VAR:q", "VAR:x"), ((0.5, 4.0), (0.5, 4.0)), (1.25,),
            lambda v, p: p[0] * v[0] * v[1],
        ),
        FeynmanEquation(
            "I.25.13", "Capacitor voltage", "electromagnetism", "c0 * q / k",
            ("OP:/", "OP:*", "VAR:c0", "VAR:q", "VAR:k"), ((0.5, 5.0), (0.8, 4.0)), (1.0,),
            lambda v, p: p[0] * v[0] / v[1],
        ),
        FeynmanEquation(
            "II.3.24", "Isotropic radiant flux", "electromagnetism", "c0 * x / y^2",
            ("OP:/", "OP:*", "VAR:c0", "VAR:x", "OP:sq", "VAR:y"), ((1.0, 5.0), (1.0, 4.0)), (0.07958,),
            lambda v, p: p[0] * v[0] / (v[1] ** 2),
        ),
        FeynmanEquation(
            "II.8.31", "Electric field energy density", "electromagnetism", "0.5 * c0 * x^2",
            ("OP:*", "VAR:c0", "OP:sq", "VAR:x"), ((0.5, 5.0),), (0.4427,),
            lambda v, p: p[0] * (v[0] ** 2),
        ),
        # --- Relativity & Gravitation (6) ---
        FeynmanEquation(
            "I.9.18", "Newtonian gravitation", "relativity_gravitation", "c0 * m * x / y^2",
            ("OP:/", "OP:*", "VAR:c0", "OP:*", "VAR:m", "VAR:x", "OP:sq", "VAR:y"),
            ((0.5, 4.0), (0.5, 4.0), (1.2, 5.0)), (6.674,),
            lambda v, p: p[0] * v[0] * v[1] / (v[2] ** 2),
        ),
        FeynmanEquation(
            "I.15.3x", "Lorentz position transform", "relativity_gravitation", "(x - y * t) / sqrt(1 - y^2 / c0^2)",
            ("OP:/", "OP:-", "VAR:x", "OP:*", "VAR:y", "VAR:t", "OP:sqrt", "OP:-", "INT:1", "OP:/", "OP:sq", "VAR:y", "OP:sq", "VAR:c0"),
            ((-3.0, 3.0), (0.1, 0.8), (0.2, 2.5)), (3.0,),
            lambda v, p: (v[0] - v[1] * v[2]) / math.sqrt(max(1e-6, 1.0 - (v[1] ** 2) / (p[0] ** 2))),
        ),
        FeynmanEquation(
            "I.15.10", "Relativistic momentum", "relativity_gravitation", "m * x / sqrt(1 - x^2 / c0^2)",
            ("OP:/", "OP:*", "VAR:m", "VAR:x", "OP:sqrt", "OP:-", "INT:1", "OP:/", "OP:sq", "VAR:x", "OP:sq", "VAR:c0"),
            ((0.5, 3.0), (0.1, 2.2)), (3.0,),
            lambda v, p: v[0] * v[1] / math.sqrt(max(1e-6, 1.0 - (v[1] ** 2) / (p[0] ** 2))),
        ),
        FeynmanEquation(
            "I.16.6", "Relativistic velocity addition", "relativity_gravitation", "(x + y) / (1 + x * y / c0^2)",
            ("OP:/", "OP:+", "VAR:x", "VAR:y", "OP:+", "INT:1", "OP:/", "OP:*", "VAR:x", "VAR:y", "OP:sq", "VAR:c0"),
            ((0.2, 2.0), (0.2, 2.0)), (3.0,),
            lambda v, p: (v[0] + v[1]) / (1.0 + v[0] * v[1] / (p[0] ** 2)),
        ),
        FeynmanEquation(
            "I.48.20", "Relativistic total energy", "relativity_gravitation", "m * c0^2 / sqrt(1 - x^2 / c0^2)",
            ("OP:/", "OP:*", "VAR:m", "OP:sq", "VAR:c0", "OP:sqrt", "OP:-", "INT:1", "OP:/", "OP:sq", "VAR:x", "OP:sq", "VAR:c0"),
            ((0.5, 3.0), (0.1, 2.2)), (3.0,),
            lambda v, p: v[0] * (p[0] ** 2) / math.sqrt(max(1e-6, 1.0 - (v[1] ** 2) / (p[0] ** 2))),
        ),
        FeynmanEquation(
            "II.11.3", "Driven oscillator amplitude", "relativity_gravitation", "c0 * x / (k^2 - y^2)",
            ("OP:/", "OP:*", "VAR:c0", "VAR:x", "OP:-", "OP:sq", "VAR:k", "OP:sq", "VAR:y"),
            ((0.5, 3.0), (2.2, 4.0), (0.3, 1.6)), (1.75,),
            lambda v, p: p[0] * v[0] / (v[1] ** 2 - v[2] ** 2),
        ),
        # --- Thermodynamics & Statistical Physics (6) ---
        FeynmanEquation(
            "I.6.2a", "Standard Gaussian density", "thermodynamics", "c0 * exp(-c1 * x^2)",
            ("OP:*", "VAR:c0", "OP:exp", "OP:neg", "OP:*", "VAR:c1", "OP:sq", "VAR:x"),
            ((-2.5, 2.5),), (0.39894, 0.5),
            lambda v, p: p[0] * math.exp(-p[1] * (v[0] ** 2)),
        ),
        FeynmanEquation(
            "I.6.2", "Scaled Gaussian density", "thermodynamics", "c0 * exp(-c1 * (x / k)^2) / k",
            ("OP:/", "OP:*", "VAR:c0", "OP:exp", "OP:neg", "OP:*", "VAR:c1", "OP:sq", "OP:/", "VAR:x", "VAR:k", "VAR:k"),
            ((-2.5, 2.5), (0.8, 2.5)), (0.39894, 0.5),
            lambda v, p: p[0] * math.exp(-p[1] * ((v[0] / v[1]) ** 2)) / v[1],
        ),
        FeynmanEquation(
            "I.40.1", "Barometric pressure law", "thermodynamics", "c0 * exp(-c1 * x / y)",
            ("OP:*", "VAR:c0", "OP:exp", "OP:neg", "OP:/", "OP:*", "VAR:c1", "VAR:x", "VAR:y"),
            ((0.2, 3.0), (1.0, 4.0)), (1.013, 1.45),
            lambda v, p: p[0] * math.exp(-p[1] * v[0] / v[1]),
        ),
        FeynmanEquation(
            "I.43.16", "Ion drift velocity", "thermodynamics", "c0 * x * y / z",
            ("OP:/", "OP:*", "VAR:c0", "OP:*", "VAR:x", "VAR:y", "VAR:z"),
            ((0.5, 3.0), (0.5, 3.0), (0.8, 4.0)), (0.85,),
            lambda v, p: p[0] * v[0] * v[1] / v[2],
        ),
        FeynmanEquation(
            "I.43.43", "Ideal gas thermal conductivity", "thermodynamics", "c0 * x / (y - 1)",
            ("OP:/", "OP:*", "VAR:c0", "VAR:x", "OP:-", "VAR:y", "INT:1"),
            ((0.5, 4.0), (1.3, 2.5)), (1.38,),
            lambda v, p: p[0] * v[0] / (v[1] - 1.0),
        ),
        FeynmanEquation(
            "I.47.23", "Acoustic sound speed", "thermodynamics", "sqrt(c0 * x / y)",
            ("OP:sqrt", "OP:/", "OP:*", "VAR:c0", "VAR:x", "VAR:y"),
            ((0.8, 4.0), (0.8, 4.0)), (1.4,),
            lambda v, p: math.sqrt(max(1e-9, p[0] * v[0] / v[1])),
        ),
        # --- Optics, Waves & Quantum (6) ---
        FeynmanEquation(
            "I.27.6", "Thin lens imaging law", "optics_waves", "1 / (1 / x + c0 / y)",
            ("OP:/", "INT:1", "OP:+", "OP:/", "INT:1", "VAR:x", "OP:/", "VAR:c0", "VAR:y"),
            ((0.8, 4.0), (0.8, 4.0)), (1.5,),
            lambda v, p: 1.0 / (1.0 / v[0] + p[0] / v[1]),
        ),
        FeynmanEquation(
            "I.29.4", "Dispersion wave number", "optics_waves", "c0 * x / y",
            ("OP:/", "OP:*", "VAR:c0", "VAR:x", "VAR:y"),
            ((0.5, 5.0), (0.8, 4.0)), (2.0,),
            lambda v, p: p[0] * v[0] / v[1],
        ),
        FeynmanEquation(
            "I.29.16", "Two-wave interference amplitude", "optics_waves", "sqrt(x^2 + y^2 + c0 * x * y * cos(z))",
            ("OP:sqrt", "OP:+", "OP:+", "OP:sq", "VAR:x", "OP:sq", "VAR:y", "OP:*", "VAR:c0", "OP:*", "OP:*", "VAR:x", "VAR:y", "OP:cos", "VAR:z"),
            ((0.8, 3.0), (0.8, 3.0), (0.2, 2.5)), (2.0,),
            lambda v, p: math.sqrt(max(1e-9, v[0] ** 2 + v[1] ** 2 + p[0] * v[0] * v[1] * math.cos(v[2]))),
        ),
        FeynmanEquation(
            "I.30.3", "Coherent harmonic intensity", "optics_waves", "c0 * sin(c1 * x)^2",
            ("OP:*", "VAR:c0", "OP:sq", "OP:sin", "OP:*", "VAR:c1", "VAR:x"),
            ((0.1, 2.0),), (2.4, 1.35),
            lambda v, p: p[0] * (math.sin(p[1] * v[0]) ** 2),
        ),
        FeynmanEquation(
            "I.32.5", "Larmor dipole radiation power", "optics_waves", "c0 * q^2 * x^2",
            ("OP:*", "VAR:c0", "OP:*", "OP:sq", "VAR:q", "OP:sq", "VAR:x"),
            ((0.5, 3.0), (0.5, 3.0)), (0.667,),
            lambda v, p: p[0] * (v[0] ** 2) * (v[1] ** 2),
        ),
        FeynmanEquation(
            "I.34.14", "Relativistic Doppler shift", "optics_waves", "x * (1 + y / c0) / sqrt(1 - y^2 / c0^2)",
            ("OP:/", "OP:*", "VAR:x", "OP:+", "INT:1", "OP:/", "VAR:y", "VAR:c0", "OP:sqrt", "OP:-", "INT:1", "OP:/", "OP:sq", "VAR:y", "OP:sq", "VAR:c0"),
            ((0.5, 4.0), (0.1, 2.0)), (3.0,),
            lambda v, p: v[0] * (1.0 + v[1] / p[0]) / math.sqrt(max(1e-6, 1.0 - (v[1] ** 2) / (p[0] ** 2))),
        ),
    )


def run_feynman_benchmark(
    num_points: int = 64,
    perturbation_scale: float = 0.25,
    seed: int = 2026,
) -> Dict[str, Any]:
    tok = CartesianMathTokenizer()
    equations = _make_feynman_30()
    assert len(equations) == 30, f"Expected 30 equations, got {len(equations)}"

    def _run_regime(noise_level: float, regime_seed: int) -> Dict[str, Any]:
        rng = random.Random(regime_seed)
        rows: List[Dict[str, Any]] = []
        for eq in equations:
            token_ids = tok.encode_prefix(eq.prefix_tokens, task="<TASK:DATA_REG>")
            grammar_valid = verify_grammar_sequence(token_ids, tok)
            assert grammar_valid, f"Grammar rejected {eq.feynman_id}"

            xs: List[List[float]] = []
            ys_clean: List[float] = []
            for _ in range(num_points):
                pt = [rng.uniform(lo, hi) for lo, hi in eq.var_ranges]
                xs.append(pt)
                ys_clean.append(eq.eval_fn(pt, eq.true_params))

            y_rms = math.sqrt(sum(y * y for y in ys_clean) / num_points)
            ys_obs = [
                y + (rng.gauss(0.0, noise_level * y_rms) if noise_level > 0.0 else 0.0)
                for y in ys_clean
            ]

            init_p = [
                p * (1.0 + perturbation_scale * (1.0 if idx % 2 == 0 else -1.0))
                for idx, p in enumerate(eq.true_params)
            ]

            def _res_fn(p: List[float]) -> List[float]:
                out = []
                for pt, y in zip(xs, ys_obs):
                    v = eq.eval_fn(pt, p)
                    if not math.isfinite(v):
                        raise ValueError("Non-finite Feynman eval")
                    out.append(v - y)
                return out

            r_before = _res_fn(init_p)
            rmse_before = math.sqrt(sum(r * r for r in r_before) / num_points)

            t0 = time.perf_counter()
            p_hat, iters = levenberg_marquardt(_res_fn, init_p, max_iters=50, tol=1e-18)
            lm_us = (time.perf_counter() - t0) * 1e6

            r_after_clean = [eq.eval_fn(pt, p_hat) - yc for pt, yc in zip(xs, ys_clean)]
            rmse_after = math.sqrt(sum(r * r for r in r_after_clean) / num_points)
            mean_y = sum(ys_clean) / num_points
            ss_tot = sum((yc - mean_y) ** 2 for yc in ys_clean)
            r2_after = 1.0 - (sum(r * r for r in r_after_clean) / max(ss_tot, 1e-12))
            max_rel_param_err = max(
                abs(ph - pt) / max(abs(pt), 1e-9) for ph, pt in zip(p_hat, eq.true_params)
            )
            tol_param = 1e-4 if noise_level == 0.0 else 0.05
            recovered = bool(max_rel_param_err < tol_param and r2_after > 0.999)

            rows.append(
                {
                    "feynman_id": eq.feynman_id,
                    "name": eq.name,
                    "domain": eq.domain,
                    "grammar_valid": grammar_valid,
                    "token_len": len(token_ids),
                    "rmse_before": round(rmse_before, 6),
                    "rmse_after": float(f"{rmse_after:.3e}"),
                    "r2_after": round(r2_after, 8),
                    "max_rel_param_err": float(f"{max_rel_param_err:.3e}"),
                    "recovered": recovered,
                    "lm_iters": iters,
                    "lm_us": round(lm_us, 2),
                }
            )

        rec_cnt = sum(1 for r in rows if r["recovered"])
        by_domain: Dict[str, Any] = {}
        for dom in sorted({r["domain"] for r in rows}):
            sub = [r for r in rows if r["domain"] == dom]
            by_domain[dom] = {
                "num_equations": len(sub),
                "recovered_count": sum(1 for r in sub if r["recovered"]),
                "recovery_rate_pct": round(100.0 * sum(1 for r in sub if r["recovered"]) / len(sub), 2),
                "mean_r2_after": round(statistics.mean(r["r2_after"] for r in sub), 8),
                "max_rel_param_err": float(f"{max(r['max_rel_param_err'] for r in sub):.3e}"),
            }

        return {
            "noise_level": noise_level,
            "num_equations": len(rows),
            "grammar_validity_pct": round(100.0 * sum(1 for r in rows if r["grammar_valid"]) / len(rows), 2),
            "recovered_count": rec_cnt,
            "recovery_rate_pct": round(100.0 * rec_cnt / len(rows), 2),
            "mean_r2_after": round(statistics.mean(r["r2_after"] for r in rows), 8),
            "median_rmse_after": float(f"{statistics.median(r['rmse_after'] for r in rows):.3e}"),
            "max_rel_param_err": float(f"{max(r['max_rel_param_err'] for r in rows):.3e}"),
            "mean_lm_iters": round(statistics.mean(r["lm_iters"] for r in rows), 2),
            "mean_lm_us": round(statistics.mean(r["lm_us"] for r in rows), 2),
            "by_domain": by_domain,
            "equations": rows,
        }

    return {
        "benchmark_name": "Feynman-30: Constant Refinement from the True Structure",
        "evaluation_type": "constant_refinement_from_true_structure",
        "structure_given": True,
        "neural_model": None,
        "vocab_size": tok.vocab_size,
        "num_points_per_equation": num_points,
        "perturbation_scale": perturbation_scale,
        "clean_0pct": _run_regime(0.0, seed),
        "noisy_1pct": _run_regime(0.01, seed + 1),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Constant refinement or structure search on 30 Feynman formulas.")
    parser.add_argument("--out", type=Path, default=None, help="Optional JSON output path.")
    parser.add_argument("--mode", choices=("refine", "search"), default="refine",
                        help="refine: constants only, true structure given. search: structure and constants from data.")
    parser.add_argument("--min-clean", type=int, default=None,
                        help="Exit 1 if fewer clean cases succeed (default: 30 for refine, 25 for search; "
                             "0 when --max-size changes the search).")
    parser.add_argument("--min-noisy", type=int, default=None, help="Same for 1%% noise (default: 30 for refine, 20 for search).")
    parser.add_argument("--max-size", type=int, default=None, help="Search mode: largest enumerated expression.")
    args = parser.parse_args(argv)

    if args.mode == "search":
        from cartesian_ai.structure_search import run_feynman_search  # needs NumPy

        res = run_feynman_search(_make_feynman_30(), **({} if args.max_size is None else {"max_size": args.max_size}))
        count = "found_count"
    else:
        res = run_feynman_benchmark()
        count = "recovered_count"
    if args.mode == "refine":
        default_clean, default_noisy = 30, 30
    else:  # below the measured 28 and 25, because ties between candidates depend on floating-point details
        default_clean, default_noisy = (25, 20) if args.max_size is None else (0, 0)
    c, n = res["clean_0pct"], res["noisy_1pct"]
    min_clean = default_clean if args.min_clean is None else args.min_clean
    min_noisy = default_noisy if args.min_noisy is None else args.min_noisy
    passed = c[count] >= min_clean and n[count] >= min_noisy
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    status = "OK" if passed else "FAILED"
    if args.mode == "search":
        print(
            f"[Feynman-30] Structure search without a network {status}: structure found for "
            f"{c['found_count']}/30 (clean, required {min_clean}) and {n['found_count']}/30 (1% noise, required {min_noisy})"
        )
    else:
        print(
            f"[Feynman-30] Constant refinement from the true structure (no model, no search) {status} | "
            f"Clean(0%): {c['recovered_count']}/30 (required {min_clean}), mean_R2={c['mean_r2_after']}, "
            f"max_param_err={c['max_rel_param_err']}, mean_LM={c['mean_lm_iters']} iters ({c['mean_lm_us']} us) | "
            f"Noisy(1%): {n['recovered_count']}/30 (required {min_noisy}), mean_R2={n['mean_r2_after']}, "
            f"max_param_err={n['max_rel_param_err']}"
        )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
