# Artifact Evaluation & Reproducibility Checklist (ACM / NeurIPS / POPL)

This checklist maps every formal theorem, systems claim, and empirical benchmark table in `paper/cartesian_paper.tex` to exact source files, deterministic commands, and JSON artifacts in Project Cartesian (`DuhItzAniket/Cartesian`).

---

## 1. Environment & Tooling Requirements

| Component | Version / Standard | Verification Command |
| :--- | :--- | :--- |
| Rust Toolchain | Stable (`cargo`, `rustc`, edition 2024/2021 workspace) | `cargo --version` |
| C++ Compiler & Build | C++23 (`g++ >= 13` or `clang++ >= 17`) + CMake `>= 3.20` | `cmake --version && c++ --version` |
| Lean 4 Proof Kernel | `leanprover/lean4:v4.37.1` (`engines/axioma/lean-toolchain`) | `lake --version && lean --version` |
| Python Research Stack | Python `>= 3.10` (pure-Python core; optional NumPy & PyTorch `>= 2.2` for GPU Colab) | `python3 --version` |
| Studio Prototype | Zero-dependency HTML5/CSS3/ES2022 Canvas (`node --check` optional for syntax lint) | `node --check studio/app.js` |

---

## 2. Single-Command Core Verification

```bash
./scripts/verify_all.sh
```

Executes:
1. CMake Release build & CTest for C++23 engines (`Applicate`, `Spissitude`, `implicate-rt`).
2. `lake build` in `engines/axioma` compiling the Lean 4.37.1 trusted kernel (`axioma-check`).
3. `cargo test --workspace` and `cargo run -p cartesian-cli` verifying all axes end-to-end.
4. Python tokenizer & from-scratch spec sanity checks in `research-ai/`.

---

## 3. Formal Theorem Traceability (`Axioma`, Lean 4.37.1 — Zero `sorry`s)

Audit zero `sorry` / `admit` across all library proofs:
```bash
rg '\b(sorry|admit)\b' engines/axioma/Axioma/ engines/axioma/Main.lean
# Expected: exit code 1 (0 matches)
(cd engines/axioma && lake build)
```

| Paper Theorem / Claim | Lean 4 File | Exact Lean Declaration(s) |
| :--- | :--- | :--- |
| Algebraic root rewrite soundness (22 rules) | `engines/axioma/Axioma/RewriteRules.lean` | `Axioma.checkRootRule_sound` |
| Subterm path lifting soundness | `engines/axioma/Axioma/CertChecker.lean` | `Axioma.checkStepAtPath_sound` |
| End-to-end rewrite chain translation validation | `engines/axioma/Axioma/CertChecker.lean` | `Axioma.verifyChain_sound` |
| Certified interval addition, subtraction, negation | `engines/axioma/Axioma/Interval.lean` | `IInterval.add_sound`, `IInterval.sub_sound`, `IInterval.neg_sound` |
| Certified interval multiplication (4-corner min/max) | `engines/axioma/Axioma/Interval.lean` | `IInterval.mul_sound` |
| Fundamental Certified Plotting zero-exclusion | `engines/axioma/Axioma/Interval.lean` | `IInterval.zero_excluded_sound` |
| SI dimensional homogeneity identities | `engines/axioma/Axioma/Physics.lean` | `momentum_times_velocity_is_energy`, `force_times_length_is_energy`, `energy_times_time_is_action` |
| Discrete $n$-step & composed invariant conservation | `engines/axioma/Axioma/Physics.lean` | `invariant_preserved_n_steps`, `invariant_preserved_comp_n_steps` |
| Time-reversal involution conjugacy & exact return | `engines/axioma/Axioma/Physics.lean` | `involution_conjugates_repeat_sandwich`, `time_reversal_exact_return`, `leapfrogStep_exact_time_reversal` |
| Discrete Liouville symplectic 2-form preservation | `engines/axioma/Axioma/Physics.lean` | `kickMap_preserves_symplecticForm`, `driftMap_preserves_symplecticForm`, `leapfrogStep_n_preserves_symplecticForm` |
| 2D quadratic form & 4D Euclidean/Minkowski $P, T, PT$ invariance | `engines/axioma/Axioma/Physics.lean` | `minkowskiNormSq_invariant_parity`, `minkowskiNormSq_invariant_timeReversal`, `minkowskiNormSq_invariant_parityTime`, `minkowskiDot_invariant_*`, `euclideanNormSq4D_invariant_*` |

---

## 4. Empirical Table & Benchmark Traceability

Every number reported in Section 6 of `paper/cartesian_paper.tex` is generated directly by executing the deterministic benchmark binaries/scripts below:

| Paper Table | Benchmark Command | Output Artifact |
| :--- | :--- | :--- |
| **Table 1:** E-Graph Interval Tightening + Lean 4 Certificate Replay + Quadtree Ablation | `cargo run --release -p cartesian-cli --bin cartesian_bench` | `benchmarks/results/rust_and_lean_benchmarks.json` |
| **Table 2:** Fidget Spatial Tape Specialization & Bidirectional LM Direct Manipulation + SSA Tape / Dataset Throughput | `cargo run --release -p cartesian-cli --bin cartesian_bench` | `benchmarks/results/rust_and_lean_benchmarks.json` |
| **Table 3:** Symplectic Convergence Ablation (Euler vs. Verlet vs. RK4 vs. Yoshida-4 across $\Delta t$) | `./build/engines/applicate/bench_physics` | `benchmarks/results/cpp_physics_benchmarks.json` |
| **Table 4:** 2D Klein–Gordon PDE, Unitary Quantum SSFM, Schwarzschild GR Geodesics & Hénon–Heiles Chaos/Lyapunov | `./build/engines/applicate/bench_physics` & `ctest --test-dir build --output-on-failure` | `benchmarks/results/cpp_physics_benchmarks.json` |
| **Table 5:** $O(1)$ Grammar-Masking Ablation, 292-Token Efficiency, Synthetic Factory Throughput & Native C++23 `.ctsn` Runtime | `python3 research-ai/cartesian_ai/bench_ai.py` & `ctest --test-dir build -R implicate_rt_suite` | `benchmarks/results/implicate_ablation.json` |

---

## 5. Additional Reproducibility & Provenance Checks

- **Zero Pretrained Weights Audit:** Confirm `pretrained_weights: null` in `research-ai/configs/implicate_v0_nano.yaml` and `train.py` (`--dry-run` verifies random initialization and 100% grammar-masked validity).
- **Cross-Language `.ctsn` Parity:** Run `python3 research-ai/cartesian_ai/export_native.py --self-test` and `ctest --test-dir build -R implicate_rt_suite --output-on-failure`.
- **Synthetic Data Factory Verification:**
  - `python3 research-ai/cartesian_ai/data_factory.py --smoke-test`
  - `python3 research-ai/cartesian_ai/pde_data.py --smoke-test`
- **Google Drive Storage Vault (`/Cartesian/`, Folder ID `1ZOnzgUAOw-AEErVlasBLVEhR6a5zNPS-`):**
  - Colab notebooks: `00_cartesian_colab_bootstrap.ipynb`, `01_train_implicate_nano.ipynb` (`1h7hYNTvfFtbe3TMBi-uHSgrwHOrhwini`), `02_train_implicate_physics_pde.ipynb` (`1pSUi7-g9qWF5Nqb13flqmwJR7Nfy350-`).
  - Starter verified dataset: `/Cartesian/datasets/math_symbolic_v0_5k/` (Folder ID `1-DsfpZvI4ItecrVz897HpPDK8Y0uyCon`, 5 compressed shards + SHA-256 `manifest.json` `1rkgG8NjoYlKV5Q_oWMIMJ8yoAAlFgGWs`).
- **Continuous Integration Parity:** All 4 GitHub Actions jobs (`cpp23-physics`, `lean4-axioma`, `rust-polyglot`, `python-implicate`) in `.github/workflows/ci.yml` verify the full polyglot stack on every PR and push to `main`.
