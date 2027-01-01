//! The search for laws in measured pairs (job 9). Nothing here searches yet; every request gets an error that
//! says so.

use crate::{Error, ErrorKind};

/// Most pairs in one search. More are refused, never thinned out.
pub const MOST_PAIRS: usize = 10_000;
/// Words before the columns of a request.
pub(crate) const HEAD: usize = 32;

/// What a search has found. There is no value of this type yet.
#[derive(Debug, Clone, PartialEq)]
pub enum Found {}

impl Found {
    pub fn to_json(&self) -> String {
        match *self {}
    }
}

/// Searches for laws. `packed` is the whole request; its columns may start at an odd address. `progress`
/// receives numbers from 0 to 1. `None` if `stopped` answered `true`.
pub fn search(
    _packed: &[u8],
    _stopped: &dyn Fn() -> bool,
    _progress: &dyn Fn(f64),
) -> Result<Option<Found>, Error> {
    let message = "This version cannot search for laws yet.";
    Err(Error::new(ErrorKind::Internal, message))
}
