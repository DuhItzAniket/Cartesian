#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <stdexcept>
#include <vector>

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

/// Hénon–Heiles Hamiltonian energy H(x, y, px, py).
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
/// Applies the Fréchet derivative of each Drift/Kick substep, so in exact arithmetic the tangent
/// evolution is the derivative of the discrete symplectic map. `NT` tangent vectors are advanced
/// along the same trajectory.
template <size_t NT>
void henon_heiles_yoshida4_tangent_step(
    HenonHeilesState& s,
    std::array<HenonHeilesTangent, NT>& tangents,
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
        for (HenonHeilesTangent& tz : tangents) {
            tz.dx += h * tz.dpx;
            tz.dy += h * tz.dpy;
        }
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
        for (HenonHeilesTangent& tz : tangents) {
            tz.dpx -= h * (v_xx * tz.dx + v_xy * tz.dy);
            tz.dpy -= h * (v_xy * tz.dx + v_yy * tz.dy);
        }
    };

    drift(c[0] * dt);
    kick(d[0] * dt);
    drift(c[1] * dt);
    kick(d[1] * dt);
    drift(c[2] * dt);
    kick(d[2] * dt);
    drift(c[3] * dt);
}

inline void henon_heiles_yoshida4_tangent_step(
    HenonHeilesState& s,
    HenonHeilesTangent& tz,
    double dt,
    double lambda = 1.0) noexcept {
    std::array<HenonHeilesTangent, 1> one{tz};
    henon_heiles_yoshida4_tangent_step(s, one, dt, lambda);
    tz = one[0];
}

/// Benettin finite-time estimate of the maximal Lyapunov exponent for one initial tangent vector:
/// `sum(log(||delta_z||)) / T`, renormalizing every `renorm_steps`.
///
/// This is a finite-time value and depends on the initial tangent. For a regular orbit the
/// exponent is 0 and the returned number is a residual of order ln(T)/T whose size and sign
/// carry no information; ratios to it are meaningless. Use `lyapunov_convergence` to report an
/// exponent with evidence of convergence.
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

/// Finite-time Lyapunov exponent at increasing times.
///
/// lambda(T) = ln(||DPhi_T||_F) / T with the Frobenius norm of the full 4x4 tangent map, so there is
/// no dependence on an initial tangent vector. The map is symplectic, hence its norm is at least
/// 2 and lambda(T) > 0 for every orbit; only the behaviour as T grows distinguishes them:
///  - regular (quasi-periodic) motion: the norm grows linearly, lambda(T) -> 0 like ln(T)/T and
///    `growth_exponent` = d ln||DPhi|| / d ln T is close to 1;
///  - chaotic motion: lambda(T) tends to a positive constant.
struct LyapunovCheckpoint {
    double time = 0.0;
    double lambda = 0.0;          // ln ||DPhi_T||_F / T
    double log_norm = 0.0;        // ln ||DPhi_T||_F
    double growth_exponent = 0.0; // slope of log_norm against ln T since the previous checkpoint (0 for the first)
};

struct LyapunovConvergence {
    std::vector<LyapunovCheckpoint> checkpoints;
    double block_mean = 0.0;           // mean local exponent over the blocks, first block discarded
    double block_standard_error = 0.0; // standard error of that mean, treating blocks as independent
    size_t blocks_used = 0;
    double max_energy_drift = 0.0;
};

/// Evaluate lambda(T) at `times` (strictly increasing, positive) along one trajectory, and the
/// mean and standard error of the growth rate over `blocks` equal time blocks. For a chaotic
/// orbit the standard error measures the statistical uncertainty of the exponent along this
/// trajectory; it says nothing about other initial conditions or about sticking to regular
/// islands on time scales longer than the run.
[[nodiscard]] inline LyapunovConvergence lyapunov_convergence(
    const HenonHeilesState& initial,
    double dt,
    const std::vector<double>& times,
    size_t blocks = 20,
    double lambda = 1.0) {
    if (!(dt > 0.0) || times.empty() || blocks < 3) {
        throw std::invalid_argument("lyapunov_convergence requires dt > 0, at least one time and at least 3 blocks");
    }
    std::vector<uint64_t> marks;
    for (double t : times) {
        const uint64_t n = (t > 0.0) ? static_cast<uint64_t>(std::llround(t / dt)) : 0;
        if (n == 0 || (!marks.empty() && n <= marks.back())) {
            throw std::invalid_argument("lyapunov_convergence requires positive, strictly increasing times");
        }
        marks.push_back(n);
    }
    const uint64_t total = marks.back();
    if (total < blocks) {
        throw std::invalid_argument("lyapunov_convergence requires at least one step per block");
    }

    HenonHeilesState s = initial;
    std::array<HenonHeilesTangent, 4> map{
        HenonHeilesTangent{1.0, 0.0, 0.0, 0.0}, HenonHeilesTangent{0.0, 1.0, 0.0, 0.0},
        HenonHeilesTangent{0.0, 0.0, 1.0, 0.0}, HenonHeilesTangent{0.0, 0.0, 0.0, 1.0}};
    double log_scale = 0.0; // the true map is exp(log_scale) * map
    const auto log_norm = [&]() {
        double sq = 0.0;
        for (const auto& t : map) sq += t.dx * t.dx + t.dy * t.dy + t.dpx * t.dpx + t.dpy * t.dpy;
        return 0.5 * std::log(sq);
    };

    LyapunovConvergence out;
    const double e0 = henon_heiles_energy(s, lambda);
    std::vector<double> block_log{0.0};
    size_t next_mark = 0;
    size_t next_block = 1;
    for (uint64_t step = 1; step <= total; ++step) {
        henon_heiles_yoshida4_tangent_step(s, map, dt, lambda);
        const bool at_mark = (step == marks[next_mark]);
        const bool at_block = (step == total / blocks * next_block) && next_block <= blocks;
        if (step % 100 != 0 && !at_mark && !at_block) {
            continue;
        }
        const double ln = log_norm();
        const double inv = std::exp(-ln);
        for (auto& t : map) {
            t.dx *= inv;
            t.dy *= inv;
            t.dpx *= inv;
            t.dpy *= inv;
        }
        log_scale += ln;
        out.max_energy_drift = std::max(out.max_energy_drift, std::abs(henon_heiles_energy(s, lambda) - e0));
        if (at_mark) {
            const double t = static_cast<double>(step) * dt;
            double growth = 0.0;
            if (!out.checkpoints.empty()) {
                const LyapunovCheckpoint& p = out.checkpoints.back();
                growth = (log_scale - p.log_norm) / std::log(t / p.time);
            }
            out.checkpoints.push_back(LyapunovCheckpoint{t, log_scale / t, log_scale, growth});
            ++next_mark;
        }
        if (at_block) {
            block_log.push_back(log_scale);
            ++next_block;
        }
    }

    const double block_time = static_cast<double>(total / blocks) * dt;
    std::vector<double> rates;
    for (size_t i = 2; i < block_log.size(); ++i) rates.push_back((block_log[i] - block_log[i - 1]) / block_time);
    out.blocks_used = rates.size();
    for (double r : rates) out.block_mean += r / static_cast<double>(rates.size());
    double var = 0.0;
    for (double r : rates) var += (r - out.block_mean) * (r - out.block_mean);
    const double n = static_cast<double>(rates.size());
    out.block_standard_error = std::sqrt(var / (n * (n - 1.0)));
    return out;
}

} // namespace cartesian::spissitude
