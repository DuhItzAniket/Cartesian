//! Implicit-1K benchmark: 1,000 implicit curves in five families, plotted to depth 6 by interval
//! arithmetic alone and with the additional affine enclosure, plus a list of hard cases.
//!
//! Every plot is checked against zeros located by exactly verified sign changes (see
//! `ordinate::implicit_suite`). The program aborts if any of them lies in a tile that was declared
//! free of zeros, or if the affine plotter visits more tiles than the interval plotter.
//!
//! Usage: `bench_implicit1k [output.json]`.

use std::fmt::Write;
use std::time::Instant;

use abscissa::{CostModel, SplitMix64, Tape, simplify_certified};
use ordinate::implicit_suite::{
    Curve, ZeroBracket, confirmed_cells, families, hard_cases, missed_zeros, zero_brackets,
};
use ordinate::{
    AffinePlotStats, CellClass, CertifiedPlotResult, certified_plot_2d, certified_plot_2d_affine_with_stats,
};

/// Lines per axis and scan points per line used to find zeros of each curve. The odd number of
/// points keeps the scan off the round coordinates at which some curves run.
const LINES: usize = 20;
const SAMPLES: usize = 97;

/// The approximate zero computed from the curve parameters lies within 1e-12 of an undecided tile.
fn near_zero_covered(plot: &CertifiedPlotResult, (x, y): (f64, f64)) -> bool {
    const SLACK: f64 = 1e-12;
    plot.cells.iter().any(|c| {
        c.class == CellClass::ActiveBoundary
            && (c.x0 - SLACK..=c.x1 + SLACK).contains(&x)
            && (c.y0 - SLACK..=c.y1 + SLACK).contains(&y)
    })
}

#[derive(Default)]
struct PlotterTotals {
    tiles: usize,
    boundary_cells: usize,
    /// Plots without any undecided tile.
    empty_plots: usize,
    near_zeros_missed: usize,
    zeros_missed: usize,
    confirmed_cells: usize,
    seconds: f64,
}

impl PlotterTotals {
    fn add(&mut self, plot: &CertifiedPlotResult, curve: &Curve, zeros: &[ZeroBracket]) {
        self.tiles += plot.total_interval_evals;
        self.boundary_cells += plot.active_boundary_cells;
        self.empty_plots += (plot.active_boundary_cells == 0) as usize;
        self.near_zeros_missed += curve.near_zero.is_some_and(|p| !near_zero_covered(plot, p)) as usize;
        self.zeros_missed += missed_zeros(plot, zeros);
        self.confirmed_cells += confirmed_cells(plot, zeros);
    }

    fn merge(&mut self, o: &Self) {
        self.tiles += o.tiles;
        self.boundary_cells += o.boundary_cells;
        self.empty_plots += o.empty_plots;
        self.near_zeros_missed += o.near_zeros_missed;
        self.zeros_missed += o.zeros_missed;
        self.confirmed_cells += o.confirmed_cells;
        self.seconds += o.seconds;
    }
}

#[derive(Default)]
struct Row {
    curves: usize,
    zeros: usize,
    curves_with_zeros: usize,
    ia: PlotterTotals,
    affine: PlotterTotals,
    affine_stats: AffinePlotStats,
    egraph_tiles: Option<usize>,
}

fn run(curves: &[Curve], bounds: (f64, f64), depth: u32, egraph: bool, rng: &mut SplitMix64) -> Row {
    let mut row = Row { curves: curves.len(), ..Row::default() };
    let tapes: Vec<Tape> = curves.iter().map(|c| Tape::compile(&c.expr, &["x", "y"])).collect();

    let t = Instant::now();
    let ia: Vec<_> = tapes.iter().map(|t| certified_plot_2d(t, bounds, bounds, depth)).collect();
    row.ia.seconds = t.elapsed().as_secs_f64();
    let t = Instant::now();
    let affine: Vec<_> =
        tapes.iter().map(|t| certified_plot_2d_affine_with_stats(t, bounds, bounds, depth)).collect();
    row.affine.seconds = t.elapsed().as_secs_f64();

    for ((curve, ia), (af, stats)) in curves.iter().zip(&ia).zip(&affine) {
        let sign_tape = Tape::compile(&curve.sign_changing, &["x", "y"]);
        let zeros = zero_brackets(&sign_tape, bounds, LINES, SAMPLES, rng);
        row.zeros += zeros.len();
        row.curves_with_zeros += !zeros.is_empty() as usize;
        row.ia.add(ia, curve, &zeros);
        row.affine.add(af, curve, &zeros);
        row.affine_stats.affine_evals += stats.affine_evals;
        row.affine_stats.affine_pruned_tiles += stats.affine_pruned_tiles;
        assert!(af.total_interval_evals <= ia.total_interval_evals, "affine plot visits more tiles");
    }
    if egraph {
        let tiles = curves.iter().map(|c| {
            let cert = simplify_certified(&c.expr, CostModel::IntervalTight, 256);
            let tape = Tape::compile(&cert.optimized, &["x", "y"]);
            certified_plot_2d(&tape, bounds, bounds, depth).total_interval_evals
        });
        row.egraph_tiles = Some(tiles.sum());
    }
    row
}

fn reduction_pct(from: usize, to: usize) -> f64 {
    100.0 * (1.0 - to as f64 / from as f64)
}

/// JSON members shared by the family rows and the totals.
fn members(r: &Row, indent: &str) -> String {
    let mut s = String::new();
    let mut put = |key: &str, value: String| writeln!(s, "{indent}\"{key}\": {value},").unwrap();
    put("naive_ia_evals", r.ia.tiles.to_string());
    put("affine_evals", r.affine.tiles.to_string());
    put("affine_form_evals", r.affine_stats.affine_evals.to_string());
    put("affine_pruned_tiles", r.affine_stats.affine_pruned_tiles.to_string());
    put("naive_ia_boundary_cells", r.ia.boundary_cells.to_string());
    put("affine_boundary_cells", r.affine.boundary_cells.to_string());
    put("verified_zeros", r.zeros.to_string());
    put("curves_with_verified_zeros", r.curves_with_zeros.to_string());
    put("verified_zeros_missed_ia", r.ia.zeros_missed.to_string());
    put("verified_zeros_missed_affine", r.affine.zeros_missed.to_string());
    put("naive_ia_cells_with_verified_zero", r.ia.confirmed_cells.to_string());
    put("affine_cells_with_verified_zero", r.affine.confirmed_cells.to_string());
    put("naive_ia_curves_per_sec", format!("{:.2}", r.curves as f64 / r.ia.seconds));
    put("affine_curves_per_sec", format!("{:.2}", r.curves as f64 / r.affine.seconds));
    s
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.len() > 1 || args.iter().any(|a| a.starts_with('-')) {
        eprintln!("usage: bench_implicit1k [OUTPUT.json]");
        std::process::exit(2);
    }
    let bounds = (-3.0, 3.0);
    let max_depth = 6u32;
    let mut rng = SplitMix64::new(0x5A3B);

    let mut total = Row::default();
    let mut rows = Vec::new();
    for (name, curves) in families(200) {
        let row = run(&curves, bounds, max_depth, name == "correlated_polynomials", &mut rng);
        for (plotter, t) in [("interval", &row.ia), ("affine", &row.affine)] {
            assert_eq!(t.zeros_missed, 0, "{} plotter lost a verified zero in {}", plotter, name);
            assert_eq!(t.near_zeros_missed, 0, "{} plotter lost a parametric zero in {}", plotter, name);
            assert_eq!(t.empty_plots, 0, "{} plotter lost a whole curve in {}", plotter, name);
        }
        total.curves += row.curves;
        total.zeros += row.zeros;
        total.curves_with_zeros += row.curves_with_zeros;
        total.ia.merge(&row.ia);
        total.affine.merge(&row.affine);
        total.affine_stats.affine_evals += row.affine_stats.affine_evals;
        total.affine_stats.affine_pruned_tiles += row.affine_stats.affine_pruned_tiles;
        rows.push((name, row));
    }

    let mut out = String::from("{\n");
    let w = &mut out;
    writeln!(w, "  \"total_curves\": {},", total.curves).unwrap();
    writeln!(w, "  \"max_depth\": {},", max_depth).unwrap();
    writeln!(w, "  \"domain\": [{:.1}, {:.1}],", bounds.0, bounds.1).unwrap();
    writeln!(w, "  \"definitions\": {{").unwrap();
    writeln!(w, "    \"naive_ia_evals\": \"tiles visited by the interval plotter, one interval evaluation each\",").unwrap();
    writeln!(w, "    \"affine_evals\": \"tiles visited by the combined plotter, one interval evaluation each\",").unwrap();
    writeln!(w, "    \"affine_form_evals\": \"additional joint interval and affine evaluations of the combined plotter\",").unwrap();
    writeln!(w, "    \"verified_zeros\": \"zeros bracketed by exactly verified sign changes on {} random lines per curve\"", 2 * LINES).unwrap();
    writeln!(w, "  }},").unwrap();
    let squared = &rows[0].1;
    writeln!(w, "  \"zero_sign_change_missed_ia\": {},", squared.ia.empty_plots).unwrap();
    writeln!(w, "  \"zero_sign_change_missed_affine\": {},", squared.affine.empty_plots).unwrap();
    writeln!(w, "  \"zero_sign_change_false_negatives_ia\": {},", squared.ia.near_zeros_missed).unwrap();
    writeln!(w, "  \"zero_sign_change_false_negatives_affine\": {},", squared.affine.near_zeros_missed).unwrap();
    writeln!(w, "  \"totals\": {{").unwrap();
    w.push_str(&members(&total, "    "));
    writeln!(w, "    \"overall_eval_reduction_pct\": {:.4},", reduction_pct(total.ia.tiles, total.affine.tiles)).unwrap();
    writeln!(w, "    \"overall_boundary_cell_reduction_pct\": {:.4},", reduction_pct(total.ia.boundary_cells, total.affine.boundary_cells)).unwrap();
    writeln!(w, "    \"naive_ia_elapsed_ms\": {:.3},", total.ia.seconds * 1e3).unwrap();
    writeln!(w, "    \"affine_elapsed_ms\": {:.3}", total.affine.seconds * 1e3).unwrap();
    writeln!(w, "  }},").unwrap();

    writeln!(w, "  \"families\": [").unwrap();
    for (i, (name, r)) in rows.iter().enumerate() {
        writeln!(w, "    {{").unwrap();
        writeln!(w, "      \"name\": \"{}\",", name).unwrap();
        writeln!(w, "      \"curves\": {},", r.curves).unwrap();
        writeln!(w, "      \"missed_ia\": {},", r.ia.empty_plots).unwrap();
        writeln!(w, "      \"missed_affine\": {},", r.affine.empty_plots).unwrap();
        w.push_str(&members(r, "      "));
        let egraph = r.egraph_tiles.map_or("null".to_string(), |v| v.to_string());
        writeln!(w, "      \"egraph_ia_evals\": {},", egraph).unwrap();
        writeln!(w, "      \"eval_reduction_pct\": {:.4},", reduction_pct(r.ia.tiles, r.affine.tiles)).unwrap();
        writeln!(w, "      \"boundary_cell_reduction_pct\": {:.4}", reduction_pct(r.ia.boundary_cells, r.affine.boundary_cells)).unwrap();
        writeln!(w, "    }}{}", if i + 1 < rows.len() { "," } else { "" }).unwrap();
    }
    writeln!(w, "  ],").unwrap();

    writeln!(w, "  \"hard_cases\": [").unwrap();
    let hard = hard_cases();
    for (i, case) in hard.iter().enumerate() {
        let tape = Tape::compile(&case.curve.expr, &["x", "y"]);
        let sign_tape = Tape::compile(&case.curve.sign_changing, &["x", "y"]);
        let mut zeros = zero_brackets(&sign_tape, case.bounds, LINES, SAMPLES, &mut rng);
        zeros.extend(case.on_curve.iter().map(|&(x, y)| ZeroBracket::point(x, y)));
        let depth = 7;
        let ia = certified_plot_2d(&tape, case.bounds, case.bounds, depth);
        let (af, stats) = certified_plot_2d_affine_with_stats(&tape, case.bounds, case.bounds, depth);
        let missed = [missed_zeros(&ia, &zeros), missed_zeros(&af, &zeros)];
        assert_eq!(missed, [0, 0], "lost a zero of {}", case.name);
        writeln!(
            w,
            "    {{\"name\": \"{}\", \"expr\": \"{}\", \"max_depth\": {}, \"verified_zeros\": {}, \"missed_ia\": {}, \"missed_affine\": {}, \"naive_ia_evals\": {}, \"affine_evals\": {}, \"affine_form_evals\": {}, \"naive_ia_boundary_cells\": {}, \"affine_boundary_cells\": {}}}{}",
            case.name, case.curve.expr, depth, zeros.len(), missed[0], missed[1],
            ia.total_interval_evals, af.total_interval_evals, stats.affine_evals,
            ia.active_boundary_cells, af.active_boundary_cells,
            if i + 1 < hard.len() { "," } else { "" }
        )
        .unwrap();
    }
    writeln!(w, "  ]").unwrap();
    writeln!(w, "}}").unwrap();

    if let Some(path) = args.first() {
        std::fs::write(path, &out).expect("write implicit1k json");
    } else {
        print!("{}", out);
    }
}
