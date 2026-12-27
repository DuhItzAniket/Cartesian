import Axioma.Physics
import Axioma.Calculus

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
     different size, are one longer sequence.
  4. In an ordered field, if `f'` is the derivative of `f` in the sense of limits, that product is the
     derivative of the composed map in the sense of limits (`applyStages_hasJacobianAt`). Every
     polynomial force satisfies the hypothesis (`polynomial_hasDerivAt`).
     `applyStages_first_order` is the algebraic counterpart for rings with an element `e² = 0`.

  Not covered: several degrees of freedom, forces that depend on time or momentum, conservation of
  energy, and rounding.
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

/-- The hypothesis of the next theorem holds for nonlinear forces if `e² = 0`, for example for
    `f(q) = q³`. -/
example (e : K) (he : e * e = 0) (q a : K) :
    (q + e * a) * (q + e * a) * (q + e * a) = q * q * q + e * (3 * (q * q) * a) := by grind

/-- Chain rule. If `f(q + e a) = f(q) + e f'(q) a` for a fixed `e` and all `q`, `a`, then the
    composed map expands in the same way with the matrix `jacobianAlong`. This is meant for the unit
    `e` of the dual numbers, `e² = 0`. In a field the hypothesis holds only for `e = 0` or an affine
    `f`; there `applyStages_hasJacobianAt` is the statement to use. -/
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

/-! ### The Jacobian as a derivative

  `jacobianAlong` is defined by a product of matrices. Here it is shown to be the derivative of the
  composed map in the sense of limits, over every ordered field, if `f'` is the derivative of `f`. -/

section Derivative

variable {K : Type} [Field K] [LE K] [LT K] [Std.LawfulOrderLT K] [Std.IsLinearOrder K]
  [OrderedRing K] [DecidableLE K]

/-- `m` is the derivative of `f` at `q`, in the sense of limits. -/
def HasDerivAt (f : K → K) (m q : K) : Prop :=
  ∀ ε, 0 < ε → ∃ δ, 0 < δ ∧ ∀ h, absVal h ≤ δ → absVal (f (q + h) - f q - h * m) ≤ ε * absVal h

/-- The norm `|q| + |p|`. -/
def Phase2D.size (v : Phase2D K) : K := absVal v.q + absVal v.p

/-- `M` is the derivative (Jacobian) of `F` at `u`, in the sense of limits. -/
def HasJacobianAt (F : Phase2D K → Phase2D K) (M : Mat2 K) (u : Phase2D K) : Prop :=
  ∀ ε, 0 < ε → ∃ δ, 0 < δ ∧ ∀ v : Phase2D K, v.size ≤ δ →
    Phase2D.size ⟨(F ⟨u.q + v.q, u.p + v.p⟩).q - (F u).q - (applyMat2 M v).q,
      (F ⟨u.q + v.q, u.p + v.p⟩).p - (F u).p - (applyMat2 M v).p⟩ ≤ ε * v.size

private theorem absVal_add_le (x y : K) : absVal (x + y) ≤ absVal x + absVal y := by
  simp only [absVal]; grind

private theorem absVal_mul (x y : K) : absVal (x * y) = absVal x * absVal y := by
  rcases Std.le_total (a := (0 : K)) (b := x) with hx | hx <;>
  rcases Std.le_total (a := (0 : K)) (b := y) with hy | hy
  · have := OrderedRing.mul_nonneg hx hy; simp only [absVal]; grind
  · have := OrderedRing.mul_nonneg hx (b := -y) (by grind); simp only [absVal]; grind
  · have := OrderedRing.mul_nonneg (a := -x) (by grind) hy; simp only [absVal]; grind
  · have := OrderedRing.mul_nonneg (a := -x) (b := -y) (by grind) (by grind)
    simp only [absVal]; grind

omit [DecidableLE K] in
private theorem exists_mul_le {ε m : K} (hε : 0 < ε) (hm : 0 < m) : ∃ δ, 0 < δ ∧ δ * m ≤ ε := by
  refine ⟨ε * m⁻¹, OrderedRing.mul_pos hε ((Field.IsOrdered.inv_pos_iff (R := K)).2 hm), ?_⟩
  rw [Semiring.mul_assoc, CommSemiring.mul_comm m⁻¹, Field.mul_inv_cancel (by grind),
    Semiring.mul_one]
  exact Std.le_refl _

omit [Std.LawfulOrderLT K] [OrderedRing K] [DecidableLE K] in
private theorem exists_le_both {a b : K} (ha : 0 < a) (hb : 0 < b) :
    ∃ c, 0 < c ∧ c ≤ a ∧ c ≤ b := by
  rcases Std.le_total (a := a) (b := b) with h | h
  · exact ⟨a, ha, Std.le_refl _, h⟩
  · exact ⟨b, hb, h, Std.le_refl _⟩

private theorem size_nonneg (v : Phase2D K) : 0 ≤ v.size := by
  have := absVal_nonneg v.q; have := absVal_nonneg v.p; simp only [Phase2D.size]; grind

private theorem size_add_le (u v : Phase2D K) :
    Phase2D.size ⟨u.q + v.q, u.p + v.p⟩ ≤ u.size + v.size := by
  have := absVal_add_le u.q v.q; have := absVal_add_le u.p v.p; simp only [Phase2D.size]; grind

/-- A matrix is a bounded map. -/
private theorem applyMat2_bounded (M : Mat2 K) :
    ∃ m, 0 < m ∧ ∀ v : Phase2D K, (applyMat2 M v).size ≤ m * v.size := by
  refine ⟨absVal M.a + absVal M.b + absVal M.c + absVal M.d + 1, ?_, fun v => ?_⟩
  · have h01 : (0 : K) < 1 := OrderedRing.zero_lt_one
    have := absVal_nonneg M.a; have := absVal_nonneg M.b
    have := absVal_nonneg M.c; have := absVal_nonneg M.d
    grind
  · have h1 := absVal_add_le (M.a * v.q) (M.b * v.p)
    have h2 := absVal_add_le (M.c * v.q) (M.d * v.p)
    simp only [absVal_mul] at h1 h2
    simp only [Phase2D.size, applyMat2]
    have hq := absVal_nonneg v.q
    have hp := absVal_nonneg v.p
    have := OrderedRing.mul_nonneg (absVal_nonneg M.a) hp
    have := OrderedRing.mul_nonneg (absVal_nonneg M.b) hq
    have := OrderedRing.mul_nonneg (absVal_nonneg M.c) hp
    have := OrderedRing.mul_nonneg (absVal_nonneg M.d) hq
    generalize absVal v.q = q at *
    generalize absVal v.p = p at *
    generalize absVal M.a = a at *
    generalize absVal M.b = b at *
    generalize absVal M.c = c at *
    generalize absVal M.d = d at *
    grind

/-- Chain rule for maps of the phase plane. -/
theorem HasJacobianAt.comp {F G : Phase2D K → Phase2D K} {M N : Mat2 K} {u : Phase2D K}
    (hG : HasJacobianAt G N (F u)) (hF : HasJacobianAt F M u) :
    HasJacobianAt (fun v => G (F v)) (mul2 N M) u := by
  intro ε hε
  have h01 : (0 : K) < 1 := OrderedRing.zero_lt_one
  obtain ⟨m, hm, hM⟩ := applyMat2_bounded M
  obtain ⟨n, hn, hN⟩ := applyMat2_bounded N
  -- One half of `ε` is for the error of `G`, the other for the error of `F`.
  obtain ⟨η, hη, hη2⟩ := exists_mul_le hε (m := 1 + 1) (by grind)
  obtain ⟨ε₂, hε₂, hε₂m⟩ := exists_mul_le hη (m := m + 1) (by grind)
  obtain ⟨t, ht, htn⟩ := exists_mul_le hη hn
  obtain ⟨ε₁, hε₁, hε₁t, hε₁1⟩ := exists_le_both ht h01
  obtain ⟨δ₂, hδ₂, hG⟩ := hG ε₂ hε₂
  obtain ⟨δ₁, hδ₁, hF⟩ := hF ε₁ hε₁
  obtain ⟨s, hs, hsm⟩ := exists_mul_le hδ₂ (m := m + 1) (by grind)
  obtain ⟨δ, hδ, hδ₁, hδs⟩ := exists_le_both hδ₁ hs
  refine ⟨δ, hδ, fun v hv => ?_⟩
  have hFv := hF v (Std.le_trans hv hδ₁)
  have hMv := hM v
  have hv0 := size_nonneg v
  generalize hu' : F ⟨u.q + v.q, u.p + v.p⟩ = u' at *
  -- The increment of `F` and its remainder.
  let w : Phase2D K := ⟨u'.q - (F u).q, u'.p - (F u).p⟩
  let r : Phase2D K := ⟨u'.q - (F u).q - (applyMat2 M v).q, u'.p - (F u).p - (applyMat2 M v).p⟩
  have hw : w.size ≤ (m + 1) * v.size := by
    have h := size_add_le (applyMat2 M v) r
    have e : (⟨(applyMat2 M v).q + r.q, (applyMat2 M v).p + r.p⟩ : Phase2D K) = w := by
      simp only [w, r, Phase2D.mk.injEq]; grind
    rw [e] at h
    have h1 := OrderedRing.mul_le_mul_of_nonneg_right hε₁1 hv0
    have h2 : r.size ≤ ε₁ * v.size := hFv
    grind
  have hwδ : w.size ≤ δ₂ := by
    have h1 := OrderedRing.mul_le_mul_of_nonneg_right (Std.le_trans hv hδs) (c := m + 1)
      (by grind)
    grind
  have hGw := hG w hwδ
  have e : (⟨(F u).q + w.q, (F u).p + w.p⟩ : Phase2D K) = u' := by
    simp only [w]; cases u'; simp only [Phase2D.mk.injEq]; grind
  rw [e] at hGw
  have hNr := hN r
  have hsum := size_add_le ⟨(G u').q - (G (F u)).q - (applyMat2 N w).q,
    (G u').p - (G (F u)).p - (applyMat2 N w).p⟩ (applyMat2 N r)
  have e2 : (⟨(G u').q - (G (F u)).q - (applyMat2 N w).q + (applyMat2 N r).q,
      (G u').p - (G (F u)).p - (applyMat2 N w).p + (applyMat2 N r).p⟩ : Phase2D K) =
      ⟨(G u').q - (G (F u)).q - (applyMat2 (mul2 N M) v).q,
       (G u').p - (G (F u)).p - (applyMat2 (mul2 N M) v).p⟩ := by
    rw [applyMat2_mul]
    simp only [applyMat2, w, r, Phase2D.mk.injEq]; grind
  simp only at hsum
  rw [e2] at hsum
  simp only [hu']
  have h1 := OrderedRing.mul_le_mul_of_nonneg_left hw (Std.le_of_lt hε₂)
  have h2 := OrderedRing.mul_le_mul_of_nonneg_right hε₂m hv0
  have h3 : n * r.size ≤ n * (ε₁ * v.size) :=
    OrderedRing.mul_le_mul_of_nonneg_left hFv (Std.le_of_lt hn)
  have h4 := OrderedRing.mul_le_mul_of_nonneg_right
    (OrderedRing.mul_le_mul_of_nonneg_right hε₁t (Std.le_of_lt hn)) hv0
  have h5 := OrderedRing.mul_le_mul_of_nonneg_right htn hv0
  have h6 := OrderedRing.mul_le_mul_of_nonneg_right hη2 hv0
  generalize v.size = V at *
  generalize w.size = W at *
  generalize r.size = Q at *
  grind

/-- A drift and a kick have the Jacobians `stageJacobian`. -/
theorem stageMap_hasJacobianAt {f f' : K → K} (hf : ∀ q, HasDerivAt f (f' q) q) (dt : K)
    (op : StageOp K) (u : Phase2D K) :
    HasJacobianAt (stageMap f dt op) (stageJacobian f' dt op u) u := by
  intro ε hε
  cases op with
  | drift c =>
      refine ⟨1, OrderedRing.zero_lt_one, fun v _ => ?_⟩
      have hz : absVal (0 : K) = 0 := by simp only [absVal]; grind
      have h := OrderedRing.mul_nonneg (Std.le_of_lt hε) (size_nonneg v)
      have e1 : u.q + v.q + c * dt * (u.p + v.p) - (u.q + c * dt * u.p) -
          (1 * v.q + c * dt * v.p) = 0 := by grind
      have e2 : u.p + v.p - u.p - (0 * v.q + 1 * v.p) = 0 := by grind
      simp only [stageMap, stageJacobian, applyMat2, driftMat, e1, e2]
      simp only [Phase2D.size, hz] at *
      grind
  | kick d =>
      have h01 : (0 : K) < 1 := OrderedRing.zero_lt_one
      have ha := absVal_nonneg (d * dt)
      obtain ⟨η, hη, hηε⟩ := exists_mul_le hε (m := absVal (d * dt) + 1) (by grind)
      obtain ⟨δ, hδ, hf⟩ := hf u.q η hη
      refine ⟨δ, hδ, fun v hv => ?_⟩
      have hq := absVal_nonneg v.q
      have hp := absVal_nonneg v.p
      have h1 := hf v.q (by simp only [Phase2D.size] at hv; grind)
      have hz : absVal (0 : K) = 0 := by simp only [absVal]; grind
      have e1 : u.q + v.q - u.q - (1 * v.q + 0 * v.p) = 0 := by grind
      have e2 : u.p + v.p + d * dt * f (u.q + v.q) - (u.p + d * dt * f u.q) -
          (-(d * dt * -f' u.q) * v.q + 1 * v.p) =
          (d * dt) * (f (u.q + v.q) - f u.q - v.q * f' u.q) := by grind
      simp only [stageMap, stageJacobian, applyMat2, kickMat, e1, e2]
      simp only [Phase2D.size, hz, absVal_mul]
      have h2 := OrderedRing.mul_le_mul_of_nonneg_left h1 ha
      have h3 := OrderedRing.mul_le_mul_of_nonneg_right hηε hq
      have h4 := OrderedRing.mul_nonneg (Std.le_of_lt hη) hq
      have h5 := OrderedRing.mul_nonneg (Std.le_of_lt hε) hp
      rw [absVal_mul] at *
      generalize absVal v.q = Q at *
      generalize absVal v.p = P at *
      grind

/-- **`jacobianAlong` is the Jacobian.** If `f'` is the derivative of `f`, the composed map is
    differentiable at every point and its derivative is the product of the stage Jacobians. -/
theorem applyStages_hasJacobianAt {f f' : K → K} (hf : ∀ q, HasDerivAt f (f' q) q) (dt : K)
    (u : Phase2D K) : ∀ ops : List (StageOp K),
      HasJacobianAt (applyStages f dt ops) (jacobianAlong f f' dt ops u) u
  | [] => fun ε hε => by
      refine ⟨1, OrderedRing.zero_lt_one, fun v _ => ?_⟩
      have hz : absVal (0 : K) = 0 := by simp only [absVal]; grind
      have h := OrderedRing.mul_nonneg (Std.le_of_lt hε) (size_nonneg v)
      have e1 : u.q + v.q - u.q - (1 * v.q + 0 * v.p) = 0 := by grind
      have e2 : u.p + v.p - u.p - (0 * v.q + 1 * v.p) = 0 := by grind
      simp only [applyStages, jacobianAlong, applyMat2, idMat2, e1, e2]
      simp only [Phase2D.size, hz] at *
      grind
  | op :: rest =>
      (stageMap_hasJacobianAt hf dt op (applyStages f dt rest u)).comp
        (applyStages_hasJacobianAt hf dt u rest)

/-- The hypothesis of `applyStages_hasJacobianAt` holds for every polynomial force, with the symbolic
    derivative as `f'`. -/
theorem polynomial_hasDerivAt (v : Valuation K) (x : String) {e : AExpr} (he : e.IsPoly) (q : K) :
    HasDerivAt (fun q => e.evalIn (v.shift x q)) ((e.diff x).evalIn (v.shift x q)) q := by
  intro ε hε
  obtain ⟨δ, h0, h⟩ := diff_is_limit (v.shift x q) x he hε
  refine ⟨δ, h0, fun t ht => ?_⟩
  have e1 : (v.shift x q).shift x t = v.shift x (q + t) := by
    simp only [Valuation.shift, Valuation.mk.injEq, and_true]
    funext s; split <;> grind
  have := h t ht
  rw [e1] at this
  exact this
end Derivative

end Axioma
