# Contributing to Project Cartesian

Thank you for your interest in contributing to **Project Cartesian**! Because Cartesian spans four languages (**Rust**, **C++23**, **Lean 4.37.1**, and **Python**) and enforces strict mathematical soundness and scientific provenance invariants, please review the guidelines below before opening a Pull Request.

---

## 1. Non-Negotiable Engineering & Scientific Invariants

1. **Lean 4 Zero-`sorry` Policy (`engines/axioma/`):**
   - Every theorem in `engines/axioma/Axioma/` must compile cleanly under `leanprover/lean4:v4.37.1` with **zero `sorry`**, **zero `admit`**, and **zero unsound custom axioms**.
   - CI automatically fails if any `sorry` appears in library code.
2. **Rust $\leftrightarrow$ C++23 Zero-Copy ABI Parity:**
   - Any modification to `CartesianOpCode`, `CartesianInstr`, or `CartesianTapeView` must update both `engines/abscissa/src/ffi_abi.rs` and `engines/applicate/include/cartesian/abi.hpp` simultaneously so compile-time size/layout assertions pass on both sides.
3. **Zero-Warning Native Builds (`C++23` & `Rust`):**
   - C++23 headers and sources (`engines/applicate/`, `engines/spissitude/`, `engines/implicate-rt/`) must compile with **zero warnings** under `-std=c++23 -Wall -Wextra -Wpedantic`.
   - Use always-active runtime checks (`require`) in C++ test suites so Release builds (`-DNDEBUG`) never strip numerical invariant checks.
   - Rust crates (`engines/abscissa/`, `engines/ordinate/`, `engines/cartesian-cli/`) must pass `cargo check --workspace --all-targets` and `cargo test --workspace` with zero warnings.
4. **100% From-Scratch AI Provenance (`research-ai/` & `engines/implicate-rt/`):**
   - **Zero pretrained weights** (`pretrained_weights: null`) and **zero scraped external corpora** are permitted in `Implicate`. All training data must be deterministically generated and verified by Cartesian's native engines or synthetic verification factories.
   - Keep GitHub lightweight: never commit large datasets, checkpoints, or binary weights—store heavy artifacts in Google Drive (`/Cartesian/`, see `docs/DRIVE_VAULT.md`).
5. **Reproducible Empirical Claims:**
   - Every metric added to `paper/cartesian_paper.tex`, `docs/RESEARCH_LOG.md`, or `README.md` must trace directly to a deterministic benchmark command and checked-in JSON artifact in `benchmarks/results/`.

---

## 2. Development & Verification Workflow

1. Fork or branch from `main` using a descriptive branch name:
   - `feat/<axis>-<topic>` (new engine/kernel/model capabilities)
   - `proof/<axioma-module>` (Lean 4 formalizations)
   - `fix/<component>-<bug>` (bug fixes)
   - `docs/<topic>` (ADRs, paper updates, roadmap)
2. Run the full polyglot verification suite locally before opening a PR:
   ```bash
   ./scripts/verify_all.sh
   ```
3. Run targeted checks for the subsystem(s) you modified:
   - **C++23:** `cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j$(nproc) && ctest --test-dir build --output-on-failure`
   - **Lean 4:** `(cd engines/axioma && lake build)` and `rg '\b(sorry|admit)\b' engines/axioma/Axioma/ engines/axioma/Main.lean` (must return 0 matches)
   - **Rust:** `cargo test --workspace && cargo run -p cartesian-cli`
   - **Python / AI:** `python3 -m py_compile research-ai/cartesian_ai/*.py`, `python3 research-ai/cartesian_ai/tokenizer.py`, `data_factory.py --smoke-test`, `pde_data.py --smoke-test`, `export_native.py --self-test`, `eval_closed_loop.py`
   - **Studio:** `node --check studio/app.js`
   - **Figures:** `python3 benchmarks/generate_figures.py`
4. Open an atomic Pull Request using `.github/PULL_REQUEST_TEMPLATE.md` and wait for all 4 GitHub Actions CI jobs (`cpp23-physics`, `lean4-axioma`, `rust-polyglot`, `python-implicate`) to pass.

---

## 3. Architecture Decision Records (ADRs)

Significant cross-axis design changes (new ABI opcodes, `.ctsn` binary format revisions, new Lean 4 semantic domains, or new `CartesiaNet` modalities) should include a concise ADR under `docs/ADRS/` following the format of `ADR-001` through `ADR-005`.
