//! End-to-End Polyglot Verification Driver for Project Cartesian:
//!   Axis 1 (`Abscissa`, Rust)     -> Parse, E-Graph Simplify + Certificate, Euler-Lagrange, SSA Tape, WGSL
//!   Axis 2 (`Ordinate`, Rust)     -> Certified 2D Interval Quadtree + Direct-Manipulation Jacobian Inversion
//!   Axis 3 (`Applicate`, C++23)   -> Zero-copy C-ABI Yoshida-4 Symplectic Integration (100,000 steps)
//!   Axis 4 (`Spissitude`, C++23)  -> 4D SO(4) Rotation & Minkowski Lorentz Boost Invariance
//!   Axis 5 (`Axioma`, Lean 4)     -> Kernel-Verified Translation Validation of Abscissa's Rewrite Certificate

use std::io::Write;
use std::path::PathBuf;
use std::process::{Command, Stdio};

use abscissa::{
    CartesianTapeView, CostModel, SymplecticSummary, Tape, derive_euler_lagrange, parse_expr,
    parse_implicit, simplify_certified,
};
use ordinate::{certified_plot_2d, solve_direct_manipulation};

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

fn verify_in_lean_axioma(cert_text: &str) -> Result<String, String> {
    let exe = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../axioma/.lake/build/bin/axioma-check");
    if !exe.exists() {
        return Err(format!(
            "axioma-check binary not found at {} (run `lake build` in engines/axioma)",
            exe.display()
        ));
    }
    let mut child = Command::new(&exe)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| format!("failed to spawn axioma-check: {}", e))?;

    child
        .stdin
        .as_mut()
        .unwrap()
        .write_all(cert_text.as_bytes())
        .map_err(|e| format!("failed to write certificate to axioma-check: {}", e))?;

    let output = child
        .wait_with_output()
        .map_err(|e| format!("failed to wait on axioma-check: {}", e))?;

    if output.status.success() {
        Ok(String::from_utf8_lossy(&output.stdout).trim().to_string())
    } else {
        Err(String::from_utf8_lossy(&output.stderr).trim().to_string())
    }
}

fn main() {
    println!("==================================================================");
    println!("  PROJECT CARTESIAN — 6-AXIS POLYGLOT VERIFICATION PIPELINE");
    println!("  Rust (Abscissa/Ordinate) + C++23 (Applicate/Spissitude) + Lean 4 (Axioma)");
    println!("==================================================================\n");

    // ------------------------------------------------------------------
    // 1. Axis 1 (Abscissa, Rust) + Axis 5 (Axioma, Lean 4):
    //    E-Graph Interval-Tightening + Machine-Checked Lean 4 Certificate
    // ------------------------------------------------------------------
    let raw_alg = parse_expr("x * y + x * z + (a - a)").unwrap();
    let cert = simplify_certified(&raw_alg, CostModel::IntervalTight, 1024);
    assert!(cert.verify_locally(), "local Rust check failed!");
    println!("[Axis 1: Abscissa] Original:  {}", cert.original);
    println!("[Axis 1: Abscissa] Optimized: {} (var occurrences: {} -> {})",
        cert.optimized,
        cert.original.var_occurrences(),
        cert.optimized.var_occurrences()
    );
    let cert_wire = cert.to_axioma_format();
    match verify_in_lean_axioma(&cert_wire) {
        Ok(msg) => println!("[Axis 5: Axioma (Lean 4)] {}", msg),
        Err(err) => panic!("Lean 4 Axioma verification failed: {}", err),
    }

    // ------------------------------------------------------------------
    // 2. Axis 1 (Abscissa) -> Axis 3 (Applicate, C++23):
    //    Symbolic Euler-Lagrange -> Zero-Copy SSA Tape -> 100k Yoshida-4 Steps
    // ------------------------------------------------------------------
    let lag = parse_expr("0.5 * dq^2 - (1 - cos(q))").unwrap();
    let mech = derive_euler_lagrange(&lag, "q", "dq", "ddq");
    println!("\n[Axis 1: Abscissa] Nonlinear Pendulum Lagrangian: L = {}", mech.lagrangian);
    println!("[Axis 1: Abscissa] Derived Momentum:      p   = {}", mech.momentum);
    println!("[Axis 1: Abscissa] Derived Acceleration:  ddq = {}", mech.acceleration);
    println!("[Axis 1: Abscissa] Noether ∂L/∂t = 0 ?:   {}", mech.energy_conserved_symbolically);

    let kinetic_tape = Tape::compile(&parse_expr("0.5 * p^2").unwrap(), &["p"]);
    let potential_tape = Tape::compile(&parse_expr("1 - cos(q)").unwrap(), &["q"]);
    let t_view = kinetic_tape.as_ffi_view();
    let v_view = potential_tape.as_ffi_view();

    // Cross-check scalar parity between Rust Abscissa and C++23 Applicate
    let test_q = [1.2345];
    let rust_v = potential_tape.eval_scalar(&test_q);
    let cpp_v = unsafe { cartesian_applicate_eval_scalar(&v_view, test_q.as_ptr(), 1) };
    assert!((rust_v - cpp_v).abs() < 1e-15, "Rust vs C++23 VM mismatch!");

    let sim = unsafe { cartesian_applicate_yoshida4(&t_view, &v_view, 1.5, 0.25, 0.005, 100_000) };
    println!(
        "[Axis 3: Applicate (C++23)] 100,000 Yoshida-4 steps: E0={:.12}, Ef={:.12}, max_drift={:.3e}",
        sim.initial_energy, sim.final_energy, sim.max_energy_drift
    );
    assert!(sim.max_energy_drift < 1e-10, "symplectic energy drift too high!");

    // ------------------------------------------------------------------
    // 3. Axis 2 (Ordinate, Rust):
    //    Certified Zero-Sign-Change Plot + Direct Manipulation Jacobian Inversion
    // ------------------------------------------------------------------
    let tricky_curve = parse_implicit("(x^2 + y^2 - 9)^2 = 0").unwrap();
    let curve_tape = Tape::compile(&tricky_curve, &["x", "y"]);
    let plot = certified_plot_2d(&curve_tape, (-4.0, 4.0), (-4.0, 4.0), 6);
    println!(
        "\n[Axis 2: Ordinate] Certified plot of (x^2+y^2-9)^2 = 0: {} proved-empty tiles pruned, {} boundary cells detected",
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
        "[Axis 2: Ordinate] Bidirectional Grab-and-Bend LM fit: a={:.6}, b={:.6}, c={:.6} (residual={:.2e}, iters={})",
        dm.params[0], dm.params[1], dm.params[2], dm.residual_norm_sq, dm.iterations
    );
    assert!(dm.residual_norm_sq < 1e-16);

    // ------------------------------------------------------------------
    // 4. Axis 4 (Spissitude, C++23):
    //    4D SO(4) Norm Preservation & Minkowski Spacetime Interval Invariance
    // ------------------------------------------------------------------
    let v4 = CartesianVec4 { x: 1.0, y: 2.0, z: 3.0, w: 4.0 };
    let v4_rot = unsafe { cartesian_spissitude_rotate_so4(v4, 0.7, 1.1, 0.4) };
    let norm0 = v4.x * v4.x + v4.y * v4.y + v4.z * v4.z + v4.w * v4.w;
    let norm1 = v4_rot.x * v4_rot.x + v4_rot.y * v4_rot.y + v4_rot.z * v4_rot.z + v4_rot.w * v4_rot.w;
    assert!((norm0 - norm1).abs() < 1e-13);

    let event = CartesianVec4 { x: 2.0, y: -1.0, z: 0.5, w: 5.0 }; // ct=5.0
    let boosted = unsafe { cartesian_spissitude_lorentz_boost_x(event, 0.8) };
    let ds2_before = unsafe { cartesian_spissitude_minkowski_interval_sq(event) };
    let ds2_after = unsafe { cartesian_spissitude_minkowski_interval_sq(boosted) };
    assert!((ds2_before - ds2_after).abs() < 1e-13);
    println!(
        "\n[Axis 4: Spissitude (C++23)] SO(4) norm drift={:.2e} | Lorentz (beta=0.8) ds^2 before={:.8}, after={:.8}",
        (norm0 - norm1).abs(),
        ds2_before,
        ds2_after
    );

    println!("\nALL POLYGLOT AXES VERIFIED SUCCESSFULLY.");
}
