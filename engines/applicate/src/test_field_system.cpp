// Tests of the solver for field equations given by tapes: difference quotients, boundaries, step limit, convergence
// against exact solutions, comparison with the special solvers, blow-up, continuation and malformed input.

#include "cartesian/field_system.hpp"
#include "cartesian/pde_burgers2d.hpp"
#include "cartesian/pde_heat3d.hpp"
#include "cartesian/pde_rd2d.hpp"
#include "cartesian/pde_wave2d.hpp"
#include "cartesian/simulation.hpp"
#include "tape_builder.hpp"
#include "test_support.hpp"

#include <algorithm>
#include <array>
#include <bit>
#include <cmath>
#include <complex>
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

constexpr double kPi = std::numbers::pi;
using enum FieldSlot;

Expr field(TapeBuilder& b, FieldSlot s, size_t f = 0) { return b.input(field_input(f, s)); }

FieldBoundary all_sides(Boundary b) { return {{{b, b}, {b, b}, {b, b}}}; }

FieldGrid cube(size_t dimension, size_t nodes, double length) {
    FieldGrid g;
    g.dimension = dimension;
    for (size_t a = 0; a < dimension; ++a) {
        g.nodes[a] = nodes;
        g.length[a] = length;
    }
    return g;
}

using Function = std::function<double(double, double, double)>;

std::vector<double> sampled(const FieldSystem& s, const std::vector<Function>& f) {
    std::vector<double> y(s.size());
    for (size_t m = 0; m < f.size(); ++m) {
        for (size_t k = 0; k < s.grid().nodes[2]; ++k) {
            for (size_t j = 0; j < s.grid().nodes[1]; ++j) {
                for (size_t i = 0; i < s.grid().nodes[0]; ++i) {
                    y[s.index(m, i, j, k)] = f[m](s.coordinate(0, i), s.coordinate(1, j), s.coordinate(2, k));
                }
            }
        }
    }
    return y;
}

double largest_difference(std::span<const double> a, std::span<const double> b) {
    double worst = (a.size() == b.size()) ? 0.0 : std::numeric_limits<double>::quiet_NaN();
    for (size_t i = 0; i < std::min(a.size(), b.size()); ++i) {
        worst = nan_max(worst, std::abs(a[i] - b[i]));
    }
    return worst;
}

SimulationOptions precise(double tol) {
    SimulationOptions o;
    o.rel_tol = tol;
    o.abs_tol = tol;
    o.output = OutputMode::None;
    return o;
}

// ----------------------------------------------------------------------------

std::complex<double> amplification(std::complex<double> z) {
    std::array<std::complex<double>, 7> k;
    std::complex<double> y = 1.0;
    for (size_t s = 0; s < 7; ++s) {
        y = 1.0;
        for (size_t j = 0; j < s; ++j) {
            y += rk54::a[s][j] * k[j];
        }
        k[s] = z * y;
    }
    return y; // the last argument is the new solution
}

/// The region that `FieldSystem::step_limit` relies on: points between -kReal, 0 and the half disc.
void test_stability_region() {
    double worst = 0.0;
    for (int i = 0; i <= 400; ++i) {
        const std::complex<double> disc = rk54::kDisc * std::polar(1.0, kPi * (0.5 + 0.5 * i / 400.0));
        for (int j = 0; j <= 400; ++j) {
            const std::complex<double> edge = disc + (std::complex<double>(-rk54::kReal, 0.0) - disc) * (j / 400.0);
            for (const double shrink : {1.0, 0.75, 0.5, 0.25, 0.05}) {
                worst = std::max(worst, std::abs(amplification(shrink * edge)));
            }
        }
    }
    CHECK(worst <= 1.0 + 1e-14);
    CHECK(std::abs(amplification(-3.32)) > 1.0);
    CHECK(std::abs(amplification({0.0, 1.01})) > 1.0);
}

void test_spectral_radius() {
    CHECK_NEAR(spectral_radius_bound({3.0}, 1), 3.0, 1e-12);
    CHECK_NEAR(spectral_radius_bound({0.0, 1.0, 1e10, 0.0}, 2), 1e5, 1e-6);
    CHECK_NEAR(spectral_radius_bound({1.0, 2.0, 3.0, 4.0}, 2), 0.5 * (5.0 + std::sqrt(33.0)), 1e-11);
    CHECK_NEAR(spectral_radius_bound({0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 8.0, 0.0, 0.0}, 3), 2.0, 1e-11);
    CHECK(spectral_radius_bound({0.0, 0.0, 0.0, 0.0}, 2) == 0.0);
    CHECK(spectral_radius_bound({0.0, 5.0, 0.0, 0.0}, 2) < 1e-6 * 5.0); // nilpotent
}

/// Every slot against the derivative of a smooth periodic function, order 2.
void test_difference_quotients() {
    const auto value = [](double x, double y, double z) { return std::sin(x + 0.3) * std::cos(y - 0.2) * std::sin(z + 0.7); };
    const auto sx = [](double x) { return std::sin(x + 0.3); };
    const auto cx = [](double x) { return std::cos(x + 0.3); };
    const auto cy = [](double y) { return std::cos(y - 0.2); };
    const auto sy = [](double y) { return std::sin(y - 0.2); };
    const auto sz = [](double z) { return std::sin(z + 0.7); };
    const auto cz = [](double z) { return std::cos(z + 0.7); };
    const std::array<Function, kFieldSlots> exact = {
        value,
        [&](double x, double y, double z) { return cx(x) * cy(y) * sz(z); },
        [&](double x, double y, double z) { return -sx(x) * sy(y) * sz(z); },
        [&](double x, double y, double z) { return sx(x) * cy(y) * cz(z); },
        [&](double x, double y, double z) { return -value(x, y, z); },
        [&](double x, double y, double z) { return -value(x, y, z); },
        [&](double x, double y, double z) { return -value(x, y, z); },
        [&](double x, double y, double z) { return -cx(x) * sy(y) * sz(z); },
        [&](double x, double y, double z) { return cx(x) * cy(y) * cz(z); },
        [&](double x, double y, double z) { return -sx(x) * sy(y) * cz(z); }};
    for (size_t slot = 0; slot < kFieldSlots; ++slot) {
        TapeList f;
        f.add([&](TapeBuilder& b) { return field(b, static_cast<FieldSlot>(slot)); });
        std::array<double, 2> error{};
        for (size_t level = 0; level < 2; ++level) {
            const FieldBoundary periodic = all_sides(Boundary::Periodic);
            FieldGrid g = cube(3, size_t{12} << level, 2.0 * kPi);
            g.nodes[1] = size_t{15} << level; // different spacings
            g.nodes[2] = size_t{13} << level;
            FieldSystem s(g, f.views(), {&periodic, 1});
            std::vector<double> out(s.size());
            s.rhs(0.0, sampled(s, {value}), out);
            error[level] = largest_difference(out, sampled(s, {exact[slot]}));
        }
        if (slot == 0) {
            CHECK(error[0] == 0.0 && error[1] == 0.0);
        } else {
            const double order = std::log2(error[0] / error[1]);
            CHECK(error[1] < 0.03);
            CHECK(order > 1.75 && order < 2.25);
        }
    }
}

/// Eigenvectors of the difference operator decay with its eigenvalue, whatever the grid. This tests stencil,
/// boundaries and time integration together, without any error of the space discretization.
void test_discrete_modes() {
    struct Axis {
        Boundary low, high;
        std::function<double(double)> mode; // on [0, 1]
        double wave;                        // wave number
    };
    const std::vector<Axis> axes = {
        {Boundary::Periodic, Boundary::Periodic, [](double x) { return std::sin(2.0 * kPi * x + 0.4); }, 2.0 * kPi},
        {Boundary::Fixed, Boundary::Fixed, [](double x) { return std::sin(kPi * x); }, kPi},
        {Boundary::ZeroFlux, Boundary::ZeroFlux, [](double x) { return std::cos(kPi * x); }, kPi},
        {Boundary::Fixed, Boundary::ZeroFlux, [](double x) { return std::sin(0.5 * kPi * x); }, 0.5 * kPi},
        {Boundary::ZeroFlux, Boundary::Fixed, [](double x) { return std::cos(0.5 * kPi * x); }, 0.5 * kPi}};
    TapeList heat[3];
    for (size_t d = 1; d <= 3; ++d) {
        heat[d - 1].add([=](TapeBuilder& b) {
            Expr e = field(b, XX);
            if (d > 1) e = e + field(b, YY);
            if (d > 2) e = e + field(b, ZZ);
            return b.input(field_parameter(1, 0)) * e;
        });
    }
    double worst = 0.0;
    int cases = 0;
    const std::array<double, 1> diffusivity = {0.05};
    const auto run = [&](std::vector<size_t> kinds) {
        const size_t d = kinds.size();
        FieldGrid g;
        g.dimension = d;
        FieldBoundary boundary = all_sides(Boundary::Periodic);
        double rate = 0.0;
        for (size_t a = 0; a < d; ++a) {
            const Axis& axis = axes[kinds[a]];
            g.nodes[a] = 9 + 2 * a;
            boundary[a] = {axis.low, axis.high};
            const double cells = static_cast<double>(axis.low == Boundary::Periodic ? g.nodes[a] : g.nodes[a] - 1);
            rate += std::pow(2.0 * cells * std::sin(0.5 * axis.wave / cells), 2);
        }
        auto system = std::make_unique<FieldSystem>(g, heat[d - 1].views(), std::span(&boundary, 1), diffusivity);
        const auto y0 = sampled(*system, {[&](double x, double y, double z) {
                                    const std::array<double, 3> at = {x, y, z};
                                    double v = 1.0;
                                    for (size_t a = 0; a < d; ++a) {
                                        v *= axes[kinds[a]].mode(at[a]);
                                    }
                                    return v;
                                }});
        Simulation s(std::move(system), y0, 0.0, 1.0, precise(1e-10));
        CHECK(s.run() == RunState::Finished);
        auto expected = y0;
        for (double& v : expected) {
            v *= std::exp(-diffusivity[0] * rate);
        }
        // sin(pi) is 1.2e-16 and not 0, so nodes at fixed ends do not decay; the difference is of rounding size.
        worst = nan_max(worst, largest_difference(s.state(), expected));
        ++cases;
    };
    for (size_t a = 0; a < axes.size(); ++a) {
        run({a});
        for (size_t b = 0; b < axes.size(); ++b) {
            run({a, b});
            run({a, b, (a + 2 * b) % axes.size()});
        }
    }
    std::cout << cases << " modes of the heat equation in 1D, 2D and 3D with all boundaries, largest error: " << worst << "\n";
    CHECK(worst < 1e-9);
}

/// Second derivatives of a fixed field at a boundary node where another field evolves: exact for cubic polynomials.
void test_one_sided() {
    TapeList f;
    f.add([](TapeBuilder& b) { return 0.0 * field(b, U, 0); });
    f.add([](TapeBuilder& b) { return field(b, XX, 0) + 10.0 * field(b, X, 0); });
    const std::array<FieldBoundary, 2> b = {all_sides(Boundary::Fixed), all_sides(Boundary::ZeroFlux)};
    FieldSystem s(cube(1, 7, 2.0), f.views(), b);
    const auto y = sampled(s, {[](double x, double, double) { return x * x * x - 2.0 * x * x; }, [](double, double, double) { return 0.0; }});
    std::vector<double> out(s.size());
    s.rhs(0.0, y, out);
    const double h = 1.0 / 3.0; // the centred first difference of x^3 is 3 x^2 + h^2
    for (size_t i = 0; i < 7; ++i) {
        const double x = s.coordinate(0, i);
        CHECK(out[i] == 0.0);
        CHECK_NEAR(out[7 + i], 6.0 * x - 4.0 + 10.0 * (3.0 * x * x + h * h - 4.0 * x), 1e-12);
    }
}

double order_of(const char* name, const std::function<double(size_t)>& error, size_t coarse) {
    const std::array<double, 3> e = {error(coarse), error(2 * coarse), error(4 * coarse)};
    const double first = std::log2(e[0] / e[1]);
    const double second = std::log2(e[1] / e[2]);
    std::cout << name << ": errors " << e[0] << ", " << e[1] << ", " << e[2] << "; orders " << first << ", " << second << "\n";
    CHECK(first > 1.8 && first < 2.3);
    CHECK(second > 1.9 && second < 2.1);
    return second;
}

/// Convergence to exact solutions of the differential equations.
void test_convergence() {
    // Burgers' equation in one dimension: u = 1 - tanh((x - t) / (2 nu)) travels with speed 1. Fixed ends.
    const double nu = 0.1;
    TapeList burgers;
    burgers.add([](TapeBuilder& b) { return b.input(field_parameter(1, 0)) * field(b, XX) - field(b, U) * field(b, X); });
    order_of("Burgers front, 1D", [&](size_t n) {
        FieldGrid g = cube(1, n + 1, 8.0);
        g.origin[0] = -4.0;
        const FieldBoundary fixed = all_sides(Boundary::Fixed);
        auto system = std::make_unique<FieldSystem>(g, burgers.views(), std::span(&fixed, 1), std::span(&nu, 1));
        const auto front = [&](double t) { return [=](double x, double, double) { return 1.0 - std::tanh((x - t) / (2.0 * nu)); }; };
        const auto exact = sampled(*system, {front(1.0)});
        const auto y0 = sampled(*system, {front(0.0)});
        Simulation s(std::move(system), y0, 0.0, 1.0, precise(1e-9));
        CHECK(s.run() == RunState::Finished);
        return largest_difference(s.state(), exact);
    }, 80);

    // Manufactured solution u = exp(-t) sin(x + 2 y) in two dimensions with a mixed derivative and a coefficient that
    // depends on x: u_t = (2 + sin x) u_xx + u_xy + u_yy + u_y u + S(t, x, y).
    TapeList mixed;
    mixed.add([](TapeBuilder& b) {
        const Expr x = b.input(1);
        const Expr phase = x + 2.0 * b.input(2);
        const Expr decay = b.op(OP_EXP, -b.input(0));
        const Expr u = decay * sin(phase);
        // For the exact solution: u_xx = -u, u_xy = -2 u, u_yy = -4 u, u_y = 2 exp(-t) cos(phase), u_t = -u.
        const Expr a = sin(x) + 2.0;
        const Expr source = -u + a * u + 6.0 * u - 2.0 * (decay * cos(phase) * u);
        return a * field(b, XX) + field(b, XY) + field(b, YY) + field(b, Y) * field(b, U) + source;
    });
    order_of("variable coefficients and mixed derivative, 2D", [&](size_t n) {
        const FieldBoundary periodic = all_sides(Boundary::Periodic);
        auto system = std::make_unique<FieldSystem>(cube(2, n, 2.0 * kPi), mixed.views(), std::span(&periodic, 1));
        const auto wave = [](double t) { return [=](double x, double y, double) { return std::exp(-t) * std::sin(x + 2.0 * y); }; };
        const auto exact = sampled(*system, {wave(0.3)});
        const auto y0 = sampled(*system, {wave(0.0)});
        Simulation s(std::move(system), y0, 0.0, 0.3, precise(1e-8));
        CHECK(s.run() == RunState::Finished);
        return largest_difference(s.state(), exact);
    }, 12);

    // Second order in time: a wave in three dimensions, u = sin(x + y + z - sqrt(3) t).
    TapeList wave;
    wave.add([](TapeBuilder& b) { return field(b, U, 1); });
    wave.add([](TapeBuilder& b) { return field(b, XX) + field(b, YY) + field(b, ZZ); });
    order_of("travelling wave, 3D", [&](size_t n) {
        const std::array<FieldBoundary, 2> periodic = {all_sides(Boundary::Periodic), all_sides(Boundary::Periodic)};
        auto system = std::make_unique<FieldSystem>(cube(3, n, 2.0 * kPi), wave.views(), periodic);
        const double w = std::sqrt(3.0);
        const auto at = [w](double t) {
            return std::vector<Function>{[=](double x, double y, double z) { return std::sin(x + y + z - w * t); },
                                         [=](double x, double y, double z) { return -w * std::cos(x + y + z - w * t); }};
        };
        const auto exact = sampled(*system, at(1.0));
        const auto y0 = sampled(*system, at(0.0));
        Simulation s(std::move(system), y0, 0.0, 1.0, precise(1e-8));
        CHECK(s.run() == RunState::Finished);
        return largest_difference(s.state(), exact);
    }, 8);
}

/// The special solvers discretize space in the same way but use other methods in time. Their difference to the
/// general solver must therefore vanish with their step, with their order in time.
void test_against_special_solvers() {
    const auto report = [](const char* name, double coarse, double fine, double order) {
        const double seen = std::log2(coarse / fine);
        std::cout << name << ": differences " << coarse << ", " << fine << ", order in the step " << seen << "\n";
        CHECK_NEAR(seen, order, 0.1);
    };
    const FieldBoundary fixed = all_sides(Boundary::Fixed);
    const std::array<FieldBoundary, 2> periodic = {all_sides(Boundary::Periodic), all_sides(Boundary::Periodic)};
    {
        TapeList f;
        f.add([](TapeBuilder& b) { return 0.05 * (field(b, XX) + field(b, YY) + field(b, ZZ)); });
        FieldGrid g = cube(3, 13, 1.0);
        auto system = std::make_unique<FieldSystem>(g, f.views(), std::span(&fixed, 1));
        const Function bump = [](double x, double y, double z) {
            return 16.0 * x * (1.0 - x) * y * (1.0 - y) * std::sin(kPi * z) * (1.0 + x);
        };
        auto y0 = sampled(*system, {bump});
        std::array<double, 2> d{};
        Heat3DConfig c;
        c.nx = c.ny = c.nz = 12;
        for (size_t level = 0; level < 2; ++level) {
            Heat3DSolver special(c);
            special.set_initial(bump);
            special.evolve(0.01 / static_cast<double>(1 + level), 50 * (1 + level));
            for (size_t i = 0; i < y0.size(); ++i) { // boundary values: exactly 0 in the special solver
                y0[i] = (std::abs(y0[i]) < 1e-14) ? 0.0 : y0[i];
            }
            auto copy = std::make_unique<FieldSystem>(g, f.views(), std::span(&fixed, 1));
            Simulation s(std::move(copy), y0, 0.0, 0.5, precise(1e-10));
            CHECK(s.run() == RunState::Finished);
            d[level] = largest_difference(s.state(), special.field());
        }
        report("heat equation 3D against Heat3DSolver", d[0], d[1], 1.0);
    }
    {
        TapeList f;
        const double feed = 0.035;
        const double kill = 0.06;
        f.add([=](TapeBuilder& b) {
            const Expr u = field(b, U, 0);
            return 0.16 * (field(b, XX, 0) + field(b, YY, 0)) - u * sq(field(b, U, 1)) + feed * (b.constant(1.0) - u);
        });
        f.add([=](TapeBuilder& b) {
            const Expr v = field(b, U, 1);
            return 0.08 * (field(b, XX, 1) + field(b, YY, 1)) + field(b, U, 0) * sq(v) - (feed + kill) * v;
        });
        GrayScott2DConfig c;
        c.nx = c.ny = 24;
        std::array<double, 2> d{};
        for (size_t level = 0; level < 2; ++level) {
            GrayScott2DSolver special(c);
            special.seed_central_square();
            std::vector<double> y0(special.u_field().begin(), special.u_field().end());
            y0.insert(y0.end(), special.v_field().begin(), special.v_field().end());
            special.evolve(0.1 / static_cast<double>(1 + level), 500 * (1 + level));
            std::vector<double> end(special.u_field().begin(), special.u_field().end());
            end.insert(end.end(), special.v_field().begin(), special.v_field().end());
            Simulation s(std::make_unique<FieldSystem>(cube(2, 24, 24.0), f.views(), periodic), y0, 0.0, 50.0, precise(1e-9));
            CHECK(s.run() == RunState::Finished);
            d[level] = largest_difference(s.state(), end);
        }
        report("Gray-Scott against GrayScott2DSolver", d[0], d[1], 1.0);
    }
    {
        TapeList f;
        for (size_t m = 0; m < 2; ++m) {
            f.add([=](TapeBuilder& b) {
                return 0.05 * (field(b, XX, m) + field(b, YY, m)) - field(b, U, 0) * field(b, X, m) - field(b, U, 1) * field(b, Y, m);
            });
        }
        Burgers2DConfig c;
        c.nx = 24;
        c.ny = 24;
        std::array<double, 2> d{};
        for (size_t level = 0; level < 2; ++level) {
            Burgers2DSolver special(c);
            special.set_initial([](double x, double y) { return std::sin(x) * std::cos(y); },
                                [](double x, double y) { return -std::cos(x) * std::sin(y) + 0.2; });
            std::vector<double> y0(special.u_field().begin(), special.u_field().end());
            y0.insert(y0.end(), special.v_field().begin(), special.v_field().end());
            special.evolve_rk4(0.05 / static_cast<double>(1 + level), 20 * (1 + level));
            std::vector<double> end(special.u_field().begin(), special.u_field().end());
            end.insert(end.end(), special.v_field().begin(), special.v_field().end());
            Simulation s(std::make_unique<FieldSystem>(cube(2, 24, 2.0 * kPi), f.views(), periodic), y0, 0.0, 1.0, precise(1e-12));
            CHECK(s.run() == RunState::Finished);
            d[level] = largest_difference(s.state(), end);
        }
        report("Burgers equation 2D against Burgers2DSolver", d[0], d[1], 4.0);
    }
    {
        TapeList f; // Klein-Gordon equation with a cubic term, fixed boundary
        f.add([](TapeBuilder& b) { return field(b, U, 1); });
        f.add([](TapeBuilder& b) {
            const Expr u = field(b, U);
            return field(b, XX) + field(b, YY) - u - 2.0 * (sq(u) * u);
        });
        const std::array<FieldBoundary, 2> walls = {fixed, fixed};
        Wave2DConfig c;
        c.nx = c.ny = 21;
        c.mass = 1.0;
        c.nonlinearity = 2.0;
        c.bc = BoundaryCondition2D::Dirichlet;
        std::array<double, 2> d{};
        for (size_t level = 0; level < 2; ++level) {
            Wave2DSolver special(c);
            special.set_initial_state([](double x, double y) { return std::sin(kPi * x) * std::sin(2.0 * kPi * y); },
                                      [](double x, double y) { return x * (1.0 - x) * y * (1.0 - y); });
            std::vector<double> y0(special.u_field().begin(), special.u_field().end());
            y0.insert(y0.end(), special.v_field().begin(), special.v_field().end());
            for (size_t n = 0; n < 100 * (1 + level); ++n) {
                special.step(0.01 / static_cast<double>(1 + level));
            }
            Simulation s(std::make_unique<FieldSystem>(cube(2, 21, 1.0), f.views(), walls), y0, 0.0, 1.0, precise(1e-10));
            CHECK(s.run() == RunState::Finished);
            d[level] = largest_difference(s.state().first(21 * 21), special.u_field());
        }
        report("Klein-Gordon equation 2D against Wave2DSolver", d[0], d[1], 2.0);
    }
}

void test_step_limit() {
    const FieldBoundary one = all_sides(Boundary::Periodic);
    const std::array<FieldBoundary, 2> two = {one, one};
    const FieldGrid g = cube(2, 20, 2.0); // spacing 0.1
    TapeList heat;
    heat.add([](TapeBuilder& b) { return 0.5 * (field(b, XX) + field(b, YY)) + sin(kPi * b.input(1)); });
    FieldSystem h(g, heat.views(), {&one, 1});
    const std::vector<double> zero(h.size(), 0.0);
    CHECK_NEAR(h.step_limit(0.0, zero), 0.9 * 3.3 / (0.5 * 800.0), 1e-12);
    TapeList advection;
    advection.add([](TapeBuilder& b) { return -(3.0 * field(b, X)) - field(b, Y); });
    FieldSystem a(g, advection.views(), {&one, 1});
    CHECK_NEAR(a.step_limit(0.0, zero), 0.9 * 0.95 / 40.0, 1e-12);
    TapeList wave;
    wave.add([](TapeBuilder& b) { return field(b, U, 1); });
    wave.add([](TapeBuilder& b) { return 4.0 * (field(b, XX) + field(b, YY)); });
    FieldSystem w(g, wave.views(), two);
    const std::vector<double> zeros(w.size(), 0.0);
    CHECK_NEAR(w.step_limit(0.0, zeros), 0.9 * 0.95 / std::sqrt(3200.0), 1e-9);

    // A larger fixed step is refused; at the limit, noise does not grow.
    std::mt19937_64 rng(5);
    std::uniform_real_distribution<double> uniform(-1.0, 1.0);
    for (const auto* f : {&heat, &advection, &wave}) {
        const size_t m = f->views().size();
        const std::span<const FieldBoundary> sides(two.data(), m);
        auto system = std::make_unique<FieldSystem>(g, f->views(), sides);
        std::vector<double> y(system->size());
        for (size_t i = 0; i < y.size(); ++i) {
            y[i] = (i < 400) ? uniform(rng) : 0.0;
        }
        const double limit = system->step_limit(0.0, y);
        SimulationOptions o;
        o.output = OutputMode::None;
        o.fixed_step = limit;
        Simulation s(std::move(system), y, 0.0, 3000.0 * limit, o);
        CHECK(s.run() == RunState::Finished);
        CHECK(max_abs(s.state().first(400)) < 3.0);
        o.fixed_step = 1.01 * limit;
        Simulation refused(std::make_unique<FieldSystem>(g, f->views(), sides), y, 0.0, 1.0, o);
        CHECK(refused.run() == RunState::UnstableStep);
        CHECK(refused.progress().counters.steps == 0);
    }

    // Random linear systems of two fields with constant coefficients: for all waves, h times each eigenvalue of the
    // scheme has |R| <= 1, unless the wave grows in the exact solution of the semi-discrete system as well.
    constexpr std::array<FieldSlot, 6> slots = {U, X, Y, XX, YY, XY};
    int damped = 0;
    for (int trial = 0; trial < 300; ++trial) {
        std::array<std::array<std::array<double, 6>, 2>, 2> c{}; // [row][column][slot]
        TapeList f;
        for (size_t row = 0; row < 2; ++row) {
            for (size_t column = 0; column < 2; ++column) {
                for (size_t s = 0; s < 6; ++s) {
                    const bool diffusion = row == column && (slots[s] == XX || slots[s] == YY);
                    c[row][column][s] = (trial % 3 == 0 && s >= 3 && !diffusion) ? 0.0
                                        : diffusion                              ? std::abs(uniform(rng))
                                                                                 : uniform(rng) * (s >= 3 ? 0.5 : 1.0);
                }
            }
            f.add([&, row](TapeBuilder& b) {
                Expr e = b.constant(0.0);
                for (size_t column = 0; column < 2; ++column) {
                    for (size_t s = 0; s < 6; ++s) {
                        e = e + c[row][column][s] * field(b, slots[s], column);
                    }
                }
                return e;
            });
        }
        FieldGrid r = cube(2, 10, 1.0);
        r.nodes[1] = 14;
        FieldSystem s(r, f.views(), two);
        const std::vector<double> y(s.size(), 0.0);
        const double step = s.step_limit(0.0, y);
        const double hx = s.spacing(0);
        const double hy = s.spacing(1);
        for (size_t p = 0; p < 10; ++p) {
            for (size_t q = 0; q < 14; ++q) {
                const double x = 2.0 * kPi * static_cast<double>(p) / 10.0;
                const double z = 2.0 * kPi * static_cast<double>(q) / 14.0;
                const std::array<std::complex<double>, 6> symbol = {
                    1.0, std::complex<double>(0.0, std::sin(x) / hx), std::complex<double>(0.0, std::sin(z) / hy),
                    (2.0 * std::cos(x) - 2.0) / (hx * hx), (2.0 * std::cos(z) - 2.0) / (hy * hy), -std::sin(x) * std::sin(z) / (hx * hy)};
                std::array<std::array<std::complex<double>, 2>, 2> m{};
                for (size_t row = 0; row < 2; ++row) {
                    for (size_t column = 0; column < 2; ++column) {
                        for (size_t k = 0; k < 6; ++k) {
                            m[row][column] += c[row][column][k] * symbol[k];
                        }
                    }
                }
                const auto half = 0.5 * (m[0][0] + m[1][1]);
                const auto root = std::sqrt(0.25 * (m[0][0] - m[1][1]) * (m[0][0] - m[1][1]) + m[0][1] * m[1][0]);
                for (const auto lambda : {half + root, half - root}) {
                    if (lambda.real() <= 0.0) {
                        CHECK(std::abs(amplification(step * lambda)) <= 1.0 + 1e-12);
                        ++damped;
                    }
                }
            }
        }
    }
    CHECK(damped > 50000);

    // Coefficients that change with time are evaluated anew: the same limit as with constant ones where they agree.
    TapeList same;
    same.add([](TapeBuilder& b) { return 0.5 * (field(b, XX) + field(b, YY)) + sin(kPi * b.input(1)) + 0.0 * b.input(0); });
    FieldSystem changed(g, same.views(), {&one, 1});
    CHECK(changed.step_limit(0.0, zero) == h.step_limit(0.0, zero));
    TapeList growing;
    growing.add([](TapeBuilder& b) { return (b.input(0) + 1.0) * field(b, XX) + sq(field(b, U)); });
    FieldSystem t(g, growing.views(), {&one, 1});
    CHECK_NEAR(t.step_limit(1.0, zero), 0.9 * 3.3 / 800.0, 1e-12);
    CHECK_NEAR(t.step_limit(3.0, std::vector<double>(400, -7.0)), 0.9 * 3.3 / 1614.0, 1e-12);

}

struct Outcome {
    RunState state = RunState::Ready;
    uint32_t warnings = 0;
    std::vector<double> y;
};

/// A run in one dimension with `n` nodes on [origin, origin + length].
Outcome run_line(const TapeList& f, size_t n, double origin, double length, const std::vector<FieldBoundary>& b,
                 const std::vector<Function>& start, double t0, double t1, double tol = 1e-6, const TapeList& fluxes = {},
                 uint64_t steps = 0) {
    FieldGrid g = cube(1, n, length);
    g.origin[0] = origin;
    auto system = std::make_unique<FieldSystem>(g, f.views(), b, std::span<const double>{}, fluxes.views());
    const auto y0 = sampled(*system, start);
    Simulation s(std::move(system), y0, t0, t1, precise(tol));
    Outcome out;
    out.state = s.run(steps);
    out.warnings = s.progress().warnings;
    out.y.assign(s.state().begin(), s.state().end());
    return out;
}

FieldBoundary ends(Boundary low, Boundary high) { return {{{low, high}, {low, high}, {low, high}}}; }

void test_growth_rate() {
    CHECK(growth_rate({0.0, 0.0, 0.0, 0.0}, 2) == 0.0);
    CHECK_NEAR(growth_rate({-3.0}, 1), -3.0, 1e-13);
    CHECK_NEAR(growth_rate({0.0, 5.0, -5.0, 0.0}, 2), 0.0, 1e-11);
    CHECK_NEAR(growth_rate({0.0, 1e6, 1.0, 0.0}, 2), 1e3, 1e-4);
    CHECK_NEAR(growth_rate({-1.0, 100.0, 0.0, -2.0}, 2), -1.0, 1e-8);
    // Upper triangle with the eigenvalues -1, 0.5 and 0.25 (4 x 4: one pair 0.25 +- 2i).
    CHECK_NEAR(growth_rate({-1.0, 3.0, 1.0, 2.0, 0.0, 0.5, 4.0, 1.0, 0.0, 0.0, 0.25, 2.0, 0.0, 0.0, -2.0, 0.25}, 4), 0.5, 1e-9);
}

/// Equations whose shortest waves grow fastest are recognized, their well-posed relatives are not.
void test_ill_posed() {
    const auto look = [](size_t dimension, const TapeList& f, double value = 0.0, double direction = 1.0, double stretch = 1.0) {
        const std::vector<FieldBoundary> b(f.views().size(), all_sides(Boundary::Periodic));
        FieldGrid g = cube(dimension, 12, 2.0);
        g.length[dimension - 1] *= stretch;
        FieldSystem s(g, f.views(), b);
        const std::vector<double> y(s.size(), value);
        uint32_t limit = 0;
        (void)s.step_limit(0.0, y, direction, limit);
        const uint32_t closer = s.examine(0.0, y, direction);
        CHECK(((limit | closer) & ~uint32_t{kIllPosed}) == 0);
        return (limit | closer) != 0;
    };
    const auto one = [](auto f) {
        TapeList t;
        t.add(f);
        return t;
    };
    const auto two = [](auto f, auto g) {
        TapeList t;
        t.add(f).add(g);
        return t;
    };
    const TapeList heat = one([](TapeBuilder& b) { return field(b, XX) + 30.0 * field(b, U); });
    CHECK(!look(1, heat) && look(1, heat, 0.0, -1.0)); // backwards in time
    CHECK(look(1, one([](TapeBuilder& b) { return -field(b, XX) - 1e4 * field(b, U); })));
    const TapeList sign = one([](TapeBuilder& b) { return (field(b, U) - 0.5) * field(b, XX); });
    CHECK(look(1, sign, 0.0) && !look(1, sign, 1.0));
    CHECK(!look(3, one([](TapeBuilder& b) { return field(b, XX) + field(b, YY) + field(b, ZZ) + field(b, X); })));
    // The mixed derivative outweighs the others along one diagonal.
    for (const double stretch : {1.0, 3.0}) {
        CHECK(look(2, one([](TapeBuilder& b) { return field(b, XX) + field(b, YY) + 2.5 * field(b, XY); }), 0.0, 1.0, stretch));
        CHECK(!look(2, one([](TapeBuilder& b) { return field(b, XX) + field(b, YY) + 1.9 * field(b, XY); }), 0.0, 1.0, stretch));
    }
    // Two fields: wave equation with either sign, both directions of time; sine-Gordon; Schroedinger; damping.
    const auto velocity = [](TapeBuilder& b) { return field(b, U, 1); };
    const TapeList wave = two(velocity, [](TapeBuilder& b) { return field(b, XX); });
    CHECK(!look(1, wave) && !look(1, wave, 0.0, -1.0));
    const TapeList elliptic = two(velocity, [](TapeBuilder& b) { return -field(b, XX); });
    CHECK(look(1, elliptic) && look(1, elliptic, 0.0, -1.0));
    CHECK(!look(2, two(velocity, [](TapeBuilder& b) { return field(b, XX) + field(b, YY) + sin(field(b, U)) - field(b, U, 1); })));
    CHECK(!look(1, two([](TapeBuilder& b) { return -field(b, XX, 1); }, [](TapeBuilder& b) { return field(b, XX, 0); })));
    CHECK(!look(1, two([](TapeBuilder& b) { return -field(b, X, 1); }, [](TapeBuilder& b) { return -field(b, X, 0); })));
    CHECK(look(1, two([](TapeBuilder& b) { return -field(b, X, 1); }, [](TapeBuilder& b) { return field(b, X, 0); })));
    // Reaction and diffusion with a band of growing waves of finite length (Turing) are well-posed.
    CHECK(!look(1, two([](TapeBuilder& b) { return 0.01 * field(b, XX, 0) + 2.0 * field(b, U, 0) - 3.0 * field(b, U, 1); },
                       [](TapeBuilder& b) { return field(b, XX, 1) + 3.0 * field(b, U, 0) - 4.0 * field(b, U, 1); })));

    // In a run: the elliptic equation ends far from any solution, with the warning.
    const Outcome o = run_line(elliptic, 64, 0.0, 1.0, {all_sides(Boundary::Periodic), all_sides(Boundary::Periodic)},
                               {[](double x, double, double) { return std::sin(2.0 * kPi * x); }, [](double, double, double) { return 0.0; }},
                               0.0, 0.2);
    CHECK(o.warnings == kIllPosed);
}

void test_outflow() {
    // u_t = -u_x: a pulse leaves through the right end. Afterwards the exact solution is about 0.
    TapeList advection;
    advection.add([](TapeBuilder& b) { return -field(b, X); });
    const auto pulse = [](double at) {
        return [at](double x, double, double) { return std::exp(-std::pow((x - at) / 0.08, 2)); };
    };
    const auto leave = [&](size_t n, Boundary right, double t) {
        return run_line(advection, n, 0.0, 1.0, {ends(Boundary::Fixed, right)}, {pulse(0.5)}, 0.0, t, 1e-9);
    };
    for (const Boundary wrong : {Boundary::ZeroFlux, Boundary::Fixed}) {
        const Outcome bad = leave(201, wrong, 1.5); // reflected, and not hidden any more
        CHECK(max_abs(bad.y) > 0.5 && bad.warnings == kBoundary);
    }
    std::array<double, 3> rest{};
    std::array<double, 3> half{};
    for (size_t level = 0; level < 3; ++level) {
        const size_t n = (size_t{100} << level) + 1;
        const Outcome gone = leave(n, Boundary::Outflow, 1.5);
        CHECK(gone.state == RunState::Finished && gone.warnings == 0);
        rest[level] = max_abs(gone.y);
        const Outcome passing = leave(n, Boundary::Outflow, 0.5); // the middle of the pulse is at the end
        for (size_t i = 0; i < n; ++i) {
            const double x = static_cast<double>(i) / static_cast<double>(n - 1);
            half[level] = std::max(half[level], std::abs(passing.y[i] - pulse(1.0)(x, 0, 0)));
        }
        CHECK(level > 0 || max_abs(leave(n, Boundary::Outflow, 60.0).y) < 1e-6); // no slow growth
    }
    std::cout << "pulse through an outflow end: rest " << rest[0] << ", " << rest[1] << ", " << rest[2] << "; while leaving, errors "
              << half[0] << ", " << half[1] << ", " << half[2] << ", order " << std::log2(half[1] / half[2]) << "\n";
    CHECK(rest[0] < 0.02 && rest[2] < 0.15 * rest[0]);
    CHECK(std::log2(half[1] / half[2]) > 1.8);

    // The same to the left, backwards in time, and with diffusion; and transport in the wrong direction.
    TapeList left;
    left.add([](TapeBuilder& b) { return field(b, X); });
    const Outcome mirrored = run_line(left, 201, 0.0, 1.0, {ends(Boundary::Outflow, Boundary::Fixed)}, {pulse(0.5)}, 0.0, 1.5);
    CHECK(max_abs(mirrored.y) < 0.02 && mirrored.warnings == 0);
    const Outcome back = run_line(left, 201, 0.0, 1.0, {ends(Boundary::Fixed, Boundary::Outflow)}, {pulse(0.5)}, 1.5, 0.0);
    CHECK(max_abs(back.y) < 0.02 && back.warnings == 0);
    TapeList both;
    both.add([](TapeBuilder& b) { return 1e-3 * field(b, XX) - field(b, X); });
    for (const Boundary right : {Boundary::Outflow, Boundary::ZeroFlux}) {
        const Outcome d = run_line(both, 201, 0.0, 1.0, {ends(Boundary::Fixed, right)}, {pulse(0.5)}, 0.0, 1.5);
        CHECK(max_abs(d.y) < 0.02 && d.warnings == 0);
    }
    CHECK(run_line(left, 101, 0.0, 1.0, {ends(Boundary::Fixed, Boundary::Outflow)}, {pulse(0.5)}, 0.0, 0.1).warnings == kBoundary);
    // Sound: one of the two waves enters through an end where both fields are open. With one of them fixed, none does.
    TapeList sound;
    sound.add([](TapeBuilder& b) { return -field(b, X, 1); });
    sound.add([](TapeBuilder& b) { return -field(b, X, 0); });
    const std::vector<Function> hit = {pulse(0.5), [](double, double, double) { return 0.0; }};
    CHECK(run_line(sound, 101, 0.0, 1.0, {all_sides(Boundary::Outflow), all_sides(Boundary::Outflow)}, hit, 0.0, 0.1).warnings ==
          kBoundary);
    const Outcome open = run_line(sound, 101, 0.0, 1.0, {all_sides(Boundary::Fixed), all_sides(Boundary::Outflow)}, hit, 0.0, 50.0);
    CHECK(open.warnings == 0 && max_abs(open.y) < 1.5);
}

/// u_t = (u^4)_xx spreads into empty space with a sharp front (Barenblatt). Its solution with exponent 4:
double barenblatt(double x, double t) {
    const double a = 1.0 / 5.0;
    const double v = 1.0 - a * 3.0 / 8.0 * x * x * std::pow(t, -2.0 * a);
    return (v > 0.0) ? std::pow(t, -a) * std::cbrt(v) : 0.0;
}

void test_flux_form() {
    TapeList none;
    none.add([](TapeBuilder& b) { return b.constant(0.0); });
    TapeList porous;
    porous.add([](TapeBuilder& b) { return 4.0 * (sq(field(b, U)) * field(b, U) * field(b, X)); });
    TapeList expanded;
    expanded.add([](TapeBuilder& b) {
        return 4.0 * (sq(field(b, U)) * field(b, U) * field(b, XX)) + 12.0 * (sq(field(b, U)) * sq(field(b, X)));
    });
    const auto start = [](double x, double, double) { return barenblatt(x, 1.0); };
    std::array<double, 2> errors{};
    for (size_t level = 0; level < 2; ++level) {
        const size_t n = (size_t{100} << level) + 1;
        const Outcome o = run_line(none, n, -20.0, 40.0, {all_sides(Boundary::Fixed)}, {start}, 1.0, 200.0, 1e-6, porous);
        CHECK(o.state == RunState::Finished && o.warnings == 0);
        double before = 0.0;
        double after = 0.0;
        for (size_t i = 0; i < n; ++i) { // mean error, because the slope at the front is infinite
            const double x = -20.0 + 40.0 * static_cast<double>(i) / static_cast<double>(n - 1);
            errors[level] += std::abs(o.y[i] - barenblatt(x, 200.0)) / static_cast<double>(n);
            before += barenblatt(x, 1.0);
            after += o.y[i];
        }
        CHECK_NEAR(after / before, 1.0, 1e-9);
    }
    std::cout << "u_t = (u^4)_xx with a flux: mean errors " << errors[0] << ", " << errors[1] << "\n";
    CHECK(errors[1] < 2e-3 && errors[1] < 0.65 * errors[0]);
    // Written out, the front stands still. The result is still wrong, but there is a warning.
    const Outcome wrong = run_line(expanded, 101, -20.0, 40.0, {all_sides(Boundary::Fixed)}, {start}, 1.0, 200.0);
    CHECK(wrong.warnings == kDegenerate);
    CHECK(wrong.y[70] < 1e-3 && barenblatt(8.0, 200.0) > 0.2);

    // With constant coefficients the flux gives the same differences as the second derivative, at all kinds of ends.
    TapeList heat, slope;
    heat.add([](TapeBuilder& b) { return field(b, XX); });
    slope.add([](TapeBuilder& b) { return field(b, X); });
    const auto wavy = [](double x, double, double) { return std::cos(3.0 * x) + 0.3 * x; };
    for (const Boundary b : {Boundary::Periodic, Boundary::Fixed, Boundary::ZeroFlux, Boundary::Outflow}) {
        const FieldBoundary sides = all_sides(b);
        FieldSystem plain(cube(1, 21, 1.0), heat.views(), {&sides, 1});
        FieldSystem flux(cube(1, 21, 1.0), none.views(), {&sides, 1}, {}, slope.views());
        const auto y = sampled(plain, {wavy});
        std::vector<double> p(21), q(21);
        plain.rhs(0.0, y, p);
        flux.rhs(0.0, y, q);
        CHECK(largest_difference(p, q) < 1e-10);
        CHECK_NEAR(plain.step_limit(0.0, y), flux.step_limit(0.0, y), 1e-15);
        CHECK(plain.fingerprint() != flux.fingerprint());
    }

    // Three dimensions, two fields, anisotropic and cross fluxes with coefficients that depend on place and field:
    // the sum over the nodes does not change, and the differences converge to the exact divergence with order 2.
    const auto u = [](double x, double y, double z) { return std::sin(x + 0.3) * std::cos(y) + 0.5 * std::sin(z - x); };
    const auto v = [](double x, double y, double z) { return std::cos(x - y + 2.0 * z); };
    TapeList zero2, g3;
    zero2.add([](TapeBuilder& b) { return b.constant(0.0); }).add([](TapeBuilder& b) { return b.constant(0.0); });
    g3.add([](TapeBuilder& b) { return field(b, U, 1) * field(b, X) + (sin(b.input(1)) + 2.0) * field(b, Y); })
        .add([](TapeBuilder& b) { return field(b, Z) + sq(field(b, U)); })
        .add([](TapeBuilder& b) { return field(b, X, 1); })
        .add([](TapeBuilder& b) { return field(b, U) * field(b, U, 1); })
        .add([](TapeBuilder& b) { return field(b, Y, 1); })
        .add([](TapeBuilder& b) { return field(b, Z, 1) + 0.0 * b.input(0); });
    const Function exact_u = [&](double x, double y, double z) {
        const double ux = std::cos(x + 0.3) * std::cos(y) - 0.5 * std::cos(z - x);
        const double uxx = -std::sin(x + 0.3) * std::cos(y) - 0.5 * std::sin(z - x);
        const double uy = -std::sin(x + 0.3) * std::sin(y);
        const double uxy = -std::cos(x + 0.3) * std::sin(y);
        const double uyz = 0.0;
        const double w = x - y + 2.0 * z;
        return -std::sin(w) * ux + v(x, y, z) * uxx + std::cos(x) * uy + (std::sin(x) + 2.0) * uxy + uyz + 2.0 * u(x, y, z) * uy -
               2.0 * std::cos(w);
    };
    const Function exact_v = [&](double x, double y, double z) {
        const double ux = std::cos(x + 0.3) * std::cos(y) - 0.5 * std::cos(z - x);
        const double w = x - y + 2.0 * z;
        return ux * std::cos(w) - u(x, y, z) * std::sin(w) - 5.0 * std::cos(w);
    };
    std::array<double, 2> error{};
    for (size_t level = 0; level < 2; ++level) {
        FieldGrid g = cube(3, size_t{16} << level, 2.0 * kPi);
        g.nodes[1] = size_t{19} << level;
        g.nodes[2] = size_t{22} << level;
        const std::vector<FieldBoundary> b(2, all_sides(Boundary::Periodic));
        FieldSystem s(g, zero2.views(), b, {}, g3.views());
        std::vector<double> out(s.size());
        s.rhs(0.0, sampled(s, {u, v}), out);
        error[level] = largest_difference(out, sampled(s, {exact_u, exact_v}));
        double sum = 0.0;
        for (const double x : out) {
            sum += x;
        }
        CHECK(std::abs(sum) < 1e-9);
        CHECK(s.depends_on_time());
    }
    std::cout << "divergence of six fluxes in 3D: errors " << error[0] << ", " << error[1] << ", order " << std::log2(error[0] / error[1])
              << "\n";
    CHECK(std::log2(error[0] / error[1]) > 1.8);

    // Closed ends: transport towards a wall with diffusion keeps the total, with half weight at the ends.
    TapeList settling;
    settling.add([](TapeBuilder& b) { return 0.1 * field(b, X) + field(b, U); });
    const Outcome o = run_line(none, 41, 0.0, 1.0, {all_sides(Boundary::ZeroFlux)}, {[](double, double, double) { return 1.0; }}, 0.0,
                               5.0, 1e-9, settling);
    double total = -0.5 * (o.y.front() + o.y.back());
    for (const double x : o.y) {
        total += x;
    }
    CHECK_NEAR(total / 40.0, 1.0, 1e-9);
    // Equilibrium: no flux anywhere, 0.1 (b - a) / h + (a + b) / 2 = 0 between neighbours a and b with h = 1 / 40.
    CHECK_NEAR(std::log(o.y.front() / o.y.back()), 40.0 * std::log(1.125 / 0.875), 1e-4);
    CHECK(o.warnings == 0);

    // Random waves on a grid with random constant fluxes: the step limit keeps noise from growing.
    std::mt19937_64 rng(11);
    std::uniform_real_distribution<double> uniform(-1.0, 1.0);
    for (int trial = 0; trial < 20; ++trial) {
        const double c = 30.0 * uniform(rng);
        const double d = std::abs(uniform(rng));
        const double e = 0.9 * d * uniform(rng);
        TapeList pair;
        pair.add([&](TapeBuilder& b) { return d * field(b, X) + e * field(b, Y) + c * field(b, U); });
        pair.add([&](TapeBuilder& b) { return d * field(b, Y) + e * field(b, X); });
        const FieldBoundary around = all_sides(Boundary::Periodic);
        auto system = std::make_unique<FieldSystem>(cube(2, 10, 1.0), none.views(), std::span(&around, 1), std::span<const double>{},
                                                    pair.views());
        std::vector<double> y(100);
        for (double& x : y) {
            x = uniform(rng);
        }
        SimulationOptions fixed;
        fixed.output = OutputMode::None;
        fixed.fixed_step = system->step_limit(0.0, y);
        Simulation s(std::move(system), y, 0.0, 2000.0 * fixed.fixed_step, fixed);
        CHECK(s.run() == RunState::Finished && max_abs(s.state()) < 3.0);
    }
}

void test_warnings_of_fields() {
    // A stiff reaction: the implicit method is not available for fields, so the advice to use it is not given.
    TapeList reaction;
    reaction.add([](TapeBuilder& b) {
        const Expr u = field(b, U);
        return 0.01 * field(b, XX) - 1e4 * (u * (u - 1.0) * (u - 0.3));
    });
    const auto wavy = [](double x, double, double) { return 0.5 + 0.5 * std::sin(20.0 * x); };
    const Outcome r = run_line(reaction, 101, 0.0, 1.0, {all_sides(Boundary::ZeroFlux)}, {wavy}, 0.0, 0.1);
    CHECK(r.state == RunState::Finished && r.warnings == 0);

    // Diffusion that vanishes in places by definition, or that is the same everywhere, is no cause for a warning.
    TapeList given;
    given.add([](TapeBuilder& b) { return max(b.input(1) - 0.5, b.constant(0.0)) * field(b, XX) + sq(field(b, U)); });
    CHECK(run_line(given, 101, 0.0, 1.0, {all_sides(Boundary::Fixed)}, {wavy}, 0.0, 0.01).warnings == 0);
    TapeList uniform;
    uniform.add([](TapeBuilder& b) { return (sq(field(b, U)) + 0.1) * field(b, XX); });
    CHECK(run_line(uniform, 101, 0.0, 1.0, {all_sides(Boundary::Fixed)}, {wavy}, 0.0, 0.01).warnings == 0);

    // Transport that sets in only after the start: the coefficients are looked at in every step.
    TapeList late;
    late.add([](TapeBuilder& b) { return -(max(b.input(0) - 0.5, b.constant(0.0)) * field(b, X)); });
    CHECK(run_line(late, 101, 0.0, 1.0, {all_sides(Boundary::ZeroFlux)}, {wavy}, 0.0, 0.4).warnings == 0);
    CHECK(run_line(late, 101, 0.0, 1.0, {all_sides(Boundary::ZeroFlux)}, {wavy}, 0.0, 0.6).warnings == kBoundary);
}

void test_blow_up() {
    // u_t = u_xx + u^2. With u = 1 everywhere the solution is 1 / (1 - t).
    TapeList f;
    f.add([](TapeBuilder& b) { return field(b, XX) + sq(field(b, U)); });
    const FieldBoundary mirror = all_sides(Boundary::ZeroFlux);
    const FieldGrid g = cube(1, 41, 4.0);
    Simulation flat(std::make_unique<FieldSystem>(g, f.views(), std::span(&mirror, 1)), std::vector<double>(41, 1.0), 0.0, 3.0,
                    precise(1e-8));
    CHECK(flat.run() == RunState::BlowUp);
    CHECK_NEAR(flat.time(), 1.0, 1e-6);
    // A peak blows up at its highest point, which the message names.
    auto system = std::make_unique<FieldSystem>(g, f.views(), std::span(&mirror, 1));
    const auto peak = sampled(*system, {[](double x, double, double) { return 5.0 * std::exp(-4.0 * (x - 1.5) * (x - 1.5)); }});
    Simulation s(std::move(system), peak, 0.0, 10.0, precise(1e-6));
    CHECK(s.run() == RunState::BlowUp);
    CHECK(s.message().find("field 1 at x = 1.5") != std::string::npos);
    std::cout << s.message() << "\n";
    // An undefined right-hand side is reported with its place.
    TapeList pole;
    pole.add([](TapeBuilder& b) { return field(b, XX) + 1.0 / (b.input(1) - 1.0) + field(b, U); });
    Simulation p(std::make_unique<FieldSystem>(cube(2, 5, 2.0), pole.views(), std::span(&mirror, 1)), std::vector<double>(25, 0.0), 0.0,
                 1.0);
    CHECK(p.run() == RunState::Undefined);
    CHECK(p.message().find("field 1 at x = 1, y = 0") != std::string::npos);
}

void test_continuation() {
    TapeList f;
    f.add([](TapeBuilder& b) { return field(b, U, 1); });
    f.add([](TapeBuilder& b) { return field(b, XX) + field(b, YY) - sin(field(b, U)); });
    const std::array<FieldBoundary, 2> b = {all_sides(Boundary::ZeroFlux), all_sides(Boundary::ZeroFlux)};
    FieldGrid g = cube(2, 17, 6.0);
    g.nodes[1] = 10;
    SimulationOptions o;
    o.output = OutputMode::Interval;
    o.output_interval = 0.05;
    const auto make = [&](uint64_t rows) {
        auto system = std::make_unique<FieldSystem>(g, f.views(), b);
        const auto y0 = sampled(*system, {[](double x, double y, double) { return 4.0 * std::atan(std::exp(x - 0.3 * y - 2.0)); },
                                          [](double, double, double) { return 0.0; }});
        SimulationOptions c = o;
        c.buffer_bytes = rows * 8 * (system->size() + 1);
        return std::make_unique<Simulation>(std::move(system), y0, 0.0, 2.0, c);
    };
    const auto read = [](Simulation& s, std::vector<double>& out) {
        const size_t at = out.size();
        out.resize(at + s.rows_available() * (s.size() + 1));
        s.read_rows(std::span(out).subspan(at));
    };
    auto whole = make(1000);
    CHECK(whole->run() == RunState::Finished);
    std::vector<double> rows;
    read(*whole, rows);
    CHECK(rows.size() == 41 * (whole->size() + 1));
    std::vector<double> parts;
    auto s = make(1);
    int restarts = 0;
    while (s->run(3) != RunState::Finished) {
        read(*s, parts);
        const auto bytes = s->save();
        s = make(1);
        s->load(bytes);
        ++restarts;
    }
    read(*s, parts);
    CHECK(restarts > 20);
    CHECK(parts.size() == rows.size() && std::equal(parts.begin(), parts.end(), rows.begin()));
    CHECK(std::equal(s->state().begin(), s->state().end(), whole->state().begin()));
    // Another grid or boundary is another problem.
    auto other_sides = b;
    other_sides[0][0][1] = Boundary::Fixed;
    Simulation other(std::make_unique<FieldSystem>(g, f.views(), other_sides), std::vector<double>(340, 0.0), 0.0, 2.0, o);
    CHECK(throws<std::invalid_argument>([&] { other.load(whole->save()); }));
}

void test_malformed() {
    using Bad = std::invalid_argument;
    TapeList f;
    f.add([](TapeBuilder& b) { return field(b, XX); });
    const FieldBoundary periodic = all_sides(Boundary::Periodic);
    const auto refuses = [&](const FieldGrid& g, const TapeList& tapes, std::vector<FieldBoundary> sides, std::vector<double> p = {}) {
        return throws<Bad>([&] { FieldSystem bad(g, tapes.views(), sides, p); });
    };
    const FieldGrid good = cube(1, 8, 1.0);
    CHECK(!refuses(good, f, {periodic}));
    CHECK(!refuses(cube(1, 3, 1.0), f, {periodic}));
    CHECK(refuses(cube(1, 2, 1.0), f, {periodic}));
    CHECK(refuses(cube(1, 3, 1.0), f, {all_sides(Boundary::Fixed)}));
    CHECK(refuses(cube(0, 8, 1.0), f, {periodic}));
    CHECK(refuses(cube(1, 8, 0.0), f, {periodic}));
    CHECK(refuses(cube(1, 8, std::numeric_limits<double>::infinity()), f, {periodic}));
    CHECK(refuses(cube(3, size_t{1} << 21, 1.0), f, {periodic}));
    FieldGrid g = good;
    g.dimension = 4;
    CHECK(refuses(g, f, {periodic}));
    g = good;
    g.nodes[1] = 2;
    CHECK(refuses(g, f, {periodic}));
    g = good;
    g.origin[0] = std::numeric_limits<double>::quiet_NaN();
    CHECK(refuses(g, f, {periodic}));
    CHECK(refuses(good, f, {}));
    CHECK(refuses(good, f, {periodic, periodic}));
    CHECK(refuses(good, TapeList{}, {}));
    CHECK(refuses(good, f, {periodic}, {std::numeric_limits<double>::infinity()}));
    FieldBoundary half = periodic;
    half[0][1] = Boundary::Fixed;
    CHECK(refuses(good, f, {half}));
    CHECK(refuses(good, f, {all_sides(static_cast<Boundary>(7))}));
    const auto flux_refused = [&](const TapeList& fluxes, size_t dimension) {
        return throws<Bad>([&] { FieldSystem bad(cube(dimension, 8, 1.0), f.views(), {&periodic, 1}, {}, fluxes.views()); });
    };
    TapeList slope;
    slope.add([](TapeBuilder& b) { return field(b, X); });
    CHECK(!flux_refused(slope, 1));
    CHECK(flux_refused(slope, 2)); // one per axis is needed
    CHECK(flux_refused(f, 1));     // second derivative
    TapeList two;
    two.add([](TapeBuilder& b) { return field(b, XX, 1); });
    two.add([](TapeBuilder& b) { return field(b, U, 0); });
    CHECK(refuses(good, two, {periodic, all_sides(Boundary::Fixed)}));
    for (const FieldSlot s : {Y, YY, XY, Z, XZ, ZZ}) {
        TapeList missing;
        missing.add([&](TapeBuilder& b) { return field(b, s); });
        CHECK(refuses(good, missing, {periodic}));
    }
    TapeList unknown;
    unknown.add([](TapeBuilder& b) { return b.input(field_parameter(1, 0)); });
    CHECK(refuses(good, unknown, {periodic}));
    CHECK(!refuses(good, unknown, {periodic}, {1.0}));

    FieldSystem s(good, f.views(), {&periodic, 1});
    TapeList initial;
    initial.add([](TapeBuilder& b) { return sin(b.input(1)); });
    CHECK(s.sample(initial.views(), 0.0)[3] == std::sin(0.375));
    CHECK(throws<Bad>([&] { (void)s.sample(two.views(), 0.0); }));
    CHECK(throws<Bad>([&] { (void)s.sample(f.views(), 0.0); }));
    SimulationOptions o;
    o.method = Method::ImplicitRadau5;
    CHECK(throws<Bad>([&] {
        Simulation bad(std::make_unique<FieldSystem>(good, f.views(), std::span(&periodic, 1)), std::vector<double>(8, 0.0), 0.0, 1.0, o);
    }));
}

} // namespace

int main() {
    test_stability_region();
    test_spectral_radius();
    test_difference_quotients();
    test_discrete_modes();
    test_one_sided();
    test_convergence();
    test_against_special_solvers();
    test_step_limit();
    test_growth_rate();
    test_ill_posed();
    test_outflow();
    test_flux_form();
    test_warnings_of_fields();
    test_blow_up();
    test_continuation();
    test_malformed();
    return finish("applicate_field_system");
}
