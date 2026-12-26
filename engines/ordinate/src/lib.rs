//! # Ordinate — Axis 2 of Project Cartesian
//!
//! 1. **Certified 2D Interval Quadtree Plotter** (Jeff Tupper + Matt Keeter Fidget):
//!    Provably classifies every tile as `ProvedEmpty`, `ProvedFilled`, or `Boundary`
//!    with dynamic trace-driven spatial tape pruning as tiles subdivide!
//! 2. **Bidirectional Differentiable Direct Manipulation**:
//!    Given an expression `F(x, y, θ_0, ..., θ_{k-1}) = 0` and dragged target points
//!    `(x_i, y_i)`, computes exact parameter Jacobians via `Abscissa`'s dual-number tape
//!    and solves a damped Levenberg-Marquardt system to live-update parameters `θ`!

pub mod complex_plot;
pub mod exact;

pub use complex_plot::{
    ComplexDomainPlot, ComplexPixel, SingularityCandidate, SingularityKind, complex_domain_plot,
};

use abscissa::{AffineForm, Interval, Tape};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CellClass {
    /// Interval arithmetic proved 0 ∉ F(X, Y) (strictly > 0).
    ProvedPositive,
    /// Interval arithmetic proved 0 ∉ F(X, Y) (strictly < 0).
    ProvedNegative,
    /// Leaf cell containing 0 ∈ F(X, Y): curve / zero-set may pass here.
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
    pub total_interval_evals: usize,
}

/// Certified 2D implicit zero-set subdivision over `[x_min, x_max] x [y_min, y_max]`.
pub fn certified_plot_2d(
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
        let (iv, trace) = tape.eval_interval(&[Interval::new(x0, x1), Interval::new(y0, y1)]);
        if iv.strictly_positive() {
            out.proved_pruned_tiles += 1;
            out.cells.push(QuadCell {
                x0,
                x1,
                y0,
                y1,
                depth,
                class: CellClass::ProvedPositive,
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
                specialized_tape_len: tape.instrs.len(),
            });
            return;
        }

        // Spatial tape specialization before subdividing!
        let sub_tape = tape.specialize_for_trace(&trace);
        let xm = 0.5 * (x0 + x1);
        let ym = 0.5 * (y0 + y1);
        recurse(&sub_tape, x0, xm, y0, ym, depth + 1, max_depth, out);
        recurse(&sub_tape, xm, x1, y0, ym, depth + 1, max_depth, out);
        recurse(&sub_tape, x0, xm, ym, y1, depth + 1, max_depth, out);
        recurse(&sub_tape, xm, x1, ym, y1, depth + 1, max_depth, out);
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

/// Certified 2D implicit zero-set subdivision using Affine Arithmetic (`Tape::eval_affine`).
/// Eliminates the interval wrapping effect on correlated implicit curves, pruning strictly
/// more tiles at shallow quadtree depths than naive Interval Arithmetic.
pub fn certified_plot_2d_affine(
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

    fn recurse_af(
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
        let ax = AffineForm::from_interval(Interval::new(x0, x1), 1);
        let ay = AffineForm::from_interval(Interval::new(y0, y1), 2);
        let iv = tape.eval_affine(&[ax, ay]).to_interval();

        if iv.strictly_positive() {
            out.proved_pruned_tiles += 1;
            out.cells.push(QuadCell {
                x0,
                x1,
                y0,
                y1,
                depth,
                class: CellClass::ProvedPositive,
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
                specialized_tape_len: tape.instrs.len(),
            });
            return;
        }

        let xm = 0.5 * (x0 + x1);
        let ym = 0.5 * (y0 + y1);
        recurse_af(tape, x0, xm, y0, ym, depth + 1, max_depth, out);
        recurse_af(tape, xm, x1, y0, ym, depth + 1, max_depth, out);
        recurse_af(tape, x0, xm, ym, y1, depth + 1, max_depth, out);
        recurse_af(tape, xm, x1, ym, y1, depth + 1, max_depth, out);
    }

    recurse_af(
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

/// Result of bidirectional differentiable direct manipulation (solving parameter updates θ).
#[derive(Debug, Clone)]
pub struct DirectManipResult {
    pub params: Vec<f64>,
    pub residual_norm_sq: f64,
    pub iterations: usize,
}

/// Solve a linear system `A x = b` via Gaussian elimination with partial pivoting.
fn solve_linear_system(mut a: Vec<Vec<f64>>, mut b: Vec<f64>) -> Option<Vec<f64>> {
    let n = b.len();
    for col in 0..n {
        let mut pivot = col;
        let mut max_val = a[col][col].abs();
        for row in (col + 1)..n {
            if a[row][col].abs() > max_val {
                max_val = a[row][col].abs();
                pivot = row;
            }
        }
        if max_val < 1e-14 {
            return None;
        }
        a.swap(col, pivot);
        b.swap(col, pivot);

        let diag = a[col][col];
        for row in (col + 1)..n {
            let factor = a[row][col] / diag;
            b[row] -= factor * b[col];
            for k in col..n {
                a[row][k] -= factor * a[col][k];
            }
        }
    }
    let mut x = vec![0.0; n];
    for i in (0..n).rev() {
        let mut sum = b[i];
        for j in (i + 1)..n {
            sum -= a[i][j] * x[j];
        }
        x[i] = sum / a[i][i];
    }
    Some(x)
}

/// Bidirectional Differentiable Direct Manipulation:
/// Given a tape `F(x, y, p_0, ..., p_{k-1})` (where indices 0, 1 are `x, y` and `2..` are tunable params),
/// a set of dragged/pinned target points `(x_i, y_i)`, initial parameter values, and an optional lock mask
/// (`locked[j] == true` prevents parameter `j` from changing), runs damped Levenberg-Marquardt using
/// exact forward autodiff Jacobians from `Abscissa`.
pub fn solve_direct_manipulation(
    tape: &Tape,
    target_points: &[(f64, f64)],
    initial_params: &[f64],
    locked: &[bool],
    max_iters: usize,
) -> DirectManipResult {
    let k = initial_params.len();
    let mut params = initial_params.to_vec();
    let mut lambda = 1e-3;

    let eval_loss = |p: &[f64]| -> f64 {
        let mut sum = 0.0;
        let mut input = Vec::with_capacity(2 + k);
        for &(x, y) in target_points {
            input.clear();
            input.push(x);
            input.push(y);
            input.extend_from_slice(p);
            let r = tape.eval_scalar(&input);
            sum += r * r;
        }
        sum
    };

    let mut cur_loss = eval_loss(&params);
    let mut iters = 0;

    let free_indices: Vec<usize> = (0..k).filter(|&j| !locked.get(j).copied().unwrap_or(false)).collect();
    let m = free_indices.len();
    if m == 0 {
        return DirectManipResult {
            params,
            residual_norm_sq: cur_loss,
            iterations: 0,
        };
    }

    for iter in 0..max_iters {
        iters = iter + 1;
        if cur_loss < 1e-18 {
            break;
        }
        let mut jtj = vec![vec![0.0; m]; m];
        let mut jtr = vec![0.0; m];
        let mut input = Vec::with_capacity(2 + k);

        for &(x, y) in target_points {
            input.clear();
            input.push(x);
            input.push(y);
            input.extend_from_slice(&params);

            let mut r = 0.0;
            let mut row_j = vec![0.0; m];
            for (slot, &param_idx) in free_indices.iter().enumerate() {
                let d = tape.eval_dual(&input, 2 + param_idx);
                r = d.val;
                row_j[slot] = d.der;
            }
            for a in 0..m {
                jtr[a] -= row_j[a] * r;
                for b in 0..m {
                    jtj[a][b] += row_j[a] * row_j[b];
                }
            }
        }

        for a in 0..m {
            jtj[a][a] += lambda * (1.0 + jtj[a][a]);
        }

        if let Some(delta) = solve_linear_system(jtj, jtr) {
            let mut candidate = params.clone();
            for (slot, &param_idx) in free_indices.iter().enumerate() {
                candidate[param_idx] += delta[slot];
            }
            let cand_loss = eval_loss(&candidate);
            if cand_loss < cur_loss {
                params = candidate;
                cur_loss = cand_loss;
                lambda = (lambda * 0.3).max(1e-10);
            } else {
                lambda = (lambda * 5.0).min(1e6);
            }
        } else {
            lambda = (lambda * 10.0).min(1e6);
        }
    }

    DirectManipResult {
        params,
        residual_norm_sq: cur_loss,
        iterations: iters,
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
