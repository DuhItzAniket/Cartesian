# Model cards

One card per checkpoint. Methods and terms are explained in [METHODS.md, section 14](../docs/METHODS.md#14-neural-symbolic-regression). "Released" means that the weights are in the Drive vault. They are not in git, and they were not available when these cards were written. Numbers on released checkpoints therefore come from the published reports in `benchmarks/results/`, not from new measurements. `notebooks/09_rescore_released_checkpoints.ipynb` produces held-out scores for them.

## Common to all checkpoints

- **Architecture.** `CartesiaNetV0` (`cartesian_ai/model_spec.py`): transformer encoders over 64 points and over patches of a 64x64 raster, and an autoregressive decoder over 292 tokens. Random initialization; no pretrained weights.
- **Task.** Maps points and a raster to one expression: a function, an implicit curve, a derivative, a PDE or a Hamiltonian. A task token selects which.
- **Intended use.** Research on symbolic regression with synthetic data, and as input to constant refinement. **Not intended** for conclusions about measured data, or for any use where a wrong law matters: the model always returns a well-formed expression, whether or not it is right, and it gives no calibrated confidence.
- **Syntactic validity of 100%** is a property of the grammar mask during decoding. An untrained network has it too.
- **Precision of constants.** The network itself predicts constants coarsely (median error <!--claim cpu_model.unseen_constants.model.constant_error-->17%<!--/claim--> for the CPU reference model in the ledger). Accurate constants in any report come from least squares after decoding.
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

The published file `implicate_cpu_small_eval.json` holds a separate training of `cpu_small`, made by `scripts/reproduce_paper.sh --with-models` and scored with the token beam: <!--claim cpu_model.unseen_constants.model.recovered-->447/600<!--/claim--> recovered on unseen constants, <!--claim cpu_model.unseen_skeleton.model.recovered-->0/200<!--/claim--> on unseen skeletons and <!--claim cpu_model.unseen_family.model.recovered-->0/160<!--/claim--> on unseen families. Its sparse regression chooses the number of terms by a fixed factor instead of the information criterion used below, and recovers <!--claim cpu_model.unseen_constants.sparse_regression.recovered-->429/480<!--/claim-->. The tables below come from the four runs listed here (`benchmarks/results/implicate_cpu_reference.json`), which that script does not repeat; the commands are `reranking.py` and `evaluate.py --selection`, see [README.md](README.md).

| Run | Configuration | Training data | Validation loss |
|---|---|---|---|
| `cpu_small` | `implicate_v3_cpu_small.yaml` | 16 named systems and mathematics, <!--claim cpu_ref.small.training_records-->23,794<!--/claim--> records after the split | <!--claim cpu_ref.small.val_loss-->0.705<!--/claim--> |
| `cpu_seed2027` | the same with seed 2027 | the same | <!--claim cpu_ref.seed2027.val_loss-->0.690<!--/claim--> |
| `cpu_composite` | `implicate_v3_cpu_composite.yaml` | the same plus 8,000 records of composite laws, <!--claim cpu_ref.composite.training_records-->30,271<!--/claim--> after the split | <!--claim cpu_ref.composite.val_loss-->0.760<!--/claim--> (on another validation set) |
| `cpu_composite_repeat` | the same, trained again with another order of dropout draws | the same | <!--claim cpu_ref.composite_repeat.val_loss-->0.759<!--/claim--> |

Recovered records on the test tiers, at most 40 per type, data at four noise levels. "Recovered" means the right skeleton and R² >= 0.999 against the true law after the constants were refitted to the input. All columns use the selection rules chosen on 600 validation records of `cpu_small`.

| Tier | Method | `cpu_small` | `cpu_seed2027` | `cpu_composite`, same records | `cpu_composite_repeat`, same records |
|---|---|---|---|---|---|
| Unseen constants (600) | network, first hypothesis | <!--claim cpu_ref.small.constants.first.all-->449<!--/claim--> | <!--claim cpu_ref.seed2027.constants.first.all-->474<!--/claim--> | <!--claim cpu_ref.composite.constants.first.all-->371<!--/claim--> | <!--claim cpu_ref.composite_repeat.constants.first.all-->359<!--/claim--> |
| | network with `model_selected` | <!--claim cpu_ref.small.constants.selected.all-->560<!--/claim--> | <!--claim cpu_ref.seed2027.constants.selected.all-->561<!--/claim--> | <!--claim cpu_ref.composite.constants.selected.all-->555<!--/claim--> | <!--claim cpu_ref.composite_repeat.constants.selected.all-->558<!--/claim--> |
| | nearest training record | <!--claim cpu_ref.small.constants.nearest.all-->372<!--/claim--> | <!--claim cpu_ref.seed2027.constants.nearest.all-->372<!--/claim--> | <!--claim cpu_ref.composite.constants.nearest.all-->351<!--/claim--> | <!--claim cpu_ref.composite_repeat.constants.nearest.all-->351<!--/claim--> |
| ... physics only (480) | `model_selected` | <!--claim cpu_ref.small.constants.selected.physics-->459<!--/claim--> | <!--claim cpu_ref.seed2027.constants.selected.physics-->460<!--/claim--> | <!--claim cpu_ref.composite.constants.selected.physics-->459<!--/claim--> | <!--claim cpu_ref.composite_repeat.constants.selected.physics-->458<!--/claim--> |
| | no network: every structure of the training records, same criterion (`training_structures_ic`) | <!--claim cpu_ref.small.constants.closed_list.physics-->461<!--/claim--> | <!--claim cpu_ref.seed2027.constants.closed_list.physics-->461<!--/claim--> | <!--claim cpu_ref.composite.constants.closed_list.physics-->438<!--/claim--> | <!--claim cpu_ref.composite_repeat.constants.closed_list.physics-->438<!--/claim--> |
| | no network: sparse regression over the full library, same criterion | <!--claim cpu_ref.small.constants.library.physics-->430<!--/claim--> | <!--claim cpu_ref.seed2027.constants.library.physics-->430<!--/claim--> | <!--claim cpu_ref.composite.constants.library.physics-->430<!--/claim--> | <!--claim cpu_ref.composite_repeat.constants.library.physics-->430<!--/claim--> |
| Unseen skeletons (200) | network, first hypothesis | <!--claim cpu_ref.small.structures.first.all-->0<!--/claim--> | <!--claim cpu_ref.seed2027.structures.first.all-->10<!--/claim--> | <!--claim cpu_ref.composite.structures.first.all-->0<!--/claim--> | <!--claim cpu_ref.composite_repeat.structures.first.all-->7<!--/claim--> |
| | network with `model_selected` | <!--claim cpu_ref.small.structures.selected.all-->0<!--/claim--> | <!--claim cpu_ref.seed2027.structures.selected.all-->5<!--/claim--> | <!--claim cpu_ref.composite.structures.selected.all-->0<!--/claim--> | <!--claim cpu_ref.composite_repeat.structures.selected.all-->8<!--/claim--> |
| ... physics only (80) | `model_recombined` | <!--claim cpu_ref.small.structures.recombined.physics-->27<!--/claim--> | <!--claim cpu_ref.seed2027.structures.recombined.physics-->28<!--/claim--> | <!--claim cpu_ref.composite.structures.recombined.physics-->48<!--/claim--> | <!--claim cpu_ref.composite_repeat.structures.recombined.physics-->60<!--/claim--> |
| | no network: sparse regression, same criterion | <!--claim cpu_ref.small.structures.library.physics-->54<!--/claim--> | <!--claim cpu_ref.seed2027.structures.library.physics-->54<!--/claim--> | <!--claim cpu_ref.composite.structures.library.physics-->54<!--/claim--> | <!--claim cpu_ref.composite_repeat.structures.library.physics-->54<!--/claim--> |
| Unseen families (160) | network, every method | <!--claim cpu_ref.small.families.network_best.all-->0<!--/claim--> | <!--claim cpu_ref.seed2027.families.network_best.all-->0<!--/claim--> | <!--claim cpu_ref.composite.families.network_best.all-->0<!--/claim--> | <!--claim cpu_ref.composite_repeat.families.network_best.all-->0<!--/claim--> |
| ... physics only (80) | sparse regression, same criterion | <!--claim cpu_ref.small.families.library.physics-->75<!--/claim--> | <!--claim cpu_ref.seed2027.families.library.physics-->75<!--/claim--> | <!--claim cpu_ref.composite.families.library.physics-->75<!--/claim--> | <!--claim cpu_ref.composite_repeat.families.library.physics-->75<!--/claim--> |

Known defects and limits:

- **On known physical structures the network adds nothing measurable to a closed list.** `cpu_small` saw <!--claim cpu_ref.training_structures.physics-->11<!--/claim--> physical structures in training. Fitting all 11 and choosing by the same criterion, without a network, recovers <!--claim cpu_ref.small.constants.closed_list.physics-->461 of 480<!--/claim--> records; `model_selected` recovers <!--claim cpu_ref.small.constants.selected.physics-->459<!--/claim--> (<!--claim cpu_ref.small.constants.selected_vs_closed_list.physics.only_first-->1<!--/claim--> against <!--claim cpu_ref.small.constants.selected_vs_closed_list.physics.only_second-->3<!--/claim--> discordant records, exact McNemar p = <!--claim cpu_ref.small.constants.selected_vs_closed_list.physics.p-->0.63<!--/claim-->). Both beat sparse regression over the full library (<!--claim cpu_ref.small.constants.library.physics-->430<!--/claim-->) because they do not consider structures that never occur. The gain of `model_selected` over the first hypothesis is a repair of the beam search.
- With 38 known structures (composite laws in training), `model_selected` recovers <!--claim cpu_ref.composite.constants.selected.all_physics-->511<!--/claim--> and <!--claim cpu_ref.composite_repeat.constants.selected.all_physics-->514<!--/claim--> of all 560 physics records and the closed list <!--claim cpu_ref.composite.constants.closed_list.all_physics-->507<!--/claim--> (p = <!--claim cpu_ref.composite.constants.selected_vs_closed_list.all_physics.p-->0.67<!--/claim--> and <!--claim cpu_ref.composite_repeat.constants.selected_vs_closed_list.all_physics.p-->0.36<!--/claim-->). The network does better on the named systems (<!--claim cpu_ref.composite.constants.selected.physics-->459<!--/claim--> and <!--claim cpu_ref.composite_repeat.constants.selected.physics-->458<!--/claim--> against <!--claim cpu_ref.composite.constants.closed_list.physics-->438 of 480<!--/claim-->, p <!--claim cpu_ref.composite_repeat.constants.selected_vs_closed_list.physics.p-->< 0.0001<!--/claim-->) and worse on the composite laws (<!--claim cpu_ref.composite.constants.selected.composite_laws-->52<!--/claim--> and <!--claim cpu_ref.composite_repeat.constants.selected.composite_laws-->56<!--/claim--> against <!--claim cpu_ref.composite.constants.closed_list.composite_laws-->69 of 80<!--/claim-->, p = <!--claim cpu_ref.composite.constants.selected_vs_closed_list.composite_laws.p-->0.0002<!--/claim--> and <!--claim cpu_ref.composite_repeat.constants.selected_vs_closed_list.composite_laws.p-->0.002<!--/claim-->). With rules tuned on their own validation records both runs recover <!--claim cpu_ref.composite.own_rules.constants.selected.all_physics-->521 of 560<!--/claim--> (p = <!--claim cpu_ref.composite.own_rules.constants.selected_vs_closed_list.all_physics.p-->0.03<!--/claim--> each); this comparison is exploratory.
- **The network recognizes structures; it hardly composes new ones.** As first hypothesis it wrote a structure withheld from training for <!--claim cpu_ref.small.structures.first.all-->0<!--/claim-->, <!--claim cpu_ref.seed2027.structures.first.all-->10<!--/claim-->, <!--claim cpu_ref.composite.structures.first.all-->0<!--/claim--> and <!--claim cpu_ref.composite_repeat.structures.first.all-->7 of 200<!--/claim--> recovered records in the four runs, all of them derivatives. It wrote no withheld physical structure as first hypothesis.
- **On withheld physical structures the network helps only through the regression in `model_recombined`, and only in some settings.** With the rules of `cpu_small`, no run beats sparse regression (<!--claim cpu_ref.small.structures.recombined.physics-->27<!--/claim-->, <!--claim cpu_ref.seed2027.structures.recombined.physics-->28<!--/claim-->, <!--claim cpu_ref.composite.structures.recombined.physics-->48<!--/claim--> and <!--claim cpu_ref.composite_repeat.structures.recombined.physics-->60<!--/claim--> against <!--claim cpu_ref.small.structures.library.physics-->54 of 80<!--/claim-->; for the last p = <!--claim cpu_ref.composite_repeat.structures.recombined_vs_library.physics.p-->0.26<!--/claim-->). With rules tuned on their own validation records (beam 8), both composite runs recover <!--claim cpu_ref.composite.own_rules.structures.recombined.physics-->64 of 80<!--/claim--> against <!--claim cpu_ref.composite.own_rules.structures.library.physics-->54<!--/claim--> (p = <!--claim cpu_ref.composite.own_rules.structures.recombined_vs_library.physics.p-->0.002<!--/claim--> and <!--claim cpu_ref.composite_repeat.own_rules.structures.recombined_vs_library.physics.p-->0.006<!--/claim-->). This comparison is exploratory: it was made after the test tiers had been scored. The whole gain comes from one structure, the pendulum with spring (<!--claim cpu_ref.composite.own_rules.structures.recombined.phys_pendulum_spring-->24<!--/claim--> against <!--claim cpu_ref.composite.own_rules.structures.library.phys_pendulum_spring-->14 of 40<!--/claim-->). A regression over the terms that occur in training also gives <!--claim cpu_ref.small.structures.training_terms.physics-->54<!--/claim-->.
- Two trainings of the same composite configuration gave <!--claim cpu_ref.composite.structures.recombined.physics-->48<!--/claim--> and <!--claim cpu_ref.composite_repeat.structures.recombined.physics-->60 of 80<!--/claim-->, so differences of this size between single runs mean little.
- **The default beam search of `train.py` and of the C++ runtime prefers laws with a spurious term.** For `cpu_small` it recovers <!--claim cpu_ref.small.constants.first.phys_heat-->0 of 40<!--/claim--> heat and <!--claim cpu_ref.small.constants.first.phys_wave-->4 of 40<!--/claim--> wave records; `model_selected` recovers <!--claim cpu_ref.small.constants.selected.phys_heat-->39<!--/claim--> and <!--claim cpu_ref.small.constants.selected.phys_wave-->40<!--/claim-->. The structure beam exists in Python only.
- Raw constants have a median error of <!--claim cpu_model.unseen_constants.model.constant_error-->17%<!--/claim--> in the run of `implicate_cpu_small_eval.json`.
- On withheld composite laws the closed list recovers <!--claim cpu_ref.composite.structures.closed_list.composite_laws-->1 of 80<!--/claim--> records: a quartic oscillator, which is the special case a = 0 of the training structure p² + a q³ + b q⁴. The fitted a is about −8·10⁻⁷ and is written as 0. No withheld structure occurs in the training records.
- The C++ runtime agrees with PyTorch on the `cpu_small` weights: largest logit difference <!--claim cpu_ref.parity.fp32-->1.5e-5<!--/claim--> over 1,000 prompts in FP32. INT8 deviates by up to <!--claim cpu_ref.parity.int8-->0.50<!--/claim-->; <!--claim cpu_ref.parity.greedy.int8-->55 of 60<!--/claim--> greedy sequences stay equal.

## Planned: `implicate_v3_physics_identifiable`

46,295,040 parameters. **Not trained.** Notebook 10 trains it, with gates registered before training. No claim about it can be made until its `verdict.json` exists.

## Inductive prover: `InductionNet`

A network for another task: it ranks proof steps for equations about recursive functions. It shares no weights, tokens or data with the models above. Design, tiers and gates are in [METHODS.md, section 17](../docs/METHODS.md#17-inductive-prover-phase-7).

| Configuration | Parameters | Status |
|---|---|---|
| `prover_cpu_1m`, trainings 0, 1 and 2 | 1,146,376 | trained and tested in the registered experiment; weights not released |
| `prover_l4`, small, medium, large | 1,187,336, 17,049,608, 66,624,008 | not trained |

- **Architecture.** Transformer encoder over definitions, lemmas, hypotheses and goal; 5 layers of width 128 in the CPU configuration. One output scores the listed actions, another estimates the size of the remaining proof. Random initialization.
- **Training.** 3,000 steps of 64 states per training, 27 December 2026, on 4 CPU cores, about 17 minutes each. The checkpoint with the lowest validation loss is used.
- **Intended use.** Research on guidance of proof search in this domain. Every counted proof is checked by Lean, so a wrong ranking costs time but cannot produce a false theorem.
- **Not intended** for general Lean proving or competition mathematics.
- **Training data.** Generated theories; see [DATASHEETS.md](DATASHEETS.md).

Theorems proved, with the same search and the same number of steps:

| Tier | Method | 64 steps | 256 steps |
|---|---|---|---|
| 240 theorems about unseen functions (primary) | network, mean of three trainings | <!--claim prover.c_defs.64.neural-->56.2 %<!--/claim--> | <!--claim prover.c_defs.256.neural-->62.1 %<!--/claim--> |
| | linear model | <!--claim prover.c_defs.64.linear-->57.9 %<!--/claim--> | <!--claim prover.c_defs.256.linear-->63.3 %<!--/claim--> |
| | `freq_size`, the best of five simple policies | <!--claim prover.c_defs.64.freq_size-->53.3 %<!--/claim--> | <!--claim prover.c_defs.256.freq_size-->59.2 %<!--/claim--> |
| | network without sight of the goal (first training) | <!--claim prover.c_defs.64.neural_goal_blind-->54.2 %<!--/claim--> | <!--claim prover.c_defs.256.neural_goal_blind-->60.4 %<!--/claim--> |
| 70 external problems (secondary, no gate) | network, mean of three trainings | <!--claim prover.d_tip.64.neural-->64.3 %<!--/claim--> | <!--claim prover.d_tip.256.neural-->73.3 %<!--/claim--> |
| | linear model | <!--claim prover.d_tip.64.linear-->48.6 %<!--/claim--> | <!--claim prover.d_tip.256.linear-->65.7 %<!--/claim--> |
| | `freq_size` | <!--claim prover.d_tip.64.freq_size-->42.9 %<!--/claim--> | <!--claim prover.d_tip.256.freq_size-->54.3 %<!--/claim--> |
| | network without sight of the goal (first training) | <!--claim prover.d_tip.64.neural_goal_blind-->48.6 %<!--/claim--> | <!--claim prover.d_tip.256.neural_goal_blind-->62.9 %<!--/claim--> |

Known limits:

- **The linear model is as good or better on the primary tier** (gate G5 failed). It should be preferred there, because it is simpler.
- **The lead over the best simple policy is small:** about 3 percentage points, with lower bounds of <!--claim prover.c_defs.64.vs_freq_size.low-->0.3 %<!--/claim--> and <!--claim prover.c_defs.256.vs_freq_size.low-->0.6 %<!--/claim-->. At 64 steps the exact McNemar test does not confirm it (p = <!--claim prover.c_defs.64.vs_freq_size.p-->0.11<!--/claim-->).
- **No gain at equal time** (gate G6 failed): <!--claim prover.c_defs.4s.neural-->60 %<!--/claim--> at 4 s per theorem, `freq_size` <!--claim prover.c_defs.4s.freq_size-->61 %<!--/claim-->, linear model <!--claim prover.c_defs.4s.linear-->63 %<!--/claim-->.
- **The goal.** It was not shown on the primary tier that seeing the goal helps (gate G4 failed).
- **The definitions** hardly matter to the network: with those of another theorem its validation losses rise only a little.
- **The external result is a hint:** uncorrected comparisons among several on 70 problems, a secondary tier without a gate.
- The architecture was chosen on validation data (`cartesian_ai/prover/DEVIATIONS.md`, D13 and D19).
