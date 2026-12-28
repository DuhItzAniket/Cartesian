# Artifact checklist

This file maps every table, figure and formal statement of `cartesian_paper.tex` to the command that produces it, the expected output and a rough duration. [docs/REPRODUCIBILITY.md](../docs/REPRODUCIBILITY.md) explains the tools and the comparison rules in more detail.

Run all commands from the root of the repository. Durations are rounded values for a machine with four cores (Intel Xeon, 2.1 GHz), most of them from the published run of 27 December 2026; `benchmarks/results/PROVENANCE.json` describes the machine. Marked numbers in this file are checked against `benchmarks/claims.json`.

## 1. Requirements

| Tool | Version | Needed for |
|---|---|---|
| Rust, cargo | current stable, edition 2024 | `Abscissa`, `Ordinate`, the command-line programs |
| CMake and a C++23 compiler | GCC 13 or clang 18 | `Applicate`, `Spissitude`, `implicate-rt` |
| elan | installs Lean 4.37.1 from `engines/axioma/lean-toolchain` | `Axioma`, certificate checks |
| Python | 3.10 or later, standard library | tools, tests, baselines without a network |
| Node.js | 22 was used | Studio tests |
| NumPy | any recent version | for `scripts/reproduce_paper.sh` |
| PyTorch | CPU build suffices | for `--with-models` and the inductive prover |
| pdflatex, bibtex, rsvg-convert, pdfinfo | TeX Live 2023 was used | only for the PDF |

Tested on Linux, x86-64. A GPU is needed only for the notebooks in `research-ai/notebooks`.

## 2. One command

```bash
scripts/reproduce_paper.sh
```

This builds all engines, runs all tests, runs the benchmarks again, compares the output with `benchmarks/results`, checks the ledger, and redraws the figures. The last line is

```text
PASS: all tests passed and every compared result was reproduced.
```

and the exit status is 0. On a difference the script lists the fields, ends with a line that starts with `FAIL`, and exits with status 1. It leaves the source tree unchanged. Expect about half an hour, including the first build.

| Option | Effect |
|---|---|
| `--skip-verify` | build without running the test suites; a few minutes after the first build |
| `--out DIR` | keep the generated files and `PROVENANCE.json` in the empty directory `DIR` |
| `--with-models` | add the parts that need PyTorch: training and evaluation of the small model, baselines for the released physics model, parity of the runtime. In the published run all benchmarks took 26 minutes on four idle cores, in addition to the build and the tests |
| `--update` | replace the published results, the ledger and the figures; see section 8 |

`TORCH_PYTHON` names the interpreter with NumPy and PyTorch. `VAULT_ROOT` names a directory that keeps data sets and the trained small model between runs.

To run the tests alone:

```bash
scripts/verify_all.sh       # last line: PASS: all engines built and all test suites passed.
```

## 3. Formal statements

```bash
scripts/verify_lean.sh
```

Expected output, a few minutes including the first build:

```text
  ok    sources  21 Lean files contain no forbidden token
  ok    build    Build completed successfully (... jobs).
  ok    kernel   19 modules replayed
  ok    axioms   AXIOM_AUDIT_OK: 222 theorems in the sources ...; 23 use no axiom, 191 use Classical.choice; ...
  ok    checker  OK
Lean verification passed.
```

The counts change if modules are added. `scripts/verify_lean.sh --self-test` injects 16 defects into a temporary copy and requires that each is found; it builds the library many times and takes several minutes.

The table in the appendix of the paper names the Lean declaration for every theorem. The three numbered theorems are:

| Paper | File in `engines/axioma/Axioma` | Declaration |
|---|---|---|
| Soundness of the checker | `CertChecker.lean` | `verifyChain_sound`, `verifyChain_sound_partial` |
| Pruning after simplification | `IntervalEval.lean` | `certified_prune_sound` |
| Discrete energy and Courant bound | `YeeFDTD.lean` | `yeeStep_n_preserves_shadowH`, `yeeShadowH_nonneg_of_courant`, `yeeStep_n_bounded`, `yeeCourant_sharp` |

All of them concern exact arithmetic. The proposition on zero exclusion in the plotter is not proved in Lean. It rests on the assumption stated with it and on the tests in section 5.

## 4. Build for single experiments

```bash
cargo build --release --workspace --locked
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DCARTESIAN_BUILD_TESTS=ON
cmake --build build -j
(cd engines/axioma && lake build)
```

## 5. Tables and figures

`OUT.json` stands for any file name. The Rust and C++ programs save a result only if they are given a path.

| Paper | Command | Expected | Duration |
|---|---|---|---|
| Table 2, Figure 1 (simplification, tape length) | `target/release/cartesian_bench OUT.json` | <!--claim egraph.lean_accepted-->12/12<!--/claim--> and <!--claim egraph.random.lean_accepted-->180/180<!--/claim--> certificates accepted; interval evaluations <!--claim egraph.quadtree_evals.before-->11,216<!--/claim--> before, <!--claim egraph.quadtree_evals.after-->8,268<!--/claim--> after; `median_lean_replay_ms` below 5 | seconds |
| Certificates, section 6.1 | `target/release/cartesian-cli fuzz-certificates --json OUT.json` | valid <!--claim fuzz.valid_accepted-->10,000/10,000<!--/claim-->, altered <!--claim fuzz.mutants_accepted-->0/10,000<!--/claim-->, `"passed": true` | seconds |
| Table 3, Figure 2b (curves) | `target/release/bench_implicit1k OUT.json` | missed zeros <!--claim curves.zeros_missed.interval-->0/41,320<!--/claim--> and <!--claim curves.zeros_missed.affine-->0/41,320<!--/claim-->; tiles <!--claim affine.curves.interval_tiles-->620,924<!--/claim--> with intervals, <!--claim affine.curves.tiles-->527,276<!--/claim--> combined plus <!--claim affine.curves.extra-->301,226<!--/claim--> affine evaluations | 10 s |
| Figure 2a (enclosure widths) | `target/release/bench_affine OUT.json` | total width <!--claim affine.box.interval_width-->43.59<!--/claim--> and <!--claim affine.box.affine_width-->19.13<!--/claim--> | under a second |
| Agreement of Rust and C++ | `cargo test --release -p cartesian-cli --test parity` | 3 tests pass | under a minute after the build |
| Enclosures against multiple precision, library error | `cargo test --release -p ordinate --test enclosure -- --nocapture` | 9 tests pass; largest library error 0.510 units in the last place | under a minute after the build |
| Fitting with 16 parameters | `target/release/bench_direct_manipulation` | 22 and 62 iterations; also prints the time per iteration, which is not part of the published results | seconds |
| Figure 3 (pendulum), parts of Table 4 and Figure 5 | `build/engines/applicate/bench_physics OUT.json` | slopes <!--claim pendulum.verlet.order-->2.000<!--/claim-->, <!--claim pendulum.yoshida4.order-->4.000<!--/claim--> and, for RK4, <!--claim pendulum.rk4.order-->5.94<!--/claim--> | seconds |
| Runs of a million steps, norm of the wave function | `build/engines/applicate/bench_applicate_gates OUT.json` | energy errors below 1e-10 except for the double pendulum at order 4 (<!--claim energy_gate.double_pendulum_gl4-->2e-9<!--/claim-->); tape instructions per second on the published machine at least <!--claim tape_vm.gate.kepler.scalar-->4.3e8<!--/claim-->, in batches of eight at least <!--claim tape_vm.gate.double_pendulum.batch8-->1.1e9<!--/claim--> | under a minute |
| Table 4 (heat), rotations | `build/engines/applicate/bench_wave10 OUT.json` | order <!--claim heat.order.32_64-->2.001<!--/claim-->; norm error <!--claim rotor4.composition.norm_error-->1.1e-15<!--/claim--> after 10,000 compositions | seconds |
| Table 4, Figure 2c (Navier-Stokes) | `build/engines/applicate/bench_wave12 OUT.json` | orders <!--claim navier_stokes.advection.order.32_64-->1.987<!--/claim--> and <!--claim navier_stokes.advection.order.64_128-->1.997<!--/claim--> with active advection | seconds |
| Table 4 (Schrödinger, Burgers, heat in 3D) | `ctest --test-dir build --output-on-failure` | 12 of 12 suites pass | about a minute |
| Figure 4a (24 solver settings) | `build/engines/applicate/bench_solver_sweep OUT.json` | largest error for heat <!--claim sweep.heat.l2-->6.3e-5<!--/claim--> | seconds |
| Table 5, Figure 5 (relativity, chaos) | `build/engines/spissitude/bench_wave15_gr OUT.json` | critical impact parameter off by <!--claim schwarzschild.critical_b.error-->1.7e-11<!--/claim--> M | seconds |
| Drift over 10,000 orbits | `build/engines/spissitude/test_spissitude_long_orbits 10000` | largest drift 5.3e-12 for the Schwarzschild orbits, 6.2e-11 for the Kerr orbit | about two minutes |
| Figure 4b (constants, structure given) | `python3 research-ai/cartesian_ai/eval_closed_loop.py --out OUT.json` and `python3 research-ai/cartesian_ai/feynman_bench.py --out OUT.json` | <!--claim refinement.sr_set.recovered-->24/24<!--/claim-->; <!--claim refinement.feynman.clean.recovered-->30/30<!--/claim--> and <!--claim refinement.feynman.noisy.recovered-->30/30<!--/claim--> | seconds |
| Figure 4c (search without a network) | `python3 research-ai/cartesian_ai/feynman_bench.py --mode search --out OUT.json` | <!--claim search.feynman.clean.found-->28/30<!--/claim--> without noise, <!--claim search.feynman.noisy.found-->25/30<!--/claim--> with 1 % noise | two minutes |
| Figure 6 (mask, tokens) | `python3 research-ai/cartesian_ai/bench_ai.py --out OUT.json` | <!--claim grammar.masked_valid-->100 %<!--/claim--> and <!--claim grammar.unmasked_valid-->0.05 %<!--/claim--> well formed | 10 s |
| Figure 2d (hand-written proofs) | `python3 research-ai/cartesian_ai/lean_prover_bench.py --out OUT.json` | <!--claim replay.first-->10/24<!--/claim--> and <!--claim replay.any-->22/24<!--/claim-->; false inputs accepted <!--claim replay.false_accepted-->0/6<!--/claim--> | seconds |
| All figures | `python3 benchmarks/generate_figures.py --out DIR` | ten SVG files and `captions.json` | seconds |

## 6. Neural symbolic regression

| Paper | Command | Expected | Duration |
|---|---|---|---|
| Table 6, Figure 8b (small model, held-out records) | `scripts/reproduce_paper.sh --skip-verify --with-models` | network <!--claim cpu_model.unseen_constants.model.recovered-->447/600<!--/claim-->, <!--claim cpu_model.unseen_skeleton.model.recovered-->0/200<!--/claim-->, <!--claim cpu_model.unseen_family.model.recovered-->0/160<!--/claim--> | 13 minutes for this model: data 2, training 5, evaluation 6 |
| Baselines in Figure 7b | included above; alone `python3 scripts/physics45m_baselines.py --vault-root VAULT --out OUT.json` | <!--claim baseline45m.in_training-->55/66<!--/claim--> records belong to the training split | six minutes, with the generation of a corpus of 200,000 records |
| Section 6.7 (runtime against PyTorch) | included above; alone `python3 research-ai/tests/test_native_parity.py --measure --train-steps 800 --prompts 1000 --decode 60` | largest difference <!--claim runtime.parity.fp32-->1.1e-5<!--/claim--> in FP32, <!--claim runtime.parity.int8-->0.35<!--/claim--> in INT8 | two minutes |
| Table 7 (selection, closed list) | the three commands below, after training as in [research-ai/README.md](../research-ai/README.md) | network with selection <!--claim cpu_ref.small.constants.selected.physics-->459/480<!--/claim-->, closed list <!--claim cpu_ref.small.constants.closed_list.physics-->461/480<!--/claim-->, recombined terms <!--claim cpu_ref.small.structures.recombined.physics-->27/80<!--/claim-->, regression without a network <!--claim cpu_ref.small.structures.library.physics-->54/80<!--/claim--> for the first seed; all counts are in `benchmarks/results/implicate_cpu_reference.json` and in the ledger under `cpu_ref`. `scripts/reproduce_paper.sh` does not repeat these trainings | each training 11 minutes or more on one core, evaluation in addition |
| Table 8, Figure 8a (released models on held-out targets) | `research-ai/notebooks/09_rescore_released_checkpoints.ipynb` for the network, then `closed_list.py` and `scripts/released_models_heldout.py`; the commands are in [docs/REPRODUCIBILITY.md, section 9](../docs/REPRODUCIBILITY.md#9-what-cannot-be-reproduced-here) | network with selection <!--claim released.v0.unseen.model_selected.overall.recovered-->514/543<!--/claim-->, <!--claim released.v1.unseen.model_selected.overall.recovered-->585/600<!--/claim-->, <!--claim released.v2.unseen.model_selected.overall.recovered-->585/600<!--/claim--> and <!--claim released.physics-45m.unseen.model_selected.overall.recovered-->580/588<!--/claim--> (v0, v1, v2, physics-45m); closed list <!--claim released.v0.unseen.closed_list.overall.recovered-->532<!--/claim-->, <!--claim released.v1.unseen.closed_list.overall.recovered-->577<!--/claim-->, <!--claim released.v2.unseen.closed_list.overall.recovered-->584<!--/claim--> and <!--claim released.physics-45m.unseen.closed_list.overall.recovered-->572<!--/claim-->; all counts in `benchmarks/results/released_models_heldout.json` and in the ledger under `released`. The network part needs the weights, which are not public | network 32 to 41 minutes per model on a T4 |
| Section 6.7 (runtime on the released weights) | the same notebook | largest difference <!--claim released.v0.parity.fp32-->5.0 × 10⁻⁵<!--/claim-->, <!--claim released.v1.parity.fp32-->3.4 × 10⁻⁴<!--/claim-->, <!--claim released.v2.parity.fp32-->3.3 × 10⁻⁴<!--/claim--> and <!--claim released.physics-45m.parity.fp32-->1.1 × 10⁻⁴<!--/claim--> in FP32, <!--claim released.v0.parity.int8-->0.76<!--/claim-->, <!--claim released.v1.parity.int8-->1.17<!--/claim-->, <!--claim released.v2.parity.int8-->2.41<!--/claim--> and <!--claim released.physics-45m.parity.int8-->1.11<!--/claim--> in INT8 | included |
| Tables 9 and 10, Figure 9 (registered run with 46 million parameters) | `research-ai/notebooks/10_l4_physics_identifiable_v3.ipynb` for training, network, registered baselines and verdict, then `trajectory_list.py`, `split_audit.py` and `scripts/implicate_v3_heldout.py`; the commands are in [docs/REPRODUCIBILITY.md, section 9](../docs/REPRODUCIBILITY.md#9-what-cannot-be-reproduced-here) | criteria G1, G2, G3, G5 and G6 met, G4 and G7 not met; known laws: network <!--claim v3.gate.g6.count-->2,297/2,440<!--/claim-->, registered list <!--claim v3.gate.g6.versus-->2,166<!--/claim-->, list with training frequencies <!--claim v3.known.list_prior.physics.recovered-->2,300<!--/claim--> (exploratory); new structures: <!--claim v3.gate.g7.count-->427<!--/claim--> against <!--claim v3.gate.g7.versus-->626/800<!--/claim--> | training <!--claim v3.training.minutes-->141<!--/claim--> minutes on an L4, the notebook about five hours in all |
| Table 11 (PySINDy and Operon, exploratory) | `external_baselines.py score` with `benchmarks/external_tools/protocol.json`, `external_diagnosis.py`, then `scripts/external_baselines_heldout.py`; the commands are in [docs/REPRODUCIBILITY.md, section 9](../docs/REPRODUCIBILITY.md#9-what-cannot-be-reproduced-here) | known structures: PySINDy <!--claim external.primary.pysindy-->2,207<!--/claim-->, network <!--claim external.primary.model_selected-->2,297 of 2,440<!--/claim-->; new structures: PySINDy <!--claim external.new_structure.pysindy.physics.recovered-->691 of 800<!--/claim--> | not measured; needs the pinned packages and the rows of the network |
| Section 6.7 (runtime on the weights of this run) | the same notebook | largest difference <!--claim v3.parity.fp32.max_abs_dlogit-->1.8 × 10⁻⁴<!--/claim--> in FP32, <!--claim v3.parity.int8.max_abs_dlogit-->2.7<!--/claim--> in INT8 | included |

```bash
python3 research-ai/cartesian_ai/train.py --config research-ai/configs/implicate_v3_cpu_small.yaml --run-name cpu_small --vault-root VAULT
python3 research-ai/cartesian_ai/reranking.py --checkpoint VAULT/runs/cpu_small/checkpoints/best.pt --vault-root VAULT --per-type 40 --out selection.json
python3 research-ai/cartesian_ai/evaluate.py --checkpoint VAULT/runs/cpu_small/checkpoints/best.pt --vault-root VAULT --selection selection.json --out report.json
```

The <!--claim cpu_model.unseen_constants.model.recovered_physics-->374 of 480<!--/claim--> physical records for the plain beam search are the sum of the `phys_*` rows of `implicate_cpu_small_eval.json`. The greedy decoding count, <!--claim cpu_ref.validation.greedy-->503 of 600<!--/claim--> validation records, is part of `selection.json`. In `report.json` the network with selection is called `model_selected`, the closed list `training_structures_ic`, the regression over the full library `sparse_regression_ic`, and the recombined terms `model_recombined`. The first hypothesis is called `model` and the combinations of training terms `training_terms_ic`. The table counts the physical systems only, whose record types begin with `phys_` in the group `by_sample_type`. The second seed needs a copy of the configuration with `seed: 2027`. The columns with composite laws use `research-ai/configs/implicate_v3_cpu_composite.yaml`; its first lines give the command for the additional data. Trained weights are bit-identical only on the same hardware, software and number of threads, so counts can differ by a few records.

## 7. Inductive prover (section 7: Tables 12 to 14, Figure 10)

The program is `research-ai/cartesian_ai/prover/`. It needs PyTorch and Lean. The registered protocol, the test theorems and their hashes are in `benchmarks/prover_v1/`, and the result is `benchmarks/results/prover_cpu_1m.json`. `scripts/reproduce_paper.sh` does not repeat this experiment, because its test is meant to be run once per registration. The program records every run and does not prevent a second one. The published run took about 100 minutes with four workers.

**Check the registered files**, seconds:

```bash
(cd benchmarks/prover_v1 && sha256sum -c --ignore-missing MANIFEST.sha256)
```

Expected: `OK` for the five files in `frozen/`. The other lines of the manifest belong to Lean files that are generated from them during the final check.

**Rebuild the corpus and the test tiers**, 28 minutes:

```bash
cd research-ai
python3 -m cartesian_ai.prover.pipeline --profile cpu --out RUN_DIR --until data
```

`RUN_DIR` is a new directory. The stage `data` ends with status 2 if a test tier differs from the registered one. Otherwise its log contains

```text
the tiers equal the registered ones in .../benchmarks/prover_v1
```

The training files have registered hashes as well, which the program does not compare. This command, run from the root of the repository, prints `True` if all of them agree:

```bash
python3 - RUN_DIR benchmarks/prover_v1 <<'PY'
import json, sys
run, registered = sys.argv[1:]
print(json.load(open(run + "/corpus/meta.json"))["sha256"] == json.load(open(registered + "/prereg.json"))["corpus_sha256"])
PY
```

In the registered corpus one training theory was left out, because Lean did not answer within its time limit. On another machine this can turn out differently, and then training files differ although the tiers agree.

**All stages at a tiny scale**, with a corpus and tiers of their own and without a claim. The continuous integration runs this:

```bash
cd research-ai
python3 -m cartesian_ai.prover.pipeline --profile ci --out CI_DIR
```

Expected: the last line is `== report finished in ...`, and `claim` in `CI_DIR/report.json` is `none (ci profile)`.

**Final check of proofs.** The stage `check` of a run sends every counted proof through the stages described in the paper. That these stages refuse forged proofs is tested by attacks:

```bash
python3 -m unittest discover -s research-ai/tests -t research-ai -p 'test_prover_cheating.py'
```

Expected: `OK`, after about two minutes. It needs the proof server, built by `lake build Prover axioma-prover` in `engines/axioma`; without it the tests are skipped.

**Repeat the whole experiment.** The command for the corpus with `--repeat-test` instead of `--until data` continues with training, tuning, test, check and report; without the option the test is refused, because it has been run. Use a copy of the repository: a complete run adds a line to `benchmarks/prover_v1/test_runs.jsonl` and replaces `benchmarks/results/prover_cpu_1m.json`. Such a run is a check of the published one and not a new test. Trained weights depend on hardware, software and number of threads, and the weights of the published run are not available, so counts of the network can differ. Counts within a number of steps should agree for the methods without a network.

Published result, on 240 theorems about functions that do not occur in training:

| Item | Value |
|---|---|
| Gates passed | G0 soundness, G1 leakage, G2 difficulty, G3a and G3b (more theorems than each of five simple search policies within 64 and 256 steps) |
| Gates failed | G4 (conditioning on the goal not shown to help), G5 (a linear model is as good), G6 (no gain at equal time) |
| Network, 64 and 256 steps | <!--claim prover.c_defs.64.neural-->56.2 %<!--/claim--> and <!--claim prover.c_defs.256.neural-->62.1 %<!--/claim--> |
| Linear model | <!--claim prover.c_defs.64.linear-->57.9 %<!--/claim--> and <!--claim prover.c_defs.256.linear-->63.3 %<!--/claim--> |
| Frequency and size, the best simple policy | <!--claim prover.c_defs.64.freq_size-->53.3 %<!--/claim--> and <!--claim prover.c_defs.256.freq_size-->59.2 %<!--/claim-->; the lead of the network is not confirmed by the McNemar test at 64 steps (p = <!--claim prover.c_defs.64.vs_freq_size.p-->0.11<!--/claim-->) |
| At 4 s, 100 theorems | network <!--claim prover.c_defs.4s.neural-->60 %<!--/claim-->, frequency and size <!--claim prover.c_defs.4s.freq_size-->61 %<!--/claim-->, linear model <!--claim prover.c_defs.4s.linear-->63 %<!--/claim--> |
| Proofs | <!--claim prover.proofs.counted-->3,306<!--/claim--> counted and <!--claim prover.proofs.accepted-->3,306<!--/claim--> accepted; false statements proved: <!--claim prover.false.solved-->0<!--/claim--> of <!--claim prover.false.items-->50<!--/claim--> |

| Stage of the published run | Minutes |
|---|---|
| calibrate, data | 2, 26 |
| train (three trainings), tune | 50, 8 |
| test, check, report | 10, 3, under 1 |

G0 to G2 are conditions for a valid and informative experiment. Of the five criteria on the performance of the network, two are met and three are not. On the external problems, a secondary tier without a gate, the network leads the linear model, and on new theorems about known functions it is behind; the paper reports both and treats neither as a finding.

Changes to the specification are listed as D1 to D22 in [DEVIATIONS.md](../research-ai/cartesian_ai/prover/DEVIATIONS.md).

## 8. Publishing new results

```bash
TORCH_PYTHON=python3 VAULT_ROOT=VAULT scripts/reproduce_paper.sh --with-models --update
```

This replaces `benchmarks/results`, `benchmarks/claims.json` and `paper/figures` by the results of one run and records commit, compilers, processor, load and checksums in `benchmarks/results/PROVENANCE.json`. Because timings are published as well, the script refuses to run with uncommitted changes or if other programs use more than a tenth of the processors. The script ends with a comparison of all texts with the new ledger and lists the quoted numbers that have to be changed. To repeat this check:

```bash
python3 scripts/check_claims.py --strict-text
```

## 9. The PDF

```bash
paper/build_pdf.sh --out-dir DIR
```

writes `cartesian_paper.pdf` and the source bundle `cartesian_arxiv_src.tar.gz` in less than a minute. `--figures DIR` takes the figures from another directory. The build fails if a citation, reference or figure is missing or a line is overfull by more than 5 pt. The text is set in Latin Modern if it is installed and in Times otherwise, so the number of pages varies.

**References.** On 28 December 2026 every entry of `references.bib` was compared with official records:

| Source | What was compared |
|---|---|
| Crossref | the entries that have a DOI there: authors, title, venue, volume, pages, year |
| arXiv | the entries with an arXiv number: authors, title, comment on the venue |
| Metadata of PMLR on GitHub, repository files, web search | most of the others |
| DBLP | nothing. Every request was answered by a check against automated access |

The comparison corrected the pages of one entry (TIP), completed missing pages, volumes and identifiers of six, and brought two notes up to date. Statements about the cited works were compared with abstracts, and for some works with the full text. Not checked against an original:

- The DOIs of Plantinga and Vegter and of Flatt et al. are not in Crossref and were confirmed only through search results for the libraries that issued them.
- Crossref has no year and an impossible page range (224 to 209) for Gauthier et al. (2023). The entry follows the page of the publisher as shown by a web search.
- The last page of Hénon and Heiles (79) is known only from other papers that cite it. Crossref gives the first page.
- Crossref gives the title of Duff's paper without the word "and" after "Arithmetic". The printed title page was not seen.
- For the ICLR papers and for SRBench no official page numbers were found, so the entries give none. The OpenReview addresses of SNIP and miniF2F and the address of the SRBench proceedings page were not opened.
- The year of the SciLean software is not stated in its repository.
- Several older papers and books were available only as abstracts, search excerpts or descriptions by others, among them Strang, Feit et al., Yoshida, and part 2 of Benettin et al. (1980).

## 10. What cannot be reproduced from the repository

| Result | Reason |
|---|---|
| Training curves in Figure 7a, evaluation of the 46-million model in Figure 7b | need the released weights or a GPU, and an earlier version of the code. The result files `benchmarks/results/l4_*.json` are the published ones |
| Scores of the network in Table 8 and Figure 8a, parity on the released weights | need the weights, which are in a private folder. The closed list and the nearest of all training records need NumPy only |
| Weights and network scores behind Tables 9 and 10 and Figure 9 | one registered training on a GPU, scored once; the weights are in a private folder. The three corpora, the baselines, the lists and the distances from training can be repeated with NumPy only. A new training is a new experiment and needs new test records |
| Network and list rows in Table 11 | as for Tables 9 and 10. The answers of PySINDy and Operon can be repeated without weights |
| Timings of the released models | written by an earlier runtime in separate sessions; the paper does not use them |
| Archive of version 0.7.0 | the present packaging script writes another list of files |
| Weights of the inductive prover | not published; the training can be repeated (section 7) |
| Speed factors and other times | depend on the machine; they are recorded but never compared |

The comparison step of `scripts/reproduce_paper.sh` prints the full list of values that are not regenerated. The configurations of all models set `pretrained_weights: null`. The storage locations of weights and data sets are listed in [docs/DRIVE_VAULT.md](../docs/DRIVE_VAULT.md); notebook `research-ai/notebooks/09_rescore_released_checkpoints.ipynb` scored the released weights on held-out records on 27 December 2026 (Table 8), and `research-ai/notebooks/10_l4_physics_identifiable_v3.ipynb` trained and scored the model of Tables 9 and 10 on the same day.
