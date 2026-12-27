import Axioma.Expr

/-!
  Axioma.RewriteRules — Soundness of the 28 algebraic rewrite rules.

  The rules are those used by the e-graph in `engines/abscissa/src/egraph.rs`, plus further ring
  identities. Every rule is proven sound over every field of characteristic zero and every
  interpretation of the uninterpreted heads. No rule simplifies such a head.
-/

namespace Axioma

open Lean.Grind

attribute [local instance] Semiring.natCast Ring.intCast

inductive RuleId where
  | addZeroR
  | addZeroL
  | subZeroR
  | subSelf
  | mulOneR
  | mulOneL
  | mulZeroR
  | mulZeroL
  | addComm
  | mulComm
  | addAssoc
  | mulAssoc
  | distribL
  | distribR
  | negNeg
  | subDef
  | addNegSelf
  | powOne
  | powTwoSq
  | sqDef
  | addSame
  | constFold
  | negAddDist
  | negSubFlip
  | sqNeg
  | mulNegL
  | mulNegR
  | diffSquares
  deriving DecidableEq, Repr

/-- Every rule, in declaration order. -/
def RuleId.all : List RuleId :=
  [.addZeroR, .addZeroL, .subZeroR, .subSelf, .mulOneR, .mulOneL, .mulZeroR,
   .mulZeroL, .addComm, .mulComm, .addAssoc, .mulAssoc, .distribL, .distribR,
   .negNeg, .subDef, .addNegSelf, .powOne, .powTwoSq, .sqDef, .addSame,
   .constFold, .negAddDist, .negSubFlip, .sqNeg, .mulNegL, .mulNegR, .diffSquares]

theorem RuleId.mem_all (r : RuleId) : r ∈ RuleId.all := by
  cases r <;> decide

/-- Name of a rule in the certificate format; must equal `RuleId::lean_name` in Rust. -/
def RuleId.name : RuleId → String
  | .addZeroR => "add_zero_r"
  | .addZeroL => "add_zero_l"
  | .subZeroR => "sub_zero_r"
  | .subSelf => "sub_self"
  | .mulOneR => "mul_one_r"
  | .mulOneL => "mul_one_l"
  | .mulZeroR => "mul_zero_r"
  | .mulZeroL => "mul_zero_l"
  | .addComm => "add_comm"
  | .mulComm => "mul_comm"
  | .addAssoc => "add_assoc"
  | .mulAssoc => "mul_assoc"
  | .distribL => "distrib_l"
  | .distribR => "distrib_r"
  | .negNeg => "neg_neg"
  | .subDef => "sub_def"
  | .addNegSelf => "add_neg_self"
  | .powOne => "pow_one"
  | .powTwoSq => "pow_two_sq"
  | .sqDef => "sq_def"
  | .addSame => "add_same"
  | .constFold => "const_fold"
  | .negAddDist => "neg_add_dist"
  | .negSubFlip => "neg_sub_flip"
  | .sqNeg => "sq_neg"
  | .mulNegL => "mul_neg_l"
  | .mulNegR => "mul_neg_r"
  | .diffSquares => "diff_squares"

def RuleId.ofName? (s : String) : Option RuleId :=
  RuleId.all.find? fun r => r.name == s

theorem RuleId.ofName?_name (r : RuleId) : RuleId.ofName? r.name = some r := by
  cases r <;> decide

/-- Computable root-level rule validator mirroring Abscissa's e-graph axioms.
    `const_fold` compares exact rational values, so it accepts a fold only when it is free of
    rounding error. -/
def checkRootRule (r : RuleId) (lhs rhs : AExpr) : Bool :=
  match r with
  | .addZeroR =>
      match lhs with
      | .add a (.int 0) => decide (a = rhs)
      | _ => false
  | .addZeroL =>
      match lhs with
      | .add (.int 0) a => decide (a = rhs)
      | _ => false
  | .subZeroR =>
      match lhs with
      | .sub a (.int 0) => decide (a = rhs)
      | _ => false
  | .subSelf =>
      match lhs, rhs with
      | .sub a b, .int 0 => decide (a = b)
      | _, _ => false
  | .mulOneR =>
      match lhs with
      | .mul a (.int 1) => decide (a = rhs)
      | _ => false
  | .mulOneL =>
      match lhs with
      | .mul (.int 1) a => decide (a = rhs)
      | _ => false
  | .mulZeroR =>
      match lhs, rhs with
      | .mul _ (.int 0), .int 0 => true
      | _, _ => false
  | .mulZeroL =>
      match lhs, rhs with
      | .mul (.int 0) _, .int 0 => true
      | _, _ => false
  | .addComm =>
      match lhs, rhs with
      | .add a1 b1, .add b2 a2 => decide (a1 = a2 ∧ b1 = b2)
      | _, _ => false
  | .mulComm =>
      match lhs, rhs with
      | .mul a1 b1, .mul b2 a2 => decide (a1 = a2 ∧ b1 = b2)
      | _, _ => false
  | .addAssoc =>
      match lhs, rhs with
      | .add (.add a1 b1) c1, .add a2 (.add b2 c2) => decide (a1 = a2 ∧ b1 = b2 ∧ c1 = c2)
      | _, _ => false
  | .mulAssoc =>
      match lhs, rhs with
      | .mul (.mul a1 b1) c1, .mul a2 (.mul b2 c2) => decide (a1 = a2 ∧ b1 = b2 ∧ c1 = c2)
      | _, _ => false
  | .distribL =>
      match lhs, rhs with
      | .mul a1 (.add b1 c1), .add (.mul a2 b2) (.mul a3 c2) =>
          decide (a1 = a2 ∧ a1 = a3 ∧ b1 = b2 ∧ c1 = c2)
      | _, _ => false
  | .distribR =>
      match lhs, rhs with
      | .mul (.add a1 b1) c1, .add (.mul a2 c2) (.mul b2 c3) =>
          decide (a1 = a2 ∧ b1 = b2 ∧ c1 = c2 ∧ c1 = c3)
      | _, _ => false
  | .negNeg =>
      match lhs with
      | .neg (.neg a) => decide (a = rhs)
      | _ => false
  | .subDef =>
      match lhs, rhs with
      | .sub a1 b1, .add a2 (.neg b2) => decide (a1 = a2 ∧ b1 = b2)
      | _, _ => false
  | .addNegSelf =>
      match lhs, rhs with
      | .add a1 (.neg a2), .int 0 => decide (a1 = a2)
      | _, _ => false
  | .powOne =>
      match lhs with
      | .pow a 1 => decide (a = rhs)
      | _ => false
  | .powTwoSq =>
      match lhs, rhs with
      | .pow a1 2, .sq a2 => decide (a1 = a2)
      | _, _ => false
  | .sqDef =>
      match lhs, rhs with
      | .sq a1, .mul a2 a3 => decide (a1 = a2 ∧ a1 = a3)
      | _, _ => false
  | .addSame =>
      match lhs, rhs with
      | .add a1 a2, .mul (.int 2) a3 => decide (a1 = a2 ∧ a1 = a3)
      | _, _ => false
  | .constFold =>
      match lhs with
      | .neg a =>
          match a.num?, rhs.num? with
          | some x, some z => decide (-x = z)
          | _, _ => false
      | .sq a =>
          match a.num?, rhs.num? with
          | some x, some z => decide (x * x = z)
          | _, _ => false
      | .add a b =>
          match a.num?, b.num?, rhs.num? with
          | some x, some y, some z => decide (x + y = z)
          | _, _, _ => false
      | .sub a b =>
          match a.num?, b.num?, rhs.num? with
          | some x, some y, some z => decide (x - y = z)
          | _, _, _ => false
      | .mul a b =>
          match a.num?, b.num?, rhs.num? with
          | some x, some y, some z => decide (x * y = z)
          | _, _, _ => false
      | _ => false
  | .negAddDist =>
      match lhs, rhs with
      | .neg (.add a1 b1), .add (.neg a2) (.neg b2) => decide (a1 = a2 ∧ b1 = b2)
      | _, _ => false
  | .negSubFlip =>
      match lhs, rhs with
      | .neg (.sub a1 b1), .sub b2 a2 => decide (a1 = a2 ∧ b1 = b2)
      | _, _ => false
  | .sqNeg =>
      match lhs, rhs with
      | .sq (.neg a1), .sq a2 => decide (a1 = a2)
      | _, _ => false
  | .mulNegL =>
      match lhs, rhs with
      | .mul (.neg a1) b1, .neg (.mul a2 b2) => decide (a1 = a2 ∧ b1 = b2)
      | _, _ => false
  | .mulNegR =>
      match lhs, rhs with
      | .mul a1 (.neg b1), .neg (.mul a2 b2) => decide (a1 = a2 ∧ b1 = b2)
      | _, _ => false
  | .diffSquares =>
      match lhs, rhs with
      | .sub (.sq a1) (.sq b1), .mul (.sub a2 b2) (.add a3 b3) =>
          decide (a1 = a2 ∧ a1 = a3 ∧ b1 = b2 ∧ b1 = b3)
      | _, _ => false

/-- Every root rewrite accepted by `checkRootRule` preserves the denotation in every field of
    characteristic zero, for all variable values and all interpretations of the heads. -/
theorem checkRootRule_sound {K : Type u} [Field K] [IsCharP K 0] (r : RuleId) (lhs rhs : AExpr)
    (h : checkRootRule r lhs rhs = true) (v : Valuation K) :
    lhs.evalIn v = rhs.evalIn v := by
  cases r
  case constFold =>
    dsimp only [checkRootRule] at h
    split at h
    · split at h
      · next hx hz =>
          simp only [decide_eq_true_eq] at h
          rw [AExpr.evalIn, AExpr.num?_sound v hx, AExpr.num?_sound v hz, ← h, ratTo_neg]
      · simp at h
    · split at h
      · next hx hz =>
          simp only [decide_eq_true_eq] at h
          rw [AExpr.evalIn, AExpr.num?_sound v hx, AExpr.num?_sound v hz, ← h, ratTo_mul]
      · simp at h
    · split at h
      · next hx hy hz =>
          simp only [decide_eq_true_eq] at h
          rw [AExpr.evalIn, AExpr.num?_sound v hx, AExpr.num?_sound v hy, AExpr.num?_sound v hz,
            ← h, ratTo_add]
      · simp at h
    · split at h
      · next hx hy hz =>
          simp only [decide_eq_true_eq] at h
          rw [AExpr.evalIn, AExpr.num?_sound v hx, AExpr.num?_sound v hy, AExpr.num?_sound v hz,
            ← h, ratTo_sub]
      · simp at h
    · split at h
      · next hx hy hz =>
          simp only [decide_eq_true_eq] at h
          rw [AExpr.evalIn, AExpr.num?_sound v hx, AExpr.num?_sound v hy, AExpr.num?_sound v hz,
            ← h, ratTo_mul]
      · simp at h
    · simp at h
  all_goals
    dsimp only [checkRootRule] at h
    split at h
    · simp only [decide_eq_true_eq] at h
      grind [AExpr.evalIn]
    · exact absurd h (by decide)

end Axioma
