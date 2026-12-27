//! Command-line program of Project Cartesian; `USAGE` lists the subcommands.
//!
//! Without arguments it runs one example through every engine and checks the results:
//!   Abscissa (Rust)     parsing, simplification with a certificate, Euler-Lagrange equations, tapes
//!   Ordinate (Rust)     interval plot of a curve without a sign change, curve fitting
//!   Applicate (C++23)   100,000 Yoshida-4 steps on tapes compiled in Rust, read without a copy
//!   Spissitude (C++23)  one rotation of four-space and one Lorentz boost
//!   Axioma (Lean 4)     the certificate, checked by `axioma-check`

mod bfs_baseline;
mod compare;
mod eval;
mod export;
mod fuzz;

use abscissa::{
    AxiomaChecker, CartesianTapeView, Complex64, CostModel,
    ParametricSurface3D, SymplecticSummary, Tape, check_cauchy_riemann, derive_euler_lagrange,
    integrate_verified, parse_expr, parse_implicit, simplify_certified,
    winding_number_zeros_minus_poles,
};
use ordinate::{
    SingularityKind, certified_plot_2d, complex_domain_plot, solve_direct_manipulation,
};

const USAGE: &str = "usage: cartesian-cli [COMMAND [ARGUMENTS]]

Commands:
  eval               value, derivative and enclosure of an expression in x, as JSON
  export-dataset     generate training records
  fuzz-certificates  check generated and altered certificates with the Lean checker
  compare-search     compare the e-graph with a breadth-first search over whole expressions
  help               this text; 'cartesian-cli COMMAND --help' describes a command

Without a command, one example runs through all engines and the results are checked. This needs the
Lean checker: run 'lake build' in engines/axioma first.";

type Command = (&'static str, &'static str, fn(&[String]) -> i32);

const COMMANDS: [Command; 4] = [
    ("eval", eval::USAGE, eval::run),
    ("export-dataset", export::USAGE, export::run),
    ("fuzz-certificates", fuzz::USAGE, fuzz::run),
    ("compare-search", compare::USAGE, compare::run),
];

/// Runs a subcommand and returns the exit status.
fn dispatch(command: &str, args: &[String]) -> i32 {
    if matches!(command, "help" | "--help" | "-h") {
        println!("{USAGE}");
        return 0;
    }
    let Some((_, usage, run)) = COMMANDS.iter().find(|(name, _, _)| *name == command) else {
        eprintln!("cartesian-cli: unknown command '{command}'\n{USAGE}");
        return 2;
    };
    if args.first().is_some_and(|a| a == "help") || args.iter().any(|a| a == "--help" || a == "-h") {
        println!("{usage}");
        return 0;
    }
    run(args)
}

#[repr(C)]
#[derive(Debug, Clone, Copy)]
struct CartesianVec4 {
    x: f64,
    y: f64,
    z: f64,
    w: f64,
}

unsafe extern "C" {
    fn cartesian_applicate_eval_scalar(
        tape: *const CartesianTapeView,
        inputs: *const f64,
        num_inputs: usize,
    ) -> f64;

    fn cartesian_applicate_yoshida4(
        kinetic_p_tape: *const CartesianTapeView,
        potential_q_tape: *const CartesianTapeView,
        q0: f64,
        p0: f64,
        dt: f64,
        steps: u64,
    ) -> SymplecticSummary;

    fn cartesian_spissitude_rotate_so4(
        v: CartesianVec4,
        angle_xy: f64,
        angle_xw: f64,
        angle_zw: f64,
    ) -> CartesianVec4;

    fn cartesian_spissitude_lorentz_boost_x(
        spacetime_ct_xyz: CartesianVec4,
        beta: f64,
    ) -> CartesianVec4;

    fn cartesian_spissitude_minkowski_interval_sq(spacetime_ct_xyz: CartesianVec4) -> f64;
}

fn main() {
    let cli_args: Result<Vec<String>, _> = std::env::args_os().skip(1).map(|arg| arg.into_string()).collect();
    let cli_args = cli_args.unwrap_or_else(|arg| {
        eprintln!("cartesian-cli: the argument {arg:?} is not valid UTF-8");
        std::process::exit(2)
    });
    if let Some((command, rest)) = cli_args.split_first() {
        std::process::exit(dispatch(command, rest));
    }

    println!("Cartesian polyglot verification driver (Rust / C++23 / Lean 4)");
    println!("--------------------------------------------------------------");

    // 1. Axis 1 (Abscissa) + Axis 5 (Axioma, Lean 4):
    //    E-Graph Interval-Tightening + Machine-Checked Lean 4 Certificate
    let raw_alg = parse_expr("x * y + x * z + (a - a)").unwrap();
    let cert = simplify_certified(&raw_alg, CostModel::IntervalTight, 1024);
    assert!(cert.verify_locally(), "local Rust check failed");
    println!(
        "[abscissa] rewrite: {} -> {} (var occurrences: {} -> {})",
        cert.original,
        cert.optimized,
        cert.original.var_occurrences(),
        cert.optimized.var_occurrences()
    );
    let checker = AxiomaChecker::locate().unwrap_or_else(|e| panic!("{}", e));
    let checked = checker
        .verify(&cert)
        .unwrap_or_else(|e| panic!("Lean 4 Axioma verification failed: {}", e));
    assert!(checked.is_lean_verified());
    println!(
        "[axioma]   accepted by {} ({} steps)",
        checker.path().display(),
        checked.certificate().steps.len()
    );

    // 2. Axis 1 (Abscissa): Differential Geometry & Verified Symbolic Integration
    let sphere = ParametricSurface3D::new(
        parse_expr("sin(u) * cos(v)").unwrap(),
        parse_expr("sin(u) * sin(v)").unwrap(),
        parse_expr("cos(u)").unwrap(),
        "u",
        "v",
    );
    let (_form, metric) = sphere.compile_metric();
    let m = metric.eval(1.0, 0.7);
    assert!((m.e - 1.0).abs() < 1e-12 && m.f.abs() < 1e-12 && (m.gaussian_curvature - 1.0).abs() < 1e-11);
    let anti = integrate_verified(&parse_expr("3 * x^2 + sin(2 * x)").unwrap(), "x")
        .expect("verified symbolic integral failed");
    println!(
        "[abscissa] diff_geom unit sphere: E={:.6}, F={:.6}, G={:.6}, K={:.6} | integral={}",
        m.e, m.f, m.g, m.gaussian_curvature, anti
    );

    // 3. Axis 1 (Abscissa) + Axis 2 (Ordinate): Holomorphic Complex Analysis & Domain Coloring
    let z_poly = parse_expr("z^3 - 1").unwrap();
    let z_tape = Tape::compile(&z_poly, &["z"]);
    let cr = check_cauchy_riemann(&z_tape, Complex64::new(0.8, -0.6), 1e-6, 1e-6);
    assert!(cr.is_holomorphic);
    let winding = winding_number_zeros_minus_poles(&z_tape, Complex64::zero(), 2.0, 128);
    assert!((winding - 3.0).abs() < 1e-10);
    let cplot = complex_domain_plot(&z_tape, (-2.0, 2.0), (-2.0, 2.0), 36, 36);
    let zero_count = cplot
        .candidates
        .iter()
        .filter(|c| c.kind == SingularityKind::Zero)
        .count();
    assert_eq!(zero_count, 3);
    println!(
        "[complex]  z^3 - 1: Cauchy-Riemann residual={:.2e}, Argument Principle N-P={:.6}, detected_zeros={}",
        cr.residual, winding, zero_count
    );

    // 4. Axis 1 (Abscissa) -> Axis 3 (Applicate, C++23):
    //    Symbolic Euler-Lagrange -> Zero-Copy SSA Tape -> 100k Yoshida-4 Steps
    let lag = parse_expr("0.5 * dq^2 - (1 - cos(q))").unwrap();
    let mech = derive_euler_lagrange(&lag, "q", "dq", "ddq");
    println!(
        "[abscissa] pendulum EOM: p = {}, ddq = {}, dL/dt == 0: {}",
        mech.momentum, mech.acceleration, mech.energy_conserved_symbolically
    );

    let kinetic_tape = Tape::compile(&parse_expr("0.5 * p^2").unwrap(), &["p"]);
    let potential_tape = Tape::compile(&parse_expr("1 - cos(q)").unwrap(), &["q"]);
    let t_view = kinetic_tape.as_ffi_view();
    let v_view = potential_tape.as_ffi_view();

    let test_q = [1.2345];
    let rust_v = potential_tape.eval_scalar(&test_q);
    let cpp_v = unsafe { cartesian_applicate_eval_scalar(&v_view, test_q.as_ptr(), 1) };
    assert!((rust_v - cpp_v).abs() < 1e-15, "Rust vs C++23 VM mismatch");

    let sim = unsafe { cartesian_applicate_yoshida4(&t_view, &v_view, 1.5, 0.25, 0.005, 100_000) };
    println!(
        "[applicate] 100,000 Yoshida-4 steps: E0={:.12}, Ef={:.12}, max_drift={:.3e}",
        sim.initial_energy, sim.final_energy, sim.max_energy_drift
    );
    assert!(sim.max_energy_drift < 1e-10, "symplectic energy drift too high");

    // 5. Axis 2 (Ordinate, Rust):
    //    Certified Zero-Sign-Change Plot + Direct Manipulation Jacobian Inversion
    let tricky_curve = parse_implicit("(x^2 + y^2 - 9)^2 = 0").unwrap();
    let curve_tape = Tape::compile(&tricky_curve, &["x", "y"]);
    let plot = certified_plot_2d(&curve_tape, (-4.0, 4.0), (-4.0, 4.0), 6);
    println!(
        "[ordinate] certified plot (x^2+y^2-9)^2=0: pruned_tiles={}, boundary_cells={}",
        plot.proved_pruned_tiles, plot.active_boundary_cells
    );
    assert!(plot.active_boundary_cells > 0);

    let param_curve = parse_implicit("y = a * sin(b * x) + c").unwrap();
    let param_tape = Tape::compile(&param_curve, &["x", "y", "a", "b", "c"]);
    let targets: Vec<(f64, f64)> = [0.0f64, 0.5, 1.0, 1.5, 2.0]
        .iter()
        .map(|&x| (x, 2.5 * (1.8 * x).sin() - 0.7))
        .collect();
    let dm = solve_direct_manipulation(&param_tape, &targets, &[1.0, 1.0, 0.0], &[false, false, false], 40);
    println!(
        "[ordinate] direct manipulation LM: a={:.6}, b={:.6}, c={:.6} (residual={:.2e}, iters={})",
        dm.params[0], dm.params[1], dm.params[2], dm.residual_norm_sq, dm.iterations
    );
    assert!(dm.residual_norm_sq < 1e-16);

    // 6. Axis 4 (Spissitude, C++23):
    //    4D SO(4) Norm Preservation & Minkowski Spacetime Interval Invariance
    let v4 = CartesianVec4 { x: 1.0, y: 2.0, z: 3.0, w: 4.0 };
    let v4_rot = unsafe { cartesian_spissitude_rotate_so4(v4, 0.7, 1.1, 0.4) };
    let norm0 = v4.x * v4.x + v4.y * v4.y + v4.z * v4.z + v4.w * v4.w;
    let norm1 = v4_rot.x * v4_rot.x + v4_rot.y * v4_rot.y + v4_rot.z * v4_rot.z + v4_rot.w * v4_rot.w;
    assert!((norm0 - norm1).abs() < 1e-13);

    let event = CartesianVec4 { x: 2.0, y: -1.0, z: 0.5, w: 5.0 };
    let boosted = unsafe { cartesian_spissitude_lorentz_boost_x(event, 0.8) };
    let ds2_before = unsafe { cartesian_spissitude_minkowski_interval_sq(event) };
    let ds2_after = unsafe { cartesian_spissitude_minkowski_interval_sq(boosted) };
    assert!((ds2_before - ds2_after).abs() < 1e-13);
    println!(
        "[spissitude] SO(4) norm_drift={:.2e} | Lorentz (beta=0.8) ds^2={:.8} -> {:.8}",
        (norm0 - norm1).abs(),
        ds2_before,
        ds2_after
    );

    println!("Verification complete: all polyglot axes passed.");
}
