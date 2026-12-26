#pragma once

#include "cartesian/gr_geodesic.hpp"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <numbers>
#include <stdexcept>

namespace cartesian::spissitude {

/// Equatorial Kerr rotating black hole metric in Boyer-Lindquist coordinates (G = c = 1,
/// signature (-, +, +, +)) with mass M > 0 and spin parameter a = J / M (|a| < M).
struct KerrMetric {
    double mass = 1.0;
    double spin = 0.0; // a in (-M, M); dimensionless spin a_* = a / M

    [[nodiscard]] double a_star() const noexcept { return spin / mass; }

    /// Outer event horizon r_+ = M + sqrt(M^2 - a^2).
    [[nodiscard]] double event_horizon_radius() const noexcept {
        return mass + std::sqrt(std::max(0.0, mass * mass - spin * spin));
    }

    /// Inner Cauchy horizon r_- = M - sqrt(M^2 - a^2).
    [[nodiscard]] double inner_horizon_radius() const noexcept {
        return mass - std::sqrt(std::max(0.0, mass * mass - spin * spin));
    }

    /// Equatorial static limit (ergosphere radius) r_ergo = 2M.
    [[nodiscard]] constexpr double ergosphere_radius() const noexcept { return 2.0 * mass; }

    /// Horizon function Delta(r) = r^2 - 2Mr + a^2.
    [[nodiscard]] constexpr double delta(double r) const noexcept {
        return r * r - 2.0 * mass * r + spin * spin;
    }

    /// Prograde (co-rotating, +) circular equatorial photon orbit radius:
    ///   r_ph^+ = 2M * (1 + cos((2/3) * acos(-a/M))).
    [[nodiscard]] double prograde_photon_radius() const noexcept {
        const double x = std::clamp(-spin / mass, -1.0, 1.0);
        return 2.0 * mass * (1.0 + std::cos((2.0 / 3.0) * std::acos(x)));
    }

    /// Retrograde (counter-rotating, -) circular equatorial photon orbit radius:
    ///   r_ph^- = 2M * (1 + cos((2/3) * acos(+a/M))).
    [[nodiscard]] double retrograde_photon_radius() const noexcept {
        const double x = std::clamp(spin / mass, -1.0, 1.0);
        return 2.0 * mass * (1.0 + std::cos((2.0 / 3.0) * std::acos(x)));
    }

    /// Bardeen-Press-Teukolsky (1972) equatorial ISCO radius (prograde if `prograde=true`, else retrograde).
    [[nodiscard]] double isco_radius(bool prograde) const noexcept {
        const double a_s = std::clamp(spin / mass, -1.0, 1.0);
        const double one_m_a2 = std::max(0.0, 1.0 - a_s * a_s);
        const double z1 = 1.0 + std::cbrt(one_m_a2) * (std::cbrt(1.0 + a_s) + std::cbrt(1.0 - a_s));
        const double z2 = std::sqrt(3.0 * a_s * a_s + z1 * z1);
        const double term = std::sqrt(std::max(0.0, (3.0 - z1) * (3.0 + z1 + 2.0 * z2)));
        return mass * (3.0 + z2 + (prograde ? -term : term));
    }

    /// Exact prograde critical impact parameter b_crit^+ = a + sqrt((r_ph^+)^3 / M) > 0.
    [[nodiscard]] double prograde_critical_impact_parameter() const noexcept {
        const double rp = prograde_photon_radius();
        return spin + std::sqrt((rp * rp * rp) / mass);
    }

    /// Exact retrograde critical impact parameter b_crit^- = a - sqrt((r_ph^-)^3 / M) < 0.
    [[nodiscard]] double retrograde_critical_impact_parameter() const noexcept {
        const double rm = retrograde_photon_radius();
        return spin - std::sqrt((rm * rm * rm) / mass);
    }
};

/// Equatorial Kerr null geodesic state in Boyer-Lindquist coordinates with Killing constants (E, L).
struct KerrNullState {
    double t = 0.0;
    double r = 0.0;
    double phi = 0.0;
    double ur = 0.0;
    double energy = 1.0;           // E
    double angular_momentum = 0.0; // L = b * E
};

struct KerrNullScatteringResult {
    double measured_deflection_rad = 0.0;
    double einstein_schwarzschild_rad = 0.0;
    double lense_thirring_2pn_rad = 0.0;
    double closest_approach_r = 0.0;
    double max_null_norm_drift = 0.0;
    double total_dphi = 0.0;
    uint64_t steps_executed = 0;
    bool captured_by_horizon = false;
    bool escaped_to_r_start = false;
    bool integration_failed = false; // see `photon_ray_failed`
};

/// Reconstruct exact Boyer-Lindquist u^t(r) from Killing constants (E, L).
[[nodiscard]] inline double kerr_ut(const KerrMetric& m, double r, double E, double L) noexcept {
    const double a = m.spin;
    const double d = m.delta(r);
    return ((r * r + a * a + (2.0 * a * a * m.mass) / r) * E - (2.0 * a * m.mass / r) * L) / d;
}

/// Reconstruct exact Boyer-Lindquist u^phi(r) from Killing constants (E, L).
[[nodiscard]] inline double kerr_uphi(const KerrMetric& m, double r, double E, double L) noexcept {
    const double a = m.spin;
    const double d = m.delta(r);
    return ((2.0 * a * m.mass / r) * E + (1.0 - (2.0 * m.mass) / r) * L) / d;
}

/// Evaluate exact equatorial Kerr metric 4-velocity contraction g_{mu nu} u^mu u^nu (0 for null rays).
[[nodiscard]] inline double kerr_null_norm(const KerrMetric& m, const KerrNullState& s) noexcept {
    const double r = s.r;
    const double a = m.spin;
    const double ut = kerr_ut(m, r, s.energy, s.angular_momentum);
    const double uphi = kerr_uphi(m, r, s.energy, s.angular_momentum);

    const double g_tt = -(1.0 - (2.0 * m.mass) / r);
    const double g_tphi = -(2.0 * a * m.mass) / r;
    const double g_phiphi = r * r + a * a + (2.0 * a * a * m.mass) / r;
    const double g_rr = (r * r) / m.delta(r);

    return g_tt * ut * ut + 2.0 * g_tphi * ut * uphi + g_phiphi * uphi * uphi + g_rr * s.ur * s.ur;
}

/// Exact equatorial Kerr null geodesic RHS: (dt/dl, dr/dl, dphi/dl, dur/dl).
[[nodiscard]] inline KerrNullState kerr_null_rhs(const KerrMetric& m, const KerrNullState& s) noexcept {
    const double r = s.r;
    const double inv_r = 1.0 / r;
    const double inv_r3 = inv_r * inv_r * inv_r;
    const double inv_r4 = inv_r3 * inv_r;
    const double E = s.energy;
    const double L = s.angular_momentum;
    const double a = m.spin;
    const double L_minus_aE = L - a * E;

    return KerrNullState{
        .t = kerr_ut(m, r, E, L),
        .r = s.ur,
        .phi = kerr_uphi(m, r, E, L),
        .ur = (L * L - a * a * E * E) * inv_r3 - 3.0 * m.mass * (L_minus_aE * L_minus_aE) * inv_r4,
        .energy = 0.0,
        .angular_momentum = 0.0,
    };
}

[[nodiscard]] inline KerrNullState kerr_null_add_scaled(
    const KerrNullState& base,
    const KerrNullState& deriv,
    double scale) noexcept {
    return KerrNullState{
        .t = base.t + scale * deriv.t,
        .r = base.r + scale * deriv.r,
        .phi = base.phi + scale * deriv.phi,
        .ur = base.ur + scale * deriv.ur,
        .energy = base.energy,
        .angular_momentum = base.angular_momentum,
    };
}

/// Classical 4th-order Runge-Kutta step for equatorial Kerr Boyer-Lindquist null geodesics.
/// If `min_stage_r` is given it receives the smallest radius at which the equations were evaluated.
[[nodiscard]] inline KerrNullState kerr_null_rk4_step(
    const KerrMetric& m,
    const KerrNullState& s,
    double dlambda,
    double* min_stage_r = nullptr) noexcept {
    const KerrNullState k1 = kerr_null_rhs(m, s);
    const KerrNullState s2 = kerr_null_add_scaled(s, k1, 0.5 * dlambda);
    const KerrNullState k2 = kerr_null_rhs(m, s2);
    const KerrNullState s3 = kerr_null_add_scaled(s, k2, 0.5 * dlambda);
    const KerrNullState k3 = kerr_null_rhs(m, s3);
    const KerrNullState s4 = kerr_null_add_scaled(s, k3, dlambda);
    const KerrNullState k4 = kerr_null_rhs(m, s4);
    if (min_stage_r != nullptr) {
        *min_stage_r = std::min({s.r, s2.r, s3.r, s4.r});
    }

    const double h6 = dlambda / 6.0;
    return KerrNullState{
        .t = s.t + h6 * (k1.t + 2.0 * k2.t + 2.0 * k3.t + k4.t),
        .r = s.r + h6 * (k1.r + 2.0 * k2.r + 2.0 * k3.r + k4.r),
        .phi = s.phi + h6 * (k1.phi + 2.0 * k2.phi + 2.0 * k3.phi + k4.phi),
        .ur = s.ur + h6 * (k1.ur + 2.0 * k2.ur + 2.0 * k3.ur + k4.ur),
        .energy = s.energy,
        .angular_momentum = s.angular_momentum,
    };
}

/// Initialize an equatorial Kerr photon at radius `r_start` with signed impact parameter `b = L / E`
/// (b > 0 prograde, b < 0 retrograde).
[[nodiscard]] inline KerrNullState make_kerr_scattering_null(
    const KerrMetric& m,
    double r_start,
    double impact_parameter,
    bool ingoing = true,
    double energy = 1.0) {
    if (!(m.mass > 0.0) || !(std::abs(m.spin) < m.mass)) {
        throw std::invalid_argument("KerrMetric requires mass > 0 and |spin| < mass");
    }
    if (!(r_start > m.event_horizon_radius()) || !(energy > 0.0)) {
        throw std::invalid_argument("Invalid r_start or energy for Kerr null geodesic");
    }
    const double L = impact_parameter * energy;
    const double a = m.spin;
    const double L_minus_aE = L - a * energy;
    const double ur_sq = energy * energy +
                         (a * a * energy * energy - L * L) / (r_start * r_start) +
                         (2.0 * m.mass * L_minus_aE * L_minus_aE) / (r_start * r_start * r_start);
    if (ur_sq < 0.0) {
        throw std::invalid_argument("Impact parameter exceeds radial turning point at r_start");
    }
    const double ur_mag = std::sqrt(ur_sq);
    return KerrNullState{
        .t = 0.0,
        .r = r_start,
        .phi = 0.0,
        .ur = ingoing ? -ur_mag : ur_mag,
        .energy = energy,
        .angular_momentum = L,
    };
}

/// Weak-field 2nd-order Kerr equatorial deflection angle including Lense-Thirring frame-dragging:
///   Delta_phi(b) = 4M/|b| + (15*pi/4)*(M/b)^2 - sgn(b) * 4*a*M / b^2.
[[nodiscard]] inline double kerr_weak_deflection_2pn(
    const KerrMetric& m,
    double signed_impact_parameter) noexcept {
    const double ab = std::abs(signed_impact_parameter);
    const double sgn = (signed_impact_parameter >= 0.0) ? 1.0 : -1.0;
    const double x = m.mass / ab;
    return 4.0 * x + 3.75 * std::numbers::pi * x * x - sgn * (4.0 * m.spin * m.mass) / (ab * ab);
}

/// Radius below which an ingoing equatorial photon with impact parameter of the given sign is
/// certain to be captured: min(stop_factor * r_+, midpoint of r_+ and the photon orbit for that
/// sign), and never less than r_+. An escaping photon turns outside its photon orbit, which for a prograde photon lies
/// within 1% of the horizon once |a| exceeds about 0.999 M, so a multiple of r_+ alone is wrong.
[[nodiscard]] inline double kerr_capture_radius(
    const KerrMetric& m,
    double signed_impact_parameter,
    double horizon_stop_factor = 1.01) noexcept {
    const double r_plus = m.event_horizon_radius();
    const double r_ph = (signed_impact_parameter >= 0.0) ? m.prograde_photon_radius() : m.retrograde_photon_radius();
    return std::clamp(horizon_stop_factor * r_plus, r_plus, 0.5 * (r_plus + r_ph));
}

/// Trace an equatorial Kerr photon from `r_start` with signed impact parameter `b = L / E`,
/// detecting horizon capture vs scattering deflection and monitoring g_{mu nu} u^mu u^nu = 0.
/// A ray spoiled by too large a step sets `integration_failed` (see `photon_ray_failed`).
[[nodiscard]] inline KerrNullScatteringResult trace_kerr_null_geodesic(
    const KerrMetric& m,
    double r_start,
    double signed_impact_parameter,
    double dlambda,
    uint64_t max_steps,
    double horizon_stop_factor = 1.01) {
    KerrNullState s = make_kerr_scattering_null(m, r_start, signed_impact_parameter, true, 1.0);
    const double horizon_limit = kerr_capture_radius(m, signed_impact_parameter, horizon_stop_factor);
    const double ab = std::abs(signed_impact_parameter);
    const double r_ph = (signed_impact_parameter >= 0.0) ? m.prograde_photon_radius() : m.retrograde_photon_radius();

    double max_norm_drift = std::abs(kerr_null_norm(m, s));
    double min_r = s.r;
    bool passed_periapsis = false;
    bool failed = false;
    uint64_t executed = 0;

    for (uint64_t step = 1; step <= max_steps; ++step) {
        executed = step;
        const KerrNullState prev = s;
        double min_stage_r = 0.0;
        const KerrNullState next = kerr_null_rk4_step(m, s, dlambda, &min_stage_r);
        if (!std::isfinite(next.r) || !(min_stage_r > horizon_limit) || next.r <= horizon_limit) {
            return KerrNullScatteringResult{
                .measured_deflection_rad = 0.0,
                .einstein_schwarzschild_rad = (4.0 * m.mass) / ab,
                .lense_thirring_2pn_rad = kerr_weak_deflection_2pn(m, signed_impact_parameter),
                .closest_approach_r = min_r,
                .max_null_norm_drift = max_norm_drift,
                .total_dphi = s.phi,
                .steps_executed = step,
                .captured_by_horizon = true,
                .escaped_to_r_start = false,
            };
        }
        s = next;
        min_r = std::min(min_r, s.r);
        max_norm_drift = std::max(max_norm_drift, std::abs(kerr_null_norm(m, s)));

        if (!passed_periapsis && prev.ur < 0.0 && s.ur >= 0.0) {
            passed_periapsis = true;
        }
        if (passed_periapsis && photon_ray_failed(min_r, r_ph, max_norm_drift)) {
            failed = true;
            break;
        }
        if (passed_periapsis && s.r >= r_start) {
            const double alpha = (r_start - prev.r) / (s.r - prev.r);
            const double phi_out = prev.phi + alpha * (s.phi - prev.phi);
            const double flat_dphi = std::numbers::pi - 2.0 * std::asin(ab / r_start);
            const double deflection = std::abs(phi_out) - flat_dphi;

            return KerrNullScatteringResult{
                .measured_deflection_rad = deflection,
                .einstein_schwarzschild_rad = (4.0 * m.mass) / ab,
                .lense_thirring_2pn_rad = kerr_weak_deflection_2pn(m, signed_impact_parameter),
                .closest_approach_r = min_r,
                .max_null_norm_drift = max_norm_drift,
                .total_dphi = phi_out,
                .steps_executed = step,
                .captured_by_horizon = false,
                .escaped_to_r_start = true,
            };
        }
    }

    return KerrNullScatteringResult{
        .measured_deflection_rad = 0.0,
        .einstein_schwarzschild_rad = (4.0 * m.mass) / ab,
        .lense_thirring_2pn_rad = kerr_weak_deflection_2pn(m, signed_impact_parameter),
        .closest_approach_r = min_r,
        .max_null_norm_drift = max_norm_drift,
        .total_dphi = s.phi,
        .steps_executed = executed,
        .captured_by_horizon = false,
        .escaped_to_r_start = false,
        .integration_failed = failed,
    };
}

/// Critical impact parameter found by bisection on the traced rays (positive for prograde = true,
/// negative otherwise), to be compared with the closed forms in `KerrMetric`.
[[nodiscard]] inline double bisect_kerr_critical_impact_parameter(
    const KerrMetric& m,
    bool prograde,
    double r_start,
    double dlambda,
    uint64_t max_steps) {
    const double exact = prograde ? m.prograde_critical_impact_parameter() : m.retrograde_critical_impact_parameter();
    double captured = 0.8 * exact;
    double escaping = 1.2 * exact;
    for (int i = 0; i < 60; ++i) {
        const double mid = 0.5 * (captured + escaping);
        if (mid == captured || mid == escaping) {
            break;
        }
        const KerrNullScatteringResult ray = trace_kerr_null_geodesic(m, r_start, mid, dlambda, max_steps);
        if (ray.captured_by_horizon == ray.escaped_to_r_start) {
            throw std::runtime_error("bisect_kerr_critical_impact_parameter: ray undecided; change the step or step limit");
        }
        (ray.captured_by_horizon ? captured : escaping) = mid;
    }
    return 0.5 * (captured + escaping);
}

} // namespace cartesian::spissitude
