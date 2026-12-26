// Marching tetrahedra: topology and orientation, in particular when the surface passes through grid nodes.

#include "cartesian/mesh_export.hpp"
#include "tape_builder.hpp"
#include "test_support.hpp"

#include <numbers>
#include <set>
#include <tuple>

using namespace cartesian::applicate;
using namespace cartesian::applicate::testing;

namespace {

constexpr double kPi = std::numbers::pi;

const OwnedTape& sphere() {
    static const OwnedTape t([](TapeBuilder& b) {
        const Expr xy = sq(b.input(0)) + sq(b.input(1));
        return xy + sq(b.input(2)) - 1.0;
    });
    return t;
}
MeshExtractConfig box(double half, size_t n) {
    return {.x_min = -half, .x_max = half, .y_min = -half, .y_max = half, .z_min = -half, .z_max = half, .nx = n, .ny = n, .nz = n};
}
size_t distinct_positions(const ImplicitMesh3D& m) {
    std::set<std::tuple<double, double, double>> s;
    for (const Vec3& v : m.vertices) s.insert({v.x, v.y, v.z});
    return s.size();
}
void print(const char* name, const ImplicitMesh3D& m, const MeshTopology& t) {
    std::cout << "  " << name << ": V=" << m.vertices.size() << " F=" << m.triangles.size() << " chi=" << t.euler_characteristic
              << " boundary=" << t.boundary_edges << " non-manifold=" << t.nonmanifold_edges
              << " misoriented=" << t.misoriented_edges << " degenerate=" << t.degenerate_triangles << "\n";
}
/// Every face normal points to the side where F is larger.
bool outward(const CartesianTapeView& f, const ImplicitMesh3D& m) {
    for (const Triangle& t : m.triangles) {
        const Vec3 n = m.area_vector(t);
        const Vec3& a = m.vertices[t.i0];
        const Vec3& b = m.vertices[t.i1];
        const Vec3& c = m.vertices[t.i2];
        const double in[3] = {(a.x + b.x + c.x) / 3.0, (a.y + b.y + c.y) / 3.0, (a.z + b.z + c.z) / 3.0};
        const double slope = eval_dual(f, in, 0).der * n.x + eval_dual(f, in, 1).der * n.y + eval_dual(f, in, 2).der * n.z;
        if (!(slope > 0.0)) return false;
    }
    return true;
}

void test_sphere_through_nodes() {
    // The default box [-2, 2]^3 at 32^3 puts (+-1, 0, 0) and others exactly on grid nodes.
    for (const size_t n : {size_t{32}, size_t{40}, size_t{16}, size_t{37}}) {
        const ImplicitMesh3D m = extract_marching_tetrahedra(sphere(), n == 32 ? MeshExtractConfig{} : box(2.0, n));
        const MeshTopology t = m.analyze();
        print(("unit sphere, box [-2,2]^3, n=" + std::to_string(n)).c_str(), m, t);
        CHECK(t.closed_and_oriented());
        CHECK(t.euler_characteristic == 2);
        CHECK(distinct_positions(m) == m.vertices.size());
        CHECK(m.skipped_nonfinite_tets == 0);
        CHECK(outward(sphere(), m));
        CHECK_NEAR(m.surface_area() / (4.0 * kPi), 1.0, 0.015);
        CHECK_NEAR(m.signed_volume() / (4.0 * kPi / 3.0), 1.0, 0.03);
        for (size_t i = 0; i < m.vertices.size(); ++i) {
            const Vec3& v = m.vertices[i];
            const Vec3& u = m.normals[i];
            CHECK_NEAR(v.x * v.x + v.y * v.y + v.z * v.z, 1.0, 1e-3);
            CHECK(v.x * u.x + v.y * u.y + v.z * u.z > 0.999);
        }
        const std::string stl = m.to_ascii_stl();
        CHECK(stl.find("facet normal 0 0 0") == std::string::npos);
        CHECK(stl.find("nan") == std::string::npos);
    }
}

void test_node_aligned_solids() {
    // Max-norm cube: whole faces lie in grid planes.
    const OwnedTape cube([](TapeBuilder& b) {
        const Expr xy = max(abs(b.input(0)), abs(b.input(1)));
        return max(xy, abs(b.input(2))) - 1.0;
    });
    const ImplicitMesh3D m = extract_marching_tetrahedra(cube, MeshExtractConfig{});
    const MeshTopology t = m.analyze();
    print("max-norm cube, default box", m, t);
    CHECK(t.closed_and_oriented() && t.euler_characteristic == 2);
    CHECK_NEAR(m.signed_volume(), 8.0, 0.1);
    // Tetrahedra chamfer the twelve cube edges, which removes about 0.9 of the area 24 at this resolution.
    CHECK_NEAR(m.surface_area(), 24.0, 1.2);

    // Octahedron |x|+|y|+|z| = 1: faces cut through nodes diagonally.
    const OwnedTape octahedron([](TapeBuilder& b) {
        const Expr xy = abs(b.input(0)) + abs(b.input(1));
        return xy + abs(b.input(2)) - 1.0;
    });
    const ImplicitMesh3D o = extract_marching_tetrahedra(octahedron, MeshExtractConfig{});
    CHECK(o.analyze().closed_and_oriented() && o.analyze().euler_characteristic == 2);
    CHECK_NEAR(o.signed_volume(), 4.0 / 3.0, 0.02);

    // Torus with its tube centre and extreme points on nodes: genus 1.
    const OwnedTape torus([](TapeBuilder& b) {
        const Expr rho = sqrt(sq(b.input(0)) + sq(b.input(1)));
        return sq(rho - 1.0) + sq(b.input(2)) - 0.25;
    });
    const ImplicitMesh3D r = extract_marching_tetrahedra(torus, MeshExtractConfig{});
    const MeshTopology rt = r.analyze();
    print("torus R=1 r=0.5, default box", r, rt);
    CHECK(rt.closed_and_oriented() && rt.euler_characteristic == 0);
    CHECK_NEAR(r.signed_volume(), 2.0 * kPi * kPi * 0.25, 0.1);

    // Two spheres touching at the origin, a grid node. The sign pattern decides the topology; whichever way
    // it goes, the mesh stays a closed oriented manifold instead of pinching.
    const OwnedTape kissing([](TapeBuilder& b) {
        const Expr yz = sq(b.input(1)) + sq(b.input(2));
        const Expr left = sq(b.input(0) + 0.5) + yz;
        const Expr right = sq(b.input(0) - 0.5) + yz;
        return min(left, right) - 0.25;
    });
    CHECK(extract_marching_tetrahedra(kissing, box(2.0, 32)).analyze().closed_and_oriented());
}

void test_open_and_undefined() {
    // A sphere cut by the box is open, and says so.
    const ImplicitMesh3D clipped = extract_marching_tetrahedra(sphere(), box(0.8, 24));
    const MeshTopology t = clipped.analyze();
    CHECK(t.boundary_edges > 0 && !t.closed_and_oriented());
    CHECK(t.nonmanifold_edges == 0 && t.misoriented_edges == 0 && t.degenerate_triangles == 0);

    // x^2 + y^2 + sqrt(z) = 1/2 is undefined for z < 0: no NaN may reach the mesh.
    const OwnedTape root([](TapeBuilder& b) {
        const Expr xy = sq(b.input(0)) + sq(b.input(1));
        return xy + sqrt(b.input(2)) - 0.5;
    });
    const ImplicitMesh3D m = extract_marching_tetrahedra(root, MeshExtractConfig{});
    CHECK(!m.triangles.empty());
    CHECK(m.skipped_nonfinite_tets > 0);
    for (size_t i = 0; i < m.vertices.size(); ++i) {
        CHECK(std::isfinite(m.vertices[i].x + m.vertices[i].y + m.vertices[i].z));
        CHECK(std::isfinite(m.normals[i].x + m.normals[i].y + m.normals[i].z));
        CHECK(m.vertices[i].z >= 0.0);
    }
    CHECK(m.analyze().misoriented_edges == 0 && m.analyze().degenerate_triangles == 0);

    // Vanishing gradient on the surface: F = (|p|^2 - 1)^3 falls back to face normals.
    const OwnedTape cubed([](TapeBuilder& b) {
        const Expr xy = sq(b.input(0)) + sq(b.input(1));
        const Expr g = xy + sq(b.input(2)) - 1.0;
        return g * sq(g);
    });
    const ImplicitMesh3D c = extract_marching_tetrahedra(cubed, MeshExtractConfig{});
    CHECK(c.analyze().closed_and_oriented());
    for (size_t i = 0; i < c.vertices.size(); ++i) {
        CHECK(c.vertices[i].x * c.normals[i].x + c.vertices[i].y * c.normals[i].y + c.vertices[i].z * c.normals[i].z > 0.9);
    }
}

void test_scaling_and_shape() {
    // Multiplying F by a constant changes neither the surface nor the accuracy of the edge roots.
    const OwnedTape tiny([](TapeBuilder& b) {
        const Expr xy = sq(b.input(0)) + sq(b.input(1));
        return 1e-14 * (xy + sq(b.input(2)) - 1.0);
    });
    const ImplicitMesh3D a = extract_marching_tetrahedra(sphere(), box(1.5, 20));
    const ImplicitMesh3D b = extract_marching_tetrahedra(tiny, box(1.5, 20));
    CHECK(a.vertices.size() == b.vertices.size());
    double worst = 0.0;
    double off_sphere = 0.0;
    for (size_t i = 0; i < a.vertices.size() && i < b.vertices.size(); ++i) {
        const Vec3& v = b.vertices[i];
        worst = std::max({worst, std::abs(a.vertices[i].x - v.x), std::abs(a.vertices[i].y - v.y), std::abs(a.vertices[i].z - v.z)});
        off_sphere = std::max(off_sphere, std::abs(std::sqrt(v.x * v.x + v.y * v.y + v.z * v.z) - 1.0));
    }
    CHECK(worst < 1e-9);
    CHECK(off_sphere < 1e-6);

    // A box with unequal bounds and cell counts, and a surface through F = isovalue != 0.
    const OwnedTape ellipsoid([](TapeBuilder& t) {
        const Expr xy = sq(t.input(0)) + 4.0 * sq(t.input(1));
        return xy + 0.25 * sq(t.input(2));
    });
    const MeshExtractConfig cfg{.x_min = -1.25, .x_max = 1.5, .y_min = -0.75, .y_max = 0.625, .z_min = -2.5, .z_max = 2.25,
                                .nx = 40, .ny = 24, .nz = 60, .isovalue = 1.0};
    const ImplicitMesh3D e = extract_marching_tetrahedra(ellipsoid, cfg);
    CHECK(e.analyze().closed_and_oriented() && e.analyze().euler_characteristic == 2);
    CHECK_NEAR(e.signed_volume(), 4.0 * kPi / 3.0, 0.03);

    // Clipped by all six faces of an unequal box, the surface ends exactly on them.
    const MeshExtractConfig cut{.x_min = -0.75, .x_max = 0.625, .y_min = -0.5, .y_max = 0.75, .z_min = -0.875, .z_max = 0.5,
                                .nx = 11, .ny = 13, .nz = 17};
    const ImplicitMesh3D c = extract_marching_tetrahedra(sphere(), cut);
    Vec3 lo{9.0, 9.0, 9.0};
    Vec3 hi{-9.0, -9.0, -9.0};
    for (const Vec3& v : c.vertices) {
        lo = {std::min(lo.x, v.x), std::min(lo.y, v.y), std::min(lo.z, v.z)};
        hi = {std::max(hi.x, v.x), std::max(hi.y, v.y), std::max(hi.z, v.z)};
    }
    CHECK_NEAR(lo.x, cut.x_min, 1e-14);
    CHECK_NEAR(hi.x, cut.x_max, 1e-14);
    CHECK_NEAR(lo.y, cut.y_min, 1e-14);
    CHECK_NEAR(hi.y, cut.y_max, 1e-14);
    CHECK_NEAR(lo.z, cut.z_min, 1e-14);
    CHECK_NEAR(hi.z, cut.z_max, 1e-14);
}

void test_arguments() {
    const auto rejects = [](const CartesianTapeView& f, const MeshExtractConfig& cfg) {
        return throws<std::invalid_argument>([&] { (void)extract_marching_tetrahedra(f, cfg); });
    };
    MeshExtractConfig cfg;
    cfg.nx = 1;
    CHECK(rejects(sphere(), cfg));
    cfg = {};
    cfg.x_max = cfg.x_min;
    CHECK(rejects(sphere(), cfg));
    cfg = {};
    cfg.nx = cfg.ny = cfg.nz = 2000; // more nodes than a 32-bit id
    CHECK(rejects(sphere(), cfg));
    cfg = {};
    cfg.min_edge_fraction = 0.0;
    CHECK(rejects(sphere(), cfg));
    const OwnedTape four_inputs([](TapeBuilder& b) { return sq(b.input(3)); });
    CHECK(rejects(four_inputs, {}));
}

} // namespace

int main() {
    test_sphere_through_nodes();
    test_node_aligned_solids();
    test_open_and_undefined();
    test_scaling_and_shape();
    test_arguments();
    return finish("applicate mesh");
}
