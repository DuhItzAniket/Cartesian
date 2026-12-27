#pragma once

#include "cartesian/abi.hpp"
#include "cartesian/numerics.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <memory>
#include <span>
#include <stdexcept>
#include <string>
#include <vector>

namespace cartesian::applicate {

// ============================================================================
// Tape validation
// ============================================================================

/// Result of `validate_tape`. The numeric values are part of the C API (applicate_capi.hpp).
enum class TapeStatus : int32_t {
    Ok = 0,
    NullPointer = 1,          // tape, instruction or constant pointer is null while its count is non-zero
    EmptyTape = 2,            // no instructions
    BadRegisterCount = 3,     // num_regs is 0 or exceeds the 65536 registers a uint16 index can address
    RegisterOutOfRange = 4,   // dst or a used operand register >= num_regs
    InputOutOfRange = 5,      // OP_LOAD_INPUT index >= num_inputs
    ConstOutOfRange = 6,      // OP_LOAD_CONST index >= num_consts
    OutputOutOfRange = 7,     // output_reg >= num_regs
    UnknownOpcode = 8,        // opcode outside CartesianOpCode
    UninitializedRegister = 9 // an operand or the output register is read before any instruction writes it
};

[[nodiscard]] constexpr const char* tape_status_message(TapeStatus s) noexcept {
    switch (s) {
        case TapeStatus::Ok: return "ok";
        case TapeStatus::NullPointer: return "null tape, instruction or constant pointer";
        case TapeStatus::EmptyTape: return "tape has no instructions";
        case TapeStatus::BadRegisterCount: return "register count is 0 or exceeds 65536";
        case TapeStatus::RegisterOutOfRange: return "register index out of range";
        case TapeStatus::InputOutOfRange: return "input index out of range";
        case TapeStatus::ConstOutOfRange: return "constant index out of range";
        case TapeStatus::OutputOutOfRange: return "output register out of range";
        case TapeStatus::UnknownOpcode: return "unknown opcode";
        case TapeStatus::UninitializedRegister: return "register read before it is written";
    }
    return "unknown status";
}

[[nodiscard]] constexpr bool is_load_op(uint8_t op) noexcept { return op == OP_LOAD_INPUT || op == OP_LOAD_CONST; }
[[nodiscard]] constexpr bool is_binary_op(uint8_t op) noexcept { return op >= OP_ADD && op <= OP_MAX; }

/// Check that evaluating `tape` with `num_inputs` inputs stays in bounds and reads only registers that
/// were written. A tape that passes can be run any number of times without further checks.
/// Operand fields that the opcode does not use are ignored; the evaluator never reads them.
[[nodiscard]] inline TapeStatus validate_tape(const CartesianTapeView& tape, size_t num_inputs) noexcept {
    constexpr uint32_t kMaxRegs = 65536;
    if (tape.num_instrs == 0) {
        return TapeStatus::EmptyTape;
    }
    if (tape.instrs == nullptr || (tape.consts == nullptr && tape.num_consts != 0)) {
        return TapeStatus::NullPointer;
    }
    if (tape.num_regs == 0 || tape.num_regs > kMaxRegs) {
        return TapeStatus::BadRegisterCount;
    }
    if (tape.output_reg >= tape.num_regs) {
        return TapeStatus::OutputOutOfRange;
    }
    std::array<uint64_t, kMaxRegs / 64> written; // only the words in use are cleared
    std::fill_n(written.begin(), (tape.num_regs + 63) / 64, uint64_t{0});
    const auto is_written = [&](uint32_t r) noexcept { return ((written[r / 64] >> (r % 64)) & 1U) != 0; };

    for (size_t i = 0; i < tape.num_instrs; ++i) {
        const CartesianInstr& ins = tape.instrs[i];
        if (ins.op > OP_SQUARE) {
            return TapeStatus::UnknownOpcode;
        }
        if (ins.dst >= tape.num_regs) {
            return TapeStatus::RegisterOutOfRange;
        }
        if (ins.op == OP_LOAD_INPUT) {
            if (ins.imm_idx >= num_inputs) {
                return TapeStatus::InputOutOfRange;
            }
        } else if (ins.op == OP_LOAD_CONST) {
            if (ins.imm_idx >= tape.num_consts) {
                return TapeStatus::ConstOutOfRange;
            }
        } else {
            const bool binary = is_binary_op(ins.op);
            if (ins.src_a >= tape.num_regs || (binary && ins.src_b >= tape.num_regs)) {
                return TapeStatus::RegisterOutOfRange;
            }
            if (!is_written(ins.src_a) || (binary && !is_written(ins.src_b))) {
                return TapeStatus::UninitializedRegister;
            }
        }
        written[ins.dst / 64U] |= uint64_t{1} << (ins.dst % 64U);
    }
    return is_written(tape.output_reg) ? TapeStatus::Ok : TapeStatus::UninitializedRegister;
}

/// Throwing form used by the C++ solver constructors.
inline void require_valid_tape(const CartesianTapeView& tape, size_t num_inputs, const char* who) {
    const TapeStatus s = validate_tape(tape, num_inputs);
    if (s != TapeStatus::Ok) {
        throw std::invalid_argument(std::string(who) + ": invalid tape: " + tape_status_message(s));
    }
}

// ============================================================================
// Scalar types: double, first-order dual, and second-order (nested) dual
// ============================================================================

/// Forward-mode dual number. Nesting (`DualNumber<DualNumber<double>>`) gives second derivatives.
template <class S>
struct DualNumber {
    S val{};
    S der{};
};

using Dual = DualNumber<double>;
using HyperDual = DualNumber<Dual>;

namespace detail {

[[nodiscard]] inline double primal(double x) noexcept { return x; }
template <class S>
[[nodiscard]] inline double primal(const DualNumber<S>& x) noexcept { return primal(x.val); }

[[nodiscard]] inline bool is_zero(double x) noexcept { return x == 0.0; }
template <class S>
[[nodiscard]] inline bool is_zero(const DualNumber<S>& x) noexcept { return is_zero(x.val) && is_zero(x.der); }

inline void set_constant(double& out, double c) noexcept { out = c; }
template <class S>
inline void set_constant(DualNumber<S>& out, double c) noexcept {
    set_constant(out.val, c);
    out.der = S{};
}

inline void set_nan(double& out) noexcept { out = std::numeric_limits<double>::quiet_NaN(); }
template <class S>
inline void set_nan(DualNumber<S>& out) noexcept {
    set_nan(out.val);
    set_nan(out.der);
}

// --- double -----------------------------------------------------------------
inline double op_add(double a, double b) noexcept { return a + b; }
inline double op_sub(double a, double b) noexcept { return a - b; }
inline double op_mul(double a, double b) noexcept { return a * b; }
inline double op_div(double a, double b) noexcept { return a / b; }
inline double op_neg(double a) noexcept { return -a; }
inline double op_sin(double a) noexcept { return std::sin(a); }
inline double op_cos(double a) noexcept { return std::cos(a); }
inline double op_exp(double a) noexcept { return std::exp(a); }
inline double op_ln(double a) noexcept { return std::log(a); }
inline double op_sqrt(double a) noexcept { return std::sqrt(a); }
inline double op_abs(double a) noexcept { return std::abs(a); }
inline double op_square(double a) noexcept { return a * a; }
/// Unlike std::pow, NaN whenever an operand is NaN: an undefined subterm must not disappear in x^0 or 1^x.
inline double op_pow(double a, double b) noexcept {
    return (a != a || b != b) ? std::numeric_limits<double>::quiet_NaN() : std::pow(a, b);
}

// --- DualNumber<S> ------------------------------------------------------------

// Declared first because op_sin and op_chain call them on nested duals.
template <class S>
inline DualNumber<S> op_cos(const DualNumber<S>& a) noexcept;
template <class S>
inline DualNumber<S> op_mul(const DualNumber<S>& a, const DualNumber<S>& b) noexcept;

/// Chain-rule term partial * d, defined as 0 when d is exactly 0. A tangent that does not depend on the seeded
/// input then stays 0 where the partial derivative is infinite, instead of becoming the NaN of 0 * inf:
/// exp(2 ln(c)) with a constant c = 0 has value 0 and derivative 0.
template <class S>
inline S op_chain(const S& partial, const S& d) noexcept {
    const S r = op_mul(partial, d);
    return is_zero(d) ? S{} : r;
}
template <class S>
inline DualNumber<S> op_add(const DualNumber<S>& a, const DualNumber<S>& b) noexcept {
    return {op_add(a.val, b.val), op_add(a.der, b.der)};
}
template <class S>
inline DualNumber<S> op_sub(const DualNumber<S>& a, const DualNumber<S>& b) noexcept {
    return {op_sub(a.val, b.val), op_sub(a.der, b.der)};
}
template <class S>
inline DualNumber<S> op_mul(const DualNumber<S>& a, const DualNumber<S>& b) noexcept {
    return {op_mul(a.val, b.val), op_add(op_chain(b.val, a.der), op_chain(a.val, b.der))};
}
/// d(a/b) = (da - (a/b) db) / b. The textbook form with b^2 in the denominator over- or underflows for |b|
/// beyond 1e154 or below 1e-162 although the derivative is representable.
template <class S>
inline DualNumber<S> op_div(const DualNumber<S>& a, const DualNumber<S>& b) noexcept {
    const S v = op_div(a.val, b.val);
    const S d = op_div(op_sub(a.der, op_chain(v, b.der)), b.val);
    return {v, (is_zero(a.der) && is_zero(b.der)) ? S{} : d};
}
template <class S>
inline DualNumber<S> op_neg(const DualNumber<S>& a) noexcept { return {op_neg(a.val), op_neg(a.der)}; }
template <class S>
inline DualNumber<S> op_sin(const DualNumber<S>& a) noexcept {
    return {op_sin(a.val), op_chain(op_cos(a.val), a.der)};
}
template <class S>
inline DualNumber<S> op_cos(const DualNumber<S>& a) noexcept {
    return {op_cos(a.val), op_chain(op_neg(op_sin(a.val)), a.der)};
}
template <class S>
inline DualNumber<S> op_exp(const DualNumber<S>& a) noexcept {
    const S e = op_exp(a.val);
    return {e, op_chain(e, a.der)};
}
/// Adding S{} turns the operand -0.0 into 0.0; ln and sqrt are defined only to the right of 0, so their
/// slope there is +inf.
template <class S>
inline DualNumber<S> op_ln(const DualNumber<S>& a) noexcept {
    const S d = op_div(a.der, op_add(a.val, S{}));
    return {op_ln(a.val), is_zero(a.der) ? S{} : d};
}

/// A constant argument has derivative 0 even at 0. At points where sqrt(g) is not differentiable
/// (g = 0 with zero gradient, such as sqrt(x^2+y^2) at the origin) this returns the subgradient 0.
template <class S>
inline DualNumber<S> op_sqrt(const DualNumber<S>& a) noexcept {
    const S s = op_sqrt(a.val);
    if (is_zero(a.der)) {
        return {s, S{}};
    }
    return {s, op_div(a.der, op_add(op_add(s, s), S{}))};
}
template <class S>
inline DualNumber<S> op_abs(const DualNumber<S>& a) noexcept {
    return (primal(a.val) >= 0.0) ? DualNumber<S>{op_abs(a.val), a.der} : DualNumber<S>{op_abs(a.val), op_neg(a.der)};
}
template <class S>
inline DualNumber<S> op_square(const DualNumber<S>& a) noexcept {
    S two;
    set_constant(two, 2.0);
    return {op_square(a.val), op_chain(op_mul(two, a.val), a.der)};
}

/// d(a^b) = b a^(b-1) da + a^b ln(a) db, dropping each term whose coefficient vanishes in the limit, so
/// that x^0 and 0^x (x > 0) have the finite derivative 0 instead of the NaN from 0 * inf.
template <class S>
inline DualNumber<S> op_pow(const DualNumber<S>& a, const DualNumber<S>& b) noexcept {
    const S v = op_pow(a.val, b.val);
    S d{};
    if (!is_zero(a.der) && !is_zero(b.val)) {
        S one;
        set_constant(one, 1.0);
        d = op_mul(op_mul(b.val, op_pow(a.val, op_sub(b.val, one))), a.der);
    }
    if (!is_zero(b.der) && !(is_zero(a.val) && primal(b.val) > 0.0)) {
        d = op_add(d, op_mul(op_mul(v, op_ln(a.val)), b.der));
    }
    return {v, d};
}

/// The tape ABI defines MIN and MAX to propagate NaN: the result is NaN if either operand is NaN,
/// independent of operand order. Ties select the first operand (and its derivative).
template <class S>
inline S op_min(const S& a, const S& b) noexcept {
    const double pa = primal(a);
    const double pb = primal(b);
    if (pa != pa || pb != pb) {
        S out;
        set_nan(out);
        return out;
    }
    return (pb < pa) ? b : a;
}
template <class S>
inline S op_max(const S& a, const S& b) noexcept {
    const double pa = primal(a);
    const double pb = primal(b);
    if (pa != pa || pb != pb) {
        S out;
        set_nan(out);
        return out;
    }
    return (pa < pb) ? b : a;
}

// ============================================================================
// Structure-of-arrays register: W lanes of a scalar type S
// ============================================================================

template <class S>
struct ScalarTraits;
template <>
struct ScalarTraits<double> {
    static constexpr size_t kComponents = 1;
};
template <class S>
struct ScalarTraits<DualNumber<S>> {
    static constexpr size_t kComponents = 2 * ScalarTraits<S>::kComponents;
};

template <class S, size_t W>
struct Lanes {
    double c[ScalarTraits<S>::kComponents][W]; // deliberately uninitialized

    [[nodiscard]] S get(size_t l) const noexcept {
        S out;
        load(out, 0, l);
        return out;
    }
    void set(size_t l, const S& v) noexcept { store(v, 0, l); }

private:
    void load(double& out, size_t k, size_t l) const noexcept { out = c[k][l]; }
    template <class T>
    void load(DualNumber<T>& out, size_t k, size_t l) const noexcept {
        load(out.val, k, l);
        load(out.der, k + ScalarTraits<T>::kComponents, l);
    }
    void store(double v, size_t k, size_t l) noexcept { c[k][l] = v; }
    template <class T>
    void store(const DualNumber<T>& v, size_t k, size_t l) noexcept {
        store(v.val, k, l);
        store(v.der, k + ScalarTraits<T>::kComponents, l);
    }
};

/// A function has no derivative where it is undefined, even if the formula gives a number (1/x for ln x at x < 0).
template <class S>
inline void poison_undefined(DualNumber<S>& x) noexcept {
    const double v = primal(x);
    if (v != v) {
        set_nan(x);
    }
}

/// The one tape interpreter. Dispatches each opcode once per W lanes; `load(imm_idx, lane)` supplies the
/// inputs with their derivative seeds. The value and derivative rules are those documented in
/// engines/abscissa/src/ffi_abi.rs. Precondition: the tape passed `validate_tape`.
template <class S, size_t W, class Loader>
inline void run_tape(const CartesianTapeView& tape, Lanes<S, W>* regs, const Loader& load) noexcept {
    for (size_t i = 0; i < tape.num_instrs; ++i) {
        const CartesianInstr& ins = tape.instrs[i];
        const auto unary = [&](auto f) {
            const Lanes<S, W> a = regs[ins.src_a];
            Lanes<S, W>& d = regs[ins.dst];
            for (size_t l = 0; l < W; ++l) d.set(l, f(a.get(l)));
        };
        const auto binary = [&](auto f) {
            const Lanes<S, W> a = regs[ins.src_a];
            const Lanes<S, W> b = regs[ins.src_b];
            Lanes<S, W>& d = regs[ins.dst];
            for (size_t l = 0; l < W; ++l) d.set(l, f(a.get(l), b.get(l)));
        };
        switch (static_cast<CartesianOpCode>(ins.op)) {
            case OP_LOAD_INPUT:
                for (size_t l = 0; l < W; ++l) regs[ins.dst].set(l, load(ins.imm_idx, l));
                break;
            case OP_LOAD_CONST: {
                S k;
                set_constant(k, tape.consts[ins.imm_idx]);
                for (size_t l = 0; l < W; ++l) regs[ins.dst].set(l, k);
                break;
            }
            case OP_ADD: binary([](const S& a, const S& b) { return op_add(a, b); }); break;
            case OP_SUB: binary([](const S& a, const S& b) { return op_sub(a, b); }); break;
            case OP_MUL: binary([](const S& a, const S& b) { return op_mul(a, b); }); break;
            case OP_DIV: binary([](const S& a, const S& b) { return op_div(a, b); }); break;
            case OP_POW: binary([](const S& a, const S& b) { return op_pow(a, b); }); break;
            case OP_MIN: binary([](const S& a, const S& b) { return op_min(a, b); }); break;
            case OP_MAX: binary([](const S& a, const S& b) { return op_max(a, b); }); break;
            case OP_NEG: unary([](const S& a) { return op_neg(a); }); break;
            case OP_SIN: unary([](const S& a) { return op_sin(a); }); break;
            case OP_COS: unary([](const S& a) { return op_cos(a); }); break;
            case OP_EXP: unary([](const S& a) { return op_exp(a); }); break;
            case OP_LN: unary([](const S& a) { return op_ln(a); }); break;
            case OP_SQRT: unary([](const S& a) { return op_sqrt(a); }); break;
            case OP_ABS: unary([](const S& a) { return op_abs(a); }); break;
            case OP_SQUARE: unary([](const S& a) { return op_square(a); }); break;
        }
    }
    if constexpr (ScalarTraits<S>::kComponents > 1) {
        // Every operation propagates NaN, so checking the result covers all subterms.
        Lanes<S, W>& out = regs[tape.output_reg];
        for (size_t l = 0; l < W; ++l) {
            S r = out.get(l);
            poison_undefined(r);
            out.set(l, r);
        }
    }
}

} // namespace detail

// ============================================================================
// Reusable evaluators and one-shot convenience functions
// ============================================================================

/// Validated tape plus its register file, for repeated evaluation without per-call checks, clearing or
/// allocation. Holds the view, not a copy: the instruction and constant arrays must outlive it.
template <class S, size_t W>
class TapeEvaluator {
public:
    TapeEvaluator(const CartesianTapeView& tape, size_t num_inputs) : tape_(tape) {
        require_valid_tape(tape, num_inputs, "TapeEvaluator");
        regs_.resize(tape.num_regs);
    }

    /// Run the tape; `load(input_index, lane)` returns the seeded input of type S.
    template <class Loader>
    const detail::Lanes<S, W>& operator()(const Loader& load) noexcept {
        detail::run_tape<S, W>(tape_, regs_.data(), load);
        return regs_[tape_.output_reg];
    }

private:
    CartesianTapeView tape_;
    std::vector<detail::Lanes<S, W>> regs_;
};

/// Adapt a tape of N inputs to a callable f(x_0, ..., x_{N-1}), so that compiled expressions can serve as
/// initial data, source terms or potentials: `solver.set_forcing(tape_function<3>(tape))`. The tape arrays
/// must outlive the callable. Copies share one register file and must not be called concurrently.
template <size_t N>
[[nodiscard]] auto tape_function(const CartesianTapeView& tape) {
    return [eval = std::make_shared<TapeEvaluator<double, 1>>(tape, N)](auto... x) noexcept -> double {
        static_assert(sizeof...(x) == N, "tape_function called with the wrong number of arguments");
        const std::array<double, N> at = {static_cast<double>(x)...};
        return (*eval)([&](uint32_t k, size_t) noexcept { return at[k]; }).c[0][0];
    };
}

namespace detail {
template <class S, class Loader>
inline S eval_once(const CartesianTapeView& tape, const Loader& load) {
    constexpr size_t kStackRegs = 256;
    if (tape.num_regs <= kStackRegs) {
        std::array<Lanes<S, 1>, kStackRegs> regs; // cleared only up to num_regs
        std::fill_n(regs.begin(), tape.num_regs, Lanes<S, 1>{});
        run_tape<S, 1>(tape, regs.data(), load);
        return regs[tape.output_reg].get(0);
    }
    std::vector<Lanes<S, 1>> regs(tape.num_regs);
    run_tape<S, 1>(tape, regs.data(), load);
    return regs[tape.output_reg].get(0);
}
} // namespace detail

/// Evaluate once. Precondition: `validate_tape(tape, inputs.size()) == TapeStatus::Ok`. The solvers check
/// this at construction and the C API checks it on every call.
[[nodiscard]] inline double eval_scalar(const CartesianTapeView& tape, std::span<const double> inputs) {
    return detail::eval_once<double>(tape, [&](uint32_t k, size_t) noexcept { return inputs[k]; });
}

/// Evaluate value and partial derivative with respect to input `deriv_idx`. Same precondition.
[[nodiscard]] inline Dual eval_dual(const CartesianTapeView& tape, std::span<const double> inputs, size_t deriv_idx) {
    return detail::eval_once<Dual>(
        tape, [&](uint32_t k, size_t) noexcept { return Dual{inputs[k], (k == deriv_idx) ? 1.0 : 0.0}; });
}

/// Evaluate a tape at `count` points in structure-of-arrays layout: coordinate d of point i is
/// `inputs[d * count + i]`. Throws std::invalid_argument on an invalid tape or mismatched sizes.
inline void eval_scalar_batch(
    const CartesianTapeView& tape, size_t num_inputs, std::span<const double> inputs, std::span<double> out) {
    constexpr size_t W = 8;
    const size_t count = out.size();
    if (inputs.size() != num_inputs * count) {
        throw std::invalid_argument("eval_scalar_batch: inputs.size() must equal num_inputs * out.size()");
    }
    TapeEvaluator<double, W> block(tape, num_inputs);
    size_t i = 0;
    for (; i + W <= count; i += W) {
        const auto& r = block([&](uint32_t k, size_t l) noexcept { return inputs[k * count + i + l]; });
        std::copy_n(r.c[0], W, out.begin() + static_cast<std::ptrdiff_t>(i));
    }
    TapeEvaluator<double, 1> single(tape, num_inputs);
    for (; i < count; ++i) {
        out[i] = single([&](uint32_t k, size_t) noexcept { return inputs[k * count + i]; }).c[0][0];
    }
}

} // namespace cartesian::applicate
