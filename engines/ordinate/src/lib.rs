//! # Ordinate — Axis 2 of Project Cartesian
//!
//! 1. **Implicit-curve plotter.** [`certified_plot_2d`] subdivides a rectangle and labels a tile
//!    `ProvedPositive` or `ProvedNegative` only if an outward-rounded interval enclosure of the
//!    function excludes zero on it. [`certified_plot_2d_affine`] adds affine arithmetic for the
//!    tiles that intervals alone cannot decide. The label holds under the assumptions stated in
//!    `abscissa::tape`: IEEE 754 rounding, and a bound on the error of the library functions that
//!    was sampled and not proved.
//! 2. **Direct manipulation.** [`solve_direct_manipulation`] and
//!    [`direct_manipulation::solve_constrained`] adjust curve parameters so that the curve passes
//!    through dragged points, with exact forward-mode Jacobians, bounds, locks and priors.
//! 3. **Complex functions.** [`complex_domain_plot`] produces domain-colouring data and locates
//!    zeros and poles; see `complex_plot` for which of its results are proved.
//! 4. **Reference arithmetic.** [`exact`] provides the multiple-precision evaluation against which
//!    the enclosures are tested, and [`implicit_suite`] the curves and zero samples against which
//!    the plotter is tested.

pub mod complex_plot;
pub mod direct_manipulation;
pub mod exact;
pub mod implicit_suite;

pub use complex_plot::{
    ComplexCell, ComplexDomainPlot, ComplexPixel, SingularityCandidate, SingularityKind,
    SingularityMap, complex_domain_plot, locate_singularities,
};
pub use direct_manipulation::{
    Prior, SolverError, SolverOptions, SolverReport, Termination, bind_parameters, solve_constrained,
};

use abscissa::{Interval, Tape};

/// Label of a closed tile. The proved labels speak about every real point of the tile at which the
/// function is defined, and are vacuous if there is none.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CellClass {
    /// The function is positive wherever it is defined on the tile.
    ProvedPositive,
    /// The function is negative wherever it is defined on the tile.
    ProvedNegative,
    /// Undecided tile at the maximum depth: a zero may or may not lie in it.
    ActiveBoundary,
}

#[derive(Debug, Clone, Copy)]
pub struct QuadCell {
    pub x0: f64,
    pub x1: f64,
    pub y0: f64,
    pub y1: f64,
    pub depth: u32,
    pub class: CellClass,
    pub specialized_tape_len: usize,
}

#[derive(Debug, Clone)]
pub struct CertifiedPlotResult {
    pub cells: Vec<QuadCell>,
    pub proved_pruned_tiles: usize,
    pub active_boundary_cells: usize,
    /// Number of tiles visited. Each visit costs one interval evaluation; the affine plotter
    /// reports its additional evaluations in [`AffinePlotStats`].
    pub total_interval_evals: usize,
}

/// Work done by [`certified_plot_2d_affine`] beyond one interval evaluation per visited tile.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct AffinePlotStats {
    /// Joint interval and affine evaluations, one for each tile that the interval left undecided.
    pub affine_evals: usize,
    /// Tiles decided by those evaluations.
    pub affine_pruned_tiles: usize,
}

struct Tile {
    x: (f64, f64),
    y: (f64, f64),
    depth: u32,
}

/// Subdivision shared by both plotters. `refine` is asked for a second enclosure of an undecided
/// tile; it cannot influence the subdivision in any other way.
fn subdivide(
    tape: &Tape,
    tile: Tile,
    max_depth: u32,
    refine: &mut dyn FnMut(&Tape, &[Interval; 2]) -> Interval,
    out: &mut CertifiedPlotResult,
) {
    out.total_interval_evals += 1;
    let boxx = [Interval::new(tile.x.0, tile.x.1), Interval::new(tile.y.0, tile.y.1)];
    let (mut range, trace) = tape.eval_interval(&boxx);
    if range.contains_zero() {
        range = refine(tape, &boxx);
    }
    let class = if range.strictly_positive() {
        CellClass::ProvedPositive
    } else if range.strictly_negative() {
        CellClass::ProvedNegative
    } else {
        CellClass::ActiveBoundary
    };
    if class == CellClass::ActiveBoundary && tile.depth < max_depth {
        let sub = tape.specialize_for_trace(&trace);
        let (xm, ym) = (0.5 * (tile.x.0 + tile.x.1), 0.5 * (tile.y.0 + tile.y.1));
        for y in [(tile.y.0, ym), (ym, tile.y.1)] {
            for x in [(tile.x.0, xm), (xm, tile.x.1)] {
                subdivide(&sub, Tile { x, y, depth: tile.depth + 1 }, max_depth, refine, out);
            }
        }
        return;
    }
    if class == CellClass::ActiveBoundary {
        out.active_boundary_cells += 1;
    } else {
        out.proved_pruned_tiles += 1;
    }
    out.cells.push(QuadCell {
        x0: tile.x.0,
        x1: tile.x.1,
        y0: tile.y.0,
        y1: tile.y.1,
        depth: tile.depth,
        class,
        specialized_tape_len: tape.instrs.len(),
    });
}

fn plot(
    tape: &Tape,
    x: (f64, f64),
    y: (f64, f64),
    max_depth: u32,
    refine: &mut dyn FnMut(&Tape, &[Interval; 2]) -> Interval,
) -> CertifiedPlotResult {
    let mut result = CertifiedPlotResult {
        cells: Vec::new(),
        proved_pruned_tiles: 0,
        active_boundary_cells: 0,
        total_interval_evals: 0,
    };
    subdivide(tape, Tile { x, y, depth: 0 }, max_depth, refine, &mut result);
    result
}

/// Subdivision of `[x_min, x_max] x [y_min, y_max]` for the zero set of `tape`, by interval
/// arithmetic. The cells cover the rectangle, and every zero in it lies in an `ActiveBoundary` cell.
pub fn certified_plot_2d(
    tape: &Tape,
    x_bounds: (f64, f64),
    y_bounds: (f64, f64),
    max_depth: u32,
) -> CertifiedPlotResult {
    // An undecided interval enclosure contains zero, and so does the whole line.
    plot(tape, x_bounds, y_bounds, max_depth, &mut |_, _| Interval::entire())
}

/// As [`certified_plot_2d`], with a joint interval and affine enclosure for every tile that the
/// interval enclosure leaves undecided.
///
/// Every tile pruned by [`certified_plot_2d`] is pruned here too, at the same or a smaller depth,
/// because the interval test comes first and both plotters specialise the tape with the same
/// trace. An undecided tile costs an affine evaluation in addition to the interval evaluation, so
/// fewer tiles do not imply less time.
pub fn certified_plot_2d_affine(
    tape: &Tape,
    x_bounds: (f64, f64),
    y_bounds: (f64, f64),
    max_depth: u32,
) -> CertifiedPlotResult {
    certified_plot_2d_affine_with_stats(tape, x_bounds, y_bounds, max_depth).0
}

/// [`certified_plot_2d_affine`] together with the number of affine evaluations.
pub fn certified_plot_2d_affine_with_stats(
    tape: &Tape,
    x_bounds: (f64, f64),
    y_bounds: (f64, f64),
    max_depth: u32,
) -> (CertifiedPlotResult, AffinePlotStats) {
    let mut stats = AffinePlotStats::default();
    let result = plot(tape, x_bounds, y_bounds, max_depth, &mut |sub, boxx| {
        let range = sub.eval_hybrid(boxx).range;
        stats.affine_evals += 1;
        stats.affine_pruned_tiles += !range.contains_zero() as usize;
        range
    });
    (result, stats)
}

/// Result of [`solve_direct_manipulation`].
#[derive(Debug, Clone)]
pub struct DirectManipResult {
    pub params: Vec<f64>,
    pub residual_norm_sq: f64,
    pub iterations: usize,
}

/// Adjust the parameters of `F(x, y, p_0, ..., p_{k-1}) = 0` so that the curve passes through
/// `target_points`, in the least-squares sense. `locked[j] == true` keeps parameter `j` fixed.
///
/// This is [`solve_constrained`] without bounds or priors. If the residual is not finite at the
/// starting point, the parameters are returned unchanged after zero iterations.
///
/// # Panics
///
/// Panics if `locked` is neither empty nor of the same length as `initial_params`, or if the tape
/// does not have `k + 2` inputs.
pub fn solve_direct_manipulation(
    tape: &Tape,
    target_points: &[(f64, f64)],
    initial_params: &[f64],
    locked: &[bool],
    max_iters: usize,
) -> DirectManipResult {
    let opts = SolverOptions { locked: locked.to_vec(), max_iters, ..Default::default() };
    match solve_constrained(tape, target_points, initial_params, &opts) {
        Ok(s) => DirectManipResult {
            params: s.params,
            residual_norm_sq: s.residual_norm_sq,
            iterations: s.iterations,
        },
        Err(SolverError::NonFiniteStart) => DirectManipResult {
            params: initial_params.to_vec(),
            residual_norm_sq: f64::NAN,
            iterations: 0,
        },
        Err(e) => panic!("{}", e),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use abscissa::parse_implicit;

    #[test]
    fn certified_quadtree_finds_zero_sign_change_circle() {
        let expr = parse_implicit("(x^2 + y^2 - 9)^2 = 0").unwrap();
        let tape = Tape::compile(&expr, &["x", "y"]);
        let plot = certified_plot_2d(&tape, (-4.0, 4.0), (-4.0, 4.0), 5);
        assert!(plot.active_boundary_cells > 0);
        assert!(plot.proved_pruned_tiles > 0);
        // Every active boundary cell must lie near radius 3
        for cell in plot.cells.iter().filter(|c| c.class == CellClass::ActiveBoundary) {
            let cx = 0.5 * (cell.x0 + cell.x1);
            let cy = 0.5 * (cell.y0 + cell.y1);
            let r = (cx * cx + cy * cy).sqrt();
            assert!((r - 3.0).abs() < 0.6, "unexpected active cell at r={}", r);
        }
    }

    #[test]
    fn direct_manipulation_recovers_curve_parameters_from_dragged_points() {
        // Implicit curve: y - (a * x^2 + b * x + c) = 0
        // Suppose user drags curve to pass through (0, 2), (1, 6), (-1, 4) -> true params: a=3, b=1, c=2
        let expr = parse_implicit("y = a * x^2 + b * x + c").unwrap();
        let tape = Tape::compile(&expr, &["x", "y", "a", "b", "c"]);
        let targets = vec![(0.0, 2.0), (1.0, 6.0), (-1.0, 4.0)];
        let res = solve_direct_manipulation(&tape, &targets, &[1.0, 0.0, 0.0], &[false, false, false], 30);
        assert!(res.residual_norm_sq < 1e-16, "residual too high: {}", res.residual_norm_sq);
        assert!((res.params[0] - 3.0).abs() < 1e-7);
        assert!((res.params[1] - 1.0).abs() < 1e-7);
        assert!((res.params[2] - 2.0).abs() < 1e-7);
    }

    #[test]
    fn certified_affine_quadtree_reduces_evals_on_correlated_curve() {
        // Correlated quadratic: x*(1 - x) + y*(1 - y) - 0.35 = 0 on [-1.5, 2.5]^2
        let expr = parse_implicit("x * (1 - x) + y * (1 - y) - 0.35 = 0").unwrap();
        let tape = Tape::compile(&expr, &["x", "y"]);
        let ia_plot = certified_plot_2d(&tape, (-1.5, 2.5), (-1.5, 2.5), 6);
        let af_plot = certified_plot_2d_affine(&tape, (-1.5, 2.5), (-1.5, 2.5), 6);
        assert!(af_plot.active_boundary_cells > 0);
        assert!(
            af_plot.total_interval_evals < ia_plot.total_interval_evals,
            "Expected affine quadtree evals ({}) < naive IA evals ({})",
            af_plot.total_interval_evals,
            ia_plot.total_interval_evals
        );
        assert!(
            af_plot.active_boundary_cells < ia_plot.active_boundary_cells,
            "Expected affine active boundary cells ({}) < naive IA ({})",
            af_plot.active_boundary_cells,
            ia_plot.active_boundary_cells
        );
    }
}
