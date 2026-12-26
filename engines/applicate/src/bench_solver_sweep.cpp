// Parameter sweep of the in-house PDE solvers on single analytic eigenmodes (4 solvers x 6 settings, 64^2).
//
// Each setting starts one solver from an exact eigenmode and compares with the closed-form solution. The sweep
// uses no PDEBench data, compares with no external baseline and involves no learned model. Reading the output:
//   - Klein-Gordon and Maxwell shadow-energy drift measures rounding, because the schemes conserve the shadow
//     energy exactly; the accuracy figures are rel_disp_error and rel_freq_error.
//   - The Navier-Stokes rows use the stationary Taylor-Green vortex, whose advection term is zero. They verify
//     diffusion only, which is why the error falls as Re grows. test_pde.cpp verifies advection.
//   - ns2d max_divergence is zero by construction up to rounding.
//
// Built as `bench_solver_sweep` and also under its former name `bench_pdebench_ood`, which
// scripts/reproduce_paper.sh calls.

#include "cartesian/numerics.hpp"
#include "cartesian/pde_maxwell2d.hpp"
#include "cartesian/pde_ns2d.hpp"
#include "cartesian/pde_rd2d.hpp"
#include "cartesian/pde_wave2d.hpp"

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
#include <sstream>
#include <string>
#include <utility>
#include <vector>

namespace {

using Clock = std::chrono::steady_clock;

std::string json_num(double v) {
    if (!std::isfinite(v)) {
        return "null";
    }
    std::ostringstream oss;
    oss << std::setprecision(12) << v;
    return oss.str();
}

std::string read_file_str(const std::filesystem::path& path) {
    std::ifstream fin(path);
    if (!fin) {
        throw std::runtime_error("Failed to open input JSON: " + path.string());
    }
    std::ostringstream ss;
    ss << fin.rdbuf();
    return ss.str();
}

} // namespace

int main(int argc, char** argv) {
    std::filesystem::path out_path = "benchmarks/results/wave13_community_benchmarks.json";
    std::filesystem::path implicit1k_path;
    std::filesystem::path exporter_path;

    for (int i = 1; i < argc; ++i) {
        const std::string arg = argv[i];
        if (arg == "--implicit1k-json" && i + 1 < argc) {
            implicit1k_path = argv[++i];
        } else if (arg == "--exporter-json" && i + 1 < argc) {
            exporter_path = argv[++i];
        } else {
            out_path = arg;
        }
    }
    if (out_path.has_parent_path()) {
        std::filesystem::create_directories(out_path.parent_path());
    }

    using namespace cartesian::applicate;

    // ------------------------------------------------------------------------
    // 1. 2D heat equation, mode (1,1): D in {0.005, 0.01, 0.025, 0.05, 0.1, 0.2}
    // ------------------------------------------------------------------------
    struct HeatRow {
        double diffusivity = 0.0;
        uint64_t steps = 0;
        double rel_l2_error = 0.0;
        double linf_error = 0.0;
        double elapsed_ms = 0.0;
        double m_cell_ups = 0.0;
    };
    constexpr std::array<double, 6> kHeatDs = {0.005, 0.01, 0.025, 0.05, 0.1, 0.2};
    std::vector<HeatRow> heat_rows;
    double heat_max_rel_l2 = 0.0;
    double heat_peak_mcups = 0.0;

    for (double D : kHeatDs) {
        constexpr size_t N = 64;
        constexpr double T_target = 0.20;
        Heat2DSolver heat(Heat2DConfig{.nx = N, .ny = N, .lx = 1.0, .ly = 1.0, .diffusivity = D});
        heat.init_fourier_mode(1, 1);
        const double dt_des = 0.05 * heat.dx() * heat.dx() / D;
        const uint64_t steps = std::max<uint64_t>(4, static_cast<uint64_t>(std::llround(T_target / dt_des)));
        const double dt = T_target / static_cast<double>(steps);

        const auto t0 = Clock::now();
        heat.evolve(dt, steps);
        const auto t1 = Clock::now();
        const double ms = std::chrono::duration<double, std::milli>(t1 - t0).count();
        const auto [l2, linf] = heat.fourier_mode_error(1, 1);
        // Exact L2 norm of sin(pi x) sin(pi y) * exp(-2*pi^2*D*T) on [0,1]^2 is 0.5 * exp(-2*pi^2*D*T)
        const double exact_l2 = 0.5 * std::exp(-2.0 * std::numbers::pi * std::numbers::pi * D * T_target);
        const double rel_l2 = l2 / exact_l2;
        const double mcups = (static_cast<double>((N - 1) * (N - 1) * steps) / (ms * 1e-3)) / 1e6;

        heat_max_rel_l2 = nan_max(heat_max_rel_l2, rel_l2);
        heat_peak_mcups = std::max(heat_peak_mcups, mcups);
        heat_rows.push_back(HeatRow{D, steps, rel_l2, linf, ms, mcups});
    }

    // ------------------------------------------------------------------------
    // 2. 2D Klein-Gordon, standing mode (2,1): m in {0.1, 0.25, 0.75, 1.5, 2.5, 4.0}
    // ------------------------------------------------------------------------
    struct KgRow {
        double mass = 0.0;
        double rel_shadow_drift = 0.0;
        double rel_disp_err = 0.0;
        double max_mode_err = 0.0;
        double elapsed_ms = 0.0;
        double m_cell_ups = 0.0;
    };
    constexpr std::array<double, 6> kKgMasses = {0.1, 0.25, 0.75, 1.5, 2.5, 4.0};
    std::vector<KgRow> kg_rows;
    double kg_max_shadow = 0.0;
    double kg_max_disp = 0.0;
    double kg_peak_mcups = 0.0;

    for (double m : kKgMasses) {
        constexpr size_t N = 64;
        constexpr uint64_t steps = 400;
        Wave2DConfig cfg{
            .nx = N,
            .ny = N,
            .lx = 2.0 * std::numbers::pi,
            .ly = 2.0 * std::numbers::pi,
            .wave_speed = 1.0,
            .mass = m,
            .nonlinearity = 0.0,
            .bc = BoundaryCondition2D::Periodic,
        };
        Wave2DSolver kg(cfg);
        kg.init_standing_mode(2, 1, 1.0);
        const double dt = 0.4 * kg.max_stable_dt();

        const auto t0 = Clock::now();
        const auto res = kg.evolve(dt, steps);
        const auto t1 = Clock::now();
        const double ms = std::chrono::duration<double, std::milli>(t1 - t0).count();

        const double kx = 2.0 * std::numbers::pi * 2.0 / cfg.lx;
        const double ky = 2.0 * std::numbers::pi * 1.0 / cfg.ly;
        const double w_num = Wave2DSolver::discrete_dispersion_omega(kx, ky, kg.dx(), kg.dy(), dt, 1.0, m);
        const double w_ex = Wave2DSolver::continuum_dispersion_omega(kx, ky, 1.0, m);
        const double rel_disp = std::abs(w_num - w_ex) / w_ex;
        const double cos_wt = std::cos(w_num * res.final_time);
        double max_mode = 0.0;
        for (size_t j = 0; j < kg.ny(); ++j) {
            const double y = static_cast<double>(j) * kg.dy();
            for (size_t i = 0; i < kg.nx(); ++i) {
                const double x = static_cast<double>(i) * kg.dx();
                max_mode = nan_max(max_mode, std::abs(kg.u(i, j) - std::cos(kx * x) * std::cos(ky * y) * cos_wt));
            }
        }
        const double rel_sh = res.max_shadow_energy_drift / res.initial_shadow_energy;
        const double mcups = (static_cast<double>(N * N * steps) / (ms * 1e-3)) / 1e6;

        kg_max_shadow = nan_max(kg_max_shadow, rel_sh);
        kg_max_disp = nan_max(kg_max_disp, rel_disp);
        kg_peak_mcups = std::max(kg_peak_mcups, mcups);
        kg_rows.push_back(KgRow{m, rel_sh, rel_disp, max_mode, ms, mcups});
    }

    // ------------------------------------------------------------------------
    // 3. 2D TMz Maxwell Yee PEC cavity modes (1,1)..(3,2)
    // ------------------------------------------------------------------------
    struct MxRow {
        int mx = 0;
        int my = 0;
        double rel_shadow_drift = 0.0;
        double rel_freq_err = 0.0;
        double max_mode_err = 0.0;
        double elapsed_ms = 0.0;
        double m_cell_ups = 0.0;
    };
    constexpr std::array<std::pair<int, int>, 6> kMxModes = {{{1, 1}, {1, 2}, {2, 1}, {2, 2}, {3, 1}, {3, 2}}};
    std::vector<MxRow> mx_rows;
    double mx_max_shadow = 0.0;
    double mx_max_freq = 0.0;
    double mx_peak_mcups = 0.0;

    for (auto [mx, my] : kMxModes) {
        constexpr size_t N = 64;
        constexpr uint64_t steps = 400;
        Maxwell2DConfig cfg{.nx = N, .ny = N, .lx = 1.0, .ly = 1.0, .epsilon = 1.0, .mu = 1.0, .bc = MaxwellBC2D::PEC};
        MaxwellYee2D cav(cfg);
        cav.init_tm_mode(mx, my, 1.0);
        const double dt = 0.5 * cav.max_stable_dt();

        const auto t0 = Clock::now();
        const auto res = cav.evolve(dt, steps);
        const auto t1 = Clock::now();
        const double ms = std::chrono::duration<double, std::milli>(t1 - t0).count();

        const double kx = std::numbers::pi * static_cast<double>(mx) / cfg.lx;
        const double ky = std::numbers::pi * static_cast<double>(my) / cfg.ly;
        const double w_num = MaxwellYee2D::discrete_yee_omega(kx, ky, cav.dx(), cav.dy(), dt, cav.wave_speed());
        const double w_ex = MaxwellYee2D::continuum_omega(kx, ky, cav.wave_speed());
        const double rel_freq = std::abs(w_num - w_ex) / w_ex;
        const double cos_wt = std::cos(w_num * res.final_time);
        double max_mode = 0.0;
        for (size_t j = 0; j < cav.ez_ny(); ++j) {
            const double y = static_cast<double>(j) * cav.dy();
            for (size_t i = 0; i < cav.ez_nx(); ++i) {
                const double x = static_cast<double>(i) * cav.dx();
                max_mode = nan_max(max_mode, std::abs(cav.ez(i, j) - std::sin(kx * x) * std::sin(ky * y) * cos_wt));
            }
        }
        const double rel_sh = res.max_shadow_energy_drift / res.initial_shadow_energy;
        const double mcups = (static_cast<double>(N * N * steps) / (ms * 1e-3)) / 1e6;

        mx_max_shadow = nan_max(mx_max_shadow, rel_sh);
        mx_max_freq = nan_max(mx_max_freq, rel_freq);
        mx_peak_mcups = std::max(mx_peak_mcups, mcups);
        mx_rows.push_back(MxRow{mx, my, rel_sh, rel_freq, max_mode, ms, mcups});
    }

    // ------------------------------------------------------------------------
    // 4. 2D Navier-Stokes, stationary Taylor-Green vortex: 1/nu in {5..200}
    // ------------------------------------------------------------------------
    struct NsRow {
        double viscosity = 0.0;
        double reynolds = 0.0;
        double rel_l2_error = 0.0;
        double enstrophy_rel_err = 0.0;
        double max_divergence = 0.0;
        double elapsed_ms = 0.0;
        double m_cell_ups = 0.0;
    };
    constexpr std::array<double, 6> kNsNus = {0.005, 0.01, 0.02, 0.05, 0.1, 0.2};
    std::vector<NsRow> ns_rows;
    double ns_max_rel_l2 = 0.0;
    double ns_max_z_err = 0.0;
    double ns_max_div = 0.0;
    double ns_peak_mcups = 0.0;

    for (double nu : kNsNus) {
        constexpr size_t N = 64;
        constexpr double dt = 0.005;
        constexpr uint64_t steps = 100; // T = 0.5
        constexpr double T_target = dt * static_cast<double>(steps);
        NavierStokes2DSolver ns(NavierStokes2DConfig{.n = N, .viscosity = nu});
        ns.init_taylor_green();

        const auto t0 = Clock::now();
        const auto res = ns.evolve_rk4(dt, steps);
        const auto t1 = Clock::now();
        const double ms = std::chrono::duration<double, std::milli>(t1 - t0).count();

        const auto [l2, linf] = ns.taylor_green_error();
        (void)linf;
        const double exact_l2 = std::exp(-2.0 * nu * T_target); // sqrt(<(2 sin x sin y)^2>) = 1.0 * exp(-2*nu*T)
        const double rel_l2 = l2 / exact_l2;
        const double z_ex = ns.exact_taylor_green_enstrophy(T_target);
        const double z_rel = std::abs(res.final_enstrophy - z_ex) / z_ex;
        const double mcups = (static_cast<double>(N * N * steps) / (ms * 1e-3)) / 1e6;

        ns_max_rel_l2 = nan_max(ns_max_rel_l2, rel_l2);
        ns_max_z_err = nan_max(ns_max_z_err, z_rel);
        ns_max_div = nan_max(ns_max_div, res.max_divergence);
        ns_peak_mcups = std::max(ns_peak_mcups, mcups);
        ns_rows.push_back(NsRow{nu, 1.0 / nu, rel_l2, z_rel, res.max_divergence, ms, mcups});
    }

    // ------------------------------------------------------------------------
    // Assemble unified wave13_community_benchmarks.json
    // ------------------------------------------------------------------------
    std::ofstream out(out_path, std::ios::trunc);
    if (!out) {
        std::cerr << "Failed to open output JSON path: " << out_path << "\n";
        return 1;
    }

    out << "{\n";
    out << "  \"benchmark_suite\": \"cartesian_wave13_community_benchmarks\",\n";
    out << "  \"solver_sweep_24_settings\": {\n";
    out << "    \"description\": \"In-house solvers on single analytic eigenmodes; no PDEBench data, external baseline or learned model\",\n";
    out << "    \"ns2d_note\": \"Stationary Taylor-Green vortex: the advection term is identically zero, so these rows verify diffusion only\",\n";
    out << "    \"total_settings\": 24,\n";
    out << "    \"summary\": {\n";
    out << "      \"heat2d_max_rel_l2_error\": " << json_num(heat_max_rel_l2) << ",\n";
    out << "      \"heat2d_peak_m_cell_updates_per_sec\": " << json_num(heat_peak_mcups) << ",\n";
    out << "      \"klein_gordon_max_rel_shadow_drift\": " << json_num(kg_max_shadow) << ",\n";
    out << "      \"klein_gordon_max_rel_disp_error\": " << json_num(kg_max_disp) << ",\n";
    out << "      \"klein_gordon_peak_m_cell_updates_per_sec\": " << json_num(kg_peak_mcups) << ",\n";
    out << "      \"maxwell_yee_max_rel_shadow_drift\": " << json_num(mx_max_shadow) << ",\n";
    out << "      \"maxwell_yee_max_rel_freq_error\": " << json_num(mx_max_freq) << ",\n";
    out << "      \"maxwell_yee_peak_m_cell_updates_per_sec\": " << json_num(mx_peak_mcups) << ",\n";
    out << "      \"ns2d_taylor_green_max_rel_l2_error\": " << json_num(ns_max_rel_l2) << ",\n";
    out << "      \"ns2d_taylor_green_max_enstrophy_rel_error\": " << json_num(ns_max_z_err) << ",\n";
    out << "      \"ns2d_max_divergence\": " << json_num(ns_max_div) << ",\n";
    out << "      \"ns2d_peak_m_cell_updates_per_sec\": " << json_num(ns_peak_mcups) << "\n";
    out << "    },\n";

    out << "    \"heat2d_settings\": [\n";
    for (size_t i = 0; i < heat_rows.size(); ++i) {
        const auto& r = heat_rows[i];
        out << "      {\"D\": " << json_num(r.diffusivity)
            << ", \"steps\": " << r.steps
            << ", \"rel_l2_error\": " << json_num(r.rel_l2_error)
            << ", \"linf_error\": " << json_num(r.linf_error)
            << ", \"elapsed_ms\": " << json_num(r.elapsed_ms)
            << ", \"m_cell_updates_per_sec\": " << json_num(r.m_cell_ups)
            << "}" << (i + 1 < heat_rows.size() ? "," : "") << "\n";
    }
    out << "    ],\n";

    out << "    \"klein_gordon_settings\": [\n";
    for (size_t i = 0; i < kg_rows.size(); ++i) {
        const auto& r = kg_rows[i];
        out << "      {\"mass\": " << json_num(r.mass)
            << ", \"rel_shadow_drift\": " << json_num(r.rel_shadow_drift)
            << ", \"rel_disp_error\": " << json_num(r.rel_disp_err)
            << ", \"max_mode_error\": " << json_num(r.max_mode_err)
            << ", \"elapsed_ms\": " << json_num(r.elapsed_ms)
            << ", \"m_cell_updates_per_sec\": " << json_num(r.m_cell_ups)
            << "}" << (i + 1 < kg_rows.size() ? "," : "") << "\n";
    }
    out << "    ],\n";

    out << "    \"maxwell_yee_settings\": [\n";
    for (size_t i = 0; i < mx_rows.size(); ++i) {
        const auto& r = mx_rows[i];
        out << "      {\"mode\": [" << r.mx << ", " << r.my << "]"
            << ", \"rel_shadow_drift\": " << json_num(r.rel_shadow_drift)
            << ", \"rel_freq_error\": " << json_num(r.rel_freq_err)
            << ", \"max_mode_error\": " << json_num(r.max_mode_err)
            << ", \"elapsed_ms\": " << json_num(r.elapsed_ms)
            << ", \"m_cell_updates_per_sec\": " << json_num(r.m_cell_ups)
            << "}" << (i + 1 < mx_rows.size() ? "," : "") << "\n";
    }
    out << "    ],\n";

    out << "    \"navier_stokes_2d_settings\": [\n";
    for (size_t i = 0; i < ns_rows.size(); ++i) {
        const auto& r = ns_rows[i];
        out << "      {\"nu\": " << json_num(r.viscosity)
            << ", \"Re\": " << json_num(r.reynolds)
            << ", \"rel_l2_error\": " << json_num(r.rel_l2_error)
            << ", \"enstrophy_rel_error\": " << json_num(r.enstrophy_rel_err)
            << ", \"max_divergence\": " << json_num(r.max_divergence)
            << ", \"elapsed_ms\": " << json_num(r.elapsed_ms)
            << ", \"m_cell_updates_per_sec\": " << json_num(r.m_cell_ups)
            << "}" << (i + 1 < ns_rows.size() ? "," : "") << "\n";
    }
    out << "    ]\n";
    out << "  }";

    if (!implicit1k_path.empty()) {
        out << ",\n  \"implicit_1k_benchmark\": " << read_file_str(implicit1k_path);
    }
    if (!exporter_path.empty()) {
        out << ",\n  \"rust_fast_dataset_exporter_50k\": " << read_file_str(exporter_path);
    }
    out << "\n}\n";
    out.close();

    std::cout << "[Solver sweep, 24 analytic settings] Wrote " << out_path
              << " | Heat max_rel_L2=" << heat_max_rel_l2
              << " (" << heat_peak_mcups << " M/s)"
              << " | KG max_shadow=" << kg_max_shadow << " (" << kg_peak_mcups << " M/s)"
              << " | Maxwell max_shadow=" << mx_max_shadow << " (" << mx_peak_mcups << " M/s)"
              << " | NS2D max_rel_L2=" << ns_max_rel_l2 << " (" << ns_peak_mcups << " M/s)\n";
    return 0;
}
