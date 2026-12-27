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

### D3. Equations of earlier steps are cleared (section 4)

Specified: `have e1 : L = L' := congrArg ...`, `refine Eq.trans e1 ?_`, and one `have q_i` per premise or argument.

Observed: `induction` reverts every hypothesis that depends on the variable, and `e1` and `q1` stay in the context. In a set of 32 hand-made proofs, three fail without the lines `clear e1` and a fourth without `clear q1`, for example with

    ih0 : f0 (f0 v2 0) v1 = f0 v2 v1 → f0 v2 v1 = f0 v2 (f0 v1 0)

where the first equation is the `e1` of an earlier rewrite.

Template used: `clear e1` after each rewrite, `clear q1 q2` after the rewrite that used them, and `clear q1` at the start of the proof of `q2`. No proof of a goal then sees an equation that `Goal` does not contain.

### D4. The renderer takes the theory (section 4)

Specified: `render_proof(t, tree)` and `render_step(g, a, out)`.

Observed: the template `congrArg (fun z : TY => C) PF` needs the type of the rewritten term, which depends on the result types of the functions, and `norm` records only its steps, so that the terms between them must be computed from the defining equations. Neither is in the arguments.

Change: both functions take the `Theory` as the last argument. `render_body(t, tree, theory)` returns the tactic text alone, which is the form of `Lemma.proof`.

### D5. Arguments of the automation methods (section 5)

Specified: `simp [..]`, `simp_all [..]`, `grind [..]`, `omega`, `decide`, each given all equations and lemmas, after `intros`.

Observed:

- One unusable argument makes the whole call fail. `grind [= sel_1]` ends with "invalid pattern, (non-forbidden) application expected", because `grind` treats `cond` itself, and a lemma without a usable pattern is refused in the same way.
- `decide` after `intro` ends with "Expected type must not contain free variables".
- `simp` with all equations raises the linter for unused arguments, which the server counts as a warning.

Change: the server tries each argument once per theory, on the goal `True`, and passes on those that the tactic accepts; `sel_1` and `sel_2` go to `simp` and `simp_all` only; equations go to `grind` as `= f0_1`. The call is `decide +revert`. The scripts start with `set_option linter.all false in`. The preparation of a theory does not count against the time limit of a method.

### D5. A search that runs out of actions reopens those blocked by a cycle (section 9)

Specified: a kid whose key is an ancestor makes the action dead, and a kid with a known key is shared.

Observed: together these lose proofs. If the root needs K and X, and X was first linked below K, then X can no longer use K, even if K has a proof without X. In 300 random toy graphs one provable root stayed open. In 500 searches on 100 validation theorems (five policies, 256 calls) 22 to 134 actions per policy were blocked in this way, but no search ran out of actions, and the shared graph solved 0.57 with `bfs` and 0.72 with `freq`, against 0.56 and 0.70 for a search without sharing.

Change: when the root has no action left, blocked actions are linked again with a separate copy of the goal, unless every path from the root to the action contains that goal. This costs no call and does not touch searches that never run out. In 4,000 toy graphs no provable root is missed.

### D6. Few training states that one `norm` proves (section 8)

Specified: labels from every solved goal, at most 40 per theorem.

Observed: the search closes many small side goals. In a corpus of 108 training theories 4,397 of 5,221 solved states (84%) were proved by a single `norm`, and 49 of 408 theorems reached the limit of 40, so that such states displaced others.

Change: at most 4 of these states per theorem (`CorpusConfig.easy_states`); the goal of the theorem itself is always kept. On 100 validation theorems the share solved within 64 calls moved from 0.63 to 0.62 for `freq` and from 0.67 to 0.68 for `linear`; at 256 calls both stayed at 0.74. The baselines are therefore not weakened by more than the noise of the sample.

### D7. Rate of side conditions (section 2)

Specified: 15% of conjectures have a side condition.

Observed: 3.9% of the chosen conjectures had one, and none of 100 validation theorems. Only 48 of 180 theories contained a function that returns a Bool.

Change: (a) the body of a Bool function may use `cond` on its own recursive call, without which `even` and similar functions could not occur; Bool functions rose from 11% to 16% of all functions. The specified 20% is not reached, because candidates of this type are rejected more often. (b) A theory that has conditional conjectures offers them at the rate that makes 15% of all items conditional. Result: 58 of 414 training theorems (14%) and 13 of 100 validation theorems.

### D8. The remedy for missing headroom is not the term size (section 10, gate G2)

Specified: if `uniform` or `freq_size` solves too much of the validation set, adjust the term sizes.

Observed: `uniform` solves 0.56 and `freq_size` 0.78 to 0.80 at 256 calls, for limits of 0.60 and 0.80. The gate holds with almost no margin. The share solved does not depend on the size of the statement: `linear` solves 27 of 34 theorems below 10 tokens and 54 of 66 of the others. One induction or case split followed by `norm` proves 69 of 194 validation theorems. On the remaining 125, `uniform` solves 0.25, `freq_size` 0.64 and `linear` 0.65.

Change: none by default. `CorpusConfig.skip_one_step` leaves such theorems out of the evaluation tiers. The test applies to no particular policy. Training theorems and lemmas are not affected. It has to be decided before the tiers are frozen, and a report must say which setting was used.

### D9. The reversed oracle on short proofs (section 11)

Specified: with the ranking of the oracle reversed, every theorem needs more calls.

Observed: 5 of 37 theorems, all with proofs of two or three steps, have a second proof of the same length, which the reversed ranking finds. All 18 theorems with longer proofs need more calls.

Test: the trace differs for every theorem, and proofs of more than three steps need more calls.

## Points the specification leaves open

These fix the interfaces and do not change the method.

- **Lemmas.** `Theory.lemmas` holds `Lemma(rule, proof)`. The Lean form is `theorem lem0 : ∀ (p0 : Nat) (p1 : Nat), a = b → l = r := by <proof>`, and the proof starts with `intro`, so it can be the rendered proof of the corresponding theorem.
- **`sel_1`, `sel_2`** are rules of kind `def` that hold at every type. Their binders have the type `*`; the Lean theorems take the type as an implicit argument.
- **Arguments of a rewrite.** `Action.args` holds the terms for the `var` binders of the rule in order. The proofs of `prem` binders are `q1`, `q2`, ... and are not part of the action.
- **Names.** The id of a theorem is `T12.s3`. Its statement is the constant `T12.Stmt3`, and its proofs are `T12.s3_1`, `T12.s3_2`, .... `render_step` proves `T12.s0_1`.
- **`State`** holds the goal, its listed actions, the rules, the theorem and the theory.
- **`SearchResult`** separates `closed` (the Python search closed the root) from `solved` (Lean accepted the script). `prove` and `prove_many` take the checker as an optional keyword argument; without one, nothing counts as solved.
- **`evaluate`** returns Python values and raises `OutOfFuel` after `fuel` function calls. `value_size` has a limit, because trees with shared subtrees can be exponentially larger than the work that built them.
- **Server.** `hello` carries the text of the prelude, so that `render.PRELUDE` is its only copy. `load` and `check` have no limit in the protocol; the client allows them 30 s plus the 1.5 s. A result with `failed` was neither accepted nor refused.
- **`check_proofs`** returns its verdicts by `proof_key(theorem, script)`, since a theorem can have several proofs. The keyword arguments `root` (frozen tiers) and `jobs` have defaults. At most 100 scripts share a solution file; a file that fails is halved until the scripts at fault stand alone. Trusted files are compared again after all scripts were compiled, because a script can run code.
- **External checkers.** `lake check` accepts an export file without declarations, so the names in the file are compared with the request first. If they are not all there, the result is "not run".
- **`ProofAudit.lean`** exempts `T.ctorIdx` and `T.ctorIdx._impl` from the ban on replaced code: Lean generates this pair for every inductive type, here for `Tree`.
- **TIP port.** Overlapping equations of the source are split, so that each holds without a side condition. The text comes from commit bace5b2f of `tip-org/benchmarks`, fetched over the web. A comparison outside the repository interpreted the original SMT-LIB files and found the same values as the port for all 26 functions on 7,331 inputs, and all 70 statements true on both sides for 20,668 assignments of small values.

## Spikes

| Spike | Condition | Observed |
|---|---|---|
| S2 rendering | 30 golden proofs pass stock Lean | 32 of 32, with the templates of D1 to D3 |
| S5 automation | `grind` stops within 1 s of its limit | 14 statements at limits of 0.5, 2 and 4 s: the methods with `grind` overran by at most 33 ms (load average 3) and the watchdog was not needed. `ind_grind` reached its limit in 6 of 42 calls, `grind` alone in none |
- **Goals without a score** count with cost 0 in the choice of a path and are entered before their scored siblings. A path that reaches one scores it and executes its first action at once, as the specification says. Comparing costs again after each score was tried and solved less: with `size` 0.36 instead of 0.51 of 100 validation theorems at 64 calls, with `freq` 0.66 in both cases.
- **Costs** are integers in units of 1/1000, so that sums are exact.
- **Generalisation** covers the other variables of the target. A variable that occurs only in a hypothesis would be bound by a premise alone, and matching could not find it.
- **Order of actions:** `norm`, `cong`, `ind`, `cas`, `split`, then `rw`, with the target before the hypotheses. The cut at 96 therefore removes rewrites of hypotheses first.
- **Bool variables** have a case split but no induction, because the two are the same step.
- **Rejected functions.** A function that ignores one of its arguments on the fixed inputs is rejected as well, not only a constant one.
- **`freq`** uses the share of listed actions of a class that were good, `(good + 1) / (listed + 2)`, not the frequency among good actions. A class that is listed often would otherwise be preferred for that reason alone.
- **`linear`** combines each property of the goal with the kind of the action. Taken alone, such a property is equal for all actions and cancels in the softmax.
- **Lemmas** are given to half of the theories of a tier, not to half of the theorems of each theory.

## Spikes

Shared machine with 4 cores and other jobs running; the load average stands beside each time.

| Spike | Limit | Measured |
|---|---|---|
| S1 engine | 0.6 ms per call | 0.18 to 0.25 ms wall for the symbolic policies, 0.47 ms for `linear`, load 8 to 9; 234 theorems, 256 calls, listing and scoring included |
| S3 yield | 30% proved, 500 skeletons | 270 of 414 proved (65%), all accepted by Lean; 315 skeletons from 148 theories, so the 3,000 theories of the CPU profile are expected to exceed 500 |

CPU time per training theory: 0.15 s for functions and conjectures, 0.22 s for the teacher, 0.27 s for Lean. For 3,000 theories this projects to about 8 minutes on 4 idle cores. This is an estimate; no corpus of that size was built.
