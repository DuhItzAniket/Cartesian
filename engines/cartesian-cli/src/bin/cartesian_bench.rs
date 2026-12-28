//! Benchmark suite for Project Cartesian (Rust, C++23 and Lean 4).
//!
//!     cartesian_bench [OUTPUT.json]
//!
//! Writes the measurements as JSON to OUTPUT.json, or only prints the tables if no path is given.
//! `scripts/compare_results.py` compares such a file with the published
//! `benchmarks/results/rust_and_lean_benchmarks.json`, which this program never changes by itself.
//!
//!   - Ablation 1: Proof-Carrying E-Graph Interval Tightening (`Abscissa` + `Ordinate` + Lean 4 `Axioma`)
//!   - Ablation 2: Fidget Spatial Tape Specialization (`Abscissa` + `Ordinate`)
//!   - Ablation 3: Bidirectional Differentiable Direct Manipulation (`Ordinate` LM)
//!   - Benchmark 4: Zero-Copy Rust vs C++23 SSA Tape Throughput & Rust Synthetic Dataset Generation
//!   - Benchmark 5: Parametric Differential Geometry & Complex Analysis / Domain Coloring

use std::fs;
use std::hint::black_box;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::Instant;

use abscissa::{
    AxiomaChecker, CartesianTapeView, Complex64, CostModel, DatasetGenConfig, DatasetGenerator, Domain, Expr, Interval,
    ParametricSurface3D, RewriteCertificate, Tape, check_cauchy_riemann, parse_expr, parse_implicit,
    simplify_certified, winding_number_zeros_minus_poles,
};
use ordinate::{
    CellClass, CertifiedPlotResult, QuadCell, SingularityKind, certified_plot_2d,
    complex_domain_plot, solve_direct_manipulation,
};

unsafe extern "C" {
    fn cartesian_applicate_eval_scalar(
        tape: *const CartesianTapeView,
        inputs: *const f64,
        num_inputs: usize,
    ) -> f64;
}

// ============================================================================
// Helpers: JSON escaping, Lean 4 Axioma bridge, and unspecialized quadtree
// ============================================================================

fn json_escape(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 4);
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out
}

fn fmt_opt_usize(v: Option<usize>) -> String {
    match v {
        Some(n) => n.to_string(),
        None => "null".to_string(),
    }
}

fn fmt_opt_f64(v: Option<f64>) -> String {
    match v {
        Some(x) if x.is_finite() => format!("{:.6}", x),
        _ => "null".to_string(),
    }
}

fn repo_root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .expect("engines/")
        .parent()
        .expect("repo root")
        .to_path_buf()
}

/// The Lean checker, built with Lake first if it is not installed or built yet.
fn axioma_checker(root: &Path) -> AxiomaChecker {
    if let Ok(checker) = AxiomaChecker::locate() {
        return checker;
    }
    let home = std::env::var("HOME").unwrap_or_default();
    let old_path = std::env::var("PATH").unwrap_or_default();
    let status = Command::new("lake")
        .arg("build")
        .current_dir(root.join("engines/axioma"))
        .env("PATH", format!("{}/.elan/bin:{}", home, old_path))
        .status()
        .expect("failed to invoke `lake build` for engines/axioma");
    assert!(status.success(), "lake build failed in engines/axioma");
    AxiomaChecker::locate().unwrap_or_else(|e| panic!("{}", e))
}

/// Lean verdict on a certificate and the wall time of the checker process.
fn replay_in_lean(checker: &AxiomaChecker, cert: &RewriteCertificate) -> (bool, f64, String) {
    let t0 = Instant::now();
    let result = checker.verify(cert);
    let elapsed_ms = t0.elapsed().as_secs_f64() * 1e3;
    match result {
        Ok(checked) => (checked.is_lean_verified(), elapsed_ms, String::new()),
        Err(e) => (false, elapsed_ms, e.to_string()),
    }
}

/// Lean acceptance on expressions that were not chosen by hand. Ablation 1 uses twelve integer
/// polynomials, which says nothing about expressions with fractions or transcendental functions.
struct LeanSampleCoverage {
    seed: u64,
    expressions: usize,
    with_steps: usize,
    lean_accepted: usize,
}

fn run_lean_sample(checker: &AxiomaChecker) -> LeanSampleCoverage {
    let seed = 2026;
    let expressions = 300;
    let config = DatasetGenConfig { seed, num_points: 16, ..DatasetGenConfig::default() };
    let certs: Vec<RewriteCertificate> = DatasetGenerator::new(config)
        .gen_batch(expressions)
        .iter()
        .map(|s| simplify_certified(&s.expr, CostModel::IntervalTight, 256))
        .filter(|c| !c.steps.is_empty())
        .collect();
    let lean_accepted = certs.iter().filter(|c| checker.verify(c).is_ok()).count();
    println!(
        "  Random generator sample: {} of {} non-trivial certificates accepted by Lean ({} expressions)",
        lean_accepted,
        certs.len(),
        expressions
    );
    LeanSampleCoverage { seed, expressions, with_steps: certs.len(), lean_accepted }
}

/// Exact mirror of `ordinate::certified_plot_2d`, WITHOUT calling `tape.specialize_for_trace`.
fn certified_plot_2d_unspecialized(
    tape: &Tape,
    x_bounds: (f64, f64),
    y_bounds: (f64, f64),
    max_depth: u32,
) -> CertifiedPlotResult {
    let mut result = CertifiedPlotResult {
        cells: Vec::new(),
        proved_pruned_tiles: 0,
        active_boundary_cells: 0,
        total_interval_evals: 0,
    };

    fn recurse(
        tape: &Tape,
        x0: f64,
        x1: f64,
        y0: f64,
        y1: f64,
        depth: u32,
        max_depth: u32,
        out: &mut CertifiedPlotResult,
    ) {
        out.total_interval_evals += 1;
        let (iv, _trace, domain) = tape.eval_interval_decorated(&[Interval::new(x0, x1), Interval::new(y0, y1)]);
        if iv.strictly_positive() {
            out.proved_pruned_tiles += 1;
            out.cells.push(QuadCell {
                x0,
                x1,
                y0,
                y1,
                depth,
                class: CellClass::ProvedPositive,
                defined: domain == Domain::Everywhere,
                specialized_tape_len: tape.instrs.len(),
            });
            return;
        }
        if iv.strictly_negative() {
            out.proved_pruned_tiles += 1;
            out.cells.push(QuadCell {
                x0,
                x1,
                y0,
                y1,
                depth,
                class: CellClass::ProvedNegative,
                defined: domain == Domain::Everywhere,
                specialized_tape_len: tape.instrs.len(),
            });
            return;
        }
        if depth >= max_depth {
            out.active_boundary_cells += 1;
            out.cells.push(QuadCell {
                x0,
                x1,
                y0,
                y1,
                depth,
                class: CellClass::ActiveBoundary,
                defined: domain == Domain::Everywhere,
                specialized_tape_len: tape.instrs.len(),
            });
            return;
        }
        let xm = 0.5 * (x0 + x1);
        let ym = 0.5 * (y0 + y1);
        recurse(tape, x0, xm, y0, ym, depth + 1, max_depth, out);
        recurse(tape, xm, x1, y0, ym, depth + 1, max_depth, out);
        recurse(tape, x0, xm, ym, y1, depth + 1, max_depth, out);
        recurse(tape, xm, x1, ym, y1, depth + 1, max_depth, out);
    }

    recurse(
        tape,
        x_bounds.0,
        x_bounds.1,
        y_bounds.0,
        y_bounds.1,
        0,
        max_depth,
        &mut result,
    );
    result
}

/// Collect specialized leaf tapes for active boundary cells (used to benchmark Fidget's pixel rasterization speedup).
fn collect_specialized_boundary_leaves(
    tape: &Tape,
    x_bounds: (f64, f64),
    y_bounds: (f64, f64),
    max_depth: u32,
) -> Vec<(f64, f64, f64, f64, Tape)> {
    let mut leaves = Vec::new();
    fn recurse(
        tape: &Tape,
        x0: f64,
        x1: f64,
        y0: f64,
        y1: f64,
        depth: u32,
        max_depth: u32,
        leaves: &mut Vec<(f64, f64, f64, f64, Tape)>,
    ) {
        let (iv, trace) = tape.eval_interval(&[Interval::new(x0, x1), Interval::new(y0, y1)]);
        if iv.strictly_positive() || iv.strictly_negative() {
            return;
        }
        let sub_tape = tape.specialize_for_trace(&trace);
        if depth >= max_depth {
            leaves.push((x0, x1, y0, y1, sub_tape));
            return;
        }
        let xm = 0.5 * (x0 + x1);
        let ym = 0.5 * (y0 + y1);
        recurse(&sub_tape, x0, xm, y0, ym, depth + 1, max_depth, leaves);
        recurse(&sub_tape, xm, x1, y0, ym, depth + 1, max_depth, leaves);
        recurse(&sub_tape, x0, xm, ym, y1, depth + 1, max_depth, leaves);
        recurse(&sub_tape, xm, x1, ym, y1, depth + 1, max_depth, leaves);
    }
    recurse(
        tape,
        x_bounds.0,
        x_bounds.1,
        y_bounds.0,
        y_bounds.1,
        0,
        max_depth,
        &mut leaves,
    );
    leaves
}

// ============================================================================
// Ablation 1: Proof-Carrying E-Graph Interval Tightening + Lean 4 Axioma
// ============================================================================

struct Ablation1Row {
    name: &'static str,
    original_expr: String,
    optimized_expr: String,
    is_implicit_2d: bool,
    orig_nodes: usize,
    opt_nodes: usize,
    orig_var_occ: usize,
    opt_var_occ: usize,
    cert_steps: usize,
    egraph_ms: f64,
    local_verified: bool,
    lean_verified: bool,
    lean_replay_ms: f64,
    orig_box_width: f64,
    opt_box_width: f64,
    box_width_reduction_pct: f64,
    orig_interval_evals: Option<usize>,
    opt_interval_evals: Option<usize>,
    interval_eval_reduction_pct: Option<f64>,
    orig_active_boundary_cells: Option<usize>,
    opt_active_boundary_cells: Option<usize>,
    boundary_cell_reduction_pct: Option<f64>,
    orig_proved_pruned_tiles: Option<usize>,
    opt_proved_pruned_tiles: Option<usize>,
}

fn run_ablation_1(checker: &AxiomaChecker) -> Vec<Ablation1Row> {
    let cases: [(&str, &str, bool); 12] = [
        ("distributive_factor_3var", "x * y + x * z", false),
        ("cancel_and_factor_4var", "x * y + x * z + (a - a)", false),
        ("nested_factor_3var", "(x * x + x * y) + x * z", false),
        ("identity_cancel_factor_4var", "((x + 0) * 1 - x) + (y * z + y * w)", false),
        ("implicit_2d_identity_line", "(x + 0) * 1 + (y * 1 + 0)", true),
        ("implicit_2d_parabola_sq", "x * x - y", true),
        ("implicit_2d_circle_sq", "x * x + y * y - 4", true),
        ("implicit_2d_hyperbola_factor", "x * y + x * 2 - 1", true),
        ("implicit_2d_circle_cancel_sq", "x * x + y * y + (x - x) - 3", true),
        ("implicit_2d_tangent_quartic", "(x * x + y * y - 4) * (x * x + y * y - 4)", true),
        ("implicit_2d_bilinear_saddle", "x * y + x * x - 1", true),
        ("implicit_2d_factored_cubic", "(x * x) * y + (x * x) * 2 - 1", true),
    ];

    let max_enodes = 4096;
    let quad_depth = 7u32;
    let quad_bounds = (-3.7, 4.3);
    let mut rows = Vec::with_capacity(cases.len());

    // Warm up axioma-check process / page cache once before timing individual replays.
    {
        let w_expr = parse_expr("x + 0").unwrap();
        let w_cert = simplify_certified(&w_expr, CostModel::IntervalTight, 64);
        let (ok, _, _) = replay_in_lean(checker, &w_cert);
        assert!(ok, "axioma-check warmup failed");
    }

    println!("\n=== Ablation 1: Proof-Carrying E-Graph Interval Tightening + Lean 4 Axioma ===");
    for (name, src, is_implicit_2d) in cases {
        let expr = parse_expr(src).expect("failed to parse ablation 1 expr");
        let t0 = Instant::now();
        let cert = simplify_certified(&expr, CostModel::IntervalTight, max_enodes);
        let egraph_ms = t0.elapsed().as_secs_f64() * 1e3;

        let local_verified = cert.verify_locally();
        assert!(local_verified, "local certificate verification failed for {}", name);

        let (lean_verified, lean_replay_ms, lean_msg) = replay_in_lean(checker, &cert);
        assert!(
            lean_verified,
            "Lean 4 Axioma verification failed for {}: {}",
            name, lean_msg
        );

        // Evaluate interval width on realistic non-zero-centered canonical box:
        // x in [-1.5, 2.5], y in [-1.0, 3.0], z in [-3.0, -0.5], others in [-2.0, 2.0].
        let vars = expr.free_vars();
        let var_refs: Vec<&str> = vars.iter().map(|s| s.as_str()).collect();
        let orig_tape = Tape::compile(&cert.original, &var_refs);
        let opt_tape = Tape::compile(&cert.optimized, &var_refs);
        let box_in: Vec<Interval> = var_refs
            .iter()
            .map(|&v| match v {
                "x" => Interval::new(-1.5, 2.5),
                "y" => Interval::new(-1.0, 3.0),
                "z" => Interval::new(-3.0, -0.5),
                "w" => Interval::new(-3.0, -0.5),
                _ => Interval::new(-2.0, 2.0),
            })
            .collect();
        let (iv_orig, _) = orig_tape.eval_interval(&box_in);
        let (iv_opt, _) = opt_tape.eval_interval(&box_in);
        let orig_box_width = iv_orig.hi - iv_orig.lo;
        let opt_box_width = iv_opt.hi - iv_opt.lo;
        let box_width_reduction_pct = if orig_box_width > 0.0 {
            (1.0 - opt_box_width / orig_box_width) * 100.0
        } else {
            0.0
        };

        let (
            orig_interval_evals,
            opt_interval_evals,
            interval_eval_reduction_pct,
            orig_active_boundary_cells,
            opt_active_boundary_cells,
            boundary_cell_reduction_pct,
            orig_proved_pruned_tiles,
            opt_proved_pruned_tiles,
        ) = if is_implicit_2d {
            let t_orig_2d = Tape::compile(&cert.original, &["x", "y"]);
            let t_opt_2d = Tape::compile(&cert.optimized, &["x", "y"]);
            let p_orig = certified_plot_2d(&t_orig_2d, quad_bounds, quad_bounds, quad_depth);
            let p_opt = certified_plot_2d(&t_opt_2d, quad_bounds, quad_bounds, quad_depth);

            let eval_red = (1.0 - (p_opt.total_interval_evals as f64) / (p_orig.total_interval_evals as f64)) * 100.0;
            let bnd_red = if p_orig.active_boundary_cells > 0 {
                (1.0 - (p_opt.active_boundary_cells as f64) / (p_orig.active_boundary_cells as f64)) * 100.0
            } else {
                0.0
            };
            (
                Some(p_orig.total_interval_evals),
                Some(p_opt.total_interval_evals),
                Some(eval_red),
                Some(p_orig.active_boundary_cells),
                Some(p_opt.active_boundary_cells),
                Some(bnd_red),
                Some(p_orig.proved_pruned_tiles),
                Some(p_opt.proved_pruned_tiles),
            )
        } else {
            (None, None, None, None, None, None, None, None)
        };

        println!(
            "  {:<30} | nodes {:2}->{:2} | vars {:2}->{:2} | steps {:2} | lean={:<5} ({:5.2}ms) | width {:5.1}%{}",
            name,
            cert.original.node_count(),
            cert.optimized.node_count(),
            cert.original.var_occurrences(),
            cert.optimized.var_occurrences(),
            cert.steps.len(),
            lean_verified,
            lean_replay_ms,
            box_width_reduction_pct,
            if let (Some(oe), Some(ne), Some(ob), Some(nb)) = (
                orig_interval_evals,
                opt_interval_evals,
                orig_active_boundary_cells,
                opt_active_boundary_cells,
            ) {
                format!(" | quad evals {}->{}, bnd {}->{}", oe, ne, ob, nb)
            } else {
                String::new()
            }
        );

        rows.push(Ablation1Row {
            name,
            original_expr: cert.original.to_string(),
            optimized_expr: cert.optimized.to_string(),
            is_implicit_2d,
            orig_nodes: cert.original.node_count(),
            opt_nodes: cert.optimized.node_count(),
            orig_var_occ: cert.original.var_occurrences(),
            opt_var_occ: cert.optimized.var_occurrences(),
            cert_steps: cert.steps.len(),
            egraph_ms,
            local_verified,
            lean_verified,
            lean_replay_ms,
            orig_box_width,
            opt_box_width,
            box_width_reduction_pct,
            orig_interval_evals,
            opt_interval_evals,
            interval_eval_reduction_pct,
            orig_active_boundary_cells,
            opt_active_boundary_cells,
            boundary_cell_reduction_pct,
            orig_proved_pruned_tiles,
            opt_proved_pruned_tiles,
        });
    }
    rows
}

// ============================================================================
// Ablation 2: Fidget Spatial Tape Specialization (`Abscissa` + `Ordinate`)
// ============================================================================

struct Ablation2Row {
    scene_name: String,
    num_primitives: usize,
    quadtree_max_depth: u32,
    full_tape_len: usize,
    avg_leaf_tape_len: f64,
    avg_boundary_leaf_tape_len: f64,
    min_leaf_tape_len: usize,
    tape_len_reduction_pct: f64,
    boundary_tape_len_reduction_pct: f64,
    total_interval_evals: usize,
    active_boundary_cells: usize,
    proved_pruned_tiles: usize,
    full_quadtree_ms: f64,
    specialized_quadtree_ms: f64,
    quadtree_speedup: f64,
    leaf_raster_grid: usize,
    full_leaf_raster_ms: f64,
    specialized_leaf_raster_ms: f64,
    leaf_raster_speedup: f64,
    end_to_end_speedup: f64,
}

fn build_csg_circle_grid(rows: usize, cols: usize, radius: f64) -> Expr {
    let mut circles = Vec::with_capacity(rows * cols);
    for r in 0..rows {
        let cy = if rows == 1 {
            0.0
        } else {
            -4.5 + 9.0 * (r as f64) / ((rows - 1) as f64)
        };
        for c in 0..cols {
            let cx = if cols == 1 {
                0.0
            } else {
                -4.5 + 9.0 * (c as f64) / ((cols - 1) as f64)
            };
            let dx = Expr::sub(Expr::var("x"), Expr::num(cx));
            let dy = Expr::sub(Expr::var("y"), Expr::num(cy));
            let disk = Expr::sub(Expr::add(Expr::sq(dx), Expr::sq(dy)), Expr::num(radius * radius));
            circles.push(disk);
        }
    }
    // Balanced binary reduction tree of `min` (CSG union)
    while circles.len() > 1 {
        let mut next = Vec::with_capacity(circles.len().div_ceil(2));
        let mut iter = circles.into_iter();
        while let Some(a) = iter.next() {
            if let Some(b) = iter.next() {
                next.push(Expr::binary(abscissa::BinOp::Min, a, b));
            } else {
                next.push(a);
            }
        }
        circles = next;
    }
    circles.pop().expect("at least one circle")
}

fn run_ablation_2() -> Vec<Ablation2Row> {
    let scenes: [(&str, usize, usize, f64); 4] = [
        ("csg_4_circles_union", 2, 2, 0.9),
        ("csg_8_circles_union", 2, 4, 0.7),
        ("csg_16_circles_union", 4, 4, 0.55),
        ("csg_32_circles_union", 4, 8, 0.42),
    ];

    let bounds = (-6.0, 6.0);
    let max_depth = 6u32;
    let quad_runs = 20usize;
    let leaf_grid = 16usize; // 16x16 = 256 scalar pixel samples per active boundary cell

    let mut out = Vec::with_capacity(scenes.len());
    println!("\n=== Ablation 2: Fidget Spatial Tape Specialization (CSG Scenes) ===");

    for (scene_name, nr, nc, rad) in scenes {
        let num_primitives = nr * nc;
        let expr = build_csg_circle_grid(nr, nc, rad);
        let full_tape = Tape::compile(&expr, &["x", "y"]);
        let full_len = full_tape.instrs.len();

        // Warmup & exact equivalence check
        let res_full = certified_plot_2d_unspecialized(&full_tape, bounds, bounds, max_depth);
        let res_spec = certified_plot_2d(&full_tape, bounds, bounds, max_depth);
        assert_eq!(res_full.active_boundary_cells, res_spec.active_boundary_cells);
        assert_eq!(res_full.proved_pruned_tiles, res_spec.proved_pruned_tiles);
        assert_eq!(res_full.total_interval_evals, res_spec.total_interval_evals);

        let avg_leaf_len = res_spec
            .cells
            .iter()
            .map(|c| c.specialized_tape_len as f64)
            .sum::<f64>()
            / (res_spec.cells.len() as f64);

        let bnd_cells: Vec<&QuadCell> = res_spec
            .cells
            .iter()
            .filter(|c| c.class == CellClass::ActiveBoundary)
            .collect();
        let avg_bnd_len = bnd_cells
            .iter()
            .map(|c| c.specialized_tape_len as f64)
            .sum::<f64>()
            / (bnd_cells.len().max(1) as f64);
        let min_leaf_len = res_spec
            .cells
            .iter()
            .map(|c| c.specialized_tape_len)
            .min()
            .unwrap_or(full_len);

        // Timed quadtree interval traversal: full vs specialized
        let t0 = Instant::now();
        for _ in 0..quad_runs {
            let r = certified_plot_2d_unspecialized(&full_tape, bounds, bounds, max_depth);
            black_box(r.active_boundary_cells);
        }
        let full_quadtree_ms = (t0.elapsed().as_secs_f64() * 1e3) / (quad_runs as f64);

        let t1 = Instant::now();
        for _ in 0..quad_runs {
            let r = certified_plot_2d(&full_tape, bounds, bounds, max_depth);
            black_box(r.active_boundary_cells);
        }
        let specialized_quadtree_ms = (t1.elapsed().as_secs_f64() * 1e3) / (quad_runs as f64);
        let quadtree_speedup = full_quadtree_ms / specialized_quadtree_ms;

        // Collect specialized boundary leaf tapes & verify exact scalar equivalence at tile centers
        let leaves = collect_specialized_boundary_leaves(&full_tape, bounds, bounds, max_depth);
        assert_eq!(leaves.len(), res_spec.active_boundary_cells);
        for (x0, x1, y0, y1, sub_tape) in &leaves {
            let cx = 0.5 * (x0 + x1);
            let cy = 0.5 * (y0 + y1);
            let vf = full_tape.eval_scalar(&[cx, cy]);
            let vs = sub_tape.eval_scalar(&[cx, cy]);
            assert!((vf - vs).abs() < 1e-12, "CSG specialized mismatch: {} vs {}", vf, vs);
        }

        // Timed leaf scalar rasterization (16x16 pixels per active boundary cell)
        let raster_runs = 5usize;
        let t2 = Instant::now();
        let mut acc_full = 0.0f64;
        for _ in 0..raster_runs {
            for &(x0, x1, y0, y1, _) in &leaves {
                let dx = (x1 - x0) / (leaf_grid as f64);
                let dy = (y1 - y0) / (leaf_grid as f64);
                for iy in 0..leaf_grid {
                    let y = y0 + (iy as f64 + 0.5) * dy;
                    for ix in 0..leaf_grid {
                        let x = x0 + (ix as f64 + 0.5) * dx;
                        acc_full += full_tape.eval_scalar(&[x, y]);
                    }
                }
            }
        }
        black_box(acc_full);
        let full_leaf_raster_ms = (t2.elapsed().as_secs_f64() * 1e3) / (raster_runs as f64);

        let t3 = Instant::now();
        let mut acc_spec = 0.0f64;
        for _ in 0..raster_runs {
            for (x0, x1, y0, y1, sub_tape) in &leaves {
                let dx = (x1 - x0) / (leaf_grid as f64);
                let dy = (y1 - y0) / (leaf_grid as f64);
                for iy in 0..leaf_grid {
                    let y = y0 + (iy as f64 + 0.5) * dy;
                    for ix in 0..leaf_grid {
                        let x = x0 + (ix as f64 + 0.5) * dx;
                        acc_spec += sub_tape.eval_scalar(&[x, y]);
                    }
                }
            }
        }
        black_box(acc_spec);
        let specialized_leaf_raster_ms = (t3.elapsed().as_secs_f64() * 1e3) / (raster_runs as f64);
        assert!((acc_full - acc_spec).abs() < 1e-6, "raster checksum mismatch");

        let leaf_raster_speedup = full_leaf_raster_ms / specialized_leaf_raster_ms;
        let end_to_end_speedup =
            (full_quadtree_ms + full_leaf_raster_ms) / (specialized_quadtree_ms + specialized_leaf_raster_ms);
        let tape_len_reduction_pct = (1.0 - avg_leaf_len / (full_len as f64)) * 100.0;
        let boundary_tape_len_reduction_pct = (1.0 - avg_bnd_len / (full_len as f64)) * 100.0;

        println!(
            "  {:<22} | full_len {:3} -> avg_leaf {:5.1} ({:4.1}% pruned, bnd {:5.1}) | quad {:4.2}x | raster {:4.2}x | total {:4.2}x",
            scene_name,
            full_len,
            avg_leaf_len,
            tape_len_reduction_pct,
            avg_bnd_len,
            quadtree_speedup,
            leaf_raster_speedup,
            end_to_end_speedup
        );

        out.push(Ablation2Row {
            scene_name: scene_name.to_string(),
            num_primitives,
            quadtree_max_depth: max_depth,
            full_tape_len: full_len,
            avg_leaf_tape_len: avg_leaf_len,
            avg_boundary_leaf_tape_len: avg_bnd_len,
            min_leaf_tape_len: min_leaf_len,
            tape_len_reduction_pct,
            boundary_tape_len_reduction_pct,
            total_interval_evals: res_spec.total_interval_evals,
            active_boundary_cells: res_spec.active_boundary_cells,
            proved_pruned_tiles: res_spec.proved_pruned_tiles,
            full_quadtree_ms,
            specialized_quadtree_ms,
            quadtree_speedup,
            leaf_raster_grid: leaf_grid,
            full_leaf_raster_ms,
            specialized_leaf_raster_ms,
            leaf_raster_speedup,
            end_to_end_speedup,
        });
    }
    out
}

// ============================================================================
// Ablation 3: Bidirectional Differentiable Direct Manipulation (`Ordinate` LM)
// ============================================================================

struct Ablation3Row {
    family: &'static str,
    expression: &'static str,
    num_params: usize,
    num_free_params: usize,
    num_targets: usize,
    iterations: usize,
    initial_residual_norm_sq: f64,
    final_residual_norm_sq: f64,
    max_param_error: f64,
    locked_preserved: bool,
    wall_time_us: f64,
}

fn eval_residual_norm_sq(tape: &Tape, targets: &[(f64, f64)], params: &[f64]) -> f64 {
    let mut sum = 0.0;
    let mut input = Vec::with_capacity(2 + params.len());
    for &(x, y) in targets {
        input.clear();
        input.push(x);
        input.push(y);
        input.extend_from_slice(params);
        let r = tape.eval_scalar(&input);
        sum += r * r;
    }
    sum
}

fn run_ablation_3() -> Vec<Ablation3Row> {
    let timing_runs = 1000usize;
    let max_iters = 50usize;
    let mut rows = Vec::with_capacity(4);

    println!("\n=== Ablation 3: Bidirectional Differentiable Direct Manipulation (Ordinate LM) ===");

    // 1. Quadratic: y = a * x^2 + b * x + c
    {
        let expr_str = "y = a * x^2 + b * x + c";
        let expr = parse_implicit(expr_str).unwrap();
        let tape = Tape::compile(&expr, &["x", "y", "a", "b", "c"]);
        let truth = [3.0, 1.0, 2.0];
        let init = [1.0, 0.0, 0.0];
        let locked = [false, false, false];
        let targets: Vec<(f64, f64)> = [-1.0, 0.0, 1.0, 2.0]
            .iter()
            .map(|&x| (x, truth[0] * x * x + truth[1] * x + truth[2]))
            .collect();
        let init_loss = eval_residual_norm_sq(&tape, &targets, &init);
        let res = solve_direct_manipulation(&tape, &targets, &init, &locked, max_iters);
        let t0 = Instant::now();
        for _ in 0..timing_runs {
            let r = solve_direct_manipulation(&tape, &targets, &init, &locked, max_iters);
            black_box(r.residual_norm_sq);
        }
        let wall_us = (t0.elapsed().as_secs_f64() * 1e6) / (timing_runs as f64);
        let max_err = res.params.iter().zip(truth.iter()).map(|(a, b)| (a - b).abs()).fold(0.0f64, f64::max);
        assert!(res.residual_norm_sq < 1e-16);
        rows.push(Ablation3Row {
            family: "quadratic",
            expression: expr_str,
            num_params: 3,
            num_free_params: 3,
            num_targets: targets.len(),
            iterations: res.iterations,
            initial_residual_norm_sq: init_loss,
            final_residual_norm_sq: res.residual_norm_sq,
            max_param_error: max_err,
            locked_preserved: true,
            wall_time_us: wall_us,
        });
    }

    // 2. Sinusoidal: y = a * sin(b * x) + c
    {
        let expr_str = "y = a * sin(b * x) + c";
        let expr = parse_implicit(expr_str).unwrap();
        let tape = Tape::compile(&expr, &["x", "y", "a", "b", "c"]);
        let truth = [2.5, 1.8, -0.7];
        let init = [1.0, 1.0, 0.0];
        let locked = [false, false, false];
        let targets: Vec<(f64, f64)> = [0.0f64, 0.5, 1.0, 1.5, 2.0]
            .iter()
            .map(|&x| (x, truth[0] * (truth[1] * x).sin() + truth[2]))
            .collect();
        let init_loss = eval_residual_norm_sq(&tape, &targets, &init);
        let res = solve_direct_manipulation(&tape, &targets, &init, &locked, max_iters);
        let t0 = Instant::now();
        for _ in 0..timing_runs {
            let r = solve_direct_manipulation(&tape, &targets, &init, &locked, max_iters);
            black_box(r.residual_norm_sq);
        }
        let wall_us = (t0.elapsed().as_secs_f64() * 1e6) / (timing_runs as f64);
        let max_err = res.params.iter().zip(truth.iter()).map(|(a, b)| (a - b).abs()).fold(0.0f64, f64::max);
        assert!(res.residual_norm_sq < 1e-16);
        rows.push(Ablation3Row {
            family: "sinusoidal",
            expression: expr_str,
            num_params: 3,
            num_free_params: 3,
            num_targets: targets.len(),
            iterations: res.iterations,
            initial_residual_norm_sq: init_loss,
            final_residual_norm_sq: res.residual_norm_sq,
            max_param_error: max_err,
            locked_preserved: true,
            wall_time_us: wall_us,
        });
    }

    // 3. Implicit Circle: (x - cx)^2 + (y - cy)^2 - r^2 = 0
    {
        let expr_str = "(x - cx)^2 + (y - cy)^2 - r^2 = 0";
        let expr = parse_implicit(expr_str).unwrap();
        let tape = Tape::compile(&expr, &["x", "y", "cx", "cy", "r"]);
        let truth = [1.5, -0.8, 2.4];
        let init = [0.0, 0.0, 1.0];
        let locked = [false, false, false];
        let targets: Vec<(f64, f64)> = (0..6)
            .map(|i| {
                let theta = (i as f64) * std::f64::consts::TAU / 6.0 + 0.2;
                (truth[0] + truth[2] * theta.cos(), truth[1] + truth[2] * theta.sin())
            })
            .collect();
        let init_loss = eval_residual_norm_sq(&tape, &targets, &init);
        let res = solve_direct_manipulation(&tape, &targets, &init, &locked, max_iters);
        let t0 = Instant::now();
        for _ in 0..timing_runs {
            let r = solve_direct_manipulation(&tape, &targets, &init, &locked, max_iters);
            black_box(r.residual_norm_sq);
        }
        let wall_us = (t0.elapsed().as_secs_f64() * 1e6) / (timing_runs as f64);
        let max_err = res
            .params
            .iter()
            .enumerate()
            .zip(truth.iter())
            .map(|((idx, a), b)| if idx == 2 { (a.abs() - b).abs() } else { (a - b).abs() })
            .fold(0.0f64, f64::max);
        assert!(res.residual_norm_sq < 1e-16);
        rows.push(Ablation3Row {
            family: "implicit_circle",
            expression: expr_str,
            num_params: 3,
            num_free_params: 3,
            num_targets: targets.len(),
            iterations: res.iterations,
            initial_residual_norm_sq: init_loss,
            final_residual_norm_sq: res.residual_norm_sq,
            max_param_error: max_err,
            locked_preserved: true,
            wall_time_us: wall_us,
        });
    }

    // 4. Locked-parameter curve: y = a * sin(b * x + phi) + c with frequency `b = 2.0` LOCKED!
    {
        let expr_str = "y = a * sin(b * x + phi) + c";
        let expr = parse_implicit(expr_str).unwrap();
        let tape = Tape::compile(&expr, &["x", "y", "a", "b", "phi", "c"]);
        let truth = [3.2, 2.0, 0.6, -1.1];
        let init = [1.0, 2.0, 0.0, 0.0];
        let locked = [false, true, false, false];
        let targets: Vec<(f64, f64)> = [-0.5f64, 0.0, 0.4, 0.9, 1.3, 1.8]
            .iter()
            .map(|&x| (x, truth[0] * (truth[1] * x + truth[2]).sin() + truth[3]))
            .collect();
        let init_loss = eval_residual_norm_sq(&tape, &targets, &init);
        let res = solve_direct_manipulation(&tape, &targets, &init, &locked, max_iters);
        let t0 = Instant::now();
        for _ in 0..timing_runs {
            let r = solve_direct_manipulation(&tape, &targets, &init, &locked, max_iters);
            black_box(r.residual_norm_sq);
        }
        let wall_us = (t0.elapsed().as_secs_f64() * 1e6) / (timing_runs as f64);
        let locked_preserved = (res.params[1] - init[1]).abs() == 0.0;
        assert!(locked_preserved, "locked parameter drifted!");
        let max_err = res.params.iter().zip(truth.iter()).map(|(a, b)| (a - b).abs()).fold(0.0f64, f64::max);
        assert!(res.residual_norm_sq < 1e-16);
        rows.push(Ablation3Row {
            family: "locked_parameter_wave",
            expression: expr_str,
            num_params: 4,
            num_free_params: 3,
            num_targets: targets.len(),
            iterations: res.iterations,
            initial_residual_norm_sq: init_loss,
            final_residual_norm_sq: res.residual_norm_sq,
            max_param_error: max_err,
            locked_preserved,
            wall_time_us: wall_us,
        });
    }

    for r in &rows {
        println!(
            "  {:<22} | iters {:2} | res^2 {:.2e} | max_param_err {:.2e} | {:7.2} us | locked_ok={}",
            r.family, r.iterations, r.final_residual_norm_sq, r.max_param_error, r.wall_time_us, r.locked_preserved
        );
    }
    rows
}

// ============================================================================
// Benchmark 4: Rust vs C++23 SSA Tape Throughput & Rust Dataset Gen Throughput
// ============================================================================

struct TapeThroughputRow {
    workload: &'static str,
    expression: &'static str,
    num_instrs: usize,
    num_evals: usize,
    rust_elapsed_ms: f64,
    rust_million_evals_per_sec: f64,
    cpp_elapsed_ms: f64,
    cpp_million_evals_per_sec: f64,
    cpp_over_rust_speedup: f64,
    max_parity_abs_err: f64,
}

struct DatasetThroughputRow {
    mode: &'static str,
    use_egraph: bool,
    num_points_per_expr: usize,
    num_expressions: usize,
    elapsed_ms: f64,
    expressions_per_sec: f64,
    avg_prefix_tokens: f64,
    total_egraph_steps: usize,
    total_var_occ_saved: usize,
    max_derivative_error: f64,
    all_interval_sound: bool,
}

fn run_benchmark_4() -> (Vec<TapeThroughputRow>, Vec<DatasetThroughputRow>) {
    println!("\n=== Benchmark 4: Zero-Copy SSA Tape & Synthetic Dataset Throughput ===");

    let workloads: [(&str, &str, usize); 2] = [
        (
            "algebraic_polynomial",
            "x^2 + y^2 - 2 * x * y + 3 * x - 4 * y + 1",
            2_000_000,
        ),
        (
            "transcendental_field",
            "sin(x * y) + cos(x - y) + exp(-0.1 * (x^2 + y^2))",
            1_000_000,
        ),
    ];

    let mut tape_rows = Vec::with_capacity(workloads.len());
    for (name, expr_str, num_evals) in workloads {
        let expr = parse_expr(expr_str).unwrap();
        let tape = Tape::compile(&expr, &["x", "y"]);
        let view = tape.as_ffi_view();

        // Cross-check Rust vs C++23 scalar parity on 1024 points
        let mut max_parity_err = 0.0f64;
        for i in 0..1024usize {
            let x = -3.0 + 6.0 * (i as f64) / 1023.0;
            let y = 2.5 - 5.0 * (i as f64) / 1023.0;
            let inp = [x, y];
            let r_val = tape.eval_scalar(&inp);
            let c_val = unsafe { cartesian_applicate_eval_scalar(&view, inp.as_ptr(), 2) };
            let err = (r_val - c_val).abs();
            if err > max_parity_err {
                max_parity_err = err;
            }
        }
        assert!(max_parity_err < 1e-13, "Rust vs C++23 parity error too large: {}", max_parity_err);

        // Precompute input buffer (1024 pairs cycled without allocation)
        let mut inputs = Vec::with_capacity(1024);
        for i in 0..1024usize {
            inputs.push([
                -2.0 + 4.0 * (i as f64) / 1024.0,
                1.5 - 3.0 * ((i * 7 % 1024) as f64) / 1024.0,
            ]);
        }

        // Warmup
        let mut w = 0.0;
        for i in 0..10_000 {
            let inp = &inputs[i & 1023];
            w += tape.eval_scalar(inp);
            w += unsafe { cartesian_applicate_eval_scalar(&view, inp.as_ptr(), 2) };
        }
        black_box(w);

        // Rust timed loop
        let t_r = Instant::now();
        let mut acc_r = 0.0f64;
        for i in 0..num_evals {
            acc_r += tape.eval_scalar(&inputs[i & 1023]);
        }
        black_box(acc_r);
        let rust_elapsed_ms = t_r.elapsed().as_secs_f64() * 1e3;
        let rust_meps = (num_evals as f64) / (rust_elapsed_ms * 1e3);

        // C++23 zero-copy FFI timed loop
        let t_c = Instant::now();
        let mut acc_c = 0.0f64;
        for i in 0..num_evals {
            let inp = &inputs[i & 1023];
            acc_c += unsafe { cartesian_applicate_eval_scalar(&view, inp.as_ptr(), 2) };
        }
        black_box(acc_c);
        let cpp_elapsed_ms = t_c.elapsed().as_secs_f64() * 1e3;
        let cpp_meps = (num_evals as f64) / (cpp_elapsed_ms * 1e3);

        let speedup = cpp_meps / rust_meps;
        println!(
            "  Tape {:<22} ({:2} instrs, {} evals) | Rust: {:6.2} M/s | C++23 zero-copy: {:6.2} M/s ({:.2}x) | parity {:.1e}",
            name, tape.instrs.len(), num_evals, rust_meps, cpp_meps, speedup, max_parity_err
        );

        tape_rows.push(TapeThroughputRow {
            workload: name,
            expression: expr_str,
            num_instrs: tape.instrs.len(),
            num_evals,
            rust_elapsed_ms,
            rust_million_evals_per_sec: rust_meps,
            cpp_elapsed_ms,
            cpp_million_evals_per_sec: cpp_meps,
            cpp_over_rust_speedup: speedup,
            max_parity_abs_err: max_parity_err,
        });
    }

    // Dataset Generation Throughput (2 modes: fast numeric + certified E-graph)
    let mut ds_rows = Vec::with_capacity(2);
    for (mode, use_egraph, count) in [
        ("rust_fast_numeric_verified", false, 15_000usize),
        ("rust_certified_egraph_verified", true, 3_000usize),
    ] {
        let cfg = DatasetGenConfig {
            seed: 0xCA7E_51A4_2026_0001,
            num_points: 64,
            domain_min: -4.0,
            domain_max: 4.0,
            max_depth: 3,
            use_egraph,
            egraph_max_states: 64,
        };
        // Short warmup
        let mut warm = DatasetGenerator::new(cfg.clone());
        black_box(warm.gen_batch_streaming(60).total_generated);

        let mut generator = DatasetGenerator::new(cfg);
        let t0 = Instant::now();
        let summary = generator.gen_batch_streaming(count);
        let elapsed_ms = t0.elapsed().as_secs_f64() * 1e3;
        let eps = (summary.total_generated as f64) / (elapsed_ms * 1e-3);
        let avg_tok = (summary.total_prefix_tokens as f64) / (summary.total_generated as f64);

        assert!(summary.all_interval_sound, "interval soundness check failed in {}", mode);
        assert!(summary.max_derivative_error < 1e-6);

        println!(
            "  Dataset {:<30} | {:5} exprs in {:7.2} ms -> {:9.1} exprs/sec | avg_tok {:.1} | max_d_err {:.2e}",
            mode, summary.total_generated, elapsed_ms, eps, avg_tok, summary.max_derivative_error
        );

        ds_rows.push(DatasetThroughputRow {
            mode,
            use_egraph,
            num_points_per_expr: 64,
            num_expressions: summary.total_generated,
            elapsed_ms,
            expressions_per_sec: eps,
            avg_prefix_tokens: avg_tok,
            total_egraph_steps: summary.total_egraph_steps,
            total_var_occ_saved: summary.total_var_occ_saved,
            max_derivative_error: summary.max_derivative_error,
            all_interval_sound: summary.all_interval_sound,
        });
    }

    (tape_rows, ds_rows)
}

// ============================================================================
// Benchmark 5: Parametric Differential Geometry & Complex Analysis
// ============================================================================

struct DiffGeomBenchRow {
    surface: &'static str,
    max_metric_err: f64,
    max_gaussian_curvature_err: f64,
    max_mean_curvature_err: f64,
    area_rel_err: Option<f64>,
    num_evals: usize,
    elapsed_ms: f64,
    million_evals_per_sec: f64,
}

struct ComplexBenchRow {
    name: &'static str,
    expression: &'static str,
    cauchy_riemann_residual: f64,
    is_holomorphic: bool,
    winding_exact: f64,
    winding_measured: f64,
    winding_abs_err: f64,
    domain_plot_grid: usize,
    domain_plot_ms: f64,
    million_pixels_per_sec: f64,
    detected_zeros: usize,
    detected_poles: usize,
    max_singularity_pos_err: f64,
}

fn run_benchmark_5() -> (Vec<DiffGeomBenchRow>, Vec<ComplexBenchRow>) {
    println!("\n=== Benchmark 5: Differential Geometry & Complex Analysis ===");
    let num_evals = 200_000usize;
    let mut dg_rows = Vec::with_capacity(3);

    // 1. Unit Sphere: r(u, v) = (sin(u)*cos(v), sin(u)*sin(v), cos(u))
    {
        let sphere = ParametricSurface3D::new(
            parse_expr("sin(u) * cos(v)").unwrap(),
            parse_expr("sin(u) * sin(v)").unwrap(),
            parse_expr("cos(u)").unwrap(),
            "u",
            "v",
        );
        let (_form, metric) = sphere.compile_metric();
        let mut max_m = 0.0f64;
        let mut max_k = 0.0f64;
        let mut max_h = 0.0f64;
        for iu in 1..10 {
            let u = 0.25 * (iu as f64);
            for iv in 0..8 {
                let v = 0.7 * (iv as f64);
                let s = metric.eval(u, v);
                let sin2 = u.sin() * u.sin();
                max_m = max_m
                    .max((s.e - 1.0).abs())
                    .max(s.f.abs())
                    .max((s.g - sin2).abs());
                max_k = max_k.max((s.gaussian_curvature - 1.0).abs());
                max_h = max_h.max((s.mean_curvature.abs() - 1.0).abs());
            }
        }
        let area = metric.integrate_surface_area(
            (0.0, std::f64::consts::PI),
            (0.0, std::f64::consts::TAU),
            128,
            128,
        );
        let exact_area = 4.0 * std::f64::consts::PI;
        let area_rel_err = (area - exact_area).abs() / exact_area;

        let t0 = Instant::now();
        let mut acc = 0.0f64;
        for i in 0..num_evals {
            let u = 0.3 + 2.5 * ((i & 1023) as f64) / 1024.0;
            let v = 6.0 * (((i * 7) & 1023) as f64) / 1024.0;
            acc += metric.eval(u, v).gaussian_curvature;
        }
        black_box(acc);
        let elapsed_ms = t0.elapsed().as_secs_f64() * 1e3;
        let meps = (num_evals as f64) / (elapsed_ms * 1e3);

        assert!(max_k < 1e-11 && max_h < 1e-11 && area_rel_err < 1e-4);
        println!(
            "  DiffGeom {:<22} | max_K_err {:.2e} | max_H_err {:.2e} | area_err {:.2e} | {:.3} M evals/s",
            "unit_sphere", max_k, max_h, area_rel_err, meps
        );
        dg_rows.push(DiffGeomBenchRow {
            surface: "unit_sphere",
            max_metric_err: max_m,
            max_gaussian_curvature_err: max_k,
            max_mean_curvature_err: max_h,
            area_rel_err: Some(area_rel_err),
            num_evals,
            elapsed_ms,
            million_evals_per_sec: meps,
        });
    }

    // 2. Torus (R=3, r=1)
    {
        let torus = ParametricSurface3D::new(
            parse_expr("(3 + cos(u)) * cos(v)").unwrap(),
            parse_expr("(3 + cos(u)) * sin(v)").unwrap(),
            parse_expr("sin(u)").unwrap(),
            "u",
            "v",
        );
        let (_form, metric) = torus.compile_metric();
        let mut max_m = 0.0f64;
        let mut max_k = 0.0f64;
        let mut max_h = 0.0f64;
        for iu in 0..10 {
            let u = 0.6 * (iu as f64);
            for iv in 0..8 {
                let v = 0.75 * (iv as f64);
                let s = metric.eval(u, v);
                let ring = 3.0 + u.cos();
                let exp_k = u.cos() / ring;
                let exp_h_abs = ((3.0 + 2.0 * u.cos()) / (2.0 * ring)).abs();
                max_m = max_m
                    .max((s.e - 1.0).abs())
                    .max(s.f.abs())
                    .max((s.g - ring * ring).abs());
                max_k = max_k.max((s.gaussian_curvature - exp_k).abs());
                max_h = max_h.max((s.mean_curvature.abs() - exp_h_abs).abs());
            }
        }
        let area = metric.integrate_surface_area(
            (0.0, std::f64::consts::TAU),
            (0.0, std::f64::consts::TAU),
            96,
            96,
        );
        let exact_area = 4.0 * std::f64::consts::PI * std::f64::consts::PI * 3.0;
        let area_rel_err = (area - exact_area).abs() / exact_area;

        let t0 = Instant::now();
        let mut acc = 0.0f64;
        for i in 0..num_evals {
            let u = 6.0 * ((i & 1023) as f64) / 1024.0;
            let v = 6.0 * (((i * 7) & 1023) as f64) / 1024.0;
            acc += metric.eval(u, v).gaussian_curvature;
        }
        black_box(acc);
        let elapsed_ms = t0.elapsed().as_secs_f64() * 1e3;
        let meps = (num_evals as f64) / (elapsed_ms * 1e3);

        assert!(max_k < 1e-11 && max_h < 1e-11 && area_rel_err < 1e-6);
        println!(
            "  DiffGeom {:<22} | max_K_err {:.2e} | max_H_err {:.2e} | area_err {:.2e} | {:.3} M evals/s",
            "torus_R3_r1", max_k, max_h, area_rel_err, meps
        );
        dg_rows.push(DiffGeomBenchRow {
            surface: "torus_R3_r1",
            max_metric_err: max_m,
            max_gaussian_curvature_err: max_k,
            max_mean_curvature_err: max_h,
            area_rel_err: Some(area_rel_err),
            num_evals,
            elapsed_ms,
            million_evals_per_sec: meps,
        });
    }

    // 3. Hyperbolic Paraboloid: r(u, v) = (u, v, u * v)
    {
        let saddle = ParametricSurface3D::new(
            parse_expr("u").unwrap(),
            parse_expr("v").unwrap(),
            parse_expr("u * v").unwrap(),
            "u",
            "v",
        );
        let (_form, metric) = saddle.compile_metric();
        let mut max_m = 0.0f64;
        let mut max_k = 0.0f64;
        let mut max_h = 0.0f64;
        for iu in -4..=4 {
            let u = 0.35 * (iu as f64);
            for iv in -4..=4 {
                let v = 0.35 * (iv as f64);
                let s = metric.eval(u, v);
                let det = 1.0 + u * u + v * v;
                let exp_k = -1.0 / (det * det);
                let exp_h = -u * v / (det * det.sqrt());
                max_m = max_m
                    .max((s.e - (1.0 + v * v)).abs())
                    .max((s.f - u * v).abs())
                    .max((s.g - (1.0 + u * u)).abs());
                max_k = max_k.max((s.gaussian_curvature - exp_k).abs());
                max_h = max_h.max((s.mean_curvature - exp_h).abs());
            }
        }

        let t0 = Instant::now();
        let mut acc = 0.0f64;
        for i in 0..num_evals {
            let u = -1.5 + 3.0 * ((i & 1023) as f64) / 1024.0;
            let v = -1.5 + 3.0 * (((i * 7) & 1023) as f64) / 1024.0;
            acc += metric.eval(u, v).gaussian_curvature;
        }
        black_box(acc);
        let elapsed_ms = t0.elapsed().as_secs_f64() * 1e3;
        let meps = (num_evals as f64) / (elapsed_ms * 1e3);

        assert!(max_k < 1e-12 && max_h < 1e-12);
        println!(
            "  DiffGeom {:<22} | max_K_err {:.2e} | max_H_err {:.2e} | area_err n/a      | {:.3} M evals/s",
            "hyperbolic_paraboloid", max_k, max_h, meps
        );
        dg_rows.push(DiffGeomBenchRow {
            surface: "hyperbolic_paraboloid",
            max_metric_err: max_m,
            max_gaussian_curvature_err: max_k,
            max_mean_curvature_err: max_h,
            area_rel_err: None,
            num_evals,
            elapsed_ms,
            million_evals_per_sec: meps,
        });
    }

    // Complex Analysis & 128x128 Domain Coloring Benchmarks
    let grid = 128usize;
    let plot_runs = 10usize;
    let mut cx_rows = Vec::with_capacity(3);

    let complex_cases: [(&str, &str, Complex64, Complex64, f64, f64, (f64, f64), Vec<(SingularityKind, f64, f64)>); 3] = [
        (
            "cube_roots_of_unity",
            "z^3 - 1",
            Complex64::new(0.8, -0.6),
            Complex64::zero(),
            2.0,
            3.0,
            (-2.0, 2.0),
            vec![
                (SingularityKind::Zero, 1.0, 0.0),
                (SingularityKind::Zero, -0.5, (3.0f64.sqrt()) / 2.0),
                (SingularityKind::Zero, -0.5, -(3.0f64.sqrt()) / 2.0),
            ],
        ),
        (
            "mobius_zero_pole",
            "(z - 0.5) / (z + 0.5)",
            Complex64::new(0.9, 0.7),
            Complex64::zero(),
            1.0,
            0.0,
            (-2.0, 2.0),
            vec![
                (SingularityKind::Zero, 0.5, 0.0),
                (SingularityKind::Pole, -0.5, 0.0),
            ],
        ),
        (
            "holomorphic_exp_sin",
            "exp(z) * sin(z)",
            Complex64::new(0.7, -1.1),
            Complex64::zero(),
            1.0,
            1.0,
            (-2.0, 2.0),
            vec![(SingularityKind::Zero, 0.0, 0.0)],
        ),
    ];

    for (name, expr_str, cr_pt, c_center, c_rad, w_exact, bounds, expected_sings) in complex_cases {
        let expr = parse_expr(expr_str).unwrap();
        let tape = Tape::compile(&expr, &["z"]);
        let cr = check_cauchy_riemann(&tape, cr_pt, 1e-6, 1e-6);
        assert!(cr.is_holomorphic, "CR failed for {}", name);

        let w_meas = winding_number_zeros_minus_poles(&tape, c_center, c_rad, 128);
        let w_err = (w_meas - w_exact).abs();
        assert!(w_err < 1e-10, "winding err {} for {}", w_err, name);

        // Warmup + timed 128x128 domain plot + root/pole detection
        let plot = complex_domain_plot(&tape, bounds, bounds, grid, grid);
        let t0 = Instant::now();
        for _ in 0..plot_runs {
            let p = complex_domain_plot(&tape, bounds, bounds, grid, grid);
            black_box(p.candidates.len());
        }
        let plot_ms = (t0.elapsed().as_secs_f64() * 1e3) / (plot_runs as f64);
        let mpix_s = ((grid * grid) as f64) / (plot_ms * 1e3);

        let detected_zeros = plot.candidates.iter().filter(|c| c.kind == SingularityKind::Zero).count();
        let detected_poles = plot.candidates.iter().filter(|c| c.kind == SingularityKind::Pole).count();

        let mut max_pos_err = 0.0f64;
        for &(ekind, er, ei) in &expected_sings {
            let best = plot
                .candidates
                .iter()
                .filter(|c| c.kind == ekind)
                .map(|c| (c.re - er).hypot(c.im - ei))
                .fold(f64::INFINITY, f64::min);
            if best > max_pos_err {
                max_pos_err = best;
            }
        }
        assert!(max_pos_err < 1e-6, "singularity pos err {} on {}", max_pos_err, name);

        println!(
            "  Complex  {:<22} | CR {:.2e} | N-P err {:.2e} | 128x128 {:6.2}ms ({:.2} Mpx/s) | Z={}, P={} | pos_err {:.2e}",
            name, cr.residual, w_err, plot_ms, mpix_s, detected_zeros, detected_poles, max_pos_err
        );

        cx_rows.push(ComplexBenchRow {
            name,
            expression: expr_str,
            cauchy_riemann_residual: cr.residual,
            is_holomorphic: cr.is_holomorphic,
            winding_exact: w_exact,
            winding_measured: w_meas,
            winding_abs_err: w_err,
            domain_plot_grid: grid,
            domain_plot_ms: plot_ms,
            million_pixels_per_sec: mpix_s,
            detected_zeros,
            detected_poles,
            max_singularity_pos_err: max_pos_err,
        });
    }

    (dg_rows, cx_rows)
}

// ============================================================================
// Hand-formatted deterministic JSON serializer (zero external crates)
// ============================================================================

fn render_json(
    ab1: &[Ablation1Row],
    sample: &LeanSampleCoverage,
    ab2: &[Ablation2Row],
    ab3: &[Ablation3Row],
    tape_tp: &[TapeThroughputRow],
    ds_tp: &[DatasetThroughputRow],
    dg_rows: &[DiffGeomBenchRow],
    cx_rows: &[ComplexBenchRow],
) -> String {
    let mut j = String::with_capacity(24576);

    // Aggregate summaries for Ablation 1
    let ab1_total = ab1.len();
    let ab1_lean_ok = ab1.iter().filter(|r| r.lean_verified).count();
    let ab1_orig_vars: usize = ab1.iter().map(|r| r.orig_var_occ).sum();
    let ab1_opt_vars: usize = ab1.iter().map(|r| r.opt_var_occ).sum();
    let ab1_mean_lean_ms: f64 =
        ab1.iter().map(|r| r.lean_replay_ms).sum::<f64>() / (ab1_total.max(1) as f64);
    let mut replay_ms: Vec<f64> = ab1.iter().map(|r| r.lean_replay_ms).collect();
    replay_ms.sort_by(f64::total_cmp);
    let ab1_median_lean_ms = match replay_ms.len() {
        0 => 0.0,
        n => 0.5 * (replay_ms[(n - 1) / 2] + replay_ms[n / 2]),
    };
    let implicit_rows: Vec<&Ablation1Row> = ab1.iter().filter(|r| r.is_implicit_2d).collect();
    let imp_orig_evals: usize = implicit_rows.iter().filter_map(|r| r.orig_interval_evals).sum();
    let imp_opt_evals: usize = implicit_rows.iter().filter_map(|r| r.opt_interval_evals).sum();
    let imp_orig_bnd: usize = implicit_rows.iter().filter_map(|r| r.orig_active_boundary_cells).sum();
    let imp_opt_bnd: usize = implicit_rows.iter().filter_map(|r| r.opt_active_boundary_cells).sum();
    let imp_eval_red_pct = if imp_orig_evals > 0 {
        (1.0 - (imp_opt_evals as f64) / (imp_orig_evals as f64)) * 100.0
    } else {
        0.0
    };
    let imp_bnd_red_pct = if imp_orig_bnd > 0 {
        (1.0 - (imp_opt_bnd as f64) / (imp_orig_bnd as f64)) * 100.0
    } else {
        0.0
    };

    j.push_str("{\n");
    j.push_str("  \"suite\": \"Project Cartesian Rust + C++23 + Lean 4 Empirical Benchmarks\",\n");
    j.push_str("  \"schema_version\": \"1.1\",\n");

    // --- Ablation 1 ---
    j.push_str("  \"ablation_1_egraph_interval_tightening\": {\n");
    j.push_str("    \"summary\": {\n");
    j.push_str(&format!("      \"total_expressions\": {},\n", ab1_total));
    j.push_str(&format!("      \"lean_verified_count\": {},\n", ab1_lean_ok));
    j.push_str(&format!("      \"lean_verification_rate_pct\": {:.2},\n", 100.0 * (ab1_lean_ok as f64) / (ab1_total.max(1) as f64)));
    j.push_str(&format!("      \"total_orig_var_occ\": {},\n", ab1_orig_vars));
    j.push_str(&format!("      \"total_opt_var_occ\": {},\n", ab1_opt_vars));
    j.push_str(&format!("      \"var_occ_reduction_pct\": {:.4},\n", (1.0 - (ab1_opt_vars as f64) / (ab1_orig_vars.max(1) as f64)) * 100.0));
    j.push_str(&format!("      \"mean_lean_replay_ms\": {:.4},\n", ab1_mean_lean_ms));
    j.push_str(&format!("      \"median_lean_replay_ms\": {:.4},\n", ab1_median_lean_ms));
    j.push_str(&format!(
        "      \"random_sample\": {{\"source\": \"DatasetGenerator\", \"seed\": {}, \"expressions\": {}, \"certificates_with_steps\": {}, \"lean_accepted\": {}}},\n",
        sample.seed, sample.expressions, sample.with_steps, sample.lean_accepted
    ));
    j.push_str("      \"quadtree_bounds\": [-3.7, 4.3],\n");
    j.push_str("      \"quadtree_max_depth\": 7,\n");
    j.push_str(&format!("      \"implicit_2d_count\": {},\n", implicit_rows.len()));
    j.push_str(&format!("      \"implicit_2d_total_orig_interval_evals\": {},\n", imp_orig_evals));
    j.push_str(&format!("      \"implicit_2d_total_opt_interval_evals\": {},\n", imp_opt_evals));
    j.push_str(&format!("      \"implicit_2d_interval_eval_reduction_pct\": {:.4},\n", imp_eval_red_pct));
    j.push_str(&format!("      \"implicit_2d_total_orig_boundary_cells\": {},\n", imp_orig_bnd));
    j.push_str(&format!("      \"implicit_2d_total_opt_boundary_cells\": {},\n", imp_opt_bnd));
    j.push_str(&format!("      \"implicit_2d_boundary_cell_reduction_pct\": {:.4}\n", imp_bnd_red_pct));
    j.push_str("    },\n");
    j.push_str("    \"cases\": [\n");
    for (idx, r) in ab1.iter().enumerate() {
        j.push_str("      {\n");
        j.push_str(&format!("        \"name\": \"{}\",\n", json_escape(r.name)));
        j.push_str(&format!("        \"original_expr\": \"{}\",\n", json_escape(&r.original_expr)));
        j.push_str(&format!("        \"optimized_expr\": \"{}\",\n", json_escape(&r.optimized_expr)));
        j.push_str(&format!("        \"is_implicit_2d\": {},\n", r.is_implicit_2d));
        j.push_str(&format!("        \"orig_nodes\": {},\n", r.orig_nodes));
        j.push_str(&format!("        \"opt_nodes\": {},\n", r.opt_nodes));
        j.push_str(&format!("        \"orig_var_occ\": {},\n", r.orig_var_occ));
        j.push_str(&format!("        \"opt_var_occ\": {},\n", r.opt_var_occ));
        j.push_str(&format!("        \"cert_steps\": {},\n", r.cert_steps));
        j.push_str(&format!("        \"egraph_ms\": {:.4},\n", r.egraph_ms));
        j.push_str(&format!("        \"local_verified\": {},\n", r.local_verified));
        j.push_str(&format!("        \"lean_verified\": {},\n", r.lean_verified));
        j.push_str(&format!("        \"lean_replay_ms\": {:.4},\n", r.lean_replay_ms));
        j.push_str(&format!("        \"orig_box_width\": {:.6},\n", r.orig_box_width));
        j.push_str(&format!("        \"opt_box_width\": {:.6},\n", r.opt_box_width));
        j.push_str(&format!("        \"box_width_reduction_pct\": {:.4},\n", r.box_width_reduction_pct));
        j.push_str(&format!("        \"orig_interval_evals\": {},\n", fmt_opt_usize(r.orig_interval_evals)));
        j.push_str(&format!("        \"opt_interval_evals\": {},\n", fmt_opt_usize(r.opt_interval_evals)));
        j.push_str(&format!("        \"interval_eval_reduction_pct\": {},\n", fmt_opt_f64(r.interval_eval_reduction_pct)));
        j.push_str(&format!("        \"orig_active_boundary_cells\": {},\n", fmt_opt_usize(r.orig_active_boundary_cells)));
        j.push_str(&format!("        \"opt_active_boundary_cells\": {},\n", fmt_opt_usize(r.opt_active_boundary_cells)));
        j.push_str(&format!("        \"boundary_cell_reduction_pct\": {},\n", fmt_opt_f64(r.boundary_cell_reduction_pct)));
        j.push_str(&format!("        \"orig_proved_pruned_tiles\": {},\n", fmt_opt_usize(r.orig_proved_pruned_tiles)));
        j.push_str(&format!("        \"opt_proved_pruned_tiles\": {}\n", fmt_opt_usize(r.opt_proved_pruned_tiles)));
        j.push_str(if idx + 1 < ab1.len() { "      },\n" } else { "      }\n" });
    }
    j.push_str("    ]\n");
    j.push_str("  },\n");

    // --- Ablation 2 ---
    j.push_str("  \"ablation_2_fidget_spatial_specialization\": {\n");
    j.push_str("    \"scenes\": [\n");
    for (idx, r) in ab2.iter().enumerate() {
        j.push_str("      {\n");
        j.push_str(&format!("        \"scene_name\": \"{}\",\n", json_escape(&r.scene_name)));
        j.push_str(&format!("        \"num_primitives\": {},\n", r.num_primitives));
        j.push_str(&format!("        \"quadtree_max_depth\": {},\n", r.quadtree_max_depth));
        j.push_str(&format!("        \"full_tape_len\": {},\n", r.full_tape_len));
        j.push_str(&format!("        \"avg_leaf_tape_len\": {:.4},\n", r.avg_leaf_tape_len));
        j.push_str(&format!("        \"avg_boundary_leaf_tape_len\": {:.4},\n", r.avg_boundary_leaf_tape_len));
        j.push_str(&format!("        \"min_leaf_tape_len\": {},\n", r.min_leaf_tape_len));
        j.push_str(&format!("        \"tape_len_reduction_pct\": {:.4},\n", r.tape_len_reduction_pct));
        j.push_str(&format!("        \"boundary_tape_len_reduction_pct\": {:.4},\n", r.boundary_tape_len_reduction_pct));
        j.push_str(&format!("        \"total_interval_evals\": {},\n", r.total_interval_evals));
        j.push_str(&format!("        \"active_boundary_cells\": {},\n", r.active_boundary_cells));
        j.push_str(&format!("        \"proved_pruned_tiles\": {},\n", r.proved_pruned_tiles));
        j.push_str(&format!("        \"full_quadtree_ms\": {:.4},\n", r.full_quadtree_ms));
        j.push_str(&format!("        \"specialized_quadtree_ms\": {:.4},\n", r.specialized_quadtree_ms));
        j.push_str(&format!("        \"quadtree_speedup\": {:.4},\n", r.quadtree_speedup));
        j.push_str(&format!("        \"leaf_raster_grid\": {},\n", r.leaf_raster_grid));
        j.push_str(&format!("        \"full_leaf_raster_ms\": {:.4},\n", r.full_leaf_raster_ms));
        j.push_str(&format!("        \"specialized_leaf_raster_ms\": {:.4},\n", r.specialized_leaf_raster_ms));
        j.push_str(&format!("        \"leaf_raster_speedup\": {:.4},\n", r.leaf_raster_speedup));
        j.push_str(&format!("        \"end_to_end_speedup\": {:.4}\n", r.end_to_end_speedup));
        j.push_str(if idx + 1 < ab2.len() { "      },\n" } else { "      }\n" });
    }
    j.push_str("    ]\n");
    j.push_str("  },\n");

    // --- Ablation 3 ---
    j.push_str("  \"ablation_3_direct_manipulation_lm\": {\n");
    j.push_str("    \"families\": [\n");
    for (idx, r) in ab3.iter().enumerate() {
        j.push_str("      {\n");
        j.push_str(&format!("        \"family\": \"{}\",\n", json_escape(r.family)));
        j.push_str(&format!("        \"expression\": \"{}\",\n", json_escape(r.expression)));
        j.push_str(&format!("        \"num_params\": {},\n", r.num_params));
        j.push_str(&format!("        \"num_free_params\": {},\n", r.num_free_params));
        j.push_str(&format!("        \"num_targets\": {},\n", r.num_targets));
        j.push_str(&format!("        \"iterations\": {},\n", r.iterations));
        j.push_str(&format!("        \"initial_residual_norm_sq\": {:.6e},\n", r.initial_residual_norm_sq));
        j.push_str(&format!("        \"final_residual_norm_sq\": {:.6e},\n", r.final_residual_norm_sq));
        j.push_str(&format!("        \"max_param_error\": {:.6e},\n", r.max_param_error));
        j.push_str(&format!("        \"locked_preserved\": {},\n", r.locked_preserved));
        j.push_str(&format!("        \"wall_time_us\": {:.4}\n", r.wall_time_us));
        j.push_str(if idx + 1 < ab3.len() { "      },\n" } else { "      }\n" });
    }
    j.push_str("    ]\n");
    j.push_str("  },\n");

    // --- Benchmark 4 ---
    j.push_str("  \"benchmark_4_throughput\": {\n");
    j.push_str("    \"ssa_tape_eval\": [\n");
    for (idx, r) in tape_tp.iter().enumerate() {
        j.push_str("      {\n");
        j.push_str(&format!("        \"workload\": \"{}\",\n", json_escape(r.workload)));
        j.push_str(&format!("        \"expression\": \"{}\",\n", json_escape(r.expression)));
        j.push_str(&format!("        \"num_instrs\": {},\n", r.num_instrs));
        j.push_str(&format!("        \"num_evals\": {},\n", r.num_evals));
        j.push_str(&format!("        \"rust_elapsed_ms\": {:.4},\n", r.rust_elapsed_ms));
        j.push_str(&format!("        \"rust_million_evals_per_sec\": {:.4},\n", r.rust_million_evals_per_sec));
        j.push_str(&format!("        \"cpp_elapsed_ms\": {:.4},\n", r.cpp_elapsed_ms));
        j.push_str(&format!("        \"cpp_million_evals_per_sec\": {:.4},\n", r.cpp_million_evals_per_sec));
        j.push_str(&format!("        \"cpp_over_rust_speedup\": {:.4},\n", r.cpp_over_rust_speedup));
        j.push_str(&format!("        \"max_parity_abs_err\": {:.6e}\n", r.max_parity_abs_err));
        j.push_str(if idx + 1 < tape_tp.len() { "      },\n" } else { "      }\n" });
    }
    j.push_str("    ],\n");
    j.push_str("    \"rust_synthetic_dataset_gen\": [\n");
    for (idx, r) in ds_tp.iter().enumerate() {
        j.push_str("      {\n");
        j.push_str(&format!("        \"mode\": \"{}\",\n", json_escape(r.mode)));
        j.push_str(&format!("        \"use_egraph\": {},\n", r.use_egraph));
        j.push_str(&format!("        \"num_points_per_expr\": {},\n", r.num_points_per_expr));
        j.push_str(&format!("        \"num_expressions\": {},\n", r.num_expressions));
        j.push_str(&format!("        \"elapsed_ms\": {:.4},\n", r.elapsed_ms));
        j.push_str(&format!("        \"expressions_per_sec\": {:.2},\n", r.expressions_per_sec));
        j.push_str(&format!("        \"avg_prefix_tokens\": {:.2},\n", r.avg_prefix_tokens));
        j.push_str(&format!("        \"total_egraph_steps\": {},\n", r.total_egraph_steps));
        j.push_str(&format!("        \"total_var_occ_saved\": {},\n", r.total_var_occ_saved));
        j.push_str(&format!("        \"max_derivative_error\": {:.6e},\n", r.max_derivative_error));
        j.push_str(&format!("        \"all_interval_sound\": {}\n", r.all_interval_sound));
        j.push_str(if idx + 1 < ds_tp.len() { "      },\n" } else { "      }\n" });
    }
    j.push_str("    ]\n");
    j.push_str("  },\n");

    // --- Benchmark 5 ---
    j.push_str("  \"benchmark_5_complex_and_diff_geom\": {\n");
    j.push_str("    \"diff_geom_surfaces\": [\n");
    for (idx, r) in dg_rows.iter().enumerate() {
        j.push_str("      {\n");
        j.push_str(&format!("        \"surface\": \"{}\",\n", json_escape(r.surface)));
        j.push_str(&format!("        \"max_metric_err\": {:.6e},\n", r.max_metric_err));
        j.push_str(&format!("        \"max_gaussian_curvature_err\": {:.6e},\n", r.max_gaussian_curvature_err));
        j.push_str(&format!("        \"max_mean_curvature_err\": {:.6e},\n", r.max_mean_curvature_err));
        j.push_str(&format!(
            "        \"area_rel_err\": {},\n",
            match r.area_rel_err {
                Some(v) => format!("{:.6e}", v),
                None => "null".to_string(),
            }
        ));
        j.push_str(&format!("        \"num_evals\": {},\n", r.num_evals));
        j.push_str(&format!("        \"elapsed_ms\": {:.4},\n", r.elapsed_ms));
        j.push_str(&format!("        \"million_evals_per_sec\": {:.4}\n", r.million_evals_per_sec));
        j.push_str(if idx + 1 < dg_rows.len() { "      },\n" } else { "      }\n" });
    }
    j.push_str("    ],\n");
    j.push_str("    \"complex_analysis\": [\n");
    for (idx, r) in cx_rows.iter().enumerate() {
        j.push_str("      {\n");
        j.push_str(&format!("        \"name\": \"{}\",\n", json_escape(r.name)));
        j.push_str(&format!("        \"expression\": \"{}\",\n", json_escape(r.expression)));
        j.push_str(&format!("        \"cauchy_riemann_residual\": {:.6e},\n", r.cauchy_riemann_residual));
        j.push_str(&format!("        \"is_holomorphic\": {},\n", r.is_holomorphic));
        j.push_str(&format!("        \"winding_exact\": {:.1},\n", r.winding_exact));
        j.push_str(&format!("        \"winding_measured\": {:.12},\n", r.winding_measured));
        j.push_str(&format!("        \"winding_abs_err\": {:.6e},\n", r.winding_abs_err));
        j.push_str(&format!("        \"domain_plot_grid\": {},\n", r.domain_plot_grid));
        j.push_str(&format!("        \"domain_plot_ms\": {:.4},\n", r.domain_plot_ms));
        j.push_str(&format!("        \"million_pixels_per_sec\": {:.4},\n", r.million_pixels_per_sec));
        j.push_str(&format!("        \"detected_zeros\": {},\n", r.detected_zeros));
        j.push_str(&format!("        \"detected_poles\": {},\n", r.detected_poles));
        j.push_str(&format!("        \"max_singularity_pos_err\": {:.6e}\n", r.max_singularity_pos_err));
        j.push_str(if idx + 1 < cx_rows.len() { "      },\n" } else { "      }\n" });
    }
    j.push_str("    ]\n");
    j.push_str("  }\n");
    j.push_str("}\n");

    j
}

fn usage(message: &str) -> ! {
    eprintln!("cartesian_bench: {message}\nusage: cartesian_bench [OUTPUT.json]");
    std::process::exit(2)
}

/// Opens the output for writing without truncating it, so that a bad path is reported before the
/// measurements and an existing file survives a failed run.
fn open_output(path: &Path) -> std::io::Result<fs::File> {
    if let Some(dir) = path.parent().filter(|d| !d.as_os_str().is_empty()) {
        fs::create_dir_all(dir)?;
    }
    fs::OpenOptions::new().create(true).write(true).truncate(false).open(path)
}

/// Replaces the contents of a regular file. A device or pipe such as `/dev/stdout` has no length to reset.
fn write_output(file: &mut fs::File, json: &str) -> std::io::Result<()> {
    if file.metadata()?.is_file() {
        file.set_len(0)?;
    }
    file.write_all(json.as_bytes())
}

fn main() {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    let out_path = match args.as_slice() {
        [] => None,
        [path] if !path.to_string_lossy().starts_with('-') => Some(PathBuf::from(path)),
        [flag] => usage(&format!("unknown option {}", flag.to_string_lossy())),
        _ => usage("at most one output path"),
    };
    let output = out_path.map(|path| match open_output(&path) {
        Ok(file) => (path, file),
        Err(e) => usage(&format!("cannot write {}: {e}", path.display())),
    });

    let root = repo_root();
    let checker = axioma_checker(&root);

    let ab1 = run_ablation_1(&checker);
    let sample = run_lean_sample(&checker);
    let ab2 = run_ablation_2();
    let ab3 = run_ablation_3();
    let (tape_tp, ds_tp) = run_benchmark_4();
    let (dg_rows, cx_rows) = run_benchmark_5();

    let json = render_json(&ab1, &sample, &ab2, &ab3, &tape_tp, &ds_tp, &dg_rows, &cx_rows);

    match output {
        Some((path, mut file)) => {
            if let Err(e) = write_output(&mut file, &json) {
                eprintln!("cartesian_bench: cannot write {}: {e}", path.display());
                std::process::exit(1);
            }
            println!("\nWrote the measurements to {}", path.display());
        }
        None => println!("\nNo output path given: the measurements were not saved."),
    }
}
