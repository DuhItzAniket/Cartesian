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

### Entry 007 — Wave 4 & Wave 5: L4 Colab Pipeline, Maxwell Yee-FDTD, Rotating Kerr GR, Complex Analysis, Python ctypes Bridge & Editorial Overhaul (PRs #30–#35)
- **Date:** 2026-12-24
- **PRs / Commits (all 4/4 CI PASS before merge):**
  - PR #30 (`feat/colab-l4-turnkey-pipeline`) $\to$ squash SHA `d80a37c9025397e8a4ed816920f23ac04dd612159bc16cf4fd99841574540ea7` (CI run `51657033596`); Colab L4 notebook uploaded to Drive File ID `1CXlX0rzQb65S-qw-wsc9jY3j_X_GTYBl`.
  - PR #31 (`docs/github-showcase-banners-community`) $\to$ squash SHA `00db3c6f8f3a706848fec3a6bbc721496bdd754d7ebc8613c11ba8e6852c5132` (CI run `51657036051`).
  - PR #32 (`feat/abscissa-complex-and-domain-coloring`) $\to$ squash SHA `b262381dee4b38569df963577c7cf77822767ef292c37c64572433fe48ba269d` (CI run `51659879389`): `complex.rs`, `complex_plot.rs`, 24/24 Rust tests.
  - PR #33 (`feat/maxwell-kerr-and-axioma-diffn`) $\to$ squash SHA `90e837982f94c69327ed274cf2db160ca2528f13d22d1da8ba225d75e34c0c51` (CI run `51660237466`): `pde_maxwell2d.hpp`, `kerr_geodesic.hpp`, higher-order `AExpr.diffN` in `Axioma/Calculus.lean`.
  - PR #34 (`feat/native-ctypes-bridge-and-cleanup`) $\to$ squash SHA `b88ca11c1e5ad274b1f9e407a662ca6ca8a7d99794174683e486518d2ed5dd08` (CI run `51660385559`): `native_bridge.py` (`sizeof(CartesianInstr)=16`, Yoshida-4 parity `dq=7.34e-14`), editorial pass on `research-ai/` and `studio/`.
  - PR #35 (`docs/deslop-and-visual-plates`) $\to$ squash SHA `c6884ab04690bb8ad84bd19cfaa08fb8969b912ea2c62d1d3bbaf8ef95870088` (CI run `51660600715`); combined `main` push CI run **`51660799890` — 4/4 SUCCESS**.

### Entry 008 — Wave 6: Lean 4 Yee Shadow Hamiltonian Proof, Extended C++/Rust Benchmarks, Live NVIDIA L4 Telemetry, Studio Lab 5 & Paper v3 (PRs #36–#39)
- **Date:** 2026-12-24
- **PRs / Commits (all 4/4 CI PASS before merge):**
  - PR #36 (`feat/yee-lean-proof-and-cpp-bench`) $\to$ squash SHA `43211dede9fb142c8f16f6a521eb3d721fdff31428f04f1bbb44ae11ea3043d5` (CI run `51661867083`)
  - PR #37 (`feat/l4-telemetry-and-studio-lab5`) $\to$ squash SHA `e170e424d1bcc8545a319e1d9a34313952bd5c0ad047fc8c75fb43fe7dedc0f2` (CI run `51662146213`)
  - PR #38 (`feat/complex-bench-and-fig5`) $\to$ squash SHA `641c15198ac00f73c46b02e5119219c330e826fad394e1502099b735ed1ddbd4` (CI run `51662521222`)
  - PR #39 (`docs/paper-v3-l4-and-wave6`) $\to$ squash SHA `7a9057d89f70ef01d922329185d95bde9492c2c2ac2ca51d050506729d8a7ae3` (CI run `51663573007`)
  - Combined `main` push CI at `7a9057d`: Run **`51663776212` — 4/4 SUCCESS** (32/32 Lean 4 Lake jobs, 0 `sorry`s, 24/24 Rust tests, 3/3 CTest suites, 5/5 SVGs).

### Entry 009 — Wave 7 & Hotfix: Completed 20,000-Step L4 Run, Regularized 200k Scaling Pipeline & External Path Fix (PRs #40–#41)
- **Date:** 2026-12-24
- **PRs / Commits (all 4/4 CI PASS before merge):**
  - PR #40 (`feat/l4-20k-results-and-v1-scaling`) $\to$ squash SHA `520d67a552bea6f3f5f67f16696bc76a72f9a6425a5f11cae77acc9f1b4a19d2` (PR CI `51675764779`, `main` push CI `51675980501` — 4/4 SUCCESS); `04_l4_v1_scale_200k.ipynb` uploaded to Drive ID `1LkSIJehNwfpSk_pjwLkr845Ty3zycvFg`.
  - PR #41 (`fix/eval-closed-loop-external-path`) $\to$ squash SHA `510a22b45e26b8cc7642484deaabae809f5c679dba74ec83511a953a2d5f6542` (CI `51705817151` — 4/4 PASS): safe external Drive path handling in `eval_closed_loop.py` and `enable_nested_tensor=False` in `model_spec.py`.

### Entry 010 — Wave 8: 40-Checkpoint L4 Curve, Cell 5 Held-Out Beam Evaluation & Cell 6 Native 35.28M-Param `.ctsn` C++23 Runtime Verification (PR #42)
- **Date:** 2026-12-25
- **PR / Commit:** PR #42 (`feat/l4-eval-native-ctsn-and-40pt-curve`) $\to$ squash SHA `25ba0413700fc9e5b6646f54d4705d0c8512e74819a18a4a478b74fd5342d93d` (PR CI `51709287238`, `main` push CI `51709465454` — 4/4 SUCCESS).
- **Summary:** Upgraded `l4_training_snapshot.json` to all 40 real L4 checkpoints (`35,275,776` params), integrated Cell 5 held-out beam eval (`l4_eval_report.json`: 100.0% valid, 56.39% token overlap) and Cell 6 native C++23 `.ctsn` verification (`l4_native_rt_report.json`: 265 tensors, 135.01 MB, `valid_ast=1`, 12 tokens, `214.73 ms/tok`).

### Entry 011 — Wave 9: Controlled 200k Regularized NVIDIA L4 Scaling Experiment (`l4_implicate_v1_200k`) & Native `cartesia_v1_l4.ctsn` Verification (PR #43)
- **Date:** 2026-12-25
- **PR / Commit:** PR #43 (`feat/l4-v1-200k-scaling-results`) $\to$ squash SHA `3626e16118d9f70e9f588396f9cb433db077a3420906f08df5d2e299897b6970` (PR CI `51740996230`, `main` push CI `51741184169` — 4/4 SUCCESS).

### Entry 012 — Wave 10 (`v0.3.0-alpha`): Lean 4 `Relativity.lean`, 4D Ana–Kata Slicer, 2D Heat/Gray–Scott RD, Branch-Free Interval WGSL, 10.07× Bit-Exact C++23 KV-Cache, Real Neural+LM Ablation & Paper v4 (PRs #44–#46)
- **Date:** 2026-12-25
- **PRs / Commits (all 4/4 CI PASS before merge):**
  - PR #44 (`feat/wave10a-relativity-polytope4d-pde-wgsl`) $\to$ squash SHA `71eb174b28ac46bb46e0d59fc1176ef9400eb9016f827010fdbb1a7e99f8e496` (CI `51744491427`): `Axioma/Relativity.lean` (13 theorems, 35/35 Lake jobs, 0 `sorry`s), `polytope4d.hpp` (4D Tesseract/16-Cell Ana–Kata $\chi=2$ slicer), `pde_rd2d.hpp` (2D Heat $O(\Delta x^2)$ order `2.0018`, Gray–Scott RD `148.0 M cell-ups/s`), `tape.rs` (`emit_wgsl_interval`, 26/26 Rust tests), `wave10_physics_geometry_bench.json`.
  - PR #45 (`feat/wave10b-kvcache-neural-lm-v2-disambig`) $\to$ squash SHA `70deef3d654e3511cbfd7da4bb7390ae2110707bd6290629fcfae79eee0c1985` (PR CI `51744493079`, `main` push CI `51744741856` — 4/4 SUCCESS): C++23 `implicate-rt` Decoder KV-Cache + Encoder Cross-Attention Cache (`10.07×` bit-exact speedup on 35.28M `cartesia_v1_l4.ctsn`, `max_abs_logit_diff=0.0`, `40.39 ms/tok`), `eval_neural_plus_lm.py` + `l4_v1_neural_lm_ablation.json` (`96.88%` skeleton match, `1,927×` median RMSE reduction to `3.0e-6`, `90.62%` high-precision), `<TASK:SYMBOLIC_DIFF>` disambiguation (`vocab_size=292` preserved), `implicate_v2_l4_disambiguated.yaml`, and `05_l4_v2_disambiguated_300k.ipynb` (Drive ID `1tmrpXxj6FKZPDUN43thMw401FxC8G-wN`).
  - PR #46 (`docs/wave10c-fig6-paper-v4-v030-alpha`) $\to$ squash SHA `a37a56df44aeb864dcda7a268f1621256f391c7247eabff36ad652499ff17e20` (PR CI `51746608774`, `main` push CI `51746824864` — 4/4 SUCCESS): Figure 6, Paper v4 (8 tables, 6 SVGs), `v0.3.0-alpha` release docs.
  - PR #47 (`fix/pde-data-rejection-sampling`) $\to$ squash SHA `ba8e499b9c63ac3f898f974d16a76ad4632c7025254f2fa54170166d97a24850` (CI `51751132413` — 4/4 PASS): 32-attempt rejection-sampling retry loop in `pde_data.py` + Cell 3 log surfacing in `05_l4_v2_disambiguated_300k.ipynb`.

### Entry 013 — Wave 11: Completed 300k Task-Disambiguated L4 `v2` Run (`l4_implicate_v2_300k`), 10.61× KV-Cache & `<EOS>` Boundary Fix (PR #48)
- **Date:** 2026-12-25
- **Deliverables:**
  - `benchmarks/results/l4_v2_300k_snapshot.json`: Complete 30,000-step NVIDIA L4 (`bf16`, 60 Drive checkpoints, `~161.3 min`) telemetry for `l4_implicate_v2_300k` (`35,275,776` params, `disambiguate_tasks: true`) + `v0_v1_v2_progression`.
  - `benchmarks/results/l4_v2_300k_neural_lm_ablation.json` (Drive `1Z3lduzL17VjeH4ZHaXfQ0Ii3Wq92iMOo`): 64-sample Neural+LM evaluation showing `<TASK:SYMBOLIC_DIFF>` boosts `symbolic_diff` zero-LM EM `56.25% -> 68.75% (+12.50 pp)` and raw high-precision `87.50% -> 93.75%`, with `100.0%` post-LM recovery on both `explicit_1d` and `symbolic_diff`, 0 task-aliasing errors, `2,693×` continuous median RMSE drop (`1.35e-2 -> 5.0e-6`), and `24/24` SR-Bench recovery.
  - `benchmarks/results/l4_v2_300k_kvcache_bench.json` & `engines/implicate-rt/src/implicate_rt.cpp`: Verified Colab-exported `cartesia_v2_l4.ctsn` (265 tensors, 135.01 MB, SHA-256 `1f38c6ee...`, Drive `1DNL6XLnP85NjURsuCkIOOw0lcWdsilih`) live in C++23 `implicate-rt` (`10,391.9 ms -> 979.27 ms`, **`10.61×` bit-exact speedup**, `40.80 ms/tok`, `max_abs_logit_diff=0.0`, `valid_ast=1`), and fixed off-by-one `<EOS>` slot reservation (`remaining_budget = capped_new - step - 1`).
  - Refreshed Figures 5 & 6 (`benchmarks/generate_figures.py`, `paper/figures/fig5*.svg`, `fig6*.svg`) and synchronized Paper v4, `README.md`, `ROADMAP.md`, `paper/ARTIFACT_CHECKLIST.md`, `CHANGELOG.md`, and this log.

---

## 2. Complete Inventory of Machine-Checked Lean 4 Theorems (`Axioma`, Zero `sorry`s)

All theorems compile cleanly under `leanprover/lean4:v4.37.1` (**35/35 Lake jobs**, 0 warnings, 0 `sorry`/`admit` occurrences across all 9 Lean files):

| Module | Theorem / Lemma | Mathematical Property Verified |
| :--- | :--- | :--- |
| `Axioma.RewriteRules` | `checkRootRule_sound` | All 22 `RuleId` algebraic rewrites preserve exact denotation `lhs.eval env = rhs.eval env` |
| `Axioma.CertChecker` | `checkStepAtPath_sound` | Arbitrary subterm-path lifting of forward/backward rule applications preserves denotation |
| `Axioma.CertChecker` | `verifyChain_sound` | End-to-end translation validation of multi-step `Abscissa` E-Graph rewrite certificates |
| `Axioma.Interval` | `IInterval.add_sound`, `sub_sound`, `neg_sound` | Sound interval inclusion for affine arithmetic operations |
| `Axioma.Interval` | `IInterval.mul_sound` | Sound 4-corner min/max interval multiplication inclusion (`min4`/`max4` + bilinear endpoint lemmas) |
| `Axioma.Interval` | `IInterval.zero_excluded_sound` | Fundamental Certified Plotting Theorem: `lo > 0 ∨ hi < 0 → x ≠ 0` |
| `Axioma.Calculus` | `DualInt.{add_comm, mul_comm, mul_assoc, sq_eq_mul_self}` | Exact commutative ring laws for `ℤ[ε]/(ε²)` dual numbers |
| `Axioma.Calculus` | `dualEval_val_eq_eval`, `dualEval_der_eq_diff_eval`, `diff_add_eval`, `diff_mul_eval`, `diffN_preserves_isPoly`, `dualEval_der_diffN_eq` | Machine-checked equivalence between forward-mode dual-number AD and symbolic differentiation, algebraic linearity, and iterated `k`-th order `diffN` equivalence across all `AExpr.IsPoly` |
| `Axioma.YeeFDTD` | `yeeStep_n_preserves_shadowH`, `yeeStep_det_one`, `yeeShadowH_courant_decomposition`, `yeeShadowH_nonneg_of_courant`, `syncYeeStep_n_preserves_shadowH` | Exact staggered Yee & Velocity-Verlet shadow Hamiltonian conservation, symplectic area preservation (`det = 1`), and discrete Courant stability positivity (`h²·k ≤ 4 → H_shadow ≥ 0`) |
| `Axioma.Relativity` | `rot4{XY,ZW,XW}_preserves_euclideanNormSq`, `rot4XY_ZW_comm`, `rot4_three_plane_preserves_euclideanNormSq`, `lorentzBoost2D_preserves_minkowski`, `lorentzBoost4X_preserves_minkowski{NormSq,Dot}`, `compose_palindromic_reversible` | 13 constructive theorems proving 4D $SO(4)$ planar/3-plane norm preservation, 2D/4D hyperbolic Lorentz boost interval & inner-product invariance, and palindromic symmetric integrator time-reversibility |
| `Axioma.Physics` | `momentum_times_velocity_is_energy`, `force_times_length_is_energy`, `energy_times_time_is_action` | Compile-time SI base dimension identities (`Dim`, `Qty`) |
| `Axioma.Physics` | `invariant_preserved_n_steps`, `invariant_preserved_comp`, `invariant_preserved_comp_n_steps` | Inductive conservation over arbitrary trajectory lengths and composed canonical maps |
| `Axioma.Physics` | `involution_conjugates_repeat`, `involution_conjugates_repeat_sandwich`, `time_reversal_exact_return`, `invariant_preserved_time_reversed` | Time-reversal symmetry (`R ∘ step^n ∘ R = step_inv^n`) and exact forward–reverse return |
| `Axioma.Physics` | `kickMap_preserves_symplecticForm`, `driftMap_preserves_symplecticForm`, `leapfrogStep_preserves_symplecticForm`, `leapfrogStep_n_preserves_symplecticForm`, `leapfrogStep_exact_time_reversal` | Discrete 2D Liouville theorem (`ω(u, v) = q₁p₂ − p₁q₂`) and exact Leapfrog time-reversibility |
| `Axioma.Physics` | `quadForm2D_invariant_*`, `Vec4.parity_timeReversal_comm`, `minkowskiNormSq_invariant_*`, `minkowskiDot_invariant_*`, `euclideanNormSq4D_invariant_*` | Exact invariance of 2D quadratic forms and 4D Euclidean & Minkowski `(-,+,+,+)` norms/inner products under reflections and `P`, `T`, `PT` (`ℤ₂ × ℤ₂`) |

---

## 3. Empirical Benchmark Summary (Waves 2B–11 Measured Results)

All metrics below are reproduced directly from `benchmarks/results/*.json`:

### 3.1 Rust `Abscissa` + `Ordinate` + Lean 4 `Axioma` (`rust_and_lean_benchmarks.json`)
- **Ablation 1 — Proof-Carrying E-Graph Interval Tightening:** 12/12 (100.0%) verified by `axioma-check` (mean replay **10.92 ms**); variable occurrences **57 → 30 (-47.37%)**; 8 implicit 2D curves quadtree evals **11,216 → 8,268 (-26.28%)**, boundary cells **2,834 → 2,080 (-26.61%)** (up to **-50.54%** on cubic).
- **Ablation 2 — Fidget Spatial Tape Specialization (32 circles, depth 6, 16×16 leaf raster):** tape `132 → 15.78` (-88.04%; boundary `-90.41%`), leaf raster **7.62×**, end-to-end **6.92×**.
- **Ablation 3 — Bidirectional Direct Manipulation (`Ordinate` LM):** `quadratic` **10.16 µs** (`1.27e-23`), `sinusoidal` **31.12 µs** (`3.82e-26`), `implicit_circle` **33.91 µs** (`8.68e-23`), `locked_parameter_wave` **33.34 µs** (`4.73e-24`).
- **Benchmark 4 — Throughput:** Zero-copy SSA Tape C++23 **7.55 M/s** (`1.20×` vs Rust `6.28 M/s`, parity `0.0`); Rust synthetic dataset gen **42,358.23 exprs/s** (numeric verified) and **1,747.92 exprs/s** (certified E-graph).
- **Benchmark 5 — Differential Geometry, Complex Analysis & Interval WGSL:**
  - `diff_geom` (200k pts/surface): `unit_sphere` `max_K_err = 5.55e-16`, `0.543 M/s`; `torus_R3_r1` `max_K_err = 1.67e-16`, `0.513 M/s`; `hyperbolic_paraboloid` `max_K_err = 1.11e-16`, `1.228 M/s`.
  - `complex_analysis` (`128×128` domain coloring): `z^3 - 1` `|N-P - 3| = 1.78e-15`, `3.66 ms` (**4.48 Mpx/s**), `max_pos_err = 1.11e-16`; `(z-0.5)/(z+0.5)` `|N-P| = 1.44e-16`, `3.31 ms` (**4.94 Mpx/s**), `pos_err = 0.0`; `exp(z)*sin(z)` `|N-P - 1| = 2.22e-16`, `4.85 ms` (**3.38 Mpx/s**).
  - `Tape::emit_wgsl_interval` (`tape.rs`): Strictly branch-free `vec2<f32>` generalized interval WGSL emitter verified across 26/26 Rust workspace tests.

### 3.2 C++23 Physics, Electromagnetism, GR, Chaos, 3D/4D Geometry & Native `implicate-rt`
- **Symplectic Integrator Ablation:** `stormer_verlet` order **2.00002**, `yoshida4` order **3.99999** (`40×` lower drift than RK4 at `dt=0.04`, `1.93e-11` at `dt=0.005`; zero-copy Tape-VM Yoshida-4 **1.94 M steps/s**).
- **2D PDEs (`pde_wave2d`, `pde_maxwell2d`, `pde_rd2d`):** Klein–Gordon linear `287.69 M cell-ups/s` (`1.62e-14` shadow drift); Maxwell Yee-FDTD `TM_{11}` `231.81 M cell-ups/s` (`6.77e-15` shadow drift); 2D Heat manufactured mode empirical order **`2.00184`** (`p(16→32)=2.00295`, `p(32→64)=2.00074`, **`955.78 M cell-ups/s`**); 2D Gray–Scott RD (`64×64`, 2,000 steps) **`148.01 M cell-ups/s`** (`v_std=0.1081`).
- **Unitary Quantum SSFM:** `N=256`, 1,000 steps → norm drift **4.45e-12** (**29,640 steps/s**, `33.74 ms`).
- **4D Ana–Kata Polytopes (`polytope4d.hpp`):** Tesseract `(16,32,24,8)` & 16-Cell `(8,24,32,16)` (`χ_4 = 0`), 6-plane `SO(4)` max norm drift **`8.88e-16`** / **`4.44e-16`**, 5 watertight `χ = 2` cross-sections in **`183.66 µs`**.
- **Schwarzschild & Kerr GR Geodesics:** Schwarzschild photon sphere `r=3M` (`0.0` radius drift, `1.33e-15` null norm), light bending `b=80M` (`0.17%` vs 2PN); Kerr frame-dragging `a=0.9M` (`b=+4M` escape vs `b=-4M` capture), Lense–Thirring `b=±200M` (**0.14%** vs 3PN).
- **Hénon–Heiles Chaos & 3D Marching Tetrahedra:** Regular `E=1/12` `MLE = 3.27e-5` vs Chaotic `E=1/6` `MLE = 0.0993` (`3,033×`); Sphere (`χ=2`, `9.02 ms`, area err `0.088%`) & Torus (`χ=0`, `14.22 ms`, area err `0.087%`).
- **Native KV-Cached C++23 `implicate-rt`:** Real 35.28M `.ctsn` (265 tensors, 135.01 MB): `cartesia_v1_l4.ctsn` `9,762.43 ms → 969.44 ms` (**`10.07×`**, `40.39 ms/tok`); `cartesia_v2_l4.ctsn` `10,391.9 ms → 979.27 ms` (**`10.61×`**, `40.80 ms/tok`), both bit-exact (`max_abs_logit_diff = 0.0`, `tokens_identical = true`, `valid_ast = true`).

### 3.3 Axis 6 `Implicate`: 3-Stage Scaling (`v0 → v1 → v2`) & Real Neural+LM Ablations
- **$O(1)$ Grammar Masking & `Cartesian-SR-Bench`:** Unmasked **0.05%** vs masked **100.00%** (`7.12 µs/step`); 292-token compression **2.59×**; SR-Bench **24/24 (100.0%)** exact recovery (`-2.3835 → 1.0000` $R^2$, max RMSE `1.69e-12`).
- **3-Point Controlled Scaling (`35,275,776` params, NVIDIA L4 `bf16`):**
  - `v0` (20k aliased, 20k steps): `best_val=0.5602` / `final=1.8094` / `tok_acc=83.53%` / `100.0%` valid.
  - `v1` (200k aliased, 25k steps): `best_val=0.2959` (`-47.19%`) / `final=0.2997` (`-83.44%`) / `tok_acc=90.40%` / `symbolic_diff` EM `56.25%` / `100.0%` valid.
  - `v2` (300k disambiguated, 30k steps): **`best_val=0.2597` (`-53.65%` vs `v0`, `-12.23%` vs `v1`)** / **`final=0.2597` (`-85.65%`)** / **`tok_acc=91.32%` (`+7.79 pp`)** / **`symbolic_diff` EM `68.75%` (`+12.50 pp`)** & raw HP **`93.75%`** / `100.0%` valid.
- **End-to-End Trained Neural+LM Ablations ($B=3, N=64$):**
  - `v1`: `96.88%` skeleton match, continuous median RMSE `5.78e-3 → 3.0e-6` (**`1,927×`**), overall HP `73.44% → 90.62%` (`14.03 ms`).
  - `v2`: `92.19%` skeleton match (`100.0%` `explicit_1d`, 0 aliasing), continuous median RMSE `1.35e-2 → 5.0e-6` (**`2,693×`**), overall HP `68.75% → 81.25%` (`100.0%` post-LM on both `explicit_1d` and `symbolic_diff`, `12.20 ms`).

---

## 4. Google Drive Storage Vault Asset Registry

- **Vault Root:** `MyDrive/Cartesian/` (`1ZOnzgUAOw-AEErVlasBLVEhR6a5zNPS-`)
- **Notebooks (`1bP4v6vEyaiTJV_MpHWazED-rxAP5zcHp`):**
  - `00_cartesian_colab_bootstrap.ipynb` (Phase 0 bootstrap)
  - `01_train_implicate_nano.ipynb` (`1h7hYNTvfFtbe3TMBi-uHSgrwHOrhwini`, Phase 5 Nano trainer)
  - `02_train_implicate_physics_pde.ipynb` (`1pSUi7-g9qWF5Nqb13flqmwJR7Nfy350-`, Phase 6 Physics PDE trainer + `.ctsn` export)
  - `03_l4_full_training_and_eval.ipynb` (`1CXlX0rzQb65S-qw-wsc9jY3j_X_GTYBl`, NVIDIA L4 `bf16` 20k training, evaluation & native `.ctsn` test)
  - `04_l4_v1_scale_200k.ipynb` (`1LkSIJehNwfpSk_pjwLkr845Ty3zycvFg`, Regularized 200k-sample NVIDIA L4 `bf16` scaling pipeline)
  - `05_l4_v2_disambiguated_300k.ipynb` (`1tmrpXxj6FKZPDUN43thMw401FxC8G-wN`, Task-disambiguated `<TASK:SYMBOLIC_DIFF>` 300k L4 pipeline + Neural+LM & KV-cache bench)
- **Datasets (`1lknF98-117c8FHe-DqqHIeneNXLe9ROA`):**
  - `math_symbolic_v0_5k/` (`1-DsfpZvI4ItecrVz897HpPDK8Y0uyCon` — 5,000 verified samples, 5 shards + `manifest.json`)
  - `l4_multitask_v1/` (`1O_qyASbpnwWlnd4Jn4VBBu8SeBQCG83N` — 20,000 verified math + PDE samples, 20 shards + `manifest.json` `1VwnGlZQq3CcgT3n2-9ZI_fuGYZxOrNnc`)
  - `l4_multitask_v1_200k/` (`1fqsX_ZW_OFU-Y_MU_gnTfAVmTgrel-RX` — 200,000 verified math + PDE samples, 40 shards + `manifest.json`)
  - `l4_multitask_v2_disambiguated_300k/` (`1X6UwaHJqB1EnMqCPOgKz6G64_4wkknjF` — 300,000 task-disambiguated math + PDE samples, 60 shards + `manifest.json`)
- **Runs (`1mU75gzrHf4Gdm_M8Gg2wIgYEwFFAqryB`):**
  - `l4_implicate_v1/` (`1ZCQdqn2bGqU5CZr9WVslrOiVmJGJzbfx` — `best.pt` `1zzz_bptOmMpzork9nIgwt3L3EDSMsJUt`, `latest.pt` `1THK8a3BY1SmwJDzL3AEKvU_uSlswEmR6`, `run_state.json` `1OoKa5ewbNUGOKlTjhd_A39DkGsitP15Z`, `metrics.jsonl` `14WZ0Y112kwCWNnIYZnHmuOqDnBtFiAhg`, `l4_eval_report.json` `1oSVDB7OwD1gtiFWr8cAAc6l7BHxNXRpc`, `closed_loop_sr_bench_eval.json` `1sv7YHWMHUye2MeNNfbRzfXEeWT6VRggO`)
  - `l4_implicate_v1_200k/` (`1MIYt0qd0TgbxerRoxPxyLLcvfGJ-uGkb` — `best.pt` `1oyrePL2BWSyCRNmFkwa2YGOcmOSB3TXH`, `latest.pt` `1tTFYPw-FQ2Zd9k1DT8caHRu30qvZGxuJ`, `run_state.json` `1ELTSCByqwbXqNb48ZNIcuE_iWkIF1RQq`, `metrics.jsonl` `1MpoMgjVU_Uh7A_Vk_G8WOL8tH0Jx1pe4`, `l4_v1_eval_report.json` `1t47MuYtLc_bKxKZZSKf45DFrsn3zoi23`, `closed_loop_sr_bench_eval.json` `1a8pEZPk1IMRgCHseKgN5ik3fpQrwu3MD`)
  - `l4_implicate_v2_300k/` (`1lcsnNGputdTaBJwsyUI-6OwI5xW18Tns` — `checkpoints/` `1Qk0H9VqVCl-2LX5ibMyAoPSFHRblE9aG`, `best.pt` `10iJnpQq-apKxAcSqXXJAx3BVoIfi447C`, `latest.pt` `1F1u_SLxSJRC1wO5szj5XHCU06EAvlRGL`, `run_state.json` `1O8xSGQK86ZXkt8JJKsBIb_R9t1nh8zlM`, `metrics.jsonl` `1BcwKZRWPUmlUT0CHHwE4_91sVwDh-66C`, `l4_v2_neural_lm_ablation.json` `1Z3lduzL17VjeH4ZHaXfQ0Ii3Wq92iMOo`, `closed_loop_sr_bench_eval.json` `1C6iLVSC3Pb0wopsR_18XRR3v1_HTrJ8J`)
- **Releases (`1ZkDWq2ZYL0apGK1PSgVfjs89u3yy-xjG`):**
  - `implicate_v0_l4/` (`1qwRzVqPdPy7lVHUamfMDj2ZOjt10S6Nu`) $\to$ `cartesia_v0_l4.ctsn` (`1TQEJqclanukbDHfkgsIvqs6K0yRoCaPY`, 135.01 MB, 265 tensors, SHA-256 `1c93df0a3f8a85e53776b86e2aa24a517e575811cef06d3c0f9aabc9e3574a27`)
  - `implicate_v1_l4/` (`196uYi9x064Oh1XbeTEyCZmNo-HbPoBUi`) $\to$ `cartesia_v1_l4.ctsn` (`1EeU1Tg8LIVC2CEE3iE07XIeqqlxlt8MB`, 135.01 MB, 265 tensors, SHA-256 `e456d860f91e7af7ac23019ab638d3ab5b66ef2d94996a7dac75d7db99c53f38`)
  - `implicate_v2_l4/` (`1WuzutpdQsB88eG0ZNSZonPBwh6Mwdc-Z`) $\to$ `cartesia_v2_l4.ctsn` (`1DNL6XLnP85NjURsuCkIOOw0lcWdsilih`, 135.01 MB, 265 tensors, SHA-256 `1f38c6ee1b89468423430aea1626ae0299b87c62e62180427bd8ea6263c2c8cf`)
- **Benchmarks (`1OR3DrbpUbUUqomzv3BNVBkEjXCCoF2kS`):**
  - `cartesian_sr_bench.json` (`1Mc9LZf1p2yf9ThfvxKamP3tAE3ZYNbZz` — 24 curated held-out problems across 3 tracks).

---

## 5. Target Publication Venues & Positioning

| Venue | Primary Angle from Project Cartesian |
| :--- | :--- |
| **POPL / PLDI** | Proof-carrying interval-tightening E-graph CAS (`Abscissa` $\to$ Lean 4 `Axioma` reflection), Fidget trace-pruned SSA compilation, and zero-copy 16-byte Rust/C++23 ABI |
| **SIGGRAPH / TOG** | Certified interval quadtree implicit plotting + spatial tape pruning + real-time bidirectional dual-number Grab-and-Bend manipulation |
| **NeurIPS / ICLR** | Tabula rasa tri-modal `CartesiaNet`, $O(1)$ arity grammar masking guaranteeing 100% syntactic validity, and closed-loop native physics/Lean verification |
| **Computer Physics Communications (CPC)** | Integrated zero-copy symbolic-to-symplectic C++23 framework (Yoshida-4, 2D Klein–Gordon shadow Hamiltonians, unitary SSFM, Schwarzschild GR geodesics, Hénon–Heiles Benettin MLE) with Lean 4 formal invariants |
