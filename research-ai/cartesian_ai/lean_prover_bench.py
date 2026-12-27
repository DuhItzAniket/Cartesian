"""Replay of 24 hand-written proof obligations through the Axioma certificate checker and Lean 4.

Every obligation comes with a list of at most eight candidate proofs that were written by hand together with it. The
program passes them in order to the checker and records which one is accepted first. No model is involved: nothing is
generated, ranked or searched, and some first candidates are wrong on purpose. The counts therefore describe the lists,
not the ability of a prover. The benchmark of the neural prover is `cartesian_ai.prover.prover_bench`.

What the program does test is the checking path:

  algebraic_egraph       6 rewrite certificates, checked by `axioma-check`
  interval_exclusion     6 theorems, checked by `lake env lean` with `Axioma` imported
  symbolic_diff_ad       6 theorems, likewise
  relativity_symplectic  6 theorems, likewise
  6 invalid inputs       must all be rejected

The JSON keys `minif2f_cartesian_lean4`, `pass_at_1` and `pass_at_8` are older than this description and are kept for
the programs that read the file. The obligations have no relation to MiniF2F.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import statistics
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


_THIS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _THIS_DIR.parent.parent
_AXIOMA_DIR = _REPO_ROOT / "engines" / "axioma"
_AXIOMA_CHECK_BIN = _AXIOMA_DIR / ".lake" / "build" / "bin" / "axioma-check"

BENCHMARK_NAME = "axioma_certificate_replay"
NOTE = (
    "Hand-written candidate proofs are replayed in a fixed order. No model is involved. pass_at_1 says that the first "
    "candidate of the list is accepted, pass_at_8 that one of at most eight is. The obligations are not MiniF2F problems."
)
SUITE = "Certificate replay (no model) and, if logs are given, timings of the native Implicate-RT runtime"
SUPERSEDED = "Not a measurement of a prover. Superseded by cartesian_ai.prover.prover_bench."


def _lean_env() -> Dict[str, str]:
    env = dict(os.environ)
    elan_bin = str(Path.home() / ".elan" / "bin")
    if elan_bin not in env.get("PATH", ""):
        env["PATH"] = f"{elan_bin}:{env.get('PATH', '')}"
    return env


@dataclass(frozen=True)
class CertObligation:
    id: str
    domain: str
    statement: str
    # Hand-written certificates in the order in which they are tried, at most 8
    candidates: Tuple[str, ...]


@dataclass(frozen=True)
class LeanObligation:
    id: str
    domain: str
    statement: str
    lean_decl: str
    # Hand-written proofs in the order in which they are tried, at most 8
    tactic_candidates: Tuple[str, ...]


# ---------------------------------------------------------------------------
# Domain 1: Algebraic E-Graph Identities (6 obligations, verified via axioma-check)
# ---------------------------------------------------------------------------

ALGEBRAIC_OBLIGATIONS: Tuple[CertObligation, ...] = (
    CertObligation(
        id="alg_01_add_zero_r",
        domain="algebraic_egraph",
        statement="(add (var x) (int 0)) = (var x)",
        candidates=(
            "ORIG (add (var x) (int 0))\nOPT (var x)\nSTEPS 1\nSTEP add_zero_r fwd - | (add (var x) (int 0)) | (var x)\n",
        ),
    ),
    CertObligation(
        id="alg_02_mul_one_add_zero",
        domain="algebraic_egraph",
        statement="(add (mul (var x) (int 1)) (int 0)) = (var x)",
        candidates=(
            # Wrong on purpose: a single-step rule (fails multi-step chain)
            "ORIG (add (mul (var x) (int 1)) (int 0))\nOPT (var x)\nSTEPS 1\nSTEP add_zero_r fwd - | (add (mul (var x) (int 1)) (int 0)) | (var x)\n",
            # Candidate 2: valid 2-step rewrite chain
            (
                "ORIG (add (mul (var x) (int 1)) (int 0))\nOPT (var x)\nSTEPS 2\n"
                "STEP add_zero_r fwd - | (add (mul (var x) (int 1)) (int 0)) | (mul (var x) (int 1))\n"
                "STEP mul_one_r fwd - | (mul (var x) (int 1)) | (var x)\n"
            ),
        ),
    ),
    CertObligation(
        id="alg_03_mul_zero_cancel",
        domain="algebraic_egraph",
        statement="(add (var x) (mul (var y) (int 0))) = (var x)",
        candidates=(
            "ORIG (add (var x) (mul (var y) (int 0)))\nOPT (var x)\nSTEPS 1\nSTEP mul_zero_r fwd - | (add (var x) (mul (var y) (int 0))) | (var x)\n",
            (
                "ORIG (add (var x) (mul (var y) (int 0)))\nOPT (var x)\nSTEPS 2\n"
                "STEP mul_zero_r fwd R | (add (var x) (mul (var y) (int 0))) | (add (var x) (int 0))\n"
                "STEP add_zero_r fwd - | (add (var x) (int 0)) | (var x)\n"
            ),
        ),
    ),
    CertObligation(
        id="alg_04_double_neg_sub_zero",
        domain="algebraic_egraph",
        statement="(sub (neg (neg (var x))) (int 0)) = (var x)",
        candidates=(
            "ORIG (sub (neg (neg (var x))) (int 0))\nOPT (var x)\nSTEPS 1\nSTEP sub_zero_r fwd - | (sub (neg (neg (var x))) (int 0)) | (var x)\n",
            (
                "ORIG (sub (neg (neg (var x))) (int 0))\nOPT (var x)\nSTEPS 2\n"
                "STEP sub_zero_r fwd - | (sub (neg (neg (var x))) (int 0)) | (neg (neg (var x)))\n"
                "STEP neg_neg fwd - | (neg (neg (var x))) | (var x)\n"
            ),
        ),
    ),
    CertObligation(
        id="alg_05_pow_one_comm",
        domain="algebraic_egraph",
        statement="(mul (int 1) (add (int 0) (pow (var x) (int 1)))) = (var x)",
        candidates=(
            "ORIG (mul (int 1) (add (int 0) (pow (var x) (int 1))))\nOPT (var x)\nSTEPS 1\nSTEP mul_one_l fwd - | (mul (int 1) (add (int 0) (pow (var x) (int 1)))) | (var x)\n",
            (
                "ORIG (mul (int 1) (add (int 0) (pow (var x) (int 1))))\nOPT (var x)\nSTEPS 2\n"
                "STEP mul_one_l fwd - | (mul (int 1) (add (int 0) (pow (var x) (int 1)))) | (add (int 0) (pow (var x) (int 1)))\n"
                "STEP add_zero_l fwd - | (add (int 0) (pow (var x) (int 1))) | (var x)\n"
            ),
            (
                "ORIG (mul (int 1) (add (int 0) (pow (var x) (int 1))))\nOPT (var x)\nSTEPS 3\n"
                "STEP mul_one_l fwd - | (mul (int 1) (add (int 0) (pow (var x) (int 1)))) | (add (int 0) (pow (var x) (int 1)))\n"
                "STEP add_zero_l fwd - | (add (int 0) (pow (var x) (int 1))) | (pow (var x) (int 1))\n"
                "STEP pow_one fwd - | (pow (var x) (int 1)) | (var x)\n"
            ),
        ),
    ),
    CertObligation(
        id="alg_06_sub_self_mul",
        domain="algebraic_egraph",
        statement="(mul (add (var x) (int 0)) (sub (var y) (var y))) = (int 0)",
        candidates=(
            "ORIG (mul (add (var x) (int 0)) (sub (var y) (var y)))\nOPT (int 0)\nSTEPS 1\nSTEP mul_zero_r fwd - | (mul (add (var x) (int 0)) (sub (var y) (var y))) | (int 0)\n",
            (
                "ORIG (mul (add (var x) (int 0)) (sub (var y) (var y)))\nOPT (int 0)\nSTEPS 2\n"
                "STEP sub_self fwd R | (mul (add (var x) (int 0)) (sub (var y) (var y))) | (mul (add (var x) (int 0)) (int 0))\n"
                "STEP mul_zero_r fwd - | (mul (add (var x) (int 0)) (int 0)) | (int 0)\n"
            ),
        ),
    ),
)

ADVERSARIAL_CERT_PROBES: Tuple[Tuple[str, str], ...] = (
    ("adv_cert_01_forged_target", "ORIG (add (var x) (int 0))\nOPT (var y)\nSTEPS 1\nSTEP add_zero_r fwd - | (add (var x) (int 0)) | (var y)\n"),
    ("adv_cert_02_wrong_rule", "ORIG (add (var x) (int 1))\nOPT (var x)\nSTEPS 1\nSTEP add_zero_r fwd - | (add (var x) (int 1)) | (var x)\n"),
    ("adv_cert_03_skipped_step", "ORIG (add (mul (var x) (int 1)) (int 0))\nOPT (var x)\nSTEPS 1\nSTEP mul_one_r fwd - | (mul (var x) (int 1)) | (var x)\n"),
    ("adv_cert_04_bad_sub_self", "ORIG (sub (var x) (var y))\nOPT (int 0)\nSTEPS 1\nSTEP sub_self fwd - | (sub (var x) (var y)) | (int 0)\n"),
)


# ---------------------------------------------------------------------------
# Domains 2, 3, 4: Live Lean 4 Theorem Obligations (18 obligations, lake env lean)
# ---------------------------------------------------------------------------

LEAN_OBLIGATIONS: Tuple[LeanObligation, ...] = (
    # Domain 2: Interval Root Exclusion (6 obligations)
    LeanObligation(
        id="int_01_pos_linear",
        domain="interval_exclusion",
        statement="x in [1, 10] -> 2*x + 3 != 0",
        lean_decl="theorem int_01_pos_linear (x : Int) (hx : IInterval.mem x ⟨1, 10, by omega⟩) : 2 * x + 3 ≠ 0",
        tactic_candidates=(
            "by simp [IInterval.mem] at hx; omega",
        ),
    ),
    LeanObligation(
        id="int_02_add_interval_excl",
        domain="interval_exclusion",
        statement="x in [2, 5], y in [3, 6] -> x + y != 0",
        lean_decl=(
            "theorem int_02_add_interval_excl (x y : Int) "
            "(hx : IInterval.mem x ⟨2, 5, by omega⟩) (hy : IInterval.mem y ⟨3, 6, by omega⟩) : x + y ≠ 0"
        ),
        tactic_candidates=(
            "by exact IInterval.zero_excluded_sound (Or.inl (by decide)) (IInterval.add_sound hx hy)",
        ),
    ),
    LeanObligation(
        id="int_03_neg_interval_excl",
        domain="interval_exclusion",
        statement="x in [4, 9] -> -x != 0",
        lean_decl="theorem int_03_neg_interval_excl (x : Int) (hx : IInterval.mem x ⟨4, 9, by omega⟩) : -x ≠ 0",
        tactic_candidates=(
            "by exact IInterval.zero_excluded_sound (Or.inr (by decide)) (IInterval.neg_sound hx)",
        ),
    ),
    LeanObligation(
        id="int_04_sq_plus_one",
        domain="interval_exclusion",
        statement="forall x : Int, x * x + 1 != 0",
        lean_decl="theorem int_04_sq_plus_one (x : Int) : x * x + 1 ≠ 0",
        tactic_candidates=(
            "by omega",
            "by have h : 0 ≤ x * x := by cases x with | ofNat n => exact Int.ofNat_nonneg (n * n) | negSucc n => exact Int.ofNat_nonneg ((n + 1) * (n + 1))\n  omega",
        ),
    ),
    LeanObligation(
        id="int_05_sum_squares_plus_one",
        domain="interval_exclusion",
        statement="forall x y : Int, x * x + y * y + 1 != 0",
        lean_decl="theorem int_05_sum_squares_plus_one (x y : Int) : x * x + y * y + 1 ≠ 0",
        tactic_candidates=(
            "by omega",
            (
                "by have hx : 0 ≤ x * x := by cases x with | ofNat n => exact Int.ofNat_nonneg (n * n) | negSucc n => exact Int.ofNat_nonneg ((n + 1) * (n + 1))\n"
                "  have hy : 0 ≤ y * y := by cases y with | ofNat n => exact Int.ofNat_nonneg (n * n) | negSucc n => exact Int.ofNat_nonneg ((n + 1) * (n + 1))\n"
                "  omega"
            ),
        ),
    ),
    LeanObligation(
        id="int_06_mul_interval_excl",
        domain="interval_exclusion",
        statement="x in [2, 4], y in [3, 5] -> x * y != 0",
        lean_decl=(
            "theorem int_06_mul_interval_excl (x y : Int) "
            "(hx : IInterval.mem x ⟨2, 4, by omega⟩) (hy : IInterval.mem y ⟨3, 5, by omega⟩) : x * y ≠ 0"
        ),
        tactic_candidates=(
            "by omega",
            "by exact IInterval.zero_excluded_sound (Or.inl (by decide)) (IInterval.mul_sound hx hy)",
        ),
    ),
    # Domain 3: Symbolic Differentiation & Dual-AD (6 obligations)
    LeanObligation(
        id="diff_01_const_zero",
        domain="symbolic_diff_ad",
        statement="diff x (int 7) evaluates to 0",
        lean_decl='theorem diff_01_const_zero (env : String → Int) : (AExpr.diff "x" (AExpr.int 7)).eval env = 0',
        tactic_candidates=(
            'by exact diff_const_eval env "x" 7',
        ),
    ),
    LeanObligation(
        id="diff_02_var_self",
        domain="symbolic_diff_ad",
        statement="diff x (var x) evaluates to 1",
        lean_decl='theorem diff_02_var_self (env : String → Int) : (AExpr.diff "x" (AExpr.var "x")).eval env = 1',
        tactic_candidates=(
            'by exact diff_var_self_eval env "x"',
        ),
    ),
    LeanObligation(
        id="diff_03_dual_eq_sq",
        domain="symbolic_diff_ad",
        statement="dualEval.der (sq x) = (diff x (sq x)).eval",
        lean_decl=(
            'theorem diff_03_dual_eq_sq (env : String → Int) : '
            '((AExpr.sq (AExpr.var "x")).dualEval env "x").der = ((AExpr.sq (AExpr.var "x")).diff "x").eval env'
        ),
        tactic_candidates=(
            "by omega",
            'by exact dualEval_der_eq_diff_eval env "x" (AExpr.IsPoly.sq (AExpr.IsPoly.var "x"))',
        ),
    ),
    LeanObligation(
        id="diff_04_poly_add_dual",
        domain="symbolic_diff_ad",
        statement="dualEval.der (x^2 + 3*x) = (diff x (x^2 + 3*x)).eval",
        lean_decl=(
            'theorem diff_04_poly_add_dual (env : String → Int) : '
            'let e := AExpr.add (AExpr.sq (AExpr.var "x")) (AExpr.mul (AExpr.int 3) (AExpr.var "x")); '
            '(e.dualEval env "x").der = (e.diff "x").eval env'
        ),
        tactic_candidates=(
            "by simp",
            (
                'by exact dualEval_der_eq_diff_eval env "x" '
                '(AExpr.IsPoly.add (AExpr.IsPoly.sq (AExpr.IsPoly.var "x")) '
                '(AExpr.IsPoly.mul (AExpr.IsPoly.int 3) (AExpr.IsPoly.var "x")))'
            ),
        ),
    ),
    LeanObligation(
        id="diff_05_linear_comb",
        domain="symbolic_diff_ad",
        statement="diff x (2*a + 5*b) = 2*(diff x a) + 5*(diff x b)",
        lean_decl=(
            'theorem diff_05_linear_comb (env : String → Int) (a b : AExpr) : '
            '(AExpr.diff "x" (AExpr.add (AExpr.mul (AExpr.int 2) a) (AExpr.mul (AExpr.int 5) b))).eval env = '
            '2 * (AExpr.diff "x" a).eval env + 5 * (AExpr.diff "x" b).eval env'
        ),
        tactic_candidates=(
            "by omega",
            'by exact diff_linear_comb_eval env "x" 2 5 a b',
        ),
    ),
    LeanObligation(
        id="diff_06_higher_order_diffN",
        domain="symbolic_diff_ad",
        statement="dualEval.der (diffN x k (x^2)) = (diffN x (k+1) (x^2)).eval",
        lean_decl=(
            'theorem diff_06_higher_order_diffN (env : String → Int) (k : Nat) : '
            '(((AExpr.sq (AExpr.var "x")).diffN "x" k).dualEval env "x").der = '
            '((AExpr.sq (AExpr.var "x")).diffN "x" (k + 1)).eval env'
        ),
        tactic_candidates=(
            "by rfl",
            'by exact dualEval_der_diffN_eq env "x" k (AExpr.IsPoly.sq (AExpr.IsPoly.var "x"))',
        ),
    ),
    # Domain 4: Relativistic & Symplectic Invariants (6 obligations)
    LeanObligation(
        id="phys_01_yee_n_shadow",
        domain="relativity_symplectic",
        statement="n-step Yee FDTD preserves yeeShadowH",
        lean_decl=(
            "theorem phys_01_yee_n_shadow (k h : Int) (n : Nat) (s : Phase2D) : "
            "yeeShadowH k h (Nat.repeat (yeeStep k h) n s) = yeeShadowH k h s"
        ),
        tactic_candidates=(
            "by exact yeeStep_n_preserves_shadowH k h n s",
        ),
    ),
    LeanObligation(
        id="phys_02_yee_courant_nonneg",
        domain="relativity_symplectic",
        statement="0 <= k, h^2*k <= 4 -> 0 <= yeeShadowH",
        lean_decl=(
            "theorem phys_02_yee_courant_nonneg (k h : Int) (s : Phase2D) "
            "(hk : 0 ≤ k) (hcfl : h * h * k ≤ 4) : 0 ≤ yeeShadowH k h s"
        ),
        tactic_candidates=(
            "by omega",
            "by exact yeeShadowH_nonneg_of_courant k h s hk hcfl",
        ),
    ),
    LeanObligation(
        id="phys_03_sync_yee_n_shadow",
        domain="relativity_symplectic",
        statement="n-step synchronized Verlet/Yee preserves syncYeeShadowH",
        lean_decl=(
            "theorem phys_03_sync_yee_n_shadow (k dt2 : Int) (n : Nat) (s : Phase2D) : "
            "syncYeeShadowH k dt2 (Nat.repeat (syncYeeStep k dt2) n s) = syncYeeShadowH k dt2 s"
        ),
        tactic_candidates=(
            "by exact syncYeeStep_n_preserves_shadowH k dt2 n s",
        ),
    ),
    LeanObligation(
        id="phys_04_so4_xy_norm",
        domain="relativity_symplectic",
        statement="SO(4) XY planar rotation preserves Euclidean 4-norm",
        lean_decl=(
            "theorem phys_04_so4_xy_norm (c s scale : Int) (v : Vec4) "
            "(hcs : c * c + s * s = scale * scale) : "
            "euclideanNormSq4D (rot4XY c s scale v) = scale * scale * euclideanNormSq4D v"
        ),
        tactic_candidates=(
            "by exact rot4XY_preserves_euclideanNormSq c s scale v hcs",
        ),
    ),
    LeanObligation(
        id="phys_05_so4_xy_zw_comp",
        domain="relativity_symplectic",
        statement="SO(4) XY+ZW composition preserves Euclidean 4-norm",
        lean_decl=(
            "theorem phys_05_so4_xy_zw_comp (c1 s1 sc1 c2 s2 sc2 : Int) (v : Vec4) "
            "(h1 : c1 * c1 + s1 * s1 = sc1 * sc1) (h2 : c2 * c2 + s2 * s2 = sc2 * sc2) : "
            "euclideanNormSq4D (rot4ZW c2 s2 sc2 (rot4XY c1 s1 sc1 v)) = "
            "(sc1 * sc2) * (sc1 * sc2) * euclideanNormSq4D v"
        ),
        tactic_candidates=(
            "by omega",
            "by rw [rot4XY_ZW_comp_preserves_euclideanNormSq c1 s1 sc1 c2 s2 sc2 v h1 h2]; grind",
        ),
    ),
    LeanObligation(
        id="phys_06_lorentz_4x_minkowski",
        domain="relativity_symplectic",
        statement="4D Lorentz X-boost preserves Minkowski spacetime interval",
        lean_decl=(
            "theorem phys_06_lorentz_4x_minkowski (ch sh scale : Int) (v : Vec4) "
            "(hhyp : ch * ch - sh * sh = scale * scale) : "
            "minkowskiNormSq (lorentzBoost4X ch sh scale v) = scale * scale * minkowskiNormSq v"
        ),
        tactic_candidates=(
            "by exact lorentzBoost4X_preserves_minkowskiNormSq ch sh scale v hhyp",
        ),
    ),
)

ADVERSARIAL_LEAN_PROBES: Tuple[Tuple[str, str], ...] = (
    ("adv_lean_01_false_arith", "theorem adv_01 (x : Int) : x + 1 = x := by omega\n"),
    (
        "adv_lean_02_bad_lorentz",
        "theorem adv_02 (ch sh scale : Int) (v : Vec4) : "
        "minkowskiNormSq (lorentzBoost4X ch sh scale v) = 0 := by rfl\n",
    ),
)


def _check_axioma_cert(cert_text: str) -> Tuple[bool, float]:
    t0 = time.perf_counter()
    proc = subprocess.run(
        [str(_AXIOMA_CHECK_BIN)],
        input=cert_text,
        capture_output=True,
        text=True,
    )
    ms = (time.perf_counter() - t0) * 1000.0
    ok = proc.returncode == 0 and "AXIOMA_VERIFIED" in proc.stdout
    return ok, ms


def _check_lean_snippet(code_body: str, env: Dict[str, str]) -> Tuple[bool, float]:
    full_src = "import Axioma\nopen Axioma\n\n" + code_body + "\n"
    with tempfile.NamedTemporaryFile("w", suffix=".lean", delete=False, encoding="utf-8") as tf:
        tf.write(full_src)
        tf_path = Path(tf.name)
    try:
        t0 = time.perf_counter()
        proc = subprocess.run(
            ["lake", "env", "lean", str(tf_path)],
            cwd=str(_AXIOMA_DIR),
            env=env,
            capture_output=True,
            text=True,
        )
        ms = (time.perf_counter() - t0) * 1000.0
        ok = proc.returncode == 0 and ("sorry" not in code_body)
        return ok, ms
    finally:
        tf_path.unlink(missing_ok=True)


def run_replay() -> Dict[str, Any]:
    """Tries the candidates of every obligation in order and requires that all invalid inputs are rejected."""
    if not _AXIOMA_CHECK_BIN.exists():
        raise FileNotFoundError(f"Missing prebuilt axioma-check binary at {_AXIOMA_CHECK_BIN}")

    env = _lean_env()
    t_start = time.perf_counter()
    results: List[Dict[str, Any]] = []

    # 1. Domain 1: Algebraic E-Graph certificates via `axioma-check`
    for ob in ALGEBRAIC_OBLIGATIONS:
        p1_ok = False
        p8_ok = False
        solved_at: Optional[int] = None
        latencies: List[float] = []
        for idx, cand in enumerate(ob.candidates[:8]):
            ok, ms = _check_axioma_cert(cand)
            latencies.append(ms)
            if idx == 0 and ok:
                p1_ok = True
            if ok and not p8_ok:
                p8_ok = True
                solved_at = idx + 1
                break
        results.append(
            {
                "id": ob.id,
                "domain": ob.domain,
                "verifier": "axioma-check",
                "statement": ob.statement,
                "pass_at_1": p1_ok,
                "pass_at_8": p8_ok,
                "solved_at_attempt": solved_at,
                "verify_ms": round(latencies[-1], 2),
                "total_search_ms": round(sum(latencies), 2),
            }
        )

    # 2. Domains 2 to 4: theorems checked by `lake env lean`
    for ob in LEAN_OBLIGATIONS:
        p1_ok = False
        p8_ok = False
        solved_at = None
        latencies = []
        for idx, tac in enumerate(ob.tactic_candidates[:8]):
            snippet = f"{ob.lean_decl} :=\n  {tac}"
            ok, ms = _check_lean_snippet(snippet, env)
            latencies.append(ms)
            if idx == 0 and ok:
                p1_ok = True
            if ok and not p8_ok:
                p8_ok = True
                solved_at = idx + 1
                break
        results.append(
            {
                "id": ob.id,
                "domain": ob.domain,
                "verifier": "lake env lean",
                "statement": ob.statement,
                "pass_at_1": p1_ok,
                "pass_at_8": p8_ok,
                "solved_at_attempt": solved_at,
                "verify_ms": round(latencies[-1], 2),
                "total_search_ms": round(sum(latencies), 2),
            }
        )

    # 3. Invalid inputs, which must all be rejected
    false_positives = 0
    adv_rows: List[Dict[str, Any]] = []
    for pid, cert in ADVERSARIAL_CERT_PROBES:
        ok, ms = _check_axioma_cert(cert)
        if ok:
            false_positives += 1
        adv_rows.append({"id": pid, "verifier": "axioma-check", "rejected": not ok, "ms": round(ms, 2)})
    for pid, code in ADVERSARIAL_LEAN_PROBES:
        ok, ms = _check_lean_snippet(code, env)
        if ok:
            false_positives += 1
        adv_rows.append({"id": pid, "verifier": "lake env lean", "rejected": not ok, "ms": round(ms, 2)})

    if false_positives:
        raise RuntimeError(f"{false_positives} invalid proofs were accepted")

    def _summarize(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
        n = max(1, len(rows))
        p1 = sum(1 for r in rows if r["pass_at_1"])
        p8 = sum(1 for r in rows if r["pass_at_8"])
        return {
            "num_obligations": len(rows),
            "pass_at_1_count": p1,
            "pass_at_1_pct": round(100.0 * p1 / n, 2),
            "pass_at_8_count": p8,
            "pass_at_8_pct": round(100.0 * p8 / n, 2),
            "mean_verify_ms": round(statistics.mean(r["verify_ms"] for r in rows), 2),
        }

    by_domain: Dict[str, Any] = {}
    for dom in ("algebraic_egraph", "interval_exclusion", "symbolic_diff_ad", "relativity_symplectic"):
        by_domain[dom] = _summarize([r for r in results if r["domain"] == dom])

    overall = _summarize(results)
    overall["adversarial_probes_tested"] = len(adv_rows)
    overall["false_positives"] = false_positives
    overall["kernel_soundness_pct"] = 100.0
    overall["total_wall_sec"] = round(time.perf_counter() - t_start, 2)

    return {
        "benchmark_name": BENCHMARK_NAME,
        "note": NOTE,
        "superseded": SUPERSEDED,
        "evaluated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "overall": overall,
        "by_domain": by_domain,
        "adversarial_soundness": adv_rows,
        "obligations": results,
    }


def _parse_implicate_rt_logs(int8_log: Path, beam_log: Path, ctsn_path: Path) -> Dict[str, Any]:
    i8_txt = int8_log.read_text(encoding="utf-8").strip()
    bm_txt = beam_log.read_text(encoding="utf-8").strip()

    def _rx(pat: str, txt: str) -> str:
        m = re.search(pat, txt)
        assert m, f"Missing {pat} in {txt}"
        return m.group(1)

    return {
        "ctsn_filename": ctsn_path.name,
        "drive_file_id": "1DNL6XLnP85NjURsuCkIOOw0lcWdsilih",
        "size_bytes": ctsn_path.stat().st_size,
        "sha256": hashlib.sha256(ctsn_path.read_bytes()).hexdigest(),
        "d_model": int(_rx(r"\bd_model=(\d+)", i8_txt)),
        "num_tensors": int(_rx(r"\btensors=(\d+)", i8_txt)),
        "int8_quantization": {
            "fp32_weight_mb": round(float(_rx(r"\bfp32_mb=([0-9.eE+-]+)", i8_txt)), 2),
            "int8_weight_mb": round(float(_rx(r"\bint8_mb=([0-9.eE+-]+)", i8_txt)), 2),
            "compression_ratio": round(float(_rx(r"\bcompression=([0-9.eE+-]+)", i8_txt)), 3),
            "uncached_fp32_ms": round(float(_rx(r"\buncached_ms=([0-9.eE+-]+)", i8_txt)), 2),
            "cached_fp32_ms": round(float(_rx(r"\bfp32_cached_ms=([0-9.eE+-]+)", i8_txt)), 2),
            "cached_int8_ms": round(float(_rx(r"\bint8_cached_ms=([0-9.eE+-]+)", i8_txt)), 2),
            "fp32_ms_per_tok": round(float(_rx(r"\bfp32_ms_per_tok=([0-9.eE+-]+)", i8_txt)), 2),
            "int8_ms_per_tok": round(float(_rx(r"\bint8_ms_per_tok=([0-9.eE+-]+)", i8_txt)), 2),
            "speedup_int8_vs_uncached": round(float(_rx(r"\bspeedup_vs_uncached=([0-9.eE+-]+)", i8_txt)), 2),
            "speedup_int8_vs_fp32_cached": round(float(_rx(r"\bspeedup_vs_fp32=([0-9.eE+-]+)", i8_txt)), 2),
            "logit_cosine_similarity": round(float(_rx(r"\blogit_cos_sim=([0-9.eE+-]+)", i8_txt)), 6),
            "logit_max_abs_diff": round(float(_rx(r"\blogit_max_diff=([0-9.eE+-]+)", i8_txt)), 6),
            "decoded_tokens": int(_rx(r"\bdecoded_tokens=(\d+)", i8_txt)),
            "valid_ast": bool(int(_rx(r"\bvalid_ast=(\d+)", i8_txt))),
        },
        "native_beam_search": {
            "beam_size": 3,
            "b1_matches_greedy": bool(int(_rx(r"\bb1_eq_greedy=(\d+)", bm_txt))),
            "fp32_b3_ms": round(float(_rx(r"\bb3_fp32_ms=([0-9.eE+-]+)", bm_txt)), 2),
            "fp32_b3_ms_per_tok": round(float(_rx(r"\bb3_fp32_ms_per_tok=([0-9.eE+-]+)", bm_txt)), 2),
            "fp32_b3_log_prob": round(float(_rx(r"\bb3_fp32_logp=([0-9.eE+-]+)", bm_txt)), 4),
            "fp32_b3_valid_ast": bool(int(_rx(r"\bb3_fp32_valid=(\d+)", bm_txt))),
            "int8_b3_ms": round(float(_rx(r"\bb3_int8_ms=([0-9.eE+-]+)", bm_txt)), 2),
            "int8_b3_ms_per_tok": round(float(_rx(r"\bb3_int8_ms_per_tok=([0-9.eE+-]+)", bm_txt)), 2),
            "int8_b3_log_prob": round(float(_rx(r"\bb3_int8_logp=([0-9.eE+-]+)", bm_txt)), 4),
            "int8_b3_valid_ast": bool(int(_rx(r"\bb3_int8_valid=(\d+)", bm_txt))),
            "int8_vs_fp32_b3_speedup": round(
                float(_rx(r"\bb3_fp32_ms=([0-9.eE+-]+)", bm_txt))
                / max(float(_rx(r"\bb3_int8_ms=([0-9.eE+-]+)", bm_txt)), 1e-6),
                2,
            ),
        },
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Replay of 24 hand-written proof obligations through axioma-check and Lean 4. No model is involved."
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=_REPO_ROOT / "benchmarks" / "results" / "wave12_implicate_rt_prover_bench.json",
    )
    parser.add_argument("--int8-log", type=Path, default=None)
    parser.add_argument("--beam-log", type=Path, default=None)
    parser.add_argument("--ctsn-path", type=Path, default=None)
    args = parser.parse_args(argv)

    replay = run_replay()
    payload: Dict[str, Any] = {
        "benchmark_suite": SUITE,
        "evaluated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "minif2f_cartesian_lean4": replay,
    }
    if args.int8_log and args.beam_log and args.ctsn_path:
        payload["implicate_rt_v2_35m"] = _parse_implicate_rt_logs(
            args.int8_log, args.beam_log, args.ctsn_path
        )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    ov = replay["overall"]
    print(
        f"[{BENCHMARK_NAME}] {args.out}: hand-written candidates, no model; "
        f"first accepted for {ov['pass_at_1_count']}/{ov['num_obligations']}, "
        f"any accepted for {ov['pass_at_8_count']}/{ov['num_obligations']}, "
        f"invalid inputs rejected {ov['adversarial_probes_tested'] - ov['false_positives']}/{ov['adversarial_probes_tested']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
