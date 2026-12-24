#pragma once

#include "cartesian/tape_vm.hpp"

#include <cmath>
#include <cstdint>

namespace cartesian::applicate {

/// 4th-Order Yoshida (1990) Symplectic Integrator for separable Hamiltonians H(q, p) = T(p) + V(q).
/// Preserves phase-space symplectic 2-form dp ^ dq exactly and bounds energy drift to O(dt^4)
/// with zero secular energy growth over millions of periods!
inline SymplecticSummary integrate_yoshida4(
    const CartesianTapeView& kinetic_p_tape,
    const CartesianTapeView& potential_q_tape,
    double q0,
    double p0,
    double dt,
    uint64_t steps) noexcept {
    constexpr double cbrt2 = 1.2599210498948731647672106072782; // 2^(1/3)
    constexpr double w1 = 1.0 / (2.0 - cbrt2);
    constexpr double w0 = -cbrt2 / (2.0 - cbrt2);

    constexpr double c[4] = {0.5 * w1, 0.5 * (w0 + w1), 0.5 * (w0 + w1), 0.5 * w1};
    constexpr double d[3] = {w1, w0, w1};

    auto eval_energy = [&](double q, double p) noexcept -> double {
        const double q_arr[1] = {q};
        const double p_arr[1] = {p};
        return eval_scalar(kinetic_p_tape, p_arr) + eval_scalar(potential_q_tape, q_arr);
    };

    auto dT_dp = [&](double p) noexcept -> double {
        const double p_arr[1] = {p};
        return eval_dual(kinetic_p_tape, p_arr, 0).der;
    };

    auto dV_dq = [&](double q) noexcept -> double {
        const double q_arr[1] = {q};
        return eval_dual(potential_q_tape, q_arr, 0).der;
    };

    double q = q0;
    double p = p0;
    const double e0 = eval_energy(q, p);
    double max_drift = 0.0;

    for (uint64_t s = 0; s < steps; ++s) {
        q += c[0] * dt * dT_dp(p);
        p -= d[0] * dt * dV_dq(q);
        q += c[1] * dt * dT_dp(p);
        p -= d[1] * dt * dV_dq(q);
        q += c[2] * dt * dT_dp(p);
        p -= d[2] * dt * dV_dq(q);
        q += c[3] * dt * dT_dp(p);

        // Monitor energy conservation periodically (and on final step)
        if ((s & 63ULL) == 0 || s + 1 == steps) {
            const double drift = std::abs(eval_energy(q, p) - e0);
            if (drift > max_drift) {
                max_drift = drift;
            }
        }
    }

    const double ef = eval_energy(q, p);
    const double final_drift = std::abs(ef - e0);
    if (final_drift > max_drift) {
        max_drift = final_drift;
    }

    return SymplecticSummary{
        .final_q = q,
        .final_p = p,
        .initial_energy = e0,
        .final_energy = ef,
        .max_energy_drift = max_drift,
        .steps_executed = steps,
    };
}

} // namespace cartesian::applicate
