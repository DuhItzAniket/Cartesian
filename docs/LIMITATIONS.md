# Limitations

This document lists what Project Cartesian does not show, the assumptions behind its results, the goals of the roadmap that are not met, and the statements of earlier releases that are withdrawn. The results themselves are in [RESULTS.md](RESULTS.md).

**Contents.** [General](#general) · [Symbolic engine](#symbolic-engine-abscissa) · [Plotting](#plotting-ordinate) · [Physics](#physics-applicate) · [Relativity](#relativity-spissitude) · [Proofs](#proofs-axioma) · [Learning](#learning-implicate) · [Inductive prover](#inductive-prover) · [Runtime](#c-runtime) · [Studio and bundle](#studio-and-bundle) · [Unmet goals](#unmet-goals) · [Withdrawn statements](#withdrawn-statements)

## General

- **No independent replication.** All results were produced by the project's own programs on Linux x86-64. Parts of the code were checked against `mpmath`, extended precision or a second implementation, but nobody outside the project has repeated the results.
- **Few comparisons with other software.** There is no comparison with other computer algebra systems, plotting programs, integrators or numerical relativity codes. The registered baselines for the neural models were written by the project. Two symbolic regression packages, PySINDy and Operon, were run in an exploratory comparison only (see [Learning](#learning-implicate)).
- **Small or self-made test sets.** Many tables rest on fewer than 40 cases chosen by hand. Larger sets come from the project's own generators, so they describe those generators and not practice.
- **Prior work.** Equality saturation with proofs, Lean checks of an untrusted search, interval plotting, tape shortening, grammar-constrained decoding and symplectic integration are established methods. The project combines them. It makes no claim to be the first with any of them.
- **Timings** are valid only for the processor, compiler and load recorded with them.
- **Bit-identical results** need the same compiler flags, mathematical library and, for the networks, the same number of threads.
- **Literature.** The bibliographic data were checked without access to every publisher's page. Fields that could not be confirmed must be checked before submission of the paper.

## Symbolic engine: Abscissa

- A certificate states equality in exact arithmetic wherever both sides are defined. It does not state that two floating-point evaluations agree. A rewrite can remove a point where the original is undefined.
- The 28 rules are ring identities. `sin`, `cos`, `exp`, `ln`, `sqrt`, division and general powers are treated as unknown symbols. There are no trigonometric, logarithmic or exponential identities.
- Steps that involve rounding cannot be certified: Lean compares exact rational numbers, so `0.1 + 0.2` is not folded to a rounded sum.
- The simplifier returns the cheapest form among the terms that its restricted search visited. This holds even when the search reports that it is saturated.
- Fewer occurrences of a variable usually narrow an enclosure, but not always.
- A certificate that only the Rust code has replayed is marked `LocalCheckOnly`. Only a verdict of `axioma-check` counts as verified by Lean. The data generator and the plotting benchmarks use certificates without calling Lean.
- `differentiate` returns an undefined value wherever the arguments of `min` or `max` are equal or the argument of `abs` is zero, also where the function is differentiable there.
- In certificates of the application π and Euler's number are the variables `_pi` and `_e`, so they hold for the true constants. Decimal numbers are the nearest doubles there: a certificate about `0.1x` speaks of 3602879701896397/2^55. The application has no check by Lean; the automatic tests give 12 of its certificates to `axioma-check`, which says nothing about the certificate of a user.
- The derivative in the application has no certificate either. Its products are put into the usual form by code that is tested and not proved (`app/bridge/src/algebra/products.rs`), and the result is compared with dual numbers at up to 64 points. The difference is a share of the larger value. Points at which rounding could hide a wrong formula, or at which both values are 0 because they are too small for the computer, do not count; with fewer than 8 others the result is a Preview. `x/x` is cancelled there: at x = 0 the formula continues the derivative.
- The conditions of a simplified or derived equation in the application name the base of a power with a letter in its exponent as positive: `0 x^a` becomes 0 with x > 0. That is enough, but not necessary where the exponent is a whole number.
- `integrate_verified` checks an antiderivative numerically at fixed points. This is not a proof.
- Differentiation simplifies the result at every level, so products of several hundred factors take seconds.
- The reader for formulas (`abscissa::notation`) decides ambiguous input by fixed rules and warns. It does not guess from the context, so `f(x)` in an expression is f times x, and `i` is a parameter, not the imaginary unit. Not every ambiguous input gives a warning: `√3/2`, `e^x/2` and `x²/2` are read by the rules of precedence without one. The rules were checked by reading inputs, not with users.
- A definition such as `r(θ) = 1 + cos θ` is a graph over the horizontal axis, not a curve in polar coordinates. Functions of several variables cannot be defined.
- Inverse trigonometric and inverse hyperbolic functions cannot be entered, because expressions have no operation for them.
- Odd roots such as `cbrt(x)` are written with `max`. Their symbolic derivative is undefined everywhere; the forward-mode derivative is correct for x ≠ 0. The symbolic derivative of `tanh` overflows for large arguments and is then undefined.
- Near 0 the rewritten `sinh`, `tanh`, `coth` and `csch` lose relative accuracy by cancellation. For example, `coth x - 1/x` gives -5.6e-6 at x = 1e-6, where the true value is 3.3e-7. Their enclosures stay valid, but are wide there.

## Plotting: Ordinate

- A tile marked positive or negative contains no zero **if** the processor rounds `+ - * /` and `sqrt` as IEEE 754 requires and the library functions `sin`, `cos`, `exp`, `ln` and `atan2` err by at most 2 units in the last place. With affine refinement the same is needed for `asin` and `acos`. The second condition was sampled for all seven functions (largest error seen 0.510), not proved.
- The Rust code itself is tested, not verified. The Lean theorems about intervals do not apply to it.
- Undecided cells are not claimed to contain a zero. The plot shows where the curve can be, to the depth of the subdivision.
- The combined plotter (intervals and affine forms) leaves fewer undecided cells on some families of curves but makes about a third more evaluations over all of them. Affine arithmetic gains nothing on squared curves, its intended use.
- The enclosure refers to the compiled expression. `differentiate` and `simplify_numeric` fold constants with rounding, so the enclosure of a derivative refers to the rounded constants. The certified simplifier folds only if the result is exact.
- Direct manipulation finds a local minimum of the squared equation at the dragged points. It was measured from starting points close to the solution.
- Complex plots: refined positions of zeros and poles are numerical. Essential singularities and functions with `abs`, `min` or `max` are reported as unresolved. "Branch cut" means that some part of the expression is discontinuous, not necessarily the whole function.
- The shader source was validated for syntax and types and interpreted on the processor. It was never executed on a GPU, and at undefined points its value is unspecified.

## Physics: Applicate

- Accuracy was measured on smooth solutions with known answers. Shocks, turbulence, irregular domains and adaptive grids are not treated. All finite-difference solvers are of second order.
- Step limits are frozen-coefficient (von Neumann) criteria. For nonlinear equations they do not prove stability.
- Conservation of a norm or of a discrete energy to rounding does not imply an accurate solution. With a nonlinear term the wave solver does not conserve the energy exactly.
- Observed orders come from three grids each.
- Gray–Scott has no reference solution. The Burgers solver has no shock capturing and can diverge at any step if the viscous layer is not resolved.
- Splitting integrators need H = T(p) + V(q). For the double pendulum the implicit method of order 4 misses the energy gate; order 6 meets it.
- Special solvers in three dimensions: only the heat equation.
- **General solvers** for the user's own equations ([METHODS, sections 8.4 and 9.7](METHODS.md#84-general-systems)):
  - The tolerance limits the estimated error of each step in every unknown. The error at the end is not bounded and grows quickly in chaotic systems. The field solver does not estimate its error in space.
  - They do not conserve energy, norm or volume. For long runs of mechanical systems use the symplectic methods.
  - Field equations have an explicit method only. Diffusion on fine grids and stiff reactions therefore need many small steps, and a coarser grid is the only remedy. The implicit method is available for systems of equations; if every equation depends on every unknown, its cost grows as n³.
  - Not covered: constraints such as incompressibility, shocks, boundary values that change with time, irregular domains, adaptive grids, derivatives above the second, delays and noise.
  - The step limit of the field solver is proved only for linear periodic equations with constant coefficients and solutions that do not grow, and rests on a stability region that was checked at points. "Growth without bound" and all warnings are diagnoses from numbers. A run without a warning can be wrong: shocks, for example, give none.
  - What is much shorter than the steps can be missed without a trace: an impulse in f(t), two events close together. By default a step is at most a thousandth of the run if the equations contain t or there are events. Agreement of two runs does not exclude it.
  - Diffusion that vanishes with the solution is right only if it is entered as a flux. Written out, the front stands still on every grid; there is a warning.
  - Outflow ends suit transport that leaves. For waves of coupled fields, of which one part enters, there is no absorbing boundary. Reflection at the other kinds of ends is recognised for single equations only.
  - At large tolerances the explicit method can step across a singularity.
  - Everything runs on one thread. Results of the solvers are equal bit for bit only for the same build; other systems and WebAssembly can differ in the last digits. WebAssembly was tested under Node.js, not in a browser.
  - The Studio does not use these solvers.

- **Surfaces** ([METHODS, section 10](METHODS.md#10-surface-meshes)) are made from samples on a grid. Parts smaller than a cell can be missing. For F(x, y, z) = 0, parts of any size can be missing as well: where F does not change its sign, as on a sphere given by a square, and where two sheets lie closer together than a cell. The application therefore examines the cells away from the triangles with interval arithmetic and says in how many of them something may be missing; cells beside triangles are not examined, and neither is z = f(x, y), where whatever is narrower than a cell can be missing. Surfaces are never "Enclosed". The measured distance holds at the test points on the triangles that exist and can be larger between them. The edge of the domain is looked for in z = f(x, y) only; other surfaces end up to a cell early there. Jumps are recognised by numerical criteria, so a small step can be drawn as a wall and an extremely steep continuous surface can be left out.

## Relativity: Spissitude

- Geodesics are integrated in given metrics. The project does not solve Einstein's equations.
- The precession, deflection, delay and Hénon–Heiles results use hard-coded equations. Metrics from tapes are used for connection coefficients and tested separately.
- The reported precession, deflection, delay and critical impact parameters are for equatorial orbits and rays. Conservation was also tested on one inclined Kerr orbit. The adaptive Runge–Kutta method lets the invariants drift in proportion to the time; at its default tolerance the angular momentum is off by 2.0 × 10⁻⁹ after 41 radial periods. Long runs need the Hamiltonian integrator or a much smaller tolerance. The accuracy of the position over long times was not measured for this orbit.
- Rays that pass close to the photon orbit need small steps. With very coarse steps the tracers report `integration_failed` instead of a result.
- The interval of special relativity is preserved to 10⁻¹³ up to 0.9999 of the speed of light only in light-cone coordinates.
- Polytopes above four dimensions: simplex, cube and cross-polytope and their slices only. The check of their faces covers incidences and the Euler relation, not the coordinates. A slice can be refused if the body is nearly as flat as the tolerance.
- Norm preservation of long products of rotations rests on normalizing the quaternions after every step.
- Lyapunov exponents are finite-time estimates. The exponents of the chaotic orbits have standard errors of a few percent, computed as if the time blocks were independent.

## Proofs: Axioma

- The theorems concern exact arithmetic. No theorem states anything about the floating-point results of the Rust or C++ programs.
- The interval theorems assume correctly rounded operations and no overflow, and describe an evaluator written in Lean. Library functions such as `sin` enter only through assumed bounds at the end points.
- The agreement of automatic and symbolic differentiation does not cover `abs`, `min`, `max` and powers with a variable exponent. That the result is the analytic derivative is shown for polynomials only.
- The theorems on symplectic integrators concern one degree of freedom, with a force that depends on the position only; time reversal is proved for a linear force. The Courant theorem concerns one linear mode. That larger steps make the scheme blow up is not proved.
- The theorems on geodesics concern the differential equations and flat spacetime. The drift of the Runge–Kutta integrator is not bounded.
- A theorem rests on the Lean kernel and on the axioms `propext`, `Classical.choice` and `Quot.sound`. The certificate checker is compiled code, so its verdict also rests on the Lean compiler.

## Learning: Implicate

- **Synthetic data only.** No model was tested on measured data.
- **Known structures.** For the CPU reference model it was not shown that it does better than a list of all training structures with a least-squares fit and an information criterion. Its only advantage in total (<!--claim cpu_ref.composite.own_rules.constants.selected.all_physics-->521<!--/claim--> against <!--claim cpu_ref.composite.constants.closed_list.all_physics-->507 of 560<!--/claim--> records, for models trained with composite laws) comes from an exploratory comparison. The model with 46 million parameters on corrected data beats such a list in a registered test, but only on noisy trajectories, and not a list that also knows the training frequencies (see below).
- **Unseen structures.** The first hypothesis of the CPU reference model never was a withheld physical law, that of the 46-million-parameter model on corrected data was one for <!--claim v3.new_structure.model.physics.recovered-->1 of 800<!--/claim--> records. No method that uses a network recovered a physical law of a withheld family.
- **Constants.** The CPU reference model predicts constants with a median error of <!--claim cpu_model.unseen_constants.model.constant_error-->17 %<!--/claim-->. Accurate constants come from the fit that follows.
- **Interpolation.** "Unseen constants" means that the exact set of constants is new. A training record with almost the same constants can exist.
- **Baselines.** The library of the sparse regression contains every term of the data generators. This favours it, and also the combination of network and regression.
- **Order of the analysis.** The closed-list baselines were added, and the composite runs were scored a second time, after test results were known. These comparisons are marked in [RESULTS.md](RESULTS.md#network-against-a-closed-list).
- **Spread between runs.** Two trainings of the same configuration recover <!--claim cpu_ref.composite.structures.recombined.physics-->48<!--/claim--> and <!--claim cpu_ref.composite_repeat.structures.recombined.physics-->60 of 80<!--/claim--> records with unseen physical structures.
- **Noise.** At 3 % noise the first CPU run recovers 100 of 121 physics records with new constants.
- **Registered run on corrected data (`implicate_v3_physics_identifiable`, 46 million parameters).** Five of seven gates are met. Two are not: the network names withheld structures for <!--claim v3.gate.g4.count-->48 of 1,400<!--/claim--> records (G4), and regression over its terms recovers <!--claim v3.gate.g7.count-->427<!--/claim--> of 800 laws of new structure against <!--claim v3.gate.g7.versus-->626<!--/claim--> for regression over all training terms (G7). As registered, the model is described as a classifier over known structures with regression of the constants.
- **Meaning of its lead over the closed list (G6: <!--claim v3.gate.g6.count-->2,297<!--/claim--> against <!--claim v3.gate.g6.versus-->2,166 of 2,440<!--/claim-->).**
  - It exists only on trajectories with 0.5 to 3 % noise of three systems. On field equations the list recovers <!--claim v3.known.training_structures_ic.fields.recovered-->1,624<!--/claim--> and the network <!--claim v3.known.model_selected.fields.recovered-->1,620 of 1,629<!--/claim-->, on trajectories without noise <!--claim v3.known.training_structures_ic.trajectories_noise_0.recovered-->198<!--/claim--> and <!--claim v3.known.model_selected.trajectories_noise_0.recovered-->196 of 198<!--/claim-->.
  - It was not found against a list that uses the frequencies of structures and constants in training: <!--claim v3.known.list_prior.physics.recovered-->2,300<!--/claim--> against <!--claim v3.known.model_selected.physics.recovered-->2,297<!--/claim--> (p = <!--claim v3.known.model_selected.vs_list_prior.physics.recovered.p-->0.71<!--/claim-->).
  - It is a lead in naming the structure. The refitted laws agree with the true ones in <!--claim v3.known.model_selected.physics.law_agrees-->2,329<!--/claim--> and <!--claim v3.known.training_structures_ic.physics.law_agrees-->2,323<!--/claim--> cases (p = <!--claim v3.known.model_selected.vs_training_structures_ic.physics.law_agrees.p-->0.24<!--/claim-->).
  - The last two points are exploratory. The improved lists were written after the test scores had been seen. They do not change the registered result, and they do not show that lists are better than the network.
- **Limits of this run.** One training, so the spread between seeds is unknown. At most 200 records per type and tier, from the generators of the training data. All recovery rates count refitted laws; before refitting <!--claim v3.known.model_selected.noise_0_01.exact-->0 of 600<!--/claim--> physics records at 1 % noise are exact, and <!--claim v3.known.model_selected.physics.exact-->2 of 2,440<!--/claim--> over all noise levels, against <!--claim v3.known.training_structures_ic.physics.exact-->253<!--/claim--> for the registered closed list. For heat, wave, pendulum and harmonic oscillator nearly every test constant has a training neighbour that agrees to three digits. Functions, curves and derivatives of this run were not compared with a closed list. The loss was still at its lowest value in the last step, so longer training was not tested.
- **Comparison with PySINDy and Operon.** It is exploratory: the test records had been scored and analysed before, and no gate depends on it.
  - PySR was not run, because its Julia packages could not be downloaded. The optimizer MIOSR of PySINDy was not run either. Nothing follows about them.
  - The primary count concerns the exact structure (known structures: PySINDy <!--claim external.primary.pysindy-->2,207<!--/claim-->, network <!--claim external.primary.model_selected-->2,297<!--/claim--> of 2,440). It does not show that the network describes the motion better. With the constants that PySINDy wrote, its law agrees with the true one in <!--claim external.known.pysindy.trajectories.law_agrees_own_constants-->762<!--/claim--> of 811 trajectories, that of the refitted network in <!--claim v3.known.model_selected.trajectories.law_agrees-->704<!--/claim-->.
  - The refit common to all methods fails on noisy trajectories even for the true structure (<!--claim external.known.true_structure_refitted.trajectories.law_agrees-->709 of 811<!--/claim--> agree).
  - The scores of the tools on trajectories include a ranking by integration in time that the adapter adds. With the rules of the tools alone PySINDy recovers <!--claim external.known.pysindy_own_rule.trajectories.recovered-->378<!--/claim--> and Operon <!--claim external.known.operon_own_rule.trajectories.recovered-->354<!--/claim--> instead of <!--claim external.known.pysindy.trajectories.recovered-->608<!--/claim--> and <!--claim external.known.operon.trajectories.recovered-->604<!--/claim--> of 811.
  - The setting of PySINDy that was best on validation recovers <!--claim external.new_family.pysindy.kdv.recovered-->154<!--/claim--> of 200 Korteweg–de Vries records, its own rule <!--claim external.new_family.pysindy_own_rule.kdv.recovered-->200<!--/claim-->. The misses are a fault of the chosen setting on the given grid, not a limit of the tool.
  - The counts for functions and derivatives of new structure depend on notation and come from samples of 100 records.
  - The libraries contain all terms of the generators, and the tools were tuned over larger grids than the internal rules. Other users with other data can get other results.
- **Released models (v0, v1, v2, physics-45m).** They were trained by earlier code, on corpora in which the inputs of all wave records and of nearly all heat records did not determine the coefficient. Their published evaluations used records from training shards; for physics-45m, <!--claim baseline45m.in_training-->55/66<!--/claim--> belong to the training split. These scores stay withdrawn.
- **Held-out scores of the released models.** They exist since 27 December 2026 and are narrow:
  - The split was random over records. The targets are new, but the structure of every scored record occurs in training. The scores test new constants and say nothing about new structures.
  - They do not show a benefit of the network. A closed list of the training structures recovers <!--claim released.v0.unseen.closed_list.overall.recovered-->532/543<!--/claim-->, <!--claim released.v1.unseen.closed_list.overall.recovered-->577/600<!--/claim-->, <!--claim released.v2.unseen.closed_list.overall.recovered-->584/600<!--/claim--> and <!--claim released.physics-45m.unseen.closed_list.overall.recovered-->572/588<!--/claim--> records and the network with selection <!--claim released.v0.unseen.model_selected.overall.recovered-->514<!--/claim-->, <!--claim released.v1.unseen.model_selected.overall.recovered-->585<!--/claim-->, <!--claim released.v2.unseen.model_selected.overall.recovered-->585<!--/claim--> and <!--claim released.physics-45m.unseen.model_selected.overall.recovered-->580<!--/claim--> (v0, v1, v2, physics-45m).
  - Heat, wave and Burgers records have no score, for the reasons above and because the input has no time axis.
  - The four models were scored on four corpora, so their numbers are not a ranking.
  - At most 100 records per type, no noise, and p values without correction for their number. The closed list for functions, curves and derivatives was added after the scores of the network were known; its variant with rounded constants also after its own first scores.
  - The structure must equal that of the target. A sine and a shifted cosine are one function but two structures, which moves the scores for derivatives by several records, in v1 and physics-45m by more than 10.
- **Domains.** The physical laws have one space dimension and time, or one degree of freedom. Laws with terms outside the generators were not tested.
- **Decoding.** The search over structures that repairs the heat and wave equations exists in Python and in the C++ runtime. The second half of the repair, the choice by misfit and number of constants, needs Python: the runtime has the criterion, but no code that computes the misfit.
- **Hybrid method.** It has validation counts and no test. New test records exist, the protocol is a draft, and nothing has been scored.
  - The network takes no part yet: its weights are not on the machine where the method was developed. That its proposals help has not been shown.
  - The wider library was written with the generators in view and contains the terms of the withheld families. A law with another term is not found. The method then returns its best approximation. A notice says so if the deviations are larger than the given uncertainties or the rounding, or follow a pattern. Without uncertainties a wrong law with small deviations and no pattern passes ([METHODS.md, section 14.9](METHODS.md#149-hybrid-method)).
  - The validation trajectories had been used by an earlier study with similar rules, and the gates were set with its counts in view.
  - J is not a probability. The limits of the notice (6 for J, 90 % explained, 3.3 standard deviations, 10 points) were set by hand.
  - Measured pairs: the rule was chosen on synthetic laws with Gaussian noise. One wrong point is reported and not removed; several wrong points, errors in x and correlated errors are not treated. With up to 10 points or with 5 % noise another law than the true one is often first. Laws with a pole between two points are not considered, except 1/x and 1/x². Training shares of synthetic functions enter the prior.
  - The new test can hardly show a gain by the network of more than about 1.3 percentage points on known structures, because the method alone misses so few of them by the validation counts.
  - Trajectories need position and momentum with mass 1, and fields a complete grid of at least 33 by 33 values.
  - Constants that the data do not determine can differ between the C++ engine and Python, although the laws and their J agree.
  - Without uncertainties the method takes deviations below 2·10⁻⁶ of the largest |y| for rounding, so it cannot see a small change of a large y: a frequency of 10 MHz that swings by 2 Hz is called a constant and explained to 100 %. The application refuses such data and asks to subtract a constant, and it computes the explained share from the deviations. With uncertainties the laws are compared rightly, but a law at that level comes without the signs for a pattern and, if it has few constants, for few points.
  - In the application: measured pairs only, 5 to 10,000 of them; more are refused and not thinned out. It gives no standard errors of the constants. A search with 500 pairs or more took 6 to 10 seconds on a laptop, the limit of the plan is 0.2 s for the median of laws ([research log](RESEARCH_LOG.md)); the time on a phone is not known. In the browser it shows no share that is done. The page says where the data leave the constants of a law open, by the slopes at the fit; it does not fit again, so in such a law the constants are not always those of the smallest deviation. The bars of more than 2,000 uncertainties are not drawn.
- **No confidence.** The models always return a well-formed expression and give no calibrated measure of trust.

## Inductive prover

- The domain is narrow: equations about recursive first-order functions on numbers, truth values, lists and trees. It is not a prover for mathematics in general, and lemmas are not invented.
- Search runs on a Python copy of the goal. Lean checks only complete proofs and a sample of single steps.
- The theorems of the main test are generated by the project. Those that no method proves may be false; they count as unsolved. The external part consists of 70 problems on natural numbers, lists and trees, translated by hand.
- **The network does not beat a linear model.** On the primary tier the linear model proves <!--claim prover.c_defs.64.linear-->57.9 %<!--/claim--> and <!--claim prover.c_defs.256.linear-->63.3 %<!--/claim--> of the theorems within 64 and 256 steps, the network <!--claim prover.c_defs.64.neural-->56.2 %<!--/claim--> and <!--claim prover.c_defs.256.neural-->62.1 %<!--/claim-->. Gate G5 failed.
- **The lead over simple search policies is small.** Against the best of them it is about 3 percentage points, with lower bounds of <!--claim prover.c_defs.64.vs_freq_size.low-->0.3 %<!--/claim--> and <!--claim prover.c_defs.256.vs_freq_size.low-->0.6 %<!--/claim-->. At 64 steps the exact McNemar test does not confirm it (p = <!--claim prover.c_defs.64.vs_freq_size.p-->0.11<!--/claim-->). That policy was tuned at 256 steps; at 64 steps another value of its parameter was better on validation.
- **The goal.** It was not shown that conditioning on the goal helps on the primary tier. Gate G4 failed.
- **Time.** At 4 s per theorem the network is no better than the best simple policy (<!--claim prover.c_defs.4s.neural-->60 %<!--/claim--> against <!--claim prover.c_defs.4s.freq_size-->61 %<!--/claim-->). Gate G6 failed.
- **Definitions.** Exchanging the definitions of the functions for those of another theorem changes the validation loss only a little. It cannot be said that the network understands them.
- **External problems.** The lead of the network there (<!--claim prover.d_tip.256.neural-->73 %<!--/claim--> against <!--claim prover.d_tip.256.linear-->66 %<!--/claim--> for the linear model) is one uncorrected comparison among several on 70 problems, without a registered gate. It is a hint, not a finding.
- **Automation of Lean** was given 4 s per theorem and default options. Its rates and the rates within a number of steps are not comparable as performance.
- **Small tiers.** With 240 theorems, differences below about 9 percentage points may go unnoticed. The intervals are taken over theories and do not cover the spread between the three trainings.
- **Very large steps.** Lean can reach its work limit (200,000 heartbeats) while it checks a step with a very long formula. It happened once in the automatic tests, at a line of more than 10,000 characters (28 December 2026, run 52321168794); 31 fixed sets with together about 79,000 random steps showed no further case. A proof with such a step counts as not found, never as proved.
- **Changes before registration.** The generator, the comparison of statement shapes, the time limit and the number of trainings were changed on the basis of pilots and of the leakage audit, before the test was registered. They are listed in `research-ai/cartesian_ai/prover/DEVIATIONS.md`.

## C++ runtime

- Agreement with PyTorch in FP32 was measured on small models and on the four released ones, with 1,000 inputs from the generators each. The largest difference on released weights is <!--claim released.v1.parity.fp32-->3.4 × 10⁻⁴<!--/claim-->. On the weights of the registered run it is <!--claim v3.parity.fp32.max_abs_dlogit-->1.8 × 10⁻⁴<!--/claim-->.
- INT8 misses the gate of 10⁻³ by a factor of several hundred on the small model and of up to a few thousand on the released ones (<!--claim released.v0.parity.int8-->0.76<!--/claim-->, <!--claim released.v1.parity.int8-->1.17<!--/claim-->, <!--claim released.v2.parity.int8-->2.41<!--/claim--> and <!--claim released.physics-45m.parity.int8-->1.11<!--/claim-->), and it changes some decoded sequences. On the weights of the registered run the largest difference is <!--claim v3.parity.int8.max_abs_dlogit-->2.7<!--/claim-->. Its results are not identical between compilers.
- The structure beam was compared with Python on small models only, not on the released weights. In INT8 its list can differ from that of FP32. Where two candidates have nearly the same score, rounding decides, and C++ and Python may differ.
- There is no `.safetensors` reader, no 16-bit mode, and no direct coupling to the other engines in one process.

## Studio and bundle

- The six laboratories of the browser page are JavaScript previews. They do not run the Rust plotter or the C++ solvers. The first laboratory rounds outward, assuming an error of at most 4 units in the last place for `Math.sin`.
- Decoding of drawn sketches was tested only with untrained weights. The default search of the Studio, over structures, was chosen on generated functions and curves with one small CPU model, not on drawn sketches and not on the released models. The page samples a sketch by arc length, while the training data sample x uniformly; a trained model may lose accuracy for this reason.
- The bundle exists for Linux x86-64, needs Python 3.10 or later, and has no graphical program of its own.

## Unmet goals

The main goals from the roadmap and the project issues that are not met, or not shown. "Open" means that a measurement exists that does not decide the goal; "not measured" means that none exists. [ROADMAP.md](../ROADMAP.md) lists all deliverables and gates, met or not, with the evidence.

| Goal | State |
|---|---|
| Trigonometric, logarithmic and exponential rewrite rules with Lean proofs | not done |
| Bounds for library `sin`, `cos`, `exp`, `ln` proved in Lean | not done |
| Median certificate replay below 5 ms | met for 12 hand-picked certificates (median 3.2 ms); not measured on others |
| Published corpus of certificates (`rewrite_cert_corpus_v1.parquet`) | not done; the fuzzer regenerates its certificates from a seed |
| GPU renderer with 60 frames per second at 1920×1080 | not done; the shaders were never run on a GPU |
| Fewer tiles on squared curves by affine arithmetic | **missed**: reduction <!--claim affine.family.squares.tile_reduction-->0<!--/claim--> % |
| Below 2 ms per iteration of direct manipulation at 16 parameters | open; the published run has at most 4 parameters |
| Files `sketch_primitives_v0` and `implicit_1k.parquet` | not done; a program generates the 1,000 curves |
| Studio plots computed by the Rust plotter; display of fitted formulas in the Studio | not done |
| 2.5 × 10⁸ tape instructions per second and core, 10⁹ in batches | partly met: for three tapes inside the C++ library at least <!--claim tape_vm.gate.kepler.scalar-->4.3 × 10⁸<!--/claim--> and <!--claim tape_vm.gate.double_pendulum.batch8-->1.1 × 10⁹<!--/claim-->; **missed** for single evaluations of the two tapes of `cartesian_bench`, 1.2 to 1.9 × 10⁸ ([RESULTS.md](RESULTS.md#timings)) |
| Energy error below 10⁻¹⁰ for the double pendulum at order 4 | **missed**: <!--claim energy_gate.double_pendulum_gl4-->2 × 10⁻⁹<!--/claim-->; order 6 meets it |
| Three-dimensional equations other than heat; FitzHugh–Nagumo; tracking of the Ehrenfest residual | not done |
| 120 steps per second of the quantum solver on a 256×256 grid | not measured |
| Data set `pde_trajectories_v1` (40 GB) and `cartesian_pde_eval.parquet` | not done |
| Spacetime interval preserved to 10⁻¹³ in Cartesian coordinates | **missed**; met in light-cone coordinates |
| Precession within 10⁻⁷ of the 1PN formula | restated: that formula is itself less accurate; the gate is met against the exact integral |
| Norm, energy and angular momentum within 10⁻¹⁰ over 10,000 orbits | met for two equatorial Schwarzschild orbits, and for an inclined Kerr orbit with the Hamiltonian integrator at a step of 1/32 M; **missed** for the Kerr orbit with RKF45 at its default tolerance |
| Images of a black-hole shadow | not done |
| Data set `gr_geodesics_v1` (12 GB) and its generator | not done |
| 10 million exported records at 25,000 per second | not done; largest export <!--claim export.sharded.num_samples-->100,000<!--/claim--> records, at about 9,000 per second |
| Data for symbolic integration; 92 % recovery for derivatives and integrals | integration not done. For derivatives the first answer equals the true function in <!--claim released.v0.unseen.model.symbolic_diff.law_agrees-->88<!--/claim-->, <!--claim released.v1.unseen.model.symbolic_diff.law_agrees-->99<!--/claim-->, <!--claim released.v2.unseen.model.symbolic_diff.law_agrees-->99<!--/claim--> and <!--claim released.physics-45m.unseen.model.symbolic_diff.law_agrees-->100<!--/claim--> of 100 records and the closed list in all; checked numerically, not by a proof |
| No target shared by training data and test sets | **missed** for the CPU model: one of the 24 targets of the project's own regression set occurs in training |
| At least 85 % of structures right on held-out functions with a median R² of 0.999, and 80 % on 1,000 held-out curves and sketches (v0) | partly met: right structure for <!--claim released.v0.unseen.model.explicit_1d.skeleton-->82<!--/claim-->, <!--claim released.v1.unseen.model.explicit_1d.skeleton-->96<!--/claim-->, <!--claim released.v2.unseen.model.explicit_1d.skeleton-->99<!--/claim--> and <!--claim released.physics-45m.unseen.model.explicit_1d.skeleton-->95<!--/claim--> of 100 functions, new constants in known structures, no noise. **Missed** by v0. The closed list without a network has <!--claim released.v2.unseen.closed_list.explicit_1d.recovered-->98<!--/claim--> to <!--claim released.v0.unseen.closed_list.explicit_1d.recovered-->100<!--/claim-->. The 1,000 curves and sketches were not scored |
| At least 85 % exact recovery for trajectories and 80 % for fields at 1 % noise | **not met** by any model measured: the CPU network is exact, constants included, for <!--claim cpu_model.unseen_constants.model.exact-->0/600<!--/claim--> records. For physics-45m it is <!--claim released.physics-45m.unseen.model.exact-->22/588<!--/claim--> over all types, and its field equations cannot be scored. With constants refitted, the CPU network recovers all <!--claim cpu_ref.small.constants.selected.noise_1pct-->120<!--/claim--> physics records at 1 % noise, and so does the closed list without a network. The model trained on corrected data is exact for <!--claim v3.known.model_selected.noise_0_01.exact-->0 of 600<!--/claim--> physics records at 1 % noise. After refitting it recovers <!--claim v3.gate.g1.count-->194 of 212<!--/claim--> trajectories and <!--claim v3.gate.g2.count-->386 of 388<!--/claim--> fields, which meets its registered gates G1 and G2 but not this goal, which asks for exact laws |
| 46-million-parameter model on the corrected corpus | done on 27 December 2026 with seven registered gates: G1, G2, G3, G5 and G6 met, **G4 (new structures) and G7 (better than regression over the training terms on new structures) missed** ([RESULTS.md](RESULTS.md#registered-run-on-identifiable-data)) |
| Coupled oscillators, a spectral space-time encoder, dimension checks and ranking by simulation in the physics model | not done |
| Proof rates of 90 % (own statements) and 45 % (named after miniF2F) for the prover | not met and withdrawn as goals; replaced by the gates in [RESULTS.md](RESULTS.md#inductive-prover) |
| Prover gates G4 (benefit of the goal), G5 (better than a linear model) and G6 (better at equal time) | **missed** in the registered experiment ([RESULTS.md](RESULTS.md#inductive-prover)) |
| 2 million recorded proof steps (35 GB) | not done |
| INT8 logits within 10⁻³ of PyTorch | **missed**: <!--claim runtime.parity.int8-->0.35<!--/claim--> on a small model, up to <!--claim released.v2.parity.int8-->2.4<!--/claim--> on the released ones, <!--claim v3.parity.int8.max_abs_dlogit-->2.7<!--/claim--> on the registered run |
| Memory-mapped `.safetensors`, 16-bit inference, loading in 250 ms, beam search in 40 ms | not done or not measured |
| Evaluation on SRBench, the full AI Feynman set, PDEBench and miniF2F; frozen public test sets `cartesian_pub_v1` | not done |
| Comparison with external symbolic-regression programs | partly done: PySINDy and Operon on the records of the registered run, exploratory ([RESULTS.md](RESULTS.md#comparison-with-pysindy-and-operon)). PySR could not be installed; no registered comparison on new records |
| Published tables reproduced within 0.5 % by one command | partly met; not for the results of the released models, the registered run on corrected data, the four reference trainings and the registered prover experiment ([REPRODUCIBILITY.md](REPRODUCIBILITY.md#9-what-cannot-be-reproduced-here)) |
| Sketch to simulation in 1.5 s | not built |
| Bundles for macOS and Windows, model manager, no Python dependency | not done |

## Withdrawn statements

Releases up to v0.7.0 contained the following statements. They must not be cited. Where a corrected value exists, it is in [RESULTS.md](RESULTS.md). [CHANGELOG.md](../CHANGELOG.md) has a numbered version of this list.

| Withdrawn statement | Reason |
|---|---|
| A prover reaches 41.67 % (first attempt) and 91.67 % (eight attempts) on "MiniF2F-Cartesian" | The program replays hand-written candidate proofs for 24 of the project's own statements. No model is involved, and the set has no connection to miniF2F. No weights and no results of the 65-million-parameter prover configuration exist. |
| The models solve 24 of 24 symbolic regression problems and 30 of 30 Feynman formulas | The true formula was given, with constants moved by 25 %. Only the least-squares fit was tested. |
| The physics model discovers physical laws, with 86.93 % "beam overlap" on held-out records | The records were mostly training records, no law was predicted exactly, and a constant answer scores almost as high on the physical systems. |
| The published scores of v0, v1 and v2 are held-out scores | Their records were drawn from training shards. New scores on held-out records are in [RESULTS.md](RESULTS.md#released-models). |
| v2 is better than v1 | Only its validation loss is lower, on another corpus. The held-out scores come from different records too and do not rank the models. |
| Heat and wave coefficients were learned | Training records with different coefficients had identical inputs (every wave record; heat with a diffusion constant of 0.25 or more). |
| Refitting reduces the error of the models by factors between about 1,900 and 12,700 | The second error of each ratio is rounding of the fit. |
| 100 % valid expressions as a merit of the models | Validity follows from the grammar mask; an untrained network has it too. |
| C++ and PyTorch logits differ by 0.0 | C++ had been compared with C++. The runtime of that time ignored the image encoder, which changed logits by more than 13. |
| Decoding is 43.6 or 40.1 times faster, or 2.4 times faster in INT8 | The times came from different sessions and different kernels, and from a runtime without the image encoder. |
| INT8 mode needs 3.92 times less memory | This was computed from tensor shapes. The program kept both sets of weights and used more memory, not less. |
| The regular and chaotic Hénon–Heiles orbits differ by a factor of about 3,000 in their Lyapunov exponent | The exponent of the regular orbit tends to zero, so the ratio only reflects the length of the run. |
| Precession is accurate to 1.92 % | That is the gap of the 1PN formula. The integrator agrees with the exact integral to better than 10⁻¹¹. |
| 10,000 rotations keep the norm to 8.88 × 10⁻¹⁶ | The number belongs to one rotation per vertex. |
| Yoshida-4 has a 40 times smaller energy error than RK4 | True at the largest step tested. At the smallest step RK4 is the more accurate of the two over the tested time. |
| 0 of 1,000 curves are missed by the plotter | No verified zeros had been used. The present test locates them exactly. |
| Affine arithmetic saves 35 % of the evaluations | This held for four hand-picked curves with another plotter. Over 1,000 curves the present one makes more evaluations than intervals alone. |
| Interval bounds are certified | Several operations did not round outward. This is repaired; the present statement and its conditions are given [above](#plotting-ordinate). |
| The simplifier uses equality saturation with all 28 proved rules | The former search was breadth-first over whole expressions and lacked six of the rules. The present one is an e-graph with all 28. |
| The interval shader is verified | The test ran a copy of it written in Rust. The present test interprets the emitted source; it has not run on a GPU. |
| The tape compiler assigns and reuses registers | A tape has one register per instruction. |
| The flow solver is spectral and is verified by the Taylor–Green vortex over a range of Reynolds numbers | It uses finite differences; only the Poisson equation is solved by Fourier transform. The advection term of that vortex is zero. |
| Results of a sweep outside the training distribution of PDEBench | The sweep used the project's own solvers on simple eigenmodes and no PDEBench data. |
| The Schrödinger solver conserves the norm to 4.45 × 10⁻¹², "to machine precision" | An avoidable rounding error; the present solver is better by two orders of magnitude over 50 times as many steps. |
| Rotating and slicing polytopes is exact, and every slice is closed | Slices that contain a cell were wrong. This is repaired and tested, in floating-point arithmetic. |
| The published relativity results are computed from symbolic tapes | They use hard-coded equations. |
| The proof factory finds proof trees | It writes linear rewrite chains that are valid by construction. |
| Lean proofs are "constructive" and "without axioms" | Most use `Classical.choice`. They rest on the three standard axioms of Lean. |
| The exporter writes about 19,600 verified records per second, or 10 million in less than nine minutes | It repeated targets and wrote no curve points. The larger figure was an extrapolation. |
| The Studio runs on native Rust, C++ and Lean services | The page is JavaScript. Only the certificate service called a native program; expressions and sketches were handled in Python. |
| The bundle is self-contained | It needs Python 3.10 or later. |
| One command reproduces the paper | The former script ran the programs but did not compare their values with the published ones. |

Five entries of the former bibliography named real papers with wrong authors and titles. They were replaced; see [`paper/references.bib`](../paper/references.bib).
