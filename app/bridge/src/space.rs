//! Surfaces, their sections and polytopes: requests in, results of the C++ engines out.
//!
//! A surface is computed in steps, so that the page can show progress and stop it. It is a mesh from
//! samples. Its result is therefore never called "Enclosed", and [`Surface::notes`] says in words what
//! may be missing.

use std::sync::{Arc, Mutex, PoisonError};

use abscissa::ast::{BinOp, UnaryOp};
use abscissa::{Expr, Tape};
use cartesian_shapes as shapes;
use cartesian_shapes::{CutFacts, Form, Grid, Kind, Refusal, SurfaceFacts};

use crate::formula::{Coordinates, uses_library_functions};
use crate::missed::{Missed, Search};
use crate::{Error, ErrorKind, limits, read_in};

#[derive(Debug, Clone, PartialEq)]
pub struct SurfaceRequest<'a> {
    pub equation: &'a str,
    /// Values of the letters other than x, y and z. Superfluous ones are ignored.
    pub names: Vec<&'a str>,
    pub values: Vec<f64>,
    pub grid: Grid,
    /// Also measure how far the triangles lie from the formula, and look for cells in which a part of the
    /// surface may have been missed.
    pub measure: bool,
    /// In bytes.
    pub memory_limit: u64,
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Plane {
    pub normal: [f64; 3],
    /// The plane holds the points x with x · normal = offset.
    pub offset: f64,
}

/// A surface in work.
pub struct SurfaceWork {
    shape: shapes::Surface,
    form: Form,
    grid: Grid,
    uses_library_functions: bool,
    memory_limit: u64,
    /// The function of x, y and z, if missed parts are to be looked for.
    tape: Option<Tape>,
    search: Option<Search>,
}

/// A finished surface.
#[derive(Clone)]
pub struct Surface {
    shape: Arc<shapes::Surface>,
    pub form: Form,
    pub grid: Grid,
    pub uses_library_functions: bool,
    pub facts: SurfaceFacts,
    /// `None` if nobody looked, and for z = f(x, y), whose surface lies over every point of the grid.
    pub missed: Option<Missed>,
}

fn compile(expr: &Expr, names: &[&str]) -> Result<Tape, Error> {
    use abscissa::tape::TapeError;
    Tape::try_compile(expr, names).map_err(|e| match e {
        TapeError::UnboundVariable(name) => Error::new(
            ErrorKind::Parameter,
            format!("The parameter {name} has no value."),
        ),
        TapeError::TooManyRegisters { .. } => Error::new(
            ErrorKind::TooLarge,
            "The equation has too many different terms.",
        ),
    })
}

/// The same expression with integer powers written as products and squares: x^4 as (x²)², x^3 as x² x, x^-2
/// as 1/x². The function `pow` of the systems differs in the last digit even for squares; products do not,
/// and are faster.
pub(crate) fn with_products(expr: &Expr) -> Expr {
    match expr {
        Expr::Num(_) | Expr::Var(_) => expr.clone(),
        Expr::Unary(op, a) => Expr::Unary(*op, with_products(a).into()),
        Expr::Binary(BinOp::Pow, a, b) => {
            let base = with_products(a);
            match b.as_exact_int() {
                Some(n) if n != 0 && n.unsigned_abs() <= 1024 => {
                    let product = power(&base, n.unsigned_abs());
                    if n > 0 {
                        product
                    } else {
                        Expr::binary(BinOp::Div, Expr::num(1.0), product)
                    }
                }
                _ => Expr::pow(base, with_products(b)),
            }
        }
        Expr::Binary(op, a, b) => Expr::binary(*op, with_products(a), with_products(b)),
    }
}

/// The tape computes equal parts once, so this takes about log2(n) steps.
fn power(base: &Expr, n: u64) -> Expr {
    match n {
        1 => base.clone(),
        n if n % 2 == 0 => Expr::unary(UnaryOp::Square, power(base, n / 2)),
        n => Expr::mul(power(base, n - 1), base.clone()),
    }
}

impl SurfaceWork {
    /// Checks the request and reads the equation. Nothing is sampled yet.
    pub fn new(request: &SurfaceRequest) -> Result<Self, Error> {
        limits::check_box(&request.grid)?;
        let formula = read_in(request.equation, Coordinates::Space)?;
        let form = match formula.height {
            Some(_) => Form::Height,
            None => Form::Implicit,
        };
        let of = formula.height.as_ref().unwrap_or(&formula.difference);
        let expr = formula.bind_in(of, &request.names, &request.values)?;
        let names: &[&str] = match form {
            Form::Height => &["x", "y"],
            Form::Implicit => &["x", "y", "z"],
        };
        let tape = compile(&with_products(&expr), names)?;
        let limit = request.memory_limit;
        let shape = shapes::Surface::new(&tape, form, &request.grid, request.measure, limit)
            .map_err(|r| refusal(r, limit))?;
        Ok(SurfaceWork {
            shape,
            form,
            grid: request.grid,
            uses_library_functions: uses_library_functions(&expr),
            memory_limit: limit,
            tape: (request.measure && form == Form::Implicit).then_some(tape),
            search: None,
        })
    }

    /// Works for about so many evaluations of the formula and returns whether that was the end.
    pub fn advance(&mut self, evaluations: u64) -> Result<bool, Error> {
        let refused = |r| refusal(r, self.memory_limit);
        if !self.shape.advance(evaluations).map_err(refused)? {
            return Ok(false);
        }
        if let Some(tape) = self.tape.take() {
            let vertices = self.shape.vertices().map_err(refused)?;
            let triangles = self.shape.triangles().map_err(refused)?;
            self.search = Some(Search::new(tape, &self.grid, &vertices, &triangles));
            return Ok(false);
        }
        Ok(self.search.as_mut().is_none_or(|s| s.advance(evaluations)))
    }

    pub fn progress(&self) -> f64 {
        match (&self.tape, &self.search) {
            (None, None) => self.shape.progress(),
            (_, None) => 0.8 * self.shape.progress(),
            (_, Some(search)) => 0.8 + 0.2 * search.progress(),
        }
    }

    pub fn finish(self) -> Result<Surface, Error> {
        let unfinished = || Error::new(ErrorKind::Internal, "The surface is not finished.");
        let mut facts = self.shape.facts().ok_or_else(unfinished)?;
        // A triangle at the edge of the domain reaches a little beyond it. Where most points of the triangles have no
        // value, as for a height that exists on a line only, the triangles show what is not there.
        let edge = facts.points_beyond_edge;
        if edge > facts.test_points - facts.unresolved_points - edge {
            (facts.unresolved_points, facts.points_beyond_edge) =
                (facts.unresolved_points + edge, 0);
        }
        Ok(Surface {
            facts,
            shape: Arc::new(self.shape),
            form: self.form,
            grid: self.grid,
            uses_library_functions: self.uses_library_functions,
            missed: self.search.map(|s| s.result()),
        })
    }
}

/// Computes a surface to its end.
pub fn surface(request: &SurfaceRequest) -> Result<Surface, Error> {
    let mut work = SurfaceWork::new(request)?;
    while !work.advance(u64::MAX)? {}
    work.finish()
}

fn refusal(r: Refusal, limit: u64) -> Error {
    match r {
        Refusal::Invalid(reason) => Error::new(ErrorKind::View, reason),
        Refusal::TooLarge { bytes } => {
            let message = if bytes.is_finite() {
                format!(
                    "This needs at least {} of memory; {} are allowed.",
                    size(bytes),
                    size(limit as f64)
                )
            } else {
                "This has more parts than can be numbered.".into()
            };
            Error {
                megabytes: (bytes < 4e15).then(|| (bytes / 1048576.0).ceil() as u32),
                advice: "Take fewer cells, or allow more memory.".into(),
                ..Error::new(ErrorKind::Memory, message)
            }
        }
        Refusal::OutOfMemory => Error {
            advice: "Take fewer cells, or close other programs.".into(),
            ..Error::new(ErrorKind::Memory, "The device has not enough free memory.")
        },
        Refusal::Ambiguous => Error {
            advice: "Move or turn it a little.".into(),
            ..Error::new(
                ErrorKind::Position,
                "The slice nearly contains a face, and rounding hides on which side its corners lie.",
            )
        },
        Refusal::FaceNotStored => {
            Error::new(ErrorKind::Internal, "The faces for this slice are missing.")
        }
        Refusal::Internal(reason) => Error::new(ErrorKind::Internal, reason),
    }
}

/// A number of bytes in words, rounded up.
fn size(bytes: f64) -> String {
    let megabytes = (bytes / 1048576.0).ceil();
    if megabytes < 10240.0 {
        format!("{} MB", grouped(megabytes as u64))
    } else {
        format!("{} GB", grouped((bytes / 1073741824.0).ceil() as u64))
    }
}

/// 1234567 as 1,234,567.
fn grouped(number: u64) -> String {
    let digits = number.to_string();
    let mut out = String::new();
    for (i, digit) in digits.chars().enumerate() {
        if i > 0 && (digits.len() - i).is_multiple_of(3) {
            out.push(',');
        }
        out.push(digit);
    }
    out
}

/// Two significant digits, rounded up, because the number stands behind "at most".
fn at_most(value: f64) -> String {
    if value <= 0.0 || !value.is_finite() {
        return "0".into();
    }
    let digits = 1 - value.log10().floor() as i32;
    let up = (value * 10f64.powi(digits)).ceil() / 10f64.powi(digits);
    if (-3..=9).contains(&digits) {
        format!("{up:.*}", digits.max(0) as usize)
    } else {
        let text = format!("{up:.1e}");
        let (number, exponent) = text.split_once('e').unwrap_or((&text, "0"));
        format!("{number} × 10{}", raised(exponent))
    }
}

/// An exponent in raised digits.
fn raised(exponent: &str) -> String {
    let digits = ['⁰', '¹', '²', '³', '⁴', '⁵', '⁶', '⁷', '⁸', '⁹'];
    let raise = |c: char| c.to_digit(10).map_or('⁻', |d| digits[d as usize]);
    exponent.chars().map(raise).collect()
}

fn about(value: f64) -> String {
    if value == 0.0 {
        return "0".into();
    }
    let digits = 1 - value.abs().log10().floor() as i32;
    format!("{value:.*}", digits.clamp(0, 12) as usize).replace('-', "\u{2212}")
}

impl Surface {
    /// The word for the kind of evidence: the triangles were compared with the formula, or only sampled.
    pub fn is_measured(&self) -> bool {
        self.facts.test_points > 0 && self.facts.unresolved_points == 0
    }

    /// What the mesh does not show, and what was measured, in plain words.
    ///
    /// Two different things can be missed: parts too small or too thin for the grid, and, for an equation
    /// F(x, y, z) = 0, parts of any size on which F does not change its sign.
    pub fn notes(&self) -> Vec<String> {
        let f = &self.facts;
        let mut notes = Vec::new();
        let axes = match self.form {
            Form::Height => 2,
            Form::Implicit => 3,
        };
        let cell: Vec<String> = (0..axes)
            .map(|d| about((self.grid.high[d] - self.grid.low[d]) / f64::from(self.grid.cells[d])))
            .collect();
        let (points, cell) = (grouped(f.samples), cell.join(" by "));
        let sampled =
            format!("The formula was computed at {points} points of a grid with cells of {cell}.");
        match self.form {
            Form::Height => notes.push(format!(
                "{sampled} Whatever is narrower than a cell, such as a peak, a crack or a step, can be missing."
            )),
            Form::Implicit if f.undefined_samples == f.samples => notes.push(sampled),
            Form::Implicit => {
                notes.push(format!(
                    "{sampled} A part of the surface is found where left minus right side changes its sign between two neighbouring points."
                ));
                notes.push(self.missing());
            }
        }
        if f.triangles == 0 && f.undefined_samples < f.samples && self.form == Form::Height {
            notes.push("No part of the surface was found in the box.".into());
        }
        let measured = f.test_points - f.unresolved_points - f.points_beyond_edge;
        if measured > 0 {
            let tested = grouped(measured);
            let most = at_most(f.largest_deviation);
            // As large as the numbers that were computed with.
            let scale = (0..3)
                .map(|d| self.grid.low[d].abs().max(self.grid.high[d].abs()))
                .fold(0.0, f64::max);
            let rounding = f.largest_deviation <= 1e-13 * scale;
            notes.push(match (self.form, rounding) {
                (Form::Height, true) => format!(
                    "At {tested} test points on the triangles, the drawn height differs from the formula by rounding errors only."
                ),
                (Form::Implicit, true) => format!(
                    "At {tested} test points on the triangles, the equation holds up to rounding errors."
                ),
                (Form::Height, false) => format!(
                    "At {tested} test points on the triangles, the drawn height is at most {most} away from the formula. Between them it can be more."
                ),
                (Form::Implicit, false) => format!(
                    "From {tested} test points on the triangles, the equation holds at most {most} away. Between them it can be more."
                ),
            });
        }
        if f.unresolved_points > 0 {
            notes.push(format!(
                "At {} test points on the triangles, the formula has no value or the equation holds nowhere near.",
                grouped(f.unresolved_points)
            ));
        }
        if f.undefined_samples > 0 {
            let without = format!(
                "At {} of the {points} points the formula has no value.",
                grouped(f.undefined_samples)
            );
            notes.push(match self.form {
                _ if f.undefined_samples == f.samples => {
                    format!("The formula has no value at any of the {points} points.")
                }
                Form::Height => format!(
                    "{without} The last places with a value between the points were looked for, and straight lines join them."
                ),
                Form::Implicit => {
                    format!("{without} The surface ends beside them, up to one cell early.")
                }
            });
        }
        if f.jump_triangles > 0 {
            notes.push(format!(
                "The formula jumps in the box, as at a pole. {} triangles that would join the two sides were left out.",
                grouped(f.jump_triangles)
            ));
        }
        if f.boundary_edges > f.inner_boundary_edges {
            notes.push("The surface goes on outside the box.".into());
        }
        notes
    }

    /// Where a part of F(x, y, z) = 0 may be that has no triangles.
    fn missing(&self) -> String {
        let found = self.facts.triangles > 0;
        match &self.missed {
            None => {
                let start = if found { "" } else { "Nothing was found. " };
                format!(
                    "{start}Parts can be missing: those smaller than a cell, and parts of any size where the sign does not change or two sheets lie closer together than a cell."
                )
            }
            Some(Missed { cells: 0, .. }) if found => {
                "Interval arithmetic excludes the equation from all cells that neither hold a triangle nor touch one that does. Parts can be missing only in the cells that remain.".into()
            }
            Some(Missed { cells: 0, .. }) => {
                "Interval arithmetic excludes the equation from every cell: the box holds no part of the surface.".into()
            }
            Some(missed) => {
                let place = missed
                    .example
                    .iter()
                    .flatten()
                    .zip(["x", "y", "z"])
                    .map(|(v, name)| format!("{name} = {}", about(*v)))
                    .collect::<Vec<_>>()
                    .join(", ");
                let start = if found { "" } else { "Nothing was found, but this does not mean that nothing is there. " };
                format!(
                    "{start}Parts of any size can be missing: in {} without triangles, for example at {place}, interval arithmetic cannot exclude the equation.",
                    if missed.cells == 1 { "1 cell".into() } else { format!("{} cells", grouped(missed.cells)) }
                )
            }
        }
    }

    pub fn positions(&self) -> Result<Vec<f32>, Error> {
        self.shape.positions().map_err(|r| refusal(r, 0))
    }

    pub fn normals(&self) -> Result<Vec<f32>, Error> {
        self.shape.normals().map_err(|r| refusal(r, 0))
    }

    pub fn triangles(&self) -> Result<Vec<u32>, Error> {
        self.shape.triangles().map_err(|r| refusal(r, 0))
    }

    /// In double precision, for tests and files.
    pub fn vertices(&self) -> Result<Vec<f64>, Error> {
        self.shape.vertices().map_err(|r| refusal(r, 0))
    }

    pub fn cut(&self, plane: &Plane) -> Result<Cut, Error> {
        let cut = self
            .shape
            .cut(plane.normal, plane.offset)
            .map_err(|r| refusal(r, 0))?;
        Ok(Cut {
            facts: cut.facts,
            closed: self.facts.closed == 1,
            segments: cut.segments,
        })
    }

    fn bytes(&self) -> u64 {
        48 * self.facts.vertices + 12 * self.facts.triangles
    }
}

/// Section of the mesh with a plane. It belongs to the drawn triangles and is a preview; the exact
/// section curve comes from the plotter.
#[derive(Debug, Clone, PartialEq)]
pub struct Cut {
    pub facts: CutFacts,
    pub closed: bool,
    /// Start and end of every segment as shares of the box.
    pub segments: Vec<f32>,
}

/// The surfaces that were computed last, so that a section can move without computing them again. They
/// are found by the packed request, and a surface that is not here any more is computed again.
#[derive(Default)]
pub struct Recent(Mutex<Vec<(Vec<u8>, Surface)>>);

impl Recent {
    /// The coarse and the fine one for each equation of the page, and some for looking at the heights first.
    const MOST: usize = 14;
    const MOST_BYTES: u64 = 256 << 20;

    pub const fn new() -> Self {
        Recent(Mutex::new(Vec::new()))
    }

    pub fn keep(&self, key: Vec<u8>, surface: &Surface) {
        if surface.bytes() > Self::MOST_BYTES {
            return;
        }
        let mut list = self.0.lock().unwrap_or_else(PoisonError::into_inner);
        list.retain(|(k, _)| *k != key);
        list.push((key, surface.clone()));
        while list.len() > Self::MOST
            || list.iter().map(|(_, s)| s.bytes()).sum::<u64>() > Self::MOST_BYTES
        {
            list.remove(0);
        }
    }

    pub fn find(&self, key: &[u8]) -> Option<Surface> {
        let mut list = self.0.lock().unwrap_or_else(PoisonError::into_inner);
        let at = list.iter().position(|(k, _)| k == key)?;
        let entry = list.remove(at);
        let surface = entry.1.clone();
        list.push(entry);
        Some(surface)
    }
}

// ----------------------------------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq)]
pub struct PolytopeRequest {
    pub kind: u32,
    pub dimension: u32,
    pub circumradius: f64,
    /// Turns one after the other: from this axis, towards that one, by this angle.
    pub rotations: Vec<(u32, u32, f64)>,
    /// Distance of the eye on every axis after the third; 0 drops these coordinates.
    pub eye: f64,
    /// Position of a slice along the last axis, then of a slice of this slice, and so on.
    pub slices: Vec<f64>,
    /// Also return the 2-faces of the body.
    pub polygons: bool,
    /// In bytes.
    pub memory_limit: u64,
}

/// What is drawn of a body.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct Drawn {
    /// Dimension of the body, or `None` if it is empty.
    pub dimension: Option<usize>,
    /// Number of the faces of dimension 0, 1, ... below that of the body.
    pub counts: Vec<f64>,
    /// Three numbers per vertex.
    pub points: Vec<f32>,
    /// Two vertices per edge.
    pub edges: Vec<u32>,
    /// Corners of every 2-face, and their vertices one face after the other.
    pub lengths: Vec<u32>,
    pub corners: Vec<u32>,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Polytope {
    pub body: Drawn,
    /// The last coordinate of every vertex, which the projection hides.
    pub last: Vec<f32>,
    /// Largest difference between the distance of a vertex from the centre and the circumradius, as a
    /// share of it. Rotations change it by rounding only.
    pub error: f64,
    /// `None` if no slice was asked for or it was refused.
    pub slice: Option<Drawn>,
    /// Why the slice was refused. The body is there all the same.
    pub slice_refused: Option<Error>,
    /// Surface and volume of the slice, if it is a solid in three dimensions.
    pub size: Option<(f64, f64)>,
}

/// Turns, projects and slices a regular polytope.
pub fn polytope(request: &PolytopeRequest) -> Result<Polytope, Error> {
    let limit = request.memory_limit;
    let refused = |r| match r {
        Refusal::Invalid(reason) => Error::new(ErrorKind::Shape, reason),
        other => refusal(other, limit),
    };
    let n = request.dimension as usize;
    let kind = Kind::from_number(request.kind)
        .filter(|k| !k.face_count(n, 0).is_nan())
        .ok_or_else(|| {
            let message = "There is no such regular polytope in this dimension.";
            Error::new(ErrorKind::Shape, message)
        })?;
    if request.slices.len() >= n {
        let message = "There are more slices than dimensions.";
        return Err(Error::new(ErrorKind::Shape, message));
    }
    // A picture of a slice needs its 2-faces, which come from faces of one dimension more for every slice.
    let mut body = turned(request, kind, (2 + request.slices.len()).min(n))?;
    let mut sliced = slices(&body, &request.slices);
    if let Some(Err(Refusal::FaceNotStored)) = sliced {
        // The plane touches the body in a large face. All faces below the body are enough for that.
        body = turned(request, kind, n - 1)?;
        sliced = slices(&body, &request.slices);
    }
    if !body.is_consistent() {
        let message = "The faces of the body do not fit together.";
        return Err(Error::new(ErrorKind::Internal, message));
    }
    let vertices = body.vertices().map_err(refused)?;
    let radius = |v: &[f64]| v.iter().map(|x| x * x).sum::<f64>().sqrt();
    let error = vertices
        .chunks_exact(n)
        .map(|v| (radius(v) / request.circumradius - 1.0).abs())
        .fold(0.0, f64::max);
    let known = (0..n).map(|k| kind.face_count(n, k)).collect();
    let mut result = Polytope {
        last: vertices.chunks_exact(n).map(|v| v[n - 1] as f32).collect(),
        error,
        size: None,
        slice: None,
        slice_refused: None,
        body: draw(&body, known, request.eye, request.polygons).map_err(refused)?,
    };
    let drawn = sliced.map(|s| {
        let s = s?;
        let below = s.dimension().unwrap_or(0);
        let counts = (0..below.min(3)).map(|k| s.count(k) as f64).collect();
        Ok((s.size(), draw(&s, counts, request.eye, true)?))
    });
    match drawn {
        None => {}
        Some(Ok((size, slice))) => (result.size, result.slice) = (size, Some(slice)),
        Some(Err(r)) => result.slice_refused = Some(refused(r)),
    }
    Ok(result)
}

/// The body in its position, with faces up to dimension `up_to`.
fn turned(request: &PolytopeRequest, kind: Kind, up_to: usize) -> Result<shapes::Polytope, Error> {
    let limit = request.memory_limit;
    let n = request.dimension as usize;
    let refused = |r| match r {
        // The slice, the lists that are handed out and the answer come on top.
        Refusal::TooLarge { bytes } => refusal(Refusal::TooLarge { bytes: 4.0 * bytes }, limit),
        Refusal::Invalid(reason) => Error::new(ErrorKind::Shape, reason),
        other => refusal(other, limit),
    };
    let mut body =
        shapes::Polytope::new(kind, n, request.circumradius, up_to, limit / 4).map_err(refused)?;
    for &(from, to, angle) in &request.rotations {
        body.rotate(from as usize, to as usize, angle)
            .map_err(refused)?;
    }
    Ok(body)
}

/// Corners nearer to the plane of a slice than this share of the size of the body lie in it. The page gives
/// angles with six decimals of a degree, an error of up to 1e-8 in every turn, and positions of corners in
/// single precision, about 1e-7.
const ROUNDED: f64 = 3e-7;

fn slices(body: &shapes::Polytope, offsets: &[f64]) -> Option<Result<shapes::Polytope, Refusal>> {
    let (first, rest) = offsets.split_first()?;
    Some(
        rest.iter()
            .try_fold(body.slice(*first, ROUNDED), |s, &offset| {
                Ok(s?.slice(offset, ROUNDED))
            })
            .flatten(),
    )
}

fn draw(
    p: &shapes::Polytope,
    counts: Vec<f64>,
    eye: f64,
    polygons: bool,
) -> Result<Drawn, Refusal> {
    let points = p.project(if p.space() > 3 { eye } else { 0.0 })?;
    let (lengths, corners) = if polygons {
        p.polygons()?
    } else {
        Default::default()
    };
    Ok(Drawn {
        dimension: p.dimension(),
        counts,
        points: points.iter().map(|x| *x as f32).collect(),
        edges: p.edges()?,
        lengths,
        corners,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn integer_powers_become_products() {
        let value = |e: &Expr, x: f64| Tape::compile(e, &["x"]).eval_scalar(&[x]);
        for n in [1, 2, 3, 4, 7, 10, 31, 64, -1, -2, -5] {
            let pow = Expr::pow(Expr::var("x"), Expr::num(n as f64));
            let product = with_products(&pow);
            for x in [-1.7, -0.3, 0.9, 1.1, 2.0] {
                let exact = f64::powi(x, n);
                assert!((value(&product, x) / exact - 1.0).abs() < 1e-14, "{x}^{n}");
            }
            assert_eq!(
                value(&product, 0.0),
                if n > 0 { 0.0 } else { f64::INFINITY }
            );
            assert!(value(&product, f64::NAN).is_nan());
            // Few instructions, although the expression repeats its parts.
            assert!(Tape::compile(&product, &["x"]).num_regs <= 14);
        }
        for text in ["x^0", "x^2.5", "2^x", "x^2000"] {
            let e = abscissa::parser::parse_implicit(&format!("{text} = 0")).unwrap();
            assert!(format!("{:?}", with_products(&e)).contains("Pow"), "{text}");
        }
    }

    #[test]
    fn numbers_in_words() {
        assert_eq!(grouped(0), "0");
        assert_eq!(grouped(999), "999");
        assert_eq!(grouped(1525944), "1,525,944");
        assert_eq!(size(5.0), "1 MB");
        assert_eq!(size(3e9), "2,862 MB");
        assert_eq!(size(2e10), "19 GB");
        assert_eq!(at_most(0.00441), "0.0045");
        assert_eq!(at_most(0.25), "0.25");
        assert_eq!(at_most(12.01), "13");
        assert_eq!(at_most(0.0), "0");
        assert_eq!(at_most(2.21e-16), "2.3 × 10⁻¹⁶");
        assert_eq!(at_most(3.01e12), "3.1 × 10¹²");
        assert_eq!(about(0.0416), "0.042");
        assert_eq!(about(1234.5), "1234");
    }
}
