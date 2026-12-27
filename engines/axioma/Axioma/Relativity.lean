import Axioma.Physics

/-!
  Axioma.Relativity — Rotations in the coordinate planes of four-space, Lorentz boosts along the
  x-axis, and time reversal of palindromic compositions.

  Identities of exact arithmetic over an arbitrary commutative ring `K`. With `scale = 1` the maps
  are the usual rotations and boosts; for integers `scale` carries a common denominator, and the
  quadratic form is multiplied by `scale²`.

  1. A rotation in any of the six coordinate planes, and every finite composition of such
     rotations, preserves `x² + y² + z² + w²` (`rotPlanes_preserve_euclideanNormSq`). The planes
     xy, zw and xw, used by `cartesian::spissitude::rotate_so4`, also have theorems of their own.
     That these compositions make up all of SO(4) is not proven here.
  2. A boost along the x-axis preserves the Minkowski inner product, and two of them in a row the
     interval. Boosts in other directions are not treated here; `Axioma.Killing` treats the
     infinitesimal ones.
  3. If an involution conjugates two maps to their left inverses, `n` steps of `stepA ∘ stepB ∘
     stepA` are undone by reversing and running `n` more steps. The hypotheses are not checked
     for a particular integrator here; `leapfrogStep_exact_time_reversal` in `Axioma.Physics`
     does so for leapfrog with a linear force.
-/

namespace Axioma

open Lean.Grind

variable {K : Type} [CommRing K]

/-! ### 1. Rotations in coordinate planes and their compositions -/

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

/-- Rotation in the planes XY, XW and ZW in this order, as in `cartesian::spissitude::rotate_so4`,
    preserves the 4D Euclidean norm squared. -/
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

/-- The six coordinate planes of four-space. -/
inductive Plane4 where
  | xy | xz | xw | yz | yw | zw
  deriving DecidableEq, Repr

/-- Rotation in a coordinate plane by the angle with cosine `c` and sine `s`, multiplied by
    `scale`: the first axis of the plane turns towards the second. -/
structure PlaneRotation (K : Type := Int) where
  plane : Plane4
  c : K
  s : K
  scale : K

def PlaneRotation.apply (r : PlaneRotation K) (v : Vec4 K) : Vec4 K :=
  let ⟨plane, c, s, m⟩ := r
  match plane with
  | .xy => rot4XY c s m v
  | .xz => ⟨c * v.x - s * v.z, m * v.y, s * v.x + c * v.z, m * v.w⟩
  | .xw => rot4XW c s m v
  | .yz => ⟨m * v.x, c * v.y - s * v.z, s * v.y + c * v.z, m * v.w⟩
  | .yw => ⟨m * v.x, c * v.y - s * v.w, m * v.z, s * v.y + c * v.w⟩
  | .zw => rot4ZW c s m v

/-- `c² + s² = scale²`. -/
def PlaneRotation.IsRotation (r : PlaneRotation K) : Prop :=
  r.c * r.c + r.s * r.s = r.scale * r.scale

/-- A rotation in any coordinate plane preserves the quadratic form, up to the factor `scale²`. -/
theorem PlaneRotation.preserves_euclideanNormSq (r : PlaneRotation K) (hr : r.IsRotation)
    (v : Vec4 K) :
    euclideanNormSq4D (r.apply v) = (r.scale * r.scale) * euclideanNormSq4D v := by
  obtain ⟨plane, c, s, m⟩ := r
  simp only [PlaneRotation.IsRotation] at hr
  cases plane <;> simp only [PlaneRotation.apply, rot4XY, rot4XW, rot4ZW, euclideanNormSq4D] <;>
    grind

/-- Composition of a finite sequence of plane rotations; the first one of the list acts first. -/
def rotPlanes : List (PlaneRotation K) → Vec4 K → Vec4 K
  | [], v        => v
  | r :: rest, v => rotPlanes rest (r.apply v)

/-- Product of the factors `scale²`. -/
def scaleSq : List (PlaneRotation K) → K
  | []        => 1
  | r :: rest => r.scale * r.scale * scaleSq rest

theorem rotPlanes_euclideanNormSq :
    ∀ (rs : List (PlaneRotation K)) (_ : ∀ r ∈ rs, r.IsRotation) (v : Vec4 K),
      euclideanNormSq4D (rotPlanes rs v) = scaleSq rs * euclideanNormSq4D v
  | [], _, v => by simp only [rotPlanes, scaleSq]; grind
  | r :: rest, h, v => by
      simp only [rotPlanes, scaleSq]
      rw [rotPlanes_euclideanNormSq rest (fun t ht => h t (.tail _ ht)),
        r.preserves_euclideanNormSq (h r (.head _))]
      grind

/-- Every finite composition of rotations in coordinate planes, in any order, preserves
    `x² + y² + z² + w²`. -/
theorem rotPlanes_preserve_euclideanNormSq (rs : List (PlaneRotation K))
    (h : ∀ r ∈ rs, r.scale = 1 ∧ r.IsRotation) (v : Vec4 K) :
    euclideanNormSq4D (rotPlanes rs v) = euclideanNormSq4D v := by
  have hs : ∀ rs : List (PlaneRotation K), (∀ r ∈ rs, r.scale = 1 ∧ r.IsRotation) →
      scaleSq rs = 1 := by
    intro rs
    induction rs with
    | nil => intro _; rfl
    | cons r rest ih =>
        intro h
        rw [scaleSq, ih fun t ht => h t (.tail _ ht), (h r (.head _)).1]
        grind
  rw [rotPlanes_euclideanNormSq rs fun r hr => (h r hr).2, hs rs h, Semiring.one_mul]

/-! ### 2. Lorentz boosts along the x-axis -/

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

/-! ### 3. Time reversal of palindromic compositions -/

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

/-- Time reversal of a palindromic composition, `n` steps.
    If the involution `R` (`R ∘ R = id`) conjugates `stepA`/`stepB` to their inverses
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
