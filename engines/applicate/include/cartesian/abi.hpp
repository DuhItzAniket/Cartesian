#pragma once

#include <cstddef>
#include <cstdint>

extern "C" {

enum CartesianOpCode : uint8_t {
    OP_LOAD_INPUT = 0,
    OP_LOAD_CONST = 1,
    OP_ADD = 2,
    OP_SUB = 3,
    OP_MUL = 4,
    OP_DIV = 5,
    OP_POW = 6,
    OP_MIN = 7,
    OP_MAX = 8,
    OP_NEG = 9,
    OP_SIN = 10,
    OP_COS = 11,
    OP_EXP = 12,
    OP_LN = 13,
    OP_SQRT = 14,
    OP_ABS = 15,
    OP_SQUARE = 16,
};

struct CartesianInstr {
    uint8_t op;
    uint8_t _pad0;
    uint16_t dst;
    uint16_t src_a;
    uint16_t src_b;
    uint32_t imm_idx;
    uint32_t _reserved;
};

static_assert(sizeof(CartesianInstr) == 16, "CartesianInstr ABI mismatch with Rust Abscissa");

struct CartesianTapeView {
    const CartesianInstr* instrs;
    size_t num_instrs;
    const double* consts;
    size_t num_consts;
    uint32_t num_regs;
    uint32_t output_reg;
};

struct SymplecticSummary {
    double final_q;
    double final_p;
    double initial_energy;
    double final_energy;
    double max_energy_drift;
    uint64_t steps_executed;
};

struct CartesianVec4 {
    double x;
    double y;
    double z;
    double w; // Spissitude (4th spatial axis) or ct (time axis)
};

// Applicate C-API entrypoints (called zero-copy from Rust or Python ctypes)
double cartesian_applicate_eval_scalar(const CartesianTapeView* tape, const double* inputs, size_t num_inputs);
void cartesian_applicate_eval_dual(
    const CartesianTapeView* tape,
    const double* inputs,
    size_t num_inputs,
    size_t deriv_idx,
    double* out_val,
    double* out_der);

SymplecticSummary cartesian_applicate_yoshida4(
    const CartesianTapeView* kinetic_p_tape,
    const CartesianTapeView* potential_q_tape,
    double q0,
    double p0,
    double dt,
    uint64_t steps);

// Spissitude C-API entrypoints
CartesianVec4 cartesian_spissitude_rotate_so4(CartesianVec4 v, double angle_xy, double angle_xw, double angle_zw);
CartesianVec4 cartesian_spissitude_lorentz_boost_x(CartesianVec4 spacetime_ct_xyz, double beta);
double cartesian_spissitude_minkowski_interval_sq(CartesianVec4 spacetime_ct_xyz);

} // extern "C"
