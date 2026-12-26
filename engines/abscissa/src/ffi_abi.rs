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
//! * In a dual-number evaluator, a NaN operand of `Min` or `Max` makes the value and the
//!   derivative NaN.
//! * In a dual-number evaluator, an operand of `Sqrt` or `Pow` with derivative zero contributes
//!   derivative zero at 0 as well, where the slope of the function may be infinite. For example,
//!   the derivative of `p * sqrt(x)` with respect to `p` at `x = 0` is 0 and not `0 / 0`.
//!
//! In C++ the scalar rule reads
//! `(std::isnan(a) || std::isnan(b)) ? NaN : (a <= b ? a : b)`, and with `>=` for `Max`.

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
