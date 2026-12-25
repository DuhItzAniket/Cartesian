#pragma once

#include "cartesian/pde_quantum.hpp"

#include <algorithm>
#include <cmath>
#include <complex>
#include <cstddef>
#include <cstdint>
#include <numbers>
#include <span>
#include <stdexcept>
#include <vector>

namespace cartesian::applicate {

struct NavierStokes2DConfig {
    size_t n = 32;         // Power-of-2 periodic grid resolution N x N on [0, 2*pi)^2
    double viscosity = 0.05; // Kinematic viscosity nu > 0
};

struct NavierStokes2DSummary {
    double final_time = 0.0;
    double initial_enstrophy = 0.0;
    double final_enstrophy = 0.0;
    double max_divergence = 0.0;
    double mean_vorticity = 0.0;
    uint64_t steps_executed = 0;
};

/// Zero-dependency C++23 2D Periodic Incompressible Navier-Stokes Solver
/// in Vorticity-Streamfunction Formulation on [0, 2*pi)^2:
///   d(omega)/dt + (u . grad) omega = nu * laplacian(omega)
///   laplacian(psi) = -omega,   u = (d(psi)/dy, -d(psi)/dx).
///
/// Uses an exact 2D radix-2 FFT Poisson solver for the discrete 5-point Laplacian
/// (guaranteeing discrete divergence-free velocity D_x u + D_y v == 0 to machine
/// precision), 2nd-order centered finite-difference advection/diffusion (O(dx^2)),
/// and classical 4th-order Runge-Kutta (RK4) time stepping with zero per-step allocations.
class NavierStokes2DSolver {
public:
    explicit NavierStokes2DSolver(NavierStokes2DConfig cfg)
        : cfg_(cfg),
          n_(cfg.n),
          h_((2.0 * std::numbers::pi) / static_cast<double>(cfg.n)),
          inv_2h_(0.5 / h_),
          inv_h2_(1.0 / (h_ * h_)),
          omega_(cfg.n * cfg.n, 0.0),
          psi_(cfg.n * cfg.n, 0.0),
          u_(cfg.n * cfg.n, 0.0),
          v_(cfg.n * cfg.n, 0.0),
          k1_(cfg.n * cfg.n, 0.0),
          k2_(cfg.n * cfg.n, 0.0),
          k3_(cfg.n * cfg.n, 0.0),
          k4_(cfg.n * cfg.n, 0.0),
          tmp_(cfg.n * cfg.n, 0.0),
          fft_buf_(cfg.n * cfg.n),
          fft_line_(cfg.n),
          inv_lap_eig_(cfg.n * cfg.n, 0.0) {
        if (n_ < 4 || (n_ & (n_ - 1)) != 0) {
            throw std::invalid_argument("NavierStokes2DSolver requires power-of-2 grid size n >= 4");
        }
        if (!(cfg_.viscosity >= 0.0)) {
            throw std::invalid_argument("NavierStokes2DSolver requires non-negative viscosity");
        }

        // Precompute exact inverse discrete 5-point Laplacian eigenvalues:
        //   lambda(kx, ky) = -(4 / h^2) * (sin^2(pi*kx/N) + sin^2(pi*ky/N)).
        // Solving Delta_h(psi) = -omega gives psi_hat = -omega_hat / lambda = +omega_hat / |lambda|.
        const double scale = 4.0 * inv_h2_;
        for (size_t ky = 0; ky < n_; ++ky) {
            const double sy = std::sin(std::numbers::pi * static_cast<double>(ky) / static_cast<double>(n_));
            for (size_t kx = 0; kx < n_; ++kx) {
                const double sx = std::sin(std::numbers::pi * static_cast<double>(kx) / static_cast<double>(n_));
                const double mag = scale * (sx * sx + sy * sy);
                inv_lap_eig_[ky * n_ + kx] = (mag > 1e-14) ? (1.0 / mag) : 0.0;
            }
        }
    }

    [[nodiscard]] size_t n() const noexcept { return n_; }
    [[nodiscard]] double h() const noexcept { return h_; }
    [[nodiscard]] double viscosity() const noexcept { return cfg_.viscosity; }
    [[nodiscard]] double time() const noexcept { return time_; }
    [[nodiscard]] double omega(size_t i, size_t j) const noexcept { return omega_[j * n_ + i]; }
    [[nodiscard]] double psi(size_t i, size_t j) const noexcept { return psi_[j * n_ + i]; }
    [[nodiscard]] std::span<const double> omega_field() const noexcept { return omega_; }

    /// Exact analytical Taylor-Green vortex vorticity: omega(x, y, t) = 2 * sin(x) * sin(y) * exp(-2*nu*t).
    [[nodiscard]] double exact_taylor_green_omega(double x, double y, double t) const noexcept {
        return 2.0 * std::sin(x) * std::sin(y) * std::exp(-2.0 * cfg_.viscosity * t);
    }

    /// Exact analytical Taylor-Green enstrophy: Z(t) = 0.5 * <omega^2> = 0.5 * exp(-4*nu*t).
    [[nodiscard]] double exact_taylor_green_enstrophy(double t) const noexcept {
        return 0.5 * std::exp(-4.0 * cfg_.viscosity * t);
    }

    void init_taylor_green() noexcept {
        for (size_t j = 0; j < n_; ++j) {
            const double y = static_cast<double>(j) * h_;
            const double sy = std::sin(y);
            double* row = omega_.data() + j * n_;
            for (size_t i = 0; i < n_; ++i) {
                row[i] = 2.0 * std::sin(static_cast<double>(i) * h_) * sy;
            }
        }
        time_ = 0.0;
        steps_ = 0;
        solve_poisson_and_velocity(omega_);
    }

    /// Initialize a multi-mode vortex field with non-zero nonlinear advection (u . grad) omega != 0.
    void init_vortex_pair() noexcept {
        for (size_t j = 0; j < n_; ++j) {
            const double y = static_cast<double>(j) * h_;
            double* row = omega_.data() + j * n_;
            for (size_t i = 0; i < n_; ++i) {
                const double x = static_cast<double>(i) * h_;
                row[i] = std::sin(x) * std::cos(y) + 0.5 * std::sin(2.0 * x) * std::sin(y) -
                         0.3 * std::cos(x) * std::sin(2.0 * y);
            }
        }
        time_ = 0.0;
        steps_ = 0;
        solve_poisson_and_velocity(omega_);
    }

    /// Discrete mean enstrophy Z = 0.5 * (1/N^2) * sum(omega^2).
    [[nodiscard]] double enstrophy() const noexcept {
        double sum_sq = 0.0;
        for (const double w : omega_) {
            sum_sq += w * w;
        }
        return 0.5 * sum_sq / static_cast<double>(n_ * n_);
    }

    /// Mean circulation / vorticity (should remain ~0 on a periodic domain).
    [[nodiscard]] double mean_vorticity() const noexcept {
        double sum = 0.0;
        for (const double w : omega_) {
            sum += w;
        }
        return sum / static_cast<double>(n_ * n_);
    }

    /// Maximum discrete velocity divergence |D_x u + D_y v| across all grid cells.
    [[nodiscard]] double max_divergence() const noexcept {
        double max_div = 0.0;
        for (size_t j = 0; j < n_; ++j) {
            const size_t jm = (j == 0) ? (n_ - 1) : (j - 1);
            const size_t jp = (j + 1 == n_) ? 0 : (j + 1);
            const double* u_row = u_.data() + j * n_;
            const double* vm = v_.data() + jm * n_;
            const double* vp = v_.data() + jp * n_;
            for (size_t i = 0; i < n_; ++i) {
                const size_t im = (i == 0) ? (n_ - 1) : (i - 1);
                const size_t ip = (i + 1 == n_) ? 0 : (i + 1);
                const double div = (u_row[ip] - u_row[im]) * inv_2h_ + (vp[i] - vm[i]) * inv_2h_;
                max_div = std::max(max_div, std::abs(div));
            }
        }
        return max_div;
    }

    /// Compute discrete L2 and Linf vorticity error against the exact Taylor-Green solution.
    [[nodiscard]] std::pair<double, double> taylor_green_error() const noexcept {
        double sum_sq = 0.0;
        double max_err = 0.0;
        for (size_t j = 0; j < n_; ++j) {
            const double y = static_cast<double>(j) * h_;
            const double* row = omega_.data() + j * n_;
            for (size_t i = 0; i < n_; ++i) {
                const double x = static_cast<double>(i) * h_;
                const double err = std::abs(row[i] - exact_taylor_green_omega(x, y, time_));
                sum_sq += err * err;
                max_err = std::max(max_err, err);
            }
        }
        return {std::sqrt(sum_sq / static_cast<double>(n_ * n_)), max_err};
    }

    /// Advance one classical RK4 step of size `dt`.
    void step_rk4(double dt) {
        if (!(dt > 0.0) || !std::isfinite(dt)) {
            throw std::invalid_argument("NavierStokes2DSolver::step_rk4 requires finite dt > 0");
        }
        const size_t total = n_ * n_;

        compute_rhs(omega_, k1_);
        for (size_t k = 0; k < total; ++k) {
            tmp_[k] = omega_[k] + 0.5 * dt * k1_[k];
        }
        compute_rhs(tmp_, k2_);
        for (size_t k = 0; k < total; ++k) {
            tmp_[k] = omega_[k] + 0.5 * dt * k2_[k];
        }
        compute_rhs(tmp_, k3_);
        for (size_t k = 0; k < total; ++k) {
            tmp_[k] = omega_[k] + dt * k3_[k];
        }
        compute_rhs(tmp_, k4_);

        const double dt6 = dt / 6.0;
        for (size_t k = 0; k < total; ++k) {
            omega_[k] += dt6 * (k1_[k] + 2.0 * k2_[k] + 2.0 * k3_[k] + k4_[k]);
        }

        time_ += dt;
        ++steps_;
    }

    [[nodiscard]] NavierStokes2DSummary evolve_rk4(double dt, uint64_t steps) {
        const double z0 = enstrophy();
        for (uint64_t s = 0; s < steps; ++s) {
            step_rk4(dt);
        }
        solve_poisson_and_velocity(omega_);
        return NavierStokes2DSummary{
            .final_time = time_,
            .initial_enstrophy = z0,
            .final_enstrophy = enstrophy(),
            .max_divergence = max_divergence(),
            .mean_vorticity = mean_vorticity(),
            .steps_executed = steps,
        };
    }

private:
    void fft2d(bool inverse) noexcept {
        // Transform rows
        for (size_t j = 0; j < n_; ++j) {
            std::complex<double>* row = fft_buf_.data() + j * n_;
            std::copy(row, row + n_, fft_line_.begin());
            fft_radix2(fft_line_, inverse);
            std::copy(fft_line_.begin(), fft_line_.end(), row);
        }
        // Transform columns
        for (size_t i = 0; i < n_; ++i) {
            for (size_t j = 0; j < n_; ++j) {
                fft_line_[j] = fft_buf_[j * n_ + i];
            }
            fft_radix2(fft_line_, inverse);
            for (size_t j = 0; j < n_; ++j) {
                fft_buf_[j * n_ + i] = fft_line_[j];
            }
        }
    }

    void solve_poisson_and_velocity(const std::vector<double>& w) noexcept {
        const size_t total = n_ * n_;
        for (size_t k = 0; k < total; ++k) {
            fft_buf_[k] = std::complex<double>(w[k], 0.0);
        }
        fft2d(false);
        for (size_t k = 0; k < total; ++k) {
            fft_buf_[k] *= inv_lap_eig_[k];
        }
        fft2d(true);
        for (size_t k = 0; k < total; ++k) {
            psi_[k] = fft_buf_[k].real();
        }

        // Centered velocities: u = d(psi)/dy, v = -d(psi)/dx (identically discrete divergence-free)
        for (size_t j = 0; j < n_; ++j) {
            const size_t jm = (j == 0) ? (n_ - 1) : (j - 1);
            const size_t jp = (j + 1 == n_) ? 0 : (j + 1);
            const double* pm = psi_.data() + jm * n_;
            const double* pc = psi_.data() + j * n_;
            const double* pp = psi_.data() + jp * n_;
            double* u_row = u_.data() + j * n_;
            double* v_row = v_.data() + j * n_;

            u_row[0] = (pp[0] - pm[0]) * inv_2h_;
            v_row[0] = -(pc[1] - pc[n_ - 1]) * inv_2h_;
            for (size_t i = 1; i + 1 < n_; ++i) {
                u_row[i] = (pp[i] - pm[i]) * inv_2h_;
                v_row[i] = -(pc[i + 1] - pc[i - 1]) * inv_2h_;
            }
            const size_t l = n_ - 1;
            u_row[l] = (pp[l] - pm[l]) * inv_2h_;
            v_row[l] = -(pc[0] - pc[l - 1]) * inv_2h_;
        }
    }

    void compute_rhs(const std::vector<double>& w, std::vector<double>& dw) noexcept {
        solve_poisson_and_velocity(w);
        const double nu_h2 = cfg_.viscosity * inv_h2_;

        for (size_t j = 0; j < n_; ++j) {
            const size_t jm = (j == 0) ? (n_ - 1) : (j - 1);
            const size_t jp = (j + 1 == n_) ? 0 : (j + 1);
            const double* wm = w.data() + jm * n_;
            const double* wc = w.data() + j * n_;
            const double* wp = w.data() + jp * n_;
            const double* ur = u_.data() + j * n_;
            const double* vr = v_.data() + j * n_;
            double* out = dw.data() + j * n_;

            // i = 0
            {
                const double wx = (wc[1] - wc[n_ - 1]) * inv_2h_;
                const double wy = (wp[0] - wm[0]) * inv_2h_;
                const double lap = wc[1] + wc[n_ - 1] + wp[0] + wm[0] - 4.0 * wc[0];
                out[0] = -(ur[0] * wx + vr[0] * wy) + nu_h2 * lap;
            }
            // Branchless interior columns
            for (size_t i = 1; i + 1 < n_; ++i) {
                const double wx = (wc[i + 1] - wc[i - 1]) * inv_2h_;
                const double wy = (wp[i] - wm[i]) * inv_2h_;
                const double lap = wc[i + 1] + wc[i - 1] + wp[i] + wm[i] - 4.0 * wc[i];
                out[i] = -(ur[i] * wx + vr[i] * wy) + nu_h2 * lap;
            }
            // i = n - 1
            {
                const size_t l = n_ - 1;
                const double wx = (wc[0] - wc[l - 1]) * inv_2h_;
                const double wy = (wp[l] - wm[l]) * inv_2h_;
                const double lap = wc[0] + wc[l - 1] + wp[l] + wm[l] - 4.0 * wc[l];
                out[l] = -(ur[l] * wx + vr[l] * wy) + nu_h2 * lap;
            }
        }
    }

    NavierStokes2DConfig cfg_;
    size_t n_;
    double h_;
    double inv_2h_;
    double inv_h2_;
    std::vector<double> omega_;
    std::vector<double> psi_;
    std::vector<double> u_;
    std::vector<double> v_;
    std::vector<double> k1_;
    std::vector<double> k2_;
    std::vector<double> k3_;
    std::vector<double> k4_;
    std::vector<double> tmp_;
    std::vector<std::complex<double>> fft_buf_;
    std::vector<std::complex<double>> fft_line_;
    std::vector<double> inv_lap_eig_;
    double time_ = 0.0;
    uint64_t steps_ = 0;
};

} // namespace cartesian::applicate
