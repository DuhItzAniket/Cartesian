//! Symbolic Differential Geometry & Numerically Checked Symbolic Integration (`Abscissa`).
//!
//! 1. **Parametric 3D Surface Differential Geometry**:
//!    Computes exact symbolic partial derivatives `r_u`, `r_v`, First Fundamental Form `(E, F, G)`,
//!    area determinant `det_I = E*G - F^2`, surface normal `r_u × r_v`, and Second Fundamental Form
//!    `(L, M, N)` with compiled SSA `Tape` evaluators for exact Gaussian curvature `K`, Mean curvature `H`,
//!    and numerical surface area quadrature.
//! 2. **Symbolic Integration (`integrate_verified`)**:
//!    Computes closed-form antiderivatives over linearity, polynomials, affine powers, `1/x`,
//!    `sin(a*x+b)`, `cos(a*x+b)`, and `exp(a*x+b)`. Every returned antiderivative was
//!    differentiated and compared with the integrand at fixed probe points of both signs. This is
//!    a numerical test, not a proof.

use crate::ast::{BinOp, Expr, UnaryOp};
use crate::diff::differentiate;
use crate::egraph::simplify_numeric;
use crate::tape::Tape;

// ============================================================================
// Part 1: Symbolic Differential Geometry of Parametric 3D Surfaces
// ============================================================================

/// A parametric 3D surface `r(u, v) = (x(u, v), y(u, v), z(u, v))`.
#[derive(Debug, Clone)]
pub struct ParametricSurface3D {
    pub x: Expr,
    pub y: Expr,
    pub z: Expr,
    pub u_var: String,
    pub v_var: String,
}

/// Symbolic First Fundamental Form `(E, F, G)` and tangent/normal basis of a parametric surface.
#[derive(Debug, Clone)]
pub struct FirstFundamentalForm {
    pub r_u: [Expr; 3],
    pub r_v: [Expr; 3],
    pub normal_unnormalized: [Expr; 3],
    pub e: Expr,
    pub f: Expr,
    pub g: Expr,
    /// `det(I) = E * G - F^2` (surface area element is `sqrt(det_i)`).
    pub det_i: Expr,
}

/// Pointwise evaluation of a surface's metric tensor and curvatures at `(u, v)`.
#[derive(Debug, Clone, Copy)]
pub struct MetricSample {
    pub e: f64,
    pub f: f64,
    pub g: f64,
    pub det_i: f64,
    pub area_element: f64,
    pub l: f64,
    pub m: f64,
    pub n: f64,
    pub gaussian_curvature: f64,
    pub mean_curvature: f64,
}

/// Compiled SSA `Tape` evaluator for a surface's First and Second Fundamental Forms.
#[derive(Debug, Clone)]
pub struct CompiledMetricTensor {
    pub e_tape: Tape,
    pub f_tape: Tape,
    pub g_tape: Tape,
    pub det_i_tape: Tape,
    pub normal_tapes: [Tape; 3],
    pub r_uu_tapes: [Tape; 3],
    pub r_uv_tapes: [Tape; 3],
    pub r_vv_tapes: [Tape; 3],
}

fn dot3(a: &[Expr; 3], b: &[Expr; 3]) -> Expr {
    simplify_numeric(&Expr::add(
        Expr::add(
            Expr::mul(a[0].clone(), b[0].clone()),
            Expr::mul(a[1].clone(), b[1].clone()),
        ),
        Expr::mul(a[2].clone(), b[2].clone()),
    ))
}

fn cross3(a: &[Expr; 3], b: &[Expr; 3]) -> [Expr; 3] {
    [
        simplify_numeric(&Expr::sub(
            Expr::mul(a[1].clone(), b[2].clone()),
            Expr::mul(a[2].clone(), b[1].clone()),
        )),
        simplify_numeric(&Expr::sub(
            Expr::mul(a[2].clone(), b[0].clone()),
            Expr::mul(a[0].clone(), b[2].clone()),
        )),
        simplify_numeric(&Expr::sub(
            Expr::mul(a[0].clone(), b[1].clone()),
            Expr::mul(a[1].clone(), b[0].clone()),
        )),
    ]
}

impl ParametricSurface3D {
    pub fn new(
        x: Expr,
        y: Expr,
        z: Expr,
        u_var: impl Into<String>,
        v_var: impl Into<String>,
    ) -> Self {
        Self {
            x,
            y,
            z,
            u_var: u_var.into(),
            v_var: v_var.into(),
        }
    }

    /// Compute the exact symbolic First Fundamental Form `(E, F, G)` and `det_I = E*G - F^2`.
    pub fn first_fundamental_form(&self) -> FirstFundamentalForm {
        let r_u = [
            differentiate(&self.x, &self.u_var),
            differentiate(&self.y, &self.u_var),
            differentiate(&self.z, &self.u_var),
        ];
        let r_v = [
            differentiate(&self.x, &self.v_var),
            differentiate(&self.y, &self.v_var),
            differentiate(&self.z, &self.v_var),
        ];
        let e = dot3(&r_u, &r_u);
        let f = dot3(&r_u, &r_v);
        let g = dot3(&r_v, &r_v);
        let det_i = simplify_numeric(&Expr::sub(
            Expr::mul(e.clone(), g.clone()),
            Expr::sq(f.clone()),
        ));
        let normal_unnormalized = cross3(&r_u, &r_v);
        FirstFundamentalForm {
            r_u,
            r_v,
            normal_unnormalized,
            e,
            f,
            g,
            det_i,
        }
    }

    /// Compile the surface's First and Second Fundamental Forms into fast SSA `Tape`s.
    pub fn compile_metric(&self) -> (FirstFundamentalForm, CompiledMetricTensor) {
        let form = self.first_fundamental_form();
        let vars = [self.u_var.as_str(), self.v_var.as_str()];

        let r_uu = [
            differentiate(&form.r_u[0], &self.u_var),
            differentiate(&form.r_u[1], &self.u_var),
            differentiate(&form.r_u[2], &self.u_var),
        ];
        let r_uv = [
            differentiate(&form.r_u[0], &self.v_var),
            differentiate(&form.r_u[1], &self.v_var),
            differentiate(&form.r_u[2], &self.v_var),
        ];
        let r_vv = [
            differentiate(&form.r_v[0], &self.v_var),
            differentiate(&form.r_v[1], &self.v_var),
            differentiate(&form.r_v[2], &self.v_var),
        ];

        let compiled = CompiledMetricTensor {
            e_tape: Tape::compile(&form.e, &vars),
            f_tape: Tape::compile(&form.f, &vars),
            g_tape: Tape::compile(&form.g, &vars),
            det_i_tape: Tape::compile(&form.det_i, &vars),
            normal_tapes: [
                Tape::compile(&form.normal_unnormalized[0], &vars),
                Tape::compile(&form.normal_unnormalized[1], &vars),
                Tape::compile(&form.normal_unnormalized[2], &vars),
            ],
            r_uu_tapes: [
                Tape::compile(&r_uu[0], &vars),
                Tape::compile(&r_uu[1], &vars),
                Tape::compile(&r_uu[2], &vars),
            ],
            r_uv_tapes: [
                Tape::compile(&r_uv[0], &vars),
                Tape::compile(&r_uv[1], &vars),
                Tape::compile(&r_uv[2], &vars),
            ],
            r_vv_tapes: [
                Tape::compile(&r_vv[0], &vars),
                Tape::compile(&r_vv[1], &vars),
                Tape::compile(&r_vv[2], &vars),
            ],
        };
        (form, compiled)
    }
}

impl CompiledMetricTensor {
    /// Evaluate exact metric tensor `(E, F, G)`, `det_I`, Second Fundamental Form `(L, M, N)`,
    /// Gaussian curvature `K = (LN - M^2)/(EG - F^2)`, and Mean curvature `H = (EN - 2FM + GL)/(2(EG - F^2))`.
    pub fn eval(&self, u: f64, v: f64) -> MetricSample {
        let inp = [u, v];
        let e = self.e_tape.eval_scalar(&inp);
        let f = self.f_tape.eval_scalar(&inp);
        let g = self.g_tape.eval_scalar(&inp);
        let det_i = self.det_i_tape.eval_scalar(&inp);
        let area_element = det_i.max(0.0).sqrt();

        let n_raw = [
            self.normal_tapes[0].eval_scalar(&inp),
            self.normal_tapes[1].eval_scalar(&inp),
            self.normal_tapes[2].eval_scalar(&inp),
        ];
        let n_norm = (n_raw[0] * n_raw[0] + n_raw[1] * n_raw[1] + n_raw[2] * n_raw[2]).sqrt();
        let n_hat = if n_norm > 1e-15 {
            [n_raw[0] / n_norm, n_raw[1] / n_norm, n_raw[2] / n_norm]
        } else {
            [0.0, 0.0, 0.0]
        };

        let dot_n = |tapes: &[Tape; 3]| -> f64 {
            tapes[0].eval_scalar(&inp) * n_hat[0]
                + tapes[1].eval_scalar(&inp) * n_hat[1]
                + tapes[2].eval_scalar(&inp) * n_hat[2]
        };
        let l = dot_n(&self.r_uu_tapes);
        let m = dot_n(&self.r_uv_tapes);
        let n = dot_n(&self.r_vv_tapes);

        let (gaussian_curvature, mean_curvature) = if det_i.abs() > 1e-15 {
            (
                (l * n - m * m) / det_i,
                (e * n - 2.0 * f * m + g * l) / (2.0 * det_i),
            )
        } else {
            (f64::NAN, f64::NAN)
        };

        MetricSample {
            e,
            f,
            g,
            det_i,
            area_element,
            l,
            m,
            n,
            gaussian_curvature,
            mean_curvature,
        }
    }

    /// Composite 2D midpoint quadrature for total surface area `∬ sqrt(E*G - F^2) du dv`.
    pub fn integrate_surface_area(
        &self,
        u_bounds: (f64, f64),
        v_bounds: (f64, f64),
        nu: usize,
        nv: usize,
    ) -> f64 {
        let nu = nu.max(1);
        let nv = nv.max(1);
        let du = (u_bounds.1 - u_bounds.0) / (nu as f64);
        let dv = (v_bounds.1 - v_bounds.0) / (nv as f64);
        let mut sum = 0.0;
        for iu in 0..nu {
            let u = u_bounds.0 + (iu as f64 + 0.5) * du;
            for iv in 0..nv {
                let v = v_bounds.0 + (iv as f64 + 0.5) * dv;
                let det = self.det_i_tape.eval_scalar(&[u, v]);
                sum += det.max(0.0).sqrt();
            }
        }
        sum * du * dv
    }
}

// ============================================================================
// Part 2: Symbolic Integration
// ============================================================================

fn depends_on(expr: &Expr, var: &str) -> bool {
    match expr {
        Expr::Num(_) => false,
        Expr::Var(s) => s == var,
        Expr::Unary(_, a) => depends_on(a, var),
        Expr::Binary(_, l, r) => depends_on(l, var) || depends_on(r, var),
    }
}

/// Extract affine linear form `a * var + b` where `a` and `b` are independent of `var` and `a != 0`.
fn extract_linear(expr: &Expr, var: &str) -> Option<(Expr, Expr)> {
    match expr {
        Expr::Var(s) if s == var => Some((Expr::num(1.0), Expr::num(0.0))),
        e if !depends_on(e, var) => Some((Expr::num(0.0), e.clone())),
        Expr::Unary(UnaryOp::Neg, inner) => {
            let (a, b) = extract_linear(inner, var)?;
            Some((simplify_numeric(&Expr::neg(a)), simplify_numeric(&Expr::neg(b))))
        }
        Expr::Binary(BinOp::Add, l, r) => {
            let (a1, b1) = extract_linear(l, var)?;
            let (a2, b2) = extract_linear(r, var)?;
            Some((
                simplify_numeric(&Expr::add(a1, a2)),
                simplify_numeric(&Expr::add(b1, b2)),
            ))
        }
        Expr::Binary(BinOp::Sub, l, r) => {
            let (a1, b1) = extract_linear(l, var)?;
            let (a2, b2) = extract_linear(r, var)?;
            Some((
                simplify_numeric(&Expr::sub(a1, a2)),
                simplify_numeric(&Expr::sub(b1, b2)),
            ))
        }
        Expr::Binary(BinOp::Mul, l, r) => {
            if !depends_on(l, var) {
                let (a, b) = extract_linear(r, var)?;
                Some((
                    simplify_numeric(&Expr::mul((**l).clone(), a)),
                    simplify_numeric(&Expr::mul((**l).clone(), b)),
                ))
            } else if !depends_on(r, var) {
                let (a, b) = extract_linear(l, var)?;
                Some((
                    simplify_numeric(&Expr::mul(a, (**r).clone())),
                    simplify_numeric(&Expr::mul(b, (**r).clone())),
                ))
            } else {
                None
            }
        }
        Expr::Binary(BinOp::Div, l, r) if !depends_on(r, var) => {
            let (a, b) = extract_linear(l, var)?;
            Some((
                simplify_numeric(&Expr::div(a, (**r).clone())),
                simplify_numeric(&Expr::div(b, (**r).clone())),
            ))
        }
        _ => None,
    }
}

/// Extract monomial `coeff * var^power` (for products of constants and integer/real powers of `var`).
///
/// The monomial agrees with `expr` wherever `expr` is defined, for either sign of `var`.
fn extract_monomial(expr: &Expr, var: &str) -> Option<(Expr, f64)> {
    match expr {
        e if !depends_on(e, var) => Some((e.clone(), 0.0)),
        Expr::Var(s) if s == var => Some((Expr::num(1.0), 1.0)),
        Expr::Unary(UnaryOp::Neg, inner) => {
            let (c, p) = extract_monomial(inner, var)?;
            Some((simplify_numeric(&Expr::neg(c)), p))
        }
        Expr::Unary(UnaryOp::Square, inner) => {
            let (c, p) = extract_monomial(inner, var)?;
            Some((simplify_numeric(&Expr::sq(c)), 2.0 * p))
        }
        Expr::Binary(BinOp::Pow, base, exp) => {
            if let Expr::Num(k) = exp.as_ref() {
                if k.is_finite() {
                    let (c, p) = extract_monomial(base, var)?;
                    if k.fract() != 0.0 {
                        // (x^2)^0.5 is |x|, not x: an even power hides the sign of the base. A
                        // coefficient may be pulled out of a real power only if it is positive.
                        let even = p != 0.0 && p % 2.0 == 0.0;
                        if even || !matches!(c, Expr::Num(v) if v > 0.0) {
                            return None;
                        }
                    }
                    let c_pow = if c.is_one() {
                        Expr::num(1.0)
                    } else {
                        simplify_numeric(&Expr::pow(c, Expr::num(*k)))
                    };
                    return Some((c_pow, p * (*k)));
                }
            }
            None
        }
        Expr::Binary(BinOp::Mul, l, r) => {
            let (c1, p1) = extract_monomial(l, var)?;
            let (c2, p2) = extract_monomial(r, var)?;
            Some((simplify_numeric(&Expr::mul(c1, c2)), p1 + p2))
        }
        Expr::Binary(BinOp::Div, l, r) => {
            let (c1, p1) = extract_monomial(l, var)?;
            let (c2, p2) = extract_monomial(r, var)?;
            Some((simplify_numeric(&Expr::div(c1, c2)), p1 - p2))
        }
        _ => None,
    }
}

fn integrate_raw(expr: &Expr, var: &str) -> Option<Expr> {
    let expr = simplify_numeric(expr);

    // 1. Constant with respect to `var`: ∫ c dx = c * x
    if !depends_on(&expr, var) {
        return Some(simplify_numeric(&Expr::mul(expr, Expr::var(var))));
    }

    // 2. Variable itself: ∫ x dx = 0.5 * x^2
    if matches!(&expr, Expr::Var(s) if s == var) {
        return Some(simplify_numeric(&Expr::div(
            Expr::pow(Expr::var(var), Expr::num(2.0)),
            Expr::num(2.0),
        )));
    }

    match &expr {
        // 3. Linearity for unary negation
        Expr::Unary(UnaryOp::Neg, a) => {
            let ia = integrate_raw(a, var)?;
            Some(simplify_numeric(&Expr::neg(ia)))
        }
        // 4. Elementary trig / exp / square of linear affine argument `a*x + b`
        Expr::Unary(UnaryOp::Sin, arg) => {
            let (a, _b) = extract_linear(arg, var)?;
            if a.is_zero() {
                return None;
            }
            Some(simplify_numeric(&Expr::div(
                Expr::neg(Expr::unary(UnaryOp::Cos, (**arg).clone())),
                a,
            )))
        }
        Expr::Unary(UnaryOp::Cos, arg) => {
            let (a, _b) = extract_linear(arg, var)?;
            if a.is_zero() {
                return None;
            }
            Some(simplify_numeric(&Expr::div(
                Expr::unary(UnaryOp::Sin, (**arg).clone()),
                a,
            )))
        }
        Expr::Unary(UnaryOp::Exp, arg) => {
            let (a, _b) = extract_linear(arg, var)?;
            if a.is_zero() {
                return None;
            }
            Some(simplify_numeric(&Expr::div(
                Expr::unary(UnaryOp::Exp, (**arg).clone()),
                a,
            )))
        }
        Expr::Unary(UnaryOp::Square, arg) => {
            if let Some((a, _b)) = extract_linear(arg, var) {
                if !a.is_zero() {
                    return Some(simplify_numeric(&Expr::div(
                        Expr::pow((**arg).clone(), Expr::num(3.0)),
                        Expr::mul(Expr::num(3.0), a),
                    )));
                }
            }
            None
        }
        // 5. Linearity for sums & differences
        Expr::Binary(BinOp::Add, l, r) => {
            let il = integrate_raw(l, var)?;
            let ir = integrate_raw(r, var)?;
            Some(simplify_numeric(&Expr::add(il, ir)))
        }
        Expr::Binary(BinOp::Sub, l, r) => {
            let il = integrate_raw(l, var)?;
            let ir = integrate_raw(r, var)?;
            Some(simplify_numeric(&Expr::sub(il, ir)))
        }
        // 6. Constant scaling or monomial products
        Expr::Binary(BinOp::Mul, l, r) => {
            if !depends_on(l, var) {
                let ir = integrate_raw(r, var)?;
                return Some(simplify_numeric(&Expr::mul((**l).clone(), ir)));
            }
            if !depends_on(r, var) {
                let il = integrate_raw(l, var)?;
                return Some(simplify_numeric(&Expr::mul(il, (**r).clone())));
            }
            // Monomial rule: c * x^p
            if let Some((c, p)) = extract_monomial(&expr, var) {
                return integrate_monomial(c, p, var);
            }
            // Distributive expansion of simple polynomial factors: f * (g + h) or (f + g) * h
            if let Expr::Binary(BinOp::Add, rl, rr) = r.as_ref() {
                let expanded = Expr::add(
                    Expr::mul((**l).clone(), (**rl).clone()),
                    Expr::mul((**l).clone(), (**rr).clone()),
                );
                return integrate_raw(&expanded, var);
            }
            if let Expr::Binary(BinOp::Sub, rl, rr) = r.as_ref() {
                let expanded = Expr::sub(
                    Expr::mul((**l).clone(), (**rl).clone()),
                    Expr::mul((**l).clone(), (**rr).clone()),
                );
                return integrate_raw(&expanded, var);
            }
            if let Expr::Binary(BinOp::Add, ll, lr) = l.as_ref() {
                let expanded = Expr::add(
                    Expr::mul((**ll).clone(), (**r).clone()),
                    Expr::mul((**lr).clone(), (**r).clone()),
                );
                return integrate_raw(&expanded, var);
            }
            if let Expr::Binary(BinOp::Sub, ll, lr) = l.as_ref() {
                let expanded = Expr::sub(
                    Expr::mul((**ll).clone(), (**r).clone()),
                    Expr::mul((**lr).clone(), (**r).clone()),
                );
                return integrate_raw(&expanded, var);
            }
            None
        }
        // 7. Division by constant or reciprocal monomial `c / x^k`
        Expr::Binary(BinOp::Div, l, r) => {
            if !depends_on(r, var) {
                if r.is_zero() {
                    return None;
                }
                let il = integrate_raw(l, var)?;
                return Some(simplify_numeric(&Expr::div(il, (**r).clone())));
            }
            if let Some((c, p)) = extract_monomial(&expr, var) {
                return integrate_monomial(c, p, var);
            }
            // c / (a*x + b) -> (c / a) * ln(abs(a*x + b))
            if !depends_on(l, var) {
                if let Some((a, _b)) = extract_linear(r, var) {
                    if !a.is_zero() {
                        return Some(simplify_numeric(&Expr::mul(
                            Expr::div((**l).clone(), a),
                            Expr::unary(UnaryOp::Ln, Expr::unary(UnaryOp::Abs, (**r).clone())),
                        )));
                    }
                }
            }
            None
        }
        // 8. Power rule for affine base `(a*x + b)^n`
        Expr::Binary(BinOp::Pow, base, exp) => {
            if let Expr::Num(n) = exp.as_ref() {
                if n.is_finite() {
                    if let Some((a, _b)) = extract_linear(base, var) {
                        if !a.is_zero() {
                            if (*n + 1.0).abs() < 1e-12 {
                                return Some(simplify_numeric(&Expr::div(
                                    Expr::unary(
                                        UnaryOp::Ln,
                                        Expr::unary(UnaryOp::Abs, (**base).clone()),
                                    ),
                                    a,
                                )));
                            }
                            let np1 = n + 1.0;
                            return Some(simplify_numeric(&Expr::div(
                                Expr::pow((**base).clone(), Expr::num(np1)),
                                Expr::mul(Expr::num(np1), a),
                            )));
                        }
                    }
                }
            }
            if let Some((c, p)) = extract_monomial(&expr, var) {
                return integrate_monomial(c, p, var);
            }
            None
        }
        _ => None,
    }
}

fn integrate_monomial(coeff: Expr, power: f64, var: &str) -> Option<Expr> {
    if !power.is_finite() {
        return None;
    }
    if (power + 1.0).abs() < 1e-12 {
        Some(simplify_numeric(&Expr::mul(
            coeff,
            Expr::unary(UnaryOp::Ln, Expr::unary(UnaryOp::Abs, Expr::var(var))),
        )))
    } else {
        let np1 = power + 1.0;
        Some(simplify_numeric(&Expr::div(
            Expr::mul(coeff, Expr::pow(Expr::var(var), Expr::num(np1))),
            Expr::num(np1),
        )))
    }
}

/// Symbolic integration `∫ expr d(var)` with a numerical check.
///
/// Computes an elementary closed-form antiderivative `F` and compares `∂F/∂var` with `expr` at
/// fixed probe points, using both `differentiate` and forward-mode AD (`Tape::eval_dual`). The
/// probes cover negative and positive values of `var` and two sign patterns of the parameters.
/// The two sides must agree at every probe where `expr` is finite, and there must be at least
/// three of them. The check can reject wrong results but does not prove a result correct.
///
/// Returns `None` if no supported closed form exists or the check fails.
pub fn integrate_verified(expr: &Expr, var: &str) -> Option<Expr> {
    let antideriv = integrate_raw(expr, var)?;
    derivative_matches_at_probes(&antideriv, expr, var).then_some(antideriv)
}

/// Whether `d(antideriv)/d(var)` agrees with `expr` at all probe points where `expr` is finite, of
/// which there must be at least three.
fn derivative_matches_at_probes(antideriv: &Expr, expr: &Expr, var: &str) -> bool {
    let sym_deriv = differentiate(antideriv, var);

    // Collect union of all free variables across expr, antideriv, and sym_deriv, ensuring `var` is included.
    let mut vars = expr.free_vars();
    for v in antideriv.free_vars().into_iter().chain(sym_deriv.free_vars()) {
        if !vars.contains(&v) {
            vars.push(v);
        }
    }
    if !vars.iter().any(|v| v == var) {
        vars.push(var.to_string());
    }
    vars.sort();
    let Some(var_idx) = vars.iter().position(|v| v == var) else { return false };
    let var_refs: Vec<&str> = vars.iter().map(|s| s.as_str()).collect();

    let orig_tape = Tape::compile(expr, &var_refs);
    let anti_tape = Tape::compile(antideriv, &var_refs);
    let diff_tape = Tape::compile(&sym_deriv, &var_refs);

    const MAGNITUDES: [f64; 5] = [0.37, 0.91, 1.43, 2.17, 2.83];
    let mut verified_count = 0usize;

    for (pi, magnitude) in MAGNITUDES.into_iter().enumerate() {
        for (x_val, alternate) in [
            (magnitude, false),
            (-magnitude, false),
            (magnitude, true),
            (-magnitude, true),
        ] {
            let inputs: Vec<f64> = (0..vars.len())
                .map(|vi| {
                    if vi == var_idx {
                        return x_val;
                    }
                    let value = 1.13 + 0.37 * (vi as f64) + 0.11 * (pi as f64);
                    if alternate && (vi + pi) % 2 == 0 { -value } else { value }
                })
                .collect();
            let target = orig_tape.eval_scalar(&inputs);
            if !target.is_finite() {
                continue;
            }
            let sym_d = diff_tape.eval_scalar(&inputs);
            let dual_d = anti_tape.eval_dual(&inputs, var_idx).der;
            let tol = 1e-8 * (1.0 + target.abs());
            // Written so that a NaN derivative fails.
            let agrees = (target - sym_d).abs() <= tol && (target - dual_d).abs() <= tol;
            if !agrees {
                return false;
            }
            verified_count += 1;
        }
    }

    verified_count >= 3
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::parser::parse_expr;

    #[test]
    fn unit_sphere_first_fundamental_form_curvature_and_area() {
        // r(u, v) = (sin(u)*cos(v), sin(u)*sin(v), cos(u))
        let sphere = ParametricSurface3D::new(
            parse_expr("sin(u) * cos(v)").unwrap(),
            parse_expr("sin(u) * sin(v)").unwrap(),
            parse_expr("cos(u)").unwrap(),
            "u",
            "v",
        );
        let (_form, metric) = sphere.compile_metric();

        for &(u, v) in &[(0.4, 0.7), (1.0, 2.1), (1.57079632679, 0.0), (2.3, 4.5)] {
            let s = metric.eval(u, v);
            assert!((s.e - 1.0).abs() < 1e-12, "expected E=1, got {}", s.e);
            assert!(s.f.abs() < 1e-12, "expected F=0, got {}", s.f);
            let sin2 = u.sin() * u.sin();
            assert!((s.g - sin2).abs() < 1e-12, "expected G=sin^2(u), got {}", s.g);
            assert!((s.det_i - sin2).abs() < 1e-12, "expected det_I=sin^2(u), got {}", s.det_i);
            assert!(
                (s.gaussian_curvature - 1.0).abs() < 1e-11,
                "expected Gaussian curvature K=1, got {}",
                s.gaussian_curvature
            );
            assert!(
                (s.mean_curvature.abs() - 1.0).abs() < 1e-11,
                "expected |H|=1, got {}",
                s.mean_curvature
            );
        }

        let area = metric.integrate_surface_area(
            (0.0, std::f64::consts::PI),
            (0.0, std::f64::consts::TAU),
            128,
            128,
        );
        let exact = 4.0 * std::f64::consts::PI;
        assert!(
            (area - exact).abs() / exact < 1e-4,
            "sphere area mismatch: got {}, exact {}",
            area,
            exact
        );
    }

    #[test]
    fn torus_metric_tensor_gaussian_curvature_and_area() {
        // Torus with R = 3, r = 1: r(u, v) = ((3 + cos(u))*cos(v), (3 + cos(u))*sin(v), sin(u))
        let torus = ParametricSurface3D::new(
            parse_expr("(3 + cos(u)) * cos(v)").unwrap(),
            parse_expr("(3 + cos(u)) * sin(v)").unwrap(),
            parse_expr("sin(u)").unwrap(),
            "u",
            "v",
        );
        let (_form, metric) = torus.compile_metric();

        for &(u, v) in &[(0.0, 0.5), (1.1, 2.0), (std::f64::consts::PI, 1.2), (4.2, 5.1)] {
            let s = metric.eval(u, v);
            let ring = 3.0 + u.cos();
            let expected_k = u.cos() / ring;
            assert!((s.e - 1.0).abs() < 1e-12, "torus E={}", s.e);
            assert!(s.f.abs() < 1e-12, "torus F={}", s.f);
            assert!((s.g - ring * ring).abs() < 1e-12, "torus G={}", s.g);
            assert!((s.det_i - ring * ring).abs() < 1e-12, "torus det_I={}", s.det_i);
            assert!(
                (s.gaussian_curvature - expected_k).abs() < 1e-11,
                "torus K={} vs expected {}",
                s.gaussian_curvature,
                expected_k
            );
        }

        let area = metric.integrate_surface_area(
            (0.0, std::f64::consts::TAU),
            (0.0, std::f64::consts::TAU),
            96,
            96,
        );
        let exact = 4.0 * std::f64::consts::PI * std::f64::consts::PI * 3.0 * 1.0;
        assert!(
            (area - exact).abs() / exact < 1e-6,
            "torus area mismatch: got {}, exact {}",
            area,
            exact
        );
    }

    #[test]
    fn hyperbolic_paraboloid_negative_gaussian_curvature() {
        // r(u, v) = (u, v, u * v) -> E = 1 + v^2, F = u*v, G = 1 + u^2, K = -1 / (1 + u^2 + v^2)^2
        let saddle = ParametricSurface3D::new(
            parse_expr("u").unwrap(),
            parse_expr("v").unwrap(),
            parse_expr("u * v").unwrap(),
            "u",
            "v",
        );
        let (_form, metric) = saddle.compile_metric();
        let s = metric.eval(0.5, -1.2);
        let det_expected = 1.0 + 0.25 + 1.44;
        assert!((s.e - (1.0 + 1.44)).abs() < 1e-12);
        assert!((s.f - (-0.6)).abs() < 1e-12);
        assert!((s.g - (1.0 + 0.25)).abs() < 1e-12);
        assert!((s.det_i - det_expected).abs() < 1e-12);
        assert!((s.gaussian_curvature - (-1.0 / (det_expected * det_expected))).abs() < 1e-12);
    }

    #[test]
    fn integrate_verified_polynomials_and_parametric_linearity() {
        let cases = [
            "3 * x^2 + 2 * x - 5",
            "x^4 - 7 * x^3 + x + 12",
            "a * x^2 + b * x + c",
            "(2 * x + 1) * x",
            "1 / x + 4 * x^2",
        ];
        for src in cases {
            let e = parse_expr(src).unwrap();
            let anti = integrate_verified(&e, "x")
                .unwrap_or_else(|| panic!("expected verified antiderivative for `{}`", src));
            let vars = anti.free_vars();
            assert!(vars.contains(&"x".to_string()));
        }
    }

    #[test]
    fn integrate_verified_trig_and_exponential_compositions() {
        let cases = [
            "sin(3 * x)",
            "cos(2 * x + 1)",
            "exp(-2 * x)",
            "2 * sin(3 * x) - 5 * cos(4 * x) + 3 * exp(0.5 * x)",
            "a * sin(b * x) + c * exp(k * x)",
        ];
        for src in cases {
            let e = parse_expr(src).unwrap();
            let anti = integrate_verified(&e, "x")
                .unwrap_or_else(|| panic!("expected verified antiderivative for `{}`", src));
            // Independent check via Fundamental Theorem of Calculus on [0.2, 1.4]
            let mut vars = e.free_vars();
            if !vars.contains(&"x".to_string()) {
                vars.push("x".to_string());
            }
            vars.sort();
            let x_idx = vars.iter().position(|v| v == "x").unwrap();
            let var_refs: Vec<&str> = vars.iter().map(|s| s.as_str()).collect();
            let f_tape = Tape::compile(&e, &var_refs);
            let big_f_tape = Tape::compile(&anti, &var_refs);

            let mut p_a = vec![1.5f64; vars.len()];
            let mut p_b = vec![1.5f64; vars.len()];
            p_a[x_idx] = 0.2;
            p_b[x_idx] = 1.4;
            let exact_def = big_f_tape.eval_scalar(&p_b) - big_f_tape.eval_scalar(&p_a);

            // Composite Simpson's rule with 200 panels
            let n = 200usize;
            let h = (1.4 - 0.2) / (n as f64);
            let mut simp = 0.0;
            for i in 0..=n {
                let mut pt = p_a.clone();
                pt[x_idx] = 0.2 + (i as f64) * h;
                let w = if i == 0 || i == n {
                    1.0
                } else if i % 2 == 1 {
                    4.0
                } else {
                    2.0
                };
                simp += w * f_tape.eval_scalar(&pt);
            }
            simp *= h / 3.0;
            assert!(
                (exact_def - simp).abs() < 1e-7 * (1.0 + exact_def.abs()),
                "FTC mismatch for `{}`: exact_def={} vs simpson={}",
                src,
                exact_def,
                simp
            );
        }
    }

    #[test]
    fn antiderivatives_hold_for_both_signs_of_the_variable() {
        // Two independent defences: the monomial rule refuses to drop the sign, and the probes
        // reject x^2/2 as an antiderivative of |x| although it is right for x > 0.
        let e = |s: &str| parse_expr(s).unwrap();
        assert!(extract_monomial(&e("(x^2)^0.5"), "x").is_none());
        assert!(!derivative_matches_at_probes(&e("x^2 / 2"), &e("(x^2)^0.5"), "x"));
        assert!(derivative_matches_at_probes(&e("x * abs(x) / 2"), &e("(x^2)^0.5"), "x"));
        // The same for the sign of a parameter.
        assert!(!derivative_matches_at_probes(&e("a * x"), &e("abs(a)"), "x"));
        // The integrand is |x|; x^2/2 is an antiderivative only for x > 0.
        for src in ["(x^2)^0.5", "(x^4)^0.25", "sq(x)^1.5 / x"] {
            assert_eq!(integrate_verified(&parse_expr(src).unwrap(), "x"), None, "{}", src);
        }
        for src in ["(x^3)^2", "(x^0.5)^3", "x^(-2)", "1 / (2 * x + 1)", "(4 * x)^0.5", "a / x"] {
            let e = parse_expr(src).unwrap();
            let anti = integrate_verified(&e, "x").unwrap_or_else(|| panic!("no result for {}", src));
            let f = Tape::compile(&e, &["a", "x"]);
            let g = Tape::compile(&anti, &["a", "x"]);
            for x in [-1.9, -0.6, 0.8, 2.4] {
                let want = f.eval_scalar(&[0.7, x]);
                if want.is_finite() {
                    let got = g.eval_dual(&[0.7, x], 1).der;
                    assert!((got - want).abs() < 1e-10 * (1.0 + want.abs()), "{} at {}", src, x);
                }
            }
        }
    }

    #[test]
    fn integrate_verified_rejects_non_elementary_integrands() {
        for src in ["exp(-x^2)", "sin(x^2)", "cos(exp(x))"] {
            let e = parse_expr(src).unwrap();
            assert!(
                integrate_verified(&e, "x").is_none(),
                "non-elementary `{}` should return None",
                src
            );
        }
    }
}
