# Prover benchmark, version 1

This directory holds the registered protocol and the evaluation tiers of the inductive prover. `python -m cartesian_ai.prover.pipeline --profile cpu` writes all files except the notice of the external problems in its stage `data`, before the network is trained. They are committed before training starts and do not change afterwards. If they are missing, the test has not been registered and no result exists.

| File | Content |
|---|---|
| `prereg.json` | protocol (gates, budgets, methods, seeds, tuning rule, statistics), hash and size of each tier, configuration of the corpus, theorems of the comparison by time, validation rates of the baselines |
| `frozen/<tier>.jsonl` | one theory per line: functions with their equations, given lemmas with proofs, theorems |
| `counterexamples.json` | for each conjecture of `F_false`, values that refute it |
| `MANIFEST.sha256` | hashes of the tiers and of the Lean files `Prelude.lean` and `Challenge_<n>.lean`, which are generated from them |
| `test_runs.jsonl` | one line per run on the test tiers |
| `TIP_LICENSE` | licence of the problems ported to tier `D_tip` |

The benchmark recomputes these hashes and refuses to run on the test tiers if one differs, if the directory has uncommitted changes, or if `frozen.json` of the run does not match its checkpoint, configuration and tuned values.
