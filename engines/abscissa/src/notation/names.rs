//! Functions under the names with which they were typed, for printing only.
//!
//! [`super::read`] replaces `tan(u)` by `sin(u)/cos(u)`, and everything that computes sees only that. To print the
//! formula as it was typed, the reader makes a second tree from the same input, in which such a function is a
//! mark: `min` of a name that nobody can type, and the argument. A tree with marks never leaves this module and the
//! two that print it. It is used only if it gives the expression again once its marks are replaced, so a printed
//! formula always says what is computed.
//!
//! Hyperbolic functions and odd roots need no marks: [`super::render`] knows their shapes, which nobody types.

use super::lex::Func;
use super::{Written, expand, log_base, render, typeset};
use crate::ast::{BinOp, Expr, UnaryOp};

/// A function that is printed under its name.
#[derive(Debug, Clone, Copy, PartialEq)]
pub(super) enum Name<'a> {
    /// `tan`, `cot`, `sec` or `csc`.
    Plain(&'static str),
    Log(&'a Expr),
    /// The n-th root for even n from 4 on.
    Root(&'a Expr),
}

const PLAIN: [(&str, &str, Func); 4] =
    [("tan(", "tan", Func::Tan), ("cot(", "cot", Func::Cot), ("sec(", "sec", Func::Sec), ("csc(", "csc", Func::Csc)];
const LOG: &str = "log(";
const ROOT: &str = "root(";

fn mark(head: Expr, u: Expr) -> Expr {
    Expr::binary(BinOp::Min, head, u)
}

/// The mark for a function of one argument, if it has one.
pub(super) fn plain(f: Func, u: &Expr) -> Option<Expr> {
    match f {
        Func::Log2 => Some(log(u.clone(), Expr::int(2))),
        Func::Log10 => Some(log(u.clone(), Expr::int(10))),
        _ => PLAIN.iter().find(|p| p.2 == f).map(|p| mark(Expr::var(p.0), u.clone())),
    }
}

pub(super) fn log(u: Expr, base: Expr) -> Expr {
    mark(mark(Expr::var(LOG), base), u)
}

pub(super) fn root(u: Expr, n: Expr) -> Expr {
    mark(mark(Expr::var(ROOT), n), u)
}

/// The function and its argument if `e` is a mark.
pub(super) fn named(e: &Expr) -> Option<(Name<'_>, &Expr)> {
    let Expr::Binary(BinOp::Min, head, u) = e else { return None };
    let name = match &**head {
        Expr::Var(v) => Name::Plain(PLAIN.iter().find(|p| p.0 == v)?.1),
        Expr::Binary(BinOp::Min, kind, with) => match &**kind {
            Expr::Var(v) if v == LOG => Name::Log(with),
            Expr::Var(v) if v == ROOT => Name::Root(with),
            _ => return None,
        },
        _ => return None,
    };
    Some((name, u))
}

/// The expression without marks.
pub(super) fn expanded(e: &Expr) -> Expr {
    if let Some((name, u)) = named(e) {
        let u = expanded(u);
        return match name {
            Name::Plain(name) => PLAIN.iter().find(|p| p.1 == name).map_or(u.clone(), |p| expand(p.2, u).0),
            Name::Log(base) => log_base(u, expanded(base)),
            Name::Root(n) => super::even_root(u, n),
        };
    }
    match e {
        Expr::Num(_) | Expr::Var(_) => e.clone(),
        Expr::Unary(op, a) => Expr::unary(*op, expanded(a)),
        Expr::Binary(op, a, b) => Expr::binary(*op, expanded(a), expanded(b)),
    }
}

/// The functions that were typed by name in a formula. Other expressions about the same formula are printed with
/// them wherever their replacement stands, and with no others: who typed `1/cos(x)` does not read `sec(x)`.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct Names {
    plain: Vec<&'static str>,
    bases: Vec<Expr>,
    roots: Vec<Expr>,
}

impl Names {
    pub(super) fn of(e: &Expr) -> Self {
        let mut names = Names::default();
        names.collect(e);
        names
    }

    fn collect(&mut self, e: &Expr) {
        fn insert<T: PartialEq>(list: &mut Vec<T>, new: T) {
            if !list.contains(&new) {
                list.push(new);
            }
        }
        if let Some((name, u)) = named(e) {
            match name {
                Name::Plain(name) => insert(&mut self.plain, name),
                Name::Log(base) => insert(&mut self.bases, expanded(base)),
                Name::Root(n) => insert(&mut self.roots, n.clone()),
            }
            return self.collect(u);
        }
        match e {
            Expr::Num(_) | Expr::Var(_) => {}
            Expr::Unary(_, a) => self.collect(a),
            Expr::Binary(_, a, b) => {
                self.collect(a);
                self.collect(b);
            }
        }
    }

    /// `e` with marks where the replacement of one of these functions stands.
    fn marked(&self, e: &Expr) -> Expr {
        if let Some((name, u)) = self.function(e) {
            let u = self.marked(u);
            return match name {
                Name::Plain(name) => PLAIN.iter().find(|p| p.1 == name).map_or(u.clone(), |p| mark(Expr::var(p.0), u)),
                Name::Log(base) => log(u, base.clone()),
                Name::Root(n) => root(u, n.clone()),
            };
        }
        match e {
            Expr::Num(_) | Expr::Var(_) => e.clone(),
            Expr::Unary(op, a) => Expr::unary(*op, self.marked(a)),
            Expr::Binary(op, a, b) => Expr::binary(*op, self.marked(a), self.marked(b)),
        }
    }

    fn function<'a>(&self, e: &'a Expr) -> Option<(Name<'a>, &'a Expr)> {
        use UnaryOp::{Cos, Ln, Sin, Sqrt};
        let has = |name: &str| self.plain.contains(&name);
        match e {
            Expr::Binary(BinOp::Div, n, d) => match (&**n, &**d) {
                (Expr::Unary(Sin, u), Expr::Unary(Cos, v)) if u == v && has("tan") => Some((Name::Plain("tan"), u)),
                (Expr::Unary(Cos, u), Expr::Unary(Sin, v)) if u == v && has("cot") => Some((Name::Plain("cot"), u)),
                (one, Expr::Unary(Cos, u)) if one.is_one() && has("sec") => Some((Name::Plain("sec"), u)),
                (one, Expr::Unary(Sin, u)) if one.is_one() && has("csc") => Some((Name::Plain("csc"), u)),
                (Expr::Unary(Ln, u), Expr::Unary(Ln, base)) if self.bases.contains(base) => Some((Name::Log(base), u)),
                _ => None,
            },
            Expr::Unary(Sqrt, inner) => match &**inner {
                Expr::Unary(Sqrt, u) => self.roots.iter().any(|n| *n == Expr::int(4)).then_some((Name::Root(&FOUR), u)),
                _ => None,
            },
            Expr::Binary(BinOp::Pow, u, n) => match &**n {
                Expr::Binary(BinOp::Div, one, n) if one.is_one() && self.roots.contains(n) && **n != FOUR => Some((Name::Root(n), u)),
                _ => None,
            },
            _ => None,
        }
    }

    /// An expression alone, as [`super::written`] prints it.
    pub fn written(&self, e: &Expr) -> Written {
        super::written(&self.marked(e))
    }

    /// The printed parts of an expression.
    pub fn typeset(&self, e: &Expr) -> typeset::Node {
        typeset::expression(&self.marked(e))
    }

    /// Both sides for a statement.
    pub(super) fn sides(&self, (left, right): &super::Sides) -> super::Sides {
        (self.marked(left), right.as_ref().map(|e| self.marked(e)))
    }
}

const FOUR: Expr = Expr::Num(4.0);

/// The printed index of a logarithm: the base alone if nothing can go on behind it, else in brackets.
pub(super) fn base_text(base: &Expr) -> String {
    let text = render::text_of(base);
    let single = text.chars().all(|c| c.is_ascii_digit()) || text.len() == 1 && text != "e";
    if single { text } else { format!("({text})") }
}
