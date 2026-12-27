#pragma once

#include "cartesian/gr_geodesic.hpp"

#include <array>
#include <cmath>
#include <cstddef>
#include <limits>
#include <numbers>
#include <stdexcept>

namespace cartesian::spissitude {

// Reference values for equatorial Schwarzschild geodesics from quadratures of the first
// integrals of motion. These do not use the trajectory integrator, so they are an independent
// check on it. Substitutions remove the square-root endpoint singularities, after which the
// integrands are analytic and the rules below converge geometrically to rounding level.

namespace detail {

/// Composite 10-point Gauss-Legendre rule on [a, b], doubling the number of panels until two
/// successive values agree to 4 eps relative (or 2^14 panels, when the last value is returned).
template <typename F>
[[nodiscard]] double integrate_gauss_legendre(F&& f, double a, double b) {
    constexpr std::array<double, 5> node{
        0.14887433898163121088, 0.43339539412924719080, 0.67940956829902440623,
        0.86506336668898451073, 0.97390652851717172008};
    constexpr std::array<double, 5> weight{
        0.29552422471475287017, 0.26926671930999635509, 0.21908636251598204400,
        0.14945134915058059315, 0.066671344308688137594};
    double last = std::numeric_limits<double>::infinity();
    for (size_t panels = 4; panels <= (size_t{1} << 14); panels *= 2) {
        const double h = (b - a) / static_cast<double>(panels);
        double sum = 0.0;
        double carry = 0.0; // compensated summation
        for (size_t p = 0; p < panels; ++p) {
            const double mid = a + (static_cast<double>(p) + 0.5) * h;
            double local = 0.0;
            for (size_t i = 0; i < node.size(); ++i) {
                local += weight[i] * (f(mid - 0.5 * h * node[i]) + f(mid + 0.5 * h * node[i]));
            }
            const double y = local - carry;
            const double t = sum + y;
            carry = (t - sum) - y;
            sum = t;
        }
        const double value = 0.5 * h * sum;
        if (std::abs(value - last) <= 4.0 * std::numeric_limits<double>::epsilon() * std::abs(value)) {
            return value;
        }
        last = value;
    }
    return last;
}

} // namespace detail

/// Perihelion advance per radial period of the bound orbit with the given turning points.
/// With u = 1/r = (u1+u2)/2 + (u2-u1)/2 cos(chi) the orbit equation gives
///   Delta_phi = 2 int_0^pi [ (1 - y)^(-1/2) - 1 ] dchi,  y = r_s (u1 + u2 + u),
/// which has no cancellation of 2 pi and stays accurate in arbitrarily weak fields.
[[nodiscard]] inline double exact_perihelion_precession(
    const SchwarzschildMetric& metric,
    double r_perihelion,
    double r_aphelion) {
    (void)make_bound_timelike(metric, r_perihelion, r_aphelion); // validates the turning points
    const double u1 = 1.0 / r_aphelion;
    const double u2 = 1.0 / r_perihelion;
    const double rs = metric.r_s();
    return 2.0 * detail::integrate_gauss_legendre([&](double chi) {
        const double y = rs * (1.5 * (u1 + u2) + 0.5 * (u2 - u1) * std::cos(chi));
        const double q = std::sqrt(1.0 - y);
        return y / (q * (1.0 + q));
    }, 0.0, std::numbers::pi);
}

/// Radius of closest approach of a photon with impact parameter b > 3 sqrt(3) M: the largest
/// root of r^3 - b^2 r + 2 M b^2 = 0.
[[nodiscard]] inline double exact_photon_periapsis(const SchwarzschildMetric& metric, double impact_parameter) {
    if (!(impact_parameter > metric.critical_impact_parameter())) {
        throw std::invalid_argument("A photon with b <= b_crit has no periapsis");
    }
    const double k = impact_parameter / std::sqrt(3.0);
    return 2.0 * k * std::cos(std::acos(-metric.critical_impact_parameter() / impact_parameter) / 3.0);
}

namespace detail {

/// Integrates F(r, 1/sqrt(q)) ds over one leg of a photon path from periapsis r0 to r_end, where
/// s^2 = r^2 - r0^2 and r^2 - b^2 f(r) = s^2 q(r), q = 1 - 2 M b^2 / (r r0 (r + r0)).
template <typename F>
[[nodiscard]] double integrate_photon_leg(const SchwarzschildMetric& metric, double b, double r0, double r_end, F&& fn) {
    const double s_end = std::sqrt((r_end - r0) * (r_end + r0));
    // s = r0 sinh(x) spreads the nodes logarithmically in r.
    return integrate_gauss_legendre([&](double x) {
        const double r = r0 * std::cosh(x);
        const double q = 1.0 - 2.0 * metric.mass * b * b / (r * r0 * (r + r0));
        return fn(r, 1.0 / std::sqrt(q)) * r;
    }, 0.0, std::asinh(s_end / r0));
}

} // namespace detail

/// Deflection angle of a photon that comes from and returns to radius r_start, defined as in
/// `measure_light_deflection`: swept angle minus pi - 2 asin(b / r_start).
[[nodiscard]] inline double exact_light_deflection(
    const SchwarzschildMetric& metric,
    double r_start,
    double impact_parameter) {
    const double b = impact_parameter;
    const double r0 = exact_photon_periapsis(metric, b);
    if (!(r_start > r0)) {
        throw std::invalid_argument("exact_light_deflection requires r_start above periapsis");
    }
    const double swept = 2.0 * detail::integrate_photon_leg(
        metric, b, r0, r_start, [&](double r, double inv_root) { return b * inv_root / (r * r); });
    return swept - (std::numbers::pi - 2.0 * std::asin(b / r_start));
}

/// Shapiro delay as defined in `measure_shapiro_time_delay`: coordinate time along the ray
/// between the two points at areal radius sqrt(R^2 + b^2), minus 2R.
[[nodiscard]] inline double exact_shapiro_delay(
    const SchwarzschildMetric& metric,
    double half_baseline_r,
    double impact_parameter) {
    const double b = impact_parameter;
    const double R = half_baseline_r;
    const double r0 = exact_photon_periapsis(metric, b);
    const double r_end = std::hypot(R, b);
    if (!(R > 0.0)) {
        throw std::invalid_argument("exact_shapiro_delay requires a positive baseline");
    }
    const double excess = detail::integrate_photon_leg(metric, b, r0, r_end, [&](double r, double inv_root) {
        return inv_root / metric.f(r) - 1.0;
    });
    const double s_end = std::sqrt((r_end - r0) * (r_end + r0));
    // s_end - R = (b^2 - r0^2) / (s_end + R), and b^2 - r0^2 = 2 M b^2 / r0 at periapsis.
    return 2.0 * (excess + 2.0 * metric.mass * b * b / (r0 * (s_end + R)));
}

} // namespace cartesian::spissitude
