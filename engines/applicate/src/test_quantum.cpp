// Split-step Fourier solvers against closed-form solutions. Any unit-modulus phase preserves the norm, so
// norm conservation alone cannot detect a wrong Hamiltonian; the trajectory and energy checks do.

#include "cartesian/pde_quantum.hpp"
#include "tape_builder.hpp"
#include "test_support.hpp"

#include <algorithm>
#include <complex>
#include <limits>
#include <numbers>
#include <vector>

using namespace cartesian::applicate;
using namespace cartesian::applicate::testing;
using Complex = std::complex<double>;

namespace {

constexpr double kPi = std::numbers::pi;

const OwnedTape& harmonic1d() {
    static const OwnedTape t([](TapeBuilder& b) { return half_sum_of_squares(b, 1); });
    return t;
}
const OwnedTape& zero_potential() {
    static const OwnedTape t([](TapeBuilder& b) { return b.constant(0.0); });
    return t;
}
/// Anisotropic trap 1/2 x^2 + 1/2 * 4 y^2, i.e. frequencies 1 and 2.
const OwnedTape& harmonic2d() {
    static const OwnedTape t([](TapeBuilder& b) { const Expr x = b.input(0); return 0.5 * sq(x) + 2.0 * sq(b.input(1)); });
    return t;
}

/// Coherent state of V = w^2 x^2 / 2 with initial displacement x0 and momentum 0, global phase included.
Complex coherent(double x, double t, double x0, double w) {
    const double xc = x0 * std::cos(w * t);
    const double pc = -w * x0 * std::sin(w * t);
    const double r = x - xc;
    return std::pow(w / kPi, 0.25) * std::polar(std::exp(-0.5 * w * r * r), pc * x - 0.5 * xc * pc - 0.5 * w * t);
}

/// L2 distance between the state and exact(x).
template <class F>
double error_1d(const QuantumSplitStep1D& s, F&& exact) {
    double sum = 0.0;
    for (size_t i = 0; i < s.n(); ++i) sum += std::norm(s.psi()[i] - exact(s.x(i))) * s.dx();
    return std::sqrt(sum);
}

void test_fft() {
    CHECK(throws<std::invalid_argument>([] { FftPlan(100); }));
    CHECK(throws<std::invalid_argument>([] { FftPlan(1); }));
    CHECK(throws<std::invalid_argument>([] { QuantumSplitStep1D(100, -5.0, 5.0, harmonic1d()); }));
    CHECK(throws<std::invalid_argument>([] { QuantumSplitStep1D(0, -5.0, 5.0, harmonic1d()); }));
    CHECK(throws<std::invalid_argument>([] { QuantumSplitStep1D(64, 5.0, -5.0, harmonic1d()); }));
    CHECK(throws<std::invalid_argument>([] { QuantumSplitStep1D(64, -5.0, 5.0, harmonic2d()); })); // reads y
    const OwnedTape singular([](TapeBuilder& b) { return 1.0 / b.input(0); });
    CHECK(throws<std::invalid_argument>([&] { QuantumSplitStep1D(64, -5.0, 5.0, singular); }));

    constexpr size_t n = 32;
    std::vector<Complex> x(n);
    for (size_t i = 0; i < n; ++i) x[i] = {std::sin(1.7 * static_cast<double>(i * i)), std::cos(0.3 * static_cast<double>(i))};
    auto fast = x;
    auto comp = x;
    const FftPlan plan(n);
    plan.forward(fast.data());
    plan.forward<FftArithmetic::Compensated>(comp.data());
    for (size_t k = 0; k < n; ++k) {
        Complex want = 0.0;
        for (size_t j = 0; j < n; ++j) {
            want += x[j] * std::polar(1.0, -2.0 * kPi * static_cast<double>((j * k) % n) / static_cast<double>(n));
        }
        CHECK(std::abs(fast[k] - want) < 1e-13);
        CHECK(std::abs(comp[k] - want) < 1e-13);
    }
    plan.inverse<FftArithmetic::Compensated>(comp.data());
    for (size_t i = 0; i < n; ++i) CHECK(std::abs(comp[i] - x[i]) < 1e-14);
    for (size_t k = 0; k < 64; ++k) {
        const UnitPhase w = unit_root(k, 64);
        CHECK_NEAR(w.c, std::cos(2.0 * kPi * static_cast<double>(k) / 64.0), 1e-15);
        CHECK_NEAR(w.s, std::sin(2.0 * kPi * static_cast<double>(k) / 64.0), 1e-15);
    }

    // The stored defect cancels the modulus error of the rounded pair (checked in extended precision), and
    // `rotate` applies it: the squared modulus is preserved to one rounding, not to the 1e-16 of the pair.
    double worst = 0.0;
    double raw = 0.0;
    for (int i = 0; i < 2000; ++i) {
        const UnitPhase w = make_unit_phase(-31.0 + 0.0317 * i);
        const long double c = w.c;
        const long double s = w.s;
        const long double defect = (1.0L - c * c) - s * s;
        raw = std::max(raw, static_cast<double>(std::abs(defect)));
        worst = std::max(worst, static_cast<double>(std::abs(defect - 2.0L * w.half_defect)));
    }
    CHECK(raw > 5e-17);
    if constexpr (std::numeric_limits<long double>::digits >= 64) CHECK(worst < 5e-19);
    const UnitPhase skewed{0.6, 0.8, 0.125}; // an exaggerated defect must scale the product by 1 + 1/8
    const Complex turned = rotate({2.0, -1.0}, skewed);
    CHECK_NEAR(turned.real(), 2.0 * 1.125, 1e-15);
    CHECK_NEAR(turned.imag(), 1.0 * 1.125, 1e-15);
}

void test_norm_gate() {
    // Issue 9: | ||psi||^2 - 1 | < 1e-12 at every sampled time over 50,000 steps.
    for (const double g : {0.0, 1.0}) {
        for (const double k0 : {0.0, 2.0}) {
            QuantumSplitStep1D s(256, -10.0, 10.0, harmonic1d(), g);
            s.init_gaussian_wavepacket(-1.5, 0.8, k0);
            const double dt = (g == 0.0) ? 0.01 : 0.003;
            double worst = 0.0;
            for (int i = 1; i <= 50'000; ++i) {
                s.step(dt);
                if (i % 100 == 0) worst = std::max(worst, std::abs(s.probability_norm() - 1.0));
            }
            std::cout << "  SSFM n=256, dt=" << dt << ", g=" << g << ", k0=" << k0
                      << ": max | ||psi||^2 - 1 | over 50,000 steps = " << worst << "\n";
            CHECK(worst < 1e-12);
        }
    }
}

void test_coherent_state_1d() {
    // Displaced ground state: <x> = x0 cos t, <p> = -x0 sin t, and the full wavefunction with its phase.
    constexpr double x0 = -1.5;
    constexpr double t_end = 10.0;
    std::array<double, 3> strang{};
    std::array<double, 3> yoshida{};
    for (size_t level = 0; level < 3; ++level) {
        const int steps = 500 << level;
        const double dt = t_end / steps;
        for (const bool fourth : {false, true}) {
            QuantumSplitStep1D s(256, -10.0, 10.0, harmonic1d());
            s.set_wavefunction([&](double x) { return coherent(x, 0.0, x0, 1.0); });
            CHECK_NEAR(s.observables().energy, 0.5 + 0.5 * x0 * x0, 1e-13);
            for (int i = 0; i < steps; ++i) fourth ? s.step_yoshida4(dt) : s.step(dt);
            const double err = error_1d(s, [&](double x) { return coherent(x, t_end, x0, 1.0); });
            (fourth ? yoshida : strang)[level] = err;
            const QuantumObservables o = s.observables();
            const double tol = fourth ? 1e-6 : 1e-3;
            CHECK_NEAR(o.norm, 1.0, 1e-13);
            CHECK_NEAR(o.position[0], x0 * std::cos(t_end), tol);
            CHECK_NEAR(o.momentum[0], -x0 * std::sin(t_end), tol);
            CHECK_NEAR(o.energy, 0.5 + 0.5 * x0 * x0, tol);
        }
    }
    const auto order = [](const std::array<double, 3>& e, size_t i) { return std::log2(e[i] / e[i + 1]); };
    std::cout << "  Coherent state, L2 error at t=10, dt=0.02/0.01/0.005: Strang " << strang[0] << " " << strang[1] << " "
              << strang[2] << " (orders " << order(strang, 0) << " " << order(strang, 1) << "), Yoshida-4 " << yoshida[0]
              << " " << yoshida[1] << " " << yoshida[2] << " (orders " << order(yoshida, 0) << " " << order(yoshida, 1)
              << ")\n";
    CHECK_NEAR(order(strang, 0), 2.0, 0.05);
    CHECK_NEAR(order(strang, 1), 2.0, 0.05);
    CHECK_NEAR(order(yoshida, 0), 4.0, 0.1);
    CHECK_NEAR(order(yoshida, 1), 4.0, 0.1);
    // ROADMAP Phase 3 asks for a coherent-state phase error below 1e-7. The full-state L2 error bounds it.
    CHECK(yoshida[2] < 1e-7);

    // The splitting is reversible.
    QuantumSplitStep1D s(256, -10.0, 10.0, harmonic1d());
    s.init_gaussian_wavepacket(1.0, 0.7, 1.0);
    const std::vector<Complex> start(s.psi().begin(), s.psi().end());
    for (int i = 0; i < 300; ++i) s.step(0.02);
    for (int i = 0; i < 300; ++i) s.step(-0.02);
    for (size_t i = 0; i < s.n(); ++i) CHECK(std::abs(s.psi()[i] - start[i]) < 1e-12);
    CHECK(throws<std::invalid_argument>([&] { s.step(0.0); }));
    CHECK(throws<std::invalid_argument>([&] { s.step(std::numeric_limits<double>::quiet_NaN()); }));
}

void test_ground_states() {
    // Imaginary time relaxes a displaced packet to the ground state: E = 1/2 in 1D and (1 + 2)/2 in 2D.
    QuantumSplitStep1D a(128, -10.0, 10.0, harmonic1d());
    a.init_gaussian_wavepacket(1.0, 1.7, 0.0);
    for (int i = 0; i < 4000; ++i) a.imaginary_time_step(0.01);
    const QuantumObservables oa = a.observables();
    std::cout << "  Harmonic ground state energy by imaginary time: 1D " << oa.energy - 0.5 << " from 1/2";
    CHECK_NEAR(oa.energy, 0.5, 1e-9);
    CHECK_NEAR(oa.kinetic, 0.25, 1e-5);
    CHECK_NEAR(oa.potential, 0.25, 1e-5);
    CHECK_NEAR(oa.position[0], 0.0, 1e-12);

    QuantumSplitStep2D b(64, 64, -8.0, 8.0, -8.0, 8.0, harmonic2d());
    b.init_gaussian_wavepacket(0.5, -0.5, 1.4, 1.2, 0.0, 0.0);
    for (int i = 0; i < 4000; ++i) b.imaginary_time_step(0.005);
    const double eb = b.observables().energy;
    std::cout << ", 2D (frequencies 1, 2) " << eb - 1.5 << " from 3/2\n";
    CHECK_NEAR(eb, 1.5, 1e-8);
}

void test_coherent_state_2d() {
    // Product of two coherent states with frequencies 1 and 2.
    QuantumSplitStep2D s(64, 128, -8.0, 8.0, -7.0, 7.0, harmonic2d());
    s.set_wavefunction([](double x, double y) { return coherent(x, 0.0, 1.2, 1.0) * coherent(y, 0.0, -0.9, 2.0); });
    CHECK_NEAR(s.observables().energy, 0.5 + 0.72 + 1.0 + 2.0 * 0.81, 1e-12);
    const double t = 3.0;
    for (int i = 0; i < 300; ++i) s.step_yoshida4(t / 300);
    const QuantumObservables o = s.observables();
    CHECK_NEAR(o.norm, 1.0, 1e-13);
    CHECK_NEAR(o.position[0], 1.2 * std::cos(t), 1e-7);
    CHECK_NEAR(o.position[1], -0.9 * std::cos(2.0 * t), 1e-7);
    CHECK_NEAR(o.momentum[0], -1.2 * std::sin(t), 1e-7);
    CHECK_NEAR(o.momentum[1], 1.8 * std::sin(2.0 * t), 1e-6);
    double worst = 0.0;
    for (size_t j = 0; j < s.ny(); ++j) {
        for (size_t i = 0; i < s.nx(); ++i) {
            const Complex want = coherent(s.x(i), t, 1.2, 1.0) * coherent(s.y(j), t, -0.9, 2.0);
            worst = std::max(worst, std::abs(s.psi()[j * s.nx() + i] - want));
        }
    }
    std::cout << "  2D coherent state (64x128, Yoshida-4, dt=0.01, t=3): max |psi - exact| = " << worst << "\n";
    CHECK(worst < 1e-6);
}

void test_gross_pitaevskii() {
    // Plane wave sqrt(n0) exp(i(kx - w t)), w = k^2/2 + g n0: exact for the splitting itself.
    for (const double g : {0.8, -0.5}) {
        QuantumSplitStep1D s(64, 0.0, 2.0 * kPi, zero_potential(), g);
        const double amp = 0.6;
        const double k = 3.0;
        s.set_wavefunction([&](double x) { return std::polar(amp, k * x); });
        for (int i = 0; i < 200; ++i) s.step(0.005);
        const double w = 0.5 * k * k + g * amp * amp;
        CHECK(error_1d(s, [&](double x) { return std::polar(amp, k * x - w * 1.0); }) < 1e-11);
        const QuantumObservables o = s.observables();
        CHECK_NEAR(o.chemical_potential, w, 1e-12);
        CHECK_NEAR(o.momentum[0], k, 1e-12);
    }
    {
        QuantumSplitStep2D s(32, 16, 0.0, 2.0 * kPi, 0.0, 2.0 * kPi, zero_potential(), 0.7);
        s.set_wavefunction([](double x, double y) { return std::polar(0.5, 2.0 * x - 3.0 * y); });
        for (int i = 0; i < 100; ++i) s.step(0.01);
        const double w = 0.5 * 13.0 + 0.7 * 0.25;
        for (size_t j = 0; j < 16; ++j) {
            for (size_t i = 0; i < 32; ++i) {
                CHECK(std::abs(s.psi()[j * 32 + i] - std::polar(0.5, 2.0 * s.x(i) - 3.0 * s.y(j) - w)) < 1e-12);
            }
        }
    }

    // Moving bright soliton, g = -2: psi = (a/sqrt 2) sech(a(x - v t)) exp(i(v x + (a^2 - v^2) t / 2)); with a = 1
    // its norm is 1. Dispersion and nonlinearity must balance for it to keep its shape.
    const double v = 1.25;
    const auto soliton = [&](double x, double t) { // starts at x = -2.5 and stays far from the periodic boundary
        return std::polar(std::numbers::sqrt2 / 2.0 / std::cosh(x + 2.5 - v * t), v * x + 0.5 * (1.0 - v * v) * t);
    };
    std::array<double, 3> strang{};
    std::array<double, 3> yoshida{};
    for (size_t level = 0; level < 3; ++level) {
        const int steps = 800 << level;
        for (const bool fourth : {false, true}) {
            QuantumSplitStep1D s(512, -32.0, 32.0, zero_potential(), -2.0);
            s.set_wavefunction([&](double x) { return soliton(x, 0.0); });
            const double e0 = s.observables().energy;
            CHECK_NEAR(s.probability_norm(), 1.0, 1e-9);
            CHECK_NEAR(e0, 0.5 * v * v - 1.0 / 6.0, 1e-8); // v^2/2 + (1/6 - 1/3) a^2
            for (int i = 0; i < steps; ++i) fourth ? s.step_yoshida4(4.0 / steps) : s.step(4.0 / steps);
            (fourth ? yoshida : strang)[level] = error_1d(s, [&](double x) { return soliton(x, 4.0); });
            const QuantumObservables o = s.observables();
            CHECK_NEAR(o.position[0], v * 4.0 - 2.5, 1e-3);
            CHECK_NEAR(o.momentum[0], v, 1e-9);
            CHECK_NEAR(o.energy, e0, 1e-4);
        }
    }
    std::cout << "  GP bright soliton, L2 error at t=4, dt=0.005/0.0025/0.00125: Strang " << strang[0] << " " << strang[1] << " "
              << strang[2] << ", Yoshida-4 " << yoshida[0] << " " << yoshida[1] << " " << yoshida[2] << "\n";
    CHECK_NEAR(std::log2(strang[0] / strang[1]), 2.0, 0.05);
    CHECK_NEAR(std::log2(strang[1] / strang[2]), 2.0, 0.05);
    CHECK_NEAR(std::log2(yoshida[0] / yoshida[1]), 4.0, 0.15);

    // 2D repulsive ground state in an isotropic trap: the virial theorem gives T - V + E_int = 0, and
    // mu - E = E_int for a normalized state.
    const OwnedTape trap([](TapeBuilder& b) { return half_sum_of_squares(b, 2); });
    QuantumSplitStep2D gp(64, 64, -8.0, 8.0, -8.0, 8.0, trap, 10.0);
    gp.init_gaussian_wavepacket(0.0, 0.0, 1.0, 1.0, 0.0, 0.0);
    for (int i = 0; i < 3000; ++i) gp.imaginary_time_step(0.004);
    CHECK_NEAR(gp.probability_norm(), 1.0, 1e-14);
    const QuantumObservables o = gp.observables();
    std::cout << "  GP 2D trap ground state, g=10: E=" << o.energy << " mu=" << o.chemical_potential
              << " virial residual=" << o.kinetic - o.potential + o.interaction << "\n";
    CHECK_NEAR(o.kinetic - o.potential + o.interaction, 0.0, 1e-4);
    CHECK_NEAR(o.chemical_potential - o.energy, o.interaction, 1e-12);
    CHECK(o.energy > 1.0); // repulsion raises the energy above the linear ground state
    // It is stationary in real time.
    const std::vector<double> before = gp.density();
    for (int i = 0; i < 100; ++i) gp.step(0.004);
    const std::vector<double> after = gp.density();
    double change = 0.0;
    for (size_t i = 0; i < before.size(); ++i) change = std::max(change, std::abs(before[i] - after[i]));
    CHECK(change < 1e-5);

    // Steps beyond the kinetic-phase limit are refused for g != 0 and allowed for the linear equation.
    CHECK(std::isinf(QuantumSplitStep1D(64, -5.0, 5.0, harmonic1d()).max_stable_dt()));
    QuantumSplitStep1D nl(64, -5.0, 5.0, harmonic1d(), 1.0);
    nl.init_gaussian_wavepacket(0.0, 1.0, 0.0);
    const double limit = nl.max_stable_dt();
    CHECK(throws<std::invalid_argument>([&] { nl.step(1.01 * limit); }));
    CHECK(throws<std::invalid_argument>([&] { nl.step_yoshida4(0.9 * limit); })); // its middle sub-step is 1.7 dt
    nl.step(0.99 * limit);
}

} // namespace

int main() {
    test_fft();
    test_norm_gate();
    test_coherent_state_1d();
    test_ground_states();
    test_coherent_state_2d();
    test_gross_pitaevskii();
    return finish("applicate quantum");
}
