# Security & Formal Soundness Policy

## Supported Versions

Project Cartesian is in active pre-1.0 research development. Security and formal soundness fixes are applied directly to the `main` branch and latest alpha release:

| Version | Supported |
| :--- | :---: |
| `main` / `0.1.x-alpha` | Yes |

---

## Scope: Security & Mathematical Soundness

In addition to traditional systems security vulnerabilities, **Project Cartesian treats mathematical and formal soundness failures in its Trusted Computing Base (TCB) as high-severity issues**:

1. **Systems & Memory Safety (`Abscissa`, `Ordinate`, `Applicate`, `Spissitude`, `implicate-rt`):**
   - Out-of-bounds memory access or undefined behavior across the Rust $\leftrightarrow$ C++23 `extern "C"` SSA Tape FFI boundary (`CartesianTapeView`).
   - Malformed `.ctsn` binary weight files triggering buffer overflows, integer overflows, or out-of-bounds reads in `engines/implicate-rt/`.
   - Denial-of-service or unbounded recursion in `Abscissa`'s expression parser or `Ordinate`'s interval quadtree.
2. **Formal Proof & Certification Soundness (`Axioma`, Lean 4.37.1):**
   - Any bypass allowing `axioma-check` to accept an invalid or denotationally unsound rewrite certificate.
   - Any hidden `sorry`, `admit`, `implemented_by`, or unsound custom axiom introduced into `engines/axioma/Axioma/`.
   - Any false-negative tile prune in `Ordinate`'s certified interval plotter (`ProvedPositive`/`ProvedNegative` erroneously discarding a real root).
3. **AI Provenance Integrity (`Implicate`):**
   - Any accidental inclusion of pretrained weights, unverified external data, or secret/token leakage in Colab notebooks or Drive sync helpers.

---

## Reporting a Vulnerability or Soundness Bug

Please **do not** disclose exploitable memory-safety vulnerabilities publicly in an unpatched issue. Instead:

1. Use **GitHub Private Vulnerability Reporting** under the **Security** tab of `DuhItzAniket/Cartesian` (preferred), or open a minimal tracking issue requesting a private channel if private advisories are unavailable.
2. Include:
   - Affected axis / file path (`engines/...`, `research-ai/...`, `studio/...`).
   - Minimal reproducible input (expression string, `.ctsn` header/fixture, rewrite certificate, or C++/Rust/Lean snippet).
   - Expected vs. observed behavior (or Lean 4 kernel counterexample).

We aim to acknowledge reports within **72 hours**, confirm reproduction within **7 days**, and ship a verified fix accompanied by a permanent regression test in CI.
