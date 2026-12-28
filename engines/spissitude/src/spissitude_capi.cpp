#include "cartesian/spissitude_capi.hpp"

#include "cartesian/polytope_capi.hpp"
#include "cartesian/polytope_nd.hpp"
#include "cartesian/regular_polytopes4.hpp"
#include "cartesian/spissitude.hpp"
#include "cartesian/tape_geometry.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <exception>
#include <limits>
#include <new>
#include <stdexcept>
#include <utility>

using cartesian::spissitude::PolytopeN;
using cartesian::spissitude::RegularPolytope;
using cartesian::spissitude::RegularPolytope4;

struct CartesianPolytope {
    PolytopeN body;
};

namespace {

template <class F>
int32_t polytope_call(F&& body) noexcept {
    try {
        return body() ? CARTESIAN_POLYTOPE_OK : CARTESIAN_POLYTOPE_INVALID_ARGUMENT;
    } catch (const std::length_error&) {
        return CARTESIAN_POLYTOPE_TOO_LARGE;
    } catch (const std::bad_alloc&) {
        return CARTESIAN_POLYTOPE_TOO_LARGE;
    } catch (const std::runtime_error&) {
        return CARTESIAN_POLYTOPE_AMBIGUOUS;
    } catch (const cartesian::spissitude::FaceNotStored&) {
        return CARTESIAN_POLYTOPE_FACE_NOT_STORED;
    } catch (...) {
        return CARTESIAN_POLYTOPE_INVALID_ARGUMENT;
    }
}

bool in_every_dimension(int32_t kind) { return kind >= CARTESIAN_POLYTOPE_SIMPLEX && kind <= CARTESIAN_POLYTOPE_CROSS; }
bool in_four_dimensions(int32_t kind) {
    return kind == CARTESIAN_POLYTOPE_CELL_24 || kind == CARTESIAN_POLYTOPE_CELL_120 || kind == CARTESIAN_POLYTOPE_CELL_600;
}

} // namespace

extern "C" {

CartesianVec4 cartesian_spissitude_rotate_so4(CartesianVec4 v, double angle_xy, double angle_xw, double angle_zw) {
    return cartesian::spissitude::rotate_so4(v, angle_xy, angle_xw, angle_zw);
}

CartesianVec4 cartesian_spissitude_lorentz_boost_x(CartesianVec4 spacetime_ct_xyz, double beta) {
    return cartesian::spissitude::lorentz_boost_x(spacetime_ct_xyz, beta);
}

double cartesian_spissitude_minkowski_interval_sq(CartesianVec4 spacetime_ct_xyz) {
    return cartesian::spissitude::minkowski_interval_sq(spacetime_ct_xyz);
}

int cartesian_spissitude_christoffel_tape(
    const CartesianTapeView* components,
    const double* x,
    double* out_gamma) {
    using namespace cartesian::spissitude;
    if (components == nullptr || x == nullptr || out_gamma == nullptr) {
        return 1;
    }
    try {
        std::array<CartesianTapeView, 10> tapes{};
        std::copy_n(components, tapes.size(), tapes.begin());
        const Christoffel4 gamma = christoffel(TapeMetric(tapes), Vector4<double>{x[0], x[1], x[2], x[3]});
        int status = 0;
        for (size_t m = 0; m < 4; ++m) {
            for (size_t a = 0; a < 4; ++a) {
                for (size_t b = 0; b < 4; ++b) {
                    out_gamma[16 * m + 4 * a + b] = gamma[m][a][b];
                    if (!std::isfinite(gamma[m][a][b])) {
                        status = 2;
                    }
                }
            }
        }
        return status;
    } catch (const std::exception&) {
        return 1;
    }
}

double cartesian_polytope_face_count(int32_t kind, size_t dimension, size_t k) {
    double count = std::numeric_limits<double>::quiet_NaN();
    polytope_call([&] {
        if (in_every_dimension(kind) && dimension >= 1 && k <= dimension) {
            count = cartesian::spissitude::face_counts(static_cast<RegularPolytope>(kind), dimension)[k];
        } else if (in_four_dimensions(kind) && dimension == 4 && k <= 4) {
            count = static_cast<double>(cartesian::spissitude::face_counts(static_cast<RegularPolytope4>(kind))[k]);
        }
        return true;
    });
    return count;
}

double cartesian_polytope_memory(int32_t kind, size_t dimension, size_t up_to) {
    double bytes = std::numeric_limits<double>::quiet_NaN();
    if (in_four_dimensions(kind) && dimension == 4) {
        return 1e6; // more than any of them takes, also while it is made
    }
    if (in_every_dimension(kind) && dimension >= 1) {
        bytes = std::numeric_limits<double>::infinity(); // kept if the dimension is refused
        polytope_call([&] {
            bytes = cartesian::spissitude::polytope_memory(static_cast<RegularPolytope>(kind), dimension, up_to == 0 ? dimension : up_to);
            return true;
        });
    }
    return bytes;
}

int32_t cartesian_polytope_create(int32_t kind, size_t dimension, double circumradius, size_t up_to, CartesianPolytope** out) {
    if (out == nullptr) {
        return CARTESIAN_POLYTOPE_INVALID_ARGUMENT;
    }
    *out = nullptr;
    return polytope_call([&] {
        PolytopeN body;
        if (in_four_dimensions(kind)) {
            if (dimension != 4) {
                return false;
            }
            body = cartesian::spissitude::make_regular_polytope4(static_cast<RegularPolytope4>(kind), circumradius);
            if (up_to != 0 && up_to < 4) {
                body.faces.resize(up_to + 1);
            }
        } else {
            body = cartesian::spissitude::make_regular_polytope(static_cast<RegularPolytope>(kind), dimension, circumradius, up_to);
        }
        *out = new CartesianPolytope{std::move(body)};
        return true;
    });
}

void cartesian_polytope_destroy(CartesianPolytope* polytope) { delete polytope; }

int32_t cartesian_polytope_dimension(const CartesianPolytope* polytope) {
    return (polytope == nullptr) ? -1 : polytope->body.dimension;
}

size_t cartesian_polytope_space(const CartesianPolytope* polytope) { return (polytope == nullptr) ? 0 : polytope->body.space; }

size_t cartesian_polytope_count(const CartesianPolytope* polytope, int32_t k) {
    return (polytope == nullptr) ? 0 : polytope->body.count(k);
}

int32_t cartesian_polytope_consistent(const CartesianPolytope* polytope) {
    return (polytope != nullptr && polytope_call([&] { return polytope->body.consistent(); }) == CARTESIAN_POLYTOPE_OK) ? 1 : 0;
}

int32_t cartesian_polytope_vertices(const CartesianPolytope* polytope, double* out, size_t capacity) {
    if (polytope == nullptr || capacity < polytope->body.points.size() || (out == nullptr && !polytope->body.points.empty())) {
        return CARTESIAN_POLYTOPE_INVALID_ARGUMENT;
    }
    std::copy(polytope->body.points.begin(), polytope->body.points.end(), out);
    return CARTESIAN_POLYTOPE_OK;
}

int32_t cartesian_polytope_edges(const CartesianPolytope* polytope, uint32_t* out, size_t capacity) {
    if (polytope == nullptr) {
        return CARTESIAN_POLYTOPE_INVALID_ARGUMENT;
    }
    if (polytope->body.count(1) == 0) {
        return CARTESIAN_POLYTOPE_OK;
    }
    const auto& ends = polytope->body.faces[1].bound;
    if (out == nullptr || capacity < ends.size()) {
        return CARTESIAN_POLYTOPE_INVALID_ARGUMENT;
    }
    std::copy(ends.begin(), ends.end(), out);
    return CARTESIAN_POLYTOPE_OK;
}

int32_t cartesian_polytope_polygon(const CartesianPolytope* polytope, size_t face, uint32_t* out, size_t capacity, size_t* length) {
    if (polytope == nullptr || length == nullptr || face >= polytope->body.count(2)) {
        return CARTESIAN_POLYTOPE_INVALID_ARGUMENT;
    }
    return polytope_call([&] {
        const auto polygon = polytope->body.polygon(face);
        *length = polygon.size();
        if (out == nullptr || capacity < polygon.size()) {
            return false;
        }
        std::copy(polygon.begin(), polygon.end(), out);
        return true;
    });
}

size_t cartesian_polytope_polygon_corners(const CartesianPolytope* polytope) {
    return (polytope == nullptr || polytope->body.count(2) == 0) ? 0 : polytope->body.faces[2].bound.size(); // as many as edges
}

int32_t cartesian_polytope_polygons(const CartesianPolytope* polytope, uint32_t* lengths, size_t lengths_capacity, uint32_t* corners,
                                    size_t corners_capacity) {
    return polytope_call([&] {
        const size_t total = cartesian_polytope_polygon_corners(polytope);
        if (polytope == nullptr || lengths_capacity < polytope->body.count(2) || corners_capacity < total ||
            (total != 0 && (lengths == nullptr || corners == nullptr))) {
            return false;
        }
        const PolytopeN& p = polytope->body;
        const bool solid = p.space == 3 && p.dimension == 3;
        const auto centre = solid ? cartesian::spissitude::solid_centre(p) : std::array<double, 3>{};
        for (size_t f = 0; f < p.count(2); ++f) {
            const auto polygon = solid ? cartesian::spissitude::outward_polygon(p, f, centre) : p.polygon(f);
            lengths[f] = static_cast<uint32_t>(polygon.size());
            corners = std::copy(polygon.begin(), polygon.end(), corners);
        }
        return true;
    });
}

int32_t cartesian_polytope_measure(const CartesianPolytope* polytope, double* area, double* volume) {
    return polytope_call([&] {
        if (polytope == nullptr || area == nullptr || volume == nullptr) {
            return false;
        }
        const auto size = cartesian::spissitude::measure_solid(polytope->body);
        *area = size.area;
        *volume = size.volume;
        return true;
    });
}

int32_t cartesian_polytope_rotate(CartesianPolytope* polytope, size_t axis_from, size_t axis_to, double angle) {
    return polytope_call([&] {
        if (polytope == nullptr) {
            return false;
        }
        polytope->body.rotate(axis_from, axis_to, angle);
        return true;
    });
}

int32_t cartesian_polytope_rotate_plane(CartesianPolytope* polytope, const double* from, const double* to, double angle) {
    return polytope_call([&] {
        if (polytope == nullptr || from == nullptr || to == nullptr) {
            return false;
        }
        polytope->body.rotate({from, polytope->body.space}, {to, polytope->body.space}, angle);
        return true;
    });
}

int32_t cartesian_polytope_slice(const CartesianPolytope* polytope, const double* normal, double offset, CartesianPolytope** out) {
    return cartesian_polytope_slice_within(polytope, normal, offset, 1e-12, out);
}

int32_t cartesian_polytope_slice_within(const CartesianPolytope* polytope, const double* normal, double offset, double tolerance,
                                        CartesianPolytope** out) {
    if (out == nullptr) {
        return CARTESIAN_POLYTOPE_INVALID_ARGUMENT;
    }
    *out = nullptr;
    return polytope_call([&] {
        if (polytope == nullptr || normal == nullptr) {
            return false;
        }
        *out = new CartesianPolytope{cartesian::spissitude::slice(polytope->body, {normal, polytope->body.space}, offset, tolerance)};
        return true;
    });
}

int32_t cartesian_polytope_project(const CartesianPolytope* polytope, double distance, double* out, size_t capacity) {
    return polytope_call([&] {
        if (polytope == nullptr || (out == nullptr && polytope->body.vertices() != 0) || capacity / 3 < polytope->body.vertices()) {
            return false;
        }
        const auto points = (distance == 0.0) ? cartesian::spissitude::project_orthographic(polytope->body)
                                              : cartesian::spissitude::project_perspective(polytope->body, distance);
        for (size_t v = 0; v < points.size(); ++v) {
            std::copy(points[v].begin(), points[v].end(), out + 3 * v);
        }
        return true;
    });
}

} // extern "C"
