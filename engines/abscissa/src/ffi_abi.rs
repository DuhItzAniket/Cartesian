//! Zero-copy C-ABI definitions shared bit-for-bit with C++23 (`engines/applicate/include/cartesian/abi.hpp`).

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
