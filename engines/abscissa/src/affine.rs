//! Affine arithmetic (Comba & Stolfi 1993; de Figueiredo & Stolfi 2004) with bounded rounding errors.
//!
//! An affine form tracks first-order dependence on shared noise symbols `eps_i` in `[-1, 1]`.
//! Everything else, that is the remainder of each nonlinear operation and every floating-point
//! rounding error, is added with upward rounding to one independent error radius.
//!
//! # Contract
//!
//! Let an assignment of the noise symbols describe a point `x` of the input box. If the function
//! `f` denoted by a computation is defined at `x`, the resulting form satisfies
//! `|f(x) - center - sum_i coeff_i * eps_i| <= error` in exact real arithmetic. Rounding errors of
//! sums are obtained exactly from TwoSum, and those of products are bounded by one unit in the
//! last place. The remainders of nonlinear functions are enclosed with [`Interval`] arithmetic, so
//! the assumption on library functions stated at [`crate::tape::LIBM_ULP_BOUND`] applies here too.
//! The forms of `sin` and `cos` need it for `asin` and `acos` as well, which locate the stationary
//! points of the remainder. All of these functions are sampled by `ordinate/tests/enclosure.rs`.

use std::f64::consts::{PI, TAU};

use crate::tape::{Interval, add_down, add_up, const_enclosure, mul_down, mul_up, two_sum};

/// Bound on the rounding error of a correctly rounded product with rounded value `v`.
#[inline]
fn ulp(v: f64) -> f64 {
    if v.is_finite() { v.abs().next_up() - v.abs() } else { f64::INFINITY }
}

/// Rounded product; an upper bound of the rounding error is added to `err`.
#[inline]
fn prod(a: f64, b: f64, err: &mut f64) -> f64 {
    if a == 0.0 || b == 0.0 {
        return 0.0;
    }
    let v = a * b;
    *err = add_up(*err, ulp(v));
    v
}

/// Rounded sum; an upper bound of the rounding error is added to `err`.
#[inline]
fn sum(a: f64, b: f64, err: &mut f64) -> f64 {
    let (s, e) = two_sum(a, b);
    if e != 0.0 {
        *err = if e.is_finite() { add_up(*err, e.abs()) } else { f64::INFINITY };
    }
    s
}

/// Midpoint and upward-rounded radius of a bounded interval.
fn mid_rad(iv: Interval) -> (f64, f64) {
    if iv.lo == iv.hi {
        return (iv.lo, 0.0);
    }
    let mid = 0.5 * iv.lo + 0.5 * iv.hi;
    (mid, add_up(iv.hi, -mid).max(add_up(mid, -iv.lo)))
}

/// Affine form `center + sum_i coeff_i * eps_i + error * eps_err`, with every `eps` in `[-1, 1]`.
///
/// Invariant: `terms` are sorted by strictly ascending noise-symbol ID and `error >= 0`. A form
/// with a non-finite component represents the whole real line.
#[derive(Debug, Clone, PartialEq)]
pub struct AffineForm {
    pub center: f64,
    pub terms: Vec<(u32, f64)>,
    pub error: f64,
}

impl AffineForm {
    /// The exact real number `val`.
    pub fn constant(val: f64) -> Self {
        if !val.is_finite() {
            return Self::entire();
        }
        Self {
            center: val,
            terms: Vec::new(),
            error: 0.0,
        }
    }

    /// A tape constant, including the uncertainty described at [`const_enclosure`].
    pub fn literal(val: f64) -> Self {
        let iv = const_enclosure(val);
        if !iv.is_bounded() {
            return Self::entire();
        }
        Self {
            center: val,
            terms: Vec::new(),
            error: add_up(iv.hi, -val).max(add_up(val, -iv.lo)),
        }
    }

    pub fn entire() -> Self {
        Self {
            center: 0.0,
            terms: Vec::new(),
            error: f64::INFINITY,
        }
    }

    /// Affine form of a variable ranging over `[lo, hi]`, with noise symbol `sym_id`.
    pub fn from_interval(iv: Interval, sym_id: u32) -> Self {
        if !iv.is_bounded() || iv.lo > iv.hi {
            return Self::entire();
        }
        let (mid, rad) = mid_rad(iv);
        if rad == 0.0 {
            Self::constant(mid)
        } else {
            Self {
                center: mid,
                terms: vec![(sym_id, rad)],
                error: 0.0,
            }
            .checked()
        }
    }

    /// Affine form without noise symbols (all uncertainty in `error`).
    pub fn from_uncorrelated_interval(iv: Interval) -> Self {
        if !iv.is_bounded() || iv.lo > iv.hi {
            return Self::entire();
        }
        let (center, error) = mid_rad(iv);
        Self {
            center,
            terms: Vec::new(),
            error,
        }
        .checked()
    }

    /// Replace a form with a non-finite component by [`AffineForm::entire`].
    fn checked(self) -> Self {
        if self.center.is_finite() && self.error.is_finite() && self.terms.iter().all(|t| t.1.is_finite()) {
            self
        } else {
            Self::entire()
        }
    }

    pub fn is_finite(&self) -> bool {
        self.center.is_finite() && self.error.is_finite()
    }

    /// Upper bound of the total half-width `sum_i |coeff_i| + error`.
    pub fn radius(&self) -> f64 {
        self.terms.iter().fold(self.error, |acc, &(_, c)| add_up(acc, c.abs()))
    }

    /// Outward-rounded concretisation `[center - r, center + r]`.
    pub fn to_interval(&self) -> Interval {
        let r = self.radius();
        if !self.is_finite() || !r.is_finite() {
            return Interval::entire();
        }
        Interval::new(add_down(self.center, -r), add_up(self.center, r))
    }

    /// Exact negation.
    pub fn neg(&self) -> Self {
        Self {
            center: -self.center,
            terms: self.terms.iter().map(|&(id, c)| (id, -c)).collect(),
            error: self.error,
        }
    }

    /// Enclosure of `alpha * x + beta` for `x` in this form and `beta` anywhere in the interval.
    fn linear_image(&self, alpha: f64, beta: Interval) -> Self {
        if !self.is_finite() || !alpha.is_finite() || !beta.is_bounded() {
            return Self::entire();
        }
        let (beta_mid, beta_rad) = mid_rad(beta);
        let mut error = add_up(mul_up(alpha.abs(), self.error), beta_rad);
        let scaled = prod(alpha, self.center, &mut error);
        let center = sum(scaled, beta_mid, &mut error);
        let mut terms = Vec::with_capacity(self.terms.len());
        for &(id, c) in &self.terms {
            let nc = prod(alpha, c, &mut error);
            if nc != 0.0 {
                terms.push((id, nc));
            }
        }
        Self { center, terms, error }.checked()
    }

    /// Enclosure of `alpha * x + beta + d` for all `|d| <= |delta|`.
    pub fn affine_transform(&self, alpha: f64, beta: f64, delta: f64) -> Self {
        if !beta.is_finite() || !delta.is_finite() {
            return Self::entire();
        }
        let d = delta.abs();
        self.linear_image(alpha, Interval::new(add_down(beta, -d), add_up(beta, d)))
    }

    /// Sum preserving noise-symbol correlations.
    pub fn add(&self, other: &Self) -> Self {
        self.signed_sum(other, 1.0)
    }

    /// Difference preserving noise-symbol correlations (`x - x` is exactly 0).
    pub fn sub(&self, other: &Self) -> Self {
        self.signed_sum(other, -1.0)
    }

    /// `self + sign * other` for `sign` equal to 1 or -1.
    fn signed_sum(&self, other: &Self, sign: f64) -> Self {
        if !self.is_finite() || !other.is_finite() {
            return Self::entire();
        }
        let mut error = add_up(self.error, other.error);
        let center = sum(self.center, sign * other.center, &mut error);
        let mut terms = Vec::with_capacity(self.terms.len() + other.terms.len());
        merge(&self.terms, &other.terms, |id, ca, cb| {
            let nc = sum(ca, sign * cb, &mut error);
            if nc != 0.0 {
                terms.push((id, nc));
            }
        });
        Self { center, terms, error }.checked()
    }

    /// Product with the diagonal of the quadratic part split off.
    ///
    /// A pair of terms with the same symbol contributes `a_i b_i eps_i^2`, which equals
    /// `a_i b_i / 2` up to an error of `|a_i b_i| / 2`. The remaining quadratic part is bounded by
    /// `r_x r_y - sum_i |a_i b_i| / 2`. The range of `x * (1 - x)` over an interval centred at
    /// `1/2` is exact up to rounding.
    pub fn mul(&self, other: &Self) -> Self {
        if !self.is_finite() || !other.is_finite() {
            return Self::entire();
        }
        let mut error = add_up(
            mul_up(self.center.abs(), other.error),
            mul_up(other.center.abs(), self.error),
        );
        let mut terms = Vec::with_capacity(self.terms.len() + other.terms.len());
        let mut diag = 0.0;
        let mut diag_abs_low = 0.0;
        merge(&self.terms, &other.terms, |id, ca, cb| {
            let pa = prod(other.center, ca, &mut error);
            let pb = prod(self.center, cb, &mut error);
            let nc = sum(pa, pb, &mut error);
            if nc != 0.0 {
                terms.push((id, nc));
            }
            if ca != 0.0 && cb != 0.0 {
                let half = prod(0.5 * ca, cb, &mut error);
                // Halving is inexact only for a subnormal operand.
                error = add_up(error, mul_up(cb.abs(), ulp(0.0)));
                diag = sum(diag, half, &mut error);
                diag_abs_low = add_down(diag_abs_low, mul_down(ca.abs(), cb.abs()).max(0.0));
            }
        });
        let c = prod(self.center, other.center, &mut error);
        let center = sum(c, diag, &mut error);
        let full = mul_up(self.radius(), other.radius());
        let quadratic = add_up(full, -mul_down(0.5, diag_abs_low).max(0.0)).max(0.0);
        error = add_up(error, quadratic);
        Self { center, terms, error }.checked()
    }

    // The functions below take the range of the operand as a separate argument. It must contain
    // every value the operand takes; it may be tighter than the concretisation of the form.

    /// `u^2 = 2 c u - c^2 + (u - c)^2`, with the last term enclosed over `range`.
    fn sq_on(&self, range: Interval) -> Self {
        let c = Interval::point(self.center);
        let beta = range.sub(c).sq().sub(c.sq());
        self.linear_image(2.0 * self.center, beta)
    }

    /// Affine enclosure of a convex (or concave) differentiable `f` on `range` with slope `alpha`.
    ///
    /// The remainder `g(u) = f(u) - alpha u` of a convex function attains its maximum at an
    /// endpoint and lies above its tangent at any point `t` of the interval. Both bounds hold for
    /// every `alpha` and `t`, so these need only be good approximations of the minimax choice.
    fn curved_on(
        &self,
        range: Interval,
        (alpha, t): (f64, f64),
        convex: bool,
        f: impl Fn(Interval) -> Interval,
        df: impl Fn(Interval) -> Interval,
    ) -> Self {
        let plain = Self::from_uncorrelated_interval(f(range));
        if !alpha.is_finite() || !t.is_finite() || !range.is_bounded() {
            return plain;
        }
        let slope = Interval::point(alpha);
        let g = |u: f64| f(Interval::point(u)).sub(slope.mul(Interval::point(u)));
        let ends = hull(g(range.lo), g(range.hi));
        let p = Interval::point(t);
        let tangent = g(t).add(df(p).sub(slope).mul(range.sub(p)));
        let beta = if convex {
            Interval::new(tangent.lo.min(ends.hi), ends.hi)
        } else {
            Interval::new(ends.lo, tangent.hi.max(ends.lo))
        };
        self.linear_image(alpha, beta).or_if_useless(plain)
    }

    /// `self`, unless its error term alone is at least as large as the radius of `plain`.
    fn or_if_useless(self, plain: Self) -> Self {
        if self.is_finite() && self.error < plain.error { self } else { plain }
    }

    fn exp_on(&self, range: Interval) -> Self {
        let (a, b) = (range.lo, range.hi);
        let w = b - a;
        let alpha = if w < 1e-3 { (0.5 * a + 0.5 * b).exp() } else { (b.exp() - a.exp()) / w };
        let t = alpha.ln().clamp(a, b);
        self.curved_on(range, (alpha, t), true, Interval::exp, Interval::exp)
    }

    fn ln_on(&self, range: Interval) -> Self {
        if range.lo <= 0.0 {
            return Self::entire();
        }
        let (a, b) = (range.lo, range.hi);
        let w = b - a;
        let alpha = if w < 1e-3 * a { 1.0 / (0.5 * a + 0.5 * b) } else { (b.ln() - a.ln()) / w };
        let t = (1.0 / alpha).clamp(a, b);
        self.curved_on(range, (alpha, t), false, Interval::ln, Interval::recip)
    }

    fn sqrt_on(&self, range: Interval) -> Self {
        if range.hi < 0.0 {
            return Self::entire();
        }
        // Only the non-negative part of the range belongs to the domain.
        let dom = Interval::new(range.lo.max(0.0), range.hi);
        let s = dom.lo.sqrt() + dom.hi.sqrt();
        let t = (0.25 * s * s).clamp(dom.lo, dom.hi);
        let df = |u: Interval| Interval::point(0.5).div(u.sqrt());
        self.curved_on(dom, (1.0 / s, t), false, Interval::sqrt, df)
    }

    fn inv_on(&self, range: Interval) -> Self {
        if range.contains_zero() || !range.is_bounded() {
            return Self::from_uncorrelated_interval(range.recip());
        }
        let (a, b) = (range.lo, range.hi);
        let gm = a.abs().sqrt() * b.abs().sqrt();
        let t = (if a > 0.0 { gm } else { -gm }).clamp(a, b);
        let df = |u: Interval| u.sq().recip().neg();
        self.curved_on(range, (-1.0 / a / b, t), a > 0.0, Interval::recip, df)
    }

    /// Affine enclosure of `sin` (or `cos`) on `range` with approximately the secant slope.
    ///
    /// The remainder `g(u) = sin(u) - alpha u` takes its extreme values at the endpoints or at
    /// stationary points. These are computed as `base + 2 pi k`. For `|u| <= 2^20` the computed
    /// position differs from the exact one by less than `d = (|u| + 4) 2^-48`, provided that
    /// `asin` and `acos` are accurate to `2^-49`. Their results are below 4 in magnitude, so an
    /// error of at most [`crate::tape::LIBM_ULP_BOUND`] units in the last place is sufficient. Since `g' = 0` at the stationary point and
    /// `|g''| <= 1`, the value of `g` there differs from the value at the computed position by
    /// less than `d^2`.
    fn trig_on(&self, range: Interval, cosine: bool) -> Self {
        let f: fn(Interval) -> Interval = if cosine { Interval::cos } else { Interval::sin };
        let plain = Self::from_uncorrelated_interval(f(range));
        let (a, b) = (range.lo, range.hi);
        let w = b - a;
        const LIMIT: f64 = 1_048_576.0;
        if !(w < PI && a >= -LIMIT && b <= LIMIT) {
            return plain;
        }
        let m = 0.5 * a + 0.5 * b;
        let alpha = match (cosine, w < 1e-4) {
            (false, true) => m.cos(),
            (true, true) => -m.sin(),
            (false, false) => (b.sin() - a.sin()) / w,
            (true, false) => (b.cos() - a.cos()) / w,
        }
        .clamp(-1.0, 1.0);
        let slope = Interval::point(alpha);
        let g = |u: f64| f(Interval::point(u)).sub(slope.mul(Interval::point(u)));

        let mut beta = hull(g(a), g(b));
        let bases = if cosine {
            let s = (-alpha).asin();
            [s, PI - s]
        } else {
            let c = alpha.acos();
            [c, -c]
        };
        for base in bases {
            let k0 = ((a - base) / TAU).floor() as i64 - 1;
            let k1 = ((b - base) / TAU).ceil() as i64 + 1;
            for k in k0..=k1 {
                let u = base + k as f64 * TAU;
                let d = (u.abs() + 4.0) * 2.0f64.powi(-48);
                if u >= a - d && u <= b + d {
                    beta = hull(beta, g(u).add(Interval::new(-d * d, d * d)));
                }
            }
        }
        self.linear_image(alpha, beta).or_if_useless(plain)
    }

    fn abs_on(&self, range: Interval) -> Self {
        if range.lo >= 0.0 {
            return self.clone();
        }
        if range.hi <= 0.0 {
            return self.neg();
        }
        let plain = Self::from_uncorrelated_interval(range.abs());
        if !range.is_bounded() {
            return plain;
        }
        let (a, b) = (range.lo, range.hi);
        // |u| - alpha u is convex, vanishes at 0 and is non-negative for |alpha| <= 1.
        let alpha = ((b + a) / (b - a)).clamp(-1.0, 1.0);
        if alpha.is_nan() {
            return plain;
        }
        let slope = Interval::point(alpha);
        let g = |u: f64| Interval::point(u.abs()).sub(slope.mul(Interval::point(u)));
        self.linear_image(alpha, Interval::new(0.0, g(a).hi.max(g(b).hi).max(0.0)))
            .or_if_useless(plain)
    }

    /// `min(x, y) = (x + y - |x - y|) / 2`, and `max` with the opposite sign.
    fn extremum_on(&self, ra: Interval, other: &Self, rb: Interval, want_min: bool) -> Self {
        let (left, right) = if want_min {
            (ra.hi <= rb.lo, rb.hi <= ra.lo)
        } else {
            (ra.lo >= rb.hi, rb.lo >= ra.hi)
        };
        if left {
            return self.clone();
        }
        if right {
            return other.clone();
        }
        let plain = Self::from_uncorrelated_interval(if want_min { ra.min(rb) } else { ra.max(rb) });
        let diff = self.sub(other);
        let dist = diff.abs_on(diff.to_interval().intersect(ra.sub(rb)));
        let twice = self.add(other).signed_sum(&dist, if want_min { -1.0 } else { 1.0 });
        twice.linear_image(0.5, Interval::point(0.0)).or_if_useless(plain)
    }

    fn pow_on(&self, ra: Interval, exp: &Self, rb: Interval) -> Self {
        let plain = Self::from_uncorrelated_interval(ra.pow(rb));
        let point = exp.terms.is_empty() && exp.error == 0.0 && exp.center.fract() == 0.0;
        if point && exp.center.abs() <= 64.0 {
            let n = exp.center as i64;
            let m = n.unsigned_abs();
            if m == 0 {
                return Self::constant(1.0);
            }
            let mut acc: Option<Self> = None;
            let mut base = self.clone();
            let mut base_range = ra;
            let mut k = m;
            loop {
                if k & 1 == 1 {
                    acc = Some(match acc {
                        Some(a) => a.mul(&base),
                        None => base.clone(),
                    });
                }
                k >>= 1;
                if k == 0 {
                    break;
                }
                base = base.sq_on(base_range);
                base_range = base_range.sq().intersect(base.to_interval());
            }
            let p = acc.unwrap_or_else(Self::entire);
            if n > 0 {
                // A first power is passed through unchanged.
                return if m == 1 { p } else { p.or_if_useless(plain) };
            }
            let p_range = ra.powi(m as i64).intersect(p.to_interval());
            return p.inv_on(p_range).or_if_useless(plain);
        }
        if ra.lo > 0.0 {
            let l = self.ln_on(ra);
            let e = exp.mul(&l);
            let e_range = rb.mul(ra.ln()).intersect(e.to_interval());
            e.exp_on(e_range).or_if_useless(plain)
        } else {
            plain
        }
    }

    /// Result of tape opcode `op` (2 to 16) with operand ranges `ra` and `rb`.
    pub(crate) fn apply(&self, op: u8, ra: Interval, other: &Self, rb: Interval) -> Self {
        match op {
            2 => self.add(other),
            3 => self.sub(other),
            4 => self.mul(other),
            5 => self.mul(&other.inv_on(rb)),
            6 => self.pow_on(ra, other, rb),
            7 => self.extremum_on(ra, other, rb, true),
            8 => self.extremum_on(ra, other, rb, false),
            9 => self.neg(),
            10 => self.trig_on(ra, false),
            11 => self.trig_on(ra, true),
            12 => self.exp_on(ra),
            13 => self.ln_on(ra),
            14 => self.sqrt_on(ra),
            15 => self.abs_on(ra),
            16 => self.sq_on(ra),
            _ => Self::entire(),
        }
    }

    pub fn sq(&self) -> Self {
        self.sq_on(self.to_interval())
    }

    pub fn exp(&self) -> Self {
        self.exp_on(self.to_interval())
    }

    pub fn sin(&self) -> Self {
        self.trig_on(self.to_interval(), false)
    }

    pub fn cos(&self) -> Self {
        self.trig_on(self.to_interval(), true)
    }

    /// Square root on the non-negative part of the range.
    pub fn sqrt(&self) -> Self {
        self.sqrt_on(self.to_interval())
    }

    /// Natural logarithm; the whole line if the range is not strictly positive.
    pub fn ln(&self) -> Self {
        self.ln_on(self.to_interval())
    }

    /// Reciprocal; the whole line if the range contains zero.
    pub fn inv(&self) -> Self {
        self.inv_on(self.to_interval())
    }

    pub fn div(&self, other: &Self) -> Self {
        self.mul(&other.inv())
    }

    pub fn abs(&self) -> Self {
        self.abs_on(self.to_interval())
    }

    pub fn min(&self, other: &Self) -> Self {
        self.extremum_on(self.to_interval(), other, other.to_interval(), true)
    }

    pub fn max(&self, other: &Self) -> Self {
        self.extremum_on(self.to_interval(), other, other.to_interval(), false)
    }

    pub fn pow(&self, exp: &Self) -> Self {
        self.pow_on(self.to_interval(), exp, exp.to_interval())
    }
}

/// Smallest interval containing both arguments.
fn hull(a: Interval, b: Interval) -> Interval {
    Interval::new(a.lo.min(b.lo), a.hi.max(b.hi))
}

/// Visit the union of two sorted term lists in order; an absent coefficient is reported as 0.
fn merge(a: &[(u32, f64)], b: &[(u32, f64)], mut visit: impl FnMut(u32, f64, f64)) {
    let (mut i, mut j) = (0, 0);
    while i < a.len() || j < b.len() {
        let ia = a.get(i).map_or(u32::MAX, |t| t.0);
        let ib = b.get(j).map_or(u32::MAX, |t| t.0);
        if i < a.len() && (j >= b.len() || ia < ib) {
            visit(ia, a[i].1, 0.0);
            i += 1;
        } else if j < b.len() && (i >= a.len() || ib < ia) {
            visit(ib, 0.0, b[j].1);
            j += 1;
        } else {
            visit(ia, a[i].1, b[j].1);
            i += 1;
            j += 1;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::egraph::{CostModel, simplify_certified};
    use crate::parser::parse_expr;
    use crate::tape::Tape;

    #[test]
    fn affine_arithmetic_eliminates_wrapping_and_is_conservatively_sound() {
        let cases: &[(&str, &[&str], &[(f64, f64)])] = &[
            ("x^2 - x", &["x"], &[(0.0, 1.0)]),
            ("(x - 1)^2 - x^2 + 2 * x", &["x"], &[(-2.0, 3.0)]),
            ("x * (1 - x) + y * (1 - y)", &["x", "y"], &[(0.0, 1.0), (0.0, 1.0)]),
            ("x^4 + 2 * x^2 * y^2 + y^4 - 2 * x^2 - 2 * y^2 + 0.9", &["x", "y"], &[(0.4, 0.9), (0.4, 0.9)]),
            ("sin(x) - 0.5 * x + exp(0.2 * y) - y", &["x", "y"], &[(0.0, 0.8), (0.0, 0.8)]),
        ];

        for &(src, vars, box_bounds) in cases {
            let expr = parse_expr(src).unwrap();
            let tape = Tape::compile(&expr, vars);
            let iv_in: Vec<Interval> = box_bounds.iter().map(|&(a, b)| Interval::new(a, b)).collect();
            let af_in: Vec<AffineForm> = iv_in
                .iter()
                .enumerate()
                .map(|(i, &iv)| AffineForm::from_interval(iv, (i + 1) as u32))
                .collect();

            let (ia_iv, _) = tape.eval_interval(&iv_in);
            let af_iv = tape.eval_affine(&af_in).to_interval();

            let ia_width = ia_iv.hi - ia_iv.lo;
            let af_width = af_iv.hi - af_iv.lo;
            assert!(
                af_width < ia_width,
                "Expected Affine width ({}) < Naive IA width ({}) on `{}`",
                af_width,
                ia_width,
                src
            );

            // Dense sample inclusion verification
            if vars.len() == 1 {
                let (a, b) = box_bounds[0];
                for k in 0..=64 {
                    let x = a + (b - a) * (k as f64 / 64.0);
                    let v = tape.eval_scalar(&[x]);
                    assert!(
                        af_iv.lo <= v && v <= af_iv.hi,
                        "Sample f({})={} escaped affine bound [{}, {}] on `{}`",
                        x,
                        v,
                        af_iv.lo,
                        af_iv.hi,
                        src
                    );
                }
            } else {
                let (ax, bx) = box_bounds[0];
                let (ay, by) = box_bounds[1];
                for ix in 0..=16 {
                    let x = ax + (bx - ax) * (ix as f64 / 16.0);
                    for iy in 0..=16 {
                        let y = ay + (by - ay) * (iy as f64 / 16.0);
                        let v = tape.eval_scalar(&[x, y]);
                        assert!(
                            af_iv.lo <= v && v <= af_iv.hi,
                            "Sample f({},{})={} escaped affine bound [{}, {}] on `{}`",
                            x,
                            y,
                            v,
                            af_iv.lo,
                            af_iv.hi,
                            src
                        );
                    }
                }
            }
        }
    }

    #[test]
    fn affine_arithmetic_exact_cancellation_on_correlated_polynomial() {
        // (x - 1)^2 - x^2 + 2*x == 1 identically!
        // Naive IA over [-2, 3] explodes to width 28+, while Affine Arithmetic tightens dramatically.
        let expr = parse_expr("(x - 1)^2 - x^2 + 2 * x").unwrap();
        let tape = Tape::compile(&expr, &["x"]);
        let (ia, _) = tape.eval_interval(&[Interval::new(-2.0, 3.0)]);
        let af = tape.eval_affine(&[AffineForm::from_interval(Interval::new(-2.0, 3.0), 1)]).to_interval();

        assert!(af.lo <= 1.0 && 1.0 <= af.hi);
        assert!((af.hi - af.lo) < 0.5 * (ia.hi - ia.lo));

        // Compare against E-graph tightened IA on x*(1-x) + y*(1-y)
        let e2 = parse_expr("x * (1 - x) + y * (1 - y)").unwrap();
        let cert = simplify_certified(&e2, CostModel::IntervalTight, 256);
        let t_orig = Tape::compile(&e2, &["x", "y"]);
        let t_opt = Tape::compile(&cert.optimized, &["x", "y"]);
        let iv_box = [Interval::new(0.0, 1.0), Interval::new(0.0, 1.0)];
        let (ia_opt, _) = t_opt.eval_interval(&iv_box);
        let af_res = t_orig
            .eval_affine(&[
                AffineForm::from_interval(iv_box[0], 1),
                AffineForm::from_interval(iv_box[1], 2),
            ])
            .to_interval();
        // Exact range of x(1-x) + y(1-y) on [0,1]^2 is [0.0, 0.5]!
        assert!((af_res.lo - 0.0).abs() < 1e-12 && (af_res.hi - 0.5).abs() < 1e-12);
        assert!((af_res.hi - af_res.lo) < (ia_opt.hi - ia_opt.lo));
    }

    #[test]
    fn narrow_intervals_near_zero_keep_the_enclosure() {
        // Intervals that are narrow in absolute terms but wide relative to their position. A
        // tangent at the left end with a remainder of |f(b) - f(a)| does not enclose these.
        let cases: [(&str, f64, f64); 4] = [
            ("sqrt(x) - 500000000 * x + 0.00001", 1e-18, 1e-12),
            ("ln(x)", 1e-20, 1e-13),
            ("1 / x", 1e-14, 9e-13),
            ("1 / x", -9e-13, -1e-14),
        ];
        for (src, a, b) in cases {
            let tape = Tape::compile(&parse_expr(src).unwrap(), &["x"]);
            let form = tape.eval_affine(&[AffineForm::from_interval(Interval::new(a, b), 1)]);
            for k in 0..=20 {
                let x = if k == 20 { b } else { a + (b - a) * (k as f64 / 20.0) };
                let v = tape.eval_scalar(&[x]);
                // The affine form, not only its interval, must pass near the point.
                let (c, r) = (0.5 * a + 0.5 * b, 0.5 * b - 0.5 * a);
                let slope = form.terms.first().map_or(0.0, |t| t.1);
                let at_x = form.center + slope * ((x - c) / r);
                let tol = form.error + 1e-9 * v.abs();
                assert!((at_x - v).abs() <= tol, "{} at {:e}: {:e} vs {:e} +- {:e}", src, x, at_x, v, tol);
                assert!(form.to_interval().contains(v));
            }
        }
    }
}
