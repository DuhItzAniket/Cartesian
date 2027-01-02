# Simulations defined by the user

Plan and interface for the part of the application in which users write their own equations and run them. The methods and their tests are in [METHODS.md](METHODS.md), sections 8.4, 9.7 and 11.4, the limits in [LIMITATIONS.md](LIMITATIONS.md#physics-applicate). State: 2 January 2027. The engines exist. The application reads systems of ordinary differential equations and runs them ([section 8](#8-in-the-application)), and its tab Simulate shows them ([app/README.md](../app/README.md#simulate)). Fields, mechanics from a Hamiltonian and own spacetimes are not connected.

## 1. What can be defined

Every formula is read by `abscissa::notation`, compiled to a tape and passed to C++.

| Kind | The user gives | Solver | C interface |
|---|---|---|---|
| System of differential equations, any number | y' = f(t, y, parameters), initial values, events | explicit 5(4) or implicit of order 5 | yes |
| Field equations, one or several fields, 1D to 3D | u_t = F(t, x, y, z, u, first and second derivatives) + ∂G₁/∂x + ∂G₂/∂y + ∂G₃/∂z, grid, boundaries, initial fields | explicit 5(4) with step limit | yes |
| Second order in time | two fields, u_t = v and v_t = F | the same | yes |
| Mechanics | H(q, p), or T(p) and V(q) | symplectic, for long runs | yes, run in one call |
| Own spacetime | ten components of the metric | geodesic integrators | connection coefficients only |
| Shapes in n ≥ 3 dimensions | simplex, cube or cross-polytope; rotation, slice, projection | exact incidences | yes |
| Curved shape in four dimensions | F(x, y, z, w) = 0 | slice as a triangle mesh | no |

An event is an expression whose sign change is recorded or stops the run, for example the height of a ball. After a stop, the state or the parameters can be changed and the run continues.

**Fluxes.** The terms G are optional. Diffusion whose coefficient depends on the solution must be entered through them: ∂u/∂t = ∂²(u⁴)/∂x² as F = 0 and G₁ = 4u³ u_x. Written out as 4u³ u_xx + 12u² u_x², every term is exactly 0 where u = 0, so a front never enters empty space, and a finer grid does not help. With fluxes, what leaves one node enters the next, and totals are conserved. The form for input should therefore offer both.

**Ends of the grid.** Periodic; fixed value; zero flux; outflow. Transport without diffusion needs outflow where it leaves: a fixed or zero-flux end reflects it.

The special solvers for heat, waves, Maxwell, Navier-Stokes, Gray-Scott, Burgers and quantum mechanics stay. Some conserve quantities or satisfy constraints that the general solver does not know.

## 2. The common interface

All runs of the first three rows have the same life. The names are those of [`simulation_capi.hpp`](../engines/applicate/include/cartesian/simulation_capi.hpp).

| Step | Call | Behaviour |
|---|---|---|
| Define and check | `cartesian_ode_create`, `cartesian_field_create` | Copies everything. Refuses a faulty definition with the number of the equation and a reason in words. |
| Estimate | `cartesian_sim_estimate`, `cartesian_field_estimate` | Memory of the method, of unread output and of a saved state, work per step. Vectors and matrices are allocated only by the first run. The tapes are copied when the simulation is created. |
| Start, step | `cartesian_sim_run(sim, max_steps)` | Advances by at most `max_steps` steps. Results do not depend on how the run is divided. |
| Pause | stop calling `run` | Nothing is lost. |
| Stop | `cartesian_sim_cancel` | From any thread. Takes effect after at most one evaluation of the equations, of their derivatives, or of one column of a matrix factorization. |
| Watch | `cartesian_sim_progress`, `cartesian_sim_warnings` | Time reached, steps, step size, warnings; both can be called during a run. |
| Read | `cartesian_sim_read_rows`, `..._read_events`, `..._state` | In pieces of any size. If unread output exceeds the buffer, the run pauses. |
| Change | `cartesian_sim_set_parameters`, `..._set_state`, `..._set_end` | Restarts the step control at the current time. |
| Save, continue | `cartesian_sim_save`, `..._load` | Complete state with checksum and identity of the equations. The continued run gives the same bits on the same build. |

**Size.** There is no fixed limit. Before the start, the application shows memory and work, and the user decides. The number of steps depends on the solution and is not known in advance. For field equations, (end - start) / `step_limit` is a lower estimate while the limit stays the same. If memory is refused, the run ends with that message. Some systems promise more memory than they have and end the program instead, so the estimate must be compared with the free memory.

**Project file.** It stores the formulas as text, all options, the version, and a reference to the saved state. Saving needs no memory beside the bytes written; loading needs the vectors twice for a moment. The state belongs to one version of the program; formulas and options must stay readable for years.

## 3. How it reaches the application

- **Desktop and phone.** The Rust core reads the formulas, compiles the tapes and calls the C functions. This path is tested from typed text to the solution (`engines/cartesian-cli/tests/simulation.rs`). A run lives in its own thread; the interface asks for progress and rows at its own pace.
- **Web.** The same C++ compiles to WebAssembly. The three test programs of the solvers pass under Node.js; no browser was tried. The code runs in a worker, which calls `run` with a limited number of steps and handles messages between the calls, so no shared memory is needed. A page has at most 4 GiB of memory.
- **Server, later.** The interface consists of plain data and one opaque object, so a service can offer the same calls. Limits on time and memory belong there, not into the engine.

Numbers can differ in the last digits between systems, because `sin`, `exp` and the like come from the system. Section 5.2 of the execution plan, one mathematics library for all, removes this.

## 4. How errors are controlled and shown

1. **In time.** Each step estimates its error in every unknown and is repeated if one exceeds the tolerance. This controls the error per step. The error at the end can be larger, and in chaotic systems it grows until the result is only statistically meaningful.
2. **Between the steps.** A short impulse in f(t) that falls between two evaluations leaves no trace. If the equations contain t, or the run has events, no step is therefore longer than a thousandth of the run unless `max_step` says otherwise. Anything much shorter can still be missed. The input form should say so and ask for `max_step`. An own clock, written as an equation T' = 1, is not recognised as time.
3. **In space.** The field solver has second order: half the spacing gives a quarter of the error. It does not estimate this error.
4. **What to show.** A single run is a *Preview*. The application should offer "Compare with a finer run": tolerance 100 times smaller, `max_step` at most a 5000th of the run, and, for fields, half the spacing. With half the spacing, a 3D run takes 8 to 32 times the work. The difference is shown as "difference to the finer run", never as "error". The result is then *Measured*, but only if neither run gave a warning. No simulation is *Enclosed*.
5. **What agreement does not prove.** Both runs can miss the same impulse, and both can converge to the same wrong solution. Tested examples: an impulse of width 0.002 in a run of length 100 is missed at tolerances 10⁻⁶ and 10⁻⁸ alike, and is found once the step is limited; the front of section 1 stands still on every grid. The explanation beside the result must say this.
6. **Failures in words.** A run ends with one of these reasons, the time, and the equation or the place in the field: solution grows without bound; right-hand side undefined; tolerance cannot be met beyond this time; time too large for the steps needed; fixed step above the stability limit (fields); not enough memory.
7. **Warnings.** They are read during and after the run and shown beside the result.

| Warning | Meaning | Advice |
|---|---|---|
| Stiff | Stability sets the step of a system of equations | implicit method |
| Ill-posed | The shortest waves of a field grow fastest; the result depends on the grid | check signs and the direction of time |
| Boundary | Transport is reflected at an end, or enters through an outflow end | change the boundary |
| Degenerate diffusion | A diffusion coefficient depends on the solution and vanishes in places | enter it as a flux |
| Fixed step | The error of one step exceeded a tenth of the solution, as beyond the stability limit | shorter step |
| Slow | More than ten million further steps at the present pace; often a jump in the equations | implicit method, or stop at the jump with an event |

For fields there is no advice "implicit method", because it is not available. `limited_steps` in the progress tells how many steps were set by stability; only a coarser grid reduces them.

Method, tolerances, steps and version are shown in the inspector and stored with every figure.

## 5. What is out of reach, and why

| Problem | Reason |
|---|---|
| Stiff field equations, for example fine grids with diffusion | The explicit step shrinks with the square of the spacing. The implicit method serves systems of equations, not yet fields. |
| Large stiff systems in which everything depends on everything | A full matrix needs about n² memory and n³ work. Systems with local coupling are solved with small bands. |
| Shocks, and layers thinner than the grid | Centred differences oscillate there, and no warning is given. Methods for conservation laws are needed. |
| Waves of several fields through an open end | An outflow end suits only fields that all leave there. Where one part of a wave leaves and another enters, there is a warning, but no absorbing boundary. |
| Turbulence at high Reynolds numbers | In 3D the number of grid points grows about as Re^(9/4). At Re = 10⁴ this is about 10⁹ points. |
| Constraints, such as incompressible flow or a fixed length | They are not of the form u_t = F. Navier-Stokes 2D has its own solver. |
| Einstein's equations | Constraints, choice of coordinates, horizons, adaptive grids. Motion in a *given* spacetime is possible. |
| Irregular geometries | Grids are boxes. Finite elements would be a new engine. |
| Quantum mechanics as a user equation | Real and imaginary part work as two fields, but the norm is not conserved exactly. The special solver conserves it. |
| Delay, integral and random terms | A tape sees only the present values. |

## 6. Order of extension

1. **Implicit method for fields.** The tapes already give all derivatives. In 1D the matrix is a narrow band, which the present linear solver handles. In 2D and 3D an iterative solver is needed.
2. **Connect what exists.** Hamiltonian systems and geodesics behind the same calls as section 2; slices of F(x, y, z, w) = 0 in the C interface.
3. **More field equations.** Time-dependent boundary values, fourth-order differences, a cheaper method in time for waves, upwind methods for shocks, then constraints by projection.
4. **More shapes.** Convex hull of the user's own points in n dimensions, further regular polytopes.
5. **Several cores.** Field equations can be divided by layers with identical results.
6. **Graphics cards.** The tape emitter for WGSL exists. WGSL offers single precision only, so results need their own error tests. Suitable for large grids and pictures.
7. **Server.** The same library behind a network service, after a security review.

Each step ends with tests against exact solutions and a comparison with the previous solver.

## 7. Example

A ball with drag. Names: `t, x, y, vx, vy, g, k`.

```text
x'  = vx
y'  = vy
vx' = -k vx sqrt(vx^2 + vy^2)
vy' = -g - k vy sqrt(vx^2 + vy^2)
start  0, 0, 3, 5      parameters  g = 10, k = 0.1
event  y falls through 0: stop
```

In the application the same example is typed as in section 8, and the landing is the condition `y >= 0`.

If the ball is to bounce, the application sets a new state after each stop. Bounces that become shorter without end must be stopped by the application: once the height is no longer above 0, no further crossing is found and the ball falls through the ground.

Without drag it lands at t = 1 and x = 3, which the test requires to ten digits.

## 8. In the application

The code is `app/bridge/src/system.rs` (text), `run.rs` (runs) and `packed_run.rs` (requests), on the page `app/src/simulate`. Tests: `app/bridge/tests/system.rs` and `run.rs`, `app/tests/simulate.test.ts`.

**A system is text,** one statement per line, or several with `;` between them, or with a comma after which another relation follows:

| Line | Meaning |
|---|---|
| `x'' = -k x' - x`, `dx/dt = v`, `d^2x/dt^2 = -x`, `\dot{x} = v` | equation of an unknown, up to order 4. The highest derivative can be used in other lines |
| `x(0) = 1`, `x'(0) = a/2` | start value, in parameters only. All belong to the same time, where the run begins |
| `E = x'^2/2 + x^2/2` | definition, in any order. One that changes along the run is a quantity and becomes a column of the result |
| `y >= 0` | condition: the run lasts while it holds |
| `# ...` | skipped |

- A start value that no line gives is a parameter with its name, `x(0)` or `x'(0)`, with the first values 1 and 0. All other letters are parameters.
- The independent variable is t. It is x if a derivative says so, `dy/dx`, or if x is no unknown and occurs while t does not, as in `y' = x - y`.
- `x(t)` is x. `x(t-1)` and `x(0)` on a right side are refused and not read as products.
- At most 64 lines of 1,000 characters, 64 unknowns of first order, 16 quantities, 4 conditions, 200 parameters.
- A condition that does not hold at the start is an error. One that is exactly fulfilled there and does not improve, such as `y >= 0` for a ball on the ground that does not rise, ends the run at once. Where its first change is 0 as well, a ten-thousandth of the run is computed to see whether it rises, as a rocket at rest does.
- A condition that falls through 0 ends the run at this place. The engine takes neither a pole nor the border of the domain for such a crossing, for example `sqrt(x) >= 0` where x becomes negative. The application therefore looks at the conditions in every row as well: the run ends at the last row in which they hold. This place is as rough as the distance of the rows, and the run stays a Preview.

**A run** has 2 to 20,000 rows at equal distances, and fewer if a condition ends it so early that their times would not be different numbers. With a condition the end is looked for first, so that the rows are spread over the part that is run. Then a second run follows with a hundredth of the tolerances, and both are compared row by row, and at their ends. Its steps are at most a 5,000th of the part that was run. Where a longest step is given, they are also shorter than it by a factor of 2.5, or 3.2 for the implicit method; with the same limit both runs would take the same steps and agree whatever their error.

| Said about a run | Meaning |
|---|---|
| Measured | Both runs ended in the same way, at the same time up to 1 % of the length, without a warning; the solution follows the line between the rows; every quantity has a value in every row and between them; the second run has at least 1.5 times as many steps; and no state differs by more than 1 % of its range, and no quantity by more than 1 % of its range or of what a change of the states by their range does to it |
| Preview | everything else, also while the comparison goes on |
| difference | largest distance from the finer run in the rows, per column. It is no bound of the error: both can miss something shorter than a step, or lose the same digits by rounding, as where a solution passes close to an unstable rest |
| rows too far apart | The page joins the rows by straight lines, and the solution leaves such a line by more than 1 % of a range or of the length. A state or quantity that goes back between two rows by some length leaves it by half of that at least, also if it stays between both values. Both runs look at it at the end of every step and in the middle between two rows. An oscillation of 101 Hz at 100 rows per second has the right rows and would be drawn with one period per second |
| may be unbounded | The lowest or highest value of a quantity stands in one row, and a thousandth of the distance of the rows beside it the quantity has fallen back on both sides, or grows on, by more than 1 % of its range. 1/(x - 11) is −5.6 × 10¹⁴ in the row at 11 |
| min, max | of the solution as far as it was looked at, not only of the rows |
| no value | the first time at which a quantity has none, also between two rows |
| agrees until | last time up to which no state and no quantity differs by more than that |
| change | largest distance of a column from its first value: for an energy its drift |

A comparison that would take more than 2 × 10⁹ evaluations of a formula is left out, and the run stays a Preview, unless it is asked for. The estimate assumes that steps shrink by 100^(1/5), or 100^(1/4) for the implicit method.

**Ends.** "Grows without bound" is said only if the largest state grows by its own size in less than a millionth of the time so far, as y' = y² does before t = 1. For x' = x at t = 707 the solution is finite and only the numbers of the computer end, which is said. Everywhere else the application only says that it found no solution beyond a time.

**Pieces.** The page asks for a piece of about 40 ms and gets the rows that are new. Pausing means not asking. Size and number of the pieces change no bit (tested). At most four runs are open. A change of a value starts a new run from the beginning.

**Saving.** A saved run holds the request, the rows and the state of the engine, up to 3,000,000 bytes, and continues with the same bits on the same version and system; others refuse it. The comparison is not saved but done anew, so that the word "Measured" never comes from a file. A saved run is accepted only together with the system, the values and the settings to which it belongs.
