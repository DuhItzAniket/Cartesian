import Axioma.Expr

/-!
  Axioma.RewriteRules — Machine-Checked Soundness Proofs for Every Algebraic Rewrite Rule
  Used by Rust `Abscissa`'s E-Graph (`engines/abscissa/src/egraph.rs`).
  ZERO `sorry`s. Every single rule is proven sound in Lean 4's kernel.
-/

namespace Axioma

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

def RuleId.ofName? : String → Option RuleId
  | "add_zero_r"   => some .addZeroR
  | "add_zero_l"   => some .addZeroL
  | "sub_zero_r"   => some .subZeroR
  | "sub_self"     => some .subSelf
  | "mul_one_r"    => some .mulOneR
  | "mul_one_l"    => some .mulOneL
  | "mul_zero_r"   => some .mulZeroR
  | "mul_zero_l"   => some .mulZeroL
  | "add_comm"     => some .addComm
  | "mul_comm"     => some .mulComm
  | "add_assoc"    => some .addAssoc
  | "mul_assoc"    => some .mulAssoc
  | "distrib_l"    => some .distribL
  | "distrib_r"    => some .distribR
  | "neg_neg"      => some .negNeg
  | "sub_def"      => some .subDef
  | "add_neg_self" => some .addNegSelf
  | "pow_one"      => some .powOne
  | "pow_two_sq"   => some .powTwoSq
  | "sq_def"       => some .sqDef
  | "add_same"     => some .addSame
  | "const_fold"   => some .constFold
  | "neg_add_dist" => some .negAddDist
  | "neg_sub_flip" => some .negSubFlip
  | "sq_neg"       => some .sqNeg
  | "mul_neg_l"    => some .mulNegL
  | "mul_neg_r"    => some .mulNegR
  | "diff_squares" => some .diffSquares
  | _              => none

/-- Computable root-level rule validator mirroring Abscissa's E-graph axioms. -/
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
      | .pow a (.int 1) => decide (a = rhs)
      | _ => false
  | .powTwoSq =>
      match lhs, rhs with
      | .pow a1 (.int 2), .sq a2 => decide (a1 = a2)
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
      match lhs, rhs with
      | .neg (.int a), .int c => decide (-a = c)
      | .sq (.int a), .int c => decide (a * a = c)
      | .add (.int a) (.int b), .int c => decide (a + b = c)
      | .sub (.int a) (.int b), .int c => decide (a - b = c)
      | .mul (.int a) (.int b), .int c => decide (a * b = c)
      | _, _ => false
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

/-- Core Soundness Theorem: any root rewrite accepted by `checkRootRule` preserves
    exact mathematical denotation under ALL variable environments. -/
theorem checkRootRule_sound (r : RuleId) (lhs rhs : AExpr)
    (h : checkRootRule r lhs rhs = true) (env : String → Int) :
    lhs.eval env = rhs.eval env := by
  cases r with
  | addZeroR =>
      dsimp only [checkRootRule] at h
      split at h <;> simp_all [AExpr.eval]
  | addZeroL =>
      dsimp only [checkRootRule] at h
      split at h <;> simp_all [AExpr.eval]
  | subZeroR =>
      dsimp only [checkRootRule] at h
      split at h <;> simp_all [AExpr.eval]
  | subSelf =>
      dsimp only [checkRootRule] at h
      split at h <;> simp_all [AExpr.eval]
  | mulOneR =>
      dsimp only [checkRootRule] at h
      split at h <;> simp_all [AExpr.eval]
  | mulOneL =>
      dsimp only [checkRootRule] at h
      split at h <;> simp_all [AExpr.eval]
  | mulZeroR =>
      dsimp only [checkRootRule] at h
      split at h <;> simp_all [AExpr.eval]
  | mulZeroL =>
      dsimp only [checkRootRule] at h
      split at h <;> simp_all [AExpr.eval]
  | addComm =>
      dsimp only [checkRootRule] at h
      split at h
      · simp at h; rcases h with ⟨rfl, rfl⟩; simp [AExpr.eval, Int.add_comm]
      · simp at h
  | mulComm =>
      dsimp only [checkRootRule] at h
      split at h
      · simp at h; rcases h with ⟨rfl, rfl⟩; simp [AExpr.eval, Int.mul_comm]
      · simp at h
  | addAssoc =>
      dsimp only [checkRootRule] at h
      split at h
      · simp at h; rcases h with ⟨rfl, rfl, rfl⟩; simp [AExpr.eval, Int.add_assoc]
      · simp at h
  | mulAssoc =>
      dsimp only [checkRootRule] at h
      split at h
      · simp at h; rcases h with ⟨rfl, rfl, rfl⟩; simp [AExpr.eval, Int.mul_assoc]
      · simp at h
  | distribL =>
      dsimp only [checkRootRule] at h
      split at h
      · simp at h; rcases h with ⟨rfl, rfl, rfl, rfl⟩; simp [AExpr.eval, Int.mul_add]
      · simp at h
  | distribR =>
      dsimp only [checkRootRule] at h
      split at h
      · simp at h; rcases h with ⟨rfl, rfl, rfl, rfl⟩; simp [AExpr.eval, Int.add_mul]
      · simp at h
  | negNeg =>
      dsimp only [checkRootRule] at h
      split at h <;> simp_all [AExpr.eval]
  | subDef =>
      dsimp only [checkRootRule] at h
      split at h
      · simp at h; rcases h with ⟨rfl, rfl⟩; simp [AExpr.eval, Int.sub_eq_add_neg]
      · simp at h
  | addNegSelf =>
      dsimp only [checkRootRule] at h
      split at h
      · simp at h; subst h; simp [AExpr.eval]; omega
      · simp at h
  | powOne =>
      dsimp only [checkRootRule] at h
      split at h
      · simp at h; subst h; simp [AExpr.eval, Int.pow_one]
      · simp at h
  | powTwoSq =>
      dsimp only [checkRootRule] at h
      split at h
      · simp at h; subst h; simp [AExpr.eval, Int.pow_succ]
      · simp at h
  | sqDef =>
      dsimp only [checkRootRule] at h
      split at h
      · simp at h; rcases h with ⟨rfl, rfl⟩; simp [AExpr.eval]
      · simp at h
  | addSame =>
      dsimp only [checkRootRule] at h
      split at h
      · simp at h; rcases h with ⟨rfl, rfl⟩; simp [AExpr.eval]; omega
      · simp at h
  | constFold =>
      dsimp only [checkRootRule] at h
      split at h <;> simp_all [AExpr.eval]
  | negAddDist =>
      dsimp only [checkRootRule] at h
      split at h
      · simp at h; rcases h with ⟨rfl, rfl⟩; simp only [AExpr.eval]; grind
      · simp at h
  | negSubFlip =>
      dsimp only [checkRootRule] at h
      split at h
      · simp at h; rcases h with ⟨rfl, rfl⟩; simp only [AExpr.eval]; grind
      · simp at h
  | sqNeg =>
      dsimp only [checkRootRule] at h
      split at h
      · simp at h; subst h; simp only [AExpr.eval]; grind
      · simp at h
  | mulNegL =>
      dsimp only [checkRootRule] at h
      split at h
      · simp at h; rcases h with ⟨rfl, rfl⟩; simp only [AExpr.eval]; grind
      · simp at h
  | mulNegR =>
      dsimp only [checkRootRule] at h
      split at h
      · simp at h; rcases h with ⟨rfl, rfl⟩; simp only [AExpr.eval]; grind
      · simp at h
  | diffSquares =>
      dsimp only [checkRootRule] at h
      split at h
      · simp at h; rcases h with ⟨rfl, rfl, rfl, rfl⟩; simp only [AExpr.eval]; grind
      · simp at h

end Axioma
