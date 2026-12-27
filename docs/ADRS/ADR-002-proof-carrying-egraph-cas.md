# ADR-002: Proof-Carrying E-Graph CAS with Lean 4 Kernel Translation Validation

- **Status:** Accepted (Core implemented in `716ab06`, expanded in Wave 1–2)
- **Date:** 2026-12-24
- **Axes:** `Abscissa` (Axis 1), `Axioma` (Axis 5)
- **Key Files:** `engines/abscissa/src/egraph.rs`, `engines/axioma/Axioma/{Expr.lean, RewriteRules.lean, CertChecker.lean}`, `engines/axioma/Main.lean`

> Sections 1 to 4 record the decision as it was made on 2026-12-24. Section 5 states what was built. Where they differ, section 5 is correct.

---

## 1. Context

Traditional Computer Algebra Systems (Mathematica, SymPy, Maxima) rely on monolithic, untrusted term-rewriting heuristics. Subtle soundness bugs—such as cancelling $x/x \to 1$ at $x=0$, dropping branch-cut sign conditions, or misapplying associative/distributive transformations—silently corrupt downstream numerical physics and implicit curve plots. Moreover, standard CAS simplification minimizes syntactic node count, which often *worsens* interval arithmetic overestimation (the **dependency problem**, e.g. expanding $x(y+z) \to xy + xz$ doubles occurrences of $x$).

Conversely, performing full equality saturation directly inside an interactive theorem prover (Lean 4) is orders of magnitude slower than native Rust and complicates interactive 60 FPS workflows.

---

## 2. Decision

We decouple **untrusted fast search** (`Abscissa` in Rust) from **minimal trusted verification** (`Axioma` in Lean 4) using **translation-validated proof-carrying rewrite certificates**:

1. **Interval-Tightening E-Graph Saturation (`Abscissa`):**
   - `engines/abscissa/src/egraph.rs` saturates an E-graph over a fixed, explicitly named rule table (`RuleId` — 22 core algebraic rules in Phase 1: `add_zero_r`, `add_zero_l`, `sub_zero_r`, `sub_self`, `mul_one_r`, `mul_one_l`, `mul_zero_r`, `mul_zero_l`, `add_comm`, `mul_comm`, `add_assoc`, `mul_assoc`, `distrib_l`, `distrib_r`, `neg_neg`, `sub_def`, `add_neg_self`, `pow_one`, `pow_two_sq`, `sq_def`, `add_same`, `const_fold`).
   - Extraction supports selectable cost models: `CostModel::AstSize` and `CostModel::IntervalTight`, where `IntervalTight` penalizes repeated variable occurrences to systematically factor expressions (e.g., $xy + xz \to x(y+z)$) and eliminate redundant terms before interval evaluation.
   - Alongside the extracted optimum $e_{\text{opt}}$, `Abscissa` extracts a concrete witness chain of rewrite steps `(rule_id, direction, subterm_path, before, after)` serialized in a line-oriented wire format (`cert.to_axioma_format()`).

2. **Verified Reflection Checker (`Axioma`, Lean 4.37.1):**
   - `Axioma/RewriteRules.lean` defines an exact 1-to-1 `RuleId` inductive type, computable root checker `checkRootRule : RuleId -> AExpr -> AExpr -> Bool`, and proves `theorem checkRootRule_sound` with **zero `sorry`s**.
   - `Axioma/CertChecker.lean` lifts root checks to arbitrary AST subterm paths (`checkStepAtPath` + `checkStepAtPath_sound`) and full chains (`verifyChain` + `verifyChain_sound`):
     $$\texttt{verifyChain}\; e_{\text{orig}}\; e_{\text{opt}}\; \text{steps} = \texttt{true} \implies \forall \rho,\; \llbracket e_{\text{orig}} \rrbracket_\rho = \llbracket e_{\text{opt}} \rrbracket_\rho.$$
   - The compiled executable `axioma-check` replays the certificate in milliseconds and acts as an independent Trusted Computing Base (TCB) gate.

---

## 3. Alternatives Considered

1. **Trust Rust E-Graph directly (like standard `egg`):** Fast, but leaves the entire equality-saturation engine, union-find, pattern matcher, and extraction logic inside the TCB.
2. **Generate Lean 4 tactic scripts per rewrite and invoke Lean elaborator at runtime:** Requires full Lean elaboration/type-checking startup latency (~seconds) per expression, unsuitable for interactive mathematics. Computational reflection (`verifyChain_sound`) compiles once and validates certificates in low milliseconds.
3. **Full Mathlib real-field formalization immediately:** Adds gigabytes of build overhead (`oleans`) to CI. Starting with a self-contained zero-dependency Lean 4.37.1 `Axioma` kernel keeps CI under 25 seconds while preserving clean extensibility to Mathlib/Pantograph in Stage IV.

---

## 4. Consequences

- **Positive:** Bugs in `Abscissa`'s E-graph search, union-find, or cost extraction can never produce an accepted unsound simplification—`axioma-check` rejects any invalid step; CI strictly enforces zero `sorry`s across `engines/axioma/Axioma/`.
- **Negative / Risks:** Adding a new rewrite rule to `Abscissa` requires adding the matching `RuleId` case and Lean soundness proof in `Axioma/RewriteRules.lean`; current Phase 1 integer-ring semantics (`AExpr.eval : (String -> Int) -> Int`) must be extended with domain-guarded rational/real guards for division and transcendentals in subsequent stages.
- **Mitigation:** `RuleId.ofName?` fails closed on unknown rules, preventing silent bypasses when Rust adds experimental rules before Lean proofs are written.

---

## 5. Status and consequences as built (2026-12-27)

The decision stands: untrusted search in Rust, checking in Lean. Method and theorem are in [METHODS.md, section 2](../METHODS.md#2-rewriting-with-certificates).

**Changes**

- **Rules.** There are 28 rules, not 22. Rust and Lean use the same names in the same order, and a test compares them.
- **Semantics.** The Lean semantics is no longer restricted to integers. It covers every field of characteristic zero, exact values of all finite doubles, and arbitrary interpretations of `sin`, `cos`, `exp`, `ln`, `sqrt`, `abs`, `div`, `min`, `max` and general powers.
- **Search.** The first version was a breadth-first search over whole expressions. It was replaced by an e-graph with congruence closure and proof extraction.
- **Constant folding** is applied only if the floating-point result is exact. The first version could fold with rounding.
- **Format.** The checker accepts exactly one spelling of a certificate, apart from additional spaces inside expressions and empty lines at the end, and reports malformed input separately from rejected input. A batch mode checks many certificates in one process.

**Consequences**

- A fault in the search cannot lead to an accepted false certificate, given the trusted parts listed in [ARCHITECTURE.md, section 11](../ARCHITECTURE.md#11-what-has-to-be-trusted): the Lean kernel, compiler and runtime, and the input code of the checker.
- The certificate states equality in exact arithmetic wherever both sides are defined. It does not cover floating-point evaluation, and it does not preserve where an expression is defined.
- The factored form is not optimal in general, and fewer occurrences of a variable do not always narrow an interval.
- The Lean library depends on the axioms `propext`, `Classical.choice` and `Quot.sound`. It is not free of axioms and not constructive.

**Not done.** Rules for trigonometric, exponential and logarithmic functions; a published corpus of certificates.

**Gate of 5 ms median checking time.** Met on 27 December 2026 for 12 hand-picked certificates: 3.2 ms, with the start of the checker (`benchmarks/results/rust_and_lean_benchmarks.json`).

**Prior work.** The scheme of an untrusted search with a checked result is translation validation (Pnueli, Siegel and Singerman 1998). Checking results of an e-graph search in Lean is described by Rossel et al. (2026, doi:10.1145/3776667).
