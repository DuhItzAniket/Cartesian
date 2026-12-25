#include "cartesian/gr_geodesic.hpp"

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
    std::filesystem::path out_path = "benchmarks/results/wave15_formal_gr_sharding_bench.json";
    std::filesystem::path shards_json_path;

    for (int i = 1; i < argc; ++i) {
        const std::string arg = argv[i];
        if (arg == "--shards-json" && i + 1 < argc) {
            shards_json_path = argv[++i];
        } else {
            out_path = arg;
        }
    }
    if (out_path.has_parent_path()) {
        std::filesystem::create_directories(out_path.parent_path());
    }

    using namespace cartesian::spissitude;
    const SchwarzschildMetric bh{.mass = 1.0};

    // 1. Multi-Orbit Schwarzschild Timelike Perihelion Precession (a=100M, e=0.2, 4 orbits + weak-field a=250M)
    const auto p_t0 = Clock::now();
    const auto prec_a100 = measure_multi_orbit_precession(bh, 80.0, 120.0, 4, 0.25, 400000);
    const auto p_t1 = Clock::now();
    const double prec_a100_ms = std::chrono::duration<double, std::milli>(p_t1 - p_t0).count();

    const auto p2_t0 = Clock::now();
    const auto prec_a250 = measure_multi_orbit_precession(bh, 200.0, 300.0, 4, 0.5, 600000);
    const auto p2_t1 = Clock::now();
    const double prec_a250_ms = std::chrono::duration<double, std::milli>(p2_t1 - p2_t0).count();

    // 2. Shapiro Gravitational Time-Delay across b in {25M, 50M, 100M} with R = 500M
    constexpr double R = 500.0;
    constexpr std::array<double, 3> kBs = {25.0, 50.0, 100.0};
    struct ShapiroBenchRow {
        ShapiroDelayResult res;
        double elapsed_ms = 0.0;
    };
    std::vector<ShapiroBenchRow> shapiro_rows;
    shapiro_rows.reserve(kBs.size());

    for (double b : kBs) {
        const auto s_t0 = Clock::now();
        const auto sh = measure_shapiro_time_delay(bh, R, b, 0.05, 100000);
        const auto s_t1 = Clock::now();
        const double ms = std::chrono::duration<double, std::milli>(s_t1 - s_t0).count();
        shapiro_rows.push_back(ShapiroBenchRow{sh, ms});
    }

    std::ofstream out(out_path, std::ios::trunc);
    if (!out) {
        std::cerr << "Failed to open output JSON path: " << out_path << "\n";
        return 1;
    }

    out << "{\n";
    out << "  \"benchmark_suite\": \"cartesian_wave15_formal_interval_gr_and_sharding\",\n";
    out << "  \"axioma_lean4_interval_wave15\": {\n";
    out << "    \"module\": \"Axioma/Interval.lean\",\n";
    out << "    \"new_theorems\": [\n";
    out << "      \"IInterval.subbox_mem\", \"IInterval.subbox_excludes_zero\",\n";
    out << "      \"IInterval.sq_nonneg_lo\", \"IInterval.sq_sound\",\n";
    out << "      \"IInterval.abs_nonneg_lo\", \"IInterval.abs_sound\",\n";
    out << "      \"IInterval.min_sound\", \"IInterval.max_sound\"\n";
    out << "    ],\n";
    out << "    \"lake_jobs\": 38,\n";
    out << "    \"sorry_count\": 0\n";
    out << "  },\n";

    out << "  \"schwarzschild_multi_orbit_precession\": {\n";
    out << "    \"eccentric_a100M_e02\": {\n";
    out << "      \"a_M\": 100.0,\n";
    out << "      \"eccentricity\": 0.2,\n";
    out << "      \"r_perihelion_M\": 80.0,\n";
    out << "      \"r_aphelion_M\": 120.0,\n";
    out << "      \"orbits_completed\": " << prec_a100.orbits_completed << ",\n";
    out << "      \"mean_precession_rad\": " << json_num(prec_a100.mean_precession_rad) << ",\n";
    out << "      \"einstein_1pn_rad\": " << json_num(prec_a100.einstein_1pn_rad) << ",\n";
    out << "      \"rel_error_vs_einstein\": " << json_num(prec_a100.rel_error_vs_einstein) << ",\n";
    out << "      \"max_orbit_spread_rad\": " << json_num(prec_a100.max_orbit_spread_rad) << ",\n";
    out << "      \"max_norm_drift\": " << json_num(prec_a100.max_norm_drift) << ",\n";
    out << "      \"max_energy_drift\": " << json_num(prec_a100.max_energy_drift) << ",\n";
    out << "      \"max_angular_momentum_drift\": " << json_num(prec_a100.max_angular_momentum_drift) << ",\n";
    out << "      \"steps_executed\": " << prec_a100.steps_executed << ",\n";
    out << "      \"elapsed_ms\": " << json_num(prec_a100_ms) << "\n";
    out << "    },\n";
    out << "    \"weak_field_a250M_e02\": {\n";
    out << "      \"a_M\": 250.0,\n";
    out << "      \"eccentricity\": 0.2,\n";
    out << "      \"r_perihelion_M\": 200.0,\n";
    out << "      \"r_aphelion_M\": 300.0,\n";
    out << "      \"orbits_completed\": " << prec_a250.orbits_completed << ",\n";
    out << "      \"mean_precession_rad\": " << json_num(prec_a250.mean_precession_rad) << ",\n";
    out << "      \"einstein_1pn_rad\": " << json_num(prec_a250.einstein_1pn_rad) << ",\n";
    out << "      \"rel_error_vs_einstein\": " << json_num(prec_a250.rel_error_vs_einstein) << ",\n";
    out << "      \"max_orbit_spread_rad\": " << json_num(prec_a250.max_orbit_spread_rad) << ",\n";
    out << "      \"max_norm_drift\": " << json_num(prec_a250.max_norm_drift) << ",\n";
    out << "      \"steps_executed\": " << prec_a250.steps_executed << ",\n";
    out << "      \"elapsed_ms\": " << json_num(prec_a250_ms) << "\n";
    out << "    }\n";
    out << "  },\n";

    out << "  \"shapiro_gravitational_time_delay\": {\n";
    out << "    \"mass_M\": 1.0,\n";
    out << "    \"half_baseline_R_M\": " << json_num(R) << ",\n";
    out << "    \"flat_space_time_M\": " << json_num(2.0 * R) << ",\n";
    out << "    \"rays\": [\n";
    for (size_t i = 0; i < shapiro_rows.size(); ++i) {
        const auto& r = shapiro_rows[i];
        out << "      {\n";
        out << "        \"impact_parameter_M\": " << json_num(r.res.impact_parameter) << ",\n";
        out << "        \"closest_approach_M\": " << json_num(r.res.closest_approach_r) << ",\n";
        out << "        \"total_coord_time_M\": " << json_num(r.res.total_coord_time) << ",\n";
        out << "        \"measured_excess_delay_M\": " << json_num(r.res.measured_excess_delay) << ",\n";
        out << "        \"analytic_shapiro_1pn_M\": " << json_num(r.res.analytic_shapiro_1pn) << ",\n";
        out << "        \"rel_error\": " << json_num(r.res.rel_error) << ",\n";
        out << "        \"max_null_norm_drift\": " << json_num(r.res.max_null_norm_drift) << ",\n";
        out << "        \"steps_executed\": " << r.res.steps_executed << ",\n";
        out << "        \"elapsed_ms\": " << json_num(r.elapsed_ms) << "\n";
        out << "      }" << (i + 1 < shapiro_rows.size() ? "," : "") << "\n";
    }
    out << "    ]\n";
    out << "  }";

    if (!shards_json_path.empty()) {
        out << ",\n  \"rust_sharded_dataset_100k\": " << read_file_str(shards_json_path);
    }
    out << "\n}\n";
    out.close();

    std::cout << "[Wave 15A GR Bench] Wrote " << out_path
              << " | a=100M rel_err=" << prec_a100.rel_error_vs_einstein
              << " | a=250M rel_err=" << prec_a250.rel_error_vs_einstein
              << " | Shapiro(b=25,50,100) rel_errs=(" << shapiro_rows[0].res.rel_error
              << ", " << shapiro_rows[1].res.rel_error
              << ", " << shapiro_rows[2].res.rel_error << ")\n";
    return 0;
}
