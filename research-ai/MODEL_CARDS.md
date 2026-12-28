# Model cards

One card per checkpoint. Methods and terms are explained in [METHODS.md, section 14](../docs/METHODS.md#14-neural-symbolic-regression). "Released" means that the weights are in the Drive vault. They are not in git. Numbers on the four checkpoints v0, v1, v2 and physics-45m come from two sources: the reports published with them, which are not held-out scores, and the evaluation of 27 December 2026 with `notebooks/09_rescore_released_checkpoints.ipynb` (`benchmarks/results/released_models_heldout.json`).

## Common to all checkpoints

- **Architecture.** `CartesiaNetV0` (`cartesian_ai/model_spec.py`): transformer encoders over 64 points and over patches of a 64x64 raster, and an autoregressive decoder over 292 tokens. Random initialization; no pretrained weights.
- **Task.** Maps points and a raster to one expression: a function, an implicit curve, a derivative, a PDE or a Hamiltonian. A task token selects which.
- **Intended use.** Research on symbolic regression with synthetic data, and as input to constant refinement. **Not intended** for conclusions about measured data, or for any use where a wrong law matters: the model always returns a well-formed expression, whether or not it is right, and it gives no calibrated confidence.
- **Syntactic validity of 100%** is a property of the grammar mask during decoding. An untrained network has it too.
- **Precision of constants.** The network itself predicts constants coarsely (median error <!--claim cpu_model.unseen_constants.model.constant_error-->17%<!--/claim--> for the CPU reference model in the ledger). Accurate constants in any report come from least squares after decoding.
- **Search in the C++ runtime.** Since 28 December 2026 the runtime has the structure beam (`structure_beam`) beside the token beam (`beam_decode`). No result in these cards was made with it. The selection still needs Python, which computes the misfit.
- **License.** That of the repository (MIT).
- **Training data.** Synthetic, see `DATASHEETS.md`.

## Released checkpoints: known defects

These apply to v0, v1, v2 and physics-45m.

1. **Heat and wave coefficients cannot have been learned.** Inputs with different labels were identical (every wave record, and heat with D >= 0.25, where D was drawn from 0.15 to 1.8).
2. **The published scores are not held-out scores.** The evaluation cells sampled whole shards, of which 90% was training data. For physics-45m, 55 of 66 and 54 of 64 scored records were training records. They stay withdrawn; the held-out scores are in the next section.
3. **24/24 on Cartesian-SR-Bench and 30/30 on Feynman are not results of these models.** They are constant refinement from the true structure, without a network.
4. **The input has no time axis**, so PDE laws cannot be refitted to it, and first-order and second-order laws are told apart only by their training templates.
5. Baselines were not reported at the time. On the validation part of the physics-45m corpus, copying the nearest training record gives the right skeleton for 495 of 588 records whose target does not occur in training, without any network.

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
| Recovered, targets not in training, first hypothesis | <!--claim released.v0.unseen.model.overall.recovered-->465/543<!--/claim--> | <!--claim released.v1.unseen.model.overall.recovered-->580/600<!--/claim--> | <!--claim released.v2.unseen.model.overall.recovered-->580/600<!--/claim--> | <!--claim released.physics-45m.unseen.model.overall.recovered-->567/588<!--/claim--> |
| The same with `model_selected` | <!--claim released.v0.unseen.model_selected.overall.recovered-->514/543<!--/claim--> | <!--claim released.v1.unseen.model_selected.overall.recovered-->585/600<!--/claim--> | <!--claim released.v2.unseen.model_selected.overall.recovered-->585/600<!--/claim--> | <!--claim released.physics-45m.unseen.model_selected.overall.recovered-->580/588<!--/claim--> |
| Closed list of training structures, no network, same records | <!--claim released.v0.unseen.closed_list.overall.recovered-->532/543<!--/claim--> | <!--claim released.v1.unseen.closed_list.overall.recovered-->577/600<!--/claim--> | <!--claim released.v2.unseen.closed_list.overall.recovered-->584/600<!--/claim--> | <!--claim released.physics-45m.unseen.closed_list.overall.recovered-->572/588<!--/claim--> |
| Largest logit difference between C++ runtime and PyTorch, FP32 (gate 1e-3) | <!--claim released.v0.parity.fp32-->5.0 × 10⁻⁵<!--/claim--> | <!--claim released.v1.parity.fp32-->3.4 × 10⁻⁴<!--/claim--> | <!--claim released.v2.parity.fp32-->3.3 × 10⁻⁴<!--/claim--> | <!--claim released.physics-45m.parity.fp32-->1.1 × 10⁻⁴<!--/claim--> |
| The same in INT8 | <!--claim released.v0.parity.int8-->0.76<!--/claim--> | <!--claim released.v1.parity.int8-->1.17<!--/claim--> | <!--claim released.v2.parity.int8-->2.41<!--/claim--> | <!--claim released.physics-45m.parity.int8-->1.11<!--/claim--> |


Further remarks:

- **Loss curves.** No run kept a complete log. The curves in `benchmarks/results/l4_*_snapshot.json` and `l4_training_snapshot.json` were rebuilt from stored states: complete for v0 and physics-45m, 28 of 50 points for v1, one point for v2.
- **v0** overfits: the training loss fell to <!--claim training.v0_20k.train_loss-->0.0006<!--/claim--> while the validation loss rose from <!--claim training.v0_20k.best_loss-->0.560<!--/claim--> to <!--claim training.v0_20k.last_loss-->1.809<!--/claim-->. Only `best.pt` (step 1,500) should be used.
- **v1** sometimes returns the derivative for a function query, because both tasks share a token.
- **v2** has separate task tokens and the lowest validation loss, but on another corpus than the others. The held-out scores do not compare the checkpoints either, because each was scored on records of its own corpus.
- **physics-45m** has the largest share of defective records: 120,000 of its 200,000 records are physics records of corpus v0, and one third of these are heat or wave. Do not cite it as evidence of PDE or Hamiltonian discovery.

### Held-out scores of the released checkpoints

Validation records of the original random split whose target does not occur in the training part, at most 100 per type. *Recovered* means the right skeleton and, after refitting, R² >= 0.999 against the true law (for curves, a distance of at most 1e-3). Method, tests and caveats are in [docs/RESULTS.md](../docs/RESULTS.md#released-models).

| Type | Method | v0 | v1 | v2 | physics-45m |
|---|---|---|---|---|---|
| functions | `model_selected` | <!--claim released.v0.unseen.model_selected.explicit_1d.recovered-->89/100<!--/claim--> | <!--claim released.v1.unseen.model_selected.explicit_1d.recovered-->99/100<!--/claim--> | <!--claim released.v2.unseen.model_selected.explicit_1d.recovered-->99/100<!--/claim--> | <!--claim released.physics-45m.unseen.model_selected.explicit_1d.recovered-->98/100<!--/claim--> |
| | closed list | <!--claim released.v0.unseen.closed_list.explicit_1d.recovered-->100/100<!--/claim--> | <!--claim released.v1.unseen.closed_list.explicit_1d.recovered-->99/100<!--/claim--> | <!--claim released.v2.unseen.closed_list.explicit_1d.recovered-->98/100<!--/claim--> | <!--claim released.physics-45m.unseen.closed_list.explicit_1d.recovered-->100/100<!--/claim--> |
| curves | `model_selected` | <!--claim released.v0.unseen.model_selected.implicit_2d.recovered-->98/100<!--/claim--> | <!--claim released.v1.unseen.model_selected.implicit_2d.recovered-->100/100<!--/claim--> | <!--claim released.v2.unseen.model_selected.implicit_2d.recovered-->100/100<!--/claim--> | <!--claim released.physics-45m.unseen.model_selected.implicit_2d.recovered-->100/100<!--/claim--> |
| | closed list | <!--claim released.v0.unseen.closed_list.implicit_2d.recovered-->99/100<!--/claim--> | <!--claim released.v1.unseen.closed_list.implicit_2d.recovered-->100/100<!--/claim--> | <!--claim released.v2.unseen.closed_list.implicit_2d.recovered-->99/100<!--/claim--> | <!--claim released.physics-45m.unseen.closed_list.implicit_2d.recovered-->100/100<!--/claim--> |
| derivatives | `model_selected` | <!--claim released.v0.unseen.model_selected.symbolic_diff.recovered-->84/100<!--/claim--> | <!--claim released.v1.unseen.model_selected.symbolic_diff.recovered-->86/100<!--/claim--> | <!--claim released.v2.unseen.model_selected.symbolic_diff.recovered-->87/100<!--/claim--> | <!--claim released.physics-45m.unseen.model_selected.symbolic_diff.recovered-->94/100<!--/claim--> |
| | closed list | <!--claim released.v0.unseen.closed_list.symbolic_diff.recovered-->90/100<!--/claim--> | <!--claim released.v1.unseen.closed_list.symbolic_diff.recovered-->78/100<!--/claim--> | <!--claim released.v2.unseen.closed_list.symbolic_diff.recovered-->87/100<!--/claim--> | <!--claim released.physics-45m.unseen.closed_list.symbolic_diff.recovered-->84/100<!--/claim--> |
| | closed list with rounded constants (exploratory) | <!--claim released.v0.unseen.closed_list_constants.symbolic_diff.recovered-->97/100<!--/claim--> | <!--claim released.v1.unseen.closed_list_constants.symbolic_diff.recovered-->95/100<!--/claim--> | <!--claim released.v2.unseen.closed_list_constants.symbolic_diff.recovered-->97/100<!--/claim--> | <!--claim released.physics-45m.unseen.closed_list_constants.symbolic_diff.recovered-->99/100<!--/claim--> |
| all with a score, oscillators and pendulum included | nearest of all training records | <!--claim released.v0.unseen.nearest_of_all.overall.recovered-->427/543<!--/claim--> | <!--claim released.v1.unseen.nearest_of_all.overall.recovered-->522/600<!--/claim--> | <!--claim released.v2.unseen.nearest_of_all.overall.recovered-->536/600<!--/claim--> | <!--claim released.physics-45m.unseen.nearest_of_all.overall.recovered-->506/588<!--/claim--> |

- **No benefit over the closed list was shown.** v0 is worse (p = <!--claim released.v0.unseen.model_selected.vs_closed_list.overall.p-->1 × 10⁻⁴<!--/claim--> with `model_selected`), the others do not differ significantly in total. The lead of physics-45m on derivatives is mostly a choice between two spellings of one function, a sine and a shifted cosine: the answer of the list agrees numerically with the true one (R² ≥ 0.999) in <!--claim released.physics-45m.unseen.closed_list.symbolic_diff.law_agrees-->100 of 100<!--/claim--> cases.
- **All structures of these records occur in training.** The scores concern new constants only.
- **Exact before refitting:** <!--claim released.v0.unseen.model.exact-->4/662<!--/claim-->, <!--claim released.v1.unseen.model.exact-->48/625<!--/claim-->, <!--claim released.v2.unseen.model.exact-->59/602<!--/claim--> and <!--claim released.physics-45m.unseen.model.exact-->22/588<!--/claim-->.
- **Heat, wave and Burgers** records have no such score, because the input has no time axis and, for wave and most heat records, does not determine the coefficient.
- **The columns are not a ranking.** The four corpora and record sets differ.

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
- **The token beam of `train.py` and of the C++ runtime (`beam_decode`) prefers laws with a spurious term.** For `cpu_small` it recovers <!--claim cpu_ref.small.constants.first.phys_heat-->0 of 40<!--/claim--> heat and <!--claim cpu_ref.small.constants.first.phys_wave-->4 of 40<!--/claim--> wave records; `model_selected` recovers <!--claim cpu_ref.small.constants.selected.phys_heat-->39<!--/claim--> and <!--claim cpu_ref.small.constants.selected.phys_wave-->40<!--/claim-->. The structure beam exists in Python and in the C++ runtime (`structure_beam`); the misfit for the selection is computed in Python only.
- Raw constants have a median error of <!--claim cpu_model.unseen_constants.model.constant_error-->17%<!--/claim--> in the run of `implicate_cpu_small_eval.json`.
- On withheld composite laws the closed list recovers <!--claim cpu_ref.composite.structures.closed_list.composite_laws-->1 of 80<!--/claim--> records: a quartic oscillator, which is the special case a = 0 of the training structure p² + a q³ + b q⁴. The fitted a is about −8·10⁻⁷ and is written as 0. No withheld structure occurs in the training records.
- The C++ runtime agrees with PyTorch on the `cpu_small` weights: largest logit difference <!--claim cpu_ref.parity.fp32-->1.5e-5<!--/claim--> over 1,000 prompts in FP32. INT8 deviates by up to <!--claim cpu_ref.parity.int8-->0.50<!--/claim-->; <!--claim cpu_ref.parity.greedy.int8-->55 of 60<!--/claim--> greedy sequences stay equal.

## `implicate_v3_physics_identifiable` (registered run on corrected data)

**What it is.** A classifier over known structures with regression of the constants. This wording was fixed in the registration for the case that gate G4 is missed, and G4 was missed.

| | |
|---|---|
| Run in the vault | `runs/implicate_v3_main`; weights for the C++ runtime in `releases/implicate_v3_main/model.ctsn`. Private, not in git |
| Notebook, configuration | 10, `implicate_v3_physics_identifiable.yaml`, commit `df25abb` |
| Parameters | <!--claim v3.parameters-->46,295,040<!--/claim--> (width 512, 6 encoder and 6 decoder layers, three input columns) |
| Training data | `physics_v1_200k`, `physics_v1_composite_80k`, `math_v1_200k`; <!--claim v3.split.records.train-->335,504<!--/claim--> records with <!--claim v3.split.train_targets-->283,104<!--/claim--> distinct targets after the split |
| Training | 27 December 2026, NVIDIA L4, <!--claim v3.steps-->50,000<!--/claim--> steps of 128 records, `bf16`, seed 2026, one session of <!--claim v3.training.minutes-->141<!--/claim--> minutes |
| Lowest validation loss | <!--claim v3.training.best_validation_loss-->0.442<!--/claim--> at the last step; training loss there <!--claim v3.training.last_training_loss-->0.413<!--/claim-->. Not comparable with other corpora |
| Log | complete, <!--claim v3.training.evaluations-->100<!--/claim--> evaluations from step 500 on |
| Decoding | five structures, chosen by an information criterion (`model_selected`); its constants were chosen on <!--claim v3.validation_records-->1,020<!--/claim--> validation records |
| C++ runtime against PyTorch | largest logit difference <!--claim v3.parity.fp32.max_abs_dlogit-->1.8 × 10⁻⁴<!--/claim--> in FP32 (gate 1e-3 met), <!--claim v3.parity.int8.max_abs_dlogit-->2.7<!--/claim--> in INT8 (missed) |

**Registered gates,** fixed before the training and judged once. Recovered means the right skeleton and R² >= 0.999 against the true law after refitting.

| Gate | State | Measured |
|---|---|---|
| G1: at 1% noise at least 85% of the Hamiltonian laws recovered | met | <!--claim v3.gate.g1.count-->194/212<!--/claim--> |
| G2: at 1% noise at least 80% of the PDEs recovered | met | <!--claim v3.gate.g2.count-->386/388<!--/claim--> |
| G3: better than the nearest of 20,000 training records | met | <!--claim v3.gate.g3.count-->2,867<!--/claim--> against <!--claim v3.gate.g3.versus-->1,704/3,040<!--/claim--> |
| G4: writes structures that did not occur in training (lower bound above 5%) | **not met** | <!--claim v3.gate.g4.count-->48/1,400<!--/claim--> |
| G5: its terms, recombined, better than sparse regression over the library | met | <!--claim v3.gate.g5.count-->2,232<!--/claim--> against <!--claim v3.gate.g5.versus-->2,018/2,440<!--/claim--> |
| G6: better than a closed list of the training structures | met | <!--claim v3.gate.g6.count-->2,297<!--/claim--> against <!--claim v3.gate.g6.versus-->2,166/2,440<!--/claim--> |
| G7: its terms, recombined, better than all training terms on unseen structures | **not met** | <!--claim v3.gate.g7.count-->427<!--/claim--> against <!--claim v3.gate.g7.versus-->626/800<!--/claim--> |

Known structures with new constants, recovered records:

| Records (number) | `model_selected` | Closed list, registered | Closed list with training frequencies (exploratory) | True structure given |
|---|---|---|---|---|
| field equations (1,629) | <!--claim v3.known.model_selected.fields.recovered-->1,620<!--/claim--> | <!--claim v3.known.training_structures_ic.fields.recovered-->1,624<!--/claim--> | <!--claim v3.known.list_prior.fields.recovered-->1,624<!--/claim--> | <!--claim v3.known.true_structure_fit.fields.recovered-->1,626<!--/claim--> |
| trajectories without noise (198) | <!--claim v3.known.model_selected.trajectories_noise_0.recovered-->196<!--/claim--> | <!--claim v3.known.training_structures_ic.trajectories_noise_0.recovered-->198<!--/claim--> | <!--claim v3.known.list_prior.trajectories_noise_0.recovered-->198<!--/claim--> | <!--claim v3.known.true_structure_fit.trajectories_noise_0.recovered-->198<!--/claim--> |
| trajectories, 0.5% noise (191) | <!--claim v3.known.model_selected.trajectories_noise_0_005.recovered-->183<!--/claim--> | <!--claim v3.known.training_structures_ic.trajectories_noise_0_005.recovered-->129<!--/claim--> | <!--claim v3.known.list_prior.trajectories_noise_0_005.recovered-->182<!--/claim--> | <!--claim v3.known.true_structure_fit.trajectories_noise_0_005.recovered-->191<!--/claim--> |
| trajectories, 1% noise (212) | <!--claim v3.known.model_selected.trajectories_noise_0_01.recovered-->194<!--/claim--> | <!--claim v3.known.training_structures_ic.trajectories_noise_0_01.recovered-->138<!--/claim--> | <!--claim v3.known.list_prior.trajectories_noise_0_01.recovered-->194<!--/claim--> | <!--claim v3.known.true_structure_fit.trajectories_noise_0_01.recovered-->209<!--/claim--> |
| trajectories, 3% noise (210) | <!--claim v3.known.model_selected.trajectories_noise_0_03.recovered-->104<!--/claim--> | <!--claim v3.known.training_structures_ic.trajectories_noise_0_03.recovered-->77<!--/claim--> | <!--claim v3.known.list_prior.trajectories_noise_0_03.recovered-->102<!--/claim--> | <!--claim v3.known.true_structure_fit.trajectories_noise_0_03.recovered-->111<!--/claim--> |
| together (2,440) | <!--claim v3.known.model_selected.physics.recovered-->2,297<!--/claim--> | <!--claim v3.known.training_structures_ic.physics.recovered-->2,166<!--/claim--> | <!--claim v3.known.list_prior.physics.recovered-->2,300<!--/claim--> | <!--claim v3.known.true_structure_fit.physics.recovered-->2,335<!--/claim--> |

Known limits:

- **It hardly writes new structures.** It names the withheld structure for <!--claim v3.gate.g4.count-->48 of 1,400<!--/claim--> records, <!--claim v3.new_structure.model_selected.implicit_2d.skeleton-->45<!--/claim--> of them curves and <!--claim v3.new_structure.model_selected.physics.skeleton-->3<!--/claim--> physical laws. On withheld families it recovers <!--claim v3.new_family.model_selected.all.recovered-->1 of 800<!--/claim--> records.
- **On unseen structures use regression, not this model.** Its terms, recombined, give <!--claim v3.gate.g7.count-->427 of 800<!--/claim-->. Regression over all training terms gives <!--claim v3.gate.g7.versus-->626<!--/claim-->. As registered, the results of `model_recombined` there are credited to the regression.
- **Its lead over the closed list (G6) is one over a list that ignores frequencies.** It comes from noisy trajectories of the double well, Duffing and composite potentials. A list that uses the frequencies of structures and constants in training recovers <!--claim v3.known.list_prior.physics.recovered-->2,300<!--/claim--> against <!--claim v3.known.model_selected.physics.recovered-->2,297<!--/claim--> (<!--claim v3.known.model_selected.vs_list_prior.physics.recovered.only_other-->16<!--/claim--> and <!--claim v3.known.model_selected.vs_list_prior.physics.recovered.only_method-->13<!--/claim--> discordant records, p = <!--claim v3.known.model_selected.vs_list_prior.physics.recovered.p-->0.71<!--/claim-->). That list was written after the scores had been seen; it does not change the gate.
- **Against external programs (exploratory).** On known structures the model recovers more laws than PySINDy, <!--claim external.primary.model_selected-->2,297<!--/claim--> against <!--claim external.primary.pysindy-->2,207 of 2,440<!--/claim-->. With the constants that PySINDy wrote, its laws agree with the true ones more often on trajectories, <!--claim external.known.pysindy.trajectories.law_agrees_own_constants-->762<!--/claim--> against <!--claim v3.known.model_selected.trajectories.law_agrees-->704<!--/claim--> of 811 for this model after refitting. On new structures PySINDy recovers <!--claim external.new_structure.pysindy.physics.recovered-->691 of 800<!--/claim--> laws, this model <!--claim v3.new_structure.model_selected.physics.recovered-->3<!--/claim-->. Details and limits: [docs/RESULTS.md](../docs/RESULTS.md#comparison-with-pysindy-and-operon).
- **Prior of the training data.** The comparison with the lists suggests that the model prefers structures that were frequent in training. On data with other frequencies such a preference would mislead it. Neither was tested.
- **Its constants are not exact.** Before refitting, <!--claim v3.known.model_selected.noise_0_01.exact-->0 of 600<!--/claim--> physics records at 1% noise are exact, and <!--claim v3.known.model_selected.physics.exact-->2 of 2,440<!--/claim--> over all noise levels, records without noise included. The registered closed list with fitted constants is exact for <!--claim v3.known.training_structures_ic.physics.exact-->253<!--/claim-->. The gate of the roadmap asks for exact laws and is not met.
- **Interpolation.** No scored target occurs in training, but for heat, wave, pendulum and harmonic oscillator nearly every test record has a training neighbour whose constants agree to three digits.
- **One training run.** The spread between seeds is unknown. The best validation loss is that of the last step, so the training may have been too short.
- `model_selected` and `model_recombined` exist in Python only. `train.py` uses the token beam, as the C++ runtime did at the time of this run.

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
