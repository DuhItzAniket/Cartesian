//! Packed requests and answers, all numbers little-endian. The page has the other side in
//! `src/engine/packed.ts` and, for space, in `src/engine/packed-space.ts`.
//!
//! **Request.** Seven words (`u32`): the job (1 read, 2 plot, 3 bounds of a tile, 4 sign test); the depth,
//! or the cells per side in the sign test, or 1 to read an equation of space; flags (bit 0: fingerprint,
//! bit 1: affine method, bit 2: tiles); the number of parameters; level, column and row of the tile. One
//! word with the length of the names in bytes. Four bounds of the view as `f64`, the values of the
//! parameters as `f64`, their names in UTF-8 with a line feed after each, and the equation in UTF-8.
//!
//! The **curve of a section** (job 8) is a plot of an equation of space: after the bounds of the view stand
//! nine `f64`, a point of the plane and its two directions. The answer is that of a plot.
//!
//! A **surface** (job 5) and its **section** (job 6) have the words: job, cells along x, flags (bit 0:
//! measure the distance to the formula), number of parameters, cells along y, cells along z, allowed
//! memory in MiB (0: [`limits::DEFAULT_MEMORY`]), length of the names. Six bounds of the box follow as
//! `f64` in the order x, y, z, each low and high; then normal and offset of the plane as four `f64`, which a
//! surface leaves 0; then parameters, names and equation as above.
//!
//! A **polytope** (job 7) has the words: job, kind (0 simplex, 1 cube, 2 cross-polytope, or 24, 120, 600),
//! flags (bit 0: also the 2-faces of the body), 0, dimension, number of turns, allowed memory in MiB,
//! number of slices. Circumradius and distance of the eye follow as `f64`; for every turn two axes as words
//! and the angle as `f64`; the position of every slice as `f64`.
//!
//! **Laws** for measured pairs (job 9) have the words: job, kind of the data (0 pairs), flags (bit 0: a third
//! column with uncertainties), most laws in the answer (0: 10), number of rows, 0, 0, 0; then one column after
//! the other as `f64`.
//!
//! To **simplify** (job 10) and to **derive** (job 11) an equation the form of job 1 is used, without
//! parameters. The fifth word is the number of the variable, as in `slopes` of the reading.
//!
//! **Systems and runs** (jobs 20 to 26) are described in `packed_run.rs`. 12 to 19 are free.
//!
//! **Answers.** Reading: JSON. All others start with [`LAYOUT`] and a word that is 0, or the kind of the
//! error; an error continues with JSON. A plot continues with depth, number of marked cells, number of
//! tiles that follow, evaluations, flags (bit 0: library functions), excluded tiles, affine evaluations,
//! tiles on which the formula has no value, marked cells in which a pole or the border of the domain may
//! lie (they are the last ones), and 0; then four bounds and the marked share as `f64`, the fingerprint as `u64`, column and row of
//! every marked cell as `u16`, and for every tile column, row and level as `u16`, plus 256 if the sign is
//! positive and plus 512 if the formula has no value there. The bounds of a tile are six `f64`: x, y and the
//! function, the last two NaN if it has no value. A sign test continues with cells per
//! side, points, undefined points and number of cells with a change, and with column and row of those.
//!
//! A surface continues with flags (bit 0: closed, bit 1: library functions, bit 2: z = f(x, y), bit 3:
//! measured), number of vertices, number of triangles, length of the notes in bytes, 0, 0; then as `u64`
//! edges, parts, Euler characteristic (signed), border edges, those of them inside the box, edges with more
//! than two triangles, edges with opposed triangles, triangles without area, sampled points, those without
//! a value, parts of the grid left out for that reason, triangles left out at jumps, test points, test
//! points without a zero nearby, test points beyond the edge of the domain, and the cells away from the
//! triangles from which interval arithmetic cannot exclude the equation, or 2^63 - 1 if nobody looked; as `f64` largest distance, area, volume, lowest and highest corner of the
//! mesh; the fingerprint as `u64`; then position and normal of every vertex as three `f32` each, positions
//! as shares of the box; three vertices per triangle as `u32`; and the notes in UTF-8, one per line.
//!
//! A section continues with the number of segments, triangles in the plane, 1 if the mesh is closed, and 0;
//! length and area as `f64`; and start and end of every segment as six `f32`, shares of the box.
//!
//! A polytope continues with the length of a text in bytes, whether there is a slice, and twice (body and slice, 0 for a missing one)
//! dimension plus 1, number of face counts, vertices, edges, 2-faces and their corners; then as `f64` the
//! error of the vertices, surface and volume of the slice, NaN if it is no solid; and twice the
//! counts as `f64`, three `f32` per vertex, for the body the last coordinate of every vertex as `f32`, two
//! `u32` per edge, the number of corners of every 2-face and their vertices as `u32`. The text follows; it
//! says why there is no slice although one was asked for.
//!
//! Laws, a simplified and a derived equation continue with JSON.
//!
//! An error in JSON has `line`, the line of a system, and `megabytes`, the memory that is needed, if the limit
//! was too low.

use cartesian_shapes::{Form, Grid};

use crate::algebra::{self, AlgebraRequest};
use crate::formula::Coordinates;
use crate::packed_run::RunTask;
use crate::run::MOST_SAVED;
use crate::space::{
    Cut, Drawn, Plane, Polytope, PolytopeRequest, Recent, Surface, SurfaceRequest, SurfaceWork,
    polytope,
};
use crate::system::{MOST_STATES, MOST_TEXT};
use crate::{
    Error, ErrorKind, Method, Plot, Request, Section, Sign, SignTest, TileBounds, View, json, laws,
    limits, plot_unless, read_in, sign_test, tile_bounds,
};

/// First word of every packed answer. It changes with the layout.
pub const LAYOUT: u32 = 0x4350_0006;

const HEAD: usize = 64;
/// The same with a plane of space behind the view.
const SECTION_HEAD: usize = HEAD + 72;
const SPACE_HEAD: usize = 112;
const MAX_PARAMETERS: usize = 200;
/// Turns and slices of a polytope. A request with more would exceed the length below.
const MAX_STEPS: usize = 400;
/// A value and up to 32 bytes of the name for every parameter.
const PARAMETERS: usize = 40 * MAX_PARAMETERS;
/// The longest head before the parameters and the text of a system: that of job 24, with a value per state.
const SYSTEM_HEAD: usize = 72 + 8 * MOST_STATES;

/// Most bytes of a request for this job. A longer one is refused.
pub const fn longest(job: u32) -> usize {
    match job {
        9 => laws::HEAD + 24 * laws::MOST_PAIRS,
        20 | 21 | 24 => SYSTEM_HEAD + PARAMETERS + 4 * MOST_TEXT,
        22 | 23 | 25 => 32,
        26 => 8 + MOST_SAVED + longest(21),
        _ => SECTION_HEAD + PARAMETERS + 4 * limits::MAX_EQUATION_LENGTH,
    }
}

/// The longest request of all. The module reserves no memory for a longer one.
pub const MAX_REQUEST_LENGTH: usize = longest(26);

#[derive(Debug, Clone, PartialEq)]
pub enum Job<'a> {
    Read(&'a str, Coordinates),
    Plot(Request<'a>),
    Tile {
        request: Request<'a>,
        level: u32,
        column: u32,
        row: u32,
    },
    SignTest {
        request: Request<'a>,
        cells: u32,
    },
    Surface(SurfaceRequest<'a>),
    Cut(SurfaceRequest<'a>, Plane),
    Polytope(PolytopeRequest),
    /// The whole request; `laws.rs` reads it.
    Laws(&'a [u8]),
    Simplify(AlgebraRequest<'a>),
    /// By the variable with this number.
    Derivative(AlgebraRequest<'a>, u32),
    /// One of the jobs 20 to 26: the whole request; `packed_run.rs` reads it.
    Run(&'a [u8]),
}

pub(crate) struct Packed<'a>(pub(crate) &'a [u8]);

impl<'a> Packed<'a> {
    pub(crate) fn word(&self, i: usize) -> Option<u32> {
        let bytes = self.0.get(4 * i..4 * i + 4)?;
        Some(u32::from_le_bytes(bytes.try_into().ok()?))
    }

    pub(crate) fn number(&self, at: usize) -> Option<f64> {
        let bytes = self.0.get(at..at + 8)?;
        Some(f64::from_le_bytes(bytes.try_into().ok()?))
    }

    pub(crate) fn numbers(&self, at: usize, count: usize) -> Option<Vec<f64>> {
        (0..count).map(|i| self.number(at + 8 * i)).collect()
    }

    /// Values and names of the parameters and the equation, behind a head of this length.
    pub(crate) fn formula(&self, head: usize) -> Option<(Vec<f64>, Vec<&'a str>, &'a str)> {
        let (count, names_length) = (self.word(3)? as usize, self.word(7)? as usize);
        if count > MAX_PARAMETERS {
            return None;
        }
        let names_start = head + 8 * count;
        let equation_start = names_start.checked_add(names_length)?;
        let names = std::str::from_utf8(self.0.get(names_start..equation_start)?).ok()?;
        let equation = std::str::from_utf8(self.0.get(equation_start..)?).ok()?;
        let names: Vec<&str> = names.split_terminator('\n').collect();
        (names.len() == count).then_some((self.numbers(head, count)?, names, equation))
    }

    fn memory(&self) -> Option<u64> {
        Some(match self.word(6)? {
            0 => limits::DEFAULT_MEMORY,
            megabytes => u64::from(megabytes) << 20,
        })
    }

    fn surface(&self) -> Option<(SurfaceRequest<'a>, Plane)> {
        let (values, names, equation) = self.formula(SPACE_HEAD)?;
        let at = |i: usize| self.number(32 + 8 * i);
        let grid = Grid {
            low: [at(0)?, at(2)?, at(4)?],
            high: [at(1)?, at(3)?, at(5)?],
            cells: [self.word(1)?, self.word(4)?, self.word(5)?],
        };
        let request = SurfaceRequest {
            equation,
            names,
            values,
            grid,
            measure: self.word(2)? & 1 != 0,
            memory_limit: self.memory()?,
        };
        let plane = Plane {
            normal: [at(6)?, at(7)?, at(8)?],
            offset: at(9)?,
        };
        Some((request, plane))
    }

    fn polytope(&self) -> Option<PolytopeRequest> {
        let (turns, slices) = (self.word(5)? as usize, self.word(7)? as usize);
        if turns.max(slices) > MAX_STEPS || self.0.len() != 48 + 16 * turns + 8 * slices {
            return None;
        }
        let turn = |i: usize| {
            let at = 48 + 16 * i;
            Some((
                self.word(at / 4)?,
                self.word(at / 4 + 1)?,
                self.number(at + 8)?,
            ))
        };
        Some(PolytopeRequest {
            kind: self.word(1)?,
            dimension: self.word(4)?,
            circumradius: self.number(32)?,
            rotations: (0..turns).map(turn).collect::<Option<_>>()?,
            eye: self.number(40)?,
            slices: self.numbers(48 + 16 * turns, slices)?,
            polygons: self.word(2)? & 1 != 0,
            memory_limit: self.memory()?,
        })
    }
}

pub fn unpack(bytes: &[u8]) -> Option<Job<'_>> {
    let packed = Packed(bytes);
    let (word, number) = (|i| packed.word(i), |at| packed.number(at));
    let job = word(0)?;
    if bytes.len() > longest(job) {
        return None;
    }
    match job {
        5 => return packed.surface().map(|(request, _)| Job::Surface(request)),
        6 => return packed.surface().map(|(r, plane)| Job::Cut(r, plane)),
        7 => return packed.polytope().map(Job::Polytope),
        9 => return Some(Job::Laws(bytes)),
        20..=26 => return Some(Job::Run(bytes)),
        _ => {}
    }
    let section = match job {
        8 => {
            let n = packed.numbers(HEAD, 9)?;
            Some(Section {
                origin: [n[0], n[1], n[2]],
                u: [n[3], n[4], n[5]],
                v: [n[6], n[7], n[8]],
            })
        }
        _ => None,
    };
    let head = if section.is_some() {
        SECTION_HEAD
    } else {
        HEAD
    };
    let (values, names, equation) = packed.formula(head)?;
    if let 1 | 10 | 11 = job {
        let coordinates = match word(1)? {
            1 => Coordinates::Space,
            _ => Coordinates::Plane,
        };
        let request = AlgebraRequest {
            equation,
            coordinates,
        };
        return Some(match job {
            1 => Job::Read(equation, coordinates),
            10 => Job::Simplify(request),
            _ => Job::Derivative(request, word(4)?),
        });
    }
    let flags = word(2)?;
    let request = Request {
        equation,
        names,
        values,
        view: View {
            x_min: number(32)?,
            x_max: number(40)?,
            y_min: number(48)?,
            y_max: number(56)?,
        },
        depth: word(1)?,
        method: if flags & 2 == 0 {
            Method::Interval
        } else {
            Method::Affine
        },
        tiles: flags & 4 != 0,
        fingerprint: flags & 1 != 0,
        section,
    };
    match job {
        2 | 8 => Some(Job::Plot(request)),
        3 => Some(Job::Tile {
            request,
            level: word(4)?,
            column: word(5)?,
            row: word(6)?,
        }),
        4 => Some(Job::SignTest {
            cells: request.depth,
            request,
        }),
        _ => None,
    }
}

/// Answers a packed request.
pub fn answer(bytes: &[u8]) -> Vec<u8> {
    answer_unless(bytes, &|| false, &|_| {}).expect("nobody stops this request")
}

/// Answers a packed request, or returns `None` if `stopped` answers `true` while it is computed. While a
/// surface is computed or laws are searched, `progress` receives numbers from 0 to 1.
pub fn answer_unless(
    bytes: &[u8],
    stopped: &dyn Fn() -> bool,
    progress: &dyn Fn(f64),
) -> Option<Vec<u8>> {
    let packed = match unpack(bytes) {
        None => Err(Error::new(
            ErrorKind::Internal,
            "The request cannot be read.",
        )),
        Some(Job::Read(text, coordinates)) => {
            let text = read_in(text, coordinates).map_or_else(|e| error_json(&e), |f| f.to_json());
            return Some(text.into_bytes());
        }
        Some(Job::Plot(request)) => match plot_unless(&request, stopped) {
            Ok(None) => return None,
            Ok(Some(plot)) => Ok(encode_plot(&plot)),
            Err(e) => Err(e),
        },
        Some(Job::Tile {
            request,
            level,
            column,
            row,
        }) => tile_bounds(&request, level, column, row).map(|t| encode_tile(&t)),
        Some(Job::SignTest { request, cells }) => {
            sign_test(&request, cells).map(|s| encode_sign_test(&s))
        }
        Some(Job::Polytope(request)) => polytope(&request).and_then(|p| encode_polytope(&p)),
        Some(Job::Simplify(request)) => match algebra::simplify(&request, stopped) {
            Ok(None) => return None,
            Ok(Some(simplified)) => Ok(encode_json(&simplified.to_json())),
            Err(e) => Err(e),
        },
        Some(Job::Derivative(request, variable)) => {
            match algebra::derivative(&request, variable, stopped) {
                Ok(None) => return None,
                Ok(Some(derivative)) => Ok(encode_json(&derivative.to_json())),
                Err(e) => Err(e),
            }
        }
        Some(Job::Laws(request)) => match laws::search(request, stopped, progress) {
            Ok(None) => return None,
            Ok(Some(found)) => Ok(encode_json(&found.to_json())),
            Err(e) => Err(e),
        },
        Some(Job::Surface(_) | Job::Cut(..) | Job::Run(_)) => {
            let mut task = Task::new(bytes);
            loop {
                if stopped() {
                    return None;
                }
                if let Some(answer) = task.advance(STEP) {
                    return Some(answer);
                }
                progress(task.progress());
            }
        }
    };
    Some(packed.unwrap_or_else(|e| encode_error(&e)))
}

/// Evaluations of a formula between two questions whether the answer is still wanted: about a millisecond.
const STEP: u64 = 100_000;

static RECENT: Recent = Recent::new();

/// A packed request that is answered in steps, for places where nobody can interrupt a running call, as in
/// WebAssembly. Surfaces, their sections and runs take many steps, all other jobs one.
pub struct Task(State);

enum State {
    Other(Vec<u8>),
    Surface {
        work: Box<SurfaceWork>,
        key: Vec<u8>,
        plane: Option<Plane>,
    },
    Run(RunTask),
    Answered(Vec<u8>),
}

impl Task {
    pub fn new(bytes: &[u8]) -> Self {
        let (request, plane) = match unpack(bytes) {
            Some(Job::Surface(request)) => (request, None),
            Some(Job::Cut(request, plane)) => (request, Some(plane)),
            Some(Job::Run(request)) => return Task(State::Run(RunTask::new(request))),
            _ => return Task(State::Other(bytes.to_vec())),
        };
        // The same surface, whatever the plane and whether its distance is measured.
        let mut key = bytes.to_vec();
        key[..12].copy_from_slice(&[0; 12]);
        key[4..8].copy_from_slice(&bytes[4..8]);
        key[80..SPACE_HEAD].fill(0);
        if let Some(plane) = &plane
            && let Some(surface) = RECENT.find(&key)
        {
            return Task(State::Answered(packed_or_error(
                surface.cut(plane).and_then(|c| encode_cut(&c)),
            )));
        }
        Task(match SurfaceWork::new(&request) {
            Ok(work) => State::Surface {
                work: Box::new(work),
                key,
                plane,
            },
            Err(e) => State::Answered(encode_error(&e)),
        })
    }

    /// Works for about so many evaluations of a formula. Returns the packed answer at the end.
    pub fn advance(&mut self, evaluations: u64) -> Option<Vec<u8>> {
        match std::mem::replace(&mut self.0, State::Answered(Vec::new())) {
            State::Other(bytes) => Some(answer(&bytes)),
            State::Answered(answer) => Some(answer),
            State::Run(mut run) => {
                let answer = run.advance(evaluations);
                if answer.is_none() {
                    self.0 = State::Run(run);
                }
                answer
            }
            State::Surface {
                mut work,
                key,
                plane,
            } => match work.advance(evaluations) {
                Ok(false) => {
                    self.0 = State::Surface { work, key, plane };
                    None
                }
                Err(e) => Some(encode_error(&e)),
                Ok(true) => {
                    let answer = work.finish().and_then(|surface| {
                        RECENT.keep(key, &surface);
                        match &plane {
                            None => encode_surface(&surface),
                            Some(plane) => surface.cut(plane).and_then(|c| encode_cut(&c)),
                        }
                    });
                    Some(packed_or_error(answer))
                }
            },
        }
    }

    /// Between 0 and 1.
    pub fn progress(&self) -> f64 {
        match &self.0 {
            State::Surface { work, .. } => work.progress(),
            State::Run(run) => run.progress(),
            _ => 0.0,
        }
    }
}

fn packed_or_error(answer: Result<Vec<u8>, Error>) -> Vec<u8> {
    answer.unwrap_or_else(|e| encode_error(&e))
}

/// A buffer for so many bytes. A large answer that does not fit into memory is an error, not a crash.
pub(crate) fn buffer(bytes: usize) -> Result<Vec<u8>, Error> {
    let mut out = Vec::new();
    out.try_reserve_exact(bytes)
        .map_err(|_| Error::new(ErrorKind::Memory, "The device has not enough free memory."))?;
    Ok(out)
}

pub(crate) fn put_words(out: &mut Vec<u8>, values: &[u32]) {
    values.iter().for_each(|v| out.extend(v.to_le_bytes()));
}

pub(crate) fn put_numbers(out: &mut Vec<u8>, values: &[f64]) {
    values.iter().for_each(|v| out.extend(v.to_le_bytes()));
}

fn put_singles(out: &mut Vec<u8>, values: &[f32]) {
    values.iter().for_each(|v| out.extend(v.to_le_bytes()));
}

fn encode_surface(s: &Surface) -> Result<Vec<u8>, Error> {
    let f = &s.facts;
    let notes = s.notes().join("\n");
    let (vertices, triangles) = (f.vertices as usize, f.triangles as usize);
    let mut out = buffer(240 + 24 * vertices + 12 * triangles + notes.len())?;
    let flags = (f.closed == 1) as u32
        | (s.uses_library_functions as u32) << 1
        | ((s.form == Form::Height) as u32) << 2
        | (s.is_measured() as u32) << 3;
    let head = [LAYOUT, 0, flags, f.vertices as u32, f.triangles as u32];
    put_words(&mut out, &head);
    put_words(&mut out, &[notes.len() as u32, 0, 0]);
    for v in [
        f.edges,
        f.components,
        f.euler_characteristic as u64,
        f.boundary_edges,
        f.inner_boundary_edges,
        f.nonmanifold_edges,
        f.misoriented_edges,
        f.degenerate_triangles,
        f.samples,
        f.undefined_samples,
        f.undefined_parts,
        f.jump_triangles,
        f.test_points,
        f.unresolved_points,
        f.points_beyond_edge,
        s.missed.map_or(i64::MAX as u64, |m| m.cells),
    ] {
        out.extend(v.to_le_bytes());
    }
    put_numbers(&mut out, &[f.largest_deviation, f.area, f.volume]);
    put_numbers(&mut out, &f.low);
    put_numbers(&mut out, &f.high);
    out.extend(f.fingerprint.to_le_bytes());
    put_singles(&mut out, &s.positions()?);
    put_singles(&mut out, &s.normals()?);
    put_words(&mut out, &s.triangles()?);
    out.extend(notes.as_bytes());
    Ok(out)
}

fn encode_cut(c: &Cut) -> Result<Vec<u8>, Error> {
    let f = &c.facts;
    let mut out = buffer(40 + 4 * c.segments.len())?;
    put_words(&mut out, &[LAYOUT, 0, f.segments as u32]);
    put_words(&mut out, &[f.coplanar_triangles as u32, c.closed as u32, 0]);
    put_numbers(&mut out, &[f.length, f.area]);
    put_singles(&mut out, &c.segments);
    Ok(out)
}

fn encode_polytope(p: &Polytope) -> Result<Vec<u8>, Error> {
    let none = Drawn::default();
    let bodies = [
        (&p.body, &p.last[..]),
        (p.slice.as_ref().unwrap_or(&none), &[]),
    ];
    let length = |(d, last): &(&Drawn, &[f32])| {
        let words = d.points.len() + last.len() + d.edges.len() + d.lengths.len() + d.corners.len();
        8 * d.counts.len() + 4 * words
    };
    let refused = p.slice_refused.as_ref().map_or(String::new(), |e| {
        [&e.message, " ", &e.advice].concat().trim_end().into()
    });
    let mut out = buffer(88 + bodies.iter().map(length).sum::<usize>() + refused.len())?;
    let head = [LAYOUT, 0, refused.len() as u32, p.slice.is_some() as u32];
    put_words(&mut out, &head);
    for (d, _) in &bodies {
        put_words(
            &mut out,
            &[
                d.dimension.map_or(0, |n| n as u32 + 1),
                d.counts.len() as u32,
                (d.points.len() / 3) as u32,
                (d.edges.len() / 2) as u32,
                d.lengths.len() as u32,
                d.corners.len() as u32,
            ],
        );
    }
    let (area, volume) = p.size.unwrap_or((f64::NAN, f64::NAN));
    put_numbers(&mut out, &[p.error, area, volume]);
    for (d, last) in &bodies {
        put_numbers(&mut out, &d.counts);
        put_singles(&mut out, &d.points);
        put_singles(&mut out, last);
        for list in [&d.edges, &d.lengths, &d.corners] {
            put_words(&mut out, list);
        }
    }
    out.extend(refused.as_bytes());
    Ok(out)
}

fn words(values: &[u32]) -> Vec<u8> {
    values.iter().flat_map(|v| v.to_le_bytes()).collect()
}

pub fn encode_plot(p: &Plot) -> Vec<u8> {
    let mut out = words(&[
        LAYOUT,
        0,
        p.depth,
        p.marked.len() as u32,
        p.tiles.len() as u32,
        p.evaluations,
        p.uses_library_functions as u32,
        p.excluded_tiles,
        p.affine_evaluations,
        p.undefined_tiles,
        p.uncertain_cells,
        0,
    ]);
    out.reserve(56 + 4 * p.marked.len() + 6 * p.tiles.len());
    for v in [
        p.view.x_min,
        p.view.x_max,
        p.view.y_min,
        p.view.y_max,
        p.marked_share,
    ] {
        out.extend(v.to_le_bytes());
    }
    out.extend(p.fingerprint.to_le_bytes());
    for (column, row) in &p.marked {
        out.extend(column.to_le_bytes());
        out.extend(row.to_le_bytes());
    }
    for t in &p.tiles {
        let sign = match t.sign {
            Sign::Negative => 0,
            Sign::Positive => 1,
            Sign::Undefined => 2,
        };
        let label = t.level as u16 | sign << 8;
        for v in [t.column, t.row, label] {
            out.extend(v.to_le_bytes());
        }
    }
    out
}

fn encode_tile(t: &TileBounds) -> Vec<u8> {
    let mut out = words(&[LAYOUT, 0]);
    let (low, high) = t.range.unwrap_or((f64::NAN, f64::NAN));
    for v in [t.x.0, t.x.1, t.y.0, t.y.1, low, high] {
        out.extend(v.to_le_bytes());
    }
    out
}

fn encode_sign_test(s: &SignTest) -> Vec<u8> {
    let mut out = words(&[
        LAYOUT,
        0,
        s.cells,
        s.points,
        s.undefined,
        s.changes.len() as u32,
    ]);
    for (column, row) in &s.changes {
        out.extend(column.to_le_bytes());
        out.extend(row.to_le_bytes());
    }
    out
}

fn encode_json(json: &str) -> Vec<u8> {
    let mut out = words(&[LAYOUT, 0]);
    out.extend(json.as_bytes());
    out
}

pub fn encode_error(e: &Error) -> Vec<u8> {
    let mut out = words(&[LAYOUT, e.kind as u32]);
    out.extend(error_json(e).as_bytes());
    out
}

pub(crate) fn error_json(e: &Error) -> String {
    let place = |p: Option<u32>| json::optional(p.map(|p| p.to_string()));
    json::object(&[
        ("ok", "false".into()),
        ("kind", (e.kind as u32).to_string()),
        ("position", place(e.position)),
        ("line", place(e.line)),
        ("opening", place(e.opening)),
        ("message", json::string(&e.message)),
        ("advice", json::string(&e.advice)),
        (
            "megabytes",
            json::optional(e.megabytes.map(|m| m.to_string())),
        ),
        (
            "proposals",
            json::list(e.proposals.iter().map(|p| {
                json::object(&[
                    ("text", json::string(&p.text)),
                    ("note", json::string(&p.note)),
                    ("tree", json::node(&p.tree)),
                ])
            })),
        ),
    ])
}
