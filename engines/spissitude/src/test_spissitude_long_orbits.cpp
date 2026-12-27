// Issue 11 gate: four-velocity normalization and Killing (E, L) drift below 1e-10 over 10^4 orbits.
//
// usage: test_spissitude_long_orbits [KERR_PERIODS]
//
// The equatorial Schwarzschild orbits always run for 10^4 radial periods. The inclined Kerr orbit runs
// for KERR_PERIODS, by default 500; 10000 take about two minutes.

#include "cartesian/geodesic4d.hpp"
#include "cartesian/gr_geodesic.hpp"
#include "cartesian/schwarzschild_exact.hpp"
#include "test_require.hpp"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <numbers>
#include <string>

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

/// The orbit of test_spissitude_gr around a Kerr black hole with a = 0.9, between r = 2.85 M and 8 M, with the
/// Hamiltonian integrator. Its error in H is of size O(h^4) and did not grow over 10^4 periods; p_t = -E and p_phi = L are
/// constant. With the Runge-Kutta methods E, L and the norm drift in proportion to the time.
void run_inclined_kerr(uint64_t periods) {
    constexpr double kStep = 1.0 / 32.0;
    const KerrSpacetime kerr{1.0, 0.9};
    Geodesic4State start;
    start.x = {0.0, 8.0, 1.0, 0.0};
    start.u = {0.0, 0.0, 0.025, 0.045};
    GeodesicPhaseState z = to_phase_state(kerr, normalize_four_velocity(kerr, start, -1.0));
    const Vector4<double> p0 = z.p;
    double norm = 0.0;
    double cyclic = 0.0;
    uint64_t done = 0;
    uint64_t steps = 0;
    while (done < periods) {
        const double pr = z.p[1]; // has the sign of dr/dtau
        z = hamiltonian_gauss4_step(kerr, z, kStep);
        ++steps;
        norm = std::max(norm, std::abs(2.0 * geodesic_hamiltonian(kerr, z) + 1.0));
        cyclic = std::max({cyclic, std::abs(z.p[0] - p0[0]), std::abs(z.p[3] - p0[3])});
        if (pr < 0.0 && z.p[1] >= 0.0) ++done;
        require(z.x[1] > 2.8 && z.x[1] < 8.1 && steps < 5000 * periods, "Kerr orbit left its radial range");
    }
    std::cout << "[Long orbits] Kerr a=0.9 inclined, step 1/32: " << done << " radial periods, " << steps
              << " Hamiltonian steps, max drift norm " << norm << ", E and L " << cyclic << "\n";
    require(norm < 1e-10 && cyclic < 1e-10, "Invariant drift of the inclined Kerr orbit exceeded 1e-10");
}

} // namespace

int main(int argc, char** argv) {
    const uint64_t kerr_periods = argc > 1 ? std::stoull(argv[1]) : 500;
    run(14.0, 28.0, 0.1);
    run(9.0, 11.0, 0.05);
    run_inclined_kerr(kerr_periods);
    return 0;
}
