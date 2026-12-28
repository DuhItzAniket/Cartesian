//! Plots are checked against points that are known, by exact arithmetic, to lie on the curve.

use abscissa::{SplitMix64, Tape, parse_expr};
use ordinate::implicit_suite::{ZeroBracket, confirmed_cells, families, hard_cases, missed_zeros, zero_brackets};
use ordinate::{CellClass, Enclosure, certified_plot_2d, certified_plot_2d_affine, visit_plot_2d};

const LINES: usize = 10;
const SAMPLES: usize = 97;

#[test]
fn no_verified_zero_is_lost_on_the_random_families() {
    let per_family = if cfg!(debug_assertions) { 12 } else { 60 };
    let mut rng = SplitMix64::new(0xF00D);
    let bounds = (-3.0, 3.0);
    for (name, curves) in families(per_family) {
        let mut checked = 0;
        for curve in &curves {
            let tape = Tape::compile(&curve.expr, &["x", "y"]);
            let sign_tape = Tape::compile(&curve.sign_changing, &["x", "y"]);
            let zeros = zero_brackets(&sign_tape, bounds, LINES, SAMPLES, &mut rng);
            checked += zeros.len();
            let ia = certified_plot_2d(&tape, bounds, bounds, 6);
            let af = certified_plot_2d_affine(&tape, bounds, bounds, 6);
            assert_eq!(missed_zeros(&ia, &zeros), 0, "interval plot of {}", curve.expr);
            assert_eq!(missed_zeros(&af, &zeros), 0, "affine plot of {}", curve.expr);

            // The affine enclosure never prunes less: its undecided tiles are among those of the
            // interval plotter.
            assert!(af.total_interval_evals <= ia.total_interval_evals, "{}", curve.expr);
            let active = |p: &ordinate::CertifiedPlotResult| -> Vec<(u64, u64)> {
                let cells = p.cells.iter().filter(|c| c.class == CellClass::ActiveBoundary);
                let mut v: Vec<_> = cells.map(|c| (c.x0.to_bits(), c.y0.to_bits())).collect();
                v.sort_unstable();
                v
            };
            let ia_cells = active(&ia);
            assert!(active(&af).iter().all(|c| ia_cells.binary_search(c).is_ok()), "{}", curve.expr);
        }
        assert!(checked >= 10 * per_family, "only {} zeros found in {}", checked, name);
    }
}

#[test]
fn no_known_zero_is_lost_on_the_hard_cases() {
    let mut rng = SplitMix64::new(0xCAFE);
    let depth = if cfg!(debug_assertions) { 6 } else { 8 };
    for case in hard_cases() {
        let tape = Tape::compile(&case.curve.expr, &["x", "y"]);
        let sign_tape = Tape::compile(&case.curve.sign_changing, &["x", "y"]);
        let mut zeros = zero_brackets(&sign_tape, case.bounds, LINES, SAMPLES, &mut rng);
        zeros.extend(case.on_curve.iter().map(|&(x, y)| ZeroBracket::point(x, y)));
        for d in [3, depth] {
            let ia = certified_plot_2d(&tape, case.bounds, case.bounds, d);
            let af = certified_plot_2d_affine(&tape, case.bounds, case.bounds, d);
            assert_eq!(missed_zeros(&ia, &zeros), 0, "interval plot of {}", case.name);
            assert_eq!(missed_zeros(&af, &zeros), 0, "affine plot of {}", case.name);
        }
    }
}

#[test]
fn a_single_lost_tile_is_detected() {
    // Relabel, one at a time, the undecided tiles that contain a verified zero.
    let bounds = (-4.0, 4.0);
    let tape = Tape::compile(&parse_expr("(x^2 + y^2 - 9)^2").unwrap(), &["x", "y"]);
    let sign_tape = Tape::compile(&parse_expr("x^2 + y^2 - 9").unwrap(), &["x", "y"]);
    let zeros = zero_brackets(&sign_tape, bounds, 200, 11, &mut SplitMix64::new(9));
    let plot = certified_plot_2d_affine(&tape, bounds, bounds, 5);
    let confirmed = confirmed_cells(&plot, &zeros);
    assert!(confirmed * 10 > plot.active_boundary_cells * 6, "{} of {}", confirmed, plot.active_boundary_cells);
    let mut detected = 0;
    for i in 0..plot.cells.len() {
        if plot.cells[i].class == CellClass::ActiveBoundary {
            let mut broken = plot.clone();
            broken.cells[i].class = CellClass::ProvedPositive;
            detected += (missed_zeros(&broken, &zeros) > 0) as usize;
        }
    }
    assert!(detected >= confirmed, "{} of {} faults detected", detected, confirmed);
}

/// Where a function is defined nowhere, nothing is left undecided, and no point of the curve is lost.
#[test]
fn tiles_outside_the_natural_domain_are_no_part_of_the_curve() {
    let bounds = (-4.0, 4.0);
    // The curve as a function of x, and where it is defined.
    type Known = (&'static str, fn(f64) -> f64, fn(f64) -> bool);
    let curves: [Known; 5] = [
        ("y - ln(x)", f64::ln, |x| x > 0.0),
        ("y - sqrt(x)", f64::sqrt, |x| x >= 0.0),
        ("y - x^0.5", f64::sqrt, |x| x >= 0.0),
        ("y - ln(x - 1)", |x| (x - 1.0).ln(), |x| x > 1.0),
        ("y - sqrt(4 - x^2)", |x| (4.0 - x * x).sqrt(), |x| x.abs() <= 2.0),
    ];
    for (text, f, inside) in curves {
        let tape = Tape::compile(&parse_expr(text).unwrap(), &["x", "y"]);
        for plot in [certified_plot_2d(&tape, bounds, bounds, 8), certified_plot_2d_affine(&tape, bounds, bounds, 8)] {
            let undefined = plot.cells.iter().filter(|c| c.class == CellClass::ProvedUndefined).count();
            assert!(undefined > 0, "{}", text);
            assert_eq!(plot.proved_pruned_tiles + plot.active_boundary_cells, plot.cells.len());
            assert!(plot.active_boundary_cells < 3000, "{} cells of {}", plot.active_boundary_cells, text);
            for i in 0..4000 {
                let x = -4.0 + 8.0 * (i as f64 + 0.37) / 4000.0;
                let y = f(x);
                let at = |c: &&ordinate::QuadCell| c.x0 <= x && x <= c.x1 && c.y0 <= y && y <= c.y1;
                if inside(x) {
                    // The point lies on the curve up to rounding, so it can lie in a neighbour of the right cell.
                    let near = |c: &ordinate::QuadCell| {
                        let e = 1e-9;
                        c.x0 <= x && x <= c.x1 && c.y0 - e <= y && y <= c.y1 + e && c.class == CellClass::ActiveBoundary
                    };
                    assert!(y.abs() > 4.0 || plot.cells.iter().any(near), "{} at {}", text, x);
                    assert!(!plot.cells.iter().filter(at).any(|c| c.class == CellClass::ProvedUndefined));
                }
            }
        }
    }
}

/// An undecided tile says whether a pole or the border of the domain may lie in it.
#[test]
fn poles_are_told_apart_from_the_curve() {
    let bounds = (-4.1, 4.0);
    let tape = Tape::compile(&parse_expr("y - 1/x").unwrap(), &["x", "y"]);
    let plot = certified_plot_2d(&tape, bounds, bounds, 8);
    for c in plot.cells.iter().filter(|c| c.class == CellClass::ActiveBoundary) {
        assert_eq!(c.defined, !(c.x0 <= 0.0 && c.x1 >= 0.0));
    }
    assert!(plot.cells.iter().any(|c| !c.defined && c.class == CellClass::ActiveBoundary));
}

#[test]
fn a_plot_can_be_given_up() {
    let tape = Tape::compile(&parse_expr("x^2 + y^2 - 9").unwrap(), &["x", "y"]);
    let run = |limit: usize| {
        let (mut asked, mut seen) = (0, 0);
        let mut go_on = || {
            asked += 1;
            asked <= limit
        };
        let bounds = (-4.0, 4.0);
        let work = visit_plot_2d(&tape, bounds, bounds, 7, Enclosure::Interval, &mut go_on, &mut |_| seen += 1);
        (work, asked, seen)
    };
    let (work, asked, all) = run(usize::MAX);
    assert_eq!(work.unwrap().interval_evals, asked);
    let (work, asked, seen) = run(100);
    assert_eq!((work, asked), (None, 101));
    assert!(seen < all);
}
