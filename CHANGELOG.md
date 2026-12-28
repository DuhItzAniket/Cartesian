# Changelog

All notable changes to Project Cartesian are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

Review and repair of `v0.7.0-alpha`, 26 and 27 December 2026 (commits after `20a6c0b`). The review tested every published statement against the code. Many did not hold; they are listed under [Withdrawn and corrected statements](#withdrawn-and-corrected-statements) with numbers W1 to W30, and the older entries below refer to these numbers.

The results that `scripts/reproduce_paper.sh --with-models` makes were regenerated on an idle machine on 27 December 2026 and replace the values of v0.7.0 (`benchmarks/results/PROVENANCE.json`). A *certificate* below is the list of rewrite steps of a simplification, and a *tile* is a rectangle of the plotting area.

### Added

**Abscissa and Ordinate (Rust)**
- Equality saturation with e-matching, congruence closure, cost extraction and proof extraction (`egraph.rs`). It replaces a breadth-first search over whole expressions.
- Exact certificate format for all finite double constants; certificate fuzzing and a comparison of both searches (`cartesian-cli fuzz-certificates`, `compare-search`).
- Complex interval rectangles and `classify_region`, which counts zeros and poles in a rectangle and recognizes branch cuts.
- `certified_plot_2d_affine`, which combines interval and affine enclosures; the test set `bench_implicit1k` with exactly verified zeros.
- `solve_constrained`: curve fitting with bounds, locked parameters and priors; `bind_parameters` writes fitted values back into the expression.
- LaTeX output and input for expressions, both with round-trip tests.
- `abscissa::notation`: a reader for formulas as people write them, in text and LaTeX (28 December 2026). It accepts products without a sign, functions without brackets, `sin^2 x`, `|x|`, Unicode signs, equations and inequalities, and further functions, which it rewrites into existing operations. It returns the expression with the kind of statement, the parameters, warnings for ambiguous input and a rendering of how the formula was read. Errors name the character and a remedy. After a review the same day, input that was misread without a warning is now read differently, refused or given a warning, among it `sin 2*x`, `e^-kt`, `P(x) = x^2`, `ln|x|^2`, `2\frac{1}{2}`, nested bars and copied text. Rules, domains and the differences to `parse_expr`: [METHODS, section 1.1](docs/METHODS.md#11-reading-formulas-as-people-write-them). `parse_expr`, `parse_implicit` and `parse_latex` are unchanged.
- `abscissa::notation::typeset`: a reading as a tree of printed parts, for formulas set in two dimensions. `Reading::swapped` tells that a function was written as `F = y`.
- `cartesian-cli eval --formula TEXT` and `--latex TEXT`, which use this reader and report how the formula was read. The output for `--expr` is unchanged.
- `cartesian-cli eval`: value, derivative and enclosure of an expression as JSON. `--help`, `-h` and `help` print the usage of the program and of every subcommand.
- An interpreter for the emitted WGSL with the error bounds of the language specification, and validation with naga (`scripts/validate_wgsl.sh`).

**Applicate (C++23)**
- Störmer-Verlet, Yoshida-4 and Yoshida-6 for any number of degrees of freedom from compiled tapes; Gauss-Legendre methods of order 4 and 6 for non-separable Hamiltonians.
- Batch trajectories, Poincaré sections and Lyapunov spectra.
- 2D Schrödinger and Gross-Pitaevskii propagation, a fourth-order splitting, ground states by imaginary time.
- 2D viscous Burgers equation, 3D heat equation, tape-driven source terms, seven step-size validators in the C interface.
- `bench_applicate_gates` for the energy, norm and instruction-rate gates of the roadmap.

**Spissitude (C++23)**
- `Rotor4` for compositions of four-dimensional rotations, 24-cell and 600-cell, slices of implicit hypersurfaces, projections from 4D to 2D.
- General Lorentz boosts, Thomas-Wigner rotation, Doppler shift and aberration.
- Christoffel symbols by automatic differentiation for Schwarzschild, Reissner-Nordström, Kerr and FLRW metrics and for metrics compiled by Abscissa; adaptive and Hamiltonian geodesic integrators; Kerr orbits outside the equator.
- Exact integrals for precession, deflection and Shapiro delay as references.

**Axioma (Lean 4)**
- Semantics over every field of characteristic zero with uninterpreted functions, a strict certificate parser, and a batch mode of `axioma-check`.
- Theorems on outward rounding, on enclosure of whole expressions, on boundedness of the discrete oscillator below the Courant limit, and on Killing conservation in three stated cases.
- Area preservation of every sequence of drifts and kicks for an arbitrary force in one degree of freedom, with the Jacobian as a derivative in the sense of limits, invariance of the Euclidean form under every composition of rotations in the six coordinate planes, and the derivative of polynomials with limits.
- `scripts/verify_lean.sh`: checks sources, build, a second replay in the kernel, axioms, and the certificate checker. Its self-test injects 16 defects and requires that each is found.

**Implicate (Python and C++)**
- `physics_data.py`: 16 physical systems and random combinations of terms, with a time axis, noise and a check that the input determines the coefficients.
- `splits.py` and `canonical.py`: split by a hash of the canonical target with three test tiers (new constants, withheld structures, withheld families). The trainer refuses withheld records.
- `evaluate.py`: scores with 95% intervals beside baselines; re-scoring of the released checkpoints on their original validation records.
- `reranking.py`: beam search over structures instead of digits, and a selection rule with a penalty per term that is tuned on validation records.
- The same search and rule in the C++ runtime: `structure_beam` returns up to B hypotheses, in FP32 and INT8, and `criterion` and `choose` select among them with misfits that the caller supplies. `test_native_parity.py` compares lists, scores and choices with Python. `beam_decode` keeps its results.
- Baselines without a network, among them every structure and every combination of terms that occurs in the training set.
- `structure_search.py`: search for a formula without a network and without its known structure.
- `metrics.jsonl` in the folder of every training run: `train.py` appends each evaluation, and a return to an older checkpoint leaves no contradictory steps (`metrics_log.py`).
- `prereg.py` and notebooks 09 (scores of the released checkpoints) and 10 (training on identifiable data, seven gates fixed before training).
- Result of the registered training with notebook 10 on 27 December 2026 (`implicate_v3_physics_identifiable`, <!--claim v3.parameters-->46,295,040<!--/claim--> parameters; `benchmarks/results/implicate_v3_physics.json`, `scripts/implicate_v3_heldout.py`). Five of seven gates are met: G1 (<!--claim v3.gate.g1.count-->194 of 212<!--/claim--> Hamiltonian laws at 1% noise after refitting), G2 (<!--claim v3.gate.g2.count-->386 of 388<!--/claim--> PDEs), G3, G5, and G6 (known laws: <!--claim v3.gate.g6.count-->2,297<!--/claim--> against <!--claim v3.gate.g6.versus-->2,166 of 2,440<!--/claim--> for a closed list of the training structures). Two are not met: G4 (the network names the withheld structure for <!--claim v3.gate.g4.count-->48 of 1,400<!--/claim--> records) and G7 (unseen structures: <!--claim v3.gate.g7.count-->427<!--/claim--> against <!--claim v3.gate.g7.versus-->626 of 800<!--/claim--> for regression over all training terms). The gate of the roadmap, exact laws at 1% noise, stays unmet.
- `trajectory_list.py`: closed lists for trajectories that know the frequencies of structures and constants in training, or fit the trajectory, or both. Written after the scores had been seen and therefore exploratory. With the frequencies the list recovers <!--claim v3.known.list_prior.physics.recovered-->2,300<!--/claim--> known laws, as many as the network within chance (p = <!--claim v3.known.model_selected.vs_list_prior.physics.recovered.p-->0.71<!--/claim-->), so the lead in G6 is one over a list without this knowledge.
- `split_audit.py`: distance of every scored record from the training data. No scored target occurs in training; for laws with one constant nearly all have a close neighbour there.
- Exploratory comparison with PySINDy 2.1.0 and Operon (pyoperon 0.6.2), both under the MIT licence, on the test records of this run (`external_baselines.py`, `external_laws.py`, `external_diagnosis.py`, `scripts/external_baselines_heldout.py`, `benchmarks/results/external_baselines.json`). The settings were chosen on validation records and committed in `benchmarks/external_tools/protocol.json` before the tools scored a test record; the records themselves had been scored before, and no gate changes. Known structures: PySINDy <!--claim external.primary.pysindy-->2,207<!--/claim-->, network <!--claim external.primary.model_selected-->2,297 of 2,440<!--/claim--> physical laws (p = <!--claim external.known.pysindy.vs_model_selected.physics.recovered.p-->6 × 10⁻¹⁹<!--/claim-->). New structures: PySINDy <!--claim external.new_structure.pysindy.physics.recovered-->691<!--/claim-->, regression over the training terms <!--claim v3.new_structure.training_terms_ic.physics.recovered-->626 of 800<!--/claim-->. Withheld families: PySINDy <!--claim external.new_family.pysindy.physics.recovered-->291<!--/claim-->, sparse regression <!--claim v3.new_family.sparse_regression_ic.physics.recovered-->378 of 400<!--/claim-->, network <!--claim v3.new_family.model_selected.physics.recovered-->0<!--/claim-->. Trajectories: Operon <!--claim external.known.operon.trajectories.recovered-->604 of 811<!--/claim-->, <!--claim external.new_structure.operon.trajectories.recovered-->228 of 400<!--/claim--> and <!--claim external.new_family.operon.trajectories.recovered-->168 of 200<!--/claim-->. PySR was not run, because its Julia packages could not be downloaded.
- Figure of the registered run (`paper/figures/fig10_identifiable_v3.svg`).
- Held-out scores of the released models, measured with notebook 09 on 27 December 2026 (`benchmarks/results/released_models_heldout.json`, `scripts/released_models_heldout.py`). On targets that do not occur in training, all of known structure, `model_selected` recovers <!--claim released.v0.unseen.model_selected.overall.recovered-->514/543<!--/claim-->, <!--claim released.v1.unseen.model_selected.overall.recovered-->585/600<!--/claim-->, <!--claim released.v2.unseen.model_selected.overall.recovered-->585/600<!--/claim--> and <!--claim released.physics-45m.unseen.model_selected.overall.recovered-->580/588<!--/claim--> laws with v0, v1, v2 and physics-45m. A closed list of the training structures without a network recovers <!--claim released.v0.unseen.closed_list.overall.recovered-->532<!--/claim-->, <!--claim released.v1.unseen.closed_list.overall.recovered-->577<!--/claim-->, <!--claim released.v2.unseen.closed_list.overall.recovered-->584<!--/claim--> and <!--claim released.physics-45m.unseen.closed_list.overall.recovered-->572<!--/claim-->: more than v0, and not significantly different from the others. Heat, wave and Burgers records cannot be scored.
- `closed_list.py`: this list for functions, curves and derivatives, with variants that use the rule of the network, only the task token, or a prior on rounded constants (exploratory), and a nearest neighbour over all training records.
- Agreement of the C++ runtime with PyTorch on the released weights: at most <!--claim released.v1.parity.fp32-->3.4 × 10⁻⁴<!--/claim--> in FP32 (gate 1e-3 met by all four models), <!--claim released.v0.parity.int8-->0.76<!--/claim-->, <!--claim released.v1.parity.int8-->1.17<!--/claim-->, <!--claim released.v2.parity.int8-->2.41<!--/claim--> and <!--claim released.physics-45m.parity.int8-->1.11<!--/claim--> in INT8 (missed).
- Image encoder in the C++ runtime; logits compared with PyTorch over 1,000 inputs.
- Model cards and data sheets: `research-ai/MODEL_CARDS.md`, `research-ai/DATASHEETS.md`.
- InductionNet, a prover for inductive theorems about recursive functions in Lean 4: search, proof server, corpus with leakage audit, network, five simple search policies and a linear model for comparison, gates registered before training, and notebook 08 for larger networks (not run). Result of the registered experiment on 240 theorems about unseen functions, within 256 steps: network <!--claim prover.c_defs.256.neural-->62.1%<!--/claim-->, linear model <!--claim prover.c_defs.256.linear-->63.3%<!--/claim-->, best simple policy <!--claim prover.c_defs.256.freq_size-->59.2%<!--/claim-->. Five gates passed. Three failed: no lead over the linear model, no gain at equal time, and no benefit shown from seeing the goal.

**Application (trial `0.8.0-trial.1`)**
- `app/`: a window with an equation field and one plot by `certified_plot_2d`, as a web version (WebAssembly) and as an application with Tauri 2. Limits on length, nesting and depth are checked before an engine is called. Third-party code stays in a workspace of its own; the engines keep zero external crates ([ADR-009](docs/ADRS/ADR-009-application-shell-and-third-party-code.md)).
- `app/testdata/plots.txt`: 32 plots with fingerprints that every platform must reproduce. Native code and WebAssembly agree byte for byte on Linux, x86-64.
- `.github/workflows/app.yml`: builds for the web, Windows, Linux, macOS, Android and iOS, unsigned or with a debug key. It has not run yet.
- `docs/APPLICATION_PLAN.md`: plan for the application.
- Graph view in place of the first plain page (28 December 2026): equations in free notation with "Read as", warnings, the place of errors and proposals; sliders; up to six equations; tiles of one equation with signs and bounds; tracing; arrangements for computer, tablet and phone; undo for everything; light, dark, high contrast, colour-blind safe and greyscale palettes and own colours; a first page that compares the plot of a circle with a sign test. Description: [app/README.md](app/README.md).
- Projects and palettes as text files, version 1 of both formats ([docs/PROJECT_FORMAT.md](docs/PROJECT_FORMAT.md)); figures as SVG and PNG in millimetres, undecided cells as CSV, equations as LaTeX.
- The application calls `abscissa::notation`, `certified_plot_2d_affine` and, for the bounds of a tile, the evaluators of the tape. The largest depth is 11 instead of 10. Up to three plots run at the same time.

**Checks and publication**
- `benchmarks/claims.json` with one entry per published quantity, `scripts/check_claims.py`, `scripts/provenance.py`, `scripts/check_export.py`, `scripts/physics45m_baselines.py`.
- `benchmarks/results/PROVENANCE.json`: commit, versions, machine, load and hashes of the published results.
- `benchmarks/prover_v1/`: registered protocol and test theorems of the prover experiment; `benchmarks/results/prover_cpu_1m.json`: its result.
- `benchmarks/results/implicate_cpu_reference.json`: the four trainings that compare the small network with methods without a network, with ledger entries for every quoted count. The reproduction script does not repeat them.
- `engines/cartesian-cli/tests/parity.rs` (Rust and C++ evaluators agree bit for bit on 20,000 random expressions) and `spacetime_tapes.rs`.
- Sanitizer builds, a PyTorch job, a browser test of the Studio and a smoke test of the archive in CI; prover tests with Lean, and the prover pipeline at a tiny scale.

**Documentation**
- `docs/METHODS.md`, `docs/RESULTS.md`, `docs/LIMITATIONS.md` and `docs/REPRODUCIBILITY.md`; decision records 006 (ledger), 007 (held-out splits) and 008 (prover).
- A state with evidence for every deliverable and gate of the original plan in `ROADMAP.md`.

### Changed

- Logo of the application: the letter C from two circles in the golden ratio with a point beside it, on the tiles of the plotter (`app/icon/`). `npm run icons` makes the files for all systems.
- README rewritten: architecture diagram (`docs/assets/architecture.svg`), badges for the languages and the state of the project, shorter tables of results and limits, and the next steps of the roadmap. No result changed.
- Intervals round outward in every operation. A tile is labelled free of zeros under the stated assumptions of IEEE 754 rounding and library functions within 2 units in the last place.
- `min` and `max` return NaN if either operand is NaN, in Rust and C++; a derivative of zero stays zero through an infinite partial derivative.
- The enclosure of 0^y for y > 0 is 0 instead of [0, 1]. Odd roots of negative numbers need it.
- Expressions with more than 65,536 instructions are refused; before, the register index wrapped around.
- `export-dataset` writes compressed shards with curve points and images, unique targets and a split field. `--plain` and `--no-raster` reduce the output.
- Navier-Stokes uses Arakawa's form of the advection term; solvers refuse steps above their limit; C functions report runs that end in non-finite values.
- The slicer takes a tolerance relative to the size of the polytope and refuses values above 1e-10.
- The program `bench_pdebench_ood` is named `bench_solver_sweep`; the old name still works.
- Fields of the result files were renamed to say what they measure: `gap_vs_1pn` instead of `rel_error_vs_einstein`, `solver_sweep_24_settings`, `single_6plane_rotation_*`, `lambda_T` instead of `max_lyapunov_exponent`.
- `.ctsn` files are memory-mapped; INT8 mode releases the FP32 weights; beam search ranks by log-probability per token, as in Python.
- New training runs use the hash split. The configurations of the released models keep their old random split so that they can be scored.
- Notebooks 02 to 06 begin with a list of their defects and refuse to run unless `LEGACY = True` is set.
- `scripts/reproduce_paper.sh` compares regenerated values with the published ones and fails if they differ. `--update` publishes, and is refused on a busy machine or a modified tree. It checks the texts against the ledger after the replacement.
- `scripts/verify_all.sh` and CI compare the marked numbers of all maintained texts with the ledger and fail on withdrawn statements.
- The Studio server binds to the local interface, checks origin and request size, limits computing time, and names the engine behind every result.
- With a model, the Studio searches over structures (`--search structure`; `--search token` gives the old search), returns all hypotheses, and answers with the one that fits the sketch best. `log_prob` then counts the structure tokens only.
- The Studio asks a model for a function with the task token `DATA_REG`. It used `SKETCH_2D`, which only v0 and v1 have seen in training; `--model-task SKETCH_2D` sets it for them.
- `cartesian_bench` and the C++ benchmark programs write a file only if a path is given. The C++ programs used to overwrite files in `benchmarks/results`. A wrong option or an output that cannot be opened gives status 2 before anything is measured.
- The parser refuses a decimal literal that rounds to a different short decimal, such as `1.00000000000000000001`. Its enclosure did not contain the written number.
- README, paper, bibliography, architecture document and decision records are rewritten or annotated to describe what the code does. The paper has a new title. `paper/build_pdf.sh` fails on undefined references and names the bundle `cartesian_arxiv_src.tar.gz`.
- Paper, 28 December 2026: references compared with Crossref and arXiv (DBLP was not accessible). The pages of the TIP paper are corrected, missing pages, volumes and identifiers added, and three works on symbolic regression cited: Voigt et al., Exhaustive Symbolic Regression, and Priors for Symbolic Regression. The sentence on Lyapunov exponents credited all three papers of Benettin et al. with experiments on the Hénon–Heiles system; only that of 1976 is documented as one. Sentences on the regression models are narrowed to the evidence: 48 of 1,400 counts records and not structures, the released models were not tested on new structures, and the regression models do not use the shared instruction format. The abstract names the exploratory result of PySINDy. The verdict on the seven gates is unchanged.

### Fixed

- **Lost zeros.** Interval endpoints were rounded to nearest, so tiles that contain a zero could be labelled free of zeros.
- **False equations.** Constants were folded with rounding, for example for 2^53 + 1; folding now happens only if the result is exact.
- **Wrong derivatives.** The symbolic derivative of `min` and `max` was 0. Symbolic integration accepted `x^2/2` as antiderivative of `(x^2)^0.5`, which is wrong for negative x. Dual numbers gave NaN for `x^0` and `sqrt(0)` at constant arguments.
- **Wrong constants in tokens.** Numbers that round up to the next power of ten lost their carry in the Python encoder.
- **Structure search.** Of two equal formulas with equal scores, the last digit of the score chose the one that was returned, so the printed formula depended on the processor. Ties now follow a fixed order.
- **Checker.** `axioma-check` accepted some malformed certificates, for example with a second header that replaced the first or with a wrong number of steps.
- **Quantum propagation** lost norm slowly, about 2e-10 over 50,000 steps, because of rounded phase factors.
- **Photon capture.** At a step of 0.02, 50 of 1,000 captured rays were reported as escaped in the deflection tracer and 421 of 1,000 in the delay tracer. Both counts are now 0.
- **Polytope slices** that contain a cell of the tesseract were not closed.
- **Meshes** had inconsistent orientation and could contain duplicate or degenerate triangles at grid nodes.
- **C++ runtime.** It ignored the image encoder. Its thread pool could execute a row twice or not at all. INT8 mode turned NaN in the weights into finite values. Files were not validated.
- **Training.** All attention layers started from the same random draw; resumed runs were not exact; a session that ended between the two files of a checkpoint left an old `best.pt`; records of the test part were not kept out of training.
- **Evaluation.** The published refinement of implicit curves kept one constant fixed, so its precision is understated. `evaluate.py` does not have this limit; `eval_neural_plus_lm.py` still does, and says so.
- **Checkpoints.** Reading a `.pt` file could execute code stored in it. All programs now read them as data (`checkpoint_io.py`); the released checkpoints have the format that is still accepted. PyTorch before 2.6 is refused.
- **Studio.** The page never called its server; an enclosure of `sin(16*(4*x))` was too narrow by a factor of 10,000; the server returned 0 for the derivative of `x^3`.
- **Archive.** `cartesian-cli` in the archive looked for the Lean checker in the source tree; it is now found beside the program.
- **Checks that missed their target.** The search for `sorry` in the build log matched a quoting style that Lean no longer prints, and nothing looked at axioms. The reproduction script compared no value. Two benchmark programs returned success when nothing was recovered.

### Removed

- The CMake options `CARTESIAN_ENABLE_CUDA` and `CARTESIAN_ENABLE_OPENMP`, which had no effect.
- A test that checked a Rust copy of the interval shader instead of the emitted source.
- The configuration `implicate_v2_prover_65m.yaml` and notebook 07. No model was ever trained with them.
- Hard-coded counts of theorems and build jobs in result files.

### Withdrawn and corrected statements

The left column describes what earlier versions of the README, the paper, the roadmap and this file said. Where a number was withdrawn, it is not repeated.

| No. | Statement of v0.7.0 or earlier | Why it does not hold | What can be said |
|---|---|---|---|
| W1 | No curve missed on 1,000 implicit curves; plots are certified | Intervals were not rounded outward and lost zeros. The test did not compare with known zeros. | Of <!--claim curves.zeros-->41,320<!--/claim--> exactly verified zeros on 1,000 curves, <!--claim curves.zeros_missed.interval-->0<!--/claim--> lie in a tile labelled free of zeros. This is a finite test. The label is conditional on IEEE rounding and a sampled bound for library functions. |
| W2 | Affine arithmetic saves a third of the interval evaluations | The figure came from four hand-picked curves. On 1,000 curves the old plotter did more work. | The combined plotter visits <!--claim affine.curves.tile_reduction-->15.1%<!--/claim--> fewer tiles and leaves <!--claim affine.curves.cell_reduction-->18.7%<!--/claim--> fewer undecided cells, but needs <!--claim affine.curves.extra-->301,226<!--/claim--> additional affine evaluations, so the total rises. |
| W3 | Simplification uses an e-graph; the Rust search uses all 28 proved rules; certificates cover its output | It was a breadth-first search. Six of the 28 rules did not exist in Rust. The old checker accepted integer polynomials only. | Since this version all three hold. <!--claim egraph.random.lean_accepted-->180 of 180<!--/claim--> certificates of random expressions are accepted. They state equality in exact arithmetic, not for floating-point evaluation. |
| W4 | The proofs are constructive and use no axioms; CI enforces the absence of `sorry` | Most theorems use `Classical.choice`. The CI check let `sorry` in some places, `sorryAx` and additional axioms pass. | The theorems use only the standard axioms `propext`, `Classical.choice` and `Quot.sound` (`scripts/verify_lean.sh`). |
| W5 | The tape reuses registers like a compiler | It has one register per instruction. | The tape shares common subexpressions and has at most 65,536 registers. |
| W6 | The interval shader is verified | The test ran a copy written in Rust, not the shader. | The emitted source passes an interpreter with the error bounds of the specification. It has not run on a GPU. |
| W7 | Export of about 20,000 records per second, 10M records in minutes, tokens checked against Python | The exporter repeated targets and wrote no curve points. No program in the repository produced the parity figures. | The present exporter writes unique targets with points and images; <!--claim export.sharded.tokenizer-->100,000 of 100,000<!--/claim--> records have the token ids of the Python tokenizer. The rate gate is not met. |
| W8 | Quantum propagation conserves the norm to machine precision | Measured over 1,000 steps only. Over 50,000 steps the error was 2.4e-10, above the gate of 1e-12. | <!--claim ssfm.norm_error_50000-->4.6e-14<!--/claim--> over 50,000 steps. This measures rounding, not the accuracy of the solution. |
| W9 | Out-of-distribution benchmark named after PDEBench; spectral Navier-Stokes solver verified on the Taylor-Green vortex | No PDEBench data, no external solver and no learned model were involved. The solver uses finite differences. The advection term of that vortex is zero. | A sweep of 24 settings on analytic eigenmodes. A separate test with active advection shows order <!--claim navier_stokes.advection.order.64_128-->2.00<!--/claim-->. |
| W10 | Rotations drift by less than 1e-15; every slice is closed with Euler characteristic 2 | The drift was that of one rotation per vertex. Slices of the tesseract at its boundary were open. | <!--claim rotor4.composition.norm_error-->1.1e-15<!--/claim--> after 10,000 compositions, with renormalization after each; 2.6e-12 without (`test_spissitude_geometry`). Slices are closed in all tested cases, including slices that contain a cell. |
| W11 | Precession and Shapiro delay verified to 2 to 5% of theory | These percentages are the error of the post-Newtonian formula, not of the integrator. The formula for the delay was used outside its range. | Against exact integrals the precession of an orbit from 200 M to 300 M agrees to <!--claim precession.r200_300.error-->7e-12<!--/claim--> relative and the delay at b = 25 M to <!--claim shapiro.b25.error-->4e-9<!--/claim--> M. |
| W12 | Ratio of the Lyapunov exponents of a chaotic and a regular Hénon-Heiles orbit | The exponent of the regular orbit tends to zero, so the ratio depends only on the integration time. | The regular estimate falls to <!--claim henon_heiles.lyapunov.regular.t30000-->2.8e-4<!--/claim--> at T = 30,000; five chaotic orbits give between <!--claim henon_heiles.lyapunov.chaotic_a.mean-->0.119<!--/claim--> and <!--claim henon_heiles.lyapunov.chaotic_c.mean-->0.134<!--/claim-->. |
| W13 | Relativity results are computed from compiled symbolic metrics | Their equations of motion are written in C++. | Metrics compiled by Abscissa can be evaluated, and a test compares them with closed forms (`spacetime_tapes.rs`). |
| W14 | Speed-up factors of the C++ runtime and its tokens per second | Factors multiplied times from different sessions, a vectorized INT8 loop with a scalar FP32 loop, 16 input points and no image encoder. | No factor is published for the present runtime. `test_implicate_rt --bench-factors` measures all combinations in one session. |
| W15 | INT8 reduces memory by a factor of almost four | This was the computed size of the weights. The program kept both copies and used more memory than in FP32. | On an untrained model with 35M parameters the process holds 39.7 MiB in memory with INT8 and 139.4 MiB with FP32 (`test_implicate_rt --memory`). Most of the FP32 figure is the mapped file, which the system can release. |
| W16 | C++ and Python agree bit for bit; logit difference zero | The comparison was between two C++ paths. Against PyTorch the difference exceeded 10, because the image encoder was missing. | FP32: at most <!--claim runtime.parity.fp32-->1.1e-5<!--/claim--> on a model with 321,472 parameters. INT8: up to <!--claim runtime.parity.int8-->0.35<!--/claim-->. On the released weights: at most <!--claim released.v1.parity.fp32-->3.4 × 10⁻⁴<!--/claim--> in FP32 and <!--claim released.v2.parity.int8-->2.4<!--/claim--> in INT8. |
| W17 | Held-out evaluation of v0, v1, v2 and physics-45m | The records were sampled from whole shards. For physics-45m, <!--claim baseline45m.in_training-->55 of 66<!--/claim--> belong to the training part and <!--claim baseline45m.target_in_training-->62 of 66<!--/claim--> targets occur there. | Other scores, on validation records whose target does not occur in training, exist since 27 December 2026 ([docs/RESULTS.md](docs/RESULTS.md#released-models)). They do not confirm the old ones and show no benefit over a closed list without a network. |
| W18 | The 46M model discovers PDEs and Hamiltonians | The figure was token overlap, <!--claim physics46m.overlap-->86.9%<!--/claim--> on 66 records. Copying the nearest training record gives <!--claim baseline45m.overall_66.nearest_neighbour.overlap-->78.9%<!--/claim-->. Averaged over the six physical systems the model reaches <!--claim physics46m.physical_systems.overlap-->87.9%<!--/claim--> and a constant answer <!--claim baseline45m.physical_systems.constant_guess_per_system.overlap-->85.1%<!--/claim-->. | <!--claim physics46m.exact_rate-->4.5%<!--/claim--> exact matches over 66 records and none among the 48 physical ones. |
| W19 | The models learned the coefficients of the heat and wave equations | The generator scaled time with the coefficient and gave no time axis. Records with different coefficients had identical inputs. | These coefficients cannot be recovered from that corpus by any method. |
| W20 | 24 of 24 regression problems and 30 of 30 Feynman formulas recovered | The true structure was given and only its constants were moved by 25%. No model took part. | Correct as constant refinement. Search without a known structure, and without a network, finds <!--claim search.feynman.clean.found-->28 of 30<!--/claim--> formulas from clean data and <!--claim search.feynman.noisy.found-->25 of 30<!--/claim--> with 1% noise, in a family designed with these formulas in view. |
| W21 | Refinement reduces the error by factors of thousands | The second error is rounding noise, so the ratio has no meaning. | Close fits on published records of v2: <!--claim refit.v2_300k.close_fit_before-->44 of 64<!--/claim--> before and <!--claim refit.v2_300k.close_fit_after-->52 of 64<!--/claim--> after refinement, not held out. |
| W22 | A Lean prover with pass rates at 1 and 8 attempts on MiniF2F-Cartesian; a 65M prover | The program replayed hand-written candidate proofs. No model was involved, no problem was from miniF2F, and the 65M model was never trained. | As a test of the checker: <!--claim replay.any-->22 of 24<!--/claim--> statements have a valid candidate in the list, and <!--claim replay.false_accepted-->0 of 6<!--/claim--> false inputs are accepted. |
| W23 | The proof factory finds proof trees at a published rate | It writes linear rewrite chains that are valid by construction. | <!--claim chains.verified-->100 of 100<!--/claim--> chains accepted, <!--claim chains.corrupted_accepted-->0 of 100<!--/claim--> corrupted ones. |
| W24 | The Studio runs on the native engines; its plotter is certified; the sketch endpoint reaches R^2 = 1 | The page never called the server. The plotter is JavaScript. The sketch was generated from the template that was fitted. | Lean checks certificates and Rust evaluates expressions on request. Sketches are decoded by a model only if one is given. |
| W25 | The archive needs nothing else and no Python | The Studio server needs Python 3.10, and `cartesian-cli` needed the source tree. | The second point is repaired; the first remains. |
| W26 | One command reproduces the paper | The script ran the programs but compared none of their values with the published ones. The published size of the 50,000-record export did not reproduce even with the original code. | The script now compares. Results that need a GPU or the released weights are listed as not reproduced. |
| W27 | Bibliography complete and correct | Five entries named real papers with wrong authors or titles, and some papers were described wrongly. | The five entries were replaced and the bibliography was extended. Publisher sites were not reachable. On 28 December 2026 every entry was compared with Crossref and arXiv where a record exists, but not with DBLP, which refused automated access. The points that stay open are in [paper/ARTIFACT_CHECKLIST.md](paper/ARTIFACT_CHECKLIST.md#9-the-pdf). |
| W28 | Grammar masking raises validity from 0.05% to 100% | The comparison used random logits without any model. | Validity of <!--claim grammar.masked_valid-->100%<!--/claim--> is a property of the mask and says nothing about a model. |
| W29 | v2 improves on v1 | Only the validation loss is lower, and it was measured on another corpus. On the common refinement test v2 is worse. | Structures right: <!--claim refit.v1_200k.skeleton_match_pct-->96.9%<!--/claim--> for v1 and <!--claim refit.v2_300k.skeleton_match_pct-->92.2%<!--/claim--> for v2; close fits <!--claim refit.v1_200k.close_fit_after-->58 of 64<!--/claim--> and <!--claim refit.v2_300k.close_fit_after-->52 of 64<!--/claim-->. Not held out. |
| W30 | Yoshida-4 drifts 40 times less than RK4 | True at the largest step tested only. | At a step of 0.04 the largest energy error is <!--claim pendulum.rk4_over_yoshida4.dt004-->40<!--/claim--> times smaller; at 0.005 that of RK4 is smaller by a factor of <!--claim pendulum.yoshida4_over_rk4.dt0005-->1.4<!--/claim--> over the tested time. The error of RK4 grows with time, that of Yoshida-4 stays bounded. |

---

## [0.7.0-alpha] — 2026-12-25

> Correction of 27 December 2026. This entry is kept as a record. Statements in it are withdrawn or corrected by W4 (proofs), W7 (export rate and token parity), W11 (precession and delay as accuracy), W14 and W16 (runtime factors, tokens per second, bit-exactness), W22 (65M prover), W25 (archive), W26 (reproduction). See [Withdrawn and corrected statements](#withdrawn-and-corrected-statements). Numbers in this entry describe the programs of that date.

Seventh alpha milestone completing Wave 15 (`#57`–`#59`), closing Issues `#12`, `#17`, `#18` and Milestones **M5 & M7** (17/18 total issues completed; sole remaining open issue `#15` Phase 7 64.82M Prover Colab run): 13-theorem `Interval.lean`, multi-orbit Schwarzschild precession & Shapiro gravitational time-delay, Rust 10-shard dataset exporter (stated a rate and full Python token parity, withdrawn, W7), 4-thread INT8 C++23 runtime (stated tokens per second, withdrawn, W14), Phase 7 64.82M prover notebook (withdrawn, W22), `2.30 MB` Linux release bundle (stated self-contained, withdrawn, W25), and 20-page camera-ready **Paper v0.7.0 PDF**.

### Added
- **13-Theorem `Interval.lean`, Multi-Orbit GR Precession & Shapiro Delay, and Rust 10-Shard Exporter ([#57](https://github.com/DuhItzAniket/Cartesian/pull/57), `0f6e317`):**
  - Added 8 zero-`sorry` theorems to `engines/axioma/Axioma/Interval.lean` (`subbox_mem`, `subbox_excludes_zero`, `sq_nonneg_lo`, `sq_sound`, `abs_nonneg_lo`, `abs_sound`, `min_sound`, `max_sound`).
  - Added multi-orbit Schwarzschild precession (`1.92%` away from the 1PN formula at `a=250M`, which is the error of the formula, W11; spread `2.57e-12 rad`, norm drift `8.22e-14`) and Shapiro gravitational time-delay (`17.81M / 14.49M / 11.52M` for `b=25,50,100M`) in `engines/spissitude/`.
  - Added `--shards K --out-dir` to `cartesian-cli export-dataset` (`100k` records across 10 shards; stated a rate and Python parity, withdrawn, W7) and `benchmarks/results/wave15_formal_gr_sharding_bench.json`.
- **4-Thread `std::thread` INT8 C++23 Runtime, 64.82M Prover Colab & Standalone Workstation Packager ([#58](https://github.com/DuhItzAniket/Cartesian/pull/58), `4d81950`):**
  - Added portable `std::thread` `RowThreadPool` in `engines/implicate-rt/` for INT8 KV-cache decoding with the same logits for 1 and 4 threads: `226.35 ms` on 35.28M `cartesia_v2_l4.ctsn` and `280.16 ms` on 46.29M `cartesia_physics_45m_l4.ctsn`, plus 4T `B=3` beam in `497.97 ms` / `555.14 ms`. Stated speed-up factors and tokens per second (withdrawn, W14). These decodes ignored the image encoder, and the pool could run a row twice or not at all.
  - Added Phase 7 `research-ai/configs/implicate_v2_prover_65m.yaml` (`64,815,360` params) and `07_l4_implicate_v2_prover_65m.ipynb` (Drive `1W2ehrBRTSr8Y57bB2BLxT1pUQvvLAesc`). Never trained; removed (W22).
  - Added `scripts/package_workstation.sh` packaging `2.30 MB` `cartesian-workstation-v0.7.0-linux-x86_64.tar.gz` (checksums, 4 REST endpoints answering; stated self-contained, withdrawn, W25; Drive `1lwgo1lsOp1ax7tUAzAABIy6fPdi_H2ny`) and `benchmarks/results/wave15_mt_int8_workstation_bench.json`.
- **Paper `v0.7.0` Compiled 20-Page PDF, arXiv Bundle & Final Release Polish (Wave 15C, PR #59):**
  - Refreshed Figures 7 & 8 (`paper/figures/{fig7,fig8}.svg`), updated `paper/cartesian_paper.tex`, `paper/build_pdf.sh`, and `scripts/reproduce_paper.sh`, compiled 20-page `cartesian_paper.pdf` (Drive `1WgdFusEoZ1ms_SDtEfHssST03NvjVYMf`) + `cartesian_arxiv_v070.tar.gz` (Drive `18yXD43P42Fx_mRgfqUpQNWBufmsEUxuQ`), and synchronized `README.md`, `ROADMAP.md`, `docs/RESEARCH_LOG.md`, and `paper/ARTIFACT_CHECKLIST.md`.

---

## [0.6.0-alpha] — 2026-12-25

> Correction of 27 December 2026. This entry is kept as a record. Statements in it are withdrawn or corrected by W14 to W16 (runtime factors, memory, parity), W17 to W19 (the evaluation of the 46M model is not held out and shows no discovery of laws), W20 and W21 (constant refinement). See [Withdrawn and corrected statements](#withdrawn-and-corrected-statements). Numbers in this entry describe the programs of that date.

Sixth alpha milestone completing Wave 14 (`#56`) and **Phase 6 (`#14`, 46.29M `Implicate-v1` Physics & Multi-Task Discovery)** alongside the updated 19-page camera-ready **Paper v0.6.0 PDF** and arXiv bundle.

### Added
- **Completed 46.29M Phase 6 Physics & Multi-Task Discovery L4 Run (`l4_implicate_physics_45m`, [#56](https://github.com/DuhItzAniket/Cartesian/pull/56), `b4b38ef`):**
  - Added `benchmarks/results/l4_physics_45m_{snapshot,eval_report,neural_lm_ablation,rt_bench}.json`: full 50-checkpoint trajectory (`46,286,336` params, `best_val_loss = 0.3892` at step 24,500, `train_loss = 0.3659`, train–val gap `0.023`, `val tok_acc = 88.19%`, `100.0%` grammar validity).
  - Beam evaluation (`B=3, N=66`), stated as held out (withdrawn, W17): `100.0%` valid ASTs and `86.93%` overall token overlap, with 0 of 48 exact physical laws (W18) (`harmonic_oscillator 94.44%`, `nonlinear_pendulum 94.37%`, `pde_burgers 92.19%`, `anharmonic_oscillator 88.43%`, `pde_wave 81.82%`, `pde_heat 76.14%`, `implicit_2d 96.15%`); 64-sample Neural+LM raises close fits `43.75% -> 78.12%`, mostly on training records (W17). Stated factors of error reduction (withdrawn, W21) and `24/24` on SR-Bench for the model (withdrawn, W20).
  - Verified real 46.29M `cartesia_physics_45m_l4.ctsn` (229 tensors, 177.15 MB, SHA-256 `f5a42a61...`, Drive `1ntUd68suZtq0chzxE_WKgDzGDxuUXnLd`) in standalone C++23 `implicate-rt`, without its image encoder: computed weight size `177.14 -> 45.08 MB`, INT8 KV `553.62 ms`, `B=3` INT8 beam `861.84 ms`. Stated a memory reduction (withdrawn, W15) and speed-up factors (withdrawn, W14).
  - Refreshed Figures 5 & 7 (`paper/figures/{fig5,fig7}.svg`), updated `paper/cartesian_paper.tex` & `paper/build_pdf.sh`, built 19-page `cartesian_paper.pdf` (Drive `1GizGif5baMd-yyyWLzy8GmlGKPfMMqWZ`) + `cartesian_arxiv_v060.tar.gz` (Drive `1MhKreKCn0QvklMtQuFwDHUG38NhBcxC8`), and synchronized `README.md`, `ROADMAP.md`, `docs/RESEARCH_LOG.md`, and `paper/ARTIFACT_CHECKLIST.md`.

---

## [0.5.0-alpha] — 2026-12-25

> Correction of 27 December 2026. This entry is kept as a record. Statements in it are withdrawn or corrected by W1 (missed curves), W2 (affine savings), W7 (export rate), W9 (solver sweep), W20 (Feynman formulas), W22 and W23 (prover, proof factory), W24 (Studio server), W27 (bibliography). See [Withdrawn and corrected statements](#withdrawn-and-corrected-statements). Numbers in this entry describe the programs of that date.

Fifth alpha milestone completing Wave 13 (`#52`–`#55`), closing Milestones **M0–M4**, and delivering the compiled 20-page camera-ready **Paper v6 PDF** + arXiv source bundle: 46.29M Physics L4 Colab pipeline, `Implicit-1K` 2D suite, a sweep of 24 solver settings (stated as a PDEBench test, withdrawn, W9), AI Feynman-30 constant refinement (W20), Rust dataset exporter, Lean 4 rewrite-chain factory (W23), and workstation server (W24).

### Added
- **46.29M-Parameter Physics L4 Training Config & Colab Pipeline ([#52](https://github.com/DuhItzAniket/Cartesian/pull/52), `61c6be1`):** Added `research-ai/configs/implicate_v1_physics_45m.yaml` (`46,286,336` params, `d_model=512`, `disambiguate_tasks: true`) and `research-ai/notebooks/06_l4_implicate_physics_45m.ipynb` (Drive `1S9urZi9VUvpVNYZ9_ToztlMUBFhbODzs`).
- **`Implicit-1K`, Sweep of 24 Solver Settings & Rust Dataset Exporter ([#53](https://github.com/DuhItzAniket/Cartesian/pull/53), `95a8471`):** Added `bench_implicit1k.rs` (1,000 curves; stated that none was missed, withdrawn, W1; `-43.00%` undecided cells on the correlated family only, W2), `cartesian-cli export-dataset` (stated a rate, withdrawn, W7), `bench_pdebench_ood.cpp` (`Heat2D` `1,024.28 M/s`, `NS2D` `Re 5..200`, `Maxwell` `1.02e-14`), and `wave13_community_benchmarks.json`.
- **AI Feynman-30 SR, Live Lean 4 Proof-Tree Factory & Unified Studio Server ([#54](https://github.com/DuhItzAniket/Cartesian/pull/54), `5e04e89`):** Added `feynman_bench.py` (`30/30` clean and `30/30` with 1% noise from the known structure, W20), `lean_proof_factory.py` (`100/100` rewrite chains accepted by `axioma-check`; stated a rate, withdrawn, W23), `studio/server.py` (4 REST endpoints; stated as backed by Rust, C++23 and Lean, withdrawn, W24), and `wave13_feynman_prover_workstation.json`.
- **Figure 8, Camera-Ready Paper v6 PDF, arXiv Bundle & Reproducibility Driver ([#55](https://github.com/DuhItzAniket/Cartesian/pull/55), `8103da3`):**
  - Added `paper/figures/fig8_community_benchmarks_and_workstation.svg` (8/8 XML-valid SVGs) and `paper/build_pdf.sh` compiling the 20-page `cartesian_paper.pdf` (Drive `1WPSI2nsS4XaYMtwjPErVRPI6ww0i72J4`) + `cartesian_arxiv_v050.tar.gz` (Drive `11pNxUMOxj9I4iSfhxJ4bYFojJ3cntbAe`). Stated that all references resolve; five of them had wrong authors or titles (W27).
  - Upgraded `paper/cartesian_paper.tex` to Paper v6 (10 empirical tables, 8 vector figures), expanded `scripts/reproduce_paper.sh` across Wave 13 suites, and synchronized `README.md`, `ROADMAP.md`, `docs/RESEARCH_LOG.md`, and `paper/ARTIFACT_CHECKLIST.md`.

---

## [0.4.0-alpha] — 2026-12-25

> Correction of 27 December 2026. This entry is kept as a record. Statements in it are withdrawn or corrected by W2 (affine savings), W3 and W4 (rules and proofs), W9 (Navier-Stokes), W14 to W16 (runtime), W22 (prover), W26 (reproduction). See [Withdrawn and corrected statements](#withdrawn-and-corrected-statements). Numbers in this entry describe the programs of that date.

Fourth alpha milestone completing Wave 12 (`#49`–`#51`) and Paper v5: Lean 4 `Axioma/Symplectic.lean` & 28 verified rewrite rules (0 `sorry`s), Rust affine arithmetic (`-56.11%` width on six expressions, `-35.32%` evaluations on four curves, W2), C++23 2D incompressible Navier–Stokes solver (stated as spectral, withdrawn, W9), INT8 KV-cache (stated speed and memory factors, withdrawn, W14 and W15) & grammar-constrained beam search (`B=3`), replay of 24 hand-written Lean statements (stated as proof search with pass rates, withdrawn, W22), 6-Lab + Freehand Sketch Pad Studio, `scripts/reproduce_paper.sh`, and Figure 7.

### Added
- **Lean 4 `Symplectic.lean` (16 Theorems) & 28 Verified Rewrite Rules, Rust Affine Arithmetic, and 2D Navier–Stokes ([#49](https://github.com/DuhItzAniket/Cartesian/pull/49), `d728d88`):**
  - Added `engines/axioma/Axioma/Symplectic.lean` (16 zero-`sorry` theorems, stated as constructive, withdrawn, W4, proving multi-stage drift–kick & $n$-step Yoshida-4 symplectic 2-form invariance) and expanded `RewriteRules.lean` from 22 to 28 verified rules, six of them without a counterpart in Rust (W3).
  - Added zero-dependency affine arithmetic (`engines/abscissa/src/affine.rs`, `Tape::eval_affine`, `ordinate::certified_plot_2d_affine`, `bench_affine.rs`): `-56.11%` total width across 6 expressions (`x^2 - x` `-87.50%`) and `-35.32%` evals / `-42.12%` boundary cells across 4 implicit 2D curves.
  - Added `engines/applicate/include/cartesian/pde_ns2d.hpp` (2D periodic vorticity–streamfunction Navier–Stokes solver, stated as spectral, withdrawn, W9; checked on the Taylor–Green vortex, whose advection term is zero: `p = 1.9970`, enstrophy error `0.016%`, `max |∇·u| ≤ 1.05e-15`) and `benchmarks/results/wave12_affine_ns2d_bench.json`.
- **Native C++23 INT8 KV-Cache & Beam Search (`B=3`), Certificate Replay in Lean 4 & 6-Lab Studio ([#50](https://github.com/DuhItzAniket/Cartesian/pull/50), `6405171`):**
  - Added per-row symmetric INT8 KV-Cache GEMV (computed weight size `134.99 -> 34.47 MB`; `422.21 ms` per decode; stated speed and memory factors, withdrawn, W14 and W15) and native C++23 grammar-constrained beam search (`B=3` INT8 `653.36 ms`, `b1_eq_greedy = true`) in `engines/implicate-rt/`.
  - Added `research-ai/cartesian_ai/lean_prover_bench.py` (24 statements with hand-written candidate proofs + 6 false inputs, none of which was accepted; stated as a prover benchmark called MiniF2F-Cartesian with pass rates, withdrawn, W22) and `benchmarks/results/wave12_implicate_rt_prover_bench.json`.
  - Upgraded `studio/` with Lab 6 (4D Ana–Kata Polytope Slicer + Freehand Sketch Pad exporting `N=64` point clouds and `64×64` rasters in `CartesiaNet` JSON format; 105/105 DOM IDs matched).
- **Figure 7, Paper v5 & Single-Command Reproducibility Driver ([#51](https://github.com/DuhItzAniket/Cartesian/pull/51), `6c3a3db`):**
  - Added executable `scripts/reproduce_paper.sh` and `paper/figures/fig7_affine_ns2d_and_prover.svg` (7/7 XML-valid Okabe-Ito SVGs), upgraded `paper/cartesian_paper.tex` to Paper v5 (Theorem `thm:symplectic`, Table 9, Figure 7), and synchronized `README.md`, `ROADMAP.md`, `docs/RESEARCH_LOG.md`, and `paper/ARTIFACT_CHECKLIST.md`.

---

## [0.3.0-alpha] — 2026-12-25

> Correction of 27 December 2026. This entry is kept as a record. Statements in it are withdrawn or corrected by W4 (proofs), W6 (interval shader), W10 (rotations and slices), W14 and W16 (cache factor, parity), W17 (held-out evaluation), W20 and W21 (constant refinement), W29 (v2 against v1). See [Withdrawn and corrected statements](#withdrawn-and-corrected-statements). Numbers in this entry describe the programs of that date.

Third alpha milestone spanning Waves 7–11 (`#40`–`#48`): completed 3-point controlled 35.28M-parameter NVIDIA L4 scaling (`v0` 20k $\to$ `v1` 200k $\to$ `v2` 300k task-disambiguated), Neural+LM constant refinement ablations, native C++23 KV-cache (stated a factor, W14), Lean 4 `Axioma/Relativity.lean` (0 `sorry`s), 4D Ana–Kata polytope slicing, 2D Heat/Gray–Scott PDEs, branch-free interval WGSL codegen, `<TASK:SYMBOLIC_DIFF>` task disambiguation, and Paper v4 (6 figures, 8 empirical tables).

### Added
- **Completed 20k L4 Run, Regularized 200k Scaling Config & External Path Hotfix ([#40](https://github.com/DuhItzAniket/Cartesian/pull/40), `520d67a`; [#41](https://github.com/DuhItzAniket/Cartesian/pull/41), `510a22b`):** Completed 20,000-step `v0` L4 run (`best.pt val_loss=0.5602`), added `implicate_v1_l4_regularized.yaml` and `04_l4_v1_scale_200k.ipynb` (Drive `1LkSIJehNwfpSk_pjwLkr845Ty3zycvFg`), fixed Google Drive path handling in `eval_closed_loop.py`, and silenced `TransformerEncoder` nested-tensor warnings.
- **40-Checkpoint L4 Curve, Beam Evaluation (stated as held out, withdrawn, W17) & Native `.ctsn` Verification ([#42](https://github.com/DuhItzAniket/Cartesian/pull/42), `25ba041`):** Upgraded `l4_training_snapshot.json` to 40 real checkpoints (`35,275,776` params), added `l4_eval_report.json` (`100.0%` valid ASTs, `56.39%` overlap), and verified `cartesia_v0_l4.ctsn` (265 tensors, 135.01 MB, Drive `1TQEJqclanukbDHfkgsIvqs6K0yRoCaPY`) in C++23 `implicate-rt`.
- **Controlled 200k Regularized L4 Scaling Study (`l4_implicate_v1_200k`) ([#43](https://github.com/DuhItzAniket/Cartesian/pull/43), `3626e16`):** Cut `best_val_loss` `0.5602 -> 0.2959` (`-47.19%`), `final val_loss` `1.8094 -> 0.2997` (`-83.44%`), raised `val tok_acc` to `90.40%`, beam overlap to `85.90%`, and zero-LM exact match `11.0×` (`3.125% -> 34.375%`); verified `cartesia_v1_l4.ctsn` (Drive `1EeU1Tg8LIVC2CEE3iE07XIeqqlxlt8MB`) in C++23 `implicate-rt`.
- **Lean 4 `Relativity.lean`, 4D Ana–Kata Slicer, 2D Heat/Gray–Scott RD & Interval WGSL ([#44](https://github.com/DuhItzAniket/Cartesian/pull/44), `71eb174`):** Added 13 zero-`sorry` Lean 4 theorems in `Axioma/Relativity.lean`, `polytope4d.hpp` (Tesseract/16-Cell cross-section slicer; stated $\chi=2$ for every slice and a rotation drift, corrected in W10), `pde_rd2d.hpp` (2D Heat $O(\Delta x^2)$ order `2.0018`, `955.78 M cell-ups/s`; Gray–Scott RD `148.01 M cell-ups/s`), `Tape::emit_wgsl_interval` (branch-free `vec2<f32>` WGSL, 26/26 Rust tests), and `wave10_physics_geometry_bench.json`.
- **C++23 KV-Cache, Neural+LM Ablation & `v2` Task Disambiguation ([#45](https://github.com/DuhItzAniket/Cartesian/pull/45), `70deef3`):** Added Decoder KV-Cache & Encoder Cross-Attention Cache to `engines/implicate-rt/` (`969.44 ms` per decode with cache on 35.28M `cartesia_v1_l4.ctsn`; the zero logit difference compares two C++ paths, W16), `eval_neural_plus_lm.py` + `l4_v1_neural_lm_ablation.json` (`96.88%` skeleton match, close fits `73.44% -> 90.62%`, mostly on training records, W17; stated a factor of error reduction, withdrawn, W21), `<TASK:SYMBOLIC_DIFF>` alias preserving `vocab_size = 292`, `implicate_v2_l4_disambiguated.yaml`, and `05_l4_v2_disambiguated_300k.ipynb` (Drive `1tmrpXxj6FKZPDUN43thMw401FxC8G-wN`).
- **Figure 6, Paper v4 & PDE Rejection-Sampling Hotfix ([#46](https://github.com/DuhItzAniket/Cartesian/pull/46), `a37a56d`; [#47](https://github.com/DuhItzAniket/Cartesian/pull/47), `ba8e499`):** Added `paper/figures/fig6_neural_lm_and_kvcache.svg` (6/6 XML-valid SVGs), upgraded `paper/cartesian_paper.tex` to Paper v4 (Theorem `thm:relativity`, Table 8, Figure 6), and added 32-attempt rejection-sampling retry in `pde_data.py` plus Cell 3 failure log surfacing in `05_l4_v2_disambiguated_300k.ipynb`.
- **Completed 300k Task-Disambiguated L4 `v2` Run, KV-Cache & `<EOS>` Boundary Fix ([#48](https://github.com/DuhItzAniket/Cartesian/pull/48), `9a203b3`):**
  - Added `benchmarks/results/l4_v2_300k_{snapshot,neural_lm_ablation,kvcache_bench}.json`: `best/final val_loss = 0.2597` (`-53.65%` vs `v0`, `-12.23%` vs `v1`), `val tok_acc = 91.32%`, `<TASK:SYMBOLIC_DIFF>` boosting `symbolic_diff` zero-LM EM `56.25% -> 68.75% (+12.50 pp)` and raw HP `87.50% -> 93.75%`, `100.0%` post-LM on both `explicit_1d` and `symbolic_diff`, not held out (W17); stated a factor of error reduction (withdrawn, W21) and `24/24` on SR-Bench for the model (withdrawn, W20).
  - Verified Colab-exported `cartesia_v2_l4.ctsn` (265 tensors, 135.01 MB, SHA-256 `1f38c6ee...`, Drive `1DNL6XLnP85NjURsuCkIOOw0lcWdsilih`) live in C++23 `implicate-rt` (`979.27 ms` per decode with cache, `valid_ast = 1`; the zero logit difference compares two C++ paths, W16), and fixed `<EOS>` slot-reservation off-by-one in `engines/implicate-rt/src/implicate_rt.cpp`.

---

## [0.2.0-alpha] — 2026-12-24

> Correction of 27 December 2026. This entry is kept as a record. Statements in it are withdrawn or corrected by W4 (proofs) and W11 (comparison with post-Newtonian formulas). Kerr orbits were equatorial. See [Withdrawn and corrected statements](#withdrawn-and-corrected-statements). Numbers in this entry describe the programs of that date.

Second alpha milestone adding 2D TMz Maxwell Yee-FDTD electromagnetism, rotating Kerr black hole geodesics, holomorphic complex analysis and domain coloring, Lean 4 staggered Yee shadow Hamiltonian & Courant stability proofs, higher-order `diffN` theorems, Python `ctypes` C++23 FFI bridge, live NVIDIA L4 training telemetry, Studio Lab 5, and Paper v3 with 5 vector figures and 7 empirical tables.

### Added
- **Holomorphic Complex Analysis & Domain Coloring ([#32](https://github.com/DuhItzAniket/Cartesian/pull/32), `b262381`):** Added `engines/abscissa/src/complex.rs` (`Complex64`, `ComplexDual`, Cauchy–Riemann check, periodic-trapezoidal Argument Principle contour integration) and `engines/ordinate/src/complex_plot.rs` (2D domain coloring with zero/pole detection, 24/24 Rust workspace tests).
- **2D TMz Maxwell Yee-FDTD, Rotating Kerr Geodesics & Lean 4 Higher-Order `diffN` ([#33](https://github.com/DuhItzAniket/Cartesian/pull/33), `90e8379`):** Added `engines/applicate/include/cartesian/pde_maxwell2d.hpp` (PEC `TM_{11}` shadow drift `6.77e-15`, `231.81 M cell-ups/s`), `engines/spissitude/include/cartesian/kerr_geodesic.hpp` (exact `r_+`, `r_ph^±`, `r_ISCO^±`, frame-dragging capture asymmetry, 3PN Lense–Thirring `0.14%`), and algebraic linearity + iterated `AExpr.diffN` equivalence theorems in `Axioma/Calculus.lean`.
- **Python `ctypes` C++23 Bridge & Editorial Cleanup ([#34](https://github.com/DuhItzAniket/Cartesian/pull/34), `b88ca11`):** Added `research-ai/cartesian_ai/native_bridge.py` compiling and calling `Applicate`/`Spissitude` C-ABI symbols directly from Python (`dq = 7.34e-14` over 10k Yoshida-4 steps) and cleaned `research-ai/` and `studio/` documentation.
- **Upgraded Visual Plates & Technical Documentation Overhaul ([#35](https://github.com/DuhItzAniket/Cartesian/pull/35), `c6884ab`):** Added `docs/assets/{cartesian_banner, cartesian_axes_plate, cartesian_physics_plate}.jpg`, tightened `README.md`, `CITATION.cff`, `ROADMAP.md`, ADRs, and manuscript prose to strict systems-research tone.
- **Lean 4 Yee Shadow Hamiltonian Proof, Extended Benchmarks, Studio Lab 5 & Paper v3 ([#36](https://github.com/DuhItzAniket/Cartesian/pull/36), [#37](https://github.com/DuhItzAniket/Cartesian/pull/37), [#38](https://github.com/DuhItzAniket/Cartesian/pull/38), [#39](https://github.com/DuhItzAniket/Cartesian/pull/39), `7a9057d`):**
  - Added `engines/axioma/Axioma/YeeFDTD.lean` (0 `sorry`s) proving exact staggered Yee & Velocity-Verlet shadow Hamiltonian conservation, symplectic `det = 1`, and discrete Courant stability positivity (`h²·k ≤ 4 → H_shadow ≥ 0`).
  - Expanded `bench_physics.cpp` (`maxwell_yee_2d`, `kerr_geodesics`, `marching_tetrahedra_3d`) and `cartesian_bench.rs` (`benchmark_5_complex_and_diff_geom`).
  - Added `research-ai/cartesian_ai/pull_l4_results.py`, Studio Lab 4 Kerr spin slider (`a/M ∈ [-0.95, +0.95]`), Lab 5 Complex Domain Coloring (85/85 DOM IDs), and `paper/figures/fig5_l4_training_and_em_kerr.svg`.

---

## [0.1.0-alpha] — 2026-12-24

> Correction of 27 December 2026. This entry is kept as a record. Statements in it are withdrawn or corrected by W3 (e-graph), W4 (proofs), W12 (chaos), W16 (parity), W20 (regression problems), W28 (grammar mask), W30 (RK4 comparison). See [Withdrawn and corrected statements](#withdrawn-and-corrected-statements). Numbers in this entry describe the programs of that date.

Initial alpha release spanning **Genesis (`716ab06`) + Waves 1–5** across all six engines (`Abscissa`, `Ordinate`, `Applicate`, `Spissitude`, `Axioma`, `Implicate`), with 4/4 passing polyglot CI (`cpp23-physics`, `lean4-axioma`, `rust-polyglot`, `python-implicate`), zero `sorry`s in Lean 4, and reproducible empirical benchmark artifacts.

### Added

#### Genesis & Wave 1 — Polyglot Core, Roadmap, and CI
- **6-Axis Polyglot Foundation (`716ab06`):** Rust (`Abscissa`, `Ordinate`, `cartesian-cli`), C++23 (`Applicate`, `Spissitude`), Lean 4.37.1 (`Axioma`), and Python (`research-ai/`) linked via a compile-time checked 16-byte `#[repr(C)]` SSA tape C-ABI and `./scripts/verify_all.sh`.
- **Master Roadmap, Manifest, and 4-Language CI ([#19](https://github.com/DuhItzAniket/Cartesian/pull/19), `8aa4bd1`):** Added `ROADMAP.md` (5 Stages, 9 Phases), `docs/roadmap_manifest.json` (16 labels, 8 milestones, 18 issues), and `.github/workflows/ci.yml` with a check for `sorry` (incomplete, W4).
- **2D Symplectic Klein–Gordon PDE, Schwarzschild GR, and Lean 4 Symmetries ([#20](https://github.com/DuhItzAniket/Cartesian/pull/20), `6cfa6e2`):** Added `pde_wave2d.hpp` (shadow Hamiltonian drift `1.62e-14`), `gr_geodesic.hpp` + `spissitude_relativity_suite`, and zero-`sorry` Lean 4 proofs for discrete Liouville 2-form preservation, $n$-step time-reversal return, and 4D $P/T/PT$ Minkowski invariance in `Axioma/Physics.lean`.
- **Synthetic Data Factory, Resumable Trainer, Colab Notebook, and Browser Studio ([#21](https://github.com/DuhItzAniket/Cartesian/pull/21), `1f38cb2`):** Added `data_factory.py`, `train.py` (atomic 15-minute Drive checkpointing, `pretrained_weights: null`), `01_train_implicate_nano.ipynb` (Drive ID `1h7hYNTvfFtbe3TMBi-uHSgrwHOrhwini`), and zero-dependency 3-lab `studio/`.

#### Wave 2 — Empirical Benchmarks, Chaos, Native C++23 Inference Runtime, Lean 4 Multiplication, and Manuscript
- **Physics PDE Factory, `.ctsn` Exporter, and Grammar-Masking Ablation ([#22](https://github.com/DuhItzAniket/Cartesian/pull/22), `057d211`):** Added `pde_data.py` (6 verified PDE/Hamiltonian systems), `export_native.py` (`CTSNv001` binary format), `bench_ai.py` (`benchmarks/results/implicate_ablation.json`: grammar validity with random logits, W28; `2.59×` tokenizer compression), `02_train_implicate_physics_pde.ipynb` (Drive ID `1pSUi7-g9qWF5Nqb13flqmwJR7Nfy350-`), and 5,000-sample Drive dataset `math_symbolic_v0_5k` (`1-DsfpZvI4ItecrVz897HpPDK8Y0uyCon`).
- **Rust E-Graph / Fidget / LM Benchmark Harness and Fast Dataset Generator ([#24](https://github.com/DuhItzAniket/Cartesian/pull/24), `376f1ab`):** Added `engines/abscissa/src/dataset_gen.rs` (`44.6k` verified exprs/s) and `cartesian_bench.rs` (`benchmarks/results/rust_and_lean_benchmarks.json`: 12/12 Lean-verified E-graph certificates, `-26.28%` quadtree evals, `8.05×` Fidget leaf speedup, `10–35 µs` LM direct manipulation).
- **C++23 Physics Benchmarks, Hénon–Heiles Chaos, Native `implicate-rt`, and Lean 4 `IInterval.mul_sound` ([#23](https://github.com/DuhItzAniket/Cartesian/pull/23), `da1ff5d`):** Added `bench_physics.cpp` (`benchmarks/results/cpp_physics_benchmarks.json`: Yoshida-4 order `3.99999`, `40×` lower drift than RK4), `chaos.hpp` (Benettin exponents; stated a ratio of chaotic to regular orbits, withdrawn, W12), standalone C++23 `engines/implicate-rt/` (stated bit-exact cross-language parity, withdrawn, W16), and zero-`sorry` 4-corner `IInterval.mul_sound` in `Axioma/Interval.lean`.
- **ADRs, Research Log, and LaTeX Manuscript Draft ([#25](https://github.com/DuhItzAniket/Cartesian/pull/25), `468c506`):** Added `docs/ADRS/ADR-001`..`ADR-005`, `docs/RESEARCH_LOG.md`, `paper/cartesian_paper.tex`, `paper/references.bib` (31 entries), and `paper/ARTIFACT_CHECKLIST.md`.

#### Wave 3 — Formal AD $\equiv$ Symbolic Theorem, 3D Meshing, Differential Geometry, Vector Figures, and Closed-Loop SR-Bench
- **3D Implicit Marching Tetrahedra and Lean 4 `Axioma/Calculus.lean` ([#26](https://github.com/DuhItzAniket/Cartesian/pull/26), `bb024d8`):** Added `mesh_export.hpp` (watertight $\chi=2$ sphere & $\chi=0$ torus `.obj`/`.stl` meshes with exact dual-AD normals) and zero-`sorry` `Axioma/Calculus.lean` proving `dualEval_val_eq_eval`, `dualEval_der_eq_diff_eval`, and `diff_preserves_isPoly`.
- **`Cartesian-SR-Bench` Closed-Loop Suite and Studio Lab 4 ([#27](https://github.com/DuhItzAniket/Cartesian/pull/27), `094560e`):** Added 24-problem `benchmarks/cartesian_sr_bench.json` (Drive ID `1Mc9LZf1p2yf9ThfvxKamP3tAE3ZYNbZz`), `eval_closed_loop.py` (`benchmarks/results/closed_loop_eval.json`: 24/24 constants recovered from the known structure, stated as discovery, withdrawn, W20), and Studio Lab 4 (Schwarzschild null-geodesic raytracer & Hénon–Heiles Poincaré/MLE explorer).
- **Symbolic Differential Geometry, Integration with a Numerical Check, and Vector Figures ([#28](https://github.com/DuhItzAniket/Cartesian/pull/28), `4ce4a06`):** Added `engines/abscissa/src/diff_geom.rs` (First/Second Fundamental Forms, Gaussian/Mean curvature, `integrate_verified`) and `benchmarks/generate_figures.py` producing 4 XML-validated SVGs (`paper/figures/fig1..fig4*.svg`).
- **Paper v2 Figure Integration and Wave 3 Synchronization ([#29](https://github.com/DuhItzAniket/Cartesian/pull/29), `b8bd9a2`):** Embedded Figures 1–4, Theorem `thm:ad_equiv`, 3D meshing/differential-geometry results, and Table 6 in `paper/cartesian_paper.tex` and synced `ARTIFACT_CHECKLIST.md`, `RESEARCH_LOG.md`, and `ROADMAP.md`.

#### Wave 4 & Wave 5 — Documentation Suite, Visual Plates, L4 Colab Pipeline, and Technical Editorial Pass
- **NVIDIA L4 Colab Pipeline ([#30](https://github.com/DuhItzAniket/Cartesian/pull/30), `d80a37c`):** Added `implicate_v0_l4.yaml` and `03_l4_full_training_and_eval.ipynb` (Drive ID `1CXlX0rzQb65S-qw-wsc9jY3j_X_GTYBl`) covering Drive caching, `bf16` training, `Cartesian-SR-Bench` evaluation, and live `.ctsn` C++23 `implicate-rt` validation.
- **Repository Governance and Technical Visual Plates ([#31](https://github.com/DuhItzAniket/Cartesian/pull/31), `00db3c6` & Wave 5):** Added `docs/assets/{cartesian_banner, cartesian_axes_plate, cartesian_physics_plate}.jpg`, `LICENSE` (MIT), `CITATION.cff` (CFF 1.2.0), `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `CHANGELOG.md`, `.github/` templates, and completed a repository-wide technical editorial pass.
