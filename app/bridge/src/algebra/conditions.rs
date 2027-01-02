//! Conditions such as x ≠ 0 that a formula needs to have a value.

use abscissa::{BinOp, Domain, Expr, RewriteCertificate, RewriteDir, RuleId, Tape, UnaryOp};

use super::{at, squares};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Must {
    NotZero,
    Positive,
    NotNegative,
}

/// `of` must be different from 0, greater than 0, or at least 0.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Condition {
    pub of: Expr,
    pub must: Must,
}

impl Condition {
    /// It holds nowhere, like 0 ≠ 0 for x/0: the formula has no value at all.
    pub(super) fn is_impossible(&self) -> bool {
        Tape::try_compile(&self.of, &[]).is_ok_and(|tape| {
            let (range, _, domain) = tape.eval_interval_decorated(&[]);
            domain == Domain::Everywhere
                && match self.must {
                    Must::NotZero => range.lo == 0.0 && range.hi == 0.0,
                    Must::Positive => range.hi <= 0.0,
                    Must::NotNegative => range.hi < 0.0,
                }
        })
    }

    /// At least 0 and not 0 is positive.
    fn and(&mut self, must: Must) {
        if self.must != must {
            self.must = Must::Positive;
        }
    }
}

/// What can be said about the sign of an expression wherever it has a value.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Sign {
    Positive,
    NotNegative,
    Unknown,
}
use Sign::{NotNegative, Positive, Unknown};

/// Value of an expression without letters.
fn constant(e: &Expr) -> Option<f64> {
    let tape = Tape::try_compile(e, &[]).ok()?;
    Some(tape.eval_scalar(&[]))
}

/// A constant that is certainly positive, or at least certainly not 0. Its value may be rounded so much that not
/// even the sign is right, as for the sine of a number with 20 digits, but the enclosure contains the true one.
fn clearly(e: &Expr, positive: bool) -> bool {
    Tape::try_compile(e, &[]).is_ok_and(|tape| {
        let (range, _, domain) = tape.eval_interval_decorated(&[]);
        domain == Domain::Everywhere && (range.lo > 0.0 || !positive && range.hi < 0.0)
    })
}

fn sign(e: &Expr) -> Sign {
    let squared = |u: &Expr| match sign(u) {
        Positive => Positive,
        _ => NotNegative,
    };
    match e {
        Expr::Num(v) if *v == 0.0 => NotNegative,
        Expr::Var(_) => Unknown,
        _ if clearly(e, true) => Positive,
        Expr::Unary(UnaryOp::Exp, _) => Positive,
        Expr::Unary(UnaryOp::Sqrt | UnaryOp::Abs | UnaryOp::Square, u) => squared(u),
        Expr::Binary(BinOp::Add, a, b) => match (sign(a), sign(b)) {
            (Unknown, _) | (_, Unknown) => Unknown,
            (NotNegative, NotNegative) => NotNegative,
            _ => Positive,
        },
        Expr::Binary(BinOp::Mul, a, b) | Expr::Binary(BinOp::Min, a, b) => {
            match (sign(a), sign(b)) {
                (Unknown, _) | (_, Unknown) => Unknown,
                (Positive, Positive) => Positive,
                _ => NotNegative,
            }
        }
        Expr::Binary(BinOp::Div, a, b) if sign(b) != Unknown => sign(a),
        Expr::Binary(BinOp::Max, a, b) => match (sign(a), sign(b)) {
            (Positive, _) | (_, Positive) => Positive,
            (NotNegative, _) | (_, NotNegative) => NotNegative,
            _ => Unknown,
        },
        Expr::Binary(BinOp::Pow, a, n) => match n.as_exact_int() {
            // A power with a negative exponent is never 0.
            Some(n) if n < 0 && n % 2 == 0 => Positive,
            Some(n) if n % 2 == 0 => squared(a),
            Some(_) => sign(a),
            None if sign(a) == Unknown && constant(n).is_none_or(|n| n.fract() == 0.0) => Unknown,
            None => squared(a),
        },
        _ => Unknown,
    }
}

/// A condition of one part of a formula.
#[derive(Debug, Clone)]
struct Need {
    condition: Condition,
    /// The exponent, if it has letters. `x^a` has a value for every positive x, but for a = 2 also for all others:
    /// then the condition is enough and not always necessary.
    exponent: Option<Expr>,
}

impl Need {
    fn new(e: &Expr, must: Must, exponent: Option<&Expr>) -> Self {
        let of = squares(e);
        Need {
            condition: Condition { of, must },
            exponent: exponent.cloned(),
        }
    }
}

/// `x^low` has no value where `x^high` has none: the exponents differ by a whole number, and `low` is not larger.
/// Two different expressions are compared at three points.
fn as_strict(low: &Expr, high: &Expr) -> bool {
    if low == high {
        return true;
    }
    let difference = Expr::sub(high.clone(), low.clone());
    let names = difference.free_vars();
    let names: Vec<&str> = names.iter().map(String::as_str).collect();
    let Ok(tape) = Tape::try_compile(&difference, &names) else {
        return false;
    };
    let at = |k: usize| {
        let point: Vec<f64> = (0..names.len())
            .map(|i| 0.8137 + 0.3719 * k as f64 + 0.5473 * i as f64)
            .collect();
        tape.eval_scalar(&point)
    };
    let whole = at(0).round();
    whole >= 0.0 && (0..3).all(|k| (at(k) - whole).abs() < 1e-9)
}

/// Conditions without repetition.
#[derive(Default)]
struct Conditions(Vec<Need>);

impl Conditions {
    /// Nothing implies a condition without letters such as 0 ≠ 0, because it cannot hold. A condition that is not
    /// always necessary implies only one of the same kind.
    fn imply(&self, c: &Need) -> bool {
        let of = &c.condition.of;
        let stronger = |must| must == c.condition.must || must == Must::Positive;
        let necessary = |s: &Need| match (&s.exponent, &c.exponent) {
            (None, _) => true,
            (Some(_), None) => false,
            (Some(low), Some(high)) => as_strict(low, high),
        };
        !of.free_vars().is_empty()
            && self
                .0
                .iter()
                .any(|s| s.condition.of == *of && stronger(s.condition.must) && necessary(s))
    }

    fn add(&mut self, c: Need) {
        let same = |s: &&mut Need| s.condition.of == c.condition.of && s.exponent == c.exponent;
        match self.0.iter_mut().find(same) {
            Some(same) => same.condition.and(c.condition.must),
            None => self.0.push(c),
        }
    }

    /// One condition for every expression.
    fn listed(self) -> Vec<Condition> {
        let mut all: Vec<Condition> = Vec::new();
        for Need { condition, .. } in self.0 {
            match all.iter_mut().find(|c| c.of == condition.of) {
                Some(same) => same.and(condition.must),
                None => all.push(condition),
            }
        }
        all
    }

    /// Takes apart what `e` must be, and leaves out what always holds. `exponent` as in [`Need`].
    fn require(&mut self, e: &Expr, must: Must, exponent: Option<&Expr>) {
        let known = sign(e);
        if known == Positive || known == NotNegative && must == Must::NotNegative {
            return;
        }
        if must == Must::NotZero || known == NotNegative {
            return self.require_not_zero(e, exponent);
        }
        match e {
            Expr::Binary(BinOp::Mul, a, b) if sign(a) == Positive => {
                self.require(b, must, exponent)
            }
            Expr::Binary(BinOp::Mul | BinOp::Div, a, b) if sign(b) == Positive => {
                self.require(a, must, exponent)
            }
            _ => self.add(Need::new(e, must, exponent)),
        }
    }

    fn require_not_zero(&mut self, e: &Expr, exponent: Option<&Expr>) {
        let must = Must::NotZero;
        if sign(e) == Positive || clearly(e, false) {
            return;
        }
        match e {
            Expr::Binary(BinOp::Mul, a, b) => {
                self.require_not_zero(a, exponent);
                self.require_not_zero(b, exponent);
            }
            Expr::Unary(UnaryOp::Square | UnaryOp::Neg | UnaryOp::Abs | UnaryOp::Sqrt, a)
            | Expr::Binary(BinOp::Div, a, _) => self.require_not_zero(a, exponent),
            Expr::Binary(BinOp::Pow, a, n) => match constant(n) {
                Some(n) if n > 0.0 => self.require_not_zero(a, exponent),
                // A power with letters is 0 at a = 0 for every positive exponent.
                None => self.require_not_zero(a, exponent),
                _ => {}
            },
            _ => self.add(Need::new(e, must, exponent)),
        }
    }

    fn collect(&mut self, e: &Expr) {
        match e {
            Expr::Num(_) | Expr::Var(_) => {}
            Expr::Unary(op, a) => {
                self.collect(a);
                match op {
                    UnaryOp::Ln => self.require(a, Must::Positive, None),
                    UnaryOp::Sqrt => self.require(a, Must::NotNegative, None),
                    _ => {}
                }
            }
            Expr::Binary(op, a, b) => {
                self.collect(a);
                self.collect(b);
                match op {
                    BinOp::Div => self.require(b, Must::NotZero, None),
                    BinOp::Pow => match constant(b) {
                        Some(n) if n.fract() == 0.0 && n >= 0.0 => {}
                        Some(n) if n.fract() == 0.0 => self.require(a, Must::NotZero, None),
                        Some(n) if n > 0.0 => self.require(a, Must::NotNegative, None),
                        Some(_) => self.require(a, Must::Positive, None),
                        None => self.require(a, Must::Positive, Some(b)),
                    },
                    _ => {}
                }
            }
        }
    }
}

/// What `e` needs to have a value, apart from overflow. Conditions that always hold are left out.
fn needs(e: &Expr) -> Conditions {
    let mut found = Conditions::default();
    found.collect(e);
    found
}

/// Conditions of `before` that do not follow from those of `after`.
pub(super) fn lost(before: &Expr, after: &Expr) -> Vec<Condition> {
    let rest = needs(after);
    let mut found = needs(before);
    found.0.retain(|c| !rest.imply(c));
    found.listed()
}

/// Conditions of the parts that the steps erased, unless the result has them as well. A part that came in by
/// a step backwards counts too, unless both ends have its condition. `shown` turns an expression of the
/// certificate into the one that is printed.
pub(super) fn erased(cert: &RewriteCertificate, shown: impl Fn(&Expr) -> Expr) -> Vec<Condition> {
    let (first, last) = (
        needs(&shown(&cert.original)),
        needs(&shown(&cert.optimized)),
    );
    let mut found = Conditions::default();
    for step in &cert.steps {
        if !matches!(
            step.rule,
            RuleId::SubSelf | RuleId::AddNegSelf | RuleId::MulZeroR | RuleId::MulZeroL
        ) {
            continue;
        }
        let (larger, backward) = match step.dir {
            RewriteDir::Forward => (&step.before, false),
            RewriteDir::Backward => (&step.after, true),
        };
        let Some(part) = at(larger, &step.path) else {
            continue;
        };
        for c in needs(&shown(part)).0 {
            if !(last.imply(&c) && (!backward || first.imply(&c))) {
                found.add(c);
            }
        }
    }
    found.listed()
}
