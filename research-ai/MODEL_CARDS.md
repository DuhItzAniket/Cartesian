# Model cards

One card per checkpoint. "Released" means that the weights are in the Drive vault. They are not in git, and they were not available when these cards were written. Numbers on released checkpoints therefore come from the published reports in `benchmarks/results/`, not from new measurements. `notebooks/09_rescore_released_checkpoints.ipynb` produces held-out scores for them.

## Common to all checkpoints

- **Architecture.** `CartesiaNetV0` (`cartesian_ai/model_spec.py`): transformer encoders over 64 points and over patches of a 64x64 raster, and an autoregressive decoder over 292 tokens. Random initialization; no pretrained weights.
- **Task.** Maps points and a raster to one expression: a function, an implicit curve, a derivative, a PDE or a Hamiltonian. A task token selects which.
- **Intended use.** Research on symbolic regression with synthetic data, and as input to constant refinement. **Not intended** for conclusions about measured data, or for any use where a wrong law matters: the model always returns a well-formed expression, whether or not it is right, and it gives no calibrated confidence.
- **Syntactic validity of 100%** is a property of the grammar mask during decoding. An untrained network has it too.
- **Precision of constants.** The network itself predicts constants coarsely (median error 17% for the CPU reference model). Accurate constants in any report come from least squares after decoding.
- **License.** That of the repository (MIT).
- **Training data.** Synthetic, see `DATASHEETS.md`.

## Released checkpoints: known defects

These apply to v0, v1, v2 and physics-45m.

1. **Heat and wave coefficients cannot have been learned.** Inputs with different labels were identical (heat with D >= 0.25, every wave record).
2. **The published scores are not held-out scores.** The evaluation cells sampled whole shards, of which 90% was training data. For physics-45m, 55 of 66 and 54 of 64 scored records were training records.
3. **24/24 on Cartesian-SR-Bench and 30/30 on Feynman are not results of these models.** They are constant refinement from the true structure, without a network.
4. **The input has no time axis**, so PDE laws cannot be refitted to it, and first-order and second-order laws are told apart only by their training templates.
5. Baselines were not reported. On the validation part of the physics-45m corpus, copying the nearest training record gives the right skeleton for 495 of 588 records whose target does not occur in training, without any network.

| | v0 | v1 | v2 | physics-45m |
|---|---|---|---|---|
| Run in the vault (`runs/`) | `l4_implicate_v1` (sic) | `l4_implicate_v1_200k` | `l4_implicate_v2_300k` | `l4_implicate_physics_45m` |
| Native file (`releases/`) | `implicate_v0_l4/cartesia_v0_l4.ctsn` | `implicate_v1_l4/cartesia_v1_l4.ctsn` | `implicate_v2_l4/cartesia_v2_l4.ctsn` | `implicate_physics_45m/cartesia_physics_45m_l4.ctsn` |
| Notebook, configuration | 03, `implicate_v0_l4.yaml` | 04, `implicate_v1_l4_regularized.yaml` | 05, `implicate_v2_l4_disambiguated.yaml` | 06, `implicate_v1_physics_45m.yaml` |
| Parameters | 35,275,776 | 35,275,776 | 35,275,776 | 46,286,336 |
| Corpus | 20,000 records | 200,000 | 300,000 | 200,000 |
| Steps, best step | 20,000, 1,500 | 25,000, 22,500 | 30,000, 30,000 | 25,000, 24,500 |
| Best validation loss (random split) | 0.560 | 0.296 | 0.260 | 0.389 |
| Published exact match, mostly on training records | 1/32 | 22/64 | 25/64 | 3/66; 0/48 on the six physics systems |
| Task token separates f from f' | no | no | yes | yes |
| Held-out scores | not measured | not measured | not measured | not measured |
| Parity of the C++ runtime on these weights | not measured | not measured | not measured | not measured |

Further remarks:

- **v0** overfits: the training loss fell to 0.0006 while the validation loss rose from 0.560 to 1.809. Only `best.pt` (step 1,500) should be used.
- **v1** sometimes returns the derivative for a function query, because both tasks share a token.
- **v2** has separate task tokens and the lowest validation loss, but on another corpus than the others. No held-out comparison between the checkpoints exists.
- **physics-45m** has the largest share of defective records: 120,000 of its 200,000 records are physics records of corpus v0, and one third of these are heat or wave. Do not cite it as evidence of PDE or Hamiltonian discovery.

A 64,815,360-parameter prover configuration (`implicate_v2_prover_65m.yaml`) exists. No weights and no results of it have been released.

## CPU reference runs (not released; reproducible from this repository)

Three runs with 672,576 parameters, 3,000 steps each. They check the pipeline and compare decoding rules. They are not competitive models.

| Run | Configuration | Training data | Validation loss |
|---|---|---|---|
| `cpu_small` | `implicate_v3_cpu_small.yaml` | 16 named systems and mathematics, 23,794 records after the split | 0.705 |
| `cpu_seed2027` | the same with seed 2027 | the same | 0.690 |
| `cpu_composite` | `implicate_v3_cpu_composite.yaml` | the same plus 8,000 records of composite laws, 30,271 after the split | 0.760 (on another validation set) |

Recovered records on the test tiers, at most 40 per type, data at four noise levels. "Recovered" means the right skeleton and R² >= 0.999 against the true law after the constants were refitted to the input.

| Tier | Method | `cpu_small` | `cpu_seed2027` | `cpu_composite`, same records |
|---|---|---|---|---|
| Unseen constants (600) | network, first hypothesis | 449 | 474 | 371 |
| | network with `model_selected` | 560 | 561 | 555 |
| | nearest training record | 372 | 372 | 351 |
| ... physics only (480) | `model_selected` | 459 | 460 | 459 |
| | sparse regression, same criterion | 429 | 429 | 429 |
| Unseen skeletons (200) | network, first hypothesis | 0 | 10 | 0 |
| | network with `model_selected` | 0 | 5 | 0 |
| ... physics only (80) | `model_recombined` | 27 | 28 | 48 |
| | sparse regression, same criterion | 54 | 54 | 54 |
| Unseen families (160) | network, every method | 0 | 0 | 0 |
| ... physics only (80) | sparse regression, same criterion | 75 | 75 | 75 |

The selection rules were chosen on 600 validation records of `cpu_small` and used unchanged for the other two runs.

Known defects and limits:

- **The network recognizes structures; it hardly composes new ones.** Across the three runs it wrote a structure withheld from training for 10 of 600 records, all of them derivatives and all in one run. More varied training laws did not change this. They only made the terms it proposes more useful to the regression in `model_recombined` (48 against 27 of 80, exact McNemar p = 0.001).
- **On withheld physical structures no method that uses the network beats sparse regression without one** (54 of 80 against 27, 28 and 48; for `cpu_composite` the difference is not significant, p = 0.31). The term library of the regression contains all terms of the generators, which is an advantage for it.
- **The default beam search of `train.py` and of the C++ runtime prefers laws with a spurious term.** For `cpu_small` it returns the right skeleton for 0 of 40 heat and 4 of 40 wave records; `model_selected` returns it for 39 and 40. The structure beam exists in Python only.
- Raw constants have a median error of 14 to 17%.
- The C++ runtime agrees with PyTorch on the `cpu_small` weights: largest logit difference 1.5e-5 over 1,000 prompts in FP32. INT8 deviates by up to 0.50 and changes 5 of 60 greedy sequences.

## Planned: `implicate_v3_physics_identifiable`

46,295,040 parameters. **Not trained.** Notebook 10 trains it, with gates registered before training. No claim about it can be made until its `verdict.json` exists.
