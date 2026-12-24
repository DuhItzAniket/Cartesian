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
}
