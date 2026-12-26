import Axioma.RewriteRules

/-!
  Axioma.CertChecker — Translation-validation certificate checker.

  Replays the rewrite path emitted by the Rust e-graph. `verifyChain_sound` states that an
  accepted chain relates two expressions with the same denotation in every field of
  characteristic zero, for all variable values and all interpretations of the uninterpreted
  heads. The checker therefore needs no knowledge of `sin`, `div` or `sqrt`, and an accepted
  certificate remains meaningful for their real-valued interpretations.

  The statement concerns exact arithmetic. It does not say that two `f64` evaluations agree.
-/

namespace Axioma

open Lean.Grind

/-- Direction of a step: `true` = forward (`lhs -> rhs`), `false` = backward (`rhs -> lhs`). -/
structure CertStep where
  rule   : RuleId
  fwd    : Bool
  path   : List Bool -- false = Left/Unary child ('L'), true = Right child ('R')
  before : AExpr
  after  : AExpr
  deriving Repr

/-- Check a single rule rewrite lifted to an arbitrary subterm path. -/
def checkStepAtPath (r : RuleId) (fwd : Bool) : List Bool → AExpr → AExpr → Bool
  | [], before, after =>
      if fwd then checkRootRule r before after else checkRootRule r after before
  | false :: rest, .neg a1, .neg a2 => checkStepAtPath r fwd rest a1 a2
  | false :: rest, .sq a1, .sq a2 => checkStepAtPath r fwd rest a1 a2
  | false :: rest, .add l1 r1, .add l2 r2 => decide (r1 = r2) && checkStepAtPath r fwd rest l1 l2
  | true  :: rest, .add l1 r1, .add l2 r2 => decide (l1 = l2) && checkStepAtPath r fwd rest r1 r2
  | false :: rest, .sub l1 r1, .sub l2 r2 => decide (r1 = r2) && checkStepAtPath r fwd rest l1 l2
  | true  :: rest, .sub l1 r1, .sub l2 r2 => decide (l1 = l2) && checkStepAtPath r fwd rest r1 r2
  | false :: rest, .mul l1 r1, .mul l2 r2 => decide (r1 = r2) && checkStepAtPath r fwd rest l1 l2
  | true  :: rest, .mul l1 r1, .mul l2 r2 => decide (l1 = l2) && checkStepAtPath r fwd rest r1 r2
  | false :: rest, .pow a1 n1, .pow a2 n2 => decide (n1 = n2) && checkStepAtPath r fwd rest a1 a2
  | false :: rest, .un f1 a1, .un f2 a2 => decide (f1 = f2) && checkStepAtPath r fwd rest a1 a2
  | false :: rest, .bin f1 l1 r1, .bin f2 l2 r2 =>
      decide (f1 = f2 ∧ r1 = r2) && checkStepAtPath r fwd rest l1 l2
  | true  :: rest, .bin f1 l1 r1, .bin f2 l2 r2 =>
      decide (f1 = f2 ∧ l1 = l2) && checkStepAtPath r fwd rest r1 r2
  | _, _, _ => false

theorem checkStepAtPath_sound {K : Type u} [Field K] [IsCharP K 0]
    (r : RuleId) (fwd : Bool) (path : List Bool) (before after : AExpr)
    (h : checkStepAtPath r fwd path before after = true) (v : Valuation K) :
    before.evalIn v = after.evalIn v := by
  induction path generalizing before after with
  | nil =>
      simp only [checkStepAtPath] at h
      cases fwd
      · simp only [Bool.false_eq_true, ↓reduceIte] at h
        exact (checkRootRule_sound r after before h v).symm
      · simp only [↓reduceIte] at h
        exact checkRootRule_sound r before after h v
  | cons dir rest ih =>
      cases dir <;> cases before <;> cases after <;>
        simp only [checkStepAtPath, Bool.false_eq_true, Bool.and_eq_true, decide_eq_true_eq] at h
      case false.neg.neg | false.sq.sq => simp only [AExpr.evalIn, ih _ _ h]
      case false.bin.bin | true.bin.bin =>
        obtain ⟨⟨rfl, rfl⟩, hs⟩ := h
        simp only [AExpr.evalIn, ih _ _ hs]
      all_goals
        obtain ⟨rfl, hs⟩ := h
        simp only [AExpr.evalIn, ih _ _ hs]

/-- Validate an entire rewrite chain from `cur` to `target`. -/
def verifyChain (cur target : AExpr) : List CertStep → Bool
  | [] => decide (cur = target)
  | s :: rest =>
      decide (cur = s.before)
      && checkStepAtPath s.rule s.fwd s.path s.before s.after
      && verifyChain s.after target rest

/-- **Translation validation.** If `verifyChain orig opt steps = true` then `orig` and `opt`
    have the same denotation in every field of characteristic zero under every valuation. -/
theorem verifyChain_sound {K : Type u} [Field K] [IsCharP K 0]
    (orig opt : AExpr) (steps : List CertStep)
    (h : verifyChain orig opt steps = true) (v : Valuation K) :
    orig.evalIn v = opt.evalIn v := by
  induction steps generalizing orig with
  | nil =>
      simp only [verifyChain, decide_eq_true_eq] at h
      rw [h]
  | cons s rest ih =>
      simp only [verifyChain, Bool.and_eq_true, decide_eq_true_eq] at h
      obtain ⟨⟨rfl, hstep⟩, hrest⟩ := h
      exact (checkStepAtPath_sound s.rule s.fwd s.path s.before s.after hstep v).trans
        (ih s.after hrest)

/-- Specialisation of `verifyChain_sound` to exact rational arithmetic. -/
theorem verifyChain_sound_rat (orig opt : AExpr) (steps : List CertStep)
    (h : verifyChain orig opt steps = true) (v : Valuation Rat) :
    orig.eval v = opt.eval v :=
  verifyChain_sound orig opt steps h v

/-- Under a partial semantics, in which `div`, `ln` or `sqrt` may be undefined, an accepted chain
    guarantees equality wherever both ends are defined. Definedness itself is not preserved:
    `1/x - 1/x` may be rewritten to `0`, which is defined at `x = 0` while the original is not. -/
theorem verifyChain_sound_partial {K : Type u} [Field K] [IsCharP K 0]
    (orig opt : AExpr) (steps : List CertStep)
    (h : verifyChain orig opt steps = true) (v : PValuation K) {x y : K}
    (hx : orig.evalP v = some x) (hy : opt.evalP v = some y) : x = y := by
  rw [← AExpr.evalP_eq_evalIn v orig hx, ← AExpr.evalP_eq_evalIn v opt hy]
  exact verifyChain_sound orig opt steps h v.total

end Axioma
