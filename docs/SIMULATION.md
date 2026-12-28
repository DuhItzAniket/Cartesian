# Simulations defined by the user

Plan and interface for the part of the application in which users write their own equations and run them. The methods and their tests are in [METHODS.md](METHODS.md), sections 8.4, 9.7 and 11.4, the limits in [LIMITATIONS.md](LIMITATIONS.md#physics-applicate). State: 28 December 2026. The engines exist; the application does not use them yet.

## 1. What can be defined

Every formula is read by `abscissa::notation`, compiled to a tape and passed to C++.

| Kind | The user gives | Solver | C interface |
|---|---|---|---|
| System of differential equations, any number | y' = f(t, y, parameters), initial values, events | explicit 5(4) or implicit of order 5 | yes |
| Field equations, one or several fields, 1D to 3D | u_t = F(t, x, y, z, u, first and second derivatives), grid, boundaries, initial fields | explicit 5(4) with step limit | yes |
| Second order in time | two fields, u_t = v and v_t = F | the same | yes |
| Mechanics | H(q, p), or T(p) and V(q) | symplectic, for long runs | yes, run in one call |
| Own spacetime | ten components of the metric | geodesic integrators | connection coefficients only |
| Shapes in n ≥ 3 dimensions | simplex, cube or cross-polytope; rotation, slice, projection | exact incidences | yes |
| Curved shape in four dimensions | F(x, y, z, w) = 0 | slice as a triangle mesh | no |

An event is an expression whose sign change is recorded or stops the run, for example the height of a ball. After a stop, the state or the parameters can be changed and the run continues.

The special solvers for heat, waves, Maxwell, Navier-Stokes, Gray-Scott, Burgers and quantum mechanics stay. Some conserve quantities or satisfy constraints that the general solver does not know.

## 2. The common interface

All runs of the first three rows have the same life. The names are those of [`simulation_capi.hpp`](../engines/applicate/include/cartesian/simulation_capi.hpp).

| Step | Call | Behaviour |
|---|---|---|
| Define and check | `cartesian_ode_create`, `cartesian_field_create` | Copies everything. Refuses a faulty definition with the number of the equation and a reason in words. |
| Estimate | `cartesian_sim_estimate`, `cartesian_field_estimate` | Memory, size of an output row, work per step. Large memory is allocated only by the first run. |
| Start, step | `cartesian_sim_run(sim, max_steps)` | Advances by at most `max_steps` steps. Results do not depend on how the run is divided. |
| Pause | stop calling `run` | Nothing is lost. |
| Stop | `cartesian_sim_cancel` | From any thread. Takes effect after at most one evaluation of the equations, of their derivatives, or of one column of a matrix factorization. |
| Watch | `cartesian_sim_progress`, `cartesian_sim_warnings` | Time reached, steps, step size; can be called during a run. |
| Read | `cartesian_sim_read_rows`, `..._read_events`, `..._state` | In pieces of any size. If unread output exceeds the buffer, the run pauses. |
| Change | `cartesian_sim_set_parameters`, `..._set_state`, `..._set_end` | Restarts the step control at the current time. |
| Save, continue | `cartesian_sim_save`, `..._load` | Complete state with checksum and identity of the equations. The continued run gives the same bits on the same build. |

**Size.** There is no fixed limit. Before the start, the application shows memory and work, and the user decides. The number of steps depends on the solution and is not known in advance. For field equations, (end - start) / `step_limit` is a lower estimate while the limit stays the same. If memory is refused, the run ends with that message. Some systems promise more memory than they have and end the program instead, so the estimate must be compared with the free memory.

**Project file.** It stores the formulas as text, all options, the version, and a reference to the saved state. The state belongs to one version of the program; formulas and options must stay readable for years.

## 3. How it reaches the application

- **Desktop and phone.** The Rust core reads the formulas, compiles the tapes and calls the C functions. This path is tested from typed text to the solution (`engines/cartesian-cli/tests/simulation.rs`). A run lives in its own thread; the interface asks for progress and rows at its own pace.
- **Web.** The same C++ compiles to WebAssembly. The three test programs of the solvers pass under Node.js; no browser was tried. The code runs in a worker, which calls `run` with a limited number of steps and handles messages between the calls, so no shared memory is needed. A page has at most 4 GiB of memory.
- **Server, later.** The interface consists of plain data and one opaque object, so a service can offer the same calls. Limits on time and memory belong there, not into the engine.

Numbers can differ in the last digits between systems, because `sin`, `exp` and the like come from the system. Section 5.2 of the execution plan, one mathematics library for all, removes this.

## 4. How errors are controlled and shown

1. **In time.** Each step estimates its error and is repeated if the estimate exceeds the tolerance. This controls the error per step. The error at the end can be larger, and in chaotic systems it grows until the result is only statistically meaningful.
2. **In space.** The field solver has second order: half the spacing gives a quarter of the error. It does not estimate this error.
3. **What to show.** A single run is a *Preview*. The application should offer "Check accuracy": a second run with a tolerance 100 times smaller and, for fields, with half the spacing. The difference is shown as the error, and the result is then *Measured*. With half the spacing, a 3D run takes 8 to 32 times the work. No simulation is *Enclosed*.
4. **Failures in words.** A run ends with one of these reasons, the time, and the equation or the place in the field: solution grows without bound; right-hand side undefined; tolerance cannot be met beyond this time; fixed step unstable; not enough memory.
5. **Warnings.** "Stiff": the implicit method will be faster. "Negative diffusion": the equation is ill-posed and its result depends on the grid.

Method, tolerances, steps and version are shown in the inspector and stored with every figure.

## 5. What is out of reach, and why

| Problem | Reason |
|---|---|
| Stiff field equations, for example fine grids with diffusion | The explicit step shrinks with the square of the spacing. The implicit method serves systems of equations, not yet fields. |
| Large stiff systems in which everything depends on everything | A full matrix needs about n² memory and n³ work. Systems with local coupling are solved with small bands. |
| Shocks, and layers thinner than the grid | Centred differences oscillate there. Methods for conservation laws are needed. |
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

Without drag it lands at t = 1 and x = 3, which the test requires to ten digits.
