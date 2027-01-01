//! The search for laws in measured pairs (job 9).
//!
//! A request is described in `packed.rs`. The answer is JSON; `LawsResult` in `src/engine/types-laws.ts` says
//! what its numbers mean. In `laws` stand at most as many as were asked for, the best first. `outcome` is
//! `none` if nothing could be fitted, `undescribed` if the first law does not describe the data, `constant` if
//! it does not contain x, and else `law`.

use abscissa::notation::{self, typeset};
use cartesian_shapes::Refusal;
use cartesian_shapes::laws::{self as engine, Pairs, signs};

use crate::formula::notation_of;
use crate::packed::Packed;
use crate::{Error, ErrorKind, json};

pub mod stored;

pub const LEAST_PAIRS: usize = 5;
/// Most pairs in one search. More are refused, never thinned out.
pub const MOST_PAIRS: usize = 10_000;
/// Most laws in an answer.
pub const MOST_LAWS: u32 = 50;
const USUAL_LAWS: u32 = 10;
/// The engine takes deviations below 2e-6 of the largest |y| for rounding and no longer compares laws by them. Near
/// that limit the first law can be a constant although y clearly depends on x. This is 2.5 times the limit.
const UNRESOLVED: f64 = 5e-6;
/// What a law has to explain there all the same. With uncertainties the engine compares the laws by these and not by
/// its limit, but a law that explains less than 90 % would come without its sign.
const RESOLVED_SHARE: f64 = 0.9999;
const RESOLVED_SHARE_WEIGHTED: f64 = 0.9;
/// Bytes before the columns of a request.
pub(crate) const HEAD: usize = 32;

/// What a search has found.
#[derive(Debug, Clone, PartialEq)]
pub struct Found {
    pub found: engine::Found,
    /// The uncertainties were given.
    pub weighted: bool,
    /// The printed equations of the laws, in their order, and that of the law without the suspected pair.
    trees: Vec<String>,
    suspect_tree: Option<String>,
}

/// Searches for laws. `packed` is the whole request; its columns may start at an odd address. `progress`
/// receives numbers from 0 to 1. `None` if `stopped` answered `true`.
pub fn search(
    packed: &[u8],
    stopped: &dyn Fn() -> bool,
    progress: &dyn Fn(f64),
) -> Result<Option<Found>, Error> {
    let (columns, keep) = columns(packed)?;
    let pairs = Pairs {
        x: &columns[0],
        y: &columns[1],
        sigma: columns.get(2).map(Vec::as_slice),
    };
    check(&pairs)?;
    let Some(found) = engine::search(&pairs, keep, stopped, progress).map_err(refused)? else {
        return Ok(None);
    };
    if unresolved(&found, &pairs) {
        return Err(data(
            "The values of y differ too little for their size. Subtract a constant from all of them.",
        ));
    }
    Ok(Some(Found {
        weighted: pairs.sigma.is_some(),
        trees: found
            .laws
            .iter()
            .map(|law| tree(&law.shown))
            .collect::<Result<_, _>>()?,
        suspect_tree: found.suspect.as_ref().map(|s| tree(&s.shown)).transpose()?,
        found,
    }))
}

/// The columns of a request, and the most laws that are wanted.
fn columns(packed: &[u8]) -> Result<(Vec<Vec<f64>>, u32), Error> {
    let request = Packed(packed);
    let word = |i| {
        let unreadable = || Error::new(ErrorKind::Internal, "The request cannot be read.");
        request.word(i).ok_or_else(unreadable)
    };
    let (kind, flags, keep, rows) = (word(1)?, word(2)?, word(3)?, word(4)? as usize);
    let rest = [word(5)?, word(6)?, word(7)?];
    let count = 2 + (flags & 1) as usize;
    if rows > MOST_PAIRS {
        return Err(data("At most 10,000 points fit."));
    }
    let length = HEAD + 8 * rows * count;
    if kind != 0 || flags > 1 || keep > MOST_LAWS || rest != [0; 3] || packed.len() != length {
        return Err(Error::new(
            ErrorKind::Internal,
            "The request cannot be read.",
        ));
    }
    let column = |c| request.numbers(HEAD + 8 * rows * c, rows);
    let columns = (0..count).map(column).collect::<Option<_>>();
    let keep = if keep == 0 { USUAL_LAWS } else { keep };
    Ok((columns.expect("the length was compared"), keep))
}

fn data(message: &str) -> Error {
    Error::new(ErrorKind::Data, message)
}

/// The engine refuses the same, but does not say in which row.
fn check(pairs: &Pairs) -> Result<(), Error> {
    let Pairs { x, y, sigma } = *pairs;
    if x.len() < LEAST_PAIRS {
        return Err(data("At least 5 points are needed."));
    }
    let at = |message, row: usize| Error {
        position: Some(row as u32),
        ..data(message)
    };
    let sigma = sigma.unwrap_or(&[]);
    let finite = |i: usize| {
        x[i].is_finite() && y[i].is_finite() && sigma.get(i).is_none_or(|s| s.is_finite())
    };
    if let Some(row) = (0..x.len()).find(|i| !finite(*i)) {
        return Err(at("A number is missing or not finite.", row));
    }
    if let Some(row) = sigma.iter().position(|s| *s <= 0.0) {
        return Err(at("An uncertainty has to be positive.", row));
    }
    if x.iter().all(|v| *v == x[0]) {
        return Err(data("All x are equal."));
    }
    if y.iter().all(|v| *v == 0.0) {
        return Err(data("All y are zero."));
    }
    Ok(())
}

/// The deviations of the first law are a noticeable part of the variation of y, and the engine took them for rounding.
fn unresolved(found: &engine::Found, pairs: &Pairs) -> bool {
    let share = match pairs.sigma {
        None => RESOLVED_SHARE,
        Some(_) => RESOLVED_SHARE_WEIGHTED,
    };
    let largest = pairs.y.iter().fold(0.0, |m: f64, y| m.max(y.abs()));
    found
        .laws
        .first()
        .is_some_and(|law| law.misfit < UNRESOLVED * largest && law.explained < share)
}

fn refused(refusal: Refusal) -> Error {
    match refusal {
        Refusal::OutOfMemory => {
            Error::new(ErrorKind::Memory, "The device has not enough free memory.")
        }
        Refusal::Invalid(reason) => {
            let mut letters = reason.chars();
            let first = letters.next().map(|c| c.to_ascii_uppercase());
            data(&format!(
                "{}{}.",
                first.unwrap_or_default(),
                letters.as_str()
            ))
        }
        other => Error::new(
            ErrorKind::Internal,
            format!("The search for laws failed: {other:?}"),
        ),
    }
}

/// The equation y = `law` as the page prints it.
fn tree(law: &str) -> Result<String, Error> {
    let text = equation(law);
    let reading = notation::read(&text, notation_of(&text)).map_err(|e| {
        let message = format!("The law {law} cannot be read: {}", e.message);
        Error::new(ErrorKind::Internal, message)
    })?;
    Ok(json::node(&typeset::statement(&reading)))
}

fn equation(law: &str) -> String {
    format!("y = {law}")
}

/// Digits that read back to the same number; `null` for what is no number.
fn number(value: f64) -> String {
    json::optional(value.is_finite().then(|| format!("{value:?}")))
}

fn numbers(values: &[f64]) -> String {
    json::list(values.iter().copied().map(number))
}

impl Found {
    pub fn outcome(&self) -> &'static str {
        match &self.found {
            f if f.laws.is_empty() => "none",
            f if !f.described => "undescribed",
            f if f.signs & signs::CONSTANT != 0 => "constant",
            _ => "law",
        }
    }

    pub fn to_json(&self) -> String {
        let f = &self.found;
        let laws = f.laws.iter().zip(&self.trees).enumerate();
        let law = |(i, (law, tree)): (usize, (&engine::Law, &String))| {
            json::object(&[
                ("structure", json::string(&law.structure)),
                ("origin", json::string(&law.origin)),
                ("tree", tree.clone()),
                ("text", json::string(&equation(&law.shown))),
                ("equation", json::string(&equation(&law.precise))),
                ("letters", json::string(&equation(&law.letters))),
                ("constants", numbers(&law.constants)),
                ("residuals", numbers(&law.residuals)),
                ("deviation", number(law.misfit)),
                ("explained", number(law.explained)),
                ("chiSquared", number(law.chi_squared)),
                ("score", number(law.score)),
                // The list is in the order of the score, and `close` counts from its start.
                ("close", (i < f.close as usize).to_string()),
            ])
        };
        let suspect = f.suspect.as_ref().zip(self.suspect_tree.as_ref());
        json::object(&[
            ("outcome", json::string(self.outcome())),
            ("weighted", self.weighted.to_string()),
            ("signs", f.signs.to_string()),
            ("close", f.close.to_string()),
            ("fitted", f.fitted.to_string()),
            ("offset", number(f.offset)),
            ("state", json::string(engine::source())),
            ("notice", json::string(&f.notice)),
            ("laws", json::list(laws.map(law))),
            (
                "suspect",
                json::optional(suspect.map(|(s, tree)| {
                    json::object(&[
                        ("index", s.index.to_string()),
                        ("x", number(s.x)),
                        ("y", number(s.y)),
                        ("tree", tree.clone()),
                        ("equation", json::string(&equation(&s.precise))),
                    ])
                })),
            ),
        ])
    }
}
