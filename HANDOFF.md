# Handoff

State of 27 December 2026, for whoever continues the work. Details are in [ROADMAP.md](ROADMAP.md) (state of every deliverable and gate), [CHANGELOG.md](CHANGELOG.md) (changes and withdrawn statements) and [docs/RESEARCH_LOG.md](docs/RESEARCH_LOG.md) (questions, methods, results).

## 1. Situation in short

- `main` on GitHub is still `v0.7.0-alpha` (`20a6c0b`). Its README, paper and PDF contain statements that do not hold. Do not cite, submit or announce that version.
- A review found 87 faults, all reproduced. They are repaired with tests, apart from the open items below. The repairs and this documentation exist only locally: nothing after `20a6c0b` has been pushed. The GitHub repository is public.
- `benchmarks/results` and the ledger `benchmarks/claims.json` still hold the values of v0.7.0. The documents already quote the values of a complete regeneration with the present code. That draft was made on a loaded machine, so its times must not be published.
- The neural prover of phase 7 was redesigned and is being finished. Result: PENDING-PROVER-RESULT
- No released model has a held-out score. No model has been trained at full size on correct data. On laws of known structure the small models trained so far do no better than a closed list of these structures without a network.

## 2. What is done

| Part | State | Check |
|---|---|---|
| Rust engines | outward rounding, equality saturation with an e-graph, exact certificates, new exporter | `cargo test --workspace --locked` |
| C++ engines | corrected propagator, photon capture, slices, meshes; runtime with image encoder | `ctest --test-dir build --output-on-failure` (11 suites) |
| Lean library | general fields, rounding, Killing theorems, strict checker | `scripts/verify_lean.sh` |
| Python | identifiable corpora, leak-free split, held-out evaluation, corrected beam search, baselines | `python3 -m unittest discover -s research-ai/tests -t research-ai` |
| Studio and archive | page connected to the server, every result labelled with the engine that computed it, reproducible archive | `python3 studio/server.py --self-test --require-rust-eval` |
| Publication | ledger, provenance, comparison of regenerated values | `python3 scripts/check_claims.py` |

## 3. What is open, in this order

1. **Merge the prover** and run `scripts/verify_all.sh --skip-ledger` on the merged commit. It must pass. Without the option the script stops in its last section before step 2, at `check_claims.py`, because the texts already quote values that are not published yet.
2. **Publish the results.** On a machine without other load and with a clean tree:

   ```bash
   TORCH_PYTHON=<python with NumPy and PyTorch> scripts/reproduce_paper.sh --with-models --update
   ```

   The script runs all test suites first and checks ledger, figures and texts after it has replaced the results. Afterwards change the quoted numbers that the output lists, review `git diff`, commit, and run `scripts/verify_all.sh`; now it must pass completely. Estimated time: two hours for the PyTorch part plus builds and tests.
3. **Run the registered prover experiment** on four idle cores, from the folder `research-ai`:

   ```bash
   python -m cartesian_ai.prover.pipeline --profile cpu --out <run folder>
   ```

   The pipeline stops after stage `data` until `benchmarks/prover_v1` is committed. Then run it again. Fill the lines marked PENDING-PROVER-RESULT with the generated claim, word for word, also if it is negative.
4. **Check the texts again after filling in the prover result.** `python3 scripts/check_claims.py --strict-text` compares every marked number in all maintained texts and looks for withdrawn statements. `verify_all.sh` and CI run it too.
5. **Push, and watch the first run of the new workflow on GitHub.** It has 9 job definitions. Its commands were run locally, but the workflow itself was only checked for syntax. The jobs `reproduce-paper` and `python-implicate` fail if step 2 is not done.
6. **Build the PDF** with `paper/build_pdf.sh`. It needs `pdflatex`, `bibtex`, `rsvg-convert` and `pdfinfo`. A draft with regenerated figures was built on 27 December without errors. For the release, build again after step 2, which replaces the figures, and compare every reference with its original first.
7. **Colab runs by the owner**, section 4.
8. **Correct the tracker.** 17 of 18 issues and 7 of 8 milestones are closed, although most have unmet gates. `docs/roadmap_manifest.json` holds a corrected text for each.
9. **Port the corrected beam search** (`structure_beam` and the selection rule in `reranking.py`) to `train.py` and `engines/implicate-rt`.

## 4. Colab runs by the owner

All notebooks clone the branch `main` from GitHub, which needs no password. They work only after the present work has been merged into `main`. Open them from the repository, not from the older copies on Drive.

| Step | Notebook in `research-ai/notebooks` | Runtime | Must be on Drive | Result |
|---|---|---|---|---|
| a | `00_cartesian_colab_bootstrap.ipynb` | any | nothing | confirms that mounting, generators, trainer and runtime work |
| b | `09_rescore_released_checkpoints.ipynb` | GPU for decoding | `runs/l4_implicate_v1`, `runs/l4_implicate_v1_200k`, `runs/l4_implicate_v2_300k`, `runs/l4_implicate_physics_45m`, each with `checkpoints/best.pt` | one report per model in `benchmarks/rescored/` |
| c | `10_l4_physics_identifiable_v3.ipynb` | L4 | nothing; corpora are generated on Drive | `runs/implicate_v3_main/verdict.json` with seven gates |
| d | `08_l4_inductive_prover.ipynb` (arrives with the prover merge) | L4 | nothing | `runs/prover_l4/report.json` |

Steps for each notebook: open it, choose the runtime under *Runtime, Change runtime type*, run all cells, and allow access to Drive. After a disconnect, run all cells again; finished parts are skipped.

- **b** first. It needs no training and gives the first held-out scores of the released models. The second code cell prints an estimate of the time, and the next one lists which checkpoints were found.
- **c** trains 50,000 steps. Estimate: 160 minutes on an L4 per arm. Start with the arm `main` alone (the default). The variable `CARTESIAN_ARMS` adds ablations.
- **d** only after the CPU experiment has been reported. Proof search uses CPU cores, so the preparation of data may take longer than the training.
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
- `bench_physics` and the other C++ benchmarks write to `benchmarks/results` if no path is given. Always give a path.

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
- Test tiers are frozen. Do not search them outside the registered run.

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
