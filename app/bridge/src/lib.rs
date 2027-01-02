//! Interface between the application and the engines.
//!
//! The WebAssembly module and the native application call the same function, [`answer`], with a packed
//! request and pass the packed answer to the page without changing it. Whatever the page shows as a
//! result therefore comes from `abscissa::notation` and `ordinate::visit_plot_2d`, the subdivision of
//! `ordinate::certified_plot_2d` and `ordinate::certified_plot_2d_affine`, or, for pictures in space, from
//! the C++ engines behind `cartesian_shapes`.
//!
//! Every limit is checked here, before an engine is called.

use abscissa::notation::typeset::Node;
use abscissa::{Domain, Expr, Interval, Tape};
use ordinate::{CellClass, Enclosure, QuadCell, visit_plot_2d};

pub mod algebra;
mod formula;
mod json;
pub mod laws;
mod limits;
mod missed;
mod packed;
mod packed_run;
mod proposals;
pub mod reference;
pub mod run;
mod sign_test;
pub mod space;
pub mod stored_runs;
pub mod stored_shapes;
pub mod system;

pub use formula::{Coordinates, Formula, read, read_in};
pub use limits::{DEFAULT_MEMORY, MAX_DEPTH, MAX_EQUATION_LENGTH, MAX_SIGN_TEST, MIN_DEPTH};
pub use packed::{
    Job, LAYOUT, MAX_REQUEST_LENGTH, Task, answer, answer_unless, encode_error, encode_plot,
    longest, unpack,
};
pub use sign_test::SignTest;

/// Version of the engines, from the workspace at the root of the repository. A test compares it.
pub const ENGINE_VERSION: &str = "0.1.0";

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct View {
    pub x_min: f64,
    pub x_max: f64,
    pub y_min: f64,
    pub y_max: f64,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Method {
    /// `ordinate::certified_plot_2d`
    #[default]
    Interval,
    /// `ordinate::certified_plot_2d_affine`: a second enclosure where the first one decides nothing.
    Affine,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Request<'a> {
    pub equation: &'a str,
    /// Values of the letters other than x and y. Superfluous ones are ignored.
    pub names: Vec<&'a str>,
    pub values: Vec<f64>,
    pub view: View,
    /// Number of halvings per axis: the finest cells form a grid of `2^depth` by `2^depth`.
    pub depth: u32,
    pub method: Method,
    /// Also return the empty tiles.
    pub tiles: bool,
    /// Also compute the fingerprint of all cells. It costs time and is needed for tests only.
    pub fingerprint: bool,
    /// The equation is one of space, and its section with this plane is plotted.
    pub section: Option<Section>,
}

/// A plane in space with coordinates of its own: the point (x, y) of the plot is `origin + x u + y v`.
///
/// The plotter encloses the section with exactly this plane. If `u` and `v` were rounded, it is not exactly
/// the plane that was meant.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Section {
    pub origin: [f64; 3],
    pub u: [f64; 3],
    pub v: [f64; 3],
}

/// Undecided cell at the finest level: column from the left, row from below.
pub type Cell = (u16, u16);

/// What is known about left minus right side on a tile without a point of the curve.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Sign {
    Negative,
    Positive,
    /// The formula has no value at any point of the tile.
    Undefined,
}

/// A tile without a point of the curve: a field of the grid of `2^level` by `2^level`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Tile {
    pub level: u8,
    pub column: u16,
    pub row: u16,
    /// Sign of left minus right side, wherever it is defined in the tile.
    pub sign: Sign,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Plot {
    pub view: View,
    pub depth: u32,
    /// The cells that the plotter could not exclude. All other parts of the view are excluded. Those in
    /// which a pole or the border of the domain may lie are the last [`Plot::uncertain_cells`] ones.
    pub marked: Vec<Cell>,
    /// Only if they were requested.
    pub tiles: Vec<Tile>,
    /// All tiles without a point of the curve.
    pub excluded_tiles: u32,
    /// Those of them on which the formula has no value.
    pub undefined_tiles: u32,
    /// Marked cells on which the formula is not certainly defined everywhere.
    pub uncertain_cells: u32,
    pub evaluations: u32,
    /// Additional evaluations of the affine method.
    pub affine_evaluations: u32,
    /// Share of the area of the view that is marked, between 0 and 1.
    pub marked_share: f64,
    /// The function contains sin, cos, exp, ln or a general power. The enclosure then also rests on
    /// the sampled error bound of the library functions.
    pub uses_library_functions: bool,
    /// Zero if it was not requested.
    pub fingerprint: u64,
}

/// What the plotter found on one tile.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct TileBounds {
    pub x: (f64, f64),
    pub y: (f64, f64),
    /// Left minus right side lies in this range on the tile, or `None` if it is defined nowhere there.
    pub range: Option<(f64, f64)>,
}

/// `errorKinds` in `src/engine/types.ts` has the same order.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
#[repr(u32)]
pub enum ErrorKind {
    Empty = 1,
    TooLong = 2,
    Syntax = 3,
    /// Readable, but without a relation.
    Expression = 4,
    TooLarge = 5,
    Parameter = 6,
    View = 7,
    Depth = 8,
    #[default]
    Internal = 9,
    /// More memory is needed than allowed or available.
    Memory = 10,
    /// There is no such polytope, or a turn or slice of it is not possible.
    Shape = 11,
    /// A slice lies so close to a face that rounding decides.
    Position = 12,
    /// Measured pairs that cannot be used. [`Error::position`] is then the row, counted from 0.
    Data = 13,
    /// The lines of a system do not fit together.
    System = 14,
    /// A run cannot begin from its start values.
    Start = 15,
    /// There is no open run with this number.
    Run = 16,
    /// A saved run is damaged, or comes from another version or system.
    Saved = 17,
}

/// A complete equation that can take the place of one that cannot be read.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Proposal {
    pub text: String,
    /// What was changed, in a few words.
    pub note: String,
    pub tree: Node,
}

#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct Error {
    pub kind: ErrorKind,
    /// Place in the equation, in UTF-16 units as in JavaScript strings, or `None`.
    pub position: Option<u32>,
    /// For a system: the line of its text, counted from 0.
    pub line: Option<u32>,
    /// Place of a bracket that is not closed.
    pub opening: Option<u32>,
    pub message: String,
    /// What to write instead, or empty.
    pub advice: String,
    pub proposals: Vec<Proposal>,
    /// For [`ErrorKind::Memory`]: what is needed, in MiB, if it is known and could be allowed.
    pub megabytes: Option<u32>,
}

impl Error {
    pub fn new(kind: ErrorKind, message: impl Into<String>) -> Self {
        Error {
            kind,
            message: message.into(),
            ..Error::default()
        }
    }
}

/// Reads the equation, puts in the parameters and compiles it.
fn compile(request: &Request) -> Result<(Tape, Expr), Error> {
    let expr = match &request.section {
        None => read(request.equation)?.bind(&request.names, &request.values)?,
        Some(section) => {
            limits::check_section(section)?;
            let formula = read_in(request.equation, Coordinates::Space)?;
            let expr = formula.bind(&request.names, &request.values)?;
            section.of(&expr)
        }
    };
    let tape = Tape::try_compile(&expr, &["x", "y"]).map_err(|e| match e {
        abscissa::tape::TapeError::UnboundVariable(name) => Error::new(
            ErrorKind::Parameter,
            format!("The parameter {name} has no value."),
        ),
        abscissa::tape::TapeError::TooManyRegisters { .. } => Error::new(
            ErrorKind::TooLarge,
            "The equation has too many different terms.",
        ),
    })?;
    Ok((tape, expr))
}

impl Section {
    /// The expression in x, y and z as one in the x and y of the plane. Coefficients 0 and 1 disappear, so
    /// that a plane along two axes leaves the formula as it is.
    fn of(&self, expr: &Expr) -> Expr {
        let along = |d: usize| {
            let mut sum = (self.origin[d] != 0.0).then(|| Expr::num(self.origin[d]));
            for (factor, name) in [(self.u[d], "x"), (self.v[d], "y")] {
                if factor == 0.0 {
                    continue;
                }
                let term = match factor {
                    1.0 => Expr::var(name),
                    _ => Expr::mul(Expr::num(factor), Expr::var(name)),
                };
                sum = Some(match sum {
                    None => term,
                    Some(before) => Expr::add(before, term),
                });
            }
            sum.unwrap_or_else(|| Expr::num(0.0))
        };
        replace_coordinates(expr, &[along(0), along(1), along(2)])
    }
}

/// All three at once, because the new expressions contain x and y themselves.
fn replace_coordinates(expr: &Expr, with: &[Expr; 3]) -> Expr {
    match expr {
        Expr::Num(_) => expr.clone(),
        Expr::Var(name) => match ["x", "y", "z"].iter().position(|n| n == name) {
            Some(d) => with[d].clone(),
            None => expr.clone(),
        },
        Expr::Unary(op, a) => Expr::unary(*op, replace_coordinates(a, with)),
        Expr::Binary(op, a, b) => Expr::binary(
            *op,
            replace_coordinates(a, with),
            replace_coordinates(b, with),
        ),
    }
}

/// Checks the request, reads the equation and plots it.
pub fn plot(request: &Request) -> Result<Plot, Error> {
    plot_unless(request, &|| false).map(|p| p.expect("nobody stops this plot"))
}

/// As [`plot`], but gives up as soon as `stopped` answers `true`, and returns `None` then.
pub fn plot_unless(request: &Request, stopped: &dyn Fn() -> bool) -> Result<Option<Plot>, Error> {
    limits::check_view(&request.view, request.depth)?;
    let (tape, expr) = compile(request)?;
    let View {
        x_min,
        x_max,
        y_min,
        y_max,
    } = request.view;
    let mut plot = Plot {
        view: request.view,
        depth: request.depth,
        marked: Vec::new(),
        tiles: Vec::new(),
        excluded_tiles: 0,
        undefined_tiles: 0,
        uncertain_cells: 0,
        evaluations: 0,
        affine_evaluations: 0,
        marked_share: 0.0,
        uses_library_functions: formula::uses_library_functions(&expr),
        fingerprint: 0,
    };
    let mut uncertain = Vec::new();
    let mut on_grid = true;
    let mut print = Fingerprint::default();
    let mut visit = |cell: QuadCell| {
        on_grid &= pack_cell(request, &cell, &mut plot, &mut uncertain);
        if request.fingerprint {
            print.add(&cell);
        }
    };
    let enclosure = match request.method {
        Method::Interval => Enclosure::Interval,
        Method::Affine => Enclosure::IntervalAndAffine,
    };
    let work = visit_plot_2d(
        &tape,
        (x_min, x_max),
        (y_min, y_max),
        request.depth,
        enclosure,
        &mut || !stopped(),
        &mut visit,
    );
    let Some(work) = work else { return Ok(None) };
    if !on_grid {
        let message = "The cells do not lie on the expected grid.";
        return Err(Error::new(ErrorKind::Internal, message));
    }
    plot.uncertain_cells = uncertain.len() as u32;
    plot.marked.append(&mut uncertain);
    plot.evaluations = work.interval_evals as u32;
    plot.affine_evaluations = work.affine.affine_evals as u32;
    plot.marked_share = plot.marked.len() as f64 / 4f64.powi(request.depth as i32);
    if request.fingerprint {
        plot.fingerprint = print.0;
    }
    Ok(Some(plot))
}

/// Repeats the way of the plotter to one tile and returns the bounds with which it was excluded.
pub fn tile_bounds(
    request: &Request,
    level: u32,
    column: u32,
    row: u32,
) -> Result<TileBounds, Error> {
    let not_a_tile = || Error::new(ErrorKind::Internal, "There is no empty tile at this place.");
    limits::check_view(&request.view, request.depth)?;
    if level > request.depth || column >> level != 0 || row >> level != 0 {
        return Err(not_a_tile());
    }
    let mut tape = compile(request)?.0;
    let View {
        x_min,
        x_max,
        y_min,
        y_max,
    } = request.view;
    let (mut x, mut y) = ((x_min, x_max), (y_min, y_max));
    let half = |(lo, hi): (f64, f64), upper: bool| {
        let middle = 0.5 * (lo + hi);
        if upper { (middle, hi) } else { (lo, middle) }
    };
    for step in 0..=level {
        let bounds = [Interval::new(x.0, x.1), Interval::new(y.0, y.1)];
        let (mut range, trace, mut domain) = tape.eval_interval_decorated(&bounds);
        let undecided = domain != Domain::Nowhere && range.contains_zero();
        if undecided && request.method == Method::Affine {
            let joint = tape.eval_hybrid(&bounds);
            (range, domain) = (joint.range, joint.domain);
        }
        if step == level {
            let range = if domain == Domain::Nowhere {
                None
            } else if range.contains_zero() {
                return Err(not_a_tile());
            } else {
                Some((range.lo, range.hi))
            };
            return Ok(TileBounds { x, y, range });
        }
        tape = tape.specialize_for_trace(&trace);
        let bit = level - 1 - step;
        x = half(x, column >> bit & 1 == 1);
        y = half(y, row >> bit & 1 == 1);
    }
    Err(not_a_tile())
}

/// The comparison of the first page. `cells` is the number of cells per side.
pub fn sign_test(request: &Request, cells: u32) -> Result<SignTest, Error> {
    limits::check_view(&request.view, 1)?;
    if !(1..=MAX_SIGN_TEST).contains(&cells) {
        let message = format!("The sign test has 1 to {MAX_SIGN_TEST} cells per side.");
        return Err(Error::new(ErrorKind::Depth, message));
    }
    Ok(sign_test::run(&compile(request)?.0, &request.view, cells))
}

/// Adds a cell of the plotter to the plot, with its place in the grid instead of its bounds. Returns `false`
/// if it does not lie on the grid.
///
/// The plotter halves the view, so a cell of depth `d` is one field of a grid of `2^d` by `2^d`.
/// [`limits::check_view`] keeps the cells far wider than the rounding of their bounds, hence the
/// nearest grid line is the right one.
fn pack_cell(
    request: &Request,
    cell: &QuadCell,
    plot: &mut Plot,
    uncertain: &mut Vec<Cell>,
) -> bool {
    let sign = match cell.class {
        CellClass::ActiveBoundary => None,
        CellClass::ProvedPositive => Some(Sign::Positive),
        CellClass::ProvedNegative => Some(Sign::Negative),
        CellClass::ProvedUndefined => Some(Sign::Undefined),
    };
    plot.excluded_tiles += sign.is_some() as u32;
    plot.undefined_tiles += (sign == Some(Sign::Undefined)) as u32;
    if sign.is_some() && !request.tiles {
        return true;
    }
    let View {
        x_min,
        x_max,
        y_min,
        y_max,
    } = request.view;
    let n = (1u32 << cell.depth) as f64;
    let index = |v: f64, lo: f64, hi: f64| {
        let exact = (v - lo) / (hi - lo) * n;
        let nearest = exact.round();
        ((exact - nearest).abs() < 0.01 && nearest >= 0.0 && nearest < n).then_some(nearest as u16)
    };
    let Some((column, row)) = index(cell.x0, x_min, x_max).zip(index(cell.y0, y_min, y_max)) else {
        return false;
    };
    match sign {
        Some(sign) => plot.tiles.push(Tile {
            level: cell.depth as u8,
            column,
            row,
            sign,
        }),
        None if cell.depth != request.depth => return false,
        None if cell.defined => plot.marked.push((column, row)),
        None => uncertain.push((column, row)),
    }
    true
}

/// 64-bit FNV-1a over bounds, depth and label of every cell in the order of the plotter. It detects
/// accidental differences between platforms; it is no protection against deliberate changes.
struct Fingerprint(u64);

impl Default for Fingerprint {
    fn default() -> Self {
        Fingerprint(0xcbf2_9ce4_8422_2325)
    }
}

impl Fingerprint {
    fn add(&mut self, cell: &QuadCell) {
        let mut feed = |bytes: &[u8]| {
            for &byte in bytes {
                self.0 = (self.0 ^ byte as u64).wrapping_mul(0x0000_0100_0000_01b3);
            }
        };
        for bound in [cell.x0, cell.x1, cell.y0, cell.y1] {
            feed(&bound.to_bits().to_le_bytes());
        }
        let label = match cell.class {
            CellClass::ActiveBoundary => 0,
            CellClass::ProvedPositive => 1,
            CellClass::ProvedNegative => 2,
            CellClass::ProvedUndefined => 3,
        };
        feed(&[cell.depth as u8, label]);
    }
}
