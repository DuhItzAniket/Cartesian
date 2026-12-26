import Axioma.Interval

/-!
  Axioma.Rounding — Interval operations with outward-rounded endpoints.

  Two models of rounding are used.

  * `OutwardRounding`: any pair of maps with `down x ≤ x ≤ up x`. Every interval operation whose
    endpoints are rounded this way still encloses the exact result.
  * `NearestRounding`: rounding to nearest in a set `F` of representable numbers, with an
    arbitrary tie rule, followed by one step to the neighbouring representable number. This is
    what an implementation does when it computes an endpoint in the default rounding mode and
    then applies `next_down` or `next_up`. `NearestRounding.toOutward` proves that the result is
    an outward rounding.

  Assumptions of the second model that an implementation has to meet: the operation is correctly
  rounded (true of IEEE 754 `+ - * /` and `sqrt`, not of library `sin`, `cos`, `exp`, `ln`), and
  no overflow occurs, since `K` has no infinite element and `F` has no largest one. An infinite
  endpoint or a NaN must be argued separately. Underflow is covered.
-/

namespace Axioma

open Lean.Grind

set_option linter.unusedSectionVars false

/-- A pair of maps that round towards minus and plus infinity. -/
structure OutwardRounding (K : Type) [LE K] where
  down : K → K
  up   : K → K
  down_le : ∀ x, down x ≤ x
  le_up   : ∀ x, x ≤ up x

section Ring

variable {K : Type} [CommRing K] [LE K] [LT K] [Std.LawfulOrderLT K] [Std.IsLinearOrder K]
  [OrderedRing K]

/-- Exact arithmetic is an outward rounding. -/
def OutwardRounding.exact : OutwardRounding K :=
  ⟨id, id, Std.le_refl, Std.le_refl⟩

/-- Round both endpoints outwards. -/
def OutwardRounding.widen (R : OutwardRounding K) (a : IInterval K) : IInterval K :=
  ⟨R.down a.lo, R.up a.hi, Std.le_trans (Std.le_trans (R.down_le _) a.valid) (R.le_up _)⟩

theorem OutwardRounding.widen_sound (R : OutwardRounding K) {x : K} {a : IInterval K}
    (hx : a.mem x) : (R.widen a).mem x :=
  ⟨Std.le_trans (R.down_le _) hx.1, Std.le_trans hx.2 (R.le_up _)⟩

/-- Rounded addition, `[down (a.lo + b.lo), up (a.hi + b.hi)]`. -/
def OutwardRounding.add (R : OutwardRounding K) (a b : IInterval K) : IInterval K :=
  R.widen (a.add b)

/-- Rounded subtraction, `[down (a.lo - b.hi), up (a.hi - b.lo)]`. -/
def OutwardRounding.sub (R : OutwardRounding K) (a b : IInterval K) : IInterval K :=
  R.widen (a.sub b)

theorem OutwardRounding.add_sound (R : OutwardRounding K) {x y : K} {a b : IInterval K}
    (hx : a.mem x) (hy : b.mem y) : (R.add a b).mem (x + y) :=
  R.widen_sound (IInterval.add_sound hx hy)

theorem OutwardRounding.sub_sound (R : OutwardRounding K) {x y : K} {a b : IInterval K}
    (hx : a.mem x) (hy : b.mem y) : (R.sub a b).mem (x - y) :=
  R.widen_sound (IInterval.sub_sound hx hy)

/-- A function that is monotone on `a` maps members of `a` between any lower bound of its value
    at `a.lo` and any upper bound of its value at `a.hi`. With library functions the two bounds
    come from the error bound of the library, which is a hypothesis here. Applies to `exp`, and
    to `ln` and `sqrt` on their domains. -/
theorem IInterval.monotone_sound {f : K → K} {a : IInterval K}
    (hf : ∀ x y, a.lo ≤ x → x ≤ y → y ≤ a.hi → f x ≤ f y)
    {lo hi : K} (hlo : lo ≤ f a.lo) (hhi : f a.hi ≤ hi) {x : K} (hx : a.mem x) :
    lo ≤ f x ∧ f x ≤ hi :=
  ⟨Std.le_trans hlo (hf _ _ (Std.le_refl _) hx.1 hx.2),
   Std.le_trans (hf _ _ hx.1 hx.2 (Std.le_refl _)) hhi⟩

variable [DecidableLE K]

/-! ### Rounding to nearest followed by a neighbour step -/

/-- Rounding to nearest in a set `F` with neighbour maps `pred` and `succ`. Nothing is assumed
    about ties, nor that `pred f` is the immediate neighbour: any smaller member of `F` will
    do. -/
structure NearestRounding (K : Type) [CommRing K] [LE K] [LT K] [DecidableLE K] where
  F    : K → Prop
  rn   : K → K
  pred : K → K
  succ : K → K
  rn_mem   : ∀ x, F (rn x)
  nearest  : ∀ x f, F f → absVal (x - rn x) ≤ absVal (x - f)
  pred_mem : ∀ f, F f → F (pred f)
  succ_mem : ∀ f, F f → F (succ f)
  pred_lt  : ∀ f, F f → pred f < f
  lt_succ  : ∀ f, F f → f < succ f

/-- The predecessor of the nearest representable number is a lower bound. -/
theorem NearestRounding.pred_rn_le (N : NearestRounding K) (x : K) : N.pred (N.rn x) ≤ x := by
  have h1 := N.nearest x _ (N.pred_mem _ (N.rn_mem x))
  have h2 := N.pred_lt _ (N.rn_mem x)
  generalize N.pred (N.rn x) = p at *
  generalize N.rn x = r at *
  simp only [absVal] at h1
  grind

/-- The successor of the nearest representable number is an upper bound. -/
theorem NearestRounding.le_succ_rn (N : NearestRounding K) (x : K) : x ≤ N.succ (N.rn x) := by
  have h1 := N.nearest x _ (N.succ_mem _ (N.rn_mem x))
  have h2 := N.lt_succ _ (N.rn_mem x)
  generalize N.succ (N.rn x) = p at *
  generalize N.rn x = r at *
  simp only [absVal] at h1
  grind

/-- Round to nearest, then step outwards: an outward rounding. -/
def NearestRounding.toOutward (N : NearestRounding K) : OutwardRounding K :=
  ⟨fun x => N.pred (N.rn x), fun x => N.succ (N.rn x), N.pred_rn_le, N.le_succ_rn⟩

/-! ### Products -/

variable [Min K] [Max K] [Std.LawfulOrderLeftLeaningMin K] [Std.LawfulOrderLeftLeaningMax K]

/-- Rounded multiplication: each of the four corner products is rounded down for the lower
    endpoint and up for the upper one, and the extremes are taken afterwards. -/
def OutwardRounding.mul (R : OutwardRounding K) (a b : IInterval K) : IInterval K :=
  ⟨min (min (R.down (a.lo * b.lo)) (R.down (a.lo * b.hi)))
       (min (R.down (a.hi * b.lo)) (R.down (a.hi * b.hi))),
   max (max (R.up (a.lo * b.lo)) (R.up (a.lo * b.hi)))
       (max (R.up (a.hi * b.lo)) (R.up (a.hi * b.hi))),
   by
     have h1 := R.down_le (a.lo * b.lo)
     have h2 := R.le_up (a.lo * b.lo)
     simp only [min_ite, max_ite]
     grind⟩

theorem OutwardRounding.mul_sound (R : OutwardRounding K) {x y : K} {a b : IInterval K}
    (hx : a.mem x) (hy : b.mem y) : (R.mul a b).mem (x * y) := by
  obtain ⟨hlo, hhi⟩ := IInterval.mul_corners hx hy
  have hlo' : R.down (a.lo * b.lo) ≤ x * y ∨ R.down (a.lo * b.hi) ≤ x * y ∨
      R.down (a.hi * b.lo) ≤ x * y ∨ R.down (a.hi * b.hi) ≤ x * y :=
    hlo.imp (Std.le_trans (R.down_le _)) <| .imp (Std.le_trans (R.down_le _)) <|
      .imp (Std.le_trans (R.down_le _)) (Std.le_trans (R.down_le _))
  have hhi' : x * y ≤ R.up (a.lo * b.lo) ∨ x * y ≤ R.up (a.lo * b.hi) ∨
      x * y ≤ R.up (a.hi * b.lo) ∨ x * y ≤ R.up (a.hi * b.hi) :=
    hhi.imp (Std.le_trans · (R.le_up _)) <| .imp (Std.le_trans · (R.le_up _)) <|
      .imp (Std.le_trans · (R.le_up _)) (Std.le_trans · (R.le_up _))
  exact IInterval.four_bounds hlo' hhi'

/-- Rounded squaring. The lower endpoint is `0` when the interval contains `0`. -/
def OutwardRounding.sq (R : OutwardRounding K) (a : IInterval K) : IInterval K :=
  ⟨if a.lo ≤ 0 ∧ 0 ≤ a.hi then 0 else min (R.down (a.lo * a.lo)) (R.down (a.hi * a.hi)),
   max (R.up (a.lo * a.lo)) (R.up (a.hi * a.hi)),
   by
     have h1 := R.down_le (a.lo * a.lo)
     have h2 := R.le_up (a.lo * a.lo)
     have h3 := mul_self_nonneg a.lo
     simp only [min_ite, max_ite]
     grind⟩

theorem OutwardRounding.sq_sound (R : OutwardRounding K) {x : K} {a : IInterval K}
    (hx : a.mem x) : (R.sq a).mem (x * x) := by
  have h0 := mul_self_nonneg x
  obtain ⟨h1, h2⟩ := IInterval.sq_corners hx
  have d1 := R.down_le (a.lo * a.lo)
  have d2 := R.down_le (a.hi * a.hi)
  have u1 := R.le_up (a.lo * a.lo)
  have u2 := R.le_up (a.hi * a.hi)
  simp only [IInterval.mem, OutwardRounding.sq, min_ite, max_ite]
  generalize x * x = t at *
  generalize R.down (a.lo * a.lo) = p1 at *
  generalize R.down (a.hi * a.hi) = p2 at *
  generalize R.up (a.lo * a.lo) = q1 at *
  generalize R.up (a.hi * a.hi) = q2 at *
  generalize a.lo * a.lo = p at *
  generalize a.hi * a.hi = q at *
  constructor <;> grind

end Ring

section Field

variable {K : Type} [Field K] [LE K] [LT K] [Std.LawfulOrderLT K] [Std.IsLinearOrder K]
  [OrderedRing K]

private theorem inv_anti_pos {a b : K} (ha : 0 < a) (hab : a ≤ b) : b⁻¹ ≤ a⁻¹ := by
  have hb : 0 < b := Std.lt_of_lt_of_le ha hab
  have h1 := (Field.IsOrdered.inv_pos_iff (R := K)).2 ha
  have h2 := (Field.IsOrdered.inv_pos_iff (R := K)).2 hb
  have h3 := OrderedRing.mul_le_mul_of_nonneg_right hab (Std.le_of_lt (OrderedRing.mul_pos h1 h2))
  have ea : a * (a⁻¹ * b⁻¹) = b⁻¹ := by
    rw [← Semiring.mul_assoc, Field.mul_inv_cancel (by grind), Semiring.one_mul]
  have eb : b * (a⁻¹ * b⁻¹) = a⁻¹ := by
    rw [CommSemiring.mul_comm a⁻¹, ← Semiring.mul_assoc, Field.mul_inv_cancel (by grind),
      Semiring.one_mul]
  rwa [ea, eb] at h3

private theorem inv_anti {a b : K} (h : 0 < a ∨ b < 0) (hab : a ≤ b) : b⁻¹ ≤ a⁻¹ := by
  rcases h with h | h
  · exact inv_anti_pos h hab
  · have := inv_anti_pos (a := -b) (b := -a) (by grind) (by grind)
    rw [Field.inv_neg, Field.inv_neg] at this
    grind

/-- Reciprocal of an interval that excludes zero. -/
def IInterval.inv (a : IInterval K) (h : 0 < a.lo ∨ a.hi < 0) : IInterval K :=
  ⟨a.hi⁻¹, a.lo⁻¹, inv_anti h a.valid⟩

theorem IInterval.inv_sound {x : K} {a : IInterval K} (h : 0 < a.lo ∨ a.hi < 0)
    (hx : a.mem x) : (a.inv h).mem x⁻¹ := by
  obtain ⟨h1, h2⟩ := hx
  exact ⟨inv_anti (by grind) h2, inv_anti (by grind) h1⟩

variable [DecidableLE K] [Min K] [Max K] [Std.LawfulOrderLeftLeaningMin K]
  [Std.LawfulOrderLeftLeaningMax K]

/-- Rounded division, with each corner quotient rounded once. Defined for a denominator interval
    that excludes zero. -/
def OutwardRounding.div (R : OutwardRounding K) (a b : IInterval K)
    (h : 0 < b.lo ∨ b.hi < 0) : IInterval K :=
  R.mul a (b.inv h)

/-- The corner products of `OutwardRounding.div` are the quotients an implementation computes. -/
theorem OutwardRounding.div_corner (a b : K) : a * b⁻¹ = a / b :=
  (Field.div_eq_mul_inv a b).symm

theorem OutwardRounding.div_sound (R : OutwardRounding K) {x y : K} {a b : IInterval K}
    (h : 0 < b.lo ∨ b.hi < 0) (hx : a.mem x) (hy : b.mem y) : (R.div a b h).mem (x / y) := by
  rw [Field.div_eq_mul_inv]
  exact R.mul_sound hx (IInterval.inv_sound h hy)

end Field

/-! ### The models are inhabited -/

/-- Rounding to the grid of multiples of `1 / s`, computed with `floor` and `ceil`. -/
def gridRounding (s : Nat) (hs : 0 < s) : OutwardRounding Rat where
  down x := ((x * s).floor : Rat) / s
  up x := ((x * s).ceil : Rat) / s
  down_le x := by
    have hs' : (0 : Rat) < s := by exact_mod_cast hs
    have h := Rat.floor_le (x * s)
    generalize ((x * s).floor : Rat) = f at *
    have : f / s * s = f := Rat.div_mul_cancel (Rat.ne_of_gt hs')
    exact Rat.le_of_mul_le_mul_right (by rw [this]; exact h) hs'
  le_up x := by
    have hs' : (0 : Rat) < s := by exact_mod_cast hs
    have h := Rat.le_ceil (x := x * s)
    generalize ((x * s).ceil : Rat) = f at *
    have : f / s * s = f := Rat.div_mul_cancel (Rat.ne_of_gt hs')
    exact Rat.le_of_mul_le_mul_right (by rw [this]; exact h) hs'

/-- Rounding to the nearest integer with ties upwards, and neighbours at distance one. -/
def integerNearest : NearestRounding Rat where
  F x := ∃ n : Int, x = n
  rn x := ((x + 1 / 2).floor : Int)
  pred x := x - 1
  succ x := x + 1
  rn_mem x := ⟨_, rfl⟩
  nearest x f hf := by
    obtain ⟨n, rfl⟩ := hf
    have h1 := Rat.floor_le (x + 1 / 2)
    have h2 := Rat.lt_floor_add_one (x + 1 / 2)
    generalize (x + 1 / 2).floor = m at *
    simp only [absVal]
    rcases Int.lt_trichotomy n m with h | h | h
    · have : (n : Rat) + 1 ≤ m := by exact_mod_cast h
      grind
    · subst h; grind
    · have : (m : Rat) + 1 ≤ n := by exact_mod_cast h
      grind
  pred_mem := by rintro _ ⟨n, rfl⟩; exact ⟨n - 1, by simp⟩
  succ_mem := by rintro _ ⟨n, rfl⟩; exact ⟨n + 1, by simp⟩
  pred_lt := by intro f _; grind
  lt_succ := by intro f _; grind

/-- `1/3 + 1/3` rounded outwards on the grid of quarters gives `[2/4, 3/4]`. -/
example :
    let R := gridRounding 4 (by decide)
    let s := R.add (.point (1 / 3)) (.point (1 / 3))
    s.lo = 1 / 2 ∧ s.hi = 3 / 4 := by
  decide +kernel

end Axioma
