#pragma once

#include "cartesian/abi.hpp"

#include <cmath>

namespace cartesian::spissitude {

/// Apply 4D SO(4) rotations across orthogonal planes (XY, XW, ZW).
/// Preserves 4D Euclidean norm x^2 + y^2 + z^2 + w^2 exactly.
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
/// Preserves Minkowski spacetime interval ds^2 = -(ct)^2 + x^2 + y^2 + z^2!
inline CartesianVec4 lorentz_boost_x(CartesianVec4 v, double beta) noexcept {
    const double gamma = 1.0 / std::sqrt(1.0 - beta * beta);
    const double new_ct = gamma * (v.w - beta * v.x);
    const double new_x = gamma * (v.x - beta * v.w);
    return CartesianVec4{new_x, v.y, v.z, new_ct};
}

inline double minkowski_interval_sq(CartesianVec4 v) noexcept {
    return -(v.w * v.w) + (v.x * v.x) + (v.y * v.y) + (v.z * v.z);
}

} // namespace cartesian::spissitude
