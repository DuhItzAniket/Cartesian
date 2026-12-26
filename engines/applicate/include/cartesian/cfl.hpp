#pragma once

#include <algorithm>
#include <cmath>
#include <limits>
#include <numbers>

/// Time-step limits of the explicit solvers, as plain functions shared by the C++ classes and the C API.
/// Each returns the largest stable dt, +infinity if the scheme has no limit for these parameters, or NaN
/// if a parameter is invalid. The limits are sufficient for the linear constant-coefficient schemes, and
/// sharp for the wave, Maxwell and heat schemes when the grid carries the highest-frequency mode. Where a
/// field enters (cubic term, reaction, velocity) they apply von Neumann analysis to the equation linearized
/// about the current field ("frozen coefficients"). That is the standard criterion, but it is not a proof
/// of nonlinear stability.
namespace cartesian::applicate::cfl {

inline constexpr double kInvalid = std::numeric_limits<double>::quiet_NaN();

[[nodiscard]] inline bool positive(double x) noexcept { return x > 0.0 && std::isfinite(x); }
[[nodiscard]] inline bool non_negative(double x) noexcept { return x >= 0.0 && std::isfinite(x); }

/// A step is accepted iff 0 < dt < limit (`strict`) or 0 < dt <= limit. NaN limits reject every dt.
[[nodiscard]] inline bool accepts(double dt, double limit, bool strict) noexcept {
    return dt > 0.0 && std::isfinite(dt) && (strict ? dt < limit : dt <= limit);
}

/// Leapfrog for u_tt = c^2 lap(u) - m^2 u - lambda u^3: dt < 2 / sqrt(4c^2(1/dx^2 + 1/dy^2) + m^2 + 3 lambda u_max^2).
/// A negative lambda (focusing) is not credited: its contribution to the bound is taken as 0.
[[nodiscard]] inline double wave2d(double dx, double dy, double c, double m, double lambda, double u_max) noexcept {
    if (!positive(dx) || !positive(dy) || !non_negative(c) || !non_negative(m) || !std::isfinite(lambda) ||
        !non_negative(u_max)) {
        return kInvalid;
    }
    const double eig =
        4.0 * c * c * (1.0 / (dx * dx) + 1.0 / (dy * dy)) + m * m + 3.0 * std::max(lambda, 0.0) * u_max * u_max;
    return (eig > 0.0) ? 2.0 / std::sqrt(eig) : std::numeric_limits<double>::infinity();
}

/// Yee FDTD (TMz): dt < sqrt(eps mu) / sqrt(1/dx^2 + 1/dy^2).
[[nodiscard]] inline double maxwell2d(double dx, double dy, double epsilon, double mu) noexcept {
    if (!positive(dx) || !positive(dy) || !positive(epsilon) || !positive(mu)) {
        return kInvalid;
    }
    return std::sqrt(epsilon * mu) / std::sqrt(1.0 / (dx * dx) + 1.0 / (dy * dy));
}

/// Forward Euler, 5-point Laplacian: dt <= 1 / (2 D (1/dx^2 + 1/dy^2)).
[[nodiscard]] inline double heat2d(double dx, double dy, double diffusivity) noexcept {
    if (!positive(dx) || !positive(dy) || !positive(diffusivity)) {
        return kInvalid;
    }
    return 1.0 / (2.0 * diffusivity * (1.0 / (dx * dx) + 1.0 / (dy * dy)));
}

/// Forward Euler, 7-point Laplacian: dt <= 1 / (2 D (1/dx^2 + 1/dy^2 + 1/dz^2)).
[[nodiscard]] inline double heat3d(double dx, double dy, double dz, double diffusivity) noexcept {
    if (!positive(dx) || !positive(dy) || !positive(dz) || !positive(diffusivity)) {
        return kInvalid;
    }
    return 1.0 / (2.0 * diffusivity * (1.0 / (dx * dx) + 1.0 / (dy * dy) + 1.0 / (dz * dz)));
}

/// Forward Euler for Gray-Scott at one state (u, v). Gershgorin's theorem applied to the rows of the
/// linearized operator bounds its spectrum below by -max(8 Du/dx^2 + F + v^2 + 2|uv|,
/// 8 Dv/dx^2 + F + k + v^2 + 2|uv|); forward Euler needs dt <= 2 / that bound.
[[nodiscard]] inline double gray_scott2d(
    double dx, double du, double dv, double feed, double kill, double u, double v) noexcept {
    if (!positive(dx) || !positive(du) || !positive(dv) || !non_negative(feed) || !non_negative(kill) ||
        !std::isfinite(u) || !std::isfinite(v)) {
        return kInvalid;
    }
    const double reaction = v * v + 2.0 * std::abs(u * v);
    const double row_u = 8.0 * du / (dx * dx) + feed + reaction;
    const double row_v = 8.0 * dv / (dx * dx) + feed + kill + reaction;
    return 2.0 / std::max(row_u, row_v);
}

/// Classical RK4 with centred differences for advection-diffusion. The symbol lies in the rectangle
/// Re z in [-8 nu dt/h^2, 0], |Im z| <= speed dt/h. The triangle with vertices -2.785 and +-2.828i lies in
/// the RK4 stability region, which gives 1/dt >= 8 nu / (2.785 h^2) + speed / (2.828 h).
/// `speed` bounds |u| + |v|.
[[nodiscard]] inline double advection_diffusion_rk4_2d(double h, double nu, double speed) noexcept {
    if (!positive(h) || !non_negative(nu) || !non_negative(speed)) {
        return kInvalid;
    }
    const double inv = 8.0 * nu / (2.785 * h * h) + speed / (2.828 * h);
    return (inv > 0.0) ? 1.0 / inv : std::numeric_limits<double>::infinity();
}

/// Split-step Fourier for the Gross-Pitaevskii equation: the kinetic phase per sub-step must stay below
/// pi, k_max^2 |dt| / 2 < pi, or plane waves suffer a purely numerical resonance (Weideman & Herbst, SIAM J.
/// Numer. Anal. 23, 1986). The linear Schroedinger split-step is unconditionally stable.
[[nodiscard]] inline double gross_pitaevskii(double k_max_squared) noexcept {
    return positive(k_max_squared) ? 2.0 * std::numbers::pi / k_max_squared : kInvalid;
}

} // namespace cartesian::applicate::cfl
