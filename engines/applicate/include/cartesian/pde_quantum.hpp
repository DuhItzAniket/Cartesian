#pragma once

#include "cartesian/tape_vm.hpp"

#include <cmath>
#include <complex>
#include <numbers>
#include <vector>

namespace cartesian::applicate {

/// Radix-2 Cooley-Tukey FFT (self-contained C++23 for zero-dependency unitary quantum evolution).
inline void fft_radix2(std::vector<std::complex<double>>& data, bool inverse) {
    const size_t n = data.size();
    for (size_t i = 1, j = 0; i < n; ++i) {
        size_t bit = n >> 1;
        for (; j & bit; bit >>= 1) {
            j ^= bit;
        }
        j ^= bit;
        if (i < j) {
            std::swap(data[i], data[j]);
        }
    }
    for (size_t len = 2; len <= n; len <<= 1) {
        const double ang = 2.0 * std::numbers::pi / static_cast<double>(len) * (inverse ? 1.0 : -1.0);
        const std::complex<double> wlen(std::cos(ang), std::sin(ang));
        for (size_t i = 0; i < n; i += len) {
            std::complex<double> w(1.0, 0.0);
            for (size_t j = 0; j < len / 2; ++j) {
                const auto u = data[i + j];
                const auto v = data[i + j + len / 2] * w;
                data[i + j] = u + v;
                data[i + j + len / 2] = u - v;
                w *= wlen;
            }
        }
    }
    if (inverse) {
        const double inv_n = 1.0 / static_cast<double>(n);
        for (auto& x : data) {
            x *= inv_n;
        }
    }
}

/// 1D Time-Dependent Schrodinger Equation solver via Split-Step Fourier Method (hbar = m = 1).
/// Preserves quantum probability norm ||psi||_2^2 = 1 to machine precision!
class QuantumSplitStep1D {
public:
    QuantumSplitStep1D(size_t n_pow2, double x_min, double x_max, const CartesianTapeView& potential_tape)
        : n_(n_pow2), x_min_(x_min), dx_((x_max - x_min) / static_cast<double>(n_pow2)), psi_(n_pow2), potential_(n_pow2) {
        for (size_t i = 0; i < n_; ++i) {
            const double x = x_min_ + static_cast<double>(i) * dx_;
            const double x_in[1] = {x};
            potential_[i] = eval_scalar(potential_tape, x_in);
        }
    }

    void init_gaussian_wavepacket(double x0, double sigma, double k0) {
        double norm_sq = 0.0;
        for (size_t i = 0; i < n_; ++i) {
            const double x = x_min_ + static_cast<double>(i) * dx_;
            const double env = std::exp(-0.5 * ((x - x0) / sigma) * ((x - x0) / sigma));
            psi_[i] = std::polar(env, k0 * x);
            norm_sq += std::norm(psi_[i]) * dx_;
        }
        const double inv_norm = 1.0 / std::sqrt(norm_sq);
        for (auto& c : psi_) {
            c *= inv_norm;
        }
    }

    void step(double dt) {
        // Half-step potential
        for (size_t i = 0; i < n_; ++i) {
            psi_[i] *= std::polar(1.0, -0.5 * potential_[i] * dt);
        }
        // Full-step kinetic in momentum space
        fft_radix2(psi_, false);
        const double dk = 2.0 * std::numbers::pi / (static_cast<double>(n_) * dx_);
        for (size_t i = 0; i < n_; ++i) {
            const double signed_idx = (i < n_ / 2) ? static_cast<double>(i) : static_cast<double>(i) - static_cast<double>(n_);
            const double k = signed_idx * dk;
            psi_[i] *= std::polar(1.0, -0.5 * k * k * dt);
        }
        fft_radix2(psi_, true);
        // Half-step potential
        for (size_t i = 0; i < n_; ++i) {
            psi_[i] *= std::polar(1.0, -0.5 * potential_[i] * dt);
        }
    }

    [[nodiscard]] double probability_norm() const noexcept {
        double sum = 0.0;
        for (const auto& c : psi_) {
            sum += std::norm(c) * dx_;
        }
        return sum;
    }

private:
    size_t n_;
    double x_min_;
    double dx_;
    std::vector<std::complex<double>> psi_;
    std::vector<double> potential_;
};

} // namespace cartesian::applicate
