//! Interface between the application and the engines.
//!
//! The WebAssembly module and the native application call the same function, [`plot`], and pass its
//! packed answer ([`encode`]) to the page without changing it. Whatever the page shows as a result
//! therefore comes from `ordinate::certified_plot_2d`.
//!
//! Every limit is checked here, before an engine is called. This matters because the parser is
//! recursive: a few thousand nested brackets would exhaust the stack, which ends a native process
//! and stops a WebAssembly module.

use abscissa::Tape;
use abscissa::ast::{BinOp, Expr, UnaryOp};
use ordinate::{CellClass, CertifiedPlotResult, certified_plot_2d};

mod limits;
mod messages;
pub mod reference;

pub use limits::{MAX_DEPTH, MAX_EQUATION_LENGTH, MAX_NESTING, MIN_DEPTH, nesting};

/// Version of the engines, from the workspace at the root of the repository. A test compares it.
pub const ENGINE_VERSION: &str = "0.1.0";

/// First word of every packed answer. It changes with the layout.
pub const LAYOUT: u32 = 0x4350_0001;

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct View {
    pub x_min: f64,
    pub x_max: f64,
    pub y_min: f64,
    pub y_max: f64,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Request<'a> {
    pub equation: &'a str,
    pub view: View,
    /// Number of halvings per axis: the finest cells form a grid of `2^depth` by `2^depth`.
    pub depth: u32,
    /// Also compute the fingerprint of all cells. It costs time and is needed for tests only.
    pub fingerprint: bool,
}

/// Undecided cell at the finest level: column from the left, row from below.
pub type Cell = (u16, u16);

#[derive(Debug, Clone, PartialEq)]
pub struct Plot {
    pub view: View,
    pub depth: u32,
    /// The cells that the plotter could not exclude. All other parts of the view are excluded.
    pub marked: Vec<Cell>,
    pub excluded_tiles: u32,
    pub evaluations: u32,
    /// Share of the area of the view that is marked, between 0 and 1.
    pub marked_share: f64,
    /// The function contains sin, cos, exp, ln or a general power. The enclosure then also rests on
    /// the sampled error bound of the library functions.
    pub uses_library_functions: bool,
    /// Zero if it was not requested.
    pub fingerprint: u64,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[repr(u32)]
pub enum ErrorKind {
    Empty = 1,
    TooLong = 2,
    TooDeeplyNested = 3,
    Syntax = 4,
    UnknownName = 5,
    TooLarge = 6,
    View = 7,
    Depth = 8,
    Internal = 9,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Error {
    pub kind: ErrorKind,
    /// Place in the equation, in UTF-16 units as in JavaScript strings, or `None`.
    pub position: Option<u32>,
    pub message: String,
}

impl Error {
    pub(crate) fn new(kind: ErrorKind, message: impl Into<String>) -> Self {
        Error {
            kind,
            position: None,
            message: message.into(),
        }
    }

    fn at(mut self, equation: &str, byte: usize) -> Self {
        let units = equation
            .char_indices()
            .take_while(|(i, _)| *i < byte)
            .map(|(_, c)| c.len_utf16());
        self.position = Some(units.sum::<usize>() as u32);
        self
    }
}

/// Checks the request, reads the equation and plots it.
pub fn plot(request: &Request) -> Result<Plot, Error> {
    limits::check_view(&request.view, request.depth)?;
    let expr = read_equation(request.equation)?;
    let tape = Tape::try_compile(&expr, &["x", "y"]).map_err(|e| match e {
        abscissa::tape::TapeError::UnboundVariable(name) => unknown_name(request.equation, &name),
        abscissa::tape::TapeError::TooManyRegisters { .. } => Error::new(
            ErrorKind::TooLarge,
            "The equation has too many different terms.",
        ),
    })?;
    let View {
        x_min,
        x_max,
        y_min,
        y_max,
    } = request.view;
    let result = certified_plot_2d(&tape, (x_min, x_max), (y_min, y_max), request.depth);
    let fingerprint = if request.fingerprint {
        fingerprint(&result)
    } else {
        0
    };
    pack_cells(request, &result, uses_library_functions(&expr), fingerprint)
}

/// The only place that calls the reader of the engine.
fn read_equation(equation: &str) -> Result<Expr, Error> {
    limits::check_equation(equation)?;
    if let Some((at, c)) = equation.char_indices().find(|(_, c)| !c.is_ascii()) {
        let message = format!("The character \"{c}\" is not supported yet.");
        return Err(Error::new(ErrorKind::Syntax, message).at(equation, at));
    }
    abscissa::parser::parse_implicit(equation).map_err(|e| {
        let (message, at) = messages::explain(equation, &e);
        Error::new(ErrorKind::Syntax, message).at(equation, at)
    })
}

fn unknown_name(equation: &str, name: &str) -> Error {
    let error = Error::new(
        ErrorKind::UnknownName,
        format!(
            "The name \"{name}\" is unknown. Only x and y are variables; write products with *, for example x*y."
        ),
    );
    let is_part = |c: char| c.is_ascii_alphanumeric() || c == '_';
    let place = equation.match_indices(name).map(|(i, _)| i).find(|&i| {
        !equation[..i].ends_with(is_part) && !equation[i + name.len()..].starts_with(is_part)
    });
    match place {
        Some(byte) => error.at(equation, byte),
        None => error,
    }
}

fn uses_library_functions(expr: &Expr) -> bool {
    match expr {
        Expr::Num(_) | Expr::Var(_) => false,
        Expr::Unary(op, a) => {
            matches!(op, UnaryOp::Sin | UnaryOp::Cos | UnaryOp::Exp | UnaryOp::Ln)
                || uses_library_functions(a)
        }
        Expr::Binary(op, a, b) => {
            (*op == BinOp::Pow && b.as_exact_int().is_none())
                || uses_library_functions(a)
                || uses_library_functions(b)
        }
    }
}

/// Replaces the bounds of the undecided cells by their place in the grid.
///
/// The plotter halves the view `depth` times, so an undecided cell is one field of a regular grid.
/// [`limits::check_view`] keeps the cells far wider than the rounding of their bounds, hence the
/// nearest grid line is the right one.
fn pack_cells(
    request: &Request,
    result: &CertifiedPlotResult,
    uses_library_functions: bool,
    fingerprint: u64,
) -> Result<Plot, Error> {
    let View {
        x_min,
        x_max,
        y_min,
        y_max,
    } = request.view;
    let n = (1u32 << request.depth) as f64;
    let index = |v: f64, lo: f64, hi: f64| {
        let exact = (v - lo) / (hi - lo) * n;
        let nearest = exact.round();
        ((exact - nearest).abs() < 0.01 && nearest >= 0.0 && nearest < n).then_some(nearest as u16)
    };
    let mut marked = Vec::with_capacity(result.active_boundary_cells);
    for cell in result
        .cells
        .iter()
        .filter(|c| c.class == CellClass::ActiveBoundary)
    {
        let place = index(cell.x0, x_min, x_max).zip(index(cell.y0, y_min, y_max));
        match place {
            Some(place) if cell.depth == request.depth => marked.push(place),
            _ => {
                return Err(Error::new(
                    ErrorKind::Internal,
                    "The cells do not lie on the expected grid.",
                ));
            }
        }
    }
    Ok(Plot {
        view: request.view,
        depth: request.depth,
        marked_share: marked.len() as f64 / (n * n),
        marked,
        excluded_tiles: result.proved_pruned_tiles as u32,
        evaluations: result.total_interval_evals as u32,
        uses_library_functions,
        fingerprint,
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

/// Packs an answer in little-endian order. The page unpacks it in `src/engine/packed.ts`.
///
/// Success: `LAYOUT`, 0, depth, number of marked cells, excluded tiles, evaluations, flags (bit 0:
/// library functions), 0 as `u32`; four bounds and the marked share as `f64`; the fingerprint as
/// `u64`; then column and row of every marked cell as `u16`.
///
/// Failure: `LAYOUT`, the error kind, the position or `u32::MAX`, the length of the message as
/// `u32`; then the message in UTF-8.
pub fn encode(answer: &Result<Plot, Error>) -> Vec<u8> {
    let mut out = Vec::new();
    let words = |values: &[u32]| {
        values
            .iter()
            .flat_map(|v| v.to_le_bytes())
            .collect::<Vec<u8>>()
    };
    match answer {
        Ok(p) => {
            out.reserve(80 + 4 * p.marked.len());
            out.extend(words(&[
                LAYOUT,
                0,
                p.depth,
                p.marked.len() as u32,
                p.excluded_tiles,
                p.evaluations,
                p.uses_library_functions as u32,
                0,
            ]));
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
        }
        Err(e) => {
            out.extend(words(&[
                LAYOUT,
                e.kind as u32,
                e.position.unwrap_or(u32::MAX),
                e.message.len() as u32,
            ]));
            out.extend(e.message.as_bytes());
        }
    }
    out
}
