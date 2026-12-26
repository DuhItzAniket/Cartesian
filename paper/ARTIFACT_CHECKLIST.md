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
| Forward-Mode Dual-Number AD $\equiv$ Symbolic Differentiation & Higher-Order `diffN` | `engines/axioma/Axioma/Calculus.lean` | `dualEval_val_eq_eval`, `dualEval_der_eq_diff_eval`, `diff_add_eval`, `diff_mul_eval`, `diffN_preserves_isPoly`, `dualEval_der_diffN_eq` |
| Staggered Yee / Leapfrog Shadow Hamiltonian Conservation & Courant Positivity | `engines/axioma/Axioma/YeeFDTD.lean` | `yeeStep_n_preserves_shadowH`, `yeeStep_det_one`, `yeeShadowH_courant_decomposition`, `yeeShadowH_nonneg_of_courant`, `syncYeeStep_n_preserves_shadowH` |
| 4D $SO(4)$ Rotations, Hyperbolic Lorentz Boosts & Palindromic Time-Reversibility | `engines/axioma/Axioma/Relativity.lean` | `rot4_three_plane_preserves_euclideanNormSq`, `rot4XY_ZW_comm`, `lorentzBoost2D_preserves_minkowski`, `lorentzBoost4X_preserves_minkowski{NormSq,Dot}`, `compose_palindromic_reversible` |
| Multi-Stage Drift–Kick Jacobian & $n$-Step Yoshida-4 Symplectic Area Preservation | `engines/axioma/Axioma/Symplectic.lean` | `det2_mul`, `unit_det_preserves_omega`, `composeStages_det_one`, `yoshida4Mat_det_one`, `yoshida_n_steps_preserves_omega` (16 theorems; 38/38 Lake jobs, 28 verified rules in `RewriteRules.lean`) |

---

## 4. Empirical Table, Figure & Benchmark Traceability

Every number and plot reported in Section 6 of `paper/cartesian_paper.tex` is generated directly by executing `./scripts/reproduce_paper.sh` or the deterministic benchmark binaries/scripts below:

| Paper Table / Figure | Benchmark Command | Output Artifact |
| :--- | :--- | :--- |
| **Table 1 & Fig. 2 (left):** E-Graph Interval Tightening + Lean 4 Certificate Replay + Quadtree Ablation | `cargo run --release -p cartesian-cli --bin cartesian_bench` | `benchmarks/results/rust_and_lean_benchmarks.json`, `paper/figures/fig2_egraph_fidget_ablation.svg` |
| **Table 2 & Fig. 2 (right):** Fidget Spatial Tape Specialization, Bidirectional LM Direct Manipulation & SSA/Dataset Throughput | `cargo run --release -p cartesian-cli --bin cartesian_bench` | `benchmarks/results/rust_and_lean_benchmarks.json`, `paper/figures/fig2_egraph_fidget_ablation.svg` |
| **Table 3 & Fig. 1:** Symplectic Convergence Ablation (Euler vs. Verlet vs. RK4 vs. Yoshida-4 across $\Delta t$) | `./build/engines/applicate/bench_physics` | `benchmarks/results/cpp_physics_benchmarks.json`, `paper/figures/fig1_symplectic_convergence.svg` |
| **Table 4 & Fig. 3:** 2D Klein–Gordon PDE, Unitary Quantum SSFM, Schwarzschild Precession & Shapiro Time-Delay & Hénon–Heiles Chaos | `./build/engines/applicate/bench_physics`, `./build/engines/spissitude/bench_wave15_gr` | `benchmarks/results/{cpp_physics_benchmarks,wave15_formal_gr_sharding_bench}.json`, `paper/figures/fig3_gr_and_chaos.svg` |
| **Table 5 & Fig. 4:** $O(1)$ Grammar-Masking Ablation, 292-Token Efficiency, Synthetic Factory Throughput & Native C++23 `.ctsn` Runtime | `python3 research-ai/cartesian_ai/bench_ai.py` & `ctest --test-dir build -R implicate_rt_suite` | `benchmarks/results/implicate_ablation.json`, `paper/figures/fig4_implicate_grammar_ablation.svg` |
| **Table 6:** 24-Problem Held-Out `Cartesian-SR-Bench` Closed-Loop Grammar & LM Constant Recovery | `python3 research-ai/cartesian_ai/eval_closed_loop.py` | `benchmarks/cartesian_sr_bench.json`, `benchmarks/results/closed_loop_eval.json` |
| **Table 7 & Fig. 5:** 2D Maxwell Yee-FDTD, Rotating Kerr Frame-Dragging, 3D Marching Tetrahedra, DiffGeom/Complex Analysis, and 4-Stage L4 Scaling (`v0` → `v1` → `v2` → `physics-45m` 46.29M) | `./build/engines/applicate/bench_physics`, `cargo run --release -p cartesian-cli --bin cartesian_bench`, `python3 research-ai/cartesian_ai/pull_l4_results.py` | `benchmarks/results/{cpp_physics_benchmarks,rust_and_lean_benchmarks,l4_training_snapshot,l4_v1_200k_snapshot,l4_v2_300k_snapshot,l4_physics_45m_snapshot,l4_physics_45m_eval_report}.json`, `paper/figures/fig5_l4_training_and_em_kerr.svg` |
| **Table 8 & Fig. 6:** End-to-End Trained `CartesiaNet` (`v1`, `v2`, `physics-45m`) Neural+LM Ablations, 10.61× / 10.07× Bit-Exact C++23 KV-Cache, 4D Ana–Kata Polytopes, 2D Heat/Gray–Scott RD, Interval WGSL | `python3 research-ai/cartesian_ai/eval_neural_plus_lm.py`, `./build/engines/implicate-rt/test_implicate_rt --bench-kv ...`, `./build/engines/applicate/bench_wave10` | `benchmarks/results/{l4_v1_neural_lm_ablation,l4_v2_300k_neural_lm_ablation,l4_physics_45m_neural_lm_ablation,l4_v1_kvcache_bench,l4_v2_300k_kvcache_bench,wave10_physics_geometry_bench}.json`, `paper/figures/fig6_neural_lm_and_kvcache.svg` |
| **Table 9 & Fig. 7:** Rust Affine Arithmetic, 2D Navier–Stokes Taylor–Green, C++23 1T/4T INT8 KV-Cache & Beam (`35.28M` & `46.29M`), `MiniF2F-Cartesian` Live Lean 4 Prover | `./build/engines/applicate/bench_wave12`, `bench_affine`, `test_implicate_rt --bench-mt --threads 4 ...`, `lean_prover_bench.py` | `benchmarks/results/{wave12_affine_ns2d_bench,wave12_implicate_rt_prover_bench,l4_physics_45m_rt_bench,wave15_mt_int8_workstation_bench}.json`, `paper/figures/fig7_affine_ns2d_and_prover.svg` |
| **Table 10 & Fig. 8:** `Implicit-1K` (1,000 curves), 24-Regime PDEBench-OOD, AI Feynman-30 SR, Rust 10-Shard Exporter, Lean Proof Factory, and Standalone Workstation Bundle | `bench_implicit1k`, `bench_pdebench_ood`, `feynman_bench.py`, `lean_proof_factory.py --smoke-test`, `scripts/package_workstation.sh` | `benchmarks/results/{wave13_community_benchmarks,wave13_feynman_prover_workstation,wave15_formal_gr_sharding_bench,wave15_mt_int8_workstation_bench}.json`, `paper/figures/fig8_community_benchmarks_and_workstation.svg` |
| **All 8 Publication Vector Figures & Compiled PDF (`paper/figures/fig1..fig8*.svg`)** | `python3 benchmarks/generate_figures.py` & `./paper/build_pdf.sh --out-dir /tmp/cartesian_paper_v070` | 8 XML-validated SVGs, 20-page `cartesian_paper.pdf`, and `cartesian_arxiv_v070.tar.gz` |

---

## 5. Additional Reproducibility and Provenance Checks

- **Single-Command Paper Driver, PDF Builder & Workstation Packager:**
  - `./scripts/reproduce_paper.sh` verifies C++23 Release + CTest, Lean 4 (38/38 Lake jobs, 0 `sorry`s), Rust (31/31 tests + CLI + Affine + Implicit-1K), PDEBench-OOD, `bench_wave15_gr`, AI Feynman-30, Lean Proof Factory, 8/8 XML-valid SVGs, and `studio/server.py --self-test` without dirtying tracked JSONs.
  - `./paper/build_pdf.sh --out-dir /tmp/cartesian_paper_v070` builds the 20-page `cartesian_paper.pdf` and arXiv source bundle `cartesian_arxiv_v070.tar.gz` with 0 undefined citations or references.
  - `./scripts/package_workstation.sh --out-dir /tmp/cartesian_workstation_dist` builds the self-contained 2.30 MB `cartesian-workstation-v0.7.0-linux-x86_64.tar.gz` with SHA-256 `CHECKSUMS.txt`.
- **Synthetic Training Provenance:** Confirm `pretrained_weights: null` in `implicate_v0_nano.yaml`, `implicate_v0_l4.yaml`, `implicate_v1_l4_regularized.yaml`, `implicate_v2_l4_disambiguated.yaml`, `implicate_v1_physics_45m.yaml`, and `implicate_v2_prover_65m.yaml`.
- **Google Drive Storage Vault (`/Cartesian/`, Folder ID `1ZOnzgUAOw-AEErVlasBLVEhR6a5zNPS-`):**
  - Colab notebooks (`/Cartesian/notebooks/`): `00_cartesian_colab_bootstrap.ipynb`, `01_train_implicate_nano.ipynb` (`1h7hYNTvfFtbe3TMBi-uHSgrwHOrhwini`), `02_train_implicate_physics_pde.ipynb` (`1pSUi7-g9qWF5Nqb13flqmwJR7Nfy350-`), `03_l4_full_training_and_eval.ipynb` (`1CXlX0rzQb65S-qw-wsc9jY3j_X_GTYBl`), `04_l4_v1_scale_200k.ipynb` (`1LkSIJehNwfpSk_pjwLkr845Ty3zycvFg`), `05_l4_v2_disambiguated_300k.ipynb` (`1tmrpXxj6FKZPDUN43thMw401FxC8G-wN`), `06_l4_implicate_physics_45m.ipynb` (`1S9urZi9VUvpVNYZ9_ToztlMUBFhbODzs`), `07_l4_implicate_v2_prover_65m.ipynb` (`1W2ehrBRTSr8Y57bB2BLxT1pUQvvLAesc`).
  - Datasets (`/Cartesian/datasets/`): `math_symbolic_v0_5k/` (`1-DsfpZvI4ItecrVz897HpPDK8Y0uyCon`), `l4_multitask_v1/` (`1O_qyASbpnwWlnd4Jn4VBBu8SeBQCG83N`, 20 shards), `l4_multitask_v1_200k/` (`1fqsX_ZW_OFU-Y_MU_gnTfAVmTgrel-RX`, 40 shards), `l4_multitask_v2_disambiguated_300k/` (`1X6UwaHJqB1EnMqCPOgKz6G64_4wkknjF`, 60 shards), `l4_physics_v1_200k/` (`1_0rJZB_ikmQqy0ur_Lu1csAknRr7RTHq`, 40 shards).
  - Completed L4 Runs (`/Cartesian/runs/`):
    - `l4_implicate_v1/` (`1ZCQdqn2bGqU5CZr9WVslrOiVmJGJzbfx`): `best.pt`, `latest.pt`, `run_state.json`, `metrics.jsonl` (`14WZ0Y112kwCWNnIYZnHmuOqDnBtFiAhg`), `l4_eval_report.json` (`1oSVDB7OwD1gtiFWr8cAAc6l7BHxNXRpc`), `closed_loop_sr_bench_eval.json` (`1sv7YHWMHUye2MeNNfbRzfXEeWT6VRggO`).
    - `l4_implicate_v1_200k/` (`1MIYt0qd0TgbxerRoxPxyLLcvfGJ-uGkb`): `best.pt` (`1oyrePL2BWSyCRNmFkwa2YGOcmOSB3TXH`), `latest.pt` (`1tTFYPw-FQ2Zd9k1DT8caHRu30qvZGxuJ`), `run_state.json` (`1ELTSCByqwbXqNb48ZNIcuE_iWkIF1RQq`), `metrics.jsonl` (`1MpoMgjVU_Uh7A_Vk_G8WOL8tH0Jx1pe4`), `l4_v1_eval_report.json` (`1t47MuYtLc_bKxKZZSKf45DFrsn3zoi23`), `closed_loop_sr_bench_eval.json` (`1a8pEZPk1IMRgCHseKgN5ik3fpQrwu3MD`).
    - `l4_implicate_v2_300k/` (`1lcsnNGputdTaBJwsyUI-6OwI5xW18Tns`): `best.pt` (`10iJnpQq-apKxAcSqXXJAx3BVoIfi447C`), `latest.pt` (`1F1u_SLxSJRC1wO5szj5XHCU06EAvlRGL`), `run_state.json` (`1O8xSGQK86ZXkt8JJKsBIb_R9t1nh8zlM`), `metrics.jsonl` (`1BcwKZRWPUmlUT0CHHwE4_91sVwDh-66C`), `l4_v2_neural_lm_ablation.json` (`1Z3lduzL17VjeH4ZHaXfQ0Ii3Wq92iMOo`), `closed_loop_sr_bench_eval.json` (`1C6iLVSC3Pb0wopsR_18XRR3v1_HTrJ8J`).
    - `l4_implicate_physics_45m/` (`1tNm3wtSMVpOBCOmgd-pCiAKla25wbHYe`): `best.pt` (`1AzD0XcdeC4rw9r2Es9MMSGMIFKBLrHEe`), `latest.pt` (`1u9oUglP3sVcvDK34Jg7IE0lL-MLtcMD0`), `run_state.json` (`1mcz9StKjPOk3D7rAXui7iHYuq8mHcJh7`), `metrics.jsonl` (`1RTaeFo6TFe54raPiqa4QFl0-rJcJ0bII`), `l4_physics_45m_eval_report.json` (`1AClf5tTBNTLKnWCnWrS33OmB8FVVQ7aC`), `l4_physics_45m_neural_lm_ablation.json` (`1BfUiADD9_TjNyv9kT-46luoZ037eZBEz`), `closed_loop_sr_bench_eval.json` (`1m1rmJYormXKC67btCe2asN5Jx7VZpsia`).
  - Exported Releases (`/Cartesian/releases/`):
    - `implicate_v0_l4/cartesia_v0_l4.ctsn` (`1TQEJqclanukbDHfkgsIvqs6K0yRoCaPY`, 135.01 MB, 265 tensors, SHA-256 `1c93df0a...`).
    - `implicate_v1_l4/cartesia_v1_l4.ctsn` (`1EeU1Tg8LIVC2CEE3iE07XIeqqlxlt8MB`, 135.01 MB, 265 tensors, SHA-256 `e456d860...`).
    - `implicate_v2_l4/cartesia_v2_l4.ctsn` (`1DNL6XLnP85NjURsuCkIOOw0lcWdsilih`, 135.01 MB, 265 tensors, SHA-256 `1f38c6ee...`).
    - `implicate_physics_45m/cartesia_physics_45m_l4.ctsn` (`1ntUd68suZtq0chzxE_WKgDzGDxuUXnLd`, 177.15 MB, 229 tensors, SHA-256 `f5a42a61...`).
    - `workstation_v0.7.0/` (`1I6Dfri70zrJym1XelQeIk303_CR4S7aw`): `cartesian-workstation-v0.7.0-linux-x86_64.tar.gz` (`1lwgo1lsOp1ax7tUAzAABIy6fPdi_H2ny`, 2.30 MB, 18 files, SHA-256 `05564c29...`).
    - `paper_v0.5.0/` (`1tAwdbfI7LHzlGOyMYyUQyI2YsT5umZ4J`): `cartesian_paper.pdf` (`1WPSI2nsS4XaYMtwjPErVRPI6ww0i72J4`) & `cartesian_arxiv_v050.tar.gz` (`11pNxUMOxj9I4iSfhxJ4bYFojJ3cntbAe`).
    - `paper_v0.6.0/` (`12k_ufr-W6_T6sl0kBM3jyPBb6p_4_ZMa`): `cartesian_paper.pdf` (`1GizGif5baMd-yyyWLzy8GmlGKPfMMqWZ`) & `cartesian_arxiv_v060.tar.gz` (`1MhKreKCn0QvklMtQuFwDHUG38NhBcxC8`).
    - `paper_v0.7.0/` (`1ky06QN_8K-Flt39T_dJ-xkrIJycztr8x`): `cartesian_paper.pdf` (`1WgdFusEoZ1ms_SDtEfHssST03NvjVYMf`, 20 pages, 926.4 KB) & `cartesian_arxiv_v070.tar.gz` (`18yXD43P42Fx_mRgfqUpQNWBufmsEUxuQ`, 288.8 KB).
  - Held-out benchmark suite (`/Cartesian/benchmarks/`): `cartesian_sr_bench.json` (File ID `1Mc9LZf1p2yf9ThfvxKamP3tAE3ZYNbZz`, 24 curated problems across 3 tracks).
- **Continuous Integration Parity:** All 4 GitHub Actions jobs (`cpp23-physics`, `lean4-axioma`, `rust-polyglot`, `python-implicate`) in `.github/workflows/ci.yml` verify the full polyglot stack on every PR and push to `main`.
