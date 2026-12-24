import Axioma.Physics

/-!
  Axioma.YeeFDTD — Formally Verified Staggered Leapfrog / Yee FDTD Shadow Hamiltonian
  Conservation, Symplectic Area Preservation, and Courant Stability Positivity.

  Proves in Lean 4's kernel the exact discrete energy conservation laws underlying
  `Applicate`'s `Wave2DSolver` (2D Klein–Gordon) and `MaxwellYee2D` (2D TMz Yee-FDTD).
-/

namespace Axioma

/-- Staggered Yee / symplectic-Euler single-mode resonator update with stiffness `k`
    (eigenvalue `Ω²`) and timestep parameter `h`:
      `q' = q + h * p`
      `p' = p - h * k * q'` -/
def yeeStep (k h : Int) (s : Phase2D) : Phase2D :=
  let q' := s.q + h * s.p
  let p' := s.p - h * k * q'
  ⟨q', p'⟩

/-- Exact discrete modified (shadow) Hamiltonian for the staggered Yee resonator:
      `H_shadow(q, p) = p² + k·q² + h·k·q·p`. -/
def yeeShadowH (k h : Int) (s : Phase2D) : Int :=
  s.p * s.p + k * s.q * s.q + h * k * s.q * s.p

/-- Single-step exact invariance of `yeeShadowH` under `yeeStep`. -/
theorem yeeStep_preserves_shadowH (k h : Int) (s : Phase2D) :
    yeeShadowH k h (yeeStep k h s) = yeeShadowH k h s := by
  cases s with
  | mk q p =>
      simp only [yeeShadowH, yeeStep]
      grind

/-- Multi-step exact invariance of `yeeShadowH` across arbitrarily many `n` Yee steps
    (derived via `invariant_preserved_n_steps`). -/
theorem yeeStep_n_preserves_shadowH (k h : Int) :
    ∀ (n : Nat) (s0 : Phase2D),
      yeeShadowH k h (Nat.repeat (yeeStep k h) n s0) = yeeShadowH k h s0 :=
  invariant_preserved_n_steps (yeeStep k h) (yeeShadowH k h) (yeeStep_preserves_shadowH k h)

/-- Exact symplectic 2-form / phase-space area preservation (`det = 1`) of `yeeStep`. -/
theorem yeeStep_det_one (k h : Int) (u v : Phase2D) :
    symplecticForm (yeeStep k h u) (yeeStep k h v) = symplecticForm u v := by
  cases u with
  | mk uq up =>
      cases v with
      | mk vq vp =>
          simp only [symplecticForm, yeeStep]
          grind

/-- Iterated `n`-step discrete Liouville invariance for the staggered Yee map. -/
theorem yeeStep_n_preserves_symplecticForm (k h : Int) :
    ∀ (n : Nat) (u v : Phase2D),
      symplecticForm (Nat.repeat (yeeStep k h) n u) (Nat.repeat (yeeStep k h) n v) =
      symplecticForm u v := by
  intro n
  induction n with
  | zero =>
      intro u v
      rfl
  | succ m ih =>
      intro u v
      change symplecticForm (yeeStep k h (Nat.repeat (yeeStep k h) m u))
                            (yeeStep k h (Nat.repeat (yeeStep k h) m v)) =
             symplecticForm u v
      rw [yeeStep_det_one, ih u v]

/-- Algebraic completion-of-the-square identity showing how the Courant condition
    `h²·k < 4` makes `yeeShadowH` positive semidefinite (Lyapunov stability). -/
theorem yeeShadowH_courant_decomposition (k h : Int) (s : Phase2D) :
    4 * yeeShadowH k h s =
      (2 * s.p + h * k * s.q) * (2 * s.p + h * k * s.q) +
      k * (4 - h * h * k) * (s.q * s.q) := by
  cases s with
  | mk q p =>
      simp only [yeeShadowH]
      grind

private theorem int_sq_nonneg (a : Int) : 0 ≤ a * a := by
  rcases Int.le_total 0 a with hpos | hneg
  · exact Int.mul_nonneg hpos hpos
  · have h : 0 ≤ (-a) * (-a) := Int.mul_nonneg (by omega) (by omega)
    have heq : (-a) * (-a) = a * a := by grind
    omega

/-- Discrete Courant Stability Positivity Theorem:
    Whenever stiffness `k ≥ 0` and the Courant bound `h²·k ≤ 4` holds,
    the modified shadow Hamiltonian satisfies `yeeShadowH k h s ≥ 0` everywhere. -/
theorem yeeShadowH_nonneg_of_courant (k h : Int) (s : Phase2D)
    (hk : 0 ≤ k) (hcfl : h * h * k ≤ 4) :
    0 ≤ yeeShadowH k h s := by
  have hdecomp := yeeShadowH_courant_decomposition k h s
  have hsq1 : 0 ≤ (2 * s.p + h * k * s.q) * (2 * s.p + h * k * s.q) := int_sq_nonneg _
  have hsq2 : 0 ≤ s.q * s.q := int_sq_nonneg _
  have hdiff : 0 ≤ 4 - h * h * k := by omega
  have hprod : 0 ≤ k * (4 - h * h * k) := Int.mul_nonneg hk hdiff
  have hterm2 : 0 ≤ k * (4 - h * h * k) * (s.q * s.q) := Int.mul_nonneg hprod hsq2
  omega

/-- Synchronized half-step Yee / Velocity-Verlet resonator update with half-step `dt2`
    (full timestep `dt = 2 * dt2`, directly mirroring `Wave2DSolver` and `MaxwellYee2D`):
      `p_half = p - dt2 * k * q`
      `q'     = q + 2 * dt2 * p_half`
      `p'     = p_half - dt2 * k * q'` -/
def syncYeeStep (k dt2 : Int) (s : Phase2D) : Phase2D :=
  let p_half := s.p - dt2 * k * s.q
  let q' := s.q + 2 * dt2 * p_half
  let p' := p_half - dt2 * k * q'
  ⟨q', p'⟩

/-- Exact discrete shadow Hamiltonian for synchronized Velocity-Verlet / Yee FDTD:
      `H_sync(q, p) = p² + k·q² - (dt2·k·q)²`
    (equals `2 · [0.5·p² + 0.5·k·q² - (dt²/8)·(k·q)²]`). -/
def syncYeeShadowH (k dt2 : Int) (s : Phase2D) : Int :=
  s.p * s.p + k * s.q * s.q - (dt2 * dt2) * (k * k) * (s.q * s.q)

theorem syncYeeStep_preserves_shadowH (k dt2 : Int) (s : Phase2D) :
    syncYeeShadowH k dt2 (syncYeeStep k dt2 s) = syncYeeShadowH k dt2 s := by
  cases s with
  | mk q p =>
      simp only [syncYeeShadowH, syncYeeStep]
      grind

theorem syncYeeStep_n_preserves_shadowH (k dt2 : Int) :
    ∀ (n : Nat) (s0 : Phase2D),
      syncYeeShadowH k dt2 (Nat.repeat (syncYeeStep k dt2) n s0) = syncYeeShadowH k dt2 s0 :=
  invariant_preserved_n_steps (syncYeeStep k dt2) (syncYeeShadowH k dt2) (syncYeeStep_preserves_shadowH k dt2)

theorem syncYeeStep_det_one (k dt2 : Int) (u v : Phase2D) :
    symplecticForm (syncYeeStep k dt2 u) (syncYeeStep k dt2 v) = symplecticForm u v := by
  cases u with
  | mk uq up =>
      cases v with
      | mk vq vp =>
          simp only [symplecticForm, syncYeeStep]
          grind

end Axioma
