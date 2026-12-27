"""Synthetic corpus of rewrite chains checked by the Lean 4 `axioma-check` executable (Issue #15).

Each sample is a chain `goal -> ... -> target`: a random walk that applies rewrite rules of
`Axioma.RewriteRules` to a random expression. All 28 rules occur, in both directions, at the root
and at interior positions, below ring operations as well as below the uninterpreted heads
(`sin`, `div`, `rpow`, ...). Samples that coincide after renaming variables are discarded.

What the corpus is and is not:

* Samples are linear chains of rewrite steps, not branching proof trees and not tactic scripts.
* The generator implements the rules itself, so its chains are valid by construction. The 100%
  acceptance rate shows that generator and checker agree; it is not a measure of a prover. The
  generator also submits corrupted chains, all of which the checker has to reject.
* `steps[i].value` is the number of steps that remain in this chain, an upper bound on the length
  of a shortest proof.
* `replay_ms` is one round trip to a running `axioma-check --batch` process. It excludes process
  start-up, unlike the figures of earlier versions, which started one process per certificate.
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
from collections import Counter
from fractions import Fraction
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

_THIS_DIR = Path(__file__).resolve().parent
_RESEARCH_AI_ROOT = _THIS_DIR.parent
_REPO_ROOT = _RESEARCH_AI_ROOT.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai.data_factory import sha256_file  # noqa: E402
from cartesian_ai.drive_vault import CartesianVault  # noqa: E402

_AXIOMA_CHECK_BIN = _REPO_ROOT / "engines" / "axioma" / ".lake" / "build" / "bin" / "axioma-check"

VARS = ("x", "y", "z", "t", "q", "p")
UNARY_HEADS = ("sin", "cos", "exp", "ln", "sqrt", "abs")
BINARY_HEADS = ("div", "min", "max", "rpow")

# Expressions are nested tuples: ("num", Fraction), ("var", name), ("pow", base, n), and
# (head, arg) or (head, left, right) for every other head.
Expr = Tuple[Any, ...]

ZERO: Expr = ("num", Fraction(0))
ONE: Expr = ("num", Fraction(1))
TWO: Expr = ("num", Fraction(2))

MAX_NODES = 60
MAX_NUM = 10**6


# ---------------------------------------------------------------------------
# Expressions
# ---------------------------------------------------------------------------


def to_sexpr(e: Expr) -> str:
    """Canonical certificate syntax (see `engines/axioma/Axioma/CertFormat.lean`)."""
    if e[0] == "num":
        q = e[1]
        if q.denominator == 1 and abs(q.numerator) <= 2**53:
            return f"(int {q.numerator})"
        return f"(rat {q.numerator} {q.denominator})"
    if e[0] == "var":
        return f"(var {e[1]})"
    if e[0] == "pow":
        return f"(pow {to_sexpr(e[1])} (int {e[2]}))"
    return f"({e[0]} {' '.join(to_sexpr(a) for a in e[1:])})"


def children(e: Expr) -> Tuple[Expr, ...]:
    if e[0] in ("num", "var"):
        return ()
    return (e[1],) if e[0] == "pow" else e[1:]


def size(e: Expr) -> int:
    return 1 + sum(size(c) for c in children(e))


def is_natural(e: Expr) -> bool:
    return e[0] == "num" and e[1].denominator == 1 and e[1] >= 0


def well_formed(e: Expr) -> bool:
    """Constants stay small and dyadic, hence exact in binary64, and an exponent that has become a
    literal natural number is not left under `rpow`, which the certificate syntax forbids."""
    if e[0] == "num":
        q = e[1]
        return abs(q.numerator) <= MAX_NUM and q.denominator <= 2**20
    if e[0] == "rpow" and is_natural(e[2]):
        return False
    return all(well_formed(c) for c in children(e))


def random_atom(rng: random.Random) -> Expr:
    if rng.random() < 0.75:
        return ("var", rng.choice(VARS))
    if rng.random() < 0.6:
        return ("num", Fraction(rng.randint(-9, 9)))
    return ("num", Fraction(rng.randint(-31, 31), 2 ** rng.randint(1, 5)))


def random_expr(rng: random.Random, depth: int) -> Expr:
    if depth == 0 or rng.random() < 0.15:
        return random_atom(rng)
    kind = rng.random()
    if kind < 0.55:
        op = rng.choice(("add", "sub", "mul"))
        return (op, random_expr(rng, depth - 1), random_expr(rng, depth - 1))
    if kind < 0.70:
        return (rng.choice(("neg", "sq")), random_expr(rng, depth - 1))
    if kind < 0.78:
        return ("pow", random_expr(rng, depth - 1), rng.randint(0, 4))
    if kind < 0.90:
        return (rng.choice(UNARY_HEADS), random_expr(rng, depth - 1))
    head = rng.choice(BINARY_HEADS)
    right = random_expr(rng, depth - 1)
    if head == "rpow" and is_natural(right):
        right = ("num", Fraction(-1, 2))
    return (head, random_expr(rng, depth - 1), right)


def positions(e: Expr, path: str = "") -> Iterator[Tuple[str, Expr]]:
    yield path, e
    for step, child in zip("LR", children(e)):
        yield from positions(child, path + step)


def replace_at(e: Expr, path: str, new: Expr) -> Expr:
    if not path:
        return new
    i = 1 if path[0] == "L" else 2
    return e[:i] + (replace_at(e[i], path[1:], new),) + e[i + 1 :]


# ---------------------------------------------------------------------------
# Rewrite rules
# ---------------------------------------------------------------------------

A: Expr = ("meta", "a")
B: Expr = ("meta", "b")
C: Expr = ("meta", "c")


def _bin(head: str) -> Callable[[Expr, Expr], Expr]:
    return lambda left, right: (head, left, right)


_add, _sub, _mul = _bin("add"), _bin("sub"), _bin("mul")


def _neg(e: Expr) -> Expr:
    return ("neg", e)


def _sq(e: Expr) -> Expr:
    return ("sq", e)


# Left-hand and right-hand side of every rule except `const_fold`, over the metavariables A, B, C.
SCHEMAS: Dict[str, Tuple[Expr, Expr]] = {
    "add_zero_r": (_add(A, ZERO), A),
    "add_zero_l": (_add(ZERO, A), A),
    "sub_zero_r": (_sub(A, ZERO), A),
    "sub_self": (_sub(A, A), ZERO),
    "mul_one_r": (_mul(A, ONE), A),
    "mul_one_l": (_mul(ONE, A), A),
    "mul_zero_r": (_mul(A, ZERO), ZERO),
    "mul_zero_l": (_mul(ZERO, A), ZERO),
    "add_comm": (_add(A, B), _add(B, A)),
    "mul_comm": (_mul(A, B), _mul(B, A)),
    "add_assoc": (_add(_add(A, B), C), _add(A, _add(B, C))),
    "mul_assoc": (_mul(_mul(A, B), C), _mul(A, _mul(B, C))),
    "distrib_l": (_mul(A, _add(B, C)), _add(_mul(A, B), _mul(A, C))),
    "distrib_r": (_mul(_add(A, B), C), _add(_mul(A, C), _mul(B, C))),
    "neg_neg": (_neg(_neg(A)), A),
    "sub_def": (_sub(A, B), _add(A, _neg(B))),
    "add_neg_self": (_add(A, _neg(A)), ZERO),
    "pow_one": (("pow", A, 1), A),
    "pow_two_sq": (("pow", A, 2), _sq(A)),
    "sq_def": (_sq(A), _mul(A, A)),
    "add_same": (_add(A, A), _mul(TWO, A)),
    "neg_add_dist": (_neg(_add(A, B)), _add(_neg(A), _neg(B))),
    "neg_sub_flip": (_neg(_sub(A, B)), _sub(B, A)),
    "sq_neg": (_sq(_neg(A)), _sq(A)),
    "mul_neg_l": (_mul(_neg(A), B), _neg(_mul(A, B))),
    "mul_neg_r": (_mul(A, _neg(B)), _neg(_mul(A, B))),
    "diff_squares": (_sub(_sq(A), _sq(B)), _mul(_sub(A, B), _add(A, B))),
}
RULES: Tuple[str, ...] = (*SCHEMAS, "const_fold")
DIRECTIONS = ("fwd", "bwd")


def match(pattern: Expr, e: Expr, binding: Dict[str, Expr]) -> bool:
    if pattern[0] == "meta":
        return binding.setdefault(pattern[1], e) == e
    if pattern[0] in ("num", "var"):
        return pattern == e
    if pattern[0] != e[0] or (pattern[0] == "pow" and pattern[2] != e[2]):
        return False
    return all(match(p, c, binding) for p, c in zip(children(pattern), children(e)))


def instantiate(pattern: Expr, binding: Dict[str, Expr], rng: random.Random) -> Expr:
    """Fill the metavariables; those without a binding receive a random expression."""
    if pattern[0] == "meta":
        if pattern[1] not in binding:
            binding[pattern[1]] = random_expr(rng, 1)
        return binding[pattern[1]]
    if pattern[0] in ("num", "var"):
        return pattern
    if pattern[0] == "pow":
        return ("pow", instantiate(pattern[1], binding, rng), pattern[2])
    return (pattern[0],) + tuple(instantiate(c, binding, rng) for c in pattern[1:])


def _fold(e: Expr) -> Optional[Expr]:
    if e[0] not in ("neg", "sq", "add", "sub", "mul") or any(c[0] != "num" for c in e[1:]):
        return None
    a, b = e[1][1], e[-1][1]
    value = {"neg": -a, "sq": a * a, "add": a + b, "sub": a - b, "mul": a * b}[e[0]]
    return ("num", value)


def _unfold(e: Expr, rng: random.Random) -> Optional[Expr]:
    if e[0] != "num":
        return None
    q, r = e[1], Fraction(rng.randint(-31, 31), 2 ** rng.randint(0, 5))
    return rng.choice(
        (
            _add(("num", q - r), ("num", r)),
            _sub(("num", q + r), ("num", r)),
            _mul(("num", q / 2), TWO),
            _neg(("num", -q)),
        )
    )


def apply_rule(rule: str, direction: str, e: Expr, rng: random.Random) -> Optional[Expr]:
    """Rewrite `e` at its root, or return None if the rule does not apply."""
    if rule == "const_fold":
        return _fold(e) if direction == "fwd" else _unfold(e, rng)
    lhs, rhs = SCHEMAS[rule] if direction == "fwd" else reversed(SCHEMAS[rule])
    binding: Dict[str, Expr] = {}
    return instantiate(rhs, binding, rng) if match(lhs, e, binding) else None


Step = Tuple[str, str, str, Expr, Expr]  # rule, direction, path, before, after


def redex(rule: str, direction: str, rng: random.Random) -> Expr:
    """A random expression to which `rule` applies in `direction`."""
    if rule == "const_fold":
        value: Expr = ("num", Fraction(rng.randint(-63, 63), 2 ** rng.randint(0, 5)))
        unfolded = _unfold(value, rng)
        return value if direction == "bwd" or unfolded is None else unfolded
    return instantiate(SCHEMAS[rule][0 if direction == "fwd" else 1], {}, rng)


def build_chain(rng: random.Random, depth: int, usage: Counter) -> Optional[List[Step]]:
    """A chain of `depth` steps without repeated states. `usage` counts the applications of each
    (rule, direction) so far; rare ones are preferred, which keeps the corpus balanced."""
    pairs = [(rule, direction) for rule in RULES for direction in DIRECTIONS]
    # Plant an instance of one of the least used rules inside a random context.
    least = min(usage[p] for p in pairs)
    rule, direction = rng.choice([p for p in pairs if usage[p] == least])
    current = random_expr(rng, 2)
    path, _ = rng.choice(list(positions(current)))
    current = replace_at(current, path, redex(rule, direction, rng))
    if not well_formed(current) or size(current) > MAX_NODES:
        return None

    seen = {current}
    steps: List[Step] = []
    local: Counter = Counter()
    for _ in range(depth):
        moves: Dict[Tuple[str, str], List[Tuple[str, Expr]]] = {}
        for path, sub in positions(current):
            for rule, direction in pairs:
                new = apply_rule(rule, direction, sub, rng)
                if new is not None:
                    moves.setdefault((rule, direction), []).append((path, new))
        order = sorted(moves, key=lambda k: (1 + usage[k] + local[k]) * rng.uniform(0.7, 1.4))
        for key in order:
            rng.shuffle(moves[key])
            found = None
            for path, new in moves[key][:4]:
                after = replace_at(current, path, new)
                if after not in seen and size(after) <= MAX_NODES and well_formed(after):
                    found = (path, after)
                    break
            if found:
                path, after = found
                steps.append((key[0], key[1], path or "-", current, after))
                local[key] += 1
                seen.add(after)
                current = after
                break
        else:
            return None
    return steps


def certificate_text(orig: str, target: str, steps: Sequence[Dict[str, Any]]) -> str:
    lines = [f"ORIG {orig}", f"OPT {target}", f"STEPS {len(steps)}"]
    lines += [f"STEP {s['rule']} {s['dir']} {s['path']} | {s['before']} | {s['after']}" for s in steps]
    return "\n".join(lines) + "\n"


def canonical_key(orig: Expr, target: Expr) -> Tuple[str, str]:
    """The pair with variables renamed in order of first occurrence."""
    names: Dict[str, str] = {}

    def rename(e: Expr) -> Expr:
        if e[0] == "var":
            return ("var", names.setdefault(e[1], f"v{len(names)}"))
        if e[0] == "num":
            return e
        return (e[0],) + tuple(rename(c) if isinstance(c, tuple) else c for c in e[1:])

    return to_sexpr(rename(orig)), to_sexpr(rename(target))


def corrupt(rng: random.Random, orig: str, target: str, steps: Sequence[Dict[str, Any]]) -> str:
    """A certificate that must be rejected: a false target, or a chain with a step missing."""
    kind = rng.randrange(3)
    if kind == 0:
        return certificate_text(orig, f"(add {target} (int 1))", steps)
    if kind == 1:
        # The last step now claims a result that differs from the correct one by one.
        last = dict(steps[-1], after=f"(add {target} (int 1))")
        return certificate_text(orig, last["after"], [*steps[:-1], last])
    i = rng.randrange(len(steps))
    return certificate_text(orig, target, [*steps[:i], *steps[i + 1 :]])


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------


def _require_checker() -> None:
    if not _AXIOMA_CHECK_BIN.exists():
        raise FileNotFoundError(f"Missing Lean 4 axioma-check binary at {_AXIOMA_CHECK_BIN}")


def verify_with_axioma(cert_text: str) -> Tuple[bool, float]:
    """Check one certificate in a process of its own. The time includes process start-up."""
    _require_checker()
    t0 = time.perf_counter()
    proc = subprocess.run([str(_AXIOMA_CHECK_BIN)], input=cert_text, capture_output=True, text=True)
    ms = (time.perf_counter() - t0) * 1000.0
    return (proc.returncode == 0 and "AXIOMA_VERIFIED" in proc.stdout), ms


class AxiomaBatch:
    """A running `axioma-check --batch` process, queried one certificate at a time."""

    def __init__(self) -> None:
        _require_checker()
        self._proc = subprocess.Popen(
            [str(_AXIOMA_CHECK_BIN), "--batch"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        self._index = 0

    def verify(self, cert_text: str) -> Tuple[bool, float]:
        """Verdict and round-trip time in milliseconds."""
        if "END" in cert_text.split("\n"):
            raise ValueError("a certificate may not contain the line END")
        assert self._proc.stdin is not None and self._proc.stdout is not None
        t0 = time.perf_counter()
        self._proc.stdin.write(cert_text + "END\n")
        self._proc.stdin.flush()
        answer = self._proc.stdout.readline().split(" ")
        ms = (time.perf_counter() - t0) * 1000.0
        if len(answer) < 2 or answer[0] != str(self._index):
            raise RuntimeError(f"unexpected answer from axioma-check: {' '.join(answer)!r}")
        self._index += 1
        return answer[1] == "AXIOMA_VERIFIED", ms

    def __enter__(self) -> "AxiomaBatch":
        return self

    def __exit__(self, *_: Any) -> None:
        assert self._proc.stdin is not None and self._proc.stdout is not None
        self._proc.stdin.close()
        self._proc.stdout.close()
        self._proc.wait(timeout=60)


# ---------------------------------------------------------------------------
# Corpus
# ---------------------------------------------------------------------------


def generate_proof_dataset(
    vault: CartesianVault,
    dataset_id: str = "lean_proofs_v0_100",
    num_samples: int = 100,
    shard_size: int = 50,
    seed: int = 2026,
    max_depth: int = 12,
) -> Dict[str, Any]:
    if num_samples < 1 or shard_size < 1 or max_depth < 1:
        raise ValueError("num_samples, shard_size and max_depth must be positive")
    rng = random.Random(seed)
    dataset_dir = vault.root / "datasets" / dataset_id
    dataset_dir.mkdir(parents=True, exist_ok=True)

    cursor = 0
    duplicates = 0
    corrupted_rejected = 0
    keys: set = set()
    usage: Counter = Counter()
    depth_counts: Counter = Counter()
    interior_steps = 0
    replay_latencies: List[float] = []
    shard_meta: List[Dict[str, Any]] = []
    t_wall0 = time.perf_counter()

    with AxiomaBatch() as checker:
        for shard_idx in range(math.ceil(num_samples / shard_size)):
            count_this = min(shard_size, num_samples - cursor)
            shard_name = f"shard_{shard_idx:05d}.jsonl.gz"
            shard_path = dataset_dir / shard_name
            tmp_path = dataset_dir / f".{shard_name}.tmp"
            try:
                with gzip.open(tmp_path, "wt", encoding="utf-8", compresslevel=6) as gz:
                    for _ in range(count_this):
                        depth = (cursor % max_depth) + 1
                        while True:
                            chain = build_chain(rng, depth, usage)
                            if chain is None:
                                continue
                            key = canonical_key(chain[0][3], chain[-1][4])
                            if key not in keys:
                                break
                            duplicates += 1
                        keys.add(key)
                        steps = [
                            {
                                "rule": rule,
                                "dir": direction,
                                "path": path,
                                "before": to_sexpr(before),
                                "after": to_sexpr(after),
                                "value": depth - i,
                            }
                            for i, (rule, direction, path, before, after) in enumerate(chain)
                        ]
                        orig, target = steps[0]["before"], steps[-1]["after"]
                        cert_text = certificate_text(orig, target, steps)
                        ok, ms = checker.verify(cert_text)
                        if not ok:
                            raise RuntimeError(f"axioma-check rejected sample {cursor}:\n{cert_text}")
                        bad_text = corrupt(rng, orig, target, steps)
                        if checker.verify(bad_text)[0]:
                            raise RuntimeError(f"axioma-check accepted a false chain:\n{bad_text}")
                        corrupted_rejected += 1
                        for step in steps:
                            usage[(step["rule"], step["dir"])] += 1
                            interior_steps += step["path"] != "-"
                        replay_latencies.append(ms)
                        depth_counts[depth] += 1
                        rec = {
                            "id": f"lean_proof_{cursor:06d}",
                            "task": "<TASK:LEAN_TACTIC>",
                            "goal_expr": orig,
                            "target_expr": target,
                            "proof_depth": depth,
                            "rule_chain": [s["rule"] for s in steps],
                            "steps": steps,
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
    total_steps = sum(usage.values())
    manifest: Dict[str, Any] = {
        "dataset_id": dataset_id,
        "created_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "seed": seed,
        "kind": "linear rewrite chains, valid by construction, each verified by axioma-check",
        "verifier_binary": "engines/axioma/.lake/build/bin/axioma-check",
        "total_samples": cursor,
        "verified_samples": cursor,
        "verification_rate_pct": 100.0,
        "unique_up_to_variable_renaming": len(keys),
        "duplicates_discarded": duplicates,
        "corrupted_chains_submitted": corrupted_rejected,
        "corrupted_chains_accepted": 0,
        "depth_counts": {str(d): depth_counts[d] for d in sorted(depth_counts)},
        "total_steps": total_steps,
        "backward_steps": sum(n for (_, d), n in usage.items() if d == "bwd"),
        "interior_steps": interior_steps,
        "rules_used": len({rule for rule, _ in usage}),
        "rule_counts": {
            rule: {"fwd": usage[(rule, "fwd")], "bwd": usage[(rule, "bwd")]} for rule in RULES
        },
        "replay_mode": "round trip to one running axioma-check --batch process",
        "mean_replay_ms": round(statistics.mean(replay_latencies), 3),
        "median_replay_ms": round(statistics.median(replay_latencies), 3),
        "total_wall_sec": round(wall_sec, 3),
        "throughput_proofs_per_sec": round(cursor / max(wall_sec, 1e-6), 2),
        "shards": shard_meta,
    }
    vault.write_json_atomic(dataset_dir / "manifest.json", manifest)
    return manifest


def run_smoke_test(num_samples: int = 100, max_depth: int = 12) -> Dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="cartesian_lean_factory_") as tmpdir:
        vault = CartesianVault(root=tmpdir)
        man = generate_proof_dataset(
            vault=vault,
            dataset_id=f"lean_proofs_smoke_{num_samples}",
            num_samples=num_samples,
            shard_size=max(1, num_samples // 2),
            seed=2026,
            max_depth=max_depth,
        )
        ds_dir = vault.root / "datasets" / man["dataset_id"]
        records: List[Dict[str, Any]] = []
        for sh in man["shards"]:
            assert sha256_file(ds_dir / sh["filename"]) == sh["sha256"]
            with gzip.open(ds_dir / sh["filename"], "rt", encoding="utf-8") as gz:
                records.extend(json.loads(line) for line in gz)
        # The properties are recomputed from the written files, not read from the manifest.
        assert len(records) == num_samples
        assert len({(r["goal_expr"], r["target_expr"]) for r in records}) == num_samples
        steps = [s for r in records for s in r["steps"]]
        used = {(s["rule"], s["dir"]) for s in steps}
        if len(steps) >= 600:
            missing = {(rule, d) for rule in RULES for d in DIRECTIONS} - used
            assert not missing, f"rules never used: {sorted(missing)}"
            assert sum(s["path"] != "-" for s in steps) > len(steps) // 2
        # Replay a few records from disk in separate processes.
        for r in records[:5]:
            ok, _ = verify_with_axioma(certificate_text(r["goal_expr"], r["target_expr"], r["steps"]))
            assert ok, r["id"]
        print(
            f"[Lean Proof Factory] SMOKE-TEST OK: {man['verified_samples']}/{man['total_samples']} "
            f"rewrite chains verified by axioma-check, {man['corrupted_chains_submitted']} corrupted "
            f"chains rejected; {man['total_steps']} steps ({man['backward_steps']} backward, "
            f"{man['interior_steps']} interior), {man['rules_used']}/{len(RULES)} rules, "
            f"{man['duplicates_discarded']} duplicates discarded, depths={man['depth_counts']}"
        )
        return man


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Synthetic rewrite chains verified by axioma-check.")
    parser.add_argument("--smoke-test", action="store_true", help="Generate and verify chains in a temporary directory.")
    parser.add_argument("--dataset-id", default="lean_proofs_v0")
    parser.add_argument("--num-samples", type=int, default=100)
    parser.add_argument("--shard-size", type=int, default=50)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--max-depth", type=int, default=12, help="Longest chain, in steps.")
    parser.add_argument("--vault-root", default=None)
    args = parser.parse_args(argv)

    if args.smoke_test:
        run_smoke_test(num_samples=args.num_samples, max_depth=args.max_depth)
        return 0

    vault = CartesianVault(root=args.vault_root)
    man = generate_proof_dataset(
        vault=vault,
        dataset_id=args.dataset_id,
        num_samples=args.num_samples,
        shard_size=args.shard_size,
        seed=args.seed,
        max_depth=args.max_depth,
    )
    print(
        f"[Lean Proof Factory] Generated {man['verified_samples']}/{man['total_samples']} "
        f"rewrite chains verified by axioma-check ({man['total_steps']} steps)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
