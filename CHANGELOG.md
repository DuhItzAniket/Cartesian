# Changelog

All notable changes to **Project Cartesian** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [0.7.0-alpha] — 2026-12-25

Seventh alpha milestone completing Wave 15 (`#57`–`#59`), closing Issues `#12`, `#17`, `#18` and Milestones **M5 & M7** (17/18 total issues completed; sole remaining open issue `#15` Phase 7 64.82M Prover Colab run): 13-theorem `Interval.lean`, multi-orbit Schwarzschild precession & Shapiro gravitational time-delay, Rust 10-shard `19.6k/s` dataset exporter with 100% 292-vocab Python parity, 4-thread `106.03 tok/s` / `82.10 tok/s` INT8 C++23 runtime, Phase 7 64.82M Prover Colab, self-contained `2.30 MB` Linux workstation release bundle, and 20-page camera-ready **Paper v0.7.0 PDF**.

### Added
- **13-Theorem `Interval.lean`, Multi-Orbit GR Precession & Shapiro Delay, and Rust 10-Shard Exporter ([#57](https://github.com/DuhItzAniket/Cartesian/pull/57), `0f6e317`):**
  - Added 8 zero-`sorry` theorems to `engines/axioma/Axioma/Interval.lean` (`subbox_mem`, `subbox_excludes_zero`, `sq_nonneg_lo`, `sq_sound`, `abs_nonneg_lo`, `abs_sound`, `min_sound`, `max_sound`; 38/38 Lake jobs).
  - Added multi-orbit Schwarzschild precession (`1.92%` vs 1PN at `a=250M`, spread `2.57e-12 rad`, norm drift `8.22e-14`) and Shapiro gravitational time-delay (`17.81M / 14.49M / 11.52M` for `b=25,50,100M`) in `engines/spissitude/`.
  - Added `--shards K --out-dir` to `cartesian-cli export-dataset` (`100k` records across 10 shards at `19,636.63 samples/s`, `1,000/1,000` 292-vocab Python parity, 31/31 Rust tests) and `benchmarks/results/wave15_formal_gr_sharding_bench.json`.
- **4-Thread `std::thread` INT8 C++23 Runtime (`106 tok/s`), 64.82M Prover Colab & Standalone Workstation Packager ([#58](https://github.com/DuhItzAniket/Cartesian/pull/58), `4d81950`):**
  - Added portable `std::thread` `RowThreadPool` in `engines/implicate-rt/` delivering bit-exact 1T-vs-4T (`|Δlogit| = 0.0`) INT8 KV-Cache decoding at `226.35 ms` (`106.03 tok/s`, `43.6×` vs uncached) on 35.28M `cartesia_v2_l4.ctsn` and `280.16 ms` (`82.10 tok/s`, `40.1×`) on 46.29M `cartesia_physics_45m_l4.ctsn`, plus 4T `B=3` beam in `497.97 ms` / `555.14 ms`.
  - Added Phase 7 `research-ai/configs/implicate_v2_prover_65m.yaml` (`64,815,360` params) and `07_l4_implicate_v2_prover_65m.ipynb` (Drive `1W2ehrBRTSr8Y57bB2BLxT1pUQvvLAesc`).
  - Added `scripts/package_workstation.sh` packaging the self-contained `2.30 MB` `cartesian-workstation-v0.7.0-linux-x86_64.tar.gz` (17/17 SHA-256, 4/4 HTTP 200 REST endpoints, Drive `1lwgo1lsOp1ax7tUAzAABIy6fPdi_H2ny`) and `benchmarks/results/wave15_mt_int8_workstation_bench.json`.
- **Paper `v0.7.0` Compiled 20-Page PDF, arXiv Bundle & Final Release Polish (Wave 15C, PR #59):**
  - Refreshed Figures 7 & 8 (`paper/figures/{fig7,fig8}.svg`), updated `paper/cartesian_paper.tex`, `paper/build_pdf.sh`, and `scripts/reproduce_paper.sh`, compiled 20-page `cartesian_paper.pdf` (Drive `1WgdFusEoZ1ms_SDtEfHssST03NvjVYMf`) + `cartesian_arxiv_v070.tar.gz` (Drive `18yXD43P42Fx_mRgfqUpQNWBufmsEUxuQ`), and synchronized `README.md`, `ROADMAP.md`, `docs/RESEARCH_LOG.md`, and `paper/ARTIFACT_CHECKLIST.md`.

---

## [0.6.0-alpha] — 2026-12-25

Sixth alpha milestone completing Wave 14 (`#56`) and **Phase 6 (`#14`, 46.29M `Implicate-v1` Physics & Multi-Task Discovery)** alongside the updated 19-page camera-ready **Paper v0.6.0 PDF** and arXiv bundle.

### Added
- **Completed 46.29M Phase 6 Physics & Multi-Task Discovery L4 Run (`l4_implicate_physics_45m`, [#56](https://github.com/DuhItzAniket/Cartesian/pull/56), `b4b38ef`):**
  - Added `benchmarks/results/l4_physics_45m_{snapshot,eval_report,neural_lm_ablation,rt_bench}.json`: full 50-checkpoint trajectory (`46,286,336` params, `best_val_loss = 0.3892` at step 24,500, `train_loss = 0.3659`, train–val gap `0.023`, `val tok_acc = 88.19%`, `100.0%` grammar validity).
  - Multi-system held-out beam (`B=3, N=66`): `100.0%` valid ASTs and `86.93%` overall overlap (`harmonic_oscillator 94.44%`, `nonlinear_pendulum 94.37%`, `pde_burgers 92.19%`, `anharmonic_oscillator 88.43%`, `pde_wave 81.82%`, `pde_heat 76.14%`, `implicit_2d 96.15%`); 64-sample Neural+LM raises high-precision `43.75% -> 78.12%` (`+34.37 pp`, `2,240×` median RMSE drop, `100.0%` post-LM on `explicit_1d` [`12,669×`] & `symbolic_diff`, `24/24` SR-Bench).
  - Verified real 46.29M `cartesia_physics_45m_l4.ctsn` (229 tensors, 177.15 MB, SHA-256 `f5a42a61...`, Drive `1ntUd68suZtq0chzxE_WKgDzGDxuUXnLd`) live in standalone C++23 `implicate-rt`: `3.93×` weight RAM (`177.14 -> 45.08 MB`), INT8 KV `553.62 ms` (`24.07 ms/tok` = `41.5 tok/s`, **`20.28×`** vs uncached, `2.26×` vs FP32 KV, `cos = 0.999993`), and `B=3` INT8 beam `861.84 ms` (`3.08×`, `valid_ast = 1`).
  - Refreshed Figures 5 & 7 (`paper/figures/{fig5,fig7}.svg`), updated `paper/cartesian_paper.tex` & `paper/build_pdf.sh`, built 19-page `cartesian_paper.pdf` (Drive `1GizGif5baMd-yyyWLzy8GmlGKPfMMqWZ`) + `cartesian_arxiv_v060.tar.gz` (Drive `1MhKreKCn0QvklMtQuFwDHUG38NhBcxC8`), and synchronized `README.md`, `ROADMAP.md`, `docs/RESEARCH_LOG.md`, and `paper/ARTIFACT_CHECKLIST.md`.

---

## [0.5.0-alpha] — 2026-12-25

Fifth alpha milestone completing Wave 13 (`#52`–`#55`), closing Milestones **M0–M4**, and delivering the compiled 20-page camera-ready **Paper v6 PDF** + arXiv source bundle: 46.29M Physics L4 Colab pipeline, `Implicit-1K` certified 2D suite, 24-regime PDEBench-OOD sweep, AI Feynman-30 SR suite, 19k/s Rust dataset exporter, live Lean 4 proof-tree factory, and Unified Native Workstation Server.

### Added
- **46.29M-Parameter Physics L4 Training Config & Colab Pipeline ([#52](https://github.com/DuhItzAniket/Cartesian/pull/52), `61c6be1`):** Added `research-ai/configs/implicate_v1_physics_45m.yaml` (`46,286,336` params, `d_model=512`, `disambiguate_tasks: true`) and `research-ai/notebooks/06_l4_implicate_physics_45m.ipynb` (Drive `1S9urZi9VUvpVNYZ9_ToztlMUBFhbODzs`).
- **`Implicit-1K`, 24-Regime PDEBench-OOD & 19k/s Rust Dataset Exporter ([#53](https://github.com/DuhItzAniket/Cartesian/pull/53), `95a8471`):** Added `bench_implicit1k.rs` (`0/1,000` missed, `0/200` zero-sign-change FN, `8,467 curves/s` IA, `-43.00%` correlated boundary cells), `cartesian-cli export-dataset` (`19,069.61 samples/s`, 30/30 Rust tests), `bench_pdebench_ood.cpp` (`Heat2D` `1,024.28 M/s`, `NS2D` `Re 5..200`, `Maxwell` `1.02e-14`), and `wave13_community_benchmarks.json`.
- **AI Feynman-30 SR, Live Lean 4 Proof-Tree Factory & Unified Studio Server ([#54](https://github.com/DuhItzAniket/Cartesian/pull/54), `5e04e89`):** Added `feynman_bench.py` (`30/30` clean `R²=1.0`, `30/30` 1%-noisy `R²=0.999991`), `lean_proof_factory.py` (`100/100` live-verified via `axioma-check` at `112.09 proofs/s`), `studio/server.py` (4/4 live Rust/C++23/Lean 4 REST endpoints HTTP 200 in `2.74–25.47 ms`), and `wave13_feynman_prover_workstation.json`.
- **Figure 8, Camera-Ready Paper v6 PDF, arXiv Bundle & Reproducibility Driver ([#55](https://github.com/DuhItzAniket/Cartesian/pull/55), `8103da3`):**
  - Added `paper/figures/fig8_community_benchmarks_and_workstation.svg` (8/8 XML-valid SVGs) and `paper/build_pdf.sh` compiling the 20-page `cartesian_paper.pdf` (Drive `1WPSI2nsS4XaYMtwjPErVRPI6ww0i72J4`) + `cartesian_arxiv_v050.tar.gz` (Drive `11pNxUMOxj9I4iSfhxJ4bYFojJ3cntbAe`) with 0 undefined citations/references.
  - Upgraded `paper/cartesian_paper.tex` to Paper v6 (10 empirical tables, 8 vector figures), expanded `scripts/reproduce_paper.sh` across Wave 13 suites, and synchronized `README.md`, `ROADMAP.md`, `docs/RESEARCH_LOG.md`, and `paper/ARTIFACT_CHECKLIST.md`.

---

## [0.4.0-alpha] — 2026-12-25

Fourth alpha milestone completing Wave 12 (`#49`–`#51`) and Paper v5: Lean 4 `Axioma/Symplectic.lean` & 28 verified rewrite rules (38/38 Lake jobs, 0 `sorry`s), Rust True Affine Arithmetic (`-56.11%` width, `-35.32%` quadtree evals), C++23 2D incompressible Navier–Stokes spectral solver (`p = 1.9970`), native C++23 INT8 Quantized KV-Cache (`23.37×` speedup, `17.59 ms/tok`, `3.92×` RAM) & grammar-constrained beam search (`B=3`, `653.36 ms`), `MiniF2F-Cartesian` live Lean 4 proof search (`41.67% -> 91.67%` `pass@8`, `100.0%` soundness), 6-Lab + Freehand Sketch Pad Studio, `scripts/reproduce_paper.sh`, and Figure 7.

### Added
- **Lean 4 `Symplectic.lean` (16 Theorems) & 28 Verified Rewrite Rules, Rust Affine Arithmetic, and 2D Navier–Stokes ([#49](https://github.com/DuhItzAniket/Cartesian/pull/49), `d728d88`):**
  - Added `engines/axioma/Axioma/Symplectic.lean` (16 constructive zero-`sorry` theorems proving multi-stage drift–kick & $n$-step Yoshida-4 symplectic 2-form invariance) and expanded `RewriteRules.lean` from 22 to 28 verified rules (38/38 Lake build jobs).
  - Added zero-dependency True Affine Arithmetic (`engines/abscissa/src/affine.rs`, `Tape::eval_affine`, `ordinate::certified_plot_2d_affine`, `bench_affine.rs`, 29/29 Rust tests): `-56.11%` total width across 6 expressions (`x^2 - x` `-87.50%`) and `-35.32%` evals / `-42.12%` boundary cells across 4 implicit 2D curves.
  - Added `engines/applicate/include/cartesian/pde_ns2d.hpp` (2D periodic spectral vorticity–streamfunction incompressible Navier–Stokes solver verified on Taylor–Green vortex: `p = 1.9970`, enstrophy error `0.016%`, `max |∇·u| ≤ 1.05e-15`) and `benchmarks/results/wave12_affine_ns2d_bench.json`.
- **Native C++23 INT8 KV-Cache (23.37×) & Beam Search (`B=3`), `MiniF2F-Cartesian` Live Lean 4 Prover & 6-Lab Studio ([#50](https://github.com/DuhItzAniket/Cartesian/pull/50), `6405171`):**
  - Added per-row symmetric INT8 KV-Cache GEMV (`134.99 -> 34.47 MB`, `3.92×` RAM; `9,867.50 -> 422.21 ms`, `17.59 ms/tok`, `23.37×` vs uncached, `2.39×` vs FP32 KV, `cos = 0.999985`) and native C++23 grammar-constrained beam search (`B=3` INT8 `653.36 ms`, `3.38×`, `b1_eq_greedy = true`) in `engines/implicate-rt/`.
  - Added `research-ai/cartesian_ai/lean_prover_bench.py` (`MiniF2F-Cartesian`: 24 obligations + 6 adversarial probes, `pass@1 41.67% -> pass@8 91.67%`, `100.0%` Lean-kernel soundness, `0/6` false positives) and `benchmarks/results/wave12_implicate_rt_prover_bench.json`.
  - Upgraded `studio/` with Lab 6 (4D Ana–Kata Polytope Slicer + Freehand Sketch Pad exporting `N=64` point clouds and `64×64` rasters in `CartesiaNet` JSON format; 105/105 DOM IDs matched).
- **Figure 7, Paper v5 & Single-Command Reproducibility Driver ([#51](https://github.com/DuhItzAniket/Cartesian/pull/51), `6c3a3db`):**
  - Added executable `scripts/reproduce_paper.sh` and `paper/figures/fig7_affine_ns2d_and_prover.svg` (7/7 XML-valid Okabe-Ito SVGs), upgraded `paper/cartesian_paper.tex` to Paper v5 (Theorem `thm:symplectic`, Table 9, Figure 7), and synchronized `README.md`, `ROADMAP.md`, `docs/RESEARCH_LOG.md`, and `paper/ARTIFACT_CHECKLIST.md`.

---

## [0.3.0-alpha] — 2026-12-25

Third alpha milestone spanning Waves 7–11 (`#40`–`#48`): completed 3-point controlled 35.28M-parameter NVIDIA L4 scaling (`v0` 20k $\to$ `v1` 200k $\to$ `v2` 300k task-disambiguated), end-to-end Neural+LM constant refinement ablations, `10.61×` bit-exact native C++23 KV-cache acceleration, Lean 4 `Axioma/Relativity.lean` (35/35 Lake jobs, 0 `sorry`s), 4D Ana–Kata polytope slicing, 2D Heat/Gray–Scott PDEs, branch-free interval WGSL codegen, `<TASK:SYMBOLIC_DIFF>` task disambiguation, and Paper v4 (6 figures, 8 empirical tables).

### Added
- **Completed 20k L4 Run, Regularized 200k Scaling Config & External Path Hotfix ([#40](https://github.com/DuhItzAniket/Cartesian/pull/40), `520d67a`; [#41](https://github.com/DuhItzAniket/Cartesian/pull/41), `510a22b`):** Completed 20,000-step `v0` L4 run (`best.pt val_loss=0.5602`), added `implicate_v1_l4_regularized.yaml` and `04_l4_v1_scale_200k.ipynb` (Drive `1LkSIJehNwfpSk_pjwLkr845Ty3zycvFg`), fixed Google Drive path handling in `eval_closed_loop.py`, and silenced `TransformerEncoder` nested-tensor warnings.
- **40-Checkpoint L4 Curve, Held-Out Beam Evaluation & Native `.ctsn` Verification ([#42](https://github.com/DuhItzAniket/Cartesian/pull/42), `25ba041`):** Upgraded `l4_training_snapshot.json` to 40 real checkpoints (`35,275,776` params), added `l4_eval_report.json` (`100.0%` valid ASTs, `56.39%` overlap), and verified `cartesia_v0_l4.ctsn` (265 tensors, 135.01 MB, Drive `1TQEJqclanukbDHfkgsIvqs6K0yRoCaPY`) in C++23 `implicate-rt`.
- **Controlled 200k Regularized L4 Scaling Study (`l4_implicate_v1_200k`) ([#43](https://github.com/DuhItzAniket/Cartesian/pull/43), `3626e16`):** Cut `best_val_loss` `0.5602 -> 0.2959` (`-47.19%`), `final val_loss` `1.8094 -> 0.2997` (`-83.44%`), raised `val tok_acc` to `90.40%`, beam overlap to `85.90%`, and zero-LM exact match `11.0×` (`3.125% -> 34.375%`); verified `cartesia_v1_l4.ctsn` (Drive `1EeU1Tg8LIVC2CEE3iE07XIeqqlxlt8MB`) in C++23 `implicate-rt`.
- **Lean 4 `Relativity.lean`, 4D Ana–Kata Slicer, 2D Heat/Gray–Scott RD & Interval WGSL ([#44](https://github.com/DuhItzAniket/Cartesian/pull/44), `71eb174`):** Added 13 zero-`sorry` Lean 4 theorems in `Axioma/Relativity.lean` (35/35 Lake jobs), `polytope4d.hpp` (Tesseract/16-Cell $\chi=2$ cross-section slicer, `SO(4)` drift $\le 8.88\times 10^{-16}$), `pde_rd2d.hpp` (2D Heat $O(\Delta x^2)$ order `2.0018`, `955.78 M cell-ups/s`; Gray–Scott RD `148.01 M cell-ups/s`), `Tape::emit_wgsl_interval` (branch-free `vec2<f32>` WGSL, 26/26 Rust tests), and `wave10_physics_geometry_bench.json`.
- **10.07× Bit-Exact C++23 KV-Cache, End-to-End Neural+LM Ablation & `v2` Task Disambiguation ([#45](https://github.com/DuhItzAniket/Cartesian/pull/45), `70deef3`):** Added Decoder KV-Cache & Encoder Cross-Attention Cache to `engines/implicate-rt/` (`9,762.43 ms -> 969.44 ms`, `40.39 ms/tok`, `max_abs_logit_diff = 0.0` on 35.28M `cartesia_v1_l4.ctsn`), `eval_neural_plus_lm.py` + `l4_v1_neural_lm_ablation.json` (`96.88%` skeleton match, `1,927×` continuous RMSE drop to `3.0e-6`, `73.44% -> 90.62%` high-precision), `<TASK:SYMBOLIC_DIFF>` alias preserving `vocab_size = 292`, `implicate_v2_l4_disambiguated.yaml`, and `05_l4_v2_disambiguated_300k.ipynb` (Drive `1tmrpXxj6FKZPDUN43thMw401FxC8G-wN`).
- **Figure 6, Paper v4 & PDE Rejection-Sampling Hotfix ([#46](https://github.com/DuhItzAniket/Cartesian/pull/46), `a37a56d`; [#47](https://github.com/DuhItzAniket/Cartesian/pull/47), `ba8e499`):** Added `paper/figures/fig6_neural_lm_and_kvcache.svg` (6/6 XML-valid SVGs), upgraded `paper/cartesian_paper.tex` to Paper v4 (Theorem `thm:relativity`, Table 8, Figure 6), and added 32-attempt rejection-sampling retry in `pde_data.py` plus Cell 3 failure log surfacing in `05_l4_v2_disambiguated_300k.ipynb`.
- **Completed 300k Task-Disambiguated L4 `v2` Run, 10.61× KV-Cache & `<EOS>` Boundary Fix ([#48](https://github.com/DuhItzAniket/Cartesian/pull/48), `9a203b3`):**
  - Added `benchmarks/results/l4_v2_300k_{snapshot,neural_lm_ablation,kvcache_bench}.json`: `best/final val_loss = 0.2597` (`-53.65%` vs `v0`, `-12.23%` vs `v1`), `val tok_acc = 91.32%`, `<TASK:SYMBOLIC_DIFF>` boosting `symbolic_diff` zero-LM EM `56.25% -> 68.75% (+12.50 pp)` and raw HP `87.50% -> 93.75%`, `100.0%` post-LM on both `explicit_1d` and `symbolic_diff`, `2,693×` continuous median RMSE drop (`1.35e-2 -> 5.0e-6`), and `24/24` SR-Bench recovery.
  - Verified Colab-exported `cartesia_v2_l4.ctsn` (265 tensors, 135.01 MB, SHA-256 `1f38c6ee...`, Drive `1DNL6XLnP85NjURsuCkIOOw0lcWdsilih`) live in C++23 `implicate-rt` (`10,391.9 ms -> 979.27 ms`, `10.61×` bit-exact speedup, `40.80 ms/tok`, `max_abs_logit_diff = 0.0`, `valid_ast = 1`), and fixed `<EOS>` slot-reservation off-by-one in `engines/implicate-rt/src/implicate_rt.cpp`.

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
