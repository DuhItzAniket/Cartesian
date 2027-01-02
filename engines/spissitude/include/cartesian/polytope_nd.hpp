#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <span>
#include <stdexcept>
#include <vector>

/// Convex polytopes in any dimension: the regular simplex, the cube and the cross-polytope with all their faces,
/// rotations in any plane, slices by hyperplanes and projections to three dimensions. regular_polytopes4.hpp adds the
/// further regular polytopes of four dimensions.
namespace cartesian::spissitude {

/// A convex polytope given by its faces: vertices (dimension 0), edges, ..., facets (dimension d - 1) and the body.
struct PolytopeN {
    /// The faces of one dimension, each as the list of the faces of one dimension less that bound it.
    struct Faces {
        std::vector<size_t> start{0};
        std::vector<uint32_t> bound;
        [[nodiscard]] size_t count() const noexcept { return start.size() - 1; }
        [[nodiscard]] std::span<const uint32_t> operator[](size_t i) const noexcept {
            return std::span(bound).subspan(start[i], start[i + 1] - start[i]);
        }
        void close() { start.push_back(bound.size()); }
    };

    size_t space = 0;           // coordinates per vertex
    int dimension = -1;         // of the body; -1 if empty
    std::vector<double> points; // `space` numbers per vertex
    /// faces[k] for k = 1 ... complete_to; faces[0] is unused. The list ends early if only a part was asked for.
    std::vector<Faces> faces{Faces{}};

    [[nodiscard]] size_t vertices() const noexcept { return (space == 0) ? 0 : points.size() / space; }
    [[nodiscard]] std::span<const double> vertex(size_t i) const noexcept { return std::span(points).subspan(i * space, space); }
    [[nodiscard]] int complete_to() const noexcept { return static_cast<int>(faces.size()) - 1; }
    [[nodiscard]] size_t count(int k) const noexcept {
        return (k == 0) ? vertices() : (k > 0 && k <= complete_to()) ? faces[static_cast<size_t>(k)].count() : 0;
    }
    [[nodiscard]] bool complete() const noexcept { return complete_to() == dimension; }

    /// Number of vertices - edges + 2-faces - ..., without the body. 1 - (-1)^d for a complete polytope of
    /// dimension d >= 1 (Euler and Poincare).
    [[nodiscard]] int64_t euler_characteristic() const noexcept {
        int64_t sum = 0;
        for (int k = 0; k < dimension; ++k) {
            sum += (k % 2 == 0 ? 1 : -1) * static_cast<int64_t>(count(k));
        }
        return sum;
    }

    /// Whether the faces fit together: two different vertices per edge, and between every k-face and every
    /// (k-2)-face of its boundary exactly two (k-1)-faces. If all faces are stored, the Euler relation as well.
    [[nodiscard]] bool consistent() const {
        for (size_t k = 1; k < faces.size(); ++k) {
            const size_t below = count(static_cast<int>(k) - 1);
            std::vector<uint8_t> seen(k >= 2 ? count(static_cast<int>(k) - 2) : 0, 0);
            for (size_t f = 0; f < faces[k].count(); ++f) {
                const auto bound = faces[k][f];
                if (std::any_of(bound.begin(), bound.end(), [&](uint32_t b) { return b >= below; })) {
                    return false;
                }
                if (k == 1) {
                    if (bound.size() != 2 || bound[0] == bound[1]) {
                        return false;
                    }
                    continue;
                }
                bool good = bound.size() > k;
                for (const uint32_t b : bound) {
                    for (const uint32_t g : faces[k - 1][b]) {
                        seen[g] = static_cast<uint8_t>(std::min(seen[g] + 1, 3));
                    }
                }
                for (const uint32_t b : bound) {
                    for (const uint32_t g : faces[k - 1][b]) {
                        good = good && seen[g] == 2;
                    }
                }
                for (const uint32_t b : bound) {
                    for (const uint32_t g : faces[k - 1][b]) {
                        seen[g] = 0;
                    }
                }
                if (!good) {
                    return false;
                }
            }
        }
        return !complete() || dimension < 1 || euler_characteristic() == (dimension % 2 == 0 ? 0 : 2);
    }

    /// Vertices of a 2-face in the order of its boundary.
    [[nodiscard]] std::vector<uint32_t> polygon(size_t f) const {
        const auto edges = faces.at(2)[f];
        std::vector<uint32_t> out;
        std::vector<uint8_t> used(edges.size(), 0);
        uint32_t at = faces[1][edges[0]][0];
        for (size_t n = 0; n < edges.size(); ++n) {
            out.push_back(at);
            for (size_t e = 0; e < edges.size(); ++e) {
                const auto ends = faces[1][edges[e]];
                if (used[e] == 0 && (ends[0] == at || ends[1] == at)) {
                    used[e] = 1;
                    at = (ends[0] == at) ? ends[1] : ends[0];
                    break;
                }
            }
        }
        return out;
    }

    /// Rotate by `angle` in the plane of two coordinate axes, from axis i towards axis j.
    void rotate(size_t i, size_t j, double angle) {
        if (i >= space || j >= space || i == j || !std::isfinite(angle)) {
            throw std::invalid_argument("rotation: two different axes of the space and a finite angle are needed");
        }
        const double c = std::cos(angle);
        const double s = std::sin(angle);
        for (size_t v = 0; v < points.size(); v += space) {
            const double a = points[v + i];
            const double b = points[v + j];
            points[v + i] = c * a - s * b;
            points[v + j] = s * a + c * b;
        }
    }

    /// Rotate by `angle` in the plane spanned by two vectors, from `from` towards `to`.
    void rotate(std::span<const double> from, std::span<const double> to, double angle) {
        if (from.size() != space || to.size() != space || !std::isfinite(angle)) {
            throw std::invalid_argument("rotation: two vectors of the space and a finite angle are needed");
        }
        std::vector<double> u = unit(from);
        std::vector<double> w = unit(to);
        for (int pass = 0; pass < 2; ++pass) { // the second pass removes the rounding error of the first
            const double along = dot(u, w);
            for (size_t i = 0; i < space; ++i) {
                w[i] -= along * u[i];
            }
            if (!(dot(w, w) > 1e-20)) {
                throw std::invalid_argument("rotation: the two vectors do not span a plane");
            }
            w = unit(w);
        }
        const double c = std::cos(angle) - 1.0;
        const double s = std::sin(angle);
        for (size_t v = 0; v < points.size(); v += space) {
            const std::span<double> x = std::span(points).subspan(v, space);
            const double a = dot(x, u);
            const double b = dot(x, w);
            for (size_t i = 0; i < space; ++i) {
                x[i] += (c * a - s * b) * u[i] + (s * a + c * b) * w[i];
            }
        }
    }

    [[nodiscard]] static double dot(std::span<const double> a, std::span<const double> b) noexcept {
        double sum = 0.0;
        for (size_t i = 0; i < a.size(); ++i) {
            sum += a[i] * b[i];
        }
        return sum;
    }
    /// Throws if the vector is zero or not finite.
    [[nodiscard]] static std::vector<double> unit(std::span<const double> v) {
        double largest = 0.0;
        for (const double x : v) {
            largest = std::isfinite(x) ? std::max(largest, std::abs(x)) : std::numeric_limits<double>::infinity();
            if (std::isinf(largest)) {
                break;
            }
        }
        if (!(largest > 0.0) || std::isinf(largest)) {
            throw std::invalid_argument("a finite vector other than zero is needed");
        }
        std::vector<double> out(v.begin(), v.end());
        for (double& x : out) {
            x /= largest;
        }
        const double length = std::sqrt(dot(out, out));
        for (double& x : out) {
            x /= length;
        }
        return out;
    }
};

// ============================================================================
// Regular polytopes that exist in every dimension
// ============================================================================

enum class RegularPolytope : int32_t { Simplex = 0, Cube = 1, CrossPolytope = 2 };

namespace detail {

/// Infinity above 1e300, which also keeps the loop short.
[[nodiscard]] inline double binomial(size_t n, size_t k) noexcept {
    if (k > n) {
        return 0.0;
    }
    double b = 1.0;
    for (size_t i = 1; i <= std::min(k, n - k); ++i) {
        b = std::round(b * static_cast<double>(n - i + 1) / static_cast<double>(i));
        if (b > 1e300) {
            return std::numeric_limits<double>::infinity();
        }
    }
    return b;
}

/// Calls f(subset, rank) for all k-element subsets of {0, ..., n-1} in the order of their rank
/// C(c_0, 1) + C(c_1, 2) + ..., where c_0 < c_1 < ... are the elements.
template <class F>
void for_each_subset(size_t n, size_t k, const F& f) {
    std::vector<size_t> c(k);
    for (size_t i = 0; i < k; ++i) {
        c[i] = i;
    }
    for (size_t rank = 0;; ++rank) {
        f(std::span<const size_t>(c), rank);
        size_t i = 0;
        while (i < k && c[i] + 1 == (i + 1 < k ? c[i + 1] : n)) {
            ++i;
        }
        if (i == k) {
            return;
        }
        ++c[i];
        for (size_t j = 0; j < i; ++j) {
            c[j] = j;
        }
    }
}

/// Table of binomial coefficients for ranks that fit into 32 bits.
class SubsetRank {
public:
    SubsetRank(size_t n, size_t k) : width_(k + 1), table_((n + 1) * (k + 1), 0) {
        for (size_t m = 0; m <= n; ++m) {
            table_[m * width_] = 1;
            for (size_t j = 1; j <= std::min(m, k); ++j) {
                table_[m * width_ + j] = table_[(m - 1) * width_ + j - 1] + (j < m ? table_[(m - 1) * width_ + j] : 0);
            }
        }
    }
    /// Rank of the subset without the element at position `skip`.
    [[nodiscard]] uint64_t without(std::span<const size_t> c, size_t skip) const noexcept {
        uint64_t rank = 0;
        for (size_t i = 0, at = 1; i < c.size(); ++i) {
            if (i != skip) {
                rank += table_[c[i] * width_ + at++];
            }
        }
        return rank;
    }

private:
    size_t width_;
    std::vector<uint64_t> table_;
};

} // namespace detail

/// In more dimensions the coordinates alone would need terabytes.
inline constexpr size_t kMaxPolytopeDimension = 1000000;

/// Number of k-faces, k = 0 ... n (the last is the body, 1), as real numbers because they grow quickly.
[[nodiscard]] inline std::vector<double> face_counts(RegularPolytope kind, size_t n) {
    if (n > kMaxPolytopeDimension) {
        throw std::length_error("too many dimensions");
    }
    std::vector<double> f(n + 1, 1.0);
    for (size_t k = 0; k < n; ++k) {
        switch (kind) {
            case RegularPolytope::Simplex: f[k] = detail::binomial(n + 1, k + 1); break;
            case RegularPolytope::Cube: f[k] = std::ldexp(detail::binomial(n, k), static_cast<int>(n - k)); break;
            case RegularPolytope::CrossPolytope: f[k] = std::ldexp(detail::binomial(n, k + 1), static_cast<int>(k + 1)); break;
        }
    }
    return f;
}

/// Bytes that `make_regular_polytope` will need.
[[nodiscard]] inline double polytope_memory(RegularPolytope kind, size_t n, size_t up_to) {
    const auto f = face_counts(kind, n);
    double bytes = 8.0 * f[0] * static_cast<double>(n);
    for (size_t k = 1; k <= std::min(up_to, n); ++k) {
        const double bounds = (kind == RegularPolytope::Cube) ? 2.0 * static_cast<double>(k)
                              : (kind == RegularPolytope::CrossPolytope && k == n) ? f[n - 1]
                                                                                   : static_cast<double>(k + 1);
        bytes += f[k] * (4.0 * bounds + static_cast<double>(sizeof(size_t)));
    }
    return bytes;
}

/// Regular simplex, cube or cross-polytope in n >= 1 dimensions with centre 0 and the given distance of the vertices from
/// the centre. Faces are stored up to dimension `up_to` (0: all). The number of all faces of a cube is 3^n; for pictures 2
/// is enough. Throws std::length_error if some faces cannot be numbered with 32 bits or do not fit into the address space.
[[nodiscard]] inline PolytopeN make_regular_polytope(RegularPolytope kind, size_t n, double circumradius = 1.0, size_t up_to = 0) {
    if (n < 1 || !(circumradius > 0.0) || !std::isfinite(circumradius)) {
        throw std::invalid_argument("a polytope needs at least one dimension and a positive finite radius");
    }
    if (kind != RegularPolytope::Simplex && kind != RegularPolytope::Cube && kind != RegularPolytope::CrossPolytope) {
        throw std::invalid_argument("unknown polytope");
    }
    const size_t top = (up_to == 0) ? n : std::min(up_to, n);
    const auto counts = face_counts(kind, n);
    for (size_t k = 0; k <= top; ++k) {
        if (!(counts[k] < 4294967295.0)) {
            throw std::length_error("too many faces to number; store faces of lower dimension only");
        }
    }
    if (!(polytope_memory(kind, n, top) < 0.5 * static_cast<double>(std::numeric_limits<size_t>::max()))) {
        throw std::length_error("the polytope does not fit into memory; store faces of lower dimension only");
    }

    PolytopeN p;
    p.space = n;
    p.dimension = static_cast<int>(n);
    const auto count0 = static_cast<size_t>(counts[0]);
    p.points.assign(count0 * n, 0.0);
    const double r = circumradius;
    const auto real = [](size_t v) { return static_cast<double>(v); };
    if (kind == RegularPolytope::Simplex) {
        // Rows of the Helmert matrix: an orthonormal basis of the hyperplane that contains the unit vectors of
        // n + 1 dimensions, shifted to 0.
        const double scale = r * std::sqrt(real(n + 1) / real(n));
        for (size_t j = 0; j < n; ++j) {
            const double w = scale / std::sqrt(real((j + 1)) * real(j + 2));
            for (size_t i = 0; i <= j; ++i) {
                p.points[i * n + j] = w;
            }
            p.points[(j + 1) * n + j] = -real(j + 1) * w;
        }
    } else if (kind == RegularPolytope::Cube) {
        const double h = r / std::sqrt(real(n));
        for (size_t v = 0; v < count0; ++v) {
            for (size_t j = 0; j < n; ++j) {
                p.points[v * n + j] = ((v >> j) & 1U) != 0 ? h : -h;
            }
        }
    } else {
        for (size_t v = 0; v < count0; ++v) {
            p.points[v * n + v / 2] = (v % 2 != 0) ? -r : r;
        }
    }

    p.faces.resize(top + 1);
    for (size_t k = 1; k <= top; ++k) {
        PolytopeN::Faces& out = p.faces[k];
        out.start.reserve(static_cast<size_t>(counts[k]) + 1);
        if (kind == RegularPolytope::Simplex) { // a k-face is a set of k + 1 vertices
            const detail::SubsetRank rank(n + 1, k + 1);
            detail::for_each_subset(n + 1, k + 1, [&](std::span<const size_t> c, size_t) {
                for (size_t skip = 0; skip <= k; ++skip) {
                    out.bound.push_back(static_cast<uint32_t>(rank.without(c, skip)));
                }
                out.close();
            });
        } else if (kind == RegularPolytope::Cube) { // k free axes, and one of two sides for each other axis
            const detail::SubsetRank rank(n, k);
            const size_t sides = size_t{1} << (n - k);
            detail::for_each_subset(n, k, [&](std::span<const size_t> free, size_t) {
                for (size_t side = 0; side < sides; ++side) {
                    for (size_t i = 0; i < k; ++i) {
                        const size_t position = free[i] - i; // of the axis among the fixed ones
                        const size_t low = side & ((size_t{1} << position) - 1);
                        const size_t rest = ((side >> position) << (position + 1)) | low;
                        const uint64_t base = rank.without(free, i) * (uint64_t{2} * sides) + rest;
                        out.bound.push_back(static_cast<uint32_t>(base));
                        out.bound.push_back(static_cast<uint32_t>(base + (uint64_t{1} << position)));
                    }
                    out.close();
                }
            });
        } else if (k < n) { // k + 1 axes and a sign for each
            const detail::SubsetRank rank(n, k + 1);
            const size_t signs = size_t{1} << (k + 1);
            detail::for_each_subset(n, k + 1, [&](std::span<const size_t> axes, size_t) {
                for (size_t sign = 0; sign < signs; ++sign) {
                    for (size_t i = 0; i <= k; ++i) {
                        const size_t low = sign & ((size_t{1} << i) - 1);
                        const size_t rest = ((sign >> (i + 1)) << i) | low;
                        out.bound.push_back(static_cast<uint32_t>(rank.without(axes, i) * (signs / 2) + rest));
                    }
                    out.close();
                }
            });
        } else { // the body is bounded by all facets
            for (size_t f = 0; f < static_cast<size_t>(counts[n - 1]); ++f) {
                out.bound.push_back(static_cast<uint32_t>(f));
            }
            out.close();
        }
    }
    return p;
}

// ============================================================================
// Slice by a hyperplane
// ============================================================================

namespace detail {

/// Side of each vertex: -1, 0 or +1. Vertices closer to the hyperplane than tau count as lying on it. If another
/// vertex lies between tau and 8 tau, tau is raised to include it, up to 1e-6 of the size of the polytope, so that a
/// face that nearly lies in the hyperplane is not torn apart by rounding.
[[nodiscard]] inline std::vector<int8_t> sides_of(std::span<const double> height, double size, double eps) {
    double tau = eps * size;
    const double cap = 1e-6 * size;
    for (bool grew = true; grew;) {
        grew = false;
        for (const double h : height) {
            const double d = std::abs(h);
            if (d > tau && d <= 8.0 * tau && d <= cap) {
                tau = d;
                grew = true;
            }
        }
    }
    std::vector<int8_t> side(height.size());
    for (size_t i = 0; i < height.size(); ++i) {
        side[i] = (height[i] > tau) ? 1 : (height[i] < -tau) ? -1 : 0;
    }
    return side;
}

} // namespace detail

/// More faces must be stored to answer.
struct FaceNotStored : std::invalid_argument {
    using std::invalid_argument::invalid_argument;
};

/// The slice { x in P : x . normal / |normal| = offset } as a polytope in the coordinates of the hyperplane, that is, in
/// one dimension less. The coordinates are those of the first n - 1 axes after the rotation that turns the normal into the
/// last axis; for that axis itself they are unchanged.
///
/// Vertices closer to the hyperplane than `eps` times the size of P count as lying in it. The default suits exact input. If
/// angles or offsets were rounded, eps must be larger than their error, or a corner that was meant to lie in the hyperplane
/// is cut off, and the slice gets several corners in its place.
///
/// Which faces the slice has is decided by the sides of the vertices alone: a face with vertices on both sides gives a
/// face of one dimension less, and a face in the hyperplane is kept. If the hyperplane only touches P, the result is the
/// touching face, with its lower dimension; if it misses P, the result is empty. Throws std::runtime_error if the
/// sides contradict each other, and FaceNotStored if P is touched in a face of more dimensions than are stored. This was seen only for bodies about as flat as the tolerance, 1e-12 to 1e-6 of their size.
[[nodiscard]] inline PolytopeN slice(const PolytopeN& p, std::span<const double> normal, double offset, double eps = 1e-12) {
    if (normal.size() != p.space || p.space < 2 || !std::isfinite(offset) || !(eps >= 0.0 && eps <= 1e-6)) {
        throw std::invalid_argument("slice: a normal with one entry per axis, a finite offset and 0 <= eps <= 1e-6 are needed");
    }
    const size_t n = p.space;
    const std::vector<double> a = PolytopeN::unit(normal);
    PolytopeN out;
    out.space = n - 1;

    double size = std::abs(offset);
    std::vector<double> height(p.vertices());
    for (size_t v = 0; v < height.size(); ++v) {
        const auto x = p.vertex(v);
        height[v] = PolytopeN::dot(x, a) - offset;
        size = std::max(size, std::sqrt(PolytopeN::dot(x, x)));
    }
    if (!std::isfinite(size)) {
        throw std::invalid_argument("slice: the vertices must be finite");
    }

    // For every face, bit 0: a vertex below, bit 1: a vertex above. 3 is a face that is cut, 0 one that lies in the
    // hyperplane.
    const size_t top = p.faces.size();
    std::vector<std::vector<uint8_t>> state(top);
    {
        const auto side = detail::sides_of(height, size, eps);
        state[0].resize(side.size());
        std::transform(side.begin(), side.end(), state[0].begin(),
                       [](int8_t s) { return static_cast<uint8_t>(s < 0 ? 1 : s > 0 ? 2 : 0); });
    }
    uint8_t whole = 0;
    for (const uint8_t s : state[0]) {
        whole = static_cast<uint8_t>(whole | s);
    }
    for (size_t k = 1; k < top; ++k) {
        state[k].assign(p.faces[k].count(), 0);
        for (size_t f = 0; f < state[k].size(); ++f) {
            for (const uint32_t b : p.faces[k][f]) {
                state[k][f] = static_cast<uint8_t>(state[k][f] | state[k - 1][b]);
            }
        }
    }

    // Numbers of the faces of the slice: first the kept j-faces, then the cut (j+1)-faces.
    std::vector<std::vector<uint32_t>> kept(top);
    std::vector<std::vector<uint32_t>> cut(top);
    std::vector<uint32_t> total(top + 1, 0);
    for (size_t j = 0; j < top; ++j) {
        kept[j].assign(state[j].size(), 0);
        for (size_t f = 0; f < state[j].size(); ++f) {
            if (state[j][f] == 0) {
                kept[j][f] = total[j]++;
            }
        }
        if (j + 1 < top) {
            cut[j + 1].assign(state[j + 1].size(), 0);
            for (size_t f = 0; f < state[j + 1].size(); ++f) {
                if (state[j + 1][f] == 3) {
                    cut[j + 1][f] = total[j]++;
                }
            }
        }
    }
    if (total[0] == 0) {
        return out; // empty
    }

    // Vertices.
    out.points.resize(size_t{total[0]} * (n - 1));
    const bool flip = 1.0 + a[n - 1] < 0.01; // turn the opposite normal instead, then by pi in the first and last axis
    const double sign = flip ? -1.0 : 1.0;
    const auto place = [&](uint32_t to, std::span<const double> x) {
        const double along = (sign * PolytopeN::dot(x, a) + x[n - 1]) / (1.0 + sign * a[n - 1]);
        for (size_t i = 0; i + 1 < n; ++i) {
            const double y = x[i] - along * (sign * a[i]);
            out.points[size_t{to} * (n - 1) + i] = (flip && i == 0) ? -y : y;
        }
    };
    for (size_t v = 0; v < state[0].size(); ++v) {
        if (state[0][v] == 0) {
            place(kept[0][v], p.vertex(v));
        }
    }
    if (top > 1) {
        std::vector<double> x(n);
        for (size_t e = 0; e < state[1].size(); ++e) {
            if (state[1][e] == 3) {
                const uint32_t u = p.faces[1][e][0];
                const uint32_t w = p.faces[1][e][1];
                const double t = height[u] / (height[u] - height[w]);
                for (size_t i = 0; i < n; ++i) {
                    x[i] = p.vertex(u)[i] + t * (p.vertex(w)[i] - p.vertex(u)[i]);
                }
                place(cut[1][e], x);
            }
        }
    }

    // Faces of dimension j >= 1.
    std::vector<uint32_t> below;
    for (size_t j = 1; j < top && total[j] > 0; ++j) {
        PolytopeN::Faces faces;
        for (size_t f = 0; f < state[j].size(); ++f) {
            if (state[j][f] == 0) {
                for (const uint32_t b : p.faces[j][f]) {
                    faces.bound.push_back(kept[j - 1][b]);
                }
                faces.close();
            }
        }
        if (j + 1 < top) {
            for (size_t f = 0; f < state[j + 1].size(); ++f) {
                if (state[j + 1][f] != 3) {
                    continue;
                }
                below.clear();
                for (const uint32_t b : p.faces[j + 1][f]) {
                    if (state[j][b] == 3) {
                        below.push_back(cut[j][b]);
                    }
                    for (const uint32_t g : p.faces[j][b]) {
                        if (state[j - 1][g] == 0) {
                            below.push_back(kept[j - 1][g]);
                        }
                    }
                }
                std::sort(below.begin(), below.end());
                below.erase(std::unique(below.begin(), below.end()), below.end());
                faces.bound.insert(faces.bound.end(), below.begin(), below.end());
                faces.close();
            }
        }
        out.faces.push_back(std::move(faces));
    }

    if (whole == 3) {
        out.dimension = p.dimension - 1;
    } else {
        // The hyperplane touches P: the result is the largest face in it.
        out.dimension = out.complete_to();
        // If all facets are stored, no larger face exists that could have been overlooked.
        if (out.dimension == p.complete_to() && p.complete_to() < p.dimension - 1) {
            throw FaceNotStored("slice: the touching face has more dimensions than the stored faces");
        }
    }
    if (!out.consistent()) {
        throw std::runtime_error("slice: the hyperplane nearly contains a face; move or turn it slightly");
    }
    return out;
}

// ============================================================================
// Solids in three dimensions
// ============================================================================

/// 2-face `f` of a solid in three dimensions in the order of its boundary, counter-clockwise seen from outside.
[[nodiscard]] inline std::vector<uint32_t> outward_polygon(const PolytopeN& p, size_t f, const std::array<double, 3>& inner) {
    auto polygon = p.polygon(f);
    const auto from_inner = [&](uint32_t v) {
        return std::array<double, 3>{p.vertex(v)[0] - inner[0], p.vertex(v)[1] - inner[1], p.vertex(v)[2] - inner[2]};
    };
    // Six times the volume of the cone from the inner point over the polygon; all parts have the same sign.
    double cone = 0.0;
    const auto a = from_inner(polygon[0]);
    for (size_t i = 2; i < polygon.size(); ++i) {
        const auto b = from_inner(polygon[i - 1]);
        const auto c = from_inner(polygon[i]);
        cone += a[0] * (b[1] * c[2] - b[2] * c[1]) + a[1] * (b[2] * c[0] - b[0] * c[2]) + a[2] * (b[0] * c[1] - b[1] * c[0]);
    }
    if (cone < 0.0) {
        std::reverse(polygon.begin(), polygon.end());
    }
    return polygon;
}

/// Mean of the vertices of a solid in three dimensions, which lies inside. Throws if `p` is something else.
[[nodiscard]] inline std::array<double, 3> solid_centre(const PolytopeN& p) {
    if (p.space != 3 || p.dimension != 3 || p.complete_to() < 2) {
        throw std::invalid_argument("a solid in three dimensions with its faces is needed");
    }
    std::array<double, 3> centre{};
    for (size_t v = 0; v < p.vertices(); ++v) {
        for (size_t i = 0; i < 3; ++i) {
            centre[i] += p.vertex(v)[i] / static_cast<double>(p.vertices());
        }
    }
    return centre;
}

struct SolidSize {
    double area = 0.0;
    double volume = 0.0;
};
[[nodiscard]] inline SolidSize measure_solid(const PolytopeN& p) {
    const auto centre = solid_centre(p);
    SolidSize size;
    for (size_t f = 0; f < p.count(2); ++f) {
        const auto polygon = outward_polygon(p, f, centre);
        const auto a = p.vertex(polygon[0]);
        std::array<double, 3> normal{}; // twice the area
        for (size_t i = 2; i < polygon.size(); ++i) {
            const auto b = p.vertex(polygon[i - 1]);
            const auto c = p.vertex(polygon[i]);
            for (size_t d = 0; d < 3; ++d) {
                const size_t e = (d + 1) % 3;
                const size_t g = (d + 2) % 3;
                normal[d] += (b[e] - a[e]) * (c[g] - a[g]) - (b[g] - a[g]) * (c[e] - a[e]);
            }
        }
        size.area += 0.5 * std::sqrt(PolytopeN::dot(normal, normal));
        for (size_t d = 0; d < 3; ++d) {
            size.volume += normal[d] * (a[d] - centre[d]) / 6.0;
        }
    }
    return size;
}

// ============================================================================
// Projection to three dimensions
// ============================================================================

/// Drops all coordinates after the third; missing ones are 0. Rotate first to look from another direction.
[[nodiscard]] inline std::vector<std::array<double, 3>> project_orthographic(const PolytopeN& p) {
    std::vector<std::array<double, 3>> out(p.vertices(), {0.0, 0.0, 0.0});
    for (size_t v = 0; v < out.size(); ++v) {
        std::copy_n(p.vertex(v).begin(), std::min<size_t>(3, p.space), out[v].begin());
    }
    return out;
}

/// Central projection from n to n - 1 dimensions and so on down to three. In each of these spaces the eye lies on the last
/// axis at `distance` from the origin, and points with last coordinate 0 keep their place. The steps together multiply the
/// first three coordinates by distance / (distance - (sum of the others)). Throws if a vertex is not in front of the eye
/// in some step; this cannot happen if the distance exceeds sqrt(n - 3) times the circumradius.
[[nodiscard]] inline std::vector<std::array<double, 3>> project_perspective(const PolytopeN& p, double distance) {
    if (!(distance > 0.0) || !std::isfinite(distance)) {
        throw std::invalid_argument("projection: the distance of the eye must be positive and finite");
    }
    auto out = project_orthographic(p);
    for (size_t v = 0; v < out.size(); ++v) {
        const auto x = p.vertex(v);
        double left = distance;
        for (size_t k = p.space; k-- > 3;) {
            left -= x[k];
            if (!(left > 1e-9 * distance)) {
                throw std::invalid_argument("projection: the eye must lie outside the polytope; increase the distance");
            }
        }
        for (double& c : out[v]) {
            c *= distance / left;
        }
    }
    return out;
}

} // namespace cartesian::spissitude
