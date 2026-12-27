#pragma once

#include <array>
#include <cmath>
#include <cstddef>

namespace cartesian::spissitude {

/// Forward-mode automatic differentiation number: a value and its gradient with respect to the
/// four spacetime coordinates. Derivatives are exact up to rounding (no finite differences).
struct Dual4 {
    double v = 0.0;
    std::array<double, 4> d{};

    constexpr Dual4() = default;
    constexpr Dual4(double value) noexcept : v(value) {} // NOLINT: implicit constants are intended
    constexpr Dual4(double value, const std::array<double, 4>& grad) noexcept : v(value), d(grad) {}

    /// The independent variable with index i.
    [[nodiscard]] static constexpr Dual4 variable(double value, size_t i) noexcept {
        Dual4 r(value);
        r.d[i] = 1.0;
        return r;
    }
};

namespace detail {
/// f(a) with derivative f'(a).
[[nodiscard]] constexpr Dual4 chain(const Dual4& a, double f, double df) noexcept {
    return Dual4(f, {df * a.d[0], df * a.d[1], df * a.d[2], df * a.d[3]});
}
/// Value f with gradient p * da + q * db.
[[nodiscard]] constexpr Dual4 combine(double f, const Dual4& a, double p, const Dual4& b, double q) noexcept {
    return Dual4(f, {p * a.d[0] + q * b.d[0], p * a.d[1] + q * b.d[1],
                     p * a.d[2] + q * b.d[2], p * a.d[3] + q * b.d[3]});
}
} // namespace detail

[[nodiscard]] constexpr Dual4 operator+(const Dual4& a, const Dual4& b) noexcept { return detail::combine(a.v + b.v, a, 1.0, b, 1.0); }
[[nodiscard]] constexpr Dual4 operator-(const Dual4& a, const Dual4& b) noexcept { return detail::combine(a.v - b.v, a, 1.0, b, -1.0); }
[[nodiscard]] constexpr Dual4 operator-(const Dual4& a) noexcept { return detail::chain(a, -a.v, -1.0); }
[[nodiscard]] constexpr Dual4 operator*(const Dual4& a, const Dual4& b) noexcept { return detail::combine(a.v * b.v, a, b.v, b, a.v); }
[[nodiscard]] constexpr Dual4 operator/(const Dual4& a, const Dual4& b) noexcept {
    const double q = a.v / b.v;
    return detail::combine(q, a, 1.0 / b.v, b, -q / b.v);
}

[[nodiscard]] inline Dual4 sin(const Dual4& a) noexcept { return detail::chain(a, std::sin(a.v), std::cos(a.v)); }
[[nodiscard]] inline Dual4 cos(const Dual4& a) noexcept { return detail::chain(a, std::cos(a.v), -std::sin(a.v)); }
[[nodiscard]] inline Dual4 exp(const Dual4& a) noexcept { const double e = std::exp(a.v); return detail::chain(a, e, e); }
[[nodiscard]] inline Dual4 log(const Dual4& a) noexcept { return detail::chain(a, std::log(a.v), 1.0 / a.v); }
[[nodiscard]] inline Dual4 sqrt(const Dual4& a) noexcept { const double s = std::sqrt(a.v); return detail::chain(a, s, 0.5 / s); }
[[nodiscard]] inline Dual4 pow(const Dual4& a, double p) noexcept {
    return detail::chain(a, std::pow(a.v, p), p * std::pow(a.v, p - 1.0));
}

} // namespace cartesian::spissitude
