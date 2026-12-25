# Changelog

All notable changes to **Project Cartesian** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [0.2.0-alpha] — 2026-12-24

Second alpha milestone adding 2D TMz Maxwell Yee-FDTD electromagnetism, rotating Kerr black hole geodesics, holomorphic complex analysis and domain coloring, Lean 4 staggered Yee shadow Hamiltonian & Courant stability proofs, higher-order `diffN` theorems, Python `ctypes` C++23 FFI bridge, live NVIDIA L4 training telemetry, Studio Lab 5, and Paper v3 with 5 vector figures and 7 empirical tables.

### Added
- **Holomorphic Complex Analysis & Domain Coloring ([#32](https://github.com/DuhItzAniket/Cartesian/pull/32), `b262381`):** Added `engines/abscissa/src/complex.rs` (`Complex64`, `ComplexDual`, Cauchy–Riemann check, periodic-trapezoidal Argument Principle contour integration) and `engines/ordinate/src/complex_plot.rs` (2D domain coloring with zero/pole detection, 24/24 Rust workspace tests).
- **2D TMz Maxwell Yee-FDTD, Rotating Kerr Geodesics & Lean 4 Higher-Order `diffN` ([#33](https://github.com/DuhItzAniket/Cartesian/pull/33), `90e8379`):** Added `engines/applicate/include/cartesian/pde_maxwell2d.hpp` (PEC `TM_{11}` shadow drift `6.77e-15`, `231.81 M cell-ups/s`), `engines/spissitude/include/cartesian/kerr_geodesic.hpp` (exact `r_+`, `r_ph^±`, `r_ISCO^±`, frame-dragging capture asymmetry, 3PN Lense–Thirring `0.14%`), and algebraic linearity + iterated `AExpr.diffN` equivalence theorems in `Axioma/Calculus.lean`.
- **Python `ctypes` C++23 Bridge & Editorial Cleanup ([#34](https://github.com/DuhItzAniket/Cartesian/pull/34), `b88ca11`):** Added `research-ai/cartesian_ai/native_bridge.py` compiling and calling `Applicate`/`Spissitude` C-ABI symbols directly from Python (`dq = 7.34e-14` over 10k Yoshida-4 steps) and cleaned `research-ai/` and `studio/` documentation.
- **Upgraded Visual Plates & Technical Documentation Overhaul ([#35](https://github.com/DuhItzAniket/Cartesian/pull/35), `c6884ab`):** Added `docs/assets/{cartesian_banner, cartesian_axes_plate, cartesian_physics_plate}.jpg`, tightened `README.md`, `CITATION.cff`, `ROADMAP.md`, ADRs, and manuscript prose to strict systems-research tone.
- **Lean 4 Yee Shadow Hamiltonian Proof, Extended Benchmarks, Studio Lab 5 & Paper v3 ([#36](https://github.com/DuhItzAniket/Cartesian/pull/36), [#37](https://github.com/DuhItzAniket/Cartesian/pull/37), [#38](https://github.com/DuhItzAniket/Cartesian/pull/38), [#39](https://github.com/DuhItzAniket/Cartesian/pull/39), `7a9057d`):**
  - Added `engines/axioma/Axioma/YeeFDTD.lean` (32/32 Lake jobs, 0 `sorry`s) proving exact staggered Yee & Velocity-Verlet shadow Hamiltonian conservation, symplectic `det = 1`, and discrete Courant stability positivity (`h²·k ≤ 4 → H_shadow ≥ 0`).
  - Expanded `bench_physics.cpp` (`maxwell_yee_2d`, `kerr_geodesics`, `marching_tetrahedra_3d`) and `cartesian_bench.rs` (`benchmark_5_complex_and_diff_geom`).
  - Added `research-ai/cartesian_ai/pull_l4_results.py`, Studio Lab 4 Kerr spin slider (`a/M ∈ [-0.95, +0.95]`), Lab 5 Complex Domain Coloring (85/85 DOM IDs), and `paper/figures/fig5_l4_training_and_em_kerr.svg`.
- **Completed 20,000-Step NVIDIA L4 Training, Regularized 200k Scaling & Path Hotfix ([#40](https://github.com/DuhItzAniket/Cartesian/pull/40), `520d67a`; [#41](https://github.com/DuhItzAniket/Cartesian/pull/41), `510a22b`):**
  - Recorded completed 20,000 / 20,000-step NVIDIA L4 (`bf16`, `~946 samples/s`, 90.2 min) `CartesiaNet-v0` results (`best.pt val_loss = 0.5602` at step 1,500; final `train_loss = 0.000626`, `val_loss = 1.8094`, `token_accuracy = 83.53%`, `100.0%` grammar validity).
  - Added `research-ai/configs/implicate_v1_l4_regularized.yaml` (`dropout=0.15`, `weight_decay=0.05`, 200k samples) and `research-ai/notebooks/04_l4_v1_scale_200k.ipynb` (Drive ID `1LkSIJehNwfpSk_pjwLkr845Ty3zycvFg`), fixed external Google Drive path handling in `eval_closed_loop.py`, and silenced `TransformerEncoder` nested-tensor warnings in `model_spec.py`.
- **40-Checkpoint L4 Curve, Held-Out Beam Evaluation & Native 35.28M-Param `.ctsn` C++23 Runtime Verification (Wave 8):**
  - Upgraded `benchmarks/results/l4_training_snapshot.json` and `paper/figures/fig5_l4_training_and_em_kerr.svg` to all 40 real L4 checkpoints (`step 500..20,000`, `35,275,776` parameters, peak `token_accuracy = 83.6%`, `100.0%` grammar validity across all 40/40 checkpoints).
  - Added `benchmarks/results/l4_eval_report.json` (`beam_size=3`, 32 held-out samples: `100.0%` grammar validity, `56.39%` free-running token overlap across 5 tasks — `87.5%` Burgers PDE, `81.8%` Heat PDE, `68.2%` symbolic differentiation — plus 24/24 `Cartesian-SR-Bench` closed-loop LM recovery).
  - Added `benchmarks/results/l4_native_rt_report.json` verifying export of `best.pt` to `cartesia_v0_l4.ctsn` (265 tensors, 135.01 MB, SHA-256 `1c93df0a...`, Drive ID `1TQEJqclanukbDHfkgsIvqs6K0yRoCaPY`) and standalone C++23 `implicate-rt` decoding (`((1.5 * (x)^2) + x)`, `valid_ast=1`, 12 tokens, `214.73 ms/tok` CPU, zero Python).

---

## [0.1.0-alpha] — 2026-12-24

Initial alpha release spanning **Genesis (`716ab06`) + Waves 1–5** across all six engines (`Abscissa`, `Ordinate`, `Applicate`, `Spissitude`, `Axioma`, `Implicate`), with 4/4 passing polyglot CI (`cpp23-physics`, `lean4-axioma`, `rust-polyglot`, `python-implicate`), zero `sorry`s in Lean 4, and reproducible empirical benchmark artifacts.

### Added

#### Genesis & Wave 1 — Polyglot Core, Roadmap, and CI
- **6-Axis Polyglot Foundation (`716ab06`):** Rust (`Abscissa`, `Ordinate`, `cartesian-cli`), C++23 (`Applicate`, `Spissitude`), Lean 4.37.1 (`Axioma`), and Python (`research-ai/`) linked via a compile-time verified 16-byte `#[repr(C)]` SSA Register Tape C-ABI and `./scripts/verify_all.sh`.
- **Master Roadmap, Manifest, and 4-Language CI ([#19](https://github.com/DuhItzAniket/Cartesian/pull/19), `8aa4bd1`):** Added `ROADMAP.md` (5 Stages, 9 Phases), `docs/roadmap_manifest.json` (16 labels, 8 milestones, 18 issues), and `.github/workflows/ci.yml` with zero-`sorry` Lean 4 enforcement.
- **2D Symplectic Klein–Gordon PDE, Schwarzschild GR, and Lean 4 Symmetries ([#20](https://github.com/DuhItzAniket/Cartesian/pull/20), `6cfa6e2`):** Added `pde_wave2d.hpp` (shadow Hamiltonian drift `1.62e-14`), `gr_geodesic.hpp` + `spissitude_relativity_suite`, and zero-`sorry` Lean 4 proofs for discrete Liouville 2-form preservation, $n$-step time-reversal return, and 4D $P/T/PT$ Minkowski invariance in `Axioma/Physics.lean`.
- **Synthetic Data Factory, Resumable Trainer, Colab Notebook, and Browser Studio ([#21](https://github.com/DuhItzAniket/Cartesian/pull/21), `1f38cb2`):** Added `data_factory.py`, `train.py` (atomic 15-minute Drive checkpointing, `pretrained_weights: null`), `01_train_implicate_nano.ipynb` (Drive ID `1h7hYNTvfFtbe3TMBi-uHSgrwHOrhwini`), and zero-dependency 3-lab `studio/`.

#### Wave 2 — Empirical Benchmarks, Chaos, Native C++23 Inference Runtime, Lean 4 Multiplication, and Manuscript
- **Physics PDE Factory, `.ctsn` Exporter, and Grammar-Masking Ablation ([#22](https://github.com/DuhItzAniket/Cartesian/pull/22), `057d211`):** Added `pde_data.py` (6 verified PDE/Hamiltonian systems), `export_native.py` (`CTSNv001` binary format), `bench_ai.py` (`benchmarks/results/implicate_ablation.json`: `0.05% -> 100.00%` $O(1)$ grammar validity, `2.59×` tokenizer compression), `02_train_implicate_physics_pde.ipynb` (Drive ID `1pSUi7-g9qWF5Nqb13flqmwJR7Nfy350-`), and 5,000-sample Drive dataset `math_symbolic_v0_5k` (`1-DsfpZvI4ItecrVz897HpPDK8Y0uyCon`).
- **Rust E-Graph / Fidget / LM Benchmark Harness and Fast Dataset Generator ([#24](https://github.com/DuhItzAniket/Cartesian/pull/24), `376f1ab`):** Added `engines/abscissa/src/dataset_gen.rs` (`44.6k` verified exprs/s) and `cartesian_bench.rs` (`benchmarks/results/rust_and_lean_benchmarks.json`: 12/12 Lean-verified E-graph certificates, `-26.28%` quadtree evals, `8.05×` Fidget leaf speedup, `10–35 µs` LM direct manipulation).
- **C++23 Physics Benchmarks, Hénon–Heiles Chaos, Native `implicate-rt`, and Lean 4 `IInterval.mul_sound` ([#23](https://github.com/DuhItzAniket/Cartesian/pull/23), `da1ff5d`):** Added `bench_physics.cpp` (`benchmarks/results/cpp_physics_benchmarks.json`: Yoshida-4 order `3.99999`, `40×` lower drift than RK4), `chaos.hpp` (Benettin MLE `3,033×` chaos separation), standalone C++23 `engines/implicate-rt/` (`2.30 ms/tok`, bit-exact `.ctsn` cross-language parity), and zero-`sorry` 4-corner `IInterval.mul_sound` in `Axioma/Interval.lean`.
- **ADRs, Research Log, and LaTeX Manuscript Draft ([#25](https://github.com/DuhItzAniket/Cartesian/pull/25), `468c506`):** Added `docs/ADRS/ADR-001`..`ADR-005`, `docs/RESEARCH_LOG.md`, `paper/cartesian_paper.tex`, `paper/references.bib` (31 entries), and `paper/ARTIFACT_CHECKLIST.md`.

#### Wave 3 — Formal AD $\equiv$ Symbolic Theorem, 3D Meshing, Differential Geometry, Vector Figures, and Closed-Loop SR-Bench
- **3D Implicit Marching Tetrahedra and Lean 4 `Axioma/Calculus.lean` ([#26](https://github.com/DuhItzAniket/Cartesian/pull/26), `bb024d8`):** Added `mesh_export.hpp` (watertight $\chi=2$ sphere & $\chi=0$ torus `.obj`/`.stl` meshes with exact dual-AD normals) and zero-`sorry` `Axioma/Calculus.lean` proving `dualEval_val_eq_eval`, `dualEval_der_eq_diff_eval`, and `diff_preserves_isPoly` (29/29 Lake jobs).
- **`Cartesian-SR-Bench` Closed-Loop Suite and Studio Lab 4 ([#27](https://github.com/DuhItzAniket/Cartesian/pull/27), `094560e`):** Added 24-problem `benchmarks/cartesian_sr_bench.json` (Drive ID `1Mc9LZf1p2yf9ThfvxKamP3tAE3ZYNbZz`), `eval_closed_loop.py` (`benchmarks/results/closed_loop_eval.json`: 24/24 exact recovery, mean $R^2$ `-2.3835 -> 1.0000`), and Studio Lab 4 (Schwarzschild null-geodesic raytracer & Hénon–Heiles Poincaré/MLE explorer).
- **Symbolic Differential Geometry, Self-Verified Integration, and Vector Figures ([#28](https://github.com/DuhItzAniket/Cartesian/pull/28), `4ce4a06`):** Added `engines/abscissa/src/diff_geom.rs` (First/Second Fundamental Forms, Gaussian/Mean curvature, `integrate_verified`) and `benchmarks/generate_figures.py` producing 4 XML-validated SVGs (`paper/figures/fig1..fig4*.svg`).
- **Paper v2 Figure Integration and Wave 3 Synchronization ([#29](https://github.com/DuhItzAniket/Cartesian/pull/29), `b8bd9a2`):** Embedded Figures 1–4, Theorem `thm:ad_equiv`, 3D meshing/differential-geometry results, and Table 6 in `paper/cartesian_paper.tex` and synced `ARTIFACT_CHECKLIST.md`, `RESEARCH_LOG.md`, and `ROADMAP.md`.

#### Wave 4 & Wave 5 — Documentation Suite, Visual Plates, L4 Colab Pipeline, and Technical Editorial Pass
- **NVIDIA L4 Colab Pipeline ([#30](https://github.com/DuhItzAniket/Cartesian/pull/30), `d80a37c`):** Added `implicate_v0_l4.yaml` and `03_l4_full_training_and_eval.ipynb` (Drive ID `1CXlX0rzQb65S-qw-wsc9jY3j_X_GTYBl`) covering Drive caching, `bf16` training, `Cartesian-SR-Bench` evaluation, and live `.ctsn` C++23 `implicate-rt` validation.
- **Repository Governance and Technical Visual Plates ([#31](https://github.com/DuhItzAniket/Cartesian/pull/31), `00db3c6` & Wave 5):** Added `docs/assets/{cartesian_banner, cartesian_axes_plate, cartesian_physics_plate}.jpg`, `LICENSE` (MIT), `CITATION.cff` (CFF 1.2.0), `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `CHANGELOG.md`, `.github/` templates, and completed a repository-wide technical editorial pass.
