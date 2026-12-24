# Contributing to Project Cartesian

Project Cartesian spans four languages (**Rust**, **C++23**, **Lean 4.37.1**, and **Python**) and maintains strict mathematical soundness and reproducibility invariants. Please verify the checklist below before opening a Pull Request.

---

## 1. Engineering and Soundness Invariants

1. **Lean 4 Zero-`sorry` Policy (`engines/axioma/`):**
   - Every theorem in `engines/axioma/Axioma/` must compile cleanly under `leanprover/lean4:v4.37.1` with zero `sorry`, zero `admit`, and zero unsound custom axioms.
   - CI rejects any PR introducing `sorry` in library code.
2. **Rust $\leftrightarrow$ C++23 Zero-Copy ABI Parity:**
   - Any change to `CartesianOpCode`, `CartesianInstr`, or `CartesianTapeView` must update both `engines/abscissa/src/ffi_abi.rs` and `engines/applicate/include/cartesian/abi.hpp` simultaneously so compile-time size and layout assertions pass on both sides.
3. **Zero-Warning Native Builds (`C++23` and `Rust`):**
   - C++23 headers and sources (`engines/applicate/`, `engines/spissitude/`, `engines/implicate-rt/`) must compile with zero warnings under `-std=c++23 -Wall -Wextra -Wpedantic`.
   - Use always-active runtime checks (`require`) in C++ test suites so Release builds (`-DNDEBUG`) do not strip numerical invariant checks.
   - Rust crates (`engines/abscissa/`, `engines/ordinate/`, `engines/cartesian-cli/`) must pass `cargo check --workspace --all-targets` and `cargo test --workspace` with zero warnings.
4. **Synthetic Training Data Provenance (`research-ai/` and `engines/implicate-rt/`):**
   - `CartesiaNet` models are trained tabula rasa (`pretrained_weights: null`) on deterministically generated, engine-verified synthetic corpora rather than external scraped datasets.
   - Keep GitHub lightweight: do not commit large datasets, checkpoints, or binary weight files; store heavy artifacts in Google Drive (`/Cartesian/`, see `docs/DRIVE_VAULT.md`).
5. **Reproducible Empirical Claims:**
   - Every numerical metric reported in `paper/cartesian_paper.tex`, `docs/RESEARCH_LOG.md`, or `README.md` must trace directly to a deterministic benchmark command and checked-in JSON artifact in `benchmarks/results/`.

---

## 2. Development and Verification Workflow

1. Branch from `main` using a descriptive prefix:
   - `feat/<axis>-<topic>` (new engine, solver, or model capability)
   - `proof/<axioma-module>` (Lean 4 formalizations)
   - `fix/<component>-<bug>` (bug fixes)
   - `docs/<topic>` (ADRs, manuscript updates, roadmap)
2. Run the full polyglot verification suite locally before opening a PR:
   ```bash
   ./scripts/verify_all.sh
   ```
3. Run targeted checks for modified subsystems:
   - **C++23:** `cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j$(nproc) && ctest --test-dir build --output-on-failure`
   - **Lean 4:** `(cd engines/axioma && lake build)` and `rg '\b(sorry|admit)\b' engines/axioma/Axioma/ engines/axioma/Main.lean` (must return 0 matches)
   - **Rust:** `cargo test --workspace && cargo run -p cartesian-cli`
   - **Python:** `python3 -m py_compile research-ai/cartesian_ai/*.py`, `python3 research-ai/cartesian_ai/tokenizer.py`, `data_factory.py --smoke-test`, `pde_data.py --smoke-test`, `export_native.py --self-test`, `eval_closed_loop.py`
   - **Studio:** `node --check studio/app.js`
   - **Figures:** `python3 benchmarks/generate_figures.py`
4. Open an atomic Pull Request using `.github/PULL_REQUEST_TEMPLATE.md` and confirm all four GitHub Actions CI jobs (`cpp23-physics`, `lean4-axioma`, `rust-polyglot`, `python-implicate`) pass.

---

## 3. Architecture Decision Records (ADRs)

Cross-axis architectural changes (new ABI opcodes, `.ctsn` binary format revisions, new Lean 4 semantic domains, or new `CartesiaNet` modalities) should include a concise ADR under `docs/ADRS/` following `ADR-001` through `ADR-005`.
