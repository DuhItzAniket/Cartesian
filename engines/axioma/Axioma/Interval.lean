/-!
  Axioma.Interval — Formally Verified Interval Arithmetic Inclusion Theorems.
  Proves the exact mathematical soundness of certified zero-set pruning used by
  `Abscissa` (Axis 1) and `Ordinate` (Axis 2).
-/

namespace Axioma

/-- Certified non-empty closed interval [lo, hi]. -/
structure IInterval where
  lo    : Int
  hi    : Int
  valid : lo ≤ hi
  deriving Repr

def IInterval.mem (x : Int) (iv : IInterval) : Prop :=
  iv.lo ≤ x ∧ x ≤ iv.hi

def IInterval.add (a b : IInterval) : IInterval :=
  ⟨a.lo + b.lo, a.hi + b.hi, by have := a.valid; have := b.valid; omega⟩

def IInterval.sub (a b : IInterval) : IInterval :=
  ⟨a.lo - b.hi, a.hi - b.lo, by have := a.valid; have := b.valid; omega⟩

def IInterval.neg (a : IInterval) : IInterval :=
  ⟨-a.hi, -a.lo, by have := a.valid; omega⟩

theorem IInterval.add_sound {x y : Int} {a b : IInterval}
    (hx : a.mem x) (hy : b.mem y) : (a.add b).mem (x + y) := by
  rcases hx with ⟨h1, h2⟩
  rcases hy with ⟨h3, h4⟩
  simp only [IInterval.mem, IInterval.add]
  exact ⟨by omega, by omega⟩

theorem IInterval.sub_sound {x y : Int} {a b : IInterval}
    (hx : a.mem x) (hy : b.mem y) : (a.sub b).mem (x - y) := by
  rcases hx with ⟨h1, h2⟩
  rcases hy with ⟨h3, h4⟩
  simp only [IInterval.mem, IInterval.sub]
  exact ⟨by omega, by omega⟩

theorem IInterval.neg_sound {x : Int} {a : IInterval}
    (hx : a.mem x) : a.neg.mem (-x) := by
  rcases hx with ⟨h1, h2⟩
  simp only [IInterval.mem, IInterval.neg]
  exact ⟨by omega, by omega⟩

/-- Fundamental Certified Plotting Theorem:
    If the interval bound of F(X, Y) strictly excludes 0, no root can exist anywhere in the tile! -/
theorem IInterval.zero_excluded_sound {x : Int} {iv : IInterval}
    (hexcl : iv.lo > 0 ∨ iv.hi < 0) (hmem : iv.mem x) : x ≠ 0 := by
  rcases hmem with ⟨h1, h2⟩
  rcases hexcl with hpos | hneg <;> omega

private def min4 (a b c d : Int) : Int :=
  min (min a b) (min c d)

private def max4 (a b c d : Int) : Int :=
  max (max a b) (max c d)

private theorem min4_le_max4 (a b c d : Int) : min4 a b c d ≤ max4 a b c d := by
  simp only [min4, max4]
  omega

/-- Bilinear endpoint lemma: for any `l ≤ x ≤ u` and integer scalar `c`,
    `x * c` lies between `min (l * c) (u * c)` and `max (l * c) (u * c)`. -/
private theorem mul_right_between {l u x c : Int} (hl : l ≤ x) (hu : x ≤ u) :
    min (l * c) (u * c) ≤ x * c ∧ x * c ≤ max (l * c) (u * c) := by
  rcases Int.le_total 0 c with hpos | hneg
  · have h1 : l * c ≤ x * c := Int.mul_le_mul_of_nonneg_right hl hpos
    have h2 : x * c ≤ u * c := Int.mul_le_mul_of_nonneg_right hu hpos
    omega
  · have h1 : u * c ≤ x * c := Int.mul_le_mul_of_nonpos_right hu hneg
    have h2 : x * c ≤ l * c := Int.mul_le_mul_of_nonpos_right hl hneg
    omega

private theorem mul_left_between {l u y c : Int} (hl : l ≤ y) (hu : y ≤ u) :
    min (c * l) (c * u) ≤ c * y ∧ c * y ≤ max (c * l) (c * u) := by
  have h := mul_right_between (c := c) hl hu
  rw [Int.mul_comm l c, Int.mul_comm u c, Int.mul_comm y c] at h
  exact h

/-- Certified 4-corner interval multiplication `[a.lo, a.hi] * [b.lo, b.hi]`. -/
def IInterval.mul (a b : IInterval) : IInterval :=
  ⟨min4 (a.lo * b.lo) (a.lo * b.hi) (a.hi * b.lo) (a.hi * b.hi),
   max4 (a.lo * b.lo) (a.lo * b.hi) (a.hi * b.lo) (a.hi * b.hi),
   min4_le_max4 _ _ _ _⟩

/-- Soundness of 4-corner interval multiplication (kernel-verified):
    If `x ∈ a` and `y ∈ b`, then `x * y ∈ a.mul b`. -/
theorem IInterval.mul_sound {x y : Int} {a b : IInterval}
    (hx : a.mem x) (hy : b.mem y) : (a.mul b).mem (x * y) := by
  rcases hx with ⟨hx1, hx2⟩
  rcases hy with ⟨hy1, hy2⟩
  have hxy := mul_right_between (c := y) hx1 hx2
  have halo := mul_left_between (c := a.lo) hy1 hy2
  have hahi := mul_left_between (c := a.hi) hy1 hy2
  simp only [IInterval.mem, IInterval.mul, min4, max4]
  omega

/-! ### Quadtree Subdivision Monotonicity & Root-Exclusion Theorems -/

/-- Interval containment (`sub ⊆ parent`), modeling child-to-parent quadtree subdivision. -/
def IInterval.subset (sub parent : IInterval) : Prop :=
  parent.lo ≤ sub.lo ∧ sub.hi ≤ parent.hi

/-- Monotonicity of interval membership under subdivision: every point in `sub` lies in `parent`. -/
theorem IInterval.subbox_mem {x : Int} {sub parent : IInterval}
    (hsub : sub.subset parent) (hx : sub.mem x) : parent.mem x := by
  rcases hsub with ⟨hlo, hhi⟩
  rcases hx with ⟨h1, h2⟩
  exact ⟨by omega, by omega⟩

/-- Quadtree Subdivision Root-Exclusion Theorem:
    If `sub ⊆ parent` and `parent` strictly excludes zero, then `sub` also strictly
    excludes zero and every point `x ∈ sub` is provably non-zero. -/
theorem IInterval.subbox_excludes_zero {sub parent : IInterval}
    (hsub : sub.subset parent) (hexcl : parent.lo > 0 ∨ parent.hi < 0) :
    (sub.lo > 0 ∨ sub.hi < 0) ∧ ∀ x : Int, sub.mem x → x ≠ 0 := by
  rcases hsub with ⟨hlo, hhi⟩
  have hsub_excl : sub.lo > 0 ∨ sub.hi < 0 := by
    rcases hexcl with hpos | hneg
    · left; omega
    · right; omega
  refine ⟨hsub_excl, ?_⟩
  intro x hx
  exact IInterval.zero_excluded_sound hsub_excl hx

/-! ### Certified Tight Interval Squaring, Abs, Min, and Max (Fidget CSG Operators) -/

private theorem int_sq_nonneg (a : Int) : 0 ≤ a * a := by
  rcases Int.le_total 0 a with hpos | hneg
  · exact Int.mul_nonneg hpos hpos
  · have h : 0 ≤ (-a) * (-a) := Int.mul_nonneg (by omega) (by omega)
    have heq : (-a) * (-a) = a * a := by grind
    omega

private theorem sq_mono_nonneg {a b : Int} (ha : 0 ≤ a) (hab : a ≤ b) : a * a ≤ b * b := by
  have hb : 0 ≤ b := by omega
  have h1 : a * a ≤ b * a := Int.mul_le_mul_of_nonneg_right hab ha
  have h2 : b * a ≤ b * b := Int.mul_le_mul_of_nonneg_left hab hb
  omega

/-- Tight interval squaring: lower bound is `0` when `0 ∈ a`, else `min(a.lo², a.hi²)`. -/
def IInterval.sq (a : IInterval) : IInterval :=
  ⟨if a.lo ≤ 0 ∧ 0 ≤ a.hi then 0 else Min.min (a.lo * a.lo) (a.hi * a.hi),
   Max.max (a.lo * a.lo) (a.hi * a.hi),
   by
     have hlo := int_sq_nonneg a.lo
     have hhi := int_sq_nonneg a.hi
     by_cases hz : a.lo ≤ 0 ∧ 0 ≤ a.hi <;> simp only [hz, ↓reduceIte] <;> omega⟩

/-- The lower bound of `a.sq` is always non-negative. -/
theorem IInterval.sq_nonneg_lo (a : IInterval) : 0 ≤ a.sq.lo := by
  have hlo := int_sq_nonneg a.lo
  have hhi := int_sq_nonneg a.hi
  simp only [IInterval.sq]
  by_cases hz : a.lo ≤ 0 ∧ 0 ≤ a.hi <;> simp only [hz, ↓reduceIte] <;> omega

/-- Soundness of tight interval squaring: if `x ∈ a`, then `x * x ∈ a.sq`. -/
theorem IInterval.sq_sound {x : Int} {a : IInterval} (hx : a.mem x) : a.sq.mem (x * x) := by
  rcases hx with ⟨hx1, hx2⟩
  have hxsq : 0 ≤ x * x := int_sq_nonneg x
  simp only [IInterval.mem, IInterval.sq]
  split
  · next hz =>
    rcases Int.le_total 0 x with hxp | hxn
    · have hup : x * x ≤ a.hi * a.hi := sq_mono_nonneg hxp hx2
      omega
    · have hup : (-x) * (-x) ≤ (-a.lo) * (-a.lo) := sq_mono_nonneg (by omega) (by omega)
      have heq1 : (-x) * (-x) = x * x := by grind
      have heq2 : (-a.lo) * (-a.lo) = a.lo * a.lo := by grind
      omega
  · next hz =>
    have hcase : 0 < a.lo ∨ a.hi < 0 := by
      have hv := a.valid
      omega
    rcases hcase with hpos | hneg
    · have h1 : a.lo * a.lo ≤ x * x := sq_mono_nonneg (by omega) hx1
      have h2 : x * x ≤ a.hi * a.hi := sq_mono_nonneg (by omega) hx2
      omega
    · have h1 : (-a.hi) * (-a.hi) ≤ (-x) * (-x) := sq_mono_nonneg (by omega) (by omega)
      have h2 : (-x) * (-x) ≤ (-a.lo) * (-a.lo) := sq_mono_nonneg (by omega) (by omega)
      have e1 : (-a.hi) * (-a.hi) = a.hi * a.hi := by grind
      have e2 : (-x) * (-x) = x * x := by grind
      have e3 : (-a.lo) * (-a.lo) = a.lo * a.lo := by grind
      omega

/-- Exact integer absolute value `|x|`. -/
def intAbs (x : Int) : Int :=
  if 0 ≤ x then x else -x

/-- Certified interval absolute value `|[a.lo, a.hi]|`. -/
def IInterval.abs (a : IInterval) : IInterval :=
  ⟨if a.lo ≤ 0 ∧ 0 ≤ a.hi then 0 else Min.min (intAbs a.lo) (intAbs a.hi),
   Max.max (intAbs a.lo) (intAbs a.hi),
   by
     simp only [intAbs]
     split <;> split <;> split <;> omega⟩

theorem IInterval.abs_nonneg_lo (a : IInterval) : 0 ≤ a.abs.lo := by
  simp only [IInterval.abs, intAbs]
  split
  · omega
  · split <;> split <;> omega

/-- Soundness of interval absolute value: if `x ∈ a`, then `|x| ∈ a.abs`. -/
theorem IInterval.abs_sound {x : Int} {a : IInterval} (hx : a.mem x) :
    a.abs.mem (intAbs x) := by
  rcases hx with ⟨hx1, hx2⟩
  simp only [IInterval.mem, IInterval.abs, intAbs]
  have hv := a.valid
  split <;> split <;> split <;> split <;> omega

/-- Certified interval minimum `min(a, b)` (Fidget CSG union). -/
def IInterval.min (a b : IInterval) : IInterval :=
  ⟨Min.min a.lo b.lo, Min.min a.hi b.hi, by have := a.valid; have := b.valid; omega⟩

/-- Certified interval maximum `max(a, b)` (Fidget CSG intersection). -/
def IInterval.max (a b : IInterval) : IInterval :=
  ⟨Max.max a.lo b.lo, Max.max a.hi b.hi, by have := a.valid; have := b.valid; omega⟩

/-- Soundness of interval minimum: if `x ∈ a` and `y ∈ b`, then `min x y ∈ a.min b`. -/
theorem IInterval.min_sound {x y : Int} {a b : IInterval}
    (hx : a.mem x) (hy : b.mem y) : (a.min b).mem (Min.min x y) := by
  rcases hx with ⟨hx1, hx2⟩
  rcases hy with ⟨hy1, hy2⟩
  simp only [IInterval.mem, IInterval.min]
  omega

/-- Soundness of interval maximum: if `x ∈ a` and `y ∈ b`, then `max x y ∈ a.max b`. -/
theorem IInterval.max_sound {x y : Int} {a b : IInterval}
    (hx : a.mem x) (hy : b.mem y) : (a.max b).mem (Max.max x y) := by
  rcases hx with ⟨hx1, hx2⟩
  rcases hy with ⟨hy1, hy2⟩
  simp only [IInterval.mem, IInterval.max]
  omega

end Axioma


