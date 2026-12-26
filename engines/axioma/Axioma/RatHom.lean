/-!
  Axioma.RatHom — The canonical embedding of the rationals into a field of characteristic zero.

  `ratTo q = q.num / q.den` is proven to be a ring homomorphism from core `Rat` into every
  `Lean.Grind.Field` of characteristic zero. It is what lets certificate constants, which are
  exact dyadic rationals, be interpreted in `Rat`, in the reals, or in any other such field.
-/

namespace Axioma

open Lean.Grind

attribute [local instance] Semiring.natCast Ring.intCast

variable {K : Type _} [Field K]

/-- The value of the rational `q` in the field `K`. -/
def ratTo (q : Rat) : K :=
  ((q.num : Int) : K) / ((q.den : Nat) : K)

theorem ratTo_intCast (n : Int) : (ratTo (n : Rat) : K) = (n : K) := by
  simp only [ratTo, Rat.num_intCast, Rat.den_intCast, Semiring.natCast_one]
  rw [Field.div_eq_mul_inv, Field.inv_one, Semiring.mul_one]

section CharZero

variable [IsCharP K 0]

theorem den_ne_zero (q : Rat) : ((q.den : Nat) : K) ≠ 0 :=
  Field.natCast_ne_zero q.den_nz

/-- `ratTo q` is the unique field element with `den * x = num`. -/
theorem ratTo_mul_den (q : Rat) : (ratTo q : K) * ((q.den : Nat) : K) = ((q.num : Int) : K) := by
  rw [ratTo, Field.div_mul_cancel (den_ne_zero q)]

omit [IsCharP K 0] in
private theorem eq_of_mul_right {a b c : K} (hc : c ≠ 0) (h : a * c = b * c) : a = b := by
  have := congrArg (· * c⁻¹) h
  simpa [Semiring.mul_assoc, Field.mul_inv_cancel hc, Semiring.mul_one] using this

/-- Cross-multiplied form of rational addition, as an integer identity. -/
private theorem add_cross (a b : Rat) :
    (a + b).num * (a.den * b.den) = (a.num * b.den + b.num * a.den) * (a + b).den := by
  have h := Rat.add_def' a b
  have hne : a.den * b.den ≠ 0 := Nat.mul_ne_zero a.den_nz b.den_nz
  have h2 : mkRat (a + b).num (a + b).den =
      mkRat (a.num * b.den + b.num * a.den) (a.den * b.den) := by
    rw [Rat.mkRat_self]; exact h
  have h3 := (Rat.mkRat_eq_iff (a + b).den_nz hne).1 h2
  simpa using h3

private theorem mul_cross (a b : Rat) :
    (a * b).num * (a.den * b.den) = (a.num * b.num) * (a * b).den := by
  have h := Rat.mul_def' a b
  have hne : a.den * b.den ≠ 0 := Nat.mul_ne_zero a.den_nz b.den_nz
  have h2 : mkRat (a * b).num (a * b).den = mkRat (a.num * b.num) (a.den * b.den) := by
    rw [Rat.mkRat_self]; exact h
  have h3 := (Rat.mkRat_eq_iff (a * b).den_nz hne).1 h2
  simpa using h3

theorem ratTo_add (a b : Rat) : (ratTo (a + b) : K) = ratTo a + ratTo b := by
  have hc := congrArg (fun n : Int => (n : K)) (add_cross a b)
  simp only [Ring.intCast_mul, Ring.intCast_add, Ring.intCast_natCast] at hc
  have ha := ratTo_mul_den (K := K) a
  have hb := ratTo_mul_den (K := K) b
  have hab := ratTo_mul_den (K := K) (a + b)
  have h1 := den_ne_zero (K := K) a
  have h2 := den_ne_zero (K := K) b
  have h3 := den_ne_zero (K := K) (a + b)
  apply eq_of_mul_right h1
  apply eq_of_mul_right h2
  apply eq_of_mul_right h3
  grind

theorem ratTo_mul (a b : Rat) : (ratTo (a * b) : K) = ratTo a * ratTo b := by
  have hc := congrArg (fun n : Int => (n : K)) (mul_cross a b)
  simp only [Ring.intCast_mul, Ring.intCast_natCast] at hc
  have ha := ratTo_mul_den (K := K) a
  have hb := ratTo_mul_den (K := K) b
  have hab := ratTo_mul_den (K := K) (a * b)
  have h1 := den_ne_zero (K := K) a
  have h2 := den_ne_zero (K := K) b
  have h3 := den_ne_zero (K := K) (a * b)
  apply eq_of_mul_right h1
  apply eq_of_mul_right h2
  apply eq_of_mul_right h3
  grind

end CharZero

theorem ratTo_neg (a : Rat) : (ratTo (-a) : K) = -ratTo a := by
  simp only [ratTo, Rat.neg_num, Rat.neg_den, Ring.intCast_neg, Field.div_eq_mul_inv]
  grind

theorem ratTo_sub [IsCharP K 0] (a b : Rat) : (ratTo (a - b) : K) = ratTo a - ratTo b := by
  rw [Rat.sub_eq_add_neg, ratTo_add, ratTo_neg]
  grind

theorem ratTo_zero : (ratTo 0 : K) = 0 := by
  have := ratTo_intCast (K := K) 0
  simpa [Ring.intCast_zero] using this

theorem ratTo_one : (ratTo 1 : K) = 1 := by
  have := ratTo_intCast (K := K) 1
  simpa [Ring.intCast_one] using this

/-- On `Rat` itself the embedding is the identity. -/
theorem ratTo_rat (q : Rat) : (ratTo q : Rat) = q := by
  have h := Rat.mkRat_self q
  rw [Rat.mkRat_eq_div] at h
  exact h

end Axioma
