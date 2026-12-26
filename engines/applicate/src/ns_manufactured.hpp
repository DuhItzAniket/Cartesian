#pragma once

// Navier-Stokes verification case with active advection, shared by test_pde and bench_wave12.

#include "cartesian/pde_ns2d.hpp"

#include <array>
#include <cmath>
#include <cstddef>

namespace cartesian::applicate::testing {

/// Manufactured solution psi = cos(t) (sin x cos y + sin(2x) sin(y)/2) with the matching vorticity source.
/// The two modes have different wavenumbers, so (u . grad) omega does not vanish.
inline double manufactured_omega(double x, double y, double t) {
    return std::cos(t) * (2.0 * std::sin(x) * std::cos(y) + 2.5 * std::sin(2.0 * x) * std::sin(y));
}
inline double manufactured_source(double x, double y, double t, double nu) {
    using std::cos;
    using std::sin;
    const double c = cos(t);
    const double psi_x = c * (cos(x) * cos(y) + cos(2 * x) * sin(y));
    const double psi_y = c * (-sin(x) * sin(y) + 0.5 * sin(2 * x) * cos(y));
    const double w_x = c * (2 * cos(x) * cos(y) + 5 * cos(2 * x) * sin(y));
    const double w_y = c * (-2 * sin(x) * sin(y) + 2.5 * sin(2 * x) * cos(y));
    const double lap = c * (-4 * sin(x) * cos(y) - 12.5 * sin(2 * x) * sin(y));
    const double w_t = -sin(t) * (2 * sin(x) * cos(y) + 2.5 * sin(2 * x) * sin(y));
    return w_t + psi_y * w_x - psi_x * w_y - nu * lap;
}

/// L2 vorticity errors at t = 1 on N = 32, 64, 128 with nu = 0.02 and dt = 0.01 (time error negligible).
inline std::array<double, 3> manufactured_errors(AdvectionScheme scheme) {
    std::array<double, 3> e{};
    constexpr double nu = 0.02;
    for (size_t g = 0; g < 3; ++g) {
        NavierStokes2DSolver s({.n = size_t{32} << g, .viscosity = nu, .advection = scheme});
        s.set_vorticity([](double x, double y) { return manufactured_omega(x, y, 0.0); });
        s.set_forcing([](double x, double y, double t) { return manufactured_source(x, y, t, nu); });
        s.evolve_rk4(0.01, 100);
        e[g] = s.error_against([](double x, double y) { return manufactured_omega(x, y, 1.0); }).first;
    }
    return e;
}

} // namespace cartesian::applicate::testing
