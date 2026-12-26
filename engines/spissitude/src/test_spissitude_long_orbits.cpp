// Issue 11 gate: four-velocity normalization and Killing (E, L) drift below 1e-10 over 10^4 orbits.

#include "cartesian/gr_geodesic.hpp"
#include "cartesian/schwarzschild_exact.hpp"
#include "test_require.hpp"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <numbers>

using namespace cartesian::spissitude;

namespace {

void run(double rp, double ra, double dtau) {
    constexpr uint64_t kOrbits = 10000;
    const SchwarzschildMetric bh{.mass = 1.0};
    GeodesicState s = make_bound_timelike(bh, rp, ra);
    const GeodesicInvariants i0 = compute_invariants(bh, s);
    double norm = 0.0;
    double e = 0.0;
    double l = 0.0;
    double phi = 0.0;
    uint64_t orbits = 0;
    uint64_t steps = 0;
    while (orbits < kOrbits) {
        const GeodesicState prev = s;
        s = rk4_step(bh, s, dtau);
        ++steps;
        const GeodesicInvariants inv = compute_invariants(bh, s);
        norm = std::max(norm, std::abs(inv.norm + 1.0));
        e = std::max(e, std::abs(inv.energy - i0.energy));
        l = std::max(l, std::abs(inv.angular_momentum - i0.angular_momentum));
        if (prev.ur < 0.0 && s.ur >= 0.0) {
            ++orbits;
            phi = prev.phi - prev.ur / (s.ur - prev.ur) * (s.phi - prev.phi);
        }
        require(s.r > 0.99 * rp && s.r < 1.01 * ra && steps < 400'000'000, "Orbit left its radial range");
    }
    const double per_orbit = phi / static_cast<double>(kOrbits) - 2.0 * std::numbers::pi;
    const double err = std::abs(per_orbit / exact_perihelion_precession(bh, rp, ra) - 1.0);
    std::cout << "[Long orbits] r_p=" << rp << "M r_a=" << ra << "M dtau=" << dtau << ": " << orbits << " radial periods, " << steps
              << " RK4 steps, max drift norm " << norm << ", E " << e << ", L " << l << "; mean precession error " << err << "\n";
    require(norm < 1e-10 && e < 1e-10 && l < 1e-10, "Invariant drift over 10^4 orbits exceeded 1e-10");
    require(err < 1e-9, "Mean precession over 10^4 orbits differs from the exact integral");
}

} // namespace

int main() {
    run(14.0, 28.0, 0.1);
    run(9.0, 11.0, 0.05);
    return 0;
}
