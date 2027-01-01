//! The C interfaces `cartesian/surface_capi.hpp` and `cartesian/polytope_capi.hpp`. The C++ side checks
//! the same sizes.

use std::ffi::c_char;

use abscissa::CartesianTapeView;

#[repr(C)]
pub struct Surface {
    _private: [u8; 0],
}
#[repr(C)]
pub struct Polytope {
    _private: [u8; 0],
}

pub const OK: i32 = 0;
pub const INVALID_ARGUMENT: i32 = 1;
pub const TOO_LARGE: i32 = 2;
pub const OUT_OF_MEMORY: i32 = 3;
pub const AMBIGUOUS: i32 = 3; // of a polytope, like the next one
pub const FACE_NOT_STORED: i32 = 4;

#[repr(C)]
#[derive(Clone, Copy)]
pub struct SurfaceRequest {
    pub low: [f64; 3],
    pub high: [f64; 3],
    pub cells: [u32; 3],
    pub form: i32,
    pub memory_limit: u64,
    pub measure: u32,
    pub reserved: u32,
}

#[repr(C)]
pub struct SurfaceError {
    pub status: i32,
    pub reserved: u32,
    pub bytes: f64,
    pub message: [c_char; 240],
}

/// What is known about a mesh. The meaning of every number is explained in `surface_capi.hpp`.
#[repr(C)]
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct SurfaceFacts {
    pub vertices: u64,
    pub triangles: u64,
    pub edges: u64,
    pub components: u64,
    pub euler_characteristic: i64,
    pub boundary_edges: u64,
    pub inner_boundary_edges: u64,
    pub nonmanifold_edges: u64,
    pub misoriented_edges: u64,
    pub degenerate_triangles: u64,
    pub samples: u64,
    pub undefined_samples: u64,
    pub undefined_parts: u64,
    pub jump_triangles: u64,
    pub test_points: u64,
    pub unresolved_points: u64,
    pub points_beyond_edge: u64,
    pub largest_deviation: f64,
    pub area: f64,
    pub volume: f64,
    pub low: [f64; 3],
    pub high: [f64; 3],
    pub fingerprint: u64,
    pub closed: i32,
    pub reserved: i32,
}

#[repr(C)]
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct CutFacts {
    pub segments: u64,
    pub coplanar_triangles: u64,
    pub length: f64,
    pub area: f64,
}

const _: () = assert!(size_of::<SurfaceRequest>() == 80);
const _: () = assert!(size_of::<SurfaceError>() == 256);
const _: () = assert!(size_of::<SurfaceFacts>() == 224);
const _: () = assert!(size_of::<CutFacts>() == 32);

unsafe extern "C" {
    pub fn cartesian_surface_memory(request: *const SurfaceRequest) -> f64;
    pub fn cartesian_surface_create(
        tape: *const CartesianTapeView,
        request: *const SurfaceRequest,
        out: *mut *mut Surface,
        error: *mut SurfaceError,
    ) -> i32;
    pub fn cartesian_surface_destroy(surface: *mut Surface);
    pub fn cartesian_surface_run(
        surface: *mut Surface,
        max_evaluations: u64,
        finished: *mut i32,
        error: *mut SurfaceError,
    ) -> i32;
    pub fn cartesian_surface_progress(surface: *const Surface) -> f64;
    pub fn cartesian_surface_facts(surface: *const Surface, out: *mut SurfaceFacts) -> i32;
    pub fn cartesian_surface_positions(
        surface: *const Surface,
        out: *mut f32,
        capacity: usize,
    ) -> i32;
    pub fn cartesian_surface_normals(
        surface: *const Surface,
        out: *mut f32,
        capacity: usize,
    ) -> i32;
    pub fn cartesian_surface_triangles(
        surface: *const Surface,
        out: *mut u32,
        capacity: usize,
    ) -> i32;
    pub fn cartesian_surface_vertices(
        surface: *const Surface,
        out: *mut f64,
        capacity: usize,
    ) -> i32;
    pub fn cartesian_surface_cut(
        surface: *const Surface,
        normal: *const f64,
        offset: f64,
        out: *mut f32,
        capacity: usize,
        facts: *mut CutFacts,
    ) -> i32;

    pub fn cartesian_polytope_face_count(kind: i32, dimension: usize, k: usize) -> f64;
    pub fn cartesian_polytope_memory(kind: i32, dimension: usize, up_to: usize) -> f64;
    pub fn cartesian_polytope_create(
        kind: i32,
        dimension: usize,
        circumradius: f64,
        up_to: usize,
        out: *mut *mut Polytope,
    ) -> i32;
    pub fn cartesian_polytope_destroy(polytope: *mut Polytope);
    pub fn cartesian_polytope_dimension(polytope: *const Polytope) -> i32;
    pub fn cartesian_polytope_space(polytope: *const Polytope) -> usize;
    pub fn cartesian_polytope_count(polytope: *const Polytope, k: i32) -> usize;
    pub fn cartesian_polytope_consistent(polytope: *const Polytope) -> i32;
    pub fn cartesian_polytope_vertices(
        polytope: *const Polytope,
        out: *mut f64,
        capacity: usize,
    ) -> i32;
    pub fn cartesian_polytope_edges(
        polytope: *const Polytope,
        out: *mut u32,
        capacity: usize,
    ) -> i32;
    pub fn cartesian_polytope_polygon_corners(polytope: *const Polytope) -> usize;
    pub fn cartesian_polytope_polygons(
        polytope: *const Polytope,
        lengths: *mut u32,
        lengths_capacity: usize,
        corners: *mut u32,
        corners_capacity: usize,
    ) -> i32;
    pub fn cartesian_polytope_measure(
        polytope: *const Polytope,
        area: *mut f64,
        volume: *mut f64,
    ) -> i32;
    pub fn cartesian_polytope_rotate(
        polytope: *mut Polytope,
        axis_from: usize,
        axis_to: usize,
        angle: f64,
    ) -> i32;
    pub fn cartesian_polytope_slice_within(
        polytope: *const Polytope,
        normal: *const f64,
        offset: f64,
        tolerance: f64,
        out: *mut *mut Polytope,
    ) -> i32;
    pub fn cartesian_polytope_project(
        polytope: *const Polytope,
        distance: f64,
        out: *mut f64,
        capacity: usize,
    ) -> i32;
}
