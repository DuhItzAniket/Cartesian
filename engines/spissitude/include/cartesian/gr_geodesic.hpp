#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <numbers>
#include <stdexcept>

namespace cartesian::spissitude {

enum class GeodesicKind : uint8_t {
    Timelike, // Massive particle: g_{mu nu} u^mu u^nu = -1
    Null,     // Photon / massless ray: g_{mu nu} u^mu u^nu = 0
};

/// Schwarzschild black hole spacetime geometry in geometric units (G = c = 1)
/// with metric signature (-, +, +, +):
///   ds^2 = -f(r) dt^2 + f(r)^(-1) dr^2 + r^2 (dtheta^2 + sin^2(theta) dphi^2),
///   f(r) = 1 - r_s / r = 1 - 2M / r.
struct SchwarzschildMetric {
    double mass = 1.0;

    [[nodiscard]] constexpr double r_s() const noexcept { return 2.0 * mass; }
    [[nodiscard]] constexpr double photon_sphere_radius() const noexcept { return 1.5 * r_s(); } // 3M
    [[nodiscard]] constexpr double isco_radius() const noexcept { return 3.0 * r_s(); }          // 6M

    /// Critical impact parameter separating photon capture (b < b_crit) from scattering (b > b_crit):
    ///   b_crit = (3 * sqrt(3) / 2) * r_s = 3 * sqrt(3) * M.
    [[nodiscard]] double critical_impact_parameter() const noexcept {
        return 1.5 * std::sqrt(3.0) * r_s();
    }

    [[nodiscard]] constexpr double f(double r) const noexcept { return 1.0 - r_s() / r; }
};

/// Equatorial (theta = pi/2, u^theta = 0) Schwarzschild geodesic state:
///   (t, r, phi, u^t, u^r, u^phi) where u^mu = dx^mu / dlambda.
struct GeodesicState {
    double t = 0.0;
    double r = 0.0;
    double phi = 0.0;
    double ut = 0.0;
    double ur = 0.0;
    double uphi = 0.0;
};

/// Exact Killing & metric-norm invariants along an equatorial Schwarzschild geodesic.
struct GeodesicInvariants {
    double norm = 0.0;             // g_{mu nu} u^mu u^nu (-1 timelike, 0 null)
    double energy = 0.0;           // E = -g_{tt} u^t = (1 - r_s / r) u^t
    double angular_momentum = 0.0; // L = g_{phi phi} u^phi = r^2 u^phi
};

struct GeodesicSummary {
    GeodesicState final_state{};
    GeodesicInvariants initial_invariants{};
    GeodesicInvariants final_invariants{};
    double max_norm_drift = 0.0;
    double max_energy_drift = 0.0;
    double max_angular_momentum_drift = 0.0;
    double min_r = 0.0;
    double max_r = 0.0;
    double total_dphi = 0.0;
    uint64_t steps_executed = 0;
    bool captured_by_horizon = false;
};

struct PerihelionPrecessionResult {
    double measured_precession_rad = 0.0;
    double einstein_approx_rad = 0.0;
    double radial_period_tau = 0.0;
    double coordinate_period_t = 0.0;
    double measured_aphelion_r = 0.0;
    double measured_return_perihelion_r = 0.0;
    double max_norm_drift = 0.0;
    double max_energy_drift = 0.0;
    double max_angular_momentum_drift = 0.0;
    uint64_t steps_executed = 0;
    bool completed_orbit = false;
};

struct LightDeflectionResult {
    double measured_deflection_rad = 0.0;
    double einstein_approx_rad = 0.0;
    double post_newtonian_rad = 0.0;
    double closest_approach_r = 0.0;
    double max_norm_drift = 0.0;
    double max_energy_drift = 0.0;
    double max_angular_momentum_drift = 0.0;
    uint64_t steps_executed = 0;
    bool captured_by_horizon = false;
    bool escaped_to_r_start = false;
};

/// Compute exact spacetime 4-velocity normalization and Killing invariants (E, L).
[[nodiscard]] inline GeodesicInvariants compute_invariants(
    const SchwarzschildMetric& metric,
    const GeodesicState& s) noexcept {
    const double fr = metric.f(s.r);
    const double norm = -fr * s.ut * s.ut + (s.ur * s.ur) / fr + (s.r * s.r) * s.uphi * s.uphi;
    const double energy = fr * s.ut;
    const double angular_momentum = (s.r * s.r) * s.uphi;
    return GeodesicInvariants{
        .norm = norm,
        .energy = energy,
        .angular_momentum = angular_momentum,
    };
}

/// Exact equatorial Schwarzschild geodesic equations: d(x^mu, u^mu)/dlambda.
[[nodiscard]] inline GeodesicState geodesic_rhs(
    const SchwarzschildMetric& metric,
    const GeodesicState& s) noexcept {
    const double rs = metric.r_s();
    const double r = s.r;
    const double r_minus_rs = r - rs;
    const double inv_r = 1.0 / r;
    const double inv_r_rmrs = 1.0 / (r * r_minus_rs);

    const double dut = -rs * inv_r_rmrs * s.ut * s.ur;
    const double dur = -0.5 * rs * r_minus_rs * (inv_r * inv_r * inv_r) * (s.ut * s.ut) +
                       0.5 * rs * inv_r_rmrs * (s.ur * s.ur) +
                       r_minus_rs * (s.uphi * s.uphi);
    const double duphi = -2.0 * inv_r * s.ur * s.uphi;

    return GeodesicState{
        .t = s.ut,
        .r = s.ur,
        .phi = s.uphi,
        .ut = dut,
        .ur = dur,
        .uphi = duphi,
    };
}

[[nodiscard]] inline GeodesicState state_add_scaled(
    const GeodesicState& base,
    const GeodesicState& deriv,
    double scale) noexcept {
    return GeodesicState{
        .t = base.t + scale * deriv.t,
        .r = base.r + scale * deriv.r,
        .phi = base.phi + scale * deriv.phi,
        .ut = base.ut + scale * deriv.ut,
        .ur = base.ur + scale * deriv.ur,
        .uphi = base.uphi + scale * deriv.uphi,
    };
}

/// Classical 4th-order Runge-Kutta step for the equatorial Schwarzschild geodesic equations.
[[nodiscard]] inline GeodesicState rk4_step(
    const SchwarzschildMetric& metric,
    const GeodesicState& s,
    double dlambda) noexcept {
    const GeodesicState k1 = geodesic_rhs(metric, s);
    const GeodesicState k2 = geodesic_rhs(metric, state_add_scaled(s, k1, 0.5 * dlambda));
    const GeodesicState k3 = geodesic_rhs(metric, state_add_scaled(s, k2, 0.5 * dlambda));
    const GeodesicState k4 = geodesic_rhs(metric, state_add_scaled(s, k3, dlambda));

    const double h6 = dlambda / 6.0;
    return GeodesicState{
        .t = s.t + h6 * (k1.t + 2.0 * k2.t + 2.0 * k3.t + k4.t),
        .r = s.r + h6 * (k1.r + 2.0 * k2.r + 2.0 * k3.r + k4.r),
        .phi = s.phi + h6 * (k1.phi + 2.0 * k2.phi + 2.0 * k3.phi + k4.phi),
        .ut = s.ut + h6 * (k1.ut + 2.0 * k2.ut + 2.0 * k3.ut + k4.ut),
        .ur = s.ur + h6 * (k1.ur + 2.0 * k2.ur + 2.0 * k3.ur + k4.ur),
        .uphi = s.uphi + h6 * (k1.uphi + 2.0 * k2.uphi + 2.0 * k3.uphi + k4.uphi),
    };
}

/// Construct an exact circular timelike geodesic at radius r0 > 1.5 r_s (stable for r0 >= 3 r_s = 6M).
[[nodiscard]] inline GeodesicState make_circular_timelike(
    const SchwarzschildMetric& metric,
    double r0) {
    if (!(metric.mass > 0.0) || !(r0 > metric.photon_sphere_radius())) {
        throw std::invalid_argument("Circular timelike orbit requires mass > 0 and r0 > 1.5 * r_s");
    }
    const double rs = metric.r_s();
    const double denom = 1.0 - 1.5 * rs / r0;
    const double ut = 1.0 / std::sqrt(denom);
    const double uphi = std::sqrt((0.5 * rs) / (r0 * r0 * r0 * denom));
    return GeodesicState{
        .t = 0.0,
        .r = r0,
        .phi = 0.0,
        .ut = ut,
        .ur = 0.0,
        .uphi = uphi,
    };
}

/// Construct an exact bound eccentric timelike orbit starting at perihelion `r_perihelion`
/// with exact turning points `r_perihelion` and `r_aphelion`.
[[nodiscard]] inline GeodesicState make_bound_timelike(
    const SchwarzschildMetric& metric,
    double r_perihelion,
    double r_aphelion) {
    if (!(metric.mass > 0.0) || !(r_perihelion > metric.photon_sphere_radius()) || !(r_aphelion > r_perihelion)) {
        throw std::invalid_argument("Bound timelike orbit requires mass > 0 and 1.5*r_s < r_perihelion < r_aphelion");
    }
    const double rs = metric.r_s();
    const double p1 = 1.0 / r_perihelion;
    const double p2 = 1.0 / r_aphelion;
    const double denom = (p1 + p2) - rs * (p1 * p1 + p1 * p2 + p2 * p2);
    if (!(denom > 0.0)) {
        throw std::invalid_argument("Turning points do not admit a bound Schwarzschild timelike orbit");
    }

    const double L = std::sqrt(rs / denom);
    const double f_p = metric.f(r_perihelion);
    const double E = std::sqrt(f_p * (1.0 + (L * L) / (r_perihelion * r_perihelion)));
    return GeodesicState{
        .t = 0.0,
        .r = r_perihelion,
        .phi = 0.0,
        .ut = E / f_p,
        .ur = 0.0,
        .uphi = L / (r_perihelion * r_perihelion),
    };
}

/// Construct the exact circular null geodesic on the Schwarzschild photon sphere r = 1.5 r_s = 3M.
[[nodiscard]] inline GeodesicState make_photon_sphere_null(
    const SchwarzschildMetric& metric,
    double energy = 1.0) {
    if (!(metric.mass > 0.0) || !(energy > 0.0)) {
        throw std::invalid_argument("Photon sphere null geodesic requires mass > 0 and energy > 0");
    }
    const double r_ph = metric.photon_sphere_radius();
    const double ut = energy / metric.f(r_ph); // = 3 * energy
    const double uphi = energy / (std::sqrt(3.0) * metric.mass);
    return GeodesicState{
        .t = 0.0,
        .r = r_ph,
        .phi = 0.0,
        .ut = ut,
        .ur = 0.0,
        .uphi = uphi,
    };
}

/// Construct a null geodesic (photon) initialized at radius `r_start` with impact parameter `b = L / E`.
[[nodiscard]] inline GeodesicState make_scattering_null(
    const SchwarzschildMetric& metric,
    double r_start,
    double impact_parameter,
    bool ingoing = true,
    double energy = 1.0) {
    if (!(metric.mass > 0.0) || !(r_start > metric.r_s()) || !(impact_parameter > 0.0) || !(energy > 0.0)) {
        throw std::invalid_argument("Invalid parameters for null scattering geodesic");
    }
    const double f_r = metric.f(r_start);
    const double L = impact_parameter * energy;
    const double ur_sq = energy * energy - f_r * (L * L) / (r_start * r_start);
    if (ur_sq < 0.0) {
        throw std::invalid_argument("Impact parameter exceeds radial turning-point limit at r_start");
    }
    const double ur_mag = std::sqrt(ur_sq);
    return GeodesicState{
        .t = 0.0,
        .r = r_start,
        .phi = 0.0,
        .ut = energy / f_r,
        .ur = ingoing ? -ur_mag : ur_mag,
        .uphi = L / (r_start * r_start),
    };
}

/// Einstein's weak-field GR perihelion advance per orbit:
///   Delta_phi_GR = 6*pi*M / (a * (1 - e^2)) = (3*pi*r_s / 2) * (1/r_p + 1/r_a).
[[nodiscard]] inline double einstein_perihelion_precession(
    const SchwarzschildMetric& metric,
    double r_perihelion,
    double r_aphelion) noexcept {
    return 1.5 * std::numbers::pi * metric.r_s() * (1.0 / r_perihelion + 1.0 / r_aphelion);
}

/// Einstein's leading-order GR gravitational light deflection angle: Delta_phi = 4M / b = 2 r_s / b.
[[nodiscard]] inline double einstein_light_deflection(
    const SchwarzschildMetric& metric,
    double impact_parameter) noexcept {
    return (2.0 * metric.r_s()) / impact_parameter;
}

/// Second-order post-Newtonian Schwarzschild light deflection angle:
///   Delta_phi = 4M / b + (15 * pi / 4) * (M / b)^2.
[[nodiscard]] inline double post_newtonian_light_deflection(
    const SchwarzschildMetric& metric,
    double impact_parameter) noexcept {
    const double x = metric.mass / impact_parameter;
    return 4.0 * x + 3.75 * std::numbers::pi * x * x;
}

/// Integrate an equatorial Schwarzschild geodesic for up to `steps` RK4 steps,
/// tracking conservation of g_{mu nu} u^mu u^nu, Killing energy E, and angular momentum L.
[[nodiscard]] inline GeodesicSummary integrate_geodesic_rk4(
    const SchwarzschildMetric& metric,
    const GeodesicState& initial,
    GeodesicKind kind,
    double dlambda,
    uint64_t steps,
    double horizon_stop_factor = 1.005) {
    if (!(metric.mass > 0.0) || !(dlambda > 0.0)) {
        throw std::invalid_argument("integrate_geodesic_rk4 requires mass > 0 and dlambda > 0");
    }

    const double target_norm = (kind == GeodesicKind::Timelike) ? -1.0 : 0.0;
    const double horizon_limit = horizon_stop_factor * metric.r_s();

    GeodesicState s = initial;
    const GeodesicInvariants inv0 = compute_invariants(metric, s);
    double max_norm_drift = std::abs(inv0.norm - target_norm);
    double max_e_drift = 0.0;
    double max_l_drift = 0.0;
    double min_r = s.r;
    double max_r = s.r;
    bool captured = (s.r <= horizon_limit);
    uint64_t executed = 0;

    for (uint64_t step = 0; step < steps && !captured; ++step) {
        const GeodesicState next = rk4_step(metric, s, dlambda);
        if (!std::isfinite(next.r) || next.r <= horizon_limit) {
            captured = true;
            break;
        }
        s = next;
        ++executed;

        min_r = std::min(min_r, s.r);
        max_r = std::max(max_r, s.r);

        const GeodesicInvariants inv = compute_invariants(metric, s);
        max_norm_drift = std::max(max_norm_drift, std::abs(inv.norm - target_norm));
        max_e_drift = std::max(max_e_drift, std::abs(inv.energy - inv0.energy));
        max_l_drift = std::max(max_l_drift, std::abs(inv.angular_momentum - inv0.angular_momentum));
    }

    const GeodesicInvariants invf = compute_invariants(metric, s);
    return GeodesicSummary{
        .final_state = s,
        .initial_invariants = inv0,
        .final_invariants = invf,
        .max_norm_drift = max_norm_drift,
        .max_energy_drift = max_e_drift,
        .max_angular_momentum_drift = max_l_drift,
        .min_r = min_r,
        .max_r = max_r,
        .total_dphi = s.phi - initial.phi,
        .steps_executed = executed,
        .captured_by_horizon = captured,
    };
}

/// Integrate one complete radial period of a bound timelike orbit (perihelion -> aphelion -> perihelion)
/// and measure the exact relativistic perihelion advance Delta_phi = phi_return - 2*pi.
[[nodiscard]] inline PerihelionPrecessionResult measure_perihelion_precession(
    const SchwarzschildMetric& metric,
    double r_perihelion,
    double r_aphelion,
    double dlambda,
    uint64_t max_steps) {
    GeodesicState s = make_bound_timelike(metric, r_perihelion, r_aphelion);
    const GeodesicInvariants inv0 = compute_invariants(metric, s);

    double max_norm_drift = std::abs(inv0.norm + 1.0);
    double max_e_drift = 0.0;
    double max_l_drift = 0.0;
    double max_r = s.r;
    bool passed_aphelion = false;

    for (uint64_t step = 1; step <= max_steps; ++step) {
        const GeodesicState prev = s;
        s = rk4_step(metric, s, dlambda);
        max_r = std::max(max_r, s.r);

        const GeodesicInvariants inv = compute_invariants(metric, s);
        max_norm_drift = std::max(max_norm_drift, std::abs(inv.norm + 1.0));
        max_e_drift = std::max(max_e_drift, std::abs(inv.energy - inv0.energy));
        max_l_drift = std::max(max_l_drift, std::abs(inv.angular_momentum - inv0.angular_momentum));

        if (!passed_aphelion && prev.ur > 0.0 && s.ur <= 0.0) {
            passed_aphelion = true;
        } else if (passed_aphelion && prev.ur < 0.0 && s.ur >= 0.0) {
            // Linear interpolation of the exact u^r = 0 perihelion crossing
            const double alpha = -prev.ur / (s.ur - prev.ur);
            const double phi_peri = prev.phi + alpha * (s.phi - prev.phi);
            const double r_peri = prev.r + alpha * (s.r - prev.r);
            const double t_peri = prev.t + alpha * (s.t - prev.t);
            const double tau_peri = (static_cast<double>(step - 1) + alpha) * dlambda;

            return PerihelionPrecessionResult{
                .measured_precession_rad = phi_peri - 2.0 * std::numbers::pi,
                .einstein_approx_rad = einstein_perihelion_precession(metric, r_perihelion, r_aphelion),
                .radial_period_tau = tau_peri,
                .coordinate_period_t = t_peri,
                .measured_aphelion_r = max_r,
                .measured_return_perihelion_r = r_peri,
                .max_norm_drift = max_norm_drift,
                .max_energy_drift = max_e_drift,
                .max_angular_momentum_drift = max_l_drift,
                .steps_executed = step,
                .completed_orbit = true,
            };
        }
    }

    return PerihelionPrecessionResult{
        .measured_precession_rad = 0.0,
        .einstein_approx_rad = einstein_perihelion_precession(metric, r_perihelion, r_aphelion),
        .radial_period_tau = static_cast<double>(max_steps) * dlambda,
        .coordinate_period_t = s.t,
        .measured_aphelion_r = max_r,
        .measured_return_perihelion_r = s.r,
        .max_norm_drift = max_norm_drift,
        .max_energy_drift = max_e_drift,
        .max_angular_momentum_drift = max_l_drift,
        .steps_executed = max_steps,
        .completed_orbit = false,
    };
}

/// Trace an incoming photon from `r_start` with impact parameter `impact_parameter`,
/// measuring gravitational light bending (or horizon capture when b < b_crit).
[[nodiscard]] inline LightDeflectionResult measure_light_deflection(
    const SchwarzschildMetric& metric,
    double r_start,
    double impact_parameter,
    double dlambda,
    uint64_t max_steps,
    double horizon_stop_factor = 1.005) {
    GeodesicState s = make_scattering_null(metric, r_start, impact_parameter, true, 1.0);
    const GeodesicInvariants inv0 = compute_invariants(metric, s);
    const double horizon_limit = horizon_stop_factor * metric.r_s();

    double max_norm_drift = std::abs(inv0.norm);
    double max_e_drift = 0.0;
    double max_l_drift = 0.0;
    double min_r = s.r;
    bool passed_periapsis = false;

    for (uint64_t step = 1; step <= max_steps; ++step) {
        const GeodesicState prev = s;
        const GeodesicState next = rk4_step(metric, s, dlambda);
        if (!std::isfinite(next.r) || next.r <= horizon_limit) {
            return LightDeflectionResult{
                .measured_deflection_rad = 0.0,
                .einstein_approx_rad = einstein_light_deflection(metric, impact_parameter),
                .post_newtonian_rad = post_newtonian_light_deflection(metric, impact_parameter),
                .closest_approach_r = min_r,
                .max_norm_drift = max_norm_drift,
                .max_energy_drift = max_e_drift,
                .max_angular_momentum_drift = max_l_drift,
                .steps_executed = step,
                .captured_by_horizon = true,
                .escaped_to_r_start = false,
            };
        }
        s = next;
        min_r = std::min(min_r, s.r);

        const GeodesicInvariants inv = compute_invariants(metric, s);
        max_norm_drift = std::max(max_norm_drift, std::abs(inv.norm));
        max_e_drift = std::max(max_e_drift, std::abs(inv.energy - inv0.energy));
        max_l_drift = std::max(max_l_drift, std::abs(inv.angular_momentum - inv0.angular_momentum));

        if (!passed_periapsis && prev.ur < 0.0 && s.ur >= 0.0) {
            passed_periapsis = true;
        }
        if (passed_periapsis && s.r >= r_start) {
            // Interpolate exact outbound crossing r == r_start
            const double alpha = (r_start - prev.r) / (s.r - prev.r);
            const double phi_out = prev.phi + alpha * (s.phi - prev.phi);
            const double flat_dphi = std::numbers::pi - 2.0 * std::asin(impact_parameter / r_start);
            const double deflection = phi_out - flat_dphi;

            return LightDeflectionResult{
                .measured_deflection_rad = deflection,
                .einstein_approx_rad = einstein_light_deflection(metric, impact_parameter),
                .post_newtonian_rad = post_newtonian_light_deflection(metric, impact_parameter),
                .closest_approach_r = min_r,
                .max_norm_drift = max_norm_drift,
                .max_energy_drift = max_e_drift,
                .max_angular_momentum_drift = max_l_drift,
                .steps_executed = step,
                .captured_by_horizon = false,
                .escaped_to_r_start = true,
            };
        }
    }

    return LightDeflectionResult{
        .measured_deflection_rad = 0.0,
        .einstein_approx_rad = einstein_light_deflection(metric, impact_parameter),
        .post_newtonian_rad = post_newtonian_light_deflection(metric, impact_parameter),
        .closest_approach_r = min_r,
        .max_norm_drift = max_norm_drift,
        .max_energy_drift = max_e_drift,
        .max_angular_momentum_drift = max_l_drift,
        .steps_executed = max_steps,
        .captured_by_horizon = false,
        .escaped_to_r_start = false,
    };
}

} // namespace cartesian::spissitude
