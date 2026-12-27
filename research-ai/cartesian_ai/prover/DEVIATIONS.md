# Deviations from the prover specification

Each entry gives the section of the specification, the change, and the observation behind it. All of D1 to D22 were made before the protocol was registered on 27 December 2026 (commit `c4fa9f6`), and before any theorem that the generator made for the registered test tiers was searched. Four of the 70 external problems had been used in a trial run without the network, whose table was deleted unread (D11). Figures in the entries come from pilots and validation theorems. The result of the registered run is in `docs/RESULTS.md`. Lean observations were made with stock Lean 4.37.1 and `-DwarningAsError=true` on hand-written files that contain only text the renderer may emit.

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

Change: the CPU profile uses seed 2026, the L4 profile 2027, and the ci profile 9000. In the ci profile validation theorems stand in for the external problems. `calibrate` uses the seed of the profile plus 1000. Seeds 5, 6, 77 and 78 were used at step 5. Seeds 8006 and 8126 were used for the review of leakage and model; their test tiers were built and compared with the training data, but no item of them was searched. Before the registration only training and validation theorems of the CPU corpus were searched, for the labels, the tuning of the baselines and gate G2, and none of its test theorems.

### D12. The data generation may exceed the limit of the CPU profile (section 12)

Specified: about 62 minutes on 4 idle cores, and at most 75.

Observed: two runs of `calibrate` with 2 workers and other jobs on the machine (load average 4.3 to 6.5). Building the corpus of 80 training theories took 1.9 and 1.2 s of wall time per training theory for exploration, teacher and Lean. The network trained at 1.13 and 0.54 batches per second, where S4 asks for 1 on an idle machine. The second run projected 96 minutes in total with the smallest permitted sizes, 1,000 training theories and 600 steps, of which 30 for the data; with 3,000 theories the data alone would take 68. Neither run says what 4 idle cores need.

The rates of these two runs included the start of the workers; D20 corrects this.

Change: none. `calibrate` reduces training theories down to 1,000, then steps down to 600, and says so if that is not enough. It has to run on the idle machine of the experiment.

### D13. The network did not learn to use the goal (section 7)

Specified: all weights from N(0, 0.02²), learning rate 1e-3 for the CPU profile. Token embeddings are the sum of token, position, depth, argument index and type.

Observed on the second pilot corpus (400 training theories, 480 steps of 64 states, one seed): with these settings the value output was the same for every goal (standard deviation of the probability of "not solved" 0.016 over 256 states, and a loss equal to that of the constant distribution, 1.39). `linear` reaches 1.16 on the same states. Three causes were found, and three changes were made.

| Linear maps | Learning rate | Validation loss | Policy loss | Value loss |
|---|---|---|---|---|
| N(0, 0.02²) | 1e-3 | 1.135 | 0.436 | 1.397 |
| N(0, 1/inputs) | 1e-3 | 1.107 | 0.422 | 1.370 |
| N(0, 0.02²) | 3e-4 | 1.103 | 0.432 | 1.341 |
| **N(0, 1/inputs)** | **3e-4** | **1.006** | 0.431 | **1.150** |

- **Initial weights** of linear maps are drawn from N(0, 1/inputs), those of embeddings still from N(0, 0.02²). A map of 128 inputs with weights of size 0.02 shrinks its input by a factor of four.
- **Learning rate** 3e-4 for the CPU profile as well, which is the value that the specification has for the L4.
- **The token of the parent** is a fifth part of the embedding, renumbered like the token itself. It is part of the syntax, as the depth and the argument index are, and says nothing about the meaning of a function. The reason is `test_goal_decides`, where the network has to find the definition of the function in the goal under random numbers it has never seen. With the parent, a network of 2 layers makes every choice right after 100 steps for 3 of 3 seeds; without it, after 550 steps for one seed and not within 600 for the other two. On the pilot corpus the parent makes no visible difference (validation loss 1.006 with it, 1.019 without).

Also tried and rejected: dropout with one mask for all tokens of a block. It raised the value loss of a small network from 1.18 to 1.47. The first two rows of the table are pilot runs before and after a return to independent dropout, so they differ in this respect too.

Dropout acts on the embeddings and on the outputs of attention and feed-forward layers, not on the attention weights.

These choices were made on validation data. They are not tuned beyond the values shown, and one seed does not separate differences of a few hundredths.

### D14. Labels of short proofs are complete (sections 7 and 8)

Specified: `A*` is the set of actions that start a shortest known proof, and labels come from the solved goals of the teacher's search.

Observed: every labelled action does start a proof of the stored size, but the search knows few of the proofs. It stops at its first one and tries actions in a fixed order, so the labels showed this order rather than the goal. On the second pilot corpus, a search over all actions of all goals found, for proofs of up to 4 calls, another set of good actions or a shorter proof in 2,272 of 6,946 solved training states (33%). For stored sizes of 2 and 3, more than half of the states had good actions that were labelled as wrong; case splits on a variable at a recursive argument were good in 22% of cases and labelled good in 1%, because the induction on the same variable is listed first.

Change: for every solved training state all proofs of up to 4 calls are found (`ShortProofs`, `CorpusConfig.exhaustive_calls`). Size and good actions follow from them; longer proofs are still those of the search. This took 19 s for the 400 theories at load 6. States that stayed open are not searched again: 13 of a sample of 150 have a proof of 4 calls, so "not solved" still means "not within the budget of the teacher".

The symbolic policies fitted to both kinds of labels solve about the same share of 200 validation theorems (standard error 0.03): `freq` 0.675 with the old and 0.655 with the new labels at 256 calls, `freq_size` with its better alpha 0.70 and 0.68, `linear` 0.72 and 0.70; at 64 calls the best values are 0.67 in both cases for `linear`, and 0.64 and 0.675 for `freq_size`. The change is made because the old labels were wrong and not because it helps; losses before and after it cannot be compared.

### D15. Evaluation theories share few functions, and validation shares none with the tests (section 8)

Specified: functions of the test side are new to training, as syntax and as behaviour.

Observed on a corpus with full evaluation tiers and another seed: this holds, but the generator finds simple functions again and again. Addition stood in the statements of 42 of the 120 theories of `C_defs`. The statistics resample theories as if they were independent. 20 of the 120 theories contained a function that behaves like one of only 10 validation theories, and 4 of 100 validation theories one of the external problems. 3 of 200 validation statements were repetitions.

Change: a function, identified by its behaviour, occurs in at most 5% of the theories of `val_defs` and of `C_defs` (`CorpusConfig.function_share`); no statement occurs twice in a tier; the functions of validation are neither those of `C_defs` nor those of the external problems. Theories are drawn in the same way as before, and those that break the rule are passed over before any search. The audit counts violations.

### D16. Further counts of the leakage audit (section 8)

The audit also counts training states with the shape of a tier B item, validation functions in `C_defs` or in the external problems, and repeated items. A training goal with a shape of tier B is dropped like one that is an evaluation statement; none occurred in 20,278 states of two corpora.

The same holds for a training goal of which a tier A item is an instance: 2 of 30,038 states of a corpus with 1,000 training theories, found by the second program described below.

Not counted, and known: a training state can itself be an instance of a tier A item, usually its base case. This was so for 7 of the same 30,038 states. Section 8 asks for instances among theorems only.

The keys were computed again by a second program that shares no code with `keys.py` (`tests/test_prover_audit.py` holds a version of it). On two corpora with 3,220 functions and 3,362 statements it gave the same partition into equal and different keys for definitions, behaviours, statements and shapes.

### D17. Scripts are read before Lean sees them (section 6)

Specified: scripts go into the solution files, and the compiler, leanchecker, `ProofAudit.lean` and a sample of external checkers decide.

Observed: Lean runs code while it compiles a file, and that code can write into the directory where the later stages read. A script for the false statement `f0 v0 v1 = v0` (addition) was accepted by all stages except the sampled external checkers, with an empty list of axioms. It placed a module `Init.Evil` with an unchecked theorem of type `False` beside links to the real `Init`, and replaced the compiled solution after the compiler had written it. leanchecker trusts imports, and the audit accepts every module below `Init`.

Change: a stage `text` comes first. `render.check_script` accepts one theorem with exactly the expected name and statement, all other lines indented, and a body made of the words that the renderer and the scripts of the automation use, of local names and of rule names. The words include no command, no option, no tactic that runs code, and no name of another theorem. As a second line of defence, the hashes of all compiled files are compared again at the end, and a file that `check_proofs` did not write voids the run. The tests send each attack through stage `text`, and once more past it to the later stages.

### D18. Intervals of rates (section 10)

Specified: Wilson 95% intervals for rates.

Observed: both theorems of a theory are often solved or missed together. On the 200 validation theorems of the second pilot, two theorems of a theory have a correlation of 0.33 for `size` and 0.42 for `bfs` at 256 calls. In a simulation with 120 theories of two theorems and a correlation of 0.36, the plain interval contains the true rate in fewer than 92% of 2,000 trials.

Change: the number of theorems in the formula is divided by the design effect, which is the variance of the rate estimated from the theories over the variance for independent theorems, and at least 1. The same simulation then gives 93.5% to 96.5%. The report shows the design effect of each rate. At 0/n and n/n nothing can be estimated and the plain interval is used, so it is too narrow there. The intervals of differences were not affected: they already resample theories. For these, the simulated error on one side of the 97.5% interval was 0.2% to 1.7% where 1.25% is nominal (1,500 trials each, true difference 0, 1% to 30% of the theorems solved by only one method, 1,000 resamples).

### D19. The recursive argument and all places of a variable are inputs of the network (section 7)

Specified: each token carries its position, depth, argument index and type; `p1` of an induction or case split is the first occurrence of the variable; the network can learn what a function does only from its equations.

Observed: the network did not use the definitions. The checkpoint of the first pilot had the same validation losses when its definitions were hidden (policy 0.433 against 0.431, value 1.159 against 1.150). On a corpus with 1,000 training theories and seed 8126 (30,038 training states, 600 steps), giving every state the definitions of another one changed the policy loss from 0.378 to 0.380, and giving all variables of a goal the same number changed it to 0.379. The goal was used: without it the loss was 0.448. The network was behind the symbolic policies where the choice is not obvious, on the 309 validation states with proofs of more than one call: first choice right in 0.72 against 0.75 for `freq` and 0.73 for `linear`. All policies with frequencies are told whether a variable stands at a recursive argument (`FunDef.rec_arg`), and the network was not.

Changes:

- The argument index has a second value for the recursive argument of a function. This is the information that `freq`, `freq_size` and `linear` have.
- For `ind` and `cas`, `h_p1` is the mean over all occurrences of the variable in the goal block instead of the first one. In a goal-blind state it is still the token at the pointer, so that gate G4 does not become easier.

| 600 steps, same corpus | Loss, seed 0 and 1 | Policy loss | Value loss | Proofs of more than one call: policy loss | first choice right |
|---|---|---|---|---|---|
| as specified, with D13 | 0.960, 0.984 | 0.378, 0.408 | 1.165, 1.153 | 0.817, 0.875 | 0.722, 0.718 |
| **with both changes** | 0.932, 0.950 | 0.361, 0.381 | 1.142, 1.138 | 0.757, 0.831 | 0.764, 0.744 |
| `freq` | | 0.555 | | 0.849 | 0.754 |
| `linear` | | 0.363 | 1.280 | 0.824 | 0.731 |

Tried and rejected, one seed each: adding to every function token of the goal the mean encoding of that function in the definitions. The network then did depend on the definitions (0.396 with the right ones, 0.470 with wrong ones), but its losses were higher (1.083, and 1.085 together with the changes above), because the value was not learned within the 600 steps. Also a mean over the goal block as the input of the value, and larger embeddings, neither of which gave a visible gain on the second pilot corpus.

These are validation figures, and the choice was made on them. The standard error of a share of 309 states is 0.025.

**What may be said:** the network is given the kind of each function's recursion and reads the goal. Whether it reads the equations is measured after each training (`inputs_used`: validation losses without the goals and with the definitions of another state), written to `train_log.json` and printed in the report as `network_inputs`. No gate covers it. If the losses with exchanged definitions are equal, the sentence that the network learns from the equations what a function does must not be used.

In the registered run the policy loss of the three trainings rises from 0.320, 0.299 and 0.326 to 0.341, 0.359 and 0.352 with exchanged definitions, and to 0.441, 0.437 and 0.459 without the goal. The sentence is not used.

### D20. Calibration (section 12)

Observed: `calibrate` divided the whole time of a small run by its size, and so counted the start of the workers for every theory and theorem. For 1,000 training theories it projected 38.1 minutes for stage `data`; the stage took 17.4 minutes with the same 2 workers (load 6 to 8 and 4 to 6). It would have reduced the training data for no reason.

Change: `build_corpus` reports the start of its workers separately, and `calibrate` measures it for each kind of job on one theorem per worker and subtracts it. `calibrate` searches only validation theorems, no longer 12 theorems of another test side: simple functions recur under every seed.

### D21. Time limit, training time and seeds of the CPU profile (sections 7 and 12)

Specified: about 62 minutes and at most 75, 18 minutes of training, one training seed.

Observed: to stay below 75 minutes `calibrate` halved the training theories from 3,000 to 1,500 (2 workers). In the pilots more theories helped the network, and solved theorems were compared with one training each, so the spread between trainings is unknown.

Change, made before anything was registered: the limit is 300 minutes, one training may take 30 minutes, and the network is trained with three seeds. The rates in the gates are means over these trainings. Generator, tiers, baselines and gates are the same. The pilots suggest that G3b and G5 will fail; the generator was not changed to avoid that.

### D22. Shapes do not depend on the order of arguments (section 3)

Specified: tier B holds statements whose shape does not occur in training; a shape is a statement without the identity of its functions.

Observed: the first build of the registered corpus (seed 2026, 3,000 training theories) was stopped by the leakage audit, before registration and before any training or evaluation. Two of the 7,725 training theorems were also items of tier B. In both cases the training theory defines the function of the item with its arguments in another order. `statement_key` treats two such statements as equal, but `shape` used the order of the definition, so the item was taken for a new shape. The pilots were too small to show this. With the corrected key, 13 training statements of that corpus have the shape of a tier B item, so the audit had missed 11 of them.

Change: `shape` puts the arguments of each function in the order of its skeleton, as `statement_key` does. Equal statements now have equal shapes. The second implementation in `tests/test_prover_audit.py` was changed in the same way, and `test_statement_keys` covers the case. A function whose skeleton is different can still give the same shape with another argument order; such shapes count as different.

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
- **Gates and coverage.** A lower bound counts for a gate only if the difference covers the same number of theorems as the rate of the network at that budget and has the registered level.
- **Limits of Lean automation.** The methods run with the default options of Lean, including 200,000 heartbeats per attempt. Without that limit `ind_grind` solved the same 17 of 50 validation theorems with the same number of attempts at 4 s (load average 7 to 9), so the limit is no handicap. The time for choosing the arguments (at most 0.12 s per theory) is not charged.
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
- **`encode_state`** takes a `State`, because the encoding needs the actions, the lemmas and the theorem besides the goal. Its random numbers are drawn in two steps: functions, variables and rules are numbered by first occurrence, and a random table then replaces the numbers. Renaming therefore leaves the encoding itself unchanged, not only the distribution.
- **Reachable functions.** A definition can be folded from right to left although its function is not reachable from the statement. Such a rewrite points to `CLS`. This concerns 438 of 21,525 listed rewrites in the training states of the second pilot, and none of the good ones. No state of that corpus and no statement of the TIP port exceeds the limits of 192 and 128 tokens (at most 184 and 121). In the corpus of the reduced CPU run 5 of 30,036 training states and 1 of 1,153 validation states did.
- **Goal-blind** states keep the positions to which the actions point, and the actions themselves. The number of listed actions and their kinds still say something about the goal.
- **Loss.** The policy term is averaged over the solved states of a batch and the value term over all of them. With 1:1 sampling the policy therefore weighs twice as much as with an average of the sum per state.
- **`forward_calls`** counts states evaluated by the network, not batches.
- **`train_prover.py`** writes the keys of its training data to the checkpoint; `require_unseen` compares them with any evaluation tiers. The encoded corpus is kept beside the checkpoint and belongs to the hashes of the corpus files.

## Spikes

Shared machine with 4 cores and other jobs running; the load average stands beside each time.

| Spike | Limit | Measured |
|---|---|---|
| S1 engine | 0.6 ms per call | 0.18 to 0.25 ms wall for the symbolic policies, 0.47 ms for `linear`, load 8 to 9; 234 theorems, 256 calls, listing and scoring included |
| S2 rendering | 30 golden proofs pass stock Lean | 32 of 32, with the templates of D1 to D3 |
| S3 yield | 30% proved, 500 skeletons | 270 of 414 proved (65%), all accepted by Lean; 315 skeletons from 148 theories, so the 3,000 theories of the CPU profile are expected to exceed 500 |
| S4 training | 1 batch of 64 per second | 2.1 per second with 2 threads and 1.3 with one, load 2.6, validation states of the second pilot. At load 7 to 9 one thread made 1.1 per second and two threads 0.4 to 0.5, because they wait for each other |
| S5 automation | `grind` stops within 1 s of its limit | 14 statements at limits of 0.5, 2 and 4 s: the methods with `grind` overran by at most 33 ms (load average 3) and the watchdog was not needed. `ind_grind` reached its limit in 6 of 42 calls, `grind` alone in none |

CPU time per training theory: 0.15 s for functions and conjectures, 0.22 s for the teacher, 0.27 s for Lean. These values are for the generator before D9; see the next section for the present one.

## Validation at step 5

Two pilot corpora of 400 training theories, 100 validation theories and small evaluation tiers, built with 2 workers and with every proof checked by Lean. Seed 5 has the sizes of the specification, seed 6 those of D9.

| | Seed 5 | Seed 6 |
|---|---|---|
| training theorems proved (S3, at least 30%) | 631 of 1,046 (60%) | 594 of 1,003 (59%) |
| training skeletons (S3, at least 500) | 734 | 677 |
| proofs refused by Lean, or refused theories | 0 | 0 |
| leakage audit, all seven counts of that time | 0 | 0 |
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

## Pilot training

The figures of this section are from before D14 to D19: other labels, and a network without the recursive argument. They cannot be compared with later ones.

`train_prover.py` on the second pilot corpus (seed 6, 400 training theories, 11,002 training states), 1,145,864 parameters, 480 steps, one thread, 377 s for the steps and less than 8 minutes with validation, load 1.4 to 3.5. This is a check of the code and not a result: the CPU profile has 7.5 times as many theories and at least 600 steps. No test tier was used.

| 1,517 solved validation states | Policy loss | Top-1 |
|---|---|---|
| `freq` | 0.436 | 0.898 |
| `linear` | 0.409 | 0.901 |
| network | 0.431 | 0.890 |

**The network does not beat `freq` on these states.** Its loss is lower by 0.005, which is within the change from one checkpoint to the next (0.431 to 0.474), and its first choice is right less often. On the 565 states whose proof has more than one step, both `linear` and the network are behind `freq` in loss (0.76 for `freq` and 0.92 for the network at sizes 2 to 4), while on training states of these sizes the network is far better (0.50). It overfits the 594 training theorems, so more theories are the first thing to expect an improvement from; that is not measured. On states of size 1, 63% of all, there is almost nothing to gain: `freq` ranks a good action first in 99.5% of them.

In the search, on the 200 validation theorems, closed by the engine and not sent to Lean:

| Method | 16 calls | 64 | 128 | 256 |
|---|---|---|---|---|
| `freq_size`, best alpha at 256 (0.4) | 0.590 | 0.635 | 0.670 | 0.700 |
| `linear`, lambda 0.2 | 0.575 | 0.670 | 0.695 | 0.720 |
| network, lambda 0.2 | 0.500 | 0.650 | 0.695 | 0.720 |
| network, lambda 0 | 0.510 | 0.630 | 0.685 | 0.705 |
| network without the goal, lambda 0.1 | 0.490 | 0.620 | 0.635 | 0.675 |
| network with random weights, lambda 0.1 | 0.285 | 0.455 | 0.520 | 0.550 |

The five values of lambda give 0.705 to 0.720 at 256 calls. The standard error of a rate is 0.03. The network is about as good as `linear` and `freq_size` here. One state costs 2.9 ms on one thread, listing and execution included, against 0.2 to 0.5 ms for the symbolic policies.

## Reduced CPU run

The stages up to `freeze` of the CPU profile with seed 8126, 1,000 training theories, 1,000 training steps, 2 workers, 2 threads and a registration outside the repository. The evaluation tiers had their full sizes. The stages `test`, `check` and `report` were not run. The table contains validation results only (100 theorems, standard error 0.045), with proofs checked by Lean. The architecture of D19 was chosen on this corpus, so the figures of the network are slightly favourable.

| Solved of 100 | 16 calls | 32 | 64 | 128 | 256 |
|---|---|---|---|---|---|
| network, lambda 0.4 | 53 | 63 | 66 | 70 | 72 |
| `linear`, lambda 0.2 | 57 | 61 | 66 | 68 | 70 |
| `freq_size`, alpha 0.2 | 49 | 55 | 62 | 66 | 70 |
| `freq` | 44 | 52 | 59 | 63 | 66 |
| `size`, alpha 0.8 | 42 | 52 | 56 | 59 | 61 |
| `bfs` | 38 | 42 | 48 | 57 | 61 |

- **Little room at 256 calls.** All policies in all settings together solve 75. The network solves 4 theorems that `freq_size` does not, and misses 2 that it does; against `linear` it is 3 and 1. With such numbers on 240 theorems, G3b (against `freq_size`) and G5 (against `linear`) are expected to fail. At 64 calls the best value for `freq_size` is 66 with another alpha, but alpha is chosen at 256 calls.
- **Inputs of the network** (policy and value loss on validation states): 0.363 and 1.108 with all inputs, 0.420 and 1.429 without the goal, 0.383 and 1.118 with the definitions of another state. The network uses the goal, and the equations of the functions very little.
- **Data.** 895 theories with at least 2 functions, 1,592 skeletons, 1,523 of 2,632 training theorems proved, 30,036 training states, `uniform` 0.50. All counts of the audit are 0 after the 2 states of D16 were removed.
- **Duration.** Stage `data` took 17.4 minutes at load 4 to 6, training 9 minutes (0.5 s per step at load 2), tuning of the network 1.7 minutes.
- **Projection.** `calibrate` for the CPU profile with 2 workers at load 1.3 to 1.8: 73.8 minutes with 1,500 training theories and 2,114 steps (data 25.2, training 18.0, tuning 3.5, test by calls 9.1, test by time 11.3, check 6.7). With 4 workers see the next section.

## Registered run

Seed 2026, 3,000 training theories, three trainings of 3,000 steps, 4 workers on 4 cores without other load.

- **Data.** 9,145 functions and 4,166 skeletons in training, 4,397 of 7,733 training theorems proved, 87,896 training states, of which 7 exceed the token limits. All 11 counts of the audit are 0. One training theory was left out because Lean gave no answer within the limit for loading it.
- **Validation at 256 calls,** 100 theorems: `uniform` 0.46, `bfs` 0.58, `freq` 0.67, `size` 0.57, `freq_size` 0.70, `linear` 0.72, network 0.72 (217 of 300 over the three trainings, lambda 0.1).
- **Duration.** 99.5 minutes: calibration 2, data 26, training 50, tuning 8, test 10, final check 3. `calibrate` had projected 86 minutes.
- **Lean.** 3,306 closed searches, none refused; 500 sampled steps, none refused.
