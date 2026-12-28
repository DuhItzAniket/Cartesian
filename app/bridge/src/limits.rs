//! Limits that are checked before an engine is called.

use crate::{Error, ErrorKind, View};

/// Longest equation in characters. It also bounds the length of sums and products, whose expression
/// trees are as deep as they have terms.
pub const MAX_EQUATION_LENGTH: usize = 1000;
/// Deepest nesting of brackets, signs and powers, as counted by [`nesting`].
pub const MAX_NESTING: usize = 64;
pub const MIN_DEPTH: u32 = 1;
/// At most 4^10 cells, about one million, so that every request ends. The bound is weak: the slowest
/// equation found so far took about 20 seconds on a computer.
pub const MAX_DEPTH: u32 = 10;

/// Upper bound of the recursion depth of the reader: open brackets, plus signs and powers that are
/// waiting for their right side.
///
/// A sign or a power recurses once in the reader without a bracket, so `----x` and `x^x^x^x` count
/// as nested. An operator that ends the operand (`+ - * / , =`) sets the count of its bracket back.
pub fn nesting(equation: &str) -> usize {
    let mut levels = vec![0usize];
    let mut open = 0;
    let mut deepest = 0;
    let mut operand_before = false;
    let mut previous = [' '; 2];
    for c in equation.chars().filter(|c| !c.is_whitespace()) {
        // The sign in `1e-3` belongs to the number and ends nothing.
        let in_number = matches!(previous, [p, 'e' | 'E'] if p.is_ascii_digit() || p == '.');
        previous = [previous[1], c];
        if in_number && matches!(c, '+' | '-') {
            continue;
        }
        let level = levels
            .last_mut()
            .expect("the outermost level is never closed");
        match c {
            '(' | '[' | '{' => {
                levels.push(0);
                open += 1;
                operand_before = false;
            }
            ')' | ']' | '}' => {
                if levels.len() > 1 {
                    open -= 1 + levels.pop().unwrap_or(0);
                }
                operand_before = true;
            }
            '^' => {
                *level += 1;
                open += 1;
                operand_before = false;
            }
            '+' | '-' if !operand_before => {
                *level += 1;
                open += 1;
            }
            '+' | '-' | '*' | '/' | ',' | '=' => {
                open -= *level;
                *level = 0;
                operand_before = false;
            }
            _ => operand_before = true,
        }
        deepest = deepest.max(open);
    }
    deepest
}

pub(crate) fn check_equation(equation: &str) -> Result<(), Error> {
    if equation.trim().is_empty() {
        return Err(Error::new(
            ErrorKind::Empty,
            "Enter an equation in x and y.",
        ));
    }
    if equation.chars().count() > MAX_EQUATION_LENGTH {
        let message = format!("The equation is longer than {MAX_EQUATION_LENGTH} characters.");
        return Err(Error::new(ErrorKind::TooLong, message));
    }
    if nesting(equation) > MAX_NESTING {
        let message =
            format!("Brackets, signs and powers are nested more than {MAX_NESTING} times.");
        return Err(Error::new(ErrorKind::TooDeeplyNested, message));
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
