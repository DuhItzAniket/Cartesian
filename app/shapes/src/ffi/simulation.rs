//! The part of `cartesian/simulation_capi.hpp` that the application needs, for equations and for fields.

use std::ffi::c_char;

use abscissa::CartesianTapeView;

#[repr(C)]
pub struct Sim {
    _private: [u8; 0],
}

/// What `cartesian_sim_run` writes. Every number from 5 on is a failure.
pub const READY: i32 = 0;
pub const FINISHED: i32 = 1;
pub const EVENT: i32 = 2;
pub const OUTPUT_FULL: i32 = 3;
pub const CANCELLED: i32 = 4;
pub const STEP_TOO_SMALL: i32 = 5;
pub const BLOW_UP: i32 = 6;
pub const UNDEFINED: i32 = 7;
pub const UNSTABLE_STEP: i32 = 8;
pub const OUT_OF_MEMORY: i32 = 9;

pub const EXPLICIT: i32 = 0;
pub const IMPLICIT: i32 = 1;

pub const NO_OUTPUT: i32 = 0;
pub const ROWS_AT_INTERVAL: i32 = 2;

#[repr(C)]
#[derive(Debug, Clone, Copy)]
pub struct SimOptions {
    pub method: i32,
    pub output_mode: i32,
    pub rel_tol: f64,
    pub abs_tol: f64,
    pub abs_tol_each: *const f64,
    pub output_interval: f64,
    pub first_step: f64,
    pub max_step: f64,
    pub fixed_step: f64,
    pub growth_limit: f64,
    pub buffer_bytes: u64,
    pub event_samples: u32,
    pub reserved: u32,
}

/// `direction` along the run: 1 upwards, -1 downwards, 0 both. `stop`: 1 ends the run at the crossing.
#[repr(C)]
#[derive(Debug, Clone, Copy)]
pub struct EventRule {
    pub direction: i32,
    pub stop: i32,
}

/// Inputs of every tape: the time, the unknowns, the parameters.
#[repr(C)]
pub struct OdeDefinition {
    pub equations: *const CartesianTapeView,
    pub num_equations: usize,
    pub initial_values: *const f64,
    pub parameters: *const f64,
    pub num_parameters: usize,
    pub events: *const CartesianTapeView,
    pub event_rules: *const EventRule,
    pub num_events: usize,
    pub t_start: f64,
    pub t_end: f64,
}

/// Inputs of every tape: t, x, y, z, ten numbers per field (u, u_x, u_y, u_z, u_xx, u_yy, u_zz, u_xy, u_xz,
/// u_yz), the parameters.
#[repr(C)]
pub struct FieldDefinition {
    pub equations: *const CartesianTapeView,
    pub fluxes: *const CartesianTapeView,
    pub num_fields: usize,
    pub boundaries: *const i32,
    pub parameters: *const f64,
    pub num_parameters: usize,
    pub initial_expressions: *const CartesianTapeView,
    pub initial_values: *const f64,
    pub nodes: [u64; 3],
    pub origin: [f64; 3],
    pub length: [f64; 3],
    pub t_start: f64,
    pub t_end: f64,
    pub dimension: u32,
    pub reserved: u32,
}

#[repr(C)]
pub struct SimError {
    pub status: i32,
    pub index: u32,
    pub message: [c_char; 248],
}

#[repr(C)]
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct SimEstimate {
    pub unknowns: u64,
    pub memory_bytes: f64,
    pub output_bytes: f64,
    pub saved_bytes: f64,
    pub row_bytes: f64,
    pub evaluations_per_step: f64,
    pub instructions_per_evaluation: f64,
    pub jacobian_entries: u64,
    pub bandwidth: u64,
    pub factor_operations: f64,
}

#[repr(C)]
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct SimProgress {
    pub t: f64,
    pub t_start: f64,
    pub t_end: f64,
    pub step: f64,
    pub step_limit: f64,
    pub steps: u64,
    pub rejected: u64,
    pub evaluations: u64,
    pub jacobians: u64,
    pub factorizations: u64,
    pub limited_steps: u64,
}

// These hold with 32 and with 64 bits. The other structures contain pointers.
const _: () = assert!(size_of::<SimError>() == 256);
const _: () = assert!(size_of::<SimEstimate>() == 80);
const _: () = assert!(size_of::<SimProgress>() == 88);

unsafe extern "C" {
    pub fn cartesian_sim_default_options(options: *mut SimOptions);
    pub fn cartesian_ode_create(
        definition: *const OdeDefinition,
        options: *const SimOptions,
        out: *mut *mut Sim,
        error: *mut SimError,
    ) -> i32;
    pub fn cartesian_field_create(
        definition: *const FieldDefinition,
        options: *const SimOptions,
        out: *mut *mut Sim,
        error: *mut SimError,
    ) -> i32;
    pub fn cartesian_field_estimate(
        definition: *const FieldDefinition,
        options: *const SimOptions,
        out: *mut SimEstimate,
        error: *mut SimError,
    ) -> i32;
    pub fn cartesian_sim_estimate(sim: *const Sim, out: *mut SimEstimate) -> i32;
    pub fn cartesian_sim_destroy(sim: *mut Sim);
    pub fn cartesian_sim_run(sim: *mut Sim, max_steps: u64, run_state: *mut i32) -> i32;
    pub fn cartesian_sim_progress(sim: *const Sim, out: *mut SimProgress) -> i32;
    pub fn cartesian_sim_warnings(sim: *const Sim) -> u32;
    pub fn cartesian_sim_message(sim: *const Sim) -> *const c_char;
    pub fn cartesian_sim_size(sim: *const Sim) -> usize;
    pub fn cartesian_sim_time(sim: *const Sim) -> f64;
    pub fn cartesian_sim_state(sim: *const Sim, first: usize, count: usize, out: *mut f64) -> i32;
    pub fn cartesian_sim_rows_available(sim: *const Sim) -> usize;
    pub fn cartesian_sim_read_rows(
        sim: *mut Sim,
        out: *mut f64,
        max_rows: usize,
        rows_read: *mut usize,
    ) -> i32;
    pub fn cartesian_sim_events_available(sim: *const Sim) -> usize;
    pub fn cartesian_sim_read_events(
        sim: *mut Sim,
        out: *mut f64,
        max_rows: usize,
        rows_read: *mut usize,
    ) -> i32;
    pub fn cartesian_sim_save(
        sim: *const Sim,
        out: *mut u8,
        capacity: usize,
        size: *mut usize,
    ) -> i32;
    pub fn cartesian_sim_load(sim: *mut Sim, data: *const u8, size: usize) -> i32;
}
