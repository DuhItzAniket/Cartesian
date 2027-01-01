use std::ffi::CStr;
use std::ptr::NonNull;

use abscissa::Tape;

use crate::ffi::shapes as ffi;
use crate::{CutFacts, Refusal, SurfaceFacts, room};

/// What the tape says about the surface.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Form {
    /// The zeros of a function of x, y and z.
    Implicit,
    /// z is a function of x and y.
    Height,
}

/// Box and grid of a surface.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Grid {
    pub low: [f64; 3],
    pub high: [f64; 3],
    /// Cells per axis. The third number is not used for a height.
    pub cells: [u32; 3],
}

/// A surface while it is computed and afterwards.
pub struct Surface {
    handle: NonNull<ffi::Surface>,
    finished: bool,
}

// SAFETY: the C++ object has no tie to a thread. While it is computed, only `&mut self` reaches it, and a
// finished one is only read, which the interface allows from several threads at once.
unsafe impl Send for Surface {}
unsafe impl Sync for Surface {}

impl Drop for Surface {
    fn drop(&mut self) {
        // SAFETY: the handle came from `create` and is not used again.
        unsafe { ffi::cartesian_surface_destroy(self.handle.as_ptr()) }
    }
}

/// Section of a surface with a plane.
#[derive(Debug, Clone, PartialEq)]
pub struct Cut {
    pub facts: CutFacts,
    /// Six numbers per segment, start and end, as shares of the box.
    pub segments: Vec<f32>,
}

fn request(form: Form, grid: &Grid, measure: bool, memory_limit: u64) -> ffi::SurfaceRequest {
    ffi::SurfaceRequest {
        low: grid.low,
        high: grid.high,
        cells: grid.cells,
        form: (form == Form::Height) as i32,
        memory_limit,
        measure: measure as u32,
        reserved: 0,
    }
}

fn empty_error() -> ffi::SurfaceError {
    ffi::SurfaceError {
        status: 0,
        reserved: 0,
        bytes: 0.0,
        message: [0; 240],
    }
}

fn check(status: i32, error: &ffi::SurfaceError) -> Result<(), Refusal> {
    // SAFETY: the interface ends every message with 0, and the text was empty before.
    let message = || {
        unsafe { CStr::from_ptr(error.message.as_ptr()) }
            .to_string_lossy()
            .into_owned()
    };
    match status {
        ffi::OK => Ok(()),
        ffi::INVALID_ARGUMENT => Err(Refusal::Invalid(message())),
        ffi::TOO_LARGE => Err(Refusal::TooLarge { bytes: error.bytes }),
        ffi::OUT_OF_MEMORY => Err(Refusal::OutOfMemory),
        _ => Err(Refusal::Internal(message())),
    }
}

impl Surface {
    /// Bytes for the samples of the grid; infinite if it cannot be numbered. The mesh comes on top.
    pub fn memory(form: Form, grid: &Grid) -> f64 {
        let request = request(form, grid, false, 0);
        // SAFETY: the pointer is valid during the call.
        unsafe { ffi::cartesian_surface_memory(&request) }
    }

    /// Prepares the surface of a tape with the inputs x, y, z, or x, y for a height. Nothing is computed
    /// yet. `memory_limit` is in bytes; `measure` asks for the distance between triangles and formula.
    pub fn new(
        tape: &Tape,
        form: Form,
        grid: &Grid,
        measure: bool,
        memory_limit: u64,
    ) -> Result<Self, Refusal> {
        let (view, request) = (
            tape.as_ffi_view(),
            request(form, grid, measure, memory_limit),
        );
        let (mut out, mut error) = (std::ptr::null_mut(), empty_error());
        // SAFETY: all pointers are valid during the call, which copies the tape.
        let status =
            unsafe { ffi::cartesian_surface_create(&view, &request, &mut out, &mut error) };
        check(status, &error)?;
        let handle =
            NonNull::new(out).ok_or_else(|| Refusal::Internal("no surface was made".into()))?;
        Ok(Surface {
            handle,
            finished: false,
        })
    }

    /// Works for about so many evaluations of the formula. Returns `true` at the end.
    pub fn advance(&mut self, evaluations: u64) -> Result<bool, Refusal> {
        if !self.finished {
            let (mut finished, mut error) = (0, empty_error());
            // SAFETY: the handle is valid, and `&mut self` keeps others away.
            let status = unsafe {
                ffi::cartesian_surface_run(
                    self.handle.as_ptr(),
                    evaluations,
                    &mut finished,
                    &mut error,
                )
            };
            check(status, &error)?;
            self.finished = finished == 1;
        }
        Ok(self.finished)
    }

    /// Between 0 and 1.
    pub fn progress(&self) -> f64 {
        // SAFETY: the handle is valid.
        unsafe { ffi::cartesian_surface_progress(self.handle.as_ptr()) }
    }

    /// `None` until the surface is finished.
    pub fn facts(&self) -> Option<SurfaceFacts> {
        let mut out = std::mem::MaybeUninit::uninit();
        // SAFETY: the handle is valid; the result is written if the status is OK.
        unsafe {
            (ffi::cartesian_surface_facts(self.handle.as_ptr(), out.as_mut_ptr()) == ffi::OK)
                .then(|| out.assume_init())
        }
    }

    fn read<T: Clone + Default>(
        &self,
        items: impl Fn(&SurfaceFacts) -> u64,
        get: unsafe extern "C" fn(*const ffi::Surface, *mut T, usize) -> i32,
    ) -> Result<Vec<T>, Refusal> {
        let unfinished = || Refusal::Internal("the surface is not finished".into());
        let count = items(&self.facts().ok_or_else(unfinished)?);
        let mut out = room(3 * count as usize)?;
        // SAFETY: the handle is valid and the vector has the length that is passed on.
        match unsafe { get(self.handle.as_ptr(), out.as_mut_ptr(), out.len()) } {
            ffi::OK => Ok(out),
            _ => Err(unfinished()),
        }
    }

    /// Three numbers per vertex: the place as a share of the box, from 0 to 1.
    pub fn positions(&self) -> Result<Vec<f32>, Refusal> {
        self.read(|f| f.vertices, ffi::cartesian_surface_positions)
    }

    /// Three numbers per vertex, length 1, towards larger values of F, or upwards for a height.
    pub fn normals(&self) -> Result<Vec<f32>, Refusal> {
        self.read(|f| f.vertices, ffi::cartesian_surface_normals)
    }

    /// Three vertices per triangle, counter-clockwise seen from the tip of the normal.
    pub fn triangles(&self) -> Result<Vec<u32>, Refusal> {
        self.read(|f| f.triangles, ffi::cartesian_surface_triangles)
    }

    /// The vertices in double precision, in the coordinates of the formula.
    pub fn vertices(&self) -> Result<Vec<f64>, Refusal> {
        self.read(|f| f.vertices, ffi::cartesian_surface_vertices)
    }

    /// Section with the plane x · normal = offset.
    pub fn cut(&self, normal: [f64; 3], offset: f64) -> Result<Cut, Refusal> {
        let mut facts = CutFacts {
            segments: 0,
            coplanar_triangles: 0,
            length: 0.0,
            area: 0.0,
        };
        let mut segments: Vec<f32> = Vec::new();
        for last in [false, true] {
            let out = if last {
                segments.as_mut_ptr()
            } else {
                std::ptr::null_mut()
            };
            // SAFETY: the handle is valid and the vector has the length that is passed on.
            let status = unsafe {
                ffi::cartesian_surface_cut(
                    self.handle.as_ptr(),
                    normal.as_ptr(),
                    offset,
                    out,
                    segments.len(),
                    &mut facts,
                )
            };
            match status {
                ffi::OK => {}
                ffi::OUT_OF_MEMORY => return Err(Refusal::OutOfMemory),
                _ => {
                    let reason =
                        "A section needs a direction other than zero and a finite position.";
                    return Err(Refusal::Invalid(reason.into()));
                }
            }
            if !last {
                segments = room(6 * facts.segments as usize)?;
            }
        }
        Ok(Cut { facts, segments })
    }
}
