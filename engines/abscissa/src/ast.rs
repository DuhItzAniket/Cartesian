//! Typed Mathematical and Variational Expression AST for Axis 1 (`Abscissa`).

use std::collections::BTreeSet;
use std::fmt;
use std::fmt::Write as _;
use std::hash::{Hash, Hasher};

/// Largest magnitude below which every integer is an `f64` and integer `+`, `-`, `*` with a
/// result in range is exact. Integer reasoning on `Expr` constants is restricted to this range.
pub const MAX_EXACT_INT: i64 = 1 << 53;

/// Canonical bit representation for f64 so -0.0 == +0.0 and Hash/Eq are well-defined.
#[inline]
pub fn canonical_f64_bits(v: f64) -> u64 {
    if v == 0.0 {
        0.0f64.to_bits()
    } else if v.is_nan() {
        f64::NAN.to_bits()
    } else {
        v.to_bits()
    }
}

/// Reason why an expression has no exact textual form in a checked format.
#[derive(Debug, Clone, PartialEq)]
pub enum FormatError {
    /// NaN and the infinities are not real numbers and have no certificate or LaTeX syntax.
    NonFinite(f64),
    /// The variable name would be read back as something else. See [`is_identifier`].
    InvalidIdentifier(String),
}

impl fmt::Display for FormatError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            FormatError::NonFinite(v) => write!(f, "constant {} is not representable", v),
            FormatError::InvalidIdentifier(s) => write!(f, "invalid variable name {:?}", s),
        }
    }
}

impl std::error::Error for FormatError {}

/// True for names that the infix and LaTeX parsers read as a variable: `[A-Za-z_][A-Za-z0-9_]*`
/// except `pi` and `PI`, which denote the constant.
pub fn is_identifier(name: &str) -> bool {
    let mut chars = name.chars();
    !matches!(name, "pi" | "PI") && matches!(chars.next(), Some(c) if c.is_ascii_alphabetic() || c == '_')
        && chars.all(|c| c.is_ascii_alphanumeric() || c == '_')
}

/// Exact decimal digits of `mantissa * 2^shift` (`f64` reaches shifts of 1074).
fn decimal_shifted(mantissa: u64, shift: u32) -> String {
    const BASE: u64 = 1_000_000_000;
    let mut limbs = Vec::new();
    let mut m = mantissa;
    while m > 0 {
        limbs.push(m % BASE);
        m /= BASE;
    }
    let mut left = shift;
    while left > 0 {
        let k = left.min(29);
        let mut carry = 0u64;
        for limb in limbs.iter_mut() {
            let v = (*limb << k) + carry;
            *limb = v % BASE;
            carry = v / BASE;
        }
        if carry > 0 {
            limbs.push(carry);
        }
        left -= k;
    }
    let mut out = limbs.last().map_or_else(|| "0".to_string(), |l| l.to_string());
    for limb in limbs.iter().rev().skip(1) {
        let _ = write!(out, "{:09}", limb);
    }
    out
}

/// Exact value of a finite `f64` as decimal numerator and denominator in lowest terms.
///
/// The denominator is a power of two, so `0.1` yields
/// `(3602879701896397, 36028797018963968)` and not `(1, 10)`.
pub fn exact_dyadic(v: f64) -> Option<(String, String)> {
    if !v.is_finite() {
        return None;
    }
    if v == 0.0 {
        return Some(("0".to_string(), "1".to_string()));
    }
    let bits = v.to_bits();
    let biased = ((bits >> 52) & 0x7ff) as i32;
    let fraction = bits & ((1u64 << 52) - 1);
    let (mantissa, exponent) = if biased == 0 {
        (fraction, -1074)
    } else {
        (fraction | (1u64 << 52), biased - 1075)
    };
    let twos = mantissa.trailing_zeros();
    let odd = mantissa >> twos;
    let exponent = exponent + twos as i32;
    let sign = if v < 0.0 { "-" } else { "" };
    let (num, den) = if exponent >= 0 {
        (decimal_shifted(odd, exponent as u32), "1".to_string())
    } else {
        (odd.to_string(), decimal_shifted(1, exponent.unsigned_abs()))
    };
    Some((format!("{}{}", sign, num), den))
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum UnaryOp {
    Neg,
    Sin,
    Cos,
    Exp,
    Ln,
    Sqrt,
    Abs,
    Square,
}

impl UnaryOp {
    pub fn name(self) -> &'static str {
        match self {
            UnaryOp::Neg => "neg",
            UnaryOp::Sin => "sin",
            UnaryOp::Cos => "cos",
            UnaryOp::Exp => "exp",
            UnaryOp::Ln => "ln",
            UnaryOp::Sqrt => "sqrt",
            UnaryOp::Abs => "abs",
            UnaryOp::Square => "sq",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum BinOp {
    Add,
    Sub,
    Mul,
    Div,
    Pow,
    Min,
    Max,
}

impl BinOp {
    pub fn name(self) -> &'static str {
        match self {
            BinOp::Add => "add",
            BinOp::Sub => "sub",
            BinOp::Mul => "mul",
            BinOp::Div => "div",
            BinOp::Pow => "pow",
            BinOp::Min => "min",
            BinOp::Max => "max",
        }
    }

    pub fn symbol(self) -> &'static str {
        match self {
            BinOp::Add => "+",
            BinOp::Sub => "-",
            BinOp::Mul => "*",
            BinOp::Div => "/",
            BinOp::Pow => "^",
            BinOp::Min => "min",
            BinOp::Max => "max",
        }
    }
}

/// Core symbolic expression tree.
#[derive(Debug, Clone)]
pub enum Expr {
    Num(f64),
    Var(String),
    Unary(UnaryOp, Box<Expr>),
    Binary(BinOp, Box<Expr>, Box<Expr>),
}

impl PartialEq for Expr {
    fn eq(&self, other: &Self) -> bool {
        match (self, other) {
            (Expr::Num(a), Expr::Num(b)) => canonical_f64_bits(*a) == canonical_f64_bits(*b),
            (Expr::Var(a), Expr::Var(b)) => a == b,
            (Expr::Unary(op1, a), Expr::Unary(op2, b)) => op1 == op2 && a == b,
            (Expr::Binary(op1, l1, r1), Expr::Binary(op2, l2, r2)) => {
                op1 == op2 && l1 == l2 && r1 == r2
            }
            _ => false,
        }
    }
}

impl Eq for Expr {}

impl Hash for Expr {
    fn hash<H: Hasher>(&self, state: &mut H) {
        std::mem::discriminant(self).hash(state);
        match self {
            Expr::Num(v) => canonical_f64_bits(*v).hash(state),
            Expr::Var(s) => s.hash(state),
            Expr::Unary(op, a) => {
                op.hash(state);
                a.hash(state);
            }
            Expr::Binary(op, l, r) => {
                op.hash(state);
                l.hash(state);
                r.hash(state);
            }
        }
    }
}

impl Expr {
    pub fn num(v: f64) -> Self {
        Expr::Num(if v == 0.0 { 0.0 } else { v })
    }

    /// Integer constant. Values with `|n| > MAX_EXACT_INT` are rounded to the nearest `f64`;
    /// use [`Expr::try_int`] where the value must be exact.
    pub fn int(n: i64) -> Self {
        Expr::Num(n as f64)
    }

    /// Integer constant, or `None` when `|n| > MAX_EXACT_INT`.
    pub fn try_int(n: i64) -> Option<Self> {
        (n.unsigned_abs() <= MAX_EXACT_INT as u64).then(|| Expr::int(n))
    }

    pub fn var(name: impl Into<String>) -> Self {
        Expr::Var(name.into())
    }

    pub fn unary(op: UnaryOp, arg: Expr) -> Self {
        Expr::Unary(op, Box::new(arg))
    }

    pub fn binary(op: BinOp, lhs: Expr, rhs: Expr) -> Self {
        Expr::Binary(op, Box::new(lhs), Box::new(rhs))
    }

    pub fn add(a: Expr, b: Expr) -> Self {
        Self::binary(BinOp::Add, a, b)
    }

    pub fn sub(a: Expr, b: Expr) -> Self {
        Self::binary(BinOp::Sub, a, b)
    }

    pub fn mul(a: Expr, b: Expr) -> Self {
        Self::binary(BinOp::Mul, a, b)
    }

    pub fn div(a: Expr, b: Expr) -> Self {
        Self::binary(BinOp::Div, a, b)
    }

    pub fn pow(a: Expr, b: Expr) -> Self {
        Self::binary(BinOp::Pow, a, b)
    }

    pub fn neg(a: Expr) -> Self {
        Self::unary(UnaryOp::Neg, a)
    }

    pub fn sq(a: Expr) -> Self {
        Self::unary(UnaryOp::Square, a)
    }

    pub fn is_zero(&self) -> bool {
        matches!(self, Expr::Num(v) if *v == 0.0)
    }

    pub fn is_one(&self) -> bool {
        matches!(self, Expr::Num(v) if *v == 1.0)
    }

    /// The integer value of a constant with `|v| <= MAX_EXACT_INT`.
    ///
    /// Larger integral `f64` values return `None`: they may be the rounded result of an inexact
    /// operation, and folding them would prove false integer identities.
    pub fn as_exact_int(&self) -> Option<i64> {
        match self {
            Expr::Num(v) if v.fract() == 0.0 && v.abs() <= MAX_EXACT_INT as f64 => Some(*v as i64),
            _ => None,
        }
    }

    /// True for `a ^ N` with a literal integer `N >= 0`, the only power the certificate
    /// semantics interprets. Every other power is written with the uninterpreted head `rpow`.
    pub fn is_natural_pow(&self) -> bool {
        matches!(self, Expr::Binary(BinOp::Pow, _, n) if n.as_exact_int().is_some_and(|k| k >= 0))
    }

    /// `Err` if some constant is non-finite or some variable name is not an identifier.
    pub fn check_representable(&self) -> Result<(), FormatError> {
        match self {
            Expr::Num(v) if !v.is_finite() => Err(FormatError::NonFinite(*v)),
            Expr::Num(_) => Ok(()),
            Expr::Var(s) if !is_identifier(s) => Err(FormatError::InvalidIdentifier(s.clone())),
            Expr::Var(_) => Ok(()),
            Expr::Unary(_, a) => a.check_representable(),
            Expr::Binary(_, l, r) => {
                l.check_representable()?;
                r.check_representable()
            }
        }
    }

    /// Count total AST nodes.
    pub fn node_count(&self) -> usize {
        match self {
            Expr::Num(_) | Expr::Var(_) => 1,
            Expr::Unary(_, a) => 1 + a.node_count(),
            Expr::Binary(_, l, r) => 1 + l.node_count() + r.node_count(),
        }
    }

    /// Collect all distinct free variables in deterministic sorted order.
    pub fn free_vars(&self) -> Vec<String> {
        let mut set = BTreeSet::new();
        self.collect_vars(&mut set);
        set.into_iter().collect()
    }

    fn collect_vars(&self, out: &mut BTreeSet<String>) {
        match self {
            Expr::Num(_) => {}
            Expr::Var(s) => {
                out.insert(s.clone());
            }
            Expr::Unary(_, a) => a.collect_vars(out),
            Expr::Binary(_, l, r) => {
                l.collect_vars(out);
                r.collect_vars(out);
            }
        }
    }

    /// Count total variable occurrences (higher means worse interval dependency overestimation).
    pub fn var_occurrences(&self) -> usize {
        match self {
            Expr::Num(_) => 0,
            Expr::Var(_) => 1,
            Expr::Unary(_, a) => a.var_occurrences(),
            Expr::Binary(_, l, r) => l.var_occurrences() + r.var_occurrences(),
        }
    }

    /// Substitute a variable with a replacement expression.
    pub fn substitute(&self, var_name: &str, replacement: &Expr) -> Expr {
        match self {
            Expr::Num(v) => Expr::Num(*v),
            Expr::Var(s) if s == var_name => replacement.clone(),
            Expr::Var(s) => Expr::Var(s.clone()),
            Expr::Unary(op, a) => Expr::unary(*op, a.substitute(var_name, replacement)),
            Expr::Binary(op, l, r) => Expr::binary(
                *op,
                l.substitute(var_name, replacement),
                r.substitute(var_name, replacement),
            ),
        }
    }

    /// Serialize to the S-expression format read by the Lean checker `axioma-check`.
    ///
    /// Constants are exact: `(int N)` for integers with `|N| <= 2^53` and `(rat P Q)` with the
    /// dyadic value in lowest terms for every other finite `f64`. Distinct constants therefore
    /// never share a text. A power is written `(pow A (int N))` only for a literal `N >= 0` and
    /// `(rpow A B)` otherwise.
    pub fn to_sexpr(&self) -> Result<String, FormatError> {
        self.check_representable()?;
        let mut out = String::new();
        self.push_sexpr(&mut out);
        Ok(out)
    }

    fn push_sexpr(&self, out: &mut String) {
        match self {
            Expr::Num(v) => {
                if let Some(i) = self.as_exact_int() {
                    let _ = write!(out, "(int {})", i);
                } else if let Some((p, q)) = exact_dyadic(*v) {
                    let _ = write!(out, "(rat {} {})", p, q);
                }
            }
            Expr::Var(s) => {
                let _ = write!(out, "(var {})", s);
            }
            Expr::Unary(op, a) => {
                let _ = write!(out, "({} ", op.name());
                a.push_sexpr(out);
                out.push(')');
            }
            Expr::Binary(op, l, r) => {
                let head = if *op == BinOp::Pow && !self.is_natural_pow() {
                    "rpow"
                } else {
                    op.name()
                };
                let _ = write!(out, "({} ", head);
                l.push_sexpr(out);
                out.push(' ');
                r.push_sexpr(out);
                out.push(')');
            }
        }
    }

    /// Render as LaTeX with parentheses that keep the tree structure.
    ///
    /// `parse_latex(e.to_latex()?)` returns `e` up to one notational identification: `sq(a)` and
    /// `a ^ 2` are both typeset as `a^{2}` and read back as `sq(a)`.
    pub fn to_latex(&self) -> Result<String, FormatError> {
        self.check_representable()?;
        let mut out = String::new();
        self.push_latex(&mut out);
        Ok(out)
    }

    fn latex_level(&self) -> LatexLevel {
        match self {
            Expr::Num(v) if *v < 0.0 => LatexLevel::Neg,
            Expr::Num(v) if latex_scientific(*v).is_some() => LatexLevel::Product,
            Expr::Num(_) | Expr::Var(_) => LatexLevel::Atom,
            Expr::Unary(UnaryOp::Neg, _) => LatexLevel::Neg,
            Expr::Unary(..) => LatexLevel::Group,
            Expr::Binary(BinOp::Add | BinOp::Sub, ..) => LatexLevel::Sum,
            Expr::Binary(BinOp::Mul, ..) => LatexLevel::Product,
            Expr::Binary(..) => LatexLevel::Group,
        }
    }

    fn push_latex_operand(&self, out: &mut String, bare: &[LatexLevel]) {
        if bare.contains(&self.latex_level()) {
            self.push_latex(out);
        } else {
            out.push_str("\\left(");
            self.push_latex(out);
            out.push_str("\\right)");
        }
    }

    fn push_latex_call(out: &mut String, head: &str, args: &[&Expr]) {
        let _ = write!(out, "\\{}\\left(", head);
        for (i, a) in args.iter().enumerate() {
            if i > 0 {
                out.push_str(", ");
            }
            a.push_latex(out);
        }
        out.push_str("\\right)");
    }

    fn push_latex(&self, out: &mut String) {
        use LatexLevel::{Atom, Group, Neg, Product, Sum};
        match self {
            Expr::Num(v) => match latex_scientific(*v) {
                Some((m, e)) => {
                    let _ = write!(out, "{} \\times 10^{{{}}}", m, e);
                }
                // `-0.0` equals `0.0` here and must not print a sign.
                None if *v == 0.0 => out.push('0'),
                None => {
                    let _ = write!(out, "{}", v);
                }
            },
            Expr::Var(s) if s.len() == 1 && s != "_" => out.push_str(s),
            Expr::Var(s) if LATEX_GREEK.contains(&s.as_str()) => {
                let _ = write!(out, "\\{}", s);
            }
            Expr::Var(s) => {
                let _ = write!(out, "\\mathrm{{{}}}", s.replace('_', "\\_"));
            }
            Expr::Unary(op, a) => match op {
                UnaryOp::Neg => {
                    out.push('-');
                    // `-3` denotes the literal, so a negated positive literal keeps parentheses.
                    let bare: &[LatexLevel] =
                        if matches!(**a, Expr::Num(_)) { &[] } else { &[Atom, Group] };
                    a.push_latex_operand(out, bare);
                }
                UnaryOp::Square => {
                    a.push_latex_operand(out, &[Atom]);
                    out.push_str("^{2}");
                }
                UnaryOp::Sqrt => {
                    out.push_str("\\sqrt{");
                    a.push_latex(out);
                    out.push('}');
                }
                UnaryOp::Abs => {
                    out.push_str("\\left|");
                    a.push_latex(out);
                    out.push_str("\\right|");
                }
                UnaryOp::Sin | UnaryOp::Cos | UnaryOp::Exp | UnaryOp::Ln => {
                    Self::push_latex_call(out, op.name(), &[a]);
                }
            },
            Expr::Binary(op, l, r) => match op {
                BinOp::Add | BinOp::Sub => {
                    l.push_latex_operand(out, &[Sum, Product, Neg, Group, Atom]);
                    let _ = write!(out, " {} ", op.symbol());
                    r.push_latex_operand(out, &[Product, Group, Atom]);
                }
                BinOp::Mul => {
                    l.push_latex_operand(out, &[Product, Group, Atom]);
                    out.push_str(" \\cdot ");
                    r.push_latex_operand(out, &[Group, Atom]);
                }
                BinOp::Div => {
                    out.push_str("\\frac{");
                    l.push_latex(out);
                    out.push_str("}{");
                    r.push_latex(out);
                    out.push('}');
                }
                BinOp::Pow => {
                    l.push_latex_operand(out, &[Atom]);
                    out.push_str("^{");
                    r.push_latex(out);
                    out.push('}');
                }
                BinOp::Min | BinOp::Max => Self::push_latex_call(out, op.name(), &[l, r]),
            },
        }
    }

    /// Serialize to flat Polish prefix token list for `Implicate` neural tokenizer.
    pub fn to_prefix_tokens(&self) -> Vec<String> {
        let mut out = Vec::new();
        self.push_prefix_tokens(&mut out);
        out
    }

    fn push_prefix_tokens(&self, out: &mut Vec<String>) {
        match self {
            Expr::Num(v) => {
                if let Some(i) = self.as_exact_int() {
                    out.push(format!("INT:{}", i));
                } else {
                    out.push(format!("NUM:{:.6e}", v));
                }
            }
            Expr::Var(s) => out.push(format!("VAR:{}", s)),
            Expr::Unary(op, a) => {
                out.push(format!("OP:{}", op.name()));
                a.push_prefix_tokens(out);
            }
            Expr::Binary(op, l, r) => {
                out.push(format!("OP:{}", op.name()));
                l.push_prefix_tokens(out);
                r.push_prefix_tokens(out);
            }
        }
    }
}

/// Binding strength of a typeset expression, used to decide where parentheses are needed.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum LatexLevel {
    Sum,
    Product,
    Neg,
    /// Self-delimiting, but parenthesised as the base of a power (`\left(\sin(x)\right)^{2}`).
    Group,
    Atom,
}

/// Variable names typeset as Greek letters. `pi` is absent: the parsers read it as the constant.
pub(crate) const LATEX_GREEK: [&str; 21] = [
    "alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta", "iota", "kappa",
    "lambda", "mu", "nu", "xi", "rho", "sigma", "tau", "phi", "chi", "psi", "omega",
];

/// Mantissa and exponent for constants whose plain decimal form would be unreadably long.
pub(crate) fn latex_scientific(v: f64) -> Option<(String, String)> {
    if v == 0.0 || (1e-6..1e15).contains(&v.abs()) {
        return None;
    }
    let text = format!("{:e}", v);
    let (m, e) = text.split_once('e')?;
    Some((m.to_string(), e.to_string()))
}

/// Infix form accepted by `parse_expr`, which reads back the identical tree for every expression
/// that passes [`Expr::check_representable`]. Negative constants are always parenthesised: `-3 ^ 2`
/// would otherwise be read as `-(3 ^ 2)`. Non-finite constants have no literal and are written as
/// quotients with the same value, since the parser would read `inf` and `NaN` as variables.
impl fmt::Display for Expr {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Expr::Num(v) => {
                if *v == 0.0 {
                    // `Expr::Num(-0.0)` equals `Expr::Num(0.0)`; its sign would be read as `neg`.
                    write!(f, "0")
                } else if !v.is_finite() {
                    let sign = if v.is_nan() { "0" } else if *v > 0.0 { "1" } else { "-1" };
                    write!(f, "({} / 0)", sign)
                } else if *v < 0.0 {
                    write!(f, "({})", v)
                } else {
                    write!(f, "{}", v)
                }
            }
            Expr::Var(s) => write!(f, "{}", s),
            // `(-3)` denotes the literal, `(-(3))` its negation applied to the literal 3.
            Expr::Unary(UnaryOp::Neg, a) if matches!(&**a, Expr::Num(v) if *v >= 0.0) => {
                write!(f, "(-({}))", a)
            }
            Expr::Unary(UnaryOp::Neg, a) => write!(f, "(-{})", a),
            Expr::Unary(op, a) => write!(f, "{}({})", op.name(), a),
            Expr::Binary(BinOp::Min, l, r) => write!(f, "min({}, {})", l, r),
            Expr::Binary(BinOp::Max, l, r) => write!(f, "max({}, {})", l, r),
            Expr::Binary(op, l, r) => write!(f, "({} {} {})", l, op.symbol(), r),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::dataset_gen::SplitMix64;
    use crate::parser::{parse_expr, parse_latex};

    const UNARY: [UnaryOp; 8] = [
        UnaryOp::Neg,
        UnaryOp::Sin,
        UnaryOp::Cos,
        UnaryOp::Exp,
        UnaryOp::Ln,
        UnaryOp::Sqrt,
        UnaryOp::Abs,
        UnaryOp::Square,
    ];
    const BINARY: [BinOp; 7] = [
        BinOp::Add,
        BinOp::Sub,
        BinOp::Mul,
        BinOp::Div,
        BinOp::Pow,
        BinOp::Min,
        BinOp::Max,
    ];

    fn random_tree(rng: &mut SplitMix64, depth: usize) -> Expr {
        const NAMES: [&str; 6] = ["x", "y", "dq", "c_1", "theta", "_"];
        if depth == 0 {
            return match rng.gen_range_usize(4) {
                0 => Expr::int(rng.gen_range_i64(-5, 5)),
                1 => Expr::num((rng.next_f64() - 0.5) * 10f64.powi(rng.gen_range_i64(-25, 25) as i32)),
                _ => Expr::var(NAMES[rng.gen_range_usize(6)]),
            };
        }
        if rng.gen_range_usize(3) == 0 {
            Expr::unary(UNARY[rng.gen_range_usize(8)], random_tree(rng, depth - 1))
        } else {
            let l = random_tree(rng, depth - 1);
            let r = random_tree(rng, depth - 1);
            Expr::binary(BINARY[rng.gen_range_usize(7)], l, r)
        }
    }

    /// Children in every position where parentheses or a sign could be lost.
    fn delicate_operands() -> Vec<Expr> {
        let x = || Expr::var("x");
        vec![
            x(),
            Expr::int(3),
            Expr::int(-3),
            Expr::num(-0.5),
            Expr::num(5e-324),
            Expr::num(-f64::MAX),
            Expr::Num(-0.0),
            Expr::neg(x()),
            Expr::neg(Expr::int(3)),
            Expr::neg(Expr::int(-3)),
            Expr::neg(Expr::neg(Expr::int(0))),
            Expr::add(x(), Expr::int(-1)),
            Expr::sub(Expr::int(-1), x()),
            Expr::mul(Expr::int(-2), x()),
            Expr::div(x(), Expr::int(-2)),
            Expr::pow(Expr::int(-3), Expr::int(2)),
            Expr::neg(Expr::pow(Expr::int(3), Expr::int(2))),
            Expr::sq(Expr::int(-3)),
        ]
    }

    #[test]
    fn infix_round_trip_is_the_identity() {
        let neg_base = Expr::pow(Expr::num(-3.0), Expr::var("x"));
        assert_eq!(neg_base.to_string(), "((-3) ^ x)");
        assert_eq!(parse_expr("-3 ^ 2").unwrap(), Expr::neg(Expr::pow(Expr::int(3), Expr::int(2))));
        // A negative zero that bypassed `Expr::num` equals zero and prints like it.
        let zero_base = Expr::pow(Expr::Num(-0.0), Expr::var("x"));
        assert_eq!(parse_latex(&zero_base.to_latex().unwrap()).as_ref(), Ok(&zero_base));
        let check = |e: &Expr| {
            assert_eq!(e.check_representable(), Ok(()));
            assert_eq!(parse_expr(&e.to_string()).as_ref(), Ok(e), "{}", e);
        };
        let operands = delicate_operands();
        for l in &operands {
            for op in UNARY {
                check(&Expr::unary(op, l.clone()));
            }
            for r in &operands {
                for op in BINARY {
                    check(&Expr::binary(op, l.clone(), r.clone()));
                }
            }
        }
        let mut rng = SplitMix64::new(11);
        for i in 0..20_000 {
            check(&random_tree(&mut rng, i % 5));
        }
    }

    /// Expressions without a faithful text are refused by the checked formats, and `Display` does
    /// not turn a non-finite constant into a variable.
    #[test]
    fn reserved_names_and_non_finite_constants() {
        for name in ["pi", "PI", "", "2x", "a b", "x)"] {
            let e = Expr::add(Expr::var(name), Expr::int(1));
            assert_eq!(e.check_representable(), Err(FormatError::InvalidIdentifier(name.into())));
            assert!(e.to_latex().is_err() && e.to_sexpr().is_err());
        }
        assert_eq!(parse_expr("pi"), Ok(Expr::num(std::f64::consts::PI)));
        assert_eq!(parse_latex(r"\pi"), Ok(Expr::num(std::f64::consts::PI)));
        assert!(parse_latex(r"\mathrm{pi}").is_err());
        for v in [f64::INFINITY, f64::NEG_INFINITY, f64::NAN] {
            let e = Expr::pow(Expr::num(v), Expr::int(1));
            assert!(e.check_representable().is_err());
            let again = parse_expr(&e.to_string()).unwrap();
            assert!(again.free_vars().is_empty(), "{}", e);
            let value = crate::tape::Tape::compile(&again, &[]).eval_scalar(&[]);
            assert!(value == v || (value.is_nan() && v.is_nan()), "{}", e);
        }
    }

    /// `a ^ 2` and `sq(a)` share one LaTeX notation.
    fn squares_as_sq(e: &Expr) -> Expr {
        match e {
            Expr::Num(_) | Expr::Var(_) => e.clone(),
            Expr::Unary(op, a) => Expr::unary(*op, squares_as_sq(a)),
            Expr::Binary(BinOp::Pow, a, n) if **n == Expr::int(2) => Expr::sq(squares_as_sq(a)),
            Expr::Binary(op, l, r) => Expr::binary(*op, squares_as_sq(l), squares_as_sq(r)),
        }
    }

    #[test]
    fn latex_round_trip_keeps_the_tree() {
        let show = |s: &str| parse_expr(s).unwrap().to_latex().unwrap();
        assert_eq!(show("(x + 1) * -y^2"), r"\left(x + 1\right) \cdot \left(-y^{2}\right)");
        assert_eq!(show("sin(x)^2 / (x - (y - 1))"), r"\frac{\left(\sin\left(x\right)\right)^{2}}{x - \left(y - 1\right)}");
        assert_eq!(show("(-3)^x"), r"\left(-3\right)^{x}");
        assert_eq!(show("dq * theta"), r"\mathrm{dq} \cdot \theta");
        let mut rng = SplitMix64::new(12);
        for i in 0..20_000 {
            let e = random_tree(&mut rng, i % 5);
            let tex = e.to_latex().unwrap();
            assert_eq!(parse_latex(&tex).as_ref(), Ok(&squares_as_sq(&e)), "{}", tex);
        }
        assert!(Expr::num(f64::NAN).to_latex().is_err());
        for bad in ["x y", "2x", "x^2", r"\frac{x}", r"\left(x", r"x \times 3", r"\tan\left(x\right)"] {
            assert!(parse_latex(bad).is_err(), "{}", bad);
        }
    }

    #[test]
    fn literals_that_round_to_another_short_decimal_are_refused() {
        for text in ["1.00000000000000000001", "0.49999999999999999999", "9007199254740993", "1e-400", "0.5e-9223372036854775808", "1e400", "1.2.3", "1e"] {
            assert!(parse_expr(text).is_err(), "{}", text);
            assert!(parse_latex(text).is_err(), "{}", text);
        }
        for (text, value) in [
            ("1.000", 1.0),
            ("0.0e-999999999999999999999", 0.0),
            ("0025000e-4", 2.5),
            (".5", 0.5),
            ("9007199254740992", 9007199254740992.0),
            ("0.1000000000000000055511151231257827", 0.1),
            ("1.00000000000000012", 1.0000000000000002),
            ("4.9e-324", 5e-324),
        ] {
            assert_eq!(parse_expr(text), Ok(Expr::num(value)), "{}", text);
        }
        // The exponent belongs to the literal: the mantissa alone rounds to 1.
        let tex = r"1.0000000000000001 \times 10^{30}";
        assert_eq!(parse_latex(tex), Ok(Expr::num(1.0000000000000001e30)));
        assert!(parse_latex("1.0000000000000001").is_err());
    }

    #[test]
    fn certificate_constants_are_exact_and_in_lowest_terms() {
        for (v, text) in [
            (0.0, "(int 0)"),
            (-7.0, "(int -7)"),
            (9007199254740992.0, "(int 9007199254740992)"),
            (9007199254740994.0, "(rat 9007199254740994 1)"),
            (-0.75, "(rat -3 4)"),
            (0.1, "(rat 3602879701896397 36028797018963968)"),
            (1e23, "(rat 99999999999999991611392 1)"),
        ] {
            assert_eq!(Expr::num(v).to_sexpr().unwrap(), text);
        }
        // Constants below 1e-12 used to be written as 0.000000000000.
        assert_ne!(Expr::num(1e-13).to_sexpr(), Expr::num(2e-13).to_sexpr());
        let (p, q) = exact_dyadic(f64::from_bits(1)).unwrap();
        assert_eq!((p.as_str(), q.len()), ("1", 324));
        assert!(q.starts_with("202402253307310618352495346718917307049556649764142118356901358"));
        let max = exact_dyadic(f64::MAX).unwrap().0;
        assert!(max.starts_with("17976931348623157081452742373170435679807") && max.len() == 309);
        assert!(max.ends_with("299881250404026184124858368"));
        assert!(Expr::num(f64::INFINITY).to_sexpr().is_err());
    }

    #[test]
    fn powers_are_written_with_the_head_the_checker_expects() {
        for (src, text) in [
            ("x^3", "(pow (var x) (int 3))"),
            ("x^0", "(pow (var x) (int 0))"),
            ("x^(-1)", "(rpow (var x) (int -1))"),
            ("x^0.5", "(rpow (var x) (rat 1 2))"),
            ("x^y", "(rpow (var x) (var y))"),
            ("min(x, 1/y)", "(min (var x) (div (int 1) (var y)))"),
        ] {
            assert_eq!(parse_expr(src).unwrap().to_sexpr().unwrap(), text);
        }
    }
}
