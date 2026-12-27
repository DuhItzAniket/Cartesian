#include "cartesian/chaos.hpp"
#include "cartesian/gr_geodesic.hpp"
#include "cartesian/implicate_rt.hpp"
#include "cartesian/kerr_geodesic.hpp"
#include "cartesian/mesh_export.hpp"
#include "cartesian/numerics.hpp"
#include "cartesian/pde_maxwell2d.hpp"
#include "cartesian/pde_quantum.hpp"
#include "cartesian/pde_wave2d.hpp"
#include "cartesian/schwarzschild_exact.hpp"
#include "cartesian/symplectic.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <numbers>
#include <random>
#include <sstream>
#include <string>
#include <unordered_map>
#include <vector>

namespace {

using Clock = std::chrono::steady_clock;

struct IntegratorRun {
    double dt = 0.0;
    uint64_t steps = 0;
    double initial_energy = 0.0;
    double final_energy = 0.0;
    double max_energy_drift = 0.0;
    double final_energy_drift = 0.0;
    double elapsed_ms = 0.0;
    double steps_per_sec = 0.0;
};

inline double pendulum_energy(double q, double p) noexcept {
    return 0.5 * p * p + (1.0 - std::cos(q));
}

IntegratorRun run_explicit_euler(double q0, double p0, double dt, uint64_t steps) noexcept {
    const auto t0 = Clock::now();
    double q = q0;
    double p = p0;
    const double e0 = pendulum_energy(q, p);
    double max_drift = 0.0;

    for (uint64_t s = 0; s < steps; ++s) {
        const double dq = p;
        const double dp = -std::sin(q);
        q += dt * dq;
        p += dt * dp;
        if ((s & 63ULL) == 0 || s + 1 == steps) {
            max_drift = cartesian::applicate::nan_max(max_drift, std::abs(pendulum_energy(q, p) - e0));
        }
    }

    const auto t1 = Clock::now();
    const double elapsed_ms = std::chrono::duration<double, std::milli>(t1 - t0).count();
    const double ef = pendulum_energy(q, p);
    const double final_drift = std::abs(ef - e0);
    max_drift = cartesian::applicate::nan_max(max_drift, final_drift);

    return IntegratorRun{
        .dt = dt,
        .steps = steps,
        .initial_energy = e0,
        .final_energy = ef,
        .max_energy_drift = max_drift,
        .final_energy_drift = final_drift,
        .elapsed_ms = elapsed_ms,
        .steps_per_sec = static_cast<double>(steps) / (elapsed_ms * 1e-3),
    };
}

IntegratorRun run_stormer_verlet(double q0, double p0, double dt, uint64_t steps) noexcept {
    const auto t0 = Clock::now();
    double q = q0;
    double p = p0;
    const double e0 = pendulum_energy(q, p);
    double max_drift = 0.0;
    const double half_dt = 0.5 * dt;

    for (uint64_t s = 0; s < steps; ++s) {
        p -= half_dt * std::sin(q);
        q += dt * p;
        p -= half_dt * std::sin(q);
        if ((s & 63ULL) == 0 || s + 1 == steps) {
            max_drift = cartesian::applicate::nan_max(max_drift, std::abs(pendulum_energy(q, p) - e0));
        }
    }

    const auto t1 = Clock::now();
    const double elapsed_ms = std::chrono::duration<double, std::milli>(t1 - t0).count();
    const double ef = pendulum_energy(q, p);
    const double final_drift = std::abs(ef - e0);
    max_drift = cartesian::applicate::nan_max(max_drift, final_drift);

    return IntegratorRun{
        .dt = dt,
        .steps = steps,
        .initial_energy = e0,
        .final_energy = ef,
        .max_energy_drift = max_drift,
        .final_energy_drift = final_drift,
        .elapsed_ms = elapsed_ms,
        .steps_per_sec = static_cast<double>(steps) / (elapsed_ms * 1e-3),
    };
}

IntegratorRun run_rk4(double q0, double p0, double dt, uint64_t steps) noexcept {
    const auto t0 = Clock::now();
    double q = q0;
    double p = p0;
    const double e0 = pendulum_energy(q, p);
    double max_drift = 0.0;
    const double half_dt = 0.5 * dt;
    const double dt6 = dt / 6.0;

    for (uint64_t s = 0; s < steps; ++s) {
        const double k1q = p;
        const double k1p = -std::sin(q);

        const double k2q = p + half_dt * k1p;
        const double k2p = -std::sin(q + half_dt * k1q);

        const double k3q = p + half_dt * k2p;
        const double k3p = -std::sin(q + half_dt * k2q);

        const double k4q = p + dt * k3p;
        const double k4p = -std::sin(q + dt * k3q);

        q += dt6 * (k1q + 2.0 * k2q + 2.0 * k3q + k4q);
        p += dt6 * (k1p + 2.0 * k2p + 2.0 * k3p + k4p);

        if ((s & 63ULL) == 0 || s + 1 == steps) {
            max_drift = cartesian::applicate::nan_max(max_drift, std::abs(pendulum_energy(q, p) - e0));
        }
    }

    const auto t1 = Clock::now();
    const double elapsed_ms = std::chrono::duration<double, std::milli>(t1 - t0).count();
    const double ef = pendulum_energy(q, p);
    const double final_drift = std::abs(ef - e0);
    max_drift = cartesian::applicate::nan_max(max_drift, final_drift);

    return IntegratorRun{
        .dt = dt,
        .steps = steps,
        .initial_energy = e0,
        .final_energy = ef,
        .max_energy_drift = max_drift,
        .final_energy_drift = final_drift,
        .elapsed_ms = elapsed_ms,
        .steps_per_sec = static_cast<double>(steps) / (elapsed_ms * 1e-3),
    };
}

IntegratorRun run_yoshida4_direct(double q0, double p0, double dt, uint64_t steps) noexcept {
    constexpr double cbrt2 = 1.2599210498948731647672106072782;
    constexpr double w1 = 1.0 / (2.0 - cbrt2);
    constexpr double w0 = -cbrt2 / (2.0 - cbrt2);
    constexpr double c[4] = {0.5 * w1, 0.5 * (w0 + w1), 0.5 * (w0 + w1), 0.5 * w1};
    constexpr double d[3] = {w1, w0, w1};

    const auto t0 = Clock::now();
    double q = q0;
    double p = p0;
    const double e0 = pendulum_energy(q, p);
    double max_drift = 0.0;

    for (uint64_t s = 0; s < steps; ++s) {
        q += c[0] * dt * p;
        p -= d[0] * dt * std::sin(q);
        q += c[1] * dt * p;
        p -= d[1] * dt * std::sin(q);
        q += c[2] * dt * p;
        p -= d[2] * dt * std::sin(q);
        q += c[3] * dt * p;

        if ((s & 63ULL) == 0 || s + 1 == steps) {
            max_drift = cartesian::applicate::nan_max(max_drift, std::abs(pendulum_energy(q, p) - e0));
        }
    }

    const auto t1 = Clock::now();
    const double elapsed_ms = std::chrono::duration<double, std::milli>(t1 - t0).count();
    const double ef = pendulum_energy(q, p);
    const double final_drift = std::abs(ef - e0);
    max_drift = cartesian::applicate::nan_max(max_drift, final_drift);

    return IntegratorRun{
        .dt = dt,
        .steps = steps,
        .initial_energy = e0,
        .final_energy = ef,
        .max_energy_drift = max_drift,
        .final_energy_drift = final_drift,
        .elapsed_ms = elapsed_ms,
        .steps_per_sec = static_cast<double>(steps) / (elapsed_ms * 1e-3),
    };
}

std::string json_num(double v) {
    if (!std::isfinite(v)) {
        return "null";
    }
    std::ostringstream oss;
    oss << std::setprecision(12) << v;
    return oss.str();
}

double compute_mean_order(const std::vector<IntegratorRun>& runs) {
    double sum = 0.0;
    int count = 0;
    for (size_t i = 0; i + 1 < runs.size(); ++i) {
        const double e_coarse = runs[i].max_energy_drift;
        const double e_fine = runs[i + 1].max_energy_drift;
        const double ratio_dt = runs[i].dt / runs[i + 1].dt;
        if (e_coarse > 1e-15 && e_fine > 1e-15 && ratio_dt > 1.0) {
            sum += std::log(e_coarse / e_fine) / std::log(ratio_dt);
            ++count;
        }
    }
    return (count > 0) ? (sum / static_cast<double>(count)) : 0.0;
}

} // namespace

int main(int argc, char** argv) {
    std::filesystem::path out_path = "benchmarks/results/cpp_physics_benchmarks.json";
    if (argc >= 2) {
        out_path = argv[1];
    }
    if (out_path.has_parent_path()) {
        std::filesystem::create_directories(out_path.parent_path());
    }

    // ------------------------------------------------------------------------
    // 1. Symplectic Integrator Convergence Ablation (Nonlinear Pendulum)
    // ------------------------------------------------------------------------
    constexpr double q0 = 1.5;
    constexpr double p0 = 0.25;
    constexpr uint64_t kPendulumSteps = 100000;
    constexpr std::array<double, 4> kDts = {0.04, 0.02, 0.01, 0.005};

    struct MethodBench {
        std::string name;
        int theoretical_order;
        bool symplectic;
        std::vector<IntegratorRun> runs;
        double empirical_order = 0.0;
    };

    std::vector<MethodBench> methods = {
        {"explicit_euler", 1, false, {}},
        {"stormer_verlet", 2, true, {}},
        {"rk4", 4, false, {}},
        {"yoshida4", 4, true, {}},
    };

    for (double dt : kDts) {
        methods[0].runs.push_back(run_explicit_euler(q0, p0, dt, kPendulumSteps));
        methods[1].runs.push_back(run_stormer_verlet(q0, p0, dt, kPendulumSteps));
        methods[2].runs.push_back(run_rk4(q0, p0, dt, kPendulumSteps));
        methods[3].runs.push_back(run_yoshida4_direct(q0, p0, dt, kPendulumSteps));
    }
    for (auto& m : methods) {
        m.empirical_order = compute_mean_order(m.runs);
    }

    // The rows above use the pendulum force hand-coded in this file, so that all four methods are timed on
    // equal terms. These orders come from the library integrators driven by tapes, at the same step sizes.
    double library_verlet_order = 0.0;
    double library_yoshida4_order = 0.0;

    // Also benchmark tape-VM-driven Yoshida-4 via cartesian::applicate::integrate_yoshida4
    double tape_y4_drift = 0.0;
    double tape_y4_steps_per_sec = 0.0;
    {
        const double t_consts[] = {0.5};
        const CartesianInstr t_instrs[] = {
            {OP_LOAD_INPUT, 0, 0, 0, 0, 0, 0},
            {OP_SQUARE, 0, 1, 0, 0, 0, 0},
            {OP_LOAD_CONST, 0, 2, 0, 0, 0, 0},
            {OP_MUL, 0, 3, 2, 1, 0, 0},
        };
        const CartesianTapeView T_tape{t_instrs, 4, t_consts, 1, 4, 3};

        const double v_consts[] = {1.0};
        const CartesianInstr v_instrs[] = {
            {OP_LOAD_INPUT, 0, 0, 0, 0, 0, 0},
            {OP_COS, 0, 1, 0, 0, 0, 0},
            {OP_LOAD_CONST, 0, 2, 0, 0, 0, 0},
            {OP_SUB, 0, 3, 2, 1, 0, 0},
        };
        const CartesianTapeView V_tape{v_instrs, 4, v_consts, 1, 4, 3};

        const auto t0 = Clock::now();
        const auto s = cartesian::applicate::integrate_yoshida4(T_tape, V_tape, q0, p0, 0.005, kPendulumSteps);
        const auto t1 = Clock::now();
        const double ms = std::chrono::duration<double, std::milli>(t1 - t0).count();
        tape_y4_drift = s.max_energy_drift;
        const auto library_order = [&](cartesian::applicate::SymplecticMethod method) {
            std::vector<IntegratorRun> runs;
            for (const double dt : kDts) {
                double q = q0;
                double p = p0;
                const auto r = cartesian::applicate::integrate_separable(T_tape, V_tape, method, {&q, 1}, {&p, 1}, dt, kPendulumSteps);
                runs.push_back({.dt = dt, .max_energy_drift = r.max_energy_drift});
            }
            return compute_mean_order(runs);
        };
        library_verlet_order = library_order(cartesian::applicate::SymplecticMethod::StormerVerlet);
        library_yoshida4_order = library_order(cartesian::applicate::SymplecticMethod::Yoshida4);
        tape_y4_steps_per_sec = static_cast<double>(kPendulumSteps) / (ms * 1e-3);
    }

    // ------------------------------------------------------------------------
    // 2. 2D Klein-Gordon & Wave PDE Benchmark
    // ------------------------------------------------------------------------
    using namespace cartesian::applicate;
    Wave2DConfig kg_cfg{
        .nx = 64,
        .ny = 64,
        .lx = 2.0 * std::numbers::pi,
        .ly = 2.0 * std::numbers::pi,
        .wave_speed = 1.25,
        .mass = 0.75,
        .nonlinearity = 0.0,
        .bc = BoundaryCondition2D::Periodic,
    };
    Wave2DSolver kg(kg_cfg);
    kg.init_standing_mode(2, 1, 1.0);
    const double kg_dt = 0.4 * kg.max_stable_dt();
    constexpr uint64_t kg_steps = 800;
    const auto kg_t0 = Clock::now();
    const auto kg_res = kg.evolve(kg_dt, kg_steps);
    const auto kg_t1 = Clock::now();
    const double kg_ms = std::chrono::duration<double, std::milli>(kg_t1 - kg_t0).count();
    const double kg_kx = 2.0 * std::numbers::pi * 2.0 / kg_cfg.lx;
    const double kg_ky = 2.0 * std::numbers::pi * 1.0 / kg_cfg.ly;
    const double kg_omega_num = Wave2DSolver::discrete_dispersion_omega(
        kg_kx, kg_ky, kg.dx(), kg.dy(), kg_dt, kg_cfg.wave_speed, kg_cfg.mass);
    const double kg_omega_exact = Wave2DSolver::continuum_dispersion_omega(
        kg_kx, kg_ky, kg_cfg.wave_speed, kg_cfg.mass);
    double kg_max_mode_err = 0.0;
    const double kg_cos_wt = std::cos(kg_omega_num * kg_res.final_time);
    for (size_t j = 0; j < kg.ny(); ++j) {
        const double y = static_cast<double>(j) * kg.dy();
        for (size_t i = 0; i < kg.nx(); ++i) {
            const double x = static_cast<double>(i) * kg.dx();
            kg_max_mode_err = cartesian::applicate::nan_max(
                kg_max_mode_err,
                std::abs(kg.u(i, j) - std::cos(kg_kx * x) * std::cos(kg_ky * y) * kg_cos_wt));
        }
    }

    // Nonlinear phi^4 Klein-Gordon
    Wave2DConfig nlkg_cfg{
        .nx = 48,
        .ny = 48,
        .lx = 4.0,
        .ly = 4.0,
        .wave_speed = 1.0,
        .mass = 1.2,
        .nonlinearity = 2.0,
        .bc = BoundaryCondition2D::Periodic,
    };
    Wave2DSolver nlkg(nlkg_cfg);
    nlkg.init_gaussian_pulse(2.0, 2.0, 0.45, 0.8);
    const auto nlkg_t0 = Clock::now();
    const auto nlkg_res = nlkg.evolve(0.25 * nlkg.max_stable_dt(), 500);
    const auto nlkg_t1 = Clock::now();
    const double nlkg_ms = std::chrono::duration<double, std::milli>(nlkg_t1 - nlkg_t0).count();

    // ------------------------------------------------------------------------
    // 3. Unitary Quantum Split-Step Fourier Method (SSFM)
    // ------------------------------------------------------------------------
    const double qm_consts[] = {0.5};
    const CartesianInstr qm_instrs[] = {
        {OP_LOAD_INPUT, 0, 0, 0, 0, 0, 0},
        {OP_SQUARE, 0, 1, 0, 0, 0, 0},
        {OP_LOAD_CONST, 0, 2, 0, 0, 0, 0},
        {OP_MUL, 0, 3, 2, 1, 0, 0},
    };
    const CartesianTapeView qm_pot{qm_instrs, 4, qm_consts, 1, 4, 3};
    QuantumSplitStep1D qm(256, -10.0, 10.0, qm_pot);
    qm.init_gaussian_wavepacket(-1.5, 0.8, 2.0);
    constexpr int qm_steps = 1000;
    const auto qm_t0 = Clock::now();
    for (int i = 0; i < qm_steps; ++i) {
        qm.step(0.01);
    }
    const auto qm_t1 = Clock::now();
    const double qm_ms = std::chrono::duration<double, std::milli>(qm_t1 - qm_t0).count();
    const double qm_norm = qm.probability_norm();

    // ------------------------------------------------------------------------
    // 4. Schwarzschild General Relativity Geodesic Benchmarks
    // ------------------------------------------------------------------------
    using namespace cartesian::spissitude;
    const SchwarzschildMetric bh{.mass = 1.0};

    const auto gr_peri_t0 = Clock::now();
    const auto gr_weak = measure_perihelion_precession(bh, 200.0, 300.0, 0.5, 100000);
    const auto gr_peri_t1 = Clock::now();
    const double gr_peri_ms = std::chrono::duration<double, std::milli>(gr_peri_t1 - gr_peri_t0).count();

    const auto gr_strong = measure_perihelion_precession(bh, 14.0, 28.0, 0.02, 50000);

    const auto gr_ph = integrate_geodesic_rk4(bh, make_photon_sphere_null(bh, 1.0), GeodesicKind::Null, 0.005, 1000);

    const auto gr_bend_t0 = Clock::now();
    const auto gr_bend = measure_light_deflection(bh, 4000.0, 80.0, 0.1, 200000);
    const auto gr_bend_t1 = Clock::now();
    const double gr_bend_ms = std::chrono::duration<double, std::milli>(gr_bend_t1 - gr_bend_t0).count();

    const double b_crit = bh.critical_impact_parameter();
    const auto gr_plunge = measure_light_deflection(bh, 40.0, 0.95 * b_crit, 0.02, 20000);
    const auto gr_escape = measure_light_deflection(bh, 40.0, 1.05 * b_crit, 0.02, 20000);

    // ------------------------------------------------------------------------
    // 5. Hénon-Heiles: finite-time Lyapunov exponents from the full tangent map
    // ------------------------------------------------------------------------
    struct ChaosRow {
        const char* name;
        LyapunovSummary section; // energy and Poincaré crossings over T = 1000
        LyapunovConvergence lyapunov;
        double elapsed_ms = 0.0; // of lyapunov_convergence
    };
    const std::vector<double> hh_times{100.0, 300.0, 1000.0, 3000.0, 10000.0};
    constexpr double hh_dt = 0.01;
    constexpr size_t hh_blocks = 30;
    const auto run_chaos = [&](const char* name, double energy, double y0, double py0) {
        const HenonHeilesState start = make_henon_heiles_state(energy, y0, py0);
        ChaosRow row{.name = name, .section = estimate_henon_heiles_lyapunov(start, hh_dt, 100000, 100), .lyapunov = {}};
        const auto t0 = Clock::now();
        row.lyapunov = lyapunov_convergence(start, hh_dt, hh_times, hh_blocks);
        row.elapsed_ms = std::chrono::duration<double, std::milli>(Clock::now() - t0).count();
        return row;
    };
    const std::array<ChaosRow, 2> hh_rows{
        run_chaos("regular_E_1_12", 1.0 / 12.0, 0.1, 0.0),
        run_chaos("chaotic_E_1_6", 1.0 / 6.0, -0.1, 0.1),
    };

    // ------------------------------------------------------------------------
    // 6. Axis 6 Native C++23 Implicate-RT Latency & Grammar Validity
    // ------------------------------------------------------------------------
    using namespace cartesian::implicate;
    const CtsnConfig rt_cfg{
        .version = 1,
        .vocab_size = GrammarTokenizer::kVocabSize,
        .d_model = 64,
        .n_heads = 4,
        .enc_layers = 2,
        .dec_layers = 2,
        .d_ff = 256,
        .max_seq_len = 64,
        .num_tensors = 0,
    };
    const auto rt = CartesiaNetRuntime::create_seeded(rt_cfg, 2026, 2, 8);
    std::mt19937 rng(42);
    std::uniform_real_distribution<float> dist(-5.0f, 5.0f);
    constexpr int kRtTrials = 20;
    int rt_valid = 0;
    double rt_total_ms = 0.0;
    size_t rt_total_tokens = 0;
    for (int trial = 0; trial < kRtTrials; ++trial) {
        std::vector<float> pts(32 * 2);
        for (float& v : pts) v = dist(rng);
        const auto dec = rt.greedy_decode(pts, 32, GrammarTokenizer::kTaskDataReg, 24);
        if (dec.valid_ast) ++rt_valid;
        rt_total_ms += dec.elapsed_ms;
        rt_total_tokens += (dec.token_ids.size() > 2) ? (dec.token_ids.size() - 2) : 0;
    }

    // ------------------------------------------------------------------------
    // 7. 2D TMz Maxwell Yee-FDTD Electromagnetic Cavity & Periodic Benchmarks
    // ------------------------------------------------------------------------
    Maxwell2DConfig mx_pec_cfg{
        .nx = 64,
        .ny = 64,
        .lx = 1.0,
        .ly = 1.0,
        .epsilon = 1.0,
        .mu = 1.0,
        .bc = MaxwellBC2D::PEC,
    };
    MaxwellYee2D mx_cav(mx_pec_cfg);
    mx_cav.init_tm_mode(1, 1, 1.0);
    const double mx_dt = 0.5 * mx_cav.max_stable_dt();
    constexpr uint64_t mx_steps = 800;
    const auto mx_t0 = Clock::now();
    const auto mx_res = mx_cav.evolve(mx_dt, mx_steps);
    const auto mx_t1 = Clock::now();
    const double mx_ms = std::chrono::duration<double, std::milli>(mx_t1 - mx_t0).count();
    const double mx_kx = std::numbers::pi / mx_pec_cfg.lx;
    const double mx_ky = std::numbers::pi / mx_pec_cfg.ly;
    const double mx_omega_num = MaxwellYee2D::discrete_yee_omega(
        mx_kx, mx_ky, mx_cav.dx(), mx_cav.dy(), mx_dt, mx_cav.wave_speed());
    const double mx_omega_exact = MaxwellYee2D::continuum_omega(mx_kx, mx_ky, mx_cav.wave_speed());
    double mx_max_mode_err = 0.0;
    const double mx_cos_wt = std::cos(mx_omega_num * mx_res.final_time);
    for (size_t j = 0; j < mx_cav.ez_ny(); ++j) {
        const double y = static_cast<double>(j) * mx_cav.dy();
        for (size_t i = 0; i < mx_cav.ez_nx(); ++i) {
            const double x = static_cast<double>(i) * mx_cav.dx();
            mx_max_mode_err = cartesian::applicate::nan_max(
                mx_max_mode_err,
                std::abs(mx_cav.ez(i, j) - std::sin(mx_kx * x) * std::sin(mx_ky * y) * mx_cos_wt));
        }
    }

    Maxwell2DConfig mx_per_cfg{
        .nx = 48,
        .ny = 48,
        .lx = 2.0,
        .ly = 2.0,
        .epsilon = 1.5,
        .mu = 0.8,
        .bc = MaxwellBC2D::Periodic,
    };
    MaxwellYee2D mx_per(mx_per_cfg);
    mx_per.init_gaussian_ez(1.0, 1.0, 0.2, 1.0);
    const auto mx_per_t0 = Clock::now();
    const auto mx_per_res = mx_per.evolve(0.45 * mx_per.max_stable_dt(), 400);
    const auto mx_per_t1 = Clock::now();
    const double mx_per_ms = std::chrono::duration<double, std::milli>(mx_per_t1 - mx_per_t0).count();

    // ------------------------------------------------------------------------
    // 8. Equatorial Kerr Rotating Black Hole Geodesic Benchmarks
    // ------------------------------------------------------------------------
    const KerrMetric kerr_ext{.mass = 1.0, .spin = 0.998};
    const KerrMetric kerr_09{.mass = 1.0, .spin = 0.9};
    const auto kerr_pro_4 = trace_kerr_null_geodesic(kerr_09, 40.0, +4.0, 0.005, 50000);
    const auto kerr_ret_4 = trace_kerr_null_geodesic(kerr_09, 40.0, -4.0, 0.005, 50000);

    const double kerr_b_wf = 200.0;
    const auto kerr_lt_t0 = Clock::now();
    const auto kerr_pro_wf = trace_kerr_null_geodesic(kerr_09, 10000.0, +kerr_b_wf, 0.25, 200000);
    const auto kerr_ret_wf = trace_kerr_null_geodesic(kerr_09, 10000.0, -kerr_b_wf, 0.25, 200000);
    const auto kerr_lt_t1 = Clock::now();
    const double kerr_lt_ms = std::chrono::duration<double, std::milli>(kerr_lt_t1 - kerr_lt_t0).count();
    const double kerr_lt_meas = 0.5 * (kerr_ret_wf.measured_deflection_rad - kerr_pro_wf.measured_deflection_rad);
    const double kerr_lt_lead = (4.0 * kerr_09.spin * kerr_09.mass) / (kerr_b_wf * kerr_b_wf);
    const double kerr_lt_3pn = kerr_lt_lead +
        (10.0 * std::numbers::pi * kerr_09.spin * kerr_09.mass * kerr_09.mass) / (kerr_b_wf * kerr_b_wf * kerr_b_wf);

    // ------------------------------------------------------------------------
    // 9. 3D Implicit Surface Marching Tetrahedra Benchmarks (Sphere & Torus)
    // ------------------------------------------------------------------------
    auto check_manifold = [](const ImplicitMesh3D& mesh) {
        std::unordered_map<uint64_t, int> edges;
        for (const auto& t : mesh.triangles) {
            const uint32_t idx[3] = {t.i0, t.i1, t.i2};
            for (int e = 0; e < 3; ++e) {
                const uint32_t a = idx[e];
                const uint32_t b = idx[(e + 1) % 3];
                const uint64_t key = (static_cast<uint64_t>(std::min(a, b)) << 32) | std::max(a, b);
                ++edges[key];
            }
        }
        bool watertight = true;
        for (const auto& [k, c] : edges) {
            (void)k;
            if (c != 2) watertight = false;
        }
        const int64_t chi = static_cast<int64_t>(mesh.vertices.size()) -
                            static_cast<int64_t>(edges.size()) +
                            static_cast<int64_t>(mesh.triangles.size());
        return std::pair<int64_t, bool>{chi, watertight};
    };

    const double sp_consts[] = {1.0};
    const CartesianInstr sp_instrs[] = {
        {OP_LOAD_INPUT, 0, 0, 0, 0, 0, 0},
        {OP_LOAD_INPUT, 0, 1, 0, 0, 1, 0},
        {OP_LOAD_INPUT, 0, 2, 0, 0, 2, 0},
        {OP_SQUARE,     0, 3, 0, 0, 0, 0},
        {OP_SQUARE,     0, 4, 1, 0, 0, 0},
        {OP_SQUARE,     0, 5, 2, 0, 0, 0},
        {OP_ADD,        0, 6, 3, 4, 0, 0},
        {OP_ADD,        0, 7, 6, 5, 0, 0},
        {OP_LOAD_CONST, 0, 8, 0, 0, 0, 0},
        {OP_SUB,        0, 9, 7, 8, 0, 0},
    };
    const CartesianTapeView sp_tape{sp_instrs, 10, sp_consts, 1, 10, 9};
    const MeshExtractConfig sp_cfg{
        .x_min = -1.5, .x_max = 1.5, .y_min = -1.5, .y_max = 1.5, .z_min = -1.5, .z_max = 1.5,
        .nx = 32, .ny = 32, .nz = 32, .isovalue = 0.0, .edge_refine_iters = 4,
    };
    const auto sp_t0 = Clock::now();
    const ImplicitMesh3D sp_mesh = extract_marching_tetrahedra(sp_tape, sp_cfg);
    const auto sp_t1 = Clock::now();
    const double sp_ms = std::chrono::duration<double, std::milli>(sp_t1 - sp_t0).count();
    const auto [sp_chi, sp_wt] = check_manifold(sp_mesh);
    double sp_max_f = 0.0;
    double sp_min_ndot = 1.0;
    for (size_t i = 0; i < sp_mesh.vertices.size(); ++i) {
        const auto& v = sp_mesh.vertices[i];
        const auto& n = sp_mesh.normals[i];
        const double in[3] = {v.x, v.y, v.z};
        sp_max_f = cartesian::applicate::nan_max(sp_max_f, std::abs(eval_scalar(sp_tape, in)));
        const double r = std::sqrt(v.x * v.x + v.y * v.y + v.z * v.z);
        sp_min_ndot = std::min(sp_min_ndot, (n.x * v.x + n.y * v.y + n.z * v.z) / r);
    }
    const double sp_area = sp_mesh.surface_area();
    const double sp_vol = sp_mesh.signed_volume();

    const double tor_consts[] = {2.0, 0.25};
    const CartesianInstr tor_instrs[] = {
        {OP_LOAD_INPUT, 0,  0, 0, 0, 0, 0},
        {OP_LOAD_INPUT, 0,  1, 0, 0, 1, 0},
        {OP_LOAD_INPUT, 0,  2, 0, 0, 2, 0},
        {OP_SQUARE,     0,  3, 0, 0, 0, 0},
        {OP_SQUARE,     0,  4, 1, 0, 0, 0},
        {OP_ADD,        0,  5, 3, 4, 0, 0},
        {OP_SQRT,       0,  6, 5, 0, 0, 0},
        {OP_LOAD_CONST, 0,  7, 0, 0, 0, 0},
        {OP_SUB,        0,  8, 6, 7, 0, 0},
        {OP_SQUARE,     0,  9, 8, 0, 0, 0},
        {OP_SQUARE,     0, 10, 2, 0, 0, 0},
        {OP_ADD,        0, 11, 9, 10, 0, 0},
        {OP_LOAD_CONST, 0, 12, 0, 0, 1, 0},
        {OP_SUB,        0, 13, 11, 12, 0, 0},
    };
    const CartesianTapeView tor_tape{tor_instrs, 14, tor_consts, 2, 14, 13};
    const MeshExtractConfig tor_cfg{
        .x_min = -2.8, .x_max = 2.8, .y_min = -2.8, .y_max = 2.8, .z_min = -0.8, .z_max = 0.8,
        .nx = 40, .ny = 40, .nz = 16, .isovalue = 0.0, .edge_refine_iters = 4,
    };
    const auto tor_t0 = Clock::now();
    const ImplicitMesh3D tor_mesh = extract_marching_tetrahedra(tor_tape, tor_cfg);
    const auto tor_t1 = Clock::now();
    const double tor_ms = std::chrono::duration<double, std::milli>(tor_t1 - tor_t0).count();
    const auto [tor_chi, tor_wt] = check_manifold(tor_mesh);
    double tor_max_f = 0.0;
    double tor_min_ndot = 1.0;
    for (size_t i = 0; i < tor_mesh.vertices.size(); ++i) {
        const auto& v = tor_mesh.vertices[i];
        const auto& n = tor_mesh.normals[i];
        const double in[3] = {v.x, v.y, v.z};
        tor_max_f = cartesian::applicate::nan_max(tor_max_f, std::abs(eval_scalar(tor_tape, in)));
        const double rho = std::sqrt(v.x * v.x + v.y * v.y);
        const double ex = (rho - 2.0) * (v.x / rho);
        const double ey = (rho - 2.0) * (v.y / rho);
        const double ez = v.z;
        const double elen = std::sqrt(ex * ex + ey * ey + ez * ez);
        tor_min_ndot = std::min(tor_min_ndot, (n.x * ex + n.y * ey + n.z * ez) / elen);
    }
    const double tor_area = tor_mesh.surface_area();
    const double tor_vol = tor_mesh.signed_volume();

    // ------------------------------------------------------------------------
    // Serialize JSON
    // ------------------------------------------------------------------------
    std::ofstream out(out_path, std::ios::trunc);
    if (!out) {
        std::cerr << "Failed to open output JSON path: " << out_path << "\n";
        return 1;
    }

    out << "{\n";
    out << "  \"benchmark_suite\": \"cartesian_cpp23_physics_and_implicate_rt\",\n";
    out << "  \"symplectic_ablation\": {\n";
    out << "    \"system\": \"nonlinear_pendulum\",\n";
    out << "    \"hamiltonian\": \"0.5 * p^2 + (1 - cos(q))\",\n";
    out << "    \"q0\": " << json_num(q0) << ",\n";
    out << "    \"p0\": " << json_num(p0) << ",\n";
    out << "    \"steps\": " << kPendulumSteps << ",\n";
    out << "    \"note\": \"Fixed step count, so the simulated time is steps * dt and differs between rows\",\n";
    out << "    \"library_empirical_orders\": {\"stormer_verlet\": " << json_num(library_verlet_order)
        << ", \"yoshida4\": " << json_num(library_yoshida4_order) << "},\n";
    out << "    \"tape_vm_yoshida4_dt005\": {\n";
    out << "      \"dt\": 0.005,\n";
    out << "      \"max_energy_drift\": " << json_num(tape_y4_drift) << ",\n";
    out << "      \"steps_per_sec\": " << json_num(tape_y4_steps_per_sec) << "\n";
    out << "    },\n";
    out << "    \"methods\": [\n";
    for (size_t mi = 0; mi < methods.size(); ++mi) {
        const auto& m = methods[mi];
        out << "      {\n";
        out << "        \"name\": \"" << m.name << "\",\n";
        out << "        \"theoretical_order\": " << m.theoretical_order << ",\n";
        out << "        \"symplectic\": " << (m.symplectic ? "true" : "false") << ",\n";
        out << "        \"empirical_convergence_order\": " << json_num(m.empirical_order) << ",\n";
        out << "        \"runs\": [\n";
        for (size_t ri = 0; ri < m.runs.size(); ++ri) {
            const auto& r = m.runs[ri];
            out << "          {\n";
            out << "            \"dt\": " << json_num(r.dt) << ",\n";
            out << "            \"steps\": " << r.steps << ",\n";
            out << "            \"initial_energy\": " << json_num(r.initial_energy) << ",\n";
            out << "            \"final_energy\": " << json_num(r.final_energy) << ",\n";
            out << "            \"max_energy_drift\": " << json_num(r.max_energy_drift) << ",\n";
            out << "            \"final_energy_drift\": " << json_num(r.final_energy_drift) << ",\n";
            out << "            \"elapsed_ms\": " << json_num(r.elapsed_ms) << ",\n";
            out << "            \"steps_per_sec\": " << json_num(r.steps_per_sec) << "\n";
            out << "          }" << (ri + 1 < m.runs.size() ? "," : "") << "\n";
        }
        out << "        ]\n";
        out << "      }" << (mi + 1 < methods.size() ? "," : "") << "\n";
    }
    out << "    ]\n";
    out << "  },\n";

    out << "  \"pde_wave2d_klein_gordon\": {\n";
    out << "    \"linear_periodic\": {\n";
    out << "      \"grid\": \"64x64\",\n";
    out << "      \"steps\": " << kg_steps << ",\n";
    out << "      \"cfl_number\": " << json_num(kg_res.cfl_number) << ",\n";
    out << "      \"initial_energy\": " << json_num(kg_res.initial_energy) << ",\n";
    out << "      \"rel_phys_energy_drift\": " << json_num(kg_res.max_energy_drift / kg_res.initial_energy) << ",\n";
    out << "      \"rel_shadow_energy_drift\": " << json_num(kg_res.max_shadow_energy_drift / kg_res.initial_shadow_energy) << ",\n";
    out << "      \"omega_num\": " << json_num(kg_omega_num) << ",\n";
    out << "      \"omega_exact\": " << json_num(kg_omega_exact) << ",\n";
    out << "      \"rel_dispersion_error\": " << json_num(std::abs(kg_omega_num - kg_omega_exact) / kg_omega_exact) << ",\n";
    out << "      \"max_mode_error\": " << json_num(kg_max_mode_err) << ",\n";
    out << "      \"elapsed_ms\": " << json_num(kg_ms) << ",\n";
    out << "      \"cell_updates_per_sec\": " << json_num(static_cast<double>(kg_cfg.nx * kg_cfg.ny * kg_steps) / (kg_ms * 1e-3)) << "\n";
    out << "    },\n";
    out << "    \"nonlinear_phi4_periodic\": {\n";
    out << "      \"grid\": \"48x48\",\n";
    out << "      \"steps\": 500,\n";
    out << "      \"initial_energy\": " << json_num(nlkg_res.initial_energy) << ",\n";
    out << "      \"final_energy\": " << json_num(nlkg_res.final_energy) << ",\n";
    out << "      \"rel_phys_energy_drift\": " << json_num(nlkg_res.max_energy_drift / nlkg_res.initial_energy) << ",\n";
    out << "      \"elapsed_ms\": " << json_num(nlkg_ms) << "\n";
    out << "    }\n";
    out << "  },\n";

    out << "  \"quantum_ssfm_1d\": {\n";
    out << "    \"grid_points\": 256,\n";
    out << "    \"steps\": " << qm_steps << ",\n";
    out << "    \"dt\": 0.01,\n";
    out << "    \"probability_norm\": " << json_num(qm_norm) << ",\n";
    out << "    \"norm_drift\": " << json_num(std::abs(qm_norm - 1.0)) << ",\n";
    out << "    \"elapsed_ms\": " << json_num(qm_ms) << ",\n";
    out << "    \"steps_per_sec\": " << json_num(static_cast<double>(qm_steps) / (qm_ms * 1e-3)) << "\n";
    out << "  },\n";

    // rel_error_vs_exact is the error of the integrator; gap_vs_* is the truncation error of the expansion.
    const auto rel = [](double a, double b) { return std::abs(a - b) / std::abs(b); };
    const double weak_exact = exact_perihelion_precession(bh, 200.0, 300.0);
    const double strong_exact = exact_perihelion_precession(bh, 14.0, 28.0);
    const double bend_exact = exact_light_deflection(bh, 4000.0, 80.0);

    out << "  \"schwarzschild_gr_geodesics\": {\n";
    out << "    \"perihelion_weak_field\": {\n";
    out << "      \"r_perihelion_M\": 200.0,\n";
    out << "      \"r_aphelion_M\": 300.0,\n";
    out << "      \"measured_precession_rad\": " << json_num(gr_weak.measured_precession_rad) << ",\n";
    out << "      \"exact_precession_rad\": " << json_num(weak_exact) << ",\n";
    out << "      \"rel_error_vs_exact\": " << json_num(rel(gr_weak.measured_precession_rad, weak_exact)) << ",\n";
    out << "      \"einstein_1pn_rad\": " << json_num(gr_weak.einstein_approx_rad) << ",\n";
    out << "      \"gap_vs_1pn\": " << json_num(rel(gr_weak.measured_precession_rad, gr_weak.einstein_approx_rad)) << ",\n";
    out << "      \"max_4vel_norm_drift\": " << json_num(gr_weak.max_norm_drift) << ",\n";
    out << "      \"max_energy_drift\": " << json_num(gr_weak.max_energy_drift) << ",\n";
    out << "      \"max_angular_momentum_drift\": " << json_num(gr_weak.max_angular_momentum_drift) << ",\n";
    out << "      \"elapsed_ms\": " << json_num(gr_peri_ms) << "\n";
    out << "    },\n";
    out << "    \"perihelion_strong_field\": {\n";
    out << "      \"r_perihelion_M\": 14.0,\n";
    out << "      \"r_aphelion_M\": 28.0,\n";
    out << "      \"measured_precession_rad\": " << json_num(gr_strong.measured_precession_rad) << ",\n";
    out << "      \"exact_precession_rad\": " << json_num(strong_exact) << ",\n";
    out << "      \"rel_error_vs_exact\": " << json_num(rel(gr_strong.measured_precession_rad, strong_exact)) << ",\n";
    out << "      \"einstein_1pn_rad\": " << json_num(gr_strong.einstein_approx_rad) << ",\n";
    out << "      \"gap_vs_1pn\": " << json_num(rel(gr_strong.measured_precession_rad, gr_strong.einstein_approx_rad)) << ",\n";
    out << "      \"max_4vel_norm_drift\": " << json_num(gr_strong.max_norm_drift) << "\n";
    out << "    },\n";
    out << "    \"photon_sphere_r3M\": {\n";
    out << "      \"radius_M\": 3.0,\n";
    out << "      \"swept_phi_rad\": " << json_num(gr_ph.total_dphi) << ",\n";
    out << "      \"max_radius_drift\": " << json_num(cartesian::applicate::nan_max(std::abs(gr_ph.min_r - 3.0), std::abs(gr_ph.max_r - 3.0))) << ",\n";
    out << "      \"max_null_norm_drift\": " << json_num(gr_ph.max_norm_drift) << "\n";
    out << "    },\n";
    out << "    \"light_deflection_b80M\": {\n";
    out << "      \"impact_parameter_M\": 80.0,\n";
    out << "      \"measured_deflection_rad\": " << json_num(gr_bend.measured_deflection_rad) << ",\n";
    out << "      \"exact_deflection_rad\": " << json_num(bend_exact) << ",\n";
    out << "      \"rel_error_vs_exact\": " << json_num(rel(gr_bend.measured_deflection_rad, bend_exact)) << ",\n";
    out << "      \"einstein_4M_over_b_rad\": " << json_num(gr_bend.einstein_approx_rad) << ",\n";
    out << "      \"post_newtonian_2pn_rad\": " << json_num(gr_bend.post_newtonian_rad) << ",\n";
    out << "      \"gap_vs_1pn\": " << json_num(rel(gr_bend.measured_deflection_rad, gr_bend.einstein_approx_rad)) << ",\n";
    out << "      \"gap_vs_2pn\": " << json_num(rel(gr_bend.measured_deflection_rad, gr_bend.post_newtonian_rad)) << ",\n";
    out << "      \"closest_approach_M\": " << json_num(gr_bend.closest_approach_r) << ",\n";
    out << "      \"max_null_norm_drift\": " << json_num(gr_bend.max_norm_drift) << ",\n";
    out << "      \"max_energy_drift\": " << json_num(gr_bend.max_energy_drift) << ",\n";
    out << "      \"max_angular_momentum_drift\": " << json_num(gr_bend.max_angular_momentum_drift) << ",\n";
    out << "      \"elapsed_ms\": " << json_num(gr_bend_ms) << "\n";
    out << "    },\n";
    out << "    \"capture_boundary\": {\n";
    out << "      \"b_crit_M\": " << json_num(b_crit) << ",\n";
    out << "      \"subcritical_095_captured\": " << (gr_plunge.captured_by_horizon ? "true" : "false") << ",\n";
    out << "      \"supercritical_105_escaped\": " << (gr_escape.escaped_to_r_start ? "true" : "false") << ",\n";
    out << "      \"supercritical_105_deflection_rad\": " << json_num(gr_escape.measured_deflection_rad) << "\n";
    out << "    }\n";
    out << "  },\n";

    out << "  \"chaos_henon_heiles\": {\n";
    out << "    \"definition\": \"lambda_T = ln(Frobenius norm of the tangent map over time T) / T\",\n";
    out << "    \"dt\": " << json_num(hh_dt) << ",\n";
    for (size_t i = 0; i < hh_rows.size(); ++i) {
        const ChaosRow& row = hh_rows[i];
        const LyapunovConvergence& ly = row.lyapunov;
        const auto list = [&](auto field) {
            for (size_t k = 0; k < ly.checkpoints.size(); ++k) out << (k ? ", " : "") << json_num(field(ly.checkpoints[k]));
        };
        out << "    \"" << row.name << "\": {\n";
        out << "      \"energy\": " << json_num(row.section.initial_energy) << ",\n";
        out << "      \"T\": [";
        list([](const LyapunovCheckpoint& c) { return c.time; });
        out << "],\n      \"lambda_T\": [";
        list([](const LyapunovCheckpoint& c) { return c.lambda; });
        out << "],\n";
        out << "      \"block_mean\": " << json_num(ly.block_mean) << ",\n";
        out << "      \"block_standard_error\": " << json_num(ly.block_standard_error) << ",\n";
        out << "      \"blocks\": " << ly.blocks_used << ",\n";
        out << "      \"max_energy_drift\": " << json_num(ly.max_energy_drift) << ",\n";
        out << "      \"poincare_section_time\": " << json_num(row.section.total_time) << ",\n";
        out << "      \"poincare_crossings\": " << row.section.poincare_crossings << ",\n";
        out << "      \"elapsed_ms\": " << json_num(row.elapsed_ms) << ",\n";
        out << "      \"steps_per_sec\": " << json_num(hh_times.back() / hh_dt / (row.elapsed_ms * 1e-3)) << "\n";
        out << "    }" << (i + 1 < hh_rows.size() ? "," : "") << "\n";
    }
    out << "  },\n";

    out << "  \"implicate_rt_native_cpp23\": {\n";
    out << "    \"d_model\": " << rt_cfg.d_model << ",\n";
    out << "    \"n_heads\": " << rt_cfg.n_heads << ",\n";
    out << "    \"enc_layers\": " << rt_cfg.enc_layers << ",\n";
    out << "    \"dec_layers\": " << rt_cfg.dec_layers << ",\n";
    out << "    \"d_ff\": " << rt_cfg.d_ff << ",\n";
    out << "    \"num_tensors\": " << rt.num_tensors() << ",\n";
    out << "    \"trials\": " << kRtTrials << ",\n";
    out << "    \"valid_ast_count\": " << rt_valid << ",\n";
    out << "    \"syntax_validity_rate\": " << json_num(static_cast<double>(rt_valid) / static_cast<double>(kRtTrials)) << ",\n";
    out << "    \"mean_ms_per_sample\": " << json_num(rt_total_ms / static_cast<double>(kRtTrials)) << ",\n";
    out << "    \"mean_ms_per_token\": " << json_num((rt_total_tokens > 0) ? (rt_total_ms / static_cast<double>(rt_total_tokens)) : 0.0) << "\n";
    out << "  },\n";

    out << "  \"maxwell_yee_2d\": {\n";
    out << "    \"pec_cavity_tm11\": {\n";
    out << "      \"grid\": \"64x64\",\n";
    out << "      \"steps\": " << mx_steps << ",\n";
    out << "      \"courant_number\": " << json_num(mx_res.courant_number) << ",\n";
    out << "      \"initial_energy\": " << json_num(mx_res.initial_energy) << ",\n";
    out << "      \"rel_phys_energy_drift\": " << json_num(mx_res.max_energy_drift / mx_res.initial_energy) << ",\n";
    out << "      \"rel_shadow_energy_drift\": " << json_num(mx_res.max_shadow_energy_drift / mx_res.initial_shadow_energy) << ",\n";
    out << "      \"omega_num\": " << json_num(mx_omega_num) << ",\n";
    out << "      \"omega_exact\": " << json_num(mx_omega_exact) << ",\n";
    out << "      \"rel_freq_err\": " << json_num(std::abs(mx_omega_num - mx_omega_exact) / mx_omega_exact) << ",\n";
    out << "      \"max_mode_err\": " << json_num(mx_max_mode_err) << ",\n";
    out << "      \"elapsed_ms\": " << json_num(mx_ms) << ",\n";
    out << "      \"cell_updates_per_sec\": " << json_num(static_cast<double>(mx_pec_cfg.nx * mx_pec_cfg.ny * mx_steps) / (mx_ms * 1e-3)) << "\n";
    out << "    },\n";
    out << "    \"periodic_pulse\": {\n";
    out << "      \"grid\": \"48x48\",\n";
    out << "      \"steps\": 400,\n";
    out << "      \"rel_shadow_energy_drift\": " << json_num(mx_per_res.max_shadow_energy_drift / mx_per_res.initial_shadow_energy) << ",\n";
    out << "      \"elapsed_ms\": " << json_num(mx_per_ms) << "\n";
    out << "    }\n";
    out << "  },\n";

    out << "  \"kerr_geodesics\": {\n";
    out << "    \"extremal_a0998M\": {\n";
    out << "      \"spin_a_over_M\": 0.998,\n";
    out << "      \"r_horizon_M\": " << json_num(kerr_ext.event_horizon_radius()) << ",\n";
    out << "      \"r_ph_prograde_M\": " << json_num(kerr_ext.prograde_photon_radius()) << ",\n";
    out << "      \"r_ph_retrograde_M\": " << json_num(kerr_ext.retrograde_photon_radius()) << ",\n";
    out << "      \"r_isco_prograde_M\": " << json_num(kerr_ext.isco_radius(true)) << ",\n";
    out << "      \"r_isco_retrograde_M\": " << json_num(kerr_ext.isco_radius(false)) << "\n";
    out << "    },\n";
    out << "    \"frame_dragging_a09M_b4M\": {\n";
    out << "      \"spin_a_over_M\": 0.9,\n";
    out << "      \"b_crit_prograde_M\": " << json_num(kerr_09.prograde_critical_impact_parameter()) << ",\n";
    out << "      \"b_crit_retrograde_M\": " << json_num(kerr_09.retrograde_critical_impact_parameter()) << ",\n";
    out << "      \"prograde_b4_escaped\": " << (kerr_pro_4.escaped_to_r_start ? "true" : "false") << ",\n";
    out << "      \"prograde_b4_deflection_rad\": " << json_num(kerr_pro_4.measured_deflection_rad) << ",\n";
    out << "      \"prograde_b4_null_norm_drift\": " << json_num(kerr_pro_4.max_null_norm_drift) << ",\n";
    out << "      \"retrograde_b4_captured\": " << (kerr_ret_4.captured_by_horizon ? "true" : "false") << "\n";
    out << "    },\n";
    out << "    \"lense_thirring_a09M_b200M\": {\n";
    out << "      \"spin_a_over_M\": 0.9,\n";
    out << "      \"impact_parameter_M\": " << json_num(kerr_b_wf) << ",\n";
    out << "      \"measured_lt_shift_rad\": " << json_num(kerr_lt_meas) << ",\n";
    out << "      \"leading_4aM_over_b2_rad\": " << json_num(kerr_lt_lead) << ",\n";
    out << "      \"analytic_3pn_rad\": " << json_num(kerr_lt_3pn) << ",\n";
    out << "      \"rel_err_leading\": " << json_num(std::abs(kerr_lt_meas - kerr_lt_lead) / kerr_lt_lead) << ",\n";
    out << "      \"rel_err_3pn\": " << json_num(std::abs(kerr_lt_meas - kerr_lt_3pn) / kerr_lt_3pn) << ",\n";
    out << "      \"null_norm_drift_pro\": " << json_num(kerr_pro_wf.max_null_norm_drift) << ",\n";
    out << "      \"null_norm_drift_ret\": " << json_num(kerr_ret_wf.max_null_norm_drift) << ",\n";
    out << "      \"elapsed_ms\": " << json_num(kerr_lt_ms) << "\n";
    out << "    }\n";
    out << "  },\n";

    const double sp_exact_area = 4.0 * std::numbers::pi;
    const double sp_exact_vol = (4.0 / 3.0) * std::numbers::pi;
    const double tor_exact_area = 4.0 * std::numbers::pi * std::numbers::pi * 2.0 * 0.5;
    const double tor_exact_vol = 2.0 * std::numbers::pi * std::numbers::pi * 2.0 * 0.25;

    out << "  \"marching_tetrahedra_3d\": {\n";
    out << "    \"unit_sphere_32\": {\n";
    out << "      \"grid\": \"32x32x32\",\n";
    out << "      \"vertices\": " << sp_mesh.vertices.size() << ",\n";
    out << "      \"triangles\": " << sp_mesh.triangles.size() << ",\n";
    out << "      \"euler_chi\": " << sp_chi << ",\n";
    out << "      \"watertight\": " << (sp_wt ? "true" : "false") << ",\n";
    out << "      \"max_abs_f\": " << json_num(sp_max_f) << ",\n";
    out << "      \"min_normal_alignment\": " << json_num(sp_min_ndot) << ",\n";
    out << "      \"surface_area\": " << json_num(sp_area) << ",\n";
    out << "      \"rel_area_err\": " << json_num(std::abs(sp_area - sp_exact_area) / sp_exact_area) << ",\n";
    out << "      \"signed_volume\": " << json_num(sp_vol) << ",\n";
    out << "      \"rel_vol_err\": " << json_num(std::abs(sp_vol - sp_exact_vol) / sp_exact_vol) << ",\n";
    out << "      \"extract_ms\": " << json_num(sp_ms) << "\n";
    out << "    },\n";
    out << "    \"torus_40x40x16\": {\n";
    out << "      \"grid\": \"40x40x16\",\n";
    out << "      \"vertices\": " << tor_mesh.vertices.size() << ",\n";
    out << "      \"triangles\": " << tor_mesh.triangles.size() << ",\n";
    out << "      \"euler_chi\": " << tor_chi << ",\n";
    out << "      \"watertight\": " << (tor_wt ? "true" : "false") << ",\n";
    out << "      \"max_abs_f\": " << json_num(tor_max_f) << ",\n";
    out << "      \"min_normal_alignment\": " << json_num(tor_min_ndot) << ",\n";
    out << "      \"surface_area\": " << json_num(tor_area) << ",\n";
    out << "      \"rel_area_err\": " << json_num(std::abs(tor_area - tor_exact_area) / tor_exact_area) << ",\n";
    out << "      \"signed_volume\": " << json_num(tor_vol) << ",\n";
    out << "      \"rel_vol_err\": " << json_num(std::abs(tor_vol - tor_exact_vol) / tor_exact_vol) << ",\n";
    out << "      \"extract_ms\": " << json_num(tor_ms) << "\n";
    out << "    }\n";
    out << "  }\n";
    out << "}\n";
    out.close();

    std::cout << "[Cartesian C++23 Bench] Wrote benchmark results to " << out_path << "\n";
    for (const auto& m : methods) {
        std::cout << "  - " << m.name << " (order=" << m.empirical_order
                  << ", symplectic=" << m.symplectic << "): dt=0.005 max_drift="
                  << m.runs.back().max_energy_drift
                  << " (" << m.runs.back().steps_per_sec / 1e6 << " M steps/s)\n";
    }
    return 0;
}
