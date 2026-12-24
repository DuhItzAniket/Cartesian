# ADR-003: Certified Interval Quadtree Plotting, Spatial Tape Pruning & Bidirectional Direct Manipulation

- **Status:** Accepted (Core implemented in `716ab06`, interactive Studio prototype merged in `1f38cb2`)
- **Date:** 2026-12-24
- **Axes:** `Abscissa` (Axis 1), `Ordinate` (Axis 2)
- **Key Files:** `engines/abscissa/src/tape.rs`, `engines/ordinate/src/lib.rs`, `engines/axioma/Axioma/Interval.lean`, `studio/{index.html, app.js, styles.css}`

---

## 1. Context

Standard interactive graphing calculators (Desmos, GeoGebra, Matplotlib `contour`) sample implicit functions $F(x, y) = 0$ on uniform or adaptive point grids and apply Marching Squares sign-change interpolation. This fails catastrophically on **zero-sign-change varieties**—such as $(x^2 + y^2 - 9)^2 = 0$, isolated point roots $x^2 + y^2 = 0$, self-intersections, and high-frequency contours like $\sin(xy) = 0$—either omitting the curve completely or producing false topological bridges.

Simultaneously, mathematical UIs treat expressions and plots as a **one-way pipeline** (Text $\to$ Graph): users must manually tweak sliders instead of grabbing a curve directly to infer matching symbolic parameters.

---

## 2. Decision

Axis 2 (`Ordinate`) combines three tightly coupled techniques over `Abscissa`'s SSA tape:

1. **Certified Interval-Arithmetic Quadtree Subdivision (`certified_plot_2d`):**
   - Each 2D viewport tile $X \times Y = [x_0, x_1] \times [y_0, y_1]$ is evaluated using interval arithmetic on the SSA tape, yielding an enclosure $[L, U] \supseteq \{ F(x, y) : (x, y) \in X \times Y \}$.
   - Tiles are classified into `CellClass::ProvedPositive` ($L > 0$), `CellClass::ProvedNegative` ($U < 0$), or `CellClass::ActiveBoundary` ($0 \in [L, U]$).
   - Pruning soundness is machine-checked in `engines/axioma/Axioma/Interval.lean` via `IInterval.add_sound`, `IInterval.sub_sound`, `IInterval.neg_sound`, `IInterval.mul_sound` (4-corner min/max), and the Fundamental Certified Plotting Theorem `IInterval.zero_excluded_sound` ($L > 0 \lor U < 0 \implies \forall x \in [L, U],\, x \neq 0$).
   - Because classification checks $0 \in F(X, Y)$ rather than corner sign flips, zero-sign-change curves like $(x^2+y^2-9)^2 = 0$ are **never missed**.

2. **Fidget-Style Dynamic Spatial Tape Specialization (`tape.specialize_for_trace`):**
   - During interval evaluation of a parent tile, `Abscissa` records an execution `Trace` capturing which branch of every `min`/`max` instruction is strictly dominated across the entire tile (e.g., if $A_{\text{hi}} < B_{\text{lo}}$, then $\min(A, B) \equiv A$ everywhere inside the tile).
   - Before recursing into its four child quadrants, `Ordinate` specializes the SSA tape by replacing dominated branches and running dead-code elimination, dramatically shrinking instruction counts in deep CSG and piecewise scenes.

3. **Bidirectional Differentiable Direct Manipulation (`solve_direct_manipulation`):**
   - Given a parameterized expression $F(x, y; \theta_0, \dots, \theta_{k-1}) = 0$ and user-dragged target handles $\{(x_i, y_i)\}_{i=1}^m$, `Ordinate` evaluates exact residuals $r_i(\theta) = F(x_i, y_i; \theta)$ and exact parameter Jacobians $J_{ij} = \partial F / \partial \theta_j$ via `Abscissa`'s forward dual-number tape mode.
   - A damped Levenberg–Marquardt update $(J^\top J + \lambda\,\mathrm{diag}(J^\top J) + \epsilon I)\,\Delta\theta = -J^\top r$ back-solves symbolic parameters in microseconds, enabling live "Grab-and-Bend" geometry-to-equation interaction.

---

## 3. Alternatives Considered

1. **Marching Squares + supersampling:** Fast on smooth sign-changing curves, but fundamentally unsound on even-multiplicity roots and isolated zeros.
2. **Finite-difference Jacobians for Grab-and-Bend:** Suffers from step-size sensitivity, cancellation error, and $2k$ extra evaluations; dual-number SSA evaluation provides exact machine-precision derivatives with zero symbolic blowup.
3. **Pure affine arithmetic everywhere:** Tighter bounds than standard intervals on correlated variables, but higher per-instruction overhead; combining `Abscissa` E-graph interval-tightening (ADR-002) with interval quadtrees captures most dependency-problem savings at zero inner-loop cost, leaving affine arithmetic as an optional Phase 2 refinement.

---

## 4. Consequences

- **Positive:** Provable zero-miss implicit plotting; measurable leaf-tape shrinkage on CSG scenes; sub-millisecond bidirectional curve manipulation; interactive demonstration immediately usable in `studio/index.html` with zero build step.
- **Negative / Risks:** Floating-point interval arithmetic in Rust requires directed rounding awareness near subnormal boundaries (tracked in Phase 2/Stage V; Lean `IInterval` currently proves exact integer-model soundness); high-multiplicity roots produce slightly thicker boundary bands requiring higher max quadtree depth.
- **Mitigation:** E-Graph interval-tightening pre-pass reduces variable occurrences prior to quadtree descent, shrinking active boundary cells and interval evaluations simultaneously.
