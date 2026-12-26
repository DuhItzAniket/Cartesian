//! Curves and checks for the Implicit-1K benchmark and its tests.
//!
//! The suite holds 1,000 pseudo-random implicit curves in five families, and a list of hard cases.
//! A plot is checked against many points that are known to lie on the curve. They come from sign
//! changes: on a line parallel to an axis, the function (for a squared curve, the function that is
//! squared) is shown in multiple-precision arithmetic to have opposite signs at two `f64` points
//! close to each other, so a zero lies between them. Every tile that contains such a bracket must
//! be left undecided by the plotter.

use abscissa::{BinOp, Expr, SplitMix64, Tape, UnaryOp, parse_expr};

use crate::exact::sign_at;
use crate::{CellClass, CertifiedPlotResult, QuadCell};

/// Implicit curve with the data needed to find points on it.
#[derive(Debug, Clone)]
pub struct Curve {
    pub expr: Expr,
    /// Continuous function with the same zero set that changes sign across the curve. It equals
    /// `expr` unless `expr` is a square.
    pub sign_changing: Expr,
    /// Point within rounding error of the curve, computed from its parameters.
    pub near_zero: Option<(f64, f64)>,
}

impl Curve {
    fn simple(expr: Expr) -> Self {
        Self { sign_changing: expr.clone(), expr, near_zero: None }
    }
}

/// Closed segment parallel to an axis, or a single point, that contains a zero of the function.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ZeroBracket {
    pub x: (f64, f64),
    pub y: (f64, f64),
}

impl ZeroBracket {
    pub fn point(x: f64, y: f64) -> Self {
        Self { x: (x, x), y: (y, y) }
    }

    fn inside(&self, c: &QuadCell) -> bool {
        c.x0 <= self.x.0 && self.x.1 <= c.x1 && c.y0 <= self.y.0 && self.y.1 <= c.y1
    }

    fn touches(&self, c: &QuadCell) -> bool {
        c.x0 <= self.x.1 && self.x.0 <= c.x1 && c.y0 <= self.y.1 && self.y.0 <= c.y1
    }
}

/// Brackets of zeros of `tape` on `lines` vertical and `lines` horizontal lines at random
/// positions across the square `bounds x bounds`, each scanned at `samples + 1` points.
///
/// Both signs of every bracket are established by [`crate::exact::sign_at`]. The function must be
/// continuous on the square. Zeros without a detected sign change are not found.
pub fn zero_brackets(
    tape: &Tape,
    bounds: (f64, f64),
    lines: usize,
    samples: usize,
    rng: &mut SplitMix64,
) -> Vec<ZeroBracket> {
    let (lo, hi) = bounds;
    let mut out = Vec::new();
    for line in 0..2 * lines {
        let c = lo + (hi - lo) * ((line / 2) as f64 + rng.next_f64()) / lines as f64;
        let vertical = line % 2 == 0;
        let point = |t: f64| if vertical { [c, t] } else { [t, c] };
        let f = |t: f64| tape.eval_scalar(&point(t));
        let node = |i: usize| lo + (hi - lo) * i as f64 / samples as f64;
        for i in 0..samples {
            let (mut a, mut b) = (node(i), node(i + 1));
            let (fa, fb) = (f(a), f(b));
            // A zero exactly at a node is skipped: it would need a separate argument.
            if !(fa * fb < 0.0) {
                continue;
            }
            for _ in 0..24 {
                let m = 0.5 * (a + b);
                if f(m) * fa > 0.0 { a = m } else { b = m }
            }
            // Rounding may have decided a step wrongly, so confirm the signs exactly and widen
            // the bracket if necessary.
            let mut w = b - a;
            for _ in 0..12 {
                let signs = (sign_at(tape, &point(a)), sign_at(tape, &point(b)));
                if matches!(signs, (Some(1), Some(-1)) | (Some(-1), Some(1))) {
                    let (s, t) = ((a, b), (c, c));
                    out.push(if vertical { ZeroBracket { x: t, y: s } } else { ZeroBracket { x: s, y: t } });
                    break;
                }
                a = (a - w).max(lo);
                b = (b + w).min(hi);
                w *= 2.0;
            }
        }
    }
    out
}

/// Number of brackets that contradict the plot. A bracket inside a tile requires that tile to be
/// undecided. A bracket that lies in no single tile requires an undecided tile among those it
/// touches.
pub fn missed_zeros(plot: &CertifiedPlotResult, brackets: &[ZeroBracket]) -> usize {
    brackets
        .iter()
        .filter(|b| {
            let active = |c: &&QuadCell| c.class == CellClass::ActiveBoundary;
            let mut inside = plot.cells.iter().filter(|c| b.inside(c)).peekable();
            if inside.peek().is_some() {
                !inside.all(|c| active(&c))
            } else {
                !plot.cells.iter().filter(|c| b.touches(c)).any(|c| active(&c))
            }
        })
        .count()
}

/// Number of undecided tiles that contain at least one of the brackets.
pub fn confirmed_cells(plot: &CertifiedPlotResult, brackets: &[ZeroBracket]) -> usize {
    plot.cells
        .iter()
        .filter(|c| c.class == CellClass::ActiveBoundary && brackets.iter().any(|b| b.inside(c)))
        .count()
}

/// Seed of the published benchmark.
pub const SUITE_SEED: u64 = 0x13A0_1000_2026;

/// The five families with `per_family` curves each. They share one random stream, so the curves
/// depend on `per_family`; the published suite uses 200.
pub fn families(per_family: usize) -> Vec<(&'static str, Vec<Curve>)> {
    let mut rng = SplitMix64::new(SUITE_SEED);
    vec![
        ("zero_sign_change_squared", gen_zero_sign_change(&mut rng, per_family)),
        ("cusps_and_self_intersections", gen_cusps_and_self_intersections(&mut rng, per_family)),
        ("correlated_polynomials", gen_correlated_polynomials(&mut rng, per_family)),
        ("trig_and_transcendental", gen_trig_transcendental(&mut rng, per_family)),
        ("csg_min_max_composites", gen_csg_composites(&mut rng, per_family)),
    ]
}

/// Curve chosen because it defeats round-to-nearest intervals or stresses the subdivision.
#[derive(Debug, Clone)]
pub struct HardCase {
    pub name: &'static str,
    pub curve: Curve,
    pub bounds: (f64, f64),
    /// Points that lie on the curve exactly, taking decimal constants literally.
    pub on_curve: Vec<(f64, f64)>,
}

/// Hard cases, all on square domains.
pub fn hard_cases() -> Vec<HardCase> {
    let grid = |f: fn(f64) -> (f64, f64)| (-8..=8).map(|k| f(k as f64 / 8.0)).collect::<Vec<_>>();
    let case = |name, src: &str, sign: &str, bounds, on_curve| HardCase {
        name,
        curve: Curve {
            expr: parse_expr(src).expect("hard case"),
            sign_changing: parse_expr(sign).expect("hard case"),
            near_zero: None,
        },
        bounds,
        on_curve,
    };
    let same = |name, src: &'static str, bounds, on_curve| case(name, src, src, bounds, on_curve);
    let diagonal: fn(f64) -> (f64, f64) = |t| (t, t);
    let y_axis: fn(f64) -> (f64, f64) = |t| (0.0, t);
    vec![
        same("cancelling_offset_1e16", "x + 1e16 - 1e16 - y", (-1.0, 1.0), grid(diagonal)),
        same("cancelling_offset_1e9", "x + 1e9 - 1e9 - y", (0.0, 6e-8), vec![(0.0, 0.0), (3e-8, 3e-8)]),
        case("double_line_rounded_sqrt", "x^2 + sqrt(2) * sqrt(2) - 2", "x", (-4.0, 4.0), grid(y_axis)),
        case("double_line_decimal_sum", "x^2 + 0.1 + 0.2 - 0.3", "x", (-4.0, 4.0), grid(y_axis)),
        case("isolated_point_rounded_sqrt", "x^2 + y^2 + sqrt(2)^2 - 2", "1", (-1.0, 1.0), vec![(0.0, 0.0)]),
        case("double_diagonal_through_corners", "(x - y)^2", "x - y", (-1.0, 1.0), grid(diagonal)),
        same("cusp_at_tile_corner", "x^2 - y^3", (-1.0, 1.0), vec![(0.0, 0.0), (1.0, 1.0), (-0.125, 0.25), (0.125, 0.25)]),
        same("tangent_circles", "(x^2 + y^2 - 1) * ((x - 2)^2 + y^2 - 1)", (-3.0, 3.0), vec![(1.0, 0.0), (0.0, 1.0), (0.0, -1.0), (2.0, 1.0), (3.0, 0.0)]),
        same("monkey_saddle", "x^3 - 3 * x * y^2", (-1.0, 1.0), grid(y_axis)),
        same("product_sine", "sin(x * y)", (-6.0, 6.0), grid(y_axis)),
        same("reciprocal_branches", "x * y - 1", (-4.0, 4.0), vec![(1.0, 1.0), (-1.0, -1.0), (0.25, 4.0), (-4.0, -0.25)]),
        same("far_circle", "(x - 1000000)^2 + (y - 1000000)^2 - 1", (999_998.0, 1_000_002.0), vec![(1_000_001.0, 1_000_000.0), (1_000_000.0, 999_999.0)]),
        same("small_circle", "x^2 + y^2 - 0.00006103515625", (-1.0, 1.0), vec![(0.0078125, 0.0), (0.0, -0.0078125)]),
        same("steep_exponential", "exp(20 * x) - y", (-1.0, 1.0), vec![(0.0, 1.0)]),
        same("large_argument_sine", "sin(1000000 * x) - y", (-1e-5, 1e-5), vec![(0.0, 0.0)]),
        same("odd_power_seven", "x^7 - y^5", (-1.0, 1.0), vec![(0.0, 0.0), (1.0, 1.0), (-1.0, -1.0)]),
    ]
}

fn gen_zero_sign_change(rng: &mut SplitMix64, count: usize) -> Vec<Curve> {
    let x = Expr::var("x");
    let y = Expr::var("y");
    let mut out = Vec::with_capacity(count);
    for i in 0..count {
        let (inner, near_zero) = match i % 3 {
            0 => {
                // Squared circle: ((x - cx)^2 + (y - cy)^2 - r^2)^2 = 0
                let cx = -0.8 + 1.6 * rng.next_f64();
                let cy = -0.8 + 1.6 * rng.next_f64();
                let r = 0.6 + 1.1 * rng.next_f64();
                let dx = Expr::sub(x.clone(), Expr::num(cx));
                let dy = Expr::sub(y.clone(), Expr::num(cy));
                let inner = Expr::sub(Expr::add(Expr::sq(dx), Expr::sq(dy)), Expr::num(r * r));
                (inner, (cx + r, cy))
            }
            1 => {
                // Squared ellipse: (a*(x - cx)^2 + b*(y - cy)^2 - r^2)^2 = 0
                let cx = -0.6 + 1.2 * rng.next_f64();
                let cy = -0.6 + 1.2 * rng.next_f64();
                let a = 0.7 + 1.3 * rng.next_f64();
                let b = 0.7 + 1.3 * rng.next_f64();
                let r2 = 0.8 + 1.4 * rng.next_f64();
                let dx = Expr::sub(x.clone(), Expr::num(cx));
                let dy = Expr::sub(y.clone(), Expr::num(cy));
                let inner = Expr::sub(
                    Expr::add(Expr::mul(Expr::num(a), Expr::sq(dx)), Expr::mul(Expr::num(b), Expr::sq(dy))),
                    Expr::num(r2),
                );
                let wx = cx + (r2 / a).sqrt();
                (inner, (wx, cy))
            }
            _ => {
                // Squared parabola: (a*x^2 - y - c)^2 = 0
                let a = 0.3 + 0.8 * rng.next_f64();
                let c = -0.8 + 1.6 * rng.next_f64();
                let inner = Expr::sub(
                    Expr::sub(Expr::mul(Expr::num(a), Expr::sq(x.clone())), y.clone()),
                    Expr::num(c),
                );
                (inner, (0.0, -c))
            }
        };
        out.push(Curve {
            expr: Expr::sq(inner.clone()),
            sign_changing: inner,
            near_zero: Some(near_zero),
        });
    }
    out
}

fn gen_cusps_and_self_intersections(rng: &mut SplitMix64, count: usize) -> Vec<Curve> {
    let x = Expr::var("x");
    let y = Expr::var("y");
    let mut out = Vec::with_capacity(count);
    for i in 0..count {
        let expr = match i % 4 {
            0 => {
                // Cuspidal cubic: y^2 - a * (x - cx)^3 = 0
                let a = 0.4 + 1.4 * rng.next_f64();
                let cx = -0.6 + 1.2 * rng.next_f64();
                let dx = Expr::sub(x.clone(), Expr::num(cx));
                Expr::sub(
                    Expr::sq(y.clone()),
                    Expr::mul(Expr::num(a), Expr::mul(Expr::sq(dx.clone()), dx)),
                )
            }
            1 => {
                // Bernoulli lemniscate: (x^2 + y^2)^2 - a * (x^2 - y^2) = 0
                let a = 1.0 + 3.0 * rng.next_f64();
                let r2 = Expr::add(Expr::sq(x.clone()), Expr::sq(y.clone()));
                let diff = Expr::sub(Expr::sq(x.clone()), Expr::sq(y.clone()));
                Expr::sub(Expr::sq(r2), Expr::mul(Expr::num(a), diff))
            }
            2 => {
                // Nodal cubic: y^2 - x^2 * (x + a) = 0
                let a = 0.5 + 1.5 * rng.next_f64();
                Expr::sub(
                    Expr::sq(y.clone()),
                    Expr::mul(Expr::sq(x.clone()), Expr::add(x.clone(), Expr::num(a))),
                )
            }
            _ => {
                // Crossing hyperbola/grid: (x^2 - a)*(y^2 - b) = 0
                let a = 0.5 + 2.0 * rng.next_f64();
                let b = 0.5 + 2.0 * rng.next_f64();
                Expr::mul(
                    Expr::sub(Expr::sq(x.clone()), Expr::num(a)),
                    Expr::sub(Expr::sq(y.clone()), Expr::num(b)),
                )
            }
        };
        out.push(Curve::simple(expr));
    }
    out
}

fn gen_correlated_polynomials(rng: &mut SplitMix64, count: usize) -> Vec<Curve> {
    let x = Expr::var("x");
    let y = Expr::var("y");
    let mut out = Vec::with_capacity(count);
    for i in 0..count {
        let expr = match i % 3 {
            0 => {
                // Logistic-like correlated sum: x*(a - x) + y*(b - y) - c = 0 (always real-valued for c < 0.5)
                let a = rng.gen_range_i64(1, 3);
                let b = rng.gen_range_i64(1, 3);
                let c = 0.05 + 0.35 * rng.next_f64();
                Expr::sub(
                    Expr::add(
                        Expr::mul(x.clone(), Expr::sub(Expr::int(a), x.clone())),
                        Expr::mul(y.clone(), Expr::sub(Expr::int(b), y.clone())),
                    ),
                    Expr::num(c),
                )
            }
            1 => {
                // Correlated quadratic with linear cancellation: x^2 - a*x + y^2 - b*y + c = 0
                let a = rng.gen_nonzero_i64(2);
                let b = rng.gen_nonzero_i64(2);
                let c = -1.0 + 1.2 * rng.next_f64();
                Expr::add(
                    Expr::add(
                        Expr::sub(Expr::sq(x.clone()), Expr::mul(Expr::int(a), x.clone())),
                        Expr::sub(Expr::sq(y.clone()), Expr::mul(Expr::int(b), y.clone())),
                    ),
                    Expr::num(c),
                )
            }
            _ => {
                // Expanded factorable bilinear form: x*y + x*a + y*b - c = 0
                let a = rng.gen_nonzero_i64(2);
                let b = rng.gen_nonzero_i64(2);
                let c = rng.gen_nonzero_i64(3);
                Expr::sub(
                    Expr::add(
                        Expr::add(
                            Expr::mul(x.clone(), y.clone()),
                            Expr::mul(x.clone(), Expr::int(a)),
                        ),
                        Expr::mul(y.clone(), Expr::int(b)),
                    ),
                    Expr::int(c),
                )
            }
        };
        out.push(Curve::simple(expr));
    }
    out
}

fn gen_trig_transcendental(rng: &mut SplitMix64, count: usize) -> Vec<Curve> {
    let x = Expr::var("x");
    let y = Expr::var("y");
    let mut out = Vec::with_capacity(count);
    for i in 0..count {
        let expr = match i % 3 {
            0 => {
                // sin(a*x) - k*x + y^2 - b*y = 0
                let a = 0.8 + 1.2 * rng.next_f64();
                let k = 0.3 + 0.6 * rng.next_f64();
                let b = 0.5 + 1.5 * rng.next_f64();
                Expr::add(
                    Expr::sub(
                        Expr::unary(UnaryOp::Sin, Expr::mul(Expr::num(a), x.clone())),
                        Expr::mul(Expr::num(k), x.clone()),
                    ),
                    Expr::sub(Expr::sq(y.clone()), Expr::mul(Expr::num(b), y.clone())),
                )
            }
            1 => {
                // sin(a*x) + cos(b*y) - c = 0
                let a = 0.8 + 1.6 * rng.next_f64();
                let b = 0.8 + 1.6 * rng.next_f64();
                let c = -0.8 + 1.6 * rng.next_f64();
                Expr::sub(
                    Expr::add(
                        Expr::unary(UnaryOp::Sin, Expr::mul(Expr::num(a), x.clone())),
                        Expr::unary(UnaryOp::Cos, Expr::mul(Expr::num(b), y.clone())),
                    ),
                    Expr::num(c),
                )
            }
            _ => {
                // exp(0.35 * x) - y^2 - c = 0
                let s = 0.25 + 0.3 * rng.next_f64();
                let c = 0.2 + 0.8 * rng.next_f64();
                Expr::sub(
                    Expr::sub(
                        Expr::unary(UnaryOp::Exp, Expr::mul(Expr::num(s), x.clone())),
                        Expr::sq(y.clone()),
                    ),
                    Expr::num(c),
                )
            }
        };
        out.push(Curve::simple(expr));
    }
    out
}

fn gen_csg_composites(rng: &mut SplitMix64, count: usize) -> Vec<Curve> {
    let x = Expr::var("x");
    let y = Expr::var("y");
    let mut out = Vec::with_capacity(count);
    for i in 0..count {
        let cx1 = -1.4 + 1.0 * rng.next_f64();
        let cy1 = -1.0 + 2.0 * rng.next_f64();
        let r1 = 0.7 + 0.7 * rng.next_f64();
        let cx2 = 0.4 + 1.0 * rng.next_f64();
        let cy2 = -1.0 + 2.0 * rng.next_f64();
        let r2 = 0.7 + 0.7 * rng.next_f64();

        let d1 = Expr::sub(
            Expr::add(
                Expr::sq(Expr::sub(x.clone(), Expr::num(cx1))),
                Expr::sq(Expr::sub(y.clone(), Expr::num(cy1))),
            ),
            Expr::num(r1 * r1),
        );
        let d2 = Expr::sub(
            Expr::add(
                Expr::sq(Expr::sub(x.clone(), Expr::num(cx2))),
                Expr::sq(Expr::sub(y.clone(), Expr::num(cy2))),
            ),
            Expr::num(r2 * r2),
        );
        let expr = if i % 2 == 0 {
            Expr::binary(BinOp::Min, d1, d2)
        } else {
            let box_sdf = Expr::binary(
                BinOp::Max,
                Expr::sub(Expr::unary(UnaryOp::Abs, x.clone()), Expr::num(1.5)),
                Expr::sub(Expr::unary(UnaryOp::Abs, y.clone()), Expr::num(1.5)),
            );
            Expr::binary(BinOp::Max, d1, box_sdf)
        };
        out.push(Curve::simple(expr));
    }
    out
}
