# Changelog

All notable changes to **Project Cartesian** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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
