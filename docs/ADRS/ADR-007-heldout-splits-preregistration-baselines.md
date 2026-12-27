# ADR-007: Held-out splits, registered gates and baselines for learned components

- **Status:** Accepted. Implemented for new data, training and evaluation. The first experiment with registered gates that was completed is that of the prover ([ADR-008](ADR-008-inductive-prover.md)). No large model has been trained under these rules.
- **Date:** 2026-12-27
- **Axes:** Implicate
- **Key files:** `research-ai/cartesian_ai/{canonical,splits,physics_data,identification,evaluate,reranking,prereg}.py`

---

## 1. Context

The released models v0, v1, v2 and physics-45m were evaluated in a way that supports no conclusion about generalisation:

- Records were shuffled and cut at 10 %. Most targets occurred on both sides.
- The evaluation sampled whole files, so most scored records were training records.
- For two of six physical systems the input did not determine the label.
- No baseline was reported. A constant answer or the nearest training record reaches a similar token overlap on the physical systems.
- Refitting constants from the true structure was presented as discovery by the model.

## 2. Decision

1. **The split is a function of the target.** The target is brought to a normal form, and a hash of it decides the tier. Three test tiers withhold constants, structures and whole families.
2. **Leakage is an error, not a warning.** The trainer recomputes the tier of each record and refuses withheld ones. The checkpoint stores the hashes of all training targets, and the evaluation refuses to score them.
3. **Identifiability is checked for every physics record.** Least squares on the network input must return the coefficients of the label.
4. **Baselines see the same input and are tuned with the same care.** Required are a constant answer, the nearest training record, sparse regression, and the two controls that know the training data: the closed list of training structures and all combinations of training terms.
5. **Choices are made on validation records only.** Checkpoint, beam size and constants of the selection rule never see the test tiers.
6. **Gates are registered before training** (`prereg.py`). A registered file cannot be changed, and none can be written once a checkpoint exists. A gate that is not met is a negative result and is reported like any other. Later analyses are labelled exploratory.
7. **Intervals and paired tests.** Rates get Wilson intervals, two methods on the same records an exact McNemar test.

## 3. Alternatives considered

1. **Random split with removal of duplicates.** Removes equal token sequences but not equal laws written differently, and does not withhold structures.
2. **Public benchmarks only.** Necessary for comparison with other work, but the vocabulary does not cover them fully, and they do not test which part of the pipeline does the work. A port remains desirable.
3. **Report the model without the closed-list control.** The first analysis did so and concluded that the network beats sparse regression. With the control the advantage disappeared. The control is therefore mandatory.

## 4. Consequences

- The released models keep their scores with a clear label. New scores need their weights (`research-ai/notebooks/09_rescore_released_checkpoints.ipynb`).
- On the small reference model the network adds nothing measurable to the closed list on known structures, and it wrote no withheld physical structure as first answer. See [MODEL_CARDS.md](../../research-ai/MODEL_CARDS.md).
- "Unseen constants" measures interpolation and must be described so.
- *Added on 27 December 2026:* the released models were scored again with their weights, on validation records of the old random split whose target does not occur in training. The rules of this record were applied as far as the old split allows: the closed list and the nearest training record stand beside every score, with paired tests. No structure was withheld when these models were trained, so there is no score for new structures. Results are in [RESULTS.md](../RESULTS.md#released-models).
- The normal form does not recognise every equality, so two equal laws in unrecognised forms could still fall on both sides.
- Intervals describe the synthetic generator, not measured data.
- The gate of issue 14 (85 % of ordinary and 80 % of partial differential equations at 1 % noise) is not met by any measured checkpoint.
