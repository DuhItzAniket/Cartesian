#pragma once

#include "cartesian/abi.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <span>
#include <vector>

namespace cartesian::applicate {

struct Dual {
    double val{0.0};
    double der{0.0};
};

namespace detail {

template <typename RegStorage>
inline double eval_scalar_impl(const CartesianTapeView& tape, std::span<const double> inputs, RegStorage& regs) noexcept {
    for (size_t i = 0; i < tape.num_instrs; ++i) {
        const auto& ins = tape.instrs[i];
        const double a = regs[ins.src_a];
        const double b = regs[ins.src_b];
        double res = 0.0;
        switch (static_cast<CartesianOpCode>(ins.op)) {
            case OP_LOAD_INPUT: res = inputs[ins.imm_idx]; break;
            case OP_LOAD_CONST: res = tape.consts[ins.imm_idx]; break;
            case OP_ADD: res = a + b; break;
            case OP_SUB: res = a - b; break;
            case OP_MUL: res = a * b; break;
            case OP_DIV: res = a / b; break;
            case OP_POW: res = std::pow(a, b); break;
            case OP_MIN: res = std::min(a, b); break;
            case OP_MAX: res = std::max(a, b); break;
            case OP_NEG: res = -a; break;
            case OP_SIN: res = std::sin(a); break;
            case OP_COS: res = std::cos(a); break;
            case OP_EXP: res = std::exp(a); break;
            case OP_LN: res = std::log(a); break;
            case OP_SQRT: res = std::sqrt(a); break;
            case OP_ABS: res = std::abs(a); break;
            case OP_SQUARE: res = a * a; break;
        }
        regs[ins.dst] = res;
    }
    return regs[tape.output_reg];
}

template <typename RegStorage>
inline Dual eval_dual_impl(
    const CartesianTapeView& tape,
    std::span<const double> inputs,
    size_t deriv_idx,
    RegStorage& regs) noexcept {
    for (size_t i = 0; i < tape.num_instrs; ++i) {
        const auto& ins = tape.instrs[i];
        const Dual a = regs[ins.src_a];
        const Dual b = regs[ins.src_b];
        Dual res{};
        switch (static_cast<CartesianOpCode>(ins.op)) {
            case OP_LOAD_INPUT:
                res = Dual{inputs[ins.imm_idx], (ins.imm_idx == deriv_idx) ? 1.0 : 0.0};
                break;
            case OP_LOAD_CONST:
                res = Dual{tape.consts[ins.imm_idx], 0.0};
                break;
            case OP_ADD:
                res = Dual{a.val + b.val, a.der + b.der};
                break;
            case OP_SUB:
                res = Dual{a.val - b.val, a.der - b.der};
                break;
            case OP_MUL:
                res = Dual{a.val * b.val, a.der * b.val + a.val * b.der};
                break;
            case OP_DIV:
                res = Dual{a.val / b.val, (a.der * b.val - a.val * b.der) / (b.val * b.val)};
                break;
            case OP_POW: {
                const double v = std::pow(a.val, b.val);
                const double d = (b.der == 0.0)
                    ? (b.val * std::pow(a.val, b.val - 1.0) * a.der)
                    : (v * (b.der * std::log(a.val) + b.val * a.der / a.val));
                res = Dual{v, d};
                break;
            }
            case OP_MIN:
                res = (a.val <= b.val) ? a : b;
                break;
            case OP_MAX:
                res = (a.val >= b.val) ? a : b;
                break;
            case OP_NEG:
                res = Dual{-a.val, -a.der};
                break;
            case OP_SIN:
                res = Dual{std::sin(a.val), std::cos(a.val) * a.der};
                break;
            case OP_COS:
                res = Dual{std::cos(a.val), -std::sin(a.val) * a.der};
                break;
            case OP_EXP: {
                const double e = std::exp(a.val);
                res = Dual{e, e * a.der};
                break;
            }
            case OP_LN:
                res = Dual{std::log(a.val), a.der / a.val};
                break;
            case OP_SQRT: {
                const double s = std::sqrt(a.val);
                res = Dual{s, a.der / (2.0 * s)};
                break;
            }
            case OP_ABS:
                res = Dual{std::abs(a.val), (a.val >= 0.0) ? a.der : -a.der};
                break;
            case OP_SQUARE:
                res = Dual{a.val * a.val, 2.0 * a.val * a.der};
                break;
        }
        regs[ins.dst] = res;
    }
    return regs[tape.output_reg];
}

} // namespace detail

inline double eval_scalar(const CartesianTapeView& tape, std::span<const double> inputs) noexcept {
    if (tape.num_regs <= 256) {
        std::array<double, 256> regs{};
        return detail::eval_scalar_impl(tape, inputs, regs);
    }
    std::vector<double> regs(tape.num_regs, 0.0);
    return detail::eval_scalar_impl(tape, inputs, regs);
}

inline Dual eval_dual(const CartesianTapeView& tape, std::span<const double> inputs, size_t deriv_idx) noexcept {
    if (tape.num_regs <= 256) {
        std::array<Dual, 256> regs{};
        return detail::eval_dual_impl(tape, inputs, deriv_idx, regs);
    }
    std::vector<Dual> regs(tape.num_regs);
    return detail::eval_dual_impl(tape, inputs, deriv_idx, regs);
}

} // namespace cartesian::applicate
