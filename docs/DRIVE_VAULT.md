# Google Drive vault

Data sets, checkpoints, model weights and archives are kept outside git, in a folder called the vault. On Google Drive it is `MyDrive/Cartesian/`. On any other machine it is a local folder of the same layout.

**What was confirmed.** On 27 December 2026 the folder was listed. The four `best.pt` and `latest.pt` files, the four `.ctsn` files, the folders of the five corpora and of all releases, and notebooks 00 to 07 are where the registry in section 4 of [RESEARCH_LOG.md](RESEARCH_LOG.md) says. Names, sizes and folders were compared; the `.ctsn` files were not downloaded, so their checksums were not checked, and the shards of the corpora and the archives and PDF files were not listed one by one. Later on the same day notebook 09 read all four `best.pt` files. Their SHA-256 is in `benchmarks/results/released_models_heldout.json` under `checkpoint`.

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
| `datasets/physics_v1_200k/`, `physics_v1_composite_80k/`, `math_v1_200k/` | notebook 10 | generated once by the notebook, which was started on 27 December 2026 |
| `releases/*/cartesia_*.ctsn` | timing of the C++ runtime (`test_implicate_rt --bench-factors`) | no timing. Notebook 09 does not need these files; it exports from the checkpoint |

The four `best.pt` files (423.6 MB each for v0, v1 and v2, 555.7 MB for physics-45m) cannot be regenerated, because a new training run on a GPU would not give the same weights. They need a second copy.

Each of these four runs also has a file `metrics.jsonl` of about 1 kB or less. Notebooks 03 to 06 appended one summary per run of a cell to it; it is not a log of the training. The trainer of that time stored only the last measurements in `run_state.json`. The published loss curves were rebuilt from the revisions of that file that Drive had kept. For v2 only the last point was published, although 60 revisions were counted; whether Drive still has them was not checked. The present trainer appends every evaluation to `metrics.jsonl`. `read_metrics` in `research-ai/cartesian_ai/metrics_log.py` reads both kinds of file.

## What the present code writes

| Path in the vault | Written by | Behaviour on a second run |
|---|---|---|
| `benchmarks/rescored/implicate_<checkpoint>.json` and `..._rows.jsonl` | notebook 09 | an existing report is kept; move it away to score again. The reports of 27 December 2026 for `v0`, `v1`, `v2` and `physics-45m` are there; the published result file holds their SHA-256 |
| `runs/implicate_v3_<arm>/` with `preregistration.json`, `selection.json`, `heldout_eval.json`, `verdict.json` | notebook 10 | training continues and `metrics.jsonl` grows; the test is not scored twice; the registration is refused if a checkpoint already exists |
| `releases/implicate_v3_main/` with `model.ctsn`, `native_parity.json`, `metrics.jsonl`, `manifest.json` | notebook 10 | overwritten |
| `runs/prover_l4/` with `commit.txt`, `registered/`, checkpoints, `frozen.json`, `report.json` | notebook 08 | finished stages are skipped; every session uses the commit written in `commit.txt` |

The rows files hold one line per record and method. `scripts/released_models_heldout.py` needs them to build the published result file, so they must not be deleted. The matching files of `closed_list.py` are in `benchmarks/rescored_closed_list/closed_list_runs.tar.xz`. They can also be regenerated without weights; their counts stay the same, but the checksums of the report files change with the time stamps in them.

## Recorded releases

Identifiers and, for the models, full checksums are in section 4 of the research log. MiB means 1,048,576 bytes; older documents wrote MB for the same numbers.

| Item | Size | Remark |
|---|---|---|
| `releases/implicate_v0_l4/cartesia_v0_l4.ctsn` | 135.01 MiB | 35,275,776 parameters |
| `releases/implicate_v1_l4/cartesia_v1_l4.ctsn` | 135.01 MiB | 35,275,776 parameters |
| `releases/implicate_v2_l4/cartesia_v2_l4.ctsn` | 135.01 MiB | 35,275,776 parameters |
| `releases/implicate_physics_45m/cartesia_physics_45m_l4.ctsn` | 177.15 MiB | 46,286,336 parameters |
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
