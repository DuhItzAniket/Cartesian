#pragma once

#include "cartesian/cfl.hpp"
#include "cartesian/numerics.hpp"

#include <cmath>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <span>
#include <stdexcept>
#include <utility>
#include <vector>

namespace cartesian::applicate {

struct Heat3DConfig {
    size_t nx = 16; // cells per axis; nodes 0..n
    size_t ny = 16;
    size_t nz = 16;
    double lx = 1.0;
    double ly = 1.0;
    double lz = 1.0;
    double diffusivity = 0.05;
};

/// Forward-Euler, 7-point solver for u_t = D laplacian(u) + f(x, y, z, t) on a box with u = 0 on the
/// boundary. Second order in space and first order in time.
class Heat3DSolver {
public:
    using Source = std::function<double(double, double, double, double)>;

    explicit Heat3DSolver(const Heat3DConfig& cfg)
        : cfg_(validated(cfg)),
          mx_(cfg.nx + 1),
          my_(cfg.ny + 1),
          mz_(cfg.nz + 1),
          dx_(cfg.lx / static_cast<double>(cfg.nx)),
          dy_(cfg.ly / static_cast<double>(cfg.ny)),
          dz_(cfg.lz / static_cast<double>(cfg.nz)),
          u_(mx_ * my_ * mz_, 0.0),
          next_(u_.size(), 0.0) {}

    [[nodiscard]] double dx() const noexcept { return dx_; }
    [[nodiscard]] double dy() const noexcept { return dy_; }
    [[nodiscard]] double dz() const noexcept { return dz_; }
    [[nodiscard]] double time() const noexcept { return time_; }
    [[nodiscard]] double u(size_t i, size_t j, size_t k) const noexcept { return u_[index(i, j, k)]; }
    [[nodiscard]] std::span<const double> field() const noexcept { return u_; }

    [[nodiscard]] double max_stable_dt() const noexcept { return cfl::heat3d(dx_, dy_, dz_, cfg_.diffusivity); }
    [[nodiscard]] bool is_stable(double dt) const noexcept { return cfl::accepts(dt, max_stable_dt(), false); }

    /// Set u(x, y, z) at t = 0 in the interior; boundary nodes stay 0.
    template <class F>
    void set_initial(F&& f) {
        for_each_interior([&](size_t i, size_t j, size_t k) { u_[index(i, j, k)] = f(x(i), y(j), z(k)); });
        time_ = 0.0;
    }

    void set_source(Source f) { source_ = std::move(f); }

    void step(double dt) {
        if (!is_stable(dt)) {
            throw std::invalid_argument("Heat3DSolver: dt violates the explicit 3D diffusion stability limit");
        }
        const double rx = cfg_.diffusivity * dt / (dx_ * dx_);
        const double ry = cfg_.diffusivity * dt / (dy_ * dy_);
        const double rz = cfg_.diffusivity * dt / (dz_ * dz_);
        const double center = 1.0 - 2.0 * (rx + ry + rz);
        const size_t sy = mx_;
        const size_t sz = mx_ * my_;
        for (size_t k = 1; k + 1 < mz_; ++k) {
            for (size_t j = 1; j + 1 < my_; ++j) {
                const double* c = u_.data() + index(0, j, k);
                double* out = next_.data() + index(0, j, k);
                for (size_t i = 1; i + 1 < mx_; ++i) {
                    out[i] = center * c[i] + rx * (c[i - 1] + c[i + 1]) + ry * (*(c + i - sy) + c[i + sy]) +
                             rz * (*(c + i - sz) + c[i + sz]);
                }
            }
        }
        if (source_) {
            for_each_interior([&](size_t i, size_t j, size_t k) {
                next_[index(i, j, k)] += dt * source_(x(i), y(j), z(k), time_);
            });
        }
        u_.swap(next_);
        time_ += dt;
    }

    void evolve(double dt, uint64_t steps) {
        for (uint64_t s = 0; s < steps; ++s) {
            step(dt);
        }
    }

    /// Discrete (L2, Linf) error against exact(x, y, z) over the interior nodes.
    template <class F>
    [[nodiscard]] std::pair<double, double> error_against(F&& exact) const {
        double sum = 0.0;
        double worst = 0.0;
        for_each_interior([&](size_t i, size_t j, size_t k) {
            const double e = std::abs(u_[index(i, j, k)] - exact(x(i), y(j), z(k)));
            sum += e * e;
            worst = nan_max(worst, e);
        });
        return {std::sqrt(sum * dx_ * dy_ * dz_), worst};
    }

private:
    static Heat3DConfig validated(const Heat3DConfig& cfg) {
        if (cfg.nx < 2 || cfg.ny < 2 || cfg.nz < 2) {
            throw std::invalid_argument("Heat3DSolver requires at least 2 cells per axis");
        }
        if (!cfl::positive(cfg.lx) || !cfl::positive(cfg.ly) || !cfl::positive(cfg.lz) || !cfl::positive(cfg.diffusivity)) {
            throw std::invalid_argument("Heat3DSolver requires finite positive lengths and diffusivity");
        }
        return cfg;
    }
    [[nodiscard]] size_t index(size_t i, size_t j, size_t k) const noexcept { return (k * my_ + j) * mx_ + i; }
    [[nodiscard]] double x(size_t i) const noexcept { return static_cast<double>(i) * dx_; }
    [[nodiscard]] double y(size_t j) const noexcept { return static_cast<double>(j) * dy_; }
    [[nodiscard]] double z(size_t k) const noexcept { return static_cast<double>(k) * dz_; }

    template <class F>
    void for_each_interior(F&& f) const {
        for (size_t k = 1; k + 1 < mz_; ++k) {
            for (size_t j = 1; j + 1 < my_; ++j) {
                for (size_t i = 1; i + 1 < mx_; ++i) {
                    f(i, j, k);
                }
            }
        }
    }

    Heat3DConfig cfg_;
    size_t mx_;
    size_t my_;
    size_t mz_;
    double dx_;
    double dy_;
    double dz_;
    std::vector<double> u_;
    std::vector<double> next_;
    Source source_;
    double time_ = 0.0;
};

} // namespace cartesian::applicate
