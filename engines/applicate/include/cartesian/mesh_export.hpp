#pragma once

#include "cartesian/tape_vm.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <fstream>
#include <iomanip>
#include <limits>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <vector>

namespace cartesian::applicate {

struct Vec3 {
    double x = 0.0;
    double y = 0.0;
    double z = 0.0;
};

struct Triangle {
    uint32_t i0 = 0;
    uint32_t i1 = 0;
    uint32_t i2 = 0;
};

struct MeshExtractConfig {
    double x_min = -2.0;
    double x_max = 2.0;
    double y_min = -2.0;
    double y_max = 2.0;
    double z_min = -2.0;
    double z_max = 2.0;
    size_t nx = 32;
    size_t ny = 32;
    size_t nz = 32;
    double isovalue = 0.0;
    int edge_refine_iters = 4; // Safeguarded false-position root refinement along active edges
    /// Edge vertices are kept at least this fraction of the edge length away from both grid nodes. When the
    /// surface passes through a node, all edges meeting there would otherwise place a vertex on the node and
    /// span zero-area triangles. The cost is a displacement of at most this fraction of one edge.
    double min_edge_fraction = 1e-4;
};

/// Combinatorial and geometric quality of a triangle mesh; see `ImplicitMesh3D::analyze`.
struct MeshTopology {
    size_t edges = 0;                  // distinct undirected edges
    size_t boundary_edges = 0;         // used by exactly one triangle
    size_t nonmanifold_edges = 0;      // used by three or more triangles
    size_t misoriented_edges = 0;      // used twice in the same direction
    size_t degenerate_triangles = 0;   // zero area
    int64_t euler_characteristic = 0;  // V - E + F

    /// Closed, consistently oriented 2-manifold (edge criterion) without degenerate faces.
    [[nodiscard]] bool closed_and_oriented() const noexcept {
        return boundary_edges == 0 && nonmanifold_edges == 0 && misoriented_edges == 0 && degenerate_triangles == 0;
    }
};

/// Indexed 3D triangle mesh. Triangles are wound counter-clockwise seen from the side where F > isovalue.
/// The mesh is closed exactly when the surface stays inside the sampling box and away from non-finite
/// samples; otherwise it ends in boundary edges there.
struct ImplicitMesh3D {
    std::vector<Vec3> vertices;
    /// Unit vertex normals grad(F) / |grad(F)|, or the mean of the adjacent face normals where the gradient
    /// vanishes or is not finite.
    std::vector<Vec3> normals;
    std::vector<Triangle> triangles;
    /// Tetrahedra skipped because F was not finite at one of their corners.
    size_t skipped_nonfinite_tets = 0;

    [[nodiscard]] MeshTopology analyze() const {
        struct Use {
            uint32_t forward = 0;  // times traversed from the lower to the higher index
            uint32_t backward = 0;
        };
        std::unordered_map<uint64_t, Use> uses;
        uses.reserve(triangles.size() * 2);
        MeshTopology t;
        for (const Triangle& tri : triangles) {
            const std::array<uint32_t, 3> v = {tri.i0, tri.i1, tri.i2};
            for (size_t e = 0; e < 3; ++e) {
                const uint32_t a = v[e];
                const uint32_t b = v[(e + 1) % 3];
                Use& use = uses[(static_cast<uint64_t>(std::min(a, b)) << 32) | std::max(a, b)];
                ++(a < b ? use.forward : use.backward);
            }
            const Vec3 n = area_vector(tri);
            if (!(n.x * n.x + n.y * n.y + n.z * n.z > 0.0)) {
                ++t.degenerate_triangles;
            }
        }
        for (const auto& [key, use] : uses) {
            (void)key;
            const uint32_t total = use.forward + use.backward;
            t.boundary_edges += (total == 1) ? 1 : 0;
            t.nonmanifold_edges += (total > 2) ? 1 : 0;
            t.misoriented_edges += (total == 2 && use.forward != 1) ? 1 : 0;
        }
        t.edges = uses.size();
        t.euler_characteristic = static_cast<int64_t>(vertices.size()) - static_cast<int64_t>(t.edges) +
                                 static_cast<int64_t>(triangles.size());
        return t;
    }

    /// (b - a) x (c - a): twice the triangle area times its unit normal.
    [[nodiscard]] Vec3 area_vector(const Triangle& t) const noexcept {
        const Vec3& a = vertices[t.i0];
        const Vec3& b = vertices[t.i1];
        const Vec3& c = vertices[t.i2];
        const double ux = b.x - a.x;
        const double uy = b.y - a.y;
        const double uz = b.z - a.z;
        const double vx = c.x - a.x;
        const double vy = c.y - a.y;
        const double vz = c.z - a.z;
        return {uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx};
    }

    [[nodiscard]] double surface_area() const noexcept {
        double area = 0.0;
        for (const auto& tri : triangles) {
            const Vec3 n = area_vector(tri);
            area += 0.5 * std::sqrt(n.x * n.x + n.y * n.y + n.z * n.z);
        }
        return area;
    }

    /// Enclosed volume; meaningful only for a closed mesh.
    [[nodiscard]] double signed_volume() const noexcept {
        double vol6 = 0.0;
        for (const auto& tri : triangles) {
            const Vec3& a = vertices[tri.i0];
            const Vec3& b = vertices[tri.i1];
            const Vec3& c = vertices[tri.i2];
            const double cx = b.y * c.z - b.z * c.y;
            const double cy = b.z * c.x - b.x * c.z;
            const double cz = b.x * c.y - b.y * c.x;
            vol6 += a.x * cx + a.y * cy + a.z * cz;
        }
        return vol6 / 6.0;
    }

    /// Serialize mesh to Wavefront `.obj` format with analytical vertex normals (`v`, `vn`, `f`).
    [[nodiscard]] std::string to_obj(const std::string& object_name = "cartesian_surface") const {
        std::ostringstream oss;
        oss << std::setprecision(std::numeric_limits<double>::max_digits10);
        oss << "# Project Cartesian (Applicate C++23) Marching Tetrahedra Mesh\n";
        oss << "o " << object_name << "\n";
        for (const auto& v : vertices) {
            oss << "v " << v.x << " " << v.y << " " << v.z << "\n";
        }
        for (const auto& n : normals) {
            oss << "vn " << n.x << " " << n.y << " " << n.z << "\n";
        }
        for (const auto& t : triangles) {
            const uint32_t a = t.i0 + 1;
            const uint32_t b = t.i1 + 1;
            const uint32_t c = t.i2 + 1;
            oss << "f " << a << "//" << a << " " << b << "//" << b << " " << c << "//" << c << "\n";
        }
        return oss.str();
    }

    /// Serialize mesh to standard ASCII `.stl` format with per-facet outward normals.
    [[nodiscard]] std::string to_ascii_stl(const std::string& solid_name = "cartesian_surface") const {
        std::ostringstream oss;
        oss << std::setprecision(std::numeric_limits<double>::max_digits10);
        oss << "solid " << solid_name << "\n";
        for (const auto& t : triangles) {
            const Vec3& a = vertices[t.i0];
            const Vec3& b = vertices[t.i1];
            const Vec3& c = vertices[t.i2];
            Vec3 n = area_vector(t);
            const double nlen = std::sqrt(n.x * n.x + n.y * n.y + n.z * n.z);
            if (nlen > 0.0) {
                n = {n.x / nlen, n.y / nlen, n.z / nlen};
            }
            oss << "  facet normal " << n.x << " " << n.y << " " << n.z << "\n";
            oss << "    outer loop\n";
            oss << "      vertex " << a.x << " " << a.y << " " << a.z << "\n";
            oss << "      vertex " << b.x << " " << b.y << " " << b.z << "\n";
            oss << "      vertex " << c.x << " " << c.y << " " << c.z << "\n";
            oss << "    endloop\n";
            oss << "  endfacet\n";
        }
        oss << "endsolid " << solid_name << "\n";
        return oss.str();
    }

    void write_obj(const std::string& path, const std::string& object_name = "cartesian_surface") const {
        std::ofstream out(path, std::ios::trunc);
        if (!out) {
            throw std::runtime_error("Failed to open .obj file for writing: " + path);
        }
        out << to_obj(object_name);
        if (!out.flush()) {
            throw std::runtime_error("Failed to write .obj file: " + path);
        }
    }

    void write_ascii_stl(const std::string& path, const std::string& solid_name = "cartesian_surface") const {
        std::ofstream out(path, std::ios::trunc);
        if (!out) {
            throw std::runtime_error("Failed to open .stl file for writing: " + path);
        }
        out << to_ascii_stl(solid_name);
        if (!out.flush()) {
            throw std::runtime_error("Failed to write .stl file: " + path);
        }
    }
};

namespace detail {

/// Unit gradient of F at p, or the zero vector if the gradient vanishes or is not finite.
inline Vec3 unit_gradient(TapeEvaluator<Dual, 1>& f, const Vec3& p) noexcept {
    const std::array<double, 3> at = {p.x, p.y, p.z};
    std::array<double, 3> g{};
    for (uint32_t d = 0; d < 3; ++d) {
        g[d] = f([&](uint32_t k, size_t) noexcept { return Dual{at[k], (k == d) ? 1.0 : 0.0}; }).c[1][0];
    }
    const double len = std::sqrt(g[0] * g[0] + g[1] * g[1] + g[2] * g[2]);
    if (len > 0.0 && std::isfinite(len)) {
        return {g[0] / len, g[1] / len, g[2] / len};
    }
    return {};
}

inline uint64_t canonical_edge_key(uint32_t a, uint32_t b) noexcept {
    const uint32_t lo = (a < b) ? a : b;
    const uint32_t hi = (a < b) ? b : a;
    return (static_cast<uint64_t>(lo) << 32) | static_cast<uint64_t>(hi);
}

/// Kuhn's six tetrahedra around the cube diagonal 0-7. Corner index = dx | dy << 1 | dz << 2. The
/// triangulations of neighbouring cubes agree on the shared faces.
inline constexpr std::array<std::array<int, 4>, 6> kKuhnTets = {{
    {{0, 1, 3, 7}},
    {{0, 5, 1, 7}},
    {{0, 2, 6, 7}},
    {{0, 3, 2, 7}},
    {{0, 4, 5, 7}},
    {{0, 6, 4, 7}},
}};

/// Sign of det[b - a, c - a, d - a] for cube corners a, b, c, d.
[[nodiscard]] constexpr int corner_orientation(int a, int b, int c, int d) noexcept {
    const auto bit = [](int corner, int axis) { return (corner >> axis) & 1; };
    const auto e = [&](int corner, int axis) { return bit(corner, axis) - bit(a, axis); };
    return e(b, 0) * (e(c, 1) * e(d, 2) - e(c, 2) * e(d, 1)) - e(b, 1) * (e(c, 0) * e(d, 2) - e(c, 2) * e(d, 0)) +
           e(b, 2) * (e(c, 0) * e(d, 1) - e(c, 1) * e(d, 0));
}

} // namespace detail

/// Marching tetrahedra for F(x, y, z) = isovalue on a regular grid, using a conforming decomposition of each
/// cube into six tetrahedra and one shared vertex per crossed grid edge.
///
/// A corner is inside iff F < isovalue, so an exact zero counts as outside. The piecewise-linear level set of
/// that sign pattern has no ambiguous cases: every interior mesh edge belongs to exactly two triangles. The
/// winding comes from the orientation of the tetrahedron, not from gradients, so adjacent triangles always
/// agree. Vertices stay strictly inside their edges (`min_edge_fraction`), which excludes zero-area triangles
/// also when the surface passes through grid nodes.
///
/// Only sign changes between grid nodes are seen: features smaller than a cell can be missed, and a pole
/// across which F changes sign (1/x at x = 0) yields a spurious sheet if no node samples it. Tetrahedra
/// with a non-finite corner sample are skipped and counted, leaving a boundary.
[[nodiscard]] inline ImplicitMesh3D extract_marching_tetrahedra(
    const CartesianTapeView& tape,
    const MeshExtractConfig& cfg) {
    if (cfg.nx < 2 || cfg.ny < 2 || cfg.nz < 2) {
        throw std::invalid_argument("extract_marching_tetrahedra requires nx, ny, nz >= 2");
    }
    const auto bad_axis = [](double lo, double hi) { return !(hi > lo) || !std::isfinite(lo) || !std::isfinite(hi); };
    if (bad_axis(cfg.x_min, cfg.x_max) || bad_axis(cfg.y_min, cfg.y_max) || bad_axis(cfg.z_min, cfg.z_max)) {
        throw std::invalid_argument("extract_marching_tetrahedra requires a finite, non-empty bounding box");
    }
    if (!std::isfinite(cfg.isovalue) || !(cfg.min_edge_fraction > 0.0 && cfg.min_edge_fraction < 0.5)) {
        throw std::invalid_argument("extract_marching_tetrahedra requires a finite isovalue and 0 < min_edge_fraction < 0.5");
    }
    constexpr size_t kMaxNodes = std::numeric_limits<uint32_t>::max();
    if (cfg.nx >= kMaxNodes || cfg.ny >= kMaxNodes || cfg.nz >= kMaxNodes ||
        cfg.nx + 1 > kMaxNodes / (cfg.ny + 1) || (cfg.nx + 1) * (cfg.ny + 1) > kMaxNodes / (cfg.nz + 1)) {
        throw std::invalid_argument("extract_marching_tetrahedra grid has more nodes than a 32-bit index can address");
    }
    TapeEvaluator<double, 1> scalar(tape, 3);
    TapeEvaluator<Dual, 1> gradient(tape, 3);
    const auto f_at = [&](const Vec3& p) noexcept {
        const std::array<double, 3> at = {p.x, p.y, p.z};
        return scalar([&](uint32_t k, size_t) noexcept { return at[k]; }).c[0][0] - cfg.isovalue;
    };

    const size_t gx = cfg.nx + 1;
    const size_t gy = cfg.ny + 1;
    const size_t gz = cfg.nz + 1;
    const double dx = (cfg.x_max - cfg.x_min) / static_cast<double>(cfg.nx);
    const double dy = (cfg.y_max - cfg.y_min) / static_cast<double>(cfg.ny);
    const double dz = (cfg.z_max - cfg.z_min) / static_cast<double>(cfg.nz);
    const auto grid_idx = [&](size_t i, size_t j, size_t k) noexcept {
        return static_cast<uint32_t>((k * gy + j) * gx + i);
    };
    const auto grid_pos = [&](size_t i, size_t j, size_t k) noexcept {
        return Vec3{cfg.x_min + static_cast<double>(i) * dx, cfg.y_min + static_cast<double>(j) * dy,
                    cfg.z_min + static_cast<double>(k) * dz};
    };

    std::vector<double> field(gx * gy * gz);
    for (size_t k = 0; k < gz; ++k) {
        for (size_t j = 0; j < gy; ++j) {
            for (size_t i = 0; i < gx; ++i) {
                field[grid_idx(i, j, k)] = f_at(grid_pos(i, j, k));
            }
        }
    }

    ImplicitMesh3D mesh;
    std::unordered_map<uint64_t, uint32_t> edge_vertex_cache;

    // Root of F along the edge pa-pb as a fraction t, by safeguarded false position (Illinois variant).
    const auto edge_root = [&](const Vec3& pa, double fa, const Vec3& pb, double fb) noexcept {
        const auto at = [&](double t) noexcept {
            return Vec3{pa.x + t * (pb.x - pa.x), pa.y + t * (pb.y - pa.y), pa.z + t * (pb.z - pa.z)};
        };
        double lo = 0.0;
        double hi = 1.0;
        double wlo = fa;
        double whi = fb;
        double t = -wlo / (whi - wlo);
        int last_side = 0;
        // Relative to the corner values, so that scaling F by a constant does not move the surface.
        const double tolerance = 1e-12 * std::max(std::abs(fa), std::abs(fb));
        for (int iter = 0; iter < cfg.edge_refine_iters; ++iter) {
            const double fm = f_at(at(t));
            if (std::abs(fm) <= tolerance || !std::isfinite(fm)) {
                break;
            }
            if ((fm < 0.0) == (fa < 0.0)) {
                lo = t;
                wlo = fm;
                if (last_side == -1) {
                    whi *= 0.5;
                }
                last_side = -1;
            } else {
                hi = t;
                whi = fm;
                if (last_side == 1) {
                    wlo *= 0.5;
                }
                last_side = 1;
            }
            const double next = lo - wlo * (hi - lo) / (whi - wlo);
            t = (next >= lo && next <= hi) ? next : 0.5 * (lo + hi);
        }
        return at(std::clamp(t, cfg.min_edge_fraction, 1.0 - cfg.min_edge_fraction));
    };

    for (size_t k = 0; k < cfg.nz; ++k) {
        for (size_t j = 0; j < cfg.ny; ++j) {
            for (size_t i = 0; i < cfg.nx; ++i) {
                std::array<uint32_t, 8> cid;
                std::array<double, 8> f;
                int n_inside = 0;
                int n_finite = 0;
                for (size_t c = 0; c < 8; ++c) {
                    cid[c] = grid_idx(i + (c & 1), j + ((c >> 1) & 1), k + ((c >> 2) & 1));
                    f[c] = field[cid[c]];
                    n_inside += (f[c] < 0.0) ? 1 : 0;
                    n_finite += std::isfinite(f[c]) ? 1 : 0;
                }
                if (n_finite == 8 && (n_inside == 0 || n_inside == 8)) {
                    continue;
                }

                const auto edge_vertex = [&](int a, int b) -> uint32_t {
                    if (cid[static_cast<size_t>(b)] < cid[static_cast<size_t>(a)]) {
                        std::swap(a, b); // one canonical direction per edge
                    }
                    const auto ca = static_cast<size_t>(a);
                    const auto cb = static_cast<size_t>(b);
                    const auto [it, inserted] = edge_vertex_cache.try_emplace(
                        detail::canonical_edge_key(cid[ca], cid[cb]), static_cast<uint32_t>(mesh.vertices.size()));
                    if (inserted) {
                        const auto pos = [&](size_t c) {
                            return grid_pos(i + (c & 1), j + ((c >> 1) & 1), k + ((c >> 2) & 1));
                        };
                        const Vec3 v = edge_root(pos(ca), f[ca], pos(cb), f[cb]);
                        mesh.vertices.push_back(v);
                        mesh.normals.push_back(detail::unit_gradient(gradient, v));
                    }
                    return it->second;
                };
                const auto emit = [&](uint32_t a, uint32_t b, uint32_t c, bool flip) {
                    mesh.triangles.push_back(flip ? Triangle{a, c, b} : Triangle{a, b, c});
                };

                for (const auto& tet : detail::kKuhnTets) {
                    std::array<int, 4> in{};
                    std::array<int, 4> out{};
                    size_t n_in = 0;
                    size_t n_out = 0;
                    bool finite = true;
                    for (const int corner : tet) {
                        const double fc = f[static_cast<size_t>(corner)];
                        finite = finite && std::isfinite(fc);
                        if (fc < 0.0) {
                            in[n_in++] = corner;
                        } else {
                            out[n_out++] = corner;
                        }
                    }
                    if (!finite) {
                        ++mesh.skipped_nonfinite_tets;
                        continue;
                    }
                    // For a positively oriented (in, out0, out1, out2) the triangle through the three edges
                    // at `in` is counter-clockwise seen from the outside; the other cases follow by symmetry.
                    if (n_in == 1) {
                        const bool flip = detail::corner_orientation(in[0], out[0], out[1], out[2]) < 0;
                        emit(edge_vertex(in[0], out[0]), edge_vertex(in[0], out[1]), edge_vertex(in[0], out[2]), flip);
                    } else if (n_in == 3) {
                        const bool flip = detail::corner_orientation(out[0], in[0], in[1], in[2]) > 0;
                        emit(edge_vertex(out[0], in[0]), edge_vertex(out[0], in[1]), edge_vertex(out[0], in[2]), flip);
                    } else if (n_in == 2) {
                        const bool flip = detail::corner_orientation(in[0], in[1], out[0], out[1]) < 0;
                        const uint32_t q0 = edge_vertex(in[0], out[0]);
                        const uint32_t q1 = edge_vertex(in[0], out[1]);
                        const uint32_t q2 = edge_vertex(in[1], out[1]);
                        const uint32_t q3 = edge_vertex(in[1], out[0]);
                        emit(q0, q1, q2, flip);
                        emit(q0, q2, q3, flip);
                    }
                }
            }
        }
    }

    // Replace missing gradient normals by the area-weighted mean of the adjacent face normals.
    std::vector<uint8_t> missing(mesh.vertices.size(), 0);
    bool any_missing = false;
    for (size_t v = 0; v < mesh.normals.size(); ++v) {
        const Vec3& n = mesh.normals[v];
        missing[v] = (n.x == 0.0 && n.y == 0.0 && n.z == 0.0) ? 1 : 0;
        any_missing = any_missing || missing[v] != 0;
    }
    if (any_missing) {
        for (const Triangle& t : mesh.triangles) {
            const Vec3 a = mesh.area_vector(t);
            for (const uint32_t v : {t.i0, t.i1, t.i2}) {
                if (missing[v] != 0) {
                    Vec3& n = mesh.normals[v];
                    n = {n.x + a.x, n.y + a.y, n.z + a.z};
                }
            }
        }
        for (size_t v = 0; v < mesh.normals.size(); ++v) {
            if (missing[v] != 0) {
                Vec3& n = mesh.normals[v];
                const double len = std::sqrt(n.x * n.x + n.y * n.y + n.z * n.z);
                n = (len > 0.0) ? Vec3{n.x / len, n.y / len, n.z / len} : Vec3{0.0, 0.0, 1.0};
            }
        }
    }
    return mesh;
}

} // namespace cartesian::applicate
