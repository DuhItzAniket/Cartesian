#pragma once

#include "cartesian/cfl.hpp"
#include "cartesian/numerics.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <numbers>
#include <span>
#include <stdexcept>
#include <vector>

namespace cartesian::applicate {

enum class BoundaryCondition2D : uint8_t {
    Periodic,
    Dirichlet,
};

struct Wave2DConfig {
    size_t nx = 64;
    size_t ny = 64;
    double lx = 1.0;
    double ly = 1.0;
    double wave_speed = 1.0;    // c in u_tt = c^2 (u_xx + u_yy) - m^2 u - lambda u^3
    double mass = 0.0;          // m (Klein-Gordon mass parameter)
    double nonlinearity = 0.0;  // lambda (optional phi^4 cubic nonlinearity)
    BoundaryCondition2D bc = BoundaryCondition2D::Periodic;
};

struct Wave2DSummary {
    double final_time = 0.0;
    double initial_energy = 0.0;
    double final_energy = 0.0;
    double max_energy_drift = 0.0;
    double initial_shadow_energy = 0.0;
    double final_shadow_energy = 0.0;
    double max_shadow_energy_drift = 0.0;
    double cfl_number = 0.0;
    uint64_t steps_executed = 0;
};

/// Second-order finite differences in space and leapfrog (velocity Verlet) in time for the wave and
/// Klein-Gordon equations with an optional cubic term:
///     u_tt = c^2 (u_xx + u_yy) - m^2 u - lambda u^3
///
/// - Kick-drift-kick steps; the last acceleration of a step is reused as the first of the next one.
/// - For lambda = 0 the modified (shadow) energy `exact_leapfrog_energy` is conserved up to rounding.
///   The physical energy `hamiltonian_energy` therefore oscillates with an amplitude of O(dt^2) and
///   does not drift, apart from rounding.
/// - For lambda != 0 no conserved quantity of the scheme is known. The physical energy is not
///   conserved exactly. The runs in the tests and benchmarks are too short to exclude a slow drift.
/// - CFL validation from the wave speed c, the mass m and, for lambda > 0, the current amplitude through the
///   linearized cubic term 3 lambda u^2. For lambda = 0 this is the stability limit of the grid mode of
///   highest frequency; for lambda != 0 it is a frozen-coefficient criterion, re-evaluated before every step because the amplitude changes.
class Wave2DSolver {
public:
    explicit Wave2DSolver(Wave2DConfig cfg)
        : cfg_(cfg),
          nx_(cfg.nx),
          ny_(cfg.ny),
          dx_(cfg.bc == BoundaryCondition2D::Periodic
                  ? cfg.lx / static_cast<double>(cfg.nx)
                  : cfg.lx / static_cast<double>(cfg.nx > 1 ? cfg.nx - 1 : 1)),
          dy_(cfg.bc == BoundaryCondition2D::Periodic
                  ? cfg.ly / static_cast<double>(cfg.ny)
                  : cfg.ly / static_cast<double>(cfg.ny > 1 ? cfg.ny - 1 : 1)),
          inv_dx2_(1.0 / (dx_ * dx_)),
          inv_dy2_(1.0 / (dy_ * dy_)),
          c2_(cfg.wave_speed * cfg.wave_speed),
          m2_(cfg.mass * cfg.mass),
          u_(cfg.nx * cfg.ny, 0.0),
          v_(cfg.nx * cfg.ny, 0.0),
          a_(cfg.nx * cfg.ny, 0.0) {
        if (cfg_.bc == BoundaryCondition2D::Periodic) {
            if (nx_ < 2 || ny_ < 2) {
                throw std::invalid_argument("Wave2DSolver (Periodic) requires nx >= 2 and ny >= 2");
            }
        } else {
            if (nx_ < 3 || ny_ < 3) {
                throw std::invalid_argument("Wave2DSolver (Dirichlet) requires nx >= 3 and ny >= 3");
            }
        }
        if (!cfl::positive(cfg_.lx) || !cfl::positive(cfg_.ly)) {
            throw std::invalid_argument("Wave2DSolver requires finite positive domain lengths lx, ly");
        }
        if (!cfl::non_negative(cfg_.wave_speed) || !cfl::non_negative(cfg_.mass) || !std::isfinite(cfg_.nonlinearity)) {
            throw std::invalid_argument("Wave2DSolver requires finite non-negative wave_speed and mass and finite nonlinearity");
        }
    }

    [[nodiscard]] const Wave2DConfig& config() const noexcept { return cfg_; }
    [[nodiscard]] size_t nx() const noexcept { return nx_; }
    [[nodiscard]] size_t ny() const noexcept { return ny_; }
    [[nodiscard]] double dx() const noexcept { return dx_; }
    [[nodiscard]] double dy() const noexcept { return dy_; }
    [[nodiscard]] double time() const noexcept { return time_; }
    [[nodiscard]] uint64_t step_count() const noexcept { return step_count_; }

    [[nodiscard]] size_t index(size_t i, size_t j) const noexcept { return j * nx_ + i; }

    [[nodiscard]] double u(size_t i, size_t j) const noexcept { return u_[index(i, j)]; }
    [[nodiscard]] double v(size_t i, size_t j) const noexcept { return v_[index(i, j)]; }

    [[nodiscard]] std::span<const double> u_field() const noexcept { return u_; }
    [[nodiscard]] std::span<const double> v_field() const noexcept { return v_; }

    /// Maximum eigenvalue bound of the discrete linear operator A = -c^2 Delta_h + m^2 I.
    [[nodiscard]] double max_linear_eigenvalue() const noexcept {
        return 4.0 * c2_ * (inv_dx2_ + inv_dy2_) + m2_;
    }

    /// Eigenvalue bound of the operator linearized about the current field:
    /// max_linear_eigenvalue() + 3 max(lambda, 0) max(u^2). NaN if the field is not finite.
    [[nodiscard]] double max_eigenvalue() const noexcept {
        if (cfg_.nonlinearity == 0.0) {
            return max_linear_eigenvalue();
        }
        const double u_max = max_abs(u_);
        return max_linear_eigenvalue() + 3.0 * std::max(cfg_.nonlinearity, 0.0) * u_max * u_max;
    }

    /// Leapfrog stability limit dt < 2 / sqrt(max_eigenvalue()) for the current field.
    [[nodiscard]] double max_stable_dt() const noexcept {
        const double lmax = max_eigenvalue();
        if (lmax <= 0.0) {
            return std::numeric_limits<double>::infinity();
        }
        return 2.0 / std::sqrt(lmax);
    }

    /// Dimensionless CFL stability number nu = (dt / 2) * sqrt(max_eigenvalue()).
    /// When m = lambda = 0 this is c * dt * sqrt(1/dx^2 + 1/dy^2). Stable iff 0 < nu < 1 for lambda = 0.
    [[nodiscard]] double cfl_number(double dt) const noexcept {
        return 0.5 * dt * std::sqrt(max_eigenvalue());
    }

    [[nodiscard]] bool is_cfl_stable(double dt) const noexcept {
        return (dt > 0.0) && std::isfinite(dt) && (cfl_number(dt) < 1.0);
    }

    /// Continuum dispersion frequency omega = sqrt(c^2 (kx^2 + ky^2) + m^2).
    [[nodiscard]] static double continuum_dispersion_omega(
        double kx, double ky, double wave_speed, double mass = 0.0) noexcept {
        return std::sqrt(wave_speed * wave_speed * (kx * kx + ky * ky) + mass * mass);
    }

    /// Exact discrete Leapfrog dispersion frequency for 5-point spatial stencil + Verlet time step:
    ///   sin(omega_num * dt / 2) = (dt / 2) * sqrt(c^2 * ((2/dx sin(kx dx / 2))^2 + (2/dy sin(ky dy / 2))^2) + m^2).
    [[nodiscard]] static double discrete_dispersion_omega(
        double kx, double ky, double dx, double dy, double dt, double wave_speed, double mass = 0.0) noexcept {
        const double sx = (2.0 / dx) * std::sin(0.5 * kx * dx);
        const double sy = (2.0 / dy) * std::sin(0.5 * ky * dy);
        const double omega_spatial = std::sqrt(wave_speed * wave_speed * (sx * sx + sy * sy) + mass * mass);
        const double arg = std::clamp(0.5 * dt * omega_spatial, -1.0, 1.0);
        return (2.0 / dt) * std::asin(arg);
    }

    /// Initialize displacement u(x, y) and velocity v(x, y) from user callables.
    template <typename FuncU, typename FuncV>
    void set_initial_state(FuncU&& fu, FuncV&& fv) {
        for (size_t j = 0; j < ny_; ++j) {
            const double y = static_cast<double>(j) * dy_;
            const bool y_bdy = (cfg_.bc == BoundaryCondition2D::Dirichlet) && (j == 0 || j + 1 == ny_);
            double* u_row = u_.data() + j * nx_;
            double* v_row = v_.data() + j * nx_;
            for (size_t i = 0; i < nx_; ++i) {
                const bool x_bdy = (cfg_.bc == BoundaryCondition2D::Dirichlet) && (i == 0 || i + 1 == nx_);
                if (x_bdy || y_bdy) {
                    u_row[i] = 0.0;
                    v_row[i] = 0.0;
                } else {
                    const double x = static_cast<double>(i) * dx_;
                    u_row[i] = fu(x, y);
                    v_row[i] = fv(x, y);
                }
            }
        }
        time_ = 0.0;
        step_count_ = 0;
        accel_dirty_ = true;
    }

    /// Initialize an exact standing eigenmode of the 2D discrete Laplacian with zero initial velocity.
    /// - Periodic:  u(x, y) = A * cos(2*pi*mx*x/Lx) * cos(2*pi*my*y/Ly)
    /// - Dirichlet: u(x, y) = A * sin(pi*mx*x/Lx)   * sin(pi*my*y/Ly)
    void init_standing_mode(int mode_x, int mode_y, double amplitude = 1.0) {
        if (cfg_.bc == BoundaryCondition2D::Periodic) {
            const double kx = 2.0 * std::numbers::pi * static_cast<double>(mode_x) / cfg_.lx;
            const double ky = 2.0 * std::numbers::pi * static_cast<double>(mode_y) / cfg_.ly;
            set_initial_state(
                [=](double x, double y) noexcept { return amplitude * std::cos(kx * x) * std::cos(ky * y); },
                [](double, double) noexcept { return 0.0; });
        } else {
            const double kx = std::numbers::pi * static_cast<double>(mode_x) / cfg_.lx;
            const double ky = std::numbers::pi * static_cast<double>(mode_y) / cfg_.ly;
            set_initial_state(
                [=](double x, double y) noexcept { return amplitude * std::sin(kx * x) * std::sin(ky * y); },
                [](double, double) noexcept { return 0.0; });
        }
    }

    /// Initialize a smooth localized 2D Gaussian wavepacket (zero initial velocity).
    void init_gaussian_pulse(double x0, double y0, double sigma, double amplitude = 1.0) {
        const double inv_2s2 = 0.5 / (sigma * sigma);
        set_initial_state(
            [=](double x, double y) noexcept {
                const double dx_c = x - x0;
                const double dy_c = y - y0;
                return amplitude * std::exp(-(dx_c * dx_c + dy_c * dy_c) * inv_2s2);
            },
            [](double, double) noexcept { return 0.0; });
    }

    /// Advance the 2D wave/Klein-Gordon field by one symplectic Leapfrog step of size `dt`.
    void step(double dt) {
        if (!is_cfl_stable(dt)) {
            throw std::invalid_argument("Wave2DSolver::step violated CFL stability condition");
        }
        if (accel_dirty_) {
            compute_acceleration();
        }
        step_unchecked(dt);
    }

    /// Evolve for `steps` symplectic Leapfrog steps and return energy & CFL diagnostics. The reported CFL
    /// number is the initial one. For lambda != 0 the run throws if the amplitude grows until dt is unstable.
    [[nodiscard]] Wave2DSummary evolve(double dt, uint64_t steps) {
        if (!is_cfl_stable(dt)) {
            throw std::invalid_argument("Wave2DSolver::evolve violated CFL stability condition");
        }
        if (accel_dirty_) {
            compute_acceleration();
        }

        const double cfl0 = cfl_number(dt);
        const double e0 = hamiltonian_energy();
        const double s0 = exact_leapfrog_energy(dt);
        double max_e_drift = 0.0;
        double max_s_drift = 0.0;

        for (uint64_t s = 0; s < steps; ++s) {
            if (cfg_.nonlinearity != 0.0 && s > 0 && !is_cfl_stable(dt)) {
                throw std::invalid_argument("Wave2DSolver::evolve: the field grew until dt violated the CFL condition");
            }
            step_unchecked(dt);
            if ((s & 15ULL) == 0 || s + 1 == steps) {
                const double e_cur = hamiltonian_energy();
                const double s_cur = exact_leapfrog_energy(dt);
                max_e_drift = nan_max(max_e_drift, std::abs(e_cur - e0));
                max_s_drift = nan_max(max_s_drift, std::abs(s_cur - s0));
            }
        }

        const double ef = hamiltonian_energy();
        const double sf = exact_leapfrog_energy(dt);
        max_e_drift = nan_max(max_e_drift, std::abs(ef - e0));
        max_s_drift = nan_max(max_s_drift, std::abs(sf - s0));

        return Wave2DSummary{
            .final_time = time_,
            .initial_energy = e0,
            .final_energy = ef,
            .max_energy_drift = max_e_drift,
            .initial_shadow_energy = s0,
            .final_shadow_energy = sf,
            .max_shadow_energy_drift = max_s_drift,
            .cfl_number = cfl0,
            .steps_executed = steps,
        };
    }

    /// Energy of the semi-discrete system (continuous in time), which leapfrog does not conserve exactly:
    ///   E(u, v) = dx*dy * sum [ 0.5*v^2 + 0.5*c^2*(|D_x u|^2 + |D_y u|^2) + 0.5*m^2*u^2 + 0.25*lambda*u^4 ].
    [[nodiscard]] double hamiltonian_energy() const noexcept {
        double kinetic_and_local = 0.0;
        const double lam = cfg_.nonlinearity;
        const size_t total = u_.size();
        for (size_t k = 0; k < total; ++k) {
            const double uk = u_[k];
            const double vk = v_[k];
            const double u2 = uk * uk;
            kinetic_and_local += 0.5 * vk * vk + 0.5 * m2_ * u2 + 0.25 * lam * u2 * u2;
        }

        double grad_x_sq = 0.0;
        double grad_y_sq = 0.0;

        if (cfg_.bc == BoundaryCondition2D::Periodic) {
            for (size_t j = 0; j < ny_; ++j) {
                const double* row = u_.data() + j * nx_;
                const double* row_next = u_.data() + ((j + 1 == ny_) ? 0 : (j + 1)) * nx_;
                for (size_t i = 0; i + 1 < nx_; ++i) {
                    const double dux = row[i + 1] - row[i];
                    const double duy = row_next[i] - row[i];
                    grad_x_sq += dux * dux;
                    grad_y_sq += duy * duy;
                }
                const double dux_wrap = row[0] - row[nx_ - 1];
                const double duy_last = row_next[nx_ - 1] - row[nx_ - 1];
                grad_x_sq += dux_wrap * dux_wrap;
                grad_y_sq += duy_last * duy_last;
            }
        } else {
            for (size_t j = 1; j + 1 < ny_; ++j) {
                const double* row = u_.data() + j * nx_;
                for (size_t i = 0; i + 1 < nx_; ++i) {
                    const double dux = row[i + 1] - row[i];
                    grad_x_sq += dux * dux;
                }
            }
            for (size_t j = 0; j + 1 < ny_; ++j) {
                const double* row = u_.data() + j * nx_;
                const double* row_next = u_.data() + (j + 1) * nx_;
                for (size_t i = 1; i + 1 < nx_; ++i) {
                    const double duy = row_next[i] - row[i];
                    grad_y_sq += duy * duy;
                }
            }
        }

        const double grad_energy = 0.5 * c2_ * (grad_x_sq * inv_dx2_ + grad_y_sq * inv_dy2_);
        return (kinetic_and_local + grad_energy) * (dx_ * dy_);
    }

    /// Modified (shadow) energy of leapfrog for the linear equations (lambda = 0):
    ///   E_shadow(u, v) = E(u, v) - (dt^2 / 8) * dx * dy * sum(a(u)^2).
    /// In exact arithmetic the scheme conserves this functional, so its drift measures rounding only, not accuracy.
    [[nodiscard]] double exact_leapfrog_energy(double dt) const noexcept {
        const double e_phys = hamiltonian_energy();
        double accel_sq = 0.0;
        if (!accel_dirty_) {
            for (const double ak : a_) {
                accel_sq += ak * ak;
            }
        } else {
            // Compute linear/full acceleration norm without mutating state.
            const double lam = cfg_.nonlinearity;
            if (cfg_.bc == BoundaryCondition2D::Periodic) {
                for (size_t j = 0; j < ny_; ++j) {
                    const size_t jm = (j == 0) ? (ny_ - 1) : (j - 1);
                    const size_t jp = (j + 1 == ny_) ? 0 : (j + 1);
                    const double* row_m = u_.data() + jm * nx_;
                    const double* row = u_.data() + j * nx_;
                    const double* row_p = u_.data() + jp * nx_;
                    for (size_t i = 0; i < nx_; ++i) {
                        const size_t im = (i == 0) ? (nx_ - 1) : (i - 1);
                        const size_t ip = (i + 1 == nx_) ? 0 : (i + 1);
                        const double uij = row[i];
                        const double lap = (row[ip] - 2.0 * uij + row[im]) * inv_dx2_ +
                                           (row_p[i] - 2.0 * uij + row_m[i]) * inv_dy2_;
                        const double aij = c2_ * lap - m2_ * uij - lam * uij * uij * uij;
                        accel_sq += aij * aij;
                    }
                }
            } else {
                for (size_t j = 1; j + 1 < ny_; ++j) {
                    const double* row_m = u_.data() + (j - 1) * nx_;
                    const double* row = u_.data() + j * nx_;
                    const double* row_p = u_.data() + (j + 1) * nx_;
                    for (size_t i = 1; i + 1 < nx_; ++i) {
                        const double uij = row[i];
                        const double lap = (row[i + 1] - 2.0 * uij + row[i - 1]) * inv_dx2_ +
                                           (row_p[i] - 2.0 * uij + row_m[i]) * inv_dy2_;
                        const double aij = c2_ * lap - m2_ * uij - lam * uij * uij * uij;
                        accel_sq += aij * aij;
                    }
                }
            }
        }
        return e_phys - 0.125 * dt * dt * accel_sq * (dx_ * dy_);
    }

private:
    void compute_acceleration() noexcept {
        const double lam = cfg_.nonlinearity;
        const double c2_dx2 = c2_ * inv_dx2_;
        const double c2_dy2 = c2_ * inv_dy2_;
        const double center_coeff = -2.0 * (c2_dx2 + c2_dy2) - m2_;

        if (cfg_.bc == BoundaryCondition2D::Dirichlet) {
            // Boundary rows/columns remain identically zero.
            std::fill(a_.begin(), a_.begin() + static_cast<std::ptrdiff_t>(nx_), 0.0);
            std::fill(a_.end() - static_cast<std::ptrdiff_t>(nx_), a_.end(), 0.0);

            for (size_t j = 1; j + 1 < ny_; ++j) {
                const double* row_m = u_.data() + (j - 1) * nx_;
                const double* row = u_.data() + j * nx_;
                const double* row_p = u_.data() + (j + 1) * nx_;
                double* a_row = a_.data() + j * nx_;

                a_row[0] = 0.0;
                for (size_t i = 1; i + 1 < nx_; ++i) {
                    const double uij = row[i];
                    a_row[i] = c2_dx2 * (row[i - 1] + row[i + 1]) +
                               c2_dy2 * (row_m[i] + row_p[i]) +
                               center_coeff * uij -
                               lam * uij * uij * uij;
                }
                a_row[nx_ - 1] = 0.0;
            }
        } else {
            // Periodic BC: branchless inner loop for interior columns, explicit wrap on boundary columns/rows.
            for (size_t j = 0; j < ny_; ++j) {
                const size_t jm = (j == 0) ? (ny_ - 1) : (j - 1);
                const size_t jp = (j + 1 == ny_) ? 0 : (j + 1);
                const double* row_m = u_.data() + jm * nx_;
                const double* row = u_.data() + j * nx_;
                const double* row_p = u_.data() + jp * nx_;
                double* a_row = a_.data() + j * nx_;

                // i = 0
                {
                    const double u0 = row[0];
                    a_row[0] = c2_dx2 * (row[nx_ - 1] + row[1]) +
                               c2_dy2 * (row_m[0] + row_p[0]) +
                               center_coeff * u0 -
                               lam * u0 * u0 * u0;
                }
                // Interior i = 1 .. nx - 2 (contiguous stride-1, SIMD-friendly)
                for (size_t i = 1; i + 1 < nx_; ++i) {
                    const double uij = row[i];
                    a_row[i] = c2_dx2 * (row[i - 1] + row[i + 1]) +
                               c2_dy2 * (row_m[i] + row_p[i]) +
                               center_coeff * uij -
                               lam * uij * uij * uij;
                }
                // i = nx - 1
                {
                    const size_t last = nx_ - 1;
                    const double ul = row[last];
                    a_row[last] = c2_dx2 * (row[last - 1] + row[0]) +
                                  c2_dy2 * (row_m[last] + row_p[last]) +
                                  center_coeff * ul -
                                  lam * ul * ul * ul;
                }
            }
        }

        accel_dirty_ = false;
    }

    void step_unchecked(double dt) noexcept {
        const double half_dt = 0.5 * dt;
        const size_t total = u_.size();

        // Kick (dt/2) + Drift (dt)
        for (size_t k = 0; k < total; ++k) {
            const double v_half = v_[k] + half_dt * a_[k];
            u_[k] += dt * v_half;
            v_[k] = v_half;
        }

        // Recompute spatial stencil acceleration at u^{n+1}
        compute_acceleration();

        // Kick (dt/2)
        for (size_t k = 0; k < total; ++k) {
            v_[k] += half_dt * a_[k];
        }

        time_ += dt;
        ++step_count_;
    }

    Wave2DConfig cfg_;
    size_t nx_;
    size_t ny_;
    double dx_;
    double dy_;
    double inv_dx2_;
    double inv_dy2_;
    double c2_;
    double m2_;
    std::vector<double> u_;
    std::vector<double> v_;
    std::vector<double> a_;
    double time_ = 0.0;
    uint64_t step_count_ = 0;
    bool accel_dirty_ = true;
};

} // namespace cartesian::applicate
