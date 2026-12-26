#pragma once

#include "cartesian/dual4.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <limits>
#include <stdexcept>
#include <utility>

namespace cartesian::spissitude {

// Metrics on four-dimensional spacetimes, signature (-, +, +, +), geometric units G = c = 1.
//
// A metric is any type that satisfies one of the following:
//   (a) `template <typename T> Matrix4<T> operator()(const Vector4<T>& x) const` returning g_{mu nu}(x);
//       derivatives are then obtained by evaluating it on `Dual4` numbers; or
//   (b) `MetricJet jet(const Vector4<double>& x) const` returning g and its derivatives directly
//       (used by `TapeMetric` in tape_geometry.hpp).
//
// The metrics below use coordinates (t, r, theta, phi). They are singular on the polar axis
// (sin(theta) = 0) and, for the black holes, on the horizons.

template <typename T>
using Vector4 = std::array<T, 4>;
template <typename T>
using Matrix4 = std::array<std::array<T, 4>, 4>;

/// Christoffel symbols of the second kind, indexed [mu][alpha][beta] for Gamma^mu_{alpha beta}.
using Christoffel4 = std::array<Matrix4<double>, 4>;

/// Metric value and first derivatives: dg[lambda][mu][nu] = d g_{mu nu} / d x^lambda.
struct MetricJet {
    Matrix4<double> g{};
    std::array<Matrix4<double>, 4> dg{};
};

/// Schwarzschild metric in Schwarzschild coordinates.
struct SchwarzschildSpacetime {
    double mass = 1.0;

    template <typename T>
    [[nodiscard]] Matrix4<T> operator()(const Vector4<T>& x) const {
        using std::sin;
        const T f = T(1.0) - T(2.0 * mass) / x[1];
        const T r2 = x[1] * x[1];
        const T s = sin(x[2]);
        Matrix4<T> g{};
        g[0][0] = -f;
        g[1][1] = T(1.0) / f;
        g[2][2] = r2;
        g[3][3] = r2 * s * s;
        return g;
    }
};

/// Reissner-Nordstrom metric with charge Q in geometric units.
struct ReissnerNordstromSpacetime {
    double mass = 1.0;
    double charge = 0.0;

    template <typename T>
    [[nodiscard]] Matrix4<T> operator()(const Vector4<T>& x) const {
        using std::sin;
        const T r2 = x[1] * x[1];
        const T f = T(1.0) - T(2.0 * mass) / x[1] + T(charge * charge) / r2;
        const T s = sin(x[2]);
        Matrix4<T> g{};
        g[0][0] = -f;
        g[1][1] = T(1.0) / f;
        g[2][2] = r2;
        g[3][3] = r2 * s * s;
        return g;
    }
};

/// Kerr metric in Boyer-Lindquist coordinates (not restricted to the equatorial plane).
struct KerrSpacetime {
    double mass = 1.0;
    double spin = 0.0; // a = J / M

    template <typename T>
    [[nodiscard]] Matrix4<T> operator()(const Vector4<T>& x) const {
        using std::cos;
        using std::sin;
        const T& r = x[1];
        const T s = sin(x[2]);
        const T c = cos(x[2]);
        const T s2 = s * s;
        const T a(spin);
        const T sigma = r * r + a * a * c * c;
        const T delta = r * r - T(2.0 * mass) * r + a * a;
        const T k = T(2.0 * mass) * r / sigma;
        Matrix4<T> g{};
        g[0][0] = k - T(1.0);
        g[0][3] = g[3][0] = -(k * a * s2);
        g[1][1] = sigma / delta;
        g[2][2] = sigma;
        g[3][3] = (r * r + a * a + k * a * a * s2) * s2;
        return g;
    }
};

/// Scale factor a(t) = (t / t0)^n: n = 1/2 radiation, n = 2/3 matter.
struct PowerLawScaleFactor {
    double t0 = 1.0;
    double exponent = 2.0 / 3.0;

    template <typename T>
    [[nodiscard]] T operator()(const T& t) const {
        using std::pow;
        return pow(t / T(t0), exponent);
    }
    [[nodiscard]] double derivative(double t) const noexcept {
        return exponent / t0 * std::pow(t / t0, exponent - 1.0);
    }
};

/// Scale factor a(t) = exp(H t) (de Sitter in flat slicing).
struct ExponentialScaleFactor {
    double hubble = 1.0;

    template <typename T>
    [[nodiscard]] T operator()(const T& t) const {
        using std::exp;
        return exp(T(hubble) * t);
    }
    [[nodiscard]] double derivative(double t) const noexcept { return hubble * std::exp(hubble * t); }
};

/// Friedmann-Lemaitre-Robertson-Walker metric
///   ds^2 = -dt^2 + a(t)^2 [ dr^2 / (1 - k r^2) + r^2 dOmega^2 ].
template <typename ScaleFactor>
struct FLRWSpacetime {
    ScaleFactor scale{};
    double curvature = 0.0; // k

    template <typename T>
    [[nodiscard]] Matrix4<T> operator()(const Vector4<T>& x) const {
        using std::sin;
        const T a = scale(x[0]);
        const T a2 = a * a;
        const T r2 = x[1] * x[1];
        const T s = sin(x[2]);
        Matrix4<T> g{};
        g[0][0] = T(-1.0);
        g[1][1] = a2 / (T(1.0) - T(curvature) * r2);
        g[2][2] = a2 * r2;
        g[3][3] = a2 * r2 * s * s;
        return g;
    }
};

/// Metric tensor and all first derivatives at x.
template <typename Metric>
[[nodiscard]] MetricJet metric_jet(const Metric& metric, const Vector4<double>& x) {
    if constexpr (requires { metric.jet(x); }) {
        return metric.jet(x);
    } else {
        Vector4<Dual4> xd{};
        for (size_t i = 0; i < 4; ++i) {
            xd[i] = Dual4::variable(x[i], i);
        }
        const Matrix4<Dual4> gd = metric(xd);
        MetricJet jet;
        for (size_t m = 0; m < 4; ++m) {
            for (size_t n = 0; n < 4; ++n) {
                jet.g[m][n] = gd[m][n].v;
                for (size_t l = 0; l < 4; ++l) {
                    jet.dg[l][m][n] = gd[m][n].d[l];
                }
            }
        }
        return jet;
    }
}

/// Inverse of a 4x4 matrix by Gauss-Jordan elimination with partial pivoting. Entries are NaN if
/// the matrix is numerically singular (coordinate singularity).
[[nodiscard]] inline Matrix4<double> inverse4(Matrix4<double> m) noexcept {
    Matrix4<double> inv{};
    for (size_t i = 0; i < 4; ++i) inv[i][i] = 1.0;
    for (size_t c = 0; c < 4; ++c) {
        size_t p = c;
        for (size_t r = c + 1; r < 4; ++r) {
            if (std::abs(m[r][c]) > std::abs(m[p][c])) p = r;
        }
        const double pivot = m[p][c];
        if (pivot == 0.0 || !std::isfinite(pivot)) {
            for (auto& row : inv) row.fill(std::numeric_limits<double>::quiet_NaN());
            return inv;
        }
        std::swap(m[p], m[c]);
        std::swap(inv[p], inv[c]);
        for (size_t j = 0; j < 4; ++j) {
            m[c][j] /= pivot;
            inv[c][j] /= pivot;
        }
        for (size_t r = 0; r < 4; ++r) {
            const double f = m[r][c];
            if (r == c || f == 0.0) continue;
            for (size_t j = 0; j < 4; ++j) {
                m[r][j] -= f * m[c][j];
                inv[r][j] -= f * inv[c][j];
            }
        }
    }
    return inv;
}

/// Christoffel symbols from a metric jet:
///   Gamma^mu_{ab} = (1/2) g^{mu nu} (d_a g_{nu b} + d_b g_{nu a} - d_nu g_{ab}).
[[nodiscard]] inline Christoffel4 christoffel_from_jet(const MetricJet& jet) noexcept {
    const Matrix4<double> gi = inverse4(jet.g);
    Christoffel4 gamma{};
    for (size_t a = 0; a < 4; ++a) {
        for (size_t b = a; b < 4; ++b) {
            Vector4<double> lower{};
            for (size_t n = 0; n < 4; ++n) {
                lower[n] = 0.5 * (jet.dg[a][n][b] + jet.dg[b][n][a] - jet.dg[n][a][b]);
            }
            for (size_t m = 0; m < 4; ++m) {
                double sum = 0.0;
                for (size_t n = 0; n < 4; ++n) sum += gi[m][n] * lower[n];
                gamma[m][a][b] = gamma[m][b][a] = sum;
            }
        }
    }
    return gamma;
}

/// Christoffel symbols of any metric, by automatic differentiation.
template <typename Metric>
[[nodiscard]] Christoffel4 christoffel(const Metric& metric, const Vector4<double>& x) {
    return christoffel_from_jet(metric_jet(metric, x));
}

namespace detail {
inline void set_symmetric(Christoffel4& g, size_t m, size_t a, size_t b, double v) noexcept {
    g[m][a][b] = v;
    g[m][b][a] = v;
}
} // namespace detail

/// Closed-form Christoffel symbols of the Reissner-Nordstrom metric: with f = 1 - 2M/r + Q^2/r^2,
/// Gamma^t_{tr} = -Gamma^r_{rr} = f'/(2f) and Gamma^r_{tt} = f f'/2; the angular part is that of
/// any metric -f dt^2 + dr^2/f + r^2 dOmega^2.
[[nodiscard]] inline Christoffel4 analytic_christoffel(const ReissnerNordstromSpacetime& s, const Vector4<double>& x) noexcept {
    const double r = x[1];
    const double q2 = s.charge * s.charge;
    const double sn = std::sin(x[2]);
    const double cs = std::cos(x[2]);
    const double rf = r - 2.0 * s.mass + q2 / r;          // r f
    const double half_df = (s.mass - q2 / r) / (r * r);   // f' / 2
    Christoffel4 g{};
    detail::set_symmetric(g, 0, 0, 1, half_df * r / rf);
    g[1][0][0] = half_df * rf / r;
    g[1][1][1] = -half_df * r / rf;
    g[1][2][2] = -rf;
    g[1][3][3] = -rf * sn * sn;
    detail::set_symmetric(g, 2, 1, 2, 1.0 / r);
    g[2][3][3] = -sn * cs;
    detail::set_symmetric(g, 3, 1, 3, 1.0 / r);
    detail::set_symmetric(g, 3, 2, 3, cs / sn);
    return g;
}

/// Closed-form Christoffel symbols of the Schwarzschild metric.
[[nodiscard]] inline Christoffel4 analytic_christoffel(const SchwarzschildSpacetime& s, const Vector4<double>& x) noexcept {
    const double M = s.mass;
    const double r = x[1];
    const double sn = std::sin(x[2]);
    const double cs = std::cos(x[2]);
    Christoffel4 g{};
    detail::set_symmetric(g, 0, 0, 1, M / (r * (r - 2.0 * M)));
    g[1][0][0] = M * (r - 2.0 * M) / (r * r * r);
    g[1][1][1] = -M / (r * (r - 2.0 * M));
    g[1][2][2] = -(r - 2.0 * M);
    g[1][3][3] = -(r - 2.0 * M) * sn * sn;
    detail::set_symmetric(g, 2, 1, 2, 1.0 / r);
    g[2][3][3] = -sn * cs;
    detail::set_symmetric(g, 3, 1, 3, 1.0 / r);
    detail::set_symmetric(g, 3, 2, 3, cs / sn);
    return g;
}

/// Closed-form Christoffel symbols of the Kerr metric in Boyer-Lindquist coordinates.
[[nodiscard]] inline Christoffel4 analytic_christoffel(const KerrSpacetime& k, const Vector4<double>& x) noexcept {
    const double M = k.mass;
    const double a = k.spin;
    const double r = x[1];
    const double s = std::sin(x[2]);
    const double c = std::cos(x[2]);
    const double a2 = a * a;
    const double r2 = r * r;
    const double s2 = s * s;
    const double c2 = c * c;
    const double S = r2 + a2 * c2;
    const double S2 = S * S;
    const double S3 = S2 * S;
    const double D = r2 - 2.0 * M * r + a2;
    const double q = r2 - a2 * c2;
    Christoffel4 g{};
    detail::set_symmetric(g, 0, 0, 1, M * (r2 + a2) * q / (S2 * D));
    detail::set_symmetric(g, 0, 0, 2, -2.0 * M * a2 * r * s * c / S2);
    detail::set_symmetric(g, 0, 1, 3, M * a * s2 * (a2 * c2 * (a2 - r2) - r2 * (a2 + 3.0 * r2)) / (S2 * D));
    detail::set_symmetric(g, 0, 2, 3, 2.0 * M * a2 * a * r * s2 * s * c / S2);
    g[1][0][0] = M * D * q / S3;
    detail::set_symmetric(g, 1, 0, 3, -M * a * s2 * D * q / S3);
    g[1][1][1] = (r * a2 * s2 - M * q) / (S * D);
    detail::set_symmetric(g, 1, 1, 2, -a2 * s * c / S);
    g[1][2][2] = -r * D / S;
    g[1][3][3] = D * s2 / S3 * (M * a2 * s2 * q - r * S2);
    g[2][0][0] = -2.0 * M * a2 * r * s * c / S3;
    detail::set_symmetric(g, 2, 0, 3, 2.0 * M * a * r * (r2 + a2) * s * c / S3);
    g[2][1][1] = a2 * s * c / (S * D);
    detail::set_symmetric(g, 2, 1, 2, r / S);
    g[2][2][2] = -a2 * s * c / S;
    g[2][3][3] = -s * c / S3 * (((r2 + a2) * (r2 + a2) - a2 * D * s2) * S + (r2 + a2) * 2.0 * M * a2 * r * s2);
    detail::set_symmetric(g, 3, 0, 1, M * a * q / (S2 * D));
    detail::set_symmetric(g, 3, 0, 2, -2.0 * M * a * r * c / (s * S2));
    detail::set_symmetric(g, 3, 1, 3, (r * S2 + M * (a2 * a2 * s2 * c2 - r2 * (S + r2 + a2))) / (S2 * D));
    detail::set_symmetric(g, 3, 2, 3, c / (s * S2) * (S2 + 2.0 * M * a2 * r * s2));
    return g;
}

/// Closed-form Christoffel symbols of the FLRW metric.
template <typename ScaleFactor>
[[nodiscard]] Christoffel4 analytic_christoffel(const FLRWSpacetime<ScaleFactor>& f, const Vector4<double>& x) noexcept {
    const double a = f.scale(x[0]);
    const double adot = f.scale.derivative(x[0]);
    const double k = f.curvature;
    const double r = x[1];
    const double s = std::sin(x[2]);
    const double c = std::cos(x[2]);
    const double w = 1.0 - k * r * r;
    Christoffel4 g{};
    g[0][1][1] = a * adot / w;
    g[0][2][2] = a * adot * r * r;
    g[0][3][3] = a * adot * r * r * s * s;
    for (size_t i = 1; i < 4; ++i) detail::set_symmetric(g, i, 0, i, adot / a);
    g[1][1][1] = k * r / w;
    g[1][2][2] = -r * w;
    g[1][3][3] = -r * w * s * s;
    detail::set_symmetric(g, 2, 1, 2, 1.0 / r);
    g[2][3][3] = -s * c;
    detail::set_symmetric(g, 3, 1, 3, 1.0 / r);
    detail::set_symmetric(g, 3, 2, 3, c / s);
    return g;
}

} // namespace cartesian::spissitude
