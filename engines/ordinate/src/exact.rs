//! Multiple-precision reference arithmetic used to check enclosures and curve samples.
//!
//! [`Dyadic`] represents numbers `m * 2^e` with an integer `m` of arbitrary size, so sums and
//! products are exact. [`Ball`] is an interval with dyadic endpoints rounded outward to
//! [`PRECISION`] bits; every elementary function is evaluated from its series with an explicit
//! bound for the truncated tail. Nothing here calls the floating-point math library, which makes
//! the module an independent reference for `abscissa::Interval`, whose guarantees depend on that
//! library. It is written for clarity and is far too slow for plotting.

use std::cmp::Ordering;
use std::sync::OnceLock;

use abscissa::Tape;

/// Working precision of [`Ball`] endpoints, in bits.
pub const PRECISION: usize = 256;

type Mag = Vec<u64>;

fn trim(m: &mut Mag) {
    while m.last() == Some(&0) {
        m.pop();
    }
}

fn mag_bits(m: &[u64]) -> usize {
    m.last().map_or(0, |top| 64 * m.len() - top.leading_zeros() as usize)
}

fn mag_cmp(a: &[u64], b: &[u64]) -> Ordering {
    a.len().cmp(&b.len()).then_with(|| a.iter().rev().cmp(b.iter().rev()))
}

fn mag_add(a: &[u64], b: &[u64]) -> Mag {
    let mut out = Vec::with_capacity(a.len().max(b.len()) + 1);
    let mut carry = 0u128;
    for i in 0..a.len().max(b.len()) {
        let t = carry + *a.get(i).unwrap_or(&0) as u128 + *b.get(i).unwrap_or(&0) as u128;
        out.push(t as u64);
        carry = t >> 64;
    }
    out.push(carry as u64);
    trim(&mut out);
    out
}

/// `a - b` for `a >= b`.
fn mag_sub(a: &[u64], b: &[u64]) -> Mag {
    let mut out = Vec::with_capacity(a.len());
    let mut borrow = false;
    for (i, &ai) in a.iter().enumerate() {
        let (t, b1) = ai.overflowing_sub(*b.get(i).unwrap_or(&0));
        let (t, b2) = t.overflowing_sub(borrow as u64);
        out.push(t);
        borrow = b1 || b2;
    }
    debug_assert!(!borrow);
    trim(&mut out);
    out
}

fn mag_mul(a: &[u64], b: &[u64]) -> Mag {
    let mut out = vec![0u64; a.len() + b.len()];
    for (i, &x) in a.iter().enumerate() {
        let mut carry = 0u128;
        for (j, &y) in b.iter().enumerate() {
            let t = out[i + j] as u128 + x as u128 * y as u128 + carry;
            out[i + j] = t as u64;
            carry = t >> 64;
        }
        out[i + b.len()] = carry as u64;
    }
    trim(&mut out);
    out
}

fn mag_shl(a: &[u64], n: usize) -> Mag {
    if a.is_empty() {
        return Vec::new();
    }
    let (words, bits) = (n / 64, n % 64);
    let mut out = vec![0u64; words];
    let mut carry = 0u64;
    for &x in a {
        out.push(if bits == 0 { x } else { (x << bits) | carry });
        carry = if bits == 0 { 0 } else { x >> (64 - bits) };
    }
    out.push(carry);
    trim(&mut out);
    out
}

/// `floor(a / 2^n)` and whether a nonzero part was discarded.
fn mag_shr(a: &[u64], n: usize) -> (Mag, bool) {
    let (words, bits) = (n / 64, n % 64);
    if words >= a.len() {
        return (Vec::new(), !a.is_empty());
    }
    let mut lost = a[..words].iter().any(|&w| w != 0);
    let src = &a[words..];
    let mut out = Vec::with_capacity(src.len());
    for i in 0..src.len() {
        let hi = if bits == 0 { 0 } else { src.get(i + 1).map_or(0, |w| w << (64 - bits)) };
        out.push((src[i] >> bits) | hi);
    }
    lost |= bits != 0 && src[0] << (64 - bits) != 0;
    trim(&mut out);
    (out, lost)
}

/// Quotient and remainder by schoolbook division: word by word for a one-word divisor, bit by bit
/// otherwise.
fn mag_divrem(num: &[u64], den: &[u64]) -> (Mag, Mag) {
    let mut quot = vec![0u64; num.len()];
    let mut rem: Mag = Vec::new();
    if let [d] = *den {
        let mut r = 0u128;
        for i in (0..num.len()).rev() {
            let t = (r << 64) | num[i] as u128;
            quot[i] = (t / d as u128) as u64;
            r = t % d as u128;
        }
        rem.push(r as u64);
    } else {
        for i in (0..mag_bits(num)).rev() {
            rem = mag_shl(&rem, 1);
            if num[i / 64] >> (i % 64) & 1 == 1 {
                rem = mag_add(&rem, &[1]);
            }
            if mag_cmp(&rem, den) != Ordering::Less {
                rem = mag_sub(&rem, den);
                quot[i / 64] |= 1 << (i % 64);
            }
        }
    }
    trim(&mut quot);
    trim(&mut rem);
    (quot, rem)
}

/// Exact number `(-1)^neg * mag * 2^exp`.
#[derive(Debug, Clone)]
pub struct Dyadic {
    neg: bool,
    mag: Mag,
    exp: i64,
}

impl Dyadic {
    pub fn zero() -> Self {
        Self { neg: false, mag: Vec::new(), exp: 0 }
    }

    /// Exact value of a finite `f64`.
    ///
    /// # Panics
    ///
    /// Panics on infinities and NaN.
    pub fn from_f64(v: f64) -> Self {
        assert!(v.is_finite(), "no exact value for {}", v);
        let bits = v.to_bits();
        let e = ((bits >> 52) & 0x7ff) as i64;
        let f = bits & ((1u64 << 52) - 1);
        let (m, exp) = if e == 0 { (f, -1074) } else { (f | (1u64 << 52), e - 1075) };
        if m == 0 {
            return Self::zero();
        }
        let tz = m.trailing_zeros();
        Self { neg: v < 0.0, mag: vec![m >> tz], exp: exp + tz as i64 }
    }

    pub fn from_int(v: i64) -> Self {
        let mut mag = vec![v.unsigned_abs()];
        trim(&mut mag);
        Self { neg: v < 0, mag, exp: 0 }
    }

    /// -1, 0 or 1.
    pub fn signum(&self) -> i32 {
        match (self.mag.is_empty(), self.neg) {
            (true, _) => 0,
            (false, true) => -1,
            (false, false) => 1,
        }
    }

    pub fn neg(&self) -> Self {
        Self { neg: !self.neg, mag: self.mag.clone(), exp: self.exp }
    }

    pub fn abs(&self) -> Self {
        Self { neg: false, mag: self.mag.clone(), exp: self.exp }
    }

    pub fn add(&self, o: &Self) -> Self {
        if self.mag.is_empty() {
            return o.clone();
        }
        if o.mag.is_empty() {
            return self.clone();
        }
        let exp = self.exp.min(o.exp);
        let a = mag_shl(&self.mag, (self.exp - exp) as usize);
        let b = mag_shl(&o.mag, (o.exp - exp) as usize);
        if self.neg == o.neg {
            return Self { neg: self.neg, mag: mag_add(&a, &b), exp };
        }
        match mag_cmp(&a, &b) {
            Ordering::Equal => Self::zero(),
            Ordering::Greater => Self { neg: self.neg, mag: mag_sub(&a, &b), exp },
            Ordering::Less => Self { neg: o.neg, mag: mag_sub(&b, &a), exp },
        }
    }

    pub fn sub(&self, o: &Self) -> Self {
        self.add(&o.neg())
    }

    pub fn mul(&self, o: &Self) -> Self {
        if self.mag.is_empty() || o.mag.is_empty() {
            return Self::zero();
        }
        Self { neg: self.neg != o.neg, mag: mag_mul(&self.mag, &o.mag), exp: self.exp + o.exp }
    }

    /// `self * 2^n`.
    pub fn scale(&self, n: i64) -> Self {
        Self { neg: self.neg, mag: self.mag.clone(), exp: self.exp + n }
    }

    pub fn compare(&self, o: &Self) -> Ordering {
        self.sub(o).signum().cmp(&0)
    }

    pub fn le(&self, o: &Self) -> bool {
        self.compare(o) != Ordering::Greater
    }

    /// Exponent `k` with `2^(k-1) <= |self| < 2^k`, or `None` for zero.
    fn magnitude(&self) -> Option<i64> {
        (!self.mag.is_empty()).then(|| self.exp + mag_bits(&self.mag) as i64)
    }

    /// Nearest-below (`up == false`) or nearest-above number with at most `bits` significant bits.
    pub fn round(&self, bits: usize, up: bool) -> Self {
        let have = mag_bits(&self.mag);
        if have <= bits {
            return self.clone();
        }
        let drop = have - bits;
        let (mut mag, lost) = mag_shr(&self.mag, drop);
        if lost && up != self.neg {
            mag = mag_add(&mag, &[1]);
        }
        Self { neg: self.neg, mag, exp: self.exp + drop as i64 }
    }

    /// Quotient rounded down or up to about `bits` significant bits.
    fn div_dir(&self, o: &Self, bits: usize, up: bool) -> Self {
        assert!(!o.mag.is_empty(), "division by zero");
        if self.mag.is_empty() {
            return Self::zero();
        }
        // Scale the numerator so that the integer quotient has at least `bits` bits.
        let shift = (bits + 1 + mag_bits(&o.mag)).saturating_sub(mag_bits(&self.mag));
        let num = mag_shl(&self.mag, shift);
        let (mut quot, rem) = mag_divrem(&num, &o.mag);
        let neg = self.neg != o.neg;
        if !rem.is_empty() && up != neg {
            quot = mag_add(&quot, &[1]);
        }
        Self { neg, mag: quot, exp: self.exp - o.exp - shift as i64 }
    }

    /// Square root of a non-negative number, rounded down or up to at least `bits` bits.
    fn sqrt_dir(&self, bits: usize, up: bool) -> Self {
        assert!(self.signum() >= 0, "square root of a negative number");
        if self.mag.is_empty() {
            return Self::zero();
        }
        let mut shift = (2 * bits + 2).saturating_sub(mag_bits(&self.mag));
        if (self.exp - shift as i64).rem_euclid(2) == 1 {
            shift += 1;
        }
        let n = mag_shl(&self.mag, shift);
        // Bit-by-bit integer square root: keep root^2 <= n.
        let mut root: Mag = Vec::new();
        for i in (0..mag_bits(&n).div_ceil(2)).rev() {
            let cand = mag_add(&root, &mag_shl(&[1], i));
            if mag_cmp(&mag_mul(&cand, &cand), &n) != Ordering::Greater {
                root = cand;
            }
        }
        if up && mag_cmp(&mag_mul(&root, &root), &n) != Ordering::Equal {
            root = mag_add(&root, &[1]);
        }
        Self { neg: false, mag: root, exp: (self.exp - shift as i64) / 2 }
    }

    /// An `f64` near the value, for messages only.
    pub fn approx(&self) -> f64 {
        let r = self.round(60, false);
        let m = r.mag.first().copied().unwrap_or(0) as f64;
        let e = r.exp.clamp(-2000, 2000) as i32;
        let v = m * 2.0f64.powi(e / 2) * 2.0f64.powi(e - e / 2);
        if r.neg { -v } else { v }
    }
}

/// Interval `[lo, hi]` with dyadic endpoints.
#[derive(Debug, Clone)]
pub struct Ball {
    pub lo: Dyadic,
    pub hi: Dyadic,
}

impl Ball {
    fn outward(lo: Dyadic, hi: Dyadic) -> Self {
        Self { lo: lo.round(PRECISION, false), hi: hi.round(PRECISION, true) }
    }

    pub fn point(v: Dyadic) -> Self {
        Self { lo: v.clone(), hi: v }
    }

    pub fn from_f64(v: f64) -> Self {
        Self::point(Dyadic::from_f64(v))
    }

    pub fn from_int(v: i64) -> Self {
        Self::point(Dyadic::from_int(v))
    }

    /// Enclosure of the decimal number `digits * 10^-places`.
    pub fn from_decimal(digits: i64, places: u32) -> Self {
        let mut den = Dyadic::from_int(1);
        for _ in 0..places {
            den = den.mul(&Dyadic::from_int(10));
        }
        Self::from_int(digits).div(&Self::point(den)).expect("nonzero denominator")
    }

    /// Sign of every number in the interval, if it is the same for all.
    pub fn sign(&self) -> Option<i32> {
        let s = self.lo.signum();
        (s == self.hi.signum()).then_some(s)
    }

    /// `false` only if the interval contains no point of `[lo, hi]`. An infinite endpoint is
    /// unbounded.
    pub fn meets(&self, lo: f64, hi: f64) -> bool {
        (lo == f64::NEG_INFINITY || Dyadic::from_f64(lo).le(&self.hi))
            && (hi == f64::INFINITY || self.lo.le(&Dyadic::from_f64(hi)))
    }

    pub fn neg(&self) -> Self {
        Self { lo: self.hi.neg(), hi: self.lo.neg() }
    }

    pub fn add(&self, o: &Self) -> Self {
        Self::outward(self.lo.add(&o.lo), self.hi.add(&o.hi))
    }

    pub fn sub(&self, o: &Self) -> Self {
        self.add(&o.neg())
    }

    pub fn mul(&self, o: &Self) -> Self {
        let p = [self.lo.mul(&o.lo), self.lo.mul(&o.hi), self.hi.mul(&o.lo), self.hi.mul(&o.hi)];
        let (mut lo, mut hi) = (p[0].clone(), p[0].clone());
        for q in &p[1..] {
            if q.le(&lo) {
                lo = q.clone();
            }
            if hi.le(q) {
                hi = q.clone();
            }
        }
        Self::outward(lo, hi)
    }

    /// `None` if the divisor may be zero.
    pub fn div(&self, o: &Self) -> Option<Self> {
        if o.sign()? == 0 {
            return None;
        }
        let one = Dyadic::from_int(1);
        let inv = Self {
            lo: one.div_dir(&o.hi, PRECISION, false),
            hi: one.div_dir(&o.lo, PRECISION, true),
        };
        Some(self.mul(&inv))
    }

    pub fn abs(&self) -> Self {
        match self.sign() {
            Some(-1) => self.neg(),
            Some(_) => self.clone(),
            None => {
                let (a, b) = (self.lo.abs(), self.hi.abs());
                Self { lo: Dyadic::zero(), hi: if a.le(&b) { b } else { a } }
            }
        }
    }

    pub fn sq(&self) -> Self {
        let a = self.abs();
        Self::outward(a.lo.mul(&a.lo), a.hi.mul(&a.hi))
    }

    /// `None` if some number in the interval is negative.
    pub fn sqrt(&self) -> Option<Self> {
        (self.lo.signum() >= 0).then(|| Self {
            lo: self.lo.sqrt_dir(PRECISION, false),
            hi: self.hi.sqrt_dir(PRECISION, true),
        })
    }

    /// Enlarge by `radius >= 0` on both sides.
    fn inflate(&self, radius: &Dyadic) -> Self {
        Self::outward(self.lo.sub(radius), self.hi.add(radius))
    }

    /// Quotient by a positive integer.
    fn div_int(&self, n: i64) -> Self {
        assert!(n > 0);
        let n = Dyadic::from_int(n);
        Self { lo: self.lo.div_dir(&n, PRECISION, false), hi: self.hi.div_dir(&n, PRECISION, true) }
    }

    /// Exponential function, from the Taylor series after argument halving. `None` if the value may
    /// exceed e^2000; values below e^-2000 are enclosed by `[0, 2^-2800]`.
    pub fn exp(&self) -> Option<Self> {
        if !self.hi.le(&Dyadic::from_int(2000)) {
            return None;
        }
        let at = |x: &Dyadic| -> Ball {
            if !Dyadic::from_int(-2000).le(x) {
                return Ball { lo: Dyadic::zero(), hi: Dyadic::from_int(1).scale(-2800) };
            }
            let halvings = (x.magnitude().unwrap_or(0) + 16).max(0);
            let r = Ball::point(x.scale(-halvings)); // |r| < 2^-16
            let mut term = Ball::from_int(1);
            let mut total = term.clone();
            let mut n = 1;
            while 16 * n < PRECISION as i64 + 80 {
                term = term.mul(&r).div_int(n);
                total = total.add(&term);
                n += 1;
            }
            // The tail is bounded by twice the next term, which is below 2^(-16 n).
            let mut y = total.inflate(&Dyadic::from_int(1).scale(1 - 16 * n));
            for _ in 0..halvings {
                y = y.sq();
            }
            y
        };
        Some(Self { lo: at(&self.lo).lo, hi: at(&self.hi).hi })
    }

    /// Sine and cosine; `[-1, 1]` for an argument that may exceed 2^60 in magnitude.
    pub fn sin_cos(&self) -> (Self, Self) {
        if !self.abs().hi.le(&Dyadic::from_int(1 << 60)) {
            let all = Self { lo: Dyadic::from_int(-1), hi: Dyadic::from_int(1) };
            return (all.clone(), all);
        }
        let mid = self.lo.add(&self.hi).scale(-1);
        let radius = self.hi.sub(&self.lo);
        let half_pi = Ball { lo: pi().lo.scale(-1), hi: pi().hi.scale(-1) };
        let mut quarter = 0i64;
        let mut r = Ball::point(mid.clone());
        // Each pass removes about 53 leading bits of the quotient.
        while !r.abs().hi.le(&Dyadic::from_int(1)) {
            quarter += (r.lo.approx() / std::f64::consts::FRAC_PI_2).round() as i64;
            r = Ball::point(mid.clone()).sub(&half_pi.mul(&Ball::from_int(quarter)));
        }
        let r2 = r.sq();
        let (mut sin, mut cos) = (r.clone(), Ball::from_int(1));
        let (mut ts, mut tc) = (r, Ball::from_int(1));
        for n in 1..40 {
            tc = tc.mul(&r2).div_int((2 * n - 1) * 2 * n).neg();
            ts = ts.mul(&r2).div_int(2 * n * (2 * n + 1)).neg();
            cos = cos.add(&tc);
            sin = sin.add(&ts);
        }
        // Alternating series with decreasing terms: the next terms are below 1/80! < 2^-390.
        let tail = Dyadic::from_int(1).scale(-390).add(&radius);
        let (s, c) = (sin.inflate(&tail), cos.inflate(&tail));
        match quarter.rem_euclid(4) {
            0 => (s, c),
            1 => (c, s.neg()),
            2 => (s.neg(), c.neg()),
            _ => (c.neg(), s),
        }
    }

    pub fn sin(&self) -> Self {
        self.sin_cos().0
    }

    pub fn cos(&self) -> Self {
        self.sin_cos().1
    }

    /// Natural logarithm; `None` if some number in the interval is not positive.
    pub fn ln(&self) -> Option<Self> {
        if self.lo.signum() <= 0 {
            return None;
        }
        let at = |x: &Dyadic| -> Ball {
            let k = x.magnitude().expect("positive");
            let m = Ball::point(x.scale(-k)); // in [1/2, 1)
            let one = Ball::from_int(1);
            let z = m.sub(&one).div(&m.add(&one)).expect("positive denominator");
            atanh_small(&z).mul(&Ball::from_int(2)).add(&ln2().mul(&Ball::from_int(k)))
        };
        Some(Self { lo: at(&self.lo).lo, hi: at(&self.hi).hi })
    }

    /// Arctangent, after three half-angle reductions.
    pub fn atan(&self) -> Self {
        let at = |x: &Dyadic| -> Ball {
            let one = Ball::from_int(1);
            let mut t = Ball::point(x.clone());
            for _ in 0..3 {
                let d = one.add(&one.add(&t.sq()).sqrt().expect("positive"));
                t = t.div(&d).expect("positive denominator");
            }
            // |t| < tan(pi/16) < 0.2
            let mut term = t.clone();
            let mut total = t.clone();
            let t2 = t.sq().neg();
            for n in 1..64 {
                term = term.mul(&t2);
                total = total.add(&term.div_int(2 * n + 1));
            }
            let y = total.inflate(&Dyadic::from_int(1).scale(-290)); // 0.2^129 < 2^-299
            Ball { lo: y.lo.scale(3), hi: y.hi.scale(3) }
        };
        Self { lo: at(&self.lo).lo, hi: at(&self.hi).hi }
    }

    /// Real power `self^b`; `None` for a negative base, and for zero to a non-positive power.
    fn pow_real(&self, b: &Self) -> Option<Self> {
        let at = |x: Self| x.ln()?.mul(b).exp();
        if self.lo.signum() > 0 {
            return at(self.clone());
        }
        if self.lo.signum() < 0 || b.lo.signum() <= 0 {
            return None;
        }
        if self.hi.signum() == 0 {
            return Some(self.clone());
        }
        Some(Self { lo: Dyadic::zero(), hi: at(Self::point(self.hi.clone()))?.hi })
    }

    /// Integer power; `None` for a negative power of an interval containing zero.
    pub fn powi(&self, n: i64) -> Option<Self> {
        let mut acc = Self::from_int(1);
        for i in (0..64).rev() {
            acc = acc.sq();
            if n.unsigned_abs() >> i & 1 == 1 {
                acc = acc.mul(self);
            }
        }
        if n < 0 { Self::from_int(1).div(&acc) } else { Some(acc) }
    }
}

/// `atanh(z)` for `|z| <= 1/3`.
fn atanh_small(z: &Ball) -> Ball {
    let z2 = z.sq();
    let mut term = z.clone();
    let mut total = z.clone();
    for n in 1..100 {
        term = term.mul(&z2);
        total = total.add(&term.div_int(2 * n + 1));
    }
    total.inflate(&Dyadic::from_int(1).scale(-310)) // 3^-201 < 2^-318
}

fn ln2() -> &'static Ball {
    static LN2: OnceLock<Ball> = OnceLock::new();
    LN2.get_or_init(|| {
        let third = Ball::from_int(1).div_int(3);
        atanh_small(&third).mul(&Ball::from_int(2))
    })
}

/// Enclosure of pi (Machin's formula).
pub fn pi() -> &'static Ball {
    static PI: OnceLock<Ball> = OnceLock::new();
    PI.get_or_init(|| {
        let atan_inv = |q: i64| {
            let x = Ball::from_int(1).div_int(q);
            let x2 = x.sq().neg();
            let (mut term, mut total) = (x.clone(), x);
            for n in 1..70 {
                term = term.mul(&x2);
                total = total.add(&term.div_int(2 * n + 1));
            }
            total.inflate(&Dyadic::from_int(1).scale(-320)) // 5^-141 < 2^-327
        };
        atan_inv(5).mul(&Ball::from_int(16)).sub(&atan_inv(239).mul(&Ball::from_int(4)))
    })
}

/// Enclosure of the value of `tape` at exact inputs, with constants taken as their exact `f64`
/// values. `None` if some subterm is undefined, or not provably defined at this precision.
pub fn eval_tape(tape: &Tape, inputs: &[Ball]) -> Option<Ball> {
    let consts: Vec<Ball> = tape.consts.iter().map(|&c| Ball::from_f64(c)).collect();
    eval_tape_with_consts(tape, inputs, &consts)
}

/// As [`eval_tape`], with explicit values for the constants of the tape.
pub fn eval_tape_with_consts(tape: &Tape, inputs: &[Ball], consts: &[Ball]) -> Option<Ball> {
    let mut regs: Vec<Ball> = Vec::with_capacity(tape.instrs.len());
    for ins in &tape.instrs {
        let (ia, ib) = (ins.src_a as usize, ins.src_b as usize);
        let value = match ins.op {
            0 => inputs[ins.imm_idx as usize].clone(),
            1 => consts[ins.imm_idx as usize].clone(),
            2 => regs[ia].add(&regs[ib]),
            3 => regs[ia].sub(&regs[ib]),
            4 => regs[ia].mul(&regs[ib]),
            5 => regs[ia].div(&regs[ib])?,
            6 => {
                let (a, b) = (&regs[ia], &regs[ib]);
                let e = b.lo.approx();
                let integer = b.lo.compare(&b.hi) == Ordering::Equal && e.fract() == 0.0 && e.abs() < 1e15;
                if integer { a.powi(e as i64)? } else { a.pow_real(b)? }
            }
            op @ (7 | 8) => {
                let (a, b) = (&regs[ia], &regs[ib]);
                let pick = |p: &Dyadic, q: &Dyadic| if (op == 7) == p.le(q) { p.clone() } else { q.clone() };
                Ball { lo: pick(&a.lo, &b.lo), hi: pick(&a.hi, &b.hi) }
            }
            9 => regs[ia].neg(),
            10 => regs[ia].sin(),
            11 => regs[ia].cos(),
            12 => regs[ia].exp()?,
            13 => regs[ia].ln()?,
            14 => regs[ia].sqrt()?,
            15 => regs[ia].abs(),
            16 => regs[ia].sq(),
            _ => return None,
        };
        regs.push(value);
    }
    Some(regs.swap_remove(tape.output_reg as usize))
}

/// Sign of the tape at an exact `f64` point, if it is defined and can be decided.
pub fn sign_at(tape: &Tape, point: &[f64]) -> Option<i32> {
    let inputs: Vec<Ball> = point.iter().map(|&v| Ball::from_f64(v)).collect();
    eval_tape(tape, &inputs)?.sign()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn close(b: &Ball, v: f64) -> bool {
        let w = b.hi.sub(&b.lo).approx();
        w <= 1e-60 * v.abs().max(1.0) && (b.lo.approx() - v).abs() <= 1e-15 * v.abs().max(1.0)
    }

    #[test]
    fn exact_arithmetic_identities() {
        // The binary64 values of 0.1, 0.2 and 0.3 satisfy 0.1 + 0.2 - 0.3 = 2^-55 exactly.
        let d = |v: f64| Dyadic::from_f64(v);
        let r = d(0.1).add(&d(0.2)).sub(&d(0.3));
        assert_eq!(r.approx(), 2.0f64.powi(-55));
        // (10^16 + 1)^2 = 10^32 + 2 * 10^16 + 1, far beyond 53 bits.
        let a = Dyadic::from_int(10_000_000_000_000_001);
        let b = d(1e16).mul(&d(1e16)).add(&d(2e16)).add(&Dyadic::from_int(1));
        assert_eq!(a.mul(&a).compare(&b), Ordering::Equal);
        // Subnormal and huge operands combine exactly.
        let t = d(5e-324).add(&d(1e300)).sub(&d(1e300));
        assert_eq!(t.compare(&d(5e-324)), Ordering::Equal);
        assert_eq!(d(-3.5).round(2, false).approx(), -4.0);
        assert_eq!(d(-3.5).round(2, true).approx(), -3.0);
    }

    #[test]
    fn elementary_functions_satisfy_identities() {
        let half = Ball::from_f64(0.5);
        // Published leading digits.
        assert!(close(pi(), std::f64::consts::PI));
        assert!(close(ln2(), std::f64::consts::LN_2));
        assert!(close(&Ball::from_int(1).exp().unwrap(), std::f64::consts::E));
        assert!(close(&Ball::from_int(1).atan().mul(&Ball::from_int(4)), std::f64::consts::PI));
        // sin(pi/6) = 1/2, sin^2 + cos^2 = 1, exp(ln x) = x, sqrt(x)^2 = x.
        let s = pi().div_int(6).sin();
        assert!(s.sub(&half).sign().is_none() && close(&s, 0.5));
        let x = Ball::from_f64(-12345.678);
        let (s, c) = x.sin_cos();
        assert!(close(&s.sq().add(&c.sq()), 1.0));
        let y = Ball::from_f64(7.25e-9);
        assert!(close(&y.ln().unwrap().exp().unwrap(), 7.25e-9));
        assert!(close(&y.sqrt().unwrap().sq(), 7.25e-9));
        assert!(close(&Ball::from_f64(1.5).powi(-3).unwrap(), 8.0 / 27.0));
    }
}
