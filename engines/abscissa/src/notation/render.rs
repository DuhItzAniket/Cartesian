//! Formulas as text and LaTeX that [`super::read`] reads back.
//!
//! Hyperbolic functions and odd roots are recognised by the shape of their tree and written by name, the others by
//! the marks of [`super::names`].

use super::names::{self, Name};
use super::{Relation, Sides, Statement, lex, odd_root};
use crate::ast::{BinOp, Expr, UnaryOp, latex_scientific};
use std::f64::consts::{E, PI};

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

pub(super) fn statement(sides: &Sides, statement: &Statement, latex: bool) -> String {
    let left = if latex { latex_of(&sides.0) } else { text_of(&sides.0) };
    let relation = match statement {
        Statement::Function { name, of } => {
            let name = render(&Expr::var(name.as_str()), latex).0;
            let head = match (name.as_str(), latex) {
                ("y", _) if of == "x" => name,
                (_, true) => format!("{name}\\left({of}\\right)"),
                (_, false) => format!("{name}({of})"),
            };
            return format!("{head} = {left}");
        }
        Statement::Inequality(Relation::LessEqual) if latex => "\\le",
        Statement::Inequality(Relation::GreaterEqual) if latex => "\\ge",
        Statement::Inequality(relation) => relation.symbol(),
        _ => "=",
    };
    match &sides.1 {
        None => left,
        Some(right) => format!("{left} {relation} {}", if latex { latex_of(right) } else { text_of(right) }),
    }
}

pub(super) fn text_of(e: &Expr) -> String {
    render(e, false).0
}

fn latex_of(e: &Expr) -> String {
    render(e, true).0
}

fn brackets(s: &str, latex: bool) -> String {
    if latex { format!("\\left({s}\\right)") } else { format!("({s})") }
}

fn call(name: &str, u: &str, latex: bool) -> String {
    match name {
        _ if !latex => format!("{name}({u})"),
        "sech" | "csch" => format!("\\operatorname{{{name}}}\\left({u}\\right)"),
        _ => format!("\\{name}\\left({u}\\right)"),
    }
}

/// A rendered operand that must bind at least as strongly as `least`.
fn operand((s, level): (String, Level), latex: bool, least: Level) -> String {
    if level < least { brackets(&s, latex) } else { s }
}

/// As [`operand`], for places where a minus sign must not come first.
fn unsigned(e: &Expr, latex: bool, least: Level) -> String {
    let s = operand(render(e, latex), latex, least);
    if s.starts_with('-') { brackets(&s, latex) } else { s }
}

fn number(v: f64, latex: bool) -> (String, Level) {
    if !v.is_finite() {
        let sign = if v.is_nan() { "0" } else if v > 0.0 { "1" } else { "-1" };
        return if latex { (format!("\\frac{{{sign}}}{{0}}"), Level::Power) } else { (format!("({sign}/0)"), Level::Atom) };
    }
    let level = if v < 0.0 { Level::Neg } else { Level::Atom };
    if v == PI {
        return (if latex { "\\pi" } else { "pi" }.to_string(), Level::Atom);
    }
    if v == E {
        return ("e".to_string(), Level::Atom);
    }
    match latex_scientific(v) {
        // `-0.0` equals `0.0`.
        None => (if v == 0.0 { "0".to_string() } else { v.to_string() }, level),
        Some((m, e)) if latex => (format!("{m} \\times 10^{{{e}}}"), if v < 0.0 { level } else { Level::Product }),
        Some((m, e)) => (format!("{m}e{e}"), level),
    }
}

fn name(s: &str, latex: bool) -> String {
    if !latex {
        return s.to_string();
    }
    let (s, primes) = s.split_at(s.trim_end_matches('\'').len());
    if !primes.is_empty() {
        return name(s, latex) + primes;
    }
    let letter = |s: &str| {
        if s.len() == 1 && s != "_" {
            Some(s.to_string())
        } else {
            lex::is_greek(s).then(|| format!("\\{s}"))
        }
    };
    if let Some(s) = letter(s) {
        return s;
    }
    if let Some((base, index)) = s.split_once('_')
        && let (Some(base), false) = (letter(base), index.is_empty() || index.contains('_'))
    {
        if lex::is_greek(index) {
            return format!("{base}_{{\\{index}}}");
        }
        let digits = index.len() == 1 || index.chars().all(|c| c.is_ascii_digit());
        return if digits { format!("{base}_{{{index}}}") } else { format!("{base}_{{\\mathrm{{{index}}}}}") };
    }
    format!("\\mathrm{{{}}}", s.replace('_', "\\_"))
}

/// `(op, u)` for `exp(u) op exp(-u)`.
fn exponentials(e: &Expr) -> Option<(BinOp, &Expr)> {
    let Expr::Binary(op @ (BinOp::Add | BinOp::Sub), l, r) = e else { return None };
    let (Expr::Unary(UnaryOp::Exp, u), Expr::Unary(UnaryOp::Exp, v)) = (&**l, &**r) else { return None };
    matches!(&**v, Expr::Unary(UnaryOp::Neg, w) if w == u).then_some((*op, u))
}

/// `(op, u)` for `2/(exp(2*u) op 1)`.
fn logistic(e: &Expr) -> Option<(BinOp, &Expr)> {
    let Expr::Binary(BinOp::Div, two, d) = e else { return None };
    let Expr::Binary(op @ (BinOp::Add | BinOp::Sub), l, one) = &**d else { return None };
    let Expr::Unary(UnaryOp::Exp, a) = &**l else { return None };
    let Expr::Binary(BinOp::Mul, factor, u) = &**a else { return None };
    (**two == Expr::int(2) && **factor == Expr::int(2) && one.is_one()).then_some((*op, u))
}

/// Hyperbolic function and argument, for the trees that [`super::expand`] makes.
pub(super) fn hyperbolic(e: &Expr) -> Option<(&'static str, &Expr)> {
    let Expr::Binary(op, l, r) = e else { return None };
    match op {
        BinOp::Div if **r == Expr::int(2) => {
            exponentials(l).map(|(op, u)| (if op == BinOp::Add { "cosh" } else { "sinh" }, u))
        }
        BinOp::Div if **l == Expr::int(2) => {
            exponentials(r).map(|(op, u)| (if op == BinOp::Add { "sech" } else { "csch" }, u))
        }
        BinOp::Sub if l.is_one() => logistic(r).filter(|(op, _)| *op == BinOp::Add).map(|(_, u)| ("tanh", u)),
        BinOp::Add if l.is_one() => logistic(r).filter(|(op, _)| *op == BinOp::Sub).map(|(_, u)| ("coth", u)),
        _ => None,
    }
}

/// `(n, u)` for the tree of the n-th root of `u` with odd `n`.
pub(super) fn odd_root_of(e: &Expr) -> Option<(&Expr, &Expr)> {
    fn part(e: &Expr) -> Option<(&Expr, &Expr)> {
        let Expr::Binary(BinOp::Pow, base, exponent) = e else { return None };
        let Expr::Binary(BinOp::Max, u, zero) = &**base else { return None };
        let Expr::Binary(BinOp::Div, one, n) = &**exponent else { return None };
        (zero.is_zero() && one.is_one() && odd_root(n)).then_some((n, u))
    }
    let Expr::Binary(BinOp::Sub, l, r) = e else { return None };
    let ((n, u), (m, v)) = (part(l)?, part(r)?);
    (n == m && matches!(v, Expr::Unary(UnaryOp::Neg, w) if **w == *u)).then_some((n, u))
}

/// A sum, difference, product or quotient. Long sums and products are deep trees on their left side,
/// which is followed without recursion.
fn chain(e: &Expr, latex: bool) -> (String, Level) {
    let mut nodes = Vec::new();
    let mut first = e;
    while let Expr::Binary(op @ (BinOp::Add | BinOp::Sub | BinOp::Mul | BinOp::Div), l, r) = first {
        if !nodes.is_empty() && (hyperbolic(first).is_some() || odd_root_of(first).is_some()) {
            break;
        }
        nodes.push((*op, &**l, &**r));
        first = l;
    }
    let bottom = render(first, latex);
    nodes.into_iter().rev().fold(bottom, |left, (op, l, r)| join(op, left, l, r, latex))
}

/// `l op r`, where `left` is the rendering of `l`.
fn join(op: BinOp, left: (String, Level), l: &Expr, r: &Expr, latex: bool) -> (String, Level) {
    use Level::{Atom, Power, Product, Sum};
    match op {
        BinOp::Div if latex => (format!("\\frac{{{}}}{{{}}}", left.0, latex_of(r)), Power),
        BinOp::Mul if latex => {
            let (left, right) = (operand(left, latex, Product), unsigned(r, latex, Power));
            // A dot where two factors side by side would show something else.
            let numeral = matches!(l, Expr::Num(_)) || left.ends_with(|c: char| c.is_ascii_digit());
            let mixed_number = numeral && matches!(r, Expr::Binary(BinOp::Div, n, _) if matches!(**n, Expr::Num(_)));
            let call = matches!(l, Expr::Var(f) if super::is_function_name(f)) && right.starts_with("\\left(");
            let dot = mixed_number || call || right.starts_with(|c: char| c.is_ascii_digit());
            (format!("{left} {}{right}", if dot { "\\cdot " } else { "" }), Product)
        }
        BinOp::Mul | BinOp::Div => {
            // (a/b)*c needs no brackets, but is easier to read with them.
            let least = if matches!(l, Expr::Binary(BinOp::Div, ..)) { Atom } else { Product };
            (format!("{}{}{}", operand(left, latex, least), op.symbol(), unsigned(r, latex, Power)), Product)
        }
        _ => (format!("{} {} {}", operand(left, latex, Sum), op.symbol(), unsigned(r, latex, Product)), Sum),
    }
}

fn render(e: &Expr, latex: bool) -> (String, Level) {
    use Level::{Atom, Neg, Power};
    let whole = |e: &Expr| render(e, latex).0;
    if let Some((name, u)) = names::named(e) {
        let u = whole(u);
        let text = match name {
            Name::Plain(name) => call(name, &u, latex),
            Name::Log(base) if latex => format!("\\log_{{{}}}\\left({u}\\right)", whole(base)),
            Name::Log(base) => format!("log_{}({u})", names::base_text(base)),
            Name::Root(n) if latex => format!("\\sqrt[{}]{{{u}}}", whole(n)),
            Name::Root(n) => format!("root_{}({u})", whole(n)),
        };
        return (text, Atom);
    }
    if let Some((function, u)) = hyperbolic(e) {
        return (call(function, &whole(u), latex), Atom);
    }
    if let Some((n, u)) = odd_root_of(e) {
        let (n, u) = (whole(n), whole(u));
        return match n.as_str() {
            _ if latex => (format!("\\sqrt[{n}]{{{u}}}"), Atom),
            "3" => (call("cbrt", &u, latex), Atom),
            _ => (format!("root_{n}({u})"), Atom),
        };
    }
    match e {
        Expr::Num(v) => number(*v, latex),
        Expr::Var(s) => (name(s, latex), Atom),
        Expr::Unary(op, u) => match op {
            UnaryOp::Neg => {
                let (s, level) = render(u, latex);
                // `-3` is the number, so the negation of the number 3 keeps its brackets.
                let literal = matches!(**u, Expr::Num(_)) && s.starts_with(|c: char| c.is_ascii_digit());
                (format!("-{}", if literal || level < Power { brackets(&s, latex) } else { s }), Neg)
            }
            UnaryOp::Square => power(u, &Expr::int(2), latex),
            UnaryOp::Exp if latex => (format!("e^{{{}}}", whole(u)), Power),
            UnaryOp::Exp => (format!("e^{}", unsigned(u, latex, Atom)), Power),
            UnaryOp::Sqrt if latex => (format!("\\sqrt{{{}}}", whole(u)), Atom),
            UnaryOp::Abs if latex => (format!("\\left|{}\\right|", whole(u)), Atom),
            UnaryOp::Sin | UnaryOp::Cos | UnaryOp::Ln | UnaryOp::Sqrt | UnaryOp::Abs => {
                (call(op.name(), &whole(u), latex), Atom)
            }
        },
        Expr::Binary(op, l, r) => match op {
            BinOp::Add | BinOp::Sub | BinOp::Mul | BinOp::Div => chain(e, latex),
            BinOp::Pow => power(l, r, latex),
            BinOp::Min | BinOp::Max => (call(op.name(), &format!("{}, {}", whole(l), whole(r)), latex), Atom),
        },
    }
}

fn power(base: &Expr, exponent: &Expr, latex: bool) -> (String, Level) {
    let least = Level::Atom;
    if !latex {
        return (format!("{}^{}", unsigned(base, latex, least), unsigned(exponent, latex, least)), Level::Power);
    }
    let n = render(exponent, latex).0;
    if exponent.as_exact_int().is_some_and(|n| n >= 2) {
        let function = hyperbolic(base).or_else(|| match base {
            Expr::Unary(op @ (UnaryOp::Sin | UnaryOp::Cos | UnaryOp::Ln), u) => Some((op.name(), &**u)),
            _ => match names::named(base)? {
                (Name::Plain(name), u) => Some((name, u)),
                _ => None,
            },
        });
        if let Some((function, u)) = function {
            let head = if matches!(function, "sech" | "csch") { format!("operatorname{{{function}}}") } else { function.to_string() };
            return (format!("\\{head}^{{{n}}}\\left({}\\right)", render(u, latex).0), Level::Power);
        }
    }
    (format!("{}^{{{n}}}", unsigned(base, latex, least)), Level::Power)
}
