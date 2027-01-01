//! Systems of differential equations as text (job 20). Nothing here reads them yet; every text gets an error
//! that says so.

use crate::Error;
use crate::run::not_yet;

/// Longest text of a system, in characters.
pub const MOST_TEXT: usize = 16_000;
/// Most unknowns after the reduction to first order.
pub const MOST_STATES: usize = 64;

/// A system that was read. There is no value of this type yet.
#[derive(Debug, Clone, PartialEq)]
pub enum System {}

impl System {
    pub fn to_json(&self) -> String {
        match *self {}
    }
}

pub fn read_system(_text: &str) -> Result<System, Error> {
    Err(not_yet())
}
