//! Plots are checked against points that are known, by exact arithmetic, to lie on the curve.

use abscissa::{SplitMix64, Tape, parse_expr};
use ordinate::implicit_suite::{ZeroBracket, confirmed_cells, families, hard_cases, missed_zeros, zero_brackets};
use ordinate::{CellClass, certified_plot_2d, certified_plot_2d_affine};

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
