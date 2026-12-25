//! Implicit-1K Certified 2D Curve Benchmark (`Ordinate` + `Abscissa`).
//!
//! Evaluates 1,000 reproducible 2D implicit curves across 5 mathematical families (200 each)
//! at quadtree depth `max_depth = 6`, comparing Naive Interval Arithmetic vs. Affine Arithmetic
//! (and E-Graph-Tightened IA on correlated polynomials), and verifying 0 false-negative prunes
//! across all 200 zero-sign-change squared varieties.

use std::time::Instant;

use abscissa::{BinOp, CostModel, Expr, SplitMix64, Tape, UnaryOp, simplify_certified};
use ordinate::{CellClass, CertifiedPlotResult, certified_plot_2d, certified_plot_2d_affine};

struct CurveSpec {
    expr: Expr,
    /// Optional known exact root `(x*, y*)` inside the plot box for zero-false-negative verification.
    witness: Option<(f64, f64)>,
}

fn witness_covered(res: &CertifiedPlotResult, wx: f64, wy: f64) -> bool {
    res.cells.iter().any(|c| {
        c.class == CellClass::ActiveBoundary
            && wx >= c.x0 - 1e-12
            && wx <= c.x1 + 1e-12
            && wy >= c.y0 - 1e-12
            && wy <= c.y1 + 1e-12
    })
}

fn gen_zero_sign_change(rng: &mut SplitMix64, count: usize) -> Vec<CurveSpec> {
    let x = Expr::var("x");
    let y = Expr::var("y");
    let mut out = Vec::with_capacity(count);
    for i in 0..count {
        let spec = match i % 3 {
            0 => {
                // Squared circle: ((x - cx)^2 + (y - cy)^2 - r^2)^2 = 0
                let cx = -0.8 + 1.6 * rng.next_f64();
                let cy = -0.8 + 1.6 * rng.next_f64();
                let r = 0.6 + 1.1 * rng.next_f64();
                let dx = Expr::sub(x.clone(), Expr::num(cx));
                let dy = Expr::sub(y.clone(), Expr::num(cy));
                let inner = Expr::sub(Expr::add(Expr::sq(dx), Expr::sq(dy)), Expr::num(r * r));
                CurveSpec {
                    expr: Expr::sq(inner),
                    witness: Some((cx + r, cy)),
                }
            }
            1 => {
                // Squared ellipse: (a*(x - cx)^2 + b*(y - cy)^2 - r^2)^2 = 0
                let cx = -0.6 + 1.2 * rng.next_f64();
                let cy = -0.6 + 1.2 * rng.next_f64();
                let a = 0.7 + 1.3 * rng.next_f64();
                let b = 0.7 + 1.3 * rng.next_f64();
                let r2 = 0.8 + 1.4 * rng.next_f64();
                let dx = Expr::sub(x.clone(), Expr::num(cx));
                let dy = Expr::sub(y.clone(), Expr::num(cy));
                let inner = Expr::sub(
                    Expr::add(Expr::mul(Expr::num(a), Expr::sq(dx)), Expr::mul(Expr::num(b), Expr::sq(dy))),
                    Expr::num(r2),
                );
                let wx = cx + (r2 / a).sqrt();
                CurveSpec {
                    expr: Expr::sq(inner),
                    witness: Some((wx, cy)),
                }
            }
            _ => {
                // Squared parabola: (a*x^2 - y - c)^2 = 0
                let a = 0.3 + 0.8 * rng.next_f64();
                let c = -0.8 + 1.6 * rng.next_f64();
                let inner = Expr::sub(
                    Expr::sub(Expr::mul(Expr::num(a), Expr::sq(x.clone())), y.clone()),
                    Expr::num(c),
                );
                CurveSpec {
                    expr: Expr::sq(inner),
                    witness: Some((0.0, -c)),
                }
            }
        };
        out.push(spec);
    }
    out
}

fn gen_cusps_and_self_intersections(rng: &mut SplitMix64, count: usize) -> Vec<CurveSpec> {
    let x = Expr::var("x");
    let y = Expr::var("y");
    let mut out = Vec::with_capacity(count);
    for i in 0..count {
        let expr = match i % 4 {
            0 => {
                // Cuspidal cubic: y^2 - a * (x - cx)^3 = 0
                let a = 0.4 + 1.4 * rng.next_f64();
                let cx = -0.6 + 1.2 * rng.next_f64();
                let dx = Expr::sub(x.clone(), Expr::num(cx));
                Expr::sub(
                    Expr::sq(y.clone()),
                    Expr::mul(Expr::num(a), Expr::mul(Expr::sq(dx.clone()), dx)),
                )
            }
            1 => {
                // Bernoulli lemniscate: (x^2 + y^2)^2 - a * (x^2 - y^2) = 0
                let a = 1.0 + 3.0 * rng.next_f64();
                let r2 = Expr::add(Expr::sq(x.clone()), Expr::sq(y.clone()));
                let diff = Expr::sub(Expr::sq(x.clone()), Expr::sq(y.clone()));
                Expr::sub(Expr::sq(r2), Expr::mul(Expr::num(a), diff))
            }
            2 => {
                // Nodal cubic: y^2 - x^2 * (x + a) = 0
                let a = 0.5 + 1.5 * rng.next_f64();
                Expr::sub(
                    Expr::sq(y.clone()),
                    Expr::mul(Expr::sq(x.clone()), Expr::add(x.clone(), Expr::num(a))),
                )
            }
            _ => {
                // Crossing hyperbola/grid: (x^2 - a)*(y^2 - b) = 0
                let a = 0.5 + 2.0 * rng.next_f64();
                let b = 0.5 + 2.0 * rng.next_f64();
                Expr::mul(
                    Expr::sub(Expr::sq(x.clone()), Expr::num(a)),
                    Expr::sub(Expr::sq(y.clone()), Expr::num(b)),
                )
            }
        };
        out.push(CurveSpec { expr, witness: None });
    }
    out
}

fn gen_correlated_polynomials(rng: &mut SplitMix64, count: usize) -> Vec<CurveSpec> {
    let x = Expr::var("x");
    let y = Expr::var("y");
    let mut out = Vec::with_capacity(count);
    for i in 0..count {
        let expr = match i % 3 {
            0 => {
                // Logistic-like correlated sum: x*(a - x) + y*(b - y) - c = 0 (always real-valued for c < 0.5)
                let a = rng.gen_range_i64(1, 3);
                let b = rng.gen_range_i64(1, 3);
                let c = 0.05 + 0.35 * rng.next_f64();
                Expr::sub(
                    Expr::add(
                        Expr::mul(x.clone(), Expr::sub(Expr::int(a), x.clone())),
                        Expr::mul(y.clone(), Expr::sub(Expr::int(b), y.clone())),
                    ),
                    Expr::num(c),
                )
            }
            1 => {
                // Correlated quadratic with linear cancellation: x^2 - a*x + y^2 - b*y + c = 0
                let a = rng.gen_nonzero_i64(2);
                let b = rng.gen_nonzero_i64(2);
                let c = -1.0 + 1.2 * rng.next_f64();
                Expr::add(
                    Expr::add(
                        Expr::sub(Expr::sq(x.clone()), Expr::mul(Expr::int(a), x.clone())),
                        Expr::sub(Expr::sq(y.clone()), Expr::mul(Expr::int(b), y.clone())),
                    ),
                    Expr::num(c),
                )
            }
            _ => {
                // Expanded factorable bilinear form: x*y + x*a + y*b - c = 0
                let a = rng.gen_nonzero_i64(2);
                let b = rng.gen_nonzero_i64(2);
                let c = rng.gen_nonzero_i64(3);
                Expr::sub(
                    Expr::add(
                        Expr::add(
                            Expr::mul(x.clone(), y.clone()),
                            Expr::mul(x.clone(), Expr::int(a)),
                        ),
                        Expr::mul(y.clone(), Expr::int(b)),
                    ),
                    Expr::int(c),
                )
            }
        };
        out.push(CurveSpec { expr, witness: None });
    }
    out
}

fn gen_trig_transcendental(rng: &mut SplitMix64, count: usize) -> Vec<CurveSpec> {
    let x = Expr::var("x");
    let y = Expr::var("y");
    let mut out = Vec::with_capacity(count);
    for i in 0..count {
        let expr = match i % 3 {
            0 => {
                // sin(a*x) - k*x + y^2 - b*y = 0
                let a = 0.8 + 1.2 * rng.next_f64();
                let k = 0.3 + 0.6 * rng.next_f64();
                let b = 0.5 + 1.5 * rng.next_f64();
                Expr::add(
                    Expr::sub(
                        Expr::unary(UnaryOp::Sin, Expr::mul(Expr::num(a), x.clone())),
                        Expr::mul(Expr::num(k), x.clone()),
                    ),
                    Expr::sub(Expr::sq(y.clone()), Expr::mul(Expr::num(b), y.clone())),
                )
            }
            1 => {
                // sin(a*x) + cos(b*y) - c = 0
                let a = 0.8 + 1.6 * rng.next_f64();
                let b = 0.8 + 1.6 * rng.next_f64();
                let c = -0.8 + 1.6 * rng.next_f64();
                Expr::sub(
                    Expr::add(
                        Expr::unary(UnaryOp::Sin, Expr::mul(Expr::num(a), x.clone())),
                        Expr::unary(UnaryOp::Cos, Expr::mul(Expr::num(b), y.clone())),
                    ),
                    Expr::num(c),
                )
            }
            _ => {
                // exp(0.35 * x) - y^2 - c = 0
                let s = 0.25 + 0.3 * rng.next_f64();
                let c = 0.2 + 0.8 * rng.next_f64();
                Expr::sub(
                    Expr::sub(
                        Expr::unary(UnaryOp::Exp, Expr::mul(Expr::num(s), x.clone())),
                        Expr::sq(y.clone()),
                    ),
                    Expr::num(c),
                )
            }
        };
        out.push(CurveSpec { expr, witness: None });
    }
    out
}

fn gen_csg_composites(rng: &mut SplitMix64, count: usize) -> Vec<CurveSpec> {
    let x = Expr::var("x");
    let y = Expr::var("y");
    let mut out = Vec::with_capacity(count);
    for i in 0..count {
        let cx1 = -1.4 + 1.0 * rng.next_f64();
        let cy1 = -1.0 + 2.0 * rng.next_f64();
        let r1 = 0.7 + 0.7 * rng.next_f64();
        let cx2 = 0.4 + 1.0 * rng.next_f64();
        let cy2 = -1.0 + 2.0 * rng.next_f64();
        let r2 = 0.7 + 0.7 * rng.next_f64();

        let d1 = Expr::sub(
            Expr::add(
                Expr::sq(Expr::sub(x.clone(), Expr::num(cx1))),
                Expr::sq(Expr::sub(y.clone(), Expr::num(cy1))),
            ),
            Expr::num(r1 * r1),
        );
        let d2 = Expr::sub(
            Expr::add(
                Expr::sq(Expr::sub(x.clone(), Expr::num(cx2))),
                Expr::sq(Expr::sub(y.clone(), Expr::num(cy2))),
            ),
            Expr::num(r2 * r2),
        );
        let expr = if i % 2 == 0 {
            Expr::binary(BinOp::Min, d1, d2)
        } else {
            let box_sdf = Expr::binary(
                BinOp::Max,
                Expr::sub(Expr::unary(UnaryOp::Abs, x.clone()), Expr::num(1.5)),
                Expr::sub(Expr::unary(UnaryOp::Abs, y.clone()), Expr::num(1.5)),
            );
            Expr::binary(BinOp::Max, d1, box_sdf)
        };
        out.push(CurveSpec { expr, witness: None });
    }
    out
}

struct FamilyResult {
    name: &'static str,
    curves: usize,
    missed_ia: usize,
    missed_affine: usize,
    witness_fn_ia: usize,
    witness_fn_affine: usize,
    ia_evals: usize,
    egraph_ia_evals: Option<usize>,
    affine_evals: usize,
    ia_boundary_cells: usize,
    affine_boundary_cells: usize,
    ia_ms: f64,
    affine_ms: f64,
}

fn eval_family(
    name: &'static str,
    specs: &[CurveSpec],
    run_egraph: bool,
    bounds: (f64, f64),
    max_depth: u32,
) -> FamilyResult {
    let mut missed_ia = 0usize;
    let mut missed_affine = 0usize;
    let mut witness_fn_ia = 0usize;
    let mut witness_fn_affine = 0usize;
    let mut ia_evals = 0usize;
    let mut eg_evals = 0usize;
    let mut af_evals = 0usize;
    let mut ia_cells = 0usize;
    let mut af_cells = 0usize;

    let tapes: Vec<Tape> = specs.iter().map(|s| Tape::compile(&s.expr, &["x", "y"])).collect();

    let t0 = Instant::now();
    for (spec, tape) in specs.iter().zip(tapes.iter()) {
        let r = certified_plot_2d(tape, bounds, bounds, max_depth);
        if r.active_boundary_cells == 0 {
            missed_ia += 1;
        }
        if let Some((wx, wy)) = spec.witness {
            if !witness_covered(&r, wx, wy) {
                witness_fn_ia += 1;
            }
        }
        ia_evals += r.total_interval_evals;
        ia_cells += r.active_boundary_cells;
    }
    let ia_ms = t0.elapsed().as_secs_f64() * 1e3;

    if run_egraph {
        for spec in specs {
            let cert = simplify_certified(&spec.expr, CostModel::IntervalTight, 256);
            let opt_tape = Tape::compile(&cert.optimized, &["x", "y"]);
            let r = certified_plot_2d(&opt_tape, bounds, bounds, max_depth);
            eg_evals += r.total_interval_evals;
        }
    }

    let t1 = Instant::now();
    for (spec, tape) in specs.iter().zip(tapes.iter()) {
        let r = certified_plot_2d_affine(tape, bounds, bounds, max_depth);
        if r.active_boundary_cells == 0 {
            missed_affine += 1;
        }
        if let Some((wx, wy)) = spec.witness {
            if !witness_covered(&r, wx, wy) {
                witness_fn_affine += 1;
            }
        }
        af_evals += r.total_interval_evals;
        af_cells += r.active_boundary_cells;
    }
    let affine_ms = t1.elapsed().as_secs_f64() * 1e3;

    FamilyResult {
        name,
        curves: specs.len(),
        missed_ia,
        missed_affine,
        witness_fn_ia,
        witness_fn_affine,
        ia_evals,
        egraph_ia_evals: if run_egraph { Some(eg_evals) } else { None },
        affine_evals: af_evals,
        ia_boundary_cells: ia_cells,
        affine_boundary_cells: af_cells,
        ia_ms,
        affine_ms,
    }
}

fn main() {
    let mut rng = SplitMix64::new(0x13A0_1000_2026);
    let bounds = (-3.0, 3.0);
    let max_depth = 6u32;

    let fam1 = gen_zero_sign_change(&mut rng, 200);
    let fam2 = gen_cusps_and_self_intersections(&mut rng, 200);
    let fam3 = gen_correlated_polynomials(&mut rng, 200);
    let fam4 = gen_trig_transcendental(&mut rng, 200);
    let fam5 = gen_csg_composites(&mut rng, 200);

    let results = [
        eval_family("zero_sign_change_squared", &fam1, false, bounds, max_depth),
        eval_family("cusps_and_self_intersections", &fam2, false, bounds, max_depth),
        eval_family("correlated_polynomials", &fam3, true, bounds, max_depth),
        eval_family("trig_and_transcendental", &fam4, false, bounds, max_depth),
        eval_family("csg_min_max_composites", &fam5, false, bounds, max_depth),
    ];

    // Strict soundness gate: 0 missed zero-sign-change curves & 0 false-negative witness prunes!
    assert_eq!(results[0].missed_ia, 0, "Naive IA missed a zero-sign-change curve");
    assert_eq!(results[0].missed_affine, 0, "Affine IA missed a zero-sign-change curve");
    assert_eq!(results[0].witness_fn_ia, 0, "Naive IA had a false-negative witness prune");
    assert_eq!(results[0].witness_fn_affine, 0, "Affine IA had a false-negative witness prune");

    let tot_curves: usize = results.iter().map(|r| r.curves).sum();
    let tot_ia_evals: usize = results.iter().map(|r| r.ia_evals).sum();
    let tot_af_evals: usize = results.iter().map(|r| r.affine_evals).sum();
    let tot_ia_cells: usize = results.iter().map(|r| r.ia_boundary_cells).sum();
    let tot_af_cells: usize = results.iter().map(|r| r.affine_boundary_cells).sum();
    let tot_ia_ms: f64 = results.iter().map(|r| r.ia_ms).sum();
    let tot_af_ms: f64 = results.iter().map(|r| r.affine_ms).sum();

    let mut out = String::new();
    out.push_str("{\n");
    out.push_str(&format!("  \"total_curves\": {},\n", tot_curves));
    out.push_str(&format!("  \"max_depth\": {},\n", max_depth));
    out.push_str("  \"domain\": [-3.0, 3.0],\n");
    out.push_str(&format!(
        "  \"zero_sign_change_missed_ia\": {},\n  \"zero_sign_change_missed_affine\": {},\n  \"zero_sign_change_false_negatives_ia\": {},\n  \"zero_sign_change_false_negatives_affine\": {},\n",
        results[0].missed_ia,
        results[0].missed_affine,
        results[0].witness_fn_ia,
        results[0].witness_fn_affine
    ));
    out.push_str(&format!(
        "  \"totals\": {{\n    \"naive_ia_evals\": {},\n    \"affine_evals\": {},\n    \"overall_eval_reduction_pct\": {:.4},\n    \"naive_ia_boundary_cells\": {},\n    \"affine_boundary_cells\": {},\n    \"overall_boundary_cell_reduction_pct\": {:.4},\n    \"naive_ia_elapsed_ms\": {:.3},\n    \"affine_elapsed_ms\": {:.3},\n    \"naive_ia_curves_per_sec\": {:.2},\n    \"affine_curves_per_sec\": {:.2}\n  }},\n",
        tot_ia_evals,
        tot_af_evals,
        100.0 * (1.0 - tot_af_evals as f64 / tot_ia_evals as f64),
        tot_ia_cells,
        tot_af_cells,
        100.0 * (1.0 - tot_af_cells as f64 / tot_ia_cells as f64),
        tot_ia_ms,
        tot_af_ms,
        (tot_curves as f64) / (tot_ia_ms * 1e-3),
        (tot_curves as f64) / (tot_af_ms * 1e-3)
    ));
    out.push_str("  \"families\": [\n");
    for (idx, r) in results.iter().enumerate() {
        let eg_str = match r.egraph_ia_evals {
            Some(v) => format!("{}", v),
            None => "null".to_string(),
        };
        out.push_str(&format!(
            "    {{\n      \"name\": \"{}\",\n      \"curves\": {},\n      \"missed_ia\": {},\n      \"missed_affine\": {},\n      \"naive_ia_evals\": {},\n      \"egraph_ia_evals\": {},\n      \"affine_evals\": {},\n      \"eval_reduction_pct\": {:.4},\n      \"naive_ia_boundary_cells\": {},\n      \"affine_boundary_cells\": {},\n      \"boundary_cell_reduction_pct\": {:.4},\n      \"naive_ia_curves_per_sec\": {:.2},\n      \"affine_curves_per_sec\": {:.2}\n    }}{}\n",
            r.name,
            r.curves,
            r.missed_ia,
            r.missed_affine,
            r.ia_evals,
            eg_str,
            r.affine_evals,
            100.0 * (1.0 - r.affine_evals as f64 / r.ia_evals as f64),
            r.ia_boundary_cells,
            r.affine_boundary_cells,
            100.0 * (1.0 - r.affine_boundary_cells as f64 / r.ia_boundary_cells as f64),
            (r.curves as f64) / (r.ia_ms * 1e-3),
            (r.curves as f64) / (r.affine_ms * 1e-3),
            if idx + 1 < results.len() { "," } else { "" }
        ));
    }
    out.push_str("  ]\n");
    out.push_str("}\n");

    if let Some(path) = std::env::args().nth(1) {
        std::fs::write(&path, &out).expect("write implicit1k json");
    } else {
        print!("{}", out);
    }
}
