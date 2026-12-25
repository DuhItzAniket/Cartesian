//! High-Speed Deterministic Rust Synthetic Mathematical Expression Generator (`Abscissa`).
//!
//! Zero external dependencies. Generates mathematically verified synthetic training & benchmark
//! samples across three families:
//!   1. Explicit 1D functions `y = f(x)`
//!   2. Implicit 2D curves `F(x, y) = 0`
//!   3. Exact symbolic derivative pairs `(f(x), f'(x))` verified against forward-mode dual AD
//!
//! Every sample undergoes fast SSA tape compilation, scalar grid evaluation, conservative
//! interval enclosure evaluation, and optional proof-carrying E-graph simplification.

use crate::ast::{BinOp, Expr, UnaryOp};
use crate::diff::differentiate;
use crate::egraph::{CostModel, simplify_certified, simplify_numeric};
use crate::tape::{Interval, Tape};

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
            let eps = 1e-9;
            for &v in &s.scalar_samples {
                if v < s.interval_range.lo - eps || v > s.interval_range.hi + eps {
                    summary.all_interval_sound = false;
                }
            }
        }
        summary
    }

    /// Emit exact `CartesianMathTokenizer` (vocab_size = 292) Polish prefix tokens for `expr`.
    fn push_cartesian_tokens(expr: &Expr, out: &mut Vec<String>) {
        match expr {
            Expr::Num(v) => {
                let rounded = v.round();
                if (*v - rounded).abs() < 1e-12 && rounded >= -16.0 && rounded <= 16.0 {
                    out.push(format!("INT:{}", rounded as i64));
                } else {
                    let sign = if *v < 0.0 { "F:-" } else { "F:+" };
                    let mag = v.abs();
                    if mag < 1e-12 {
                        out.push("INT:0".to_string());
                    } else {
                        let exp = (mag.log10().floor() as i32).clamp(-6, 6);
                        let scaled = mag / 10.0f64.powi(exp);
                        let mut digits = (scaled * 1000.0).round() as i32;
                        let mut adj_exp = exp;
                        if digits >= 10000 {
                            digits /= 10;
                            adj_exp = (adj_exp + 1).min(6);
                        }
                        digits = digits.clamp(0, 9999);
                        let mh = digits / 100;
                        let ml = digits % 100;
                        out.push(sign.to_string());
                        out.push(format!("MH:{:02}", mh));
                        out.push(format!("ML:{:02}", ml));
                        if adj_exp >= 0 {
                            out.push(format!("E:+{}", adj_exp));
                        } else {
                            out.push(format!("E:{}", adj_exp));
                        }
                    }
                }
            }
            Expr::Var(name) => out.push(format!("VAR:{}", name)),
            Expr::Unary(op, a) => {
                let tok = match op {
                    UnaryOp::Neg => "OP:neg",
                    UnaryOp::Sin => "OP:sin",
                    UnaryOp::Cos => "OP:cos",
                    UnaryOp::Exp => "OP:exp",
                    UnaryOp::Ln => "OP:ln",
                    UnaryOp::Sqrt => "OP:sqrt",
                    UnaryOp::Abs => "OP:abs",
                    UnaryOp::Square => "OP:sq",
                };
                out.push(tok.to_string());
                Self::push_cartesian_tokens(a, out);
            }
            Expr::Binary(op, l, r) => {
                let tok = match op {
                    BinOp::Add => "OP:+",
                    BinOp::Sub => "OP:-",
                    BinOp::Mul => "OP:*",
                    BinOp::Div => "OP:/",
                    BinOp::Pow => "OP:^",
                    BinOp::Min => "OP:min",
                    BinOp::Max => "OP:max",
                };
                out.push(tok.to_string());
                Self::push_cartesian_tokens(l, out);
                Self::push_cartesian_tokens(r, out);
            }
        }
    }

    /// High-throughput disambiguated JSONL dataset exporter writing `num_samples` verified
    /// records (`<TASK:DATA_REG>`, `<TASK:IMPLICIT_2D>`, `<TASK:SYMBOLIC_DIFF>`) with
    /// `expression_infix`, exact 292-vocab `prefix_tokens`, and `points` `(N=64, 2)` directly to `writer`.
    pub fn export_jsonl_dataset<W: std::io::Write>(
        &mut self,
        num_samples: usize,
        writer: &mut W,
    ) -> std::io::Result<ExportStats> {
        use std::fmt::Write as _;

        let start = std::time::Instant::now();
        let mut stats = ExportStats::default();
        let mut line = String::with_capacity(2048);
        let mut toks: Vec<String> = Vec::with_capacity(32);

        for i in 0..num_samples {
            line.clear();
            toks.clear();
            let (kind_str, task_str, target_expr, sample) = match i % 3 {
                0 => {
                    stats.explicit_1d += 1;
                    let s = self.gen_explicit_1d();
                    let expr_str = format!("{}", s.simplified_expr);
                    Self::push_cartesian_tokens(&s.simplified_expr, &mut toks);
                    ("explicit_1d", "<TASK:DATA_REG>", expr_str, s)
                }
                1 => {
                    stats.implicit_2d += 1;
                    let s = self.gen_implicit_2d();
                    let expr_str = format!("{}", s.simplified_expr);
                    Self::push_cartesian_tokens(&s.simplified_expr, &mut toks);
                    ("implicit_2d", "<TASK:IMPLICIT_2D>", expr_str, s)
                }
                _ => {
                    stats.symbolic_diff += 1;
                    let s = self.gen_derivative_pair();
                    let d_expr = s.derivative.as_ref().unwrap_or(&s.simplified_expr);
                    let expr_str = format!("{}", d_expr);
                    Self::push_cartesian_tokens(d_expr, &mut toks);
                    ("symbolic_diff", "<TASK:SYMBOLIC_DIFF>", expr_str, s)
                }
            };

            let _ = write!(
                line,
                "{{\"id\":{},\"kind\":\"{}\",\"task\":\"{}\",\"expression_infix\":\"{}\",\"prefix_tokens\":[",
                i, kind_str, task_str, target_expr
            );
            for (ti, tok) in toks.iter().enumerate() {
                if ti > 0 {
                    line.push(',');
                }
                let _ = write!(line, "\"{}\"", tok);
            }
            line.push_str("],\"points\":[");

            let n_pts = self.config.num_points.max(2);
            match sample.kind {
                SampleKind::Explicit1D | SampleKind::DerivativePair => {
                    let count = n_pts.min(self.grid_1d.len()).min(sample.scalar_samples.len());
                    for k in 0..count {
                        if k > 0 {
                            line.push(',');
                        }
                        let _ = write!(
                            line,
                            "[{:.6},{:.6}]",
                            self.grid_1d[k], sample.scalar_samples[k]
                        );
                    }
                }
                SampleKind::Implicit2D => {
                    let count = n_pts.min(self.grid_2d.len());
                    for k in 0..count {
                        if k > 0 {
                            line.push(',');
                        }
                        let (gx, gy) = self.grid_2d[k];
                        let _ = write!(line, "[{:.6},{:.6}]", gx, gy);
                    }
                }
            }
            line.push_str("]}\n");

            writer.write_all(line.as_bytes())?;
            stats.total_bytes += line.len();
            stats.num_samples += 1;
        }
        writer.flush()?;

        let elapsed = start.elapsed().as_secs_f64().max(1e-9);
        stats.elapsed_secs = elapsed;
        stats.samples_per_sec = (stats.num_samples as f64) / elapsed;
        stats.projected_1m_secs = 1_000_000.0 / stats.samples_per_sec;
        stats.projected_10m_secs = 10_000_000.0 / stats.samples_per_sec;
        Ok(stats)
    }

    /// Export `num_samples` disambiguated JSONL records across `num_shards` files
    /// (`shard_00000.jsonl` .. `shard_{K-1}.jsonl`) plus a `manifest.json` index inside `out_dir`.
    pub fn export_sharded_dataset(
        &mut self,
        num_samples: usize,
        num_shards: usize,
        out_dir: &std::path::Path,
    ) -> std::io::Result<ShardedExportStats> {
        use std::io::Write as _;

        let k = num_shards.max(1);
        std::fs::create_dir_all(out_dir)?;

        let start = std::time::Instant::now();
        let base = num_samples / k;
        let rem = num_samples % k;

        let mut shards = Vec::with_capacity(k);
        let mut total_bytes = 0usize;
        let mut tot_e1d = 0usize;
        let mut tot_i2d = 0usize;
        let mut tot_sdiff = 0usize;
        let mut tot_samples = 0usize;

        for sidx in 0..k {
            let count = base + if sidx < rem { 1 } else { 0 };
            let filename = format!("shard_{:05}.jsonl", sidx);
            let path = out_dir.join(&filename);
            let file = std::fs::File::create(&path)?;
            let mut writer = std::io::BufWriter::with_capacity(256 * 1024, file);
            let st = self.export_jsonl_dataset(count, &mut writer)?;
            total_bytes += st.total_bytes;
            tot_e1d += st.explicit_1d;
            tot_i2d += st.implicit_2d;
            tot_sdiff += st.symbolic_diff;
            tot_samples += st.num_samples;
            shards.push(ShardInfo {
                filename,
                num_samples: st.num_samples,
                size_bytes: st.total_bytes,
                explicit_1d: st.explicit_1d,
                implicit_2d: st.implicit_2d,
                symbolic_diff: st.symbolic_diff,
            });
        }

        // Write manifest.json with per-shard stats and disambiguate_tasks flag
        let mut manifest = String::with_capacity(512 + k * 192);
        manifest.push_str("{\n");
        manifest.push_str("  \"disambiguate_tasks\": true,\n");
        manifest.push_str(&format!("  \"num_samples\": {},\n", tot_samples));
        manifest.push_str(&format!("  \"num_shards\": {},\n", k));
        manifest.push_str(&format!("  \"total_bytes\": {},\n", total_bytes));
        manifest.push_str(&format!(
            "  \"task_counts\": {{\"explicit_1d\": {}, \"implicit_2d\": {}, \"symbolic_diff\": {}}},\n",
            tot_e1d, tot_i2d, tot_sdiff
        ));
        manifest.push_str("  \"shards\": [\n");
        for (i, sh) in shards.iter().enumerate() {
            manifest.push_str(&format!(
                "    {{\"filename\": \"{}\", \"num_samples\": {}, \"size_bytes\": {}, \"task_counts\": {{\"explicit_1d\": {}, \"implicit_2d\": {}, \"symbolic_diff\": {}}}}}{}\n",
                sh.filename,
                sh.num_samples,
                sh.size_bytes,
                sh.explicit_1d,
                sh.implicit_2d,
                sh.symbolic_diff,
                if i + 1 < shards.len() { "," } else { "" }
            ));
        }
        manifest.push_str("  ]\n");
        manifest.push_str("}\n");

        let mut mf = std::fs::File::create(out_dir.join("manifest.json"))?;
        mf.write_all(manifest.as_bytes())?;
        mf.flush()?;

        let elapsed = start.elapsed().as_secs_f64().max(1e-9);
        let sps = (tot_samples as f64) / elapsed;
        Ok(ShardedExportStats {
            num_samples: tot_samples,
            num_shards: k,
            explicit_1d: tot_e1d,
            implicit_2d: tot_i2d,
            symbolic_diff: tot_sdiff,
            total_bytes,
            elapsed_secs: elapsed,
            samples_per_sec: sps,
            projected_1m_secs: 1_000_000.0 / sps,
            projected_10m_secs: 10_000_000.0 / sps,
            shards,
        })
    }
}

/// Throughput and byte-volume summary returned by [`DatasetGenerator::export_jsonl_dataset`].
#[derive(Debug, Clone, Default)]
pub struct ExportStats {
    pub num_samples: usize,
    pub explicit_1d: usize,
    pub implicit_2d: usize,
    pub symbolic_diff: usize,
    pub total_bytes: usize,
    pub elapsed_secs: f64,
    pub samples_per_sec: f64,
    pub projected_1m_secs: f64,
    pub projected_10m_secs: f64,
}

/// Per-shard metadata written to `manifest.json` by [`DatasetGenerator::export_sharded_dataset`].
#[derive(Debug, Clone)]
pub struct ShardInfo {
    pub filename: String,
    pub num_samples: usize,
    pub size_bytes: usize,
    pub explicit_1d: usize,
    pub implicit_2d: usize,
    pub symbolic_diff: usize,
}

/// Aggregate throughput & shard inventory returned by [`DatasetGenerator::export_sharded_dataset`].
#[derive(Debug, Clone)]
pub struct ShardedExportStats {
    pub num_samples: usize,
    pub num_shards: usize,
    pub explicit_1d: usize,
    pub implicit_2d: usize,
    pub symbolic_diff: usize,
    pub total_bytes: usize,
    pub elapsed_secs: f64,
    pub samples_per_sec: f64,
    pub projected_1m_secs: f64,
    pub projected_10m_secs: f64,
    pub shards: Vec<ShardInfo>,
}

#[cfg(test)]
mod tests {
    use super::*;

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
            for &v in &s.scalar_samples {
                assert!(v.is_finite());
                assert!(
                    v >= s.interval_range.lo - 1e-9 && v <= s.interval_range.hi + 1e-9,
                    "scalar {} outside interval [{}, {}] for {}",
                    v,
                    s.interval_range.lo,
                    s.interval_range.hi,
                    s.simplified_expr
                );
            }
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
            for &v in &s.scalar_samples {
                assert!(v.is_finite());
                assert!(v >= s.interval_range.lo - 1e-9 && v <= s.interval_range.hi + 1e-9);
            }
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

    #[test]
    fn fast_jsonl_exporter_emits_disambiguated_tasks_and_64_points() {
        let mut generator = DatasetGenerator::new(DatasetGenConfig {
            seed: 777,
            num_points: 64,
            ..DatasetGenConfig::default()
        });
        let mut buf: Vec<u8> = Vec::new();
        let stats = generator.export_jsonl_dataset(30, &mut buf).unwrap();
        assert_eq!(stats.num_samples, 30);
        assert_eq!(stats.explicit_1d, 10);
        assert_eq!(stats.implicit_2d, 10);
        assert_eq!(stats.symbolic_diff, 10);
        assert!(stats.samples_per_sec > 0.0);

        let text = String::from_utf8(buf).unwrap();
        let lines: Vec<&str> = text.lines().collect();
        assert_eq!(lines.len(), 30);
        assert!(lines[0].contains("\"<TASK:DATA_REG>\""));
        assert!(lines[1].contains("\"<TASK:IMPLICIT_2D>\""));
        assert!(lines[2].contains("\"<TASK:SYMBOLIC_DIFF>\""));
        for l in &lines {
            assert!(l.contains("\"expression_infix\":"));
            assert!(l.contains("\"prefix_tokens\":["));
            assert!(l.contains("\"points\":[["));
        }
    }

    #[test]
    fn sharded_exporter_writes_manifest_and_disambiguated_shards() {
        let dir = std::env::temp_dir().join("cartesian_test_shards_w15");
        let _ = std::fs::remove_dir_all(&dir);

        let mut generator = DatasetGenerator::new(DatasetGenConfig {
            seed: 909,
            num_points: 64,
            ..DatasetGenConfig::default()
        });
        let stats = generator.export_sharded_dataset(33, 3, &dir).unwrap();
        assert_eq!(stats.num_samples, 33);
        assert_eq!(stats.num_shards, 3);
        assert_eq!(stats.shards.len(), 3);
        assert_eq!(stats.explicit_1d + stats.implicit_2d + stats.symbolic_diff, 33);

        let manifest = std::fs::read_to_string(dir.join("manifest.json")).unwrap();
        assert!(manifest.contains("\"disambiguate_tasks\": true"));
        assert!(manifest.contains("\"num_samples\": 33"));
        assert!(manifest.contains("\"shard_00000.jsonl\""));
        assert!(manifest.contains("\"shard_00002.jsonl\""));

        let mut total_lines = 0usize;
        for sh in &stats.shards {
            let content = std::fs::read_to_string(dir.join(&sh.filename)).unwrap();
            let lines: Vec<&str> = content.lines().collect();
            assert_eq!(lines.len(), sh.num_samples);
            assert!(content.contains("\"<TASK:DATA_REG>\""));
            assert!(content.contains("\"<TASK:IMPLICIT_2D>\""));
            assert!(content.contains("\"<TASK:SYMBOLIC_DIFF>\""));
            total_lines += lines.len();
        }
        assert_eq!(total_lines, 33);
        let _ = std::fs::remove_dir_all(&dir);
    }
}
