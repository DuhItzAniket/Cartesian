import Axioma.Expr
import Axioma.Interval

/-!
  Axioma.Calculus — Forward-mode dual numbers and symbolic differentiation.

  `AExpr.dualEval` models `Abscissa::Tape::eval_dual` and `AExpr.diff` models
  `Abscissa::differentiate` before numeric simplification. Two kinds of statement are proven.

  * Agreement (`dualEval_der_eq_diff_evalIn`): the tangent of the dual evaluation equals the value
    of the symbolic derivative. It holds on the fragment `IsElem`: ring operations, literal
    natural exponents, `div`, `sin`, `cos`, `exp`, `ln`, `sqrt`, and `rpow` with a constant
    exponent. The heads are uninterpreted, so this says that both algorithms apply the same
    formal rules, not that those rules are the analytic derivatives.
  * Correctness on the polynomial fragment `IsPoly`. In every field of characteristic zero,
    `e(x + h) = e(x) + h e'(x) + h² r(h)` with a polynomial `r` that does not depend on `h`
    (`diff_is_derivative`). In every ordered field the symbolic derivative is the derivative in
    the sense of limits (`diff_is_limit`).

  `abs`, `min`, `max` and `rpow` with a variable exponent are outside both fragments; their
  tangent is set to `0` here, unlike in the Rust code, and no theorem speaks about it. For the
  exponent `0` both functions give `0`, whereas `eval_dual` computes `0 * x^(-1) * x'`, which is
  NaN at `x = 0` in `f64`. Everything is exact arithmetic over a field of characteristic zero.
-/

namespace Axioma

open Lean.Grind

attribute [local instance] Semiring.natCast Ring.intCast

variable {K : Type} [Field K]

/-- Dual number `val + der · ε` with `ε² = 0`. -/
structure Dual (K : Type) where
  val : K
  der : K
  deriving DecidableEq, Repr

def Dual.const (c : K) : Dual K := ⟨c, 0⟩
def Dual.neg (a : Dual K) : Dual K := ⟨-a.val, -a.der⟩
def Dual.add (a b : Dual K) : Dual K := ⟨a.val + b.val, a.der + b.der⟩
def Dual.sub (a b : Dual K) : Dual K := ⟨a.val - b.val, a.der - b.der⟩
def Dual.mul (a b : Dual K) : Dual K := ⟨a.val * b.val, a.der * b.val + a.val * b.der⟩
def Dual.sq (a : Dual K) : Dual K := ⟨a.val * a.val, 2 * a.val * a.der⟩

/-! Ring laws of the dual numbers `K[ε]/(ε²)`. -/

theorem Dual.add_comm (a b : Dual K) : Dual.add a b = Dual.add b a := by
  cases a; cases b; simp only [Dual.add, Dual.mk.injEq]; grind

theorem Dual.mul_comm (a b : Dual K) : Dual.mul a b = Dual.mul b a := by
  cases a; cases b; simp only [Dual.mul, Dual.mk.injEq]; grind

theorem Dual.mul_assoc (a b c : Dual K) :
    Dual.mul (Dual.mul a b) c = Dual.mul a (Dual.mul b c) := by
  cases a; cases b; cases c; simp only [Dual.mul, Dual.mk.injEq]; grind

theorem Dual.mul_add (a b c : Dual K) :
    Dual.mul a (Dual.add b c) = Dual.add (Dual.mul a b) (Dual.mul a c) := by
  cases a; cases b; cases c; simp only [Dual.mul, Dual.add, Dual.mk.injEq]; grind

theorem Dual.sq_eq_mul_self (a : Dual K) : Dual.sq a = Dual.mul a a := by
  cases a; simp only [Dual.sq, Dual.mul, Dual.mk.injEq]; grind

/-- Constant node with value `q`. -/
def AExpr.ofRat (q : Rat) : AExpr :=
  if q.den = 1 then .int q.num else .rat q

theorem AExpr.ofRat_eval (v : Valuation K) (q : Rat) : (AExpr.ofRat q).evalIn v = ratTo q := by
  unfold AExpr.ofRat
  split
  · next h =>
      have hq : ((q.num : Int) : Rat) = q := Rat.ext rfl h.symm
      rw [AExpr.evalIn, ← ratTo_intCast, hq]
  · rfl

/-- Forward-mode evaluation with respect to the variable `x`. -/
def AExpr.dualEval (v : Valuation K) (x : String) : AExpr → Dual K
  | .int n   => Dual.const (n : K)
  | .rat q   => Dual.const (ratTo q)
  | .var s   => ⟨v.var s, if s = x then 1 else 0⟩
  | .neg a   => Dual.neg (a.dualEval v x)
  | .sq a    => Dual.sq (a.dualEval v x)
  | .add a b => Dual.add (a.dualEval v x) (b.dualEval v x)
  | .sub a b => Dual.sub (a.dualEval v x) (b.dualEval v x)
  | .mul a b => Dual.mul (a.dualEval v x) (b.dualEval v x)
  | .pow a n =>
      let d := a.dualEval v x
      ⟨d.val ^ n, (n : K) * d.val ^ (n - 1) * d.der⟩
  | .un f a =>
      let d := a.dualEval v x
      ⟨v.un f d.val,
       match f with
       | .sin  => v.un .cos d.val * d.der
       | .cos  => -(v.un .sin d.val) * d.der
       | .exp  => v.un .exp d.val * d.der
       | .ln   => v.bin .div d.der d.val
       | .sqrt => v.bin .div d.der (2 * v.un .sqrt d.val)
       | .abs  => 0⟩
  | .bin f a b =>
      let d := a.dualEval v x
      let e := b.dualEval v x
      ⟨v.bin f d.val e.val,
       match f, b.num? with
       | .div, _ => v.bin .div (d.der * e.val - d.val * e.der) (e.val * e.val)
       | .rpow, some _ => e.val * v.bin .rpow d.val (e.val - 1) * d.der
       | _, _ => 0⟩

/-- Symbolic derivative with respect to `x`. -/
def AExpr.diff (x : String) : AExpr → AExpr
  | .int _   => .int 0
  | .rat _   => .int 0
  | .var s   => if s = x then .int 1 else .int 0
  | .neg a   => .neg (a.diff x)
  | .sq a    => .mul (.mul (.int 2) a) (a.diff x)
  | .add a b => .add (a.diff x) (b.diff x)
  | .sub a b => .sub (a.diff x) (b.diff x)
  | .mul a b => .add (.mul (a.diff x) b) (.mul a (b.diff x))
  | .pow _ 0 => .int 0
  | .pow a (n + 1) => .mul (.mul (.int (n + 1 : Nat)) (.pow a n)) (a.diff x)
  | .un .sin a  => .mul (.un .cos a) (a.diff x)
  | .un .cos a  => .mul (.neg (.un .sin a)) (a.diff x)
  | .un .exp a  => .mul (.un .exp a) (a.diff x)
  | .un .ln a   => .bin .div (a.diff x) a
  | .un .sqrt a => .bin .div (a.diff x) (.mul (.int 2) (.un .sqrt a))
  | .un .abs _  => .int 0
  | .bin .div a b => .bin .div (.sub (.mul (a.diff x) b) (.mul a (b.diff x))) (.sq b)
  | .bin .rpow a b =>
      match b.num? with
      | some c => .mul (.mul b (.bin .rpow a (.ofRat (c - 1)))) (a.diff x)
      | none => .int 0
  | .bin _ _ _ => .int 0

/-- Polynomial expressions with rational coefficients. A power has a literal natural exponent by
    construction of `AExpr.pow`; negative exponents do not belong to this fragment. -/
inductive AExpr.IsPoly : AExpr → Prop where
  | int (n : Int) : AExpr.IsPoly (.int n)
  | rat (q : Rat) : AExpr.IsPoly (.rat q)
  | var (s : String) : AExpr.IsPoly (.var s)
  | neg {a : AExpr} : AExpr.IsPoly a → AExpr.IsPoly (.neg a)
  | sq {a : AExpr} : AExpr.IsPoly a → AExpr.IsPoly (.sq a)
  | add {a b : AExpr} : AExpr.IsPoly a → AExpr.IsPoly b → AExpr.IsPoly (.add a b)
  | sub {a b : AExpr} : AExpr.IsPoly a → AExpr.IsPoly b → AExpr.IsPoly (.sub a b)
  | mul {a b : AExpr} : AExpr.IsPoly a → AExpr.IsPoly b → AExpr.IsPoly (.mul a b)
  | pow {a : AExpr} (n : Nat) : AExpr.IsPoly a → AExpr.IsPoly (.pow a n)

/-- Expressions on which both differentiation algorithms apply the same formal rules. -/
inductive AExpr.IsElem : AExpr → Prop where
  | int (n : Int) : AExpr.IsElem (.int n)
  | rat (q : Rat) : AExpr.IsElem (.rat q)
  | var (s : String) : AExpr.IsElem (.var s)
  | neg {a : AExpr} : AExpr.IsElem a → AExpr.IsElem (.neg a)
  | sq {a : AExpr} : AExpr.IsElem a → AExpr.IsElem (.sq a)
  | add {a b : AExpr} : AExpr.IsElem a → AExpr.IsElem b → AExpr.IsElem (.add a b)
  | sub {a b : AExpr} : AExpr.IsElem a → AExpr.IsElem b → AExpr.IsElem (.sub a b)
  | mul {a b : AExpr} : AExpr.IsElem a → AExpr.IsElem b → AExpr.IsElem (.mul a b)
  | pow {a : AExpr} (n : Nat) : AExpr.IsElem a → AExpr.IsElem (.pow a n)
  | un {a : AExpr} (f : UnFn) : f ≠ .abs → AExpr.IsElem a → AExpr.IsElem (.un f a)
  | div {a b : AExpr} : AExpr.IsElem a → AExpr.IsElem b → AExpr.IsElem (.bin .div a b)
  | rpow {a b : AExpr} (c : Rat) : b.num? = some c → AExpr.IsElem a →
      AExpr.IsElem (.bin .rpow a b)

theorem AExpr.IsPoly.isElem {e : AExpr} (h : e.IsPoly) : e.IsElem := by
  induction h with
  | int n => exact .int n
  | rat q => exact .rat q
  | var s => exact .var s
  | neg _ ih => exact .neg ih
  | sq _ ih => exact .sq ih
  | add _ _ iha ihb => exact .add iha ihb
  | sub _ _ iha ihb => exact .sub iha ihb
  | mul _ _ iha ihb => exact .mul iha ihb
  | pow n _ ih => exact .pow n ih

theorem AExpr.IsElem.of_num? {b : AExpr} {c : Rat} (h : b.num? = some c) : b.IsElem := by
  cases b <;> simp only [AExpr.num?, reduceCtorEq] at h
  · exact .int _
  · exact .rat _

theorem AExpr.IsElem.ofRat (q : Rat) : (AExpr.ofRat q).IsElem := by
  unfold AExpr.ofRat
  split
  · exact .int _
  · exact .rat _

/-- The primal component of the dual evaluation equals `evalIn`, for every expression. -/
theorem dualEval_val_eq_evalIn (v : Valuation K) (x : String) (e : AExpr) :
    (e.dualEval v x).val = e.evalIn v := by
  induction e <;> simp_all only [AExpr.dualEval, AExpr.evalIn, Dual.const, Dual.neg, Dual.sq,
    Dual.add, Dual.sub, Dual.mul]

section CharZero

variable [IsCharP K 0]

/-- **Agreement of the two differentiation algorithms** on `IsElem`, for every interpretation of
    the heads. -/
theorem dualEval_der_eq_diff_evalIn_elem (v : Valuation K) (x : String) {e : AExpr}
    (h : e.IsElem) : (e.dualEval v x).der = (e.diff x).evalIn v := by
  induction h with
  | int n | rat q =>
      simp only [AExpr.dualEval, Dual.const, AExpr.diff, AExpr.evalIn, Ring.intCast_zero]
  | var s =>
      simp only [AExpr.dualEval, AExpr.diff]
      split <;> simp only [AExpr.evalIn, Ring.intCast_zero, Ring.intCast_one]
  | neg _ ih =>
      simp only [AExpr.dualEval, Dual.neg, AExpr.diff, AExpr.evalIn, ih]
  | sq _ ih =>
      simp only [AExpr.dualEval, Dual.sq, AExpr.diff, AExpr.evalIn, ih, dualEval_val_eq_evalIn]
      grind
  | add _ _ iha ihb =>
      simp only [AExpr.dualEval, Dual.add, AExpr.diff, AExpr.evalIn, iha, ihb]
  | sub _ _ iha ihb =>
      simp only [AExpr.dualEval, Dual.sub, AExpr.diff, AExpr.evalIn, iha, ihb]
  | mul _ _ iha ihb =>
      simp only [AExpr.dualEval, Dual.mul, AExpr.diff, AExpr.evalIn, iha, ihb,
        dualEval_val_eq_evalIn]
  | pow n _ ih =>
      cases n with
      | zero =>
          simp only [AExpr.dualEval, AExpr.diff, AExpr.evalIn, Ring.intCast_zero,
            Semiring.natCast_zero, Semiring.zero_mul]
      | succ n =>
          simp only [AExpr.dualEval, AExpr.diff, AExpr.evalIn, ih, dualEval_val_eq_evalIn,
            Nat.add_sub_cancel, Ring.intCast_natCast]
  | un f hf _ ih =>
      cases f with
      | abs => exact absurd rfl hf
      | sqrt =>
          have h2 : ((2 : Int) : K) = 2 := Ring.intCast_ofNat 2
          simp only [AExpr.dualEval, AExpr.diff, AExpr.evalIn, ih, dualEval_val_eq_evalIn, h2]
      | _ => simp only [AExpr.dualEval, AExpr.diff, AExpr.evalIn, ih, dualEval_val_eq_evalIn]
  | div _ _ iha ihb =>
      simp only [AExpr.dualEval, AExpr.diff, AExpr.evalIn, iha, ihb, dualEval_val_eq_evalIn]
  | rpow c hc _ ih =>
      have hsub : (ratTo c : K) - 1 = ratTo (c - 1) := by rw [ratTo_sub, ratTo_one]
      simp only [AExpr.dualEval, AExpr.diff, hc, AExpr.evalIn, ih, dualEval_val_eq_evalIn,
        AExpr.ofRat_eval, AExpr.num?_sound v hc, hsub]

/-- Agreement on polynomial expressions. -/
theorem dualEval_der_eq_diff_evalIn (v : Valuation K) (x : String) {e : AExpr} (h : e.IsPoly) :
    (e.dualEval v x).der = (e.diff x).evalIn v :=
  dualEval_der_eq_diff_evalIn_elem v x h.isElem

theorem dualEval_eq_evalIn_and_diff (v : Valuation K) (x : String) {e : AExpr} (h : e.IsElem) :
    e.dualEval v x = ⟨e.evalIn v, (e.diff x).evalIn v⟩ := by
  rw [← dualEval_val_eq_evalIn v x e, ← dualEval_der_eq_diff_evalIn_elem v x h]

end CharZero

/-- Differentiation preserves polynomial expressions. -/
theorem diff_preserves_isPoly (x : String) {e : AExpr} (h : e.IsPoly) : (e.diff x).IsPoly := by
  induction h with
  | int | rat => exact .int 0
  | var s =>
      simp only [AExpr.diff]
      split
      · exact .int 1
      · exact .int 0
  | neg _ ih => exact .neg ih
  | sq h ih => exact .mul (.mul (.int 2) h) ih
  | add _ _ iha ihb => exact .add iha ihb
  | sub _ _ iha ihb => exact .sub iha ihb
  | mul ha hb iha ihb => exact .add (.mul iha hb) (.mul ha ihb)
  | pow n h ih =>
      cases n with
      | zero => exact .int 0
      | succ n => exact .mul (.mul (.int _) (.pow n h)) ih

/-- Differentiation preserves the elementary fragment. -/
theorem diff_preserves_isElem (x : String) {e : AExpr} (h : e.IsElem) : (e.diff x).IsElem := by
  induction h with
  | int | rat => exact .int 0
  | var s =>
      simp only [AExpr.diff]
      split
      · exact .int 1
      · exact .int 0
  | neg _ ih => exact .neg ih
  | sq h ih => exact .mul (.mul (.int 2) h) ih
  | add _ _ iha ihb => exact .add iha ihb
  | sub _ _ iha ihb => exact .sub iha ihb
  | mul ha hb iha ihb => exact .add (.mul iha hb) (.mul ha ihb)
  | pow n h ih =>
      cases n with
      | zero => exact .int 0
      | succ n => exact .mul (.mul (.int _) (.pow n h)) ih
  | un f hf h ih =>
      cases f
      · exact .mul (.un .cos (by decide) h) ih
      · exact .mul (.neg (.un .sin (by decide) h)) ih
      · exact .mul (.un .exp (by decide) h) ih
      · exact .div ih h
      · exact .div ih (.mul (.int 2) (.un .sqrt (by decide) h))
      · exact absurd rfl hf
  | div ha hb iha ihb => exact .div (.sub (.mul iha hb) (.mul ha ihb)) (.sq hb)
  | rpow c hc h ih =>
      have hnum : (AExpr.ofRat (c - 1)).num? = some (c - 1) := by
        unfold AExpr.ofRat
        split
        · next hd => exact congrArg some (Rat.ext rfl hd.symm)
        · rfl
      simp only [AExpr.diff, hc]
      exact .mul (.mul (.of_num? hc) (.rpow _ hnum h)) ih

/-! ### The symbolic derivative is a derivative -/

/-- The valuation with `x` displaced by `h`. -/
def Valuation.shift (v : Valuation K) (x : String) (h : K) : Valuation K :=
  { v with var := fun s => if s = x then v.var s + h else v.var s }

/-- Functions that are polynomials in their argument, with fixed coefficients. -/
inductive PolyFun : (K → K) → Prop
  | const (c : K) : PolyFun fun _ => c
  | arg : PolyFun fun h => h
  | add {f g : K → K} : PolyFun f → PolyFun g → PolyFun fun h => f h + g h
  | sub {f g : K → K} : PolyFun f → PolyFun g → PolyFun fun h => f h - g h
  | mul {f g : K → K} : PolyFun f → PolyFun g → PolyFun fun h => f h * g h

private theorem pow_expand (a d : K) {r : K → K} (hr : PolyFun r) : ∀ n : Nat,
    ∃ t, PolyFun t ∧
      ∀ h, (a + h * d + h * h * r h) ^ n = a ^ n + h * ((n : K) * a ^ (n - 1) * d) + h * h * t h
  | 0 => ⟨fun _ => 0, .const 0, fun h => by
      rw [Semiring.pow_zero, Semiring.pow_zero, Semiring.natCast_zero]; grind⟩
  | n + 1 => by
      obtain ⟨t, hpt, ht⟩ := pow_expand a d hr n
      have hn : (n : K) * a ^ (n - 1) * a = (n : K) * a ^ n := by
        cases n with
        | zero => rw [Semiring.natCast_zero]; grind
        | succ m => rw [Nat.add_sub_cancel, Semiring.pow_succ, Semiring.mul_assoc]
      refine ⟨fun h => t h * (a + h * d + h * h * r h) +
        ((n : K) * a ^ (n - 1) * d) * (d + h * r h) + a ^ n * r h, ?_, fun h => ?_⟩
      · exact .add (.add (.mul hpt (.add (.add (.const _) (.mul .arg (.const _)))
          (.mul (.mul .arg .arg) hr))) (.mul (.const _) (.add (.const _) (.mul .arg hr))))
          (.mul (.const _) hr)
      · rw [Semiring.pow_succ, ht, Semiring.natCast_succ, Nat.add_sub_cancel, Semiring.pow_succ]
        generalize (n : K) * a ^ (n - 1) = p at *
        generalize a ^ n = q at *
        grind

/-- **Correctness on polynomials.** The symbolic derivative is the coefficient of `h` in the
    expansion of `e(x + h)`: the remainder is `h²` times a polynomial in `h`. The polynomial is
    chosen before `h`. If it could depend on `h`, the equation would hold in a field with any
    number in place of the derivative. -/
theorem diff_is_derivative (v : Valuation K) (x : String) {e : AExpr} (he : e.IsPoly) :
    ∃ r, PolyFun r ∧
      ∀ h, e.evalIn (v.shift x h) = e.evalIn v + h * (e.diff x).evalIn v + h * h * r h := by
  induction he with
  | int n | rat q =>
      exact ⟨_, .const 0, fun h => by
        simp only [AExpr.evalIn, AExpr.diff, Ring.intCast_zero]; grind⟩
  | var s =>
      refine ⟨_, .const 0, fun h => ?_⟩
      simp only [AExpr.evalIn, AExpr.diff, Valuation.shift]
      split <;> simp only [AExpr.evalIn, Ring.intCast_zero, Ring.intCast_one] <;> grind
  | neg _ ih =>
      obtain ⟨r, hp, hr⟩ := ih
      exact ⟨_, .sub (.const 0) hp, fun h => by
        simp only [AExpr.evalIn, AExpr.diff, hr]; grind⟩
  | @sq a _ ih =>
      obtain ⟨r, hp, hr⟩ := ih
      have hq := PolyFun.add (.const ((a.diff x).evalIn v)) (.mul .arg hp)
      refine ⟨_, .add (.mul (.const (2 * a.evalIn v)) hp) (.mul hq hq), fun h => ?_⟩
      simp only [AExpr.evalIn, AExpr.diff, hr]; grind
  | add _ _ iha ihb =>
      obtain ⟨r, hp, hr⟩ := iha; obtain ⟨t, hq, ht⟩ := ihb
      exact ⟨_, .add hp hq, fun h => by simp only [AExpr.evalIn, AExpr.diff, hr, ht]; grind⟩
  | sub _ _ iha ihb =>
      obtain ⟨r, hp, hr⟩ := iha; obtain ⟨t, hq, ht⟩ := ihb
      exact ⟨_, .sub hp hq, fun h => by simp only [AExpr.evalIn, AExpr.diff, hr, ht]; grind⟩
  | @mul a b _ _ iha ihb =>
      obtain ⟨r, hp, hr⟩ := iha; obtain ⟨t, hq, ht⟩ := ihb
      refine ⟨_, .add (.add (.mul (.const (a.evalIn v)) hq) (.mul hp (.const (b.evalIn v))))
        (.mul (.add (.const ((a.diff x).evalIn v)) (.mul .arg hp))
          (.add (.const ((b.diff x).evalIn v)) (.mul .arg hq))), fun h => ?_⟩
      simp only [AExpr.evalIn, AExpr.diff, hr, ht]; grind
  | @pow a n _ ih =>
      obtain ⟨r, hp, hr⟩ := ih
      obtain ⟨t, hq, ht⟩ := pow_expand (a.evalIn v) ((a.diff x).evalIn v) hp n
      refine ⟨t, hq, fun h => ?_⟩
      rw [AExpr.evalIn, hr, ht]
      cases n with
      | zero =>
          simp only [AExpr.evalIn, AExpr.diff, Ring.intCast_zero, Semiring.natCast_zero,
            Semiring.zero_mul]
      | succ n =>
          simp only [AExpr.evalIn, AExpr.diff, Nat.add_sub_cancel, Ring.intCast_natCast]

section Limit

variable {K : Type} [Field K] [LE K] [LT K] [Std.LawfulOrderLT K] [Std.IsLinearOrder K]
  [OrderedRing K]

private theorem abs_mul_le {a b m n : K} (ha : -m ≤ a ∧ a ≤ m) (hb : -n ≤ b ∧ b ≤ n) :
    -(m * n) ≤ a * b ∧ a * b ≤ m * n := by
  have h1 : 0 ≤ (m - a) * (n + b) := OrderedRing.mul_nonneg (by grind) (by grind)
  have h2 : 0 ≤ (m + a) * (n - b) := OrderedRing.mul_nonneg (by grind) (by grind)
  have h3 : 0 ≤ (m - a) * (n - b) := OrderedRing.mul_nonneg (by grind) (by grind)
  have h4 : 0 ≤ (m + a) * (n + b) := OrderedRing.mul_nonneg (by grind) (by grind)
  grind

/-- A polynomial is bounded on `[-1, 1]`. -/
theorem PolyFun.bounded {r : K → K} (hr : PolyFun r) :
    ∃ m, 0 < m ∧ ∀ h, -1 ≤ h ∧ h ≤ 1 → -m ≤ r h ∧ r h ≤ m := by
  have h01 : (0 : K) < 1 := OrderedRing.zero_lt_one
  induction hr with
  | const c =>
      rcases Std.le_total (a := (0 : K)) (b := c) with h | h
      · exact ⟨c + 1, by grind, fun _ _ => by grind⟩
      · exact ⟨-c + 1, by grind, fun _ _ => by grind⟩
  | arg => exact ⟨1, h01, fun _ h => h⟩
  | add _ _ hf hg =>
      obtain ⟨m, hm, hf⟩ := hf; obtain ⟨n, hn, hg⟩ := hg
      exact ⟨m + n, by grind, fun h hh => by have := hf h hh; have := hg h hh; grind⟩
  | sub _ _ hf hg =>
      obtain ⟨m, hm, hf⟩ := hf; obtain ⟨n, hn, hg⟩ := hg
      exact ⟨m + n, by grind, fun h hh => by have := hf h hh; have := hg h hh; grind⟩
  | mul _ _ hf hg =>
      obtain ⟨m, hm, hf⟩ := hf; obtain ⟨n, hn, hg⟩ := hg
      exact ⟨m * n, OrderedRing.mul_pos hm hn, fun h hh => abs_mul_le (hf h hh) (hg h hh)⟩

/-- **The symbolic derivative of a polynomial is its derivative** in the sense of limits:
    `|e(x + h) - e(x) - h e'(x)| ≤ ε |h|` for all sufficiently small `h`. -/
theorem diff_is_limit [DecidableLE K] (v : Valuation K) (x : String) {e : AExpr} (he : e.IsPoly)
    {ε : K} (hε : 0 < ε) : ∃ δ, 0 < δ ∧ ∀ h, absVal h ≤ δ →
      absVal (e.evalIn (v.shift x h) - e.evalIn v - h * (e.diff x).evalIn v) ≤ ε * absVal h := by
  obtain ⟨r, hp, hr⟩ := diff_is_derivative v x he
  obtain ⟨m, hm, hb⟩ := hp.bounded
  have hinv : 0 < m⁻¹ := (Field.IsOrdered.inv_pos_iff (R := K)).2 hm
  have hcancel : ε * m⁻¹ * m = ε := by
    rw [Semiring.mul_assoc, CommSemiring.mul_comm m⁻¹, Field.mul_inv_cancel (by grind),
      Semiring.mul_one]
  obtain ⟨δ, h0, h1, hδ⟩ : ∃ δ : K, 0 < δ ∧ δ ≤ 1 ∧ δ * m ≤ ε := by
    rcases Std.le_total (a := ε * m⁻¹) (b := (1 : K)) with h | h
    · exact ⟨ε * m⁻¹, OrderedRing.mul_pos hε hinv, h, by grind⟩
    · refine ⟨1, OrderedRing.zero_lt_one, by grind, ?_⟩
      have := OrderedRing.mul_le_mul_of_nonneg_right h (Std.le_of_lt hm)
      grind
  refine ⟨δ, h0, fun h hh => ?_⟩
  have hself : -absVal h ≤ h ∧ h ≤ absVal h := by simp only [absVal]; grind
  have hrem := abs_mul_le hself (hb h (by grind))
  have hsmall := OrderedRing.mul_le_mul_of_nonneg_right hh (Std.le_of_lt hm)
  have hprod := abs_mul_le hself (n := ε) (b := h * r h) (by grind)
  have hexp : e.evalIn (v.shift x h) - e.evalIn v - h * (e.diff x).evalIn v = h * (h * r h) := by
    rw [hr]; grind
  rw [hexp]
  generalize absVal h = a at *
  simp only [absVal]
  grind

end Limit

/-! ### Linearity, product rule and iterated derivatives -/

theorem diff_const_evalIn (v : Valuation K) (x : String) (c : Int) :
    ((AExpr.int c).diff x).evalIn v = 0 := by
  simp only [AExpr.diff, AExpr.evalIn, Ring.intCast_zero]

theorem diff_var_self_evalIn (v : Valuation K) (x : String) :
    ((AExpr.var x).diff x).evalIn v = 1 := by
  simp only [AExpr.diff, ↓reduceIte, AExpr.evalIn, Ring.intCast_one]

theorem diff_var_other_evalIn (v : Valuation K) (x y : String) (hne : y ≠ x) :
    ((AExpr.var y).diff x).evalIn v = 0 := by
  simp only [AExpr.diff, hne, ↓reduceIte, AExpr.evalIn, Ring.intCast_zero]

theorem diff_neg_evalIn (v : Valuation K) (x : String) (a : AExpr) :
    ((AExpr.neg a).diff x).evalIn v = -((a.diff x).evalIn v) := rfl

theorem diff_add_evalIn (v : Valuation K) (x : String) (a b : AExpr) :
    ((AExpr.add a b).diff x).evalIn v = (a.diff x).evalIn v + (b.diff x).evalIn v := rfl

theorem diff_sub_evalIn (v : Valuation K) (x : String) (a b : AExpr) :
    ((AExpr.sub a b).diff x).evalIn v = (a.diff x).evalIn v - (b.diff x).evalIn v := rfl

theorem diff_scale_evalIn (v : Valuation K) (x : String) (c : Int) (a : AExpr) :
    ((AExpr.mul (.int c) a).diff x).evalIn v = (c : K) * (a.diff x).evalIn v := by
  simp only [AExpr.diff, AExpr.evalIn, Ring.intCast_zero]
  grind

theorem diff_mul_evalIn (v : Valuation K) (x : String) (a b : AExpr) :
    ((AExpr.mul a b).diff x).evalIn v =
      (a.diff x).evalIn v * b.evalIn v + a.evalIn v * (b.diff x).evalIn v := rfl

theorem diff_linear_comb_evalIn (v : Valuation K) (x : String) (c1 c2 : Int) (a b : AExpr) :
    ((AExpr.add (.mul (.int c1) a) (.mul (.int c2) b)).diff x).evalIn v =
      (c1 : K) * (a.diff x).evalIn v + (c2 : K) * (b.diff x).evalIn v := by
  rw [diff_add_evalIn, diff_scale_evalIn, diff_scale_evalIn]

/-- Iterated symbolic derivative `∂ᵏe / ∂xᵏ`. -/
def AExpr.diffN (x : String) : Nat → AExpr → AExpr
  | 0, e => e
  | k + 1, e => (e.diffN x k).diff x

theorem diffN_zero (x : String) (e : AExpr) : e.diffN x 0 = e := rfl

theorem diffN_succ (x : String) (k : Nat) (e : AExpr) :
    e.diffN x (k + 1) = (e.diffN x k).diff x := rfl

theorem diffN_preserves_isPoly (x : String) :
    ∀ (k : Nat) {e : AExpr}, e.IsPoly → (e.diffN x k).IsPoly
  | 0, _, hp => hp
  | k + 1, _, hp => diff_preserves_isPoly x (diffN_preserves_isPoly x k hp)

theorem diffN_preserves_isElem (x : String) :
    ∀ (k : Nat) {e : AExpr}, e.IsElem → (e.diffN x k).IsElem
  | 0, _, hp => hp
  | k + 1, _, hp => diff_preserves_isElem x (diffN_preserves_isElem x k hp)

/-- The dual evaluation of the `k`-th symbolic derivative yields the `(k+1)`-th one. -/
theorem dualEval_der_diffN_eq_evalIn [IsCharP K 0] (v : Valuation K) (x : String) (k : Nat)
    {e : AExpr} (hp : e.IsPoly) :
    ((e.diffN x k).dualEval v x).der = (e.diffN x (k + 1)).evalIn v :=
  dualEval_der_eq_diff_evalIn v x (diffN_preserves_isPoly x k hp)

theorem diffN_add (x : String) (a b : AExpr) :
    ∀ k : Nat, (AExpr.add a b).diffN x k = .add (a.diffN x k) (b.diffN x k)
  | 0 => rfl
  | k + 1 => by simp only [AExpr.diffN, diffN_add x a b k, AExpr.diff]

theorem diffN_add_evalIn (v : Valuation K) (x : String) (k : Nat) (a b : AExpr) :
    ((AExpr.add a b).diffN x k).evalIn v =
      (a.diffN x k).evalIn v + (b.diffN x k).evalIn v := by
  rw [diffN_add]; rfl

/-! ### Specialisation to exact rational arithmetic

  The same statements for `AExpr.eval`. An integer environment `String → Int` may be passed where
  a `Valuation Rat` is expected. -/

section Rational

variable (v : Valuation Rat) (x : String)

theorem dualEval_val_eq_eval (e : AExpr) : (e.dualEval v x).val = e.eval v :=
  dualEval_val_eq_evalIn v x e

theorem dualEval_der_eq_diff_eval {e : AExpr} (h : e.IsPoly) :
    (e.dualEval v x).der = (e.diff x).eval v :=
  dualEval_der_eq_diff_evalIn v x h

theorem dualEval_eq_eval_and_diff {e : AExpr} (h : e.IsPoly) :
    e.dualEval v x = ⟨e.eval v, (e.diff x).eval v⟩ :=
  dualEval_eq_evalIn_and_diff v x h.isElem

theorem dualEval_der_diffN_eq (k : Nat) {e : AExpr} (h : e.IsPoly) :
    ((e.diffN x k).dualEval v x).der = (e.diffN x (k + 1)).eval v :=
  dualEval_der_diffN_eq_evalIn v x k h

theorem diff_const_eval (c : Int) : ((AExpr.int c).diff x).eval v = 0 :=
  diff_const_evalIn v x c

theorem diff_var_self_eval : ((AExpr.var x).diff x).eval v = 1 :=
  diff_var_self_evalIn v x

theorem diff_var_other_eval (y : String) (hne : y ≠ x) : ((AExpr.var y).diff x).eval v = 0 :=
  diff_var_other_evalIn v x y hne

theorem diff_neg_eval (a : AExpr) : ((AExpr.neg a).diff x).eval v = -((a.diff x).eval v) := rfl

theorem diff_add_eval (a b : AExpr) :
    ((AExpr.add a b).diff x).eval v = (a.diff x).eval v + (b.diff x).eval v := rfl

theorem diff_sub_eval (a b : AExpr) :
    ((AExpr.sub a b).diff x).eval v = (a.diff x).eval v - (b.diff x).eval v := rfl

theorem diff_mul_eval (a b : AExpr) :
    ((AExpr.mul a b).diff x).eval v =
      (a.diff x).eval v * b.eval v + a.eval v * (b.diff x).eval v := rfl

theorem diff_scale_eval (c : Int) (a : AExpr) :
    ((AExpr.mul (.int c) a).diff x).eval v = (c : Rat) * (a.diff x).eval v :=
  diff_scale_evalIn v x c a

theorem diff_linear_comb_eval (c1 c2 : Int) (a b : AExpr) :
    ((AExpr.add (.mul (.int c1) a) (.mul (.int c2) b)).diff x).eval v =
      (c1 : Rat) * (a.diff x).eval v + (c2 : Rat) * (b.diff x).eval v :=
  diff_linear_comb_evalIn v x c1 c2 a b

theorem diffN_add_eval (k : Nat) (a b : AExpr) :
    ((AExpr.add a b).diffN x k).eval v = (a.diffN x k).eval v + (b.diffN x k).eval v :=
  diffN_add_evalIn v x k a b

end Rational

end Axioma
