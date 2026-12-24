# Project Cartesian — Chronological Scientific Research Log

> **Repository:** `DuhItzAniket/Cartesian` (Git SHA-256 object format)
> **Google Drive Vault:** `MyDrive/Cartesian/` (Folder ID: `1ZOnzgUAOw-AEErVlasBLVEhR6a5zNPS-`)
> **Architecture:** 6-Axis Polyglot Engine Mesh — Rust (`Abscissa`, `Ordinate`), C++23 (`Applicate`, `Spissitude`, `implicate-rt`), Lean 4.37.1 (`Axioma`), PyTorch Colab $\to$ Native `.ctsn` (`Implicate`)

---

## 1. Chronological Milestone & Commit Log

### Entry 001 — Polyglot Genesis & Zero-Copy ABI Foundation (Phase 0 / Phase 1 Core)
- **Date:** 2026-12-24
- **Commit:** `716ab06` (`main` genesis)
- **Summary:**
  - Established the 6-Axis workspace uniting Rust (`engines/abscissa`, `engines/ordinate`, `engines/cartesian-cli`), C++23 (`engines/applicate`, `engines/spissitude`), Lean 4 (`engines/axioma`, toolchain `leanprover/lean4:v4.37.1`), and Python (`research-ai/`).
  - Locked the zero-copy 16-byte `#[repr(C)]` SSA Register Tape ABI (`CartesianOpCode`, `CartesianInstr`, `CartesianTapeView`) with compile-time layout assertions in Rust (`ffi_abi.rs`) and C++23 (`abi.hpp`).
  - Delivered core symbolic Pratt parser, differentiation, automatic Euler–Lagrange derivation, interval-tightening E-graph CAS with rewrite certificate emission, interval quadtree plotter (`certified_plot_2d`), bidirectional Levenberg–Marquardt direct manipulation (`solve_direct_manipulation`), C++23 Yoshida-4 symplectic integrator, 4D $SO(4)$/Lorentz primitives, and Lean 4 `axioma-check` certificate replayer.
  - Verified end-to-end 5-axis native loop via `./scripts/verify_all.sh` and `cartesian-cli` (100,000 Yoshida-4 steps driven zero-copy from Rust-compiled SSA tapes + Lean 4 kernel certificate replay).

### Entry 002 — Master Roadmap, Structured Manifest & 4-Language GitHub Actions CI (PR #19)
- **Date:** 2026-12-24
- **PR / Commit:** PR #19 (`feat/roadmap-and-ci`) $\to$ squash SHA `8aa4bd16c658deb5a7aa6e8bf3aeabee52b88397b9f92b424f4f41a436357330`
- **CI Verification:** PR run `51645030490` (4/4 PASS), `main` push run `51647379045` (4/4 PASS)
- **Summary:**
  - Authored 5-Stage, 9-Phase `ROADMAP.md` and validated `docs/roadmap_manifest.json` (`16` labels, `8` milestones `M0`–`M7`, `18` issues `#1`–`#18`).
  - Deployed `.github/workflows/ci.yml` enforcing `cpp23-physics`, `lean4-axioma` (including comment-aware zero-`sorry` gate), `rust-polyglot`, and `python-implicate` on every push and PR using native `git init --object-format=sha256` checkout.
  - Closed Issues `#1`, `#2`, `#4` as Done.

### Entry 003 — Symplectic 2D Wave/Klein–Gordon PDE, Schwarzschild GR Geodesics & Lean 4 Symmetry Theorems (PR #20)
- **Date:** 2026-12-24
- **PR / Commit:** PR #20 (`feat/phase3-physics-and-lean`) $\to$ squash SHA `6cfa6e212896d6701cf35b01ad672e7b54c942f7a925e69f5563974044568258`
- **CI Verification:** PR run `51647410137` (4/4 PASS: C++23 18s, Lean 4 23s, Python 10s, Rust polyglot 48s)
- **Key Numerical & Formal Results:**
  - `engines/applicate/include/cartesian/pde_wave2d.hpp`: Cache-friendly C++23 2D Leapfrog (Velocity-Verlet with FSAL) solver for $u_{tt} = c^2(u_{xx}+u_{yy}) - m^2 u - \lambda u^3$.
    - Periodic Klein–Gordon & Dirichlet Wave exact shadow Leapfrog Hamiltonian conservation: relative drift $\le 1.6 \times 10^{-14}$.
    - Standing-mode discrete dispersion error $\le 1.2 \times 10^{-13}$ (continuum relative dispersion error $1.1 \times 10^{-3}$).
    - Nonlinear $\phi^4$ Klein–Gordon bounded symplectic physical energy drift $4.5 \times 10^{-4}$; strict CFL violation rejection verified.
  - `engines/spissitude/include/cartesian/gr_geodesic.hpp` + `test_spissitude.cpp`: Exact RK4 equatorial Schwarzschild geodesic integrator (`spissitude_relativity_suite`).
    - Circular timelike orbit ($r = 10M$); weak-field perihelion precession ($r_p = 200M, r_a = 300M$, $1.9\%$ vs. Einstein weak-field leading-order approximation) and strong-field precession ($r_p = 14M, r_a = 28M$).
    - Photon sphere null orbit ($r = 1.5 r_s = 3M$, 4-velocity norm drift $1.3 \times 10^{-15}$); light bending at $b = 80M$ ($0.17\%$ vs. 2PN expansion, norm drift $9.2 \times 10^{-14}$); sharp capture/escape bifurcation at $b_{\text{crit}} = 3\sqrt{3} M$.
  - `engines/axioma/Axioma/Physics.lean`: Extended with zero-`sorry` Lean 4.37.1 proofs for discrete Liouville symplectic 2-form preservation, $n$-step involution-conjugated time-reversal return, and 2D/4D Euclidean & Minkowski $P, T, PT$ ($\mathbb{Z}_2 \times \mathbb{Z}_2$) invariance.

### Entry 004 — Synthetic Data Factory, Resumable Trainer, Colab Notebook & Interactive Browser Studio (PR #21)
- **Date:** 2026-12-24
- **PR / Commit:** PR #21 (`feat/phase2-4-studio-and-implicate`) $\to$ squash SHA `1f38cb20e11808ff9708f70b1c14a7bbc87110493770d94b9998a90c67d6efb8`
- **CI Verification:** PR run `51647411895` (4/4 PASS: C++23 22s, Lean 4 18s, Python 11s, Rust polyglot 45s)
- **Summary:**
  - `research-ai/cartesian_ai/data_factory.py`: Deterministic pure-Python (+ optional NumPy) generator for `explicit_1d`, `implicit_2d`, and `symbolic_diff` writing sharded `.jsonl.gz` + SHA-256 `manifest.json` (`--smoke-test`: 100/100 verified, 100.0% syntax validity).
  - `research-ai/cartesian_ai/train.py`: Tabula rasa (`pretrained_weights: null`) PyTorch trainer with AdamW + cosine warmup + AMP + atomic 15-minute resumable Drive checkpointing (`latest.pt`, `best.pt`, `run_state.json`) and grammar-constrained greedy/beam evaluation (100.0% syntax validity).
  - `research-ai/notebooks/01_train_implicate_nano.ipynb`: Synced to Google Drive `/Cartesian/notebooks/` (**File ID:** `1h7hYNTvfFtbe3TMBi-uHSgrwHOrhwini`).
  - `studio/{index.html, styles.css, app.js}`: Zero-dependency interactive Studio with certified interval quadtree implicit plotter (`(x^2+y^2-9)^2=0`, `sin(x*y)=0`, `x^2+y^2=0`), live Grab-and-Bend LM curve fitting, and symplectic Störmer–Verlet vs. Explicit Euler nonlinear pendulum simulator.

### Entry 005 — Wave 2B: Empirical Benchmarks, Chaos/Lyapunov, Native C++23 Runtime `.ctsn`, Lean 4 Interval Multiplication, ADRs & Manuscript (PRs #22–#25)
- **Date:** 2026-12-24
- **PRs / Commits (all 4/4 CI PASS before merge):**
  - PR #22 (`feat/implicate-pde-export-ablation`) $\to$ squash SHA `057d2110c22e5d8b5b285215e1a12c17ac876a2e81b474c24c6d04c7c08380eb` (CI run `51649382375`)
  - PR #24 (`feat/abscissa-bench-and-ablation`) $\to$ squash SHA `376f1ab747a3a65a2675e1c74329b7110d95782f2f4775727138ccab5fac7db0` (CI run `51649696968`)
  - PR #23 (`feat/phase3-4-chaos-implicate-rt-lean-mul` + Wave 2B CI) $\to$ squash SHA `da1ff5d04a4b9ae15eef882b01de3d3c9d5207c0c143c202e1659cb36e53c487` (CI run `51649945697`)
  - PR #25 (`docs/research-paper-adrs-log`) $\to$ squash SHA `468c506dbf7506c34a1125cdfeb2e3a3e2d98498ee1bcffde66472822b5672bf` (CI run `51650366735`)
  - Combined `main` push CI at `468c506`: Run **`51650555966` — 4/4 SUCCESS**.

### Entry 006 — Wave 3: Formal AD $\equiv$ Symbolic Theorem, 3D Marching Tetrahedra, Differential Geometry, Vector Figures, Cartesian-SR-Bench & Studio Lab 4 (PRs #26–#29)
- **Date:** 2026-12-24
- **PRs / Commits (all 4/4 CI PASS before merge):**
  - PR #26 (`feat/applicate-mesh3d-and-axioma-calculus`) $\to$ squash SHA `bb024d82f0c29762d1abd8e38008ecae608b37132750ed6514cf265d933b1280` (CI run `51651908845`)
  - PR #27 (`feat/implicate-srbench-and-studio-lab4` + Wave 3 CI) $\to$ squash SHA `094560ebe08b9a64e999c3ce867a9bd5c8745eeb0592363ec5a7546560f47875` (CI run `51652076515`)
  - PR #28 (`feat/abscissa-diffgeom-and-figures`) $\to$ squash SHA `4ce4a06f37ad317efed57c1af2c021c820ed19278dc93bb3a9e923b2edbf2b85` (CI run `51652301453`)
  - PR #29 (`docs/paper-v2-figures-and-wave3`) $\to$ squash SHA `b8bd9a2a957711013516cf6e6d58ad83c691787a828b39919d637948570fca65` (CI run `51653124645`)
  - Combined `main` push CI at `b8bd9a2`: Run **`51653365086` — 4/4 SUCCESS**.

### Entry 007 — Wave 4: L4 Colab Pipeline, Repository Governance & Wave 5 Technical Editorial Pass (PRs #30–#31+)
- **Date:** 2026-12-24
- **PRs / Commits (all 4/4 CI PASS before merge):**
  - PR #30 (`feat/colab-l4-turnkey-pipeline`) $\to$ squash SHA `d80a37c9025397e8a4ed816920f23ac04dd612159bc16cf4fd99841574540ea7` (CI run `51657033596`); Colab L4 notebook uploaded to Drive File ID `1CXlX0rzQb65S-qw-wsc9jY3j_X_GTYBl`.
  - PR #31 (`docs/github-showcase-banners-community`) $\to$ squash SHA `00db3c6f8f3a706848fec3a6bbc721496bdd754d7ebc8613c11ba8e6852c5132` (CI run `51657036051`); `main` push CI run `51657257870` (4/4 SUCCESS).
  - Wave 5: Upgraded technical plates (`docs/assets/{cartesian_banner, cartesian_axes_plate, cartesian_physics_plate}.jpg`) and repository-wide editorial tightening removing promotional wording.

---

## 2. Complete Inventory of Machine-Checked Lean 4 Theorems (`Axioma`, Zero `sorry`s)

All theorems compile cleanly under `leanprover/lean4:v4.37.1` (**29/29 Lake jobs**, 0 warnings, 0 `sorry`/`admit` occurrences across all 7 Lean files):

| Module | Theorem / Lemma | Mathematical Property Verified |
| :--- | :--- | :--- |
| `Axioma.RewriteRules` | `checkRootRule_sound` | All 22 `RuleId` algebraic rewrites preserve exact denotation `lhs.eval env = rhs.eval env` |
| `Axioma.CertChecker` | `checkStepAtPath_sound` | Arbitrary subterm-path lifting of forward/backward rule applications preserves denotation |
| `Axioma.CertChecker` | `verifyChain_sound` | End-to-end translation validation of multi-step `Abscissa` E-Graph rewrite certificates |
| `Axioma.Interval` | `IInterval.add_sound`, `sub_sound`, `neg_sound` | Sound interval inclusion for affine arithmetic operations |
| `Axioma.Interval` | `IInterval.mul_sound` | Sound 4-corner min/max interval multiplication inclusion (`min4`/`max4` + bilinear endpoint lemmas) |
| `Axioma.Interval` | `IInterval.zero_excluded_sound` | Fundamental Certified Plotting Theorem: `lo > 0 ∨ hi < 0 → x ≠ 0` |
| `Axioma.Calculus` | `DualInt.{add_comm, mul_comm, mul_assoc, sq_eq_mul_self}` | Exact commutative ring laws for `ℤ[ε]/(ε²)` dual numbers |
| `Axioma.Calculus` | `dualEval_val_eq_eval`, `dualEval_der_eq_diff_eval`, `diff_preserves_isPoly`, `dualEval_eq_eval_and_diff` | Machine-checked equivalence between forward-mode dual-number AD (`AExpr.dualEval`) and symbolic differentiation (`AExpr.diff`) across all `AExpr.IsPoly` expressions (including higher-order closure) |
| `Axioma.Physics` | `momentum_times_velocity_is_energy`, `force_times_length_is_energy`, `energy_times_time_is_action` | Compile-time SI base dimension identities (`Dim`, `Qty`) |
| `Axioma.Physics` | `invariant_preserved_n_steps`, `invariant_preserved_comp`, `invariant_preserved_comp_n_steps` | Inductive conservation over arbitrary trajectory lengths and composed canonical maps |
| `Axioma.Physics` | `involution_conjugates_repeat`, `involution_conjugates_repeat_sandwich`, `time_reversal_exact_return`, `invariant_preserved_time_reversed` | Time-reversal symmetry (`R ∘ step^n ∘ R = step_inv^n`) and exact forward–reverse return |
| `Axioma.Physics` | `kickMap_preserves_symplecticForm`, `driftMap_preserves_symplecticForm`, `leapfrogStep_preserves_symplecticForm`, `leapfrogStep_n_preserves_symplecticForm`, `leapfrogStep_exact_time_reversal` | Discrete 2D Liouville theorem (`ω(u, v) = q₁p₂ − p₁q₂`) and exact Leapfrog time-reversibility |
| `Axioma.Physics` | `quadForm2D_invariant_*`, `Vec4.parity_timeReversal_comm`, `minkowskiNormSq_invariant_*`, `minkowskiDot_invariant_*`, `euclideanNormSq4D_invariant_*` | Exact invariance of 2D quadratic forms and 4D Euclidean & Minkowski `(-,+,+,+)` norms/inner products under reflections and `P`, `T`, `PT` (`ℤ₂ × ℤ₂`) |

---

## 3. Empirical Benchmark Summary (Wave 2B & Wave 3 Measured Results)

All metrics below are reproduced directly from `benchmarks/results/{rust_and_lean_benchmarks, cpp_physics_benchmarks, implicate_ablation, closed_loop_eval}.json` and CTest/Cargo test outputs:

### 3.1 Rust `Abscissa` + `Ordinate` + Lean 4 `Axioma` (`rust_and_lean_benchmarks.json`)
- **Ablation 1 — Proof-Carrying E-Graph Interval Tightening:**
  - **12/12 (100.0%)** certificates independently verified by Lean 4 `axioma-check` (mean replay **8.49 ms**).
  - Aggregate variable occurrences reduced **57 → 30 (-47.37%)**; box width tightened up to **-49.22%**.
  - Across 8 implicit 2D curves (`[-3.7, 4.3]²`, depth 7): total `Ordinate` quadtree interval evaluations reduced **11,216 → 8,268 (-26.28%)** and active boundary cells reduced **2,834 → 2,080 (-26.61%)**, peaking at **-50.54%** evals (`2,501 → 1,237`) on `implicit_2d_factored_cubic`.
- **Ablation 2 — Fidget Spatial Tape Specialization (CSG circle unions, depth 6, 16×16 leaf raster):**
  - 4 circles: tape `24 → 10.85` (-54.78%), leaf raster `1.95×`, end-to-end `1.93×`.
  - 8 circles: tape `42 → 12.04` (-71.34%), leaf raster `3.77×`, end-to-end `3.67×`.
  - 16 circles: tape `70 → 12.65` (-81.92%), leaf raster `5.09×`, end-to-end `4.73×`.
  - 32 circles: tape `132 → 15.78` (-88.04%; boundary leaves `12.66`, -90.41%), leaf raster **8.05×**, end-to-end **7.24×**.
- **Ablation 3 — Bidirectional Differentiable Direct Manipulation (`Ordinate` LM):**
  - `quadratic`: 5 iters, `res² = 1.27e-23`, **10.09 µs**; `sinusoidal`: 13 iters, `res² = 3.82e-26`, **30.85 µs**; `implicit_circle`: 6 iters, `res² = 8.68e-23`, **34.67 µs**; `locked_parameter_wave`: 11 iters, `res² = 4.73e-24`, **32.00 µs** (`locked_preserved = true`).
- **Benchmark 4 — Throughput:**
  - Zero-copy SSA Tape: `algebraic_polynomial` (17 instrs, 2M evals) Rust `6.49 M/s` vs C++23 **7.55 M/s (1.16×)**, parity `0.0`; `transcendental_field` (16 instrs, 1M evals) Rust `5.06 M/s` vs C++23 **5.90 M/s (1.17×)**, parity `0.0`.
  - Rust synthetic dataset generator (`dataset_gen.rs`, 64 pts/expr): **44,633.43 exprs/s** (numeric verified, `max_d_err = 9.09e-13`) and **1,738.82 exprs/s** (full certified E-graph).

### 3.2 C++23 Physics, GR, Chaos & Native `implicate-rt` (`cpp_physics_benchmarks.json`)
- **Symplectic Integrator Ablation (Nonlinear Pendulum `q0=1.5, p0=0.25`, $10^5$ steps):**
  - `explicit_euler`: secular blowup (`dt=0.04`: `79.28`, `dt=0.005`: `1.40`; `58.37 M steps/s`).
  - `stormer_verlet` (symplectic, empirical order **2.00002**): `dt=0.04` `3.22e-4`, `dt=0.005` max `5.03e-6` / final `1.13e-8` (`31.03 M steps/s`).
  - `rk4` (non-symplectic, secular loss): `dt=0.04` max=final `3.16e-6` (40× worse than Yoshida-4), `dt=0.005` max `1.38e-11` / final `1.19e-11` (`15.99 M steps/s`).
  - `yoshida4` (symplectic, empirical order **3.99999**): `dt=0.04` `7.91e-8`, `dt=0.005` max **1.93e-11** / final **1.24e-12** (`12.03 M steps/s`; zero-copy Tape-VM Yoshida-4 reproduces identical `1.93e-11` drift at **1.85 M steps/s**).
- **2D Klein–Gordon PDE:** Linear `64×64` × 800 steps (`CFL=0.4`) → **311.32 M cell-updates/s**, shadow energy drift **1.62e-14**, max mode error `1.21e-13`; Nonlinear $\phi^4$ `48×48` → bounded rel drift `4.47e-4` (`3.77 ms`).
- **Unitary Quantum SSFM:** `N=256` × 1,000 steps → norm drift **4.45e-12** (`24,502 steps/s`, `40.81 ms`).
- **Schwarzschild GR Geodesics:** Weak-field perihelion (`r_p=200M, r_a=300M`) `0.08005 rad` vs Einstein `0.07854 rad` (norm drift `7.24e-14`); photon sphere `r=3M` (`max_r_drift = 0.0`, null norm `1.33e-15`); light deflection `b=80M` `0.05193 rad` vs 2PN `0.05184 rad` (**0.17%** rel error, null norm `9.18e-14`); exact `b_crit = 5.19615M` capture/escape boundary verified.
- **Hénon–Heiles Chaos & Benettin MLE ($T=1000$, $10^5$ Yoshida-4 steps):** Regular `E=1/12` → **MLE = 3.27e-5** (`|ΔH| ≤ 1.49e-10`, `24.64 M steps/s`); Chaotic `E=1/6` → **MLE = 0.0993** (`|ΔH| ≤ 5.37e-10`, `24.74 M steps/s`).
- **Native C++23 `implicate-rt`:** `d_model=64`, 69 tensors, `.ctsn` v1 roundtrip `max_logit_diff = 0.0`, **20/20 (100.0%)** grammar-valid ASTs, **42.59 ms/sample** (**2.30 ms/tok**); cross-language load+decode of 97-tensor Python-exported `.ctsn` in **6.44 ms**.

### 3.3 Axis 6 `Implicate` Ablations (`implicate_ablation.json`)
- **$O(1)$ Grammar Masking (2,000 seqs/mode across $T \in \{0.5, 1.0, 1.5, 2.0\}$):** Unmasked validity **0.05%** vs $O(1)$ masked **100.00%** at **7.117 µs/step** (`140,500 steps/s` in pure Python).
- **292-Token Scientific Prefix Tokenizer (500 expressions):** Mean **16.504 tokens** vs **42.774 chars** (**2.5917×** compression); 1,000 log-uniform floats in `[1e-5, 1e5]` encoded with mean rel error **9.82e-5** (max `4.85e-4`).
- **Pure-Python Synthetic Factories & `.ctsn` I/O:** `explicit_1d` `381.58 samples/s`, `symbolic_diff` `394.35 samples/s`, `implicit_2d` `45.41 samples/s`, `pde_hamiltonian` `71.01 samples/s` (mean FD rel residual `0.002312`, max Yoshida-4 drift `4.73e-4`); `.ctsn` (`2.12 MB`, 133 tensors) write `28.18 ms` (`71.65 MB/s`), read `5.12 ms` (`394.30 MB/s`).

### 3.4 Wave 3 Meshing, Differential Geometry & Closed-Loop `Cartesian-SR-Bench` (`closed_loop_eval.json`)
- **3D Marching Tetrahedra (`mesh_export.hpp`):**
  - Unit Sphere (`32³` grid): `V=6,386, F=12,768`, watertight 2-manifold **`χ = 2`**, `max|F(v)| = 4.97e-7`, analytical outward normal alignment **`min(n · v/|v|) = 1.000000`**, area `12.5553` (**0.088%** error vs `4π`), signed volume `4.17996` (**0.211%** error vs `4π/3`).
  - Torus (`40×40×16` grid): `V=10,492, F=20,984`, watertight genus-1 manifold **`χ = 0`**, `max|F(v)| = 2.22e-4`, exact normal alignment **`1.000000`**, area `39.4442` (**0.087%** error vs `4π²Rr`), signed volume `9.81548` (**0.548%** error vs `2π²Rr²`).
- **Symbolic Differential Geometry & Integration (`diff_geom.rs`):** 6/6 unit tests passing (18/18 workspace Rust tests) verifying sphere (`E=1, F=0, G=sin²u, K=1, |H|=1`), torus (`R=3, r=1`), hyperbolic paraboloid saddle (`K = -1/(1+u²+v²)²`), and self-verified `integrate_verified` against symbolic + dual-AD differentiation.
- **Closed-Loop `Cartesian-SR-Bench` (24 held-out problems, ±25% perturbation, `seed=2026`):**
  - **Overall (24/24):** Grammar validity **100.0%**, Exact constant recovery **24/24 (100.0%)**, Mean $R^2$: **`-2.3835 → 1.0000`**, Mean RMSE before `1.375886` → Max RMSE after **`1.688e-12`**, Max param err `1.299e-6`, Mean LM **5.38 iters** (**11.09 ms**).
  - Track 1 Classical Physics (8/8): `100.0%`, Mean $R^2$ `-5.1020 → 1.0000`, max RMSE `8.582e-13`, `5.25 iters` (`13.81 ms`).
  - Track 2 Implicit 2D (8/8, incl. double-root circle): `100.0%`, max RMSE `1.688e-12`, `6.75 iters` (`14.36 ms`).
  - Track 3 Differential PDEs & Hamiltonians (8/8): `100.0%`, Mean $R^2$ `0.3350 → 1.0000`, max RMSE `4.653e-13`, `4.12 iters` (`5.10 ms`).

---

## 4. Google Drive Storage Vault Asset Registry

- **Vault Root:** `MyDrive/Cartesian/` (`1ZOnzgUAOw-AEErVlasBLVEhR6a5zNPS-`)
- **Notebooks (`1bP4v6vEyaiTJV_MpHWazED-rxAP5zcHp`):**
  - `00_cartesian_colab_bootstrap.ipynb` (Phase 0 bootstrap)
  - `01_train_implicate_nano.ipynb` (`1h7hYNTvfFtbe3TMBi-uHSgrwHOrhwini`, Phase 5 Nano trainer)
  - `02_train_implicate_physics_pde.ipynb` (`1pSUi7-g9qWF5Nqb13flqmwJR7Nfy350-`, Phase 6 Physics PDE trainer + `.ctsn` export)
  - `03_l4_full_training_and_eval.ipynb` (`1CXlX0rzQb65S-qw-wsc9jY3j_X_GTYBl`, NVIDIA L4 `bf16` end-to-end training, evaluation & native `.ctsn` test)
- **Datasets (`1lknF98-117c8FHe-DqqHIeneNXLe9ROA`):**
  - `math_symbolic_v0_5k/` (`1-DsfpZvI4ItecrVz897HpPDK8Y0uyCon` — 5,000 verified samples across 5 compressed `.jsonl.gz` shards + SHA-256 `manifest.json` `1rkgG8NjoYlKV5Q_oWMIMJ8yoAAlFgGWs`; `explicit_1d=1667, implicit_2d=1667, symbolic_diff=1666`).
- **Benchmarks (`1OR3DrbpUbUUqomzv3BNVBkEjXCCoF2kS`):**
  - `cartesian_sr_bench.json` (`1Mc9LZf1p2yf9ThfvxKamP3tAE3ZYNbZz` — 24 curated held-out problems across Classical Physics/Feynman, Implicit 2D Curves, and Differential PDEs/Hamiltonians).

---

## 5. Target Publication Venues & Positioning

| Venue | Primary Angle from Project Cartesian |
| :--- | :--- |
| **POPL / PLDI** | Proof-carrying interval-tightening E-graph CAS (`Abscissa` $\to$ Lean 4 `Axioma` reflection), Fidget trace-pruned SSA compilation, and zero-copy 16-byte Rust/C++23 ABI |
| **SIGGRAPH / TOG** | Certified interval quadtree implicit plotting + spatial tape pruning + real-time bidirectional dual-number Grab-and-Bend manipulation |
| **NeurIPS / ICLR** | Tabula rasa tri-modal `CartesiaNet`, $O(1)$ arity grammar masking guaranteeing 100% syntactic validity, and closed-loop native physics/Lean verification |
| **Computer Physics Communications (CPC)** | Integrated zero-copy symbolic-to-symplectic C++23 framework (Yoshida-4, 2D Klein–Gordon shadow Hamiltonians, unitary SSFM, Schwarzschild GR geodesics, Hénon–Heiles Benettin MLE) with Lean 4 formal invariants |
