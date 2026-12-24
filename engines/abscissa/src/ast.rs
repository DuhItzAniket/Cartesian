//! Typed Mathematical and Variational Expression AST for Axis 1 (`Abscissa`).

use std::collections::BTreeSet;
use std::fmt;
use std::hash::{Hash, Hasher};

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

    pub fn int(n: i64) -> Self {
        Expr::Num(n as f64)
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

    pub fn as_exact_int(&self) -> Option<i64> {
        if let Expr::Num(v) = self {
            if v.is_finite() && v.fract() == 0.0 && *v >= (i64::MIN as f64) && *v <= (i64::MAX as f64)
            {
                return Some(*v as i64);
            }
        }
        None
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

    /// Serialize to canonical S-expression format consumed by Lean 4 `Axioma` (`axioma-check`).
    pub fn to_sexpr(&self) -> String {
        match self {
            Expr::Num(v) => {
                if let Some(i) = self.as_exact_int() {
                    format!("(int {})", i)
                } else {
                    format!("(num {:.12})", v)
                }
            }
            Expr::Var(s) => format!("(var {})", s),
            Expr::Unary(op, a) => format!("({} {})", op.name(), a.to_sexpr()),
            Expr::Binary(op, l, r) => format!("({} {} {})", op.name(), l.to_sexpr(), r.to_sexpr()),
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

impl fmt::Display for Expr {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Expr::Num(v) => {
                if let Some(i) = self.as_exact_int() {
                    write!(f, "{}", i)
                } else {
                    write!(f, "{}", v)
                }
            }
            Expr::Var(s) => write!(f, "{}", s),
            Expr::Unary(UnaryOp::Neg, a) => write!(f, "(-{})", a),
            Expr::Unary(op, a) => write!(f, "{}({})", op.name(), a),
            Expr::Binary(BinOp::Min, l, r) => write!(f, "min({}, {})", l, r),
            Expr::Binary(BinOp::Max, l, r) => write!(f, "max({}, {})", l, r),
            Expr::Binary(op, l, r) => write!(f, "({} {} {})", l, op.symbol(), r),
        }
    }
}
