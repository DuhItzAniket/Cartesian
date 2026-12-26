#pragma once

#include "cartesian/spacetime_metric.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <limits>
#include <numbers>
#include <stdexcept>

namespace cartesian::spissitude {

/// Position x^mu and four-velocity u^mu = dx^mu / dlambda of a geodesic in any metric.
struct Geodesic4State {
    Vector4<double> x{};
    Vector4<double> u{};
};

/// g_{mu nu} u^mu u^nu: -1 for proper-time parametrized timelike geodesics, 0 for null ones.
[[nodiscard]] inline double contract_metric(const Matrix4<double>& g, const Vector4<double>& u) noexcept {
    double s = 0.0;
    for (size_t m = 0; m < 4; ++m) {
        for (size_t n = 0; n < 4; ++n) s += g[m][n] * u[m] * u[n];
    }
    return s;
}

/// Covariant components u_mu = g_{mu nu} u^nu. In a stationary axisymmetric metric -u_t = E and
/// u_phi = L are the conserved Killing energy and axial angular momentum.
template <typename Metric>
[[nodiscard]] Vector4<double> lower_index(const Metric& metric, const Geodesic4State& s) {
    const Matrix4<double> g = metric_jet(metric, s.x).g;
    Vector4<double> p{};
    for (size_t m = 0; m < 4; ++m) {
        for (size_t n = 0; n < 4; ++n) p[m] += g[m][n] * s.u[n];
    }
    return p;
}

template <typename Metric>
[[nodiscard]] double geodesic_norm(const Metric& metric, const Geodesic4State& s) {
    return contract_metric(metric_jet(metric, s.x).g, s.u);
}

/// Return `s` with u^t replaced by the future-directed root of g(u, u) = target_norm
/// (-1 or 0), keeping the spatial components. Requires g_tt < 0.
template <typename Metric>
[[nodiscard]] Geodesic4State normalize_four_velocity(const Metric& metric, Geodesic4State s, double target_norm) {
    const Matrix4<double> g = metric_jet(metric, s.x).g;
    double b = 0.0;
    double c = -target_norm;
    for (size_t i = 1; i < 4; ++i) {
        b += g[0][i] * s.u[i];
        for (size_t j = 1; j < 4; ++j) c += g[i][j] * s.u[i] * s.u[j];
    }
    const double disc = b * b - g[0][0] * c;
    if (!(g[0][0] < 0.0) || !(disc >= 0.0)) {
        throw std::invalid_argument("normalize_four_velocity requires g_tt < 0 and a real future-directed root");
    }
    s.u[0] = (-b - std::sqrt(disc)) / g[0][0];
    return s;
}

/// Carter constant Q = u_theta^2 + cos^2(theta) [a^2 (mu^2 - E^2) + L^2 / sin^2(theta)] in Kerr,
/// with mu^2 = 1 for timelike and 0 for null geodesics.
[[nodiscard]] inline double carter_constant(const KerrSpacetime& k, const Geodesic4State& s, double mu_sq) {
    const Vector4<double> p = lower_index(k, s);
    const double sn = std::sin(s.x[2]);
    const double cs = std::cos(s.x[2]);
    return p[2] * p[2] + cs * cs * (k.spin * k.spin * (mu_sq - p[0] * p[0]) + p[3] * p[3] / (sn * sn));
}

/// Geodesic equation dx/dlambda = u, du^mu/dlambda = -Gamma^mu_{ab} u^a u^b.
template <typename Metric>
[[nodiscard]] Geodesic4State geodesic_rhs(const Metric& metric, const Geodesic4State& s) {
    const Christoffel4 gamma = christoffel(metric, s.x);
    Geodesic4State d;
    d.x = s.u;
    for (size_t m = 0; m < 4; ++m) d.u[m] = -contract_metric(gamma[m], s.u);
    return d;
}

namespace detail {

[[nodiscard]] inline bool is_finite(const Geodesic4State& s) noexcept {
    return std::all_of(s.x.begin(), s.x.end(), [](double v) { return std::isfinite(v); }) &&
           std::all_of(s.u.begin(), s.u.end(), [](double v) { return std::isfinite(v); });
}

template <size_t N>
[[nodiscard]] Geodesic4State add_stages(
    const Geodesic4State& s,
    const std::array<Geodesic4State, N>& k,
    const std::array<double, N>& c,
    double h) noexcept {
    Geodesic4State r = s;
    for (size_t i = 0; i < 4; ++i) {
        double dx = 0.0;
        double du = 0.0;
        for (size_t j = 0; j < N; ++j) {
            dx += c[j] * k[j].x[i];
            du += c[j] * k[j].u[i];
        }
        r.x[i] += h * dx;
        r.u[i] += h * du;
    }
    return r;
}

} // namespace detail

/// One classical fourth-order Runge-Kutta step of the geodesic equation in any metric.
template <typename Metric>
[[nodiscard]] Geodesic4State geodesic_rk4_step(const Metric& metric, const Geodesic4State& s, double h) {
    std::array<Geodesic4State, 4> k{};
    k[0] = geodesic_rhs(metric, s);
    k[1] = geodesic_rhs(metric, detail::add_stages<4>(s, k, {0.5, 0, 0, 0}, h));
    k[2] = geodesic_rhs(metric, detail::add_stages<4>(s, k, {0, 0.5, 0, 0}, h));
    k[3] = geodesic_rhs(metric, detail::add_stages<4>(s, k, {0, 0, 1.0, 0}, h));
    return detail::add_stages<4>(s, k, {1.0 / 6.0, 1.0 / 3.0, 1.0 / 3.0, 1.0 / 6.0}, h);
}

struct AdaptiveOptions {
    double rel_tol = 1e-11;
    double abs_tol = 1e-13;
    double initial_step = 1e-2;
    double max_step = std::numeric_limits<double>::infinity();
    uint64_t max_steps = 1'000'000; // accepted + rejected
};

enum class GeodesicStatus : uint8_t {
    ReachedEnd,   // integrated to the requested affine parameter
    Stopped,      // the caller's stop condition became true after an accepted step
    StepUnderflow, // error control failed, typically at a coordinate singularity
    StepLimit,
};

struct AdaptiveGeodesicResult {
    Geodesic4State state{};
    double lambda = 0.0;
    double max_norm_drift = 0.0; // max |g(u,u) - g(u,u)_initial| over accepted steps
    uint64_t accepted_steps = 0;
    uint64_t rejected_steps = 0;
    GeodesicStatus status = GeodesicStatus::StepLimit;
};

/// Adaptive Runge-Kutta-Fehlberg 4(5) integration to `lambda_end`. The fifth-order solution is
/// propagated and the difference from the embedded fourth-order one controls the step. After
/// each accepted step `stop(state, lambda)` may end the integration.
template <typename Metric, typename Stop>
[[nodiscard]] AdaptiveGeodesicResult integrate_geodesic_rkf45(
    const Metric& metric,
    const Geodesic4State& initial,
    double lambda_end,
    const AdaptiveOptions& opt,
    Stop&& stop) {
    if (!(lambda_end > 0.0) || !(opt.initial_step > 0.0) || !(opt.rel_tol > 0.0) || !(opt.abs_tol > 0.0)) {
        throw std::invalid_argument("integrate_geodesic_rkf45 requires positive span, step and tolerances");
    }
    AdaptiveGeodesicResult res;
    res.state = initial;
    const double norm0 = geodesic_norm(metric, initial);
    double h = std::min({opt.initial_step, opt.max_step, lambda_end});
    std::array<Geodesic4State, 6> k{};
    k[0] = geodesic_rhs(metric, res.state);
    while (res.accepted_steps + res.rejected_steps < opt.max_steps) {
        h = std::min({h, opt.max_step, lambda_end - res.lambda});
        const Geodesic4State& s = res.state;
        k[1] = geodesic_rhs(metric, detail::add_stages<6>(s, k, {1.0 / 4.0, 0, 0, 0, 0, 0}, h));
        k[2] = geodesic_rhs(metric, detail::add_stages<6>(s, k, {3.0 / 32.0, 9.0 / 32.0, 0, 0, 0, 0}, h));
        k[3] = geodesic_rhs(metric, detail::add_stages<6>(s, k, {1932.0 / 2197.0, -7200.0 / 2197.0, 7296.0 / 2197.0, 0, 0, 0}, h));
        k[4] = geodesic_rhs(metric, detail::add_stages<6>(s, k, {439.0 / 216.0, -8.0, 3680.0 / 513.0, -845.0 / 4104.0, 0, 0}, h));
        k[5] = geodesic_rhs(metric, detail::add_stages<6>(s, k, {-8.0 / 27.0, 2.0, -3544.0 / 2565.0, 1859.0 / 4104.0, -11.0 / 40.0, 0}, h));
        const Geodesic4State next = detail::add_stages<6>(
            s, k, {16.0 / 135.0, 0, 6656.0 / 12825.0, 28561.0 / 56430.0, -9.0 / 50.0, 2.0 / 55.0}, h);
        const Geodesic4State err = detail::add_stages<6>(
            Geodesic4State{}, k, {1.0 / 360.0, 0, -128.0 / 4275.0, -2197.0 / 75240.0, 1.0 / 50.0, 2.0 / 55.0}, h);

        double e = 0.0;
        for (size_t i = 0; i < 4; ++i) {
            const double sx = opt.abs_tol + opt.rel_tol * std::max(std::abs(s.x[i]), std::abs(next.x[i]));
            const double su = opt.abs_tol + opt.rel_tol * std::max(std::abs(s.u[i]), std::abs(next.u[i]));
            e = std::max({e, std::abs(err.x[i]) / sx, std::abs(err.u[i]) / su});
        }
        const bool finite = detail::is_finite(next) && std::isfinite(e);
        if (finite && e <= 1.0) {
            const bool last = (res.lambda + h >= lambda_end);
            res.state = next;
            res.lambda = last ? lambda_end : res.lambda + h;
            ++res.accepted_steps;
            res.max_norm_drift = std::max(res.max_norm_drift, std::abs(geodesic_norm(metric, next) - norm0));
            if (stop(res.state, res.lambda)) {
                res.status = GeodesicStatus::Stopped;
                return res;
            }
            if (last) {
                res.status = GeodesicStatus::ReachedEnd;
                return res;
            }
            k[0] = geodesic_rhs(metric, res.state);
        } else {
            ++res.rejected_steps;
        }
        const double factor = finite ? std::clamp(0.9 * std::pow(std::max(e, 1e-10), -0.2), 0.2, 5.0) : 0.2;
        h *= factor;
        if (!(h > 1e-14 * std::max(1.0, res.lambda))) {
            res.status = GeodesicStatus::StepUnderflow;
            return res;
        }
    }
    res.status = GeodesicStatus::StepLimit;
    return res;
}

template <typename Metric>
[[nodiscard]] AdaptiveGeodesicResult integrate_geodesic_rkf45(
    const Metric& metric,
    const Geodesic4State& initial,
    double lambda_end,
    const AdaptiveOptions& opt = {}) {
    return integrate_geodesic_rkf45(metric, initial, lambda_end, opt, [](const Geodesic4State&, double) { return false; });
}

/// Canonical coordinates (x^mu, p_mu) of the geodesic Hamiltonian H = (1/2) g^{mu nu}(x) p_mu p_nu.
struct GeodesicPhaseState {
    Vector4<double> x{};
    Vector4<double> p{};
};

template <typename Metric>
[[nodiscard]] GeodesicPhaseState to_phase_state(const Metric& metric, const Geodesic4State& s) {
    return GeodesicPhaseState{s.x, lower_index(metric, s)};
}

template <typename Metric>
[[nodiscard]] Geodesic4State from_phase_state(const Metric& metric, const GeodesicPhaseState& s) {
    const Matrix4<double> gi = inverse4(metric_jet(metric, s.x).g);
    Geodesic4State r;
    r.x = s.x;
    for (size_t m = 0; m < 4; ++m) {
        for (size_t n = 0; n < 4; ++n) r.u[m] += gi[m][n] * s.p[n];
    }
    return r;
}

template <typename Metric>
[[nodiscard]] double geodesic_hamiltonian(const Metric& metric, const GeodesicPhaseState& s) {
    return 0.5 * contract_metric(inverse4(metric_jet(metric, s.x).g), s.p);
}

/// Hamilton's equations: dx^mu = g^{mu nu} p_nu, dp_mu = (1/2) (d_mu g_{ab}) u^a u^b.
template <typename Metric>
[[nodiscard]] GeodesicPhaseState hamiltonian_rhs(const Metric& metric, const GeodesicPhaseState& s) {
    const MetricJet jet = metric_jet(metric, s.x);
    const Matrix4<double> gi = inverse4(jet.g);
    GeodesicPhaseState d;
    for (size_t m = 0; m < 4; ++m) {
        for (size_t n = 0; n < 4; ++n) d.x[m] += gi[m][n] * s.p[n];
    }
    for (size_t m = 0; m < 4; ++m) d.p[m] = 0.5 * contract_metric(jet.dg[m], d.x);
    return d;
}

/// One step of the two-stage Gauss-Legendre method (order 4) for the geodesic Hamiltonian. The
/// method is symplectic for this non-separable H when the implicit stage equations are solved;
/// they are solved by fixed-point iteration to a residual near rounding level. A momentum whose
/// coordinate is cyclic (p_t, p_phi in stationary axisymmetric metrics) is conserved exactly,
/// because its right-hand side is identically zero. Throws if the iteration does not converge.
template <typename Metric>
[[nodiscard]] GeodesicPhaseState hamiltonian_gauss4_step(const Metric& metric, const GeodesicPhaseState& s, double h) {
    const double r3 = std::sqrt(3.0);
    const double a11 = 0.25;
    const double a12 = 0.25 - r3 / 6.0;
    const double a21 = 0.25 + r3 / 6.0;
    const auto shifted = [&](const GeodesicPhaseState& k1, double c1, const GeodesicPhaseState& k2, double c2) {
        GeodesicPhaseState y = s;
        for (size_t i = 0; i < 4; ++i) {
            y.x[i] += h * (c1 * k1.x[i] + c2 * k2.x[i]);
            y.p[i] += h * (c1 * k1.p[i] + c2 * k2.p[i]);
        }
        return y;
    };
    GeodesicPhaseState k1 = hamiltonian_rhs(metric, s);
    GeodesicPhaseState k2 = k1;
    double previous = std::numeric_limits<double>::infinity();
    for (int it = 0; it < 100; ++it) {
        const GeodesicPhaseState n1 = hamiltonian_rhs(metric, shifted(k1, a11, k2, a12));
        const GeodesicPhaseState n2 = hamiltonian_rhs(metric, shifted(n1, a21, k2, a11));
        double change = 0.0;
        for (size_t i = 0; i < 4; ++i) {
            const double sx = std::max({1.0, std::abs(s.x[i])});
            const double sp = std::max({1.0, std::abs(s.p[i])});
            change = std::max({change,
                               std::abs(h) * std::abs(n1.x[i] - k1.x[i]) / sx, std::abs(h) * std::abs(n2.x[i] - k2.x[i]) / sx,
                               std::abs(h) * std::abs(n1.p[i] - k1.p[i]) / sp, std::abs(h) * std::abs(n2.p[i] - k2.p[i]) / sp});
        }
        k1 = n1;
        k2 = n2;
        if (!std::isfinite(change)) {
            break;
        }
        // Converged when the update reaches rounding level or stops decreasing close to it.
        if (change <= 1e-16 || (change <= 1e-13 && change >= previous)) {
            return shifted(k1, 0.5, k2, 0.5);
        }
        previous = change;
    }
    throw std::runtime_error("hamiltonian_gauss4_step: stage iteration did not converge; reduce the step");
}

/// Circular equatorial timelike geodesic of Kerr at radius r, co-rotating (prograde = true) or
/// counter-rotating with respect to the spin, with proper-time normalization. Stable only for
/// r above the ISCO; throws where no timelike circular orbit exists.
[[nodiscard]] inline Geodesic4State make_kerr_circular_timelike(const KerrSpacetime& k, double r, bool prograde) {
    const double root_m = std::sqrt(k.mass);
    const double sign = (prograde == (k.spin >= 0.0)) ? 1.0 : -1.0; // direction of phi motion
    const double omega = sign * root_m / (r * std::sqrt(r) + sign * k.spin * root_m);
    Geodesic4State s;
    s.x = {0.0, r, 0.5 * std::numbers::pi, 0.0};
    const Matrix4<double> g = k(s.x);
    const double q = -(g[0][0] + 2.0 * omega * g[0][3] + omega * omega * g[3][3]);
    if (!(k.mass > 0.0) || !(q > 0.0)) {
        throw std::invalid_argument("No timelike circular geodesic at this radius");
    }
    s.u[0] = 1.0 / std::sqrt(q);
    s.u[3] = omega * s.u[0];
    return s;
}

} // namespace cartesian::spissitude
