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
#include <utility>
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
    /// Leave out triangles where F changes its sign without a zero, as at a pole or a step (see `find_crossing`).
    bool drop_jumps = false;
};

/// Combinatorial and geometric quality of a triangle mesh; see `ImplicitMesh3D::analyze`.
struct MeshTopology {
    size_t edges = 0;                  // distinct undirected edges
    size_t boundary_edges = 0;         // used by exactly one triangle
    size_t nonmanifold_edges = 0;      // used by three or more triangles
    size_t misoriented_edges = 0;      // used twice in the same direction
    size_t degenerate_triangles = 0;   // zero area
    size_t components = 0;             // connected parts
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
    /// Triangles left out because F changes its sign there without a zero; only with `drop_jumps`.
    size_t jump_triangles = 0;
    /// Numbers of the triangles that end where the formula has no value any more, in rising order; only of a `HeightMesh`.
    std::vector<uint32_t> ended_triangles;
    /// The vertices on that edge of the domain, in rising order.
    std::vector<uint32_t> ended_vertices;

    /// Counts edges and parts. Needs about 28 bytes per triangle and 12 per vertex beside the mesh.
    [[nodiscard]] MeshTopology analyze() const {
        return analyze([](uint32_t, uint32_t) {});
    }
    /// The same, and calls `on_boundary(a, b)` with the vertices of every edge that only one triangle uses.
    template <class F>
    [[nodiscard]] MeshTopology analyze(const F& on_boundary) const {
        MeshTopology t;
        // Every directed edge is filed under its lower vertex: the higher one, times two, plus the direction.
        std::vector<uint32_t> start(vertices.size() + 1, 0);
        const auto each_edge = [&](const auto& f) {
            for (const Triangle& tri : triangles) {
                f(tri.i0, tri.i1);
                f(tri.i1, tri.i2);
                f(tri.i2, tri.i0);
            }
        };
        each_edge([&](uint32_t a, uint32_t b) { ++start[std::min(a, b)]; });
        uint32_t sum = 0;
        for (uint32_t& s : start) {
            sum += std::exchange(s, sum);
        }
        std::vector<uint64_t> uses(3 * triangles.size());
        each_edge([&](uint32_t a, uint32_t b) {
            uses[start[std::min(a, b)]++] = (uint64_t{std::max(a, b)} << 1) | (a < b ? 1U : 0U);
        });
        for (size_t v = 0, first = 0; v < vertices.size(); ++v) { // `start[v]` is now the end of v
            const size_t end = start[v];
            const auto at = [&](size_t i) { return uses.begin() + static_cast<std::ptrdiff_t>(i); };
            std::sort(at(first), at(end));
            while (first < end) {
                const uint64_t other = uses[first] >> 1;
                size_t total = 0;
                size_t forward = 0;
                for (; first < end && uses[first] >> 1 == other; ++first, ++total) {
                    forward += uses[first] & 1U;
                }
                ++t.edges;
                t.nonmanifold_edges += (total > 2) ? 1 : 0;
                t.misoriented_edges += (total == 2 && forward != 1) ? 1 : 0;
                if (total == 1) {
                    ++t.boundary_edges;
                    on_boundary(static_cast<uint32_t>(v), static_cast<uint32_t>(other));
                }
            }
        }
        // Parts: every vertex points towards the representative of its part.
        std::vector<uint32_t>& parent = start;
        for (size_t v = 0; v < parent.size(); ++v) {
            parent[v] = static_cast<uint32_t>(v);
        }
        const auto root = [&](uint32_t v) {
            while (parent[v] != v) {
                v = parent[v] = parent[parent[v]];
            }
            return v;
        };
        t.components = vertices.size();
        each_edge([&](uint32_t a, uint32_t b) {
            const uint32_t ra = root(a);
            const uint32_t rb = root(b);
            if (ra != rb) {
                parent[std::max(ra, rb)] = std::min(ra, rb);
                --t.components;
            }
        });
        for (const Triangle& tri : triangles) {
            const Vec3 n = area_vector(tri);
            if (!(n.x * n.x + n.y * n.y + n.z * n.z > 0.0)) {
                ++t.degenerate_triangles;
            }
        }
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

    /// Enclosed volume; meaningful only for a closed mesh. It does not depend on `origin`, but its rounding error does:
    /// far from 0, a point near the mesh is needed.
    [[nodiscard]] double signed_volume(const Vec3& origin = {}) const noexcept {
        const auto from_origin = [&](uint32_t i) { return Vec3{vertices[i].x - origin.x, vertices[i].y - origin.y, vertices[i].z - origin.z}; };
        double vol6 = 0.0;
        for (const auto& tri : triangles) {
            const Vec3 a = from_origin(tri.i0);
            const Vec3 b = from_origin(tri.i1);
            const Vec3 c = from_origin(tri.i2);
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

/// v / |v|, or the zero vector if v is zero or not finite.
[[nodiscard]] inline Vec3 unit_or_zero(const Vec3& v) noexcept {
    const double len = std::sqrt(v.x * v.x + v.y * v.y + v.z * v.z);
    return (len > 0.0 && std::isfinite(len)) ? Vec3{v.x / len, v.y / len, v.z / len} : Vec3{};
}

/// Gradient of F at p.
inline Vec3 gradient_at(TapeEvaluator<Dual, 3>& f, const Vec3& p) noexcept {
    const std::array<double, 3> at = {p.x, p.y, p.z};
    const auto& r = f([&](uint32_t k, size_t lane) noexcept { return Dual{at[k], (k == lane) ? 1.0 : 0.0}; });
    return {r.c[1][0], r.c[1][1], r.c[1][2]};
}

/// Place t in [0, 1] where a function with values fa at 0 and fb at 1 of different sign changes its sign.
struct Crossing {
    double t = 0.5;
    /// The function changes its sign, but its values near t stay away from 0 or do not exist: a pole or a step.
    bool jump = false;
};

/// Safeguarded false position (Illinois variant) with `iterations` evaluations of `f(t)`.
///
/// With `find_jumps`, a crossing at which |f| is still above a thousandth of the larger corner value is halved up to 50
/// times. If |f| does not fall below that bound on either side, the crossing is called a jump. A continuous function
/// passes unless it climbs that far within 1e-15 of the edge; a step to less than a thousandth is not noticed.
template <class F>
[[nodiscard]] Crossing find_crossing(const F& f, double fa, double fb, int iterations, bool find_jumps) noexcept {
    double lo = 0.0;
    double hi = 1.0;
    double wlo = fa;
    double whi = fb;
    double t = -wlo / (whi - wlo);
    int last_side = 0;
    // Relative to the corner values, so that scaling f by a constant does not move the crossing.
    const double largest = std::max(std::abs(fa), std::abs(fb));
    const double tolerance = 1e-12 * largest;
    for (int iter = 0; iter < iterations; ++iter) {
        const double fm = f(t);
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
    if (!find_jumps || std::abs(f(t)) <= 1e-3 * largest) {
        return {t, false};
    }
    for (int iter = 0; iter < 50; ++iter) {
        t = 0.5 * (lo + hi);
        const double fm = f(t);
        if (std::abs(fm) <= 1e-3 * largest) {
            return {t, false};
        }
        if (!std::isfinite(fm)) {
            break;
        }
        ((fm < 0.0) == (fa < 0.0) ? lo : hi) = t;
    }
    return {t, true};
}

/// Replaces missing (zero) normals by the area-weighted mean of the adjacent face normals.
inline void fill_missing_normals(ImplicitMesh3D& mesh) {
    std::vector<uint8_t> missing(mesh.normals.size(), 0);
    bool any_missing = false;
    for (size_t v = 0; v < mesh.normals.size(); ++v) {
        const Vec3& n = mesh.normals[v];
        missing[v] = (n.x == 0.0 && n.y == 0.0 && n.z == 0.0) ? 1 : 0;
        any_missing = any_missing || missing[v] != 0;
    }
    if (!any_missing) {
        return;
    }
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
            n = unit_or_zero(n);
            if (n.x == 0.0 && n.y == 0.0 && n.z == 0.0) {
                n = {0.0, 0.0, 1.0};
            }
        }
    }
}

/// Removes vertices that no triangle uses. The order of the others stays.
inline void remove_unused_vertices(ImplicitMesh3D& mesh) {
    std::vector<uint32_t> number(mesh.vertices.size(), 0);
    for (const Triangle& t : mesh.triangles) {
        number[t.i0] = number[t.i1] = number[t.i2] = 1;
    }
    uint32_t kept = 0;
    for (size_t v = 0; v < number.size(); ++v) {
        if (number[v] != 0) {
            mesh.vertices[kept] = mesh.vertices[v];
            mesh.normals[kept] = mesh.normals[v];
            number[v] = kept++;
        }
    }
    mesh.vertices.resize(kept);
    mesh.normals.resize(kept);
    for (Triangle& t : mesh.triangles) {
        t = {number[t.i0], number[t.i1], number[t.i2]};
    }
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
/// Only sign changes between grid nodes are seen. Features smaller than a cell can be missed, and so can parts of any
/// extent: a surface on which F is 0 without changing its sign, such as (x^2 + y^2 + z^2 - 9)^2 = 0, and two sheets
/// between the same two layers of nodes. A pole
/// across which F changes sign (1/x at x = 0) yields a spurious sheet if no node samples it, unless `drop_jumps`
/// is set. Tetrahedra with a non-finite corner sample are skipped and counted, leaving a boundary.
///
/// The work is divided into layers, so that a caller can show progress and stop between two calls of `advance`. After
/// the sampling, `vertices()` and `triangles()` are the numbers before any memory is taken for them: exact, or upper
/// bounds if samples are not finite or `drop_jumps` is set. The instruction and constant arrays of the tape must outlive the object.
class MarchingTetrahedra {
public:
    MarchingTetrahedra(const CartesianTapeView& tape, const MeshExtractConfig& cfg)
        : cfg_(checked(cfg)), scalar_(tape, 3), row_(tape, 3), gradient_(tape, 3), gx_(cfg.nx + 1), gy_(cfg.ny + 1), gz_(cfg.nz + 1),
          dx_((cfg.x_max - cfg.x_min) / static_cast<double>(cfg.nx)), dy_((cfg.y_max - cfg.y_min) / static_cast<double>(cfg.ny)),
          dz_((cfg.z_max - cfg.z_min) / static_cast<double>(cfg.nz)) {}

    /// Bytes for the samples and the numbers of the vertices, without the mesh. Infinite if the grid is refused.
    [[nodiscard]] static double grid_bytes(const MeshExtractConfig& cfg) noexcept {
        const double layer = (static_cast<double>(cfg.nx) + 1.0) * (static_cast<double>(cfg.ny) + 1.0);
        const double nodes = layer * (static_cast<double>(cfg.nz) + 1.0);
        return nodes < kMaxNodes ? nodes * sizeof(double) + layer * 2.0 * kDirections * sizeof(uint32_t)
                                 : std::numeric_limits<double>::infinity();
    }
    [[nodiscard]] bool sampled() const noexcept { return layer_ >= gz_; }
    [[nodiscard]] bool finished() const noexcept { return layer_ == gz_ + cfg_.nz; }
    [[nodiscard]] double progress() const noexcept { return static_cast<double>(layer_) / static_cast<double>(gz_ + cfg_.nz); }
    /// Nodes at which F has no finite value.
    [[nodiscard]] size_t undefined_samples() const noexcept { return undefined_; }
    [[nodiscard]] size_t vertices() const noexcept { return vertices_; }
    [[nodiscard]] size_t triangles() const noexcept { return triangles_; }

    /// One layer of samples, or of cells. Does nothing at the end.
    void advance() {
        if (finished()) {
            return;
        }
        if (layer_ == 0) {
            field_.resize(gx_ * gy_ * gz_);
        }
        if (!sampled()) {
            sample(layer_);
            if (layer_ > 0) {
                count(layer_ - 1);
            }
        } else {
            if (layer_ == gz_) {
                mesh_.vertices.reserve(vertices_);
                mesh_.normals.reserve(vertices_);
                mesh_.triangles.reserve(triangles_);
                numbers_.assign(2 * kDirections * gx_ * gy_, kNone);
            }
            triangulate(layer_ - gz_);
        }
        ++layer_;
        if (finished()) {
            field_ = {};
            numbers_ = {};
            if (mesh_.jump_triangles != 0) {
                detail::remove_unused_vertices(mesh_);
            }
            detail::fill_missing_normals(mesh_);
        }
    }

    /// The mesh; complete once `finished()`.
    [[nodiscard]] ImplicitMesh3D take() noexcept { return std::move(mesh_); }

private:
    /// Every edge of the tetrahedra leads from a node to one of the seven nodes with some higher coordinates.
    static constexpr size_t kDirections = 7;
    static constexpr uint32_t kNone = std::numeric_limits<uint32_t>::max();
    static constexpr uint32_t kJump = kNone - 1;
    static constexpr double kMaxNodes = 4294967295.0;

    static const MeshExtractConfig& checked(const MeshExtractConfig& cfg) {
        if (cfg.nx < 2 || cfg.ny < 2 || cfg.nz < 2) {
            throw std::invalid_argument("extract_marching_tetrahedra requires nx, ny, nz >= 2");
        }
        const auto bad_axis = [](double lo, double hi) { return !(hi > lo) || !std::isfinite(lo) || !std::isfinite(hi) || !std::isfinite(hi - lo); };
        if (bad_axis(cfg.x_min, cfg.x_max) || bad_axis(cfg.y_min, cfg.y_max) || bad_axis(cfg.z_min, cfg.z_max)) {
            throw std::invalid_argument("extract_marching_tetrahedra requires a finite, non-empty bounding box");
        }
        if (!std::isfinite(cfg.isovalue) || !(cfg.min_edge_fraction > 0.0 && cfg.min_edge_fraction < 0.5)) {
            throw std::invalid_argument("extract_marching_tetrahedra requires a finite isovalue and 0 < min_edge_fraction < 0.5");
        }
        if (std::isinf(grid_bytes(cfg)) || !(grid_bytes(cfg) < 0.5 * static_cast<double>(std::numeric_limits<size_t>::max()))) {
            throw std::invalid_argument("extract_marching_tetrahedra grid has more nodes than a 32-bit index can address");
        }
        return cfg;
    }

    [[nodiscard]] double value(const Vec3& p) noexcept {
        const std::array<double, 3> at = {p.x, p.y, p.z};
        return scalar_([&](uint32_t k, size_t) noexcept { return at[k]; }).c[0][0] - cfg_.isovalue;
    }
    [[nodiscard]] size_t node(size_t i, size_t j, size_t k) const noexcept { return (k * gy_ + j) * gx_ + i; }
    [[nodiscard]] Vec3 position(size_t i, size_t j, size_t k) const noexcept {
        return {cfg_.x_min + static_cast<double>(i) * dx_, cfg_.y_min + static_cast<double>(j) * dy_, cfg_.z_min + static_cast<double>(k) * dz_};
    }

    void sample(size_t k) noexcept {
        for (size_t j = 0; j < gy_; ++j) {
            double* out = &field_[node(0, j, k)];
            size_t i = 0;
            for (; i + kLanes <= gx_; i += kLanes) {
                const auto& r = row_([&](uint32_t axis, size_t lane) noexcept {
                    const Vec3 p = position(i + lane, j, k);
                    return axis == 0 ? p.x : axis == 1 ? p.y : p.z;
                });
                for (size_t lane = 0; lane < kLanes; ++lane) {
                    out[i + lane] = r.c[0][lane] - cfg_.isovalue;
                }
            }
            for (; i < gx_; ++i) {
                out[i] = value(position(i, j, k));
            }
            undefined_ += static_cast<size_t>(std::count_if(out, out + gx_, [](double f) { return !std::isfinite(f); }));
        }
    }

    /// The eight samples of a cell. Returns false if no triangle and no undefined corner is in it.
    [[nodiscard]] bool corners(size_t i, size_t j, size_t k, std::array<double, 8>& f) const noexcept {
        const size_t at = node(i, j, k);
        int inside = 0;
        int finite = 0;
        for (size_t c = 0; c < 8; ++c) {
            f[c] = field_[at + (c & 1) + ((c >> 1) & 1) * gx_ + ((c >> 2) & 1) * gx_ * gy_];
            inside += (f[c] < 0.0) ? 1 : 0;
            finite += std::isfinite(f[c]) ? 1 : 0;
        }
        return finite != 8 || (inside != 0 && inside != 8);
    }

    /// Calls `f(in, number of them, out)` for every tetrahedron of the cell that the surface may cross, and `undefined()`
    /// for every one with a corner without a value.
    template <class F, class U>
    static void each_tetrahedron(const std::array<double, 8>& value, const F& f, const U& undefined) {
        for (const auto& tet : detail::kKuhnTets) {
            std::array<int, 4> in{};
            std::array<int, 4> out{};
            size_t n_in = 0;
            size_t n_out = 0;
            bool finite = true;
            for (const int corner : tet) {
                const double fc = value[static_cast<size_t>(corner)];
                finite = finite && std::isfinite(fc);
                if (fc < 0.0) {
                    in[n_in++] = corner;
                } else {
                    out[n_out++] = corner;
                }
            }
            if (!finite) {
                undefined();
            } else if (n_in != 0 && n_out != 0) {
                f(in, n_in, out);
            }
        }
    }

    void count(size_t k) noexcept {
        std::array<double, 8> f;
        for (size_t j = 0; j < cfg_.ny; ++j) {
            for (size_t i = 0; i < cfg_.nx; ++i) {
                if (corners(i, j, k, f)) {
                    each_tetrahedron(f, [&](const auto&, size_t n_in, const auto&) { triangles_ += (n_in == 2) ? 2 : 1; }, [] {});
                }
            }
        }
        // Edges that start in layer k; those of the last layer are added with the last cells.
        for (size_t layer = k; layer <= k + (k + 1 == cfg_.nz ? 1U : 0U); ++layer) {
            for (size_t j = 0; j < gy_; ++j) {
                for (size_t i = 0; i < gx_; ++i) {
                    const double here = field_[node(i, j, layer)];
                    if (!std::isfinite(here)) {
                        continue;
                    }
                    for (size_t d = 1; d <= kDirections; ++d) {
                        const size_t x = i + (d & 1);
                        const size_t y = j + ((d >> 1) & 1);
                        const size_t z = layer + (d >> 2);
                        if (x < gx_ && y < gy_ && z < gz_) {
                            const double there = field_[node(x, y, z)];
                            vertices_ += (std::isfinite(there) && (here < 0.0) != (there < 0.0)) ? 1U : 0U;
                        }
                    }
                }
            }
        }
    }

    /// Number of the vertex on the edge between two corners of the cell, `kJump` if there is none.
    [[nodiscard]] uint32_t edge_vertex(size_t i, size_t j, size_t k, const std::array<double, 8>& f, int a, int b) {
        const auto ca = static_cast<size_t>(std::min(a, b)); // one canonical direction per edge
        const auto cb = static_cast<size_t>(std::max(a, b));
        const auto place = [&](size_t c) { return std::array<size_t, 3>{i + (c & 1), j + ((c >> 1) & 1), k + ((c >> 2) & 1)}; };
        const auto pa = place(ca);
        uint32_t& number = numbers_[(((pa[2] & 1) * gy_ + pa[1]) * gx_ + pa[0]) * kDirections + (ca ^ cb) - 1];
        if (number != kNone) {
            return number;
        }
        const auto pb = place(cb);
        const Vec3 from = position(pa[0], pa[1], pa[2]);
        const Vec3 to = position(pb[0], pb[1], pb[2]);
        const auto at = [&](double t) noexcept {
            return Vec3{from.x + t * (to.x - from.x), from.y + t * (to.y - from.y), from.z + t * (to.z - from.z)};
        };
        const auto crossing =
            detail::find_crossing([&](double t) noexcept { return value(at(t)); }, f[ca], f[cb], cfg_.edge_refine_iters, cfg_.drop_jumps);
        if (crossing.jump) {
            return number = kJump;
        }
        const Vec3 v = at(std::clamp(crossing.t, cfg_.min_edge_fraction, 1.0 - cfg_.min_edge_fraction));
        number = static_cast<uint32_t>(mesh_.vertices.size());
        mesh_.vertices.push_back(v);
        mesh_.normals.push_back(detail::unit_or_zero(detail::gradient_at(gradient_, v)));
        return number;
    }

    void triangulate(size_t k) {
        // The upper layer of nodes is new; the lower one was the upper one of the cells before.
        const size_t half = kDirections * gx_ * gy_;
        std::fill_n(numbers_.begin() + static_cast<std::ptrdiff_t>(((k + 1) & 1) * half), half, kNone);
        std::array<double, 8> f;
        for (size_t j = 0; j < cfg_.ny; ++j) {
            for (size_t i = 0; i < cfg_.nx; ++i) {
                if (!corners(i, j, k, f)) {
                    continue;
                }
                const auto vertex = [&](int a, int b) { return edge_vertex(i, j, k, f, a, b); };
                const auto emit = [&](uint32_t a, uint32_t b, uint32_t c, bool flip) {
                    if (a == kJump || b == kJump || c == kJump) {
                        ++mesh_.jump_triangles;
                    } else {
                        mesh_.triangles.push_back(flip ? Triangle{a, c, b} : Triangle{a, b, c});
                    }
                };
                // For a positively oriented (in, out0, out1, out2) the triangle through the three edges
                // at `in` is counter-clockwise seen from the outside; the other cases follow by symmetry.
                // The vertices are named one after the other, because the order in which a compiler evaluates
                // arguments is open and would change their numbers.
                each_tetrahedron(f, [&](const std::array<int, 4>& in, size_t n_in, const std::array<int, 4>& out) {
                    if (n_in == 2) {
                        const bool flip = detail::corner_orientation(in[0], in[1], out[0], out[1]) < 0;
                        const uint32_t q0 = vertex(in[0], out[0]);
                        const uint32_t q1 = vertex(in[0], out[1]);
                        const uint32_t q2 = vertex(in[1], out[1]);
                        const uint32_t q3 = vertex(in[1], out[0]);
                        emit(q0, q1, q2, flip);
                        emit(q0, q2, q3, flip);
                        return;
                    }
                    const int apex = (n_in == 1) ? in[0] : out[0];
                    const std::array<int, 4>& base = (n_in == 1) ? out : in;
                    const int orientation = detail::corner_orientation(apex, base[0], base[1], base[2]);
                    const uint32_t q0 = vertex(apex, base[0]);
                    const uint32_t q1 = vertex(apex, base[1]);
                    const uint32_t q2 = vertex(apex, base[2]);
                    emit(q0, q1, q2, (n_in == 1) ? orientation < 0 : orientation > 0);
                }, [&] { ++mesh_.skipped_nonfinite_tets; });
            }
        }
    }

    static constexpr size_t kLanes = 8;
    MeshExtractConfig cfg_;
    TapeEvaluator<double, 1> scalar_;
    TapeEvaluator<double, kLanes> row_;
    TapeEvaluator<Dual, 3> gradient_;
    size_t gx_, gy_, gz_; // nodes per axis
    double dx_, dy_, dz_;
    size_t layer_ = 0;
    size_t vertices_ = 0;
    size_t triangles_ = 0;
    size_t undefined_ = 0;
    std::vector<double> field_;
    /// Vertex on each of the seven edges that start at a node, for two layers of nodes.
    std::vector<uint32_t> numbers_;
    ImplicitMesh3D mesh_;
};

/// All steps of `MarchingTetrahedra` at once.
[[nodiscard]] inline ImplicitMesh3D extract_marching_tetrahedra(const CartesianTapeView& tape, const MeshExtractConfig& cfg) {
    MarchingTetrahedra job(tape, cfg);
    while (!job.finished()) {
        job.advance();
    }
    return job.take();
}

} // namespace cartesian::applicate
