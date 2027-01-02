// Surfaces through the C interface against known shapes: area, volume, Euler characteristic, order of convergence,
// measured distance, sections; places without a value, poles and steps; limits, cancelling and malformed input.

#include "cartesian/surface_capi.hpp"
#include "cartesian/surface_mesh.hpp"
#include "tape_builder.hpp"
#include "test_support.hpp"

#include <array>
#include <atomic>
#include <limits>
#include <map>
#include <memory>
#include <numbers>
#include <thread>
#include <utility>

using namespace cartesian::applicate;
using namespace cartesian::applicate::testing;

namespace {

constexpr double kPi = std::numbers::pi;
constexpr double kInf = std::numeric_limits<double>::infinity();

struct Destroy {
    void operator()(CartesianSurface* s) const { cartesian_surface_destroy(s); }
};
using Surface = std::unique_ptr<CartesianSurface, Destroy>;

CartesianSurfaceRequest ask(int32_t form, double half, uint32_t n) {
    CartesianSurfaceRequest r{};
    for (size_t d = 0; d < 3; ++d) {
        r.low[d] = -half;
        r.high[d] = half;
        r.cells[d] = n;
    }
    r.form = form;
    r.measure = 1;
    return r;
}

Surface make(const CartesianTapeView& f, const CartesianSurfaceRequest& r, uint64_t chunk = std::numeric_limits<uint64_t>::max()) {
    CartesianSurface* s = nullptr;
    CartesianSurfaceError error{};
    CHECK(cartesian_surface_create(&f, &r, &s, &error) == CARTESIAN_SURFACE_OK);
    Surface out(s);
    int32_t finished = 0;
    double before = 0.0;
    while (s != nullptr && finished == 0) {
        if (cartesian_surface_run(s, chunk, &finished, &error) != CARTESIAN_SURFACE_OK) {
            check(false, error.message, __FILE__, __LINE__);
            break;
        }
        const double now = cartesian_surface_progress(s);
        CHECK(now >= before && now <= 1.0);
        before = now;
    }
    CHECK(before == 1.0);
    return out;
}
CartesianSurfaceFacts facts(const Surface& s) {
    CartesianSurfaceFacts f{};
    CHECK(cartesian_surface_facts(s.get(), &f) == CARTESIAN_SURFACE_OK);
    return f;
}

const OwnedTape& sphere() {
    static const OwnedTape t([](TapeBuilder& b) {
        const Expr xy = sq(b.input(0)) + sq(b.input(1));
        return xy + sq(b.input(2)) - 1.0;
    });
    return t;
}

void print(const char* name, uint32_t n, const CartesianSurfaceFacts& f) {
    std::cout << "  " << name << ", n=" << n << ": V=" << f.vertices << " F=" << f.triangles << " chi=" << f.euler_characteristic
              << " area=" << f.area << " volume=" << f.volume << " deviation=" << f.largest_deviation << "\n";
}

/// log2 of the ratio of two errors.
double order(double coarse, double fine) { return std::log2(std::abs(coarse / fine)); }

void test_closed_shapes() {
    const OwnedTape torus([](TapeBuilder& b) {
        const Expr rho = sqrt(sq(b.input(0)) + sq(b.input(1)));
        return sq(rho - 1.0) + sq(b.input(2)) - 0.16;
    });
    struct Case {
        const char* name;
        const OwnedTape& tape;
        double area, volume;
        int64_t euler;
        double half;
    };
    // The box is chosen so that no node lies on the surface by symmetry.
    for (const Case& c : {Case{"sphere", sphere(), 4.0 * kPi, 4.0 * kPi / 3.0, 2, 1.27},
                          Case{"torus", torus, 4.0 * kPi * kPi * 0.4, 2.0 * kPi * kPi * 0.16, 0, 1.53}}) {
        std::array<CartesianSurfaceFacts, 3> f{};
        for (uint32_t k = 0; k < 3; ++k) {
            const uint32_t n = 24U << k;
            f[k] = facts(make(c.tape, ask(CARTESIAN_SURFACE_IMPLICIT, c.half, n)));
            print(c.name, n, f[k]);
            CHECK(f[k].closed == 1 && f[k].euler_characteristic == c.euler && f[k].components == 1);
            CHECK(f[k].boundary_edges == 0 && f[k].undefined_samples == 0 && f[k].jump_triangles == 0);
            CHECK(f[k].test_points == 7 * f[k].triangles && f[k].unresolved_points == 0);
            CHECK(f[k].samples == uint64_t{n + 1} * (n + 1) * (n + 1));
        }
        const double area = order(f[1].area - c.area, f[2].area - c.area);
        const double volume = order(f[1].volume - c.volume, f[2].volume - c.volume);
        const double deviation = order(f[1].largest_deviation, f[2].largest_deviation);
        std::cout << "  " << c.name << ": orders of area, volume, deviation " << area << " " << volume << " " << deviation << "\n";
        CHECK_NEAR(area, 2.0, 0.1);
        CHECK_NEAR(volume, 2.0, 0.1);
        CHECK_NEAR(deviation, 2.0, 0.35);
        CHECK_NEAR(f[2].area / c.area, 1.0, 2e-3);
        CHECK_NEAR(f[2].volume / c.volume, 1.0, 4e-3);
    }

    // Two spheres: two parts, and the Euler characteristics add up.
    const OwnedTape pair([](TapeBuilder& b) {
        const Expr yz = sq(b.input(1)) + sq(b.input(2));
        const Expr left = sq(b.input(0) + 0.6) + yz;
        const Expr right = sq(b.input(0) - 0.6) + yz;
        return min(left, right) - 0.1;
    });
    const CartesianSurfaceFacts two = facts(make(pair, ask(CARTESIAN_SURFACE_IMPLICIT, 1.1, 40)));
    CHECK(two.closed == 1 && two.components == 2 && two.euler_characteristic == 4);
}

void test_measured_distance() {
    // For the unit sphere the distance of every test point is known: | |p| - 1 |.
    const MeshExtractConfig cfg{.x_min = -1.27, .x_max = 1.27, .y_min = -1.27, .y_max = 1.27, .z_min = -1.27, .z_max = 1.27,
                                .nx = 20, .ny = 20, .nz = 20};
    const ImplicitMesh3D m = extract_marching_tetrahedra(sphere(), cfg);
    double exact = 0.0;
    for (const Triangle& t : m.triangles) {
        const Vec3 &a = m.vertices[t.i0], &b = m.vertices[t.i1], &c = m.vertices[t.i2];
        for (const auto& w : {std::array{1.0 / 3.0, 1.0 / 3.0}, {0.5, 0.5}, {0.5, 0.0}, {0.0, 0.5}, {0.6, 0.2}, {0.2, 0.6}, {0.2, 0.2}}) {
            const double u = 1.0 - w[0] - w[1];
            const double x = w[0] * a.x + w[1] * b.x + u * c.x;
            const double y = w[0] * a.y + w[1] * b.y + u * c.y;
            const double z = w[0] * a.z + w[1] * b.z + u * c.z;
            exact = std::max(exact, std::abs(std::sqrt(x * x + y * y + z * z) - 1.0));
        }
    }
    const CartesianSurfaceFacts f = facts(make(sphere(), ask(CARTESIAN_SURFACE_IMPLICIT, 1.27, 20)));
    std::cout << "  distance of the sphere at 20 cells: measured " << f.largest_deviation << ", exact " << exact << "\n";
    CHECK_NEAR(f.largest_deviation / exact, 1.0, 1e-4);
    CHECK(f.vertices == m.vertices.size());

    // A sphere smaller than a cell between the nodes is missed. The interface must not be read as a proof.
    const OwnedTape speck([](TapeBuilder& b) {
        const Expr xy = sq(b.input(0) - 0.05) + sq(b.input(1) - 0.05);
        return xy + sq(b.input(2) - 0.05) - 1e-4;
    });
    const CartesianSurfaceFacts none = facts(make(speck, ask(CARTESIAN_SURFACE_IMPLICIT, 1.0, 20)));
    CHECK(none.triangles == 0 && none.closed == 0 && std::isnan(none.volume) && std::isnan(none.largest_deviation) && std::isnan(none.low[0]));
    CHECK(facts(make(speck, ask(CARTESIAN_SURFACE_IMPLICIT, 0.1, 40))).closed == 1);
}

void test_planes_and_saddles() {
    const auto plane_height = [](TapeBuilder& b) { return 0.5 * b.input(0) + 0.25 * b.input(1); };
    const OwnedTape plane2(plane_height);
    const OwnedTape plane3([&](TapeBuilder& b) {
        const Expr z = b.input(2);
        return z - plane_height(b);
    });
    const double plane_area = 4.0 * std::sqrt(1.0 + 0.25 + 0.0625);
    // Area of z = x^2 - y^2 over [-1, 1]^2: the integral of sqrt(1 + 4 x^2 + 4 y^2), by Simpson's rule.
    double saddle_area = 0.0;
    const int m = 400;
    for (int i = 0; i <= m; ++i) {
        for (int j = 0; j <= m; ++j) {
            const auto weight = [&](int k) { return (k == 0 || k == m) ? 1.0 : (k % 2 == 1) ? 4.0 : 2.0; };
            const double x = -1.0 + 2.0 * i / m;
            const double y = -1.0 + 2.0 * j / m;
            saddle_area += weight(i) * weight(j) * std::sqrt(1.0 + 4.0 * x * x + 4.0 * y * y);
        }
    }
    saddle_area *= (2.0 / m / 3.0) * (2.0 / m / 3.0);
    const auto saddle_height = [](TapeBuilder& b) {
        const Expr x = sq(b.input(0));
        return x - sq(b.input(1));
    };
    const OwnedTape saddle2(saddle_height);
    const OwnedTape saddle3([&](TapeBuilder& b) {
        const Expr z = b.input(2);
        return z - saddle_height(b);
    });
    for (const auto& [form, plane, saddle] : {std::tuple{CARTESIAN_SURFACE_IMPLICIT, &plane3, &saddle3}, {CARTESIAN_SURFACE_HEIGHT, &plane2, &saddle2}}) {
        CartesianSurfaceRequest r = ask(form, 1.0, 17);
        r.low[2] = -2.03;
        r.high[2] = 2.03;
        const CartesianSurfaceFacts p = facts(make(*plane, r));
        print(form == CARTESIAN_SURFACE_HEIGHT ? "plane, height" : "plane, implicit", 17, p);
        CHECK_NEAR(p.area, plane_area, 1e-12);
        CHECK(p.largest_deviation < 1e-14 && p.euler_characteristic == 1 && p.closed == 0 && std::isnan(p.volume));
        CHECK(p.boundary_edges > 0 && p.inner_boundary_edges == 0);
        std::array<CartesianSurfaceFacts, 2> f{};
        for (uint32_t k = 0; k < 2; ++k) {
            for (uint32_t& cells : r.cells) cells = 15U << (3 * k);
            f[k] = facts(make(*saddle, r));
            print(form == CARTESIAN_SURFACE_HEIGHT ? "saddle, height" : "saddle, implicit", 15U << (3 * k), f[k]);
            CHECK(f[k].euler_characteristic == 1 && f[k].components == 1 && f[k].inner_boundary_edges == 0 && f[k].unresolved_points == 0);
            CHECK(f[k].nonmanifold_edges == 0 && f[k].misoriented_edges == 0 && f[k].degenerate_triangles == 0);
        }
        // Over three doublings: with tetrahedra the order of one doubling varies between 1.2 and 2.9, because the triangles
        // depend on where the surface crosses the cells.
        CHECK_NEAR(order(f[0].area - saddle_area, f[1].area - saddle_area) / 3.0, 2.0, 0.2);
        CHECK_NEAR(order(f[0].largest_deviation, f[1].largest_deviation) / 3.0, 2.0, 0.2);
        CHECK_NEAR(f[1].area / saddle_area, 1.0, 1e-3);
    }
}

void test_height_in_the_box() {
    // z = x^2 + y^2 cut at z = 1: a cap with the area pi/6 (5 sqrt 5 - 1).
    const OwnedTape bowl([](TapeBuilder& b) {
        const Expr x = sq(b.input(0));
        return x + sq(b.input(1));
    });
    const double area = kPi / 6.0 * (5.0 * std::sqrt(5.0) - 1.0);
    std::array<double, 2> error{};
    for (uint32_t k = 0; k < 2; ++k) {
        CartesianSurfaceRequest r = ask(CARTESIAN_SURFACE_HEIGHT, 1.2, 41U << k);
        r.low[2] = -0.5;
        r.high[2] = 1.0;
        const Surface s = make(bowl, r, 1);
        const CartesianSurfaceFacts f = facts(s);
        print("bowl, height", 41U << k, f);
        error[k] = f.area - area;
        CHECK(f.euler_characteristic == 1 && f.components == 1 && f.boundary_edges > 0 && f.inner_boundary_edges == 0);
        CHECK(f.nonmanifold_edges == 0 && f.misoriented_edges == 0 && f.degenerate_triangles == 0 && f.jump_triangles == 0);
        CHECK(f.high[2] == 1.0 && f.low[2] >= 0.0);
        std::vector<double> v(3 * f.vertices);
        std::vector<float> n(3 * f.vertices);
        CHECK(cartesian_surface_vertices(s.get(), v.data(), v.size()) == CARTESIAN_SURFACE_OK);
        CHECK(cartesian_surface_normals(s.get(), n.data(), n.size()) == CARTESIAN_SURFACE_OK);
        for (size_t i = 0; i < v.size(); i += 3) {
            CHECK_NEAR(v[i] * v[i] + v[i + 1] * v[i + 1], v[i + 2], 2e-5);
            CHECK(n[i + 2] > 0.0F);
        }
    }
    CHECK_NEAR(order(error[0], error[1]), 2.0, 0.3);

    // Every triangle is cut at both planes.
    const OwnedTape steep([](TapeBuilder& b) { return 100.0 * b.input(0); });
    CartesianSurfaceRequest r = ask(CARTESIAN_SURFACE_HEIGHT, 1.0, 4);
    const CartesianSurfaceFacts f = facts(make(steep, r));
    CHECK_NEAR(f.area, 2.0 * std::sqrt(4.0 + 4e-4), 1e-9);
    CHECK(f.euler_characteristic == 1 && f.degenerate_triangles == 0 && f.misoriented_edges == 0 && f.jump_triangles == 0);
}

void test_poles_and_gaps() {
    // z = 1/x: two sheets. No triangle may join them.
    const OwnedTape pole2([](TapeBuilder& b) { return 1.0 / b.input(0); });
    const OwnedTape pole3([](TapeBuilder& b) {
        const Expr z = b.input(2);
        return z - 1.0 / b.input(0);
    });
    for (const auto& [form, tape] : {std::pair{CARTESIAN_SURFACE_HEIGHT, &pole2}, {CARTESIAN_SURFACE_IMPLICIT, &pole3}}) {
        for (const uint32_t n : {21U, 20U}) { // the pole lies between nodes, and on nodes
            const CartesianSurfaceRequest r = ask(form, 2.0, n);
            const Surface s = make(*tape, r);
            const CartesianSurfaceFacts f = facts(s);
            std::vector<double> v(3 * f.vertices);
            std::vector<uint32_t> t(3 * f.triangles);
            CHECK(cartesian_surface_vertices(s.get(), v.data(), v.size()) == CARTESIAN_SURFACE_OK);
            CHECK(cartesian_surface_triangles(s.get(), t.data(), t.size()) == CARTESIAN_SURFACE_OK);
            bool apart = true;
            for (size_t i = 0; i < t.size(); i += 3) {
                const double x0 = v[3 * t[i]];
                apart = apart && x0 * v[3 * t[i + 1]] > 0.0 && x0 * v[3 * t[i + 2]] > 0.0;
            }
            CHECK(apart && f.components == 2 && f.euler_characteristic == 2);
            CHECK((f.jump_triangles > 0) == (n == 21) && (f.undefined_parts > 0) == (n == 20));
            CHECK(f.unresolved_points == 0);
        }
    }
    // 1/x has no zero at all, and x/|x| none either, although both change their sign.
    const OwnedTape only_pole([](TapeBuilder& b) { return 1.0 / b.input(0); });
    const OwnedTape step([](TapeBuilder& b) {
        const Expr x = b.input(0);
        return x / abs(x);
    });
    for (const OwnedTape* t : {&only_pole, &step}) {
        const CartesianSurfaceFacts f = facts(make(*t, ask(CARTESIAN_SURFACE_IMPLICIT, 1.0, 9)));
        CHECK(f.triangles == 0 && f.vertices == 0 && f.jump_triangles > 0);
    }
    // Continuous, however steep: a slope of 30,000 at 0, and exp(200 x) - 1 with a value of 10^86 beside it.
    const OwnedTape root([](TapeBuilder& b) {
        const Expr x = b.input(0);
        return x / sqrt(abs(x) + 1e-9);
    });
    const OwnedTape rise([](TapeBuilder& b) { return b.op(OP_EXP, 200.0 * b.input(0)) - 1.0; });
    for (const OwnedTape* t : {&root, &rise}) {
        const CartesianSurfaceFacts f = facts(make(*t, ask(CARTESIAN_SURFACE_IMPLICIT, 1.0, 9)));
        CHECK(f.jump_triangles == 0 && f.euler_characteristic == 1);
        CHECK_NEAR(f.area, 4.0, 1e-3);
    }
    // sqrt(x) ends at x = 0; the border inside the box is counted.
    const OwnedTape half([](TapeBuilder& b) { return sqrt(b.input(0)); });
    const CartesianSurfaceFacts f = facts(make(half, ask(CARTESIAN_SURFACE_HEIGHT, 1.5, 25)));
    CHECK(f.undefined_samples == 13 * 26 && f.undefined_parts > 0 && f.inner_boundary_edges > 0 && f.jump_triangles == 0);
    // Defined nowhere.
    const OwnedTape nowhere([](TapeBuilder& b) { return sqrt(-sq(b.input(0)) - 1.0); });
    for (const auto form : {CARTESIAN_SURFACE_HEIGHT, CARTESIAN_SURFACE_IMPLICIT}) {
        const CartesianSurfaceFacts g = facts(make(nowhere, ask(form, 1.0, 5)));
        CHECK(g.triangles == 0 && g.undefined_samples == g.samples);
    }
}

void test_edge_of_the_domain() {
    // The hemisphere z = sqrt(9 - x^2 - y^2) ends in a circle. Its rim must lie on it, and nothing may hang from it.
    const OwnedTape dome([](TapeBuilder& b) {
        const Expr xy = sq(b.input(0)) + sq(b.input(1));
        return sqrt(-xy + 9.0);
    });
    for (const uint32_t n : {24U, 60U, 120U}) {
        CartesianSurfaceRequest r = ask(CARTESIAN_SURFACE_HEIGHT, 5.0, n);
        r.low[2] = 0.0;
        r.high[2] = 3.0;
        const Surface s = make(dome, r);
        const CartesianSurfaceFacts f = facts(s);
        CHECK(f.components == 1 && f.euler_characteristic == 1 && f.jump_triangles == 0 && f.degenerate_triangles == 0);
        CHECK(f.boundary_edges == f.inner_boundary_edges && f.nonmanifold_edges == 0 && f.misoriented_edges == 0);
        CHECK(f.unresolved_points == 0 && f.points_beyond_edge < f.test_points / 100); // twelve nodes lie on the circle
        std::vector<double> v(3 * f.vertices);
        std::vector<uint32_t> t(3 * f.triangles);
        CHECK(cartesian_surface_vertices(s.get(), v.data(), v.size()) == 0 && cartesian_surface_triangles(s.get(), t.data(), t.size()) == 0);
        std::map<std::pair<uint32_t, uint32_t>, int> uses;
        double floor = 0.0; // area of the projection to the plane z = 0
        for (size_t i = 0; i < t.size(); i += 3) {
            const auto at = [&](size_t k, size_t d) { return v[3 * t[i + k] + d]; };
            floor += 0.5 * ((at(1, 0) - at(0, 0)) * (at(2, 1) - at(0, 1)) - (at(2, 0) - at(0, 0)) * (at(1, 1) - at(0, 1)));
            for (size_t k = 0; k < 3; ++k) {
                ++uses[std::minmax(t[i + k], t[i + (k + 1) % 3])];
            }
        }
        const double cell = 10.0 / n;
        // The polygon with corners on the circle is smaller by about a twelfth of cell^2 per unit of its length.
        CHECK(floor < 9.0 * kPi && floor > 9.0 * kPi - cell * cell * 3.0);
        for (const auto& [edge, count] : uses) {
            for (const uint32_t i : {edge.first, edge.second}) {
                // Where a node lies on the circle, the vertex keeps 1e-4 of an edge away from it.
                CHECK(count != 1 || (v[3 * i + 2] < 0.03 && std::abs(std::hypot(v[3 * i], v[3 * i + 1]) - 3.0) < 2e-4 * cell));
            }
        }
    }

    // Outside a circle the straight lines between the ends lie where the formula has no value.
    const OwnedTape bell([](TapeBuilder& b) {
        const Expr x = sq(b.input(0));
        return sqrt(x + sq(b.input(1)) - 1.0);
    });
    const CartesianSurfaceFacts f = facts(make(bell, ask(CARTESIAN_SURFACE_HEIGHT, 2.0, 50)));
    CHECK(f.unresolved_points == 0 && f.points_beyond_edge > 0 && f.points_beyond_edge < f.test_points / 100 && f.largest_deviation > 0.0);

    // ln x goes down to the lower side of the box, wherever the nodes lie.
    const OwnedTape logarithm([](TapeBuilder& b) { return b.op(OP_LN, b.input(0)); });
    for (const uint32_t n : {20U, 21U}) {
        CartesianSurfaceRequest r = ask(CARTESIAN_SURFACE_HEIGHT, 2.0, n);
        const CartesianSurfaceFacts g = facts(make(logarithm, r));
        CHECK(g.low[2] == -2.0 && g.jump_triangles == 0 && g.components == 1);
        CHECK_NEAR(g.low[0], std::exp(-2.0), 0.02);
    }

    // sin(x)/x has no value at 0 only. The gap is far smaller than a cell.
    const OwnedTape sinc([](TapeBuilder& b) {
        const Expr x = b.input(0);
        return sin(x) / x;
    });
    const CartesianSurfaceFacts g = facts(make(sinc, ask(CARTESIAN_SURFACE_HEIGHT, 2.0, 20)));
    CHECK(g.undefined_samples == 21 && g.degenerate_triangles == 0 && g.components == 2 && g.largest_deviation < 5e-3);
    CHECK_NEAR(g.high[2], 1.0, 1e-6);
}

/// What the interface says about missing parts: these surfaces are larger than a cell, and nothing of them is found.
void test_missed_surfaces() {
    const auto radius2 = [](TapeBuilder& b) {
        const Expr xy = sq(b.input(0)) + sq(b.input(1));
        return xy + sq(b.input(2));
    };
    const OwnedTape twice([&](TapeBuilder& b) { return sq(radius2(b) - 9.0); });
    CHECK(facts(make(twice, ask(CARTESIAN_SURFACE_IMPLICIT, 5.0, 72))).triangles == 0);
    const OwnedTape sheets([](TapeBuilder& b) { return sq(b.input(2) - 0.3) - 1e-4; });
    CHECK(facts(make(sheets, ask(CARTESIAN_SURFACE_IMPLICIT, 5.0, 72))).triangles == 0);
}

void test_sections() {
    const Surface s = make(sphere(), ask(CARTESIAN_SURFACE_IMPLICIT, 1.27, 60));
    for (const std::array<double, 3>& normal : {std::array{0.0, 0.0, 1.0}, {0.0, 0.0, -2.0}, {1.0, -2.0, 0.5}}) {
        const double size = std::sqrt(normal[0] * normal[0] + normal[1] * normal[1] + normal[2] * normal[2]);
        CartesianCutFacts f{};
        CHECK(cartesian_surface_cut(s.get(), normal.data(), 0.3 * size, nullptr, 0, &f) == CARTESIAN_SURFACE_OK);
        std::vector<float> segments(6 * f.segments);
        CHECK(cartesian_surface_cut(s.get(), normal.data(), 0.3 * size, segments.data(), segments.size(), &f) == CARTESIAN_SURFACE_OK);
        CHECK(cartesian_surface_cut(s.get(), normal.data(), 0.3 * size, segments.data(), segments.size() - 1, &f) == CARTESIAN_SURFACE_INVALID_ARGUMENT);
        CHECK_NEAR(f.length / (2.0 * kPi * std::sqrt(0.91)), 1.0, 1e-3);
        CHECK_NEAR(f.area / (kPi * 0.91), 1.0, 2e-3); // positive: the inner side lies on the left
        // Every end is the start of another segment.
        std::map<std::array<float, 3>, int> ends;
        for (size_t i = 0; i < segments.size(); i += 6) {
            ++ends[{segments[i], segments[i + 1], segments[i + 2]}];
            --ends[{segments[i + 3], segments[i + 4], segments[i + 5]}];
        }
        bool closed = true;
        for (const auto& [point, balance] : ends) closed = closed && balance == 0;
        CHECK(closed && !ends.empty());
    }
    CartesianCutFacts f{};
    const std::array<double, 3> up = {0.0, 0.0, 1.0};
    CHECK(cartesian_surface_cut(s.get(), up.data(), 1.2, nullptr, 0, &f) == CARTESIAN_SURFACE_OK && f.segments == 0 && f.length == 0.0);
    const std::array<double, 3> zero = {0.0, 0.0, 0.0};
    const std::array<double, 3> bad = {0.0, kInf, 1.0};
    CHECK(cartesian_surface_cut(s.get(), zero.data(), 0.0, nullptr, 0, &f) == CARTESIAN_SURFACE_INVALID_ARGUMENT);
    CHECK(cartesian_surface_cut(s.get(), bad.data(), 0.0, nullptr, 0, &f) == CARTESIAN_SURFACE_INVALID_ARGUMENT);
    CHECK(cartesian_surface_cut(s.get(), up.data(), kInf, nullptr, 0, &f) == CARTESIAN_SURFACE_INVALID_ARGUMENT);

    // A plane that contains the lid of a closed mesh: a unit tetrahedron, wound outwards.
    ImplicitMesh3D m;
    m.vertices = {{0, 0, 0}, {1, 0, 0}, {0, 1, 0}, {0, 0, -1}};
    m.triangles = {{0, 1, 2}, {0, 3, 1}, {1, 3, 2}, {2, 3, 0}};
    CHECK(m.analyze().closed_and_oriented() && m.signed_volume() > 0.0);
    const MeshCut lid = cut_mesh(m, {0, 0, 1}, 0.0);
    CHECK(lid.coplanar == 1 && lid.segments.size() == 3);
    CHECK_NEAR(lid.area, 0.5, 1e-15);
    CHECK_NEAR(cut_mesh(m, {0, 0, 1}, -0.5).area, 0.125, 1e-15);
}

void test_limits_and_cancelling() {
    const CartesianTapeView f = sphere();
    CartesianSurface* s = nullptr;
    CartesianSurfaceError error{};
    CartesianSurfaceRequest r = ask(CARTESIAN_SURFACE_IMPLICIT, 1.27, 40);
    int32_t finished = 0;

    // Refused before anything is reserved, with the number of bytes.
    r.memory_limit = 100000;
    CHECK(cartesian_surface_create(&f, &r, &s, &error) == CARTESIAN_SURFACE_TOO_LARGE && s == nullptr);
    CHECK(error.bytes == cartesian_surface_memory(&r) && error.bytes > 41.0 * 41.0 * 41.0 * 8.0);
    r.memory_limit = static_cast<uint64_t>(cartesian_surface_memory(&r)) + 1000; // enough for the samples, not for the mesh
    CHECK(cartesian_surface_create(&f, &r, &s, &error) == CARTESIAN_SURFACE_OK);
    for (int again = 0; again < 2; ++again) {
        CHECK(cartesian_surface_run(s, UINT64_MAX, &finished, &error) == CARTESIAN_SURFACE_TOO_LARGE && finished == 0);
        CHECK(error.bytes > static_cast<double>(r.memory_limit) && error.status == CARTESIAN_SURFACE_TOO_LARGE);
    }
    r.memory_limit = static_cast<uint64_t>(error.bytes) + 1;
    cartesian_surface_destroy(s);
    CHECK(facts(make(f, r)).closed == 1);
    for (uint32_t& cells : r.cells) cells = std::numeric_limits<uint32_t>::max();
    r.memory_limit = 0;
    CHECK(cartesian_surface_create(&f, &r, &s, &error) == CARTESIAN_SURFACE_TOO_LARGE && error.bytes == kInf);
    r.form = CARTESIAN_SURFACE_HEIGHT;
    CHECK(cartesian_surface_create(&f, &r, &s, &error) == CARTESIAN_SURFACE_TOO_LARGE && error.bytes == kInf);

    // Cancelled from another thread while it runs, then continued to the same mesh.
    r = ask(CARTESIAN_SURFACE_IMPLICIT, 1.27, 150);
    const uint64_t expected = facts(make(f, r)).fingerprint;
    CHECK(cartesian_surface_create(&f, &r, &s, &error) == CARTESIAN_SURFACE_OK);
    std::atomic<int32_t> status{-1};
    std::thread worker([&] { status = cartesian_surface_run(s, UINT64_MAX, &finished, &error); });
    while (cartesian_surface_progress(s) == 0.0) std::this_thread::yield();
    cartesian_surface_cancel(s);
    worker.join();
    CHECK(status == CARTESIAN_SURFACE_CANCELLED && finished == 0 && cartesian_surface_progress(s) < 1.0);
    CartesianSurfaceFacts out{};
    float number = 0.0F;
    CHECK(cartesian_surface_facts(s, &out) == CARTESIAN_SURFACE_NOT_FINISHED);
    CHECK(cartesian_surface_positions(s, &number, 1) == CARTESIAN_SURFACE_NOT_FINISHED);
    while (finished == 0) CHECK(cartesian_surface_run(s, 5000, &finished, &error) == CARTESIAN_SURFACE_OK);
    CHECK(cartesian_surface_facts(s, &out) == CARTESIAN_SURFACE_OK && out.fingerprint == expected);
    cartesian_surface_destroy(s);
}

void test_malformed_input() {
    const CartesianTapeView f = sphere();
    CartesianSurface* s = nullptr;
    CartesianSurfaceError error{};
    const auto refused = [&](const CartesianTapeView* tape, const CartesianSurfaceRequest& r) {
        s = nullptr;
        const int32_t status = cartesian_surface_create(tape, &r, &s, &error);
        return status == CARTESIAN_SURFACE_INVALID_ARGUMENT && s == nullptr && error.message[0] != '\0';
    };
    const CartesianSurfaceRequest good = ask(CARTESIAN_SURFACE_IMPLICIT, 1.0, 8);
    CHECK(refused(nullptr, good));
    CHECK(cartesian_surface_create(&f, nullptr, &s, &error) == CARTESIAN_SURFACE_INVALID_ARGUMENT);
    CHECK(cartesian_surface_create(&f, &good, nullptr, nullptr) == CARTESIAN_SURFACE_INVALID_ARGUMENT);
    for (const double bad : {kInf, -kInf, std::nan(""), 1.0, 2.0}) {
        for (const int32_t form : {CARTESIAN_SURFACE_IMPLICIT, CARTESIAN_SURFACE_HEIGHT}) {
            const OwnedTape flat([](TapeBuilder& b) { return b.input(0); });
            const CartesianTapeView view = flat;
            for (size_t d = 0; d < 3; ++d) {
                CartesianSurfaceRequest r = good;
                r.form = form;
                r.low[d] = bad;
                CHECK(refused(&view, r));
            }
            CartesianSurfaceRequest wide = good;
            wide.form = form;
            wide.low[0] = -1.7e308;
            wide.high[0] = 1.7e308;
            CHECK(refused(&view, wide));
            wide = good;
            wide.form = form;
            wide.cells[1] = 0;
            CHECK(refused(&view, wide));
        }
    }
    CartesianSurfaceRequest r = good;
    r.form = 7;
    CHECK(refused(&f, r));
    r = good;
    r.form = CARTESIAN_SURFACE_HEIGHT; // the tape reads z, which a height does not have
    CHECK(refused(&f, r));
    r = good;
    r.reserved = 1;
    CHECK(refused(&f, r));
    CartesianTapeView broken = f;
    broken.num_instrs = 0;
    CHECK(refused(&broken, good));
    broken = f;
    broken.num_regs = 2;
    CHECK(refused(&broken, good));
    broken = f;
    broken.instrs = nullptr;
    CHECK(refused(&broken, good));

    int32_t finished = 5;
    float number = 0.0F;
    uint32_t index = 0;
    double value = 0.0;
    CartesianCutFacts cut{};
    CHECK(cartesian_surface_run(nullptr, 1, &finished, nullptr) == CARTESIAN_SURFACE_INVALID_ARGUMENT && finished == 0);
    CHECK(cartesian_surface_facts(nullptr, nullptr) == CARTESIAN_SURFACE_INVALID_ARGUMENT);
    CHECK(cartesian_surface_positions(nullptr, &number, 1) == CARTESIAN_SURFACE_INVALID_ARGUMENT);
    CHECK(cartesian_surface_normals(nullptr, &number, 1) == CARTESIAN_SURFACE_INVALID_ARGUMENT);
    CHECK(cartesian_surface_triangles(nullptr, &index, 1) == CARTESIAN_SURFACE_INVALID_ARGUMENT);
    CHECK(cartesian_surface_vertices(nullptr, &value, 1) == CARTESIAN_SURFACE_INVALID_ARGUMENT);
    CHECK(cartesian_surface_cut(nullptr, &value, 0.0, nullptr, 0, &cut) == CARTESIAN_SURFACE_INVALID_ARGUMENT);
    CHECK(std::isnan(cartesian_surface_memory(nullptr)) && std::isnan(cartesian_surface_progress(nullptr)));
    cartesian_surface_cancel(nullptr);
    cartesian_surface_destroy(nullptr);
    const Surface whole = make(f, good);
    CHECK(cartesian_surface_positions(whole.get(), &number, 1) == CARTESIAN_SURFACE_INVALID_ARGUMENT);
    CHECK(cartesian_surface_positions(whole.get(), nullptr, 1U << 30) == CARTESIAN_SURFACE_INVALID_ARGUMENT);
}

void test_shares_of_the_box() {
    // Far from the origin, single precision could not tell the vertices apart; as shares of the box it can.
    const OwnedTape far([](TapeBuilder& b) {
        const Expr xy = sq(b.input(0) - 1e6) + sq(b.input(1) - 1e6);
        return xy + sq(b.input(2)) - 1e-6;
    });
    CartesianSurfaceRequest r = ask(CARTESIAN_SURFACE_IMPLICIT, 0.0013, 20);
    for (size_t d = 0; d < 2; ++d) {
        r.low[d] += 1e6;
        r.high[d] += 1e6;
    }
    const Surface s = make(far, r);
    const CartesianSurfaceFacts f = facts(s);
    CHECK(f.closed == 1);
    CHECK_NEAR(f.volume / (4.0 * kPi / 3.0 * 1e-9), 1.0, 0.03);
    CartesianCutFacts cut{};
    const std::array<double, 3> along_x = {1.0, 0.0, 0.0};
    CHECK(cartesian_surface_cut(s.get(), along_x.data(), 1e6, nullptr, 0, &cut) == CARTESIAN_SURFACE_OK);
    CHECK_NEAR(cut.area / (kPi * 1e-6), 1.0, 0.03);
    std::vector<float> p(3 * f.vertices);
    CHECK(cartesian_surface_positions(s.get(), p.data(), p.size()) == CARTESIAN_SURFACE_OK);
    for (size_t i = 0; i < p.size(); i += 3) {
        const auto at = [&](size_t d) { return (static_cast<double>(p[i + d]) - 0.5) * 0.0026; };
        CHECK_NEAR(std::sqrt(at(0) * at(0) + at(1) * at(1) + at(2) * at(2)), 1e-3, 1e-5);
    }
}

} // namespace

int main() {
    test_closed_shapes();
    test_measured_distance();
    test_planes_and_saddles();
    test_height_in_the_box();
    test_poles_and_gaps();
    test_edge_of_the_domain();
    test_missed_surfaces();
    test_sections();
    test_limits_and_cancelling();
    test_malformed_input();
    test_shares_of_the_box();
    return finish("applicate surface");
}
