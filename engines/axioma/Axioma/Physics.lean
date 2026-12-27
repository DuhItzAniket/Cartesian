/-!
  Axioma.Physics — Iterated maps, linear leapfrog, and reflections of quadratic forms.

  1. Units: quantities carry their dimension (mass, length, time) in their type, and three
     products of dimensions are computed. There is no theorem about physical laws.
  2. Iteration: a quantity that one step preserves is preserved by `n` steps, and a map that an
     involution conjugates to its left inverse returns to its start after `n` steps, reversal,
     `n` steps and reversal. Both are statements about arbitrary functions; that a step has the
     property is a hypothesis.
  3. Leapfrog (kick-drift-kick) with ONE degree of freedom and a LINEAR force with constant
     coefficients: it preserves the area form `ω` and is time-reversible, for `n` steps. For
     other forces see `Axioma.Symplectic`.
  4. Quadratic forms: `a x² + b y²`, the Euclidean form of four-space and the Minkowski form are
     invariant under reflections of the axes, `P`, `T` and `PT`. Rotations and boosts are in
     `Axioma.Relativity`.

  The dynamical and geometric theorems hold over an arbitrary commutative ring `K`; the structures
  default to `K := Int`, so `Vec4` means `Vec4 Int`, and `Vec4 Rat` or a real-valued instance are
  covered by the same theorems. They are identities of exact arithmetic and say nothing about
  rounding.
-/

namespace Axioma

open Lean.Grind

variable {K : Type} [CommRing K]

/-- SI Base Dimension Exponent Vector (Mass^m · Length^l · Time^t). -/
structure Dim where
  m : Int
  l : Int
  t : Int
  deriving DecidableEq, Repr

def Dim.mul (a b : Dim) : Dim := ⟨a.m + b.m, a.l + b.l, a.t + b.t⟩
def Dim.div (a b : Dim) : Dim := ⟨a.m - b.m, a.l - b.l, a.t - b.t⟩

abbrev DimScalar   : Dim := ⟨0, 0, 0⟩
abbrev DimMass     : Dim := ⟨1, 0, 0⟩
abbrev DimLength   : Dim := ⟨0, 1, 0⟩
abbrev DimTime     : Dim := ⟨0, 0, 1⟩
abbrev DimVelocity : Dim := ⟨0, 1, -1⟩
abbrev DimMomentum : Dim := ⟨1, 1, -1⟩
abbrev DimForce    : Dim := ⟨1, 1, -2⟩
abbrev DimEnergy   : Dim := ⟨1, 2, -2⟩
abbrev DimAction   : Dim := ⟨1, 2, -1⟩

/-- Dimensionally-typed physical quantity: adding incompatible units is a compile-time error. -/
structure Qty (d : Dim) (K : Type := Int) where
  val : K
  deriving DecidableEq, Repr

def Qty.add {d : Dim} (a b : Qty d K) : Qty d K := ⟨a.val + b.val⟩
def Qty.sub {d : Dim} (a b : Qty d K) : Qty d K := ⟨a.val - b.val⟩
def Qty.mul {d1 d2 : Dim} (a : Qty d1 K) (b : Qty d2 K) : Qty (Dim.mul d1 d2) K := ⟨a.val * b.val⟩

/-- Momentum times velocity has the dimension of energy. -/
theorem momentum_times_velocity_is_energy :
    Dim.mul DimMomentum DimVelocity = DimEnergy := rfl

theorem force_times_length_is_energy :
    Dim.mul DimForce DimLength = DimEnergy := rfl

theorem energy_times_time_is_action :
    Dim.mul DimEnergy DimTime = DimAction := rfl

/-- If one application of `step` preserves `H`, so do `n` applications. -/
theorem invariant_preserved_n_steps {S : Type _} {I : Type _} (step : S → S) (H : S → I)
    (hStep : ∀ s, H (step s) = H s) :
    ∀ (n : Nat) (s0 : S), H (Nat.repeat step n s0) = H s0 := by
  intro n
  induction n with
  | zero =>
      intro s0
      rfl
  | succ k ih =>
      intro s0
      show H (step (Nat.repeat step k s0)) = H s0
      rw [hStep]
      exact ih s0

/-!
  ### Iteration, time reversal and the area form
  Composition of invariant-preserving maps, time reversal by an involution
  (`R ∘ step^n ∘ R = step_inv^n`), return to the start, and preservation of
  `ω(u, v) = q₁p₂ - p₁q₂` by leapfrog with a linear force.
-/

/-- Helper lemma: unfolding one step from the inner argument of `Nat.repeat`. -/
theorem repeat_succ_apply {S : Type _} (f : S → S) :
    ∀ (n : Nat) (x : S), Nat.repeat f (n + 1) x = Nat.repeat f n (f x) := by
  intro n
  induction n with
  | zero =>
      intro x
      rfl
  | succ k ih =>
      intro x
      change f (Nat.repeat f (k + 1) x) = f (Nat.repeat f k (f x))
      rw [ih x]

/-- Composing two invariant-preserving maps preserves the invariant `H`. -/
theorem invariant_preserved_comp {S : Type _} {I : Type _} (f g : S → S) (H : S → I)
    (hf : ∀ s, H (f s) = H s) (hg : ∀ s, H (g s) = H s) :
    ∀ s, H (g (f s)) = H s := by
  intro s
  rw [hg, hf]

/-- Iterating a composition of invariant-preserving canonical maps preserves `H` for all `n`. -/
theorem invariant_preserved_comp_n_steps {S : Type _} {I : Type _} (f g : S → S) (H : S → I)
    (hf : ∀ s, H (f s) = H s) (hg : ∀ s, H (g s) = H s) :
    ∀ (n : Nat) (s0 : S), H (Nat.repeat (fun s => g (f s)) n s0) = H s0 :=
  invariant_preserved_n_steps (fun s => g (f s)) H (invariant_preserved_comp f g H hf hg)

/-- Involution Conjugacy Theorem (n steps):
    If `R` conjugates `step` to `step_inv` (`R (step s) = step_inv (R s)`),
    then `R` intertwines `n`-step trajectories: `R (step^n s0) = step_inv^n (R s0)`. -/
theorem involution_conjugates_repeat {S : Type _} (R step step_inv : S → S)
    (hConj : ∀ s, R (step s) = step_inv (R s)) :
    ∀ (n : Nat) (s0 : S), R (Nat.repeat step n s0) = Nat.repeat step_inv n (R s0) := by
  intro n
  induction n with
  | zero =>
      intro s0
      rfl
  | succ k ih =>
      intro s0
      change R (step (Nat.repeat step k s0)) = step_inv (Nat.repeat step_inv k (R s0))
      rw [hConj, ih s0]

/-- Sandwich Form of Time-Reversal Symmetry:
    For an involution `R` (`R (R s) = s`) conjugating `step` to `step_inv`,
    `R (step^n (R s0)) = step_inv^n s0` for every trajectory length `n`. -/
theorem involution_conjugates_repeat_sandwich {S : Type _} (R step step_inv : S → S)
    (hInv : ∀ s, R (R s) = s)
    (hConj : ∀ s, R (step s) = step_inv (R s)) :
    ∀ (n : Nat) (s0 : S), R (Nat.repeat step n (R s0)) = Nat.repeat step_inv n s0 := by
  intro n s0
  rw [involution_conjugates_repeat R step step_inv hConj n (R s0), hInv s0]

/-- If `step_inv` is a left inverse of `step`, then `step_inv^n (step^n s0) = s0`. -/
theorem repeat_left_inv {S : Type _} (step step_inv : S → S)
    (hLeftInv : ∀ s, step_inv (step s) = s) :
    ∀ (n : Nat) (s0 : S), Nat.repeat step_inv n (Nat.repeat step n s0) = s0 := by
  intro n
  induction n with
  | zero =>
      intro s0
      rfl
  | succ k ih =>
      intro s0
      rw [repeat_succ_apply step_inv k (Nat.repeat step (k + 1) s0)]
      change Nat.repeat step_inv k (step_inv (step (Nat.repeat step k s0))) = s0
      rw [hLeftInv, ih s0]

/-- Exact Time-Reversal Return Theorem:
    Evolving forward `n` steps, applying time-reversal `R`, evolving `n` steps again,
    and applying `R` returns identically to the initial state `s0`. -/
theorem time_reversal_exact_return {S : Type _} (R step step_inv : S → S)
    (hInv : ∀ s, R (R s) = s)
    (hConj : ∀ s, R (step s) = step_inv (R s))
    (hLeftInv : ∀ s, step_inv (step s) = s) :
    ∀ (n : Nat) (s0 : S), R (Nat.repeat step n (R (Nat.repeat step n s0))) = s0 := by
  intro n s0
  rw [involution_conjugates_repeat_sandwich R step step_inv hInv hConj n (Nat.repeat step n s0)]
  exact repeat_left_inv step step_inv hLeftInv n s0

/-- Time-Reversed Energy Conservation:
    If `H` is invariant under involution `R` and preserved by `step`,
    then `H` is automatically preserved across arbitrarily many steps of `step_inv`. -/
theorem invariant_preserved_time_reversed {S : Type _} {I : Type _} (R step step_inv : S → S) (H : S → I)
    (hInv : ∀ s, R (R s) = s)
    (hConj : ∀ s, R (step s) = step_inv (R s))
    (hHR : ∀ s, H (R s) = H s)
    (hStep : ∀ s, H (step s) = H s) :
    ∀ (n : Nat) (s0 : S), H (Nat.repeat step_inv n s0) = H s0 := by
  intro n s0
  rw [← involution_conjugates_repeat_sandwich R step step_inv hInv hConj n s0]
  rw [hHR, invariant_preserved_n_steps step H hStep n (R s0), hHR]

/-- Discrete 2D canonical phase-space point `(q, p)`. -/
structure Phase2D (K : Type := Int) where
  q : K
  p : K
  deriving DecidableEq, Repr

/-- Canonical symplectic 2-form `ω(u, v) = u.q * v.p - u.p * v.q` (oriented phase-space area). -/
def symplecticForm (u v : Phase2D K) : K :=
  u.q * v.p - u.p * v.q

/-- Linear canonical Kick shear `(q, p) ↦ (q, p + k * q)`. -/
def kickMap (k : K) (u : Phase2D K) : Phase2D K :=
  ⟨u.q, u.p + k * u.q⟩

/-- Linear canonical Drift shear `(q, p) ↦ (q + d * p, p)`. -/
def driftMap (d : K) (u : Phase2D K) : Phase2D K :=
  ⟨u.q + d * u.p, u.p⟩

/-- Kick-drift-kick leapfrog (Störmer-Verlet) step for a linear force. -/
def leapfrogStep (k d : K) (u : Phase2D K) : Phase2D K :=
  kickMap k (driftMap d (kickMap k u))

/-- Momentum reversal involution `R(q, p) = (q, -p)`. -/
def Phase2D.timeReverse (u : Phase2D K) : Phase2D K :=
  ⟨u.q, -u.p⟩

theorem kickMap_preserves_symplecticForm (k : K) (u v : Phase2D K) :
    symplecticForm (kickMap k u) (kickMap k v) = symplecticForm u v := by
  simp only [symplecticForm, kickMap]
  grind

theorem driftMap_preserves_symplecticForm (d : K) (u v : Phase2D K) :
    symplecticForm (driftMap d u) (driftMap d v) = symplecticForm u v := by
  simp only [symplecticForm, driftMap]
  grind

theorem leapfrogStep_preserves_symplecticForm (k d : K) (u v : Phase2D K) :
    symplecticForm (leapfrogStep k d u) (leapfrogStep k d v) = symplecticForm u v := by
  unfold leapfrogStep
  rw [kickMap_preserves_symplecticForm, driftMap_preserves_symplecticForm, kickMap_preserves_symplecticForm]

/-- `n` leapfrog steps with a linear force preserve the area form. -/
theorem leapfrogStep_n_preserves_symplecticForm (k d : K) :
    ∀ (n : Nat) (u v : Phase2D K),
      symplecticForm (Nat.repeat (leapfrogStep k d) n u) (Nat.repeat (leapfrogStep k d) n v) =
      symplecticForm u v := by
  intro n
  induction n with
  | zero =>
      intro u v
      rfl
  | succ m ih =>
      intro u v
      change symplecticForm (leapfrogStep k d (Nat.repeat (leapfrogStep k d) m u))
                            (leapfrogStep k d (Nat.repeat (leapfrogStep k d) m v)) =
             symplecticForm u v
      rw [leapfrogStep_preserves_symplecticForm, ih u v]

theorem phase2D_timeReverse_involutive (u : Phase2D K) :
    u.timeReverse.timeReverse = u := by
  cases u with
  | mk q p =>
      simp only [Phase2D.timeReverse, Phase2D.mk.injEq]
      grind

theorem leapfrogStep_time_reversal_conjugacy (k d : K) (u : Phase2D K) :
    (leapfrogStep k d u).timeReverse = leapfrogStep (-k) (-d) u.timeReverse := by
  cases u with
  | mk q p =>
      simp only [leapfrogStep, kickMap, driftMap, Phase2D.timeReverse, Phase2D.mk.injEq]
      grind

theorem leapfrogStep_left_inverse (k d : K) (u : Phase2D K) :
    leapfrogStep (-k) (-d) (leapfrogStep k d u) = u := by
  cases u with
  | mk q p =>
      simp only [leapfrogStep, kickMap, driftMap, Phase2D.mk.injEq]
      grind

/-- Leapfrog with a linear force returns to its start under time reversal, for `n` steps. -/
theorem leapfrogStep_exact_time_reversal (k d : K) (n : Nat) (u0 : Phase2D K) :
    (Nat.repeat (leapfrogStep k d) n (Nat.repeat (leapfrogStep k d) n u0).timeReverse).timeReverse = u0 :=
  time_reversal_exact_return
    Phase2D.timeReverse
    (leapfrogStep k d)
    (leapfrogStep (-k) (-d))
    phase2D_timeReverse_involutive
    (leapfrogStep_time_reversal_conjugacy k d)
    (leapfrogStep_left_inverse k d)
    n u0

/-!
  ### Reflections of quadratic forms (`P`, `T`, `PT`)
  Invariance of diagonal quadratic forms in two variables and of the Euclidean and Minkowski forms
  of four-space under reflections of the axes, parity `P`, time reversal `T` and `PT`.
-/

/-- 2D discrete vector. -/
structure Vec2 (K : Type := Int) where
  x : K
  y : K
  deriving DecidableEq, Repr

/-- General diagonal 2D quadratic form `Q_{a,b}(x, y) = a x² + b y²`. -/
def quadForm2D (a b : K) (v : Vec2 K) : K :=
  a * (v.x * v.x) + b * (v.y * v.y)

def Vec2.reflectX (v : Vec2 K) : Vec2 K := ⟨-v.x, v.y⟩
def Vec2.reflectY (v : Vec2 K) : Vec2 K := ⟨v.x, -v.y⟩
def Vec2.reflectOrigin (v : Vec2 K) : Vec2 K := ⟨-v.x, -v.y⟩
def Vec2.swap (v : Vec2 K) : Vec2 K := ⟨v.y, v.x⟩

theorem Vec2.reflectX_involutive (v : Vec2 K) : v.reflectX.reflectX = v := by
  cases v; simp only [Vec2.reflectX, Vec2.mk.injEq]; grind

theorem Vec2.reflectY_involutive (v : Vec2 K) : v.reflectY.reflectY = v := by
  cases v; simp only [Vec2.reflectY, Vec2.mk.injEq]; grind

theorem Vec2.reflectOrigin_involutive (v : Vec2 K) : v.reflectOrigin.reflectOrigin = v := by
  cases v; simp only [Vec2.reflectOrigin, Vec2.mk.injEq]; grind

omit [CommRing K] in
theorem Vec2.swap_involutive (v : Vec2 K) : v.swap.swap = v := by
  cases v; rfl

theorem quadForm2D_invariant_reflectX (a b : K) (v : Vec2 K) :
    quadForm2D a b v.reflectX = quadForm2D a b v := by
  simp only [quadForm2D, Vec2.reflectX]; grind

theorem quadForm2D_invariant_reflectY (a b : K) (v : Vec2 K) :
    quadForm2D a b v.reflectY = quadForm2D a b v := by
  simp only [quadForm2D, Vec2.reflectY]; grind

theorem quadForm2D_invariant_reflectOrigin (a b : K) (v : Vec2 K) :
    quadForm2D a b v.reflectOrigin = quadForm2D a b v := by
  simp only [quadForm2D, Vec2.reflectOrigin]; grind

theorem quadForm2D_isotropic_invariant_swap (a : K) (v : Vec2 K) :
    quadForm2D a a v.swap = quadForm2D a a v := by
  simp only [quadForm2D, Vec2.swap]; grind

/-- 4D discrete vector matching `CartesianVec4` convention: `(x, y, z, w)` with `w = c*t`. -/
structure Vec4 (K : Type := Int) where
  x : K
  y : K
  z : K
  w : K
  deriving DecidableEq, Repr

/-- 4D Euclidean quadratic form `x² + y² + z² + w²` (preserved by SO(4) and reflections). -/
def euclideanNormSq4D (v : Vec4 K) : K :=
  v.x * v.x + v.y * v.y + v.z * v.z + v.w * v.w

/-- 4D Minkowski spacetime interval squared `-(ct)² + x² + y² + z²` with signature `(-, +, +, +)`. -/
def minkowskiNormSq (v : Vec4 K) : K :=
  -(v.w * v.w) + v.x * v.x + v.y * v.y + v.z * v.z

/-- 4D Minkowski bilinear inner product `η(u, v) = -u_w v_w + u_x v_x + u_y v_y + u_z v_z`. -/
def minkowskiDot (u v : Vec4 K) : K :=
  -(u.w * v.w) + u.x * v.x + u.y * v.y + u.z * v.z

/-- Spatial parity inversion `P : (x, y, z, ct) ↦ (-x, -y, -z, ct)`. -/
def Vec4.parity (v : Vec4 K) : Vec4 K := ⟨-v.x, -v.y, -v.z, v.w⟩

/-- Time reversal `T : (x, y, z, ct) ↦ (x, y, z, -ct)`. -/
def Vec4.timeReversal (v : Vec4 K) : Vec4 K := ⟨v.x, v.y, v.z, -v.w⟩

/-- Combined spacetime inversion `PT : (x, y, z, ct) ↦ (-x, -y, -z, -ct)`. -/
def Vec4.parityTime (v : Vec4 K) : Vec4 K := ⟨-v.x, -v.y, -v.z, -v.w⟩

/-- Individual 4D coordinate reflections. -/
def Vec4.reflectX (v : Vec4 K) : Vec4 K := ⟨-v.x, v.y, v.z, v.w⟩
def Vec4.reflectY (v : Vec4 K) : Vec4 K := ⟨v.x, -v.y, v.z, v.w⟩
def Vec4.reflectZ (v : Vec4 K) : Vec4 K := ⟨v.x, v.y, -v.z, v.w⟩
def Vec4.reflectW (v : Vec4 K) : Vec4 K := ⟨v.x, v.y, v.z, -v.w⟩

theorem Vec4.parity_involutive (v : Vec4 K) : v.parity.parity = v := by
  cases v; simp only [Vec4.parity, Vec4.mk.injEq]; grind

theorem Vec4.timeReversal_involutive (v : Vec4 K) : v.timeReversal.timeReversal = v := by
  cases v; simp only [Vec4.timeReversal, Vec4.mk.injEq]; grind

theorem Vec4.parityTime_involutive (v : Vec4 K) : v.parityTime.parityTime = v := by
  cases v; simp only [Vec4.parityTime, Vec4.mk.injEq]; grind

/-- `P` and `T` commute and generate `PT` (Klein four-group `ℤ₂ × ℤ₂`). -/
theorem Vec4.parity_comp_timeReversal (v : Vec4 K) :
    v.timeReversal.parity = v.parityTime := by
  cases v; rfl

theorem Vec4.timeReversal_comp_parity (v : Vec4 K) :
    v.parity.timeReversal = v.parityTime := by
  cases v; rfl

theorem Vec4.parity_timeReversal_comm (v : Vec4 K) :
    v.timeReversal.parity = v.parity.timeReversal := by
  cases v; rfl

/-- Exact invariance of the 4D Minkowski spacetime norm under `P`, `T`, `PT`, and axial reflections. -/
theorem minkowskiNormSq_invariant_parity (v : Vec4 K) :
    minkowskiNormSq v.parity = minkowskiNormSq v := by
  simp only [minkowskiNormSq, Vec4.parity]; grind

theorem minkowskiNormSq_invariant_timeReversal (v : Vec4 K) :
    minkowskiNormSq v.timeReversal = minkowskiNormSq v := by
  simp only [minkowskiNormSq, Vec4.timeReversal]; grind

theorem minkowskiNormSq_invariant_parityTime (v : Vec4 K) :
    minkowskiNormSq v.parityTime = minkowskiNormSq v := by
  simp only [minkowskiNormSq, Vec4.parityTime]; grind

theorem minkowskiNormSq_invariant_reflectX (v : Vec4 K) :
    minkowskiNormSq v.reflectX = minkowskiNormSq v := by
  simp only [minkowskiNormSq, Vec4.reflectX]; grind

theorem minkowskiNormSq_invariant_reflectY (v : Vec4 K) :
    minkowskiNormSq v.reflectY = minkowskiNormSq v := by
  simp only [minkowskiNormSq, Vec4.reflectY]; grind

theorem minkowskiNormSq_invariant_reflectZ (v : Vec4 K) :
    minkowskiNormSq v.reflectZ = minkowskiNormSq v := by
  simp only [minkowskiNormSq, Vec4.reflectZ]; grind

theorem minkowskiNormSq_invariant_reflectW (v : Vec4 K) :
    minkowskiNormSq v.reflectW = minkowskiNormSq v := by
  simp only [minkowskiNormSq, Vec4.reflectW]; grind

/-- Exact invariance of the 4D Minkowski bilinear inner product under `P`, `T`, and `PT`. -/
theorem minkowskiDot_invariant_parity (u v : Vec4 K) :
    minkowskiDot u.parity v.parity = minkowskiDot u v := by
  simp only [minkowskiDot, Vec4.parity]; grind

theorem minkowskiDot_invariant_timeReversal (u v : Vec4 K) :
    minkowskiDot u.timeReversal v.timeReversal = minkowskiDot u v := by
  simp only [minkowskiDot, Vec4.timeReversal]; grind

theorem minkowskiDot_invariant_parityTime (u v : Vec4 K) :
    minkowskiDot u.parityTime v.parityTime = minkowskiDot u v := by
  simp only [minkowskiDot, Vec4.parityTime]; grind

/-- Exact invariance of the 4D Euclidean norm squared under `P`, `T`, `PT`, and axial reflections. -/
theorem euclideanNormSq4D_invariant_parity (v : Vec4 K) :
    euclideanNormSq4D v.parity = euclideanNormSq4D v := by
  simp only [euclideanNormSq4D, Vec4.parity]; grind

theorem euclideanNormSq4D_invariant_timeReversal (v : Vec4 K) :
    euclideanNormSq4D v.timeReversal = euclideanNormSq4D v := by
  simp only [euclideanNormSq4D, Vec4.timeReversal]; grind

theorem euclideanNormSq4D_invariant_parityTime (v : Vec4 K) :
    euclideanNormSq4D v.parityTime = euclideanNormSq4D v := by
  simp only [euclideanNormSq4D, Vec4.parityTime]; grind

theorem euclideanNormSq4D_invariant_reflectX (v : Vec4 K) :
    euclideanNormSq4D v.reflectX = euclideanNormSq4D v := by
  simp only [euclideanNormSq4D, Vec4.reflectX]; grind

theorem euclideanNormSq4D_invariant_reflectY (v : Vec4 K) :
    euclideanNormSq4D v.reflectY = euclideanNormSq4D v := by
  simp only [euclideanNormSq4D, Vec4.reflectY]; grind

theorem euclideanNormSq4D_invariant_reflectZ (v : Vec4 K) :
    euclideanNormSq4D v.reflectZ = euclideanNormSq4D v := by
  simp only [euclideanNormSq4D, Vec4.reflectZ]; grind

theorem euclideanNormSq4D_invariant_reflectW (v : Vec4 K) :
    euclideanNormSq4D v.reflectW = euclideanNormSq4D v := by
  simp only [euclideanNormSq4D, Vec4.reflectW]; grind

end Axioma

