//! Simulations from typed formulas: text is read by `abscissa::notation`, compiled to tapes and solved by the
//! general solvers of Applicate (C++) through `simulation_capi.hpp`. The layouts below repeat that header.

use abscissa::notation::{Notation, read_with_names};
use abscissa::{CartesianTapeView, Tape};
use std::ffi::{CStr, c_char};
use std::ptr::{null, null_mut};

#[repr(C)]
struct OdeDefinition {
    equations: *const CartesianTapeView,
    num_equations: usize,
    initial_values: *const f64,
    parameters: *const f64,
    num_parameters: usize,
    events: *const CartesianTapeView,
    event_rules: *const [i32; 2],
    num_events: usize,
    t_start: f64,
    t_end: f64,
}

#[repr(C)]
struct FieldDefinition {
    equations: *const CartesianTapeView,
    fluxes: *const CartesianTapeView,
    num_fields: usize,
    boundaries: *const i32,
    parameters: *const f64,
    num_parameters: usize,
    initial_expressions: *const CartesianTapeView,
    initial_values: *const f64,
    nodes: [u64; 3],
    origin: [f64; 3],
    length: [f64; 3],
    t_start: f64,
    t_end: f64,
    dimension: u32,
    reserved: u32,
}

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
struct SimError {
    status: i32,
    index: u32,
    message: [c_char; 248],
}

enum Sim {}

unsafe extern "C" {
    fn cartesian_sim_default_options(options: *mut Options);
    fn cartesian_ode_create(d: *const OdeDefinition, o: *const Options, out: *mut *mut Sim, error: *mut SimError) -> i32;
    fn cartesian_field_create(d: *const FieldDefinition, o: *const Options, out: *mut *mut Sim, error: *mut SimError) -> i32;
    fn cartesian_sim_run(sim: *mut Sim, max_steps: u64, run_state: *mut i32) -> i32;
    fn cartesian_sim_state(sim: *const Sim, first: usize, count: usize, out: *mut f64) -> i32;
    fn cartesian_sim_time(sim: *const Sim) -> f64;
    fn cartesian_sim_size(sim: *const Sim) -> usize;
    fn cartesian_sim_destroy(sim: *mut Sim);
}

const FINISHED: i32 = 1;
const EVENT: i32 = 2;

/// The slots of a field in the order of the interface.
const SLOTS: [&str; 10] = ["", "_x", "_y", "_z", "_xx", "_yy", "_zz", "_xy", "_xz", "_yz"];

fn compile(formulas: &[&str], names: &[&str]) -> Vec<Tape> {
    formulas
        .iter()
        .map(|text| {
            let reading = read_with_names(text, Notation::Text, names).unwrap_or_else(|e| panic!("{text}: {e}"));
            Tape::try_compile(&reading.expr, names).unwrap_or_else(|e| panic!("{text}: {e:?}"))
        })
        .collect()
}

fn views(tapes: &[Tape]) -> Vec<CartesianTapeView> {
    tapes.iter().map(|t| t.as_ffi_view()).collect()
}

fn options(method: i32, tolerance: f64) -> Options {
    let mut o = std::mem::MaybeUninit::uninit();
    let mut o = unsafe {
        cartesian_sim_default_options(o.as_mut_ptr());
        o.assume_init()
    };
    assert_eq!((o.method, o.output_mode, o.rel_tol, o.buffer_bytes, o.event_samples), (0, 1, 1e-6, 64 << 20, 8));
    o.method = method;
    o.output_mode = 0;
    o.rel_tol = tolerance;
    o.abs_tol = tolerance;
    o
}

/// Run until the simulation ends or stops; returns run state, time and unknowns.
fn run(sim: *mut Sim, status: i32, error: &SimError) -> (i32, f64, Vec<f64>) {
    let message = unsafe { CStr::from_ptr(error.message.as_ptr()) };
    assert_eq!(status, 0, "{message:?}");
    let mut state = -1;
    unsafe {
        assert_eq!(cartesian_sim_run(sim, 0, &mut state), 0);
        let mut y = vec![0.0; cartesian_sim_size(sim)];
        assert_eq!(cartesian_sim_state(sim, 0, y.len(), y.as_mut_ptr()), 0);
        let t = cartesian_sim_time(sim);
        cartesian_sim_destroy(sim);
        (state, t, y)
    }
}

fn no_error() -> SimError {
    SimError { status: -1, index: 0, message: [0; 248] }
}

#[test]
fn projectile_with_drag_stops_at_the_ground() {
    // Without drag the flight ends at t = 2 vy / g with x = vx t.
    let names = ["t", "x", "y", "vx", "vy", "g", "k"];
    let system = compile(&["vx", "vy", "-k vx sqrt(vx^2 + vy^2)", "-g - k vy sqrt(vx^2 + vy^2)"], &names);
    let ground = compile(&["y"], &names);
    let (system, ground) = (views(&system), views(&ground));
    let start = [0.0, 0.0, 3.0, 5.0];
    let mut ranges = Vec::new();
    for drag in [0.0, 0.1] {
        let parameters = [10.0, drag];
        let d = OdeDefinition {
            equations: system.as_ptr(),
            num_equations: 4,
            initial_values: start.as_ptr(),
            parameters: parameters.as_ptr(),
            num_parameters: 2,
            events: ground.as_ptr(),
            event_rules: &[-1, 1],
            num_events: 1,
            t_start: 0.0,
            t_end: 100.0,
        };
        let (mut sim, mut error) = (null_mut(), no_error());
        let status = unsafe { cartesian_ode_create(&d, &options(0, 1e-11), &mut sim, &mut error) };
        let (state, t, y) = run(sim, status, &error);
        assert_eq!(state, EVENT);
        if drag == 0.0 {
            assert!((t - 1.0).abs() < 1e-10 && (y[0] - 3.0).abs() < 1e-10, "{t} {y:?}");
        }
        ranges.push(y[0]);
    }
    assert!(ranges[1] < 0.9 * ranges[0]);
}

#[test]
fn stiff_reaction_with_both_methods() {
    let names = ["t", "a", "b", "c", "k"];
    let system = compile(&["-0.04 a + 10 b c", "0.04 a - 10 b c - k b^2", "k b^2"], &names);
    let system = views(&system);
    let (start, parameters) = ([1.0, 0.0, 0.0], [3000.0]);
    let mut ends = Vec::new();
    for method in [0, 1] {
        let d = OdeDefinition {
            equations: system.as_ptr(),
            num_equations: 3,
            initial_values: start.as_ptr(),
            parameters: parameters.as_ptr(),
            num_parameters: 1,
            events: null(),
            event_rules: null(),
            num_events: 0,
            t_start: 0.0,
            t_end: 10.0,
        };
        let (mut sim, mut error) = (null_mut(), no_error());
        let status = unsafe { cartesian_ode_create(&d, &options(method, 1e-9), &mut sim, &mut error) };
        let (state, t, y) = run(sim, status, &error);
        assert_eq!((state, t), (FINISHED, 10.0));
        assert!((y.iter().sum::<f64>() - 1.0).abs() < 1e-9);
        ends.push(y);
    }
    for (a, b) in ends[0].iter().zip(&ends[1]) {
        assert!((a - b).abs() < 1e-7, "{ends:?}");
    }
}

#[test]
fn typed_field_equations() {
    // Two fields u, v on a line: a damped wave u_t = v, v_t = c^2 u_xx - 2 d v with u = sin(x) exp(-d t) (...).
    let mut names: Vec<String> = ["t", "x", "y", "z"].map(String::from).to_vec();
    for field in ["u", "v"] {
        names.extend(SLOTS.map(|s| format!("{field}{s}")));
    }
    names.extend(["c".to_string(), "d".to_string()]);
    let names: Vec<&str> = names.iter().map(String::as_str).collect();
    let system = compile(&["v", "c^2 u_xx - 2 d v"], &names);
    let start = compile(&["sin(x)", "-d sin(x)"], &names);
    let (system, start) = (views(&system), views(&start));
    let (c, damping, n, end) = (1.5, 0.3, 200u64, 2.0);
    let definition = FieldDefinition {
        equations: system.as_ptr(),
        fluxes: null(),
        num_fields: 2,
        boundaries: [0; 12].as_ptr(),
        parameters: [c, damping].as_ptr(),
        num_parameters: 2,
        initial_expressions: start.as_ptr(),
        initial_values: null(),
        nodes: [n, 1, 1],
        origin: [0.0; 3],
        length: [2.0 * std::f64::consts::PI, 1.0, 1.0],
        t_start: 0.0,
        t_end: end,
        dimension: 1,
        reserved: 0,
    };
    let (mut sim, mut error) = (null_mut(), no_error());
    let status = unsafe { cartesian_field_create(&definition, &options(0, 1e-9), &mut sim, &mut error) };
    let (state, _, y) = run(sim, status, &error);
    assert_eq!(state, FINISHED);
    // The wave number of the difference quotient of sin(x) replaces 1.
    let h = 2.0 * std::f64::consts::PI / n as f64;
    let k = 2.0 / h * (0.5 * h).sin();
    let frequency = (c * c * k * k - damping * damping).sqrt();
    let amplitude = (-damping * end).exp() * (frequency * end).cos();
    for i in 0..n as usize {
        let exact = amplitude * (i as f64 * h).sin();
        assert!((y[i] - exact).abs() < 1e-7, "{i}: {} {exact}", y[i]);
    }
}

#[test]
fn diffusion_into_empty_space_with_a_flux() {
    // u_t = (u^4)_xx = (4 u^3 u_x)_x: the front moves outwards and the total stays.
    let mut names: Vec<String> = ["t", "x", "y", "z"].map(String::from).to_vec();
    names.extend(SLOTS.map(|slot| format!("u{slot}")));
    let names: Vec<&str> = names.iter().map(String::as_str).collect();
    let (rest, flux) = (compile(&["0"], &names), compile(&["4 u^3 u_x"], &names));
    let (rest, flux) = (views(&rest), views(&flux));
    let start: Vec<f64> = (0..101).map(|i: i32| if (i - 50).abs() <= 5 { 1.0 } else { 0.0 }).collect();
    let definition = FieldDefinition {
        equations: rest.as_ptr(),
        fluxes: flux.as_ptr(),
        num_fields: 1,
        boundaries: [2; 6].as_ptr(),
        parameters: null(),
        num_parameters: 0,
        initial_expressions: null(),
        initial_values: start.as_ptr(),
        nodes: [101, 1, 1],
        origin: [-10.0, 0.0, 0.0],
        length: [20.0, 1.0, 1.0],
        t_start: 0.0,
        t_end: 20.0,
        dimension: 1,
        reserved: 0,
    };
    let (mut sim, mut error) = (null_mut(), no_error());
    let status = unsafe { cartesian_field_create(&definition, &options(0, 1e-6), &mut sim, &mut error) };
    let (state, _, u) = run(sim, status, &error);
    assert_eq!(state, FINISHED);
    assert!((u.iter().sum::<f64>() - 11.0).abs() < 1e-9);
    assert!(u[60] > 0.1 && u[40] > 0.1 && u[90].abs() < 1e-6, "{} {} {}", u[40], u[60], u[90]);
}
