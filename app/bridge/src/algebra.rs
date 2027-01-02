//! Simplified and derived equations (jobs 10 and 11).
//!
//! **To simplify** is the search of `abscissa::egraph`. Its steps are replayed and compared with a second
//! evaluation here, and a result that fails is not returned. That is a check by this program and not by
//! Lean; the certificate is for the Lean program `axioma-check`, which the application never starts.
//!
//! **A derivative** has no certificate. It is compared with dual numbers at fixed points.
//!
//! All limits count work and not time, because a module without a clock must give the same result.

mod conditions;
mod order;
mod products;

use std::f64::consts::{E, PI};

use abscissa::notation::typeset::{self, Node};
use abscissa::notation::{Names, Reading, Statement, Written, restate, written};
use abscissa::{BinOp, CostModel, Domain, Expr, Interval, RewriteCertificate, RewriteDir};
use abscissa::{
    RewriteStep, SaturationConfig, SaturationReport, SplitMix64, StopReason, Tape, UnaryOp,
};
use abscissa::{differentiate, fingerprint, is_identifier, simplify_unless};

pub use self::conditions::{Condition, Must};
use crate::formula::read_plain;
use crate::{Coordinates, Error, ErrorKind, Formula, json, read_in};

/// Largest expression that is simplified or derived, in parts of its tree. 1,000 characters can give 10,000
/// parts after functions such as `tan` are rewritten.
pub const MAX_ALGEBRA_NODES: usize = 400;
/// Largest derivative. Nobody can read a longer one.
pub const MAX_DERIVATIVE_NODES: usize = 2000;
/// Every step of a proof holds the whole expression twice, so long expressions may have fewer steps.
const MAX_PROOF_TEXT: usize = 1_000_000;
/// Points at which a derivative is compared, and the fewest that say something.
pub const COMPARED_POINTS: u32 = 64;
const FEWEST_POINTS: u32 = 8;
/// A point is not compared if rounding alone can change a value by more than this share, as for the sine of a
/// number with 20 digits, or for a value below the smallest number.
const MOST_ROUNDING: f64 = 1e-9;
/// With a larger difference at a point that is compared, the formula is wrong and not the rounding.
const MOST_DIFFERENCE: f64 = 1e-6;

/// Names that stand for π and Euler's number in a certificate, which then holds for the true numbers and not
/// for the nearest `f64`.
const CONSTANTS: [(&str, f64); 2] = [("_pi", PI), ("_e", E)];

/// An equation whose function is simplified or derived. Values of the parameters are no part of it: they stay
/// letters, so a result is true for every position of a slider.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct AlgebraRequest<'a> {
    pub equation: &'a str,
    pub coordinates: Coordinates,
}

/// A simplified equation with its steps.
#[derive(Debug, Clone, PartialEq)]
pub struct Simplified {
    /// The equation in the new form, or as it was if nothing changed.
    pub written: Written,
    /// The new form is printed differently.
    pub changed: bool,
    /// Left minus right side was simplified, not the function of `y = f(x)`.
    pub difference: bool,
    /// What can be typed and is read as this equation again, if there is such a text.
    pub text: Option<String>,
    /// From the former expression to the new one, with `_pi` and `_e`. Accepted by [`check`].
    pub certificate: RewriteCertificate,
    /// What the former expression needed to have a value and the new one does not.
    pub conditions: Vec<Condition>,
    pub report: SaturationReport,
    /// Functions that the equation has by name, such as `tan`, which the steps do not know.
    pub names: Names,
}

/// The derivative of the function of an equation.
#[derive(Debug, Clone, PartialEq)]
pub struct Derivative {
    /// dy/dx = ..., for reading.
    pub written: Written,
    /// y = ..., for the list of equations, if it can be typed.
    pub text: Option<String>,
    /// What the function needs to have a value and the formula of the derivative does not.
    pub conditions: Vec<Condition>,
    /// Points at which both methods have a value that is not mostly rounding.
    pub compared: u32,
    /// Points at which only the second method has one.
    pub without_value: u32,
    /// Largest `|a - b| / max(|a|, |b|)` over the compared points, if there are enough of them, and `|a - b|` where
    /// the formula is exactly 0.
    pub largest: Option<f64>,
}

/// What an equation says about the expression that is simplified.
enum Side {
    /// The definition of a function: `y = f`, `f = y`, `g(t) = f`.
    Function,
    /// This letter alone equals the expression, which does not contain it.
    Letter(String),
    /// Left minus right side.
    Difference,
}

fn side_of(reading: &Reading) -> (Side, &Expr) {
    let whole = &reading.expr;
    match (&reading.statement, whole) {
        (Statement::Function { .. }, _) => (Side::Function, whole),
        (Statement::Equation, Expr::Binary(BinOp::Sub, left, right)) => {
            let alone = |v: &Expr, f: &Expr| match v {
                Expr::Var(v) if !f.free_vars().contains(v) => Some(Side::Letter(v.clone())),
                _ => None,
            };
            match (alone(left, right), alone(right, left)) {
                (Some(side), _) => (side, right),
                (None, Some(side)) => (side, left),
                _ => (Side::Difference, whole),
            }
        }
        _ => (Side::Difference, whole),
    }
}

/// Name of the function and the letters by which it can be derived.
fn function_of(formula: &Formula) -> Option<(String, Vec<String>)> {
    if let Statement::Function { name, of } = &formula.reading.statement {
        return Some((name.clone(), vec![of.clone()]));
    }
    let Side::Letter(name) = side_of(&formula.reading).0 else {
        return None;
    };
    let coordinates = formula.coordinates.names();
    let others = coordinates.iter().filter(|c| **c != name);
    let others: Vec<String> = others.map(|c| c.to_string()).collect();
    (others.len() < coordinates.len()).then_some((name, others))
}

/// The letters by which the function of an equation can be derived, in the order of their numbers.
pub fn slopes(formula: &Formula) -> Vec<String> {
    function_of(formula).map_or(Vec::new(), |(_, letters)| letters)
}

/// The same statement with another expression on its side.
fn state(reading: &Reading, side: &Side, e: &Expr) -> Written {
    match side {
        Side::Function => restate(reading, e, None),
        Side::Letter(v) => restate(reading, &Expr::var(v.as_str()), Some(e)),
        Side::Difference => restate(reading, e, Some(&Expr::int(0))),
    }
}

/// A text that can be typed for the statement of [`state`]: it is read as the same equation.
fn typed(formula: &Formula, side: &Side, e: &Expr, text: &str) -> Option<String> {
    let reading = &formula.reading;
    let meant = match side {
        Side::Function => Reading {
            expr: e.clone(),
            swapped: false,
            ..reading.clone()
        }
        .implicit(),
        Side::Letter(v) => Expr::sub(Expr::var(v.as_str()), e.clone()),
        Side::Difference => Expr::sub(e.clone(), Expr::int(0)),
    };
    let meant = squares(&meant);
    let same = |text: &String| {
        read_plain(text, formula.coordinates).is_ok_and(|again| {
            let relation = |r: &Reading| match r.statement {
                Statement::Inequality(relation) => Some(relation),
                _ => None,
            };
            relation(&again.reading) == relation(reading) && squares(&again.difference) == meant
        })
    };
    // `y = t` is a curve over t. If x has just disappeared, the function must name it.
    let named = text.strip_prefix("y = ").map(|f| format!("y(x) = {f}"));
    [Some(text.to_string()), named]
        .into_iter()
        .flatten()
        .find(same)
}

/// Reads the equation and refuses what a certificate cannot hold.
fn read_checked(request: &AlgebraRequest) -> Result<Formula, Error> {
    // The second reader has proposals, which cost time.
    let formula = read_plain(request.equation, request.coordinates)
        .or_else(|_| read_in(request.equation, request.coordinates))?;
    let e = &formula.reading.expr;
    let usable = |name: &String| is_identifier(name) && !name.starts_with('_');
    if e.check_representable().is_err() || !e.free_vars().iter().all(usable) {
        let message = "This equation cannot be written into a certificate.";
        return Err(Error::new(ErrorKind::Expression, message));
    }
    let parts = side_of(&formula.reading).1.node_count();
    if parts > MAX_ALGEBRA_NODES {
        let message =
            format!("The equation has {parts} parts. This works up to {MAX_ALGEBRA_NODES}.");
        return Err(Error::new(ErrorKind::TooLarge, message));
    }
    Ok(formula)
}

/// Replaces every leaf for which `f` has something else.
fn replace(e: &Expr, f: &dyn Fn(&Expr) -> Option<Expr>) -> Expr {
    match e {
        Expr::Num(_) | Expr::Var(_) => f(e).unwrap_or_else(|| e.clone()),
        Expr::Unary(op, a) => Expr::unary(*op, replace(a, f)),
        Expr::Binary(op, a, b) => Expr::binary(*op, replace(a, f), replace(b, f)),
    }
}

/// π and e as names.
fn name_constants(e: &Expr) -> Expr {
    replace(e, &|leaf| {
        let found = CONSTANTS.iter().find(|(_, v)| *leaf == Expr::num(*v));
        found.map(|(name, _)| Expr::var(*name))
    })
}

/// The other way round, for everything that is printed or computed.
fn shown(e: &Expr) -> Expr {
    replace(e, &|leaf| match leaf {
        Expr::Var(name) => {
            let found = CONSTANTS.iter().find(|(n, _)| n == name);
            found.map(|(_, v)| Expr::num(*v))
        }
        _ => None,
    })
}

/// No letters other than the names of π and e.
fn is_constant(e: &Expr) -> bool {
    match e {
        Expr::Num(_) => true,
        Expr::Var(name) => CONSTANTS.iter().any(|(n, _)| n == name),
        Expr::Unary(_, a) => is_constant(a),
        Expr::Binary(_, a, b) => is_constant(a) && is_constant(b),
    }
}

/// `a ^ 2` as the square of a, which is printed and computed in the same way, and powers of Euler's number as
/// values of the exponential function, as which they are read.
fn squares(e: &Expr) -> Expr {
    let euler = |e: &Expr| *e == Expr::num(E);
    match e {
        Expr::Num(_) | Expr::Var(_) => e.clone(),
        Expr::Unary(UnaryOp::Square, a) if euler(a) => Expr::unary(UnaryOp::Exp, Expr::int(2)),
        Expr::Unary(op, a) => Expr::unary(*op, squares(a)),
        Expr::Binary(BinOp::Pow, a, n) if euler(a) => Expr::unary(UnaryOp::Exp, squares(n)),
        Expr::Binary(BinOp::Pow, a, n) if **n == Expr::int(2) => Expr::sq(squares(a)),
        Expr::Binary(op, a, b) => Expr::binary(*op, squares(a), squares(b)),
    }
}

/// The part of `e` at the path of a step.
fn at<'a>(e: &'a Expr, path: &[u8]) -> Option<&'a Expr> {
    path.iter().try_fold(e, |e, side| match (side, e) {
        (0, Expr::Unary(_, a) | Expr::Binary(_, a, _)) => Some(&**a),
        (1, Expr::Binary(_, _, b)) => Some(&**b),
        _ => None,
    })
}

/// Replays every step, and compares both ends with a method that does not know the rules. Equal values of the
/// second method prove nothing; different ones refute the steps.
pub fn check(certificate: &RewriteCertificate) -> Result<(), Error> {
    let RewriteCertificate {
        original,
        optimized,
        ..
    } = certificate;
    let agree = |seed| {
        let print = fingerprint(original, seed);
        print.is_some() && print == fingerprint(optimized, seed)
    };
    if certificate.check_locally().is_ok() && (1..=3).all(agree) {
        return Ok(());
    }
    let message = "The steps of the simplification do not check, so there is no result.";
    Err(Error::new(ErrorKind::Internal, message))
}

/// Searches for a shorter form and checks the steps.
fn shorter(
    e: &Expr,
    stopped: &dyn Fn() -> bool,
) -> Result<Option<(RewriteCertificate, SaturationReport)>, Error> {
    let length = e.to_sexpr().map_or(MAX_PROOF_TEXT, |text| text.len());
    let config = SaturationConfig {
        max_proof_steps: (MAX_PROOF_TEXT / length.max(1)).clamp(100, 2000),
        ..SaturationConfig::default()
    };
    let search = |e: &Expr| simplify_unless(e, CostModel::AstSize, &config, &mut || !stopped());
    let mut found = search(e);
    if found.as_ref().is_some_and(|(c, _)| has_rounded_sum(c)) {
        // 1.1 - 1 is exactly 0.10000000000000009 for the numbers of the computer, and nobody means that. Under
        // a name, such a number cannot be added. The steps are as good for the number itself.
        let mut decimals = Vec::new();
        found = search(&hide_decimals(e, &mut decimals)).map(|(certificate, report)| {
            let shown = |e: &Expr| {
                replace(e, &|leaf| match leaf {
                    Expr::Var(name) => {
                        let number: usize = name.strip_prefix(DECIMAL)?.parse().ok()?;
                        decimals.get(number).cloned()
                    }
                    _ => None,
                })
            };
            let steps = certificate.steps.iter().map(|s| RewriteStep {
                before: shown(&s.before),
                after: shown(&s.after),
                ..s.clone()
            });
            let certificate = RewriteCertificate {
                original: shown(&certificate.original),
                optimized: shown(&certificate.optimized),
                steps: steps.collect(),
            };
            (certificate, report)
        });
    }
    if let Some((certificate, _)) = &found {
        check(certificate)?;
    }
    Ok(found)
}

/// Name of a decimal number during a search.
const DECIMAL: &str = "_n";

/// The numbers that are no multiples of a power of 1/2 with few digits, under names.
fn hide_decimals(e: &Expr, decimals: &mut Vec<Expr>) -> Expr {
    let mut all = numbers(e);
    all.retain(|v| (v * 1024.0).fract() != 0.0);
    decimals.extend(all.into_iter().map(Expr::num));
    replace(e, &|leaf| {
        let number = decimals.iter().position(|d| d == leaf)?;
        Some(Expr::var(format!("{DECIMAL}{number}")))
    })
}

fn numbers(e: &Expr) -> Vec<f64> {
    match e {
        Expr::Num(v) => vec![*v],
        Expr::Var(_) => Vec::new(),
        Expr::Unary(_, a) => numbers(a),
        Expr::Binary(_, a, b) => [numbers(a), numbers(b)].concat(),
    }
}

/// The result has a number with so many digits that it shows the rounding of decimal numbers.
fn has_rounded_sum(c: &RewriteCertificate) -> bool {
    let digits = |v: &f64| {
        let text = format!("{v:e}");
        let digits = text.split('e').next().unwrap_or_default();
        digits.chars().filter(char::is_ascii_digit).count()
    };
    let known = numbers(&c.original);
    let most = known.iter().map(digits).max().unwrap_or(0).max(12);
    numbers(&c.optimized).iter().any(|v| digits(v) > most)
}

/// Simplifies an equation. `None` if `stopped` answered `true`.
pub fn simplify(
    request: &AlgebraRequest,
    stopped: &dyn Fn() -> bool,
) -> Result<Option<Simplified>, Error> {
    let formula = read_checked(request)?;
    let reading = &formula.reading;
    let (side, e) = side_of(reading);
    check_value(e)?;
    let Some((mut certificate, report)) = shorter(&name_constants(e), stopped)? else {
        return Ok(None);
    };
    let looks_new = |c: &RewriteCertificate| {
        typeset::expression(&shown(&c.original)) != typeset::expression(&shown(&c.optimized))
    };
    let mut changed = looks_new(&certificate);
    if changed {
        certificate = order::put_in_order(certificate).shortened();
        check(&certificate)?;
        changed = looks_new(&certificate);
    }
    let difference = matches!(side, Side::Difference);
    if !changed {
        let text = match side {
            Side::Function => typed(&formula, &side, e, &reading.text),
            // Both sides as they were typed.
            _ => Some(reading.text.clone()).filter(|text| {
                read_plain(text, formula.coordinates)
                    .is_ok_and(|again| squares(&again.difference) == squares(&formula.difference))
            }),
        };
        return Ok(Some(Simplified {
            written: Written {
                text: reading.text.clone(),
                latex: reading.latex.clone(),
                tree: typeset::statement(reading),
            },
            changed,
            difference,
            text,
            certificate,
            conditions: Vec::new(),
            report,
            names: Names::default(),
        }));
    }
    let result = shown(&certificate.optimized);
    // 1/(x - x) shows only here that it has no value.
    check_value(&result)?;
    let written = state(reading, &side, &result);
    Ok(Some(Simplified {
        changed,
        difference,
        text: typed(&formula, &side, &result, &written.text),
        written,
        conditions: conditions::erased(&certificate, shown),
        certificate,
        report,
        names: reading.names(),
    }))
}

/// Refuses a formula that has a value nowhere, such as x/0. That is a statement about the formula with all numbers in
/// the places of its letters. A condition such as -1 > 0 would not do: it is enough for (-1)^t and not necessary.
fn check_value(e: &Expr) -> Result<(), Error> {
    let names = e.free_vars();
    let names: Vec<&str> = names.iter().map(String::as_str).collect();
    let nowhere = Tape::try_compile(e, &names).is_ok_and(|tape| {
        let all = vec![Interval::entire(); names.len()];
        tape.eval_interval_decorated(&all).2 == Domain::Nowhere
    });
    if nowhere {
        let message = "The formula has no value.";
        return Err(Error::new(ErrorKind::Expression, message));
    }
    Ok(())
}

/// Derives the function of an equation by the letter with this number in [`slopes`]. `None` if `stopped`
/// answered `true`.
pub fn derivative(
    request: &AlgebraRequest,
    variable: u32,
    stopped: &dyn Fn() -> bool,
) -> Result<Option<Derivative>, Error> {
    let formula = read_checked(request)?;
    let function = function_of(&formula);
    let Some((name, letters, letter)) = function.and_then(|(name, letters)| {
        let letter = letters.get(variable as usize)?.clone();
        Some((name, letters, letter))
    }) else {
        let message = "There is a derivative for y = f(x), x = f(y) and z = f(x, y).";
        return Err(Error::new(ErrorKind::Expression, message));
    };
    let (side, e) = side_of(&formula.reading);
    check_value(e)?;
    if stopped() {
        return Ok(None);
    }
    let Some(slope) = slope(e, &letter, stopped)? else {
        return Ok(None);
    };
    let (compared, without_value, largest) = compare(e, &slope, &letter)?;
    if without_value >= FEWEST_POINTS && compared < FEWEST_POINTS {
        let message = "No usable formula for this derivative.";
        return Err(Error::new(ErrorKind::Expression, message));
    }
    let equation = state(&formula.reading, &side, &slope);
    Ok(Some(Derivative {
        written: as_quotient(
            &name,
            &letter,
            letters.len() > 1,
            formula.reading.names().written(&slope),
        ),
        text: typed(&formula, &side, &slope, &equation.text),
        conditions: conditions::lost(e, &slope),
        compared,
        without_value,
        largest: (compared >= FEWEST_POINTS).then_some(largest),
    }))
}

/// A formula for the derivative of `e`.
fn slope(e: &Expr, letter: &str, stopped: &dyn Fn() -> bool) -> Result<Option<Expr>, Error> {
    // The engine would round constants: 1/3, sin 2 and 2 pi become names while it works.
    let mut constants = Vec::new();
    let protected = protect(&name_constants(e), &mut constants);
    let raw = put_back(&differentiate(&protected, letter), &constants);
    if stopped() {
        return Ok(None);
    }
    let raw = products::tidy(&raw);
    let parts = raw.node_count();
    if parts > MAX_DERIVATIVE_NODES {
        let message =
            format!("The derivative has {parts} parts. The limit is {MAX_DERIVATIVE_NODES}.");
        return Err(Error::new(ErrorKind::TooLarge, message));
    }
    if parts > MAX_ALGEBRA_NODES {
        return Ok(Some(shown(&raw)));
    }
    let Some((found, _)) = shorter(&raw, stopped)? else {
        return Ok(None);
    };
    let tidy = RewriteCertificate::identity(&products::tidy(&found.optimized));
    let ordered = order::put_in_order(tidy);
    check(&ordered)?;
    Ok(Some(shown(&ordered.optimized)))
}

/// Names for a constant and for 1 by a constant. No letter of an equation begins like this.
const CONSTANT: &str = "_c";
const INVERSE: &str = "_d";

/// The constants in place of their names.
fn put_back(e: &Expr, constants: &[Expr]) -> Expr {
    let named = |e: &Expr, kind: &str| match e {
        Expr::Var(name) => {
            let number: usize = name.strip_prefix(kind)?.parse().ok()?;
            constants.get(number).cloned()
        }
        _ => None,
    };
    match e {
        Expr::Num(_) | Expr::Var(_) => match (named(e, CONSTANT), named(e, INVERSE)) {
            (Some(c), _) => c,
            (_, Some(c)) => Expr::div(Expr::int(1), c),
            _ => e.clone(),
        },
        Expr::Unary(op, a) => Expr::unary(*op, put_back(a, constants)),
        Expr::Binary(op, a, b) => {
            let inverse = if *op == BinOp::Mul {
                named(a, INVERSE)
            } else {
                None
            };
            let b = put_back(b, constants);
            match inverse {
                Some(c) => Expr::div(b, c),
                None => Expr::binary(*op, put_back(a, constants), b),
            }
        }
    }
}

/// Gives every largest part without a letter a name. Only 0, 1 and whole exponents stay, with which the rules
/// for derivatives compute exactly.
fn protect(e: &Expr, constants: &mut Vec<Expr>) -> Expr {
    let mut name = |kind: &str, c: &Expr| {
        let known = constants.iter().position(|k| k == c);
        let number = known.unwrap_or_else(|| {
            constants.push(c.clone());
            constants.len() - 1
        });
        Expr::var(format!("{kind}{number}"))
    };
    if is_constant(e) {
        return match e {
            e if e.is_zero() || e.is_one() => e.clone(),
            _ => name(CONSTANT, e),
        };
    }
    match e {
        Expr::Num(_) | Expr::Var(_) => e.clone(),
        Expr::Unary(op, a) => Expr::unary(*op, protect(a, constants)),
        // u/c as (1/c) u, because the rule for quotients would write c^2.
        Expr::Binary(BinOp::Div, a, c) if is_constant(c) => {
            let inverse = name(INVERSE, c);
            Expr::mul(inverse, protect(a, constants))
        }
        Expr::Binary(BinOp::Pow, a, n)
            if n.as_exact_int()
                .is_some_and(|n| n.abs() <= products::MOST_POWER) =>
        {
            Expr::pow(protect(a, constants), (**n).clone())
        }
        Expr::Binary(op, a, b) => {
            let a = protect(a, constants);
            Expr::binary(*op, a, protect(b, constants))
        }
    }
}

/// Compares a derivative with dual numbers, which use no formula for it, where rounding allows that. Returns
/// the number of compared points, of points at which only the dual number has a value, and the largest difference.
/// An error if they differ.
fn compare(f: &Expr, slope: &Expr, letter: &str) -> Result<(u32, u32, f64), Error> {
    const COORDINATES: [&str; 4] = ["x", "y", "z", "t"];
    let parameters = f.free_vars();
    let parameters = parameters
        .iter()
        .map(String::as_str)
        .filter(|n| !COORDINATES.contains(n));
    let mut names: Vec<&str> = COORDINATES.into_iter().chain(parameters).collect();
    if !names.contains(&letter) {
        names.push(letter);
    }
    let by = names.iter().position(|n| *n == letter).unwrap_or(0);
    let tape = |e: &Expr| {
        let too_large = "The equation has too many different terms.";
        Tape::try_compile(e, &names).map_err(|_| Error::new(ErrorKind::TooLarge, too_large))
    };
    let (f, slope) = (tape(f)?, tape(slope)?);
    // The bits of the numbers are made here and not by functions of a library, so that every system has the
    // same points: sizes from 1/64 to 2048 for coordinates and from 1/8 to 16 for parameters, both signs.
    let mut random = SplitMix64::new(0x4341_5254);
    let (mut compared, mut without_value, mut largest, mut differs) = (0, 0, 0f64, false);
    for _ in 0..COMPARED_POINTS {
        let point: Vec<f64> = (0..names.len())
            .map(|i| {
                let bits = random.next_u64();
                let size = match i < COORDINATES.len() {
                    true => (bits >> 1) % 17 + 1023 - 6,
                    false => (bits >> 1) % 7 + 1023 - 3,
                };
                f64::from_bits((bits & 1) << 63 | size << 52 | bits >> 12)
            })
            .collect();
        let (dual, value) = (f.eval_dual(&point, by), slope.eval_scalar(&point));
        if !(dual.val.is_finite() && dual.der.is_finite()) {
            continue;
        }
        if !value.is_finite() {
            without_value += 1;
            continue;
        }
        let at: Vec<Interval> = point.iter().map(|v| Interval::point(*v)).collect();
        let (of_slope, _, defined) = slope.eval_interval_decorated(&at);
        let (of_f, _, also) = f.eval_interval_decorated(&at);
        // An error of the function counts for its slope as if it came from a step as wide as the coordinate. Then the
        // value must be so large that rounding cannot hide a wrong one.
        let needed = of_slope.width().max(of_f.width() / point[by].abs()) / MOST_ROUNDING;
        let size = value.abs().max(dual.der.abs());
        // A formula that is exactly 0 has no size. It agrees with a slope that is only rounding, unless the function
        // itself is below the smallest number, for then every slope is 0.
        let is_zero = of_slope.lo == 0.0 && of_slope.hi == 0.0;
        let vanishes = of_f.width() > 0.0 && of_f.lo.abs().max(of_f.hi.abs()) < f64::MIN_POSITIVE;
        let says_something = if is_zero {
            !vanishes
        } else {
            size > 0.0 && size >= needed
        };
        if [defined, also] != [Domain::Everywhere; 2] || !says_something {
            continue;
        }
        compared += 1;
        if size > 0.0 {
            let share = (value / size - dual.der / size).abs();
            largest = largest.max(if is_zero { size } else { share });
            differs |= share * (size / size.max(needed)) > MOST_DIFFERENCE;
        }
    }
    if differs {
        let message = "The derivative differs from a second method, so there is no result.";
        return Err(Error::new(ErrorKind::Internal, message));
    }
    Ok((compared, without_value, largest))
}

/// `dy/dx = formula`, or with ∂ if there are several letters.
fn as_quotient(name: &str, letter: &str, partial: bool, formula: Written) -> Written {
    let sign = if partial { "∂" } else { "d" };
    let d = |name: &str| match typeset::expression(&Expr::var(name)) {
        Node::Name { base, index } => Node::Name {
            base: format!("{sign}{base}"),
            index,
        },
        other => other,
    };
    let d_latex = |name: &str| {
        let sign = if partial { "\\partial " } else { "d" };
        format!("{sign}{}", written(&Expr::var(name)).latex)
    };
    Written {
        text: format!("{sign}{name}/{sign}{letter} = {}", formula.text),
        latex: format!(
            "\\frac{{{}}}{{{}}} = {}",
            d_latex(name),
            d_latex(letter),
            formula.latex
        ),
        tree: Node::Row(vec![
            Node::Fraction(Box::new(d(name)), Box::new(d(letter))),
            Node::Sign("="),
            formula.tree,
        ]),
    }
}

impl Condition {
    /// The condition as it is printed.
    pub fn tree(&self) -> Node {
        let sign = match self.must {
            Must::NotZero => "≠",
            Must::Positive => ">",
            Must::NotNegative => "≥",
        };
        let zero = Node::Number("0".into());
        Node::Row(vec![typeset::expression(&self.of), Node::Sign(sign), zero])
    }
}

/// The members that both results have.
fn members(
    text: &Option<String>,
    written: &Written,
    conditions: &[Condition],
) -> Vec<(&'static str, String)> {
    let conditions = conditions.iter().map(|c| json::node(&c.tree()));
    vec![
        ("text", json::optional(text.as_deref().map(json::string))),
        ("latex", json::string(&written.latex)),
        ("tree", json::node(&written.tree)),
        ("conditions", json::list(conditions)),
    ]
}

/// A step that changes the printed formula.
#[derive(Debug, Clone, PartialEq)]
pub struct Step {
    pub rule: &'static str,
    /// The expression after the step.
    pub tree: Node,
    /// The rule in the direction of the step, or `None` for arithmetic.
    pub identity: Option<Node>,
}

impl Simplified {
    /// The steps that change the printed formula. None if the result is printed like the equation.
    pub fn steps(&self) -> Vec<Step> {
        let mut steps = Vec::new();
        if !self.changed {
            return steps;
        }
        let print = |e: &Expr| self.names.typeset(&shown(e));
        let mut before = print(&self.certificate.original);
        for step in &self.certificate.steps {
            let tree = print(&step.after);
            if tree == before {
                continue;
            }
            before = tree.clone();
            let identity = step.rule.identity().map(|(left, right)| {
                let (from, to) = match step.dir {
                    RewriteDir::Forward => (left, right),
                    RewriteDir::Backward => (right, left),
                };
                let sides = [typeset::expression(&from), typeset::expression(&to)];
                let [from, to] = sides;
                Node::Row(vec![from, Node::Sign("="), to])
            });
            steps.push(Step {
                rule: step.rule.lean_name(),
                tree,
                identity,
            });
        }
        steps
    }

    /// The certificate as `axioma-check` reads it. Empty if nothing changed.
    pub fn certificate_text(&self) -> String {
        match self.changed {
            // Every name and number was checked before the search.
            true => self.certificate.to_axioma_format().unwrap_or_default(),
            false => String::new(),
        }
    }

    pub fn to_json(&self) -> String {
        let stop = match self.report {
            r if r.proof_limit_reached => "proof",
            r => match r.stop_reason {
                StopReason::Saturated => "saturated",
                StopReason::NodeLimit | StopReason::IterationLimit => "limit",
                StopReason::Unsupported => "unsupported",
            },
        };
        let certificate_steps = match self.changed {
            true => self.certificate.steps.len(),
            false => 0,
        };
        let steps = self.steps().into_iter().map(|s| {
            json::object(&[
                ("rule", json::string(s.rule)),
                ("tree", json::node(&s.tree)),
                (
                    "identity",
                    json::optional(s.identity.as_ref().map(json::node)),
                ),
            ])
        });
        let mut all = members(&self.text, &self.written, &self.conditions);
        all.extend([
            ("changed", self.changed.to_string()),
            ("difference", self.difference.to_string()),
            ("stop", json::string(stop)),
            ("certificateSteps", certificate_steps.to_string()),
            ("steps", json::list(steps)),
            ("certificate", json::string(&self.certificate_text())),
        ]);
        json::object(&all)
    }
}

impl Derivative {
    pub fn to_json(&self) -> String {
        let largest = self.largest.map(|v| format!("{v:?}"));
        let mut all = members(&self.text, &self.written, &self.conditions);
        all.extend([
            ("points", COMPARED_POINTS.to_string()),
            ("compared", self.compared.to_string()),
            ("withoutValue", self.without_value.to_string()),
            ("largest", json::optional(largest)),
        ]);
        json::object(&all)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The rules make no wrong derivative that a test could ask for, so wrong ones are given to the comparison.
    #[test]
    fn a_wrong_derivative_is_noticed() {
        let plain = |text: &str| {
            let formula = read_plain(&format!("y = {text}"), Coordinates::Plane);
            formula.unwrap().reading.expr
        };
        for (f, right, wrong) in [
            ("x^3", "3x^2", "3x^2 + 1e-4"),
            ("sin x", "cos x", "-cos x"),
            ("a x^2", "2a x", "2x"),
            ("ln x", "1/x", "1/|x| + 0.00001"),
            ("max(x, 0)", "(1 + x/|x|)/2", "1"),
        ] {
            let (compared, without_value, largest) =
                compare(&plain(f), &plain(right), "x").unwrap();
            assert!(compared >= FEWEST_POINTS && without_value == 0, "{f}");
            assert!(largest < 1e-13, "{f}");
            let error = compare(&plain(f), &plain(wrong), "x").unwrap_err();
            assert!(error.message.contains("differs"), "{f}");
        }
    }

    /// The same for values that are so small that every difference was below the limit.
    #[test]
    fn a_wrong_derivative_of_a_small_function_is_noticed_or_not_compared() {
        let plain = |text: &str| {
            let formula = read_plain(&format!("y = {text}"), Coordinates::Plane);
            formula.unwrap().reading.expr
        };
        let result = |f: &str, slope: &str| compare(&plain(f), &plain(slope), "x");
        for (f, right, wrong) in [
            ("10^-9 sin x", "10^-9 cos x", "0"),
            ("10^-9 sin x", "10^-9 cos x", "10^-9 sin x"),
            ("10^-300 x^2", "2*10^-300 x", "10^-300 x"),
            ("(x + 1)^2 - x^2 - 2x", "0", "10^-3"),
        ] {
            assert!(result(f, right).unwrap().0 > 50, "{f}");
            assert!(result(f, wrong).is_err(), "{f}");
        }
        // Nothing but zeros below the smallest number: no point says anything.
        for slope in ["-2x e^(-10^9 - x^2)", "e^(-10^9 - x^2)", "0"] {
            assert_eq!(result("e^(-10^9 - x^2)", slope).unwrap().0, 0, "{slope}");
        }
    }
}
