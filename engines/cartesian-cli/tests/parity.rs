//! The Rust and C++ evaluators must agree on every tape: the same expression, compiled once by
//! Abscissa, is evaluated by `Tape` and through the C API of Applicate, and values and derivatives
//! are compared bit for bit. The common rules are written down in `abscissa::ffi_abi`.

use abscissa::{BinOp, CartesianTapeView, Expr, SplitMix64, Tape, UnaryOp, parse_expr};

const NAN: f64 = f64::NAN;
const INF: f64 = f64::INFINITY;

unsafe extern "C" {
    fn cartesian_applicate_eval_scalar(tape: *const CartesianTapeView, inputs: *const f64, num_inputs: usize) -> f64;
    fn cartesian_applicate_eval_dual(
        tape: *const CartesianTapeView,
        inputs: *const f64,
        num_inputs: usize,
        deriv_idx: usize,
        out_val: *mut f64,
        out_der: *mut f64,
    );
    fn cartesian_applicate_validate_tape(tape: *const CartesianTapeView, num_inputs: usize) -> i32;
}

/// Identical bits, or both NaN: the payload of a NaN is not specified.
fn same(a: f64, b: f64) -> bool {
    a.to_bits() == b.to_bits() || (a.is_nan() && b.is_nan())
}

/// Evaluates `tape` in both languages, checks that they agree, and returns the value and gradient.
fn both(tape: &Tape, at: &[f64], what: &dyn std::fmt::Display) -> (f64, Vec<f64>) {
    let view = tape.as_ffi_view();
    assert_eq!(unsafe { cartesian_applicate_validate_tape(&view, at.len()) }, 0, "{}", what);
    let value = tape.eval_scalar(at);
    let cpp = unsafe { cartesian_applicate_eval_scalar(&view, at.as_ptr(), at.len()) };
    assert!(same(value, cpp), "value of {} at {:?}: Rust {:e}, C++ {:e}", what, at, value, cpp);
    let gradient = (0..at.len()).map(|i| {
        let rust = tape.eval_dual(at, i);
        let (mut v, mut d) = (0.0, 0.0);
        unsafe { cartesian_applicate_eval_dual(&view, at.as_ptr(), at.len(), i, &mut v, &mut d) };
        assert!(same(rust.val, value) && same(v, value), "dual value of {} at {:?}", what, at);
        assert!(same(rust.der, d), "d/d#{} of {} at {:?}: Rust {:e}, C++ {:e}", i, what, at, rust.der, d);
        d
    });
    (value, gradient.collect())
}

#[test]
fn hand_picked_expressions_have_the_expected_value_and_derivatives() {
    // (expression in x and p, x, p, value, d/dx, d/dp), worked out by hand.
    let r2 = 2f64.sqrt();
    let cases: &[(&str, f64, f64, f64, f64, f64)] = &[
        // An undefined operand of min and max, in both orders.
        ("min(sqrt(x), p)", -1.0, 1.0, NAN, NAN, NAN),
        ("min(p, sqrt(x))", -1.0, 1.0, NAN, NAN, NAN),
        ("max(ln(x), p)", -1.0, 1.0, NAN, NAN, NAN),
        ("max(p, ln(x))", -1.0, 1.0, NAN, NAN, NAN),
        ("min(x, p)", NAN, 1.0, NAN, NAN, NAN),
        ("max(p, x)", NAN, 1.0, NAN, NAN, NAN),
        // Ties go to the left operand, also between zeros of different sign.
        ("min(x, 2 * x)", 0.0, 0.0, 0.0, 1.0, 0.0),
        ("max(2 * x, x)", 0.0, 0.0, 0.0, 2.0, 0.0),
        ("min(x, p)", -0.0, 0.0, -0.0, 1.0, 0.0),
        ("max(x, p)", -0.0, 0.0, -0.0, 1.0, 0.0),
        // Operands of sqrt and pow that do not depend on the seeded input, at 0.
        ("p * sqrt(x)", 0.0, 2.0, 0.0, INF, 0.0),
        ("p * x^0.5", 0.0, 2.0, 0.0, INF, 0.0),
        ("x^p", 0.0, 1.5, 0.0, 0.0, 0.0),
        ("p + x^0", 0.0, 2.0, 3.0, 0.0, 1.0),
        ("p + sqrt(0)", 0.0, 2.0, 2.0, 0.0, 1.0),
        // With respect to x this is 0 * inf, which forward mode cannot resolve to the limit 0.
        ("p * exp(2 * ln(x))", 0.0, 2.0, 0.0, NAN, 0.0),
        ("p + 0^2", 0.0, 2.0, 2.0, 0.0, 1.0),
        // One-sided slopes at 0, approached from either side.
        ("sqrt(x)", 0.0, 0.0, 0.0, INF, 0.0),
        ("sqrt(-x)", 0.0, 0.0, -0.0, -INF, 0.0),
        ("ln(x)", 0.0, 0.0, -INF, INF, 0.0),
        ("ln(-x)", 0.0, 0.0, -INF, -INF, 0.0),
        ("x^x", 0.0, 0.0, 1.0, -INF, 0.0),
        // An undefined subterm makes the whole tape undefined, including its derivative.
        ("sqrt(x)^0", -1.0, 0.0, NAN, NAN, NAN),
        ("1^sqrt(x)", -1.0, 0.0, NAN, NAN, NAN),
        ("p * ln(x)", -1.0, 0.0, NAN, NAN, NAN),
        ("sqrt(x) + p", -1.0, 0.0, NAN, NAN, NAN),
        ("0 / x", 0.0, 0.0, NAN, NAN, NAN),
        // The square of the denominator is not representable.
        ("x / p", 1.0, 1e200, 1e-200, 1e-200, -0.0),
        ("x / p", 3.0, 1.0 / 1024f64.powi(20), 3.0 * 1024f64.powi(20), 1024f64.powi(20), -3.0 * 1024f64.powi(40)),
        // Ordinary points.
        ("x^p", 2.0, 0.5, r2, 0.5 / r2, r2 * 2f64.ln()),
        ("abs(x) * sq(p)", -3.0, 2.0, 12.0, -4.0, 12.0),
        ("x / p", 3.0, 4.0, 0.75, 0.25, -0.1875),
        ("sin(x) - cos(p)", 0.0, 0.0, -1.0, 1.0, 0.0),
    ];
    for &(src, x, p, value, dx, dp) in cases {
        let tape = Tape::compile(&parse_expr(src).unwrap(), &["x", "p"]);
        let (v, g) = both(&tape, &[x, p], &src);
        for (got, want) in [(v, value), (g[0], dx), (g[1], dp)] {
            // Exact, except for the last bits of finite irrational results. -0.0 == 0.0.
            let close = got == want || (got.is_nan() && want.is_nan()) || (got - want).abs() <= 1e-15 * want.abs();
            assert!(close, "{} at x = {}, p = {}: ({:e}, {:?}), expected ({:e}, {:e}, {:e})", src, x, p, v, g, value, dx, dp);
        }
    }
}

const NAMES: [&str; 3] = ["x", "y", "z"];

fn random_expr(rng: &mut SplitMix64, depth: usize) -> Expr {
    use BinOp::*;
    use UnaryOp::*;
    if depth == 0 || rng.gen_range_usize(8) == 0 {
        return match rng.gen_range_usize(6) {
            0 => Expr::int(rng.gen_range_i64(-3, 3)),
            1 => Expr::num([0.5, -0.5, 1.5, 1e-200, 1e200, 0.1][rng.gen_range_usize(6)]),
            _ => Expr::var(NAMES[rng.gen_range_usize(3)]),
        };
    }
    if rng.gen_range_usize(5) < 2 {
        let op = [Neg, Sin, Cos, Exp, Ln, Sqrt, Abs, Square][rng.gen_range_usize(8)];
        Expr::unary(op, random_expr(rng, depth - 1))
    } else {
        let op = [Add, Sub, Mul, Div, Pow, Min, Max][rng.gen_range_usize(7)];
        let l = random_expr(rng, depth - 1);
        Expr::binary(op, l, random_expr(rng, depth - 1))
    }
}

fn random_input(rng: &mut SplitMix64) -> f64 {
    const SPECIAL: [f64; 16] = [
        0.0, -0.0, 1.0, -1.0, 2.0, 0.5, NAN, INF, -INF, 1e200, -1e-200, 5e-324, f64::MAX, f64::MIN_POSITIVE, -3.0, 710.0,
    ];
    match rng.gen_range_usize(4) {
        0 => SPECIAL[rng.gen_range_usize(16)],
        1 => rng.gen_range_i64(-3, 3) as f64,
        _ => (rng.next_f64() - 0.5) * 8.0,
    }
}

#[test]
fn random_expressions_agree_bit_for_bit() {
    let mut rng = SplitMix64::new(2026);
    let (mut finite, mut nan, mut infinite_slopes) = (0, 0, 0);
    let mut opcodes = [0usize; 17];
    for i in 0..20_000 {
        let expr = random_expr(&mut rng, 1 + i % 6);
        let tape = Tape::compile(&expr, &NAMES);
        for ins in &tape.instrs {
            opcodes[ins.op as usize] += 1;
        }
        for _ in 0..6 {
            let at = [random_input(&mut rng), random_input(&mut rng), random_input(&mut rng)];
            let (v, g) = both(&tape, &at, &expr);
            assert!(!v.is_nan() || g.iter().all(|d| d.is_nan()), "derivative of an undefined value: {}", expr);
            finite += usize::from(v.is_finite());
            nan += usize::from(v.is_nan());
            infinite_slopes += usize::from(v.is_finite() && g.iter().any(|d| d.is_infinite()));
        }
    }
    // The sample must exercise every opcode and both defined and undefined points.
    println!("{finite} finite, {nan} NaN, {infinite_slopes} with an infinite slope; opcodes {opcodes:?}");
    assert!(opcodes.iter().all(|&n| n > 1000), "{:?}", opcodes);
    assert!(finite > 40_000 && nan > 20_000 && infinite_slopes > 100);
}

/// Undefined subterms inside larger expressions, with the operands of min and max in both orders.
#[test]
fn undefined_operands_of_min_and_max_propagate_in_both_orders() {
    let mut rng = SplitMix64::new(7);
    for _ in 0..2_000 {
        let other = random_expr(&mut rng, 3);
        let undefined = Expr::unary(UnaryOp::Sqrt, Expr::sub(Expr::int(-1), Expr::sq(Expr::var("x"))));
        for op in [BinOp::Min, BinOp::Max] {
            for (l, r) in [(&undefined, &other), (&other, &undefined)] {
                let expr = Expr::binary(op, l.clone(), r.clone());
                let at = [rng.next_f64(), random_input(&mut rng), random_input(&mut rng)];
                let (v, g) = both(&Tape::compile(&expr, &NAMES), &at, &expr);
                assert!(v.is_nan() && g.iter().all(|d| d.is_nan()), "{} at {:?}", expr, at);
            }
        }
    }
}
