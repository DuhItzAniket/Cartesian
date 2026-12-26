import Axioma.CertChecker
import Axioma.Rounding

/-!
  Axioma.IntervalEval — Enclosure of whole expressions, and its use with rewrite certificates.

  `AExpr.ieval` evaluates an expression over a box with outward rounding at every operation.
  `AExpr.ieval_sound` proves by induction that the result encloses the exact value at every point
  of the box. `certified_prune_sound` combines it with `verifyChain_sound`: if a verified
  certificate rewrites `orig` to `opt`, and the enclosure of `opt` excludes zero, then `orig`
  has no zero in the box. This is the argument behind pruning a tile on the simplified
  expression.

  The theorem is about this evaluator, not about the Rust tape. It transfers to an
  implementation only as far as that implementation performs the same operations.
-/

namespace Axioma

open Lean.Grind

set_option linter.unusedSectionVars false

attribute [local instance] Semiring.natCast Ring.intCast

variable {K : Type} [Field K] [LE K] [LT K] [Std.LawfulOrderLT K] [Std.IsLinearOrder K]
  [OrderedRing K]

/-- Interval extensions of the uninterpreted heads; `none` means that no enclosure is offered. -/
structure HeadBounds (K : Type) [LE K] where
  un  : UnFn → IInterval K → Option (IInterval K)
  bin : BinFn → IInterval K → IInterval K → Option (IInterval K)

/-- The extensions enclose the interpretation that `v` gives to the heads. -/
structure HeadBounds.Sound (H : HeadBounds K) (v : Valuation K) : Prop where
  un  : ∀ f a r, H.un f a = some r → ∀ x, a.mem x → r.mem (v.un f x)
  bin : ∀ f a b r, H.bin f a b = some r → ∀ x y, a.mem x → b.mem y → r.mem (v.bin f x y)

/-- No enclosure for any head. Sound for every valuation; sufficient for polynomials. -/
def HeadBounds.none : HeadBounds K :=
  ⟨fun _ _ => .none, fun _ _ _ => .none⟩

theorem HeadBounds.none_sound (v : Valuation K) : (HeadBounds.none : HeadBounds K).Sound v :=
  ⟨fun _ _ _ h => by simp [HeadBounds.none] at h, fun _ _ _ _ h => by simp [HeadBounds.none] at h⟩

variable [DecidableLE K] [DecidableLT K] [Min K] [Max K] [Std.LawfulOrderLeftLeaningMin K]
  [Std.LawfulOrderLeftLeaningMax K]

/-- Enclosures for `abs`, `min`, `max` and for `div` when the denominator excludes zero. -/
def HeadBounds.standard (R : OutwardRounding K) : HeadBounds K where
  un f a :=
    match f with
    | .abs => some a.abs
    | _ => .none
  bin f a b :=
    match f with
    | .min => some (a.min b)
    | .max => some (a.max b)
    | .div => if h : 0 < b.lo ∨ b.hi < 0 then some (R.div a b h) else .none
    | .rpow => .none

/-- `HeadBounds.standard` is sound for every valuation that gives `abs`, `min`, `max` and `div`
    their usual meaning. The other heads remain arbitrary. -/
theorem HeadBounds.standard_sound (R : OutwardRounding K) (v : Valuation K)
    (habs : ∀ x, v.un .abs x = absVal x) (hmin : ∀ x y, v.bin .min x y = min x y)
    (hmax : ∀ x y, v.bin .max x y = max x y) (hdiv : ∀ x y, v.bin .div x y = x / y) :
    (HeadBounds.standard R).Sound v where
  un f a r h x hx := by
    cases f <;> simp only [HeadBounds.standard, Option.some.injEq, reduceCtorEq] at h
    subst h; rw [habs]; exact IInterval.abs_sound hx
  bin f a b r h x y hx hy := by
    cases f <;> simp only [HeadBounds.standard, Option.some.injEq, reduceCtorEq] at h
    · split at h
      · next hb =>
          simp only [Option.some.injEq] at h
          subst h; rw [hdiv]; exact R.div_sound hb hx hy
      · simp at h
    · subst h; rw [hmin]; exact IInterval.min_sound hx hy
    · subst h; rw [hmax]; exact IInterval.max_sound hx hy

/-- Rounded power by repeated multiplication. -/
def OutwardRounding.pow (R : OutwardRounding K) (a : IInterval K) : Nat → IInterval K
  | 0 => .point 1
  | 1 => a
  | n + 2 => R.mul (R.pow a (n + 1)) a

theorem OutwardRounding.pow_sound (R : OutwardRounding K) {x : K} {a : IInterval K}
    (hx : a.mem x) : ∀ n, (R.pow a n).mem (x ^ n)
  | 0 => by rw [Semiring.pow_zero]; exact IInterval.point_mem 1
  | 1 => by rw [Semiring.pow_one]; exact hx
  | n + 2 => by rw [Semiring.pow_succ]; exact R.mul_sound (R.pow_sound hx (n + 1)) hx

/-- Outward-rounded interval evaluation over the box `box`. -/
def AExpr.ieval (R : OutwardRounding K) (H : HeadBounds K) (box : String → Option (IInterval K)) :
    AExpr → Option (IInterval K)
  | .int n     => some (.point (n : K))
  | .rat q     => some (.point (ratTo q))
  | .var s     => box s
  | .neg a     => (a.ieval R H box).map .neg
  | .sq a      => (a.ieval R H box).map R.sq
  | .add a b   => (a.ieval R H box).bind fun x => (b.ieval R H box).map (R.add x)
  | .sub a b   => (a.ieval R H box).bind fun x => (b.ieval R H box).map (R.sub x)
  | .mul a b   => (a.ieval R H box).bind fun x => (b.ieval R H box).map (R.mul x)
  | .pow a n   => (a.ieval R H box).map (R.pow · n)
  | .un f a    => (a.ieval R H box).bind (H.un f)
  | .bin f a b => (a.ieval R H box).bind fun x => (b.ieval R H box).bind (H.bin f x)

/-- **Enclosure.** At every point of the box the exact value lies in the computed interval. -/
theorem AExpr.ieval_sound (R : OutwardRounding K) {H : HeadBounds K} {v : Valuation K}
    (hH : H.Sound v) {box : String → Option (IInterval K)}
    (hbox : ∀ s iv, box s = some iv → iv.mem (v.var s)) :
    ∀ (e : AExpr) {r : IInterval K}, e.ieval R H box = some r → r.mem (e.evalIn v) := by
  intro e
  induction e with
  | int n | rat q =>
      intro r h
      simp only [AExpr.ieval, Option.some.injEq] at h
      subst h; exact IInterval.point_mem _
  | var s => intro r h; exact hbox s r h
  | neg a ih =>
      intro r h
      simp only [AExpr.ieval, Option.map_eq_some_iff] at h
      obtain ⟨x, hx, rfl⟩ := h
      exact IInterval.neg_sound (ih hx)
  | sq a ih =>
      intro r h
      simp only [AExpr.ieval, Option.map_eq_some_iff] at h
      obtain ⟨x, hx, rfl⟩ := h
      exact R.sq_sound (ih hx)
  | pow a n ih =>
      intro r h
      simp only [AExpr.ieval, Option.map_eq_some_iff] at h
      obtain ⟨x, hx, rfl⟩ := h
      exact R.pow_sound (ih hx) n
  | add a b iha ihb =>
      intro r h
      simp only [AExpr.ieval, Option.bind_eq_some_iff, Option.map_eq_some_iff] at h
      obtain ⟨x, hx, y, hy, rfl⟩ := h
      exact R.add_sound (iha hx) (ihb hy)
  | sub a b iha ihb =>
      intro r h
      simp only [AExpr.ieval, Option.bind_eq_some_iff, Option.map_eq_some_iff] at h
      obtain ⟨x, hx, y, hy, rfl⟩ := h
      exact R.sub_sound (iha hx) (ihb hy)
  | mul a b iha ihb =>
      intro r h
      simp only [AExpr.ieval, Option.bind_eq_some_iff, Option.map_eq_some_iff] at h
      obtain ⟨x, hx, y, hy, rfl⟩ := h
      exact R.mul_sound (iha hx) (ihb hy)
  | un f a ih =>
      intro r h
      simp only [AExpr.ieval, Option.bind_eq_some_iff] at h
      obtain ⟨x, hx, hr⟩ := h
      exact hH.un f x r hr _ (ih hx)
  | bin f a b iha ihb =>
      intro r h
      simp only [AExpr.ieval, Option.bind_eq_some_iff] at h
      obtain ⟨x, hx, y, hy, hr⟩ := h
      exact hH.bin f x y r hr _ _ (iha hx) (ihb hy)

/-- **Certified pruning.** A verified certificate from `orig` to `opt`, together with an
    enclosure of `opt` that excludes zero, proves that `orig` has no zero in the box. -/
theorem certified_prune_sound (R : OutwardRounding K) {H : HeadBounds K} {v : Valuation K}
    (hH : H.Sound v) {box : String → Option (IInterval K)}
    (hbox : ∀ s iv, box s = some iv → iv.mem (v.var s))
    {orig opt : AExpr} {steps : List CertStep} (hcert : verifyChain orig opt steps = true)
    {r : IInterval K} (hr : opt.ieval R H box = some r) (hexcl : r.lo > 0 ∨ r.hi < 0) :
    orig.evalIn v ≠ 0 := by
  rw [verifyChain_sound orig opt steps hcert v]
  exact IInterval.zero_excluded_sound hexcl (opt.ieval_sound R hH hbox hr)

/-- `x² + 1/10` over `x ∈ [-1, 1]`, rounded outwards to multiples of `1/64`: the enclosure is
    `[6/64, 71/64]`, which excludes zero. -/
example :
    let e : AExpr := .add (.sq (.var "x")) (.rat (1 / 10))
    let box : String → Option (IInterval Rat) := fun _ => some ⟨-1, 1, by decide⟩
    (e.ieval (gridRounding 64 (by decide)) HeadBounds.none box).map (fun r => (r.lo, r.hi)) =
      some (6 / 64, 71 / 64) := by
  decide +kernel

end Axioma
