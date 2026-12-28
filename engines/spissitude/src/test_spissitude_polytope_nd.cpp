// Tests of the polytopes in any dimension: numbers of faces, incidences, Euler relation, rotations, slices against
// known shapes, volumes and the four-dimensional code, contact without intersection, projections, malformed input.

#include "cartesian/polytope4d.hpp"
#include "cartesian/polytope_capi.hpp"
#include "cartesian/polytope_nd.hpp"
#include "cartesian/regular_polytopes4.hpp"
#include "test_require.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <iostream>
#include <limits>
#include <numbers>
#include <random>
#include <set>
#include <string>
#include <vector>

using namespace cartesian::spissitude;

namespace {

constexpr std::array<RegularPolytope, 3> kKinds = {RegularPolytope::Simplex, RegularPolytope::Cube, RegularPolytope::CrossPolytope};
const std::array<std::string, 3> kNames = {"simplex", "cube", "cross-polytope"};

double distance(std::span<const double> a, std::span<const double> b) {
    double sum = 0.0;
    for (size_t i = 0; i < a.size(); ++i) {
        sum += (a[i] - b[i]) * (a[i] - b[i]);
    }
    return std::sqrt(sum);
}

/// Shortest and longest edge.
std::array<double, 2> edge_lengths(const PolytopeN& p) {
    std::array<double, 2> out = {1e300, 0.0};
    for (size_t e = 0; e < p.count(1); ++e) {
        const double l = distance(p.vertex(p.faces[1][e][0]), p.vertex(p.faces[1][e][1]));
        out = {std::min(out[0], l), std::max(out[1], l)};
    }
    return out;
}

/// Split a face into simplices: cones from its first vertex over the parts of its boundary that do not contain it.
std::vector<std::vector<uint32_t>> simplices(const PolytopeN& p, size_t k, uint32_t f) {
    if (k == 0) {
        return {{f}};
    }
    std::set<uint32_t> level = {f};
    for (size_t j = k; j > 0; --j) {
        std::set<uint32_t> next;
        for (const uint32_t i : level) {
            const auto b = p.faces[j][i];
            next.insert(b.begin(), b.end());
        }
        level.swap(next);
    }
    const uint32_t apex = *level.begin();
    std::vector<std::vector<uint32_t>> out;
    for (const uint32_t b : p.faces[k][f]) {
        for (auto s : simplices(p, k - 1, b)) {
            // If the face contains the apex, it is its first vertex, too, and all its simplices contain it.
            if (std::find(s.begin(), s.end(), apex) != s.end()) {
                break;
            }
            s.push_back(apex);
            out.push_back(std::move(s));
        }
    }
    return out;
}

double volume(const PolytopeN& p) {
    if (p.dimension != static_cast<int>(p.space)) {
        return 0.0;
    }
    const size_t n = p.space;
    double total = 0.0;
    double factorial = 1.0;
    for (size_t i = 2; i <= n; ++i) {
        factorial *= static_cast<double>(i);
    }
    for (const auto& s : simplices(p, n, 0)) {
        std::vector<double> m(n * n);
        for (size_t i = 0; i < n; ++i) {
            for (size_t j = 0; j < n; ++j) {
                m[i * n + j] = p.vertex(s[i])[j] - p.vertex(s[n])[j];
            }
        }
        double det = 1.0;
        for (size_t c = 0; c < n; ++c) {
            size_t best = c;
            for (size_t r = c + 1; r < n; ++r) {
                best = std::abs(m[r * n + c]) > std::abs(m[best * n + c]) ? r : best;
            }
            if (m[best * n + c] == 0.0) {
                det = 0.0;
                break;
            }
            for (size_t j = 0; j < n; ++j) {
                std::swap(m[c * n + j], m[best * n + j]);
            }
            det *= m[c * n + c];
            for (size_t r = c + 1; r < n; ++r) {
                const double q = m[r * n + c] / m[c * n + c];
                for (size_t j = c; j < n; ++j) {
                    m[r * n + j] -= q * m[c * n + j];
                }
            }
        }
        total += std::abs(det) / factorial;
    }
    return total;
}

double exact_volume(RegularPolytope kind, size_t n, double r) {
    const double d = static_cast<double>(n);
    double factorial = 1.0;
    for (size_t i = 2; i <= n; ++i) {
        factorial *= static_cast<double>(i);
    }
    switch (kind) {
        case RegularPolytope::Cube: return std::pow(2.0 * r / std::sqrt(d), d);
        case RegularPolytope::CrossPolytope: return std::pow(2.0 * r, d) / factorial;
        case RegularPolytope::Simplex: {
            const double edge = r * std::sqrt(2.0 * (d + 1.0) / d);
            return std::pow(edge, d) * std::sqrt(d + 1.0) / (factorial * std::pow(2.0, 0.5 * d));
        }
    }
    return 0.0;
}

std::vector<size_t> counts(const PolytopeN& p) {
    std::vector<size_t> out;
    for (int k = 0; k < p.dimension; ++k) {
        out.push_back(p.count(k));
    }
    return out;
}

// ----------------------------------------------------------------------------

void test_faces() {
    const std::vector<std::vector<size_t>> known[3] = {
        {{4, 6, 4}, {5, 10, 10, 5}, {6, 15, 20, 15, 6}},
        {{8, 12, 6}, {16, 32, 24, 8}, {32, 80, 80, 40, 10}},
        {{6, 12, 8}, {8, 24, 32, 16}, {10, 40, 80, 80, 32}}};
    for (size_t t = 0; t < 3; ++t) {
        for (size_t n = 1; n <= 9; ++n) {
            const std::string name = kNames[t] + " in " + std::to_string(n) + " dimensions: ";
            const PolytopeN p = make_regular_polytope(kKinds[t], n, 2.0);
            require(p.complete() && p.dimension == static_cast<int>(n) && p.space == n, name + "dimension");
            require(n < 3 || n > 5 || counts(p) == known[t][n - 3], name + "numbers of faces");
            const auto expected = face_counts(kKinds[t], n);
            for (size_t k = 0; k <= n; ++k) {
                require(static_cast<double>(p.count(static_cast<int>(k))) == expected[k], name + "formula for the faces");
            }
            require(p.euler_characteristic() == (n % 2 == 0 ? 0 : 2), name + "Euler relation");
            require(p.consistent(), name + "incidences");
            const auto edges = edge_lengths(p);
            require(edges[1] - edges[0] < 1e-14, name + "all edges have one length");
            for (size_t v = 0; v < p.vertices(); ++v) {
                require(std::abs(std::sqrt(PolytopeN::dot(p.vertex(v), p.vertex(v))) - 2.0) < 1e-14, name + "circumradius");
            }
            if (n <= 6) {
                require(std::abs(volume(p) / exact_volume(kKinds[t], n, 2.0) - 1.0) < 1e-12, name + "volume");
            }
            if (n >= 2) { // the parts agree with the whole, and 2-faces are closed polygons
                const PolytopeN q = make_regular_polytope(kKinds[t], n, 2.0, 2);
                require(q.complete_to() == 2 && q.faces[2].bound == p.faces[2].bound && q.consistent(), name + "partial faces");
                const auto polygon = p.polygon(p.count(2) - 1);
                require(polygon.size() == (n == 2 && t == 2 ? 4 : t == 1 ? 4 : 3), name + "polygon");
                for (size_t i = 0; i < polygon.size(); ++i) {
                    const double side = distance(p.vertex(polygon[i]), p.vertex(polygon[(i + 1) % polygon.size()]));
                    require(std::abs(side - edges[0]) < 1e-13, name + "order of a polygon");
                }
            }
        }
    }
    // A defect is found.
    PolytopeN broken = make_regular_polytope(RegularPolytope::Cube, 4);
    std::swap(broken.faces[3].bound[0], broken.faces[3].bound[9]);
    require(!broken.consistent(), "exchanged faces are noticed");
    broken = make_regular_polytope(RegularPolytope::Cube, 4);
    broken.faces[1].bound[0] = 99;
    require(!broken.consistent(), "an index out of range is noticed");

    // Same vertices, up to their order, and same numbers as the four-dimensional code.
    const Polytope4D tesseract = make_tesseract(0.5);
    const PolytopeN cube = make_regular_polytope(RegularPolytope::Cube, 4, 1.0);
    require(cube.count(1) == tesseract.edges.size() && cube.count(2) == tesseract.faces.size() && cube.count(3) == tesseract.cells.size(),
            "tesseract: numbers");
    for (size_t v = 0; v < 16; ++v) {
        const CartesianVec4& w = tesseract.vertices[v];
        require(distance(cube.vertex(v), std::array<double, 4>{w.x, w.y, w.z, w.w}) < 1e-15, "tesseract: vertices");
    }
}

void test_rotation() {
    std::mt19937_64 rng(11);
    std::normal_distribution<double> normal;
    for (size_t n = 2; n <= 8; ++n) {
        const PolytopeN start = make_regular_polytope(RegularPolytope::Simplex, n, 1.0);
        PolytopeN p = start;
        std::vector<double> u(n), w(n);
        for (int i = 0; i < 200; ++i) {
            for (size_t j = 0; j < n; ++j) {
                u[j] = normal(rng);
                w[j] = normal(rng);
            }
            p.rotate(u, w, normal(rng));
            p.rotate(static_cast<size_t>(i) % n, (static_cast<size_t>(i) + 1) % n, normal(rng));
        }
        double worst = 0.0;
        for (size_t a = 0; a < p.vertices(); ++a) {
            for (size_t b = 0; b < a; ++b) {
                worst = std::max(worst, std::abs(distance(p.vertex(a), p.vertex(b)) - distance(start.vertex(a), start.vertex(b))));
            }
        }
        require(worst < 1e-13, "400 rotations keep all distances");
        // The plane of two axes is a special case, and a rotation is undone by the opposite angle.
        PolytopeN a = start;
        PolytopeN b = start;
        std::vector<double> e0(n, 0.0), e1(n, 0.0);
        e0[0] = 3.0;
        e1[n - 1] = 0.5;
        e1[0] = 7.0; // only the plane and the sense of rotation matter
        a.rotate(0, n - 1, 0.7);
        b.rotate(e0, e1, 0.7);
        double difference = 0.0;
        for (size_t i = 0; i < a.points.size(); ++i) {
            difference = std::max(difference, std::abs(a.points[i] - b.points[i]));
        }
        a.rotate(n - 1, 0, 0.7);
        for (size_t i = 0; i < a.points.size(); ++i) {
            difference = std::max(difference, std::abs(a.points[i] - start.points[i]));
        }
        require(difference < 1e-14, "plane of two axes, and back");
    }
    PolytopeN p = make_regular_polytope(RegularPolytope::Cube, 5);
    p.rotate(1, 3, std::numbers::pi / 2.0); // axis 1 goes to axis 3
    require(std::abs(p.vertex(2)[3] - p.vertex(2)[0] * -1.0) < 1e-15, "sense of rotation");
}

/// Area of the slice of the unit cube [0, 1]^n with x_1 + ... + x_n = s.
double diagonal_slice(size_t n, double s) {
    double sum = 0.0;
    double sign = 1.0;
    double factorial = 1.0;
    for (size_t k = 0; k <= n; ++k) {
        const double x = s - static_cast<double>(k);
        if (x > 0.0) {
            sum += sign * detail::binomial(n, k) * std::pow(x, static_cast<double>(n - 1));
        }
        sign = -sign;
    }
    for (size_t i = 2; i < n; ++i) {
        factorial *= static_cast<double>(i);
    }
    return sum * std::sqrt(static_cast<double>(n)) / factorial;
}

void test_known_slices() {
    // Slices of the cube across its long diagonal: hexagon, octahedron, and so on (hypersimplices for even n).
    const std::vector<std::vector<size_t>> middle = {{6, 6}, {6, 12, 8}, {30, 60, 40, 10}, {20, 90, 120, 60, 12}};
    for (size_t n = 3; n <= 6; ++n) {
        const PolytopeN cube = make_regular_polytope(RegularPolytope::Cube, n, std::sqrt(static_cast<double>(n)) / 2.0);
        const std::vector<double> diagonal(n, 1.0);
        const PolytopeN m = slice(cube, diagonal, 0.0);
        require(m.dimension == static_cast<int>(n) - 1 && m.space == n - 1, "diagonal slice: dimension");
        require(counts(m) == middle[n - 3], "diagonal slice in " + std::to_string(n) + " dimensions: faces");
        for (const double s : {0.3, 0.5 * static_cast<double>(n), 1.0, 1.7, static_cast<double>(n) - 0.2}) {
            const double offset = (s - 0.5 * static_cast<double>(n)) / std::sqrt(static_cast<double>(n));
            const PolytopeN q = slice(cube, diagonal, offset);
            require(q.consistent() && q.complete(), "diagonal slice: consistent");
            require(std::abs(volume(q) - diagonal_slice(n, s)) < 1e-12, "diagonal slice: volume");
        }
    }
    // Perpendicular to an axis the coordinates are those of the remaining axes.
    const PolytopeN cube = make_regular_polytope(RegularPolytope::Cube, 5, std::sqrt(5.0));
    const std::array<double, 5> last = {0.0, 0.0, 0.0, 0.0, 2.0};
    const PolytopeN smaller = slice(cube, last, 0.25);
    require(counts(smaller) == std::vector<size_t>{16, 32, 24, 8}, "slice of the 5-cube: tesseract");
    for (const double c : smaller.points) {
        require(std::abs(std::abs(c) - 1.0) < 1e-15, "slice of the 5-cube: coordinates");
    }

    // The four-dimensional code gives the same slices.
    std::mt19937_64 rng(3);
    std::uniform_real_distribution<double> uniform(-1.0, 1.0);
    for (int trial = 0; trial < 200; ++trial) {
        const bool is_cube = trial % 2 == 0;
        const SO4Angles angles{.xy = uniform(rng), .xz = uniform(rng), .xw = uniform(rng), .yz = uniform(rng), .yw = uniform(rng), .zw = uniform(rng)};
        const Polytope4D old = rotate_polytope4d(is_cube ? make_tesseract(0.5) : make_16cell(1.0), angles);
        PolytopeN p = make_regular_polytope(is_cube ? RegularPolytope::Cube : RegularPolytope::CrossPolytope, 4, 1.0);
        p.rotate(0, 1, angles.xy);
        p.rotate(0, 2, angles.xz);
        p.rotate(0, 3, angles.xw);
        p.rotate(1, 2, angles.yz);
        p.rotate(1, 3, angles.yw);
        p.rotate(2, 3, angles.zw);
        const double w = 0.9 * uniform(rng);
        const PolyhedronSlice3D a = slice_hyperplane_w(old, w);
        const PolytopeN b = slice(p, std::array<double, 4>{0.0, 0.0, 0.0, 1.0}, w);
        require(a.dimension == b.dimension && a.vertices.size() == b.vertices() && a.num_edges == b.count(1) &&
                    a.faces.size() == b.count(2),
                "slices of the two programs: numbers");
        if (b.dimension == 3) {
            require(std::abs(a.volume - volume(b)) < 1e-13, "slices of the two programs: volume");
        }
    }
}

void test_random_slices() {
    std::mt19937_64 rng(5);
    std::normal_distribution<double> normal;
    size_t cut = 0;
    for (size_t t = 0; t < 3; ++t) {
        for (size_t n = 3; n <= 7; ++n) {
            const PolytopeN p = make_regular_polytope(kKinds[t], n, 1.0);
            for (int trial = 0; trial < 20; ++trial) {
                std::vector<double> a(n);
                for (double& x : a) {
                    x = normal(rng);
                }
                if (trial % 4 == 0) {
                    a[n - 1] = -10.0; // close to the opposite of the last axis
                }
                const PolytopeN q = slice(p, a, 0.3 * normal(rng));
                require(q.consistent(), "random slice of the " + kNames[t] + ": incidences and Euler relation");
                if (q.dimension >= 0) {
                    require(q.dimension == static_cast<int>(n) - 1 && q.complete(), "random slice: dimension");
                    ++cut;
                }
                for (size_t v = 0; v < q.vertices(); ++v) {
                    require(PolytopeN::dot(q.vertex(v), q.vertex(v)) <= 1.0 + 1e-14, "random slice: inside the sphere");
                }
            }
        }
    }
    require(cut > 200, "most random slices are not empty");

    // The volume of P is the integral of the volumes of its slices.
    for (size_t t = 0; t < 3; ++t) {
        const size_t n = 4;
        const PolytopeN p = make_regular_polytope(kKinds[t], n, 1.0);
        const std::vector<double> a = {0.3, -1.1, 0.7, -0.4};
        constexpr int steps = 800;
        double sum = 0.0;
        for (int i = 0; i < steps; ++i) {
            const PolytopeN q = slice(p, a, -1.0 + (2.0 * i + 1.0) / steps);
            sum += (q.dimension == 3) ? volume(q) * 2.0 / steps : 0.0;
        }
        const double error = std::abs(sum / exact_volume(kKinds[t], n, 1.0) - 1.0);
        std::cout << kNames[t] << ": volume from 800 slices, relative error " << error << "\n";
        require(error < 1e-4, "volume from slices");
    }

    // Slices of slices, down to a segment.
    PolytopeN p = make_regular_polytope(RegularPolytope::Cube, 8, 1.0);
    while (p.space > 1) {
        std::vector<double> a(p.space);
        for (double& x : a) {
            x = normal(rng);
        }
        p = slice(p, a, 0.02);
        require(p.dimension == static_cast<int>(p.space) && p.consistent() && p.complete(), "slice of a slice");
    }
    require(p.vertices() == 2 && p.count(1) == 1, "the last slice is a segment");
}

/// The cube with edge 2, turned so that a cell, a square, an edge or a corner points along the last axis, by angles rounded
/// to six decimals of a degree. At every height of a corner the slice must have the corners of the exact one.
void test_rounded_angles() {
    struct Case {
        std::vector<double> degrees;
        std::vector<std::pair<double, std::vector<size_t>>> slices;
    };
    const double r2 = std::sqrt(2.0);
    const double r3 = std::sqrt(3.0);
    const std::vector<size_t> cube = {8, 12, 6};
    const std::vector<size_t> square = {4, 4, 1};
    const std::vector<size_t> edge = {2, 1, 0};
    const std::vector<size_t> corner = {1, 0, 0};
    const std::vector<size_t> tetrahedron = {4, 6, 4};
    const std::vector<Case> cases = {
        {{}, {{-1.0, cube}, {0.0, cube}, {1.0, cube}}},
        {{45.0}, {{-r2, square}, {0.0, cube}, {r2, square}}},
        {{45.0, 35.26439}, {{-r3, edge}, {-1.0 / r3, {6, 9, 5}}, {1.0 / r3, {6, 9, 5}}, {r3, edge}}},
        {{45.0, 35.26439, 30.0}, {{-2.0, corner}, {-1.0, tetrahedron}, {0.0, {6, 12, 8}}, {1.0, tetrahedron}, {2.0, corner}}},
    };
    const std::array<double, 4> last = {0.0, 0.0, 0.0, 1.0};
    for (const Case& c : cases) {
        PolytopeN p = make_regular_polytope(RegularPolytope::Cube, 4, 2.0, 3);
        for (size_t i = 0; i < c.degrees.size(); ++i) {
            p.rotate(i, 3, c.degrees[i] * std::numbers::pi / 180.0);
        }
        for (const auto& [height, expected] : c.slices) {
            // The place as the slider of the application gives it, in single precision as well.
            for (const double offset : {height, static_cast<double>(static_cast<float>(height))}) {
                const PolytopeN s = slice(p, last, offset, 1e-7);
                require(std::vector<size_t>{s.count(0), s.count(1), s.count(2)} == expected, "slice through corners after rounded angles");
            }
        }
    }
}

void test_contact() {
    const PolytopeN cube = make_regular_polytope(RegularPolytope::Cube, 5, std::sqrt(5.0)); // [-1, 1]^5
    const auto touching = [&](std::vector<double> a, double offset) { return slice(cube, a, offset); };
    PolytopeN q = touching({0.0, 1.0, 0.0, 0.0, 0.0}, 1.0);
    require(q.dimension == 4 && counts(q) == std::vector<size_t>{16, 32, 24, 8} && q.complete(), "contact in a facet");
    q = touching({1.0, 1.0, 0.0, 0.0, 0.0}, std::sqrt(2.0));
    require(q.dimension == 3 && counts(q) == std::vector<size_t>{8, 12, 6}, "contact in a cube");
    q = touching({1.0, 1.0, 1.0, 1.0, 1.0}, std::sqrt(5.0));
    require(q.dimension == 0 && q.vertices() == 1 && std::abs(PolytopeN::dot(q.vertex(0), q.vertex(0))) < 1e-28, "contact in a vertex");
    q = touching({1.0, 1.0, 1.0, 1.0, 1.0}, 2.3);
    require(q.dimension == -1 && q.vertices() == 0 && q.consistent(), "no contact");
    q = touching({1.0, 0.0, 0.0, 0.0, 0.0}, -0.5);
    require(q.dimension == 4, "parallel to a facet");
    // Through vertices, edges and faces: the plane x1 = x2 contains half of the vertices.
    q = touching({1.0, -1.0, 0.0, 0.0, 0.0}, 0.0);
    require(q.dimension == 4 && counts(q) == std::vector<size_t>{16, 32, 24, 8}, "through a diagonal");
    const PolytopeN cross = make_regular_polytope(RegularPolytope::CrossPolytope, 5);
    q = slice(cross, std::vector<double>{0.0, 0.0, 1.0, 0.0, 0.0}, 0.0);
    require(counts(q) == std::vector<size_t>{8, 24, 32, 16}, "equator of the cross-polytope");

    // Hyperplanes tilted by tiny angles against a facet or a diagonal: consistent, or refused, never a wrong shape.
    std::mt19937_64 rng(9);
    std::uniform_real_distribution<double> uniform(-1.0, 1.0);
    int refused = 0;
    int total = 0;
    for (size_t t = 0; t < 3; ++t) {
        for (size_t n = 3; n <= 7; ++n) {
            const PolytopeN p = make_regular_polytope(kKinds[t], n, 1.0);
            for (const double tilt : {0.0, 1e-16, 1e-14, 1e-12, 1e-10, 1e-8, 1e-6, 1e-4}) {
                for (int trial = 0; trial < 6; ++trial) {
                    std::vector<double> a(n, 0.0);
                    a[0] = 1.0;
                    a[1] = (trial % 2 == 0) ? 0.0 : -1.0;
                    for (double& x : a) {
                        x += tilt * uniform(rng);
                    }
                    const double offset = (trial % 3 == 0) ? 0.0 : (trial % 3 == 1) ? p.vertex(0)[0] : p.vertex(1)[0] + tilt;
                    ++total;
                    try {
                        const PolytopeN s = slice(p, a, offset);
                        require(s.consistent(), "tilted slice");
                    } catch (const std::runtime_error&) {
                        ++refused;
                    }
                }
            }
        }
    }
    test_rounded_angles();

    std::cout << "tilted slices: " << total << ", refused as ambiguous: " << refused << "\n";
    require(refused * 20 < total, "few slices are refused");
    // A wide frustum of height 5e-10 with a small top. The top lies in the slightly tilted plane up to 1e-11, while the
    // base reaches to both sides of it: no choice of sides describes a plane slice.
    PolytopeN frustum = make_regular_polytope(RegularPolytope::Cube, 3, std::sqrt(3.0));
    for (size_t v = 0; v < 8; ++v) {
        const bool upper = frustum.points[3 * v + 2] > 0.0;
        frustum.points[3 * v] *= upper ? 0.01 : 1.0;
        frustum.points[3 * v + 1] *= upper ? 0.01 : 1.0;
        frustum.points[3 * v + 2] = upper ? 5e-10 : 0.0;
    }
    require(frustum.consistent(), "frustum");
    bool ambiguous = false;
    try {
        (void)slice(frustum, std::vector<double>{1e-9, 0.0, 1.0}, 5e-10);
    } catch (const std::runtime_error&) {
        ambiguous = true;
    }
    require(ambiguous, "contradictory sides are refused");
}

void test_projection() {
    PolytopeN p = make_regular_polytope(RegularPolytope::Cube, 6, 1.0);
    const auto flat = project_orthographic(p);
    require(flat.size() == 64 && flat[5][0] == p.vertex(5)[0] && flat[5][2] == p.vertex(5)[2], "orthographic projection");
    // Step by step from 6 to 5 to 4 to 3 dimensions.
    p.rotate(0, 5, 0.4);
    p.rotate(2, 4, 1.1);
    const auto eye = project_perspective(p, 3.0);
    for (size_t v = 0; v < p.vertices(); ++v) {
        std::vector<double> x(p.vertex(v).begin(), p.vertex(v).end());
        while (x.size() > 3) {
            const double scale = 3.0 / (3.0 - x.back());
            x.pop_back();
            for (double& c : x) {
                c *= scale;
            }
        }
        require(distance(x, eye[v]) < 1e-14, "central projection");
    }
    require_throws([&] { (void)project_perspective(p, 0.5); }, "eye inside the polytope");
    require_throws([&] { (void)project_perspective(p, 0.0); }, "eye at the centre");
    require_throws([&] { (void)project_perspective(p, std::nan("")); }, "distance not a number");
    const PolytopeN segment = make_regular_polytope(RegularPolytope::Cube, 1, 1.0);
    require(project_orthographic(segment)[0][1] == 0.0, "missing coordinates are 0");
}

/// The polytopes of four dimensions with 24, 120 and 600 cells, and solids cut from them.
void test_four_dimensions() {
    const double phi = std::numbers::phi;
    struct Known {
        RegularPolytope4 kind;
        std::vector<size_t> faces;
        double edge;          // for circumradius 1
        double volume;        // for edge 1
        size_t cell_vertices; // of every cell
        size_t sides;         // of every 2-face
    };
    for (const Known& k : {Known{RegularPolytope4::Cell24, {24, 96, 96, 24}, 1.0, 2.0, 6, 3},
                           Known{RegularPolytope4::Cell120, {600, 1200, 720, 120}, 1.0 / (phi * phi * std::numbers::sqrt2),
                                 3.75 * (105.0 + 47.0 * std::sqrt(5.0)), 20, 5},
                           Known{RegularPolytope4::Cell600, {120, 720, 1200, 600}, 1.0 / phi, 6.25 * phi * phi * phi, 4, 3}}) {
        const std::string name = std::to_string(static_cast<int>(k.kind)) + "-cell: ";
        const PolytopeN p = make_regular_polytope4(k.kind, 2.0);
        require(p.complete() && counts(p) == k.faces && p.euler_characteristic() == 0 && p.consistent(), name + "faces and incidences");
        const auto known = face_counts(k.kind);
        for (int d = 0; d <= 4; ++d) {
            require(p.count(d) == known[static_cast<size_t>(d)], name + "table of the faces");
        }
        const auto edges = edge_lengths(p);
        require(std::abs(edges[0] - 2.0 * k.edge) < 1e-14 && std::abs(edges[1] - 2.0 * k.edge) < 1e-14, name + "edges");
        for (size_t v = 0; v < p.vertices(); ++v) {
            require(std::abs(std::sqrt(PolytopeN::dot(p.vertex(v), p.vertex(v))) - 2.0) < 1e-14, name + "circumradius");
        }
        for (size_t f = 0; f < p.count(2); ++f) {
            require(p.polygon(f).size() == k.sides, name + "sides of a face");
        }
        require(std::abs(volume(p) / (k.volume * std::pow(2.0 * k.edge, 4)) - 1.0) < 1e-11, name + "volume");

        // Slices: solids with the area and volume that the four-dimensional code finds, and outward polygons.
        std::mt19937_64 rng(17);
        std::uniform_real_distribution<double> uniform(-1.0, 1.0);
        for (int trial = 0; trial < 12; ++trial) {
            PolytopeN q = p;
            q.rotate(0, 3, uniform(rng));
            q.rotate(1, 3, uniform(rng));
            const PolytopeN s = slice(q, std::array<double, 4>{0.0, 0.0, 0.0, 1.0}, 1.6 * uniform(rng));
            require(s.dimension == 3 && s.consistent(), name + "slice");
            const SolidSize size = measure_solid(s);
            require(std::abs(size.volume / volume(s) - 1.0) < 1e-11 && size.area > 0.0, name + "volume of a slice");
            // Every edge is passed once in each direction, and every face looks away from the centre.
            std::set<std::pair<uint32_t, uint32_t>> passed;
            const auto centre = solid_centre(s);
            for (size_t f = 0; f < s.count(2); ++f) {
                const auto polygon = outward_polygon(s, f, centre);
                for (size_t i = 0; i < polygon.size(); ++i) {
                    require(passed.insert({polygon[i], polygon[(i + 1) % polygon.size()]}).second, name + "orientation");
                }
            }
            require(passed.size() == 2 * s.count(1), name + "closed surface");
        }
    }
    // The dual of the cube is the cross-polytope, in any dimension; the dual of the dual has the numbers of the first.
    for (size_t n = 2; n <= 6; ++n) {
        const PolytopeN cube = make_regular_polytope(RegularPolytope::Cube, n, 1.0);
        const PolytopeN dual = dual_of_regular(cube, 1.0);
        require(dual.consistent() && counts(dual) == counts(make_regular_polytope(RegularPolytope::CrossPolytope, n, 1.0)), "dual of the cube");
        require(std::abs(volume(dual) / exact_volume(RegularPolytope::CrossPolytope, n, 1.0) - 1.0) < 1e-12, "volume of the dual");
        require(counts(dual_of_regular(dual, 1.0)) == counts(cube), "dual of the dual");
    }
    // A cube of edge 2, and a slice with the known numbers of the picture in the design: 12 corners, 18 edges, 8 faces.
    const SolidSize cube = measure_solid(make_regular_polytope(RegularPolytope::Cube, 3, std::sqrt(3.0)));
    require(std::abs(cube.area - 24.0) < 1e-13 && std::abs(cube.volume - 8.0) < 1e-13, "size of a cube");
    PolytopeN corner = make_regular_polytope(RegularPolytope::Cube, 4, 2.0);
    corner.rotate(0, 3, std::numbers::pi / 4.0);
    corner.rotate(1, 3, std::atan(std::sqrt(0.5)));
    corner.rotate(2, 3, std::numbers::pi / 6.0);
    const PolytopeN s = slice(corner, std::array<double, 4>{0.0, 0.0, 0.0, 1.0}, 0.4);
    require(counts(s) == std::vector<size_t>{12, 18, 8} && std::abs(measure_solid(s).volume - 8.0 * diagonal_slice(4, 2.4)) < 1e-12,
            "slice of the cube with a corner along the last axis");

    require_throws([] { (void)make_regular_polytope4(static_cast<RegularPolytope4>(5)); }, "unknown polytope");
    require_throws([] { (void)make_regular_polytope4(RegularPolytope4::Cell120, -1.0); }, "negative radius");
    require_throws([] { (void)make_regular_polytope4(RegularPolytope4::Cell24, std::nan("")); }, "radius not a number");
    require_throws([] { (void)dual_of_regular(make_regular_polytope(RegularPolytope::Cube, 4, 1.0, 2), 1.0); }, "dual of a part");
    require_throws([] { (void)measure_solid(make_regular_polytope(RegularPolytope::Cube, 4)); }, "size of something else");

    CartesianPolytope* body = nullptr;
    CartesianPolytope* cut = nullptr;
    const std::array<double, 4> last = {0.0, 0.0, 0.0, 1.0};
    double area = 0.0;
    double size = 0.0;
    require(cartesian_polytope_create(CARTESIAN_POLYTOPE_CELL_120, 4, 1.0, 3, &body) == CARTESIAN_POLYTOPE_OK, "C: 120-cell");
    require(cartesian_polytope_count(body, 3) == 120 && cartesian_polytope_count(body, 4) == 0, "C: stored faces");
    require(cartesian_polytope_measure(body, &area, &size) == CARTESIAN_POLYTOPE_INVALID_ARGUMENT, "C: not a solid");
    require(cartesian_polytope_slice(body, last.data(), 0.2, &cut) == CARTESIAN_POLYTOPE_OK && cartesian_polytope_dimension(cut) == 3, "C: slice");
    require(cartesian_polytope_measure(cut, &area, &size) == CARTESIAN_POLYTOPE_OK && size > 1.0 && area > 4.0, "C: size");
    std::vector<uint32_t> lengths(cartesian_polytope_count(cut, 2));
    std::vector<uint32_t> corners(cartesian_polytope_polygon_corners(cut));
    require(corners.size() == 2 * cartesian_polytope_count(cut, 1), "C: corners");
    require(cartesian_polytope_polygons(cut, lengths.data(), lengths.size(), corners.data(), corners.size() - 1) != 0, "C: no room");
    require(cartesian_polytope_polygons(cut, lengths.data(), lengths.size(), corners.data(), corners.size()) == CARTESIAN_POLYTOPE_OK, "C: polygons");
    size_t sum = 0;
    for (const uint32_t l : lengths) {
        sum += l;
    }
    require(sum == corners.size(), "C: lengths");
    cartesian_polytope_destroy(cut);
    cartesian_polytope_destroy(body);
    require(cartesian_polytope_create(CARTESIAN_POLYTOPE_CELL_24, 5, 1.0, 0, &body) == CARTESIAN_POLYTOPE_INVALID_ARGUMENT, "C: 24-cell in 5D");
    require(cartesian_polytope_face_count(CARTESIAN_POLYTOPE_CUBE, 30, 2) == std::ldexp(435.0, 28) &&
                cartesian_polytope_face_count(CARTESIAN_POLYTOPE_CELL_600, 4, 3) == 600.0 &&
                std::isnan(cartesian_polytope_face_count(CARTESIAN_POLYTOPE_CELL_600, 5, 3)) &&
                std::isnan(cartesian_polytope_face_count(CARTESIAN_POLYTOPE_CUBE, 3, 4)) && std::isnan(cartesian_polytope_face_count(9, 4, 0)),
            "C: known numbers");
    require(cartesian_polytope_measure(nullptr, &area, &size) != 0 && cartesian_polytope_polygon_corners(nullptr) == 0 &&
                cartesian_polytope_polygons(nullptr, nullptr, 0, nullptr, 0) != 0,
            "C: null solid");
}

void test_malformed_and_c_interface() {
    const double nan = std::nan("");
    require_throws([] { (void)make_regular_polytope(RegularPolytope::Cube, 0); }, "dimension 0");
    require_throws([] { (void)make_regular_polytope(RegularPolytope::Cube, 3, -1.0); }, "negative radius");
    require_throws([] { (void)make_regular_polytope(static_cast<RegularPolytope>(4), 3); }, "unknown kind");
    require_throws([] { (void)make_regular_polytope(RegularPolytope::Cube, 40); }, "too many faces");
    for (const RegularPolytope kind : kKinds) {
        for (const size_t n : {size_t{100000}, size_t{1000000}, std::numeric_limits<size_t>::max()}) {
            require_throws([&] { (void)make_regular_polytope(kind, n); }, "far too many dimensions");
        }
    }
    // Vertices and edges alone in many dimensions.
    const PolytopeN many = make_regular_polytope(RegularPolytope::CrossPolytope, 300, 1.0, 1);
    require(many.count(1) == 179400 && slice(many, many.vertex(0), 0.25).vertices() == 598, "300 dimensions");
    PolytopeN p = make_regular_polytope(RegularPolytope::Cube, 4);
    const std::array<double, 4> e = {1.0, 0.0, 0.0, 0.0};
    const std::array<double, 4> zero{};
    const std::array<double, 4> bad = {1.0, nan, 0.0, 0.0};
    require_throws([&] { p.rotate(1, 1, 0.5); }, "one axis");
    require_throws([&] { p.rotate(1, 4, 0.5); }, "missing axis");
    require_throws([&] { p.rotate(0, 1, nan); }, "angle not a number");
    require_throws([&] { p.rotate(e, e, 0.5); }, "parallel vectors");
    require_throws([&] { p.rotate(e, zero, 0.5); }, "zero vector");
    require_throws([&] { (void)slice(p, zero, 0.0); }, "zero normal");
    require_throws([&] { (void)slice(p, bad, 0.0); }, "normal not a number");
    require_throws([&] { (void)slice(p, e, nan); }, "offset not a number");
    require_throws([&] { (void)slice(p, std::vector<double>{1.0, 0.0}, 0.0); }, "short normal");
    const PolytopeN skeleton = make_regular_polytope(RegularPolytope::Cube, 4, 1.0, 2);
    require_throws([&] { (void)slice(skeleton, e, 0.5); }, "contact in a face that is not stored");
    // With all facets stored, a facet is the largest face that can be touched, although the body is not stored.
    const PolytopeN facets = make_regular_polytope(RegularPolytope::Cube, 4, 2.0, 3);
    const PolytopeN cell = slice(facets, std::array<double, 4>{0.0, 0.0, 0.0, 1.0}, 1.0);
    require(cell.dimension == 3 && counts(cell) == std::vector<size_t>{8, 12, 6} && std::abs(measure_solid(cell).volume - 8.0) < 1e-12,
            "contact in a facet without the body");
    require(slice(skeleton, e, 0.1).complete_to() == 1, "slice of a part has one dimension less");

    CartesianPolytope* cube = nullptr;
    require(cartesian_polytope_create(1, 5, 1.0, 0, &cube) == CARTESIAN_POLYTOPE_OK, "C: create");
    require(cartesian_polytope_dimension(cube) == 5 && cartesian_polytope_space(cube) == 5 && cartesian_polytope_count(cube, 0) == 32 &&
                cartesian_polytope_count(cube, 2) == 80 && cartesian_polytope_count(cube, 9) == 0 && cartesian_polytope_consistent(cube) == 1,
            "C: numbers");
    std::vector<double> x(160);
    std::vector<uint32_t> edges(160);
    require(cartesian_polytope_vertices(cube, x.data(), 159) == CARTESIAN_POLYTOPE_INVALID_ARGUMENT, "C: short buffer");
    require(cartesian_polytope_vertices(cube, x.data(), 160) == CARTESIAN_POLYTOPE_OK, "C: vertices");
    require(cartesian_polytope_edges(cube, edges.data(), 160) == CARTESIAN_POLYTOPE_OK && edges[1] < 32, "C: edges");
    size_t length = 0;
    std::array<uint32_t, 4> polygon{};
    require(cartesian_polytope_polygon(cube, 79, nullptr, 0, &length) == CARTESIAN_POLYTOPE_INVALID_ARGUMENT && length == 4, "C: length");
    require(cartesian_polytope_polygon(cube, 79, polygon.data(), 4, &length) == CARTESIAN_POLYTOPE_OK, "C: polygon");
    require(cartesian_polytope_polygon(cube, 80, polygon.data(), 4, &length) == CARTESIAN_POLYTOPE_INVALID_ARGUMENT, "C: no such polygon");
    require(cartesian_polytope_rotate(cube, 0, 4, 0.3) == CARTESIAN_POLYTOPE_OK, "C: rotate");
    require(cartesian_polytope_rotate(cube, 0, 5, 0.3) == CARTESIAN_POLYTOPE_INVALID_ARGUMENT, "C: rotate, missing axis");
    const std::array<double, 5> a = {1.0, 0.2, 0.0, 0.0, 0.5};
    const std::array<double, 5> b = {0.0, 1.0, 0.0, 0.3, 0.0};
    require(cartesian_polytope_rotate_plane(cube, a.data(), b.data(), 0.3) == CARTESIAN_POLYTOPE_OK, "C: rotate in a plane");
    require(cartesian_polytope_rotate_plane(cube, a.data(), a.data(), 0.3) == CARTESIAN_POLYTOPE_INVALID_ARGUMENT, "C: no plane");
    CartesianPolytope* cut = nullptr;
    require(cartesian_polytope_slice(cube, a.data(), 0.1, &cut) == CARTESIAN_POLYTOPE_OK && cartesian_polytope_dimension(cut) == 4 &&
                cartesian_polytope_consistent(cut) == 1,
            "C: slice");
    std::vector<double> flat(3 * cartesian_polytope_count(cut, 0));
    require(cartesian_polytope_project(cut, 0.0, flat.data(), flat.size()) == CARTESIAN_POLYTOPE_OK, "C: project");
    require(cartesian_polytope_project(cut, 4.0, flat.data(), flat.size()) == CARTESIAN_POLYTOPE_OK, "C: central projection");
    require(cartesian_polytope_project(cut, 4.0, flat.data(), flat.size() - 1) == CARTESIAN_POLYTOPE_INVALID_ARGUMENT, "C: short");
    require(cartesian_polytope_project(cut, -1.0, flat.data(), flat.size()) == CARTESIAN_POLYTOPE_INVALID_ARGUMENT, "C: eye");
    cartesian_polytope_destroy(cut);
    require(cartesian_polytope_slice(cube, a.data(), 5.0, &cut) == CARTESIAN_POLYTOPE_OK && cartesian_polytope_dimension(cut) == -1 &&
                cartesian_polytope_vertices(cut, nullptr, 0) == CARTESIAN_POLYTOPE_OK && cartesian_polytope_edges(cut, nullptr, 0) == 0 &&
                cartesian_polytope_project(cut, 0.0, nullptr, 0) == CARTESIAN_POLYTOPE_OK,
            "C: empty slice");
    cartesian_polytope_destroy(cut);
    cartesian_polytope_destroy(cube);

    require(cartesian_polytope_create(1, 40, 1.0, 0, &cube) == CARTESIAN_POLYTOPE_TOO_LARGE && cube == nullptr, "C: too large");
    require(cartesian_polytope_create(7, 4, 1.0, 0, &cube) == CARTESIAN_POLYTOPE_INVALID_ARGUMENT, "C: unknown kind");
    require(cartesian_polytope_create(1, 0, 1.0, 0, &cube) == CARTESIAN_POLYTOPE_INVALID_ARGUMENT, "C: dimension 0");
    require(cartesian_polytope_create(1, 4, nan, 0, &cube) == CARTESIAN_POLYTOPE_INVALID_ARGUMENT, "C: radius");
    require(cartesian_polytope_create(1, 4, 1.0, 0, nullptr) == CARTESIAN_POLYTOPE_INVALID_ARGUMENT, "C: null");
    require(std::isnan(cartesian_polytope_memory(1, 0, 0)) && std::isnan(cartesian_polytope_memory(5, 3, 0)), "C: memory, invalid");
    require(cartesian_polytope_memory(1, 30, 2) > 1e9 && std::isinf(cartesian_polytope_memory(1, 1000000, 0)) &&
                std::isinf(cartesian_polytope_memory(0, std::numeric_limits<size_t>::max(), 0)), "C: memory");
    cartesian_polytope_destroy(nullptr);
    require(cartesian_polytope_dimension(nullptr) == -1 && cartesian_polytope_space(nullptr) == 0 && cartesian_polytope_count(nullptr, 0) == 0 &&
                cartesian_polytope_consistent(nullptr) == 0,
            "C: null numbers");
    require(cartesian_polytope_vertices(nullptr, x.data(), 1) != 0 && cartesian_polytope_edges(nullptr, edges.data(), 1) != 0 &&
                cartesian_polytope_polygon(nullptr, 0, edges.data(), 1, &length) != 0 && cartesian_polytope_rotate(nullptr, 0, 1, 1.0) != 0 &&
                cartesian_polytope_rotate_plane(nullptr, a.data(), b.data(), 1.0) != 0 &&
                cartesian_polytope_slice(nullptr, a.data(), 0.0, &cut) != 0 && cartesian_polytope_project(nullptr, 0.0, x.data(), 3) != 0,
            "C: null");
}

} // namespace

int main() {
    test_faces();
    test_rotation();
    test_known_slices();
    test_random_slices();
    test_contact();
    test_projection();
    test_four_dimensions();
    test_malformed_and_c_interface();
    std::cout << "[spissitude_polytope_nd] PASS\n";
    return 0;
}
