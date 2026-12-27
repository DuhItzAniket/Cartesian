# ADR-004: Structure-Preserving Symplectic Physics, Unitary Quantum PDE, General Relativity & Chaos Kernels

- **Status:** Accepted (Implemented across `716ab06`, `6cfa6e2`, and Wave 2B)
- **Date:** 2026-12-24
- **Axes:** `Applicate` (Axis 3), `Spissitude` (Axis 4), `Axioma` (Axis 5)
- **Key Files:** `engines/applicate/include/cartesian/{symplectic.hpp, pde_quantum.hpp, pde_wave2d.hpp}`, `engines/spissitude/include/cartesian/{spissitude.hpp, gr_geodesic.hpp, chaos.hpp}`, `engines/axioma/Axioma/Physics.lean`

> Sections 1 to 4 record the decision as it was made on 2026-12-24. Section 5 states what was built. Where they differ, section 5 is correct.

---

## 1. Context

Long-horizon numerical physics simulations fail qualitatively when discretized with generic non-geometric integrators (e.g., Explicit Euler or even classical RK4 on Hamiltonian systems): energy exhibits secular drift, quantum wavefunctions lose $L^2$ unitarity, and spacetime trajectories violate 4-velocity normalization or Killing symmetries. For Cartesian—which both visualizes physics interactively and generates synthetic ground-truth trajectories for `Implicate-v1` PDE/Lagrangian discovery—numerical artifacts would directly poison downstream AI training data.

---

## 2. Decision

All C++23 physics kernels in `Applicate` (Axis 3) and `Spissitude` (Axis 4) are architected around **geometric structure preservation** paired with **formal structural theorems** in `Axioma` (Axis 5):

1. **Symplectic Hamiltonian Integration (`symplectic.hpp`):**
   - Separable Hamiltonians $H(q, p) = T(p) + V(q)$ compiled by `Abscissa` execute via 2nd-order Störmer–Verlet and 4th-order Yoshida composition schemes (using Yoshida's triple-jump weights $w_1 = (2 - 2^{1/3})^{-1}, w_0 = -2^{1/3} w_1$).
   - Symplectic integrators preserve the canonical 2-form $\omega = dq \wedge dp$ identically, yielding bounded oscillatory energy error with zero secular drift over $10^5$–$10^6$ steps.
   - `Axioma/Physics.lean` formally proves discrete Liouville area preservation (`leapfrogStep_n_preserves_symplecticForm`) and exact $n$-step involution-conjugated time-reversal return (`leapfrogStep_exact_time_reversal`) with zero `sorry`s.

2. **2D Wave & Nonlinear Klein–Gordon Symplectic PDE (`pde_wave2d.hpp`):**
   - Synchronized Kick–Drift–Kick Leapfrog (Velocity-Verlet with FSAL acceleration reuse) over flat row-major contiguous grids (`Periodic` and `Dirichlet` boundaries) for $u_{tt} = c^2(u_{xx} + u_{yy}) - m^2 u - \lambda u^3$.
   - Tracks both the physical discrete Hamiltonian $E(t)$ (bounded $O(\Delta t^2)$ oscillation) and the exact **modified (shadow) Leapfrog Hamiltonian** $E_{\text{shadow}}(t)$, conserved to machine precision ($\sim 10^{-14}$) for linear wave/Klein–Gordon fields ($\lambda = 0$), with strict CFL validation incorporating both $c$ and $m$.

3. **Unitary Quantum Split-Step Fourier Method (`pde_quantum.hpp`):**
   - Propagates the Time-Dependent Schrödinger Equation via symmetric Strang splitting $\psi(t+\Delta t) = e^{-i V \Delta t/2} \mathcal{F}^{-1} e^{-i \hbar k^2 \Delta t/2m} \mathcal{F} e^{-i V \Delta t/2} \psi(t)$, where every factor is strictly unitary, preserving $\|\psi\|_2^2 = 1$ to machine precision.

4. **4D $SO(4)$/Lorentz, Schwarzschild General Relativity & Chaos (`spissitude.hpp`, `gr_geodesic.hpp`, `chaos.hpp`):**
   - 6-plane $SO(4)$ Euclidean rotors and $SO(3,1)$ Minkowski boosts with signature $(-,+,+,+)$; discrete $P, T, PT$ ($\mathbb{Z}_2 \times \mathbb{Z}_2$) Minkowski norm and inner-product invariance proven in `Axioma/Physics.lean`.
   - Exact RK4 equatorial Schwarzschild geodesic integration for timelike orbits ($g_{\mu\nu} u^\mu u^\nu = -1$, perihelion precession) and null rays ($g_{\mu\nu} u^\mu u^\nu = 0$, photon sphere $r = 1.5 r_s = 3M$, critical impact parameter $b_{\text{crit}} = 3\sqrt{3} M$, gravitational light bending vs. Einstein & 2PN), continuously auditing norm and Killing $(E, L)$ drift.
   - 2-DOF Hénon–Heiles symplectic chaos engine with tangent-space variational **Benettin Maximal Lyapunov Exponent (MLE)** estimation distinguishing regular ($E = 1/12$) from chaotic ($E = 1/6$) orbits.

---

## 3. Alternatives Considered

1. **Single generic adaptive ODE solver (e.g., Dormand–Prince RK45) for all physics:** Good short-term accuracy, but introduces secular energy drift on Hamiltonian systems and destroys $L^2$ norm conservation on TDSE. We reserve RK4 specifically for non-separable curved-spacetime GR geodesics while monitoring exact metric/Killing invariants every step.
2. **External C++ dependencies (FFTW, Eigen, GSL):** Complicates cross-platform zero-dependency builds and CI reproducibility. Self-contained header-only C++23 kernels compile in seconds with zero warnings under `-Wall -Wextra -Wpedantic`.

---

## 4. Consequences

- **Positive:** Every physical regime preserves its fundamental mathematical invariant (symplectic 2-form, shadow Hamiltonian, quantum unitarity, Lorentz/Killing invariants); zero external C++ library dependencies; clean CMake/CTest verification suites.
- **Negative / Risks:** Fixed-step symplectic integrators cannot naively adapt $\Delta t$ without breaking symplecticity; GR geodesics approaching the event horizon ($r \to r_s$) require small step sizes or horizon capture termination.
- **Mitigation:** `Wave2DSolver` rejects unstable CFL configurations at runtime; `gr_geodesic.hpp` explicitly detects and flags horizon capture (`captured_by_horizon`) and records worst-case invariant drift in every summary struct.

---

## 5. Status and consequences as built (2026-12-27)

The decision stands. Schemes, step limits and tests are in [METHODS.md, sections 8 to 13](../METHODS.md#8-integrators-for-hamiltonian-systems).

**Corrections to the original text**

- **Runge-Kutta against symplectic methods.** On the pendulum, the energy error of Yoshida-4 stays bounded and that of classical Runge-Kutta grows. For small steps and moderate times Runge-Kutta is still the more accurate of the two. The choice depends on step and duration.
- **Conserved discrete energies** measure rounding only. Accuracy is stated separately, by frequency errors and orders of convergence.
- **Norm of the wave function.** Unitary factors alone did not suffice: rounding errors of stored phase factors grew linearly. Factors are now applied with compensated products. Norm conservation says nothing about the accuracy of the wave function.
- **"Exact" Runge-Kutta geodesics.** The equations are exact, the integration is not. Results are compared with quadratures of the first integrals, and the distance to post-Newtonian formulas is reported separately as the error of the formula.
- **Lyapunov exponents** are finite-time values. For the regular orbit the value falls towards zero, so no ratio between the two energies may be given.
- **Step limits** for nonlinear equations come from linearised analysis and are not proofs of stability.
- **Lean theorems** cover splitting methods with one degree of freedom, single modes and exact arithmetic. They do not cover the grids, boundaries or rounding of the C++ solvers.

**Added since the decision.** Implicit Gauss-Legendre methods for non-separable systems, Yoshida-6, ensembles, Maxwell, heat, Gray-Scott, Navier-Stokes and Burgers solvers, Gross-Pitaevskii in 2D, Kerr spacetime, Christoffel symbols by automatic differentiation for any metric, rotations by quaternion pairs, and slices of polytopes.

**Not done.** The two planned data sets of trajectories and geodesics; solvers in 3D other than heat; the double pendulum misses the energy gate of 10⁻¹⁰ at order 4 and meets it at order 6.
