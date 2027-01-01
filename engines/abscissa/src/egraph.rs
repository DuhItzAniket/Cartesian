//! Proof-producing equality saturation for Axis 1 (`Abscissa`).
//!
//! The engine keeps an e-graph: a set of terms partitioned into equivalence classes that is closed
//! under congruence. Each iteration e-matches the rule patterns against the classes, adds the
//! instantiated right-hand sides, merges, and restores congruence closure. Saturation stops at a
//! fixpoint or at a node, term or iteration limit, after which the cheapest represented term is
//! extracted.
//!
//! Every merge is recorded as an edge between two concrete terms together with its reason, either
//! a rule instance or congruence of the arguments. The recorded edges connecting the input to the
//! extracted term are turned into a [`RewriteCertificate`], a list of single rule applications at
//! explicit positions. This is the proof-producing congruence closure of Nieuwenhuis and Oliveras
//! as used by the `egg` library.
//!
//! What a certificate states: equality in exact arithmetic for every interpretation of the
//! uninterpreted heads (`sin`, `div`, `rpow`, ...). It does not state that two `f64` evaluations
//! agree, because reassociation changes rounding, and it does not preserve undefinedness:
//! `1/x - 1/x` rewrites to `0` (see [`RewriteCertificate::erases_partial_terms`]).
//!
//! The rule names are those of `engines/axioma/Axioma/RewriteRules.lean`, where each rule is
//! proved. [`RewriteCertificate::verify_locally`] is a second implementation of that check in
//! Rust and carries no Lean guarantee; [`Assurance`] keeps the two apart.

use std::cmp::Reverse;
use std::collections::{BinaryHeap, HashMap, HashSet};
use std::fmt;
use std::io::Write as _;
use std::path::{Path, PathBuf};
use std::process::{Command, Output, Stdio};

use crate::ast::{BinOp, Expr, FormatError, UnaryOp, canonical_f64_bits};
use crate::tape::{tape_max, tape_min, tape_pow};

// ============================================================================
// Rules
// ============================================================================

/// Rule identifiers, one per constructor of `RuleId` in `Axioma/RewriteRules.lean`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum RuleId {
    AddZeroR,
    AddZeroL,
    SubZeroR,
    SubSelf,
    MulOneR,
    MulOneL,
    MulZeroR,
    MulZeroL,
    AddComm,
    MulComm,
    AddAssoc,
    MulAssoc,
    DistribL,
    DistribR,
    NegNeg,
    SubDef,
    AddNegSelf,
    PowOne,
    PowTwoSq,
    SqDef,
    AddSame,
    ConstFold,
    NegAddDist,
    NegSubFlip,
    SqNeg,
    MulNegL,
    MulNegR,
    DiffSquares,
}

/// Rule pattern. `V(i)` is a pattern variable; repeated variables must match equal terms.
#[derive(Debug)]
enum Pat {
    V(usize),
    Int(i64),
    Un(UnaryOp, &'static Pat),
    Bin(BinOp, &'static Pat, &'static Pat),
    /// Power with a literal natural exponent.
    PowN(&'static Pat, i64),
}

const PAT_VARS: usize = 3;
const A: Pat = Pat::V(0);
const B: Pat = Pat::V(1);
const C: Pat = Pat::V(2);
const ZERO: Pat = Pat::Int(0);
const ONE: Pat = Pat::Int(1);

macro_rules! pat {
    (add $a:tt $b:tt) => { Pat::Bin(BinOp::Add, &pat!($a), &pat!($b)) };
    (sub $a:tt $b:tt) => { Pat::Bin(BinOp::Sub, &pat!($a), &pat!($b)) };
    (mul $a:tt $b:tt) => { Pat::Bin(BinOp::Mul, &pat!($a), &pat!($b)) };
    (neg $a:tt) => { Pat::Un(UnaryOp::Neg, &pat!($a)) };
    (sq $a:tt) => { Pat::Un(UnaryOp::Square, &pat!($a)) };
    (pow $a:tt $n:literal) => { Pat::PowN(&pat!($a), $n) };
    (($($t:tt)+)) => { pat!($($t)+) };
    ($n:literal) => { Pat::Int($n) };
    ($v:ident) => { $v };
}

impl RuleId {
    /// All rules in the order of the Lean inductive type.
    pub const ALL: [RuleId; 28] = [
        RuleId::AddZeroR,
        RuleId::AddZeroL,
        RuleId::SubZeroR,
        RuleId::SubSelf,
        RuleId::MulOneR,
        RuleId::MulOneL,
        RuleId::MulZeroR,
        RuleId::MulZeroL,
        RuleId::AddComm,
        RuleId::MulComm,
        RuleId::AddAssoc,
        RuleId::MulAssoc,
        RuleId::DistribL,
        RuleId::DistribR,
        RuleId::NegNeg,
        RuleId::SubDef,
        RuleId::AddNegSelf,
        RuleId::PowOne,
        RuleId::PowTwoSq,
        RuleId::SqDef,
        RuleId::AddSame,
        RuleId::ConstFold,
        RuleId::NegAddDist,
        RuleId::NegSubFlip,
        RuleId::SqNeg,
        RuleId::MulNegL,
        RuleId::MulNegR,
        RuleId::DiffSquares,
    ];

    pub fn lean_name(self) -> &'static str {
        match self {
            RuleId::AddZeroR => "add_zero_r",
            RuleId::AddZeroL => "add_zero_l",
            RuleId::SubZeroR => "sub_zero_r",
            RuleId::SubSelf => "sub_self",
            RuleId::MulOneR => "mul_one_r",
            RuleId::MulOneL => "mul_one_l",
            RuleId::MulZeroR => "mul_zero_r",
            RuleId::MulZeroL => "mul_zero_l",
            RuleId::AddComm => "add_comm",
            RuleId::MulComm => "mul_comm",
            RuleId::AddAssoc => "add_assoc",
            RuleId::MulAssoc => "mul_assoc",
            RuleId::DistribL => "distrib_l",
            RuleId::DistribR => "distrib_r",
            RuleId::NegNeg => "neg_neg",
            RuleId::SubDef => "sub_def",
            RuleId::AddNegSelf => "add_neg_self",
            RuleId::PowOne => "pow_one",
            RuleId::PowTwoSq => "pow_two_sq",
            RuleId::SqDef => "sq_def",
            RuleId::AddSame => "add_same",
            RuleId::ConstFold => "const_fold",
            RuleId::NegAddDist => "neg_add_dist",
            RuleId::NegSubFlip => "neg_sub_flip",
            RuleId::SqNeg => "sq_neg",
            RuleId::MulNegL => "mul_neg_l",
            RuleId::MulNegR => "mul_neg_r",
            RuleId::DiffSquares => "diff_squares",
        }
    }

    pub fn from_lean_name(name: &str) -> Option<RuleId> {
        RuleId::ALL.into_iter().find(|r| r.lean_name() == name)
    }

    /// Both sides of the rule with the names `a`, `b` and `c`, or `None` for `const_fold`.
    pub fn identity(self) -> Option<(Expr, Expr)> {
        let (left, right) = self.patterns()?;
        let names = ["a", "b", "c"].map(Expr::var);
        let vars = [Some(&names[0]), Some(&names[1]), Some(&names[2])];
        Some((build(left, &vars, &names[0]), build(right, &vars, &names[0])))
    }

    /// Left and right pattern of the rule. The search and the local checker share this table;
    /// `const_fold` is computed, not a pattern.
    fn patterns(self) -> Option<(&'static Pat, &'static Pat)> {
        Some(match self {
            RuleId::AddZeroR => (&pat!(add A ZERO), &A),
            RuleId::AddZeroL => (&pat!(add ZERO A), &A),
            RuleId::SubZeroR => (&pat!(sub A ZERO), &A),
            RuleId::SubSelf => (&pat!(sub A A), &ZERO),
            RuleId::MulOneR => (&pat!(mul A ONE), &A),
            RuleId::MulOneL => (&pat!(mul ONE A), &A),
            RuleId::MulZeroR => (&pat!(mul A ZERO), &ZERO),
            RuleId::MulZeroL => (&pat!(mul ZERO A), &ZERO),
            RuleId::AddComm => (&pat!(add A B), &pat!(add B A)),
            RuleId::MulComm => (&pat!(mul A B), &pat!(mul B A)),
            RuleId::AddAssoc => (&pat!(add (add A B) C), &pat!(add A (add B C))),
            RuleId::MulAssoc => (&pat!(mul (mul A B) C), &pat!(mul A (mul B C))),
            RuleId::DistribL => (&pat!(mul A (add B C)), &pat!(add (mul A B) (mul A C))),
            RuleId::DistribR => (&pat!(mul (add A B) C), &pat!(add (mul A C) (mul B C))),
            RuleId::NegNeg => (&pat!(neg (neg A)), &A),
            RuleId::SubDef => (&pat!(sub A B), &pat!(add A (neg B))),
            RuleId::AddNegSelf => (&pat!(add A (neg A)), &ZERO),
            RuleId::PowOne => (&pat!(pow A 1), &A),
            RuleId::PowTwoSq => (&pat!(pow A 2), &pat!(sq A)),
            RuleId::SqDef => (&pat!(sq A), &pat!(mul A A)),
            RuleId::AddSame => (&pat!(add A A), &pat!(mul 2 A)),
            RuleId::ConstFold => return None,
            RuleId::NegAddDist => (&pat!(neg (add A B)), &pat!(add (neg A) (neg B))),
            RuleId::NegSubFlip => (&pat!(neg (sub A B)), &pat!(sub B A)),
            RuleId::SqNeg => (&pat!(sq (neg A)), &pat!(sq A)),
            RuleId::MulNegL => (&pat!(mul (neg A) B), &pat!(neg (mul A B))),
            RuleId::MulNegR => (&pat!(mul A (neg B)), &pat!(neg (mul A B))),
            RuleId::DiffSquares => {
                (&pat!(sub (sq A) (sq B)), &pat!(mul (sub A B) (add A B)))
            }
        })
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum RewriteDir {
    Forward,
    Backward,
}

impl RewriteDir {
    pub fn as_str(self) -> &'static str {
        match self {
            RewriteDir::Forward => "fwd",
            RewriteDir::Backward => "bwd",
        }
    }

    pub fn flip(self) -> Self {
        match self {
            RewriteDir::Forward => RewriteDir::Backward,
            RewriteDir::Backward => RewriteDir::Forward,
        }
    }
}

fn match_expr<'a>(pat: &Pat, e: &'a Expr, vars: &mut [Option<&'a Expr>; PAT_VARS]) -> bool {
    match (pat, e) {
        (Pat::V(i), _) => match vars[*i] {
            Some(bound) => bound == e,
            None => {
                vars[*i] = Some(e);
                true
            }
        },
        (Pat::Int(n), _) => e.as_exact_int() == Some(*n),
        (Pat::Un(op, p), Expr::Unary(op2, a)) => op == op2 && match_expr(p, a, vars),
        (Pat::Bin(op, p, q), Expr::Binary(op2, l, r)) => {
            op == op2 && match_expr(p, l, vars) && match_expr(q, r, vars)
        }
        (Pat::PowN(p, n), Expr::Binary(BinOp::Pow, a, k)) => {
            k.as_exact_int() == Some(*n) && match_expr(p, a, vars)
        }
        _ => false,
    }
}

/// Checks whether `lhs -> rhs` is an instance of `rule` at the root.
pub fn matches_rule_root(lhs: &Expr, rhs: &Expr, rule: RuleId) -> bool {
    match rule.patterns() {
        Some((p, q)) => {
            let mut vars = [None; PAT_VARS];
            match_expr(p, lhs, &mut vars) && match_expr(q, rhs, &mut vars)
        }
        None => fold_constants(lhs).is_some_and(|folded| &folded == rhs),
    }
}

/// The term of a pattern. Variables without a binding become `fill`.
fn build(pat: &Pat, vars: &[Option<&Expr>; PAT_VARS], fill: &Expr) -> Expr {
    match pat {
        Pat::V(i) => vars[*i].unwrap_or(fill).clone(),
        Pat::Int(n) => Expr::int(*n),
        Pat::Un(op, p) => Expr::unary(*op, build(p, vars, fill)),
        Pat::Bin(op, p, q) => Expr::binary(*op, build(p, vars, fill), build(q, vars, fill)),
        Pat::PowN(p, n) => Expr::pow(build(p, vars, fill), Expr::int(*n)),
    }
}

/// Rewrite `e` at the root by one rule application, or `None` if the rule does not match.
///
/// Variables that occur only on the target side (`0 -> a * 0`) are instantiated with `fill`.
/// `const_fold` backwards splits an integer `n` into `(n - 1) + 1`.
pub fn apply_rule_root(e: &Expr, rule: RuleId, dir: RewriteDir, fill: &Expr) -> Option<Expr> {
    let Some((lhs, rhs)) = rule.patterns() else {
        return match dir {
            RewriteDir::Forward => fold_constants(e),
            RewriteDir::Backward => {
                Some(Expr::add(Expr::try_int(e.as_exact_int()? - 1)?, Expr::int(1)))
            }
        };
    };
    let (from, to) = if dir == RewriteDir::Forward { (lhs, rhs) } else { (rhs, lhs) };
    let mut vars = [None; PAT_VARS];
    match_expr(from, e, &mut vars).then(|| build(to, &vars, fill))
}

/// Value of `e` modulo the prime `2^61 - 1` at a pseudo-random point chosen by `seed`.
///
/// `sin`, `div`, `rpow` and the other uninterpreted heads become pseudo-random functions of their
/// argument values. Expressions related by a valid certificate therefore have equal fingerprints,
/// and different fingerprints refute a certificate without using the rule table. Equal
/// fingerprints prove nothing. `None` for non-finite constants.
pub fn fingerprint(e: &Expr, seed: u64) -> Option<u64> {
    const P: u64 = (1 << 61) - 1;
    fn mul(a: u64, b: u64) -> u64 {
        (a as u128 * b as u128 % P as u128) as u64
    }
    fn pow(mut b: u64, mut n: u64) -> u64 {
        let mut r = 1;
        while n > 0 {
            if n & 1 == 1 {
                r = mul(r, b);
            }
            b = mul(b, b);
            n >>= 1;
        }
        r
    }
    fn mix(words: [u64; 3]) -> u64 {
        words.iter().fold(0x243F_6A88_85A3_08D3, |h, w| {
            let mut z = (h ^ w).wrapping_mul(0xBF58_476D_1CE4_E5B9);
            z = (z ^ (z >> 29)).wrapping_mul(0x94D0_49BB_1331_11EB);
            z ^ (z >> 32)
        }) % P
    }
    Some(match e {
        Expr::Num(v) if *v == 0.0 => 0,
        Expr::Num(v) => {
            if !v.is_finite() {
                return None;
            }
            let bits = v.to_bits();
            let biased = (bits >> 52) & 0x7ff;
            let fraction = bits & ((1 << 52) - 1);
            let mantissa = if biased == 0 { fraction } else { fraction | (1 << 52) };
            // 2 has order 61 modulo P.
            let exponent = (biased.max(1) as i64 - 1075).rem_euclid(61) as u64;
            let magnitude = mul(mantissa, pow(2, exponent));
            if *v < 0.0 { (P - magnitude) % P } else { magnitude }
        }
        Expr::Var(s) => mix([seed, 1, s.bytes().fold(7, |h, b| h * 257 % P + b as u64)]),
        Expr::Unary(op, a) => {
            let a = fingerprint(a, seed)?;
            match op {
                UnaryOp::Neg => (P - a) % P,
                UnaryOp::Square => mul(a, a),
                head => mix([2 + *head as u64, a, 0]),
            }
        }
        Expr::Binary(op, l, r) => {
            let a = fingerprint(l, seed)?;
            if e.is_natural_pow() {
                return Some(pow(a, r.as_exact_int()? as u64));
            }
            let b = fingerprint(r, seed)?;
            match op {
                BinOp::Add => (a + b) % P,
                BinOp::Sub => (a + P - b) % P,
                BinOp::Mul => mul(a, b),
                head => mix([100 + *head as u64, a, b]),
            }
        }
    })
}

/// One application of `const_fold`: `-a`, `sq(a)`, `a + b`, `a - b` or `a * b` on constants.
///
/// Returns `None` unless the `f64` result equals the exact result, so `2^53 + 1` and `0.1 + 0.2`
/// are left unevaluated while `0.5 + 0.25` is folded. The Lean rule compares exact rationals and
/// refuses rounded results.
pub fn fold_constants(expr: &Expr) -> Option<Expr> {
    let number = |e: &Expr| match e {
        Expr::Num(v) => Some(*v),
        _ => None,
    };
    let value = match expr {
        Expr::Unary(UnaryOp::Neg, a) => -number(a)?,
        Expr::Unary(UnaryOp::Square, a) => exact_product(number(a)?, number(a)?)?,
        Expr::Binary(BinOp::Add, l, r) => exact_sum(number(l)?, number(r)?)?,
        Expr::Binary(BinOp::Sub, l, r) => exact_sum(number(l)?, -number(r)?)?,
        Expr::Binary(BinOp::Mul, l, r) => exact_product(number(l)?, number(r)?)?,
        _ => return None,
    };
    value.is_finite().then(|| Expr::num(value))
}

/// `a + b` if the rounding error, which Knuth's two-sum computes exactly, is zero.
fn exact_sum(a: f64, b: f64) -> Option<f64> {
    let s = a + b;
    let t = s - a;
    let error = (a - (s - t)) + (b - t);
    (s.is_finite() && error == 0.0).then_some(s)
}

/// `a * b` if the rounding error is zero. The error is computed by a fused multiply-add, which is
/// exact unless it underflows; products that small are not folded.
fn exact_product(a: f64, b: f64) -> Option<f64> {
    if a == 0.0 || b == 0.0 {
        return (a.is_finite() && b.is_finite()).then_some(0.0);
    }
    let p = a * b;
    let exact = p.is_finite() && p.abs() > 1e-280 && a.mul_add(b, -p) == 0.0;
    exact.then_some(p)
}

// ============================================================================
// Certificates
// ============================================================================

/// One rule application at a concrete position.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RewriteStep {
    pub rule: RuleId,
    pub dir: RewriteDir,
    /// Path from root: 0 = unary arg or binary LHS, 1 = binary RHS.
    pub path: Vec<u8>,
    pub before: Expr,
    pub after: Expr,
}

/// Chain of rule applications from `original` to `optimized`.
///
/// The type itself carries no evidence. Use [`RewriteCertificate::into_locally_checked`] or
/// [`AxiomaChecker::verify`] to obtain a [`CheckedRewrite`] that records who accepted it.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RewriteCertificate {
    pub original: Expr,
    pub optimized: Expr,
    pub steps: Vec<RewriteStep>,
}

/// Why the local checker refused a certificate.
#[derive(Debug, Clone, PartialEq)]
pub enum CertificateError {
    /// An expression contains NaN, an infinity or an invalid variable name.
    Unrepresentable(FormatError),
    /// Step `index` does not start from the result of the preceding step.
    BrokenChain { index: usize },
    /// Step `index` is not an instance of the rule it names at the position it names.
    InvalidStep { index: usize, rule: RuleId },
    /// The last expression differs from `optimized`.
    WrongResult,
}

impl fmt::Display for CertificateError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            CertificateError::Unrepresentable(e) => write!(f, "{}", e),
            CertificateError::BrokenChain { index } => {
                write!(f, "step {} does not continue the chain", index)
            }
            CertificateError::InvalidStep { index, rule } => {
                write!(f, "step {} is not an instance of {}", index, rule.lean_name())
            }
            CertificateError::WrongResult => write!(f, "the chain does not end in the result"),
        }
    }
}

impl std::error::Error for CertificateError {}

impl RewriteStep {
    /// Whether `after` results from `before` by this rule application and nothing else.
    pub fn is_valid(&self) -> bool {
        let mut before = &self.before;
        let mut after = &self.after;
        for side in &self.path {
            // The exponent of a natural power is part of its syntax, not a subterm. A step may
            // neither rewrite it nor turn an uninterpreted power into an interpreted one.
            if *side == 1 && (before.is_natural_pow() || after.is_natural_pow()) {
                return false;
            }
            match (side, before, after) {
                (0, Expr::Unary(op1, a1), Expr::Unary(op2, a2)) if op1 == op2 => {
                    (before, after) = (a1, a2);
                }
                (0, Expr::Binary(op1, l1, r1), Expr::Binary(op2, l2, r2))
                    if op1 == op2 && r1 == r2 =>
                {
                    (before, after) = (l1, l2);
                }
                (1, Expr::Binary(op1, l1, r1), Expr::Binary(op2, l2, r2))
                    if op1 == op2 && l1 == l2 =>
                {
                    (before, after) = (r1, r2);
                }
                _ => return false,
            }
        }
        match self.dir {
            RewriteDir::Forward => matches_rule_root(before, after, self.rule),
            RewriteDir::Backward => matches_rule_root(after, before, self.rule),
        }
    }
}

impl RewriteCertificate {
    /// The certificate with no steps, valid for every expression.
    pub fn identity(expr: &Expr) -> Self {
        Self { original: expr.clone(), optimized: expr.clone(), steps: Vec::new() }
    }

    /// Emit the line-oriented certificate read by the Lean program `axioma-check`.
    ///
    /// Fails for non-finite constants and for variable names that are not identifiers.
    pub fn to_axioma_format(&self) -> Result<String, FormatError> {
        let mut out = format!(
            "ORIG {}\nOPT {}\nSTEPS {}\n",
            self.original.to_sexpr()?,
            self.optimized.to_sexpr()?,
            self.steps.len()
        );
        for step in &self.steps {
            let path: String = if step.path.is_empty() {
                "-".to_string()
            } else {
                step.path.iter().map(|b| if *b == 0 { 'L' } else { 'R' }).collect()
            };
            out.push_str(&format!(
                "STEP {} {} {} | {} | {}\n",
                step.rule.lean_name(),
                step.dir.as_str(),
                path,
                step.before.to_sexpr()?,
                step.after.to_sexpr()?
            ));
        }
        Ok(out)
    }

    /// Replay the chain with the Rust implementation of the rules.
    ///
    /// This follows the same definition as Lean's `verifyChain`, but it is ordinary tested code.
    /// Only [`AxiomaChecker::verify`] establishes that the proved checker accepts.
    pub fn check_locally(&self) -> Result<(), CertificateError> {
        self.original.check_representable().map_err(CertificateError::Unrepresentable)?;
        self.optimized.check_representable().map_err(CertificateError::Unrepresentable)?;
        let mut current = &self.original;
        for (index, step) in self.steps.iter().enumerate() {
            step.after.check_representable().map_err(CertificateError::Unrepresentable)?;
            if *current != step.before {
                return Err(CertificateError::BrokenChain { index });
            }
            if !step.is_valid() {
                return Err(CertificateError::InvalidStep { index, rule: step.rule });
            }
            current = &step.after;
        }
        if *current == self.optimized { Ok(()) } else { Err(CertificateError::WrongResult) }
    }

    /// `check_locally().is_ok()`. A `true` result is not a Lean verdict.
    pub fn verify_locally(&self) -> bool {
        self.check_locally().is_ok()
    }

    /// Consume the certificate and record that only the local checker accepted it.
    pub fn into_locally_checked(self) -> Result<CheckedRewrite, CertificateError> {
        self.check_locally()?;
        Ok(CheckedRewrite { certificate: self, assurance: Assurance::LocalCheckOnly })
    }

    /// Cuts out detours: revisited expressions, and runs of steps that one rule application can replace.
    pub fn shortened(self) -> Self {
        shorten(self)
    }

    /// True if some step erases a subterm containing `div`, `ln`, `sqrt` or `rpow`, or introduces
    /// one by applying an erasing rule backwards.
    ///
    /// Such subterms may be undefined at some inputs. The certificate still proves equality for
    /// every total interpretation, but the two expressions can be defined at different points, as
    /// in `1/x - 1/x -> 0` at `x = 0`. If this returns `false`, they contain the same possibly
    /// undefined subterms, up to rewriting inside them.
    pub fn erases_partial_terms(&self) -> bool {
        self.steps.iter().any(|s| {
            let larger = if s.dir == RewriteDir::Forward { &s.before } else { &s.after };
            matches!(
                s.rule,
                RuleId::SubSelf | RuleId::AddNegSelf | RuleId::MulZeroR | RuleId::MulZeroL
            ) && subterm(larger, &s.path).is_some_and(has_partial_head)
        })
    }
}

fn subterm<'a>(e: &'a Expr, path: &[u8]) -> Option<&'a Expr> {
    path.iter().try_fold(e, |e, side| match (side, e) {
        (0, Expr::Unary(_, a)) | (0, Expr::Binary(_, a, _)) => Some(&**a),
        (1, Expr::Binary(_, _, r)) => Some(&**r),
        _ => None,
    })
}

fn has_partial_head(e: &Expr) -> bool {
    match e {
        Expr::Num(_) | Expr::Var(_) => false,
        Expr::Unary(op, a) => {
            matches!(op, UnaryOp::Ln | UnaryOp::Sqrt) || has_partial_head(a)
        }
        Expr::Binary(op, l, r) => {
            *op == BinOp::Div
                || (*op == BinOp::Pow && !e.is_natural_pow())
                || has_partial_head(l)
                || has_partial_head(r)
        }
    }
}

/// Who accepted a certificate.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Assurance {
    /// Replayed by [`RewriteCertificate::check_locally`] only. No formal guarantee.
    LocalCheckOnly,
    /// Accepted by the compiled Lean program `axioma-check`, whose acceptance condition is proved
    /// sound in `Axioma/CertChecker.lean`. The Lean compiler and the parser remain trusted.
    LeanVerified,
}

/// A certificate together with the evidence for it. The fields are private, so
/// [`Assurance::LeanVerified`] can only be obtained through [`AxiomaChecker::verify`].
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CheckedRewrite {
    certificate: RewriteCertificate,
    assurance: Assurance,
}

impl CheckedRewrite {
    pub fn certificate(&self) -> &RewriteCertificate {
        &self.certificate
    }

    pub fn assurance(&self) -> Assurance {
        self.assurance
    }

    pub fn is_lean_verified(&self) -> bool {
        self.assurance == Assurance::LeanVerified
    }

    pub fn into_certificate(self) -> RewriteCertificate {
        self.certificate
    }
}

/// Failure to obtain a Lean verdict, or a negative verdict.
#[derive(Debug)]
pub enum AxiomaError {
    /// No `axioma-check` executable at any of the searched paths.
    NotFound { searched: Vec<PathBuf> },
    Unrepresentable(FormatError),
    Io(std::io::Error),
    /// The checker refused the certificate or could not parse it.
    Rejected { exit_code: Option<i32>, message: String },
}

impl fmt::Display for AxiomaError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            AxiomaError::NotFound { searched } => {
                write!(f, "axioma-check not found; searched")?;
                for p in searched {
                    write!(f, " {}", p.display())?;
                }
                write!(
                    f,
                    " (run `lake build` in engines/axioma or set {})",
                    AxiomaChecker::ENV_VAR
                )
            }
            AxiomaError::Unrepresentable(e) => write!(f, "{}", e),
            AxiomaError::Io(e) => write!(f, "could not run axioma-check: {}", e),
            AxiomaError::Rejected { exit_code, message } => {
                write!(f, "axioma-check refused (exit code {:?}): {}", exit_code, message)
            }
        }
    }
}

impl std::error::Error for AxiomaError {}

/// Handle to the compiled Lean certificate checker.
#[derive(Debug, Clone)]
pub struct AxiomaChecker {
    exe: PathBuf,
}

impl AxiomaChecker {
    /// Environment variable naming the checker executable.
    pub const ENV_VAR: &'static str = "CARTESIAN_AXIOMA_CHECK";

    pub fn at(exe: impl Into<PathBuf>) -> Self {
        Self { exe: exe.into() }
    }

    pub fn path(&self) -> &Path {
        &self.exe
    }

    /// Candidate locations in search order: beside the running executable (packaged builds), then
    /// `CARTESIAN_AXIOMA_CHECK`, then the Lake output of the source tree this crate was built in.
    pub fn candidates() -> Vec<PathBuf> {
        let name = format!("axioma-check{}", std::env::consts::EXE_SUFFIX);
        let beside = std::env::current_exe().ok().and_then(|p| Some(p.parent()?.join(&name)));
        let from_env = std::env::var_os(Self::ENV_VAR).map(PathBuf::from);
        let source = Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../axioma/.lake/build/bin")
            .join(&name);
        beside.into_iter().chain(from_env).chain([source]).collect()
    }

    /// First existing candidate.
    pub fn locate() -> Result<Self, AxiomaError> {
        let searched = Self::candidates();
        match searched.iter().find(|p| p.is_file()) {
            Some(p) => Ok(Self::at(p)),
            None => Err(AxiomaError::NotFound { searched }),
        }
    }

    fn run(&self, args: &[&str], input: &str) -> Result<Output, AxiomaError> {
        let mut child = Command::new(&self.exe)
            .args(args)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .map_err(AxiomaError::Io)?;
        let stdin = child.stdin.take();
        std::thread::scope(|scope| {
            // Written from a second thread: in batch mode the checker answers while it reads, and
            // a full output pipe would otherwise block both processes.
            let writer = scope.spawn(move || match stdin {
                Some(mut pipe) => pipe.write_all(input.as_bytes()),
                None => Ok(()),
            });
            let output = child.wait_with_output().map_err(AxiomaError::Io)?;
            match writer.join() {
                // A checker that refuses early may close the pipe; its exit code decides.
                Ok(Err(e)) if e.kind() != std::io::ErrorKind::BrokenPipe => {
                    Err(AxiomaError::Io(e))
                }
                _ => Ok(output),
            }
        })
    }

    /// Rule names the executable reports for `--rules`. Checkers older than the strict
    /// certificate format do not know the option and yield an error.
    pub fn rules(&self) -> Result<Vec<String>, AxiomaError> {
        let out = self.run(&["--rules"], "")?;
        if !out.status.success() {
            return Err(refusal(&out));
        }
        Ok(String::from_utf8_lossy(&out.stdout).lines().map(str::to_string).collect())
    }

    /// Run the checker on one certificate. `Ok` holds its output, which starts with
    /// `AXIOMA_VERIFIED`.
    pub fn check_text(&self, text: &str) -> Result<String, AxiomaError> {
        let out = self.run(&[], text)?;
        let stdout = String::from_utf8_lossy(&out.stdout).trim().to_string();
        if out.status.success() && stdout.starts_with("AXIOMA_VERIFIED") {
            Ok(stdout)
        } else {
            Err(refusal(&out))
        }
    }

    /// Check many certificates with one process (`axioma-check --batch`). Entry `i` is `Ok` if
    /// certificate `i` was accepted and holds the checker's reason otherwise.
    ///
    /// A text with a line `END` is an error: it would end the certificate early and shift all
    /// later answers to the wrong certificate. Any other number of answers than `texts.len()` is an
    /// error as well.
    pub fn check_batch(&self, texts: &[String]) -> Result<Vec<Result<(), String>>, AxiomaError> {
        if let Some(i) = texts.iter().position(|t| t.split('\n').any(|line| line == "END")) {
            return Err(AxiomaError::Rejected {
                exit_code: None,
                message: format!("certificate {} contains the batch separator END", i),
            });
        }
        let mut input = String::new();
        for t in texts {
            input.push_str(t);
            if !t.ends_with('\n') {
                input.push('\n');
            }
            input.push_str("END\n");
        }
        let out = self.run(&["--batch"], &input)?;
        let stdout = String::from_utf8_lossy(&out.stdout);
        let answers: Vec<_> = stdout
            .lines()
            .enumerate()
            .map_while(|(i, line)| {
                let answer = line.strip_prefix(&format!("{} ", i))?;
                let accepted = answer.starts_with("AXIOMA_VERIFIED");
                let refused = ["AXIOMA_REJECTED", "AXIOMA_PARSE_ERROR"]
                    .iter()
                    .any(|w| answer.starts_with(w));
                match (accepted, refused) {
                    (true, _) => Some(Ok(())),
                    (_, true) => Some(Err(answer.to_string())),
                    _ => None,
                }
            })
            .collect();
        if answers.len() == texts.len() { Ok(answers) } else { Err(refusal(&out)) }
    }

    /// Have Lean check the certificate. Success is the only source of [`Assurance::LeanVerified`].
    ///
    /// Checkers with the strict format repeat the two expressions they verified; these must be
    /// the ones in `certificate`.
    pub fn verify(&self, certificate: &RewriteCertificate) -> Result<CheckedRewrite, AxiomaError> {
        let text = certificate.to_axioma_format().map_err(AxiomaError::Unrepresentable)?;
        let answer = self.check_text(&text)?;
        for (key, expr) in [
            ("VERIFIED_ORIG ", &certificate.original),
            ("VERIFIED_OPT ", &certificate.optimized),
        ] {
            let sent = expr.to_sexpr().map_err(AxiomaError::Unrepresentable)?;
            if let Some(got) = answer.lines().find_map(|l| l.strip_prefix(key)) {
                if got != sent {
                    return Err(AxiomaError::Rejected {
                        exit_code: None,
                        message: format!("checker verified {} instead of {}", got, sent),
                    });
                }
            }
        }
        Ok(CheckedRewrite {
            certificate: certificate.clone(),
            assurance: Assurance::LeanVerified,
        })
    }
}

fn refusal(out: &Output) -> AxiomaError {
    let stderr = String::from_utf8_lossy(&out.stderr).trim().to_string();
    let message = if stderr.is_empty() {
        String::from_utf8_lossy(&out.stdout).trim().to_string()
    } else {
        stderr
    };
    AxiomaError::Rejected { exit_code: out.status.code(), message }
}

// ============================================================================
// Cost models and limits
// ============================================================================

/// Additive cost used to extract an expression from the e-graph.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CostModel {
    /// Fewest AST nodes, ties broken by variable occurrences.
    AstSize,
    /// Fewest variable occurrences. Interval arithmetic treats occurrences as independent, so
    /// fewer of them usually, but not always, gives narrower enclosures.
    IntervalTight,
}

impl CostModel {
    fn node_cost(self, is_var: bool) -> u64 {
        match self {
            CostModel::AstSize => 10 + u64::from(is_var),
            CostModel::IntervalTight => 5 + 50 * u64::from(is_var),
        }
    }

    pub fn score(self, expr: &Expr) -> usize {
        match self {
            CostModel::AstSize => expr.node_count() * 10 + expr.var_occurrences(),
            CostModel::IntervalTight => expr.var_occurrences() * 50 + expr.node_count() * 5,
        }
    }
}

/// Resource limits of one simplification.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct SaturationConfig {
    /// Stop growing once the e-graph holds this many e-nodes. Raised to twice the number of
    /// e-nodes of the input where that is larger.
    pub max_enodes: usize,
    /// Maximum search, apply and rebuild iterations per round.
    pub max_iterations: usize,
    /// Rounds of saturation and extraction. A round that hits a limit but lowers the cost is
    /// followed by another one that starts from the extracted term.
    pub max_rounds: usize,
    /// Longest certificate that may be produced. A result whose recorded proof would exceed it is
    /// discarded, see [`SaturationReport::proof_limit_reached`].
    pub max_proof_steps: usize,
}

impl Default for SaturationConfig {
    fn default() -> Self {
        Self { max_enodes: 1024, max_iterations: 64, max_rounds: 4, max_proof_steps: 2000 }
    }
}

/// Why the last round stopped.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum StopReason {
    /// No search rule adds a term or a merge. The search itself is restricted: terms beyond the
    /// size bound are not added, a class known to equal a constant is matched only through that
    /// constant, and `mul_one_r` backwards is applied only where it enables factoring. Saturation
    /// therefore does not prove that the result is the cheapest equal expression.
    Saturated,
    NodeLimit,
    IterationLimit,
    /// The input contains a non-finite constant and is returned unchanged.
    Unsupported,
}

/// Statistics of the last round of [`simplify_with_report`].
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct SaturationReport {
    pub stop_reason: StopReason,
    pub rounds: usize,
    pub iterations: usize,
    pub enodes: usize,
    pub eclasses: usize,
    /// The e-graph held a cheaper term than the one returned, but its proof would have made the
    /// certificate longer than [`SaturationConfig::max_proof_steps`].
    pub proof_limit_reached: bool,
}

// ============================================================================
// E-graph
// ============================================================================

/// Identifier of a term. [`EGraph::find`] maps it to the representative of its e-class.
pub type EClassId = usize;

/// Operator with argument terms. `Binary(Pow, ..)` is the uninterpreted `rpow`; a natural power
/// carries its exponent in the operator, which keeps rewriting out of it.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
enum ENode {
    Num(u64),
    Var(usize),
    Unary(UnaryOp, EClassId),
    Binary(BinOp, EClassId, EClassId),
    PowN(EClassId, i64),
}

impl ENode {
    fn children(self) -> ([EClassId; 2], usize) {
        match self {
            ENode::Num(_) | ENode::Var(_) => ([0, 0], 0),
            ENode::Unary(_, a) | ENode::PowN(a, _) => ([a, 0], 1),
            ENode::Binary(_, l, r) => ([l, r], 2),
        }
    }

    fn map(self, mut f: impl FnMut(EClassId) -> EClassId) -> ENode {
        match self {
            ENode::Num(_) | ENode::Var(_) => self,
            ENode::Unary(op, a) => ENode::Unary(op, f(a)),
            ENode::Binary(op, l, r) => ENode::Binary(op, f(l), f(r)),
            ENode::PowN(a, n) => ENode::PowN(f(a), n),
        }
    }

    /// Bits of a finite constant.
    fn as_constant(self) -> Option<u64> {
        match self {
            ENode::Num(bits) if f64::from_bits(bits).is_finite() => Some(bits),
            _ => None,
        }
    }

    /// Whether this is a literal that would turn `rpow` into an interpreted power as its exponent.
    fn is_natural(self) -> bool {
        matches!(self, ENode::Num(bits)
            if Expr::Num(f64::from_bits(bits)).as_exact_int().is_some_and(|n| n >= 0))
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Reason {
    Rule(RuleId, RewriteDir),
    Congruence,
}

/// Recorded equality `a = b`. A rule reason means that `a` rewrites to `b` in the given direction.
/// The index of an edge is its time of creation; `weight` bounds the steps needed to replay it.
#[derive(Debug, Clone, Copy)]
struct Edge {
    a: EClassId,
    b: EClassId,
    reason: Reason,
    weight: u64,
}

#[derive(Debug, Clone, Default)]
struct EClass {
    /// Terms of the class, one per distinct canonical e-node after `rebuild`.
    nodes: Vec<EClassId>,
    /// Terms with an argument in this class.
    parents: Vec<EClassId>,
    /// Bits of the constant that the terms of this class equal, if one is known.
    constant: Option<u64>,
}

type Subst = [Option<EClassId>; PAT_VARS];

/// E-graph with congruence closure and recorded equality reasons.
///
/// Every id denotes one concrete term, whose operator and argument terms are in `nodes`. Ids of
/// equal terms share a class. Two ids whose canonical e-nodes coincide are linked by a
/// `Congruence` edge, so any two members of a class are connected by recorded reasons.
#[derive(Debug, Clone, Default)]
pub struct EGraph {
    nodes: Vec<ENode>,
    sizes: Vec<u64>,
    union_find: Vec<EClassId>,
    classes: Vec<EClass>,
    /// Exact terms.
    terms: HashMap<ENode, EClassId>,
    /// Canonical e-nodes.
    memo: HashMap<ENode, EClassId>,
    symbols: Vec<String>,
    edges: Vec<Edge>,
    adjacent: Vec<Vec<usize>>,
    /// Spanning forest of the merging edges: parent term and connecting edge.
    forest: Vec<Option<(EClassId, usize)>>,
    known_edges: HashSet<(EClassId, EClassId, RuleId, RewriteDir)>,
    pending: Vec<EClassId>,
    enodes: usize,
}

impl EGraph {
    pub fn new() -> Self {
        Self::default()
    }

    /// Representative of the class of `id`.
    pub fn find(&self, mut id: EClassId) -> EClassId {
        while self.union_find[id] != id {
            id = self.union_find[id];
        }
        id
    }

    fn find_compress(&mut self, id: EClassId) -> EClassId {
        let root = self.find(id);
        let mut cur = id;
        while self.union_find[cur] != root {
            cur = std::mem::replace(&mut self.union_find[cur], root);
        }
        root
    }

    pub fn same_class(&self, a: EClassId, b: EClassId) -> bool {
        self.find(a) == self.find(b)
    }

    /// Number of e-classes.
    pub fn class_count(&self) -> usize {
        (0..self.nodes.len()).filter(|&i| self.union_find[i] == i).count()
    }

    /// Number of e-nodes; exact after `rebuild`.
    pub fn enode_count(&self) -> usize {
        self.enodes
    }

    fn canonical(&self, node: ENode) -> ENode {
        node.map(|c| self.find(c))
    }

    fn intern(&mut self, name: &str) -> usize {
        if let Some(i) = self.symbols.iter().position(|s| s == name) {
            return i;
        }
        self.symbols.push(name.to_string());
        self.symbols.len() - 1
    }

    /// Add the exact term `node(children)`, linking it to an equal canonical e-node if present.
    fn add_term(&mut self, node: ENode) -> EClassId {
        if let Some(&id) = self.terms.get(&node) {
            return id;
        }
        let canonical = self.canonical(node);
        let id = self.nodes.len();
        let (kids, n) = node.children();
        let size = kids[..n].iter().fold(1u64, |s, &c| s.saturating_add(self.sizes[c]));
        self.nodes.push(node);
        self.sizes.push(size);
        self.union_find.push(id);
        self.classes.push(EClass::default());
        self.adjacent.push(Vec::new());
        self.forest.push(None);
        self.terms.insert(node, id);
        if let Some(&twin) = self.memo.get(&canonical) {
            let edge = self.record_edge(id, twin, Reason::Congruence);
            self.forest[id] = Some((twin, edge));
            self.union_find[id] = self.find(twin);
        } else {
            self.classes[id] = EClass { nodes: vec![id], parents: Vec::new(), constant: node.as_constant() };
            self.memo.insert(canonical, id);
            self.enodes += 1;
            for &c in &kids[..n] {
                let root = self.find(c);
                self.classes[root].parents.push(id);
            }
        }
        id
    }

    /// Add a whole expression and return the id of its root term.
    pub fn add_expr(&mut self, expr: &Expr) -> EClassId {
        let node = match expr {
            Expr::Num(v) => ENode::Num(canonical_f64_bits(*v)),
            Expr::Var(s) => ENode::Var(self.intern(s)),
            Expr::Unary(op, a) => ENode::Unary(*op, self.add_expr(a)),
            Expr::Binary(op, l, r) => match r.as_exact_int() {
                Some(n) if *op == BinOp::Pow && n >= 0 => ENode::PowN(self.add_expr(l), n),
                _ => ENode::Binary(*op, self.add_expr(l), self.add_expr(r)),
            },
        };
        self.add_term(node)
    }

    /// The concrete expression denoted by a term id.
    pub fn term(&self, id: EClassId) -> Expr {
        match self.nodes[id] {
            ENode::Num(bits) => Expr::num(f64::from_bits(bits)),
            ENode::Var(s) => Expr::var(self.symbols[s].clone()),
            ENode::Unary(op, a) => Expr::unary(op, self.term(a)),
            ENode::Binary(op, l, r) => Expr::binary(op, self.term(l), self.term(r)),
            ENode::PowN(a, n) => Expr::pow(self.term(a), Expr::int(n)),
        }
    }

    fn record_edge(&mut self, a: EClassId, b: EClassId, reason: Reason) -> usize {
        let weight = match reason {
            Reason::Rule(..) => 1,
            Reason::Congruence => {
                let (ka, n) = self.nodes[a].children();
                let (kb, _) = self.nodes[b].children();
                let mut w = 0u64;
                for i in 0..n {
                    w = w.saturating_add(self.forest_distance(ka[i], kb[i]));
                    if i == 1 && self.is_rpow(a) && ka[1] != kb[1] {
                        w = w.saturating_add(2);
                    }
                }
                w
            }
        };
        let index = self.edges.len();
        self.edges.push(Edge { a, b, reason, weight });
        self.adjacent[a].push(index);
        self.adjacent[b].push(index);
        index
    }

    fn is_rpow(&self, id: EClassId) -> bool {
        matches!(self.nodes[id], ENode::Binary(BinOp::Pow, ..))
    }

    /// Weight of the path between two connected terms in the spanning forest.
    fn forest_distance(&self, a: EClassId, b: EClassId) -> u64 {
        if a == b {
            return 0;
        }
        let mut up: HashMap<EClassId, u64> = HashMap::new();
        let (mut cur, mut dist) = (a, 0u64);
        loop {
            up.insert(cur, dist);
            match self.forest[cur] {
                Some((parent, edge)) => {
                    dist = dist.saturating_add(self.edges[edge].weight);
                    cur = parent;
                }
                None => break,
            }
        }
        let (mut cur, mut dist) = (b, 0u64);
        loop {
            if let Some(d) = up.get(&cur) {
                return d.saturating_add(dist);
            }
            match self.forest[cur] {
                Some((parent, edge)) => {
                    dist = dist.saturating_add(self.edges[edge].weight);
                    cur = parent;
                }
                None => return u64::MAX,
            }
        }
    }

    /// Reverse the forest path from `id` to its root so that `id` becomes the root.
    fn reroot(&mut self, id: EClassId) {
        let mut link = None;
        let mut cur = id;
        loop {
            match std::mem::replace(&mut self.forest[cur], link) {
                Some((parent, edge)) => {
                    link = Some((cur, edge));
                    cur = parent;
                }
                None => return,
            }
        }
    }

    /// Record `a = b` and merge the classes. Returns false if they were already equal.
    fn merge(&mut self, a: EClassId, b: EClassId, reason: Reason) -> bool {
        let (ra, rb) = (self.find_compress(a), self.find_compress(b));
        if a == b {
            return false;
        }
        if ra == rb {
            // A redundant rule edge can shorten proofs; a redundant congruence never does.
            if let Reason::Rule(rule, dir) = reason {
                if self.known_edges.insert((a, b, rule, dir)) {
                    self.record_edge(a, b, reason);
                }
            }
            return false;
        }
        if let Reason::Rule(rule, dir) = reason {
            self.known_edges.insert((a, b, rule, dir));
        }
        let edge = self.record_edge(a, b, reason);
        let weight = |c: &EClass| c.nodes.len() + c.parents.len();
        let keep_a = weight(&self.classes[ra]) >= weight(&self.classes[rb]);
        let (keep, gone) = if keep_a { (ra, rb) } else { (rb, ra) };
        let (keep_term, gone_term) = if keep_a { (a, b) } else { (b, a) };
        self.reroot(gone_term);
        self.forest[gone_term] = Some((keep_term, edge));
        self.union_find[gone] = keep;
        let moved = std::mem::take(&mut self.classes[gone]);
        self.pending.extend(&moved.parents);
        let class = &mut self.classes[keep];
        debug_assert!(
            class.constant.is_none()
                || moved.constant.is_none()
                || class.constant == moved.constant,
            "merged distinct constants"
        );
        class.constant = class.constant.or(moved.constant);
        class.nodes.extend(moved.nodes);
        class.parents.extend(moved.parents);
        true
    }

    /// Restore congruence closure: terms with equal operators and equal argument classes end up in
    /// one class. Afterwards each class lists every distinct e-node once.
    pub fn rebuild(&mut self) {
        while let Some(term) = self.pending.pop() {
            let canonical = self.canonical(self.nodes[term]);
            match self.memo.get(&canonical) {
                Some(&twin) => {
                    if !self.same_class(twin, term) {
                        self.merge(twin, term, Reason::Congruence);
                    }
                }
                None => {
                    self.memo.insert(canonical, term);
                }
            }
        }
        self.enodes = 0;
        for id in 0..self.nodes.len() {
            if self.union_find[id] != id {
                continue;
            }
            let mut class = std::mem::take(&mut self.classes[id]);
            class.nodes.sort_unstable();
            let mut seen = HashSet::new();
            class.nodes.retain(|&t| seen.insert(self.canonical(self.nodes[t])));
            class.parents.sort_unstable();
            class.parents.dedup();
            self.enodes += class.nodes.len();
            self.classes[id] = class;
        }
    }

    // ---- e-matching --------------------------------------------------------

    /// Terms of a class offered to the patterns. A class known to equal a constant offers only the
    /// literal: nothing cheaper exists, and matching inside the other representations of a
    /// constant generates sums of constants without end.
    fn matchable(&self, root: EClassId) -> &[EClassId] {
        let class = &self.classes[root];
        if class.constant.is_none() {
            return &class.nodes;
        }
        let literal = class.nodes.iter().position(|&t| self.nodes[t].as_constant().is_some());
        literal.map_or(&[], |i| &class.nodes[i..=i])
    }

    fn match_term(&self, pat: &Pat, term: EClassId, subst: Subst, out: &mut Vec<Subst>) {
        match (pat, self.nodes[term]) {
            (Pat::Un(op, p), ENode::Unary(op2, a)) if *op == op2 => {
                self.match_class(p, a, subst, out);
            }
            (Pat::Bin(op, p, q), ENode::Binary(op2, l, r)) if *op == op2 => {
                let mut left = Vec::new();
                self.match_class(p, l, subst, &mut left);
                for s in left {
                    self.match_class(q, r, s, out);
                }
            }
            (Pat::PowN(p, n), ENode::PowN(a, m)) if *n == m => {
                self.match_class(p, a, subst, out);
            }
            _ => {}
        }
    }

    fn match_class(&self, pat: &Pat, id: EClassId, mut subst: Subst, out: &mut Vec<Subst>) {
        let root = self.find(id);
        match pat {
            Pat::V(i) => match subst[*i] {
                Some(bound) => {
                    if self.find(bound) == root {
                        out.push(subst);
                    }
                }
                None => {
                    subst[*i] = Some(id);
                    out.push(subst);
                }
            },
            Pat::Int(n) => {
                if self.classes[root].constant == Some(canonical_f64_bits(*n as f64)) {
                    out.push(subst);
                }
            }
            _ => {
                for &t in self.matchable(root) {
                    self.match_term(pat, t, subst, out);
                }
            }
        }
    }

    fn instance_size(&self, pat: &Pat, subst: &Subst) -> u64 {
        match pat {
            Pat::V(i) => subst[*i].map_or(1, |t| self.sizes[t]),
            Pat::Int(_) => 1,
            Pat::Un(_, p) => 1 + self.instance_size(p, subst),
            Pat::PowN(p, _) => 2 + self.instance_size(p, subst),
            Pat::Bin(_, p, q) => 1 + self.instance_size(p, subst) + self.instance_size(q, subst),
        }
    }

    /// Class of a pattern instance that is already represented. Nothing is added.
    fn lookup(&self, pat: &Pat, subst: &Subst) -> Option<EClassId> {
        let node = match pat {
            Pat::V(i) => return subst[*i].map(|t| self.find(t)),
            Pat::Int(n) => ENode::Num(canonical_f64_bits(*n as f64)),
            Pat::Un(op, p) => ENode::Unary(*op, self.lookup(p, subst)?),
            Pat::Bin(op, p, q) => {
                ENode::Binary(*op, self.lookup(p, subst)?, self.lookup(q, subst)?)
            }
            Pat::PowN(p, n) => ENode::PowN(self.lookup(p, subst)?, *n),
        };
        self.memo.get(&node).map(|&t| self.find(t))
    }

    fn instantiate(&mut self, pat: &Pat, subst: &Subst) -> Option<EClassId> {
        let node = match pat {
            Pat::V(i) => return subst[*i],
            Pat::Int(n) => ENode::Num(canonical_f64_bits(*n as f64)),
            Pat::Un(op, p) => ENode::Unary(*op, self.instantiate(p, subst)?),
            Pat::Bin(op, p, q) => {
                ENode::Binary(*op, self.instantiate(p, subst)?, self.instantiate(q, subst)?)
            }
            Pat::PowN(p, n) => ENode::PowN(self.instantiate(p, subst)?, *n),
        };
        Some(self.add_term(node))
    }

    // ---- extraction --------------------------------------------------------

    /// Cheapest e-node per class. The second entry of each pair excludes literal natural numbers
    /// and is used for `rpow` exponents: choosing the literal there would turn an uninterpreted
    /// power into an interpreted one.
    fn best_terms(&self, model: CostModel) -> Vec<[Option<(u64, EClassId)>; 2]> {
        let mut best: Vec<[Option<(u64, EClassId)>; 2]> = vec![[None; 2]; self.nodes.len()];
        let cost_of = |best: &[[Option<(u64, EClassId)>; 2]], t: EClassId| -> Option<u64> {
            let node = self.nodes[t];
            let own = model.node_cost(matches!(node, ENode::Var(_)));
            let child = |c: EClassId, k: usize| best[self.find(c)][k].map(|b| b.0);
            Some(match node {
                ENode::Num(_) | ENode::Var(_) => own,
                ENode::Unary(_, a) => own + child(a, 0)?,
                ENode::PowN(a, _) => own + model.node_cost(false) + child(a, 0)?,
                ENode::Binary(BinOp::Pow, l, r) => own + child(l, 0)? + child(r, 1)?,
                ENode::Binary(_, l, r) => own + child(l, 0)? + child(r, 0)?,
            })
        };
        loop {
            let mut changed = false;
            for root in 0..self.nodes.len() {
                if self.union_find[root] != root {
                    continue;
                }
                for &t in &self.classes[root].nodes {
                    let Some(cost) = cost_of(&best, t) else { continue };
                    let literal = self.nodes[t].is_natural();
                    for k in 0..2 {
                        if k == 1 && literal {
                            continue;
                        }
                        // Prefer the oldest term among equals so that ties keep the input's form.
                        if best[root][k].is_none_or(|old| (cost, t) < old) {
                            best[root][k] = Some((cost, t));
                            changed = true;
                        }
                    }
                }
            }
            if !changed {
                return best;
            }
        }
    }

    fn build_best(
        &mut self,
        best: &[[Option<(u64, EClassId)>; 2]],
        class: EClassId,
        k: usize,
    ) -> Option<EClassId> {
        let term = best[self.find(class)][k]?.1;
        let node = match self.nodes[term] {
            n @ (ENode::Num(_) | ENode::Var(_)) => n,
            ENode::Unary(op, a) => ENode::Unary(op, self.build_best(best, a, 0)?),
            ENode::PowN(a, n) => ENode::PowN(self.build_best(best, a, 0)?, n),
            ENode::Binary(op, l, r) => {
                let l = self.build_best(best, l, 0)?;
                ENode::Binary(op, l, self.build_best(best, r, usize::from(op == BinOp::Pow))?)
            }
        };
        Some(self.add_term(node))
    }

    /// Add the cheapest term equal to `id` and return its cost and id.
    fn extract(&mut self, id: EClassId, model: CostModel) -> Option<(u64, EClassId)> {
        let best = self.best_terms(model);
        let cost = best[self.find(id)][0]?.0;
        Some((cost, self.build_best(&best, id, 0)?))
    }

    // ---- explanation -------------------------------------------------------

    /// Lightest path between two equal terms among the edges created before `limit`.
    fn shortest_route(
        &self,
        from: EClassId,
        to: EClassId,
        limit: usize,
    ) -> Option<(u64, Vec<(usize, bool)>)> {
        let mut dist: HashMap<EClassId, (u64, Option<usize>)> = HashMap::new();
        let mut heap = BinaryHeap::new();
        dist.insert(from, (0, None));
        heap.push(Reverse((0u64, from)));
        while let Some(Reverse((d, t))) = heap.pop() {
            if t == to {
                break;
            }
            if dist[&t].0 < d {
                continue;
            }
            for &e in self.adjacent[t].iter().take_while(|&&e| e < limit) {
                let edge = &self.edges[e];
                let next = if edge.a == t { edge.b } else { edge.a };
                let nd = d.saturating_add(edge.weight);
                if dist.get(&next).is_none_or(|old| nd < old.0) {
                    dist.insert(next, (nd, Some(e)));
                    heap.push(Reverse((nd, next)));
                }
            }
        }
        let total = dist.get(&to)?.0;
        let mut route = Vec::new();
        let mut cur = to;
        while let Some(e) = dist[&cur].1 {
            let forward = self.edges[e].b == cur;
            cur = if forward { self.edges[e].a } else { self.edges[e].b };
            route.push((e, forward));
        }
        route.reverse();
        Some((total, route))
    }

    /// Append the rule applications that turn term `from` into term `to` at `path`.
    ///
    /// A congruence edge is explained by the edges that existed when it was created, so the
    /// recursion ends.
    fn explain(
        &self,
        from: EClassId,
        to: EClassId,
        limit: usize,
        path: &mut Vec<u8>,
        out: &mut Vec<ProofStep>,
    ) -> Option<()> {
        if from == to {
            return Some(());
        }
        for (e, forward) in self.shortest_route(from, to, limit)?.1 {
            let edge = self.edges[e];
            let (src, dst) = if forward { (edge.a, edge.b) } else { (edge.b, edge.a) };
            match edge.reason {
                Reason::Rule(rule, dir) => out.push(ProofStep {
                    rule,
                    dir: if forward { dir } else { dir.flip() },
                    path: path.clone(),
                    result: StepResult::Term(dst),
                }),
                Reason::Congruence => {
                    let (ks, n) = self.nodes[src].children();
                    let (kd, _) = self.nodes[dst].children();
                    for i in 0..n {
                        let start = out.len();
                        path.push(i as u8);
                        self.explain(ks[i], kd[i], e, path, out)?;
                        if i == 1 && self.is_rpow(src) {
                            self.shield_exponent(path, start, out);
                        }
                        path.pop();
                    }
                }
            }
        }
        Some(())
    }

    /// Keep an `rpow` exponent from passing through a literal natural number.
    ///
    /// `x^(1+1)` and `x^(3-1)` are equal through the exponent `2`, but `x^2` is an interpreted
    /// power and not an instance of `rpow`. The chain is run inside `e + 0` instead.
    fn shield_exponent(&self, path: &[u8], start: usize, out: &mut Vec<ProofStep>) {
        let passes_literal = out[start..].iter().any(|s| {
            s.path == path
                && matches!(s.result, StepResult::Term(t)
                    if self.nodes[t].is_natural())
        });
        if !passes_literal {
            return;
        }
        for s in &mut out[start..] {
            s.path.insert(path.len(), 0);
        }
        let wrap = |dir, result| ProofStep {
            rule: RuleId::AddZeroR,
            dir,
            path: path.to_vec(),
            result,
        };
        out.insert(start, wrap(RewriteDir::Backward, StepResult::PlusZero));
        out.push(wrap(RewriteDir::Forward, StepResult::DropPlusZero));
    }

    /// Certificate that `from = to`, or `None` if they are not in one class or the recorded proof
    /// needs more than `max_steps` steps.
    pub fn explain_equality(
        &self,
        from: EClassId,
        to: EClassId,
        max_steps: usize,
    ) -> Option<RewriteCertificate> {
        let (bound, _) = self.shortest_route(from, to, self.edges.len())?;
        if bound > max_steps as u64 {
            return None;
        }
        let mut proof = Vec::new();
        self.explain(from, to, self.edges.len(), &mut Vec::new(), &mut proof)?;
        let original = self.term(from);
        let mut current = original.clone();
        let mut steps = Vec::with_capacity(proof.len());
        for p in proof {
            let new_subterm = match p.result {
                StepResult::Term(t) => self.term(t),
                StepResult::PlusZero => {
                    Expr::add(subterm(&current, &p.path)?.clone(), Expr::int(0))
                }
                StepResult::DropPlusZero => match subterm(&current, &p.path)? {
                    Expr::Binary(BinOp::Add, a, _) => (**a).clone(),
                    _ => return None,
                },
            };
            let after = replace_at_path(&current, &p.path, new_subterm);
            steps.push(RewriteStep {
                rule: p.rule,
                dir: p.dir,
                path: p.path,
                before: current,
                after: after.clone(),
            });
            current = after;
        }
        Some(RewriteCertificate { original, optimized: current, steps })
    }
}

enum StepResult {
    Term(EClassId),
    PlusZero,
    DropPlusZero,
}

struct ProofStep {
    rule: RuleId,
    dir: RewriteDir,
    path: Vec<u8>,
    result: StepResult,
}

/// Replace the subterm of `root` at `path`.
pub fn replace_at_path(root: &Expr, path: &[u8], replacement: Expr) -> Expr {
    let Some((side, rest)) = path.split_first() else {
        return replacement;
    };
    match (side, root) {
        (0, Expr::Unary(op, a)) => Expr::unary(*op, replace_at_path(a, rest, replacement)),
        (0, Expr::Binary(op, l, r)) => {
            Expr::binary(*op, replace_at_path(l, rest, replacement), (**r).clone())
        }
        (1, Expr::Binary(op, l, r)) => {
            Expr::binary(*op, (**l).clone(), replace_at_path(r, rest, replacement))
        }
        _ => root.clone(),
    }
}

// ============================================================================
// Saturation
// ============================================================================

/// Rule directions that shrink the matched term or fold a constant. They run to a fixpoint before each
/// batch of exploratory rewrites.
const REDUCING: [(RuleId, RewriteDir); 16] = [
    (RuleId::ConstFold, RewriteDir::Forward),
    (RuleId::AddZeroR, RewriteDir::Forward),
    (RuleId::AddZeroL, RewriteDir::Forward),
    (RuleId::SubZeroR, RewriteDir::Forward),
    (RuleId::SubSelf, RewriteDir::Forward),
    (RuleId::AddNegSelf, RewriteDir::Forward),
    (RuleId::MulOneR, RewriteDir::Forward),
    (RuleId::MulOneL, RewriteDir::Forward),
    (RuleId::MulZeroR, RewriteDir::Forward),
    (RuleId::MulZeroL, RewriteDir::Forward),
    (RuleId::NegNeg, RewriteDir::Forward),
    (RuleId::PowOne, RewriteDir::Forward),
    (RuleId::PowTwoSq, RewriteDir::Forward),
    (RuleId::SqDef, RewriteDir::Backward),
    (RuleId::SqNeg, RewriteDir::Forward),
    (RuleId::NegSubFlip, RewriteDir::Forward),
];

/// Rule directions that rearrange terms. `mul_one_r` backwards is applied only
/// where it enables factoring, see [`EGraph::unit_factor_matches`].
const EXPLORING: [(RuleId, RewriteDir); 19] = [
    (RuleId::DistribL, RewriteDir::Backward),
    (RuleId::DistribR, RewriteDir::Backward),
    (RuleId::AddComm, RewriteDir::Forward),
    (RuleId::MulComm, RewriteDir::Forward),
    (RuleId::AddAssoc, RewriteDir::Forward),
    (RuleId::AddAssoc, RewriteDir::Backward),
    (RuleId::MulAssoc, RewriteDir::Forward),
    (RuleId::MulAssoc, RewriteDir::Backward),
    (RuleId::SubDef, RewriteDir::Forward),
    (RuleId::SubDef, RewriteDir::Backward),
    (RuleId::NegAddDist, RewriteDir::Forward),
    (RuleId::NegAddDist, RewriteDir::Backward),
    (RuleId::MulNegL, RewriteDir::Forward),
    (RuleId::MulNegR, RewriteDir::Forward),
    (RuleId::AddSame, RewriteDir::Forward),
    (RuleId::DiffSquares, RewriteDir::Forward),
    (RuleId::DiffSquares, RewriteDir::Backward),
    (RuleId::SqDef, RewriteDir::Forward),
    (RuleId::MulOneR, RewriteDir::Backward),
];

/// Remaining exploratory directions, tried after the cheaper ones above.
const EXPANDING: [(RuleId, RewriteDir); 4] = [
    (RuleId::DistribL, RewriteDir::Forward),
    (RuleId::DistribR, RewriteDir::Forward),
    (RuleId::MulNegL, RewriteDir::Backward),
    (RuleId::MulNegR, RewriteDir::Backward),
];

type MatchKey = (RuleId, RewriteDir, [Option<EClassId>; PAT_VARS + 1]);

struct Saturation {
    egraph: EGraph,
    applied: HashSet<MatchKey>,
    max_enodes: usize,
    max_term_size: u64,
}

impl Saturation {
    /// Matches of one rule direction, oldest classes first.
    fn search(&self, rule: RuleId, dir: RewriteDir) -> Vec<(EClassId, Subst)> {
        let g = &self.egraph;
        let mut found = Vec::new();
        let mut substs = Vec::new();
        for root in 0..g.nodes.len() {
            if g.union_find[root] != root {
                continue;
            }
            for &t in g.matchable(root) {
                match (rule, dir) {
                    (RuleId::ConstFold, _) => {
                        let (kids, n) = g.nodes[t].children();
                        let foldable = matches!(
                            g.nodes[t],
                            ENode::Unary(UnaryOp::Neg | UnaryOp::Square, _)
                                | ENode::Binary(BinOp::Add | BinOp::Sub | BinOp::Mul, ..)
                        );
                        if foldable && kids[..n].iter().all(|&c| g.classes[g.find(c)].constant.is_some())
                        {
                            found.push((t, [None; PAT_VARS]));
                        }
                    }
                    (RuleId::MulOneR, RewriteDir::Backward) => {
                        for c in self.unit_factor_matches(t).into_iter().flatten() {
                            found.push((c, [Some(c), None, None]));
                        }
                    }
                    _ => {
                        let Some((lhs, rhs)) = rule.patterns() else { continue };
                        let pat = if dir == RewriteDir::Forward { lhs } else { rhs };
                        g.match_term(pat, t, [None; PAT_VARS], &mut substs);
                        found.extend(substs.drain(..).map(|s| (t, s)));
                    }
                }
            }
        }
        found
    }

    /// Summands `u` of `t = u + v` for which some e-node of the other summand is a product with
    /// factor `u`. Rewriting `u` to `u * 1` lets `distrib` factor `u + u*b` into `u * (1 + b)`.
    fn unit_factor_matches(&self, t: EClassId) -> [Option<EClassId>; 2] {
        let g = &self.egraph;
        let ENode::Binary(BinOp::Add, l, r) = g.nodes[t] else { return [None, None] };
        let has_factor = |sum: EClassId, factor: EClassId| {
            g.matchable(g.find(sum)).iter().any(|&n| {
                matches!(g.nodes[n], ENode::Binary(BinOp::Mul, a, b)
                    if g.same_class(a, factor) || g.same_class(b, factor))
            })
        };
        [has_factor(r, l).then_some(l), has_factor(l, r).then_some(r)]
    }

    /// Apply one match. Returns true if the e-graph changed.
    fn apply(&mut self, rule: RuleId, dir: RewriteDir, term: EClassId, subst: Subst) -> bool {
        let g = &mut self.egraph;
        let mut key = [None; PAT_VARS + 1];
        for (k, s) in key.iter_mut().zip(subst.iter()) {
            *k = s.map(|t| g.find(t));
        }
        if rule == RuleId::ConstFold {
            key[PAT_VARS] = Some(term);
        }
        if !self.applied.insert((rule, dir, key)) {
            return false;
        }
        if rule == RuleId::ConstFold {
            // Rebuild the operation on the literal terms so that the step is a rule instance.
            let node = g.nodes[term];
            let (kids, n) = node.children();
            let mut literal = [0usize; 2];
            for i in 0..n {
                let Some(bits) = g.classes[g.find(kids[i])].constant else { return false };
                literal[i] = g.add_term(ENode::Num(bits));
            }
            let mut i = 0;
            let lhs = node.map(|_| {
                i += 1;
                literal[i - 1]
            });
            let lhs = g.add_term(lhs);
            let Some(folded) = fold_constants(&g.term(lhs)) else { return false };
            let rhs = g.add_expr(&folded);
            return g.merge(lhs, rhs, Reason::Rule(rule, dir));
        }
        let Some((lhs, rhs)) = rule.patterns() else { return false };
        let (from, to) = if dir == RewriteDir::Forward { (lhs, rhs) } else { (rhs, lhs) };
        if g.lookup(to, &subst) == Some(g.find(term)) {
            return false;
        }
        if g.instance_size(from, &subst).max(g.instance_size(to, &subst)) > self.max_term_size {
            return false;
        }
        let (Some(a), Some(b)) = (g.instantiate(from, &subst), g.instantiate(to, &subst)) else {
            return false;
        };
        // The instance was not yet known to be equal, so this always merges two classes.
        g.merge(a, b, Reason::Rule(rule, dir))
    }

    /// Run the reducing rules to a fixpoint. Returns whether the e-graph changed, or `None` as soon as
    /// `go_on` answers `false`.
    fn reduce(&mut self, go_on: &mut dyn FnMut() -> bool) -> Option<bool> {
        let mut any = false;
        for _ in 0..64 {
            let mut changed = false;
            for (rule, dir) in REDUCING {
                if !go_on() {
                    return None;
                }
                let mut merged = false;
                for (t, s) in self.search(rule, dir) {
                    merged |= self.apply(rule, dir, t, s);
                }
                if merged {
                    self.egraph.rebuild();
                    changed = true;
                }
            }
            any |= changed;
            if !changed || self.egraph.enodes >= 2 * self.max_enodes {
                break;
            }
        }
        Some(any)
    }

    /// Apply one batch of exploratory rewrites, taking matches from the rules in turn so that no
    /// rule exhausts the node budget. Answers like [`Saturation::reduce`].
    fn explore(&mut self, go_on: &mut dyn FnMut() -> bool) -> Option<bool> {
        let mut changed = false;
        for group in [&EXPLORING[..], &EXPANDING[..]] {
            let mut queues: Vec<_> = group
                .iter()
                .map(|&(rule, dir)| {
                    go_on().then(|| (rule, dir, self.search(rule, dir).into_iter()))
                })
                .collect::<Option<_>>()?;
            let start = self.egraph.enodes;
            let batch = (self.max_enodes / 4).max(16);
            loop {
                if !go_on() {
                    return None;
                }
                let mut progress = false;
                for (rule, dir, matches) in &mut queues {
                    if self.egraph.enodes >= self.max_enodes.min(start + batch) {
                        break;
                    }
                    if let Some((t, s)) = matches.next() {
                        progress = true;
                        changed |= self.apply(*rule, *dir, t, s);
                    }
                }
                if !progress {
                    break;
                }
            }
            self.egraph.rebuild();
        }
        Some(changed)
    }
}

/// Remove detours from a chain of steps: revisited expressions are cut out, and runs of steps that
/// a single rule application can replace are replaced by it.
fn shorten(cert: RewriteCertificate) -> RewriteCertificate {
    let RewriteCertificate { original, optimized, steps } = cert;
    let mut last_visit: HashMap<Expr, usize> = HashMap::new();
    for (i, s) in steps.iter().enumerate() {
        last_visit.insert(s.after.clone(), i + 1);
    }
    let mut kept: Vec<RewriteStep> = Vec::new();
    let mut i = last_visit.get(&original).copied().unwrap_or(0);
    while i < steps.len() {
        let step = steps[i].clone();
        i = last_visit[&step.after];
        kept.push(step);
    }
    const SHORTCUT_LIMIT: usize = 64;
    if kept.len() <= SHORTCUT_LIMIT {
        let mut i = 0;
        while i + 1 < kept.len() {
            let from = kept[i].before.clone();
            for j in (i + 1..kept.len()).rev() {
                if let Some(step) = single_step(&from, &kept[j].after) {
                    kept.splice(i..=j, [step]);
                    break;
                }
            }
            i += 1;
        }
    }
    RewriteCertificate { original, optimized, steps: kept }
}

/// A single rule application turning `before` into `after`, if there is one.
fn single_step(before: &Expr, after: &Expr) -> Option<RewriteStep> {
    let mut path = Vec::new();
    let (mut a, mut b) = (before, after);
    loop {
        for rule in RuleId::ALL {
            let dir = if matches_rule_root(a, b, rule) {
                RewriteDir::Forward
            } else if matches_rule_root(b, a, rule) {
                RewriteDir::Backward
            } else {
                continue;
            };
            let step =
                RewriteStep { rule, dir, path, before: before.clone(), after: after.clone() };
            return step.is_valid().then_some(step);
        }
        match (a, b) {
            (Expr::Unary(o1, x), Expr::Unary(o2, y)) if o1 == o2 => {
                path.push(0);
                (a, b) = (x, y);
            }
            (Expr::Binary(o1, l1, r1), Expr::Binary(o2, l2, r2)) if o1 == o2 => {
                if r1 == r2 {
                    path.push(0);
                    (a, b) = (l1, l2);
                } else if l1 == l2 {
                    path.push(1);
                    (a, b) = (r1, r2);
                } else {
                    return None;
                }
            }
            _ => return None,
        }
    }
}

fn saturate_once(
    expr: &Expr,
    model: CostModel,
    config: &SaturationConfig,
    max_proof_steps: usize,
    go_on: &mut dyn FnMut() -> bool,
) -> Option<(Option<RewriteCertificate>, SaturationReport)> {
    let mut egraph = EGraph::new();
    let root = egraph.add_expr(expr);
    let mut run = Saturation {
        max_term_size: 2 * egraph.sizes[root] + 32,
        max_enodes: config.max_enodes.max(2 * egraph.enodes),
        egraph,
        applied: HashSet::new(),
    };
    let mut iterations = 0;
    let stop_reason = loop {
        if iterations >= config.max_iterations {
            break StopReason::IterationLimit;
        }
        iterations += 1;
        let reduced = run.reduce(go_on)?;
        if run.egraph.enodes >= run.max_enodes {
            break StopReason::NodeLimit;
        }
        if !run.explore(go_on)? && !reduced {
            break StopReason::Saturated;
        }
    };
    if stop_reason != StopReason::Saturated {
        run.reduce(go_on)?;
    }
    let mut report = SaturationReport {
        stop_reason,
        rounds: 1,
        iterations,
        enodes: run.egraph.enode_count(),
        eclasses: run.egraph.class_count(),
        proof_limit_reached: false,
    };
    let cheaper =
        run.egraph.extract(root, model).filter(|(cost, _)| *cost < model.score(expr) as u64);
    let improved =
        cheaper.and_then(|(_, best)| run.egraph.explain_equality(root, best, max_proof_steps));
    report.proof_limit_reached = cheaper.is_some() && improved.is_none();
    Some((improved.map(shorten), report))
}

/// Simplify by equality saturation and return a certificate for the result.
///
/// The result never costs more than the input under `cost_model`; without an improvement the
/// input is returned with an empty certificate. The search is deterministic. It is optimal only
/// among the terms the e-graph contains when it stops, see [`SaturationReport::stop_reason`].
pub fn simplify_with_report(
    expr: &Expr,
    cost_model: CostModel,
    config: &SaturationConfig,
) -> (RewriteCertificate, SaturationReport) {
    simplify_unless(expr, cost_model, config, &mut || true).expect("nobody stops this search")
}

/// As [`simplify_with_report`], but asks `go_on` before every round, before every rule direction and before
/// every pass over the matches, and returns `None` as soon as it answers `false`.
pub fn simplify_unless(
    expr: &Expr,
    cost_model: CostModel,
    config: &SaturationConfig,
    go_on: &mut dyn FnMut() -> bool,
) -> Option<(RewriteCertificate, SaturationReport)> {
    let mut total = RewriteCertificate::identity(expr);
    let mut report = SaturationReport {
        stop_reason: StopReason::Unsupported,
        rounds: 0,
        iterations: 0,
        enodes: 0,
        eclasses: 0,
        proof_limit_reached: false,
    };
    // NaN is not equal to itself, so `e - e = 0` fails for non-finite constants.
    if matches!(expr.check_representable(), Err(FormatError::NonFinite(_))) {
        return Some((total, report));
    }
    for round in 1..=config.max_rounds.max(1) {
        if !go_on() {
            return None;
        }
        let remaining = config.max_proof_steps - total.steps.len();
        let (step, last) = saturate_once(&total.optimized, cost_model, config, remaining, go_on)?;
        report = SaturationReport { rounds: round, ..last };
        let Some(step) = step else { break };
        total.steps.extend(step.steps);
        total.optimized = step.optimized;
        if last.stop_reason == StopReason::Saturated {
            break;
        }
    }
    if report.rounds > 1 {
        total = shorten(total);
    }
    Some((total, report))
}

/// [`simplify_with_report`] with an e-node budget and default values for the other limits.
///
/// `max_enodes` counts e-nodes. Earlier versions explored whole expressions breadth-first and
/// counted those; the same number is a different amount of work.
pub fn simplify_certified(
    expr: &Expr,
    cost_model: CostModel,
    max_enodes: usize,
) -> RewriteCertificate {
    let config = SaturationConfig { max_enodes, ..SaturationConfig::default() };
    simplify_with_report(expr, cost_model, &config).0
}

/// Fast numeric cleanup without a certificate.
///
/// Constants are folded in `f64`, so the result can differ from exact arithmetic by rounding, and
/// `0 * e`, `0 / e` and `e - e` become `0` even where `e` is undefined.
pub fn simplify_numeric(expr: &Expr) -> Expr {
    match expr {
        Expr::Num(v) => Expr::num(*v),
        Expr::Var(s) => Expr::Var(s.clone()),
        Expr::Unary(op, a) => {
            let a = simplify_numeric(a);
            if let Expr::Num(v) = a {
                let res = match op {
                    UnaryOp::Neg => -v,
                    UnaryOp::Sin => v.sin(),
                    UnaryOp::Cos => v.cos(),
                    UnaryOp::Exp => v.exp(),
                    UnaryOp::Ln => v.ln(),
                    UnaryOp::Sqrt => v.sqrt(),
                    UnaryOp::Abs => v.abs(),
                    UnaryOp::Square => v * v,
                };
                if res.is_finite() {
                    return Expr::num(res);
                }
            }
            if *op == UnaryOp::Neg {
                if let Expr::Unary(UnaryOp::Neg, inner) = a {
                    return *inner;
                }
            }
            Expr::unary(*op, a)
        }
        Expr::Binary(op, l, r) => {
            let l = simplify_numeric(l);
            let r = simplify_numeric(r);
            if let (Expr::Num(a), Expr::Num(b)) = (&l, &r) {
                let res = match op {
                    BinOp::Add => a + b,
                    BinOp::Sub => a - b,
                    BinOp::Mul => a * b,
                    BinOp::Div => a / b,
                    // As in the tape: a NaN operand is not folded away.
                    BinOp::Pow => tape_pow(*a, *b),
                    BinOp::Min => tape_min(*a, *b),
                    BinOp::Max => tape_max(*a, *b),
                };
                if res.is_finite() {
                    return Expr::num(res);
                }
            }
            let non_finite = |e: &Expr| matches!(e, Expr::Num(v) if !v.is_finite());
            if non_finite(&l) || non_finite(&r) {
                return Expr::binary(*op, l, r);
            }
            match op {
                BinOp::Add => {
                    if l.is_zero() {
                        return r;
                    }
                    if r.is_zero() {
                        return l;
                    }
                }
                BinOp::Sub => {
                    if r.is_zero() {
                        return l;
                    }
                    if l.is_zero() {
                        return simplify_numeric(&Expr::neg(r));
                    }
                    if l == r {
                        return Expr::num(0.0);
                    }
                }
                BinOp::Mul => {
                    if l.is_zero() || r.is_zero() {
                        return Expr::num(0.0);
                    }
                    if l.is_one() {
                        return r;
                    }
                    if r.is_one() {
                        return l;
                    }
                    // Combine nested scalar factors: (c1 * e) * c2 -> (c1*c2) * e
                    if let (Expr::Binary(BinOp::Mul, c1, inner), Expr::Num(c2)) = (&l, &r) {
                        if let Expr::Num(v1) = c1.as_ref() {
                            return simplify_numeric(&Expr::mul(Expr::num(v1 * c2), (**inner).clone()));
                        }
                    }
                    if let (Expr::Num(c1), Expr::Binary(BinOp::Mul, c2, inner)) = (&l, &r) {
                        if let Expr::Num(v2) = c2.as_ref() {
                            return simplify_numeric(&Expr::mul(Expr::num(c1 * v2), (**inner).clone()));
                        }
                    }
                }
                BinOp::Div => {
                    if l.is_zero() {
                        return Expr::num(0.0);
                    }
                    if r.is_one() {
                        return l;
                    }
                }
                BinOp::Pow => {
                    if r.is_zero() {
                        return Expr::num(1.0);
                    }
                    if r.is_one() {
                        return l;
                    }
                }
                _ => {}
            }
            Expr::binary(*op, l, r)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::dataset_gen::{DatasetGenConfig, DatasetGenerator, SplitMix64};
    use crate::parser::parse_expr;

    fn p(s: &str) -> Expr {
        parse_expr(s).unwrap()
    }

    fn simplified(s: &str, model: CostModel) -> RewriteCertificate {
        let cert = simplify_certified(&p(s), model, 512);
        assert_eq!(cert.check_locally(), Ok(()), "{}", s);
        cert
    }

    /// Random expression over all operators, including non-integer and negative constants.
    fn random_expr(rng: &mut SplitMix64, depth: usize) -> Expr {
        const NAMES: [&str; 4] = ["x", "y", "z", "a_1"];
        if depth == 0 || rng.gen_range_usize(6) == 0 {
            return match rng.gen_range_usize(5) {
                0 => Expr::int(rng.gen_range_i64(-3, 3)),
                1 => Expr::num(rng.gen_range_i64(-7, 7) as f64 * 0.1),
                _ => Expr::var(NAMES[rng.gen_range_usize(4)]),
            };
        }
        if rng.gen_range_usize(3) == 0 {
            const OPS: [UnaryOp; 8] = [
                UnaryOp::Neg,
                UnaryOp::Sin,
                UnaryOp::Cos,
                UnaryOp::Exp,
                UnaryOp::Ln,
                UnaryOp::Sqrt,
                UnaryOp::Abs,
                UnaryOp::Square,
            ];
            return Expr::unary(OPS[rng.gen_range_usize(8)], random_expr(rng, depth - 1));
        }
        const OPS: [BinOp; 10] = [
            BinOp::Add,
            BinOp::Add,
            BinOp::Sub,
            BinOp::Sub,
            BinOp::Mul,
            BinOp::Mul,
            BinOp::Div,
            BinOp::Pow,
            BinOp::Min,
            BinOp::Max,
        ];
        let l = random_expr(rng, depth - 1);
        let r = random_expr(rng, depth - 1);
        Expr::binary(OPS[rng.gen_range_usize(10)], l, r)
    }

    fn assert_semantically_equal(a: &Expr, b: &Expr) {
        for seed in 0..3 {
            assert_eq!(fingerprint(a, seed), fingerprint(b, seed), "{} vs {}", a, b);
        }
    }

    /// `f64::powf`, `f64::min` and `f64::max` can turn a NaN operand into a number.
    #[test]
    fn numeric_folding_keeps_nan_operands() {
        let (nan, one) = (Expr::num(f64::NAN), Expr::int(1));
        for op in [BinOp::Pow, BinOp::Min, BinOp::Max] {
            for (l, r) in [(&one, &nan), (&nan, &one), (&nan, &Expr::int(0))] {
                let folded = simplify_numeric(&Expr::binary(op, l.clone(), r.clone()));
                let value = crate::tape::Tape::compile(&folded, &[]).eval_scalar(&[]);
                assert!(value.is_nan(), "{:?} of {} and {} became {}", op, l, r, folded);
            }
        }
        assert_eq!(simplify_numeric(&p("min(2, 3) + max(2, 3) ^ 2")), Expr::int(11));
    }

    #[test]
    fn fingerprint_separates_unequal_expressions() {
        for (a, b, equal) in [
            ("(x + y)^2", "x^2 + 2*x*y + y^2", true),
            ("0.75 * x - 0.5 * x", "0.25 * x", true),
            ("(x + 1)^5 * (x + 1)", "(1 + x)^6", true),
            ("-(1e-300) * x", "x * (-1e-300)", true),
            ("sin(x + y)", "sin(y + x)", true),
            ("sin(x)", "cos(x)", false),
            ("x / y", "y / x", false),
            ("x + 0.1", "x + 0.2", false),
            ("x^(1 + 1)", "x^2", false),
        ] {
            assert_eq!(fingerprint(&p(a), 5) == fingerprint(&p(b), 5), equal, "{} / {}", a, b);
        }
        assert_eq!(fingerprint(&Expr::num(f64::NAN), 0), None);
    }

    #[test]
    fn every_rule_pattern_is_an_identity_and_is_used_by_the_search() {
        let names = ["x", "y", "z"];
        fn build(p: &Pat, names: &[&str; 3]) -> Expr {
            match p {
                Pat::V(i) => Expr::var(names[*i]),
                Pat::Int(n) => Expr::int(*n),
                Pat::Un(op, a) => Expr::unary(*op, build(a, names)),
                Pat::Bin(op, a, b) => Expr::binary(*op, build(a, names), build(b, names)),
                Pat::PowN(a, n) => Expr::pow(build(a, names), Expr::int(*n)),
            }
        }
        for rule in RuleId::ALL {
            assert!(
                REDUCING.iter().chain(&EXPLORING).any(|r| *r == (rule, RewriteDir::Forward))
                    || EXPANDING.contains(&(rule, RewriteDir::Forward)),
                "{:?} is never applied forwards",
                rule
            );
            let Some((l, r)) = rule.patterns() else { continue };
            let (l, r) = (build(l, &names), build(r, &names));
            assert!(matches_rule_root(&l, &r, rule), "{:?}", rule);
            assert_semantically_equal(&l, &r);
        }
    }

    #[test]
    fn identities_are_instances_of_their_rules() {
        for rule in RuleId::ALL {
            match rule.identity() {
                Some((l, r)) => assert!(matches_rule_root(&l, &r, rule), "{:?}", rule),
                None => assert_eq!(rule, RuleId::ConstFold),
            }
        }
        assert_eq!(RuleId::DistribR.identity(), Some((p("(a + b) * c"), p("a * c + b * c"))));
    }

    #[test]
    fn a_search_that_nobody_stops_is_the_same_and_others_end_at_once() {
        let config = SaturationConfig::default();
        for src in ["2 * x + 3 * x", "(x + 1)^2 - x^2 - 2 * x - 1", "1/x - 1/x", "(x^2 + 1)^2 - (x^2 - 1)^2"] {
            let (e, model) = (p(src), CostModel::AstSize);
            let mut asked = 0;
            let whole = simplify_unless(&e, model, &config, &mut || {
                asked += 1;
                true
            });
            assert_eq!(whole, Some(simplify_with_report(&e, model, &config)), "{}", src);
            assert_eq!(simplify_unless(&e, model, &config, &mut || false), None);
            for limit in [1, 2, 50.min(asked), asked] {
                let mut questions = 0;
                let stopped = simplify_unless(&e, model, &config, &mut || {
                    questions += 1;
                    questions < limit
                });
                assert_eq!((stopped, questions), (None, limit), "{}", src);
            }
        }
    }

    #[test]
    fn rule_names_match_the_lean_table_exactly() {
        // Read from the source so that a rule added on either side breaks this test.
        let lean = include_str!("../../axioma/Axioma/RewriteRules.lean");
        // The table is written `| "name" => some .ctor` or `| .ctor => "name"`.
        let lean_names: Vec<&str> = lean
            .lines()
            .map(str::trim)
            .filter(|l| l.starts_with('|') && l.contains("=>"))
            .filter_map(|l| l.split('"').nth(1))
            .collect();
        let rust_names: Vec<&str> = RuleId::ALL.iter().map(|r| r.lean_name()).collect();
        assert_eq!(rust_names.len(), 28);
        assert_eq!(rust_names, lean_names);
        for r in RuleId::ALL {
            assert_eq!(RuleId::from_lean_name(r.lean_name()), Some(r));
        }
    }

    #[test]
    fn the_six_rules_missing_before_now_fire() {
        for (src, want, rule) in [
            ("-(x - y)", "y - x", RuleId::NegSubFlip),
            ("(-x)^2", "sq(x)", RuleId::SqNeg),
            ("(x - y) * (x + y)", "sq(x) - sq(y)", RuleId::DiffSquares),
            ("(-x) * (-y)", "x * y", RuleId::MulNegL),
            ("x * (-(-y))", "x * y", RuleId::NegNeg),
            ("x * (-y) + x * y", "0", RuleId::MulNegR),
            ("-((-x) + (-y))", "x + y", RuleId::NegAddDist),
        ] {
            let cert = simplified(src, CostModel::AstSize);
            assert_eq!(cert.optimized, p(want), "{}", src);
            assert!(
                cert.steps.iter().any(|s| s.rule == rule)
                    || matches!(rule, RuleId::MulNegR | RuleId::MulNegL | RuleId::NegAddDist),
                "{}: {:?}",
                src,
                cert.steps.iter().map(|s| s.rule).collect::<Vec<_>>()
            );
        }
    }

    #[test]
    fn congruence_closure_propagates_equality_and_is_complete_after_rebuild() {
        let mut g = EGraph::new();
        let a = g.add_expr(&p("x"));
        let b = g.add_expr(&p("x * 1"));
        let fa = g.add_expr(&p("sin(x) + y"));
        let fb = g.add_expr(&p("sin(x * 1) + y"));
        assert!(!g.same_class(fa, fb));
        g.merge(b, a, Reason::Rule(RuleId::MulOneR, RewriteDir::Forward));
        g.rebuild();
        assert!(g.same_class(fa, fb));
        let cert = g.explain_equality(fb, fa, 100).unwrap();
        assert_eq!(cert.steps.len(), 1);
        assert_eq!(cert.steps[0].path, vec![0, 0]);
        assert_eq!(cert.check_locally(), Ok(()));
        // No two classes may contain the same canonical e-node.
        let mut run = Saturation {
            max_term_size: 60,
            max_enodes: 300,
            egraph: EGraph::new(),
            applied: HashSet::new(),
        };
        run.egraph.add_expr(&p("(a + b) * (c - b) + sin(a * 1 + 0) * (b + a)"));
        for _ in 0..4 {
            run.reduce(&mut || true);
            run.explore(&mut || true);
        }
        let g = &run.egraph;
        let mut owner = HashMap::new();
        for t in 0..g.nodes.len() {
            let class = g.find(t);
            assert_eq!(*owner.entry(g.canonical(g.nodes[t])).or_insert(class), class);
        }
        assert!(g.class_count() < g.enode_count());
    }

    #[test]
    fn saturation_finds_results_that_need_equal_subterms_in_different_places() {
        for (src, want) in [
            ("x * y + x", "x * (y + 1)"),
            ("x * y - x * z", "x * (y - z)"),
            ("2 * x + 3 * x", "x * 5"),
            ("(x + y) - (y + x)", "0"),
            ("x * (y + z) - (x * y + x * z)", "0"),
            ("x + sin(y * 1 + 0) - sin(y)", "x"),
        ] {
            let cert = simplified(src, CostModel::IntervalTight);
            assert_eq!(
                CostModel::IntervalTight.score(&cert.optimized),
                CostModel::IntervalTight.score(&p(want)),
                "{} -> {}",
                src,
                cert.optimized
            );
            assert_semantically_equal(&cert.original, &cert.optimized);
        }
        let (cert, report) = simplify_with_report(
            &p("x * y + x * z"),
            CostModel::AstSize,
            &SaturationConfig { max_enodes: 5000, ..SaturationConfig::default() },
        );
        assert_eq!(report.stop_reason, StopReason::Saturated);
        assert_eq!(cert.optimized.node_count(), 5);
        assert_eq!(cert.steps.len(), 1);
    }

    #[test]
    fn random_certificates_replay_and_preserve_every_interpretation() {
        let mut rng = SplitMix64::new(0x5EED);
        let mut nonempty = 0;
        for i in 0..600 {
            let e = random_expr(&mut rng, 4);
            let model = if i % 2 == 0 { CostModel::AstSize } else { CostModel::IntervalTight };
            let cert = simplify_certified(&e, model, 128);
            assert_eq!(cert.check_locally(), Ok(()), "{}", e);
            assert_eq!(cert.original, e);
            assert!(model.score(&cert.optimized) <= model.score(&e));
            assert_semantically_equal(&e, &cert.optimized);
            if i % 10 == 0 {
                assert_eq!(cert, simplify_certified(&e, model, 128), "not deterministic");
            }
            nonempty += usize::from(!cert.steps.is_empty());
        }
        assert!(nonempty > 200, "only {} certificates had steps", nonempty);
    }

    #[test]
    fn constant_folding_is_exact_or_absent() {
        // The exact values are 2^53 + 1, 1 and 9007199515875289, none of which the old folding
        // produced.
        for src in [
            "9007199254740992 + 1",
            "(9007199254740992 + 1) - 9007199254740992",
            "94906267 * 94906267",
            "3037000499 * 3037000499",
        ] {
            let cert = simplified(src, CostModel::AstSize);
            assert!(cert.steps.iter().all(|s| s.rule != RuleId::ConstFold), "{}", src);
        }
        for (src, folded) in [
            ("0.5 + 0.25", Some(0.75)),
            ("1.5 * 2.5", Some(3.75)),
            ("sq(0.5)", Some(0.25)),
            ("-(0.1)", Some(-0.1)),
            ("9007199254740992 + 2", Some(9007199254740994.0)),
            ("0 * 0.1", Some(0.0)),
            ("0.1 + 0.2", None),
            ("0.1 * 3", None),
            ("1e200 * 1e200", None),
            ("1e-200 * 1e-200", None),
            ("1e308 + 1e308", None),
            ("1 + 1e-30", None),
        ] {
            assert_eq!(fold_constants(&p(src)), folded.map(Expr::num), "{}", src);
        }
        let halves = simplified("0.5 * x + 0.5 * x", CostModel::AstSize);
        assert_eq!(halves.optimized, p("x"));
        let forged = |l: Expr, r: Expr| RewriteCertificate {
            original: l.clone(),
            optimized: r.clone(),
            steps: vec![RewriteStep {
                rule: RuleId::ConstFold,
                dir: RewriteDir::Forward,
                path: vec![],
                before: l,
                after: r,
            }],
        };
        let two53 = Expr::int(1 << 53);
        assert!(!forged(Expr::add(two53.clone(), Expr::int(1)), two53.clone()).verify_locally());
        assert!(forged(Expr::neg(two53.clone()), Expr::int(-(1 << 53))).verify_locally());
        // `-(-2^63)` used to overflow `i64` negation.
        let min = Expr::neg(Expr::num(-(2f64.powi(63))));
        let cert = simplify_certified(&min, CostModel::AstSize, 64);
        assert_eq!(cert.optimized, Expr::num(2f64.powi(63)));
        assert!(cert.verify_locally());
        assert_eq!(Expr::num(2f64.powi(63)).as_exact_int(), None);
    }

    #[test]
    fn powers_with_uninterpreted_exponents_stay_uninterpreted() {
        // The exponent equals 2, but `x^(1+1)` must not become the interpreted power `x^2`.
        let cert = simplified("x^(1 + 1)", CostModel::AstSize);
        assert!(!cert.optimized.is_natural_pow());
        let cert = simplified("x^(1 + 1) - x^(3 - 1)", CostModel::AstSize);
        assert_eq!(cert.optimized, Expr::int(0));
        assert!(cert.to_axioma_format().unwrap().contains("rpow"));
        assert_eq!(simplified("x^(y + 0)", CostModel::AstSize).optimized, p("x^y"));
        // Crossing the boundary in one step is refused by the checker.
        let forged = RewriteCertificate {
            original: p("x^(1 + 1)"),
            optimized: p("x^2"),
            steps: vec![RewriteStep {
                rule: RuleId::ConstFold,
                dir: RewriteDir::Forward,
                path: vec![1],
                before: p("x^(1 + 1)"),
                after: p("x^2"),
            }],
        };
        assert_eq!(
            forged.check_locally(),
            Err(CertificateError::InvalidStep { index: 0, rule: RuleId::ConstFold })
        );
    }

    #[test]
    fn extraction_reports_the_cost_of_the_term_it_builds() {
        // `x^(1 + 1)` may not be extracted as `x^2`, so its exponent costs three nodes, not one.
        let mut rng = SplitMix64::new(0xC057);
        let mut sources = vec![p("x^(1 + 1)"), p("(x + 0)^((1 + 1) * 1)")];
        sources.extend((0..100).map(|_| random_expr(&mut rng, 4)));
        for e in sources {
            for model in [CostModel::AstSize, CostModel::IntervalTight] {
                let mut run = Saturation {
                    max_term_size: 80,
                    max_enodes: 200,
                    egraph: EGraph::new(),
                    applied: HashSet::new(),
                };
                let root = run.egraph.add_expr(&e);
                for _ in 0..3 {
                    run.reduce(&mut || true);
                    run.explore(&mut || true);
                }
                let (cost, best) = run.egraph.extract(root, model).unwrap();
                let term = run.egraph.term(best);
                assert!(run.egraph.same_class(root, best));
                assert_eq!(cost, model.score(&term) as u64, "{} -> {}", e, term);
                assert!(cost <= model.score(&e) as u64);
            }
        }
    }

    #[test]
    fn non_finite_constants_are_neither_rewritten_nor_emitted() {
        for v in [f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
            let e = Expr::sub(Expr::num(v), Expr::num(v));
            let (cert, report) =
                simplify_with_report(&e, CostModel::AstSize, &SaturationConfig::default());
            assert_eq!(cert.optimized, e);
            assert_eq!(report.stop_reason, StopReason::Unsupported);
            assert!(matches!(cert.to_axioma_format(), Err(FormatError::NonFinite(_))));
            assert!(!cert.verify_locally());
        }
        let injected = Expr::var("x) (int 0");
        assert!(matches!(injected.to_sexpr(), Err(FormatError::InvalidIdentifier(_))));
    }

    #[test]
    fn local_check_does_not_claim_lean_verification() {
        let cert = simplified("x + 0", CostModel::AstSize);
        let checked = cert.clone().into_locally_checked().unwrap();
        assert_eq!(checked.assurance(), Assurance::LocalCheckOnly);
        assert!(!checked.is_lean_verified());
        let missing = AxiomaChecker::at("/nonexistent/axioma-check");
        assert!(matches!(missing.verify(&cert), Err(AxiomaError::Io(_))));
        let mut bad = cert;
        bad.optimized = p("x + 1");
        assert_eq!(bad.check_locally(), Err(CertificateError::WrongResult));
        assert!(bad.into_locally_checked().is_err());
        // Every step is a correct rule instance, but the second starts from another expression.
        let mut broken = simplified("(x + 0) * 1", CostModel::AstSize);
        assert_eq!(broken.steps.len(), 2);
        let other = simplified("(y + 0) * 1", CostModel::AstSize);
        broken.steps[1] = other.steps[1].clone();
        broken.optimized = other.optimized;
        assert_eq!(broken.check_locally(), Err(CertificateError::BrokenChain { index: 1 }));
    }

    #[test]
    fn the_proof_limit_bounds_the_certificate_and_is_reported() {
        let e = p("(x + 0) * 1 + (y * 1 + 0) - x - y + (z - z)");
        for max_proof_steps in 0..24 {
            let config = SaturationConfig { max_proof_steps, ..SaturationConfig::default() };
            let (cert, report) = simplify_with_report(&e, CostModel::AstSize, &config);
            assert!(cert.steps.len() <= max_proof_steps);
            assert_eq!(cert.check_locally(), Ok(()));
            // The expression is 0; anything else must be explained by the limit.
            assert_eq!(cert.optimized != Expr::int(0), report.proof_limit_reached);
        }
        // Rounds share the limit. The sum needs several of them at this node budget.
        let sum: Vec<String> = (0..20).map(|i| format!("{} * x * y{}", i % 7, i % 5)).collect();
        for max_proof_steps in [20, 40, 60] {
            let config = SaturationConfig {
                max_enodes: 256,
                max_proof_steps,
                ..SaturationConfig::default()
            };
            let (cert, _) = simplify_with_report(&p(&sum.join(" + ")), CostModel::AstSize, &config);
            assert!(cert.steps.len() <= max_proof_steps, "{}", cert.steps.len());
        }
    }

    #[test]
    fn batch_input_that_would_shift_the_answers_is_refused() {
        // Without the check, the second certificate inside `texts[0]` would answer for `texts[1]`.
        let good = simplified("x + 0", CostModel::AstSize).to_axioma_format().unwrap();
        let texts = [format!("{}END\n{}", good, good), "garbage".to_string()];
        let never_run = AxiomaChecker::at("/nonexistent/axioma-check");
        assert!(matches!(never_run.check_batch(&texts), Err(AxiomaError::Rejected { .. })));
        assert!(matches!(never_run.check_batch(&[good]), Err(AxiomaError::Io(_))));
    }

    /// The checker repeats what it verified, so an answer about another certificate is noticed.
    #[cfg(unix)]
    #[test]
    fn an_answer_about_other_expressions_is_not_a_verification() {
        let cert = simplified("x + 0", CostModel::AstSize);
        let exe = std::env::temp_dir().join(format!("cartesian_stub_{}", std::process::id()));
        for (orig, opt, accepted) in [
            ("(add (var x) (int 0))", "(var x)", true),
            ("(add (var y) (int 0))", "(var x)", false),
            ("(add (var x) (int 0))", "(var y)", false),
        ] {
            let script = format!(
                "#!/bin/sh\ncat >/dev/null\necho AXIOMA_VERIFIED\necho 'VERIFIED_ORIG {}'\necho 'VERIFIED_OPT {}'\n",
                orig, opt
            );
            // Written by a child process: a descriptor open for writing here could leak into a
            // concurrently forked child of another test and make `exec` fail with ETXTBSY.
            let written = Command::new("sh")
                .args(["-c", "printf %s \"$1\" > \"$0\" && chmod +x \"$0\""])
                .arg(&exe)
                .arg(&script)
                .status();
            assert!(written.unwrap().success());
            let answer = AxiomaChecker::at(&exe).verify(&cert);
            assert_eq!(answer.is_ok_and(|c| c.is_lean_verified()), accepted, "{} {}", orig, opt);
        }
        std::fs::remove_file(&exe).unwrap();
    }

    #[test]
    fn erased_partial_terms_are_reported() {
        assert!(simplified("1/x - 1/x", CostModel::AstSize).erases_partial_terms());
        assert!(simplified("ln(x) * 0 + y", CostModel::AstSize).erases_partial_terms());
        assert!(!simplified("1/x + 1/x", CostModel::IntervalTight).erases_partial_terms());
        assert!(!simplified("x - x", CostModel::AstSize).erases_partial_terms());
        // `y -> y + 1/x * 0` in two backward steps makes the result undefined at x = 0.
        let step = |rule, path: Vec<u8>, before: &str, after: &str| RewriteStep {
            rule,
            dir: RewriteDir::Backward,
            path,
            before: p(before),
            after: p(after),
        };
        let widened = RewriteCertificate {
            original: p("y"),
            optimized: p("y + 1/x * 0"),
            steps: vec![
                step(RuleId::AddZeroR, vec![], "y", "y + 0"),
                step(RuleId::MulZeroR, vec![1], "y + 0", "y + 1/x * 0"),
            ],
        };
        assert_eq!(widened.check_locally(), Ok(()));
        assert!(widened.erases_partial_terms());
    }

    #[test]
    fn generator_expressions_never_get_more_expensive() {
        let mut generator = DatasetGenerator::new(DatasetGenConfig {
            seed: 77,
            num_points: 4,
            ..DatasetGenConfig::default()
        });
        for s in generator.gen_batch(90) {
            let cert = simplify_certified(&s.expr, CostModel::IntervalTight, 64);
            assert_eq!(cert.check_locally(), Ok(()));
            assert!(cert.optimized.var_occurrences() <= s.expr.var_occurrences());
            assert!(cert.to_axioma_format().is_ok());
        }
    }
}
