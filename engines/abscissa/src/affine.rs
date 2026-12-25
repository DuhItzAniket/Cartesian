//! True Affine Arithmetic (Comba & Stolfi 1993; de Figueiredo & Stolfi 2004)
//! for Axis 1 (`Abscissa`) and Axis 2 (`Ordinate`).
//!
//! Tracks first-order linear correlations across shared noise symbols `ε_i ∈ [-1, 1]`
//! while accumulating all nonlinear approximation and floating-point rounding residuals
//! conservatively into an independent error radius `error >= 0`. Eliminates the interval
//! wrapping/dependency effect on correlated algebraic and transcendental expressions.

use crate::tape::Interval;

const ROUND_GUARD: f64 = 8.0 * f64::EPSILON;

/// Affine form representing:
///   `x̂ = center + Σ_i (coeff_i * ε_i) + error * ε_err`,  `ε_i, ε_err ∈ [-1, 1]`.
///
/// Invariant: `terms` are sorted by strictly ascending noise-symbol ID and `error >= 0.0`.
#[derive(Debug, Clone, PartialEq)]
pub struct AffineForm {
    pub center: f64,
    pub terms: Vec<(u32, f64)>,
    pub error: f64,
}

impl AffineForm {
    pub fn constant(val: f64) -> Self {
        Self {
            center: val,
            terms: Vec::new(),
            error: 0.0,
        }
    }

    pub fn entire() -> Self {
        Self {
            center: 0.0,
            terms: Vec::new(),
            error: f64::INFINITY,
        }
    }

    /// Construct a fresh affine form from a closed interval `[lo, hi]` with noise symbol `sym_id`.
    pub fn from_interval(iv: Interval, sym_id: u32) -> Self {
        if !iv.lo.is_finite() || !iv.hi.is_finite() || iv.lo > iv.hi {
            return Self::entire();
        }
        let mid = 0.5 * (iv.lo + iv.hi);
        let rad = (iv.hi - mid).max(mid - iv.lo);
        if rad == 0.0 {
            Self::constant(mid)
        } else {
            Self {
                center: mid,
                terms: vec![(sym_id, rad)],
                error: 0.0,
            }
        }
    }

    /// Construct an uncorrelated interval-only affine form (all uncertainty in `error`).
    pub fn from_uncorrelated_interval(iv: Interval) -> Self {
        if !iv.lo.is_finite() || !iv.hi.is_finite() || iv.lo > iv.hi {
            return Self::entire();
        }
        let mid = 0.5 * (iv.lo + iv.hi);
        let rad = (iv.hi - mid).max(mid - iv.lo);
        Self {
            center: mid,
            terms: Vec::new(),
            error: rad,
        }
    }

    pub fn is_finite(&self) -> bool {
        self.center.is_finite() && self.error.is_finite()
    }

    /// Total half-width `Σ |coeff_i| + error`.
    pub fn radius(&self) -> f64 {
        if !self.is_finite() {
            return f64::INFINITY;
        }
        let lin: f64 = self.terms.iter().map(|(_, c)| c.abs()).sum();
        lin + self.error
    }

    /// Conservative outward interval concretization `[center - r, center + r]`.
    pub fn to_interval(&self) -> Interval {
        if !self.is_finite() {
            return Interval::entire();
        }
        let r = self.radius();
        if r == 0.0 {
            return Interval::point(self.center);
        }
        let guard = (self.center.abs() + r) * ROUND_GUARD;
        let r_out = r + guard;
        Interval::new(self.center - r_out, self.center + r_out)
    }

    /// Exact affine negation (zero wrapping loss).
    pub fn neg(&self) -> Self {
        if !self.is_finite() {
            return Self::entire();
        }
        Self {
            center: -self.center,
            terms: self.terms.iter().map(|&(id, c)| (id, -c)).collect(),
            error: self.error,
        }
    }

    /// Exact affine scaling `alpha * self + beta ± delta` (core primitive for Chebyshev approximations).
    pub fn affine_transform(&self, alpha: f64, beta: f64, delta: f64) -> Self {
        if !self.is_finite() || !alpha.is_finite() || !beta.is_finite() || !delta.is_finite() {
            return Self::entire();
        }
        let center = alpha * self.center + beta;
        let mut terms = Vec::with_capacity(self.terms.len());
        let mut round_err = (center.abs() + alpha.abs() * self.center.abs() + beta.abs()) * ROUND_GUARD;
        if alpha != 0.0 {
            for &(id, c) in &self.terms {
                let nc = alpha * c;
                if nc != 0.0 {
                    terms.push((id, nc));
                    round_err += nc.abs() * ROUND_GUARD;
                }
            }
        }
        let error = alpha.abs() * self.error + delta.abs() + round_err;
        Self { center, terms, error }
    }

    /// Exact affine addition preserving noise-symbol correlations.
    pub fn add(&self, other: &Self) -> Self {
        self.linear_comb(1.0, other, 1.0)
    }

    /// Exact affine subtraction preserving noise-symbol correlations (`x - x == 0`).
    pub fn sub(&self, other: &Self) -> Self {
        self.linear_comb(1.0, other, -1.0)
    }

    fn linear_comb(&self, sa: f64, other: &Self, sb: f64) -> Self {
        if !self.is_finite() || !other.is_finite() {
            return Self::entire();
        }
        let center = sa * self.center + sb * other.center;
        let mut round_err = (sa.abs() * self.center.abs() + sb.abs() * other.center.abs()) * ROUND_GUARD;
        let mut terms = Vec::with_capacity(self.terms.len() + other.terms.len());

        let (mut i, mut j) = (0usize, 0usize);
        while i < self.terms.len() && j < other.terms.len() {
            let (id_a, ca) = self.terms[i];
            let (id_b, cb) = other.terms[j];
            if id_a < id_b {
                let nc = sa * ca;
                if nc != 0.0 {
                    terms.push((id_a, nc));
                }
                i += 1;
            } else if id_b < id_a {
                let nc = sb * cb;
                if nc != 0.0 {
                    terms.push((id_b, nc));
                }
                j += 1;
            } else {
                let nc = sa * ca + sb * cb;
                round_err += (sa.abs() * ca.abs() + sb.abs() * cb.abs()) * ROUND_GUARD;
                if nc.abs() > 0.0 {
                    terms.push((id_a, nc));
                }
                i += 1;
                j += 1;
            }
        }
        while i < self.terms.len() {
            let (id_a, ca) = self.terms[i];
            let nc = sa * ca;
            if nc != 0.0 {
                terms.push((id_a, nc));
            }
            i += 1;
        }
        while j < other.terms.len() {
            let (id_b, cb) = other.terms[j];
            let nc = sb * cb;
            if nc != 0.0 {
                terms.push((id_b, nc));
            }
            j += 1;
        }

        let error = sa.abs() * self.error + sb.abs() * other.error + round_err;
        Self { center, terms, error }
    }

    /// Provably conservative diagonal-shifted affine multiplication.
    ///
    /// Separates matched diagonal terms `x_i y_i ε_i^2 = 0.5*x_i*y_i + 0.5*x_i*y_i*(2ε_i^2 - 1)`,
    /// shifting the center by `0.5 * Σ x_i y_i` and reducing the quadratic error bound to
    /// `r_x * r_y - 0.5 * Σ |x_i y_i|`. Gives the EXACT range on `x*(1-x)`!
    pub fn mul(&self, other: &Self) -> Self {
        if !self.is_finite() || !other.is_finite() {
            return Self::entire();
        }
        let rx = self.radius();
        let ry = other.radius();

        // Linear part: y0 * x_terms + x0 * y_terms, plus diagonal sum for shared noise symbols
        let mut terms = Vec::with_capacity(self.terms.len() + other.terms.len());
        let mut diag_signed = 0.0f64;
        let mut diag_abs = 0.0f64;
        let mut round_err = (self.center.abs() * other.center.abs() + rx * ry) * ROUND_GUARD;

        let (mut i, mut j) = (0usize, 0usize);
        while i < self.terms.len() && j < other.terms.len() {
            let (id_a, ca) = self.terms[i];
            let (id_b, cb) = other.terms[j];
            if id_a < id_b {
                let nc = other.center * ca;
                if nc != 0.0 {
                    terms.push((id_a, nc));
                    round_err += nc.abs() * ROUND_GUARD;
                }
                i += 1;
            } else if id_b < id_a {
                let nc = self.center * cb;
                if nc != 0.0 {
                    terms.push((id_b, nc));
                    round_err += nc.abs() * ROUND_GUARD;
                }
                j += 1;
            } else {
                let nc = other.center * ca + self.center * cb;
                round_err += (other.center.abs() * ca.abs() + self.center.abs() * cb.abs()) * ROUND_GUARD;
                if nc != 0.0 {
                    terms.push((id_a, nc));
                }
                let prod = ca * cb;
                diag_signed += prod;
                diag_abs += prod.abs();
                i += 1;
                j += 1;
            }
        }
        while i < self.terms.len() {
            let (id_a, ca) = self.terms[i];
            let nc = other.center * ca;
            if nc != 0.0 {
                terms.push((id_a, nc));
                round_err += nc.abs() * ROUND_GUARD;
            }
            i += 1;
        }
        while j < other.terms.len() {
            let (id_b, cb) = other.terms[j];
            let nc = self.center * cb;
            if nc != 0.0 {
                terms.push((id_b, nc));
                round_err += nc.abs() * ROUND_GUARD;
            }
            j += 1;
        }

        let center = self.center * other.center + 0.5 * diag_signed;
        let quad_bound = (rx * ry - 0.5 * diag_abs).max(0.0);
        let error = self.center.abs() * other.error + other.center.abs() * self.error + quad_bound + round_err;
        Self { center, terms, error }
    }

    /// Exact Chebyshev optimal affine squaring:
    ///   `u^2 = (x0^2 + r^2/2) + 2*x0*(u - x0) ± (r^2/2)` for all `|u - x0| <= r`.
    pub fn sq(&self) -> Self {
        if !self.is_finite() {
            return Self::entire();
        }
        let r = self.radius();
        let half_r2 = 0.5 * r * r;
        let alpha = 2.0 * self.center;
        let center = self.center * self.center + half_r2;
        let mut terms = Vec::with_capacity(self.terms.len());
        let mut round_err = (center.abs() + half_r2) * ROUND_GUARD;
        if alpha != 0.0 {
            for &(id, c) in &self.terms {
                let nc = alpha * c;
                if nc != 0.0 {
                    terms.push((id, nc));
                    round_err += nc.abs() * ROUND_GUARD;
                }
            }
        }
        let error = alpha.abs() * self.error + half_r2 + round_err;
        Self { center, terms, error }
    }

    /// Provably conservative Chebyshev affine `exp(x)` (strictly convex on `[a, b]`).
    pub fn exp(&self) -> Self {
        if !self.is_finite() {
            return Self::entire();
        }
        let iv = self.to_interval();
        let (a, b) = (iv.lo, iv.hi);
        let ea = a.exp();
        let eb = b.exp();
        if !ea.is_finite() || !eb.is_finite() {
            return Self::entire();
        }
        if (b - a) <= 1e-12 {
            return self.affine_transform(ea, ea - ea * a, (eb - ea).abs());
        }
        let alpha = (eb - ea) / (b - a);
        let u_star = alpha.ln().clamp(a, b);
        let y_sec = ea + alpha * (u_star - a);
        let y_tan = u_star.exp();
        let beta = 0.5 * ((ea - alpha * a) + (y_tan - alpha * u_star));
        let delta = 0.5 * (y_sec - y_tan).abs() + (eb.max(1.0) * 16.0 * f64::EPSILON);
        self.affine_transform(alpha, beta, delta)
    }

    /// Provably conservative Chebyshev affine `sin(x)` using exact critical points `cos(u) = alpha`.
    pub fn sin(&self) -> Self {
        if !self.is_finite() {
            return Self::entire();
        }
        let iv = self.to_interval();
        let (a, b) = (iv.lo, iv.hi);
        let width = b - a;
        if width >= std::f64::consts::PI {
            return Self::from_uncorrelated_interval(iv.sin());
        }
        if width <= 1e-12 {
            let sa = a.sin();
            let ca = a.cos();
            return self.affine_transform(ca, sa - ca * a, 0.5 * width * width + 16.0 * f64::EPSILON);
        }
        let sa = a.sin();
        let sb = b.sin();
        let alpha = (sb - sa) / width;
        let alpha_clamped = alpha.clamp(-1.0, 1.0);
        let base_angle = alpha_clamped.acos(); // in [0, pi]
        let tau = std::f64::consts::TAU;

        let mut g_min = 0.0f64;
        let mut g_max = 0.0f64;
        let mut check_cand = |u: f64| {
            if u > a && u < b {
                let g = u.sin() - (sa + alpha * (u - a));
                g_min = g_min.min(g);
                g_max = g_max.max(g);
            }
        };

        let k_start = ((a - base_angle) / tau).floor() as i64 - 1;
        let k_end = ((b + base_angle) / tau).ceil() as i64 + 1;
        for k in k_start..=k_end {
            let kf = k as f64;
            check_cand(base_angle + kf * tau);
            check_cand(-base_angle + kf * tau);
        }

        let beta = sa - alpha * a + 0.5 * (g_min + g_max);
        let delta = 0.5 * (g_max - g_min) + 16.0 * f64::EPSILON;
        self.affine_transform(alpha, beta, delta)
    }

    /// Provably conservative Chebyshev affine `cos(x) = sin(x + pi/2)`.
    pub fn cos(&self) -> Self {
        self.add(&Self::constant(std::f64::consts::FRAC_PI_2)).sin()
    }

    /// Provably conservative Chebyshev affine `sqrt(x)` (strictly concave on `[a, b]`, `a >= 0`).
    pub fn sqrt(&self) -> Self {
        if !self.is_finite() {
            return Self::entire();
        }
        let iv = self.to_interval();
        if iv.hi < 0.0 {
            return Self::entire();
        }
        let a = iv.lo.max(0.0);
        let b = iv.hi;
        let sa = a.sqrt();
        let sb = b.sqrt();
        if (b - a) <= 1e-12 {
            let slope = if sa > 1e-12 { 0.5 / sa } else { 0.0 };
            return self.affine_transform(slope, sa - slope * a, (sb - sa).abs() + 16.0 * f64::EPSILON);
        }
        let alpha = (sb - sa) / (b - a);
        let u_star = (1.0 / (4.0 * alpha * alpha)).clamp(a, b);
        let y_sec = sa + alpha * (u_star - a);
        let y_tan = u_star.sqrt();
        let beta = 0.5 * ((sa - alpha * a) + (y_tan - alpha * u_star));
        let delta = 0.5 * (y_tan - y_sec).abs() + (sb.max(1.0) * 16.0 * f64::EPSILON);
        self.affine_transform(alpha, beta, delta)
    }

    /// Provably conservative Chebyshev affine `ln(x)` (strictly concave on `[a, b]`, `a > 0`).
    pub fn ln(&self) -> Self {
        if !self.is_finite() {
            return Self::entire();
        }
        let iv = self.to_interval();
        if iv.lo <= 0.0 {
            return Self::entire();
        }
        let (a, b) = (iv.lo, iv.hi);
        let la = a.ln();
        let lb = b.ln();
        if (b - a) <= 1e-12 {
            let alpha = 1.0 / a;
            return self.affine_transform(alpha, la - alpha * a, (lb - la).abs() + 16.0 * f64::EPSILON);
        }
        let alpha = (lb - la) / (b - a);
        let u_star = (1.0 / alpha).clamp(a, b);
        let y_sec = la + alpha * (u_star - a);
        let y_tan = u_star.ln();
        let beta = 0.5 * ((la - alpha * a) + (y_tan - alpha * u_star));
        let delta = 0.5 * (y_tan - y_sec).abs() + (la.abs().max(lb.abs()).max(1.0) * 16.0 * f64::EPSILON);
        self.affine_transform(alpha, beta, delta)
    }

    /// Provably conservative affine reciprocal `1 / x` when `0 ∉ [lo, hi]`.
    pub fn inv(&self) -> Self {
        if !self.is_finite() {
            return Self::entire();
        }
        let iv = self.to_interval();
        if iv.contains_zero() {
            return Self::entire();
        }
        let (a, b) = (iv.lo, iv.hi);
        let inv_a = 1.0 / a;
        let inv_b = 1.0 / b;
        if (b - a) <= 1e-12 {
            let alpha = -1.0 / (a * a);
            return self.affine_transform(alpha, inv_a - alpha * a, (inv_b - inv_a).abs() + 16.0 * f64::EPSILON);
        }
        // Secant slope of 1/u on [a, b] is -1 / (a * b)
        let alpha = -1.0 / (a * b);
        let u_star = if a > 0.0 { (a * b).sqrt() } else { -(a * b).sqrt() };
        let y_sec = inv_a + alpha * (u_star - a);
        let y_tan = 1.0 / u_star;
        let beta = 0.5 * ((inv_a - alpha * a) + (y_tan - alpha * u_star));
        let delta = 0.5 * (y_sec - y_tan).abs() + (inv_a.abs().max(inv_b.abs()).max(1.0) * 16.0 * f64::EPSILON);
        self.affine_transform(alpha, beta, delta)
    }

    pub fn div(&self, other: &Self) -> Self {
        self.mul(&other.inv())
    }

    /// Provably conservative Chebyshev affine `|x|`.
    pub fn abs(&self) -> Self {
        if !self.is_finite() {
            return Self::entire();
        }
        let iv = self.to_interval();
        if iv.lo >= 0.0 {
            return self.clone();
        }
        if iv.hi <= 0.0 {
            return self.neg();
        }
        let (a, b) = (iv.lo, iv.hi);
        let alpha = (b.abs() - a.abs()) / (b - a);
        let y_sec_0 = a.abs() - alpha * a; // secant value at u = 0 (>= 0)
        let beta = 0.5 * y_sec_0;
        let delta = 0.5 * y_sec_0 + (b.max(-a) * 16.0 * f64::EPSILON);
        self.affine_transform(alpha, beta, delta)
    }

    pub fn min(&self, other: &Self) -> Self {
        let ia = self.to_interval();
        let ib = other.to_interval();
        if ia.hi <= ib.lo {
            self.clone()
        } else if ib.hi <= ia.lo {
            other.clone()
        } else {
            Self::from_uncorrelated_interval(Interval::new(ia.lo.min(ib.lo), ia.hi.min(ib.hi)))
        }
    }

    pub fn max(&self, other: &Self) -> Self {
        let ia = self.to_interval();
        let ib = other.to_interval();
        if ia.lo >= ib.hi {
            self.clone()
        } else if ib.lo >= ia.hi {
            other.clone()
        } else {
            Self::from_uncorrelated_interval(Interval::new(ia.lo.max(ib.lo), ia.hi.max(ib.hi)))
        }
    }

    pub fn pow(&self, exp: &Self) -> Self {
        if exp.terms.is_empty() && exp.error == 0.0 && exp.center.is_finite() && exp.center.fract() == 0.0 {
            let n = exp.center as i32;
            if n == 0 {
                return Self::constant(1.0);
            }
            if n == 1 {
                return self.clone();
            }
            if n == 2 {
                return self.sq();
            }
            if n > 0 && n <= 16 {
                let mut acc = Self::constant(1.0);
                let mut base = self.clone();
                let mut k = n;
                while k > 0 {
                    if (k & 1) == 1 {
                        acc = acc.mul(&base);
                    }
                    k >>= 1;
                    if k > 0 {
                        base = base.sq();
                    }
                }
                return acc;
            }
        }
        let ia = self.to_interval();
        let ie = exp.to_interval();
        if ia.lo > 0.0 {
            self.ln().mul(exp).exp()
        } else {
            Self::from_uncorrelated_interval(ia.pow(ie))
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
}
