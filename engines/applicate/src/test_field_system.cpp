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

    // Diffusion with the wrong sign is recognized; so is its absence.
    TapeList backward;
    backward.add([](TapeBuilder& b) { return (field(b, U) - 0.5) * field(b, XX); });
    FieldSystem n(g, backward.views(), {&one, 1});
    CHECK(n.has_negative_diffusion(0.0, zero));
    CHECK(!n.has_negative_diffusion(0.0, std::vector<double>(400, 1.0)));
    CHECK(!h.has_negative_diffusion(0.0, zero) && !w.has_negative_diffusion(0.0, zeros));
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
    test_blow_up();
    test_continuation();
    test_malformed();
    return finish("applicate_field_system");
}
