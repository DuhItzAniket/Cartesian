#pragma once

#include <cstddef>
#include <cstdint>

/// C interface for polytopes in any dimension (cartesian/polytope_nd.hpp). No function throws or reads through a null
/// pointer. Functions returning int32_t return a CartesianPolytopeStatus.
extern "C" {

struct CartesianPolytope; // opaque

enum CartesianPolytopeStatus : int32_t {
    CARTESIAN_POLYTOPE_OK = 0,
    CARTESIAN_POLYTOPE_INVALID_ARGUMENT = 1,
    CARTESIAN_POLYTOPE_TOO_LARGE = 2, // too many faces to number, or not enough memory
    CARTESIAN_POLYTOPE_AMBIGUOUS = 3  // the hyperplane nearly contains a face; move or turn it slightly
};

/// Memory in bytes for `cartesian_polytope_create`; NaN for invalid arguments.
double cartesian_polytope_memory(int32_t kind, size_t dimension, size_t up_to);
/// kind 0: regular simplex, 1: cube, 2: cross-polytope; centre 0, vertices at distance `circumradius`. Faces are stored
/// up to dimension `up_to` (0: all; 2 is enough for pictures and for pictures of slices 3 is needed).
int32_t cartesian_polytope_create(int32_t kind, size_t dimension, double circumradius, size_t up_to, CartesianPolytope** out);
void cartesian_polytope_destroy(CartesianPolytope* polytope);

int32_t cartesian_polytope_dimension(const CartesianPolytope* polytope); // -1 if empty or null
size_t cartesian_polytope_space(const CartesianPolytope* polytope);      // coordinates per vertex
/// Number of stored faces of dimension k; 0 for k above the stored dimension.
size_t cartesian_polytope_count(const CartesianPolytope* polytope, int32_t k);
/// 1 if vertices, edges and all other stored faces fit together and, for a complete polytope, the Euler relation holds.
int32_t cartesian_polytope_consistent(const CartesianPolytope* polytope);

/// Vertices, `space` numbers each; `capacity` counts numbers.
int32_t cartesian_polytope_vertices(const CartesianPolytope* polytope, double* out, size_t capacity);
/// Pairs of vertex indices; `capacity` counts indices.
int32_t cartesian_polytope_edges(const CartesianPolytope* polytope, uint32_t* out, size_t capacity);
/// Vertices of the 2-face `face` in the order of its boundary. `length` receives their number, also if `capacity` is too small.
int32_t cartesian_polytope_polygon(const CartesianPolytope* polytope, size_t face, uint32_t* out, size_t capacity, size_t* length);

int32_t cartesian_polytope_rotate(CartesianPolytope* polytope, size_t axis_from, size_t axis_to, double angle);
/// In the plane of two vectors with `space` entries.
int32_t cartesian_polytope_rotate_plane(CartesianPolytope* polytope, const double* from, const double* to, double angle);
/// Points with x . normal / |normal| = offset, as a new polytope in one dimension less; it may be empty.
int32_t cartesian_polytope_slice(const CartesianPolytope* polytope, const double* normal, double offset, CartesianPolytope** out);
/// Three numbers per vertex. distance 0: drop the other coordinates; > 0: central projections with the eye at this distance.
int32_t cartesian_polytope_project(const CartesianPolytope* polytope, double distance, double* out, size_t capacity);

} // extern "C"
