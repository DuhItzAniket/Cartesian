// PDE solvers: spatial order on exact or manufactured solutions in which every term is active, conservation,
// and time-step limits (each solver is run at its advertised maximum and must refuse anything above it).

#include "cartesian/applicate_capi.hpp"
#include "cartesian/pde_burgers2d.hpp"
#include "cartesian/pde_heat3d.hpp"
#include "cartesian/pde_maxwell2d.hpp"
#include "cartesian/pde_ns2d.hpp"
#include "cartesian/pde_rd2d.hpp"
#include "cartesian/pde_wave2d.hpp"
#include "cartesian/tape_vm.hpp"
#include "ns_manufactured.hpp"
#include "tape_builder.hpp"
#include "test_support.hpp"

#include <array>
#include <complex>
#include <limits>
#include <numbers>
#include <vector>

using namespace cartesian::applicate;
using namespace cartesian::applicate::testing;

namespace {

constexpr double kPi = std::numbers::pi;
constexpr double kNan = std::numeric_limits<double>::quiet_NaN();
constexpr std::array<AdvectionScheme, 2> kActiveSchemes = {AdvectionScheme::Arakawa, AdvectionScheme::Centered};

const char* name_of(AdvectionScheme s) {
    return s == AdvectionScheme::Arakawa ? "Arakawa" : (s == AdvectionScheme::Centered ? "centred" : "none");
}

using Errors = std::array<double, 3>;
double order(const Errors& e, size_t i) { return std::log2(e[i] / e[i + 1]); }
void report(const std::string& what, const Errors& e) {
    std::cout << "  " << what << ": errors " << e[0] << " " << e[1] << " " << e[2] << ", observed orders " << order(e, 0)
              << " " << order(e, 1) << "\n";
}

// ---------------------------------------------------------------------------
// Navier-Stokes
// ---------------------------------------------------------------------------

/// Taylor-Green vortices carried across the grid by a mean flow; exact, unforced.
Errors translated_errors(AdvectionScheme scheme) {
    Errors e{};
    for (size_t g = 0; g < 3; ++g) {
        NavierStokes2DSolver s({.n = size_t{32} << g, .viscosity = 0.05, .advection = scheme, .mean_u = 1.0, .mean_v = -0.5});
        s.init_taylor_green();
        s.evolve_rk4(0.01, 100);
        e[g] = s.taylor_green_error().first;
    }
    return e;
}

void test_navier_stokes_order() {
    for (const AdvectionScheme scheme : kActiveSchemes) {
        const Errors m = manufactured_errors(scheme);
        report(std::string("NS manufactured solution, ") + name_of(scheme) + " advection, N=32/64/128", m);
        CHECK_NEAR(order(m, 0), 2.0, 0.05);
        CHECK_NEAR(order(m, 1), 2.0, 0.05);
        const Errors t = translated_errors(scheme);
        report(std::string("NS translated Taylor-Green, ") + name_of(scheme) + " advection, N=32/64/128", t);
        CHECK_NEAR(order(t, 0), 2.0, 0.05);
        CHECK_NEAR(order(t, 1), 2.0, 0.05);
    }
    // Control: with advection deleted both tests fail, with O(1) errors that do not shrink. The stationary
    // Taylor-Green vortex cannot tell the difference.
    const Errors m = manufactured_errors(AdvectionScheme::None);
    const Errors t = translated_errors(AdvectionScheme::None);
    report("NS manufactured solution, advection deleted (control)", m);
    CHECK(m[2] > 0.1 && std::abs(order(m, 1)) < 0.1);
    CHECK(t[2] > 0.1 && std::abs(order(t, 1)) < 0.1);
    Errors stationary{};
    for (const AdvectionScheme scheme : {AdvectionScheme::Arakawa, AdvectionScheme::None}) {
        NavierStokes2DSolver s({.n = 32, .viscosity = 0.05, .advection = scheme});
        s.init_taylor_green();
        s.evolve_rk4(0.01, 100);
        stationary[scheme == AdvectionScheme::None ? 1 : 0] = s.taylor_green_error().first;
    }
    CHECK_NEAR(stationary[0], stationary[1], 1e-14);
}

void test_tape_forcing() {
    // A compiled source term. f = 4 nu sin x sin y balances diffusion of the Taylor-Green vortex, which is
    // then steady up to the O(h^2) difference between the discrete and continuous Laplacian.
    constexpr double nu = 0.05;
    const OwnedTape source([](TapeBuilder& b) { const Expr sx = sin(b.input(0)); return 4.0 * nu * (sx * sin(b.input(1))); });
    NavierStokes2DSolver s({.n = 64, .viscosity = nu});
    s.init_taylor_green();
    s.set_forcing(tape_function<3>(source));
    s.evolve_rk4(0.05, 400);
    CHECK(s.error_against([](double x, double y) { return 2.0 * std::sin(x) * std::sin(y); }).second < 2e-3);
    CHECK(s.enstrophy() > 0.499);
    const OwnedTape five([](TapeBuilder& b) { return b.input(4); });
    CHECK(throws<std::invalid_argument>([&] { (void)tape_function<3>(five); }));
}

void test_navier_stokes_conservation() {
    // Inviscid vortex interaction: Arakawa's Jacobian conserves enstrophy and energy; the centred form does not.
    const auto run = [](AdvectionScheme scheme) {
        NavierStokes2DSolver s({.n = 64, .viscosity = 0.0, .advection = scheme});
        s.init_vortex_pair();
        const double e0 = s.kinetic_energy();
        const auto r = s.evolve_rk4(0.02, 1000);
        return std::array{r.final_enstrophy / r.initial_enstrophy, s.kinetic_energy() / e0, r.mean_vorticity};
    };
    const auto a = run(AdvectionScheme::Arakawa);
    const auto c = run(AdvectionScheme::Centered);
    std::cout << "  NS nu=0, N=64, t=20: enstrophy ratio Arakawa 1" << std::showpos << a[0] - 1.0 << std::noshowpos
              << ", centred " << c[0] << "\n";
    CHECK_NEAR(a[0], 1.0, 1e-7);
    CHECK_NEAR(a[1], 1.0, 1e-8);
    CHECK_NEAR(a[2], 0.0, 1e-13);
    CHECK(c[0] > 1.5);
}

void test_navier_stokes_limits() {
    // The triangle behind cfl::advection_diffusion_rk4_2d lies inside the RK4 stability region.
    double worst = 0.0;
    for (int i = 0; i <= 400; ++i) {
        for (int j = 0; j <= 400; ++j) {
            const double a = i / 400.0;
            const double b = (1.0 - a) * j / 400.0;
            const std::complex<double> z(-2.785 * a, 2.828 * b);
            worst = std::max(worst, std::abs(1.0 + z * (1.0 + z * (0.5 + z * (1.0 / 6.0 + z / 24.0)))));
        }
    }
    CHECK(worst <= 1.0 + 1e-12);

    // These settings used to run to NaN while max_divergence reported 0.
    for (const auto& [n, nu, dt] : {std::tuple{size_t{64}, 0.2, 0.05}, std::tuple{size_t{256}, 0.02, 0.0125}}) {
        NavierStokes2DSolver s({.n = n, .viscosity = nu});
        s.init_vortex_pair();
        const std::vector<double> before(s.omega_field().begin(), s.omega_field().end());
        CHECK(!s.is_stable(dt));
        CHECK(throws<std::invalid_argument>([&] { s.evolve_rk4(dt, 100); }));
        CHECK(std::equal(before.begin(), before.end(), s.omega_field().begin()) && s.time() == 0.0);
    }
    for (const double nu : {0.2, 0.02, 0.0}) { // diffusive, mixed and advective limits
        NavierStokes2DSolver s({.n = 32, .viscosity = nu});
        s.init_vortex_pair();
        const double z0 = s.enstrophy();
        for (int i = 0; i < 1500; ++i) s.step_rk4(s.max_stable_dt());
        CHECK(s.enstrophy() <= z0 * (1.0 + 1e-9));
    }
    NavierStokes2DSolver s({.n = 16, .viscosity = 0.1});
    CHECK(throws<std::invalid_argument>([&] { s.step_rk4(0.0); }));
    CHECK(throws<std::invalid_argument>([&] { s.step_rk4(-0.1); }));
    CHECK(throws<std::invalid_argument>([&] { s.step_rk4(kNan); }));
    s.set_vorticity([](double x, double) { return x > 3.0 ? kNan : 0.0; });
    CHECK(std::isnan(s.max_divergence()) && std::isnan(s.max_speed()) && std::isnan(s.max_stable_dt()));
    CHECK(throws<std::invalid_argument>([&] { s.step_rk4(1e-6); }));
    CHECK(throws<std::invalid_argument>([] { NavierStokes2DSolver({.n = 48}); }));
    CHECK(throws<std::invalid_argument>([] { NavierStokes2DSolver({.n = 0}); }));
    CHECK(throws<std::invalid_argument>([] { NavierStokes2DSolver({.n = 16, .viscosity = -1.0}); }));
}

// ---------------------------------------------------------------------------
// Burgers, heat, wave, Maxwell
// ---------------------------------------------------------------------------

void test_burgers() {
    // Cole-Hopf: (u, v) = -2 nu grad(phi)/phi with phi = 1.1 + exp(-2 nu t) cos x cos y.
    constexpr double nu = 0.1;
    constexpr double t_end = 1.0;
    const auto u = [](double x, double y, double t) {
        const double d = std::exp(-2.0 * nu * t);
        return 2.0 * nu * d * std::sin(x) * std::cos(y) / (1.1 + d * std::cos(x) * std::cos(y));
    };
    const auto v = [&](double x, double y, double t) { return u(y, x, t); };
    Errors e{};
    double displacement = 0.0;
    for (size_t g = 0; g < 3; ++g) {
        const size_t n = size_t{48} << g;
        Burgers2DSolver s({.nx = n, .ny = n, .viscosity = nu});
        s.set_initial([&](double x, double y) { return u(x, y, 0.0); }, [&](double x, double y) { return v(x, y, 0.0); });
        const double dt = 0.5 * s.max_stable_dt();
        const auto steps = static_cast<uint64_t>(std::ceil(t_end / dt));
        s.evolve_rk4(t_end / static_cast<double>(steps), steps);
        e[g] = s.rms_error([&](double x, double y) { return u(x, y, t_end); }, [&](double x, double y) { return v(x, y, t_end); });
        if (g == 0) { // distance of the exact solution from its initial state, as a scale for the errors
            Burgers2DSolver frozen({.nx = n, .ny = n, .viscosity = nu});
            frozen.set_initial([&](double x, double y) { return u(x, y, 0.0); }, [&](double x, double y) { return v(x, y, 0.0); });
            displacement = frozen.rms_error([&](double x, double y) { return u(x, y, t_end); },
                                         [&](double x, double y) { return v(x, y, t_end); });
        }
    }
    report("2D Burgers, Cole-Hopf solution, N=48/96/192", e);
    CHECK_NEAR(order(e, 0), 2.0, 0.15);
    CHECK_NEAR(order(e, 1), 2.0, 0.05);
    CHECK(e[2] < 1e-2 * displacement);
    Burgers2DSolver s({.nx = 32, .ny = 16, .viscosity = 0.05});
    s.set_initial([](double x, double) { return std::sin(x); }, [](double, double y) { return std::cos(y); });
    CHECK(throws<std::invalid_argument>([&] { s.step_rk4(1.001 * s.max_stable_dt()); }));
    for (int i = 0; i < 300; ++i) s.step_rk4(s.max_stable_dt());
    CHECK(max_abs(s.u_field()) < 1.05);
}

void test_heat3d() {
    // u = exp(-t) sin(pi x) sin(2 pi y) sin(pi z) with the source that makes it exact.
    constexpr double D = 0.1;
    const auto exact = [](double x, double y, double z, double t) {
        return std::exp(-t) * std::sin(kPi * x) * std::sin(2.0 * kPi * y) * std::sin(kPi * z);
    };
    Errors e{};
    for (size_t g = 0; g < 3; ++g) {
        const size_t n = size_t{8} << g;
        Heat3DSolver s({.nx = n, .ny = n, .nz = n, .diffusivity = D});
        s.set_initial([&](double x, double y, double z) { return exact(x, y, z, 0.0); });
        s.set_source([&](double x, double y, double z, double t) { return (6.0 * kPi * kPi * D - 1.0) * exact(x, y, z, t); });
        const auto steps = static_cast<uint64_t>(20) << (2 * g); // dt ~ h^2, so the Euler error is also O(h^2)
        s.evolve(0.2 / static_cast<double>(steps), steps);
        e[g] = s.error_against([&](double x, double y, double z) { return exact(x, y, z, 0.2); }).first;
    }
    report("3D heat, manufactured solution, N=8/16/32", e);
    CHECK_NEAR(order(e, 0), 2.0, 0.1);
    CHECK_NEAR(order(e, 1), 2.0, 0.05);

    // The highest-frequency mode is marginal at the limit and bounded there.
    Heat3DSolver s({.nx = 8, .ny = 8, .nz = 8, .diffusivity = 1.0});
    s.set_initial([](double x, double y, double z) { return std::sin(7 * kPi * x) * std::sin(7 * kPi * y) * std::sin(7 * kPi * z); });
    CHECK(throws<std::invalid_argument>([&] { s.step(1.001 * s.max_stable_dt()); }));
    s.evolve(s.max_stable_dt(), 2000);
    CHECK(max_abs(s.field()) <= 1.0);
}

void test_heat2d_limit() {
    // The limit is enforced relative to the grid, not with an absolute tolerance: here it is about 1e-17.
    for (const double length : {1.0, 1e-7}) {
        Heat2DSolver s({.nx = 16, .ny = 16, .lx = length, .ly = length, .diffusivity = 1.0});
        const double limit = s.max_stable_dt();
        CHECK(s.is_stable(limit) && !s.is_stable(1.001 * limit) && !s.is_stable(4.0 * limit));
        CHECK(throws<std::invalid_argument>([&] { s.evolve(4.0 * limit, 1); }));
        double reported = 0.0;
        CHECK(cartesian_applicate_cfl_heat2d(s.dx(), s.dy(), 1.0, 4.0 * limit, &reported) == CARTESIAN_UNSTABLE_DT);
        CHECK(reported == limit);
    }
}

void test_wave_and_maxwell_order() {
    // Error against the continuum mode at fixed Courant number; time and space are both second order.
    Errors w{};
    Errors m{};
    for (size_t g = 0; g < 3; ++g) {
        const size_t n = size_t{16} << g;
        const double t_end = 1.0;
        Wave2DSolver s({.nx = n, .ny = n, .lx = 2.0 * kPi, .ly = 2.0 * kPi, .wave_speed = 1.25, .mass = 0.75});
        // Travelling wave, so the velocity field is exercised as well.
        const double omega = Wave2DSolver::continuum_dispersion_omega(1.0, 2.0, 1.25, 0.75);
        s.set_initial_state([](double x, double y) { return std::cos(x + 2.0 * y); },
                            [&](double x, double y) { return omega * std::sin(x + 2.0 * y); });
        const uint64_t steps = n;
        CHECK(s.is_cfl_stable(t_end / static_cast<double>(steps)));
        (void)s.evolve(t_end / static_cast<double>(steps), steps);
        for (size_t j = 0; j < n; ++j) {
            for (size_t i = 0; i < n; ++i) {
                const double x = static_cast<double>(i) * s.dx();
                const double y = static_cast<double>(j) * s.dy();
                w[g] = nan_max(w[g], std::abs(s.u(i, j) - std::cos(x + 2.0 * y - omega * t_end)));
            }
        }
        MaxwellYee2D c({.nx = n, .ny = n, .lx = 1.0, .ly = 1.0, .epsilon = 1.0, .mu = 1.0, .bc = MaxwellBC2D::PEC});
        c.init_tm_mode(1, 2, 1.0);
        (void)c.evolve(t_end / static_cast<double>(2 * n), 2 * n);
        const double freq = MaxwellYee2D::continuum_omega(kPi, 2.0 * kPi, 1.0);
        for (size_t j = 0; j < c.ez_ny(); ++j) {
            for (size_t i = 0; i < c.ez_nx(); ++i) {
                const double want = std::sin(kPi * static_cast<double>(i) * c.dx()) *
                                    std::sin(2.0 * kPi * static_cast<double>(j) * c.dy()) * std::cos(freq * t_end);
                m[g] = nan_max(m[g], std::abs(c.ez(i, j) - want));
            }
        }
    }
    report("Klein-Gordon travelling wave, N=16/32/64", w);
    report("Maxwell TM12 cavity mode, N=16/32/64", m);
    for (const Errors& e : {w, m}) {
        CHECK_NEAR(order(e, 0), 2.0, 0.15);
        CHECK_NEAR(order(e, 1), 2.0, 0.05);
    }
}

// ---------------------------------------------------------------------------
// Reaction and cubic terms in the step limits
// ---------------------------------------------------------------------------

void test_gray_scott_limit() {
    GrayScott2DSolver s(GrayScott2DConfig{});
    s.seed_central_square(5);
    const double diffusion_only = 1.0 / (4.0 * 0.16);
    CHECK(s.max_stable_dt() < diffusion_only);
    CHECK(throws<std::invalid_argument>([&] { s.evolve(diffusion_only, 500); }));
    CHECK(throws<std::invalid_argument>([&] { s.step(kNan); }));
    for (int i = 0; i < 10'000; ++i) s.step(s.max_stable_dt());
    const auto d = s.diagnostics();
    std::cout << "  Gray-Scott, 10,000 steps at max_stable_dt: u in [" << d.u_min << ", " << d.u_max << "], v in ["
              << d.v_min << ", " << d.v_max << "]\n";
    CHECK(d.u_min >= 0.0 && d.u_max <= 1.0 + 1e-9 && d.v_min >= 0.0 && d.v_max <= 1.0);
}

void test_cubic_wave_limit() {
    for (const double amplitude : {0.8, 10.0, 20.0}) {
        Wave2DSolver s({.nx = 64, .ny = 64, .lx = 2.0 * kPi, .ly = 2.0 * kPi, .nonlinearity = 2.0});
        s.init_standing_mode(1, 1, amplitude);
        const double linear_limit = 2.0 / std::sqrt(s.max_linear_eigenvalue());
        CHECK(s.max_stable_dt() < linear_limit);
        // 0.9 of the linear limit used to be accepted at every amplitude and diverged at amplitude 20.
        CHECK(s.is_cfl_stable(0.9 * linear_limit) == (amplitude < 1.0));
        const auto r = s.evolve(0.5 * s.max_stable_dt(), 2000);
        CHECK(r.max_energy_drift / r.initial_energy < 0.05);
        CHECK(throws<std::invalid_argument>([&] { s.step(1.01 * s.max_stable_dt()); }));
    }
    // Growth during a run is caught: a flat field in a repulsive quartic well started at high velocity.
    Wave2DSolver s({.nx = 8, .ny = 8, .lx = 8.0, .ly = 8.0, .nonlinearity = 2.0});
    s.set_initial_state([](double, double) { return 0.0; }, [](double, double) { return 1000.0; });
    CHECK(throws<std::invalid_argument>([&] { (void)s.evolve(0.5 * s.max_stable_dt(), 100); }));
    CHECK(throws<std::invalid_argument>([] { Wave2DSolver({.nx = 8, .ny = 8, .nonlinearity = kNan}); }));
}

void test_c_api_validators() {
    double limit = 0.0;
    // Each validator agrees with the solver that enforces it.
    Wave2DSolver w({.nx = 32, .ny = 16, .lx = 2.0, .ly = 1.0, .wave_speed = 1.3, .mass = 0.4, .nonlinearity = 1.5});
    w.init_standing_mode(1, 0, 3.0);
    CHECK(cartesian_applicate_cfl_wave2d(w.dx(), w.dy(), 1.3, 0.4, 1.5, max_abs(w.u_field()), 1e-3, &limit) == CARTESIAN_OK);
    CHECK_NEAR(limit, w.max_stable_dt(), 1e-15);
    CHECK(cartesian_applicate_cfl_wave2d(w.dx(), w.dy(), 1.3, 0.4, 1.5, 3.0, limit, nullptr) == CARTESIAN_UNSTABLE_DT);

    MaxwellYee2D m({.nx = 32, .ny = 16, .lx = 1.0, .ly = 1.0, .epsilon = 1.5, .mu = 0.8});
    CHECK(cartesian_applicate_cfl_maxwell2d(m.dx(), m.dy(), 1.5, 0.8, 1e-3, &limit) == CARTESIAN_OK);
    CHECK_NEAR(limit, m.max_stable_dt(), 1e-15);

    Heat2DSolver h({.nx = 16, .ny = 32, .diffusivity = 0.3});
    CHECK(cartesian_applicate_cfl_heat2d(h.dx(), h.dy(), 0.3, 1.0, &limit) == CARTESIAN_UNSTABLE_DT);
    CHECK_NEAR(limit, h.max_stable_dt(), 1e-15);
    CHECK(cartesian_applicate_cfl_heat3d(0.1, 0.1, 0.1, 1.0, 1.0 / 601.0, &limit) == CARTESIAN_OK);
    CHECK_NEAR(limit, 1.0 / 600.0, 1e-15);

    GrayScott2DSolver g(GrayScott2DConfig{}); // u = 1, v = 0
    CHECK(cartesian_applicate_cfl_gray_scott2d(1.0, 0.16, 0.08, 0.035, 0.060, 1.0, 0.0, 1.5625, &limit) == CARTESIAN_UNSTABLE_DT);
    CHECK_NEAR(limit, g.max_stable_dt(), 1e-15);

    NavierStokes2DSolver n({.n = 32, .viscosity = 0.05});
    n.init_vortex_pair();
    CHECK(cartesian_applicate_cfl_navier_stokes2d(n.h(), 0.05, n.max_speed(), 0.01, &limit) == CARTESIAN_OK);
    CHECK_NEAR(limit, n.max_stable_dt(), 1e-15);

    CHECK(cartesian_applicate_cfl_gross_pitaevskii(100.0, 0.06, &limit) == CARTESIAN_OK);
    CHECK_NEAR(limit, 2.0 * kPi / 100.0, 1e-15);

    // Invalid input is distinguished from an unstable step.
    CHECK(cartesian_applicate_cfl_heat2d(0.0, 0.1, 0.3, 0.1, &limit) == CARTESIAN_INVALID_ARGUMENT && std::isnan(limit));
    CHECK(cartesian_applicate_cfl_heat2d(0.1, 0.1, 0.3, 0.0, &limit) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_applicate_cfl_heat2d(0.1, 0.1, 0.3, kNan, &limit) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_applicate_cfl_navier_stokes2d(0.1, 0.05, kNan, 0.01, &limit) == CARTESIAN_INVALID_ARGUMENT);
}

} // namespace

int main() {
    test_navier_stokes_order();
    test_tape_forcing();
    test_navier_stokes_conservation();
    test_navier_stokes_limits();
    test_burgers();
    test_heat3d();
    test_heat2d_limit();
    test_wave_and_maxwell_order();
    test_gray_scott_limit();
    test_cubic_wave_limit();
    test_c_api_validators();
    return finish("applicate PDE");
}
