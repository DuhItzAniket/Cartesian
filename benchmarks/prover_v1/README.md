# Prover benchmark, version 1

This directory holds the registered protocol and the evaluation tiers of the inductive prover. `python -m cartesian_ai.prover.pipeline --profile cpu` writes `prereg.json`, `frozen/`, `counterexamples.json` and `MANIFEST.sha256` in its stage `data`, before the network is trained. These files were committed (`c4fa9f6`) and pushed on 27 December 2026 at 08:31 UTC, before the training started, and do not change. `test_runs.jsonl` was added by the test.

The test was run once, on the same day. The result is in [`benchmarks/results/prover_cpu_1m.json`](../results/prover_cpu_1m.json) and is described in [docs/RESULTS.md](../../docs/RESULTS.md#inductive-prover): gates G0 to G3b passed; G4 (benefit of seeing the goal), G5 (better than a linear model) and G6 (better at equal time) failed.

| File | Content |
|---|---|
| `prereg.json` | protocol (gates, budgets, methods, seeds, tuning rule, statistics), hash and size of each tier, configuration of the corpus, theorems of the comparison by time, validation rates of the baselines |
| `frozen/<tier>.jsonl` | one theory per line: functions with their equations, given lemmas with proofs, theorems |
| `counterexamples.json` | for each conjecture of `F_false`, values that refute it |
| `MANIFEST.sha256` | hashes of the tiers and of the Lean files `Prelude.lean` and `Challenge_<n>.lean`, which are generated from them |
| `test_runs.jsonl` | one line per run on the test tiers |
| `TIP_LICENSE` | licence of the problems ported to tier `D_tip` |

The benchmark recomputes these hashes and refuses to run on the test tiers if one differs, if the directory has uncommitted changes, or if `frozen.json` of the run does not match its checkpoint, configuration and tuned values.

**Do not run the test again to improve a result.** The registered error levels hold for one run. A new question needs a new registration with other theorems in another directory. The reasons, and what can be checked without a new test, are in [docs/REPRODUCIBILITY.md, section 11](../../docs/REPRODUCIBILITY.md#11-inductive-prover).
