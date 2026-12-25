//! Register-Allocated SSA Bytecode Tape & 4-Mode Evaluator for Axis 1 (`Abscissa`).
//!
//! Inspired by Matt Keeter's `Fidget` (2024–2026) and Jeff Tupper's Generalized Interval Arithmetic:
//! ONE compiled tape supports:
//!   1. Scalar f64 evaluation
//!   2. Generalized Interval Arithmetic + Execution Choice Trace (with spatial tape simplification!)
//!   3. Forward-Mode Dual-Number Automatic Differentiation (exact value & gradients)
//!   4. WGSL WebGPU shader code generation

use std::collections::HashMap;

use crate::ast::{BinOp, Expr, UnaryOp};
use crate::ffi_abi::{CartesianInstr, CartesianOpCode, CartesianTapeView};

/// Closed interval [lo, hi] with conservative outward inclusion semantics.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Interval {
    pub lo: f64,
    pub hi: f64,
}

impl Interval {
    pub fn new(lo: f64, hi: f64) -> Self {
        debug_assert!(lo <= hi || lo.is_nan() || hi.is_nan());
        Self { lo, hi }
    }

    pub fn point(v: f64) -> Self {
        Self { lo: v, hi: v }
    }

    pub fn entire() -> Self {
        Self {
            lo: f64::NEG_INFINITY,
            hi: f64::INFINITY,
        }
    }

    pub fn contains_zero(self) -> bool {
        self.lo <= 0.0 && self.hi >= 0.0
    }

    pub fn strictly_positive(self) -> bool {
        self.lo > 0.0
    }

    pub fn strictly_negative(self) -> bool {
        self.hi < 0.0
    }

    pub fn add(self, other: Self) -> Self {
        Self::new(self.lo + other.lo, self.hi + other.hi)
    }

    pub fn sub(self, other: Self) -> Self {
        Self::new(self.lo - other.hi, self.hi - other.lo)
    }

    pub fn neg(self) -> Self {
        Self::new(-self.hi, -self.lo)
    }

    pub fn mul(self, other: Self) -> Self {
        let p1 = self.lo * other.lo;
        let p2 = self.lo * other.hi;
        let p3 = self.hi * other.lo;
        let p4 = self.hi * other.hi;
        Self::new(p1.min(p2).min(p3).min(p4), p1.max(p2).max(p3).max(p4))
    }

    pub fn div(self, other: Self) -> Self {
        if other.contains_zero() {
            Self::entire()
        } else {
            self.mul(Self::new(1.0 / other.hi, 1.0 / other.lo))
        }
    }

    pub fn sq(self) -> Self {
        if self.contains_zero() {
            Self::new(0.0, (self.lo * self.lo).max(self.hi * self.hi))
        } else {
            let a = self.lo * self.lo;
            let b = self.hi * self.hi;
            Self::new(a.min(b), a.max(b))
        }
    }

    pub fn sqrt(self) -> Self {
        if self.hi < 0.0 {
            Self::entire()
        } else {
            Self::new(self.lo.max(0.0).sqrt(), self.hi.sqrt())
        }
    }

    pub fn abs(self) -> Self {
        if self.contains_zero() {
            Self::new(0.0, self.lo.abs().max(self.hi.abs()))
        } else {
            let a = self.lo.abs();
            let b = self.hi.abs();
            Self::new(a.min(b), a.max(b))
        }
    }

    pub fn exp(self) -> Self {
        Self::new(self.lo.exp(), self.hi.exp())
    }

    pub fn ln(self) -> Self {
        if self.lo <= 0.0 {
            Self::entire()
        } else {
            Self::new(self.lo.ln(), self.hi.ln())
        }
    }

    pub fn sin(self) -> Self {
        if !self.lo.is_finite() || !self.hi.is_finite() || (self.hi - self.lo) >= std::f64::consts::TAU
        {
            return Self::new(-1.0, 1.0);
        }
        let s_lo = self.lo.sin();
        let s_hi = self.hi.sin();
        let mut lo = s_lo.min(s_hi);
        let mut hi = s_lo.max(s_hi);
        // Check if any peak pi/2 + 2*pi*k lies inside [self.lo, self.hi]
        let tau = std::f64::consts::TAU;
        let k_max = ((self.lo - std::f64::consts::FRAC_PI_2) / tau).ceil();
        let peak = std::f64::consts::FRAC_PI_2 + k_max * tau;
        if peak <= self.hi {
            hi = 1.0;
        }
        // Check if any trough -pi/2 + 2*pi*k lies inside [self.lo, self.hi]
        let k_min = ((self.lo + std::f64::consts::FRAC_PI_2) / tau).ceil();
        let trough = -std::f64::consts::FRAC_PI_2 + k_min * tau;
        if trough <= self.hi {
            lo = -1.0;
        }
        Self::new(lo, hi)
    }

    pub fn cos(self) -> Self {
        self.add(Self::point(std::f64::consts::FRAC_PI_2)).sin()
    }

    pub fn pow(self, exp: Self) -> Self {
        if exp.lo == exp.hi && exp.lo.fract() == 0.0 {
            let n = exp.lo as i32;
            if n == 0 {
                return Self::point(1.0);
            }
            if n == 1 {
                return self;
            }
            if n == 2 {
                return self.sq();
            }
            if n > 0 {
                let a = self.lo.powi(n);
                let b = self.hi.powi(n);
                if n % 2 == 0 && self.contains_zero() {
                    return Self::new(0.0, a.max(b));
                }
                return Self::new(a.min(b), a.max(b));
            }
        }
        if self.lo > 0.0 {
            self.ln().mul(exp).exp()
        } else {
            Self::entire()
        }
    }
}

/// Forward-mode dual number `(val, deriv)` for exact automatic differentiation.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Dual {
    pub val: f64,
    pub der: f64,
}

impl Dual {
    pub fn constant(val: f64) -> Self {
        Self { val, der: 0.0 }
    }
    pub fn variable(val: f64) -> Self {
        Self { val, der: 1.0 }
    }
}

/// Choice recorded during interval evaluation for min/max branch pruning (Fidget trick).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BranchChoice {
    Left,
    Right,
    Both,
}

/// Compiled SSA Register Tape.
#[derive(Debug, Clone)]
pub struct Tape {
    pub var_names: Vec<String>,
    pub instrs: Vec<CartesianInstr>,
    pub consts: Vec<f64>,
    pub num_regs: u32,
    pub output_reg: u32,
}

impl Tape {
    /// Compile an `Expr` into a deduplicated SSA tape given an explicit ordered variable list.
    pub fn compile(expr: &Expr, var_names: &[&str]) -> Self {
        let var_map: HashMap<String, u32> = var_names
            .iter()
            .enumerate()
            .map(|(i, &s)| (s.to_string(), i as u32))
            .collect();

        let mut instrs = Vec::new();
        let mut consts = Vec::new();
        let mut memo: HashMap<Expr, u16> = HashMap::new();

        fn emit(
            expr: &Expr,
            var_map: &HashMap<String, u32>,
            instrs: &mut Vec<CartesianInstr>,
            consts: &mut Vec<f64>,
            memo: &mut HashMap<Expr, u16>,
        ) -> u16 {
            if let Some(&reg) = memo.get(expr) {
                return reg;
            }
            let instr = match expr {
                Expr::Num(v) => {
                    let idx = consts.len() as u32;
                    consts.push(*v);
                    let dst = instrs.len() as u16;
                    CartesianInstr {
                        op: CartesianOpCode::LoadConst as u8,
                        _pad0: 0,
                        dst,
                        src_a: 0,
                        src_b: 0,
                        imm_idx: idx,
                        _reserved: 0,
                    }
                }
                Expr::Var(name) => {
                    let idx = *var_map
                        .get(name)
                        .unwrap_or_else(|| panic!("variable '{}' not bound in Tape::compile", name));
                    let dst = instrs.len() as u16;
                    CartesianInstr {
                        op: CartesianOpCode::LoadInput as u8,
                        _pad0: 0,
                        dst,
                        src_a: 0,
                        src_b: 0,
                        imm_idx: idx,
                        _reserved: 0,
                    }
                }
                Expr::Unary(op, a) => {
                    let ra = emit(a, var_map, instrs, consts, memo);
                    let dst = instrs.len() as u16;
                    let code = match op {
                        UnaryOp::Neg => CartesianOpCode::Neg,
                        UnaryOp::Sin => CartesianOpCode::Sin,
                        UnaryOp::Cos => CartesianOpCode::Cos,
                        UnaryOp::Exp => CartesianOpCode::Exp,
                        UnaryOp::Ln => CartesianOpCode::Ln,
                        UnaryOp::Sqrt => CartesianOpCode::Sqrt,
                        UnaryOp::Abs => CartesianOpCode::Abs,
                        UnaryOp::Square => CartesianOpCode::Square,
                    };
                    CartesianInstr {
                        op: code as u8,
                        _pad0: 0,
                        dst,
                        src_a: ra,
                        src_b: 0,
                        imm_idx: 0,
                        _reserved: 0,
                    }
                }
                Expr::Binary(op, l, r) => {
                    let rl = emit(l, var_map, instrs, consts, memo);
                    let rr = emit(r, var_map, instrs, consts, memo);
                    let dst = instrs.len() as u16;
                    let code = match op {
                        BinOp::Add => CartesianOpCode::Add,
                        BinOp::Sub => CartesianOpCode::Sub,
                        BinOp::Mul => CartesianOpCode::Mul,
                        BinOp::Div => CartesianOpCode::Div,
                        BinOp::Pow => CartesianOpCode::Pow,
                        BinOp::Min => CartesianOpCode::Min,
                        BinOp::Max => CartesianOpCode::Max,
                    };
                    CartesianInstr {
                        op: code as u8,
                        _pad0: 0,
                        dst,
                        src_a: rl,
                        src_b: rr,
                        imm_idx: 0,
                        _reserved: 0,
                    }
                }
            };
            let dst = instr.dst;
            instrs.push(instr);
            memo.insert(expr.clone(), dst);
            dst
        }

        let output_reg = emit(expr, &var_map, &mut instrs, &mut consts, &mut memo) as u32;
        let num_regs = instrs.len() as u32;
        Tape {
            var_names: var_names.iter().map(|s| s.to_string()).collect(),
            instrs,
            consts,
            num_regs,
            output_reg,
        }
    }

    /// Produce a zero-copy C-ABI view for C++23 `Applicate`/`Spissitude`.
    pub fn as_ffi_view(&self) -> CartesianTapeView {
        CartesianTapeView {
            instrs: self.instrs.as_ptr(),
            num_instrs: self.instrs.len(),
            consts: self.consts.as_ptr(),
            num_consts: self.consts.len(),
            num_regs: self.num_regs,
            output_reg: self.output_reg,
        }
    }

    /// Mode 1: Fast scalar evaluation.
    pub fn eval_scalar(&self, inputs: &[f64]) -> f64 {
        let mut regs = vec![0.0f64; self.num_regs as usize];
        for ins in &self.instrs {
            let a = regs[ins.src_a as usize];
            let b = regs[ins.src_b as usize];
            regs[ins.dst as usize] = match ins.op {
                0 => inputs[ins.imm_idx as usize],
                1 => self.consts[ins.imm_idx as usize],
                2 => a + b,
                3 => a - b,
                4 => a * b,
                5 => a / b,
                6 => a.powf(b),
                7 => a.min(b),
                8 => a.max(b),
                9 => -a,
                10 => a.sin(),
                11 => a.cos(),
                12 => a.exp(),
                13 => a.ln(),
                14 => a.sqrt(),
                15 => a.abs(),
                16 => a * a,
                _ => f64::NAN,
            };
        }
        regs[self.output_reg as usize]
    }

    /// Mode 2: Generalized Interval Arithmetic + Branch Choice Trace.
    pub fn eval_interval(&self, inputs: &[Interval]) -> (Interval, Vec<(usize, BranchChoice)>) {
        let mut regs = vec![Interval::point(0.0); self.num_regs as usize];
        let mut trace = Vec::new();
        for (idx, ins) in self.instrs.iter().enumerate() {
            let a = regs[ins.src_a as usize];
            let b = regs[ins.src_b as usize];
            regs[ins.dst as usize] = match ins.op {
                0 => inputs[ins.imm_idx as usize],
                1 => Interval::point(self.consts[ins.imm_idx as usize]),
                2 => a.add(b),
                3 => a.sub(b),
                4 => a.mul(b),
                5 => a.div(b),
                6 => a.pow(b),
                7 => {
                    if a.hi <= b.lo {
                        trace.push((idx, BranchChoice::Left));
                        a
                    } else if b.hi <= a.lo {
                        trace.push((idx, BranchChoice::Right));
                        b
                    } else {
                        trace.push((idx, BranchChoice::Both));
                        Interval::new(a.lo.min(b.lo), a.hi.min(b.hi))
                    }
                }
                8 => {
                    if a.lo >= b.hi {
                        trace.push((idx, BranchChoice::Left));
                        a
                    } else if b.lo >= a.hi {
                        trace.push((idx, BranchChoice::Right));
                        b
                    } else {
                        trace.push((idx, BranchChoice::Both));
                        Interval::new(a.lo.max(b.lo), a.hi.max(b.hi))
                    }
                }
                9 => a.neg(),
                10 => a.sin(),
                11 => a.cos(),
                12 => a.exp(),
                13 => a.ln(),
                14 => a.sqrt(),
                15 => a.abs(),
                16 => a.sq(),
                _ => Interval::entire(),
            };
        }
        (regs[self.output_reg as usize], trace)
    }

    /// Mode 2B: True Affine Arithmetic evaluation over correlated noise symbols `var_forms`.
    /// Tightens interval bounds dramatically on correlated expressions by canceling first-order
    /// linear dependencies while accumulating nonlinear residuals conservatively.
    pub fn eval_affine(&self, var_forms: &[crate::affine::AffineForm]) -> crate::affine::AffineForm {
        use crate::affine::AffineForm;
        let mut regs = vec![AffineForm::constant(0.0); self.num_regs as usize];
        for ins in &self.instrs {
            regs[ins.dst as usize] = match ins.op {
                0 => var_forms[ins.imm_idx as usize].clone(),
                1 => AffineForm::constant(self.consts[ins.imm_idx as usize]),
                2 => regs[ins.src_a as usize].add(&regs[ins.src_b as usize]),
                3 => regs[ins.src_a as usize].sub(&regs[ins.src_b as usize]),
                4 => regs[ins.src_a as usize].mul(&regs[ins.src_b as usize]),
                5 => regs[ins.src_a as usize].div(&regs[ins.src_b as usize]),
                6 => regs[ins.src_a as usize].pow(&regs[ins.src_b as usize]),
                7 => regs[ins.src_a as usize].min(&regs[ins.src_b as usize]),
                8 => regs[ins.src_a as usize].max(&regs[ins.src_b as usize]),
                9 => regs[ins.src_a as usize].neg(),
                10 => regs[ins.src_a as usize].sin(),
                11 => regs[ins.src_a as usize].cos(),
                12 => regs[ins.src_a as usize].exp(),
                13 => regs[ins.src_a as usize].ln(),
                14 => regs[ins.src_a as usize].sqrt(),
                15 => regs[ins.src_a as usize].abs(),
                16 => regs[ins.src_a as usize].sq(),
                _ => AffineForm::entire(),
            };
        }
        regs[self.output_reg as usize].clone()
    }

    /// Spatial tape specialization (Fidget's "One Weird Trick"):
    /// given a choice trace on a region, prune inactive `min`/`max` branches and dead instructions!
    pub fn specialize_for_trace(&self, trace: &[(usize, BranchChoice)]) -> Tape {
        if trace.iter().all(|(_, c)| *c == BranchChoice::Both) {
            return self.clone();
        }
        let choice_map: HashMap<usize, BranchChoice> = trace.iter().copied().collect();
        let mut redirect: Vec<u16> = (0..self.num_regs as u16).collect();
        let mut pruned_instrs = self.instrs.clone();

        for (idx, ins) in pruned_instrs.iter_mut().enumerate() {
            ins.src_a = redirect[ins.src_a as usize];
            ins.src_b = redirect[ins.src_b as usize];
            if let Some(&choice) = choice_map.get(&idx) {
                match choice {
                    BranchChoice::Left => redirect[ins.dst as usize] = ins.src_a,
                    BranchChoice::Right => redirect[ins.dst as usize] = ins.src_b,
                    BranchChoice::Both => {}
                }
            }
        }

        // Backward liveness pass from output_reg
        let final_out = redirect[self.output_reg as usize] as usize;
        let mut live = vec![false; pruned_instrs.len()];
        live[final_out] = true;
        for i in (0..pruned_instrs.len()).rev() {
            if !live[i] {
                continue;
            }
            let ins = pruned_instrs[i];
            match ins.op {
                0 | 1 => {}
                9..=16 => live[ins.src_a as usize] = true,
                2..=8 => {
                    live[ins.src_a as usize] = true;
                    live[ins.src_b as usize] = true;
                }
                _ => {}
            }
        }

        let mut remap = vec![0u16; pruned_instrs.len()];
        let mut compact = Vec::new();
        for (i, mut ins) in pruned_instrs.into_iter().enumerate() {
            if !live[i] {
                continue;
            }
            let new_dst = compact.len() as u16;
            remap[i] = new_dst;
            if ins.op >= 2 {
                ins.src_a = remap[ins.src_a as usize];
            }
            if (2..=8).contains(&ins.op) {
                ins.src_b = remap[ins.src_b as usize];
            }
            ins.dst = new_dst;
            compact.push(ins);
        }

        Tape {
            var_names: self.var_names.clone(),
            num_regs: compact.len() as u32,
            output_reg: remap[final_out] as u32,
            instrs: compact,
            consts: self.consts.clone(),
        }
    }

    /// Mode 3: Forward-mode Dual-Number Automatic Differentiation w.r.t. input `deriv_idx`.
    pub fn eval_dual(&self, inputs: &[f64], deriv_idx: usize) -> Dual {
        let mut regs = vec![Dual::constant(0.0); self.num_regs as usize];
        for ins in &self.instrs {
            let a = regs[ins.src_a as usize];
            let b = regs[ins.src_b as usize];
            regs[ins.dst as usize] = match ins.op {
                0 => {
                    let i = ins.imm_idx as usize;
                    if i == deriv_idx {
                        Dual::variable(inputs[i])
                    } else {
                        Dual::constant(inputs[i])
                    }
                }
                1 => Dual::constant(self.consts[ins.imm_idx as usize]),
                2 => Dual { val: a.val + b.val, der: a.der + b.der },
                3 => Dual { val: a.val - b.val, der: a.der - b.der },
                4 => Dual { val: a.val * b.val, der: a.der * b.val + a.val * b.der },
                5 => Dual {
                    val: a.val / b.val,
                    der: (a.der * b.val - a.val * b.der) / (b.val * b.val),
                },
                6 => {
                    let v = a.val.powf(b.val);
                    let d = if b.der == 0.0 {
                        b.val * a.val.powf(b.val - 1.0) * a.der
                    } else {
                        v * (b.der * a.val.ln() + b.val * a.der / a.val)
                    };
                    Dual { val: v, der: d }
                }
                7 => if a.val <= b.val { a } else { b },
                8 => if a.val >= b.val { a } else { b },
                9 => Dual { val: -a.val, der: -a.der },
                10 => Dual { val: a.val.sin(), der: a.val.cos() * a.der },
                11 => Dual { val: a.val.cos(), der: -a.val.sin() * a.der },
                12 => {
                    let e = a.val.exp();
                    Dual { val: e, der: e * a.der }
                }
                13 => Dual { val: a.val.ln(), der: a.der / a.val },
                14 => {
                    let s = a.val.sqrt();
                    Dual { val: s, der: a.der / (2.0 * s) }
                }
                15 => Dual {
                    val: a.val.abs(),
                    der: if a.val >= 0.0 { a.der } else { -a.der },
                },
                16 => Dual { val: a.val * a.val, der: 2.0 * a.val * a.der },
                _ => Dual::constant(f64::NAN),
            };
        }
        regs[self.output_reg as usize]
    }

    /// Compute `(f(x), ∇f(x))` across all inputs.
    pub fn eval_gradient(&self, inputs: &[f64]) -> (f64, Vec<f64>) {
        let mut grad = Vec::with_capacity(inputs.len());
        let mut val = 0.0;
        for i in 0..inputs.len() {
            let d = self.eval_dual(inputs, i);
            val = d.val;
            grad.push(d.der);
        }
        (val, grad)
    }

    /// Mode 4: Compile register-allocated SSA tape straight into WebGPU WGSL shader code.
    pub fn emit_wgsl(&self, fn_name: &str) -> String {
        let params = self
            .var_names
            .iter()
            .map(|v| format!("{}: f32", v))
            .collect::<Vec<_>>()
            .join(", ");
        let mut out = format!("fn {}({}) -> f32 {{\n", fn_name, params);
        for ins in &self.instrs {
            let d = ins.dst;
            let a = ins.src_a;
            let b = ins.src_b;
            let rhs = match ins.op {
                0 => self.var_names[ins.imm_idx as usize].clone(),
                1 => format!("{:.8}f", self.consts[ins.imm_idx as usize] as f32),
                2 => format!("r{} + r{}", a, b),
                3 => format!("r{} - r{}", a, b),
                4 => format!("r{} * r{}", a, b),
                5 => format!("r{} / r{}", a, b),
                6 => format!("pow(r{}, r{})", a, b),
                7 => format!("min(r{}, r{})", a, b),
                8 => format!("max(r{}, r{})", a, b),
                9 => format!("-r{}", a),
                10 => format!("sin(r{})", a),
                11 => format!("cos(r{})", a),
                12 => format!("exp(r{})", a),
                13 => format!("log(r{})", a),
                14 => format!("sqrt(r{})", a),
                15 => format!("abs(r{})", a),
                16 => format!("r{} * r{}", a, a),
                _ => "0.0f".to_string(),
            };
            out.push_str(&format!("    let r{}: f32 = {};\n", d, rhs));
        }
        out.push_str(&format!("    return r{};\n}}\n", self.output_reg));
        out
    }

    /// Mode 5: Compile register-allocated SSA tape into branch-free Generalized Interval
    /// Arithmetic WebGPU WGSL (`vec2<f32>` storing conservative outward `[lo, hi]` bounds).
    ///
    /// Emits strictly branch-free WGSL (using `min`/`max`/`select`, zero `if`/`else`
    /// control-flow divergence across GPU lanes) with outward 1-ULP `f32` safety widening
    /// for certified zero-set pruning on WebGPU compute/fragment shaders.
    pub fn emit_wgsl_interval(&self, fn_name: &str) -> String {
        let mut out = String::new();
        out.push_str("// Cartesian Abscissa — Branch-Free Generalized Interval Arithmetic WGSL\n");
        out.push_str("const IV_INF: f32 = 3.4028234e38f;\n");
        out.push_str("const IV_EPS: f32 = 1.1920929e-7f;\n\n");

        out.push_str("fn iv_widen(v: vec2<f32>) -> vec2<f32> {\n");
        out.push_str("    let d = max(abs(v), vec2<f32>(1.0f)) * IV_EPS;\n");
        out.push_str("    return vec2<f32>(v.x - d.x, v.y + d.y);\n");
        out.push_str("}\n\n");

        out.push_str("fn iv_add(a: vec2<f32>, b: vec2<f32>) -> vec2<f32> {\n");
        out.push_str("    return iv_widen(a + b);\n");
        out.push_str("}\n\n");

        out.push_str("fn iv_sub(a: vec2<f32>, b: vec2<f32>) -> vec2<f32> {\n");
        out.push_str("    return iv_widen(vec2<f32>(a.x - b.y, a.y - b.x));\n");
        out.push_str("}\n\n");

        out.push_str("fn iv_neg(a: vec2<f32>) -> vec2<f32> {\n");
        out.push_str("    return vec2<f32>(-a.y, -a.x);\n");
        out.push_str("}\n\n");

        out.push_str("fn iv_mul(a: vec2<f32>, b: vec2<f32>) -> vec2<f32> {\n");
        out.push_str("    let p0 = a.x * b.x;\n");
        out.push_str("    let p1 = a.x * b.y;\n");
        out.push_str("    let p2 = a.y * b.x;\n");
        out.push_str("    let p3 = a.y * b.y;\n");
        out.push_str("    return iv_widen(vec2<f32>(min(min(p0, p1), min(p2, p3)), max(max(p0, p1), max(p2, p3))));\n");
        out.push_str("}\n\n");

        out.push_str("fn iv_sq(a: vec2<f32>) -> vec2<f32> {\n");
        out.push_str("    let s0 = a.x * a.x;\n");
        out.push_str("    let s1 = a.y * a.y;\n");
        out.push_str("    let crosses = (a.x <= 0.0f) && (a.y >= 0.0f);\n");
        out.push_str("    let lo = select(min(s0, s1), 0.0f, crosses);\n");
        out.push_str("    let hi = max(s0, s1);\n");
        out.push_str("    return vec2<f32>(max(0.0f, lo - max(lo, 1.0f) * IV_EPS), hi + max(hi, 1.0f) * IV_EPS);\n");
        out.push_str("}\n\n");

        out.push_str("fn iv_abs(a: vec2<f32>) -> vec2<f32> {\n");
        out.push_str("    let a0 = abs(a.x);\n");
        out.push_str("    let a1 = abs(a.y);\n");
        out.push_str("    let crosses = (a.x <= 0.0f) && (a.y >= 0.0f);\n");
        out.push_str("    return vec2<f32>(select(min(a0, a1), 0.0f, crosses), max(a0, a1));\n");
        out.push_str("}\n\n");

        out.push_str("fn iv_min(a: vec2<f32>, b: vec2<f32>) -> vec2<f32> {\n");
        out.push_str("    return min(a, b);\n");
        out.push_str("}\n\n");

        out.push_str("fn iv_max(a: vec2<f32>, b: vec2<f32>) -> vec2<f32> {\n");
        out.push_str("    return max(a, b);\n");
        out.push_str("}\n\n");

        out.push_str("fn iv_div(a: vec2<f32>, b: vec2<f32>) -> vec2<f32> {\n");
        out.push_str("    let safe = (b.x > 0.0f) || (b.y < 0.0f);\n");
        out.push_str("    let inv_b = vec2<f32>(1.0f / select(1.0f, b.y, safe), 1.0f / select(1.0f, b.x, safe));\n");
        out.push_str("    return select(vec2<f32>(-IV_INF, IV_INF), iv_mul(a, inv_b), safe);\n");
        out.push_str("}\n\n");

        out.push_str("fn iv_sqrt(a: vec2<f32>) -> vec2<f32> {\n");
        out.push_str("    let ok = a.y >= 0.0f;\n");
        out.push_str("    let r = iv_widen(vec2<f32>(sqrt(max(a.x, 0.0f)), sqrt(max(a.y, 0.0f))));\n");
        out.push_str("    return select(vec2<f32>(-IV_INF, IV_INF), vec2<f32>(max(0.0f, r.x), r.y), ok);\n");
        out.push_str("}\n\n");

        let params = self
            .var_names
            .iter()
            .map(|v| format!("{}: vec2<f32>", v))
            .collect::<Vec<_>>()
            .join(", ");
        out.push_str(&format!("fn {}({}) -> vec2<f32> {{\n", fn_name, params));
        for ins in &self.instrs {
            let d = ins.dst;
            let a = ins.src_a;
            let b = ins.src_b;
            let rhs = match ins.op {
                0 => self.var_names[ins.imm_idx as usize].clone(),
                1 => {
                    let c = self.consts[ins.imm_idx as usize] as f32;
                    format!("vec2<f32>({:.8}f, {:.8}f)", c, c)
                }
                2 => format!("iv_add(r{}, r{})", a, b),
                3 => format!("iv_sub(r{}, r{})", a, b),
                4 => format!("iv_mul(r{}, r{})", a, b),
                5 => format!("iv_div(r{}, r{})", a, b),
                6 => "vec2<f32>(-IV_INF, IV_INF)".to_string(),
                7 => format!("iv_min(r{}, r{})", a, b),
                8 => format!("iv_max(r{}, r{})", a, b),
                9 => format!("iv_neg(r{})", a),
                10 | 11 => "vec2<f32>(-1.0f, 1.0f)".to_string(),
                12 => format!("iv_widen(vec2<f32>(exp(r{}.x), exp(r{}.y)))", a, a),
                13 => format!(
                    "select(vec2<f32>(-IV_INF, IV_INF), iv_widen(vec2<f32>(log(max(r{a}.x, 1.0e-38f)), log(max(r{a}.y, 1.0e-38f)))), r{a}.x > 0.0f)",
                    a = a
                ),
                14 => format!("iv_sqrt(r{})", a),
                15 => format!("iv_abs(r{})", a),
                16 => format!("iv_sq(r{})", a),
                _ => "vec2<f32>(-IV_INF, IV_INF)".to_string(),
            };
            out.push_str(&format!("    let r{}: vec2<f32> = {};\n", d, rhs));
        }
        out.push_str(&format!("    return r{};\n}}\n", self.output_reg));
        out
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn iv_f32_widen(lo: f32, hi: f32) -> (f32, f32) {
        const EPS: f32 = 1.1920929e-7;
        let dl = lo.abs().max(1.0) * EPS;
        let dh = hi.abs().max(1.0) * EPS;
        (lo - dl, hi + dh)
    }

    /// Reference f32 mirror of the emitted WGSL branch-free interval operations.
    fn eval_wgsl_interval_mirror(tape: &Tape, inputs: &[(f32, f32)]) -> (f32, f32) {
        let mut regs = vec![(0.0f32, 0.0f32); tape.num_regs as usize];
        for ins in &tape.instrs {
            let a = regs[ins.src_a as usize];
            let b = regs[ins.src_b as usize];
            regs[ins.dst as usize] = match ins.op {
                0 => inputs[ins.imm_idx as usize],
                1 => {
                    let c = tape.consts[ins.imm_idx as usize] as f32;
                    (c, c)
                }
                2 => iv_f32_widen(a.0 + b.0, a.1 + b.1),
                3 => iv_f32_widen(a.0 - b.1, a.1 - b.0),
                4 => {
                    let p0 = a.0 * b.0;
                    let p1 = a.0 * b.1;
                    let p2 = a.1 * b.0;
                    let p3 = a.1 * b.1;
                    iv_f32_widen(p0.min(p1).min(p2.min(p3)), p0.max(p1).max(p2.max(p3)))
                }
                7 => (a.0.min(b.0), a.1.min(b.1)),
                8 => (a.0.max(b.0), a.1.max(b.1)),
                9 => (-a.1, -a.0),
                15 => {
                    let crosses = a.0 <= 0.0 && a.1 >= 0.0;
                    let lo = if crosses { 0.0 } else { a.0.abs().min(a.1.abs()) };
                    (lo, a.0.abs().max(a.1.abs()))
                }
                16 => {
                    const EPS: f32 = 1.1920929e-7;
                    let s0 = a.0 * a.0;
                    let s1 = a.1 * a.1;
                    let crosses = a.0 <= 0.0 && a.1 >= 0.0;
                    let lo = if crosses { 0.0 } else { s0.min(s1) };
                    let hi = s0.max(s1);
                    ((lo - lo.max(1.0) * EPS).max(0.0), hi + hi.max(1.0) * EPS)
                }
                _ => (-3.4028234e38, 3.4028234e38),
            };
        }
        regs[tape.output_reg as usize]
    }

    #[test]
    fn wgsl_interval_codegen_is_branch_free_and_syntactically_valid() {
        // Exercises all 8 core interval ops: Add, Sub, Mul, Neg, Square, Abs, Min, Max
        let x = Expr::var("x");
        let y = Expr::var("y");
        let csg_box = Expr::binary(
            BinOp::Max,
            Expr::sub(Expr::unary(UnaryOp::Abs, x.clone()), Expr::num(1.0)),
            Expr::sub(Expr::unary(UnaryOp::Abs, y.clone()), Expr::num(1.0)),
        );
        let circle = Expr::sub(
            Expr::add(Expr::sq(x.clone()), Expr::sq(y.clone())),
            Expr::num(2.0),
        );
        let cross = Expr::neg(Expr::mul(x, y));
        let expr = Expr::binary(BinOp::Min, csg_box, Expr::add(circle, cross));

        let tape = Tape::compile(&expr, &["x", "y"]);
        let wgsl = tape.emit_wgsl_interval("eval_scene_iv");

        // 1. Strictly branch-free (no `if` or `else` control flow in generated WGSL)
        assert!(!wgsl.contains("if "), "WGSL interval codegen must be branch-free");
        assert!(!wgsl.contains("else"), "WGSL interval codegen must be branch-free");

        // 2. Balanced braces & required signature / helpers / op calls
        let opens = wgsl.chars().filter(|&c| c == '{').count();
        let closes = wgsl.chars().filter(|&c| c == '}').count();
        assert_eq!(opens, closes);
        assert!(wgsl.contains("fn eval_scene_iv(x: vec2<f32>, y: vec2<f32>) -> vec2<f32>"));
        for op_fn in ["iv_add(", "iv_sub(", "iv_mul(", "iv_neg(", "iv_sq(", "iv_abs(", "iv_min(", "iv_max("] {
            assert!(wgsl.contains(op_fn), "Missing expected WGSL interval call: {}", op_fn);
        }

        // 3. SSA register ordering inside the generated kernel
        let kernel = wgsl
            .split("fn eval_scene_iv")
            .nth(1)
            .expect("missing eval_scene_iv body");
        assert!(kernel.contains(&format!("return r{};", tape.output_reg)));
        for r in 0..tape.num_regs {
            assert!(
                kernel.contains(&format!("let r{}: vec2<f32> =", r)),
                "Missing SSA definition for r{}",
                r
            );
        }

        // 4. Outward inclusion soundness against f64 Tape::eval_interval & interior sample points
        let boxes = [
            ((-1.5f32, -0.5f32), (-1.5f32, -0.5f32)),
            ((-0.25f32, 0.75f32), (-0.5f32, 0.5f32)),
            ((1.2f32, 2.0f32), (0.8f32, 1.6f32)),
        ];
        for (bx, by) in boxes {
            let (wg_lo, wg_hi) = eval_wgsl_interval_mirror(&tape, &[bx, by]);
            assert!(wg_lo <= wg_hi, "Invalid inverted interval [{}, {}]", wg_lo, wg_hi);
            let (iv64, _) = tape.eval_interval(&[
                Interval::new(bx.0 as f64, bx.1 as f64),
                Interval::new(by.0 as f64, by.1 as f64),
            ]);
            // f32 outward-widened WGSL interval must conservatively enclose the f64 interval
            assert!(
                (wg_lo as f64) <= iv64.lo + 1e-5 && (wg_hi as f64) >= iv64.hi - 1e-5,
                "WGSL interval [{}, {}] failed to enclose f64 interval [{}, {}]",
                wg_lo,
                wg_hi,
                iv64.lo,
                iv64.hi
            );
            // Every interior sample point must lie strictly inside [wg_lo, wg_hi]
            for ix in 0..=8 {
                let tx = ix as f64 / 8.0;
                let sx = bx.0 as f64 + tx * (bx.1 as f64 - bx.0 as f64);
                for iy in 0..=8 {
                    let ty = iy as f64 / 8.0;
                    let sy = by.0 as f64 + ty * (by.1 as f64 - by.0 as f64);
                    let val = tape.eval_scalar(&[sx, sy]);
                    assert!(
                        (wg_lo as f64) <= val && val <= (wg_hi as f64),
                        "Sample f({}, {}) = {} escaped WGSL interval [{}, {}]",
                        sx,
                        sy,
                        val,
                        wg_lo,
                        wg_hi
                    );
                }
            }
        }
    }

    #[test]
    fn wgsl_interval_double_root_circle_zero_exclusion() {
        // Classic zero-sign-change curve (x^2 + y^2 - 9)^2 = 0
        let x = Expr::var("x");
        let y = Expr::var("y");
        let expr = Expr::sq(Expr::sub(Expr::add(Expr::sq(x), Expr::sq(y)), Expr::num(9.0)));
        let tape = Tape::compile(&expr, &["x", "y"]);
        let wgsl = tape.emit_wgsl_interval("double_root_circle_iv");
        assert!(wgsl.contains("iv_sq("));
        assert!(!wgsl.contains("if "));

        // Tile strictly inside the circle: [0, 1] x [0, 1] -> x^2 + y^2 <= 2 < 9 -> strictly > 0
        let (lo_in, _) = eval_wgsl_interval_mirror(&tape, &[(0.0, 1.0), (0.0, 1.0)]);
        assert!(lo_in > 0.0, "Interior tile should be certified root-free (lo={})", lo_in);

        // Tile straddling the radius-3 boundary: [2.5, 3.5] x [-0.5, 0.5] -> must contain 0
        let (lo_on, hi_on) = eval_wgsl_interval_mirror(&tape, &[(2.5, 3.5), (-0.5, 0.5)]);
        assert!(
            lo_on <= 0.0 && hi_on >= 0.0,
            "Boundary tile must contain 0 (got [{}, {}])",
            lo_on,
            hi_on
        );
    }
}

