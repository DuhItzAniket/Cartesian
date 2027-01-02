//! Reader for formulas as people write them, in plain text and in LaTeX.
//!
//! [`crate::parse_expr`], [`crate::parse_implicit`] and [`crate::parse_latex`] read a small language in
//! which every multiplication is written. Data sets and certificates depend on it, and it does not change.
//! [`read`] accepts much more and returns the same [`Expr`], together with the kind of statement, the free
//! parameters, warnings where people read a formula in two ways, and a rendering of what was understood.
//!
//! # Rules
//!
//! - **Products.** Factors that follow each other are multiplied: `2x`, `2(x+1)`, `(x+1)(x-1)`. Such a
//!   product has the same rank as `*` and `/`, from left to right: `1/2x` is `(1/2)*x`, with a warning.
//!   Between a numeral and a fraction of two numerals the sign is needed: `2½` and `2\frac{1}{2}` are
//!   refused, because they can be mixed numbers. In plain text a line break does not multiply either.
//! - **Names.** Every Latin letter is a name, so `xy` is `x*y`. In a run of letters the longest known word
//!   is taken from left to right: functions, Greek letters (`alpha`) and `pi`; `xsinx` is `x*sin(x)`. A
//!   name can have one index: `x_1`, `v_max`, `x_{12}`, `x₁`. An index that starts with a digit ends with
//!   the last digit, so `x_1y` is `x_1*y`; one that starts with a letter takes all letters, so `k_BT` is one
//!   name, with a warning. Digits directly after a letter belong to the name (`x1`), with a warning. Longer
//!   names must be declared, see [`read_with_names`]. In LaTeX, `\mathrm{name}` is one name, Greek letters
//!   need the backslash, and an index of several characters needs braces.
//! - **Constants.** `pi` and `e`; `e^x` is `exp(x)`. A declared name `e` is a name. `2e-3` is the number
//!   0.002, with a warning where Euler's number is possible.
//! - **Definitions.** `f(x) = ...` defines a function for any name and any argument: `P(x)`, `x(t)`, `V(r)`.
//!   Elsewhere `f(x)` is `f*x`, with a warning.
//! - **Functions.** A printed bracket directly after a function is its argument. Without one, the argument
//!   is the product that follows up to a sign `+ - /`, a relation, a closing bracket or the next function:
//!   `sin 2x + 1` is `sin(2*x) + 1`, `sin x cos x` is `sin(x)*cos(x)`, and `sin x y` is `sin(x*y)`, with a
//!   warning. It goes on after `*` as long as it contains only numbers and parameters: `sin 2*x` is
//!   `sin(2*x)` and `sin x*y` is `sin(x)*y`. A numeral after `ln` or `log` and a Greek letter for an angle
//!   are complete: `ln 2*x` is `ln(2)*x`, and `cos θ*x` is `cos(θ)*x`. All of these give a warning.
//!   `|x|` and braces of LaTeX, which are not printed, are the argument with the exponent that follows:
//!   `ln|x|^2` is `ln(|x|^2)`. `sin^2 x` and `sin^2(x)` are `sin(x)^2`; `sin^-1` is refused.
//! - **Roots.** `sqrt`, `√`, `cbrt`, `∛`, `³√` without a bracket take one factor: `√2 x` is `sqrt(2)*x`.
//! - **Logarithms.** `ln` and `log` without a base are natural, as in `parse_expr`; `log` gives a warning.
//!   `log_b(x)`, `log2`, `log10` and `lg` have a base.
//! - **Powers** associate to the right, and `-x^2` is `-(x^2)`. An exponent without a bracket is one factor
//!   with its sign: `e^-kt` is `e^(-k)*t`, with a warning.
//! - **Bars.** `|2|x|-3|` is `|2*|x| - 3|`. The rule is in `bars.rs`.
//!
//! Functions that [`Expr`] does not have are rewritten; [`Reading::rewrites`] lists the formulas and where
//! they are defined. They are printed under the names with which they were typed, see `names.rs`.
//!
//! Input is limited to [`MAX_CHARS`] characters, [`MAX_DEPTH`] levels and [`MAX_NODES`] nodes of the tree.

mod bars;
mod lex;
mod names;
mod render;
pub mod typeset;

use crate::ast::{BinOp, Expr, UnaryOp};
use lex::{Bracket, Func, Item, Lexer, Tok};
pub use names::Names;
use std::f64::consts::{E, PI};
use std::fmt;

/// Longest input in characters.
pub const MAX_CHARS: usize = 2000;
/// Deepest nesting of brackets, functions, exponents and signs.
pub const MAX_DEPTH: usize = 100;
/// Largest expression tree. Rewriting `tan(u)` writes `u` twice, so nested functions grow quickly.
pub const MAX_NODES: usize = 10_000;

/// Names that are coordinates. All others are parameters.
const COORDINATES: [&str; 4] = ["x", "y", "z", "t"];

/// Letters that usually stand for an angle: `cos θ * x` is `cos(θ)*x`, but `cos ω * t` is `cos(ω*t)`.
const ANGLES: [&str; 6] = ["alpha", "beta", "gamma", "theta", "phi", "psi"];

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Notation {
    Text,
    /// LaTeX as formula editors write it.
    Latex,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Relation {
    Less,
    LessEqual,
    Greater,
    GreaterEqual,
}

impl Relation {
    fn new(less: bool, or_equal: bool) -> Self {
        match (less, or_equal) {
            (true, false) => Relation::Less,
            (true, true) => Relation::LessEqual,
            (false, false) => Relation::Greater,
            (false, true) => Relation::GreaterEqual,
        }
    }

    pub fn symbol(self) -> &'static str {
        match self {
            Relation::Less => "<",
            Relation::LessEqual => "<=",
            Relation::Greater => ">",
            Relation::GreaterEqual => ">=",
        }
    }
}

/// What a formula states about [`Reading::expr`].
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Statement {
    /// No relation.
    Expression,
    /// `name = expr` with the argument `of`. Read from `name(of) = F`, where `F` contains none of `x, y, z`
    /// except `of`, and from `y = F` and `F = y` if `F` contains neither `y` nor `z`; then `of` is `t` if
    /// `F` contains `t` and not `x`, else `x`.
    Function { name: String, of: String },
    /// `F = G`; the expression is `F - G`, and its zeros are the solutions.
    Equation,
    /// `F < G` and the like; the expression is `F - G`, which stands in this relation to 0.
    Inequality(Relation),
}

/// A place where the formula could be meant in another way.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Warning {
    /// Characters before this place in the input.
    pub position: usize,
    pub message: String,
}

/// Reason why a formula cannot be read.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct NotationError {
    /// Characters (not bytes) before this place in the input.
    pub position: usize,
    pub message: String,
    /// What to write instead.
    pub suggestion: String,
}

impl fmt::Display for NotationError {
    /// Counts characters from 1.
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "at character {}: {} {}", self.position + 1, self.message, self.suggestion)
    }
}

impl std::error::Error for NotationError {}

/// A function that was replaced by operations of [`Expr`].
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Rewrite {
    pub function: &'static str,
    pub formula: &'static str,
    /// Where the function is defined; the formula is defined at the same real numbers. In double precision
    /// it can overflow or divide by zero earlier, for example `coth` within 5e-17 of 0.
    pub domain: &'static str,
}

/// The result of [`read`].
#[derive(Debug, Clone, PartialEq)]
pub struct Reading {
    pub expr: Expr,
    pub statement: Statement,
    /// A function that was written as `F = y`. The expression is the left side then, not the right one.
    pub swapped: bool,
    /// Those of `x, y, z, t` that occur in the expression, in this order. The argument of a function comes
    /// first if it has another name, as in `f(r) = 1/r`.
    pub variables: Vec<String>,
    /// All other names in the expression, sorted.
    pub parameters: Vec<String>,
    pub warnings: Vec<Warning>,
    pub rewrites: Vec<Rewrite>,
    /// How the formula was read. Reading it again gives the same expression, except that `sq(a)` is
    /// written `a^2`. Names that cannot be typed undeclared, such as `dq` from `\mathrm{dq}`, must be
    /// declared for this, see [`read_with_names`].
    pub text: String,
    /// The same as LaTeX.
    pub latex: String,
    /// What is printed in place of the expression, if a function such as `tan` was typed by name.
    pub printed: Option<Printed>,
}

/// An expression with names of functions that [`Expr`] does not have. It can only be printed.
#[derive(Debug, Clone, PartialEq)]
pub struct Printed(Expr);

impl Reading {
    /// The expression whose zeros are the curve in the plane. For a function of `y` it is `x - expr`. For
    /// any other function it is `y - expr` with `x` in place of the argument, so that `g(t) = t^2` is drawn
    /// as a graph over the horizontal axis. Else it is `expr`.
    pub fn implicit(&self) -> Expr {
        match &self.statement {
            Statement::Function { of, .. } if of == "y" => Expr::sub(Expr::var("x"), self.expr.clone()),
            Statement::Function { of, .. } if of != "x" => {
                Expr::sub(Expr::var("y"), self.expr.substitute(of, &Expr::var("x")))
            }
            Statement::Function { .. } => Expr::sub(Expr::var("y"), self.expr.clone()),
            _ => self.expr.clone(),
        }
    }

    /// The functions that were typed by name.
    pub fn names(&self) -> Names {
        self.printed.as_ref().map_or_else(Names::default, |p| Names::of(&p.0))
    }
}

fn error<T>(position: usize, message: impl Into<String>, suggestion: impl Into<String>) -> Result<T, NotationError> {
    Err(NotationError { position, message: message.into(), suggestion: suggestion.into() })
}

/// Input quoted in a message.
fn shorten(text: &str) -> String {
    if text.chars().count() <= 24 { text.to_string() } else { text.chars().take(20).chain("...".chars()).collect() }
}

/// Read a formula. The rules are in the [module documentation](self).
pub fn read(input: &str, notation: Notation) -> Result<Reading, NotationError> {
    read_with_names(input, notation, &[])
}

/// [`read`] with names of several letters, such as `dq`, that are not to be split into factors.
/// A declared name counts where it is written as a whole word.
///
/// For the unknowns of differential equations a declared name can end in up to four primes, such as `x'`. Then
/// `x'`, `x''`, `\dot{x}` and `x^{\prime}` are read as names of their own, and every name in front of a round
/// bracket gives the warning for `f(x)`, so that the caller can find `x(t)` and `x(t-1)`. Without such a name
/// primes stay an error.
pub fn read_with_names(input: &str, notation: Notation, names: &[&str]) -> Result<Reading, NotationError> {
    if input.chars().nth(MAX_CHARS).is_some() {
        return error(MAX_CHARS, format!("The formula is longer than {MAX_CHARS} characters."), "Shorten it or split it.");
    }
    let latex = notation == Notation::Latex;
    let (mut items, mut warnings) = Lexer::new(input, latex, names).run()?;
    bars::pair(&mut items, &mut warnings);
    let mut parser = Parser { items, pos: 0, latex, depth: 0, last_atom: (0, 0), primed: lex::has_primes(names), warnings, rewrites: Vec::new(), swapped: false, named: false };
    let (sides, statement) = parser.statement()?;
    let named = parser.named_sides(&sides, &statement);
    let printed = named.as_ref().unwrap_or(&sides);
    let text = render::statement(printed, &statement, false);
    let latex = render::statement(printed, &statement, true);
    let printed = named.map(|sides| Printed(whole(sides)));
    let expr = whole(sides);
    if expr.node_count() > MAX_NODES {
        return too_large(0);
    }
    let names = expr.free_vars();
    let is_coordinate = |n: &String| COORDINATES.contains(&n.as_str());
    let mut variables: Vec<String> = COORDINATES.iter().map(|c| c.to_string()).filter(|c| names.contains(c)).collect();
    let mut parameters: Vec<String> = names.into_iter().filter(|n| !is_coordinate(n)).collect();
    if let Statement::Function { of, .. } = &statement
        && let Some(i) = parameters.iter().position(|p| p == of)
    {
        variables.insert(0, parameters.remove(i));
    }
    for (capital, small) in [("X", "x"), ("Y", "y")] {
        if parameters.iter().any(|p| p == capital) {
            let at = parser.items.iter().find(|i| i.tok == Tok::Name(capital.to_string())).map_or(0, |i| i.at);
            parser.warn(at, format!("{capital} is read as a parameter; the coordinate is {small}."));
        }
    }
    if variables.is_empty() && matches!(statement, Statement::Equation | Statement::Inequality(_)) {
        parser.warn(0, "The formula contains none of the coordinates x, y, z and t.");
    }
    let mut warnings = parser.warnings;
    warnings.sort_by(|a, b| (a.position, &a.message).cmp(&(b.position, &b.message)));
    warnings.dedup();
    Ok(Reading { expr, statement, swapped: parser.swapped, variables, parameters, warnings, rewrites: parser.rewrites, text, latex, printed })
}

/// A formula as text, as LaTeX and as printed parts.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Written {
    pub text: String,
    pub latex: String,
    pub tree: typeset::Node,
}

/// What `reading` states, about other sides. `right` is `None` for a function, whose definition is `left`.
/// Functions that were typed by name in `reading` keep their names.
pub fn restate(reading: &Reading, left: &Expr, right: Option<&Expr>) -> Written {
    let sides = reading.names().sides(&(left.clone(), right.cloned()));
    Written {
        text: render::statement(&sides, &reading.statement, false),
        latex: render::statement(&sides, &reading.statement, true),
        tree: typeset::statement(&Reading { printed: Some(Printed(whole(sides))), swapped: false, ..reading.clone() }),
    }
}

/// An expression alone.
pub fn written(e: &Expr) -> Written {
    let sides = (e.clone(), None);
    Written {
        text: render::statement(&sides, &Statement::Expression, false),
        latex: render::statement(&sides, &Statement::Expression, true),
        tree: typeset::expression(e),
    }
}

fn too_large<T>(at: usize) -> Result<T, NotationError> {
    error(
        at,
        format!("The expression has more than {MAX_NODES} parts after functions such as tan are rewritten."),
        "Nest these functions less deeply.",
    )
}

/// True for an odd integer of at least 3 that is an exact `f64`.
fn odd_root(e: &Expr) -> bool {
    e.as_exact_int().is_some_and(|n| n >= 3 && n % 2 == 1)
}

/// The real n-th root for odd n. A power with the exponent 1/n is undefined for a negative base.
fn expand_odd_root(u: Expr, n: Expr) -> Expr {
    let part = |u: Expr| {
        Expr::pow(Expr::binary(BinOp::Max, u, Expr::int(0)), Expr::div(Expr::int(1), n.clone()))
    };
    Expr::sub(part(u.clone()), part(Expr::neg(u)))
}

/// `exp(u) + exp(-u)` or `exp(u) - exp(-u)`.
fn exponentials(op: BinOp, u: Expr) -> Expr {
    Expr::binary(op, Expr::unary(UnaryOp::Exp, u.clone()), Expr::unary(UnaryOp::Exp, Expr::neg(u)))
}

/// `2/(exp(2*u) + 1)` or `2/(exp(2*u) - 1)`, which contain `u` once.
fn logistic(op: BinOp, u: Expr) -> Expr {
    let double = Expr::unary(UnaryOp::Exp, Expr::mul(Expr::int(2), u));
    Expr::div(Expr::int(2), Expr::binary(op, double, Expr::int(1)))
}

const LOG_BASE: Rewrite = Rewrite { function: "log_b(u)", formula: "ln(u)/ln(b)", domain: "u > 0, b > 0 and b not 1" };
const EVEN_ROOT: Rewrite = Rewrite { function: "root_n(u), n even", formula: "u^(1/n)", domain: "u >= 0" };
const ODD_ROOT: Rewrite = Rewrite {
    function: "root_n(u), n odd",
    formula: "max(u, 0)^(1/n) - max(-u, 0)^(1/n)",
    domain: "all u; the symbolic derivative of this formula is undefined",
};

/// The operations of [`Expr`] for a function of one argument, with the rewriting if there is one.
fn expand(f: Func, u: Expr) -> (Expr, Option<Rewrite>) {
    use UnaryOp::{Cos, Exp, Ln, Sin};
    let unary = Expr::unary;
    let (expr, function, formula, domain) = match f {
        Func::Sin => return (unary(Sin, u), None),
        Func::Cos => return (unary(Cos, u), None),
        Func::Exp => return (unary(Exp, u), None),
        Func::Ln | Func::Log => return (unary(Ln, u), None),
        Func::Abs => return (unary(UnaryOp::Abs, u), None),
        Func::Square => return (Expr::sq(u), None),
        Func::Neg => return (Expr::neg(u), None),
        // `min` and `max` have two arguments and a root an index; the parser builds them.
        Func::Min | Func::Max | Func::Root => return (u, None),
        Func::Tan => (Expr::div(unary(Sin, u.clone()), unary(Cos, u)), "tan(u)", "sin(u)/cos(u)", "cos(u) not 0"),
        Func::Cot => (Expr::div(unary(Cos, u.clone()), unary(Sin, u)), "cot(u)", "cos(u)/sin(u)", "sin(u) not 0"),
        Func::Sec => (Expr::div(Expr::int(1), unary(Cos, u)), "sec(u)", "1/cos(u)", "cos(u) not 0"),
        Func::Csc => (Expr::div(Expr::int(1), unary(Sin, u)), "csc(u)", "1/sin(u)", "sin(u) not 0"),
        Func::Sinh => (Expr::div(exponentials(BinOp::Sub, u), Expr::int(2)), "sinh(u)", "(e^u - e^(-u))/2", "all u"),
        Func::Cosh => (Expr::div(exponentials(BinOp::Add, u), Expr::int(2)), "cosh(u)", "(e^u + e^(-u))/2", "all u"),
        Func::Tanh => (Expr::sub(Expr::int(1), logistic(BinOp::Add, u)), "tanh(u)", "1 - 2/(e^(2*u) + 1)", "all u"),
        Func::Coth => (Expr::add(Expr::int(1), logistic(BinOp::Sub, u)), "coth(u)", "1 + 2/(e^(2*u) - 1)", "u not 0"),
        Func::Sech => (Expr::div(Expr::int(2), exponentials(BinOp::Add, u)), "sech(u)", "2/(e^u + e^(-u))", "all u"),
        Func::Csch => (Expr::div(Expr::int(2), exponentials(BinOp::Sub, u)), "csch(u)", "2/(e^u - e^(-u))", "u not 0"),
        Func::Log2 => (log_base(u, Expr::int(2)), "log2(u)", "ln(u)/ln(2)", "u > 0"),
        Func::Log10 => (log_base(u, Expr::int(10)), "log10(u)", "ln(u)/ln(10)", "u > 0"),
    };
    (expr, Some(Rewrite { function, formula, domain }))
}

fn log_base(u: Expr, base: Expr) -> Expr {
    Expr::div(Expr::unary(UnaryOp::Ln, u), Expr::unary(UnaryOp::Ln, base))
}

/// `a ^ b`, where a base `e` gives `exp(b)`.
fn power(base: Expr, exponent: Expr) -> Expr {
    if base == Expr::num(E) { Expr::unary(UnaryOp::Exp, exponent) } else { Expr::pow(base, exponent) }
}

/// The first factor of a product, without its exponent.
fn leading(e: &Expr) -> &Expr {
    match e {
        Expr::Binary(BinOp::Mul | BinOp::Pow, l, _) => leading(l),
        _ => e,
    }
}

type Sides = (Expr, Option<Expr>);

/// The expression of a statement: the one side, or the left minus the right one.
fn whole(sides: Sides) -> Expr {
    match sides {
        (e, None) => e,
        (left, Some(right)) => Expr::sub(left, right),
    }
}

/// The n-th root for even n from 4 on.
fn even_root(u: Expr, n: &Expr) -> Expr {
    if *n == Expr::int(4) {
        Expr::unary(UnaryOp::Sqrt, Expr::unary(UnaryOp::Sqrt, u))
    } else {
        power(u, Expr::div(Expr::int(1), n.clone()))
    }
}

struct Parser {
    items: Vec<Item>,
    pos: usize,
    latex: bool,
    depth: usize,
    /// First token of the atom that was completed last, and the token after it.
    last_atom: (usize, usize),
    /// See [`read_with_names`].
    primed: bool,
    warnings: Vec<Warning>,
    rewrites: Vec<Rewrite>,
    /// See [`Reading::swapped`].
    swapped: bool,
    /// Make the tree for [`Reading::printed`].
    named: bool,
}

impl Parser {
    /// The same sides with names of functions. `None` if none was typed, or if the second tree says anything else.
    fn named_sides(&mut self, sides: &Sides, statement: &Statement) -> Option<Sides> {
        if self.rewrites.is_empty() {
            return None;
        }
        let kept = (self.warnings.clone(), self.rewrites.clone(), self.swapped);
        (self.pos, self.depth, self.last_atom, self.named, self.swapped) = (0, 0, (0, 0), true, false);
        let found = self.statement();
        (self.warnings, self.rewrites, self.swapped) = kept;
        let (named, about) = found.ok()?;
        let same = names::expanded(&named.0) == sides.0 && named.1.as_ref().map(names::expanded) == sides.1;
        (same && about == *statement && named != *sides).then_some(named)
    }

    fn tok(&self) -> &Tok {
        &self.items[self.pos].tok
    }

    fn ahead(&self, n: usize) -> &Tok {
        &self.items[(self.pos + n).min(self.items.len() - 1)].tok
    }

    fn at(&self) -> usize {
        self.items[self.pos].at
    }

    fn bump(&mut self) {
        self.pos = (self.pos + 1).min(self.items.len() - 1);
    }

    fn warn(&mut self, position: usize, message: impl Into<String>) {
        self.warnings.push(Warning { position, message: message.into() });
    }

    fn note(&mut self, rewrite: Rewrite) {
        if !self.rewrites.contains(&rewrite) {
            self.rewrites.push(rewrite);
        }
    }

    /// Run `f` one level deeper.
    fn nested<T>(&mut self, f: impl FnOnce(&mut Self) -> Result<T, NotationError>) -> Result<T, NotationError> {
        if self.depth == MAX_DEPTH {
            return error(self.at(), format!("The formula is nested more than {MAX_DEPTH} levels deep."), "Simplify it.");
        }
        self.depth += 1;
        let result = f(self);
        self.depth -= 1;
        result
    }

    /// Refuse to write `u` twice if that exceeds the limit on the tree.
    fn may_repeat(&self, u: &Expr, at: usize) -> Result<(), NotationError> {
        if 2 * u.node_count() > MAX_NODES { too_large(at) } else { Ok(()) }
    }

    /// `f(x)` in front of an equals sign.
    fn definition(&mut self) -> Option<(String, String)> {
        let (Tok::Name(f), Tok::Name(v)) = (self.tok(), self.ahead(2)) else { return None };
        let brackets = [Bracket::Round, Bracket::Square].iter().any(|&b| (self.ahead(1), self.ahead(3)) == (&Tok::Open(b), &Tok::Close(b)));
        if !(brackets && f != v && *self.ahead(4) == Tok::Rel(None)) {
            return None;
        }
        let names = (f.clone(), v.clone());
        if !COORDINATES.contains(&names.1.as_str()) {
            let (f, v) = &names;
            let polar = if f == "r" { " It is drawn as a graph and not in polar coordinates." } else { "" };
            self.warn(self.at(), format!("{f}({v}) = ... is read as the definition of a function of {v}.{polar} For a product write {f}*{v}."));
        }
        self.pos += 5;
        Some(names)
    }

    /// Refuse coordinates of the plane or of space that are not the argument, as in `f(x) = x + y`. `t` can
    /// be a parameter of a curve that moves.
    fn check_definition(&self, start: usize, name: &str, of: &str) -> Result<(), NotationError> {
        let other = |i: &&Item| matches!(&i.tok, Tok::Name(n) if n != of && ["x", "y", "z"].contains(&n.as_str()));
        match self.items[start..self.pos].iter().find(other) {
            Some(Item { tok: Tok::Name(n), at, .. }) => error(
                *at,
                format!("{name} is defined as a function of {of}, but the right side contains {n}."),
                format!("Use {of} only, or write an equation without {name}({of}), such as y = x + 1."),
            ),
            _ => Ok(()),
        }
    }

    fn statement(&mut self) -> Result<(Sides, Statement), NotationError> {
        if *self.tok() == Tok::End {
            return error(0, "The formula is empty.", "Enter for example y = x^2.");
        }
        if let Some((name, of)) = self.definition() {
            let start = self.pos;
            let rhs = self.sum()?;
            self.end()?;
            self.check_definition(start, &name, &of)?;
            return Ok(((rhs, None), Statement::Function { name, of }));
        }
        let lhs = self.sum()?;
        let Tok::Rel(relation) = *self.tok() else {
            self.end()?;
            return Ok(((lhs, None), Statement::Expression));
        };
        self.bump();
        let rhs = self.sum()?;
        self.end()?;
        if let Some(relation) = relation {
            return Ok(((lhs, Some(rhs)), Statement::Inequality(relation)));
        }
        let y = Expr::var("y");
        let function = if lhs == y { Some(&rhs) } else if rhs == y { Some(&lhs) } else { None };
        if let Some((f, of)) = function.and_then(|f| Some((f, argument(f)?))) {
            self.swapped = lhs != y;
            return Ok(((f.clone(), None), Statement::Function { name: "y".to_string(), of }));
        }
        Ok(((lhs, Some(rhs)), Statement::Equation))
    }

    fn end(&mut self) -> Result<(), NotationError> {
        let at = self.at();
        match self.tok() {
            Tok::End => Ok(()),
            Tok::Close(_) | Tok::CloseBar => {
                error(at, "This closing bracket has no opening bracket.", "Remove it or add the opening bracket.")
            }
            Tok::Rel(_) => error(
                at,
                "The formula has more than one relation.",
                "Write one relation, for example x > 0 instead of 0 < x < 1.",
            ),
            _ => self.misplaced(),
        }
    }

    /// Error for a token that cannot stand here.
    fn misplaced<T>(&self) -> Result<T, NotationError> {
        let at = self.at();
        match self.tok() {
            Tok::Comma => error(
                at,
                "A comma can only separate the arguments of min and max.",
                "Write a decimal number with a point, as in 3.5, and only the right side of a function of several variables.",
            ),
            Tok::Sub => error(
                at,
                "An index can only follow a name.",
                "Write the index directly after a letter and before an exponent, as in x_1^2.",
            ),
            Tok::Caret => error(at, "The exponent has nothing to act on.", "Write a base before ^, as in x^2."),
            _ => error(at, "This part does not fit here.", "Check the brackets and signs before it."),
        }
    }

    fn sum(&mut self) -> Result<Expr, NotationError> {
        let mut lhs = self.product()?;
        loop {
            let op = match self.tok() {
                Tok::Plus => BinOp::Add,
                Tok::Minus => BinOp::Sub,
                _ => return Ok(lhs),
            };
            self.bump();
            lhs = Expr::binary(op, lhs, self.product()?);
        }
    }

    fn product(&mut self) -> Result<Expr, NotationError> {
        let mut start = self.pos;
        let mut lhs = self.signed()?;
        let mut divided = false;
        loop {
            let at = self.at();
            let op = match self.tok() {
                Tok::Times => BinOp::Mul,
                Tok::Over => BinOp::Div,
                _ if self.starts_factor() => {
                    if divided {
                        self.warn(at, "Only one factor belongs to the denominator: a/b c is read as (a/b)*c. For the other meaning write a/(b c).");
                        divided = false;
                    }
                    self.check_neighbours(start)?;
                    start = self.pos;
                    let factor = self.power()?;
                    if let (Expr::Binary(BinOp::Div, n, d), false) = (&lhs, self.latex) {
                        self.check_differentials(at, n, d);
                    }
                    lhs = Expr::mul(lhs, factor);
                    continue;
                }
                _ => return Ok(lhs),
            };
            self.bump();
            divided = op == BinOp::Div;
            start = self.pos;
            lhs = Expr::binary(op, lhs, self.signed()?);
        }
    }

    /// The token starts a factor that can follow another one without a sign.
    fn starts_factor(&self) -> bool {
        matches!(
            self.tok(),
            Tok::Num(_) | Tok::Const(_) | Tok::Name(_) | Tok::Func(_) | Tok::Open(_) | Tok::Bar | Tok::OpenBar | Tok::Frac | Tok::Root(_)
        )
    }

    /// A fraction of two numerals comes next.
    fn numeral_fraction(&self) -> bool {
        let mut n = 1;
        for _ in 0..2 {
            n += match (self.ahead(n), self.ahead(n + 1), self.ahead(n + 2)) {
                (Tok::Num(_), ..) => 1,
                (Tok::Open(Bracket::Group), Tok::Num(_), Tok::Close(Bracket::Group)) => 3,
                _ => return false,
            };
        }
        *self.tok() == Tok::Frac
    }

    /// Products without a sign that are probably a slip. The factor in front starts at the token `start`.
    fn check_neighbours(&mut self, start: usize) -> Result<(), NotationError> {
        let at = self.at();
        let numeral = match &self.items[start..self.pos] {
            [signs @ .., last] => matches!(last.tok, Tok::Num(_)) && signs.iter().all(|i| matches!(i.tok, Tok::Plus | Tok::Minus)),
            [] => false,
        };
        if numeral && self.numeral_fraction() {
            return error(
                at,
                "A number in front of a fraction can be a mixed number or a product.",
                "Write 2+1/2 or 5/2 for two and a half, and a multiplication sign for a product.",
            );
        }
        if self.items[self.pos].new_line {
            if !self.latex {
                return error(at, "A second formula starts on this line.", "Enter the formulas one by one, or write a sign between the lines.");
            }
            self.warn(at, "The line break is read as a product. Enter two formulas one by one.");
        }
        let (glued, end) = (self.items[self.pos].glued, *self.ahead(3) == Tok::End);
        if let (Tok::Open(Bracket::Round), Tok::Num(_), Tok::Close(_), false, true) = (self.tok(), self.ahead(1), self.ahead(2), glued, end) {
            self.warn(at, "The number in brackets at the end is read as a factor. Remove it if it is the number of the equation.");
        }
        let previous = self.items[self.pos - 1].tok.clone();
        match (previous, self.tok()) {
            (Tok::Num(_), Tok::Num(_)) if self.latex => {
                error(at, "Two numbers stand next to each other.", "Write braces for a longer exponent, as in x^{10}, or a sign between the numbers.")
            }
            (Tok::Num(_), Tok::Num(_)) => {
                error(at, "Two numbers stand next to each other.", "Write a sign between them, for example 2*3.")
            }
            (_, Tok::Num(_)) => {
                self.warn(at, "A number after a factor is read as a product. For a power write ^, as in x^2.");
                Ok(())
            }
            // f(...), and any name in front of a bracket with one name or number: u(x), y(0).
            (Tok::Name(f), Tok::Open(Bracket::Round))
                if self.primed
                    || is_function_name(&f)
                    || matches!((self.ahead(1), self.ahead(2)), (Tok::Name(_) | Tok::Num(_), Tok::Close(Bracket::Round))) =>
            {
                self.warn(at, format!("{f}(...) is read as {f} times the bracket."));
                Ok(())
            }
            (Tok::Name(d), Tok::Name(v)) if d == "Delta" && *self.ahead(1) == Tok::Caret && (glued || self.latex) => {
                let message = format!("The exponent belongs to {v} alone: Δx^2 is read as Δ*(x^2). For the other meaning write (Δx)^2.");
                self.warn(at, message);
                Ok(())
            }
            _ => Ok(()),
        }
    }

    fn check_differentials(&mut self, at: usize, numerator: &Expr, denominator: &Expr) {
        let d = Expr::var("d");
        if *leading(numerator) == d && *leading(denominator) == d {
            self.warn(at, "dy/dx is read as a quotient of products of letters, not as a derivative.");
        }
    }

    fn signed(&mut self) -> Result<Expr, NotationError> {
        let negative = match self.tok() {
            Tok::Plus => false,
            Tok::Minus => true,
            _ => return self.power(),
        };
        self.bump();
        if let (true, Some(v)) = (negative, self.literal()) {
            self.bump();
            return Ok(Expr::num(-v));
        }
        let inner = self.nested(Self::signed)?;
        Ok(if negative { Expr::neg(inner) } else { inner })
    }

    /// A numeral that is not the base of a power. A minus sign in front of it belongs to the number,
    /// as in `parse_expr`.
    fn literal(&self) -> Option<f64> {
        match (self.tok(), self.ahead(1)) {
            (Tok::Num(_), Tok::Caret) => None,
            (Tok::Num(v), _) => Some(*v),
            _ => None,
        }
    }

    fn power(&mut self) -> Result<Expr, NotationError> {
        self.nested(|p| {
            let base = p.atom()?;
            if *p.tok() != Tok::Caret {
                return Ok(base);
            }
            let function = matches!(&base, Expr::Var(f) if is_function_name(f)).then(|| p.at());
            let power = p.exponent(base)?;
            if let (Some(at), Tok::Open(Bracket::Round)) = (function, p.tok()) {
                p.warn(at, "f^2(x) is read as the power f^2 times the bracket, not as a power or the inverse of a function.");
            }
            Ok(power)
        })
    }

    /// The exponent at `^` and the power.
    fn exponent(&mut self, base: Expr) -> Result<Expr, NotationError> {
        let at = self.at();
        self.bump();
        let start = self.pos;
        let exponent = if *self.tok() == Tok::Open(Bracket::Group) {
            let exponent = self.atom()?;
            if *self.tok() == Tok::Caret {
                return error(self.at(), "Two exponents follow each other.", "Write brackets, as in (x^2)^3 or x^(2^3).");
            }
            exponent
        } else {
            let exponent = self.signed()?;
            // In e^-x^2 the sign makes the meaning clear.
            let bare = self.items[start..self.pos].iter().all(|i| !matches!(i.tok, Tok::Open(_) | Tok::Func(_) | Tok::Root(_) | Tok::Minus));
            if bare && self.items[start..self.pos].iter().any(|i| i.tok == Tok::Caret) {
                self.warn(at, "Powers are read from the right: a^b^c is a^(b^c).");
            }
            exponent
        };
        if let Expr::Binary(BinOp::Div, p, q) = &exponent {
            let positive = matches!(base, Expr::Num(v) if v >= 0.0);
            if p.as_exact_int().is_some() && odd_root(q) && !positive {
                self.warn(at, "A power with a fraction as exponent is defined for a base >= 0 only. For the real root of negative numbers write cbrt(x) or root_5(x).");
            }
        }
        self.check_exponent_end(at, start, &base);
        if base == Expr::var("E") && !exponent.free_vars().is_empty() {
            self.warn(at, "E is read as a parameter. Euler's number is e.");
        }
        Ok(power(base, exponent))
    }

    /// Warn if what follows an exponent without brackets could belong to it. The exponent starts at the
    /// token `start`.
    fn check_exponent_end(&mut self, at: usize, start: usize, base: &Expr) {
        let mut first = start;
        while matches!(self.items[first].tok, Tok::Plus | Tok::Minus) {
            first += 1;
        }
        let signed = first > start;
        if !matches!(self.items[first].tok, Tok::Num(_) | Tok::Const(_) | Tok::Name(_)) {
            return;
        }
        if signed && self.latex {
            self.warn(at, "LaTeX raises only the sign here. Write braces around the exponent, as in e^{-x}.");
            return;
        }
        // x^2 y is clear, 2^2x, a^bx and x^2n are not.
        let numeral = match self.items[first].tok {
            Tok::Num(v) if self.pos == first + 1 => Some(v),
            _ => None,
        };
        let glued = self.items[self.pos].glued;
        let number = matches!(base, Expr::Num(v) if *v != PI);
        let index = matches!(self.tok(), Tok::Name(n) if ["k", "m", "n"].contains(&n.as_str()));
        let product = if glued {
            number || numeral.is_none() || index
        } else {
            // e^-k t, but not 10^-3 x.
            signed && number && (numeral.is_none() || *base == Expr::num(E)) && matches!(self.tok(), Tok::Name(_))
        };
        if product && !self.latex && self.starts_factor() {
            self.warn(at, "Only the first factor belongs to the exponent: e^2x is read as (e^2)*x. For the other meaning write e^(2x).");
        }
        if *self.tok() == Tok::Over && glued && (signed || numeral == Some(1.0)) {
            self.warn(at, "The division is not part of the exponent: x^1/2 is read as (x^1)/2. For the other meaning write x^(1/2).");
        }
    }

    /// One factor without exponent.
    fn atom(&mut self) -> Result<Expr, NotationError> {
        let start = self.pos;
        let atom = self.any_atom()?;
        self.last_atom = (start, self.pos);
        Ok(atom)
    }

    /// The tokens from `start` to the end of the last atom are this atom, and brackets, a root or a
    /// fraction show where it ends.
    fn is_single(&self, start: usize, end: usize) -> bool {
        self.last_atom == (start, end)
            && match self.items[start].tok {
                Tok::Func(_) => matches!(self.items[start + 1].tok, Tok::Open(Bracket::Round | Bracket::Square | Bracket::Curly)),
                _ => true,
            }
    }

    fn any_atom(&mut self) -> Result<Expr, NotationError> {
        let (at, start) = (self.at(), self.pos);
        let after_caret = self.pos > 0 && self.items[self.pos - 1].tok == Tok::Caret;
        match self.tok().clone() {
            Tok::Num(v) | Tok::Const(v) => {
                self.bump();
                Ok(Expr::num(v))
            }
            Tok::Name(name) => {
                self.bump();
                Ok(Expr::var(name))
            }
            Tok::Open(bracket) => {
                self.bump();
                if *self.tok() == Tok::Close(bracket) {
                    return error(at, "The brackets are empty.", "Write an expression between them.");
                }
                let inner = self.inside(at, Tok::Close(bracket))?;
                let sum = matches!(inner, Expr::Binary(BinOp::Add | BinOp::Sub, ..));
                let group = bracket == Bracket::Group && !after_caret && !self.is_single(start + 1, self.pos - 1);
                if group && (sum || *self.tok() == Tok::Caret) {
                    self.warn(at, "These braces act as a bracket but are not printed. Write \\left( and \\right).");
                }
                Ok(inner)
            }
            Tok::Bar => error(
                at,
                "This absolute value is not closed, the bars do not form pairs.",
                "Add the missing bar, or write abs(...).",
            ),
            Tok::OpenBar => {
                self.bump();
                Ok(Expr::unary(UnaryOp::Abs, self.inside(at, Tok::CloseBar)?))
            }
            Tok::Frac => {
                self.bump();
                let numerator = self.argument()?;
                let denominator = self.argument()?;
                self.check_differentials(at, &numerator, &denominator);
                Ok(Expr::div(numerator, denominator))
            }
            Tok::Root(n) => {
                self.bump();
                self.root(at, Expr::int(n))
            }
            Tok::Func(f) => {
                self.bump();
                self.call(f, at)
            }
            Tok::End => error(at, "The formula ends where a number, a name or a bracket is expected.", "Complete it or remove the last sign."),
            Tok::Rel(_) => error(at, "One side of the relation is missing.", "Write an expression on both sides, as in y = x^2."),
            Tok::Close(_) | Tok::CloseBar => {
                error(at, "Something is missing before this closing bracket.", "Write a number, a name or a bracket there.")
            }
            Tok::Plus | Tok::Minus | Tok::Times | Tok::Over => {
                error(at, "A number, a name or a bracket is missing before this sign.", "Write one sign between two factors, and the first factor before it.")
            }
            Tok::Comma | Tok::Sub | Tok::Caret => self.misplaced(),
        }
    }

    /// A sum up to the closing bracket.
    fn inside(&mut self, opened: usize, close: Tok) -> Result<Expr, NotationError> {
        let inner = self.sum()?;
        self.close(opened, &close)?;
        Ok(inner)
    }

    fn close(&mut self, opened: usize, close: &Tok) -> Result<(), NotationError> {
        if self.tok() == close {
            self.bump();
            return Ok(());
        }
        match self.tok() {
            Tok::End => error(opened, "This bracket is not closed.", "Add the closing bracket."),
            Tok::Close(_) | Tok::CloseBar => {
                error(self.at(), "This closing bracket does not match the opening one.", "Use the same kind of bracket on both sides.")
            }
            Tok::Rel(_) => error(self.at(), "A relation stands inside a bracket.", "Close the bracket before = or <."),
            _ => self.misplaced(),
        }
    }

    /// Argument of a LaTeX command: a group in braces or one symbol.
    fn argument(&mut self) -> Result<Expr, NotationError> {
        let at = self.at();
        if *self.tok() == Tok::Open(Bracket::Group) && *self.ahead(1) != Tok::Close(Bracket::Group) {
            self.bump();
            return self.inside(at, Tok::Close(Bracket::Group));
        }
        self.nested(Self::atom)
    }

    /// The radicand after `√`, `sqrt` or `\sqrt`, and the index in `\sqrt[n]{x}`.
    fn root(&mut self, at: usize, index: Expr) -> Result<Expr, NotationError> {
        let mut n = index;
        if *self.tok() == Tok::Sub {
            let open = self.at();
            self.bump();
            n = self.inside(open, Tok::Close(Bracket::Square))?;
        }
        let u = if self.latex {
            self.argument()?
        } else if matches!(self.tok(), Tok::Open(_) | Tok::OpenBar) {
            self.atom()?
        } else if self.starts_factor() {
            let start = self.pos;
            let u = self.power()?;
            let power = self.items[start..self.pos].iter().any(|i| i.tok == Tok::Caret);
            if power {
                self.warn(at, "The root is read as covering the power: √x^2 is √(x^2). Brackets make it clear.");
            } else if self.starts_factor() && !matches!(self.tok(), Tok::Func(_)) {
                self.warn(at, "The root covers one factor only: √2x is read as √(2)*x. For the other meaning write √(2x).");
            }
            u
        } else {
            return error(at, "The root has no argument.", "Write it in brackets, for example sqrt(x+1).");
        };
        self.root_of(at, u, &n)
    }

    fn root_of(&mut self, at: usize, u: Expr, n: &Expr) -> Result<Expr, NotationError> {
        let sqrt = |u| Expr::unary(UnaryOp::Sqrt, u);
        match n.as_exact_int() {
            Some(2) => Ok(sqrt(u)),
            Some(4) => {
                self.note(Rewrite { function: "root_4(u)", formula: "sqrt(sqrt(u))", domain: "u >= 0" });
                Ok(if self.named { names::root(u, n.clone()) } else { even_root(u, n) })
            }
            Some(k) if k >= 3 && k % 2 == 1 => {
                self.may_repeat(&u, at)?;
                self.note(ODD_ROOT);
                Ok(expand_odd_root(u, n.clone()))
            }
            Some(k) if k >= 6 => {
                self.note(EVEN_ROOT);
                Ok(if self.named { names::root(u, n.clone()) } else { even_root(u, n) })
            }
            _ => error(at, "The index of a root must be a whole number from 2 on.", "Write a power for other exponents, as in x^(1/a)."),
        }
    }

    /// A function after its name.
    fn call(&mut self, f: Func, at: usize) -> Result<Expr, NotationError> {
        let name = f.name();
        let mut base = None;
        if *self.tok() == Tok::Sub {
            self.bump();
            base = Some(self.argument()?);
        } else if f == Func::Log {
            self.warn(at, "log is read as the natural logarithm ln. For the base 10 write lg(x) or log_10(x).");
        }
        let mut exponent = None;
        if *self.tok() == Tok::Caret {
            self.bump();
            let start = self.at();
            let value = match (self.tok(), self.ahead(1)) {
                (Tok::Minus, Tok::Num(v)) => {
                    let v = -v;
                    self.bump();
                    self.bump();
                    Expr::num(v)
                }
                _ => self.argument()?,
            };
            if value == Expr::int(-1) {
                return error(
                    start,
                    format!("{name}^-1 can mean the inverse function or 1/{name}(x)."),
                    format!("Write 1/{name}(x) for the reciprocal. Inverse functions are not available."),
                );
            }
            exponent = Some(value);
        }
        let result = if matches!(f, Func::Min | Func::Max) {
            self.extremum(f, at)?
        } else {
            let u = self.function_argument(name, at)?;
            match (f, base) {
                (Func::Root, Some(n)) => self.root_of(at, u, &n)?,
                (_, Some(b)) => {
                    if matches!(b, Expr::Num(v) if v <= 0.0 || v == 1.0) {
                        let suggestion = if self.latex { "Write for example \\log_{10}(x), with braces around the base." } else { "Write for example log_2(x)." };
                        return error(at, "The base of a logarithm must be positive and different from 1.", suggestion);
                    }
                    self.note(LOG_BASE);
                    if self.named { names::log(u, b) } else { log_base(u, b) }
                }
                (_, None) => {
                    self.may_repeat(&u, at)?;
                    if let (true, Some(mark)) = (self.named, names::plain(f, &u)) {
                        return Ok(match exponent {
                            Some(n) => power(mark, n),
                            None => mark,
                        });
                    }
                    let (expr, rewrite) = expand(f, u);
                    if let Some(rewrite) = rewrite {
                        self.note(rewrite);
                    }
                    expr
                }
            }
        };
        Ok(match exponent {
            Some(n) => power(result, n),
            None => result,
        })
    }

    fn extremum(&mut self, f: Func, at: usize) -> Result<Expr, NotationError> {
        let (name, op) = if f == Func::Min { ("min", BinOp::Min) } else { ("max", BinOp::Max) };
        let suggestion = format!("Write {name}(a, b).");
        let Tok::Open(bracket) = *self.tok() else {
            return error(at, format!("{name} needs its arguments in brackets."), suggestion);
        };
        self.bump();
        let mut result = self.sum()?;
        if *self.tok() == Tok::Close(bracket) {
            return error(at, format!("{name} needs at least two arguments."), suggestion);
        }
        while *self.tok() == Tok::Comma {
            self.bump();
            result = Expr::binary(op, result, self.sum()?);
        }
        self.close(at, &Tok::Close(bracket))?;
        Ok(result)
    }

    /// A printed bracket; bars or braces with their exponent; or the product up to the next sign or function.
    fn function_argument(&mut self, name: &str, at: usize) -> Result<Expr, NotationError> {
        match self.tok() {
            Tok::Open(Bracket::Group) => {
                let start = self.pos;
                let u = self.atom()?;
                if self.is_bracket(start + 1, self.pos - 1) || *self.tok() != Tok::Caret && !self.starts_factor() {
                    return Ok(u);
                }
                let u = if *self.tok() == Tok::Caret { self.exponent(u)? } else { u };
                if self.starts_factor() && !matches!(self.tok(), Tok::Func(_)) {
                    self.warn(at, format!("The braces are not printed, so {name}{{x}}y looks like the {name} of xy. It is read as {name}(x)*y. Write \\left( and \\right)."));
                }
                return Ok(u);
            }
            Tok::Bar | Tok::OpenBar => return self.power(),
            Tok::Open(_) => return self.atom(),
            Tok::Minus => {}
            _ if self.starts_factor() => {}
            _ => return error(at, format!("{name} has no argument."), format!("Write it in brackets, for example {name}(x).")),
        }
        // sin2(x) and sin2 x can be a square that lost its raised digit.
        let next = &self.items[(self.pos + 1).min(self.items.len() - 1)];
        let square = matches!(next.tok, Tok::Open(Bracket::Round)) || !self.latex && !next.glued && matches!(next.tok, Tok::Name(_));
        if matches!(self.tok(), Tok::Num(_)) && self.items[self.pos].glued && square {
            self.warn(self.at(), format!("The number belongs to the argument: {name}2(x) is read as {name}(2*x). For the square write {name}^2(x)."));
        }
        // The formula shows where the argument ends if letters follow each other closely, as in cos ωt.
        let mut plain = self.is_letter();
        let mut start = self.pos;
        let mut u = self.signed()?;
        let has_coordinate = |names: &[String]| names.iter().any(|n| COORDINATES.contains(&unprimed(n)));
        let names = u.free_vars();
        let (mut named, mut coordinate) = (!names.is_empty(), has_coordinate(&names));
        let (mut unclear, mut crossed) = (false, false);
        loop {
            let factor = if self.starts_factor() && !matches!(self.tok(), Tok::Func(_)) {
                self.check_neighbours(start)?;
                plain &= self.is_letter() && (self.latex || self.items[self.pos].glued);
                unclear |= named && !plain;
                start = self.pos;
                self.power()?
            } else if *self.tok() == Tok::Times && !matches!(self.ahead(1), Tok::Func(_)) {
                // ln 2 and cos θ are usually complete, sin 2 and cos ω are not.
                let logarithm = matches!(name, "ln" | "log" | "log2" | "log10") && matches!(u, Expr::Num(_));
                let angle = named && u.free_vars().iter().all(|n| ANGLES.contains(&unprimed(n)));
                if coordinate || logarithm || angle {
                    self.warn(at, format!("The argument ends at the multiplication sign: {name} x*y is read as {name}(x)*y. For the other meaning write {name}(x*y)."));
                    break;
                }
                crossed = true;
                self.bump();
                start = self.pos;
                self.signed()?
            } else {
                break;
            };
            let names = factor.free_vars();
            named |= !names.is_empty();
            coordinate |= has_coordinate(&names);
            u = Expr::mul(u, factor);
        }
        if crossed {
            self.warn(at, format!("The argument goes on after the multiplication sign: {name} 2*x is read as {name}(2*x). For the other meaning write {name}(2)*x."));
        }
        if unclear {
            self.warn(at, format!("{name} takes the whole product that follows: {name} x y is read as {name}(x*y). For the other meaning write {name}(x) y."));
        }
        if *self.tok() == Tok::Over {
            self.warn(at, format!("The division is not part of the argument: {name} x/2 is read as {name}(x)/2. For the other meaning write {name}(x/2)."));
        }
        Ok(u)
    }

    /// The tokens from `start` to `end` are one printed bracket.
    fn is_bracket(&self, start: usize, end: usize) -> bool {
        let mut depth = 0usize;
        let close = self.items[start..end].iter().position(|i| {
            match i.tok {
                Tok::Open(_) => depth += 1,
                Tok::Close(_) => depth = depth.saturating_sub(1),
                _ => {}
            }
            depth == 0
        });
        matches!(self.items[start].tok, Tok::Open(Bracket::Round | Bracket::Square | Bracket::Curly)) && close == Some(end - start - 1)
    }

    /// A numeral, a name or π comes next.
    fn is_letter(&self) -> bool {
        matches!(self.tok(), Tok::Num(_) | Tok::Name(_) | Tok::Const(PI))
    }
}

/// `x` for the unknown `x'`.
fn unprimed(name: &str) -> &str {
    name.trim_end_matches('\'')
}

/// Letters that usually name a function.
fn is_function_name(name: &str) -> bool {
    let base = name.split('_').next().unwrap_or(name);
    matches!(base, "f" | "g" | "h" | "F" | "G" | "H" | "Gamma")
}

/// The coordinate on which `y = f` depends, if it is an explicit function.
fn argument(f: &Expr) -> Option<String> {
    let names = f.free_vars();
    let has = |c: &str| names.iter().any(|n| n == c);
    if has("y") || has("z") {
        return None;
    }
    Some(if !has("x") && has("t") { "t" } else { "x" }.to_string())
}
