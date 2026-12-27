//! Execution tests of the WGSL emitted by `Tape::emit_wgsl` and `Tape::emit_wgsl_interval`.
//!
//! The emitted source is parsed and run by a small interpreter for the subset of WGSL that the
//! code generator uses. The interpreter checks types and name uniqueness. In its adversarial mode
//! every operation returns a random result allowed by the accuracy table of the WGSL specification
//! (either neighbour for sums and products, 2.5 ulp for division, `3 + 2|x|` ulp for `exp`, 2^-11
//! for `sin` and `cos` on `[-pi, pi]`, ...), subnormals are flushed at random, and overflow or an
//! argument outside the domain of a builtin yields NaN. The interval shader must enclose the exact
//! value of the function under this model. No GPU is involved.

use std::collections::HashMap;

use abscissa::{BinOp, Expr, SplitMix64, Tape, UnaryOp, parse_expr};
use ordinate::exact::{Ball, eval_tape};

#[derive(Debug, Clone, PartialEq)]
enum Tok {
    Num(f32),
    Name(String),
    Sym(&'static str),
}

fn lex(src: &str) -> Vec<Tok> {
    const SYMBOLS: [&str; 23] = [
        "->", "||", "&&", "<=", ">=", "==", "(", ")", "{", "}", ",", ";", ":", "=", "+", "-", "*", "/", "<", ">",
        ".", "|", "!",
    ];
    let mut out = Vec::new();
    for line in src.lines() {
        let mut rest = line.split("//").next().unwrap().trim_start();
        while let Some(c) = rest.chars().next() {
            let mut len = if c.is_ascii_digit() {
                let hex = rest.starts_with("0x");
                let mut n = if hex { 2 } else { 0 };
                let b = rest.as_bytes();
                while n < b.len() {
                    let ch = b[n] as char;
                    let exponent_sign = (ch == '+' || ch == '-') && b[n - 1] == if hex { b'p' } else { b'e' };
                    if ch.is_ascii_alphanumeric() || ch == '.' || exponent_sign {
                        n += 1;
                    } else {
                        break;
                    }
                }
                let text = &rest[..n];
                let value = if hex { parse_hex(text) } else { parse_decimal(text) };
                out.push(Tok::Num(value));
                n
            } else if c.is_ascii_alphabetic() || c == '_' {
                let n = rest.find(|ch: char| !ch.is_ascii_alphanumeric() && ch != '_').unwrap_or(rest.len());
                out.push(Tok::Name(rest[..n].to_string()));
                n
            } else {
                let s = SYMBOLS.iter().find(|s| rest.starts_with(**s)).unwrap_or_else(|| panic!("bad token: {}", rest));
                out.push(Tok::Sym(s));
                s.len()
            };
            len += rest[len..].len() - rest[len..].trim_start().len();
            rest = &rest[len..];
        }
    }
    out
}

fn parse_decimal(text: &str) -> f32 {
    let digits = text.strip_suffix('f').unwrap_or_else(|| panic!("untyped literal {}", text));
    let v: f32 = digits.parse().unwrap_or_else(|_| panic!("bad literal {}", text));
    assert!(v.is_finite(), "literal {} overflows", text);
    v
}

fn parse_hex(text: &str) -> f32 {
    if let Some(u) = text.strip_suffix('u') {
        // Only used for the bit pattern of a NaN; carried as an f32 bit pattern.
        return f32::from_bits(u32::from_str_radix(&u[2..], 16).unwrap());
    }
    let (mant, exp) = text[2..].strip_suffix('f').unwrap().split_once('p').unwrap();
    let (int, frac) = mant.split_once('.').unwrap();
    let m = u64::from_str_radix(&format!("{}{}", int, frac), 16).unwrap() as f64;
    let v = m * 2.0f64.powi(exp.parse::<i32>().unwrap() - 4 * frac.len() as i32);
    assert_eq!(v as f32 as f64, v, "inexact hexadecimal literal {}", text);
    v as f32
}

#[derive(Debug, Clone)]
enum Ast {
    Num(f32),
    Name(String),
    Call(String, Vec<Ast>),
    Member(Box<Ast>, usize),
    Neg(Box<Ast>),
    Bin(&'static str, Box<Ast>, Box<Ast>),
}

struct Function {
    params: Vec<(String, String)>,
    ret: String,
    lets: Vec<(String, Option<String>, Ast)>,
    result: Ast,
}

#[derive(Default)]
struct Module {
    consts: HashMap<String, f32>,
    functions: HashMap<String, Function>,
}

struct Parser {
    toks: Vec<Tok>,
    pos: usize,
}

impl Parser {
    fn is(&self, s: &str) -> bool {
        matches!(self.toks.get(self.pos), Some(Tok::Sym(t)) if *t == s)
    }

    fn accept(&mut self, s: &str) -> bool {
        let hit = self.is(s);
        self.pos += hit as usize;
        hit
    }

    fn expect(&mut self, s: &str) {
        assert!(self.accept(s), "expected `{}`, found {:?}", s, self.toks.get(self.pos));
    }

    fn name(&mut self) -> String {
        let Some(Tok::Name(n)) = self.toks.get(self.pos).cloned() else {
            panic!("expected a name, found {:?}", self.toks.get(self.pos))
        };
        self.pos += 1;
        n
    }

    fn ty(&mut self) -> String {
        let base = self.name();
        if base == "vec2" {
            self.expect("<");
            assert_eq!(self.name(), "f32");
            self.expect(">");
        }
        base
    }

    fn module(mut self) -> Module {
        let mut m = Module::default();
        while self.pos < self.toks.len() {
            match self.name().as_str() {
                "const" => {
                    let name = self.name();
                    self.expect(":");
                    assert_eq!(self.ty(), "f32");
                    self.expect("=");
                    let Some(Tok::Num(v)) = self.toks.get(self.pos).cloned() else { panic!("constant literal") };
                    self.pos += 1;
                    self.expect(";");
                    assert!(m.consts.insert(name, v).is_none());
                }
                "fn" => {
                    let name = self.name();
                    let f = self.function();
                    assert!(m.functions.insert(name.clone(), f).is_none(), "{} redefined", name);
                }
                other => panic!("unexpected declaration `{}`", other),
            }
        }
        m
    }

    fn function(&mut self) -> Function {
        self.expect("(");
        let mut params = Vec::new();
        while !self.accept(")") {
            let n = self.name();
            self.expect(":");
            params.push((n, self.ty()));
            self.accept(",");
        }
        self.expect("->");
        let ret = self.ty();
        self.expect("{");
        let mut lets = Vec::new();
        loop {
            match self.name().as_str() {
                "let" => {
                    let n = self.name();
                    let ty = self.accept(":").then(|| self.ty());
                    self.expect("=");
                    let e = self.expr(0);
                    self.expect(";");
                    lets.push((n, ty, e));
                }
                "return" => {
                    let result = self.expr(0);
                    self.expect(";");
                    self.expect("}");
                    let mut names: Vec<&String> = params.iter().map(|p| &p.0).chain(lets.iter().map(|l| &l.0)).collect();
                    names.sort();
                    assert!(names.windows(2).all(|w| w[0] != w[1]), "name declared twice in {:?}", names);
                    return Function { params, ret, lets, result };
                }
                other => panic!("unexpected statement `{}`", other),
            }
        }
    }

    fn expr(&mut self, level: usize) -> Ast {
        const LEVELS: [&[&str]; 6] =
            [&["||"], &["&&"], &["<=", ">=", "==", "<", ">"], &["|"], &["+", "-"], &["*", "/"]];
        if level == LEVELS.len() {
            return self.unary();
        }
        let mut lhs = self.expr(level + 1);
        while let Some(op) = LEVELS[level].iter().find(|op| self.is(op)) {
            self.pos += 1;
            let rhs = self.expr(level + 1);
            lhs = Ast::Bin(op, Box::new(lhs), Box::new(rhs));
        }
        lhs
    }

    fn unary(&mut self) -> Ast {
        if self.accept("-") {
            return Ast::Neg(Box::new(self.unary()));
        }
        let mut e = if self.accept("(") {
            let e = self.expr(0);
            self.expect(")");
            e
        } else if let Some(Tok::Num(v)) = self.toks.get(self.pos).cloned() {
            self.pos += 1;
            Ast::Num(v)
        } else {
            let mut n = self.name();
            if (n == "vec2" || n == "bitcast") && self.accept("<") {
                n = format!("{}<{}>", n, self.name());
                self.expect(">");
            }
            if self.accept("(") {
                let mut args = Vec::new();
                while !self.accept(")") {
                    args.push(self.expr(0));
                    self.accept(",");
                }
                Ast::Call(n, args)
            } else {
                Ast::Name(n)
            }
        };
        while self.accept(".") {
            let c = self.name();
            let i = ["x", "y"].iter().position(|n| *n == c).expect("component");
            e = Ast::Member(Box::new(e), i);
        }
        e
    }
}

#[derive(Debug, Clone, Copy, PartialEq)]
enum Val {
    F(f32),
    V([f32; 2]),
    B(bool),
}

impl Val {
    fn ty(self) -> &'static str {
        match self {
            Val::F(_) => "f32",
            Val::V(_) => "vec2",
            Val::B(_) => "bool",
        }
    }
}

struct Device {
    rng: SplitMix64,
    adversarial: bool,
}

impl Device {
    fn coin(&mut self) -> bool {
        self.adversarial && self.rng.next_f64() < 0.5
    }

    fn flush(&mut self, v: f32) -> f32 {
        if v.is_subnormal() && self.coin() { 0.0 } else { v }
    }

    /// Overflow and undefined results are poisoned.
    fn finish(&mut self, v: f32) -> f32 {
        if self.adversarial && !v.is_finite() { f32::NAN } else { self.flush(v) }
    }

    /// Result within `err` (absolute) of `exact`, rounded towards it.
    fn within(&mut self, exact: f64, err: f64) -> f32 {
        if !self.adversarial {
            return exact as f32;
        }
        let u = 2.0 * self.rng.next_f64() - 1.0;
        let v = exact + err * [u, 1.0, -1.0][(self.rng.next_u64() % 3) as usize];
        let mut c = v as f32;
        if (c as f64 - exact).abs() > err {
            c = if c as f64 > exact { c.next_down() } else { c.next_up() };
        }
        if (c as f64 - exact).abs() > err { exact as f32 } else { c }
    }

    fn ulps(&mut self, exact: f64, n: f64) -> f32 {
        let c = (exact as f32).abs();
        let ulp = (c.next_up() - c) as f64;
        self.within(exact, n * ulp)
    }

    fn arith(&mut self, op: &str, a: f32, b: f32) -> f32 {
        let (a, b) = (self.flush(a), self.flush(b));
        let (x, y) = (a as f64, b as f64);
        let r = match op {
            "/" if y == 0.0 => f32::NAN,
            "/" => self.ulps(x / y, 2.5),
            _ => {
                // Rounded value and sign of the remaining error, both exact in f64.
                let (v, tail) = match op {
                    "+" | "-" => {
                        let y = if op == "+" { y } else { -y };
                        let s = x + y;
                        let t = s - x;
                        (s, (x - (s - t)) + (y - t))
                    }
                    _ => (x * y, 0.0),
                };
                let c = v as f32;
                let err = (v - c as f64) + tail;
                if err != 0.0 && self.coin() {
                    if err > 0.0 { c.next_up() } else { c.next_down() }
                } else {
                    c
                }
            }
        };
        self.finish(r)
    }

    fn unary(&mut self, f: &str, a: f32) -> f32 {
        let a = self.flush(a);
        let x = a as f64;
        let r = match f {
            "abs" => return a.abs(),
            "floor" => return a.floor(),
            "exp" => self.ulps(x.exp(), 3.0 + 2.0 * x.abs()),
            "log" if x <= 0.0 => f32::NAN,
            "log" if (0.5..=2.0).contains(&x) => self.within(x.ln(), 2.0f64.powi(-21)),
            "log" => self.ulps(x.ln(), 3.0),
            // Specified as 1 / inverseSqrt(x), which is undefined at zero.
            "sqrt" if self.adversarial && x <= 0.0 => f32::NAN,
            "sqrt" if !self.adversarial => a.sqrt(),
            "sqrt" => {
                let inv = self.ulps(1.0 / x.sqrt(), 2.0);
                self.ulps(1.0 / inv as f64, 2.5)
            }
            "sin" | "cos" => {
                let exact = if f == "sin" { x.sin() } else { x.cos() };
                if x.abs() <= std::f64::consts::PI || !self.adversarial {
                    self.within(exact, 2.0f64.powi(-11))
                } else {
                    f32::NAN
                }
            }
            _ => panic!("unknown builtin {}", f),
        };
        self.finish(r)
    }

    fn binary(&mut self, f: &str, a: f32, b: f32) -> f32 {
        if a.is_nan() || b.is_nan() {
            return f32::NAN;
        }
        match f {
            "min" => a.min(b),
            "max" => a.max(b),
            // pow(x, y) is specified through exp2(y * log2(x)).
            "pow" if a <= 0.0 => f32::NAN,
            "pow" => {
                let v = (a as f64).powf(b as f64);
                let r = self.within(v, 1e-5 * v.abs());
                self.finish(r)
            }
            _ => panic!("unknown builtin {}", f),
        }
    }
}

fn each(a: Val, mut f: impl FnMut(f32) -> f32) -> Val {
    match a {
        Val::F(x) => Val::F(f(x)),
        Val::V([x, y]) => Val::V([f(x), f(y)]),
        Val::B(_) => panic!("numeric operand expected"),
    }
}

/// Componentwise map; mixed scalar and vector operands are allowed only for `mixed` operators.
fn zip(a: Val, b: Val, mixed: bool, mut f: impl FnMut(f32, f32) -> f32) -> Val {
    match (a, b) {
        (Val::F(x), Val::F(y)) => Val::F(f(x, y)),
        (Val::V(x), Val::V(y)) => Val::V([f(x[0], y[0]), f(x[1], y[1])]),
        (Val::F(x), Val::V(y)) if mixed => Val::V([f(x, y[0]), f(x, y[1])]),
        (Val::V(x), Val::F(y)) if mixed => Val::V([f(x[0], y), f(x[1], y)]),
        _ => panic!("type mismatch: {:?} and {:?}", a, b),
    }
}

impl Module {
    fn parse(src: &str) -> Self {
        Parser { toks: lex(src), pos: 0 }.module()
    }

    fn call(&self, dev: &mut Device, name: &str, args: &[Val]) -> Val {
        let f = self.functions.get(name).unwrap_or_else(|| panic!("undefined function {}", name));
        assert_eq!(f.params.len(), args.len(), "argument count of {}", name);
        let mut env: HashMap<&str, Val> = HashMap::new();
        for ((n, ty), v) in f.params.iter().zip(args) {
            assert_eq!(ty, v.ty(), "argument {} of {}", n, name);
            env.insert(n, *v);
        }
        for (n, ty, e) in &f.lets {
            let v = self.eval(dev, &env, e);
            assert!(ty.as_ref().is_none_or(|t| t == v.ty()), "type of {} in {}", n, name);
            env.insert(n, v);
        }
        let r = self.eval(dev, &env, &f.result);
        assert_eq!(f.ret, r.ty(), "return type of {}", name);
        r
    }

    fn eval(&self, dev: &mut Device, env: &HashMap<&str, Val>, e: &Ast) -> Val {
        match e {
            Ast::Num(v) => Val::F(*v),
            Ast::Name(n) => match (env.get(n.as_str()), self.consts.get(n)) {
                (Some(v), _) => *v,
                (None, Some(c)) => Val::F(*c),
                _ => panic!("undefined name {}", n),
            },
            Ast::Member(e, i) => match self.eval(dev, env, e) {
                Val::V(v) => Val::F(v[*i]),
                other => panic!("component of {:?}", other),
            },
            Ast::Neg(e) => {
                let v = self.eval(dev, env, e);
                each(v, |x| -x)
            }
            Ast::Bin(op, l, r) => {
                let (a, b) = (self.eval(dev, env, l), self.eval(dev, env, r));
                match (*op, a, b) {
                    ("&&", Val::B(a), Val::B(b)) => Val::B(a && b),
                    ("||", Val::B(a), Val::B(b)) => Val::B(a || b),
                    ("<=", Val::F(a), Val::F(b)) => Val::B(a <= b),
                    (">=", Val::F(a), Val::F(b)) => Val::B(a >= b),
                    ("==", Val::F(a), Val::F(b)) => Val::B(a == b),
                    ("<", Val::F(a), Val::F(b)) => Val::B(a < b),
                    (">", Val::F(a), Val::F(b)) => Val::B(a > b),
                    ("|", Val::F(a), Val::F(b)) => Val::F(f32::from_bits(a.to_bits() | b.to_bits())),
                    ("+" | "-" | "*" | "/", _, _) => zip(a, b, true, |x, y| dev.arith(op, x, y)),
                    _ => panic!("operator {} on {:?} and {:?}", op, a, b),
                }
            }
            Ast::Call(name, args) => {
                let v: Vec<Val> = args.iter().map(|a| self.eval(dev, env, a)).collect();
                match (name.as_str(), v.as_slice()) {
                    ("vec2<f32>", [Val::F(x), Val::F(y)]) => Val::V([*x, *y]),
                    ("bitcast<f32>" | "bitcast<u32>", [Val::F(x)]) => Val::F(*x),
                    ("select", [no, yes, Val::B(c)]) => {
                        assert_eq!(no.ty(), yes.ty());
                        if *c { *yes } else { *no }
                    }
                    ("min" | "max" | "pow", [a, b]) => zip(*a, *b, false, |x, y| dev.binary(name, x, y)),
                    ("clamp", [a, lo, hi]) => {
                        let t = zip(*a, *lo, false, |x, y| dev.binary("max", x, y));
                        zip(t, *hi, false, |x, y| dev.binary("min", x, y))
                    }
                    ("abs" | "floor" | "exp" | "log" | "sqrt" | "sin" | "cos", [a]) => each(*a, |x| dev.unary(name, x)),
                    _ => self.call(dev, name, &v),
                }
            }
        }
    }
}

fn scalar(tape: &Tape, inputs: &[f32]) -> f32 {
    let m = Module::parse(&tape.emit_wgsl("field"));
    let mut dev = Device { rng: SplitMix64::new(1), adversarial: false };
    let args: Vec<Val> = inputs.iter().map(|&v| Val::F(v)).collect();
    match m.call(&mut dev, "field", &args) {
        Val::F(v) => v,
        other => panic!("{:?}", other),
    }
}

#[test]
fn scalar_shader_agrees_with_the_tape() {
    let cases = [
        "x^2 + y^2 - 9", "x^3 - y", "x^7 * y^-3", "(x - y)^4", "x^0 + y^1", "x^y", "abs(x)^0.5 - y^2",
        "min(x, y) * max(x, -y)", "sin(x) * cos(y) + exp(0.3 * x)", "ln(x^2 + 1) - sqrt(y^2 + 2)",
        "x / (y - 0.3) + sq(x) - 0.000012345678 * y", "1e-9 * x * 1e9",
    ];
    for src in cases {
        let tape = Tape::compile(&parse_expr(src).unwrap(), &["x", "y"]);
        for x in [-3.25f32, -1.0, -0.4, 0.7, 2.0] {
            for y in [-2.0f32, -0.5, 1.0, 3.0] {
                let want = tape.eval_scalar(&[x as f64, y as f64]);
                let got = scalar(&tape, &[x, y]) as f64;
                if want.is_nan() {
                    assert!(got.is_nan(), "{} at ({}, {}): {} for an undefined value", src, x, y, got);
                } else {
                    assert!((got - want).abs() <= 2e-5 * want.abs().max(1.0), "{} at ({}, {}): {} vs {}", src, x, y, got, want);
                }
            }
        }
    }
    // Powers of zero, and a runtime exponent.
    let tape = Tape::compile(&parse_expr("x^y").unwrap(), &["x", "y"]);
    assert_eq!(scalar(&tape, &[0.0, 2.5]), 0.0);
    assert_eq!(scalar(&tape, &[0.0, 0.0]), 1.0);
    assert_eq!(scalar(&tape, &[-2.0, 3.0]), -8.0);
}

#[test]
fn parameter_names_cannot_collide() {
    let vars = ["r0", "fn", "target", "sin", "iv_add", "x"];
    let sum = vars.iter().fold(Expr::int(0), |acc, v| Expr::add(acc, Expr::unary(UnaryOp::Sin, Expr::var(*v))));
    let tape = Tape::compile(&sum, &vars);
    let v = [0.1f32, -0.2, 0.3, 0.4, 0.5, 0.6];
    let want = tape.eval_scalar(&v.map(f64::from));
    assert!((scalar(&tape, &v) as f64 - want).abs() < 1e-5);
    Module::parse(&tape.emit_wgsl_interval("field"));
}

fn interval(m: &Module, dev: &mut Device, boxx: &[[f32; 2]; 2]) -> [f32; 2] {
    match m.call(dev, "field", &[Val::V(boxx[0]), Val::V(boxx[1])]) {
        Val::V(v) => v,
        other => panic!("{:?}", other),
    }
}

/// The convention of the generated code: magnitudes near 1e38 mean "unbounded".
fn as_f64(iv: [f32; 2]) -> (f64, f64) {
    let lo = if iv[0] < -9e37 { f64::NEG_INFINITY } else { iv[0] as f64 };
    let hi = if iv[1] > 9e37 { f64::INFINITY } else { iv[1] as f64 };
    (lo, hi)
}

fn random_expr(rng: &mut SplitMix64, depth: u32) -> Expr {
    if depth == 0 || rng.next_f64() < 0.12 {
        return match rng.gen_range_i64(0, 6) {
            0..=2 => Expr::var("x"),
            3..=4 => Expr::var("y"),
            5 => Expr::num(rng.gen_range_i64(-90, 90) as f64 / 10.0),
            _ => Expr::num([1e-9, 1e39, -1e-50, 0.000012345678, 3e17, 123456789.0][rng.gen_range_i64(0, 5) as usize]),
        };
    }
    let a = random_expr(rng, depth - 1);
    match rng.gen_range_i64(0, 19) {
        0..=2 => Expr::add(a, random_expr(rng, depth - 1)),
        3..=4 => Expr::sub(a, random_expr(rng, depth - 1)),
        5..=7 => Expr::mul(a, random_expr(rng, depth - 1)),
        8 => Expr::sq(a),
        9 => Expr::pow(a, Expr::int(rng.gen_range_i64(-4, 9))),
        10 => Expr::binary(BinOp::Min, a, random_expr(rng, depth - 1)),
        11 => Expr::binary(BinOp::Max, a, random_expr(rng, depth - 1)),
        12 => Expr::div(a, random_expr(rng, depth - 1)),
        13 => Expr::unary(UnaryOp::Sin, a),
        14 => Expr::unary(UnaryOp::Cos, a),
        15 => Expr::unary(UnaryOp::Exp, a),
        16 => Expr::unary(UnaryOp::Ln, a),
        17 => Expr::unary(UnaryOp::Sqrt, a),
        18 => Expr::unary(UnaryOp::Abs, a),
        _ => Expr::pow(a, Expr::num([0.5, 1.7, -0.3][rng.gen_range_i64(0, 2) as usize])),
    }
}

#[test]
fn interval_shader_encloses_the_function_under_the_specified_accuracy() {
    let mut rng = SplitMix64::new(0x36F5);
    let mut dev = Device { rng: SplitMix64::new(0xDE7), adversarial: true };
    let n = if cfg!(debug_assertions) { 600 } else { 6000 };
    let (mut checked, mut bounded, mut pruned) = (0, 0, 0);
    for case in 0..n {
        let expr = random_expr(&mut rng, 1 + (case % 4) as u32);
        let tape = Tape::compile(&expr, &["x", "y"]);
        let m = Module::parse(&tape.emit_wgsl_interval("field"));
        let boxx = [0, 1].map(|_| {
            let c = (8.0 * rng.next_f64() - 4.0) as f32;
            let w = [0.0, 1e-6, 0.05, 1.0, 4.0][rng.gen_range_i64(0, 4) as usize] * rng.next_f64() as f32;
            [c, c + w]
        });
        let iv = interval(&m, &mut dev, &boxx);
        assert!(iv[0] <= iv[1], "{} gives {:?} on {:?}", expr, iv, boxx);
        let (lo, hi) = as_f64(iv);
        bounded += (lo.is_finite() && hi.is_finite()) as usize;
        pruned += (lo > 0.0 || hi < 0.0) as usize;
        for k in 0..4 {
            let p = boxx.map(|b| match k {
                0 => b[0] as f64,
                1 => b[1] as f64,
                _ => (b[0] as f64 + (b[1] as f64 - b[0] as f64) * rng.next_f64()).clamp(b[0] as f64, b[1] as f64),
            });
            let at = p.map(Ball::from_f64);
            if let Some(v) = eval_tape(&tape, &at) {
                checked += 1;
                assert!(v.meets(lo, hi), "{} on {:?}: [{:e}, {:e}] misses {:e} at {:?}", expr, boxx, lo, hi, v.lo.approx(), p);
            }
        }
    }
    println!("{} points on {} boxes; {} bounded results, {} exclude zero", checked, n, bounded, pruned);
    assert!(checked > 2 * n && bounded > n / 2 && pruned > n / 4);
}

#[test]
fn interval_shader_prunes_typed_powers() {
    let mut dev = Device { rng: SplitMix64::new(5), adversarial: true };
    for (src, sign) in [("(x^2 + y^2 - 9)^2", 1.0), ("x^2 + y^2 - 9", -1.0)] {
        let tape = Tape::compile(&parse_expr(src).unwrap(), &["x", "y"]);
        let m = Module::parse(&tape.emit_wgsl_interval("field"));
        let (lo, hi) = as_f64(interval(&m, &mut dev, &[[0.0, 1.0], [-1.0, 0.0]]));
        assert!(if sign > 0.0 { lo > 0.0 } else { hi < 0.0 }, "{}: [{}, {}]", src, lo, hi);
        let (lo, hi) = as_f64(interval(&m, &mut dev, &[[2.5, 3.5], [-0.5, 0.5]]));
        assert!(lo <= 0.0 && hi >= 0.0);
    }
}
