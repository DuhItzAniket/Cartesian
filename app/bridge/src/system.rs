//! Systems of ordinary differential equations as text, one statement per line: `x'' = -k x`, `x(0) = 1`,
//! `E = x'^2/2 + k x^2/2`, `y >= 0`.
//!
//! - **Statements** are separated by a line feed, a semicolon, or a comma after which another relation follows.
//!   Lines that start with `#` are skipped.
//! - A **derivative** on the left side makes a name an unknown: `x'`, `x''(t)`, `dx/dt`, `d^2x/dt^2`, `\dot{x}`.
//!   An equation of order n gives the states x, x', ... The highest derivative can be used on other right sides.
//! - `x'(0) = 1` is a **start value**. One that is missing becomes a parameter with the name `x'(0)`.
//! - `name = ...` is a **definition**. One that depends on an unknown or on the time is a quantity, which is
//!   computed along the run; every other one is a constant.
//! - A **condition** such as `y >= 0` ends the run where it stops being true.
//! - The **independent variable** is t. It is x if a derivative says so, or if x is no unknown and occurs while t
//!   does not, as in `y' = x - y`.
//!
//! All other letters are parameters. Fields, `u_t = u_xx`, are refused; the word is kept free for them.

use std::collections::HashMap;

use abscissa::ast::{BinOp, is_identifier};
use abscissa::notation::typeset::{self, Node};
use abscissa::notation::{self, Notation, Reading, Relation, Rewrite};
use abscissa::{Expr, Tape};

use crate::formula::{collect, notation_of};
use crate::space::with_products;
use crate::{Error, ErrorKind, json, limits};

/// Longest text of a system, in characters.
pub const MOST_TEXT: usize = 16_000;
pub const MOST_STATEMENTS: usize = 64;
/// Most unknowns after the reduction to first order.
pub const MOST_STATES: usize = 64;
pub const MOST_ORDER: u32 = 4;
pub const MOST_QUANTITIES: usize = 16;
pub const MOST_CONDITIONS: usize = 4;
/// As many as a packed request can hold.
pub const MOST_PARAMETERS: usize = 200;
/// Deepest tree after definitions are put in. The stack of the WebAssembly module holds more.
const MOST_DEPTH: usize = 1000;
/// Largest tree after powers are written as products.
const MOST_PRODUCTS: u64 = 50_000;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Role {
    /// Of this unknown.
    Derivative {
        name: String,
        order: u32,
    },
    /// Of the derivative with this order, 0 for the unknown itself.
    Start {
        name: String,
        order: u32,
    },
    Definition {
        name: String,
    },
    Condition,
}

/// One line as it was understood.
#[derive(Debug, Clone, PartialEq)]
pub struct Statement {
    pub role: Role,
    /// Counted from 0.
    pub line: u32,
    /// In the whole text, in UTF-16 units.
    pub position: u32,
    pub tree: Node,
    pub text: String,
    pub latex: String,
    pub warnings: Vec<(u32, String)>,
}

#[derive(Debug, Clone, PartialEq)]
pub struct State {
    /// Such as `x'`.
    pub name: String,
    /// Such as `x`.
    pub of: String,
    pub order: u32,
    /// Contains parameters only.
    pub start: Option<Expr>,
    /// The parameter that gives the start value if no line does.
    pub letter: Option<String>,
    /// Its derivative, in the independent variable, the states and the parameters.
    pub rate: Expr,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Quantity {
    pub name: String,
    pub value: Expr,
}

#[derive(Debug, Clone, PartialEq)]
pub struct System {
    pub independent: &'static str,
    /// Where the run begins.
    pub from: f64,
    pub statements: Vec<Statement>,
    pub states: Vec<State>,
    pub quantities: Vec<Quantity>,
    /// The run lasts while all of them are positive.
    pub conditions: Vec<Expr>,
    /// Sorted, then those of the missing start values in the order of the states.
    pub parameters: Vec<String>,
    rewrites: Vec<Rewrite>,
}

/// The start of a word of the text, for errors.
#[derive(Debug, Clone, Copy)]
struct Place {
    line: u32,
    /// In the whole text, in characters.
    at: usize,
}

struct Source {
    chars: Vec<char>,
}

impl Source {
    fn refuse(
        &self,
        place: Place,
        kind: ErrorKind,
        message: impl Into<String>,
        advice: impl Into<String>,
    ) -> Error {
        Error {
            position: Some(self.utf16(place.at)),
            line: Some(place.line),
            advice: advice.into(),
            ..Error::new(kind, message)
        }
    }

    fn system(&self, place: Place, message: impl Into<String>, advice: impl Into<String>) -> Error {
        self.refuse(place, ErrorKind::System, message, advice)
    }

    fn utf16(&self, characters: usize) -> u32 {
        self.chars[..characters]
            .iter()
            .map(|c| c.len_utf16() as u32)
            .sum()
    }
}

/// A piece of the text without spaces at its ends.
#[derive(Debug, Clone, Copy)]
struct Piece {
    line: u32,
    start: usize,
    end: usize,
}

impl Piece {
    fn place(&self) -> Place {
        Place {
            line: self.line,
            at: self.start,
        }
    }

    /// The part of this piece from one character to another, without spaces at its ends.
    fn part(&self, chars: &[char], mut start: usize, mut end: usize) -> Piece {
        while start < end && chars[start].is_whitespace() {
            start += 1;
        }
        while start < end && chars[end - 1].is_whitespace() {
            end -= 1;
        }
        Piece {
            line: self.line,
            start,
            end,
        }
    }
}

/// Signs that stand outside of brackets, with their place.
fn outside(chars: &[char], start: usize, end: usize) -> Vec<(usize, char)> {
    let (mut found, mut depth, mut i) = (Vec::new(), 0usize, start);
    while i < end {
        match chars[i] {
            '(' | '[' | '{' => depth += 1,
            ')' | ']' | '}' => depth = depth.saturating_sub(1),
            '\\' => {
                let word: String = chars[i + 1..end]
                    .iter()
                    .take_while(|c| c.is_ascii_alphabetic())
                    .collect();
                match word.as_str() {
                    // A space or a visible brace.
                    "" => {
                        match chars.get(i + 1) {
                            Some('{') => depth += 1,
                            Some('}') => depth = depth.saturating_sub(1),
                            _ => {}
                        }
                        i += 1;
                    }
                    "le" | "leq" | "leqslant" | "lt" if depth == 0 => found.push((i, '<')),
                    "ge" | "geq" | "geqslant" | "gt" if depth == 0 => found.push((i, '>')),
                    _ => {}
                }
                i += word.len();
            }
            c if depth == 0 => found.push((i, c)),
            _ => {}
        }
        i += 1;
    }
    found
}

fn is_relation(c: char) -> bool {
    matches!(c, '=' | '<' | '>' | '≤' | '≥' | '⩽' | '⩾' | '≦' | '≧')
}

fn pieces(chars: &[char]) -> Vec<Piece> {
    let mut out = Vec::new();
    let mut start = 0;
    for (line, row) in chars.split(|c| *c == '\n').enumerate() {
        let end = start + row.len();
        let whole = Piece {
            line: line as u32,
            start,
            end,
        }
        .part(chars, start, end);
        start = end + 1;
        if chars.get(whole.start) == Some(&'#') {
            continue;
        }
        let signs = outside(chars, whole.start, whole.end);
        let mut from = whole.start;
        for (i, (at, sign)) in signs.iter().enumerate() {
            let mut rest = signs[i + 1..]
                .iter()
                .take_while(|(_, c)| !matches!(c, ',' | ';'));
            if *sign == ';' || *sign == ',' && rest.any(|(_, c)| is_relation(*c)) {
                out.push(whole.part(chars, from, *at));
                from = at + 1;
            }
        }
        out.push(whole.part(chars, from, whole.end));
    }
    out.retain(|p| p.start < p.end);
    out
}

/// What stands on the left of an equals sign.
#[derive(Debug, Clone, PartialEq)]
enum Head {
    /// `x''`, with the variable if it is named, as in `x'(t)` and `dx/dt`.
    Derivative {
        of: String,
        order: u32,
        by: Option<String>,
    },
    /// `x'(0)`
    Value { of: String, order: u32, at: f64 },
    /// `E` and `E(t)`
    Name { name: String, by: Option<String> },
    /// The derivative of a field.
    Field,
}

/// Why a left side is none.
enum NoHead {
    Reserved(String),
    /// The brackets hold something else than a time.
    Time,
    /// Derived by something else than t or x.
    Variable,
    Other,
}

/// A left side as text without the commands of LaTeX that only change how it looks.
fn plain_head(text: &str) -> String {
    let mut out = text.to_string();
    for (from, to) in [
        ("\\mathrm{d}", "d"),
        ("\\mathrm d", "d"),
        ("\\text{d}", "d"),
        ("\\differentialD", "d"),
        ("\\dfrac", "\\frac"),
        ("\\tfrac", "\\frac"),
        ("\\left", ""),
        ("\\right", ""),
        ("\\,", " "),
        ("\\;", " "),
        ("\\:", " "),
        ("\\!", " "),
        ("\\ ", " "),
        ("&", " "),
    ] {
        out = out.replace(from, to);
    }
    out.trim().to_string()
}

fn head(text: &str) -> Result<Head, NoHead> {
    let text = plain_head(text);
    let flux = text
        .strip_prefix("flux")
        .is_some_and(|t| t.starts_with(char::is_whitespace));
    if flux || text.contains('∂') || text.contains("\\partial") {
        return Ok(Head::Field);
    }
    if let Some(head) = quotient(&text)? {
        return Ok(head);
    }
    let (text, argument) = split_argument(&text);
    let (name, order) = match dots(text) {
        Some(found) => found,
        None => primes(text),
    };
    finish(&name, order, argument, None)
}

/// Puts a head together. `by` is the variable of `dx/dt`.
fn finish(
    name: &str,
    order: u32,
    argument: Option<&str>,
    by: Option<String>,
) -> Result<Head, NoHead> {
    let of = name_of(name)?;
    if order == 0 && (of.ends_with("_t") || of.ends_with("_tt")) {
        return Ok(Head::Field);
    }
    let argument = match argument {
        None => None,
        Some(a) => match notation::read(a, notation_of(a)).map(|r| r.expr) {
            // `x(a) = 1` was meant as a start value.
            Ok(Expr::Var(v)) if order == 0 && v != "t" && v != "x" => return Err(NoHead::Time),
            Ok(Expr::Var(v)) => Some(v),
            Ok(e) if e.free_vars().is_empty() => {
                let at = Tape::compile(&e, &[]).eval_scalar(&[]);
                return if at.is_finite() {
                    Ok(Head::Value { of, order, at })
                } else {
                    Err(NoHead::Time)
                };
            }
            _ => return Err(NoHead::Time),
        },
    };
    let by = match (by, argument) {
        (Some(a), Some(b)) if a != b => return Err(NoHead::Variable),
        (a, b) => a.or(b),
    };
    if by.as_ref().is_some_and(|v| v != "t" && v != "x") {
        return Err(NoHead::Variable);
    }
    Ok(match order {
        0 => Head::Name { name: of, by },
        _ => Head::Derivative { of, order, by },
    })
}

/// `x(0)` as `x` and `0`.
fn split_argument(text: &str) -> (&str, Option<&str>) {
    let text = text.trim();
    if let Some(inner) = text.strip_suffix(')')
        && let Some(open) = inner.rfind('(')
        && !inner[..open].trim().is_empty()
    {
        return (inner[..open].trim(), Some(inner[open + 1..].trim()));
    }
    (text, None)
}

/// The group in braces or the symbol at the start of a text, and what follows.
fn group(text: &str) -> Option<(&str, &str)> {
    let text = text.trim_start();
    if text.starts_with('{') {
        let mut depth = 0;
        for (i, c) in text.char_indices() {
            match c {
                '{' => depth += 1,
                '}' => depth -= 1,
                _ => {}
            }
            if depth == 0 {
                return Some((&text[1..i], &text[i + 1..]));
            }
        }
        return None;
    }
    let length = match text.strip_prefix('\\') {
        Some(word) => {
            1 + word
                .find(|c: char| !c.is_ascii_alphabetic())
                .unwrap_or(word.len())
        }
        None => text.chars().next()?.len_utf8(),
    };
    Some(text.split_at(length))
}

/// `\ddot{x}_1` as `{x}_1` and 2.
fn dots(text: &str) -> Option<(String, u32)> {
    let (word, order) = [("\\dddot", 3), ("\\ddot", 2), ("\\dot", 1)]
        .into_iter()
        .find(|(w, _)| text.starts_with(w))?;
    let (inner, rest) = group(&text[word.len()..])?;
    Some((format!("{inner}{}", rest.trim()), order))
}

/// `x''` as `x` and 2.
fn primes(text: &str) -> (String, u32) {
    let (mut text, mut order) = (text.trim(), 0);
    loop {
        let last = text.chars().next_back();
        let count = match last {
            Some('\'' | '‘' | '’' | '′') => 1,
            Some('"' | '“' | '”' | '″') => 2,
            Some('‴') => 3,
            Some('⁗') => 4,
            _ => 0,
        };
        if count > 0 {
            text = &text[..text.len() - last.map_or(0, char::len_utf8)];
            order += count;
            continue;
        }
        // x^{\prime\prime}
        let Some((before, exponent)) = text.rsplit_once('^') else {
            break;
        };
        let bare = exponent
            .trim()
            .trim_start_matches('{')
            .trim_end_matches('}')
            .replace(' ', "");
        let count = bare.matches("\\prime").count();
        if count == 0 || bare.len() != 6 * count {
            break;
        }
        (text, order) = (before.trim_end(), order + count as u32);
    }
    (text.to_string(), order)
}

/// `dx/dt`, `d^2x/dt^2`, `d/dt x`, and the same as a fraction of LaTeX.
fn quotient(text: &str) -> Result<Option<Head>, NoHead> {
    let (above, below, after) = if let Some(rest) = text.strip_prefix("\\frac") {
        let Some((above, rest)) = group(rest) else {
            return Ok(None);
        };
        let Some((below, rest)) = group(rest) else {
            return Ok(None);
        };
        (above.to_string(), below.to_string(), rest)
    } else {
        let Some((above, rest)) = text.split_once('/') else {
            return Ok(None);
        };
        let inner = |t: &str| {
            t.trim()
                .trim_start_matches('(')
                .trim_end_matches(')')
                .to_string()
        };
        let rest = rest.trim_start();
        // Up to the end of `dt^2` or `(dt^2)`.
        let end = match rest.strip_prefix('(') {
            Some(r) => r.find(')').map_or(rest.len(), |i| i + 2),
            None => match differential(rest) {
                Some((_, name)) => {
                    let letter =
                        rest.len() - name.len() + name.chars().next().map_or(0, char::len_utf8);
                    letter + rest[letter..].len() - power(&rest[letter..]).1.len()
                }
                None => return Ok(None),
            },
        };
        let above = if above.trim_start().starts_with('(') {
            inner(above)
        } else {
            above.trim().to_string()
        };
        (above, inner(&rest[..end]), &rest[end..])
    };
    let (Some((order, name)), Some((1, by))) = (differential(&above), differential(&below)) else {
        return Ok(None);
    };
    let (letter, rest) = by.split_at(by.chars().next().map_or(0, char::len_utf8));
    let (again, rest) = power(rest);
    if again != order || !rest.trim().is_empty() {
        return Ok(None);
    }
    // The name stands above the line or behind it, where also a number can stand: dx/dt (0).
    let (name, argument) = if name.trim().is_empty() {
        let after = after.trim();
        let whole = after
            .strip_prefix('(')
            .and_then(|a| a.strip_suffix(')'))
            .filter(|a| !a.contains('('));
        split_argument(whole.unwrap_or(after))
    } else {
        let (name, argument) = split_argument(name);
        match (argument, after.trim()) {
            (argument, "") => (name, argument),
            (None, a) => match a.strip_prefix('(').and_then(|a| a.strip_suffix(')')) {
                Some(a) => (name, Some(a)),
                None => return Ok(None),
            },
            _ => return Ok(None),
        }
    };
    finish(name, order, argument, Some(letter.to_string())).map(Some)
}

/// `d^2x` as 2 and `x`.
fn differential(text: &str) -> Option<(u32, &str)> {
    let (order, rest) = power(text.trim().strip_prefix('d')?);
    Some((order, rest.trim_start()))
}

/// The exponent at the start of a text, 1 if there is none, and what follows.
fn power(text: &str) -> (u32, &str) {
    let text = text.trim_start();
    for (sign, n) in [('²', 2), ('³', 3), ('⁴', 4)] {
        if let Some(rest) = text.strip_prefix(sign) {
            return (n, rest);
        }
    }
    let Some(rest) = text.strip_prefix('^') else {
        return (1, text);
    };
    match group(rest) {
        Some((digits, rest)) => (digits.trim().parse().unwrap_or(0), rest),
        None => (0, text),
    }
}

/// The name as the reader of formulas writes it: `θ` is `theta` and `x₁` is `x_1`. Several letters are one name.
fn name_of(text: &str) -> Result<String, NoHead> {
    let text = text.trim();
    let only_letters = |e: &Expr| {
        let mut left = vec![e];
        while let Some(e) = left.pop() {
            match e {
                Expr::Num(_) | Expr::Var(_) => {}
                Expr::Binary(BinOp::Mul, a, b) => left.extend([&**a, &**b]),
                _ => return false,
            }
        }
        true
    };
    match notation::read(text, notation_of(text)).map(|r| r.expr) {
        Ok(Expr::Var(name)) => Ok(name),
        Ok(Expr::Num(_)) if is_word(text) => Err(NoHead::Reserved(text.into())),
        Ok(e) if is_word(text) && only_letters(&e) => Ok(text.into()),
        Ok(_) if !is_word(text) => Err(NoHead::Other),
        Err(_) if !is_word(text) && !text.starts_with('\\') => Err(NoHead::Other),
        _ => Err(NoHead::Reserved(text.into())),
    }
}

/// `pi` and `π` too, which are no names.
fn is_word(text: &str) -> bool {
    is_identifier(text) || matches!(text, "pi" | "PI" | "π" | "\\pi")
}

/// A name as it is printed in one line: `theta'` as `θ′`.
fn shown(name: &str) -> String {
    match typeset::expression(&Expr::var(name)) {
        Node::Name {
            base,
            index: Some(index),
        } => format!("{base}_{index}"),
        Node::Name { base, .. } => base,
        _ => name.into(),
    }
}

fn primed(name: &str, order: u32) -> String {
    name.to_string() + &"'".repeat(order as usize)
}

/// The shortest digits that give the number again, without `.0`.
fn digits(number: f64) -> String {
    let text = format!("{:?}", if number == 0.0 { 0.0 } else { number });
    text.strip_suffix(".0").map(str::to_string).unwrap_or(text)
}

struct Line {
    piece: Piece,
    /// `None` for a condition.
    head: Option<Head>,
    /// Right side, or the whole condition.
    part: Piece,
}

struct Unknown {
    name: String,
    order: u32,
    /// Its line among the statements.
    line: usize,
}

/// Names and what they stand for, while definitions are put in.
struct Definitions<'a> {
    source: &'a Source,
    /// Definitions and highest derivatives: the number of their line.
    lines: HashMap<String, usize>,
    places: Vec<Place>,
    readings: &'a [Expr],
    done: HashMap<String, Whole>,
    /// Names that are being put in, for circles.
    open: Vec<String>,
}

/// An expression without definitions, with its size.
#[derive(Clone)]
struct Whole {
    expr: Expr,
    nodes: usize,
    depth: usize,
}

impl Definitions<'_> {
    fn too_large(&self, line: usize) -> Error {
        let message = "This line is too long once the definitions are put in.";
        self.source.refuse(
            self.places[line],
            ErrorKind::TooLarge,
            message,
            "Use shorter definitions.",
        )
    }

    /// What a definition or a highest derivative stands for.
    fn resolve(&mut self, name: &str) -> Result<(), Error> {
        if self.done.contains_key(name) {
            return Ok(());
        }
        let line = self.lines[name];
        if self.open.iter().any(|n| n == name) {
            let last = self.open.last().map_or(name, String::as_str);
            let message = if last == name {
                format!("{} is defined by itself.", shown(name))
            } else {
                format!(
                    "{} and {} are defined by each other.",
                    shown(last),
                    shown(name)
                )
            };
            return Err(self.source.system(self.places[line], message, ""));
        }
        self.open.push(name.into());
        let whole = self.whole(line)?;
        self.open.pop();
        self.done.insert(name.into(), whole);
        Ok(())
    }

    /// The expression of a line with everything put in.
    fn whole(&mut self, line: usize) -> Result<Whole, Error> {
        let readings = self.readings;
        for name in readings[line].free_vars() {
            if self.lines.contains_key(&name) {
                self.resolve(&name)?;
            }
        }
        let mut nodes = 0;
        match self.put_in(&readings[line], &mut nodes, 1) {
            Some((expr, depth)) => Ok(Whole { expr, nodes, depth }),
            None => Err(self.too_large(line)),
        }
    }

    /// The expression and its depth, or `None` if it grows too large. `above` is the number of parts that
    /// contain this one.
    fn put_in(&self, e: &Expr, nodes: &mut usize, above: usize) -> Option<(Expr, usize)> {
        *nodes += 1;
        if *nodes > notation::MAX_NODES || above > MOST_DEPTH {
            return None;
        }
        Some(match e {
            Expr::Num(_) => (e.clone(), 1),
            Expr::Var(name) => match self.done.get(name) {
                None => (e.clone(), 1),
                Some(whole) => {
                    *nodes += whole.nodes;
                    if *nodes > notation::MAX_NODES || above + whole.depth > MOST_DEPTH {
                        return None;
                    }
                    (whole.expr.clone(), whole.depth)
                }
            },
            Expr::Unary(op, a) => {
                let (a, depth) = self.put_in(a, nodes, above + 1)?;
                (Expr::unary(*op, a), depth + 1)
            }
            Expr::Binary(op, a, b) => {
                let (a, left) = self.put_in(a, nodes, above + 1)?;
                let (b, right) = self.put_in(b, nodes, above + 1)?;
                (Expr::binary(*op, a, b), left.max(right) + 1)
            }
        })
    }

    /// The same for the engine: with products in place of powers.
    fn computable(&mut self, line: usize) -> Result<Expr, Error> {
        let whole = self.whole(line)?.expr;
        if nodes_with_products(&whole) > MOST_PRODUCTS {
            return Err(self.too_large(line));
        }
        Ok(with_products(&whole))
    }
}

/// About the size of what [`with_products`] returns: x^n repeats x for every binary digit 1 of n.
fn nodes_with_products(e: &Expr) -> u64 {
    match e {
        Expr::Num(_) | Expr::Var(_) => 1,
        Expr::Unary(_, a) => nodes_with_products(a).saturating_add(1),
        Expr::Binary(op, a, b) => {
            let (left, right) = (nodes_with_products(a), nodes_with_products(b));
            match b.as_exact_int() {
                Some(n) if *op == BinOp::Pow => left
                    .saturating_mul(u64::from(n.unsigned_abs().count_ones()))
                    .saturating_add(64),
                _ => left.saturating_add(right).saturating_add(1),
            }
        }
    }
}

/// What the reader says about a name in front of a bracket: its place and the name.
fn call((position, message): (usize, &str)) -> Option<(usize, &str)> {
    message
        .split_once("(...) is read as ")
        .map(|(name, _)| (position, name))
}

/// The place of the bracket that closes the one at `open`.
fn closing(chars: &[char], open: usize, end: usize) -> Option<usize> {
    let mut depth = 0usize;
    (open..end).find(|&i| {
        match chars[i] {
            '(' | '[' | '{' => depth += 1,
            ')' | ']' | '}' => depth = depth.saturating_sub(1),
            _ => {}
        }
        depth == 0
    })
}

/// Overwrites `(t)` with spaces, in LaTeX with `\left` and `\right`, so that all places stay as they are.
fn blank(chars: &mut [char], start: usize, open: usize, close: usize) {
    chars[open..=close].fill(' ');
    let before = chars[start..open]
        .iter()
        .rposition(|c| !c.is_whitespace())
        .map_or(start, |i| start + i + 1);
    let text: String = chars[start..before].iter().collect();
    for word in ["\\mleft", "\\left"] {
        if text.ends_with(word) {
            chars[before - word.len()..before].fill(' ');
            break;
        }
    }
}

struct Reader<'a> {
    source: &'a Source,
    names: Vec<&'a str>,
}

impl Reader<'_> {
    fn read(&self, chars: &[char], part: Piece) -> Result<Reading, Error> {
        let text: String = chars[part.start..part.end].iter().collect();
        notation::read_with_names(&text, notation_of(&text), &self.names).map_err(|e| {
            let place = Place {
                line: part.line,
                at: (part.start + e.position).min(self.source.chars.len()),
            };
            self.source
                .refuse(place, ErrorKind::Syntax, e.message, e.suggestion)
        })
    }

    /// Reads a part in which `x(t)` means x. `moving` are the names that depend on the independent variable.
    fn read_calls(
        &self,
        part: Piece,
        independent: &str,
        moving: &dyn Fn(&str) -> bool,
    ) -> Result<(Reading, Vec<(u32, String)>), Error> {
        let mut chars = self.source.chars.clone();
        loop {
            let reading = self.read(&chars, part)?;
            let mut warnings = Vec::new();
            let mut changed = false;
            for w in &reading.warnings {
                let at = part.start + w.position;
                let found = call((at, &w.message))
                    .and_then(|(open, name)| Some((open, closing(&chars, open, part.end)?, name)));
                if let Some((open, close, name)) = found {
                    let end = if chars[..close].ends_with(&['\\', 'r', 'i', 'g', 'h', 't']) {
                        close - 6
                    } else {
                        close
                    };
                    let Ok(inner) = self.read(
                        &chars,
                        Piece {
                            start: open + 1,
                            end,
                            ..part
                        },
                    ) else {
                        continue;
                    };
                    let names = inner.expr.free_vars();
                    if moving(name) {
                        if inner.expr == Expr::var(independent) {
                            blank(&mut chars, part.start, open, close);
                            changed = true;
                            break;
                        }
                        if names.is_empty() || names.iter().any(|n| n == independent) {
                            let place = Place {
                                line: part.line,
                                at: open,
                            };
                            let advice = format!("For a product write {}*(...).", shown(name));
                            return Err(self.source.system(
                                place,
                                "Values at other times are not available.",
                                advice,
                            ));
                        }
                    }
                    if !matches!(inner.expr, Expr::Var(_) | Expr::Num(_)) {
                        continue;
                    }
                }
                // There are no coordinates in a system.
                let declared =
                    self.names.contains(&"E") && w.message.starts_with("E is read as a parameter");
                if declared
                    || w.message.contains("; the coordinate is ")
                    || w.message.contains("none of the coordinates")
                {
                    continue;
                }
                warnings.push((
                    self.source.utf16(at.min(self.source.chars.len())),
                    w.message.clone(),
                ));
            }
            if !changed {
                return Ok((reading, warnings));
            }
        }
    }
}

/// Reads a system. The rules are in the documentation of this module.
pub fn read_system(text: &str) -> Result<System, Error> {
    // Full-width signs of some keyboards, as in the reader of formulas.
    let narrow = |c: char| match c as u32 {
        n @ 0xff01..=0xff5e => char::from_u32(n - 0xfee0).unwrap_or(c),
        _ => c,
    };
    let source = &Source {
        chars: text.chars().map(narrow).collect(),
    };
    if source.chars.len() > MOST_TEXT {
        return Err(Error::new(
            ErrorKind::TooLong,
            format!("The system is longer than {MOST_TEXT} characters."),
        ));
    }
    let most = |place: Place, n: usize, what: &str| {
        source.system(place, format!("More than {n} {what} are not possible."), "")
    };
    let lines = lines(source)?;
    if let Some(line) = lines.get(MOST_STATEMENTS) {
        return Err(most(line.piece.place(), MOST_STATEMENTS, "lines"));
    }

    // Unknowns and definitions.
    let mut unknowns: Vec<Unknown> = Vec::new();
    let mut defined: HashMap<String, usize> = HashMap::new();
    let mut named: Option<&str> = None;
    for (i, line) in lines.iter().enumerate() {
        let twice = |name: &str| {
            Err(source.system(
                line.piece.place(),
                format!("{} is given twice.", shown(name)),
                "",
            ))
        };
        let by = match line.head.as_ref() {
            Some(Head::Derivative { of, order, by }) => {
                if *order > MOST_ORDER {
                    return Err(most(line.piece.place(), MOST_ORDER as usize, "orders"));
                }
                if unknowns.iter().any(|u| u.name == *of) {
                    return twice(of);
                }
                unknowns.push(Unknown {
                    name: of.clone(),
                    order: *order,
                    line: i,
                });
                by
            }
            Some(Head::Name { name, by }) => {
                if defined.insert(name.clone(), i).is_some() {
                    return twice(name);
                }
                by
            }
            _ => continue,
        };
        if let Some(by) = by.as_deref() {
            if named.is_some_and(|n| n != by) {
                return Err(source.system(
                    line.piece.place(),
                    "The derivatives belong to different variables.",
                    "All must be by t, or all by x.",
                ));
            }
            named = Some(by);
        }
    }
    if unknowns.is_empty() {
        let kind = if lines.is_empty() {
            ErrorKind::Empty
        } else {
            ErrorKind::System
        };
        return Err(Error {
            advice: "For example x'' = -x.".into(),
            ..Error::new(kind, "There is no differential equation.")
        });
    }
    let place = |line: usize| lines[line].piece.place();
    let count: u32 = unknowns.iter().map(|u| u.order).sum();
    if count as usize > MOST_STATES {
        return Err(most(place(unknowns[0].line), MOST_STATES, "unknowns"));
    }
    for (name, line) in &defined {
        if unknowns.iter().any(|u| u.name == *name) {
            let advice = format!("Write {0}' = ... or {0}(0) = ...", shown(name));
            return Err(source.system(
                place(*line),
                format!("{} is an unknown.", shown(name)),
                advice,
            ));
        }
    }

    // What the lines say, with x(t) still read as a product.
    let states = |u: &Unknown| (0..u.order).map(|k| primed(&u.name, k)).collect::<Vec<_>>();
    let highest = |u: &Unknown| primed(&u.name, u.order);
    let owned: Vec<String> = unknowns
        .iter()
        .flat_map(|u| states(u).into_iter().chain([highest(u)]))
        .chain(defined.keys().cloned())
        .collect();
    let reader = Reader {
        source,
        names: owned.iter().map(String::as_str).collect(),
    };
    let mut readings = Vec::new();
    for line in &lines {
        readings.push(reader.read(&source.chars, line.part)?.expr);
    }
    let occurs = |name: &str| {
        readings
            .iter()
            .any(|e| e.free_vars().iter().any(|n| n == name))
    };
    let free = |name: &str| !unknowns.iter().any(|u| u.name == name) && !defined.contains_key(name);
    let independent = match named {
        Some("x") => "x",
        None if occurs("x") && !occurs("t") && free("x") => "x",
        _ => "t",
    };
    for (name, line) in unknowns
        .iter()
        .map(|u| (&u.name, u.line))
        .chain(defined.iter().map(|(n, l)| (n, *l)))
    {
        if name == independent || name == "d" && !defined.contains_key(name) {
            return Err(reserved(source, place(line), name));
        }
    }

    // Which names depend on the independent variable. This also finds circles.
    let mut lines_of = defined.clone();
    lines_of.extend(unknowns.iter().map(|u| (highest(u), u.line)));
    let places: Vec<Place> = lines.iter().map(|l| l.piece.place()).collect();
    let is_state = |name: &str| {
        unknowns
            .iter()
            .any(|u| name.trim_end_matches('\'') == u.name)
    };
    let moves = |e: &Expr| {
        e.free_vars()
            .iter()
            .any(|n| n == independent || is_state(n))
    };
    let mut moving = HashMap::new();
    {
        let mut all = Definitions {
            source,
            lines: lines_of.clone(),
            places: places.clone(),
            readings: &readings,
            done: HashMap::new(),
            open: Vec::new(),
        };
        // In the order of the lines, so that the same text always gives the same error.
        for i in 0..lines.len() {
            let Some((name, _)) = lines_of.iter().find(|(_, l)| **l == i) else {
                continue;
            };
            all.resolve(name)?;
            moving.insert(name.clone(), moves(&all.done[name].expr));
        }
    }
    let is_moving = |name: &str| is_state(name) || moving.get(name).copied().unwrap_or(false);

    // The same with x(t) read as x.
    let mut exprs = Vec::new();
    let (mut statements, mut rewrites) = (Vec::new(), Vec::new());
    for line in &lines {
        let (reading, warnings) = reader.read_calls(line.part, independent, &is_moving)?;
        for rewrite in &reading.rewrites {
            if !rewrites.contains(rewrite) {
                rewrites.push(*rewrite);
            }
        }
        statements.push(statement(line, &reading, warnings, source));
        exprs.push(match (&reading.statement, &reading.expr) {
            // The condition holds while the larger side minus the smaller one is positive.
            (
                notation::Statement::Inequality(Relation::Less | Relation::LessEqual),
                Expr::Binary(BinOp::Sub, l, r),
            ) => Expr::sub((**r).clone(), (**l).clone()),
            (notation::Statement::Inequality(_), e) if line.head.is_none() => e.clone(),
            (notation::Statement::Expression, e) if line.head.is_some() => e.clone(),
            _ => return Err(source.system(line.piece.place(), "This line cannot be read.", "")),
        });
    }

    // Start values.
    let mut from: Option<f64> = None;
    let mut starts: HashMap<String, usize> = HashMap::new();
    for (i, line) in lines.iter().enumerate() {
        let Some(Head::Value { of, order, at }) = &line.head else {
            continue;
        };
        let name = primed(of, *order);
        let given = format!("{}({})", shown(&name), digits(*at));
        match unknowns.iter().find(|u| u.name == *of) {
            None => {
                let message = format!("{} has no equation.", shown(of));
                return Err(source.system(
                    place(i),
                    message,
                    format!("Write {}' = ...", shown(of)),
                ));
            }
            Some(u) if *order >= u.order => {
                return Err(source.system(
                    place(i),
                    format!("{given} follows from the equation."),
                    "Remove this line.",
                ));
            }
            _ => {}
        }
        if from.is_some_and(|f| f != *at) {
            return Err(source.system(
                place(i),
                "The start values belong to different times.",
                "All must be given at the same one.",
            ));
        }
        from = Some(*at);
        if starts.insert(name, i).is_some() {
            return Err(source.system(place(i), format!("{given} is given twice."), ""));
        }
        if exprs[i]
            .free_vars()
            .iter()
            .any(|n| n == independent || is_moving(n))
        {
            return Err(source.system(place(i), "A start value can contain parameters only.", ""));
        }
    }
    let from = from.unwrap_or(0.0);

    // Everything for the engine.
    let mut all = Definitions {
        source,
        lines: lines_of,
        places,
        readings: &exprs,
        done: HashMap::new(),
        open: Vec::new(),
    };
    let mut out = System {
        independent,
        from,
        statements,
        states: Vec::new(),
        quantities: Vec::new(),
        conditions: Vec::new(),
        parameters: Vec::new(),
        rewrites,
    };
    for u in &unknowns {
        for (order, name) in (0..).zip(states(u)) {
            let start = starts.get(&name).map(|i| all.computable(*i)).transpose()?;
            out.states.push(State {
                of: u.name.clone(),
                order,
                letter: start.is_none().then(|| format!("{name}({})", digits(from))),
                start,
                rate: if order + 1 < u.order {
                    Expr::var(primed(&u.name, order + 1))
                } else {
                    all.computable(u.line)?
                },
                name,
            });
        }
    }
    for (i, line) in lines.iter().enumerate() {
        match &line.head {
            Some(Head::Name { name, .. }) if is_moving(name) => {
                if out.quantities.len() == MOST_QUANTITIES {
                    return Err(most(place(i), MOST_QUANTITIES, "quantities"));
                }
                out.quantities.push(Quantity {
                    name: name.clone(),
                    value: all.computable(i)?,
                });
            }
            None => {
                if out.conditions.len() == MOST_CONDITIONS {
                    return Err(most(place(i), MOST_CONDITIONS, "conditions"));
                }
                out.conditions.push(all.computable(i)?);
            }
            _ => {}
        }
    }
    let mut parameters: Vec<String> = out
        .expressions()
        .flat_map(Expr::free_vars)
        .filter(|n| n != independent && !is_state(n))
        .collect();
    parameters.sort();
    parameters.dedup();
    parameters.extend(out.states.iter().filter_map(|s| s.letter.clone()));
    if parameters.len() > MOST_PARAMETERS {
        return Err(most(place(0), MOST_PARAMETERS, "parameters"));
    }
    out.parameters = parameters;
    Ok(out)
}

fn reserved(source: &Source, place: Place, name: &str) -> Error {
    source.system(
        place,
        format!("{} cannot be the name of an unknown.", shown(name)),
        "Take another letter.",
    )
}

/// Splits the text and reads the left sides.
fn lines(source: &Source) -> Result<Vec<Line>, Error> {
    let chars = &source.chars;
    let mut out = Vec::new();
    for piece in pieces(chars) {
        if piece.end - piece.start > limits::MAX_EQUATION_LENGTH {
            let message = format!(
                "This line is longer than {} characters.",
                limits::MAX_EQUATION_LENGTH
            );
            return Err(source.refuse(piece.place(), ErrorKind::TooLong, message, ""));
        }
        let signs = outside(chars, piece.start, piece.end);
        let beside = |at: usize, signs: &[char]| at > piece.start && signs.contains(&chars[at - 1]);
        let equals: Vec<usize> = signs
            .iter()
            .filter(|(at, c)| *c == '=' && !beside(*at, &['<', '>']))
            .map(|(at, _)| *at)
            .collect();
        let Some(&at) = equals.first() else {
            if !signs.iter().any(|(_, c)| is_relation(*c)) {
                return Err(source.system(
                    piece.place(),
                    "This line has no equals sign.",
                    "Write for example x' = -x.",
                ));
            }
            out.push(Line {
                piece,
                head: None,
                part: piece,
            });
            continue;
        };
        if let Some(&again) = equals.get(1) {
            let place = Place {
                line: piece.line,
                at: again,
            };
            return Err(source.system(
                place,
                "This line has two equals signs.",
                "Write one equation per line.",
            ));
        }
        let (left, part) = (
            piece.part(chars, piece.start, at),
            piece.part(chars, at + 1, piece.end),
        );
        let text: String = chars[left.start..left.end].iter().collect();
        let head = head(&text).map_err(|e| match e {
            NoHead::Reserved(name) => reserved(source, left.place(), &name),
            NoHead::Time => source.system(
                left.place(),
                "The time of a start value must be a number.",
                "Write for example x(0) = 1.",
            ),
            NoHead::Variable => source.system(
                left.place(),
                "Only t and x can be the independent variable.",
                "",
            ),
            NoHead::Other => source.system(
                left.place(),
                "The left side must be a derivative, a start value or a name.",
                "Write x' = ...",
            ),
        })?;
        if head == Head::Field {
            let message = "Fields that depend on place and time cannot be simulated yet.";
            let advice =
                "The index t stands for a derivative. For a name write another one, such as v_0.";
            return Err(source.system(left.place(), message, advice));
        }
        out.push(Line {
            piece,
            head: Some(head),
            part,
        });
    }
    Ok(out)
}

/// A line as it is printed: the left side from its meaning, the right side as it was read.
fn statement(
    line: &Line,
    reading: &Reading,
    warnings: Vec<(u32, String)>,
    source: &Source,
) -> Statement {
    let (role, name, at) = match &line.head {
        None => (Role::Condition, String::new(), None),
        Some(Head::Derivative { of, order, .. }) => (
            Role::Derivative {
                name: of.clone(),
                order: *order,
            },
            primed(of, *order),
            None,
        ),
        Some(Head::Value { of, order, at }) => (
            Role::Start {
                name: of.clone(),
                order: *order,
            },
            primed(of, *order),
            Some(*at),
        ),
        Some(Head::Name { name, .. }) => {
            (Role::Definition { name: name.clone() }, name.clone(), None)
        }
        Some(Head::Field) => unreachable!("fields are refused"),
    };
    let (mut tree, mut text, mut latex) = (
        typeset::statement(reading),
        reading.text.clone(),
        reading.latex.clone(),
    );
    if line.head.is_some() {
        let in_latex = notation::read_with_names(&name, Notation::Text, &[&name])
            .map_or(name.clone(), |r| r.latex);
        let mut row = vec![typeset::expression(&Expr::var(name.as_str()))];
        let (mut open, mut open_latex) = (String::new(), String::new());
        if let Some(at) = at {
            row.push(Node::Brackets(Box::new(typeset::expression(&Expr::num(
                at,
            )))));
            (open, open_latex) = (
                format!("({})", digits(at)),
                format!("\\left({}\\right)", digits(at)),
            );
        }
        row.push(Node::Sign("="));
        match tree {
            Node::Row(parts) => row.extend(parts),
            other => row.push(other),
        }
        tree = Node::Row(row);
        text = format!("{name}{open} = {text}");
        latex = format!("{in_latex}{open_latex} = {latex}");
    }
    let position = source.utf16(line.piece.start);
    Statement {
        role,
        line: line.piece.line,
        position,
        tree,
        text,
        latex,
        warnings,
    }
}

impl System {
    /// All that is computed during a run or at its start.
    fn expressions(&self) -> impl Iterator<Item = &Expr> {
        let states = self
            .states
            .iter()
            .flat_map(|s| s.start.iter().chain([&s.rate]));
        states
            .chain(self.quantities.iter().map(|q| &q.value))
            .chain(&self.conditions)
    }

    /// Names of the inputs of every tape: the independent variable, the states, the parameters.
    pub(crate) fn inputs(&self) -> Vec<&str> {
        let states = self.states.iter().map(|s| s.name.as_str());
        [self.independent]
            .into_iter()
            .chain(states)
            .chain(self.parameters.iter().map(String::as_str))
            .collect()
    }

    /// The values of the parameters in their order. `values` belongs to `names`; others are ignored. Without
    /// `starts` the letters of the start values need none and get NaN.
    pub(crate) fn values(
        &self,
        names: &[&str],
        values: &[f64],
        starts: bool,
    ) -> Result<Vec<f64>, Error> {
        let letters = self.states.iter().filter(|s| s.letter.is_some()).count();
        let first = self.parameters.len() - letters;
        let value = |(i, name): (usize, &String)| {
            let given = names
                .iter()
                .position(|n| n == name)
                .and_then(|k| values.get(k));
            match given {
                Some(v) if v.is_finite() => Ok(*v),
                _ if i >= first && !starts => Ok(f64::NAN),
                _ => Err(Error::new(
                    ErrorKind::Parameter,
                    format!("The parameter {name} has no value."),
                )),
            }
        };
        self.parameters.iter().enumerate().map(value).collect()
    }

    /// The names of the pairs and triples that are the place of a moving point: x, y and perhaps z, or the
    /// same letters with an equal index.
    pub fn bodies(&self) -> Vec<Vec<String>> {
        let places = self
            .states
            .iter()
            .filter(|s| s.order == 0)
            .map(|s| s.name.as_str());
        let names: Vec<&str> = places
            .chain(self.quantities.iter().map(|q| q.name.as_str()))
            .collect();
        let mut out: Vec<Vec<String>> = Vec::new();
        for name in &names {
            for letters in [["x", "y", "z"], ["X", "Y", "Z"]] {
                let Some(index) = name.strip_prefix(letters[0]).filter(|i| {
                    i.is_empty() || i.starts_with('_') || i.bytes().all(|b| b.is_ascii_digit())
                }) else {
                    continue;
                };
                let body: Vec<String> = letters
                    .iter()
                    .map(|l| format!("{l}{index}"))
                    .take_while(|n| names.contains(&n.as_str()))
                    .collect();
                if body.len() >= 2 {
                    out.push(body);
                }
            }
        }
        out
    }

    /// Functions of the system library that a run uses.
    pub fn library_functions(&self) -> Vec<&'static str> {
        let mut found = Vec::new();
        self.expressions().for_each(|e| collect(e, &mut found));
        let order = ["sin", "cos", "exp", "ln", "powers"];
        order.into_iter().filter(|n| found.contains(n)).collect()
    }

    pub fn to_json(&self) -> String {
        let tree = |name: &str| json::node(&typeset::expression(&Expr::var(name)));
        let statements = self.statements.iter().map(|s| {
            let (role, name, order) = match &s.role {
                Role::Derivative { name, order } => ("derivative", Some(name), *order),
                Role::Start { name, order } => ("start", Some(name), *order),
                Role::Definition { name } => ("definition", Some(name), 0),
                Role::Condition => ("condition", None, 0),
            };
            json::object(&[
                ("role", json::string(role)),
                ("name", json::optional(name.map(|n| json::string(n)))),
                ("order", order.to_string()),
                ("line", s.line.to_string()),
                ("position", s.position.to_string()),
                ("tree", json::node(&s.tree)),
                ("text", json::string(&s.text)),
                ("latex", json::string(&s.latex)),
                (
                    "warnings",
                    json::list(s.warnings.iter().map(|(at, message)| {
                        json::object(&[
                            ("position", at.to_string()),
                            ("message", json::string(message)),
                        ])
                    })),
                ),
            ])
        });
        let states = self.states.iter().map(|s| {
            json::object(&[
                ("name", json::string(&s.name)),
                ("of", json::string(&s.of)),
                ("order", s.order.to_string()),
                ("tree", tree(&s.name)),
                (
                    "letter",
                    json::optional(s.letter.as_deref().map(json::string)),
                ),
            ])
        });
        let quantities = self
            .quantities
            .iter()
            .map(|q| json::object(&[("name", json::string(&q.name)), ("tree", tree(&q.name))]));
        // The letter of a start value is printed as the state with the time in brackets.
        let time = || Node::Brackets(Box::new(typeset::expression(&Expr::num(self.from))));
        let state_of = |p: &String| self.states.iter().find(|s| s.letter.as_ref() == Some(p));
        let letters = self.parameters.iter().map(|p| match state_of(p) {
            Some(s) => json::node(&Node::Row(vec![
                typeset::expression(&Expr::var(s.name.as_str())),
                time(),
            ])),
            None => tree(p),
        });
        let proposals = self.parameters.iter().map(|p| {
            if state_of(p).is_some_and(|s| s.order > 0) {
                "0"
            } else {
                "1"
            }
            .to_string()
        });
        json::object(&[
            ("ok", "true".into()),
            ("kind", json::string("equations")),
            ("independent", json::string(self.independent)),
            ("from", digits(self.from)),
            ("statements", json::list(statements)),
            ("states", json::list(states)),
            ("quantities", json::list(quantities)),
            ("conditions", self.conditions.len().to_string()),
            (
                "parameters",
                json::list(self.parameters.iter().map(|p| json::string(p))),
            ),
            ("letters", json::list(letters)),
            ("proposals", json::list(proposals)),
            (
                "bodies",
                json::list(
                    self.bodies()
                        .iter()
                        .map(|b| json::list(b.iter().map(|n| json::string(n)))),
                ),
            ),
            (
                "library",
                json::list(self.library_functions().iter().map(|s| json::string(s))),
            ),
            (
                "rewrites",
                json::list(self.rewrites.iter().map(|w| {
                    json::object(&[
                        ("function", json::string(w.function)),
                        ("formula", json::string(w.formula)),
                        ("domain", json::string(w.domain)),
                    ])
                })),
            ),
        ])
    }
}
