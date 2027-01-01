//! Packed requests and answers for systems and their runs, jobs 20 to 26: read a system, open a run, compute
//! more of it, close it, arrows, save, restore. The page has the other side in `src/engine/packed-run.ts`.
//! Reading a system (20) answers with JSON alone, as reading a formula does; all others like the rest of
//! `packed.rs`.

use crate::packed::{encode_error, error_json};
use crate::run::not_yet;
use crate::system::read_system;

/// Words before the text of a system (job 20).
const HEAD: usize = 32;

/// One of these requests while it is answered. It works in steps, so that a long one can be given up; what a
/// run has computed by then stays in the run.
pub(crate) struct RunTask(Vec<u8>);

impl RunTask {
    /// `request` is the whole request. Its first word is one of 20 to 26; nothing else was checked.
    pub(crate) fn new(request: &[u8]) -> Self {
        RunTask(request.to_vec())
    }

    /// Works for about so many evaluations of a formula. Returns the answer at the end.
    pub(crate) fn advance(&mut self, _evaluations: u64) -> Option<Vec<u8>> {
        if self.0[0] != 20 {
            return Some(encode_error(&not_yet()));
        }
        let text = self.0.get(HEAD..).unwrap_or_default();
        let read = read_system(&String::from_utf8_lossy(text));
        let json = read.map_or_else(|e| error_json(&e), |system| system.to_json());
        Some(json.into_bytes())
    }

    /// Between 0 and 1.
    pub(crate) fn progress(&self) -> f64 {
        0.0
    }
}
