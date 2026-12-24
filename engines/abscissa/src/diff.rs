//! Exact symbolic differentiation & automatic Analytical Mechanics derivation
//! (Euler-Lagrange equations of motion + Legendre-transformed Hamiltonian).

use crate::ast::{BinOp, Expr, UnaryOp};
use crate::egraph::simplify_numeric;

/// Exact symbolic partial derivative ∂expr / ∂var.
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
                    if let Expr::Num(c) = r.as_ref() {
                        // Power rule: c * l^(c - 1) * dl
                        Expr::mul(
                            Expr::mul(Expr::num(*c), Expr::pow((**l).clone(), Expr::num(c - 1.0))),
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
                BinOp::Min | BinOp::Max => Expr::num(0.0), // non-smooth; handled via subgradient in dual eval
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
    /// Time derivative ∂L/∂t (0 proves energy conservation via Noether's theorem!)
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
