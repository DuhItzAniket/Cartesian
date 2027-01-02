#pragma once

#include <cstddef>
#include <cstdint>

/// C interface for polytopes in any dimension (cartesian/polytope_nd.hpp and
/// cartesian/regular_polytopes4.hpp). No function throws or reads through a null
/// pointer. Functions returning int32_t return a CartesianPolytopeStatus.
extern "C" {

struct CartesianPolytope; // opaque

enum CartesianPolytopeStatus : int32_t {
    CARTESIAN_POLYTOPE_OK = 0,
    CARTESIAN_POLYTOPE_INVALID_ARGUMENT = 1,
    CARTESIAN_POLYTOPE_TOO_LARGE = 2, // too many faces to number, or not enough memory
    CARTESIAN_POLYTOPE_AMBIGUOUS = 3, // the hyperplane nearly contains a face; move or turn it slightly
    CARTESIAN_POLYTOPE_FACE_NOT_STORED = 4 // the hyperplane touches a face of more dimensions than are stored
};

enum CartesianPolytopeKind : int32_t {
    CARTESIAN_POLYTOPE_SIMPLEX = 0,
    CARTESIAN_POLYTOPE_CUBE = 1,
    CARTESIAN_POLYTOPE_CROSS = 2,
    // In four dimensions only, named by the number of their cells.
    CARTESIAN_POLYTOPE_CELL_24 = 24,
    CARTESIAN_POLYTOPE_CELL_120 = 120,
    CARTESIAN_POLYTOPE_CELL_600 = 600
};

/// Known number of the faces of dimension k = 0 ... `dimension` of a regular polytope, whether they are stored or not;
/// infinity above 1e300, NaN for invalid arguments.
double cartesian_polytope_face_count(int32_t kind, size_t dimension, size_t k);
/// Memory in bytes for `cartesian_polytope_create`; NaN for invalid arguments.
double cartesian_polytope_memory(int32_t kind, size_t dimension, size_t up_to);
/// A regular polytope of a `CartesianPolytopeKind`; centre 0, vertices at distance `circumradius`. Faces are stored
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

/// All 2-faces at once: `lengths` receives the number of corners of each, `corners` their vertices one after the other in the
/// order of the boundary; for a solid in three dimensions counter-clockwise seen from outside.
int32_t cartesian_polytope_polygons(const CartesianPolytope* polytope, uint32_t* lengths, size_t lengths_capacity, uint32_t* corners,
                                    size_t corners_capacity);
/// Number of all corners that `cartesian_polytope_polygons` writes.
size_t cartesian_polytope_polygon_corners(const CartesianPolytope* polytope);
/// Surface and volume of a solid in three dimensions, for example a slice.
int32_t cartesian_polytope_measure(const CartesianPolytope* polytope, double* area, double* volume);

int32_t cartesian_polytope_rotate(CartesianPolytope* polytope, size_t axis_from, size_t axis_to, double angle);
/// In the plane of two vectors with `space` entries.
int32_t cartesian_polytope_rotate_plane(CartesianPolytope* polytope, const double* from, const double* to, double angle);
/// Points with x . normal / |normal| = offset, as a new polytope in one dimension less; it may be empty.
int32_t cartesian_polytope_slice(const CartesianPolytope* polytope, const double* normal, double offset, CartesianPolytope** out);
/// The same for rounded input: vertices nearer to the hyperplane than `tolerance` times the size of the polytope, at most 1e-6,
/// count as lying in it. `cartesian_polytope_slice` takes 1e-12.
int32_t cartesian_polytope_slice_within(const CartesianPolytope* polytope, const double* normal, double offset, double tolerance,
                                        CartesianPolytope** out);
/// Three numbers per vertex. distance 0: drop the other coordinates; > 0: central projections with the eye at this distance.
int32_t cartesian_polytope_project(const CartesianPolytope* polytope, double distance, double* out, size_t capacity);

} // extern "C"
