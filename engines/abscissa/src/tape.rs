//! SSA bytecode tape and its evaluators for Axis 1 (`Abscissa`).
//!
//! `Tape::compile` lowers an expression to a static-single-assignment instruction list with
//! common-subexpression elimination. No register reuse is performed: instruction `i` writes
//! register `i`, so `num_regs == instrs.len()`.
//!
//! One tape supports:
//!   1. scalar `f64` evaluation (`eval_scalar`);
//!   2. interval evaluation with outward rounding and a min/max choice trace (`eval_interval`),
//!      optionally combined with affine arithmetic (`eval_hybrid`);
//!   3. forward-mode dual numbers (`eval_dual`);
//!   4. WGSL source generation, for point values (`emit_wgsl`) and for `f32` interval enclosures
//!      (`emit_wgsl_interval`).
//!
//! The specialisation of tapes by a choice trace follows M. Keeter's Fidget; the use of interval
//! enclosures for plotting follows J. Tupper.
//!
//! # What the interval evaluator guarantees
//!
//! Let `f` be the real function denoted by the tape, evaluated in exact real arithmetic on the
//! real numbers denoted by its constants (see [`const_enclosure`]), and let `X` be the input box.
//! For every `x` in `X` at which `f` is defined, `f(x)` lies in the returned interval. Points
//! where some subterm is undefined (`sqrt` or `ln` of a negative number, division by zero) carry
//! no information: the enclosure speaks only about the natural domain of `f`. If `f` is certainly
//! defined everywhere on `X`, or certainly nowhere, [`Domain`] says so.
//!
//! The guarantee rests on two assumptions about the platform:
//!   * `+ - * /` and `sqrt` on `f64` are correctly rounded to nearest (IEEE 754), and
//!   * the library functions `sin`, `cos`, `exp`, `ln` are accurate to [`LIBM_ULP_BOUND`] units in
//!     the last place. Rust does not specify this; glibc documents at most 1 ulp for these four
//!     functions on x86-64 and AArch64. The bound is checked against independent
//!     multiple-precision arithmetic, on a finite sample, by `ordinate/tests/enclosure.rs`.
//!     Joint evaluation with affine arithmetic (`eval_hybrid`, `eval_affine`) also calls `asin` and
//!     `acos` and needs the same bound for them.

use std::collections::HashMap;
use std::f64::consts::{FRAC_PI_2, PI, TAU};
use std::fmt;

use crate::ast::{BinOp, Expr, UnaryOp, canonical_f64_bits};
use crate::ffi_abi::{CartesianInstr, CartesianOpCode, CartesianTapeView, MAX_TAPE_REGISTERS};

// ---------------------------------------------------------------------------------------------
// Directed rounding
// ---------------------------------------------------------------------------------------------

/// Assumed worst-case error, in units in the last place, of the `f64` library functions `sin`,
/// `cos`, `exp`, `ln`, `atan2`, `asin` and `acos`. Every soundness statement in this crate about a tape that uses
/// one of these functions is conditional on this bound.
pub const LIBM_ULP_BOUND: u32 = 2;

/// Number of adjacent-float steps applied to a library result. One ulp may span two steps just
/// below a power of two, hence the factor two.
const LIBM_STEPS: u32 = 2 * LIBM_ULP_BOUND;

#[inline]
pub(crate) fn libm_down(v: f64) -> f64 {
    let mut r = v;
    for _ in 0..LIBM_STEPS {
        r = r.next_down();
    }
    r
}

#[inline]
pub(crate) fn libm_up(v: f64) -> f64 {
    let mut r = v;
    for _ in 0..LIBM_STEPS {
        r = r.next_up();
    }
    r
}

/// Rounded sum and the exact rounding error `(a + b) - fl(a + b)` (Knuth's TwoSum). The error is
/// non-finite if an intermediate result overflows.
#[inline]
pub(crate) fn two_sum(a: f64, b: f64) -> (f64, f64) {
    let s = a + b;
    let bb = s - a;
    (s, (a - (s - bb)) + (b - bb))
}

/// Largest `f64` not above `a + b`, or a smaller number.
#[inline]
pub(crate) fn add_down(a: f64, b: f64) -> f64 {
    let (s, e) = two_sum(a, b);
    if e >= 0.0 && e.is_finite() { s } else { s.next_down() }
}

/// Smallest `f64` not below `a + b`, or a larger number.
#[inline]
pub(crate) fn add_up(a: f64, b: f64) -> f64 {
    let (s, e) = two_sum(a, b);
    if e <= 0.0 && e.is_finite() { s } else { s.next_up() }
}

/// Lower bound of `a * b`. A zero factor annihilates an infinite one, because an infinite
/// endpoint stands for "unbounded", not for a value that is attained.
#[inline]
pub(crate) fn mul_down(a: f64, b: f64) -> f64 {
    if a == 0.0 || b == 0.0 { 0.0 } else { (a * b).next_down() }
}

/// Upper bound of `a * b`, with the same convention for zero as [`mul_down`].
#[inline]
pub(crate) fn mul_up(a: f64, b: f64) -> f64 {
    if a == 0.0 || b == 0.0 { 0.0 } else { (a * b).next_up() }
}

/// Lower bound of `x^n` for `x >= 0`.
fn pown_down(x: f64, mut n: u64) -> f64 {
    let mut base = x;
    let mut acc: Option<f64> = None;
    loop {
        if n & 1 == 1 {
            acc = Some(acc.map_or(base, |a| mul_down(a, base).max(0.0)));
        }
        n >>= 1;
        if n == 0 {
            return acc.unwrap_or(1.0);
        }
        base = mul_down(base, base).max(0.0);
    }
}

/// Upper bound of `x^n` for `x >= 0`.
fn pown_up(x: f64, mut n: u64) -> f64 {
    let mut base = x;
    let mut acc: Option<f64> = None;
    loop {
        if n & 1 == 1 {
            acc = Some(acc.map_or(base, |a| mul_up(a, base)));
        }
        n >>= 1;
        if n == 0 {
            return acc.unwrap_or(1.0);
        }
        base = mul_up(base, base);
    }
}

/// `true` if the exact decimal expansion of `v` has at most 15 significant digits, or `v` is an
/// integer of magnitude at most 2^53.
pub(crate) fn is_short_decimal(v: f64) -> bool {
    const LIMIT: u128 = 1_000_000_000_000_000;
    if !v.is_finite() {
        return false;
    }
    let mag = v.abs();
    if mag.fract() == 0.0 {
        if mag <= 9_007_199_254_740_992.0 {
            return true;
        }
        if mag >= 1e38 {
            return false;
        }
        let mut m = mag as u128;
        while m % 10 == 0 {
            m /= 10;
        }
        return m < LIMIT;
    }
    // mag = m / 2^k with m odd; its decimal significand is m * 5^k.
    let bits = mag.to_bits();
    let raw_exp = (bits >> 52) as i32;
    let frac = bits & ((1u64 << 52) - 1);
    let (mant, exp) = if raw_exp == 0 { (frac, -1074) } else { (frac | (1u64 << 52), raw_exp - 1075) };
    let tz = mant.trailing_zeros() as i32;
    let k = -(exp + tz);
    if !(1..=21).contains(&k) {
        return false;
    }
    let m = (mant >> tz) as u128;
    m * 5u128.pow(k as u32) < LIMIT
}

/// Interval of real numbers that a tape constant may stand for.
///
/// The parser rounds a decimal literal such as `0.1` to the nearest `f64`, so the stored value
/// generally differs from the number the user wrote. If the stored value has a short exact decimal
/// expansion (integers up to 2^53, `0.5`, `2.25`, `1e16`, ...) it is taken literally. This is the
/// number that the user wrote, because the parser refuses a literal such as
/// `1.00000000000000000001` that rounds to a short decimal without being equal to it. Any other
/// constant is widened by one unit in the last place on each side, which contains every real
/// number that rounds to it, including the literal and the mathematical constant pi.
pub fn const_enclosure(v: f64) -> Interval {
    if is_short_decimal(v) {
        Interval::point(v)
    } else {
        Interval::hull(v.next_down(), v.next_up())
    }
}

// ---------------------------------------------------------------------------------------------
// Interval arithmetic
// ---------------------------------------------------------------------------------------------

/// Closed interval `[lo, hi]` with outward-rounded arithmetic.
///
/// For each operation `op` and operands `A`, `B`, the result contains `a op b` for all `a` in `A`
/// and `b` in `B` for which it is defined. Endpoints may be infinite; an infinite endpoint means
/// that the interval is unbounded on that side. See the module documentation for the assumptions
/// on `sin`, `cos`, `exp` and `ln`.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Interval {
    pub lo: f64,
    pub hi: f64,
}

impl Interval {
    pub fn new(lo: f64, hi: f64) -> Self {
        debug_assert!(lo <= hi || lo.is_nan() || hi.is_nan());
        Self { lo, hi }
    }

    /// `[lo, hi]`, or the whole line if an endpoint is NaN.
    #[inline]
    pub(crate) fn hull(lo: f64, hi: f64) -> Self {
        if lo.is_nan() || hi.is_nan() { Self::entire() } else { Self::new(lo, hi) }
    }

    pub fn point(v: f64) -> Self {
        Self { lo: v, hi: v }
    }

    pub fn entire() -> Self {
        Self {
            lo: f64::NEG_INFINITY,
            hi: f64::INFINITY,
        }
    }

    pub fn contains(self, v: f64) -> bool {
        self.lo <= v && v <= self.hi
    }

    pub fn contains_zero(self) -> bool {
        self.lo <= 0.0 && self.hi >= 0.0
    }

    pub fn strictly_positive(self) -> bool {
        self.lo > 0.0
    }

    pub fn strictly_negative(self) -> bool {
        self.hi < 0.0
    }

    /// Both endpoints are finite.
    pub fn is_bounded(self) -> bool {
        self.lo.is_finite() && self.hi.is_finite()
    }

    pub fn width(self) -> f64 {
        add_up(self.hi, -self.lo)
    }

    /// Intersection of two enclosures of the same quantity. If they are disjoint the quantity has
    /// no value anywhere on the box; `self` is returned then, which is still a valid enclosure.
    pub fn intersect(self, other: Self) -> Self {
        let lo = self.lo.max(other.lo);
        let hi = self.hi.min(other.hi);
        if lo <= hi { Self::new(lo, hi) } else { self }
    }

    pub fn add(self, other: Self) -> Self {
        Self::hull(add_down(self.lo, other.lo), add_up(self.hi, other.hi))
    }

    pub fn sub(self, other: Self) -> Self {
        Self::hull(add_down(self.lo, -other.hi), add_up(self.hi, -other.lo))
    }

    pub fn neg(self) -> Self {
        Self::new(-self.hi, -self.lo)
    }

    pub fn mul(self, other: Self) -> Self {
        let (a, b, c, d) = (self.lo, self.hi, other.lo, other.hi);
        let lo = mul_down(a, c).min(mul_down(a, d)).min(mul_down(b, c)).min(mul_down(b, d));
        let hi = mul_up(a, c).max(mul_up(a, d)).max(mul_up(b, c)).max(mul_up(b, d));
        Self::hull(lo, hi)
    }

    pub fn div(self, other: Self) -> Self {
        if other.contains_zero() {
            return Self::entire();
        }
        if !self.is_bounded() || !other.is_bounded() {
            return self.mul(other.recip());
        }
        let q = [self.lo / other.lo, self.lo / other.hi, self.hi / other.lo, self.hi / other.hi];
        let lo = q.iter().copied().fold(f64::INFINITY, f64::min);
        let hi = q.iter().copied().fold(f64::NEG_INFINITY, f64::max);
        Self::new(lo.next_down(), hi.next_up())
    }

    /// `1 / x`; the whole line if the interval contains zero.
    pub fn recip(self) -> Self {
        if self.contains_zero() {
            return Self::entire();
        }
        // The endpoints have the same sign, so clamping at zero keeps the sign information that
        // the outward step may lose when a reciprocal underflows.
        let (lo, hi) = ((1.0 / self.hi).next_down(), (1.0 / self.lo).next_up());
        if self.lo > 0.0 { Self::new(lo.max(0.0), hi) } else { Self::new(lo, hi.min(0.0)) }
    }

    pub fn sq(self) -> Self {
        let m = self.abs();
        Self::new(mul_down(m.lo, m.lo).max(0.0), mul_up(m.hi, m.hi))
    }

    /// Range of `sqrt` over the non-negative part of the interval; the whole line if there is none.
    pub fn sqrt(self) -> Self {
        if self.hi < 0.0 {
            return Self::entire();
        }
        let lo = if self.lo > 0.0 { self.lo.sqrt().next_down() } else { 0.0 };
        let hi = if self.hi == 0.0 { 0.0 } else { self.hi.sqrt().next_up() };
        Self::new(lo, hi)
    }

    pub fn abs(self) -> Self {
        if self.contains_zero() {
            Self::new(0.0, self.lo.abs().max(self.hi.abs()))
        } else {
            let a = self.lo.abs();
            let b = self.hi.abs();
            Self::new(a.min(b), a.max(b))
        }
    }

    pub fn exp(self) -> Self {
        Self::new(libm_down(self.lo.exp()).max(0.0), libm_up(self.hi.exp()))
    }

    /// Range of `ln` over the positive part of the interval; the whole line if there is none.
    pub fn ln(self) -> Self {
        if self.hi <= 0.0 {
            return Self::entire();
        }
        let lo = if self.lo <= 0.0 { f64::NEG_INFINITY } else { libm_down(self.lo.ln()) };
        Self::new(lo, libm_up(self.hi.ln()))
    }

    /// `true` unless the interval certainly contains no point `phase + 2 pi k`.
    ///
    /// The quotient below carries a relative error of a few units of roundoff, which the slack
    /// covers with a wide margin; a false positive only widens the result.
    fn may_contain_phase(self, phase: f64) -> bool {
        let slack = |q: f64| 16.0 * f64::EPSILON * (q.abs() + 1.0);
        let q_lo = (self.lo - phase) / TAU;
        let q_hi = (self.hi - phase) / TAU;
        (q_lo - slack(q_lo)).ceil() <= (q_hi + slack(q_hi)).floor()
    }

    /// Arguments beyond this magnitude are not reduced modulo 2 pi; the result is `[-1, 1]`.
    const TRIG_ARG_LIMIT: f64 = 1_073_741_824.0;

    fn trig(self, f: fn(f64) -> f64, peak: f64, trough: f64) -> Self {
        let in_range = self.lo >= -Self::TRIG_ARG_LIMIT && self.hi <= Self::TRIG_ARG_LIMIT;
        if !in_range || self.hi - self.lo >= TAU {
            return Self::new(-1.0, 1.0);
        }
        let (a, b) = (f(self.lo), f(self.hi));
        let lo = if self.may_contain_phase(trough) { -1.0 } else { libm_down(a.min(b)).max(-1.0) };
        let hi = if self.may_contain_phase(peak) { 1.0 } else { libm_up(a.max(b)).min(1.0) };
        Self::new(lo, hi)
    }

    pub fn sin(self) -> Self {
        self.trig(f64::sin, FRAC_PI_2, -FRAC_PI_2)
    }

    pub fn cos(self) -> Self {
        self.trig(f64::cos, 0.0, PI)
    }

    /// Integer power by repeated outward-rounded multiplication.
    pub fn powi(self, n: i64) -> Self {
        let m = n.unsigned_abs();
        let p = if n == 0 {
            return Self::point(1.0);
        } else if m == 1 {
            self
        } else if m % 2 == 0 {
            let a = self.abs();
            Self::new(pown_down(a.lo, m), pown_up(a.hi, m))
        } else {
            let lo = if self.lo >= 0.0 { pown_down(self.lo, m) } else { -pown_up(-self.lo, m) };
            let hi = if self.hi >= 0.0 { pown_up(self.hi, m) } else { -pown_down(-self.hi, m) };
            Self::new(lo, hi)
        };
        if n > 0 {
            p
        } else if m % 2 == 0 && p.lo == 0.0 {
            // An even negative power is positive and unbounded near zero.
            let lo = if p.hi == 0.0 { 0.0 } else { (1.0 / p.hi).next_down().max(0.0) };
            Self::new(lo, f64::INFINITY)
        } else {
            p.recip()
        }
    }

    /// Real power `x^y`. For a fixed integer `y` every base is admitted. Otherwise a negative base
    /// is undefined unless `y` takes an integer value, in which case nothing is claimed.
    pub fn pow(self, exp: Self) -> Self {
        if exp.lo == exp.hi && exp.lo.fract() == 0.0 && exp.lo.abs() <= 9_007_199_254_740_992.0 {
            return self.powi(exp.lo as i64);
        }
        if self.lo < 0.0 && exp.lo.ceil() <= exp.hi {
            return Self::entire();
        }
        if self.hi < 0.0 {
            return Self::entire();
        }
        if self.hi == 0.0 {
            // Only 0^y with y >= 0 is defined. It is 1 for y = 0, else 0.
            return Self::new(0.0, if exp.lo > 0.0 { 0.0 } else { 1.0 });
        }
        self.ln().mul(exp).exp()
    }

    pub fn min(self, other: Self) -> Self {
        Self::new(self.lo.min(other.lo), self.hi.min(other.hi))
    }

    pub fn max(self, other: Self) -> Self {
        Self::new(self.lo.max(other.lo), self.hi.max(other.hi))
    }
}

/// `min` of the tape ABI: NaN if either operand is NaN, otherwise the smaller operand, with ties
/// resolved to the left operand. See [`crate::ffi_abi`].
#[inline]
pub fn tape_min(a: f64, b: f64) -> f64 {
    if a.is_nan() || b.is_nan() {
        f64::NAN
    } else if a <= b {
        a
    } else {
        b
    }
}

/// `max` of the tape ABI, with the same conventions as [`tape_min`].
#[inline]
pub fn tape_max(a: f64, b: f64) -> f64 {
    if a.is_nan() || b.is_nan() {
        f64::NAN
    } else if a >= b {
        a
    } else {
        b
    }
}

/// `pow` of the tape ABI: NaN if either operand is NaN, otherwise C `pow`. See [`crate::ffi_abi`].
#[inline]
pub fn tape_pow(a: f64, b: f64) -> f64 {
    if a.is_nan() || b.is_nan() { f64::NAN } else { a.powf(b) }
}

/// Chain-rule term `partial * d`, which is 0 for a tangent of exactly 0 even if the partial
/// derivative is infinite.
#[inline]
fn chain(partial: f64, d: f64) -> f64 {
    if d == 0.0 { 0.0 } else { partial * d }
}

/// Forward-mode dual number `(value, derivative)`.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Dual {
    pub val: f64,
    pub der: f64,
}

impl Dual {
    pub fn constant(val: f64) -> Self {
        Self { val, der: 0.0 }
    }
    pub fn variable(val: f64) -> Self {
        Self { val, der: 1.0 }
    }
}

/// Choice recorded during interval evaluation for min/max branch pruning.
///
/// `Left` or `Right` is recorded only if the discarded operand is both decided by the bounds and
/// certainly defined on the whole box, so that dropping it cannot turn a NaN into a number.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BranchChoice {
    Left,
    Right,
    Both,
}

/// What an interval evaluation shows about the natural domain of a function on a box.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Domain {
    /// The function is certainly defined and finite at every point of the box.
    Everywhere,
    /// The function is certainly defined at no point of the box.
    Nowhere,
    /// Neither of both could be shown.
    Unknown,
}

/// Reason why an expression could not be compiled to a [`Tape`].
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum TapeError {
    /// A free variable of the expression is missing from the variable list.
    UnboundVariable(String),
    /// The expression needs more registers than the 16-bit register fields of the ABI can address.
    TooManyRegisters { limit: usize },
}

impl fmt::Display for TapeError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            TapeError::UnboundVariable(name) => write!(f, "variable '{}' not bound in Tape::compile", name),
            TapeError::TooManyRegisters { limit } => {
                write!(f, "expression needs more than {} tape registers", limit)
            }
        }
    }
}

impl std::error::Error for TapeError {}

/// Result of [`Tape::eval_hybrid`].
#[derive(Debug, Clone)]
pub struct HybridEval {
    /// Enclosure of the output.
    pub range: Interval,
    /// Affine form of the output; its concretisation contains the same values as `range`.
    pub affine: crate::affine::AffineForm,
    pub trace: Vec<(usize, BranchChoice)>,
    pub domain: Domain,
}

/// Compiled SSA tape. Instruction `i` writes register `i`.
#[derive(Debug, Clone)]
pub struct Tape {
    pub var_names: Vec<String>,
    pub instrs: Vec<CartesianInstr>,
    pub consts: Vec<f64>,
    pub num_regs: u32,
    pub output_reg: u32,
}

/// Structural key of an instruction, used for common-subexpression elimination.
#[derive(PartialEq, Eq, Hash)]
enum NodeKey {
    Const(u64),
    Input(u32),
    Op(u8, u16, u16),
}

struct Compiler<'a> {
    var_map: HashMap<&'a str, u32>,
    instrs: Vec<CartesianInstr>,
    consts: Vec<f64>,
    memo: HashMap<NodeKey, u16>,
}

impl Compiler<'_> {
    fn emit(&mut self, expr: &Expr) -> Result<u16, TapeError> {
        let (key, op, src_a, src_b) = match expr {
            Expr::Num(v) => (NodeKey::Const(canonical_f64_bits(*v)), CartesianOpCode::LoadConst, 0, 0),
            Expr::Var(name) => {
                let idx = *self
                    .var_map
                    .get(name.as_str())
                    .ok_or_else(|| TapeError::UnboundVariable(name.clone()))?;
                (NodeKey::Input(idx), CartesianOpCode::LoadInput, 0, 0)
            }
            Expr::Unary(op, a) => {
                let ra = self.emit(a)?;
                let code = match op {
                    UnaryOp::Neg => CartesianOpCode::Neg,
                    UnaryOp::Sin => CartesianOpCode::Sin,
                    UnaryOp::Cos => CartesianOpCode::Cos,
                    UnaryOp::Exp => CartesianOpCode::Exp,
                    UnaryOp::Ln => CartesianOpCode::Ln,
                    UnaryOp::Sqrt => CartesianOpCode::Sqrt,
                    UnaryOp::Abs => CartesianOpCode::Abs,
                    UnaryOp::Square => CartesianOpCode::Square,
                };
                (NodeKey::Op(code as u8, ra, 0), code, ra, 0)
            }
            Expr::Binary(op, l, r) => {
                let rl = self.emit(l)?;
                let rr = self.emit(r)?;
                let code = match op {
                    BinOp::Add => CartesianOpCode::Add,
                    BinOp::Sub => CartesianOpCode::Sub,
                    BinOp::Mul => CartesianOpCode::Mul,
                    BinOp::Div => CartesianOpCode::Div,
                    BinOp::Pow => CartesianOpCode::Pow,
                    BinOp::Min => CartesianOpCode::Min,
                    BinOp::Max => CartesianOpCode::Max,
                };
                (NodeKey::Op(code as u8, rl, rr), code, rl, rr)
            }
        };
        if let Some(&reg) = self.memo.get(&key) {
            return Ok(reg);
        }
        let dst = u16::try_from(self.instrs.len())
            .map_err(|_| TapeError::TooManyRegisters { limit: MAX_TAPE_REGISTERS })?;
        let imm_idx = match (&key, expr) {
            (NodeKey::Input(idx), _) => *idx,
            (NodeKey::Const(_), Expr::Num(v)) => {
                self.consts.push(*v);
                (self.consts.len() - 1) as u32
            }
            _ => 0,
        };
        self.instrs.push(CartesianInstr {
            op: op as u8,
            _pad0: 0,
            dst,
            src_a,
            src_b,
            imm_idx,
            _reserved: 0,
        });
        self.memo.insert(key, dst);
        Ok(dst)
    }
}

/// Domain of the result of instruction `op`, given enclosures and domains of its operands. Every operation
/// is undefined where an operand is undefined, so `Nowhere` passes from an operand to the result.
fn op_domain(op: u8, (a, da): (Interval, Domain), (b, db): (Interval, Domain), result: Interval) -> Domain {
    let binary = (2..=8).contains(&op);
    if op >= 2 && (da == Domain::Nowhere || (binary && db == Domain::Nowhere)) {
        return Domain::Nowhere;
    }
    // An enclosure contains every value that the operand takes, so an operation that is undefined on the
    // whole enclosure is undefined at every point of the box.
    let nowhere = match op {
        5 => b.lo == 0.0 && b.hi == 0.0,
        6 => {
            let no_integer = b.lo.ceil() > b.hi;
            let negative = b.hi < 0.0;
            (a.hi < 0.0 && no_integer)
                || (a.hi <= 0.0 && no_integer && negative)
                || (a.lo == 0.0 && a.hi == 0.0 && negative)
        }
        13 => a.hi <= 0.0,
        14 => a.hi < 0.0,
        _ => false,
    };
    if nowhere {
        return Domain::Nowhere;
    }
    let in_domain = match op {
        5 => !b.contains_zero(),
        6 => {
            let integer = b.lo == b.hi && b.lo.fract() == 0.0;
            a.lo > 0.0 || (integer && (b.lo >= 0.0 || !a.contains_zero())) || (a.lo >= 0.0 && b.lo > 0.0)
        }
        13 => a.lo > 0.0,
        14 => a.lo >= 0.0,
        _ => true,
    };
    let operands = op < 2 || (da == Domain::Everywhere && (!binary || db == Domain::Everywhere));
    if operands && in_domain && result.is_bounded() { Domain::Everywhere } else { Domain::Unknown }
}

impl Tape {
    /// Compile an `Expr` into an SSA tape with common-subexpression elimination, given an explicit
    /// ordered variable list.
    ///
    /// # Panics
    ///
    /// Panics if [`Tape::try_compile`] would return an error.
    pub fn compile(expr: &Expr, var_names: &[&str]) -> Self {
        Self::try_compile(expr, var_names).unwrap_or_else(|e| panic!("{}", e))
    }

    /// As [`Tape::compile`], reporting an unbound variable, or an expression with more than
    /// [`MAX_TAPE_REGISTERS`] distinct subterms, as an error.
    pub fn try_compile(expr: &Expr, var_names: &[&str]) -> Result<Self, TapeError> {
        let mut c = Compiler {
            var_map: var_names.iter().enumerate().map(|(i, &s)| (s, i as u32)).collect(),
            instrs: Vec::new(),
            consts: Vec::new(),
            memo: HashMap::new(),
        };
        let output_reg = c.emit(expr)? as u32;
        Ok(Tape {
            var_names: var_names.iter().map(|s| s.to_string()).collect(),
            num_regs: c.instrs.len() as u32,
            instrs: c.instrs,
            consts: c.consts,
            output_reg,
        })
    }

    /// Produce a zero-copy C-ABI view for C++23 `Applicate`/`Spissitude`.
    pub fn as_ffi_view(&self) -> CartesianTapeView {
        CartesianTapeView {
            instrs: self.instrs.as_ptr(),
            num_instrs: self.instrs.len(),
            consts: self.consts.as_ptr(),
            num_consts: self.consts.len(),
            num_regs: self.num_regs,
            output_reg: self.output_reg,
        }
    }

    /// Scalar evaluation in round-to-nearest `f64`. No error bound is implied.
    pub fn eval_scalar(&self, inputs: &[f64]) -> f64 {
        let mut regs = vec![0.0f64; self.num_regs as usize];
        for ins in &self.instrs {
            let a = regs[ins.src_a as usize];
            let b = regs[ins.src_b as usize];
            regs[ins.dst as usize] = match ins.op {
                0 => inputs[ins.imm_idx as usize],
                1 => self.consts[ins.imm_idx as usize],
                2 => a + b,
                3 => a - b,
                4 => a * b,
                5 => a / b,
                6 => tape_pow(a, b),
                7 => tape_min(a, b),
                8 => tape_max(a, b),
                9 => -a,
                10 => a.sin(),
                11 => a.cos(),
                12 => a.exp(),
                13 => a.ln(),
                14 => a.sqrt(),
                15 => a.abs(),
                16 => a * a,
                _ => f64::NAN,
            };
        }
        regs[self.output_reg as usize]
    }

    /// Interval of one instruction from the intervals of its operands.
    #[inline]
    fn interval_op(&self, ins: &CartesianInstr, a: Interval, b: Interval, inputs: &[Interval]) -> Interval {
        match ins.op {
            0 => {
                let iv = inputs[ins.imm_idx as usize];
                Interval::hull(iv.lo, iv.hi)
            }
            1 => const_enclosure(self.consts[ins.imm_idx as usize]),
            2 => a.add(b),
            3 => a.sub(b),
            4 => a.mul(b),
            5 => a.div(b),
            6 => a.pow(b),
            7 => a.min(b),
            8 => a.max(b),
            9 => a.neg(),
            10 => a.sin(),
            11 => a.cos(),
            12 => a.exp(),
            13 => a.ln(),
            14 => a.sqrt(),
            15 => a.abs(),
            16 => a.sq(),
            _ => Interval::entire(),
        }
    }

    /// Choice at a `min` (`op == 7`) or `max` (`op == 8`) with operand ranges `a`, `b`.
    #[inline]
    fn branch_choice(op: u8, a: Interval, b: Interval, da: Domain, db: Domain) -> BranchChoice {
        let (left, right) = if op == 7 {
            (a.hi <= b.lo, b.hi <= a.lo)
        } else {
            (a.lo >= b.hi, b.lo >= a.hi)
        };
        if left && db == Domain::Everywhere {
            BranchChoice::Left
        } else if right && da == Domain::Everywhere {
            BranchChoice::Right
        } else {
            BranchChoice::Both
        }
    }

    /// Outward-rounded interval evaluation together with the min/max choice trace.
    pub fn eval_interval(&self, inputs: &[Interval]) -> (Interval, Vec<(usize, BranchChoice)>) {
        let (range, trace, _) = self.eval_interval_decorated(inputs);
        (range, trace)
    }

    /// As [`Tape::eval_interval`]; the third component says what is known about the domain.
    pub fn eval_interval_decorated(
        &self,
        inputs: &[Interval],
    ) -> (Interval, Vec<(usize, BranchChoice)>, Domain) {
        let mut regs = vec![(Interval::point(0.0), Domain::Everywhere); self.num_regs as usize];
        let mut trace = Vec::new();
        for (idx, ins) in self.instrs.iter().enumerate() {
            let a = regs[ins.src_a as usize];
            let b = regs[ins.src_b as usize];
            let r = self.interval_op(ins, a.0, b.0, inputs);
            if ins.op == 7 || ins.op == 8 {
                trace.push((idx, Self::branch_choice(ins.op, a.0, b.0, a.1, b.1)));
            }
            regs[ins.dst as usize] = (r, op_domain(ins.op, a, b, r));
        }
        let (range, domain) = regs[self.output_reg as usize];
        (range, trace, domain)
    }

    /// Affine evaluation over the noise symbols of `var_forms`. The concretisation of the result
    /// contains the value of the tape at every point described by `var_forms` where it is defined.
    pub fn eval_affine(&self, var_forms: &[crate::affine::AffineForm]) -> crate::affine::AffineForm {
        use crate::affine::AffineForm;
        let mut regs: Vec<AffineForm> = Vec::with_capacity(self.num_regs as usize);
        for ins in &self.instrs {
            let r = match ins.op {
                0 => var_forms[ins.imm_idx as usize].clone(),
                1 => AffineForm::literal(self.consts[ins.imm_idx as usize]),
                op => {
                    let a = &regs[ins.src_a as usize];
                    let b = &regs[ins.src_b as usize];
                    a.apply(op, a.to_interval(), b, b.to_interval())
                }
            };
            regs.push(r);
        }
        regs.swap_remove(self.output_reg as usize)
    }

    /// Joint interval and affine evaluation on a box.
    ///
    /// Every register carries an interval and an affine form for the same quantity. After each
    /// instruction the interval is intersected with the concretisation of the affine form, and the
    /// nonlinear affine approximations are built on the intersected range. The returned range is
    /// therefore an enclosure at least as tight as either method alone would give on the same
    /// operand ranges.
    pub fn eval_hybrid(&self, inputs: &[Interval]) -> HybridEval {
        use crate::affine::AffineForm;
        let mut regs: Vec<(Interval, Domain, AffineForm)> = Vec::with_capacity(self.num_regs as usize);
        let mut trace = Vec::new();
        let whole = (Interval::entire(), Domain::Unknown);
        for (idx, ins) in self.instrs.iter().enumerate() {
            let next = match ins.op {
                0 => {
                    let iv = self.interval_op(ins, Interval::entire(), Interval::entire(), inputs);
                    (iv, op_domain(0, whole, whole, iv), AffineForm::from_interval(iv, ins.imm_idx + 1))
                }
                1 => {
                    let c = self.consts[ins.imm_idx as usize];
                    let iv = const_enclosure(c);
                    (iv, op_domain(1, whole, whole, iv), AffineForm::literal(c))
                }
                op => {
                    let (a, da, fa) = &regs[ins.src_a as usize];
                    let (b, db, fb) = &regs[ins.src_b as usize];
                    let choice = (op == 7 || op == 8).then(|| Self::branch_choice(op, *a, *b, *da, *db));
                    if let Some(c) = choice {
                        trace.push((idx, c));
                    }
                    let form = fa.apply(op, *a, fb, *b);
                    let r = self.interval_op(ins, *a, *b, inputs).intersect(form.to_interval());
                    (r, op_domain(op, (*a, *da), (*b, *db), r), form)
                }
            };
            regs.push(next);
        }
        let (range, domain, affine) = regs.swap_remove(self.output_reg as usize);
        HybridEval { range, affine, trace, domain }
    }

    /// Specialise the tape to a region given the choice trace of an interval evaluation on it:
    /// decided `min`/`max` instructions are bypassed and dead instructions removed. On that region
    /// the result denotes the same real function as the original tape, with the same domain.
    ///
    /// With a trace from [`Tape::eval_interval`], `eval_scalar` also returns the same `f64`, because
    /// interval enclosures contain the values computed in round-to-nearest (for library functions,
    /// if their error is at most half of [`LIBM_ULP_BOUND`]). With a trace from
    /// [`Tape::eval_hybrid`] the computed values may differ by rounding error, since affine
    /// enclosures use cancellations that the scalar evaluation performs only approximately.
    pub fn specialize_for_trace(&self, trace: &[(usize, BranchChoice)]) -> Tape {
        if trace.iter().all(|(_, c)| *c == BranchChoice::Both) {
            return self.clone();
        }
        let choice_map: HashMap<usize, BranchChoice> = trace.iter().copied().collect();
        // Register numbers fit in 16 bits by construction (see `try_compile`).
        let mut redirect: Vec<u16> = (0..self.num_regs).map(|r| r as u16).collect();
        let mut pruned_instrs = self.instrs.clone();

        for (idx, ins) in pruned_instrs.iter_mut().enumerate() {
            ins.src_a = redirect[ins.src_a as usize];
            ins.src_b = redirect[ins.src_b as usize];
            if let Some(&choice) = choice_map.get(&idx) {
                match choice {
                    BranchChoice::Left => redirect[ins.dst as usize] = ins.src_a,
                    BranchChoice::Right => redirect[ins.dst as usize] = ins.src_b,
                    BranchChoice::Both => {}
                }
            }
        }

        // Backward liveness pass from output_reg
        let final_out = redirect[self.output_reg as usize] as usize;
        let mut live = vec![false; pruned_instrs.len()];
        live[final_out] = true;
        for i in (0..pruned_instrs.len()).rev() {
            if !live[i] {
                continue;
            }
            let ins = pruned_instrs[i];
            match ins.op {
                0 | 1 => {}
                9..=16 => live[ins.src_a as usize] = true,
                2..=8 => {
                    live[ins.src_a as usize] = true;
                    live[ins.src_b as usize] = true;
                }
                _ => {}
            }
        }

        let mut remap = vec![0u16; pruned_instrs.len()];
        let mut compact = Vec::new();
        for (i, mut ins) in pruned_instrs.into_iter().enumerate() {
            if !live[i] {
                continue;
            }
            let new_dst = compact.len() as u16;
            remap[i] = new_dst;
            if ins.op >= 2 {
                ins.src_a = remap[ins.src_a as usize];
            }
            if (2..=8).contains(&ins.op) {
                ins.src_b = remap[ins.src_b as usize];
            }
            ins.dst = new_dst;
            compact.push(ins);
        }

        Tape {
            var_names: self.var_names.clone(),
            num_regs: compact.len() as u32,
            output_reg: remap[final_out] as u32,
            instrs: compact,
            consts: self.consts.clone(),
        }
    }

    /// Forward-mode derivative with respect to input `deriv_idx`, by the rules in
    /// [`crate::ffi_abi`]. The derivative is NaN wherever the value is.
    pub fn eval_dual(&self, inputs: &[f64], deriv_idx: usize) -> Dual {
        let mut regs = vec![Dual::constant(0.0); self.num_regs as usize];
        for ins in &self.instrs {
            let Dual { val: a, der: da } = regs[ins.src_a as usize];
            let Dual { val: b, der: db } = regs[ins.src_b as usize];
            let (val, der) = match ins.op {
                0 => {
                    let i = ins.imm_idx as usize;
                    (inputs[i], if i == deriv_idx { 1.0 } else { 0.0 })
                }
                1 => (self.consts[ins.imm_idx as usize], 0.0),
                2 => (a + b, da + db),
                3 => (a - b, da - db),
                4 => (a * b, chain(b, da) + chain(a, db)),
                5 => {
                    let v = a / b;
                    (v, if da == 0.0 && db == 0.0 { 0.0 } else { (da - chain(v, db)) / b })
                }
                6 => {
                    let v = tape_pow(a, b);
                    let mut d = 0.0;
                    if da != 0.0 && b != 0.0 {
                        d = b * tape_pow(a, b - 1.0) * da;
                    }
                    if db != 0.0 && !(a == 0.0 && b > 0.0) {
                        d += v * a.ln() * db;
                    }
                    (v, d)
                }
                7 | 8 if a.is_nan() || b.is_nan() => (f64::NAN, f64::NAN),
                7 => if a <= b { (a, da) } else { (b, db) },
                8 => if a >= b { (a, da) } else { (b, db) },
                9 => (-a, -da),
                10 => (a.sin(), chain(a.cos(), da)),
                11 => (a.cos(), chain(-a.sin(), da)),
                12 => {
                    let v = a.exp();
                    (v, chain(v, da))
                }
                // Adding 0.0 turns -0.0 into 0.0, where the slope is +inf.
                13 => (a.ln(), if da == 0.0 { 0.0 } else { da / (a + 0.0) }),
                14 => {
                    let v = a.sqrt();
                    (v, if da == 0.0 { 0.0 } else { da / (v + v + 0.0) })
                }
                15 => (a.abs(), if a >= 0.0 { da } else { -da }),
                16 => (a * a, chain(2.0 * a, da)),
                _ => (f64::NAN, f64::NAN),
            };
            regs[ins.dst as usize] = Dual { val, der };
        }
        let out = regs[self.output_reg as usize];
        if out.val.is_nan() { Dual { val: f64::NAN, der: f64::NAN } } else { out }
    }

    /// Compute `(f(x), ∇f(x))` across all inputs.
    pub fn eval_gradient(&self, inputs: &[f64]) -> (f64, Vec<f64>) {
        let mut grad = Vec::with_capacity(inputs.len());
        let mut val = 0.0;
        for i in 0..inputs.len() {
            let d = self.eval_dual(inputs, i);
            val = d.val;
            grad.push(d.der);
        }
        (val, grad)
    }
}

// ---------------------------------------------------------------------------------------------
// WGSL generation
// ---------------------------------------------------------------------------------------------

/// Reason why a tape could not be translated to WGSL.
#[derive(Debug, Clone, PartialEq)]
pub enum WgslError {
    /// The function name is not a usable WGSL identifier.
    InvalidFunctionName(String),
    /// A constant is not finite, or its magnitude lies outside the normal range of `f32`.
    ConstantOutOfRange(f64),
}

impl fmt::Display for WgslError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            WgslError::InvalidFunctionName(name) => {
                write!(f, "'{}' is not a usable WGSL function name", name)
            }
            WgslError::ConstantOutOfRange(v) => {
                write!(f, "constant {:e} is outside the normal range of f32", v)
            }
        }
    }
}

impl std::error::Error for WgslError {}

/// Keywords and reserved words of WGSL, and the predeclared names used by the generated code.
const WGSL_RESERVED: &str = " alias break case const const_assert continue continuing default \
diagnostic discard else enable false fn for if let loop override requires return struct switch \
true var while NULL Self abstract active alignas alignof as asm asm_fragment async attribute auto \
await become cast catch class co_await co_return co_yield coherent column_major common compile \
compile_fragment concept const_cast consteval constexpr constinit crate debugger decltype delete \
demote demote_to_helper do dynamic_cast enum explicit export extends extern external fallthrough \
filter final finally friend from fxgroup get goto groupshared highp impl implements import inline \
instanceof interface layout lowp macro macro_rules match mediump meta mod module move mut mutable \
namespace new nil noexcept noinline nointerpolation non_coherent noncoherent noperspective null \
nullptr of operator package packoffset partition pass patch pixelfragment precise precision \
premerge priv protected pub public readonly ref regardless register reinterpret_cast require \
resource restrict self set shared sizeof smooth snorm static static_assert static_cast std \
subroutine super target template this thread_local throw trait try type typedef typeid typename \
typeof union unless unorm unsafe unsized use using varying virtual volatile wgsl where with \
writeonly yield abs min max sin cos exp log sqrt pow select floor clamp bitcast f32 u32 i32 bool \
vec2 ";

fn check_wgsl_fn_name(name: &str) -> Result<(), WgslError> {
    let well_formed = name.starts_with(|c: char| c.is_ascii_alphabetic())
        && name.chars().all(|c| c.is_ascii_alphanumeric() || c == '_');
    let register = name.starts_with('r') && name[1..].bytes().all(|b| b.is_ascii_digit());
    let reserved = WGSL_RESERVED.contains(&format!(" {} ", name));
    let internal = ["iv_", "IV_", "tape_", "v_"].iter().any(|p| name.starts_with(p));
    // Single letters are left to parameters.
    if well_formed && name.len() > 1 && !register && !reserved && !internal {
        Ok(())
    } else {
        Err(WgslError::InvalidFunctionName(name.to_string()))
    }
}

/// `f32` literal with full round-trip precision.
fn wgsl_f32(v: f64) -> Result<String, WgslError> {
    let c = v as f32;
    if !c.is_finite() || (v != 0.0 && c.abs() < f32::MIN_POSITIVE) {
        return Err(WgslError::ConstantOutOfRange(v));
    }
    Ok(format!("{:e}f", c))
}

/// Exact hexadecimal `f32` literal. WGSL allows a decimal literal to be rounded in either
/// direction, which would invalidate an outward-rounded endpoint; a hexadecimal one is exact.
fn wgsl_f32_exact(c: f32) -> String {
    let bits = c.to_bits();
    let sign = if bits >> 31 == 1 { "-" } else { "" };
    let exp = ((bits >> 23) & 0xff) as i32;
    let frac = bits & 0x7f_ffff;
    if exp == 0 {
        // Subnormal endpoints are never generated; see `wgsl_endpoints`.
        return "0.0f".to_string();
    }
    format!("{}0x1.{:06x}p{}f", sign, frac << 1, exp - 127)
}

/// `f32` bounds of a constant, rounded outward. Magnitudes above `IV_BIG` follow the convention
/// of the generated `iv_fix`: they become a finite bound on the near side and `IV_INF` on the far
/// side.
fn wgsl_endpoints(v: f64) -> (f32, f32) {
    const BIG: f64 = 1.0e18;
    let iv = const_enclosure(v);
    let up = |x: f64| -> f32 {
        if x > BIG {
            return WGSL_INF;
        }
        let c = x.max(-BIG) as f32;
        let c = if (c as f64) < x { c.next_up() } else { c };
        // Outward past the subnormal range, which a device may flush to zero.
        if c != 0.0 && c.abs() < f32::MIN_POSITIVE {
            if c > 0.0 { f32::MIN_POSITIVE } else { 0.0 }
        } else {
            c
        }
    };
    (-up(-iv.lo), up(iv.hi))
}

/// Bound used by the generated interval code to represent an unbounded side.
const WGSL_INF: f32 = 1.0e38;

/// Integer powers up to this magnitude are unrolled into multiplications.
const MAX_UNROLLED_POWER: i64 = 1024;

/// Fixed part of the interval shader.
///
/// Error model: the accuracy requirements of the WGSL specification for `f32`. Addition,
/// subtraction and multiplication are off by less than 1 ulp (either neighbour may be returned),
/// division by at most 2.5 ulp, `exp` by `3 + 2|x|` ulp, `log` by 3 ulp or 2^-21, `sin` and `cos`
/// by 2^-11 on `[-pi, pi]`, and `sqrt` is that of `1 / inverseSqrt(x)`, which excludes zero.
/// Subnormals may be
/// flushed to zero, and results are unspecified once an overflow, infinity or NaN occurs. The
/// widening constants exceed these errors by at least the rounding of the widening itself, and
/// operands are clamped so that no operation can overflow.
const WGSL_INTERVAL_PRELUDE: &str = r#"// Interval evaluation of a Cartesian Abscissa tape. Values are vec2<f32>(lower, upper) bounds.
// A bound of magnitude IV_INF means "unbounded"; finite bounds never exceed IV_BIG.
const IV_INF: f32 = 1.0e38f;
const IV_BIG: f32 = 1.0e18f;
const IV_ULP: f32 = 1.1920929e-7f;
const IV_ABS: f32 = 1.0e-15f;

fn iv_fix(v: vec2<f32>) -> vec2<f32> {
    let lo = select(min(v.x, IV_BIG), -IV_INF, v.x < -IV_BIG);
    let hi = select(max(v.y, -IV_BIG), IV_INF, v.y > IV_BIG);
    return vec2<f32>(lo, hi);
}

fn iv_all() -> vec2<f32> {
    return vec2<f32>(-IV_INF, IV_INF);
}

fn iv_widen(v: vec2<f32>, ulps: f32) -> vec2<f32> {
    let d = abs(v) * (ulps * IV_ULP) + vec2<f32>(IV_ABS, IV_ABS);
    return iv_fix(vec2<f32>(v.x - d.x, v.y + d.y));
}

fn iv_small(a: vec2<f32>) -> bool {
    return max(abs(a.x), abs(a.y)) <= IV_BIG;
}

fn iv_add(a: vec2<f32>, b: vec2<f32>) -> vec2<f32> {
    return iv_widen(a + b, 3.0f);
}

fn iv_neg(a: vec2<f32>) -> vec2<f32> {
    return vec2<f32>(-a.y, -a.x);
}

fn iv_sub(a: vec2<f32>, b: vec2<f32>) -> vec2<f32> {
    return iv_add(a, iv_neg(b));
}

fn iv_mul(a: vec2<f32>, b: vec2<f32>) -> vec2<f32> {
    let ca = clamp(a, vec2<f32>(-IV_BIG, -IV_BIG), vec2<f32>(IV_BIG, IV_BIG));
    let cb = clamp(b, vec2<f32>(-IV_BIG, -IV_BIG), vec2<f32>(IV_BIG, IV_BIG));
    let p = ca.x * cb;
    let q = ca.y * cb;
    let lo = min(min(p.x, p.y), min(q.x, q.y));
    let hi = max(max(p.x, p.y), max(q.x, q.y));
    return select(iv_all(), iv_widen(vec2<f32>(lo, hi), 3.0f), iv_small(a) && iv_small(b));
}

fn iv_abs(a: vec2<f32>) -> vec2<f32> {
    let m = abs(a);
    let crosses = (a.x <= 0.0f) && (a.y >= 0.0f);
    return vec2<f32>(select(min(m.x, m.y), 0.0f, crosses), max(m.x, m.y));
}

fn iv_sq(a: vec2<f32>) -> vec2<f32> {
    let m = iv_abs(a);
    let c = min(m, vec2<f32>(IV_BIG, IV_BIG));
    let r = iv_widen(c * c, 3.0f);
    return vec2<f32>(max(0.0f, r.x), select(r.y, IV_INF, m.y > IV_BIG));
}

fn iv_min(a: vec2<f32>, b: vec2<f32>) -> vec2<f32> {
    return min(a, b);
}

fn iv_max(a: vec2<f32>, b: vec2<f32>) -> vec2<f32> {
    return max(a, b);
}

fn iv_div(a: vec2<f32>, b: vec2<f32>) -> vec2<f32> {
    let safe = ((b.x >= 1.0e-18f) || (b.y <= -1.0e-18f)) && iv_small(a) && iv_small(b);
    let n = select(vec2<f32>(0.0f, 0.0f), a, safe);
    let d = select(vec2<f32>(1.0f, 1.0f), b, safe);
    let p = n.x / d;
    let q = n.y / d;
    let lo = min(min(p.x, p.y), min(q.x, q.y));
    let hi = max(max(p.x, p.y), max(q.x, q.y));
    return select(iv_all(), iv_widen(vec2<f32>(lo, hi), 5.0f), safe);
}

fn iv_sqrt(a: vec2<f32>) -> vec2<f32> {
    let c = clamp(a, vec2<f32>(1.0e-30f, 1.0e-30f), vec2<f32>(IV_BIG, IV_BIG));
    let s = iv_widen(sqrt(c), 10.0f);
    let lo = select(max(0.0f, s.x), 0.0f, a.x < 1.0e-30f);
    let hi = select(s.y, IV_INF, a.y > IV_BIG);
    return select(iv_all(), vec2<f32>(lo, hi), a.y >= 0.0f);
}

fn iv_exp(a: vec2<f32>) -> vec2<f32> {
    let c = clamp(a, vec2<f32>(-80.0f, -80.0f), vec2<f32>(41.0f, 41.0f));
    let e = exp(c);
    let d = e * ((vec2<f32>(6.0f, 6.0f) + 3.0f * abs(c)) * IV_ULP) + vec2<f32>(IV_ABS, IV_ABS);
    return vec2<f32>(max(0.0f, e.x - d.x), select(e.y + d.y, IV_INF, a.y > 41.0f));
}

fn iv_ln(a: vec2<f32>) -> vec2<f32> {
    let c = clamp(a, vec2<f32>(1.0e-30f, 1.0e-30f), vec2<f32>(IV_BIG, IV_BIG));
    let l = log(c);
    let d = abs(l) * (6.0f * IV_ULP) + vec2<f32>(5.2e-7f, 5.2e-7f);
    let lo = select(l.x - d.x, -IV_INF, a.x < 1.0e-30f);
    let hi = select(l.y + d.y, IV_INF, a.y > IV_BIG);
    return select(iv_all(), vec2<f32>(lo, hi), a.y > 0.0f);
}

fn iv_sin(a: vec2<f32>) -> vec2<f32> {
    let ok = (a.x >= -3.1415925f) && (a.y <= 3.1415925f);
    let s = sin(clamp(a, vec2<f32>(-3.1415925f, -3.1415925f), vec2<f32>(3.1415925f, 3.1415925f)));
    let trough = (a.x <= -1.570796f) && (a.y >= -1.570797f);
    let peak = (a.x <= 1.570797f) && (a.y >= 1.570796f);
    let lo = select(max(-1.0f, min(s.x, s.y) - 6.0e-4f), -1.0f, trough);
    let hi = select(min(1.0f, max(s.x, s.y) + 6.0e-4f), 1.0f, peak);
    return select(vec2<f32>(-1.0f, 1.0f), vec2<f32>(lo, hi), ok);
}

fn iv_cos(a: vec2<f32>) -> vec2<f32> {
    let ok = (a.x >= -3.1415925f) && (a.y <= 3.1415925f);
    let s = cos(clamp(a, vec2<f32>(-3.1415925f, -3.1415925f), vec2<f32>(3.1415925f, 3.1415925f)));
    let peak = (a.x <= 0.0f) && (a.y >= 0.0f);
    let lo = max(-1.0f, min(s.x, s.y) - 6.0e-4f);
    let hi = select(min(1.0f, max(s.x, s.y) + 6.0e-4f), 1.0f, peak);
    return select(vec2<f32>(-1.0f, 1.0f), vec2<f32>(lo, hi), ok);
}

fn iv_pow(a: vec2<f32>, b: vec2<f32>) -> vec2<f32> {
    return select(iv_all(), iv_exp(iv_mul(b, iv_ln(a))), a.x > 0.0f);
}

"#;

/// Statements computing `x^n` (`n >= 1`) by repeated squaring; `mul`/`sq` format one operation.
fn unroll_power(
    n: u64,
    ty: &str,
    mul: impl Fn(&str, &str) -> String,
    sq: impl Fn(&str) -> String,
) -> (String, String) {
    let mut body = String::new();
    let mut base = "x".to_string();
    let mut acc: Option<String> = None;
    let mut step = 0;
    let mut k = n;
    loop {
        if k & 1 == 1 {
            acc = Some(match acc {
                None => base.clone(),
                Some(a) => {
                    let name = format!("a{}", step);
                    body.push_str(&format!("    let {}: {} = {};\n", name, ty, mul(&a, &base)));
                    name
                }
            });
        }
        k >>= 1;
        if k == 0 {
            return (body, acc.expect("n >= 1"));
        }
        let name = format!("b{}", step);
        body.push_str(&format!("    let {}: {} = {};\n", name, ty, sq(&base)));
        base = name;
        step += 1;
    }
}

impl Tape {
    /// WGSL parameter names used by [`Tape::emit_wgsl`] and [`Tape::emit_wgsl_interval`], in input
    /// order. One-letter names are kept. Every other name is prefixed with `v_`, because it could
    /// coincide with a keyword, a reserved word, a builtin function or a generated register name;
    /// no word of these kinds begins with `v_`. Characters outside `[A-Za-z0-9_]` are escaped.
    pub fn wgsl_param_names(&self) -> Vec<String> {
        let mut out: Vec<String> = Vec::with_capacity(self.var_names.len());
        for name in &self.var_names {
            let mut s = String::new();
            for c in name.chars() {
                if c.is_ascii_alphanumeric() || c == '_' {
                    s.push(c);
                } else {
                    s.push_str(&format!("u{:x}_", c as u32));
                }
            }
            if !(s.len() == 1 && s.as_bytes()[0].is_ascii_alphabetic()) {
                s = format!("v_{}", s);
            }
            while out.contains(&s) {
                s = format!("{}_", s);
            }
            out.push(s);
        }
        out
    }

    /// Value of register `r` if it is a constant, or a negated one.
    fn constant_register(&self, r: u16) -> Option<f64> {
        let ins = &self.instrs[r as usize];
        match ins.op {
            1 => Some(self.consts[ins.imm_idx as usize]),
            9 => self.constant_register(ins.src_a).map(|v| -v),
            _ => None,
        }
    }

    /// Exponent of a `Pow` instruction if it is a constant integer that is unrolled.
    fn unrolled_exponent(&self, ins: &CartesianInstr) -> Option<i64> {
        let v = self.constant_register(ins.src_b)?;
        (v.fract() == 0.0 && v.abs() <= MAX_UNROLLED_POWER as f64).then_some(v as i64)
    }

    /// Registers whose value is used by an emitted statement. A constant that serves only as the
    /// exponent of an unrolled power is not emitted.
    fn wgsl_live_registers(&self) -> Vec<bool> {
        let mut live = vec![false; self.instrs.len()];
        live[self.output_reg as usize] = true;
        for i in (0..self.instrs.len()).rev() {
            if !live[i] {
                continue;
            }
            let ins = &self.instrs[i];
            if ins.op >= 2 {
                live[ins.src_a as usize] = true;
            }
            if (2..=8).contains(&ins.op) && !(ins.op == 6 && self.unrolled_exponent(ins).is_some()) {
                live[ins.src_b as usize] = true;
            }
        }
        live
    }

    fn unrolled_exponents(&self) -> Vec<i64> {
        let live = self.wgsl_live_registers();
        let mut ns: Vec<i64> = self
            .instrs
            .iter()
            .filter(|ins| ins.op == 6 && live[ins.dst as usize])
            .filter_map(|ins| self.unrolled_exponent(ins))
            .collect();
        ns.sort_unstable();
        ns.dedup();
        ns
    }

    /// WGSL source of a function `fn_name(params) -> f32` evaluating the tape in `f32`.
    ///
    /// # Panics
    ///
    /// Panics if [`Tape::try_emit_wgsl`] would return an error.
    pub fn emit_wgsl(&self, fn_name: &str) -> String {
        self.try_emit_wgsl(fn_name).unwrap_or_else(|e| panic!("{}", e))
    }

    /// As [`Tape::emit_wgsl`], returning an error for a constant outside the range of `f32` or an
    /// unusable function name.
    ///
    /// Constant integer powers are unrolled into multiplications, because the WGSL builtin `pow`
    /// is not defined for a negative base. Other powers go through a helper that takes the
    /// builtin of the absolute value and restores the sign for integer exponents. WGSL lets an
    /// implementation assume that NaN does not occur, so the NaN convention of the tape ABI cannot
    /// be enforced: where a subterm is undefined the shader value is unspecified.
    pub fn try_emit_wgsl(&self, fn_name: &str) -> Result<String, WgslError> {
        check_wgsl_fn_name(fn_name)?;
        let names = self.wgsl_param_names();
        let live = self.wgsl_live_registers();
        let mut out = String::new();

        for n in self.unrolled_exponents() {
            let (body, result) = if n == 0 {
                (String::new(), "1.0f".to_string())
            } else {
                unroll_power(n.unsigned_abs(), "f32", |a, b| format!("{} * {}", a, b), |a| format!("{} * {}", a, a))
            };
            let result = if n < 0 { format!("1.0f / {}", result) } else { result };
            out.push_str(&format!(
                "fn {}(x: f32) -> f32 {{\n{}    return {};\n}}\n\n",
                power_fn_name("tape", n),
                body,
                result
            ));
        }
        if self.instrs.iter().any(|ins| {
            ins.op == 6 && live[ins.dst as usize] && self.unrolled_exponent(ins).is_none()
        }) {
            out.push_str(
                "fn tape_pow(a: f32, b: f32) -> f32 {\n\
                 \x20   let m: f32 = select(pow(abs(a), b), select(0.0f, 1.0f, b == 0.0f), a == 0.0f && b >= 0.0f);\n\
                 \x20   let odd: bool = abs(b - 2.0f * floor(b * 0.5f)) == 1.0f;\n\
                 \x20   let nan: f32 = bitcast<f32>(bitcast<u32>(a) | 0x7fc00000u);\n\
                 \x20   let neg: f32 = select(nan, select(m, -m, odd), b == floor(b));\n\
                 \x20   return select(m, neg, a < 0.0f);\n}\n\n",
            );
        }

        let params = names.iter().map(|v| format!("{}: f32", v)).collect::<Vec<_>>().join(", ");
        out.push_str(&format!("fn {}({}) -> f32 {{\n", fn_name, params));
        for ins in self.instrs.iter().filter(|ins| live[ins.dst as usize]) {
            let (a, b) = (ins.src_a, ins.src_b);
            let rhs = match ins.op {
                0 => names[ins.imm_idx as usize].clone(),
                1 => wgsl_f32(self.consts[ins.imm_idx as usize])?,
                2 => format!("r{} + r{}", a, b),
                3 => format!("r{} - r{}", a, b),
                4 => format!("r{} * r{}", a, b),
                5 => format!("r{} / r{}", a, b),
                6 => match self.unrolled_exponent(ins) {
                    Some(n) => format!("{}(r{})", power_fn_name("tape", n), a),
                    None => format!("tape_pow(r{}, r{})", a, b),
                },
                7 => format!("min(r{}, r{})", a, b),
                8 => format!("max(r{}, r{})", a, b),
                9 => format!("-r{}", a),
                10 => format!("sin(r{})", a),
                11 => format!("cos(r{})", a),
                12 => format!("exp(r{})", a),
                13 => format!("log(r{})", a),
                14 => format!("sqrt(r{})", a),
                15 => format!("abs(r{})", a),
                16 => format!("r{} * r{}", a, a),
                _ => "0.0f".to_string(),
            };
            out.push_str(&format!("    let r{}: f32 = {};\n", ins.dst, rhs));
        }
        out.push_str(&format!("    return r{};\n}}\n", self.output_reg));
        Ok(out)
    }

    /// WGSL source of a branch-free function `fn_name(params) -> vec2<f32>` that encloses the
    /// tape on a box, in `f32` arithmetic.
    ///
    /// # Panics
    ///
    /// Panics if [`Tape::try_emit_wgsl_interval`] would return an error.
    pub fn emit_wgsl_interval(&self, fn_name: &str) -> String {
        self.try_emit_wgsl_interval(fn_name).unwrap_or_else(|e| panic!("{}", e))
    }

    /// As [`Tape::emit_wgsl_interval`], returning an error for an unusable function name.
    ///
    /// Each parameter holds `(lower, upper)` bounds of one input; rounding an `f64` box outward to
    /// `f32` is the responsibility of the caller. The result encloses the function at every point
    /// of the box where it is defined, provided the device meets the accuracy requirements of the
    /// WGSL specification listed at `WGSL_INTERVAL_PRELUDE`. This is a statement about the
    /// generated source under that error model; no device is certified by it.
    pub fn try_emit_wgsl_interval(&self, fn_name: &str) -> Result<String, WgslError> {
        check_wgsl_fn_name(fn_name)?;
        let names = self.wgsl_param_names();
        let live = self.wgsl_live_registers();
        let mut out = String::from(WGSL_INTERVAL_PRELUDE);

        for n in self.unrolled_exponents() {
            let ty = "vec2<f32>";
            let body = if n == 0 {
                "    return vec2<f32>(1.0f, 1.0f);\n".to_string()
            } else {
                let mul = |a: &str, b: &str| format!("iv_mul({}, {})", a, b);
                let (chain, result) =
                    unroll_power(n.unsigned_abs(), ty, mul, |a| format!("iv_sq({})", a));
                let chain_name = format!("{}_chain", power_fn_name("iv", n));
                out.push_str(&format!(
                    "fn {}(x: {ty}) -> {ty} {{\n{}    return {};\n}}\n\n",
                    chain_name, chain, result
                ));
                // Even powers are monotone in |x|, odd ones in x: bound each end separately so
                // that the repeated factor causes no overestimation.
                let arg = if n % 2 == 0 { "iv_abs(x)" } else { "x" };
                let p = format!(
                    "    let m: {ty} = {arg};\n    let l: {ty} = {c}(vec2<f32>(m.x, m.x));\n    \
                     let h: {ty} = {c}(vec2<f32>(m.y, m.y));\n    let p: {ty} = vec2<f32>({lo}, h.y);\n",
                    c = chain_name,
                    lo = if n % 2 == 0 { "max(0.0f, l.x)" } else { "l.x" },
                );
                let ret = if n < 0 { "iv_div(vec2<f32>(1.0f, 1.0f), p)" } else { "p" };
                format!("{}    return {};\n", p, ret)
            };
            out.push_str(&format!("fn {}(x: {ty}) -> {ty} {{\n{}}}\n\n", power_fn_name("iv", n), body));
        }

        let params = names.iter().map(|v| format!("{}: vec2<f32>", v)).collect::<Vec<_>>().join(", ");
        out.push_str(&format!("fn {}({}) -> vec2<f32> {{\n", fn_name, params));
        for ins in self.instrs.iter().filter(|ins| live[ins.dst as usize]) {
            let (a, b) = (ins.src_a, ins.src_b);
            let rhs = match ins.op {
                0 => format!("iv_fix({})", names[ins.imm_idx as usize]),
                1 => {
                    let (lo, hi) = wgsl_endpoints(self.consts[ins.imm_idx as usize]);
                    format!("vec2<f32>({}, {})", wgsl_f32_exact(lo), wgsl_f32_exact(hi))
                }
                2 => format!("iv_add(r{}, r{})", a, b),
                3 => format!("iv_sub(r{}, r{})", a, b),
                4 => format!("iv_mul(r{}, r{})", a, b),
                5 => format!("iv_div(r{}, r{})", a, b),
                6 => match self.unrolled_exponent(ins) {
                    Some(n) => format!("{}(r{})", power_fn_name("iv", n), a),
                    None => format!("iv_pow(r{}, r{})", a, b),
                },
                7 => format!("iv_min(r{}, r{})", a, b),
                8 => format!("iv_max(r{}, r{})", a, b),
                9 => format!("iv_neg(r{})", a),
                10 => format!("iv_sin(r{})", a),
                11 => format!("iv_cos(r{})", a),
                12 => format!("iv_exp(r{})", a),
                13 => format!("iv_ln(r{})", a),
                14 => format!("iv_sqrt(r{})", a),
                15 => format!("iv_abs(r{})", a),
                16 => format!("iv_sq(r{})", a),
                _ => "iv_all()".to_string(),
            };
            out.push_str(&format!("    let r{}: vec2<f32> = {};\n", ins.dst, rhs));
        }
        out.push_str(&format!("    return r{};\n}}\n", self.output_reg));
        Ok(out)
    }
}

/// Name of the helper computing the `n`-th power, e.g. `tape_powi_3` or `iv_powi_m2`.
fn power_fn_name(prefix: &str, n: i64) -> String {
    let sign = if n < 0 { "m" } else { "" };
    format!("{}_powi_{}{}", prefix, sign, n.unsigned_abs())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::parser::parse_expr;

    #[test]
    fn wgsl_interval_codegen_is_branch_free_and_well_formed() {
        // Exercises Add, Sub, Mul, Neg, Square, Abs, Min, Max. Numerical correctness of the
        // emitted source is tested by interpreting it in `ordinate/tests/wgsl.rs`.
        let x = Expr::var("x");
        let y = Expr::var("y");
        let csg_box = Expr::binary(
            BinOp::Max,
            Expr::sub(Expr::unary(UnaryOp::Abs, x.clone()), Expr::num(1.0)),
            Expr::sub(Expr::unary(UnaryOp::Abs, y.clone()), Expr::num(1.0)),
        );
        let circle = Expr::sub(
            Expr::add(Expr::sq(x.clone()), Expr::sq(y.clone())),
            Expr::num(2.0),
        );
        let cross = Expr::neg(Expr::mul(x, y));
        let expr = Expr::binary(BinOp::Min, csg_box, Expr::add(circle, cross));

        let tape = Tape::compile(&expr, &["x", "y"]);
        let wgsl = tape.emit_wgsl_interval("eval_scene_iv");

        assert!(!wgsl.contains("if "), "WGSL interval codegen must be branch-free");
        assert!(!wgsl.contains("else"), "WGSL interval codegen must be branch-free");

        let opens = wgsl.chars().filter(|&c| c == '{').count();
        let closes = wgsl.chars().filter(|&c| c == '}').count();
        assert_eq!(opens, closes);
        let kernel = wgsl
            .split("fn eval_scene_iv(x: vec2<f32>, y: vec2<f32>) -> vec2<f32>")
            .nth(1)
            .expect("missing eval_scene_iv definition");
        for op_fn in ["iv_add(", "iv_sub(", "iv_mul(", "iv_neg(", "iv_sq(", "iv_abs(", "iv_min(", "iv_max("] {
            assert!(kernel.contains(op_fn), "missing WGSL interval call: {}", op_fn);
        }
        assert!(kernel.contains(&format!("return r{};", tape.output_reg)));
        for r in 0..tape.num_regs {
            assert!(
                kernel.contains(&format!("let r{}: vec2<f32> =", r)),
                "missing SSA definition for r{}",
                r
            );
        }
    }

    #[test]
    fn wgsl_names_and_constants_are_checked() {
        let vars = ["x", "r0", "fn", "target", "sin", "\u{3b8}", "v_r0"];
        let sum = vars.iter().skip(1).fold(Expr::var("x"), |acc, v| Expr::add(acc, Expr::var(*v)));
        let tape = Tape::compile(&sum, &vars);
        let names = tape.wgsl_param_names();
        assert_eq!(names, ["x", "v_r0", "v_fn", "v_target", "v_sin", "v_u3b8_", "v_v_r0"]);

        let tape = Tape::compile(&Expr::var("x"), &["x"]);
        for bad in ["target", "fn", "r12", "x", "", "9a", "iv_add", "a-b"] {
            assert!(tape.try_emit_wgsl(bad).is_err(), "{:?} accepted as function name", bad);
        }
        for (src, want) in [("x + 1e-9", "1e-9f"), ("x + 0.000012345678", "1.2345678e-5f")] {
            let t = Tape::compile(&parse_expr(src).unwrap(), &["x"]);
            assert!(t.emit_wgsl("field").contains(want), "{}", t.emit_wgsl("field"));
        }
        for src in ["x + 1e39", "x + 1e-50"] {
            let t = Tape::compile(&parse_expr(src).unwrap(), &["x"]);
            assert!(matches!(t.try_emit_wgsl("field"), Err(WgslError::ConstantOutOfRange(_))));
            assert!(t.try_emit_wgsl_interval("field").is_ok());
        }
    }

    #[test]
    fn interval_regressions_from_audit() {
        let iv = |src: &str, lo: f64, hi: f64| {
            Tape::compile(&parse_expr(src).unwrap(), &["x"]).eval_interval(&[Interval::new(lo, hi)]).0
        };
        // Exact root x = 0.5 of a cancelling sum; round-to-nearest endpoints gave [-0.5, -0.5].
        assert!(iv("x + 1e16 - 1e16 - 0.5", 0.25, 0.75).contains_zero());
        // x^2 + sqrt(2)^2 - 2 and x^2 + 0.1 + 0.2 - 0.3 vanish at 0.
        assert!(iv("x^2 + sqrt(2) * sqrt(2) - 2", -1.0, 1.0).contains_zero());
        assert!(iv("x^2 + 0.1 + 0.2 - 0.3", -1.0, 1.0).contains_zero());
        // cos(10^15) = -0.51319... (large arguments are not reduced; [-1, 1] is returned).
        assert!(iv("cos(x)", 1e15, 1e15).contains(-0.513_191_376_7));
        // 0 * (1/x) is 0 wherever it is defined.
        assert!(iv("min(0 * (1 / x), 1)", -1.0, 1.0).contains_zero());
        // An exponent beyond the i32 range: (1 + 1e-10)^(1e10) = 2.71828...
        let e = iv("x^10000000000", 1.0 + 1e-10, 1.0 + 1e-10);
        assert!(e.lo <= 2.718_282_053_1 && e.hi >= 2.718_282_053_1 && e.width() < 1e-4, "{:?}", e);
        // Odd powers keep their sign, even negative powers are positive.
        assert!(!iv("x^3", -1.0, 2.0).contains(-1.5));
        assert!(iv("x^-2", -1.0, 2.0).strictly_positive());
    }

    #[test]
    fn min_max_propagate_nan_in_every_evaluator() {
        // Each expression has one undefined operand at x = -1; the ABI value is NaN in both orders.
        for src in ["min(sqrt(x), 1)", "min(1, sqrt(x))", "max(ln(x), 2)", "max(2, ln(x))", "min(sqrt(x), 2.4)"] {
            let tape = Tape::compile(&parse_expr(src).unwrap(), &["x"]);
            assert!(tape.eval_scalar(&[-1.0]).is_nan(), "scalar {}", src);
            let d = tape.eval_dual(&[-1.0], 0);
            assert!(d.val.is_nan() && d.der.is_nan(), "dual {}", src);
            for boxx in [Interval::new(-1.08, -0.9), Interval::new(-1.0, 1.0)] {
                for trace in [tape.eval_interval(&[boxx]).1, tape.eval_hybrid(&[boxx]).trace] {
                    let sub = tape.specialize_for_trace(&trace);
                    assert!(sub.eval_scalar(&[-1.0]).is_nan(), "specialised {}", src);
                }
            }
        }
        // Ties go to the left operand, for the value and for the derivative.
        let tape = Tape::compile(&parse_expr("min(x, 2 * x)").unwrap(), &["x"]);
        assert_eq!(tape.eval_dual(&[0.0], 0).der, 1.0);
        let tape = Tape::compile(&parse_expr("max(2 * x, x)").unwrap(), &["x"]);
        assert_eq!(tape.eval_dual(&[0.0], 0).der, 2.0);
    }

    #[test]
    fn derivatives_with_respect_to_another_variable_are_finite_at_zero() {
        // Partial derivative with respect to p at x = 0, where d/dx is infinite or 0 * inf.
        for (src, p, want) in [
            ("p * sqrt(x)", 2.0, 0.0),
            ("p * x^0.5", 2.0, 0.0),
            ("x^p", 1.5, 0.0),
            ("p * x^0", 2.0, 1.0),
        ] {
            let tape = Tape::compile(&parse_expr(src).unwrap(), &["x", "p"]);
            assert_eq!(tape.eval_dual(&[0.0, p], 1).der, want, "{}", src);
        }
        let der = |src: &str, x: f64| Tape::compile(&parse_expr(src).unwrap(), &["x"]).eval_dual(&[x], 0).der;
        assert_eq!(der("x^0", 0.0), 0.0);
        assert_eq!(der("sqrt(x)", 0.0), f64::INFINITY);
        assert!(der("(0 * x - 1)^0.5", 1.0).is_nan());
    }

    /// Balanced sum of `k * x` for `k` in `lo..hi`.
    fn balanced_sum(lo: i64, hi: i64) -> Expr {
        if hi - lo == 1 {
            Expr::mul(Expr::int(lo), Expr::var("x"))
        } else {
            let mid = lo + (hi - lo) / 2;
            Expr::add(balanced_sum(lo, mid), balanced_sum(mid, hi))
        }
    }

    #[test]
    fn register_overflow_is_reported() {
        // The sum of k * x for k = 1..=n uses n constants, n products, n - 1 sums and one input,
        // that is 3n registers. The 16-bit limit of 65536 falls between n = 21845 and n = 21846.
        let n = 21_845i64;
        let tape = Tape::try_compile(&balanced_sum(1, n + 1), &["x"]).unwrap();
        assert_eq!(tape.num_regs as usize, 3 * n as usize);
        assert_eq!(tape.eval_scalar(&[1.0]), (n * (n + 1) / 2) as f64);
        for n in [n + 1, 30_000] {
            assert_eq!(
                Tape::try_compile(&balanced_sum(1, n + 1), &["x"]).unwrap_err(),
                TapeError::TooManyRegisters { limit: MAX_TAPE_REGISTERS }
            );
        }
        assert_eq!(
            Tape::try_compile(&Expr::var("t"), &["x"]).unwrap_err(),
            TapeError::UnboundVariable("t".to_string())
        );
    }

    #[test]
    fn specialisation_handles_a_full_register_file() {
        // 65536 registers: the register count itself does not fit in 16 bits.
        let sum = balanced_sum(1, 21_845); // 3 * 21844 = 65532 registers
        let expr = Expr::binary(BinOp::Min, Expr::sq(Expr::var("x")), Expr::add(sum, Expr::int(1_000_000)));
        // plus x^2, the constant, one addition and the min: 65536.
        let tape = Tape::try_compile(&expr, &["x"]).unwrap();
        assert_eq!(tape.num_regs, 65_536);
        let (_, trace) = tape.eval_interval(&[Interval::new(0.0, 1.0)]);
        let sub = tape.specialize_for_trace(&trace);
        assert_eq!(sub.instrs.len(), 2);
        assert_eq!(sub.eval_scalar(&[0.5]), 0.25);
    }
}
