//! The bridge as a WebAssembly module. It has no imports: it cannot reach the network, a clock or the
//! page. A packed request is written to the memory at [`input`], [`run`] computes, and the packed
//! answer lies at [`output`]. The layouts are described in `cartesian_bridge`.
//!
//! A call cannot be interrupted from outside, and a module without imports cannot report its progress.
//! Long jobs are therefore done in steps: [`begin`], then [`advance`] until it returns a length.

use std::cell::RefCell;

use cartesian_bridge::{ENGINE_VERSION, MAX_REQUEST_LENGTH, Task, answer};

/// Only for the web. Elsewhere this package is built as well, for example by a plain `cargo build`, and has
/// the allocator of Rust; the C library of Microsoft has no `aligned_alloc`.
#[cfg(target_arch = "wasm32")]
mod memory {
    use std::alloc::{GlobalAlloc, Layout};
    use std::ffi::c_void;

    /// Rust takes its memory from the C library that comes with the C++ engines. With two allocators each
    /// would believe that all memory after the last page is its own.
    struct CLibrary;

    unsafe extern "C" {
        fn malloc(size: usize) -> *mut c_void;
        fn aligned_alloc(align: usize, size: usize) -> *mut c_void;
        fn realloc(address: *mut c_void, size: usize) -> *mut c_void;
        fn free(address: *mut c_void);
    }

    /// `malloc` of Emscripten returns multiples of 8.
    const ALIGNED: usize = 8;

    // SAFETY: the four functions fulfil the contract of the C standard, and larger alignments go through
    // `aligned_alloc`, whose size must be a multiple of the alignment.
    unsafe impl GlobalAlloc for CLibrary {
        unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
            unsafe {
                if layout.align() <= ALIGNED {
                    malloc(layout.size()).cast()
                } else {
                    match layout.size().checked_next_multiple_of(layout.align()) {
                        Some(size) => aligned_alloc(layout.align(), size).cast(),
                        None => std::ptr::null_mut(),
                    }
                }
            }
        }

        unsafe fn dealloc(&self, address: *mut u8, _: Layout) {
            unsafe { free(address.cast()) }
        }

        unsafe fn realloc(&self, address: *mut u8, layout: Layout, size: usize) -> *mut u8 {
            unsafe {
                if layout.align() <= ALIGNED {
                    return realloc(address.cast(), size).cast();
                }
                let moved = self.alloc(Layout::from_size_align_unchecked(size, layout.align()));
                if !moved.is_null() {
                    address.copy_to_nonoverlapping(moved, layout.size().min(size));
                    free(address.cast());
                }
                moved
            }
        }
    }

    #[global_allocator]
    static ALLOCATOR: CLibrary = CLibrary;
}

thread_local! {
    static TASK: RefCell<Option<Task>> = const { RefCell::new(None) };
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

/// Starts to answer the request in the input. An earlier request that is not finished is dropped.
#[unsafe(no_mangle)]
pub extern "C" fn begin() {
    TASK.set(Some(INPUT.with_borrow(|b| Task::new(b))));
}

/// Works for about so many evaluations of the formula, or to the end for jobs that have no steps. Returns
/// the length of the packed answer at the end, and 0 before.
#[unsafe(no_mangle)]
pub extern "C" fn advance(evaluations: u32) -> usize {
    let answer = TASK.with_borrow_mut(|t| t.as_mut()?.advance(u64::from(evaluations)));
    match answer {
        Some(answer) => {
            TASK.set(None);
            answer_with(answer)
        }
        None => 0,
    }
}

/// Share of the present job that is done, between 0 and 1.
#[unsafe(no_mangle)]
pub extern "C" fn progress() -> f64 {
    TASK.with_borrow(|t| t.as_ref().map_or(1.0, Task::progress))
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

/// Error of a short run of the simulation engine. Not part of the application.
#[cfg(feature = "simulation")]
#[unsafe(no_mangle)]
pub extern "C" fn simulation_error() -> f64 {
    cartesian_shapes::simulation_check::largest_error()
}
