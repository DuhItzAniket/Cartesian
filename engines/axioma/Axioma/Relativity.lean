import Axioma.Physics

/-!
  Axioma.Relativity — Formally Verified 4D SO(4) Rotations, Hyperbolic Minkowski
  Lorentz Boosts, and Palindromic Yoshida Time-Reversibility Theorems.

  Identities of exact arithmetic over an arbitrary commutative ring `K` (`Int`, `Rat`, or the
  reals). With `K` a field and `scale = 1` they are the usual rotations and boosts; for integers
  `scale` carries the common denominator. Proven here:
  1. Exact Euclidean 4-norm preservation under planar SO(4) rotations (XY, ZW, XW)
     and multi-plane compositions mirroring `cartesian::spissitude::rotate_so4`.
  2. Exact Minkowski interval & bilinear inner-product invariance under 2D and 4D
     hyperbolic Lorentz boosts mirroring `cartesian::spissitude::lorentz_boost_x`.
  3. Exact time-reversibility of palindromic symmetric integrator compositions
     (`stepA ∘ stepB ∘ stepA`), covering Störmer-Verlet and 4th-order Yoshida schemes.
-/

namespace Axioma

open Lean.Grind

variable {K : Type} [CommRing K]

/-! ### 1. Exact 4D SO(4) Planar Rotations & Multi-Plane Compositions -/

/-- Exact integer-scaled SO(4) rotation in the XY plane (where `c² + s² = scale²`). -/
def rot4XY (c s scale : K) (v : Vec4 K) : Vec4 K :=
  ⟨c * v.x - s * v.y, s * v.x + c * v.y, scale * v.z, scale * v.w⟩

/-- Exact integer-scaled SO(4) rotation in the ZW plane (where `c² + s² = scale²`). -/
def rot4ZW (c s scale : K) (v : Vec4 K) : Vec4 K :=
  ⟨scale * v.x, scale * v.y, c * v.z - s * v.w, s * v.z + c * v.w⟩

/-- Exact integer-scaled SO(4) Ana–Kata rotation in the XW plane (where `c² + s² = scale²`). -/
def rot4XW (c s scale : K) (v : Vec4 K) : Vec4 K :=
  ⟨c * v.x - s * v.w, scale * v.y, scale * v.z, s * v.x + c * v.w⟩

theorem rot4XY_preserves_euclideanNormSq (c s scale : K) (v : Vec4 K)
    (hUnit : c * c + s * s = scale * scale) :
    euclideanNormSq4D (rot4XY c s scale v) = (scale * scale) * euclideanNormSq4D v := by
  cases v with
  | mk x y z w =>
      simp only [euclideanNormSq4D, rot4XY]
      grind

theorem rot4ZW_preserves_euclideanNormSq (c s scale : K) (v : Vec4 K)
    (hUnit : c * c + s * s = scale * scale) :
    euclideanNormSq4D (rot4ZW c s scale v) = (scale * scale) * euclideanNormSq4D v := by
  cases v with
  | mk x y z w =>
      simp only [euclideanNormSq4D, rot4ZW]
      grind

theorem rot4XW_preserves_euclideanNormSq (c s scale : K) (v : Vec4 K)
    (hUnit : c * c + s * s = scale * scale) :
    euclideanNormSq4D (rot4XW c s scale v) = (scale * scale) * euclideanNormSq4D v := by
  cases v with
  | mk x y z w =>
      simp only [euclideanNormSq4D, rot4XW]
      grind

/-- Independent orthogonal SO(4) rotation planes XY and ZW commute identically. -/
theorem rot4XY_ZW_comm (c1 s1 sc1 c2 s2 sc2 : K) (v : Vec4 K) :
    rot4ZW c2 s2 sc2 (rot4XY c1 s1 sc1 v) = rot4XY c1 s1 sc1 (rot4ZW c2 s2 sc2 v) := by
  cases v with
  | mk x y z w =>
      simp only [rot4XY, rot4ZW, Vec4.mk.injEq]
      grind

/-- Double-plane SO(4) rotation (XY followed by ZW) preserves the 4D Euclidean norm squared. -/
theorem rot4XY_ZW_comp_preserves_euclideanNormSq
    (c1 s1 sc1 c2 s2 sc2 : K) (v : Vec4 K)
    (h1 : c1 * c1 + s1 * s1 = sc1 * sc1)
    (h2 : c2 * c2 + s2 * s2 = sc2 * sc2) :
    euclideanNormSq4D (rot4ZW c2 s2 sc2 (rot4XY c1 s1 sc1 v)) =
      (sc1 * sc1) * (sc2 * sc2) * euclideanNormSq4D v := by
  rw [rot4ZW_preserves_euclideanNormSq c2 s2 sc2 _ h2]
  rw [rot4XY_preserves_euclideanNormSq c1 s1 sc1 _ h1]
  grind

/-- Full 3-plane SO(4) rotation (XY -> XW -> ZW, mirroring `cartesian::spissitude::rotate_so4`)
    preserves the 4D Euclidean norm squared exactly. -/
theorem rot4_three_plane_preserves_euclideanNormSq
    (c1 s1 sc1 c2 s2 sc2 c3 s3 sc3 : K) (v : Vec4 K)
    (h1 : c1 * c1 + s1 * s1 = sc1 * sc1)
    (h2 : c2 * c2 + s2 * s2 = sc2 * sc2)
    (h3 : c3 * c3 + s3 * s3 = sc3 * sc3) :
    euclideanNormSq4D (rot4ZW c3 s3 sc3 (rot4XW c2 s2 sc2 (rot4XY c1 s1 sc1 v))) =
      (sc1 * sc1) * (sc2 * sc2) * (sc3 * sc3) * euclideanNormSq4D v := by
  rw [rot4ZW_preserves_euclideanNormSq c3 s3 sc3 _ h3]
  rw [rot4XW_preserves_euclideanNormSq c2 s2 sc2 _ h2]
  rw [rot4XY_preserves_euclideanNormSq c1 s1 sc1 _ h1]
  grind

/-! ### 2. Exact 2D & 4D Hyperbolic Minkowski Lorentz Boost Invariance -/

/-- Exact 2D hyperbolic Minkowski Lorentz boost invariance (`ch² - sh² = scale²`). -/
theorem lorentzBoost2D_preserves_minkowski (ch sh scale ct x : K)
    (hHyp : ch * ch - sh * sh = scale * scale) :
    -(ch * ct - sh * x) * (ch * ct - sh * x) + (-sh * ct + ch * x) * (-sh * ct + ch * x) =
      (scale * scale) * (-(ct * ct) + x * x) := by
  grind

/-- Exact integer-scaled 4D Lorentz boost along the x-axis (convention `v.w = c*t`,
    matching `cartesian::spissitude::lorentz_boost_x`). -/
def lorentzBoost4X (ch sh scale : K) (v : Vec4 K) : Vec4 K :=
  ⟨ch * v.x - sh * v.w, scale * v.y, scale * v.z, ch * v.w - sh * v.x⟩

/-- 4D Lorentz boost along x preserves the Minkowski spacetime interval `-(ct)² + x² + y² + z²`. -/
theorem lorentzBoost4X_preserves_minkowskiNormSq (ch sh scale : K) (v : Vec4 K)
    (hHyp : ch * ch - sh * sh = scale * scale) :
    minkowskiNormSq (lorentzBoost4X ch sh scale v) = (scale * scale) * minkowskiNormSq v := by
  cases v with
  | mk x y z w =>
      simp only [minkowskiNormSq, lorentzBoost4X]
      grind

/-- 4D Lorentz boost along x preserves the full Minkowski bilinear inner product `η(u, v)`. -/
theorem lorentzBoost4X_preserves_minkowskiDot (ch sh scale : K) (u v : Vec4 K)
    (hHyp : ch * ch - sh * sh = scale * scale) :
    minkowskiDot (lorentzBoost4X ch sh scale u) (lorentzBoost4X ch sh scale v) =
      (scale * scale) * minkowskiDot u v := by
  cases u with
  | mk ux uy uz uw =>
      cases v with
      | mk vx vy vz vw =>
          simp only [minkowskiDot, lorentzBoost4X]
          grind

/-- Composition of two collinear x-axis Lorentz boosts preserves the Minkowski interval. -/
theorem lorentzBoost4X_comp_preserves_minkowskiNormSq
    (ch1 sh1 sc1 ch2 sh2 sc2 : K) (v : Vec4 K)
    (h1 : ch1 * ch1 - sh1 * sh1 = sc1 * sc1)
    (h2 : ch2 * ch2 - sh2 * sh2 = sc2 * sc2) :
    minkowskiNormSq (lorentzBoost4X ch2 sh2 sc2 (lorentzBoost4X ch1 sh1 sc1 v)) =
      (sc1 * sc1) * (sc2 * sc2) * minkowskiNormSq v := by
  rw [lorentzBoost4X_preserves_minkowskiNormSq ch2 sh2 sc2 _ h2]
  rw [lorentzBoost4X_preserves_minkowskiNormSq ch1 sh1 sc1 _ h1]
  grind

/-! ### 3. Discrete Yoshida / Palindromic Symmetric Composition Time-Reversibility -/

/-- Palindromic symmetric composition `stepA ∘ stepB ∘ stepA` (structural pattern of
    Störmer–Verlet and 4th-order Yoshida `S₂(w₁dt) ∘ S₂(w₀dt) ∘ S₂(w₁dt)`). -/
def palindromicComp {S : Type _} (stepA stepB : S → S) (s : S) : S :=
  stepA (stepB (stepA s))

/-- Inverse palindromic composition `stepA_inv ∘ stepB_inv ∘ stepA_inv`. -/
def palindromicCompInv {S : Type _} (stepA_inv stepB_inv : S → S) (s : S) : S :=
  stepA_inv (stepB_inv (stepA_inv s))

/-- An involution `R` conjugating both `stepA` and `stepB` conjugates their palindromic composition. -/
theorem compose_palindromic_conjugates {S : Type _}
    (R stepA stepA_inv stepB stepB_inv : S → S)
    (hConjA : ∀ s, R (stepA s) = stepA_inv (R s))
    (hConjB : ∀ s, R (stepB s) = stepB_inv (R s)) :
    ∀ s, R (palindromicComp stepA stepB s) = palindromicCompInv stepA_inv stepB_inv (R s) := by
  intro s
  simp only [palindromicComp, palindromicCompInv]
  rw [hConjA, hConjB, hConjA]

/-- Left-inverse property for palindromic composition. -/
theorem compose_palindromic_left_inv {S : Type _}
    (stepA stepA_inv stepB stepB_inv : S → S)
    (hInvA : ∀ s, stepA_inv (stepA s) = s)
    (hInvB : ∀ s, stepB_inv (stepB s) = s) :
    ∀ s, palindromicCompInv stepA_inv stepB_inv (palindromicComp stepA stepB s) = s := by
  intro s
  simp only [palindromicComp, palindromicCompInv]
  rw [hInvA, hInvB, hInvA]

/-- Palindromic Symmetric Composition Time-Reversibility Theorem (n steps):
    If involution `R` (`R ∘ R = id`) conjugates `stepA`/`stepB` to their inverses
    `stepA_inv`/`stepB_inv`, then `n` forward steps of the palindromic composition
    `stepA ∘ stepB ∘ stepA`, followed by `R`, `n` more steps, and `R`, returns
    identically to `s0`. -/
theorem compose_palindromic_reversible {S : Type _}
    (R stepA stepA_inv stepB stepB_inv : S → S)
    (hRevInvolutive : ∀ s, R (R s) = s)
    (hConjA : ∀ s, R (stepA s) = stepA_inv (R s))
    (hConjB : ∀ s, R (stepB s) = stepB_inv (R s))
    (hInvA : ∀ s, stepA_inv (stepA s) = s)
    (hInvB : ∀ s, stepB_inv (stepB s) = s) :
    ∀ (n : Nat) (s0 : S),
      R (Nat.repeat (palindromicComp stepA stepB) n
          (R (Nat.repeat (palindromicComp stepA stepB) n s0))) = s0 :=
  time_reversal_exact_return
    R
    (palindromicComp stepA stepB)
    (palindromicCompInv stepA_inv stepB_inv)
    hRevInvolutive
    (compose_palindromic_conjugates R stepA stepA_inv stepB stepB_inv hConjA hConjB)
    (compose_palindromic_left_inv stepA stepA_inv stepB stepB_inv hInvA hInvB)

end Axioma
