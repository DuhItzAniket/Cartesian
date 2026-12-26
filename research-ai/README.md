# Axis 6: `Implicate`, a neuro-symbolic model for expressions and physical laws

`Implicate` (`CartesiaNet`) is a transformer that maps numeric points and a 64x64 raster to a symbolic expression in prefix form. It is trained from random initialization on synthetic data generated in this directory. Datasets, checkpoints and reports live in a vault, either `./local_vault` or a Google Drive folder.

## Components

| File | Purpose |
|---|---|
| `cartesian_ai/tokenizer.py` | 292 tokens; numbers use sign, two mantissa tokens and an exponent. A stack mask allows only syntactically valid prefix expressions during decoding, so 100% syntactic validity is a property of the mask, not of the trained model. |
| `cartesian_ai/model_spec.py` | Point encoder, raster encoder and autoregressive decoder. `num_numeric_dims` is 2 for `(x, y)` and 3 for `(x, t, u)` or `(t, q, p)`. |
| `cartesian_ai/data_factory.py` | Explicit functions, implicit curves and derivatives. |
| `cartesian_ai/physics_data.py` | Physics corpus v1: 16 PDE and Hamiltonian systems with identifiable coefficients. Use this for new runs. |
| `cartesian_ai/pde_data.py` | Physics corpus v0, frozen so that the released checkpoints can be re-scored. See the defect below. |
| `cartesian_ai/canonical.py`, `splits.py` | Normal form of targets and the split by hash of that normal form. |
| `cartesian_ai/train.py` | Trainer with atomic checkpoints, exact resume and a guard against held-out records. |
| `cartesian_ai/evaluate.py`, `scoring.py`, `identification.py` | Held-out evaluation, metrics, constant refinement and classical baselines. |
| `cartesian_ai/structure_search.py` | Enumerative structure search, no network. |
| `cartesian_ai/eval_closed_loop.py`, `feynman_bench.py` | Constant refinement starting from the **true** structure. |
| `cartesian_ai/export_native.py`, `native_bridge.py` | `.ctsn` export and the C++ bridge. |

## Known limits of the released checkpoints (v0, v1, v2, physics-45m)

- **Heat and wave coefficients could not be learned.** Corpus v0 scaled the time window with the coefficient and gave the model no time axis, so records with different labels had byte-identical inputs (heat with D >= 0.25, and every wave record).
- **Their validation split shares targets with training.** Records were shuffled and cut at 10%. The physics-45m corpus, for example, has 40 distinct skeletons in 200,000 records, so validation measures interpolation of constants in known templates.
- **Most records scored in the published evaluation were training records.** The notebooks and the earlier `eval_neural_plus_lm.py` sampled whole shards. For physics-45m, 55 of the 66 beam-evaluation records and 54 of the 64 ablation records belong to the training part of the split.
- The 24/24 (SR-Bench) and 30/30 (Feynman) figures are constant refinement from the true structure. They involve no network and no search.

`evaluate.py` can re-score these checkpoints fairly: it regenerates the original corpus from its seeds, checks it against published records, and scores validation records only.

## Workflow

```bash
# 1. Data
python3 research-ai/cartesian_ai/physics_data.py --dataset-id physics_v1_cpu --num-samples 24000 --shard-size 2000 --seed 41 --vault-root VAULT
python3 research-ai/cartesian_ai/data_factory.py --dataset-id math_v1_cpu --num-samples 12000 --shard-size 2000 --seed 42 --disambiguate-tasks --vault-root VAULT

# 2. Training; rerun the same command after an interruption to continue exactly
python3 research-ai/cartesian_ai/train.py --config research-ai/configs/implicate_v3_cpu_small.yaml --run-name cpu_small --vault-root VAULT

# 3. Held-out evaluation with baselines and 95% intervals
python3 research-ai/cartesian_ai/evaluate.py --checkpoint VAULT/runs/cpu_small/checkpoints/best.pt --vault-root VAULT \
    --sr-bench benchmarks/cartesian_sr_bench.json --out report.json

# Re-score a released checkpoint on its original validation split
python3 research-ai/cartesian_ai/evaluate.py --checkpoint best.pt --vault-root VAULT --legacy-preset physics-45m --out report.json

# Structure search without a network
python3 research-ai/cartesian_ai/feynman_bench.py --mode search
```

`configs/implicate_v3_physics_identifiable.yaml` is the 46.3M-parameter configuration for the new corpus. It has not been trained.

## Physics corpus v1

Fields: heat, heat with decay, advection-diffusion, wave, Klein-Gordon, damped wave, Burgers, KdV, Fisher-KPP, Allen-Cahn. Trajectories: harmonic, Duffing, double well, pendulum, pendulum with spring, radial Kepler. Coupled oscillators are not included, because one trajectory needs five input columns.

The space-time window is fixed per system and part of the input. Targets are full equations, so `u_t` and `u_tt` laws differ. Each record carries observation noise of 0, 0.5, 1 or 3% of the standard deviation. A record is accepted only if weak-form least squares recovers its coefficients within 5% from the noise-free network input.

## Held-out tiers

| Tier | Withheld from training | Default |
|---|---|---|
| `test_unseen_constants` | this set of constants | 5% of targets by hash |
| `test_unseen_skeleton` | the skeleton | Klein-Gordon, pendulum with spring, and 8% of skeletons by hash |
| `test_unseen_family` | the generating family | KdV, radial Kepler, lemniscate, derivatives of logarithms |

`train.py` re-derives the tier of every record before training and stores the split, with the hashes of all training targets, in the checkpoint. `evaluate.py` refuses to score a target found among them.

## Reference run of the pipeline (small CPU model)

The commands under Workflow were run once, with the 672,576-parameter `implicate_v3_cpu_small` model trained for 3,000 steps on 23,794 records. The run was stopped at step 84 and resumed. It checks the pipeline and is not a competitive result. Evaluation used beam 3 and at most 40 records per tier and sample type, with data at all four noise levels. "Recovered" means that the skeleton is right and the refitted law has R² >= 0.999 against the true one (for curves, distance <= 1e-3).

| Tier | Method | Exact | Skeleton | Recovered |
|---|---|---|---|---|
| Unseen constants | model | 0/600 | 486/600 | 449/600 |
| | nearest neighbour | 0/600 | 399/600 | 372/600 |
| | constant guess | 0/600 | 147/600 | 121/600 |
| | sparse regression (physics only) | 55/480 | 431/480 | 429/480 |
| Unseen skeleton | model | 0/200 | 0/200 | 0/200 |
| | sparse regression (physics only) | 10/80 | 52/80 | 52/80 |
| Unseen family | model | 0/160 | 0/160 | 0/160 |
| | sparse regression (physics only) | 8/80 | 73/80 | 72/80 |

- A second training from the same seed, without interruption and with regenerated data, gave 489/600 skeletons and 450/600 recovered. The weights differ from the first run: a resumed run is bit-identical only on the same software, hardware and thread count.
- The network did not predict the right skeleton for any record whose skeleton was withheld from training.
- Before refinement, the median relative error of its constants was 17% (nearest neighbour 19%). The accuracy after refinement comes from least squares, not from the network.
- The network confuses nested laws. It gave the right skeleton for 0 of 40 heat records and 4 of 40 wave records, because it adds a decay, advection or damping term. The refitted extra coefficient is then close to zero, but this does not count as recovery.
- Sparse regression uses a term library that contains every term of the generators. Over all physics records it does better than the network in every tier (429 against 373 of 480 for unseen constants). The network does better on Duffing (34 against 16 of 40) and the double well (31 against 18 of 40).
- On Cartesian-SR-Bench, from observations only, the network recovered 6 of 24 problems. One of the 24 targets was in its training set.

`feynman_bench.py --mode search`, without a network, found the structure of 28 of 30 formulas from clean data and 25 of 30 at 1% noise. Its candidate family was designed with these formulas in view.

## Tests

```bash
python3 -m unittest discover -s research-ai -p 'test_*.py'
```

Tests that need PyTorch or NumPy are skipped when these are missing.
