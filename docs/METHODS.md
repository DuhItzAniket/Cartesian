# Methods

Scientific reference for the components of Project Cartesian. Each section gives definitions, the algorithm, the exact statement that is guaranteed and its assumptions, the parameters, and the files. It is meant as the source from which a paper can be written. All results are collected in [RESULTS.md](RESULTS.md), the known limits in [LIMITATIONS.md](LIMITATIONS.md).

**Conventions**

- Numbers taken from the result files are linked to the claims ledger by invisible markers; see [REPRODUCIBILITY.md](REPRODUCIBILITY.md#6-the-claims-ledger). Other numbers name the test that prints them.
- "Proved" is used in two senses, always named: *proved in Lean* means a theorem accepted by the Lean kernel, about exact arithmetic; *proved by interval arithmetic* means a computed enclosure, under the assumptions of [section 3](#3-interval-and-affine-arithmetic).
- Double precision (`binary64`) is meant by "floating point" unless stated otherwise. An *ulp* is a unit in the last place.
- Geometric units G = c = 1 and signature (-, +, +, +) are used for spacetimes, ħ = m = 1 for quantum mechanics. M is the mass of the black hole.
- A *gate* is a numerical criterion that the roadmap or a registered protocol sets in advance.

**Contents**

1. [Expressions and differentiation](#1-expressions-and-differentiation)
2. [Rewriting with certificates](#2-rewriting-with-certificates)
3. [Interval and affine arithmetic](#3-interval-and-affine-arithmetic)
4. [Implicit curves: tile classification and zero verification](#4-implicit-curves-tile-classification-and-zero-verification)
5. [Tapes, pruning and shader source](#5-tapes-pruning-and-shader-source)
6. [Complex functions](#6-complex-functions)
7. [Fitting curves to dragged points](#7-fitting-curves-to-dragged-points)
8. [Integrators for Hamiltonian systems](#8-integrators-for-hamiltonian-systems)
9. [Solvers for partial differential equations](#9-solvers-for-partial-differential-equations)
10. [Surface meshes](#10-surface-meshes)
11. [Rotations, boosts and polytopes in four dimensions](#11-rotations-boosts-and-polytopes-in-four-dimensions)
12. [Geodesics](#12-geodesics)
13. [Lyapunov exponents](#13-lyapunov-exponents)
14. [Neural symbolic regression](#14-neural-symbolic-regression)
15. [Native runtime](#15-native-runtime)
16. [Statistics](#16-statistics)
17. [Inductive prover (Phase 7)](#17-inductive-prover-phase-7)
18. [Lean library](#18-lean-library)
19. [Withdrawn statements](#19-withdrawn-statements)
20. [References](#20-references)

---

## 1. Expressions and differentiation

Files: `engines/abscissa/src/{ast,parser,diff,diff_geom}.rs`, `engines/abscissa/src/notation/`.

An expression is a tree of finite doubles, variables, the unary operations `neg, sin, cos, exp, ln, sqrt, abs, sq` and the binary operations `+ - * / ^ min max`. A power with a literal exponent n ≥ 0 is a *natural power*; every other power is written `rpow` below.

**Text.** Printing an expression with finite constants and valid variable names in infix form and parsing it gives the identical tree. LaTeX output has the same property, except that `a ^ 2` and `sq(a)` are typeset alike and both read back as `sq(a)`. Tests: `cargo test -p abscissa infix_round_trip`, `cargo test -p abscissa ast`.

**Symbolic derivative.** `differentiate` applies the usual rules and simplifies. The derivative of `min(a, b)` and `max(a, b)` selects a branch with the factor (a - b)/|a - b|, unless a and b, or their derivatives, are the same expression. It is therefore undefined (NaN) wherever a = b, also where the function is differentiable, for example max(x², 0) at 0. The same holds for `abs` where its argument is 0. The whole derivative is simplified again at each level, so the cost for a product of n factors grows about as n³.

**Forward-mode derivative.** Tapes are differentiated with dual numbers by the rules in [ARCHITECTURE.md, section 4](ARCHITECTURE.md#4-meaning-of-a-tape). The two derivatives agree up to rounding where both are defined; this is tested, and it is proved in Lean for a model of both algorithms ([section 18](#18-lean-library)). At ties of `min` and `max` the forward mode returns the derivative of the selected operand, where the symbolic one is undefined.

**Integration.** `integrate_verified` finds antiderivatives by linearity, expansion of products, and a short table (powers and reciprocals of affine expressions; `sin`, `cos` and `exp` of affine arguments). Each result is differentiated and compared with the integrand at fixed probe points of both signs. This is a numerical test, not a proof.

**Mechanics and geometry.** Equations of motion are derived from a Lagrangian by the Euler-Lagrange equations. First and second fundamental forms of parametric surfaces are derived symbolically and evaluated through tapes. On three surfaces with closed forms the largest curvature error is below 1e-15 (ledger entries `diffgeom.*`).

### 1.1 Reading formulas as people write them

`parse_expr`, `parse_implicit` and `parse_latex` read a small language in which every product has a sign and every function a bracket. Data sets, certificates and benchmarks use it, and it does not change. `abscissa::notation::read` accepts formulas as people write them, in plain text or in LaTeX, and returns the same expression tree. `cartesian-cli eval --formula TEXT` and `--latex TEXT` use it.

| Subject | Rule | Example | Read as |
|---|---|---|---|
| Product without a sign | Same rank as `*` and `/`, from left to right | `1/2x` | `(1/2)*x`, with a warning |
| Mixed number | Refused, because it can be a sum or a product | `2½`, `2\frac{1}{2}` | refused |
| Line break | In plain text it does not multiply | `x+1`, new line, `x+2` | refused |
| Letters | Every letter is a name. In a run of letters the longest known word is taken from left to right: functions, Greek letters, `pi` | `xy`, `xsinx`, `alphax` | `x*y`, `x*sin(x)`, `alpha*x` |
| Index | One per name; an index that starts with a digit ends with the last digit, one that starts with a letter takes all letters | `v_max t`, `x_1y`, `k_BT` | `v_max*t`, `x_1*y`, the name `k_BT` with a warning |
| Digits after a letter | Part of the name, with a warning | `x2` | the name `x2` |
| Definition | Any name with one name in brackets in front of `=`. The right side may not contain another of x, y, z | `P(x) = x^2`, `x(t) = cos t` | the functions P and x |
| Name and bracket elsewhere | A product, with a warning if it looks like a call | `u(x)`, `f(x+1)` | `u*x`, `f*(x+1)` |
| Function with a bracket | The bracket is the argument | `sin(x)y`, `sin(x)^2` | `sin(x)*y`, `sin(x)^2` |
| Function with bars, or with braces in LaTeX | They are the argument with the exponent that follows. LaTeX does not print the braces | `ln\|x\|^2`, `\sin{x}^2` | `ln(abs(x)^2)`, `sin(x^2)` |
| Function without a bracket | The product up to `+ - /`, a relation, a closing bracket or the next function. A second name after a space, a bracket or an exponential in it gives a warning | `sin 2x cos x`, `sin x y` | `sin(2*x)*cos(x)`, `sin(x*y)` |
| The same with `*` | The argument goes on while it has only numbers and parameters, but not after a numeral in `ln` or `log`, nor after alpha, beta, gamma, theta, phi or psi, which usually stand for angles. Always with a warning, except in front of a function | `sin 2*x`, `sin x*y`, `ln 2*x`, `cos θ*x` | `sin(2*x)`, `sin(x)*y`, `ln(2)*x`, `cos(theta)*x` |
| Power of a function | Before or after the bracket; the exponent -1 is refused | `sin^2 x` | `sin(x)^2` |
| Exponent without a bracket | One factor with its sign; a warning if the rest could belong to it | `e^-kt`, `x^1/2` | `e^(-k)*t`, `(x^1)/2` |
| Root without a bracket | One factor | `√2x` | `sqrt(2)*x`, with a warning |
| Plain bars | A bar with no factor in front opens, one with no factor or with a sign behind it closes. A bar between two factors closes if the rest then pairs up. A warning if two ways are possible | `\|2\|x\|-3\|`, `\|x\|y\|z\|` | `abs(2*abs(x) - 3)`, `abs(x)*y*abs(z)` |
| `log` | Natural logarithm without a base, as in `parse_expr`, with a warning; `lg` and `log10` have the base 10 | `log_2 x` | `ln(x)/ln(2)` |
| Constants | `pi`, `e` | `e^x` | `exp(x)` |
| Scientific notation | A number; a warning where Euler's number is possible | `2e-3x` | `0.002*x` |
| Other names of functions | `cotg`, `ctg`, `cosech`, and `tg`, `sh`, `ch`, `th`, `ld` with a warning. Unknown words such as `sgn`, `sinc`, `floor`, `Re` are refused if an argument follows | `tg x`, `sine(x)` | `tan(x)`, refused |
| LaTeX | An exponent, index or argument without braces is one character, and Greek letters need the backslash | `\frac12x`, `x^10`, `x_10` | `(1/2)*x`, refused, refused |
| Copied text | Italic letters of formula fonts, `½`, `ⁿ`, `ℏ` and long dashes are read, characters without width are skipped. Bold and other styles are refused | `𝑦=𝑥²` | `y = x^2` |

A longer name such as `dq` must be declared (`read_with_names`) or written `\mathrm{dq}` in LaTeX. A declared name can end in primes, which the unknowns of differential equations need: with `x'` declared, `x'`, `x′` and `\dot{x}` are this name. Without such a declaration primes stay an error. The complete rules are in the documentation of the module.

**Result.** Besides the tree, the reader returns the kind of statement (expression, function `y = f(x)`, equation, or inequality), the coordinates among x, y, z, t, all other names as parameters, warnings with their position, and the formula as text and LaTeX. An equation F = G and an inequality F < G give the tree of F - G, a function gives f. The argument of a function counts as a variable, also if it is not a coordinate, as in `V(r) = k/r`. The curve to plot (`Reading::implicit`) is x = f(y) for the argument y and y = f(x) for every other argument, which is replaced by x. The renderings are made from the tree, so they show what was understood and not what was typed. `notation::typeset` gives the same as a tree of printed parts for the application. Reading them again gives the same tree, except that `sq(a)` and `a^2` are written alike, and if names that cannot be typed undeclared, such as `dq` from `\mathrm{dq}`, are declared. An error has a position in characters, a sentence that says what is wrong, and one that says what to write.

**Rewritten functions.** The tree has no operation for the following functions. They are replaced, and as formulas over the real numbers both are defined at the same points. In double precision the replacement can fail earlier: `coth x` and `csch x` give infinity for |x| below about 5e-17, `sinh x` and `cosh x` overflow from |x| = 709.8 instead of 710.5, and `sinh x/cosh x` is undefined from there on, while `tanh x` is not.

| Function | Tree | Domain |
|---|---|---|
| `tan u`, `cot u` | sin(u)/cos(u), cos(u)/sin(u) | cos(u) ≠ 0, sin(u) ≠ 0 |
| `sec u`, `csc u` | 1/cos(u), 1/sin(u) | cos(u) ≠ 0, sin(u) ≠ 0 |
| `sinh u`, `cosh u` | (e^u - e^(-u))/2, (e^u + e^(-u))/2 | all u |
| `tanh u`, `coth u` | 1 - 2/(e^(2u) + 1), 1 + 2/(e^(2u) - 1) | all u, u ≠ 0 |
| `sech u`, `csch u` | 2/(e^u + e^(-u)), 2/(e^u - e^(-u)) | all u, u ≠ 0 |
| `log_b u` | ln(u)/ln(b) | u > 0, b > 0, b ≠ 1 |
| Fourth root | sqrt(sqrt(u)) | u ≥ 0 |
| n-th root, n even, n ≥ 6 | u^(1/n) | u ≥ 0 |
| n-th root, n odd | max(u, 0)^(1/n) - max(-u, 0)^(1/n) | all u |

**Printing.** Text, LaTeX and printed parts name a function as it was typed: `tan(x)/4` stays `tan(x)/4`, and `sin(x)/cos(x)` stays a quotient. The reader makes a second tree from the same input for this, in which such a function is a mark (`names.rs`), and uses it only if it gives the expression again when the marks are replaced. Nothing that computes sees it. Simplified and derived forms of a formula use the names that were typed in it. `sinh` and its relatives and odd roots are recognised by their shape.

Since these are ordinary trees, the enclosures of [section 3](#3-interval-and-affine-arithmetic) hold for them. A box that contains a pole gets the whole line. `tanh` and `coth` contain u once, so their interval has no excess from repetition. Hyperbolic functions and odd roots are recognised by the shape of the tree and written by name; the others are shown rewritten. A typed power x^(1/3) stays a power, which is undefined for x < 0, and gives a warning.

**Differences to `parse_expr`.** Everything that `parse_expr` accepts gives the same tree if its names of several letters are declared, except for:

- `e`, which is Euler's number, and a power with the base `e` or its nearest double, which is `exp`, unless `e` is declared;
- names that are words of the reader (`sin` without argument, `tan`, `arctan`), unless declared;
- input beyond the limits of 2,000 characters, 100 levels and 10,000 nodes of the tree.

Without a declaration, `dq` is `d*q`, `x_1y` is `x_1*y`, and names such as `_` or `a_1_2` are refused.

**Refused**, with a message: inverse trigonometric and hyperbolic functions, chains such as 0 < x < 1, `≠`, `±`, factorials, derivatives, integrals and sums.

**Tests.** `engines/abscissa/tests/notation.rs`: 230 formulas with their trees, 25 statements, further tables of ambiguous and copied input with trees, warnings and errors, round trips, the pairing of bars against a search over all pairings of short formulas, agreement with `parse_expr`, `parse_implicit` and `parse_latex` on random input, random strings and random Unicode, and agreement of the rewritten functions with the standard library at random points. `engines/ordinate/tests/notation_enclosure.rs`: interval, affine and joint enclosures against multiple-precision values on boxes at, beside and across poles. These are tests on finitely many cases, not proofs.

---

## 2. Rewriting with certificates

Files: `engines/abscissa/src/egraph.rs`, `engines/axioma/Axioma/{Expr,RewriteRules,CertChecker,CertFormat}.lean`, `engines/axioma/Main.lean`.

The pattern is translation validation (Pnueli, Siegel and Singerman 1998): an untrusted program searches, a small trusted program checks its output. Checking e-graph results in Lean is prior work (Rossel et al. 2026), as are proofs from congruence closure (Nieuwenhuis and Oliveras 2005; Flatt et al. 2022) and the combination of e-graphs with interval analysis (Coward et al. 2023).

### 2.1 Rules

The <!--claim chains.rules-->28<!--/claim--> rules are identities of commutative rings plus folding of constants. Names are those of the Lean library; `axioma-check --rules` prints them.

| Group | Rules |
|---|---|
| Neutral and absorbing elements | `add_zero_r`, `add_zero_l`, `sub_zero_r`, `mul_one_r`, `mul_one_l`, `mul_zero_r`, `mul_zero_l` |
| Cancellation | `sub_self`, `add_neg_self` |
| Order and grouping | `add_comm`, `mul_comm`, `add_assoc`, `mul_assoc` |
| Distribution | `distrib_l`, `distrib_r`, `diff_squares` |
| Signs | `neg_neg`, `sub_def`, `neg_add_dist`, `neg_sub_flip`, `sq_neg`, `mul_neg_l`, `mul_neg_r` |
| Powers and repeated terms | `pow_one`, `pow_two_sq`, `sq_def`, `add_same` |
| Constants | `const_fold` |

Every rule may be used in both directions and at any position, except inside the exponent of a natural power. `const_fold` is applied only if the floating-point result is exact. No rule simplifies `sin`, `cos`, `exp`, `ln`, `sqrt`, `abs`, `div`, `min`, `max` or `rpow`. These *heads* are uninterpreted: rules act on their arguments and around them. Rules for trigonometric, exponential and logarithmic functions, which the roadmap asked for, do not exist.

### 2.2 Search

An e-graph holds a set of terms, partitioned into classes of terms known to be equal and closed under congruence (Willsey et al. 2021).

1. Run 16 rule directions that shrink terms or fold constants until nothing changes.
2. Apply a batch of matches of the 23 other directions, taken from the rules in turn.
3. Restore congruence closure. Repeat from 1 until nothing changes or a limit is reached.
4. Extract the cheapest term. If a limit stopped the round and the cost fell, start another round from the new term.

Two additive costs are available:

- `AstSize`: number of nodes, ties broken by variable occurrences.
- `IntervalTight`: 50 · (variable occurrences) + 5 · (nodes). Interval arithmetic treats two occurrences of one variable as independent, so fewer occurrences usually narrow the enclosure.

| Limit (default) | Value |
|---|---|
| e-nodes | 1,024, or twice the number in the input |
| iterations per round | 64 |
| rounds | 4 |
| steps of the certificate | 2,000 |
| size of an added term | twice the input plus 32 nodes |

**No optimality.** The result is the cheapest term among those in the e-graph when the search stops. This is so even if the search reports `Saturated`, because large terms are not added, a class known to equal a constant is matched only through that constant, and one direction is applied selectively. Fewer occurrences do not always give narrower intervals.

### 2.3 Explanation

Each merge of two classes is recorded with its reason: a rule instance, or congruence of the arguments. The recorded edges between the input and the extracted term are unfolded into single rule applications at explicit positions. Detours are cut out afterwards. A result whose proof exceeds the step limit is discarded and `proof_limit_reached` is set.

### 2.4 Statement

Let K be a field of characteristic zero. A *valuation* assigns an element of K to every variable and an arbitrary function K → K or K × K → K to every head. Let ⟦e⟧ᵥ be the value of e in K under v.

> **Theorem** (`verifyChain_sound`, proved in Lean). If the checker accepts the steps from e₁ to e₂, then ⟦e₁⟧ᵥ = ⟦e₂⟧ᵥ for every field K of characteristic zero and every valuation v.

> **Theorem** (`verifyChain_sound_partial`, proved in Lean). If heads and variables may be undefined and an expression is undefined as soon as a part is, then an accepted chain implies equality wherever both ends are defined.

The real numbers with the true `sin`, `exp`, division and so on are one instance. `checkCertificate_sound` states the same for certificate text, including the parser.

What the theorems do not say:

- They do not say that two floating-point evaluations agree. Regrouping changes rounding.
- They do not say that the expressions are defined at the same points. 1/x - 1/x may be rewritten to 0. `erases_partial_terms` reports such certificates.
- They do not cover the later compilation to a tape or its evaluation.

The compiled program also relies on the Lean compiler and its input code; see [ARCHITECTURE.md, section 11](ARCHITECTURE.md#11-what-has-to-be-trusted).

Checking one step costs time linear in the size of the two expressions, since whole expressions are compared.

### 2.5 Measurements

| Measurement | Result | Source |
|---|---|---|
| Certificates of 12 hand-picked expressions accepted by Lean | <!--claim egraph.lean_accepted-->12/12<!--/claim--> | `cartesian_bench` |
| Variable occurrences in these 12, before and after | <!--claim egraph.occurrences.before-->57<!--/claim-->, <!--claim egraph.occurrences.after-->30<!--/claim--> | `cartesian_bench` |
| Certificates with at least one step from 300 generated expressions accepted | <!--claim egraph.random.lean_accepted-->180/180<!--/claim--> | `cartesian_bench` |
| Random valid certificates accepted (seed 2026) | <!--claim fuzz.valid_accepted-->10000/10000<!--/claim--> | `cartesian-cli fuzz-certificates` |
| Altered certificates accepted | <!--claim fuzz.mutants_accepted-->0/10000<!--/claim--> | same |
| ... of the altered ones, number that claim a false equation | <!--claim fuzz.false_equations-->1750<!--/claim--> | same |

Interval evaluations of the plotter on the eight curves among the 12 expressions fall from <!--claim egraph.quadtree_evals.before-->11216<!--/claim--> to <!--claim egraph.quadtree_evals.after-->8268<!--/claim-->. The reduction is zero for four of the eight. `cartesian-cli compare-search` compares the e-graph with a breadth-first search over whole expressions. On its 912 expressions the e-graph result was never worse, for either cost and for budgets of 64, 256 and 1,024. This is an observation on these expressions.

A second producer of certificates, `research-ai/cartesian_ai/lean_proof_factory.py`, writes random chains of rule applications. They are valid by construction and not found by search.

---

## 3. Interval and affine arithmetic

Files: `engines/abscissa/src/{tape,affine}.rs`; reference arithmetic `engines/ordinate/src/exact.rs`; Lean model `engines/axioma/Axioma/{Interval,Rounding,IntervalEval}.lean`.

### 3.1 Assumptions

**A1.** `+ - * /` and `sqrt` on doubles are correctly rounded to nearest (IEEE 754).

**A2.** The library functions `sin`, `cos`, `exp`, `ln` have errors of at most 2 ulp; `atan2` as well, where complex functions are used. The affine forms of `sin` and `cos` ([section 3.3](#33-affine-forms)) also need the bound for `asin` and `acos`. There an absolute error of at most 2⁻⁴⁹ is sufficient, which follows from 2 ulp because the results are below 4.

A2 is not proved. It was compared with multiple-precision arithmetic on a finite sample; the largest error found for the seven functions was 0.510 ulp (`cargo test --release -p ordinate --test enclosure -- --nocapture`).

### 3.2 Intervals

An interval [a, b] with possibly infinite ends stands for a set of real numbers. For each operation ∘ the computed result contains x ∘ y for all x and y in the operands for which x ∘ y is defined. Lower ends are rounded down and upper ends up:

- For `+`, the exact rounding error is obtained by Knuth's two-sum, and the end is moved by one floating-point step only if needed.
- For `*`, `/` and `sqrt`, ends are moved outward by one step. Products use the four corner products.
- For `exp`, `ln`, `sin` and `cos`, ends are moved by 4 steps, which covers 2 ulp also below a power of two.
- For `sin` and `cos`, the interior extrema ±1 are included if the interval may contain one. Arguments beyond 2^30 in magnitude give [-1, 1].
- For integer powers, repeated multiplication with outward rounding on absolute values.
- If a divisor may be zero, or a base that may be negative meets a non-constant exponent whose range contains an integer, the result is the whole line.

A constant with a short exact decimal expansion is taken literally. The parser refuses a literal that rounds to such a constant without being equal to it, for example `1.00000000000000000001`, since the two could not be told apart afterwards. Any other constant is widened by one ulp on each side, which covers the decimal number that the user wrote and, for π, the real number.

> **Enclosure property** (under A1 and A2). Let f be the real function denoted by a tape and X a box. For every x in X at which f is defined, f(x) lies in the interval computed for X. Points where a part of f is undefined carry no information.

The property is implemented and tested, not proved for the code. Tests compare with multiple-precision arithmetic that does not use the mathematical library. The Lean library proves the corresponding statement for a model with any outward rounding, and shows that rounding to nearest followed by one step outward is such a rounding, if the operations are correctly rounded and do not overflow (`NearestRounding.toOutward`, `AExpr.ieval_sound`).

### 3.3 Affine forms

An affine form (de Figueiredo and Stolfi 2004) represents a quantity as

$$\hat x = x_0 + \sum_i x_i\,\varepsilon_i + e\,\varepsilon_e, \qquad \varepsilon_i,\varepsilon_e \in [-1, 1],$$

where the symbols ε₁ and ε₂ are shared by all quantities that depend on the same input. Linear operations are exact up to rounding, so x - x is 0. All rounding errors and all nonlinear remainders are added, rounded up, to the single error radius e.

- **Product.** The diagonal terms xᵢyᵢεᵢ² are replaced by xᵢyᵢ/2 with an error of |xᵢyᵢ|/2. The rest is bounded by the product of the radii minus half the sum of |xᵢyᵢ|.
- **Square.** u² = 2cu - c² + (u - c)² with the centre c; the last term is enclosed by an interval.
- **Convex or concave functions** (`exp`, `ln`, `sqrt`, reciprocal). f(u) - αu is bounded by its values at the ends and by a tangent. The bounds hold for every slope α, so α need only be close to optimal.
- **`abs`.** The same with |α| ≤ 1 and the lower bound 0.
- **`sin`, `cos`.** The same with the secant slope and the enclosed stationary points, which are located with `asin` and `acos`.
- **`min`, `max`** through |x - y|.

### 3.4 Joint evaluation

`eval_hybrid` carries an interval and an affine form for every register. After each instruction the interval is intersected with the range of the affine form, and nonlinear approximations are built on the intersection. The result is at least as narrow as either method alone on the same operand ranges.

On six expressions chosen because they repeat variables, the sum of the widths is <!--claim affine.box.interval_width-->43.59<!--/claim--> with intervals, <!--claim affine.box.affine_width-->19.13<!--/claim--> with affine forms and <!--claim affine.box.combined_width-->18.82<!--/claim--> combined. Affine forms alone are wider for one of the six.

---

## 4. Implicit curves: tile classification and zero verification

Files: `engines/ordinate/src/{lib,implicit_suite,exact}.rs`.

The method is that of Suffern and Fackerell (1991), Duff (1992) and Tupper (2001): subdivide, and discard what an interval excludes.

### 4.1 Algorithm

Input: a tape for F(x, y), a rectangle, a maximal depth D.

1. Evaluate F on the tile with intervals. If the result contains 0 and affine refinement is requested, evaluate jointly ([section 3.4](#34-joint-evaluation)).
2. If F is defined at no point of the tile, label it `ProvedUndefined` and stop. If the enclosure is strictly positive or strictly negative, label the tile `ProvedPositive` or `ProvedNegative` and stop.
3. Otherwise, if the depth is D, label it `ActiveBoundary`. If it is smaller than D, specialise the tape ([section 5](#5-tapes-pruning-and-shader-source)) and treat the four quarters.

The cost is one enclosure per visited tile, at most (4^(D+1) - 1)/3 tiles, each linear in the length of the specialised tape. With affine refinement each undecided tile costs a second, more expensive evaluation.

### 4.2 Statement

> **Proved by interval arithmetic** (under A1, A2). The tiles cover the rectangle. At every point of a tile labelled positive or negative at which F is defined, F has that sign. F is defined at no point of a tile labelled undefined. Hence every zero of F in the rectangle lies in a tile labelled `ActiveBoundary`.

- An `ActiveBoundary` tile is *undecided*. It may contain no zero.
- *Undefined* is decided from the enclosures of the operands: the logarithm of a range without a positive number, the root of a range without a non-negative one, a division by exactly zero, or a power without a real value for the whole range. Every operation is undefined where one of its operands is. Without this label, half of the picture of y = ln x would stay undecided.
- For an undecided tile the plotter also says whether F is certainly defined on all of it. If not, a pole or the border of the domain may lie in the tile. The poles of y = 1/x therefore stay undecided, but can be told apart.
- The statement refers to the compiled expression, not to the text before simplification: the certified simplifier folds constants only if the result is exact, but `differentiate` folds them with rounding.
- The criterion does not depend on a change of sign, so curves such as (x² + y² - 9)² = 0 are kept.
- Topology is not determined. Methods that do so exist (Plantinga and Vegter 2004).

### 4.3 Zero verification

To test the plotter against known zeros, the suite searches lines parallel to the axes for two nearby doubles at which F has opposite signs in multiple-precision arithmetic. F is continuous between them, so a zero lies between them. For squared curves the squared function is used. The tile that contains such a bracket must be undecided; if no single tile contains it, one of the tiles that it touches must be. Zeros without a detected sign change are not found by this search, so this is a test on finitely many points and not a proof.

| 1,000 generated curves in five families, depth 6, 40 lines per curve (`bench_implicit1k`) | Intervals | With affine refinement |
|---|---|---|
| Tiles visited | <!--claim affine.curves.interval_tiles-->620924<!--/claim--> | <!--claim affine.curves.tiles-->527276<!--/claim--> |
| Additional joint evaluations | 0 | <!--claim affine.curves.extra-->301226<!--/claim--> |
| Undecided tiles at depth 6 | <!--claim affine.curves.interval_cells-->166403<!--/claim--> | <!--claim affine.curves.cells-->135330<!--/claim--> |
| Verified zeros in a tile labelled free of zeros | <!--claim curves.zeros_missed.interval-->0/41320<!--/claim--> | <!--claim curves.zeros_missed.affine-->0/41320<!--/claim--> |

Affine refinement leaves fewer undecided tiles but performs more enclosure evaluations in total. The benefit depends on the family:

| Family | Reduction of undecided tiles |
|---|---|
| squares | <!--claim affine.family.squares.cell_reduction-->0.0<!--/claim--> % |
| cusps | <!--claim affine.family.cusps.cell_reduction-->15.1<!--/claim--> % |
| correlated polynomials | <!--claim affine.family.correlated.cell_reduction-->43.3<!--/claim--> % |
| trigonometric | <!--claim affine.family.trigonometric.cell_reduction-->20.4<!--/claim--> % |
| min and max | <!--claim affine.family.min_max.cell_reduction-->0.1<!--/claim--> % |

---

## 5. Tapes, pruning and shader source

Files: `engines/abscissa/src/{tape,ffi_abi}.rs`, `engines/applicate/include/cartesian/tape_vm.hpp`.

**Compilation.** The tree is traversed once. Subterms with equal operation and equal operand registers share a register. Time and length are linear in the number of tree nodes and distinct subterms. The semantics are in [ARCHITECTURE.md, section 4](ARCHITECTURE.md#4-meaning-of-a-tape).

**Pruning.** This is the method of Keeter (2020, and the Fidget library). During an interval evaluation, each `min` or `max` whose operand ranges do not overlap records the operand that decides it. `specialize_for_trace` replaces the instruction by that operand and removes instructions that are no longer used. A choice is recorded only if the dropped operand is certainly defined on the whole tile, so an undefined point stays undefined.

> On the tile, the specialised tape denotes the same real function with the same domain as the original (under A1 and A2). With a trace from interval evaluation, scalar evaluation returns the same double, provided the library errors are at most half of the assumed bound. With a trace from joint evaluation the doubles may differ by rounding.

| Union of n circles, depth 6 (`cartesian_bench`) | Full length | Mean length at the last tiles |
|---|---|---|
| 4 | <!--claim tape.circles4.full-->24<!--/claim--> | <!--claim tape.circles4.leaf-->10.9<!--/claim--> |
| 8 | <!--claim tape.circles8.full-->42<!--/claim--> | <!--claim tape.circles8.leaf-->12.0<!--/claim--> |
| 16 | <!--claim tape.circles16.full-->70<!--/claim--> | <!--claim tape.circles16.leaf-->13.2<!--/claim--> |
| 32 | <!--claim tape.circles32.full-->132<!--/claim--> | <!--claim tape.circles32.leaf-->15.8<!--/claim--> |

**Shader source.** `emit_wgsl` writes a function for single-precision evaluation, `emit_wgsl_interval` one for enclosures. The interval version widens each operation according to the accuracy table of the WGSL specification. The emitted source was tested by interpreting it with the errors that this table allows (`engines/ordinate/tests/wgsl.rs`), and its syntax and types by naga (`scripts/validate_wgsl.sh`). It was not run on a GPU, and there is no GPU renderer.

---

## 6. Complex functions

Files: `engines/abscissa/src/complex.rs`, `engines/ordinate/src/complex_plot.rs`.

`complex_domain_plot` evaluates f(z) on a pixel grid in floating point and maps phase and modulus to colour. `locate_singularities` finds zeros, poles and branch cuts by subdivision:

1. f is evaluated on a rectangle as a quotient N/D with rectangular complex enclosures.
2. If N and D are holomorphic near the rectangle, their zeros are counted by the argument principle. The boundary is divided until the enclosure of the function on each piece excludes 0; such an enclosure is convex, so the change of argument along the piece is determined by its ends.
3. Otherwise the rectangle is divided, or reported as containing a branch cut or as unresolved.

> **Proved by interval arithmetic** (under A1, A2). The union of the candidate rectangles, the branch-cut cells and the unresolved cells contains every zero, every pole and every point where a multivalued part meets its cut, inside the viewport. A candidate states the number of zeros minus poles in its rectangle.

- The position inside a candidate rectangle is a Newton approximation.
- Essential singularities and functions with `abs`, `min` or `max` end as unresolved.
- "Branch cut" means that some logarithm, root or power inside the expression is discontinuous there; the whole expression may be continuous.
- `winding_number_zeros_minus_poles` is a separate numerical quadrature and proves nothing.

---

## 7. Fitting curves to dragged points

File: `engines/ordinate/src/direct_manipulation.rs`.

Given F(x, y; p) and points (xᵢ, yᵢ), the solver minimises

$$\sum_i F(x_i, y_i; p)^2 + \sum_j w_j (p_j - m_j)^2 \quad\text{subject to}\quad l_j \le p_j \le u_j ,$$

with optional priors (weight wⱼ, mean mⱼ), bounds, and locked parameters. The method is a projected Levenberg-Marquardt iteration:

- The Jacobian comes from forward differentiation of the tape.
- Parameters at a bound with an outward gradient are held.
- The damped linear problem is solved by Householder QR with column scaling; the step is projected onto the bounds.
- The damping λ starts at 1e-3 and follows the ratio of actual to predicted decrease (Nielsen's rule).

It finds a local minimiser. The residual F is algebraic, not the distance to the curve. The four benchmark cases of `cartesian_bench` have at most four parameters, and their points lie on a known curve, without noise. They end with squared residuals of at most <!--claim manipulation.sinusoidal.residual-->3.1e-25<!--/claim-->. Cases with 16 parameters are in `bench_direct_manipulation`. The roadmap gate of 2 ms per iteration is open, because that program is not part of the published run. Editing output to change parameters is an established idea (Chugh, Hempel, Spradlin and Albers 2016).

---

## 8. Integrators for Hamiltonian systems

Files: `engines/applicate/include/cartesian/{symplectic,symplectic_implicit,trajectory_analysis}.hpp`.

### 8.1 Separable systems

For H(q, p) = T(p) + V(q) with N degrees of freedom, a step composes drifts q ← q + c h ∇T(p) and kicks p ← p - d h ∇V(q). The gradients come from tapes in forward mode, one pass per degree of freedom.

| Method | Order | Force evaluations per step | Weights |
|---|---|---|---|
| Störmer-Verlet | 2 | 1 | 1 |
| Yoshida-4 | 4 | 3 | w₁, w₀, w₁ with w₁ = 1/(2 - 2^(1/3)), w₀ = 1 - 2w₁ |
| Yoshida-6 | 6 | 7 | solution A of Yoshida (1990) |

Each map is symplectic in exact arithmetic. For one degree of freedom this is proved in Lean for every force f(q) and any finite sequence of stages: the Jacobian along the trajectory has determinant 1 (`jacobianAlong_det_one`, `jacobianAlong_preserves_omega`). The energy error of a symplectic method of order r stays of size O(h^r) for long times under known conditions (Hairer, Lubich and Wanner 2006); this theorem is cited, not proved here.

`TrajectoryEnsemble` advances trajectories in structure-of-arrays layout with 8 lanes, on one thread.

### 8.2 Non-separable systems

Splitting does not apply if T depends on q, as for the double pendulum. Gauss-Legendre collocation with 2 stages (order 4) or 3 stages (order 6) is used. The stage equations are solved by fixed-point iteration, at most 60 per step, until the update no longer decreases at rounding level. The method is symplectic up to this solution error. If the iteration fails, the call fails and the state is unchanged.

### 8.3 Observed orders and energy

Orders against exact or refined solutions (`test_symplectic`):

| Method, problem | Observed order |
|---|---|
| Störmer-Verlet, Kepler orbit with e = 0.3 | 1.9997, 1.9999 |
| Yoshida-4, same | 3.995, 3.999 |
| Yoshida-6, same | 5.990, 5.999 |
| Gauss-Legendre-4, double pendulum | 4.000, 4.000 |
| Gauss-Legendre-6, double pendulum | 6.007, 5.995 |

Largest relative energy error over 10⁶ steps of h = 10⁻³, sampled every 64 steps; the roadmap gate is 10⁻¹⁰ (`bench_applicate_gates`):

| System | Method | max \|ΔH/H₀\| | Gate |
|---|---|---|---|
| Pendulum | Yoshida-4 | <!--claim energy_gate.pendulum-->4.1e-13<!--/claim--> | met |
| Kepler, e = 0.1 | Yoshida-4 | <!--claim energy_gate.kepler_e01-->2.3e-13<!--/claim--> | met |
| Kepler, e = 0.3 | Yoshida-4 | <!--claim energy_gate.kepler_e03-->1.2e-12<!--/claim--> | met |
| Kepler, e = 0.6 | Yoshida-4 | <!--claim energy_gate.kepler_e06-->4.2e-11<!--/claim--> | met |
| Hénon-Heiles, E = 1/12 | Yoshida-4 | <!--claim energy_gate.henon_heiles-->3.0e-13<!--/claim--> | met |
| Double pendulum | Gauss-Legendre-4 | <!--claim energy_gate.double_pendulum_gl4-->2e-09<!--/claim--> | not met |
| Double pendulum | Gauss-Legendre-6 | <!--claim energy_gate.double_pendulum_gl6-->2e-13<!--/claim--> | met |

**Comparison with Runge-Kutta.** On the pendulum with 100,000 steps, the largest energy error of the classical Runge-Kutta method is <!--claim pendulum.rk4_over_yoshida4.dt004-->40<!--/claim--> times that of Yoshida-4 at h = 0.04. At h = 0.005 it is the smaller of the two, by a factor of <!--claim pendulum.yoshida4_over_rk4.dt0005-->1.4<!--/claim-->. The error of Runge-Kutta grows with time and that of Yoshida-4 stays bounded, so the comparison depends on step and duration. The number of steps is fixed in this experiment, so the simulated time is proportional to h, and the fitted slope of <!--claim pendulum.rk4.order-->5.9<!--/claim--> for Runge-Kutta is not its order.

**Throughput.** The roadmap gate for the tape interpreter is 2.5e8 instructions per second. It is met for three tapes evaluated inside the C++ library (entries `tape_vm.gate.*`) and not for the two tapes of `cartesian_bench`, which are evaluated in Rust and through the C interface ([RESULTS.md](RESULTS.md#timings)). The rates are valid only for the machine in the provenance file.

**Poincaré sections.** A crossing is detected by a change of sign over a step and located by solving for a partial step of the same integrator, so it has the order of the method. Two crossings within one step are missed.

### 8.4 General systems

Files: `engines/applicate/include/cartesian/{simulation,ode_system,band_lu}.hpp`. Interface and use: [SIMULATION.md](SIMULATION.md).

`TapeSystem` holds y' = f(t, y, p) with one tape per equation, in any number. The inputs of every tape are t, y, p. `Simulation` advances it with one of two methods.

| Method | For | Order | Between the steps |
|---|---|---|---|
| Dormand and Prince (1980), 7 stages, embedded order 4 | general | 5 | interpolant of order 4 |
| Radau IIA with 3 stages, implicit, L-stable (Hairer and Wanner 1996) | stiff systems | 5 | collocation polynomial of degree 3 |

**Step control** follows Hairer, Nørsett and Wanner (1993) and Hairer and Wanner (1996). With e_i the estimated error of component i in one step, a step is accepted if every e_i is at most a_i + r max(|y_i|, |y_i,new|), for a relative tolerance r and absolute tolerances a_i. The cited programs use the root mean square over the components instead. With it, the error of a few active components among many idle ones could exceed the tolerance by the root of their number; here the same oscillator gives the same bits alone and among 20,000 unknowns. The estimate of Radau IIA has order 3 and is filtered with the matrix of the method, so it stays bounded for stiff components. The tolerance controls the error of a step, not the error at the end.

**Longest step.** An error estimate sees only the places where f is evaluated. If the equations contain t or the run has events, no step is longer than a thousandth of the run, unless the user sets another limit. Impulses much shorter than that can still be missed.

**Fixed steps** ignore the tolerances. The implicit method then solves its equations almost to rounding, measured by the size of the solution. The explicit method gives a warning if the estimated error of a step exceeds a tenth of the solution, which happens soon beyond the stability limit.

**Implicit equations.** The derivatives ∂f/∂y come from the tapes in forward mode, and only where a tape reads a component. They are evaluated anew in each step. The equations of the stages are transformed to one real and one complex linear system and solved by simplified Newton iteration. Both matrices are band matrices after a reverse Cuthill-McKee ordering (Cuthill and McKee 1969) and are factorised with row pivoting. With bandwidth b, memory is of order n b and work of order n b²; a full matrix needs n² and n³.

**Events.** An event function g(t, y, p) is compared with 0 at 8 points per step by default. A change of sign is located by bisection on the interpolant, so its time is as accurate as the interpolant. Two crossings between neighbouring points are missed, and so is a zero without change of sign. A finite jump across zero counts as a crossing. A pole does not, nor does a change of sign across a gap where g is undefined. The direction of a crossing is that of the run, also backwards in time.

**Repeatability.** All operations run in a fixed order on one thread. Division of a run into calls, a full output buffer, cancelling in the middle of a step, and saving and loading leave every bit of the results unchanged (`test_simulation`). This holds for one build. Between native code and WebAssembly the last digits differed, because `sin`, `exp` and `pow` come from different libraries.

**End of a run.** If the step falls below 16 units in the last place of t, the run ends. It is reported as growth without bound if the solution has grown by more than a factor of about 10⁶, otherwise as a tolerance that cannot be met. This is a diagnosis from the numbers, not a proof of a singularity. At a large tolerance the explicit method can step across a singularity: y' = -1/y at 10⁻² does. If 1000 steps advance so little that ten million more would be needed, there is a warning.

Tests (`test_simulation`):

| Problem | Result |
|---|---|
| Two equations with exact solution, fixed steps | Dormand-Prince: orders 5.54, 5.31; Radau IIA: 5.02, 5.01 |
| The same between the steps | orders 5.20, 4.99 and 4.33, 3.96 |
| The same, tolerance 10⁻¹⁰, t = 10 | errors 6.0e-11 and 1.5e-14 |
| Van der Pol, ε = 10⁻⁶, tolerance 10⁻⁹, against the reference value of Hairer and Wanner's test set at t = 2 | errors 7.6e-13 and 1.0e-12 |
| Robertson's reaction to t = 4 × 10⁶ | sum of the concentrations constant to 1e-10 |
| Heat equation as 20,000 coupled equations, against the exact solution of the system | error 5.2e-10 at tolerance 10⁻⁶ |
| Kepler orbit to t = 20 against Yoshida-6 | difference 1.7e-10 |
| Double pendulum to t = 10 against Gauss-Legendre-6 | difference 1.1e-11 |
| y' = y², which ends at t = 1 | reported as unbounded growth at t = 1 within 1e-6 |
| y' = y until the numbers end | both methods stop at t = 707 and 708 with that report |
| Impulse of width 0.05 in a run of length 100, default options, tolerances 10⁻³ to 10⁻⁹ | error below a tenth of the tolerance |
| Radau IIA with fixed steps at tolerances 10⁻³ to 10⁻¹³ | the same bits |
| Times counted from 1.7 × 10¹² | y' = 1 correct to 1e-9 |

**In the application** every run is compared with a finer one ([SIMULATION.md, section 8](SIMULATION.md#8-in-the-application)). Measured there with relative tolerance 10⁻⁸ and absolute tolerance 10⁻¹⁰, 2,000 rows (`app/bridge/tests/run.rs`, x86-64 Windows):

| Problem | Against the known solution | Said by the application |
|---|---|---|
| x'' = -x to t = 20 | error 1.37e-8 | Measured, difference 1.37e-8 |
| the same at tolerances 10⁻⁴, 10⁻⁶, 10⁻⁸, 10⁻¹⁰ | errors 5.8e-4, 4.9e-6, 4.6e-8, 4.6e-10 | the same differences |
| Damped oscillator to t = 30 | error below 5e-8 | Measured, difference 1.1e-8 |
| Pendulum from an angle of 2, after one period by the elliptic integral | back within 1.2e-8 and 5.3e-8 | Measured; the energy changes by 9.8e-7 up to t = 20 |
| Kepler, e = 0.6, after 2π | back within 8.5e-7 | Measured; energy 1.6e-8 and angular momentum 1.5e-8 up to t = 20 |
| Lorenz system, σ = 10, ρ = 28, β = 8/3, to t = 40 | none known | Preview, both runs agree to t = 21.4 |
| x'' = 1000 (1 - x²) x' - x to t = 100 | 1.9313613205 by another program | explicit: 86,698 steps, warning, Preview; implicit: 74 steps, Measured |
| y' = y² | ends at t = 1 | grows without bound near t = 1.0000000005, Preview |

For energy over long times the symplectic methods above remain the right choice: here the energy error grows with time.

---

## 9. Solvers for partial differential equations

Files: `engines/applicate/include/cartesian/{pde_*,cfl,fft,numerics}.hpp`.

All solvers use uniform grids, double precision and one thread. Each explicit solver computes its largest admissible step and refuses a larger one. For linear equations with constant coefficients the limit is sufficient for stability; for the wave, Maxwell and heat schemes it is also sharp if the grid carries the mode of highest frequency. Where the solution enters the limit, it is a von Neumann analysis of the equation linearised about the current field. That is the usual criterion, not a proof of nonlinear stability.

| Equation | Space | Time | Step limit |
|---|---|---|---|
| Wave, Klein-Gordon, cubic term: u_tt = c²Δu - m²u - λu³ | 5-point | leapfrog (kick-drift-kick), order 2 | h < 2 / √(4c²(1/Δx² + 1/Δy²) + m² + 3 max(λ, 0) max u²) |
| Maxwell, TM polarisation (E_z, H_x, H_y) | Yee grid | leapfrog, order 2 | h < √(εμ) / √(1/Δx² + 1/Δy²) |
| Heat, 2D and 3D | 5-point, 7-point | forward Euler, order 1 | h ≤ 1 / (2D Σ 1/Δxᵢ²) |
| Gray-Scott | 5-point | forward Euler | h ≤ 2 / max over cells of a Gershgorin bound with diffusion, feed, kill and reaction |
| Navier-Stokes 2D, incompressible, periodic | centred order 2, Arakawa Jacobian | classical Runge-Kutta | 1/h ≥ 8ν/(2.785 Δ²) + max(\|u\| + \|v\|)/(2.828 Δ) |
| Burgers 2D, viscous, periodic | centred order 2 | classical Runge-Kutta | the same |
| Schrödinger and Gross-Pitaevskii, 1D and 2D, periodic | Fourier | Strang splitting (order 2) or its fourth-order composition | linear: none; with interaction k_max² \|h\|/2 < π for every Strang step, so 1.70 times smaller for the composition |

### 9.1 Wave and Klein-Gordon

Boundaries are periodic or u = 0. For λ = 0 the scheme conserves, in exact arithmetic,

$$E_h(u, v) = E(u, v) - \frac{h^2}{8}\,\Delta x\,\Delta y \sum a(u)^2 ,$$

where E is the discrete energy and a(u) the discrete right-hand side. Its drift therefore measures rounding only, not accuracy: <!--claim klein_gordon.shadow_drift-->1.6e-14<!--/claim--> relative in the benchmark. Accuracy is measured by the frequency error of a standing mode against the differential equation, <!--claim klein_gordon.dispersion_error-->1.1e-3<!--/claim--> on one grid. A travelling wave converges with observed orders 2.000 and 2.004 (`test_pde`). For λ ≠ 0 the modified energy is not exact; the energy error in a run of 500 steps is <!--claim klein_gordon.phi4_energy_drift-->4.4e-4<!--/claim-->, which does not show the absence of a drift.

### 9.2 Maxwell

The staggered scheme of Yee (1966) in synchronised form: half a step for H, a step for E, half a step for H. The discrete curls are adjoint to each other, so a modified energy analogous to that of the wave solver is conserved up to rounding (<!--claim maxwell.tm11.shadow_drift-->6.8e-15<!--/claim-->). The frequency error of the TM₁₁ cavity mode is <!--claim maxwell.tm11.frequency_error-->7.5e-5<!--/claim--> on the benchmark grid. The TM₁₂ mode converges with orders 1.989 and 1.997 (`test_pde`).

Lean theorems about a single mode of this scheme are in [section 18](#18-lean-library). They do not model sources, boundaries or grids.

### 9.3 Navier-Stokes

Vorticity and stream function on [0, 2π)²:

$$\partial_t\omega + (u\cdot\nabla)\omega = \nu\Delta\omega + f, \qquad \Delta\psi = -\omega,\quad u = U + \partial_y\psi,\quad v = V - \partial_x\psi .$$

This is a second-order finite-difference scheme. The fast Fourier transform serves only to invert the 5-point Laplacian. The Jacobian of Arakawa (1966) conserves energy and enstrophy of the semi-discrete inviscid equation: at ν = 0, N = 64, t = 20 the enstrophy ratio is 1 - 3.2e-9, against 2.08 with centred differences (`test_pde`). The discrete divergence is zero by construction and measures rounding.

| Test | Observed order | What it verifies |
|---|---|---|
| Taylor-Green vortex, N = 16, 32, 64 | <!--claim navier_stokes.taylor_green.order-->2.00<!--/claim--> | diffusion only; the advection term is zero |
| Manufactured solution with source, N = 32, 64, 128 | <!--claim navier_stokes.advection.order.32_64-->1.99<!--/claim-->, <!--claim navier_stokes.advection.order.64_128-->2.00<!--/claim--> | advection and diffusion |

Control for the second row: with the advection term deleted, the error at N = 128 stays at <!--claim navier_stokes.advection.control.n128-->0.69<!--/claim--> instead of <!--claim navier_stokes.advection.l2.n128-->0.0020<!--/claim-->.

### 9.4 Schrödinger and Gross-Pitaevskii

i ψ_t = [-½Δ + V + g|ψ|²]ψ. A Strang step (Strang 1968; Feit, Fleck and Steiger 1982) applies half of the potential phase, the kinetic phase in Fourier space, and the other half. During the potential step |ψ| is constant, so the nonlinear phase is exact. The fourth-order step composes three Strang steps with the weights of Yoshida-4. Every factor is unitary.

Phase factors and transform twiddles are stored with the exact defect of their modulus and applied with compensated products. This removes a norm error that would otherwise grow linearly. The largest deviation of the squared norm from 1 over 50,000 steps is <!--claim ssfm.norm_error_50000-->4.6e-14<!--/claim--> for n = 64, 256, 1024 and g = 0, 1; the gate is 10⁻¹². The norm says nothing about the accuracy of ψ:

| Coherent state, L² error at t = 10 (`test_quantum`) | h = 0.02 | 0.01 | 0.005 | Order |
|---|---|---|---|---|
| Strang | 2.9e-4 | 7.2e-5 | 1.8e-5 | 2.00 |
| Fourth-order composition | 2.0e-7 | 1.3e-8 | 7.9e-10 | 4.00 |

Ground states are found by normalised imaginary-time steps. The bound for g ≠ 0 excludes the resonance described by Weideman and Herbst (1986).

### 9.5 Heat, reaction-diffusion, Burgers

- Heat in 2D: order <!--claim heat.order-->2.00<!--/claim--> for one smooth mode, with the step proportional to Δx². Heat in 3D with a manufactured solution: orders 2.02 and 2.01 (`test_pde`).
- Gray-Scott: one run without a reference solution. It shows a pattern, not accuracy.
- Burgers: orders 2.02 and 2.00 against a Cole-Hopf solution (`test_pde`). There is no shock capturing. If the viscous layer is not resolved by the grid, the solution can diverge at any step.

### 9.6 Parameter sweep

`bench_solver_sweep` runs four solvers with six settings each on analytic modes. The largest errors are in the ledger entries `sweep.*`. The sweep uses no external data set, no external baseline and no learned model. The Navier-Stokes rows use Taylor-Green vortices and therefore verify diffusion only.

### 9.7 General field equations

File: `engines/applicate/include/cartesian/field_system.hpp`.

`FieldSystem` solves u_t = F + ∂G₁/∂x + ∂G₂/∂y + ∂G₃/∂z for one or several fields on a uniform grid in one, two or three dimensions. F is a tape in t, x, y, z, the fields, their first and second derivatives including the mixed ones, and parameters. An equation of second order in time is written as two fields. Derivatives are centred differences of second order; time is advanced with the Dormand-Prince method of [section 8.4](#84-general-systems).

**Fluxes.** The terms G are optional tapes in t, x, y, z, the fields, their first derivatives and parameters. They are evaluated half way between the nodes, from mean values and differences of the two neighbours, and their difference is divided by the spacing. What is subtracted at one node is added at the next, so the total changes only through open ends. Diffusion that vanishes with the solution needs this form: written out, the front of u_t = (u⁴)_xx never moves, on any grid.

**Boundaries.** Each end of an axis is periodic, fixed (the value stays as it was at the start), without flux (values are mirrored at the boundary node; with fluxes G, the whole flux through the end is 0) or open for outflow. At an outflow end the field continues as a straight line, so the first derivative looks inwards and the second is 0. This suits transport that leaves. Fields can have different boundaries, except that a periodic axis is periodic for all.

**Step limit.** Before every step the equation is linearised about the current field at every node, with derivatives from the tape. Let R and I bound the real and imaginary parts of the diagonal entries of the symbol of the scheme, and B the absolute values of the coupling between different fields, each as a maximum over the nodes. Then every eigenvalue for a wave on a periodic grid with constant coefficients lies within ρ(B) of the box [-R, 0] × [-I, I], by Gershgorin's theorem after scaling with the Perron vector of B. The step is limited by

$$h\left(\frac{R}{3.3} + \frac{I + \rho(B)}{0.95}\right) \le 0.9 .$$

The convex hull of -3.3 and the half disc of radius 0.95 lies in the stability region (checked at points on its boundary and inside). The rule is sufficient for periodic linear equations with constant coefficients, apart from solutions that grow by themselves. For all others it is the usual frozen-coefficient criterion, not a proof. It is stricter than necessary if fields are strongly coupled. If no coefficient depends on t or the fields, it is evaluated once. For fluxes the same bounds are taken at the places between the nodes and added.

The error control works in addition. A fixed step above the limit is refused.

**Warnings.** The derivatives also show equations that the method cannot treat. All of these are diagnoses at the nodes of the grid, not proofs.

- *Ill-posed.* In every step, the sign of an equation's own second-derivative coefficients is checked for the direction of time. At the start and after every change, the linearised equations are examined at up to about 500 nodes: with M(k) the matrix of the coupled fields for a wave vector k, the largest real part of its eigenvalues must not keep rising from |k|/4 to |k|/2 to |k|, where |k| = π / h is the shortest wave of the grid. The eigenvalue follows from the norm of a high power of exp(M). Directions are the axes and diagonals. This finds a wave equation with the wrong sign and a mixed derivative that is too large. Effects below 10⁻⁴ of the fastest rate are ignored.
- *Boundary.* An equation's own transport leaves through a fixed or zero-flux end without diffusion, or enters through an outflow end. For coupled fields only the second case is examined, at the start, with the eigenvalues of the first-derivative matrix.
- *Degenerate diffusion.* The coefficient of an equation's own second derivative depends on a field, and its smallest absolute value on the grid is below 10⁻⁶ of the largest.

Tests (`test_field_system`):

| Problem | Result |
|---|---|
| 55 modes of the heat equation in 1D, 2D and 3D with all kinds of boundaries, against the exact decay on the grid | largest error 1.6e-11 at tolerance 10⁻¹⁰ |
| Burgers front, 1D, fixed ends, 80 to 320 cells | orders 1.99, 2.03 |
| Manufactured solution in 2D: variable coefficient, mixed derivative, nonlinear term, 12 to 48 nodes | orders 2.03, 2.01 |
| Travelling wave in 3D as two fields, 8 to 32 nodes | orders 1.90, 2.00 |
| Pulse carried out through an outflow end, 100 to 400 cells | rest 0.0093, 0.0037, 0.0010 of its height; order 2.00 while it leaves |
| u_t = (u⁴)_xx as a flux against the solution of Barenblatt, t = 1 to 200, 100 and 200 cells | mean errors 0.0023, 0.0008; total constant to 1e-9 |
| Six fluxes of two fields in 3D, with cross terms and variable coefficients | order 1.94; sum 0 to rounding |
| Equilibrium of diffusion and transport between two walls | total constant to 1e-9 |
| 19 ill-posed and well-posed relatives, among them wave, Schrödinger, sine-Gordon and Turing systems | all told apart |
| 300 random linear systems of two fields, all waves of the grid | every damped wave stays damped at the step limit |
| u_t = u_xx + u² with u = 1 | growth without bound at t = 1 within 1e-6 |

The special solvers use the same differences but other methods in time. Their difference to the general solver must vanish with the order of their time step, and does:

| Special solver | Order in time | Observed |
|---|---|---|
| `Heat3DSolver` | 1 | 1.01 |
| `GrayScott2DSolver` | 1 | 1.00 |
| `Wave2DSolver`, Klein-Gordon with cubic term | 2 | 2.00 |
| `Burgers2DSolver` | 4 | 3.95 |

---

## 10. Surface meshes

Files: `engines/applicate/include/cartesian/{mesh_export,surface_mesh,surface_capi}.hpp`.

**F(x, y, z) = c** is triangulated by marching tetrahedra. Each cube is divided into Kuhn's six tetrahedra, whose faces agree between neighbours. Each crossed grid edge has one vertex, located by safeguarded false position and kept away from the grid nodes.

The mesh is closed and consistently oriented if the surface stays inside the sampling box and all samples are finite. This follows from the combinatorics and is tested. Otherwise it has boundary edges.

Two kinds of parts are missed. What is smaller than a cell can lie between the nodes. And only a change of sign between two neighbouring nodes is seen: a surface of any size on which F does not change its sign, such as (x² + y² + z² − 9)² = 0, is not found, and neither are two sheets that pass between the same two layers of nodes. The section "Missed parts" below says how the application looks for them. A pole at which F changes sign gives a spurious sheet, unless triangles at jumps are left out (below).

**z = f(x, y)** is computed at the nodes of a plane grid and joined by two triangles per cell, which are cut where the surface leaves the box. This takes far fewer evaluations than the tetrahedra. Whatever is narrower than a cell can be missed: a peak, or a ridge, a crack or a step of any length.

*Edge of the domain.* If f has a value at one end of a grid edge and none at the other, the last place with a value is found by up to 50 halvings, but not nearer than 10⁻⁴ of the edge to a node, and the triangle ends there. The hemisphere z = √(9 − x² − y²) therefore ends in its circle; without this step its rim was a fringe up to a cell wide. Straight lines join the places found, so at an edge that is curved inward a triangle can reach a little beyond the domain; test points there have no value and are counted separately. For F(x, y, z) = 0 this is not done: tetrahedra with a corner without a value are left out, and the surface ends up to a cell early.

**Jumps.** On request, and always in the application, triangles across a pole or a step are left out and counted. For F: if |F| at the crossing found is still above a thousandth of the larger corner value, the edge is halved up to 50 times; if |F| stays above that bound, it is a jump. For f: an edge that climbs by more than a hundredth of the height of the box is halved on the side of the larger difference; if a quarter of the difference is left after 50 halvings, it is a jump. Steps smaller than these bounds are not noticed, and a continuous function that climbs within 10⁻¹⁵ of an edge would be taken for a jump.

**Measured distance.** Seven points of every triangle are compared with the formula. For z = f the result is the difference in height. For F it is the distance to a zero that is looked for on the line along the gradient, by a change of sign; if F is continuous there, the surface is not farther away than this. Points without such a zero within a cell are counted. The number concerns the triangles that exist. It says nothing about parts of the surface that were missed, and between the test points the distance can be larger.

**Missed parts** (`app/bridge/src/missed.rs`). Together with the distance, the application examines the box of F(x, y, z) = 0 with interval arithmetic, by the rule of the plotter in [section 4](#4-implicit-curves-tile-classification-and-zero-verification): a block of cells is excluded if the enclosure of F on it does not contain 0 or F has no value there; otherwise it is divided, down to single cells. Cells that hold a triangle or touch one that does are not examined. A single cell that is left is tried again with joint interval and affine arithmetic, in up to 64 parts. The result is the number of cells that could not be excluded, with an example.

- If it is 0, every point of the surface in the box lies in a cell with a triangle or in one that touches it. If there is no triangle at all, the box contains no point of the surface. Both hold under the assumptions of section 4.
- Otherwise parts of any size may be missing in these cells. An undecided cell need not contain a point of the surface.

The test takes spheres on which F does not change its sign, in three positions, and finds at least as many cells as each sphere meets; five ordinary surfaces leave none (`app/bridge/tests/space.rs`). The search does not raise the kind of evidence: the surface stays Measured or a Preview.

**Limits.** The numbers of vertices and triangles are counted from the samples before memory is taken for them. The work is divided into layers, between which it can be shown and stopped.

**Section** with a plane: one segment or none per triangle, ends on shared edges computed once, so that the section of a closed mesh is closed.

**Enclosed curve of a section.** The application does not only cut the triangles. In the plane p = o + s u + t v the equation F(x, y, z) = 0 becomes one in s and t: x, y and z are replaced by o + s u + t v in the expression, and the plotter of [section 4](#4-implicit-curves-tile-classification-and-zero-verification) works on it. For a plane along two axes nothing is added to the formula except a constant. For a slanted plane u and v are rounded, and the curve is enclosed in the plane that these rounded numbers span. The test compares sections along the axes with plots of the shorter equation, cell by cell, and looks for 2,000 points of a circle on the unit sphere in the cells of a slanted one (`app/bridge/tests/section_plots.rs`).

Tests (`test_surface`), with grids of 24, 48 and 96 cells per axis:

| Shape | Result |
|---|---|
| Sphere, torus | closed, Euler characteristic 2 and 0; observed orders of area 1.93 and 2.09, of volume 1.96 and 2.07 between the two finest grids |
| Sphere, 20 cells: largest distance of the test points | equal to the exact distance to 10⁻⁴ of it |
| Plane in a box | area correct to 10⁻¹², by both ways |
| Saddle z = x² - y², 15 against 120 cells | order of the area between 1.8 and 2.2 per doubling, by both ways. For a single doubling the tetrahedra gave between 1.2 and 2.9 |
| z = 1/x | two sheets, no triangle between them |
| Section of a sphere | closed; length to 10⁻³ and area to 2 × 10⁻³ of the exact values at 60 cells |

For a sphere and a torus on one grid the Euler characteristics are <!--claim mesh.sphere.euler-->2<!--/claim--> and <!--claim mesh.torus.euler-->0<!--/claim-->, and the relative area errors <!--claim mesh.sphere.area_error-->8.8e-4<!--/claim--> and <!--claim mesh.torus.area_error-->8.7e-4<!--/claim--> (`bench_physics`).

---

## 11. Rotations, boosts and polytopes in four dimensions

Files: `engines/spissitude/include/cartesian/{rotor4d,lorentz,polytope4d,projection4d,tape_geometry}.hpp`.

### 11.1 Rotations

A rotation of four-dimensional space is stored as a pair of unit quaternions (l, r) acting by v → l v r̄. The pairs (l, r) and (-l, -r) are the same rotation. Composition is a pair of quaternion products, so there is no preferred order of axes and no gimbal lock. `Rotor4::then` renormalises both quaternions after every composition. The exponential of the six generators is evaluated in closed form; the logarithm returns the shortest generator.

After 10,000 compositions with this renormalisation the squared norm of a rotated unit vector deviates by at most <!--claim rotor4.composition.norm_error-->1.1e-15<!--/claim--> (worst of 20 sequences). Without renormalisation the deviation is 2.6e-12 (`test_spissitude_geometry`). Applying the same rotations one after another to one vector gives <!--claim rotor4.successive.norm_error-->3.3e-14<!--/claim-->.

`rotate_so4_6plane` multiplies six plane rotations in fixed order. This chart has gimbal lock and is kept for the user interface.

### 11.2 Boosts

`lorentz_boost` handles any direction. In Cartesian doubles, the error of the interval ds² is of order ε γ² |v|², because the coordinates in the new frame are of size γ|v|; an absolute bound independent of γ is not possible. In light-cone coordinates u = ct + n·r, v = ct - n·r a boost multiplies u and v by reciprocal factors, and the error does not grow with γ². Over 20,000 random boosts of events of size about 1, up to β = 0.9999, the largest absolute error is 1.2e-11 in Cartesian and 1.8e-15 in light-cone coordinates (`test_spissitude_geometry`). The roadmap gate of 10⁻¹³ is met only in the second representation.

The Thomas-Wigner rotation of two boosts is computed from tan(θ/2) = |h₁ × h₂| / (1 + h₁·h₂) with hᵢ = tanh(rapidityᵢ/2) nᵢ.

### 11.3 Polytopes and slices

Tesseract, 16-cell, 24-cell and 600-cell are stored with vertices, edges, faces and cells. The 120-cell is made as the dual of the 600-cell ([section 11.4](#114-polytopes-in-any-dimension)).

A slice with the hyperplane w = w₀ is built from signs, not from comparing computed points:

1. Each vertex is classified as below, on or above. "On" means |w - w₀| ≤ τ, with τ at least 10⁻¹² times the circumradius by default. If another vertex lies between τ and 8τ, τ is raised to include it, up to 10⁻⁶ of the circumradius, so that the classes are well separated.
2. A slice vertex is a polytope vertex on the hyperplane or an edge that crosses it.
3. A slice face is a face lying in the hyperplane or the polygon cut from a cell with vertices on both sides.

Every solid slice in the tests is watertight with Euler characteristic 2, including slices that contain a whole cell and slices of polytopes tilted by 1e-14 to 1e-10 rad. This is a tested property. Coordinates, areas and volumes are floating-point values. Volumes integrated over w agree with the four-dimensional volumes of the four polytopes (`test_spissitude_geometry`).

Implicit hypersurfaces F(x, y, z, w) = 0 given by a tape are sliced by restricting the tape to a rotated hyperplane and triangulating with [section 10](#10-surface-meshes).

### 11.4 Polytopes in any dimension

File: `engines/spissitude/include/cartesian/polytope_nd.hpp`.

The regular simplex, the cube and the cross-polytope exist in every dimension n. They are stored with their faces of all dimensions, or only up to a chosen one, because their number grows quickly: a cube has 3ⁿ faces, itself included. Each k-face is the list of the (k-1)-faces that bound it. The numbers of k-faces are C(n+1, k+1), 2^(n-k) C(n, k) and 2^(k+1) C(n, k+1).

**Further bodies in four dimensions** (`regular_polytopes4.hpp`): 24-cell and 600-cell in the same form, and the 120-cell as the dual of the 600-cell: a vertex over the centre of every cell, and the incidences read backwards. Numbers of faces, edge lengths, volumes (relative error below 10⁻¹¹) and slices are tested.

**Solids.** For a slice in three dimensions the 2-faces are listed counter-clockwise seen from outside, and area and volume are summed over cones from an inner point.

**Check.** `consistent()` requires two different vertices per edge, exactly two (k-1)-faces between every k-face and every (k-2)-face of its boundary, and the relation of Euler and Poincaré, f₀ - f₁ + f₂ - ... ± f_(d-1) = 1 - (-1)^d. These are necessary conditions. They do not test whether the coordinates fit.

**Rotation** in the plane of two axes or of two vectors.

**Slice** with a hyperplane x · m = c, for any normal m. As in section 11.3, only the sides of the vertices decide: a k-face with vertices on both sides gives a (k-1)-face, a face in the hyperplane is kept. If the hyperplane only touches the polytope, the result is the touching face with its lower dimension. Every slice is checked with `consistent()`; one with contradictory sides is refused. The result is again a polytope and can be sliced further.

**Projection** to three dimensions by dropping coordinates, or by central projections from n to n - 1 dimensions and so on. Together the latter multiply the first three coordinates by D / (D - x₄ - ... - x_n), where D is the distance of the eye.

Tests (`test_spissitude_polytope_nd`): numbers of faces, incidences, Euler relation and edge lengths for n ≤ 9 and volumes for n ≤ 6; slices of the cube across its long diagonal for n = 3 to 6, with their known faces and volumes; the volume of each body in 4D as the integral over 800 slices, relative error at most 3.5e-11; 200 slices equal to those of `polytope4d.hpp`; hyperplanes through faces, touching, or tilted by 10⁻¹⁶ to 10⁻⁴ rad.

---

## 12. Geodesics

Files: `engines/spissitude/include/cartesian/{spacetime_metric,geodesic4d,gr_geodesic,kerr_geodesic,schwarzschild_exact,tape_geometry}.hpp`.

### 12.1 Christoffel symbols

A metric is a function g_μν(x). Its first derivatives are obtained by evaluating it on numbers that carry a gradient with four components (forward-mode automatic differentiation). Then

$$\Gamma^\mu_{\alpha\beta} = \tfrac12\, g^{\mu\nu}\left(\partial_\alpha g_{\nu\beta} + \partial_\beta g_{\nu\alpha} - \partial_\nu g_{\alpha\beta}\right),$$

with g⁻¹ from Gauss-Jordan elimination. Derivatives are exact up to rounding. The metric may also be given as ten tapes.

Largest deviation from closed forms at 5,000 random points each, relative with a floor of 10⁻³ of the largest symbol at the point (`test_spissitude_gr`):

| Metric | Deviation |
|---|---|
| Schwarzschild | 1.2e-15 |
| Reissner-Nordström, Q = 0.6 and 0.999 | 2.6e-15, 2.6e-14 |
| Kerr, a = 0.9 and -0.998 | 9.5e-13, 1.2e-12 |
| Friedmann-Lemaître-Robertson-Walker, three cases | at most 6.1e-16 |

Coordinates are Schwarzschild or Boyer-Lindquist. They are singular on the axis and at the horizons.

### 12.2 Integration

| Integrator | Use |
|---|---|
| Classical Runge-Kutta, fixed step | equatorial Schwarzschild and Kerr, and any metric |
| Runge-Kutta-Fehlberg 4(5), adaptive; the fifth-order result is used; relative tolerance 1e-11 by default | any metric |
| Gauss-Legendre, order 4, on H = ½ g^{μν}p_μp_ν | any metric; symplectic up to the solution of the stage equations; momenta of cyclic coordinates are conserved exactly |

The equatorial Schwarzschild solver integrates (t, r, φ, uᵗ, uʳ, uᵠ) in the affine parameter with hand-written accelerations. It monitors the norm g(u, u), the energy E = (1 - 2M/r)uᵗ and the angular momentum L = r²uᵠ. The Kerr photon solver integrates r″ and reconstructs uᵗ and uᵠ from E and L. The Runge-Kutta methods do not conserve these quantities exactly. Over 10,000 radial periods their drift stays below 5.3e-12 for two equatorial Schwarzschild orbits (`test_spissitude_long_orbits`; gate 10⁻¹⁰). For orbits outside the equator of a Kerr black hole the Hamiltonian integrator is the better choice over long times: it keeps E and L constant, and on the tested orbit its error in the norm did not grow over 10,000 periods, whereas the drift of the Runge-Kutta methods grew in proportion to the time.

**Photons.** A ray is captured if any Runge-Kutta stage reaches the capture radius, which is never below the horizon and always inside the photon orbit. A ray that turns inside the photon orbit or whose norm drifts too far is reported as failed, never as escaped.

**Bound orbits.** The turning points r_p < r_a determine a bound orbit only if the third root of the radial equation lies inside r_p; other pairs are refused.

### 12.3 Reference values

The integrator is compared with quadratures of the first integrals, which do not use it. For the perihelion advance per radial period, with u = 1/r, u₁ = 1/r_a, u₂ = 1/r_p and y = 2M(u₁ + u₂ + u):

$$\Delta\varphi = 2\int_0^\pi\left[(1-y)^{-1/2} - 1\right]d\chi,\qquad u = \tfrac{u_1+u_2}{2} + \tfrac{u_2-u_1}{2}\cos\chi .$$

Deflection and time delay are treated in the same way with s² = r² - r₀². The integrands are smooth, and a composite 10-point Gauss rule is refined to rounding level.

**Error and gap.** Two quantities must not be confused: the *error* is the distance of the integrator from the exact value; the *gap* is the distance of a post-Newtonian (PN) formula from the integration, divided by the value of the formula. The gap is the truncation error of the formula. The first-order formulas are

$$\Delta\varphi_{1PN} = 3\pi M\left(\frac{1}{r_p}+\frac{1}{r_a}\right),\qquad \Delta t_{1PN} = 4M\ln\frac{r+R}{b} + \frac{2Mr}{R},\quad r = \sqrt{R^2+b^2}.$$

| Quantity | Value | Error of the integrator | Gap of the first-order PN formula |
|---|---|---|---|
| Perihelion advance, r = 80 to 120 M | <!--claim precession.r80_120.mean-->0.206085<!--/claim--> rad | <!--claim precession.r80_120.error-->3.0e-12<!--/claim--> relative | <!--claim precession.r80_120.gap_1pn-->4.96%<!--/claim--> |
| Perihelion advance, r = 200 to 300 M | <!--claim precession.r200_300.mean-->0.080047<!--/claim--> rad | <!--claim precession.r200_300.error-->6.6e-12<!--/claim--> relative | <!--claim precession.r200_300.gap_1pn-->1.92%<!--/claim--> |
| Time delay, b = 25 M | <!--claim shapiro.b25.delay-->17.80665<!--/claim--> M | <!--claim shapiro.b25.error-->4.0e-9<!--/claim--> M | <!--claim shapiro.b25.gap_1pn-->6.24%<!--/claim--> |
| Time delay, b = 50 M | <!--claim shapiro.b50.delay-->14.48572<!--/claim--> M | <!--claim shapiro.b50.error-->6.0e-9<!--/claim--> M | <!--claim shapiro.b50.gap_1pn-->3.45%<!--/claim--> |
| Time delay, b = 100 M | <!--claim shapiro.b100.delay-->11.51590<!--/claim--> M | <!--claim shapiro.b100.error-->1.9e-8<!--/claim--> M | <!--claim shapiro.b100.gap_1pn-->2.01%<!--/claim--> |

The perihelion values are means of four orbits. The delay is the coordinate time along the ray between two points at areal radius √(R² + b²) on either side of the black hole, minus 2R, with R = 500 M; b is the impact parameter.

The critical impact parameter 3√3 M is found by bisection on traced rays with an error of <!--claim schwarzschild.critical_b.error-->1.7e-11<!--/claim--> M at step 0.02. For Kerr up to a = 0.9999 M the relative errors against the closed form b = a ± √(r_ph³/M), with the photon orbit r_ph = 2M(1 + cos(⅔ arccos(∓a/M))) of Bardeen, Press and Teukolsky (1972), are at most <!--claim kerr.critical_b.a09999.prograde_error-->1.1e-12<!--/claim-->. The upper sign is for rays that move with the rotation.

The deflection of one photon with b = 80 M starting at 4,000 M is <!--claim light_bending.b80.angle-->0.0519285<!--/claim--> rad, with a relative integrator error of <!--claim light_bending.b80.error-->5.7e-11<!--/claim-->.

---

## 13. Lyapunov exponents

Files: `engines/spissitude/include/cartesian/chaos.hpp`, `engines/applicate/include/cartesian/trajectory_analysis.hpp`.

System: Hénon-Heiles (1964), H = ½(p_x² + p_y²) + ½(x² + y²) + x²y - y³/3, integrated with Yoshida-4 at h = 0.01. The tangent map DΦ_T is the derivative of the numerical map, propagated stage by stage. The finite-time exponent is

$$\lambda(T) = \frac{1}{T}\ln\lVert D\Phi_T\rVert_F ,$$

with the Frobenius norm, so it does not depend on an initial tangent vector. For a symplectic map λ(T) > 0 always. Only its behaviour for growing T distinguishes the cases: for regular motion λ(T) falls like ln(T)/T to 0, for chaotic motion it tends to a positive limit.

| T | Regular orbit, E = 1/12 |
|---|---|
| 100 | <!--claim henon_heiles.lyapunov.regular.t100-->0.0273<!--/claim--> |
| 1,000 | <!--claim henon_heiles.lyapunov.regular.t1000-->0.00487<!--/claim--> |
| 10,000 | <!--claim henon_heiles.lyapunov.regular.t10000-->0.00071<!--/claim--> |
| 30,000 | <!--claim henon_heiles.lyapunov.regular.t30000-->0.00028<!--/claim--> |

Each run is divided into 30 time blocks, of which the first is discarded. Five orbits at E = 1/6 give mean growth rates over the other 29 between <!--claim henon_heiles.lyapunov.chaotic_a.mean-->0.119<!--/claim--> and <!--claim henon_heiles.lyapunov.chaotic_c.mean-->0.134<!--/claim--> up to T = 30,000, with standard errors between <!--claim henon_heiles.lyapunov.chaotic_c.standard_error-->0.002<!--/claim--> and <!--claim henon_heiles.lyapunov.chaotic_b.standard_error-->0.006<!--/claim-->. The standard error treats blocks as independent and describes one trajectory only.

A ratio of the exponents at the two energies is meaningless, because the denominator tends to zero.

`trajectory_analysis.hpp` computes the full spectrum of any separable system by the method of Benettin et al. (1980): tangent vectors are propagated with Hessian-vector products from nested dual numbers and orthonormalised at intervals.

---

## 14. Neural symbolic regression

Files: `research-ai/cartesian_ai/`. Data: [`DATASHEETS.md`](../research-ai/DATASHEETS.md). Models and results: [`MODEL_CARDS.md`](../research-ai/MODEL_CARDS.md).

**Task.** Input: 64 points with 2 or 3 columns, a 64x64 grey image, and a task token. Output: one expression in prefix notation: a function, an implicit curve, a derivative, a partial differential equation or a Hamiltonian.

Two groups of models must be kept apart:

- *Released models* v0, v1, v2 and physics-45m (35.3 and 46.3 million parameters), trained on a GPU on 2026-12-25 with earlier code and earlier data. Their weights are not in the repository. Their published evaluation is not held out; a later one is ([section 14.8](#148-what-was-measured)).
- *CPU reference model*, <!--claim cpu_model.parameters-->672,576<!--/claim--> parameters, trained by `scripts/reproduce_paper.sh --with-models` on the present data with a held-out test. It checks the method and is not competitive.

### 14.1 Tokens

The vocabulary has <!--claim tokenizer.vocabulary-->292<!--/claim--> tokens: 11 control and task tokens, 7 binary and 10 unary operations, 16 names, the integers -16 to 16, and the parts of a number. A number is written as sign, two pairs of digits and a decimal exponent from -6 to 6: four tokens, four significant digits. The relative rounding error is at most 5·10⁻⁴ for 10⁻⁶ ≤ |v| ≤ 9.999·10⁶. Between 10⁻⁹ and 10⁻⁶ digits are lost gradually. In an expression, a constant within 10⁻⁶ of an integer from -16 to 16 is written as that integer, so a fitted coefficient below 10⁻⁶ becomes 0. Values that cannot be represented raise an error.

### 14.2 Grammar mask

A state holds the number s of open argument slots, the phase of a number (0 to 3), and an end flag. With b tokens left:

| Token | Allowed if | Effect on s |
|---|---|---|
| name or integer | s ≥ 1 | s - 1 |
| unary operation | s ≥ 1 and b ≥ s + 1 | s |
| binary operation | s ≥ 1 and b ≥ s + 2 | s + 1 |
| sign of a number | s ≥ 1 and b ≥ s + 3 | s - 1 after the fourth token |
| end | s = 0 | |

The state is updated in constant time; writing the mask costs time linear in the vocabulary. By construction every completed sequence is a syntactically valid expression within the budget. This holds for random weights as well, so 100 % validity describes the mask and not a model. Constrained decoding is established (Kusner, Paige and Hernández-Lobato 2017; Petersen et al. 2021).

### 14.3 Network

`CartesiaNetV0` in `model_spec.py`, pre-norm transformer with GELU:

- **Points.** Each coordinate x becomes s = sign(x) ln(1 + |x|), with sin(2ᵏs) and cos(2ᵏs) for k = 0 to 7; two linear layers with SiLU; an encoder without positions, so the order of the points does not matter.
- **Image.** Patches by a strided convolution, learned positions, an encoder with max(2, L/2) layers.
- **Decoder.** Causal, with cross-attention to both sets of vectors; output weights tied to the token embedding.
- Weights are drawn from N(0, 0.02²), biases start at 0. No pretrained weights are used.

| Configuration | Width / heads / encoder / decoder / feed-forward | Parameters | Trained |
|---|---|---|---|
| `implicate_v0_nano` | 256 / 8 / 4 / 6 / 1024 | 11,275,008 | no result published |
| `implicate_v0_l4`, `implicate_v1_l4_regularized`, `implicate_v2_l4_disambiguated` | 384 / 8 / 6 / 8 / 1536 | <!--claim model.v1_200k.parameters-->35,275,776<!--/claim--> | released |
| `implicate_v1_physics_45m` | 512 / 8 / 6 / 6 / 1536 | <!--claim model.physics_46m.parameters-->46,286,336<!--/claim--> | released |
| `implicate_v3_cpu_small` | 96 / 4 / 2 / 2 / 256 | <!--claim cpu_model.parameters-->672,576<!--/claim--> | CPU reference |
| `implicate_v3_physics_identifiable` | 512 / 8 / 6 / 6 / 1536, three columns | <!--claim v3.parameters-->46,295,040<!--/claim--> | registered run of 27 December 2026; weights in the vault |

**Training.** Cross-entropy of the next token; AdamW with β = (0.9, 0.95); linear warm-up and cosine decay; gradient clipping. The CPU model: batch 48, learning rate 1.5·10⁻³, weight decay 0.01, 3,000 steps. The registered model with 46 million parameters: batch 128, learning rate 2.5·10⁻⁴, weight decay 0.05, warm-up of 1,500 steps, <!--claim v3.steps-->50,000<!--/claim--> steps, 16-bit floats (`bf16`). An interrupted run continues with the same weights as an uninterrupted one on the same hardware, software and number of threads.

### 14.4 Data and identifiability

Mathematics comes from `data_factory.py`, physics from `physics_data.py` (16 systems). Fields are solved exactly (Fourier, Cole-Hopf, two-soliton) or by sixth-order differences and Runge-Kutta; trajectories by Yoshida-4. Points are (x, t, u) or (t, q, p) in physical units and the window of each system is fixed. Each record has noise of 0, 0.5, 1 or 3 % of the standard deviation.

A physics record is accepted only if least squares on the noise-free *network input* returns every coefficient within 5 %. The earlier generator `pde_data.py` lacked this check: it scaled the time window with the coefficient and gave no time axis, so records with different labels had identical inputs (heat with D ≥ 0.25, every wave record). Models trained on it cannot have learned these coefficients.

**Weak form.** For a field, the equation is multiplied by test functions φ = (1 - s²)⁶ in x and t (half-width 14 pixels, spacing 4) and integrated by parts, so derivatives act on φ and not on data with 8 bits (Messenger and Bortz 2021). This gives 81 linear equations for the coefficients. For a trajectory, ½p² = E - V(q) is linear in E and in the coefficients of V.

### 14.5 Splits and leakage rules

Targets are brought to a normal form: a sum of monomials with sorted factors, folded numbers and collected like terms, up to scale for equations. Equal normal forms imply equal expressions; the converse does not hold, because products of sums are not expanded. The *skeleton* is the normal form with all coefficients replaced by one symbol.

The tier of a record is a function of its target only (salted SHA-256), in this order:

| Tier | Withheld | Share |
|---|---|---|
| `test_unseen_family` | the generating family | KdV, radial Kepler, lemniscates, derivatives of logarithms |
| `test_unseen_skeleton` | the skeleton | Klein-Gordon, pendulum with spring, and 8 % of the others |
| `test_unseen_constants` | this set of constants | 5 % |
| `val` | the same rule, other hash range | 5 % |
| `train` | nothing | the rest |

- The shares of 5 % are the defaults. The registered run used 2 % each for `test_unseen_constants` and `val`.
- Data sets with different seeds cannot leak into each other.
- These rules hold for the split scheme `canonical_target_hash_v1`, the default for new runs. The released models used a random split of the records. Their held-out scores therefore refer to validation records whose target does not occur in the training part. The structures of all of them do.
- `train.py` recomputes the tier of every record, refuses withheld ones, and stores the hashes of all training targets in the checkpoint. `evaluate.py` refuses to score a target among them.
- The validation tier selects checkpoints and rules and is not reported as a result.
- "Unseen constants" measures interpolation: a withheld constant can have a close neighbour in training.

### 14.6 Decoding and selection

**Token beam** (`beam_hypotheses` in `train.py`, `beam_decode` in the C++ runtime). Beam search over all tokens, ranked by log-probability divided by length. It has a fault: a law with one more term pays for its digits later and stays in the beam, so a spurious term with a coefficient near zero is preferred.

**Structure beam** (`structure_beam` in `reranking.py` and in the C++ runtime). Branches only on structure tokens, completes every number greedily, and ranks by the sum of the log-probabilities of the structure tokens.

**Selection.** Among the hypotheses the one with the smallest

$$J = n \ln\max(\text{misfit}, 10^{-9}) + \kappa\,k\ln n - 2\lambda\log p$$

is returned (`model_selected`). Here n is the number of equations (81) or points (64), k the number of constants in the skeleton, p the probability of the structure tokens, and the misfit the unexplained fraction of the input after the constants are refitted. κ = 1 and λ = 0 give the Bayesian information criterion. Residuals are correlated, so n overstates the evidence and κ > 1 is reasonable. Beam size, κ and λ are chosen on validation records; the defaults are 5, 3 and 1.

**Recombination** (`model_recombined`). For physics records, the best subset of all terms that occur in the hypotheses under the same criterion, with at most three terms for fields and two for potentials.

Selection uses the model input only, never the true law.

### 14.7 Metrics and baselines

| Metric | Definition |
|---|---|
| Exact | equal normal forms, constants included (nine digits). For the released models: equal token sequences |
| Skeleton | equal skeletons |
| Recovered | equal skeletons, and after refitting the constants to the input R² ≥ 0.999 against the true law, or root-mean-square distance ≤ 10⁻³ for curves |

| Baseline | Information used |
|---|---|
| Constant guess | most frequent training skeleton of the task with typical constants. For the released models: one answer per physical system, with the system assumed to be known |
| Nearest neighbour | target of the training record with the closest input |
| Sparse regression | best subset of a fixed library of terms, fields and trajectories only; a larger subset must explain the data better by a fixed factor. The library contains every term of the generators, which favours this method |
| `sparse_regression_ic` | the same library, chosen by J |
| `training_structures_ic` | every structure that occurs in the training records, fitted and chosen by J. A closed list without a network |
| `training_terms_ic` | every combination of the terms that occur in training, chosen by J |
| `closed_list` | the same idea as `training_structures_ic` for the functions, curves and derivatives of the released models, see below |

`training_structures_ic`, `training_terms_ic` and `closed_list` show whether the network does more than recognise a known list. The three methods of the CPU model and of the registered run that use J have their own κ each, tuned on validation records.

**The closed list for functions, curves and derivatives** (`closed_list.py`). The constants of these laws also stand inside sines, exponentials and quotients, so the fit is not linear.

1. The list consists of every skeleton in the training part of the corpus: <!--claim released.v0.closed_list.structures.explicit_1d-->16<!--/claim--> or <!--claim released.v1.closed_list.structures.explicit_1d-->17<!--/claim--> for functions, <!--claim released.v1.closed_list.structures.implicit_2d-->9<!--/claim--> for curves, <!--claim released.v1.closed_list.structures.symbolic_diff-->11<!--/claim--> for derivatives.
2. Each structure is fitted to the 64 points by the Levenberg-Marquardt method from 16 starts. The starts are constants of training records with this structure: the 8 best of up to 1,024 compared with the points, and 8 at random.
3. The residual of a function is y - f(x). For a derivative the points show f and the answer is f', so the integral of the candidate plus a free offset is compared with the points. For a curve F = 0 it is F/|∇F|, with the first coefficient fixed at 1.
4. The structure with the smallest J is returned. Here p is the share of the structure among the training records, κ = 3, λ = 1, and the misfit is bounded below by 10⁻¹² instead of 10⁻⁹. These constants were chosen on 300 new laws from the old generators, which are not scored: the best rule of the grid recovers <!--claim released.tuning.closed_list.recovered-->1,166 of 1,200<!--/claim--> cases (300 laws, four corpora) and the worst <!--claim released.tuning.closed_list.worst_rule-->1,106<!--/claim-->.

The method sees the points and the type of the record, as `model_selected` does. It does not see the image or the true law, and needs no checkpoint. Variants:

| Variant | Difference | Purpose |
|---|---|---|
| `closed_list_token_only` | receives the task token instead of the type | same information as the first hypothesis of the network; it differs only for v0 and v1, where functions and derivatives share a token |
| `closed_list_network_rule` | bound 10⁻⁹, the rule of `model_selected` | shows how much the tuning of the list matters |
| `closed_list_constants` | adds a prior on the constants: most of the training constants have two decimals | separates a sine from a shifted cosine. Exploratory, added after the scores had been seen |
| `nearest_of_all` | nearest neighbour over all training records instead of 20,000 | stronger form of the nearest neighbour |

**Stronger lists for trajectories** (`trajectory_list.py`). `training_structures_ic` leaves two things out. It does not know how often a structure occurs in training or which constants it has there, both of which a trained network has seen. And its regression of ½p² on functions of the measured q is biased when q has noise. The variants add one or both:

| Variant | Fit | Knowledge of the training part |
|---|---|---|
| `list_prior` | energy regression, as in the registered list | share of each structure; distribution of its constants |
| `list_trajectory` | trajectory: q(0), p(0) and the constants of V are fitted to q(t) and p(t) | the structures only |
| `list_trajectory_prior` (named as the primary variant before it was tuned) | trajectory | shares and constants |
| `terms_trajectory_prior` | trajectory | combinations of up to three training terms; distribution of the constant of each term |

They choose the smallest

$$J = D + \kappa P - 2\lambda\ln s.$$

D is the misfit part of the criterion, for the trajectory fit -2 ln of the likelihood under independent Gaussian noise of unknown size. s is the share of the structure among the training trajectories. With a prior, P is -2 ln of the integral of likelihood times prior over the constants, divided by the largest likelihood (Laplace approximation); the prior is a kernel density of the training constants. κ and λ were chosen on 300 validation trajectories. The lists do not receive the noise level or the system of a record. Field equations keep the answer of the registered lists. The trajectory fit uses the integrator and step of the generator; with a less accurate integrator many records without noise are lost. **These lists were written after the test scores of the registered run had been seen. They are exploratory and change no gate.**

**Distance from training** (`split_audit.py`). For every scored record: whether its target or its points occur in training, the largest relative difference of its constants to those of the closest training record with the same skeleton, and the answer of the nearest of all training records.

#### External programs

`external_baselines.py` runs PySINDy 2.1.0 and Operon (pyoperon 0.6.2), both under the MIT licence, on the records of the registered run. **The comparison is exploratory:** the test records had been scored before it was planned, and no gate depends on it. The versions are pinned in `research-ai/requirements-external.txt`; nothing else in the repository needs them.

*Input.* The points and the image, never the law, the system or the noise level. Fields pass through the reconstruction that `sparse_regression` uses.

*What the libraries know:*

| Tool, records | Regression | Terms | Knowledge that this adds |
|---|---|---|---|
| PySINDy, fields | weak form (`WeakPDELibrary`) for u_t or u_tt | u, u², u³, u_x, u_xx, u_xxx, u u_x, and u_t for equations of second order; a second library has all products of u, u², u³ with the derivatives | the terms of the internal library |
| PySINDy, trajectories | dp/dt on functions of q (differences, or weak form on a spline through the points); as a variant the energy relation ½p² = E - V(q) | potentials q, q², q³, q⁴, cos q, sin q and, if q keeps its sign, 1/q and 1/q² | the energy is ½p² + V(q); sine and cosine have frequency 1 |
| Operon, trajectories | the energy relation | + - × / square sin cos; some runs receive cos q, sin q and 1/q as inputs | the energy is ½p² + V(q); in the runs with these inputs also the frequency 1 |
| Operon, functions and derivatives | y on x; a derivative is taken of the fitted function | + - × / square sin cos exp log sqrt abs | the functions of the generators |

The internal regressions have the same knowledge of terms and energy, and at most three terms for fields and two for potentials, a limit that the tools do not have. No tool is told which structures, shares or constants occur in training. The network and the lists of training structures know the structures, the network and the lists with frequencies also the shares and constants.

*Choice of a law.* Settings with the tool's own rule use one threshold or penalty for all records, or for Operon its description length, BIC or AIC. For PySINDy the adapter then decides between first and second order in time as `sparse_regression` does. In the other settings the tool proposes structures and the smallest J with λ = 0 and the misfit of the tool selects one. For trajectories the misfit can be the error of the law integrated from every measured point over the next 2, 4 or 8 points. This ranking uses the times of the points. The registered regressions and lists and the selection among the candidates of the network do not use them, the post hoc lists with a trajectory fit do.

*Tuning.* All settings and κ were chosen on the validation records of the internal rules (60 per type: 540 fields, 300 trajectories, 60 functions, 60 derivatives) by the number of recovered laws, among libraries that contain every term of the training part and of the internal library. The chosen settings recover there:

| Records | PySINDy, chosen | own rule | Operon, chosen | own rule |
|---|---|---|---|---|
| fields | <!--claim external.validation.pysindy.fields-->533/540<!--/claim--> | <!--claim external.validation.pysindy_own_rule.fields-->524/540<!--/claim--> | – | – |
| trajectories | <!--claim external.validation.pysindy.trajectories-->243/300<!--/claim--> | <!--claim external.validation.pysindy_own_rule.trajectories-->160/300<!--/claim--> | <!--claim external.validation.operon.trajectories-->242/300<!--/claim--> | <!--claim external.validation.operon_own_rule.trajectories-->155/300<!--/claim--> |
| functions | – | – | <!--claim external.validation.operon.functions-->58/60<!--/claim--> | <!--claim external.validation.operon_own_rule.functions-->58/60<!--/claim--> |
| derivatives, sine and shifted cosine taken as one | – | – | <!--claim external.validation.operon.derivatives-->60/60<!--/claim--> | <!--claim external.validation.operon_own_rule.derivatives-->58/60<!--/claim--> |

With the energy relation PySINDy recovers <!--claim external.validation.pysindy_energy.trajectories-->237/300<!--/claim--> trajectories. The chosen settings are backward elimination (`SSR`) with κ = 12 for fields; thresholded least squares (`STLSQ`) on the weak form with a prediction over 8 points and κ = 3 for trajectories; and for Operon a population of 500 over 60 generations with the same prediction and κ = 8. The complete grid, the list of settings tried without gain and the planned comparisons are in `benchmarks/external_tools/protocol.json`. This file was committed before the tools scored a test record, and the scoring stops if the code has changed since.

*Translation* (`external_laws.py`). Answers are rewritten by identities, such as sin² u = (1 - cos 2u)/2, into the normal form of section 14.5. Two rules are roundings: a phase within 10⁻³ of a multiple of π/2, and terms below 10⁻⁴ standard deviations of the data. Then the common refit follows. The constants as the tool wrote them are scored beside it. A missing or untranslatable answer counts as a failure. For functions and derivatives a second mark takes a cos(bx + c) and a sin(bx + c) as one structure, for all methods alike.

*Diagnoses* (`external_diagnosis.py` and the part `post_hoc` of the result file) were written after the test counts were known. They give the causes of misses, the marks with own constants for the internal methods, answers that are the true law in another notation, and the result of PySINDy on fields interpolated to half the grid spacing. They replace no count.

Not run: PySR, whose Julia packages could not be downloaded; the optimizer MIOSR of PySINDy, which needs the solver Gurobi; Operon on fields, because it has no weak form; both tools on implicit curves, for which F = 0 is a trivial answer; PySINDy on functions and derivatives, because its answer is linear in a fixed library.

**Two benchmarks without a network.** `eval_closed_loop.py` (24 problems) and `feynman_bench.py` (30 formulas) start from the *true* structure with constants moved by 25 % and refit them. They test the least-squares step. They recover <!--claim refinement.sr_set.recovered-->24/24<!--/claim--> and <!--claim refinement.feynman.clean.recovered-->30/30<!--/claim-->; no structure is searched. `feynman_bench.py --mode search` searches structures by enumeration with a description length criterion and finds <!--claim search.feynman.clean.found-->28/30<!--/claim--> formulas from clean data and <!--claim search.feynman.noisy.found-->25/30<!--/claim--> with 1 % noise. Its family of candidates was designed with these formulas in view. None of these results is comparable with published AI Feynman or SRBench rates.

### 14.8 What was measured

**CPU reference model**, first hypothesis of the token beam of width 3, all noise levels, at most 40 records per type (`scripts/reproduce_paper.sh --with-models`). Sparse regression applies to physics records only. Nearest neighbour and constant guess are omitted in the last two tiers: they can only return training structures and recover nothing there.

| Tier | Method | Exact | Recovered |
|---|---|---|---|
| Unseen constants | network | <!--claim cpu_model.unseen_constants.model.exact-->0/600<!--/claim--> | <!--claim cpu_model.unseen_constants.model.recovered-->447/600<!--/claim--> |
| | nearest neighbour | <!--claim cpu_model.unseen_constants.nearest_neighbour.exact-->0/600<!--/claim--> | <!--claim cpu_model.unseen_constants.nearest_neighbour.recovered-->372/600<!--/claim--> |
| | constant guess | <!--claim cpu_model.unseen_constants.constant_guess.exact-->0/600<!--/claim--> | <!--claim cpu_model.unseen_constants.constant_guess.recovered-->121/600<!--/claim--> |
| | sparse regression | <!--claim cpu_model.unseen_constants.sparse_regression.exact-->55/480<!--/claim--> | <!--claim cpu_model.unseen_constants.sparse_regression.recovered-->429/480<!--/claim--> |
| Unseen skeleton | network | <!--claim cpu_model.unseen_skeleton.model.exact-->0/200<!--/claim--> | <!--claim cpu_model.unseen_skeleton.model.recovered-->0/200<!--/claim--> |
| | sparse regression | <!--claim cpu_model.unseen_skeleton.sparse_regression.exact-->10/80<!--/claim--> | <!--claim cpu_model.unseen_skeleton.sparse_regression.recovered-->52/80<!--/claim--> |
| Unseen family | network | <!--claim cpu_model.unseen_family.model.exact-->0/160<!--/claim--> | <!--claim cpu_model.unseen_family.model.recovered-->0/160<!--/claim--> |
| | sparse regression | <!--claim cpu_model.unseen_family.sparse_regression.exact-->8/80<!--/claim--> | <!--claim cpu_model.unseen_family.sparse_regression.recovered-->72/80<!--/claim--> |

- Accurate constants come from least squares after decoding, not from the network.
- With `model_selected`, recovery on unseen constants rises to <!--claim cpu_ref.small.constants.selected.all-->560 of 600<!--/claim--> for the run described in the model cards. On known physical structures the closed list without a network does as well: <!--claim cpu_ref.small.constants.closed_list.physics-->461<!--/claim--> against <!--claim cpu_ref.small.constants.selected.physics-->459 of 480<!--/claim-->, exact McNemar p = <!--claim cpu_ref.small.constants.selected_vs_closed_list.physics.p-->0.63<!--/claim-->. **This small network therefore adds nothing measurable to a list of the known structures.** Source: [`MODEL_CARDS.md`](../research-ai/MODEL_CARDS.md).
- No withheld physical structure was written as first hypothesis in four training runs. `model_recombined` recovers <!--claim cpu_ref.small.structures.recombined.physics-->27<!--/claim-->, <!--claim cpu_ref.seed2027.structures.recombined.physics-->28<!--/claim-->, <!--claim cpu_ref.composite.structures.recombined.physics-->48<!--/claim--> and <!--claim cpu_ref.composite_repeat.structures.recombined.physics-->60<!--/claim--> of the 80 records with withheld physical structures, against <!--claim cpu_ref.small.structures.library.physics-->54<!--/claim--> for regression over the library without a network. With rules tuned on their own validation records, the two runs with composite laws reach <!--claim cpu_ref.composite.own_rules.structures.recombined.physics-->64<!--/claim-->; that comparison is exploratory.
- The closed list recovers <!--claim cpu_ref.composite.structures.closed_list.composite_laws-->1 of 80<!--/claim--> composite laws of withheld structure. This is not a leak: no training record has that structure. The law ½p² + 0.4341 q⁴, without noise, is a special case of the training structure p² + a q³ + b q⁴. The fit gives a ≈ −8·10⁻⁷, which is written as 0 (section 14.1), and the normal form drops the term.

**Released models.** The physics-45m report covers 66 records, of which <!--claim baseline45m.in_training-->55/66<!--/claim--> belong to the training split. On these 66 records:

| Method | Token overlap | Exact |
|---|---|---|
| physics-45m | <!--claim physics46m.overlap-->86.9%<!--/claim--> | 3 of 66 (<!--claim physics46m.exact_rate-->4.5%<!--/claim-->) |
| nearest neighbour | <!--claim baseline45m.overall_66.nearest_neighbour.overlap-->78.9%<!--/claim--> | <!--claim baseline45m.overall_66.nearest_neighbour.exact-->13/66<!--/claim--> |
| one constant answer per system | <!--claim baseline45m.overall_66.constant_guess_per_system.overlap-->64.5%<!--/claim--> | <!--claim baseline45m.overall_66.constant_guess_per_system.exact-->0/66<!--/claim--> |

Token overlap counts the given start tokens and rewards the common skeleton. Averaged over the six physical systems it is <!--claim physics46m.physical_systems.overlap-->87.9%<!--/claim--> for the model, <!--claim baseline45m.physical_systems.constant_guess_per_system.overlap-->85.1%<!--/claim--> for the constant answer and <!--claim baseline45m.physical_systems.nearest_neighbour.overlap-->86.4%<!--/claim--> for the nearest neighbour, and no law of the 48 physics records is exact.

These records do not support a statement about generalisation. The **held-out scores** were computed on 27 December 2026 with `research-ai/notebooks/09_rescore_released_checkpoints.ipynb`. The corpora were regenerated or read from the vault and compared with published records, the random split was repeated, and at most 100 validation records per type were scored whose target does not occur in training. Laws recovered:

| Method | v0 | v1 | v2 | physics-45m |
|---|---|---|---|---|
| network, first hypothesis | <!--claim released.v0.unseen.model.overall.recovered-->465/543<!--/claim--> | <!--claim released.v1.unseen.model.overall.recovered-->580/600<!--/claim--> | <!--claim released.v2.unseen.model.overall.recovered-->580/600<!--/claim--> | <!--claim released.physics-45m.unseen.model.overall.recovered-->567/588<!--/claim--> |
| network, `model_selected` | <!--claim released.v0.unseen.model_selected.overall.recovered-->514/543<!--/claim--> | <!--claim released.v1.unseen.model_selected.overall.recovered-->585/600<!--/claim--> | <!--claim released.v2.unseen.model_selected.overall.recovered-->585/600<!--/claim--> | <!--claim released.physics-45m.unseen.model_selected.overall.recovered-->580/588<!--/claim--> |
| `closed_list` | <!--claim released.v0.unseen.closed_list.overall.recovered-->532/543<!--/claim--> | <!--claim released.v1.unseen.closed_list.overall.recovered-->577/600<!--/claim--> | <!--claim released.v2.unseen.closed_list.overall.recovered-->584/600<!--/claim--> | <!--claim released.physics-45m.unseen.closed_list.overall.recovered-->572/588<!--/claim--> |
| `nearest_of_all` | <!--claim released.v0.unseen.nearest_of_all.overall.recovered-->427/543<!--/claim--> | <!--claim released.v1.unseen.nearest_of_all.overall.recovered-->522/600<!--/claim--> | <!--claim released.v2.unseen.nearest_of_all.overall.recovered-->536/600<!--/claim--> | <!--claim released.physics-45m.unseen.nearest_of_all.overall.recovered-->506/588<!--/claim--> |

- The columns belong to different corpora and are not a ranking.
- v0 is worse than the closed list. The totals of the other models do not differ significantly from it. All structures of these records occur in training.
- An additional measure, *same law*, counts a refitted function or derivative as right if it reaches R² ≥ 0.999 against the true one, whatever its skeleton. It is needed because a sine and a shifted cosine are one function with two skeletons. It also accepts a different law that is numerically close to the true one on the interval of the record. By this measure `model_selected` is never ahead of the closed list by more than one record.
- Heat, wave and Burgers records have only the exact and the skeleton score. A refit is impossible without the time axis, and for wave and most heat records the input does not determine the coefficient.

Tables by type and the paired tests are in [RESULTS.md](RESULTS.md#released-models).

**Registered run on corrected data.** `prereg.py` holds seven gates, G1 to G7, that are written with the data, the decoding and the methods for comparison to a file with a checksum before the training, and are judged once from the rows of the evaluation. Notebook 10 did this on 27 December 2026 for `implicate_v3_physics_identifiable`.

| Gate | Condition | Result |
|---|---|---|
| G1 | `model_selected` recovers at least 85 % of the trajectories at 1 % noise | met: <!--claim v3.gate.g1.count-->194/212<!--/claim--> |
| G2 | the same for 80 % of the field equations | met: <!--claim v3.gate.g2.count-->386/388<!--/claim--> |
| G3 | more records than `nearest_neighbour`, all types | met: <!--claim v3.gate.g3.count-->2,867<!--/claim--> against <!--claim v3.gate.g3.versus-->1,704/3,040<!--/claim--> |
| G4 | names more than 5 % of the withheld structures (lower bound of the interval) | **not met**: <!--claim v3.gate.g4.count-->48/1,400<!--/claim--> |
| G5 | `model_recombined` better than `sparse_regression_ic`, known structures | met: <!--claim v3.gate.g5.count-->2,232<!--/claim--> against <!--claim v3.gate.g5.versus-->2,018/2,440<!--/claim--> |
| G6 | `model_selected` better than `training_structures_ic`, known structures | met: <!--claim v3.gate.g6.count-->2,297<!--/claim--> against <!--claim v3.gate.g6.versus-->2,166/2,440<!--/claim--> |
| G7 | `model_recombined` better than `training_terms_ic`, unseen structures | **not met**: <!--claim v3.gate.g7.count-->427<!--/claim--> against <!--claim v3.gate.g7.versus-->626/800<!--/claim--> |

G3 and G5 to G7 use the exact McNemar test at the level 0.05. As the registration prescribes for a missed G4 and G7, the model is described as a classifier over known structures with regression of the constants, and the results of `model_recombined` on unseen structures are credited to the regression.

Post hoc, no such lead was found over a list that uses the training frequencies: `list_prior` recovers <!--claim v3.known.list_prior.physics.recovered-->2,300/2,440<!--/claim--> and `list_trajectory_prior` <!--claim v3.known.list_trajectory_prior.physics.recovered-->2,311/2,440<!--/claim-->. The lead over the registered list exists on noisy trajectories only. On field equations and on trajectories without noise there is none. Tables by system and noise are in [RESULTS.md](RESULTS.md#registered-run-on-identifiable-data).

An exploratory comparison with PySINDy and Operon on the same records is in [RESULTS.md](RESULTS.md#comparison-with-pysindy-and-operon). On known structures PySINDy recovers <!--claim external.primary.pysindy-->2,207/2,440<!--/claim--> physical laws, the network <!--claim external.primary.model_selected-->2,297/2,440<!--/claim-->; on new structures PySINDy recovers <!--claim external.new_structure.pysindy.physics.recovered-->691/800<!--/claim-->, regression over the training terms <!--claim v3.new_structure.training_terms_ic.physics.recovered-->626/800<!--/claim-->.

**Goal of the roadmap not met.** At least 85 % of the ordinary and 80 % of the partial differential equations with *exact* recovery at 1 % noise (issue 14): not met by any measured checkpoint. G1 and G2 carry the same percentages but count laws after refitting. Before refitting, `model_selected` of the registered run is exact for <!--claim v3.known.model_selected.noise_0_01.exact-->0/600<!--/claim--> physics records at 1 % noise, and the fit of the true structure for <!--claim v3.known.true_structure_fit.noise_0_01.exact-->14/600<!--/claim-->. After refitting the constants, the CPU reference model recovers all <!--claim cpu_ref.small.constants.selected.noise_1pct-->120<!--/claim--> physics records at 1 % noise with known structures, and so does the closed list without a network; this is not credited to the network.

### 14.9 Hybrid method

Files: `hybrid.py` (reference), `hybrid_state.py` (training), `hybrid_eval.py` (development, tuning, gates), `decode_hypotheses.py` (part of the network), `hybrid_records.py` and `hybrid_protocol.py` (new test), `hybrid_notice.py` (check of the warnings), [`engines/implicate-laws`](../engines/implicate-laws) (C++).

The lists of section 14.7 and the network answer the same question: which structure, with which constants. The hybrid method puts both into one ranking. Statistics of the training corpora give a prior and start values, least squares gives the constants, and a proposer such as the network can add structures and probability. **It has not been tested.** The counts below are those of validation records.

**Candidates.** Training structures; all combinations of at most three terms that occur in training; combinations of a wider library; structures that a proposer names. Combinations have at most three constants inside functions, and those of the wider library for functions at most two terms and a constant. The wider library has the potentials 1/q, 1/q² and sin q, the field terms u_xxx, u_xxxx, u²u_x and a constant, 27 terms for functions and their derivatives, and 16 for curves. It was written by hand with the generators in view and contains the terms of the withheld families. A solved record of these families therefore shows that the search works and not that the library is complete.

**Criterion.** The smallest

$$J = D + \kappa P - 2\lambda\ln\pi$$

is first, with

| Records | Fit | D | P |
|---|---|---|---|
| trajectories | q(0), p(0) and the constants of V, by integrating q' = p, p' = -V'(q) with the scheme of Yoshida between the measured times, equal or not | n ln v for q and for p | -2 ln of the integral of likelihood times prior over the constants, divided by the largest likelihood |
| fields | weak form of section 14.4 | 81 ln of the unexplained fraction | k ln 81 |
| functions, derivatives, curves, measured pairs | nonlinear least squares | n ln v, or χ² if uncertainties are given | k ln n |

v is the mean squared residual, bounded by the rounding of the data, and k the number of free constants. For functions the outermost coefficients are solved by linear least squares inside the search for the others (variable projection, Golub and Pereyra 1973), from up to 64 starts, of which the 6 best are refined by the Levenberg-Marquardt method.

**Prior.** The probability of a structure backs off from its training share to combinations:

$$\pi_0 = (1-e)\,s + \frac{0.9\,e}{N_1} + \frac{0.1\,e}{N_2},\qquad \pi = (1-w)\,\pi_0 + w\,q.$$

s is the share among the training records, the second term belongs to the N₁ combinations of training terms, the third to the N₂ other structures of the library. q is the sum of the probabilities that the proposer gives to the structure. As a mixture, π limits the damage: with w = 1/2 a useless proposer costs every other structure 2λ ln 2 in J and does not change their order.

In a structure without training records each constant follows the training distribution of its term, or with probability 0.1 that of all terms together, because a term can have a sign or size there that it never has in training.

**Last decimals.** Most constants in the training part of the mathematics corpus have two decimals. For functions, derivatives and curves J contains -2 ln of the training share of such constants at each place if the data fix the constant to better than 0.005. This separates a sine from a shifted cosine. It is knowledge about the generator and is not used for measured pairs.

**Free numbers.** κ, λ and e are chosen per kind of record on development records, new draws of the generators with an own seed whose targets occur in none of the earlier records. The rule of this choice was committed before ([selection_rule.json](../benchmarks/hybrid/selection_rule.json)): most recovered laws, added over two runs, one with all training structures and one with the own structure of each record left out; at most 1 % of the known records may be lost for it. w is 1/2, because no hypotheses of the network were available; the rule for its choice is written down and has 0 among the values.

| Records | κ | λ | e | Development records: known | own structure withheld |
|---|---|---|---|---|---|
| trajectories | 1 | 0.5 | 0.4 | <!--claim hybrid.development.trajectory.known-->289/300<!--/claim--> | <!--claim hybrid.development.trajectory.withheld-->219/300<!--/claim--> |
| fields | 5 | 1 | 0.2 | <!--claim hybrid.development.field.known-->539/540<!--/claim--> | <!--claim hybrid.development.field.withheld-->538/540<!--/claim--> |
| functions | 5 | 1 | 0.05 | <!--claim hybrid.development.function.known-->60/60<!--/claim--> | <!--claim hybrid.development.function.withheld-->60/60<!--/claim--> |
| derivatives | 2 | 1 | 0.05 | <!--claim hybrid.development.derivative.known-->57/60<!--/claim--> | <!--claim hybrid.development.derivative.withheld-->20/60<!--/claim--> |
| curves | 8 | 1 | 0.05 | <!--claim hybrid.development.curve.known-->60/60<!--/claim--> | <!--claim hybrid.development.curve.withheld-->56/60<!--/claim--> |
| measured pairs | 8 | 1 | 0.05 | right law first: <!--claim hybrid.development.measured.first-->233/240<!--/claim--> | –  |

**Measured pairs.** Pairs (x, y) in any units, order and spacing are scaled to the range of the corpora, fitted, and fitted again in their own units; the constants refer to these. Uncertainties of y are weights. If all x lie far from zero, as years do, the laws are written in x minus the mean. No prior on constants is used. A constant y is one of the laws. A divisor that changes its sign between two points or comes close to zero is refused, because a pole beside a single point fits any value there. So a law with a pole inside the measured range is not found, except 1/x and 1/x². Limits:

- 5 to 100,000 points. Of more than 500 points an even choice of 500 in the order of x is used to compare the structures, and the last fit takes all points. A wave with more than about 250 periods is therefore not found.
- Without uncertainties, deviations below about 2 millionths of the largest |y| count as rounding, as in the corpora. A small change on top of a large constant can be lost; subtract the constant first.
- The range of x and the largest |x|, |y| and uncertainty have to lie between 10⁻⁶⁰ and 10⁶⁰.
- Laws that agree at the points and half-way between them to 10⁻⁶ of the largest |y| are listed once.

**What the result says about itself.** Every law comes with J, its misfit, its constants, the share of the variation that it explains, and, with uncertainties, χ² per degree of freedom. The share is 1 - Σ(y - f)²/Σ(y - ȳ)² for pairs and functions, 1 minus the unexplained fraction for fields, and for trajectories the smaller one of q and p, where p is compared with rest. A flag `described` says whether the first law describes the data; an application must not present the law as a result if it does not. A notice in plain sentences names, the gravest first:

- *the first law does not describe the data*: with uncertainties, if χ² is larger than chance explains; for points of the corpora, if the deviations exceed the rounding; for trajectories and fields, if less than 90 % are explained. A trajectory in milliseconds, or with p = mv, or with friction, is not of the form p²/2 + V(q) and is reported in this way;
- *the deviations follow a pattern*: if neighbouring deviations are correlated;
- *no clear dependence on x*, if the constant is first, or an explained share below 90 %, which with strong noise is no fault of the law;
- *one point decides*: if a law without its worst point is better than every law with all points. The point then counts as drawn evenly from the range of y, at the price 2 ln(range) + 2 ln n. This needs 10 points or more. The notice names the point and the engine returns the law without it. The data are not changed, and two wrong points are not looked for;
- *few points*: up to 10 points, or less than 3 for each constant, unless a law with n ≥ 2k + 2 fits them exactly;
- *laws that are not separated*: laws whose J lies within 6 of the best.

The limits are a deviate of 3.3 of the normal distribution for χ² (approximation of Wilson and Hilferty) and for the correlation, about one false alarm in 2,000 for right laws with independent normal noise. The numbers 6, 90 % and 10 were set by hand. J is not calibrated as a probability.

**What an application needs to draw a law.** `cartesian_laws_signs` gives the conditions above as bits, each for itself, while the notice names only the gravest of some. For measured pairs `cartesian_laws_text` writes a law with constants and offset that read back to the same double-precision numbers, and with the places {0}, {1} and so on for its constants. The text that is shown has six digits, or as many as it needs so that no point of the curve moves by more than a tenth of the misfit or 10⁻⁵ of the range of y: for times near 1.7·10⁹ the older text says `x - 1.7e+09`, which is another function. `cartesian_laws_residuals` gives y - f(x) at every point, divided by its uncertainty if there is one. These functions read a finished result and choose nothing. The tests of the application read every law of four searches with the formula reader of Abscissa, over 800 structures, and the root mean square of y - f(x) computed from the formula that was read equals the misfit of the fit to 10⁻⁹ of the largest |y|.

On the validation records the flag is set for every first law, right or wrong; the wrong ones fit their data as well. How often the notice is right was counted on synthetic pairs with a seed of their own, for laws of the library (`hybrid_notice.py`, `hybrid_notices.json`). Other laws than the true one often fit as well, so *another first* does not mean that the law is far from the data.

| 120 synthetic sets each | True structure first | Another first, no notice | True one first, with a notice |
|---|---|---|---|
| 6 points, noise 1 % | <!--claim hybrid.notice.noise01.n6.right-->76/120<!--/claim--> | <!--claim hybrid.notice.noise01.n6.wrong_silent-->0/120<!--/claim--> | <!--claim hybrid.notice.noise01.n6.right_noted-->76/120<!--/claim--> |
| 6 points, noise 5 % | <!--claim hybrid.notice.noise05.n6.right-->37/120<!--/claim--> | <!--claim hybrid.notice.noise05.n6.wrong_silent-->0/120<!--/claim--> | <!--claim hybrid.notice.noise05.n6.right_noted-->37/120<!--/claim--> |
| 8 points, noise 1 % | <!--claim hybrid.notice.noise01.n8.right-->102/120<!--/claim--> | <!--claim hybrid.notice.noise01.n8.wrong_silent-->0/120<!--/claim--> | <!--claim hybrid.notice.noise01.n8.right_noted-->102/120<!--/claim--> |
| 8 points, noise 5 % | <!--claim hybrid.notice.noise05.n8.right-->54/120<!--/claim--> | <!--claim hybrid.notice.noise05.n8.wrong_silent-->0/120<!--/claim--> | <!--claim hybrid.notice.noise05.n8.right_noted-->54/120<!--/claim--> |
| 10 points, noise 1 % | <!--claim hybrid.notice.noise01.n10.right-->106/120<!--/claim--> | <!--claim hybrid.notice.noise01.n10.wrong_silent-->0/120<!--/claim--> | <!--claim hybrid.notice.noise01.n10.right_noted-->106/120<!--/claim--> |
| 10 points, noise 5 % | <!--claim hybrid.notice.noise05.n10.right-->71/120<!--/claim--> | <!--claim hybrid.notice.noise05.n10.wrong_silent-->0/120<!--/claim--> | <!--claim hybrid.notice.noise05.n10.right_noted-->71/120<!--/claim--> |
| 12 points, noise 1 % | <!--claim hybrid.notice.noise01.n12.right-->111/120<!--/claim--> | <!--claim hybrid.notice.noise01.n12.wrong_silent-->5/120<!--/claim--> | <!--claim hybrid.notice.noise01.n12.right_noted-->8/120<!--/claim--> |
| 12 points, noise 5 % | <!--claim hybrid.notice.noise05.n12.right-->77/120<!--/claim--> | <!--claim hybrid.notice.noise05.n12.wrong_silent-->13/120<!--/claim--> | <!--claim hybrid.notice.noise05.n12.right_noted-->17/120<!--/claim--> |
| 20 points, noise 1 % | <!--claim hybrid.notice.noise01.n20.right-->115/120<!--/claim--> | <!--claim hybrid.notice.noise01.n20.wrong_silent-->2/120<!--/claim--> | <!--claim hybrid.notice.noise01.n20.right_noted-->6/120<!--/claim--> |
| 20 points, noise 5 % | <!--claim hybrid.notice.noise05.n20.right-->87/120<!--/claim--> | <!--claim hybrid.notice.noise05.n20.wrong_silent-->10/120<!--/claim--> | <!--claim hybrid.notice.noise05.n20.right_noted-->15/120<!--/claim--> |
| 35 points, noise 1 % | <!--claim hybrid.notice.noise01.n35.right-->118/120<!--/claim--> | <!--claim hybrid.notice.noise01.n35.wrong_silent-->0/120<!--/claim--> | <!--claim hybrid.notice.noise01.n35.right_noted-->1/120<!--/claim--> |
| 35 points, noise 5 % | <!--claim hybrid.notice.noise05.n35.right-->93/120<!--/claim--> | <!--claim hybrid.notice.noise05.n35.wrong_silent-->13/120<!--/claim--> | <!--claim hybrid.notice.noise05.n35.right_noted-->6/120<!--/claim--> |

| One wrong point, 120 synthetic sets each | Another structure first, no notice | The point is named | and without it the true structure is first |
|---|---|---|---|
| 12 points, shifted by 0.5 standard deviations of y | <!--claim hybrid.notice.point.n12.sd05.wrong_silent-->4/120<!--/claim--> | <!--claim hybrid.notice.point.n12.sd05.point_right-->109/120<!--/claim--> | <!--claim hybrid.notice.point.n12.sd05.law_right-->85/120<!--/claim--> |
| 12 points, shifted by 0.5 standard deviations of y, uncertainties given | <!--claim hybrid.notice.point.n12.sd05.sigma.wrong_silent-->1/120<!--/claim--> | <!--claim hybrid.notice.point.n12.sd05.sigma.point_right-->98/120<!--/claim--> | <!--claim hybrid.notice.point.n12.sd05.sigma.law_right-->60/120<!--/claim--> |
| 12 points, shifted by 2 standard deviations of y | <!--claim hybrid.notice.point.n12.sd2.wrong_silent-->0/120<!--/claim--> | <!--claim hybrid.notice.point.n12.sd2.point_right-->110/120<!--/claim--> | <!--claim hybrid.notice.point.n12.sd2.law_right-->75/120<!--/claim--> |
| 12 points, shifted by 2 standard deviations of y, uncertainties given | <!--claim hybrid.notice.point.n12.sd2.sigma.wrong_silent-->2/120<!--/claim--> | <!--claim hybrid.notice.point.n12.sd2.sigma.point_right-->93/120<!--/claim--> | <!--claim hybrid.notice.point.n12.sd2.sigma.law_right-->49/120<!--/claim--> |
| 25 points, shifted by 0.5 standard deviations of y | <!--claim hybrid.notice.point.n25.sd05.wrong_silent-->1/120<!--/claim--> | <!--claim hybrid.notice.point.n25.sd05.point_right-->119/120<!--/claim--> | <!--claim hybrid.notice.point.n25.sd05.law_right-->99/120<!--/claim--> |
| 25 points, shifted by 0.5 standard deviations of y, uncertainties given | <!--claim hybrid.notice.point.n25.sd05.sigma.wrong_silent-->1/120<!--/claim--> | <!--claim hybrid.notice.point.n25.sd05.sigma.point_right-->114/120<!--/claim--> | <!--claim hybrid.notice.point.n25.sd05.sigma.law_right-->82/120<!--/claim--> |
| 25 points, shifted by 2 standard deviations of y | <!--claim hybrid.notice.point.n25.sd2.wrong_silent-->1/120<!--/claim--> | <!--claim hybrid.notice.point.n25.sd2.point_right-->118/120<!--/claim--> | <!--claim hybrid.notice.point.n25.sd2.law_right-->95/120<!--/claim--> |
| 25 points, shifted by 2 standard deviations of y, uncertainties given | <!--claim hybrid.notice.point.n25.sd2.sigma.wrong_silent-->2/120<!--/claim--> | <!--claim hybrid.notice.point.n25.sd2.sigma.point_right-->109/120<!--/claim--> | <!--claim hybrid.notice.point.n25.sd2.sigma.law_right-->55/120<!--/claim--> |
| 50 points, shifted by 0.5 standard deviations of y | <!--claim hybrid.notice.point.n50.sd05.wrong_silent-->0/120<!--/claim--> | <!--claim hybrid.notice.point.n50.sd05.point_right-->119/120<!--/claim--> | <!--claim hybrid.notice.point.n50.sd05.law_right-->101/120<!--/claim--> |
| 50 points, shifted by 0.5 standard deviations of y, uncertainties given | <!--claim hybrid.notice.point.n50.sd05.sigma.wrong_silent-->0/120<!--/claim--> | <!--claim hybrid.notice.point.n50.sd05.sigma.point_right-->118/120<!--/claim--> | <!--claim hybrid.notice.point.n50.sd05.sigma.law_right-->106/120<!--/claim--> |
| 50 points, shifted by 2 standard deviations of y | <!--claim hybrid.notice.point.n50.sd2.wrong_silent-->2/120<!--/claim--> | <!--claim hybrid.notice.point.n50.sd2.point_right-->118/120<!--/claim--> | <!--claim hybrid.notice.point.n50.sd2.law_right-->104/120<!--/claim--> |
| 50 points, shifted by 2 standard deviations of y, uncertainties given | <!--claim hybrid.notice.point.n50.sd2.sigma.wrong_silent-->1/120<!--/claim--> | <!--claim hybrid.notice.point.n50.sd2.sigma.point_right-->113/120<!--/claim--> | <!--claim hybrid.notice.point.n50.sd2.sigma.law_right-->63/120<!--/claim--> |

| 120 synthetic sets each | The program says that the first law describes the data |
|---|---|
| sin(x²) tanh(x), 40 points: not in the list | <!--claim hybrid.notice.none.sin.described-->112/120<!--/claim--> |
| sin(x²) tanh(x), 40 points, uncertainties given: not in the list | <!--claim hybrid.notice.none.sin.sigma.described-->5/120<!--/claim--> |
| 1/(1 + 9 (x - 0.7)²), 40 points: not in the list | <!--claim hybrid.notice.none.peak.described-->4/120<!--/claim--> |
| 1/(1 + 9 (x - 0.7)²), 40 points, uncertainties given: not in the list | <!--claim hybrid.notice.none.peak.sigma.described-->1/120<!--/claim--> |
| &#124;&#124;x&#124; - 1&#124;, 40 points: not in the list | <!--claim hybrid.notice.none.triangle.described-->111/120<!--/claim--> |
| &#124;&#124;x&#124; - 1&#124;, 40 points, uncertainties given: not in the list | <!--claim hybrid.notice.none.triangle.sigma.described-->4/120<!--/claim--> |
| law of the list, uncertainties right | <!--claim hybrid.notice.sigma1.described-->120/120<!--/claim--> |
| law of the list, uncertainties 1.5 times too small | <!--claim hybrid.notice.sigma15.described-->52/120<!--/claim--> |
| law of the list, uncertainties 2 times too small | <!--claim hybrid.notice.sigma2.described-->5/120<!--/claim--> |

For constant data the constant is first in at least <!--claim hybrid.notice.constant.lowest.right-->119/120<!--/claim--> sets of each kind. What remains: with noise of 5 % another structure can be first without a notice. Without uncertainties a wrong law with small deviations and no clear pattern is often not recognized, as two of the three functions in the table show; with uncertainties nearly every one is. Give them where they are known. A deviance with n - k in the place of n, which weighs few points less, was tried on the sets of the tuning and dropped: it found no more right laws and left more wrong ones without a notice.

**C++ engine.** `engines/implicate-laws` has the same method behind a C interface: no external libraries, no threads, progress and cancellation between fits, and the same state file. Flag and notice are the same as in Python. It compiles to WebAssembly, where its test suite passes as well. On the validation records it puts the same law first as Python for <!--claim hybrid.native.trajectory.first_equal-->300/300<!--/claim--> trajectories, <!--claim hybrid.native.field.first_equal-->540/540<!--/claim--> fields, <!--claim hybrid.native.function.first_equal-->60/60<!--/claim--> functions, <!--claim hybrid.native.derivative.first_equal-->60/60<!--/claim--> derivatives, <!--claim hybrid.native.curve.first_equal-->60/60<!--/claim--> curves. It does not yet turn the token sequences of the network into structures; proposals are handed over as text by `hybrid.proposal_lines`. The state file has 0.2 MB.

**Validation.** Gates set before the tuning, on the validation records of the registered run, without a network:

| Records, recovered after the common refit | Count | At least | |
|---|---|---|---|
| fields, all structures known | <!--claim hybrid.gate.field-->535/540<!--/claim--> | 535 | met |
| trajectories, all structures known | <!--claim hybrid.gate.trajectory_known-->263/300<!--/claim--> | 262 | met |
| trajectories, own structure withheld | <!--claim hybrid.gate.trajectory_withheld-->200/300<!--/claim--> | 190 | met |

| Validation records | Known: common refit | Known: own constants | Own structure withheld: common refit | Own structure withheld: own constants |
|---|---|---|---|---|
| trajectories | <!--claim hybrid.validation.known.trajectory.recovered-->263/300<!--/claim--> | <!--claim hybrid.validation.known.trajectory.recovered_own-->293/300<!--/claim--> | <!--claim hybrid.validation.withheld.trajectory.recovered-->200/300<!--/claim--> | <!--claim hybrid.validation.withheld.trajectory.recovered_own-->209/300<!--/claim--> |
| fields | <!--claim hybrid.validation.known.field.recovered-->535/540<!--/claim--> | <!--claim hybrid.validation.known.field.recovered_own-->535/540<!--/claim--> | <!--claim hybrid.validation.withheld.field.recovered-->534/540<!--/claim--> | <!--claim hybrid.validation.withheld.field.recovered_own-->534/540<!--/claim--> |
| functions | <!--claim hybrid.validation.known.function.recovered-->60/60<!--/claim--> | <!--claim hybrid.validation.known.function.recovered_own-->60/60<!--/claim--> | <!--claim hybrid.validation.withheld.function.recovered-->60/60<!--/claim--> | <!--claim hybrid.validation.withheld.function.recovered_own-->60/60<!--/claim--> |
| derivatives | <!--claim hybrid.validation.known.derivative.recovered-->59/60<!--/claim--> | <!--claim hybrid.validation.known.derivative.recovered_own-->59/60<!--/claim--> | <!--claim hybrid.validation.withheld.derivative.recovered-->30/60<!--/claim--> | <!--claim hybrid.validation.withheld.derivative.recovered_own-->30/60<!--/claim--> |
| curves | <!--claim hybrid.validation.known.curve.recovered-->60/60<!--/claim--> | <!--claim hybrid.validation.known.curve.recovered_own-->60/60<!--/claim--> | <!--claim hybrid.validation.withheld.curve.recovered-->60/60<!--/claim--> | <!--claim hybrid.validation.withheld.curve.recovered_own-->56/60<!--/claim--> |

Earlier methods on the same records, common refit. The rules and settings of the first four had been chosen on these records:

| Method | trajectories | fields | functions | derivatives | curves |
|---|---|---|---|---|---|
| network, `model_selected` | <!--claim hybrid.validation.network.trajectory-->262/300<!--/claim--> | <!--claim hybrid.validation.network.field-->535/540<!--/claim--> | <!--claim hybrid.validation.network.function-->60/60<!--/claim--> | <!--claim hybrid.validation.network.derivative-->56/60<!--/claim--> | <!--claim hybrid.validation.network.curve-->60/60<!--/claim--> |
| registered list of training structures | <!--claim hybrid.validation.training_structures_ic.trajectory-->210/300<!--/claim--> | <!--claim hybrid.validation.training_structures_ic.field-->535/540<!--/claim--> | – | – | – |
| PySINDy, chosen setting | <!--claim hybrid.validation.pysindy.trajectory-->243/300<!--/claim--> | <!--claim hybrid.validation.pysindy.field-->533/540<!--/claim--> | – | – | – |
| Operon, chosen setting | <!--claim external.validation.operon.trajectories-->242/300<!--/claim--> | – | <!--claim external.validation.operon.functions-->58/60<!--/claim--> | <!--claim external.validation.operon.derivatives-->60/60<!--/claim--> up to the phase | – |
| `closed_list`, published rule | – | – | <!--claim hybrid.validation.closed_list.function-->60/60<!--/claim--> | <!--claim hybrid.validation.closed_list.derivative-->49/60<!--/claim--> | <!--claim hybrid.validation.closed_list.curve-->60/60<!--/claim--> |
| `closed_list_constants`, published rule | – | – | <!--claim hybrid.validation.closed_list_constants.function-->59/60<!--/claim--> | <!--claim hybrid.validation.closed_list_constants.derivative-->60/60<!--/claim--> | <!--claim hybrid.validation.closed_list_constants.curve-->60/60<!--/claim--> |

- The gate for fields is met without a margin and that for known trajectories with a margin of one record. The third was missed by the first version of the method, with 187 of 300, and met after a correction that the development records also asked for ([research log, entry 051](RESEARCH_LOG.md#entry-051-hybrid-method-trained-lists-with-a-slot-for-the-network)).
- The gates check the program. They were set after an earlier study had tried similar rules on these validation trajectories, so they say little about quality.
- *Own structure withheld* means that all records of this structure were removed from the training part before the state was built.
- In the columns with the own structure withheld the network has no counterpart: it has seen these structures.
- With the constants of the method more trajectories count than after the common refit, because this refit is the biased regression of ½p² on functions of the measured q ([RESULTS.md](RESULTS.md#comparison-with-pysindy-and-operon)). Both counts are reported from now on.
- `closed_list` and `closed_list_constants` are the methods of section 14.7 with their published rules, trained on the training part of this corpus.

**New test.** 3,140 new records with new seeds wait for a registered protocol ([fresh_records.json](../benchmarks/hybrid/fresh_records.json), [protocol_draft.json](../benchmarks/hybrid/protocol_draft.json)). None of their laws occurs in an earlier corpus.

- *Primary comparison.* The method with against without the network on the 2,040 records of known structure, the only ones that the network can know. By the validation counts the method alone misses about 26 of them, so the network can add at most about 1.3 percentage points, and at least 6 laws are needed for p < 0.05. The comparison can go either way. The 2 points that the project plan asks for cannot be reached by this estimate; they are computed as a secondary comparison and expected to fail.
- *Other methods.* The network alone, the lists that existed before (`training_structures_ic` and `closed_list_constants`), and, descriptive only, PySINDy and Operon with the settings of [their protocol](../benchmarks/external_tools/protocol.json). These two know nothing of the training corpora, and PySINDy has no u_xxxx, so the diffusion of fourth order is left out for it. The wider library of the hybrid method holds the terms of all withheld groups, which is an advantage over every other method there.
- *Answers.* `hybrid_protocol.py answer` writes, for one method, a first line with the checksums of inputs, state, hypotheses, weights of the network and code. Hypotheses of other weights, settings or inputs are refused.
- *Judgement.* `hybrid_protocol.py register` writes the protocol with the checksums of state and code and the weight of the proposals, and refuses a draft with open points. `judge` compares all of this with the files and with the first line of every answer. Before it reads a law it leaves a mark beside the records and one beside the protocol; with either of them it only repeats the same interrupted judgement. This prevents mistakes. It does not prevent somebody from deleting the marks or writing a false first line.
- *Records.* Inputs and answers are in separate folders, so that the inputs can be sent alone.

How the network's hypotheses are made on another machine is described in [HYBRID_GPU_STEP.md](../research-ai/HYBRID_GPU_STEP.md).

---

## 15. Native runtime

Files: `engines/implicate-rt/`, `research-ai/cartesian_ai/export_native.py`, `research-ai/tests/test_native_parity.py`.

The runtime implements both encoders, the decoder, the grammar mask, greedy decoding, and the token beam and the structure beam of [section 14.6](#146-decoding-and-selection), without external libraries.

- **Cache.** Keys and values of the self-attention are kept, and those of the cross-attention are computed once per input. A step costs time linear in the length instead of repeating the prefix.
- **INT8.** Each row of a weight matrix, embedding or position table is stored as q = round(127 x / max|x|) with its scale. The input of each matrix product is quantised in the same way per token; sums are 32-bit integers. Biases and normalisation parameters stay in single precision. Single-precision weights are released after quantisation.
- **Structure beam.** Follows the Python function: finished hypotheses first, then a stable sort by the sum of single-precision log-probabilities. The default length limit gives the budget of Python, max(4, L - 3) + 1 generated tokens with `<EOS>`, for every model with L = `max_seq_len` of at least 7. Python leaves the order of tokens with equal probability to PyTorch; the runtime takes the smaller token number.
- **Selection.** `criterion` and `choose` compute J of section 14.6. The caller supplies the misfit and the number of constants of each hypothesis, because the weak form, the regression and the normal form of laws exist in Python only.
- **Parity of the search.** `test_native_parity.py` trains a small model on heat, wave, trajectory and symbolic records and compares the lists of hypotheses and their scores. Rounding may decide between two candidates whose scores are nearly equal. The test measures the smallest margin that decided a list. If this margin exceeds twice the tolerance of a score, the lists must be identical. A list below it counts as undecided, and few such lists are allowed.
- **Threads.** Rows of large products are distributed over a pool. Results do not depend on the number of threads.
- **Image.** A model with an image encoder refuses input without an image.

**Parity with PyTorch**, single precision on both sides, for a model of 321,472 parameters trained for 800 steps, 1,000 inputs (`test_native_parity.py --measure`):

| | Single precision | INT8 |
|---|---|---|
| Largest logit difference | <!--claim runtime.parity.fp32-->1.1e-5<!--/claim--> | <!--claim runtime.parity.int8-->0.35<!--/claim--> |
| Same most probable token | 100% | <!--claim runtime.parity.int8_argmax-->99.49%<!--/claim--> |
| Equal greedy sequences | 60 of 60 | 55 of 60 |
| Equal beam-search sequences, width 3 | 20 of 20 | 17 of 20 |

- The gate of 10⁻³ is met in single precision and not in INT8. The INT8 deviation is caused by the quantisation itself.
- INT8 output is not reproducible to rounding error between compilers, because rounding to integers is discontinuous.
- On the four released models, with 1,000 inputs each, the largest difference is <!--claim released.v0.parity.fp32-->5.0 × 10⁻⁵<!--/claim-->, <!--claim released.v1.parity.fp32-->3.4 × 10⁻⁴<!--/claim-->, <!--claim released.v2.parity.fp32-->3.3 × 10⁻⁴<!--/claim--> and <!--claim released.physics-45m.parity.fp32-->1.1 × 10⁻⁴<!--/claim--> in single precision (v0, v1, v2, physics-45m), so the gate is met. In INT8 it is <!--claim released.v0.parity.int8-->0.76<!--/claim-->, <!--claim released.v1.parity.int8-->1.17<!--/claim-->, <!--claim released.v2.parity.int8-->2.41<!--/claim--> and <!--claim released.physics-45m.parity.int8-->1.11<!--/claim-->. Notebook 09 measured this on the processor of the Colab machine.
- Reports of the runtime published with v0.7.0 were made without the image encoder.
- CTest compares a small reference model with stored PyTorch values. The large comparison needs PyTorch.

---

## 16. Statistics

| Purpose | Method | File |
|---|---|---|
| Rate from k of n records | Wilson interval, 95 % | `research-ai/cartesian_ai/evaluate.py`, `scripts/check_claims.py` |
| Two methods on the same records | exact two-sided McNemar test on discordant pairs | `research-ai/cartesian_ai/prereg.py` |
| Median of errors | percentile bootstrap over records | `research-ai/cartesian_ai/evaluate.py` |
| Prover, rate of a method | Wilson interval, 95 %, with the number of theorems divided by the design effect of the theories | `research-ai/cartesian_ai/prover/stats.py` |
| Prover, difference of two methods | bootstrap over *theories*, 10,000 resamples, mean over the trainings; 97.5 % intervals against the five simple policies at the two primary budgets, otherwise 95 %. The exact McNemar test is reported beside it and decides no gate | `research-ai/cartesian_ai/prover/stats.py` |
| Observed order of convergence | log₂ of the ratio of errors on grids refined by 2 | C++ tests |

- Records come from one generator, so intervals describe this generator and no other data.
- One training run says little: two trainings of one configuration recovered <!--claim cpu_ref.composite.structures.recombined.physics-->48<!--/claim--> and <!--claim cpu_ref.composite_repeat.structures.recombined.physics-->60 of 80<!--/claim--> records ([`MODEL_CARDS.md`](../research-ai/MODEL_CARDS.md)).
- An analysis chosen after seeing test results is labelled exploratory.

---

## 17. Inductive prover (Phase 7)

Files: `research-ai/cartesian_ai/prover/`, `engines/axioma/Prover/`, `engines/axioma/ProofAudit.lean`, `benchmarks/prover_v1/`. The 22 differences from the specification, D1 to D22, are recorded with their reasons in `research-ai/cartesian_ai/prover/DEVIATIONS.md`.

**Domain.** Equations, some with one Boolean side condition, about structurally recursive first-order functions on Nat, Bool, lists of Nat and binary trees of Nat. Proofs use induction, case analysis, unfolding, and rewriting with definitions, hypotheses and given lemmas. This is not competition mathematics, not miniF2F and not general Lean proving.

**Question.** With the same actions, the same search and the same number of steps, does a small network trained from random weights prove more theorems about functions it has never seen than guidance without a network?

### 17.1 Logic

A theory has 2 to 5 generated functions, their defining equations, and up to 4 given lemmas. A goal has typed variables, hypotheses, induction hypotheses and an equation l = r.

| Action | Effect |
|---|---|
| `ind` | induction on a variable, optionally with all other variables generalised |
| `cas`, `split` | case distinction on a variable, or on a Boolean subterm |
| `rw` | one rewrite at one position with a definition, lemma, hypothesis or induction hypothesis, in either direction |
| `norm` | unfold definitions, innermost first, at most 64 steps |
| `cong` | equal constructors on both sides: compare the arguments |

Goals are closed by equality of both sides, by a hypothesis, or by a contradiction between constructors. At most 96 actions are listed per goal, at most 3 inductions are nested, and a branch has depth at most 24. The engine is the same for all methods; one executed action is one unit of budget.

### 17.2 Search

Best-first search in an AND/OR graph. The guidance gives a probability π(a) to each listed action a, and to each goal an estimate h of the remaining cost. An action costs c₀ - log π(a) + h before it is executed, and c₀ - log π(a) plus the cost of its new goals afterwards, with c₀ = 0.5. A goal costs 0 if it is proved or has not been scored yet, and otherwise the minimum over its actions. For `bfs` every action costs 1 and h = 0. The search follows the cheapest action from the root, enters the most expensive open goal at each executed action, and executes one new action. Equal goals are shared. Costs are integers in units of 1/1000, so a run is reproducible.

### 17.3 Role of Lean

The search runs in Python on a copy of the goal and is not trusted. When it closes a theorem, it writes a complete Lean script in which every intermediate goal is stated. The theorem counts as solved only if Lean accepts the script. There are two checks.

- *During the run* the proof server `axioma-prover` (`engines/axioma/Prover/Server.lean`) elaborates the script in memory. The server is fast but not trusted.
- *At the end* `prover_check.py` decides without the server. It refuses scripts that contain anything but the words of the renderer, compiles the others with stock Lean against statements generated from the registered theorems, replays all modules in the kernel with `leanchecker`, and runs `ProofAudit.lean`, which requires that each theorem has exactly the registered statement and uses only the three standard axioms. The programs that `lake check --paranoid` runs check a sample again.

An error in the Python code can lose a proof but cannot add one.

### 17.4 Corpus, split and tiers

Functions are drawn at random (single recursion, accumulators, simultaneous recursion) and rejected if they are constant, trivial or duplicates on fixed inputs. Conjectures come from terms with equal values on test inputs and are tested again on larger ones. A teacher search labels the training goals; every teacher proof is checked by Lean.

Functions are assigned to training, validation or test by a hash of their definition without names, before any proof search. A withheld function whose *behaviour* on fixed inputs occurs in training is dropped. An audit of the finished corpus counts violations of these rules, for theorems and for single training states, and the pipeline stops if a count is not 0. It stopped the first build of the registered corpus, before registration and before any training, because two training theorems were also items of tier `B_shape`. The rule that compares shapes of statements was then corrected (D22).

| Tier | Withheld from training | Size |
|---|---|---|
| `val_defs` (tuning only) | all functions | 100 theorems in 50 theories |
| `A_theorem` | the statement | 60 |
| `B_shape` | the shape of the statement | 60 |
| `C_defs` (primary) | all functions, in syntax and behaviour | 240 theorems in 120 theories |
| `D_tip` | 70 of the 86 IsaPlanner problems in the TIP collection, ported to lists and trees of Nat | 70 |
| `F_false` | conjectures with a stored counterexample; none may be proved | 50 |

The 70 external problems follow Johansson, Dixon and Bundy (2010) and the TIP collection (Claessen et al. 2015). Results on this port are not comparable with published ones, because the port and the limits differ.

### 17.5 Network and competitors

`InductionNet` is a transformer that reads definitions, lemmas, hypotheses and the goal in 99 tokens and scores the listed actions. Names of functions and variables are drawn at random for each example. The network is told which argument of a function its recursion follows, as `freq`, `freq_size` and `linear` are (D19); everything else about a function stands only in its equations. A second output estimates the size of the remaining proof. The CPU configuration has 1,146,376 parameters. Training starts from random weights and takes 3,000 steps of 64 states.

Whether the network uses an input is measured after each training by disturbing it on validation states ([result](RESULTS.md#inductive-prover)). The losses rise clearly without the goal, but only a little if the definitions are exchanged with those of another theorem. It must therefore not be said that the network understands the definitions.

| Group | Methods |
|---|---|
| Simple search policies | `uniform` (random order), `bfs` (breadth first), `freq` (how often a kind of action helped in training), `size` (goal size), `freq_size` (both) |
| Learned models | `linear` (linear model on hand-made features, fitted to at most 20,000 solved and 20,000 open states of the same training data), `neural` (the network, mean of three trainings) |
| Ablations of the network | without the size estimate, without sight of the goal (both with the weights of the first training), and with random weights |
| Lean automation | `simp`, `simp_all`, `grind`, `omega`, `decide`, and `ind_grind`, a script that combines induction and `grind` |

The first three groups use the same engine and the same search. The linear model is not a neural network, and it is not one of the five simple policies. Methods with a parameter are tuned on validation with the same effort: five values each, chosen by the theorems solved within 256 steps.

### 17.6 Registration and gates

In a first pilot corpus gate G2 failed: `freq_size` solved up to 81 % of the validation theorems. The generator was therefore changed before registration, from statements of at most 7 nodes per side to at most 9, for training and evaluation alike (entry D9 of `DEVIATIONS.md`).

Tiers, gates, budgets and seeds were written to `benchmarks/prover_v1/prereg.json`, committed (`c4fa9f6`) and pushed on 27 December 2026 at 08:31 UTC, before the network was trained. The test refuses to run if a hash differs, and each run on the test tiers is recorded in `test_runs.jsonl`. There was one.

Before the registration, and so without knowledge of any test result, the limit of the run was raised and the number of trainings set to three (D21).

| Gate | Condition | If it fails |
|---|---|---|
| G0 | every counted proof passes the final check, no false conjecture is proved, no audited step is rejected, at most 1 % of the closed searches are refused by Lean | the result is void |
| G1 | all counts of the leakage audit are 0 | the result is void |
| G2 | on validation `uniform` solves 5 to 60 % and `freq_size` at most 80 % | the generator is adjusted before registration |
| G3a, G3b (primary) | on `C_defs` at 64 (a) and 256 (b) steps, the lower bound of the difference to *each* of `uniform`, `bfs`, `freq`, `size`, `freq_size` is above 0 | no claim about fewer steps (a), more theorems (b) |
| G4 | better than the network without sight of the goal, at 256 steps | no claim that reading the goal helps |
| G5 | better than `linear`, at 256 steps | a linear model is as good |
| G6 | better than `freq_size` at 4 s per theorem, on 100 theorems of `C_defs` | helps per step, not per second |

The result is negative if G3 fails at both budgets. It would have been reported in the same place and form as a positive one. Pilot runs on validation theorems had suggested that G3b and G5 would fail, because little can be solved beyond the best simple policy at 256 steps. The gates and the generator were not changed for this reason. G3b passed and G5 failed.

### 17.7 Result

| 240 theorems about unseen functions | 64 steps | 256 steps | 4 s (100 theorems) |
|---|---|---|---|
| network, mean of three trainings | <!--claim prover.c_defs.64.neural-->56.2 %<!--/claim--> | <!--claim prover.c_defs.256.neural-->62.1 %<!--/claim--> | <!--claim prover.c_defs.4s.neural-->60 %<!--/claim--> |
| linear model | <!--claim prover.c_defs.64.linear-->57.9 %<!--/claim--> | <!--claim prover.c_defs.256.linear-->63.3 %<!--/claim--> | <!--claim prover.c_defs.4s.linear-->63 %<!--/claim--> |
| `freq_size`, the best simple policy | <!--claim prover.c_defs.64.freq_size-->53.3 %<!--/claim--> | <!--claim prover.c_defs.256.freq_size-->59.2 %<!--/claim--> | <!--claim prover.c_defs.4s.freq_size-->61 %<!--/claim--> |

- **Passed:** G0, G1, G2, G3a and G3b. The lead over `freq_size` is about 3 percentage points, with lower bounds of <!--claim prover.c_defs.64.vs_freq_size.low-->0.3 %<!--/claim--> and <!--claim prover.c_defs.256.vs_freq_size.low-->0.6 %<!--/claim-->. At 64 steps the exact McNemar test does not confirm it (p = <!--claim prover.c_defs.64.vs_freq_size.p-->0.11<!--/claim-->).
- **Failed:** G4, G5 and G6. It was not shown that conditioning on the goal helps on this tier. The linear model is as good or better. At equal time nothing is gained.

On the external problems the network leads the linear model. This is an uncorrected comparison on a secondary tier without a gate, and only a hint. All tables, intervals and caveats are in [RESULTS.md](RESULTS.md#inductive-prover).

The networks of the GPU profile (1.2, 17 and 67 million parameters) have not been trained.

**Certificate replay.** `research-ai/cartesian_ai/lean_prover_bench.py` is a different program. It sends 24 obligations with hand-written candidate proofs to Lean and counts the accepted ones. No model proposes anything.

---

## 18. Lean library

Files: `engines/axioma/Axioma/`. The gate is `scripts/verify_lean.sh`. It reports 222 theorems, of which 23 use no axiom; none uses an axiom beyond `propext`, `Classical.choice` and `Quot.sound`. The library is self-contained and does not use Mathlib.

All statements are about exact arithmetic in a commutative ring or an ordered or general field.

| Module | Main results | Limits |
|---|---|---|
| `RewriteRules`, `CertChecker`, `CertFormat` | soundness of rules, chains and certificate text | [section 2.4](#24-statement) |
| `Interval`, `Rounding`, `IntervalEval` | enclosure for `+ - *`, squares, powers, division, `abs`, `min`, `max` with any outward rounding; an accepted certificate and an enclosure that excludes 0 exclude zeros of the original expression (`certified_prune_sound`) | describes a Lean evaluator, not the Rust code; no overflow; no bounds for `sin`, `cos`, `exp`, `ln` |
| `Calculus` | dual-number and symbolic derivative agree on ring operations, division, `sin`, `cos`, `exp`, `ln`, `sqrt` and powers with constant exponent; correctness of the derivative for polynomials: e(x + h) = e(x) + h e′(x) + h² r(h) with a polynomial r (`diff_is_derivative`), and the usual statement with limits in an ordered field (`diff_is_limit`) | agreement means equal formal rules; `abs`, `min`, `max` are not covered |
| `Symplectic`, `Physics` | any finite sequence of drifts and kicks with an arbitrary force f(q) has a Jacobian of determinant 1, with its own f′(qᵢ) at every kick (`jacobianAlong_det_one`); this product is the derivative of the composed map in the sense of limits if f′ is the derivative of f (`applyStages_hasJacobianAt`), which holds for every polynomial f (`polynomial_hasDerivAt`); time reversal of leapfrog with linear force; physical dimensions in types; reflections preserve quadratic forms | one degree of freedom; derivatives with limits in ordered fields only |
| `YeeFDTD` | one mode with stiffness k and step h: exact invariant; it is non-negative for k ≥ 0 and h²k ≤ 4; the displacement is bounded for k > 0 and h²k < 4; the invariant takes negative values for h²k > 4. The invariant also exists for any self-adjoint stiffness operator, as a hypothesis | does not prove that the iteration grows above 4; grids, sources and boundaries are not modelled |
| `Relativity` | every finite composition of rotations in the six coordinate planes (`rotPlanes_preserve_euclideanNormSq`) and boosts along x preserve the quadratic forms, up to a common scale factor; palindromic compositions are reversible | not proved that these compositions make up all rotations; no theorem about pairs of quaternions or boosts in other directions |
| `Killing` | flat spacetime: an affine field satisfies the Killing equation if and only if its charge is conserved by every straight step; splitting schemes with central forces conserve angular momentum exactly; E, L and the norm are constant along the equatorial Schwarzschild equations | says nothing about the drift of Runge-Kutta; no general metrics |

---

## 19. Withdrawn statements

These statements about methods appeared in earlier versions and must not be used. The complete list is in [LIMITATIONS.md](LIMITATIONS.md#withdrawn-statements). `scripts/check_claims.py --strict-text` searches the text for many of them.

| Statement | Reason |
|---|---|
| Heat and wave coefficients were learned by v0, v1, v2 or physics-45m | the input did not determine them |
| The evaluation published with the released models is held out | most scored records were training records; the evaluation of 27 December 2026 is another one ([section 14.8](#148-what-was-measured)) |
| 24 of 24 and 30 of 30 problems were discovered by a trained model | constants were refitted from the true structure without a model |
| A neural prover with 41.67 % and 91.67 % on "MiniF2F-Cartesian" | 24 hand-written candidate lists were replayed; no model, no miniF2F problem |
| A factor between the Lyapunov exponents of a chaotic and a regular orbit | the denominator tends to zero |
| No curve missed among 1,000, taken as proof | replaced by the test with verified zeros in [section 4.3](#43-zero-verification) |
| Comparison with PDEBench or out-of-distribution data | in-house solvers on analytic modes |
| Logit difference of 0 between PyTorch and the runtime | two C++ modes were compared with each other |
| Speed-up factors of the runtime obtained by multiplying separate measurements | different kernels and sessions |
| The Navier-Stokes solver is spectral | finite differences with a Fourier Poisson solver |

---

## 20. References

Only sources used in this document. The bibliography of the paper is `paper/references.bib`.

- A. Arakawa. Computational design for long-term numerical integration of the equations of fluid motion: two-dimensional incompressible flow. Part I. *J. Comput. Phys.* 1, 119-143 (1966). doi:10.1016/0021-9991(66)90015-5
- J. M. Bardeen, W. H. Press, S. A. Teukolsky. Rotating black holes: locally nonrotating frames, energy extraction, and scalar synchrotron radiation. *Astrophys. J.* 178, 347 (1972).
- G. Benettin, L. Galgani, A. Giorgilli, J.-M. Strelcyn. Lyapunov characteristic exponents for smooth dynamical systems and for Hamiltonian systems; a method for computing all of them. Parts 1 and 2. *Meccanica* 15 (1980). doi:10.1007/BF02128236, doi:10.1007/BF02128237
- R. Chugh, B. Hempel, M. Spradlin, J. Albers. Programmatic and direct manipulation, together at last. PLDI 2016. doi:10.1145/2908080.2908103
- K. Claessen, M. Johansson, D. Rosén, N. Smallbone. TIP: Tons of inductive problems. CICM 2015. doi:10.1007/978-3-319-20615-8_23
- S. Coward, G. A. Constantinides, T. Drane. Combining e-graphs with abstract interpretation. SOAP 2023. doi:10.1145/3589250.3596144
- L. H. de Figueiredo, J. Stolfi. Affine arithmetic: concepts and applications. *Numerical Algorithms* 37, 147-158 (2004). doi:10.1023/B:NUMA.0000049462.70970.b6
- E. Cuthill, J. McKee. Reducing the bandwidth of sparse symmetric matrices. Proc. 24th National Conference of the ACM (1969). doi:10.1145/800195.805928
- G. I. Barenblatt. On some unsteady motions of a liquid and gas in a porous medium. *Prikl. Mat. Mekh.* 16, 67-78 (1952)
- J. R. Dormand, P. J. Prince. A family of embedded Runge-Kutta formulae. *J. Comput. Appl. Math.* 6, 19-26 (1980). doi:10.1016/0771-050X(80)90013-3
- T. Duff. Interval arithmetic and recursive subdivision for implicit functions and constructive solid geometry. SIGGRAPH 1992. doi:10.1145/133994.134027
- M. D. Feit, J. A. Fleck, A. Steiger. Solution of the Schrödinger equation by a spectral method. *J. Comput. Phys.* 47 (1982). doi:10.1016/0021-9991(82)90091-2
- O. Flatt, S. Coward, M. Willsey, Z. Tatlock, P. Panchekha. Small proofs from congruence closure. FMCAD 2022. doi:10.34727/2022/isbn.978-3-85448-053-2_13
- G. H. Golub, V. Pereyra. The differentiation of pseudo-inverses and nonlinear least squares problems whose variables separate. *SIAM J. Numer. Anal.* 10, 413-432 (1973). doi:10.1137/0710036
- E. Hairer, C. Lubich, G. Wanner. *Geometric Numerical Integration*. 2nd ed., Springer (2006). doi:10.1007/3-540-30666-8
- E. Hairer, S. P. Nørsett, G. Wanner. *Solving Ordinary Differential Equations I. Nonstiff Problems*. 2nd ed., Springer (1993). doi:10.1007/978-3-540-78862-1
- E. Hairer, G. Wanner. *Solving Ordinary Differential Equations II. Stiff and Differential-Algebraic Problems*. 2nd ed., Springer (1996). doi:10.1007/978-3-642-05221-7
- M. Hénon, C. Heiles. The applicability of the third integral of motion: some numerical experiments. *Astron. J.* 69 (1964). doi:10.1086/109234
- M. Johansson, L. Dixon, A. Bundy. Case-analysis for rippling and inductive proof. ITP 2010, LNCS 6172, 291-306.
- M. J. Keeter. Massively parallel rendering of complex closed-form implicit surfaces. *ACM Trans. Graph.* 39 (2020). doi:10.1145/3386569.3392429. Library: https://github.com/mkeeter/fidget
- M. J. Kusner, B. Paige, J. M. Hernández-Lobato. Grammar variational autoencoder. ICML 2017.
- D. A. Messenger, D. M. Bortz. Weak SINDy for partial differential equations. *J. Comput. Phys.* 443, 110525 (2021). doi:10.1016/j.jcp.2021.110525
- R. Nieuwenhuis, A. Oliveras. Proof-producing congruence closure. RTA 2005. doi:10.1007/978-3-540-32033-3_33
- B. K. Petersen et al. Deep symbolic regression: recovering mathematical expressions from data via risk-seeking policy gradients. ICLR 2021.
- S. Plantinga, G. Vegter. Isotopic approximation of implicit curves and surfaces. SGP 2004. doi:10.2312/SGP/SGP04/251-260
- A. Pnueli, M. Siegel, E. Singerman. Translation validation. TACAS 1998. doi:10.1007/BFb0054170
- M. Rossel, R. Schneider, T. Koehler, M. Steuwer, A. Goens. Towards pen-and-paper-style equational reasoning in interactive theorem provers by equality saturation. *Proc. ACM Program. Lang.* 10 (2026). doi:10.1145/3776667
- G. Strang. On the construction and comparison of difference schemes. *SIAM J. Numer. Anal.* 5 (1968). doi:10.1137/0705041
- K. G. Suffern, E. D. Fackerell. Interval methods in computer graphics. *Computers & Graphics* 15 (1991). doi:10.1016/0097-8493(91)90002-Y
- J. Tupper. Reliable two-dimensional graphing methods for mathematical formulae with two free variables. SIGGRAPH 2001. doi:10.1145/383259.383267
- J. A. C. Weideman, B. M. Herbst. Split-step methods for the solution of the nonlinear Schrödinger equation. *SIAM J. Numer. Anal.* 23 (1986). doi:10.1137/0723033
- M. Willsey et al. egg: fast and extensible equality saturation. *Proc. ACM Program. Lang.* 5 (2021). doi:10.1145/3434304
- K. S. Yee. Numerical solution of initial boundary value problems involving Maxwell's equations in isotropic media. *IEEE Trans. Antennas Propag.* 14, 302-307 (1966). doi:10.1109/TAP.1966.1138693
- H. Yoshida. Construction of higher order symplectic integrators. *Phys. Lett. A* 150 (1990). doi:10.1016/0375-9601(90)90092-3
