import Axioma.Expr

/-!
  Axioma.Calculus — Formally Verified Equivalence of Forward-Mode Dual-Number AD
  and Symbolic Differentiation for Axis 5 (`Axioma`).

  Proves in Lean 4's kernel that Cartesian's forward-mode dual-number evaluator
  (`Abscissa::Tape::eval_dual` / `Applicate::eval_dual`) computes the exact same
  primal value as `AExpr.eval` and the exact same derivative as `AExpr.diff`
  across all ring and integer-power polynomial expressions.
-/

namespace Axioma

/-- Exact integer dual number `val + der · ε` with `ε² = 0`
    (models `cartesian::applicate::Dual` and `abscissa::Dual`). -/
structure DualInt where
  val : Int
  der : Int
  deriving DecidableEq, Repr

def DualInt.const (n : Int) : DualInt := ⟨n, 0⟩
def DualInt.neg (a : DualInt) : DualInt := ⟨-a.val, -a.der⟩
def DualInt.add (a b : DualInt) : DualInt := ⟨a.val + b.val, a.der + b.der⟩
def DualInt.sub (a b : DualInt) : DualInt := ⟨a.val - b.val, a.der - b.der⟩
def DualInt.mul (a b : DualInt) : DualInt := ⟨a.val * b.val, a.der * b.val + a.val * b.der⟩
def DualInt.sq (a : DualInt) : DualInt := ⟨a.val * a.val, 2 * a.val * a.der⟩

/-- Algebraic ring laws for dual numbers `ℤ[ε]/(ε²)`. -/
theorem DualInt.add_comm (a b : DualInt) : DualInt.add a b = DualInt.add b a := by
  cases a; cases b; simp only [DualInt.add]; grind

theorem DualInt.mul_comm (a b : DualInt) : DualInt.mul a b = DualInt.mul b a := by
  cases a; cases b; simp only [DualInt.mul]; grind

theorem DualInt.mul_assoc (a b c : DualInt) :
    DualInt.mul (DualInt.mul a b) c = DualInt.mul a (DualInt.mul b c) := by
  cases a; cases b; cases c; simp only [DualInt.mul]; grind

theorem DualInt.sq_eq_mul_self (a : DualInt) :
    DualInt.sq a = DualInt.mul a a := by
  cases a; simp only [DualInt.sq, DualInt.mul]; grind

/-- Forward-mode dual-number evaluation of `AExpr` with respect to differentiation variable `x`. -/
def AExpr.dualEval (env : String → Int) (x : String) : AExpr → DualInt
  | .int n   => DualInt.const n
  | .var s   => ⟨env s, if s = x then 1 else 0⟩
  | .neg a   => DualInt.neg (a.dualEval env x)
  | .sq a    => DualInt.sq (a.dualEval env x)
  | .add a b => DualInt.add (a.dualEval env x) (b.dualEval env x)
  | .sub a b => DualInt.sub (a.dualEval env x) (b.dualEval env x)
  | .mul a b => DualInt.mul (a.dualEval env x) (b.dualEval env x)
  | .pow a b =>
      let da := a.dualEval env x
      let db := b.dualEval env x
      let v := if db.val ≥ 0 then da.val ^ db.val.toNat else 0
      let d := if db.val > 0 then db.val * (da.val ^ (db.val - 1).toNat) * da.der else 0
      ⟨v, d⟩

/-- Symbolic differentiation `∂e / ∂x` (mirrors `Abscissa::differentiate`). -/
def AExpr.diff (x : String) : AExpr → AExpr
  | .int _   => .int 0
  | .var s   => if s = x then .int 1 else .int 0
  | .neg a   => .neg (a.diff x)
  | .sq a    => .mul (.mul (.int 2) a) (a.diff x)
  | .add a b => .add (a.diff x) (b.diff x)
  | .sub a b => .sub (a.diff x) (b.diff x)
  | .mul a b => .add (.mul (a.diff x) b) (.mul a (b.diff x))
  | .pow a b =>
      match b with
      | .int n =>
          if n > 0 then
            .mul (.mul (.int n) (.pow a (.int (n - 1)))) (a.diff x)
          else
            .int 0
      | _ => .int 0

/-- Polynomial/ring sub-language predicate: closed under `int`, `var`, `neg`, `sq`,
    `add`, `sub`, `mul`, and constant-integer exponents `pow a (int n)`. -/
inductive AExpr.IsPoly : AExpr → Prop where
  | int (n : Int) : AExpr.IsPoly (.int n)
  | var (s : String) : AExpr.IsPoly (.var s)
  | neg {a : AExpr} : AExpr.IsPoly a → AExpr.IsPoly (.neg a)
  | sq {a : AExpr} : AExpr.IsPoly a → AExpr.IsPoly (.sq a)
  | add {a b : AExpr} : AExpr.IsPoly a → AExpr.IsPoly b → AExpr.IsPoly (.add a b)
  | sub {a b : AExpr} : AExpr.IsPoly a → AExpr.IsPoly b → AExpr.IsPoly (.sub a b)
  | mul {a b : AExpr} : AExpr.IsPoly a → AExpr.IsPoly b → AExpr.IsPoly (.mul a b)
  | pow_int {a : AExpr} (n : Int) : AExpr.IsPoly a → AExpr.IsPoly (.pow a (.int n))

/-- Primal Value Soundness Theorem (unconditional over all `AExpr`):
    The primal component of forward-mode dual evaluation equals `AExpr.eval` identically. -/
theorem dualEval_val_eq_eval (env : String → Int) (x : String) :
    ∀ (e : AExpr), (e.dualEval env x).val = e.eval env
  | .int _ => rfl
  | .var _ => rfl
  | .neg a => by
      simp only [AExpr.dualEval, DualInt.neg, AExpr.eval]
      rw [dualEval_val_eq_eval env x a]
  | .sq a => by
      simp only [AExpr.dualEval, DualInt.sq, AExpr.eval]
      rw [dualEval_val_eq_eval env x a]
  | .add a b => by
      simp only [AExpr.dualEval, DualInt.add, AExpr.eval]
      rw [dualEval_val_eq_eval env x a, dualEval_val_eq_eval env x b]
  | .sub a b => by
      simp only [AExpr.dualEval, DualInt.sub, AExpr.eval]
      rw [dualEval_val_eq_eval env x a, dualEval_val_eq_eval env x b]
  | .mul a b => by
      simp only [AExpr.dualEval, DualInt.mul, AExpr.eval]
      rw [dualEval_val_eq_eval env x a, dualEval_val_eq_eval env x b]
  | .pow a b => by
      simp only [AExpr.dualEval, AExpr.eval]
      rw [dualEval_val_eq_eval env x a, dualEval_val_eq_eval env x b]

/-- Fundamental Equivalence of Forward-Mode AD and Symbolic Differentiation:
    For every polynomial/ring expression `e`, the tangent component of forward-mode dual
    evaluation `(e.dualEval env x).der` is mathematically identical to evaluating the
    symbolically differentiated AST `(e.diff x).eval env`. -/
theorem dualEval_der_eq_diff_eval (env : String → Int) (x : String) :
    ∀ {e : AExpr}, e.IsPoly → (e.dualEval env x).der = (e.diff x).eval env
  | _, .int _ => rfl
  | _, .var s => by
      simp only [AExpr.dualEval, AExpr.diff]
      by_cases h : s = x <;> simp [h, AExpr.eval]
  | _, .neg ha => by
      simp only [AExpr.dualEval, DualInt.neg, AExpr.diff, AExpr.eval]
      rw [dualEval_der_eq_diff_eval env x ha]
  | _, .sq ha => by
      simp only [AExpr.dualEval, DualInt.sq, AExpr.diff, AExpr.eval]
      rw [dualEval_val_eq_eval env x _, dualEval_der_eq_diff_eval env x ha]
  | _, .add ha hb => by
      simp only [AExpr.dualEval, DualInt.add, AExpr.diff, AExpr.eval]
      rw [dualEval_der_eq_diff_eval env x ha, dualEval_der_eq_diff_eval env x hb]
  | _, .sub ha hb => by
      simp only [AExpr.dualEval, DualInt.sub, AExpr.diff, AExpr.eval]
      rw [dualEval_der_eq_diff_eval env x ha, dualEval_der_eq_diff_eval env x hb]
  | _, .mul ha hb => by
      simp only [AExpr.dualEval, DualInt.mul, AExpr.diff, AExpr.eval]
      rw [dualEval_val_eq_eval env x _, dualEval_val_eq_eval env x _,
          dualEval_der_eq_diff_eval env x ha, dualEval_der_eq_diff_eval env x hb]
  | _, .pow_int n ha => by
      simp only [AExpr.dualEval, DualInt.const, AExpr.diff]
      by_cases hpos : n > 0
      · have hge : n - 1 ≥ 0 := by omega
        simp only [hpos, ↓reduceIte, AExpr.eval, hge]
        rw [dualEval_val_eq_eval env x _, dualEval_der_eq_diff_eval env x ha]
      · simp only [hpos, ↓reduceIte, AExpr.eval]

/-- Symbolic differentiation preserves the polynomial sub-language (enabling higher-order AD). -/
theorem diff_preserves_isPoly (x : String) :
    ∀ {e : AExpr}, e.IsPoly → (e.diff x).IsPoly
  | _, .int _ => .int 0
  | _, .var s => by
      simp only [AExpr.diff]
      by_cases h : s = x <;> simp [h]
      · exact .int 1
      · exact .int 0
  | _, .neg ha => .neg (diff_preserves_isPoly x ha)
  | _, .sq ha => .mul (.mul (.int 2) ha) (diff_preserves_isPoly x ha)
  | _, .add ha hb => .add (diff_preserves_isPoly x ha) (diff_preserves_isPoly x hb)
  | _, .sub ha hb => .sub (diff_preserves_isPoly x ha) (diff_preserves_isPoly x hb)
  | _, .mul ha hb =>
      .add (.mul (diff_preserves_isPoly x ha) hb) (.mul ha (diff_preserves_isPoly x hb))
  | _, .pow_int n ha => by
      simp only [AExpr.diff]
      by_cases hpos : n > 0
      · simp only [hpos, ↓reduceIte]
        exact .mul (.mul (.int n) (.pow_int (n - 1) ha)) (diff_preserves_isPoly x ha)
      · simp only [hpos, ↓reduceIte]
        exact .int 0

/-- Full Pair Equivalence: `e.dualEval env x = ⟨e.eval env, (e.diff x).eval env⟩`. -/
theorem dualEval_eq_eval_and_diff (env : String → Int) (x : String) {e : AExpr} (hp : e.IsPoly) :
    e.dualEval env x = ⟨e.eval env, (e.diff x).eval env⟩ := by
  have hv := dualEval_val_eq_eval env x e
  have hd := dualEval_der_eq_diff_eval env x hp
  cases h : e.dualEval env x with
  | mk v d =>
      rw [h] at hv hd
      simp only at hv hd
      rw [hv, hd]

end Axioma
