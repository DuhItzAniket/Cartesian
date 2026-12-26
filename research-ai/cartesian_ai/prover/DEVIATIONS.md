# Deviations from the prover specification

Each entry gives the section of the specification, the change, and the observation behind it. Lean observations were made with stock Lean 4.37.1 and `-DwarningAsError=true` on hand-written files that contain only text the renderer may emit.

## Changes forced by a measurement

### D1. `ind` reverts explicitly instead of using `generalizing` (section 4)

Specified: `induction v0 generalizing v1 with ...`, where Lean reverts the hypotheses that depend on the variables.

Observed: the binder order of the induction hypothesis follows the order of the local context, not the order in the source. After `cases v1 with | succ v3`, the hypothesis `h0` precedes `v3`, and `induction v0 generalizing v2 v3` gives

    ih0 : ∀ (v2 : Nat), f5 v4 v4 = true → ∀ (v3 : Nat), ...

`Goal` stores variables and hypotheses separately, so the engine cannot know this order. A proof that applies `ih0` to the variables first and the premise last is rejected with "Application type mismatch".

Template used: every hypothesis that mentions the induction variable or a generalised variable is reverted, last one first; then the generalised variables, last one of `gen` first; one variable or hypothesis per command.

    clear ih0
    revert h0
    revert v2
    revert v3
    induction v1 with
    | zero =>
      intro v3 v2 h0
      show L = R
    | succ v4 ih0 =>
      intro v3 v2 h0
      show L = R

The induction hypothesis then always binds the variables in the order of `gen`, followed by the premises in the order of `Goal.hyps`. `clear` and `revert` lines are omitted when there is nothing to clear or revert, and so is `intro`. `cas` needs no change: `cases` keeps the names of the hypotheses it rewrites.

### D2. Unused variables in definitions are printed as `_` (section 2)

Specified: equations of a `def` are printed with their bound variables.

Observed: `| (0 : Nat), p0 => true` raises the unused-variable linter, which is an error under `-DwarningAsError=true` and fails the condition "no warning" of the server.

Template used: in the pattern of a `def` equation, a variable that does not occur on the right side is printed as `_`. The equation theorems keep all names. The linter does not object to an unused `ih0`, `h0` or `q1` inside a proof.

## Points the specification leaves open

These fix the interfaces and do not change the method.

- **Lemmas.** `Theory.lemmas` holds `Lemma(rule, proof)`. The Lean form is `theorem lem0 : ∀ (p0 : Nat) (p1 : Nat), a = b → l = r := by <proof>`, and the proof starts with `intro`, so it can be the rendered proof of the corresponding theorem.
- **`sel_1`, `sel_2`** are rules of kind `def` that hold at every type. Their binders have the type `*`; the Lean theorems take the type as an implicit argument.
- **Arguments of a rewrite.** `Action.args` holds the terms for the `var` binders of the rule in order. The proofs of `prem` binders are `q1`, `q2`, ... and are not part of the action.
- **`State`** holds the goal, its listed actions, the rules, the theorem and the theory.
- **`SearchResult`** separates `closed` (the Python search closed the root) from `solved` (Lean accepted the script). `prove` and `prove_many` take the checker as an optional keyword argument; without one, nothing counts as solved.
- **`evaluate`** returns Python values and raises `OutOfFuel` after `fuel` function calls. `value_size` has a limit, because trees with shared subtrees can be exponentially larger than the work that built them.
