#pragma once

#include "cartesian/abi.hpp"
#include "cartesian/rotor4d.hpp"
#include "cartesian/spissitude.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <numbers>
#include <stdexcept>
#include <unordered_map>
#include <utility>
#include <vector>

namespace cartesian::spissitude {

/// Angles of a fixed-order product of six plane rotations (XY, XZ, XW, YZ, YW, ZW). This is a
/// generalized Euler-angle chart of SO(4): every rotation is reachable, but the chart is singular
/// (gimbal lock) for example at xz = pi/2, and angles do not compose by addition. Use `Rotor4`
/// for composition, interpolation and incremental rotation.
struct SO4Angles {
    double xy = 0.0;
    double xz = 0.0;
    double xw = 0.0;
    double yz = 0.0;
    double yw = 0.0;
    double zw = 0.0;
};

/// Convex 4D polytope with explicit combinatorial incidence (vertices, edges, 2-faces, 3-cells).
struct Polytope4D {
    std::vector<CartesianVec4> vertices;
    std::vector<std::array<uint32_t, 2>> edges;
    std::vector<std::vector<uint32_t>> faces;      // Vertex indices in cyclic order
    std::vector<std::vector<uint32_t>> cells;      // Each cell stores the indices of its vertices
    std::vector<std::vector<uint32_t>> cell_faces; // Indices of the 2-faces of each cell

    /// Fill `cell_faces` from vertex containment (called by every generator below).
    void build_incidence() {
        cell_faces.assign(cells.size(), {});
        std::vector<uint8_t> in_cell(vertices.size(), 0);
        for (size_t c = 0; c < cells.size(); ++c) {
            for (uint32_t v : cells[c]) in_cell[v] = 1;
            for (size_t f = 0; f < faces.size(); ++f) {
                if (std::all_of(faces[f].begin(), faces[f].end(), [&](uint32_t v) { return in_cell[v] != 0; })) {
                    cell_faces[c].push_back(static_cast<uint32_t>(f));
                }
            }
            for (uint32_t v : cells[c]) in_cell[v] = 0;
        }
    }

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
    std::vector<std::vector<uint32_t>> faces; // Convex polygons, consistently oriented outward
    size_t num_edges = 0;
    int64_t euler_chi = 0; // V - E + F: 2 for a solid slice, 1 for a point, segment or polygon, 0 if empty
    int dimension = -1;    // -1 empty, 0 point, 1 segment, 2 polygon, 3 solid
    bool watertight = false; // solid slice in which every edge joins exactly two faces, oppositely oriented
    double surface_area = 0.0;
    double volume = 0.0;
};

[[nodiscard]] inline double euclidean_norm_sq_4d(const CartesianVec4& v) noexcept {
    return v.x * v.x + v.y * v.y + v.z * v.z + v.w * v.w;
}

/// Apply six successive plane rotations in the fixed order (XY, XZ, XW, YZ, YW, ZW).
/// Preserves the 4D Euclidean norm to a few eps * |v|^2 per call; the error of repeated calls
/// accumulates. See `rotor_from_angles` for the equivalent composable rotor.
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

/// The rotor equal to `rotate_so4_6plane(., a)`.
[[nodiscard]] inline Rotor4 rotor_from_angles(const SO4Angles& a) noexcept {
    return Rotor4::exp(Bivector4{.xy = a.xy})
        .then(Rotor4::exp(Bivector4{.xz = a.xz}))
        .then(Rotor4::exp(Bivector4{.xw = a.xw}))
        .then(Rotor4::exp(Bivector4{.yz = a.yz}))
        .then(Rotor4::exp(Bivector4{.yw = a.yw}))
        .then(Rotor4::exp(Bivector4{.zw = a.zw}));
}

/// Rotate all vertices of a 4D polytope by a rotor, preserving incidence.
[[nodiscard]] inline Polytope4D rotate_polytope4d(const Polytope4D& poly, const Rotor4& rotor) {
    Polytope4D out = poly;
    for (auto& v : out.vertices) {
        v = rotor.apply(v);
    }
    return out;
}

/// Apply a 6-plane SO(4) rotation to all vertices of a 4D polytope, preserving incidence.
[[nodiscard]] inline Polytope4D rotate_polytope4d(const Polytope4D& poly, const SO4Angles& angles) {
    Polytope4D out = poly;
    for (auto& v : out.vertices) {
        v = rotate_so4_6plane(v, angles);
    }
    return out;
}

/// Generate the 4D Tesseract (8-cell, [-half_extent, +half_extent]^4):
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
    p.build_incidence();
    return p;
}

/// Generate the 4D 16-Cell (hyperoctahedron / 4-orthoplex, {±radius * e_i}):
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
    p.build_incidence();
    return p;
}

namespace detail {

/// Edges (pairs at distance `edge_length`) and triangles (3-cliques of the edge graph).
/// Returns the adjacency matrix. Valid for the 24-cell and the 600-cell, in which every
/// 3-clique bounds a 2-face; the f-vector and facet tests check this.
inline std::vector<std::vector<uint8_t>> build_edges_and_triangles(Polytope4D& p, double edge_length) {
    const uint32_t n = static_cast<uint32_t>(p.vertices.size());
    std::vector<std::vector<uint8_t>> adj(n, std::vector<uint8_t>(n, 0));
    const double limit = 1.01 * edge_length;
    for (uint32_t i = 0; i < n; ++i) {
        for (uint32_t j = i + 1; j < n; ++j) {
            const CartesianVec4& a = p.vertices[i];
            const CartesianVec4& b = p.vertices[j];
            const CartesianVec4 d{a.x - b.x, a.y - b.y, a.z - b.z, a.w - b.w};
            if (euclidean_norm_sq_4d(d) < limit * limit) {
                adj[i][j] = adj[j][i] = 1;
                p.edges.push_back({i, j});
            }
        }
    }
    for (const auto& e : p.edges) {
        for (uint32_t k = e[1] + 1; k < n; ++k) {
            if (adj[e[0]][k] && adj[e[1]][k]) {
                p.faces.push_back({e[0], e[1], k});
            }
        }
    }
    return adj;
}

inline CartesianVec4 vec4_from(const std::array<double, 4>& c) noexcept {
    return CartesianVec4{c[0], c[1], c[2], c[3]};
}

} // namespace detail

/// Generate the 24-cell with the given circumradius (vertices: all permutations of
/// (+-1, +-1, 0, 0), scaled): 24 vertices, 96 edges, 96 triangles, 24 octahedral cells.
[[nodiscard]] inline Polytope4D make_24cell(double circumradius = 1.0) {
    if (!(circumradius > 0.0)) {
        throw std::invalid_argument("make_24cell requires positive circumradius");
    }
    Polytope4D p;
    const double h = circumradius / std::numbers::sqrt2;
    for (size_t i = 0; i < 4; ++i) {
        for (size_t j = i + 1; j < 4; ++j) {
            for (uint32_t s = 0; s < 4; ++s) {
                std::array<double, 4> c{};
                c[i] = (s & 1u) ? -h : h;
                c[j] = (s & 2u) ? -h : h;
                p.vertices.push_back(detail::vec4_from(c));
            }
        }
    }
    (void)detail::build_edges_and_triangles(p, circumradius); // edge length equals circumradius

    // Facet normals are the vertices of the dual 24-cell: 8 of type (+-1,0,0,0) and 16 of type
    // (+-1/2)^4. In both cases the supporting value of normal.v is h.
    std::vector<std::array<double, 4>> normals;
    for (size_t i = 0; i < 4; ++i) {
        for (double sign : {1.0, -1.0}) {
            std::array<double, 4> c{};
            c[i] = sign;
            normals.push_back(c);
        }
    }
    for (uint32_t s = 0; s < 16; ++s) {
        std::array<double, 4> c{};
        for (size_t i = 0; i < 4; ++i) c[i] = ((s >> i) & 1u) ? -0.5 : 0.5;
        normals.push_back(c);
    }
    for (const auto& n : normals) {
        std::vector<uint32_t> cell;
        for (uint32_t v = 0; v < p.vertices.size(); ++v) {
            const CartesianVec4& q = p.vertices[v];
            if (n[0] * q.x + n[1] * q.y + n[2] * q.z + n[3] * q.w > 0.75 * h) {
                cell.push_back(v);
            }
        }
        p.cells.push_back(std::move(cell));
    }
    p.build_incidence();
    return p;
}

/// Generate the 600-cell with the given circumradius (vertices: the 120 unit icosians, scaled):
///   120 vertices, 720 edges, 1200 triangles, 600 tetrahedral cells.
[[nodiscard]] inline Polytope4D make_600cell(double circumradius = 1.0) {
    if (!(circumradius > 0.0)) {
        throw std::invalid_argument("make_600cell requires positive circumradius");
    }
    Polytope4D p;
    p.vertices.reserve(120);
    const double r = circumradius;
    for (size_t i = 0; i < 4; ++i) {
        for (double sign : {1.0, -1.0}) {
            std::array<double, 4> c{};
            c[i] = sign * r;
            p.vertices.push_back(detail::vec4_from(c));
        }
    }
    for (uint32_t s = 0; s < 16; ++s) {
        std::array<double, 4> c{};
        for (size_t i = 0; i < 4; ++i) c[i] = ((s >> i) & 1u) ? -0.5 * r : 0.5 * r;
        p.vertices.push_back(detail::vec4_from(c));
    }
    // Even permutations of (+-phi, +-1, +-1/phi, 0) / 2.
    const double phi = std::numbers::phi;
    const std::array<double, 4> base{0.5 * r * phi, 0.5 * r, 0.5 * r / phi, 0.0};
    std::array<size_t, 4> perm{0, 1, 2, 3};
    do {
        int inversions = 0;
        for (size_t i = 0; i < 4; ++i) {
            for (size_t j = i + 1; j < 4; ++j) {
                inversions += (perm[i] > perm[j]) ? 1 : 0;
            }
        }
        if (inversions % 2 != 0) {
            continue;
        }
        for (uint32_t s = 0; s < 8; ++s) {
            std::array<double, 4> c{};
            for (size_t i = 0; i < 3; ++i) {
                c[perm[i]] = ((s >> i) & 1u) ? -base[i] : base[i];
            }
            p.vertices.push_back(detail::vec4_from(c));
        }
    } while (std::next_permutation(perm.begin(), perm.end()));

    const auto adj = detail::build_edges_and_triangles(p, r / phi);
    for (const auto& f : p.faces) {
        for (uint32_t k = f[2] + 1; k < p.vertices.size(); ++k) {
            if (adj[f[0]][k] && adj[f[1]][k] && adj[f[2]][k]) {
                p.cells.push_back({f[0], f[1], f[2], k});
            }
        }
    }
    p.build_incidence();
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

inline uint64_t pair_key(uint32_t a, uint32_t b) noexcept {
    return (static_cast<uint64_t>(std::min(a, b)) << 32) | std::max(a, b);
}

/// Position of each vertex relative to the hyperplane: -1 below, 0 on, +1 above.
///
/// Vertices with |w - w0| <= tau count as lying on the hyperplane, starting from tau =
/// eps * circumradius. If some other vertex has |w - w0| in (tau, 8 tau], tau is raised to
/// include it, so that the vertices classified "on" are well separated from the rest. Without
/// the gap, a face with one more vertex than its affine span needs (a square, an octahedron,
/// a cube) could be classified inconsistently. The growth stops at 1e-6 * circumradius, which is
/// at least 10^4 times the starting value. The heights of a slightly tilted cell are fixed by four
/// magnitudes (three slopes and the offset of the hyperplane), each of which can raise tau by a
/// factor of about 8 (5500 in total for a cube), so the gap is found before that.
inline std::vector<int> classify_vertices(const Polytope4D& poly, double w0, double eps) {
    double scale = 0.0;
    for (const auto& v : poly.vertices) {
        scale = std::max(scale, std::sqrt(euclidean_norm_sq_4d(v)));
    }
    double tau = eps * scale;
    const double cap = 1e-6 * scale;
    for (bool grew = true; grew;) {
        grew = false;
        for (const auto& v : poly.vertices) {
            const double d = std::abs(v.w - w0);
            if (d > tau && d <= 8.0 * tau && d <= cap) {
                tau = d;
                grew = true;
            }
        }
    }
    std::vector<int> side(poly.vertices.size(), 0);
    for (size_t i = 0; i < side.size(); ++i) {
        const double d = poly.vertices[i].w - w0;
        side[i] = (d > tau) ? 1 : (d < -tau) ? -1 : 0;
    }
    return side;
}

/// Join undirected segments into one closed cycle; returns an empty vector if they do not form one.
inline std::vector<uint32_t> chain_cycle(std::vector<std::array<uint32_t, 2>> segs) {
    std::sort(segs.begin(), segs.end());
    segs.erase(std::unique(segs.begin(), segs.end()), segs.end());
    if (segs.size() < 3) {
        return {};
    }
    std::vector<uint32_t> cycle{segs[0][0]};
    uint32_t cur = segs[0][1];
    std::vector<uint8_t> used(segs.size(), 0);
    used[0] = 1;
    while (cur != cycle[0]) {
        cycle.push_back(cur);
        bool found = false;
        for (size_t i = 0; i < segs.size(); ++i) {
            if (!used[i] && (segs[i][0] == cur || segs[i][1] == cur)) {
                cur = (segs[i][0] == cur) ? segs[i][1] : segs[i][0];
                used[i] = 1;
                found = true;
                break;
            }
        }
        if (!found) {
            return {};
        }
    }
    return cycle.size() == segs.size() ? cycle : std::vector<uint32_t>{};
}

/// Orient the faces consistently by propagation across shared edges. Returns true if every edge
/// joins exactly two faces with opposite orientation and the face graph is connected.
inline bool orient_faces(std::vector<std::vector<uint32_t>>& faces, size_t& num_edges) {
    std::unordered_map<uint64_t, std::vector<uint32_t>> edge_faces;
    for (uint32_t f = 0; f < faces.size(); ++f) {
        for (size_t i = 0; i < faces[f].size(); ++i) {
            edge_faces[pair_key(faces[f][i], faces[f][(i + 1) % faces[f].size()])].push_back(f);
        }
    }
    num_edges = edge_faces.size();
    for (const auto& [key, fs] : edge_faces) {
        (void)key;
        if (fs.size() != 2 || fs[0] == fs[1]) {
            return false;
        }
    }
    const auto traverses = [&](uint32_t f, uint32_t a, uint32_t b) {
        const auto& poly = faces[f];
        for (size_t i = 0; i < poly.size(); ++i) {
            if (poly[i] == a && poly[(i + 1) % poly.size()] == b) return true;
        }
        return false;
    };
    std::vector<uint8_t> done(faces.size(), 0);
    std::vector<uint32_t> stack{0};
    done[0] = 1;
    size_t reached = 1;
    while (!stack.empty()) {
        const uint32_t f = stack.back();
        stack.pop_back();
        for (size_t i = 0; i < faces[f].size(); ++i) {
            const uint32_t a = faces[f][i];
            const uint32_t b = faces[f][(i + 1) % faces[f].size()];
            const auto& fs = edge_faces[pair_key(a, b)];
            const uint32_t g = (fs[0] == f) ? fs[1] : fs[0];
            if (!done[g]) {
                if (traverses(g, a, b)) {
                    std::reverse(faces[g].begin(), faces[g].end());
                }
                done[g] = 1;
                ++reached;
                stack.push_back(g);
            } else if (traverses(g, a, b)) {
                return false; // not orientable
            }
        }
    }
    return reached == faces.size();
}

} // namespace detail

/// Slice a convex 4D polytope with the hyperplane `w = w0`.
///
/// The incidence of the slice is derived combinatorially from the signs of w - w0 at the
/// polytope vertices, never from comparing computed 3D points: a slice vertex is a polytope
/// vertex on the hyperplane or an edge that crosses it, and a slice face is either a 2-face
/// lying in the hyperplane or the polygon cut from a 3-cell that has vertices on both sides.
/// A 3-cell lying in the hyperplane therefore contributes its own 2-faces. Slices through or
/// arbitrarily close to vertices, edges, faces and cells are handled by the same rule.
///
/// Vertices with |w - w0| <= eps * circumradius (see `detail::classify_vertices`) are treated
/// as lying on the hyperplane; coordinates, area and volume are floating-point values.
/// `eps` must be in [0, 1e-10]; values below 8 machine epsilons are raised to that level, because
/// the coordinates themselves are not more accurate.
/// `dimension` tells a solid slice from the lower-dimensional ones at the extreme positions.
/// `watertight` is false if the incidence data of `poly` does not close up along the slice.
[[nodiscard]] inline PolyhedronSlice3D slice_hyperplane_w(
    const Polytope4D& poly,
    double w0,
    double eps = 1e-12) {
    if (!std::isfinite(w0) || !(eps >= 0.0) || !(eps <= 1e-10)) {
        throw std::invalid_argument("slice_hyperplane_w requires finite w0 and 0 <= eps <= 1e-10");
    }
    eps = std::max(eps, 8.0 * std::numeric_limits<double>::epsilon());
    if (poly.cell_faces.size() != poly.cells.size()) {
        Polytope4D with_incidence = poly;
        with_incidence.build_incidence();
        return slice_hyperplane_w(with_incidence, w0, eps);
    }
    PolyhedronSlice3D slice;
    if (poly.vertices.empty()) {
        return slice;
    }
    const std::vector<int> side = detail::classify_vertices(poly, w0, eps);

    // Slice vertices are identified by polytope vertex (v, v) or by crossing edge (a, b).
    std::unordered_map<uint64_t, uint32_t> ids;
    const auto slice_vertex = [&](uint32_t a, uint32_t b) -> uint32_t {
        const auto [it, inserted] = ids.try_emplace(detail::pair_key(a, b), static_cast<uint32_t>(slice.vertices.size()));
        if (inserted) {
            const CartesianVec4& p = poly.vertices[std::min(a, b)];
            const CartesianVec4& q = poly.vertices[std::max(a, b)];
            const double t = (a == b) ? 0.0 : (w0 - p.w) / (q.w - p.w);
            slice.vertices.push_back(Vec3D{p.x + t * (q.x - p.x), p.y + t * (q.y - p.y), p.z + t * (q.z - p.z)});
        }
        return it->second;
    };
    const auto segment = [](uint32_t a, uint32_t b) {
        return std::array<uint32_t, 2>{std::min(a, b), std::max(a, b)};
    };

    for (uint32_t v = 0; v < side.size(); ++v) {
        if (side[v] == 0) (void)slice_vertex(v, v);
    }
    size_t on_edges = 0;
    for (const auto& e : poly.edges) {
        if (side[e[0]] == 0 && side[e[1]] == 0) ++on_edges;
        if (side[e[0]] * side[e[1]] < 0) (void)slice_vertex(e[0], e[1]);
    }

    // Trace of the hyperplane on every 2-face: the whole face, a segment, or nothing.
    std::vector<std::vector<uint32_t>> raw_faces;
    std::vector<std::vector<std::array<uint32_t, 2>>> face_trace(poly.faces.size());
    bool consistent = true;
    for (size_t f = 0; f < poly.faces.size(); ++f) {
        const auto& face = poly.faces[f];
        std::vector<uint32_t> pts;
        size_t on = 0;
        for (size_t i = 0; i < face.size(); ++i) {
            const uint32_t a = face[i];
            const uint32_t b = face[(i + 1) % face.size()];
            if (side[a] == 0) {
                ++on;
                pts.push_back(slice_vertex(a, a));
            }
            if (side[a] * side[b] < 0) pts.push_back(slice_vertex(a, b));
        }
        if (on == face.size()) {
            for (size_t i = 0; i < pts.size(); ++i) {
                face_trace[f].push_back(segment(pts[i], pts[(i + 1) % pts.size()]));
            }
            raw_faces.push_back(std::move(pts));
        } else if (pts.size() == 2) {
            face_trace[f].push_back(segment(pts[0], pts[1]));
        } else if (pts.size() > 2) {
            consistent = false;
        }
    }

    // Polygon cut from every 3-cell that has vertices strictly on both sides.
    for (size_t c = 0; c < poly.cells.size(); ++c) {
        bool above = false;
        bool below = false;
        for (uint32_t v : poly.cells[c]) {
            above = above || side[v] > 0;
            below = below || side[v] < 0;
        }
        if (!above || !below) {
            continue;
        }
        std::vector<std::array<uint32_t, 2>> segs;
        for (uint32_t f : poly.cell_faces[c]) {
            segs.insert(segs.end(), face_trace[f].begin(), face_trace[f].end());
        }
        std::vector<uint32_t> polygon = detail::chain_cycle(std::move(segs));
        if (polygon.empty()) {
            consistent = false;
        } else {
            raw_faces.push_back(std::move(polygon));
        }
    }

    if (slice.vertices.empty()) {
        return slice;
    }

    // The centroid is only an origin for the volume sum; it keeps small slices accurate.
    Vec3D center{};
    for (const auto& v : slice.vertices) {
        center = Vec3D{center.x + v.x, center.y + v.y, center.z + v.z};
    }
    const double inv_v = 1.0 / static_cast<double>(slice.vertices.size());
    center = Vec3D{center.x * inv_v, center.y * inv_v, center.z * inv_v};

    const bool closed = raw_faces.size() >= 4 && detail::orient_faces(raw_faces, slice.num_edges);
    if (raw_faces.size() < 4) {
        slice.dimension = raw_faces.empty() ? (slice.vertices.size() > 1 ? 1 : 0) : 2;
        slice.num_edges = on_edges;
        consistent = consistent && raw_faces.size() <= 1;
    } else {
        slice.dimension = 3;
    }

    double vol6 = 0.0;
    for (const auto& face : raw_faces) {
        const Vec3D a = detail::vec3_sub(slice.vertices[face[0]], center);
        Vec3D n{};
        for (size_t i = 1; i + 1 < face.size(); ++i) {
            const Vec3D b = detail::vec3_sub(slice.vertices[face[i]], center);
            const Vec3D c = detail::vec3_sub(slice.vertices[face[i + 1]], center);
            const Vec3D t = detail::vec3_cross(detail::vec3_sub(b, a), detail::vec3_sub(c, a));
            n = Vec3D{n.x + t.x, n.y + t.y, n.z + t.z};
        }
        slice.surface_area += 0.5 * detail::vec3_norm(n);
        vol6 += detail::vec3_dot(a, n);
    }
    if (slice.dimension == 3) {
        if (vol6 < 0.0) {
            for (auto& face : raw_faces) std::reverse(face.begin(), face.end());
        }
        slice.volume = std::abs(vol6) / 6.0;
    }
    slice.faces = std::move(raw_faces);
    slice.euler_chi = static_cast<int64_t>(slice.vertices.size()) - static_cast<int64_t>(slice.num_edges) +
                      static_cast<int64_t>(slice.faces.size());
    slice.watertight = consistent && closed && slice.euler_chi == 2;
    return slice;
}

} // namespace cartesian::spissitude
