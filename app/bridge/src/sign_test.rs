//! The method with which the first page compares: test the sign at the points of a regular grid and mark
//! a cell if both signs occur at its corners. It misses curves that the function only touches, and it
//! marks poles. Its result carries no guarantee; the page labels it "Sign test".

use abscissa::Tape;

use crate::{Cell, View};

#[derive(Debug, Clone, PartialEq)]
pub struct SignTest {
    /// Cells per side.
    pub cells: u32,
    pub points: u32,
    /// Points at which the computed value is not a number.
    pub undefined: u32,
    pub changes: Vec<Cell>,
}

pub(crate) fn run(tape: &Tape, view: &View, cells: u32) -> SignTest {
    let n = cells as usize;
    let at = |lo: f64, hi: f64, i: usize| lo + (hi - lo) * i as f64 / n as f64;
    let mut undefined = 0;
    let mut row = |j: usize| -> Vec<f64> {
        let y = at(view.y_min, view.y_max, j);
        let values: Vec<f64> = (0..=n)
            .map(|i| tape.eval_scalar(&[at(view.x_min, view.x_max, i), y]))
            .collect();
        undefined += values.iter().filter(|v| v.is_nan()).count() as u32;
        values
    };
    let mut changes = Vec::new();
    let mut below = row(0);
    for j in 0..n {
        let above = row(j + 1);
        for i in 0..n {
            let corners = [below[i], below[i + 1], above[i], above[i + 1]];
            if corners.iter().any(|v| *v > 0.0) && corners.iter().any(|v| *v < 0.0) {
                changes.push((i as u16, j as u16));
            }
        }
        below = above;
    }
    SignTest {
        cells,
        points: (cells + 1) * (cells + 1),
        undefined,
        changes,
    }
}
