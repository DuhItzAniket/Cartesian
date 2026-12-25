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
    CartesianTapeView, Complex64, CostModel, DatasetGenConfig, DatasetGenerator,
    ParametricSurface3D, SymplecticSummary, Tape, check_cauchy_riemann, derive_euler_lagrange,
    integrate_verified, parse_expr, parse_implicit, simplify_certified,
    winding_number_zeros_minus_poles,
};
use ordinate::{
    SingularityKind, certified_plot_2d, complex_domain_plot, solve_direct_manipulation,
};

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

fn run_export_dataset(args: &[String]) {
    let mut num_samples: usize = 1000;
    let mut out_path = String::from("/tmp/cartesian_rust_dataset.jsonl");
    let mut out_dir: Option<String> = None;
    let mut num_shards: usize = 1;
    let mut seed: u64 = 0xCA7E_51A4_2026_0013;
    let mut json_summary = false;

    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--num-samples" if i + 1 < args.len() => {
                num_samples = args[i + 1].parse().expect("invalid --num-samples integer");
                i += 2;
            }
            "--out" if i + 1 < args.len() => {
                out_path = args[i + 1].clone();
                i += 2;
            }
            "--out-dir" if i + 1 < args.len() => {
                out_dir = Some(args[i + 1].clone());
                i += 2;
            }
            "--shards" if i + 1 < args.len() => {
                num_shards = args[i + 1].parse().expect("invalid --shards integer");
                i += 2;
            }
            "--seed" if i + 1 < args.len() => {
                seed = args[i + 1].parse().expect("invalid --seed u64");
                i += 2;
            }
            "--json-summary" => {
                json_summary = true;
                i += 1;
            }
            other => {
                eprintln!("Unknown argument for export-dataset: {}", other);
                std::process::exit(2);
            }
        }
    }

    let mut generator = DatasetGenerator::new(DatasetGenConfig {
        seed,
        num_points: 64,
        ..DatasetGenConfig::default()
    });

    if let Some(dir_str) = out_dir {
        let dir_path = std::path::Path::new(&dir_str);
        let stats = generator
            .export_sharded_dataset(num_samples, num_shards, dir_path)
            .expect("failed to export sharded dataset");
        if json_summary {
            println!(
                "{{\n  \"num_samples\": {},\n  \"num_shards\": {},\n  \"disambiguate_tasks\": true,\n  \"explicit_1d\": {},\n  \"implicit_2d\": {},\n  \"symbolic_diff\": {},\n  \"total_bytes\": {},\n  \"total_mb\": {:.4},\n  \"elapsed_secs\": {:.6},\n  \"samples_per_sec\": {:.2},\n  \"projected_1m_secs\": {:.2},\n  \"projected_10m_secs\": {:.2}\n}}",
                stats.num_samples,
                stats.num_shards,
                stats.explicit_1d,
                stats.implicit_2d,
                stats.symbolic_diff,
                stats.total_bytes,
                (stats.total_bytes as f64) / (1024.0 * 1024.0),
                stats.elapsed_secs,
                stats.samples_per_sec,
                stats.projected_1m_secs,
                stats.projected_10m_secs
            );
        } else {
            println!(
                "[abscissa] exported {} disambiguated samples across {} shards -> {} ({:.2} MB) in {:.3}s ({:.1} samples/s | proj 1M: {:.1}s, 10M: {:.1}s)",
                stats.num_samples,
                stats.num_shards,
                dir_str,
                (stats.total_bytes as f64) / (1024.0 * 1024.0),
                stats.elapsed_secs,
                stats.samples_per_sec,
                stats.projected_1m_secs,
                stats.projected_10m_secs
            );
        }
        return;
    }

    let file = std::fs::File::create(&out_path).expect("failed to create output JSONL file");
    let mut writer = std::io::BufWriter::with_capacity(256 * 1024, file);
    let stats = generator
        .export_jsonl_dataset(num_samples, &mut writer)
        .expect("failed to export dataset");

    if json_summary {
        println!(
            "{{\n  \"num_samples\": {},\n  \"explicit_1d\": {},\n  \"implicit_2d\": {},\n  \"symbolic_diff\": {},\n  \"total_bytes\": {},\n  \"total_mb\": {:.4},\n  \"elapsed_secs\": {:.6},\n  \"samples_per_sec\": {:.2},\n  \"projected_1m_secs\": {:.2},\n  \"projected_10m_secs\": {:.2}\n}}",
            stats.num_samples,
            stats.explicit_1d,
            stats.implicit_2d,
            stats.symbolic_diff,
            stats.total_bytes,
            (stats.total_bytes as f64) / (1024.0 * 1024.0),
            stats.elapsed_secs,
            stats.samples_per_sec,
            stats.projected_1m_secs,
            stats.projected_10m_secs
        );
    } else {
        println!(
            "[abscissa] exported {} disambiguated samples ({} explicit_1d, {} implicit_2d, {} symbolic_diff) -> {} ({:.2} MB) in {:.3}s ({:.1} samples/s | proj 1M: {:.1}s, 10M: {:.1}s)",
            stats.num_samples,
            stats.explicit_1d,
            stats.implicit_2d,
            stats.symbolic_diff,
            out_path,
            (stats.total_bytes as f64) / (1024.0 * 1024.0),
            stats.elapsed_secs,
            stats.samples_per_sec,
            stats.projected_1m_secs,
            stats.projected_10m_secs
        );
    }
}

fn main() {
    let cli_args: Vec<String> = std::env::args().skip(1).collect();
    if let Some(first) = cli_args.first() {
        if first == "export-dataset" {
            run_export_dataset(&cli_args[1..]);
            return;
        }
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
    let cert_wire = cert.to_axioma_format();
    match verify_in_lean_axioma(&cert_wire) {
        Ok(msg) => println!("[axioma]   {}", msg),
        Err(err) => panic!("Lean 4 Axioma verification failed: {}", err),
    }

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
