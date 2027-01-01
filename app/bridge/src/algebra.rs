//! Simplified and derived equations (jobs 10 and 11). Nothing here computes yet; every request gets an error
//! that says so.

use crate::{Coordinates, Error, ErrorKind, Formula};

/// An equation whose function is simplified or derived. Values of the parameters are no part of it: they stay
/// letters, so a result is true for every position of a slider.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct AlgebraRequest<'a> {
    pub equation: &'a str,
    pub coordinates: Coordinates,
}

/// A simplified equation with its steps. There is no value of this type yet.
#[derive(Debug, Clone, PartialEq)]
pub enum Simplified {}

impl Simplified {
    pub fn to_json(&self) -> String {
        match *self {}
    }
}

/// A derivative. There is no value of this type yet.
#[derive(Debug, Clone, PartialEq)]
pub enum Derivative {}

impl Derivative {
    pub fn to_json(&self) -> String {
        match *self {}
    }
}

/// Simplifies an equation. `None` if `stopped` answered `true`.
pub fn simplify(
    _request: &AlgebraRequest,
    _stopped: &dyn Fn() -> bool,
) -> Result<Option<Simplified>, Error> {
    let message = "This version cannot simplify equations yet.";
    Err(Error::new(ErrorKind::Internal, message))
}

/// Derives the function of an equation by the letter with this index in [`slopes`]. `None` if `stopped`
/// answered `true`.
pub fn derivative(
    _request: &AlgebraRequest,
    _variable: u32,
    _stopped: &dyn Fn() -> bool,
) -> Result<Option<Derivative>, Error> {
    let message = "This version cannot compute derivatives yet.";
    Err(Error::new(ErrorKind::Internal, message))
}

/// The letters by which the function of an equation can be derived, for the page. None so far.
pub fn slopes(_formula: &Formula) -> Vec<String> {
    Vec::new()
}
