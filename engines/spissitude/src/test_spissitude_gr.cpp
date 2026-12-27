// Christoffel symbols by automatic differentiation, general 4D geodesics, and Schwarzschild
// observables against exact quadratures.

#include "cartesian/chaos.hpp"
#include "cartesian/geodesic4d.hpp"
#include "cartesian/gr_geodesic.hpp"
#include "cartesian/kerr_geodesic.hpp"
#include "cartesian/schwarzschild_exact.hpp"
#include "cartesian/spacetime_metric.hpp"
#include "cartesian/spissitude_capi.hpp"
#include "cartesian/tape_geometry.hpp"
#include "test_require.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <iostream>
#include <numbers>
#include <random>
#include <string>
#include <vector>

using namespace cartesian::spissitude;

namespace {

constexpr double kPi = std::numbers::pi;

/// Largest componentwise difference, relative to the symbol size but not below `floor` times the
/// largest symbol at the point (components that cancel to zero have no relative accuracy).
double christoffel_error(const Christoffel4& a, const Christoffel4& b) {
    double scale = 0.0;
    double worst = 0.0;
    for (size_t m = 0; m < 4; ++m) {
        for (size_t i = 0; i < 4; ++i) {
            for (size_t j = 0; j < 4; ++j) scale = std::max(scale, std::abs(b[m][i][j]));
        }
    }
    for (size_t m = 0; m < 4; ++m) {
        for (size_t i = 0; i < 4; ++i) {
            for (size_t j = 0; j < 4; ++j) {
                worst = std::max(worst, std::abs(a[m][i][j] - b[m][i][j]) / std::max(std::abs(b[m][i][j]), 1e-3 * scale));
            }
        }
    }
    return worst;
}

template <typename Metric, typename Point>
double sweep_christoffel(const Metric& metric, Point&& point, const std::string& name) {
    double worst = 0.0;
    for (int k = 0; k < 5000; ++k) {
        const Vector4<double> x = point();
        worst = std::max(worst, christoffel_error(christoffel(metric, x), analytic_christoffel(metric, x)));
    }
    std::cout << "[Christoffel] " << name << ": automatic differentiation vs closed form, 5000 points, max error " << worst << "\n";
    return worst;
}

void test_christoffel() {
    std::mt19937_64 rng(5);
    std::uniform_real_distribution<double> uni(0.0, 1.0);
    const auto in = [&](double a, double b) { return a + (b - a) * uni(rng); };
    const auto outside = [&](double r0) {
        return [&, r0] { return Vector4<double>{in(-10, 10), r0 * std::exp(in(0.05, 4.0)), in(0.1, 3.0), in(0.0, 6.0)}; };
    };
    require(sweep_christoffel(SchwarzschildSpacetime{1.0}, outside(2.0), "Schwarzschild") < 1e-12, "Schwarzschild Christoffel mismatch");
    require(sweep_christoffel(KerrSpacetime{1.0, 0.9}, outside(1.4359), "Kerr a=0.9") < 1e-11, "Kerr Christoffel mismatch");
    require(sweep_christoffel(KerrSpacetime{1.0, -0.998}, outside(1.0633), "Kerr a=-0.998") < 1e-10, "Near-extremal Kerr Christoffel mismatch");
    require(sweep_christoffel(ReissnerNordstromSpacetime{1.0, 0.6}, outside(1.8), "Reissner-Nordstrom Q=0.6") < 1e-11, "RN Christoffel mismatch");
    require(sweep_christoffel(ReissnerNordstromSpacetime{1.0, 0.999}, outside(1.0448), "Reissner-Nordstrom Q=0.999") < 1e-10, "Near-extremal RN Christoffel mismatch");
    const auto cosmic = [&] { return Vector4<double>{in(0.2, 3.0), in(0.05, 0.9), in(0.1, 3.0), in(0.0, 6.0)}; };
    require(sweep_christoffel(FLRWSpacetime<PowerLawScaleFactor>{{1.0, 2.0 / 3.0}, 1.0}, cosmic, "FLRW matter k=+1") < 1e-12, "FLRW Christoffel mismatch");
    require(sweep_christoffel(FLRWSpacetime<PowerLawScaleFactor>{{1.0, 0.5}, -1.0}, cosmic, "FLRW radiation k=-1") < 1e-12, "FLRW Christoffel mismatch");
    require(sweep_christoffel(FLRWSpacetime<ExponentialScaleFactor>{{0.7}, 0.0}, cosmic, "de Sitter") < 1e-12, "de Sitter Christoffel mismatch");

    // Limits: Kerr(a=0) and Reissner-Nordstrom(Q=0) are Schwarzschild.
    const Vector4<double> x{0.0, 7.0, 1.1, 0.3};
    const Christoffel4 s = analytic_christoffel(SchwarzschildSpacetime{1.0}, x);
    require(christoffel_error(christoffel(KerrSpacetime{1.0, 0.0}, x), s) < 1e-13, "Kerr(a=0) != Schwarzschild");
    require(christoffel_error(christoffel(ReissnerNordstromSpacetime{1.0, 0.0}, x), s) < 1e-13, "RN(Q=0) != Schwarzschild");
    const Christoffel4 rn = christoffel(ReissnerNordstromSpacetime{1.0, 0.6}, x);
    const double f = 1.0 - 2.0 / 7.0 + 0.36 / 49.0;
    require(std::abs(rn[1][0][0] / (f * (1.0 / 49.0 - 0.36 / 343.0)) - 1.0) < 1e-14, "RN Gamma^r_tt is wrong");
}

void test_tape_metric() {
    // Schwarzschild with M = 1 as SSA tapes of (t, r, theta, phi):
    // g_tt = 2/r - 1, g_rr = 1/(1 - 2/r), g_thth = r^2, g_phph = r^2 sin(theta)^2.
    const std::vector<double> c{2.0, 1.0};
    const std::vector<CartesianInstr> gtt{
        {OP_LOAD_INPUT, 0, 0, 0, 0, 1, 0}, {OP_LOAD_CONST, 0, 1, 0, 0, 0, 0}, {OP_DIV, 0, 2, 1, 0, 0, 0},
        {OP_LOAD_CONST, 0, 3, 0, 0, 1, 0}, {OP_SUB, 0, 4, 2, 3, 0, 0}};
    std::vector<CartesianInstr> grr = gtt;
    grr.push_back({OP_NEG, 0, 4, 4, 0, 0, 0});
    grr.push_back({OP_DIV, 0, 4, 3, 4, 0, 0});
    const std::vector<CartesianInstr> gthth{{OP_LOAD_INPUT, 0, 0, 0, 0, 1, 0}, {OP_SQUARE, 0, 4, 0, 0, 0, 0}};
    const std::vector<CartesianInstr> gphph{
        {OP_LOAD_INPUT, 0, 0, 0, 0, 1, 0}, {OP_LOAD_INPUT, 0, 1, 0, 0, 2, 0}, {OP_SIN, 0, 1, 1, 0, 0, 0},
        {OP_MUL, 0, 2, 0, 1, 0, 0}, {OP_SQUARE, 0, 4, 2, 0, 0, 0}};
    const auto view = [&](const std::vector<CartesianInstr>& t) { return CartesianTapeView{t.data(), t.size(), c.data(), c.size(), 5, 4}; };
    std::array<CartesianTapeView, 10> comps{};
    comps[0] = view(gtt);
    comps[4] = view(grr);
    comps[7] = view(gthth);
    comps[9] = view(gphph);
    const TapeMetric tape(comps);
    const SchwarzschildSpacetime closed{1.0};
    std::mt19937_64 rng(9);
    std::uniform_real_distribution<double> uni(0.0, 1.0);
    double worst = 0.0;
    for (int k = 0; k < 1000; ++k) {
        const Vector4<double> x{uni(rng), 2.1 + 30.0 * uni(rng), 0.1 + 2.9 * uni(rng), uni(rng)};
        const Christoffel4 want = analytic_christoffel(closed, x);
        worst = std::max(worst, christoffel_error(christoffel(tape, x), want));
        std::array<double, 64> flat{};
        require(cartesian_spissitude_christoffel_tape(comps.data(), x.data(), flat.data()) == 0, "Christoffel C entry point failed");
        require(std::abs(flat[16 * 1 + 4 * 2 + 2] - want[1][2][2]) < 1e-12 * std::abs(want[1][2][2]), "Christoffel C entry point layout is wrong");
    }
    std::cout << "[Christoffel] Schwarzschild metric from SSA tapes: max error " << worst << "\n";
    require(worst < 1e-12, "Tape-differentiated Christoffel symbols mismatch");

    // The general integrator accepts the tape metric and gives the same orbit.
    Geodesic4State a;
    a.x = {0.0, 12.0, 1.2, 0.0};
    a.u = {0.0, -0.02, 0.01, 0.025};
    a = normalize_four_velocity(closed, a, -1.0);
    Geodesic4State b = a;
    for (int k = 0; k < 200; ++k) {
        a = geodesic_rk4_step(closed, a, 0.5);
        b = geodesic_rk4_step(tape, b, 0.5);
    }
    for (size_t i = 0; i < 4; ++i) require(std::abs(a.x[i] - b.x[i]) < 1e-11 * std::max(1.0, std::abs(a.x[i])), "Tape metric orbit differs");

    std::array<double, 64> flat{};
    const std::array<double, 4> x{0.0, 7.0, 1.0, 0.0};
    require(cartesian_spissitude_christoffel_tape(nullptr, x.data(), flat.data()) == 1, "Null tapes must be rejected");
    std::array<CartesianTapeView, 10> broken = comps;
    broken[0].output_reg = 5;
    require(cartesian_spissitude_christoffel_tape(broken.data(), x.data(), flat.data()) == 1, "Malformed tape must be rejected");
    broken = comps;
    broken[4] = CartesianTapeView{};
    require(cartesian_spissitude_christoffel_tape(broken.data(), x.data(), flat.data()) == 2, "Singular metric must be reported");
}

void test_general_geodesics() {
    // (a) Schwarzschild: an inclined orbit is the equatorial orbit in a tilted plane.
    {
        const SchwarzschildMetric eq{.mass = 1.0};
        const SchwarzschildSpacetime st{1.0};
        GeodesicState s = make_bound_timelike(eq, 14.0, 28.0);
        const double inc = 0.7;
        Geodesic4State g;
        g.x = {0.0, 14.0, 0.5 * kPi, 0.0};
        g.u = {s.ut, 0.0, -s.uphi * std::sin(inc), s.uphi * std::cos(inc)};
        double worst = 0.0;
        for (int k = 0; k < 20000; ++k) {
            s = rk4_step(eq, s, 0.05);
            g = geodesic_rk4_step(st, g, 0.05);
            worst = std::max({worst, std::abs(g.x[1] - s.r) / s.r, std::abs(std::cos(g.x[2]) - std::sin(inc) * std::sin(s.phi))});
        }
        std::cout << "[Geodesic4D] inclined Schwarzschild orbit vs equatorial code: max deviation " << worst << "\n";
        require(worst < 1e-9, "Inclined Schwarzschild orbit does not match the tilted equatorial orbit");
    }

    // (b) Kerr, off the equatorial plane: E, L, norm and the Carter constant are conserved.
    {
        const KerrSpacetime kerr{1.0, 0.9};
        Geodesic4State s;
        s.x = {0.0, 8.0, 1.0, 0.0};
        s.u = {0.0, 0.0, 0.025, 0.045};
        s = normalize_four_velocity(kerr, s, -1.0);
        const Vector4<double> p0 = lower_index(kerr, s);
        const double q0 = carter_constant(kerr, s, 1.0);
        const auto drift = [&](const Geodesic4State& e) {
            const Vector4<double> p = lower_index(kerr, e);
            return std::array<double, 4>{std::abs(p[0] - p0[0]), std::abs(p[3] - p0[3]),
                                         std::abs(carter_constant(kerr, e, 1.0) - q0), std::abs(geodesic_norm(kerr, e) + 1.0)};
        };
        const auto res = integrate_geodesic_rkf45(kerr, s, 5000.0);
        require(res.status == GeodesicStatus::ReachedEnd && res.state.x[1] > 2.0 && res.state.x[1] < 50.0, "Kerr orbit must stay bound");
        const auto d = drift(res.state);
        std::cout << "[Geodesic4D] Kerr a=0.9 inclined orbit, RKF45, tau=5000 (" << res.accepted_steps << " steps): drift E " << d[0]
                  << ", L " << d[1] << ", Carter Q " << d[2] << " (Q=" << q0 << "), norm " << res.max_norm_drift << "\n";
        require(q0 > 1.0 && *std::max_element(d.begin(), d.end()) < 1e-7, "Kerr constants of motion drifted");

        // The drift follows the tolerance: 1e-13 keeps it below 1e-10 up to this time, but it grows with the time.
        // test_spissitude_long_orbits follows the orbit for longer with the Hamiltonian integrator.
        AdaptiveOptions fine;
        fine.rel_tol = 1e-13;
        fine.abs_tol = 1e-15;
        const auto fine_res = integrate_geodesic_rkf45(kerr, s, 5000.0, fine);
        const auto f = drift(fine_res.state);
        std::cout << "[Geodesic4D] the same with relative tolerance 1e-13 (" << fine_res.accepted_steps << " steps): drift E " << f[0]
                  << ", L " << f[1] << ", Carter Q " << f[2] << ", norm " << fine_res.max_norm_drift << "\n";
        require(fine_res.status == GeodesicStatus::ReachedEnd && fine_res.max_norm_drift < 1e-10 &&
                    *std::max_element(f.begin(), f.end()) < 1e-10,
                "Kerr constants of motion drifted by more than 1e-10 at the tolerance 1e-13");

        // Convergence order of the fixed-step integrators against the tight adaptive solution.
        AdaptiveOptions tight;
        tight.rel_tol = 1e-14;
        tight.abs_tol = 1e-15;
        const Geodesic4State ref = integrate_geodesic_rkf45(kerr, s, 40.0, tight).state;
        std::array<double, 2> rk{};
        std::array<double, 2> gl{};
        for (size_t lvl = 0; lvl < 2; ++lvl) {
            const int n = 40 << lvl;
            Geodesic4State a = s;
            GeodesicPhaseState b = to_phase_state(kerr, s);
            for (int k = 0; k < n; ++k) {
                a = geodesic_rk4_step(kerr, a, 40.0 / n);
                b = hamiltonian_gauss4_step(kerr, b, 40.0 / n);
            }
            for (size_t i = 0; i < 4; ++i) {
                rk[lvl] = std::max(rk[lvl], std::abs(a.x[i] - ref.x[i]));
                gl[lvl] = std::max(gl[lvl], std::abs(b.x[i] - ref.x[i]));
            }
        }
        const double order_rk = std::log2(rk[0] / rk[1]);
        const double order_gl = std::log2(gl[0] / gl[1]);
        std::cout << "[Geodesic4D] observed order: RK4 " << order_rk << ", Hamiltonian Gauss-Legendre " << order_gl << "\n";
        require(order_rk > 3.7 && order_rk < 4.6 && order_gl > 3.7 && order_gl < 4.6, "Integrators must be fourth order");

        // Symplectic integration: p_t and p_phi exactly constant, H error bounded without growth.
        GeodesicPhaseState z = to_phase_state(kerr, s);
        double first = 0.0;
        double last = 0.0;
        for (int k = 0; k < 20000; ++k) {
            z = hamiltonian_gauss4_step(kerr, z, 1.0);
            const double e = std::abs(geodesic_hamiltonian(kerr, z) + 0.5);
            if (k < 2000) first = std::max(first, e);
            if (k >= 18000) last = std::max(last, e);
        }
        std::cout << "[Geodesic4D] Hamiltonian integrator, tau=20000, step 1: |H+1/2| <= " << first << " (first tenth), "
                  << last << " (last tenth)\n";
        require(z.p[0] == p0[0] && z.p[3] == p0[3], "Cyclic momenta must be conserved exactly");
        require(first < 1e-4 && last < 1.5 * first, "Hamiltonian error must stay bounded");
    }

    // (c) Kerr ISCO: a slightly perturbed circular orbit oscillates outside it and plunges inside.
    for (const auto& [spin, prograde] : {std::pair{0.0, true}, std::pair{0.9, true}, std::pair{0.9, false}, std::pair{-0.9, true}, std::pair{-0.9, false}}) {
        const KerrSpacetime kerr{1.0, spin};
        const KerrMetric closed{.mass = 1.0, .spin = spin};
        const double isco = closed.isco_radius(prograde); // co-rotating if prograde, for either sign of a
        const auto survives = [&](double r) {
            const Geodesic4State c = make_kerr_circular_timelike(kerr, r, prograde);
            require((c.u[3] * spin > 0.0) == prograde || spin == 0.0, "Circular orbit rotates in the wrong direction");
            const Geodesic4State rhs = geodesic_rhs(kerr, c);
            require(std::abs(rhs.u[1]) < 1e-15, "Circular orbit must have no radial acceleration");
            Geodesic4State kicked = c;
            kicked.u[1] = -1e-5;
            kicked = normalize_four_velocity(kerr, kicked, -1.0);
            const auto res = integrate_geodesic_rkf45(kerr, kicked, 20000.0, AdaptiveOptions{},
                                                      [&](const Geodesic4State& q, double) { return q.x[1] < 0.9 * r; });
            return res.status == GeodesicStatus::ReachedEnd;
        };
        require(survives(1.02 * isco), "Orbit just outside the ISCO must be stable");
        require(!survives(0.98 * isco), "Orbit just inside the ISCO must plunge");
        std::cout << "[Geodesic4D] Kerr a=" << spin << (prograde ? " prograde" : " retrograde") << ": integrated stability changes between 0.98 and 1.02 r_ISCO = "
                  << isco << "\n";
    }

    // (d) Equatorial Kerr photon: the general integrator reproduces the dedicated tracer.
    {
        const KerrMetric m{.mass = 1.0, .spin = 0.9};
        const KerrSpacetime st{1.0, 0.9};
        const KerrNullState k = make_kerr_scattering_null(m, 40.0, 4.0);
        const auto traced = trace_kerr_null_geodesic(m, 40.0, 4.0, 0.002, 100000);
        Geodesic4State g;
        g.x = {0.0, 40.0, 0.5 * kPi, 0.0};
        g.u = {kerr_ut(m, 40.0, 1.0, 4.0), k.ur, 0.0, kerr_uphi(m, 40.0, 1.0, 4.0)};
        double phi_out = 0.0;
        Geodesic4State prev = g;
        const auto res = integrate_geodesic_rkf45(st, g, 1000.0, AdaptiveOptions{.max_step = 0.05}, [&](const Geodesic4State& q, double) {
            if (q.u[1] > 0.0 && q.x[1] >= 40.0) {
                phi_out = prev.x[3] + (q.x[3] - prev.x[3]) * (40.0 - prev.x[1]) / (q.x[1] - prev.x[1]);
                return true;
            }
            prev = q;
            return false;
        });
        std::cout << "[Geodesic4D] Kerr photon b=+4M: total dphi " << phi_out << " vs equatorial tracer " << traced.total_dphi << "\n";
        require(res.status == GeodesicStatus::Stopped && std::abs(phi_out - traced.total_dphi) < 1e-7, "Kerr photon differs from the equatorial tracer");
    }

    // (e) FLRW: cosmological redshift, comoving distance and decay of peculiar momentum.
    for (double curvature : {0.0, -1.0, 1.0}) {
        const FLRWSpacetime<PowerLawScaleFactor> flrw{{1.0, 2.0 / 3.0}, curvature};
        const double chi0 = 0.1;
        const auto areal = [&](double chi) { return curvature > 0.0 ? std::sin(chi) : curvature < 0.0 ? std::sinh(chi) : chi; };
        Geodesic4State ph;
        ph.x = {0.125, areal(chi0), 0.5 * kPi, 0.0};
        ph.u = {0.0, std::sqrt(1.0 - curvature * ph.x[1] * ph.x[1]) / flrw.scale(0.125), 0.0, 0.0};
        ph = normalize_four_velocity(flrw, ph, 0.0);
        const double e0 = ph.u[0] * flrw.scale(ph.x[0]);
        const auto res = integrate_geodesic_rkf45(flrw, ph, 10.0, AdaptiveOptions{}, [](const Geodesic4State& q, double) { return q.x[0] >= 0.4; });
        const double t = res.state.x[0];
        const double chi = chi0 + 3.0 * (std::cbrt(t) - 0.5); // int dt / a
        require(res.status == GeodesicStatus::Stopped, "FLRW photon did not reach t = 0.4");
        require(std::abs(res.state.u[0] * flrw.scale(t) / e0 - 1.0) < 1e-9, "FLRW redshift law violated");
        require(std::abs(res.state.x[1] - areal(chi)) < 1e-9, "FLRW comoving distance is wrong");
        Geodesic4State p;
        p.x = {0.5, 0.2, 0.5 * kPi, 0.0};
        p.u = {0.0, 0.4, 0.0, 0.0};
        p = normalize_four_velocity(flrw, p, -1.0);
        const auto momentum = [&](const Geodesic4State& q) { // a * |peculiar momentum|
            const double a = flrw.scale(q.x[0]);
            return a * a * q.u[1] / std::sqrt(1.0 - curvature * q.x[1] * q.x[1]);
        };
        const auto m = integrate_geodesic_rkf45(flrw, p, 1.0);
        require(std::abs(momentum(m.state) / momentum(p) - 1.0) < 1e-9, "Peculiar momentum must decay as 1/a");
    }
    std::cout << "[Geodesic4D] FLRW redshift, comoving distance and momentum decay verified for k = 0, -1, +1\n";
}

void test_exact_references() {
    const SchwarzschildMetric bh{.mass = 1.0};
    // Reference constants: 40-digit mpmath quadrature of the first integrals (r = r_0 + x^2 near turning points).
    struct Orbit {
        double rp, ra, dtau, reference;
    };
    for (const Orbit& o : {Orbit{200.0, 300.0, 0.5, 0.080047290407253031242}, Orbit{80.0, 120.0, 0.25, 0.20608460888183103271}, Orbit{14.0, 28.0, 0.02, 1.3482800244984678681}}) {
        const double exact = exact_perihelion_precession(bh, o.rp, o.ra);
        require(std::abs(exact / o.reference - 1.0) < 1e-14, "Precession quadrature disagrees with the reference value");
        const auto one = measure_perihelion_precession(bh, o.rp, o.ra, o.dtau, 1000000);
        const auto many = measure_multi_orbit_precession(bh, o.rp, o.ra, 4, o.dtau, 1000000);
        const double err1 = std::abs(one.measured_precession_rad / exact - 1.0);
        const double err4 = std::abs(many.mean_precession_rad / exact - 1.0);
        std::cout << "[Precession] r_p=" << o.rp << "M r_a=" << o.ra << "M: exact " << exact << " rad, integrator error " << err1
                  << " (one orbit), " << err4 << " (mean of 4); 1PN formula gap " << std::abs(one.einstein_approx_rad / exact - 1.0) << "\n";
        require(one.completed_orbit && many.orbits_completed == 4, "Orbit did not complete");
        require(err1 < 1e-9 && err4 < 1e-9, "Perihelion precession differs from the exact integral by more than 1e-9");
    }
    // Near the separatrix r_a^-1 + 2 r_p^-1 = 1/(2M) the integrand is sharply peaked.
    require(std::abs(exact_perihelion_precession(bh, 4.01, 1000.0) / 21.197998087414680682 - 1.0) < 1e-13, "Near-separatrix precession quadrature is wrong");
    require(std::abs(exact_shapiro_delay(bh, 40.0, 5.2) / 48.870594930335090876 - 1.0) < 1e-13, "Near-critical Shapiro quadrature is wrong");
    // Mercury (a = 5.790905e7 km, e = 0.205630, GM/c^2 = 1.4766250 km): the 1PN formula itself is
    // off by about 1.2e-7, so a 1e-7 gate must refer to the exact integral.
    {
        const double a = 5.790905e7 / 1.4766250;
        const double e = 0.205630;
        const double rp = a * (1.0 - e);
        const double ra = a * (1.0 + e);
        const double exact = exact_perihelion_precession(bh, rp, ra);
        const double p = a * (1.0 - e * e);
        const double gap = 1.0 - einstein_perihelion_precession(bh, rp, ra) / exact;
        std::cout << "[Precession] Mercury: " << exact << " rad per orbit, 1PN gap " << gap << "\n";
        require(std::abs(gap / ((18.0 + e * e) / (4.0 * p)) - 1.0) < 1e-3, "Mercury 1PN gap must equal the 2PN term");
    }

    struct Ray {
        double b, reference;
    };
    for (const Ray& ray : {Ray{25.0, 17.806654319919678056}, Ray{50.0, 14.485724270470570053}, Ray{100.0, 11.515896572414037839}}) {
        const double exact = exact_shapiro_delay(bh, 500.0, ray.b);
        require(std::abs(exact / ray.reference - 1.0) < 1e-13, "Shapiro quadrature disagrees with the reference value");
        const auto sh = measure_shapiro_time_delay(bh, 500.0, ray.b, 0.05, 100000);
        std::cout << "[Shapiro] b=" << ray.b << "M: exact " << exact << "M, integrator error " << std::abs(sh.measured_excess_delay - exact)
                  << "M, finite-R 1PN gap " << sh.gap_vs_1pn << "\n";
        require(sh.escaped && std::abs(sh.measured_excess_delay - exact) < 1e-7, "Shapiro delay differs from the exact integral");
        // The gap is second-order physics: 15 pi M^2 / (2 b) up to third order.
        require(std::abs(exact - sh.analytic_shapiro_1pn - 7.5 * kPi / ray.b) < 120.0 / (ray.b * ray.b), "1PN gap is not the 2PN term");
    }
    for (const Ray& ray : {Ray{80.0, 0.051928495222718555064}, Ray{6.0, 1.7194314461554859644}}) {
        const double start = (ray.b > 10.0) ? 4000.0 : 40.0;
        const double exact = exact_light_deflection(bh, start, ray.b);
        require(std::abs(exact / ray.reference - 1.0) < 1e-12, "Deflection quadrature disagrees with the reference value");
        const auto bend = measure_light_deflection(bh, start, ray.b, (ray.b > 10.0) ? 0.1 : 0.005, 200000);
        std::cout << "[Deflection] b=" << ray.b << "M from r=" << start << "M: exact " << exact << " rad, integrator error "
                  << std::abs(bend.measured_deflection_rad - exact) << "\n";
        require(bend.escaped_to_r_start && std::abs(bend.measured_deflection_rad - exact) < 1e-8, "Light deflection differs from the exact integral");
    }
}

void test_capture() {
    const SchwarzschildMetric bh{.mass = 1.0};
    const double b_crit = bh.critical_impact_parameter();
    // No subcritical photon may be reported as escaping, at any step size in use; no
    // supercritical photon as captured.
    for (double h : {0.1, 0.05, 0.02, 0.01}) {
        int wrong = 0;
        int wrong_shapiro = 0;
        for (int k = 0; k < 1000; ++k) {
            const double b = b_crit * (k + 0.5) / 1000.0;
            const auto ray = measure_light_deflection(bh, 40.0, b, h, 100000);
            wrong += (ray.captured_by_horizon && !ray.escaped_to_r_start) ? 0 : 1;
            const auto sh = measure_shapiro_time_delay(bh, 40.0, b, h, 100000);
            wrong_shapiro += (sh.captured_by_horizon && !sh.escaped) ? 0 : 1;
        }
        std::cout << "[Capture] dlambda=" << h << ": " << wrong << " / 1000 subcritical rays misclassified (deflection), "
                  << wrong_shapiro << " (Shapiro)\n";
        require(wrong == 0 && wrong_shapiro == 0, "Subcritical photon reported as escaping");
        for (int k = 1; k <= 200; ++k) {
            const auto ray = measure_light_deflection(bh, 40.0, b_crit * (1.0 + 0.005 * k), h, 100000);
            require(ray.escaped_to_r_start && !ray.captured_by_horizon, "Supercritical photon reported as captured");
        }
    }
    // Steps that are far too large may fail to classify a ray but must not return a wrong answer
    // as valid: no subcritical escape, and an escaping ray must be close to the exact delay.
    int failed = 0;
    for (double h : {1.0, 2.0}) {
        for (int k = 0; k < 1000; ++k) {
            const double sub = b_crit * (k + 0.5) / 1000.0;
            const double super = b_crit * (1.0 + 0.002 * (k + 1));
            const auto ray = measure_light_deflection(bh, 40.0, sub, h, 20000);
            const auto sh = measure_shapiro_time_delay(bh, 40.0, sub, h, 20000);
            const auto kerr = trace_kerr_null_geodesic(KerrMetric{.mass = 1.0, .spin = 0.0}, 40.0, sub, h, 20000);
            require(!ray.escaped_to_r_start && !sh.escaped && !kerr.escaped_to_r_start, "Coarse step: subcritical photon reported as escaping");
            const auto out = measure_shapiro_time_delay(bh, 40.0, super, h, 20000);
            require(out.escaped != (out.captured_by_horizon || out.integration_failed), "Shapiro ray must have one status");
            require(!out.escaped || std::abs(out.measured_excess_delay - exact_shapiro_delay(bh, 40.0, super)) < 0.1, "Coarse step: wrong Shapiro delay reported as valid");
            require(out.escaped || std::isnan(out.measured_excess_delay), "A failed Shapiro ray must not return a delay");
            failed += out.integration_failed ? 1 : 0;
        }
    }
    require(failed > 0, "The coarse-step sweep was expected to exercise the failure path");
    // The Kerr tracer's failure path: one step across the turning region of a near-critical photon.
    int kerr_failed = 0;
    for (int k = 1; k <= 400; ++k) {
        const KerrMetric fast{.mass = 1.0, .spin = 0.9};
        const auto ray = trace_kerr_null_geodesic(fast, 40.0, fast.prograde_critical_impact_parameter() * (1.0 + 0.002 * k), 5.0, 20000);
        require(!ray.escaped_to_r_start || ray.max_null_norm_drift <= kMaxPhotonNormDrift, "Kerr ray with a large norm drift reported as an escape");
        kerr_failed += ray.integration_failed ? 1 : 0;
    }
    for (double h : {1.0, 3.0, 5.0, 8.0}) {
        for (int k = 0; k < 1000; ++k) {
            const KerrMetric fast{.mass = 1.0, .spin = 0.9};
            const double b = fast.prograde_critical_impact_parameter() * (k + 0.5) / 1000.0;
            require(!trace_kerr_null_geodesic(fast, 40.0, b, h, 20000).escaped_to_r_start, "Coarse step: subcritical Kerr photon reported as escaping");
        }
    }
    require(photon_ray_failed(2.9, 3.0, 0.0) && photon_ray_failed(3.5, 3.0, 0.01) && photon_ray_failed(3.5, 3.0, std::nan("")) &&
                !photon_ray_failed(3.0, 3.0, 1e-9), "Photon ray consistency check is wrong");
    require(kerr_failed > 0, "The coarse Kerr sweep was expected to exercise the failure path");
    // The capture radius never exceeds the photon orbit, whatever stop factor is requested.
    for (double factor : {0.0, 1.8, 3.0}) {
        for (int k = 1; k <= 100; ++k) {
            const double b = b_crit * (1.0 + 1e-3 * k);
            require(measure_light_deflection(bh, 40.0, b, 0.01, 20000, factor).escaped_to_r_start, "Scattered photon reported as captured");
            require(measure_shapiro_time_delay(bh, 40.0, b, 0.01, 20000, factor).escaped, "Scattered photon reported as captured (Shapiro)");
            require(measure_light_deflection(bh, 40.0, b_crit * k / 101.0, 0.02, 20000, factor).captured_by_horizon, "Subcritical photon not captured");
        }
    }
    // Issue 11 gate: |b_crit - 3 sqrt(3) M| < 1e-8.
    for (double h : {0.02, 0.01, 0.005}) {
        const double err = std::abs(bisect_critical_impact_parameter(bh, 40.0, h, 200000) - b_crit);
        std::cout << "[Capture] bisected b_crit at dlambda=" << h << ": error " << err << " M\n";
        require(err < 1e-8, "Critical impact parameter error exceeded 1e-8");
    }
    // Kerr, including near-extremal spin where the prograde photon orbit is within 1% of r_+.
    for (double spin : {0.0, 0.9, 0.998, 0.999, 0.9999, -0.9999}) {
        const KerrMetric kerr{.mass = 1.0, .spin = spin};
        const double pro = bisect_kerr_critical_impact_parameter(kerr, true, 40.0, 0.002, 200000);
        const double retro = bisect_kerr_critical_impact_parameter(kerr, false, 40.0, 0.002, 200000);
        const double ep = std::abs(pro / kerr.prograde_critical_impact_parameter() - 1.0);
        const double em = std::abs(retro / kerr.retrograde_critical_impact_parameter() - 1.0);
        std::cout << "[Capture] Kerr a=" << spin << "M: bisected b_crit relative errors " << ep << " (b>0), " << em << " (b<0)\n";
        require(ep < 1e-8 && em < 1e-8, "Kerr critical impact parameter is wrong");
    }
    // Turning points that do not belong to one bound orbit are rejected.
    for (const auto& [rp, ra] : {std::pair{4.5, 8.0}, std::pair{5.0, 8.0}, std::pair{4.2, 30.0}}) {
        require_throws([&, rp = rp, ra = ra] { (void)make_bound_timelike(bh, rp, ra); }, "Invalid turning points accepted");
    }
    const auto valid = measure_perihelion_precession(bh, 6.0, 10.0, 0.005, 1000000);
    require(valid.completed_orbit && std::abs(valid.measured_precession_rad / exact_perihelion_precession(bh, 6.0, 10.0) - 1.0) < 1e-9,
            "Strong-field orbit (6M, 10M) must be accepted and precess correctly");
}

void test_lyapunov() {
    // Regular orbit: lambda(T) decreases like ln(T)/T with linear growth of the tangent map.
    const std::vector<double> times{100.0, 300.0, 1000.0, 3000.0, 10000.0};
    const auto reg = lyapunov_convergence(make_henon_heiles_state(1.0 / 12.0, 0.1, 0.0), 0.01, times);
    const auto cha = lyapunov_convergence(make_henon_heiles_state(1.0 / 6.0, -0.1, 0.1), 0.01, times);
    for (size_t i = 0; i < times.size(); ++i) {
        std::cout << "[Lyapunov] T=" << times[i] << ": regular " << reg.checkpoints[i].lambda << " (growth exponent "
                  << reg.checkpoints[i].growth_exponent << "), chaotic " << cha.checkpoints[i].lambda << "\n";
    }
    std::cout << "[Lyapunov] chaotic block mean " << cha.block_mean << " +- " << cha.block_standard_error << " (" << cha.blocks_used
              << " blocks), regular block mean " << reg.block_mean << "\n";
    for (size_t i = 1; i < times.size(); ++i) {
        require(reg.checkpoints[i].lambda < reg.checkpoints[i - 1].lambda, "Regular finite-time exponent must decrease with T");
        require(reg.checkpoints[i].lambda < 2.0 * std::log(times[i]) / times[i], "Regular finite-time exponent must be bounded by 2 ln(T)/T");
        require(std::abs(reg.checkpoints[i].growth_exponent - 1.0) < 0.35, "Regular tangent map must grow linearly");
        require(cha.checkpoints[i].lambda > 10.0 * std::log(times[i]) / times[i] || times[i] < 1000.0, "Chaotic exponent must exceed the regular scaling");
    }
    require(std::abs(cha.block_mean - cha.checkpoints.back().lambda) < 4.0 * cha.block_standard_error + 2e-3, "Block mean and lambda(T) disagree");
    require(cha.block_mean > 10.0 * cha.block_standard_error, "Chaotic exponent must be significantly positive");
    require(reg.max_energy_drift < 1e-9 && cha.max_energy_drift < 1e-9, "Symplectic energy drift exceeded 1e-9");
}

} // namespace

int main() {
    test_christoffel();
    test_tape_metric();
    test_general_geodesics();
    test_exact_references();
    test_capture();
    test_lyapunov();
    return 0;
}
