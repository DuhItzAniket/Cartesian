# Project Cartesian — Agent Handoff Document (`v0.7.0-alpha`)

> **Date:** 2026-12-26 UTC
> **Repository:** `https://github.com/DuhItzAniket/Cartesian` (local path: `/home/antigravity/DuhItzAniket/Cartesian`)
> **Git Object Format:** **SHA-256** (`extensions.objectformat=sha256`). Do **not** replace native `git init --object-format=sha256` in `.github/workflows/ci.yml` with `actions/checkout@v4`.
> **Baseline:** `v0.7.0-alpha` (41 consecutive squash-merged PRs `#19`–`#59`, 4/4 green GitHub Actions CI, **0 Lean `sorry`s**, **0 open PRs**).

---

## 1. Current Project State

Project Cartesian is a 6-axis polyglot research workstation for symbolic mathematics, symplectic/PDE/relativistic physics simulation, formal verification, and grammar-constrained neuro-symbolic discovery written in **Rust**, **C++23**, **Lean 4.37.1**, and **Python/PyTorch** (training) exported to native C++23 `.ctsn` inference.

### Verified Core Verification Gates (All Passing on `main`)
- **Lean 4 (`engines/axioma/`, Lean `v4.37.1` at `~/.elan/bin`):** **38/38 Lake jobs**, **0 `sorry` / `admit` / `axiom`** across 10 source files (`RewriteRules.lean` [28 verified E-graph rules], `CertChecker.lean`, `Interval.lean` [13 theorems incl. quadtree `subbox_excludes_zero`, `sq_sound`, `abs_sound`, `min_sound`, `max_sound`], `Calculus.lean`, `Physics.lean`, `YeeFDTD.lean`, `Relativity.lean` [13 theorems], `Symplectic.lean` [16 theorems incl. `yoshida_n_steps_preserves_omega`]).
- **Rust (`engines/{abscissa,ordinate,cartesian-cli}`, zero external crates):** **31/31 tests pass**, 0 warnings. Includes Pratt parser, proof-carrying E-graph, SSA tape + scalar/interval/dual/branch-free interval WGSL, True Affine Arithmetic (`affine.rs`), Differential Geometry + verified integration, Holomorphic Complex analysis & domain coloring, Implicit-1K certified plotter (`0/1,000` missed), and 19.6k samples/s sharded disambiguated dataset exporter (`cartesian-cli export-dataset --shards K --out-dir <dir>` with 100% 292-vocab Python parity).
- **C++23 (`engines/{applicate,spissitude,implicate-rt}`):** **3/3 CTest suites pass**, 0 `-Wall -Wextra -Wpedantic` warnings. Includes zero-copy SSA Tape VM, Yoshida-4 symplectic integrator (`order 3.99999`), 2D Heat/Klein–Gordon/Maxwell Yee-FDTD/Gray–Scott RD/Incompressible Navier–Stokes Taylor–Green (`p = 1.9970`, `div <= 1.05e-15`), Unitary Quantum SSFM, 3D Marching Tetrahedra, 4D $SO(4)$ Ana–Kata polytope slicer ($\chi = 2$), Schwarzschild/Kerr geodesics + multi-orbit perihelion precession + Shapiro delay, Hénon–Heiles chaos, and zero-Python `implicate-rt` with per-row INT8 KV-Cache + `std::thread` parallelism (`106.03 tok/s` on 35.28M `cartesia_v2_l4.ctsn` [`43.6x`], `82.10 tok/s` on 46.29M `cartesia_physics_45m_l4.ctsn` [`40.1x`], `3.93x` RAM compression, bit-exact `|Δlogit| = 0` vs 1T) + native `B=3` grammar-constrained beam search.
- **Python & Studio (`research-ai/`, `studio/`):** Exact `vocab_size = 292` `CartesianMathTokenizer` with `<TASK:SYMBOLIC_DIFF>` disambiguation on slot ID 9; `Cartesian-SR-Bench` (`24/24`), `AI Feynman-30` (`30/30` clean & `30/30` 1%-noisy), `MiniF2F-Cartesian` live Lean 4 prover harness (`pass@1 = 41.67% -> pass@8 = 91.67%`, `0/6` FP), `lean_proof_factory.py` (`112.1` verified proofs/s via `axioma-check`), and Unified 6-Lab + Sketch Pad Workstation (`studio/server.py`, `4/4` live REST endpoints HTTP 200).
- **Publication & Packaging:**
  - Single-command reproduction: `./scripts/reproduce_paper.sh` (`exit 0`, zero dirty tracked files).
  - Camera-ready PDF & arXiv builder: `./paper/build_pdf.sh --out-dir /tmp/out` compiles `paper/cartesian_paper.tex` + `paper/references.bib` + 8 Okabe-Ito vector SVGs (`paper/figures/fig1..fig8.svg`) into `cartesian_paper.pdf` + `cartesian_arxiv_v070.tar.gz` (`0` undefined refs/citations).
  - Standalone Linux release packager: `./scripts/package_workstation.sh --out-dir /tmp/dist` builds verified `2.30 MB` `cartesian-workstation-v0.7.0-linux-x86_64.tar.gz`.

---

## 2. GitHub Tracker Status

- **Closed Milestones (6/7):** `M0`, `M1`, `M2`, `M3`, `M4`, `M5`, `M7` (all engineering, benchmark, paper, and packaging issues delivered and closed).
- **Closed Issues (17/18):** `#1`–`#14`, `#16`, `#17`, `#18`.
- **Sole Remaining Open Issue (1/18):**
  - **`#15` (`M6: Phase 6–7`)** — `[Phase 7] Implicate-v2 Prover (~65M CartesiaNet-v2): Lean 4 Execution-Guided Proof Search`.
  - The config (`research-ai/configs/implicate_v2_prover_65m.yaml`, exact `64,815,360` params) and turnkey Colab L4 notebook (`research-ai/notebooks/07_l4_implicate_v2_prover_65m.ipynb`) are already committed on `main` and uploaded to Google Drive (`1W2ehrBRTSr8Y57bB2BLxT1pUQvvLAesc`).

---

## 3. Google Drive Vault Map (`/Cartesian/`)

Root Folder: `1ZOnzgUAOw-AEErVlasBLVEhR6a5zNPS-`

| Asset | Drive Path | File / Folder ID |
| :--- | :--- | :--- |
| **Notebooks Folder** | `/Cartesian/notebooks/` | `1bP4v6vEyaiTJV_MpHWazED-rxAP5zcHp` |
| **Next Ready Colab Notebook (Phase 7 64.82M Prover)** | `07_l4_implicate_v2_prover_65m.ipynb` | `1W2ehrBRTSr8Y57bB2BLxT1pUQvvLAesc` |
| **Completed L4 Notebook 06 (46.29M Physics)** | `06_l4_implicate_physics_45m.ipynb` | `1S9urZi9VUvpVNYZ9_ToztlMUBFhbODzs` |
| **Completed L4 Notebook 05 (35.28M v2 300k)** | `05_l4_v2_disambiguated_300k.ipynb` | `1tmrpXxj6FKZPDUN43thMw401FxC8G-wN` |
| **Trained `.ctsn` v2 (35.28M, 135.0 MB)** | `/Cartesian/releases/implicate_v2_l4/cartesia_v2_l4.ctsn` | `1DNL6XLnP85NjURsuCkIOOw0lcWdsilih` |
| **Trained `.ctsn` Physics (46.29M, 177.2 MB)** | `/Cartesian/releases/implicate_physics_45m/cartesia_physics_45m_l4.ctsn` | `1ntUd68suZtq0chzxE_WKgDzGDxuUXnLd` |
| **Standalone Workstation Bundle (`2.30 MB`)** | `/Cartesian/releases/workstation_v0.7.0/cartesian-workstation-v0.7.0-linux-x86_64.tar.gz` | `1lwgo1lsOp1ax7tUAzAABIy6fPdi_H2ny` |
| **Compiled Camera-Ready Paper (`v0.7.0`)** | `/Cartesian/releases/paper_v0.7.0/` | See `docs/RESEARCH_LOG.md` Entry 017 |

---

## 4. Recommended Next Steps for Claude

1. **Phase 7 GPU Run (`#15`, when user runs Colab):**
   - Ask the user to run `https://colab.research.google.com/drive/1W2ehrBRTSr8Y57bB2BLxT1pUQvvLAesc` (`07_l4_implicate_v2_prover_65m.ipynb`, `Runtime -> L4 GPU -> Run all`).
   - Once complete, pull `/Cartesian/runs/l4_implicate_v2_prover_65m/` and `/Cartesian/releases/implicate_v2_prover_65m/cartesia_v2_prover_65m_l4.ctsn`, run native C++23 `--bench-mt --threads 4`, evaluate against `MiniF2F-Cartesian` (`lean_prover_bench.py`), integrate into `paper/cartesian_paper.tex` + `benchmarks/generate_figures.py`, rebuild PDF via `./paper/build_pdf.sh`, merge PR, and close `#15` + Milestone `M6`.
2. **Optional Paper / Publication Submission Polish (No GPU Needed):**
   - Visually render pages of `cartesian_paper.pdf` via `pdftoppm -png -r 150` and inspect typography/table spacing for a specific target venue template (e.g., NeurIPS, POPL, SIGGRAPH, or JMLR).
   - Wire `studio/server.py` `/api/infer-sketch` to optionally invoke the native compiled `test_implicate_rt` binary when a `.ctsn` weight file path is passed via `--ctsn <path>`.
   - Cut an annotated GitHub Release (`v1.0.0-rc1`) attaching `cartesian-workstation-v0.7.0-linux-x86_64.tar.gz`, `cartesian_paper.pdf`, and `cartesian_arxiv_v070.tar.gz`.

---

## 5. Critical Engineering Guardrails & Style Rules

- **Zero AI Slop:** Keep all repository prose, README, comments, and paper strictly academic and concise (LLVM / Lean 4 / Z3 tone). No emojis, no promotional buzzwords ("flagship", "groundbreaking", "turnkey", "blazing fast"), no exclamation marks in prose, and do not repeat "from-scratch AI" as a slogan.
- **No Fabricated Numbers:** Every metric in `README.md`, `paper/cartesian_paper.tex`, and SVG figures must match `benchmarks/results/*.json` verbatim.
- **Zero `sorry`s in Lean 4:** `rg '\bsorry\b' engines/axioma/Axioma/` must remain 0.
- **Zero External Rust Crates:** Keep `engines/{abscissa,ordinate,cartesian-cli}` strictly dependency-free so offline builds stay clean.
- **Do Not Commit Large Binaries or LaTeX Build Junk:** Keep `.pt`, `.ctsn`, `.tar.gz`, `.pdf`, `.aux`, `.bbl` out of git (store in Google Drive `/Cartesian/releases/`).
- **PR Discipline:** Keep every PR atomic, verify locally with `./scripts/reproduce_paper.sh` and `./paper/build_pdf.sh`, and wait for 4/4 green GitHub Actions CI before squash-merging into `main`.
