# Implicate: neural symbolic regression, and an inductive prover

`Implicate` is a transformer (`CartesiaNet`) that maps 64 numeric points and a 64×64 image to one symbolic expression: a function, an implicit curve, a derivative, a partial differential equation or a Hamiltonian. It starts from random weights and is trained on synthetic data generated in this directory. The directory also holds the prover for inductive theorems (Phase 7 of the roadmap).

**What it can and cannot do.** In our tests the network recognizes structures that occur in its training data. For known physical laws it is as good as, and not better than, fitting every known law and choosing the best. It did not produce a physical law of a new structure as its first answer. All data are synthetic. Details are in [docs/RESULTS.md](../docs/RESULTS.md#learning-implicate) and [docs/LIMITATIONS.md](../docs/LIMITATIONS.md#learning-implicate).

- [MODEL_CARDS.md](MODEL_CARDS.md): every trained model, its scores and known defects
- [DATASHEETS.md](DATASHEETS.md): every training corpus and its known defects
- [docs/METHODS.md](../docs/METHODS.md#14-neural-symbolic-regression): network, data, metrics and baselines

Datasets, checkpoints and reports are kept in a *vault*, a folder outside git: `./local_vault`, any directory given with `--vault-root`, or a Google Drive folder ([docs/DRIVE_VAULT.md](../docs/DRIVE_VAULT.md)).

## Requirements

Python 3.10 or later. The tokenizer, the data generators, the exporter and the refinement benchmarks run with the standard library. Training and evaluation need NumPy and PyTorch. The Lean programs need the build of [`engines/axioma`](../engines/axioma), the C++ bridge a C++23 compiler.

## Files in `cartesian_ai/`

| File | Purpose |
|---|---|
| `tokenizer.py` | <!--claim tokenizer.vocabulary-->292<!--/claim--> tokens; a number is a sign, two mantissa tokens and an exponent. A mask allows only well-formed prefix expressions during decoding, so 100 % validity is a property of the mask and not of a trained model. |
| `model_spec.py` | Encoder for points, encoder for the image, autoregressive decoder. `num_numeric_dims` is 2 for (x, y) and 3 for (x, t, u) or (t, q, p). |
| `data_factory.py` | Generator of functions, implicit curves and derivatives |
| `physics_data.py` | Physics corpus v1: 16 systems whose coefficients can be identified from the input, and composite laws. Use this for new runs. |
| `pde_data.py` | Physics corpus v0, frozen. It has a known defect and is kept only to score the released models. |
| `canonical.py`, `splits.py` | Normal form of targets; split by the hash of that form |
| `train.py` | Trainer with atomic checkpoints, exact resume, and a check that refuses held-out records |
| `evaluate.py`, `scoring.py`, `identification.py` | Held-out evaluation, metrics, refinement of constants, baselines |
| `reranking.py` | Beam search over structures; selection by an information criterion; tuning of its rules on validation records |
| `prereg.py` | Gates written before a training run and judged once afterwards |
| `structure_search.py` | Enumerative search without a network |
| `eval_closed_loop.py`, `feynman_bench.py` | Refinement of constants from the **true** structure; `feynman_bench.py --mode search` searches for the structure |
| `bench_ai.py` | Grammar mask and tokenizer |
| `export_native.py`, `native_bridge.py` | Export to `.ctsn`, the file format of the C++ runtime; access to the C++ engines from Python |
| `lean_proof_factory.py`, `lean_prover_bench.py` | Tests of the Lean checker with generated rewrite chains and with hand-written proofs. Neither involves a model. |
| `drive_vault.py`, `pull_l4_results.py` | Vault layout; import of results from notebook runs |
| `eval_neural_plus_lm.py` | Earlier evaluation of the released models on functions, curves and derivatives |

## Workflow

`VAULT` is a directory of your choice. These are the commands of the CPU reference run. The model has <!--claim cpu_model.parameters-->672,576<!--/claim--> parameters; training took about ten minutes on one core.

```bash
# 1. Data
python3 research-ai/cartesian_ai/physics_data.py --dataset-id physics_v1_cpu --num-samples 24000 --shard-size 2000 --seed 41 --vault-root VAULT
python3 research-ai/cartesian_ai/data_factory.py --dataset-id math_v1_cpu --num-samples 12000 --shard-size 2000 --seed 42 --disambiguate-tasks --vault-root VAULT

# 2. Training; the same command continues an interrupted run exactly
python3 research-ai/cartesian_ai/train.py --config research-ai/configs/implicate_v3_cpu_small.yaml --run-name cpu_small --vault-root VAULT

# 3. Choose the decoding rules on validation records
python3 research-ai/cartesian_ai/reranking.py --checkpoint VAULT/runs/cpu_small/checkpoints/best.pt --vault-root VAULT --per-type 40 --out selection.json

# 4. Score held-out records, with baselines and 95 % intervals
python3 research-ai/cartesian_ai/evaluate.py --checkpoint VAULT/runs/cpu_small/checkpoints/best.pt --vault-root VAULT \
    --selection selection.json --sr-bench benchmarks/cartesian_sr_bench.json --out report.json --rows-out rows.jsonl

# 5. Compare the C++ runtime with PyTorch on this model
python3 research-ai/tests/test_native_parity.py --measure --checkpoint VAULT/runs/cpu_small/checkpoints/best.pt --prompts 1000 --decode 60
```

`scripts/reproduce_paper.sh --with-models` runs steps 1, 2 and 4 without `--selection`, that is with the default beam search, and compares the counts with the published file.

To score a released checkpoint on its original validation records, which are regenerated from their seeds and compared with published records first:

```bash
python3 research-ai/cartesian_ai/evaluate.py --checkpoint best.pt --vault-root VAULT --legacy-preset physics-45m --out report.json
```

## Physics corpus v1

**Fields:** heat, heat with decay, advection–diffusion, wave, Klein–Gordon, damped wave, Burgers, Korteweg–de Vries, Fisher–KPP, Allen–Cahn. **Trajectories:** harmonic oscillator, Duffing, double well, pendulum, pendulum with a spring, radial Kepler. **Composite laws** (optional): one to three terms with random coefficients. Coupled oscillators are not included, because one trajectory would need five input columns.

The window in space and time is fixed for each system and is part of the input. Targets are full equations. Each record carries noise of 0, 0.5, 1 or 3 % of the standard deviation. A record is accepted only if least squares on the noise-free network input recovers its coefficients within 5 %.

## Held-out sets

| Set | Withheld from training | Default |
|---|---|---|
| `test_unseen_constants` | this set of constants | 5 % of targets, by hash |
| `test_unseen_skeleton` | the structure | Klein–Gordon, pendulum with a spring, and 8 % of structures by hash |
| `test_unseen_family` | the generating family | Korteweg–de Vries, radial Kepler, lemniscate, derivatives of logarithms |

`train.py` derives the set of every record again before training and stores the split, with the hashes of all training targets, in the checkpoint. `evaluate.py` refuses to score a target found among them.

## Result of the CPU reference run

Records recovered with the default beam search: the structure is right, and the refitted law agrees with the true one (R² ≥ 0.999; for curves, a distance of at most 10⁻³).

| Held out | Network | Nearest training record | Sparse regression, physics only |
|---|---|---|---|
| constants | <!--claim cpu_model.unseen_constants.model.recovered-->450/600<!--/claim--> | <!--claim cpu_model.unseen_constants.nearest_neighbour.recovered-->372/600<!--/claim--> | <!--claim cpu_model.unseen_constants.sparse_regression.recovered-->429/480<!--/claim--> |
| structures | <!--claim cpu_model.unseen_skeleton.model.recovered-->0/200<!--/claim--> | <!--claim cpu_model.unseen_skeleton.nearest_neighbour.recovered-->0/200<!--/claim--> | <!--claim cpu_model.unseen_skeleton.sparse_regression.recovered-->52/80<!--/claim--> |
| families | <!--claim cpu_model.unseen_family.model.recovered-->0/160<!--/claim--> | <!--claim cpu_model.unseen_family.nearest_neighbour.recovered-->0/160<!--/claim--> | <!--claim cpu_model.unseen_family.sparse_regression.recovered-->72/80<!--/claim--> |

No expression was exact, constants included: <!--claim cpu_model.unseen_constants.model.exact-->0/600<!--/claim-->. The default beam search confuses the heat and wave equations with larger laws. The rules of step 3 repair this: with them the network recovers 560 of 600 records with new constants, among them 459 of 480 physics records. A list of all 11 physical structures in the training data, fitted without a network, recovers 461 (`benchmarks/results/implicate_cpu_reference.json`). A second seed, runs with composite laws and the behaviour on unseen structures are in [docs/RESULTS.md](../docs/RESULTS.md#unseen-structures).

## Released checkpoints

The weights of v0, v1, v2 (35.3 million parameters) and physics-45m (46.3 million) are in the Drive vault, not in git. Their published scores are not held-out scores: <!--claim baseline45m.in_training-->55/66<!--/claim--> records of the physics-45m evaluation were training records. Heat and wave coefficients could not be learned from their corpus. See [MODEL_CARDS.md](MODEL_CARDS.md) before using them.

## Configurations

| File in `configs/` | Use |
|---|---|
| `implicate_v3_cpu_small.yaml`, `implicate_v3_cpu_composite.yaml` | CPU reference runs |
| `implicate_v3_physics_identifiable.yaml` | 46.3 million parameters on the corrected corpus; **not trained** |
| `implicate_v0_nano.yaml`, `implicate_v0_l4.yaml`, `implicate_v1_l4_regularized.yaml`, `implicate_v2_l4_disambiguated.yaml`, `implicate_v1_physics_45m.yaml` | earlier configurations; the last four belong to the released checkpoints |

## Notebooks

| Notebook in `notebooks/` | State |
|---|---|
| `00_cartesian_colab_bootstrap.ipynb` | creates the vault |
| `01_train_implicate_nano.ipynb` | small training run on functions and curves |
| `02` to `06` | historical record of the released runs; they refuse to run unless `LEGACY = True` |
| `08_l4_inductive_prover.ipynb` | training of the inductive prover on a GPU; **not yet run** |
| `09_rescore_released_checkpoints.ipynb` | held-out scores of the released checkpoints; needs their weights; **not yet run on them** |
| `10_l4_physics_identifiable_v3.ipynb` | training on the corrected corpus with gates registered beforehand; tested without a GPU in dry mode, **not yet run** |

## Inductive prover

`cartesian_ai/prover/` searches for proofs of equations about recursive functions on numbers, truth values, lists and trees. A small network, trained from random weights, ranks induction, case analysis, unfolding and rewriting steps; Lean checks every finished proof. The question is whether the network does better than five symbolic policies with the same actions and the same number of steps. The gates and test theorems are registered before the training.

```bash
cd research-ai
python3 -m cartesian_ai.prover.pipeline --profile cpu --out RUN_DIR
```

Method: [docs/METHODS.md](../docs/METHODS.md#17-inductive-prover-phase-7). Gates and result: [docs/RESULTS.md](../docs/RESULTS.md#inductive-prover).

Result: PENDING-PROVER-RESULT

## Tests

```bash
python3 -m unittest discover -s research-ai/tests -t research-ai
```

Tests that need NumPy or PyTorch are skipped if these are missing. `CARTESIAN_RUN_NOTEBOOKS=1` adds dry runs of notebooks 00, 09 and 10.
