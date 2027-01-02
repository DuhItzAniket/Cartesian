# Handoff

State of 2 January 2027, for whoever continues the work. Details are in [ROADMAP.md](ROADMAP.md) (state of every deliverable and gate), [CHANGELOG.md](CHANGELOG.md) (changes and withdrawn statements) and [docs/RESEARCH_LOG.md](docs/RESEARCH_LOG.md) (questions, methods, results).

## 1. Situation in short

- The review of `v0.7.0-alpha` found 87 faults, all reproduced. They are repaired with tests, apart from the open items below. The work was merged into `main` on 27 December 2026 (pull request #60, `df25abb`). The README, paper and PDF of `v0.7.0-alpha` (`20a6c0b`) contain statements that do not hold. Do not cite, submit or announce that version.
- The results that `scripts/reproduce_paper.sh --with-models` makes were measured again on an idle machine on 27 December 2026. Texts, ledger and figures refer to these values.
- The registered prover experiment has been run once. Within 256 steps the network proves <!--claim prover.c_defs.256.neural-->62.1 %<!--/claim--> of 240 theorems about unseen functions, the best of five simple policies <!--claim prover.c_defs.256.freq_size-->59.2 %<!--/claim-->, a linear model <!--claim prover.c_defs.256.linear-->63.3 %<!--/claim-->. Gates G0 to G3b passed. G4 (benefit of the goal), G5 (better than the linear model) and G6 (better at equal time) failed.
- The four released models have held-out scores since notebook 09 was run on 27 December 2026. On targets that do not occur in training, `model_selected` recovers <!--claim released.v0.unseen.model_selected.overall.recovered-->514/543<!--/claim-->, <!--claim released.v1.unseen.model_selected.overall.recovered-->585/600<!--/claim-->, <!--claim released.v2.unseen.model_selected.overall.recovered-->585/600<!--/claim--> and <!--claim released.physics-45m.unseen.model_selected.overall.recovered-->580/588<!--/claim--> laws (v0, v1, v2, physics-45m), and a closed list of the training structures without a network <!--claim released.v0.unseen.closed_list.overall.recovered-->532<!--/claim-->, <!--claim released.v1.unseen.closed_list.overall.recovered-->577<!--/claim-->, <!--claim released.v2.unseen.closed_list.overall.recovered-->584<!--/claim--> and <!--claim released.physics-45m.unseen.closed_list.overall.recovered-->572<!--/claim-->. v0 is worse than the list, the others do not differ significantly. All structures of these records are known from training. The C++ runtime agrees with PyTorch on the released weights in FP32, not in INT8.
- The model with 46 million parameters was trained on corrected data with notebook 10 on 27 December 2026 (`implicate_v3_physics_identifiable`, folder `implicate_v3_main`). Of seven gates registered before the training, G1, G2, G3, G5 and G6 are met. **G4 and G7 are not met:** the network names the withheld structure for <!--claim v3.gate.g4.count-->48 of 1,400<!--/claim--> records, and on laws of new structure regression over its terms recovers <!--claim v3.gate.g7.count-->427<!--/claim--> of 800 against <!--claim v3.gate.g7.versus-->626<!--/claim--> for regression over all training terms.
- G6, known laws against a closed list: <!--claim v3.gate.g6.count-->2,297<!--/claim--> against <!--claim v3.gate.g6.versus-->2,166 of 2,440<!--/claim-->. The lead comes from noisy trajectories of three systems. A list that also knows how often the structures occur in training, written after the scores had been seen, recovers <!--claim v3.known.list_prior.physics.recovered-->2,300<!--/claim-->. Quote both numbers together.
- The gate of the roadmap, exact laws at 1 % noise, is not met: G1 and G2 count laws after refitting, and before it <!--claim v3.known.model_selected.noise_0_01.exact-->0 of 600<!--/claim--> are exact.

## 2. What is done

| Part | State | Check |
|---|---|---|
| Rust engines | outward rounding, equality saturation with an e-graph, exact certificates, new exporter | `cargo test --workspace --locked` |
| C++ engines | corrected propagator, photon capture, slices, meshes; runtime with image encoder | `ctest --test-dir build --output-on-failure` (18 suites) |
| Lean library | general fields, rounding, Killing theorems, strict checker | `scripts/verify_lean.sh` |
| Python | identifiable corpora, leak-free split, held-out evaluation, corrected beam search, baselines | `python3 -m unittest discover -s research-ai/tests -t research-ai` |
| Prover | search, proof server, final check, registered experiment | the same command with `-p 'test_prover_*.py'` and `CARTESIAN_REQUIRE_LEAN=1` |
| Studio and archive | page connected to the server, every result labelled with the engine that computed it, reproducible archive | `python3 studio/server.py --self-test --require-rust-eval` |
| Publication | ledger, provenance, comparison of regenerated values | `python3 scripts/check_claims.py --strict-text` |

The application is in `app/` ([README](app/README.md), [plan](docs/APPLICATION_PLAN.md)). Its Graph view (phase 3 of the plan) replaced the first plain page, and the picture in space (phase 4b), runs and laws (parts of 4c and 5) stand beside it. The page was rebuilt on 1 and 2 January 2027 with far fewer words. Checks: `cargo test --locked`, `npm run check`, `npm run build:web`, `npm test` and `npm run test:browser` in that folder. The web version and the deb package for Linux were built and started. The builds for the other systems are made by the workflow `app.yml`. The first trial and the Graph view ran on a Windows laptop and an Android phone ([research log, entries 044 and 047](docs/RESEARCH_LOG.md)); the corrections after the second test and the picture in space have not been on a device yet.

## 3. Next steps, in this order

**Application, beside the list below.** (a) The workflow "Application" passed on all systems for the first trial build (run 52312143668). It starts with a pull request; a push alone does not start it, and "Run workflow" is offered only after the merge. No machine with an Apple processor was free, so the Apple jobs use Intel machines; there `app/scripts/intel-mac/xcodebuild` corrects the destination that Tauri asks for. Go back to Apple processors when machines are free. (b) The maintainer installs the Windows and Android builds of the Graph view, sends the text of the device check in the settings, and drags a plot on the phone: 14.5 % of the pictures of the first trial were late, and the correction was measured only with a slowed-down browser ([app/README.md](app/README.md#what-to-try)). The limits are in [section 5.1 of the plan](docs/APPLICATION_PLAN.md#51-trial-on-real-devices). (c) Let five people who have not seen it plot an equation of their own without help; this is the gate of phase 3. (d) Try saving and opening on Windows, macOS, Android and iOS: the commands use the same code everywhere, but only the dialogs of Linux were tried. (e) Poles such as those of `y = 1/x` stay undecided and are drawn as thin lines; a division that keeps both branches could exclude most of them. (f) One mathematics library for all systems ([section 5.2](docs/APPLICATION_PLAN.md#52-the-core)).

**Runs, laws and algebra** (branch `app-next`, local, nothing pushed): all of it is one application since 2 January 2027. Simulate and Data have their tabs, Simplify and Derivative open below an equation ([app/README.md](app/README.md#what-it-does); log entries 052 to 057; [state of the phases](docs/APPLICATION_PLAN.md#state-of-2-january-2027)). The WebAssembly module has to be built again after every change of an engine (`npm run wasm`); it is not in git. A law must never stand without its signs, since noise also comes back as a law. Next: (a) The workflow has not run with these parts; its new step gives 12 certificates to `axioma-check`. (b) Everything on real devices: nobody has seen the new page, runs, laws and steps on a phone, and no time was measured there. Firefox, WebKit, the native window with the new page and a real screen reader were not tried either. (c) Before the protocol of the hybrid method is registered: `hybrid_native.py` on the validation records, because `laws.cpp` got new functions; the records are not on the laptop. (d) Ask people what they make of the signs Measured and Preview, of "may miss", "Residuals" and "Closest"; nobody was asked. (e) Known and left: the first steps of a proof do not explain it, so only the first two and last two of a long one are shown; the plane has one scale, so a law whose x and y differ by powers of ten looks flat there; `y = log_a x` with a = 1 marks half of the plane as undecided.

**Shapes in space** (branch `app-space`): the C++ engines for surfaces and polytopes are part of the application, natively and as WebAssembly, and the application has a picture in space beside the plane ([app/README.md](app/README.md#space); log entry 049). It was tested in Chromium and as a Linux program without a graphics card. Next: run the workflow, install the builds on the laptop and the phone, and note whether the example "Surface with five holes" turns smoothly there, which nobody has seen yet. The corrections of the Graph view after the second test on devices (pull request 71, up to commit `18fdf0e`) are merged into this branch and hold in space as well (log entry 051 on the application). The workflow has not run with the C++ engines. After two reviews the picture says what it may miss at any size, ends surfaces at the edge of their domain, gives the right slices at the marks, and opens by itself for the first formula with z (log entry 050). Read first what could fail on Windows, macOS, Android and iOS: [ADR-010, section 5](docs/ADRS/ADR-010-cpp-engines-in-the-application.md). `npm run emscripten` is needed once before `npm run build:web`.

1. **Save the new weights and reports** (owner). `runs/implicate_v3_main/checkpoints/best.pt` has a copy in the folder `backups` of the same Drive since 28 December 2026. The weights and the reports beside them are still on Drive only, as far as is known. Copy them to a second place, together with the four older `best.pt` files. The four files of the post hoc analysis are in the vault ([docs/DRIVE_VAULT.md](docs/DRIVE_VAULT.md)).
2. **Notebooks and code after the runs.** The scores of notebooks 09 and 10 are published, and the verdict of notebook 10 is written, so `prereg.py`, `reranking.py`, `evaluate.py`, `scoring.py`, the generators and the trainer may change again. Notebooks on `main` carry no outputs (`research-ai/tests/test_notebooks.py` checks it). The executed copies of notebooks 00, 09 and 10 with their outputs are on the branch `review-and-prover`; save from Colab to that branch, not to `main`. The CI job `reproduce-models` runs only on request.
3. **Correct the tracker.** 17 of 18 issues and 7 of 8 milestones are closed, although most have unmet gates. `docs/roadmap_manifest.json` holds a corrected text for each.
4. **Learning.** Notebooks 00, 09 and 10 are done, 08 is open (owner, section 4). A further training of the physics model makes sense only with a new registration: new test records, at least two trainings, and `list_prior` as the primary comparison ([ROADMAP.md](ROADMAP.md#order-of-the-next-work)). Do not run notebook 10 again on the same folders, and do not tune anything on its test records.
   - **Hybrid method, next steps in this order.** (a) Owner: run the network on the exported validation inputs, [HYBRID_GPU_STEP.md](research-ai/HYBRID_GPU_STEP.md); the inputs and the text for the session on the laptop are ready. (b) Choose the weight of the proposals on the validation records with `hybrid_eval.py weigh`; 0 is allowed. (c) Owner: decide the open points of `benchmarks/hybrid/protocol_draft.json`, above all the primary comparison, whose largest possible gain is about 1.3 points; remove them; `hybrid_protocol.py register` writes the protocol with all checksums; commit it as `benchmarks/hybrid/protocol.json`. (d) Decode the new inputs, write the answers of all methods with `hybrid_protocol.py answer`, judge once. Method, rules, state file and new records must not change between (c) and (d). The records are outside git in two folders, `inputs` and `sealed`; store them in the vault apart from each other, send only `inputs` to a machine that answers, or write it again from the seed and compare the checksums.
5. **A new registered prover experiment on external problems.** The network led the linear model on 70 external problems (<!--claim prover.d_tip.256.neural-->73 %<!--/claim--> against <!--claim prover.d_tip.256.linear-->66 %<!--/claim-->), but this was one uncorrected comparison among several. Before anything is trained, fix one primary comparison (network against linear model), choose problems that have not been searched, for example other parts of the TIP collection, compute how many are needed to see a difference of this size, and register all of it in a new directory (`--root`). Do not use `benchmarks/prover_v1` again.
6. **Structure beam in C++.** `structure_beam` and the selection rule (`criterion`, `choose`) are in `engines/implicate-rt`, with parity tests against Python; `beam_decode` is unchanged. The Studio uses the new search by default (`--search structure`). `train.py` was left alone on purpose: training and scoring do not need it. `evaluate.py` uses `reranking.structure_beam` for `model_selected` and `model_recombined`. The token beam `beam_hypotheses` of `train.py` serves the row `model`, to which published results refer, and with `--beam-size` above 1 a progress metric that does not choose the checkpoint. Open: the same comparison on the released weights, a ledger entry for it, and the misfit, which exists in Python only.
7. **Paper.** On 28 December 2026 every reference was compared with Crossref and arXiv where a record exists, and the statements about other work and about our own results were reviewed. DBLP refused automated access, so nothing was checked there. What is still open is listed in [paper/ARTIFACT_CHECKLIST.md](paper/ARTIFACT_CHECKLIST.md#9-the-pdf). The PDF builds with `paper/build_pdf.sh`, which needs `pdflatex`, `bibtex`, `rsvg-convert` and `pdfinfo`. Before a submission to arXiv the abstract for the form has to be shortened: arXiv accepts at most 1,920 characters, and the abstract of the paper has more than 3,000.
8. **Smaller items.** Add `bench_direct_manipulation` to the publication run, so that the gate of 2 ms per iteration at 16 parameters is decided. Complete the comparison with external programs. PySINDy and Operon were run on the test records of notebook 10 on 28 December 2026 ([docs/RESULTS.md](docs/RESULTS.md#comparison-with-pysindy-and-operon)). Missing are PySR, whose Julia packages could not be downloaded, and a public benchmark. The rows of the comparison are in the vault ([docs/DRIVE_VAULT.md](docs/DRIVE_VAULT.md#the-comparison-with-pysindy-and-operon)).

## 4. Colab runs by the owner

All notebooks clone the branch `main` from GitHub, which needs no password. Open them from the repository, not from the older copies on Drive.

| Step | State | Notebook in `research-ai/notebooks` | Runtime | Must be on Drive | Result |
|---|---|---|---|---|---|
| a | done | `00_cartesian_colab_bootstrap.ipynb` | any | nothing | confirms that mounting, generators, trainer and runtime work |
| b | done | `09_rescore_released_checkpoints.ipynb` | GPU for decoding | `runs/l4_implicate_v1`, `runs/l4_implicate_v1_200k`, `runs/l4_implicate_v2_300k`, `runs/l4_implicate_physics_45m`, each with `checkpoints/best.pt` | one report per model in `benchmarks/rescored/` |
| c | done | `10_l4_physics_identifiable_v3.ipynb` | L4 | nothing; corpora are generated on Drive | `runs/implicate_v3_main/verdict.json` with seven gates |
| d | open | `08_l4_inductive_prover.ipynb` | L4 | nothing | `runs/prover_l4/report.json` |

Steps for each notebook: open it, choose the runtime under *Runtime, Change runtime type*, run all cells, and allow access to Drive. After a disconnect, run all cells again; finished parts are skipped.

- **a** and **b** were run on 27 December 2026 on a T4 with commit `df25abb`, without an error. The reports are on Drive in `benchmarks/rescored/`, the published summary is `benchmarks/results/released_models_heldout.json`. They need not be run again; an existing report is kept. **b** took 32 to 41 minutes per model.
- **c** was run on 27 December 2026 on an L4 with commit `df25abb` (both named in the output of the executed notebook): 50,000 steps in one session of <!--claim v3.training.minutes-->141<!--/claim--> minutes, only the arm `main`. The reports are in `runs/implicate_v3_main/`, the published summary is `benchmarks/results/implicate_v3_physics.json`. The ablations that the variable `CARTESIAN_ARMS` adds were not run.
- **d** last. The CPU experiment gives no reason to expect that a larger network beats the linear model on theorems of the generator, so the linear model has to stand beside every result. The notebook registers its own tiers in the run folder; its external tier consists of the same 70 problems. Proof search uses CPU cores, so the preparation of data may take longer than the training.
- Send back the JSON files named in the last column. They go into `benchmarks/results` with an entry in the ledger. Do not edit them.

Details of the folders are in [docs/DRIVE_VAULT.md](docs/DRIVE_VAULT.md).

## 5. Traps

**Git and CI**
- The repository uses the SHA-256 object format. The checkout steps in `.github/workflows/ci.yml` use `git init --object-format=sha256`. Do not replace them by the standard checkout action.
- A new file in `benchmarks/results` needs an entry in `scripts/compare_results.py`, a generator and a claim in `benchmarks/claims.json`. Otherwise the tests fail.
- If a program renames a field, change the path in the ledger and in `benchmarks/generate_figures.py`.

**Windows**
- The CMake files pass options of GCC and Clang. `cl` refuses `-Wextra`, so a build with MSVC needs them translated, for example by a small program as `CMAKE_CXX_COMPILER_LAUNCHER` with Ninja. With that all 18 suites pass (log entry 055).
- `cartesian-cli` needs `g++`; on Windows it builds in WSL.

**Results**
- Keep the machine idle during the whole publication run. The load is checked before the build and before the benchmarks, not during them.
- Times of different runs must not be divided by each other. The withdrawn speed factors arose in this way.
- `reproduce_paper.sh --update` without `--skip-verify` runs all tests first. The comparison of texts and ledger comes last, after the replacement.
- `scripts/check_claims.py --strict-text` fails after every publication until the quoted numbers are corrected. It does not see sentences that depend on a number, sums without a marker, and numbers in the manifest of issues. Search for them by hand.
- The Rust and C++ benchmark programs save their measurements only to a path given on the command line.

**Models**
- The folder `runs/l4_implicate_v1` contains model **v0**.
- Do not train on `pde_data.py` corpora or on implicit-curve shards of the old Rust exporter.
- Quote the closed-list baseline (`training_structures_ic`, or `closed_list` for the released models) wherever the network is compared with regression on known structures.
- Quote G6 of notebook 10 with `v3.known.list_prior.physics.recovered` beside it, name G4 and G7 wherever the five met gates are mentioned, and say "recovered after refitting", not "exact", for G1 and G2.
- Everything under `post_hoc` in `implicate_v3_physics.json` is exploratory. It changes no gate, and the lead of `list_trajectory_prior` over the network does not show that lists are better: that list fits the trajectory, the candidates of the network were compared by the energy regression.
- The comparison with PySINDy and Operon is exploratory. Quote PySINDy's <!--claim external.new_family.pysindy.kdv.recovered-->154<!--/claim--> of 200 Korteweg–de Vries records with the <!--claim external.new_family.pysindy_own_rule.kdv.recovered-->200<!--/claim--> of its own rule, trajectory scores with those of the own rule, and recovery with the agreement of the law under the constants of the tool. What may be concluded is listed under `post_hoc.limits` in `external_baselines.json`.
- `external_baselines.py` and `external_laws.py` are bound to `benchmarks/external_tools/protocol.json` by a checksum. After a change of these files the scoring refuses to run; a new protocol needs new test records.
- The p value of G3 is at the limit of double precision. Quote it as below 10⁻³⁰⁰.
- `corpus_sha256` of notebook 10 cannot be reproduced, because `data_factory.py` writes the time into its shards. Compare the checksum of the training targets instead.
- The columns of the released models are not a ranking: every model has its own corpus and records. Quote derivatives with the remark that a sine and a shifted cosine count as different structures, and `closed_list_constants` as exploratory.
- The records of notebooks 09 and 10 that are published now are used up for choices. A new method that is tuned after looking at them needs new records.
- The hybrid method has validation counts only. Do not quote them as test results, and do not run it on the scored test records of notebook 10.
- The new test records (`benchmarks/hybrid/fresh_records.json`) are used once, after `protocol_draft.json` has been completed, registered and committed. `hybrid_protocol.py judge` refuses a draft. Do not look at the answers, and do not tune anything on them.
- After a change of `hybrid.py`, `hybrid_state.py` or `laws.cpp`, write the state file again and run `hybrid_native.py` on the validation records and `hybrid_notice.py`. Both programs have to choose the same laws.
- An application that uses `engines/implicate-laws` has to read `cartesian_laws_described` and show the notice. The first law of the list is always the best of the list, also when none fits.
- `closed_list.seconds` in the released scores was measured with four programs in parallel. Do not quote a speed from it.
- The files that `closed_list.py` wrote (reports, rows, tuning) are on Drive in `benchmarks/rescored_closed_list/`. The result file holds their SHA-256.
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
