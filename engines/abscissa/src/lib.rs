//! # Abscissa — Axis 1 of Project Cartesian
//!
//! Expressions, simplification by equality saturation with rewrite certificates, differentiation, tapes
//! with their evaluators, and data-set generation.

pub mod affine;
pub mod ast;
pub mod complex;
pub mod dataset_gen;
pub mod diff;
pub mod diff_geom;
pub mod egraph;
pub mod ffi_abi;
pub mod notation;
pub mod parser;
pub mod tape;

pub use affine::AffineForm;
pub use ast::{BinOp, Expr, FormatError, MAX_EXACT_INT, UnaryOp, exact_dyadic, is_identifier};
pub use complex::{
    CauchyRiemannReport, Complex64, ComplexDual, ComplexInterval, RegionClass, RegionReport, check_cauchy_riemann,
    classify_region, winding_number_zeros_minus_poles,
};
pub use dataset_gen::{
    BatchSummary, DatasetGenConfig, DatasetGenerator, ExportOptions, ExportStats, SampleKind,
    Sha256, ShardFormat, ShardInfo, ShardedExportStats, Split, SplitMix64, SyntheticSample,
    canonical_curve, canonical_form, cartesian_float_tokens, cartesian_token_id, to_hex,
};
pub use diff::{MechanicsDerivation, derive_euler_lagrange, differentiate};
pub use diff_geom::{CompiledMetricTensor, FirstFundamentalForm, MetricSample, ParametricSurface3D, integrate_verified};
pub use egraph::{
    Assurance, AxiomaChecker, AxiomaError, CertificateError, CheckedRewrite, CostModel, EGraph,
    RewriteCertificate, RewriteDir, RewriteStep, RuleId, SaturationConfig, SaturationReport,
    StopReason, apply_rule_root, fingerprint, fold_constants, matches_rule_root, replace_at_path, simplify_certified,
    simplify_numeric, simplify_unless, simplify_with_report,
};
pub use ffi_abi::{CartesianInstr, CartesianOpCode, CartesianTapeView, MAX_TAPE_REGISTERS, SymplecticSummary};
pub use parser::{ParseError, parse_expr, parse_implicit, parse_latex};
pub use tape::{BranchChoice, Domain, Dual, HybridEval, Interval, LIBM_ULP_BOUND, Tape, TapeError, WgslError, const_enclosure};

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn certified_egraph_simplification_and_interval_tightening() {
        // x * y + x * z  --->  x * (y + z) has strictly fewer var occurrences!
        let expr = parse_expr("x * y + x * z").unwrap();
        let cert = simplify_certified(&expr, CostModel::IntervalTight, 512);
        assert!(cert.verify_locally(), "certificate failed local check: {:?}", cert);
        assert!(cert.optimized.var_occurrences() < expr.var_occurrences());
        assert_eq!(cert.optimized, parse_expr("x * (y + z)").unwrap());

        // Algebraic cancellation: (x + 0) * 1 - x  --->  0
        let expr2 = parse_expr("(x + 0) * 1 - x").unwrap();
        let cert2 = simplify_certified(&expr2, CostModel::AstSize, 512);
        assert!(cert2.verify_locally());
        assert_eq!(cert2.optimized, Expr::int(0));
    }

    #[test]
    fn euler_lagrange_harmonic_oscillator_and_noether_check() {
        // L = 0.5 * m * dq^2 - 0.5 * k * q^2
        let lag = parse_expr("0.5 * m * dq^2 - 0.5 * k * q^2").unwrap();
        let mech = derive_euler_lagrange(&lag, "q", "dq", "ddq");
        assert!(mech.energy_conserved_symbolically);

        // Evaluate acceleration ddq = -(k * q) / m at m=2, k=8, q=3, dq=1 -> -12
        let tape = Tape::compile(&mech.acceleration, &["m", "k", "q", "dq"]);
        let acc = tape.eval_scalar(&[2.0, 8.0, 3.0, 1.0]);
        assert!((acc - (-12.0)).abs() < 1e-12, "got acc={}", acc);
    }

    #[test]
    fn interval_arithmetic_catches_non_sign_changing_curve() {
        // (x^2 + y^2 - 9)^2 = 0 has NO sign change anywhere, yet interval arithmetic proves 0 ∈ F(X, Y)!
        let expr = parse_implicit("(x^2 + y^2 - 9)^2 = 0").unwrap();
        let tape = Tape::compile(&expr, &["x", "y"]);

        // Box around (3, 0) contains part of the circle
        let (on_circle, _) = tape.eval_interval(&[Interval::new(2.9, 3.1), Interval::new(-0.1, 0.1)]);
        assert!(on_circle.contains_zero());

        // Box at origin [0, 1] x [0, 1] is provably empty (strictly > 0)
        let (origin_box, _) = tape.eval_interval(&[Interval::new(0.0, 1.0), Interval::new(0.0, 1.0)]);
        assert!(!origin_box.contains_zero());
        assert!(origin_box.strictly_positive());
    }

    #[test]
    fn spatial_tape_specialization_prunes_dead_csg_branch() {
        let expr = parse_expr("min(x^2 + y^2 - 1, (x - 10)^2 + y^2 - 1)").unwrap();
        let tape = Tape::compile(&expr, &["x", "y"]);
        let (_, trace) = tape.eval_interval(&[Interval::new(-2.0, 2.0), Interval::new(-2.0, 2.0)]);
        let pruned = tape.specialize_for_trace(&trace);
        assert!(
            pruned.instrs.len() < tape.instrs.len(),
            "expected specialized tape ({}) to be shorter than full tape ({})",
            pruned.instrs.len(),
            tape.instrs.len()
        );
        // Verify numerical equivalence in that region
        let a = tape.eval_scalar(&[0.5, -0.5]);
        let b = pruned.eval_scalar(&[0.5, -0.5]);
        assert!((a - b).abs() < 1e-12);
    }

    #[test]
    fn dual_autodiff_and_wgsl_codegen() {
        let expr = parse_expr("sin(x * y) + exp(x)").unwrap();
        let tape = Tape::compile(&expr, &["x", "y"]);
        let (val, grad) = tape.eval_gradient(&[1.2, 0.7]);
        let expected_val = (1.2f64 * 0.7).sin() + 1.2f64.exp();
        let expected_dx = 0.7 * (1.2f64 * 0.7).cos() + 1.2f64.exp();
        let expected_dy = 1.2 * (1.2f64 * 0.7).cos();
        assert!((val - expected_val).abs() < 1e-12);
        assert!((grad[0] - expected_dx).abs() < 1e-12);
        assert!((grad[1] - expected_dy).abs() < 1e-12);

        let wgsl = tape.emit_wgsl("eval_field");
        assert!(wgsl.contains("fn eval_field(x: f32, y: f32) -> f32"));
        assert!(wgsl.contains("sin(") && wgsl.contains("exp("));
    }
}
