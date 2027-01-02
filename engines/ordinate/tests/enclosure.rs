//! Checks of interval, affine and hybrid tape evaluation against multiple-precision arithmetic.
//!
//! Every comparison is exact: the reference value is an interval of relative width near 2^-250
//! computed without the floating-point math library, and no tolerance is applied to the enclosure
//! under test. The checks cover finitely many random cases; they can refute an enclosure but do
//! not prove it.

use abscissa::affine::AffineForm;
use abscissa::tape::{LIBM_ULP_BOUND, const_enclosure};
use abscissa::{BinOp, BranchChoice, Domain, Expr, Interval, SplitMix64, Tape, UnaryOp, parse_expr};
use ordinate::exact::{Ball, eval_tape, eval_tape_with_consts, pi};

/// Number of random cases: `n` in an optimised build, fewer without optimisation, multiplied by
/// the environment variable `CARTESIAN_TEST_SCALE` if it is set.
fn cases(n: usize) -> usize {
    let scale = std::env::var("CARTESIAN_TEST_SCALE").ok().and_then(|s| s.parse().ok()).unwrap_or(1);
    scale * if cfg!(debug_assertions) { n / 10 } else { n }
}

fn uniform(rng: &mut SplitMix64, lo: f64, hi: f64) -> f64 {
    lo + (hi - lo) * rng.next_f64()
}

/// Random magnitude spread over many binades, with random sign.
fn scaled(rng: &mut SplitMix64, min_exp: f64, max_exp: f64) -> f64 {
    let m = 10.0f64.powf(uniform(rng, min_exp, max_exp));
    if rng.next_f64() < 0.5 { -m } else { m }
}

fn random_constant(rng: &mut SplitMix64) -> f64 {
    match rng.gen_range_i64(0, 6) {
        0..=2 => rng.gen_range_i64(-9, 9) as f64,
        3 => (uniform(rng, -50.0, 50.0) * 100.0).round() / 100.0,
        4 => uniform(rng, -3.0, 3.0),
        5 => scaled(rng, -12.0, 0.0),
        _ => [1e16, 1e9, -1e12, 4e18][rng.gen_range_i64(0, 3) as usize],
    }
}

fn random_expr(rng: &mut SplitMix64, depth: u32, transcendental: bool) -> Expr {
    if depth == 0 || rng.next_f64() < 0.12 {
        return match rng.gen_range_i64(0, 4) {
            0 | 1 => Expr::var("x"),
            2 | 3 => Expr::var("y"),
            _ => Expr::num(random_constant(rng)),
        };
    }
    let a = random_expr(rng, depth - 1, transcendental);
    let limit = if transcendental { 19 } else { 11 };
    match rng.gen_range_i64(0, limit) {
        0..=2 => Expr::add(a, random_expr(rng, depth - 1, transcendental)),
        3..=4 => Expr::sub(a, random_expr(rng, depth - 1, transcendental)),
        5..=7 => Expr::mul(a, random_expr(rng, depth - 1, transcendental)),
        8 => Expr::sq(a),
        9 => Expr::pow(a, Expr::int(rng.gen_range_i64(2, 7))),
        10 => Expr::binary(BinOp::Min, a, random_expr(rng, depth - 1, transcendental)),
        11 => Expr::binary(BinOp::Max, a, random_expr(rng, depth - 1, transcendental)),
        12 => Expr::div(a, random_expr(rng, depth - 1, transcendental)),
        13 => Expr::unary(UnaryOp::Sin, a),
        14 => Expr::unary(UnaryOp::Cos, a),
        15 => Expr::unary(UnaryOp::Exp, a),
        16 => Expr::unary(UnaryOp::Ln, a),
        17 => Expr::unary(UnaryOp::Sqrt, a),
        18 => Expr::unary(UnaryOp::Abs, a),
        _ => Expr::pow(a, Expr::num([-1.0, -2.0, -3.0, 0.5, 1.7, -0.3][rng.gen_range_i64(0, 5) as usize])),
    }
}

/// Random interval: a point, a few ulps wide, or wide; around ordinary or extreme positions.
fn random_interval(rng: &mut SplitMix64) -> Interval {
    let c = if rng.next_f64() < 0.75 { uniform(rng, -4.0, 4.0) } else { scaled(rng, -14.0, 9.0) };
    let w = match rng.gen_range_i64(0, 4) {
        0 => 0.0,
        1 => c.abs() * f64::EPSILON * uniform(rng, 1.0, 8.0),
        2 => 10.0f64.powf(uniform(rng, -13.0, -1.0)),
        _ => uniform(rng, 0.0, 3.0),
    };
    Interval::new(c, c + w)
}

/// Endpoints, or a point inside.
fn sample(rng: &mut SplitMix64, iv: Interval) -> f64 {
    match rng.gen_range_i64(0, 3) {
        0 => iv.lo,
        1 => iv.hi,
        _ => uniform(rng, iv.lo, iv.hi).clamp(iv.lo, iv.hi),
    }
}

/// Difference between the exact value and the affine form at the point `p` of the box, which must
/// not exceed the error term of the form.
fn affine_form_holds(form: &AffineForm, boxx: &[Interval], p: &[f64], exact: &Ball) -> bool {
    if !form.is_finite() {
        return true;
    }
    let mut rest = exact.sub(&Ball::from_f64(form.center));
    for &(id, coeff) in &form.terms {
        let i = id as usize - 1;
        // The noise symbol of input i is (x_i - center) / radius of its own affine form.
        let input = AffineForm::from_interval(boxx[i], id);
        let eps = Ball::from_f64(p[i])
            .sub(&Ball::from_f64(input.center))
            .div(&Ball::from_f64(input.terms[0].1))
            .expect("nonzero radius");
        rest = rest.sub(&Ball::from_f64(coeff).mul(&eps));
    }
    rest.meets(-form.error, form.error)
}

struct Tally {
    checked: usize,
    undefined: usize,
    certainly_defined: usize,
    certainly_undefined: usize,
}

fn check_random_tapes(seed: u64, tapes: usize, transcendental: bool) -> Tally {
    let mut rng = SplitMix64::new(seed);
    let mut tally = Tally { checked: 0, undefined: 0, certainly_defined: 0, certainly_undefined: 0 };
    for case in 0..tapes {
        let depth = 2 + (case % 4) as u32;
        let expr = random_expr(&mut rng, depth, transcendental);
        let tape = Tape::compile(&expr, &["x", "y"]);
        let boxx = [random_interval(&mut rng), random_interval(&mut rng)];
        let (ia, trace, domain) = tape.eval_interval_decorated(&boxx);
        let inputs: Vec<AffineForm> =
            boxx.iter().zip(1u32..).map(|(&iv, id)| AffineForm::from_interval(iv, id)).collect();
        let affine = tape.eval_affine(&inputs);
        let hybrid = tape.eval_hybrid(&boxx);
        let sub_ia = tape.specialize_for_trace(&trace);
        let sub_hybrid = tape.specialize_for_trace(&hybrid.trace);
        for _ in 0..6 {
            let p = [sample(&mut rng, boxx[0]), sample(&mut rng, boxx[1])];
            let full = tape.eval_scalar(&p);
            assert!(full.is_nan() || ia.contains(full), "{:?} misses the computed {:e} of {}", ia, full, expr);
            // Interval enclosures also contain the values computed in round-to-nearest, so
            // specialisation leaves those unchanged.
            let v = sub_ia.eval_scalar(&p);
            assert!(
                v == full || (v.is_nan() && full.is_nan()),
                "specialised tape differs: {} vs {} for {} at {:?}", v, full, expr, p
            );
            let at: Vec<Ball> = p.iter().map(|&v| Ball::from_f64(v)).collect();
            let Some(exact) = eval_tape(&tape, &at) else {
                tally.undefined += 1;
                let flagged = domain == Domain::Everywhere || hybrid.domain == Domain::Everywhere;
                assert!(!flagged, "{} flagged as defined on {:?}", expr, boxx);
                tally.certainly_undefined += (domain == Domain::Nowhere) as usize;
                continue;
            };
            let flagged = domain == Domain::Nowhere || hybrid.domain == Domain::Nowhere;
            assert!(!flagged, "{} flagged as defined nowhere on {:?}, defined at {:?}", expr, boxx, p);
            tally.checked += 1;
            // Hybrid enclosures contain the exact values only.
            let sub = eval_tape(&sub_hybrid, &at).expect("specialisation keeps defined points");
            assert!(sub.lo.le(&exact.hi) && exact.lo.le(&sub.hi), "hybrid specialisation of {} at {:?}", expr, p);
            tally.certainly_defined += (domain == Domain::Everywhere) as usize;
            for (name, iv) in [("interval", ia), ("affine", affine.to_interval()), ("hybrid", hybrid.range)] {
                assert!(
                    exact.meets(iv.lo, iv.hi),
                    "{} enclosure {:?} misses {:e} for {} at {:?} in {:?}",
                    name, iv, exact.lo.approx(), expr, p, boxx
                );
            }
            for (name, form) in [("affine", &affine), ("hybrid", &hybrid.affine)] {
                assert!(
                    affine_form_holds(form, &boxx, &p, &exact),
                    "{} form {:?} misses {:e} for {} at {:?} in {:?}",
                    name, form, exact.lo.approx(), expr, p, boxx
                );
            }
        }
    }
    tally
}

#[test]
fn random_polynomial_tapes_are_enclosed() {
    let n = cases(4000);
    let t = check_random_tapes(0xA11CE, n, false);
    assert_eq!(t.undefined, 0);
    assert_eq!(t.checked, 6 * n);
}

#[test]
fn random_transcendental_tapes_are_enclosed() {
    let n = cases(4000);
    let t = check_random_tapes(0xB0B, n, true);
    println!(
        "{} points checked, {} undefined, {} certainly defined, {} certainly undefined",
        t.checked, t.undefined, t.certainly_defined, t.certainly_undefined
    );
    assert!(t.checked > 3 * n && t.undefined > n / 8 && t.certainly_defined > 2 * n);
    assert!(t.certainly_undefined > n / 40);
}

#[test]
fn single_operations_are_enclosed_at_extreme_magnitudes() {
    let mut rng = SplitMix64::new(0x5CA1E);
    let sources = [
        "x + y", "x - y", "x * y", "x / y", "sq(x)", "x^3", "x^-2", "x^5", "sqrt(x)", "ln(x)", "exp(x)",
        "sin(x)", "cos(x)", "min(x, y)", "max(x, y)", "x^0.5", "x^y", "abs(x)",
    ];
    let tapes: Vec<Tape> =
        sources.iter().map(|s| Tape::compile(&parse_expr(s).unwrap(), &["x", "y"])).collect();
    let mut checked = 0;
    let rounds = cases(600);
    for round in 0..rounds {
        for (src, tape) in sources.iter().zip(&tapes) {
            let range = if ["exp(x)", "x^y"].contains(src) { (-320.0, 2.6) } else { (-320.0, 308.0) };
            let mut iv = || {
                let a = scaled(&mut rng, range.0, range.1);
                if round % 2 == 0 { Interval::point(a) } else { Interval::new(a, a + a.abs() * rng.next_f64()) }
            };
            let boxx = [iv(), iv()];
            if !(boxx[0].is_bounded() && boxx[1].is_bounded()) {
                continue;
            }
            let ia = tape.eval_interval(&boxx).0;
            let hybrid = tape.eval_hybrid(&boxx);
            for p in [[boxx[0].lo, boxx[1].lo], [boxx[0].hi, boxx[1].hi], [boxx[0].lo, boxx[1].hi]] {
                let at: Vec<Ball> = p.iter().map(|&v| Ball::from_f64(v)).collect();
                if let Some(v) = eval_tape(tape, &at) {
                    checked += 1;
                    assert!(v.meets(ia.lo, ia.hi), "{}: {:?} misses {:e} at {:?}", src, ia, v.lo.approx(), p);
                    assert!(v.meets(hybrid.range.lo, hybrid.range.hi), "{} hybrid at {:?}", src, p);
                    assert!(affine_form_holds(&hybrid.affine, &boxx, &p, &v), "{} form at {:?}", src, p);
                }
            }
        }
    }
    assert!(checked > 30 * rounds, "only {} points checked", checked);
}

#[test]
fn trigonometric_extrema_are_enclosed() {
    // Boxes that contain, or barely miss, the float next to a multiple of pi/2, up to the largest
    // argument that is reduced. Random boxes rarely come close enough to an extremum to notice a
    // slightly misplaced critical point.
    let mut rng = SplitMix64::new(0x7216);
    let tapes = ["sin(x)", "cos(x)", "sin(x) - 0.5 * x", "cos(x) + 0.25 * x"]
        .map(|s| Tape::compile(&parse_expr(s).unwrap(), &["x"]));
    for case in 0..cases(1200) {
        let range = [4.0, 100.0, 1e6, 6.8e8][case % 4];
        let c = uniform(&mut rng, -range, range).round() * std::f64::consts::FRAC_PI_2;
        let mut side = || match rng.gen_range_i64(0, 3) {
            0 => rng.gen_range_i64(0, 4) as f64 * c.abs().max(1e-300) * f64::EPSILON,
            _ => 10.0f64.powf(uniform(&mut rng, -8.0, 0.0)),
        };
        let boxx = [Interval::new(c - side(), c + side())];
        for tape in &tapes {
            let ia = tape.eval_interval(&boxx).0;
            let hybrid = tape.eval_hybrid(&boxx);
            for x in [boxx[0].lo, c, boxx[0].hi] {
                let exact = eval_tape(tape, &[Ball::from_f64(x)]).unwrap();
                assert!(exact.meets(ia.lo, ia.hi), "{:?} at {:e} in {:?}", ia, x, boxx);
                assert!(exact.meets(hybrid.range.lo, hybrid.range.hi), "{:?} at {:e} in {:?}", hybrid.range, x, boxx);
                assert!(affine_form_holds(&hybrid.affine, &boxx, &[x], &exact), "{:?} at {:e} in {:?}", hybrid, x, boxx);
            }
        }
    }
}

#[test]
fn powers_with_an_interval_exponent_are_enclosed() {
    // A negative base is admissible where the exponent happens to be an integer.
    let tape = Tape::compile(&parse_expr("x^y").unwrap(), &["x", "y"]);
    for (x, y) in [((-2.0, 1.0), (1.5, 2.5)), ((-2.0, -1.0), (1.5, 3.0)), ((-3.0, 0.0), (-1.0, 0.5)), ((0.0, 2.0), (0.0, 3.0))] {
        let boxx = [Interval::new(x.0, x.1), Interval::new(y.0, y.1)];
        let ia = tape.eval_interval(&boxx).0;
        let hybrid = tape.eval_hybrid(&boxx).range;
        let affine = [AffineForm::from_interval(boxx[0], 1), AffineForm::from_interval(boxx[1], 2)];
        let affine = tape.eval_affine(&affine).to_interval();
        let mut defined = 0;
        for i in 0..=8 {
            for e in [-1.0, 0.0, 0.25, 1.5, 2.0, 2.5, 3.0] {
                let p = [x.0 + (x.1 - x.0) * i as f64 / 8.0, e];
                if e < y.0 || e > y.1 {
                    continue;
                }
                if let Some(v) = eval_tape(&tape, &p.map(Ball::from_f64)) {
                    defined += 1;
                    for iv in [ia, hybrid, affine] {
                        assert!(v.meets(iv.lo, iv.hi), "{:?} in {:?}: {:?}", p, boxx, iv);
                    }
                }
            }
        }
        assert!(defined >= 9);
    }
}

#[test]
fn decimal_literals_are_enclosed() {
    // Constants replaced by the decimal numbers that the source text denotes.
    let src = "x^2 + 0.1 + 0.2 - 0.3";
    let tape = Tape::compile(&parse_expr(src).unwrap(), &["x"]);
    let consts: Vec<Ball> = tape
        .consts
        .iter()
        .map(|&c| if c == 2.0 { Ball::from_int(2) } else { Ball::from_decimal((c * 10.0).round() as i64, 1) })
        .collect();
    let exact = eval_tape_with_consts(&tape, &[Ball::from_int(0)], &consts).unwrap();
    assert!(exact.meets(0.0, 0.0));
    let (iv, _) = tape.eval_interval(&[Interval::new(-1.0, 1.0)]);
    assert!(iv.contains_zero(), "{:?}", iv);
    let at_zero = [Interval::point(0.0)];
    assert!(tape.eval_hybrid(&at_zero).range.contains_zero());
    assert!(tape.eval_affine(&[AffineForm::constant(0.0)]).to_interval().contains_zero());

    let mut rng = SplitMix64::new(77);
    let mut points = 0;
    for _ in 0..cases(20_000) {
        let places = rng.gen_range_i64(0, 18) as u32;
        let digits = rng.gen_range_i64(-999_999_999_999_999, 999_999_999_999_999) >> rng.gen_range_i64(0, 45);
        let v: f64 = format!("{}e-{}", digits, places).parse().unwrap();
        let iv = const_enclosure(v);
        points += (iv.lo == iv.hi) as usize;
        assert!(Ball::from_decimal(digits, places).meets(iv.lo, iv.hi), "{}e-{} not in {:?}", digits, places, iv);
        let form = AffineForm::literal(v).to_interval();
        assert!(Ball::from_decimal(digits, places).meets(form.lo, form.hi), "{}e-{} not in {:?}", digits, places, form);
        assert!(iv.contains(v));
    }
    assert!(points > cases(500), "short dyadic constants should stay exact ({} points)", points);
}

#[test]
fn long_literals_are_enclosed_or_refused() {
    // Literals with more digits than f64 holds. Many lie so close to a short decimal that they
    // round to it, and the constant alone then no longer tells the two apart.
    let mut rng = SplitMix64::new(78);
    let (mut refused, mut read) = (0, 0);
    for case in 0..cases(20_000) {
        // head / 10^places is a dyadic number with a short decimal expansion.
        let places = rng.gen_range_i64(0, 12) as u32;
        let head = (rng.gen_range_i64(1, 1_000_000) >> rng.gen_range_i64(0, 19)).max(1) * 5i64.pow(places);
        let gap = rng.gen_range_i64(1, 23) as u32;
        let tail = if case % 8 == 0 { 0 } else { rng.gen_range_i64(-9, 10) };
        let digits = head as i128 * 10i128.pow(gap) + tail as i128;
        let literal = format!("{}e-{}", digits, places + gap);
        let exact = Ball::from_decimal(head, places).add(&Ball::from_decimal(tail, places + gap));
        let Ok(expr) = parse_expr(&literal) else {
            assert!(tail != 0, "{} is exact", literal);
            refused += 1;
            continue;
        };
        read += 1;
        let (iv, _) = Tape::compile(&expr, &[]).eval_interval(&[]);
        assert!(exact.meets(iv.lo, iv.hi), "{} not in {:?}", literal, iv);
    }
    assert!(refused > cases(1000) && read > cases(1000), "{} refused, {} read", refused, read);
}

/// Error of `computed` in units in the last place of the exact value.
fn ulp_error(exact: &Ball, computed: f64) -> f64 {
    let v = exact.lo.approx().abs();
    let ulp = if v < f64::MIN_POSITIVE { 5e-324 } else { v * f64::EPSILON / (v / 2.0f64.powi(v.log2().floor() as i32)) };
    exact.sub(&Ball::from_f64(computed)).abs().hi.approx() / ulp
}

/// Arc sine and arc cosine of a number in `[-1, 1]`.
fn asin_acos(x: f64) -> (Ball, Ball) {
    let (x, one) = (Ball::from_f64(x), Ball::from_int(1));
    let root = one.sub(&x.sq()).sqrt().unwrap();
    // asin(x) = 2 atan(x / (1 + sqrt(1 - x^2))), acos(x) = pi / 2 - asin(x)
    let half = x.div(&one.add(&root)).unwrap().atan();
    let asin = half.add(&half);
    let acos = pi().mul(&Ball::from_f64(0.5)).sub(&asin);
    (asin, acos)
}

#[test]
fn library_functions_meet_the_assumed_accuracy() {
    let mut rng = SplitMix64::new(0x11B);
    let mut worst = [0.0f64; 7];
    for i in 0..cases(3000) {
        let small = scaled(&mut rng, -10.0, 1.0);
        let trig = if i % 3 == 0 { scaled(&mut rng, 1.0, 9.0) } else { small };
        // Arguments close to multiples of pi/2, where cancellation in the reduction is worst.
        let near = (rng.gen_range_i64(-100_000, 100_000) as f64) * std::f64::consts::FRAC_PI_2;
        for t in [trig, near] {
            let (s, c) = Ball::from_f64(t).sin_cos();
            if t != 0.0 {
                worst[0] = worst[0].max(ulp_error(&s, t.sin()));
            }
            worst[1] = worst[1].max(ulp_error(&c, t.cos()));
        }
        let e = uniform(&mut rng, -700.0, 700.0);
        for t in [e, small] {
            worst[2] = worst[2].max(ulp_error(&Ball::from_f64(t).exp().unwrap(), t.exp()));
        }
        let l = scaled(&mut rng, -300.0, 300.0).abs();
        for t in [l, 1.0 + 1e-3 * small] {
            if t > 0.0 && t != 1.0 {
                worst[3] = worst[3].max(ulp_error(&Ball::from_f64(t).ln().unwrap(), t.ln()));
            }
        }
        let (y, x) = (scaled(&mut rng, -5.0, 5.0), scaled(&mut rng, -5.0, 5.0).abs());
        let a = Ball::from_f64(y).div(&Ball::from_f64(x)).unwrap().atan();
        worst[4] = worst[4].max(ulp_error(&a, y.atan2(x)));
        // The whole domain, small arguments and arguments close to 1 and -1.
        let edge = (1.0 - scaled(&mut rng, -16.0, -1.0).abs()).copysign(small);
        for t in [uniform(&mut rng, -1.0, 1.0), scaled(&mut rng, -10.0, 0.0), edge] {
            let (asin, acos) = asin_acos(t);
            if t != 0.0 {
                worst[5] = worst[5].max(ulp_error(&asin, t.asin()));
            }
            if t != 1.0 {
                worst[6] = worst[6].max(ulp_error(&acos, t.acos()));
            }
        }
    }
    let (asin, acos) = asin_acos(-1.0);
    worst[5] = worst[5].max(ulp_error(&asin, (-1.0f64).asin()));
    worst[6] = worst[6].max(ulp_error(&acos, (-1.0f64).acos()));
    let names = ["sin", "cos", "exp", "ln", "atan2", "asin", "acos"];
    let report: Vec<String> = names.iter().zip(worst).map(|(n, w)| format!("{} {:.3}", n, w)).collect();
    println!("largest observed error in ulp: {}", report.join(", "));
    for (name, w) in names.iter().zip(worst) {
        assert!(w <= LIBM_ULP_BOUND as f64, "{} is off by {} ulp", name, w);
    }
}

#[test]
fn pruned_branches_are_recorded_for_defined_operands() {
    // sqrt(x) + 5 exceeds 1 wherever it is defined, but not at x = -0.5: the operand must stay.
    let tape = Tape::compile(&parse_expr("min(1, sqrt(x) + 5)").unwrap(), &["x"]);
    let (iv, trace, domain) = tape.eval_interval_decorated(&[Interval::new(-1.0, 1.0)]);
    assert_eq!(trace[0].1, BranchChoice::Both);
    assert!(domain == Domain::Unknown && iv == Interval::point(1.0));
    let (_, trace, domain) = tape.eval_interval_decorated(&[Interval::new(0.25, 1.0)]);
    assert_eq!(trace[0].1, BranchChoice::Left);
    assert_eq!(domain, Domain::Everywhere);
}

#[test]
fn boxes_outside_the_natural_domain_are_recognised() {
    let domain = |text: &str, (lo, hi): (f64, f64)| {
        let tape = Tape::compile(&parse_expr(text).unwrap(), &["x"]);
        let boxx = [Interval::new(lo, hi)];
        let (plain, hybrid) = (tape.eval_interval_decorated(&boxx).2, tape.eval_hybrid(&boxx).domain);
        assert_eq!(plain, hybrid, "{} on {:?}", text, (lo, hi));
        plain
    };
    let (some, none, all) = (Domain::Unknown, Domain::Nowhere, Domain::Everywhere);
    for (text, on, expected) in [
        ("ln(x)", (-2.0, -1.0), none),
        ("ln(x)", (-2.0, 0.0), none),
        ("ln(x)", (-2.0, 1e-300), some),
        ("ln(x)", (1.0, 2.0), all),
        ("sqrt(x)", (-2.0, -1e-300), none),
        ("sqrt(x)", (-2.0, 0.0), some),
        ("sqrt(x)", (0.0, 1.0), all),
        ("x^0.5", (-2.0, -1.0), none),
        ("x^0.1", (-2.0, -1.0), none),
        ("x^3", (-2.0, -1.0), all),
        ("x^x", (-1.75, -1.25), none),
        // (-1)^(-1) is a number.
        ("x^x", (-1.5, -1.0), some),
        ("x^-0.5", (-1.0, 0.0), none),
        ("x^0.5", (-1.0, 0.0), some),
        ("1/x", (0.0, 0.0), none),
        ("1/x", (0.0, 1.0), some),
        ("x^-2", (0.0, 0.0), none),
        // Every operation is undefined where an operand is, also a product with zero and a minimum.
        ("0*ln(x)", (-2.0, -1.0), none),
        ("min(x, ln(x))", (-2.0, -1.0), none),
        ("sin(ln(x) + 1)^2", (-2.0, -1.0), none),
    ] {
        assert_eq!(domain(text, on), expected, "{} on {:?}", text, on);
    }
}
