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

### D6. A search that runs out of actions reopens those blocked by a cycle (section 9)

Specified: a kid whose key is an ancestor makes the action dead, and a kid with a known key is shared.

Observed: together these lose proofs. If the root needs K and X, and X was first linked below K, then X can no longer use K, even if K has a proof without X. In 300 random toy graphs one provable root stayed open. In 500 searches on 100 validation theorems (five policies, 256 calls) 22 to 134 actions per policy were blocked in this way, but no search ran out of actions, and the shared graph solved 0.57 with `bfs` and 0.72 with `freq`, against 0.56 and 0.70 for a search without sharing.

Change: when the root has no action left, blocked actions are linked again with a separate copy of the goal, unless every path from the root to the action contains that goal. This costs no call and does not touch searches that never run out. In 4,000 toy graphs no provable root is missed.

### D7. Few training states that one `norm` proves (section 8)

Specified: labels from every solved goal, at most 40 per theorem.

Observed: the search closes many small side goals. In a corpus of 108 training theories 4,397 of 5,221 solved states (84%) were proved by a single `norm`, and 49 of 408 theorems reached the limit of 40, so that such states displaced others.

Change: at most 4 of these states per theorem (`CorpusConfig.easy_states`); the goal of the theorem itself is always kept. On 100 validation theorems the share solved within 64 calls moved from 0.63 to 0.62 for `freq` and from 0.67 to 0.68 for `linear`; at 256 calls both stayed at 0.74. The baselines are therefore not weakened by more than the noise of the sample.

### D8. Rate of side conditions (section 2)

Specified: 15% of conjectures have a side condition.

Observed: 3.9% of the chosen conjectures had one, and none of 100 validation theorems. Only 48 of 180 theories contained a function that returns a Bool.

Change: (a) the body of a Bool function may use `cond` on its own recursive call, without which `even` and similar functions could not occur; Bool functions rose from 11% to 16% of all functions. The specified 20% is not reached, because candidates of this type are rejected more often. (b) A theory that has conditional conjectures offers them at the rate that makes 15% of all items conditional. Result: 58 of 414 training theorems (14%) and 13 of 100 validation theorems.

(c) The rate is computed for each side of the split from its own theories. With the rate of the training side, only 8 of 200 validation theorems of the first pilot corpus of step 5 had a side condition, because Bool functions are not equally frequent on all sides. With its own rate, validation had 25 of 200 in the second pilot, and training 158 of 1,003.

### D9. Statements of up to 9 nodes a side (sections 2 and 10, gate G2)

Specified: terms of size up to 7 and at most 3,000 terms per theory; `uniform` may solve at most 0.60 and `freq_size` at most 0.80 of the validation theorems at 256 calls, otherwise the term sizes are adjusted.

Observed: with these sizes the gate fails. In the first pilot corpus (400 training theories, 200 validation theorems) `uniform` solved 0.54 to 0.55 and `freq_size` 0.79 to 0.81 depending on alpha, with 0.81 for the best alpha, which is the one that tuning selects.

Settings were compared on separately drawn theories of the validation side, without lemmas and without Lean, and with the frequencies of the first pilot corpus. One seed each, the same for all rows of a block; the standard error of a rate is 0.02 to 0.04.

| Theorems | Setting | `uniform` | `freq_size`, alpha 0.4 | one induction and `norm` suffice |
|---|---|---|---|---|
| 300 | size 7, 3,000 terms (specified) | 0.560 | 0.793 | 0.35 |
| 300 | size 8, 3,000 terms | 0.563 | 0.803 | 0.34 |
| 300 | size 8, 6,000 terms | 0.567 | 0.793 | 0.34 |
| 300 | size 9, 3,000 terms | 0.550 | 0.797 | 0.32 |
| 300 | **size 9, 6,000 terms** | 0.487 | 0.733 | 0.31 |
| 300 | size 9, 12,000 terms | 0.487 | 0.743 | 0.33 |
| 160 | size 7, 3,000 terms (specified) | 0.581 | 0.775 | 0.34 |
| 160 | size 9, 12,000 terms | 0.469 | 0.719 | 0.26 |
| 160 | bodies of 8 nodes | 0.556 | 0.806 | 0.38 |
| 160 | bodies of 10 nodes | 0.594 | 0.787 | 0.40 |

Larger bodies do not help. A larger statement size helps only together with a higher limit on the number of terms, which otherwise ends the enumeration before the larger sizes. 12,000 terms cost 1.2 s of CPU per training theory, 6,000 cost 0.5 s, and 0.34 s after `explore` compares a conjecture only with those that have the same heads.

Change: `term_size` is 9 and `max_terms` 6,000, for training and evaluation alike. In the second pilot corpus, with another seed, `uniform` solves 0.51 to 0.52 and `freq_size` 0.68 to 0.70 of 200 validation theorems. The gate holds. No test tier was evaluated.

`CorpusConfig.skip_one_step`, which leaves theorems that one induction or case split and `norm` prove out of the evaluation tiers, stays off. It removes what `ind_grind` can do: in the second pilot `ind_grind` solves 38 of 39 theorems of this kind and 21 of 61 of the others. Switching it on would favour every search method over Lean automation.

### D10. The reversed oracle on short proofs (section 11)

Specified: with the ranking of the oracle reversed, every theorem needs more calls.

Observed: 5 of 37 theorems, all with proofs of two or three steps, have a second proof of the same length, which the reversed ranking finds. All 18 theorems with longer proofs need more calls.

Test: the trace differs for every theorem, and proofs of more than three steps need more calls.

### D11. Seeds of the corpora (sections 8 and 12)

Specified: nothing. The configuration files leave the seed of the corpus at 0.

Observed: the random numbers of a theory depend only on the seed, the side of the split and its index. A tiny corpus with the seed of the experiment therefore contains the first functions of its test tier. The first trial run of the pipeline was such a case: seed 0, 5 theories of `C_defs`, the first 4 problems of `D_tip`, with symbolic policies, Lean automation and a policy with random scores in place of the network. Its table was deleted unread, apart from the total number of proofs, and nothing was tuned with it.

Change: the CPU profile uses seed 2026, the L4 profile 2027, and the ci profile 9000. In the ci profile validation theorems stand in for the external problems. `calibrate` uses the seed of the profile plus 1000. Seeds 5, 6, 77 and 78 were used at step 5. No theorem of the CPU corpus has been searched before its registration.

### D12. The data generation may exceed the limit of the CPU profile (section 12)

Specified: about 62 minutes on 4 idle cores, and at most 75.

Observed: two runs of `calibrate` with 2 workers and other jobs on the machine (load average 4.3 to 6.5). Building the corpus of 80 training theories took 1.9 and 1.2 s of wall time per training theory for exploration, teacher and Lean. The network trained at 1.13 and 0.54 batches per second, where S4 asks for 1 on an idle machine. The second run projected 96 minutes in total with the smallest permitted sizes, 1,000 training theories and 600 steps, of which 30 for the data; with 3,000 theories the data alone would take 68. Neither run says what 4 idle cores need.

Change: none. `calibrate` reduces training theories down to 1,000, then steps down to 600, and says so if that is not enough. It has to run on the idle machine of the experiment.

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
- **Goals without a score** count with cost 0 in the choice of a path and are entered before their scored siblings. A path that reaches one scores it and executes its first action at once, as the specification says. Comparing costs again after each score was tried and solved less: with `size` 0.36 instead of 0.51 of 100 validation theorems at 64 calls, with `freq` 0.66 in both cases.
- **Costs** are integers in units of 1/1000, so that sums are exact.
- **Generalisation** covers the other variables of the target. A variable that occurs only in a hypothesis would be bound by a premise alone, and matching could not find it.
- **Order of actions:** `norm`, `cong`, `ind`, `cas`, `split`, then `rw`, with the target before the hypotheses. The cut at 96 therefore removes rewrites of hypotheses first.
- **Bool variables** have a case split but no induction, because the two are the same step.
- **Rejected functions.** A function that ignores one of its arguments on the fixed inputs is rejected as well, not only a constant one.
- **`freq`** uses the share of listed actions of a class that were good, `(good + 1) / (listed + 2)`, not the frequency among good actions. A class that is listed often would otherwise be preferred for that reason alone.
- **`linear`** combines each property of the goal with the kind of the action. Taken alone, such a property is equal for all actions and cancels in the softmax.
- **Lemmas** are given to half of the theories of a tier, not to half of the theorems of each theory.

Benchmark and pipeline:

- **Registration.** Stage `data` writes the tiers and `prereg.json` if there are none. The pipeline then stops until they are committed, because the protocol has to precede the training. If they exist, the corpus is rebuilt from the registered configuration and must reproduce the tiers. `--allow-uncommitted` skips the condition, and the report contains `"prereg_commit": null`.
- **Gate G2** is decided before the registration, from the symbolic policies alone.
- **`F_false`** is searched by all policies, all ablations and Lean automation. The counterexamples are stored in `counterexamples.json` and evaluated again before the registration.
- **Setting `4s`.** Neither searches nor automation are charged for the check of the finished proof. A proof counts if it was complete after at most 4.05 s, since neither side stops exactly at the limit. The network computes on one CPU thread here also where a GPU exists. It uses the first training seed.
- **Ablations** use the first training seed and the value of lambda that was chosen for `neural`, and 0 for `neural_policy_only`.
- **Ties in tuning** go to the value that solves more theorems within 64 calls, then to the smaller value.
- **`linear`** is fitted to at most 20,000 solved states and as many open ones.
- **Several seeds.** A theorem counts with the share of seeds that solve it. For McNemar's test it counts as solved if at least half of the seeds solve it.
- **Step audit.** Each step of a search by calls gets a random number that depends on method, seed and theorem. The 500 smallest are checked, so the sample does not depend on the number of workers.
- **Resuming.** A job is one method on 16 theorems, or all timed methods on one theorem. A run that is continued with the same `frozen.json` is counted once in `test_runs.jsonl`.
- **Similarity** of a C theorem to training is the Dice coefficient of the pairs of neighbouring tokens of the statement shapes. The report separates shapes that occur in training and the two halves of the others.
- **`ind_grind` against the network** in the claim compares 4 s with 256 calls on all C theorems. The report also has the comparison at 4 s on the 100 timed theorems.
- **Expert rounds** search only training theorems that are still open, with 256 calls and lambda 0.1. The round is repeated from the network of the previous one, trained from new random weights each time.
- **L4 profile.** Its tiers A and B depend on its own training corpus, so it registers its own tiers and does not share those of the CPU profile.

## Spikes

Shared machine with 4 cores and other jobs running; the load average stands beside each time.

| Spike | Limit | Measured |
|---|---|---|
| S1 engine | 0.6 ms per call | 0.18 to 0.25 ms wall for the symbolic policies, 0.47 ms for `linear`, load 8 to 9; 234 theorems, 256 calls, listing and scoring included |
| S2 rendering | 30 golden proofs pass stock Lean | 32 of 32, with the templates of D1 to D3 |
| S3 yield | 30% proved, 500 skeletons | 270 of 414 proved (65%), all accepted by Lean; 315 skeletons from 148 theories, so the 3,000 theories of the CPU profile are expected to exceed 500 |
| S5 automation | `grind` stops within 1 s of its limit | 14 statements at limits of 0.5, 2 and 4 s: the methods with `grind` overran by at most 33 ms (load average 3) and the watchdog was not needed. `ind_grind` reached its limit in 6 of 42 calls, `grind` alone in none |

CPU time per training theory: 0.15 s for functions and conjectures, 0.22 s for the teacher, 0.27 s for Lean. These values are for the generator before D9; see the next section for the present one.

## Validation at step 5

Two pilot corpora of 400 training theories, 100 validation theories and small evaluation tiers, built with 2 workers and with every proof checked by Lean. Seed 5 has the sizes of the specification, seed 6 those of D9.

| | Seed 5 | Seed 6 |
|---|---|---|
| training theorems proved (S3, at least 30%) | 631 of 1,046 (60%) | 594 of 1,003 (59%) |
| training skeletons (S3, at least 500) | 734 | 677 |
| proofs refused by Lean, or refused theories | 0 | 0 |
| leakage audit, all seven counts | 0 | 0 |
| training states, of which solved | 11,577, 7,469 | 11,002, 6,946 |
| validation, 256 calls: `uniform`, three seeds | 0.54, 0.55, 0.54 | 0.52, 0.52, 0.51 |
| `bfs`, `size` (alpha 0.2), `freq` | 0.685, 0.675, 0.795 | 0.59, 0.61, 0.675 |
| `freq_size`, best alpha (G2, at most 0.80) | 0.81 | 0.70 |
| `linear`, best of three lambda | 0.82 | 0.72 |
| `ind_grind`, 4 s | 32 of 68 | 59 of 100 |
| build time, load average | 11 min 46 s, 7 to 9 | 10 min 39 s, 4 to 7 |

- **`ind_grind`** stays far below the 90% at which the generator would have to change. In both samples it solved no theorem that all symbolic searches left open; together the searches solved 21 and 25 that it did not. It ran out of attempts before it ran out of time, except for 2 theorems. `grind` alone, without induction, solved 0 of 100.
- **Ceiling.** In the second pilot 53 of 200 validation theorems stay open for all symbolic methods at 256 calls. `linear` solves 3 of them with 3,000 calls, and 1 is false on a larger environment. What the actions can reach is therefore not far above 0.75 for these methods, 0.05 above `freq_size` at 256 calls and 0.11 above it at 64 calls (0.64). Since section 10 expects to miss differences below about 9 points, G3b is unlikely to hold against `freq_size` even for good guidance, and G3a has little room. The gates are not changed for this reason.
- **Rendering.** 7,474 steps from searches and random walks on training theories, with lemmas, hypotheses and induction hypotheses, were sent through `render_step` to the proof server: 0 refused. 3,476 come from an earlier corpus with the specified sizes (at least 202 of each kind), 3,998 from seed 6 (at least 255 of each kind).
- **Final acceptance.** 73 distinct proofs of validation theorems of the earlier corpus and 39 of seed 6, from `size`, `bfs` and `ind_grind`, passed `check_proofs` with leanchecker and `ProofAudit.lean`; the external checkers accepted all 40 and 39 of the sample.
- **Duration.** Functions and conjectures took 170 s and the teacher with Lean 234 s for 400 theories with 2 workers under load. Scaled linearly this is about 25 minutes for 3,000 theories with 4 workers, against 13 in the specification. It is an estimate for a loaded machine and has to be measured by `calibrate`.
