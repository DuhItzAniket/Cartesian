# ADR-008: Phase 7 prover: inductive theorems, search, and proofs checked by the kernel

- **Status:** Accepted. Implemented. The registered experiment was run once on 2026-12-27: five gates passed, three failed.
- **Date:** 2026-12-27
- **Axes:** Implicate, Axioma
- **Key files:** `research-ai/cartesian_ai/prover/`, `engines/axioma/Prover/`, `engines/axioma/ProofAudit.lean`, `benchmarks/prover_v1/`
- **Replaces:** the prover part of [ADR-005](ADR-005-from-scratch-implicate-cartesianet.md)

---

## 1. Context

Phase 7 was announced as a neural prover with a benchmark called MiniF2F-Cartesian. The benchmark consists of 24 obligations with hand-written candidate proofs that are sent to Lean. No model proposes anything, and no miniF2F problem is contained. The planned network with 64.8 million parameters was never trained. The published rates are withdrawn; the program remains as a replay test of certificates and proofs.

A real experiment needs a domain in which

- theorems can be generated in any number with known origin;
- search is not trivial, but a small network has a chance on the available hardware;
- Lean can check every proof cheaply;
- strong competitors without a network exist.

## 2. Decision

1. **Domain:** equations about structurally recursive first-order functions on natural numbers, Booleans, lists and binary trees. Each theory has its own generated functions, so the content cannot be learned by heart.
2. **Actions from a fixed list** (induction, cases, rewriting, unfolding, congruence) instead of generated tactic text. All methods share engine, search and budget. Only the ranking of actions and the estimate of the remaining proof differ.
3. **Search in Python, truth in Lean.** The search works on its own copy of the goal. A theorem counts only after Lean has accepted a complete script, and after a separate final check of statement, axioms and kernel replay.
4. **Split by definition.** All functions of the main test tier are withheld from training, as syntax and as behaviour. An external set of 70 problems is reported separately.
5. **Competitors:** five simple search policies, a linear model, three ablations of the network, and Lean's automation including a script for induction.
6. **Protocol registered before training,** with gates, budgets and hashes of the test tiers. The test is run once. A gate that fails is published as failed.

The method is described in [METHODS.md, section 17](../METHODS.md#17-inductive-prover-phase-7).

## 3. Alternatives considered

1. **Rewriting with the 28 algebraic rules.** Cheap, but a fixed normalisation procedure solves these goals. A network could only save steps.
2. **Free generation of Lean tactics.** Closer to published provers, but it needs a large set of definitions and lemmas, far more computation and a language model of another size.
3. **miniF2F or another competition set.** Out of reach for a model of this size trained from random weights. Reporting on it would invite a wrong comparison.
4. **Running every search step in Lean.** Removes the Python copy of the goal, but costs much more time per step. A sample of steps is checked in Lean instead.

## 4. Consequences

- An error in the engine can lose proofs but cannot add one.
- The claim is limited to this domain, these actions and these budgets.
- With 240 theorems in the main tier, differences below about nine percentage points may go unnoticed.
- In the first pilot corpus the best simple policy, `freq_size`, solved more than the 80 % that the protocol allows on validation. The statements were made longer before registration; the gates were not changed.
- Pilot runs on validation theorems after this change showed that the best simple policy still leaves little room at the larger budget. They suggested that gates G3b and G5 would fail. G3b passed and G5 failed.
- The leakage audit stopped the first build of the registered corpus, before registration and training. The rule that compares shapes of statements was corrected.
- The number of trainings was raised from one to three, and the limit of the run to 300 minutes, before registration.
- Deviations from the specification are recorded with their reasons in `research-ai/cartesian_ai/prover/DEVIATIONS.md`.
- The larger configurations for a GPU have not been trained.

## 5. Result

Shares of the 240 theorems about functions that do not occur in training:

| Method | 64 steps | 256 steps |
|---|---|---|
| network, mean of three trainings | <!--claim prover.c_defs.64.neural-->56.2 %<!--/claim--> | <!--claim prover.c_defs.256.neural-->62.1 %<!--/claim--> |
| linear model | <!--claim prover.c_defs.64.linear-->57.9 %<!--/claim--> | <!--claim prover.c_defs.256.linear-->63.3 %<!--/claim--> |
| `freq_size`, the best simple policy | <!--claim prover.c_defs.64.freq_size-->53.3 %<!--/claim--> | <!--claim prover.c_defs.256.freq_size-->59.2 %<!--/claim--> |

- **Passed:** soundness (G0), leakage (G1), difficulty (G2), and a lead over each of the five simple policies at both budgets (G3a, G3b). The lead over `freq_size` is about 3 % of the theorems, with lower bounds of <!--claim prover.c_defs.64.vs_freq_size.low-->0.3 %<!--/claim--> and <!--claim prover.c_defs.256.vs_freq_size.low-->0.6 %<!--/claim-->. The exact McNemar test does not confirm it at 64 steps (p = <!--claim prover.c_defs.64.vs_freq_size.p-->0.11<!--/claim-->).
- **Failed:** the benefit of seeing the goal (G4), the lead over the linear model (G5), and the lead at equal time (G6, <!--claim prover.c_defs.4s.neural-->60 %<!--/claim--> against <!--claim prover.c_defs.4s.freq_size-->61 %<!--/claim--> at 4 s).
- **External problems,** a secondary tier without a gate: network <!--claim prover.d_tip.256.neural-->73 %<!--/claim-->, linear model <!--claim prover.d_tip.256.linear-->66 %<!--/claim-->, `freq_size` <!--claim prover.d_tip.256.freq_size-->54 %<!--/claim--> of 70 problems within 256 steps. This is one uncorrected comparison among several, and a hint only.

## 6. What follows from the result

1. The design stays: untrusted search, Lean as judge, registered tests. No proof was refused by Lean, and no false statement was proved.
2. The linear model is the reference for every later network. It is as good on the primary tier and simpler.
3. Whether a network generalises better than the linear model to problems from another source is an open question. It needs a new registration with problems that have not been searched.
4. The larger networks are not justified by this result alone. Notebook 08 remains prepared, with the linear model among its competitors.

All tables are in [RESULTS.md](../RESULTS.md#inductive-prover).
