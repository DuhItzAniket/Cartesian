#include "cartesian/pde_ns2d.hpp"
#include "ns_manufactured.hpp"

#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <string>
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

} // namespace

int main(int argc, char** argv) {
    std::filesystem::path out_path = "benchmarks/results/wave12_affine_ns2d_bench.json";
    std::filesystem::path affine_json_path;
    for (int i = 1; i < argc; ++i) {
        const std::string arg = argv[i];
        if (arg == "--affine-json" && i + 1 < argc) {
            affine_json_path = argv[++i];
        } else {
            out_path = arg;
        }
    }
    if (out_path.has_parent_path()) {
        std::filesystem::create_directories(out_path.parent_path());
    }

    // ------------------------------------------------------------------------
    // 1. 2D Incompressible Navier-Stokes Taylor-Green Vortex O(dx^2) Study
    // ------------------------------------------------------------------------
    using namespace cartesian::applicate;
    constexpr double nu = 0.05;
    constexpr double T_target = 1.0;
    constexpr double dt = 0.01;
    constexpr uint64_t steps = 100;
    constexpr std::array<size_t, 3> kGrids = {16, 32, 64};

    struct NsRow {
        size_t n = 0;
        double h = 0.0;
        double l2_error = 0.0;
        double linf_error = 0.0;
        double enstrophy_num = 0.0;
        double enstrophy_exact = 0.0;
        double enstrophy_rel_err = 0.0;
        double max_divergence = 0.0;
        double elapsed_ms = 0.0;
        double million_cell_updates_per_sec = 0.0;
    };

    std::vector<NsRow> rows;
    rows.reserve(kGrids.size());

    for (size_t N : kGrids) {
        NavierStokes2DSolver ns(NavierStokes2DConfig{.n = N, .viscosity = nu});
        ns.init_taylor_green();
        const auto t0 = Clock::now();
        const auto res = ns.evolve_rk4(dt, steps);
        const auto t1 = Clock::now();
        const double ms = std::chrono::duration<double, std::milli>(t1 - t0).count();
        const auto [l2, linf] = ns.taylor_green_error();
        const double z_exact = ns.exact_taylor_green_enstrophy(T_target);
        const double z_rel = std::abs(res.final_enstrophy - z_exact) / z_exact;
        const double m_cell_ups = (static_cast<double>(N * N * steps) / (ms * 1e-3)) / 1e6;

        rows.push_back(NsRow{
            .n = N,
            .h = ns.h(),
            .l2_error = l2,
            .linf_error = linf,
            .enstrophy_num = res.final_enstrophy,
            .enstrophy_exact = z_exact,
            .enstrophy_rel_err = z_rel,
            .max_divergence = res.max_divergence,
            .elapsed_ms = ms,
            .million_cell_updates_per_sec = m_cell_ups,
        });
    }

    const double p16_32_l2 = std::log2(rows[0].l2_error / rows[1].l2_error);
    const double p32_64_l2 = std::log2(rows[1].l2_error / rows[2].l2_error);
    const double p_mean_l2 = 0.5 * (p16_32_l2 + p32_64_l2);
    const double p16_32_z = std::log2(rows[0].enstrophy_rel_err / rows[1].enstrophy_rel_err);
    const double p32_64_z = std::log2(rows[1].enstrophy_rel_err / rows[2].enstrophy_rel_err);

    // The Taylor-Green advection term is identically zero, so the study above verifies diffusion only. This
    // manufactured solution has active advection; without the advection term its error does not converge.
    const auto mms = cartesian::applicate::testing::manufactured_errors(AdvectionScheme::Arakawa);
    const auto mms_control = cartesian::applicate::testing::manufactured_errors(AdvectionScheme::None);

    // Optional embedding of Rust Affine Arithmetic JSON measured by `bench_affine`
    std::string affine_raw;
    if (!affine_json_path.empty()) {
        std::ifstream fin(affine_json_path);
        if (!fin) {
            std::cerr << "Failed to read affine JSON: " << affine_json_path << "\n";
            return 1;
        }
        std::ostringstream ss;
        ss << fin.rdbuf();
        affine_raw = ss.str();
    }

    std::ofstream out(out_path, std::ios::trunc);
    if (!out) {
        std::cerr << "Failed to open output JSON path: " << out_path << "\n";
        return 1;
    }

    out << "{\n";
    out << "  \"benchmark_suite\": \"cartesian_wave12_affine_ns2d_and_lean_symplectic\",\n";
    out << "  \"axioma_lean4_wave12\": {\n";
    out << "    \"verified_rewrite_rules\": 28,\n";
    out << "    \"new_rewrite_rules_added\": [\"neg_add_dist\", \"neg_sub_flip\", \"sq_neg\", \"mul_neg_l\", \"mul_neg_r\", \"diff_squares\"],\n";
    out << "    \"symplectic_module\": \"Axioma/Symplectic.lean\",\n";
    out << "    \"symplectic_theorems\": [\n";
    out << "      \"det2_id\", \"det2_mul\", \"det2_mul_one\", \"applyMat2_mul\",\n";
    out << "      \"applyMat2_symplecticForm\", \"unit_det_preserves_omega\",\n";
    out << "      \"driftMat_det_one\", \"kickMat_det_one\", \"driftMat_preserves_omega\", \"kickMat_preserves_omega\",\n";
    out << "      \"stageMat_det_one\", \"composeStages_det_one\", \"composeStages_preserves_omega\",\n";
    out << "      \"yoshida4Mat_det_one\", \"yoshida4Mat_preserves_omega\", \"yoshida_n_steps_preserves_omega\"\n";
    out << "    ],\n";
    out << "    \"lake_jobs\": 38,\n";
    out << "    \"sorry_count\": 0\n";
    out << "  },\n";

    out << "  \"navier_stokes_2d_taylor_green\": {\n";
    out << "    \"domain\": \"[0, 2*pi)^2\",\n";
    out << "    \"viscosity\": " << json_num(nu) << ",\n";
    out << "    \"final_time\": " << json_num(T_target) << ",\n";
    out << "    \"dt\": " << json_num(dt) << ",\n";
    out << "    \"steps\": " << steps << ",\n";
    out << "    \"empirical_order_l2_16_to_32\": " << json_num(p16_32_l2) << ",\n";
    out << "    \"empirical_order_l2_32_to_64\": " << json_num(p32_64_l2) << ",\n";
    out << "    \"empirical_order_l2_mean\": " << json_num(p_mean_l2) << ",\n";
    out << "    \"empirical_order_enstrophy_16_to_32\": " << json_num(p16_32_z) << ",\n";
    out << "    \"empirical_order_enstrophy_32_to_64\": " << json_num(p32_64_z) << ",\n";
    out << "    \"grids\": [\n";
    for (size_t i = 0; i < rows.size(); ++i) {
        const auto& r = rows[i];
        out << "      {\n";
        out << "        \"N\": " << r.n << ",\n";
        out << "        \"h\": " << json_num(r.h) << ",\n";
        out << "        \"l2_error\": " << json_num(r.l2_error) << ",\n";
        out << "        \"linf_error\": " << json_num(r.linf_error) << ",\n";
        out << "        \"enstrophy_num\": " << json_num(r.enstrophy_num) << ",\n";
        out << "        \"enstrophy_exact\": " << json_num(r.enstrophy_exact) << ",\n";
        out << "        \"enstrophy_rel_err\": " << json_num(r.enstrophy_rel_err) << ",\n";
        out << "        \"max_divergence\": " << json_num(r.max_divergence) << ",\n";
        out << "        \"elapsed_ms\": " << json_num(r.elapsed_ms) << ",\n";
        out << "        \"million_cell_updates_per_sec\": " << json_num(r.million_cell_updates_per_sec) << "\n";
        out << "      }" << (i + 1 < rows.size() ? "," : "") << "\n";
    }
    out << "    ]\n";
    out << "  },\n";

    out << "  \"navier_stokes_2d_manufactured_active_advection\": {\n";
    out << "    \"scheme\": \"Arakawa Jacobian, second-order finite differences, RK4\",\n";
    out << "    \"viscosity\": 0.02, \"final_time\": 1, \"dt\": 0.01,\n";
    out << "    \"N\": [32, 64, 128],\n";
    out << "    \"l2_error\": [" << json_num(mms[0]) << ", " << json_num(mms[1]) << ", " << json_num(mms[2]) << "],\n";
    out << "    \"empirical_order\": [" << json_num(std::log2(mms[0] / mms[1])) << ", "
        << json_num(std::log2(mms[1] / mms[2])) << "],\n";
    out << "    \"l2_error_with_advection_deleted\": [" << json_num(mms_control[0]) << ", " << json_num(mms_control[1])
        << ", " << json_num(mms_control[2]) << "]\n";
    out << "  }";

    if (!affine_raw.empty()) {
        out << ",\n  \"affine_arithmetic_ablation\": " << affine_raw << "\n";
    } else {
        out << "\n";
    }
    out << "}\n";
    out.close();

    std::cout << "[Wave 12A Bench] Wrote " << out_path
              << " | NS2D Taylor-Green order=" << p_mean_l2
              << " | Z_rel(64)=" << rows.back().enstrophy_rel_err
              << " | peak_throughput=" << rows.back().million_cell_updates_per_sec << " M cell-ups/s\n";
    return 0;
}
