// Symplectic integrators: order, the 1e6-step energy gate, structure preservation, ensembles, Poincare
// sections, Lyapunov spectra, and the implicit integrator for non-separable systems.

#include "cartesian/applicate_capi.hpp"
#include "cartesian/symplectic.hpp"
#include "cartesian/symplectic_implicit.hpp"
#include "cartesian/trajectory_analysis.hpp"
#include "tape_builder.hpp"
#include "test_support.hpp"

#include <algorithm>
#include <array>
#include <numbers>
#include <vector>

using namespace cartesian::applicate;
using namespace cartesian::applicate::testing;

namespace {

using Vec = std::vector<double>;
constexpr double kPi = std::numbers::pi;

const OwnedTape& kinetic(uint32_t dof) {
    static const OwnedTape one([](TapeBuilder& b) { return half_sum_of_squares(b, 1); });
    static const OwnedTape two([](TapeBuilder& b) { return half_sum_of_squares(b, 2); });
    return dof == 1 ? one : two;
}
const OwnedTape& kepler() {
    static const OwnedTape t(kepler_potential);
    return t;
}
const OwnedTape& henon_heiles() {
    static const OwnedTape t(henon_heiles_potential);
    return t;
}

/// Exact Kepler orbit (mu = a = 1) started at pericentre.
std::array<double, 4> kepler_orbit(double e, double t) {
    double anomaly = t;
    for (int i = 0; i < 50; ++i) {
        anomaly -= (anomaly - e * std::sin(anomaly) - t) / (1.0 - e * std::cos(anomaly));
    }
    const double r = 1.0 - e * std::cos(anomaly);
    const double s = std::sqrt(1.0 - e * e);
    return {std::cos(anomaly) - e, s * std::sin(anomaly), -std::sin(anomaly) / r, s * std::cos(anomaly) / r};
}
struct State {
    Vec q, p;
};
State kepler_start(double e) { return {{1.0 - e, 0.0}, {0.0, std::sqrt((1.0 + e) / (1.0 - e))}}; }

/// Henon-Heiles state on the section x = 0 with p_x > 0 fixed by the energy.
State henon_heiles_state(double energy, double y, double py) {
    const double px2 = 2.0 * energy - py * py - y * y + (2.0 / 3.0) * y * y * y;
    return {{0.0, y}, {std::sqrt(px2), py}};
}
double henon_heiles_energy(const Vec& q, const Vec& p) {
    return 0.5 * (p[0] * p[0] + p[1] * p[1] + q[0] * q[0] + q[1] * q[1]) + q[0] * q[0] * q[1] - q[1] * q[1] * q[1] / 3.0;
}

void test_coefficients() {
    for (const auto m : {SymplecticMethod::StormerVerlet, SymplecticMethod::Yoshida4, SymplecticMethod::Yoshida6}) {
        const SymplecticStages& s = symplectic_stages(m);
        double drift = 0.0;
        double kick = 0.0;
        double cubes = 0.0;
        double fifths = 0.0;
        for (size_t i = 0; i <= s.stages; ++i) drift += s.drift[i];
        for (size_t i = 0; i < s.stages; ++i) {
            kick += s.kick[i];
            cubes += std::pow(s.kick[i], 3);
            fifths += std::pow(s.kick[i], 5);
        }
        CHECK_NEAR(drift, 1.0, 1e-15);
        CHECK_NEAR(kick, 1.0, 1e-15);
        if (m != SymplecticMethod::StormerVerlet) CHECK_NEAR(cubes, 0.0, 2e-15);
        if (m == SymplecticMethod::Yoshida6) CHECK_NEAR(fifths, 0.0, 5e-15);
    }
    CHECK(throws<std::invalid_argument>([] { (void)symplectic_stages(static_cast<SymplecticMethod>(3)); }));
}

void test_orders() {
    // Global position error at t = 3 on a Kepler orbit with e = 0.3 against the closed-form solution.
    const auto exact = kepler_orbit(0.3, 3.0);
    struct Row {
        SymplecticMethod method;
        const char* name;
        uint64_t coarse;
        double order;
    };
    for (const Row& r : {Row{SymplecticMethod::StormerVerlet, "Stormer-Verlet", 200, 2.0},
                         Row{SymplecticMethod::Yoshida4, "Yoshida-4", 100, 4.0},
                         Row{SymplecticMethod::Yoshida6, "Yoshida-6", 60, 6.0}}) {
        std::array<double, 3> err{};
        for (size_t level = 0; level < 3; ++level) {
            const uint64_t steps = r.coarse << level;
            State s = kepler_start(0.3);
            integrate_separable(kinetic(2), kepler(), r.method, s.q, s.p, 3.0 / static_cast<double>(steps), steps);
            err[level] = std::hypot(s.q[0] - exact[0], s.q[1] - exact[1]);
        }
        const double p1 = std::log2(err[0] / err[1]);
        const double p2 = std::log2(err[1] / err[2]);
        std::cout << "  " << r.name << " on Kepler e=0.3: errors " << err[0] << " " << err[1] << " " << err[2]
                  << ", observed orders " << p1 << " " << p2 << "\n";
        CHECK_NEAR(p1, r.order, 0.1);
        CHECK_NEAR(p2, r.order, 0.05);
    }
}

void test_energy_gate() {
    // Issue 8: relative energy drift below 1e-10 over 1e6 Yoshida-4 steps at dt = 1e-3.
    const OwnedTape pendulum([](TapeBuilder& b) { return b.constant(1.0) - cos(b.input(0)); });
    struct Row {
        const char* name;
        const OwnedTape* v;
        State s;
    };
    std::vector<Row> rows;
    rows.push_back({"pendulum q0=1.5", &pendulum, {{1.5}, {0.25}}});
    rows.push_back({"Kepler e=0.1", &kepler(), kepler_start(0.1)});
    rows.push_back({"Kepler e=0.3", &kepler(), kepler_start(0.3)});
    rows.push_back({"Kepler e=0.6", &kepler(), kepler_start(0.6)});
    rows.push_back({"Henon-Heiles E=1/12", &henon_heiles(), henon_heiles_state(1.0 / 12.0, 0.1, 0.0)});
    rows.push_back({"Henon-Heiles E=1/6", &henon_heiles(), henon_heiles_state(1.0 / 6.0 - 1e-9, -0.1, 0.1)});
    for (Row& r : rows) {
        const auto dof = static_cast<uint32_t>(r.s.q.size());
        const NdofSummary s =
            integrate_separable(kinetic(dof), *r.v, SymplecticMethod::Yoshida4, r.s.q, r.s.p, 1e-3, 1'000'000);
        std::cout << "  Yoshida-4, 1e6 steps, dt=1e-3, " << r.name << ": max |dH/H0| = " << s.max_rel_energy_drift << "\n";
        CHECK(s.max_rel_energy_drift < 1e-10);
        CHECK(s.steps_executed == 1'000'000);
    }
}

void test_two_body() {
    // Planar two-body problem in inertial coordinates: 4 degrees of freedom, masses 1 and 0.5.
    const OwnedTape t([](TapeBuilder& b) {
        const Expr first = 0.5 * (sq(b.input(0)) + sq(b.input(1)));
        return first + (sq(b.input(2)) + sq(b.input(3)));
    });
    const OwnedTape v([](TapeBuilder& b) {
        const Expr dx = b.input(0) - b.input(2);
        const Expr dy = b.input(1) - b.input(3);
        return (-0.5) * (1.0 / sqrt(sq(dx) + sq(dy)));
    });
    Vec q = {-0.3, 0.0, 0.7, 0.0};
    Vec p = {0.1, -0.5, -0.1, 0.55};
    const auto momentum = [&] { return std::array{p[0] + p[2], p[1] + p[3]}; };
    const auto angular = [&] { return q[0] * p[1] - q[1] * p[0] + q[2] * p[3] - q[3] * p[2]; };
    const auto p0 = momentum();
    const double l0 = angular();
    const NdofSummary s = integrate_separable(t, v, SymplecticMethod::Yoshida6, q, p, 2e-3, 100'000);
    CHECK(s.max_rel_energy_drift < 1e-10);
    // Both are invariants of every kick and drift separately, so only rounding remains.
    CHECK_NEAR(momentum()[0], p0[0], 1e-12);
    CHECK_NEAR(momentum()[1], p0[1], 1e-12);
    CHECK_NEAR(angular(), l0, 1e-12);
}

void test_structure() {
    // Reversibility: flipping the momenta retraces the orbit.
    State s = kepler_start(0.5);
    const State s0 = s;
    integrate_separable(kinetic(2), kepler(), SymplecticMethod::Yoshida6, s.q, s.p, 0.01, 2000);
    integrate_separable(kinetic(2), kepler(), SymplecticMethod::Yoshida6, s.q, s.p, -0.01, 2000);
    CHECK_NEAR(s.q[0], s0.q[0], 1e-11);
    CHECK_NEAR(s.p[1], s0.p[1], 1e-11);

    // The Jacobian M of the numerical flow satisfies M^T J M = J and agrees with finite differences.
    for (const auto method : {SymplecticMethod::StormerVerlet, SymplecticMethod::Yoshida4, SymplecticMethod::Yoshida6}) {
        const State h = henon_heiles_state(1.0 / 8.0, 0.2, 0.05);
        TangentFlow flow(kinetic(2), henon_heiles(), method, h.q, h.p);
        for (int i = 0; i < 200; ++i) flow.step(0.05);
        double worst = 0.0;
        for (size_t a = 0; a < 4; ++a) {
            for (size_t b = 0; b < 4; ++b) {
                const auto u = flow.tangent(a);
                const auto w = flow.tangent(b);
                const double form = u[0] * w[2] + u[1] * w[3] - u[2] * w[0] - u[3] * w[1];
                const double want = (b == a + 2) ? 1.0 : ((a == b + 2) ? -1.0 : 0.0);
                worst = std::max(worst, std::abs(form - want));
            }
        }
        CHECK(worst < 1e-11);
        for (size_t k = 0; k < 4; ++k) {
            const auto end = [&](double eps) {
                State x = h;
                (k < 2 ? x.q[k] : x.p[k - 2]) += eps;
                integrate_separable(kinetic(2), henon_heiles(), method, x.q, x.p, 0.05, 200);
                return x;
            };
            const State plus = end(1e-5);
            const State minus = end(-1e-5);
            for (size_t c = 0; c < 2; ++c) {
                CHECK_NEAR(flow.tangent(k)[c], (plus.q[c] - minus.q[c]) / 2e-5, 1e-6);
                CHECK_NEAR(flow.tangent(k)[c + 2], (plus.p[c] - minus.p[c]) / 2e-5, 1e-6);
            }
        }
    }
}

void test_blow_up_is_reported() {
    // An unstable run must not report zero drift because a comparison dropped the NaN.
    const OwnedTape quartic([](TapeBuilder& b) { return sq(sq(b.input(0))); });
    Vec q = {10.0};
    Vec p = {0.0};
    const NdofSummary s = integrate_separable(kinetic(1), quartic, SymplecticMethod::Yoshida4, q, p, 1.0, 200);
    CHECK(!std::isfinite(s.max_energy_drift));
    const SymplecticSummary y = integrate_yoshida4(kinetic(1), quartic, 10.0, 0.0, 1.0, 200);
    CHECK(!std::isfinite(y.max_energy_drift));
}

void test_ensemble() {
    constexpr size_t n = 19; // two full blocks and a tail of three
    TrajectoryEnsemble ens(kinetic(2), henon_heiles(), 2, n);
    std::vector<State> single;
    for (size_t i = 0; i < n; ++i) {
        const State s = henon_heiles_state(0.02 + 0.006 * static_cast<double>(i), 0.01 * static_cast<double>(i), 0.03);
        for (size_t d = 0; d < 2; ++d) {
            ens.q()[d * n + i] = s.q[d];
            ens.p()[d * n + i] = s.p[d];
        }
        single.push_back(s);
    }
    const Vec e0 = ens.energies();
    const Vec drift = ens.integrate(SymplecticMethod::Yoshida4, 0.01, 3000);
    for (size_t i = 0; i < n; ++i) {
        CHECK_NEAR(e0[i], henon_heiles_energy(single[i].q, single[i].p), 1e-15);
        const NdofSummary s =
            integrate_separable(kinetic(2), henon_heiles(), SymplecticMethod::Yoshida4, single[i].q, single[i].p, 0.01, 3000);
        // Same operations in the same order; the tolerance only allows for compiler-dependent contraction.
        CHECK_NEAR(drift[i], s.max_energy_drift, 1e-13);
        for (size_t d = 0; d < 2; ++d) {
            CHECK_NEAR(ens.q()[d * n + i], single[i].q[d], 1e-10);
            CHECK_NEAR(ens.p()[d * n + i], single[i].p[d], 1e-10);
        }
        CHECK(drift[i] < 1e-8);
    }
}

void test_poincare() {
    // Uncoupled oscillators with frequencies 1 and sqrt(2): crossings of q_0 = 0 upwards happen at
    // t = 2 pi k + 3 pi / 2 for q_0(0) = 1, and q_1 there is known in closed form.
    const OwnedTape v([](TapeBuilder& b) { const Expr x = b.input(0); return 0.5 * sq(x) + sq(b.input(1)); });
    const Vec q = {1.0, 0.8};
    const Vec p = {0.0, 0.0};
    const auto pts = poincare_section(kinetic(2), v, q, p, {.coordinate = 0, .value = 0.0, .direction = +1},
                                      SymplecticMethod::Yoshida6, 0.02, 100'000, 40);
    CHECK(pts.size() == 40);
    for (size_t k = 0; k < pts.size(); ++k) {
        const double t = 2.0 * kPi * static_cast<double>(k) + 1.5 * kPi;
        CHECK_NEAR(pts[k].time, t, 1e-8);
        CHECK_NEAR(pts[k].q[0], 0.0, 1e-13);
        CHECK_NEAR(pts[k].q[1], 0.8 * std::cos(std::numbers::sqrt2 * t), 1e-8);
        CHECK(pts[k].p[0] > 0.0);
    }
    const auto both = poincare_section(kinetic(2), v, q, p, {.coordinate = 0, .value = 0.0, .direction = 0},
                                       SymplecticMethod::Yoshida6, 0.02, 100'000, 41);
    CHECK_NEAR(both[1].time - both[0].time, kPi, 1e-8);

    // Henon-Heiles: every section point lies on the energy surface.
    const State h = henon_heiles_state(1.0 / 8.0, 0.1, 0.1);
    const auto hh = poincare_section(kinetic(2), henon_heiles(), h.q, h.p, {}, SymplecticMethod::Yoshida6, 0.02, 200'000, 200);
    CHECK(hh.size() == 200);
    for (const SectionCrossing& c : hh) {
        CHECK_NEAR(henon_heiles_energy(c.q, c.p), 1.0 / 8.0, 1e-9);
        CHECK_NEAR(c.q[0], 0.0, 1e-13);
    }
}

void test_lyapunov() {
    // Linear saddle times oscillator: spectrum {+1, 0, 0, -1}.
    const OwnedTape v([](TapeBuilder& b) { const Expr x = b.input(0); return 0.5 * sq(b.input(1)) - 0.5 * sq(x); });
    const Vec zero = {0.0, 0.0};
    const auto linear = lyapunov_spectrum(kinetic(2), v, zero, zero, SymplecticMethod::Yoshida6, 0.02, 20'000, 2'000);
    CHECK_NEAR(linear[0], 1.0, 1e-8);
    CHECK_NEAR(linear[1], 0.0, 1e-2);
    CHECK_NEAR(linear[2], 0.0, 1e-2);
    CHECK_NEAR(linear[3], -1.0, 1e-8);

    const State chaotic = henon_heiles_state(1.0 / 6.0 - 1e-9, -0.1, 0.1);
    const auto hh = lyapunov_spectrum(kinetic(2), henon_heiles(), chaotic.q, chaotic.p, SymplecticMethod::Yoshida4, 0.02,
                                      200'000, 1'000);
    std::cout << "  Henon-Heiles E=1/6 finite-time spectrum (T=4000): " << hh[0] << " " << hh[1] << " " << hh[2] << " "
              << hh[3] << "\n";
    CHECK(hh[0] > 0.05 && hh[0] < 0.2);
    // The tangent map has determinant 1, and symplecticity pairs the exponents as +-lambda.
    CHECK_NEAR(hh[0] + hh[1] + hh[2] + hh[3], 0.0, 1e-10);
    CHECK_NEAR(hh[0] + hh[3], 0.0, 5e-3);
    CHECK_NEAR(hh[1], 0.0, 5e-3);

    const State regular = henon_heiles_state(1.0 / 100.0, 0.05, 0.0);
    const auto reg = lyapunov_spectrum(kinetic(2), henon_heiles(), regular.q, regular.p, SymplecticMethod::Yoshida4, 0.02,
                                       200'000, 1'000);
    CHECK(std::abs(reg[0]) < 5e-3);
}

void test_double_pendulum() {
    // H = p^T M(q)^-1 p / 2 + V(q) is not separable, so Gauss-Legendre collocation is used.
    constexpr double g = 9.81;
    const OwnedTape h([](TapeBuilder& b) { return double_pendulum_hamiltonian(b, g); });
    const Vec q0 = {2.0, 2.5};
    const Vec p0 = {0.0, 0.0};
    const auto distance = [](const Vec& a, const Vec& b) {
        double s = 0.0;
        for (size_t i = 0; i < a.size(); ++i) s += (a[i] - b[i]) * (a[i] - b[i]);
        return std::sqrt(s);
    };
    for (const int order : {4, 6}) {
        const auto end = [&](uint64_t steps, int ord) {
            Vec q = q0;
            Vec p = p0;
            GaussLegendreIntegrator(h, 2, ord).integrate(q, p, 1.0 / static_cast<double>(steps), steps);
            return Vec{q[0], q[1], p[0], p[1]};
        };
        const Vec ref = end(3200, 6);
        const uint64_t n = (order == 4) ? 200 : 50;
        const std::array<double, 3> err = {distance(end(n, order), ref), distance(end(2 * n, order), ref),
                                           distance(end(4 * n, order), ref)};
        std::cout << "  Gauss-Legendre-" << order << " on the double pendulum: errors " << err[0] << " " << err[1] << " "
                  << err[2] << ", observed orders " << std::log2(err[0] / err[1]) << " " << std::log2(err[1] / err[2]) << "\n";
        CHECK_NEAR(std::log2(err[0] / err[1]), order, 0.15);
        CHECK_NEAR(std::log2(err[1] / err[2]), order, 0.15);
    }
    CHECK(throws<std::invalid_argument>([&] { GaussLegendreIntegrator(h, 2, 5); }));

    // Energy over 2e5 steps. At this dt the order-4 error is truncation (O(dt^4)), the order-6 error rounding.
    for (const auto& [order, bound] : {std::pair{4, 1e-8}, std::pair{6, 1e-10}}) {
        Vec q = q0;
        Vec p = p0;
        const NdofSummary s = GaussLegendreIntegrator(h, 2, order).integrate(q, p, 1e-3, 200'000);
        std::cout << "  Gauss-Legendre-" << order << ", large-amplitude double pendulum, 2e5 steps, dt=1e-3: max |dH/H0| = "
                  << s.max_rel_energy_drift << "\n";
        CHECK(s.max_rel_energy_drift < bound);
    }

    // Small oscillations: normal modes theta2 = -+sqrt(2) theta1 with omega^2 = g (2 +- sqrt(2)).
    const double w = std::sqrt(g * (2.0 - std::numbers::sqrt2));
    const double a = 1e-5;
    Vec qs = {a, std::numbers::sqrt2 * a};
    Vec ps = {0.0, 0.0};
    GaussLegendreIntegrator(h, 2).integrate(qs, ps, 1e-3, 2000);
    CHECK_NEAR(qs[0] / a, std::cos(2.0 * w), 1e-8);
    CHECK_NEAR(qs[1] / a, std::numbers::sqrt2 * std::cos(2.0 * w), 1e-8);

    // On a separable system it agrees with the explicit integrators.
    const OwnedTape kep([](TapeBuilder& b) {
        const Expr t = 0.5 * (sq(b.input(2)) + sq(b.input(3)));
        return t + kepler_potential(b);
    });
    State k = kepler_start(0.3);
    GaussLegendreIntegrator(kep, 2).integrate(k.q, k.p, 1e-3, 3000);
    CHECK_NEAR(k.q[0], kepler_orbit(0.3, 3.0)[0], 1e-10);

    // A hopeless step size is an error, not a silent wrong answer, and leaves the state untouched.
    Vec qb = q0;
    Vec pb = p0;
    CHECK(throws<std::runtime_error>([&] { GaussLegendreIntegrator(h, 2).integrate(qb, pb, 5.0, 10); }));
    CHECK(qb == q0 && pb == p0);
    // The same holds when the failure comes after many good steps: H = p^2/2 - q^4 reaches infinity in finite time.
    const OwnedTape runaway([](TapeBuilder& b) { return 0.5 * sq(b.input(1)) - sq(sq(b.input(0))); });
    Vec qr = {1.0};
    Vec pr = {1.0};
    GaussLegendreIntegrator(runaway, 1).integrate(qr, pr, 0.01, 10);
    CHECK(qr[0] > 1.1);
    const Vec qr0 = qr;
    const Vec pr0 = pr;
    CHECK(throws<std::runtime_error>([&] { GaussLegendreIntegrator(runaway, 1).integrate(qr, pr, 0.01, 1000); }));
    CHECK(qr == qr0 && pr == pr0);
}

void test_c_api() {
    const CartesianTapeView t = kinetic(2);
    const CartesianTapeView v = kepler();
    CartesianNdofSummary out{};
    State a = kepler_start(0.3);
    State b = a;
    CHECK(cartesian_applicate_integrate_separable(&t, &v, 2, 6, a.q.data(), a.p.data(), 0.01, 300, &out) == CARTESIAN_OK);
    integrate_separable(t, v, SymplecticMethod::Yoshida6, b.q, b.p, 0.01, 300);
    CHECK(a.q == b.q && a.p == b.p && out.steps_executed == 300 && out.max_rel_energy_drift < 1e-8);
    CHECK(cartesian_applicate_integrate_separable(&t, &v, 2, 5, a.q.data(), a.p.data(), 0.01, 1, nullptr) ==
          CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_applicate_integrate_separable(&t, &v, 0, 4, a.q.data(), a.p.data(), 0.01, 1, nullptr) ==
          CARTESIAN_INVALID_ARGUMENT);
    // One degree of freedom with a two-variable potential reads past the state.
    CHECK(cartesian_applicate_integrate_separable(&t, &v, 1, 4, a.q.data(), a.p.data(), 0.01, 1, nullptr) ==
          CARTESIAN_TAPE_INPUT_OUT_OF_RANGE);

    Vec q = {0.7, 0.9, 0.0, 0.0};
    Vec p = {0.0, 0.0, 1.3, 1.1};
    Vec drift(2, -1.0);
    CHECK(cartesian_applicate_integrate_ensemble(&t, &v, 2, 2, 4, q.data(), p.data(), 0.001, 100, drift.data()) == CARTESIAN_OK);
    CHECK(drift[0] >= 0.0 && drift[0] < 1e-9 && q[0] != 0.7);

    // A run that overflows is reported by the status as well as by the drift.
    const OwnedTape t1([](TapeBuilder& x) { return half_sum_of_squares(x, 1); });
    const OwnedTape quartic([](TapeBuilder& x) { return sq(sq(x.input(0))); });
    const CartesianTapeView tv = t1;
    const CartesianTapeView qv = quartic;
    double q1 = 10.0;
    double p1 = 0.0;
    CHECK(cartesian_applicate_integrate_separable(&tv, &qv, 1, 4, &q1, &p1, 1.0, 200, &out) == CARTESIAN_NOT_CONVERGED);
    CHECK(!std::isfinite(out.max_energy_drift));
    Vec qs = {10.0, 0.1};
    Vec ps = {0.0, 0.0};
    CHECK(cartesian_applicate_integrate_ensemble(&tv, &qv, 1, 2, 4, qs.data(), ps.data(), 1.0, 200, nullptr) ==
          CARTESIAN_NOT_CONVERGED);
    CHECK(!std::isfinite(qs[0]) && std::isfinite(qs[1]) && std::isfinite(ps[1])); // the bounded one is unaffected

    const OwnedTape h([](TapeBuilder& x) { return double_pendulum_hamiltonian(x, 9.81); });
    const CartesianTapeView hv = h;
    Vec dq = {1.0, 1.0};
    Vec dp = {0.0, 0.0};
    CHECK(cartesian_applicate_integrate_hamiltonian(&hv, 2, 4, dq.data(), dp.data(), 1e-3, 100, &out) == CARTESIAN_OK);
    CHECK(out.max_rel_energy_drift < 1e-12);
    CHECK(cartesian_applicate_integrate_hamiltonian(&hv, 1, 4, dq.data(), dp.data(), 1e-3, 100, &out) ==
          CARTESIAN_TAPE_INPUT_OUT_OF_RANGE);
    CHECK(cartesian_applicate_integrate_hamiltonian(&hv, 2, 4, dq.data(), dp.data(), 50.0, 1, &out) == CARTESIAN_NOT_CONVERGED);

    const CartesianTapeView hh = henon_heiles();
    const State s = henon_heiles_state(0.1, 0.1, 0.0);
    Vec exponents(4);
    CHECK(cartesian_applicate_lyapunov_spectrum(&t, &hh, 2, 4, s.q.data(), s.p.data(), 0.02, 100, 0, exponents.data()) ==
          CARTESIAN_OK);
    CHECK(cartesian_applicate_lyapunov_spectrum(&t, &hh, 2, 4, s.q.data(), s.p.data(), 0.02, 0, 0, exponents.data()) ==
          CARTESIAN_INVALID_ARGUMENT);
}

} // namespace

int main() {
    test_coefficients();
    test_orders();
    test_energy_gate();
    test_two_body();
    test_structure();
    test_blow_up_is_reported();
    test_ensemble();
    test_poincare();
    test_lyapunov();
    test_double_pendulum();
    test_c_api();
    return finish("applicate symplectic");
}
