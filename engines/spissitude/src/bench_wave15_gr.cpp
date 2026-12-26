#include "cartesian/chaos.hpp"
#include "cartesian/gr_geodesic.hpp"
#include "cartesian/kerr_geodesic.hpp"
#include "cartesian/schwarzschild_exact.hpp"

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
    out << "  \"benchmark_suite\": \"cartesian_wave15_gr_and_sharding\",\n";
    // Errors are relative to exact quadratures (schwarzschild_exact.hpp). The gap to the 1PN
    // formulas is their own truncation error, not an error of the integrator.
    const auto emit_orbit = [&](const char* name, double a, double rp, double ra,
                                const MultiOrbitPrecessionResult& r, double ms, bool comma) {
        const double exact = exact_perihelion_precession(bh, rp, ra);
        out << "    \"" << name << "\": {\n";
        out << "      \"a_M\": " << json_num(a) << ",\n";
        out << "      \"eccentricity\": 0.2,\n";
        out << "      \"r_perihelion_M\": " << json_num(rp) << ",\n";
        out << "      \"r_aphelion_M\": " << json_num(ra) << ",\n";
        out << "      \"orbits_completed\": " << r.orbits_completed << ",\n";
        out << "      \"mean_precession_rad\": " << json_num(r.mean_precession_rad) << ",\n";
        out << "      \"exact_precession_rad\": " << json_num(exact) << ",\n";
        out << "      \"rel_error_vs_exact\": " << json_num(std::abs(r.mean_precession_rad / exact - 1.0)) << ",\n";
        out << "      \"einstein_1pn_rad\": " << json_num(r.einstein_1pn_rad) << ",\n";
        out << "      \"gap_vs_1pn\": " << json_num(r.gap_vs_1pn) << ",\n";
        out << "      \"max_orbit_spread_rad\": " << json_num(r.max_orbit_spread_rad) << ",\n";
        out << "      \"max_norm_drift\": " << json_num(r.max_norm_drift) << ",\n";
        out << "      \"max_energy_drift\": " << json_num(r.max_energy_drift) << ",\n";
        out << "      \"max_angular_momentum_drift\": " << json_num(r.max_angular_momentum_drift) << ",\n";
        out << "      \"steps_executed\": " << r.steps_executed << ",\n";
        out << "      \"elapsed_ms\": " << json_num(ms) << "\n";
        out << "    }" << (comma ? "," : "") << "\n";
    };
    out << "  \"schwarzschild_multi_orbit_precession\": {\n";
    emit_orbit("eccentric_a100M_e02", 100.0, 80.0, 120.0, prec_a100, prec_a100_ms, true);
    emit_orbit("weak_field_a250M_e02", 250.0, 200.0, 300.0, prec_a250, prec_a250_ms, false);
    out << "  },\n";

    out << "  \"critical_impact_parameter\": {\n";
    out << "    \"method\": \"bisection on traced null rays from r = 40 M\",\n";
    const double b_num = bisect_critical_impact_parameter(bh, 40.0, 0.02, 200000);
    out << "    \"schwarzschild\": {\"dlambda\": 0.02, \"measured_M\": " << json_num(b_num)
        << ", \"abs_error_M\": " << json_num(std::abs(b_num - bh.critical_impact_parameter())) << "},\n";
    out << "    \"kerr\": [\n";
    constexpr std::array<double, 4> kSpins = {0.9, 0.998, 0.999, 0.9999};
    for (size_t i = 0; i < kSpins.size(); ++i) {
        const KerrMetric kerr{.mass = 1.0, .spin = kSpins[i]};
        const double pro = bisect_kerr_critical_impact_parameter(kerr, true, 40.0, 0.002, 200000);
        const double retro = bisect_kerr_critical_impact_parameter(kerr, false, 40.0, 0.002, 200000);
        out << "      {\"spin_M\": " << json_num(kSpins[i]) << ", \"dlambda\": 0.002, \"prograde_M\": " << json_num(pro)
            << ", \"prograde_rel_error\": " << json_num(std::abs(pro / kerr.prograde_critical_impact_parameter() - 1.0))
            << ", \"retrograde_M\": " << json_num(retro)
            << ", \"retrograde_rel_error\": " << json_num(std::abs(retro / kerr.retrograde_critical_impact_parameter() - 1.0))
            << "}" << (i + 1 < kSpins.size() ? "," : "") << "\n";
    }
    out << "    ]\n  },\n";

    // Finite-time Lyapunov exponents ln||DPhi_T||_F / T of Henon-Heiles orbits. A regular orbit has
    // exponent 0 and a finite-time value of order ln(T)/T; no ratio between orbits is meaningful.
    struct HenonHeilesOrbit {
        const char* name;
        double energy, y0, py0;
    };
    constexpr std::array<HenonHeilesOrbit, 6> kOrbits = {{
        {"regular_E1_12", 1.0 / 12.0, 0.1, 0.0},
        {"E1_6_a", 1.0 / 6.0, -0.1, 0.1},
        {"E1_6_b", 1.0 / 6.0, 0.0, 0.0},
        {"E1_6_c", 1.0 / 6.0, 0.1, 0.1},
        {"E1_6_d", 1.0 / 6.0, -0.2, 0.0},
        {"E1_6_e", 1.0 / 6.0, 0.2, -0.2},
    }};
    const std::vector<double> times{100.0, 300.0, 1000.0, 3000.0, 10000.0, 30000.0};
    out << "  \"henon_heiles_finite_time_lyapunov\": {\n";
    out << "    \"definition\": \"ln(Frobenius norm of the tangent map over time T) / T\",\n    \"dt\": 0.01,\n    \"orbits\": [\n";
    for (size_t i = 0; i < kOrbits.size(); ++i) {
        const HenonHeilesOrbit& o = kOrbits[i];
        const auto r = lyapunov_convergence(make_henon_heiles_state(o.energy, o.y0, o.py0), 0.01, times, 30);
        out << "      {\"name\": \"" << o.name << "\", \"energy\": " << json_num(o.energy) << ", \"y0\": " << json_num(o.y0)
            << ", \"py0\": " << json_num(o.py0) << ",\n       \"T\": [";
        for (size_t k = 0; k < times.size(); ++k) out << (k ? ", " : "") << json_num(times[k]);
        out << "],\n       \"lambda_T\": [";
        for (size_t k = 0; k < times.size(); ++k) out << (k ? ", " : "") << json_num(r.checkpoints[k].lambda);
        out << "],\n       \"block_mean\": " << json_num(r.block_mean) << ", \"block_standard_error\": " << json_num(r.block_standard_error)
            << ", \"blocks\": " << r.blocks_used << ", \"max_energy_drift\": " << json_num(r.max_energy_drift) << "}"
            << (i + 1 < kOrbits.size() ? "," : "") << "\n";
    }
    out << "    ]\n  },\n";

    out << "  \"shapiro_gravitational_time_delay\": {\n";
    out << "    \"definition\": \"coordinate time along the ray with impact parameter b between areal radii sqrt(R^2 + b^2), minus 2R\",\n";
    out << "    \"mass_M\": 1.0,\n";
    out << "    \"half_baseline_R_M\": " << json_num(R) << ",\n";
    out << "    \"flat_space_time_M\": " << json_num(2.0 * R) << ",\n";
    out << "    \"rays\": [\n";
    for (size_t i = 0; i < shapiro_rows.size(); ++i) {
        const auto& r = shapiro_rows[i];
        const double exact = exact_shapiro_delay(bh, R, r.res.impact_parameter);
        out << "      {\n";
        out << "        \"impact_parameter_M\": " << json_num(r.res.impact_parameter) << ",\n";
        out << "        \"closest_approach_M\": " << json_num(r.res.closest_approach_r) << ",\n";
        out << "        \"total_coord_time_M\": " << json_num(r.res.total_coord_time) << ",\n";
        out << "        \"measured_excess_delay_M\": " << json_num(r.res.measured_excess_delay) << ",\n";
        out << "        \"exact_excess_delay_M\": " << json_num(exact) << ",\n";
        out << "        \"abs_error_vs_exact_M\": " << json_num(std::abs(r.res.measured_excess_delay - exact)) << ",\n";
        out << "        \"analytic_shapiro_1pn_finite_R_M\": " << json_num(r.res.analytic_shapiro_1pn) << ",\n";
        out << "        \"gap_vs_1pn\": " << json_num(r.res.gap_vs_1pn) << ",\n";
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
              << " | gap of 1PN formula: a=100M " << prec_a100.gap_vs_1pn
              << ", a=250M " << prec_a250.gap_vs_1pn
              << " | b_crit error " << std::abs(b_num - bh.critical_impact_parameter()) << " M\n";
    return 0;
}
