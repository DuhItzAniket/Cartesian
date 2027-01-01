//! The part of `cartesian/laws.h` that the application needs: laws for measured pairs.

use std::ffi::{c_char, c_double, c_int, c_void};

#[repr(C)]
pub struct State {
    _private: [u8; 0],
}
#[repr(C)]
pub struct LawsResult {
    _private: [u8; 0],
}

/// Gets the share that is done. Its answer 0 ends the search, and the call returns null.
pub type Progress = unsafe extern "C" fn(done: c_double, user: *mut c_void) -> c_int;

#[repr(C)]
pub struct LawsOptions {
    pub keep: c_int,
    pub weight: c_double,
    pub rounding: c_double,
    pub proposals: *const c_char,
    pub progress: Option<Progress>,
    pub user: *mut c_void,
}

#[repr(C)]
pub struct Law {
    pub structure: *const c_char,
    pub origin: *const c_char,
    pub formula: *const c_char,
    pub score: c_double,
    pub misfit: c_double,
    pub log_prior: c_double,
    pub constants: *const c_double,
    pub constant_count: c_int,
    pub proposed: c_int,
    pub explained: c_double,
    pub chi_squared: c_double,
}

#[repr(C)]
pub struct Point {
    pub index: c_int,
    pub x: c_double,
    pub y: c_double,
    pub structure: *const c_char,
    pub formula: *const c_char,
}

unsafe extern "C" {
    pub fn cartesian_laws_defaults(options: *mut LawsOptions);
    pub fn cartesian_laws_state_read(
        text: *const c_char,
        size: usize,
        error: *mut c_char,
        error_size: usize,
    ) -> *mut State;
    pub fn cartesian_laws_state_free(state: *mut State);
    pub fn cartesian_laws_measured(
        state: *const State,
        n: c_int,
        x: *const c_double,
        y: *const c_double,
        sigma: *const c_double,
        options: *const LawsOptions,
        error: *mut c_char,
        error_size: usize,
    ) -> *mut LawsResult;
    pub fn cartesian_laws_count(result: *const LawsResult) -> c_int;
    pub fn cartesian_laws_get(result: *const LawsResult, index: c_int, law: *mut Law) -> c_int;
    pub fn cartesian_laws_close(result: *const LawsResult) -> c_int;
    pub fn cartesian_laws_described(result: *const LawsResult) -> c_int;
    pub fn cartesian_laws_suspect(result: *const LawsResult, point: *mut Point) -> c_int;
    pub fn cartesian_laws_notice(result: *const LawsResult) -> *const c_char;
    pub fn cartesian_laws_offset(result: *const LawsResult) -> c_double;
    pub fn cartesian_laws_fitted(result: *const LawsResult) -> c_int;
    pub fn cartesian_laws_result_free(result: *mut LawsResult);
}
