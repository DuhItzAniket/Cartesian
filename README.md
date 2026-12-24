<p align="center">
  <img src="docs/assets/cartesian_banner.jpg" alt="Project Cartesian — 6-Axis Proof-Carrying Mathematics, Symplectic Physics & From-Scratch Neuro-Symbolic Workstation" width="100%" />
</p>

<h1 align="center">Project Cartesian</h1>

<p align="center">
  <strong>A Proof-Carrying, Differentiable, 6-Axis Computational Kernel for Pure Mathematics, Symplectic Physics, Certified Geometry &amp; 100% From-Scratch Neuro-Symbolic Discovery</strong>
</p>

<p align="center">
  <a href="https://github.com/DuhItzAniket/Cartesian/actions/workflows/ci.yml"><img src="https://github.com/DuhItzAniket/Cartesian/actions/workflows/ci.yml/badge.svg" alt="CI Status" /></a>
  <img src="https://img.shields.io/badge/Rust-2024%20Edition-orange?logo=rust" alt="Rust 2024" />
  <img src="https://img.shields.io/badge/C%2B%2B-23%20Bare--Metal-00599C?logo=cplusplus" alt="C++23" />
  <img src="https://img.shields.io/badge/Lean%204.37.1-0%20sorry%20(29%2F29)-4B32C3" alt="Lean 4.37.1 Zero Sorry" />
  <img src="https://img.shields.io/badge/Implicate%20AI-0%20Pretrained%20Weights-B60205" alt="100% From-Scratch AI" />
  <a href="paper/cartesian_paper.tex"><img src="https://img.shields.io/badge/Paper-LaTeX%20Manuscript-1D76DB" alt="Paper Draft" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-0E8A16" alt="MIT License" /></a>
</p>

<p align="center">
  <a href="#architecture">Architecture</a> ·
  <a href="#the-6-axis-orthogonal-engine-mesh">Engines</a> ·
  <a href="#verified-empirical-results">Empirical Results</a> ·
  <a href="#formal-proofs-axioma-lean-4">Formal Proofs</a> ·
  <a href="#interactive-research-studio">Studio</a> ·
  <a href="#from-scratch-neuro-symbolic-ai-implicate">From-Scratch AI</a> ·
  <a href="#research-paper--documentation">Paper</a> ·
  <a href="#quickstart">Quickstart</a>
</p>

---

**Project Cartesian** unifies four domains that traditionally live in incompatible silos: **symbolic computer algebra**, **certified interactive geometry**, **structure-preserving bare-metal physics**, and **machine-checked formal verification**—closed into a **100% from-scratch neuro-symbolic discovery loop** (`pretrained_weights: null`).

Unlike point-sampled graphing calculators (which silently miss zero-sign-change curves like $(x^2+y^2-9)^2 = 0$), monolithic untrusted CAS tools, non-symplectic ODE solvers, or web-scraped LLM wrappers, Cartesian links **Rust**, **C++23**, and **Lean 4.37.1** through two audited contracts:
1. A **zero-copy 16-byte `#[repr(C)]` SSA Register Tape C-ABI** compiling symbolic Euler–Lagrange equations, Hamiltonians, and implicit varieties in Rust for direct execution inside C++23 symplectic, PDE, quantum, and 3D meshing kernels.
2. A **zero-`sorry` Lean 4 reflection kernel (`Axioma`)** independently verifying E-graph algebraic rewrite certificates, 4-corner interval inclusion soundness, Forward-AD $\equiv$ Symbolic Differentiation equivalence, discrete Liouville symplectic 2-form conservation, and 4D $P/T/PT$ Minkowski symmetry invariance.

---

## Architecture

```mermaid
flowchart LR
    A["Axis 1: Abscissa (Rust)\nParser, E-Graph CAS, Euler-Lagrange\nDiffGeom, SSA Tape, Dual AD"]
    B["Axis 2: Ordinate (Rust)\nCertified Interval Quadtree\nFidget Pruning & LM Grab-and-Bend"]
    C["Axis 3: Applicate (C++23)\nZero-Copy Tape VM, Yoshida-4\n2D Klein-Gordon, SSFM, 3D Mesh"]
    D["Axis 4: Spissitude (C++23)\n4D SO(4) & Lorentz SO(3,1)\nSchwarzschild GR & Lyapunov Chaos"]
    E["Axis 5: Axioma (Lean 4.37.1)\nZero-Sorry Proof Kernel\nCert Replay, Interval, AD==Symb"]
    F["Axis 6: Implicate (PyTorch -> C++23)\nFrom-Scratch CartesiaNet\nO(1) Grammar Mask & .ctsn RT"]

    A -->|"16-byte #[repr(C)] Zero-Copy SSA Tape"| C
    A -->|"Interval-Tight Tape + Trace"| B
    A -->|"Rewrite Certificates (axioma-check)"| E
    C -->|"Metric & Symplectic Invariants"| D
    E -.->|"Formal Conservation & AD Proofs"| C
    E -.->|"P/T/PT Minkowski Invariance"| D
    F -->|"100% Valid Prefix ASTs (.ctsn)"| A
    A -->|"44.6k Verified Exprs/s"| F
    C -->|"Verified PDE/ODE Rollouts"| F
```

---

## The 6-Axis Orthogonal Engine Mesh

| Axis | Engine | Language | Primary Modules | Core Responsibilities |
| :---: | :--- | :---: | :--- | :--- |
| **Axis 1 ($x$)** | **`Abscissa`** | **Rust** | [`engines/abscissa/`](engines/abscissa/src/lib.rs) (`egraph.rs`, `tape.rs`, `diff_geom.rs`, `dataset_gen.rs`, `ffi_abi.rs`) | Pratt parser, symbolic diff & Euler–Lagrange, proof-carrying interval-tightening E-graph CAS, symbolic 3D differential geometry & self-verified integration, 16-byte SSA tape compiler, interval & forward dual-number AD |
| **Axis 2 ($y$)** | **`Ordinate`** | **Rust** | [`engines/ordinate/`](engines/ordinate/src/lib.rs) & [`studio/`](studio/index.html) | Certified 2D interval quadtree plotting (never misses zero-sign-change curves), Fidget trace-pruned spatial tape specialization, bidirectional damped Levenberg–Marquardt "Grab-and-Bend" curve manipulation |
| **Axis 3 ($z$)** | **`Applicate`** | **C++23** | [`engines/applicate/`](engines/applicate/include/cartesian/abi.hpp) (`tape_vm.hpp`, `symplectic.hpp`, `pde_wave2d.hpp`, `pde_quantum.hpp`, `mesh_export.hpp`) | Zero-copy scalar/dual SSA Tape VM, Störmer–Verlet & Yoshida-4 symplectic integrators, 2D Wave/Klein–Gordon Leapfrog PDE with shadow Hamiltonian, unitary Quantum SSFM, watertight 3D Marching Tetrahedra `.obj`/`.stl` mesher |
| **Axis 4 ($w, t$)** | **`Spissitude`** | **C++23** | [`engines/spissitude/`](engines/spissitude/include/cartesian/spissitude.hpp) (`gr_geodesic.hpp`, `chaos.hpp`) | 6-plane $SO(4)$ rotors, $SO(3,1)$ Minkowski boosts, RK4 equatorial Schwarzschild GR timelike/null geodesics (perihelion precession, photon sphere, lensing), Hénon–Heiles Yoshida-4 + Benettin Lyapunov MLE chaos |
| **Axis 5 (Formal)** | **`Axioma`** | **Lean 4.37.1** | [`engines/axioma/Axioma/`](engines/axioma/Axioma.lean) (`RewriteRules.lean`, `CertChecker.lean`, `Interval.lean`, `Calculus.lean`, `Physics.lean`) | Zero-dependency, **zero-`sorry`** proof kernel: 22-rule rewrite soundness & `axioma-check` replay, 4-corner interval multiplication & zero-exclusion, Forward-AD $\equiv$ Symbolic Diff, SI dimensions, discrete Liouville 2-form & $P/T/PT$ Minkowski invariance |
| **Axis 6 (Latent)** | **`Implicate`** | **PyTorch $\to$ C++23** | [`research-ai/`](research-ai/cartesian_ai/model_spec.py) & [`engines/implicate-rt/`](engines/implicate-rt/include/cartesian/implicate_rt.hpp) | 100% from-scratch tri-modal `CartesiaNet` (`pretrained_weights: null`), 292-token scientific prefix tokenizer with $O(1)$ arity grammar masking, synthetic math/PDE factories, `.ctsn` v1 binary exporter & zero-Python C++23 inference runtime |

---

## Verified Empirical Results

Every number below is reproducibly measured by our benchmark harness and stored verbatim in [`benchmarks/results/`](benchmarks/results/) and [`paper/cartesian_paper.tex`](paper/cartesian_paper.tex):

| Subsystem / Benchmark | Key Measured Metric | Artifact Source |
| :--- | :--- | :--- |
| **Proof-Carrying E-Graph Tightening** (`Abscissa` + `Axioma` + `Ordinate`) | **12/12 (100.0%)** Lean 4 verified (`8.49 ms` mean replay); variable occurrences **57 → 30 (-47.37%)**; 2D quadtree evals **-26.28%** (up to **-50.54%** on cubic) | [`rust_and_lean_benchmarks.json`](benchmarks/results/rust_and_lean_benchmarks.json) |
| **Fidget CSG Spatial Tape Pruning** (`32` circles, depth 6) | Avg leaf tape **132 → 15.78 (-88.04%)**; boundary leaves **-90.41%**; **8.05×** leaf-raster & **7.24×** end-to-end speedup | [`rust_and_lean_benchmarks.json`](benchmarks/results/rust_and_lean_benchmarks.json) |
| **Bidirectional Grab-and-Bend LM** (`Ordinate`, 4 families) | Residuals **$10^{-23}$–$10^{-26}$** in **10.09–34.67 µs** (>475× faster than 60 FPS budget); locked constraints preserved identically | [`rust_and_lean_benchmarks.json`](benchmarks/results/rust_and_lean_benchmarks.json) |
| **Zero-Copy SSA Tape & Rust Dataset Gen** | C++23 **7.55 M evals/s** (**1.16×** vs Rust, **0.0** parity err); Rust verified dataset gen **44,633.4 exprs/s** | [`rust_and_lean_benchmarks.json`](benchmarks/results/rust_and_lean_benchmarks.json) |
| **Symplectic Yoshida-4 vs RK4 / Euler** (Pendulum, $10^5$ steps) | Empirical order **3.99999** (Verlet **2.00002**); **40×** lower drift than RK4 at $\Delta t=0.04$; **$1.93 \times 10^{-11}$** max drift at $\Delta t=0.005$ | [`cpp_physics_benchmarks.json`](benchmarks/results/cpp_physics_benchmarks.json) |
| **2D Klein–Gordon PDE & Quantum SSFM** (`Applicate`) | **311.32 M cell-updates/s**, shadow Hamiltonian drift **$1.62 \times 10^{-14}$**; Quantum SSFM norm drift **$4.45 \times 10^{-12}$** | [`cpp_physics_benchmarks.json`](benchmarks/results/cpp_physics_benchmarks.json) |
| **Schwarzschild GR & Hénon–Heiles Chaos** (`Spissitude`) | Photon sphere ($r=3M$) **0.0** radius drift (`1.33e-15` null norm); light bending **0.17%** vs 2PN; Hénon–Heiles MLE **3,033×** chaos separation (`3.27e-5` vs `0.0993`) | [`cpp_physics_benchmarks.json`](benchmarks/results/cpp_physics_benchmarks.json) |
| **3D Implicit Marching Tetrahedra** (`mesh_export.hpp`) | Watertight 2-manifolds: Sphere ($\chi=2$, area err **0.088%**, $\min \mathbf{n}\cdot\hat{\mathbf{v}}=1.000000$); Torus ($\chi=0$, area err **0.087%**) | [`test_applicate.cpp`](engines/applicate/src/test_applicate.cpp) |
| **$O(1)$ Grammar Masking & Native `.ctsn` RT** (`Implicate`) | Validity **0.05% → 100.00%** across $T \in \{0.5..2.0\}$ (`7.12 µs/step`); **2.59×** token compression; C++23 `implicate-rt` **20/20 (100%)** valid at **2.30 ms/tok** | [`implicate_ablation.json`](benchmarks/results/implicate_ablation.json) |
| **`Cartesian-SR-Bench` Closed-Loop Suite** (24 problems, ±25% perturb) | **24/24 (100.0%)** grammar validity & exact constant recovery; mean $R^2$: **-2.3835 → 1.0000**, max RMSE **$1.69 \times 10^{-12}$** in **5.38 LM iters** (`11.09 ms`) | [`closed_loop_eval.json`](benchmarks/results/closed_loop_eval.json) |

### Publication Vector Figures (Generated Deterministically from JSONs)

| Figure 1: Symplectic Convergence | Figure 2: E-Graph & Fidget Pruning |
| :---: | :---: |
| [<img src="paper/figures/fig1_symplectic_convergence.svg" alt="Symplectic Convergence" width="100%" />](paper/figures/fig1_symplectic_convergence.svg) | [<img src="paper/figures/fig2_egraph_fidget_ablation.svg" alt="E-Graph and Fidget Ablation" width="100%" />](paper/figures/fig2_egraph_fidget_ablation.svg) |
| **Figure 3: GR Invariants & Lyapunov Chaos** | **Figure 4: $O(1)$ Grammar Masking & Tokenization** |
| [<img src="paper/figures/fig3_gr_and_chaos.svg" alt="GR and Chaos" width="100%" />](paper/figures/fig3_gr_and_chaos.svg) | [<img src="paper/figures/fig4_implicate_grammar_ablation.svg" alt="Implicate Grammar Ablation" width="100%" />](paper/figures/fig4_implicate_grammar_ablation.svg) |

---

## Formal Proofs (`Axioma`, Lean 4)

All proofs in [`engines/axioma/Axioma/`](engines/axioma/Axioma.lean) compile under `leanprover/lean4:v4.37.1` (**29/29 Lake build jobs**) with **zero external dependencies** and **zero `sorry`s** (strictly gated in CI):

- **`RewriteRules.lean` & `CertChecker.lean`**: `checkRootRule_sound`, `checkStepAtPath_sound`, `verifyChain_sound` — translation validation of Rust `Abscissa` E-graph rewrite certificates by reflection.
- **`Interval.lean`**: `IInterval.add_sound`, `sub_sound`, `neg_sound`, `mul_sound` (4-corner min/max), and `zero_excluded_sound` (Fundamental Certified Plotting Theorem).
- **`Calculus.lean`**: `dualEval_val_eq_eval`, `dualEval_der_eq_diff_eval`, `diff_preserves_isPoly`, `dualEval_eq_eval_and_diff` — constructive kernel proof that forward-mode dual-number AD equals symbolic differentiation across all polynomial/ring expressions.
- **`Physics.lean`**: Compile-time SI base dimension identities (`Dim`, `Qty`), `invariant_preserved_n_steps`, discrete Liouville symplectic 2-form preservation (`leapfrogStep_n_preserves_symplecticForm`), exact $n$-step time-reversal return (`leapfrogStep_exact_time_reversal`), and 4D Euclidean & Minkowski `(-,+,+,+)` invariance under spatial parity $P$, time reversal $T$, and $PT$ ($\mathbb{Z}_2 \times \mathbb{Z}_2$).

---

## Interactive Research Studio

Open [`studio/index.html`](studio/index.html) directly in any modern browser (zero build step, zero external dependencies) to explore four live interactive laboratories:
1. **Certified 2D Interval Quadtree Plotter**: Renders zero-sign-change curves (`(x^2 + y^2 - 9)^2 = 0`, `sin(x*y) = 0`, `x^2 + y^2 = 0`) with toggleable interval-proof tile overlays and hover interval bounds.
2. **Bidirectional Grab-and-Bend**: Drag curve handles directly and watch exact Jacobian Levenberg–Marquardt back-solve symbolic parameters and live `Implicate` prefix tokens in real time.
3. **Symplectic vs. Explicit Euler Pendulum**: Live phase-space trajectory and Hamiltonian energy-drift comparison.
4. **GR Black Hole & Chaos Lab**: Interactive RK4 Schwarzschild null-geodesic raytracer (event horizon $r_s=2M$, photon sphere $1.5\,r_s$, critical impact parameter $b_{\text{crit}} = 3\sqrt{3}M$) paired with a Yoshida-4 Hénon–Heiles Regular/Mixed/Chaotic Poincaré section and Benettin MLE explorer.

---

## From-Scratch Neuro-Symbolic AI (`Implicate`)

`Implicate` enforces a **zero-pretrained-weights** scientific invariant (`pretrained_weights: null`):
- **Storage & Compute Split** ([`docs/DRIVE_VAULT.md`](docs/DRIVE_VAULT.md)): Source code, formal proofs, configs, and lightweight benchmarks live on GitHub; sharded synthetic datasets, atomic 15-minute resumable Colab checkpoints, and exported `.ctsn`/`.safetensors` weights live in Google Drive (`/Cartesian/`).
- **Turnkey Colab Notebooks**:
  - [`00_cartesian_colab_bootstrap.ipynb`](research-ai/notebooks/00_cartesian_colab_bootstrap.ipynb) — Drive vault bootstrap
  - [`01_train_implicate_nano.ipynb`](research-ai/notebooks/01_train_implicate_nano.ipynb) ([Open in Colab](https://colab.research.google.com/drive/1h7hYNTvfFtbe3TMBi-uHSgrwHOrhwini)) — From-scratch `CartesiaNet-v0` Nano trainer
  - [`02_train_implicate_physics_pde.ipynb`](research-ai/notebooks/02_train_implicate_physics_pde.ipynb) ([Open in Colab](https://colab.research.google.com/drive/1pSUi7-g9qWF5Nqb13flqmwJR7Nfy350-)) — Physics PDE discovery + native `.ctsn` export

---

## Quickstart

### Full Polyglot Build & Verification (Rust + C++23 + Lean 4 + Python)

```bash
./scripts/verify_all.sh
```

### Run Individual Subsystems & Benchmarks

```bash
# 1. C++23 Physics, GR, Chaos, 3D Meshing & Native Implicate-RT (3 CTest suites + benchmark JSON)
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j$(nproc)
ctest --test-dir build --output-on-failure
./build/engines/applicate/bench_physics

# 2. Lean 4.37.1 Formal Kernel (29/29 jobs, strictly 0 sorry)
(cd engines/axioma && lake build)

# 3. Rust Engines (18 tests, 6-Axis CLI Demo & E-Graph/Fidget/LM Benchmark Suite)
cargo test --workspace
cargo run -p cartesian-cli
cargo run --release -p cartesian-cli --bin cartesian_bench

# 4. Python From-Scratch AI, Closed-Loop SR-Bench & Publication Vector Figures
python3 research-ai/cartesian_ai/tokenizer.py
python3 research-ai/cartesian_ai/data_factory.py --smoke-test
python3 research-ai/cartesian_ai/pde_data.py --smoke-test
python3 research-ai/cartesian_ai/export_native.py --self-test
python3 research-ai/cartesian_ai/eval_closed_loop.py
python3 benchmarks/generate_figures.py
```

---

## Repository Map

```text
Cartesian/
├── engines/
│   ├── abscissa/         # Axis 1 (Rust): AST, E-Graph CAS, DiffGeom, SSA Tape, Dataset Gen
│   ├── ordinate/         # Axis 2 (Rust): Certified 2D Interval Quadtree & LM Direct Manipulation
│   ├── applicate/        # Axis 3 (C++23): Tape VM, Yoshida-4, 2D KG PDE, Quantum SSFM, 3D Mesh
│   ├── spissitude/       # Axis 4 (C++23): 4D SO(4)/Lorentz, Schwarzschild GR, Hénon–Heiles Chaos
│   ├── axioma/           # Axis 5 (Lean 4.37.1): Zero-Sorry Proof Kernel & axioma-check
│   ├── implicate-rt/     # Axis 6 Native (C++23): Zero-Python .ctsn v1 CartesiaNet Runtime
│   └── cartesian-cli/    # Polyglot 6-Axis Verification Driver & cartesian_bench
├── research-ai/          # Axis 6 Training: 292-tok Tokenizer, Factories, Trainer, Colab Notebooks
├── studio/               # Zero-Dependency 4-Lab Interactive Web Research Studio
├── benchmarks/           # Cartesian-SR-Bench, SVG Figure Generator & Empirical Result JSONs
├── paper/                # Conference/Journal LaTeX Manuscript, BibTeX, Figures & Artifact Checklist
├── docs/                 # Architecture Contracts, ADRs (001–005), Research Log & Drive Vault Spec
├── ROADMAP.md            # 5-Stage, 9-Phase Master Research & Engineering Roadmap
└── scripts/verify_all.sh # Single-Command Full-Stack Polyglot Verification Script
```

---

## Research Paper & Documentation

- **Master Manuscript:** [`paper/cartesian_paper.tex`](paper/cartesian_paper.tex) & [`paper/references.bib`](paper/references.bib)
- **ACM/NeurIPS Artifact Evaluation Checklist:** [`paper/ARTIFACT_CHECKLIST.md`](paper/ARTIFACT_CHECKLIST.md)
- **Master Multi-Stage Roadmap:** [`ROADMAP.md`](ROADMAP.md) & [`docs/roadmap_manifest.json`](docs/roadmap_manifest.json)
- **Chronological Scientific Research Log:** [`docs/RESEARCH_LOG.md`](docs/RESEARCH_LOG.md)
- **Architecture & FFI Contracts:** [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) & Architecture Decision Records ([`ADR-001`](docs/ADRS/ADR-001-polyglot-zero-copy-abi.md), [`ADR-002`](docs/ADRS/ADR-002-proof-carrying-egraph-cas.md), [`ADR-003`](docs/ADRS/ADR-003-certified-interval-and-autodiff-ui.md), [`ADR-004`](docs/ADRS/ADR-004-symplectic-physics-and-gr-kernels.md), [`ADR-005`](docs/ADRS/ADR-005-from-scratch-implicate-cartesianet.md))
- **Community & Governance:** [`CONTRIBUTING.md`](CONTRIBUTING.md) · [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) · [`SECURITY.md`](SECURITY.md) · [`CHANGELOG.md`](CHANGELOG.md) · [`CITATION.cff`](CITATION.cff)

---

## Citation

If you build upon Project Cartesian's proof-carrying E-graph CAS, zero-copy SSA ABI, Lean 4 formal physics/AD proofs, or from-scratch `Implicate` stack, please cite:

```bibtex
@software{kumar2026cartesian,
  author  = {Aniket Kumar and {The Project Cartesian Contributors}},
  title   = {Project Cartesian: A Proof-Carrying, Differentiable, Multi-Axis Computational Kernel and From-Scratch Neuro-Symbolic Framework for Certified Mathematics and Symplectic Physics},
  year    = {2026},
  version = {0.1.0-alpha},
  url     = {https://github.com/DuhItzAniket/Cartesian}
}
```

---

## License

Project Cartesian is released under the [MIT License](LICENSE) — Copyright © 2026 Aniket Kumar.
