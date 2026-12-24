# Cartesian Polyglot Architecture & FFI Contracts

## 1. Zero-Copy Rust <-> C++23 ABI Contract

Both `engines/abscissa/src/ffi_abi.rs` (Rust) and `engines/applicate/include/cartesian/abi.hpp` (C++23) share a strictly verified C-ABI layout for the compiled **SSA Register Tape**:

- `CartesianOpCode : u8` — Exact opcode enum (`LoadInput`, `LoadConst`, `Add`, `Sub`, `Mul`, `Div`, `Pow`, `Neg`, `Sin`, `Cos`, `Exp`, `Ln`, `Sqrt`, `Abs`, `Square`, `Min`, `Max`).
- `CartesianInstr` (`#[repr(C)]`, 16 bytes) — `{ op: u8, dst: u16, src_a: u16, src_b: u16, _pad: u8, imm_idx: u32, _reserved: u32 }` (or compact 8-byte aligned layout verified with `static_assert` on C++ side and `const _: () = assert!(...)` on Rust side!).
- `CartesianTapeView` — Non-owning pointer + length view (`instrs`, `num_instrs`, `consts`, `num_consts`, `num_regs`, `output_reg`).

This lets `Abscissa` compile symbolic Hamiltonians $\mathcal{H}(q, p)$, forces $-\nabla V(q)$, or metric components $g_{\mu\nu}$ once in Rust, then stream them directly into `Applicate` (C++23 Symplectic Integrators) and `Spissitude` (4D Geodesic Integrators) with **zero heap allocation and zero serialization overhead**.

## 2. Rust <-> Lean 4 Proof-Carrying Rewrite Contract

1. `Abscissa`'s E-Graph (`engines/abscissa/src/egraph.rs`) performs equality saturation over a rule table whose exact rule IDs map 1-to-1 to formally proven theorems in `engines/axioma/Axioma/RewriteRules.lean`.
2. When `Abscissa` extracts a simplified expression $e_{\text{opt}}$ from $e_{\text{orig}}$, it emits a **Rewrite Certificate** (sequence of `(rule_id, path, lhs, rhs)` steps).
3. `Axioma` (`axioma-check`, built with Lean 4) parses the certificate and replays every single step against its machine-checked soundness lemmas (compiled with zero `sorry`s), returning verified proof status.
