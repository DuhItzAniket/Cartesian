//! The search for laws in measured pairs: so far one run of the engine, to show that it compiles, links and
//! computes on a system. The application does not offer the search yet.

use std::ffi::{CStr, c_char};

use crate::ffi::laws as ffi;

/// The trained statistics of the engine for measured pairs, which `build.rs` cuts out of its state file.
const STATE: &str = include_str!(concat!(env!("OUT_DIR"), "/laws_state.txt"));

/// Structure and formula of the first law for pressure and volume of Boyle (1662), or the message of the
/// engine. `pairs` of his 25 pairs are used; fewer than 5 must be refused, which needs an exception inside the
/// engine.
pub fn boyle(pairs: usize) -> Result<(String, String), String> {
    let volume: Vec<f64> = (0..13)
        .map(|i| f64::from(48 - 2 * i))
        .chain((12..24).rev().map(f64::from))
        .take(pairs)
        .collect();
    let pressure = [
        29.125, 30.5625, 31.9375, 33.5, 35.3125, 37.0, 39.3125, 41.625, 44.1875, 47.0625, 50.3125,
        54.3125, 58.8125, 61.3125, 64.0625, 67.0625, 70.6875, 74.125, 77.875, 82.75, 87.875,
        93.0625, 100.4375, 107.8125, 117.5625,
    ];
    let mut error: [c_char; 256] = [0; 256];
    // SAFETY: the lengths belong to the pointers, null is allowed for uncertainties and options, and the strings
    // are copied before the result is freed.
    unsafe {
        let said = |error: &[c_char; 256]| text(error.as_ptr());
        let (to, size) = (error.as_mut_ptr(), error.len());
        let state = ffi::cartesian_laws_state_read(STATE.as_ptr().cast(), STATE.len(), to, size);
        if state.is_null() {
            return Err(said(&error));
        }
        let result = ffi::cartesian_laws_measured(
            state,
            volume.len() as i32,
            volume.as_ptr(),
            pressure.as_ptr(),
            std::ptr::null(),
            std::ptr::null(),
            to,
            size,
        );
        ffi::cartesian_laws_state_free(state);
        if result.is_null() {
            return Err(said(&error));
        }
        let mut law = std::mem::zeroed::<ffi::Law>();
        let found = ffi::cartesian_laws_get(result, 0, &mut law) == 1;
        let first = found.then(|| (text(law.structure), text(law.formula)));
        ffi::cartesian_laws_result_free(result);
        first.ok_or_else(|| "no law".into())
    }
}

/// # Safety
/// `from` is a string of C that ends with 0.
unsafe fn text(from: *const c_char) -> String {
    unsafe { CStr::from_ptr(from) }
        .to_string_lossy()
        .into_owned()
}
