import Axioma.RewriteRules

/-!
  Axioma.CertChecker — Trusted Translation-Validation Certificate Checker.
  Replays concrete rewrite paths emitted by Rust `Abscissa` and proves full end-to-end
  denotational equality `orig.eval env = opt.eval env` by reflection!
-/

namespace Axioma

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
  | false :: rest, .pow l1 r1, .pow l2 r2 => decide (r1 = r2) && checkStepAtPath r fwd rest l1 l2
  | true  :: rest, .pow l1 r1, .pow l2 r2 => decide (l1 = l2) && checkStepAtPath r fwd rest r1 r2
  | _, _, _ => false

theorem checkStepAtPath_sound (r : RuleId) (fwd : Bool) (path : List Bool) (before after : AExpr)
    (h : checkStepAtPath r fwd path before after = true) (env : String → Int) :
    before.eval env = after.eval env := by
  induction path generalizing before after with
  | nil =>
      simp only [checkStepAtPath] at h
      cases fwd
      · simp at h
        exact (checkRootRule_sound r after before h env).symm
      · simp at h
        exact checkRootRule_sound r before after h env
  | cons dir rest ih =>
      cases dir
      · cases before <;> cases after <;> dsimp only [checkStepAtPath] at h
        all_goals try (exact absurd h (by decide))
        · have heq := ih _ _ h; simp [AExpr.eval, heq]
        · have heq := ih _ _ h; simp [AExpr.eval, heq]
        · simp at h; rcases h with ⟨rfl, hs⟩; have heq := ih _ _ hs; simp [AExpr.eval, heq]
        · simp at h; rcases h with ⟨rfl, hs⟩; have heq := ih _ _ hs; simp [AExpr.eval, heq]
        · simp at h; rcases h with ⟨rfl, hs⟩; have heq := ih _ _ hs; simp [AExpr.eval, heq]
        · simp at h; rcases h with ⟨rfl, hs⟩; have heq := ih _ _ hs; simp [AExpr.eval, heq]
      · cases before <;> cases after <;> dsimp only [checkStepAtPath] at h
        all_goals try (exact absurd h (by decide))
        · simp at h; rcases h with ⟨rfl, hs⟩; have heq := ih _ _ hs; simp [AExpr.eval, heq]
        · simp at h; rcases h with ⟨rfl, hs⟩; have heq := ih _ _ hs; simp [AExpr.eval, heq]
        · simp at h; rcases h with ⟨rfl, hs⟩; have heq := ih _ _ hs; simp [AExpr.eval, heq]
        · simp at h; rcases h with ⟨rfl, hs⟩; have heq := ih _ _ hs; simp [AExpr.eval, heq]

/-- Validate an entire rewrite chain from `cur` to `target`. -/
def verifyChain (cur target : AExpr) : List CertStep → Bool
  | [] => decide (cur = target)
  | s :: rest =>
      decide (cur = s.before)
      && checkStepAtPath s.rule s.fwd s.path s.before s.after
      && verifyChain s.after target rest

/-- End-to-End Translation Validation Theorem (ZERO `sorry`):
    If `verifyChain orig opt steps = true`, then `orig` and `opt` are mathematically identical. -/
theorem verifyChain_sound (orig opt : AExpr) (steps : List CertStep)
    (h : verifyChain orig opt steps = true) (env : String → Int) :
    orig.eval env = opt.eval env := by
  induction steps generalizing orig with
  | nil =>
      simp [verifyChain] at h
      subst h
      rfl
  | cons s rest ih =>
      simp [verifyChain] at h
      rcases h with ⟨⟨rfl, hstep⟩, hrest⟩
      have h1 := checkStepAtPath_sound s.rule s.fwd s.path s.before s.after hstep env
      have h2 := ih s.after hrest
      exact Eq.trans h1 h2

end Axioma
