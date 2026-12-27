//! Metric tensors written as text, compiled by Abscissa and differentiated by Spissitude (C++)
//! through `cartesian_spissitude_christoffel_tape`.
//!
//! The Christoffel symbols are checked in two independent ways: against the closed forms of the
//! Schwarzschild and Kerr metrics, and against the equations that define them, symmetry and metric
//! compatibility, with the metric derivatives taken symbolically by `differentiate`.

use abscissa::{CartesianTapeView, Expr, SplitMix64, Tape, differentiate, parse_expr};

unsafe extern "C" {
    fn cartesian_spissitude_christoffel_tape(components: *const CartesianTapeView, x: *const f64, out_gamma: *mut f64) -> i32;
}

const COORDINATES: [&str; 4] = ["t", "r", "theta", "phi"];
const NO_TAPE: CartesianTapeView = CartesianTapeView {
    instrs: std::ptr::null(),
    num_instrs: 0,
    consts: std::ptr::null(),
    num_consts: 0,
    num_regs: 0,
    output_reg: 0,
};

/// `Gamma^m_{ab}` at `[m][a][b]`.
type Christoffel = [[[f64; 4]; 4]; 4];

/// A metric in Boyer-Lindquist coordinates with M = 1, upper triangle in the order of `TapeMetric`.
struct Metric {
    expressions: Vec<Option<Expr>>,
    tapes: Vec<Option<Tape>>,
}

/// Position of component (m, n) in the upper triangle.
fn slot(m: usize, n: usize) -> usize {
    let (m, n) = (m.min(n), m.max(n));
    m * (7 - m) / 2 + n
}

impl Metric {
    fn new(components: &[(usize, usize, &str)], spin: f64) -> Self {
        let mut expressions = vec![None; 10];
        for &(m, n, text) in components {
            expressions[slot(m, n)] = Some(parse_expr(text).unwrap().substitute("a", &Expr::num(spin)));
        }
        let tapes = expressions.iter().map(|e| e.as_ref().map(|e| Tape::compile(e, &COORDINATES))).collect();
        Metric { expressions, tapes }
    }

    fn schwarzschild() -> Self {
        let parts = [
            (0, 0, "-(1 - 2 / r)"),
            (1, 1, "1 / (1 - 2 / r)"),
            (2, 2, "r^2"),
            (3, 3, "r^2 * sin(theta)^2"),
        ];
        Self::new(&parts, 0.0)
    }

    fn kerr(spin: f64) -> Self {
        let parts = [
            (0, 0, "-(1 - 2 * r / (r^2 + a^2 * cos(theta)^2))"),
            (0, 3, "-2 * a * r * sin(theta)^2 / (r^2 + a^2 * cos(theta)^2)"),
            (1, 1, "(r^2 + a^2 * cos(theta)^2) / (r^2 - 2 * r + a^2)"),
            (2, 2, "r^2 + a^2 * cos(theta)^2"),
            (3, 3, "(r^2 + a^2 + 2 * a^2 * r * sin(theta)^2 / (r^2 + a^2 * cos(theta)^2)) * sin(theta)^2"),
        ];
        Self::new(&parts, spin)
    }

    fn christoffel(&self, x: &[f64; 4]) -> Result<Christoffel, i32> {
        let views: Vec<_> = self.tapes.iter().map(|t| t.as_ref().map_or(NO_TAPE, Tape::as_ffi_view)).collect();
        let mut gamma = [[[0.0; 4]; 4]; 4];
        let status = unsafe { cartesian_spissitude_christoffel_tape(views.as_ptr(), x.as_ptr(), gamma.as_mut_ptr().cast()) };
        if status == 0 { Ok(gamma) } else { Err(status) }
    }
}

/// Closed forms for M = 1. For `a = 0` they reduce to the Schwarzschild symbols.
fn kerr_closed_form(a: f64, x: &[f64; 4]) -> Christoffel {
    let (r, (s, c)) = (x[1], x[2].sin_cos());
    let (a2, r2, s2, c2) = (a * a, r * r, s * s, c * c);
    let sigma = r2 + a2 * c2;
    let delta = r2 - 2.0 * r + a2;
    let (sigma2, sigma3) = (sigma * sigma, sigma * sigma * sigma);
    let q = r2 - a2 * c2;
    let big_a = (r2 + a2) * (r2 + a2) - a2 * delta * s2;
    let mut g = [[[0.0; 4]; 4]; 4];
    let mut set = |m: usize, i: usize, j: usize, v: f64| {
        g[m][i][j] = v;
        g[m][j][i] = v;
    };
    set(0, 0, 1, (r2 + a2) * q / (sigma2 * delta));
    set(0, 0, 2, -2.0 * a2 * r * s * c / sigma2);
    set(0, 1, 3, a * s2 * (a2 * c2 * (a2 - r2) - r2 * (a2 + 3.0 * r2)) / (sigma2 * delta));
    set(0, 2, 3, 2.0 * a2 * a * r * s2 * s * c / sigma2);
    set(1, 0, 0, delta * q / sigma3);
    set(1, 0, 3, -a * s2 * delta * q / sigma3);
    set(1, 1, 1, (r * a2 * s2 - q) / (sigma * delta));
    set(1, 1, 2, -a2 * s * c / sigma);
    set(1, 2, 2, -r * delta / sigma);
    set(1, 3, 3, delta * s2 / sigma3 * (a2 * s2 * q - r * sigma2));
    set(2, 0, 0, -2.0 * a2 * r * s * c / sigma3);
    set(2, 0, 3, 2.0 * a * r * (r2 + a2) * s * c / sigma3);
    set(2, 1, 1, a2 * s * c / (sigma * delta));
    set(2, 1, 2, r / sigma);
    set(2, 2, 2, -a2 * s * c / sigma);
    set(2, 3, 3, -s * c / sigma3 * (big_a * sigma + (r2 + a2) * 2.0 * a2 * r * s2));
    set(3, 0, 1, a * q / (sigma2 * delta));
    set(3, 0, 2, -2.0 * a * r * c / (s * sigma2));
    set(3, 1, 3, (r * sigma2 + (a2 * a2 * s2 * c2 - r2 * (sigma + r2 + a2))) / (sigma2 * delta));
    set(3, 2, 3, c / (s * sigma2) * (sigma2 + 2.0 * a2 * r * s2));
    g
}

/// Largest deviation of the 64 symbols, relative with a floor of 1e-3 of the largest symbol.
fn deviation(got: &Christoffel, want: &Christoffel) -> f64 {
    let pairs = || got.iter().flatten().flatten().zip(want.iter().flatten().flatten());
    let floor = 1e-3 * pairs().fold(0.0f64, |m, (_, w)| m.max(w.abs()));
    pairs().fold(0.0, |m, (g, w)| m.max((g - w).abs() / w.abs().max(floor)))
}

fn random_point(rng: &mut SplitMix64, horizon: f64) -> [f64; 4] {
    let r = horizon + 0.1 + 30.0 * rng.next_f64();
    [rng.next_f64(), r, 0.1 + 2.9 * rng.next_f64(), 6.0 * rng.next_f64()]
}

#[test]
fn compiled_metrics_give_the_closed_form_christoffel_symbols() {
    let mut rng = SplitMix64::new(10);
    for (name, spin, metric, tolerance) in [
        ("Schwarzschild", 0.0, Metric::schwarzschild(), 1e-13),
        ("Kerr a = 0", 0.0, Metric::kerr(0.0), 1e-12),
        ("Kerr a = 0.9", 0.9, Metric::kerr(0.9), 1e-11),
        ("Kerr a = -0.998", -0.998, Metric::kerr(-0.998), 1e-11),
    ] {
        let mut worst = 0.0f64;
        for _ in 0..2000 {
            let x = random_point(&mut rng, 1.0 + f64::sqrt(1.0 - spin * spin));
            let gamma = metric.christoffel(&x).unwrap();
            let d = deviation(&gamma, &kerr_closed_form(spin, &x));
            assert!(d < tolerance, "{} at {:?}: {:e}", name, x, d);
            worst = worst.max(d);
        }
        println!("{name}: largest deviation from the closed form {worst:.2e}");
    }
}

/// The Levi-Civita connection is the only symmetric one with
/// `d_l g_mn = Gamma^k_lm g_kn + Gamma^k_ln g_mk`.
#[test]
fn christoffel_symbols_are_symmetric_and_compatible_with_the_symbolic_metric_derivatives() {
    let mut rng = SplitMix64::new(11);
    for (metric, spin) in [(Metric::schwarzschild(), 0.0), (Metric::kerr(0.7), 0.7)] {
        let derivatives: Vec<Vec<Option<Tape>>> = COORDINATES
            .iter()
            .map(|l| {
                let d = |e: &Expr| Tape::compile(&differentiate(e, l), &COORDINATES);
                metric.expressions.iter().map(|e| e.as_ref().map(d)).collect()
            })
            .collect();
        for _ in 0..500 {
            let x = random_point(&mut rng, 1.0 + f64::sqrt(1.0 - spin * spin));
            let gamma = metric.christoffel(&x).unwrap();
            let at = |t: &Option<Tape>| t.as_ref().map_or(0.0, |t| t.eval_scalar(&x));
            let g = |m: usize, n: usize| at(&metric.tapes[slot(m, n)]);
            for l in 0..4 {
                for m in 0..4 {
                    for n in 0..4 {
                        assert_eq!(gamma[m][l][n], gamma[m][n][l]);
                        let want = at(&derivatives[l][slot(m, n)]);
                        let terms = (0..4).flat_map(|k| [gamma[k][l][m] * g(k, n), gamma[k][l][n] * g(m, k)]);
                        let (sum, size) = terms.fold((0.0, want.abs()), |(s, z), t| (s + t, f64::max(z, t.abs())));
                        assert!((sum - want).abs() <= 1e-11 * size, "d_{} g_{}{} at {:?}: {} and {}", l, m, n, x, sum, want);
                    }
                }
            }
        }
    }
}

#[test]
fn singular_metrics_and_foreign_inputs_are_refused() {
    let x = [0.0, 6.0, 1.0, 0.0];
    let mut metric = Metric::schwarzschild();
    assert_eq!(metric.christoffel(&[0.0, 6.0, 0.0, 0.0]), Err(2), "the polar axis is a coordinate singularity");
    metric.tapes[slot(1, 1)] = None;
    assert_eq!(metric.christoffel(&x), Err(2));
    let five = ["t", "r", "theta", "phi", "extra"];
    metric.tapes[slot(1, 1)] = Some(Tape::compile(&parse_expr("extra").unwrap(), &five));
    assert_eq!(metric.christoffel(&x), Err(1));
}
