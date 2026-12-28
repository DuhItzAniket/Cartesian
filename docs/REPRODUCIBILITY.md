# Reproducibility

How to rebuild, test and measure everything in this repository, how a published number is traced to its origin, and what cannot be reproduced.

## 1. Environment

| Tool | Needed for | Version |
|---|---|---|
| C++ compiler with C++23, CMake | all engines | CMake 3.22 or later; continuous integration uses Ubuntu 24.04 with GCC 13. clang 18 also compiles the tests |
| Rust | Abscissa, Ordinate, driver | current stable (edition 2024); no external crates |
| elan | Lean | installs the version pinned in `engines/axioma/lean-toolchain` (4.37.1) |
| Python | tests, tools, Studio server | 3.10 or later, standard library only |
| Node.js | Studio tests | 22 was used |
| NumPy | structure search of `scripts/reproduce_paper.sh` | needed for that script only |
| NumPy, PyTorch 2.6 or later | training, evaluation, parity | optional; CPU versions are enough for everything except the GPU notebooks |
| PySINDy 2.1.0, pyoperon 0.6.2, with NumPy, SciPy and scikit-learn | comparison with external programs | optional: `python3 -m pip install -r research-ai/requirements-external.txt` in an environment of its own; both are under the MIT licence. Tests that need them are skipped without them |
| Playwright with Chromium | browser test of the Studio | optional |
| naga 31.0.1 | check of shader source | optional: `cargo install naga-cli --version 31.0.1 --locked` |
| pdflatex, bibtex, rsvg-convert | the PDF | optional |

Linux on x86-64 is the tested platform. The first `lake build` downloads the Lean toolchain. The repository uses Git with SHA-256 object names, so Git 2.29 or later is needed.

## 2. Verify

```bash
scripts/verify_all.sh
```

builds all engines and runs all test suites, and ends with `PASS`. It needs the first four tools of the table and Node.js. Tests that need PyTorch are skipped if it is missing.

| Variable | Meaning | Default |
|---|---|---|
| `CARTESIAN_BUILD_DIR` | CMake build directory | `build` |
| `CARGO_TARGET_DIR` | Cargo output | `target` |
| `JOBS` | parallel compiler jobs | number of processors |

Single parts are listed in [ARCHITECTURE.md, section 10](ARCHITECTURE.md#10-tests-and-continuous-integration). For the Lean library alone:

```bash
scripts/verify_lean.sh
```

It checks in five stages that no source contains `sorry`, `admit`, `native_decide` or an axiom declaration, that the build has no warnings, that the kernel accepts all compiled modules again, that no theorem uses an axiom beyond the three standard ones, and that the certificate checker passes its tests. `scripts/verify_lean.sh --self-test` injects defects and requires that each is found.

## 3. Reproduce the published results

```bash
scripts/reproduce_paper.sh
```

rebuilds everything, runs the tests, runs the benchmark programs again, compares their output with `benchmarks/results`, checks the ledger, and compares the committed figures with newly drawn ones. It leaves the source tree as it was and exits with status 1 if a test fails or a compared value or figure differs.

| Option | Effect |
|---|---|
| `--skip-verify` | build, but do not run the test suites |
| `--out DIR` | keep the generated files and `PROVENANCE.json` in the empty directory `DIR` |
| `--with-models` | also run the parts that need PyTorch: baselines on the physics-45m records, training and evaluation of the small CPU model, parity of the C++ runtime |
| `--update` | replace the published results, the ledger and the figures (section 7) |

**Durations** of the published run on 27 December 2026, on an idle virtual machine with 4 cores (Intel Xeon, 2.1 GHz). Files of earlier builds were present, so a first build takes longer.

| Part | Time |
|---|---|
| builds and all test suites | 10 minutes |
| benchmarks without PyTorch | 4 minutes, of which the structure search takes 2 |
| baselines on the physics-45m records, with generation of the corpus | 6.5 minutes |
| parity of the C++ runtime | 2.5 minutes |
| data, training and evaluation of the small CPU model | 13 minutes |
| whole run with `--with-models --update` | 37 minutes |

`TORCH_PYTHON` names the Python interpreter with NumPy and PyTorch. `VAULT_ROOT` names a directory in which generated data sets and the trained small model are kept between runs.

### Programs that are run

| Program | Result file in `benchmarks/results` |
|---|---|
| `bench_physics` | `cpp_physics_benchmarks.json` |
| `bench_applicate_gates` | `applicate_gates.json` |
| `bench_wave10` | `wave10_physics_geometry_bench.json` |
| `bench_wave12`, `bench_affine` | `wave12_affine_ns2d_bench.json` |
| `bench_solver_sweep`, `bench_implicit1k`, `cartesian-cli export-dataset --num-samples 50000` | `wave13_community_benchmarks.json` |
| `bench_wave15_gr`, `cartesian-cli export-dataset --shards 10`, `scripts/check_export.py` | `wave15_formal_gr_sharding_bench.json` |
| `cartesian_bench` | `rust_and_lean_benchmarks.json` |
| `cartesian-cli fuzz-certificates` | `certificate_fuzz.json` |
| `bench_ai.py` | `implicate_ablation.json` |
| `eval_closed_loop.py` | `closed_loop_eval.json` |
| `feynman_bench.py --mode search` | `feynman_structure_search.json` |
| `feynman_bench.py`, `lean_proof_factory.py`, `studio/server.py --self-test` | `wave13_feynman_prover_workstation.json` |
| `lean_prover_bench.py` | `wave12_implicate_rt_prover_bench.json` (replay part) |
| `scripts/physics45m_baselines.py` (PyTorch) | `l4_physics_45m_baselines.json` |
| `physics_data.py`, `data_factory.py`, `train.py`, `evaluate.py` (PyTorch) | `implicate_cpu_small_eval.json` |
| `research-ai/tests/test_native_parity.py --measure` (PyTorch) | `implicate_rt_parity.json` |

C++ programs are in `build/engines/*/`, Rust programs in `target/release/`, Python programs in `research-ai/cartesian_ai/` unless a path is given. The exact command lines are in `scripts/reproduce_paper.sh` and in the `generators` section of `benchmarks/claims.json`.

### Rules of the comparison

From `scripts/compare_results.py`:

- Counts, texts and truth values must be equal.
- Other numbers must agree within 0.5 %.
- Numbers that measure rounding error or solver tolerance (below 1e-9, or named error fields below 1e-5) are compared as bounds: at most 100 times the published value.
- Times, rates and descriptions of the machine are not compared.
- With `--with-models`, the scores of the trained CPU network and the logit differences of the runtime are not compared either, because the weights differ between machines. They must pass a gate instead: at least 65 % of the records with unseen constants recovered, and FP32 logits within 10⁻³ of PyTorch. The data splits and the baselines are compared.
- A field that exists on one side only is an error.

### Other scripts

| Script | Purpose |
|---|---|
| `scripts/check_claims.py` | consistency of ledger, result files and quoted numbers |
| `research-ai/cartesian_ai/hybrid_notice.py` | warnings of the hybrid method on synthetic measured pairs (`hybrid_notices.json`); needs NumPy and the program `implicate_laws`, no corpora and no weights |
| `scripts/hybrid_validation.py` | collects the validation counts of the hybrid method from its reports ([section 9](#9-what-cannot-be-reproduced-here)) |
| `scripts/external_baselines_heldout.py` | collects the comparison with PySINDy and Operon from its rows ([section 9](#9-what-cannot-be-reproduced-here)) |
| `scripts/provenance.py` | record of commit, tools, machine and load |
| `scripts/check_export.py` | reads exported shards with the Python tokenizer |
| `scripts/validate_wgsl.sh` | shader source against naga |
| `scripts/package_workstation.sh`, `scripts/smoke_test_bundle.sh` | archive for Linux and its test |
| `benchmarks/generate_figures.py` | figures from the result files |
| `paper/build_pdf.sh` | PDF of the paper |

## 4. Seeds

All random choices come from fixed seeds. With the same seed, code and mathematical library, the generated data are the same. The exporter writes the same bytes for any number of threads.

| Program | Seed |
|---|---|
| `cartesian-cli fuzz-certificates`, `bench_ai.py`, `eval_closed_loop.py`, `feynman_bench.py`, `lean_proof_factory.py` | 2026 |
| Curves of `bench_implicit1k` | constant `SUITE_SEED` in `engines/ordinate/src/implicit_suite.rs` |
| `cartesian-cli export-dataset` | constant in `engines/cartesian-cli/src/export.rs`; `--seed` changes it |
| Data of the CPU model | physics 41, mathematics 42 |
| Training of the CPU model | `seed: 2026` in `research-ai/configs/implicate_v3_cpu_small.yaml` |
| Corpora of the released models | [`DATASHEETS.md`](../research-ai/DATASHEETS.md) |
| Inductive prover | corpus 2026 (CPU) and 2027 (GPU), see `research-ai/cartesian_ai/prover/DEVIATIONS.md`; network trainings 0, 1 and 2 |

## 5. Provenance

`benchmarks/results/PROVENANCE.json` is written by `scripts/reproduce_paper.sh --update`. It records

- the commit and whether the tree had uncommitted changes;
- versions of compilers and tools, build flags, Python, PyTorch and thread counts;
- processor model, memory, kernel, whether the machine is virtual;
- the load before and after the run, and whether the run was fit for publication;
- the SHA-256 of every published file, the sections a run did not write, and the files that come from elsewhere.

A file is listed as written by a run only if it holds exactly the values of that run. The prover experiment records its commit, machine and versions in its own result file.

## 6. The claims ledger

`benchmarks/claims.json` has one entry for every quantity that may be published: identifier, statement, result file and path in it, value, generating command, needs (`gpu`, `weights`, `pytorch`, `idle_machine`), and a caveat.

```bash
python3 scripts/check_claims.py            # check ledger against results and marked numbers
python3 scripts/check_claims.py --list     # all entries with values
python3 scripts/check_claims.py --strict-text   # also fail on withdrawn statements
```

**Quoting a number.** Take the value from the ledger, round it, and mark it. The marker is invisible in the rendered text.

The command checks all maintained texts: the Markdown files in the main folder, `docs/`, `research-ai/` and `paper/`, and the paper. `--text FILE` restricts it.

| Format | Marker |
|---|---|
| Markdown | `<!--claim mesh.sphere.euler-->2<!--/claim-->` |
| LaTeX | `\claim{mesh.sphere.euler}{2}` with `\newcommand{\claim}[2]{#2}` |

- The check fails if the quoted number is not the ledger value rounded to the digits shown.
- `449/600` is compared with count and total; `< 1e-10` as a bound; a percentage with 100 times a fraction. `ID:low` and `ID:high` quote the ends of the 95 % interval.
- Respect the caveat of the entry in the text.
- Never form a factor from two times unless the ledger contains that factor.
- A fact from a test program that is not in the ledger is quoted with the name of the program.

## 7. Publish a new set of results

On an idle machine, with a clean tree:

```bash
TORCH_PYTHON=/path/to/python scripts/reproduce_paper.sh --with-models --update
git diff --stat
```

- The script refuses if other programs use more than 10 % of the processors or if the tree has uncommitted changes, because times are published too. `--force` overrides this and is recorded.
- The load is checked before the build and before the benchmarks, not during them. Keep the machine idle for the whole run.
- The test suites run first. They leave out the comparison of the texts with the ledger, because the texts may quote old or new values at this point.
- Results, ledger and figures are replaced together, and only if every step succeeds. Then the script checks ledger, figures and texts. Numbers in the text that no longer agree are listed and have to be changed by hand; afterwards `scripts/verify_all.sh` must pass.
- A result file that a program starts to write needs an entry in `scripts/compare_results.py` and at least one claim.

## 8. Differences between machines

| Quantity | Expected difference |
|---|---|
| Times and rates | any; valid only for the machine in the provenance file |
| Counts, data sets, certificates, tile counts | none expected with the same library `libm`; a different library may change single tiles or samples |
| Errors at rounding level (1e-13 and below) | the digits differ with compiler, flags and library; quote them as bounds |
| Double pendulum energy errors | changed when only rounding changed; quote one digit |
| Bit-for-bit agreement of the Rust and C++ tape interpreters | holds with the same library and without fused multiply-add |
| Trained weights | equal bit by bit only with the same processor, PyTorch build and thread count. Two trainings of the CPU model recovered <!--claim cpu_ref.small.constants.first.all-->449<!--/claim--> and <!--claim cpu_model.unseen_constants.model.recovered-->447 of 600<!--/claim--> records |
| INT8 decoding | may differ between compilers; equal for any number of threads in one build |
| Workstation archive | byte-identical for the same commit, tools and checkout path |

## 9. What cannot be reproduced here

| Result | Reason |
|---|---|
| Training and published evaluation of v0, v1, v2 and physics-45m (`l4_*.json` except the baselines) | need a GPU and weights that are not in the repository. They were measured on an NVIDIA L4 on 2026-12-25 with earlier code |
| Refinement reports of these models (`l4_*_neural_lm_ablation.json`) | the present program scores withheld records only and gives other numbers by design |
| Held-out scores and runtime parity of the released models (`released_models_heldout.json`) | the network part needs the weights, which are private in the Drive vault. The baselines can be repeated without them, see below |
| The registered run on corrected data (`implicate_v3_physics.json`) | training and the scores of the network need a GPU and weights that are private in the Drive vault. The test tiers are scored once per registration. The corpora, the registered baselines and the post hoc lists can be repeated without weights, see below |
| The exploratory comparison with PySINDy and Operon (`external_baselines.json`) | the tools need no weights, but the rows of the network do. The answers of the tools can be repeated with the pinned versions, see below |
| The validation counts of the hybrid method (`hybrid_validation.json`) | can be repeated without weights, but need the corpora of the registered run, which are not in git, see below |
| Older runtime measurements on the released weights, `wave15_mt_int8_workstation_bench.json` and the runtime part of `wave12_implicate_rt_prover_bench.json` | need the weights; they were written by an earlier runtime that ignored the image input |
| The four trainings behind the comparison with a closed list (`implicate_cpu_reference.json`) | `reproduce_paper.sh --with-models` repeats only the first configuration and scores it without the tuned decoding rules. The commands are in the ledger under the generator `cpu-reference`; about 11 minutes or more per training on one core, evaluation in addition. The weights are not published, and new weights can change counts by a few records, or by 12 of 80 in the worst case seen |
| The registered prover experiment (`prover_cpu_1m.json`) | its test is run once by design, see [section 11](#11-inductive-prover). The corpus and the test theorems can be rebuilt and compared with the registered hashes; the weights are not published |
| Times of v0.7.0 | the machine was not recorded |

The corpora of the released models can be regenerated. `research-ai/cartesian_ai/evaluate.py` does so, checks them against published records, and scores validation records only. This needs NumPy, PyTorch and the weights.

**Held-out scores of the released models.** The published file was made in three steps. `PRESET` is `v0`, `v1`, `v2` or `physics-45m`.

```bash
# 1. Network, first baselines and runtime parity: notebook 09 on Colab, commit df25abb, NVIDIA T4,
#    32 to 41 minutes per model. It writes implicate_PRESET.json and implicate_PRESET_rows.jsonl.

# 2. Closed list and nearest of all training records: NumPy only, no weights and no GPU
python3 research-ai/cartesian_ai/closed_list.py --legacy-preset PRESET --vault-root VAULT --tune --per-type 100 --out CLOSED/PRESET_tuning.json
python3 research-ai/cartesian_ai/closed_list.py --legacy-preset PRESET --vault-root VAULT --per-type 100 --rows REPORTS/implicate_PRESET_rows.jsonl \
    --sr-bench benchmarks/cartesian_sr_bench.json --out CLOSED/PRESET.json --rows-out CLOSED/PRESET_rows.jsonl

# 3. One result file for all four models, standard library only
python3 scripts/released_models_heldout.py --reports REPORTS --closed CLOSED --out OUT.json
```

- Step 2 generates the corpus from its seed if `VAULT` does not hold it, and stops if the records, their laws or the two old baselines differ from the rows of the notebook. Without `--rows` it scores the same records alone.
- Step 3 counts every number again from the rows, compares the counts with the reports of the notebook and stops at a difference. The result file holds the SHA-256 of all inputs and of the checkpoints.
- The reports and rows of the notebook are in the vault ([DRIVE_VAULT.md](DRIVE_VAULT.md)), not in git, and the vault is private. Without them only step 2 can be repeated, without `--rows`.

**The registered run on corrected data.** `RUN` is the folder with the reports of notebook 10 (`preregistration.json`, `metrics.jsonl`, `selection.json`, `heldout_eval.json`, `heldout_rows.jsonl`, `verdict.json`, `native_parity.json`).

```bash
# 1. Registration, training, selection, scoring, verdict and parity: notebook 10 on Colab, commit df25abb, NVIDIA L4

# 2. The three corpora, from the seeds of the notebook; NumPy, no GPU
python3 research-ai/cartesian_ai/physics_data.py --dataset-id physics_v1_200k --num-samples 200000 --shard-size 5000 --seed 202641 --vault-root VAULT
python3 research-ai/cartesian_ai/physics_data.py --dataset-id physics_v1_composite_80k --num-samples 80000 --shard-size 5000 --seed 202643 \
    --systems composite_field,composite_field,composite_field,composite_potential --vault-root VAULT
python3 research-ai/cartesian_ai/data_factory.py --dataset-id math_v1_200k --num-samples 200000 --shard-size 5000 --seed 202642 --disambiguate-tasks --vault-root VAULT

# 3. Post hoc lists: rules on the validation tier, then the scored records
python3 research-ai/cartesian_ai/trajectory_list.py --vault-root VAULT --split RUN/heldout_eval.json --selection RUN/selection.json --tune --out LISTS/tuning.json
python3 research-ai/cartesian_ai/trajectory_list.py --vault-root VAULT --split RUN/heldout_eval.json --selection RUN/selection.json \
    --rows RUN/heldout_rows.jsonl --out LISTS/lists.json --rows-out LISTS/lists_rows.jsonl

# 4. Distance of the scored records from the training records
python3 research-ai/cartesian_ai/split_audit.py --vault-root VAULT --split RUN/heldout_eval.json --rows RUN/heldout_rows.jsonl --out AUDIT.json

# 5. The published file, standard library only
python3 scripts/implicate_v3_heldout.py --run RUN --lists LISTS --audit AUDIT.json --commit COMMIT --out OUT.json
```

- Step 3 stops unless training targets, counts, record identifiers and the answers of all baselines agree with the run. In the published run all <!--claim v3.rows_confirmed-->30,280<!--/claim--> baseline rows agreed.
- Step 5 counts every number again from the rows, compares the counts with the report of the notebook, judges the seven gates again from the registration, and stops at a difference. It gives the same bytes for the same inputs.
- `corpus_sha256` in the report of the notebook cannot be reproduced: `data_factory.py` writes the time into the headers of its compressed shards. The checksum of the training targets does agree.
- A second training would give other weights and is a new run. It needs a registration and test records of its own, because the present ones have been looked at.

**The comparison with PySINDy and Operon** (exploratory). `RUN`, `VAULT` and `LISTS` are the folders of the registered run above. The first three steps produced the committed protocol and are needed only to repeat the tuning.

```bash
python3 -m pip install -r research-ai/requirements-external.txt    # in an environment of its own

# 1. The 1,020 validation records of the internal rules
python3 research-ai/cartesian_ai/external_baselines.py validation --vault-root VAULT --split RUN/heldout_eval.json --out validation.jsonl
# 2. All settings of both tools on them; an interrupted run continues
python3 research-ai/cartesian_ai/external_baselines.py run --tool pysindy --records validation.jsonl --out pysindy.jsonl
python3 research-ai/cartesian_ai/external_baselines.py run --tool operon --records validation.jsonl --out operon.jsonl
# 3. Choice of the settings; the output is the protocol
python3 research-ai/cartesian_ai/external_baselines.py tune --records validation.jsonl --selection RUN/selection.json --pysindy pysindy.jsonl --operon operon.jsonl --out PROTOCOL.json

# 4. The test records with the committed protocol
python3 research-ai/cartesian_ai/external_baselines.py score --protocol benchmarks/external_tools/protocol.json --vault-root VAULT \
    --split RUN/heldout_eval.json --rows RUN/heldout_rows.jsonl --out test_scored.jsonl
# 5. Post hoc diagnosis of PySINDy, on validation and on test records
python3 research-ai/cartesian_ai/external_diagnosis.py --protocol benchmarks/external_tools/protocol.json --records validation.jsonl --out diagnosis_validation.jsonl
python3 research-ai/cartesian_ai/external_diagnosis.py --protocol benchmarks/external_tools/protocol.json --vault-root VAULT \
    --split RUN/heldout_eval.json --rows RUN/heldout_rows.jsonl --scored test_scored.jsonl --out diagnosis_test.jsonl

# 6. The published file, standard library only
python3 scripts/external_baselines_heldout.py --scored test_scored.jsonl --run RUN --lists LISTS \
    --diagnosis diagnosis_validation.jsonl diagnosis_test.jsonl --commit COMMIT --out OUT.json
```

- Step 4 stops if the records are not those of the run, if a version differs from the protocol, or if `external_baselines.py` or `external_laws.py` has changed since the protocol was written.
- Seeds are fixed. A repetition of step 4 on 60 records in a new process on the same machine gave the same rows. Other processors or versions can change single answers.
- Step 6 compares the counts of the internal methods with `implicate_v3_physics.json` and stops at a difference. The result file holds the SHA-256 of its inputs. The rows are outside git ([DRIVE_VAULT.md](DRIVE_VAULT.md#the-comparison-with-pysindy-and-operon)).
- `python3 -m unittest discover -s research-ai/tests -t research-ai -p test_external_baselines.py` and `python3 scripts/test_external_baselines_heldout.py` test the adapter and the collector. The parts that need the tools are skipped without them.
- Repeating the comparison is a check of the published numbers. The records are used up for choices, so a new comparison needs new ones.

**The hybrid method.** Everything here runs without weights and without a graphics card. `VAULT` holds the three corpora of the registered run, regenerated from their seeds; `RUN/heldout_eval.json` is the report of that run.

```bash
AI=research-ai/cartesian_ai
# 1. validation records of reranking.tune, 60 per type
python3 $AI/external_baselines.py validation --vault-root VAULT --split RUN/heldout_eval.json --out validation.jsonl
# 2. constants of all training records; stops if the training targets are not those of the run
python3 $AI/hybrid_state.py --vault-root VAULT --split RUN/heldout_eval.json --table table.pkl
# 3. development records and the choice of the rules (benchmarks/hybrid/selection_rule.json); the longest step
python3 $AI/hybrid_eval.py develop --table table.pkl --out development.jsonl
python3 $AI/hybrid_eval.py tune --table table.pkl --records development.jsonl --out DIR/tuning.json
# 4. the state file, for both programs
python3 $AI/hybrid_state.py --table table.pkl --rules DIR/tuning.json --out engines/implicate-laws/data/hybrid_state.txt
# 5. validation: all structures known, own structure withheld, closed lists, C++ against Python
python3 $AI/hybrid_eval.py score --table table.pkl --rules DIR/tuning.json --records validation.jsonl --out DIR/known.json
python3 $AI/hybrid_eval.py score --table table.pkl --rules DIR/tuning.json --records validation.jsonl --withheld --out DIR/withheld.json
python3 $AI/hybrid_eval.py closed --records validation.jsonl --corpus VAULT/datasets/math_v1_200k --out DIR/closed.json
python3 $AI/hybrid_native.py --program build/engines/implicate-laws/implicate_laws --state engines/implicate-laws/data/hybrid_state.txt \
    --records validation.jsonl --out DIR/native.json
python3 scripts/hybrid_validation.py --folder DIR --selection RUN/selection.json --commit COMMIT --out OUT.json
```

- `--workers N` uses N processes and does not change a result.
- The new test records can be written again with `hybrid_records.py` and must have the checksums of `benchmarks/hybrid/fresh_records.json`. They are not scored before their protocol is registered.
- The step that needs the weights is described in [HYBRID_GPU_STEP.md](../research-ai/HYBRID_GPU_STEP.md).

## 10. Notebooks for Google Colab

They are in `research-ai/notebooks/`. Data and checkpoints go to a Google Drive folder, described in [DRIVE_VAULT.md](DRIVE_VAULT.md).

| Notebook | Purpose | Status |
|---|---|---|
| `00_cartesian_colab_bootstrap.ipynb` | checks the environment; start here | run on Colab on 27 December 2026 (T4) without an error |
| `01_train_implicate_nano.ipynb` | training of the 11.3-million-parameter configuration on mathematics; a demonstration | no published result |
| `02` to `06` | training of the released models (`02`: an earlier demonstration on physics) | historical records with known defects; they refuse to run unless `LEGACY = True` |
| `08_l4_inductive_prover.ipynb` | GPU profile of the inductive prover | not run |
| `09_rescore_released_checkpoints.ipynb` | held-out scores and runtime parity of the released weights | run on Colab on 27 December 2026 (T4, commit `df25abb`); results in [RESULTS.md](RESULTS.md#released-models). Needs the weights on Drive |
| `10_l4_physics_identifiable_v3.ipynb` | training of the 46.3-million-parameter configuration with registered gates | run on Colab on 27 December 2026 (L4, commit `df25abb`), one training of <!--claim v3.training.minutes-->141<!--/claim--> minutes. Five of seven gates met, G4 and G7 not met; results in [RESULTS.md](RESULTS.md#registered-run-on-identifiable-data) |

1. Open notebook 00, choose a GPU runtime for training, and run all cells.
2. The notebooks clone the default branch of the repository, so changes must be merged there first.
3. After a disconnection run all cells again. Finished data sets and checkpoints are reused, and training continues from the last checkpoint.
4. `CARTESIAN_RUN_NOTEBOOKS=1 python3 -m unittest discover -s research-ai/tests -t research-ai -p test_notebooks.py` executes notebooks 00, 09 and 10 in dry mode without Colab. It needs PyTorch. *Dry mode* replaces the large corpora and models by tiny ones and shows only that the cells run.

## 11. Inductive prover

```bash
cd research-ai
python3 -m cartesian_ai.prover.pipeline --profile cpu --out RUN_DIR
```

runs the stages build, calibrate, data, train, tune, freeze, test, check and report. It needs Lean, NumPy and PyTorch. An interrupted run is continued by the same command. Methods and gates are in [METHODS.md, section 17](METHODS.md#17-inductive-prover-phase-7), results in [RESULTS.md](RESULTS.md#inductive-prover).

**The published run.** One run on 27 December 2026 on the machine of section 3, with 4 workers:

| Stage | Time |
|---|---|
| calibrate | 2 minutes |
| data: corpus, proofs of the teacher, leakage audit, simple policies and linear model on validation | 26 minutes |
| train: three trainings | 50 minutes |
| tune | 8 minutes |
| test | 10 minutes |
| check: 1,353 distinct proofs with stock Lean | 3 minutes |
| together | 100 minutes |

`calibrate` measures the machine and prints a projection. For a protocol that is not registered yet, it reduces the training data and then the training steps if the projection exceeds the limit of 300 minutes. The machine has to be idle, because one part of the test has a limit of 4 s per theorem.

**Why the test is run once.** The gates, budgets, seeds and test theorems were registered in `benchmarks/prover_v1/` before the training. A test that is repeated until it passes, or after changes that were made because of its result, would no longer mean what the registered error levels say. The pipeline therefore refuses to test if a registered file differs, and adds a line to `test_runs.jsonl` for every run on the test tiers. The report prints their number. `scripts/reproduce_paper.sh` and CI do not repeat the experiment.

**What can be checked without a new test.**

- `python3 -m cartesian_ai.prover.pipeline --profile cpu --out RUN_DIR --until data` rebuilds the corpus from its seed and stops with an error if a test tier differs from the registered one. The theorems of the test are not searched. Without `--until data` the pipeline goes on to the test. The training states can differ by a single theory: Lean has a limit of about 30 s to load one, and in the published run one training theory was left out for this reason.
- `scripts/check_claims.py` compares the quoted numbers with the result file. That file contains, for every method and theorem, the number of steps after which the proof was complete.
- `--profile ci` runs all stages in a few minutes at a tiny scale, with theorems of its own, and makes no claim.

**A repetition** needs the option `--repeat-test` and should be made in a copy of the repository. It is a new run: other processors and versions of PyTorch give other weights. It appends to `test_runs.jsonl` and replaces `benchmarks/results/prover_cpu_1m.json` in that copy. A new question needs a new registration with other test theorems, in another folder (`--root`).
