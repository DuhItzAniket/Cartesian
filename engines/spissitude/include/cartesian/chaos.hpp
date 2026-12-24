#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <stdexcept>

namespace cartesian::spissitude {

/// 2-DOF Canonical Phase-Space State for the Hénon–Heiles Hamiltonian system:
///   H(x, y, px, py) = 0.5*(px^2 + py^2) + 0.5*(x^2 + y^2) + lambda*(x^2*y - y^3/3).
struct HenonHeilesState {
    double x = 0.0;
    double y = 0.0;
    double px = 0.0;
    double py = 0.0;
};

/// Linearized tangent-space deviation vector delta_z = (dx, dy, dpx, dpy).
struct HenonHeilesTangent {
    double dx = 1.0;
    double dy = 0.0;
    double dpx = 0.0;
    double dpy = 0.0;

    [[nodiscard]] double norm() const noexcept {
        return std::sqrt(dx * dx + dy * dy + dpx * dpx + dpy * dpy);
    }

    void normalize() noexcept {
        const double n = norm();
        if (n > 0.0) {
            const double inv = 1.0 / n;
            dx *= inv;
            dy *= inv;
            dpx *= inv;
            dpy *= inv;
        }
    }
};

struct LyapunovSummary {
    HenonHeilesState final_state{};
    double initial_energy = 0.0;
    double final_energy = 0.0;
    double max_energy_drift = 0.0;
    double max_lyapunov_exponent = 0.0;
    double total_time = 0.0;
    uint64_t steps_executed = 0;
    uint64_t poincare_crossings = 0; // x = 0 with px > 0
};

/// Exact Hénon–Heiles Hamiltonian energy H(x, y, px, py).
[[nodiscard]] inline double henon_heiles_energy(
    const HenonHeilesState& s,
    double lambda = 1.0) noexcept {
    const double T = 0.5 * (s.px * s.px + s.py * s.py);
    const double V = 0.5 * (s.x * s.x + s.y * s.y) +
                     lambda * (s.x * s.x * s.y - (s.y * s.y * s.y) / 3.0);
    return T + V;
}

/// Construct an exact initial state on the x = 0 Poincaré slice with given energy E, y0, py0.
[[nodiscard]] inline HenonHeilesState make_henon_heiles_state(
    double energy,
    double y0,
    double py0,
    double lambda = 1.0) {
    const double v0 = 0.5 * y0 * y0 - (lambda / 3.0) * y0 * y0 * y0;
    const double px_sq = 2.0 * (energy - v0) - py0 * py0;
    if (px_sq < 0.0) {
        throw std::invalid_argument("Requested Hénon–Heiles (E, y0, py0) lies in forbidden region (px^2 < 0)");
    }
    return HenonHeilesState{
        .x = 0.0,
        .y = y0,
        .px = std::sqrt(px_sq),
        .py = py0,
    };
}

/// Single 4th-Order Yoshida (1990) Symplectic Tangent-Map step for Hénon–Heiles + variational tangent vector.
/// Applies the exact Fréchet derivative of each Drift/Kick substep so both the trajectory
/// and the tangent-space evolution remain strictly symplectic!
inline void henon_heiles_yoshida4_tangent_step(
    HenonHeilesState& s,
    HenonHeilesTangent& tz,
    double dt,
    double lambda = 1.0) noexcept {
    constexpr double cbrt2 = 1.2599210498948731647672106072782;
    constexpr double w1 = 1.0 / (2.0 - cbrt2);
    constexpr double w0 = -cbrt2 / (2.0 - cbrt2);

    constexpr double c[4] = {0.5 * w1, 0.5 * (w0 + w1), 0.5 * (w0 + w1), 0.5 * w1};
    constexpr double d[3] = {w1, w0, w1};

    auto drift = [&](double h) noexcept {
        s.x += h * s.px;
        s.y += h * s.py;
        tz.dx += h * tz.dpx;
        tz.dy += h * tz.dpy;
    };

    auto kick = [&](double h) noexcept {
        // Base trajectory forces: F = -grad V
        const double fx = -s.x - 2.0 * lambda * s.x * s.y;
        const double fy = -s.y - lambda * (s.x * s.x - s.y * s.y);
        s.px += h * fx;
        s.py += h * fy;

        // Variational tangent forces: d(dp)/dt = -Hess(V) * dq
        const double v_xx = 1.0 + 2.0 * lambda * s.y;
        const double v_xy = 2.0 * lambda * s.x;
        const double v_yy = 1.0 - 2.0 * lambda * s.y;
        const double dfx = -(v_xx * tz.dx + v_xy * tz.dy);
        const double dfy = -(v_xy * tz.dx + v_yy * tz.dy);
        tz.dpx += h * dfx;
        tz.dpy += h * dfy;
    };

    drift(c[0] * dt);
    kick(d[0] * dt);
    drift(c[1] * dt);
    kick(d[1] * dt);
    drift(c[2] * dt);
    kick(d[2] * dt);
    drift(c[3] * dt);
}

/// Benettin Maximal Lyapunov Exponent (MLE) estimator via 4th-order symplectic tangent map.
/// Periodically renormalizes the tangent vector every `renorm_steps` to avoid overflow/underflow
/// and accumulates `sum(log(||delta_z||)) / T`.
[[nodiscard]] inline LyapunovSummary estimate_henon_heiles_lyapunov(
    const HenonHeilesState& initial,
    double dt,
    uint64_t total_steps,
    uint64_t renorm_steps = 50,
    double lambda = 1.0,
    HenonHeilesTangent initial_tangent = {1.0, 0.0, 0.0, 0.0}) {
    if (!(dt > 0.0) || total_steps == 0 || renorm_steps == 0) {
        throw std::invalid_argument("estimate_henon_heiles_lyapunov requires dt > 0, total_steps > 0, renorm_steps > 0");
    }

    HenonHeilesState s = initial;
    HenonHeilesTangent tz = initial_tangent;
    tz.normalize();

    const double e0 = henon_heiles_energy(s, lambda);
    double max_e_drift = 0.0;
    double log_stretch_sum = 0.0;
    uint64_t poincare_crossings = 0;

    for (uint64_t step = 1; step <= total_steps; ++step) {
        const double prev_x = s.x;
        henon_heiles_yoshida4_tangent_step(s, tz, dt, lambda);

        if (prev_x < 0.0 && s.x >= 0.0 && s.px > 0.0) {
            ++poincare_crossings;
        }

        if ((step % renorm_steps) == 0 || step == total_steps) {
            const double norm = tz.norm();
            if (norm > 0.0) {
                log_stretch_sum += std::log(norm);
                tz.normalize();
            }
            const double drift = std::abs(henon_heiles_energy(s, lambda) - e0);
            max_e_drift = std::max(max_e_drift, drift);
        }
    }

    const double ef = henon_heiles_energy(s, lambda);
    max_e_drift = std::max(max_e_drift, std::abs(ef - e0));
    const double total_time = static_cast<double>(total_steps) * dt;

    return LyapunovSummary{
        .final_state = s,
        .initial_energy = e0,
        .final_energy = ef,
        .max_energy_drift = max_e_drift,
        .max_lyapunov_exponent = log_stretch_sum / total_time,
        .total_time = total_time,
        .steps_executed = total_steps,
        .poincare_crossings = poincare_crossings,
    };
}

} // namespace cartesian::spissitude
