"""Network beam search versus beam search plus Levenberg-Marquardt constant refinement (math tasks).

Decodes held-out `explicit_1d`, `implicit_2d` and `symbolic_diff` records, then refits the constants
of the predicted expression to the observed points without using the true structure or constants.

Which records are held out is taken from the checkpoint: its recorded split, or, for checkpoints
written before splits were recorded, the random 10% split of `train.load_records_split`. Earlier
versions of this script took every 17th record of the given shards, about 90% of which were training
records. The dataset directory of the shards must contain its `manifest.json`.

`evaluate.py` supersedes this script: it covers all tasks, separates unseen constants, skeletons and
families, and adds baselines and confidence intervals. The JSON layout here is kept for the notebooks.
For implicit curves the refinement minimizes F itself and holds one constant fixed, so it cannot, for
example, correct the radius of a circle; `scoring.py` minimizes a distance and has no such limit.
"High precision" means RMSE < 1e-4 or R^2 > 0.999 on the observed points. It does not require the
true structure.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import math
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence

try:
    import torch
except ImportError:
    torch = None  # type: ignore

_THIS_DIR = Path(__file__).resolve().parent
_RESEARCH_AI_ROOT = _THIS_DIR.parent
_REPO_ROOT = _RESEARCH_AI_ROOT.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai.canonical import ast_skeleton  # noqa: E402
from cartesian_ai.checkpoint_io import load_checkpoint  # noqa: E402
from cartesian_ai.data_factory import (  # noqa: E402
    Expr,
    decode_raster_numpy,
    parse_prefix_ids,
    verify_grammar_sequence,
)
from cartesian_ai.eval_closed_loop import levenberg_marquardt  # noqa: E402
from cartesian_ai.scoring import extract_and_bind_constants  # noqa: E402
from cartesian_ai.splits import SCHEME_HASH, TEST_TIERS, SplitConfig, place_record  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402
from cartesian_ai.train import adapt_points, corpus_digest, legacy_split_indices, load_config  # noqa: E402

if torch is not None:
    from cartesian_ai.model_spec import CartesiaNetV0
    from cartesian_ai.train import build_model_config, grammar_constrained_beam_decode


def _eval_points(expr: Expr, points: Sequence[Sequence[float]], mode: str) -> Optional[List[float]]:
    res: List[float] = []
    for px, py in points:
        try:
            if mode == "explicit_1d":
                v = expr.eval_scalar(px)
                r = v - py
            elif mode == "implicit_2d":
                r = expr.eval_scalar(px, py)
            else:
                v = expr.eval_scalar(px)
                r = v - py
        except (ValueError, OverflowError, ZeroDivisionError):
            return None
        if not math.isfinite(r) or abs(r) > 1e6:
            return None
        res.append(r)
    return res


def _rmse(vals: Sequence[float]) -> float:
    return math.sqrt(sum(v * v for v in vals) / max(1, len(vals)))


def _r2(residuals: Sequence[float], ys: Sequence[float]) -> Optional[float]:
    mean_y = sum(ys) / max(1, len(ys))
    ss_tot = sum((y - mean_y) ** 2 for y in ys)
    if ss_tot < 1e-12:
        return None
    ss_res = sum(r * r for r in residuals)
    return 1.0 - ss_res / ss_tot


def heldout_records(shards: Sequence[Path], split: Optional[Dict[str, Any]], seed: int) -> Iterator[Dict[str, Any]]:
    """Yield the records of `shards` that a checkpoint with this split was not trained on."""
    tok = CartesianMathTokenizer()
    if split is not None and split["scheme"] == SCHEME_HASH:
        cfg = SplitConfig.from_dict(split["config"])
        for shard in shards:
            with gzip.open(shard, "rt", encoding="utf-8") as gz:
                for line in gz:
                    rec = json.loads(line)
                    if place_record(rec, cfg, tok).tier in TEST_TIERS:
                        yield rec
        return
    if split is not None:
        parents = sorted({s.parent for s in shards})
        if len(parents) != 1 or corpus_digest(parents) != split["corpus_sha256"]:
            raise ValueError("the shards are not from the corpus recorded in the checkpoint; use evaluate.py --dataset-id")
    val_ratio = 0.1 if split is None else split["config"]["val_ratio"]
    split_seed = seed if split is None else split["config"]["seed"]
    for shard in shards:
        manifest_path = shard.parent / "manifest.json"
        if not manifest_path.exists():
            raise FileNotFoundError(f"{manifest_path} is needed to tell held-out records from training records")
        entries = json.loads(manifest_path.read_text(encoding="utf-8"))["shards"]
        names = [e["filename"] for e in entries]
        if shard.name not in names:
            raise ValueError(f"{shard.name} is not listed in {manifest_path}")
        k = names.index(shard.name)
        first = sum(e["num_samples"] for e in entries[:k])
        held = set(legacy_split_indices(sum(e["num_samples"] for e in entries), val_ratio, split_seed)[0])
        with gzip.open(shard, "rt", encoding="utf-8") as gz:
            for i, line in enumerate(gz):
                if first + i in held:
                    yield json.loads(line)


def _load_balanced_heldout_samples(
    shards: Sequence[Path],
    split: Optional[Dict[str, Any]],
    seed: int,
    n_explicit: int = 24,
    n_implicit: int = 24,
    n_symdiff: int = 16,
) -> List[Dict[str, Any]]:
    targets = {"explicit_1d": n_explicit, "implicit_2d": n_implicit, "symbolic_diff": n_symdiff}
    buckets: Dict[str, List[Dict[str, Any]]] = {k: [] for k in targets}
    for rec in heldout_records(shards, split, seed):
        st = rec.get("sample_type")
        if st in buckets and len(buckets[st]) < targets[st]:
            buckets[st].append(rec)
        if all(len(buckets[k]) >= targets[k] for k in targets):
            break
    return [r for k in targets for r in buckets[k]]


def run_ablation(
    checkpoint_path: Path,
    config_path: Path,
    shard_paths: Sequence[Path],
    out_path: Path,
    beam_size: int = 3,
    n_explicit: int = 24,
    n_implicit: int = 24,
    n_symdiff: int = 16,
) -> Dict[str, Any]:
    if torch is None:
        raise RuntimeError("PyTorch is required to run eval_neural_plus_lm.py")

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    tok = CartesianMathTokenizer()
    cfg = load_config(config_path)
    model_cfg = build_model_config(cfg, tok)
    model = CartesiaNetV0(model_cfg).to(device)
    ckpt = load_checkpoint(checkpoint_path, device)
    model.load_state_dict(ckpt["model_state_dict"])
    model.eval()
    num_params = int(sum(p.numel() for p in model.parameters()))

    split = ckpt.get("split")
    samples = _load_balanced_heldout_samples(
        shard_paths, split, int(ckpt.get("config", cfg).get("seed", 2026)), n_explicit=n_explicit, n_implicit=n_implicit, n_symdiff=n_symdiff
    )

    if not samples:
        raise RuntimeError("the given shards contain no held-out math records for this checkpoint")

    rows: List[Dict[str, Any]] = []
    t_all = time.perf_counter()

    for idx, rec in enumerate(samples):
        st = rec["sample_type"]
        pts = rec["points"]
        pts_t = torch.tensor(
            adapt_points(pts, model_cfg.num_numeric_dims), dtype=torch.float32, device=device
        )
        rst_t = torch.from_numpy(decode_raster_numpy(rec["raster_u8_b64"])).unsqueeze(0).to(device)
        task_id = tok.tok_to_id[rec["task"]]

        t_dec = time.perf_counter()
        pred_ids = grammar_constrained_beam_decode(
            model, tok, pts_t, rst_t, task_id, max_seq_len=model_cfg.max_seq_len, beam_size=beam_size
        )
        decode_ms = (time.perf_counter() - t_dec) * 1000.0

        valid_ast = verify_grammar_sequence(pred_ids, tok)
        pred_clean = [int(t) for t in pred_ids if int(t) != tok.pad_id]
        gold = rec["token_ids"]
        exact_match = pred_clean == gold
        comp_len = min(len(gold), len(pred_clean))
        tok_overlap = sum(1 for a, b in zip(gold[:comp_len], pred_clean[:comp_len]) if a == b) / max(
            1, max(len(gold), len(pred_clean))
        )

        gt_ast = parse_prefix_ids(gold, tok)
        pred_ast = parse_prefix_ids(pred_clean, tok)
        skeleton_match = ast_skeleton(pred_ast) == ast_skeleton(gt_ast)

        # Build observation pairs for numeric evaluation & LM constant refinement
        if st == "symbolic_diff":
            # Compute numerical central-difference slopes directly from observed (x, y) curve points
            eval_pts = []
            for k in range(1, len(pts) - 1):
                dx = pts[k + 1][0] - pts[k - 1][0]
                if abs(dx) > 1e-9:
                    eval_pts.append([pts[k][0], (pts[k + 1][1] - pts[k - 1][1]) / dx])
            eval_mode = "explicit_1d"
        else:
            eval_pts = pts
            eval_mode = st

        ys_obs = [p[1] for p in eval_pts]
        r_raw = _eval_points(pred_ast, eval_pts, eval_mode)
        rmse_raw = _rmse(r_raw) if r_raw is not None else float("nan")
        r2_raw = _r2(r_raw, ys_obs) if (r_raw is not None and eval_mode == "explicit_1d") else None

        # Closed-loop Damped Levenberg-Marquardt refinement over pred_ast's continuous constants
        free_init, rebuild = extract_and_bind_constants(
            pred_ast, anchor_last_const=(eval_mode == "implicit_2d")
        )
        lm_iters = 0
        lm_ms = 0.0
        refined_ast = pred_ast
        rmse_lm = rmse_raw
        r2_lm = r2_raw

        if free_init and r_raw is not None and rmse_raw > 1e-9:
            def _res_fn(p: List[float]) -> List[float]:
                cand = rebuild(p)
                vals = _eval_points(cand, eval_pts, eval_mode)
                if vals is None:
                    raise ValueError("Non-finite residual during LM step")
                return vals

            t_lm = time.perf_counter()
            try:
                p_ref, lm_iters = levenberg_marquardt(_res_fn, free_init, max_iters=45, tol=1e-18)
                cand_ast = rebuild(p_ref)
                r_cand = _eval_points(cand_ast, eval_pts, eval_mode)
                if r_cand is not None:
                    cand_rmse = _rmse(r_cand)
                    if cand_rmse < rmse_raw:
                        refined_ast = cand_ast
                        rmse_lm = cand_rmse
                        r2_lm = _r2(r_cand, ys_obs) if eval_mode == "explicit_1d" else None
            except Exception:
                pass
            lm_ms = (time.perf_counter() - t_lm) * 1000.0

        high_prec_raw = bool(
            math.isfinite(rmse_raw)
            and (rmse_raw < 1e-4 or (r2_raw is not None and r2_raw > 0.999))
        )
        high_prec_lm = bool(
            math.isfinite(rmse_lm)
            and (rmse_lm < 1e-4 or (r2_lm is not None and r2_lm > 0.999))
        )

        rows.append(
            {
                "id": rec["id"],
                "sample_type": st,
                "family": rec.get("family", ""),
                "valid_ast": valid_ast,
                "exact_match": exact_match,
                "skeleton_match": skeleton_match,
                "token_overlap": round(tok_overlap, 4),
                "num_lm_params": len(free_init),
                "rmse_raw": round(rmse_raw, 6) if math.isfinite(rmse_raw) else None,
                "rmse_lm": round(rmse_lm, 6) if math.isfinite(rmse_lm) else None,
                "r2_raw": round(r2_raw, 6) if (r2_raw is not None and math.isfinite(r2_raw)) else None,
                "r2_lm": round(r2_lm, 6) if (r2_lm is not None and math.isfinite(r2_lm)) else None,
                "high_precision_raw": high_prec_raw,
                "high_precision_lm": high_prec_lm,
                "lm_iters": lm_iters,
                "decode_ms": round(decode_ms, 2),
                "lm_ms": round(lm_ms, 2),
                "ground_truth": rec["expression_infix"],
                "pred_raw": pred_ast.to_infix(),
                "pred_lm": refined_ast.to_infix(),
            }
        )
        if (idx + 1) % 16 == 0:
            print(
                f"[Neural+LM] Processed {idx + 1}/{len(samples)} samples ({time.perf_counter() - t_all:.1f}s)...",
                flush=True,
            )

    def _summarize(subset: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
        rm_raw = [r["rmse_raw"] for r in subset if r["rmse_raw"] is not None]
        rm_lm = [r["rmse_lm"] for r in subset if r["rmse_lm"] is not None]
        r2_r = [r["r2_raw"] for r in subset if r["r2_raw"] is not None]
        r2_l = [r["r2_lm"] for r in subset if r["r2_lm"] is not None]
        n = max(1, len(subset))
        return {
            "num_samples": len(subset),
            "syntax_validity_pct": round(100.0 * sum(1 for r in subset if r["valid_ast"]) / n, 2),
            "exact_match_pct": round(100.0 * sum(1 for r in subset if r["exact_match"]) / n, 2),
            "skeleton_match_pct": round(100.0 * sum(1 for r in subset if r["skeleton_match"]) / n, 2),
            "mean_token_overlap_pct": round(100.0 * statistics.mean(r["token_overlap"] for r in subset), 2),
            "median_rmse_raw": round(statistics.median(rm_raw), 6) if rm_raw else None,
            "median_rmse_lm": round(statistics.median(rm_lm), 6) if rm_lm else None,
            "mean_rmse_raw": round(statistics.mean(rm_raw), 6) if rm_raw else None,
            "mean_rmse_lm": round(statistics.mean(rm_lm), 6) if rm_lm else None,
            "median_r2_raw": round(statistics.median(r2_r), 6) if r2_r else None,
            "median_r2_lm": round(statistics.median(r2_l), 6) if r2_l else None,
            "high_precision_raw_count": sum(1 for r in subset if r["high_precision_raw"]),
            "high_precision_raw_pct": round(100.0 * sum(1 for r in subset if r["high_precision_raw"]) / n, 2),
            "high_precision_lm_count": sum(1 for r in subset if r["high_precision_lm"]),
            "high_precision_lm_pct": round(100.0 * sum(1 for r in subset if r["high_precision_lm"]) / n, 2),
            "mean_lm_iters": round(statistics.mean(r["lm_iters"] for r in subset), 2),
            "mean_lm_ms": round(statistics.mean(r["lm_ms"] for r in subset), 2),
        }

    by_task: Dict[str, Dict[str, Any]] = {}
    for key in ("explicit_1d", "implicit_2d", "symbolic_diff"):
        sub = [r for r in rows if r["sample_type"] == key]
        if sub:
            by_task[key] = _summarize(sub)

    continuous_subset = [r for r in rows if r["sample_type"] in ("explicit_1d", "implicit_2d")]

    payload = {
        "benchmark_suite": "CartesiaNet beam search vs beam search + Levenberg-Marquardt constant refinement",
        "experiment_name": ckpt.get("config", cfg).get("experiment_name"),
        "heldout_split": "legacy_random_v0" if split is None else split["scheme"],
        "evaluated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "checkpoint": str(checkpoint_path.name),
        "checkpoint_step": int(ckpt.get("step", 0)),
        "num_parameters": num_params,
        "beam_size": beam_size,
        "eval_device": str(device),
        "total_eval_sec": round(time.perf_counter() - t_all, 2),
        "overall_all_64": _summarize(rows),
        "continuous_point_tasks_48": _summarize(continuous_subset) if continuous_subset else None,
        "by_task": by_task,
        "representative_examples": [
            r
            for r in rows
            if r["high_precision_lm"] and not r["high_precision_raw"]
        ][:8],
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Network beam search vs beam search + constant refinement on held-out math records."
    )
    parser.add_argument("--checkpoint", type=Path, required=True, help="Path to trained CartesiaNet best.pt")
    parser.add_argument(
        "--config",
        type=Path,
        default=_RESEARCH_AI_ROOT / "configs" / "implicate_v1_l4_regularized.yaml",
    )
    parser.add_argument("--shards", type=Path, nargs="+", required=True, help="Dataset shards; only records held out from this checkpoint are used.")
    parser.add_argument(
        "--out",
        type=Path,
        default=_REPO_ROOT / "benchmarks" / "results" / "l4_v1_neural_lm_ablation.json",
    )
    parser.add_argument("--beam-size", type=int, default=3)
    parser.add_argument("--min-high-precision-pct", type=float, default=0.0,
                        help="Exit with status 1 below this rate of high-precision fits after refinement.")
    args = parser.parse_args(argv)

    res = run_ablation(
        checkpoint_path=args.checkpoint,
        config_path=args.config,
        shard_paths=args.shards,
        out_path=args.out,
        beam_size=args.beam_size,
    )
    total = res["overall_all_64"]
    passed = total["syntax_validity_pct"] == 100.0 and total["high_precision_lm_pct"] >= args.min_high_precision_pct
    print(
        f"[Neural+LM Ablation] {'DONE' if passed else 'FAILED'} -> {args.out} | "
        f"n={total['num_samples']} held-out ({res['heldout_split']}): valid={total['syntax_validity_pct']}%, "
        f"exact={total['exact_match_pct']}%, skeleton={total['skeleton_match_pct']}%, "
        f"high_prec raw={total['high_precision_raw_pct']}% refined={total['high_precision_lm_pct']}%"
    )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
