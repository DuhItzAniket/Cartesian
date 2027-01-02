//! The search for laws in measured pairs.

use std::cell::Cell;
use std::ffi::{CStr, c_char, c_double, c_int, c_void};
use std::ptr::{NonNull, null};
use std::sync::OnceLock;

use crate::ffi::laws as ffi;
use crate::{Refusal, room};

/// The trained statistics of the engine for measured pairs, which `build.rs` cuts out of its state file.
const STATE: &str = include_str!(concat!(env!("OUT_DIR"), "/laws_state.txt"));

/// What the engine says about a result, as bits. Each is a condition of its own.
pub mod signs {
    /// No law could be fitted.
    pub const NONE: u32 = 1;
    /// The deviations are larger than the given uncertainties allow.
    pub const EXCESS: u32 = 2;
    /// Neighbouring deviations are correlated.
    pub const PATTERN: u32 = 16;
    /// The first law is a constant.
    pub const CONSTANT: u32 = 32;
    /// Less than 90 % of the variation is explained, and the first law is no constant.
    pub const LITTLE_EXPLAINED: u32 = 64;
    pub const FEW_POINTS: u32 = 128;
    pub const NOT_SEPARATED: u32 = 256;
    /// More laws than counted may be as close to the first one.
    pub const MORE_CLOSE: u32 = 512;
    pub const SUSPECT: u32 = 1024;
    /// Without the suspected point the first law has the same structure.
    pub const SUSPECT_SAME: u32 = 2048;
}

/// Measured pairs in any order. All columns have one length.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Pairs<'a> {
    pub x: &'a [f64],
    pub y: &'a [f64],
    /// Standard uncertainties of y.
    pub sigma: Option<&'a [f64]>,
}

/// Answer of a search. Everything is copied; nothing belongs to the engine any more.
#[derive(Debug, Clone, PartialEq)]
pub struct Found {
    /// The best first.
    pub laws: Vec<Law>,
    /// Bits of [`signs`].
    pub signs: u32,
    /// The first law describes the data. If not, it must not be presented as a result.
    pub described: bool,
    /// Laws that the data do not separate from the first, the first included. Can be more than the list has.
    pub close: u32,
    /// Structures that were fitted.
    pub fitted: u32,
    /// The variable of the laws is x minus this number.
    pub offset: f64,
    pub suspect: Option<Suspect>,
    /// Sentences, or empty.
    pub notice: String,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Law {
    pub structure: String,
    /// `training`, `terms` or `library`.
    pub origin: String,
    /// f(x) with constants of six digits, or of as many as the curve needs to stay where it is.
    pub shown: String,
    /// f(x) with constants that read back to the same numbers.
    pub precise: String,
    /// The same with `{0}`, `{1}` and so on for `constants`.
    pub letters: String,
    pub constants: Vec<f64>,
    /// y - f(x) for every pair, in their order, divided by the uncertainties if there are any.
    pub residuals: Vec<f64>,
    /// J. Smaller is better; only differences have a meaning.
    pub score: f64,
    /// Root mean square of y - f(x), weighted with the uncertainties if there are any.
    pub misfit: f64,
    /// Share of the variation of y, at most 1. Below 0 the mean of y would lie closer to the points.
    pub explained: f64,
    /// Per degree of freedom; NaN without uncertainties.
    pub chi_squared: f64,
}

/// A pair without which another law or a much better fit would result.
#[derive(Debug, Clone, PartialEq)]
pub struct Suspect {
    pub index: u32,
    pub x: f64,
    pub y: f64,
    /// The first law without it.
    pub structure: String,
    pub shown: String,
    pub precise: String,
}

struct State(NonNull<ffi::State>);

// SAFETY: a state is only read after it was made, which the interface allows from several threads at once.
unsafe impl Send for State {}
unsafe impl Sync for State {}

/// Read once and then kept for the life of the program, about 30,000 numbers.
fn state() -> Result<&'static State, Refusal> {
    static READ: OnceLock<Result<State, String>> = OnceLock::new();
    let read = READ.get_or_init(|| {
        let mut error = Message::new();
        // SAFETY: the lengths belong to the pointers.
        let state = unsafe {
            let (to, size) = error.room();
            ffi::cartesian_laws_state_read(STATE.as_ptr().cast(), STATE.len(), to, size)
        };
        NonNull::new(state).map(State).ok_or_else(|| error.text())
    });
    read.as_ref().map_err(|e| Refusal::Internal(e.clone()))
}

/// The first digits of the fingerprint of the training data, from the second line of the statistics.
pub fn source() -> &'static str {
    let word = STATE.split_whitespace().nth(3).unwrap_or_default();
    word.get(..12).unwrap_or(word)
}

struct Message([c_char; 256]);

impl Message {
    fn new() -> Self {
        Message([0; 256])
    }

    fn room(&mut self) -> (*mut c_char, usize) {
        (self.0.as_mut_ptr(), self.0.len())
    }

    fn text(&self) -> String {
        // SAFETY: the interface ends every message with 0, and the text was empty before.
        unsafe { text(self.0.as_ptr()) }
    }
}

struct Watch<'a> {
    stopped: &'a dyn Fn() -> bool,
    progress: &'a dyn Fn(f64),
    gave_up: Cell<bool>,
}

/// # Safety
/// `user` is a [`Watch`].
unsafe extern "C" fn watch(done: c_double, user: *mut c_void) -> c_int {
    let watch = unsafe { &*user.cast::<Watch>() };
    (watch.progress)(done);
    watch.gave_up.set((watch.stopped)());
    c_int::from(!watch.gave_up.get())
}

struct Answer(NonNull<ffi::LawsResult>);

impl Drop for Answer {
    fn drop(&mut self) {
        // SAFETY: the result came from the engine and is not used again.
        unsafe { ffi::cartesian_laws_result_free(self.0.as_ptr()) }
    }
}

/// Looks for laws and returns at most `keep` of them. Between two fits the engine hands the share that is done,
/// from 0 to 1, to `progress` and asks `stopped` whether to end; the answer is `None` then. With 500 pairs or more a
/// fit takes some hundredths of a second.
pub fn search(
    pairs: &Pairs,
    keep: u32,
    stopped: &dyn Fn() -> bool,
    progress: &dyn Fn(f64),
) -> Result<Option<Found>, Refusal> {
    let n = pairs.x.len();
    let lengths = [Some(pairs.y.len()), pairs.sigma.map(<[f64]>::len)];
    if lengths.into_iter().flatten().any(|length| length != n) {
        return Err(Refusal::Invalid("the columns differ in length".into()));
    }
    let (Ok(count), Ok(keep)) = (c_int::try_from(n), c_int::try_from(keep)) else {
        return Err(Refusal::Invalid("too many pairs or laws".into()));
    };
    let state = state()?;
    let watched = Watch {
        stopped,
        progress,
        gave_up: Cell::new(false),
    };
    let sigma = pairs.sigma.map_or(null(), <[f64]>::as_ptr);
    let mut error = Message::new();
    // SAFETY: all columns have `count` numbers; `watched` lives longer than the call, which does not keep it.
    let result = unsafe {
        let mut options = std::mem::zeroed::<ffi::LawsOptions>();
        ffi::cartesian_laws_defaults(&mut options);
        options.keep = keep;
        options.progress = Some(watch);
        options.user = (&raw const watched).cast_mut().cast();
        let (to, size) = error.room();
        ffi::cartesian_laws_measured(
            state.0.as_ptr(),
            count,
            pairs.x.as_ptr(),
            pairs.y.as_ptr(),
            sigma,
            &options,
            to,
            size,
        )
    };
    let Some(answer) = NonNull::new(result).map(Answer) else {
        if watched.gave_up.get() {
            return Ok(None);
        }
        let reason = error.text();
        // The words of the C++ libraries for `std::bad_alloc`.
        return Err(match reason.as_str() {
            "std::bad_alloc" | "bad allocation" => Refusal::OutOfMemory,
            _ => Refusal::Invalid(reason),
        });
    };
    // SAFETY: the result lives until the end of the function, and the columns are those of the search.
    unsafe { copied(answer.0.as_ptr(), count, pairs, sigma) }.map(Some)
}

/// # Safety
/// `result` is a result for these `n` pairs.
unsafe fn copied(
    result: *const ffi::LawsResult,
    n: c_int,
    pairs: &Pairs,
    sigma: *const f64,
) -> Result<Found, Refusal> {
    unsafe {
        let line = |index, which| text(ffi::cartesian_laws_text(result, index, which));
        let count = ffi::cartesian_laws_count(result);
        let mut laws = Vec::new();
        for index in 0..count {
            let mut law = std::mem::zeroed::<ffi::Law>();
            if ffi::cartesian_laws_get(result, index, &mut law) != 1 {
                return Err(Refusal::Internal("a law is missing".into()));
            }
            let mut residuals = room(pairs.x.len())?;
            let (x, y) = (pairs.x.as_ptr(), pairs.y.as_ptr());
            let to = residuals.as_mut_ptr();
            if ffi::cartesian_laws_residuals(result, index, n, x, y, sigma, to) != 1 {
                return Err(Refusal::OutOfMemory);
            }
            let constants = match law.constant_count {
                0 => Vec::new(),
                many => std::slice::from_raw_parts(law.constants, many as usize).to_vec(),
            };
            // The engine says 1 as soon as the deviations are below its limit for rounding, a share of the largest
            // |y| and not of the variation: 1 would be wrong for a small change of a large y.
            let explained = match law.explained {
                1.0 => explained(pairs, &residuals),
                share => share,
            };
            laws.push(Law {
                structure: text(law.structure),
                origin: text(law.origin),
                shown: line(index, ffi::SHOWN),
                precise: line(index, ffi::PRECISE),
                letters: line(index, ffi::LETTERS),
                constants,
                residuals,
                score: law.score,
                misfit: law.misfit,
                explained,
                chi_squared: law.chi_squared,
            });
        }
        let mut point = std::mem::zeroed::<ffi::Point>();
        let suspected = ffi::cartesian_laws_suspect(result, &mut point) == 1;
        Ok(Found {
            laws,
            signs: ffi::cartesian_laws_signs(result),
            described: ffi::cartesian_laws_described(result) == 1,
            close: ffi::cartesian_laws_close(result) as u32,
            fitted: ffi::cartesian_laws_fitted(result) as u32,
            offset: ffi::cartesian_laws_offset(result),
            suspect: suspected.then(|| Suspect {
                index: point.index as u32,
                x: point.x,
                y: point.y,
                structure: text(point.structure),
                shown: line(-1, ffi::SHOWN),
                precise: line(-1, ffi::PRECISE),
            }),
            notice: text(ffi::cartesian_laws_notice(result)),
        })
    }
}

/// 1 - sum of the squares of `residuals` / sum of the squares of y - mean, with the weights 1/sigma² if there are
/// uncertainties, by which the residuals are divided already. 1 if all y are equal.
fn explained(pairs: &Pairs, residuals: &[f64]) -> f64 {
    let sigma = |i: usize| pairs.sigma.map_or(1.0, |s| s[i]);
    // Differences to the first y, because the mean of large numbers has large errors.
    let y = |i: usize| pairs.y[i] - pairs.y[0];
    let weight = |i: usize| sigma(i).powi(-2);
    let n = pairs.y.len();
    let mean = (0..n).map(|i| weight(i) * y(i)).sum::<f64>() / (0..n).map(weight).sum::<f64>();
    let all: f64 = (0..n).map(|i| ((y(i) - mean) / sigma(i)).powi(2)).sum();
    let left: f64 = residuals.iter().map(|r| r * r).sum();
    if all > 0.0 { 1.0 - left / all } else { 1.0 }
}

/// # Safety
/// `from` is a string of C that ends with 0.
unsafe fn text(from: *const c_char) -> String {
    unsafe { CStr::from_ptr(from) }
        .to_string_lossy()
        .into_owned()
}
