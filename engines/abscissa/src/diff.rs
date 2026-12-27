//! Symbolic differentiation & automatic Analytical Mechanics derivation
//! (Euler-Lagrange equations of motion + Legendre-transformed Hamiltonian).

use crate::ast::{BinOp, Expr, UnaryOp};
use crate::egraph::simplify_numeric;

/// Symbolic partial derivative ∂expr / ∂var.
///
/// The result equals the derivative wherever it is defined. It evaluates to NaN where the argument
/// of `abs` is 0 and where the two operands of `min` or `max` are equal, because the branch is
/// selected by the factor `(a - b) / abs(a - b)`. This includes points where `expr` happens to be
/// differentiable, such as `max(x^2, 0)` at 0. Forward-mode AD (`Tape::eval_dual`) returns the
/// derivative of one operand there instead. Constants are combined in `f64` by
/// `simplify_numeric`.
pub fn differentiate(expr: &Expr, var: &str) -> Expr {
    let raw = match expr {
        Expr::Num(_) => Expr::num(0.0),
        Expr::Var(s) => {
            if s == var {
                Expr::num(1.0)
            } else {
                Expr::num(0.0)
            }
        }
        Expr::Unary(op, a) => {
            let da = differentiate(a, var);
            match op {
                UnaryOp::Neg => Expr::neg(da),
                UnaryOp::Sin => Expr::mul(Expr::unary(UnaryOp::Cos, (**a).clone()), da),
                UnaryOp::Cos => Expr::mul(Expr::neg(Expr::unary(UnaryOp::Sin, (**a).clone())), da),
                UnaryOp::Exp => Expr::mul(Expr::unary(UnaryOp::Exp, (**a).clone()), da),
                UnaryOp::Ln => Expr::div(da, (**a).clone()),
                UnaryOp::Sqrt => Expr::div(
                    da,
                    Expr::mul(Expr::num(2.0), Expr::unary(UnaryOp::Sqrt, (**a).clone())),
                ),
                UnaryOp::Abs => Expr::mul(Expr::div((**a).clone(), Expr::unary(UnaryOp::Abs, (**a).clone())), da),
                UnaryOp::Square => Expr::mul(Expr::mul(Expr::num(2.0), (**a).clone()), da),
            }
        }
        Expr::Binary(op, l, r) => {
            let dl = differentiate(l, var);
            let dr = differentiate(r, var);
            match op {
                BinOp::Add => Expr::add(dl, dr),
                BinOp::Sub => Expr::sub(dl, dr),
                BinOp::Mul => Expr::add(Expr::mul(dl, (**r).clone()), Expr::mul((**l).clone(), dr)),
                BinOp::Div => Expr::div(
                    Expr::sub(Expr::mul(dl, (**r).clone()), Expr::mul((**l).clone(), dr)),
                    Expr::sq((**r).clone()),
                ),
                BinOp::Pow => {
                    if dr.is_zero() {
                        // Power rule: r * l^(r - 1) * dl. Unlike the general form it is defined at
                        // l = 0 and for negative l.
                        let lowered = Expr::sub((**r).clone(), Expr::num(1.0));
                        Expr::mul(
                            Expr::mul((**r).clone(), Expr::pow((**l).clone(), lowered)),
                            dl,
                        )
                    } else {
                        // General: l^r * (dr * ln(l) + r * dl / l)
                        Expr::mul(
                            Expr::pow((**l).clone(), (**r).clone()),
                            Expr::add(
                                Expr::mul(dr, Expr::unary(UnaryOp::Ln, (**l).clone())),
                                Expr::div(Expr::mul((**r).clone(), dl), (**l).clone()),
                            ),
                        )
                    }
                }
                BinOp::Min | BinOp::Max if l == r || dl == dr => dl,
                BinOp::Min | BinOp::Max => {
                    // The sign is exactly 1 or -1 when a != b, so one weight is 1 and the other 0
                    // and the inactive branch contributes no rounding error.
                    let gap = Expr::sub((**l).clone(), (**r).clone());
                    let sign = Expr::div(gap.clone(), Expr::unary(UnaryOp::Abs, gap));
                    let half = |e: Expr| Expr::div(e, Expr::num(2.0));
                    let if_l_greater = half(Expr::add(Expr::num(1.0), sign.clone()));
                    let if_r_greater = half(Expr::sub(Expr::num(1.0), sign));
                    let (wl, wr) = if *op == BinOp::Max {
                        (if_l_greater, if_r_greater)
                    } else {
                        (if_r_greater, if_l_greater)
                    };
                    Expr::add(Expr::mul(dl, wl), Expr::mul(dr, wr))
                }
            }
        }
    };
    simplify_numeric(&raw)
}

/// Result of automatically deriving mechanics from a Lagrangian L(q, dq).
#[derive(Debug, Clone)]
pub struct MechanicsDerivation {
    pub lagrangian: Expr,
    /// Conjugate momentum p = ∂L / ∂dq
    pub momentum: Expr,
    /// Generalized force F = ∂L / ∂q
    pub generalized_force: Expr,
    /// Mass / inertia M = ∂²L / ∂dq²
    pub inertia: Expr,
    /// Symbolic equation of motion residual: d/dt(∂L/∂dq) - ∂L/∂q = 0
    pub euler_lagrange_residual: Expr,
    /// Explicit acceleration ddq = (∂L/∂q - (∂p/∂q)*dq) / M
    pub acceleration: Expr,
    /// Hamiltonian H(q, dq) = p * dq - L
    pub hamiltonian_velocity_form: Expr,
    /// Partial derivative ∂L/∂t. If it is 0, the exact equations of motion conserve the energy
    /// (Noether's theorem); a numerical integrator need not.
    pub d_l_dt: Expr,
    pub energy_conserved_symbolically: bool,
}

/// Automatically derive Euler-Lagrange EOM, conjugate momentum, acceleration, Hamiltonian,
/// and symbolic time-translation symmetry (Noether energy conservation check) from L(q, dq).
pub fn derive_euler_lagrange(
    lagrangian: &Expr,
    q: &str,
    dq: &str,
    ddq: &str,
) -> MechanicsDerivation {
    let momentum = differentiate(lagrangian, dq);
    let generalized_force = differentiate(lagrangian, q);
    let inertia = differentiate(&momentum, dq);
    let dp_dq = differentiate(&momentum, q);
    let d_l_dt = differentiate(lagrangian, "t");

    // d/dt(p(q, dq)) = (∂p/∂q)*dq + (∂p/∂dq)*ddq
    let dp_dt = simplify_numeric(&Expr::add(
        Expr::mul(dp_dq.clone(), Expr::var(dq)),
        Expr::mul(inertia.clone(), Expr::var(ddq)),
    ));
    let euler_lagrange_residual = simplify_numeric(&Expr::sub(dp_dt, generalized_force.clone()));

    let acceleration = simplify_numeric(&Expr::div(
        Expr::sub(generalized_force.clone(), Expr::mul(dp_dq, Expr::var(dq))),
        inertia.clone(),
    ));

    let hamiltonian_velocity_form = simplify_numeric(&Expr::sub(
        Expr::mul(momentum.clone(), Expr::var(dq)),
        lagrangian.clone(),
    ));

    let energy_conserved_symbolically = d_l_dt.is_zero();

    MechanicsDerivation {
        lagrangian: lagrangian.clone(),
        momentum,
        generalized_force,
        inertia,
        euler_lagrange_residual,
        acceleration,
        hamiltonian_velocity_form,
        d_l_dt,
        energy_conserved_symbolically,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::dataset_gen::SplitMix64;
    use crate::parser::parse_expr;
    use crate::tape::Tape;

    fn at(e: &Expr, x: f64) -> f64 {
        Tape::compile(e, &["x"]).eval_scalar(&[x])
    }

    #[test]
    fn min_and_max_select_the_derivative_of_the_active_branch() {
        // The previous rule returned the constant 0 for every min and max.
        for (src, x, want) in [
            ("max(x, 0)", 1.0, 1.0),
            ("max(x, 0)", -1.0, 0.0),
            ("min(x^2, 4)", 1.0, 2.0),
            ("min(x^2, 4)", -1.0, -2.0),
            ("min(x^2, 4)", 3.0, 0.0),
            ("max(x, 2) * x", 3.5, 7.0),
            ("max(x, 1e20 * x)", 1.0, 1e20),
            ("min(x, 1e20 * x)", 1.0, 1.0),
            ("max(sin(x), sin(x))", 0.5, 0.5f64.cos()),
            ("max(min(x, 3), x / 2)", 5.0, 0.0),
            ("max(min(x, 3), x / 2)", 7.0, 0.5),
        ] {
            let d = differentiate(&parse_expr(src).unwrap(), "x");
            assert_eq!(at(&d, x), want, "{} at {}", src, x);
        }
        let kink = differentiate(&parse_expr("max(x, 0)").unwrap(), "x");
        assert!(at(&kink, 0.0).is_nan());
        // Undefined at every tie, also where the function is differentiable.
        let smooth_tie = differentiate(&parse_expr("max(x^2, 0)").unwrap(), "x");
        assert!(at(&smooth_tie, 0.0).is_nan());
    }

    #[test]
    fn one_sided_potential_gives_the_correct_acceleration() {
        let lag = parse_expr("0.5 * dq^2 - max(q, 0)").unwrap();
        let mech = derive_euler_lagrange(&lag, "q", "dq", "ddq");
        let tape = Tape::compile(&mech.acceleration, &["q", "dq"]);
        assert_eq!(tape.eval_scalar(&[1.0, 0.3]), -1.0);
        assert_eq!(tape.eval_scalar(&[-1.0, 0.3]), 0.0);
    }

    #[test]
    fn constant_exponents_differentiate_at_zero_and_for_negative_bases() {
        let d = differentiate(&parse_expr("x^0").unwrap(), "x");
        assert_eq!(at(&d, 0.0), 0.0);
        let d = differentiate(&parse_expr("x^n").unwrap(), "x");
        let tape = Tape::compile(&d, &["x", "n"]);
        assert_eq!(tape.eval_scalar(&[0.0, 3.0]), 0.0);
        assert_eq!(tape.eval_scalar(&[-2.0, 3.0]), 12.0);
    }

    /// Agreement with central differences and with forward-mode AD on random expressions that
    /// contain every operator. Points near a kink or singularity are skipped by comparing two
    /// step sizes.
    #[test]
    fn symbolic_dual_and_finite_difference_derivatives_agree() {
        fn random(rng: &mut SplitMix64, depth: usize) -> Expr {
            if depth == 0 {
                return if rng.gen_range_usize(3) == 0 {
                    Expr::num(rng.gen_range_i64(-6, 6) as f64 * 0.5)
                } else {
                    Expr::var("x")
                };
            }
            let a = random(rng, depth - 1);
            match rng.gen_range_usize(16) {
                0 => Expr::unary(UnaryOp::Neg, a),
                1 => Expr::unary(UnaryOp::Sin, a),
                2 => Expr::unary(UnaryOp::Cos, a),
                3 => Expr::unary(UnaryOp::Exp, a),
                4 => Expr::unary(UnaryOp::Ln, a),
                5 => Expr::unary(UnaryOp::Sqrt, a),
                6 => Expr::unary(UnaryOp::Abs, a),
                7 => Expr::sq(a),
                8 => Expr::pow(a, Expr::int(rng.gen_range_i64(-2, 4))),
                n => {
                    let ops = [
                        BinOp::Add,
                        BinOp::Sub,
                        BinOp::Mul,
                        BinOp::Div,
                        BinOp::Pow,
                        BinOp::Min,
                        BinOp::Max,
                    ];
                    Expr::binary(ops[n - 9], a, random(rng, depth - 1))
                }
            }
        }
        // `powf` and `f64::min` return numbers for some NaN operands (`NaN^0 = 1`), so points
        // where a subterm is undefined are excluded.
        fn defined(e: &Expr, x: f64) -> bool {
            at(e, x).is_finite()
                && match e {
                    Expr::Num(_) | Expr::Var(_) => true,
                    Expr::Unary(_, a) => defined(a, x),
                    Expr::Binary(_, l, r) => defined(l, x) && defined(r, x),
                }
        }
        let mut rng = SplitMix64::new(99);
        let (mut compared, mut with_min_max, mut ties, mut dual_nan) = (0, 0, 0, 0);
        for i in 0..4000 {
            let e = random(&mut rng, 1 + i % 3);
            let f = Tape::compile(&e, &["x"]);
            let d = Tape::compile(&differentiate(&e, "x"), &["x"]);
            for x in [-2.31, -0.77, 0.43, 1.19, 2.57] {
                if !defined(&e, x) {
                    continue;
                }
                let slope = |h: f64| (f.eval_scalar(&[x + h]) - f.eval_scalar(&[x - h])) / (2.0 * h);
                let (s1, s2) = (slope(1e-4), slope(1e-5));
                let scale = 1.0 + s1.abs() + f.eval_scalar(&[x]).abs();
                if !s1.is_finite() || !s2.is_finite() || scale > 1e4 || (s1 - s2).abs() > 1e-5 * scale {
                    continue;
                }
                let sym = d.eval_scalar(&[x]);
                let dual = f.eval_dual(&[x], 0).der;
                // A tie such as `min(1, sq(1))` leaves the branch factor undefined although the
                // slope exists.
                if sym.is_nan() {
                    ties += 1;
                    continue;
                }
                assert!((sym - s1).abs() < 1e-4 * scale, "{} at {}: {} vs {}", e, x, sym, s1);
                // Forward AD yields 0 * inf = NaN for constant subterms such as `sqrt(0)`.
                if dual.is_nan() {
                    dual_nan += 1;
                } else {
                    assert!((dual - s1).abs() < 1e-4 * scale, "{} at {}: dual {}", e, x, dual);
                }
                compared += 1;
                with_min_max += usize::from(format!("{}", e).contains("m"));
            }
        }
        assert!(
            compared > 8000 && with_min_max > 1000
                && ties < compared / 20
                && dual_nan < compared / 100,
            "compared {}, with min or max {}, ties {}, undefined duals {}",
            compared,
            with_min_max,
            ties,
            dual_nan
        );
    }
}
