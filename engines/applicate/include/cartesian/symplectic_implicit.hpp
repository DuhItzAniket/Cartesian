#pragma once

#include "cartesian/symplectic.hpp"

#include <numbers>

namespace cartesian::applicate {

struct ImplicitOptions {
    int max_iterations = 60;       // fixed-point iterations per step before the step is declared failed
    uint64_t monitor_stride = 64;  // energy sampling interval
};

/// Gauss-Legendre collocation with 2 stages (order 4) or 3 stages (order 6). It is symplectic for ANY smooth
/// Hamiltonian H(q, p), separable or not, and is the integrator to use when the kinetic energy depends on q,
/// as for the double pendulum, where drift-kick splitting is not defined.
///
/// The tape has 2N inputs ordered q_0..q_{N-1}, p_0..p_{N-1}. The stage equations are solved by fixed-point
/// iteration until the update stops decreasing at rounding level; the method is symplectic only up to that
/// solution error. The state is advanced with compensated summation.
class GaussLegendreIntegrator {
public:
    GaussLegendreIntegrator(const CartesianTapeView& hamiltonian_qp, size_t dof, int order = 4, ImplicitOptions options = {})
        : dof_(dof),
          tableau_(tableau_for(order)),
          options_(options),
          energy_(hamiltonian_qp, 2 * dof),
          gradient_(hamiltonian_qp, 2 * dof),
          y_(2 * dof),
          carry_(2 * dof, 0.0),
          arg_(2 * dof),
          f_(tableau_.stages * 2 * dof),
          z_(tableau_.stages * 2 * dof) {
        if (dof == 0 || options.max_iterations < 1 || options.monitor_stride == 0) {
            throw std::invalid_argument("GaussLegendreIntegrator: dof, max_iterations and monitor_stride must be positive");
        }
    }

    [[nodiscard]] double energy(std::span<const double> q, std::span<const double> p) {
        load_state(q, p);
        return energy_of_state();
    }

    /// Integrate (q, p) in place. Throws std::runtime_error if the stage iteration fails to converge, which
    /// means dt is too large (or the field is not finite); q and p then keep their input values.
    NdofSummary integrate(std::span<double> q, std::span<double> p, double dt, uint64_t steps) {
        if (!std::isfinite(dt)) {
            throw std::invalid_argument("GaussLegendreIntegrator: dt must be finite");
        }
        load_state(q, p);
        std::fill(carry_.begin(), carry_.end(), 0.0);
        NdofSummary out;
        out.initial_energy = energy_of_state();
        out.final_energy = out.initial_energy;
        for (uint64_t s = 0; s < steps; ++s) {
            step(dt);
            if (s % options_.monitor_stride == 0 || s + 1 == steps) {
                out.final_energy = energy_of_state();
                out.max_energy_drift = nan_max(out.max_energy_drift, std::abs(out.final_energy - out.initial_energy));
            }
        }
        out.max_rel_energy_drift = out.max_energy_drift / std::abs(out.initial_energy);
        out.steps_executed = steps;
        std::copy_n(y_.begin(), dof_, q.begin());
        std::copy_n(y_.begin() + static_cast<std::ptrdiff_t>(dof_), dof_, p.begin());
        return out;
    }

private:
    struct Tableau {
        size_t stages;
        std::array<std::array<double, 3>, 3> a;
        std::array<double, 3> b;
    };

    static Tableau tableau_for(int order) {
        if (order == 4) {
            constexpr double r = std::numbers::sqrt3 / 6.0;
            return {2, {{{0.25, 0.25 - r, 0.0}, {0.25 + r, 0.25, 0.0}, {}}}, {0.5, 0.5, 0.0}};
        }
        if (order == 6) {
            constexpr double r = 3.8729833462074168852; // sqrt(15)
            return {3,
                    {{{5.0 / 36.0, 2.0 / 9.0 - r / 15.0, 5.0 / 36.0 - r / 30.0},
                      {5.0 / 36.0 + r / 24.0, 2.0 / 9.0, 5.0 / 36.0 - r / 24.0},
                      {5.0 / 36.0 + r / 30.0, 2.0 / 9.0 + r / 15.0, 5.0 / 36.0}}},
                    {5.0 / 18.0, 4.0 / 9.0, 5.0 / 18.0}};
        }
        throw std::invalid_argument("GaussLegendreIntegrator: order must be 4 or 6");
    }

    void load_state(std::span<const double> q, std::span<const double> p) {
        if (q.size() != dof_ || p.size() != dof_) {
            throw std::invalid_argument("GaussLegendreIntegrator: q and p must have length dof");
        }
        std::copy(q.begin(), q.end(), y_.begin());
        std::copy(p.begin(), p.end(), y_.begin() + static_cast<std::ptrdiff_t>(dof_));
    }

    [[nodiscard]] double energy_of_state() noexcept {
        return energy_([&](uint32_t k, size_t) noexcept { return y_[k]; }).c[0][0];
    }

    /// For every stage s: f_s = J grad H(y + z_s), i.e. dq/dt = dH/dp, dp/dt = -dH/dq.
    void evaluate_field() noexcept {
        const size_t m = 2 * dof_;
        for (size_t s = 0; s < tableau_.stages; ++s) {
            for (size_t i = 0; i < m; ++i) {
                arg_[i] = y_[i] + z_[s * m + i];
            }
            double* f = f_.data() + s * m;
            for (size_t i = 0; i < m; ++i) {
                const double g =
                    gradient_([&](uint32_t k, size_t) noexcept { return Dual{arg_[k], (k == i) ? 1.0 : 0.0}; }).c[1][0];
                if (i < dof_) {
                    f[i + dof_] = -g;
                } else {
                    f[i - dof_] = g;
                }
            }
        }
    }

    void step(double dt) {
        const size_t m = 2 * dof_;
        const size_t stages = tableau_.stages;
        std::fill(z_.begin(), z_.end(), 0.0);
        double previous = std::numeric_limits<double>::infinity();
        bool converged = false;
        for (int it = 0; it < options_.max_iterations && !converged; ++it) {
            evaluate_field();
            double change = 0.0;
            double scale = 0.0;
            for (size_t s = 0; s < stages; ++s) {
                for (size_t i = 0; i < m; ++i) {
                    double sum = 0.0;
                    for (size_t r = 0; r < stages; ++r) {
                        sum += tableau_.a[s][r] * f_[r * m + i];
                    }
                    const double z = dt * sum;
                    change = nan_max(change, std::abs(z - z_[s * m + i]));
                    scale = nan_max(scale, std::abs(y_[i]) + std::abs(z));
                    z_[s * m + i] = z;
                }
            }
            if (change != change) {
                break;
            }
            // Converged once the update is at rounding level and no longer shrinking.
            converged = change == 0.0 || (change <= 1e-14 * scale && change >= previous);
            previous = change;
        }
        if (!converged) {
            throw std::runtime_error("GaussLegendreIntegrator: stage iteration did not converge; reduce dt");
        }
        evaluate_field();
        for (size_t i = 0; i < m; ++i) {
            double sum = 0.0;
            for (size_t s = 0; s < stages; ++s) {
                sum += tableau_.b[s] * f_[s * m + i];
            }
            const double inc = dt * sum + carry_[i];
            const double next = y_[i] + inc;
            carry_[i] = inc - (next - y_[i]);
            y_[i] = next;
        }
    }

    size_t dof_;
    Tableau tableau_;
    ImplicitOptions options_;
    TapeEvaluator<double, 1> energy_;
    TapeEvaluator<Dual, 1> gradient_;
    std::vector<double> y_;
    std::vector<double> carry_;
    std::vector<double> arg_;
    std::vector<double> f_; // stages x 2N
    std::vector<double> z_; // stages x 2N
};

} // namespace cartesian::applicate
