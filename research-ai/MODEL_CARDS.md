# Model cards

One card per checkpoint. Methods and terms are explained in [METHODS.md, section 14](../docs/METHODS.md#14-neural-symbolic-regression). "Released" means that the weights are in the Drive vault. They are not in git, and they were not available when these cards were written. Numbers on released checkpoints therefore come from the published reports in `benchmarks/results/`, not from new measurements. `notebooks/09_rescore_released_checkpoints.ipynb` produces held-out scores for them.

## Common to all checkpoints

- **Architecture.** `CartesiaNetV0` (`cartesian_ai/model_spec.py`): transformer encoders over 64 points and over patches of a 64x64 raster, and an autoregressive decoder over 292 tokens. Random initialization; no pretrained weights.
- **Task.** Maps points and a raster to one expression: a function, an implicit curve, a derivative, a PDE or a Hamiltonian. A task token selects which.
- **Intended use.** Research on symbolic regression with synthetic data, and as input to constant refinement. **Not intended** for conclusions about measured data, or for any use where a wrong law matters: the model always returns a well-formed expression, whether or not it is right, and it gives no calibrated confidence.
- **Syntactic validity of 100%** is a property of the grammar mask during decoding. An untrained network has it too.
- **Precision of constants.** The network itself predicts constants coarsely (median error 14 to 17% for the CPU reference models). Accurate constants in any report come from least squares after decoding.
- **License.** That of the repository (MIT).
- **Training data.** Synthetic, see `DATASHEETS.md`.

## Released checkpoints: known defects

These apply to v0, v1, v2 and physics-45m.

1. **Heat and wave coefficients cannot have been learned.** Inputs with different labels were identical (every wave record, and heat with D >= 0.25, where D was drawn from 0.15 to 1.8).
2. **The published scores are not held-out scores.** The evaluation cells sampled whole shards, of which 90% was training data. For physics-45m, 55 of 66 and 54 of 64 scored records were training records.
3. **24/24 on Cartesian-SR-Bench and 30/30 on Feynman are not results of these models.** They are constant refinement from the true structure, without a network.
4. **The input has no time axis**, so PDE laws cannot be refitted to it, and first-order and second-order laws are told apart only by their training templates.
5. Baselines were not reported. On the validation part of the physics-45m corpus, copying the nearest training record gives the right skeleton for 495 of 588 records whose target does not occur in training, without any network.

| | v0 | v1 | v2 | physics-45m |
|---|---|---|---|---|
| Run in the vault (`runs/`) | `l4_implicate_v1` (sic) | `l4_implicate_v1_200k` | `l4_implicate_v2_300k` | `l4_implicate_physics_45m` |
| Native file (`releases/`) | `implicate_v0_l4/cartesia_v0_l4.ctsn` | `implicate_v1_l4/cartesia_v1_l4.ctsn` | `implicate_v2_l4/cartesia_v2_l4.ctsn` | `implicate_physics_45m/cartesia_physics_45m_l4.ctsn` |
| Notebook, configuration | 03, `implicate_v0_l4.yaml` | 04, `implicate_v1_l4_regularized.yaml` | 05, `implicate_v2_l4_disambiguated.yaml` | 06, `implicate_v1_physics_45m.yaml` |
| Parameters | <!--claim model.v0_20k.parameters-->35,275,776<!--/claim--> | <!--claim model.v1_200k.parameters-->35,275,776<!--/claim--> | <!--claim model.v2_300k.parameters-->35,275,776<!--/claim--> | <!--claim model.physics_46m.parameters-->46,286,336<!--/claim--> |
| Corpus | 20,000 records | 200,000 | 300,000 | 200,000 |
| Steps, best step | 20,000, 1,500 | 25,000, 22,500 | 30,000, 30,000 | 25,000, 24,500 |
| Best validation loss (random split) | <!--claim training.v0_20k.best_loss-->0.560<!--/claim--> | <!--claim training.v1_200k.best_loss-->0.296<!--/claim--> | <!--claim training.v2_300k.best_loss-->0.260<!--/claim--> | <!--claim training.physics_46m.best_loss-->0.389<!--/claim--> |
| Published exact match, mostly on training records | 1/32 | 22/64 | 25/64 (another selection of records, from the refinement report) | 3/66; 0/48 on the six physics systems |
| Task token separates f from f' | no | no | yes | yes |
| Held-out scores | not measured | not measured | not measured | not measured |
| Parity of the C++ runtime on these weights | not measured | not measured | not measured | not measured |

Further remarks:

- **Loss curves.** No run kept a complete log. The curves in `benchmarks/results/l4_*_snapshot.json` and `l4_training_snapshot.json` were rebuilt from stored states: complete for v0 and physics-45m, 28 of 50 points for v1, one point for v2.
- **v0** overfits: the training loss fell to <!--claim training.v0_20k.train_loss-->0.0006<!--/claim--> while the validation loss rose from <!--claim training.v0_20k.best_loss-->0.560<!--/claim--> to <!--claim training.v0_20k.last_loss-->1.809<!--/claim-->. Only `best.pt` (step 1,500) should be used.
- **v1** sometimes returns the derivative for a function query, because both tasks share a token.
- **v2** has separate task tokens and the lowest validation loss, but on another corpus than the others. No held-out comparison between the checkpoints exists.
- **physics-45m** has the largest share of defective records: 120,000 of its 200,000 records are physics records of corpus v0, and one third of these are heat or wave. Do not cite it as evidence of PDE or Hamiltonian discovery.

The former prover configuration with 64,815,360 parameters is withdrawn. It was never trained, and the prover figures published with v0.7.0 came from a program that replays hand-written proofs without a model. The present prover is another network; see the last section.

## CPU reference runs (not released; reproducible from this repository)

Four runs with <!--claim cpu_model.parameters-->672,576<!--/claim--> parameters, 3,000 steps each. They check the pipeline and compare decoding rules. They are not competitive models.

The claims ledger holds a separate training of `cpu_small`, made by `scripts/reproduce_paper.sh --with-models` and scored with the token beam: <!--claim cpu_model.unseen_constants.model.recovered-->450/600<!--/claim--> recovered on unseen constants, <!--claim cpu_model.unseen_skeleton.model.recovered-->0/200<!--/claim--> on unseen skeletons and <!--claim cpu_model.unseen_family.model.recovered-->0/160<!--/claim--> on unseen families. Its sparse regression chooses the number of terms by a fixed factor instead of the information criterion used below, and recovers <!--claim cpu_model.unseen_constants.sparse_regression.recovered-->429/480<!--/claim-->. The table below comes from the four runs listed here; the commands are `reranking.py` and `evaluate.py --selection`, see [README.md](README.md).

| Run | Configuration | Training data | Validation loss |
|---|---|---|---|
| `cpu_small` | `implicate_v3_cpu_small.yaml` | 16 named systems and mathematics, 23,794 records after the split | 0.705 |
| `cpu_seed2027` | the same with seed 2027 | the same | 0.690 |
| `cpu_composite` | `implicate_v3_cpu_composite.yaml` | the same plus 8,000 records of composite laws, 30,271 after the split | 0.760 (on another validation set) |
| `cpu_composite_repeat` | the same, trained again with another order of dropout draws | the same | 0.759 |

Recovered records on the test tiers, at most 40 per type, data at four noise levels. "Recovered" means the right skeleton and R² >= 0.999 against the true law after the constants were refitted to the input. All columns use the selection rules chosen on 600 validation records of `cpu_small`.

| Tier | Method | `cpu_small` | `cpu_seed2027` | `cpu_composite`, same records | `cpu_composite_repeat`, same records |
|---|---|---|---|---|---|
| Unseen constants (600) | network, first hypothesis | 449 | 474 | 371 | 359 |
| | network with `model_selected` | 560 | 561 | 555 | 558 |
| | nearest training record | 372 | 372 | 351 | 351 |
| ... physics only (480) | `model_selected` | 459 | 460 | 459 | 458 |
| | no network: every structure of the training records, same criterion (`training_structures_ic`) | 461 | 461 | 438 | 438 |
| | no network: sparse regression over the full library, same criterion | 430 | 430 | 430 | 430 |
| Unseen skeletons (200) | network, first hypothesis | 0 | 10 | 0 | 7 |
| | network with `model_selected` | 0 | 5 | 0 | 8 |
| ... physics only (80) | `model_recombined` | 27 | 28 | 48 | 60 |
| | no network: sparse regression, same criterion | 54 | 54 | 54 | 54 |
| Unseen families (160) | network, every method | 0 | 0 | 0 | 0 |
| ... physics only (80) | sparse regression, same criterion | 75 | 75 | 75 | 75 |

Known defects and limits:

- **On known physical structures the network adds nothing measurable to a closed list.** `cpu_small` saw 11 physical structures in training. Fitting all 11 and choosing by the same criterion, without a network, recovers 461 of 480 records; `model_selected` recovers 459 (1 against 3 discordant records, exact McNemar p = 0.63). Both beat sparse regression over the full library (430) because they do not consider structures that never occur. The gain of `model_selected` over the first hypothesis is a repair of the beam search.
- With 38 known structures (composite laws in training), `model_selected` recovers 511 and 514 of all 560 physics records and the closed list 507 (p = 0.67 and 0.36). The network does better on the named systems (459 and 458 against 438 of 480, p < 0.0001) and worse on the composite laws (52 and 56 against 69 of 80, p = 0.0002 and 0.002). With rules tuned on their own validation records both runs recover 521 of 560 (p = 0.03 each); this comparison is exploratory.
- **The network recognizes structures; it hardly composes new ones.** As first hypothesis it wrote a structure withheld from training for 17 recovered records of 800 (200 records, four runs), all of them derivatives. It wrote no withheld physical structure as first hypothesis.
- **On withheld physical structures the network helps only through the regression in `model_recombined`, and only in some settings.** With the rules of `cpu_small`, no run beats sparse regression (27, 28, 48 and 60 against 54 of 80; for the last p = 0.26). With rules tuned on their own validation records (beam 8), both composite runs recover 64 of 80 against 54 (p = 0.002 and 0.006). This comparison is exploratory: it was made after the test tiers had been scored. The whole gain comes from one structure, the pendulum with spring (24 against 14 of 40). A regression over the terms that occur in training also gives 54.
- Two trainings of the same composite configuration gave 48 and 60 of 80, so differences of this size between single runs mean little.
- **The default beam search of `train.py` and of the C++ runtime prefers laws with a spurious term.** For `cpu_small` it returns the right skeleton for 0 of 40 heat and 4 of 40 wave records; `model_selected` returns it for 39 and 40. The structure beam exists in Python only.
- Raw constants have a median error of 14 to 17%.
- The C++ runtime agrees with PyTorch on the `cpu_small` weights: largest logit difference 1.5e-5 over 1,000 prompts in FP32. INT8 deviates by up to 0.50 and changes 5 of 60 greedy sequences.

## Planned: `implicate_v3_physics_identifiable`

46,295,040 parameters. **Not trained.** Notebook 10 trains it, with gates registered before training. No claim about it can be made until its `verdict.json` exists.

## Inductive prover: `InductionNet`

A network for another task: it ranks proof steps for equations about recursive functions. It shares no weights, tokens or data with the models above. Design, tiers and gates are in [METHODS.md, section 17](../docs/METHODS.md#17-inductive-prover-phase-7).

| Configuration | Parameters | Status |
|---|---|---|
| `prover_cpu_1m` | 1,145,864 | PENDING-PROVER-RESULT |
| `prover_l4`, small, medium, large | 1,186,824, 17,048,072, 66,621,448 | not trained |

- **Intended use.** Research on guidance of proof search in this domain. Every counted proof is checked by Lean, so a wrong ranking costs time but cannot produce a false theorem.
- **Not intended** for general Lean proving or competition mathematics.
- **Training data.** Generated theories; see [DATASHEETS.md](DATASHEETS.md).
