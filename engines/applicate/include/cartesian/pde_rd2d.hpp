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

// ============================================================================
// 1. 2D Heat / Diffusion Explicit 5-Point Stencil Solver + O(dx^2) Verifier
// ============================================================================

struct Heat2DConfig {
    size_t nx = 32; // Number of grid cells along x (nodes 0..nx)
    size_t ny = 32; // Number of grid cells along y (nodes 0..ny)
    double lx = 1.0;
    double ly = 1.0;
    double diffusivity = 0.05; // D > 0 in u_t = D * (u_xx + u_yy)
};

struct HeatConvergenceRow {
    size_t grid_n = 0;
    double dx = 0.0;
    double dt = 0.0;
    uint64_t steps = 0;
    double l2_error = 0.0;
    double linf_error = 0.0;
    double elapsed_ms = 0.0;
    double cell_updates_per_sec = 0.0;
};

/// Explicit 5-point stencil 2D Heat / Diffusion solver with homogeneous Dirichlet
/// boundary conditions (`u = 0` on domain boundary) and exact manufactured-solution
/// verification for Fourier eigenmodes `exp(-pi^2 D (kx^2 + ky^2) t) sin(pi kx x) sin(pi ky y)`.
class Heat2DSolver {
public:
    explicit Heat2DSolver(Heat2DConfig cfg)
        : cfg_(cfg),
          nx_nodes_(cfg.nx + 1),
          ny_nodes_(cfg.ny + 1),
          dx_(cfg.lx / static_cast<double>(cfg.nx)),
          dy_(cfg.ly / static_cast<double>(cfg.ny)),
          inv_dx2_(1.0 / (dx_ * dx_)),
          inv_dy2_(1.0 / (dy_ * dy_)),
          u_(nx_nodes_ * ny_nodes_, 0.0),
          u_next_(nx_nodes_ * ny_nodes_, 0.0) {
        if (cfg_.nx < 2 || cfg_.ny < 2) {
            throw std::invalid_argument("Heat2DSolver requires nx >= 2 and ny >= 2");
        }
        if (!cfl::positive(cfg_.lx) || !cfl::positive(cfg_.ly) || !cfl::positive(cfg_.diffusivity)) {
            throw std::invalid_argument("Heat2DSolver requires positive lx, ly, and diffusivity");
        }
    }

    [[nodiscard]] double dx() const noexcept { return dx_; }
    [[nodiscard]] double dy() const noexcept { return dy_; }
    [[nodiscard]] size_t nx_nodes() const noexcept { return nx_nodes_; }
    [[nodiscard]] size_t ny_nodes() const noexcept { return ny_nodes_; }
    [[nodiscard]] double time() const noexcept { return time_; }
    [[nodiscard]] double u(size_t i, size_t j) const noexcept { return u_[j * nx_nodes_ + i]; }

    /// Strict 2D explicit diffusion stability bound: dt <= 1 / (2 D (1/dx^2 + 1/dy^2)).
    [[nodiscard]] double max_stable_dt() const noexcept {
        return 1.0 / (2.0 * cfg_.diffusivity * (inv_dx2_ + inv_dy2_));
    }

    [[nodiscard]] bool is_stable(double dt) const noexcept {
        return (dt > 0.0) && std::isfinite(dt) && (dt <= max_stable_dt() + 1e-15);
    }

    /// Analytical manufactured solution for Dirichlet Fourier mode (kx, ky) at (x, y, t):
    ///   u(x, y, t) = exp(-pi^2 * D * ((kx/Lx)^2 + (ky/Ly)^2) * t) * sin(pi*kx*x/Lx) * sin(pi*ky*y/Ly).
    [[nodiscard]] double exact_fourier_mode(int kx, int ky, double x, double y, double t) const noexcept {
        const double wx = std::numbers::pi * static_cast<double>(kx) / cfg_.lx;
        const double wy = std::numbers::pi * static_cast<double>(ky) / cfg_.ly;
        const double decay = std::exp(-cfg_.diffusivity * (wx * wx + wy * wy) * t);
        return decay * std::sin(wx * x) * std::sin(wy * y);
    }

    void init_fourier_mode(int kx, int ky) noexcept {
        for (size_t j = 0; j < ny_nodes_; ++j) {
            const bool yb = (j == 0 || j + 1 == ny_nodes_);
            const double y = static_cast<double>(j) * dy_;
            double* row = u_.data() + j * nx_nodes_;
            for (size_t i = 0; i < nx_nodes_; ++i) {
                const bool xb = (i == 0 || i + 1 == nx_nodes_);
                row[i] = (xb || yb) ? 0.0 : exact_fourier_mode(kx, ky, static_cast<double>(i) * dx_, y, 0.0);
            }
        }
        std::fill(u_next_.begin(), u_next_.end(), 0.0);
        time_ = 0.0;
    }

    /// Advance by one explicit 5-point stencil step (validated against diffusion stability bound).
    void step(double dt) {
        if (!is_stable(dt)) {
            throw std::invalid_argument("Heat2DSolver::step violated explicit 2D diffusion stability limit");
        }
        step_unchecked(dt);
    }

    void evolve(double dt, uint64_t steps) {
        if (!is_stable(dt)) {
            throw std::invalid_argument("Heat2DSolver::evolve violated explicit 2D diffusion stability limit");
        }
        for (uint64_t s = 0; s < steps; ++s) {
            step_unchecked(dt);
        }
    }

    /// Compute discrete L2 and Linf errors against analytical Fourier mode (kx, ky) at current time.
    [[nodiscard]] std::pair<double, double> fourier_mode_error(int kx, int ky) const noexcept {
        double sum_sq = 0.0;
        double max_err = 0.0;
        for (size_t j = 1; j + 1 < ny_nodes_; ++j) {
            const double y = static_cast<double>(j) * dy_;
            const double* row = u_.data() + j * nx_nodes_;
            for (size_t i = 1; i + 1 < nx_nodes_; ++i) {
                const double x = static_cast<double>(i) * dx_;
                const double err = std::abs(row[i] - exact_fourier_mode(kx, ky, x, y, time_));
                sum_sq += err * err;
                max_err = nan_max(max_err, err);
            }
        }
        return {std::sqrt(sum_sq * dx_ * dy_), max_err};
    }

private:
    void step_unchecked(double dt) noexcept {
        const double rx = cfg_.diffusivity * dt * inv_dx2_;
        const double ry = cfg_.diffusivity * dt * inv_dy2_;
        const double center = 1.0 - 2.0 * (rx + ry);

        for (size_t j = 1; j + 1 < ny_nodes_; ++j) {
            const double* row_m = u_.data() + (j - 1) * nx_nodes_;
            const double* row = u_.data() + j * nx_nodes_;
            const double* row_p = u_.data() + (j + 1) * nx_nodes_;
            double* dst = u_next_.data() + j * nx_nodes_;
            for (size_t i = 1; i + 1 < nx_nodes_; ++i) {
                dst[i] = center * row[i] + rx * (row[i - 1] + row[i + 1]) + ry * (row_m[i] + row_p[i]);
            }
        }
        u_.swap(u_next_);
        time_ += dt;
    }

    Heat2DConfig cfg_;
    size_t nx_nodes_;
    size_t ny_nodes_;
    double dx_;
    double dy_;
    double inv_dx2_;
    double inv_dy2_;
    std::vector<double> u_;
    std::vector<double> u_next_;
    double time_ = 0.0;
};

// ============================================================================
// 2. 2D Gray-Scott Nonlinear Reaction-Diffusion Pattern Formation Solver
// ============================================================================

struct GrayScott2DConfig {
    size_t nx = 64;
    size_t ny = 64;
    double dx = 1.0;
    double du = 0.16; // Activator/substrate diffusivity D_u
    double dv = 0.08; // Inhibitor/catalyst diffusivity D_v
    double feed = 0.035; // Feed rate F
    double kill = 0.060; // Kill rate k
};

struct GrayScott2DSummary {
    double final_time = 0.0;
    double u_min = 0.0;
    double u_max = 0.0;
    double v_min = 0.0;
    double v_max = 0.0;
    double v_mean = 0.0;
    double v_std = 0.0;
    uint64_t steps_executed = 0;
};

/// Cache-friendly C++23 2D Gray-Scott Reaction-Diffusion PDE Solver (periodic domain):
///   u_t = D_u * (u_xx + u_yy) - u * v^2 + F * (1 - u)
///   v_t = D_v * (v_xx + v_yy) + u * v^2 - (F + k) * v
class GrayScott2DSolver {
public:
    explicit GrayScott2DSolver(GrayScott2DConfig cfg)
        : cfg_(cfg),
          nx_(cfg.nx),
          ny_(cfg.ny),
          inv_dx2_(1.0 / (cfg.dx * cfg.dx)),
          u_(cfg.nx * cfg.ny, 1.0),
          v_(cfg.nx * cfg.ny, 0.0),
          u_next_(cfg.nx * cfg.ny, 1.0),
          v_next_(cfg.nx * cfg.ny, 0.0) {
        if (nx_ < 4 || ny_ < 4) {
            throw std::invalid_argument("GrayScott2DSolver requires nx >= 4 and ny >= 4");
        }
        if (!cfl::positive(cfg_.dx) || !cfl::positive(cfg_.du) || !cfl::positive(cfg_.dv) || !cfl::non_negative(cfg_.feed) ||
            !cfl::non_negative(cfg_.kill)) {
            throw std::invalid_argument("GrayScott2DSolver requires finite positive dx, du, dv and non-negative feed, kill");
        }
    }

    [[nodiscard]] size_t nx() const noexcept { return nx_; }
    [[nodiscard]] size_t ny() const noexcept { return ny_; }
    [[nodiscard]] double time() const noexcept { return time_; }
    [[nodiscard]] double u(size_t i, size_t j) const noexcept { return u_[j * nx_ + i]; }
    [[nodiscard]] double v(size_t i, size_t j) const noexcept { return v_[j * nx_ + i]; }
    [[nodiscard]] std::span<const double> u_field() const noexcept { return u_; }
    [[nodiscard]] std::span<const double> v_field() const noexcept { return v_; }

    /// Forward-Euler limit dt <= 2 / max over cells of the Gershgorin bound on the operator linearized
    /// about the current state (cfl::gray_scott2d). It includes the feed, kill and reaction rates: the
    /// diffusion-only limit 1 / (4 max(D_u, D_v) / dx^2) is slightly too large and lets the checkerboard mode
    /// grow. NaN if the field is not finite.
    [[nodiscard]] double max_stable_dt() const noexcept {
        double reaction = 0.0;
        double poison = 0.0;
        for (size_t k = 0; k < u_.size(); ++k) {
            const double r = v_[k] * v_[k] + 2.0 * std::abs(u_[k] * v_[k]);
            reaction = (r > reaction) ? r : reaction;
            poison += r - r;
        }
        if (poison != poison) {
            return cfl::kInvalid;
        }
        // gray_scott2d depends on (u, v) only through v^2 + 2|uv|; (0, sqrt(r)) represents the worst cell.
        return cfl::gray_scott2d(cfg_.dx, cfg_.du, cfg_.dv, cfg_.feed, cfg_.kill, 0.0, std::sqrt(reaction));
    }

    [[nodiscard]] bool is_stable(double dt) const noexcept { return cfl::accepts(dt, max_stable_dt(), false); }

    /// Seed a deterministic central square + asymmetric perturbation to trigger pattern formation.
    void seed_central_square(size_t half_width = 4) noexcept {
        std::fill(u_.begin(), u_.end(), 1.0);
        std::fill(v_.begin(), v_.end(), 0.0);
        const size_t cx = nx_ / 2;
        const size_t cy = ny_ / 2;
        for (size_t j = (cy > half_width ? cy - half_width : 0); j < std::min(ny_, cy + half_width); ++j) {
            for (size_t i = (cx > half_width ? cx - half_width : 0); i < std::min(nx_, cx + half_width); ++i) {
                const double wave = 0.05 * std::sin(0.7 * static_cast<double>(i)) * std::cos(0.9 * static_cast<double>(j));
                u_[j * nx_ + i] = 0.50 + wave;
                v_[j * nx_ + i] = 0.25 + std::abs(wave);
            }
        }
        time_ = 0.0;
        steps_ = 0;
    }

    /// One forward-Euler step; throws std::invalid_argument, leaving the state unchanged, if dt is unstable.
    void step(double dt) {
        if (!is_stable(dt)) {
            throw std::invalid_argument("GrayScott2DSolver: dt violates the explicit reaction-diffusion stability limit");
        }
        step_unchecked(dt);
    }

    /// Take `steps` steps, checking the state-dependent limit before each one.
    GrayScott2DSummary evolve(double dt, uint64_t steps) {
        for (uint64_t s = 0; s < steps; ++s) {
            step(dt);
        }
        return diagnostics();
    }

    [[nodiscard]] GrayScott2DSummary diagnostics() const noexcept {
        double u_min = u_[0], u_max = u_[0];
        double v_min = v_[0], v_max = v_[0];
        double v_sum = 0.0;
        const size_t n = u_.size();
        for (size_t k = 0; k < n; ++k) {
            u_min = nan_min(u_min, u_[k]);
            u_max = nan_max(u_max, u_[k]);
            v_min = nan_min(v_min, v_[k]);
            v_max = nan_max(v_max, v_[k]);
            v_sum += v_[k];
        }
        const double v_mean = v_sum / static_cast<double>(n);
        double var_sum = 0.0;
        for (size_t k = 0; k < n; ++k) {
            const double d = v_[k] - v_mean;
            var_sum += d * d;
        }
        return GrayScott2DSummary{
            .final_time = time_,
            .u_min = u_min,
            .u_max = u_max,
            .v_min = v_min,
            .v_max = v_max,
            .v_mean = v_mean,
            .v_std = std::sqrt(var_sum / static_cast<double>(n)),
            .steps_executed = steps_,
        };
    }

private:
    void step_unchecked(double dt) noexcept {
        const double du_c = cfg_.du * inv_dx2_;
        const double dv_c = cfg_.dv * inv_dx2_;
        const double f = cfg_.feed;
        const double fk = cfg_.feed + cfg_.kill;

        for (size_t j = 0; j < ny_; ++j) {
            const size_t jm = (j == 0) ? (ny_ - 1) : (j - 1);
            const size_t jp = (j + 1 == ny_) ? 0 : (j + 1);
            const double* um = u_.data() + jm * nx_;
            const double* uc = u_.data() + j * nx_;
            const double* up = u_.data() + jp * nx_;
            const double* vm = v_.data() + jm * nx_;
            const double* vc = v_.data() + j * nx_;
            const double* vp = v_.data() + jp * nx_;
            double* un = u_next_.data() + j * nx_;
            double* vn = v_next_.data() + j * nx_;

            // i = 0
            {
                const double uij = uc[0];
                const double vij = vc[0];
                const double lap_u = (uc[nx_ - 1] + uc[1] + um[0] + up[0] - 4.0 * uij);
                const double lap_v = (vc[nx_ - 1] + vc[1] + vm[0] + vp[0] - 4.0 * vij);
                const double uvv = uij * vij * vij;
                un[0] = uij + dt * (du_c * lap_u - uvv + f * (1.0 - uij));
                vn[0] = vij + dt * (dv_c * lap_v + uvv - fk * vij);
            }
            // Branchless contiguous interior columns 1 .. nx - 2
            for (size_t i = 1; i + 1 < nx_; ++i) {
                const double uij = uc[i];
                const double vij = vc[i];
                const double lap_u = (uc[i - 1] + uc[i + 1] + um[i] + up[i] - 4.0 * uij);
                const double lap_v = (vc[i - 1] + vc[i + 1] + vm[i] + vp[i] - 4.0 * vij);
                const double uvv = uij * vij * vij;
                un[i] = uij + dt * (du_c * lap_u - uvv + f * (1.0 - uij));
                vn[i] = vij + dt * (dv_c * lap_v + uvv - fk * vij);
            }
            // i = nx - 1
            {
                const size_t l = nx_ - 1;
                const double uij = uc[l];
                const double vij = vc[l];
                const double lap_u = (uc[l - 1] + uc[0] + um[l] + up[l] - 4.0 * uij);
                const double lap_v = (vc[l - 1] + vc[0] + vm[l] + vp[l] - 4.0 * vij);
                const double uvv = uij * vij * vij;
                un[l] = uij + dt * (du_c * lap_u - uvv + f * (1.0 - uij));
                vn[l] = vij + dt * (dv_c * lap_v + uvv - fk * vij);
            }
        }

        u_.swap(u_next_);
        v_.swap(v_next_);
        time_ += dt;
        ++steps_;
    }

    GrayScott2DConfig cfg_;
    size_t nx_;
    size_t ny_;
    double inv_dx2_;
    std::vector<double> u_;
    std::vector<double> v_;
    std::vector<double> u_next_;
    std::vector<double> v_next_;
    double time_ = 0.0;
    uint64_t steps_ = 0;
};

} // namespace cartesian::applicate
