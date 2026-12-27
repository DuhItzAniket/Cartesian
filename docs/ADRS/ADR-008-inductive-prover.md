# ADR-008: Phase 7 prover: inductive theorems, search, and proofs checked by the kernel

- **Status:** Accepted. Implemented; the registered experiment has not been evaluated yet.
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
5. **Competitors:** five rankings without a network, a linear model, three ablations of the network, and Lean's automation including a script for induction.
6. **Protocol registered before training,** with gates, budgets and hashes of the test tiers. The test is run once. If the gates fail, the result is published as negative.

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
- In the first pilot corpus the best ranking without a network solved more than the 80 % that the protocol allows on validation. The statements were made longer before registration; the gates were not changed.
- Pilot runs on validation theorems after this change showed that the best ranking without a network still leaves little room at the larger budget.
- Deviations from the specification are recorded with their reasons in `research-ai/cartesian_ai/prover/DEVIATIONS.md`.
- The larger configurations for a GPU have not been trained.

**Result.** PENDING-PROVER-RESULT
