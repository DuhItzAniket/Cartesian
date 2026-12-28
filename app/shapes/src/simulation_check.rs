//! One run of the simulation engine, to show that it compiles, links and computes on a system. The
//! application does not offer simulations yet; their interface is `cartesian/simulation_capi.hpp`.

use std::ffi::c_char;

use abscissa::{CartesianTapeView, Expr, Tape};

#[repr(C)]
struct Options {
    method: i32,
    output_mode: i32,
    rel_tol: f64,
    abs_tol: f64,
    abs_tol_each: *const f64,
    output_interval: f64,
    first_step: f64,
    max_step: f64,
    fixed_step: f64,
    growth_limit: f64,
    buffer_bytes: u64,
    event_samples: u32,
    reserved: u32,
}

#[repr(C)]
struct Definition {
    equations: *const CartesianTapeView,
    num_equations: usize,
    initial_values: *const f64,
    parameters: *const f64,
    num_parameters: usize,
    events: *const CartesianTapeView,
    event_rules: *const u8,
    num_events: usize,
    t_start: f64,
    t_end: f64,
}

#[repr(C)]
struct Failure {
    status: i32,
    index: u32,
    message: [c_char; 248],
}

#[repr(C)]
struct Sim {
    _private: [u8; 0],
}

unsafe extern "C" {
    fn cartesian_sim_default_options(options: *mut Options);
    fn cartesian_ode_create(
        definition: *const Definition,
        options: *const Options,
        out: *mut *mut Sim,
        error: *mut Failure,
    ) -> i32;
    fn cartesian_sim_run(sim: *mut Sim, max_steps: u64, state: *mut i32) -> i32;
    fn cartesian_sim_state(sim: *const Sim, first: usize, count: usize, out: *mut f64) -> i32;
    fn cartesian_sim_destroy(sim: *mut Sim);
}

/// Integrates x' = v, v' = -x from x = 1, v = 0 to t = 10 with both methods and returns the larger
/// distance from (cos 10, -sin 10), or infinity if a call failed. An impossible tolerance must be refused,
/// which needs an exception inside the engine.
pub fn largest_error() -> f64 {
    let names = ["t", "x", "v"];
    let tapes = [Expr::var("v"), Expr::neg(Expr::var("x"))].map(|e| Tape::compile(&e, &names));
    let views = [tapes[0].as_ffi_view(), tapes[1].as_ffi_view()];
    let start = [1.0, 0.0];
    let definition = Definition {
        equations: views.as_ptr(),
        num_equations: 2,
        initial_values: start.as_ptr(),
        parameters: std::ptr::null(),
        num_parameters: 0,
        events: std::ptr::null(),
        event_rules: std::ptr::null(),
        num_events: 0,
        t_start: 0.0,
        t_end: 10.0,
    };
    let run = |method: i32, tolerance: f64| {
        // SAFETY: all pointers are valid during the calls, and the C++ side copies the definition.
        unsafe {
            let mut options = std::mem::zeroed::<Options>();
            let mut failure = std::mem::zeroed::<Failure>();
            let mut sim = std::ptr::null_mut();
            cartesian_sim_default_options(&mut options);
            options.method = method;
            options.output_mode = 0;
            options.rel_tol = tolerance;
            options.abs_tol = tolerance;
            if cartesian_ode_create(&definition, &options, &mut sim, &mut failure) != 0 {
                return None;
            }
            let (mut state, mut end) = (0, [0.0; 2]);
            let ran = cartesian_sim_run(sim, u64::MAX, &mut state) == 0 && state == 1;
            let read = cartesian_sim_state(sim, 0, 2, end.as_mut_ptr()) == 0;
            cartesian_sim_destroy(sim);
            (ran && read).then_some(end)
        }
    };
    if run(0, -1.0).is_some() {
        return f64::INFINITY;
    }
    [0, 1]
        .into_iter()
        .map(|method| {
            run(method, 1e-10).map_or(f64::INFINITY, |[x, v]| {
                (x - 10f64.cos()).hypot(v + 10f64.sin())
            })
        })
        .fold(0.0, f64::max)
}
