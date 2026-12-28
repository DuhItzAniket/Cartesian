#pragma once

#include "cartesian/mesh_export.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <stdexcept>
#include <utility>
#include <vector>

/// Beside the surfaces F(x, y, z) = 0 of mesh_export.hpp: surfaces z = f(x, y), the measured distance between a mesh and
/// its formula, and sections with a plane.
namespace cartesian::applicate {

struct HeightMeshConfig {
    double x_min = -2.0;
    double x_max = 2.0;
    double y_min = -2.0;
    double y_max = 2.0;
    /// The surface is cut off below and above.
    double z_min = -2.0;
    double z_max = 2.0;
    size_t nx = 64;
    size_t ny = 64;
    int edge_refine_iters = 4; // where the surface leaves the box
};

/// The surface z = f(x, y) in a box: the values of f at the nodes of a grid, joined by two triangles per cell, wound
/// counter-clockwise seen from above. The triangles are cut at z_min and z_max.
///
/// Where f has a value at one end of an edge of the grid and none at the other, the last place with a value is found by
/// halving, and the triangle ends there: the rim of a hemisphere is a closed line and no fringe. Such triangles, and those
/// without any value, are counted (`skipped_nonfinite_tets`). If f changes between value and no value more than once along
/// an edge, one of these places is taken.
///
/// Triangles along an edge on which f jumps are left out and counted (`jump_triangles`). An edge that climbs more than a hundredth of the height of the box is halved
/// up to 50 times on the side of the larger difference; if a quarter of the difference is still there, it is called a jump.
///
/// Only the values at the nodes are seen: whatever happens between them, for example a narrow peak, can be missed.
///
/// `advance` does one row of the grid. The arrays of the tape, whose inputs are x and y, must outlive the object.
class HeightMesh {
public:
    HeightMesh(const CartesianTapeView& tape, const HeightMeshConfig& cfg)
        : cfg_(checked(cfg)), scalar_(tape, 2), row_(tape, 2), gradient_(tape, 2), gx_(cfg.nx + 1), gy_(cfg.ny + 1),
          dx_((cfg.x_max - cfg.x_min) / static_cast<double>(cfg.nx)), dy_((cfg.y_max - cfg.y_min) / static_cast<double>(cfg.ny)) {}

    /// Bytes for the samples and the numbers of the vertices, without the mesh. Infinite if the grid is refused.
    [[nodiscard]] static double grid_bytes(const HeightMeshConfig& cfg) noexcept {
        const double row = static_cast<double>(cfg.nx) + 1.0;
        const double nodes = row * (static_cast<double>(cfg.ny) + 1.0);
        return nodes < kMaxNodes ? nodes * sizeof(double) + row * 2.0 * sizeof(Numbers) : std::numeric_limits<double>::infinity();
    }
    [[nodiscard]] bool sampled() const noexcept { return step_ >= gy_; }
    [[nodiscard]] bool finished() const noexcept { return step_ == gy_ + cfg_.ny; }
    [[nodiscard]] double progress() const noexcept { return static_cast<double>(step_) / static_cast<double>(gy_ + cfg_.ny); }
    /// Nodes at which f has no finite value.
    [[nodiscard]] size_t undefined_samples() const noexcept { return undefined_; }
    /// After the sampling: upper bounds, exact if f does not jump and has a value everywhere.
    [[nodiscard]] size_t vertices() const noexcept { return vertices_; }
    [[nodiscard]] size_t triangles() const noexcept { return triangles_; }

    /// Samples one row, or makes the triangles of one row. Does nothing at the end.
    void advance() {
        if (finished()) {
            return;
        }
        if (step_ == 0) {
            field_.resize(gx_ * gy_);
        }
        if (!sampled()) {
            sample(step_);
            if (step_ > 0) {
                count(step_ - 1);
            }
        } else {
            if (step_ == gy_) {
                mesh_.vertices.reserve(vertices_);
                mesh_.normals.reserve(vertices_);
                mesh_.triangles.reserve(triangles_);
                numbers_.assign(2 * gx_, Numbers{});
            }
            triangulate(step_ - gy_);
        }
        ++step_;
        if (finished()) {
            field_ = {};
            numbers_ = {};
            detail::fill_missing_normals(mesh_);
        }
    }

    [[nodiscard]] ImplicitMesh3D take() noexcept { return std::move(mesh_); }

private:
    static constexpr uint32_t kNone = std::numeric_limits<uint32_t>::max();
    static constexpr double kMaxNodes = 4294967295.0 / 8.0; // at most seven vertices per node
    static constexpr size_t kLanes = 8;
    static constexpr double kLeastShare = 1e-4; // of an edge between a vertex on it and a node
    /// Of a triangle that ends where f ends: four, and two borders of the box on each of its sides.
    static constexpr size_t kMostCorners = 12;

    enum class Edge : uint8_t { Unknown, Continuous, Jump };
    /// Where f ends on an edge: the last place with a value.
    struct End {
        double x = 0.0;
        double y = 0.0;
        double z = std::numeric_limits<double>::quiet_NaN(); // NaN: not looked for yet
        uint32_t vertex = kNone;
        bool jump = false; // on the way there
    };
    /// Of a node and of the three edges that start there: to the right, up, and across the cell.
    struct Numbers {
        uint32_t node = kNone;
        uint32_t low[3] = {kNone, kNone, kNone};  // where the edge leaves the box through z_min
        uint32_t high[3] = {kNone, kNone, kNone}; // and through z_max
        Edge edge[3] = {Edge::Unknown, Edge::Unknown, Edge::Unknown};
        End end[3];
    };
    struct Node {
        size_t i;
        size_t j;
    };

    static const HeightMeshConfig& checked(const HeightMeshConfig& cfg) {
        const auto bad_axis = [](double lo, double hi) { return !(hi > lo) || !std::isfinite(lo) || !std::isfinite(hi) || !std::isfinite(hi - lo); };
        if (cfg.nx < 1 || cfg.ny < 1 || bad_axis(cfg.x_min, cfg.x_max) || bad_axis(cfg.y_min, cfg.y_max) || bad_axis(cfg.z_min, cfg.z_max)) {
            throw std::invalid_argument("a height surface needs at least one cell per axis and a finite box that is not empty");
        }
        if (!(grid_bytes(cfg) < 0.5 * static_cast<double>(std::numeric_limits<size_t>::max()))) {
            throw std::invalid_argument("the grid has more nodes than can be numbered");
        }
        return cfg;
    }

    [[nodiscard]] double value(double x, double y) noexcept {
        return scalar_([&](uint32_t k, size_t) noexcept { return k == 0 ? x : y; }).c[0][0];
    }
    [[nodiscard]] double x_at(size_t i) const noexcept { return cfg_.x_min + static_cast<double>(i) * dx_; }
    [[nodiscard]] double y_at(size_t j) const noexcept { return cfg_.y_min + static_cast<double>(j) * dy_; }
    [[nodiscard]] double height(Node n) const noexcept { return field_[n.j * gx_ + n.i]; }

    void sample(size_t j) noexcept {
        double* out = &field_[j * gx_];
        const double y = y_at(j);
        size_t i = 0;
        for (; i + kLanes <= gx_; i += kLanes) {
            const auto& r = row_([&](uint32_t axis, size_t lane) noexcept { return axis == 0 ? x_at(i + lane) : y; });
            std::copy_n(r.c[0], kLanes, out + i);
        }
        for (; i < gx_; ++i) {
            out[i] = value(x_at(i), y);
        }
        undefined_ += static_cast<size_t>(std::count_if(out, out + gx_, [](double z) { return !std::isfinite(z); }));
    }

    [[nodiscard]] bool inside(double z) const noexcept { return z >= cfg_.z_min && z <= cfg_.z_max; }
    /// Calls `f` with the corners of the two triangles of a cell.
    template <class F>
    static void each_triangle(size_t i, size_t j, const F& f) {
        const Node a{i, j};
        const Node b{i + 1, j};
        const Node c{i + 1, j + 1};
        const Node d{i, j + 1};
        f(std::array<Node, 3>{a, b, c});
        f(std::array<Node, 3>{a, c, d});
    }
    /// The planes z_min and z_max that lie between two heights.
    [[nodiscard]] int planes_between(double p, double q) const noexcept {
        return ((p < cfg_.z_min) != (q < cfg_.z_min) ? 1 : 0) + ((p > cfg_.z_max) != (q > cfg_.z_max) ? 1 : 0);
    }
    [[nodiscard]] static bool finite(const std::array<double, 3>& z) noexcept {
        return std::isfinite(z[0]) && std::isfinite(z[1]) && std::isfinite(z[2]);
    }

    void count(size_t j) noexcept {
        for (size_t i = 0; i < cfg_.nx; ++i) {
            each_triangle(i, j, [&](const std::array<Node, 3>& n) {
                const std::array<double, 3> z = {height(n[0]), height(n[1]), height(n[2])};
                if (finite(z)) {
                    int corners = 0;
                    for (size_t e = 0; e < 3; ++e) {
                        corners += (inside(z[e]) ? 1 : 0) + planes_between(z[e], z[(e + 1) % 3]);
                    }
                    triangles_ += (corners > 2) ? static_cast<size_t>(corners - 2) : 0;
                } else if (std::isfinite(z[0]) || std::isfinite(z[1]) || std::isfinite(z[2])) {
                    triangles_ += kMostCorners - 2; // see `ended_triangle`
                    vertices_ += 2;
                }
            });
        }
        for (size_t row = j; row <= j + (j + 1 == cfg_.ny ? 1U : 0U); ++row) {
            for (size_t i = 0; i < gx_; ++i) {
                const double z = height({i, row});
                const bool here = std::isfinite(z);
                vertices_ += here && inside(z) ? 1U : 0U;
                const auto edge = [&](Node to) {
                    if (to.i < gx_ && to.j < gy_) {
                        const bool there = std::isfinite(height(to));
                        // An edge on which f ends has its end and at most two borders of the box.
                        vertices_ += here && there ? static_cast<size_t>(planes_between(z, height(to))) : here != there ? 3U : 0U;
                    }
                };
                edge({i + 1, row});
                edge({i, row + 1});
                edge({i + 1, row + 1});
            }
        }
    }

    [[nodiscard]] Numbers& numbers(Node n) noexcept { return numbers_[(n.j & 1) * gx_ + n.i]; }

    /// f on the straight line between two nodes. The lower node comes first, so that both triangles get the same values.
    struct Line {
        double x, y, dx, dy;
    };
    [[nodiscard]] Line line(Node from, Node to) const noexcept {
        return {x_at(from.i), y_at(from.j), x_at(to.i) - x_at(from.i), y_at(to.j) - y_at(from.j)};
    }

    [[nodiscard]] bool jumps(const Line& l, double za, double zb) noexcept {
        const double first = std::abs(zb - za);
        if (first <= 0.01 * (cfg_.z_max - cfg_.z_min)) {
            return false;
        }
        double lo = 0.0;
        double hi = 1.0;
        for (int iter = 0; iter < 50; ++iter) {
            const double t = 0.5 * (lo + hi);
            const double zm = value(l.x + t * l.dx, l.y + t * l.dy);
            if (!std::isfinite(zm)) {
                return true;
            }
            const bool left = std::abs(zm - za) > std::abs(zb - zm);
            (left ? hi : lo) = t;
            (left ? zb : za) = zm;
            if (std::abs(zb - za) < 0.25 * first) {
                return false;
            }
        }
        return true;
    }

    uint32_t add(const Vec3& v) {
        const std::array<double, 2> at = {v.x, v.y};
        const auto& r = gradient_([&](uint32_t k, size_t lane) noexcept { return Dual{at[k], (k == lane) ? 1.0 : 0.0}; });
        mesh_.vertices.push_back(v);
        mesh_.normals.push_back(detail::unit_or_zero({-r.c[1][0], -r.c[1][1], 1.0}));
        return static_cast<uint32_t>(mesh_.vertices.size() - 1);
    }
    [[nodiscard]] uint32_t node_vertex(Node n) {
        uint32_t& number = numbers(n).node;
        if (number == kNone) {
            number = add({x_at(n.i), y_at(n.j), height(n)});
        }
        return number;
    }
    [[nodiscard]] uint32_t border_vertex(Node from, Node to, size_t direction, bool top) {
        return border_vertex(line(from, to), height(from), height(to), top ? numbers(from).high[direction] : numbers(from).low[direction], top);
    }
    [[nodiscard]] uint32_t border_vertex(const Line& l, double z_from, double z_to, uint32_t& number, bool top) {
        if (number == kNone) {
            const double plane = top ? cfg_.z_max : cfg_.z_min;
            const auto crossing = detail::find_crossing(
                [&](double t) noexcept { return value(l.x + t * l.dx, l.y + t * l.dy) - plane; }, z_from - plane, z_to - plane,
                cfg_.edge_refine_iters, false);
            const double t = std::clamp(crossing.t, kLeastShare, 1.0 - kLeastShare); // no triangle without area
            number = add({l.x + t * l.dx, l.y + t * l.dy, plane});
        }
        return number;
    }

    void triangulate(size_t j) {
        std::fill_n(numbers_.begin() + static_cast<std::ptrdiff_t>(((j + 1) & 1) * gx_), gx_, Numbers{});
        for (size_t i = 0; i < cfg_.nx; ++i) {
            each_triangle(i, j, [&](const std::array<Node, 3>& n) { triangle(n); });
        }
    }

    /// The place where f ends between two nodes of which one has a value.
    [[nodiscard]] End& end_between(Node from, Node to, size_t direction) noexcept {
        End& end = numbers(from).end[direction];
        if (!std::isnan(end.z)) {
            return end;
        }
        const bool forward = std::isfinite(height(from));
        Line l = line(from, to);
        if (!forward) {
            l = {l.x + l.dx, l.y + l.dy, -l.dx, -l.dy};
        }
        const double start = height(forward ? from : to);
        double lo = 0.0;
        double hi = 1.0;
        end.z = start;
        const auto look = [&](double t) noexcept {
            const double z = value(l.x + t * l.dx, l.y + t * l.dy);
            if (std::isfinite(z)) {
                lo = t;
                end.z = z;
            } else {
                hi = t;
            }
        };
        // Not nearer to a node than vertices are elsewhere, so that no triangle loses its area.
        look(1.0 - kLeastShare);
        for (int iter = 0; iter < 50 && lo < 1.0 - kLeastShare; ++iter) {
            look(0.5 * (lo + hi));
        }
        const double t = std::max(lo, kLeastShare);
        end.x = l.x + t * l.dx;
        end.y = l.y + t * l.dy;
        end.jump = jumps({l.x, l.y, lo * l.dx, lo * l.dy}, start, end.z);
        return end;
    }

    /// The part of a triangle on which f has a value, if only one or two of its corners have one: a polygon of three or
    /// four corners, cut at the borders of the box.
    void ended_triangle(const std::array<Node, 3>& n, const std::array<double, 3>& z) {
        /// A corner of the polygon: a node, or the end of f on an edge.
        struct Corner {
            Vec3 at;
            const Node* node;
            End* end;
            size_t edge; // on which the end lies
        };
        std::array<Corner, 4> polygon{};
        size_t size = 0;
        const auto ends = [&](size_t e) {
            const Node& p = n[e];
            const Node& q = n[(e + 1) % 3];
            const bool forward = p.i + p.j < q.i + q.j;
            struct Ends {
                const Node& from;
                const Node& to;
                size_t direction;
            };
            return Ends{forward ? p : q, forward ? q : p, (p.j == q.j) ? size_t{0} : (p.i == q.i) ? size_t{1} : size_t{2}};
        };
        bool jump = false;
        for (size_t e = 0; e < 3; ++e) {
            const auto [from, to, direction] = ends(e);
            const bool here = std::isfinite(z[e]);
            const bool there = std::isfinite(z[(e + 1) % 3]);
            if (here) {
                polygon[size++] = {{x_at(n[e].i), y_at(n[e].j), z[e]}, &n[e], nullptr, e};
            }
            if (here != there) {
                End& end = end_between(from, to, direction);
                jump = jump || end.jump;
                polygon[size++] = {{end.x, end.y, end.z}, nullptr, &end, e};
            } else if (here) {
                Edge& state = numbers(from).edge[direction];
                if (state == Edge::Unknown) {
                    state = jumps(line(from, to), height(from), height(to)) ? Edge::Jump : Edge::Continuous;
                }
                jump = jump || state == Edge::Jump;
            }
        }
        if (jump) {
            ++mesh_.jump_triangles;
            return;
        }
        const auto vertex = [&](const Corner& c) {
            if (c.node != nullptr) {
                return node_vertex(*c.node);
            }
            if (c.end->vertex == kNone) {
                c.end->vertex = add(c.at);
                mesh_.ended_vertices.push_back(c.end->vertex);
            }
            return c.end->vertex;
        };
        std::array<uint32_t, kMostCorners> corner{};
        size_t corners = 0;
        for (size_t i = 0; i < size; ++i) {
            const Corner& a = polygon[i];
            const Corner& b = polygon[(i + 1) % size];
            if (inside(a.at.z)) {
                corner[corners++] = vertex(a);
            }
            const bool low = (a.at.z < cfg_.z_min) != (b.at.z < cfg_.z_min);
            const bool high = (a.at.z > cfg_.z_max) != (b.at.z > cfg_.z_max);
            const bool rising = b.at.z > a.at.z;
            for (const bool top : {!rising, rising}) {
                if (!(top ? high : low)) {
                    continue;
                }
                if (a.node != nullptr && b.node != nullptr) {
                    const auto [from, to, direction] = ends(a.edge);
                    corner[corners++] = border_vertex(from, to, direction, top);
                } else if (a.node != nullptr || b.node != nullptr) {
                    // Between a node and the end on the same edge, so the neighbour finds the same vertex.
                    const Corner& node = a.node != nullptr ? a : b;
                    const Corner& end = a.node != nullptr ? b : a;
                    const auto [from, to, direction] = ends(end.edge);
                    uint32_t& number = top ? numbers(from).high[direction] : numbers(from).low[direction];
                    corner[corners++] = border_vertex({node.at.x, node.at.y, end.at.x - node.at.x, end.at.y - node.at.y}, node.at.z, end.at.z, number, top);
                } else {
                    // Along the straight line between two ends f need not have a value.
                    const double plane = top ? cfg_.z_max : cfg_.z_min;
                    const double t = (plane - a.at.z) / (b.at.z - a.at.z);
                    corner[corners++] = add({a.at.x + t * (b.at.x - a.at.x), a.at.y + t * (b.at.y - a.at.y), plane});
                }
            }
        }
        for (size_t c = 2; c < corners; ++c) {
            mesh_.ended_triangles.push_back(static_cast<uint32_t>(mesh_.triangles.size()));
            mesh_.triangles.push_back({corner[0], corner[c - 1], corner[c]});
        }
    }

    void triangle(const std::array<Node, 3>& n) {
        const std::array<double, 3> z = {height(n[0]), height(n[1]), height(n[2])};
        if (!finite(z)) {
            ++mesh_.skipped_nonfinite_tets;
            if (std::isfinite(z[0]) || std::isfinite(z[1]) || std::isfinite(z[2])) {
                ended_triangle(n, z);
            }
            return;
        }
        if (std::max({z[0], z[1], z[2]}) < cfg_.z_min || std::min({z[0], z[1], z[2]}) > cfg_.z_max) {
            return;
        }
        // Edge e leads from corner e to corner e + 1; `forward` tells whether its lower node comes first.
        std::array<bool, 3> forward{};
        std::array<size_t, 3> direction{};
        for (size_t e = 0; e < 3; ++e) {
            const Node& p = n[e];
            const Node& q = n[(e + 1) % 3];
            forward[e] = p.i + p.j < q.i + q.j;
            direction[e] = (p.j == q.j) ? 0 : (p.i == q.i) ? 1 : 2;
            const Node& from = forward[e] ? p : q;
            const Node& to = forward[e] ? q : p;
            Edge& state = numbers(from).edge[direction[e]];
            if (state == Edge::Unknown) {
                state = jumps(line(from, to), height(from), height(to)) ? Edge::Jump : Edge::Continuous;
            }
            if (state == Edge::Jump) {
                ++mesh_.jump_triangles;
                return;
            }
        }
        // Walk around the triangle and collect the corners of the part between the two planes, at most seven.
        std::array<uint32_t, 9> corner{};
        size_t corners = 0;
        for (size_t e = 0; e < 3; ++e) {
            const size_t next = (e + 1) % 3;
            if (inside(z[e])) {
                corner[corners++] = node_vertex(n[e]);
            }
            const bool low = (z[e] < cfg_.z_min) != (z[next] < cfg_.z_min);
            const bool high = (z[e] > cfg_.z_max) != (z[next] > cfg_.z_max);
            const bool rising = z[next] > z[e];
            for (const bool top : {!rising, rising}) {
                if (top ? high : low) {
                    corner[corners++] = border_vertex(forward[e] ? n[e] : n[next], forward[e] ? n[next] : n[e], direction[e], top);
                }
            }
        }
        for (size_t c = 2; c < corners; ++c) {
            mesh_.triangles.push_back({corner[0], corner[c - 1], corner[c]});
        }
    }

    HeightMeshConfig cfg_;
    TapeEvaluator<double, 1> scalar_;
    TapeEvaluator<double, kLanes> row_;
    TapeEvaluator<Dual, 2> gradient_;
    size_t gx_, gy_; // nodes per axis
    double dx_, dy_;
    size_t step_ = 0;
    size_t vertices_ = 0;
    size_t triangles_ = 0;
    size_t undefined_ = 0;
    std::vector<double> field_;
    std::vector<Numbers> numbers_; // for two rows of nodes
    ImplicitMesh3D mesh_;
};

/// How far a mesh lies from its formula, measured at seven points of every triangle: the centre, the middles of the
/// edges and three points between. It says nothing about parts of the surface that have no triangle.
class MeshDeviation {
public:
    static constexpr size_t kPointsPerTriangle = 7;
    enum class Form : int32_t {
        /// Distance from a point p to a zero of F. The zero is searched on the line through p along the gradient, so the
        /// true distance to the surface is at most this, if F is continuous there. Below a billionth of `reach` it is the
        /// estimate |F| / |grad F|.
        Implicit,
        /// |z - f(x, y)|, a height and not a distance.
        Height,
    };

    /// Zeros farther from a point than `reach` are not counted as belonging to it. The inputs of the tape are x, y and z,
    /// or x and y for a height.
    MeshDeviation(const CartesianTapeView& tape, Form form, double isovalue, double reach)
        : form_(form), isovalue_(isovalue), reach_(reach), scalar_(tape, inputs(form)), values_(tape, inputs(form)), slopes_(tape, inputs(form)) {}

    /// Tests the triangles `first` to `last - 1`. The ranges must follow each other.
    void test(const ImplicitMesh3D& mesh, size_t first, size_t last) noexcept {
        constexpr double weight[N][3] = {{1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0}, {0.5, 0.5, 0.0}, {0.5, 0.0, 0.5}, {0.0, 0.5, 0.5},
                                         {0.6, 0.2, 0.2}, {0.2, 0.6, 0.2}, {0.2, 0.2, 0.6}};
        for (size_t t = first; t < last; ++t) {
            const Vec3& a = mesh.vertices[mesh.triangles[t].i0];
            const Vec3& b = mesh.vertices[mesh.triangles[t].i1];
            const Vec3& c = mesh.vertices[mesh.triangles[t].i2];
            Points p;
            for (size_t i = 0; i < N; ++i) {
                const auto& w = weight[i];
                p[0][i] = w[0] * a.x + w[1] * b.x + w[2] * c.x;
                p[1][i] = w[0] * a.y + w[1] * b.y + w[2] * c.y;
                p[2][i] = w[0] * a.z + w[1] * b.z + w[2] * c.z;
            }
            points_ += N;
            if (form_ == Form::Height) {
                const auto& ended = mesh.ended_triangles;
                next_ended_ += (next_ended_ < ended.size() && ended[next_ended_] < t) ? 1U : 0U;
                const bool at_edge = next_ended_ < ended.size() && ended[next_ended_] == t;
                const auto z = values(p);
                for (size_t i = 0; i < N; ++i) {
                    if (at_edge && !std::isfinite(z[i])) {
                        ++beyond_;
                    } else {
                        record(std::abs(p[2][i] - z[i]));
                    }
                }
            } else {
                distances(p);
            }
        }
    }
    [[nodiscard]] uint64_t points() const noexcept { return points_; }
    /// Points for which no zero within reach was found, or whose height differs by more or has no value.
    [[nodiscard]] uint64_t unresolved() const noexcept { return unresolved_; }
    /// Points without a value on triangles at the edge of the domain, where a straight line replaces a curved one.
    [[nodiscard]] uint64_t beyond_edge() const noexcept { return beyond_; }
    /// Over all other points.
    [[nodiscard]] double largest() const noexcept { return largest_; }

private:
    static constexpr size_t N = kPointsPerTriangle;
    using Points = std::array<std::array<double, N>, 3>; // x, y and z of the points of one triangle
    static constexpr size_t inputs(Form form) noexcept { return form == Form::Height ? 2 : 3; }

    [[nodiscard]] std::array<double, N> values(const Points& p) noexcept {
        const auto& r = values_([&](uint32_t k, size_t lane) noexcept { return p[k][lane]; });
        std::array<double, N> out;
        for (size_t i = 0; i < N; ++i) {
            out[i] = r.c[0][i] - isovalue_;
        }
        return out;
    }
    void record(double distance) noexcept {
        if (distance <= reach_) {
            largest_ = std::max(largest_, distance);
        } else {
            ++unresolved_;
        }
    }

    void distances(const Points& p) noexcept {
        const auto here = values(p);
        const auto& r = slopes_([&](uint32_t k, size_t lane) noexcept { return Dual{p[k][lane / 3], (k == lane % 3) ? 1.0 : 0.0}; });
        Points g;
        std::array<double, N> newton; // the distance that value and slope suggest
        std::array<double, N> scale;  // from the gradient to the direction downhill
        for (size_t i = 0; i < N; ++i) {
            for (size_t d = 0; d < 3; ++d) {
                g[d][i] = r.c[1][3 * i + d];
            }
            const double slope = std::sqrt(g[0][i] * g[0][i] + g[1][i] * g[1][i] + g[2][i] * g[2][i]);
            newton[i] = std::abs(here[i]) / slope;
            scale[i] = (here[i] > 0.0 ? -1.0 : 1.0) / slope;
        }
        const auto moved = [&](size_t d, size_t i, double length) noexcept { return p[d][i] + length * scale[i] * g[d][i]; };
        Points q;
        for (size_t d = 0; d < 3; ++d) {
            for (size_t i = 0; i < N; ++i) {
                q[d][i] = moved(d, i, kBeyond * newton[i]);
            }
        }
        const auto there = values(q);
        const auto changes = [&](double value, size_t i) noexcept { return std::isfinite(value) && (value < 0.0) != (here[i] < 0.0); };
        for (size_t i = 0; i < N; ++i) {
            if (here[i] == 0.0) {
                continue; // distance 0
            }
            if (!(newton[i] > 0.0) || !std::isfinite(newton[i])) {
                ++unresolved_;
                continue;
            }
            if (newton[i] < 1e-9 * reach_) {
                record(newton[i]); // so close that rounding hides the change of the sign
                continue;
            }
            double length = kBeyond * newton[i];
            double end = there[i];
            if (changes(end, i) && length <= largest_) {
                continue; // a zero lies nearer than the largest distance so far
            }
            const auto along = [&](double t) noexcept {
                const std::array<double, 3> at = {moved(0, i, t * length), moved(1, i, t * length), moved(2, i, t * length)};
                return scalar_([&](uint32_t k, size_t) noexcept { return at[k]; }).c[0][0] - isovalue_;
            };
            if (end != 0.0 && !changes(end, i)) {
                length = 4.0 * newton[i];
                end = along(1.0);
            }
            if (end == 0.0) {
                record(length);
            } else if (changes(end, i)) {
                const auto crossing = detail::find_crossing(along, here[i], end, 3, true);
                record(crossing.jump ? std::numeric_limits<double>::infinity() : crossing.t * length);
            } else {
                ++unresolved_;
            }
        }
    }

    static constexpr double kBeyond = 1.25;
    Form form_;
    double isovalue_;
    double reach_;
    TapeEvaluator<double, 1> scalar_;
    TapeEvaluator<double, N> values_;
    TapeEvaluator<Dual, 3 * N> slopes_;
    uint64_t points_ = 0;
    uint64_t unresolved_ = 0;
    uint64_t beyond_ = 0;
    size_t next_ended_ = 0;
    double largest_ = 0.0;
};

/// Section of a mesh with the plane x . normal = offset.
struct MeshCut {
    /// Start and end of every segment. Seen from the tip of the normal, the side where F is smaller lies on the left.
    std::vector<std::array<Vec3, 2>> segments;
    double length = 0.0;
    /// Area inside, if the mesh is closed: positive where F < isovalue inside. Without meaning for an open mesh.
    double area = 0.0;
    /// Triangles that lie in the plane. They give no segment.
    size_t coplanar = 0;
};

/// Cuts every triangle with the plane. Corners on the plane count as lying above it, so that a triangle gives one segment or
/// none and the section of a closed mesh is closed. The normal need not have length 1; `offset` refers to it as given.
[[nodiscard]] inline MeshCut cut_mesh(const ImplicitMesh3D& mesh, const Vec3& normal, double offset) {
    const double size = std::sqrt(normal.x * normal.x + normal.y * normal.y + normal.z * normal.z);
    if (!(size > 0.0) || !std::isfinite(size) || !std::isfinite(offset)) {
        throw std::invalid_argument("a section needs a finite normal other than zero and a finite offset");
    }
    const Vec3 n = {normal.x / size, normal.y / size, normal.z / size};
    const double at = offset / size;
    const auto above = [&](const Vec3& p) { return n.x * p.x + n.y * p.y + n.z * p.z - at; };
    MeshCut cut;
    for (const Triangle& t : mesh.triangles) {
        const std::array<uint32_t, 3> v = {t.i0, t.i1, t.i2};
        const std::array<double, 3> d = {above(mesh.vertices[v[0]]), above(mesh.vertices[v[1]]), above(mesh.vertices[v[2]])};
        cut.coplanar += (d[0] == 0.0 && d[1] == 0.0 && d[2] == 0.0) ? 1U : 0U;
        const int below = (d[0] < 0.0 ? 1 : 0) + (d[1] < 0.0 ? 1 : 0) + (d[2] < 0.0 ? 1 : 0);
        if (below == 0 || below == 3) {
            continue;
        }
        // The corner that is alone on its side, and the two edges that meet there.
        const size_t alone = ((d[0] < 0.0) != (d[1] < 0.0) && (d[0] < 0.0) != (d[2] < 0.0)) ? 0 : ((d[1] < 0.0) != (d[2] < 0.0) && (d[1] < 0.0) != (d[0] < 0.0)) ? 1 : 2;
        const auto point = [&](size_t a, size_t b) {
            if (v[a] > v[b]) {
                std::swap(a, b); // both triangles of an edge compute the same point
            }
            const Vec3& p = mesh.vertices[v[a]];
            const Vec3& q = mesh.vertices[v[b]];
            const double s = d[a] / (d[a] - d[b]);
            return Vec3{p.x + s * (q.x - p.x), p.y + s * (q.y - p.y), p.z + s * (q.z - p.z)};
        };
        Vec3 from = point(alone, (alone + 1) % 3);
        Vec3 to = point(alone, (alone + 2) % 3);
        if (below == 1) {
            std::swap(from, to);
        }
        const Vec3 step = {to.x - from.x, to.y - from.y, to.z - from.z};
        const double length = std::sqrt(step.x * step.x + step.y * step.y + step.z * step.z);
        if (!(length > 0.0)) {
            continue; // only a corner touches the plane
        }
        cut.segments.push_back({from, to});
        cut.length += length;
        // From the first point and not from 0, which would cost digits for a mesh far away.
        const Vec3& o = cut.segments.front()[0];
        const Vec3 a = {from.x - o.x, from.y - o.y, from.z - o.z};
        cut.area += 0.5 * (n.x * (a.y * step.z - a.z * step.y) + n.y * (a.z * step.x - a.x * step.z) + n.z * (a.x * step.y - a.y * step.x));
    }
    return cut;
}

} // namespace cartesian::applicate
