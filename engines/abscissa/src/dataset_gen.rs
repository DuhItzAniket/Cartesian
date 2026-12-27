//! Deterministic synthetic expression generator and dataset exporter (`Abscissa`).
//!
//! Three kinds of samples are produced:
//!   1. Explicit 1D functions `y = f(x)`
//!   2. Implicit 2D curves `F(x, y) = 0`
//!   3. Symbolic derivative pairs `(f(x), f'(x))` compared numerically with forward-mode AD
//!
//! [`DatasetGenerator`] draws from small families with integer coefficients and is used for
//! benchmarks; its draws repeat. The exporter ([`DatasetGenerator::export_sharded_dataset`])
//! draws from wider families, emits points on the zero set for implicit curves, removes samples
//! whose targets have the same [`canonical_form`], and assigns the split by a hash of that form.

use crate::ast::{BinOp, Expr, UnaryOp};
use crate::diff::differentiate;
use crate::egraph::{CostModel, simplify_certified, simplify_numeric};
use crate::tape::{Interval, Tape};
use std::collections::{BTreeMap, HashSet};
use std::fmt::Write as _;
use std::io::Write;
use std::path::Path;

/// Deterministic 64-bit SplitMix64 PRNG (zero external crates).
#[derive(Debug, Clone, Copy)]
pub struct SplitMix64 {
    state: u64,
}

impl SplitMix64 {
    pub fn new(seed: u64) -> Self {
        Self { state: seed }
    }

    #[inline]
    pub fn next_u64(&mut self) -> u64 {
        self.state = self.state.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.state;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^ (z >> 31)
    }

    /// Uniform f64 in `[0.0, 1.0)`.
    #[inline]
    pub fn next_f64(&mut self) -> f64 {
        ((self.next_u64() >> 11) as f64) * (1.0 / ((1u64 << 53) as f64))
    }

    #[inline]
    pub fn gen_range_usize(&mut self, bound: usize) -> usize {
        debug_assert!(bound > 0);
        (self.next_u64() as usize) % bound
    }

    #[inline]
    pub fn gen_range_i64(&mut self, lo: i64, hi_inclusive: i64) -> i64 {
        debug_assert!(lo <= hi_inclusive);
        let span = (hi_inclusive - lo) as u64 + 1;
        lo + (self.next_u64() % span) as i64
    }

    #[inline]
    pub fn gen_nonzero_i64(&mut self, max_abs: i64) -> i64 {
        loop {
            let v = self.gen_range_i64(-max_abs, max_abs);
            if v != 0 {
                return v;
            }
        }
    }
}

/// Category of generated synthetic mathematical sample.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SampleKind {
    Explicit1D,
    Implicit2D,
    DerivativePair,
}

/// Configuration for [`DatasetGenerator`].
#[derive(Debug, Clone)]
pub struct DatasetGenConfig {
    pub seed: u64,
    /// Number of scalar evaluation samples per expression (for 2D implicit, uses an `n x n` grid where `n = floor(sqrt(num_points))`).
    pub num_points: usize,
    pub domain_min: f64,
    pub domain_max: f64,
    pub max_depth: usize,
    /// If true, runs proof-carrying E-graph `CostModel::IntervalTight` simplification on each generated expression.
    pub use_egraph: bool,
    /// State budget for E-graph saturation when `use_egraph == true`.
    pub egraph_max_states: usize,
}

impl Default for DatasetGenConfig {
    fn default() -> Self {
        Self {
            seed: 0xCA7E_51A4_2026_0001,
            num_points: 64,
            domain_min: -4.0,
            domain_max: 4.0,
            max_depth: 3,
            use_egraph: false,
            egraph_max_states: 64,
        }
    }
}

/// A single verified synthetic mathematical expression sample.
#[derive(Debug, Clone)]
pub struct SyntheticSample {
    pub kind: SampleKind,
    pub expr: Expr,
    pub simplified_expr: Expr,
    pub derivative: Option<Expr>,
    pub prefix_tokens: Vec<String>,
    pub scalar_samples: Vec<f64>,
    pub interval_range: Interval,
    pub derivative_max_abs_err: Option<f64>,
    pub egraph_cert_steps: usize,
    pub orig_var_occ: usize,
    pub opt_var_occ: usize,
}

impl SyntheticSample {
    /// Whether every computed value lies in the interval enclosure over the domain, without any
    /// tolerance.
    pub fn samples_enclosed(&self) -> bool {
        self.scalar_samples.iter().all(|&v| self.interval_range.contains(v))
    }
}

/// Aggregate throughput & verification summary over a generated batch.
#[derive(Debug, Clone, Default)]
pub struct BatchSummary {
    pub total_generated: usize,
    pub explicit_1d_count: usize,
    pub implicit_2d_count: usize,
    pub derivative_pair_count: usize,
    pub total_prefix_tokens: usize,
    pub total_egraph_steps: usize,
    pub total_var_occ_saved: usize,
    pub max_derivative_error: f64,
    pub all_interval_sound: bool,
}

/// High-speed deterministic synthetic mathematical expression generator.
#[derive(Debug, Clone)]
pub struct DatasetGenerator {
    rng: SplitMix64,
    config: DatasetGenConfig,
    grid_1d: Vec<f64>,
    grid_2d: Vec<(f64, f64)>,
}

impl DatasetGenerator {
    pub fn new(config: DatasetGenConfig) -> Self {
        let n1 = config.num_points.max(2);
        let mut grid_1d = Vec::with_capacity(n1);
        for i in 0..n1 {
            let t = (i as f64) / ((n1 - 1) as f64);
            grid_1d.push(config.domain_min + t * (config.domain_max - config.domain_min));
        }

        let side = (config.num_points as f64).sqrt().round().max(2.0) as usize;
        let mut grid_2d = Vec::with_capacity(side * side);
        for iy in 0..side {
            let ty = (iy as f64) / ((side - 1) as f64);
            let y = config.domain_min + ty * (config.domain_max - config.domain_min);
            for ix in 0..side {
                let tx = (ix as f64) / ((side - 1) as f64);
                let x = config.domain_min + tx * (config.domain_max - config.domain_min);
                grid_2d.push((x, y));
            }
        }

        Self {
            rng: SplitMix64::new(config.seed),
            config,
            grid_1d,
            grid_2d,
        }
    }

    pub fn config(&self) -> &DatasetGenConfig {
        &self.config
    }

    fn simplify_expr(&self, expr: &Expr) -> (Expr, usize) {
        if self.config.use_egraph {
            let cert = simplify_certified(expr, CostModel::IntervalTight, self.config.egraph_max_states);
            (cert.optimized, cert.steps.len())
        } else {
            (simplify_numeric(expr), 0)
        }
    }

    fn random_recursive_1d(&mut self, depth: usize, smooth_only: bool) -> Expr {
        if depth == 0 {
            if self.rng.gen_range_usize(4) == 0 {
                return Expr::int(self.rng.gen_nonzero_i64(4));
            }
            return Expr::var("x");
        }
        let roll = self.rng.gen_range_usize(10);
        if roll < 3 {
            let child = self.random_recursive_1d(depth - 1, smooth_only);
            let op = match self.rng.gen_range_usize(if smooth_only { 4 } else { 5 }) {
                0 => UnaryOp::Sin,
                1 => UnaryOp::Cos,
                2 => UnaryOp::Square,
                3 => UnaryOp::Neg,
                _ => UnaryOp::Abs,
            };
            Expr::unary(op, child)
        } else {
            let lhs = self.random_recursive_1d(depth - 1, smooth_only);
            let rhs = self.random_recursive_1d(depth - 1, smooth_only);
            let op = match self.rng.gen_range_usize(3) {
                0 => BinOp::Add,
                1 => BinOp::Sub,
                _ => BinOp::Mul,
            };
            Expr::binary(op, lhs, rhs)
        }
    }

    fn sample_explicit_1d_expr(&mut self, smooth_only: bool) -> Expr {
        let family = self.rng.gen_range_usize(5);
        match family {
            0 => {
                // Expanded polynomial with factorable / squarable terms (ideal for interval tightening!)
                let a = self.rng.gen_nonzero_i64(3);
                let b = self.rng.gen_range_i64(-4, 4);
                let c = self.rng.gen_range_i64(-5, 5);
                let term_sq = Expr::mul(Expr::int(a), Expr::mul(Expr::var("x"), Expr::var("x")));
                let term_lin = Expr::mul(Expr::int(b), Expr::var("x"));
                Expr::add(Expr::add(term_sq, term_lin), Expr::int(c))
            }
            1 => {
                // Trigonometric wave composition
                let a = self.rng.gen_nonzero_i64(4);
                let b = self.rng.gen_nonzero_i64(3);
                let c = self.rng.gen_range_i64(-3, 3);
                let d = self.rng.gen_range_i64(-3, 3);
                let s = Expr::mul(
                    Expr::int(a),
                    Expr::unary(UnaryOp::Sin, Expr::add(Expr::mul(Expr::int(b), Expr::var("x")), Expr::int(c))),
                );
                if d == 0 {
                    s
                } else {
                    Expr::add(s, Expr::mul(Expr::int(d), Expr::unary(UnaryOp::Cos, Expr::var("x"))))
                }
            }
            2 => {
                // Gaussian / damped harmonic envelope: a * exp(-0.25 * sq(x - x0)) + b * cos(w * x)
                let a = self.rng.gen_nonzero_i64(4);
                let x0 = self.rng.gen_range_i64(-2, 2);
                let w = self.rng.gen_nonzero_i64(3);
                let b = self.rng.gen_range_i64(-2, 2);
                let shifted = Expr::sub(Expr::var("x"), Expr::int(x0));
                let gauss = Expr::mul(
                    Expr::int(a),
                    Expr::unary(UnaryOp::Exp, Expr::mul(Expr::num(-0.25), Expr::sq(shifted))),
                );
                if b == 0 {
                    gauss
                } else {
                    Expr::add(
                        gauss,
                        Expr::mul(Expr::int(b), Expr::unary(UnaryOp::Cos, Expr::mul(Expr::int(w), Expr::var("x")))),
                    )
                }
            }
            3 => {
                // Smooth rational or strictly-positive radical/log: (a*x + b) / (sq(x) + c)
                let a = self.rng.gen_nonzero_i64(4);
                let b = self.rng.gen_range_i64(-4, 4);
                let c = self.rng.gen_range_i64(1, 5);
                let denom = Expr::add(Expr::sq(Expr::var("x")), Expr::int(c));
                if self.rng.gen_range_usize(2) == 0 {
                    Expr::div(Expr::add(Expr::mul(Expr::int(a), Expr::var("x")), Expr::int(b)), denom)
                } else {
                    Expr::add(
                        Expr::mul(Expr::int(a), Expr::unary(UnaryOp::Ln, denom)),
                        Expr::int(b),
                    )
                }
            }
            _ => {
                let d = self.config.max_depth.clamp(1, 3);
                let raw = self.random_recursive_1d(d, smooth_only);
                if raw.var_occurrences() == 0 {
                    Expr::add(raw, Expr::var("x"))
                } else {
                    raw
                }
            }
        }
    }

    fn sample_implicit_2d_expr(&mut self) -> Expr {
        let family = self.rng.gen_range_usize(5);
        match family {
            0 => {
                // Shifted ellipse / circle in expanded form (x-cx)*(x-cx) + (y-cy)*(y-cy) - r2
                let cx = self.rng.gen_range_i64(-2, 2);
                let cy = self.rng.gen_range_i64(-2, 2);
                let ax = self.rng.gen_range_i64(1, 3);
                let ay = self.rng.gen_range_i64(1, 3);
                let r2 = self.rng.gen_range_i64(2, 9);
                let dx = Expr::sub(Expr::var("x"), Expr::int(cx));
                let dy = Expr::sub(Expr::var("y"), Expr::int(cy));
                Expr::sub(
                    Expr::add(
                        Expr::mul(Expr::int(ax), Expr::mul(dx.clone(), dx)),
                        Expr::mul(Expr::int(ay), Expr::mul(dy.clone(), dy)),
                    ),
                    Expr::int(r2),
                )
            }
            1 => {
                // Factored/unfactored hyperbola & bilinear curve: x*y + x*k - c
                let k = self.rng.gen_nonzero_i64(3);
                let c = self.rng.gen_nonzero_i64(4);
                Expr::sub(
                    Expr::add(
                        Expr::mul(Expr::var("x"), Expr::var("y")),
                        Expr::mul(Expr::var("x"), Expr::int(k)),
                    ),
                    Expr::int(c),
                )
            }
            2 => {
                // Quartic ring / Cassini-like curve: (sq(x) + sq(y) - r2)^2 - c * sq(x)
                let r2 = self.rng.gen_range_i64(3, 8);
                let c = self.rng.gen_range_i64(1, 4);
                let ring = Expr::sub(
                    Expr::add(Expr::sq(Expr::var("x")), Expr::sq(Expr::var("y"))),
                    Expr::int(r2),
                );
                Expr::sub(Expr::sq(ring), Expr::mul(Expr::int(c), Expr::sq(Expr::var("x"))))
            }
            3 => {
                // Trigonometric implicit lattice: sin(a*x) + cos(b*y) - c
                let a = self.rng.gen_range_i64(1, 3);
                let b = self.rng.gen_range_i64(1, 3);
                let c = self.rng.gen_range_i64(-1, 1);
                Expr::sub(
                    Expr::add(
                        Expr::unary(UnaryOp::Sin, Expr::mul(Expr::int(a), Expr::var("x"))),
                        Expr::unary(UnaryOp::Cos, Expr::mul(Expr::int(b), Expr::var("y"))),
                    ),
                    Expr::int(c),
                )
            }
            _ => {
                // CSG union (min) of two disks
                let cx1 = self.rng.gen_range_i64(-2, 0);
                let cx2 = self.rng.gen_range_i64(1, 3);
                let cy1 = self.rng.gen_range_i64(-2, 2);
                let cy2 = self.rng.gen_range_i64(-2, 2);
                let r1 = self.rng.gen_range_i64(1, 4);
                let r2 = self.rng.gen_range_i64(1, 4);
                let c1 = Expr::sub(
                    Expr::add(
                        Expr::sq(Expr::sub(Expr::var("x"), Expr::int(cx1))),
                        Expr::sq(Expr::sub(Expr::var("y"), Expr::int(cy1))),
                    ),
                    Expr::int(r1),
                );
                let c2 = Expr::sub(
                    Expr::add(
                        Expr::sq(Expr::sub(Expr::var("x"), Expr::int(cx2))),
                        Expr::sq(Expr::sub(Expr::var("y"), Expr::int(cy2))),
                    ),
                    Expr::int(r2),
                );
                Expr::binary(BinOp::Min, c1, c2)
            }
        }
    }

    /// Generate a verified explicit 1D sample `y = f(x)`.
    pub fn gen_explicit_1d(&mut self) -> SyntheticSample {
        let dom = Interval::new(self.config.domain_min, self.config.domain_max);
        loop {
            let expr = self.sample_explicit_1d_expr(false);
            let (simplified, cert_steps) = self.simplify_expr(&expr);
            if simplified.var_occurrences() == 0 {
                continue;
            }
            let tape = Tape::compile(&simplified, &["x"]);
            let mut samples = Vec::with_capacity(self.grid_1d.len());
            let mut valid = true;
            for &x in &self.grid_1d {
                let v = tape.eval_scalar(&[x]);
                if !v.is_finite() || v.abs() > 1e6 {
                    valid = false;
                    break;
                }
                samples.push(v);
            }
            if !valid {
                continue;
            }
            let (iv, _) = tape.eval_interval(&[dom]);
            if !iv.lo.is_finite() || !iv.hi.is_finite() {
                continue;
            }
            let orig_var_occ = expr.var_occurrences();
            let opt_var_occ = simplified.var_occurrences();
            let prefix_tokens = simplified.to_prefix_tokens();
            return SyntheticSample {
                kind: SampleKind::Explicit1D,
                expr,
                simplified_expr: simplified,
                derivative: None,
                prefix_tokens,
                scalar_samples: samples,
                interval_range: iv,
                derivative_max_abs_err: None,
                egraph_cert_steps: cert_steps,
                orig_var_occ,
                opt_var_occ,
            };
        }
    }

    /// Generate a verified implicit 2D curve sample `F(x, y) = 0`.
    pub fn gen_implicit_2d(&mut self) -> SyntheticSample {
        let dom = Interval::new(self.config.domain_min, self.config.domain_max);
        loop {
            let expr = self.sample_implicit_2d_expr();
            let (simplified, cert_steps) = self.simplify_expr(&expr);
            let vars = simplified.free_vars();
            if !(vars.iter().any(|v| v == "x") && vars.iter().any(|v| v == "y")) {
                continue;
            }
            let tape = Tape::compile(&simplified, &["x", "y"]);
            let (iv, _) = tape.eval_interval(&[dom, dom]);
            if !iv.lo.is_finite() || !iv.hi.is_finite() || !iv.contains_zero() {
                continue;
            }
            let mut samples = Vec::with_capacity(self.grid_2d.len());
            let mut valid = true;
            for &(x, y) in &self.grid_2d {
                let v = tape.eval_scalar(&[x, y]);
                if !v.is_finite() || v.abs() > 1e6 {
                    valid = false;
                    break;
                }
                samples.push(v);
            }
            if !valid {
                continue;
            }
            let orig_var_occ = expr.var_occurrences();
            let opt_var_occ = simplified.var_occurrences();
            let prefix_tokens = simplified.to_prefix_tokens();
            return SyntheticSample {
                kind: SampleKind::Implicit2D,
                expr,
                simplified_expr: simplified,
                derivative: None,
                prefix_tokens,
                scalar_samples: samples,
                interval_range: iv,
                derivative_max_abs_err: None,
                egraph_cert_steps: cert_steps,
                orig_var_occ,
                opt_var_occ,
            };
        }
    }

    /// Generate a verified exact symbolic derivative pair `(f(x), f'(x))` cross-checked against dual AD.
    pub fn gen_derivative_pair(&mut self) -> SyntheticSample {
        let dom = Interval::new(self.config.domain_min, self.config.domain_max);
        loop {
            let expr = self.sample_explicit_1d_expr(true);
            let (simplified, cert_steps) = self.simplify_expr(&expr);
            if simplified.var_occurrences() == 0 {
                continue;
            }
            let deriv = differentiate(&simplified, "x");
            let f_tape = Tape::compile(&simplified, &["x"]);
            let d_tape = Tape::compile(&deriv, &["x"]);

            let mut samples = Vec::with_capacity(self.grid_1d.len());
            let mut max_err = 0.0f64;
            let mut valid = true;
            for &x in &self.grid_1d {
                let dual = f_tape.eval_dual(&[x], 0);
                let sym_d = d_tape.eval_scalar(&[x]);
                if !dual.val.is_finite()
                    || !dual.der.is_finite()
                    || !sym_d.is_finite()
                    || dual.val.abs() > 1e6
                    || sym_d.abs() > 1e6
                {
                    valid = false;
                    break;
                }
                let err = (dual.der - sym_d).abs();
                if err > 1e-6 * (1.0 + sym_d.abs()) {
                    valid = false;
                    break;
                }
                if err > max_err {
                    max_err = err;
                }
                samples.push(dual.val);
            }
            if !valid {
                continue;
            }
            let (iv, _) = f_tape.eval_interval(&[dom]);
            if !iv.lo.is_finite() || !iv.hi.is_finite() {
                continue;
            }
            let orig_var_occ = expr.var_occurrences();
            let opt_var_occ = simplified.var_occurrences();
            let prefix_tokens = simplified.to_prefix_tokens();
            return SyntheticSample {
                kind: SampleKind::DerivativePair,
                expr,
                simplified_expr: simplified,
                derivative: Some(deriv),
                prefix_tokens,
                scalar_samples: samples,
                interval_range: iv,
                derivative_max_abs_err: Some(max_err),
                egraph_cert_steps: cert_steps,
                orig_var_occ,
                opt_var_occ,
            };
        }
    }

    /// Generate a balanced batch of `count` verified samples cycling across all 3 families.
    pub fn gen_batch(&mut self, count: usize) -> Vec<SyntheticSample> {
        let mut out = Vec::with_capacity(count);
        for i in 0..count {
            let sample = match i % 3 {
                0 => self.gen_explicit_1d(),
                1 => self.gen_implicit_2d(),
                _ => self.gen_derivative_pair(),
            };
            out.push(sample);
        }
        out
    }

    /// Stream-generate `count` verified samples and return aggregate verification statistics
    /// without retaining all sample payloads in RAM (ideal for high-throughput benchmarking).
    pub fn gen_batch_streaming(&mut self, count: usize) -> BatchSummary {
        let mut summary = BatchSummary {
            all_interval_sound: true,
            ..BatchSummary::default()
        };
        for i in 0..count {
            let s = match i % 3 {
                0 => {
                    summary.explicit_1d_count += 1;
                    self.gen_explicit_1d()
                }
                1 => {
                    summary.implicit_2d_count += 1;
                    self.gen_implicit_2d()
                }
                _ => {
                    summary.derivative_pair_count += 1;
                    self.gen_derivative_pair()
                }
            };
            summary.total_generated += 1;
            summary.total_prefix_tokens += s.prefix_tokens.len();
            summary.total_egraph_steps += s.egraph_cert_steps;
            if s.orig_var_occ > s.opt_var_occ {
                summary.total_var_occ_saved += s.orig_var_occ - s.opt_var_occ;
            }
            if let Some(err) = s.derivative_max_abs_err {
                if err > summary.max_derivative_error {
                    summary.max_derivative_error = err;
                }
            }
            summary.all_interval_sound &= s.samples_enclosed();
        }
        summary
    }
}

// ============================================================================
// Canonical form
// ============================================================================

/// Rational number in lowest terms with positive denominator. Operations return `None` on
/// overflow.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct Ratio {
    num: i128,
    den: i128,
}

impl Ratio {
    fn new(num: i128, den: i128) -> Option<Self> {
        if den == 0 {
            return None;
        }
        let (mut a, mut b) = (num.unsigned_abs(), den.unsigned_abs());
        while b != 0 {
            (a, b) = (b, a % b);
        }
        let g = i128::try_from(a.max(1)).ok()?;
        let sign = if den < 0 { -1 } else { 1 };
        Some(Self { num: (num / g).checked_mul(sign)?, den: (den / g).checked_mul(sign)? })
    }

    /// The value of the shortest decimal that denotes `v`: `0.1` is read as 1/10.
    fn from_decimal(v: f64) -> Option<Self> {
        if !v.is_finite() {
            return None;
        }
        let text = format!("{:e}", v);
        let (mantissa, exponent) = text.split_once('e')?;
        let exponent: i32 = exponent.parse().ok()?;
        let fraction = mantissa.split_once('.').map_or(0, |(_, f)| f.len() as i32);
        let digits: i128 = mantissa.replace('.', "").parse().ok()?;
        let shift = exponent - fraction;
        let scale = 10i128.checked_pow(shift.unsigned_abs())?;
        if shift >= 0 { Self::new(digits.checked_mul(scale)?, 1) } else { Self::new(digits, scale) }
    }

    fn mul(self, o: Self) -> Option<Self> {
        Self::new(self.num.checked_mul(o.num)?, self.den.checked_mul(o.den)?)
    }

    fn add(self, o: Self) -> Option<Self> {
        let num = self.num.checked_mul(o.den)?.checked_add(o.num.checked_mul(self.den)?)?;
        Self::new(num, self.den.checked_mul(o.den)?)
    }
}

/// Product of atoms with positive exponents, sorted by atom.
type Monomial = Vec<(String, u32)>;

/// Polynomial with rational coefficients whose indeterminates are variables and canonicalised
/// non-polynomial subterms. Zero coefficients are not stored.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
struct Polynomial(BTreeMap<Monomial, Ratio>);

impl Polynomial {
    const MAX_TERMS: usize = 512;

    fn constant(c: Ratio) -> Self {
        let mut p = Self::default();
        if c.num != 0 {
            p.0.insert(Monomial::new(), c);
        }
        p
    }

    fn atom(name: String) -> Self {
        Self(BTreeMap::from([(vec![(name, 1)], Ratio { num: 1, den: 1 })]))
    }

    fn add_term(&mut self, m: Monomial, c: Ratio) -> Option<()> {
        let sum = match self.0.get(&m) {
            Some(old) => old.add(c)?,
            None => c,
        };
        if sum.num == 0 {
            self.0.remove(&m);
        } else {
            self.0.insert(m, sum);
        }
        (self.0.len() <= Self::MAX_TERMS).then_some(())
    }

    fn plus(mut self, other: &Self) -> Option<Self> {
        for (m, c) in &other.0 {
            self.add_term(m.clone(), *c)?;
        }
        Some(self)
    }

    fn scaled(&self, k: Ratio) -> Option<Self> {
        let mut out = Self::default();
        for (m, c) in &self.0 {
            out.add_term(m.clone(), c.mul(k)?)?;
        }
        Some(out)
    }

    fn times(&self, other: &Self) -> Option<Self> {
        let mut out = Self::default();
        for (m1, c1) in &self.0 {
            for (m2, c2) in &other.0 {
                let mut powers: BTreeMap<&str, u32> = BTreeMap::new();
                for (atom, k) in m1.iter().chain(m2) {
                    *powers.entry(atom).or_insert(0) += k;
                }
                let m = powers.into_iter().map(|(a, k)| (a.to_string(), k)).collect();
                out.add_term(m, c1.mul(*c2)?)?;
            }
        }
        Some(out)
    }

    fn power(&self, n: u32) -> Option<Self> {
        let mut out = Self::constant(Ratio { num: 1, den: 1 });
        for _ in 0..n {
            out = out.times(self)?;
        }
        Some(out)
    }

    fn as_constant(&self) -> Option<Ratio> {
        match self.0.len() {
            0 => Some(Ratio { num: 0, den: 1 }),
            1 => self.0.get(&Monomial::new()).copied(),
            _ => None,
        }
    }

    /// Coefficient of the first monomial in the fixed order.
    fn leading(&self) -> Option<Ratio> {
        self.0.values().next().copied()
    }

    /// `(c, p)` with `self = c * p` and leading coefficient 1 in `p`.
    fn monic(&self) -> Option<(Ratio, Self)> {
        let c = self.leading()?;
        Some((c, self.scaled(Ratio::new(c.den, c.num)?)?))
    }

    fn text(&self) -> String {
        let mut out = String::new();
        for (m, c) in &self.0 {
            let _ = write!(out, "{}{}", if out.is_empty() { "" } else { "+" }, c.num);
            if c.den != 1 {
                let _ = write!(out, "/{}", c.den);
            }
            for (atom, k) in m {
                let _ = write!(out, "*{}^{}", atom, k);
            }
        }
        if out.is_empty() { "0".to_string() } else { out }
    }
}

fn to_polynomial(e: &Expr) -> Option<Polynomial> {
    const MINUS_ONE: Ratio = Ratio { num: -1, den: 1 };
    const MAX_POWER: f64 = 12.0;
    let reciprocal = |p: &Polynomial| -> Option<Polynomial> {
        if let Some(c) = p.as_constant() {
            return Some(Polynomial::constant(Ratio::new(c.den, c.num)?));
        }
        let (c, monic) = p.monic()?;
        Polynomial::atom(format!("inv({})", monic.text())).scaled(Ratio::new(c.den, c.num)?)
    };
    Some(match e {
        Expr::Num(v) => Polynomial::constant(Ratio::from_decimal(*v)?),
        Expr::Var(s) => Polynomial::atom(s.clone()),
        Expr::Unary(op, a) => {
            let a = to_polynomial(a)?;
            // sin is odd, cos and abs are even: choose the argument with positive leading
            // coefficient.
            let negative = a.leading().is_some_and(|c| c.num < 0);
            let even_argument = || if negative { a.scaled(MINUS_ONE) } else { Some(a.clone()) };
            match op {
                UnaryOp::Neg => a.scaled(MINUS_ONE)?,
                UnaryOp::Square => a.times(&a)?,
                UnaryOp::Sin => {
                    let atom = Polynomial::atom(format!("sin({})", even_argument()?.text()));
                    if negative { atom.scaled(MINUS_ONE)? } else { atom }
                }
                UnaryOp::Cos | UnaryOp::Abs => {
                    Polynomial::atom(format!("{}({})", op.name(), even_argument()?.text()))
                }
                UnaryOp::Exp | UnaryOp::Ln | UnaryOp::Sqrt => {
                    Polynomial::atom(format!("{}({})", op.name(), a.text()))
                }
            }
        }
        Expr::Binary(op, l, r) => {
            let a = to_polynomial(l)?;
            let b = to_polynomial(r)?;
            match op {
                BinOp::Add => a.plus(&b)?,
                BinOp::Sub => a.plus(&b.scaled(MINUS_ONE)?)?,
                BinOp::Mul => a.times(&b)?,
                BinOp::Div => a.times(&reciprocal(&b)?)?,
                BinOp::Pow => match **r {
                    Expr::Num(n) if n.fract() == 0.0 && n.abs() <= MAX_POWER => {
                        let base = if n < 0.0 { reciprocal(&a)? } else { a };
                        base.power(n.abs() as u32)?
                    }
                    Expr::Num(0.5) => Polynomial::atom(format!("sqrt({})", a.text())),
                    _ => Polynomial::atom(format!("rpow({};{})", a.text(), b.text())),
                },
                BinOp::Min | BinOp::Max => {
                    let (s, t) = (a.text(), b.text());
                    let (s, t) = if s <= t { (s, t) } else { (t, s) };
                    Polynomial::atom(format!("{}({};{})", op.name(), s, t))
                }
            }
        }
    })
}

/// Text that is equal for expressions related by the commutative-ring axioms, applied at every
/// depth, together with the parity of `sin`, `cos` and `abs` and the symmetry of `min` and `max`.
///
/// The form is a sorted polynomial with rational coefficients over canonicalised non-polynomial
/// subterms. Constants are read as the shortest decimals that denote them. Identities outside
/// this list, such as `sin(x)^2 + cos(x)^2 = 1`, are not recognised. If the coefficients overflow
/// 128 bits or the expansion exceeds 512 terms, the infix text is returned instead, which only
/// recognises identical trees.
pub fn canonical_form(e: &Expr) -> String {
    to_polynomial(e).map_or_else(|| format!("raw:{}", e), |p| p.text())
}

/// Canonical form of the curve `e = 0`: like [`canonical_form`], and invariant under multiplying
/// `e` by a nonzero constant.
pub fn canonical_curve(e: &Expr) -> String {
    let monic = to_polynomial(e).and_then(|p| Some(p.monic()?.1.text()));
    monic.unwrap_or_else(|| canonical_form(e)) + "=0"
}

// ============================================================================
// SHA-256, gzip and Base64
// ============================================================================

/// Incremental SHA-256 (FIPS 180-4).
#[derive(Debug, Clone)]
pub struct Sha256 {
    state: [u32; 8],
    block: [u8; 64],
    filled: usize,
    length: u64,
}

impl Default for Sha256 {
    fn default() -> Self {
        Self::new()
    }
}

impl Sha256 {
    const K: [u32; 64] = [
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4,
        0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe,
        0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f,
        0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7,
        0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc,
        0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b,
        0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116,
        0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
        0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7,
        0xc67178f2,
    ];

    pub fn new() -> Self {
        Self {
            state: [
                0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab,
                0x5be0cd19,
            ],
            block: [0; 64],
            filled: 0,
            length: 0,
        }
    }

    fn compress(&mut self) {
        let mut w = [0u32; 64];
        for (word, bytes) in w.iter_mut().zip(self.block.chunks_exact(4)) {
            *word = u32::from_be_bytes([bytes[0], bytes[1], bytes[2], bytes[3]]);
        }
        for i in 16..64 {
            let s0 = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
            let s1 = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16].wrapping_add(s0).wrapping_add(w[i - 7]).wrapping_add(s1);
        }
        let [mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut h] = self.state;
        for (k, word) in Self::K.iter().zip(w) {
            let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
            let choice = (e & f) ^ (!e & g);
            let t1 = h.wrapping_add(s1).wrapping_add(choice).wrapping_add(*k).wrapping_add(word);
            let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
            let majority = (a & b) ^ (a & c) ^ (b & c);
            let t2 = s0.wrapping_add(majority);
            (h, g, f, e) = (g, f, e, d.wrapping_add(t1));
            (d, c, b, a) = (c, b, a, t1.wrapping_add(t2));
        }
        for (s, v) in self.state.iter_mut().zip([a, b, c, d, e, f, g, h]) {
            *s = s.wrapping_add(v);
        }
    }

    pub fn update(&mut self, mut data: &[u8]) {
        self.length += data.len() as u64;
        while !data.is_empty() {
            let take = data.len().min(64 - self.filled);
            self.block[self.filled..self.filled + take].copy_from_slice(&data[..take]);
            self.filled += take;
            data = &data[take..];
            if self.filled == 64 {
                self.compress();
                self.filled = 0;
            }
        }
    }

    pub fn finish(mut self) -> [u8; 32] {
        let bits = self.length * 8;
        self.update(&[0x80]);
        while self.filled != 56 {
            self.update(&[0]);
        }
        self.update(&bits.to_be_bytes());
        let mut out = [0u8; 32];
        for (chunk, word) in out.chunks_exact_mut(4).zip(self.state) {
            chunk.copy_from_slice(&word.to_be_bytes());
        }
        out
    }

    pub fn digest(data: &[u8]) -> [u8; 32] {
        let mut h = Self::new();
        h.update(data);
        h.finish()
    }
}

/// Lower-case hexadecimal text.
pub fn to_hex(bytes: &[u8]) -> String {
    bytes.iter().fold(String::with_capacity(2 * bytes.len()), |mut s, b| {
        let _ = write!(s, "{:02x}", b);
        s
    })
}

fn crc32(data: &[u8]) -> u32 {
    const TABLE: [u32; 256] = {
        let mut table = [0u32; 256];
        let mut i = 0;
        while i < 256 {
            let mut c = i as u32;
            let mut k = 0;
            while k < 8 {
                c = if c & 1 == 1 { 0xEDB8_8320 ^ (c >> 1) } else { c >> 1 };
                k += 1;
            }
            table[i] = c;
            i += 1;
        }
        table
    };
    !data.iter().fold(!0u32, |c, b| TABLE[((c ^ *b as u32) & 0xff) as usize] ^ (c >> 8))
}

/// One gzip member (RFC 1952) holding `data` as a single DEFLATE block with fixed Huffman codes
/// and greedy matching. The header has no time stamp, so equal input gives equal output.
fn gzip_member(data: &[u8]) -> Vec<u8> {
    struct Bits {
        out: Vec<u8>,
        hold: u64,
        count: u32,
    }
    impl Bits {
        fn put(&mut self, value: u32, n: u32) {
            self.hold |= (value as u64) << self.count;
            self.count += n;
            while self.count >= 8 {
                self.out.push(self.hold as u8);
                self.hold >>= 8;
                self.count -= 8;
            }
        }
        fn code(&mut self, code: u32, n: u32) {
            self.put(code.reverse_bits() >> (32 - n), n);
        }
        fn symbol(&mut self, s: u32) {
            match s {
                0..=143 => self.code(0x30 + s, 8),
                144..=255 => self.code(0x190 + s - 144, 9),
                256..=279 => self.code(s - 256, 7),
                _ => self.code(0xC0 + s - 280, 8),
            }
        }
    }
    const WINDOW: usize = 32 * 1024;
    const MAX_MATCH: usize = 258;
    let mut b = Bits { out: vec![0x1f, 0x8b, 8, 0, 0, 0, 0, 0, 0, 0xff], hold: 0, count: 0 };
    b.put(1, 1);
    b.put(1, 2);
    let mut last = vec![usize::MAX; 1 << 15];
    let slot = |i: usize| {
        let word = u32::from_le_bytes([data[i], data[i + 1], data[i + 2], data[i + 3]]);
        (word.wrapping_mul(0x9E37_79B1) >> 17) as usize
    };
    let mut i = 0;
    while i < data.len() {
        let mut length = 0;
        let mut distance = 0;
        if i + 4 <= data.len() {
            let s = slot(i);
            let candidate = last[s];
            last[s] = i;
            if candidate != usize::MAX && i - candidate <= WINDOW {
                let limit = MAX_MATCH.min(data.len() - i);
                length = (0..limit).take_while(|&k| data[candidate + k] == data[i + k]).count();
                distance = i - candidate;
            }
        }
        if length < 4 {
            b.symbol(data[i] as u32);
            i += 1;
            continue;
        }
        if length == MAX_MATCH {
            b.symbol(285);
        } else if length < 11 {
            b.symbol(254 + length as u32);
        } else {
            let l = length as u32 - 3;
            let extra = l.ilog2() - 2;
            b.symbol(261 + 4 * extra + ((l >> extra) - 4));
            b.put(l & ((1 << extra) - 1), extra);
        }
        let d = distance as u32 - 1;
        if d < 4 {
            b.code(d, 5);
        } else {
            let extra = d.ilog2() - 1;
            b.code(2 + 2 * extra + ((d >> extra) - 2), 5);
            b.put(d & ((1 << extra) - 1), extra);
        }
        for j in i + 1..i + length {
            if j + 4 <= data.len() {
                last[slot(j)] = j;
            }
        }
        i += length;
    }
    b.symbol(256);
    b.put(0, (8 - b.count % 8) % 8);
    let mut out = b.out;
    out.extend_from_slice(&crc32(data).to_le_bytes());
    out.extend_from_slice(&(data.len() as u32).to_le_bytes());
    out
}

fn base64(data: &[u8]) -> String {
    const ALPHABET: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::with_capacity(data.len().div_ceil(3) * 4);
    for chunk in data.chunks(3) {
        let word = chunk.iter().fold(0u32, |w, b| (w << 8) | *b as u32) << (8 * (3 - chunk.len()));
        for k in 0..4 {
            if k <= chunk.len() {
                out.push(ALPHABET[(word >> (18 - 6 * k)) as usize & 63] as char);
            } else {
                out.push('=');
            }
        }
    }
    out
}

// ============================================================================
// Tokens of `CartesianMathTokenizer`
// ============================================================================

const TOKEN_VARIABLES: [&str; 16] = [
    "x", "y", "z", "w", "t", "q", "dq", "p", "m", "k", "c0", "c1", "c2", "c3", "pi", "e",
];
const TOKEN_BINARY: [&str; 7] = ["+", "-", "*", "/", "^", "min", "max"];
const TOKEN_UNARY: [&str; 10] =
    ["neg", "sin", "cos", "exp", "ln", "sqrt", "abs", "sq", "diff_x", "diff_t"];

/// Longest `token_ids` sequence, including begin, task and end tokens (`MAX_TOKEN_LEN` in
/// `data_factory.py`).
const MAX_TOKEN_IDS: usize = 120;

/// Index of a token in the 292-entry vocabulary of `research-ai/cartesian_ai/tokenizer.py`.
pub fn cartesian_token_id(token: &str) -> Option<u16> {
    let position = |list: &[&str], name: &str| list.iter().position(|t| *t == name);
    let number = |text: &str, lo: i32, hi: i32| {
        text.parse::<i32>().ok().filter(|n| (lo..=hi).contains(n)).map(|n| (n - lo) as usize)
    };
    let id = match token {
        "<PAD>" => 0,
        "<BOS>" => 1,
        "<EOS>" => 2,
        "<TASK:DATA_REG>" => 4,
        "<TASK:IMPLICIT_2D>" => 5,
        "<TASK:SYMBOLIC_DIFF>" => 9,
        _ => {
            let (class, name) = token.split_once(':')?;
            match class {
                "OP" => match position(&TOKEN_BINARY, name) {
                    Some(i) => 11 + i,
                    None => 18 + position(&TOKEN_UNARY, name)?,
                },
                "VAR" => 28 + position(&TOKEN_VARIABLES, name)?,
                "INT" => 44 + number(name, -16, 16)?,
                "F" => 77 + position(&["+", "-"], name)?,
                "MH" => 79 + number(name, 0, 99)?,
                "ML" => 179 + number(name, 0, 99)?,
                "E" => 279 + number(name, -6, 6)?,
                _ => return None,
            }
        }
    };
    Some(id as u16)
}

/// Decimal digits and exponent `(d, e)` with `|v| ~ d * 10^(e - 3)` and `1 <= d <= 9999`, as the
/// tokenizer stores a constant that is not a small integer. `None` for values it cannot represent:
/// NaN, infinities, magnitudes that round above 9.999e6 and nonzero ones that round to zero.
fn token_digits(v: f64) -> Option<(i32, i32)> {
    let magnitude = v.abs();
    if !magnitude.is_finite() || magnitude == 0.0 {
        return None;
    }
    let mut exp = (magnitude.log10().floor() as i32).max(-6);
    if exp > 6 {
        return None;
    }
    let mut digits = (magnitude / 10f64.powi(exp) * 1000.0).round_ties_even() as i32;
    if digits >= 10000 {
        (digits, exp) = (1000, exp + 1);
    }
    (exp <= 6 && digits > 0).then_some((digits, exp))
}

fn is_small_integer(v: f64) -> bool {
    v.fract() == 0.0 && v.abs() <= 16.0
}

/// Tokens of the constant `v`, as `CartesianMathTokenizer.encode_float` writes them. `None` where
/// that function raises `ValueError`.
pub fn cartesian_float_tokens(v: f64) -> Option<Vec<String>> {
    if is_small_integer(v) {
        return Some(vec![format!("INT:{}", v as i64)]);
    }
    let (digits, exp) = token_digits(v)?;
    Some(vec![
        if v < 0.0 { "F:-" } else { "F:+" }.to_string(),
        format!("MH:{:02}", digits / 100),
        format!("ML:{:02}", digits % 100),
        format!("E:{:+}", exp),
    ])
}

/// The constant denoted by the tokens of `v`, read as a decimal.
fn token_value(v: f64) -> Option<f64> {
    if is_small_integer(v) {
        return Some(v);
    }
    let (digits, exp) = token_digits(v)?;
    let magnitude = format!("{}e{}", digits, exp - 3).parse::<f64>().ok()?;
    Some(if v < 0.0 { -magnitude } else { magnitude })
}

/// Replace constants that differ from a tokenizer value by rounding noise only. `None` if some
/// constant needs more than four significant digits or is out of range.
fn snap_constants(e: &Expr) -> Option<Expr> {
    Some(match e {
        Expr::Num(v) => {
            let t = token_value(*v)?;
            if (t - v).abs() > 1e-12 * v.abs() {
                return None;
            }
            Expr::num(t)
        }
        Expr::Var(_) => e.clone(),
        Expr::Unary(op, a) => Expr::unary(*op, snap_constants(a)?),
        Expr::Binary(op, l, r) => Expr::binary(*op, snap_constants(l)?, snap_constants(r)?),
    })
}

/// Append the Polish prefix tokens of `expr` in the vocabulary of `CartesianMathTokenizer`. `None` if
/// a constant has no tokens.
fn push_cartesian_tokens(expr: &Expr, out: &mut Vec<String>) -> Option<()> {
    match expr {
        Expr::Num(v) => out.extend(cartesian_float_tokens(*v)?),
        Expr::Var(name) => out.push(format!("VAR:{}", name)),
        Expr::Unary(op, a) => {
            out.push(format!("OP:{}", op.name()));
            push_cartesian_tokens(a, out)?;
        }
        Expr::Binary(op, l, r) => {
            out.push(format!("OP:{}", op.symbol()));
            push_cartesian_tokens(l, out)?;
            push_cartesian_tokens(r, out)?;
        }
    }
    Some(())
}

fn token_ids(prefix: &[String], task: &str) -> Option<Vec<u16>> {
    let body = prefix.iter().map(|t| cartesian_token_id(t));
    let ids: Option<Vec<u16>> = [cartesian_token_id("<BOS>"), cartesian_token_id(task)]
        .into_iter()
        .chain(body)
        .chain([cartesian_token_id("<EOS>")])
        .collect();
    ids.filter(|ids| ids.len() <= MAX_TOKEN_IDS)
}

// ============================================================================
// Export: sampling
// ============================================================================

const RASTER_SIZE: usize = 64;
const STROKE: f64 = 1.15;

impl SampleKind {
    const ALL: [SampleKind; 3] =
        [SampleKind::Explicit1D, SampleKind::Implicit2D, SampleKind::DerivativePair];

    fn label(self) -> &'static str {
        match self {
            SampleKind::Explicit1D => "explicit_1d",
            SampleKind::Implicit2D => "implicit_2d",
            SampleKind::DerivativePair => "symbolic_diff",
        }
    }

    fn task(self) -> &'static str {
        match self {
            SampleKind::Explicit1D => "<TASK:DATA_REG>",
            SampleKind::Implicit2D => "<TASK:IMPLICIT_2D>",
            SampleKind::DerivativePair => "<TASK:SYMBOLIC_DIFF>",
        }
    }
}

/// Dataset split of a record.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Split {
    Train,
    Val,
    Test,
}

impl Split {
    pub fn label(self) -> &'static str {
        match self {
            Split::Train => "train",
            Split::Val => "val",
            Split::Test => "test",
        }
    }

    /// Split of a target: the first eight bytes of the SHA-256 of its canonical form, read as a
    /// big-endian integer modulo 10, select train (0 to 7), val (8) or test (9).
    ///
    /// The split depends on nothing else, so equivalent targets share a split across tasks, seeds
    /// and separately generated datasets.
    pub fn of_target(canonical_sha256: &[u8; 32]) -> Split {
        let head = canonical_sha256[..8].iter().fold(0u64, |h, b| (h << 8) | *b as u64);
        match head % 10 {
            0..=7 => Split::Train,
            8 => Split::Val,
            _ => Split::Test,
        }
    }
}

/// Coefficient in `[lo, hi]` with magnitude at least `min_abs`: an integer or a multiple of 0.01.
fn coefficient(rng: &mut SplitMix64, lo: f64, hi: f64, min_abs: f64) -> Expr {
    loop {
        let v = if rng.gen_range_usize(3) == 0 {
            rng.gen_range_i64(lo.ceil() as i64, hi.floor() as i64) as f64
        } else {
            rng.gen_range_i64((lo * 100.0).ceil() as i64, (hi * 100.0).floor() as i64) as f64 / 100.0
        };
        if v.abs() >= min_abs {
            return Expr::num(v);
        }
    }
}

fn sin(e: Expr) -> Expr {
    Expr::unary(UnaryOp::Sin, e)
}

fn cos(e: Expr) -> Expr {
    Expr::unary(UnaryOp::Cos, e)
}

fn export_explicit(rng: &mut SplitMix64) -> (&'static str, Expr) {
    let family = rng.gen_range_usize(8);
    let x = || Expr::var("x");
    let mut c = |lo, hi, min| coefficient(rng, lo, hi, min);
    match family {
        0 => (
            "quadratic",
            Expr::add(
                Expr::add(
                    Expr::mul(c(-1.5, 1.5, 0.2), Expr::sq(x())),
                    Expr::mul(c(-2.0, 2.0, 0.0), x()),
                ),
                c(-2.5, 2.5, 0.0),
            ),
        ),
        1 => (
            "cubic",
            Expr::add(
                Expr::add(
                    Expr::mul(c(-0.99, 0.99, 0.08), Expr::pow(x(), Expr::int(3))),
                    Expr::mul(c(-2.0, 2.0, 0.2), x()),
                ),
                c(-2.0, 2.0, 0.0),
            ),
        ),
        2 => (
            "sinusoid",
            Expr::add(
                Expr::mul(
                    c(-3.0, 3.0, 0.5),
                    sin(Expr::add(Expr::mul(c(0.5, 2.5, 0.4), x()), c(-2.0, 2.0, 0.0))),
                ),
                c(-1.5, 1.5, 0.0),
            ),
        ),
        3 => (
            "cos_linear",
            Expr::add(
                Expr::mul(c(-2.5, 2.5, 0.4), cos(Expr::mul(c(0.5, 2.5, 0.4), x()))),
                Expr::mul(c(-1.0, 1.0, 0.15), x()),
            ),
        ),
        4 => (
            "gaussian",
            Expr::add(
                Expr::mul(
                    c(-3.5, 3.5, 0.7),
                    Expr::unary(
                        UnaryOp::Exp,
                        Expr::neg(Expr::mul(
                            c(0.2, 1.5, 0.2),
                            Expr::sq(Expr::sub(x(), c(-2.0, 2.0, 0.0))),
                        )),
                    ),
                ),
                c(-1.5, 1.5, 0.0),
            ),
        ),
        5 => (
            "damped_wave",
            Expr::mul(
                Expr::mul(
                    c(-3.5, 3.5, 0.8),
                    Expr::unary(
                        UnaryOp::Exp,
                        Expr::neg(Expr::mul(c(0.0, 1.0, 0.15), Expr::unary(UnaryOp::Abs, x()))),
                    ),
                ),
                sin(Expr::mul(c(1.0, 3.0, 0.8), x())),
            ),
        ),
        6 => (
            "rational_bell",
            Expr::add(
                Expr::div(c(-4.0, 4.0, 0.8), Expr::add(Expr::sq(x()), c(0.5, 3.0, 0.5))),
                c(-1.5, 1.5, 0.0),
            ),
        ),
        _ => (
            "harmonic_sum",
            Expr::add(
                Expr::mul(c(-2.0, 2.0, 0.4), sin(Expr::mul(c(0.5, 2.5, 0.5), x()))),
                Expr::mul(c(-2.0, 2.0, 0.4), cos(Expr::mul(c(0.5, 2.5, 0.5), x()))),
            ),
        ),
    }
}

fn export_implicit(rng: &mut SplitMix64) -> (&'static str, Expr) {
    let family = rng.gen_range_usize(7);
    let (x, y) = (|| Expr::var("x"), || Expr::var("y"));
    let mut c = |lo, hi, min| coefficient(rng, lo, hi, min);
    let disk = |c: &mut dyn FnMut(f64, f64, f64) -> Expr| {
        Expr::sub(
            Expr::add(
                Expr::sq(Expr::sub(x(), c(-2.0, 2.0, 0.0))),
                Expr::sq(Expr::sub(y(), c(-2.0, 2.0, 0.0))),
            ),
            c(1.0, 6.0, 1.0),
        )
    };
    match family {
        0 => ("circle", disk(&mut c)),
        1 => (
            "ellipse",
            Expr::sub(
                Expr::add(
                    Expr::mul(c(0.5, 2.5, 0.4), Expr::sq(Expr::sub(x(), c(-1.0, 1.0, 0.0)))),
                    Expr::mul(c(0.5, 2.5, 0.4), Expr::sq(y())),
                ),
                c(2.0, 9.0, 2.0),
            ),
        ),
        2 => (
            "hyperbola",
            Expr::sub(
                Expr::sub(
                    Expr::mul(c(0.5, 2.5, 0.4), Expr::sq(x())),
                    Expr::mul(c(0.5, 2.5, 0.4), Expr::sq(y())),
                ),
                c(-4.0, 4.0, 0.8),
            ),
        ),
        3 => (
            "quartic_ring",
            Expr::sub(
                Expr::sq(Expr::sub(Expr::add(Expr::sq(x()), Expr::sq(y())), c(1.0, 8.0, 1.0))),
                Expr::mul(c(1.0, 4.0, 1.0), Expr::sq(x())),
            ),
        ),
        4 => (
            "trig_contour",
            Expr::sub(
                Expr::add(
                    sin(Expr::mul(c(0.6, 2.0, 0.5), x())),
                    cos(Expr::mul(c(0.6, 2.0, 0.5), y())),
                ),
                c(-0.8, 0.8, 0.0),
            ),
        ),
        5 => (
            "bilinear",
            Expr::sub(
                Expr::add(
                    Expr::add(Expr::mul(x(), y()), Expr::mul(x(), c(-3.0, 3.0, 0.1))),
                    Expr::mul(y(), c(-3.0, 3.0, 0.1)),
                ),
                c(-4.0, 4.0, 0.2),
            ),
        ),
        _ => ("disk_union", Expr::binary(BinOp::Min, disk(&mut c), disk(&mut c))),
    }
}

fn export_differentiable(rng: &mut SplitMix64) -> (&'static str, Expr) {
    let family = rng.gen_range_usize(7);
    let use_sin = rng.gen_range_usize(2) == 0;
    let x = || Expr::var("x");
    let mut c = |lo, hi, min| coefficient(rng, lo, hi, min);
    match family {
        0 => (
            "poly_diff",
            Expr::add(
                Expr::add(
                    Expr::mul(c(-1.0, 1.0, 0.1), Expr::pow(x(), Expr::int(3))),
                    Expr::mul(c(-2.0, 2.0, 0.3), Expr::sq(x())),
                ),
                Expr::mul(c(-3.0, 3.0, 0.3), x()),
            ),
        ),
        1 => {
            let arg = Expr::add(Expr::mul(c(0.5, 2.5, 0.5), x()), c(-2.0, 2.0, 0.0));
            let wave = if use_sin { sin(arg) } else { cos(arg) };
            ("trig_diff", Expr::mul(c(-3.0, 3.0, 0.5), wave))
        }
        2 => (
            "gauss_diff",
            Expr::mul(
                c(-3.0, 3.0, 0.5),
                Expr::unary(UnaryOp::Exp, Expr::neg(Expr::mul(c(0.25, 1.25, 0.25), Expr::sq(x())))),
            ),
        ),
        3 | 4 => {
            let op = if family == 3 { UnaryOp::Ln } else { UnaryOp::Sqrt };
            let inner = Expr::unary(op, Expr::add(Expr::sq(x()), c(1.0, 5.0, 1.0)));
            (if family == 3 { "log_diff" } else { "sqrt_diff" }, Expr::mul(c(-3.0, 3.0, 0.5), inner))
        }
        5 => (
            "product_diff",
            Expr::add(
                Expr::mul(x(), sin(Expr::mul(c(0.5, 2.0, 0.5), x()))),
                Expr::mul(c(-2.0, 2.0, 0.4), cos(x())),
            ),
        ),
        _ => (
            "harmonic_diff",
            Expr::add(
                Expr::mul(c(-2.0, 2.0, 0.4), sin(Expr::mul(c(0.5, 2.5, 0.5), x()))),
                Expr::mul(c(-2.0, 2.0, 0.4), cos(Expr::mul(c(0.5, 2.5, 0.5), x()))),
            ),
        ),
    }
}

fn round_to(v: f64, scale: f64) -> f64 {
    (v * scale).round() / scale
}

fn ink(distance: f64) -> u8 {
    if distance < 3.5 { (255.0 * (-distance * distance).exp()).round() as u8 } else { 0 }
}

/// Centres of `size` equal cells of the domain.
fn cell_centres(domain: (f64, f64), size: usize) -> Vec<f64> {
    let width = (domain.1 - domain.0) / size as f64;
    (0..size).map(|i| domain.0 + (i as f64 + 0.5) * width).collect()
}

/// Curve image of `y = f(x)`, row 0 at the top, as in `rasterize_explicit_1d` of the Python
/// factory.
fn rasterize_explicit(tape: &Tape, domain: (f64, f64)) -> Vec<u8> {
    let centres = cell_centres(domain, RASTER_SIZE);
    let pixel = (domain.1 - domain.0) / RASTER_SIZE as f64;
    let eps = 0.25 * pixel;
    let f = |x: f64| tape.eval_scalar(&[x]);
    let mut out = vec![0u8; RASTER_SIZE * RASTER_SIZE];
    for (col, &x) in centres.iter().enumerate() {
        let y = f(x);
        let slope = (f(x + eps) - f(x - eps)) / (2.0 * eps);
        let slope = if slope.is_finite() { slope.clamp(-25.0, 25.0) } else { 0.0 };
        let width = pixel * STROKE * (1.0 + slope * slope).sqrt();
        for (row, &yp) in centres.iter().rev().enumerate() {
            out[row * RASTER_SIZE + col] = ink((yp - y).abs() / width);
        }
    }
    out
}

/// Values of `F` at the cell centres, indexed `[row][column]` with `y` increasing with the row.
fn sample_grid(tape: &Tape, centres: &[f64]) -> Option<Vec<Vec<f64>>> {
    centres
        .iter()
        .map(|&y| {
            let row: Vec<f64> = centres.iter().map(|&x| tape.eval_scalar(&[x, y])).collect();
            row.iter().all(|v| v.is_finite()).then_some(row)
        })
        .collect()
}

/// Image of `F(x, y) = 0` from the first-order distance estimate `|F| / |grad F|`.
fn rasterize_implicit(grid: &[Vec<f64>], domain: (f64, f64)) -> Vec<u8> {
    let n = grid.len();
    let pixel = (domain.1 - domain.0) / n as f64;
    let mut out = vec![0u8; n * n];
    for row in 0..n {
        for col in 0..n {
            let (left, right) = (col.saturating_sub(1), (col + 1).min(n - 1));
            let (below, above) = (row.saturating_sub(1), (row + 1).min(n - 1));
            // Central differences, one-sided at the border as in `numpy.gradient`.
            let dx = (grid[row][right] - grid[row][left]) / ((right - left) as f64 * pixel);
            let dy = (grid[above][col] - grid[below][col]) / ((above - below) as f64 * pixel);
            let distance = grid[row][col].abs() / (dx.hypot(dy) + 1e-6);
            out[(n - 1 - row) * n + col] = ink(distance / (pixel * STROKE));
        }
    }
    out
}

/// Zero of a continuous `f` between `lo` and `hi`, where `f` has opposite signs, by bisection to
/// adjacent `f64` values.
fn bisect(mut lo: f64, mut hi: f64, f: impl Fn(f64) -> f64) -> f64 {
    let negative_lo = f(lo) < 0.0;
    loop {
        let m = 0.5 * (lo + hi);
        if m <= lo || m >= hi {
            return lo;
        }
        let v = f(m);
        if v == 0.0 {
            return m;
        }
        if (v < 0.0) == negative_lo { lo = m } else { hi = m }
    }
}

/// `count` distinct points of the zero set of `F` inside the domain, given the samples of `F` on
/// the raster grid.
///
/// Randomly chosen grid edges whose end values have opposite signs are bisected and the computed
/// coordinate is rounded to 10 decimals. The grid is refined until it yields enough points; curves
/// that still have too few sign changes are rejected. A zero set without sign change, such as
/// `sq(F) = 0`, therefore yields `None`.
fn zero_set_points(
    tape: &Tape,
    domain: (f64, f64),
    raster_grid: &[Vec<f64>],
    count: usize,
    rng: &mut SplitMix64,
) -> Option<Vec<(f64, f64)>> {
    let mut refined;
    let mut grid = raster_grid;
    for refine in [1, 2, 4] {
        let centres = cell_centres(domain, RASTER_SIZE * refine);
        if refine > 1 {
            refined = sample_grid(tape, &centres)?;
            grid = &refined;
        }
        // Edges as (line, position, horizontal). A grid node with value 0 is represented by the
        // horizontal edge that starts there.
        let mut edges = Vec::new();
        for i in 0..centres.len() {
            for j in 0..centres.len() - 1 {
                if grid[i][j] == 0.0 || grid[i][j] * grid[i][j + 1] < 0.0 {
                    edges.push((i, j, true));
                }
                if grid[j][i] * grid[j + 1][i] < 0.0 {
                    edges.push((i, j, false));
                }
            }
        }
        if edges.len() < count {
            continue;
        }
        let mut points = Vec::with_capacity(count);
        let mut seen = HashSet::new();
        for i in 0..edges.len() {
            let k = i + rng.gen_range_usize(edges.len() - i);
            edges.swap(i, k);
            let (line, j, horizontal) = edges[i];
            let (fixed, lo, hi) = (centres[line], centres[j], centres[j + 1]);
            let (x, y) = if !horizontal {
                (fixed, round_to(bisect(lo, hi, |y| tape.eval_scalar(&[fixed, y])), 1e10))
            } else if grid[line][j] == 0.0 {
                (lo, fixed)
            } else {
                (round_to(bisect(lo, hi, |x| tape.eval_scalar(&[x, fixed])), 1e10), fixed)
            };
            if seen.insert((x.to_bits(), y.to_bits())) {
                points.push((x, y));
            }
            if points.len() == count {
                return Some(points);
            }
        }
    }
    None
}

/// Sample that passed all checks except deduplication.
struct Candidate {
    canonical_sha256: [u8; 32],
    /// JSON members after `id`, `sample_type` and `split`, with the closing brace.
    body: String,
}

fn push_json_list<T: std::fmt::Display>(out: &mut String, items: &[T], quote: &str) {
    out.push('[');
    for (i, item) in items.iter().enumerate() {
        let _ = write!(out, "{}{quote}{}{quote}", if i > 0 { "," } else { "" }, item);
    }
    out.push(']');
}

fn draw_candidate(
    kind: SampleKind,
    config: &DatasetGenConfig,
    options: &ExportOptions,
    rng: &mut SplitMix64,
) -> Option<Candidate> {
    let domain = (config.domain_min, config.domain_max);
    let count = config.num_points.max(2);
    let (family, raw) = match kind {
        SampleKind::Explicit1D => export_explicit(rng),
        SampleKind::Implicit2D => export_implicit(rng),
        SampleKind::DerivativePair => export_differentiable(rng),
    };
    let tidy = |e: &Expr| {
        let e = snap_constants(&simplify_numeric(e))?;
        if !config.use_egraph {
            return Some(e);
        }
        let cert = simplify_certified(&e, CostModel::AstSize, config.egraph_max_states);
        snap_constants(&cert.optimized)
    };
    let source = tidy(&raw)?;
    let source_vars = source.free_vars();
    let mut body = format!("\"family\":\"{}\",\"task\":\"{}\",", family, kind.task());

    let target;
    let points: Vec<(f64, f64)>;
    let raster: Vec<u8>;
    let canonical;
    let check;
    if kind == SampleKind::Implicit2D {
        if source_vars != ["x", "y"] {
            return None;
        }
        let tape = Tape::compile(&source, &["x", "y"]);
        let grid = sample_grid(&tape, &cell_centres(domain, RASTER_SIZE))?;
        points = zero_set_points(&tape, domain, &grid, count, rng)?;
        let residual =
            points.iter().map(|p| tape.eval_scalar(&[p.0, p.1]).abs()).fold(0.0, f64::max);
        if residual.is_nan() || residual > MAX_ZERO_RESIDUAL {
            return None;
        }
        check = format!("\"max_zero_level_residual\":{:e},", residual);
        raster = if options.raster { rasterize_implicit(&grid, domain) } else { Vec::new() };
        canonical = canonical_curve(&source);
        target = source;
    } else {
        if source_vars != ["x"] {
            return None;
        }
        let tape = Tape::compile(&source, &["x"]);
        points = cell_centres(domain, count)
            .into_iter()
            .map(|x| (x, round_to(tape.eval_scalar(&[x]), 1e10)))
            .collect();
        if points.iter().any(|p| p.1.is_nan() || p.1.abs() > 25.0) {
            return None;
        }
        raster = if options.raster { rasterize_explicit(&tape, domain) } else { Vec::new() };
        if kind == SampleKind::Explicit1D {
            let visible = points.iter().filter(|p| p.1 >= domain.0 && p.1 <= domain.1).count();
            if 5 * visible < count {
                return None;
            }
            check = String::new();
            target = source;
        } else {
            target = tidy(&differentiate(&source, "x"))?;
            if target.var_occurrences() == 0 {
                return None;
            }
            let derivative = Tape::compile(&target, &["x"]);
            let mut worst = 0.0f64;
            for p in &points {
                let want = tape.eval_dual(&[p.0], 0).der;
                let got = derivative.eval_scalar(&[p.0]);
                let error = (want - got).abs();
                if error.is_nan() || error > 1e-9 * (1.0 + want.abs()) {
                    return None;
                }
                worst = worst.max(error);
            }
            check = format!("\"max_derivative_error\":{:e},", worst);
            let mut prefix = vec!["OP:diff_x".to_string()];
            push_cartesian_tokens(&source, &mut prefix)?;
            let ids = token_ids(&prefix, kind.task())?;
            let _ = write!(body, "\"source_infix\":\"{}\",\"source_prefix_tokens\":", source);
            push_json_list(&mut body, &prefix, "\"");
            body.push_str(",\"source_token_ids\":");
            push_json_list(&mut body, &ids, "");
            body.push(',');
        }
        canonical = canonical_form(&target);
    }

    let mut prefix = Vec::new();
    push_cartesian_tokens(&target, &mut prefix)?;
    let ids = token_ids(&prefix, kind.task())?;
    let canonical_sha256 = Sha256::digest(canonical.as_bytes());
    let suffix = if kind == SampleKind::Implicit2D { " = 0" } else { "" };
    let _ = write!(
        body,
        "\"expression_infix\":\"{}{}\",\"canonical_sha256\":\"{}\",\"prefix_tokens\":",
        target,
        suffix,
        to_hex(&canonical_sha256)
    );
    push_json_list(&mut body, &prefix, "\"");
    body.push_str(",\"token_ids\":");
    push_json_list(&mut body, &ids, "");
    body.push_str(",\"points\":[");
    for (i, (x, y)) in points.iter().enumerate() {
        let _ = write!(body, "{}[{},{}]", if i > 0 { "," } else { "" }, x, y);
    }
    body.push_str("],");
    if options.raster {
        let _ = write!(
            body,
            "\"raster_u8_b64\":\"{}\",\"raster_shape\":[{RASTER_SIZE},{RASTER_SIZE}],",
            base64(&raster)
        );
    }
    let _ = write!(body, "{}\"verified\":true}}", check);
    Some(Candidate { canonical_sha256, body })
}

/// Largest `|F(x, y)|` accepted at an emitted point of `F = 0`.
pub const MAX_ZERO_RESIDUAL: f64 = 1e-6;

// ============================================================================
// Export: deduplication and writing
// ============================================================================

/// File format of dataset shards.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ShardFormat {
    /// Plain JSON lines, `shard_00000.jsonl`.
    Jsonl,
    /// Gzip-compressed JSON lines, `shard_00000.jsonl.gz`, as read by `data_factory.py`.
    JsonlGz,
}

/// Options of the dataset exporter.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ExportOptions {
    /// Worker threads; 0 selects the available parallelism. The output does not depend on it.
    pub threads: usize,
    pub format: ShardFormat,
    /// Include the 64x64 image of each curve, which `train.py` requires.
    pub raster: bool,
}

impl Default for ExportOptions {
    fn default() -> Self {
        Self { threads: 0, format: ShardFormat::JsonlGz, raster: true }
    }
}

/// Apply `f` to every index on `threads` threads and return the results in index order.
fn parallel_map<R: Send>(threads: usize, count: usize, f: impl Fn(usize) -> R + Sync) -> Vec<R> {
    let threads = match threads {
        0 => std::thread::available_parallelism().map_or(1, |n| n.get()),
        n => n,
    };
    let chunk = count.div_ceil(threads.max(1)).max(1);
    let f = &f;
    std::thread::scope(|scope| {
        let workers: Vec<_> = (0..count)
            .step_by(chunk)
            .map(|start| {
                scope.spawn(move || (start..(start + chunk).min(count)).map(f).collect::<Vec<R>>())
            })
            .collect();
        workers
            .into_iter()
            .flat_map(|w| w.join().unwrap_or_else(|panic| std::panic::resume_unwind(panic)))
            .collect()
    })
}

/// Source of unique records. Candidate `i` of a kind has its own random stream, candidates are
/// admitted in index order, and batch sizes depend only on the requested counts, so the sequence
/// of records is a function of the configuration alone.
struct RecordStream<'a> {
    config: &'a DatasetGenConfig,
    options: &'a ExportOptions,
    next_candidate: [u64; 3],
    ready: [std::collections::VecDeque<Candidate>; 3],
    seen: HashSet<(usize, [u8; 16])>,
    emitted: usize,
    duplicates_rejected: usize,
    counts: [usize; 3],
    splits: [usize; 3],
}

impl<'a> RecordStream<'a> {
    fn new(config: &'a DatasetGenConfig, options: &'a ExportOptions) -> Self {
        Self {
            config,
            options,
            next_candidate: [0; 3],
            ready: Default::default(),
            seen: HashSet::new(),
            emitted: 0,
            duplicates_rejected: 0,
            counts: [0; 3],
            splits: [0; 3],
        }
    }

    fn candidate(&self, kind: usize, index: u64) -> Option<Candidate> {
        let stream = SplitMix64::new(self.config.seed ^ (kind as u64 + 1).rotate_right(8)).next_u64();
        let mut rng = SplitMix64::new(stream.wrapping_add(index.wrapping_mul(0xD134_2543_DE82_EF95)));
        // Decorrelate neighbouring indices before use.
        let mut rng = SplitMix64::new(rng.next_u64());
        (0..16).find_map(|_| {
            draw_candidate(SampleKind::ALL[kind], self.config, self.options, &mut rng)
        })
    }

    /// The next `n` records as JSON lines.
    fn take(&mut self, n: usize) -> std::io::Result<Vec<String>> {
        let kind_of = |i: usize| i % 3;
        for kind in 0..3 {
            let need = (self.emitted..self.emitted + n).filter(|&i| kind_of(i) == kind).count();
            let mut barren = 0;
            while self.ready[kind].len() < need {
                let missing = need - self.ready[kind].len();
                let batch = missing + missing / 8 + 8;
                let first = self.next_candidate[kind];
                let drawn = parallel_map(self.options.threads, batch, |i| {
                    self.candidate(kind, first + i as u64)
                });
                self.next_candidate[kind] += batch as u64;
                let before = self.ready[kind].len();
                for candidate in drawn.into_iter().flatten() {
                    let mut key = [0u8; 16];
                    key.copy_from_slice(&candidate.canonical_sha256[..16]);
                    if self.seen.insert((kind, key)) {
                        self.ready[kind].push_back(candidate);
                    } else {
                        self.duplicates_rejected += 1;
                    }
                }
                barren = if self.ready[kind].len() == before { barren + batch } else { 0 };
                if barren > 1024 {
                    return Err(std::io::Error::other(format!(
                        "no new {} sample in {} draws after {} records; the family is exhausted",
                        SampleKind::ALL[kind].label(),
                        barren,
                        self.emitted
                    )));
                }
            }
        }
        let mut lines = Vec::with_capacity(n);
        for _ in 0..n {
            let kind = kind_of(self.emitted);
            let Some(c) = self.ready[kind].pop_front() else { break };
            let label = SampleKind::ALL[kind].label();
            let split = Split::of_target(&c.canonical_sha256);
            lines.push(format!(
                "{{\"id\":\"{}_{:06}\",\"sample_type\":\"{}\",\"split\":\"{}\",{}\n",
                label,
                self.emitted,
                label,
                split.label(),
                c.body
            ));
            self.counts[kind] += 1;
            self.splits[split as usize] += 1;
            self.emitted += 1;
        }
        Ok(lines)
    }
}

/// Records generated per pass, and records per gzip member. Fixed so that the bytes written do not
/// depend on the machine.
const BLOCK_RECORDS: usize = 768;
const MEMBER_RECORDS: usize = 32;

fn encode_block(lines: &[String], options: &ExportOptions) -> Vec<Vec<u8>> {
    match options.format {
        ShardFormat::Jsonl => lines.iter().map(|l| l.as_bytes().to_vec()).collect(),
        ShardFormat::JsonlGz => {
            parallel_map(options.threads, lines.len().div_ceil(MEMBER_RECORDS), |i| {
                let end = ((i + 1) * MEMBER_RECORDS).min(lines.len());
                gzip_member(lines[i * MEMBER_RECORDS..end].concat().as_bytes())
            })
        }
    }
}

impl DatasetGenerator {
    /// Write `num_samples` records with pairwise different canonical targets per task as plain
    /// JSON lines. See [`DatasetGenerator::export_sharded_dataset_with`] for the record contents.
    ///
    /// The records depend only on the configuration, not on samples drawn from `self` before.
    pub fn export_jsonl_dataset<W: Write>(
        &mut self,
        num_samples: usize,
        writer: &mut W,
    ) -> std::io::Result<ExportStats> {
        let options =
            ExportOptions { format: ShardFormat::Jsonl, raster: false, ..ExportOptions::default() };
        self.export_records(num_samples, &options, writer)
    }

    /// [`DatasetGenerator::export_jsonl_dataset`] with explicit options.
    pub fn export_records<W: Write>(
        &mut self,
        num_samples: usize,
        options: &ExportOptions,
        writer: &mut W,
    ) -> std::io::Result<ExportStats> {
        let start = std::time::Instant::now();
        let mut stream = RecordStream::new(&self.config, options);
        let mut total_bytes = 0;
        while stream.emitted < num_samples {
            let lines = stream.take(BLOCK_RECORDS.min(num_samples - stream.emitted))?;
            for part in encode_block(&lines, options) {
                writer.write_all(&part)?;
                total_bytes += part.len();
            }
        }
        writer.flush()?;
        Ok(ExportStats::new(&stream, total_bytes, start.elapsed().as_secs_f64()))
    }

    /// Export with the default options: gzip shards with images, all available threads.
    pub fn export_sharded_dataset(
        &mut self,
        num_samples: usize,
        num_shards: usize,
        out_dir: &Path,
    ) -> std::io::Result<ShardedExportStats> {
        self.export_sharded_dataset_with(num_samples, num_shards, out_dir, &ExportOptions::default())
    }

    /// Export `num_samples` records into `num_shards` files plus `manifest.json`.
    ///
    /// Records use the schema of `research-ai/cartesian_ai/data_factory.py` with two additions:
    /// `canonical_sha256`, the hash of the canonical target, and `split`, derived from it by
    /// [`Split::of_target`]. Within a task no two records have the same canonical target, and ids
    /// are unique across shards. For implicit curves `points` lie on the target curve with
    /// `|F| <= MAX_ZERO_RESIDUAL`; for the other kinds they are samples of the function. The
    /// manifest lists the SHA-256 of every shard. Output bytes are independent of the thread count.
    pub fn export_sharded_dataset_with(
        &mut self,
        num_samples: usize,
        num_shards: usize,
        out_dir: &Path,
        options: &ExportOptions,
    ) -> std::io::Result<ShardedExportStats> {
        let num_shards = num_shards.max(1);
        std::fs::create_dir_all(out_dir)?;
        // An export that fails must not leave the manifest of an earlier one beside its shards.
        let manifest_path = out_dir.join("manifest.json");
        match std::fs::remove_file(&manifest_path) {
            Err(e) if e.kind() != std::io::ErrorKind::NotFound => return Err(e),
            _ => {}
        }
        let start = std::time::Instant::now();
        let mut stream = RecordStream::new(&self.config, options);
        let mut shards = Vec::with_capacity(num_shards);
        for index in 0..num_shards {
            let count = num_samples / num_shards + usize::from(index < num_samples % num_shards);
            let extension = match options.format {
                ShardFormat::Jsonl => "jsonl",
                ShardFormat::JsonlGz => "jsonl.gz",
            };
            let filename = format!("shard_{:05}.{}", index, extension);
            let mut file = std::fs::File::create(out_dir.join(&filename))?;
            let mut hash = Sha256::new();
            let mut size_bytes = 0;
            let before = stream.counts;
            let end = stream.emitted + count;
            while stream.emitted < end {
                let lines = stream.take(BLOCK_RECORDS.min(end - stream.emitted))?;
                for part in encode_block(&lines, options) {
                    file.write_all(&part)?;
                    hash.update(&part);
                    size_bytes += part.len();
                }
            }
            shards.push(ShardInfo {
                filename,
                num_samples: count,
                size_bytes,
                sha256: to_hex(&hash.finish()),
                explicit_1d: stream.counts[0] - before[0],
                implicit_2d: stream.counts[1] - before[1],
                symbolic_diff: stream.counts[2] - before[2],
            });
        }
        let total_bytes = shards.iter().map(|s| s.size_bytes).sum();
        let totals = ExportStats::new(&stream, total_bytes, start.elapsed().as_secs_f64());
        std::fs::write(&manifest_path, manifest_json(&self.config, options, &totals, &shards))?;
        Ok(ShardedExportStats { totals, shards })
    }
}

/// The manifest has no time stamp, so equal configurations give equal files.
fn manifest_json(
    config: &DatasetGenConfig,
    options: &ExportOptions,
    totals: &ExportStats,
    shards: &[ShardInfo],
) -> String {
    let mut m = String::from("{\n  \"generator\": \"abscissa::dataset_gen\",\n");
    let _ = writeln!(m, "  \"seed\": {},", config.seed);
    let _ = writeln!(m, "  \"vocab_size\": 292,\n  \"disambiguate_tasks\": true,");
    let _ = writeln!(m, "  \"num_points_per_sample\": {},", config.num_points.max(2));
    let raster = if options.raster { RASTER_SIZE.to_string() } else { "null".to_string() };
    let _ = writeln!(m, "  \"raster_resolution\": {},", raster);
    let _ = writeln!(m, "  \"total_samples\": {},", totals.num_samples);
    let _ = writeln!(m, "  \"num_shards\": {},", shards.len());
    let _ = writeln!(m, "  \"total_bytes\": {},", totals.total_bytes);
    let _ = writeln!(m, "  \"duplicates_rejected\": {},", totals.duplicates_rejected);
    m.push_str(
        "  \"deduplication\": \"unique canonical_sha256 per task\",\n  \"split_rule\": \"first 8 bytes of canonical_sha256, big-endian, mod 10: 0-7 train, 8 val, 9 test\",\n",
    );
    let simplification = if config.use_egraph {
        "e-graph; certificates replayed by the Rust checker only, not by Lean"
    } else {
        "numeric; no certificate"
    };
    let _ = writeln!(m, "  \"simplification\": \"{}\",", simplification);
    let _ = writeln!(
        m,
        "  \"split_counts\": {{\"train\": {}, \"val\": {}, \"test\": {}}},",
        totals.train, totals.val, totals.test
    );
    let tasks = |e: usize, i: usize, s: usize| {
        format!("{{\"explicit_1d\": {}, \"implicit_2d\": {}, \"symbolic_diff\": {}}}", e, i, s)
    };
    let _ = writeln!(
        m,
        "  \"task_counts\": {},\n  \"shards\": [",
        tasks(totals.explicit_1d, totals.implicit_2d, totals.symbolic_diff)
    );
    for (i, s) in shards.iter().enumerate() {
        let _ = writeln!(
            m,
            "    {{\"filename\": \"{}\", \"num_samples\": {}, \"size_bytes\": {}, \"sha256\": \"{}\", \"task_counts\": {}}}{}",
            s.filename,
            s.num_samples,
            s.size_bytes,
            s.sha256,
            tasks(s.explicit_1d, s.implicit_2d, s.symbolic_diff),
            if i + 1 < shards.len() { "," } else { "" }
        );
    }
    m.push_str("  ]\n}\n");
    m
}

/// Totals of one export. Every record has a target not seen before within its task, so the number
/// of unique targets equals `num_samples`.
#[derive(Debug, Clone, Default)]
pub struct ExportStats {
    pub num_samples: usize,
    pub explicit_1d: usize,
    pub implicit_2d: usize,
    pub symbolic_diff: usize,
    pub train: usize,
    pub val: usize,
    pub test: usize,
    /// Valid samples discarded because their canonical target had been emitted before.
    pub duplicates_rejected: usize,
    pub total_bytes: usize,
    pub elapsed_secs: f64,
    pub samples_per_sec: f64,
}

impl ExportStats {
    fn new(stream: &RecordStream<'_>, total_bytes: usize, elapsed_secs: f64) -> Self {
        Self {
            num_samples: stream.emitted,
            explicit_1d: stream.counts[0],
            implicit_2d: stream.counts[1],
            symbolic_diff: stream.counts[2],
            train: stream.splits[Split::Train as usize],
            val: stream.splits[Split::Val as usize],
            test: stream.splits[Split::Test as usize],
            duplicates_rejected: stream.duplicates_rejected,
            total_bytes,
            elapsed_secs,
            samples_per_sec: stream.emitted as f64 / elapsed_secs.max(1e-9),
        }
    }
}

/// Per-shard entry of `manifest.json`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ShardInfo {
    pub filename: String,
    pub num_samples: usize,
    pub size_bytes: usize,
    pub sha256: String,
    pub explicit_1d: usize,
    pub implicit_2d: usize,
    pub symbolic_diff: usize,
}

/// Result of [`DatasetGenerator::export_sharded_dataset`].
#[derive(Debug, Clone)]
pub struct ShardedExportStats {
    pub totals: ExportStats,
    pub shards: Vec<ShardInfo>,
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::egraph::{RewriteDir, RuleId, apply_rule_root, fingerprint};
    use crate::parser::parse_expr;

    #[test]
    fn dataset_generator_is_strictly_deterministic() {
        let cfg = DatasetGenConfig {
            seed: 42,
            num_points: 16,
            use_egraph: true,
            egraph_max_states: 32,
            ..DatasetGenConfig::default()
        };
        let mut g1 = DatasetGenerator::new(cfg.clone());
        let mut g2 = DatasetGenerator::new(cfg);

        let b1 = g1.gen_batch(30);
        let b2 = g2.gen_batch(30);
        assert_eq!(b1.len(), 30);
        for (a, b) in b1.iter().zip(b2.iter()) {
            assert_eq!(a.kind, b.kind);
            assert_eq!(a.expr, b.expr);
            assert_eq!(a.simplified_expr, b.simplified_expr);
            assert_eq!(a.prefix_tokens, b.prefix_tokens);
            assert_eq!(a.scalar_samples, b.scalar_samples);
        }
    }

    #[test]
    fn explicit_1d_interval_conservatively_encloses_all_scalar_samples() {
        let mut generator = DatasetGenerator::new(DatasetGenConfig {
            seed: 101,
            num_points: 32,
            ..DatasetGenConfig::default()
        });
        for _ in 0..50 {
            let s = generator.gen_explicit_1d();
            assert_eq!(s.kind, SampleKind::Explicit1D);
            assert_eq!(s.scalar_samples.len(), 32);
            assert!(!s.prefix_tokens.is_empty());
            assert!(s.scalar_samples.iter().all(|v| v.is_finite()));
            assert!(s.samples_enclosed(), "{} leaves {:?}", s.simplified_expr, s.interval_range);
        }
    }

    #[test]
    fn implicit_2d_curves_contain_zero_and_use_both_axes() {
        let mut generator = DatasetGenerator::new(DatasetGenConfig {
            seed: 202,
            num_points: 36,
            ..DatasetGenConfig::default()
        });
        for _ in 0..50 {
            let s = generator.gen_implicit_2d();
            assert_eq!(s.kind, SampleKind::Implicit2D);
            assert!(s.interval_range.contains_zero());
            let vars = s.simplified_expr.free_vars();
            assert!(vars.contains(&"x".to_string()) && vars.contains(&"y".to_string()));
            assert!(s.scalar_samples.iter().all(|v| v.is_finite()));
            assert!(s.samples_enclosed(), "{} leaves {:?}", s.simplified_expr, s.interval_range);
        }
    }

    #[test]
    fn derivative_pairs_match_dual_autodiff_to_machine_precision() {
        let mut generator = DatasetGenerator::new(DatasetGenConfig {
            seed: 303,
            num_points: 32,
            ..DatasetGenConfig::default()
        });
        for _ in 0..50 {
            let s = generator.gen_derivative_pair();
            assert_eq!(s.kind, SampleKind::DerivativePair);
            assert!(s.derivative.is_some());
            let err = s.derivative_max_abs_err.unwrap();
            assert!(err < 1e-6, "derivative mismatch {} on {}", err, s.simplified_expr);
        }
    }

    #[test]
    fn egraph_enabled_dataset_gen_tightens_variables_and_preserves_semantics() {
        let mut generator = DatasetGenerator::new(DatasetGenConfig {
            seed: 404,
            num_points: 16,
            use_egraph: true,
            egraph_max_states: 64,
            ..DatasetGenConfig::default()
        });
        let summary = generator.gen_batch_streaming(90);
        assert_eq!(summary.total_generated, 90);
        assert_eq!(summary.explicit_1d_count, 30);
        assert_eq!(summary.implicit_2d_count, 30);
        assert_eq!(summary.derivative_pair_count, 30);
        assert!(summary.all_interval_sound);
        assert!(summary.total_egraph_steps > 0, "expected E-graph to apply at least some rewrites");
        assert!(summary.total_var_occ_saved > 0, "expected E-graph to reduce variable occurrences");
    }

    /// The computed values lie in the interval enclosures without any tolerance, and the check
    /// notices a value that is outside by the last bit.
    #[test]
    fn enclosures_hold_without_slack() {
        let mut generator = DatasetGenerator::new(DatasetGenConfig { seed: 505, ..DatasetGenConfig::default() });
        for mut s in generator.gen_batch(3000) {
            assert!(s.samples_enclosed(), "{} leaves {:?}", s.simplified_expr, s.interval_range);
            let last = s.scalar_samples.len() - 1;
            for outside in [s.interval_range.hi.next_up(), s.interval_range.lo.next_down(), f64::NAN] {
                s.scalar_samples[last] = outside;
                assert!(!s.samples_enclosed());
            }
        }
    }

    #[test]
    fn float_tokens_match_the_table_shared_with_python() {
        let table = include_str!("../testdata/float_tokens.txt");
        let mut cases = 0;
        for line in table.lines().filter(|l| !l.is_empty() && !l.starts_with('#')) {
            let (literal, expected) = line.split_once(' ').unwrap();
            let v: f64 = literal.parse().unwrap();
            let tokens = cartesian_float_tokens(v);
            let text = tokens.as_ref().map_or("error".to_string(), |t| t.join(" "));
            assert_eq!(text, expected, "{}", literal);
            let mut prefix = Vec::new();
            assert_eq!(push_cartesian_tokens(&Expr::num(v), &mut prefix).is_some(), tokens.is_some());
            assert_eq!(snap_constants(&Expr::num(v)).is_some(), token_value(v).is_some_and(|t| (t - v).abs() <= 1e-12 * v.abs()));
            for t in tokens.iter().flatten() {
                assert!(cartesian_token_id(t).is_some(), "{}", t);
            }
            cases += 1;
        }
        assert!(cases > 40);
    }

    #[test]
    fn sha256_matches_nist_vectors() {
        for (message, digest) in [
            ("", "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"),
            ("abc", "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"),
            (
                "abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq",
                "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1",
            ),
            (
                "abcdefghbcdefghicdefghijdefghijkefghijklfghijklmghijklmnhijklmnoijklmnopjklmnopqklmnopqrlmnopqrsmnopqrstnopqrstu",
                "cf5b16a778af8380036ce59e7b0492370b249b11e8f07a51afac45037afee9d1",
            ),
        ] {
            assert_eq!(to_hex(&Sha256::digest(message.as_bytes())), digest);
        }
        // One million repetitions of "a", fed in pieces that do not align with the block size.
        let mut h = Sha256::new();
        for _ in 0..10_000 {
            h.update(&[b'a'; 37]);
            h.update(&[b'a'; 63]);
        }
        assert_eq!(
            to_hex(&h.finish()),
            "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0"
        );
    }

    #[test]
    fn crc_and_base64_match_published_vectors() {
        assert_eq!(crc32(b"123456789"), 0xCBF4_3926);
        for (raw, text) in [("", ""), ("f", "Zg=="), ("fo", "Zm8="), ("foo", "Zm9v"), ("foob", "Zm9vYg==")] {
            assert_eq!(base64(raw.as_bytes()), text);
        }
    }

    /// Decoder for the subset of DEFLATE that `gzip_member` writes.
    fn gunzip_fixed(data: &[u8]) -> Vec<u8> {
        let mut pos = 80;
        let bit = |p: usize| (data[p / 8] >> (p % 8) & 1) as usize;
        let mut take = |n: usize, msb: bool| {
            let v = (0..n).fold(0, |v, k| if msb { v << 1 | bit(pos + k) } else { v | bit(pos + k) << k });
            pos += n;
            v
        };
        assert_eq!((take(1, false), take(2, false)), (1, 1));
        let mut out: Vec<u8> = Vec::new();
        loop {
            let mut code = take(7, true);
            let symbol = if code <= 0x17 {
                256 + code
            } else {
                code = code << 1 | take(1, true);
                match code {
                    0x30..=0xBF => code - 0x30,
                    0xC0..=0xC7 => 280 + code - 0xC0,
                    _ => 144 + (code << 1 | take(1, true)) - 0x190,
                }
            };
            match symbol {
                0..=255 => out.push(symbol as u8),
                256 => break,
                _ => {
                    let length = match symbol {
                        285 => 258,
                        257..=264 => symbol - 254,
                        _ => {
                            let extra = (symbol - 261) / 4;
                            3 + ((4 + (symbol - 261) % 4) << extra) + take(extra, false)
                        }
                    };
                    let d = take(5, true);
                    let distance = if d < 4 {
                        d + 1
                    } else {
                        let extra = d / 2 - 1;
                        1 + ((2 + d % 2) << extra) + take(extra, false)
                    };
                    for _ in 0..length {
                        out.push(out[out.len() - distance]);
                    }
                }
            }
        }
        let tail = pos.div_ceil(8);
        assert_eq!(data[tail..tail + 4], crc32(&out).to_le_bytes());
        assert_eq!(data[tail + 4..], (out.len() as u32).to_le_bytes());
        out
    }

    #[test]
    fn gzip_members_decode_to_the_input() {
        let mut rng = SplitMix64::new(3);
        let mut samples = vec![vec![], b"a".to_vec(), vec![0; 70_000], (0..=255).collect()];
        for alphabet in [2, 5, 256] {
            samples.push((0..90_000).map(|_| rng.gen_range_usize(alphabet) as u8).collect());
        }
        // Repeats at every distance class, with run lengths across all length codes.
        let noise: Vec<u8> = (0..40_000).map(|_| rng.next_u64() as u8).collect();
        let mut far = noise.clone();
        for k in 0..400 {
            let start = rng.gen_range_usize(far.len().min(32_000)) + far.len().saturating_sub(32_500);
            let piece: Vec<u8> = far.iter().skip(start).take(k).copied().collect();
            far.extend(piece);
            far.push(rng.next_u64() as u8);
        }
        samples.push(far);
        for data in samples {
            let packed = gzip_member(&data);
            assert!(gunzip_fixed(&packed) == data, "length {}", data.len());
        }
    }

    #[test]
    fn canonical_form_identifies_equivalent_and_separates_different_targets() {
        let form = |s: &str| canonical_form(&parse_expr(s).unwrap());
        for (a, b) in [
            ("(x + 1)^2", "x^2 + 2*x + 1"),
            ("x * (y + z)", "z * x + y * x"),
            ("0.1 * x + 0.2 * x", "0.3 * x"),
            ("sin(1 - x)", "-sin(x - 1)"),
            ("cos(2 - 3*x)", "cos(3*x - 2)"),
            ("exp(-(x^2))", "exp(-x*x)"),
            ("1 / (2 * x + 4)", "0.5 * (2 + x)^(-1)"),
            ("min(x, y + 0)", "min(y, x)"),
            ("x^0.5", "sqrt(x)"),
        ] {
            assert_eq!(form(a), form(b), "{} / {}", a, b);
        }
        for (a, b) in [
            ("x + 1", "x + 2"),
            ("sin(x)", "sin(-x)"),
            ("abs(x)", "x"),
            ("x / y", "y / x"),
            ("ln(x^2)", "2 * ln(x)"),
            ("max(x, y)", "min(x, y)"),
        ] {
            assert_ne!(form(a), form(b), "{} / {}", a, b);
        }
        let curve = |s: &str| canonical_curve(&parse_expr(s).unwrap());
        assert_eq!(curve("x^2 + y^2 - 4"), curve("8 - 2*y^2 - 2*x^2"));
        assert_ne!(curve("x^2 + y^2 - 4"), curve("x^2 + y^2 - 5"));
        // Random rule applications never change the form; the fingerprint, which knows nothing
        // of the form, separates exactly the polynomials that the form separates.
        let mut rng = SplitMix64::new(8);
        let mut polynomials = Vec::new();
        for _ in 0..200 {
            let base = parse_expr(&format!(
                "({} * x + y) * (x - {}) + {} * sq(x)",
                rng.gen_range_i64(-2, 2),
                rng.gen_range_i64(-2, 2),
                rng.gen_range_i64(-1, 1)
            ))
            .unwrap();
            let mut e = base.clone();
            for _ in 0..12 {
                let rule = RuleId::ALL[rng.gen_range_usize(28)];
                let dir = [RewriteDir::Forward, RewriteDir::Backward][rng.gen_range_usize(2)];
                e = apply_rule_root(&e, rule, dir, &Expr::var("y")).unwrap_or(e);
            }
            assert_eq!(canonical_form(&base), canonical_form(&e), "{} / {}", base, e);
            polynomials.push(base);
        }
        for a in &polynomials {
            for b in &polynomials {
                assert_eq!(canonical_form(a) == canonical_form(b), fingerprint(a, 1) == fingerprint(b, 1));
            }
        }
    }

    fn export_text(num: usize, threads: usize, seed: u64) -> (String, ExportStats) {
        let config = DatasetGenConfig { seed, ..DatasetGenConfig::default() };
        let options = ExportOptions { threads, format: ShardFormat::Jsonl, raster: false };
        let mut out = Vec::new();
        let stats =
            DatasetGenerator::new(config).export_records(num, &options, &mut out).unwrap();
        (String::from_utf8(out).unwrap(), stats)
    }

    fn field<'a>(line: &'a str, name: &str) -> &'a str {
        let key = format!("\"{}\":\"", name);
        let start = line.find(&key).unwrap() + key.len();
        &line[start..start + line[start..].find('"').unwrap()]
    }

    fn points(line: &str) -> Vec<(f64, f64)> {
        let start = line.find("\"points\":[[").unwrap() + 11;
        let end = start + line[start..].find("]]").unwrap();
        line[start..end]
            .split("],[")
            .map(|p| {
                let (x, y) = p.split_once(',').unwrap();
                (x.parse().unwrap(), y.parse().unwrap())
            })
            .collect()
    }

    #[test]
    fn exported_points_belong_to_their_target() {
        let (text, _) = export_text(600, 2, 777);
        let mut implicit_sets = HashSet::new();
        for line in text.lines() {
            let points = points(line);
            assert_eq!(points.len(), 64);
            let infix = field(line, "expression_infix");
            match field(line, "sample_type") {
                "implicit_2d" => {
                    let f = parse_expr(infix.strip_suffix(" = 0").unwrap()).unwrap();
                    let tape = Tape::compile(&f, &["x", "y"]);
                    for &(x, y) in &points {
                        assert!(x.abs() <= 4.0 && y.abs() <= 4.0);
                        assert!(tape.eval_scalar(&[x, y]).abs() <= MAX_ZERO_RESIDUAL, "{}", infix);
                    }
                    let set: Vec<(u64, u64)> =
                        points.iter().map(|p| (p.0.to_bits(), p.1.to_bits())).collect();
                    assert_eq!(set.iter().collect::<HashSet<_>>().len(), 64);
                    // The earlier exporter wrote one fixed grid for every curve.
                    assert!(implicit_sets.insert(set), "repeated points for {}", infix);
                }
                "explicit_1d" => {
                    let tape = Tape::compile(&parse_expr(infix).unwrap(), &["x"]);
                    for (x, y) in points {
                        assert!((tape.eval_scalar(&[x]) - y).abs() < 1e-9);
                    }
                }
                _ => {
                    let source = parse_expr(field(line, "source_infix")).unwrap();
                    let f = Tape::compile(&source, &["x"]);
                    let d = Tape::compile(&parse_expr(infix).unwrap(), &["x"]);
                    for (x, y) in points {
                        assert!((f.eval_scalar(&[x]) - y).abs() < 1e-9);
                        let slope = (f.eval_scalar(&[x + 1e-5]) - f.eval_scalar(&[x - 1e-5])) / 2e-5;
                        assert!((d.eval_scalar(&[x]) - slope).abs() < 1e-4, "{}", infix);
                    }
                }
            }
        }
        assert_eq!(implicit_sets.len(), 200);
    }

    #[test]
    fn export_is_unique_split_by_target_and_independent_of_threads() {
        let (text, stats) = export_text(1500, 1, 5);
        assert_eq!(text, export_text(1500, 3, 5).0);
        assert_eq!(stats.num_samples, 1500);
        assert_eq!((stats.explicit_1d, stats.implicit_2d, stats.symbolic_diff), (500, 500, 500));
        assert_eq!(stats.train + stats.val + stats.test, 1500);
        assert!((1100..1300).contains(&stats.train) && stats.val > 100 && stats.test > 100);
        let mut targets = HashSet::new();
        let mut ids = HashSet::new();
        for line in text.lines() {
            let infix = field(line, "expression_infix");
            let canonical = match infix.strip_suffix(" = 0") {
                Some(f) => canonical_curve(&parse_expr(f).unwrap()),
                None => canonical_form(&parse_expr(infix).unwrap()),
            };
            let digest = Sha256::digest(canonical.as_bytes());
            assert_eq!(field(line, "canonical_sha256"), to_hex(&digest));
            assert_eq!(field(line, "split"), Split::of_target(&digest).label());
            assert!(targets.insert((field(line, "sample_type"), canonical)), "duplicate {}", infix);
            assert!(ids.insert(field(line, "id")));
        }
        // The same target always receives the same split, whatever the seed.
        let other = export_text(1500, 2, 6).0;
        let split: std::collections::HashMap<_, _> =
            text.lines().map(|l| (field(l, "canonical_sha256"), field(l, "split"))).collect();
        for l in other.lines() {
            if let Some(s) = split.get(field(l, "canonical_sha256")) {
                assert_eq!(*s, field(l, "split"));
            }
        }
    }

    #[test]
    fn shards_match_their_manifest() {
        let dir = std::env::temp_dir().join(format!("cartesian_shards_{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let config = DatasetGenConfig { seed: 909, ..DatasetGenConfig::default() };
        let stats = DatasetGenerator::new(config).export_sharded_dataset(100, 3, &dir).unwrap();
        assert_eq!(stats.shards.iter().map(|s| s.num_samples).collect::<Vec<_>>(), [34, 33, 33]);
        let manifest = std::fs::read_to_string(dir.join("manifest.json")).unwrap();
        let mut ids = HashSet::new();
        for s in &stats.shards {
            let bytes = std::fs::read(dir.join(&s.filename)).unwrap();
            assert_eq!(bytes.len(), s.size_bytes);
            assert_eq!(to_hex(&Sha256::digest(&bytes)), s.sha256);
            assert!(manifest.contains(&s.sha256) && manifest.contains(&s.filename));
            // Two members per shard: 32 records and the rest.
            let first = gunzip_fixed(&bytes[..member_length(&bytes)]);
            for line in String::from_utf8(first).unwrap().lines() {
                assert!(line.contains("\"raster_u8_b64\":\""));
                assert!(ids.insert(field(line, "id").to_string()));
            }
        }
        assert_eq!(ids.len(), 96);
        std::fs::remove_dir_all(&dir).unwrap();
    }

    /// Length of the first gzip member, located by the header of the second.
    fn member_length(bytes: &[u8]) -> usize {
        const HEADER: [u8; 10] = [0x1f, 0x8b, 8, 0, 0, 0, 0, 0, 0, 0xff];
        (1..bytes.len()).find(|&i| bytes[i..].starts_with(&HEADER)).unwrap_or(bytes.len())
    }

    #[test]
    fn exhausted_or_degenerate_requests_are_errors_not_duplicates() {
        // A zero set without sign changes yields no certified points.
        let tape = Tape::compile(&parse_expr("(x^2 + y^2 - 4)^2").unwrap(), &["x", "y"]);
        let domain = (-4.0, 4.0);
        let grid = sample_grid(&tape, &cell_centres(domain, RASTER_SIZE)).unwrap();
        assert!(zero_set_points(&tape, domain, &grid, 64, &mut SplitMix64::new(1)).is_none());
        // No sample is visible in a window this narrow, so nothing can be exported.
        let config = DatasetGenConfig {
            domain_min: 1e7,
            domain_max: 1e7 + 1.0,
            ..DatasetGenConfig::default()
        };
        let mut generator = DatasetGenerator::new(config);
        assert!(generator.export_jsonl_dataset(3, &mut Vec::new()).is_err());
        // A failed export leaves no manifest, not even one from an earlier export.
        let dir = std::env::temp_dir().join(format!("cartesian_failed_{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        std::fs::write(dir.join("manifest.json"), "{}").unwrap();
        assert!(generator.export_sharded_dataset(3, 1, &dir).is_err());
        assert!(!dir.join("manifest.json").exists());
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn implicit_image_has_uniform_stroke_up_to_the_border() {
        // Axis-parallel lines through the outermost cells and, for comparison, through the middle
        // of the image, each 0.4 cells from the nearest cell centres.
        let domain = (-4.0, 4.0);
        let pixel = 8.0 / RASTER_SIZE as f64;
        let line = |axis: &str, c: f64| {
            let f = Expr::sub(Expr::var(axis), Expr::num(c));
            let tape = Tape::compile(&f, &["x", "y"]);
            rasterize_implicit(&sample_grid(&tape, &cell_centres(domain, RASTER_SIZE)).unwrap(), domain)
        };
        let n = RASTER_SIZE;
        let (edge, middle) = (4.0 - 0.9 * pixel, -0.9 * pixel);
        let (top, centre) = (line("y", edge), line("y", middle));
        let bottom = line("y", -edge);
        for k in 0..2 {
            assert!(top[k * n] > 100);
            assert_eq!(top[k * n], centre[(32 + k) * n]);
            assert_eq!(bottom[(n - 1 - k) * n], top[k * n]);
        }
        let (right, centre) = (line("x", edge), line("x", middle));
        let left = line("x", -edge);
        for k in 0..2 {
            assert_eq!(right[n - 1 - k], centre[n / 2 - 1 - k]);
            assert_eq!(left[k], right[n - 1 - k]);
        }
    }
}
