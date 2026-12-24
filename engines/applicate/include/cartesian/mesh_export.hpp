#pragma once

#include "cartesian/tape_vm.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <fstream>
#include <iomanip>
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
    int edge_refine_iters = 4; // Safeguarded bisection/secant root refinement along active edges
};

/// Watertight indexed 3D triangle mesh with analytical outward normals (via forward-mode AD).
struct ImplicitMesh3D {
    std::vector<Vec3> vertices;
    std::vector<Vec3> normals; // Unit outward normal n = grad(F) / ||grad(F)|| per vertex
    std::vector<Triangle> triangles;

    [[nodiscard]] double surface_area() const noexcept {
        double area = 0.0;
        for (const auto& tri : triangles) {
            const Vec3& a = vertices[tri.i0];
            const Vec3& b = vertices[tri.i1];
            const Vec3& c = vertices[tri.i2];
            const double ux = b.x - a.x;
            const double uy = b.y - a.y;
            const double uz = b.z - a.z;
            const double vx = c.x - a.x;
            const double vy = c.y - a.y;
            const double vz = c.z - a.z;
            const double cx = uy * vz - uz * vy;
            const double cy = uz * vx - ux * vz;
            const double cz = ux * vy - uy * vx;
            area += 0.5 * std::sqrt(cx * cx + cy * cy + cz * cz);
        }
        return area;
    }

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
        oss << std::setprecision(9);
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
        oss << std::setprecision(9);
        oss << "solid " << solid_name << "\n";
        for (const auto& t : triangles) {
            const Vec3& a = vertices[t.i0];
            const Vec3& b = vertices[t.i1];
            const Vec3& c = vertices[t.i2];
            const double ux = b.x - a.x;
            const double uy = b.y - a.y;
            const double uz = b.z - a.z;
            const double vx = c.x - a.x;
            const double vy = c.y - a.y;
            const double vz = c.z - a.z;
            double nx = uy * vz - uz * vy;
            double ny = uz * vx - ux * vz;
            double nz = ux * vy - uy * vx;
            const double nlen = std::sqrt(nx * nx + ny * ny + nz * nz);
            if (nlen > 1e-15) {
                nx /= nlen;
                ny /= nlen;
                nz /= nlen;
            }
            oss << "  facet normal " << nx << " " << ny << " " << nz << "\n";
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
    }

    void write_ascii_stl(const std::string& path, const std::string& solid_name = "cartesian_surface") const {
        std::ofstream out(path, std::ios::trunc);
        if (!out) {
            throw std::runtime_error("Failed to open .stl file for writing: " + path);
        }
        out << to_ascii_stl(solid_name);
    }
};

namespace detail {

inline Vec3 compute_analytical_normal(const CartesianTapeView& tape, const Vec3& p) noexcept {
    const double in[3] = {p.x, p.y, p.z};
    const double gx = eval_dual(tape, in, 0).der;
    const double gy = eval_dual(tape, in, 1).der;
    const double gz = eval_dual(tape, in, 2).der;
    const double len = std::sqrt(gx * gx + gy * gy + gz * gz);
    if (len > 1e-14 && std::isfinite(len)) {
        return Vec3{gx / len, gy / len, gz / len};
    }
    return Vec3{0.0, 0.0, 1.0};
}

inline uint64_t canonical_edge_key(uint32_t a, uint32_t b) noexcept {
    const uint32_t lo = (a < b) ? a : b;
    const uint32_t hi = (a < b) ? b : a;
    return (static_cast<uint64_t>(lo) << 32) | static_cast<uint64_t>(hi);
}

} // namespace detail

/// Topologically unambiguous 3D Marching Tetrahedra isosurface extractor over zero-copy
/// `CartesianTapeView` (`F(x, y, z) = isovalue`) using a conforming 6-tetrahedra Kuhn
/// decomposition, shared-edge vertex welding, optional safeguarded edge-root refinement,
/// and exact analytical outward normals via `cartesian::applicate::eval_dual`.
[[nodiscard]] inline ImplicitMesh3D extract_marching_tetrahedra(
    const CartesianTapeView& tape,
    const MeshExtractConfig& cfg) {
    if (cfg.nx < 2 || cfg.ny < 2 || cfg.nz < 2) {
        throw std::invalid_argument("extract_marching_tetrahedra requires nx, ny, nz >= 2");
    }
    if (!(cfg.x_max > cfg.x_min) || !(cfg.y_max > cfg.y_min) || !(cfg.z_max > cfg.z_min)) {
        throw std::invalid_argument("extract_marching_tetrahedra requires non-empty 3D bounding box");
    }

    const size_t gx = cfg.nx + 1;
    const size_t gy = cfg.ny + 1;
    const size_t gz = cfg.nz + 1;
    const double dx = (cfg.x_max - cfg.x_min) / static_cast<double>(cfg.nx);
    const double dy = (cfg.y_max - cfg.y_min) / static_cast<double>(cfg.ny);
    const double dz = (cfg.z_max - cfg.z_min) / static_cast<double>(cfg.nz);

    auto grid_idx = [&](size_t i, size_t j, size_t k) noexcept -> uint32_t {
        return static_cast<uint32_t>((k * gy + j) * gx + i);
    };

    auto grid_pos = [&](size_t i, size_t j, size_t k) noexcept -> Vec3 {
        return Vec3{
            cfg.x_min + static_cast<double>(i) * dx,
            cfg.y_min + static_cast<double>(j) * dy,
            cfg.z_min + static_cast<double>(k) * dz,
        };
    };

    // Sample scalar field F(x, y, z) - isovalue once at all (nx+1)*(ny+1)*(nz+1) grid corners
    std::vector<double> field(gx * gy * gz, 0.0);
    for (size_t k = 0; k < gz; ++k) {
        const double z = cfg.z_min + static_cast<double>(k) * dz;
        for (size_t j = 0; j < gy; ++j) {
            const double y = cfg.y_min + static_cast<double>(j) * dy;
            for (size_t i = 0; i < gx; ++i) {
                const double x = cfg.x_min + static_cast<double>(i) * dx;
                const double in[3] = {x, y, z};
                field[grid_idx(i, j, k)] = eval_scalar(tape, in) - cfg.isovalue;
            }
        }
    }

    ImplicitMesh3D mesh;
    std::unordered_map<uint64_t, uint32_t> edge_vertex_cache;

    auto get_or_create_edge_vertex = [&](uint32_t id_a, Vec3 pa, double fa,
                                         uint32_t id_b, Vec3 pb, double fb) -> uint32_t {
        const uint64_t key = detail::canonical_edge_key(id_a, id_b);
        const auto it = edge_vertex_cache.find(key);
        if (it != edge_vertex_cache.end()) {
            return it->second;
        }

        // Canonicalize endpoint order so root refinement is 100% deterministic regardless of tet orientation
        if (id_b < id_a) {
            std::swap(pa, pb);
            std::swap(fa, fb);
        }

        double t = 0.5;
        if (std::abs(fa) <= 1e-14) {
            t = 0.0;
        } else if (std::abs(fb) <= 1e-14) {
            t = 1.0;
        } else {
            double lo = 0.0;
            double hi = 1.0;
            double flo = fa;
            double fhi = fb;
            double wlo = flo; // Illinois-weighted endpoint values
            double whi = fhi;

            t = std::clamp(-wlo / (whi - wlo), 0.0, 1.0);
            int last_side = 0;

            for (int iter = 0; iter < cfg.edge_refine_iters; ++iter) {
                const double mx = pa.x + t * (pb.x - pa.x);
                const double my = pa.y + t * (pb.y - pa.y);
                const double mz = pa.z + t * (pb.z - pa.z);
                const double in[3] = {mx, my, mz};
                const double fm = eval_scalar(tape, in) - cfg.isovalue;
                if (std::abs(fm) < 1e-12) {
                    break;
                }
                if ((flo < 0.0 && fm < 0.0) || (flo > 0.0 && fm > 0.0)) {
                    lo = t;
                    flo = fm;
                    wlo = fm;
                    if (last_side == -1) {
                        whi *= 0.5;
                    }
                    last_side = -1;
                } else {
                    hi = t;
                    fhi = fm;
                    whi = fm;
                    if (last_side == 1) {
                        wlo *= 0.5;
                    }
                    last_side = 1;
                }
                const double d = whi - wlo;
                if (std::abs(d) > 1e-15) {
                    t = std::clamp(lo - wlo * (hi - lo) / d, lo, hi);
                } else {
                    t = 0.5 * (lo + hi);
                }
            }
        }

        const Vec3 pos{
            pa.x + t * (pb.x - pa.x),
            pa.y + t * (pb.y - pa.y),
            pa.z + t * (pb.z - pa.z),
        };
        const Vec3 normal = detail::compute_analytical_normal(tape, pos);

        const uint32_t new_id = static_cast<uint32_t>(mesh.vertices.size());
        mesh.vertices.push_back(pos);
        mesh.normals.push_back(normal);
        edge_vertex_cache.emplace(key, new_id);
        return new_id;
    };

    auto emit_oriented_triangle = [&](uint32_t i0, uint32_t i1, uint32_t i2) {
        if (i0 == i1 || i1 == i2 || i2 == i0) {
            return;
        }
        const Vec3& a = mesh.vertices[i0];
        const Vec3& b = mesh.vertices[i1];
        const Vec3& c = mesh.vertices[i2];
        const double ux = b.x - a.x;
        const double uy = b.y - a.y;
        const double uz = b.z - a.z;
        const double vx = c.x - a.x;
        const double vy = c.y - a.y;
        const double vz = c.z - a.z;
        const double gx_c = uy * vz - uz * vy;
        const double gy_c = uz * vx - ux * vz;
        const double gz_c = ux * vy - uy * vx;

        const Vec3& n0 = mesh.normals[i0];
        const Vec3& n1 = mesh.normals[i1];
        const Vec3& n2 = mesh.normals[i2];
        const double nx_avg = n0.x + n1.x + n2.x;
        const double ny_avg = n0.y + n1.y + n2.y;
        const double nz_avg = n0.z + n1.z + n2.z;

        const double dot = gx_c * nx_avg + gy_c * ny_avg + gz_c * nz_avg;
        if (dot < 0.0) {
            std::swap(i1, i2);
        }
        mesh.triangles.push_back(Triangle{i0, i1, i2});
    };

    // Conforming 6-tetrahedra Kuhn triangulation of each grid cube (all share diagonal v0 -> v7)
    // Corner numbering: idx = (dx_bit) | (dy_bit << 1) | (dz_bit << 2)
    static constexpr std::array<std::array<int, 4>, 6> kKuhnTets = {{
        {{0, 1, 3, 7}},
        {{0, 5, 1, 7}},
        {{0, 2, 6, 7}},
        {{0, 3, 2, 7}},
        {{0, 4, 5, 7}},
        {{0, 6, 4, 7}},
    }};

    for (size_t k = 0; k < cfg.nz; ++k) {
        for (size_t j = 0; j < cfg.ny; ++j) {
            for (size_t i = 0; i < cfg.nx; ++i) {
                const std::array<uint32_t, 8> cid = {
                    grid_idx(i,     j,     k),
                    grid_idx(i + 1, j,     k),
                    grid_idx(i,     j + 1, k),
                    grid_idx(i + 1, j + 1, k),
                    grid_idx(i,     j,     k + 1),
                    grid_idx(i + 1, j,     k + 1),
                    grid_idx(i,     j + 1, k + 1),
                    grid_idx(i + 1, j + 1, k + 1),
                };

                // Quick cell-level early rejection if all 8 corners share the same sign
                const bool first_neg = (field[cid[0]] < 0.0);
                bool has_crossing = false;
                for (int c = 1; c < 8; ++c) {
                    if ((field[cid[c]] < 0.0) != first_neg) {
                        has_crossing = true;
                        break;
                    }
                }
                if (!has_crossing) {
                    continue;
                }

                const std::array<Vec3, 8> cpos = {
                    grid_pos(i,     j,     k),
                    grid_pos(i + 1, j,     k),
                    grid_pos(i,     j + 1, k),
                    grid_pos(i + 1, j + 1, k),
                    grid_pos(i,     j,     k + 1),
                    grid_pos(i + 1, j,     k + 1),
                    grid_pos(i,     j + 1, k + 1),
                    grid_pos(i + 1, j + 1, k + 1),
                };

                for (const auto& tet : kKuhnTets) {
                    int inside[4];
                    int outside[4];
                    int n_in = 0;
                    int n_out = 0;
                    for (int v = 0; v < 4; ++v) {
                        const int corner = tet[v];
                        if (field[cid[corner]] < 0.0) {
                            inside[n_in++] = corner;
                        } else {
                            outside[n_out++] = corner;
                        }
                    }

                    if (n_in == 0 || n_in == 4) {
                        continue;
                    }

                    auto edge_v = [&](int c_a, int c_b) -> uint32_t {
                        return get_or_create_edge_vertex(
                            cid[c_a], cpos[c_a], field[cid[c_a]],
                            cid[c_b], cpos[c_b], field[cid[c_b]]);
                    };

                    if (n_in == 1) {
                        const uint32_t v0 = edge_v(inside[0], outside[0]);
                        const uint32_t v1 = edge_v(inside[0], outside[1]);
                        const uint32_t v2 = edge_v(inside[0], outside[2]);
                        emit_oriented_triangle(v0, v1, v2);
                    } else if (n_in == 3) {
                        const uint32_t v0 = edge_v(outside[0], inside[0]);
                        const uint32_t v1 = edge_v(outside[0], inside[1]);
                        const uint32_t v2 = edge_v(outside[0], inside[2]);
                        emit_oriented_triangle(v0, v1, v2);
                    } else {
                        // n_in == 2, n_out == 2 -> cyclic quad split into 2 triangles
                        const uint32_t q0 = edge_v(inside[0], outside[0]);
                        const uint32_t q1 = edge_v(inside[0], outside[1]);
                        const uint32_t q2 = edge_v(inside[1], outside[1]);
                        const uint32_t q3 = edge_v(inside[1], outside[0]);
                        emit_oriented_triangle(q0, q1, q2);
                        emit_oriented_triangle(q0, q2, q3);
                    }
                }
            }
        }
    }

    return mesh;
}

} // namespace cartesian::applicate
