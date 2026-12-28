# Roadmap

State of 28 December 2026, after the review of `v0.7.0-alpha`. This file says for every deliverable and every acceptance gate of the original plan whether it was reached, and with which evidence. A gate is a threshold that was written into the plan. The original wording is in the git history of this file (`git show 20a6c0b:ROADMAP.md`) and in the tracker issues #1 to #18. Where a gate was restated, dropped or replaced, the row says so.

Project Cartesian has six components: Abscissa (symbolic algebra, Rust), Ordinate (plotting, Rust), Applicate (numerical physics, C++23), Spissitude (relativity and four-dimensional geometry, C++23), Axioma (proofs, Lean 4) and Implicate (neural symbolic regression, Python with a C++ runtime). The components are described in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

Four terms are used throughout. A *tape* is the list of instructions into which an expression is compiled. A *certificate* is the list of rewrite steps of a simplification, which the Lean program `axioma-check` replays. A *tile* is a rectangle of the plotting area. The *vault* is the folder for data and weights outside git ([docs/DRIVE_VAULT.md](docs/DRIVE_VAULT.md)).

## How to read the tables

| Word | Meaning |
|---|---|
| delivered | The code exists and a test or a published result covers it. |
| partly delivered | A stated part is missing. |
| not delivered | No usable code or data exists. |
| met | The threshold is met, under the conditions stated in the row. |
| partly met | The threshold is met for a stated part of the cases only. |
| not met | The threshold was missed, or the quantity was never measured. The row says which. |
| open | A measurement exists but does not decide the gate, for example a time that is not part of the published run. |

Numbers in this file come from the ledger [benchmarks/claims.json](benchmarks/claims.json) or from the test named beside them. `scripts/check_claims.py` compares the marked numbers with the ledger. Times and rates were measured on 27 December 2026 on an idle virtual machine with 4 cores (`benchmarks/results/PROVENANCE.json`) and hold for that machine.

## Overview

| Phase | Subject | State | Main items that are missing |
|---|---|---|---|
| 0 | Workspace and shared tape format | delivered | none |
| 1 | Symbolic core and proof checker | partly delivered | trigonometric, logarithmic and exponential rewrite rules; proved bounds for library functions; certificate corpus |
| 2 | Plotting, direct manipulation, Studio | partly delivered | GPU renderer; a Studio plot computed by Ordinate |
| 3 | Mechanics, PDEs, quantum propagation | partly delivered | 3D equations other than heat; time-dependent potentials; the 40 GB data set |
| 4 | Four-dimensional geometry and relativity | partly delivered | the 12 GB data set; proofs for general metrics |
| 5 | Equation discovery from curves | partly delivered | 10M-record corpus; symbolic integration; accuracy gates, met in part |
| 6 | Discovery of physical laws | partly delivered, no gate of the plan met; of seven gates registered for the new run five met, G4 and G7 not met | exact recovery; laws of new structure; coupled systems; dimension checks |
| 7 | Prover and native runtime | partly delivered; prover gates G4 to G6 failed | larger prover networks; INT8 accuracy; loading and decoding times |
| 8 | Benchmarks and packaging | partly delivered | PySR and public benchmarks; a build without Python; macOS and Windows |

The tracker shows 17 of the 18 issues as closed. For issues 3, 4, 5, 6, 7, 8, 9, 11, 12, 13, 14, 16, 17 and 18 at least one deliverable or gate below is not reached or still open. They were closed too early. Issue 10 was closed with one gate that is missed as written. Issue 15 is open. Seven of the eight milestones are closed too, although only phase 0 is complete.

---

## Phase 0: workspace and shared tape format (issue 1)

| Deliverable | State | Evidence |
|---|---|---|
| Rust, C++23, Lean 4 and Python workspace | delivered | `scripts/verify_all.sh` builds every part and runs every suite |
| Shared instruction format between Rust and C++ | delivered | layout assertions in `engines/abscissa/src/ffi_abi.rs` and `engines/applicate/include/cartesian/abi.hpp` |
| Same results from both evaluators | delivered | `engines/cartesian-cli/tests/parity.rs`: values and derivatives agree bit for bit on 20,000 random expressions, for builds with the same math library and without fused multiply-add |
| Vault layout and bootstrap notebook | delivered | [docs/DRIVE_VAULT.md](docs/DRIVE_VAULT.md), `research-ai/notebooks/00_cartesian_colab_bootstrap.ipynb` |

Gate: `scripts/verify_all.sh` exits with 0. **Met** for all builds and test suites in the publication run of 27 December 2026. That run leaves out the last section, the comparison of ledger, figures and texts, because texts are corrected after a publication; `scripts/check_claims.py --strict-text` and CI make this comparison. The gate has to be repeated on every commit that is released.

## Phase 1: symbolic core and proof checker (issues 2, 3, 4)

| Deliverable | State | Evidence or missing part |
|---|---|---|
| Parser, differentiation, Euler-Lagrange equations, instruction tape, interval and dual arithmetic | delivered | `cargo test -p abscissa` |
| Equality saturation with proof extraction | delivered | `engines/abscissa/src/egraph.rs`; <!--claim egraph.random.lean_accepted-->180 of 180<!--/claim--> certificates of random expressions accepted by Lean |
| A Lean theorem for every rewrite rule | delivered | 28 rules; `axioma-check --rules`, `cargo test -p abscissa rule_names` |
| Rewrite rules for trigonometric functions, logarithm and exponential | not delivered | the certificate format treats these functions as unknown symbols |
| Interval theorems with outward rounding | partly delivered | `engines/axioma/Axioma/Rounding.lean` and `IntervalEval.lean` cover + - * / and powers for correctly rounded operations without overflow. Bounds for library `sin`, `cos`, `exp` and `ln` are not proved, and the theorems describe the Lean evaluator, not the Rust code |
| Theorems on conservation and Minkowski invariance | delivered | `Physics.lean`, `Relativity.lean`, `Symplectic.lean`, `YeeFDTD.lean` in `engines/axioma/Axioma`, in exact arithmetic |
| Shader source from the tape | partly delivered | the source is interpreted under the WGSL accuracy table (`engines/ordinate/tests/wgsl.rs`) and accepted by naga (`scripts/validate_wgsl.sh`); it has not been run on a GPU |
| Certificate fuzzing | delivered | `cartesian-cli fuzz-certificates` |
| Certificate corpus `rewrite_cert_corpus_v1.parquet` | not delivered | there is no Parquet writer in the Rust workspace, which has no external dependencies |
| Continuous integration | delivered | 9 jobs in `.github/workflows/ci.yml`, on pushes and pull requests to `main` and on request |

| Gate | State | Evidence |
|---|---|---|
| No `sorry` and no additional axiom in the library | met | `scripts/verify_lean.sh`: every theorem uses at most `propext`, `Classical.choice` and `Quot.sound`; the script also replays the modules with `leanchecker` |
| All valid certificates accepted, no altered one accepted, 10,000 each | met | <!--claim fuzz.valid_accepted-->10,000/10,000<!--/claim--> and <!--claim fuzz.mutants_accepted-->0/10,000<!--/claim-->, seed 2026, the project's own generator |
| Median replay below 5 ms | met for 12 hand-picked certificates | median 3.2 ms (`median_lean_replay_ms` in `benchmarks/results/rust_and_lean_benchmarks.json`), mean <!--claim egraph.lean_replay.mean-->3.2 ms<!--/claim-->, start of the checker included |
| Simplification narrows enclosures (reported in the plan as passed, without a threshold) | met on hand-picked expressions | variable occurrences in 12 expressions fall by <!--claim egraph.occurrences.reduction-->47.4%<!--/claim-->, interval evaluations on 8 curves by <!--claim egraph.quadtree_evals.reduction-->26.3%<!--/claim-->. For 4 of the 8 curves the number of evaluations does not change |
| All CI jobs pass on GitHub (issue 4) | open | the four jobs of v0.7.0 passed, but their proof check had gaps. A manual run of the present workflow on 27 December 2026 (run 52069908066), made before the results were published, passed 7 of 10 jobs. The other 3 compare regenerated with published values and failed against those of v0.7.0. In a second run after the publication (run 52094350430, commit `81e8818`) the regenerated values of `reproduce-paper` agreed with the published ones; this job and `python-implicate` failed because the texts still quoted earlier values. The gate is met when a run on `main` passes completely |

## Phase 2: plotting, direct manipulation, Studio (issues 5, 6, 7)

| Deliverable | State | Evidence or missing part |
|---|---|---|
| Interval subdivision that labels tiles free of zeros | delivered | `certified_plot_2d`. The label holds under IEEE 754 rounding and for library functions (with affine refinement also `asin` and `acos`) within 2 units in the last place, a bound that was sampled and not proved |
| Affine arithmetic as a refinement | partly delivered | `certified_plot_2d_affine` leaves <!--claim affine.curves.cell_reduction-->18.7%<!--/claim--> fewer undecided cells on 1,000 curves but makes more enclosure evaluations in total. On squared polynomials, the target of issue 5, it gains <!--claim affine.family.squares.tile_reduction-->0%<!--/claim--> |
| Complex rectangles with zeros, poles and branch cuts | delivered | `classify_region` in `engines/abscissa/src/complex.rs`; `engines/ordinate/tests/complex_regions.rs` |
| Domain colouring | delivered | `engines/ordinate/src/complex_plot.rs`, on the CPU |
| GPU renderer | not delivered | only shader source is generated |
| Direct manipulation with bounds, locks and priors | delivered | `engines/ordinate/src/direct_manipulation.rs` |
| Live expression and LaTeX display of the fit | partly delivered | `bind_parameters` and `Expr::to_latex` exist; the Studio does not use them |
| Studio with sketch pad | partly delivered | six labs computed in JavaScript. The server runs Lean and the Rust evaluator; no endpoint runs Ordinate. Sketch decoding was tested with untrained weights only |
| Data sets `sketch_primitives_v0` and `implicit_1k.parquet` | not delivered | the 1,000 test curves are generated by `engines/ordinate/src/implicit_suite.rs` |

| Gate | State | Evidence |
|---|---|---|
| No zero lost on 200 difficult curves | met, as a finite test | <!--claim curves.zeros_missed.interval-->0 of 41,320<!--/claim--> verified zeros on 1,000 curves, and <!--claim curves.hard_cases.missed-->0<!--/claim--> of <!--claim curves.hard_cases.zeros-->1,118<!--/claim--> on 16 hard cases (`bench_implicit1k`) |
| Tapes at least 45% shorter at depth 6 | met for unions of circles | <!--claim tape.circles4.leaf_reduction-->54.8%<!--/claim--> for 4 circles, <!--claim tape.circles32.leaf_reduction-->88.0%<!--/claim--> for 32. No other scene was measured |
| 60 frames per second at 1920x1080, down to subdivision depth 9 | not met | no renderer and no GPU measurement |
| Below 2 ms per iteration with 16 parameters | open | `bench_direct_manipulation` stayed below the gate, but it is not part of the published run. The published run times four families with at most 4 parameters, at 2 to 4 µs per iteration |
| Squared residual below 1e-8 on conic, spline and trigonometric curves | met | spline 7.5e-25 and sum of sinusoids 1.3e-26 with 16 parameters (`bench_direct_manipulation`) |
| Sketch export matches the model input | met | `studio/tests/test_ui.cjs` |

## Phase 3: mechanics, PDEs, quantum propagation (issues 8, 9)

| Deliverable | State | Evidence or missing part |
|---|---|---|
| Störmer-Verlet, Yoshida-4 and Yoshida-6 for any number of degrees of freedom, driven by tapes | delivered | `symplectic.hpp`, suite `applicate_symplectic`. The Ruth-Forest method of the plan is the same scheme as Yoshida-4 |
| Non-separable systems | delivered | implicit Gauss-Legendre methods in `symplectic_implicit.hpp` for the double pendulum |
| Batch evaluation, Poincaré sections, Lyapunov spectra | delivered | `trajectory_analysis.hpp`; one thread. The planned AVX2 and NEON code was not written; vectorization is left to the compiler |
| 2D wave, Klein-Gordon, Maxwell, heat, Gray-Scott, Burgers, Navier-Stokes | delivered | suite `applicate_pde`. Navier-Stokes is a finite-difference scheme with a Fourier Poisson solver. All time steps are explicit; the planned semi-implicit kernels do not exist |
| FitzHugh-Nagumo | not delivered | |
| 3D equations | partly delivered | heat only (`pde_heat3d.hpp`) |
| Step-size limits through the C interface | delivered | seven validators in `cfl.hpp`; for nonlinear equations they are frozen-coefficient criteria, not stability proofs |
| Split-step propagation in 1D and 2D, Gross-Pitaevskii, observables | partly delivered | suite `applicate_quantum`. Potentials come from tapes. The plan asked for potentials that depend on time; these are not supported |
| Tracking of the Ehrenfest residual | not delivered | |
| `pde_trajectories_v1` (40 GB) and `cartesian_pde_eval.parquet` | not delivered | no generator was written |

| Gate | State | Evidence |
|---|---|---|
| Relative energy error below 1e-10 over 1e6 Yoshida-4 steps of 1e-3 | met for separable systems | largest value <!--claim energy_gate.kepler_e06-->4.2e-11<!--/claim--> (Kepler orbit, eccentricity 0.6); pendulum, two further Kepler orbits and Hénon-Heiles lie below it. The energy is sampled every 64 steps |
| The same for the double pendulum | met at order 6, not met at order 4 | <!--claim energy_gate.double_pendulum_gl6-->2e-13<!--/claim--> and <!--claim energy_gate.double_pendulum_gl4-->2e-9<!--/claim-->; the splitting methods do not apply |
| Quantum norm within 1e-12 over 50,000 steps | met | <!--claim ssfm.norm_error_50000-->4.6e-14<!--/claim-->, a measure of rounding, not of accuracy |
| Coherent state within 1e-7 | met by the 4th-order composition at a step of 0.01 or less | L2 error 1.26e-8 at t = 10; Strang splitting misses it at the steps tested (`test_quantum`) |
| Second-order convergence in space | met | heat <!--claim heat.order-->2.00<!--/claim-->; Navier-Stokes with active advection <!--claim navier_stokes.advection.order.64_128-->2.00<!--/claim-->; the other equations in `test_pde`. Gray-Scott has no reference solution |
| 2.5e8 tape instructions per second and core | partly met: for three of the five tapes measured | `bench_applicate_gates`: <!--claim tape_vm.gate.henon_heiles.scalar-->5.5e8<!--/claim-->, <!--claim tape_vm.gate.double_pendulum.scalar-->4.7e8<!--/claim--> and <!--claim tape_vm.gate.kepler.scalar-->4.3e8<!--/claim--> inside the C++ library. The two tapes of `cartesian_bench` reach 1.4e8 and 1.9e8 in Rust, and 1.2e8 and 1.5e8 through the C interface, which validates the tape at every call |
| 1e9 instructions per second in batches | met for three tapes | batches of 8, one core: <!--claim tape_vm.gate.henon_heiles.batch8-->3.3e9<!--/claim-->, <!--claim tape_vm.gate.kepler.batch8-->1.3e9<!--/claim--> and <!--claim tape_vm.gate.double_pendulum.batch8-->1.1e9<!--/claim--> |
| 120 steps per second for a 256x256 quantum grid | not met | not measured |

## Phase 4: four-dimensional geometry and relativity (issues 10, 11)

| Deliverable | State | Evidence or missing part |
|---|---|---|
| Rotations in all six planes, composition without gimbal lock | delivered | `rotor4d.hpp`. The older function `rotate_so4_6plane` uses angles and does have gimbal lock |
| Slices of tesseract, 16-cell, 24-cell and 600-cell | delivered | `polytope4d.hpp`, suite `spissitude_geometry_suite` |
| Slices of implicit hypersurfaces given by tapes | delivered | `tape_geometry.hpp` |
| Projection from 4D to 3D to 2D with depth colour | delivered as a C++ header | `projection4d.hpp`; not connected to the Studio |
| General boosts, Thomas-Wigner rotation, Doppler shift, aberration | partly delivered | `lorentz.hpp`. Shaders and light-cone diagrams were not built |
| Christoffel symbols from formulas, by automatic differentiation and from Abscissa tapes | delivered | `spacetime_metric.hpp`; `engines/cartesian-cli/tests/spacetime_tapes.rs`. The published orbit results use right-hand sides written in C++, not tapes |
| RK4, RKF45 and Hamiltonian geodesics; Kerr orbits outside the equator | delivered | `geodesic4d.hpp`, suite `spissitude_spacetime_suite` |
| Lean theorems on Killing conservation | partly delivered | `engines/axioma/Axioma/Killing.lean` covers affine Killing fields of flat spacetime, angular momentum of splitting schemes and the equatorial Schwarzschild equations. General metrics and the drift of Runge-Kutta schemes are not covered |
| Ray-traced images of a black-hole shadow | not delivered | capture is computed per ray, as an impact parameter; no image is produced |
| `gr_geodesics_v1` (12 GB) | not delivered | no generator was written |

| Gate | State | Evidence |
|---|---|---|
| Norm within 1e-14 after 10,000 composed rotations | met with renormalization | <!--claim rotor4.composition.norm_error-->1.1e-15<!--/claim-->; the two quaternions of a rotation are renormalized after every composition. Without renormalization the error is 2.6e-12 (`test_spissitude_geometry`). Rotating one vector 10,000 times in succession gives <!--claim rotor4.successive.norm_error-->3.3e-14<!--/claim-->. Both miss the gate |
| Minkowski interval within 1e-13 up to 0.9999 c | not met in Cartesian doubles, met in light-cone coordinates | largest errors 1.16e-11 and 1.78e-15 (`test_spissitude_geometry`). The error in Cartesian doubles grows with the square of the Lorentz factor, so no algorithm can meet an absolute bound of 1e-13 there |
| Perihelion precession of a Mercury-like orbit within 1e-7 of the first post-Newtonian formula | restated: met against the exact integral, for strong-field orbits | orbit from 200 M to 300 M, where M is the mass of the central body in units of length: relative error <!--claim precession.r200_300.error-->6.6e-12<!--/claim-->. The first post-Newtonian formula itself is <!--claim precession.r200_300.gap_1pn-->1.92%<!--/claim--> away for this orbit and cannot serve as reference. For the orbit of Mercury the formula is 1.2e-7 away from the exact integral (`test_spissitude_gr`), which already exceeds the gate. That orbit was not integrated |
| Critical impact parameter within 1e-8 M | met | Schwarzschild metric, step 0.02: <!--claim schwarzschild.critical_b.error-->1.7e-11<!--/claim--> M |
| Norm, energy and angular momentum within 1e-10 over 10,000 orbits | met for the three orbits tested | two equatorial Schwarzschild orbits, at most 5.3e-12, and an inclined Kerr orbit with the Hamiltonian integrator at a step of 1/32 M, at most 6.2e-11 (`test_spissitude_long_orbits 10000`; the suite runs the Kerr orbit for 500 periods). With RKF45 at its default tolerance the Kerr orbit misses the bound after 41 periods: angular momentum 2.0e-9, norm 1.6e-10 (`test_spissitude_gr`) |
| Lean proofs of relativistic invariance without `sorry` | met | `Physics.lean`, `Relativity.lean`; checked by `scripts/verify_lean.sh` |

## Phase 5: equation discovery from curves (issues 12, 13)

| Deliverable | State | Evidence or missing part |
|---|---|---|
| Data generator for functions, curves and derivatives | delivered | `research-ai/cartesian_ai/data_factory.py`, `cartesian-cli export-dataset` |
| Data for symbolic integration | not delivered | |
| Duplicate removal and a split without shared targets | delivered | `canonical.py`, `splits.py`, `dataset_gen.rs`; done by a normal form, not by the e-graph |
| 10M records in Parquet | not delivered | compressed JSON lines with SHA-256 manifests; the largest export of the present Rust program has <!--claim export.sharded.num_samples-->100,000<!--/claim--> records |
| Trainer with resumable checkpoints and a log | delivered | `train.py`; exact resume and the log of every evaluation (`metrics.jsonl`, read with `metrics_log.py`) are tested in `research-ai/tests/test_train_resume.py`. The released models were trained before the log existed |
| Grammar mask and constant refinement | delivered | `tokenizer.py`, `scoring.py` |
| Trained models | delivered, with known defects | The planned 15M configuration `implicate_v0_nano.yaml` has no recorded run. The released models v0, v1 and v2 have <!--claim model.v2_300k.parameters-->35,275,776<!--/claim--> parameters. See [research-ai/MODEL_CARDS.md](research-ai/MODEL_CARDS.md) |
| `.safetensors` release | not delivered | weights are released as `.ctsn` and `.pt` |

| Gate | State | Evidence |
|---|---|---|
| Random initialization with a fixed seed | met | `pretrained_weights: null` and seed 2026 in the configurations of the released models; the trainer refuses any other value of `pretrained_weights` |
| Log of every measurement from step 0 for each released model | not met | the four `metrics.jsonl` files in the vault were written by the notebooks at the end of a run and are about 1 kB or smaller. The published loss curves were rebuilt from the revisions of `run_state.json` that Drive had kept: complete for v0 and physics-45m, 28 of 50 points for v1, one point for v2. The run on identifiable data, which is not one of these models, has a complete log with <!--claim v3.training.evaluations-->100<!--/claim--> evaluations from step 500 on |
| No infinite, undefined or degenerate record | met by construction | the generators reject such records and draw again; the Rust exporter also checks each record by interval evaluation. Not measured on the four released corpora |
| No target shared by training and the external test sets | not met | of the 24 targets of the project's own SR set, one occurs in the training set of the CPU model and <!--claim v3.sr_bench.targets_in_training-->4<!--/claim--> in that of the model trained on identifiable data. The sets of 1,000 curves and 30 Feynman formulas were not compared with the corpora |
| 25,000 records per second | not met | <!--claim export.sharded.num_samples-->100,000<!--/claim--> records in ten files took <!--claim export.sharded.time-->11 s<!--/claim-->, about 9,000 per second; 50,000 records in one file were written at about 17,000 per second |
| Every decoded expression well formed | met | <!--claim grammar.masked_valid-->100%<!--/claim-->, a property of the mask; it holds for random logits too |
| 85% structures recovered on held-out functions, and a median R^2 of at least 0.999 after constant refinement | partly met | v1, v2 and physics-45m have the right structure as first hypothesis for <!--claim released.v1.unseen.model.explicit_1d.skeleton-->96<!--/claim-->, <!--claim released.v2.unseen.model.explicit_1d.skeleton-->99<!--/claim--> and <!--claim released.physics-45m.unseen.model.explicit_1d.skeleton-->95<!--/claim--> of 100 functions whose target does not occur in training, v0 for <!--claim released.v0.unseen.model.explicit_1d.skeleton-->82<!--/claim-->. The refitted function reaches R^2 of 0.999 in <!--claim released.v0.unseen.model.explicit_1d.law_agrees-->65<!--/claim-->, <!--claim released.v1.unseen.model.explicit_1d.law_agrees-->98<!--/claim-->, <!--claim released.v2.unseen.model.explicit_1d.law_agrees-->100<!--/claim--> and <!--claim released.physics-45m.unseen.model.explicit_1d.law_agrees-->96<!--/claim--> of 100, so the median does as well. Restrictions: the data have no noise, which the plan asked for, and every structure occurs in training. A closed list without a network recovers <!--claim released.v2.unseen.closed_list.explicit_1d.recovered-->98<!--/claim--> to <!--claim released.v0.unseen.closed_list.explicit_1d.recovered-->100<!--/claim-->, so meeting the threshold is no evidence for the network ([docs/RESULTS.md](docs/RESULTS.md#released-models)) |
| 80% of the 1,000 implicit curves and of sketches in the first five hypotheses | not met | not measured on these sets. On held-out curves of the training generator the released models recover <!--claim released.v0.unseen.model_selected.implicit_2d.recovered-->98<!--/claim-->, <!--claim released.v1.unseen.model_selected.implicit_2d.recovered-->100<!--/claim-->, <!--claim released.v2.unseen.model_selected.implicit_2d.recovered-->100<!--/claim--> and <!--claim released.physics-45m.unseen.model_selected.implicit_2d.recovered-->100<!--/claim--> of 100 by selection among five hypotheses, the closed list <!--claim released.v0.unseen.closed_list.implicit_2d.recovered-->99<!--/claim--> to <!--claim released.v1.unseen.closed_list.implicit_2d.recovered-->100<!--/claim-->. This does not decide the gate |
| 92% for derivatives and integrals | not met | integration was not built. For derivatives the refitted first hypothesis equals the true function numerically (R^2 of at least 0.999) in <!--claim released.v0.unseen.model.symbolic_diff.law_agrees-->88<!--/claim-->, <!--claim released.v1.unseen.model.symbolic_diff.law_agrees-->99<!--/claim-->, <!--claim released.v2.unseen.model.symbolic_diff.law_agrees-->99<!--/claim--> and <!--claim released.physics-45m.unseen.model.symbolic_diff.law_agrees-->100<!--/claim--> of 100 records, and the closed list in all; the check by Abscissa and Axioma that the plan names was not made |
| Beam search with 8 hypotheses in 40 ms | not met | not measured. With 3 hypotheses the runtime of v0.7.0 needed <!--claim runtime.v2.int8.beam3_tn-->498 ms<!--/claim--> on four threads |

## Phase 6: discovery of physical laws (issue 14)

| Deliverable | State | Evidence or missing part |
|---|---|---|
| Physics corpus with four noise levels up to 3% | partly delivered | `physics_data.py`: 16 systems and random combinations of terms, coefficients checked for identifiability. Generated in Python, not by Applicate and Spissitude. No coupled oscillators, double pendulum or Schrödinger equation. The planned 5M records and partly observed fields do not exist |
| Model with 46M parameters | delivered | `implicate_v3_physics_identifiable`, <!--claim v3.parameters-->46,295,040<!--/claim--> parameters, was trained on corrected data on 27 December 2026; weights in the vault. The older released model has <!--claim model.physics_46m.parameters-->46,286,336<!--/claim--> parameters. In its corpus the inputs of heat and wave records do not determine the coefficients |
| 3D space-time encoder with a spectral branch | not delivered | the model reads 64 points and one 64x64 raster, as v0 does |
| Pruning by physical dimensions | not delivered | |
| Reranking by simulation in Applicate | not delivered | `reranking.py` ranks hypotheses by their misfit to the input instead |
| Training run on identifiable data | delivered: one training, one scoring | `research-ai/notebooks/10_l4_physics_identifiable_v3.ipynb`, `benchmarks/results/implicate_v3_physics.json`. Seven gates registered before the training: five met, two not met (table below) |

| Gate | State | Evidence |
|---|---|---|
| 85% of mechanical laws and 80% of PDEs at 1% noise, exact, on unseen parameters | not met | The model trained on corrected data is exact before refitting for <!--claim v3.known.model_selected.noise_0_01.exact-->0 of 600<!--/claim--> physics records at 1% noise. With its constants refitted it recovers <!--claim v3.gate.g1.count-->194 of 212<!--/claim--> trajectories and <!--claim v3.gate.g2.count-->386 of 388<!--/claim--> fields, more than 85% and 80%. That meets its registered gates G1 and G2, not this gate, which asks for exact laws. At this noise even the fit of the true structure is exact for only <!--claim v3.known.true_structure_fit.noise_0_01.exact-->14 of 600<!--/claim-->, so no method tested here comes near the wording of the plan. Noise is not the only reason: over all noise levels, records without noise included, the network is exact for <!--claim v3.known.model_selected.physics.exact-->2 of 2,440<!--/claim--> records and the registered closed list for <!--claim v3.known.training_structures_ic.physics.exact-->253<!--/claim-->. The plan also names systems that this run does not contain (coupled oscillators, double pendulum, Schwarzschild potential, Schrödinger equation) or withheld from training (Kepler, KdV), where the network recovers <!--claim v3.new_family.model_selected.physics.recovered-->0 of 400<!--/claim-->. The older model: the published evaluation of the 46M model has <!--claim physics46m.pde_heat.exact_rate-->0%<!--/claim--> exact matches on each of the six physical systems, and <!--claim baseline45m.in_training-->55 of 66<!--/claim--> scored records belong to its training data. On held-out records it is exact before refitting for <!--claim released.physics-45m.unseen.model.harmonic_oscillator.exact-->2 of 88<!--/claim--> harmonic oscillators, <!--claim released.physics-45m.unseen.model.anharmonic_oscillator.exact-->0 of 100<!--/claim--> anharmonic ones and <!--claim released.physics-45m.unseen.model.nonlinear_pendulum.exact-->0 of 100<!--/claim--> pendulums. After refitting it recovers all harmonic and anharmonic oscillators and pendulums, and so does a closed list without a network. Its corpus has no noise, and its heat, wave and Burgers records cannot be scored, so these scores do not meet the gate |
| Every accepted law dimensionally consistent | not met | not implemented |

**Registered gates of the run on identifiable data.** They were fixed in notebook 10 on 27 December 2026 before the training. "Recovered" allows the constants to be fitted again. They are not the gates of the plan.

| Gate | Condition | State | Measured |
|---|---|---|---|
| G1 | 85% of the Hamiltonian laws recovered at 1% noise | met | <!--claim v3.gate.g1.count-->194 of 212<!--/claim--> |
| G2 | 80% of the PDEs recovered at 1% noise | met | <!--claim v3.gate.g2.count-->386 of 388<!--/claim-->; the closed list recovers <!--claim v3.known.training_structures_ic.fields_noise_0_01.recovered-->388<!--/claim--> |
| G3 | better than the nearest of 20,000 training records | met | <!--claim v3.gate.g3.count-->2,867<!--/claim--> against <!--claim v3.gate.g3.versus-->1,704 of 3,040<!--/claim--> |
| G4 | the network writes structures that did not occur in training (lower bound above 5%) | **not met** | <!--claim v3.gate.g4.count-->48 of 1,400<!--/claim-->, lower bound <!--claim v3.gate.g4.count:low-->2.6 %<!--/claim--> |
| G5 | terms proposed by the network better than the same regression over the library | met | <!--claim v3.gate.g5.count-->2,232<!--/claim--> against <!--claim v3.gate.g5.versus-->2,018 of 2,440<!--/claim--> |
| G6 | better than a closed list of the training structures | met | <!--claim v3.gate.g6.count-->2,297<!--/claim--> against <!--claim v3.gate.g6.versus-->2,166 of 2,440<!--/claim--> |
| G7 | on unseen structures better than all combinations of the training terms | **not met** | <!--claim v3.gate.g7.count-->427<!--/claim--> against <!--claim v3.gate.g7.versus-->626 of 800<!--/claim--> |

**What follows.** As registered for a missed G4, the model is described as a classifier over known structures with regression of the constants. The lead in G6 comes from noisy trajectories of three systems; on field equations there is none. A list written after the scores had been seen, which also uses the frequencies of the structures and constants in training, recovers <!--claim v3.known.list_prior.physics.recovered-->2,300<!--/claim-->. No difference was thus found from a list with this knowledge, and the lead does not show an ability that a list lacks. This second comparison is exploratory and does not change the gate. Details: [docs/RESULTS.md](docs/RESULTS.md#registered-run-on-identifiable-data) and entry 040 of the [research log](docs/RESEARCH_LOG.md).

**What is known from small models.** Four models with <!--claim cpu_model.parameters-->672,576<!--/claim--> parameters were trained on a CPU to test the method. None of them predicts all constants of a law exactly, which is what the gates ask for. A record counts as *recovered* if the structure is right and the constants are right after a least-squares fit. On laws with known structure and new constants, a corrected beam search recovers most records. A baseline that fits every structure of the training set, without a network, does equally well (<!--claim cpu_ref.small.constants.closed_list.physics-->461<!--/claim--> against <!--claim cpu_ref.small.constants.selected.physics-->459 of 480<!--/claim-->; at 1% noise both recover all <!--claim cpu_ref.small.constants.selected.noise_1pct-->120<!--/claim-->). A withheld physical law was never the first hypothesis of the network, while sparse regression without a network recovers <!--claim cpu_ref.small.structures.library.physics-->54 of 80<!--/claim-->. Details are in [research-ai/MODEL_CARDS.md](research-ai/MODEL_CARDS.md) and in entries 028 to 030 of [docs/RESEARCH_LOG.md](docs/RESEARCH_LOG.md).

## Phase 7: prover and native runtime (issues 15, 16)

### Prover

The earlier plan, a 65M-parameter model scored on a set called MiniF2F-Cartesian, is withdrawn. That set was a replay of 24 hand-written proof lists without any model, and it contained no problem of miniF2F. The planned prover was never trained.

The replacement is InductionNet (`research-ai/cartesian_ai/prover/`). Its domain is stated narrowly: equations, some with one Boolean side condition, about structurally recursive first-order functions on natural numbers, Booleans, lists of natural numbers and binary trees. Proofs use induction, case analysis, unfolding and rewriting. This is not competition mathematics and not general Lean proving.

| Deliverable | State |
|---|---|
| Search engine, best-first search, rendering of complete Lean proofs | delivered; a theorem counts only after Lean has accepted the script |
| Proof server, final acceptance with replay in the kernel, tests that a cheating prover must fail | delivered |
| Corpus split by function definition, behaviour and statement, with leakage audit | delivered. The audit stopped the first build of the registered corpus; after a correction all counts are 0 (`DEVIATIONS.md`, D22) |
| Network (1,146,376 parameters), five simple search policies, linear model, statistics, test lock | delivered |
| Registered CPU experiment | delivered: protocol pushed before training (`c4fa9f6`), three trainings, one test run on 27 December 2026 |
| Larger networks (17M and 67M) and three rounds of expert iteration on a GPU | notebook `08_l4_inductive_prover.ipynb` prepared, not run |
| Goal states exchanged with Lean at every step (Pantograph, NanoProof), tree search with a value estimate | replaced: the search runs in Python on a copy of the goal, and Lean checks the finished proof and a random sample of steps |
| 2M recorded proof steps (35 GB) | not delivered |

Gates, fixed before the network was trained:

| Gate | Condition | State | Measured |
|---|---|---|---|
| G0 soundness | every counted proof passes the final check, no false conjecture is proved, no sampled step is refused, at most 1% of proofs closed by the search are refused by Lean | met | <!--claim prover.proofs.accepted-->3,306<!--/claim--> of <!--claim prover.proofs.counted-->3,306<!--/claim--> proofs accepted, <!--claim prover.false.solved-->0<!--/claim--> of <!--claim prover.false.items-->50<!--/claim--> false conjectures proved, <!--claim prover.steps.rejected-->0<!--/claim--> of <!--claim prover.steps.audited-->500<!--/claim--> steps refused |
| G1 leakage | all audit counts are 0 | met | 11 counts, all 0 |
| G2 difficulty | on validation, random guidance solves 5 to 60% and the policy `freq_size` at most 80% within 256 steps | met | 46% and 70% |
| G3a, G3b primary | on theorems about unseen functions, the network solves more than each of five simple search policies, with 64 and with 256 steps | met, by a small margin | <!--claim prover.c_defs.64.neural-->56.2%<!--/claim--> and <!--claim prover.c_defs.256.neural-->62.1%<!--/claim-->, against <!--claim prover.c_defs.64.freq_size-->53.3%<!--/claim--> and <!--claim prover.c_defs.256.freq_size-->59.2%<!--/claim--> for the best policy; lower bounds of the difference <!--claim prover.c_defs.64.vs_freq_size.low-->0.3%<!--/claim--> and <!--claim prover.c_defs.256.vs_freq_size.low-->0.6%<!--/claim--> |
| G4 goal | the network solves more than the same network without sight of the goal | **not met** | <!--claim prover.c_defs.256.neural-->62.1%<!--/claim--> against <!--claim prover.c_defs.256.neural_goal_blind-->60.4%<!--/claim-->; lower bound <!--claim prover.c_defs.256.vs_neural_goal_blind.low-->0.0%<!--/claim--> |
| G5 linear model | the network solves more than a linear model | **not met** | the linear model solves <!--claim prover.c_defs.64.linear-->57.9%<!--/claim--> and <!--claim prover.c_defs.256.linear-->63.3%<!--/claim--> |
| G6 time | the network solves more than `freq_size` in 4 seconds | **not met** | <!--claim prover.c_defs.4s.neural-->60%<!--/claim--> against <!--claim prover.c_defs.4s.freq_size-->61%<!--/claim--> |

"More" means that the lower limit of the confidence interval of the difference is above 0. The rates of the network are means over three trainings, except at 4 seconds.

**What follows.** Guidance learned from proofs helps a little per step, but a linear model does it as well as the network. At 64 steps the exact McNemar test does not confirm the lead over `freq_size` (p = <!--claim prover.c_defs.64.vs_freq_size.p-->0.11<!--/claim-->). On 70 external problems, a secondary tier without a gate, the network solves <!--claim prover.d_tip.256.neural-->73%<!--/claim-->, the linear model <!--claim prover.d_tip.256.linear-->66%<!--/claim--> and `freq_size` <!--claim prover.d_tip.256.freq_size-->54%<!--/claim--> within 256 steps. These are uncorrected comparisons among several and a reason for a new registered experiment, not a finding. Lean's own automation, induction followed by `grind`, proves <!--claim prover.c_defs.4s.ind_grind-->44%<!--/claim--> of the primary tier in 4 seconds; that is a different resource. Pilot runs on validation data had suggested that G3b and G5 would fail; G3b passed and G5 failed. All tables are in [docs/RESULTS.md](docs/RESULTS.md#inductive-prover), and the changes to the plan in `research-ai/cartesian_ai/prover/DEVIATIONS.md`.

The accuracy gates of issue 15 were never tested with a model and are not met: 90% within 16 attempts on proof goals from `engines/axioma`, and 45% within 32 attempts on MiniF2F-Cartesian. The second is withdrawn together with the set. The first is replaced by the gates above, which measure another domain; it is not claimed. The third gate of issue 15, that every accepted proof compiles in Lean without `sorry`, is kept as G0.

### Native runtime

| Deliverable | State | Evidence or missing part |
|---|---|---|
| C++ inference with key-value cache, INT8, grammar mask and beam search | delivered | `engines/implicate-rt`, suite `implicate_rt_suite` |
| Image encoder | delivered after v0.7.0 | the runtime of v0.7.0 ignored it, so its decodes and times do not describe the present program |
| Memory-mapped `.safetensors` loader | partly delivered | `.ctsn` files are memory-mapped; there is no `.safetensors` reader |
| fp16 | not delivered | |
| Direct hand-over to Abscissa, Ordinate and Axioma | not delivered | |
| Beam search over structures in the runtime (not part of the original plan) | delivered | `structure_beam`, `criterion` and `choose` in `engines/implicate-rt`, compared with Python in `test_native_parity.py` on small models. The misfit is computed in Python only |

| Gate | State | Evidence |
|---|---|---|
| Logits within 1e-3 of PyTorch over 1,000 inputs | met in FP32 | <!--claim runtime.parity.fp32-->1.1e-5<!--/claim--> with 321,472 parameters; <!--claim released.v0.parity.fp32-->5.0e-5<!--/claim-->, <!--claim released.v1.parity.fp32-->3.4e-4<!--/claim-->, <!--claim released.v2.parity.fp32-->3.3e-4<!--/claim--> and <!--claim released.physics-45m.parity.fp32-->1.1e-4<!--/claim--> on the released weights of v0, v1, v2 and physics-45m; <!--claim v3.parity.fp32.max_abs_dlogit-->1.8 × 10⁻⁴<!--/claim--> on the model trained on identifiable data |
| The same in INT8 | not met | <!--claim runtime.parity.int8-->0.35<!--/claim--> on the small model, <!--claim released.v0.parity.int8-->0.76<!--/claim-->, <!--claim released.v1.parity.int8-->1.17<!--/claim-->, <!--claim released.v2.parity.int8-->2.41<!--/claim--> and <!--claim released.physics-45m.parity.int8-->1.11<!--/claim--> on the released weights, <!--claim v3.parity.int8.max_abs_dlogit-->2.70<!--/claim--> on the model trained on identifiable data; caused by the approximation |
| Loading in 250 ms, beam search with 8 hypotheses in 40 ms | not met | not measured |

## Phase 8: benchmarks and packaging (issues 17, 18)

| Deliverable | State | Evidence or missing part |
|---|---|---|
| One command that regenerates and compares the published results | delivered | `scripts/reproduce_paper.sh`; results that need a GPU or the released weights are listed as not reproduced |
| Ledger of published numbers and provenance record | delivered | `benchmarks/claims.json`, `scripts/check_claims.py`, `scripts/provenance.py` |
| Generated figures and tables | partly delivered | `benchmarks/generate_figures.py` draws the figures. Tables are written by hand and checked against the ledger; there is no Pareto figure |
| Evaluation on SRBench, the 100 AI Feynman equations, PDEBench and miniF2F | not delivered | the sets in use are the project's own: 24 regression problems, 30 selected Feynman formulas, 1,000 generated curves, 24 solver settings. PySINDy and Operon were compared on the test records of the registered run (exploratory, [docs/RESULTS.md](docs/RESULTS.md#comparison-with-pysindy-and-operon)), not on these sets |
| Frozen evaluation sets `cartesian_pub_v1` | not delivered | |
| Linux archive | delivered | `scripts/package_workstation.sh`, `scripts/smoke_test_bundle.sh` |
| One desktop program with a GPU interface and a model manager | not delivered | the Studio is a page served by a Python program |
| macOS and Windows builds, release workflow, attestations, download of weights, tutorial notebooks | not delivered | |

| Gate | State | Evidence |
|---|---|---|
| Published tables reproduced within 0.5% by one command | partly met | `scripts/reproduce_paper.sh --with-models` writes and compares every result file except those of the GPU runs, of four reference trainings and of the registered prover experiment. Rounding errors, times and the scores of the retrained network have rules of their own ([docs/REPRODUCIBILITY.md](docs/REPRODUCIBILITY.md#3-reproduce-the-published-results)) |
| Every score linked to a commit and a training run | partly met | `benchmarks/results/PROVENANCE.json` covers 16 result files, and `prover_cpu_1m.json` contains its own record. `released_models_heldout.json` holds the commit of the evaluation and the SHA-256 of the four checkpoints. The older files of the GPU runs and those of the four reference trainings have no such record |
| Archive below 120 MB | met | <!--claim bundle.v070.bytes-->2,416,565<!--/claim--> bytes for v0.7.0, without model weights |
| No Python dependency at run time | not met | the Studio server needs Python 3.10 or later |
| Sketch, equation, proof check, plot and simulation in 1.5 s on a laptop | not met | the chain was not built and not measured |

---

## Order of the next work

Durations are estimates, not measurements.

The notebooks clone `main`, so they use what has been merged there. The scoring of the released checkpoints with notebook 09 and the training on identifiable data with notebook 10, formerly the first two steps, were done on 27 December 2026.

1. **Decide what the network adds, in a new registered run.** The test records of notebook 10 have been seen and cannot confirm anything more. A new registration needs new test records from other seeds, at least two trainings, and as the primary comparison a list that knows the training frequencies (`list_prior`), not the list of G6. Useful questions are laws with constants far from every training record and longer lists of structures. The present result gives no reason to expect a lead over such a list. A training takes about <!--claim v3.training.minutes-->141<!--/claim--> minutes on an L4, with data, selection and scoring about five hours. Before that, copy the new weights and reports to a second place.
2. **Train the larger provers** with notebook 08. The linear model has to stay in the comparison: the CPU experiment gives no reason to expect that the network beats it on theorems of the generator.
3. **Test the prover on external problems in a new registered experiment.** The question, whether the network does better than the linear model on problems that do not come from the generator, was raised by a secondary tier. The 70 ported problems have now been searched, so a confirmation needs further problems, a single primary comparison, and a number of problems that can show a difference of the expected size.
4. **Compare the structure beam of the C++ runtime** with Python on the released weights, and publish the counts. The port was done on 28 December 2026 and compared on small models.
5. **Complete the comparison with external methods.** Done on 28 December 2026, as an exploratory comparison: PySINDy and Operon on the test records of the registered run. On known structures PySINDy recovers <!--claim external.primary.pysindy-->2,207<!--/claim--> physical laws and the network <!--claim external.primary.model_selected-->2,297 of 2,440<!--/claim-->; on new structures PySINDy recovers <!--claim external.new_structure.pysindy.physics.recovered-->691 of 800<!--/claim-->, more than every registered method. Open: PySR, which could not be installed; a public symbolic-regression benchmark; and a comparison on new records, registered together with item 1. Its protocol should offer PySINDy fields on a finer grid, score constants before and after the refit, and use a refit of the trajectory instead of the energy relation. A journal paper on Implicate needs the first two.
6. **Prepare the paper.** Done on 28 December 2026: every reference was compared with Crossref and arXiv where a record exists, claims that went beyond the evidence were narrowed, and the PDF was built. DBLP refused automated access and was not used. Open: the few details that no official record confirmed ([checklist](paper/ARTIFACT_CHECKLIST.md#9-the-pdf)), and a shorter abstract for the arXiv form.
7. **Engineering that no claim depends on:** trigonometric rules in Lean and Rust together, an Ordinate endpoint for the Studio, a `.safetensors` reader, a GPU renderer, builds for macOS and Windows.

The data sets of 12 to 85 GB in the original plan are dropped until an experiment needs them. No present experiment does.

## Rules

1. No proof in `engines/axioma` may use `sorry`, `admit`, an additional axiom or a switched-off kernel check. `scripts/verify_lean.sh` enforces this.
2. A change of the tape format changes `ffi_abi.rs` and `abi.hpp` together, and `parity.rs` must pass.
3. A number in a document is taken from the ledger or names the test that shows it.
4. A model is scored on records whose targets do not occur in its training data, beside a baseline that uses no network.
5. Thresholds of an experiment are written down before training and are not changed afterwards. A gate that fails is reported.
6. A released model starts from random weights and is published with its configuration, the manifest of its data and a log of its training from step 0. The four models released so far lack this log.
7. Data sets, checkpoints and binaries stay out of git.
