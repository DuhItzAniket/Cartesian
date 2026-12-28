// Tests of the integrators for systems y' = f(t, y, p) from tapes: linear algebra, orders against exact solutions,
// stiff problems, events, output, continuation of saved states, cancelling, failures and malformed input.

#include "cartesian/ode_system.hpp"
#include "cartesian/simulation.hpp"
#include "cartesian/symplectic.hpp"
#include "cartesian/symplectic_implicit.hpp"
#include "tape_builder.hpp"
#include "test_support.hpp"

#include <algorithm>
#include <cmath>
#include <functional>
#include <iostream>
#include <limits>
#include <memory>
#include <numbers>
#include <random>
#include <vector>

using namespace cartesian::applicate;
using namespace cartesian::applicate::testing;

namespace {

using Tapes = TapeList; // input 0 is t, inputs 1 ... n the unknowns, then the parameters

std::unique_ptr<TapeSystem> system_of(const Tapes& f, std::vector<double> p = {}, const Tapes& events = {},
                                      std::vector<EventRule> rules = {}) {
    return std::make_unique<TapeSystem>(f.views(), p, events.views(), rules);
}

/// y0' = y0 cos t, y1' = -2 t y1^2, with the solution (exp(sin t), 1 / (1 + t^2)).
Tapes smooth_pair() {
    Tapes f;
    f.add([](TapeBuilder& b) { return b.input(1) * cos(b.input(0)); });
    f.add([](TapeBuilder& b) { return -(2.0 * (b.input(0) * sq(b.input(2)))); });
    return f;
}
double smooth_error(double t, std::span<const double> y) {
    return std::max(std::abs(y[0] - std::exp(std::sin(t))), std::abs(y[1] - 1.0 / (1.0 + t * t)));
}

/// Van der Pol in the form eps y1' = (1 - y0^2) y1 - y0.
Tapes van_der_pol(double eps) {
    Tapes f;
    f.add([](TapeBuilder& b) { return b.input(2); });
    f.add([=](TapeBuilder& b) { return (1.0 / eps) * ((b.constant(1.0) - sq(b.input(1))) * b.input(2) - b.input(1)); });
    return f;
}

Tapes lorenz() { // parameters sigma, rho, beta
    Tapes f;
    f.add([](TapeBuilder& b) { return b.input(4) * (b.input(2) - b.input(1)); });
    f.add([](TapeBuilder& b) { return b.input(1) * (b.input(5) - b.input(3)) - b.input(2); });
    f.add([](TapeBuilder& b) { return b.input(1) * b.input(2) - b.input(6) * b.input(3); });
    return f;
}

std::vector<double> all_rows(Simulation& s) {
    std::vector<double> out(s.rows_available() * (s.size() + 1));
    s.read_rows(out);
    return out;
}

/// Run to the end, reading rows whenever the buffer is full.
std::vector<double> finish_and_collect(Simulation& s, uint64_t slice = 0) {
    std::vector<double> out;
    for (;;) {
        const RunState r = s.run(slice);
        const auto rows = all_rows(s);
        out.insert(out.end(), rows.begin(), rows.end());
        if (r == RunState::Finished || is_failure(r)) {
            return out;
        }
    }
}

bool same_bits(std::span<const double> a, std::span<const double> b) {
    return a.size() == b.size() && std::equal(a.begin(), a.end(), b.begin(), [](double x, double y) {
               return std::bit_cast<uint64_t>(x) == std::bit_cast<uint64_t>(y);
           });
}

// ----------------------------------------------------------------------------

void test_linear_algebra() {
    std::mt19937_64 rng(7);
    std::uniform_real_distribution<double> uniform(-1.0, 1.0);
    struct Shape {
        size_t n, lower, upper;
    };
    double worst = 0.0;
    for (const Shape s : {Shape{1, 0, 0}, Shape{5, 1, 1}, Shape{40, 3, 2}, Shape{40, 0, 4}, Shape{40, 5, 0}, Shape{25, 24, 24},
                          Shape{30, 12, 9}, Shape{7, 6, 1}}) {
        for (int repeat = 0; repeat < 20; ++repeat) {
            BandLU<Complex> lu;
            BandLU<double> real;
            lu.resize(s.n, s.lower, s.upper);
            real.resize(s.n, s.lower, s.upper);
            std::vector<std::vector<Complex>> a(s.n, std::vector<Complex>(s.n));
            for (size_t i = 0; i < s.n; ++i) {
                for (size_t j = 0; j < s.n; ++j) {
                    if (j + s.lower >= i && j <= i + s.upper) {
                        // Small diagonal entries force row exchanges.
                        const double scale = (i == j && s.n > 1) ? 0.01 : 1.0;
                        a[i][j] = {scale * uniform(rng), scale * uniform(rng)};
                        lu.at(i, j) = a[i][j];
                        real.at(i, j) = a[i][j].re;
                    }
                }
            }
            std::vector<Complex> x(s.n), b(s.n);
            std::vector<double> xr(s.n), br(s.n, 0.0);
            for (size_t i = 0; i < s.n; ++i) {
                x[i] = {uniform(rng), uniform(rng)};
                xr[i] = x[i].re;
            }
            for (size_t i = 0; i < s.n; ++i) {
                for (size_t j = 0; j < s.n; ++j) {
                    const Complex p = a[i][j] * x[j];
                    b[i] = {b[i].re + p.re, b[i].im + p.im};
                    br[i] += a[i][j].re * xr[j];
                }
            }
            const auto never = [] { return false; };
            if (!lu.factor(never) || !real.factor(never)) {
                continue; // a random matrix of small band can be singular to rounding
            }
            const auto rhs = b;
            const auto rhs_real = br;
            lu.solve(b);
            real.solve(br);
            for (size_t i = 0; i < s.n; ++i) { // residuals, which do not depend on the condition of the matrix
                Complex r = rhs[i];
                double rr = rhs_real[i];
                double size = 1.0;
                for (size_t j = 0; j < s.n; ++j) {
                    r = r - a[i][j] * b[j];
                    rr -= a[i][j].re * br[j];
                    size = std::max({size, magnitude(b[j]), std::abs(br[j])});
                }
                worst = std::max(worst, std::max(magnitude(r), std::abs(rr)) / size);
            }
        }
    }
    std::cout << "band LU, largest relative residual: " << worst << "\n";
    CHECK(worst < 1e-13);

    BandLU<double> singular;
    singular.resize(3, 1, 1);
    singular.at(0, 0) = 1.0;
    singular.at(2, 2) = 1.0;
    CHECK(!singular.factor([] { return false; }));
    singular.clear();
    singular.at(0, 0) = std::numeric_limits<double>::quiet_NaN();
    CHECK(!singular.factor([] { return false; }));
}

SparsePattern pattern_of(size_t n, const std::function<bool(size_t, size_t)>& entry) {
    SparsePattern p;
    p.row_start.push_back(0);
    for (size_t i = 0; i < n; ++i) {
        for (size_t j = 0; j < n; ++j) {
            if (entry(i, j)) {
                p.column.push_back(static_cast<uint32_t>(j));
            }
        }
        p.row_start.push_back(p.column.size());
    }
    return p;
}

void test_ordering() {
    // A chain whose vertices are numbered at random has bandwidth 1 again after reordering.
    constexpr size_t n = 60;
    std::vector<size_t> label(n);
    std::iota(label.begin(), label.end(), size_t{0});
    std::mt19937_64 rng(3);
    std::shuffle(label.begin(), label.end(), rng);
    const auto chain = order_for_small_band(pattern_of(n, [&](size_t i, size_t j) {
        return std::max(label[i], label[j]) - std::min(label[i], label[j]) <= 1;
    }));
    CHECK(chain.lower == 1 && chain.upper == 1);
    std::vector<uint32_t> sorted = chain.order;
    std::sort(sorted.begin(), sorted.end());
    for (size_t i = 0; i < n; ++i) {
        CHECK(sorted[i] == i && chain.order[chain.position[i]] == i);
    }
    // Several components, an empty row, a one-sided structure, and a full matrix.
    const auto parts = order_for_small_band(pattern_of(n, [](size_t i, size_t j) { return i % 7 == j % 7 && i != 0 && i + 7 >= j && j + 7 >= i; }));
    CHECK(parts.lower <= 2 && parts.upper <= 2);
    const auto full = order_for_small_band(pattern_of(9, [](size_t, size_t) { return true; }));
    CHECK(full.lower == 8 && full.upper == 8);
    const auto none = order_for_small_band(pattern_of(5, [](size_t, size_t) { return false; }));
    CHECK(none.lower == 0 && none.upper == 0);
}

struct FixedRun {
    double end = 0.0;
    double inside = 0.0; // largest error of the interpolated rows
};

FixedRun fixed_run(Method method, double h) {
    SimulationOptions o;
    o.method = method;
    o.fixed_step = h;
    o.output = OutputMode::Interval;
    o.output_interval = 0.0371;
    Simulation s(system_of(smooth_pair()), {1.0, 1.0}, 0.0, 2.4, o);
    CHECK(s.run() == RunState::Finished);
    FixedRun r;
    r.end = smooth_error(2.4, s.state());
    const auto rows = all_rows(s);
    CHECK(rows.size() == 3 * 65); // 0, 0.0371, ..., 64 * 0.0371 = 2.3744
    for (size_t i = 0; i < rows.size(); i += 3) {
        r.inside = std::max(r.inside, smooth_error(rows[i], std::span(rows).subspan(i + 1, 2)));
    }
    return r;
}

void test_orders() {
    for (const Method m : {Method::Explicit54, Method::ImplicitRadau5}) {
        const bool implicit = m == Method::ImplicitRadau5;
        const double h = implicit ? 0.2 : 0.1;
        const std::array<FixedRun, 3> r = {fixed_run(m, h), fixed_run(m, h / 2), fixed_run(m, h / 4)};
        for (size_t i = 0; i < 2; ++i) {
            const double end = std::log2(r[i].end / r[i + 1].end);
            const double inside = std::log2(r[i].inside / r[i + 1].inside);
            std::cout << (implicit ? "Radau IIA" : "Dormand-Prince") << ": error at the end " << r[i + 1].end << ", order " << end
                      << "; between the steps " << r[i + 1].inside << ", order " << inside << "\n";
            CHECK(end > 4.7 && end < 5.7); // the explicit method approaches 5 from above here
            CHECK(inside > (implicit ? 3.6 : 4.5) && inside < 5.6);
        }
    }
}

void test_tolerances() {
    for (const Method m : {Method::Explicit54, Method::ImplicitRadau5}) {
        double previous = 1.0;
        for (const double tol : {1e-4, 1e-6, 1e-8, 1e-10}) {
            SimulationOptions o;
            o.method = m;
            o.rel_tol = tol;
            o.abs_tol = tol;
            o.max_step = 10.0; // only the tolerance decides
            Simulation s(system_of(smooth_pair()), {1.0, 1.0}, 0.0, 10.0, o);
            CHECK(s.run() == RunState::Finished);
            CHECK(s.time() == 10.0);
            const double error = smooth_error(10.0, s.state());
            std::cout << "tolerance " << tol << ": error " << error << ", steps " << s.progress().counters.steps << ", rejected "
                      << s.progress().counters.rejected << "\n";
            CHECK(error < 20.0 * tol);
            CHECK(error < previous);
            previous = error;
        }
    }
    // Backwards in time, and one tolerance per component.
    SimulationOptions o;
    o.rel_tol = 1e-10;
    o.abs_tol_each = {1e-11, 1e-12};
    Simulation back(system_of(smooth_pair()), {std::exp(std::sin(2.0)), 0.2}, 2.0, -1.0, o);
    CHECK(back.run() == RunState::Finished);
    CHECK(smooth_error(-1.0, back.state()) < 1e-8);
}

void test_stiff() {
    // y' = -L (y - cos t) - sin t with y = cos t: the solution is smooth, the equation is stiff.
    const auto forced = [](double l) {
        Tapes f;
        f.add([=](TapeBuilder& b) { return -(l * (b.input(1) - cos(b.input(0)))) - sin(b.input(0)); });
        return f;
    };
    SimulationOptions o;
    o.method = Method::ImplicitRadau5;
    o.rel_tol = 1e-8;
    o.abs_tol = 1e-8;
    o.max_step = 10.0; // the default of a thousandth of the run would hide what the method can do
    Simulation s(system_of(forced(1e6)), {1.0}, 0.0, 10.0, o);
    CHECK(s.run() == RunState::Finished);
    std::cout << "stiff linear problem: error " << std::abs(s.state()[0] - std::cos(10.0)) << ", steps "
              << s.progress().counters.steps << "\n";
    CHECK_NEAR(s.state()[0], std::cos(10.0), 1e-8);
    CHECK(s.progress().counters.steps < 200);

    o.max_step = 0.0;

    // The explicit method gives the right answer with many steps and says why.
    SimulationOptions e;
    Simulation x(system_of(forced(2000.0)), {1.0}, 0.0, 5.0, e);
    CHECK(x.run() == RunState::Finished);
    CHECK_NEAR(x.state()[0], std::cos(5.0), 1e-5);
    CHECK(x.progress().warnings == kStiff);
    CHECK(x.progress().counters.steps > 2000);
    Simulation smooth(system_of(smooth_pair()), {1.0, 1.0}, 0.0, 10.0, e);
    smooth.run();
    CHECK(smooth.progress().warnings == 0);

    // Van der Pol with eps = 1e-6. Reference at t = 2 from Hairer and Wanner's collection of test problems.
    const Tapes vdp = van_der_pol(1e-6);
    o.rel_tol = 1e-9;
    o.abs_tol = 1e-9;
    Simulation v(system_of(vdp), {2.0, 0.0}, 0.0, 2.0, o);
    CHECK(v.run() == RunState::Finished);
    std::cout << "van der Pol, eps 1e-6: errors " << std::abs(v.state()[0] - 1.706167732170469) << " and "
              << std::abs(v.state()[1] + 0.8928097010248125) << ", steps " << v.progress().counters.steps << "\n";
    CHECK_NEAR(v.state()[0], 1.706167732170469, 1e-10);
    CHECK_NEAR(v.state()[1], -0.8928097010248125, 1e-10);

    // Robertson's reaction: rate constants from 0.04 to 3e7. The sum of the concentrations is conserved.
    Tapes rob;
    rob.add([](TapeBuilder& b) { return 1e4 * (b.input(2) * b.input(3)) - 0.04 * b.input(1); });
    rob.add([](TapeBuilder& b) { return 0.04 * b.input(1) - 1e4 * (b.input(2) * b.input(3)) - 3e7 * sq(b.input(2)); });
    rob.add([](TapeBuilder& b) { return 3e7 * sq(b.input(2)); });
    o.rel_tol = 1e-8;
    o.abs_tol_each = {1e-10, 1e-14, 1e-10};
    Simulation r(system_of(rob), {1.0, 0.0, 0.0}, 0.0, 0.4, o);
    CHECK(r.run() == RunState::Finished);
    CHECK_NEAR(r.state()[0], 0.98517, 5e-6);
    CHECK_NEAR(r.state()[1], 3.3864e-5, 5e-10);
    CHECK_NEAR(r.state()[2], 0.014794, 5e-7);
    r.set_end(4e6);
    CHECK(r.run() == RunState::Finished);
    CHECK_NEAR(r.state()[0] + r.state()[1] + r.state()[2], 1.0, 1e-10);
    std::cout << "Robertson to t = 4e6: steps " << r.progress().counters.steps << "\n";
}

/// Heat equation on n interior points as a system of ordinary equations. The first mode decays with the
/// eigenvalue of the difference matrix, which is known exactly.
void test_large_band_system() {
    const auto line = [](size_t n) {
        Tapes f;
        for (size_t i = 0; i < n; ++i) {
            f.add([=](TapeBuilder& b) {
                const auto k = static_cast<uint32_t>(i);
                Expr e = -(2.0 * b.input(k + 1));
                if (i > 0) {
                    e = e + b.input(k);
                }
                if (i + 1 < n) {
                    e = e + b.input(k + 2);
                }
                const double h = 1.0 / static_cast<double>(n + 1);
                return (1.0 / (h * h)) * e;
            });
        }
        return f;
    };
    for (const size_t n : {size_t{50}, size_t{20000}}) {
        const Tapes f = line(n);
        std::vector<double> y(n);
        const double h = 1.0 / static_cast<double>(n + 1);
        for (size_t i = 0; i < n; ++i) {
            y[i] = std::sin(std::numbers::pi * h * static_cast<double>(i + 1));
        }
        const auto y0 = y;
        SimulationOptions o;
        o.method = Method::ImplicitRadau5;
        o.output = OutputMode::None;
        Simulation s(system_of(f), y, 0.0, 0.1, o);
        const Estimate e = s.estimate();
        CHECK(e.bandwidth == 3 && e.jacobian_entries == 3 * n - 2);
        CHECK(e.memory_bytes < 2000.0 * static_cast<double>(n));
        CHECK(s.run() == RunState::Finished);
        const double decay = std::exp(-0.1 * std::pow(2.0 / h * std::sin(0.5 * std::numbers::pi * h), 2));
        double worst = 0.0;
        for (size_t i = 0; i < n; ++i) {
            worst = std::max(worst, std::abs(s.state()[i] - decay * y0[i]));
        }
        std::cout << "heat equation as " << n << " equations, implicit: largest error " << worst << ", steps "
                  << s.progress().counters.steps << "\n";
        CHECK(worst < 2e-6);
    }
}

void test_full_jacobian() {
    // Linear system with a full matrix: rotation in 6 dimensions. |y| is conserved by the equation.
    constexpr uint32_t n = 6;
    Tapes f;
    for (uint32_t i = 0; i < n; ++i) {
        f.add([=](TapeBuilder& b) {
            Expr e = 0.0 * b.input(i + 1);
            for (uint32_t j = 0; j < n; ++j) {
                if (j != i) {
                    const double a = 1.0 / (1.0 + i + j) * (j > i ? 1.0 : -1.0);
                    e = e + a * b.input(j + 1);
                }
            }
            return e;
        });
    }
    std::vector<double> implicit_result;
    for (const Method m : {Method::ImplicitRadau5, Method::Explicit54}) {
        SimulationOptions o;
        o.method = m;
        o.rel_tol = o.abs_tol = 1e-11;
        Simulation s(system_of(f), {1.0, 0.0, 0.5, 0.0, -1.0, 0.25}, 0.0, 5.0, o);
        CHECK(s.run() == RunState::Finished);
        double norm = 0.0;
        for (const double v : s.state()) {
            norm += v * v;
        }
        CHECK_NEAR(norm, 2.3125, 1e-9);
        if (m == Method::ImplicitRadau5) {
            implicit_result.assign(s.state().begin(), s.state().end());
        } else {
            for (size_t i = 0; i < n; ++i) {
                CHECK_NEAR(s.state()[i], implicit_result[i], 1e-9);
            }
        }
    }
}

/// The general solver against the special ones of this engine.
void test_against_symplectic() {
    // Kepler ellipse, e = 0.3, against Yoshida-6.
    const OwnedTape kinetic([](TapeBuilder& b) { return half_sum_of_squares(b, 2); });
    const OwnedTape potential([](TapeBuilder& b) { return kepler_potential(b); });
    std::vector<double> q{0.7, 0.0};
    std::vector<double> p{0.0, std::sqrt(1.3 / 0.7)};
    Tapes f;
    f.add([](TapeBuilder& b) { return b.input(3); });
    f.add([](TapeBuilder& b) { return b.input(4); });
    const auto force = [](uint32_t axis) {
        return [axis](TapeBuilder& b) {
            const Expr r2 = sq(b.input(1)) + sq(b.input(2));
            return -(b.input(axis) / (r2 * sqrt(r2)));
        };
    };
    f.add(force(1));
    f.add(force(2));
    SimulationOptions o;
    o.rel_tol = o.abs_tol = 1e-12;
    o.output = OutputMode::None;
    Simulation s(system_of(f), {q[0], q[1], p[0], p[1]}, 0.0, 20.0, o);
    CHECK(s.run() == RunState::Finished);
    (void)integrate_separable(kinetic, potential, SymplecticMethod::Yoshida6, q, p, 0.0005, 40000);
    const double kepler = std::max({std::abs(s.state()[0] - q[0]), std::abs(s.state()[1] - q[1]), std::abs(s.state()[2] - p[0]),
                                    std::abs(s.state()[3] - p[1])});
    std::cout << "Kepler orbit to t = 20, difference to Yoshida-6: " << kepler << "\n";
    CHECK(kepler < 1e-9);

    // Double pendulum: Hamilton's equations written out, against Gauss-Legendre-6 on the Hamiltonian.
    const double g = 1.0;
    const OwnedTape h([=](TapeBuilder& b) { return double_pendulum_hamiltonian(b, g); });
    // f = (dH/dp, -dH/dq) with H = N / D, d = theta1 - theta2, N = p1^2 + 2 p2^2 - 2 p1 p2 cos d, D = 2 (1 + sin^2 d).
    struct Parts {
        Expr c, s, num, den, p1, p2;
    };
    const auto parts = [](TapeBuilder& b) {
        const Expr d = b.input(1) - b.input(2);
        const Expr p1 = b.input(3);
        const Expr p2 = b.input(4);
        const Expr c = cos(d);
        const Expr sn = sin(d);
        return Parts{c, sn, sq(p1) + 2.0 * sq(p2) - 2.0 * (p1 * p2 * c), 2.0 * (sq(sn) + 1.0), p1, p2};
    };
    const auto kinetic_slope = [parts](TapeBuilder& b) { // dT/dd
        const Parts k = parts(b);
        return (2.0 * (k.p1 * k.p2 * k.s)) / k.den - k.num * (4.0 * (k.s * k.c)) / sq(k.den);
    };
    Tapes dp;
    dp.add([=](TapeBuilder& b) { const Parts k = parts(b); return (2.0 * k.p1 - 2.0 * (k.p2 * k.c)) / k.den; });
    dp.add([=](TapeBuilder& b) { const Parts k = parts(b); return (4.0 * k.p2 - 2.0 * (k.p1 * k.c)) / k.den; });
    dp.add([=](TapeBuilder& b) { return -kinetic_slope(b) - (2.0 * g) * sin(b.input(1)); });
    dp.add([=](TapeBuilder& b) { return kinetic_slope(b) - g * sin(b.input(2)); });
    q = {1.0, 0.5};
    p = {0.2, -0.1};
    Simulation d(system_of(dp), {1.0, 0.5, 0.2, -0.1}, 0.0, 10.0, o);
    CHECK(d.run() == RunState::Finished);
    GaussLegendreIntegrator gl(h, 2, 6);
    gl.integrate(q, p, 0.002, 5000);
    const double pendulum = std::max({std::abs(d.state()[0] - q[0]), std::abs(d.state()[1] - q[1]),
                                      std::abs(d.state()[2] - p[0]), std::abs(d.state()[3] - p[1])});
    std::cout << "double pendulum to t = 10, difference to Gauss-Legendre-6: " << pendulum << "\n";
    CHECK(pendulum < 1e-9);
}

void test_events() {
    // Ball dropped from height 1 with g = 2: it reaches the ground at t = 1 with speed 2. Half of the speed is
    // kept, so the flights last 1, 1, 1/2, 1/4 (up and down) and the bounces are at 1, 2, 2.5, 2.75.
    Tapes f;
    f.add([](TapeBuilder& b) { return b.input(2); });
    f.add([](TapeBuilder& b) { return b.constant(-2.0); });
    Tapes g;
    g.add([](TapeBuilder& b) { return b.input(1); }); // ground
    g.add([](TapeBuilder& b) { return b.input(2); }); // highest point
    for (const Method m : {Method::Explicit54, Method::ImplicitRadau5}) {
        SimulationOptions o;
        o.method = m;
        o.output = OutputMode::Interval;
        o.output_interval = 0.25;
        Simulation s(system_of(f, {}, g, {{-1, true}, {-1, false}}), {1.0, 0.0}, 0.0, 2.8, o);
        for (const double expected : {1.0, 2.0, 2.5, 2.75}) {
            CHECK(s.run() == RunState::EventStop);
            CHECK_NEAR(s.time(), expected, 1e-9);
            CHECK(s.state()[0] <= 0.0 && s.state()[0] > -1e-9);
            const std::array<double, 2> bounced = {0.0, -0.5 * s.state()[1]};
            s.set_state(s.time(), bounced);
        }
        CHECK(s.run() == RunState::Finished);
        std::vector<double> e(4 * s.events_available());
        CHECK(s.read_events(e) == 7);
        const std::array<double, 7> times = {1.0, 1.5, 2.0, 2.25, 2.5, 2.625, 2.75};
        for (size_t i = 0; i < 7; ++i) {
            CHECK_NEAR(e[4 * i], times[i], 1e-9);
            CHECK(e[4 * i + 1] == static_cast<double>(i % 2)); // ground, top, ground, ...
        }
        const auto rows = all_rows(s);
        CHECK(rows.size() == 3 * 12); // 0, 0.25, ..., 2.75, also over the changes of the state
        for (size_t i = 0; i < rows.size() / 3; ++i) {
            CHECK(rows[3 * i] == 0.25 * static_cast<double>(i));
        }
        CHECK_NEAR(rows[3 * 6 + 1], 0.25, 1e-9); // top of the second flight
        CHECK(!s.message().size());
    }

    // y = sin t with steps of 2: up to one crossing of sin(5 t) every 0.63, several within a step. Directions.
    Tapes osc;
    osc.add([](TapeBuilder& b) { return cos(b.input(0)); });
    Tapes w;
    for (int k = 0; k < 3; ++k) {
        w.add([](TapeBuilder& b) { return sin(5.0 * b.input(0)); });
    }
    SimulationOptions o;
    o.fixed_step = 2.0;
    o.event_samples = 16;
    Simulation s(system_of(osc, {}, w, {{0, false}, {1, false}, {-1, false}}), {0.0}, 0.1, 6.1, o);
    CHECK(s.run() == RunState::Finished);
    std::vector<double> e(3 * s.events_available());
    s.read_events(e);
    std::array<int, 3> count{};
    double last = 0.0;
    for (size_t i = 0; i < e.size(); i += 3) {
        const double turns = 5.0 * e[i] / std::numbers::pi;
        CHECK_NEAR(turns, std::round(turns), 1e-12);
        CHECK(e[i] >= last);
        last = e[i];
        ++count[static_cast<size_t>(e[i + 1])];
        if (e[i + 1] != 0.0) { // even multiples of pi are upward crossings
            CHECK((static_cast<int>(std::round(turns)) % 2 == 0) == (e[i + 1] == 1.0));
        }
    }
    CHECK(count[0] == 9 && count[1] == 4 && count[2] == 5);

    // An event function that is exactly zero at the start is not a crossing; continuing after a stop does not find
    // the same crossing again.
    Tapes line;
    line.add([](TapeBuilder& b) { return b.constant(1.0); });
    Tapes at;
    at.add([](TapeBuilder& b) { return sin(b.input(1)); });
    Simulation z(system_of(line, {}, at, {{0, true}}), {0.0}, 0.0, 7.0);
    CHECK(z.run() == RunState::EventStop);
    CHECK_NEAR(z.time(), std::numbers::pi, 1e-12);
    CHECK(z.run() == RunState::EventStop);
    CHECK_NEAR(z.time(), 2.0 * std::numbers::pi, 1e-12);
    CHECK(z.run() == RunState::Finished);
    CHECK_NEAR(z.state()[0], 7.0, 1e-12);
}

void test_output_and_slices() {
    for (const Method m : {Method::Explicit54, Method::ImplicitRadau5}) {
        for (const OutputMode mode : {OutputMode::EveryStep, OutputMode::Interval}) {
            SimulationOptions o;
            o.method = m;
            o.output = mode;
            o.output_interval = (mode == OutputMode::Interval) ? 0.01 : 0.0;
            const auto make = [&](uint64_t buffer) {
                SimulationOptions c = o;
                c.buffer_bytes = buffer;
                return std::make_unique<Simulation>(system_of(lorenz(), {10.0, 28.0, 8.0 / 3.0}), std::vector{1.0, 1.0, 1.0}, 0.0,
                                                    5.0, c);
            };
            auto whole = make(uint64_t{1} << 30);
            CHECK(whole->run() == RunState::Finished);
            const auto rows = all_rows(*whole);
            CHECK(mode != OutputMode::Interval || rows.size() == 4 * 501);
            CHECK(rows[rows.size() - 4] == 5.0);
            // The same in slices of one step, and with a buffer of three rows that interrupts within steps.
            auto slices = make(uint64_t{1} << 30);
            CHECK(same_bits(finish_and_collect(*slices, 1), rows));
            auto small = make(3 * 4 * 8);
            CHECK(same_bits(finish_and_collect(*small), rows));
            CHECK(same_bits(small->state(), whole->state()));
            CHECK(small->progress().counters.steps == whole->progress().counters.steps);
        }
    }
}

void test_continuation() {
    Tapes g;
    g.add([](TapeBuilder& b) { return b.input(3) - 27.0; });
    for (const Method m : {Method::Explicit54, Method::ImplicitRadau5}) {
        SimulationOptions o;
        o.method = m;
        o.output = OutputMode::Interval;
        o.output_interval = 0.013;
        o.max_step = 1.0;
        o.buffer_bytes = 5 * 4 * 8;
        const auto make = [&](std::vector<double> y0, double end) {
            return std::make_unique<Simulation>(system_of(lorenz(), {10.0, 28.0, 8.0 / 3.0}, g, {{1, true}}), std::move(y0), 0.0, end,
                                                o);
        };
        const auto drive = [](Simulation& s, size_t calls, std::vector<double>& rows, std::vector<double>& events) {
            for (size_t i = 0; i < calls && s.run_state() != RunState::Finished; ++i) {
                s.run(7);
                const auto r = all_rows(s);
                rows.insert(rows.end(), r.begin(), r.end());
                std::vector<double> e(5 * s.events_available());
                s.read_events(e);
                events.insert(events.end(), e.begin(), e.end());
            }
        };
        std::vector<double> rows, events;
        auto reference = make({1.0, 1.0, 1.0}, 4.0);
        drive(*reference, 100000, rows, events);
        CHECK(reference->run_state() == RunState::Finished);
        CHECK(events.size() > 5);
        // Save after k calls, continue in a new object that was created with other initial values and another end.
        std::array<int, 5> seen{};
        for (size_t k = 0; k < 60; ++k) {
            std::vector<double> r, e;
            auto first = make({1.0, 1.0, 1.0}, 4.0);
            drive(*first, k, r, e);
            if (k > 0) {
                first->run(3); // leave unread rows in the buffer
            }
            ++seen[static_cast<size_t>(first->run_state())];
            const auto bytes = first->save();
            auto second = make({0.0, 0.0, 9.0}, 1.0);
            if (k % 2 == 1) {
                second->run(20); // loading replaces a run that is under way, too
                (void)all_rows(*second);
            }
            second->load(bytes);
            CHECK(second->save() == bytes);
            CHECK(second->run_state() == first->run_state());
            drive(*second, 100000, r, e);
            CHECK(same_bits(r, rows));
            CHECK(same_bits(e, events));
            CHECK(same_bits(second->state(), reference->state()));
            CHECK(second->save() == reference->save());
        }
        CHECK(seen[static_cast<size_t>(RunState::Ready)] > 0);
        CHECK(seen[static_cast<size_t>(RunState::OutputFull)] > 0);

        // Damaged and foreign data are refused and leave the simulation as it was.
        auto s = make({1.0, 1.0, 1.0}, 4.0);
        s->run(5);
        const auto bytes = s->save();
        for (size_t i = 0; i < bytes.size(); ++i) {
            auto bad = bytes;
            bad[i] ^= 0x10;
            CHECK(throws<std::invalid_argument>([&] { s->load(bad); }));
        }
        for (size_t size = 0; size < bytes.size(); ++size) {
            CHECK(throws<std::invalid_argument>([&] { s->load(std::span(bytes).first(size)); }));
        }
        CHECK(s->save() == bytes);
        SimulationOptions other = o;
        other.rel_tol = 1e-7;
        Simulation t(system_of(lorenz(), {10.0, 28.0, 8.0 / 3.0}, g, {{1, true}}), {1.0, 1.0, 1.0}, 0.0, 4.0, other);
        CHECK(throws<std::invalid_argument>([&] { t.load(bytes); }));
        Simulation u(system_of(smooth_pair()), {1.0, 1.0}, 0.0, 4.0, o);
        CHECK(throws<std::invalid_argument>([&] { u.load(bytes); }));

        // Every word replaced and the checksum corrected: the data must not lead out of bounds.
        for (size_t at = 0; at + 16 <= bytes.size(); at += 8) {
            for (const uint64_t value : {uint64_t{0}, uint64_t{1}, ~uint64_t{0}, uint64_t{0x7ff8000000000000}, uint64_t{1} << 61}) {
                auto bad = bytes;
                std::memcpy(bad.data() + at, &value, 8);
                Fnv1a h;
                h.bytes(bad.data(), bad.size() - 8);
                const uint64_t sum = h.value();
                std::memcpy(bad.data() + bad.size() - 8, &sum, 8);
                auto v = make({1.0, 1.0, 1.0}, 4.0);
                try {
                    v->load(bad);
                    v->run(2);
                } catch (const std::invalid_argument&) {
                }
            }
        }
    }
}

/// Calls `cancel` at chosen evaluations, that is, in the middle of a step.
class Interrupting final : public Problem {
public:
    explicit Interrupting(std::unique_ptr<TapeSystem> inner) : inner_(std::move(inner)) {}
    std::function<void()> on_rhs;
    [[nodiscard]] size_t size() const noexcept override { return inner_->size(); }
    void rhs(double t, std::span<const double> y, std::span<double> f) override {
        if (on_rhs) {
            on_rhs();
        }
        inner_->rhs(t, y, f);
    }
    [[nodiscard]] bool depends_on_time() const noexcept override { return inner_->depends_on_time(); }
    [[nodiscard]] const SparsePattern* jacobian_pattern() const noexcept override { return inner_->jacobian_pattern(); }
    void jacobian(double t, std::span<const double> y, std::span<double> v) override { inner_->jacobian(t, y, v); }
    [[nodiscard]] uint64_t fingerprint() const override { return inner_->fingerprint(); }
    [[nodiscard]] double instructions_per_rhs() const noexcept override { return inner_->instructions_per_rhs(); }
    [[nodiscard]] double memory_bytes() const noexcept override { return inner_->memory_bytes(); }

private:
    std::unique_ptr<TapeSystem> inner_;
};

void test_cancel() {
    for (const Method m : {Method::Explicit54, Method::ImplicitRadau5}) {
        SimulationOptions o;
        o.method = m;
        const std::vector<double> p{10.0, 28.0, 8.0 / 3.0};
        Simulation reference(system_of(lorenz(), p), {1.0, 1.0, 1.0}, 0.0, 2.0, o);
        const auto rows = finish_and_collect(reference);

        auto problem = std::make_unique<Interrupting>(system_of(lorenz(), p));
        Interrupting& hook = *problem;
        Simulation s(std::move(problem), {1.0, 1.0, 1.0}, 0.0, 2.0, o);
        uint64_t calls = 0;
        hook.on_rhs = [&] {
            if (++calls % 41 == 0) {
                s.cancel();
            }
        };
        std::vector<double> got;
        int cancelled = 0;
        for (;;) {
            const RunState r = s.run();
            const auto part = all_rows(s);
            got.insert(got.end(), part.begin(), part.end());
            if (r == RunState::Finished) {
                break;
            }
            CHECK(r == RunState::Cancelled);
            ++cancelled;
        }
        CHECK(cancelled > 3);
        CHECK(same_bits(got, rows));
        s.set_end(3.0);
        s.cancel(); // before the run: returns at once
        const double t = s.time();
        CHECK(s.run() == RunState::Cancelled && s.time() == t);
        hook.on_rhs = nullptr;
        CHECK(s.run() == RunState::Finished);
    }
}

void test_failures() {
    // y' = y^2 with y(0) = 1 is 1 / (1 - t).
    Tapes square;
    square.add([](TapeBuilder& b) { return sq(b.input(1)); });
    for (const Method m : {Method::Explicit54, Method::ImplicitRadau5}) {
        SimulationOptions o;
        o.method = m;
        o.rel_tol = 1e-8;
        o.output = OutputMode::None;
        Simulation s(system_of(square), {1.0}, 0.0, 2.0, o);
        CHECK(s.run() == RunState::BlowUp);
        CHECK_NEAR(s.time(), 1.0, 1e-6);
        CHECK(std::isfinite(s.state()[0]) && s.state()[0] > 1e6);
        CHECK(s.message().find("equation 1") != std::string::npos);
        CHECK(s.run() == RunState::BlowUp); // stays failed
        const auto bytes = s.save();
        Simulation again(system_of(square), {1.0}, 0.0, 2.0, o);
        again.load(bytes);
        CHECK(again.run() == RunState::BlowUp);
        const std::array<double, 1> small = {-1.0};
        s.set_state(s.time(), small); // a new state makes it usable again
        CHECK(s.run() == RunState::Finished);
        CHECK_NEAR(s.state()[0], -0.5, 1e-6);

        o.growth_limit = 100.0;
        o.output = OutputMode::EveryStep;
        Simulation limited(system_of(square), {1.0}, 0.0, 2.0, o);
        CHECK(limited.run() == RunState::BlowUp);
        CHECK(limited.state()[0] > 100.0 && limited.state()[0] < 1e4);
        const auto rows = all_rows(limited);
        CHECK(rows[rows.size() - 2] == limited.time());

        // y' = -1 / y with y(0) = 1 is sqrt(1 - 2 t) and ends at t = 1/2.
        Tapes quench;
        quench.add([](TapeBuilder& b) { return -(1.0 / b.input(1)); });
        o.growth_limit = 0.0;
        Simulation q(system_of(quench), {1.0}, 0.0, 1.0, o);
        CHECK(q.run() == RunState::StepTooSmall);
        CHECK_NEAR(q.time(), 0.5, 1e-6);

        // Undefined from the start, and undefined as soon as t = 1.
        Tapes root;
        root.add([](TapeBuilder& b) { return sqrt(b.input(1)); });
        Simulation u(system_of(root), {-1.0}, 0.0, 1.0, o);
        CHECK(u.run() == RunState::Undefined);
        CHECK(u.message().find("equation 1") != std::string::npos);
        Tapes wall;
        wall.add([](TapeBuilder& b) { return sqrt(b.constant(1.0) - b.input(0)); });
        Simulation w(system_of(wall), {0.0}, 0.0, 2.0, o);
        CHECK(is_failure(w.run()));
        CHECK(w.time() > 0.99 && w.time() <= 1.0);
        CHECK_NEAR(w.state()[0], 2.0 / 3.0, 1e-3);
    }
    // sqrt at 0 has an infinite derivative; y = t^2 / 4 is one solution, y = 0 the other.
    Tapes root;
    root.add([](TapeBuilder& b) { return sqrt(b.input(1)); });
    SimulationOptions o;
    o.method = Method::ImplicitRadau5;
    Simulation s(system_of(root), {0.0}, 0.0, 1.0, o);
    CHECK(s.run() == RunState::Finished);
    CHECK(s.state()[0] == 0.0);
    // A matrix that would need far more memory than any machine has.
    // (The estimate is available without allocating it.)
    Tapes wide;
    constexpr uint32_t n = 2000;
    for (uint32_t i = 0; i < n; ++i) {
        wide.add([=](TapeBuilder& b) { return b.input(1) - b.input(i + 1); });
    }
    Simulation arrow(system_of(wide), std::vector<double>(n, 1.0), 0.0, 1.0, o);
    CHECK(arrow.estimate().memory_bytes > 8.0 * n);
}

/// y' = exp(-((t - 50.01) / width)^2) on [0, 100]: nothing announces the impulse.
void test_short_forcing() {
    const auto impulse = [](double width) {
        Tapes f;
        f.add([=](TapeBuilder& b) { return b.op(OP_EXP, -sq((1.0 / width) * (b.input(0) - 50.01))); });
        return f;
    };
    const auto end = [&](Method m, double width, double tol, double max_step) {
        SimulationOptions o;
        o.method = m;
        o.rel_tol = tol;
        o.abs_tol = 1e-3 * tol;
        o.max_step = max_step;
        o.output = OutputMode::None;
        Simulation s(system_of(impulse(width)), {0.0}, 0.0, 100.0, o);
        CHECK(s.run() == RunState::Finished);
        return s.state()[0];
    };
    for (const Method m : {Method::Explicit54, Method::ImplicitRadau5}) {
        const double exact = 0.05 * std::sqrt(std::numbers::pi);
        CHECK(end(m, 0.05, 1e-6, 1e6) == 0.0); // long steps pass over it
        double worst = 0.0;
        for (const double tol : {1e-3, 1e-6, 1e-9}) {
            const double error = std::abs(end(m, 0.05, tol, 0.0) - exact);
            CHECK(error < 0.1 * tol);
            worst = std::max(worst, error);
        }
        std::cout << "impulse of width 0.05 in a run of 100, default options: largest error " << worst << "\n";
        // Shorter still, the default misses it, and a second run finds it only if its steps are limited as well.
        CHECK(end(m, 0.002, 1e-6, 0.0) < 1e-4);
        CHECK(end(m, 0.002, 1e-8, 0.0) < 1e-4);
        CHECK_NEAR(end(m, 0.002, 1e-8, 100.0 / 20000.0), 0.002 * std::sqrt(std::numbers::pi), 1e-8);
    }
    // Without t in the equations and without events there is no such limit.
    Tapes decay;
    decay.add([](TapeBuilder& b) { return -b.input(1); });
    Simulation s(system_of(decay), {1.0}, 0.0, 10.0);
    CHECK(s.run() == RunState::Finished && s.progress().counters.steps < 60);
}

/// The first step must not depend on an end that is moved later.
void test_extended_run() {
    Tapes decay;
    decay.add([](TapeBuilder& b) { return -b.input(1); });
    for (const Method m : {Method::Explicit54, Method::ImplicitRadau5}) {
        SimulationOptions o;
        o.method = m;
        for (const double start : {0.0, 3.0}) {
            for (const double first : {0.0, 1e-300, 1e-15, 1e-9}) {
                Simulation s(system_of(decay), {1.0}, start, start + first, o);
                CHECK(s.run() == RunState::Finished);
                s.set_end(start + 1.0);
                CHECK(s.run() == RunState::Finished);
                CHECK_NEAR(s.state()[0], std::exp(-1.0), 1e-5);
            }
            Simulation s(system_of(decay), {1.0}, start, start + 1.0, o);
            CHECK(s.run() == RunState::Finished);
            const std::array<double, 1> one = {1.0};
            s.set_state(start + 1.0, one);
            CHECK(s.run() == RunState::Finished);
            s.set_end(start + 2.0);
            CHECK(s.run() == RunState::Finished);
            CHECK_NEAR(s.state()[0], std::exp(-1.0), 1e-5);
        }
    }
}

void test_fixed_step() {
    // The implicit method with a fixed step does not depend on the tolerances, nor on the unit of the solution.
    double reference = 0.0;
    for (const double tol : {1e-3, 1e-6, 1e-9, 1e-11, 1e-13}) {
        SimulationOptions o;
        o.method = Method::ImplicitRadau5;
        o.fixed_step = 0.05;
        o.rel_tol = tol;
        o.abs_tol = 0.01 * tol;
        Simulation s(system_of(smooth_pair()), {1.0, 1.0}, 0.0, 3.0, o);
        CHECK(s.run() == RunState::Finished);
        CHECK(smooth_error(3.0, s.state()) < 1e-9);
        CHECK(reference == 0.0 || s.state()[0] == reference);
        reference = s.state()[0];
    }
    for (const double unit : {1e-200, 1e-12, 1.0, 1e200}) {
        Tapes f;
        f.add([](TapeBuilder& b) { return b.input(1) * cos(b.input(0)); });
        f.add([](TapeBuilder& b) { return b.input(1) - 1e5 * b.input(2); }); // stiff, and small beside the first
        SimulationOptions o;
        o.method = Method::ImplicitRadau5;
        o.fixed_step = 0.05;
        Simulation s(system_of(f), {unit, 0.0}, 0.0, 3.0, o);
        CHECK(s.run() == RunState::Finished);
        CHECK_NEAR(s.state()[0] / unit, std::exp(std::sin(3.0)), 1e-9);
        CHECK_NEAR(1e5 * s.state()[1] / s.state()[0], 1.0, 1e-4);
    }

    // The explicit method beyond its stability limit gives a warning, also after a few steps; a good step gives none.
    const auto warnings = [](const Tapes& f, std::vector<double> y, double h, double end) {
        SimulationOptions o;
        o.fixed_step = h;
        Simulation s(system_of(f), std::move(y), 0.0, end, o);
        CHECK(s.run() == RunState::Finished);
        return s.progress().warnings;
    };
    Tapes fast;
    fast.add([](TapeBuilder& b) { return -(50.0 * b.input(1)); });
    CHECK(warnings(fast, {1.0}, 0.1, 10.0) == kFixedStep);
    CHECK(warnings(fast, {1.0}, 0.1, 0.5) == kFixedStep);
    CHECK((warnings(fast, {1.0}, 0.02, 10.0) & kFixedStep) == 0);
    CHECK(warnings(smooth_pair(), {1.0, 1.0}, 0.1, 10.0) == 0);
    Tapes swing; // passes through zero many times
    swing.add([](TapeBuilder& b) { return b.input(2); });
    swing.add([](TapeBuilder& b) { return -b.input(1); });
    CHECK(warnings(swing, {1.0, 0.0}, 0.1, 100.0) == 0);
}

/// Squares of numbers above 1e154 overflow; the solution itself does not.
void test_growth_to_the_largest_numbers() {
    Tapes f;
    f.add([](TapeBuilder& b) { return b.input(1); });
    for (const Method m : {Method::Explicit54, Method::ImplicitRadau5}) {
        SimulationOptions o;
        o.method = m;
        o.output = OutputMode::None;
        Simulation s(system_of(f), {1.0}, 0.0, 700.0, o);
        CHECK(s.run(100000) == RunState::Finished);
        CHECK_NEAR(s.state()[0] / std::exp(700.0), 1.0, 1e-2);
        CHECK(s.progress().counters.rejected < 100);
        s.set_end(1000.0);
        CHECK(s.run(100000) == RunState::BlowUp);
        CHECK(s.time() > 705.0);
        std::cout << "y' = y until the numbers end: " << s.message() << "; steps " << s.progress().counters.steps << "\n";
    }
}

/// The steps and the error of an oscillator are the same whether it is alone or one of many unknowns.
void test_error_in_one_of_many() {
    for (const Method m : {Method::Explicit54, Method::ImplicitRadau5}) {
        std::array<double, 2> alone{};
        for (const size_t n : {size_t{2}, size_t{20000}}) {
            Tapes f;
            f.add([](TapeBuilder& b) { return b.input(2); });
            f.add([](TapeBuilder& b) { return -b.input(1); });
            for (size_t i = 2; i < n; ++i) {
                f.add([](TapeBuilder& b) { return b.constant(0.0); });
            }
            std::vector<double> y(n, 0.0);
            y[0] = 1.0;
            SimulationOptions o;
            o.method = m;
            o.output = OutputMode::None;
            Simulation s(system_of(f), y, 0.0, 20.0, o);
            CHECK(s.run() == RunState::Finished);
            CHECK_NEAR(s.state()[0], std::cos(20.0), 1e-5);
            if (n == 2) {
                alone = {s.state()[0], s.state()[1]};
            } else {
                CHECK(s.state()[0] == alone[0] && s.state()[1] == alone[1]);
            }
        }
    }
}

/// Times counted from a distant origin, such as milliseconds since 1970.
void test_time_origin() {
    Tapes line;
    line.add([](TapeBuilder& b) { return b.constant(1.0); });
    for (const Method m : {Method::Explicit54, Method::ImplicitRadau5}) {
        SimulationOptions o;
        o.method = m;
        for (const double t0 : {1e9, 1e11, 1.7e12, -1.7e12}) {
            Simulation s(system_of(line), {0.0}, t0, t0 + 1000.0, o);
            CHECK(s.run() == RunState::Finished);
            CHECK_NEAR(s.state()[0], 1000.0, 1e-9);
        }
        // Here the steps needed are shorter than the time can express, and the message says so.
        Tapes fast;
        fast.add([](TapeBuilder& b) { return -(1e4 * b.input(1)); });
        o.rel_tol = 1e-10;
        Simulation s(system_of(fast), {1.0}, 1.7e12, 1.7e12 + 1.0, o);
        CHECK(s.run() == RunState::StepTooSmall);
        CHECK(s.message().find("so large") != std::string::npos);
    }
}

void test_poles_and_jumps() {
    Tapes line; // y = t
    line.add([](TapeBuilder& b) { return b.constant(1.0); });
    const auto count = [&](auto g, double from = 0.0, double to = 10.0, int32_t direction = 0) {
        Tapes e;
        e.add(g);
        Simulation s(system_of(line, {}, e, {{direction, false}}), {from}, from, to);
        CHECK(s.run() == RunState::Finished);
        return s.events_available();
    };
    CHECK(count([](TapeBuilder& b) { return b.input(1) - 1.2345; }) == 1);
    CHECK(count([](TapeBuilder& b) { return 1.0 / (b.input(1) - 1.2345); }) == 0);
    CHECK(count([](TapeBuilder& b) { return sin(b.input(1)) / cos(b.input(1)); }) == 3); // zeros of tan, not its poles
    // (y - 5) sqrt((y - 5.2) (y - 4.8)) is undefined between 4.8 and 5.2 and touches zero at both ends.
    CHECK(count([](TapeBuilder& b) {
        const Expr y = b.input(1);
        return (y - 5.0) * (sqrt((y - 5.2) * (y - 4.8)) + 1.0);
    }) == 0);
    // A finite jump is a change of sign: y > 2 written as |y - 2| / (y - 2).
    CHECK(count([](TapeBuilder& b) { return abs(b.input(1) - 2.0) / (b.input(1) - 2.0); }) == 1);
    // Backwards in time the direction is that of the run: y - 1 falls through zero.
    CHECK(count([](TapeBuilder& b) { return b.input(1) - 1.0; }, 2.0, 0.0, -1) == 1);
    CHECK(count([](TapeBuilder& b) { return b.input(1) - 1.0; }, 2.0, 0.0, 1) == 0);
}

/// y' = -y / |y| + 0.5 sin t reaches y = 0 and would have to stay there, which no step of this equation does.
void test_no_progress() {
    Tapes f;
    f.add([](TapeBuilder& b) { return 0.5 * sin(b.input(0)) - b.input(1) / abs(b.input(1)); });
    SimulationOptions o;
    o.output = OutputMode::None;
    Simulation s(system_of(f), {1.0}, 0.0, 5.0, o);
    CHECK(s.run(100) == RunState::Ready && s.progress().warnings == 0);
    CHECK(s.run(20000) == RunState::Ready);
    CHECK(s.progress().warnings == kSlowProgress);
    Simulation loaded(system_of(f), {1.0}, 0.0, 5.0, o);
    loaded.load(s.save());
    CHECK(loaded.progress().warnings == kSlowProgress);
    const std::array<double, 1> away = {10.0}; // far from the jump the warning ends
    s.set_state(s.time(), away);
    s.set_end(s.time() + 9.0);
    CHECK(s.run() == RunState::Finished);
    CHECK(s.progress().warnings == 0);
}

void test_parameters_and_malformed() {
    Tapes decay;
    decay.add([](TapeBuilder& b) { return -(b.input(2) * b.input(1)); });
    SimulationOptions o;
    o.rel_tol = o.abs_tol = 1e-10;
    Simulation s(system_of(decay, {1.0}), {1.0}, 0.0, 1.0, o);
    CHECK(s.run() == RunState::Finished);
    const std::array<double, 1> two = {2.0};
    s.set_parameters(two);
    s.set_end(2.0);
    CHECK(s.run() == RunState::Finished);
    CHECK_NEAR(s.state()[0], std::exp(-3.0), 1e-9);
    // The changed parameter belongs to the saved state.
    Simulation c(system_of(decay, {1.0}), {1.0}, 0.0, 1.0, o);
    c.load(s.save());
    CHECK(c.problem().parameters()[0] == 2.0);

    using Bad = std::invalid_argument;
    const double nan = std::numeric_limits<double>::quiet_NaN();
    CHECK(throws<Bad>([&] { s.set_end(1.0); }));
    CHECK(throws<Bad>([&] { s.set_end(nan); }));
    CHECK(throws<Bad>([&] { s.set_state(0.0, two); }));
    CHECK(throws<Bad>([&] { s.set_state(2.0, std::vector<double>{1.0, 2.0}); }));
    CHECK(throws<Bad>([&] { s.set_state(2.0, std::vector<double>{nan}); }));
    CHECK(throws<Bad>([&] { s.set_parameters({}); }));
    CHECK(throws<Bad>([&] { system_of(Tapes{}); }));
    CHECK(throws<Bad>([&] { system_of(decay, {nan}); }));
    CHECK(throws<Bad>([&] { system_of(decay, {1.0}, decay, {}); }));
    try { // the missing parameter makes input 2 invalid
        Tapes two_equations = smooth_pair();
        two_equations.add([](TapeBuilder& b) { return b.input(9); });
        system_of(two_equations);
        CHECK(false);
    } catch (const DefinitionError& e) {
        CHECK(e.index() == 2 && e.status() == static_cast<int32_t>(TapeStatus::InputOutOfRange));
        CHECK(std::string(e.what()).find("equation 3") != std::string::npos);
    }
    const auto with = [&](auto change, std::vector<double> y0 = {1.0}, double t0 = 0.0, double t1 = 1.0) {
        SimulationOptions b;
        change(b);
        return throws<Bad>([&] { Simulation bad(system_of(decay, {1.0}), y0, t0, t1, b); });
    };
    CHECK(!with([](SimulationOptions&) {}));
    CHECK(with([](SimulationOptions&) {}, {1.0, 2.0}));
    CHECK(with([](SimulationOptions&) {}, {nan}));
    CHECK(with([](SimulationOptions&) {}, {1.0}, nan));
    CHECK(with([](SimulationOptions&) {}, {1.0}, 0.0, std::numeric_limits<double>::infinity()));
    CHECK(with([](SimulationOptions& b) { b.rel_tol = 0.0; }));
    CHECK(with([&](SimulationOptions& b) { b.rel_tol = nan; }));
    CHECK(with([](SimulationOptions& b) { b.abs_tol = 0.0; }));
    CHECK(with([](SimulationOptions& b) { b.abs_tol_each = {1e-6, 1e-6}; }));
    CHECK(with([](SimulationOptions& b) { b.abs_tol_each = {-1.0}; }));
    CHECK(with([](SimulationOptions& b) { b.max_step = -1.0; }));
    CHECK(with([&](SimulationOptions& b) { b.fixed_step = nan; }));
    CHECK(with([](SimulationOptions& b) { b.output = OutputMode::Interval; }));
    CHECK(with([](SimulationOptions& b) { b.output = static_cast<OutputMode>(9); }));
    CHECK(with([](SimulationOptions& b) { b.method = static_cast<Method>(9); }));
    CHECK(with([](SimulationOptions& b) { b.event_samples = 0; }));
    // Start equal to end: finished at once, with one row.
    Simulation empty(system_of(decay, {1.0}), {1.0}, 3.0, 3.0);
    CHECK(empty.run() == RunState::Finished);
    CHECK(empty.rows_available() == 1);
}

} // namespace

int main() {
    test_linear_algebra();
    test_ordering();
    test_orders();
    test_tolerances();
    test_stiff();
    test_large_band_system();
    test_full_jacobian();
    test_against_symplectic();
    test_events();
    test_output_and_slices();
    test_continuation();
    test_cancel();
    test_failures();
    test_short_forcing();
    test_extended_run();
    test_fixed_step();
    test_growth_to_the_largest_numbers();
    test_error_in_one_of_many();
    test_time_origin();
    test_poles_and_jumps();
    test_no_progress();
    test_parameters_and_malformed();
    return finish("applicate_simulation");
}
