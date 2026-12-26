#pragma once

#include "cartesian/spissitude.hpp"

#include <cmath>
#include <stdexcept>

namespace cartesian::spissitude {

// Conventions: velocities are in units of c; an event is CartesianVec4{x, y, z, ct}; every boost
// is passive, i.e. boost(event, beta) gives the coordinates of `event` in the frame that moves
// with velocity beta relative to the original frame. Signature (-, +, +, +).

[[nodiscard]] inline double dot3(const Vec3D& a, const Vec3D& b) noexcept {
    return a.x * b.x + a.y * b.y + a.z * b.z;
}

[[nodiscard]] inline Vec3D cross3(const Vec3D& a, const Vec3D& b) noexcept {
    return Vec3D{a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}

[[nodiscard]] inline double norm3(const Vec3D& a) noexcept { return std::sqrt(dot3(a, a)); }

/// Lorentz factor. Throws unless |beta| < 1.
[[nodiscard]] inline double lorentz_gamma(const Vec3D& beta) {
    const double b = norm3(beta);
    if (!(b < 1.0)) {
        throw std::invalid_argument("Lorentz boost requires |beta| < 1");
    }
    return 1.0 / std::sqrt((1.0 - b) * (1.0 + b));
}

/// Lorentz boost in an arbitrary spatial direction:
///   ct' = gamma (ct - beta.r),  r' = r + [gamma^2/(gamma+1) beta.r - gamma ct] beta.
/// The result is rounded to doubles in the new frame, where coordinates are of size gamma |v|.
/// Hence |ds'^2 - ds^2| is of order eps * gamma^2 * |v|^2 and no absolute bound independent of
/// gamma is possible for this representation. Use `LightConeEvent` when the interval matters.
[[nodiscard]] inline CartesianVec4 lorentz_boost(const CartesianVec4& e, const Vec3D& beta) {
    const double gamma = lorentz_gamma(beta);
    const double br = beta.x * e.x + beta.y * e.y + beta.z * e.z;
    const double k = gamma * gamma / (gamma + 1.0) * br - gamma * e.w;
    return CartesianVec4{e.x + k * beta.x, e.y + k * beta.y, e.z + k * beta.z, gamma * (e.w - br)};
}

/// An event stored in light-cone coordinates along a unit axis n:
///   u = ct + n.r,  v = ct - n.r,  perp = r - (n.r) n,   ds^2 = -u v + |perp|^2.
/// A boost along n only rescales u and v by reciprocal factors, so ds^2 is preserved to a few
/// eps * (|u v| + |perp|^2) for any gamma; the errors do not grow with gamma^2.
struct LightConeEvent {
    double u = 0.0;
    double v = 0.0;
    Vec3D perp{};
    Vec3D axis{1.0, 0.0, 0.0};

    [[nodiscard]] static LightConeEvent from_event(const CartesianVec4& e, const Vec3D& direction) {
        const double n = norm3(direction);
        if (!(n > 0.0)) {
            throw std::invalid_argument("LightConeEvent requires a non-zero axis");
        }
        const Vec3D a{direction.x / n, direction.y / n, direction.z / n};
        const double p = a.x * e.x + a.y * e.y + a.z * e.z;
        return LightConeEvent{
            .u = e.w + p,
            .v = e.w - p,
            .perp = Vec3D{e.x - p * a.x, e.y - p * a.y, e.z - p * a.z},
            .axis = a,
        };
    }

    /// Boost with signed speed beta along `axis`.
    [[nodiscard]] LightConeEvent boosted(double beta) const {
        if (!(std::abs(beta) < 1.0)) {
            throw std::invalid_argument("Lorentz boost requires |beta| < 1");
        }
        const double doppler = std::sqrt((1.0 + beta) / (1.0 - beta)); // exp(rapidity)
        return LightConeEvent{.u = u / doppler, .v = v * doppler, .perp = perp, .axis = axis};
    }

    [[nodiscard]] double interval_sq() const noexcept { return dot3(perp, perp) - u * v; }

    [[nodiscard]] CartesianVec4 to_event() const noexcept {
        const double p = 0.5 * (u - v);
        return CartesianVec4{perp.x + p * axis.x, perp.y + p * axis.y, perp.z + p * axis.z, 0.5 * (u + v)};
    }
};

/// Einstein velocity addition: velocity, in the original frame, of a frame that moves with `b2`
/// relative to a frame that itself moves with `b1`. Not commutative.
[[nodiscard]] inline Vec3D add_velocities(const Vec3D& b1, const Vec3D& b2) {
    const double g1 = lorentz_gamma(b1);
    (void)lorentz_gamma(b2); // validates |b2| < 1
    const double d = dot3(b1, b2);
    const double inv = 1.0 / (1.0 + d);
    const double k = 1.0 + g1 / (g1 + 1.0) * d;
    return Vec3D{
        inv * (k * b1.x + b2.x / g1),
        inv * (k * b1.y + b2.y / g1),
        inv * (k * b1.z + b2.z / g1),
    };
}

/// Thomas-Wigner rotation of two successive boosts:
///   boost(b2) after boost(b1) = Rotation(axis, angle) after boost(add_velocities(b1, b2)),
/// where Rotation acts on coordinates by the right-hand rule about `axis`.
struct ThomasWignerRotation {
    Vec3D composite_beta{};
    Vec3D axis{0.0, 0.0, 1.0}; // unit vector; arbitrary when angle == 0
    double angle = 0.0;        // radians, in [0, pi)

    /// Rodrigues rotation of a spatial vector.
    [[nodiscard]] Vec3D rotate(const Vec3D& r) const noexcept {
        const double c = std::cos(angle);
        const double s = std::sin(angle);
        const double sh = std::sin(0.5 * angle);
        const double k = 2.0 * sh * sh * dot3(axis, r);
        const Vec3D n = cross3(axis, r);
        return Vec3D{
            c * r.x + s * n.x + k * axis.x,
            c * r.y + s * n.y + k * axis.y,
            c * r.z + s * n.z + k * axis.z,
        };
    }
};

/// Computed from the SL(2,C) product of the two boosts:
///   tan(angle/2) = |h1 x h2| / (1 + h1.h2),  h_i = tanh(rapidity_i / 2) * direction_i,
/// which has no cancellation proportional to gamma (unlike extraction from a 4x4 product).
[[nodiscard]] inline ThomasWignerRotation thomas_wigner_rotation(const Vec3D& b1, const Vec3D& b2) {
    const double g1 = lorentz_gamma(b1);
    const double g2 = lorentz_gamma(b2);
    const double k1 = g1 / (g1 + 1.0); // tanh(eta/2) = gamma beta / (gamma + 1)
    const double k2 = g2 / (g2 + 1.0);
    const Vec3D h1{k1 * b1.x, k1 * b1.y, k1 * b1.z};
    const Vec3D h2{k2 * b2.x, k2 * b2.y, k2 * b2.z};
    const Vec3D c = cross3(h1, h2);
    const double s = norm3(c);
    ThomasWignerRotation out;
    out.composite_beta = add_velocities(b1, b2);
    if (s > 0.0) {
        out.axis = Vec3D{c.x / s, c.y / s, c.z / s};
        out.angle = 2.0 * std::atan2(s, 1.0 + dot3(h1, h2));
    }
    return out;
}

/// A plane light wave seen from a boosted frame.
struct LightRayTransform {
    double frequency_ratio = 1.0; // nu' / nu = gamma (1 - beta.n)
    Vec3D direction{};            // unit propagation direction n' in the boosted frame
};

/// Relativistic Doppler shift and aberration for light with propagation direction `n` (normalized
/// internally), observed in the frame moving with velocity `beta`. For a ray along the motion,
/// nu'/nu = sqrt((1-beta)/(1+beta)); for a transverse ray it equals gamma;
/// cos(theta') = (cos(theta) - beta) / (1 - beta cos(theta)).
[[nodiscard]] inline LightRayTransform boost_light_ray(const Vec3D& n, const Vec3D& beta) {
    const double nn = norm3(n);
    if (!(nn > 0.0)) {
        throw std::invalid_argument("boost_light_ray requires a non-zero propagation direction");
    }
    const Vec3D k{n.x / nn, n.y / nn, n.z / nn};
    const double b = norm3(beta);
    const double gamma = lorentz_gamma(beta);
    if (b == 0.0) {
        return LightRayTransform{1.0, k};
    }
    const Vec3D e{beta.x / b, beta.y / b, beta.z / b};
    const Vec3D d{k.x - e.x, k.y - e.y, k.z - e.z};
    // 1 - cos(theta) = |k - e|^2 / 2 avoids cancellation for forward rays at beta -> 1.
    const double one_minus_cos = 0.5 * dot3(d, d);
    const double one_minus_bn = (1.0 - b) + b * one_minus_cos;
    const double cos_theta = 1.0 - one_minus_cos;
    const Vec3D perp{k.x - cos_theta * e.x, k.y - cos_theta * e.y, k.z - cos_theta * e.z};
    const double ratio = gamma * one_minus_bn;
    // Parallel part: gamma (cos - beta) / ratio, with cos - beta = (1 - beta) - (1 - cos).
    const double par = ((1.0 - b) - one_minus_cos) / one_minus_bn;
    Vec3D out{
        par * e.x + perp.x / ratio,
        par * e.y + perp.y / ratio,
        par * e.z + perp.z / ratio,
    };
    const double len = norm3(out);
    out = Vec3D{out.x / len, out.y / len, out.z / len};
    return LightRayTransform{ratio, out};
}

} // namespace cartesian::spissitude
