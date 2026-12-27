//! Zero-copy C-ABI definitions shared bit-for-bit with C++23 (`engines/applicate/include/cartesian/abi.hpp`).
//!
//! # Semantics that every tape evaluator must share
//!
//! * Registers are 16-bit indices, so a tape uses at most [`MAX_TAPE_REGISTERS`] registers.
//! * `Min` and `Max` propagate NaN: if either operand is NaN, the result is NaN. This is the
//!   `minimum`/`maximum` rule of IEEE 754-2019, not that of C `fmin`, Rust `f64::min` or
//!   `std::min`, which return the other operand or depend on the operand order. It makes the value
//!   of a tape independent of operand order and lets min/max pruning preserve undefined points.
//! * If the operands of `Min` or `Max` compare equal, the left operand (`src_a`) is selected. This
//!   fixes the derivative reported by dual-number evaluators at a tie; it also means that
//!   `Min(-0.0, 0.0)` is `-0.0` and `Min(0.0, -0.0)` is `0.0`.
//! * `Pow` returns NaN if either operand is NaN, unlike C `pow`, for which `pow(NaN, 0)` and
//!   `pow(1, NaN)` are 1. Every instruction therefore propagates NaN, and a tape is undefined
//!   wherever one of its subterms is. Otherwise `Pow` is C `pow`; in particular `Pow(0, 0)` is 1.
//!
//! Emitted WGSL is the exception: the language does not guarantee NaN, so the value of a shader is
//! unspecified at an undefined point (see `Tape::try_emit_wgsl`).
//!
//! In C++ the scalar rule for `Min` reads
//! `(std::isnan(a) || std::isnan(b)) ? NaN : (a <= b ? a : b)`, and with `>=` for `Max`.
//!
//! # Derivatives
//!
//! Forward-mode evaluators compute the pairs below, where `da` and `db` are the tangents of the
//! operands and `v` is the value. Evaluating the formulas as written makes the Rust and C++
//! results equal bit for bit when both use the same `libm` and no fused operations.
//!
//! * `chain(partial, d)` is `partial * d`, and 0 if `d` is exactly 0. A subterm that does not
//!   depend on the seeded input thus contributes nothing even where the partial derivative is
//!   infinite: the derivative of `p * sqrt(x)` with respect to `p` at `x = 0` is 0, not `0 / 0`.
//! * `Mul`: `chain(b, da) + chain(a, db)`. `Div`: `(da - chain(v, db)) / b`, and 0 if both
//!   tangents are 0. The denominator is not squared, which would overflow or underflow early.
//! * `Sin`: `chain(cos a, da)`. `Cos`: `chain(-sin a, da)`. `Exp`: `chain(v, da)`. `Square`:
//!   `chain(2 a, da)`. `Abs`: `da` if `a >= 0`, else `-da`.
//! * `Ln`: `da / (a + 0.0)`. `Sqrt`: `da / (v + v + 0.0)`. Both are 0 if `da` is 0. Adding
//!   positive zero turns the operand `-0.0` into `0.0`: both functions are defined only to the
//!   right of 0, so their slope there is `+inf`.
//! * `Pow`: `b * pow(a, b - 1) * da`, omitted if `da` or `b` is 0, plus `v * ln(a) * db`, omitted
//!   if `db` is 0 or if `a` is 0 and `b` is positive. The derivative of `x^0` at 0 is 0.
//! * `Min` and `Max` return the tangent of the selected operand.
//! * If the value of the tape is NaN, its derivative is NaN.
//!
//! A tangent of 0 at a point where a function is not differentiable is a subgradient, not a
//! derivative: `sqrt(x^2 + y^2)` reports 0 at the origin.
//!
//! `engines/cartesian-cli/tests/parity.rs` compares both evaluators.

/// Number of registers addressable by the 16-bit register fields of [`CartesianInstr`].
pub const MAX_TAPE_REGISTERS: usize = 1 << 16;

/// Exact opcode values shared between Rust `Abscissa` and C++23 `Applicate`/`Spissitude`.
#[repr(u8)]
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CartesianOpCode {
    LoadInput = 0,
    LoadConst = 1,
    Add = 2,
    Sub = 3,
    Mul = 4,
    Div = 5,
    Pow = 6,
    Min = 7,
    Max = 8,
    Neg = 9,
    Sin = 10,
    Cos = 11,
    Exp = 12,
    Ln = 13,
    Sqrt = 14,
    Abs = 15,
    Square = 16,
}

/// Single SSA register-machine instruction (strictly 16 bytes, C-compatible).
#[repr(C)]
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct CartesianInstr {
    pub op: u8,
    pub _pad0: u8,
    pub dst: u16,
    pub src_a: u16,
    pub src_b: u16,
    pub imm_idx: u32,
    pub _reserved: u32,
}

const _: () = assert!(std::mem::size_of::<CartesianInstr>() == 16);

/// Non-owning read-only view of a compiled SSA Tape passed across FFI to C++23.
#[repr(C)]
#[derive(Debug, Clone, Copy)]
pub struct CartesianTapeView {
    pub instrs: *const CartesianInstr,
    pub num_instrs: usize,
    pub consts: *const f64,
    pub num_consts: usize,
    pub num_regs: u32,
    pub output_reg: u32,
}

/// Symplectic simulation result returned by C++23 `Applicate`.
#[repr(C)]
#[derive(Debug, Clone, Copy, Default)]
pub struct SymplecticSummary {
    pub final_q: f64,
    pub final_p: f64,
    pub initial_energy: f64,
    pub final_energy: f64,
    pub max_energy_drift: f64,
    pub steps_executed: u64,
}
