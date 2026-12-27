# ADR-001: Polyglot Language Split and Zero-Copy 16-Byte SSA Tape C-ABI

- **Status:** Accepted (Implemented in Genesis commit `716ab06`, verified in CI)
- **Date:** 2026-12-24
- **Axes:** `Abscissa` (Axis 1), `Ordinate` (Axis 2), `Applicate` (Axis 3), `Spissitude` (Axis 4), `Axioma` (Axis 5), `Implicate` (Axis 6)
- **Key Files:** `engines/abscissa/src/ffi_abi.rs`, `engines/applicate/include/cartesian/abi.hpp`, `engines/applicate/include/cartesian/tape_vm.hpp`, `engines/cartesian-cli/src/main.rs`

> Sections 1 to 4 record the decision as it was made on 2026-12-24. Section 5 states what was built. Where they differ, section 5 is correct.

---

## 1. Context

Project Cartesian unifies four computation domains that impose conflicting systems requirements:

1. **Symbolic algebra, E-graph saturation, AST parsing, and interval quadtree spatial subdivision** require algebraic data types, exhaustive pattern matching, memory safety without garbage-collection pauses, and ergonomic concurrency.
2. **Tight inner numerical loops** (symplectic Hamiltonians over $10^5$–$10^6$ steps, 2D/3D PDE stencils, unitary FFT split-step propagation, Schwarzschild geodesic RK4, and quantized transformer inference) demand predictable SIMD vectorization, zero heap allocation inside step loops, and flat contiguous memory layouts.
3. **Machine-checked formal verification** of algebraic rewrites, interval inclusion, dimensional homogeneity, and discrete physical invariants requires a small, audited dependent-type kernel (`Lean 4`).
4. **Neural symbolic-discovery training** benefits from PyTorch GPU/Colab experimentation (`bf16` AMP) while requiring no Python dependency in native workstation deployment.

A single-language implementation either sacrifices formal soundness (pure C++/Rust), inner-loop numerical control (pure Python/Lean), or memory safety and rapid symbolic prototyping (pure C++). Conversely, naive polyglot architectures pay severe serialization overhead (JSON, Protobuf, or IPC pipes) whenever symbolic expressions are evaluated inside numerical integrators.

---

## 2. Decision

We adopt a **6-Axis Polyglot Architecture** coupled by a **strictly verified zero-copy C-ABI** for Static Single Assignment (SSA) expression tapes:

| Layer | Language | Engines | Rationale |
| :--- | :---: | :--- | :--- |
| Symbolic & Visual Core | **Rust** | `Abscissa`, `Ordinate` | Safe ADTs for AST/E-Graph, zero-cost abstractions, ergonomic FFI & WGSL codegen |
| Bare-Metal Physics & Native AI RT | **C++23** | `Applicate`, `Spissitude`, `implicate-rt` | Contiguous `std::span` kernels, template specialization, SIMD auto-vectorization, zero-overhead C-ABI |
| Formal Proof Kernel | **Lean 4 (`v4.37.1`)** | `Axioma` | Dependent types, zero-`sorry` kernel reflection, standalone `axioma-check` binary |
| Training Research | **Python / PyTorch** | `Implicate` (`research-ai/`) | Colab GPU `bf16` training -> exported to `.ctsn` binary format for native C++23 runtime |

### Zero-Copy SSA Register Tape Contract

`Abscissa` compiles any symbolic AST (e.g., Euler–Lagrange equations of motion, Hamiltonians $T(p), V(q)$, implicit curves $F(x,y)$, or metric tensors $g_{\mu\nu}$) into a linear instruction stream shared bit-for-bit with C++23:

- **`CartesianOpCode` (`repr(u8)` / `uint8_t`)**: 17 deterministic opcodes (`LoadInput = 0` through `Square = 16`).
- **`CartesianInstr` (`#[repr(C)]`, strictly 16 bytes)**:
  ```c
  struct CartesianInstr {
      uint8_t  op;
      uint8_t  _pad0;
      uint16_t dst;
      uint16_t src_a;
      uint16_t src_b;
      uint32_t imm_idx;
      uint32_t _reserved;
  };
  ```
  Both sides enforce layout equivalence at compile time via Rust `const _: () = assert!(std::mem::size_of::<CartesianInstr>() == 16);` and C++23 `static_assert(sizeof(CartesianInstr) == 16)`.
- **`CartesianTapeView` (`#[repr(C)]`)**: Non-owning read-only pointer + length view (`instrs`, `num_instrs`, `consts`, `num_consts`, `num_regs`, `output_reg`).

Passing a `&CartesianTapeView` across `extern "C"` transmits a 40-byte stack descriptor. Inside C++23 `Applicate`, `tape_vm.hpp` evaluates both scalar (`double`) and forward dual-number (`Dual<double>` for exact gradients $\partial H/\partial q, \partial H/\partial p$) modes directly over Rust's contiguous slice with **zero heap allocation and zero serialization**.

---

## 3. Alternatives Considered

1. **Dynamic JIT (LLVM / Cranelift) for symbolic expressions:** High compilation latency (milliseconds per expression), massive binary footprint (>50 MB), and complex FFI debugging. A 16-byte register SSA bytecode tape compiles in microseconds, fits cleanly in L1 cache (4 instructions per 64-byte cache line), and evaluates at tens to hundreds of millions of ops/sec.
2. **Pure Rust (no C++23):** Viable, but separating `Applicate`/`Spissitude`/`implicate-rt` in C++23 allows direct linkage with standard scientific C++ ecosystems and demonstrates explicit cross-language ABI verification.
3. **Protobuf / Cap'n Proto / JSON IPC between Symbolic and Physics layers:** Unacceptable latency inside $10^5$-step symplectic loops and breaks zero-copy memory sharing.

---

## 4. Consequences

- **Positive:** Symbolic expressions edited or discovered at runtime execute inside C++23 integrators without recompiling C++; compile-time `static_assert` catches ABI drift immediately in CI; 4-instruction-per-cache-line alignment maximizes L1 cache utilization.
- **Negative / Risks:** Modifying `CartesianOpCode` or `CartesianInstr` requires synchronized updates in `ffi_abi.rs` and `abi.hpp`; unsafe FFI boundary requires careful lifetime management ensuring Rust `Tape` buffers outlive `CartesianTapeView` calls.
- **Mitigation:** All four languages are tested together on every commit in `.github/workflows/ci.yml` (`cpp23-physics`, `lean4-axioma`, `rust-polyglot`, `python-implicate`), including end-to-end `cartesian-cli` execution.

---

## 5. Status and consequences as built (2026-12-27)

The decision stands. The language split and the shared tape are in use. The layout in section 2 is the present one; it is described in [ARCHITECTURE.md, sections 3 and 4](../ARCHITECTURE.md#3-the-c-abi).

**Terminology.** The original text said that the registers of the tape are allocated. The phrase was removed from section 2, because this does not happen: instruction *i* writes register *i*, and no register is reused. The limit is 65,536 instructions, and larger expressions are refused with an error.

**Differences from the original text**

- **The layout is not enough.** Both interpreters were first written with different rules for undefined values and for derivatives at special points. The semantics are now part of the contract, written in `ffi_abi.rs`, and compared bit for bit by `engines/cartesian-cli/tests/parity.rs`. The agreement assumes the same mathematical library and no fused multiply-add.
- **Validation.** C++ checks every tape before use. A malformed tape gives NaN or an error status.
- **Use by Spissitude.** Metrics and implicit hypersurfaces can be given as tapes. The published Schwarzschild, Kerr and Hénon-Heiles results use right-hand sides written in C++.
- **Shaders.** Emitted WGSL cannot follow the NaN rules.
- **Speed.** Statements about compile time, cache use and rates in section 3 are expectations, not measurements. Measured rates are in the ledger entries `tape_vm.*` and hold for one machine. Interpreting a tape is slower than a hard-coded right-hand side.
- **Prior work.** Symbolic right-hand sides for a compiled integrator exist elsewhere, for example in heyoka (Biscani and Izzo 2021, doi:10.1093/mnras/stab1032), which generates machine code.
- **Continuous integration** now has nine jobs, on pushes and pull requests to `main`.
