#pragma once

#include "cartesian/abi.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <numeric>
#include <stdexcept>
#include <vector>

namespace cartesian::spissitude {

/// Six independent 2-plane rotation angles in SO(4) (Lie algebra so(4), dim = 6).
struct SO4Angles {
    double xy = 0.0;
    double xz = 0.0;
    double xw = 0.0;
    double yz = 0.0;
    double yw = 0.0;
    double zw = 0.0;
};

struct Vec3D {
    double x = 0.0;
    double y = 0.0;
    double z = 0.0;
};

/// Convex 4D polytope with explicit combinatorial incidence (vertices, edges, 2-faces, 3-cells).
struct Polytope4D {
    std::vector<CartesianVec4> vertices;
    std::vector<std::array<uint32_t, 2>> edges;
    std::vector<std::vector<uint32_t>> faces;
    std::vector<std::vector<uint32_t>> cells; // Each cell stores the indices of its vertices

    /// 4D Euler characteristic: V - E + F - C (0 for every convex 4-polytope, topological S^3).
    [[nodiscard]] int64_t euler_characteristic_4d() const noexcept {
        return static_cast<int64_t>(vertices.size()) -
               static_cast<int64_t>(edges.size()) +
               static_cast<int64_t>(faces.size()) -
               static_cast<int64_t>(cells.size());
    }
};

/// 3D convex polyhedral cross-section produced by slicing a 4D polytope with hyperplane w = w0.
struct PolyhedronSlice3D {
    std::vector<Vec3D> vertices;
    std::vector<std::vector<uint32_t>> faces; // Outward-oriented convex polygonal faces
    size_t num_edges = 0;
    int64_t euler_chi = 0; // V - E + F (2 for any non-degenerate 3D convex slice)
    bool watertight = false;
    double surface_area = 0.0;
    double volume = 0.0;
};

[[nodiscard]] inline double euclidean_norm_sq_4d(const CartesianVec4& v) noexcept {
    return v.x * v.x + v.y * v.y + v.z * v.z + v.w * v.w;
}

/// Apply a general 6-plane SO(4) rotation across (XY, XZ, XW, YZ, YW, ZW).
/// Preserves the 4D Euclidean norm x^2 + y^2 + z^2 + w^2 to machine precision.
[[nodiscard]] inline CartesianVec4 rotate_so4_6plane(CartesianVec4 v, const SO4Angles& a) noexcept {
    auto rot_pair = [](double& p, double& q, double theta) noexcept {
        if (theta == 0.0) return;
        const double c = std::cos(theta);
        const double s = std::sin(theta);
        const double np = c * p - s * q;
        const double nq = s * p + c * q;
        p = np;
        q = nq;
    };
    rot_pair(v.x, v.y, a.xy);
    rot_pair(v.x, v.z, a.xz);
    rot_pair(v.x, v.w, a.xw);
    rot_pair(v.y, v.z, a.yz);
    rot_pair(v.y, v.w, a.yw);
    rot_pair(v.z, v.w, a.zw);
    return v;
}

/// Apply a 6-plane SO(4) rotation to all vertices of a 4D polytope, preserving topology.
[[nodiscard]] inline Polytope4D rotate_polytope4d(const Polytope4D& poly, const SO4Angles& angles) {
    Polytope4D out = poly;
    for (auto& v : out.vertices) {
        v = rotate_so4_6plane(v, angles);
    }
    return out;
}

/// Generate the exact 4D Tesseract (8-cell, [-half_extent, +half_extent]^4):
///   16 vertices, 32 edges, 24 square faces, 8 cubic 3-cells (chi_4 = 0).
[[nodiscard]] inline Polytope4D make_tesseract(double half_extent = 1.0) {
    if (!(half_extent > 0.0)) {
        throw std::invalid_argument("make_tesseract requires positive half_extent");
    }
    Polytope4D p;
    p.vertices.reserve(16);
    for (uint32_t mask = 0; mask < 16; ++mask) {
        const double x = (mask & 1u) ? half_extent : -half_extent;
        const double y = (mask & 2u) ? half_extent : -half_extent;
        const double z = (mask & 4u) ? half_extent : -half_extent;
        const double w = (mask & 8u) ? half_extent : -half_extent;
        p.vertices.push_back(CartesianVec4{x, y, z, w});
    }

    // 32 edges: pairs differing in exactly 1 bit
    p.edges.reserve(32);
    for (uint32_t u = 0; u < 16; ++u) {
        for (uint32_t bit = 0; bit < 4; ++bit) {
            const uint32_t v = u ^ (1u << bit);
            if (u < v) {
                p.edges.push_back({u, v});
            }
        }
    }

    // 24 square 2-faces: choose 2 fixed axes (6 pairs) x 4 sign assignments
    p.faces.reserve(24);
    for (uint32_t a1 = 0; a1 < 4; ++a1) {
        for (uint32_t a2 = a1 + 1; a2 < 4; ++a2) {
            uint32_t free_axes[2];
            int fidx = 0;
            for (uint32_t ax = 0; ax < 4; ++ax) {
                if (ax != a1 && ax != a2) free_axes[fidx++] = ax;
            }
            for (uint32_t s1 = 0; s1 < 2; ++s1) {
                for (uint32_t s2 = 0; s2 < 2; ++s2) {
                    const uint32_t base = (s1 << a1) | (s2 << a2);
                    const uint32_t b0 = 1u << free_axes[0];
                    const uint32_t b1 = 1u << free_axes[1];
                    p.faces.push_back({base, base | b0, base | b0 | b1, base | b1});
                }
            }
        }
    }

    // 8 cubic 3-cells: fix 1 axis to 0 or 1 (8 vertices per cell)
    p.cells.reserve(8);
    for (uint32_t axis = 0; axis < 4; ++axis) {
        for (uint32_t side = 0; side < 2; ++side) {
            std::vector<uint32_t> cell;
            cell.reserve(8);
            for (uint32_t mask = 0; mask < 16; ++mask) {
                if (((mask >> axis) & 1u) == side) {
                    cell.push_back(mask);
                }
            }
            p.cells.push_back(std::move(cell));
        }
    }
    return p;
}

/// Generate the exact 4D 16-Cell (hyperoctahedron / 4-orthoplex, {±radius * e_i}):
///   8 vertices, 24 edges, 32 triangular faces, 16 tetrahedral 3-cells (chi_4 = 0).
[[nodiscard]] inline Polytope4D make_16cell(double radius = 1.0) {
    if (!(radius > 0.0)) {
        throw std::invalid_argument("make_16cell requires positive radius");
    }
    Polytope4D p;
    // Vertex 2*axis + 0 -> +radius on axis; 2*axis + 1 -> -radius on axis
    p.vertices = {
        CartesianVec4{+radius, 0.0, 0.0, 0.0},
        CartesianVec4{-radius, 0.0, 0.0, 0.0},
        CartesianVec4{0.0, +radius, 0.0, 0.0},
        CartesianVec4{0.0, -radius, 0.0, 0.0},
        CartesianVec4{0.0, 0.0, +radius, 0.0},
        CartesianVec4{0.0, 0.0, -radius, 0.0},
        CartesianVec4{0.0, 0.0, 0.0, +radius},
        CartesianVec4{0.0, 0.0, 0.0, -radius},
    };

    // 24 edges: all non-antipodal pairs (different axes)
    p.edges.reserve(24);
    for (uint32_t i = 0; i < 8; ++i) {
        for (uint32_t j = i + 1; j < 8; ++j) {
            if ((i / 2) != (j / 2)) {
                p.edges.push_back({i, j});
            }
        }
    }

    // 32 triangular 2-faces: choose 3 distinct axes (4 triples) x 2^3 sign choices
    p.faces.reserve(32);
    for (uint32_t omit = 0; omit < 4; ++omit) {
        uint32_t axes[3];
        int k = 0;
        for (uint32_t ax = 0; ax < 4; ++ax) {
            if (ax != omit) axes[k++] = ax;
        }
        for (uint32_t s = 0; s < 8; ++s) {
            p.faces.push_back({
                2u * axes[0] + ((s >> 0) & 1u),
                2u * axes[1] + ((s >> 1) & 1u),
                2u * axes[2] + ((s >> 2) & 1u),
            });
        }
    }

    // 16 tetrahedral 3-cells: pick one sign on each of the 4 axes
    p.cells.reserve(16);
    for (uint32_t s = 0; s < 16; ++s) {
        p.cells.push_back({
            0u + ((s >> 0) & 1u),
            2u + ((s >> 1) & 1u),
            4u + ((s >> 2) & 1u),
            6u + ((s >> 3) & 1u),
        });
    }
    return p;
}

namespace detail {

inline Vec3D vec3_sub(const Vec3D& a, const Vec3D& b) noexcept {
    return Vec3D{a.x - b.x, a.y - b.y, a.z - b.z};
}

inline Vec3D vec3_cross(const Vec3D& a, const Vec3D& b) noexcept {
    return Vec3D{
        a.y * b.z - a.z * b.y,
        a.z * b.x - a.x * b.z,
        a.x * b.y - a.y * b.x,
    };
}

inline double vec3_dot(const Vec3D& a, const Vec3D& b) noexcept {
    return a.x * b.x + a.y * b.y + a.z * b.z;
}

inline double vec3_norm(const Vec3D& a) noexcept {
    return std::sqrt(vec3_dot(a, a));
}

} // namespace detail

/// Slice a convex 4D polytope with the Ana–Kata hyperplane `w = w0`, returning the exact
/// 3D convex cross-section polyhedron with outward-oriented polygonal faces, Euler
/// characteristic `chi = V - E + F`, watertight edge incidence, surface area, and volume.
[[nodiscard]] inline PolyhedronSlice3D slice_hyperplane_w(
    const Polytope4D& poly,
    double w0,
    double eps = 1e-9) {
    PolyhedronSlice3D slice;

    auto find_or_add_vertex = [&](const Vec3D& pt) -> uint32_t {
        for (size_t i = 0; i < slice.vertices.size(); ++i) {
            const Vec3D d = detail::vec3_sub(slice.vertices[i], pt);
            if (detail::vec3_dot(d, d) <= eps * eps) {
                return static_cast<uint32_t>(i);
            }
        }
        const uint32_t id = static_cast<uint32_t>(slice.vertices.size());
        slice.vertices.push_back(pt);
        return id;
    };

    // Build cell-level edge membership to slice each convex 3-cell cleanly
    std::vector<std::vector<uint32_t>> raw_faces;
    std::vector<std::vector<uint32_t>> seen_sorted_faces;

    for (const auto& cell : poly.cells) {
        std::vector<bool> in_cell(poly.vertices.size(), false);
        for (uint32_t vid : cell) {
            in_cell[vid] = true;
        }

        std::vector<uint32_t> cell_slice_verts;
        auto push_unique = [&](uint32_t sid) {
            if (std::find(cell_slice_verts.begin(), cell_slice_verts.end(), sid) == cell_slice_verts.end()) {
                cell_slice_verts.push_back(sid);
            }
        };

        // Any cell vertex lying directly on w = w0
        for (uint32_t vid : cell) {
            const auto& v = poly.vertices[vid];
            if (std::abs(v.w - w0) <= eps) {
                push_unique(find_or_add_vertex(Vec3D{v.x, v.y, v.z}));
            }
        }

        // Any cell edge strictly crossing w = w0
        for (const auto& edge : poly.edges) {
            if (!in_cell[edge[0]] || !in_cell[edge[1]]) {
                continue;
            }
            const auto& a = poly.vertices[edge[0]];
            const auto& b = poly.vertices[edge[1]];
            const double da = a.w - w0;
            const double db = b.w - w0;
            if ((da < -eps && db > eps) || (da > eps && db < -eps)) {
                const double t = -da / (db - da);
                const Vec3D pt{
                    a.x + t * (b.x - a.x),
                    a.y + t * (b.y - a.y),
                    a.z + t * (b.z - a.z),
                };
                push_unique(find_or_add_vertex(pt));
            }
        }

        if (cell_slice_verts.size() < 3) {
            continue;
        }

        // Deduplicate identical vertex-set faces (occurs when w = w0 passes through a shared 2-face)
        std::vector<uint32_t> sorted_ids = cell_slice_verts;
        std::sort(sorted_ids.begin(), sorted_ids.end());
        if (std::find(seen_sorted_faces.begin(), seen_sorted_faces.end(), sorted_ids) != seen_sorted_faces.end()) {
            continue;
        }

        // Check non-collinearity & find face plane normal
        const Vec3D& p0 = slice.vertices[cell_slice_verts[0]];
        Vec3D normal{0.0, 0.0, 0.0};
        double best_len = 0.0;
        for (size_t i = 1; i + 1 < cell_slice_verts.size(); ++i) {
            const Vec3D u = detail::vec3_sub(slice.vertices[cell_slice_verts[i]], p0);
            for (size_t j = i + 1; j < cell_slice_verts.size(); ++j) {
                const Vec3D v = detail::vec3_sub(slice.vertices[cell_slice_verts[j]], p0);
                const Vec3D c = detail::vec3_cross(u, v);
                const double len = detail::vec3_norm(c);
                if (len > best_len) {
                    best_len = len;
                    normal = Vec3D{c.x / len, c.y / len, c.z / len};
                }
            }
        }
        if (best_len <= 1e-10) {
            continue; // Degenerate (edge or point touch)
        }

        // Compute face centroid and sort vertices cyclically in the face plane
        Vec3D fc{0.0, 0.0, 0.0};
        for (uint32_t vid : cell_slice_verts) {
            fc.x += slice.vertices[vid].x;
            fc.y += slice.vertices[vid].y;
            fc.z += slice.vertices[vid].z;
        }
        const double inv_n = 1.0 / static_cast<double>(cell_slice_verts.size());
        fc.x *= inv_n;
        fc.y *= inv_n;
        fc.z *= inv_n;

        // Orthonormal basis (e1, e2) in the face plane
        Vec3D e1 = detail::vec3_sub(slice.vertices[cell_slice_verts[0]], fc);
        const double e1_len = detail::vec3_norm(e1);
        e1 = Vec3D{e1.x / e1_len, e1.y / e1_len, e1.z / e1_len};
        const Vec3D e2 = detail::vec3_cross(normal, e1);

        std::sort(cell_slice_verts.begin(), cell_slice_verts.end(), [&](uint32_t lhs, uint32_t rhs) {
            const Vec3D dl = detail::vec3_sub(slice.vertices[lhs], fc);
            const Vec3D dr = detail::vec3_sub(slice.vertices[rhs], fc);
            const double al = std::atan2(detail::vec3_dot(dl, e2), detail::vec3_dot(dl, e1));
            const double ar = std::atan2(detail::vec3_dot(dr, e2), detail::vec3_dot(dr, e1));
            return al < ar;
        });

        seen_sorted_faces.push_back(std::move(sorted_ids));
        raw_faces.push_back(std::move(cell_slice_verts));
    }

    if (slice.vertices.size() < 4 || raw_faces.size() < 4) {
        return slice;
    }

    // Compute 3D slice centroid to orient every polygonal face strictly outward
    Vec3D center{0.0, 0.0, 0.0};
    for (const auto& v : slice.vertices) {
        center.x += v.x;
        center.y += v.y;
        center.z += v.z;
    }
    const double inv_v = 1.0 / static_cast<double>(slice.vertices.size());
    center.x *= inv_v;
    center.y *= inv_v;
    center.z *= inv_v;

    // Orient faces outward, count edge incidence, and accumulate exact area & volume
    std::vector<std::pair<uint64_t, int>> edge_counts;
    auto add_edge = [&](uint32_t a, uint32_t b) {
        const uint64_t key = (static_cast<uint64_t>(std::min(a, b)) << 32) | std::max(a, b);
        for (auto& kv : edge_counts) {
            if (kv.first == key) {
                ++kv.second;
                return;
            }
        }
        edge_counts.emplace_back(key, 1);
    };

    double total_area = 0.0;
    double total_vol6 = 0.0;

    for (auto& face : raw_faces) {
        const Vec3D& p0 = slice.vertices[face[0]];
        const Vec3D& p1 = slice.vertices[face[1]];
        const Vec3D& p2 = slice.vertices[face[2]];
        const Vec3D fn = detail::vec3_cross(detail::vec3_sub(p1, p0), detail::vec3_sub(p2, p0));
        const Vec3D to_face = detail::vec3_sub(p0, center);
        if (detail::vec3_dot(fn, to_face) < 0.0) {
            std::reverse(face.begin(), face.end());
        }

        // Edge counts & fan triangulation from face[0]
        for (size_t i = 0; i < face.size(); ++i) {
            add_edge(face[i], face[(i + 1) % face.size()]);
        }
        const Vec3D a = detail::vec3_sub(slice.vertices[face[0]], center);
        for (size_t i = 1; i + 1 < face.size(); ++i) {
            const Vec3D b = detail::vec3_sub(slice.vertices[face[i]], center);
            const Vec3D c = detail::vec3_sub(slice.vertices[face[i + 1]], center);
            const Vec3D tri_cross = detail::vec3_cross(detail::vec3_sub(b, a), detail::vec3_sub(c, a));
            total_area += 0.5 * detail::vec3_norm(tri_cross);
            total_vol6 += detail::vec3_dot(a, detail::vec3_cross(b, c));
        }
    }

    bool watertight = !edge_counts.empty();
    for (const auto& [k, cnt] : edge_counts) {
        (void)k;
        if (cnt != 2) {
            watertight = false;
        }
    }

    slice.faces = std::move(raw_faces);
    slice.num_edges = edge_counts.size();
    slice.euler_chi = static_cast<int64_t>(slice.vertices.size()) -
                      static_cast<int64_t>(slice.num_edges) +
                      static_cast<int64_t>(slice.faces.size());
    slice.watertight = watertight;
    slice.surface_area = total_area;
    slice.volume = total_vol6 / 6.0;
    return slice;
}

} // namespace cartesian::spissitude
