//! Runs of a system (jobs 21 to 26). Nothing here computes yet; every request gets an error that says so.

use crate::{Error, ErrorKind};

/// Most bytes of a saved run.
pub const MOST_SAVED: usize = 3_000_000;

/// A run that the page follows. There is no value of this type yet.
#[derive(Debug)]
pub enum Run {}

pub(crate) fn not_yet() -> Error {
    let message = "This version cannot simulate yet.";
    Error::new(ErrorKind::Internal, message)
}
