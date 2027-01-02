# Research log

Dated record of the questions, methods, results and decisions of Project Cartesian. Entries 001 to 017 were written during the development up to `v0.7.0-alpha`. The review of 26 and 27 December 2026 (entries 018 to 034; entries 035 to 041 report the final runs, the entries after them later work) showed that many of their statements do not hold. Such statements are marked in place with "withdrawn" or "corrected" and a number, W1 to W30, that refers to the table [Withdrawn and corrected statements](../CHANGELOG.md#withdrawn-and-corrected-statements) in the changelog. Withdrawn numbers are not repeated.

Marked numbers in the new entries come from the ledger `benchmarks/claims.json`.

> **Repository:** `DuhItzAniket/Cartesian` (Git SHA-256 object format)
> **Google Drive Vault:** `MyDrive/Cartesian/` (Folder ID: `1ZOnzgUAOw-AEErVlasBLVEhR6a5zNPS-`)
> **Components:** Rust (`Abscissa`, `Ordinate`), C++23 (`Applicate`, `Spissitude`, `implicate-rt`), Lean 4.37.1 (`Axioma`), PyTorch and native `.ctsn` runtime (`Implicate`)

---

## 1. Entries

### Entry 001 — Polyglot Genesis & Zero-Copy ABI Foundation (Phase 0 / Phase 1 Core)
- **Date:** 2026-12-24
- **Commit:** `716ab06` (`main` genesis)
- **Summary:**
  - Established the 6-Axis workspace uniting Rust (`engines/abscissa`, `engines/ordinate`, `engines/cartesian-cli`), C++23 (`engines/applicate`, `engines/spissitude`), Lean 4 (`engines/axioma`, toolchain `leanprover/lean4:v4.37.1`), and Python (`research-ai/`).
  - Fixed the zero-copy 16-byte `#[repr(C)]` SSA tape ABI (`CartesianOpCode`, `CartesianInstr`, `CartesianTapeView`) with compile-time layout assertions in Rust (`ffi_abi.rs`) and C++23 (`abi.hpp`).
  - Delivered core symbolic Pratt parser, differentiation, automatic Euler–Lagrange derivation, simplifier with rewrite certificates (stated as an e-graph, corrected, W3), interval quadtree plotter (`certified_plot_2d`), bidirectional Levenberg–Marquardt direct manipulation (`solve_direct_manipulation`), C++23 Yoshida-4 symplectic integrator, 4D $SO(4)$/Lorentz primitives, and Lean 4 `axioma-check` certificate replayer.
  - Verified end-to-end 5-axis native loop via `./scripts/verify_all.sh` and `cartesian-cli` (100,000 Yoshida-4 steps driven zero-copy from Rust-compiled SSA tapes + Lean 4 kernel certificate replay).

### Entry 002 — Master Roadmap, Structured Manifest & 4-Language GitHub Actions CI (PR #19)
- **Date:** 2026-12-24
- **PR / Commit:** PR #19 (`feat/roadmap-and-ci`) $\to$ squash SHA `8aa4bd16c658deb5a7aa6e8bf3aeabee52b88397b9f92b424f4f41a436357330`
- **CI Verification:** PR run `51645030490` (4/4 PASS), `main` push run `51647379045` (4/4 PASS)
- **Summary:**
  - Authored 5-Stage, 9-Phase `ROADMAP.md` and validated `docs/roadmap_manifest.json` (`16` labels, `8` milestones `M0`–`M7`, `18` issues `#1`–`#18`).
  - Deployed `.github/workflows/ci.yml` enforcing `cpp23-physics`, `lean4-axioma` (including a check for `sorry`; incomplete, W4), `rust-polyglot`, and `python-implicate` on every push and PR using native `git init --object-format=sha256` checkout.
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
    - Circular timelike orbit ($r = 10M$); weak-field perihelion precession ($r_p = 200M, r_a = 300M$, $1.9\%$ from the leading-order formula, which is the error of the formula, W11) and strong-field precession ($r_p = 14M, r_a = 28M$).
    - Photon sphere null orbit ($r = 1.5 r_s = 3M$, 4-velocity norm drift $1.3 \times 10^{-15}$); light bending at $b = 80M$ ($0.17\%$ from the 2PN expansion, the error of the expansion, W11, norm drift $9.2 \times 10^{-14}$); sharp capture/escape bifurcation at $b_{\text{crit}} = 3\sqrt{3} M$.
  - `engines/axioma/Axioma/Physics.lean`: Extended with zero-`sorry` Lean 4.37.1 proofs for discrete Liouville symplectic 2-form preservation, $n$-step involution-conjugated time-reversal return, and 2D/4D Euclidean & Minkowski $P, T, PT$ ($\mathbb{Z}_2 \times \mathbb{Z}_2$) invariance.

### Entry 004 — Synthetic Data Factory, Resumable Trainer, Colab Notebook & Interactive Browser Studio (PR #21)
- **Date:** 2026-12-24
- **PR / Commit:** PR #21 (`feat/phase2-4-studio-and-implicate`) $\to$ squash SHA `1f38cb20e11808ff9708f70b1c14a7bbc87110493770d94b9998a90c67d6efb8`
- **CI Verification:** PR run `51647411895` (4/4 PASS: C++23 22s, Lean 4 18s, Python 11s, Rust polyglot 45s)
- **Summary:**
  - `research-ai/cartesian_ai/data_factory.py`: Deterministic pure-Python (+ optional NumPy) generator for `explicit_1d`, `implicit_2d`, and `symbolic_diff` writing sharded `.jsonl.gz` + SHA-256 `manifest.json` (`--smoke-test`: 100/100 verified, 100.0% syntax validity).
  - `research-ai/cartesian_ai/train.py`: Tabula rasa (`pretrained_weights: null`) PyTorch trainer with AdamW + cosine warmup + AMP + atomic 15-minute resumable Drive checkpointing (`latest.pt`, `best.pt`, `run_state.json`) and grammar-constrained greedy/beam evaluation (100.0% syntax validity).
  - `research-ai/notebooks/01_train_implicate_nano.ipynb`: Synced to Google Drive `/Cartesian/notebooks/` (**File ID:** `1h7hYNTvfFtbe3TMBi-uHSgrwHOrhwini`).
  - `studio/{index.html, styles.css, app.js}`: Zero-dependency interactive Studio with an interval plotter in JavaScript (stated as certified, withdrawn, W24;  `(x^2+y^2-9)^2=0`, `sin(x*y)=0`, `x^2+y^2=0`), live Grab-and-Bend LM curve fitting, and symplectic Störmer–Verlet vs. Explicit Euler nonlinear pendulum simulator.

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
  - Combined `main` push CI at `7a9057d`: Run **`51663776212` — 4/4 SUCCESS** (0 `sorry`s, 24/24 Rust tests, 3/3 CTest suites, 5/5 SVGs).

### Entry 009 — Wave 7 & Hotfix: Completed 20,000-Step L4 Run, Regularized 200k Scaling Pipeline & External Path Fix (PRs #40–#41)
- **Date:** 2026-12-24
- **PRs / Commits (all 4/4 CI PASS before merge):**
  - PR #40 (`feat/l4-20k-results-and-v1-scaling`) $\to$ squash SHA `520d67a552bea6f3f5f67f16696bc76a72f9a6425a5f11cae77acc9f1b4a19d2` (PR CI `51675764779`, `main` push CI `51675980501` — 4/4 SUCCESS); `04_l4_v1_scale_200k.ipynb` uploaded to Drive ID `1LkSIJehNwfpSk_pjwLkr845Ty3zycvFg`.
  - PR #41 (`fix/eval-closed-loop-external-path`) $\to$ squash SHA `510a22b45e26b8cc7642484deaabae809f5c679dba74ec83511a953a2d5f6542` (CI `51705817151` — 4/4 PASS): safe external Drive path handling in `eval_closed_loop.py` and `enable_nested_tensor=False` in `model_spec.py`.

### Entry 010 — Wave 8: 40-Checkpoint L4 Curve, Cell 5 Beam Evaluation & Cell 6 Native 35.28M-Param `.ctsn` C++23 Runtime Verification (PR #42)
- **Date:** 2026-12-25
- **PR / Commit:** PR #42 (`feat/l4-eval-native-ctsn-and-40pt-curve`) $\to$ squash SHA `25ba0413700fc9e5b6646f54d4705d0c8512e74819a18a4a478b74fd5342d93d` (PR CI `51709287238`, `main` push CI `51709465454` — 4/4 SUCCESS).
- **Summary:** Upgraded `l4_training_snapshot.json` to all 40 real L4 checkpoints (`35,275,776` params), integrated Cell 5 beam evaluation (`l4_eval_report.json`: 100.0% valid, 56.39% token overlap; stated as held out, withdrawn, W17) and Cell 6 native C++23 `.ctsn` verification (`l4_native_rt_report.json`: 265 tensors, 135.01 MB, `valid_ast=1`, 12 tokens, `214.73 ms/tok`, without the image encoder, W16).

### Entry 011 — Wave 9: Controlled 200k Regularized NVIDIA L4 Scaling Experiment (`l4_implicate_v1_200k`) & Native `cartesia_v1_l4.ctsn` Verification (PR #43)
- **Date:** 2026-12-25
- **PR / Commit:** PR #43 (`feat/l4-v1-200k-scaling-results`) $\to$ squash SHA `3626e16118d9f70e9f588396f9cb433db077a3420906f08df5d2e299897b6970` (PR CI `51740996230`, `main` push CI `51741184169` — 4/4 SUCCESS).

### Entry 012 — Wave 10 (`v0.3.0-alpha`): Lean 4 `Relativity.lean`, 4D Ana–Kata Slicer, 2D Heat/Gray–Scott RD, Branch-Free Interval WGSL, C++23 KV-Cache, Neural+LM Ablation & Paper v4 (PRs #44–#46)
- **Date:** 2026-12-25
- **PRs / Commits (all 4/4 CI PASS before merge):**
  - PR #44 (`feat/wave10a-relativity-polytope4d-pde-wgsl`) $\to$ squash SHA `71eb174b28ac46bb46e0d59fc1176ef9400eb9016f827010fdbb1a7e99f8e496` (CI `51744491427`): `Axioma/Relativity.lean` (13 theorems, 0 `sorry`s), `polytope4d.hpp` (4D Tesseract/16-Cell slicer; stated $\chi=2$ for every slice, corrected, W10), `pde_rd2d.hpp` (2D Heat $O(\Delta x^2)$ order `2.0018`, Gray–Scott RD `148.0 M cell-ups/s`), `tape.rs` (`emit_wgsl_interval`, 26/26 Rust tests), `wave10_physics_geometry_bench.json`.
  - PR #45 (`feat/wave10b-kvcache-neural-lm-v2-disambig`) $\to$ squash SHA `70deef3d654e3511cbfd7da4bb7390ae2110707bd6290629fcfae79eee0c1985` (PR CI `51744493079`, `main` push CI `51744741856` — 4/4 SUCCESS): C++23 `implicate-rt` Decoder KV-Cache + Encoder Cross-Attention Cache (35.28M `cartesia_v1_l4.ctsn`; stated a factor and bit-exactness, corrected, W14 and W16), `eval_neural_plus_lm.py` + `l4_v1_neural_lm_ablation.json` (`96.88%` skeleton match, `90.62%` close fits, mostly on training records, W17; stated a factor of error reduction, withdrawn, W21), `<TASK:SYMBOLIC_DIFF>` disambiguation (`vocab_size=292` preserved), `implicate_v2_l4_disambiguated.yaml`, and `05_l4_v2_disambiguated_300k.ipynb` (Drive ID `1tmrpXxj6FKZPDUN43thMw401FxC8G-wN`).
  - PR #46 (`docs/wave10c-fig6-paper-v4-v030-alpha`) $\to$ squash SHA `a37a56df44aeb864dcda7a268f1621256f391c7247eabff36ad652499ff17e20` (PR CI `51746608774`, `main` push CI `51746824864` — 4/4 SUCCESS): Figure 6, Paper v4 (8 tables, 6 SVGs), `v0.3.0-alpha` release docs.
  - PR #47 (`fix/pde-data-rejection-sampling`) $\to$ squash SHA `ba8e499b9c63ac3f898f974d16a76ad4632c7025254f2fa54170166d97a24850` (CI `51751132413` — 4/4 PASS): 32-attempt rejection-sampling retry loop in `pde_data.py` + Cell 3 log surfacing in `05_l4_v2_disambiguated_300k.ipynb`.

### Entry 013 — Wave 11: Completed 300k Task-Disambiguated L4 `v2` Run (`l4_implicate_v2_300k`), KV-Cache & `<EOS>` Boundary Fix (PR #48)
- **Date:** 2026-12-25
- **PR / Commit:** PR #48 (`feat/l4-v2-300k-disambiguated-and-eos-budget-fix`) $\to$ squash SHA `9a203b37ba0ba943751fe723bf6711df3c24c973adc4c42fa6481529239dfd0b` (PR CI `51780839170`, `main` push CI `51781015301` — 4/4 SUCCESS).

### Entry 014 — Wave 12 (`v0.4.0-alpha`): Lean 4 `Symplectic.lean` & 28 Rules, Rust Affine Arithmetic, 2D Incompressible Navier–Stokes, INT8 KV-Cache & Native Beam Search, Certificate Replay, 6-Lab Studio & Paper v5 (PRs #49–#51)
- **Date:** 2026-12-25
- **PRs / Commits (all 4/4 CI PASS before merge):**
  - PR #49 (`feat/wave12a-symplectic-proofs-affine-ns2d`) $\to$ squash SHA `d728d8831b0dbfc46e457c0a525b61d5d5c04cdee3f19105dc25db771f675a8f` (CI `51783797962`): `Axioma/Symplectic.lean` (16 theorems, 0 `sorry`s), `RewriteRules.lean` (22 → 28 verified rules, six of them missing in Rust, W3), Rust `abscissa/src/affine.rs` + `ordinate::certified_plot_2d_affine` (`-56.11%` width on six expressions, `-35.32%` evaluations on four curves, W2), C++23 `pde_ns2d.hpp` (2D Taylor–Green Navier–Stokes `p = 1.9970`, `div ≤ 1.05e-15`), `wave12_affine_ns2d_bench.json`.
  - PR #50 (`feat/wave12b-int8-beam-studio6-prover`) $\to$ squash SHA `640517125f22aafaea8e27fa7b7355c11b6f3816df0870ba1c12fdeb7b817328` (PR CI `51783808712`, `main` push CI `51784026621` — 4/4 SUCCESS): Per-row symmetric INT8 KV-Cache (stated speed and memory factors, withdrawn, W14 and W15) & native C++23 `B=3` beam search (`653.36 ms`), `lean_prover_bench.py` (24 statements with hand-written proofs; stated as a prover benchmark with pass rates, withdrawn, W22), 6-Lab + Sketch Pad Studio (105/105 DOM IDs), `wave12_implicate_rt_prover_bench.json`.
  - PR #51 (`docs/wave12c-fig7-paper-v5-v040-alpha`) $\to$ squash SHA `6c3a3dbfb0202194c0b4d88adc68f5552a6ecb43abf1ba543808aebe0325dfd1` (PR CI `51786114851`, `main` push CI `51786314057` — 4/4 SUCCESS): Figure 7, Paper v5, `./scripts/reproduce_paper.sh`, `v0.4.0-alpha`, 10 completed issues closed.

### Entry 015 — Wave 13 (`v0.5.0-alpha`): 46.29M Physics Colab, Implicit-1K, Solver Sweep, AI Feynman-30, Rust Exporter, Lean Proof Factory, Unified Studio Server & Compiled 20-Page Paper v6 PDF (PRs #52–#55)
- **Date:** 2026-12-25
- **PRs / Commits (all 4/4 CI PASS before merge; Milestones M0–M4 CLOSED):**
  - PR #52 (`feat/implicate-physics-45m-colab`) $\to$ squash SHA `61c6be19a4207b47b3eafd3bafe0540c4a08ae0d1c8afc7b50c6398e44b51c67` (CI `51824844295`): `implicate_v1_physics_45m.yaml` (**46,286,336** params) and `06_l4_implicate_physics_45m.ipynb` (Drive `1S9urZi9VUvpVNYZ9_ToztlMUBFhbODzs`).
  - PR #53 (`feat/wave13a-implicit1k-pdebench-rust-exporter`) $\to$ squash SHA `95a847172745d8ee15b859575ce905de9dbad1045ecc03c86f5866d7743b2e46` (CI `51826146078`): `bench_implicit1k.rs` (1,000 curves; stated that none was missed, withdrawn, W1; -43.00% undecided cells on the correlated family, W2), `cartesian-cli export-dataset` (stated a rate, withdrawn, W7), `bench_pdebench_ood.cpp` (24 solver settings, no PDEBench data, W9, Heat2D `1,024.28 M/s`, NS2D `Re 5..200`, Maxwell `1.02e-14`), `wave13_community_benchmarks.json`.
  - PR #54 (`feat/wave13b-feynman-lean-factory-studio-server`) $\to$ squash SHA `5e04e89bd17131583bfe78c3f936efce1a4ea40b474c430084b3bf59ec30baa9` (PR CI `51826155812`, `main` push CI `51826360836` — 4/4 SUCCESS): `feynman_bench.py` (`30/30` clean and `30/30` with 1% noise, constants refined from the known structure, W20), `lean_proof_factory.py` (`100/100` rewrite chains; stated a rate, withdrawn, W23), `studio/server.py` (4 REST endpoints, W24), `wave13_feynman_prover_workstation.json`.
  - PR #55 (`docs/wave13c-fig8-paper-v6-pdf-v050-alpha`) $\to$ squash SHA `8103da399a2673965d4b3e1c4919deac5d12e5f43a730184eb8373afac3623e0` (PR CI `51828475937`, `main` push CI `51828941496` — 4/4 SUCCESS): Figure 8, Paper v6, `paper/build_pdf.sh`, 20-page `cartesian_paper.pdf` + `cartesian_arxiv_v050.tar.gz`, `v0.5.0-alpha`.

### Entry 016 — Wave 14 (`v0.6.0-alpha`): Completed Phase 6 46.29M Physics & Multi-Task Discovery L4 Run (`l4_implicate_physics_45m`), INT8 C++23 Runtime & Paper v0.6.0 PDF (PR #56)
- **Date:** 2026-12-25
- **PR / Commit:** PR #56 (`feat/wave14-physics-45m-results-and-paper-v060`) $\to$ squash SHA `b4b38efd48f3fe3881733bff8f964a4fa16e77b4f4377df1329acd206fe101c4` (PR CI `51851253784`, `main` push CI `51851433390` — 4/4 SUCCESS; closed Issue `#14`, although its gates are not met, W17 to W19).

### Entry 017 — Wave 15 (`v0.7.0-alpha`): 13-Theorem `Interval.lean`, Multi-Orbit GR Precession & Shapiro Delay, Rust 10-Shard Exporter, 4-Thread INT8 C++23 Runtime, 64.82M Prover Prep, 2.30 MB Workstation Bundle & Paper v0.7.0 PDF (PRs #57–#59)
- **Date:** 2026-12-25
- **PRs / Commits (all 4/4 CI PASS before merge; Milestones M0–M5 & M7 CLOSED):**
  - PR #57 (`feat/wave15a-interval-proofs-gr-precession-rust-shards`) $\to$ squash SHA `0f6e3174149b7ba8740cdca643fcb123887276f267218b9baba7fad41c898553` (CI `51853508533`): `Axioma/Interval.lean` (+8 theorems = 13 total: `subbox_excludes_zero`, `sq_sound`, `abs_sound`, `min_sound`, `max_sound`, 0 `sorry`s), `gr_geodesic.hpp` + `bench_wave15_gr.cpp` (multi-orbit precession, `1.92%` from the 1PN formula at `a=250M`, the error of the formula, W11, Shapiro time-delay `17.81M/14.49M/11.52M`), `cartesian-cli export-dataset --shards 10` (`100k` records; stated a rate and Python parity, withdrawn, W7), `wave15_formal_gr_sharding_bench.json`.
  - PR #58 (`feat/wave15b-mt-int8-prover65m-workstation-pkg`) $\to$ squash SHA `4d81950343a57a1456f32d034f8a68c95564166617c4a54dfc08ec4474ff33d0` (PR CI `51853507476`, `main` push CI `51853697737` — 4/4 SUCCESS): Portable `std::thread` `RowThreadPool` in `implicate-rt` (4T INT8 `226.35 ms` on 35.28M & `280.16 ms` on 46.29M, same logits as with 1 thread; `B=3` `497.97 ms` / `555.14 ms`; stated factors and tokens per second, withdrawn, W14), Phase 7 `implicate_v2_prover_65m.yaml` (`64,815,360` params) + `07_l4_implicate_v2_prover_65m.ipynb` (Drive `1W2ehrBRTSr8Y57bB2BLxT1pUQvvLAesc`; never trained, withdrawn, W22), `scripts/package_workstation.sh` (`2.30 MB` archive; stated standalone, withdrawn, W25, Drive `1lwgo1lsOp1ax7tUAzAABIy6fPdi_H2ny`), `wave15_mt_int8_workstation_bench.json`.
  - PR #59 (`docs/wave15c-paper-v070-pdf-and-release`): Refreshed Figures 7 & 8 (`paper/figures/{fig7,fig8}.svg`), updated Paper `v0.7.0` (`paper/cartesian_paper.tex`) & `paper/build_pdf.sh`, built 20-page `cartesian_paper.pdf` (Drive `1WgdFusEoZ1ms_SDtEfHssST03NvjVYMf`, `926.4 KB`) + `cartesian_arxiv_v070.tar.gz` (Drive `18yXD43P42Fx_mRgfqUpQNWBufmsEUxuQ`, `288.8 KB`) under `/Cartesian/releases/paper_v0.7.0/` (`1ky06QN_8K-Flt39T_dJ-xkrIJycztr8x`), updated `scripts/reproduce_paper.sh`, `README.md`, `ROADMAP.md`, `paper/ARTIFACT_CHECKLIST.md`, `CHANGELOG.md` (`v0.7.0-alpha`), and this log.

### Entry 018: Independent review of v0.7.0-alpha
- **Date:** 2026-12-26
- **Question:** Do the published statements follow from the code, and were the closed issues delivered?
- **Method:** Each component was read and re-run against the README, the paper, the roadmap and the 18 issues. Every finding was then checked a second time by reproducing it.
- **Result:** 87 findings, all reproduced: 10 critical, 51 major, 26 minor. The critical ones:
  1. Interval arithmetic did not round outward, so a tile containing a zero could be labelled free of zeros (two findings).
  2. The records for implicit curves from the Rust exporter all carried the same 64 grid points (two findings).
  3. The e-graph was written and never read; the simplifier was a breadth-first search.
  4. Training inputs of the heat and wave equations were identical for different coefficients.
  5. The C++ runtime left out the image encoder, so it did not compute the trained model.
  6. The physics model had no exact match on any of its six systems, which was not reported, and a constant answer reached nearly the same token overlap (two findings).
  7. The check for `sorry` in CI let `sorry` in some places, `sorryAx` and additional axioms pass.
- **Decision:** Correct the code first, in eight separate workstreams, and the text last. Every repair needs a test that fails on the old code. Publish no number before it has been regenerated.

### Entry 019: Enclosures, plots and curve fitting (Rust)
- **Date:** 2026-12-26
- **Question:** Can the plotter lose a zero, and does affine arithmetic save work?
- **Method:** Outward rounding in every operation. Comparison with multiple-precision arithmetic, and a new test set in which zeros are located by exact sign changes. A second check with an independent library found no violation at 97,902 points; with artificially narrowed intervals it found 986 at 2,971 points.
- **Result:** Neither plotter loses one of <!--claim curves.zeros-->41,320<!--/claim--> verified zeros on 1,000 curves. The affine refinement leaves <!--claim affine.curves.cell_reduction-->18.7%<!--/claim--> fewer undecided cells but needs more evaluations in total; on squared polynomials, for which it was planned, it gains nothing. The complex region test claimed branch cuts for some entire functions in its first version; this was found in the check and repaired.
- **Decision:** The word "proved" is used only together with its conditions: IEEE 754 rounding, and library functions within 2 units in the last place. That bound was sampled (largest error found: 0.504), not proved. No GPU statement is made.

### Entry 020: Equality saturation and certificates (Rust and Lean)
- **Date:** 2026-12-26
- **Question:** Does a real e-graph find better expressions than the breadth-first search, and can Lean check everything that it emits?
- **Method:** New e-graph with recorded reasons for every merge. New certificate format with exact rational constants. Fuzzing with 10,000 valid and 10,000 altered certificates.
- **Result:** On the 12 published expressions the results do not change. On two sets of 300 random polynomials the e-graph finds a cheaper form in 47 to 55% of the cases, and on 300 expressions of the data generator in 5 to 12%, depending on the search budget. It is never worse in the sets tested (`cartesian-cli compare-search`). Lean accepts <!--claim fuzz.valid_accepted-->10,000 of 10,000<!--/claim--> valid and <!--claim fuzz.mutants_accepted-->0 of 10,000<!--/claim--> altered certificates. The Lean theorems now hold over every field of characteristic zero; before, they were stated for integers, and the Courant theorem covered five integer values only.
- **Not achieved:** rules for trigonometric functions, logarithm and exponential; the certificate corpus.
- **Decision:** A certificate is described as a statement about exact arithmetic wherever both sides are defined. It says nothing about rounding.

### Entry 021: Numerical physics (C++)
- **Date:** 2026-12-26
- **Question:** Do the solvers meet the gates on which issues 8 and 9 were closed?
- **Method:** Measurement of each gate as written, control runs with a deleted term, and single-line changes of the code to see whether a test notices.
- **Result:** The quantum propagator missed its norm gate (2.4e-10 against 1e-12). With corrected phase factors it reaches <!--claim ssfm.norm_error_50000-->4.6e-14<!--/claim-->. Every published Navier-Stokes test used a flow whose advection term is zero, so deleting advection passed all tests. A manufactured solution now gives order <!--claim navier_stokes.advection.order.64_128-->2.00<!--/claim-->, and the control without advection does not converge. The double pendulum is not separable; an implicit method of order 6 meets the energy gate and one of order 4 does not (<!--claim energy_gate.double_pendulum_gl4-->2e-9<!--/claim-->).
- **Decision:** The sweep of 24 settings is no longer named after PDEBench. The 40 GB data set is not generated, because no experiment needs it.

### Entry 022: Relativity and four-dimensional geometry (C++)
- **Date:** 2026-12-26
- **Question:** How accurate are the geodesics, as opposed to the formulas they were compared with?
- **Method:** Exact integrals for precession, deflection and delay, checked with an independent 40-digit calculation.
- **Result:** The precession agrees with the exact value to <!--claim precession.r200_300.error-->6.6e-12<!--/claim--> relative. The published difference of <!--claim precession.r200_300.gap_1pn-->1.92%<!--/claim--> is the error of the first post-Newtonian formula. At the step size in use, 50 of 1,000 captured photons were reported as escaped, and 421 of 1,000 in the delay tracer; both are 0 now. The slice of a tesseract through one of its cells was not closed. The ratio of Lyapunov exponents has no limit, because the exponent of the regular orbit tends to zero.
- **Limits:** The norm of a rotated vector changes by at most <!--claim rotor4.composition.norm_error-->1.1e-15<!--/claim--> after 10,000 composed rotations only because the rotation is renormalized after each composition; without that the error is 2.6e-12 and misses the gate of 1e-14. The bounds on norm, energy and angular momentum over 10,000 orbits hold for equatorial Schwarzschild orbits. On an inclined Kerr orbit the angular momentum drifts by 2.0e-9 up to proper time 5,000 M, above the bound of 1e-10 (`test_spissitude_gr`).
- **Gate restated:** an absolute error of 1e-13 for the Minkowski interval at 0.9999 c cannot be reached with Cartesian doubles, whose rounding alone gives up to 1.16e-11. It is met in light-cone coordinates (`test_spissitude_geometry`).

### Entry 023: The C++ runtime against PyTorch
- **Date:** 2026-12-26
- **Question:** Does the runtime compute the trained model?
- **Method:** Comparison of logits with PyTorch over 1,000 inputs, instead of between two paths of the same program.
- **Result:** The old runtime ignored the image encoder; differences exceeded 13 for small trained models. After the repair the largest difference is <!--claim runtime.parity.fp32-->1.1e-5<!--/claim--> in FP32 for a model with 321,472 parameters. INT8 differs by up to <!--claim runtime.parity.int8-->0.35<!--/claim--> and misses the gate of 1e-3; an independent implementation of the same quantization shows that this is the approximation and not an error. The old thread pool could run a row twice or not at all. INT8 mode used more memory than FP32, because both copies of the weights stayed in memory.
- **Open:** The released 35M and 46M weights are on Drive and were not measured (done in entry 038). The structure-level search of entry 028 does not exist in the runtime.
- **Decision:** All speed factors are withdrawn. New ones are published only from a single session on an idle machine.

### Entry 024: Leakage and unidentifiable labels in the training data
- **Date:** 2026-12-26
- **Question:** What do the published scores of the four released models measure?
- **Method:** The corpora were regenerated from their recorded seeds and matched with the predictions published at the time. The random split of the trainer was applied to them again.
- **Result:**
  - Of the 66 records in the published evaluation of the 46M model, <!--claim baseline45m.in_training-->55<!--/claim--> belong to its training part, and <!--claim baseline45m.target_in_training-->62<!--/claim--> targets occur there. The evaluation cells had sampled whole shards. In the refinement test of the same model it is 54 of 64.
  - The corpus of 200,000 records has 40 distinct structures. In its validation part, no heat, wave or Burgers record has a target that does not occur in training.
  - The generator scaled the simulated time with the coefficient and gave the model no time axis. All wave records, and all heat records with a coefficient of 0.25 or more, have the same input for different labels. No method can recover these coefficients.
  - The result of 24 of 24 on the project's regression problems involves no model. It refines constants from the true structure.
- **Decision:** The old evaluations are withdrawn as evidence for generalization. New corpora carry a time axis and are accepted only if least squares on the input recovers the coefficients. The split is a hash of the canonical target, with separate tiers for new constants, withheld structures and withheld families. The trainer refuses withheld records.

### Entry 025: First held-out evaluation, with a small model
- **Date:** 2026-12-26
- **Question:** With clean data and a clean split, what does the network recover, and what do methods without a network recover?
- **Method:** A model with <!--claim cpu_model.parameters-->672,576<!--/claim--> parameters, 3,000 steps on a CPU, evaluated beside a constant guess, the nearest training record and sparse regression. "Recovered" means the right structure and, after refitting constants to the input, R^2 of at least 0.999 against the true law (for curves, a distance of at most 1e-3). Sparse regression, a method without a network, fits a library of candidate terms and keeps few of them.
- **Result** (the run that the reproduction script repeats):

| Records | Network | Nearest training record | Sparse regression, physics only |
|---|---|---|---|
| New constants, known structures | <!--claim cpu_model.unseen_constants.model.recovered-->447/600<!--/claim--> | <!--claim cpu_model.unseen_constants.nearest_neighbour.recovered-->372/600<!--/claim--> | <!--claim cpu_model.unseen_constants.sparse_regression.recovered-->429/480<!--/claim--> |
| Withheld structures | <!--claim cpu_model.unseen_skeleton.model.recovered-->0/200<!--/claim--> | <!--claim cpu_model.unseen_skeleton.nearest_neighbour.recovered-->0/200<!--/claim--> | <!--claim cpu_model.unseen_skeleton.sparse_regression.recovered-->52/80<!--/claim--> |
| Withheld families | <!--claim cpu_model.unseen_family.model.recovered-->0/160<!--/claim--> | <!--claim cpu_model.unseen_family.nearest_neighbour.recovered-->0/160<!--/claim--> | <!--claim cpu_model.unseen_family.sparse_regression.recovered-->72/80<!--/claim--> |

- **Reading:** The network has no exact match on new constants (<!--claim cpu_model.unseen_constants.model.exact-->0/600<!--/claim-->); sparse regression has <!--claim cpu_model.unseen_constants.sparse_regression.exact-->55/480<!--/claim-->. The network did not write a withheld structure. It also failed on two of the simplest laws: <!--claim cpu_model.unseen_constants.model.phys_heat-->1 of 40<!--/claim--> heat and <!--claim cpu_model.unseen_constants.model.phys_wave-->2 of 40<!--/claim--> wave records, although these structures are in the training data. The library of the sparse regression contains every term of the generator, which favours it.
- **Decision:** Find out why heat and wave fail before training anything larger (entry 028).

### Entry 026: Checks that did not check
- **Date:** 2026-12-26
- **Question:** Would the project's own checks have found these faults?
- **Result:** No. The reproduction script compared no value. Two benchmark programs returned success with nothing recovered. The published size of one export could not be reproduced even with the original code. The Studio page never called its server, whose enclosure for one test expression was too narrow by a factor of 10,000. The archive contained a program that worked only on the machine that built it.
- **Decision:** Comparison of regenerated with published values in CI; a Lean gate that is itself tested with 13 injected defects; a smoke test of the archive with the source tree hidden. The job that compares published values fails until the results are published again. This is intended.

### Entry 027: Integration of the repairs
- **Date:** 2026-12-27
- **Question:** Do the components agree with each other after eight separate repairs?
- **Result:** The Rust and C++ evaluators give the same bits for values and derivatives on 20,000 random expressions at 6 points each (`engines/cartesian-cli/tests/parity.rs`), if both use the same math library and no fused multiply-add. Christoffel symbols of metrics compiled by Abscissa and evaluated by Spissitude agree with closed forms within 6.0e-13, relative to a floor of 1e-3 of the largest symbol (`spacetime_tapes.rs`). Lyapunov, precession and deflection fields in the result files now state what they measure.
- **Decision:** Published numbers move into a ledger with a caveat for each (`benchmarks/claims.json`). A text that quotes a marked number wrongly fails a check. Publication records commit, compiler, processor and load, and is refused on a busy machine.

### Entry 028: The decoding fault behind the heat and wave failures
- **Date:** 2026-12-27
- **Question:** Why does the small model add a spurious term to heat and wave laws?
- **Hypotheses tested:** imbalance of the training data; the ranking of beam hypotheses.
- **Method:** Counting of training records per system, and decoding of 40 validation records per system with and without digits in the beam search.
- **Result:** The data are balanced (1,327 to 1,362 records per system). The fault is in the search. Beam search compares unfinished sequences of equal length and counts the digits of constants. In prefix form a law with one term reaches its first number earlier than a law with two terms, pays for several uncertain digits at once, and drops out of the beam. A second cause is that hypotheses were compared by misfit alone: a law that contains the true one never fits worse. With digits in the search the right structure is first for <!--claim cpu_ref.validation.structure_first.digits_counted.heat-->0<!--/claim--> (heat) and <!--claim cpu_ref.validation.structure_first.digits_counted.wave-->10<!--/claim--> (wave) of 40 validation records, without them for <!--claim cpu_ref.validation.structure_first.digits_left_out.heat-->24<!--/claim--> and <!--claim cpu_ref.validation.structure_first.digits_left_out.wave-->34<!--/claim-->.
- **Repair:** The beam now searches structures only. Constants are fitted afterwards, and a hypothesis is chosen by misfit plus a penalty per term. The size of the penalty is chosen on validation records.
- **Effect on the test tier with new constants:** recovered records rise from <!--claim cpu_ref.small.constants.first.all-->449<!--/claim--> to <!--claim cpu_ref.small.constants.selected.all-->560 of 600<!--/claim-->; heat from <!--claim cpu_ref.small.constants.first.phys_heat-->0<!--/claim--> to <!--claim cpu_ref.small.constants.selected.phys_heat-->39 of 40<!--/claim-->, wave from <!--claim cpu_ref.small.constants.first.phys_wave-->4<!--/claim--> to <!--claim cpu_ref.small.constants.selected.phys_wave-->40 of 40<!--/claim-->. A second model with another seed goes from <!--claim cpu_ref.seed2027.constants.first.all-->474<!--/claim--> to <!--claim cpu_ref.seed2027.constants.selected.all-->561<!--/claim-->. Command: `reranking.py`, then `evaluate.py --selection`; values in [research-ai/MODEL_CARDS.md](../research-ai/MODEL_CARDS.md).
- **Reading:** This repairs a fault. It does not show that the network is better than other methods. The repair exists in Python only; `train.py` and the C++ runtime still use the old search. (The C++ runtime got the new search with entry 042.)

### Entry 029: The closed list of known structures
- **Date:** 2026-12-27
- **Question:** After the repair the network beats sparse regression on new constants, <!--claim cpu_ref.small.constants.selected.physics-->459<!--/claim--> against <!--claim cpu_ref.small.constants.library.physics-->430 of 480<!--/claim--> physics records. Is this evidence for the network?
- **Objection:** The network has seen only <!--claim cpu_ref.training_structures.physics-->11<!--/claim--> physical structures. Sparse regression considers many more. A fair opponent knows the same 11.
- **Method:** A baseline that fits each of the 11 structures of the training set to the input and chooses with the same criterion, without a network. Its penalty is tuned on validation records.
- **Result:** The closed list recovers <!--claim cpu_ref.small.constants.closed_list.physics-->461 of 480<!--/claim-->, the network <!--claim cpu_ref.small.constants.selected.physics-->459<!--/claim-->. <!--claim cpu_ref.small.constants.selected_vs_closed_list.physics.only_second-->3<!--/claim--> records are recovered only by the list and <!--claim cpu_ref.small.constants.selected_vs_closed_list.physics.only_first-->1<!--/claim--> only by the network (exact McNemar test, p = <!--claim cpu_ref.small.constants.selected_vs_closed_list.physics.p-->0.63<!--/claim-->). On heat and wave the closed list recovers <!--claim cpu_ref.small.constants.closed_list.phys_heat-->40 of 40<!--/claim--> each. At 1% noise both recover all <!--claim cpu_ref.small.constants.closed_list.noise_1pct-->120<!--/claim--> physics records. In the two runs of entry 030, whose training set has 38 structures, the network recovers <!--claim cpu_ref.composite.constants.selected.all_physics-->511<!--/claim--> and <!--claim cpu_ref.composite_repeat.constants.selected.all_physics-->514 of 560<!--/claim--> and the closed list <!--claim cpu_ref.composite.constants.closed_list.all_physics-->507<!--/claim--> (p = <!--claim cpu_ref.composite.constants.selected_vs_closed_list.all_physics.p-->0.67<!--/claim--> and <!--claim cpu_ref.composite_repeat.constants.selected_vs_closed_list.all_physics.p-->0.36<!--/claim-->). The network is better there on the named systems (<!--claim cpu_ref.composite.constants.selected.physics-->459<!--/claim--> and <!--claim cpu_ref.composite_repeat.constants.selected.physics-->458<!--/claim--> against <!--claim cpu_ref.composite.constants.closed_list.physics-->438 of 480<!--/claim-->) and worse on the composite laws (<!--claim cpu_ref.composite.constants.selected.composite_laws-->52<!--/claim--> and <!--claim cpu_ref.composite_repeat.constants.selected.composite_laws-->56<!--/claim--> against <!--claim cpu_ref.composite.constants.closed_list.composite_laws-->69 of 80<!--/claim-->).
- **Conclusion:** On known physical structures the network adds nothing measurable. The first conclusion of this workstream, that the network now beats regression, was withdrawn before publication.
- **Decision:** No comparison with regression on known structures is quoted without the closed list beside it. Notebook 10 has a gate for it (G6), fixed before training. The baseline was added after the network's test scores were known; this is disclosed.

### Entry 030: Structures that were not in the training set
- **Date:** 2026-12-27
- **Question:** Does training on random combinations of terms teach the network to compose new laws?
- **Method:** 8,000 additional records of composite laws; the same small model; the training was repeated once.
- **Result:** In four runs (two seeds of the small model and two trainings with composite laws) the first hypothesis of the network recovered <!--claim cpu_ref.small.structures.first.all-->0<!--/claim-->, <!--claim cpu_ref.seed2027.structures.first.all-->10<!--/claim-->, <!--claim cpu_ref.composite.structures.first.all-->0<!--/claim--> and <!--claim cpu_ref.composite_repeat.structures.first.all-->7 of 200<!--/claim--> records with a withheld structure, all of them derivatives of functions and none a physical law. If the terms that it proposes are recombined by regression, <!--claim cpu_ref.small.structures.recombined.physics-->27<!--/claim--> and <!--claim cpu_ref.seed2027.structures.recombined.physics-->28 of 80<!--/claim--> withheld physical records are recovered in the two seeds of the small model and <!--claim cpu_ref.composite.structures.recombined.physics-->48<!--/claim--> and <!--claim cpu_ref.composite_repeat.structures.recombined.physics-->60<!--/claim--> in the two composite runs, against <!--claim cpu_ref.small.structures.library.physics-->54<!--/claim--> for regression without a network. No run is better than regression beyond chance (p = <!--claim cpu_ref.composite_repeat.structures.recombined_vs_library.physics.p-->0.26<!--/claim--> for 60 against 54). The two composite runs differ by 12 records although only the order of random numbers changed. With rules tuned on their own validation records, both runs reach <!--claim cpu_ref.composite.own_rules.structures.recombined.physics-->64 of 80<!--/claim--> (p = <!--claim cpu_ref.composite.own_rules.structures.recombined_vs_library.physics.p-->0.002<!--/claim--> and <!--claim cpu_ref.composite_repeat.own_rules.structures.recombined_vs_library.physics.p-->0.006<!--/claim-->). This comparison is exploratory, because the test records had been scored before with other rules, and the whole gain comes from one law, the pendulum with a spring (<!--claim cpu_ref.composite.own_rules.structures.recombined.phys_pendulum_spring-->24<!--/claim--> against <!--claim cpu_ref.composite.own_rules.structures.library.phys_pendulum_spring-->14 of 40<!--/claim-->). For withheld families every method that uses the network recovers <!--claim cpu_ref.small.families.network_best.all-->0 of 160<!--/claim--> records; regression recovers <!--claim cpu_ref.small.families.library.physics-->75<!--/claim--> of the 80 physical ones.
- **Decision:** No claim of structural generalization. Single runs are not compared when they differ by amounts of this size. The next test is notebook 10, with a gate against all combinations of the training terms (G7).

### Entry 031: The published evaluation of the 46M model beside baselines
- **Date:** 2026-12-27
- **Question:** What is a token overlap of <!--claim physics46m.overlap-->86.9%<!--/claim--> worth?
- **Method:** The same 66 records, answered without a network.
- **Result:**

| Answer | Token overlap, 66 records | Exact, 66 records | Overlap, mean of the six physical systems |
|---|---|---|---|
| Model with 46M parameters | <!--claim physics46m.overlap-->86.9%<!--/claim--> | 3 | <!--claim physics46m.physical_systems.overlap-->87.9%<!--/claim--> |
| Nearest of 40,000 training records | <!--claim baseline45m.overall_66.nearest_neighbour.overlap-->78.9%<!--/claim--> | <!--claim baseline45m.overall_66.nearest_neighbour.exact-->13 of 66<!--/claim--> | <!--claim baseline45m.physical_systems.nearest_neighbour.overlap-->86.4%<!--/claim--> |
| One constant answer per system | <!--claim baseline45m.overall_66.constant_guess_per_system.overlap-->64.5%<!--/claim--> | <!--claim baseline45m.overall_66.constant_guess_per_system.exact-->0 of 66<!--/claim--> | <!--claim baseline45m.physical_systems.constant_guess_per_system.overlap-->85.1%<!--/claim--> |

  The model has no exact match among the 48 physical records. For heat and wave it does not exceed the constant answer. The overlap counts tokens that are given, and most records were used in training.
- **Decision:** Token overlap is not used as a measure of discovery.

### Entry 032: Prover, withdrawal and new design
- **Date:** 2026-12-26 and 2026-12-27
- **Question:** Was there a neural prover, and can a small one show a measurable effect?
- **Finding:** There was none. The published benchmark replayed fixed lists of hand-written proofs for 24 statements; no model proposed anything, and no statement came from miniF2F. The planned model with 65M parameters was never trained, and its planned corpus consisted of expressions and physical laws, not of proof steps.
- **New question, fixed in advance:** With the same actions, search and number of steps, does a small network trained from random weights prove more theorems, about functions that it has never seen, than guidance without a network?
- **Domain:** Equations, some with one Boolean side condition, about structurally recursive first-order functions on natural numbers, Booleans, lists of natural numbers and binary trees. This is not competition mathematics and not general Lean proving.
- **Design:** The search runs in Python. A theorem counts only after Lean has accepted a complete script, and all counted proofs are replayed in the kernel at the end. Training and test theories share no function, neither as text nor as behaviour. Gates G0 to G6 are listed in [ROADMAP.md](../ROADMAP.md).
- **Pilot, validation data only:** With the statement size first specified, the best simple heuristic solved 81% of 200 validation theorems, above the limit of 80% that leaves room for a difference. With larger statements it solves 70%. No test theorem was searched. From the pilot, an advantage of the network over the best heuristic at 256 steps is unlikely to be detectable even with good guidance. The gates were not changed for this reason. Lean's own automation, induction followed by `grind` with a limit of 4 seconds, solves 59 of 100 pilot theorems. (`research-ai/cartesian_ai/prover/DEVIATIONS.md`)
- **Result:** see entry 036.

### Entry 033: Related work and bibliography
- **Date:** 2026-12-27
- **Question:** Which ideas does the project share with earlier work, and are the references right?
- **Result:** Five entries of the bibliography named real papers with wrong authors or titles. Search with an e-graph whose result Lean checks is established, as are e-graphs combined with interval analysis, tapes shortened per region, validity by constrained decoding, and editing a program by dragging its output. The paper had contrasted itself with only a part of this work.
- **Limit:** Publisher and preprint sites were not reachable during this check, so most fields were confirmed from search results and not from the papers.
- **Decision:** No claim to be the first. The bibliography was extended to 79 entries, and to 80 with the final version of the paper. Every reference has to be compared with its original before submission.

### Entry 034: State before the final runs, and open questions
- **Date:** 2026-12-27
- **Done:** all reproduced findings except the open items in [ROADMAP.md](../ROADMAP.md) are repaired and tested; a complete regeneration with the present code gives a value for every entry of the ledger. The four checkpoints and the released weights were found in the Drive vault, by name and size.
- **Not done:** the publication of these results from an idle machine; the first run of the new CI workflow on GitHub; held-out scores of the released models; the training on identifiable data; the prover experiment. The first, second and last of these followed on the same day (entries 035 and 036).
- **Open questions:**
  1. Does a model with 46M parameters, trained on identifiable data, do better than the closed list (G6) and better than all combinations of the training terms (G7)?
  2. Does the network help the prover, and does it use the goal?
  3. How do external methods of symbolic regression perform on the same records? None has been run.

### Entry 035: Publication of the results and first run of the new CI workflow
- **Date:** 2026-12-27
- **Question:** Which published values change with the corrected programs on an idle machine, and do the checks run on GitHub?
- **Method:** `scripts/reproduce_paper.sh --with-models --update` on a virtual machine with 4 cores and no other load, from commit `f4e8920`. Machine, versions, load and hashes are in `benchmarks/results/PROVENANCE.json`. The workflow was started by hand on GitHub before this publication (run 52069908066).
- **Result:**
  - All builds and test suites passed. The run took 37 minutes, of which 26 for the benchmarks and the small model.
  - The new training of the small model recovers <!--claim cpu_model.unseen_constants.model.recovered-->447 of 600<!--/claim--> records with new constants, among them <!--claim cpu_model.unseen_constants.model.phys_heat-->1 of 40<!--/claim--> heat records. The first run of entry 028, with the same configuration, had <!--claim cpu_ref.small.constants.first.all-->449<!--/claim-->.
  - Gates that had waited for an idle machine: the tape interpreter executes at least <!--claim tape_vm.gate.kepler.scalar-->4.3e8<!--/claim--> instructions per second (gate 2.5e8) and <!--claim tape_vm.gate.double_pendulum.batch8-->1.1e9<!--/claim--> in batches of 8 (gate 1e9) on three tapes inside the C++ library, but only 1.2e8 to 1.9e8 on the two tapes that `cartesian_bench` times in Rust and through the C interface; the median replay time of 12 certificates is 3.2 ms (gate 5 ms). The exporter writes about 9,000 records per second into ten files and misses its gate of 25,000.
  - On GitHub 7 of 10 jobs passed. The 3 jobs that compare regenerated with published values failed, because the published values were still those of v0.7.0. This is what they are for. A second run after the publication (run 52094350430) was started before the texts were corrected. In it all values that `reproduce-paper` regenerated on the machine of GitHub agreed with the published ones, by the rules of `scripts/compare_results.py`; the job failed only on numbers quoted in the texts.
- **Not decided:** the gate of 2 ms per iteration at 16 parameters. Its program is not part of the publication run.

### Entry 036: The registered prover experiment
- **Date:** 2026-12-27
- **Question:** As in entry 032: with the same actions, search and number of steps, does a small network prove more theorems about functions that it has never seen than guidance without a network?
- **Changes before registration:** Statements of up to 9 nodes per side, after gate G2 had failed in the first pilot. A limit of 300 minutes and three trainings instead of one, so that the training data need not be reduced and the spread between trainings can be seen. All 22 deviations from the specification are in `research-ai/cartesian_ai/prover/DEVIATIONS.md`.
- **First build stopped:** The leakage audit stopped the first build of the corpus with 3,000 training theories. Two training theorems were also items of the tier that withholds statement shapes, because the shape of a statement depended on the order in which a function lists its arguments. The rule was corrected (D22). At that point nothing had been registered, trained or tested.
- **Registration:** Protocol, gates and hashes of the test theorems, commit `c4fa9f6`, pushed at 08:31 UTC. The training started afterwards, and the test at 09:29 UTC. There was one test run.
- **Result,** 240 theorems about unseen functions:

| Method | 64 steps | 256 steps | 4 s (100 theorems) |
|---|---|---|---|
| network, mean of three trainings | <!--claim prover.c_defs.64.neural-->56.2%<!--/claim--> | <!--claim prover.c_defs.256.neural-->62.1%<!--/claim--> | <!--claim prover.c_defs.4s.neural-->60%<!--/claim--> |
| linear model | <!--claim prover.c_defs.64.linear-->57.9%<!--/claim--> | <!--claim prover.c_defs.256.linear-->63.3%<!--/claim--> | <!--claim prover.c_defs.4s.linear-->63%<!--/claim--> |
| `freq_size`, best simple policy | <!--claim prover.c_defs.64.freq_size-->53.3%<!--/claim--> | <!--claim prover.c_defs.256.freq_size-->59.2%<!--/claim--> | <!--claim prover.c_defs.4s.freq_size-->61%<!--/claim--> |

  - Passed: G0 (all <!--claim prover.proofs.counted-->3,306<!--/claim--> counted proofs accepted by Lean, none of <!--claim prover.false.items-->50<!--/claim--> false statements proved), G1, G2, G3a and G3b. The lower bounds of the lead over `freq_size` are <!--claim prover.c_defs.64.vs_freq_size.low-->0.3%<!--/claim--> and <!--claim prover.c_defs.256.vs_freq_size.low-->0.6%<!--/claim-->. At 64 steps the exact McNemar test does not confirm this lead (p = <!--claim prover.c_defs.64.vs_freq_size.p-->0.11<!--/claim-->).
  - Failed: G4 (lead over the same network without the goal), G5 (lead over the linear model) and G6 (lead at equal time).
  - 70 external problems, a secondary tier without a gate, within 256 steps: network <!--claim prover.d_tip.256.neural-->73%<!--/claim-->, linear model <!--claim prover.d_tip.256.linear-->66%<!--/claim-->, network without the goal <!--claim prover.d_tip.256.neural_goal_blind-->63%<!--/claim-->, `freq_size` <!--claim prover.d_tip.256.freq_size-->54%<!--/claim-->.
  - Lean's automation, induction followed by `grind`, with 4 seconds: <!--claim prover.c_defs.4s.ind_grind-->44%<!--/claim--> of the 240 theorems and <!--claim prover.d_tip.4s.ind_grind-->50%<!--/claim--> of the external problems. This is another resource than a number of steps.
- **Reading:** Learning from proofs helps the search a little per step. A linear model on hand-made features gives the same help, so nothing here speaks for a neural network. The network reads the goal, as its validation losses show, but this did not lead to a demonstrable gain in proofs on the primary tier. Exchanging the definitions raises the losses only a little. The pilots had suggested that G3b and G5 would fail; G3b passed and G5 failed.
- **Decision:** The three failed gates are named wherever the result is mentioned. The lead on the external problems rests on uncorrected comparisons among several and is treated as a hint. It will be tested, if at all, in a new registered experiment with problems that have not been searched. The linear model stays the reference for larger networks.

### Entry 037: Open questions after the final runs
- **Date:** 2026-12-27
- **Open questions:**
  1. Does a model with 46M parameters, trained on identifiable data, do better than the closed list (gate G6 of notebook 10) and better than all combinations of the training terms (G7)?
  2. What are the held-out scores of the four released models (notebook 09)?
  3. Does the prover network do better than the linear model on problems that do not come from the generator?
  4. How do external methods of symbolic regression perform on the same records? None has been run.
- **Note:** Question 2 is answered in entry 038.

### Entry 038: Held-out scores of the released models
- **Date:** 2026-12-27
- **Question:** How many laws do v0, v1, v2 and physics-45m recover on records whose target does not occur in their training data, and is this more than methods without a network recover?
- **Method:** The owner ran notebooks 00 and 09 on Colab (NVIDIA T4, commit `df25abb`). The original random split was repeated on the original corpora, and at most 100 validation records per type were scored, separately for targets that do and do not occur in training. The rows, one per record and method, were counted again by an independent program without a difference. For functions, curves and derivatives the notebook has no closed list, so one was written afterwards (`closed_list.py`) and run on the same records. Its rule was chosen on 300 new laws before it was run on a scored record. The counts of the network and of the old baselines were known by then.
- **Result,** laws recovered, targets not in training:

| Method | v0 | v1 | v2 | physics-45m |
|---|---|---|---|---|
| network, first hypothesis | <!--claim released.v0.unseen.model.overall.recovered-->465/543<!--/claim--> | <!--claim released.v1.unseen.model.overall.recovered-->580/600<!--/claim--> | <!--claim released.v2.unseen.model.overall.recovered-->580/600<!--/claim--> | <!--claim released.physics-45m.unseen.model.overall.recovered-->567/588<!--/claim--> |
| network, `model_selected` | <!--claim released.v0.unseen.model_selected.overall.recovered-->514/543<!--/claim--> | <!--claim released.v1.unseen.model_selected.overall.recovered-->585/600<!--/claim--> | <!--claim released.v2.unseen.model_selected.overall.recovered-->585/600<!--/claim--> | <!--claim released.physics-45m.unseen.model_selected.overall.recovered-->580/588<!--/claim--> |
| closed list, no network | <!--claim released.v0.unseen.closed_list.overall.recovered-->532/543<!--/claim--> | <!--claim released.v1.unseen.closed_list.overall.recovered-->577/600<!--/claim--> | <!--claim released.v2.unseen.closed_list.overall.recovered-->584/600<!--/claim--> | <!--claim released.physics-45m.unseen.closed_list.overall.recovered-->572/588<!--/claim--> |
| closed list with rounded constants (exploratory) | <!--claim released.v0.unseen.closed_list_constants.overall.recovered-->537/543<!--/claim--> | <!--claim released.v1.unseen.closed_list_constants.overall.recovered-->594/600<!--/claim--> | <!--claim released.v2.unseen.closed_list_constants.overall.recovered-->595/600<!--/claim--> | <!--claim released.physics-45m.unseen.closed_list_constants.overall.recovered-->584/588<!--/claim--> |
| nearest of all training records | <!--claim released.v0.unseen.nearest_of_all.overall.recovered-->427/543<!--/claim--> | <!--claim released.v1.unseen.nearest_of_all.overall.recovered-->522/600<!--/claim--> | <!--claim released.v2.unseen.nearest_of_all.overall.recovered-->536/600<!--/claim--> | <!--claim released.physics-45m.unseen.nearest_of_all.overall.recovered-->506/588<!--/claim--> |

  - `model_selected` against the closed list: p = <!--claim released.v0.unseen.model_selected.vs_closed_list.overall.p-->1 × 10⁻⁴<!--/claim-->, <!--claim released.v1.unseen.model_selected.vs_closed_list.overall.p-->0.13<!--/claim-->, <!--claim released.v2.unseen.model_selected.vs_closed_list.overall.p-->1<!--/claim-->, <!--claim released.physics-45m.unseen.model_selected.vs_closed_list.overall.p-->0.057<!--/claim--> (exact McNemar test, not corrected). Only v0 differs, and it is worse.
  - The network leads for derivatives with physics-45m (<!--claim released.physics-45m.unseen.model_selected.symbolic_diff.recovered-->94<!--/claim--> against <!--claim released.physics-45m.unseen.closed_list.symbolic_diff.recovered-->84 of 100<!--/claim-->). The answers of the list agree numerically with the true derivatives (R² ≥ 0.999). Most of its misses are a sine for a shifted cosine, which counts as another structure; in a few, over all four corpora, it merges two sines of neighbouring frequencies into one. With the knowledge that most training constants have two decimals, the list reaches <!--claim released.physics-45m.unseen.closed_list_constants.symbolic_diff.recovered-->99<!--/claim-->.
  - The first check of the closed list by a second pass found it incomplete in three ways: its rule had been tuned on the generators of the scored records while that of the network had not, the nearest neighbour searched only 20,000 records, and there was no count by numerical agreement beside the one by structure. The missing comparisons were added. They change the reading of single differences and not the conclusion.
  - The structure of every scored record occurs in training. Exact before refitting: <!--claim released.v0.unseen.model.exact-->4/662<!--/claim-->, <!--claim released.v1.unseen.model.exact-->48/625<!--/claim-->, <!--claim released.v2.unseen.model.exact-->59/602<!--/claim--> and <!--claim released.physics-45m.unseen.model.exact-->22/588<!--/claim-->.
  - Heat, wave and Burgers records have no recovery score: no time axis, and for wave and most heat records no information about the coefficient (entry 024).
  - Cartesian-SR-Bench from observations, 16 of 24 problems run: first hypothesis <!--claim released.v0.sr_bench.model-->4<!--/claim-->, <!--claim released.v1.sr_bench.model-->4<!--/claim-->, <!--claim released.v2.sr_bench.model-->5<!--/claim-->, <!--claim released.physics-45m.sr_bench.model-->3<!--/claim-->, `model_selected` <!--claim released.v0.sr_bench.model_selected-->4<!--/claim-->, <!--claim released.v1.sr_bench.model_selected-->6<!--/claim-->, <!--claim released.v2.sr_bench.model_selected-->6<!--/claim-->, <!--claim released.physics-45m.sr_bench.model_selected-->5<!--/claim-->, closed list <!--claim released.v0.sr_bench.closed_list-->6<!--/claim-->, <!--claim released.v1.sr_bench.closed_list-->7<!--/claim-->, <!--claim released.v2.sr_bench.closed_list-->7<!--/claim-->, <!--claim released.physics-45m.sr_bench.closed_list-->7<!--/claim-->.
  - Runtime on the released weights: largest logit difference <!--claim released.v0.parity.fp32-->5.0 × 10⁻⁵<!--/claim-->, <!--claim released.v1.parity.fp32-->3.4 × 10⁻⁴<!--/claim-->, <!--claim released.v2.parity.fp32-->3.3 × 10⁻⁴<!--/claim-->, <!--claim released.physics-45m.parity.fp32-->1.1 × 10⁻⁴<!--/claim--> in FP32, below the gate of 1e-3; <!--claim released.v0.parity.int8-->0.76<!--/claim-->, <!--claim released.v1.parity.int8-->1.17<!--/claim-->, <!--claim released.v2.parity.int8-->2.41<!--/claim-->, <!--claim released.physics-45m.parity.int8-->1.11<!--/claim--> in INT8.
- **Reading:** There is no evidence that these networks identify laws better than fitting the 36 or 37 structures of functions, curves and derivatives, and the few Hamiltonians, that occur in training. This repeats entry 029 with models 50 to 70 times larger. The scores of v0.7.0 stay withdrawn; the new ones do not confirm them. The four models were scored on different records and are not ranked.
- **Decision:** No score of a released model is quoted without the closed list on the same records. Derivatives are quoted with the remark on equal functions. Values from the variant with rounded constants are marked as exploratory.

### Entry 039: Open questions after the scoring of the released models
- **Date:** 2026-12-27
- **Open questions:** Questions 1, 3 and 4 of entry 037 remain. The owner started notebook 10 on this day; its verdict will answer question 1.
- **Note:** Question 1 is answered in entry 040.

### Entry 040: Registered run of the 46-million-parameter model on identifiable data
- **Date:** 2026-12-27 (registration, training, test), 2026-12-28 (analysis)
- **Question:** Question 1 of entry 037: does a model with 46M parameters, trained on identifiable data, do better than the closed list (G6) and better than all combinations of the training terms (G7)?
- **Method:** The owner ran notebook 10 on Colab (NVIDIA L4, commit `df25abb`). Seven gates were registered at 17:27:33 UTC, before the training. One training of `implicate_v3_physics_identifiable` (<!--claim v3.parameters-->46,295,040<!--/claim--> parameters, <!--claim v3.steps-->50,000<!--/claim--> steps, <!--claim v3.training.minutes-->141<!--/claim--> minutes, one session, lowest validation loss <!--claim v3.training.best_validation_loss-->0.442<!--/claim--> at the last step), one scoring of the test tiers. The gates were judged again from the rows, with the same result.
- **Registered result:** five gates met, two not met.

| Gate | State | Measured |
|---|---|---|
| G1, Hamiltonian laws at 1% noise, at least 85% | met | <!--claim v3.gate.g1.count-->194/212<!--/claim--> |
| G2, PDEs at 1% noise, at least 80% | met | <!--claim v3.gate.g2.count-->386/388<!--/claim--> |
| G3, against the nearest of 20,000 training records | met | <!--claim v3.gate.g3.count-->2,867<!--/claim--> against <!--claim v3.gate.g3.versus-->1,704/3,040<!--/claim--> |
| G4, writes structures that did not occur in training, above 5% | **not met** | <!--claim v3.gate.g4.count-->48/1,400<!--/claim--> |
| G5, recombined terms against sparse regression | met | <!--claim v3.gate.g5.count-->2,232<!--/claim--> against <!--claim v3.gate.g5.versus-->2,018/2,440<!--/claim--> |
| G6, against the closed list of training structures | met | <!--claim v3.gate.g6.count-->2,297<!--/claim--> against <!--claim v3.gate.g6.versus-->2,166/2,440<!--/claim--> |
| G7, recombined terms against all training terms, unseen structures | **not met** | <!--claim v3.gate.g7.count-->427<!--/claim--> against <!--claim v3.gate.g7.versus-->626/800<!--/claim--> |

  - As registered, the model is called a classifier over known structures with regression of the constants, and results of `model_recombined` on unseen structures are credited to the regression.
  - The laws are counted after refitting. Exact before refitting at 1% noise: <!--claim v3.known.model_selected.noise_0_01.exact-->0/600<!--/claim-->; over all noise levels <!--claim v3.known.model_selected.physics.exact-->2/2,440<!--/claim-->, the registered closed list <!--claim v3.known.training_structures_ic.physics.exact-->253<!--/claim-->. The gate of the roadmap, which asks for exact laws, stays unmet.
- **Objection to G6:** The lead comes only from noisy trajectories of three systems (double well <!--claim v3.known.model_selected.double_well.recovered-->158<!--/claim--> against <!--claim v3.known.training_structures_ic.double_well.recovered-->85<!--/claim-->, Duffing <!--claim v3.known.model_selected.duffing.recovered-->166<!--/claim--> against <!--claim v3.known.training_structures_ic.duffing.recovered-->130<!--/claim-->, composite potentials <!--claim v3.known.model_selected.composite_potential.recovered-->151<!--/claim--> against <!--claim v3.known.training_structures_ic.composite_potential.recovered-->123<!--/claim--> of 200). The list knows the structures but not how often they occur. In <!--claim v3.why.same_number_of_constants-->191<!--/claim--> of its <!--claim v3.why.wrong_structure-->236<!--/claim--> wrong answers on noisy trajectories the chosen structure has as many constants as the true one, so its criterion cannot decide.
- **Post hoc analysis (exploratory; written after the test scores had been seen, rules chosen on 300 validation trajectories):**
  - The same list with the frequencies of structures and constants in training (`list_prior`) recovers <!--claim v3.known.list_prior.physics.recovered-->2,300<!--/claim--> records, the network <!--claim v3.known.model_selected.physics.recovered-->2,297<!--/claim--> (<!--claim v3.known.model_selected.vs_list_prior.physics.recovered.only_other-->16<!--/claim--> and <!--claim v3.known.model_selected.vs_list_prior.physics.recovered.only_method-->13<!--/claim--> discordant, p = <!--claim v3.known.model_selected.vs_list_prior.physics.recovered.p-->0.71<!--/claim-->). With a fit of the trajectory in addition, named as the primary variant before tuning, it recovers <!--claim v3.known.list_trajectory_prior.physics.recovered-->2,311<!--/claim--> (p = <!--claim v3.known.model_selected.vs_list_trajectory_prior.physics.recovered.p-->0.0094<!--/claim-->). The second comparison favours the list by its better fit, too, and is not used to rank list and network.
  - Counting equal laws instead of equal structures there is no lead even over the registered list: <!--claim v3.known.model_selected.physics.law_agrees-->2,329<!--/claim--> against <!--claim v3.known.training_structures_ic.physics.law_agrees-->2,323<!--/claim--> (p = <!--claim v3.known.model_selected.vs_training_structures_ic.physics.law_agrees.p-->0.24<!--/claim-->).
  - On unseen structures, combinations of training terms with a fit of the trajectory recover <!--claim v3.new_structure.terms_trajectory_prior.physics.recovered-->744/800<!--/claim-->.
  - No scored target occurs in training. Nearly every test record of heat, wave, pendulum and harmonic oscillator has a training neighbour whose constants agree to three digits.
- **Corrections during the analysis:** The McNemar test of `scripts/released_models_heldout.py` failed above 1,023 discordant pairs and now uses integers; the published smaller cases do not change. The message of commit `84bde13` says that the rules of the lists were fixed before any test record was read. That is too strong. They were fixed before these lists were run on a test tier, but after the scores of the network and of the registered list were known. The code says so.
- **Reading:** Question 1 has a double answer. G6 is met as registered, G7 is not. The first conclusion of entry 029, that a network adds nothing to a closed list on known structures, holds for the small model, for field equations and for trajectories without noise. On noisy trajectories the large network is better than a list that ignores frequencies, and no difference was found from one that uses them.
- **Decision:** G4 and G7 are named wherever the result is mentioned. The number of `list_prior` stands beside G6. No statement about the spread between seeds is made from one run. The test records are used up; a confirmation needs a new registration.

### Entry 041: Open questions after the registered run
- **Date:** 2026-12-28
- **Open questions:** Questions 3 and 4 of entry 037 remain. New ones:
  1. Is there a setting in which a network beats a list that knows the training frequencies, for example constants far from all training records or a list too long to enumerate? In this run the 48 trajectories farthest from training speak against it (<!--claim v3.distance.from_0_1.vs_list_prior.only_method-->0<!--/claim--> against <!--claim v3.distance.from_0_1.vs_list_prior.only_other-->6<!--/claim--> discordant records), but the ranges were chosen afterwards.
  2. How large is the spread between trainings of this size?
  3. Does the network gain if its own candidates are compared by a fit of the trajectory? This needs the weights.

### Entry 042: The structure beam in the C++ runtime
- **Date:** 2026-12-28
- **Question:** Entry 028 repaired the search in Python only. Does a port to the C++ runtime give the same hypotheses, and should the Studio use it?
- **Method:** `structure_beam` in `engines/implicate-rt` shares its code with `beam_decode`; they differ in the treatment of digits and in the ranking. The lists of hypotheses, their order and their scores are compared with `reranking.structure_beam` on heat, wave, trajectory and symbolic records, for several beam sizes, with a model trained in the test and by hand with the small CPU model. `criterion` and `choose` are compared on random values.
- **Ties:** A first test model with round logits gave different lists. Two sequences without common structure had the same sum of logits, and the rounding of single-precision probabilities decided between them. The scores agreed; the order was arbitrary in both programs. The test now computes the smallest margin that decided a list and calls a list undecided if this margin is within the tolerance of the scores. All other lists have to be identical. The runtime computes the log-probabilities in single precision, as PyTorch does, and adds them in double precision, so sequences with the same log-probabilities tie exactly in both programs.
- **Result:** All these lists were identical, also the few undecided ones. The right structure is first as often as in Python, and `beam_decode` returns the same sequences as before. The counts are not in the ledger and are therefore not given here.
- **Second check:** A separate comparison on untrained models of random size, on more records of the small CPU model and on models with constant output found one fault. The runtime rounded a log-probability only after computing it in double precision. A nearly certain token then had a tiny negative score, where PyTorch gives 0, and with few beams another hypothesis could be kept. This was corrected. The lists that still differ, nearly all of them from very wide beams or models with constant output, contain a tie or a margin within rounding.
- **Studio:** The default was chosen on validation records and newly generated records of functions and implicit curves, with the small CPU model. After refitting, the first hypothesis of the structure beam is right more often than that of the token beam for both kinds of record. Without refitting, which is how the Studio judges a function (R² of at least 0.98), the first hypotheses do equally well, and the best-fitting one of the list does better. The Studio therefore searches over structures and answers with the hypothesis that fits the sketch best.
- **Limits:** One small model on records of its own generators. Hand-drawn sketches and the released models were not tested. The task token `<TASK:SKETCH_2D>`, which the Studio sent by default until then, does not occur in the training data of this model, so the comparison used `<TASK:DATA_REG>`. With the unknown token both searches do much worse. The first hypothesis of the structure beam then names the right structure less often than that of the token beam, and the best-fitting one of its list no less often.
- **Task token:** Only v0 and v1 were trained with `<TASK:SKETCH_2D>`; for all later models the Studio sent an untrained token. The default is now `<TASK:DATA_REG>`, under which every model has seen functions. For v0 and v1, where this token also marks derivatives, `--model-task SKETCH_2D` restores the other one.
- **Decision:** `train.py` keeps the token beam. It is the method behind the published row `model` and a progress metric; training and selection do not depend on it. The misfit stays in Python, so the runtime alone cannot select a law for a physics record.

### Entry 043: PySINDy and Operon on the records of the registered run
- **Date:** 2026-12-28
- **Question:** How do external programs do on the records of the registered run `implicate_v3`, with the same input and scoring? Until now every method for comparison was the project's own (open question 4 of entry 037).
- **Status:** Exploratory. The test records had been scored for the registered run and analysed before this comparison was planned. The registered verdict does not change: G1, G2, G3, G5 and G6 met, G4 and G7 not met.
- **Method:** PySINDy 2.1.0 on fields (weak form, the reconstructed field of the internal regression) and trajectories, Operon (pyoperon 0.6.2) on trajectories, functions and derivatives. Libraries with the terms of the generators. Settings chosen on the validation records of the internal rules by the number of recovered laws. After a review of the first protocol by validation records alone, which added stronger settings, the final one was committed (`0cd9df6`) and the test tiers were scored once. Operon scored the first 100 functions and derivatives per tier, a sample fixed in the protocol. PySR was not run, because its Julia packages could not be downloaded.
- **Result,** laws recovered after refitting:

| Records | PySINDy | own rule | Operon | own rule | network, `model_selected` | best registered method without a network |
|---|---|---|---|---|---|---|
| known structures, physics (2,440) | <!--claim external.known.pysindy.physics.recovered-->2,207<!--/claim--> | <!--claim external.known.pysindy_own_rule.physics.recovered-->1,945<!--/claim--> | – | – | <!--claim v3.known.model_selected.physics.recovered-->2,297<!--/claim--> | <!--claim v3.known.training_structures_ic.physics.recovered-->2,166<!--/claim--> |
| known structures, trajectories (811) | <!--claim external.known.pysindy.trajectories.recovered-->608<!--/claim--> | <!--claim external.known.pysindy_own_rule.trajectories.recovered-->378<!--/claim--> | <!--claim external.known.operon.trajectories.recovered-->604<!--/claim--> | <!--claim external.known.operon_own_rule.trajectories.recovered-->354<!--/claim--> | <!--claim v3.known.model_selected.trajectories.recovered-->677<!--/claim--> | <!--claim v3.known.training_structures_ic.trajectories.recovered-->542<!--/claim--> |
| new structures, physics (800) | <!--claim external.new_structure.pysindy.physics.recovered-->691<!--/claim--> | <!--claim external.new_structure.pysindy_own_rule.physics.recovered-->565<!--/claim--> | – | – | <!--claim v3.new_structure.model_selected.physics.recovered-->3<!--/claim--> | <!--claim v3.new_structure.training_terms_ic.physics.recovered-->626<!--/claim--> |
| new structures, trajectories (400) | <!--claim external.new_structure.pysindy.trajectories.recovered-->295<!--/claim--> | <!--claim external.new_structure.pysindy_own_rule.trajectories.recovered-->179<!--/claim--> | <!--claim external.new_structure.operon.trajectories.recovered-->228<!--/claim--> | <!--claim external.new_structure.operon_own_rule.trajectories.recovered-->222<!--/claim--> | <!--claim v3.new_structure.model_selected.trajectories.recovered-->0<!--/claim--> | <!--claim v3.new_structure.training_terms_ic.trajectories.recovered-->227<!--/claim--> |
| Korteweg–de Vries, withheld (200) | <!--claim external.new_family.pysindy.kdv.recovered-->154<!--/claim--> | <!--claim external.new_family.pysindy_own_rule.kdv.recovered-->200<!--/claim--> | – | – | <!--claim v3.new_family.model_selected.physics.recovered-->0<!--/claim--> | <!--claim v3.new_family.sparse_regression_ic.kdv.recovered-->200<!--/claim--> |
| radial Kepler, withheld (200) | <!--claim external.new_family.pysindy.kepler_radial.recovered-->137<!--/claim--> | <!--claim external.new_family.pysindy_own_rule.kepler_radial.recovered-->0<!--/claim--> | <!--claim external.new_family.operon.kepler_radial.recovered-->168<!--/claim--> | <!--claim external.new_family.operon_own_rule.kepler_radial.recovered-->156<!--/claim--> | <!--claim v3.new_family.model_selected.physics.recovered-->0<!--/claim--> | <!--claim v3.new_family.sparse_regression_ic.kepler_radial.recovered-->178<!--/claim--> |

  - Primary comparison, PySINDy against the network on known structures: <!--claim external.known.pysindy.vs_model_selected.physics.recovered.only_method-->12<!--/claim--> records only by PySINDy, <!--claim external.known.pysindy.vs_model_selected.physics.recovered.only_other-->102<!--/claim--> only by the network, p = <!--claim external.known.pysindy.vs_model_selected.physics.recovered.p-->6 × 10⁻¹⁹<!--/claim-->.
  - New structures, PySINDy against regression over the training terms: <!--claim external.new_structure.pysindy.vs_training_terms_ic.physics.recovered.only_method-->81<!--/claim--> against <!--claim external.new_structure.pysindy.vs_training_terms_ic.physics.recovered.only_other-->16<!--/claim-->, p = <!--claim external.new_structure.pysindy.vs_training_terms_ic.physics.recovered.p-->1 × 10⁻¹¹<!--/claim-->. The post hoc fit of the trajectory (`terms_trajectory_prior`) recovers more, <!--claim v3.new_structure.terms_trajectory_prior.physics.recovered-->744 of 800<!--/claim-->.
- **Corrections after an independent check:** The check counted all numbers again without a difference and found no way for a label to reach the tools. Two labels of the ledger were wrong and were corrected. It also changed the reading in three places. (1) The laws of PySINDy and of the network agree with the true ones about equally often after the common refit, but this refit fails on noisy trajectories even for the true structure. With its own constants PySINDy agrees in <!--claim external.known.pysindy.trajectories.law_agrees_own_constants-->762<!--/claim--> of 811 trajectories, the refitted network in <!--claim v3.known.model_selected.trajectories.law_agrees-->704<!--/claim-->. (2) The misses on the Korteweg–de Vries equation come from the chosen setting and the grid of the field; on a finer interpolation it recovers <!--claim external.new_family.pysindy.finer_grid.kdv.recovered-->199<!--/claim--> of 200. (3) The zero recoveries of the network on new derivatives are a matter of notation in the sample examined.
- **Reading:** On known structures the network names the exact structure more often than PySINDy, but lists that know the training frequencies do as well without a network, and the law of PySINDy with its own constants describes trajectories at least as well. On new structures and families the network's own answers are almost never right, while PySINDy and the internal regressions recover most laws. The lead of the tools over the registered regressions on trajectories needs the ranking by integration in time that the adapter adds.
- **Decision:** The comparison is quoted as exploratory, with the counts of the tools' own rules beside the chosen settings. Nothing is said about PySR.
- **Open questions:** A comparison on new records, with PySINDy on finer grids and with a common refit that fits the trajectory; PySR; a public benchmark.

### Entry 044: Trial of the application
- **Date:** 2026-12-28
- **Question:** Can the plotter run unchanged in one application for five systems and the web, and do native code and WebAssembly give the same plots?
- **Status:** Answered for Linux, Windows and Android on one device each (see the test on real devices below), and for macOS and the iOS simulator on machines of GitHub with Intel processors. No Mac with an Apple processor and no iPhone was tested.
- **Method:** `app/` with Tauri 2.13.1 and Svelte 5 ([ADR-009](ADRS/ADR-009-application-shell-and-third-party-code.md)). 32 stored plots, 16 with operations that IEEE 754 fixes and 16 with library functions, with a fingerprint over bounds, depth and label of every cell. Rust 1.100.1. The machine was shared with other work, so the times are only a guide.
- **Result:**
  - Native code and WebAssembly give the same packed answers byte for byte for all 32 plots, in Node.js, in Chromium and in the Linux application.
  - `sin(x*y) = 0` at depth 8: about 4 ms in the Linux application and about 3 ms as WebAssembly in Chromium (median of 15 plots, each). The limit for the phone, about 100 ms, is untested.
  - The deepest admitted equations run in WebAssembly and on a stack of 1 MB; one level more is refused before the reader is called.
  - The WebAssembly module has 155 kB, the deb package 1.7 MB, the AppImage 80 MB.
  - In a trace of 12 seconds the Linux application opened no internet socket.
- **Limit of the comparison:** Moving every result of sin, cos, exp and ln by one unit in the last place, up or down, changed none of the 32 plots; a relative change of 10⁻¹² changed one. Equal fingerprints therefore show equal plots, not equal libraries. The error bound of the library functions stays an assumption on every system.
- **Fault found by the tests:** The numbers on the axes were first drawn over the curve and covered marked cells. The marked cells are now drawn last.
- **Faults found by a review and corrected:** In the application a lock was held during the whole plot, so the window froze when the input changed while a slow plot ran. The curve and the word "Enclosed" of the former equation stayed beside a new one until its plot was finished. Errors named internal tokens and sometimes the wrong place. For each there is now a test.
- **Slowest plot:** The limits admit slow equations. One of 886 characters, a sum of 99 general powers, took about 20 seconds at depth 10 in WebAssembly.
- **Test on real devices**, 28 December 2026, workflow run 52288059090, version 0.8.0-trial.1, reported from the laptop of the maintainer:
  - Laptop Lenovo 83DG, i7-14650HX, Windows 11 26H2, WebView2 159: 32 of 32 plots equal; `sin(x*y) = 0` at depth 8: 3.6 ms (median of 15).
  - Phone Motorola moto g35 5G, Android 15, WebView 159.0.8154.107: 32 of 32 plots equal; the same plot 11.0 ms. Start in 0.3 s. Zoom by button, moving, typing and turning the phone worked.
  - While dragging without a pause on the phone, 57 of 393 pictures (14.5 %) were late.
  - Not tested: pinching, and the warning of Windows after a download with a browser.
  - Seen on both devices: numbers of the axes are hard to read where the curve crosses them. On the laptop at 150 %: the last buttons touched the border of the window, the steps of depth 8 looked coarse, and the window had the wrong title.
- **Test on Apple systems**, 28 December 2026, workflow run 52312143668, commit `472dfaf`: 32 of 32 plots equal on macOS (x86-64) and in the iOS simulator (x86-64), and the application started on both. The universal macOS application and the unsigned iOS application for devices were built; their code for Apple processors was not run. Two attempts to package the iOS application had failed before. The first correction (one version of Xcode for the whole computer) did not change the error; asking for any simulator instead of a named one did (`app/scripts/intel-mac/xcodebuild`).
- **Decision:** The gate of phase 1 (installation on both devices, typing, less than about 100 ms on the phone) is met.

### Entry 045: Graph view of the application
- **Date:** 2026-12-28
- **Question:** Can the page be built as designed without weakening what "Enclosed" says, and does the new formula reader change any stored plot?
- **Status:** Built and tested on Linux, x86-64, in Chromium 159 and as a deb package. No other browser, system or device was tested, and nobody outside the project has used it, so the gate of phase 3 is open.
- **Reader:** With `abscissa::notation` in place of `parse_implicit` all 32 stored plots keep their fingerprints, natively and as WebAssembly. The reader exchanges the sides of `F = y`; the application keeps left minus right, because the signs of the tiles are explained with these words.
- **Printed formulas:** The tree of printed parts was written in one line and read again for all formulas of the tests of the reader, 400,000 random inputs among them. The expression was the same, also where the tree says that a multiplication sign may be left out.
- **Proposals:** For all 759,375 rows of five tokens out of fifteen, every error names a place, and every proposed equation can be read.
- **Drawing:** For six curves, three views, five widths of lines and two orders every pixel with a marked cell shows the full colour of a curve that marks it. In Chromium the table of cells of four curves was compared with the pixels of the canvas at 1440 × 900 and at 390 × 844 with three pixels per unit; no pixel was wrong.
- **Sign test:** `(x^2 + y^2 - 9)^2 = 0` at the 1,050,625 points of a grid of 1,024 by 1,024 cells on [-4.5, 4.5]²: the sign never changes. The first page computes this on the device. It says something about this method and this equation only.
- **Palettes:** Text has a contrast of at least 4.5 and curves of at least 3 on every ground in all ready palettes. Curves and the colour of "Enclosed" differ by at least 8 (OKLab × 100) for normal, red-blind and green-blind eyes in the standard palette and for blue-blind eyes as well in the colour-blind safe one, in a simulation after Machado et al. (2009). No person with a colour vision deficiency has checked them.
- **Accessibility:** axe 4.14.1 finds no violation in the tested states. This does not replace a test with a screen reader, which is open.
- **Times:** On a shared machine with four cores, view 10 by 9.75, depth 11: the elliptic curve about 10 ms, `sin(x^2+y^2) = cos(xy)` 91 ms, the dense example 0.2 s, all natively or as WebAssembly in one run each. While the plot is dragged at 1440 × 900 with two pixels per unit, a picture takes about 16 ms in the median. The slowest equation of entry 044 takes 13 s at depth 10 and 53 s at depth 11.
- **Stack:** The deepest admitted equations need less than 512 kB in an optimised build. Without optimisation some need up to 2 MB; the test uses 4 MB there.
- **Faults found by the tests and by looking at pictures:** a menu under the plot on tablets, a page wider than the screen at 200 % text, formulas cut off without a sign of it, a loop between the drawing and the place of a box, a box that lost its field when it was opened by a click. All are corrected.

### Entry 046: Corrections of the Graph view after two reviews
- **Date:** 2026-12-28
- **Question:** Two reviews used the finished Graph view as a stranger would. Where did it say or draw something false, lose work, or fail a beginner?
- **Status:** Corrected and tested on Linux, x86-64, in Chromium 159 and as a deb package. The Graph view has still not been on a phone, and the gate of phase 3 is open.
- **False statements found:**
  - While the view moved, the page said "no point of equation 1" for a view that contained a circle, for as long as the pointer moved. The delay for the honest text was counted from the last movement, not from the last valid answer, and plots longer than a second were given up at every movement. Now nothing is stated while something moves.
  - The box of the trace kept the number of a cell when the result changed, and called a cell at radius 2.4 an undecided cell of a circle of radius 3. It now keeps a point and looks for the cell in the result that is shown.
  - With a slider, the curve of a former value stood in full colour. Now it is dotted when it is older than a tenth of a second.
- **Loss of work found:** The Linux application overwrote a project file that it had just refused to open, because the path was taken over before the page had read the text.
- **Functions with a limited domain:** `y = ln x` left 49.94 % of the first view undecided and `y = sqrt(x)` 33 %, drawn as solid colour. The intervals were right, since they speak only about points at which the function is defined, but the plotter had no way to say that there are none. The evaluators now return whether a function is defined everywhere, nowhere or possibly somewhere on a box (`abscissa::Domain`), and the plotters exclude tiles on which it is defined nowhere. Check: 4,000 random expressions with 24,000 points against multiple-precision arithmetic. Of 5,278 points at which the function is undefined, 4,386 lay in boxes that were recognised as such, and no point with a value did.
  - One of the 32 stored plots changed, `x*ln(x) = y`: 696 marked cells instead of 11,448. Two plots with a limited domain were added. The counts of `bench_implicit1k` are the same as before.
  - Poles such as those of `y = 1/x` stay undecided. The plotter now says in which cells the function is not certainly defined; they are drawn as thin lines and counted.
- **Slow plots:** The plotters can be given up at every tile. Six abandoned plots of 50 s each no longer delay a following one; before, a circle had to wait 58 s in the application. Slow equations show a picture of depth 8 first.
- **Moving the picture:** The finished picture is moved and the new one is made less often. In Chromium at 390 by 844 with the processor slowed down four times, on a shared machine, 3 to 17 of about 300 pictures came later than 25 ms with two curves, against 78 and 87 before. This is no measurement on a phone.
- **What the former tests had missed:** They filled fields without a tap or a click, looked at the page only at rest, and compared pixels only for curves of equal depth. In the figure as SVG a finer curve covered half of the cells of a coarser one.

### Entry 047: Second test on real devices, Graph view
- **Date:** 2026-12-28
- **Question:** Does the Graph view hold on the laptop and the phone of entry 044, and what do they show that the tests on Linux did not?
- **Status:** The plots are equal on both devices. Four faults and five smaller ones were found. They are corrected and tested on Linux, x86-64, in Chromium 159; the corrections have not been on a device, and the parts for Android were not built where they were written. The gate of phase 3 is open.
- **Test**, workflow run 52321169033, commit `49aae17`, reported from the laptop of the maintainer:
  - Laptop Lenovo 83DG, Windows 11, WebView2 159: 34 of 34 plots equal; `sin(x*y) = 0` at depth 8: 3.4 ms (median of 15).
  - Phone Motorola moto g35 5G, Android 15, WebView 159.0.8154.107: 34 of 34 plots equal; the same plot 10.8 ms.
  - Late pictures on the phone: 19 of 1042 (1.8 %) and 11 of 1049 (1.0 %) while dragging for 10 s; 33 of 226 (14.6 %) while moving the two sliders. The first version had 57 of 393 (14.5 %) while dragging, but it was measured with several short swipes, so the comparison is not exact. Windows was not measured.
  - Pinching and turning worked. Both were simulated through adb and not done by hand.
- **Faults, their causes and what holds now:**
  - *Back on the phone left the application while a menu was open, and Undo was empty afterwards.* Nobody listened to Back. Undo was lost because Android 13 and later move an application into the background only if the home screen has started it; in every other case Back ends it (read in the source of Android 14 and 15, `ActivityClientController.onBackPressed`). Now Back closes what was opened last, and with nothing open the application goes into the background without being ended. The last 50 steps for Undo are also kept on the device whenever the page is hidden, so that they survive the end of the process. In the first version of this correction the page listened to Back only while something was open. In the emulator (run 52373938457) Back then left the application with the keys for formulas and with the settings open, while the same steps had passed in the run before. The cause inside the system was not found. The page now listens all the time and asks to leave when nothing is open; the check repeats Back with the settings eight times.
  - *Clock and symbols white on white, with a light application on a dark phone.* The generated activity chooses them after the system. Now the page says whether it is dark. By the source of the parts used, iOS had the same fault, and on Windows only the title bar differed from the page; it can be read in both cases, because the system draws all of it.
  - *`y = ln x` as second equation without hatching and tint, while the button for the tiles was on.* The tiles belonged to the first equation, which was hidden. Now they belong to the selected equation if it is shown, otherwise to a shown one, unless the user has chosen one.
  - *Status line cut off at the default size of the window.* Now parts of it give way in a fixed order.
  - *Numbers of the axes* could move up to 60 units away from their tick, and in the preview of a figure the same distances were larger in relation to the picture. Now a number stands at its tick or is left out.
  - *Export window* with two scrollbars, a dialog for every file and the wrong proposed name; a tooltip over the menu of the project; *New project* over unsaved work without a word. All corrected; Undo now also restores the file to which a project belongs.
- **Moving a slider:** In Chromium at 390 by 844 with the processor slowed down four times, the page worked longer than 16 ms on 172 and 175 of 231 and 234 new curves: each was drawn as a whole within one refresh of the screen. Pictures that take long are now made in parts of about 5 ms, and the former picture stays until the new one is complete: 25 and 30 of 222 and 218. Late refreshes went from 39 and 52 of about 840 to 21 and 19 of about 790 on a machine that was shared with other work. This is no measurement on a phone.
- **Relatives of these faults, looked for afterwards:** the keyboard of the system left no room for the open line on a phone; on Android the page would lie below the bars of the system with a web view before version 136, and the keyboard would cover it before version 139 (from the documentation of the web view, not seen); now the activity gives the page the free part of the window itself; the export window had two scrollbars again on a phone on its side; the line below the plot was too full on tablets of 900 pixels.
- **Review of the corrections**, the same day, without a device. Two of them had made something worse:
  - *An axis could be without any number* where curves cross both borders, for example in "Rings" on a phone (0 numbers on both axes in a plot of 390 by 420). Now the numbers stand inside the plot in that case, at the end of long ticks. A view such as sin(20x) sin(20y) = 0 has no room for any number; the page then names the view in words.
  - *The page could say "Enclosed" over a picture of former values.* A picture that is made in parts comes later than its result, and the words waited for the result only: up to 12 refreshes in twelve movements at 1600 by 1000 with two pixels per unit and the processor slowed down four times. The words now wait for the pixels, and a test compares both after every refresh. The same test showed that the description of the plot for screen readers had always named a new text for a moment together with the result of the former one; corrected.
  - The former test had asked the state of the page and not the canvas for the age of the curve. Measured at the canvas, under the same conditions, the oldest curve in full colour was 216 to 365 ms old in three runs, against 368 and 462 ms in the review. A picture in parts is now finished at once after 60 ms, and on a device that needs more than 40 ms for one the moving picture has one pixel per unit. The machine was shared with other work.
  - Older faults found on the way: a project saved as "New project" made the menu of the project unusable for good, because its entries were told apart by their names; the key Return replaced files in the question about existing ones; Undo was lost if the application ended while the examples lay over a project; a larger standard font of the browser pushed the tools under the inspector.
- **What the former tests had missed:** They had no Back button, no colours of the system beside those of the page, no keyboard that takes room, four sizes of windows, and equations that were always shown.

### Entry 048: The C++ engines in the application
- **Date:** 2026-12-28
- **Question:** How can the C++ engines run in the application on every system and in the browser, and do they give the same results there?
- **Status:** Works on Linux (x86-64, and ARM64 in the emulator QEMU) and as WebAssembly in Node.js 22 and Chromium 159. The builds for Windows, macOS, Android and iOS are described in the workflow and have not run. No view of the application uses shapes yet.
- **Decision:** Emscripten 7.0.5 for the C++ files of the web version, linked by Rust into the one module; the compiler of each system elsewhere ([ADR-010](ADRS/ADR-010-cpp-engines-in-the-application.md), with the table of the trials). The simulation engine compiles and runs the same way.
- **Two causes of differences found:**
  - The vertices of a mesh had other numbers with GCC than with Clang, because three calls that number vertices stood in one list of arguments, whose order of evaluation is open. The shape was the same. The calls now follow one another.
  - `x^2` was computed by `pow`. The functions `pow` of glibc and of WebAssembly differ in the last digit for some squares. The application now writes integer powers as products before it hands the tape to C++. The plotter is unchanged.
- **Result:** 22 stored shapes that use only operations fixed by IEEE 754 are equal bit by bit in all three builds. 10 with sin, cos, exp, ln, general powers or rotations have equal numbers of parts and agree up to 1e-11 in area, volume and distance. Moving these surfaces by 1e-13 changes no number of parts.
- **Meshes:** The edges are now numbered without a hash table and the samples are taken eight at a time. 72³ cells of a surface with five holes: 57 instead of 73 ms on the same shared machine. All published numbers for the sphere and the torus, except the times, came out the same again.
- **Times,** the same machine, best of seven, with analysis and packing: that surface with 187,656 triangles 87 ms as WebAssembly, with the measured distance at 1.3 million points 257 ms; z = (x² + 3y²) e^(1-x²-y²) on 120 by 120 cells 9 ms, against 148 ms by tetrahedra on 120 × 120 × 74. A section takes 5 ms in Chromium.
- **Checks against known values:** tables in [METHODS, sections 10 and 11.4](METHODS.md#10-surface-meshes).

### Entry 049: The picture in space
- **Date:** 2026-12-28
- **Question:** Does the drawn picture show the mesh of the engine, does turning compute nothing, and is it smooth?
- **Status:** Works in Chromium 159 and in the Linux package under a virtual display (WebKitGTK), light and dark, at 1440 × 900, 1024 × 768, 390 × 844 and 360 × 640, with text up to 200 %. Not run on Windows, macOS, Android, iOS, Safari, Firefox or any device with a graphics card.
- **Picture against mesh:** all 187,656 triangles of the surface x⁴ + y⁴ + z⁴ − 5(x² + y² + z²) + 11.8 = 0 were projected by the test from direction and elevation alone and compared with a picture of the screen, four views at two sizes. No pixel of the mesh is missing; at most ten pixels of a picture lie more than one pixel outside it.
- **Section:** the undecided cells of the plotter, taken from the exported table, all lie under the drawn line, for z = 1.5 and x = 1. In unit tests the enclosed cells contain the cut of the mesh for five planes, three along the axes and two slanted.
- **Turning** sends no job to the engine; the test counts them.
- **Smoothness, only without a graphics card:** Chromium draws with the processor here. While the surface with 187,656 triangles turned, 156 of 454 pictures at 1440 × 900 and 150 of 373 at 390 × 844 came later than 25 ms; with the processor slowed down four times 151 of 341. The scripts of the page took about 1 % of the time. z = (x² + 3y²) e^(1−x²−y²) with 28,800 triangles: 4 of 439. Shapes in four dimensions, which need no WebGL: none of 443.
- **Causes of slowness that were removed:** smoothed edges by the driver (now only with a graphics card), thousands of small rectangles drawn as instances, and a flat picture of the section that was drawn again with every movement.
- **Faults found by the tests:** the first page asked for its small pictures again and again; playing made every picture a step of undo; the focus of the keyboard changed the picture on its way through the list.
- **Open:** the same measurement on the phone and the laptop; a gate for smoothness was never fixed as a number, only "smooth turning".

### Entry 050: Corrections of the picture in space after two reviews
- **Date:** 2026-12-28
- **Question:** Two reviews used the built application, one for correctness and one for its use. Which of their findings are faults, and are they gone?
- **Status:** Corrected and tested in Chromium 159, in Node.js and natively on Linux. Nothing of it was run on Windows, macOS, Android, iOS, Safari, Firefox or a device with a graphics card, and the workflow did not run.
- **Two false statements:**
  - "Parts smaller than a cell can be missing" is not the whole truth. In the box −5 to 5, (x² + y² + z² − 9)² (x² + y² + z² − 1) = 0 showed only the sphere of radius 1, labelled Measured. Marching tetrahedra need a change of sign. The bridge now examines the cells away from the triangles with interval and affine arithmetic: 8,840 cells of this surface cannot be excluded, and the page says so. For the five ordinary surfaces of the test, with 72³ cells, none is left, so there the statement is stronger than before: parts can be missing only in cells with triangles and in those that touch them. This is a statement of interval arithmetic under the assumptions of the plotter; the surface keeps its label.
  - The slice of the cube with a corner along the fourth axis had 12 corners at s = 0 and 8 at s = ±1 instead of 6 and 4. The angle 35.264390° is rounded, so corners lay 4e-9 beside the plane and were cut off one by one. Corners within 3e-7 of the size now count as lying in the plane. All marks of the four positions are tested in C++ and through the bridge.
- **Hemisphere:** z = √(1 − x² − y²) on 40 × 40 cells had an area of 4.87 instead of 2π = 6.28, because every triangle with a corner without a value was left out. With the edge looked for between the points it is 6.29. This is the only one of the 32 stored shapes that changed.
- **A fault that the new tests found:** on narrow phones a formula that needed about the whole row changed between one and two lines without end. Its place is now compared with the same width in both cases.
- **Tests:** 183 in the browser, 114 in Node.js, 14 for surfaces and polytopes in the bridge, and the C++ suites; new ones for every finding that can be tested here. Late pictures while turning without a graphics card: 154 of 470 at 1440 × 900 and 125 of 366 at 390 × 844, as before.
- **Cost:** the search for missed cells makes the last step of the surface with 187,656 triangles longer, natively from 194 to 308 ms (median of seven) on the shared machine. The surface is seen before that.
- **Changed after the review of use:** equal lengths as the rule, the first formula with z opens space, a turn about the point under the pointer, and the rest of the list in the [changelog](../CHANGELOG.md).
- **Not followed:** looking along an axis in perspective puts numbers over the surface. Changing to a parallel projection by itself, as Blender does, would change a setting that the user chose; it is left as it is. An angle such as 35.26439 stays in its field with all digits, because a rounded number is never shown as the value; captions round it.
- **Open:** z = f(x, y) is not examined for missed peaks; the edge of the domain for F(x, y, z) = 0; everything that entry 049 leaves open.

### Entry 051: The corrections of the Graph view in the application with space
- **Date:** 2026-12-28
- **Question:** The corrections after the second test on devices (entry 047) and the picture in space (entries 048 to 050) were made side by side. Do the corrections hold in space as well, and does the merged application read the files of both?
- **Status:** Merged and tested on Linux, x86-64: in Chromium 159, in Node.js, natively, and as a deb package under a virtual display, all without a graphics card. Nothing of it was run on Windows, macOS, Android, iOS, in an emulator or by the workflow.
- **State:** Merged are the commits of the Graph view up to `18fdf0e`, in two steps, because four of them came while the first step was being tested. With them the page answers Back all the time, and colours for the pointer apply only where there is one, in space as well.
- **Numbers of entries:** Both branches had an entry 047. The one on the devices keeps its number. The three on shapes and space, called 047 to 049 in the messages of their commits, are 048 to 050 here.
- **Back on Android** closes in space what was opened last, for example a menu, the properties, a section that the user has switched on, playing, a tool, and the keys. A section that came with a file is part of the project and stays.
- **Files:** A figure, a mesh or a table of a section and the files saved with it need one dialog and get one name; tested for SVG, PNG, STL, OBJ and both kinds of CSV with stand-ins for the commands of the application.
- **Project format:** One version 2, with space and with `tiles = selected`. Ten stored files, written by the code of four earlier commits and by this one, open without a note and keep their meaning. The first versions with space wrote `tiles = off` when the plane was empty, so `off` counts as `selected` in such a file. The steps for Undo that survive the end of the application contain the picture in space now; steps kept by an earlier build are dropped once, the project is not.
- **Words and pixels:** A test compares the statement with the drawn surface after every refresh while a slider moves, with the processor slowed down four times. With WebGL2 both change in the same refresh, also without a rule for it. Without WebGL2 the page had stated the new result over the former picture, because the simple drawing gets a coarser mesh of its own first; now the words wait for it.
- **Faults found on the way:**
  - A surface that came from a file or a former start with the plane only kept the box from -5 to 5 when it was drawn in space: `z = 10x` was cut off at 5. Its heights are looked for now.
  - After a look into space the first equation of the plane was selected and not the one before, and the tiles moved with it.
  - The choice between plane and space had made the bar of the tools too full in windows of 900 to 950, 1200 to 1230 and about 1300 units. In a window of 480 by 320 the line below the picture lay outside, and in low windows the examples of the first page and the button for the slice were covered.
- **Not carried over:** Pictures in parts (entry 047) concern the plane only. In space a coarse surface is computed and drawn first. While a slider moved in a window of 390 by 844 with two pixels per unit and the processor slowed down four times, 83 of 102 refreshes for z = a sin(x + y) and 58 of 123 for a surface of the fourth degree came later than 25 ms, the longest after 50 ms. Here the processor draws in place of a graphics card, so this says little about devices.
- **Tests:** 224 in the browser, 132 in Node.js, 44 in Rust for bridge and shapes and 19 for the commands of the application; 34 stored plots and 32 stored shapes; the C++ suites for tapes, meshes, surfaces and polytopes. The check for the Android emulator passes on the page of the application with played answers of adb and finds all seven faults that are played to it.
- **Open:** Everything that entries 047 and 049 leave open: the corrections and the picture in space on the laptop and the phone, and the first run of the workflow with the C++ engines.

### Entry 051: Hybrid method, trained lists with a slot for the network
- **Date:** 2026-12-28
- **Question:** Can one method use what the training corpora say about laws, as the closed lists do, reach structures that do not occur there, and take the network's proposals without being harmed by wrong ones? And does it run on a device without Python?
- **Status:** Development and validation. No test record was scored, neither the old ones, which are used up, nor the new ones.
- **Rule before tuning:** `benchmarks/hybrid/selection_rule.json` was committed first (`d71caa8`). It fixes the criterion, the grid, the records and objective of the choice, the weight of proposals, and three gates on validation records. Later changes are listed in the file with their reasons.
- **Known before:** An earlier trial on the 300 validation trajectories had recovered 265 with the own structure in training and 199 without, with λ = 0.5 and a share of 0.3 for unseen structures. The gates (262 and 190) were set with these counts in view.
- **Method:** [METHODS.md, section 14.9](METHODS.md#149-hybrid-method). Rules chosen on 1,020 development records, new draws whose targets occur in none of the earlier records, then scored on the 1,020 validation records. These were scored more than once, see below; the table shows the last scoring.
- **Result,** validation records, method without a network:

| Records, recovered after the common refit | Count | At least | |
|---|---|---|---|
| fields, all structures known | <!--claim hybrid.gate.field-->535/540<!--/claim--> | 535 | met |
| trajectories, all structures known | <!--claim hybrid.gate.trajectory_known-->263/300<!--/claim--> | 262 | met |
| trajectories, own structure withheld | <!--claim hybrid.gate.trajectory_withheld-->200/300<!--/claim--> | 190 | met |

| Validation records | Known: common refit | Known: own constants | Own structure withheld: common refit | Own structure withheld: own constants |
|---|---|---|---|---|
| trajectories | <!--claim hybrid.validation.known.trajectory.recovered-->263/300<!--/claim--> | <!--claim hybrid.validation.known.trajectory.recovered_own-->293/300<!--/claim--> | <!--claim hybrid.validation.withheld.trajectory.recovered-->200/300<!--/claim--> | <!--claim hybrid.validation.withheld.trajectory.recovered_own-->209/300<!--/claim--> |
| fields | <!--claim hybrid.validation.known.field.recovered-->535/540<!--/claim--> | <!--claim hybrid.validation.known.field.recovered_own-->535/540<!--/claim--> | <!--claim hybrid.validation.withheld.field.recovered-->534/540<!--/claim--> | <!--claim hybrid.validation.withheld.field.recovered_own-->534/540<!--/claim--> |
| functions | <!--claim hybrid.validation.known.function.recovered-->60/60<!--/claim--> | <!--claim hybrid.validation.known.function.recovered_own-->60/60<!--/claim--> | <!--claim hybrid.validation.withheld.function.recovered-->60/60<!--/claim--> | <!--claim hybrid.validation.withheld.function.recovered_own-->60/60<!--/claim--> |
| derivatives | <!--claim hybrid.validation.known.derivative.recovered-->59/60<!--/claim--> | <!--claim hybrid.validation.known.derivative.recovered_own-->59/60<!--/claim--> | <!--claim hybrid.validation.withheld.derivative.recovered-->30/60<!--/claim--> | <!--claim hybrid.validation.withheld.derivative.recovered_own-->30/60<!--/claim--> |
| curves | <!--claim hybrid.validation.known.curve.recovered-->60/60<!--/claim--> | <!--claim hybrid.validation.known.curve.recovered_own-->60/60<!--/claim--> | <!--claim hybrid.validation.withheld.curve.recovered-->60/60<!--/claim--> | <!--claim hybrid.validation.withheld.curve.recovered_own-->56/60<!--/claim--> |

Earlier methods on the same records, common refit. The rules and settings of the first four had been chosen on these records:

| Method | trajectories | fields | functions | derivatives | curves |
|---|---|---|---|---|---|
| network, `model_selected` | <!--claim hybrid.validation.network.trajectory-->262/300<!--/claim--> | <!--claim hybrid.validation.network.field-->535/540<!--/claim--> | <!--claim hybrid.validation.network.function-->60/60<!--/claim--> | <!--claim hybrid.validation.network.derivative-->56/60<!--/claim--> | <!--claim hybrid.validation.network.curve-->60/60<!--/claim--> |
| registered list of training structures | <!--claim hybrid.validation.training_structures_ic.trajectory-->210/300<!--/claim--> | <!--claim hybrid.validation.training_structures_ic.field-->535/540<!--/claim--> | – | – | – |
| PySINDy, chosen setting | <!--claim hybrid.validation.pysindy.trajectory-->243/300<!--/claim--> | <!--claim hybrid.validation.pysindy.field-->533/540<!--/claim--> | – | – | – |
| Operon, chosen setting | <!--claim external.validation.operon.trajectories-->242/300<!--/claim--> | – | <!--claim external.validation.operon.functions-->58/60<!--/claim--> | <!--claim external.validation.operon.derivatives-->60/60<!--/claim--> up to the phase | – |
| `closed_list`, published rule | – | – | <!--claim hybrid.validation.closed_list.function-->60/60<!--/claim--> | <!--claim hybrid.validation.closed_list.derivative-->49/60<!--/claim--> | <!--claim hybrid.validation.closed_list.curve-->60/60<!--/claim--> |
| `closed_list_constants`, published rule | – | – | <!--claim hybrid.validation.closed_list_constants.function-->59/60<!--/claim--> | <!--claim hybrid.validation.closed_list_constants.derivative-->60/60<!--/claim--> | <!--claim hybrid.validation.closed_list_constants.curve-->60/60<!--/claim--> |

- **Second attempt at one gate.** The first version recovered 187 of the 300 trajectories with the own structure withheld and missed the gate of 190. It found no double well, because without this structure no training record has a negative coefficient of q², and the prior of the constants excluded one. The development records show the same fault: none of the 60 double wells there is found either. A constant of an unseen structure now follows the distribution of all terms with a probability of 0.1, a number that was set once and not tuned. The rule for trajectories was chosen again on development records, with the same result, and the validation records were scored a second time. The two other gates had been met before.
- **Reading of the counts:**
  - On fields every structure is right. The five misses are Allen-Cahn and Fisher equations whose constants differ too much from the true ones after both fits, the same number as for the registered list and the network.
  - On trajectories the constants of the method count more often than those after the common refit. The gates use the common refit, because the earlier counts did. With known structures the earlier trial, which had no wider library, recovered two trajectories more.
  - The earlier closed list with rounded constants does as well on derivatives. The simple closed list misses derivatives by notation, a sine for a shifted cosine.
  - Without the own structure, derivatives are the weak point. Their combinations fit each other to the level of rounding.
- **Faults found on the way:**
  - The term for round constants (from `closed_list_constants`) rejected right structures with one constant that the data hardly determine. It now takes the standard error of each constant into account.
  - Without uncertainties, a law with a pole beside a single wrong point fitted that point exactly and won. Divisors that change their sign between points are now refused.
  - The nonlinear fit stopped after four refused steps, so that degenerate starts never moved. The comparison of the C++ engine with Python showed this, because the two chose different laws for two records. Refused steps no longer count as the end.
  - Measured waves with more periods than the training functions were not found from starts drawn for these. Measured pairs have their own starts, with frequencies up to the limit of the sampling.
  - The end point of a fit depended on rounding errors where several sets of constants of one structure fit equally well. Now all of them are compared by the decimals of their constants.
  - These faults were found on development records, in unit tests, on examples and, for the third and the last, on validation records. After the corrections the rules of the kinds concerned were chosen again on the development records. All came out as before.
- **Measured pairs:** On the 240 synthetic data sets on which the rule was chosen the right law is first for <!--claim hybrid.development.measured.first-->233<!--/claim-->, a count that is optimistic for this reason. Boyle's table of 1662 gives a pressure inversely proportional to the volume as the first law (`src/test_laws.cpp`).
- **C++ engine:** The same law first as Python for <!--claim hybrid.native.trajectory.first_equal-->300/300<!--/claim--> trajectories, <!--claim hybrid.native.field.first_equal-->540/540<!--/claim--> fields, <!--claim hybrid.native.function.first_equal-->60/60<!--/claim--> functions, <!--claim hybrid.native.derivative.first_equal-->60/60<!--/claim--> derivatives, <!--claim hybrid.native.curve.first_equal-->60/60<!--/claim--> curves, all validation records. The lists behind the first law differ in some places where J is nearly equal. Where the data leave constants open, as for x cos(a x) + sin(a x) + sin x with a near 1, both programs name the same law with different constants. The program used about 8 MB of memory with a state file of 0.2 MB. The times on the laptop and the phone, which the plan limits to 0.2 s and 1 s for laws, were not measured; the server was loaded with other work, so its times are not quoted. The test suite passes under the address and undefined-behaviour sanitizers and, compiled to WebAssembly, in Node.js.
- **The network:** Its weights are not on this machine. `decode_hypotheses.py` writes its hypotheses from inputs without answers; the validation inputs are exported, and the steps for a laptop with a graphics card are in `research-ai/HYBRID_GPU_STEP.md`. The slot was tried with the hypotheses of the small CPU model on 24 development records, which shows that the path works and nothing about a benefit.
- **New test records:** 3,140 records with new seeds, no target of which occurs among the 782,128 distinct targets of all earlier corpora and development records: known structures, structures and families that the registered run withheld, and two systems that were in no corpus and no test. Inputs, answers and metadata are separate files outside git; the manifest with their checksums is `benchmarks/hybrid/fresh_records.json`. Two parts of the registered test cannot be repeated: the withheld derivative x cos x + c sin x and the lemniscates have one constant with two decimals, and the earlier corpora hold all its values.
- **Draft of the protocol:** `benchmarks/hybrid/protocol_draft.json`. One primary comparison, the method with against without the network, with the constants of the method; it is met only with p < 0.05 and at least 2 percentage points. Six secondary comparisons with Holm's correction, thirteen shares that the method without the network has to reach, and both ways of scoring constants throughout. The judging program refuses a draft. This was the first draft; it was changed after the review, see below.
- **Reading:** On these validation records the trained lists leave the network little to add. This is an expectation and not a result; the draft makes the comparison that decides it.
- **Open:** the network's hypotheses and the weight of its proposals; registration of the protocol; a port of the normal form of laws to C++, without which the engine cannot take token sequences of the C++ runtime directly; the comparison with PySINDy and Operon on the new records.
- **Review and corrections (same day):** An independent review repeated all validation counts and found the C++ engine and Python in agreement, no leakage and disjoint new records. It also found faults, which were corrected:
  - *No word when no law fits.* A harmonic oscillator with its time in milliseconds came back as p²/2 + 4·10⁻⁸ q without a notice, and p = 2v as a law with a wrong constant. Every law now carries its explained share and, with uncertainties, χ² per degree of freedom. A flag says whether the first law describes the data, and the notice says why not. Limits and counts are in METHODS.md, section 14.9. A wrong law with small deviations and no pattern still passes if the uncertainties are unknown.
    On the 1,020 validation records the flag was set for the first law every time: no false alarm for the 1,007 right laws, and no warning for the 13 wrong ones, which agree with the data.
  - *Constant data* got laws like 1.4·10¹²/(x² + 2.7·10¹¹), because the library left the constant out. It is now a structure of measured pairs. The rule for these pairs was chosen again on the same 240 sets, with the same result and the same count.
  - *One wrong point* changed the law without a warning. The method now looks for a law that is better without its worst point than all laws with all points, and names the point. It does not remove it.
  - *Few points.* With 8 to 10 points and 5 % noise about half of the first laws have another structure than the true one. A notice says that up to 10 points are few. A deviance with n - k in the place of n was tried and dropped.
  - *Many points.* 10,000 pairs took minutes. Structures are now compared on 500 of them, and the last fit takes all.
  - *Protocol.* The first draft asked for 2 percentage points more laws on all 3,140 records. By the validation counts the method alone misses about 26 of the 2,040 known ones, and in the registered run the network alone recovered 7 of 2,200 laws of withheld structures and families, so the outcome was nearly fixed. The primary comparison is now that on the known structures without a least size; the 2 points stay as a secondary comparison that is expected to fail. This lowers the bar for the network before any new record was answered, and it is the owner's decision whether to accept it.
  - *Judgement.* A protocol without checksums was accepted, another name of the output allowed a second judgement, and hypotheses of any network were taken. State, weight, weights of the network and code are now bound, every file of answers says how it was made, and the judgement leaves two marks before it opens a law.
  - *A comparison against the network* used the constants as written, which would have counted against it, because its four digits are meant to be refitted. It now uses the common refit. This was found while correcting, not by the review.
  - *Earlier lists, PySINDy and Operon* were missing. All can answer the new inputs now. The two programs take part in comparisons that decide nothing, since they do not know the training corpora.
  - *Smaller ones:* numbers beyond 10⁶⁰ are refused instead of answered wrongly, both programs want 8 points of a trajectory, laws that agree in the whole range are listed once, the count of laws that are not separated no longer ends with the list, and inputs and answers of the new records lie in separate folders.
- **Note on numbering:** Entries 045 to 050 belong to branches on the application that were not merged when this was written. Number 051 was given twice, on the branch of the application and here. Both are published, so both keep it, and texts name the subject beside the number.

### Entry 052: Systems of differential equations in the application, without a picture
- **Date:** 2027-01-01
- **Question:** Can people type a system of differential equations as they write it, and does the application say correctly how far its solution can be trusted?
- **What was built:** text to system, runs with a comparison, saving, requests for WebAssembly and native code, and the calls for the page. No page shows them. The C++ engine was not changed. Ordinary equations only: fields, many particles, a Hamiltonian as input, own spacetimes and changes during a run are not part of it, so phase 4c of the plan is not finished.
- **Result:** the predictions of the design, from a copy of the explicit method in Python, agreed with the engine in all steps and errors that were compared, for example 281 steps and an error of 1.37e-8 for the oscillator to t = 20, and 4,841 steps and agreement to t = 21.4 for the Lorenz system. The guess of fewer than 2,000 steps of the implicit method for the stiff example was far too high: it takes 74. The numbers stand in [METHODS.md, section 8.4](METHODS.md#84-general-systems).
- **Evidence:** a run is "Measured" only if a second run with a hundredth of the tolerance agrees within 1 % of the range of every state and ends at the same place. Two tests show the limits of this: an impulse that is shorter than the steps is missed by both runs, and the result is called Measured although it is wrong; a condition that only the finer run notices makes it a Preview.
- **Review on the same day**, by an engineer who had not written it: random systems against SciPy (760 runs, 461 of them Measured, 448 of these with a reference that could be computed: no state was off by more than 1.1 % of its range), random requests, damaged files, WebAssembly against native code. Corrected:
  - A condition that lost its value, at a pole or at the border of the domain, no longer held, and the run went on behind it and was called Measured.
  - x' = x "grew without bound near t = 707". e^t is finite there; the numbers end.
  - `y >= 0` ended the run of a rocket at rest on the ground at t = 0.
  - A saved run was shown for any system beside which it stood in a file, also as Measured. A run stopped while it was opened went on.
  - Ends within a few units in the last place of the start gave an internal error or rows with equal times, the last state of a run with a condition was not compared, and project files left out lines of systems that the engine reads.
- **The reader** got primes. The former and the new one were compared on 6,000,000 random inputs without declared primes, 834,014 of them readable: same trees, warnings, errors and printed forms. This comparison was done once and is not in the repository.
- **Checked on:** Windows 11, x86-64, native and as WebAssembly in Node.js. Not on a phone, and no time was measured there. A piece of 200,000 evaluations takes about 16 ms as WebAssembly on this laptop for the Lorenz system.

### Entry 053: Simplified and derived equations in the application
- **Date:** 2027-01-01
- **Question:** Can the search of Abscissa and its derivative serve typed equations, with a statement about the domain, on every system and within a known time?
- **Status:** Works natively and as WebAssembly in Node.js 22 or later on one laptop with Windows 11, x86-64. No page shows it, no phone ran it, and Lean was not available on that laptop: the step of the workflow that gives the certificates to `axioma-check` has not run.
- **Predictions:** the texts, conditions and numbers of steps for 17 equations were written down before, from a port of the search in Python. All agree with the program, and 11 certificates are equal byte by byte. Of 17 texts of derivatives two are printed in another order of their factors, because a later step sorts them: `6*x*(x^2 + 1)^2` and `-sin(x)*sin(y)`.
- **Random test:** 60,000 equations. Original and simplified form, read again from their texts, were enclosed at 724,345 points, and the enclosures met at all of them; half of the points that were tried have whole coordinates. At 22,174 further points the original has no value and the new form has one; a condition of the result was violated at every one. The slopes agreed with difference quotients at 743,210 points.
- **Found by the tests:**
  - Exact arithmetic on doubles makes `1.1x - x` to `0.10000000000000009*x`. Such a result is now searched again with decimal numbers that cannot be added.
  - `t + x - x` becomes `t`, and `y = t` is read as a curve over t. The text is then `y(x) = t`.
  - The comparison of a derivative failed for correct formulas where rounding decides, as for the sine of a number with 20 digits. Such points are recognised by interval arithmetic and left out.
- **Found by a review:** 36,000 other equations were compared with mpmath at 60 digits, and their 7,185 certificates replayed by a second program in Python that follows the Lean sources. Before the corrections such a comparison showed two errors:
  - `x^a + 0 ln(x)` became `x^a` without the condition x > 0, because `x^a` was taken to need it as well. For a = 2 it does not. The random test had no whole coordinates and could not see this; it has them now.
  - Results with e·e could not be typed, because `e^2` is read as a value of the exponential function.
- **Times:** at most 2 s natively and 1 s as WebAssembly for the slowest request found, the derivative of 98 nested `min`, which is then refused as too long. An earlier version of this entry said 0.4 s. All limits count work.
- **Open:** times on phones; the run of the workflow with Lean; odd roots; rules with conditions such as x/x = 1, which need a new format of the certificates.

### Entry 054: Laws from measured pairs in the application, without a page
- **Date:** 2027-01-01
- **Commits:** branch `next-law`, local
- **Question:** Can the application search for laws with the engine of the hybrid method (entry 051) without changing what that engine chooses, and how long does it take?
- **Engine:** Three functions were added to the C interface: signs as bits, texts in full precision, and the deviation of every point. Fit, ranking, rules, JSON and state file are as before. The answers to all 55 calls in `test_laws.cpp`, 17 of them refusals, and those to 13 further cases with 10 and with 1,000 laws are byte for byte the same before and after, with MSVC 14.44 and with GCC 13. The suite passes with MSVC, Clang 23 and GCC, there also under the address and undefined-behaviour sanitizers. `test_hybrid_native.py` passes: Python and C++ choose the same laws on its own new draws.
- **Warnings:** `hybrid_notice.py` was run with the changed engine (Clang 23, Windows). 39 of its 40 situations have the counts of `benchmarks/results/hybrid_notices.json`. In "one wrong point of 25, 2 standard deviations, uncertainties" a point is named in 111 of 120 sets and not in 110. The unchanged engine gives 111 here too, with MSVC and with GCC, so the difference does not come from this change; its cause was not looked for. The stored file was not replaced.
- **Open:** `HANDOFF.md` also asks for `hybrid_native.py` on the validation records after every change of `laws.cpp`. The records are not in the repository folder of this machine, so this comparison **was not run**. It has to be before the protocol is registered.
- **Application:** job 9 of the bridge, natively and as WebAssembly, for 5 to 10,000 pairs with or without uncertainties. Eleven stored cases give the first law of the reference in Python. A law that does not describe the data comes back in a form that no page can take for a result. Tables are read from files and pasted text. Trajectories are left for later.
- **Time of one search** on a laptop (Core i7-14650HX, Windows 11, one thread, 79 to 85 % of the processor used by other programs, best of five). They are no benchmark:

| Pairs | native (MSVC) | WebAssembly (Node.js 25.9) |
|---|---|---|
| 25 | 0.26 to 0.60 s | 0.20 to 0.50 s |
| 100 | 1.5 to 1.8 s | 1.6 to 1.8 s |
| 500 | 6.0 to 7.3 s | 7.4 to 9.6 s |
| 10,000 | 6.3 to 8.9 s | 7.2 to 10.3 s |

  The ranges are over three sets: an exponential decay from 5 to 1 with noise of 0.05, the same with its uncertainties given, and sin(x²) tanh(x), which is in no list. The plan asks for a median of 0.2 s on a laptop and 1 s on a phone for laws. The laptop misses it with 25 pairs by a factor of up to 3, with 500 by a factor of 30 to 37. No phone was measured. The time can be lowered by comparing the structures on fewer points first; that changes the method and needs Python, both comparison runs and an entry of its own.
- **Stop:** the longest time between two questions of the native engine was 65 ms, and 84 ms in a later run with 10,000 pairs and 50 laws.
- **Check by a second engineer:** 109 ordinary sets of pairs and 700 with extreme numbers were searched natively and as WebAssembly. For the ordinary ones every returned law was computed again in Python from its text; deviations, misfit, explained share and χ² agree. Both builds give the same first law or the same refusal for all ordinary sets and for 696 extreme ones; in the other four, several laws without meaning fit almost equally well. Four faults were corrected, without a change of fit, ranking or JSON (829 sets byte for byte the same):
  - *A false constant.* y = 10⁷ + 2 sin x with noise of 0.01 came back as a constant that explains everything, because the engine takes deviations below 2·10⁻⁶ of the largest |y| for rounding. Such data are refused now with what to do, and the explained share comes from the deviations.
  - *A printed law that was another curve.* With six digits 52 of 4,117 laws for ordinary data lay further from the fitted curve than a tenth of their misfit and 10⁻⁵ of the range. The printed law now has as many digits as it needs.
  - *A lost row.* A first row of a table with a missing value was taken for names or units and disappeared without a word.
  - *Old encodings.* The native application read the bytes 128 to 159 as control characters, the browser as signs, among them the dash that some programs write for a minus. Both read signs now, and the dash before a number is a minus.

### Entry 055: Algebra, runs and laws in one application
- **Date:** 2027-01-01
- **Question:** The parts of entries 052 to 054 were made side by side on three branches. Do they work together, and how large and fast is the result?
- **Status:** Merged on the local branch `app-next`. The conflicts were in documents and in one test only. That test had expected refusals from the parts; it now asks one engine, through both interfaces of the page, for every kind of answer. Behind the native one stands the WebAssembly module there; compiled native code is tested in Rust. No view shows the parts, and no gate of the plan is met.
- **Tests on one laptop** (Core i7-14650HX, Windows 11, cargo 1.99): 136 in Rust for bridge and shapes, 21 for the commands of the application, 209 in Node.js, 224 in Chromium 161 without a graphics card. 34 plots, 32 shapes, 11 runs and 11 searches are as stored. The workspace at the root has 163 tests without `cartesian-cli` on Windows, and 190 with it in Ubuntu 24.04 under WSL with Rust 1.100.1 and GCC 13. All 18 C++ suites pass with MSVC; the options that `cl` does not know were translated outside the repository.
- **Size:** the WebAssembly module has 1,486,384 bytes, compressed 539 kB, and no imports. Before the three parts it had 651 kB. The technical review of the design expected about 1.1 MB, which was too low.
- **Times** on the same laptop while other programs used between a fifth and nearly all of the processor; lowest and highest of five, for searches with 100 pairs and more of three. They are no benchmark:

| Work | native (MSVC) | WebAssembly (Node.js 25.9) |
|---|---|---|
| Lorenz system to t = 40 with its comparison | not measured | 13 to 25 ms |
| Stiff van der Pol oscillator to t = 100, implicit / explicit | not measured | 5 to 9 ms / 105 to 231 ms |
| Laws from Boyle's 25 pairs | 0.6 to 0.9 s | 0.6 to 0.9 s |
| Laws from 100 / 500 / 10,000 pairs of a decay with noise | 1.5 to 1.7 / 6.5 to 7.1 / 7.3 to 8.4 s | 2.3 to 2.5 / 7.3 to 8.9 / 7.9 to 8.5 s |
| Simplify (x + 1)² - x² - 2x - 1 | 35 to 60 ms | 26 to 48 ms |
| Simplify a product of 200 factors x | 0.23 to 0.34 s | 0.21 to 0.29 s |
| Derivative of 98 nested `min`, refused at the end | 1.5 to 2.2 s | 0.5 to 0.7 s |

- **Not run:** the workflow, any phone, macOS, iOS, Lean, the Python tests, and `hybrid_native.py` on the validation records.

### Entry 056: One page for plots, surfaces, runs, laws and algebra
- **Date:** 2027-01-02
- **Question:** Can the page be rebuilt with far fewer words without a limit of a result being lost, and do the words of the engines hold when somebody searches for a false one?
- **Status:** Local branch `app-next`, not published. Simulate, Data, Simplify and Derivative have views, and four pictures of one project keep their views. No gate of the plan is met, and nobody has used the page on a device.
- **Decisions.**
  - The line below the picture has one sign, one word and the limits of the word. A limit may be shortened, never dropped. The line is the same for all four pictures, and all sentences come from one file that knows nothing but results (`app/src/claims.ts`).
  - Three words of evidence, no fourth. The steps of a simplification have a number and the sentence "replayed by this application, not by Lean"; its certificate is a file.
  - The condition of a shorter form, such as x ≠ 0, stands behind the result and is repeated in the message when the result is taken over, because the new equation is drawn there too.
  - Every picture has its own view. A scale that suits data would bend the circles of the plane.
  - A law is never shown without the sign of its limits. Without uncertainties even noise comes back as a law.
  - A former picture is dotted, a part that both runs do not confirm is dashed, and nothing else is either.
  - There is one logo; the choice of a light one is gone.
- **False words found by a search for them** (random systems, equations, surfaces and laws against SciPy and mpmath; done once, the programs are not in the repository):
  - The run for the comparison had the same steps as the first one if the longest step was short, or if a condition ended the run early. In 1,100 random systems the former code gave 6 differences far below the error, the present one none; with a condition it was 2 of 750, now none.
  - A derivative whose values are all too small for the computer, and a surface whose height exists on a line only, were called Measured. They are a Preview now.
  - In about 13,000 simplified and 13,000 derived random equations, 40,000 points in empty tiles, 5,207 zeros of surfaces and 240 searches for laws no wrong word was left.
- **Size on one laptop** (Windows 11, Core i7-14650HX): WebAssembly module 1,504,846 bytes, compressed 546 kB, no imports; the technical review of the design expected 1.1 MB. Script 600 kB, compressed 217 kB. The page reads 2.6 MB at the start, 0.4 MB of it the font for formulas.
- **Times** on the same laptop in Chromium 161 without a graphics card, page from a local server, nothing cached, median of nine and range. They are no benchmark and say nothing about a phone:

| | 1440 x 900 | 390 x 844, three pixels per unit | the same, processor slowed down four times |
|---|---|---|---|
| start to the empty plane | 105 ms (102 to 137) | 103 ms (90 to 106) | 351 ms (334 to 373) |
| last letter of `y = sin(x)` to its curve | 65 ms (60 to 70) | 37 ms (32 to 42) | 163 ms (140 to 177) |
| start to the curve of the last project | 139 ms (131 to 147) | 84 ms (78 to 102) | 346 ms (327 to 370) |

- **Tests:** 148 in Rust for bridge and shapes, 278 in Node.js, 390 in Chromium. 34 plots, 32 shapes, 11 runs and 11 searches are as stored, natively and as WebAssembly.
- **Not run:** the workflow, any phone, Firefox, WebKit, a screen reader, the native window with the new page, Lean, and `hybrid_native.py` on the validation records.

### Entry 057: A line between right rows can be a wrong curve
- **Date:** 2027-01-02
- **Question:** Which words of the page are false although every number behind them is right?
- **Status:** Local branch `app-next`, not published. Three reviews by people who had not built the page; each finding was repeated before it was corrected.
- **Rows.** A run is kept at 2 to 20,000 times and drawn by straight lines. Two runs that resolve an oscillation agree in every row, whatever lies between the rows: x'' = −(2π 99.9)² x with 2,000 rows in 20 s was drawn with two periods in place of 1,998, as Measured with a difference of 0.005. The comparison of both runs cannot see this, because it compares rows.
  - Now the finer run is compared with the drawn line: at the end of each of its steps and in the middle between two rows, as the distance from the line in the space of the time and all columns, each in units of its range. The distance in a picture of two of them is not larger. Above 1 %, which are about 16 rows per period of a sine, the run is a Preview.
  - Without a comparison the run itself looks how far each column goes beyond the values of its two rows. This misses a line that only cuts a corner.
  - **The same reviewers looked again** and found what the distance does not see. An oscillation that is at its two ends in rows that follow each other goes along the line several times: 50 Hz with 2,000 rows in 100 s was Measured. A column that goes back between two rows by some length is now away from the line by half of it. The end of a step that is longer than half a row was not looked at, so with 10,000 rows 150 Hz over 300 s was still Measured; now every step counts, and of 2,181 such motions with 1,000 to 20,000 rows none is. And 1/(x − 11) had the value −5.6 × 10¹⁴ in one row, beside which every other distance is small; the lowest and highest value of a quantity are looked at again a thousandth of a row beside them. That is done only if the row has the largest value seen anywhere: a sine of 70 Hz that is 0 in every row was called unbounded. Of the 353 runs of that review, 36 lost the word Measured: 35 of these kinds, and one with a spike of a quantity that is much shorter than a row.
  - All examples are at least as Measured as before; the largest distance of a Measured one is 0.016 %. The van der Pol equation with μ = 1000 over several periods is a Preview now, since the spikes of its speed are shorter than a row. Two runs with 20,000 rows took half and two thirds more time for it; the examples take 6 to 27 ms as before.
- **Constants.** With uncertainties, 3 tanh x came back as 11,313 e^(−0.446 |x|) sin(0.000317 x) with six digits each. The data know the product of two constants. A law is now marked if the standard error of a constant, from the slopes at the fit, is above a quarter of it and would be a tenth of that with the others fixed. In the 320 searches of the review 20 laws are marked, among them the 5 first laws of this kind for tanh and none of the right form. The fit, the ranking and the list are as before; that such a fit does not end in the smallest deviation is a limit of the method ([LIMITATIONS.md](LIMITATIONS.md)).
- **The form.** In 26 of 100 laws without a warning the form was not the one that made the data. Every law therefore says that others can fit, and a line without another limit says it too.
- **Refusals.** A formula such as x/0 had a derivative "where 0 ≠ 0". The first correction judged by the conditions and refused (−1)^t as well, which has values at whole t; the test with random equations found it. Now the interval of the whole formula decides.
- **Tests** at the end of these corrections: 175 in Rust (bridge, shapes, native commands), 291 in Node.js, 403 in Chromium. 34 plots, 32 shapes, 11 runs and 11 searches are as stored, natively and as WebAssembly. The module has 1,528,643 bytes.
- **Not run:** as in entry 056.

---

## 2. Lean theorems in v0.7.0

Record of 25 December 2026. Since then the theorems have been generalized from integers to commutative rings or fields of characteristic zero, `DualInt` was replaced by `Dual`, and the modules `CertFormat`, `IntervalEval`, `Killing`, `RatHom` and `Rounding` were added. `scripts/verify_lean.sh` prints the present counts. The theorems use `propext`, `Classical.choice` and `Quot.sound`; the word "constructive" is withdrawn (W4).

| Module | Theorem / Lemma | Mathematical Property Verified |
| :--- | :--- | :--- |
| `Axioma.RewriteRules` | `checkRootRule_sound` | All 28 `RuleId` algebraic rewrites preserve exact denotation `lhs.eval env = rhs.eval env` |
| `Axioma.CertChecker` | `checkStepAtPath_sound` | Arbitrary subterm-path lifting of forward/backward rule applications preserves denotation |
| `Axioma.CertChecker` | `verifyChain_sound` | End-to-end translation validation of multi-step `Abscissa` E-Graph rewrite certificates |
| `Axioma.Interval` | `IInterval.{add,sub,neg,mul,sq,abs,min,max}_sound`, `subbox_mem`, `subbox_excludes_zero`, `zero_excluded_sound` | 13 theorems on four-corner, squaring and min/max interval inclusion over the integers and quadtree subdivision monotonicity (`sub ⊆ parent → zero_excluded`) |
| `Axioma.Calculus` | `DualInt.{add_comm, mul_comm, mul_assoc, sq_eq_mul_self}` | Exact commutative ring laws for `ℤ[ε]/(ε²)` dual numbers |
| `Axioma.Calculus` | `dualEval_val_eq_eval`, `dualEval_der_eq_diff_eval`, `diff_add_eval`, `diff_mul_eval`, `diffN_preserves_isPoly`, `dualEval_der_diffN_eq` | Machine-checked equivalence between forward-mode dual-number AD and symbolic differentiation, algebraic linearity, and iterated `k`-th order `diffN` equivalence across all `AExpr.IsPoly` |
| `Axioma.YeeFDTD` | `yeeStep_n_preserves_shadowH`, `yeeStep_det_one`, `yeeShadowH_courant_decomposition`, `yeeShadowH_nonneg_of_courant`, `syncYeeStep_n_preserves_shadowH` | Exact staggered Yee & Velocity-Verlet shadow Hamiltonian conservation, symplectic area preservation (`det = 1`), and discrete Courant stability positivity (`h²·k ≤ 4 → H_shadow ≥ 0`) |
| `Axioma.Relativity` | `rot4{XY,ZW,XW}_preserves_euclideanNormSq`, `rot4XY_ZW_comm`, `rot4_three_plane_preserves_euclideanNormSq`, `lorentzBoost2D_preserves_minkowski`, `lorentzBoost4X_preserves_minkowski{NormSq,Dot}`, `compose_palindromic_reversible` | 13 theorems proving 4D $SO(4)$ planar/3-plane norm preservation, 2D/4D hyperbolic Lorentz boost interval & inner-product invariance, and palindromic symmetric integrator time-reversibility |
| `Axioma.Symplectic` | `det2_mul`, `unit_det_preserves_omega`, `driftMat_det_one`, `kickMat_det_one`, `composeStages_det_one`, `yoshida4Mat_det_one`, `yoshida_n_steps_preserves_omega` | 16 theorems proving $2\times 2$ Jacobian determinant multiplicativity and exact canonical 2-form preservation for arbitrary drift–kick splitting & $n$-step Yoshida-4 integrators |
| `Axioma.Physics` | `momentum_times_velocity_is_energy`, `force_times_length_is_energy`, `energy_times_time_is_action` | Compile-time SI base dimension identities (`Dim`, `Qty`) |
| `Axioma.Physics` | `invariant_preserved_n_steps`, `invariant_preserved_comp`, `invariant_preserved_comp_n_steps` | Inductive conservation over arbitrary trajectory lengths and composed canonical maps |
| `Axioma.Physics` | `involution_conjugates_repeat`, `involution_conjugates_repeat_sandwich`, `time_reversal_exact_return`, `invariant_preserved_time_reversed` | Time-reversal symmetry (`R ∘ step^n ∘ R = step_inv^n`) and exact forward–reverse return |
| `Axioma.Physics` | `kickMap_preserves_symplecticForm`, `driftMap_preserves_symplecticForm`, `leapfrogStep_preserves_symplecticForm`, `leapfrogStep_n_preserves_symplecticForm`, `leapfrogStep_exact_time_reversal` | Discrete 2D Liouville theorem (`ω(u, v) = q₁p₂ − p₁q₂`) and exact Leapfrog time-reversibility |
| `Axioma.Physics` | `quadForm2D_invariant_*`, `Vec4.parity_timeReversal_comm`, `minkowskiNormSq_invariant_*`, `minkowskiDot_invariant_*`, `euclideanNormSq4D_invariant_*` | Exact invariance of 2D quadratic forms and 4D Euclidean & Minkowski `(-,+,+,+)` norms/inner products under reflections and `P`, `T`, `PT` (`ℤ₂ × ℤ₂`) |

---

## 3. Results published with v0.7.0

Record of 25 December 2026, not the present state. Present values are in the ledger (`python3 scripts/check_claims.py --list`).

### 3.1 Rust `Abscissa` + `Ordinate` + Lean 4 `Axioma`
- **Ablation 1 — Proof-Carrying E-Graph Interval Tightening:** 12/12 accepted by `axioma-check` (12 chosen expressions; mean replay **10.92 ms**); variable occurrences **57 → 30 (-47.37%)**; 8 implicit 2D curves quadtree evals **11,216 → 8,268 (-26.28%)**, boundary cells **2,834 → 2,080 (-26.61%)** (up to **-50.54%** on cubic).
- **Affine arithmetic & `Implicit-1K` (`wave12_affine_ns2d_bench.json`, `wave13_community_benchmarks.json`):** width **-56.11%** on six expressions; 1,000 curves, stated that none was missed (withdrawn, W1); undecided cells **`-43.00%`** on the correlated family only, more evaluations overall (W2).
- **Fidget Pruning, Direct Manipulation & 10-Shard Exporter (`wave15_formal_gr_sharding_bench.json`):** Fidget leaf raster **7.62×**; LM residuals `10^-23–10^-26` in `10.16–33.91 µs`; Rust 10-shard `export-dataset`, stated a rate, a projection to 10M records and Python parity (withdrawn, W7).

### 3.2 C++23 Physics, Fluids, Electromagnetism, GR, Chaos, 3D/4D Geometry & Multi-Threaded `implicate-rt`
- **Symplectic integrators & sweep of 24 solver settings (stated as a PDEBench test, withdrawn, W9):** Yoshida-4 order **3.99999**; Heat2D peak **`1,024.28 M/s`** (`rel L2 ≤ 6.34e-5`); Klein–Gordon shadow `≤ 2.22e-14`; Maxwell Yee shadow `≤ 1.02e-14`; NS2D Taylor–Green order **`1.9970`**, `Re ∈ [5, 200]`, `max |∇·u| ≤ 1.28e-15`; SSFM norm drift `4.45e-12` over 1,000 steps (W8); 4D slices `χ = 2`, rotation error `≤ 8.88e-16` for one rotation (W10).
- **Schwarzschild Precession & Shapiro Delay, Kerr GR, Chaos & 3D Meshing (`wave15_formal_gr_sharding_bench.json`):** Multi-orbit precession `a=250M`, **`1.92%`** from the 1PN formula (W11; spread `2.57e-12 rad`, norm drift `8.22e-14`); Shapiro time-delay `17.81M / 14.49M / 11.52M` (`b=25,50,100M`, null norm `1.13e-14–4.99e-13`); Kerr 3PN Lense–Thirring `0.14%`; Hénon–Heiles exponents, stated a ratio (withdrawn, W12); Marching Tetrahedra `0.087–0.088%` area error.
- **Multi-threaded INT8 C++23 `implicate-rt` (`wave15_mt_int8_workstation_bench.json`), without the image encoder. Stated memory and speed factors and tokens per second (withdrawn, W14 and W15):**
  - `cartesia_v2_l4.ctsn` (35.28M, 265t): computed INT8 weight size `34.47 MB`, 1T→4T greedy `408.16 → 226.35 ms`, `B=3` `668.79 → 497.97 ms`.
  - `cartesia_physics_45m_l4.ctsn` (46.29M, 229t): computed INT8 weight size `45.08 MB`, 1T→4T greedy `552.21 → 280.16 ms`, `B=3` `828.02 → 555.14 ms`; the same logits with 1 and 4 threads.

### 3.3 `Implicate`, AI Feynman-30, certificate replay and archive
- **4-Stage L4 Scaling (`v0 → v1 → v2 → physics-45m`) & AI Feynman-30:** `v2` (35.28M/300k) `val_loss=0.2597`, `tok_acc=91.32%`, `symbolic_diff` EM `68.75%`; `physics-45m` (46.29M/200k 60%-PDE) `val_loss=0.3892` (gap `0.023`), token overlap **`86.93%`** over 66 records, stated as held-out discovery (withdrawn, W17 and W18), close fits after refinement `43.75% → 78.12%` (mostly training records; stated a factor, withdrawn, W21); AI Feynman-30 `30/30` and SR-Bench `24/24`, constants refined from the known structure, no model (W20).
- **Certificate replay, rewrite chains & Linux archive:** 24 statements with hand-written candidate proofs, stated as a neural prover benchmark with pass rates (withdrawn, W22); `lean_proof_factory.py` `100/100` chains, stated a rate (withdrawn, W23); a notebook for a prover with 64.82M parameters (never trained, withdrawn, W22); `2.30 MB` Linux archive, stated standalone (withdrawn, W25).

---

## 4. Registry of the Drive vault

Recorded on 25 December 2026 from the uploads of the development. On 27 December the folders, checkpoints and `.ctsn` files were found under these identifiers; checksums were not compared, and the content of the corpora was not listed. Sizes given as MB in this section are MiB. Words such as "verified samples" are those of the original record. [DRIVE_VAULT.md](DRIVE_VAULT.md) says what the present code expects.

- **Vault Root:** `MyDrive/Cartesian/` (`1ZOnzgUAOw-AEErVlasBLVEhR6a5zNPS-`)
- **Notebooks (`1bP4v6vEyaiTJV_MpHWazED-rxAP5zcHp`):**
  - `00_cartesian_colab_bootstrap.ipynb` (Phase 0 bootstrap)
  - `01_train_implicate_nano.ipynb` (`1h7hYNTvfFtbe3TMBi-uHSgrwHOrhwini`, Phase 5 Nano trainer)
  - `02_train_implicate_physics_pde.ipynb` (`1pSUi7-g9qWF5Nqb13flqmwJR7Nfy350-`, Phase 6 Physics PDE trainer + `.ctsn` export)
  - `03_l4_full_training_and_eval.ipynb` (`1CXlX0rzQb65S-qw-wsc9jY3j_X_GTYBl`, NVIDIA L4 `bf16` 20k training, evaluation & native `.ctsn` test)
  - `04_l4_v1_scale_200k.ipynb` (`1LkSIJehNwfpSk_pjwLkr845Ty3zycvFg`, Regularized 200k-sample NVIDIA L4 `bf16` scaling pipeline)
  - `05_l4_v2_disambiguated_300k.ipynb` (`1tmrpXxj6FKZPDUN43thMw401FxC8G-wN`, Task-disambiguated `<TASK:SYMBOLIC_DIFF>` 300k L4 pipeline + Neural+LM & KV-cache bench)
  - `06_l4_implicate_physics_45m.ipynb` (`1S9urZi9VUvpVNYZ9_ToztlMUBFhbODzs`, 46.29M-parameter Physics & Multi-Task L4 pipeline)
  - `07_l4_implicate_v2_prover_65m.ipynb` (`1W2ehrBRTSr8Y57bB2BLxT1pUQvvLAesc`, withdrawn, W22; delete or ignore)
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
  - `workstation_v0.7.0/` (`1I6Dfri70zrJym1XelQeIk303_CR4S7aw`) $\to$ `cartesian-workstation-v0.7.0-linux-x86_64.tar.gz` (`1lwgo1lsOp1ax7tUAzAABIy6fPdi_H2ny`, 2.30 MB, 18 files, SHA-256 `05564c29...`)
  - `paper_v0.5.0/` (`1tAwdbfI7LHzlGOyMYyUQyI2YsT5umZ4J`) $\to$ `cartesian_paper.pdf` (`1WPSI2nsS4XaYMtwjPErVRPI6ww0i72J4`) & `cartesian_arxiv_v050.tar.gz` (`11pNxUMOxj9I4iSfhxJ4bYFojJ3cntbAe`)
  - `paper_v0.6.0/` (`12k_ufr-W6_T6sl0kBM3jyPBb6p_4_ZMa`) $\to$ `cartesian_paper.pdf` (`1GizGif5baMd-yyyWLzy8GmlGKPfMMqWZ`) & `cartesian_arxiv_v060.tar.gz` (`1MhKreKCn0QvklMtQuFwDHUG38NhBcxC8`)
  - `paper_v0.7.0/` (`1ky06QN_8K-Flt39T_dJ-xkrIJycztr8x`) $\to$ `cartesian_paper.pdf` (`1WgdFusEoZ1ms_SDtEfHssST03NvjVYMf`, 20 pages, 926.4 KB) & `cartesian_arxiv_v070.tar.gz` (`18yXD43P42Fx_mRgfqUpQNWBufmsEUxuQ`, 288.8 KB)
- **Benchmarks (`1OR3DrbpUbUUqomzv3BNVBkEjXCCoF2kS`):**
  - `cartesian_sr_bench.json` (`1Mc9LZf1p2yf9ThfvxKamP3tAE3ZYNbZz` — 24 curated problems across 3 tracks, not held out).
  - `rescored/`, added on 27 December 2026: reports and rows of notebook 09 for `v0`, `v1`, `v2` and `physics-45m` (entry 038).

---

## 5. Publication

The table of target venues of v0.7.0 is withdrawn, because it rested on statements in the changelog table. A paper can at present be built on these results, each within the scope stated in its entry:

| Subject | What the evidence supports | What is missing |
|---|---|---|
| Checked simplification | An e-graph search whose rewrite chains a small Lean checker verifies in exact arithmetic (entry 020) | comparison with existing tools; rules beyond ring identities |
| Plotting | Subdivision with outward rounding, tested against exactly verified zeros (entry 019) | comparison with existing plotters; a proof for the library functions |
| Numerical engines | Tape-driven integrators and geodesics with exact references (entries 021, 022) | comparison with established integrators |
| Neural identification of laws | A mostly negative result with its analysis: leakage, unidentifiable labels, a decoding fault, and closed lists without a network that equal the networks (entries 024 to 030 and 038), also, in an exploratory comparison after the registered run with 46 million parameters, if the list knows the training frequencies (entry 040; five of seven gates met, G4 and G7 on new structures not). PySINDy and Operon were run on the same records afterwards (exploratory): behind the network on known structures, far ahead of it on new ones | PySR and a public benchmark; a registered comparison with external programs on new records; a second seed; a registered comparison with the stronger list |
| Guided proof search | A preregistered experiment with a mixed result: a small lead per step over simple search policies, no lead over a linear model, none at equal time, and no benefit shown from seeing the goal (entry 036) | a new registered experiment on problems from another source; larger networks; comparison with existing inductive provers |
