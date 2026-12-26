#include "cartesian/applicate_capi.hpp"

#include "cartesian/cfl.hpp"
#include "cartesian/symplectic.hpp"
#include "cartesian/symplectic_implicit.hpp"
#include "cartesian/trajectory_analysis.hpp"

#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>

namespace {

using namespace cartesian::applicate;

constexpr double kNan = std::numeric_limits<double>::quiet_NaN();

int32_t tape_status(const CartesianTapeView* tape, size_t num_inputs) noexcept {
    return static_cast<int32_t>(tape == nullptr ? TapeStatus::NullPointer : validate_tape(*tape, num_inputs));
}

/// Run `body` and translate exceptions into status codes.
template <class F>
int32_t guarded(F&& body) noexcept {
    try {
        body();
        return CARTESIAN_OK;
    } catch (const std::invalid_argument&) {
        return CARTESIAN_INVALID_ARGUMENT;
    } catch (const std::runtime_error&) {
        return CARTESIAN_NOT_CONVERGED;
    } catch (...) {
        return CARTESIAN_INTERNAL_ERROR;
    }
}

/// Checks shared by the separable-system entry points; CARTESIAN_OK if usable.
int32_t check_separable(const CartesianTapeView* t, const CartesianTapeView* v, size_t dof, const double* q,
                        const double* p, double dt) noexcept {
    // The first condition also keeps dof * count and 2 * dof far from overflow: a tape addresses at most
    // 65536 registers, so larger systems cannot use all their inputs.
    if (dof == 0 || dof > 65536 || q == nullptr || p == nullptr || !std::isfinite(dt)) {
        return CARTESIAN_INVALID_ARGUMENT;
    }
    const int32_t s = tape_status(t, dof);
    return (s != CARTESIAN_OK) ? s : tape_status(v, dof);
}

void write_summary(CartesianNdofSummary* out, const NdofSummary& s) noexcept {
    if (out != nullptr) {
        *out = {s.initial_energy, s.final_energy, s.max_energy_drift, s.max_rel_energy_drift, s.steps_executed};
    }
}

/// CARTESIAN_NOT_CONVERGED if the final state contains an infinity or NaN.
int32_t finite_status(int32_t status, const double* q, const double* p, size_t n) noexcept {
    if (status != CARTESIAN_OK) {
        return status;
    }
    const double worst = nan_max(max_abs({q, n}), max_abs({p, n}));
    return (worst == worst) ? CARTESIAN_OK : CARTESIAN_NOT_CONVERGED;
}

int32_t cfl_status(double dt, double limit, bool strict, double* max_dt) noexcept {
    if (max_dt != nullptr) {
        *max_dt = limit;
    }
    if (limit != limit || !(dt > 0.0) || !std::isfinite(dt)) {
        return CARTESIAN_INVALID_ARGUMENT;
    }
    return cfl::accepts(dt, limit, strict) ? CARTESIAN_OK : CARTESIAN_UNSTABLE_DT;
}

} // namespace

extern "C" {

double cartesian_applicate_eval_scalar(const CartesianTapeView* tape, const double* inputs, size_t num_inputs) {
    if ((inputs == nullptr && num_inputs != 0) || tape_status(tape, num_inputs) != CARTESIAN_OK) {
        return kNan;
    }
    double value = kNan;
    guarded([&] { value = eval_scalar(*tape, {inputs, num_inputs}); });
    return value;
}

void cartesian_applicate_eval_dual(
    const CartesianTapeView* tape,
    const double* inputs,
    size_t num_inputs,
    size_t deriv_idx,
    double* out_val,
    double* out_der) {
    Dual d{kNan, kNan};
    if ((inputs != nullptr || num_inputs == 0) && deriv_idx < num_inputs && tape_status(tape, num_inputs) == CARTESIAN_OK) {
        guarded([&] { d = eval_dual(*tape, {inputs, num_inputs}, deriv_idx); });
    }
    if (out_val != nullptr) {
        *out_val = d.val;
    }
    if (out_der != nullptr) {
        *out_der = d.der;
    }
}

SymplecticSummary cartesian_applicate_yoshida4(
    const CartesianTapeView* kinetic_p_tape,
    const CartesianTapeView* potential_q_tape,
    double q0,
    double p0,
    double dt,
    uint64_t steps) {
    SymplecticSummary out{kNan, kNan, kNan, kNan, kNan, 0};
    if (kinetic_p_tape != nullptr && potential_q_tape != nullptr) {
        guarded([&] { out = integrate_yoshida4(*kinetic_p_tape, *potential_q_tape, q0, p0, dt, steps); });
    }
    return out;
}

int32_t cartesian_applicate_validate_tape(const CartesianTapeView* tape, size_t num_inputs) {
    return tape_status(tape, num_inputs);
}

int32_t cartesian_applicate_integrate_separable(
    const CartesianTapeView* kinetic_p, const CartesianTapeView* potential_q, size_t dof, int32_t method,
    double* q, double* p, double dt, uint64_t steps, CartesianNdofSummary* summary) {
    if (const int32_t s = check_separable(kinetic_p, potential_q, dof, q, p, dt); s != CARTESIAN_OK) {
        return s;
    }
    const int32_t status = guarded([&] {
        write_summary(summary, integrate_separable(*kinetic_p, *potential_q, static_cast<SymplecticMethod>(method),
                                                   {q, dof}, {p, dof}, dt, steps));
    });
    return finite_status(status, q, p, dof);
}

int32_t cartesian_applicate_integrate_ensemble(
    const CartesianTapeView* kinetic_p, const CartesianTapeView* potential_q, size_t dof, size_t count,
    int32_t method, double* q, double* p, double dt, uint64_t steps, double* max_energy_drift) {
    if (const int32_t s = check_separable(kinetic_p, potential_q, dof, q, p, dt); s != CARTESIAN_OK) {
        return s;
    }
    if (count > std::numeric_limits<size_t>::max() / (sizeof(double) * dof)) {
        return CARTESIAN_INVALID_ARGUMENT;
    }
    const int32_t status = guarded([&] {
        TrajectoryEnsemble ensemble(*kinetic_p, *potential_q, dof, count);
        std::copy_n(q, dof * count, ensemble.q().begin());
        std::copy_n(p, dof * count, ensemble.p().begin());
        const auto drift = ensemble.integrate(static_cast<SymplecticMethod>(method), dt, steps);
        std::copy(ensemble.q().begin(), ensemble.q().end(), q);
        std::copy(ensemble.p().begin(), ensemble.p().end(), p);
        if (max_energy_drift != nullptr) {
            std::copy(drift.begin(), drift.end(), max_energy_drift);
        }
    });
    return finite_status(status, q, p, dof * count);
}

int32_t cartesian_applicate_integrate_hamiltonian(
    const CartesianTapeView* hamiltonian_qp, size_t dof, int32_t order, double* q, double* p, double dt, uint64_t steps,
    CartesianNdofSummary* summary) {
    if (dof == 0 || dof > 65536 || q == nullptr || p == nullptr) {
        return CARTESIAN_INVALID_ARGUMENT;
    }
    if (const int32_t s = tape_status(hamiltonian_qp, 2 * dof); s != CARTESIAN_OK) {
        return s;
    }
    return guarded([&] {
        GaussLegendreIntegrator solver(*hamiltonian_qp, dof, order);
        write_summary(summary, solver.integrate({q, dof}, {p, dof}, dt, steps));
    });
}

int32_t cartesian_applicate_lyapunov_spectrum(
    const CartesianTapeView* kinetic_p, const CartesianTapeView* potential_q, size_t dof, int32_t method,
    const double* q0, const double* p0, double dt, uint64_t steps, uint64_t transient_steps, double* exponents) {
    if (const int32_t s = check_separable(kinetic_p, potential_q, dof, q0, p0, dt); s != CARTESIAN_OK) {
        return s;
    }
    if (exponents == nullptr) {
        return CARTESIAN_INVALID_ARGUMENT;
    }
    return guarded([&] {
        const auto spectrum = lyapunov_spectrum(*kinetic_p, *potential_q, {q0, dof}, {p0, dof},
                                                static_cast<SymplecticMethod>(method), dt, steps, transient_steps);
        std::copy(spectrum.begin(), spectrum.end(), exponents);
    });
}

int32_t cartesian_applicate_cfl_wave2d(
    double dx, double dy, double wave_speed, double mass, double nonlinearity, double u_max, double dt, double* max_dt) {
    return cfl_status(dt, cfl::wave2d(dx, dy, wave_speed, mass, nonlinearity, u_max), true, max_dt);
}

int32_t cartesian_applicate_cfl_maxwell2d(double dx, double dy, double epsilon, double mu, double dt, double* max_dt) {
    return cfl_status(dt, cfl::maxwell2d(dx, dy, epsilon, mu), true, max_dt);
}

int32_t cartesian_applicate_cfl_heat2d(double dx, double dy, double diffusivity, double dt, double* max_dt) {
    return cfl_status(dt, cfl::heat2d(dx, dy, diffusivity), false, max_dt);
}

int32_t cartesian_applicate_cfl_heat3d(
    double dx, double dy, double dz, double diffusivity, double dt, double* max_dt) {
    return cfl_status(dt, cfl::heat3d(dx, dy, dz, diffusivity), false, max_dt);
}

int32_t cartesian_applicate_cfl_gray_scott2d(
    double dx, double du, double dv, double feed, double kill, double u, double v, double dt, double* max_dt) {
    return cfl_status(dt, cfl::gray_scott2d(dx, du, dv, feed, kill, u, v), false, max_dt);
}

int32_t cartesian_applicate_cfl_navier_stokes2d(double h, double viscosity, double max_speed, double dt, double* max_dt) {
    return cfl_status(dt, cfl::advection_diffusion_rk4_2d(h, viscosity, max_speed), false, max_dt);
}

int32_t cartesian_applicate_cfl_gross_pitaevskii(double k_max_squared, double dt, double* max_dt) {
    return cfl_status(dt, cfl::gross_pitaevskii(k_max_squared), true, max_dt);
}

} // extern "C"
