<p align="center">
  <img src="docs/assets/cartesian_banner.jpg" alt="Project Cartesian: symbolic computation, symplectic physics, formal verification" width="100%" />
</p>

<h1 align="center">Project Cartesian</h1>

<p align="center">
  <a href="https://github.com/DuhItzAniket/Cartesian/actions/workflows/ci.yml"><img alt="CI status" src="https://github.com/DuhItzAniket/Cartesian/actions/workflows/ci.yml/badge.svg?branch=main" /></a>
  <a href="LICENSE"><img alt="Licence: MIT" src="docs/assets/badges/licence.svg" /></a>
  <a href="ROADMAP.md"><img alt="Status: research prototype" src="docs/assets/badges/status.svg" /></a>
  <br />
  <a href="engines/abscissa"><img alt="Rust, edition 2024" src="docs/assets/badges/rust.svg" /></a>
  <a href="engines/applicate"><img alt="C++23" src="docs/assets/badges/cpp.svg" /></a>
  <a href="engines/axioma"><img alt="Lean 4.37.1" src="docs/assets/badges/lean.svg" /></a>
  <a href="research-ai"><img alt="Python 3.10 or later" src="docs/assets/badges/python.svg" /></a>
</p>

Project Cartesian is a research platform for mathematics and mathematical physics. One symbolic expression can be simplified with steps that Lean checks, plotted with interval bounds, simulated in physics solvers, and used as a target for neural symbolic regression. The Rust, C++ and Lean parts use no third-party libraries.

The project is a research prototype. It reports failures and baselines beside successes, and a script compares the measured numbers in this file with a [ledger](benchmarks/claims.json). The banner is an illustration, not program output.

**Contents:** [Architecture](#architecture) · [Results](#results) · [Limits](#limits) · [Quick start](#quick-start) · [Verify and reproduce](#verify-and-reproduce) · [Documentation](#documentation) · [Roadmap](#roadmap) · [Citation](#citation)

## Architecture

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/architecture-dark.svg" />
  <img src="docs/assets/architecture-light.svg" alt="Architecture. In the centre Abscissa, in Rust, reads a formula. It sends tapes to Ordinate (plots), Applicate (mechanics and fields) and Spissitude (relativity and higher dimensions), certificates to Axioma in Lean, and training data to Implicate, which finds formulas from data. The prover sends proofs to Axioma." width="100%" />
</picture>

Each engine is drawn with an example of its own subject: tiles of a curve, the energy levels of a pendulum, light near a black hole, a checked simplification, and points that lead to a formula. The pictures are illustrations computed by [a small script](docs/assets/source/architecture.py), not output of the engines.

A *tape* is the instruction list into which an expression is compiled; Rust and C++ share it in memory without copying. A *certificate* is the list of rewrite steps of a simplification, which Lean replays. Part of the training data comes from Python generators. Data flow in detail, file formats, the C interface and what has to be trusted are described in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

| Component | Task | How it is checked |
|---|---|---|
| [Abscissa](engines/abscissa) | parsing, derivatives, simplification, interval, affine and complex arithmetic | Lean replays simplifications; enclosures are tested against multiple-precision arithmetic |
| [Ordinate](engines/ordinate) | plots of implicit curves by subdivision; curve parameters fitted to dragged points | zeros located in exact arithmetic must not be lost |
| [Applicate](engines/applicate) | integrators for mechanics; heat, wave, Maxwell, flow and Schrödinger equations; [systems and field equations of your own](docs/SIMULATION.md); surface meshes | convergence orders against known solutions |
| [Spissitude](engines/spissitude) | shapes in four and more dimensions, special relativity, orbits around black holes, Lyapunov exponents | closed forms and exact integrals |
| [Axioma](engines/axioma) | proofs about rewrite rules, intervals, integrators and symmetries; checker `axioma-check` | the Lean kernel; an audit of axioms and sources |
| [Implicate](research-ai) and its [runtime](engines/implicate-rt) | formulas predicted from points and an image, trained on synthetic data | held-out sets, baselines without a network, comparison of C++ with PyTorch |
| [Prover](research-ai/cartesian_ai/prover) | proofs by induction, guided by a small network | every counted proof is accepted by Lean |
| [Studio](studio) | browser page with six interactive laboratories | unit tests and a browser test |

## Results

Each question links to the method, the command and the caveats.

| Question | Result |
|---|---|
| [Does Lean accept only valid certificates?](docs/RESULTS.md#rewrite-certificates) | In this test, yes. It accepted <!--claim fuzz.valid_accepted-->10,000/10,000<!--/claim--> valid and <!--claim fuzz.mutants_accepted-->0/10,000<!--/claim--> altered certificates. They concern exact arithmetic, not floating point. |
| [Does the plotter lose zeros?](docs/RESULTS.md#zeros-lost-by-the-plotter) | <!--claim curves.zeros_missed.interval-->0/41,320<!--/claim--> verified zeros lost on 1,000 curves. |
| [Does simplification save plotting work?](docs/RESULTS.md#simplification-and-interval-width) | <!--claim egraph.quadtree_evals.reduction-->26<!--/claim--> % fewer evaluations on 8 hand-picked curves, but no change on 4 of them. |
| [Does affine arithmetic save plotting work?](docs/RESULTS.md#affine-arithmetic) | **No.** <!--claim affine.curves.cell_reduction-->19<!--/claim--> % fewer undecided cells, but about a third more evaluations. |
| [Do long simulations keep their energy?](docs/RESULTS.md#energy-error-in-long-runs) | Relative error at most <!--claim energy_gate.kepler_e06-->4.2 × 10⁻¹¹<!--/claim--> over a million steps for three systems; the double pendulum needs a method of order 6. |
| [How accurate are orbits around a black hole?](docs/RESULTS.md#periapsis-precession) | Precession within <!--claim precession.r200_300.error-->7 × 10⁻¹²<!--/claim--> (relative) of the exact integral, Schwarzschild metric. |
| [Does the network recover known kinds of laws?](docs/RESULTS.md#registered-run-on-identifiable-data) | Yes, <!--claim v3.gate.g6.count-->2,297 of 2,440<!--/claim-->, but a list with training frequencies does as well without a network (<!--claim v3.known.list_prior.physics.recovered-->2,300<!--/claim-->, compared afterwards). The list registered before training recovers <!--claim v3.gate.g6.versus-->2,166<!--/claim-->. |
| [Does it find new kinds of laws?](docs/RESULTS.md#registered-run-on-identifiable-data) | **No.** <!--claim v3.new_structure.model_selected.physics.recovered-->3 of 800<!--/claim-->; regression without a network recovers <!--claim v3.gate.g7.versus-->626<!--/claim-->. |
| [How does it compare with other programs?](docs/RESULTS.md#comparison-with-pysindy-and-operon) | Exploratory: PySINDy recovers <!--claim external.primary.pysindy-->2,207<!--/claim--> of the 2,440 known and <!--claim external.new_structure.pysindy.physics.recovered-->691<!--/claim--> of the 800 new laws. |
| [Does a network help to find induction proofs?](docs/RESULTS.md#inductive-prover) | In part. It proves <!--claim prover.c_defs.256.neural-->62.1 %<!--/claim--> of 240 theorems about unseen functions, the best simple policy <!--claim prover.c_defs.256.freq_size-->59.2 %<!--/claim-->, a linear model <!--claim prover.c_defs.256.linear-->63.3 %<!--/claim-->. |

Recovery means the right structure, with constants right after a least-squares fit. All data for the models are synthetic. The registered run was one training with seven criteria fixed in advance: five were met, two were not (G4 and G7, both about new structures). [docs/RESULTS.md](docs/RESULTS.md) has the remaining results, among them those of the [four released models](docs/RESULTS.md#released-models).

## Limits

- **The neural models do not discover new laws.** They recognize structures of their training data. For known structures no advantage was found over a list that knows how often each structure occurs in training.
- **They do not give exact constants.** Before the constants are fitted again, the registered model is exact for <!--claim v3.known.model_selected.physics.exact-->2 of 2,440<!--/claim--> laws.
- **The network in the prover is no better than a linear model**, and its small lead over simple policies disappears at equal time.
- **The Lean proofs do not cover the Rust and C++ programs.** They concern exact arithmetic.
- **Nothing is drawn on a GPU.** Shader source is generated and validated, but was never executed.
- **8-bit inference** misses its accuracy gate.
- **The Studio laboratories compute in JavaScript** and call the native programs only for single expressions, certificates and sketches.
- **No public benchmark** such as SRBench, PDEBench or miniF2F was run, and PySR could not be installed.

[docs/LIMITATIONS.md](docs/LIMITATIONS.md) has the full account, with the [unmet goals](docs/LIMITATIONS.md#unmet-goals) and the [statements withdrawn](docs/LIMITATIONS.md#withdrawn-statements) from earlier releases, among them former prover scores and claims of discovery.

## Quick start

Requirements: Linux (tested on x86-64), Git 2.29 or later (the repository uses SHA-256 object names), Rust stable, CMake 3.22 or later with a C++23 compiler (tested with GCC 13 and Clang 18), [elan](https://github.com/leanprover/elan) for Lean, and Python 3.10 or later. Node.js is needed for the Studio tests, NumPy for `scripts/reproduce_paper.sh`, and PyTorch only for the neural models.

```bash
git clone https://github.com/DuhItzAniket/Cartesian.git
cd Cartesian
(cd engines/axioma && lake build)              # Lean library and certificate checker
cargo build --release --workspace --locked     # Rust engines and command line, with the C++ code they call
target/release/cartesian-cli                   # one example through all engines
```

The last command simplifies an expression, has Lean check the result, derives an equation of motion, integrates it in C++, plots a curve and fits its parameters. It ends with `Verification complete`.

```bash
# Value, derivative and enclosure of an expression in x, as JSON
target/release/cartesian-cli eval --expr "x^2*sin(x)" --x 1 --interval 0 2

# C++ engines as separate programs
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j "$(nproc)"
build/engines/spissitude/bench_wave15_gr /tmp/relativity.json

# Studio at http://127.0.0.1:8765
python3 studio/server.py --port 8765

# Fit the constants of 24 known expressions (Python standard library only)
python3 research-ai/cartesian_ai/eval_closed_loop.py --out /tmp/refinement.json
```

Training and evaluating a model is described in [research-ai/README.md](research-ai/README.md).

## Verify and reproduce

```bash
scripts/verify_all.sh                          # build everything, run the test suites
scripts/verify_lean.sh                         # Lean: sources, build, kernel replay, axioms, checker
scripts/reproduce_paper.sh --out /tmp/results  # run the benchmarks, compare with benchmarks/results
python3 scripts/check_claims.py                # compare the numbers in the text with the ledger
```

`scripts/reproduce_paper.sh --with-models` also trains and scores the small CPU model and needs PyTorch. Measured numbers in this file carry an invisible marker with the name of an entry in [benchmarks/claims.json](benchmarks/claims.json), which has the statement, source file, command and caveat. Three groups of results are published but not regenerated by this script: those of the large models, which need weights that are not in this repository, and for the training a GPU; the four trainings of the small model that are compared with a [closed list of known structures](docs/RESULTS.md#network-against-a-closed-list); and the registered [prover experiment](docs/RESULTS.md#inductive-prover), whose test is run once. [docs/REPRODUCIBILITY.md](docs/REPRODUCIBILITY.md) gives details, durations and tolerances.

## Documentation

| Document | Content |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | components, interfaces, file formats, what has to be trusted |
| [docs/METHODS.md](docs/METHODS.md) | definitions, algorithms, assumptions |
| [docs/SIMULATION.md](docs/SIMULATION.md) | plan and interface for simulations defined by the user |
| [docs/RESULTS.md](docs/RESULTS.md) | every result with command, table and caveat |
| [docs/LIMITATIONS.md](docs/LIMITATIONS.md) | limits, unmet goals, withdrawn statements |
| [docs/REPRODUCIBILITY.md](docs/REPRODUCIBILITY.md) | how to rebuild, test and repeat everything |
| [docs/RESEARCH_LOG.md](docs/RESEARCH_LOG.md) | chronological record |
| [docs/ADRS/](docs/ADRS) | nine architecture decision records |
| [docs/APPLICATION_PLAN.md](docs/APPLICATION_PLAN.md) | plan for the application; the application and its instructions are in [app/README.md](app/README.md) |
| [docs/PROJECT_FORMAT.md](docs/PROJECT_FORMAT.md) | project files (versions 1 to 3) and palettes (version 1) of the application |
| [research-ai/README.md](research-ai/README.md) | data, training and evaluation of Implicate |
| [research-ai/MODEL_CARDS.md](research-ai/MODEL_CARDS.md), [research-ai/DATASHEETS.md](research-ai/DATASHEETS.md) | models and training data |
| [paper/](paper) | manuscript, bibliography, figures |
| [ROADMAP.md](ROADMAP.md), [CHANGELOG.md](CHANGELOG.md), [CONTRIBUTING.md](CONTRIBUTING.md) | plan, history, how to contribute |

## Roadmap

State by phase. [ROADMAP.md](ROADMAP.md) gives every deliverable and gate with its evidence.

| Phase | Subject | State | Main items that are missing |
|---|---|---|---|
| 0 | build system, shared tape format | delivered | none |
| 1 | Abscissa and Axioma | partly delivered | rules for trigonometric, logarithmic and exponential functions; proved bounds for library functions; certificate corpus |
| 2 | Ordinate and Studio | partly delivered | GPU renderer; Studio plots computed by the Rust engine |
| 3 | Applicate | partly delivered | trajectory data set; three-dimensional equations other than heat |
| 4 | Spissitude | partly delivered | geodesic data set; proofs for general metrics |
| 5 | Implicate for functions and curves | partly delivered | corpus of 10 million records; symbolic integration; part of the recovery goals |
| 6 | Implicate for physical laws | partly delivered, no goal of the plan met; the registered run on corrected data met 5 of 7 gates of its own, not G4 and G7 (new structures) | exact recovery at 1 % noise; checks of physical dimensions; coupled systems; laws of new structure |
| 7 | inductive prover, C++ runtime | partly delivered; 3 of 8 prover gates failed | larger prover networks; 8-bit accuracy |
| 8 | benchmarks, paper, Linux bundle | partly delivered | public benchmarks; other operating systems |

Next, in this order:

1. Paper: check references and claims, and prepare the submission.
2. A further training only under a new registration, with new test records, at least two trainings, and the strongest list as the opponent.
3. PySR and a public symbolic-regression benchmark.
4. A registered prover experiment on external problems.

## Citation

There is no peer-reviewed publication yet. Please cite the software; [CITATION.cff](CITATION.cff) has the current data.

```bibtex
@software{kumar2026cartesian,
  author  = {Kumar, Aniket},
  title   = {Project Cartesian},
  year    = {2026},
  version = {0.7.0-alpha},
  url     = {https://github.com/DuhItzAniket/Cartesian}
}
```

## License

[MIT](LICENSE). The authors of the methods used here are cited in [docs/METHODS.md](docs/METHODS.md#20-references) and in [paper/references.bib](paper/references.bib).
