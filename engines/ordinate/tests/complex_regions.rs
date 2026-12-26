//! Checks of `ComplexInterval` evaluation and `classify_region` against multiple-precision values
//! and against functions with prescribed zeros and poles.

use abscissa::complex::{Complex64, ComplexInterval, RegionClass, classify_region};
use abscissa::{Expr, Interval, SplitMix64, Tape, UnaryOp};
use ordinate::exact::{Ball, pi};
use ordinate::{ComplexCell, locate_singularities};

/// Complex number with multiple-precision components.
#[derive(Clone)]
struct Exact {
    re: Ball,
    im: Ball,
}

impl Exact {
    fn new(re: Ball, im: Ball) -> Self {
        Self { re, im }
    }

    fn mul(&self, o: &Self) -> Self {
        Self::new(
            self.re.mul(&o.re).sub(&self.im.mul(&o.im)),
            self.re.mul(&o.im).add(&self.im.mul(&o.re)),
        )
    }

    fn norm_sq(&self) -> Ball {
        self.re.sq().add(&self.im.sq())
    }

    fn recip(&self) -> Option<Self> {
        let n = self.norm_sq();
        Some(Self::new(self.re.div(&n)?, self.im.neg().div(&n)?))
    }

    fn cosh_sinh(y: &Ball) -> Option<(Ball, Ball)> {
        let (p, m) = (y.exp()?, y.neg().exp()?);
        let half = Ball::from_f64(0.5);
        Some((p.add(&m).mul(&half), p.sub(&m).mul(&half)))
    }

    /// Principal argument, if the signs of the components can be decided.
    fn arg(&self) -> Option<Ball> {
        let half_pi = pi().mul(&Ball::from_f64(0.5));
        match (self.re.sign()?, self.im.sign()?) {
            (1, _) => Some(self.im.div(&self.re)?.atan()),
            (_, 1) => Some(half_pi.sub(&self.re.div(&self.im)?.atan())),
            (_, -1) => Some(half_pi.neg().sub(&self.re.div(&self.im)?.atan())),
            (-1, 0) => Some(pi().clone()),
            _ => None,
        }
    }

    fn ln(&self) -> Option<Self> {
        Some(Self::new(self.norm_sq().ln()?.mul(&Ball::from_f64(0.5)), self.arg()?))
    }

    fn exp(&self) -> Option<Self> {
        let m = self.re.exp()?;
        let (s, c) = self.im.sin_cos();
        Some(Self::new(m.mul(&c), m.mul(&s)))
    }
}

fn eval(tape: &Tape, z: Complex64) -> Option<Exact> {
    let zero = Ball::from_int(0);
    let mut regs: Vec<Exact> = Vec::new();
    for ins in &tape.instrs {
        let get = |r: u16| &regs[r as usize];
        let v = match ins.op {
            0 => Exact::new(Ball::from_f64(z.re), Ball::from_f64(z.im)),
            1 => Exact::new(Ball::from_f64(tape.consts[ins.imm_idx as usize]), zero.clone()),
            2 => Exact::new(get(ins.src_a).re.add(&get(ins.src_b).re), get(ins.src_a).im.add(&get(ins.src_b).im)),
            3 => Exact::new(get(ins.src_a).re.sub(&get(ins.src_b).re), get(ins.src_a).im.sub(&get(ins.src_b).im)),
            4 => get(ins.src_a).mul(get(ins.src_b)),
            5 => get(ins.src_a).mul(&get(ins.src_b).recip()?),
            9 => Exact::new(get(ins.src_a).re.neg(), get(ins.src_a).im.neg()),
            10 | 11 => {
                let a = get(ins.src_a);
                let (s, c) = a.re.sin_cos();
                let (ch, sh) = Exact::cosh_sinh(&a.im)?;
                if ins.op == 10 {
                    Exact::new(s.mul(&ch), c.mul(&sh))
                } else {
                    Exact::new(c.mul(&ch), s.mul(&sh).neg())
                }
            }
            12 => get(ins.src_a).exp()?,
            13 => get(ins.src_a).ln()?,
            14 => {
                let l = get(ins.src_a).ln()?;
                let half = Ball::from_f64(0.5);
                Exact::new(l.re.mul(&half), l.im.mul(&half)).exp()?
            }
            15 => Exact::new(get(ins.src_a).norm_sq().sqrt()?, zero.clone()),
            16 => get(ins.src_a).mul(get(ins.src_a)),
            6 => {
                // The generator below produces integer exponents and 0.3 only.
                let e = &tape.consts[tape.instrs[ins.src_b as usize].imm_idx as usize];
                if e.fract() == 0.0 {
                    let mut p = Exact::new(Ball::from_int(1), zero.clone());
                    for _ in 0..e.abs() as i32 {
                        p = p.mul(get(ins.src_a));
                    }
                    if *e < 0.0 { p.recip()? } else { p }
                } else {
                    let l = get(ins.src_a).ln()?;
                    let e = Ball::from_f64(*e);
                    Exact::new(l.re.mul(&e), l.im.mul(&e)).exp()?
                }
            }
            _ => return None,
        };
        regs.push(v);
    }
    Some(regs.swap_remove(tape.output_reg as usize))
}

fn random_expr(rng: &mut SplitMix64, depth: u32) -> Expr {
    if depth == 0 || rng.next_f64() < 0.15 {
        return if rng.next_f64() < 0.7 {
            Expr::var("z")
        } else {
            Expr::num(rng.gen_range_i64(-30, 30) as f64 / 10.0)
        };
    }
    let a = random_expr(rng, depth - 1);
    match rng.gen_range_i64(0, 14) {
        0 | 1 => Expr::add(a, random_expr(rng, depth - 1)),
        2 | 3 => Expr::sub(a, random_expr(rng, depth - 1)),
        4 | 5 => Expr::mul(a, random_expr(rng, depth - 1)),
        6 => Expr::div(a, random_expr(rng, depth - 1)),
        7 => Expr::sq(a),
        8 => Expr::pow(a, Expr::num([-2.0, -1.0, 3.0, 5.0, 0.3][rng.gen_range_i64(0, 4) as usize])),
        k => {
            const OPS: [UnaryOp; 6] =
                [UnaryOp::Sin, UnaryOp::Cos, UnaryOp::Exp, UnaryOp::Ln, UnaryOp::Sqrt, UnaryOp::Abs];
            Expr::unary(OPS[(k - 9) as usize], a)
        }
    }
}

fn random_rect(rng: &mut SplitMix64) -> ComplexInterval {
    let mut side = || {
        let c = if rng.next_f64() < 0.2 { 0.0 } else { 6.0 * rng.next_f64() - 3.0 };
        let w = [0.0, 1e-9, 0.03, 0.5, 2.0][rng.gen_range_i64(0, 4) as usize] * rng.next_f64();
        if rng.next_f64() < 0.5 { Interval::new(c, c + w) } else { Interval::new(c - w, c) }
    };
    ComplexInterval::new(side(), side())
}

fn cases(n: usize) -> usize {
    if cfg!(debug_assertions) { n / 10 } else { n }
}

#[test]
fn rectangles_enclose_exact_values() {
    let mut rng = SplitMix64::new(0xC0);
    let n = cases(4000);
    let (mut checked, mut bounded) = (0, 0);
    for case in 0..n {
        let expr = random_expr(&mut rng, 1 + (case % 3) as u32);
        let tape = Tape::compile(&expr, &["z"]);
        let rect = random_rect(&mut rng);
        let w = tape.eval_complex_interval(&[rect]);
        bounded += w.is_bounded() as usize;
        for k in 0..5 {
            let mut pick = |iv: Interval| match k {
                0 => iv.lo,
                1 => iv.hi,
                _ => (iv.lo + (iv.hi - iv.lo) * rng.next_f64()).clamp(iv.lo, iv.hi),
            };
            let z = Complex64::new(pick(rect.re), pick(rect.im));
            if let Some(v) = eval(&tape, z) {
                checked += 1;
                assert!(
                    v.re.meets(w.re.lo, w.re.hi) && v.im.meets(w.im.lo, w.im.hi),
                    "{} at {:?} in {:?}: {:?} misses {:e} + {:e} i",
                    expr, z, rect, w, v.re.lo.approx(), v.im.lo.approx()
                );
            }
        }
    }
    println!("{} points checked on {} rectangles, {} bounded enclosures", checked, n, bounded);
    assert!(checked > 3 * n && bounded > n / 2);
}

#[test]
fn counts_agree_with_prescribed_zeros_and_poles() {
    // Rational functions with random dyadic zeros and poles, some of them repeated, times a
    // factor without zeros.
    let mut rng = SplitMix64::new(0x2E50);
    let z = Expr::var("z");
    let i_times = |b: f64| Expr::mul(Expr::num(b), Expr::unary(UnaryOp::Sqrt, Expr::num(-1.0)));
    let mut resolved = [0usize; 3];
    let mut total = 0;
    for _ in 0..cases(1500) {
        let mut roots = |count: i64| -> Vec<(f64, f64)> {
            let mut v: Vec<(f64, f64)> = (0..rng.gen_range_i64(0, count))
                .map(|_| (rng.gen_range_i64(-16, 16) as f64 / 8.0, rng.gen_range_i64(-16, 16) as f64 / 8.0))
                .collect();
            if v.len() > 1 && rng.next_f64() < 0.3 {
                v[1] = v[0];
            }
            v
        };
        let zeros = roots(4);
        let poles: Vec<_> = roots(3).into_iter().filter(|p| !zeros.contains(p)).collect();
        let product = |roots: &[(f64, f64)], start: Expr| {
            roots.iter().fold(start, |acc, &(a, b)| {
                Expr::mul(acc, Expr::sub(Expr::sub(z.clone(), Expr::num(a)), i_times(b)))
            })
        };
        let expr = Expr::div(
            product(&zeros, Expr::unary(UnaryOp::Exp, z.clone())),
            product(&poles, Expr::int(1)),
        );
        let tape = Tape::compile(&expr, &["z"]);
        // Edges at odd multiples of 1/32 avoid the roots.
        let mut side = || {
            let a = (2 * rng.gen_range_i64(-40, 10) + 1) as f64 / 32.0;
            (a, a + (2 * rng.gen_range_i64(4, 60)) as f64 / 32.0)
        };
        let (re, im) = (side(), side());
        let inside = |&&(a, b): &&(f64, f64)| re.0 < a && a < re.1 && im.0 < b && b < im.1;
        let n = zeros.iter().filter(inside).count() as u32;
        let p = poles.iter().filter(inside).count() as u32;
        let rect = ComplexInterval::new(Interval::new(re.0, re.1), Interval::new(im.0, im.1));
        total += 1;
        match classify_region(&tape, rect).class {
            RegionClass::Holomorphic { zeros: Some(k) } => {
                assert_eq!((k, 0), (n, p), "{} on {:?}", expr, rect);
                resolved[0] += 1;
            }
            RegionClass::Pole { order, exact } => {
                assert!(p > n && order == p - n && exact == (n == 0), "{} on {:?}", expr, rect);
                resolved[1] += 1;
            }
            RegionClass::Unresolved => {
                assert!(p > 0 && n >= p, "undecided although {} zeros, {} poles: {} on {:?}", n, p, expr, rect);
                resolved[2] += 1;
            }
            other => panic!("{:?} for {}", other, expr),
        }
    }
    println!("{} functions: {} holomorphic, {} with poles, {} undecided", total, resolved[0], resolved[1], resolved[2]);
    assert!(resolved[0] > total / 4 && resolved[1] > total / 10);
}

#[test]
fn located_regions_cover_every_zero_and_pole() {
    // Dyadic roots, so that containment in the closed cells is exact. A simple pole times a common
    // zero makes the count inexact, and nearby pairs of a zero and a pole cancel at low depth.
    let mut rng = SplitMix64::new(0xC07E2);
    let z = Expr::var("z");
    let (mut points, mut in_candidates) = (0, 0);
    for case in 0..cases(1200) {
        let mut root = || rng.gen_range_i64(-60, 60) as f64 / 64.0;
        let common = root();
        let pair = root();
        let zeros = [common, pair, root()];
        let poles = [common, common, pair + 1.0 / 64.0, root()];
        let product = |roots: &[f64]| {
            roots.iter().fold(Expr::int(1), |acc, &a| Expr::mul(acc, Expr::sub(z.clone(), Expr::num(a))))
        };
        let expr = Expr::div(product(&zeros), product(&poles));
        let tape = Tape::compile(&expr, &["z"]);
        let map = locate_singularities(&tape, (-1.0, 1.125), (-1.0, 1.0625), (case % 6) as u32);
        for &p in zeros.iter().chain(&poles) {
            let order = zeros.iter().filter(|&&q| q == p).count() as i64
                - poles.iter().filter(|&&q| q == p).count() as i64;
            if order == 0 {
                continue; // removable
            }
            let at = Complex64::new(p, 0.0);
            let hit = map.candidates.iter().any(|c| c.enclosure.contains(at));
            let rest = |cells: &[ComplexCell]| cells.iter().any(|c| c.contains(at));
            points += 1;
            in_candidates += hit as usize;
            assert!(hit || rest(&map.unresolved), "{} at depth {}: {} is not covered by {:?}", expr, case % 6, p, map);
        }
        // An exact candidate holds exactly the stated number of zeros or poles.
        for c in map.candidates.iter().filter(|c| c.exact) {
            let count = |roots: &[f64]| roots.iter().filter(|&&a| c.enclosure.contains(Complex64::new(a, 0.0))).count();
            assert_eq!(count(&zeros) as i32 - count(&poles) as i32, c.multiplicity, "{:?} for {}", c, expr);
        }
    }
    println!("{} points covered, {} of them by candidates", points, in_candidates);
    assert!(in_candidates * 2 > points);
}
