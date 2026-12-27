import Axioma.Interval
import Axioma.Physics

/-!
  Axioma.YeeFDTD — Staggered leapfrog (Yee) time stepping: discrete energy, area preservation
  and the Courant condition.

  The subject is one linear mode `q'' = -k q` advanced with time step `h`. This is what each
  spatial eigenmode of a linear Yee or leapfrog wave solver does, with `k = Ω²`. Conservation
  and area preservation are identities over an arbitrary commutative ring. Positivity and
  boundedness hold over every ordered commutative ring, in particular over `Rat` and the reals,
  so they cover every real step with `h² k` in `[0, 4]`, not only integer values.
  `yeeCourant_sharp` shows that the bound `4` cannot be improved for positivity: above it the
  discrete energy takes negative values. That the iteration then grows is not proven.

  `SymmetricWave` extends the conservation law from one mode to an arbitrary self-adjoint
  stiffness operator. All statements concern exact arithmetic. The C++ solvers `Wave2DSolver` and
  `MaxwellYee2D` run in floating point, include sources, masks and boundaries that are not
  modelled here, and conserve these quantities only up to rounding.
-/

namespace Axioma

open Lean.Grind

variable {K : Type} [CommRing K]

/-- Staggered Yee / symplectic-Euler single-mode resonator update with stiffness `k`
    (eigenvalue `Ω²`) and timestep parameter `h`:
      `q' = q + h * p`
      `p' = p - h * k * q'` -/
def yeeStep (k h : K) (s : Phase2D K) : Phase2D K :=
  let q' := s.q + h * s.p
  let p' := s.p - h * k * q'
  ⟨q', p'⟩

/-- Exact discrete modified (shadow) Hamiltonian for the staggered Yee resonator:
      `H_shadow(q, p) = p² + k·q² + h·k·q·p`. -/
def yeeShadowH (k h : K) (s : Phase2D K) : K :=
  s.p * s.p + k * s.q * s.q + h * k * s.q * s.p

/-- Single-step exact invariance of `yeeShadowH` under `yeeStep`. -/
theorem yeeStep_preserves_shadowH (k h : K) (s : Phase2D K) :
    yeeShadowH k h (yeeStep k h s) = yeeShadowH k h s := by
  cases s with
  | mk q p =>
      simp only [yeeShadowH, yeeStep]
      grind

/-- Multi-step exact invariance of `yeeShadowH` across arbitrarily many `n` Yee steps
    (derived via `invariant_preserved_n_steps`). -/
theorem yeeStep_n_preserves_shadowH (k h : K) :
    ∀ (n : Nat) (s0 : Phase2D K),
      yeeShadowH k h (Nat.repeat (yeeStep k h) n s0) = yeeShadowH k h s0 :=
  invariant_preserved_n_steps (yeeStep k h) (yeeShadowH k h) (yeeStep_preserves_shadowH k h)

/-- Exact symplectic 2-form / phase-space area preservation (`det = 1`) of `yeeStep`. -/
theorem yeeStep_det_one (k h : K) (u v : Phase2D K) :
    symplecticForm (yeeStep k h u) (yeeStep k h v) = symplecticForm u v := by
  cases u with
  | mk uq up =>
      cases v with
      | mk vq vp =>
          simp only [symplecticForm, yeeStep]
          grind

/-- Iterated `n`-step discrete Liouville invariance for the staggered Yee map. -/
theorem yeeStep_n_preserves_symplecticForm (k h : K) :
    ∀ (n : Nat) (u v : Phase2D K),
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
theorem yeeShadowH_courant_decomposition (k h : K) (s : Phase2D K) :
    4 * yeeShadowH k h s =
      (2 * s.p + h * k * s.q) * (2 * s.p + h * k * s.q) +
      k * (4 - h * h * k) * (s.q * s.q) := by
  cases s with
  | mk q p =>
      simp only [yeeShadowH]
      grind

section Ordered

variable [LE K] [LT K] [Std.LawfulOrderLT K] [Std.IsLinearOrder K] [OrderedRing K]

/-- **Courant condition, positivity.** If `k ≥ 0` and `h² k ≤ 4` then the discrete energy is
    non-negative at every state. -/
theorem yeeShadowH_nonneg_of_courant (k h : K) (s : Phase2D K)
    (hk : 0 ≤ k) (hcfl : h * h * k ≤ 4) :
    0 ≤ yeeShadowH k h s := by
  have hdecomp := yeeShadowH_courant_decomposition k h s
  have hsq1 := mul_self_nonneg (2 * s.p + h * k * s.q)
  have hsq2 := mul_self_nonneg s.q
  have hdiff : 0 ≤ 4 - h * h * k := by grind
  have hterm2 := OrderedRing.mul_nonneg (OrderedRing.mul_nonneg hk hdiff) hsq2
  generalize yeeShadowH k h s = E at *
  grind

/-- **Courant condition, stability.** The displacement stays bounded for all time by the initial
    discrete energy: `k (4 - h² k) q_n² ≤ 4 H(s₀)` for every `n`. The bound is informative when
    `k > 0` and `h² k < 4`. -/
theorem yeeStep_n_bounded (k h : K) (n : Nat) (s0 : Phase2D K) :
    let s := Nat.repeat (yeeStep k h) n s0
    k * (4 - h * h * k) * (s.q * s.q) ≤ 4 * yeeShadowH k h s0 := by
  intro s
  have hcons := yeeStep_n_preserves_shadowH k h n s0
  have hdecomp := yeeShadowH_courant_decomposition k h s
  have hsq := mul_self_nonneg (2 * s.p + h * k * s.q)
  have : yeeShadowH k h s = yeeShadowH k h s0 := hcons
  grind

/-- **Sharpness.** For `k > 0` and `h² k > 4` the discrete energy takes a negative value, so it
    no longer bounds the state. -/
theorem yeeCourant_sharp (k h : K) (hk : 0 < k) (hcfl : 4 < h * h * k) :
    ∃ s : Phase2D K, yeeShadowH k h s < 0 := by
  refine ⟨⟨2, -(h * k)⟩, ?_⟩
  have hneg : 4 - h * h * k < 0 := by grind
  have hprod := OrderedRing.mul_neg_of_pos_of_neg hk hneg
  have hval : yeeShadowH k h ⟨2, -(h * k)⟩ = k * (4 - h * h * k) := by
    simp only [yeeShadowH]; grind
  rw [hval]; exact hprod

end Ordered

/-- A step size of one half at unit stiffness, `h² k = 1/4`. -/
example (s : Phase2D Rat) : 0 ≤ yeeShadowH 1 (1 / 2) s :=
  yeeShadowH_nonneg_of_courant 1 (1 / 2) s (by decide) (by grind)

/-! ### Arbitrary self-adjoint stiffness operators -/

/-- A state space `V` with a symmetric bilinear form and a linear stiffness operator `A` that is
    self-adjoint for it. A spatially discretised linear wave equation is of this kind when its
    discrete difference operators satisfy summation by parts; that property has to be shown for
    each scheme and is a hypothesis here. -/
structure SymmetricWave (K : Type) [CommRing K] (V : Type) where
  add   : V → V → V
  smul  : K → V → V
  inner : V → V → K
  A     : V → V
  inner_comm : ∀ u v, inner u v = inner v u
  inner_add  : ∀ u v w, inner (add u v) w = inner u w + inner v w
  inner_smul : ∀ c u v, inner (smul c u) v = c * inner u v
  A_symm     : ∀ u v, inner (A u) v = inner u (A v)

/-- One leapfrog step `q' = q + h p`, `p' = p - h A q'`. -/
def SymmetricWave.step {V : Type} (W : SymmetricWave K V) (h : K) (s : V × V) : V × V :=
  let q' := W.add s.1 (W.smul h s.2)
  (q', W.add s.2 (W.smul (-h) (W.A q')))

/-- Discrete energy `⟨p, p⟩ + ⟨q, A q⟩ + h ⟨p, A q⟩`. -/
def SymmetricWave.energy {V : Type} (W : SymmetricWave K V) (h : K) (s : V × V) : K :=
  W.inner s.2 s.2 + W.inner s.1 (W.A s.1) + h * W.inner s.2 (W.A s.1)

theorem SymmetricWave.step_preserves_energy {V : Type} (W : SymmetricWave K V) (h : K)
    (s : V × V) : W.energy h (W.step h s) = W.energy h s := by
  obtain ⟨q, p⟩ := s
  simp only [SymmetricWave.energy, SymmetricWave.step]
  generalize hq' : W.add q (W.smul h p) = q'
  -- Expansion of forms whose left argument is one of the updated states.
  have hp (w : V) : W.inner (W.add p (W.smul (-h) (W.A q'))) w =
      W.inner p w + -h * W.inner (W.A q') w := by
    rw [W.inner_add, W.inner_smul]
  have hq (w : V) : W.inner q' w = W.inner q w + h * W.inner p w := by
    rw [← hq', W.inner_add, W.inner_smul]
  have e1 : W.inner (W.A q') (W.add p (W.smul (-h) (W.A q'))) =
      W.inner p (W.A q') + -h * W.inner (W.A q') (W.A q') := by
    rw [W.inner_comm, hp]
  have e2 : W.inner p (W.add p (W.smul (-h) (W.A q'))) =
      W.inner p p + -h * W.inner p (W.A q') := by
    rw [W.inner_comm, hp, W.inner_comm (W.A q') p]
  have e3 : W.inner q (W.A q') = W.inner q (W.A q) + h * W.inner p (W.A q) := by
    rw [← W.A_symm, W.inner_comm, hq, W.inner_comm q, W.inner_comm p, W.A_symm, W.A_symm]
  rw [hp, e2, e1, hp, hq (W.A q'), e3]
  grind

theorem SymmetricWave.step_n_preserves_energy {V : Type} (W : SymmetricWave K V) (h : K) :
    ∀ (n : Nat) (s0 : V × V), W.energy h (Nat.repeat (W.step h) n s0) = W.energy h s0 :=
  invariant_preserved_n_steps (W.step h) (W.energy h) (W.step_preserves_energy h)

/-- Two modes coupled by the symmetric matrix `[[a, b], [b, d]]`: a concrete instance that is not
    a scalar resonator. -/
def coupledPair (a b d : K) : SymmetricWave K (K × K) where
  add u v := (u.1 + v.1, u.2 + v.2)
  smul c u := (c * u.1, c * u.2)
  inner u v := u.1 * v.1 + u.2 * v.2
  A u := (a * u.1 + b * u.2, b * u.1 + d * u.2)
  inner_comm u v := by grind
  inner_add u v w := by grind
  inner_smul c u v := by grind
  A_symm u v := by grind

/-- Synchronized half-step Yee / Velocity-Verlet resonator update with half-step `dt2`
    (full timestep `dt = 2 * dt2`, directly mirroring `Wave2DSolver` and `MaxwellYee2D`):
      `p_half = p - dt2 * k * q`
      `q'     = q + 2 * dt2 * p_half`
      `p'     = p_half - dt2 * k * q'` -/
def syncYeeStep (k dt2 : K) (s : Phase2D K) : Phase2D K :=
  let p_half := s.p - dt2 * k * s.q
  let q' := s.q + 2 * dt2 * p_half
  let p' := p_half - dt2 * k * q'
  ⟨q', p'⟩

/-- Exact discrete shadow Hamiltonian for synchronized Velocity-Verlet / Yee FDTD:
      `H_sync(q, p) = p² + k·q² - (dt2·k·q)²`
    (equals `2 · [0.5·p² + 0.5·k·q² - (dt²/8)·(k·q)²]`). -/
def syncYeeShadowH (k dt2 : K) (s : Phase2D K) : K :=
  s.p * s.p + k * s.q * s.q - (dt2 * dt2) * (k * k) * (s.q * s.q)

theorem syncYeeStep_preserves_shadowH (k dt2 : K) (s : Phase2D K) :
    syncYeeShadowH k dt2 (syncYeeStep k dt2 s) = syncYeeShadowH k dt2 s := by
  cases s with
  | mk q p =>
      simp only [syncYeeShadowH, syncYeeStep]
      grind

theorem syncYeeStep_n_preserves_shadowH (k dt2 : K) :
    ∀ (n : Nat) (s0 : Phase2D K),
      syncYeeShadowH k dt2 (Nat.repeat (syncYeeStep k dt2) n s0) = syncYeeShadowH k dt2 s0 :=
  invariant_preserved_n_steps (syncYeeStep k dt2) (syncYeeShadowH k dt2) (syncYeeStep_preserves_shadowH k dt2)

theorem syncYeeStep_det_one (k dt2 : K) (u v : Phase2D K) :
    symplecticForm (syncYeeStep k dt2 u) (syncYeeStep k dt2 v) = symplecticForm u v := by
  cases u with
  | mk uq up =>
      cases v with
      | mk vq vp =>
          simp only [symplecticForm, syncYeeStep]
          grind

end Axioma
