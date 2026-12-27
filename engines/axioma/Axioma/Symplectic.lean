import Axioma.Physics

/-!
  Axioma.Symplectic — Area preservation of splitting methods with ONE degree of freedom.

  The phase space is the plane `(q, p)`. A stage is a drift `q ↦ q + c dt p` or a kick
  `p ↦ p + d dt f(q)`. All statements are identities over an arbitrary commutative ring `K`, so
  the stage weights may be the irrational Yoshida weights when `K` is the field of real numbers.

  1. 2x2 matrices: `det2 (mul2 A B) = det2 A * det2 B` and `ω(M u, M v) = det2 M * ω(u, v)`.
  2. Linear force `f(q) = -k q` with one constant coefficient `k`: every finite sequence of drifts
     and kicks has determinant 1 and preserves `ω`. The Yoshida-4 step and its `n`-fold iteration
     are instances.
  3. Arbitrary force: for every pair of functions `f`, `f'` and every finite sequence of stages,
     the product of the stage Jacobians along the trajectory has determinant 1 and preserves `ω`
     (`jacobianAlong_det_one`). Every kick has its own entry `f'(q_i)`. Several steps, also of
     different size, are one longer sequence. If `f'` is the first-order coefficient of `f`, the
     product is the first-order part of the composed map (`applyStages_first_order`).

  Not covered: several degrees of freedom, forces that depend on time or momentum, limits and
  derivatives in the sense of analysis, conservation of energy, and rounding.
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

/-- Any finite sequence of drift and kick stages (Störmer–Verlet, Forest–Ruth, Yoshida-4,
    Yoshida-6, ...) has `det2 = 1` for the linear force `-k q`. For other forces see
    `jacobianAlong_det_one`. -/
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

/-- `n` steps of the Yoshida-4 pattern preserve the canonical 2-form `ω`, for the linear force
    `-k q` and any weights. -/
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

/-! ### Arbitrary force -/

/-- A drift, or a kick by the force `f`. -/
def stageMap (f : K → K) (dt : K) : StageOp K → Phase2D K → Phase2D K
  | .drift c, u => ⟨u.q + c * dt * u.p, u.p⟩
  | .kick d, u  => ⟨u.q, u.p + d * dt * f u.q⟩

/-- Jacobian of `stageMap` at `u`, where `f'` is the derivative of the force. -/
def stageJacobian (f' : K → K) (dt : K) : StageOp K → Phase2D K → Mat2 K
  | .drift c, _ => driftMat c dt
  | .kick d, u  => kickMat d dt (-f' u.q)

/-- Composition of a finite sequence of stages; the last one of the list acts first, as in
    `composeStages`. -/
def applyStages (f : K → K) (dt : K) : List (StageOp K) → Phase2D K → Phase2D K
  | [], u         => u
  | op :: rest, u => stageMap f dt op (applyStages f dt rest u)

/-- Product of the stage Jacobians, each taken at the point that the trajectory has reached. -/
def jacobianAlong (f f' : K → K) (dt : K) : List (StageOp K) → Phase2D K → Mat2 K
  | [], _         => idMat2
  | op :: rest, u =>
      mul2 (stageJacobian f' dt op (applyStages f dt rest u)) (jacobianAlong f f' dt rest u)

theorem stageJacobian_det_one (f' : K → K) (dt : K) (op : StageOp K) (u : Phase2D K) :
    det2 (stageJacobian f' dt op u) = 1 := by
  cases op with
  | drift c => exact driftMat_det_one c dt
  | kick d  => exact kickMat_det_one d dt _

/-- **Area preservation for an arbitrary force.** The Jacobian of any finite sequence of drifts
    and kicks has determinant 1 at every point. Nothing is assumed about `f` and `f'`. -/
theorem jacobianAlong_det_one (f f' : K → K) (dt : K) (u : Phase2D K) :
    ∀ ops : List (StageOp K), det2 (jacobianAlong f f' dt ops u) = 1
  | []         => det2_id
  | op :: rest =>
      det2_mul_one _ _ (stageJacobian_det_one f' dt op _) (jacobianAlong_det_one f f' dt u rest)

theorem jacobianAlong_preserves_omega (f f' : K → K) (dt : K) (ops : List (StageOp K))
    (s u v : Phase2D K) :
    symplecticForm (applyMat2 (jacobianAlong f f' dt ops s) u)
        (applyMat2 (jacobianAlong f f' dt ops s) v) = symplecticForm u v :=
  unit_det_preserves_omega _ (jacobianAlong_det_one f f' dt s ops) u v

/-- One kick-drift-kick step (Störmer–Verlet) with an arbitrary force. -/
theorem kickDriftKick_det_one (f f' : K → K) (d₁ c d₂ dt : K) (u : Phase2D K) :
    det2 (jacobianAlong f f' dt [.kick d₂, .drift c, .kick d₁] u) = 1 :=
  jacobianAlong_det_one f f' dt u _

/-- The hypothesis of the next theorem holds for nonlinear forces, for example `f(q) = q³`. -/
example (e : K) (he : e * e = 0) (q a : K) :
    (q + e * a) * (q + e * a) * (q + e * a) = q * q * q + e * (3 * (q * q) * a) := by grind

/-- Chain rule. If `f(q + e a) = f(q) + e f'(q) a` for a fixed `e` and all `q`, `a`, then the
    composed map expands in the same way with the matrix `jacobianAlong`. With `e` the unit of the
    dual numbers, `e² = 0`, the hypothesis says that `f'` is the derivative of `f`. -/
theorem applyStages_first_order (f f' : K → K) (dt e : K)
    (hf : ∀ q a, f (q + e * a) = f q + e * (f' q * a)) (u v : Phase2D K) :
    ∀ ops : List (StageOp K),
      let w := applyMat2 (jacobianAlong f f' dt ops u) v
      applyStages f dt ops ⟨u.q + e * v.q, u.p + e * v.p⟩ =
        ⟨(applyStages f dt ops u).q + e * w.q, (applyStages f dt ops u).p + e * w.p⟩
  | [] => by
      simp only [applyStages, jacobianAlong, applyMat2, idMat2, Phase2D.mk.injEq]; grind
  | op :: rest => by
      have ih := applyStages_first_order f f' dt e hf u v rest
      simp only at ih
      simp only [applyStages, jacobianAlong, applyMat2_mul, ih]
      cases op <;>
        simp only [stageMap, stageJacobian, applyMat2, driftMat, kickMat, hf, Phase2D.mk.injEq] <;>
        grind

end Axioma
