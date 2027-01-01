//! Conditions such as x ≠ 0 that a formula needs to have a value.

use abscissa::{BinOp, Expr, RewriteCertificate, RewriteDir, RuleId, Tape, UnaryOp};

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

/// A constant that is certainly not 0, although it may be rounded.
fn clearly(e: &Expr, positive: bool) -> bool {
    let least = if matches!(e, Expr::Num(_)) { 0.0 } else { 1e-9 };
    constant(e).is_some_and(|v| v.is_finite() && (v > least || !positive && v < -least))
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

/// Conditions without repetition.
#[derive(Default)]
pub(super) struct Conditions(pub Vec<Condition>);

impl Conditions {
    /// Nothing implies a condition without letters such as 0 ≠ 0, because it cannot hold.
    pub fn imply(&self, c: &Condition) -> bool {
        let stronger = |must| must == c.must || must == Must::Positive;
        let possible = !c.of.free_vars().is_empty();
        possible && self.0.iter().any(|s| s.of == c.of && stronger(s.must))
    }

    pub fn add(&mut self, c: Condition) {
        match self.0.iter_mut().find(|s| s.of == c.of) {
            // At least 0 and not 0 is positive.
            Some(same) if same.must != c.must => same.must = Must::Positive,
            Some(_) => {}
            None => self.0.push(c),
        }
    }

    /// Takes apart what `e` must be, and leaves out what always holds.
    fn require(&mut self, e: &Expr, must: Must) {
        let known = sign(e);
        if known == Positive || known == NotNegative && must == Must::NotNegative {
            return;
        }
        if must == Must::NotZero || known == NotNegative {
            return self.require_not_zero(e);
        }
        match e {
            Expr::Binary(BinOp::Mul, a, b) if sign(a) == Positive => self.require(b, must),
            Expr::Binary(BinOp::Mul | BinOp::Div, a, b) if sign(b) == Positive => {
                self.require(a, must)
            }
            _ => self.add(Condition {
                of: squares(e),
                must,
            }),
        }
    }

    fn require_not_zero(&mut self, e: &Expr) {
        let must = Must::NotZero;
        if sign(e) == Positive || clearly(e, false) {
            return;
        }
        match e {
            Expr::Binary(BinOp::Mul, a, b) => {
                self.require_not_zero(a);
                self.require_not_zero(b);
            }
            Expr::Unary(UnaryOp::Square | UnaryOp::Neg | UnaryOp::Abs | UnaryOp::Sqrt, a)
            | Expr::Binary(BinOp::Div, a, _) => self.require_not_zero(a),
            Expr::Binary(BinOp::Pow, a, n) => match constant(n) {
                Some(n) if n > 0.0 => self.require_not_zero(a),
                _ => {}
            },
            _ => self.add(Condition {
                of: squares(e),
                must,
            }),
        }
    }

    fn collect(&mut self, e: &Expr) {
        match e {
            Expr::Num(_) | Expr::Var(_) => {}
            Expr::Unary(op, a) => {
                self.collect(a);
                match op {
                    UnaryOp::Ln => self.require(a, Must::Positive),
                    UnaryOp::Sqrt => self.require(a, Must::NotNegative),
                    _ => {}
                }
            }
            Expr::Binary(op, a, b) => {
                self.collect(a);
                self.collect(b);
                match op {
                    BinOp::Div => self.require(b, Must::NotZero),
                    BinOp::Pow => match constant(b) {
                        Some(n) if n.fract() == 0.0 && n >= 0.0 => {}
                        Some(n) if n.fract() == 0.0 => self.require(a, Must::NotZero),
                        Some(n) if n > 0.0 => self.require(a, Must::NotNegative),
                        // For an exponent that varies this is enough, but not always necessary.
                        _ => self.require(a, Must::Positive),
                    },
                    _ => {}
                }
            }
        }
    }
}

/// What `e` needs to have a value, apart from overflow. Conditions that always hold are left out.
pub(super) fn needs(e: &Expr) -> Conditions {
    let mut found = Conditions::default();
    found.collect(e);
    found
}

/// Conditions of `before` that do not follow from those of `after`.
pub(super) fn lost(before: &Expr, after: &Expr) -> Vec<Condition> {
    let rest = needs(after);
    let mut found = needs(before).0;
    found.retain(|c| !rest.imply(c));
    found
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
    found.0
}
