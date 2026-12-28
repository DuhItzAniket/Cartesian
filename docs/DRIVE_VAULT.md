# Google Drive vault

Data sets, checkpoints, model weights and archives are kept outside git, in a folder called the vault. On Google Drive it is `MyDrive/Cartesian/`. On any other machine it is a local folder of the same layout.

**What was confirmed.** On 27 December 2026 the folder was listed. The four `best.pt` and `latest.pt` files, the four `.ctsn` files, the folders of the five corpora and of all releases, and notebooks 00 to 07 are where the registry in section 4 of [RESEARCH_LOG.md](RESEARCH_LOG.md) says. Names, sizes and folders were compared; the `.ctsn` files were not downloaded, so their checksums were not checked, and the shards of the corpora and the archives and PDF files were not listed one by one. Later on the same day notebook 09 read all four `best.pt` files. Their SHA-256 is in `benchmarks/results/released_models_heldout.json` under `checkpoint`.

**New files.** On 28 December 2026 the folders that notebook 10 had written were listed: three corpora with their manifests, `runs/implicate_v3_main/` and `releases/implicate_v3_main/`. The small reports were read. The weights were not downloaded, so the checksums below are those that the notebook recorded.

## Layout and location

| Folder | Content | Written by |
|---|---|---|
| `datasets/<id>/` | shards as `*.jsonl.gz` and a `manifest.json` with seed, generator version and SHA-256 per shard | `data_factory.py`, `physics_data.py`, `pde_data.py`, `lean_proof_factory.py` |
| `runs/<name>/` | `checkpoints/latest.pt`, `checkpoints/best.pt`, `run_state.json` (step, best loss, last measurements) and `metrics.jsonl` (every evaluation); in notebook 10 also `config.yaml` and the reports | `train.py`, notebooks 08 and 10 |
| `releases/<name>/` | exported weights (`*.ctsn`), archives, PDF files | notebooks, by hand |
| `benchmarks/` | evaluation reports made on Colab (`rescored/`), copy of the regression problems | notebook 09 |
| `notebooks/` | copies of the notebooks | by hand |

`CartesianVault` in `research-ai/cartesian_ai/drive_vault.py` chooses the location in this order: the argument `--vault-root` of the program, `/content/drive/MyDrive/Cartesian` if it exists, otherwise `./local_vault`. It creates the five folders if they are missing. The notebooks also accept the environment variable `CARTESIAN_VAULT`.

## What the present code reads

| Path in the vault | Needed by | If it is missing |
|---|---|---|
| `runs/l4_implicate_v1/checkpoints/best.pt` | notebook 09, checkpoint v0 (the folder name says v1, the model is v0) | v0 is not scored |
| `runs/l4_implicate_v1_200k/checkpoints/best.pt` | notebook 09, checkpoint v1 | v1 is not scored |
| `runs/l4_implicate_v2_300k/checkpoints/best.pt` | notebook 09, checkpoint v2 | v2 is not scored |
| `runs/l4_implicate_physics_45m/checkpoints/best.pt` | notebook 09, checkpoint physics-45m | physics-45m is not scored |
| `datasets/l4_multitask_v1/`, `l4_multitask_v1_200k/`, `l4_multitask_v2_disambiguated_300k/`, `l4_physics_v1_200k/` | notebook 09 | regenerated from the recorded seeds with NumPy, and compared with published records before use |
| `datasets/physics_v1_200k/`, `physics_v1_composite_80k/`, `math_v1_200k/` | notebook 10 | written by the notebook on 27 December 2026 and complete, each with a manifest. If one is missing, the notebook generates it again from its seed |
| `releases/*/cartesia_*.ctsn` | timing of the C++ runtime (`test_implicate_rt --bench-factors`) | no timing. Notebook 09 does not need these files; it exports from the checkpoint |

Five `best.pt` files cannot be regenerated, because a new training run on a GPU would not give the same weights: v0, v1 and v2 (423.6 MB each), physics-45m (555.7 MB), and `runs/implicate_v3_main/checkpoints/best.pt` (559.2 MB, SHA-256 `c90a99b0f40aeb7b5f53df30af0286fa2729a5cd8555b8e3cc5e32e299cd012d`). Since 28 December 2026 the last one has a copy on the same Drive, `backups/implicate_v3_main_best_2026-12-28.pt`, made by Drive itself; its size agrees, its checksum was not computed. This protects against overwriting or deleting the original, not against the loss of the account. **All five still need a second copy outside this Drive.** The reports of `runs/implicate_v3_main/` need one as well, above all `preregistration.json`, `heldout_eval.json` and `heldout_rows.jsonl`: the test was scored once and is not repeated.

Each of the four runs of the released models also has a file `metrics.jsonl` of about 1 kB or less. Notebooks 03 to 06 appended one summary per run of a cell to it; it is not a log of the training. The trainer of that time stored only the last measurements in `run_state.json`. The published loss curves were rebuilt from the revisions of that file that Drive had kept. For v2 only the last point was published, although 60 revisions were counted; whether Drive still has them was not checked. The present trainer appends every evaluation to `metrics.jsonl`; that of `implicate_v3_main` holds all <!--claim v3.training.evaluations-->100<!--/claim--> evaluations of its single session. `read_metrics` in `research-ai/cartesian_ai/metrics_log.py` reads both kinds of file.

## What the present code writes

| Path in the vault | Written by | Behaviour on a second run |
|---|---|---|
| `benchmarks/rescored/implicate_<checkpoint>.json` and `..._rows.jsonl` | notebook 09 | an existing report is kept; move it away to score again. The reports of 27 December 2026 for `v0`, `v1`, `v2` and `physics-45m` are there; the published result file holds their SHA-256 |
| `runs/implicate_v3_<arm>/` with `preregistration.json`, `selection.json`, `heldout_eval.json`, `verdict.json` | notebook 10 | training continues and `metrics.jsonl` grows; the test is not scored twice; the registration is refused if a checkpoint already exists |
| `releases/implicate_v3_main/` with `model.ctsn`, `native_parity.json`, `metrics.jsonl`, `manifest.json` | notebook 10 | overwritten |
| `runs/prover_l4/` with `commit.txt`, `registered/`, checkpoints, `frozen.json`, `report.json` | notebook 08 | finished stages are skipped; every session uses the commit written in `commit.txt` |

### The run `implicate_v3_main`

The registered configuration is called `implicate_v3_physics_identifiable`. The notebook named the folders after the arm `main`. Both names mean the same run. Do not run the notebook on these folders again.

| File | Size | Content |
|---|---|---|
| `runs/implicate_v3_main/preregistration.json` | 5 kB | gates and plan, 27 December 2026, 17:27:33 UTC, before the training |
| `runs/implicate_v3_main/checkpoints/best.pt`, `latest.pt` | 559.2 MB each | weights; the best evaluation is the last one, step 50,000 |
| `runs/implicate_v3_main/config.yaml`, `run_state.json`, `metrics.jsonl` | below 40 kB | configuration, last state, complete log |
| `runs/implicate_v3_main/selection.json` | 0.4 MB | decoding rules, chosen on validation records |
| `runs/implicate_v3_main/heldout_eval.json`, `heldout_rows.jsonl` | 1.0 MB, 32.2 MB | report and one line per record and method; `heldout_rows.jsonl.xz` is a compressed copy |
| `runs/implicate_v3_main/verdict.json` | 3 kB | five gates met, G4 and G7 not met |
| `releases/implicate_v3_main/model.ctsn` | 177.2 MiB | weights for the C++ runtime, SHA-256 `e28982d749c2ee72d8e10d4c6bdb302c25c904274de182b05d0a09400fdf4cda` |
| `releases/implicate_v3_main/native_parity.json`, `metrics.jsonl`, `manifest.json` | below 40 kB | comparison with PyTorch, copy of the log, checksums and verdict |

The post hoc analysis made four more files, stored in `benchmarks/implicate_v3_lists/` since 28 December 2026: `tuning.json`, `lists.json`, `lists_rows.jsonl` and `audit.json`. `scripts/implicate_v3_heldout.py` needs them and the files above to build `benchmarks/results/implicate_v3_physics.json`, which holds the SHA-256 of all of them. They can be regenerated without weights ([REPRODUCIBILITY.md](REPRODUCIBILITY.md#9-what-cannot-be-reproduced-here)).

### The comparison with PySINDy and Operon

These files are in `benchmarks/external_baselines/` since 28 December 2026, compressed with `xz`. The sizes are those of the compressed files, the checksums those of the unpacked content.

| File | Size | Content |
|---|---|---|
| `test_scored.jsonl.xz` | 0.4 MB | answers of both tools to 4,140 test records, scored; SHA-256 `a4239f69379168444d84835ca0ba0c914baf0f9a91ebc9c440d92ae423454762` |
| `diagnosis_and_validation.tar.xz` | 2.2 MB | `diagnosis_test.jsonl` and `diagnosis_validation.jsonl`, the post hoc diagnosis of PySINDy, and `validation.jsonl`, the validation records of the tuning |
| `pysindy_all.jsonl.xz` | 6.6 MB | all settings of PySINDy on the validation records, from which the final protocol was chosen; SHA-256 `225c53e141f67ba3c6518b4500032571dce68ec038cb11690ad08c84d5b068e8` |
| `operon_all.jsonl.xz` | 4.2 MB | the same for Operon; SHA-256 `199da2370e53149450f667adfa75c0e83f605c203c958184cc43a1c2c588b308` |

`scripts/external_baselines_heldout.py` needs `test_scored.jsonl` and the two files of the diagnosis to build `benchmarks/results/external_baselines.json`, which holds their SHA-256. The settings are in git (`benchmarks/external_tools/protocol.json`). All files can be repeated without weights ([REPRODUCIBILITY.md](REPRODUCIBILITY.md#9-what-cannot-be-reproduced-here)), but the test tier was scored once and the first file is the record of it.

### Rows files

The rows files hold one line per record and method. `scripts/released_models_heldout.py` needs them to build the published result file, so they must not be deleted. The matching files of `closed_list.py` are in `benchmarks/rescored_closed_list/closed_list_runs.tar.xz`. They can also be regenerated without weights; their counts stay the same, but the checksums of the report files change with the time stamps in them.

## Recorded releases

Identifiers and, for the four released models, full checksums are in section 4 of the research log; the checksum of the model of notebook 10 is in the table above. MiB means 1,048,576 bytes; older documents wrote MB for the same numbers.

| Item | Size | Remark |
|---|---|---|
| `releases/implicate_v0_l4/cartesia_v0_l4.ctsn` | 135.01 MiB | 35,275,776 parameters |
| `releases/implicate_v1_l4/cartesia_v1_l4.ctsn` | 135.01 MiB | 35,275,776 parameters |
| `releases/implicate_v2_l4/cartesia_v2_l4.ctsn` | 135.01 MiB | 35,275,776 parameters |
| `releases/implicate_physics_45m/cartesia_physics_45m_l4.ctsn` | 177.15 MiB | 46,286,336 parameters |
| `releases/implicate_v3_main/model.ctsn` | 177.19 MiB | <!--claim v3.parameters-->46,295,040<!--/claim--> parameters; the model of notebook 10 |
| `releases/workstation_v0.7.0/` | 2.30 MiB | archive of v0.7.0; its `cartesian-cli` looks for the Lean checker in the source tree. Do not distribute |
| `releases/paper_v0.5.0/`, `paper_v0.6.0/`, `paper_v0.7.0/` | below 1 MB each | contain withdrawn statements. Do not submit or share |

The defects of the models are described in [research-ai/MODEL_CARDS.md](../research-ai/MODEL_CARDS.md), those of the corpora in [research-ai/DATASHEETS.md](../research-ai/DATASHEETS.md).

## Notebooks

Use the notebooks from the repository. The copies in `notebooks/` date from 24 and 25 December and belong to v0.7.0 or earlier: numbers 02 to 07 contain the defects listed in the changelog, and 07 is withdrawn. Notebooks 08, 09 and 10 are not in this folder.

## Planned but never created

Earlier documents named these data sets. No program in the repository writes them, and the registry does not contain them: `math_symbolic_v0_10m`, `sketch_primitives_v0`, `pde_trajectories_v1`, `gr_geodesics_v1`, `physics_pde_v1_5m`, `lean4_prooftrees_v2`, `rewrite_cert_corpus_v1.parquet`, `implicit_1k.parquet`, `cartesian_pde_eval.parquet`, `cartesian_pub_v1`. The whole vault uses compressed JSON lines; there is no Parquet file.

## Rules

1. Do not overwrite the `best.pt` of a finished run or a report. During training the trainer replaces its own `latest.pt` and `best.pt`, through a temporary file that is renamed.
2. A data set without `manifest.json` is incomplete and is not used.
3. Do not edit files of a finished run. Notebook 10 compares the registration with its checksum and stops if it was changed.
4. The identifiers in the research log are public, because the repository is. The checkpoints, the `.ctsn` files and the folders that were listed on 27 December are private, so nobody else can open them. Statements that a reader can download them would be wrong until they are shared.
