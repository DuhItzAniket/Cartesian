import Axioma.Physics

/-!
  Axioma.Symplectic — Formally Verified 2x2 Jacobian Symplectic Composition &
  Multi-Stage Yoshida-4 Phase-Space Area Preservation Theorems.

  Exact identities over an arbitrary commutative ring `K`. In particular the stage weights `c_i`,
  `d_i` may be the irrational Yoshida weights when `K` is the field of real numbers.
  Proven here:
  1. Multiplicativity of 2x2 Jacobian determinants (`det2 (mul2 A B) = det2 A * det2 B`)
     and exact scaling of the canonical 2-form `ω(M u, M v) = det2 M * ω(u, v)`.
  2. Unit Jacobian determinant (`det2 = 1`) and exact 2-form preservation for canonical
     drift `D(c, dt)` and kick `K(d, dt, k)` shear maps.
  3. Arbitrary `m`-stage alternating drift–kick composition and the 4-stage Yoshida-4
     symplectic integrator preserve `ω` identically across arbitrarily many `n` steps.
-/

namespace Axioma

open Lean.Grind

variable {K : Type} [CommRing K]

/-- 2x2 Jacobian matrix `[[a, b], [c, d]]` acting on 2D phase space `(q, p)`. -/
structure Mat2 (K : Type := Int) where
  a : K
  b : K
  c : K
  d : K
  deriving DecidableEq, Repr

/-- Identity 2x2 matrix. -/
def idMat2 : Mat2 K := ⟨1, 0, 0, 1⟩

/-- Determinant `a*d - b*c` of a 2x2 matrix. -/
def det2 (M : Mat2 K) : K :=
  M.a * M.d - M.b * M.c

/-- Matrix multiplication `A * B` for 2x2 Jacobian matrices. -/
def mul2 (A B : Mat2 K) : Mat2 K :=
  ⟨A.a * B.a + A.b * B.c,
   A.a * B.b + A.b * B.d,
   A.c * B.a + A.d * B.c,
   A.c * B.b + A.d * B.d⟩

/-- Linear action of a 2x2 Jacobian matrix on a 2D canonical phase-space vector `(q, p)`. -/
def applyMat2 (M : Mat2 K) (u : Phase2D K) : Phase2D K :=
  ⟨M.a * u.q + M.b * u.p, M.c * u.q + M.d * u.p⟩

theorem det2_id : det2 (idMat2 : Mat2 K) = 1 := by
  simp only [det2, idMat2]; grind

/-- Exact multiplicativity of 2x2 determinants: `det(A B) = det(A) det(B)`. -/
theorem det2_mul (A B : Mat2 K) : det2 (mul2 A B) = det2 A * det2 B := by
  cases A; cases B; simp only [det2, mul2]; grind

/-- Composition of two unit-determinant symplectic matrices has unit determinant. -/
theorem det2_mul_one (A B : Mat2 K) (hA : det2 A = 1) (hB : det2 B = 1) :
    det2 (mul2 A B) = 1 := by
  rw [det2_mul, hA, hB]
  grind

/-- Matrix multiplication corresponds to composition of linear phase-space maps. -/
theorem applyMat2_mul (A B : Mat2 K) (u : Phase2D K) :
    applyMat2 (mul2 A B) u = applyMat2 A (applyMat2 B u) := by
  cases A; cases B; cases u; simp only [applyMat2, mul2, Phase2D.mk.injEq]; grind

/-- Fundamental symplectic area scaling law: `ω(M u, M v) = det(M) · ω(u, v)`. -/
theorem applyMat2_symplecticForm (M : Mat2 K) (u v : Phase2D K) :
    symplecticForm (applyMat2 M u) (applyMat2 M v) = det2 M * symplecticForm u v := by
  cases M; cases u; cases v; simp only [symplecticForm, applyMat2, det2]; grind

/-- Any 2x2 Jacobian with `det2 M = 1` preserves the canonical 2-form `ω` identically. -/
theorem unit_det_preserves_omega (M : Mat2 K) (hM : det2 M = 1) (u v : Phase2D K) :
    symplecticForm (applyMat2 M u) (applyMat2 M v) = symplecticForm u v := by
  rw [applyMat2_symplecticForm, hM, Semiring.one_mul]

/-- Canonical drift shear Jacobian `D(c, dt) : (q, p) ↦ (q + c*dt*p, p)`. -/
def driftMat (c dt : K) : Mat2 K := ⟨1, c * dt, 0, 1⟩

/-- Canonical kick shear Jacobian `K(d, dt, k) : (q, p) ↦ (q, p - d*dt*k*q)`. -/
def kickMat (d dt k : K) : Mat2 K := ⟨1, 0, -(d * dt * k), 1⟩

theorem driftMat_det_one (c dt : K) : det2 (driftMat c dt) = 1 := by
  simp only [det2, driftMat]; grind

theorem kickMat_det_one (d dt k : K) : det2 (kickMat d dt k) = 1 := by
  simp only [det2, kickMat]; grind

theorem driftMat_preserves_omega (c dt : K) (u v : Phase2D K) :
    symplecticForm (applyMat2 (driftMat c dt) u) (applyMat2 (driftMat c dt) v) =
      symplecticForm u v :=
  unit_det_preserves_omega (driftMat c dt) (driftMat_det_one c dt) u v

theorem kickMat_preserves_omega (d dt k : K) (u v : Phase2D K) :
    symplecticForm (applyMat2 (kickMat d dt k) u) (applyMat2 (kickMat d dt k) v) =
      symplecticForm u v :=
  unit_det_preserves_omega (kickMat d dt k) (kickMat_det_one d dt k) u v

/-- Elementary operator in a multi-stage splitting integrator (Drift or Kick). -/
inductive StageOp (K : Type := Int) where
  | drift (c : K)
  | kick  (d : K)
  deriving DecidableEq, Repr

def stageMat (dt k : K) : StageOp K → Mat2 K
  | .drift c => driftMat c dt
  | .kick d  => kickMat d dt k

theorem stageMat_det_one (dt k : K) (op : StageOp K) : det2 (stageMat dt k op) = 1 := by
  cases op with
  | drift c => exact driftMat_det_one c dt
  | kick d  => exact kickMat_det_one d dt k

/-- Compose an arbitrary finite sequence of drift/kick splitting stages. -/
def composeStages (dt k : K) : List (StageOp K) → Mat2 K
  | []         => idMat2
  | op :: rest => mul2 (stageMat dt k op) (composeStages dt k rest)

/-- General Splitting Symplecticity Theorem: ANY finite sequence of alternating drift
    and kick stages (Störmer–Verlet, Forest–Ruth, Yoshida-4, Yoshida-6, ...) has `det2 = 1`. -/
theorem composeStages_det_one (dt k : K) :
    ∀ (ops : List (StageOp K)), det2 (composeStages dt k ops) = 1
  | []         => det2_id
  | op :: rest =>
      det2_mul_one (stageMat dt k op) (composeStages dt k rest)
        (stageMat_det_one dt k op) (composeStages_det_one dt k rest)

theorem composeStages_preserves_omega (dt k : K) (ops : List (StageOp K)) (u v : Phase2D K) :
    symplecticForm (applyMat2 (composeStages dt k ops) u) (applyMat2 (composeStages dt k ops) v) =
      symplecticForm u v :=
  unit_det_preserves_omega (composeStages dt k ops) (composeStages_det_one dt k ops) u v

/-- 4-Stage Yoshida-4 Symplectic Integrator Jacobian (`D(c4) ∘ K(d3) ∘ D(c3) ∘ K(d2) ∘ D(c2) ∘ K(d1) ∘ D(c1)`),
    mirroring `cartesian::applicate::integrate_yoshida4`. -/
def yoshida4Mat (c1 c2 c3 c4 d1 d2 d3 dt k : K) : Mat2 K :=
  composeStages dt k [.drift c4, .kick d3, .drift c3, .kick d2, .drift c2, .kick d1, .drift c1]

theorem yoshida4Mat_det_one (c1 c2 c3 c4 d1 d2 d3 dt k : K) :
    det2 (yoshida4Mat c1 c2 c3 c4 d1 d2 d3 dt k) = 1 :=
  composeStages_det_one dt k _

theorem yoshida4Mat_preserves_omega (c1 c2 c3 c4 d1 d2 d3 dt k : K) (u v : Phase2D K) :
    symplecticForm
        (applyMat2 (yoshida4Mat c1 c2 c3 c4 d1 d2 d3 dt k) u)
        (applyMat2 (yoshida4Mat c1 c2 c3 c4 d1 d2 d3 dt k) v) =
      symplecticForm u v :=
  composeStages_preserves_omega dt k _ u v

/-- Multi-Step Yoshida-4 Discrete Liouville Theorem:
    Iterating any 4-stage Yoshida-4 symplectic map for arbitrary `n` discrete steps
    preserves the canonical 2-form `ω` identically (zero secular phase-space volume drift). -/
theorem yoshida_n_steps_preserves_omega (c1 c2 c3 c4 d1 d2 d3 dt k : K) :
    ∀ (n : Nat) (u v : Phase2D K),
      let step := applyMat2 (yoshida4Mat c1 c2 c3 c4 d1 d2 d3 dt k)
      symplecticForm (Nat.repeat step n u) (Nat.repeat step n v) = symplecticForm u v := by
  intro n
  induction n with
  | zero =>
      intro u v
      rfl
  | succ m ih =>
      intro u v
      dsimp only
      change symplecticForm
          (applyMat2 (yoshida4Mat c1 c2 c3 c4 d1 d2 d3 dt k)
            (Nat.repeat (applyMat2 (yoshida4Mat c1 c2 c3 c4 d1 d2 d3 dt k)) m u))
          (applyMat2 (yoshida4Mat c1 c2 c3 c4 d1 d2 d3 dt k)
            (Nat.repeat (applyMat2 (yoshida4Mat c1 c2 c3 c4 d1 d2 d3 dt k)) m v)) =
        symplecticForm u v
      rw [yoshida4Mat_preserves_omega]
      exact ih u v

end Axioma
