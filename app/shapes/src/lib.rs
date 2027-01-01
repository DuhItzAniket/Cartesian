//! Surfaces, polytopes, simulations and the search for laws from the C++ engines Applicate, Spissitude and
//! Implicate, behind a safe interface.
//!
//! The C interface returns a status for everything that can go wrong; no exception crosses it. All
//! memory of a shape belongs to the C++ side and is freed with the value.

mod ffi;
pub mod laws;
mod polytope;
pub mod simulation;
mod surface;

pub use ffi::shapes::{CutFacts, SurfaceFacts};
pub use polytope::{Kind, Polytope};
pub use surface::{Cut, Form, Grid, Surface};

/// Why a shape was refused.
#[derive(Debug, Clone, PartialEq)]
pub enum Refusal {
    /// The reason in words.
    Invalid(String),
    /// More memory is needed than allowed. The number of bytes is infinite if the parts could not even
    /// be numbered.
    TooLarge {
        bytes: f64,
    },
    /// The system refused memory below the limit.
    OutOfMemory,
    /// A hyperplane nearly contains a face of a polytope. Moving or turning it a little helps.
    Ambiguous,
    /// A hyperplane touches a polytope in a face of more dimensions than are stored.
    FaceNotStored,
    Internal(String),
}

/// A vector for `length` values, or a refusal instead of the end of the program.
fn room<T: Clone + Default>(length: usize) -> Result<Vec<T>, Refusal> {
    let mut out = Vec::new();
    out.try_reserve_exact(length)
        .map_err(|_| Refusal::OutOfMemory)?;
    out.resize(length, T::default());
    Ok(out)
}
