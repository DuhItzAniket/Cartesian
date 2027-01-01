//! Simulations: so far one run of the engine, to show that it compiles, links and computes on a system. The
//! application does not offer simulations yet.

use abscissa::{Expr, Tape};

use crate::ffi::simulation as ffi;

/// Integrates x' = v, v' = -x from x = 1, v = 0 to t = 10 with both methods and returns the larger
/// distance from (cos 10, -sin 10), or infinity if a call failed. An impossible tolerance must be refused,
/// which needs an exception inside the engine.
pub fn largest_error() -> f64 {
    let names = ["t", "x", "v"];
    let tapes = [Expr::var("v"), Expr::neg(Expr::var("x"))].map(|e| Tape::compile(&e, &names));
    let views = [tapes[0].as_ffi_view(), tapes[1].as_ffi_view()];
    let start = [1.0, 0.0];
    let definition = ffi::OdeDefinition {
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
            let mut options = std::mem::zeroed::<ffi::SimOptions>();
            let mut failure = std::mem::zeroed::<ffi::SimError>();
            let mut sim = std::ptr::null_mut();
            ffi::cartesian_sim_default_options(&mut options);
            options.method = method;
            options.output_mode = ffi::NO_OUTPUT;
            options.rel_tol = tolerance;
            options.abs_tol = tolerance;
            if ffi::cartesian_ode_create(&definition, &options, &mut sim, &mut failure) != 0 {
                return None;
            }
            let (mut state, mut end) = (0, [0.0; 2]);
            let ran =
                ffi::cartesian_sim_run(sim, u64::MAX, &mut state) == 0 && state == ffi::FINISHED;
            let read = ffi::cartesian_sim_state(sim, 0, 2, end.as_mut_ptr()) == 0;
            ffi::cartesian_sim_destroy(sim);
            (ran && read).then_some(end)
        }
    };
    if run(ffi::EXPLICIT, -1.0).is_some() {
        return f64::INFINITY;
    }
    [ffi::EXPLICIT, ffi::IMPLICIT]
        .into_iter()
        .map(|method| {
            run(method, 1e-10).map_or(f64::INFINITY, |[x, v]| {
                (x - 10f64.cos()).hypot(v + 10f64.sin())
            })
        })
        .fold(0.0, f64::max)
}
