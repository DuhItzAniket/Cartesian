"""Grammar-mask, tokenizer and throughput benchmarks for `Implicate` (no trained model involved).

Writes results to `benchmarks/results/implicate_ablation.json`:
  1. Unmasked vs O(1) Arity Grammar-Masked Autoregressive Decoding Ablation
     (500 sequences x 4 temperatures = 2,000 trials per mode + masking latency in us/step)
  2. 292-Token Domain Prefix Tokenizer Compression & Scientific Float Precision Ablation
     (500 multi-domain expressions + 1,000 log-uniform floats spanning 1e-5 .. 1e5)
  3. Synthetic Data Factory (`data_factory.py` + `pde_data.py`) & Native `.ctsn`
     Serialization Throughput Benchmarks.

The logits in (1) are random: it shows that the mask guarantees syntax, not that any model would emit
0% or 100% valid output. The exit status is 1 if a masked sequence is invalid, the float codec exceeds
its 5e-4 relative error bound, or the `.ctsn` round trip fails.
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
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    import numpy as np
except ImportError:
    np = None  # type: ignore

_THIS_DIR = Path(__file__).resolve().parent
_RESEARCH_AI_ROOT = _THIS_DIR.parent
_REPO_ROOT = _RESEARCH_AI_ROOT.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai.data_factory import (  # noqa: E402
    Binary,
    Const,
    Expr,
    Unary,
    Var,
    generate_explicit_1d_sample,
    generate_implicit_2d_sample,
    generate_symbolic_diff_sample,
    parse_prefix_ids,
    verify_grammar_sequence,
)
from cartesian_ai.export_native import (  # noqa: E402
    generate_synthetic_cartesianet_tensors,
    read_ctsn,
    write_ctsn,
)
from cartesian_ai.model_spec import CartesiaNetConfig  # noqa: E402
from cartesian_ai.pde_data import (  # noqa: E402
    PHYSICS_SYSTEMS,
    generate_burgers_pde_sample,
    generate_hamiltonian_ode_sample,
    generate_heat_pde_sample,
    generate_wave_pde_sample,
)
from cartesian_ai.tokenizer import CartesianMathTokenizer, GrammarState  # noqa: E402


DEFAULT_OUTPUT_PATH = _REPO_ROOT / "benchmarks" / "results" / "implicate_ablation.json"


def _ast_depth(expr: Expr) -> int:
    if isinstance(expr, (Const, Var)):
        return 1
    if isinstance(expr, Unary):
        return 1 + _ast_depth(expr.arg)
    if isinstance(expr, Binary):
        return 1 + max(_ast_depth(expr.left), _ast_depth(expr.right))
    return 1


def _percentile(sorted_vals: Sequence[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(round((p / 100.0) * (len(sorted_vals) - 1)))))
    return float(sorted_vals[idx])


def _sample_categorical(rng: random.Random, logits: Sequence[float], temperature: float) -> int:
    inv_t = 1.0 / max(temperature, 1e-6)
    scaled = [v * inv_t for v in logits]
    m = max(scaled)
    weights = [math.exp(v - m) if v > -1e15 else 0.0 for v in scaled]
    total = sum(weights)
    if total <= 0.0:
        return 0
    r = rng.random() * total
    acc = 0.0
    for idx, w in enumerate(weights):
        acc += w
        if acc >= r:
            return idx
    return len(weights) - 1


# ---------------------------------------------------------------------------
# Ablation 1: Unmasked vs O(1) Grammar-Masked Decoding
# ---------------------------------------------------------------------------


def run_grammar_masking_ablation(
    tokenizer: CartesianMathTokenizer,
    num_sequences: int = 500,
    temperatures: Sequence[float] = (0.5, 1.0, 1.5, 2.0),
    max_seq_len: int = 48,
    seed: int = 2026,
) -> Dict[str, Any]:
    rng = random.Random(seed)
    vocab_size = tokenizer.vocab_size
    task_id = tokenizer.tok_to_id["<TASK:DATA_REG>"]
    max_body = max_seq_len - 3

    by_temperature: List[Dict[str, Any]] = []
    agg_unmasked_valid = 0
    agg_masked_valid = 0
    agg_total = 0
    all_masked_depths: List[int] = []
    all_masked_lens: List[int] = []

    for temp in temperatures:
        unmasked_valid = 0
        masked_valid = 0
        unmasked_parse_ok = 0
        masked_parse_ok = 0
        depths: List[int] = []
        lengths: List[int] = []

        for _ in range(num_sequences):
            # 1. Unmasked autoregressive sampling from random Gaussian logits
            seq_u = [tokenizer.bos_id, task_id]
            for _step in range(max_body + 1):
                logits = [rng.gauss(0.0, 1.0) for _ in range(vocab_size)]
                tid = _sample_categorical(rng, logits, temp)
                seq_u.append(tid)
                if tid == tokenizer.eos_id:
                    break
            if verify_grammar_sequence(seq_u, tokenizer):
                unmasked_valid += 1
                try:
                    parse_prefix_ids(seq_u, tokenizer)
                    unmasked_parse_ok += 1
                except Exception:
                    pass

            # 2. O(1) Arity Grammar-Masked autoregressive sampling
            seq_m = [tokenizer.bos_id, task_id]
            st = GrammarState()
            for step in range(max_body + 1):
                remaining = max(0, max_body - step)
                mask = tokenizer.valid_next_token_mask(st, remaining_budget=remaining)
                logits = [rng.gauss(0.0, 1.0) if ok else -1e30 for ok in mask]
                tid = _sample_categorical(rng, logits, temp)
                seq_m.append(tid)
                st = tokenizer.step_grammar(st, tid)
                if st.done:
                    break
            if verify_grammar_sequence(seq_m, tokenizer):
                masked_valid += 1
                ast = parse_prefix_ids(seq_m, tokenizer)
                masked_parse_ok += 1
                d = _ast_depth(ast)
                depths.append(d)
                lengths.append(len(seq_m) - 3)  # body token length

        agg_unmasked_valid += unmasked_valid
        agg_masked_valid += masked_valid
        agg_total += num_sequences
        all_masked_depths.extend(depths)
        all_masked_lens.extend(lengths)

        depths_sorted = sorted(depths)
        lens_sorted = sorted(lengths)
        by_temperature.append(
            {
                "temperature": temp,
                "num_sequences": num_sequences,
                "unmasked_syntax_validity_pct": round(100.0 * unmasked_valid / num_sequences, 3),
                "unmasked_ast_parse_pct": round(100.0 * unmasked_parse_ok / num_sequences, 3),
                "masked_syntax_validity_pct": round(100.0 * masked_valid / num_sequences, 3),
                "masked_ast_parse_pct": round(100.0 * masked_parse_ok / num_sequences, 3),
                "masked_ast_depth_mean": round(statistics.mean(depths), 3) if depths else 0.0,
                "masked_ast_depth_p95": _percentile(depths_sorted, 95),
                "masked_ast_depth_max": max(depths) if depths else 0,
                "masked_body_len_mean": round(statistics.mean(lengths), 3) if lengths else 0.0,
                "masked_body_len_p95": _percentile(lens_sorted, 95),
            }
        )

    # Tight latency microbenchmark for valid_next_token_mask + step_grammar
    n_bench_steps = 50_000
    st = GrammarState()
    t0 = time.perf_counter()
    for i in range(n_bench_steps):
        if st.done:
            st = GrammarState()
        rem = 32 - (i % 24)
        mask = tokenizer.valid_next_token_mask(st, remaining_budget=rem)
        # Pick deterministic valid token
        tid = tokenizer.eos_id if (st.open_slots == 0 and st.float_phase == 0) else (
            next(j for j, ok in enumerate(mask) if ok)
        )
        st = tokenizer.step_grammar(st, tid)
    elapsed_sec = time.perf_counter() - t0
    us_per_step = (elapsed_sec / n_bench_steps) * 1e6

    depth_hist: Dict[str, int] = {}
    for d in all_masked_depths:
        depth_hist[str(d)] = depth_hist.get(str(d), 0) + 1

    return {
        "max_seq_len": max_seq_len,
        "total_sequences_per_mode": agg_total,
        "overall_unmasked_syntax_validity_pct": round(100.0 * agg_unmasked_valid / agg_total, 4),
        "overall_masked_syntax_validity_pct": round(100.0 * agg_masked_valid / agg_total, 4),
        "mask_step_latency_us": round(us_per_step, 3),
        "mask_steps_per_sec": round(n_bench_steps / elapsed_sec, 1),
        "by_temperature": by_temperature,
        "masked_ast_depth_summary": {
            "min": min(all_masked_depths),
            "mean": round(statistics.mean(all_masked_depths), 3),
            "median": round(statistics.median(all_masked_depths), 3),
            "p95": _percentile(sorted(all_masked_depths), 95),
            "max": max(all_masked_depths),
            "histogram": depth_hist,
        },
        "masked_body_length_mean": round(statistics.mean(all_masked_lens), 3),
    }


# ---------------------------------------------------------------------------
# Ablation 2: Tokenizer Compression & Scientific Float Precision
# ---------------------------------------------------------------------------


def run_tokenizer_ablation(
    tokenizer: CartesianMathTokenizer,
    num_expressions: int = 500,
    seed: int = 2026,
) -> Dict[str, Any]:
    rng = random.Random(seed)
    domain_counts = {"explicit_1d": 0, "implicit_2d": 0, "symbolic_diff": 0, "pde_hamiltonian": 0}
    cartesian_lens: List[int] = []
    char_lens: List[int] = []
    ratios: List[float] = []

    for i in range(num_expressions):
        bucket = i % 4
        if bucket == 0:
            rec = generate_explicit_1d_sample(i, rng, tokenizer, num_points=16, raster_size=16)
            domain_counts["explicit_1d"] += 1
        elif bucket == 1:
            rec = generate_implicit_2d_sample(i, rng, tokenizer, num_points=16, raster_size=32)
            domain_counts["implicit_2d"] += 1
        elif bucket == 2:
            rec = generate_symbolic_diff_sample(i, rng, tokenizer, num_points=16, raster_size=16)
            domain_counts["symbolic_diff"] += 1
        else:
            sys_name = PHYSICS_SYSTEMS[i % len(PHYSICS_SYSTEMS)]
            if sys_name == "pde_heat":
                rec = generate_heat_pde_sample(i, rng, tokenizer, num_points=16, raster_size=16)
            elif sys_name == "pde_wave":
                rec = generate_wave_pde_sample(i, rng, tokenizer, num_points=16, raster_size=16)
            elif sys_name == "pde_burgers":
                rec = generate_burgers_pde_sample(i, rng, tokenizer, num_points=16, raster_size=16)
            else:
                rec = generate_hamiltonian_ode_sample(i, rng, tokenizer, sys_name, num_points=16, raster_size=16)
            domain_counts["pde_hamiltonian"] += 1

        c_len = len(rec["token_ids"]) - 3  # AST body tokens (excluding <BOS>, <TASK>, <EOS>)
        ch_len = len(rec["expression_infix"])
        cartesian_lens.append(c_len)
        char_lens.append(ch_len)
        ratios.append(ch_len / max(1, c_len))

    # Scientific float roundtrip precision across 1,000 log-uniform values in [1e-5, 1e5]
    rel_errors: List[float] = []
    for _ in range(1000):
        exp = rng.uniform(-5.0, 5.0)
        sign = rng.choice([-1.0, 1.0])
        val = sign * (10.0 ** exp)
        toks = tokenizer.encode_float(val)
        if len(toks) == 1 and toks[0].startswith("INT:"):
            dec = float(int(toks[0].split(":", 1)[1]))
        else:
            dec = tokenizer.decode_float(*toks)
        rel_errors.append(abs(dec - val) / max(abs(val), 1e-12))

    return {
        "vocab_size": tokenizer.vocab_size,
        "num_expressions": num_expressions,
        "domain_breakdown": domain_counts,
        "cartesian_body_tokens": {
            "mean": round(statistics.mean(cartesian_lens), 3),
            "median": round(statistics.median(cartesian_lens), 3),
            "p95": _percentile(sorted(cartesian_lens), 95),
            "max": max(cartesian_lens),
        },
        "char_level_tokens": {
            "mean": round(statistics.mean(char_lens), 3),
            "median": round(statistics.median(char_lens), 3),
            "p95": _percentile(sorted(char_lens), 95),
            "max": max(char_lens),
        },
        "compression_ratio_char_over_cartesian": {
            "overall_total_ratio": round(sum(char_lens) / max(1, sum(cartesian_lens)), 4),
            "mean": round(statistics.mean(ratios), 4),
            "median": round(statistics.median(ratios), 4),
        },
        "scientific_float_precision_1e-5_to_1e5": {
            "num_floats": len(rel_errors),
            "mean_rel_error": round(statistics.mean(rel_errors), 7),
            "median_rel_error": round(statistics.median(rel_errors), 7),
            "max_rel_error": round(max(rel_errors), 7),
        },
    }


# ---------------------------------------------------------------------------
# Benchmark 3: Synthetic Data Factory & Native `.ctsn` Serialization Throughput
# ---------------------------------------------------------------------------


def run_throughput_benchmarks(tokenizer: CartesianMathTokenizer, seed: int = 2026) -> Dict[str, Any]:
    rng = random.Random(seed)
    n_each = 60

    def _bench_fn(fn) -> Dict[str, float]:
        t0 = time.perf_counter()
        for i in range(n_each):
            fn(i)
        dt_sec = time.perf_counter() - t0
        return {
            "num_samples": n_each,
            "total_sec": round(dt_sec, 4),
            "samples_per_sec": round(n_each / dt_sec, 2),
            "ms_per_sample": round((dt_sec / n_each) * 1000.0, 3),
        }

    exp1d = _bench_fn(lambda i: generate_explicit_1d_sample(i, rng, tokenizer))
    imp2d = _bench_fn(lambda i: generate_implicit_2d_sample(i, rng, tokenizer))
    sdiff = _bench_fn(lambda i: generate_symbolic_diff_sample(i, rng, tokenizer))

    # PDE / Hamiltonian throughput + residual stats
    fd_resids: List[float] = []
    symp_drifts: List[float] = []
    t0 = time.perf_counter()
    for i in range(n_each):
        sys_name = PHYSICS_SYSTEMS[i % len(PHYSICS_SYSTEMS)]
        if sys_name == "pde_heat":
            rec = generate_heat_pde_sample(i, rng, tokenizer)
        elif sys_name == "pde_wave":
            rec = generate_wave_pde_sample(i, rng, tokenizer)
        elif sys_name == "pde_burgers":
            rec = generate_burgers_pde_sample(i, rng, tokenizer)
        else:
            rec = generate_hamiltonian_ode_sample(i, rng, tokenizer, sys_name)
        fd_resids.append(float(rec["foundpde_features"]["fd_relative_residual"]))
        if "max_symplectic_energy_drift" in rec["foundpde_features"]:
            symp_drifts.append(float(rec["foundpde_features"]["max_symplectic_energy_drift"]))
    pde_dt = time.perf_counter() - t0
    pde_stats = {
        "num_samples": n_each,
        "total_sec": round(pde_dt, 4),
        "samples_per_sec": round(n_each / pde_dt, 2),
        "ms_per_sample": round((pde_dt / n_each) * 1000.0, 3),
        "mean_fd_relative_residual": round(statistics.mean(fd_resids), 6),
        "max_fd_relative_residual": round(max(fd_resids), 6),
        "max_symplectic_energy_drift": round(max(symp_drifts), 9) if symp_drifts else 0.0,
    }

    # Native `.ctsn` export/import serialization benchmark (compact model ~350K params)
    cfg = CartesiaNetConfig(
        vocab_size=tokenizer.vocab_size,
        d_model=64,
        n_heads=4,
        enc_layers=2,
        dec_layers=4,
        d_ff=256,
        max_seq_len=128,
    )
    tensors = generate_synthetic_cartesianet_tensors(cfg, seed=seed, include_visual=True)
    total_params = sum(len(data) for _, _, data in tensors)
    with tempfile.TemporaryDirectory(prefix="cartesian_bench_ctsn_") as tmpdir:
        out_path = Path(tmpdir) / "bench_model.ctsn"
        t_w0 = time.perf_counter()
        nbytes = write_ctsn(out_path, cfg, tensors)
        write_ms = (time.perf_counter() - t_w0) * 1000.0

        t_r0 = time.perf_counter()
        hdr, loaded = read_ctsn(out_path)
        read_ms = (time.perf_counter() - t_r0) * 1000.0
        roundtrip_exact = hdr.num_tensors == len(loaded) == len(tensors) and all(
            loaded[name].shape == shape and loaded[name].data == data for name, shape, data in tensors
        )

    size_mb = nbytes / (1024.0 * 1024.0)
    ctsn_stats = {
        "model_config": "d64_e2_d4_ff256",
        "num_tensors": len(tensors),
        "total_params": total_params,
        "file_bytes": nbytes,
        "roundtrip_bit_exact": roundtrip_exact,
        "write_ms": round(write_ms, 3),
        "read_ms": round(read_ms, 3),
        "write_mb_per_sec": round(size_mb / max(write_ms / 1000.0, 1e-6), 2),
        "read_mb_per_sec": round(size_mb / max(read_ms / 1000.0, 1e-6), 2),
    }

    return {
        "backend": f"NumPy {np.__version__}" if np is not None else "Pure Python",
        "data_factory_explicit_1d": exp1d,
        "data_factory_implicit_2d": imp2d,
        "data_factory_symbolic_diff": sdiff,
        "pde_hamiltonian_factory": pde_stats,
        "ctsn_binary_serialization": ctsn_stats,
    }


def failed_gates(payload: Dict[str, Any]) -> List[str]:
    """Deterministic properties that must hold; timings are never gated."""
    failures = []
    for row in payload["grammar_masking_ablation"]["by_temperature"]:
        for key in ("masked_syntax_validity_pct", "masked_ast_parse_pct"):
            if row[key] != 100.0:
                failures.append(f"{key} = {row[key]} at temperature {row['temperature']} (required: 100)")
    worst = payload["tokenizer_ablation"]["scientific_float_precision_1e-5_to_1e5"]["max_rel_error"]
    if not worst <= 5.0e-4:
        failures.append(f"float codec max_rel_error = {worst} (required: <= 5e-4)")
    if not payload["throughput_benchmarks"]["ctsn_binary_serialization"]["roundtrip_bit_exact"]:
        failures.append(".ctsn round trip is not bit-exact")
    return failures


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Grammar-mask, tokenizer and throughput benchmarks (no trained model).")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUTPUT_PATH, help="Output JSON benchmark path.")
    parser.add_argument("--num-sequences", type=int, default=500, help="Sequences per temperature for grammar ablation.")
    parser.add_argument("--num-expressions", type=int, default=500, help="Expressions for tokenizer ablation.")
    parser.add_argument("--seed", type=int, default=2026)
    args = parser.parse_args(argv)

    tokenizer = CartesianMathTokenizer()
    t_all = time.perf_counter()

    grammar_res = run_grammar_masking_ablation(
        tokenizer, num_sequences=args.num_sequences, seed=args.seed
    )
    tok_res = run_tokenizer_ablation(
        tokenizer, num_expressions=args.num_expressions, seed=args.seed
    )
    tput_res = run_throughput_benchmarks(tokenizer, seed=args.seed)

    payload: Dict[str, Any] = {
        "benchmark_suite": "Project Cartesian Axis 6 (Implicate) Ablations",
        "timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "environment": {
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "numpy_available": np is not None,
        },
        "seed": args.seed,
        "total_benchmark_sec": round(time.perf_counter() - t_all, 3),
        "grammar_masking_ablation": grammar_res,
        "tokenizer_ablation": tok_res,
        "throughput_benchmarks": tput_res,
    }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n", encoding="utf-8")

    failures = failed_gates(payload)
    for f in failures:
        print(f"[Implicate Bench] GATE FAILED: {f}", file=sys.stderr)
    print(
        f"[Implicate Bench] Wrote {args.out} in {payload['total_benchmark_sec']:.2f}s — "
        f"Unmasked validity={grammar_res['overall_unmasked_syntax_validity_pct']:.2f}% vs "
        f"O(1) Grammar-Masked={grammar_res['overall_masked_syntax_validity_pct']:.2f}% "
        f"({grammar_res['mask_step_latency_us']:.2f} us/step), "
        f"Tokenizer compression={tok_res['compression_ratio_char_over_cartesian']['overall_total_ratio']:.2f}x, "
        f"Float max_rel_err={tok_res['scientific_float_precision_1e-5_to_1e5']['max_rel_error']:.2e}"
    )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
