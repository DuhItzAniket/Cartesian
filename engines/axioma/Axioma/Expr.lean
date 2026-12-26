import Axioma.RatHom

/-!
  Axioma.Expr — Expression syntax and denotational semantics.

  Mirrors `engines/abscissa/src/ast.rs`. Three kinds of node are distinguished:

  * constants: integers and exact rationals (every finite `f64` is a dyadic rational);
  * interpreted ring operations: `neg`, `sq`, `add`, `sub`, `mul`, and `pow` with a literal
    natural-number exponent;
  * uninterpreted heads: `sin`, `cos`, `exp`, `ln`, `sqrt`, `abs` (`UnFn`) and `div`, `min`,
    `max`, `rpow` (`BinFn`). The semantics takes their meaning from an arbitrary valuation.

  The denotation is defined over every field `K` of characteristic zero. `Rat` is one instance
  (`AExpr.eval`); the reals of any library that provides a `Lean.Grind.Field` instance are
  another. This matters because `sqrt`, `sin`, `exp` and `ln` do not map `Rat` to `Rat`: a
  semantics over `Rat` alone would not contain their intended interpretation.

  A power with a negative, fractional or non-literal exponent is not representable as `pow`; it
  must be written with the uninterpreted head `rpow`.
-/

namespace Axioma

open Lean.Grind

attribute [local instance] Semiring.natCast Ring.intCast

/-- Unary heads that no rewrite rule may simplify. -/
inductive UnFn where
  | sin | cos | exp | ln | sqrt | abs
  deriving DecidableEq, Repr

/-- Binary heads that no rewrite rule may simplify. -/
inductive BinFn where
  | div | min | max | rpow
  deriving DecidableEq, Repr

inductive AExpr where
  | int : Int → AExpr
  | rat : Rat → AExpr
  | var : String → AExpr
  | neg : AExpr → AExpr
  | sq  : AExpr → AExpr
  | add : AExpr → AExpr → AExpr
  | sub : AExpr → AExpr → AExpr
  | mul : AExpr → AExpr → AExpr
  | pow : AExpr → Nat → AExpr
  | un  : UnFn → AExpr → AExpr
  | bin : BinFn → AExpr → AExpr → AExpr
  deriving DecidableEq, Repr

/-- A valuation assigns a value to every variable and an arbitrary total function to every
    uninterpreted head. Theorems of this library quantify over all valuations. -/
structure Valuation (K : Type u) where
  var : String → K
  un  : UnFn → K → K
  bin : BinFn → K → K → K

/-- An integer environment is a rational valuation. The heads receive the constant-zero
    interpretation, which is irrelevant for expressions that contain none of them. -/
instance : Coe (String → Int) (Valuation Rat) where
  coe env := ⟨fun s => (env s : Rat), fun _ _ => 0, fun _ _ _ => 0⟩

/-- Denotation of an expression in a field `K` under a valuation. -/
def AExpr.evalIn {K : Type u} [Field K] (v : Valuation K) : AExpr → K
  | .int n     => (n : K)
  | .rat q     => ratTo q
  | .var s     => v.var s
  | .neg a     => -(a.evalIn v)
  | .sq a      => a.evalIn v * a.evalIn v
  | .add a b   => a.evalIn v + b.evalIn v
  | .sub a b   => a.evalIn v - b.evalIn v
  | .mul a b   => a.evalIn v * b.evalIn v
  | .pow a n   => a.evalIn v ^ n
  | .un f a    => v.un f (a.evalIn v)
  | .bin f a b => v.bin f (a.evalIn v) (b.evalIn v)

/-- Denotation over the exact rationals. -/
abbrev AExpr.eval (v : Valuation Rat) (e : AExpr) : Rat :=
  e.evalIn v

/-- The rational value of a constant node. -/
def AExpr.num? : AExpr → Option Rat
  | .int n => some (n : Rat)
  | .rat q => some q
  | _      => none

theorem AExpr.num?_sound {K : Type u} [Field K] (v : Valuation K) {e : AExpr} {q : Rat}
    (h : e.num? = some q) : e.evalIn v = ratTo q := by
  cases e <;> simp only [AExpr.num?, Option.some.injEq, reduceCtorEq] at h
  · subst h; exact (ratTo_intCast _).symm
  · subst h; rfl

/-! ### Partial semantics

  Machine arithmetic does not give `1/x`, `ln x` or `sqrt x` a value everywhere. A partial
  valuation makes this explicit: heads and variables may be undefined, and a compound expression
  is defined only when all its parts are.
-/

/-- A valuation whose variables and heads may be undefined. -/
structure PValuation (K : Type u) where
  var : String → Option K
  un  : UnFn → K → Option K
  bin : BinFn → K → K → Option K

/-- Strict partial denotation: undefined as soon as any subterm is undefined. -/
def AExpr.evalP {K : Type u} [Field K] (v : PValuation K) : AExpr → Option K
  | .int n     => some (n : K)
  | .rat q     => some (ratTo q)
  | .var s     => v.var s
  | .neg a     => (a.evalP v).map (fun x => -x)
  | .sq a      => (a.evalP v).map (fun x => x * x)
  | .add a b   => (a.evalP v).bind fun x => (b.evalP v).map fun y => x + y
  | .sub a b   => (a.evalP v).bind fun x => (b.evalP v).map fun y => x - y
  | .mul a b   => (a.evalP v).bind fun x => (b.evalP v).map fun y => x * y
  | .pow a n   => (a.evalP v).map (fun x => x ^ n)
  | .un f a    => (a.evalP v).bind (v.un f)
  | .bin f a b => (a.evalP v).bind fun x => (b.evalP v).bind fun y => v.bin f x y

/-- Total extension of a partial valuation (undefined values are sent to `0`). -/
def PValuation.total {K : Type u} [Field K] (v : PValuation K) : Valuation K :=
  ⟨fun s => (v.var s).getD 0, fun f x => (v.un f x).getD 0, fun f x y => (v.bin f x y).getD 0⟩

/-- Where the partial denotation is defined it agrees with the total one. -/
theorem AExpr.evalP_eq_evalIn {K : Type u} [Field K] (v : PValuation K) :
    ∀ (e : AExpr) {x : K}, e.evalP v = some x → e.evalIn v.total = x := by
  intro e
  induction e with
  | int n => intro x h; simpa [AExpr.evalP, AExpr.evalIn] using h
  | rat q => intro x h; simpa [AExpr.evalP, AExpr.evalIn] using h
  | var s =>
      intro x h
      simp only [AExpr.evalP] at h
      simp [AExpr.evalIn, PValuation.total, h]
  | neg a ih | sq a ih | pow a n ih =>
      intro x h
      simp only [AExpr.evalP, Option.map_eq_some_iff] at h
      obtain ⟨y, hy, rfl⟩ := h
      simp [AExpr.evalIn, ih hy]
  | add a b iha ihb | sub a b iha ihb | mul a b iha ihb =>
      intro x h
      simp only [AExpr.evalP, Option.bind_eq_some_iff, Option.map_eq_some_iff] at h
      obtain ⟨y, hy, z, hz, rfl⟩ := h
      simp [AExpr.evalIn, iha hy, ihb hz]
  | un f a ih =>
      intro x h
      simp only [AExpr.evalP, Option.bind_eq_some_iff] at h
      obtain ⟨y, hy, hx⟩ := h
      rw [AExpr.evalIn, ih hy]
      simp [PValuation.total, hx]
  | bin f a b iha ihb =>
      intro x h
      simp only [AExpr.evalP, Option.bind_eq_some_iff] at h
      obtain ⟨y, hy, z, hz, hx⟩ := h
      rw [AExpr.evalIn, iha hy, ihb hz]
      simp [PValuation.total, hx]

end Axioma
