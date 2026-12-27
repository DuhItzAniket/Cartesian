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
#include <vector>

namespace cartesian::applicate {

enum class MaxwellBC2D : uint8_t {
    PEC,      // Perfect Electric Conductor cavity: E_z = 0 on boundary walls
    Periodic, // Periodic torus domain
};

struct Maxwell2DConfig {
    size_t nx = 64;             // Number of grid cells along x
    size_t ny = 64;             // Number of grid cells along y
    double lx = 1.0;            // Domain width L_x
    double ly = 1.0;            // Domain height L_y
    double epsilon = 1.0;       // Permittivity (epsilon > 0)
    double mu = 1.0;            // Permeability (mu > 0)
    MaxwellBC2D bc = MaxwellBC2D::PEC;
};

struct Maxwell2DSummary {
    double final_time = 0.0;
    double initial_energy = 0.0;
    double final_energy = 0.0;
    double max_energy_drift = 0.0;
    double initial_shadow_energy = 0.0;
    double final_shadow_energy = 0.0;
    double max_shadow_energy_drift = 0.0;
    double courant_number = 0.0;
    uint64_t steps_executed = 0;
};

/// Staggered Yee-Lattice Leapfrog FDTD Solver for 2D TMz Maxwell Equations:
///   dE_z/dt = (1 / eps) * (dH_y/dx - dH_x/dy)
///   dH_x/dt = -(1 / mu) * dE_z/dy
///   dH_y/dt = +(1 / mu) * dE_z/dx
///
/// Uses synchronized half-step H / full-step E / half-step H leapfrog (equivalent to
/// classical Yee FDTD at half-integer magnetic steps while exposing synchronized (E^n, H^n)
/// at integer times). Discrete curl operators satisfy exact skew-adjointness C_H = C_E^T,
/// so the scheme conserves, up to rounding, the Yee shadow electromagnetic energy
///   U_shadow(E, H) = dx*dy * [ 0.5*eps*||E||^2 + 0.5*mu*||H||^2 - (dt^2 / (8*mu))*||C_E E||^2 ]
/// whenever the 2D Courant stability condition c * dt * sqrt(1/dx^2 + 1/dy^2) < 1 holds.
class MaxwellYee2D {
public:
    explicit MaxwellYee2D(Maxwell2DConfig cfg)
        : cfg_(cfg),
          nx_(cfg.nx),
          ny_(cfg.ny),
          ez_nx_(cfg.bc == MaxwellBC2D::PEC ? cfg.nx + 1 : cfg.nx),
          ez_ny_(cfg.bc == MaxwellBC2D::PEC ? cfg.ny + 1 : cfg.ny),
          hx_nx_(cfg.bc == MaxwellBC2D::PEC ? cfg.nx + 1 : cfg.nx),
          hx_ny_(cfg.ny),
          hy_nx_(cfg.nx),
          hy_ny_(cfg.bc == MaxwellBC2D::PEC ? cfg.ny + 1 : cfg.ny),
          dx_(cfg.lx / static_cast<double>(cfg.nx)),
          dy_(cfg.ly / static_cast<double>(cfg.ny)),
          inv_dx_(1.0 / dx_),
          inv_dy_(1.0 / dy_),
          c_(1.0 / std::sqrt(cfg.epsilon * cfg.mu)),
          ez_(ez_nx_ * ez_ny_, 0.0),
          hx_(hx_nx_ * hx_ny_, 0.0),
          hy_(hy_nx_ * hy_ny_, 0.0) {
        if (nx_ < 2 || ny_ < 2) {
            throw std::invalid_argument("MaxwellYee2D requires nx >= 2 and ny >= 2");
        }
        if (!cfl::positive(cfg_.lx) || !cfl::positive(cfg_.ly)) {
            throw std::invalid_argument("MaxwellYee2D requires positive domain dimensions lx, ly");
        }
        if (!cfl::positive(cfg_.epsilon) || !cfl::positive(cfg_.mu)) {
            throw std::invalid_argument("MaxwellYee2D requires positive permittivity and permeability");
        }
    }

    [[nodiscard]] const Maxwell2DConfig& config() const noexcept { return cfg_; }
    [[nodiscard]] size_t nx() const noexcept { return nx_; }
    [[nodiscard]] size_t ny() const noexcept { return ny_; }
    [[nodiscard]] size_t ez_nx() const noexcept { return ez_nx_; }
    [[nodiscard]] size_t ez_ny() const noexcept { return ez_ny_; }
    [[nodiscard]] double dx() const noexcept { return dx_; }
    [[nodiscard]] double dy() const noexcept { return dy_; }
    [[nodiscard]] double wave_speed() const noexcept { return c_; }
    [[nodiscard]] double time() const noexcept { return time_; }
    [[nodiscard]] uint64_t step_count() const noexcept { return step_count_; }

    [[nodiscard]] double ez(size_t i, size_t j) const noexcept { return ez_[j * ez_nx_ + i]; }
    [[nodiscard]] double hx(size_t i, size_t j) const noexcept { return hx_[j * hx_nx_ + i]; }
    [[nodiscard]] double hy(size_t i, size_t j) const noexcept { return hy_[j * hy_nx_ + i]; }

    [[nodiscard]] std::span<const double> ez_field() const noexcept { return ez_; }
    [[nodiscard]] std::span<const double> hx_field() const noexcept { return hx_; }
    [[nodiscard]] std::span<const double> hy_field() const noexcept { return hy_; }

    /// Strict 2D Courant stability limit: dt_max = 1 / (c * sqrt(1/dx^2 + 1/dy^2)).
    [[nodiscard]] double max_stable_dt() const noexcept {
        return 1.0 / (c_ * std::sqrt(inv_dx_ * inv_dx_ + inv_dy_ * inv_dy_));
    }

    /// 2D Courant number S = c * dt * sqrt(1/dx^2 + 1/dy^2). Stable iff 0 < S < 1.
    [[nodiscard]] double courant_number(double dt) const noexcept {
        return c_ * dt * std::sqrt(inv_dx_ * inv_dx_ + inv_dy_ * inv_dy_);
    }

    [[nodiscard]] bool is_courant_stable(double dt) const noexcept {
        return (dt > 0.0) && std::isfinite(dt) && (courant_number(dt) < 1.0);
    }

    /// Continuum TM_{m,n} angular frequency omega = c * sqrt(kx^2 + ky^2).
    [[nodiscard]] static double continuum_omega(double kx, double ky, double c) noexcept {
        return c * std::sqrt(kx * kx + ky * ky);
    }

    /// Exact discrete Yee-FDTD angular dispersion frequency:
    ///   sin(omega_num * dt / 2) = (c * dt / 2) * sqrt((2/dx sin(kx dx / 2))^2 + (2/dy sin(ky dy / 2))^2).
    [[nodiscard]] static double discrete_yee_omega(
        double kx, double ky, double dx, double dy, double dt, double c) noexcept {
        const double sx = (2.0 / dx) * std::sin(0.5 * kx * dx);
        const double sy = (2.0 / dy) * std::sin(0.5 * ky * dy);
        const double arg = std::clamp(0.5 * c * dt * std::sqrt(sx * sx + sy * sy), -1.0, 1.0);
        return (2.0 / dt) * std::asin(arg);
    }

    /// Initialize an exact standing TM_{m,n} eigenmode with H_x = H_y = 0 at t = 0.
    /// - PEC cavity: E_z(x, y) = A * sin(m*pi*x/Lx) * sin(n*pi*y/Ly)
    /// - Periodic:   E_z(x, y) = A * cos(2*pi*m*x/Lx) * cos(2*pi*n*y/Ly)
    void init_tm_mode(int mode_x, int mode_y, double amplitude = 1.0) noexcept {
        std::fill(hx_.begin(), hx_.end(), 0.0);
        std::fill(hy_.begin(), hy_.end(), 0.0);

        if (cfg_.bc == MaxwellBC2D::PEC) {
            const double kx = std::numbers::pi * static_cast<double>(mode_x) / cfg_.lx;
            const double ky = std::numbers::pi * static_cast<double>(mode_y) / cfg_.ly;
            for (size_t j = 0; j < ez_ny_; ++j) {
                const bool yb = (j == 0 || j + 1 == ez_ny_);
                const double sy = yb ? 0.0 : std::sin(ky * static_cast<double>(j) * dy_);
                double* row = ez_.data() + j * ez_nx_;
                for (size_t i = 0; i < ez_nx_; ++i) {
                    const bool xb = (i == 0 || i + 1 == ez_nx_);
                    row[i] = (xb || yb) ? 0.0 : amplitude * std::sin(kx * static_cast<double>(i) * dx_) * sy;
                }
            }
        } else {
            const double kx = 2.0 * std::numbers::pi * static_cast<double>(mode_x) / cfg_.lx;
            const double ky = 2.0 * std::numbers::pi * static_cast<double>(mode_y) / cfg_.ly;
            for (size_t j = 0; j < ez_ny_; ++j) {
                const double cy = std::cos(ky * static_cast<double>(j) * dy_);
                double* row = ez_.data() + j * ez_nx_;
                for (size_t i = 0; i < ez_nx_; ++i) {
                    row[i] = amplitude * std::cos(kx * static_cast<double>(i) * dx_) * cy;
                }
            }
        }

        time_ = 0.0;
        step_count_ = 0;
    }

    /// Initialize a smooth Gaussian E_z electromagnetic pulse with zero initial magnetic field.
    void init_gaussian_ez(double x0, double y0, double sigma, double amplitude = 1.0) noexcept {
        std::fill(hx_.begin(), hx_.end(), 0.0);
        std::fill(hy_.begin(), hy_.end(), 0.0);
        const double inv_2s2 = 0.5 / (sigma * sigma);

        for (size_t j = 0; j < ez_ny_; ++j) {
            const bool yb = (cfg_.bc == MaxwellBC2D::PEC) && (j == 0 || j + 1 == ez_ny_);
            const double dyc = static_cast<double>(j) * dy_ - y0;
            double* row = ez_.data() + j * ez_nx_;
            for (size_t i = 0; i < ez_nx_; ++i) {
                const bool xb = (cfg_.bc == MaxwellBC2D::PEC) && (i == 0 || i + 1 == ez_nx_);
                if (xb || yb) {
                    row[i] = 0.0;
                } else {
                    const double dxc = static_cast<double>(i) * dx_ - x0;
                    row[i] = amplitude * std::exp(-(dxc * dxc + dyc * dyc) * inv_2s2);
                }
            }
        }

        time_ = 0.0;
        step_count_ = 0;
    }

    /// Advance the 2D TMz electromagnetic field by one synchronized Yee leapfrog step `dt`.
    void step(double dt) {
        if (!is_courant_stable(dt)) {
            throw std::invalid_argument("MaxwellYee2D::step violated 2D Courant stability condition");
        }
        step_unchecked(dt);
    }

    /// Evolve for `steps` Yee steps and return electromagnetic energy & Courant diagnostics.
    [[nodiscard]] Maxwell2DSummary evolve(double dt, uint64_t steps) {
        if (!is_courant_stable(dt)) {
            throw std::invalid_argument("MaxwellYee2D::evolve violated 2D Courant stability condition");
        }
        const double u0 = electromagnetic_energy();
        const double s0 = exact_yee_shadow_energy(dt);
        double max_u_drift = 0.0;
        double max_s_drift = 0.0;

        for (uint64_t s = 0; s < steps; ++s) {
            step_unchecked(dt);
            if ((s & 15ULL) == 0 || s + 1 == steps) {
                max_u_drift = nan_max(max_u_drift, std::abs(electromagnetic_energy() - u0));
                max_s_drift = nan_max(max_s_drift, std::abs(exact_yee_shadow_energy(dt) - s0));
            }
        }

        const double uf = electromagnetic_energy();
        const double sf = exact_yee_shadow_energy(dt);
        max_u_drift = nan_max(max_u_drift, std::abs(uf - u0));
        max_s_drift = nan_max(max_s_drift, std::abs(sf - s0));

        return Maxwell2DSummary{
            .final_time = time_,
            .initial_energy = u0,
            .final_energy = uf,
            .max_energy_drift = max_u_drift,
            .initial_shadow_energy = s0,
            .final_shadow_energy = sf,
            .max_shadow_energy_drift = max_s_drift,
            .courant_number = courant_number(dt),
            .steps_executed = steps,
        };
    }

    /// Discrete Poynting electromagnetic energy functional:
    ///   U = 0.5 * dx * dy * (eps * sum(E_z^2) + mu * sum(H_x^2 + H_y^2)).
    [[nodiscard]] double electromagnetic_energy() const noexcept {
        double ez_sq = 0.0;
        for (const double v : ez_) {
            ez_sq += v * v;
        }
        double hx_sq = 0.0;
        for (const double v : hx_) {
            hx_sq += v * v;
        }
        double hy_sq = 0.0;
        for (const double v : hy_) {
            hy_sq += v * v;
        }
        return 0.5 * (cfg_.epsilon * ez_sq + cfg_.mu * (hx_sq + hy_sq)) * (dx_ * dy_);
    }

    /// Exact modified (shadow) Yee leapfrog electromagnetic energy functional:
    ///   U_shadow(E, H) = U(E, H) - (dt^2 / (8 * mu)) * dx * dy * ||C_E E||^2.
    /// In exact arithmetic the scheme conserves this functional, so its drift measures rounding only, not accuracy.
    [[nodiscard]] double exact_yee_shadow_energy(double dt) const noexcept {
        const double u_phys = electromagnetic_energy();
        double curl_e_sq = 0.0;

        if (cfg_.bc == MaxwellBC2D::PEC) {
            // dE_z / dy on active H_x edges (1 <= i <= nx-1, 0 <= j <= ny-1)
            for (size_t j = 0; j < ny_; ++j) {
                const double* row = ez_.data() + j * ez_nx_;
                const double* row_p = ez_.data() + (j + 1) * ez_nx_;
                for (size_t i = 1; i < nx_; ++i) {
                    const double dey = (row_p[i] - row[i]) * inv_dy_;
                    curl_e_sq += dey * dey;
                }
            }
            // dE_z / dx on active H_y edges (0 <= i <= nx-1, 1 <= j <= ny-1)
            for (size_t j = 1; j < ny_; ++j) {
                const double* row = ez_.data() + j * ez_nx_;
                for (size_t i = 0; i < nx_; ++i) {
                    const double dex = (row[i + 1] - row[i]) * inv_dx_;
                    curl_e_sq += dex * dex;
                }
            }
        } else {
            for (size_t j = 0; j < ny_; ++j) {
                const size_t jp = (j + 1 == ny_) ? 0 : (j + 1);
                const double* row = ez_.data() + j * ez_nx_;
                const double* row_p = ez_.data() + jp * ez_nx_;
                for (size_t i = 0; i < nx_; ++i) {
                    const size_t ip = (i + 1 == nx_) ? 0 : (i + 1);
                    const double dey = (row_p[i] - row[i]) * inv_dy_;
                    const double dex = (row[ip] - row[i]) * inv_dx_;
                    curl_e_sq += dey * dey + dex * dex;
                }
            }
        }

        return u_phys - (dt * dt / (8.0 * cfg_.mu)) * curl_e_sq * (dx_ * dy_);
    }

private:
    void update_h_half(double half_dt) noexcept {
        const double chx = half_dt / (cfg_.mu * dy_);
        const double chy = half_dt / (cfg_.mu * dx_);

        if (cfg_.bc == MaxwellBC2D::PEC) {
            for (size_t j = 0; j < ny_; ++j) {
                const double* ez_row = ez_.data() + j * ez_nx_;
                const double* ez_next = ez_.data() + (j + 1) * ez_nx_;
                double* hx_row = hx_.data() + j * hx_nx_;
                for (size_t i = 1; i < nx_; ++i) {
                    hx_row[i] -= chx * (ez_next[i] - ez_row[i]);
                }
            }
            for (size_t j = 1; j < ny_; ++j) {
                const double* ez_row = ez_.data() + j * ez_nx_;
                double* hy_row = hy_.data() + j * hy_nx_;
                for (size_t i = 0; i < nx_; ++i) {
                    hy_row[i] += chy * (ez_row[i + 1] - ez_row[i]);
                }
            }
        } else {
            for (size_t j = 0; j < ny_; ++j) {
                const size_t jp = (j + 1 == ny_) ? 0 : (j + 1);
                const double* ez_row = ez_.data() + j * ez_nx_;
                const double* ez_next = ez_.data() + jp * ez_nx_;
                double* hx_row = hx_.data() + j * hx_nx_;
                double* hy_row = hy_.data() + j * hy_nx_;
                for (size_t i = 0; i + 1 < nx_; ++i) {
                    hx_row[i] -= chx * (ez_next[i] - ez_row[i]);
                    hy_row[i] += chy * (ez_row[i + 1] - ez_row[i]);
                }
                const size_t last = nx_ - 1;
                hx_row[last] -= chx * (ez_next[last] - ez_row[last]);
                hy_row[last] += chy * (ez_row[0] - ez_row[last]);
            }
        }
    }

    void update_e_full(double dt) noexcept {
        const double cex = dt / (cfg_.epsilon * dx_);
        const double cey = dt / (cfg_.epsilon * dy_);

        if (cfg_.bc == MaxwellBC2D::PEC) {
            for (size_t j = 1; j < ny_; ++j) {
                double* ez_row = ez_.data() + j * ez_nx_;
                const double* hx_curr = hx_.data() + j * hx_nx_;
                const double* hx_prev = hx_.data() + (j - 1) * hx_nx_;
                const double* hy_row = hy_.data() + j * hy_nx_;
                for (size_t i = 1; i < nx_; ++i) {
                    ez_row[i] += cex * (hy_row[i] - hy_row[i - 1]) -
                                 cey * (hx_curr[i] - hx_prev[i]);
                }
            }
        } else {
            for (size_t j = 0; j < ny_; ++j) {
                const size_t jm = (j == 0) ? (ny_ - 1) : (j - 1);
                double* ez_row = ez_.data() + j * ez_nx_;
                const double* hx_curr = hx_.data() + j * hx_nx_;
                const double* hx_prev = hx_.data() + jm * hx_nx_;
                const double* hy_row = hy_.data() + j * hy_nx_;

                ez_row[0] += cex * (hy_row[0] - hy_row[nx_ - 1]) -
                             cey * (hx_curr[0] - hx_prev[0]);
                for (size_t i = 1; i < nx_; ++i) {
                    ez_row[i] += cex * (hy_row[i] - hy_row[i - 1]) -
                                 cey * (hx_curr[i] - hx_prev[i]);
                }
            }
        }
    }

    void step_unchecked(double dt) noexcept {
        const double half_dt = 0.5 * dt;
        update_h_half(half_dt);
        update_e_full(dt);
        update_h_half(half_dt);
        time_ += dt;
        ++step_count_;
    }

    Maxwell2DConfig cfg_;
    size_t nx_;
    size_t ny_;
    size_t ez_nx_;
    size_t ez_ny_;
    size_t hx_nx_;
    size_t hx_ny_;
    size_t hy_nx_;
    size_t hy_ny_;
    double dx_;
    double dy_;
    double inv_dx_;
    double inv_dy_;
    double c_;
    std::vector<double> ez_;
    std::vector<double> hx_;
    std::vector<double> hy_;
    double time_ = 0.0;
    uint64_t step_count_ = 0;
};

} // namespace cartesian::applicate
