#pragma once

#include "cartesian/polytope4d.hpp"
#include "cartesian/rotor4d.hpp"
#include "cartesian/spissitude.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <stdexcept>
#include <vector>

namespace cartesian::spissitude {

// Projections 4D -> 3D -> 2D for display. Orientation is chosen by rotating the scene with a
// `Rotor4` beforehand, so every projection here is along a fixed coordinate axis.

enum class Projection4D : uint8_t {
    Orthographic,  // (x, y, z)
    Perspective,   // central projection from the eye (0, 0, 0, d) onto the hyperplane w = 0
    Stereographic, // radial projection to the unit 3-sphere, then from its pole w = +1 onto w = 0
};

/// Central projection from (0, 0, 0, eye_w) onto w = 0. Maps lines to lines. The point must lie
/// strictly in front of the eye (w < eye_w).
[[nodiscard]] inline Vec3D project_perspective_4d(const CartesianVec4& v, double eye_w) {
    if (!(eye_w > 0.0) || !(v.w < eye_w)) {
        throw std::invalid_argument("project_perspective_4d requires eye_w > 0 and w < eye_w");
    }
    const double s = eye_w / (eye_w - v.w);
    return Vec3D{s * v.x, s * v.y, s * v.z};
}

/// Stereographic image of v / |v| from the pole (0, 0, 0, 1). Conformal on the 3-sphere; the
/// image of a point has norm sqrt((1 + w) / (1 - w)). Throws at the origin and at the pole.
[[nodiscard]] inline Vec3D project_stereographic_4d(const CartesianVec4& v) {
    const double r3_sq = v.x * v.x + v.y * v.y + v.z * v.z;
    const double r = std::sqrt(r3_sq + v.w * v.w);
    // 1 / (r - w) = (r + w) / |(x, y, z)|^2 avoids cancellation near the pole.
    const double s = (v.w > 0.0) ? (r + v.w) / r3_sq : 1.0 / (r - v.w);
    if (!(r > 0.0) || !std::isfinite(s)) {
        throw std::invalid_argument("project_stereographic_4d is undefined at the origin and at the pole");
    }
    return Vec3D{s * v.x, s * v.y, s * v.z};
}

/// Color of the w coordinate on a diverging scale: blue at w = -extent, light gray at w = 0, red
/// at w = +extent, linear in between and clamped outside. Components in [0, 1].
[[nodiscard]] inline std::array<double, 3> w_depth_color(double w, double extent) {
    if (!(extent > 0.0) || std::isnan(w)) {
        throw std::invalid_argument("w_depth_color requires a positive extent and a number");
    }
    constexpr std::array<double, 3> low{0.15, 0.35, 0.80};
    constexpr std::array<double, 3> mid{0.87, 0.87, 0.87};
    constexpr std::array<double, 3> high{0.80, 0.15, 0.15};
    const double t = std::clamp(w / extent, -1.0, 1.0);
    const std::array<double, 3>& end = (t < 0.0) ? low : high;
    std::array<double, 3> c{};
    for (size_t i = 0; i < 3; ++i) {
        c[i] = mid[i] + std::abs(t) * (end[i] - mid[i]);
    }
    return c;
}

struct ProjectionOptions {
    Projection4D mode = Projection4D::Perspective;
    double eye_w = 3.0; // used by Projection4D::Perspective, in scene units
    double eye_z = 0.0; // 3D -> 2D: central projection from (0, 0, eye_z); 0 selects orthographic
};

struct ProjectedVertex {
    double u = 0.0; // screen coordinates
    double v = 0.0;
    double depth = 0.0; // z of the intermediate 3D point, for painter ordering
    std::array<double, 3> color{}; // `w_depth_color` of the rotated w, extent = circumradius
};

/// Rotate a polytope and project its vertices to the plane. The edges of the wireframe are
/// `poly.edges`, unchanged.
[[nodiscard]] inline std::vector<ProjectedVertex> project_polytope4d(
    const Polytope4D& poly,
    const Rotor4& rotor,
    const ProjectionOptions& opt = {}) {
    double extent = 0.0;
    for (const auto& v : poly.vertices) {
        extent = std::max(extent, std::sqrt(euclidean_norm_sq_4d(v)));
    }
    if (!(opt.eye_z >= 0.0)) {
        throw std::invalid_argument("project_polytope4d requires eye_z >= 0");
    }
    std::vector<ProjectedVertex> out;
    out.reserve(poly.vertices.size());
    for (const auto& vertex : poly.vertices) {
        const CartesianVec4 r = rotor.apply(vertex);
        Vec3D p{r.x, r.y, r.z};
        if (opt.mode == Projection4D::Perspective) {
            p = project_perspective_4d(r, opt.eye_w);
        } else if (opt.mode == Projection4D::Stereographic) {
            p = project_stereographic_4d(r);
        }
        double s = 1.0;
        if (opt.eye_z > 0.0) {
            if (!(p.z < opt.eye_z)) {
                throw std::invalid_argument("project_polytope4d: point behind the 3D eye");
            }
            s = opt.eye_z / (opt.eye_z - p.z);
        }
        out.push_back(ProjectedVertex{s * p.x, s * p.y, p.z, w_depth_color(r.w, extent)});
    }
    return out;
}

} // namespace cartesian::spissitude
