//! Enclosures of the functions that `abscissa::notation` rewrites, near and across their poles.
//!
//! The reference values come from multiple-precision arithmetic and from a definition of the function
//! that differs from the rewritten formula where there is one.

use abscissa::notation::{Notation, read};
use abscissa::{AffineForm, Interval, SplitMix64, Tape};
use ordinate::exact::{Ball, pi};
use std::f64::consts::{FRAC_PI_2, PI};

type Exact = fn(&Ball) -> Option<Ball>;

fn one() -> Ball {
    Ball::from_int(1)
}

fn hyperbolic(x: &Ball) -> Option<(Ball, Ball)> {
    let (e, half) = (x.exp()?, Ball::from_f64(0.5));
    let inverse = one().div(&e)?;
    Some((e.sub(&inverse).mul(&half), e.add(&inverse).mul(&half)))
}

/// Formula, exact value, and the distance between neighbouring poles. 0 stands for a single pole or an
/// edge of the domain at 0.
const FUNCTIONS: [(&str, Exact, Option<f64>); 13] = [
    ("tan x", |x| x.sin().div(&x.cos()), Some(PI)),
    ("cot x", |x| x.cos().div(&x.sin()), Some(PI)),
    ("sec x", |x| one().div(&x.cos()), Some(PI)),
    ("csc x", |x| one().div(&x.sin()), Some(PI)),
    ("sinh x", |x| hyperbolic(x).map(|h| h.0), None),
    ("cosh x", |x| hyperbolic(x).map(|h| h.1), None),
    ("tanh x", |x| hyperbolic(x).and_then(|h| h.0.div(&h.1)), None),
    ("coth x", |x| hyperbolic(x).and_then(|h| h.1.div(&h.0)), Some(0.0)),
    ("sech x", |x| hyperbolic(x).and_then(|h| one().div(&h.1)), None),
    ("csch x", |x| hyperbolic(x).and_then(|h| one().div(&h.0)), Some(0.0)),
    ("log_2 x", |x| x.ln()?.div(&Ball::from_int(2).ln()?), Some(0.0)),
    ("lg x", |x| x.ln()?.div(&Ball::from_int(10).ln()?), Some(0.0)),
    ("∜x", |x| x.sqrt()?.sqrt(), Some(0.0)),
];

fn cases(n: usize) -> usize {
    if cfg!(debug_assertions) { n / 10 } else { n }
}

fn tape(source: &str) -> Tape {
    Tape::compile(&read(source, Notation::Text).unwrap().expr, &["x"])
}

/// Interval, affine and joint enclosure.
fn enclosures(tape: &Tape, x: Interval) -> [Interval; 3] {
    [
        tape.eval_interval(&[x]).0,
        tape.eval_affine(&[AffineForm::from_interval(x, 1)]).to_interval(),
        tape.eval_hybrid(&[x]).range,
    ]
}

/// A box around, beside or away from a pole, from a few ulps to several units wide.
fn random_box(rng: &mut SplitMix64, source: &str, period: Option<f64>) -> Interval {
    let offset = if ["tan x", "sec x"].contains(&source) { FRAC_PI_2 } else { 0.0 };
    let centre = match period {
        Some(p) if rng.gen_range_usize(4) > 0 => offset + p * rng.gen_range_i64(-20, 20) as f64,
        _ => (rng.next_f64() - 0.5) * 20.0,
    };
    let mut side = |most: f64| 10f64.powf(-17.0 + rng.next_f64() * (17.0 + most)) * [0.0, 1.0, 1.0][rng.gen_range_usize(3)];
    let (left, right) = (side(0.5), side(0.5));
    match rng.gen_range_usize(3) {
        0 => Interval::new(centre - left, centre + right),
        // Beside the pole, on both sides.
        1 => Interval::new(centre + left.min(right), centre + left.max(right)),
        _ => Interval::new(centre - left.max(right), centre - left.min(right)),
    }
}

#[test]
fn rewritten_functions_are_enclosed_at_poles() {
    let mut rng = SplitMix64::new(0x90135);
    for (source, exact, period) in FUNCTIONS {
        let tape = tape(source);
        let (mut checked, mut unbounded) = (0, 0);
        for _ in 0..cases(1000) {
            let x = random_box(&mut rng, source, period);
            let bounds = enclosures(&tape, x);
            unbounded += !bounds[0].is_bounded() as usize;
            for p in [x.lo, x.hi, (x.lo + rng.next_f64() * (x.hi - x.lo)).clamp(x.lo, x.hi)] {
                let Some(value) = exact(&Ball::from_f64(p)) else { continue };
                checked += 1;
                for bound in bounds {
                    assert!(value.meets(bound.lo, bound.hi), "{source} at {p:e} in {x:?}: {bound:?} misses {:e}", value.lo.approx());
                }
            }
        }
        assert!(checked > cases(1000), "{source}: {checked} points");
        // Functions without a pole that are defined everywhere have bounded enclosures only.
        assert_eq!(unbounded > cases(100), period.is_some(), "{source}: {unbounded} unbounded");
    }
}

#[test]
fn boxes_with_a_pole_are_unbounded_and_others_are_narrow() {
    for source in ["tan x", "sec x"] {
        let tape = tape(source);
        for bound in enclosures(&tape, Interval::new(1.5, 1.6)) {
            assert!(bound.lo == f64::NEG_INFINITY && bound.hi == f64::INFINITY, "{source}: {bound:?}");
        }
        for bound in enclosures(&tape, Interval::new(1.0, 1.001)) {
            assert!(bound.width() < 0.02, "{source}: {bound:?}");
        }
        // The double next to pi/2 is not the pole; the function is finite there and larger than 1e16.
        let near = Interval::point(FRAC_PI_2);
        assert!(!pi().mul(&Ball::from_f64(0.5)).meets(near.lo, near.hi));
        assert!(enclosures(&tape, near)[0].hi > 1.6e16);
    }
    for bound in enclosures(&tape("tanh x"), Interval::new(-1000.0, 1000.0)) {
        assert!(bound.lo <= -1.0 && bound.hi >= 1.0, "{bound:?}");
    }
    let tanh = tape("tanh x").eval_interval(&[Interval::new(-1.0, 1.0)]).0;
    assert!(tanh.width() < 1.5232, "u occurs once, so the range is exact up to rounding: {tanh:?}");
}

/// y is the n-th root of x if and only if y^n = x.
#[test]
fn odd_roots_are_enclosed_for_both_signs() {
    let mut rng = SplitMix64::new(0xC0B7);
    for (source, n) in [("cbrt x", 3), ("root_5(x)", 5)] {
        let tape = tape(source);
        for _ in 0..cases(10_000) {
            let c = (rng.next_f64() - 0.5) * 10f64.powi(rng.gen_range_i64(-12, 6) as i32);
            let w = c.abs() * 10f64.powi(rng.gen_range_i64(-17, 1) as i32);
            let x = Interval::new(c - w, c + w);
            for (kind, bound) in enclosures(&tape, x).into_iter().enumerate() {
                for p in [x.lo, c, x.hi] {
                    let p = Ball::from_f64(p);
                    let below = !bound.lo.is_finite() || Ball::from_f64(bound.lo).powi(n).unwrap().sub(&p).sign() != Some(1);
                    let above = !bound.hi.is_finite() || p.sub(&Ball::from_f64(bound.hi).powi(n).unwrap()).sign() != Some(1);
                    assert!(below && above, "{source} on {x:?}, method {kind}: {bound:?}");
                }
            }
        }
        // The sign is decided away from 0, and nothing is lost at 0.
        assert!(tape.eval_interval(&[Interval::new(-2.0, -1.0)]).0.strictly_negative());
        assert!(tape.eval_interval(&[Interval::new(1.0, 2.0)]).0.strictly_positive());
        assert!(tape.eval_interval(&[Interval::new(-1.0, 1.0)]).0.width() < 2.001);
    }
}
