use std::ptr::NonNull;

use crate::ffi::shapes as ffi;
use crate::{Refusal, room};

/// The regular polytopes.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[repr(i32)]
pub enum Kind {
    Simplex = 0,
    Cube = 1,
    Cross = 2,
    /// In four dimensions only, like the two that follow.
    Cell24 = 24,
    Cell120 = 120,
    Cell600 = 600,
}

impl Kind {
    pub fn from_number(number: u32) -> Option<Self> {
        [
            Kind::Simplex,
            Kind::Cube,
            Kind::Cross,
            Kind::Cell24,
            Kind::Cell120,
            Kind::Cell600,
        ]
        .into_iter()
        .find(|k| *k as u32 == number)
    }

    /// Known number of the faces of dimension `k`, whether they are stored or not; NaN if there are none.
    pub fn face_count(self, dimension: usize, k: usize) -> f64 {
        // SAFETY: a function of numbers.
        unsafe { ffi::cartesian_polytope_face_count(self as i32, dimension, k) }
    }

    /// Bytes that [`Polytope::new`] needs; NaN if the kind does not exist in this dimension.
    pub fn memory(self, dimension: usize, up_to: usize) -> f64 {
        // SAFETY: a function of numbers.
        unsafe { ffi::cartesian_polytope_memory(self as i32, dimension, up_to) }
    }
}

/// A convex polytope with its faces, or a part of them.
pub struct Polytope(NonNull<ffi::Polytope>);

// SAFETY: the C++ object has no tie to a thread and changes only through `&mut self`.
unsafe impl Send for Polytope {}
unsafe impl Sync for Polytope {}

impl Drop for Polytope {
    fn drop(&mut self) {
        // SAFETY: the handle came from the interface and is not used again.
        unsafe { ffi::cartesian_polytope_destroy(self.0.as_ptr()) }
    }
}

fn check(status: i32, reason: &str) -> Result<(), Refusal> {
    match status {
        ffi::OK => Ok(()),
        ffi::TOO_LARGE => Err(Refusal::OutOfMemory),
        ffi::AMBIGUOUS => Err(Refusal::Ambiguous),
        ffi::FACE_NOT_STORED => Err(Refusal::FaceNotStored),
        _ => Err(Refusal::Invalid(reason.into())),
    }
}

impl Polytope {
    fn owned(handle: *mut ffi::Polytope) -> Result<Self, Refusal> {
        NonNull::new(handle)
            .map(Polytope)
            .ok_or_else(|| Refusal::Internal("no polytope was made".into()))
    }

    /// A regular polytope around 0 with faces up to dimension `up_to` (0: all). Refused before anything
    /// is reserved if it needs more than `memory_limit` bytes.
    pub fn new(
        kind: Kind,
        dimension: usize,
        circumradius: f64,
        up_to: usize,
        memory_limit: u64,
    ) -> Result<Self, Refusal> {
        let bytes = kind.memory(dimension, up_to);
        if bytes > memory_limit as f64 {
            return Err(Refusal::TooLarge { bytes });
        }
        let mut out = std::ptr::null_mut();
        // SAFETY: the pointer is valid during the call.
        let status = unsafe {
            ffi::cartesian_polytope_create(kind as i32, dimension, circumradius, up_to, &mut out)
        };
        check(
            status,
            "This polytope does not exist: the radius must be positive, and the bodies with 24, 120 and 600 cells have four dimensions.",
        )?;
        Self::owned(out)
    }

    /// Dimension of the body, or `None` if it is empty.
    pub fn dimension(&self) -> Option<usize> {
        // SAFETY: the handle is valid, here and below.
        usize::try_from(unsafe { ffi::cartesian_polytope_dimension(self.0.as_ptr()) }).ok()
    }

    /// Coordinates per vertex.
    pub fn space(&self) -> usize {
        unsafe { ffi::cartesian_polytope_space(self.0.as_ptr()) }
    }

    /// Number of stored faces of dimension `k`.
    pub fn count(&self, k: usize) -> usize {
        i32::try_from(k).map_or(0, |k| unsafe {
            ffi::cartesian_polytope_count(self.0.as_ptr(), k)
        })
    }

    /// Whether all stored faces fit together.
    pub fn is_consistent(&self) -> bool {
        unsafe { ffi::cartesian_polytope_consistent(self.0.as_ptr()) == 1 }
    }

    /// `space()` numbers per vertex.
    pub fn vertices(&self) -> Result<Vec<f64>, Refusal> {
        let mut out = room(self.space() * self.count(0))?;
        // SAFETY: the vector has the length that is passed on, here and below.
        let status = unsafe {
            ffi::cartesian_polytope_vertices(self.0.as_ptr(), out.as_mut_ptr(), out.len())
        };
        check(status, "no vertices").map(|()| out)
    }

    /// Two vertices per edge.
    pub fn edges(&self) -> Result<Vec<u32>, Refusal> {
        let mut out = room(2 * self.count(1))?;
        let status =
            unsafe { ffi::cartesian_polytope_edges(self.0.as_ptr(), out.as_mut_ptr(), out.len()) };
        check(status, "no edges").map(|()| out)
    }

    /// Number of corners of every 2-face, and their vertices one face after the other in the order of the
    /// boundary; for a solid in three dimensions counter-clockwise seen from outside.
    pub fn polygons(&self) -> Result<(Vec<u32>, Vec<u32>), Refusal> {
        let mut lengths = room(self.count(2))?;
        let mut corners =
            room(unsafe { ffi::cartesian_polytope_polygon_corners(self.0.as_ptr()) })?;
        let status = unsafe {
            ffi::cartesian_polytope_polygons(
                self.0.as_ptr(),
                lengths.as_mut_ptr(),
                lengths.len(),
                corners.as_mut_ptr(),
                corners.len(),
            )
        };
        check(status, "no faces").map(|()| (lengths, corners))
    }

    /// Area of the surface and volume, or `None` if this is no solid in three dimensions.
    pub fn size(&self) -> Option<(f64, f64)> {
        let (mut area, mut volume) = (0.0, 0.0);
        let status =
            unsafe { ffi::cartesian_polytope_measure(self.0.as_ptr(), &mut area, &mut volume) };
        (status == ffi::OK).then_some((area, volume))
    }

    /// Turns by `angle` in the plane of two axes, from the first towards the second.
    pub fn rotate(&mut self, from: usize, to: usize, angle: f64) -> Result<(), Refusal> {
        let status = unsafe { ffi::cartesian_polytope_rotate(self.0.as_ptr(), from, to, angle) };
        check(
            status,
            "A rotation needs two different axes of the space and a finite angle.",
        )
    }

    /// The points whose last coordinate is `offset`, in one dimension less. It may be empty.
    ///
    /// Corners nearer to the plane than `tolerance` times the size of the body count as lying in it.
    /// Refused with [`Refusal::FaceNotStored`] if the plane touches the body in a face of more dimensions
    /// than are stored; with faces up to `space() - 1` this does not happen.
    pub fn slice(&self, offset: f64, tolerance: f64) -> Result<Self, Refusal> {
        let mut normal = room(self.space())?;
        let mut out = std::ptr::null_mut();
        if let Some(last) = normal.last_mut() {
            *last = 1.0;
        }
        // SAFETY: the normal has one number per axis.
        let status = unsafe {
            ffi::cartesian_polytope_slice_within(
                self.0.as_ptr(),
                normal.as_ptr(),
                offset,
                tolerance,
                &mut out,
            )
        };
        check(
            status,
            "A slice needs at least two dimensions and a finite position.",
        )?;
        Self::owned(out)
    }

    /// Three numbers per vertex. With `distance` 0 the other coordinates are dropped; otherwise the eye
    /// lies at this distance on every further axis in turn.
    pub fn project(&self, distance: f64) -> Result<Vec<f64>, Refusal> {
        let mut out = room(3 * self.count(0))?;
        let status = unsafe {
            ffi::cartesian_polytope_project(self.0.as_ptr(), distance, out.as_mut_ptr(), out.len())
        };
        check(
            status,
            "The eye is too near for this position of the body. With more than four dimensions, every hidden direction needs more distance.",
        )
        .map(|()| out)
    }
}
