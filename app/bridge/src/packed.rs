//! Packed requests and answers, all numbers little-endian. The page has the other side in
//! `src/engine/packed.ts`.
//!
//! **Request.** Seven words (`u32`): the job (1 read, 2 plot, 3 bounds of a tile, 4 sign test); the depth,
//! or the cells per side in the sign test; flags (bit 0: fingerprint, bit 1: affine method, bit 2: tiles);
//! the number of parameters; level, column and row of the tile. One word with the length of the names in
//! bytes. Four bounds of the view as `f64`, the values of the parameters as `f64`, their names in UTF-8
//! with a line feed after each, and the equation in UTF-8.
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

use crate::{
    Error, ErrorKind, Method, Plot, Request, Sign, SignTest, TileBounds, View, json, limits,
    plot_unless, read, sign_test, tile_bounds,
};

/// First word of every packed answer. It changes with the layout.
pub const LAYOUT: u32 = 0x4350_0003;

const HEAD: usize = 64;
const MAX_PARAMETERS: usize = 200;
/// A longer request is refused before memory is reserved for it.
pub const MAX_REQUEST_LENGTH: usize = HEAD + 40 * MAX_PARAMETERS + 4 * limits::MAX_EQUATION_LENGTH;

#[derive(Debug, Clone, PartialEq)]
pub enum Job<'a> {
    Read(&'a str),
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
}

pub fn unpack(bytes: &[u8]) -> Option<Job<'_>> {
    let word = |i: usize| {
        Some(u32::from_le_bytes(
            bytes.get(4 * i..4 * i + 4)?.try_into().ok()?,
        ))
    };
    let number = |at: usize| Some(f64::from_le_bytes(bytes.get(at..at + 8)?.try_into().ok()?));
    let (count, names_length) = (word(3)? as usize, word(7)? as usize);
    if bytes.len() > MAX_REQUEST_LENGTH || count > MAX_PARAMETERS {
        return None;
    }
    let names_start = HEAD + 8 * count;
    let equation_start = names_start.checked_add(names_length)?;
    let names = std::str::from_utf8(bytes.get(names_start..equation_start)?).ok()?;
    let equation = std::str::from_utf8(bytes.get(equation_start..)?).ok()?;
    let job = word(0)?;
    if job == 1 {
        return Some(Job::Read(equation));
    }
    let flags = word(2)?;
    let request = Request {
        equation,
        names: names.split_terminator('\n').collect(),
        values: (0..count)
            .map(|i| number(HEAD + 8 * i))
            .collect::<Option<_>>()?,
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
    };
    if request.names.len() != count {
        return None;
    }
    match job {
        2 => Some(Job::Plot(request)),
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
    answer_unless(bytes, &|| false).expect("nobody stops this request")
}

/// Answers a packed request, or returns `None` if `stopped` answers `true` while a plot is computed.
pub fn answer_unless(bytes: &[u8], stopped: &dyn Fn() -> bool) -> Option<Vec<u8>> {
    let packed = match unpack(bytes) {
        None => Err(Error::new(
            ErrorKind::Internal,
            "The request cannot be read.",
        )),
        Some(Job::Read(text)) => {
            let text = read(text).map_or_else(|e| error_json(&e), |f| f.to_json());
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
    };
    Some(packed.unwrap_or_else(|e| encode_error(&e)))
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

pub fn encode_error(e: &Error) -> Vec<u8> {
    let mut out = words(&[LAYOUT, e.kind as u32]);
    out.extend(error_json(e).as_bytes());
    out
}

fn error_json(e: &Error) -> String {
    let place = |p: Option<u32>| json::optional(p.map(|p| p.to_string()));
    json::object(&[
        ("ok", "false".into()),
        ("kind", (e.kind as u32).to_string()),
        ("position", place(e.position)),
        ("opening", place(e.opening)),
        ("message", json::string(&e.message)),
        ("advice", json::string(&e.advice)),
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
