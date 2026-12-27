//! Interval, simplified-interval, affine and combined enclosures: box widths and quadtree work.
//!
//! The cases are hand-picked to show correlation between subterms; `bench_implicit1k` reports a
//! broader suite. `affine_evals` counts tiles visited by the combined plotter, and
//! `affine_form_evals` its additional joint interval and affine evaluations.
//!
//! Usage: `bench_affine [output.json]`.

use std::time::Instant;

use abscissa::{AffineForm, CostModel, Interval, Tape, parse_expr, parse_implicit, simplify_certified};
use ordinate::{certified_plot_2d, certified_plot_2d_affine_with_stats};

struct BoxCase {
    name: &'static str,
    expr: &'static str,
    vars: &'static [&'static str],
    bounds: &'static [(f64, f64)],
}

struct QuadCase {
    name: &'static str,
    expr: &'static str,
    x_bounds: (f64, f64),
    y_bounds: (f64, f64),
    max_depth: u32,
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.len() > 1 || args.iter().any(|a| a.starts_with('-')) {
        eprintln!("usage: bench_affine [OUTPUT.json]");
        std::process::exit(2);
    }
    let box_cases = [
        BoxCase {
            name: "correlated_parabola",
            expr: "x^2 - x",
            vars: &["x"],
            bounds: &[(0.0, 1.0)],
        },
        BoxCase {
            name: "binomial_cancellation",
            expr: "(x - 1)^2 - x^2 + 2 * x",
            vars: &["x"],
            bounds: &[(-2.0, 3.0)],
        },
        BoxCase {
            name: "double_root_annulus",
            expr: "(x^2 + y^2 - 1)^2 - 0.1",
            vars: &["x", "y"],
            bounds: &[(0.4, 0.9), (0.4, 0.9)],
        },
        BoxCase {
            name: "logistic_sum_2d",
            expr: "x * (1 - x) + y * (1 - y)",
            vars: &["x", "y"],
            bounds: &[(0.0, 1.0), (0.0, 1.0)],
        },
        BoxCase {
            name: "wilkinson_correlated_cubic",
            expr: "x * (x - 1) * (x - 2) - (x^3 - 3 * x^2)",
            vars: &["x"],
            bounds: &[(0.2, 1.2)],
        },
        BoxCase {
            name: "correlated_rational",
            expr: "(x + 2) / (x + 3) - x / (x + 3)",
            vars: &["x"],
            bounds: &[(0.0, 4.0)],
        },
    ];

    let quad_cases = [
        QuadCase {
            name: "logistic_2d_contour",
            expr: "x * (1 - x) + y * (1 - y) - 0.35 = 0",
            x_bounds: (-1.5, 2.5),
            y_bounds: (-1.5, 2.5),
            max_depth: 7,
        },
        QuadCase {
            name: "double_root_annulus_curve",
            expr: "(x^2 + y^2 - 1)^2 - 0.1 = 0",
            x_bounds: (-2.0, 2.0),
            y_bounds: (-2.0, 2.0),
            max_depth: 7,
        },
        QuadCase {
            name: "correlated_saddle_quadratic",
            expr: "x^2 - x + y^2 - y + 0.15 = 0",
            x_bounds: (-1.5, 2.5),
            y_bounds: (-1.5, 2.5),
            max_depth: 7,
        },
        QuadCase {
            name: "correlated_trig_drift",
            expr: "sin(x) - 0.5 * x + y^2 - y = 0",
            x_bounds: (-2.0, 2.0),
            y_bounds: (-1.5, 2.5),
            max_depth: 7,
        },
    ];

    let mut out = String::new();
    out.push_str("{\n");
    out.push_str("  \"box_width_ablation\": [\n");

    let mut sum_ia_w = 0.0;
    let mut sum_eg_w = 0.0;
    let mut sum_af_w = 0.0;
    let mut sum_hy_w = 0.0;

    for (idx, c) in box_cases.iter().enumerate() {
        let expr = parse_expr(c.expr).expect("parse box expr");
        let cert = simplify_certified(&expr, CostModel::IntervalTight, 512);
        let t_orig = Tape::compile(&expr, c.vars);
        let t_opt = Tape::compile(&cert.optimized, c.vars);

        let iv_in: Vec<Interval> = c.bounds.iter().map(|&(a, b)| Interval::new(a, b)).collect();
        let af_in: Vec<AffineForm> = iv_in
            .iter()
            .enumerate()
            .map(|(i, &iv)| AffineForm::from_interval(iv, (i + 1) as u32))
            .collect();

        let (ia_iv, _) = t_orig.eval_interval(&iv_in);
        let (eg_iv, _) = t_opt.eval_interval(&iv_in);
        let af_iv = t_orig.eval_affine(&af_in).to_interval();

        let hy_iv = t_orig.eval_hybrid(&iv_in).range;

        let ia_w = ia_iv.hi - ia_iv.lo;
        let eg_w = eg_iv.hi - eg_iv.lo;
        let af_w = af_iv.hi - af_iv.lo;
        let hy_w = hy_iv.hi - hy_iv.lo;
        sum_ia_w += ia_w;
        sum_eg_w += eg_w;
        sum_af_w += af_w;
        sum_hy_w += hy_w;

        let red_pct = if ia_w > 0.0 {
            100.0 * (1.0 - af_w / ia_w)
        } else {
            0.0
        };

        out.push_str(&format!(
            "    {{\n      \"name\": \"{}\",\n      \"expr\": \"{}\",\n      \"naive_ia_width\": {:.12},\n      \"egraph_ia_width\": {:.12},\n      \"affine_width\": {:.12},\n      \"combined_width\": {:.12},\n      \"affine_vs_naive_reduction_pct\": {:.6}\n    }}{}\n",
            c.name,
            c.expr,
            ia_w,
            eg_w,
            af_w,
            hy_w,
            red_pct,
            if idx + 1 < box_cases.len() { "," } else { "" }
        ));
    }
    out.push_str("  ],\n");
    out.push_str(&format!(
        "  \"box_width_totals\": {{\n    \"naive_ia_total_width\": {:.12},\n    \"egraph_ia_total_width\": {:.12},\n    \"affine_total_width\": {:.12},\n    \"combined_total_width\": {:.12},\n    \"overall_affine_vs_naive_reduction_pct\": {:.6}\n  }},\n",
        sum_ia_w,
        sum_eg_w,
        sum_af_w,
        sum_hy_w,
        100.0 * (1.0 - sum_af_w / sum_ia_w)
    ));

    out.push_str("  \"quadtree_2d_ablation\": [\n");
    let mut tot_ia_evals = 0usize;
    let mut tot_eg_evals = 0usize;
    let mut tot_af_evals = 0usize;
    let mut tot_af_forms = 0usize;
    let mut tot_ia_cells = 0usize;
    let mut tot_af_cells = 0usize;

    for (idx, q) in quad_cases.iter().enumerate() {
        let expr = parse_implicit(q.expr).expect("parse quad expr");
        let cert = simplify_certified(&expr, CostModel::IntervalTight, 512);
        let t_orig = Tape::compile(&expr, &["x", "y"]);
        let t_opt = Tape::compile(&cert.optimized, &["x", "y"]);

        let t0 = Instant::now();
        let ia_res = certified_plot_2d(&t_orig, q.x_bounds, q.y_bounds, q.max_depth);
        let ia_ms = t0.elapsed().as_secs_f64() * 1e3;

        let eg_res = certified_plot_2d(&t_opt, q.x_bounds, q.y_bounds, q.max_depth);

        let t1 = Instant::now();
        let (af_res, af_stats) = certified_plot_2d_affine_with_stats(&t_orig, q.x_bounds, q.y_bounds, q.max_depth);
        let af_ms = t1.elapsed().as_secs_f64() * 1e3;

        tot_ia_evals += ia_res.total_interval_evals;
        tot_eg_evals += eg_res.total_interval_evals;
        tot_af_evals += af_res.total_interval_evals;
        tot_af_forms += af_stats.affine_evals;
        tot_ia_cells += ia_res.active_boundary_cells;
        tot_af_cells += af_res.active_boundary_cells;

        let eval_red = 100.0
            * (1.0 - af_res.total_interval_evals as f64 / ia_res.total_interval_evals as f64);
        let cell_red = 100.0
            * (1.0 - af_res.active_boundary_cells as f64 / ia_res.active_boundary_cells as f64);

        out.push_str(&format!(
            "    {{\n      \"name\": \"{}\",\n      \"expr\": \"{}\",\n      \"max_depth\": {},\n      \"naive_ia_evals\": {},\n      \"egraph_ia_evals\": {},\n      \"affine_evals\": {},\n      \"affine_form_evals\": {},\n      \"eval_reduction_pct\": {:.6},\n      \"naive_ia_boundary_cells\": {},\n      \"affine_boundary_cells\": {},\n      \"boundary_cell_reduction_pct\": {:.6},\n      \"naive_ia_ms\": {:.6},\n      \"affine_ms\": {:.6}\n    }}{}\n",
            q.name,
            q.expr,
            q.max_depth,
            ia_res.total_interval_evals,
            eg_res.total_interval_evals,
            af_res.total_interval_evals,
            af_stats.affine_evals,
            eval_red,
            ia_res.active_boundary_cells,
            af_res.active_boundary_cells,
            cell_red,
            ia_ms,
            af_ms,
            if idx + 1 < quad_cases.len() { "," } else { "" }
        ));
    }
    out.push_str("  ],\n");
    out.push_str(&format!(
        "  \"quadtree_2d_totals\": {{\n    \"naive_ia_evals\": {},\n    \"egraph_ia_evals\": {},\n    \"affine_evals\": {},\n    \"affine_form_evals\": {},\n    \"overall_eval_reduction_pct\": {:.6},\n    \"naive_ia_boundary_cells\": {},\n    \"affine_boundary_cells\": {},\n    \"overall_boundary_cell_reduction_pct\": {:.6}\n  }}\n",
        tot_ia_evals,
        tot_eg_evals,
        tot_af_evals,
        tot_af_forms,
        100.0 * (1.0 - tot_af_evals as f64 / tot_ia_evals as f64),
        tot_ia_cells,
        tot_af_cells,
        100.0 * (1.0 - tot_af_cells as f64 / tot_ia_cells as f64)
    ));
    out.push_str("}\n");

    if let Some(path) = args.first() {
        std::fs::write(path, &out).expect("write affine bench json");
    } else {
        print!("{}", out);
    }
}
