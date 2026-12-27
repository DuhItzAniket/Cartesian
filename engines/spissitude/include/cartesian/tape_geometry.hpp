#pragma once

#include "cartesian/mesh_export.hpp"
#include "cartesian/rotor4d.hpp"
#include "cartesian/spacetime_metric.hpp"
#include "cartesian/tape_vm.hpp"

#include <array>
#include <cmath>
#include <cstdint>
#include <limits>
#include <span>
#include <stdexcept>
#include <vector>

namespace cartesian::spissitude {

// Evaluation of symbolic SSA tapes (`CartesianTapeView`, the format compiled by Abscissa) in
// four dimensions: implicit hypersurfaces F(x, y, z, w) = 0 and spacetime metrics g_{mu nu}(x).
// Tapes are executed by Applicate's interpreter in tape_vm.hpp; nothing is duplicated here.

/// Throws if the tape refers to registers, constants or inputs that do not exist, or if it uses
/// an unknown opcode. The interpreter itself does not check these.
inline void validate_tape(const CartesianTapeView& tape, size_t num_inputs) {
    if (tape.instrs == nullptr || tape.num_instrs == 0 || tape.num_regs == 0 ||
        tape.num_regs > size_t{std::numeric_limits<uint16_t>::max()} + 1 || tape.output_reg >= tape.num_regs ||
        (tape.num_consts > 0 && tape.consts == nullptr)) {
        throw std::invalid_argument("Malformed tape: empty, or output register out of range");
    }
    for (size_t i = 0; i < tape.num_instrs; ++i) {
        const CartesianInstr& ins = tape.instrs[i];
        const bool bad = ins.op > OP_SQUARE || ins.dst >= tape.num_regs || ins.src_a >= tape.num_regs ||
                         ins.src_b >= tape.num_regs ||
                         (ins.op == OP_LOAD_INPUT && ins.imm_idx >= num_inputs) ||
                         (ins.op == OP_LOAD_CONST && ins.imm_idx >= tape.num_consts);
        if (bad) {
            throw std::invalid_argument("Malformed tape: instruction operand out of range");
        }
    }
}

/// A tape that owns its instructions and constants.
struct OwnedTape {
    std::vector<CartesianInstr> instrs;
    std::vector<double> consts;
    uint32_t num_regs = 0;
    uint32_t output_reg = 0;

    [[nodiscard]] CartesianTapeView view() const noexcept {
        return CartesianTapeView{instrs.data(), instrs.size(), consts.data(), consts.size(), num_regs, output_reg};
    }
};

/// Restrict a tape F(x, y, z, w) to the hyperplane w = w0 of a frame rotated by `rotor`.
///
/// Returns the three-input tape G(X, Y, Z) = F(rotor^{-1} (X, Y, Z, w0)): slicing the
/// hypersurface rotated by `rotor` at w = w0. The rotated inputs are computed by a tape
/// prologue, so G can be used wherever a 3D tape is accepted and its derivatives follow from the
/// interpreter's forward mode.
[[nodiscard]] inline OwnedTape restrict_tape_to_hyperplane(
    const CartesianTapeView& f,
    double w0,
    const Rotor4& rotor = {}) {
    validate_tape(f, 4);
    if (!std::isfinite(w0)) {
        throw std::invalid_argument("restrict_tape_to_hyperplane requires finite w0");
    }
    // Extra registers: 3 inputs, 4 rotated inputs, 2 scratch, 1 zero.
    if (f.num_regs + size_t{10} > size_t{std::numeric_limits<uint16_t>::max()} + 1) {
        throw std::invalid_argument("Tape uses too many registers");
    }
    OwnedTape g;
    g.consts.assign(f.consts, f.consts + f.num_consts);
    g.output_reg = f.output_reg;
    g.num_regs = f.num_regs + 10;
    const auto reg = [&](uint32_t i) { return static_cast<uint16_t>(f.num_regs + i); };
    const auto emit = [&](CartesianOpCode op, uint16_t dst, uint16_t a, uint16_t b, uint32_t imm) {
        g.instrs.push_back(CartesianInstr{static_cast<uint8_t>(op), 0, dst, a, b, imm, 0});
    };
    const auto load_const = [&](uint16_t dst, double value) {
        emit(OP_LOAD_CONST, dst, 0, 0, static_cast<uint32_t>(g.consts.size()));
        g.consts.push_back(value);
    };
    const uint16_t scratch = reg(7);
    const uint16_t product = reg(8);
    const uint16_t zero = reg(9);
    for (uint32_t i = 0; i < 3; ++i) emit(OP_LOAD_INPUT, reg(i), 0, 0, i);
    load_const(zero, 0.0);
    const auto m = rotor.inverse().matrix(); // rows give the original coordinates
    for (uint32_t row = 0; row < 4; ++row) {
        const uint16_t out = reg(3 + row);
        load_const(out, m[row][3] * w0);
        for (uint32_t c = 0; c < 3; ++c) {
            if (m[row][c] == 0.0) continue;
            load_const(scratch, m[row][c]);
            emit(OP_MUL, product, scratch, reg(c), 0);
            emit(OP_ADD, out, out, product, 0);
        }
    }
    for (size_t i = 0; i < f.num_instrs; ++i) {
        CartesianInstr ins = f.instrs[i];
        if (ins.op == OP_LOAD_INPUT) {
            // A plain register copy: zero is never written again.
            ins = CartesianInstr{OP_ADD, 0, ins.dst, reg(3 + ins.imm_idx), zero, 0, 0};
        }
        g.instrs.push_back(ins);
    }
    return g;
}

/// Triangulate the slice w = w0 of the implicit hypersurface F(x, y, z, w) = cfg.isovalue, rotated
/// by `rotor`, with Applicate's marching tetrahedra. The mesh is closed when the surface stays
/// inside the box and no vertex of the sampling grid lies on it; its accuracy is that of the
/// grid, and components smaller than a grid cell can be missed.
[[nodiscard]] inline applicate::ImplicitMesh3D slice_implicit_hypersurface(
    const CartesianTapeView& f,
    double w0,
    const applicate::MeshExtractConfig& cfg,
    const Rotor4& rotor = {}) {
    const OwnedTape g = restrict_tape_to_hyperplane(f, w0, rotor);
    return applicate::extract_marching_tetrahedra(g.view(), cfg);
}

/// A spacetime metric given by tapes of the four coordinates, one per independent component in
/// the order (tt, tx1, tx2, tx3, x1x1, x1x2, x1x3, x2x2, x2x3, x3x3). A view with
/// `num_instrs == 0` denotes a component that vanishes identically. Derivatives come from the
/// interpreter's dual-number mode. The tapes must outlive this object.
class TapeMetric {
public:
    explicit TapeMetric(const std::array<CartesianTapeView, 10>& components) : tapes_(components) {
        for (const auto& t : tapes_) {
            if (t.num_instrs != 0) validate_tape(t, 4);
        }
    }

    [[nodiscard]] MetricJet jet(const Vector4<double>& x) const {
        MetricJet j;
        size_t k = 0;
        for (size_t m = 0; m < 4; ++m) {
            for (size_t n = m; n < 4; ++n, ++k) {
                if (tapes_[k].num_instrs == 0) continue;
                for (size_t l = 0; l < 4; ++l) {
                    const applicate::Dual d = applicate::eval_dual(tapes_[k], std::span<const double>(x), l);
                    j.g[m][n] = j.g[n][m] = d.val;
                    j.dg[l][m][n] = j.dg[l][n][m] = d.der;
                }
            }
        }
        return j;
    }

private:
    std::array<CartesianTapeView, 10> tapes_;
};

} // namespace cartesian::spissitude
