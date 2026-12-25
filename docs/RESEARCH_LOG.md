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
- **PR / Commit:** PR #48 (`feat/l4-v2-300k-disambiguated-and-eos-budget-fix`) $\to$ squash SHA `9a203b37ba0ba943751fe723bf6711df3c24c973adc4c42fa6481529239dfd0b` (PR CI `51780839170`, `main` push CI `51781015301` — 4/4 SUCCESS).

### Entry 014 — Wave 12 (`v0.4.0-alpha`): Lean 4 `Symplectic.lean` & 28 Rules, Rust Affine Arithmetic, 2D Incompressible Navier–Stokes, 23.37× INT8 KV-Cache & Native Beam Search, `MiniF2F-Cartesian` Prover, 6-Lab Studio & Paper v5 (PRs #49–#51)
- **Date:** 2026-12-25
- **PRs / Commits (all 4/4 CI PASS before merge):**
  - PR #49 (`feat/wave12a-symplectic-proofs-affine-ns2d`) $\to$ squash SHA `d728d8831b0dbfc46e457c0a525b61d5d5c04cdee3f19105dc25db771f675a8f` (CI `51783797962`): `Axioma/Symplectic.lean` (16 theorems, 38/38 Lake jobs, 0 `sorry`s), `RewriteRules.lean` (22 → 28 verified rules), Rust `abscissa/src/affine.rs` + `ordinate::certified_plot_2d_affine` (`-56.11%` width, `-35.32%` quadtree evals, 29/29 Rust tests), C++23 `pde_ns2d.hpp` (2D Taylor–Green Navier–Stokes `p = 1.9970`, `div ≤ 1.05e-15`), `wave12_affine_ns2d_bench.json`.
  - PR #50 (`feat/wave12b-int8-beam-studio6-prover`) $\to$ squash SHA `640517125f22aafaea8e27fa7b7355c11b6f3816df0870ba1c12fdeb7b817328` (PR CI `51783808712`, `main` push CI `51784026621` — 4/4 SUCCESS): Per-row symmetric INT8 KV-Cache (`3.92×` RAM, `23.37×` vs uncached, `17.59 ms/tok`, `cos = 0.999985`) & native C++23 `B=3` beam search (`653.36 ms`, `3.38×`), `lean_prover_bench.py` (`MiniF2F-Cartesian` `41.67% → 91.67%` `pass@8`, `100.0%` Lean soundness), 6-Lab + Sketch Pad Studio (105/105 DOM IDs), `wave12_implicate_rt_prover_bench.json`.
  - PR #51 (`docs/wave12c-fig7-paper-v5-v040-alpha`) $\to$ squash SHA `6c3a3dbfb0202194c0b4d88adc68f5552a6ecb43abf1ba543808aebe0325dfd1` (PR CI `51786114851`, `main` push CI `51786314057` — 4/4 SUCCESS): Figure 7, Paper v5, `./scripts/reproduce_paper.sh`, `v0.4.0-alpha`, 10 completed issues closed.

### Entry 015 — Wave 13 (`v0.5.0-alpha`): 46.29M Physics Colab, Implicit-1K, PDEBench-OOD, AI Feynman-30, Rust 19k/s Exporter, Lean Proof Factory, Unified Studio Server & Compiled 20-Page Paper v6 PDF (PRs #52–#55)
- **Date:** 2026-12-25
- **PRs / Commits (all 4/4 CI PASS before merge; Milestones M0–M4 CLOSED):**
  - PR #52 (`feat/implicate-physics-45m-colab`) $\to$ squash SHA `61c6be19a4207b47b3eafd3bafe0540c4a08ae0d1c8afc7b50c6398e44b51c67` (CI `51824844295`): `implicate_v1_physics_45m.yaml` (**46,286,336** params) and `06_l4_implicate_physics_45m.ipynb` (Drive `1S9urZi9VUvpVNYZ9_ToztlMUBFhbODzs`).
  - PR #53 (`feat/wave13a-implicit1k-pdebench-rust-exporter`) $\to$ squash SHA `95a847172745d8ee15b859575ce905de9dbad1045ecc03c86f5866d7743b2e46` (CI `51826146078`): `bench_implicit1k.rs` (1,000 curves, 0 missed, 8,467 curves/s IA, -43.00% correlated boundary cells), `cartesian-cli export-dataset` (19,069.61 samples/s, 30/30 Rust tests), `bench_pdebench_ood.cpp` (24 regimes, Heat2D `1,024.28 M/s`, NS2D `Re 5..200`, Maxwell `1.02e-14`), `wave13_community_benchmarks.json`.
  - PR #54 (`feat/wave13b-feynman-lean-factory-studio-server`) $\to$ squash SHA `5e04e89bd17131583bfe78c3f936efce1a4ea40b474c430084b3bf59ec30baa9` (PR CI `51826155812`, `main` push CI `51826360836` — 4/4 SUCCESS): `feynman_bench.py` (AI Feynman-30: `30/30` clean `R²=1.0` & `30/30` 1%-noisy `R²=0.999991`), `lean_proof_factory.py` (`100/100` live-verified at `112.09 proofs/s`), `studio/server.py` (4/4 REST endpoints HTTP 200 in `2.74–25.47 ms`), `wave13_feynman_prover_workstation.json`.
  - PR #55 (`docs/wave13c-fig8-paper-v6-pdf-v050-alpha`) $\to$ squash SHA `8103da399a2673965d4b3e1c4919deac5d12e5f43a730184eb8373afac3623e0` (PR CI `51828475937`, `main` push CI `51828941496` — 4/4 SUCCESS): Figure 8, Paper v6, `paper/build_pdf.sh`, 20-page `cartesian_paper.pdf` + `cartesian_arxiv_v050.tar.gz`, `v0.5.0-alpha`.

### Entry 016 — Wave 14 (`v0.6.0-alpha`): Completed Phase 6 46.29M Physics & Multi-Task Discovery L4 Run (`l4_implicate_physics_45m`), 20.28× INT8 C++23 Runtime & Paper v0.6.0 PDF (PR #56)
- **Date:** 2026-12-25
- **Deliverables:**
  - `benchmarks/results/l4_physics_45m_snapshot.json`: Complete **50/50** real L4 checkpoints (`step 500..25,000`, `46,286,336` params, `~80.0 min` on NVIDIA L4 `bf16`, `best_val_loss = 0.3892` at step 24,500, `train_loss = 0.3659`, train–val gap `0.023`, `val tok_acc = 88.19%`, `100.0%` valid) + `four_stage_scaling_comparison`.
  - `benchmarks/results/l4_physics_45m_eval_report.json` (Drive `1AClf5tTBNTLKnWCnWrS33OmB8FVVQ7aC`) & `l4_physics_45m_neural_lm_ablation.json` (Drive `1BfUiADD9_TjNyv9kT-46luoZ037eZBEz`): 6-system PDE/Hamiltonian beam (`B=3, N=66`, `100.0%` valid, `86.93%` overlap: `harmonic 94.44%`, `pendulum 94.37%`, `burgers 92.19%`, `anharmonic 88.43%`, `wave 81.82%`, `heat 76.14%`, `implicit_2d 96.15%`); 64-sample Neural+LM (`43.75% -> 78.12%` HP, `2,240×` median RMSE drop, `100.0%` post-LM on `explicit_1d` [`12,669×`] & `symbolic_diff`, `24/24` SR-Bench).
  - `benchmarks/results/l4_physics_45m_rt_bench.json`: Verified real 46.29M `cartesia_physics_45m_l4.ctsn` (229 tensors, 177.15 MB, SHA-256 `f5a42a61...`, Drive `1ntUd68suZtq0chzxE_WKgDzGDxuUXnLd`) live in C++23 `implicate-rt`: `3.93×` RAM (`177.14 -> 45.08 MB`), INT8 KV `553.62 ms` (`24.07 ms/tok` = `41.5 tok/s`, **`20.28×`** vs uncached, `2.26×` vs FP32 KV, `cos = 0.999993`), `B=3` INT8 beam `861.84 ms` (`3.08×`, `valid_ast=1`).
  - Refreshed Figures 5 & 7 (`benchmarks/generate_figures.py`, `paper/figures/{fig5,fig7}.svg`), updated Paper (`paper/cartesian_paper.tex`) & `paper/build_pdf.sh`, built 19-page `cartesian_paper.pdf` (Drive `1GizGif5baMd-yyyWLzy8GmlGKPfMMqWZ`) + `cartesian_arxiv_v060.tar.gz` (Drive `1MhKreKCn0QvklMtQuFwDHUG38NhBcxC8`) under `/Cartesian/releases/paper_v0.6.0/` (`12k_ufr-W6_T6sl0kBM3jyPBb6p_4_ZMa`), and updated `README.md`, `ROADMAP.md`, `paper/ARTIFACT_CHECKLIST.md`, `CHANGELOG.md` (`v0.6.0-alpha`), and this log.

---

## 2. Complete Inventory of Machine-Checked Lean 4 Theorems (`Axioma`, Zero `sorry`s)

All theorems compile cleanly under `leanprover/lean4:v4.37.1` (**38/38 Lake jobs**, 0 warnings, 0 `sorry`/`admit` occurrences across all 10 Lean files):

| Module | Theorem / Lemma | Mathematical Property Verified |
| :--- | :--- | :--- |
| `Axioma.RewriteRules` | `checkRootRule_sound` | All 28 `RuleId` algebraic rewrites preserve exact denotation `lhs.eval env = rhs.eval env` |
| `Axioma.CertChecker` | `checkStepAtPath_sound` | Arbitrary subterm-path lifting of forward/backward rule applications preserves denotation |
| `Axioma.CertChecker` | `verifyChain_sound` | End-to-end translation validation of multi-step `Abscissa` E-Graph rewrite certificates |
| `Axioma.Interval` | `IInterval.add_sound`, `sub_sound`, `neg_sound` | Sound interval inclusion for affine arithmetic operations |
| `Axioma.Interval` | `IInterval.mul_sound` | Sound 4-corner min/max interval multiplication inclusion (`min4`/`max4` + bilinear endpoint lemmas) |
| `Axioma.Interval` | `IInterval.zero_excluded_sound` | Fundamental Certified Plotting Theorem: `lo > 0 ∨ hi < 0 → x ≠ 0` |
| `Axioma.Calculus` | `DualInt.{add_comm, mul_comm, mul_assoc, sq_eq_mul_self}` | Exact commutative ring laws for `ℤ[ε]/(ε²)` dual numbers |
| `Axioma.Calculus` | `dualEval_val_eq_eval`, `dualEval_der_eq_diff_eval`, `diff_add_eval`, `diff_mul_eval`, `diffN_preserves_isPoly`, `dualEval_der_diffN_eq` | Machine-checked equivalence between forward-mode dual-number AD and symbolic differentiation, algebraic linearity, and iterated `k`-th order `diffN` equivalence across all `AExpr.IsPoly` |
| `Axioma.YeeFDTD` | `yeeStep_n_preserves_shadowH`, `yeeStep_det_one`, `yeeShadowH_courant_decomposition`, `yeeShadowH_nonneg_of_courant`, `syncYeeStep_n_preserves_shadowH` | Exact staggered Yee & Velocity-Verlet shadow Hamiltonian conservation, symplectic area preservation (`det = 1`), and discrete Courant stability positivity (`h²·k ≤ 4 → H_shadow ≥ 0`) |
| `Axioma.Relativity` | `rot4{XY,ZW,XW}_preserves_euclideanNormSq`, `rot4XY_ZW_comm`, `rot4_three_plane_preserves_euclideanNormSq`, `lorentzBoost2D_preserves_minkowski`, `lorentzBoost4X_preserves_minkowski{NormSq,Dot}`, `compose_palindromic_reversible` | 13 constructive theorems proving 4D $SO(4)$ planar/3-plane norm preservation, 2D/4D hyperbolic Lorentz boost interval & inner-product invariance, and palindromic symmetric integrator time-reversibility |
| `Axioma.Symplectic` | `det2_mul`, `unit_det_preserves_omega`, `driftMat_det_one`, `kickMat_det_one`, `composeStages_det_one`, `yoshida4Mat_det_one`, `yoshida_n_steps_preserves_omega` | 16 constructive theorems proving $2\times 2$ Jacobian determinant multiplicativity and exact canonical 2-form preservation for arbitrary drift–kick splitting & $n$-step Yoshida-4 integrators |
| `Axioma.Physics` | `momentum_times_velocity_is_energy`, `force_times_length_is_energy`, `energy_times_time_is_action` | Compile-time SI base dimension identities (`Dim`, `Qty`) |
| `Axioma.Physics` | `invariant_preserved_n_steps`, `invariant_preserved_comp`, `invariant_preserved_comp_n_steps` | Inductive conservation over arbitrary trajectory lengths and composed canonical maps |
| `Axioma.Physics` | `involution_conjugates_repeat`, `involution_conjugates_repeat_sandwich`, `time_reversal_exact_return`, `invariant_preserved_time_reversed` | Time-reversal symmetry (`R ∘ step^n ∘ R = step_inv^n`) and exact forward–reverse return |
| `Axioma.Physics` | `kickMap_preserves_symplecticForm`, `driftMap_preserves_symplecticForm`, `leapfrogStep_preserves_symplecticForm`, `leapfrogStep_n_preserves_symplecticForm`, `leapfrogStep_exact_time_reversal` | Discrete 2D Liouville theorem (`ω(u, v) = q₁p₂ − p₁q₂`) and exact Leapfrog time-reversibility |
| `Axioma.Physics` | `quadForm2D_invariant_*`, `Vec4.parity_timeReversal_comm`, `minkowskiNormSq_invariant_*`, `minkowskiDot_invariant_*`, `euclideanNormSq4D_invariant_*` | Exact invariance of 2D quadratic forms and 4D Euclidean & Minkowski `(-,+,+,+)` norms/inner products under reflections and `P`, `T`, `PT` (`ℤ₂ × ℤ₂`) |

---

## 3. Empirical Benchmark Summary (Waves 2B–14 Measured Results)

All metrics below are reproduced directly from `benchmarks/results/*.json`:

### 3.1 Rust `Abscissa` + `Ordinate` + Lean 4 `Axioma`
- **Ablation 1 — Proof-Carrying E-Graph Interval Tightening:** 12/12 (100.0%) verified by `axioma-check` (mean replay **10.92 ms**); variable occurrences **57 → 30 (-47.37%)**; 8 implicit 2D curves quadtree evals **11,216 → 8,268 (-26.28%)**, boundary cells **2,834 → 2,080 (-26.61%)** (up to **-50.54%** on cubic).
- **True Affine Arithmetic (`affine.rs`, `wave12_affine_ns2d_bench.json`):** 6-expression box total width **43.59 → 19.13 (-56.11%)** (`x^2 - x` `-87.50%`, `x(1-x)+y(1-y)` `-75.00%`); 2D quadtree (`max_depth=7`, 4 curves) evals **7,328 → 4,740 (-35.32%)**, boundary cells **1,866 → 1,080 (-42.12%)** (up to `-59.31%` evals / `-63.37%` boundary cells).
- **`Implicit-1K` Certified 2D Benchmark (`wave13_community_benchmarks.json`):** 1,000 curves (5 families × 200), **0/1,000 missed curves**, **0/200 zero-sign-change FN**, `8,467.22 curves/s` (IA), Affine cuts correlated polynomial evals `-35.88%` and boundary cells **`-43.00%`**.
- **Ablation 2 & 3 — Fidget Pruning & Direct Manipulation:** Fidget tape `132 → 15.78` (-88.04%), leaf raster **7.62×**, end-to-end **6.92×**; LM direct manipulation residuals `$10^{-23}$–$10^{-26}$` in `10.16–33.91 µs`.
- **Throughput, DiffGeom, Complex, Interval WGSL & Fast Exporter:** Zero-copy SSA Tape C++23 **7.55 M/s** (`1.20×` vs Rust, parity `0.0`); `cartesian-cli export-dataset` **19,069.61 disambiguated samples/s** (`50k` in `2.622 s`, `10M` projected `8.74 min`); DiffGeom `max_K_err ≤ 5.55e-16`; Complex `|N-P| ≤ 1.78e-15` (`128²` plot up to `4.94 Mpx/s`); branch-free `emit_wgsl_interval` verified across 30/30 Rust tests.

### 3.2 C++23 Physics, Fluids, Electromagnetism, GR, Chaos, 3D/4D Geometry & Native `implicate-rt`
- **Symplectic Integrator Ablation:** `stormer_verlet` order **2.00002**, `yoshida4` order **3.99999** (`40×` lower drift than RK4 at `dt=0.04`, `1.93e-11` at `dt=0.005`; zero-copy Tape-VM Yoshida-4 **1.94 M steps/s**).
- **2D PDEs & 24-Regime PDEBench-OOD (`wave13_community_benchmarks.json`):** Heat2D (`D ∈ [0.005, 0.2]`) `rel L2 ≤ 6.34e-5`, peak **`1,024.28 M cell-ups/s`**; Klein–Gordon (`m ∈ [0.1, 4.0]`) shadow drift `≤ 2.22e-14`, peak **`330.87 M/s`**; Maxwell Yee PEC modes `(1,1)..(3,2)` shadow drift `≤ 1.02e-14`, peak **`259.32 M/s`**; 2D Gray–Scott RD **`148.01 M/s`**; 2D Navier–Stokes Taylor–Green (`Re ∈ [5, 200]`) empirical order **`1.9970`**, `rel L2 ≤ 1.61e-4`, `max |∇·u| ≤ 1.28e-15`, peak `2.18 M/s`.
- **Unitary Quantum SSFM, 4D Ana–Kata, GR, Chaos & 3D Meshing:** SSFM norm drift **4.45e-12**; 4D Tesseract/16-Cell `SO(4)` drift `≤ 8.88e-16`, 5 watertight `χ = 2` slices in `183.66 µs`; Schwarzschild photon sphere `0.0` drift; Kerr Lense–Thirring `0.14%`; Hénon–Heiles MLE `3,033×` separation; Marching Tetrahedra Sphere (`χ=2`) & Torus (`χ=0`) area err `0.087–0.088%`.
- **Native INT8 KV-Cached & Beam-Search C++23 `implicate-rt` (35.28M `v2` & 46.29M `physics-45m`):**
  - `cartesia_v2_l4.ctsn` (35.28M, 265t): RAM `134.99 → 34.47 MB` (**`3.92×`**), INT8 greedy `422.21 ms` (**`17.59 ms/tok`**, **`23.37×`** vs uncached, `cos = 0.999985`), `B=3` beam `653.36 ms` (**`3.38×`**).
  - `cartesia_physics_45m_l4.ctsn` (46.29M, 229t): RAM `177.14 → 45.08 MB` (**`3.93×`**), INT8 greedy `553.62 ms` (**`24.07 ms/tok`**, **`20.28×`** vs uncached, `2.26×` vs FP32 KV, `cos = 0.999993`), `B=3` beam `861.84 ms` (**`3.08×`**, `valid_ast = 1`).

### 3.3 Axis 6 `Implicate`, Phase 6 Physics Discovery, AI Feynman-30, Lean Prover & Studio Server
- **$O(1)$ Grammar Masking, `Cartesian-SR-Bench` & AI Feynman-30:** Unmasked `0.05%` vs masked **`100.00%`**; SR-Bench **24/24** exact recovery; **AI Feynman-30**: `30/30 (100%)` valid in `vocab=292`, Clean **`30/30` (`R²=1.000000`, `745.17 µs`)**, Noisy 1% **`30/30` (`R²=0.999991`, `2.13 ms`)**.
- **4-Stage L4 Scaling (`v0 → v1 → v2 → physics-45m`) & Neural+LM:** `v2` (35.28M/300k) reaches `best/final val_loss = 0.2597` (`-85.65%` vs `v0`), `val tok_acc = 91.32%`, `symbolic_diff` EM `68.75%`; `physics-45m` (46.29M/200k 60%-PDE, 50 ckpts) achieves `val_loss = 0.3892` (train–val gap `0.023`), 6-PDE beam overlap **`86.93%`** (`harmonic 94.44%`, `pendulum 94.37%`, `burgers 92.19%`, `anharmonic 88.43%`, `wave 81.82%`, `heat 76.14%`, `implicit_2d 96.15%`), and 64-sample Neural+LM `43.75% → 78.12%` HP (`2,240×` median RMSE drop, `12,669×` on `explicit_1d`).
- **Live Lean 4 `MiniF2F-Cartesian`, Proof Factory & Studio Server:** `MiniF2F-Cartesian` **`pass@1 41.67% → pass@8 91.67%`** (`100.0%` soundness); `lean_proof_factory.py` **`100/100` live-verified at `112.09 proofs/s`**; `studio/server.py` **4/4 REST endpoints HTTP 200** (`health 2.74 ms`, `eval-expr 3.57 ms`, `verify-rewrite 11.49 ms [Lean=True]`, `infer-sketch 25.47 ms [R²=1.0]`).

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
  - `06_l4_implicate_physics_45m.ipynb` (`1S9urZi9VUvpVNYZ9_ToztlMUBFhbODzs`, 46.29M-parameter Physics & Multi-Task L4 pipeline)
- **Datasets (`1lknF98-117c8FHe-DqqHIeneNXLe9ROA`):**
  - `math_symbolic_v0_5k/` (`1-DsfpZvI4ItecrVz897HpPDK8Y0uyCon` — 5,000 verified samples, 5 shards + `manifest.json`)
  - `l4_multitask_v1/` (`1O_qyASbpnwWlnd4Jn4VBBu8SeBQCG83N` — 20,000 verified math + PDE samples, 20 shards + `manifest.json` `1VwnGlZQq3CcgT3n2-9ZI_fuGYZxOrNnc`)
  - `l4_multitask_v1_200k/` (`1fqsX_ZW_OFU-Y_MU_gnTfAVmTgrel-RX` — 200,000 verified math + PDE samples, 40 shards + `manifest.json`)
  - `l4_multitask_v2_disambiguated_300k/` (`1X6UwaHJqB1EnMqCPOgKz6G64_4wkknjF` — 300,000 task-disambiguated math + PDE samples, 60 shards + `manifest.json`)
  - `l4_physics_v1_200k/` (`1_0rJZB_ikmQqy0ur_Lu1csAknRr7RTHq` — 200,000 physics-heavy samples: 120k PDE/Hamiltonian + 80k disambiguated math, 40 shards + `manifest.json`)
- **Runs (`1mU75gzrHf4Gdm_M8Gg2wIgYEwFFAqryB`):**
  - `l4_implicate_v1/` (`1ZCQdqn2bGqU5CZr9WVslrOiVmJGJzbfx` — `best.pt` `1zzz_bptOmMpzork9nIgwt3L3EDSMsJUt`, `latest.pt` `1THK8a3BY1SmwJDzL3AEKvU_uSlswEmR6`, `run_state.json` `1OoKa5ewbNUGOKlTjhd_A39DkGsitP15Z`, `metrics.jsonl` `14WZ0Y112kwCWNnIYZnHmuOqDnBtFiAhg`, `l4_eval_report.json` `1oSVDB7OwD1gtiFWr8cAAc6l7BHxNXRpc`, `closed_loop_sr_bench_eval.json` `1sv7YHWMHUye2MeNNfbRzfXEeWT6VRggO`)
  - `l4_implicate_v1_200k/` (`1MIYt0qd0TgbxerRoxPxyLLcvfGJ-uGkb` — `best.pt` `1oyrePL2BWSyCRNmFkwa2YGOcmOSB3TXH`, `latest.pt` `1tTFYPw-FQ2Zd9k1DT8caHRu30qvZGxuJ`, `run_state.json` `1ELTSCByqwbXqNb48ZNIcuE_iWkIF1RQq`, `metrics.jsonl` `1MpoMgjVU_Uh7A_Vk_G8WOL8tH0Jx1pe4`, `l4_v1_eval_report.json` `1t47MuYtLc_bKxKZZSKf45DFrsn3zoi23`, `closed_loop_sr_bench_eval.json` `1a8pEZPk1IMRgCHseKgN5ik3fpQrwu3MD`)
  - `l4_implicate_v2_300k/` (`1lcsnNGputdTaBJwsyUI-6OwI5xW18Tns` — `checkpoints/` `1Qk0H9VqVCl-2LX5ibMyAoPSFHRblE9aG`, `best.pt` `10iJnpQq-apKxAcSqXXJAx3BVoIfi447C`, `latest.pt` `1F1u_SLxSJRC1wO5szj5XHCU06EAvlRGL`, `run_state.json` `1O8xSGQK86ZXkt8JJKsBIb_R9t1nh8zlM`, `metrics.jsonl` `1BcwKZRWPUmlUT0CHHwE4_91sVwDh-66C`, `l4_v2_neural_lm_ablation.json` `1Z3lduzL17VjeH4ZHaXfQ0Ii3Wq92iMOo`, `closed_loop_sr_bench_eval.json` `1C6iLVSC3Pb0wopsR_18XRR3v1_HTrJ8J`)
  - `l4_implicate_physics_45m/` (`1tNm3wtSMVpOBCOmgd-pCiAKla25wbHYe` — `checkpoints/` `1b__3aOdV_G4vbPqt68nT86vaJFoZhI85`, `best.pt` `1AzD0XcdeC4rw9r2Es9MMSGMIFKBLrHEe`, `latest.pt` `1u9oUglP3sVcvDK34Jg7IE0lL-MLtcMD0`, `run_state.json` `1mcz9StKjPOk3D7rAXui7iHYuq8mHcJh7`, `metrics.jsonl` `1RTaeFo6TFe54raPiqa4QFl0-rJcJ0bII`, `l4_physics_45m_eval_report.json` `1AClf5tTBNTLKnWCnWrS33OmB8FVVQ7aC`, `l4_physics_45m_neural_lm_ablation.json` `1BfUiADD9_TjNyv9kT-46luoZ037eZBEz`, `closed_loop_sr_bench_eval.json` `1m1rmJYormXKC67btCe2asN5Jx7VZpsia`)
- **Releases (`1ZkDWq2ZYL0apGK1PSgVfjs89u3yy-xjG`):**
  - `implicate_v0_l4/` (`1qwRzVqPdPy7lVHUamfMDj2ZOjt10S6Nu`) $\to$ `cartesia_v0_l4.ctsn` (`1TQEJqclanukbDHfkgsIvqs6K0yRoCaPY`, 135.01 MB, 265 tensors, SHA-256 `1c93df0a3f8a85e53776b86e2aa24a517e575811cef06d3c0f9aabc9e3574a27`)
  - `implicate_v1_l4/` (`196uYi9x064Oh1XbeTEyCZmNo-HbPoBUi`) $\to$ `cartesia_v1_l4.ctsn` (`1EeU1Tg8LIVC2CEE3iE07XIeqqlxlt8MB`, 135.01 MB, 265 tensors, SHA-256 `e456d860f91e7af7ac23019ab638d3ab5b66ef2d94996a7dac75d7db99c53f38`)
  - `implicate_v2_l4/` (`1WuzutpdQsB88eG0ZNSZonPBwh6Mwdc-Z`) $\to$ `cartesia_v2_l4.ctsn` (`1DNL6XLnP85NjURsuCkIOOw0lcWdsilih`, 135.01 MB, 265 tensors, SHA-256 `1f38c6ee1b89468423430aea1626ae0299b87c62e62180427bd8ea6263c2c8cf`)
  - `implicate_physics_45m/` (`1iFkjLeIjGPZKIv8CqiieDUJsLQxAkc_Z`) $\to$ `cartesia_physics_45m_l4.ctsn` (`1ntUd68suZtq0chzxE_WKgDzGDxuUXnLd`, 177.15 MB, 229 tensors, SHA-256 `f5a42a611039135aded4cfd40aeb257355ba9adb27c7baf98dcb608bff8010ad`)
  - `paper_v0.5.0/` (`1tAwdbfI7LHzlGOyMYyUQyI2YsT5umZ4J`) $\to$ `cartesian_paper.pdf` (`1WPSI2nsS4XaYMtwjPErVRPI6ww0i72J4`) & `cartesian_arxiv_v050.tar.gz` (`11pNxUMOxj9I4iSfhxJ4bYFojJ3cntbAe`)
  - `paper_v0.6.0/` (`12k_ufr-W6_T6sl0kBM3jyPBb6p_4_ZMa`) $\to$ `cartesian_paper.pdf` (`1GizGif5baMd-yyyWLzy8GmlGKPfMMqWZ`, 19 pages, 925.5 KB) & `cartesian_arxiv_v060.tar.gz` (`1MhKreKCn0QvklMtQuFwDHUG38NhBcxC8`, 289.3 KB)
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
