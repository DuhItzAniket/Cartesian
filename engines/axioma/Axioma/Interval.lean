import Init.Grind

/-!
  Axioma.Interval — Inclusion theorems for interval arithmetic, in exact arithmetic: sum,
  difference, negation, product, square, absolute value, minimum and maximum of closed bounded
  intervals, and the exclusion of zero.

  Endpoints and enclosed values live in an arbitrary linearly ordered commutative ring `K`,
  such as `Int`, `Rat` or the reals. The default is `K := Int`,
  so `IInterval` abbreviates `IInterval Int`.

  Outward rounding is treated in `Axioma.Rounding`, whole expressions in `Axioma.IntervalEval`.
-/

namespace Axioma

open Lean.Grind

-- The section variables below bundle one algebraic setting; not every lemma needs all of it.
set_option linter.unusedSectionVars false

/-- Non-empty closed interval `[lo, hi]`. -/
structure IInterval (K : Type := Int) [LE K] where
  lo    : K
  hi    : K
  valid : lo ≤ hi
  deriving Repr

def IInterval.mem {K : Type} [LE K] (x : K) (iv : IInterval K) : Prop :=
  iv.lo ≤ x ∧ x ≤ iv.hi

section Ring

variable {K : Type} [CommRing K] [LE K] [LT K] [Std.LawfulOrderLT K] [Std.IsLinearOrder K]
  [OrderedRing K]

/-- The degenerate interval `[x, x]`. -/
def IInterval.point (x : K) : IInterval K :=
  ⟨x, x, Std.le_refl x⟩

theorem IInterval.point_mem (x : K) : (IInterval.point x).mem x :=
  ⟨Std.le_refl x, Std.le_refl x⟩

def IInterval.add (a b : IInterval K) : IInterval K :=
  ⟨a.lo + b.lo, a.hi + b.hi, by have := a.valid; have := b.valid; grind⟩

def IInterval.sub (a b : IInterval K) : IInterval K :=
  ⟨a.lo - b.hi, a.hi - b.lo, by have := a.valid; have := b.valid; grind⟩

def IInterval.neg (a : IInterval K) : IInterval K :=
  ⟨-a.hi, -a.lo, by have := a.valid; grind⟩

theorem IInterval.add_sound {x y : K} {a b : IInterval K}
    (hx : a.mem x) (hy : b.mem y) : (a.add b).mem (x + y) := by
  simp only [IInterval.mem, IInterval.add] at *
  grind

theorem IInterval.sub_sound {x y : K} {a b : IInterval K}
    (hx : a.mem x) (hy : b.mem y) : (a.sub b).mem (x - y) := by
  simp only [IInterval.mem, IInterval.sub] at *
  grind

theorem IInterval.neg_sound {x : K} {a : IInterval K}
    (hx : a.mem x) : a.neg.mem (-x) := by
  simp only [IInterval.mem, IInterval.neg] at *
  grind

/-- An interval that excludes `0` contains no zero. This is the pruning criterion of the
    certified plotter. -/
theorem IInterval.zero_excluded_sound {x : K} {iv : IInterval K}
    (hexcl : iv.lo > 0 ∨ iv.hi < 0) (hmem : iv.mem x) : x ≠ 0 := by
  simp only [IInterval.mem] at hmem
  grind

/-! ### Subdivision -/

/-- Interval containment, modelling child-to-parent quadtree subdivision. -/
def IInterval.subset (sub parent : IInterval K) : Prop :=
  parent.lo ≤ sub.lo ∧ sub.hi ≤ parent.hi

theorem IInterval.subbox_mem {x : K} {sub parent : IInterval K}
    (hsub : sub.subset parent) (hx : sub.mem x) : parent.mem x := by
  simp only [IInterval.mem, IInterval.subset] at *
  grind

/-- If `sub ⊆ parent` and `parent` excludes zero, then so does `sub`. -/
theorem IInterval.subbox_excludes_zero {sub parent : IInterval K}
    (hsub : sub.subset parent) (hexcl : parent.lo > 0 ∨ parent.hi < 0) :
    (sub.lo > 0 ∨ sub.hi < 0) ∧ ∀ x : K, sub.mem x → x ≠ 0 := by
  have hsub_excl : sub.lo > 0 ∨ sub.hi < 0 := by
    simp only [IInterval.subset] at hsub
    grind
  exact ⟨hsub_excl, fun _ hx => IInterval.zero_excluded_sound hsub_excl hx⟩

/-! ### Multiplication, squaring, absolute value, minimum and maximum -/

theorem mul_self_nonneg (a : K) : 0 ≤ a * a := by
  rcases Std.le_total (a := (0 : K)) (b := a) with h | h
  · exact OrderedRing.mul_nonneg h h
  · exact OrderedRing.mul_nonneg_of_nonpos_of_nonpos h h

private theorem sq_mono {a b : K} (ha : 0 ≤ a) (hab : a ≤ b) : a * a ≤ b * b := by
  have h1 : a * a ≤ b * a := OrderedRing.mul_le_mul_of_nonneg_right hab ha
  have h2 : b * a ≤ b * b := OrderedRing.mul_le_mul_of_nonneg_left hab (Std.le_trans ha hab)
  exact Std.le_trans h1 h2

private theorem sq_anti {a b : K} (hb : b ≤ 0) (hab : a ≤ b) : b * b ≤ a * a := by
  have h := sq_mono (a := -b) (b := -a) (by grind) (by grind)
  grind

/-- For fixed `c`, the value `x * c` lies between the products at the endpoints. -/
private theorem mul_between {l u x : K} (c : K) (hl : l ≤ x) (hu : x ≤ u) :
    (l * c ≤ x * c ∧ x * c ≤ u * c) ∨ (u * c ≤ x * c ∧ x * c ≤ l * c) := by
  rcases Std.le_total (a := (0 : K)) (b := c) with h | h
  · exact .inl ⟨OrderedRing.mul_le_mul_of_nonneg_right hl h,
      OrderedRing.mul_le_mul_of_nonneg_right hu h⟩
  · exact .inr ⟨OrderedRing.mul_le_mul_of_nonpos_right hu h,
      OrderedRing.mul_le_mul_of_nonpos_right hl h⟩

/-- Every product `x * y` lies between two of the four corner products. -/
theorem IInterval.mul_corners {x y : K} {a b : IInterval K} (hx : a.mem x) (hy : b.mem y) :
    (a.lo * b.lo ≤ x * y ∨ a.lo * b.hi ≤ x * y ∨ a.hi * b.lo ≤ x * y ∨ a.hi * b.hi ≤ x * y) ∧
    (x * y ≤ a.lo * b.lo ∨ x * y ≤ a.lo * b.hi ∨ x * y ≤ a.hi * b.lo ∨ x * y ≤ a.hi * b.hi) := by
  have h1 := mul_between y hx.1 hx.2
  have h2 := mul_between a.lo hy.1 hy.2
  have h3 := mul_between a.hi hy.1 hy.2
  rw [CommSemiring.mul_comm b.lo, CommSemiring.mul_comm y, CommSemiring.mul_comm b.hi] at h2 h3
  -- What remains is propositional reasoning about a linear order on opaque products.
  generalize a.lo * b.lo = p1 at *
  generalize a.lo * b.hi = p2 at *
  generalize a.hi * b.lo = p3 at *
  generalize a.hi * b.hi = p4 at *
  generalize a.lo * y = q1 at *
  generalize a.hi * y = q2 at *
  generalize x * y = t at *
  grind

variable [DecidableLE K]

/-- Absolute value in an ordered ring. -/
def absVal (x : K) : K :=
  if 0 ≤ x then x else -x

theorem absVal_nonneg (x : K) : 0 ≤ absVal x := by
  simp only [absVal]; grind

variable [Min K] [Max K] [Std.LawfulOrderLeftLeaningMin K] [Std.LawfulOrderLeftLeaningMax K]

theorem min_ite (a b : K) : min a b = if a ≤ b then a else b := by
  split
  · next h => exact Std.LawfulOrderLeftLeaningMin.min_eq_left a b h
  · next h => exact Std.LawfulOrderLeftLeaningMin.min_eq_right a b h

theorem max_ite (a b : K) : max a b = if b ≤ a then a else b := by
  split
  · next h => exact Std.LawfulOrderLeftLeaningMax.max_eq_left a b h
  · next h => exact Std.LawfulOrderLeftLeaningMax.max_eq_right a b h

def min4 (a b c d : K) : K := min (min a b) (min c d)
def max4 (a b c d : K) : K := max (max a b) (max c d)

/-- `[min of pᵢ, max of qᵢ]` contains `t` when some `pᵢ ≤ t` and some `qⱼ ≥ t`. -/
theorem IInterval.four_bounds {p1 p2 p3 p4 q1 q2 q3 q4 t : K}
    (hlo : p1 ≤ t ∨ p2 ≤ t ∨ p3 ≤ t ∨ p4 ≤ t) (hhi : t ≤ q1 ∨ t ≤ q2 ∨ t ≤ q3 ∨ t ≤ q4) :
    min4 p1 p2 p3 p4 ≤ t ∧ t ≤ max4 q1 q2 q3 q4 := by
  simp only [min4, max4, min_ite, max_ite]
  constructor
  · clear hhi; grind
  · clear hlo; grind

/-- Four-corner interval multiplication. -/
def IInterval.mul (a b : IInterval K) : IInterval K :=
  ⟨min4 (a.lo * b.lo) (a.lo * b.hi) (a.hi * b.lo) (a.hi * b.hi),
   max4 (a.lo * b.lo) (a.lo * b.hi) (a.hi * b.lo) (a.hi * b.hi),
   have h := IInterval.four_bounds (t := a.lo * b.lo) (.inl (Std.le_refl _)) (.inl (Std.le_refl _))
   Std.le_trans h.1 h.2⟩

theorem IInterval.mul_sound {x y : K} {a b : IInterval K}
    (hx : a.mem x) (hy : b.mem y) : (a.mul b).mem (x * y) :=
  have h := IInterval.mul_corners hx hy
  IInterval.four_bounds h.1 h.2

/-- Tight squaring: the lower bound is `0` when `0 ∈ a`, else the smaller endpoint square. -/
def IInterval.sq (a : IInterval K) : IInterval K :=
  ⟨if a.lo ≤ 0 ∧ 0 ≤ a.hi then 0 else min (a.lo * a.lo) (a.hi * a.hi),
   max (a.lo * a.lo) (a.hi * a.hi),
   by
     have hlo := mul_self_nonneg a.lo
     have hhi := mul_self_nonneg a.hi
     simp only [min_ite, max_ite]
     grind⟩

theorem IInterval.sq_nonneg_lo (a : IInterval K) : 0 ≤ a.sq.lo := by
  have hlo := mul_self_nonneg a.lo
  have hhi := mul_self_nonneg a.hi
  simp only [IInterval.sq, min_ite]
  grind

/-- The square of a member lies between endpoint squares, or above `0` if the interval
    contains `0`. -/
theorem IInterval.sq_corners {x : K} {a : IInterval K} (hx : a.mem x) :
    (¬(a.lo ≤ 0 ∧ 0 ≤ a.hi) → a.lo * a.lo ≤ x * x ∨ a.hi * a.hi ≤ x * x) ∧
    (x * x ≤ a.lo * a.lo ∨ x * x ≤ a.hi * a.hi) := by
  obtain ⟨h1, h2⟩ := hx
  constructor
  · intro hz
    rcases Std.le_total (a := (0 : K)) (b := a.lo) with h | h
    · exact .inl (sq_mono h h1)
    · exact .inr (sq_anti (by grind) h2)
  · rcases Std.le_total (a := (0 : K)) (b := x) with h | h
    · exact .inr (sq_mono h h2)
    · exact .inl (sq_anti h h1)

theorem IInterval.sq_sound {x : K} {a : IInterval K} (hx : a.mem x) : a.sq.mem (x * x) := by
  have h0 := mul_self_nonneg x
  obtain ⟨h1, h2⟩ := IInterval.sq_corners hx
  simp only [IInterval.mem, IInterval.sq, min_ite, max_ite]
  generalize x * x = t at *
  generalize a.lo * a.lo = p at *
  generalize a.hi * a.hi = q at *
  grind

/-- Interval absolute value. -/
def IInterval.abs (a : IInterval K) : IInterval K :=
  ⟨if a.lo ≤ 0 ∧ 0 ≤ a.hi then 0 else min (absVal a.lo) (absVal a.hi),
   max (absVal a.lo) (absVal a.hi),
   by
     have hv := a.valid
     simp only [absVal, min_ite, max_ite]
     grind⟩

theorem IInterval.abs_nonneg_lo (a : IInterval K) : 0 ≤ a.abs.lo := by
  simp only [IInterval.abs, absVal, min_ite]
  grind

theorem IInterval.abs_sound {x : K} {a : IInterval K} (hx : a.mem x) :
    a.abs.mem (absVal x) := by
  have hv := a.valid
  simp only [IInterval.mem, IInterval.abs, absVal, min_ite, max_ite] at *
  constructor <;> grind

/-- Interval minimum (union of solids in constructive solid geometry). -/
def IInterval.min (a b : IInterval K) : IInterval K :=
  ⟨Min.min a.lo b.lo, Min.min a.hi b.hi, by
    have := a.valid; have := b.valid; simp only [min_ite]; grind⟩

/-- Interval maximum (intersection of solids). -/
def IInterval.max (a b : IInterval K) : IInterval K :=
  ⟨Max.max a.lo b.lo, Max.max a.hi b.hi, by
    have := a.valid; have := b.valid; simp only [max_ite]; grind⟩

theorem IInterval.min_sound {x y : K} {a b : IInterval K}
    (hx : a.mem x) (hy : b.mem y) : (a.min b).mem (Min.min x y) := by
  simp only [IInterval.mem, IInterval.min, min_ite] at *
  constructor <;> grind

theorem IInterval.max_sound {x y : K} {a b : IInterval K}
    (hx : a.mem x) (hy : b.mem y) : (a.max b).mem (Max.max x y) := by
  simp only [IInterval.mem, IInterval.max, max_ite] at *
  constructor <;> grind

end Ring
end Axioma
