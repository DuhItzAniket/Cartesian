#pragma once

#include "cartesian/abi.hpp"

/// C interface for surfaces F(x, y, z) = 0 and z = f(x, y) given as tapes (cartesian/mesh_export.hpp and
/// cartesian/surface_mesh.hpp). Polytopes have an interface of their own, cartesian/polytope_capi.hpp.
///
/// Order of calls: `create`, `run` until it is finished, then `facts`, `positions` and the others, at last `destroy`.
/// The tape is copied. No function throws, and every one accepts null pointers. A surface may be used by one thread at a
/// time; only `cancel` and `progress` may be called while another thread is in `run`. Several threads may read a finished
/// surface at once.
///
/// The mesh is made from samples on a grid. It is a picture with a measured error, not a proof, and no number of the facts
/// says that nothing is missing. Of F(x, y, z) = 0 only places are found where F has different signs at two neighbouring
/// nodes: parts smaller than a cell can be missing, and parts of any extent if F does not change its sign there or if two
/// sheets lie closer together than a cell. Of z = f(x, y) whatever is narrower than a cell can be missing.
extern "C" {

struct CartesianSurface; // opaque

enum CartesianSurfaceStatus : int32_t {
    CARTESIAN_SURFACE_OK = 0,
    CARTESIAN_SURFACE_INVALID_ARGUMENT = 1,
    CARTESIAN_SURFACE_TOO_LARGE = 2, // needs more memory than allowed or than can be addressed; nothing was reserved for it
    CARTESIAN_SURFACE_OUT_OF_MEMORY = 3, // the system refused memory below the limit
    CARTESIAN_SURFACE_NOT_FINISHED = 4,
    CARTESIAN_SURFACE_CANCELLED = 5, // run again to continue
    CARTESIAN_SURFACE_INTERNAL_ERROR = 6
};

enum CartesianSurfaceForm : int32_t {
    CARTESIAN_SURFACE_IMPLICIT = 0, // the zeros of a tape with the inputs x, y, z
    CARTESIAN_SURFACE_HEIGHT = 1    // z = value of a tape with the inputs x, y
};

struct CartesianSurfaceRequest {
    double low[3]; // the box: x, y, z
    double high[3];
    uint32_t cells[3]; // of the grid; the third is not used for a height
    int32_t form;
    uint64_t memory_limit; // in bytes; 0: only the limits of the machine
    uint32_t measure;      // 1: also measure how far the triangles lie from the formula
    uint32_t reserved;     // 0
};

struct CartesianSurfaceError {
    int32_t status;
    uint32_t reserved;
    double bytes; // for TOO_LARGE: what is needed, infinity if it cannot be numbered
    char message[240]; // UTF-8, ends with 0
};

struct CartesianSurfaceFacts {
    uint64_t vertices;
    uint64_t triangles;
    uint64_t edges;
    uint64_t components; // connected parts of the mesh
    int64_t euler_characteristic;
    uint64_t boundary_edges;       // used by one triangle: there the mesh ends
    uint64_t inner_boundary_edges; // those that do not lie on the box: the formula has no value there, or it jumps
    uint64_t nonmanifold_edges;
    uint64_t misoriented_edges;
    uint64_t degenerate_triangles;
    uint64_t samples;           // nodes of the grid
    uint64_t undefined_samples; // of them without a finite value
    uint64_t undefined_parts;   // tetrahedra left out for that reason; triangles of a height left out or cut off
    uint64_t jump_triangles;    // left out because the formula jumps there, for example at a pole
    uint64_t test_points;       // 0 if nothing was measured
    uint64_t unresolved_points; // test points near which no zero was found, or whose height differs by more than that of the box
    uint64_t points_beyond_edge; // test points of a height without a value, on triangles at the edge of its domain
    double largest_deviation;   // over all other test points: distance, or difference in height; NaN if nothing was measured
    double area;
    double volume; // NaN if the mesh is not closed
    double low[3]; // smallest box around the mesh; NaN if it is empty
    double high[3];
    uint64_t fingerprint; // FNV-1a of vertices, normals and triangles, for the comparison of systems
    int32_t closed;       // 1: closed, consistently oriented and without degenerate triangles
    int32_t reserved;
};

struct CartesianCutFacts {
    uint64_t segments;
    uint64_t coplanar_triangles; // they lie in the plane and give no segment
    double length;
    double area; // inside a closed mesh, positive where F is negative inside; NaN if the mesh is not closed
};

/// Bytes for the samples. The mesh comes on top; its size is known after the sampling and checked then.
/// Infinity if the grid cannot be numbered, NaN for a null pointer.
double cartesian_surface_memory(const CartesianSurfaceRequest* request);
int32_t cartesian_surface_create(const CartesianTapeView* tape, const CartesianSurfaceRequest* request, CartesianSurface** out,
                                 CartesianSurfaceError* error);
void cartesian_surface_destroy(CartesianSurface* surface);

/// Works until about `max_evaluations` evaluations are done (at least one layer of the grid), or to the end. `finished`
/// receives 1 at the end and otherwise 0.
int32_t cartesian_surface_run(CartesianSurface* surface, uint64_t max_evaluations, int32_t* finished, CartesianSurfaceError* error);
/// Ends the present or the next call of `run` after the layer in work.
void cartesian_surface_cancel(CartesianSurface* surface);
/// Between 0 and 1. The steps do not take equal times.
double cartesian_surface_progress(const CartesianSurface* surface);

int32_t cartesian_surface_facts(const CartesianSurface* surface, CartesianSurfaceFacts* out);
/// Three numbers per vertex: the place as a share of the box, 0 at its lower and 1 at its upper end. Shares keep their
/// accuracy in single precision wherever the box lies. `capacity` counts numbers, here and below.
int32_t cartesian_surface_positions(const CartesianSurface* surface, float* out, size_t capacity);
/// Three numbers per vertex, length 1, on the side where F is larger, or upwards for a height.
int32_t cartesian_surface_normals(const CartesianSurface* surface, float* out, size_t capacity);
/// Three vertices per triangle, counter-clockwise seen from the tip of the normal.
int32_t cartesian_surface_triangles(const CartesianSurface* surface, uint32_t* out, size_t capacity);
/// Vertices in double precision and in the coordinates of the formula.
int32_t cartesian_surface_vertices(const CartesianSurface* surface, double* out, size_t capacity);

/// Section of the mesh with the plane x . normal = offset. `out` receives six numbers per segment, start and end, as
/// shares of the box; with `out` null only the facts are written. Seen from the tip of the normal, the side where F is
/// smaller lies on the left of every segment.
int32_t cartesian_surface_cut(const CartesianSurface* surface, const double* normal, double offset, float* out, size_t capacity,
                              CartesianCutFacts* facts);

} // extern "C"
