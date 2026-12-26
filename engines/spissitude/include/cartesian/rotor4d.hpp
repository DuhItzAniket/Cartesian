#pragma once

#include "cartesian/spissitude.hpp"

#include <array>
#include <cmath>

namespace cartesian::spissitude {

/// Quaternion w + x i + y j + z k.
template <typename T>
struct QuaternionT {
    T w{1};
    T x{0};
    T y{0};
    T z{0};

    [[nodiscard]] constexpr T norm_sq() const noexcept { return w * w + x * x + y * y + z * z; }
    [[nodiscard]] constexpr QuaternionT conj() const noexcept { return {w, -x, -y, -z}; }

    [[nodiscard]] QuaternionT normalized() const noexcept {
        const T inv = T(1) / std::sqrt(norm_sq());
        return {w * inv, x * inv, y * inv, z * inv};
    }
};

template <typename T>
[[nodiscard]] constexpr QuaternionT<T> operator*(const QuaternionT<T>& a, const QuaternionT<T>& b) noexcept {
    return {
        a.w * b.w - a.x * b.x - a.y * b.y - a.z * b.z,
        a.w * b.x + a.x * b.w + a.y * b.z - a.z * b.y,
        a.w * b.y - a.x * b.z + a.y * b.w + a.z * b.x,
        a.w * b.z + a.x * b.y - a.y * b.x + a.z * b.w,
    };
}

/// Element of the Lie algebra so(4), stored as the six components of a bivector.
/// The component `pq` generates the rotation that turns the p axis toward the q axis.
struct Bivector4 {
    double xy = 0.0;
    double xz = 0.0;
    double xw = 0.0;
    double yz = 0.0;
    double yw = 0.0;
    double zw = 0.0;
};

/// Rotation of R^4 represented by a pair of unit quaternions (Spin(4) = SU(2) x SU(2)):
///   v -> left * v * conj(right),   v = w + x i + y j + z k.
/// The pairs (l, r) and (-l, -r) represent the same rotation. Composition is a pair of
/// quaternion products, so there is no preferred axis order and no gimbal lock.
template <typename T>
struct Rotor4T {
    QuaternionT<T> left{};
    QuaternionT<T> right{};

    /// Exponential of a bivector: the rotation reached at unit time by the constant generator B.
    [[nodiscard]] static Rotor4T exp(const Bivector4& b) noexcept {
        // Self-dual / anti-self-dual split. With omega = (yz, -xz, xy) and u = -(xw, yw, zw) the
        // flow is dr = w u + omega x r, dw = -u . r, i.e. dv = a v - v c with a, c = (omega +- u) / 2.
        const T half = T(0.5);
        const std::array<T, 3> om{T(b.yz), -T(b.xz), T(b.xy)};
        const std::array<T, 3> u{-T(b.xw), -T(b.yw), -T(b.zw)};
        return Rotor4T{
            exp_pure(half * (om[0] + u[0]), half * (om[1] + u[1]), half * (om[2] + u[2])),
            exp_pure(half * (om[0] - u[0]), half * (om[1] - u[1]), half * (om[2] - u[2])),
        };
    }

    /// Composition: apply `*this` first and `next` second. The result is renormalized, so the
    /// distance of each quaternion from the unit sphere does not accumulate.
    [[nodiscard]] Rotor4T then(const Rotor4T& next) const noexcept {
        return Rotor4T{(next.left * left).normalized(), (next.right * right).normalized()};
    }

    /// Composition without renormalization (exposed so that the drift it avoids can be measured).
    [[nodiscard]] Rotor4T then_unnormalized(const Rotor4T& next) const noexcept {
        return Rotor4T{next.left * left, next.right * right};
    }

    [[nodiscard]] Rotor4T inverse() const noexcept { return Rotor4T{left.conj(), right.conj()}; }

    /// Apply to a vector given as (x, y, z, w).
    [[nodiscard]] std::array<T, 4> apply(const std::array<T, 4>& v) const noexcept {
        const QuaternionT<T> r = left * QuaternionT<T>{v[3], v[0], v[1], v[2]} * right.conj();
        return {r.x, r.y, r.z, r.w};
    }

    [[nodiscard]] CartesianVec4 apply(const CartesianVec4& v) const noexcept {
        const auto r = apply(std::array<T, 4>{T(v.x), T(v.y), T(v.z), T(v.w)});
        return CartesianVec4{
            static_cast<double>(r[0]), static_cast<double>(r[1]),
            static_cast<double>(r[2]), static_cast<double>(r[3])};
    }

    /// Row-major 4x4 matrix in the coordinate order (x, y, z, w).
    [[nodiscard]] std::array<std::array<T, 4>, 4> matrix() const noexcept {
        std::array<std::array<T, 4>, 4> m{};
        for (size_t c = 0; c < 4; ++c) {
            std::array<T, 4> e{};
            e[c] = T(1);
            const auto col = apply(e);
            for (size_t r = 0; r < 4; ++r) {
                m[r][c] = col[r];
            }
        }
        return m;
    }

    /// Principal logarithm: a bivector B with exp(B) equal to this rotation. Both quaternion
    /// half-angles are taken in [0, pi], and the lift (l, r) or (-l, -r) with the shorter
    /// generator is chosen. The result is not unique for rotations by pi.
    [[nodiscard]] Bivector4 log() const noexcept {
        const auto [a1, c1] = log_pair(T(1));
        const auto [a2, c2] = log_pair(T(-1));
        const auto len = [](const std::array<T, 3>& p, const std::array<T, 3>& q) {
            return p[0] * p[0] + p[1] * p[1] + p[2] * p[2] + q[0] * q[0] + q[1] * q[1] + q[2] * q[2];
        };
        const bool first = len(a1, c1) <= len(a2, c2);
        const auto& a = first ? a1 : a2;
        const auto& c = first ? c1 : c2;
        return Bivector4{
            .xy = static_cast<double>(a[2] + c[2]),
            .xz = static_cast<double>(-(a[1] + c[1])),
            .xw = static_cast<double>(c[0] - a[0]),
            .yz = static_cast<double>(a[0] + c[0]),
            .yw = static_cast<double>(c[1] - a[1]),
            .zw = static_cast<double>(c[2] - a[2]),
        };
    }

private:
    [[nodiscard]] static QuaternionT<T> exp_pure(T x, T y, T z) noexcept {
        const T n = std::sqrt(x * x + y * y + z * z);
        const T s = (n > T(0)) ? std::sin(n) / n : T(1);
        return QuaternionT<T>{std::cos(n), s * x, s * y, s * z};
    }

    struct LogPair {
        std::array<T, 3> a;
        std::array<T, 3> c;
    };

    [[nodiscard]] LogPair log_pair(T sign) const noexcept {
        return LogPair{log_unit(left, sign), log_unit(right, sign)};
    }

    [[nodiscard]] static std::array<T, 3> log_unit(const QuaternionT<T>& q, T sign) noexcept {
        const T w = sign * q.w;
        const T x = sign * q.x;
        const T y = sign * q.y;
        const T z = sign * q.z;
        const T n = std::sqrt(x * x + y * y + z * z);
        if (n == T(0)) {
            // q = -1 has no unique logarithm; any axis with half-angle pi is valid.
            return {w < T(0) ? std::acos(T(-1)) : T(0), T(0), T(0)};
        }
        const T k = std::atan2(n, w) / n;
        return {k * x, k * y, k * z};
    }
};

using Rotor4 = Rotor4T<double>;

} // namespace cartesian::spissitude
