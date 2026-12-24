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

/-!
  ### Algebraic Linearity & Higher-Order Differentiation Theorems
  Proves standard differential calculus laws (linearity, scalar homogeneity, Leibniz product rule)
  and extends forward-mode AD / symbolic differentiation equivalence to arbitrary `k`-th order
  iterated derivatives `AExpr.diffN`.
-/

theorem diff_const_eval (env : String → Int) (x : String) (c : Int) :
    ((AExpr.int c).diff x).eval env = 0 := rfl

theorem diff_var_self_eval (env : String → Int) (x : String) :
    ((AExpr.var x).diff x).eval env = 1 := by
  simp [AExpr.diff, AExpr.eval]

theorem diff_var_other_eval (env : String → Int) (x y : String) (hne : y ≠ x) :
    ((AExpr.var y).diff x).eval env = 0 := by
  simp [AExpr.diff, AExpr.eval, hne]

theorem diff_neg_eval (env : String → Int) (x : String) (a : AExpr) :
    ((AExpr.neg a).diff x).eval env = -((a.diff x).eval env) := rfl

theorem diff_add_eval (env : String → Int) (x : String) (a b : AExpr) :
    ((AExpr.add a b).diff x).eval env = (a.diff x).eval env + (b.diff x).eval env := rfl

theorem diff_sub_eval (env : String → Int) (x : String) (a b : AExpr) :
    ((AExpr.sub a b).diff x).eval env = (a.diff x).eval env - (b.diff x).eval env := rfl

theorem diff_scale_eval (env : String → Int) (x : String) (c : Int) (a : AExpr) :
    ((AExpr.mul (.int c) a).diff x).eval env = c * (a.diff x).eval env := by
  simp only [AExpr.diff, AExpr.eval]
  grind

theorem diff_mul_eval (env : String → Int) (x : String) (a b : AExpr) :
    ((AExpr.mul a b).diff x).eval env =
      (a.diff x).eval env * b.eval env + a.eval env * (b.diff x).eval env := rfl

theorem diff_linear_comb_eval (env : String → Int) (x : String) (c1 c2 : Int) (a b : AExpr) :
    ((AExpr.add (.mul (.int c1) a) (.mul (.int c2) b)).diff x).eval env =
      c1 * (a.diff x).eval env + c2 * (b.diff x).eval env := by
  simp only [AExpr.diff, AExpr.eval]
  grind

/-- Iterated `k`-th order symbolic derivative `∂^k e / ∂x^k`. -/
def AExpr.diffN (x : String) : Nat → AExpr → AExpr
  | 0, e => e
  | k + 1, e => (e.diffN x k).diff x

theorem diffN_zero (x : String) (e : AExpr) : e.diffN x 0 = e := rfl

theorem diffN_succ (x : String) (k : Nat) (e : AExpr) :
    e.diffN x (k + 1) = (e.diffN x k).diff x := rfl

/-- Iterated symbolic differentiation preserves `AExpr.IsPoly` for every order `k`. -/
theorem diffN_preserves_isPoly (x : String) :
    ∀ (k : Nat) {e : AExpr}, e.IsPoly → (e.diffN x k).IsPoly
  | 0, _, hp => hp
  | k + 1, _, hp => diff_preserves_isPoly x (diffN_preserves_isPoly x k hp)

/-- Higher-Order AD ≡ Symbolic Equivalence:
    Forward-mode dual evaluation of the `k`-th symbolic derivative equals the `(k+1)`-th
    symbolic derivative for every `k : Nat` and polynomial expression `e`. -/
theorem dualEval_der_diffN_eq (env : String → Int) (x : String) (k : Nat)
    {e : AExpr} (hp : e.IsPoly) :
    ((e.diffN x k).dualEval env x).der = (e.diffN x (k + 1)).eval env :=
  dualEval_der_eq_diff_eval env x (diffN_preserves_isPoly x k hp)

/-- `k`-th order symbolic differentiation is additive for every `k : Nat`. -/
theorem diffN_add_eval (env : String → Int) (x : String) :
    ∀ (k : Nat) (a b : AExpr),
      ((AExpr.add a b).diffN x k).eval env = (a.diffN x k).eval env + (b.diffN x k).eval env := by
  intro k a b
  induction k with
  | zero =>
      rfl
  | succ m ih =>
      have hStep : ∀ (p q : AExpr), (AExpr.add p q).diff x = AExpr.add (p.diff x) (q.diff x) :=
        fun _ _ => rfl
      have hDist : ∀ (n : Nat) (p q : AExpr),
          (AExpr.add p q).diffN x n = AExpr.add (p.diffN x n) (q.diffN x n) := by
        intro n
        induction n with
        | zero => intro _ _; rfl
        | succ r ihr =>
            intro p q
            simp only [AExpr.diffN, ihr p q, hStep]
      rw [hDist (m + 1) a b]
      rfl

end Axioma

