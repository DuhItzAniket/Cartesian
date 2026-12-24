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

end Axioma
