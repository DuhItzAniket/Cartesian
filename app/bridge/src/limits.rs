//! Limits that are checked before an engine is called.

use cartesian_shapes::Grid;

use crate::{Error, ErrorKind, Section, View};

/// Longest equation in characters. The reader of the engine has a limit of its own, which is wider;
/// this one bounds the time of a plot. The reader also limits the nesting to
/// [`abscissa::notation::MAX_DEPTH`] levels, before the stack is exhausted.
pub const MAX_EQUATION_LENGTH: usize = 1000;
pub const MIN_DEPTH: u32 = 1;
/// At most 4^12 cells, about 17 million, so that every request ends. The bound is weak: the slowest
/// equation found so far took about 50 seconds at depth 11 on a computer. A plot can be stopped.
pub const MAX_DEPTH: u32 = 12;
/// Most cells per side in the sign test.
pub const MAX_SIGN_TEST: u32 = 1024;

/// Memory that a surface or a polytope may take if the request names no limit. There is no fixed limit on
/// their size: the page can allow more.
pub const DEFAULT_MEMORY: u64 = 1 << 30;

pub(crate) fn check_length(equation: &str) -> Result<(), Error> {
    if equation.trim().is_empty() {
        return Err(Error::new(ErrorKind::Empty, "Type an equation in x and y."));
    }
    if equation.chars().count() > MAX_EQUATION_LENGTH {
        let message = format!("The equation is longer than {MAX_EQUATION_LENGTH} characters.");
        return Err(Error::new(ErrorKind::TooLong, message));
    }
    Ok(())
}

pub(crate) fn check_view(view: &View, depth: u32) -> Result<(), Error> {
    if !(MIN_DEPTH..=MAX_DEPTH).contains(&depth) {
        let message = format!("The depth must be between {MIN_DEPTH} and {MAX_DEPTH}.");
        return Err(Error::new(ErrorKind::Depth, message));
    }
    for (lo, hi) in [(view.x_min, view.x_max), (view.y_min, view.y_max)] {
        if !is_range(lo, hi) {
            return Err(Error::new(ErrorKind::View, "The view is not a rectangle."));
        }
        if !is_fine_enough(lo, hi, 2f64.powi(depth as i32)) {
            return Err(Error::new(
                ErrorKind::View,
                "The view is too small for double precision.",
            ));
        }
    }
    Ok(())
}

fn is_range(lo: f64, hi: f64) -> bool {
    lo.is_finite() && hi.is_finite() && lo < hi && (hi - lo).is_finite()
}

/// Cells at least 1024 floating-point numbers wide lie on a regular grid for the drawing.
fn is_fine_enough(lo: f64, hi: f64, cells: f64) -> bool {
    let largest = lo.abs().max(hi.abs());
    let spacing = largest.next_up() - largest;
    (hi - lo) / cells >= 1024.0 * spacing
}

/// The two directions must span a plane.
pub(crate) fn check_section(section: &Section) -> Result<(), Error> {
    let Section { origin, u, v } = section;
    let dot = |a: &[f64; 3], b: &[f64; 3]| a.iter().zip(b).map(|(x, y)| x * y).sum::<f64>();
    let (uu, vv, uv) = (dot(u, u), dot(v, v), dot(u, v));
    let spread = uu * vv - uv * uv;
    let good =
        origin.iter().all(|x| x.is_finite()) && spread.is_finite() && spread > 1e-6 * uu * vv;
    if good && uu > 0.0 && vv > 0.0 {
        return Ok(());
    }
    Err(Error::new(ErrorKind::View, "The section has no plane."))
}

pub(crate) fn check_box(grid: &Grid) -> Result<(), Error> {
    for ((lo, hi), cells) in grid.low.into_iter().zip(grid.high).zip(grid.cells) {
        if !is_range(lo, hi) {
            return Err(Error::new(ErrorKind::View, "The box has no inside."));
        }
        if cells < 2 {
            let message = "The grid needs at least two cells per axis.";
            return Err(Error::new(ErrorKind::Depth, message));
        }
        if !is_fine_enough(lo, hi, f64::from(cells)) {
            return Err(Error::new(
                ErrorKind::View,
                "The box is too small for double precision.",
            ));
        }
    }
    Ok(())
}
