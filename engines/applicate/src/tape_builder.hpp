#pragma once

// Small expression-to-tape assembler for the C++ tests and benchmarks. Production tapes come from the Rust
// compiler (engines/abscissa/src/tape.rs); this one performs no simplification or register reuse.

#include "cartesian/abi.hpp"

#include <cstddef>
#include <cstdint>
#include <memory>
#include <span>
#include <utility>
#include <vector>

namespace cartesian::applicate::testing {

class TapeBuilder {
public:
    struct Expr {
        TapeBuilder* b;
        uint16_t reg;
    };

    Expr input(uint32_t idx) { return emit(OP_LOAD_INPUT, 0, 0, idx); }
    Expr constant(double v) {
        consts_.push_back(v);
        return emit(OP_LOAD_CONST, 0, 0, static_cast<uint32_t>(consts_.size() - 1));
    }
    Expr op(CartesianOpCode code, Expr a) { return emit(code, a.reg, 0, 0); }
    Expr op(CartesianOpCode code, Expr a, Expr b) { return emit(code, a.reg, b.reg, 0); }

    /// View with `out` as the output register. Valid until the builder is modified or destroyed.
    [[nodiscard]] CartesianTapeView view(Expr out) const {
        return {instrs_.data(), instrs_.size(), consts_.data(), consts_.size(),
                static_cast<uint32_t>(instrs_.size()), out.reg};
    }
    std::vector<CartesianInstr>& instrs() { return instrs_; }

private:
    Expr emit(CartesianOpCode code, uint16_t a, uint16_t b, uint32_t imm) {
        const auto dst = static_cast<uint16_t>(instrs_.size());
        instrs_.push_back({static_cast<uint8_t>(code), 0, dst, a, b, imm, 0});
        return {this, dst};
    }
    std::vector<CartesianInstr> instrs_;
    std::vector<double> consts_;
};

using Expr = TapeBuilder::Expr;
inline Expr operator+(Expr a, Expr b) { return a.b->op(OP_ADD, a, b); }
inline Expr operator-(Expr a, Expr b) { return a.b->op(OP_SUB, a, b); }
inline Expr operator*(Expr a, Expr b) { return a.b->op(OP_MUL, a, b); }
inline Expr operator/(Expr a, Expr b) { return a.b->op(OP_DIV, a, b); }
inline Expr operator+(Expr a, double c) { return a + a.b->constant(c); }
inline Expr operator-(Expr a, double c) { return a - a.b->constant(c); }
inline Expr operator*(double c, Expr a) { return a.b->constant(c) * a; }
inline Expr operator/(double c, Expr a) { return a.b->constant(c) / a; }
inline Expr operator-(Expr a) { return a.b->op(OP_NEG, a); }
inline Expr sin(Expr a) { return a.b->op(OP_SIN, a); }
inline Expr cos(Expr a) { return a.b->op(OP_COS, a); }
inline Expr sqrt(Expr a) { return a.b->op(OP_SQRT, a); }
inline Expr abs(Expr a) { return a.b->op(OP_ABS, a); }
inline Expr sq(Expr a) { return a.b->op(OP_SQUARE, a); }
inline Expr min(Expr a, Expr b) { return a.b->op(OP_MIN, a, b); }
inline Expr max(Expr a, Expr b) { return a.b->op(OP_MAX, a, b); }

/// A tape that owns its storage. `make(builder)` returns the output expression.
class OwnedTape {
public:
    template <class F>
    explicit OwnedTape(F&& make) : out_(make(builder_)) {}
    OwnedTape(const OwnedTape&) = delete;
    OwnedTape& operator=(const OwnedTape&) = delete;
    operator CartesianTapeView() const { return builder_.view(out_); }
    [[nodiscard]] CartesianTapeView view() const { return builder_.view(out_); }

private:
    TapeBuilder builder_;
    Expr out_;
};

/// Several tapes with their views, for systems of equations.
class TapeList {
public:
    template <class F>
    TapeList& add(F&& make) {
        owned_.push_back(std::make_unique<OwnedTape>(std::forward<F>(make)));
        views_.push_back(*owned_.back());
        return *this;
    }
    [[nodiscard]] std::span<const CartesianTapeView> views() const { return views_; }

private:
    std::vector<std::unique_ptr<OwnedTape>> owned_;
    std::vector<CartesianTapeView> views_;
};

/// 1/2 sum of squares of the first `n` inputs (unit-mass kinetic energy or isotropic harmonic potential).
inline Expr half_sum_of_squares(TapeBuilder& b, uint32_t n) {
    Expr s = sq(b.input(0));
    for (uint32_t i = 1; i < n; ++i) {
        s = s + sq(b.input(i));
    }
    return 0.5 * s;
}

/// Kepler potential -1/r in the plane.
inline Expr kepler_potential(TapeBuilder& b) { return -(1.0 / sqrt(sq(b.input(0)) + sq(b.input(1)))); }

/// Henon-Heiles potential (x^2 + y^2)/2 + x^2 y - y^3/3.
inline Expr henon_heiles_potential(TapeBuilder& b) {
    const Expr x = b.input(0);
    const Expr y = b.input(1);
    return 0.5 * (sq(x) + sq(y)) + sq(x) * y - (1.0 / 3.0) * (sq(y) * y);
}

/// Double pendulum with unit masses and lengths, inputs (theta1, theta2, p1, p2). The kinetic term depends
/// on theta1 - theta2, so H is not separable:
///   H = (p1^2 + 2 p2^2 - 2 p1 p2 cos d) / (2 (1 + sin^2 d)) - g (2 cos theta1 + cos theta2),  d = theta1 - theta2.
inline Expr double_pendulum_hamiltonian(TapeBuilder& b, double g) {
    const Expr t1 = b.input(0);
    const Expr t2 = b.input(1);
    const Expr p1 = b.input(2);
    const Expr p2 = b.input(3);
    const Expr d = t1 - t2;
    const Expr num = sq(p1) + 2.0 * sq(p2) - 2.0 * (p1 * p2 * cos(d));
    const Expr den = 2.0 * (sq(sin(d)) + 1.0);
    return num / den - g * (2.0 * cos(t1) + cos(t2));
}

} // namespace cartesian::applicate::testing
