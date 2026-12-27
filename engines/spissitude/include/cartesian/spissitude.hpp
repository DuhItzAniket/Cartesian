#pragma once

#include "cartesian/abi.hpp"

#include <cmath>

namespace cartesian::spissitude {

struct Vec3D {
    double x = 0.0;
    double y = 0.0;
    double z = 0.0;
};

/// Apply three successive plane rotations (XY, then XW, then ZW).
/// Preserves x^2 + y^2 + z^2 + w^2 up to rounding (a few units of eps * |v|^2).
/// For general rotations with a composition law see `rotor4d.hpp`.
inline CartesianVec4 rotate_so4(CartesianVec4 v, double angle_xy, double angle_xw, double angle_zw) noexcept {
    // XY plane
    {
        const double c = std::cos(angle_xy);
        const double s = std::sin(angle_xy);
        const double nx = c * v.x - s * v.y;
        const double ny = s * v.x + c * v.y;
        v.x = nx;
        v.y = ny;
    }
    // XW (Ana-Kata) plane
    {
        const double c = std::cos(angle_xw);
        const double s = std::sin(angle_xw);
        const double nx = c * v.x - s * v.w;
        const double nw = s * v.x + c * v.w;
        v.x = nx;
        v.w = nw;
    }
    // ZW plane
    {
        const double c = std::cos(angle_zw);
        const double s = std::sin(angle_zw);
        const double nz = c * v.z - s * v.w;
        const double nw = s * v.z + c * v.w;
        v.z = nz;
        v.w = nw;
    }
    return v;
}

/// Special-relativistic Lorentz boost along the x-axis with velocity beta = v/c (|beta| < 1).
/// Convention: v.w = c*t, v.x = x, v.y = y, v.z = z.
/// The interval ds^2 = -(ct)^2 + x^2 + y^2 + z^2 is preserved up to rounding, which for output
/// stored in Cartesian coordinates is of order eps * gamma^2 * |v|^2 (see `lorentz.hpp`).
inline CartesianVec4 lorentz_boost_x(CartesianVec4 v, double beta) noexcept {
    const double gamma = 1.0 / std::sqrt((1.0 - beta) * (1.0 + beta));
    const double new_ct = gamma * (v.w - beta * v.x);
    const double new_x = gamma * (v.x - beta * v.w);
    return CartesianVec4{new_x, v.y, v.z, new_ct};
}

/// Minkowski interval of a displacement, with the time part factored as (|r| - ct)(|r| + ct)
/// along the largest spatial component to limit cancellation for near-null displacements.
inline double minkowski_interval_sq(CartesianVec4 v) noexcept {
    const double ax = std::abs(v.x);
    const double ay = std::abs(v.y);
    const double az = std::abs(v.z);
    double a = v.x;
    double rest = v.y * v.y + v.z * v.z;
    if (ay > ax && ay >= az) {
        a = v.y;
        rest = v.x * v.x + v.z * v.z;
    } else if (az > ax && az > ay) {
        a = v.z;
        rest = v.x * v.x + v.y * v.y;
    }
    return (a - v.w) * (a + v.w) + rest;
}

} // namespace cartesian::spissitude
