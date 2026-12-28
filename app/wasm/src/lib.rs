//! The plotter as a WebAssembly module. It has no imports: it cannot reach the network, a clock or
//! the page. A request is written to the memory at [`input`], [`run`] computes, and the packed
//! answer lies at [`output`]. Layouts: here for the request, `cartesian_bridge::encode` for the
//! answer.

use std::cell::RefCell;

use cartesian_bridge::{
    ENGINE_VERSION, Error, ErrorKind, MAX_EQUATION_LENGTH, Request, View, encode, plot,
};

/// Depth and flags as `u32`, four bounds as `f64`, all little-endian; the equation follows in UTF-8.
const HEAD: usize = 40;

thread_local! {
    static INPUT: RefCell<Vec<u8>> = const { RefCell::new(Vec::new()) };
    static OUTPUT: RefCell<Vec<u8>> = const { RefCell::new(Vec::new()) };
}

/// Makes room for a request of `length` bytes and returns its address.
#[unsafe(no_mangle)]
pub extern "C" fn input(length: usize) -> *mut u8 {
    INPUT.with_borrow_mut(|b| {
        b.clear();
        // Equations that are too long are refused by the page before; the cap protects the memory. A
        // character has at most four bytes.
        b.resize(length.min(HEAD + 4 * MAX_EQUATION_LENGTH), 0);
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
    let answer = INPUT.with_borrow(|b| match read_request(b) {
        Some(request) => plot(&request),
        None => Err(Error {
            kind: ErrorKind::Internal,
            position: None,
            message: "Unreadable request.".into(),
        }),
    });
    answer_with(encode(&answer))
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

fn read_request(bytes: &[u8]) -> Option<Request<'_>> {
    let word = |i: usize| {
        Some(u32::from_le_bytes(
            bytes.get(4 * i..4 * i + 4)?.try_into().ok()?,
        ))
    };
    let bound = |i: usize| {
        Some(f64::from_le_bytes(
            bytes.get(8 + 8 * i..16 + 8 * i)?.try_into().ok()?,
        ))
    };
    Some(Request {
        equation: std::str::from_utf8(bytes.get(HEAD..)?).ok()?,
        view: View {
            x_min: bound(0)?,
            x_max: bound(1)?,
            y_min: bound(2)?,
            y_max: bound(3)?,
        },
        depth: word(0)?,
        fingerprint: word(1)? & 1 == 1,
    })
}
