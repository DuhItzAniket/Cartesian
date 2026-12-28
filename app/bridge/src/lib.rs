//! Interface between the application and the engines.
//!
//! The WebAssembly module and the native application call the same function, [`answer`], with a packed
//! request and pass the packed answer to the page without changing it. Whatever the page shows as a
//! result therefore comes from `abscissa::notation`, `ordinate::certified_plot_2d` and
//! `ordinate::certified_plot_2d_affine`.
//!
//! Every limit is checked here, before an engine is called.

use abscissa::notation::typeset::Node;
use abscissa::{Expr, Interval, Tape};
use ordinate::{
    CellClass, CertifiedPlotResult, certified_plot_2d, certified_plot_2d_affine_with_stats,
};

mod formula;
mod json;
mod limits;
mod packed;
mod proposals;
pub mod reference;
mod sign_test;

pub use formula::{Formula, read};
pub use limits::{MAX_DEPTH, MAX_EQUATION_LENGTH, MAX_SIGN_TEST, MIN_DEPTH};
pub use packed::{Job, LAYOUT, MAX_REQUEST_LENGTH, answer, encode_error, encode_plot, unpack};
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
}

/// Undecided cell at the finest level: column from the left, row from below.
pub type Cell = (u16, u16);

/// A tile without a point of the curve: a field of the grid of `2^level` by `2^level`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Tile {
    pub level: u8,
    pub column: u16,
    pub row: u16,
    /// Sign of left minus right side, wherever it is defined in the tile.
    pub positive: bool,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Plot {
    pub view: View,
    pub depth: u32,
    /// The cells that the plotter could not exclude. All other parts of the view are excluded.
    pub marked: Vec<Cell>,
    /// Only if they were requested.
    pub tiles: Vec<Tile>,
    pub excluded_tiles: u32,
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
    /// Left minus right side lies in this range on the tile.
    pub range: (f64, f64),
}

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
    /// Place of a bracket that is not closed.
    pub opening: Option<u32>,
    pub message: String,
    /// What to write instead, or empty.
    pub advice: String,
    pub proposals: Vec<Proposal>,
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
    let expr = read(request.equation)?.bind(&request.names, &request.values)?;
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

/// Checks the request, reads the equation and plots it.
pub fn plot(request: &Request) -> Result<Plot, Error> {
    limits::check_view(&request.view, request.depth)?;
    let (tape, expr) = compile(request)?;
    let View {
        x_min,
        x_max,
        y_min,
        y_max,
    } = request.view;
    let (x, y) = ((x_min, x_max), (y_min, y_max));
    let (result, affine) = match request.method {
        Method::Interval => (certified_plot_2d(&tape, x, y, request.depth), 0),
        Method::Affine => {
            let (result, stats) = certified_plot_2d_affine_with_stats(&tape, x, y, request.depth);
            (result, stats.affine_evals as u32)
        }
    };
    let mut plot = pack_cells(request, &result)?;
    plot.affine_evaluations = affine;
    plot.uses_library_functions = formula::uses_library_functions(&expr);
    if request.fingerprint {
        plot.fingerprint = fingerprint(&result);
    }
    Ok(plot)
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
        let (mut range, trace) = tape.eval_interval(&bounds);
        if range.contains_zero() && request.method == Method::Affine {
            range = tape.eval_hybrid(&bounds).range;
        }
        if step == level {
            return if range.contains_zero() {
                Err(not_a_tile())
            } else {
                Ok(TileBounds {
                    x,
                    y,
                    range: (range.lo, range.hi),
                })
            };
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

/// Replaces the bounds of the cells by their place in the grid.
///
/// The plotter halves the view, so a cell of depth `d` is one field of a grid of `2^d` by `2^d`.
/// [`limits::check_view`] keeps the cells far wider than the rounding of their bounds, hence the
/// nearest grid line is the right one.
fn pack_cells(request: &Request, result: &CertifiedPlotResult) -> Result<Plot, Error> {
    let View {
        x_min,
        x_max,
        y_min,
        y_max,
    } = request.view;
    let index = |v: f64, lo: f64, hi: f64, n: f64| {
        let exact = (v - lo) / (hi - lo) * n;
        let nearest = exact.round();
        ((exact - nearest).abs() < 0.01 && nearest >= 0.0 && nearest < n).then_some(nearest as u16)
    };
    let mut marked = Vec::with_capacity(result.active_boundary_cells);
    let mut tiles = Vec::with_capacity(if request.tiles {
        result.proved_pruned_tiles
    } else {
        0
    });
    for cell in &result.cells {
        let undecided = cell.class == CellClass::ActiveBoundary;
        if !undecided && !request.tiles {
            continue;
        }
        let n = (1u32 << cell.depth) as f64;
        let place = index(cell.x0, x_min, x_max, n).zip(index(cell.y0, y_min, y_max, n));
        match place {
            Some(place) if undecided && cell.depth == request.depth => marked.push(place),
            Some((column, row)) if !undecided => tiles.push(Tile {
                level: cell.depth as u8,
                column,
                row,
                positive: cell.class == CellClass::ProvedPositive,
            }),
            _ => {
                let message = "The cells do not lie on the expected grid.";
                return Err(Error::new(ErrorKind::Internal, message));
            }
        }
    }
    let n = (1u32 << request.depth) as f64;
    Ok(Plot {
        view: request.view,
        depth: request.depth,
        marked_share: marked.len() as f64 / (n * n),
        marked,
        tiles,
        excluded_tiles: result.proved_pruned_tiles as u32,
        evaluations: result.total_interval_evals as u32,
        affine_evaluations: 0,
        uses_library_functions: false,
        fingerprint: 0,
    })
}

/// 64-bit FNV-1a over bounds, depth and label of every cell in the order of the plotter. It detects
/// accidental differences between platforms; it is no protection against deliberate changes.
pub fn fingerprint(result: &CertifiedPlotResult) -> u64 {
    let mut hash = 0xcbf2_9ce4_8422_2325_u64;
    let mut feed = |bytes: &[u8]| {
        for &byte in bytes {
            hash = (hash ^ byte as u64).wrapping_mul(0x0000_0100_0000_01b3);
        }
    };
    for cell in &result.cells {
        for bound in [cell.x0, cell.x1, cell.y0, cell.y1] {
            feed(&bound.to_bits().to_le_bytes());
        }
        let label = match cell.class {
            CellClass::ActiveBoundary => 0,
            CellClass::ProvedPositive => 1,
            CellClass::ProvedNegative => 2,
        };
        feed(&[cell.depth as u8, label]);
    }
    hash
}
