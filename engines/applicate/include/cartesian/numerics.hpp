#pragma once

#include <cmath>
#include <limits>
#include <span>

namespace cartesian::applicate {

/// Maximum that returns NaN if either operand is NaN. `std::max(x, NaN)` returns x, which would let a
/// drift or divergence diagnostic report a perfect value for a field that has already blown up.
[[nodiscard]] inline double nan_max(double a, double b) noexcept {
    if (a != a || b != b) {
        return std::numeric_limits<double>::quiet_NaN();
    }
    return (a < b) ? b : a;
}

/// Minimum that returns NaN if either operand is NaN.
[[nodiscard]] inline double nan_min(double a, double b) noexcept {
    if (a != a || b != b) {
        return std::numeric_limits<double>::quiet_NaN();
    }
    return (b < a) ? b : a;
}

/// Largest |x_i|, or NaN if any entry is not finite.
[[nodiscard]] inline double max_abs(std::span<const double> values) noexcept {
    // The comparison ignores NaN; x - x is 0 for finite x and NaN otherwise, and the sum keeps it.
    double largest = 0.0;
    double poison = 0.0;
    for (const double x : values) {
        const double a = std::abs(x);
        largest = (a > largest) ? a : largest;
        poison += x - x;
    }
    return (poison == poison) ? largest : std::numeric_limits<double>::quiet_NaN();
}

/// Neumaier compensated accumulator.
class CompensatedSum {
public:
    void add(double x) noexcept {
        const double t = sum_ + x;
        if (std::abs(sum_) >= std::abs(x)) {
            carry_ += (sum_ - t) + x;
        } else {
            carry_ += (x - t) + sum_;
        }
        sum_ = t;
    }
    [[nodiscard]] double value() const noexcept { return sum_ + carry_; }

private:
    double sum_ = 0.0;
    double carry_ = 0.0;
};

/// a * b = product + error exactly (barring over/underflow).
struct ExactProduct {
    double product;
    double error;
};

[[nodiscard]] inline ExactProduct two_product(double a, double b) noexcept {
    const double p = a * b;
#ifdef FP_FAST_FMA
    return {p, std::fma(a, b, -p)};
#else
    // Veltkamp-Dekker splitting: portable, and far cheaper than a software fma() call.
    constexpr double kSplit = 134217729.0; // 2^27 + 1
    const double ca = kSplit * a;
    const double ah = ca - (ca - a);
    const double al = a - ah;
    const double cb = kSplit * b;
    const double bh = cb - (cb - b);
    const double bl = b - bh;
    return {p, ((ah * bh - p) + ah * bl + al * bh) + al * bl};
#endif
}

} // namespace cartesian::applicate
