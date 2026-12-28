//! The bridge as a WebAssembly module. It has no imports: it cannot reach the network, a clock or the
//! page. A packed request is written to the memory at [`input`], [`run`] computes, and the packed
//! answer lies at [`output`]. The layouts are described in `cartesian_bridge`.

use std::cell::RefCell;

use cartesian_bridge::{ENGINE_VERSION, MAX_REQUEST_LENGTH, answer};

thread_local! {
    static INPUT: RefCell<Vec<u8>> = const { RefCell::new(Vec::new()) };
    static OUTPUT: RefCell<Vec<u8>> = const { RefCell::new(Vec::new()) };
}

/// Makes room for a request of `length` bytes and returns its address, or 0 if it is too long.
#[unsafe(no_mangle)]
pub extern "C" fn input(length: usize) -> *mut u8 {
    if length > MAX_REQUEST_LENGTH {
        return std::ptr::null_mut();
    }
    INPUT.with_borrow_mut(|b| {
        b.clear();
        b.resize(length, 0);
        b.as_mut_ptr()
    })
}

/// Address of the answer of the last call of [`run`] or [`version`].
#[unsafe(no_mangle)]
pub extern "C" fn output() -> *const u8 {
    OUTPUT.with_borrow(|b| b.as_ptr())
}

/// Answers the request in the input and returns the length of the packed answer.
#[unsafe(no_mangle)]
pub extern "C" fn run() -> usize {
    answer_with(INPUT.with_borrow(|b| answer(b)))
}

/// Writes the version of the engines as text and returns its length.
#[unsafe(no_mangle)]
pub extern "C" fn version() -> usize {
    answer_with(ENGINE_VERSION.as_bytes().to_vec())
}

fn answer_with(bytes: Vec<u8>) -> usize {
    let length = bytes.len();
    OUTPUT.set(bytes);
    length
}
