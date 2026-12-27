#pragma once

#include "cartesian/cfl.hpp"
#include "cartesian/numerics.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <numbers>
#include <span>
#include <stdexcept>
#include <utility>
#include <vector>

namespace cartesian::applicate {

struct Burgers2DConfig {
    size_t nx = 32; // periodic grid on [0, 2*pi)^2
    size_t ny = 32;
    double viscosity = 0.05;
};

/// 2D viscous Burgers system on the periodic square:
///   u_t + u u_x + v u_y = nu lap(u),   v_t + u v_x + v v_y = nu lap(v).
/// Centred second-order differences and classical RK4. There is no shock capturing: the viscous layer of
/// width ~ nu / |jump| must be resolved by the grid. If it is not, the solution oscillates and can grow without
/// bound at any dt, because the centred advective form has no discrete energy bound; `step_rk4` then throws once
/// the field stops being finite or outgrows dt.
class Burgers2DSolver {
public:
    explicit Burgers2DSolver(const Burgers2DConfig& cfg)
        : cfg_(validated(cfg)),
          hx_(2.0 * std::numbers::pi / static_cast<double>(cfg.nx)),
          hy_(2.0 * std::numbers::pi / static_cast<double>(cfg.ny)),
          total_(cfg.nx * cfg.ny),
          state_(2 * total_, 0.0),
          stage_(2 * total_, 0.0),
          rate_(2 * total_, 0.0),
          sum_(2 * total_, 0.0) {}

    [[nodiscard]] double hx() const noexcept { return hx_; }
    [[nodiscard]] double hy() const noexcept { return hy_; }
    [[nodiscard]] double time() const noexcept { return time_; }
    [[nodiscard]] std::span<const double> u_field() const noexcept { return {state_.data(), total_}; }
    [[nodiscard]] std::span<const double> v_field() const noexcept { return {state_.data() + total_, total_}; }

    template <class FU, class FV>
    void set_initial(FU&& fu, FV&& fv) {
        for (size_t j = 0; j < cfg_.ny; ++j) {
            for (size_t i = 0; i < cfg_.nx; ++i) {
                const double x = static_cast<double>(i) * hx_;
                const double y = static_cast<double>(j) * hy_;
                state_[j * cfg_.nx + i] = fu(x, y);
                state_[total_ + j * cfg_.nx + i] = fv(x, y);
            }
        }
        time_ = 0.0;
    }

    /// RK4 advection-diffusion limit for the current field, using the smaller grid spacing.
    [[nodiscard]] double max_stable_dt() const noexcept {
        return cfl::advection_diffusion_rk4_2d(
            std::min(hx_, hy_), cfg_.viscosity, max_abs(u_field()) + max_abs(v_field()));
    }
    [[nodiscard]] bool is_stable(double dt) const noexcept { return cfl::accepts(dt, max_stable_dt(), false); }

    void step_rk4(double dt) {
        if (!is_stable(dt)) {
            throw std::invalid_argument("Burgers2DSolver: dt exceeds the RK4 advection-diffusion limit or the field is not finite");
        }
        const double b[4] = {dt / 6.0, dt / 3.0, dt / 3.0, dt / 6.0};
        const double a[3] = {0.5 * dt, 0.5 * dt, dt};
        stage_ = state_;
        sum_ = state_;
        for (int s = 0; s < 4; ++s) {
            compute_rate(stage_);
            for (size_t k = 0; k < sum_.size(); ++k) {
                sum_[k] += b[s] * rate_[k];
            }
            if (s < 3) {
                for (size_t k = 0; k < stage_.size(); ++k) {
                    stage_[k] = state_[k] + a[s] * rate_[k];
                }
            }
        }
        state_.swap(sum_);
        time_ += dt;
    }

    void evolve_rk4(double dt, uint64_t steps) {
        for (uint64_t s = 0; s < steps; ++s) {
            step_rk4(dt);
        }
    }

    /// Root-mean-square error of (u, v) against exact solutions fu(x, y), fv(x, y).
    template <class FU, class FV>
    [[nodiscard]] double rms_error(FU&& fu, FV&& fv) const {
        double sum = 0.0;
        for (size_t j = 0; j < cfg_.ny; ++j) {
            for (size_t i = 0; i < cfg_.nx; ++i) {
                const double x = static_cast<double>(i) * hx_;
                const double y = static_cast<double>(j) * hy_;
                const double eu = state_[j * cfg_.nx + i] - fu(x, y);
                const double ev = state_[total_ + j * cfg_.nx + i] - fv(x, y);
                sum += eu * eu + ev * ev;
            }
        }
        return std::sqrt(sum / static_cast<double>(total_));
    }

private:
    static Burgers2DConfig validated(const Burgers2DConfig& cfg) {
        if (cfg.nx < 4 || cfg.ny < 4 || !cfl::positive(cfg.viscosity)) {
            throw std::invalid_argument("Burgers2DSolver requires nx, ny >= 4 and finite positive viscosity");
        }
        return cfg;
    }

    void compute_rate(const std::vector<double>& s) noexcept {
        const size_t nx = cfg_.nx;
        const double cx = 0.5 / hx_;
        const double cy = 0.5 / hy_;
        const double dx = cfg_.viscosity / (hx_ * hx_);
        const double dy = cfg_.viscosity / (hy_ * hy_);
        for (size_t comp = 0; comp < 2; ++comp) {
            const double* w = s.data() + comp * total_;
            for (size_t j = 0; j < cfg_.ny; ++j) {
                const size_t row = j * nx;
                const size_t south = ((j == 0) ? cfg_.ny - 1 : j - 1) * nx;
                const size_t north = ((j + 1 == cfg_.ny) ? 0 : j + 1) * nx;
                for (size_t i = 0; i < nx; ++i) {
                    const double west = w[row + ((i == 0) ? nx - 1 : i - 1)];
                    const double east = w[row + ((i + 1 == nx) ? 0 : i + 1)];
                    const double mid = w[row + i];
                    rate_[comp * total_ + row + i] =
                        -s[row + i] * (east - west) * cx - s[total_ + row + i] * (w[north + i] - w[south + i]) * cy +
                        dx * (east - 2.0 * mid + west) + dy * (w[north + i] - 2.0 * mid + w[south + i]);
                }
            }
        }
    }

    Burgers2DConfig cfg_;
    double hx_;
    double hy_;
    size_t total_;
    std::vector<double> state_; // u then v
    std::vector<double> stage_;
    std::vector<double> rate_;
    std::vector<double> sum_;
    double time_ = 0.0;
};

} // namespace cartesian::applicate
