# Handoff

State of 27 December 2026, for whoever continues the work. Details are in [ROADMAP.md](ROADMAP.md) (state of every deliverable and gate), [CHANGELOG.md](CHANGELOG.md) (changes and withdrawn statements) and [docs/RESEARCH_LOG.md](docs/RESEARCH_LOG.md) (questions, methods, results).

## 1. Situation in short

- The review of `v0.7.0-alpha` found 87 faults, all reproduced. They are repaired with tests, apart from the open items below. The work is on the branch `review-and-prover` and reaches `main` by a pull request that the owner merges. The README, paper and PDF of `v0.7.0-alpha` (`20a6c0b`) contain statements that do not hold. Do not cite, submit or announce that version.
- The results that `scripts/reproduce_paper.sh --with-models` makes were measured again on an idle machine on 27 December 2026. Texts, ledger and figures refer to these values.
- The registered prover experiment has been run once. Within 256 steps the network proves <!--claim prover.c_defs.256.neural-->62.1 %<!--/claim--> of 240 theorems about unseen functions, the best of five simple policies <!--claim prover.c_defs.256.freq_size-->59.2 %<!--/claim-->, a linear model <!--claim prover.c_defs.256.linear-->63.3 %<!--/claim-->. Gates G0 to G3b passed. G4 (benefit of the goal), G5 (better than the linear model) and G6 (better at equal time) failed.
- No released model has a held-out score. No model has been trained at full size on correct data. On laws of known structure the small models trained so far do no better than a closed list of these structures without a network.

## 2. What is done

| Part | State | Check |
|---|---|---|
| Rust engines | outward rounding, equality saturation with an e-graph, exact certificates, new exporter | `cargo test --workspace --locked` |
| C++ engines | corrected propagator, photon capture, slices, meshes; runtime with image encoder | `ctest --test-dir build --output-on-failure` (12 suites) |
| Lean library | general fields, rounding, Killing theorems, strict checker | `scripts/verify_lean.sh` |
| Python | identifiable corpora, leak-free split, held-out evaluation, corrected beam search, baselines | `python3 -m unittest discover -s research-ai/tests -t research-ai` |
| Prover | search, proof server, final check, registered experiment | the same command with `-p 'test_prover_*.py'` and `CARTESIAN_REQUIRE_LEAN=1` |
| Studio and archive | page connected to the server, every result labelled with the engine that computed it, reproducible archive | `python3 studio/server.py --self-test --require-rust-eval` |
| Publication | ledger, provenance, comparison of regenerated values | `python3 scripts/check_claims.py --strict-text` |

## 3. Next steps, in this order

1. **Merge the pull request** (owner). Before it, `scripts/verify_all.sh` and all CI jobs have to pass on the last commit. The job `reproduce-models` runs only on request: start the workflow by hand on the branch. It takes about 30 minutes.
2. **Correct the tracker.** 17 of 18 issues and 7 of 8 milestones are closed, although most have unmet gates. `docs/roadmap_manifest.json` holds a corrected text for each.
3. **Colab notebooks 00, 09, 10 and 08,** in this order, by the owner (section 4).
4. **A new registered prover experiment on external problems.** The network led the linear model on 70 external problems (<!--claim prover.d_tip.256.neural-->73 %<!--/claim--> against <!--claim prover.d_tip.256.linear-->66 %<!--/claim-->), but this was one uncorrected comparison among several. Before anything is trained, fix one primary comparison (network against linear model), choose problems that have not been searched, for example other parts of the TIP collection, compute how many are needed to see a difference of this size, and register all of it in a new directory (`--root`). Do not use `benchmarks/prover_v1` again.
5. **Port the corrected beam search** (`structure_beam` and the selection rule in `reranking.py`) to `train.py` and `engines/implicate-rt`, with a parity test against Python.
6. **Paper.** Compare every reference with its original and build the PDF with `paper/build_pdf.sh`. It needs `pdflatex`, `bibtex`, `rsvg-convert` and `pdfinfo`.
7. **Smaller items.** Add `bench_direct_manipulation` to the publication run, so that the gate of 2 ms per iteration at 16 parameters is decided. Compare the regression models with an external method, for example PySR.

## 4. Colab runs by the owner

All notebooks clone the branch `main` from GitHub, which needs no password. They work only after step 1 of section 3. Open them from the repository, not from the older copies on Drive.

| Step | Notebook in `research-ai/notebooks` | Runtime | Must be on Drive | Result |
|---|---|---|---|---|
| a | `00_cartesian_colab_bootstrap.ipynb` | any | nothing | confirms that mounting, generators, trainer and runtime work |
| b | `09_rescore_released_checkpoints.ipynb` | GPU for decoding | `runs/l4_implicate_v1`, `runs/l4_implicate_v1_200k`, `runs/l4_implicate_v2_300k`, `runs/l4_implicate_physics_45m`, each with `checkpoints/best.pt` | one report per model in `benchmarks/rescored/` |
| c | `10_l4_physics_identifiable_v3.ipynb` | L4 | nothing; corpora are generated on Drive | `runs/implicate_v3_main/verdict.json` with seven gates |
| d | `08_l4_inductive_prover.ipynb` | L4 | nothing | `runs/prover_l4/report.json` |

Steps for each notebook: open it, choose the runtime under *Runtime, Change runtime type*, run all cells, and allow access to Drive. After a disconnect, run all cells again; finished parts are skipped.

- **b** first. It needs no training and gives the first held-out scores of the released models. The second code cell prints an estimate of the time, and the next one lists which checkpoints were found.
- **c** trains 50,000 steps. Estimate: 160 minutes on an L4 per arm. Start with the arm `main` alone (the default). The variable `CARTESIAN_ARMS` adds ablations.
- **d** last. The CPU experiment gives no reason to expect that a larger network beats the linear model on theorems of the generator, so the linear model has to stand beside every result. The notebook registers its own tiers in the run folder; its external tier consists of the same 70 problems. Proof search uses CPU cores, so the preparation of data may take longer than the training.
- For **b**, the four checkpoints were on Drive on 27 December, at the paths in the table.
- Send back the JSON files named in the last column. They go into `benchmarks/results` with an entry in the ledger. Do not edit them.

Details of the folders are in [docs/DRIVE_VAULT.md](docs/DRIVE_VAULT.md).

## 5. Traps

**Git and CI**
- The repository uses the SHA-256 object format. The checkout steps in `.github/workflows/ci.yml` use `git init --object-format=sha256`. Do not replace them by the standard checkout action.
- A new file in `benchmarks/results` needs an entry in `scripts/compare_results.py`, a generator and a claim in `benchmarks/claims.json`. Otherwise the tests fail.
- If a program renames a field, change the path in the ledger and in `benchmarks/generate_figures.py`.

**Results**
- Keep the machine idle during the whole publication run. The load is checked before the build and before the benchmarks, not during them.
- Times of different runs must not be divided by each other. The withdrawn speed factors arose in this way.
- `reproduce_paper.sh --update` without `--skip-verify` runs all tests first. The comparison of texts and ledger comes last, after the replacement.
- `scripts/check_claims.py --strict-text` fails after every publication until the quoted numbers are corrected. It does not see sentences that depend on a number, sums without a marker, and numbers in the manifest of issues. Search for them by hand.
- The Rust and C++ benchmark programs save their measurements only to a path given on the command line.

**Models**
- The folder `runs/l4_implicate_v1` contains model **v0**.
- Do not train on `pde_data.py` corpora or on implicit-curve shards of the old Rust exporter.
- Quote the closed-list baseline (`training_structures_ic`) wherever the network is compared with regression on known structures.
- Two trainings of the same small configuration recovered <!--claim cpu_ref.composite.structures.recombined.physics-->48<!--/claim--> and <!--claim cpu_ref.composite_repeat.structures.recombined.physics-->60 of 80<!--/claim--> records. A single run does not support a small difference.
- Selection files written before 27 December are refused; run `reranking.py` again.
- Bit-identical resume holds for the same hardware, software and thread count only. On a loaded machine one thread was faster than two.
- `train.py` appends every evaluation to `metrics.jsonl` in the run folder. Read it with `read_metrics` in `metrics_log.py`, not line by line: after a return to an older checkpoint the file still holds the abandoned steps. `run_state.json` keeps only the last measurements.
- `eval_closed_loop.py` without `--out` overwrites `benchmarks/results/closed_loop_eval.json`.

**Prover**
- Notebook 08 writes the commit of its first session to `runs/prover_l4/commit.txt` and uses it from then on. For a new experiment choose a new run folder.
- The test in `benchmarks/prover_v1` has been run. A second run is refused without `--repeat-test`, because it adds a line to `test_runs.jsonl` and overwrites `prover_cpu_1m.json`. For a check of the corpus use `--until data`.
- `benchmarks/prover_v1/prereg.json`, `frozen/`, `MANIFEST.sha256` and `counterexamples.json` must not change, not even in white space. The commit of the registration is found from the history of `prereg.json`.
- Name the three failed gates wherever the result is mentioned, and the linear model beside every rate of the network. The linear model is not a neural network, so the sentence that the network is better than the methods without a neural network is false.
- Do not compare rates at 256 steps with rates at 4 seconds, and do not write that the network understands definitions.
- An early trial run with seed 0 touched four of the external problems (`DEVIATIONS.md`, D11). Choose seeds and problems for a new experiment that no trial has used.

**Lean**
- `scripts/verify_lean.sh --self-test` rebuilds the library many times and takes minutes.
- Rewrites that produce a literal exponent cannot be certified; the program reports this.

## 6. Commands

```bash
scripts/verify_all.sh                                   # everything: C++, Lean, Rust, Python, Studio, tools
scripts/reproduce_paper.sh --skip-verify --out DIR      # regenerate and compare; changes nothing in the tree
python3 scripts/check_claims.py --list                  # ledger of published numbers
scripts/package_workstation.sh --version NAME           # Linux archive in build/dist
scripts/smoke_test_bundle.sh ARCHIVE                    # test the archive with the source tree hidden
python3 studio/server.py --ctsn MODEL                   # Studio with a model for sketches
build/engines/implicate-rt/test_implicate_rt --bench-factors MODEL --threads 4
```

Tools: Rust stable, Lean 4.37.1 through elan, CMake with a C++23 compiler, Python 3.10 or later, Node.js. Tests that need NumPy or PyTorch are skipped without them.

## 7. Rules for texts and commits

- Numbers come from the ledger and carry a marker, for example `<!--claim curves.zeros-->41,320<!--/claim-->` in Markdown and `\claim{curves.zeros}{41,320}` in LaTeX. Respect the caveat of the entry.
- Never write "proved", "guaranteed" or "first" without the exact scope. Report a failed gate in the same tone as a met one.
- Plain English, no advertising words, no emojis, no exclamation marks.
- Lean without `sorry` or additional axioms; Rust workspace without external crates.
- Weights, data, archives, PDF and LaTeX build files stay out of git.
- One subject per pull request; run `scripts/verify_all.sh` before.
