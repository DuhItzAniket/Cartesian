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

end Axioma

