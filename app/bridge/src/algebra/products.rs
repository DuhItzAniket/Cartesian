//! Brings the products of a derivative into the usual form: one fraction with one number in front, every
//! factor once, `x/x` cancelled, and 1 for `sin(u)^2 + cos(u)^2`. No rule of the certificates can do this, so
//! it is not used where steps are shown; the derivative is compared with a second method afterwards.
//!
//! Short decimal numbers are multiplied as decimals: 3 times 0.1 is 0.3, and 1.1 - 1 is 0.1.
//!
//! Cancelling a factor u changes nothing where u is not 0. Where it is 0, the shorter form continues the
//! derivative, and what the function itself needs is said in the conditions.

use abscissa::{BinOp, Expr, UnaryOp};

use super::is_constant;

/// Numerators and denominators beyond this are not multiplied. Two of them and a sum fit into `i64`.
const LARGEST: i64 = 1_000_000_000;
/// Largest exponent that is added to others.
pub(super) const MOST_POWER: i64 = 1 << 20;
/// Most digits behind the point of a decimal number that is multiplied.
const MOST_DIGITS: usize = 6;

/// Works on sums, products and quotients. Arguments of functions stay as they were typed.
pub(super) fn tidy(e: &Expr) -> Expr {
    match e {
        Expr::Num(_) | Expr::Var(_) => e.clone(),
        Expr::Binary(op @ (BinOp::Add | BinOp::Sub | BinOp::Min | BinOp::Max), a, b) => {
            let (a, b) = (tidy(a), tidy(b));
            match (op, &a) {
                (BinOp::Add, a) if are_one(a, &b) => Expr::int(1),
                (BinOp::Sub, Expr::Unary(UnaryOp::Neg, a)) if are_one(a, &b) => Expr::int(-1),
                _ => Expr::binary(*op, a, b),
            }
        }
        Expr::Unary(UnaryOp::Neg | UnaryOp::Square, _)
        | Expr::Binary(BinOp::Mul | BinOp::Div | BinOp::Pow, ..) => {
            let mut product = Product {
                over: 1,
                under: 1,
                decimal: false,
                factors: Vec::new(),
            };
            product.take(e, 1);
            product.build()
        }
        Expr::Unary(..) => e.clone(),
    }
}

/// The squares of sine and cosine of the same argument.
fn are_one(a: &Expr, b: &Expr) -> bool {
    let square = |e: &Expr, of| match e {
        Expr::Unary(UnaryOp::Square, f) => match &**f {
            Expr::Unary(op, u) if *op == of => Some(u.clone()),
            _ => None,
        },
        _ => None,
    };
    let fits = |a, b| square(a, UnaryOp::Sin).is_some_and(|u| square(b, UnaryOp::Cos) == Some(u));
    fits(a, b) || fits(b, a)
}

/// `over / under` times powers of factors, in the order in which they came.
struct Product {
    over: i64,
    under: i64,
    /// One of the numbers was written with a point, so the result is as well, if it can be.
    decimal: bool,
    factors: Vec<(Expr, i64)>,
}

impl Product {
    /// Multiplies by `e ^ power`.
    fn take(&mut self, e: &Expr, power: i64) {
        match e {
            Expr::Binary(BinOp::Mul, a, b) => {
                self.take(a, power);
                self.take(b, power);
            }
            Expr::Binary(BinOp::Div, a, b) => {
                self.take(a, power);
                self.take(b, -power);
            }
            Expr::Unary(UnaryOp::Neg, a) => {
                if power % 2 != 0 {
                    self.over = -self.over;
                }
                self.take(a, power);
            }
            Expr::Unary(UnaryOp::Square, a) if power.abs() < MOST_POWER => self.take(a, 2 * power),
            Expr::Binary(BinOp::Pow, a, n) => {
                let n = exponent(n);
                match n.as_exact_int() {
                    Some(n) if n.saturating_mul(power).abs() <= MOST_POWER => {
                        self.take(a, n * power)
                    }
                    _ => self.factor(Expr::pow((**a).clone(), n), power),
                }
            }
            _ => match ratio(e) {
                Some(n) if self.number(n, power) => {}
                _ => {
                    let e = tidy(e);
                    // sin(u)^2 + cos(u)^2 has become a number.
                    if !ratio(&e).is_some_and(|n| self.number(n, power)) {
                        self.factor(e, power);
                    }
                }
            },
        }
    }

    /// Multiplies by a power of a number, if the result is small enough.
    fn number(&mut self, n: Ratio, power: i64) -> bool {
        let (p, q) = match power > 0 {
            true => (n.over, n.under),
            false if n.over == 0 => return false,
            false => (n.under * n.over.signum(), n.over.abs()),
        };
        let size = u32::try_from(power.abs()).unwrap_or(u32::MAX);
        let small = |v: i64| v.checked_pow(size).filter(|v| v.abs() <= LARGEST);
        let (Some(p), Some(q)) = (small(p), small(q)) else {
            return false;
        };
        let (over, under) = lowest(self.over * p, self.under * q);
        if over.abs() > LARGEST || under > LARGEST {
            return false;
        }
        (self.over, self.under) = (over, under);
        self.decimal |= n.decimal;
        true
    }

    fn factor(&mut self, e: Expr, power: i64) {
        match self.factors.iter_mut().find(|(base, _)| *base == e) {
            Some((_, n)) => *n += power,
            None => self.factors.push((e, power)),
        }
    }

    fn build(mut self) -> Expr {
        if self.over == 0 {
            return Expr::int(0);
        }
        // |u|^2 is u^2, and u^2/|u| is |u|.
        let given = std::mem::take(&mut self.factors);
        let odd: Vec<Expr> = given
            .iter()
            .filter_map(|(base, power)| match base {
                Expr::Unary(UnaryOp::Abs, u) if power % 2 != 0 => Some((**u).clone()),
                _ => None,
            })
            .collect();
        for (base, power) in given {
            match base {
                Expr::Unary(UnaryOp::Abs, u) if power % 2 == 0 => self.factor(*u, power),
                base if power % 2 == 0 && odd.contains(&base) => {
                    self.factor(Expr::unary(UnaryOp::Abs, base), power)
                }
                base => self.factor(base, power),
            }
        }
        // Constants, then names, then all others.
        self.factors.sort_by_key(|(base, _)| match base {
            _ if is_constant(base) => 0,
            Expr::Var(_) => 1,
            _ => 2,
        });
        let side = |power: i64| {
            let powers = self
                .factors
                .iter()
                .filter(move |(_, n)| n.signum() == power);
            powers.map(|(base, n)| match n.abs() {
                1 => base.clone(),
                2 => Expr::sq(base.clone()),
                n => Expr::pow(base.clone(), Expr::int(n)),
            })
        };
        let product = |number: Expr, rest: &mut dyn Iterator<Item = Expr>| {
            let first = if number.is_one() {
                rest.next()
            } else if number == Expr::int(-1) {
                rest.next().map(negated)
            } else {
                None
            };
            rest.fold(first.unwrap_or(number), Expr::mul)
        };
        let number = Ratio {
            over: self.over,
            under: self.under,
            decimal: self.decimal,
        };
        let (over, under) = number.parts();
        let over = product(over, &mut side(1));
        let under = product(under, &mut side(-1));
        if under.is_one() {
            over
        } else {
            Expr::div(over, under)
        }
    }
}

fn negated(e: Expr) -> Expr {
    match e {
        Expr::Num(v) => Expr::num(-v),
        e => Expr::neg(e),
    }
}

/// Both divided by what they have in common.
fn lowest(over: i64, under: i64) -> (i64, i64) {
    fn common(a: i64, b: i64) -> i64 {
        if b == 0 { a } else { common(b, a % b) }
    }
    let common = common(over.abs(), under);
    (over / common, under / common)
}

/// A number in lowest terms with a positive denominator.
#[derive(Clone, Copy)]
struct Ratio {
    over: i64,
    under: i64,
    decimal: bool,
}

impl Ratio {
    fn new(over: i64, under: i64, decimal: bool) -> Option<Self> {
        let (over, under) = lowest(over * under.signum(), under.abs());
        let small = over.abs() <= LARGEST && under <= LARGEST;
        small.then_some(Ratio {
            over,
            under,
            decimal,
        })
    }

    /// Numerator and denominator, or a decimal number and 1.
    fn parts(self) -> (Expr, Expr) {
        let mut rest = self.under;
        for prime in [2, 5] {
            while rest % prime == 0 {
                rest /= prime;
            }
        }
        if self.decimal && rest == 1 {
            return (
                Expr::num(self.over as f64 / self.under as f64),
                Expr::int(1),
            );
        }
        (Expr::int(self.over), Expr::int(self.under))
    }
}

/// An exponent such as `1/3 - 1` as one number or fraction.
fn exponent(e: &Expr) -> Expr {
    match ratio(e).map(Ratio::parts) {
        Some((number, one)) if one.is_one() => number,
        Some((over, under)) => Expr::div(over, under),
        None => e.clone(),
    }
}

/// The value of a sum, product or quotient of whole and short decimal numbers.
fn ratio(e: &Expr) -> Option<Ratio> {
    match e {
        Expr::Num(v) => match e.as_exact_int() {
            Some(n) => Ratio::new(n.clamp(-LARGEST - 1, LARGEST + 1), 1, false),
            None => {
                let text = v.to_string();
                let digits = text.split_once('.')?.1.len();
                if digits > MOST_DIGITS || v.abs() > LARGEST as f64 {
                    return None;
                }
                let over = text.replace('.', "").parse().ok()?;
                Ratio::new(over, 10i64.pow(digits as u32), true)
            }
        },
        Expr::Unary(UnaryOp::Neg, a) => {
            let a = ratio(a)?;
            Ratio::new(-a.over, a.under, a.decimal)
        }
        Expr::Binary(op, a, b) => {
            let (a, b) = (ratio(a)?, ratio(b)?);
            let decimal = a.decimal || b.decimal;
            let crossed = (a.over * b.under, b.over * a.under);
            match op {
                BinOp::Add => Ratio::new(crossed.0 + crossed.1, a.under * b.under, decimal),
                BinOp::Sub => Ratio::new(crossed.0 - crossed.1, a.under * b.under, decimal),
                BinOp::Mul => Ratio::new(a.over * b.over, a.under * b.under, decimal),
                BinOp::Div if b.over != 0 => Ratio::new(crossed.0, crossed.1, decimal),
                _ => None,
            }
        }
        _ => None,
    }
}
