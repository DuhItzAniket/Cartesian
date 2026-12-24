//! Holomorphic Complex Analysis Engine for Axis 1 (`Abscissa`).
//!
//! Provides zero-dependency `Complex64` arithmetic, forward-mode holomorphic dual numbers
//! (`ComplexDual`), complex SSA `Tape` evaluation (`eval_complex`, `eval_complex_dual`),
//! numerical Cauchy-Riemann holomorphicity verification, and Argument Principle contour
//! integration `(1 / 2πi) ∮ f'(z)/f(z) dz` for exact zero-minus-pole counting.

use std::f64::consts::TAU;
use std::ops::{Add, Div, Mul, Neg, Sub};

use crate::tape::Tape;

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

/// Argument Principle Contour Integrator:
///
/// Evaluates `N - P = (1 / 2πi) ∮_{|z - center| = radius} (f'(z) / f(z)) dz`
/// via the exponentially convergent periodic trapezoidal rule on the circle of given
/// `center` and `radius` using exact `ComplexDual` derivatives.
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
}
