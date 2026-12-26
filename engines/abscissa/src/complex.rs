//! Holomorphic Complex Analysis Engine for Axis 1 (`Abscissa`).
//!
//! Two layers with different guarantees:
//!
//! * **Floating point.** `Complex64` arithmetic, holomorphic dual numbers (`ComplexDual`), complex
//!   tape evaluation (`eval_complex`, `eval_complex_dual`), a finite-difference Cauchy-Riemann
//!   check, and a trapezoidal approximation of the winding integral
//!   `(1 / 2πi) ∮ f'(z)/f(z) dz`. These are numerical and prove nothing.
//! * **Enclosures.** [`ComplexInterval`] rectangles with outward rounding, and [`classify_region`],
//!   which decides on a rectangle whether the function is holomorphic, has a pole, or meets a
//!   branch cut. Its answers other than `Unresolved` are proved, under the assumptions on the
//!   floating-point environment stated in [`crate::tape`]. Zeros and poles are counted by the
//!   argument principle with an enclosure of the function on every piece of the boundary.

use std::f64::consts::{PI, TAU};
use std::ops::{Add, Div, Mul, Neg, Sub};

use crate::tape::{Interval, Tape, const_enclosure, libm_down, libm_up};

/// Double-precision complex number `re + i * im`.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Complex64 {
    pub re: f64,
    pub im: f64,
}

impl Complex64 {
    #[inline]
    pub const fn new(re: f64, im: f64) -> Self {
        Self { re, im }
    }

    #[inline]
    pub const fn from_real(re: f64) -> Self {
        Self { re, im: 0.0 }
    }

    #[inline]
    pub const fn zero() -> Self {
        Self { re: 0.0, im: 0.0 }
    }

    #[inline]
    pub const fn one() -> Self {
        Self { re: 1.0, im: 0.0 }
    }

    #[inline]
    pub const fn i() -> Self {
        Self { re: 0.0, im: 1.0 }
    }

    #[inline]
    pub fn is_finite(self) -> bool {
        self.re.is_finite() && self.im.is_finite()
    }

    #[inline]
    pub fn is_nan(self) -> bool {
        self.re.is_nan() || self.im.is_nan()
    }

    #[inline]
    pub fn conj(self) -> Self {
        Self::new(self.re, -self.im)
    }

    #[inline]
    pub fn norm_sq(self) -> f64 {
        self.re * self.re + self.im * self.im
    }

    #[inline]
    pub fn abs(self) -> f64 {
        self.re.hypot(self.im)
    }

    #[inline]
    pub fn arg(self) -> f64 {
        self.im.atan2(self.re)
    }

    #[inline]
    pub fn sq(self) -> Self {
        Self::new(
            self.re * self.re - self.im * self.im,
            2.0 * self.re * self.im,
        )
    }

    /// Complex exponential `exp(x + i y) = e^x (cos y + i sin y)`.
    #[inline]
    pub fn exp(self) -> Self {
        let er = self.re.exp();
        let (s, c) = self.im.sin_cos();
        Self::new(er * c, er * s)
    }

    /// Principal complex logarithm `ln|z| + i arg(z)`.
    #[inline]
    pub fn ln(self) -> Self {
        Self::new(self.abs().ln(), self.arg())
    }

    /// Principal complex square root with stable branch handling across the negative real axis.
    #[inline]
    pub fn sqrt(self) -> Self {
        let r = self.abs();
        if r == 0.0 {
            return Self::zero();
        }
        if self.re >= 0.0 {
            let u = (0.5 * (r + self.re)).sqrt();
            Self::new(u, self.im / (2.0 * u))
        } else {
            let v_mag = (0.5 * (r - self.re)).sqrt();
            let v = if self.im < 0.0 { -v_mag } else { v_mag };
            Self::new(self.im / (2.0 * v), v)
        }
    }

    /// Complex sine `sin(x) cosh(y) + i cos(x) sinh(y)`.
    #[inline]
    pub fn sin(self) -> Self {
        let (sx, cx) = self.re.sin_cos();
        Self::new(sx * self.im.cosh(), cx * self.im.sinh())
    }

    /// Complex cosine `cos(x) cosh(y) - i sin(x) sinh(y)`.
    #[inline]
    pub fn cos(self) -> Self {
        let (sx, cx) = self.re.sin_cos();
        Self::new(cx * self.im.cosh(), -sx * self.im.sinh())
    }

    /// Exact integer exponentiation via binary squaring.
    pub fn powi(self, n: i32) -> Self {
        if n == 0 {
            return Self::one();
        }
        let neg = n < 0;
        let mut exp = (n as i64).unsigned_abs();
        let mut base = self;
        let mut acc = Self::one();
        while exp > 0 {
            if (exp & 1) == 1 {
                acc = acc * base;
            }
            base = base.sq();
            exp >>= 1;
        }
        if neg {
            Self::one() / acc
        } else {
            acc
        }
    }

    /// Complex power `self^exp`, using exact integer squaring when `exp` is a real integer.
    pub fn pow(self, exp: Self) -> Self {
        if exp.im == 0.0 && exp.re.is_finite() && exp.re.fract() == 0.0 && exp.re.abs() <= 1024.0 {
            return self.powi(exp.re as i32);
        }
        if self.re == 0.0 && self.im == 0.0 {
            if exp.im == 0.0 && exp.re > 0.0 {
                return Self::zero();
            }
            return Self::new(f64::NAN, f64::NAN);
        }
        (self.ln() * exp).exp()
    }
}

impl Add for Complex64 {
    type Output = Self;
    #[inline]
    fn add(self, rhs: Self) -> Self {
        Self::new(self.re + rhs.re, self.im + rhs.im)
    }
}

impl Sub for Complex64 {
    type Output = Self;
    #[inline]
    fn sub(self, rhs: Self) -> Self {
        Self::new(self.re - rhs.re, self.im - rhs.im)
    }
}

impl Mul for Complex64 {
    type Output = Self;
    #[inline]
    fn mul(self, rhs: Self) -> Self {
        Self::new(
            self.re * rhs.re - self.im * rhs.im,
            self.re * rhs.im + self.im * rhs.re,
        )
    }
}

impl Div for Complex64 {
    type Output = Self;
    #[inline]
    fn div(self, rhs: Self) -> Self {
        // Smith's numerically stable complex division avoiding intermediate overflow.
        if rhs.re.abs() >= rhs.im.abs() {
            let r = rhs.im / rhs.re;
            let denom = rhs.re + rhs.im * r;
            Self::new((self.re + self.im * r) / denom, (self.im - self.re * r) / denom)
        } else {
            let r = rhs.re / rhs.im;
            let denom = rhs.im + rhs.re * r;
            Self::new((self.re * r + self.im) / denom, (self.im * r - self.re) / denom)
        }
    }
}

impl Neg for Complex64 {
    type Output = Self;
    #[inline]
    fn neg(self) -> Self {
        Self::new(-self.re, -self.im)
    }
}

/// Forward-mode holomorphic dual number `(f(z), f'(z))`.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ComplexDual {
    pub val: Complex64,
    pub der: Complex64,
}

impl ComplexDual {
    #[inline]
    pub const fn constant(val: Complex64) -> Self {
        Self {
            val,
            der: Complex64::zero(),
        }
    }

    #[inline]
    pub const fn variable(val: Complex64) -> Self {
        Self {
            val,
            der: Complex64::one(),
        }
    }
}

impl Tape {
    /// Evaluate a compiled SSA tape over complex inputs `Complex64`.
    pub fn eval_complex(&self, inputs: &[Complex64]) -> Complex64 {
        let mut regs = vec![Complex64::zero(); self.num_regs as usize];
        for ins in &self.instrs {
            let a = regs[ins.src_a as usize];
            let b = regs[ins.src_b as usize];
            regs[ins.dst as usize] = match ins.op {
                0 => inputs[ins.imm_idx as usize],
                1 => Complex64::from_real(self.consts[ins.imm_idx as usize]),
                2 => a + b,
                3 => a - b,
                4 => a * b,
                5 => a / b,
                6 => a.pow(b),
                // NaN propagates and ties go to the left operand, as in `ffi_abi`.
                7 | 8 if a.is_nan() || b.is_nan() => Complex64::new(f64::NAN, f64::NAN),
                7 => if a.re <= b.re { a } else { b },
                8 => if a.re >= b.re { a } else { b },
                9 => -a,
                10 => a.sin(),
                11 => a.cos(),
                12 => a.exp(),
                13 => a.ln(),
                14 => a.sqrt(),
                15 => Complex64::from_real(a.abs()),
                16 => a.sq(),
                _ => Complex64::new(f64::NAN, f64::NAN),
            };
        }
        regs[self.output_reg as usize]
    }

    /// Evaluate `(f(z), ∂f/∂z_{deriv_idx})` via exact forward-mode complex dual numbers.
    pub fn eval_complex_dual(&self, inputs: &[Complex64], deriv_idx: usize) -> ComplexDual {
        let mut regs = vec![ComplexDual::constant(Complex64::zero()); self.num_regs as usize];
        let two = Complex64::from_real(2.0);
        for ins in &self.instrs {
            let a = regs[ins.src_a as usize];
            let b = regs[ins.src_b as usize];
            regs[ins.dst as usize] = match ins.op {
                0 => {
                    let i = ins.imm_idx as usize;
                    if i == deriv_idx {
                        ComplexDual::variable(inputs[i])
                    } else {
                        ComplexDual::constant(inputs[i])
                    }
                }
                1 => ComplexDual::constant(Complex64::from_real(self.consts[ins.imm_idx as usize])),
                2 => ComplexDual {
                    val: a.val + b.val,
                    der: a.der + b.der,
                },
                3 => ComplexDual {
                    val: a.val - b.val,
                    der: a.der - b.der,
                },
                4 => ComplexDual {
                    val: a.val * b.val,
                    der: a.der * b.val + a.val * b.der,
                },
                5 => ComplexDual {
                    val: a.val / b.val,
                    der: (a.der * b.val - a.val * b.der) / b.val.sq(),
                },
                6 => {
                    let v = a.val.pow(b.val);
                    let d = if b.der == Complex64::zero() {
                        if b.val == Complex64::zero() {
                            Complex64::zero()
                        } else if b.val == Complex64::one() {
                            a.der
                        } else {
                            b.val * a.val.pow(b.val - Complex64::one()) * a.der
                        }
                    } else {
                        v * (b.der * a.val.ln() + b.val * a.der / a.val)
                    };
                    ComplexDual { val: v, der: d }
                }
                7 | 8 if a.val.is_nan() || b.val.is_nan() => {
                    let nan = Complex64::new(f64::NAN, f64::NAN);
                    ComplexDual { val: nan, der: nan }
                }
                7 => if a.val.re <= b.val.re { a } else { b },
                8 => if a.val.re >= b.val.re { a } else { b },
                9 => ComplexDual {
                    val: -a.val,
                    der: -a.der,
                },
                10 => ComplexDual {
                    val: a.val.sin(),
                    der: a.val.cos() * a.der,
                },
                11 => ComplexDual {
                    val: a.val.cos(),
                    der: (-a.val.sin()) * a.der,
                },
                12 => {
                    let e = a.val.exp();
                    ComplexDual {
                        val: e,
                        der: e * a.der,
                    }
                }
                13 => ComplexDual {
                    val: a.val.ln(),
                    der: a.der / a.val,
                },
                14 => {
                    let s = a.val.sqrt();
                    ComplexDual {
                        val: s,
                        der: a.der / (two * s),
                    }
                }
                15 => ComplexDual {
                    val: Complex64::from_real(a.val.abs()),
                    der: Complex64::zero(),
                },
                16 => ComplexDual {
                    val: a.val.sq(),
                    der: two * a.val * a.der,
                },
                _ => ComplexDual::constant(Complex64::new(f64::NAN, f64::NAN)),
            };
        }
        regs[self.output_reg as usize]
    }
}

/// Result of a numerical Cauchy-Riemann holomorphicity test at `z = x + i y`.
#[derive(Debug, Clone, Copy)]
pub struct CauchyRiemannReport {
    pub du_dx: f64,
    pub dv_dy: f64,
    pub du_dy: f64,
    pub dv_dx: f64,
    /// `max(|∂u/∂x - ∂v/∂y|, |∂u/∂y + ∂v/∂x|)`.
    pub residual: f64,
    /// Exact derivative returned by `Tape::eval_complex_dual`.
    pub analytic_der: Complex64,
    /// Central-difference derivative along the real axis `(∂u/∂x, ∂v/∂x)`.
    pub fd_der: Complex64,
    pub is_holomorphic: bool,
}

/// Numerically test the Cauchy-Riemann equations `∂u/∂x = ∂v/∂y` and `∂u/∂y = -∂v/∂x`
/// at `z` using central finite differences of step `h`, cross-checked against `eval_complex_dual`.
pub fn check_cauchy_riemann(
    tape: &Tape,
    z: Complex64,
    h: f64,
    tol: f64,
) -> CauchyRiemannReport {
    let f_xp = tape.eval_complex(&[Complex64::new(z.re + h, z.im)]);
    let f_xm = tape.eval_complex(&[Complex64::new(z.re - h, z.im)]);
    let f_yp = tape.eval_complex(&[Complex64::new(z.re, z.im + h)]);
    let f_ym = tape.eval_complex(&[Complex64::new(z.re, z.im - h)]);

    let inv_2h = 0.5 / h;
    let du_dx = (f_xp.re - f_xm.re) * inv_2h;
    let dv_dx = (f_xp.im - f_xm.im) * inv_2h;
    let du_dy = (f_yp.re - f_ym.re) * inv_2h;
    let dv_dy = (f_yp.im - f_ym.im) * inv_2h;

    let residual = (du_dx - dv_dy).abs().max((du_dy + dv_dx).abs());
    let analytic_der = tape.eval_complex_dual(&[z], 0).der;
    let fd_der = Complex64::new(du_dx, dv_dx);
    let der_err = (analytic_der - fd_der).abs();

    let is_holomorphic = residual.is_finite()
        && der_err.is_finite()
        && residual <= tol * (1.0 + analytic_der.abs())
        && der_err <= tol * (1.0 + analytic_der.abs());

    CauchyRiemannReport {
        du_dx,
        dv_dy,
        du_dy,
        dv_dx,
        residual,
        analytic_der,
        fd_der,
        is_holomorphic,
    }
}

/// Numerical zero-minus-pole count of a disk by the argument principle.
///
/// Approximates `N - P = (1 / 2πi) ∮_{|z - center| = radius} (f'(z) / f(z)) dz`
/// by the periodic trapezoidal rule on the circle of given `center` and `radius`, with derivatives
/// from `ComplexDual`. The result is unreliable if a zero or pole lies close to the circle or if
/// `samples` is too small; [`classify_region`] gives a proved count on a rectangle.
pub fn winding_number_zeros_minus_poles(
    tape: &Tape,
    center: Complex64,
    radius: f64,
    samples: usize,
) -> f64 {
    let n = samples.max(16);
    // Small fixed angular offset avoids landing directly on real/imaginary axis roots.
    let phase_offset = 0.123_456_789f64;
    let mut sum_re = 0.0;
    for k in 0..n {
        let theta = phase_offset + TAU * (k as f64) / (n as f64);
        let (s, c) = theta.sin_cos();
        let offset = Complex64::new(radius * c, radius * s);
        let z = center + offset;
        let d = tape.eval_complex_dual(&[z], 0);
        if d.val.norm_sq() == 0.0 || !d.val.is_finite() || !d.der.is_finite() {
            return f64::NAN;
        }
        // (1 / (2πi)) * (f'/f) * (i * offset * dθ) = (1 / (2π)) * (f'/f) * offset * (2π / n)
        let integrand = (d.der / d.val) * offset;
        sum_re += integrand.re;
    }
    sum_re / (n as f64)
}

// ---------------------------------------------------------------------------------------------
// Rectangles
// ---------------------------------------------------------------------------------------------

/// Closed axis-parallel rectangle `re + i im` with outward-rounded arithmetic. Each operation
/// contains the results for all pairs of points at which it is defined; multivalued functions take
/// their principal value, with `arg` in `(-π, π]`.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ComplexInterval {
    pub re: Interval,
    pub im: Interval,
}

/// Enclosure of `cosh` at a point `y >= 0`.
fn cosh_at(y: f64) -> Interval {
    let e = Interval::point(y).exp();
    e.add(e.recip()).mul(Interval::point(0.5)).max(Interval::point(1.0))
}

/// Enclosure of `sinh` at a point `y >= 0`.
fn sinh_at(y: f64) -> Interval {
    let p = Interval::point(y);
    if y < 0.125 {
        // sinh y = y + c y^3 / 6 with 1 <= c <= 1.01 on this range.
        let cubic = p.mul(p.sq()).div(Interval::point(6.0));
        p.add(cubic.mul(Interval::new(1.0, 1.01)))
    } else {
        let e = p.exp();
        e.sub(e.recip()).mul(Interval::point(0.5))
    }
}

fn cosh_iv(y: Interval) -> Interval {
    let a = y.abs();
    Interval::new(cosh_at(a.lo).lo, cosh_at(a.hi).hi)
}

fn sinh_iv(y: Interval) -> Interval {
    let up = |v: f64| if v >= 0.0 { sinh_at(v).hi } else { -sinh_at(-v).lo };
    Interval::new(-up(-y.lo), up(y.hi))
}

/// `[-π, π]`, rounded outward.
fn full_turn() -> Interval {
    Interval::new(-PI.next_up(), PI.next_up())
}

impl ComplexInterval {
    pub fn new(re: Interval, im: Interval) -> Self {
        Self { re, im }
    }

    pub fn point(z: Complex64) -> Self {
        Self::new(Interval::point(z.re), Interval::point(z.im))
    }

    pub fn from_real(re: Interval) -> Self {
        Self::new(re, Interval::point(0.0))
    }

    pub fn one() -> Self {
        Self::from_real(Interval::point(1.0))
    }

    pub fn entire() -> Self {
        Self::new(Interval::entire(), Interval::entire())
    }

    pub fn contains(self, z: Complex64) -> bool {
        self.re.contains(z.re) && self.im.contains(z.im)
    }

    pub fn contains_zero(self) -> bool {
        self.re.contains_zero() && self.im.contains_zero()
    }

    pub fn is_bounded(self) -> bool {
        self.re.is_bounded() && self.im.is_bounded()
    }

    /// `false` only if the rectangle is disjoint from the cut `(-∞, 0]` of the principal logarithm.
    pub fn meets_cut(self) -> bool {
        self.re.lo <= 0.0 && self.im.contains_zero()
    }

    pub fn intersect(self, o: Self) -> Self {
        Self::new(self.re.intersect(o.re), self.im.intersect(o.im))
    }

    pub fn add(self, o: Self) -> Self {
        Self::new(self.re.add(o.re), self.im.add(o.im))
    }

    pub fn sub(self, o: Self) -> Self {
        Self::new(self.re.sub(o.re), self.im.sub(o.im))
    }

    pub fn neg(self) -> Self {
        Self::new(self.re.neg(), self.im.neg())
    }

    pub fn mul(self, o: Self) -> Self {
        Self::new(
            self.re.mul(o.re).sub(self.im.mul(o.im)),
            self.re.mul(o.im).add(self.im.mul(o.re)),
        )
    }

    pub fn sq(self) -> Self {
        Self::new(
            self.re.sq().sub(self.im.sq()),
            self.re.mul(self.im).mul(Interval::point(2.0)),
        )
    }

    pub fn norm_sq(self) -> Interval {
        self.re.sq().add(self.im.sq())
    }

    /// Range of the modulus.
    pub fn abs(self) -> Interval {
        self.norm_sq().max(Interval::point(0.0)).sqrt()
    }

    /// Reciprocal; the whole plane if zero is not excluded.
    pub fn recip(self) -> Self {
        let n = self.norm_sq();
        if self.contains_zero() || n.lo <= 0.0 {
            return Self::entire();
        }
        // Both components are at most 1 / |z| in magnitude.
        let r = Interval::point(1.0).div(n).sqrt().hi;
        let cap = Interval::new(-r, r);
        Self::new(self.re.div(n), self.im.neg().div(n)).intersect(Self::new(cap, cap))
    }

    pub fn div(self, o: Self) -> Self {
        if o == Self::one() { self } else { self.mul(o.recip()) }
    }

    pub fn exp(self) -> Self {
        let m = self.re.exp();
        Self::new(m.mul(self.im.cos()), m.mul(self.im.sin()))
    }

    pub fn sin(self) -> Self {
        Self::new(
            self.re.sin().mul(cosh_iv(self.im)),
            self.re.cos().mul(sinh_iv(self.im)),
        )
    }

    pub fn cos(self) -> Self {
        Self::new(
            self.re.cos().mul(cosh_iv(self.im)),
            self.re.sin().mul(sinh_iv(self.im)).neg(),
        )
    }

    /// Range of the principal argument. If the rectangle contains zero or has points on both sides
    /// of the negative real axis (points on the axis count as above it), this is `[-π, π]`.
    pub fn arg(self) -> Interval {
        let across = self.re.lo < 0.0 && self.im.lo < 0.0 && self.im.hi >= 0.0;
        if self.contains_zero() || across || !self.is_bounded() {
            return full_turn();
        }
        // Away from zero and the cut the argument is harmonic, hence extremal on the boundary, and
        // it is monotone along each edge: its range is spanned by the corners. Adding +0.0 clears
        // the sign of a negative zero, which `atan2` would interpret as "below the axis".
        let mut lo = f64::INFINITY;
        let mut hi = f64::NEG_INFINITY;
        for x in [self.re.lo, self.re.hi] {
            for y in [self.im.lo, self.im.hi] {
                let t = (y + 0.0).atan2(x + 0.0);
                lo = lo.min(libm_down(t));
                hi = hi.max(libm_up(t));
            }
        }
        Interval::new(lo, hi).intersect(full_turn())
    }

    /// Principal logarithm.
    pub fn ln(self) -> Self {
        let n = self.norm_sq();
        let re = Interval::new(n.lo.max(0.0), n.hi).ln().mul(Interval::point(0.5));
        Self::new(re, self.arg())
    }

    /// Principal square root.
    pub fn sqrt(self) -> Self {
        if !self.is_bounded() {
            return Self::new(Interval::new(0.0, f64::INFINITY), Interval::entire());
        }
        // For w = u + i v: Re sqrt(w) = s(u, |v|) and |Im sqrt(w)| = s(-u, |v|), where
        // s(u, v) = sqrt((|w| + u) / 2) increases in both arguments.
        fn s(u: f64, v: f64) -> Interval {
            let (iu, iv) = (Interval::point(u), Interval::point(v));
            let half = Interval::point(0.5);
            let modulus = iu.sq().add(iv.sq()).sqrt();
            if u >= 0.0 {
                return modulus.add(iu).mul(half).max(Interval::point(0.0)).sqrt();
            }
            // Avoid the cancellation in |w| + u: s(u, v) s(-u, v) = |v| / 2.
            let other = modulus.sub(iu).mul(half).sqrt();
            iv.mul(half).div(other).max(Interval::point(0.0))
        }
        let v = self.im.abs();
        let re = Interval::new(s(self.re.lo, v.lo).lo, s(self.re.hi, v.hi).hi);
        let m = Interval::new(s(-self.re.hi, v.lo).lo, s(-self.re.lo, v.hi).hi);
        let im = if self.im.lo >= 0.0 {
            m
        } else if self.im.hi < 0.0 {
            m.neg()
        } else {
            Interval::new(-m.hi, m.hi)
        };
        Self::new(re, im)
    }

    /// Integer power by repeated multiplication.
    pub fn powi(self, n: i64) -> Self {
        let mut k = n.unsigned_abs();
        let mut base = self;
        let mut acc: Option<Self> = None;
        while k > 0 {
            if k & 1 == 1 {
                acc = Some(acc.map_or(base, |a| a.mul(base)));
            }
            k >>= 1;
            if k > 0 {
                base = base.sq();
            }
        }
        let p = acc.unwrap_or_else(Self::one);
        if n < 0 { p.recip() } else { p }
    }

    /// Principal power `exp(e ln z)`.
    fn pow(self, e: Self) -> Self {
        e.mul(self.ln()).exp()
    }
}

// ---------------------------------------------------------------------------------------------
// Classification of regions
// ---------------------------------------------------------------------------------------------

/// What is proved about a function on a closed rectangle.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RegionClass {
    /// Holomorphic on a neighbourhood of the rectangle. `zeros` is the number of zeros in it with
    /// multiplicity, or `None` if the boundary could not be separated from zero.
    Holomorphic { zeros: Option<u32> },
    /// Meromorphic on a neighbourhood of the rectangle, with a pole in it. `order` is the number
    /// of poles minus the number of zeros, with multiplicity; if `exact`, there are no zeros.
    Pole { order: u32, exact: bool },
    /// The argument of some `ln`, `sqrt` or power is holomorphic on the rectangle and takes values
    /// on the cut `(-∞, 0]` and on both sides of it. For a power, the exponent is in addition
    /// proved to be non-integer on the rectangle, or non-constant. That subterm is discontinuous
    /// on the cut; the whole expression may still be continuous, as in `sqrt(z)^2`.
    BranchCut,
    /// The expression applies `abs`, `min` or `max`, which are not holomorphic operations.
    NonHolomorphic,
    /// None of the above could be established.
    Unresolved,
}

/// Result of [`classify_region`].
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct RegionReport {
    pub class: RegionClass,
    /// Enclosure of the function where it is defined; the whole plane near a pole.
    pub value: ComplexInterval,
    /// Proved numbers of zeros, with multiplicity, of the numerator and the denominator of the
    /// quotient as which the function was evaluated, if they had to be counted and could be.
    /// Zeros common to both are included in both numbers.
    pub counts: Option<(u32, u32)>,
}

/// Obstacle to treating a register as a quotient of two holomorphic functions.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Obstacle {
    /// The argument `arg` (register number) of a multivalued function may meet the cut. For a
    /// power, `exponent` is the register of the exponent.
    Cut { arg: u16, exponent: Option<u16> },
    NonHolomorphic,
    /// A transcendental function of a quantity that may be unbounded, or a constant subterm that
    /// may be undefined.
    Singular,
}

/// Register of the meromorphic evaluator: the value is `num / den`, where `num` and `den` enclose
/// functions that are holomorphic near the rectangle, unless there is an obstacle. In that case
/// `num` encloses the value and `den` is one.
#[derive(Debug, Clone, Copy)]
struct Quotient {
    num: ComplexInterval,
    den: ComplexInterval,
    /// Equal numbers denote equal denominator functions; 0 denotes the constant 1.
    den_id: u32,
    obstacle: Option<Obstacle>,
    /// The value does not depend on the inputs, so that every operation on it is holomorphic.
    constant: bool,
}

impl Quotient {
    fn plain(num: ComplexInterval) -> Self {
        Self { num, den: ComplexInterval::one(), den_id: 0, obstacle: None, constant: false }
    }

    fn blocked(num: ComplexInterval, obstacle: Obstacle) -> Self {
        Self { obstacle: Some(obstacle), ..Self::plain(num) }
    }

    fn value(&self) -> ComplexInterval {
        if self.den_id == 0 { self.num } else { self.num.div(self.den) }
    }

    /// The value is holomorphic near the rectangle.
    fn is_holomorphic(&self) -> bool {
        self.obstacle.is_none() && (self.den_id == 0 || !self.den.contains_zero())
    }
}

impl Tape {
    /// Outward-rounded enclosure of the tape on a rectangle for each input, with principal values
    /// of multivalued functions.
    pub fn eval_complex_interval(&self, inputs: &[ComplexInterval]) -> ComplexInterval {
        self.eval_quotients(inputs)[self.output_reg as usize].value()
    }

    fn eval_quotients(&self, inputs: &[ComplexInterval]) -> Vec<Quotient> {
        let mut regs: Vec<Quotient> = Vec::with_capacity(self.num_regs as usize);
        for ins in &self.instrs {
            let q = match ins.op {
                0 => Quotient::plain(inputs[ins.imm_idx as usize]),
                1 => {
                    let c = const_enclosure(self.consts[ins.imm_idx as usize]);
                    Quotient { constant: true, ..Quotient::plain(ComplexInterval::from_real(c)) }
                }
                op => {
                    let a = regs[ins.src_a as usize];
                    let b = if op <= 8 { regs[ins.src_b as usize] } else { a };
                    let fresh = ins.dst as u32 + 1;
                    match a.obstacle.or(b.obstacle) {
                        None if a.constant && b.constant => {
                            let (a, b) = (a.value(), b.value());
                            let v = value_op(op, a, b);
                            if constant_defined(op, a, b) {
                                Quotient { constant: true, ..Quotient::plain(v) }
                            } else {
                                Quotient::blocked(v, Obstacle::Singular)
                            }
                        }
                        Some(o) => Quotient::blocked(value_op(op, a.value(), b.value()), o),
                        None => quotient_op(op, (ins.src_a, ins.src_b), a, b, fresh),
                    }
                }
            };
            regs.push(q);
        }
        regs
    }
}

/// Enclosure of one operation on values.
fn value_op(op: u8, a: ComplexInterval, b: ComplexInterval) -> ComplexInterval {
    match op {
        2 => a.add(b),
        3 => a.sub(b),
        4 => a.mul(b),
        5 => a.div(b),
        6 => match integer_exponent(b) {
            Some(n) => a.powi(n),
            None => a.pow(b),
        },
        // The operand with the smaller (larger) real part is selected.
        7 if a.re.hi < b.re.lo => a,
        7 if b.re.hi < a.re.lo => b,
        8 if a.re.lo > b.re.hi => a,
        8 if b.re.lo > a.re.hi => b,
        7 | 8 => {
            let im = Interval::new(a.im.lo.min(b.im.lo), a.im.hi.max(b.im.hi));
            let re = if op == 7 { a.re.min(b.re) } else { a.re.max(b.re) };
            ComplexInterval::new(re, im)
        }
        9 => a.neg(),
        10 => a.sin(),
        11 => a.cos(),
        12 => a.exp(),
        13 => a.ln(),
        14 => a.sqrt(),
        15 => ComplexInterval::from_real(a.abs()),
        16 => a.sq(),
        _ => ComplexInterval::entire(),
    }
}

/// `true` if `op` is certainly defined for the constant operands `a` and `b`.
fn constant_defined(op: u8, a: ComplexInterval, b: ComplexInterval) -> bool {
    match op {
        5 => !b.contains_zero(),
        6 => !a.contains_zero() || integer_exponent(b).is_some_and(|n| n >= 0),
        13 => !a.contains_zero(),
        _ => true,
    }
}

/// The exponent, if it is a single real integer that `f64` represents without gaps.
fn integer_exponent(e: ComplexInterval) -> Option<i64> {
    let real = e.im == Interval::point(0.0) && e.re.lo == e.re.hi;
    (real && e.re.lo.fract() == 0.0 && e.re.lo.abs() <= 9_007_199_254_740_992.0).then_some(e.re.lo as i64)
}

/// One operation on quotients without obstacles. `src` holds the register numbers of `a` and `b`;
/// `fresh` identifies a new denominator.
fn quotient_op(op: u8, src: (u16, u16), mut a: Quotient, b: Quotient, fresh: u32) -> Quotient {
    // `c^w` with a constant `c` other than zero is `exp(w ln c)`, which has no cut.
    let fixed_base = op == 6 && a.constant && !a.value().contains_zero();
    a.constant = false;
    let with_den = |num: ComplexInterval, den: ComplexInterval, trivial: bool| {
        if trivial { Quotient::plain(num) } else { Quotient { num, den, den_id: fresh, ..a } }
    };
    match op {
        2 | 3 => {
            let combine = |p: ComplexInterval, q: ComplexInterval| if op == 2 { p.add(q) } else { p.sub(q) };
            if a.den_id == b.den_id {
                return Quotient { num: combine(a.num, b.num), ..a };
            }
            let den = if a.den_id == 0 {
                b.den
            } else if b.den_id == 0 {
                a.den
            } else {
                a.den.mul(b.den)
            };
            let num = combine(a.num.mul(b.den), b.num.mul(a.den));
            // A denominator taken over unchanged keeps its identity.
            let den_id = if a.den_id == 0 {
                b.den_id
            } else if b.den_id == 0 {
                a.den_id
            } else {
                fresh
            };
            Quotient { num, den, den_id, ..a }
        }
        4 => with_den(a.num.mul(b.num), a.den.mul(b.den), a.den_id == 0 && b.den_id == 0),
        5 => {
            let num = if b.den_id == 0 { a.num } else { a.num.mul(b.den) };
            let den = if a.den_id == 0 { b.num } else { a.den.mul(b.num) };
            with_den(num, den, false)
        }
        9 => Quotient { num: a.num.neg(), ..a },
        16 => with_den(a.num.sq(), a.den.sq(), a.den_id == 0),
        6 if b.den_id == 0 && integer_exponent(b.num).is_some() => {
            let n = integer_exponent(b.num).unwrap_or(0);
            let m = n.abs();
            if n >= 0 {
                with_den(a.num.powi(m), a.den.powi(m), a.den_id == 0 || n == 0)
            } else {
                with_den(a.den.powi(m), a.num.powi(m), false)
            }
        }
        7 | 8 | 15 => Quotient::blocked(value_op(op, a.value(), b.value()), Obstacle::NonHolomorphic),
        _ => {
            // Transcendental functions act on the value, which must be holomorphic.
            let v = value_op(op, a.value(), b.value());
            let binary = op == 6;
            if !a.is_holomorphic() || (binary && !b.is_holomorphic()) {
                Quotient::blocked(v, Obstacle::Singular)
            } else if matches!(op, 6 | 13 | 14) && !fixed_base && a.value().meets_cut() {
                let exponent = binary.then_some(src.1);
                Quotient::blocked(v, Obstacle::Cut { arg: src.0, exponent })
            } else {
                Quotient::plain(v)
            }
        }
    }
}

/// Largest number of boundary pieces examined by [`winding_pair`].
const MAX_BOUNDARY_PIECES: usize = 4096;

/// Winding numbers about zero of the numerator and denominator of register `reg` along the
/// boundary of `rect`, positively oriented. The register must be free of obstacles on `rect`.
///
/// On each boundary piece the enclosure of the function must exclude zero. That enclosure is
/// convex, so it lies in a half plane and the change of argument along the piece is the principal
/// argument of the quotient of the end values. The sum of the enclosures of these changes is a
/// multiple of 2π; the result is accepted if only one multiple is possible.
fn winding_pair(tape: &Tape, rect: ComplexInterval, reg: usize) -> Option<(i64, i64)> {
    let at = |z: ComplexInterval| -> Quotient { tape.eval_quotients(&[z])[reg] };
    let c = |x: f64, y: f64| Complex64::new(x, y);
    let corners = [
        c(rect.re.lo, rect.im.lo),
        c(rect.re.hi, rect.im.lo),
        c(rect.re.hi, rect.im.hi),
        c(rect.re.lo, rect.im.hi),
    ];
    let mut total = [Interval::point(0.0); 2];
    let mut pieces = 0;
    for i in 0..4 {
        let (start, end) = (corners[i], corners[(i + 1) % 4]);
        let mut stack = vec![(start, at(ComplexInterval::point(start)), end, at(ComplexInterval::point(end)))];
        while let Some((p, qp, q, qq)) = stack.pop() {
            pieces += 1;
            if pieces > MAX_BOUNDARY_PIECES {
                return None;
            }
            let hull = |s: f64, t: f64| Interval::new(s.min(t), s.max(t));
            let piece = at(ComplexInterval::new(hull(p.re, q.re), hull(p.im, q.im)));
            if piece.obstacle.or(qp.obstacle).or(qq.obstacle).is_some() {
                return None;
            }
            let turn = |along: ComplexInterval, from: ComplexInterval, to: ComplexInterval| {
                let r = to.div(from);
                (!along.contains_zero() && !r.meets_cut()).then(|| r.arg())
            };
            let turns = (turn(piece.num, qp.num, qq.num), turn(piece.den, qp.den, qq.den));
            if let (Some(n), Some(d)) = turns {
                total[0] = total[0].add(n);
                total[1] = total[1].add(d);
                continue;
            }
            // The coordinate shared by both ends must stay exact, which halving a subnormal is not.
            let halfway = |s: f64, t: f64| if s == t { s } else { 0.5 * s + 0.5 * t };
            let mid = c(halfway(p.re, q.re), halfway(p.im, q.im));
            if mid == p || mid == q {
                return None;
            }
            let qm = at(ComplexInterval::point(mid));
            stack.push((mid, qm, q, qq));
            stack.push((p, qp, mid, qm));
        }
    }
    let count = |t: Interval| {
        let turns = t.div(Interval::new(TAU.next_down(), TAU.next_up()));
        let k = turns.lo.ceil();
        (k <= turns.hi && k + 1.0 > turns.hi).then_some(k as i64)
    };
    Some((count(total[0])?, count(total[1])?))
}

/// The holomorphic argument `reg` of a multivalued function certainly takes values on the cut and
/// on both sides of it.
fn crosses_cut(tape: &Tape, rect: ComplexInterval, reg: usize) -> bool {
    // A zero inside the rectangle: the function is not constant, hence open, and covers a
    // neighbourhood of zero.
    if winding_pair(tape, rect, reg).is_some_and(|(n, d)| n > d) {
        return true;
    }
    // Negative real part throughout and imaginary parts of both signs: by continuity the
    // imaginary part vanishes somewhere in between.
    if tape.eval_quotients(&[rect])[reg].value().re.hi >= 0.0 {
        return false;
    }
    let mut seen = [false; 2];
    for x in [rect.re.lo, rect.re.hi] {
        for y in [rect.im.lo, rect.im.hi] {
            let v = tape.eval_quotients(&[ComplexInterval::point(Complex64::new(x, y))])[reg].value();
            seen[0] |= v.im.strictly_negative();
            seen[1] |= v.im.strictly_positive();
        }
    }
    seen[0] && seen[1]
}

/// Jumps of `a^w` across the cut of `a` are by the factor `exp(2πi w)`, which is 1 exactly for an
/// integer `w`. `true` only if the holomorphic exponent `reg` takes no integer value on the
/// rectangle, or is not constant there, so that its integer values are isolated.
fn exponent_causes_jump(tape: &Tape, rect: ComplexInterval, reg: usize) -> bool {
    let at = |z: ComplexInterval| tape.eval_quotients(&[z])[reg].value();
    let w = at(rect);
    if !w.im.contains_zero() || w.re.lo.ceil() > w.re.hi {
        return true;
    }
    let a = at(ComplexInterval::point(Complex64::new(rect.re.lo, rect.im.lo)));
    let b = at(ComplexInterval::point(Complex64::new(rect.re.hi, rect.im.hi)));
    let disjoint = |p: Interval, q: Interval| p.hi < q.lo || q.hi < p.lo;
    disjoint(a.re, b.re) || disjoint(a.im, b.im)
}

/// Classify a function of one complex variable on a closed rectangle. Every answer other than
/// [`RegionClass::Unresolved`] is a proved statement; see [`RegionClass`].
///
/// The function is evaluated as a quotient of two holomorphic functions, so that a pole does not
/// destroy the enclosure. Zeros common to numerator and denominator are not cancelled; they
/// affect both counts equally.
///
/// # Panics
///
/// Panics if the tape does not have exactly one input or the rectangle is unbounded.
pub fn classify_region(tape: &Tape, rect: ComplexInterval) -> RegionReport {
    assert_eq!(tape.var_names.len(), 1, "classify_region needs a function of one variable");
    assert!(rect.is_bounded(), "classify_region needs a bounded rectangle");
    let out = tape.output_reg as usize;
    let q = tape.eval_quotients(&[rect])[out];
    let mut counts = None;
    let class = match q.obstacle {
        Some(Obstacle::NonHolomorphic) => RegionClass::NonHolomorphic,
        Some(Obstacle::Cut { arg, exponent })
            if exponent.is_none_or(|e| exponent_causes_jump(tape, rect, e as usize))
                && crosses_cut(tape, rect, arg as usize) =>
        {
            RegionClass::BranchCut
        }
        Some(_) => RegionClass::Unresolved,
        None => {
            let holomorphic = q.is_holomorphic();
            if holomorphic && !q.num.contains_zero() {
                RegionClass::Holomorphic { zeros: Some(0) }
            } else {
                // Both functions are holomorphic, so neither count can be negative.
                counts = winding_pair(tape, rect, out)
                    .and_then(|(n, d)| Some((u32::try_from(n).ok()?, u32::try_from(d).ok()?)));
                match counts {
                    Some((n, 0)) => RegionClass::Holomorphic { zeros: Some(n) },
                    Some((n, d)) if d > n => RegionClass::Pole { order: d - n, exact: n == 0 },
                    _ if holomorphic => RegionClass::Holomorphic { zeros: None },
                    _ => RegionClass::Unresolved,
                }
            }
        }
    };
    RegionReport { class, value: q.value(), counts }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::parser::parse_expr;

    #[test]
    fn argument_principle_counts_three_roots_of_z_cubed_minus_one() {
        let expr = parse_expr("z^3 - 1").unwrap();
        let tape = Tape::compile(&expr, &["z"]);

        // All 3 cube roots of unity lie on |z| = 1, strictly inside |z| = 2.
        let count_all = winding_number_zeros_minus_poles(&tape, Complex64::zero(), 2.0, 128);
        assert!(
            (count_all - 3.0).abs() < 1e-10,
            "expected N-P = 3, got {}",
            count_all
        );

        // Single root at z = 1 inside disk |z - 1| = 0.3.
        let count_one = winding_number_zeros_minus_poles(&tape, Complex64::new(1.0, 0.0), 0.3, 64);
        assert!(
            (count_one - 1.0).abs() < 1e-10,
            "expected N-P = 1 around z=1, got {}",
            count_one
        );

        // Empty disk |z| = 0.5 contains 0 roots.
        let count_zero = winding_number_zeros_minus_poles(&tape, Complex64::zero(), 0.5, 64);
        assert!(
            count_zero.abs() < 1e-10,
            "expected N-P = 0 inside |z|=0.5, got {}",
            count_zero
        );
    }

    #[test]
    fn argument_principle_distinguishes_zeros_and_poles() {
        let expr = parse_expr("(z - 0.5) / (z + 0.5)").unwrap();
        let tape = Tape::compile(&expr, &["z"]);

        // Encloses 1 zero (+0.5) and 1 pole (-0.5) -> N - P = 0.
        let both = winding_number_zeros_minus_poles(&tape, Complex64::zero(), 1.0, 128);
        assert!(both.abs() < 1e-10, "expected N-P = 0 inside |z|=1, got {}", both);

        // Encloses only the zero at +0.5 -> +1.
        let around_zero =
            winding_number_zeros_minus_poles(&tape, Complex64::new(0.5, 0.0), 0.25, 64);
        assert!(
            (around_zero - 1.0).abs() < 1e-10,
            "expected +1 around zero, got {}",
            around_zero
        );

        // Encloses only the pole at -0.5 -> -1.
        let around_pole =
            winding_number_zeros_minus_poles(&tape, Complex64::new(-0.5, 0.0), 0.25, 64);
        assert!(
            (around_pole + 1.0).abs() < 1e-10,
            "expected -1 around pole, got {}",
            around_pole
        );
    }

    #[test]
    fn cauchy_riemann_and_complex_dual_derivative_on_exp_sin() {
        let expr = parse_expr("exp(z) * sin(z)").unwrap();
        let tape = Tape::compile(&expr, &["z"]);

        let z = Complex64::new(0.7, -1.1);
        let cr = check_cauchy_riemann(&tape, z, 1e-6, 1e-6);
        assert!(
            cr.is_holomorphic,
            "exp(z)*sin(z) failed Cauchy-Riemann check: {:?}",
            cr
        );
        assert!(cr.residual < 1e-8, "CR residual too large: {}", cr.residual);

        // Exact derivative: d/dz (exp(z)*sin(z)) = exp(z)*(sin(z) + cos(z))
        let dual = tape.eval_complex_dual(&[z], 0);
        let expected_val = z.exp() * z.sin();
        let expected_der = z.exp() * (z.sin() + z.cos());
        assert!((dual.val - expected_val).abs() < 1e-13);
        assert!((dual.der - expected_der).abs() < 1e-13);

        // Non-holomorphic function |z| must fail Cauchy-Riemann!
        let abs_tape = Tape::compile(&parse_expr("abs(z)").unwrap(), &["z"]);
        let non_holo = check_cauchy_riemann(&abs_tape, Complex64::new(1.0, 1.0), 1e-6, 1e-4);
        assert!(
            !non_holo.is_holomorphic,
            "abs(z) should not pass Cauchy-Riemann check"
        );
    }

    #[test]
    fn complex_elementary_identities_and_branch_cuts() {
        // Euler's identity: exp(i * pi) + 1 = 0
        let euler = Complex64::new(0.0, std::f64::consts::PI).exp() + Complex64::one();
        assert!(euler.abs() < 1e-15);

        // sqrt(-4) = 2i, sqrt(-4 - 0i) has |sq - z| < 1e-14
        let s = Complex64::new(-4.0, 0.0).sqrt();
        assert!((s - Complex64::new(0.0, 2.0)).abs() < 1e-15);

        // sin^2(z) + cos^2(z) = 1 across complex plane
        let z = Complex64::new(1.3, -0.8);
        let pyth = z.sin().sq() + z.cos().sq();
        assert!((pyth - Complex64::one()).abs() < 1e-14);
    }

    fn rect(re: (f64, f64), im: (f64, f64)) -> ComplexInterval {
        ComplexInterval::new(Interval::new(re.0, re.1), Interval::new(im.0, im.1))
    }

    fn classify(src: &str, re: (f64, f64), im: (f64, f64)) -> RegionClass {
        let tape = Tape::compile(&parse_expr(src).unwrap(), &["z"]);
        classify_region(&tape, rect(re, im)).class
    }

    #[test]
    fn regions_with_zeros_and_poles_are_counted() {
        use RegionClass::*;
        let all = (-2.0, 2.1);
        assert_eq!(classify("z^3 - 1", all, all), Holomorphic { zeros: Some(3) });
        assert_eq!(classify("z^3 - 1", (0.5, 1.5), (-0.4, 0.5)), Holomorphic { zeros: Some(1) });
        assert_eq!(classify("z^3 - 1", (-0.4, 0.5), (-0.4, 0.5)), Holomorphic { zeros: Some(0) });
        assert_eq!(classify("sin(z) * exp(z)", (-4.0, 4.0), (-1.0, 1.0)), Holomorphic { zeros: Some(3) });
        assert_eq!(classify("1 / z^2", all, all), Pole { order: 2, exact: true });
        assert_eq!(classify("(z - 1) / z^3", all, all), Pole { order: 2, exact: false });
        assert_eq!(classify("1 / (z - 1) + 1 / (z + 1)", (0.5, 1.5), (-0.4, 0.5)), Pole { order: 1, exact: true });
        assert_eq!(classify("cos(z) / sin(z)", (-1.0, 1.1), (-1.0, 1.0)), Pole { order: 1, exact: true });
        // Equal numbers of zeros and poles are not separated on one rectangle.
        assert_eq!(classify("(z - 0.03) / (z + 0.03)", all, all), Unresolved);
        // An essential singularity is neither a zero nor a pole.
        assert_eq!(classify("sin(1 / z)", (-0.1, 0.2), (-0.1, 0.1)), Unresolved);
        // A zero on the boundary is not counted, but holomorphy is still established.
        assert_eq!(classify("z - 1", (0.0, 1.0), (-1.0, 1.0)), Holomorphic { zeros: None });
    }

    #[test]
    fn regions_with_branch_cuts_are_recognised() {
        use RegionClass::*;
        for src in ["ln(z)", "sqrt(z)", "z^0.3", "z^z"] {
            assert_eq!(classify(src, (-2.0, -1.0), (-0.3, 0.4)), BranchCut, "{} across the cut", src);
            assert_eq!(classify(src, (-0.2, 0.3), (-0.3, 0.4)), BranchCut, "{} around the branch point", src);
            assert_eq!(classify(src, (-2.0, -1.0), (0.1, 0.4)), Holomorphic { zeros: Some(0) }, "{} above", src);
            assert_eq!(classify(src, (-2.0, -1.0), (0.0, 0.4)), Unresolved, "{} touching the cut", src);
        }
        assert_eq!(classify("ln(z)", (0.7, 1.4), (-0.3, 0.4)), Holomorphic { zeros: Some(1) });
        // sqrt(z^2 - 1) has its cut on [-1, 1] and on the imaginary axis.
        assert_eq!(classify("sqrt(z^2 - 1)", (-0.3, 0.2), (0.5, 0.8)), BranchCut);
        assert_eq!(classify("sqrt(z^2 - 1)", (1.5, 2.0), (-0.2, 0.2)), Holomorphic { zeros: Some(0) });
        // A multivalued function of a constant is a constant.
        assert_eq!(classify("z - sqrt(-1)", (-0.5, 0.6), (0.5, 1.6)), Holomorphic { zeros: Some(1) });
        assert_eq!(classify("abs(z) - 1", (0.0, 2.0), (0.0, 1.0)), NonHolomorphic);
        // An integer exponent has no cut, however large.
        assert_eq!(classify("z^-1", (-2.0, -1.0), (-0.3, 0.4)), Holomorphic { zeros: Some(0) });
        assert_eq!(classify("z^2000", (-1.0, -0.9), (-0.001, 0.002)), Holomorphic { zeros: Some(0) });
        // The exponent equals 2 in exact arithmetic, but its enclosure is not a point: a cut must
        // not be claimed.
        assert_eq!(classify("z^(0.1 * 20)", (-2.0, -1.0), (-0.3, 0.4)), Unresolved);
        assert_eq!(classify("z^(z - z + 2)", (-2.0, -1.0), (-0.3, 0.4)), Unresolved);
        // Powers of a constant are entire; no logarithm of zero is defined.
        assert_eq!(classify("(0 - 2)^z", (0.0, 1.0), (0.0, 1.0)), Holomorphic { zeros: Some(0) });
        assert_eq!(classify("0^z", (1.0, 2.0), (0.0, 1.0)), Unresolved);
    }

    #[test]
    fn undefined_constants_are_not_called_holomorphic() {
        for src in ["z + 1 / 0", "z + ln(0)", "z + 0 / 0", "z^(0 / 0)", "z + 0^-1", "z * ln(1 - 1)"] {
            assert_eq!(classify(src, (0.5, 1.0), (0.5, 1.0)), RegionClass::Unresolved, "{}", src);
        }
        assert_eq!(classify("z + 0^2 + 1 / 4", (0.5, 1.0), (0.5, 1.0)), RegionClass::Holomorphic { zeros: Some(0) });
    }

    #[test]
    fn ambiguous_boundary_turns_are_not_rounded_to_a_count() {
        // z^3 with values known only to about 4 units: the turns along the boundary have wide
        // enclosures, and on small squares more than one count is possible.
        let (mut known, mut ambiguous) = (0, 0);
        for src in ["z^3 + 1e16 - 1e16", "z + 1e16 - 1e16", "exp(z) * (z + 1e16 - 1e16)"] {
            let zeros = if src.starts_with("z^3") { 3 } else { 1 };
            for k in 2..40 {
                let h = 0.5 * k as f64;
                match classify(src, (-h, h), (-h, h)) {
                    RegionClass::Holomorphic { zeros: None } => ambiguous += 1,
                    other => {
                        assert_eq!(other, RegionClass::Holomorphic { zeros: Some(zeros) }, "{} on {}", src, h);
                        known += 1;
                    }
                }
            }
        }
        assert!(known > 10 && ambiguous > 10, "{} {}", known, ambiguous);
    }

    #[test]
    fn counts_include_common_zeros() {
        let tape = Tape::compile(&parse_expr("sin(z) / z^2 * (z - 0.3) / (z - 0.32)").unwrap(), &["z"]);
        let r = classify_region(&tape, rect((-1.0, 1.1), (-1.0, 1.05)));
        assert_eq!((r.class, r.counts), (RegionClass::Pole { order: 1, exact: false }, Some((2, 3))));
        let r = classify_region(&tape, rect((-0.1, 0.12), (-0.1, 0.1)));
        assert_eq!((r.class, r.counts), (RegionClass::Pole { order: 1, exact: false }, Some((1, 2))));
    }

    #[test]
    fn complex_min_max_propagate_nan() {
        for src in ["min((z - z) / (z - z), 1)", "max(1, (z - z) / (z - z))"] {
            let tape = Tape::compile(&parse_expr(src).unwrap(), &["z"]);
            let z = Complex64::new(0.3, 0.4);
            assert!(tape.eval_complex(&[z]).is_nan(), "{}", src);
            let d = tape.eval_complex_dual(&[z], 0);
            assert!(d.val.is_nan() && d.der.is_nan(), "{}", src);
        }
    }
}
