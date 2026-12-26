#pragma once

#include "cartesian/numerics.hpp"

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

/// Rounded cos/sin pair with the exactly computed defect of its modulus. (c + i s)(1 + half_defect) has
/// modulus 1 up to O(1e-32). A stored factor whose modulus is off by 1e-16 and is applied at every step
/// changes the norm linearly in the step count; carrying the defect removes that secular term.
struct UnitPhase {
    double c = 1.0;
    double s = 0.0;
    double half_defect = 0.0;
};

[[nodiscard]] inline UnitPhase make_unit_phase(double c, double s) noexcept {
    const ExactProduct cc = two_product(c, c);
    const ExactProduct ss = two_product(s, s);
    // 1 - c^2 - s^2 with the two leading subtractions exact (Sterbenz) for c^2 + s^2 ~ 1.
    const double lead =
        (cc.product >= ss.product) ? (1.0 - cc.product) - ss.product : (1.0 - ss.product) - cc.product;
    return {c, s, 0.5 * ((lead - cc.error) - ss.error)};
}

[[nodiscard]] inline UnitPhase make_unit_phase(double theta) noexcept {
    return make_unit_phase(std::cos(theta), std::sin(theta));
}

/// exp(2 pi i k / n) for 0 <= k < n, with the argument reduced exactly to |angle| <= pi/4.
[[nodiscard]] inline UnitPhase unit_root(size_t k, size_t n) noexcept {
    const size_t octant = (8 * k) / n;                 // 0..7
    const size_t quadrant = ((octant + 1) / 2) % 4;    // nearest multiple of pi/2
    const double turns = (static_cast<double>(k) - static_cast<double>(((octant + 1) / 2) * n) / 4.0) /
                         static_cast<double>(n);       // in [-1/8, 1/8], exact for power-of-2 n
    const double a = 2.0 * std::numbers::pi * turns;
    const double c = std::cos(a);
    const double s = std::sin(a);
    switch (quadrant) {
        case 0: return make_unit_phase(c, s);
        case 1: return make_unit_phase(-s, c);
        case 2: return make_unit_phase(-c, -s);
        default: return make_unit_phase(s, -c);
    }
}

/// z * w with products and sum evaluated in twice working precision and w corrected to unit modulus.
/// The single final rounding is unbiased, so the norm error is a random walk rather than a drift.
[[nodiscard]] inline std::complex<double> rotate(std::complex<double> z, const UnitPhase& w, double sign_s = 1.0) noexcept {
    const double s = sign_s * w.s;
    const auto combine = [&](const ExactProduct& p, const ExactProduct& q) noexcept { // p + q
        const double t = p.product + q.product;
        const double bb = t - p.product;
        const double err = (p.product - (t - bb)) + (q.product - bb);
        return t + ((p.error + q.error) + err + w.half_defect * t);
    };
    return {combine(two_product(z.real(), w.c), two_product(-z.imag(), s)),
            combine(two_product(z.real(), s), two_product(z.imag(), w.c))};
}

enum class FftArithmetic : uint8_t {
    Fast,       // ordinary complex products with table twiddles
    Compensated // `rotate` for every twiddle: no secular norm drift under repeated application
};

/// Radix-2 FFT of fixed length with a precomputed twiddle table and bit-reversal permutation.
/// forward: X_k = sum_j x_j exp(-2 pi i jk/n); inverse includes the factor 1/n.
class FftPlan {
public:
    explicit FftPlan(size_t n) : n_(n) {
        if (n < 2 || (n & (n - 1)) != 0) {
            throw std::invalid_argument("FftPlan requires a power-of-2 length n >= 2");
        }
        twiddle_.reserve(n / 2);
        for (size_t k = 0; k < n / 2; ++k) {
            twiddle_.push_back(unit_root(k, n));
        }
        for (size_t i = 1, j = 0; i < n; ++i) {
            size_t bit = n >> 1;
            for (; j & bit; bit >>= 1) {
                j ^= bit;
            }
            j ^= bit;
            if (i < j) {
                swaps_.push_back({i, j});
            }
        }
    }

    [[nodiscard]] size_t size() const noexcept { return n_; }

    template <FftArithmetic A = FftArithmetic::Fast>
    void forward(std::complex<double>* x) const noexcept { transform<A>(x, -1.0); }

    template <FftArithmetic A = FftArithmetic::Fast>
    void inverse(std::complex<double>* x) const noexcept {
        transform<A>(x, 1.0);
        const double inv_n = 1.0 / static_cast<double>(n_); // exact: n is a power of 2
        for (size_t i = 0; i < n_; ++i) {
            x[i] *= inv_n;
        }
    }

private:
    template <FftArithmetic A>
    void transform(std::complex<double>* x, double sign) const noexcept {
        for (const auto& [i, j] : swaps_) {
            std::swap(x[i], x[j]);
        }
        for (size_t half = 1, stride = n_ / 2; half < n_; half *= 2, stride /= 2) {
            for (size_t i = 0; i < n_; i += 2 * half) {
                const auto u0 = x[i];
                const auto v0 = x[i + half];
                x[i] = u0 + v0;
                x[i + half] = u0 - v0;
                for (size_t j = 1; j < half; ++j) {
                    const UnitPhase& w = twiddle_[j * stride];
                    const std::complex<double> z = x[i + j + half];
                    std::complex<double> v;
                    if constexpr (A == FftArithmetic::Compensated) {
                        v = rotate(z, w, sign);
                    } else {
                        const double s = sign * w.s;
                        v = {z.real() * w.c - z.imag() * s, z.real() * s + z.imag() * w.c};
                    }
                    const auto u = x[i + j];
                    x[i + j] = u + v;
                    x[i + j + half] = u - v;
                }
            }
        }
    }

    size_t n_;
    std::vector<UnitPhase> twiddle_;
    std::vector<std::pair<size_t, size_t>> swaps_;
};

/// 2D transform of a row-major nx-by-ny array (x contiguous).
class Fft2DPlan {
public:
    Fft2DPlan(size_t nx, size_t ny) : row_(nx), col_(ny), scratch_(ny) {}

    template <FftArithmetic A = FftArithmetic::Fast>
    void forward(std::complex<double>* x) noexcept { apply<A, false>(x); }
    template <FftArithmetic A = FftArithmetic::Fast>
    void inverse(std::complex<double>* x) noexcept { apply<A, true>(x); }

private:
    template <FftArithmetic A, bool Inverse>
    void apply(std::complex<double>* x) noexcept {
        const auto line = [](const FftPlan& plan, std::complex<double>* p) noexcept {
            if constexpr (Inverse) {
                plan.template inverse<A>(p);
            } else {
                plan.template forward<A>(p);
            }
        };
        const size_t nx = row_.size();
        const size_t ny = col_.size();
        for (size_t j = 0; j < ny; ++j) {
            line(row_, x + j * nx);
        }
        for (size_t i = 0; i < nx; ++i) {
            for (size_t j = 0; j < ny; ++j) {
                scratch_[j] = x[j * nx + i];
            }
            line(col_, scratch_.data());
            for (size_t j = 0; j < ny; ++j) {
                x[j * nx + i] = scratch_[j];
            }
        }
    }

    FftPlan row_;
    FftPlan col_;
    std::vector<std::complex<double>> scratch_;
};

/// One-shot transform. Builds a plan per call; hold an `FftPlan` for repeated use.
inline void fft_radix2(std::vector<std::complex<double>>& data, bool inverse) {
    const FftPlan plan(data.size());
    if (inverse) {
        plan.inverse(data.data());
    } else {
        plan.forward(data.data());
    }
}

} // namespace cartesian::applicate
