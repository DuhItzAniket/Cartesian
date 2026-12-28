<p align="center">
  <img src="docs/assets/cartesian_banner.jpg" alt="Project Cartesian: symbolic computation, symplectic physics, formal verification" width="100%" />
</p>

# Project Cartesian

[![CI](https://github.com/DuhItzAniket/Cartesian/actions/workflows/ci.yml/badge.svg)](https://github.com/DuhItzAniket/Cartesian/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/License-MIT-2E7D32)](LICENSE)

Project Cartesian is a research platform in which one symbolic expression can be simplified with machine-checked steps, plotted with interval bounds, simulated in physics solvers and used as a target for neural symbolic regression. It consists of Rust, C++23, Lean 4 and Python programs; the Rust, C++ and Lean parts use no third-party libraries.

The project is a research prototype. The banner above is an illustration, not program output.

**Contents:** [Components](#components) · [Main results](#main-results) · [What does not work or was not achieved](#what-does-not-work-or-was-not-achieved) · [Quick start](#quick-start) · [Verify and reproduce](#verify-and-reproduce) · [Documentation](#documentation) · [Status](#status-by-phase) · [Citation](#citation)

## Components

| Component | Language | What it does | How it is checked |
|---|---|---|---|
| [Abscissa](engines/abscissa) | Rust | parses, differentiates and simplifies expressions; compiles them to instruction tapes; interval, affine and complex arithmetic; exports training data | simplifications are replayed by Lean; enclosures are tested against multiple-precision arithmetic |
| [Ordinate](engines/ordinate) | Rust | plots implicit curves by subdivision; fits curve parameters to dragged points | zeros located in exact arithmetic must not be lost |
| [Applicate](engines/applicate) | C++23 | evaluates tapes; integrators for mechanics; solvers for heat, wave, Maxwell, flow and Schrödinger equations; surface meshes | convergence orders against known solutions |
| [Spissitude](engines/spissitude) | C++23 | four-dimensional geometry, special relativity, geodesics around black holes, Lyapunov exponents | closed forms and exact integrals |
| [Axioma](engines/axioma) | Lean 4 | proofs about rewrite rules, intervals, integrators and symmetries; the certificate checker `axioma-check` | the Lean kernel; an audit of axioms and sources |
| [Implicate](research-ai) | Python (PyTorch) | neural symbolic regression from points and an image, trained on synthetic data | held-out sets, and baselines without a network |
| Prover (in `research-ai/cartesian_ai/prover`) | Python, Lean 4 | search for proofs by induction, guided by a small network | every counted proof is accepted by Lean |
| [Implicate runtime](engines/implicate-rt) | C++23 | runs trained Implicate models without Python | comparison with PyTorch |
| [Studio](studio) | JavaScript, Python | browser page with six interactive laboratories and a local server | unit tests and a browser test |

A *certificate* is a list of rewrite steps from one expression to another. An *enclosure* is an interval that contains all values of an expression on a box. [docs/METHODS.md](docs/METHODS.md) explains the methods.

## Main results

Each row links to a section with the method, the command and the caveats.

| Question | Result | Read with |
|---|---|---|
| Does Lean accept the simplifier's certificates and refuse altered ones? [→](docs/RESULTS.md#rewrite-certificates) | accepted: <!--claim fuzz.valid_accepted-->10,000/10,000<!--/claim--> valid and <!--claim fuzz.mutants_accepted-->0/10,000<!--/claim--> altered certificates | equality in exact arithmetic, not of floating-point results |
| Does the plotter lose zeros? [→](docs/RESULTS.md#zeros-lost-by-the-plotter) | <!--claim curves.zeros_missed.interval-->0/41,320<!--/claim--> verified zeros lost on 1,000 curves | the general statement assumes IEEE 754 rounding and a sampled error bound for library functions |
| Does simplification reduce plotting work? [→](docs/RESULTS.md#simplification-and-interval-width) | <!--claim egraph.quadtree_evals.reduction-->26<!--/claim--> % fewer interval evaluations on 8 hand-picked curves | no change on 4 of the 8 |
| Does affine arithmetic reduce plotting work? [→](docs/RESULTS.md#affine-arithmetic) | **No.** <!--claim affine.curves.cell_reduction-->19<!--/claim--> % fewer undecided cells, but about a third more evaluations in total | the benefit is confined to some curve families |
| Do long simulations keep their energy? [→](docs/RESULTS.md#energy-error-in-long-runs) | relative error at most <!--claim energy_gate.kepler_e06-->4.2 × 10⁻¹¹<!--/claim--> over a million steps for pendulum, Kepler and Hénon–Heiles systems | the double pendulum needs a method of order 6 |
| Does the flow solver converge with active advection? [→](docs/RESULTS.md#navier-stokes) | order <!--claim navier_stokes.advection.order.64_128-->2.00<!--/claim--> | smooth manufactured solution, second-order scheme |
| How accurate are orbits around a black hole? [→](docs/RESULTS.md#periapsis-precession) | precession within <!--claim precession.r200_300.error-->7 × 10⁻¹²<!--/claim--> (relative) of the exact integral | Schwarzschild metric, one equatorial orbit between 200 and 300 black-hole masses; two others agree equally well |
| What does the neural model learn? [→](docs/RESULTS.md#network-against-a-closed-list) | it recovers <!--claim cpu_ref.small.constants.selected.physics-->459 of 480<!--/claim--> physical laws of known structure with new constants; fitting every known structure without a network recovers <!--claim cpu_ref.small.constants.closed_list.physics-->461<!--/claim--> | small CPU model, synthetic data |
| Does it find laws of a new kind? [→](docs/RESULTS.md#unseen-structures) | **No.** <!--claim cpu_ref.composite_repeat.structures.first.physics-->0 of 80<!--/claim--> physical laws in each of four training runs, as first answer | the best combination of the terms that the network proposes gives <!--claim cpu_ref.small.structures.recombined.physics-->27<!--/claim--> to <!--claim cpu_ref.composite_repeat.structures.recombined.physics-->60 of 80<!--/claim-->; sparse regression without a network gives <!--claim cpu_ref.small.structures.library.physics-->54<!--/claim--> |
| Do the four large models do better? [→](docs/RESULTS.md#released-models) | **Not shown.** Laws recovered with new constants in known structures, v0, v1, v2 and physics-45m: network <!--claim released.v0.unseen.model_selected.overall.recovered-->514/543<!--/claim-->, <!--claim released.v1.unseen.model_selected.overall.recovered-->585/600<!--/claim-->, <!--claim released.v2.unseen.model_selected.overall.recovered-->585/600<!--/claim--> and <!--claim released.physics-45m.unseen.model_selected.overall.recovered-->580/588<!--/claim-->; closed list without a network <!--claim released.v0.unseen.closed_list.overall.recovered-->532<!--/claim-->, <!--claim released.v1.unseen.closed_list.overall.recovered-->577<!--/claim-->, <!--claim released.v2.unseen.closed_list.overall.recovered-->584<!--/claim--> and <!--claim released.physics-45m.unseen.closed_list.overall.recovered-->572<!--/claim--> | v0 is worse than the list, the others do not differ significantly. Each model has its own records, so this is not a ranking. No score for heat, wave and Burgers records |
| Does a model with 46 million parameters do better on corrected data? [→](docs/RESULTS.md#registered-run-on-identifiable-data) | **In part.** Of seven gates registered before the training, five are met and two are not. Known laws with new constants: network <!--claim v3.gate.g6.count-->2,297 of 2,440<!--/claim-->, closed list as registered <!--claim v3.gate.g6.versus-->2,166<!--/claim-->. A list written afterwards that also knows how often each law occurs in training: <!--claim v3.known.list_prior.physics.recovered-->2,300<!--/claim-->. Laws of new structure (both missed gates): network itself <!--claim v3.new_structure.model_selected.physics.recovered-->3 of 800<!--/claim-->, regression over its terms <!--claim v3.gate.g7.count-->427<!--/claim-->, regression over all training terms <!--claim v3.gate.g7.versus-->626<!--/claim--> | one training run, synthetic data. The lead over the registered list exists on noisy trajectories only, not on field equations, and it is one of naming the structure |
| Does the C++ runtime match PyTorch? [→](docs/RESULTS.md#c-runtime-parity) | 32-bit: largest logit difference <!--claim runtime.parity.fp32-->1 × 10⁻⁵<!--/claim--> on a small model and <!--claim released.v1.parity.fp32-->3.4 × 10⁻⁴<!--/claim--> at most on the four released models. 8-bit: <!--claim runtime.parity.int8-->0.35<!--/claim--> and up to <!--claim released.v2.parity.int8-->2.4<!--/claim-->, gate missed | gate 10⁻³, 1,000 inputs per model |
| Does a network help to find induction proofs? [→](docs/RESULTS.md#inductive-prover) | **In part.** Of 240 theorems about unseen functions it proves <!--claim prover.c_defs.256.neural-->62.1 %<!--/claim--> within 256 steps; the best of five simple search policies proves <!--claim prover.c_defs.256.freq_size-->59.2 %<!--/claim-->, and a linear model <!--claim prover.c_defs.256.linear-->63.3 %<!--/claim--> | gates fixed before training: 5 passed, 3 failed. No gain over the linear model, none at equal time, and no benefit shown from reading the goal; one narrow synthetic domain |

## What does not work or was not achieved

- **The neural models do not discover new laws.** They recognize structures from their training data. The model with 46 million parameters trained on corrected data names a withheld structure for <!--claim v3.gate.g4.count-->48 of 1,400<!--/claim--> records, and only <!--claim v3.new_structure.model_selected.physics.skeleton-->3<!--/claim--> of these are physical laws. For known structures no difference was found from a list that is fitted without a network and knows how often each structure occurs in training (a comparison made after the scores had been seen). All data are synthetic.
- **The four large released models (35 and 46 million parameters) were not shown to do better than a list.** On targets that do not occur in training, a closed list of the training structures without a network recovers about as many laws as v1, v2 and physics-45m, and more than v0. A network leads the list by more than one record on derivatives only. There the answers of the list agree numerically with the true function, too, and differ mostly in notation, for example a sine for a shifted cosine. All structures of this test occur in training. Before the constants are refitted, the first answer is exact for <!--claim released.v0.unseen.model.exact-->4/662<!--/claim-->, <!--claim released.v1.unseen.model.exact-->48/625<!--/claim-->, <!--claim released.v2.unseen.model.exact-->59/602<!--/claim--> and <!--claim released.physics-45m.unseen.model.exact-->22/588<!--/claim--> records.
- **The registered run on corrected data missed two of its seven gates.** The network hardly writes new structures (G4). On new structures, regression over the terms it proposes is worse than regression over all terms of the training data (G7). It is therefore described as a classifier over known structures with a fit of the constants. The lead over the closed list (G6, met) is confined to noisy trajectories of three systems. It disappears against a list that uses the training frequencies (<!--claim v3.known.model_selected.vs_list_prior.physics.recovered.only_method-->13<!--/claim--> records only by the network, <!--claim v3.known.model_selected.vs_list_prior.physics.recovered.only_other-->16<!--/claim--> only by the list); this second comparison was made after the scores had been seen.
- **The network does not write laws with exact constants.** The recovery rates count laws after the constants were fitted again. Before that, the model trained on corrected data is exact for <!--claim v3.known.model_selected.noise_0_01.exact-->0 of 600<!--/claim--> laws at 1 % noise and for <!--claim v3.known.model_selected.physics.exact-->2 of 2,440<!--/claim--> over all noise levels; a closed list with fitted constants is exact for <!--claim v3.known.training_structures_ic.physics.exact-->253<!--/claim-->. The goal of the roadmap, which asks for exact laws, is not met.
- **Three of six physical systems cannot be scored for the four released models.** For the wave equation, and for nearly all records of the heat equation, the training input did not determine the coefficient, and the input of none of the three systems contains the time axis, which a refit needs. The scores published earlier stay withdrawn, because most of their records were training records.
- **Affine arithmetic does not make plotting cheaper**, and it does nothing for squared curves, its intended use.
- **No plot was drawn on a GPU.** Shader source is generated and validated, but it was never executed, and there is no GPU renderer.
- **The Lean proofs do not cover the Rust and C++ programs.** They concern exact arithmetic.
- **The network in the prover is no better than a linear model.** With the same number of steps its proof rate is about 3 percentage points above that of the best simple search policy. A second statistical test does not confirm this small lead at 64 steps, and the lead disappears at equal time. It was not shown that conditioning on the goal helps.
- **8-bit inference** misses its accuracy gate and changes some results.
- **The Studio page** computes its laboratories in JavaScript. It reaches the Rust and Lean programs only for single expressions and certificates.
- **No comparison on public benchmarks** such as SRBench, PDEBench or miniF2F was made. Of the external programs for finding laws, PySINDy and Operon were run on the project's own test records, after these had been scored (exploratory). PySINDy, whose library contains all terms of the generators, recovers fewer laws of known structure than the network (<!--claim external.primary.pysindy-->2,207<!--/claim--> against <!--claim external.primary.model_selected-->2,297 of 2,440<!--/claim-->) and far more laws of new structure (<!--claim external.new_structure.pysindy.physics.recovered-->691<!--/claim--> against <!--claim v3.new_structure.model_selected.physics.recovered-->3 of 800<!--/claim-->); see [the comparison](docs/RESULTS.md#comparison-with-pysindy-and-operon). PySR could not be installed.
- **Not delivered:** the planned data sets of trajectories and geodesics, rewrite rules for trigonometric and exponential functions, bundles for macOS and Windows.

Earlier releases claimed more than this. [docs/LIMITATIONS.md](docs/LIMITATIONS.md) lists the [unmet goals](docs/LIMITATIONS.md#unmet-goals) and the [withdrawn statements](docs/LIMITATIONS.md#withdrawn-statements), among them the former prover scores and the discovery claims for the 46-million-parameter model.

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
| [docs/RESULTS.md](docs/RESULTS.md) | every result with command, table and caveat |
| [docs/LIMITATIONS.md](docs/LIMITATIONS.md) | limits, unmet goals, withdrawn statements |
| [docs/REPRODUCIBILITY.md](docs/REPRODUCIBILITY.md) | how to rebuild, test and repeat everything |
| [docs/RESEARCH_LOG.md](docs/RESEARCH_LOG.md) | chronological record |
| [docs/ADRS/](docs/ADRS) | eight architecture decision records |
| [research-ai/README.md](research-ai/README.md) | data, training and evaluation of Implicate |
| [research-ai/MODEL_CARDS.md](research-ai/MODEL_CARDS.md), [research-ai/DATASHEETS.md](research-ai/DATASHEETS.md) | models and training data |
| [paper/](paper) | manuscript, bibliography, figures |
| [ROADMAP.md](ROADMAP.md), [CHANGELOG.md](CHANGELOG.md), [CONTRIBUTING.md](CONTRIBUTING.md) | plan, history, how to contribute |

## Status by phase

[ROADMAP.md](ROADMAP.md) gives the state of every deliverable and gate with its evidence.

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
