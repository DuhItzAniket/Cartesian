// Measures the Phase 3 verification gates (issues 8 and 9) through the library code paths:
//   - tape VM throughput in instructions per second (gate: 2.5e8 per core), one point at a time and batched;
//   - relative energy drift over 1e6 steps at dt = 1e-3 (gate: 1e-10);
//   - split-step norm error over 50,000 steps (gate: 1e-12).
// Usage: bench_applicate_gates [out.json]. Without an argument the JSON goes to stdout.
// Everything except the "throughput" object is deterministic for a given compiler and platform. Run the
// throughput part on an idle machine before quoting it.

#include "cartesian/pde_quantum.hpp"
#include "cartesian/symplectic.hpp"
#include "cartesian/symplectic_implicit.hpp"
#include "tape_builder.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

using namespace cartesian::applicate;
using namespace cartesian::applicate::testing;

namespace {

std::string num(double v) {
    if (!std::isfinite(v)) {
        return "null";
    }
    std::ostringstream s;
    s << std::setprecision(12) << v;
    return s.str();
}

/// Best of several repetitions of `work`, in instructions per second.
template <class F>
double instructions_per_second(double instructions, F&& work) {
    double best = 0.0;
    for (int rep = 0; rep < 7; ++rep) {
        const auto t0 = std::chrono::steady_clock::now();
        work();
        const std::chrono::duration<double> dt = std::chrono::steady_clock::now() - t0;
        best = std::max(best, instructions / dt.count());
    }
    return best;
}

std::string throughput_row(const char* name, const CartesianTapeView& tape, size_t inputs) {
    constexpr size_t points = 4096;
    constexpr size_t rounds = 50;
    std::vector<double> x(inputs * points);
    for (size_t i = 0; i < x.size(); ++i) {
        x[i] = 0.1 + 1.3 * static_cast<double>((i * 2654435761U) % 1000) / 1000.0;
    }
    std::vector<double> out(points);
    double sink = 0.0;
    const double total = static_cast<double>(tape.num_instrs * points * rounds);
    std::vector<double> at(inputs);
    const double single = instructions_per_second(total, [&] {
        for (size_t r = 0; r < rounds; ++r) {
            for (size_t i = 0; i < points; ++i) {
                for (size_t d = 0; d < inputs; ++d) at[d] = x[d * points + i];
                sink += eval_scalar(tape, at);
            }
        }
    });
    const double batch = instructions_per_second(total, [&] {
        for (size_t r = 0; r < rounds; ++r) {
            eval_scalar_batch(tape, inputs, x, out);
            sink += out[r];
        }
    });
    std::ostringstream s;
    s << "      {\"tape\": \"" << name << "\", \"instructions\": " << tape.num_instrs
      << ", \"scalar_instr_per_sec\": " << num(single) << ", \"batch8_instr_per_sec\": " << num(batch)
      << ", \"checksum_finite\": " << (std::isfinite(sink) ? "true" : "false") << "}";
    return s.str();
}

struct DriftCase {
    const char* name;
    const char* method;
    double drift;
};

} // namespace

int main(int argc, char** argv) {
    const OwnedTape t1([](TapeBuilder& b) { return half_sum_of_squares(b, 1); });
    const OwnedTape t2([](TapeBuilder& b) { return half_sum_of_squares(b, 2); });
    const OwnedTape kepler(kepler_potential);
    const OwnedTape henon(henon_heiles_potential);
    const OwnedTape pendulum([](TapeBuilder& b) { return b.constant(1.0) - cos(b.input(0)); });
    const OwnedTape double_pendulum([](TapeBuilder& b) { return double_pendulum_hamiltonian(b, 9.81); });

    std::ostringstream out;
    out << "{\n  \"benchmark_suite\": \"cartesian_applicate_phase3_gates\",\n";
    out << "  \"throughput\": {\n    \"gate_instr_per_sec\": 2.5e8,\n    \"rows\": [\n";
    out << throughput_row("henon_heiles_potential (arithmetic only)", henon, 2) << ",\n";
    out << throughput_row("kepler_potential (sqrt, div)", kepler, 2) << ",\n";
    out << throughput_row("double_pendulum_hamiltonian (4 trigonometric)", double_pendulum, 4) << "\n    ]\n  },\n";

    std::vector<DriftCase> rows;
    const auto separable = [&](const char* name, const CartesianTapeView& t, const CartesianTapeView& v,
                               std::vector<double> q, std::vector<double> p) {
        rows.push_back({name, "yoshida4",
                        integrate_separable(t, v, SymplecticMethod::Yoshida4, q, p, 1e-3, 1'000'000).max_rel_energy_drift});
    };
    separable("pendulum q0=1.5 p0=0.25", t1, pendulum, {1.5}, {0.25});
    for (const double e : {0.1, 0.3, 0.6}) {
        separable(e == 0.1 ? "kepler e=0.1" : (e == 0.3 ? "kepler e=0.3" : "kepler e=0.6"), t2, kepler, {1.0 - e, 0.0},
                  {0.0, std::sqrt((1.0 + e) / (1.0 - e))});
    }
    separable("henon_heiles E=1/12", t2, henon, {0.0, 0.1}, {std::sqrt(1.0 / 6.0 - 0.01 + 0.002 / 3.0), 0.0});
    for (const int order : {4, 6}) {
        std::vector<double> q = {2.0, 2.5};
        std::vector<double> p = {0.0, 0.0};
        rows.push_back({"double_pendulum theta=(2,2.5) g=9.81", order == 4 ? "gauss_legendre4" : "gauss_legendre6",
                        GaussLegendreIntegrator(double_pendulum, 2, order).integrate(q, p, 1e-3, 1'000'000).max_rel_energy_drift});
    }
    out << "  \"energy_drift_1e6_steps_dt_1e-3\": {\n    \"gate\": 1e-10,\n    \"energy_sampled_every\": 64,\n    \"rows\": [\n";
    for (size_t i = 0; i < rows.size(); ++i) {
        out << "      {\"system\": \"" << rows[i].name << "\", \"method\": \"" << rows[i].method
            << "\", \"max_rel_energy_drift\": " << num(rows[i].drift)
            << ", \"meets_gate\": " << (rows[i].drift < 1e-10 ? "true" : "false") << "}" << (i + 1 < rows.size() ? "," : "")
            << "\n";
    }
    out << "    ]\n  },\n  \"ssfm_norm_error_50000_steps\": {\n    \"gate\": 1e-12,\n    \"rows\": [\n";
    bool first = true;
    for (const double g : {0.0, 1.0}) {
        for (const size_t n : {size_t{64}, size_t{256}, size_t{1024}}) {
            QuantumSplitStep1D s(n, -10.0, 10.0, t1, g);
            s.init_gaussian_wavepacket(-1.5, 0.8, 2.0);
            const double dt = std::min(0.01, 0.9 * s.max_stable_dt());
            double worst = 0.0;
            for (int i = 1; i <= 50'000; ++i) {
                s.step(dt);
                if (i % 100 == 0) worst = nan_max(worst, std::abs(s.probability_norm() - 1.0));
            }
            out << (first ? "" : ",\n") << "      {\"n\": " << n << ", \"dt\": " << num(dt) << ", \"g\": " << num(g)
                << ", \"max_abs_norm_minus_1\": " << num(worst) << ", \"meets_gate\": " << (worst < 1e-12 ? "true" : "false")
                << "}";
            first = false;
        }
    }
    out << "\n    ]\n  }\n}\n";

    if (argc < 2) {
        std::cout << out.str();
        return 0;
    }
    std::ofstream file(argv[1], std::ios::trunc);
    file << out.str();
    if (!file.flush()) {
        std::cerr << "Failed to write " << argv[1] << "\n";
        return 1;
    }
    std::cout << "[Applicate gates] Wrote " << argv[1] << "\n";
    return 0;
}
