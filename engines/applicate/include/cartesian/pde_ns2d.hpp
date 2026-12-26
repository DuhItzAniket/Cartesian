#pragma once

#include "cartesian/cfl.hpp"
#include "cartesian/fft.hpp"
#include "cartesian/numerics.hpp"

#include <algorithm>
#include <cmath>
#include <complex>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <numbers>
#include <span>
#include <stdexcept>
#include <utility>
#include <vector>

namespace cartesian::applicate {

/// Second-order discretization of the advection term (u . grad) omega.
enum class AdvectionScheme : uint8_t {
    Arakawa,  // Arakawa (1966) Jacobian: the semi-discrete scheme conserves energy, enstrophy and circulation
    Centered, // u omega_x + v omega_y with centred differences: enstrophy can grow at low viscosity
    None      // advection omitted: the linear diffusion (unsteady Stokes) equation
};

struct NavierStokes2DConfig {
    size_t n = 32;           // Power-of-2 periodic grid resolution N x N on [0, 2*pi)^2
    double viscosity = 0.05; // Kinematic viscosity nu >= 0
    AdvectionScheme advection = AdvectionScheme::Arakawa;
    double mean_u = 0.0;     // Uniform background velocity, which a periodic streamfunction cannot represent
    double mean_v = 0.0;
};

struct NavierStokes2DSummary {
    double final_time = 0.0;
    double initial_enstrophy = 0.0;
    double final_enstrophy = 0.0;
    double max_divergence = 0.0;
    double mean_vorticity = 0.0;
    uint64_t steps_executed = 0;
};

/// 2D periodic incompressible Navier-Stokes solver in vorticity-streamfunction form on [0, 2*pi)^2:
///   d(omega)/dt + (u . grad) omega = nu * laplacian(omega) + f
///   laplacian(psi) = -omega,   u = U + d(psi)/dy,  v = V - d(psi)/dx.
///
/// This is a second-order finite-difference scheme, not a spectral one: velocity, advection and diffusion
/// use centred differences, and the FFT serves only to invert the 5-point Laplacian. The discrete
/// divergence D_x u + D_y v vanishes identically because u and v are centred differences of one psi, so
/// `max_divergence` checks rounding, not accuracy. Time stepping is classical RK4; steps beyond
/// `max_stable_dt()` are rejected.
class NavierStokes2DSolver {
public:
    /// Vorticity source f(x, y, t).
    using Forcing = std::function<double(double, double, double)>;

    explicit NavierStokes2DSolver(NavierStokes2DConfig cfg)
        : cfg_(validated(cfg)),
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
          fft_(cfg.n, cfg.n),
          fft_buf_(cfg.n * cfg.n),
          inv_lap_eig_(cfg.n * cfg.n, 0.0) {
        // Inverse eigenvalues of the negative 5-point Laplacian,
        //   |lambda(kx, ky)| = (4 / h^2) * (sin^2(pi*kx/N) + sin^2(pi*ky/N)),
        // with the mean mode set to zero.
        const double scale = 4.0 * inv_h2_;
        for (size_t ky = 0; ky < n_; ++ky) {
            const double sy = std::sin(std::numbers::pi * static_cast<double>(ky) / static_cast<double>(n_));
            for (size_t kx = 0; kx < n_; ++kx) {
                const double sx = std::sin(std::numbers::pi * static_cast<double>(kx) / static_cast<double>(n_));
                const double mag = scale * (sx * sx + sy * sy);
                inv_lap_eig_[ky * n_ + kx] = (kx == 0 && ky == 0) ? 0.0 : (1.0 / mag);
            }
        }
        solve_poisson_and_velocity(omega_);
    }

    [[nodiscard]] size_t n() const noexcept { return n_; }
    [[nodiscard]] double h() const noexcept { return h_; }
    [[nodiscard]] double viscosity() const noexcept { return cfg_.viscosity; }
    [[nodiscard]] double time() const noexcept { return time_; }
    [[nodiscard]] double omega(size_t i, size_t j) const noexcept { return omega_[j * n_ + i]; }
    [[nodiscard]] double psi(size_t i, size_t j) const noexcept { return psi_[j * n_ + i]; }
    [[nodiscard]] double u(size_t i, size_t j) const noexcept { return u_[j * n_ + i]; }
    [[nodiscard]] double v(size_t i, size_t j) const noexcept { return v_[j * n_ + i]; }
    [[nodiscard]] std::span<const double> omega_field() const noexcept { return omega_; }

    /// Taylor-Green vorticity carried by the mean flow (U, V):
    ///   omega = 2 sin(x - U t) sin(y - V t) exp(-2 nu t).
    /// With U = V = 0 the advection term vanishes identically, so that case verifies diffusion only.
    [[nodiscard]] double exact_taylor_green_omega(double x, double y, double t) const noexcept {
        return 2.0 * std::sin(x - cfg_.mean_u * t) * std::sin(y - cfg_.mean_v * t) *
               std::exp(-2.0 * cfg_.viscosity * t);
    }

    /// Exact analytical Taylor-Green enstrophy: Z(t) = 0.5 * <omega^2> = 0.5 * exp(-4*nu*t).
    [[nodiscard]] double exact_taylor_green_enstrophy(double t) const noexcept {
        return 0.5 * std::exp(-4.0 * cfg_.viscosity * t);
    }

    /// Set omega(x, y) at t = 0 from any callable.
    template <class F>
    void set_vorticity(F&& f) {
        for (size_t j = 0; j < n_; ++j) {
            const double y = static_cast<double>(j) * h_;
            for (size_t i = 0; i < n_; ++i) {
                omega_[j * n_ + i] = f(static_cast<double>(i) * h_, y);
            }
        }
        time_ = 0.0;
        steps_ = 0;
        solve_poisson_and_velocity(omega_);
    }

    void init_taylor_green() noexcept {
        set_vorticity([](double x, double y) noexcept { return 2.0 * std::sin(x) * std::sin(y); });
    }

    /// Initialize a multi-mode vortex field with non-zero nonlinear advection (u . grad) omega != 0.
    void init_vortex_pair() noexcept {
        set_vorticity([](double x, double y) noexcept {
            return std::sin(x) * std::cos(y) + 0.5 * std::sin(2.0 * x) * std::sin(y) -
                   0.3 * std::cos(x) * std::sin(2.0 * y);
        });
    }

    /// Install (or, with an empty function, remove) a vorticity source evaluated at each RK4 stage time.
    void set_forcing(Forcing f) { forcing_ = std::move(f); }

    /// Discrete mean enstrophy Z = 0.5 * (1/N^2) * sum(omega^2).
    [[nodiscard]] double enstrophy() const noexcept {
        double sum_sq = 0.0;
        for (const double w : omega_) {
            sum_sq += w * w;
        }
        return 0.5 * sum_sq / static_cast<double>(n_ * n_);
    }

    /// Discrete mean kinetic energy of the fluctuation, 0.5 * <psi omega> (the form Arakawa conserves).
    [[nodiscard]] double kinetic_energy() const noexcept {
        double sum = 0.0;
        for (size_t k = 0; k < omega_.size(); ++k) {
            sum += psi_[k] * omega_[k];
        }
        return 0.5 * sum / static_cast<double>(n_ * n_);
    }

    /// Mean circulation / vorticity (should remain ~0 on a periodic domain).
    [[nodiscard]] double mean_vorticity() const noexcept {
        double sum = 0.0;
        for (const double w : omega_) {
            sum += w;
        }
        return sum / static_cast<double>(n_ * n_);
    }

    /// Maximum discrete velocity divergence |D_x u + D_y v|, or NaN if the field is not finite.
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
                max_div = nan_max(max_div, std::abs(div));
            }
        }
        return max_div;
    }

    /// Largest |u| + |v| on the grid, or NaN if the velocity is not finite.
    [[nodiscard]] double max_speed() const noexcept {
        double best = 0.0;
        double poison = 0.0;
        for (size_t k = 0; k < u_.size(); ++k) {
            const double s = std::abs(u_[k]) + std::abs(v_[k]);
            best = (s > best) ? s : best;
            poison += s - s;
        }
        return (poison == poison) ? best : cfl::kInvalid;
    }

    /// Combined diffusive and advective RK4 limit for the current velocity field
    /// (cfl::advection_diffusion_rk4_2d). NaN once the field is not finite.
    [[nodiscard]] double max_stable_dt() const noexcept {
        const double speed = (cfg_.advection == AdvectionScheme::None) ? 0.0 * max_speed() : max_speed();
        return cfl::advection_diffusion_rk4_2d(h_, cfg_.viscosity, speed);
    }

    [[nodiscard]] bool is_stable(double dt) const noexcept { return cfl::accepts(dt, max_stable_dt(), false); }

    /// Discrete L2 and Linf vorticity error against any exact solution omega(x, y) at the current time.
    template <class F>
    [[nodiscard]] std::pair<double, double> error_against(F&& exact) const {
        double sum_sq = 0.0;
        double max_err = 0.0;
        for (size_t j = 0; j < n_; ++j) {
            const double y = static_cast<double>(j) * h_;
            for (size_t i = 0; i < n_; ++i) {
                const double err = std::abs(omega_[j * n_ + i] - exact(static_cast<double>(i) * h_, y));
                sum_sq += err * err;
                max_err = nan_max(max_err, err);
            }
        }
        return {std::sqrt(sum_sq / static_cast<double>(n_ * n_)), max_err};
    }

    [[nodiscard]] std::pair<double, double> taylor_green_error() const noexcept {
        return error_against([this](double x, double y) { return exact_taylor_green_omega(x, y, time_); });
    }

    /// Advance one classical RK4 step. Throws std::invalid_argument, leaving the state unchanged, if dt is
    /// not positive or exceeds `max_stable_dt()` for the current velocity.
    void step_rk4(double dt) {
        if (!is_stable(dt)) {
            throw std::invalid_argument(
                "NavierStokes2DSolver: dt is not positive, exceeds the RK4 advection-diffusion limit, or the field is not finite");
        }
        const size_t total = n_ * n_;

        // psi_, u_, v_ always hold the fields of omega_ between steps, so stage 1 needs no Poisson solve.
        compute_rhs(omega_, k1_, time_, true);
        for (size_t k = 0; k < total; ++k) {
            tmp_[k] = omega_[k] + 0.5 * dt * k1_[k];
        }
        compute_rhs(tmp_, k2_, time_ + 0.5 * dt, false);
        for (size_t k = 0; k < total; ++k) {
            tmp_[k] = omega_[k] + 0.5 * dt * k2_[k];
        }
        compute_rhs(tmp_, k3_, time_ + 0.5 * dt, false);
        for (size_t k = 0; k < total; ++k) {
            tmp_[k] = omega_[k] + dt * k3_[k];
        }
        compute_rhs(tmp_, k4_, time_ + dt, false);

        const double dt6 = dt / 6.0;
        for (size_t k = 0; k < total; ++k) {
            omega_[k] += dt6 * (k1_[k] + 2.0 * k2_[k] + 2.0 * k3_[k] + k4_[k]);
        }

        time_ += dt;
        ++steps_;
        solve_poisson_and_velocity(omega_);
    }

    /// Take `steps` steps. The stability limit follows the velocity, so a step that was acceptable at the
    /// start can be rejected (with an exception) later in the run.
    NavierStokes2DSummary evolve_rk4(double dt, uint64_t steps) {
        const double z0 = enstrophy();
        for (uint64_t s = 0; s < steps; ++s) {
            step_rk4(dt);
        }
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
    static NavierStokes2DConfig validated(const NavierStokes2DConfig& cfg) {
        if (cfg.n < 4 || (cfg.n & (cfg.n - 1)) != 0) {
            throw std::invalid_argument("NavierStokes2DSolver requires power-of-2 grid size n >= 4");
        }
        if (!cfl::non_negative(cfg.viscosity)) {
            throw std::invalid_argument("NavierStokes2DSolver requires finite non-negative viscosity");
        }
        if (!std::isfinite(cfg.mean_u) || !std::isfinite(cfg.mean_v)) {
            throw std::invalid_argument("NavierStokes2DSolver requires a finite mean flow");
        }
        return cfg;
    }

    void solve_poisson_and_velocity(const std::vector<double>& w) noexcept {
        const size_t total = n_ * n_;
        for (size_t k = 0; k < total; ++k) {
            fft_buf_[k] = std::complex<double>(w[k], 0.0);
        }
        fft_.forward(fft_buf_.data());
        for (size_t k = 0; k < total; ++k) {
            fft_buf_[k] *= inv_lap_eig_[k];
        }
        fft_.inverse(fft_buf_.data());
        for (size_t k = 0; k < total; ++k) {
            psi_[k] = fft_buf_[k].real();
        }

        // Centered velocities: u = U + d(psi)/dy, v = V - d(psi)/dx
        for (size_t j = 0; j < n_; ++j) {
            const double* pm = psi_.data() + ((j == 0) ? (n_ - 1) : (j - 1)) * n_;
            const double* pc = psi_.data() + j * n_;
            const double* pp = psi_.data() + ((j + 1 == n_) ? 0 : (j + 1)) * n_;
            double* u_row = u_.data() + j * n_;
            double* v_row = v_.data() + j * n_;
            for_each_column([&](size_t im, size_t i, size_t ip) noexcept {
                u_row[i] = cfg_.mean_u + (pp[i] - pm[i]) * inv_2h_;
                v_row[i] = cfg_.mean_v - (pc[ip] - pc[im]) * inv_2h_;
            });
        }
    }

    /// Call f(i-1, i, i+1) with periodic wrap; the interior loop has constant offsets and vectorizes.
    template <class F>
    void for_each_column(F&& f) const noexcept {
        f(n_ - 1, size_t{0}, size_t{1});
        for (size_t i = 1; i + 1 < n_; ++i) {
            f(i - 1, i, i + 1);
        }
        f(n_ - 2, n_ - 1, size_t{0});
    }

    void compute_rhs(const std::vector<double>& w, std::vector<double>& dw, double t, bool velocity_is_current) {
        if (!velocity_is_current) {
            solve_poisson_and_velocity(w);
        }
        const double nu_h2 = cfg_.viscosity * inv_h2_;
        const double inv_12h2 = inv_h2_ / 12.0;

        for (size_t j = 0; j < n_; ++j) {
            const size_t jm = ((j == 0) ? (n_ - 1) : (j - 1)) * n_;
            const size_t jc = j * n_;
            const size_t jp = ((j + 1 == n_) ? 0 : (j + 1)) * n_;
            const double* wm = w.data() + jm;
            const double* wc = w.data() + jc;
            const double* wp = w.data() + jp;
            const double* sm = psi_.data() + jm;
            const double* sc = psi_.data() + jc;
            const double* sp = psi_.data() + jp;
            const double* ur = u_.data() + jc;
            const double* vr = v_.data() + jc;
            double* out = dw.data() + jc;

            const auto diffusion = [&](size_t im, size_t i, size_t ip) noexcept {
                return nu_h2 * (wc[ip] + wc[im] + wp[i] + wm[i] - 4.0 * wc[i]);
            };
            switch (cfg_.advection) {
                case AdvectionScheme::None:
                    for_each_column([&](size_t im, size_t i, size_t ip) noexcept { out[i] = diffusion(im, i, ip); });
                    break;
                case AdvectionScheme::Centered:
                    for_each_column([&](size_t im, size_t i, size_t ip) noexcept {
                        const double wx = (wc[ip] - wc[im]) * inv_2h_;
                        const double wy = (wp[i] - wm[i]) * inv_2h_;
                        out[i] = -(ur[i] * wx + vr[i] * wy) + diffusion(im, i, ip);
                    });
                    break;
                case AdvectionScheme::Arakawa:
                    for_each_column([&](size_t im, size_t i, size_t ip) noexcept {
                        // J(psi, omega) = psi_x omega_y - psi_y omega_x = -(u . grad) omega, as the mean of
                        // the advective form J++ and the two flux forms J+x and Jx+.
                        const double jpp = (sc[ip] - sc[im]) * (wp[i] - wm[i]) - (sp[i] - sm[i]) * (wc[ip] - wc[im]);
                        const double jpx = sc[ip] * (wp[ip] - wm[ip]) - sc[im] * (wp[im] - wm[im]) -
                                           sp[i] * (wp[ip] - wp[im]) + sm[i] * (wm[ip] - wm[im]);
                        const double jxp = wp[i] * (sp[ip] - sp[im]) - wm[i] * (sm[ip] - sm[im]) -
                                           wc[ip] * (sp[ip] - sm[ip]) + wc[im] * (sp[im] - sm[im]);
                        const double mean = -(cfg_.mean_u * (wc[ip] - wc[im]) + cfg_.mean_v * (wp[i] - wm[i])) * inv_2h_;
                        out[i] = (jpp + jpx + jxp) * inv_12h2 + mean + diffusion(im, i, ip);
                    });
                    break;
            }
            if (forcing_) {
                const double y = static_cast<double>(j) * h_;
                for (size_t i = 0; i < n_; ++i) {
                    out[i] += forcing_(static_cast<double>(i) * h_, y, t);
                }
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
    Fft2DPlan fft_;
    std::vector<std::complex<double>> fft_buf_;
    std::vector<double> inv_lap_eig_;
    Forcing forcing_;
    double time_ = 0.0;
    uint64_t steps_ = 0;
};

} // namespace cartesian::applicate
