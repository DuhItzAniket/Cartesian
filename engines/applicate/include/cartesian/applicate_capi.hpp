#pragma once

#include "cartesian/abi.hpp"

/// Extended C API of the Applicate engine. The tape and vector layouts and the three original entry
/// points are in abi.hpp and are unchanged; everything here is additive.
///
/// No function throws across the C boundary. Functions returning int32_t use CartesianStatus; array
/// arguments are validated for null, tapes with `cartesian_applicate_validate_tape` semantics.
extern "C" {

enum CartesianStatus : int32_t {
    CARTESIAN_OK = 0,
    // 1..9: the tape is malformed; the values equal cartesian::applicate::TapeStatus
    CARTESIAN_TAPE_NULL_POINTER = 1,
    CARTESIAN_TAPE_EMPTY = 2,
    CARTESIAN_TAPE_BAD_REGISTER_COUNT = 3,
    CARTESIAN_TAPE_REGISTER_OUT_OF_RANGE = 4,
    CARTESIAN_TAPE_INPUT_OUT_OF_RANGE = 5,
    CARTESIAN_TAPE_CONST_OUT_OF_RANGE = 6,
    CARTESIAN_TAPE_OUTPUT_OUT_OF_RANGE = 7,
    CARTESIAN_TAPE_UNKNOWN_OPCODE = 8,
    CARTESIAN_TAPE_UNINITIALIZED_REGISTER = 9,
    CARTESIAN_INVALID_ARGUMENT = 100,
    CARTESIAN_UNSTABLE_DT = 101,   // dt is well-formed but violates the scheme's stability limit
    CARTESIAN_NOT_CONVERGED = 102, // implicit stage iteration failed, or the state stopped being finite
    CARTESIAN_INTERNAL_ERROR = 103 // allocation failure or other unexpected error
};

struct CartesianNdofSummary {
    double initial_energy;
    double final_energy;
    double max_energy_drift;
    double max_rel_energy_drift;
    uint64_t steps_executed;
};

/// Check a tape against `num_inputs` inputs. Tapes accepted here cannot make the evaluators read or write
/// out of bounds.
int32_t cartesian_applicate_validate_tape(const CartesianTapeView* tape, size_t num_inputs);

/// Integrate one N-DOF separable system H = T(p) + V(q) in place. `method` is the order: 2 (Stormer-Verlet),
/// 4 or 6 (Yoshida). `q` and `p` have length `dof`; `summary` may be null. Returns CARTESIAN_NOT_CONVERGED if the
/// final state is not finite; q, p and the summary (with a non-finite drift) are still written.
int32_t cartesian_applicate_integrate_separable(
    const CartesianTapeView* kinetic_p, const CartesianTapeView* potential_q, size_t dof, int32_t method,
    double* q, double* p, double dt, uint64_t steps, CartesianNdofSummary* summary);

/// The same for `count` trajectories in structure-of-arrays layout: coordinate d of trajectory i is
/// q[d * count + i]. `max_energy_drift` (length `count`) may be null. Returns CARTESIAN_NOT_CONVERGED if any
/// trajectory ends in a non-finite state; the trajectories are independent, so the finite ones remain valid.
int32_t cartesian_applicate_integrate_ensemble(
    const CartesianTapeView* kinetic_p, const CartesianTapeView* potential_q, size_t dof, size_t count,
    int32_t method, double* q, double* p, double dt, uint64_t steps, double* max_energy_drift);

/// Integrate a general, possibly non-separable H(q, p) with implicit Gauss-Legendre collocation of
/// order 4 or 6. The tape inputs are q_0..q_{N-1}, p_0..p_{N-1}. On failure q and p are left unchanged.
int32_t cartesian_applicate_integrate_hamiltonian(
    const CartesianTapeView* hamiltonian_qp, size_t dof, int32_t order, double* q, double* p, double dt, uint64_t steps,
    CartesianNdofSummary* summary);

/// Finite-time Lyapunov exponents of a separable system; `exponents` has length 2 * dof.
int32_t cartesian_applicate_lyapunov_spectrum(
    const CartesianTapeView* kinetic_p, const CartesianTapeView* potential_q, size_t dof, int32_t method,
    const double* q0, const double* p0, double dt, uint64_t steps, uint64_t transient_steps, double* exponents);

/// Time-step validators. Each returns CARTESIAN_OK if a step of size dt is stable, CARTESIAN_UNSTABLE_DT if
/// not, or CARTESIAN_INVALID_ARGUMENT for invalid parameters (including dt <= 0). `max_dt` may be null;
/// otherwise it receives the limit (possibly infinite, NaN for invalid parameters). The criteria are those
/// the C++ solvers enforce; see cartesian/cfl.hpp for the formulas and what they do not guarantee.
int32_t cartesian_applicate_cfl_wave2d(
    double dx, double dy, double wave_speed, double mass, double nonlinearity, double u_max, double dt, double* max_dt);
int32_t cartesian_applicate_cfl_maxwell2d(
    double dx, double dy, double epsilon, double mu, double dt, double* max_dt);
int32_t cartesian_applicate_cfl_heat2d(double dx, double dy, double diffusivity, double dt, double* max_dt);
int32_t cartesian_applicate_cfl_heat3d(
    double dx, double dy, double dz, double diffusivity, double dt, double* max_dt);
/// (u, v) is one local state; for a field, take the worst case over the grid.
int32_t cartesian_applicate_cfl_gray_scott2d(
    double dx, double du, double dv, double feed, double kill, double u, double v, double dt, double* max_dt);
/// `max_speed` bounds |u| + |v| over the grid.
int32_t cartesian_applicate_cfl_navier_stokes2d(double h, double viscosity, double max_speed, double dt, double* max_dt);
/// `k_max_squared` is the sum over axes of (pi / dx)^2.
int32_t cartesian_applicate_cfl_gross_pitaevskii(double k_max_squared, double dt, double* max_dt);

} // extern "C"
