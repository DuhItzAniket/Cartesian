#pragma once

#include "cartesian/polytope4d.hpp"
#include "cartesian/polytope_nd.hpp"

#include <array>
#include <cstddef>
#include <cstdint>
#include <map>
#include <stdexcept>
#include <utility>
#include <vector>

/// The regular polytopes that exist in four dimensions only, with all their faces, in the form of polytope_nd.hpp.
namespace cartesian::spissitude {

/// The value is the number of three-dimensional cells.
enum class RegularPolytope4 : int32_t { Cell24 = 24, Cell120 = 120, Cell600 = 600 };

/// The same body with the lists of faces that `PolytopeN` uses.
[[nodiscard]] inline PolytopeN with_all_faces(const Polytope4D& p) {
    PolytopeN out;
    out.space = 4;
    out.dimension = 4;
    for (const CartesianVec4& v : p.vertices) {
        out.points.insert(out.points.end(), {v.x, v.y, v.z, v.w});
    }
    out.faces.resize(5);
    std::map<std::pair<uint32_t, uint32_t>, uint32_t> edge; // by its ends, the smaller one first
    for (const auto& e : p.edges) {
        const auto ends = std::minmax(e[0], e[1]);
        edge.emplace(std::pair<uint32_t, uint32_t>{ends.first, ends.second}, static_cast<uint32_t>(edge.size()));
        out.faces[1].bound.insert(out.faces[1].bound.end(), {e[0], e[1]});
        out.faces[1].close();
    }
    for (const auto& f : p.faces) {
        for (size_t i = 0; i < f.size(); ++i) {
            const uint32_t a = f[i];
            const uint32_t b = f[(i + 1) % f.size()];
            out.faces[2].bound.push_back(edge.at({std::min(a, b), std::max(a, b)}));
        }
        out.faces[2].close();
    }
    for (size_t c = 0; c < p.cells.size(); ++c) {
        out.faces[3].bound.insert(out.faces[3].bound.end(), p.cell_faces.at(c).begin(), p.cell_faces.at(c).end());
        out.faces[3].close();
        out.faces[4].bound.push_back(static_cast<uint32_t>(c));
    }
    out.faces[4].close();
    return out;
}

/// The dual of a regular polytope with centre 0: a vertex over the centre of every facet, and a k-face for every face of
/// dimension d - 1 - k. The incidences are those of `p`, read backwards.
[[nodiscard]] inline PolytopeN dual_of_regular(const PolytopeN& p, double circumradius) {
    if (!p.complete() || p.dimension != static_cast<int>(p.space) || p.dimension < 2 || !(circumradius > 0.0) || !std::isfinite(circumradius)) {
        throw std::invalid_argument("the dual needs a complete polytope of full dimension and a positive finite radius");
    }
    const auto d = static_cast<size_t>(p.dimension);
    PolytopeN out;
    out.space = d;
    out.dimension = p.dimension;
    // Vertices of every face, from the edges upwards.
    std::vector<std::vector<uint32_t>> corners(p.count(0));
    for (size_t v = 0; v < corners.size(); ++v) {
        corners[v] = {static_cast<uint32_t>(v)};
    }
    for (size_t k = 1; k < d; ++k) {
        std::vector<std::vector<uint32_t>> next(p.count(static_cast<int>(k)));
        for (size_t f = 0; f < next.size(); ++f) {
            for (const uint32_t b : p.faces[k][f]) {
                next[f].insert(next[f].end(), corners[b].begin(), corners[b].end());
            }
            std::sort(next[f].begin(), next[f].end());
            next[f].erase(std::unique(next[f].begin(), next[f].end()), next[f].end());
        }
        corners = std::move(next);
    }
    for (const auto& facet : corners) {
        std::vector<double> centre(d, 0.0);
        for (const uint32_t v : facet) {
            for (size_t i = 0; i < d; ++i) {
                centre[i] += p.vertex(v)[i];
            }
        }
        for (const double x : PolytopeN::unit(centre)) {
            out.points.push_back(circumradius * x);
        }
    }
    out.faces.resize(d + 1);
    for (size_t k = 1; k < d; ++k) {
        const size_t old = d - 1 - k; // dimension of the faces of p that become the k-faces
        std::vector<std::vector<uint32_t>> bound(p.count(static_cast<int>(old)));
        for (size_t f = 0; f < p.count(static_cast<int>(old) + 1); ++f) {
            for (const uint32_t b : p.faces[old + 1][f]) {
                bound[b].push_back(static_cast<uint32_t>(f));
            }
        }
        for (const auto& b : bound) {
            out.faces[k].bound.insert(out.faces[k].bound.end(), b.begin(), b.end());
            out.faces[k].close();
        }
    }
    for (size_t v = 0; v < p.vertices(); ++v) {
        out.faces[d].bound.push_back(static_cast<uint32_t>(v));
    }
    out.faces[d].close();
    return out;
}

[[nodiscard]] inline PolytopeN make_regular_polytope4(RegularPolytope4 kind, double circumradius = 1.0) {
    if (!std::isfinite(circumradius)) {
        throw std::invalid_argument("a polytope needs a positive finite radius");
    }
    switch (kind) {
        case RegularPolytope4::Cell24: return with_all_faces(make_24cell(circumradius));
        case RegularPolytope4::Cell120: return dual_of_regular(with_all_faces(make_600cell(1.0)), circumradius);
        case RegularPolytope4::Cell600: return with_all_faces(make_600cell(circumradius));
    }
    throw std::invalid_argument("unknown polytope");
}

/// Numbers of the faces of dimension 0 to 4; the last is the body.
[[nodiscard]] inline std::array<size_t, 5> face_counts(RegularPolytope4 kind) {
    switch (kind) {
        case RegularPolytope4::Cell24: return {24, 96, 96, 24, 1};
        case RegularPolytope4::Cell120: return {600, 1200, 720, 120, 1};
        case RegularPolytope4::Cell600: return {120, 720, 1200, 600, 1};
    }
    throw std::invalid_argument("unknown polytope");
}

} // namespace cartesian::spissitude
