#include "cartesian/numerics.hpp"
#include "cartesian/pde_rd2d.hpp"
#include "cartesian/polytope4d.hpp"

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

/// Norm and orthogonality errors after composing `count` random rotations, worst of `sequences` runs.
struct CompositionErrors {
    double norm_sq = 0.0;             // | |Rv|^2 - |v|^2 | of the composed rotor on unit vectors
    double orthogonality = 0.0;       // largest entry of |R^T R - 1|
    double norm_sq_successive = 0.0;  // the same rotations applied one after another to one unit vector
};

CompositionErrors compose_random_rotors(int count, int sequences) {
    using namespace cartesian::spissitude;
    using cartesian::applicate::nan_max;
    // Built from raw generator output, because the standard distributions differ between libraries.
    std::mt19937_64 rng(2026);
    const auto uniform = [&] { return static_cast<double>(rng() >> 11) * 0x1.0p-52 - 1.0; };
    const auto unit_vector = [&] {
        for (;;) {
            const CartesianVec4 v{uniform(), uniform(), uniform(), uniform()};
            const double n = std::sqrt(euclidean_norm_sq_4d(v));
            if (n > 0.1 && n < 1.0) return CartesianVec4{v.x / n, v.y / n, v.z / n, v.w / n};
        }
    };
    const auto norm_error = [](const CartesianVec4& a, const CartesianVec4& b) {
        return std::abs(euclidean_norm_sq_4d(a) - euclidean_norm_sq_4d(b));
    };
    CompositionErrors worst;
    for (int s = 0; s < sequences; ++s) {
        Rotor4 total;
        const CartesianVec4 start = unit_vector();
        CartesianVec4 moved = start;
        for (int k = 0; k < count; ++k) {
            const auto angle = [&] { return std::numbers::pi * uniform(); };
            const SO4Angles a{.xy = angle(), .xz = angle(), .xw = angle(), .yz = angle(), .yw = angle(), .zw = angle()};
            total = total.then(rotor_from_angles(a));
            moved = rotate_so4_6plane(moved, a);
        }
        worst.norm_sq_successive = nan_max(worst.norm_sq_successive, norm_error(moved, start));
        for (int k = 0; k < 100; ++k) {
            const CartesianVec4 v = unit_vector();
            worst.norm_sq = nan_max(worst.norm_sq, norm_error(total.apply(v), v));
        }
        const auto m = total.matrix();
        for (size_t i = 0; i < 4; ++i) {
            for (size_t j = 0; j < 4; ++j) {
                double e = (i == j) ? -1.0 : 0.0;
                for (size_t k = 0; k < 4; ++k) e += m[k][i] * m[k][j];
                worst.orthogonality = nan_max(worst.orthogonality, std::abs(e));
            }
        }
    }
    return worst;
}

} // namespace

int main(int argc, char** argv) {
    std::filesystem::path out_path = "benchmarks/results/wave10_physics_geometry_bench.json";
    if (argc >= 2) {
        out_path = argv[1];
    }
    if (out_path.has_parent_path()) {
        std::filesystem::create_directories(out_path.parent_path());
    }

    // ------------------------------------------------------------------------
    // 1. 4D Ana-Kata Polytope Slicer & SO(4) Rotation Benchmarks
    // ------------------------------------------------------------------------
    using namespace cartesian::spissitude;
    const Polytope4D tess = make_tesseract(1.0);
    const Polytope4D cell16 = make_16cell(1.0);
    const SO4Angles rotor{.xy = 0.43, .xz = -0.29, .xw = std::numbers::pi / 4.0, .yz = 0.31, .yw = -0.52, .zw = 0.67};

    const Polytope4D tess_rot = rotate_polytope4d(tess, rotor);
    double tess_single_error = 0.0;
    for (size_t i = 0; i < tess.vertices.size(); ++i) {
        tess_single_error = cartesian::applicate::nan_max(
            tess_single_error,
            std::abs(euclidean_norm_sq_4d(tess_rot.vertices[i]) - euclidean_norm_sq_4d(tess.vertices[i])));
    }

    const Polytope4D cell16_rot = rotate_polytope4d(cell16, rotor);
    double cell16_single_error = 0.0;
    for (size_t i = 0; i < cell16.vertices.size(); ++i) {
        cell16_single_error = cartesian::applicate::nan_max(
            cell16_single_error,
            std::abs(euclidean_norm_sq_4d(cell16_rot.vertices[i]) - euclidean_norm_sq_4d(cell16.vertices[i])));
    }

    constexpr int kCompositions = 10000;
    constexpr int kSequences = 20;
    const CompositionErrors composed = compose_random_rotors(kCompositions, kSequences);

    const auto s_t0 = Clock::now();
    const PolyhedronSlice3D s_cube = slice_hyperplane_w(tess, 0.0);
    const PolyhedronSlice3D s_tess_rot = slice_hyperplane_w(tess_rot, 0.25);
    const PolyhedronSlice3D s_oct0 = slice_hyperplane_w(cell16, 0.0);
    const PolyhedronSlice3D s_oct5 = slice_hyperplane_w(cell16, 0.5);
    const PolyhedronSlice3D s_c16_rot = slice_hyperplane_w(cell16_rot, 0.1);
    const auto s_t1 = Clock::now();
    const double slice_total_us = std::chrono::duration<double, std::micro>(s_t1 - s_t0).count();

    // ------------------------------------------------------------------------
    // 2. 2D Heat / Diffusion Manufactured-Solution O(dx^2) Convergence Study
    // ------------------------------------------------------------------------
    using namespace cartesian::applicate;
    constexpr double D = 0.05;
    constexpr double T_target = 0.25;
    constexpr std::array<size_t, 3> kGrids = {16, 32, 64};
    std::vector<HeatConvergenceRow> heat_rows;
    heat_rows.reserve(kGrids.size());

    for (size_t N : kGrids) {
        Heat2DSolver heat(Heat2DConfig{.nx = N, .ny = N, .lx = 1.0, .ly = 1.0, .diffusivity = D});
        heat.init_fourier_mode(1, 1);
        const double dt_des = 0.05 * heat.dx() * heat.dx() / D;
        const uint64_t steps = static_cast<uint64_t>(std::llround(T_target / dt_des));
        const double dt = T_target / static_cast<double>(steps);

        const auto ht0 = Clock::now();
        heat.evolve(dt, steps);
        const auto ht1 = Clock::now();
        const double ms = std::chrono::duration<double, std::milli>(ht1 - ht0).count();
        const auto [l2, linf] = heat.fourier_mode_error(1, 1);
        const double cell_ups = static_cast<double>((N - 1) * (N - 1) * steps) / (ms * 1e-3);

        heat_rows.push_back(HeatConvergenceRow{
            .grid_n = N,
            .dx = heat.dx(),
            .dt = dt,
            .steps = steps,
            .l2_error = l2,
            .linf_error = linf,
            .elapsed_ms = ms,
            .cell_updates_per_sec = cell_ups,
        });
    }

    const double p16_32_l2 = std::log2(heat_rows[0].l2_error / heat_rows[1].l2_error);
    const double p32_64_l2 = std::log2(heat_rows[1].l2_error / heat_rows[2].l2_error);
    const double p_mean_l2 = 0.5 * (p16_32_l2 + p32_64_l2);
    const double p16_32_linf = std::log2(heat_rows[0].linf_error / heat_rows[1].linf_error);
    const double p32_64_linf = std::log2(heat_rows[1].linf_error / heat_rows[2].linf_error);

    // ------------------------------------------------------------------------
    // 3. 2D Gray-Scott Reaction-Diffusion Pattern-Formation Throughput
    // ------------------------------------------------------------------------
    GrayScott2DConfig gs_cfg{.nx = 64, .ny = 64, .dx = 1.0, .du = 0.16, .dv = 0.08, .feed = 0.035, .kill = 0.060};
    GrayScott2DSolver gs(gs_cfg);
    gs.seed_central_square(5);
    constexpr uint64_t gs_steps = 2000;
    const auto gs_t0 = Clock::now();
    const auto gs_res = gs.evolve(1.0, gs_steps);
    const auto gs_t1 = Clock::now();
    const double gs_ms = std::chrono::duration<double, std::milli>(gs_t1 - gs_t0).count();
    const double gs_cell_ups = static_cast<double>(gs_cfg.nx * gs_cfg.ny * gs_steps) / (gs_ms * 1e-3);

    // ------------------------------------------------------------------------
    // Serialize clean JSON
    // ------------------------------------------------------------------------
    std::ofstream out(out_path, std::ios::trunc);
    if (!out) {
        std::cerr << "Failed to open output JSON path: " << out_path << "\n";
        return 1;
    }

    auto emit_slice = [&](const char* name, const PolyhedronSlice3D& s, bool trailing_comma) {
        out << "      \"" << name << "\": {\n";
        out << "        \"vertices\": " << s.vertices.size() << ",\n";
        out << "        \"edges\": " << s.num_edges << ",\n";
        out << "        \"faces\": " << s.faces.size() << ",\n";
        out << "        \"euler_chi\": " << s.euler_chi << ",\n";
        out << "        \"watertight\": " << (s.watertight ? "true" : "false") << ",\n";
        out << "        \"surface_area\": " << json_num(s.surface_area) << ",\n";
        out << "        \"volume\": " << json_num(s.volume) << "\n";
        out << "      }" << (trailing_comma ? "," : "") << "\n";
    };

    out << "{\n";
    out << "  \"benchmark_suite\": \"cartesian_wave10_physics_and_4d_geometry\",\n";
    out << "  \"polytope4d_ana_kata\": {\n";
    out << "    \"tesseract_f_vector\": [" << tess.vertices.size() << ", " << tess.edges.size() << ", " << tess.faces.size() << ", "
        << tess.cells.size() << "],\n";
    out << "    \"tesseract_euler_chi_4d\": " << tess.euler_characteristic_4d() << ",\n";
    out << "    \"cell16_f_vector\": [" << cell16.vertices.size() << ", " << cell16.edges.size() << ", " << cell16.faces.size() << ", "
        << cell16.cells.size() << "],\n";
    out << "    \"cell16_euler_chi_4d\": " << cell16.euler_characteristic_4d() << ",\n";
    out << "    \"single_6plane_rotation_max_norm_sq_error_tesseract\": " << json_num(tess_single_error) << ",\n";
    out << "    \"single_6plane_rotation_max_norm_sq_error_16cell\": " << json_num(cell16_single_error) << ",\n";
    out << "    \"rotor4_composition\": {\n";
    out << "      \"compositions\": " << kCompositions << ",\n";
    out << "      \"sequences\": " << kSequences << ",\n";
    out << "      \"max_norm_sq_error\": " << json_num(composed.norm_sq) << ",\n";
    out << "      \"max_orthogonality_error\": " << json_num(composed.orthogonality) << ",\n";
    out << "      \"max_norm_sq_error_successive_6plane_rotations\": " << json_num(composed.norm_sq_successive) << "\n";
    out << "    },\n";
    out << "    \"five_slices_total_us\": " << json_num(slice_total_us) << ",\n";
    out << "    \"slices\": {\n";
    emit_slice("tesseract_w0_cube", s_cube, true);
    emit_slice("tesseract_so4_6plane_w025", s_tess_rot, true);
    emit_slice("cell16_w0_octahedron", s_oct0, true);
    emit_slice("cell16_w05_scaled_octahedron", s_oct5, true);
    emit_slice("cell16_so4_6plane_w010", s_c16_rot, false);
    out << "    }\n";
    out << "  },\n";

    out << "  \"heat2d_manufactured_convergence\": {\n";
    out << "    \"diffusivity\": " << json_num(D) << ",\n";
    out << "    \"final_time\": " << json_num(T_target) << ",\n";
    out << "    \"mode\": [1, 1],\n";
    out << "    \"empirical_order_l2_16_to_32\": " << json_num(p16_32_l2) << ",\n";
    out << "    \"empirical_order_l2_32_to_64\": " << json_num(p32_64_l2) << ",\n";
    out << "    \"empirical_order_l2_mean\": " << json_num(p_mean_l2) << ",\n";
    out << "    \"empirical_order_linf_16_to_32\": " << json_num(p16_32_linf) << ",\n";
    out << "    \"empirical_order_linf_32_to_64\": " << json_num(p32_64_linf) << ",\n";
    out << "    \"grids\": [\n";
    for (size_t i = 0; i < heat_rows.size(); ++i) {
        const auto& r = heat_rows[i];
        out << "      {\n";
        out << "        \"N\": " << r.grid_n << ",\n";
        out << "        \"dx\": " << json_num(r.dx) << ",\n";
        out << "        \"dt\": " << json_num(r.dt) << ",\n";
        out << "        \"steps\": " << r.steps << ",\n";
        out << "        \"l2_error\": " << json_num(r.l2_error) << ",\n";
        out << "        \"linf_error\": " << json_num(r.linf_error) << ",\n";
        out << "        \"elapsed_ms\": " << json_num(r.elapsed_ms) << ",\n";
        out << "        \"million_cell_updates_per_sec\": " << json_num(r.cell_updates_per_sec / 1e6) << "\n";
        out << "      }" << (i + 1 < heat_rows.size() ? "," : "") << "\n";
    }
    out << "    ]\n";
    out << "  },\n";

    out << "  \"gray_scott_rd2d\": {\n";
    out << "    \"grid\": \"64x64\",\n";
    out << "    \"du\": " << json_num(gs_cfg.du) << ",\n";
    out << "    \"dv\": " << json_num(gs_cfg.dv) << ",\n";
    out << "    \"feed\": " << json_num(gs_cfg.feed) << ",\n";
    out << "    \"kill\": " << json_num(gs_cfg.kill) << ",\n";
    out << "    \"steps\": " << gs_steps << ",\n";
    out << "    \"u_min\": " << json_num(gs_res.u_min) << ",\n";
    out << "    \"u_max\": " << json_num(gs_res.u_max) << ",\n";
    out << "    \"v_min\": " << json_num(gs_res.v_min) << ",\n";
    out << "    \"v_max\": " << json_num(gs_res.v_max) << ",\n";
    out << "    \"v_mean\": " << json_num(gs_res.v_mean) << ",\n";
    out << "    \"v_std\": " << json_num(gs_res.v_std) << ",\n";
    out << "    \"elapsed_ms\": " << json_num(gs_ms) << ",\n";
    out << "    \"million_cell_updates_per_sec\": " << json_num(gs_cell_ups / 1e6) << "\n";
    out << "  }\n";
    out << "}\n";
    out.close();

    std::cout << "[Wave 10A Bench] Wrote " << out_path
              << " | SO4 norm error after " << kCompositions << " compositions=" << composed.norm_sq
              << " | Heat2D_order=" << p_mean_l2
              << " (" << heat_rows.back().cell_updates_per_sec / 1e6 << " M cell-ups/s @ 64^2)"
              << " | GrayScott=" << gs_cell_ups / 1e6 << " M cell-ups/s (v_std=" << gs_res.v_std << ")\n";
    return 0;
}
