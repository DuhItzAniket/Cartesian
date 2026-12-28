# Datasheets

One section per corpus that a released or reference checkpoint was trained on, and per corpus prepared for new runs. All corpora are synthetic, except for 70 external test problems of the inductive prover (last section). They contain no personal data, no measurements and no text from other sources. The code that generates them is in `cartesian_ai/` and has the license of the repository.

## Common properties of the symbolic regression corpora

- **Record.** 64 points, a 64x64 raster (8 bits per pixel), a task token, and the target expression as prefix tokens and as text.
- **Storage.** Compressed JSON lines in shards, with a `manifest.json` that holds the seed, the generator version and a SHA-256 per shard. Corpora live in the Drive vault, not in git. The seeds below regenerate them; the legacy corpora need NumPy.
- **Constants** are rounded to the tokenizer's grid of four significant digits; most generators round to two or three decimals first.
- **What the corpora are not.** They are not samples of problems that occur in practice. They consist of a small number of templates with random constants, so a score on them describes these templates only.

## Legacy corpora (used by the released checkpoints; do not use for training)

| Corpus | Checkpoint | Mathematics (records, seed) | Physics (records, seed) | Task tokens |
|---|---|---|---|---|
| `l4_multitask_v1` | v0 | 15,000, 2026 | 5,000, 2027 | functions and derivatives share one |
| `l4_multitask_v1_200k` | v1 | 150,000, 202601 | 50,000, 202602 | functions and derivatives share one |
| `l4_multitask_v2_disambiguated_300k` | v2 | 225,000, 202611 | 75,000, 202612 | separate |
| `l4_physics_v1_200k` | physics-45m | 80,000, 202621 | 120,000, 202622 | separate |

Mathematics comes from `data_factory.py` (explicit functions, implicit curves, derivatives). Physics comes from `pde_data.py` 0.2: heat, wave, Burgers, harmonic oscillator, anharmonic oscillator, pendulum.

Known defects:

1. **Heat and wave labels are not determined by the input.** The generator scaled the simulated time with the coefficient (0.65/D and 1.6/c) and gave the model no time axis. Heat records with D >= 0.25 and all wave records have identical inputs for different labels. Tests: `LegacyCorpusTests` in `tests/test_physics_data.py`.
2. **Shared task token** (v0, v1): the input does not say whether the function or its derivative is asked for.
3. **Few structures, repeated targets.** `l4_physics_v1_200k` has 40 distinct canonical skeletons in 200,000 records. It has 1,651 distinct heat targets, 2,000 wave targets and 951 Burgers targets.
4. **Random split.** Records were shuffled and cut at 10%, so targets occur on both sides. For `l4_physics_v1_200k`, every heat, wave and Burgers target of the validation part also occurs in training.
5. Trajectories are stored as (q, p) without time, and there is no observation noise.

`pde_data.py` is frozen so that these corpora can be regenerated for scoring. The regenerated corpora of v0, v1, v2 and physics-45m contain the records whose true expressions were published with the models. `evaluate.py` repeats this check before it uses them.

## Physics corpus v1 (`physics_data.py`)

| Corpus | Records, seed | Used by |
|---|---|---|
| `physics_v1_cpu` | 24,000, 41 | CPU reference runs |
| `physics_v1_200k` | 200,000, 202641 | `implicate_v3_physics_identifiable` (notebook 10, run on 27 December 2026) |

- **Systems (16, equal shares):** heat, heat with decay, advection-diffusion, wave, Klein-Gordon, damped wave, Burgers, KdV, Fisher-KPP, Allen-Cahn; harmonic, Duffing, double well, pendulum, pendulum with spring, radial Kepler.
- **Input:** (x, t, u) or (t, q, p) in a fixed space-time window per system. Targets are full equations or Hamiltonians.
- **Noise:** each record draws 0, 0.5, 1 or 3% of the standard deviation of the observed channel.
- **Acceptance:** least squares on the noise-free network input must return every coefficient of the label within 5%.
- **Limits:** one field geometry, 64x64 samples, coefficients from uniform ranges of about one decade, periodic domains except KdV. Coupled systems are missing. For Duffing and the pendulum with spring the coefficients are poorly conditioned at 1% noise (median least-squares error 4 to 8%).
- **Few structures:** without the held-out ones, training sees 8 distinct PDE skeletons and 3 distinct Hamiltonian skeletons.
- **In the vault:** `physics_v1_200k` was written on 27 December 2026 in 40 shards, 12,500 records per system. It was generated a second time from its seed for the analysis of the run, with the same training targets and test records.

## Composite laws (`physics_data.py --systems composite_field,composite_potential`)

| Corpus | Records, seed | Used by |
|---|---|---|
| `physics_v1_composite_cpu` | 8,000, 43 (three fields to one potential) | CPU runs with diverse structures |
| `physics_v1_composite_80k` | 80,000, 202643 (60,000 fields, 20,000 potentials) | `implicate_v3_physics_identifiable` (notebook 10) |

- **Purpose:** to widen the set of structures, because models trained on the 16 named systems did not write a withheld physical structure as their first hypothesis. The CPU runs show that it does not change this; it improves the terms that the network proposes. The run with 46 million parameters agrees with the first part: its first hypothesis recovers <!--claim v3.new_structure.model.physics.recovered-->1 of 800<!--/claim--> withheld physical laws, and the selection among five hypotheses names <!--claim v3.new_structure.model_selected.physics.skeleton-->3<!--/claim-->.
- **Fields:** `u_t = D u_xx` plus 0 to 2 of `u, u^2, u^3, u_x, u u_x`, or `u_tt = c2 u_xx` plus 0 to 2 of `u, u^3, u_x, u_t`, with random coefficients of magnitude 0.25 or more. Sixth-order differences in space, fourth-order Runge-Kutta in time.
- **Potentials:** 1 to 3 of `q, q^2, q^3, q^4, 1 - cos q` with a confining term.
- The acceptance check, the noise levels and the split are the same. A composite record that equals a held-out law goes to the test tier, not to training (`test_held_out_structures_stay_held_out`).
- **Unequal frequencies.** Each composite structure is rare beside the named systems. In the training part of notebook 10, <!--claim v3.training_records.square_and_quartic-->27,154<!--/claim--> of <!--claim v3.training_trajectories-->63,271<!--/claim--> trajectories have the structure q^2 + q^4 (double well and Duffing) and <!--claim v3.training_records.cosine_and_quartic-->698<!--/claim--> have cos(q) + q^4, which looks almost the same on the observed range. A trained network can learn such frequencies. A baseline that ignores them is at a disadvantage on noisy records ([docs/RESULTS.md](../docs/RESULTS.md#what-the-lead-in-g6-consists-of)). Compare with one that uses them.
- **Limits:** the vocabulary of terms is the one of the sparse-regression library, so this corpus says nothing about laws with unknown terms. Laws with other terms are out of scope.

## Mathematics corpus for new runs (`data_factory.py --disambiguate-tasks`)

| Corpus | Records, seed | Used by |
|---|---|---|
| `math_v1_cpu` | 12,000, 42 | CPU reference runs |
| `math_v1_200k` | 200,000, 202642 | `implicate_v3_physics_identifiable` (notebook 10) |

Equal parts of explicit functions, implicit curves and derivatives. The input has no observation noise. In `math_v1_cpu` the training part has 16 function skeletons, 7 curve skeletons and 9 derivative skeletons, and rare skeletons occur a handful of times.

`data_factory.py` writes the time of creation into the headers of the compressed shards. The checksum of a shard, and `corpus_sha256` in the reports, therefore change with every generation although the records are the same.

## Split of all new corpora

The split is a function of the canonical target: 64 bits of a salted SHA-256 decide the tier. Equal laws written differently stay together. The tiers are unseen constants, unseen skeletons (Klein-Gordon, pendulum with spring and 8% of the others) and unseen families (KdV, radial Kepler, lemniscates, derivatives of logarithms). `train.py` recomputes the tier of each record and stores the hashes of all training targets in the checkpoint.

The three corpora of notebook 10 together, with 2 % each for the validation tier and the tier of unseen constants, after removal of repeated targets:

| Part | Records |
|---|---|
| training | <!--claim v3.split.records.train-->335,504<!--/claim--> |
| validation | <!--claim v3.split.records.validation-->5,976<!--/claim--> |
| unseen constants | <!--claim v3.split.records.known-->5,810<!--/claim--> |
| unseen skeletons | <!--claim v3.split.records.new_structure-->60,847<!--/claim--> |
| unseen families | <!--claim v3.split.records.new_family-->33,912<!--/claim--> |

At most 200 records per type of each test tier were scored.

"Unseen constants" measures interpolation: a withheld constant can have a training neighbour 0.001 away. In notebook 10 this is the rule for laws with one constant: <!--claim v3.split.heat.equal_to_3_digits-->119 of 119<!--/claim--> heat and <!--claim v3.split.pendulum.equal_to_3_digits-->123 of 123<!--/claim--> pendulum records agree with one training record to three digits, but only <!--claim v3.split.duffing.equal_to_3_digits-->19 of 200<!--/claim--> Duffing records.

## Expressions from the Rust exporter (`cartesian-cli export-dataset`)

No checkpoint has been trained on it. It is the source for a larger mathematics corpus.

- **Content.** Explicit functions, implicit curves and derivatives in equal parts, with 64 points and a 64x64 raster. Points of implicit curves satisfy |F| <= 1e-6.
- **Published run.** <!--claim export.sharded.num_samples-->100,000<!--/claim--> records in ten shards. <!--claim export.sharded.duplicates_rejected-->12,773<!--/claim--> draws were rejected because their target occurred before in the same task.
- **Split.** By a hash of the canonical target, 8 : 1 : 1: <!--claim export.sharded.train-->79,905<!--/claim-->, <!--claim export.sharded.val-->9,848<!--/claim--> and <!--claim export.sharded.test-->10,247<!--/claim--> records. This rule and its normal form differ from those of `splits.py`; a function can be a target in test while its derivative record is in training.
- **Limits.** The families are finite. The exporter returns an error instead of repeating targets. The largest run was 100,000 records.
- Shards written by version 0.7.0 repeat targets and contain no points on implicit curves. Do not use them for training.

## Theories of the inductive prover (`cartesian_ai/prover/prover_data.py`)

- **Content.** Generated theories of 2 to 5 recursive functions on natural numbers, Booleans, lists and binary trees, with conjectures and proofs found by a search without a network. Every proof used for training was accepted by Lean.
- **External part.** 70 problems of the TIP collection, ported to numbers, lists and trees of natural numbers, under the BSD licence in `benchmarks/prover_v1/TIP_LICENSE`. They are used for testing only, and their functions are withheld from training.
- **Split.** By definition: the functions of the main test tier occur in training neither as syntax nor by behaviour on fixed inputs.
- **Sizes, CPU profile** (`corpus/meta.json` in the folder of the registered run, seed 2026). 3,000 training theories were drawn. They gave 7,733 training theorems, of which the search without a network proved 4,397, and 87,896 training states. Validation: 100 theorems in 50 theories. The test tiers are in `benchmarks/prover_v1/`. The corpus is not in git; the stage `data` of the pipeline rebuilds it.
- **Sizes, GPU profile.** 40,000 training theories are planned. This corpus has not been built.
- **Leakage audit.** All 11 counts of the registered corpus are 0. An earlier build was stopped by the audit because two training theorems were also test items (`cartesian_ai/prover/DEVIATIONS.md`, D22).
- **Limits.** One generator with small functions. Unproved conjectures in the test tiers may be false; they stay in the denominator.
