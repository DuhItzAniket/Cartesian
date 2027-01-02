//! Formulas as a small tree of printed parts, for a page that sets them in two dimensions.
//!
//! The brackets are those of [`super::render`]: they stand where the tree of the expression needs them.

use super::names::{self, Name};
use super::render::{hyperbolic, odd_root_of};
use super::{Reading, Relation, Statement, is_function_name};
use crate::ast::{BinOp, Expr, UnaryOp, latex_scientific};
use std::f64::consts::{E, PI};

/// A printed part of a formula.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Node {
    /// Digits with a decimal point, without a sign.
    Number(String),
    /// `digits × 10^exponent`, one constant. The exponent can have a minus sign.
    Scientific { digits: String, exponent: String },
    /// A name or a constant. Greek letters are written as such.
    Name { base: String, index: Option<String> },
    /// `+`, `−`, a comma or a relation, with the sign as it is printed.
    Sign(&'static str),
    /// The multiplication of its neighbours. If `needed` is false, it may be left out: the neighbours side
    /// by side are read as the same product.
    Times { needed: bool },
    Row(Vec<Node>),
    Fraction(Box<Node>, Box<Node>),
    Power(Box<Node>, Box<Node>),
    /// The square root if there is no index.
    Root { index: Option<Box<Node>>, of: Box<Node> },
    Brackets(Box<Node>),
    /// Absolute value.
    Bars(Box<Node>),
    /// A function with its argument, which is printed in brackets, and its exponent. The base of a logarithm is part
    /// of the name if it is a number: `log₂`.
    Call { name: String, power: Option<Box<Node>>, of: Box<Node> },
}

/// Binding strength, weakest first.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
enum Level {
    Sum,
    Product,
    /// Begins with a minus sign.
    Neg,
    Power,
    Atom,
}
use Level::{Atom, Neg, Power, Product, Sum};

const MINUS: &str = "−";

/// The formula as it was read: both sides with the relation, or the expression alone.
pub fn statement(reading: &Reading) -> Node {
    let e = reading.printed.as_ref().map_or(&reading.expr, |p| &p.0);
    let sides = |sign: &'static str| match e {
        Expr::Binary(BinOp::Sub, l, r) => Node::Row(vec![expression(l), Node::Sign(sign), expression(r)]),
        _ => expression(e),
    };
    match &reading.statement {
        Statement::Expression => expression(e),
        Statement::Equation => sides("="),
        Statement::Inequality(relation) => sides(match relation {
            Relation::Less => "<",
            Relation::LessEqual => "≤",
            Relation::Greater => ">",
            Relation::GreaterEqual => "≥",
        }),
        Statement::Function { .. } if reading.swapped => {
            Node::Row(vec![expression(e), Node::Sign("="), name("y")])
        }
        Statement::Function { name: f, of } => {
            let mut row = vec![name(f)];
            if f != "y" || of != "x" {
                row.push(Node::Brackets(Box::new(name(of))));
            }
            row.extend([Node::Sign("="), expression(e)]);
            Node::Row(row)
        }
    }
}

pub fn expression(e: &Expr) -> Node {
    set(e).0
}

fn boxed(e: &Expr) -> Box<Node> {
    Box::new(expression(e))
}

/// Several parts in one line. Rows are not nested.
fn row(parts: impl IntoIterator<Item = Node>) -> Node {
    let mut out = Vec::new();
    for part in parts {
        match part {
            Node::Row(inner) => out.extend(inner),
            other => out.push(other),
        }
    }
    Node::Row(out)
}

/// The operand in brackets if it binds less strongly than `least`.
fn operand((node, level): (Node, Level), least: Level) -> Node {
    if level < least { Node::Brackets(Box::new(node)) } else { node }
}

/// As [`operand`], for places where a minus sign must not come first.
fn unsigned(e: &Expr, least: Level) -> Node {
    let node = operand(set(e), least);
    if first(&node) == &Node::Sign(MINUS) { Node::Brackets(Box::new(node)) } else { node }
}

/// The part that is printed first.
fn first(node: &Node) -> &Node {
    match node {
        Node::Row(parts) => parts.first().map_or(node, first),
        Node::Power(base, _) => first(base),
        _ => node,
    }
}

fn last(node: &Node) -> &Node {
    match node {
        Node::Row(parts) => parts.last().map_or(node, last),
        Node::Power(_, exponent) => last(exponent),
        _ => node,
    }
}

fn name(s: &str) -> Node {
    let (s, primes) = s.split_at(s.trim_end_matches('\'').len());
    let primes = ["", "′", "″", "‴", "⁗"].get(primes.len()).map_or_else(|| "′".repeat(primes.len()), |p| p.to_string());
    let (base, index) = match s.split_once('_') {
        Some((base, index)) if !base.is_empty() && !index.is_empty() => (base, Some(index)),
        _ => (s, None),
    };
    Node::Name { base: letter(base) + &primes, index: index.map(letter) }
}

fn letter(word: &str) -> String {
    let greek = match word {
        "alpha" => "α", "beta" => "β", "gamma" => "γ", "delta" => "δ", "epsilon" => "ε", "zeta" => "ζ", "eta" => "η",
        "theta" => "θ", "iota" => "ι", "kappa" => "κ", "lambda" => "λ", "mu" => "μ", "nu" => "ν", "xi" => "ξ",
        "rho" => "ρ", "sigma" => "σ", "tau" => "τ", "upsilon" => "υ", "phi" => "φ", "chi" => "χ", "psi" => "ψ",
        "omega" => "ω", "hbar" => "ℏ", "ell" => "ℓ", "Gamma" => "Γ", "Delta" => "Δ", "Theta" => "Θ", "Lambda" => "Λ",
        "Xi" => "Ξ", "Sigma" => "Σ", "Upsilon" => "Υ", "Phi" => "Φ", "Psi" => "Ψ", "Omega" => "Ω",
        _ => word,
    };
    greek.to_string()
}

fn number(v: f64) -> (Node, Level) {
    if !v.is_finite() {
        let sign = if v.is_nan() { "0" } else { "1" };
        let fraction = Node::Fraction(Box::new(Node::Number(sign.into())), Box::new(Node::Number("0".into())));
        return if v < 0.0 { (row([Node::Sign(MINUS), fraction]), Neg) } else { (fraction, Power) };
    }
    if v == PI {
        return (Node::Name { base: "π".into(), index: None }, Atom);
    }
    if v == E {
        return (Node::Name { base: "e".into(), index: None }, Atom);
    }
    let a = v.abs();
    let (node, level) = match latex_scientific(a) {
        None => (Node::Number(a.to_string()), Atom),
        Some((digits, exponent)) => (Node::Scientific { digits, exponent }, Product),
    };
    if v < 0.0 { (row([Node::Sign(MINUS), node]), Neg) } else { (node, level) }
}

fn set(e: &Expr) -> (Node, Level) {
    let call = |name: &str, u: &Expr| (Node::Call { name: name.into(), power: None, of: boxed(u) }, Atom);
    if let Some((name, u)) = names::named(e) {
        return match name {
            Name::Plain(name) => call(name, u),
            Name::Log(base) => logarithm(base, u),
            Name::Root(n) => (Node::Root { index: Some(boxed(n)), of: boxed(u) }, Atom),
        };
    }
    if let Some((function, u)) = hyperbolic(e) {
        return call(function, u);
    }
    if let Some((n, u)) = odd_root_of(e) {
        return (Node::Root { index: Some(boxed(n)), of: boxed(u) }, Atom);
    }
    match e {
        Expr::Num(v) => number(*v),
        Expr::Var(s) => (name(s), Atom),
        Expr::Unary(op, u) => match op {
            UnaryOp::Neg => {
                let inner = set(u);
                // The negation of the number 3 is not the number -3 and keeps its brackets.
                let literal = matches!(**u, Expr::Num(v) if v != PI && v != E);
                let node = if literal { Node::Brackets(Box::new(inner.0)) } else { operand(inner, Power) };
                (row([Node::Sign(MINUS), node]), Neg)
            }
            UnaryOp::Square => power(u, &Expr::int(2)),
            UnaryOp::Exp => (Node::Power(Box::new(name("e")), boxed(u)), Power),
            UnaryOp::Sqrt => (Node::Root { index: None, of: boxed(u) }, Atom),
            UnaryOp::Abs => (Node::Bars(boxed(u)), Atom),
            UnaryOp::Sin | UnaryOp::Cos | UnaryOp::Ln => call(op.name(), u),
        },
        Expr::Binary(op, l, r) => match op {
            BinOp::Add | BinOp::Sub | BinOp::Mul | BinOp::Div => chain(e),
            BinOp::Pow => power(l, r),
            BinOp::Min | BinOp::Max => {
                let pair = row([expression(l), Node::Sign(","), expression(r)]);
                (Node::Call { name: op.name().into(), power: None, of: Box::new(pair) }, Atom)
            }
        },
    }
}

/// A logarithm with its base as an index. A base that is no number and no single letter cannot be one here, so the
/// quotient is printed that is computed.
fn logarithm(base: &Expr, u: &Expr) -> (Node, Level) {
    match base {
        Expr::Num(v) if base.as_exact_int().is_some() => {
            let digits = v.to_string().chars().filter_map(|c| char::from_u32('₀' as u32 + c.to_digit(10)?)).collect::<String>();
            (Node::Call { name: format!("log{digits}"), power: None, of: boxed(u) }, Atom)
        }
        _ => match expression(base) {
            Node::Name { base: letter, index: None } => {
                let name = Node::Name { base: "log".into(), index: Some(letter) };
                (row([name, Node::Brackets(boxed(u))]), Power)
            }
            _ => set(&super::log_base(u.clone(), base.clone())),
        },
    }
}

/// A sum, difference, product or quotient. Its left side is followed without recursion, because long sums
/// and products are deep there.
fn chain(e: &Expr) -> (Node, Level) {
    let mut nodes = Vec::new();
    let mut bottom = e;
    while let Expr::Binary(op @ (BinOp::Add | BinOp::Sub | BinOp::Mul | BinOp::Div), l, r) = bottom {
        if !nodes.is_empty() && (hyperbolic(bottom).is_some() || odd_root_of(bottom).is_some()) {
            break;
        }
        nodes.push((*op, &**l, &**r));
        bottom = l;
    }
    let start = set(bottom);
    nodes.into_iter().rev().fold(start, |left, (op, l, r)| join(op, left, l, r))
}

/// `l op r`, where `left` is the printed form of `l`.
fn join(op: BinOp, left: (Node, Level), l: &Expr, r: &Expr) -> (Node, Level) {
    // Appends to the row on the left, so that long sums take linear time.
    let append = |left: Node, sign: Node, right: Node| match left {
        Node::Row(mut parts) => {
            parts.push(sign);
            match right {
                Node::Row(more) => parts.extend(more),
                other => parts.push(other),
            }
            Node::Row(parts)
        }
        left => row([left, sign, right]),
    };
    match op {
        BinOp::Div => (Node::Fraction(Box::new(left.0), boxed(r)), Power),
        BinOp::Mul => {
            let (left, right) = (operand(left, Product), unsigned(r, Power));
            let digits = |n: &Node| matches!(n, Node::Number(_) | Node::Scientific { .. });
            let mixed_number = digits(last(&left)) && matches!(first(&right), Node::Fraction(..));
            let call = matches!(l, Expr::Var(f) if is_function_name(f)) && matches!(right, Node::Brackets(_));
            let needed = mixed_number || call || digits(first(&right));
            (append(left, Node::Times { needed }, right), Product)
        }
        _ => {
            let sign = if op == BinOp::Add { "+" } else { MINUS };
            (append(operand(left, Sum), Node::Sign(sign), unsigned(r, Product)), Sum)
        }
    }
}

fn power(base: &Expr, exponent: &Expr) -> (Node, Level) {
    if exponent.as_exact_int().is_some_and(|n| n >= 2) {
        let function = hyperbolic(base).or_else(|| match base {
            Expr::Unary(op @ (UnaryOp::Sin | UnaryOp::Cos | UnaryOp::Ln), u) => Some((op.name(), &**u)),
            _ => match names::named(base)? {
                (Name::Plain(name), u) => Some((name, u)),
                _ => None,
            },
        });
        if let Some((name, u)) = function {
            return (Node::Call { name: name.into(), power: Some(boxed(exponent)), of: boxed(u) }, Power);
        }
    }
    (Node::Power(Box::new(unsigned(base, Atom)), boxed(exponent)), Power)
}
