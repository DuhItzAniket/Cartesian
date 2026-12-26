//! Bounded Levenberg-Marquardt solver for direct manipulation of curve parameters.
//!
//! Given a tape `F(x, y, p_0, ..., p_{k-1})` and points `(x_i, y_i)` that the curve `F = 0` should
//! pass through, the solver minimises
//!
//! ```text
//! sum_i F(x_i, y_i, p)^2 + sum_j w_j (p_j - m_j)^2    subject to  lower_j <= p_j <= upper_j,
//! ```
//!
//! where the second sum collects optional Gaussian priors and any parameter may be locked. It is a
//! projected Levenberg-Marquardt method: parameters at a bound whose gradient points outward are
//! held fixed, the damped linear least-squares problem for the others is solved by Householder QR,
//! the step is projected onto the box, and the damping is adapted from the ratio of actual to
//! predicted reduction. It finds a local minimiser; nothing is claimed about global optimality.

use abscissa::{Expr, Tape};

/// Penalty `weight * (p - mean)^2` added to the objective.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Prior {
    pub mean: f64,
    /// Non-negative; the inverse variance of a Gaussian prior in units where residuals have
    /// variance one.
    pub weight: f64,
}

/// Constraints and stopping rules. An empty vector means "no constraint of this kind"; otherwise
/// its length must equal the number of parameters.
#[derive(Debug, Clone)]
pub struct SolverOptions {
    pub locked: Vec<bool>,
    pub lower: Vec<f64>,
    pub upper: Vec<f64>,
    pub priors: Vec<Option<Prior>>,
    pub max_iters: usize,
    /// Stop once the objective is at most this value.
    pub objective_tol: f64,
    /// Stop once the cosine of the angle between the residual vector and every free column of the
    /// Jacobian is at most this value.
    pub gradient_tol: f64,
}

impl Default for SolverOptions {
    fn default() -> Self {
        Self {
            locked: Vec::new(),
            lower: Vec::new(),
            upper: Vec::new(),
            priors: Vec::new(),
            max_iters: 100,
            objective_tol: 1e-24,
            gradient_tol: 1e-12,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Termination {
    /// The objective reached `objective_tol`.
    ObjectiveTolerance,
    /// First-order optimality on the box, to `gradient_tol`.
    Stationary,
    /// No step large enough to change the parameters reduces the objective.
    NoProgress,
    IterationLimit,
}

#[derive(Debug, Clone, PartialEq)]
pub enum SolverError {
    /// A constraint vector, or the tape, does not match the number of parameters.
    LengthMismatch(&'static str),
    /// `lower > upper`, a NaN bound, or a negative or non-finite prior.
    InvalidConstraint(usize),
    /// The residual or its Jacobian is not finite at the (projected) starting point.
    NonFiniteStart,
}

impl std::fmt::Display for SolverError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            SolverError::LengthMismatch(what) => write!(f, "length of `{}` does not match the parameters", what),
            SolverError::InvalidConstraint(j) => write!(f, "invalid bounds or prior for parameter {}", j),
            SolverError::NonFiniteStart => write!(f, "the residual is not finite at the starting point"),
        }
    }
}

impl std::error::Error for SolverError {}

#[derive(Debug, Clone)]
pub struct SolverReport {
    pub params: Vec<f64>,
    /// `sum_i F(x_i, y_i, p)^2`, without the priors.
    pub residual_norm_sq: f64,
    /// `sum_j w_j (p_j - m_j)^2`.
    pub prior_penalty: f64,
    /// Linear systems solved, including those whose step was rejected.
    pub iterations: usize,
    pub termination: Termination,
    /// Parameters held at a bound by the optimality conditions at the solution.
    pub active_bounds: Vec<bool>,
}

/// Minimiser of `|A x - b|` for a full-rank `m x n` matrix stored by rows, by Householder QR.
/// `None` if a diagonal entry of `R` vanishes or is not finite.
fn least_squares(a: &mut [Vec<f64>], b: &mut [f64], n: usize) -> Option<Vec<f64>> {
    let m = a.len();
    for k in 0..n {
        let scale = (k..m).fold(0.0f64, |s, i| s.max(a[i][k].abs()));
        if scale == 0.0 || !scale.is_finite() {
            return None;
        }
        let norm = scale * (k..m).map(|i| (a[i][k] / scale).powi(2)).sum::<f64>().sqrt();
        let alpha = if a[k][k] > 0.0 { -norm } else { norm };
        // Reflector v = x - alpha e_k, normalised so that v_k = 1.
        let vk = a[k][k] - alpha;
        let beta = -vk / alpha;
        for row in a.iter_mut().skip(k + 1) {
            row[k] /= vk;
        }
        for j in k + 1..n {
            let s = beta * (a[k][j] + (k + 1..m).map(|i| a[i][k] * a[i][j]).sum::<f64>());
            a[k][j] -= s;
            for row in a.iter_mut().skip(k + 1) {
                row[j] -= s * row[k];
            }
        }
        let s = beta * (b[k] + (k + 1..m).map(|i| a[i][k] * b[i]).sum::<f64>());
        b[k] -= s;
        for i in k + 1..m {
            b[i] -= s * a[i][k];
        }
        a[k][k] = alpha;
    }
    let mut x = vec![0.0; n];
    for i in (0..n).rev() {
        let s: f64 = (i + 1..n).map(|j| a[i][j] * x[j]).sum();
        x[i] = (b[i] - s) / a[i][i];
    }
    x.iter().all(|v| v.is_finite()).then_some(x)
}

struct Problem<'a> {
    tape: &'a Tape,
    points: &'a [(f64, f64)],
    /// `(parameter, prior)` for priors on free parameters.
    priors: Vec<(usize, Prior)>,
    free: Vec<usize>,
}

impl Problem<'_> {
    fn inputs(&self, point: (f64, f64), params: &[f64]) -> Vec<f64> {
        let mut v = Vec::with_capacity(2 + params.len());
        v.extend([point.0, point.1]);
        v.extend_from_slice(params);
        v
    }

    /// Data residuals followed by the scaled prior residuals.
    fn residuals(&self, params: &[f64]) -> Vec<f64> {
        let data = self.points.iter().map(|&p| self.tape.eval_scalar(&self.inputs(p, params)));
        let prior = self.priors.iter().map(|&(j, p)| p.weight.sqrt() * (params[j] - p.mean));
        data.chain(prior).collect()
    }

    /// Rows of the Jacobian with respect to the free parameters, by forward differentiation.
    fn jacobian(&self, params: &[f64]) -> Vec<Vec<f64>> {
        let data = self.points.iter().map(|&p| {
            let inputs = self.inputs(p, params);
            self.free.iter().map(|&j| self.tape.eval_dual(&inputs, 2 + j).der).collect::<Vec<f64>>()
        });
        let prior = self.priors.iter().map(|&(j, p)| {
            self.free.iter().map(|&f| if f == j { p.weight.sqrt() } else { 0.0 }).collect()
        });
        data.chain(prior).collect()
    }
}

fn norm_sq(v: &[f64]) -> f64 {
    v.iter().map(|x| x * x).sum()
}

fn all_finite(rows: &[Vec<f64>]) -> bool {
    rows.iter().flatten().all(|v| v.is_finite())
}

fn check_len(len: usize, k: usize, what: &'static str) -> Result<(), SolverError> {
    if len == 0 || len == k { Ok(()) } else { Err(SolverError::LengthMismatch(what)) }
}

/// Fit the parameters of `tape` (inputs `x, y, p_0, ..., p_{k-1}`) to `points`; see the module
/// documentation. The starting point is projected onto the box first. A locked parameter keeps
/// its initial value even if that violates its bounds, and its prior is ignored.
pub fn solve_constrained(
    tape: &Tape,
    points: &[(f64, f64)],
    initial: &[f64],
    opts: &SolverOptions,
) -> Result<SolverReport, SolverError> {
    let k = initial.len();
    if tape.var_names.len() != k + 2 {
        return Err(SolverError::LengthMismatch("initial"));
    }
    check_len(opts.locked.len(), k, "locked")?;
    check_len(opts.lower.len(), k, "lower")?;
    check_len(opts.upper.len(), k, "upper")?;
    check_len(opts.priors.len(), k, "priors")?;
    let lower = |j: usize| opts.lower.get(j).copied().unwrap_or(f64::NEG_INFINITY);
    let upper = |j: usize| opts.upper.get(j).copied().unwrap_or(f64::INFINITY);
    let free: Vec<usize> = (0..k).filter(|&j| !opts.locked.get(j).copied().unwrap_or(false)).collect();
    let mut priors = Vec::new();
    for &j in &free {
        let ordered = lower(j) <= upper(j);
        let prior = opts.priors.get(j).copied().flatten();
        let prior_ok = prior.is_none_or(|p| p.mean.is_finite() && p.weight.is_finite() && p.weight >= 0.0);
        if !ordered || !prior_ok {
            return Err(SolverError::InvalidConstraint(j));
        }
        priors.extend(prior.map(|p| (j, p)));
    }
    let problem = Problem { tape, points, priors, free };
    let free = &problem.free;

    let mut params = initial.to_vec();
    for &j in free {
        params[j] = params[j].clamp(lower(j), upper(j));
    }
    let mut r = problem.residuals(&params);
    let mut cost = norm_sq(&r);
    let mut jac = problem.jacobian(&params);
    if !cost.is_finite() || !all_finite(&jac) {
        return Err(SolverError::NonFiniteStart);
    }

    let mut lambda = 1e-3;
    let mut growth = 2.0;
    let mut scale = vec![0.0f64; free.len()];
    let mut active = vec![false; k];
    let mut iterations = 0;
    let mut termination = Termination::IterationLimit;

    loop {
        // Active set and first-order optimality at the current point.
        let mut moving = Vec::new();
        let mut stationary = true;
        active.fill(false);
        for (s, &j) in free.iter().enumerate() {
            let col = jac.iter().map(|row| row[s] * row[s]).sum::<f64>().sqrt();
            let grad: f64 = jac.iter().zip(&r).map(|(row, ri)| row[s] * ri).sum();
            scale[s] = scale[s].max(col);
            let outward = (params[j] <= lower(j) && grad > 0.0) || (params[j] >= upper(j) && grad < 0.0);
            if outward || lower(j) == upper(j) {
                active[j] = true;
            } else {
                moving.push(s);
                stationary &= grad.abs() <= opts.gradient_tol * col * cost.sqrt();
            }
        }
        if cost <= opts.objective_tol {
            termination = Termination::ObjectiveTolerance;
            break;
        }
        if stationary {
            termination = Termination::Stationary;
            break;
        }

        // Increase the damping until a step is accepted.
        let mut accepted = false;
        while iterations < opts.max_iters {
            iterations += 1;
            let mut a: Vec<Vec<f64>> =
                jac.iter().map(|row| moving.iter().map(|&s| row[s]).collect()).collect();
            let mut b: Vec<f64> = r.iter().map(|v| -v).collect();
            for (i, &s) in moving.iter().enumerate() {
                let mut row = vec![0.0; moving.len()];
                row[i] = f64::sqrt(lambda) * if scale[s] > 0.0 { scale[s] } else { 1.0 };
                a.push(row);
                b.push(0.0);
            }
            let mut candidate = params.clone();
            if let Some(step) = least_squares(&mut a, &mut b, moving.len()) {
                for (&s, d) in moving.iter().zip(step) {
                    let j = free[s];
                    candidate[j] = (params[j] + d).clamp(lower(j), upper(j));
                }
            }
            if candidate == params {
                if lambda > 1e-8 && growth <= 2.0 {
                    // The step may vanish only because of the damping.
                    lambda *= 1e-3;
                    growth *= 2.0;
                    continue;
                }
                termination = Termination::NoProgress;
                break;
            }
            let predicted = {
                let model = jac.iter().zip(&r).map(|(row, ri)| {
                    ri + free.iter().zip(row).map(|(&j, a)| a * (candidate[j] - params[j])).sum::<f64>()
                });
                cost - model.map(|v| v * v).sum::<f64>()
            };
            let r_new = problem.residuals(&candidate);
            let cost_new = norm_sq(&r_new);
            let ratio = (cost - cost_new) / predicted;
            if cost_new.is_finite() && cost_new < cost && predicted > 0.0 && ratio > 1e-4 {
                let jac_new = problem.jacobian(&candidate);
                if all_finite(&jac_new) {
                    params = candidate;
                    r = r_new;
                    cost = cost_new;
                    jac = jac_new;
                    lambda = (lambda * (1.0 - (2.0 * ratio - 1.0).powi(3)).max(1.0 / 3.0)).max(1e-16);
                    growth = 2.0;
                    accepted = true;
                    break;
                }
            }
            lambda *= growth;
            growth *= 2.0;
        }
        if !accepted {
            break;
        }
    }

    let data = norm_sq(&r[..points.len()]);
    Ok(SolverReport {
        params,
        residual_norm_sq: data,
        prior_penalty: norm_sq(&r[points.len()..]),
        iterations,
        termination,
        active_bounds: active,
    })
}

/// `expr` with the named parameters replaced by numbers, for displaying the curve after a drag.
/// The text form of the result parses back to an expression with the same values. A negative number
/// is therefore written as a negation: `-3 ^ 2` would be read as `-(3^2)`.
///
/// # Panics
///
/// Panics if `names` and `values` differ in length.
pub fn bind_parameters(expr: &Expr, names: &[&str], values: &[f64]) -> Expr {
    assert_eq!(names.len(), values.len(), "one value per parameter");
    let literal = |v: f64| if v < 0.0 { Expr::neg(Expr::num(-v)) } else { Expr::num(v) };
    names.iter().zip(values).fold(expr.clone(), |e, (name, &v)| e.substitute(name, &literal(v)))
}

#[cfg(test)]
mod tests {
    use super::*;
    use abscissa::{parse_expr, parse_implicit};

    fn compile(src: &str, params: &[&str]) -> Tape {
        let vars: Vec<&str> = ["x", "y"].iter().chain(params).copied().collect();
        Tape::compile(&parse_implicit(src).unwrap(), &vars)
    }

    /// Points `(x, f(x))` of an explicit expression with given parameter values.
    fn curve_points(src: &str, params: &[&str], values: &[f64], xs: impl Iterator<Item = f64>) -> Vec<(f64, f64)> {
        let vars: Vec<&str> = std::iter::once("x").chain(params.iter().copied()).collect();
        let tape = Tape::compile(&parse_expr(src).unwrap(), &vars);
        xs.map(|x| {
            let inputs: Vec<f64> = std::iter::once(x).chain(values.iter().copied()).collect();
            (x, tape.eval_scalar(&inputs))
        })
        .collect()
    }

    #[test]
    fn bound_constrained_line_fit_matches_the_closed_form() {
        // y = a x + b through (0,0), (1,3), (2,4), (3,9) has the free solution a = 2.8, b = -0.2.
        // With a <= 2 the minimiser is a = 2 and b = mean(y - 2 x) = 1.
        let tape = compile("y = a * x + b", &["a", "b"]);
        let pts = [(0.0, 0.0), (1.0, 3.0), (2.0, 4.0), (3.0, 9.0)];
        let free = solve_constrained(&tape, &pts, &[0.0, 0.0], &SolverOptions::default()).unwrap();
        assert!((free.params[0] - 2.8).abs() < 1e-9 && (free.params[1] + 0.2).abs() < 1e-9, "{:?}", free);
        assert_eq!(free.termination, Termination::Stationary);

        let opts = SolverOptions { upper: vec![2.0, f64::INFINITY], ..Default::default() };
        let s = solve_constrained(&tape, &pts, &[5.0, 7.0], &opts).unwrap();
        assert_eq!(s.params[0], 2.0);
        assert!((s.params[1] - 1.0).abs() < 1e-9, "{:?}", s);
        assert_eq!(s.active_bounds, [true, false]);
        assert!((s.residual_norm_sq - 6.0).abs() < 1e-9);
    }

    #[test]
    fn prior_matches_the_closed_form_and_selects_among_exact_fits() {
        // One point and one parameter: minimise (3 - 2 a)^2 + w (a - m)^2 at a = (6 + w m) / (4 + w).
        let tape = compile("y = a * x", &["a"]);
        let (w, m) = (5.0, -1.0);
        let opts = SolverOptions { priors: vec![Some(Prior { mean: m, weight: w })], ..Default::default() };
        let s = solve_constrained(&tape, &[(2.0, 3.0)], &[0.0], &opts).unwrap();
        let a = (6.0 + w * m) / (4.0 + w);
        assert!((s.params[0] - a).abs() < 1e-10);
        assert!((s.prior_penalty - w * (a - m) * (a - m)).abs() < 1e-9);

        // Two parameters, one handle: every (a, b) with 2 a + b = 3 fits. A weak prior centred at
        // (1, 0) selects the nearest point of that line, (1.4, 0.2).
        let tape = compile("y = a * x + b", &["a", "b"]);
        let prior = |mean| Some(Prior { mean, weight: 1e-8 });
        let opts = SolverOptions { priors: vec![prior(1.0), prior(0.0)], ..Default::default() };
        let s = solve_constrained(&tape, &[(2.0, 3.0)], &[10.0, -10.0], &opts).unwrap();
        assert!((s.params[0] - 1.4).abs() < 1e-6 && (s.params[1] - 0.2).abs() < 1e-6, "{:?}", s);
    }

    #[test]
    fn constrained_conic_drag_converges() {
        // Conic a x^2 + b x y + c y^2 + d x + e y = 1 through five points of an ellipse with
        // parameters inside the bounds; then with b locked to 0 and an axis-aligned target.
        let src = "a * x^2 + b * x * y + c * y^2 + d * x + e * y - 1";
        let names = ["a", "b", "c", "d", "e"];
        let tape = compile(src, &names);
        let on_ellipse = |t: f64, tilt: f64| {
            let (u, v) = (2.0 * t.cos(), 0.8 * t.sin());
            (0.1 + u * tilt.cos() - v * tilt.sin(), -0.2 + u * tilt.sin() + v * tilt.cos())
        };
        let pts: Vec<_> = (0..5).map(|i| on_ellipse(0.4 + 1.2 * i as f64, 0.5)).collect();
        let opts = SolverOptions {
            lower: vec![0.0, -3.0, 0.0, -3.0, -3.0],
            upper: vec![3.0; 5],
            ..Default::default()
        };
        let start = [1.0, 0.0, 1.0, 0.0, 0.0];
        let s = solve_constrained(&tape, &pts, &start, &opts).unwrap();
        assert!(s.residual_norm_sq < 1e-16, "{:?}", s);
        assert!(4.0 * s.params[0] * s.params[2] > s.params[1] * s.params[1], "not an ellipse: {:?}", s);

        let pts: Vec<_> = (0..4).map(|i| on_ellipse(0.4 + 1.5 * i as f64, 0.0)).collect();
        let opts = SolverOptions { locked: vec![false, true, false, false, false], ..opts };
        let s = solve_constrained(&tape, &pts, &start, &opts).unwrap();
        assert!(s.residual_norm_sq < 1e-16 && s.params[1] == 0.0, "{:?}", s);
    }

    #[test]
    fn sixteen_parameter_spline_drag_converges() {
        // Cubic spline in the truncated power basis: 4 polynomial coefficients and 12 interior
        // knots. Sixteen handles determine it; one handle is then dragged.
        let mut names = vec!["c0".to_string(), "c1".into(), "c2".into(), "c3".into()];
        let mut src = "c0 + c1 * x + c2 * x^2 + c3 * x^3".to_string();
        for i in 1..=12 {
            src.push_str(&format!(" + k{} * max(x - {}, 0)^3", i, 0.5 * i as f64));
            names.push(format!("k{}", i));
        }
        let names: Vec<&str> = names.iter().map(String::as_str).collect();
        assert_eq!(names.len(), 16);
        let tape = compile(&format!("y = {}", src), &names);
        let mut handles: Vec<(f64, f64)> = (0..16).map(|i| 6.5 * i as f64 / 15.0).map(|x| (x, x.sin())).collect();
        let opts = SolverOptions { lower: vec![-500.0; 16], upper: vec![500.0; 16], ..Default::default() };
        let fit = solve_constrained(&tape, &handles, &[0.0; 16], &opts).unwrap();
        assert!(fit.residual_norm_sq < 1e-16, "{:?}", fit);
        handles[7].1 += 0.75;
        let dragged = solve_constrained(&tape, &handles, &fit.params, &opts).unwrap();
        assert!(dragged.residual_norm_sq < 1e-16, "{:?}", dragged);
        assert!(dragged.active_bounds.iter().all(|a| !a));
        assert!((dragged.params[8] - fit.params[8]).abs() > 1e-3);
    }

    #[test]
    fn sixteen_parameter_trigonometric_drag_converges() {
        // y = c + sum_{i=1..5} a_i sin(w_i x + p_i), with bounds that keep the frequencies apart.
        let mut names = vec!["c".to_string()];
        let mut src = "c".to_string();
        let mut truth = vec![0.3];
        let mut start = vec![0.0];
        let (mut lower, mut upper) = (vec![-2.0], vec![2.0]);
        for i in 1..=5 {
            src.push_str(&format!(" + a{i} * sin(w{i} * x + p{i})"));
            names.extend([format!("a{i}"), format!("w{i}"), format!("p{i}")]);
            let n = i as f64;
            truth.extend([1.0 / n, n + 0.05, 0.2 * n - 0.5]);
            start.extend([0.8 / n, n, 0.2 * n - 0.4]);
            lower.extend([0.0, n - 0.4, -3.0]);
            upper.extend([2.0, n + 0.4, 3.0]);
        }
        let names: Vec<&str> = names.iter().map(String::as_str).collect();
        assert_eq!(names.len(), 16);
        let pts = curve_points(&src, &names, &truth, (0..48).map(|i| 6.0 * i as f64 / 47.0));
        let tape = compile(&format!("y = {}", src), &names);
        let opts = SolverOptions { lower, upper, ..Default::default() };
        let s = solve_constrained(&tape, &pts, &start, &opts).unwrap();
        assert!(s.residual_norm_sq < 1e-16, "{:?}", s);
        for (p, t) in s.params.iter().zip(&truth) {
            assert!((p - t).abs() < 1e-6, "{:?}", s);
        }
    }

    #[test]
    fn iterates_stay_in_the_box_and_invalid_input_is_rejected() {
        // ln(a) is undefined for a <= 0; the bound keeps the search in the domain.
        let tape = compile("y = ln(a) * x", &["a"]);
        let opts = SolverOptions { lower: vec![1e-6], upper: vec![10.0], ..Default::default() };
        let s = solve_constrained(&tape, &[(1.0, -3.0), (2.0, -6.0)], &[9.0], &opts).unwrap();
        assert!((s.params[0] - (-3.0f64).exp()).abs() < 1e-9, "{:?}", s);
        let none = SolverOptions::default();
        assert_eq!(solve_constrained(&tape, &[(1.0, 0.0)], &[-1.0], &none).unwrap_err(), SolverError::NonFiniteStart);
        let bad = SolverOptions { lower: vec![1.0], upper: vec![0.0], ..Default::default() };
        assert_eq!(solve_constrained(&tape, &[(1.0, 0.0)], &[1.0], &bad).unwrap_err(), SolverError::InvalidConstraint(0));
        let bad = SolverOptions { locked: vec![false; 3], ..Default::default() };
        assert_eq!(
            solve_constrained(&tape, &[(1.0, 0.0)], &[1.0], &bad).unwrap_err(),
            SolverError::LengthMismatch("locked")
        );
    }

    #[test]
    fn fitted_parameters_survive_the_text_round_trip() {
        let src = "y - (a * sin(b * x) + c)";
        let names = ["a", "b", "c"];
        let expr = parse_expr(src).unwrap();
        let tape = compile(src, &names);
        let pts = curve_points("a * sin(b * x) + c", &names, &[2.5, 1.8, -0.7], (0..5).map(|i| 0.5 * i as f64));
        let fit = solve_constrained(&tape, &pts, &[1.0, 1.0, 0.0], &SolverOptions::default()).unwrap();
        assert!(fit.residual_norm_sq < 1e-16, "{:?}", fit);
        let bound = bind_parameters(&expr, &names, &fit.params);
        let again = parse_expr(&bound.to_string()).unwrap();
        for e in [&bound, &again] {
            assert_eq!(e.free_vars(), ["x", "y"]);
            let t = Tape::compile(e, &["x", "y"]);
            for (x, y) in &pts {
                let inputs: Vec<f64> = [*x, *y].into_iter().chain(fit.params.iter().copied()).collect();
                assert_eq!(t.eval_scalar(&[*x, *y]), tape.eval_scalar(&inputs));
            }
        }
    }

    #[test]
    fn handles_at_a_vertical_tangent_are_accepted() {
        for (src, f) in [
            ("y = a * sqrt(x) + b", (|x| 2.0 * x.sqrt() + 1.5) as fn(f64) -> f64),
            ("y = a * x^0.5 + b * x^0", |x| 2.0 * x.sqrt() + 1.5),
            ("y = a * x^b", |x| 2.0 * x.powf(1.5)),
        ] {
            let pts: Vec<_> = [0.0, 1.0, 4.0].map(|x| (x, f(x))).into();
            let s = solve_constrained(&compile(src, &["a", "b"]), &pts, &[1.0, 1.0], &SolverOptions::default());
            let p = s.unwrap_or_else(|e| panic!("{}: {}", src, e)).params;
            assert!((p[0] - 2.0).abs() < 1e-9 && (p[1] - 1.5).abs() < 1e-9, "{}: {:?}", src, p);
        }
    }

    #[test]
    fn negative_parameters_survive_the_text_round_trip() {
        for src in ["y - a^2", "y - a^x", "y - x^a", "y - -a", "y - 2^-a", "x - a - a"] {
            for v in [-3.0, -2.5, -1e-9, 0.1] {
                let bound = bind_parameters(&parse_expr(src).unwrap(), &["a"], &[v]);
                let again = parse_expr(&bound.to_string()).unwrap();
                let want = Tape::compile(&parse_expr(src).unwrap(), &["x", "y", "a"]).eval_scalar(&[2.0, 1.5, v]);
                for e in [&bound, &again] {
                    assert_eq!(Tape::compile(e, &["x", "y"]).eval_scalar(&[2.0, 1.5]), want, "{} at a = {}", src, v);
                }
            }
        }
    }
}
