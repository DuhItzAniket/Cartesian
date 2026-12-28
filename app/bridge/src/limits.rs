//! Limits that are checked before an engine is called.

use crate::{Error, ErrorKind, View};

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
        if !(lo.is_finite() && hi.is_finite() && lo < hi && (hi - lo).is_finite()) {
            return Err(Error::new(ErrorKind::View, "The view is not a rectangle."));
        }
        let largest = lo.abs().max(hi.abs());
        let spacing = largest.next_up() - largest;
        // Cells at least 1024 floating-point numbers wide lie on a regular grid for the drawing.
        if (hi - lo) / 2f64.powi(depth as i32) < 1024.0 * spacing {
            return Err(Error::new(
                ErrorKind::View,
                "The view is too small for double precision.",
            ));
        }
    }
    Ok(())
}
