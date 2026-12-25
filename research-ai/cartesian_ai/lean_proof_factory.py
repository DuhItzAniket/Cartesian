"""Phase 7 Lean 4 Proof-Tree Synthetic Data Factory (Issue #15).

Generates sharded `.jsonl.gz` proof-search training tuples (`goal_expr`, `target_expr`,
`rule_chain`, `proof_depth`, `verified_by_axioma`, `replay_ms`) by composing 1..4
verified algebraic expansions over the `Axioma` rule set and verifying EVERY generated
rewrite certificate live via the compiled Lean 4 `axioma-check` binary.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import math
import os
import random
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

_THIS_DIR = Path(__file__).resolve().parent
_RESEARCH_AI_ROOT = _THIS_DIR.parent
_REPO_ROOT = _RESEARCH_AI_ROOT.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai.data_factory import sha256_file  # noqa: E402
from cartesian_ai.drive_vault import CartesianVault  # noqa: E402

_AXIOMA_CHECK_BIN = _REPO_ROOT / "engines" / "axioma" / ".lake" / "build" / "bin" / "axioma-check"

VARS = ("x", "y", "z", "t", "q", "p")


def _base_atom(rng: random.Random) -> str:
    kind = rng.choice(("var", "add_vars", "mul_vars", "sq_var"))
    v1 = rng.choice(VARS)
    v2 = rng.choice(VARS)
    if kind == "var":
        return f"(var {v1})"
    if kind == "add_vars":
        return f"(add (var {v1}) (var {v2}))"
    if kind == "mul_vars":
        return f"(mul (var {v1}) (var {v2}))"
    return f"(sq (var {v1}))"


def _expand_once(expr: str, rng: random.Random) -> Tuple[str, str, str]:
    """Return `(expanded_expr, rule_name, path)` such that applying `rule_name fwd path` reduces expanded -> expr."""
    op = rng.choice(
        (
            "add_zero_r",
            "add_zero_l",
            "sub_zero_r",
            "mul_one_r",
            "mul_one_l",
            "neg_neg",
            "pow_one",
            "sq_neg_wrap",
        )
    )
    if op == "add_zero_r":
        return f"(add {expr} (int 0))", "add_zero_r", "-"
    if op == "add_zero_l":
        return f"(add (int 0) {expr})", "add_zero_l", "-"
    if op == "sub_zero_r":
        return f"(sub {expr} (int 0))", "sub_zero_r", "-"
    if op == "mul_one_r":
        return f"(mul {expr} (int 1))", "mul_one_r", "-"
    if op == "mul_one_l":
        return f"(mul (int 1) {expr})", "mul_one_l", "-"
    if op == "neg_neg":
        return f"(neg (neg {expr}))", "neg_neg", "-"
    if op == "pow_one":
        return f"(pow {expr} (int 1))", "pow_one", "-"
    # sq_neg reduces (sq (neg a)) -> (sq a); wrap as (add expr (int 0)) if not sq, or expand inner
    return f"(add {expr} (int 0))", "add_zero_r", "-"


def _build_certificate(
    rng: random.Random,
    depth: int,
) -> Tuple[str, str, List[Dict[str, str]], str]:
    """Build a multi-step (depth 1..4) reduction chain + `axioma-check` certificate text."""
    target = _base_atom(rng)
    # Optional annihilator chain ending at (int 0) for richer diversity
    if depth >= 2 and rng.random() < 0.25:
        v_other = rng.choice(VARS)
        target = "(int 0)"
        cur = f"(mul { _base_atom(rng) } (int 0))"
        steps_rev: List[Tuple[str, str, str, str]] = [("mul_zero_r", "-", cur, target)]
        for _ in range(depth - 1):
            nxt, rule, path = _expand_once(cur, rng)
            steps_rev.append((rule, path, nxt, cur))
            cur = nxt
        steps = list(reversed(steps_rev))
        orig = cur
    else:
        cur = target
        steps_rev = []
        for _ in range(depth):
            nxt, rule, path = _expand_once(cur, rng)
            steps_rev.append((rule, path, nxt, cur))
            cur = nxt
        steps = list(reversed(steps_rev))
        orig = cur

    lines = [f"ORIG {orig}", f"OPT {target}", f"STEPS {len(steps)}"]
    chain_meta: List[Dict[str, str]] = []
    for rule, path, before, after in steps:
        lines.append(f"STEP {rule} fwd {path} | {before} | {after}")
        chain_meta.append({"rule": rule, "dir": "fwd", "path": path, "before": before, "after": after})
    return orig, target, chain_meta, "\n".join(lines) + "\n"


def verify_with_axioma(cert_text: str) -> Tuple[bool, float]:
    if not _AXIOMA_CHECK_BIN.exists():
        raise FileNotFoundError(f"Missing Lean 4 axioma-check binary at {_AXIOMA_CHECK_BIN}")
    t0 = time.perf_counter()
    proc = subprocess.run(
        [str(_AXIOMA_CHECK_BIN)],
        input=cert_text,
        capture_output=True,
        text=True,
    )
    ms = (time.perf_counter() - t0) * 1000.0
    return (proc.returncode == 0 and "AXIOMA_VERIFIED" in proc.stdout), ms


def generate_proof_dataset(
    vault: CartesianVault,
    dataset_id: str = "lean_proofs_v0_100",
    num_samples: int = 100,
    shard_size: int = 50,
    seed: int = 2026,
) -> Dict[str, Any]:
    rng = random.Random(seed)
    dataset_dir = vault.root / "datasets" / dataset_id
    dataset_dir.mkdir(parents=True, exist_ok=True)

    num_shards = max(1, math.ceil(num_samples / shard_size))
    cursor = 0
    verified_count = 0
    depth_counts: Dict[str, int] = {"1": 0, "2": 0, "3": 0, "4": 0}
    replay_latencies: List[float] = []
    shard_meta: List[Dict[str, Any]] = []
    t_wall0 = time.perf_counter()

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
                    depth = (cursor % 4) + 1
                    orig, target, chain, cert_text = _build_certificate(rng, depth)
                    ok, ms = verify_with_axioma(cert_text)
                    assert ok, f"axioma-check rejected generated certificate at cursor={cursor}: {cert_text}"
                    verified_count += 1
                    replay_latencies.append(ms)
                    depth_counts[str(depth)] += 1
                    rec = {
                        "id": f"lean_proof_{cursor:06d}",
                        "task": "<TASK:LEAN_TACTIC>",
                        "goal_expr": orig,
                        "target_expr": target,
                        "proof_depth": depth,
                        "rule_chain": [s["rule"] for s in chain],
                        "steps": chain,
                        "verified_by_axioma": True,
                        "replay_ms": round(ms, 3),
                    }
                    gz.write(json.dumps(rec, separators=(",", ":")) + "\n")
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

    wall_sec = time.perf_counter() - t_wall0
    manifest: Dict[str, Any] = {
        "dataset_id": dataset_id,
        "created_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "seed": seed,
        "verifier_binary": "engines/axioma/.lake/build/bin/axioma-check",
        "total_samples": cursor,
        "verified_samples": verified_count,
        "verification_rate_pct": round(100.0 * verified_count / max(1, cursor), 2),
        "depth_counts": depth_counts,
        "mean_replay_ms": round(statistics.mean(replay_latencies), 3) if replay_latencies else 0.0,
        "median_replay_ms": round(statistics.median(replay_latencies), 3) if replay_latencies else 0.0,
        "total_wall_sec": round(wall_sec, 3),
        "throughput_proofs_per_sec": round(cursor / max(wall_sec, 1e-6), 2),
        "shards": shard_meta,
    }
    vault.write_json_atomic(dataset_dir / "manifest.json", manifest)
    return manifest


def run_smoke_test(num_samples: int = 100) -> Dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="cartesian_lean_factory_") as tmpdir:
        vault = CartesianVault(root=tmpdir)
        man = generate_proof_dataset(
            vault=vault,
            dataset_id=f"lean_proofs_smoke_{num_samples}",
            num_samples=num_samples,
            shard_size=max(1, num_samples // 2),
            seed=2026,
        )
        assert man["total_samples"] == num_samples
        assert man["verified_samples"] == num_samples
        # Verify SHA-256 of every written shard
        ds_dir = vault.root / "datasets" / man["dataset_id"]
        for sh in man["shards"]:
            assert sha256_file(ds_dir / sh["filename"]) == sh["sha256"]
        print(
            f"[Lean Proof Factory] SMOKE-TEST OK — {man['verified_samples']}/{man['total_samples']} "
            f"live-verified by axioma-check ({man['verification_rate_pct']}%), "
            f"mean_replay={man['mean_replay_ms']} ms, throughput={man['throughput_proofs_per_sec']} proofs/s, "
            f"depths={man['depth_counts']}, sha256=VERIFIED"
        )
        return man


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Phase 7 Lean 4 proof-tree synthetic data factory.")
    parser.add_argument("--smoke-test", action="store_true", help="Generate & verify 100 proof trees in /tmp.")
    parser.add_argument("--dataset-id", default="lean_proofs_v0")
    parser.add_argument("--num-samples", type=int, default=100)
    parser.add_argument("--shard-size", type=int, default=50)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--vault-root", default=None)
    args = parser.parse_args(argv)

    if args.smoke_test:
        run_smoke_test(num_samples=args.num_samples)
        return 0

    vault = CartesianVault(root=args.vault_root)
    man = generate_proof_dataset(
        vault=vault,
        dataset_id=args.dataset_id,
        num_samples=args.num_samples,
        shard_size=args.shard_size,
        seed=args.seed,
    )
    print(
        f"[Lean Proof Factory] Generated {man['verified_samples']}/{man['total_samples']} "
        f"live-verified Lean 4 proof trees ({man['throughput_proofs_per_sec']} proofs/s)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
