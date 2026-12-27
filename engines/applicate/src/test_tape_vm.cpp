// Tape interpreter: opcode semantics, first and second derivatives, validation, and the original C entry
// points on malformed input.

#include "cartesian/applicate_capi.hpp"
#include "cartesian/tape_vm.hpp"
#include "tape_builder.hpp"
#include "test_support.hpp"

#include <array>
#include <functional>
#include <limits>
#include <vector>

using namespace cartesian::applicate;
using namespace cartesian::applicate::testing;

namespace {

constexpr double kNan = std::numeric_limits<double>::quiet_NaN();

double scalar(const CartesianTapeView& t, std::initializer_list<double> x) {
    const std::vector<double> v(x);
    return eval_scalar(t, v);
}
Dual dual(const CartesianTapeView& t, std::initializer_list<double> x, size_t i) {
    const std::vector<double> v(x);
    return eval_dual(t, v, i);
}

void test_opcodes_and_derivatives() {
    struct Case {
        const char* name;
        std::function<Expr(TapeBuilder&)> make;
        std::function<double(double, double)> f;
        double x, y;
    };
    const auto bin = [](CartesianOpCode op) {
        return [op](TapeBuilder& b) { const Expr x = b.input(0); return b.op(op, x, b.input(1)); };
    };
    // Unary opcodes are composed with x*y so that both partials and the mixed second derivatives are exercised.
    const auto un = [](CartesianOpCode op) {
        return [op](TapeBuilder& b) { const Expr x = b.input(0); return b.op(op, x * b.input(1)); };
    };
    const std::vector<Case> cases = {
        {"add", bin(OP_ADD), [](double x, double y) { return x + y; }, 1.3, -0.4},
        {"sub", bin(OP_SUB), [](double x, double y) { return x - y; }, 1.3, -0.4},
        {"mul", bin(OP_MUL), [](double x, double y) { return x * y; }, 1.3, -0.4},
        {"div", bin(OP_DIV), [](double x, double y) { return x / y; }, 1.3, -0.4},
        {"pow", bin(OP_POW), [](double x, double y) { return std::pow(x, y); }, 1.3, 2.4},
        {"min first", bin(OP_MIN), [](double x, double y) { return std::min(x, y); }, 0.2, 0.9},
        {"min second", bin(OP_MIN), [](double x, double y) { return std::min(x, y); }, 0.9, 0.2},
        {"max first", bin(OP_MAX), [](double x, double y) { return std::max(x, y); }, 0.9, 0.2},
        {"max second", bin(OP_MAX), [](double x, double y) { return std::max(x, y); }, 0.2, 0.9},
        {"neg", un(OP_NEG), [](double x, double y) { return -(x * y); }, 1.3, 0.7},
        {"sin", un(OP_SIN), [](double x, double y) { return std::sin(x * y); }, 1.3, 0.7},
        {"cos", un(OP_COS), [](double x, double y) { return std::cos(x * y); }, 1.3, 0.7},
        {"exp", un(OP_EXP), [](double x, double y) { return std::exp(x * y); }, 1.3, 0.7},
        {"ln", un(OP_LN), [](double x, double y) { return std::log(x * y); }, 1.3, 0.7},
        {"sqrt", un(OP_SQRT), [](double x, double y) { return std::sqrt(x * y); }, 1.3, 0.7},
        {"abs", un(OP_ABS), [](double x, double y) { return std::abs(x * y); }, -1.3, 0.7},
        {"square", un(OP_SQUARE), [](double x, double y) { return x * y * x * y; }, 1.3, 0.7},
    };
    for (const Case& c : cases) {
        const OwnedTape tape(c.make);
        const std::string name = c.name;
        const auto expect = [&](const char* what, double got, double want, double tol) {
            check(std::abs(got - want) <= tol, name + " " + what + ": " + std::to_string(got) + " vs " + std::to_string(want),
                  __FILE__, __LINE__);
        };
        expect("value", scalar(tape, {c.x, c.y}), c.f(c.x, c.y), 1e-15);
        const double h = 1e-4;
        const std::array<double, 2> at = {c.x, c.y};
        TapeEvaluator<HyperDual, 1> second(tape, 2);
        for (size_t i = 0; i < 2; ++i) {
            const double ex = (i == 0) ? h : 0.0;
            const double ey = (i == 1) ? h : 0.0;
            // Fourth-order central difference.
            const double fd = (8.0 * (c.f(c.x + ex, c.y + ey) - c.f(c.x - ex, c.y - ey)) -
                               (c.f(c.x + 2 * ex, c.y + 2 * ey) - c.f(c.x - 2 * ex, c.y - 2 * ey))) / (12.0 * h);
            const Dual d = dual(tape, {c.x, c.y}, i);
            expect("dual value", d.val, c.f(c.x, c.y), 1e-15);
            expect("first derivative", d.der, fd, 1e-10);
            for (size_t j = 0; j < 2; ++j) {
                const HyperDual hd = second([&](uint32_t k, size_t) {
                                                return HyperDual{{at[k], k == j ? 1.0 : 0.0}, {k == i ? 1.0 : 0.0, 0.0}};
                                            }).get(0);
                const double jx = (j == 0) ? h : 0.0;
                const double jy = (j == 1) ? h : 0.0;
                const double fd2 = (8.0 * (dual(tape, {c.x + jx, c.y + jy}, i).der - dual(tape, {c.x - jx, c.y - jy}, i).der) -
                                    (dual(tape, {c.x + 2 * jx, c.y + 2 * jy}, i).der -
                                     dual(tape, {c.x - 2 * jx, c.y - 2 * jy}, i).der)) / (12.0 * h);
                expect("nested first derivative", hd.der.val, d.der, 1e-14);
                expect("second derivative", hd.der.der, fd2, 1e-10);
            }
        }
    }
}

void test_nan_rule() {
    // MIN and MAX propagate NaN whichever operand carries it.
    const OwnedTape tapes[] = {
        OwnedTape([](TapeBuilder& b) { return min(sqrt(b.input(0)), b.constant(1.0)); }),
        OwnedTape([](TapeBuilder& b) { const Expr one = b.constant(1.0); return min(one, sqrt(b.input(0))); }),
        OwnedTape([](TapeBuilder& b) { return max(b.op(OP_LN, b.input(0)), b.constant(2.0)); }),
        OwnedTape([](TapeBuilder& b) { const Expr two = b.constant(2.0); return max(two, b.op(OP_LN, b.input(0))); }),
    };
    for (const OwnedTape& t : tapes) {
        CHECK(std::isnan(scalar(t, {-1.0})));
        const Dual d = dual(t, {-1.0}, 0);
        CHECK(std::isnan(d.val) && std::isnan(d.der));
        CHECK(!std::isnan(scalar(t, {0.25})));
    }
}

void test_derivative_edge_points() {
    const OwnedTape power([](TapeBuilder& b) { const Expr x = b.input(0); return b.op(OP_POW, x, b.input(1)); });
    CHECK(dual(power, {0.0, 0.0}, 0).val == 1.0 && dual(power, {0.0, 0.0}, 0).der == 0.0); // x^0 at x = 0
    CHECK(dual(power, {0.0, 2.0}, 1).val == 0.0 && dual(power, {0.0, 2.0}, 1).der == 0.0); // 0^y at y = 2
    CHECK(dual(power, {0.0, 1.0}, 0).der == 1.0);
    CHECK(dual(power, {0.0, 2.0}, 0).der == 0.0);
    CHECK_NEAR(dual(power, {-2.0, 3.0}, 0).der, 12.0, 1e-14);
    CHECK(std::isnan(dual(power, {-2.0, 3.0}, 1).der)); // x^y is not differentiable in y for x < 0
    CHECK(std::isinf(dual(power, {0.0, 0.5}, 0).der));  // a genuinely infinite slope is not hidden

    const OwnedTape scaled_root([](TapeBuilder& b) { const Expr r = sqrt(b.constant(0.0)); return r * b.input(0); });
    CHECK(dual(scaled_root, {3.0}, 0).der == 0.0);
    // Sub-expressions that do not depend on the input keep derivative 0 through infinite partials.
    using Make = Expr (*)(TapeBuilder&);
    const struct {
        const char* name;
        Make make;
        double value;
    } constants[] = {
        {"exp(2 ln 0) + x", [](TapeBuilder& b) {
             const Expr l = 2.0 * b.op(OP_LN, b.constant(0.0));
             return b.op(OP_EXP, l) + b.input(0);
         }, 3.0},
        {"1/(1/0) + x", [](TapeBuilder& b) { const Expr inf = 1.0 / b.constant(0.0); return 1.0 / inf + b.input(0); }, 3.0},
        {"1/(ln 0)^2 + x", [](TapeBuilder& b) {
             const Expr l = b.op(OP_LN, b.constant(0.0));
             return 1.0 / sq(l) + b.input(0);
         }, 3.0},
        {"1/exp(1000) + x", [](TapeBuilder& b) { return 1.0 / b.op(OP_EXP, b.constant(1000.0)) + b.input(0); }, 3.0},
    };
    for (const auto& c : constants) {
        const Dual d = dual(OwnedTape(c.make), {3.0}, 0);
        check(d.val == c.value && d.der == 1.0, c.name, __FILE__, __LINE__);
    }
    const OwnedTape logarithm([](TapeBuilder& b) { return b.op(OP_LN, b.input(0)); });
    CHECK(std::isinf(dual(logarithm, {0.0}, 0).der)); // an infinite slope in the input itself is still reported

    // Quotients whose denominator squared is out of range.
    const OwnedTape quotient([](TapeBuilder& b) { const Expr x = b.input(0); return x / b.input(1); });
    for (const double b : {1e200, 1e-200}) {
        CHECK_NEAR(dual(quotient, {3.0, b}, 0).der * b, 1.0, 1e-15);
        CHECK_NEAR(dual(quotient, {3.0 * b * 1e-20, b}, 1).der * b * 1e20, -3.0, 1e-14);
    }

    // ln and sqrt are defined only to the right of 0, so their slope at -0.0 is +inf as well.
    const OwnedTape root_of_minus([](TapeBuilder& b) { return sqrt(-b.input(0)); });
    const OwnedTape log_of_minus([](TapeBuilder& b) { return b.op(OP_LN, -b.input(0)); });
    CHECK(dual(root_of_minus, {0.0}, 0).der == -INFINITY);
    CHECK(dual(log_of_minus, {0.0}, 0).der == -INFINITY);

    // An undefined subterm makes the result undefined, and an undefined value has no derivative.
    const OwnedTape vanishing_power([](TapeBuilder& b) { return b.op(OP_POW, sqrt(b.input(0)), b.constant(0.0)); });
    const OwnedTape power_of_one([](TapeBuilder& b) { const Expr one = b.constant(1.0); return b.op(OP_POW, one, sqrt(b.input(0))); });
    for (const OwnedTape* t : {&vanishing_power, &power_of_one, &logarithm}) {
        CHECK(std::isnan(scalar(*t, {-1.0})));
        CHECK(std::isnan(dual(*t, {-1.0}, 0).val) && std::isnan(dual(*t, {-1.0}, 0).der));
        TapeEvaluator<HyperDual, 2> second(t->view(), 1);
        const auto& out = second([](uint32_t, size_t lane) { return HyperDual{{lane == 0 ? -1.0 : 1.0, 1.0}, {1.0, 0.0}}; });
        const HyperDual bad = out.get(0);
        const HyperDual good = out.get(1);
        CHECK(std::isnan(bad.val.val) && std::isnan(bad.val.der) && std::isnan(bad.der.val) && std::isnan(bad.der.der));
        CHECK(std::isfinite(good.val.val) && std::isfinite(good.val.der) && std::isfinite(good.der.val) && std::isfinite(good.der.der));
    }

    const OwnedTape radius([](TapeBuilder& b) { const Expr x = b.input(0); return sqrt(sq(x) + sq(b.input(1))); });
    CHECK(dual(radius, {0.0, 0.0}, 0).der == 0.0); // documented subgradient
}

void test_validation() {
    const std::array<double, 2> consts = {1.0, 2.0};
    const auto status = [&](std::vector<CartesianInstr> ins, uint32_t regs, uint32_t out, size_t inputs) {
        const CartesianTapeView v{ins.data(), ins.size(), consts.data(), consts.size(), regs, out};
        // The C entry points must reject the same tapes without touching memory out of bounds.
        const std::vector<double> x(inputs, 0.5);
        const TapeStatus s = validate_tape(v, inputs);
        CHECK(cartesian_applicate_validate_tape(&v, inputs) == static_cast<int32_t>(s));
        double val = 0.0;
        double der = 0.0;
        if (inputs > 0) {
            cartesian_applicate_eval_dual(&v, x.data(), inputs, 0, &val, &der);
            CHECK(std::isnan(val) == (s != TapeStatus::Ok));
        }
        CHECK(std::isnan(cartesian_applicate_eval_scalar(&v, x.data(), inputs)) == (s != TapeStatus::Ok));
        return s;
    };
    const CartesianInstr load{OP_LOAD_INPUT, 0, 0, 0, 0, 0, 0};
    CHECK(status({load}, 1, 0, 1) == TapeStatus::Ok);
    CHECK(status({}, 1, 0, 1) == TapeStatus::EmptyTape);
    CHECK(status({load}, 0, 0, 1) == TapeStatus::BadRegisterCount);
    CHECK(status({load}, 70000, 0, 1) == TapeStatus::BadRegisterCount);
    CHECK(status({{OP_LOAD_INPUT, 0, 40000, 0, 0, 0, 0}}, 4, 0, 1) == TapeStatus::RegisterOutOfRange);
    CHECK(status({load, {OP_SIN, 0, 1, 9, 0, 0, 0}}, 2, 1, 1) == TapeStatus::RegisterOutOfRange);
    CHECK(status({load, {OP_ADD, 0, 1, 0, 9, 0, 0}}, 2, 1, 1) == TapeStatus::RegisterOutOfRange);
    CHECK(status({{OP_LOAD_INPUT, 0, 0, 0, 0, 1, 0}}, 1, 0, 1) == TapeStatus::InputOutOfRange);
    CHECK(status({{OP_LOAD_CONST, 0, 0, 0, 0, 2, 0}}, 1, 0, 1) == TapeStatus::ConstOutOfRange);
    CHECK(status({load}, 1, 1, 1) == TapeStatus::OutputOutOfRange);
    CHECK(status({load, {200, 0, 1, 0, 0, 0, 0}}, 2, 1, 1) == TapeStatus::UnknownOpcode);
    CHECK(status({load, {17, 0, 1, 0, 0, 0, 0}}, 2, 1, 1) == TapeStatus::UnknownOpcode);
    CHECK(status({load, {OP_ADD, 0, 2, 0, 1, 0, 0}}, 3, 2, 1) == TapeStatus::UninitializedRegister);
    CHECK(status({load}, 2, 1, 1) == TapeStatus::UninitializedRegister);
    CHECK(status({{OP_LOAD_CONST, 0, 0, 0, 0, 0, 0}}, 1, 0, 0) == TapeStatus::Ok);

    CHECK(cartesian_applicate_validate_tape(nullptr, 1) == CARTESIAN_TAPE_NULL_POINTER);
    const CartesianTapeView null_instrs{nullptr, 3, nullptr, 0, 1, 0};
    CHECK(cartesian_applicate_validate_tape(&null_instrs, 1) == CARTESIAN_TAPE_NULL_POINTER);
    CHECK(std::isnan(cartesian_applicate_eval_scalar(nullptr, nullptr, 0)));

    const OwnedTape identity([](TapeBuilder& b) { return b.input(0); });
    const CartesianTapeView view = identity;
    CHECK(std::isnan(cartesian_applicate_eval_scalar(&view, nullptr, 1)));
    const double x = 2.0;
    double val = 0.0;
    double der = 0.0;
    cartesian_applicate_eval_dual(&view, &x, 1, 1, &val, &der); // derivative index past the inputs
    CHECK(std::isnan(val) && std::isnan(der));
    cartesian_applicate_eval_dual(&view, &x, 1, 0, nullptr, &der);
    CHECK(der == 1.0);

    // Yoshida-4 with a potential that reads input 1 (compiled for the wrong variable order).
    const OwnedTape wrong_input([](TapeBuilder& b) { return sq(b.input(1)); });
    const OwnedTape kinetic([](TapeBuilder& b) { return half_sum_of_squares(b, 1); });
    const CartesianTapeView bad = wrong_input;
    const CartesianTapeView good = kinetic;
    const SymplecticSummary s = cartesian_applicate_yoshida4(&good, &bad, 1.0, 0.0, 0.01, 10);
    CHECK(std::isnan(s.final_q) && std::isnan(s.max_energy_drift) && s.steps_executed == 0);
    CHECK(std::isnan(cartesian_applicate_yoshida4(&good, nullptr, 1.0, 0.0, 0.01, 10).final_q));
    CHECK(std::isnan(cartesian_applicate_yoshida4(&good, &good, 1.0, 0.0, kNan, 10).final_q));
    CHECK(throws<std::invalid_argument>([&] { TapeEvaluator<double, 1>(bad, 1); }));
}

void test_large_and_batch() {
    // 700 registers exceeds the 256-register stack file.
    const OwnedTape chain([](TapeBuilder& b) {
        Expr s = b.input(0);
        for (int i = 0; i < 699; ++i) s = s + b.input(1);
        return s;
    });
    CHECK(static_cast<CartesianTapeView>(chain).num_regs > 256);
    CHECK_NEAR(scalar(chain, {1.0, 0.5}), 1.0 + 699 * 0.5, 1e-12);
    CHECK_NEAR(dual(chain, {1.0, 0.5}, 1).der, 699.0, 1e-12);

    // Batch evaluation agrees bit for bit with one-at-a-time evaluation, including the tail.
    const OwnedTape f([](TapeBuilder& b) {
        const Expr x = b.input(0);
        const Expr y = b.input(1);
        return max(sin(x) * y, sq(y) / (sq(x) + 1.0)) - sqrt(x);
    });
    constexpr size_t n = 19;
    std::vector<double> in(2 * n);
    for (size_t i = 0; i < n; ++i) {
        in[i] = 0.37 * static_cast<double>(i) - 1.0; // the first points give NaN from sqrt
        in[n + i] = 1.5 - 0.2 * static_cast<double>(i);
    }
    std::vector<double> out(n);
    eval_scalar_batch(f, 2, in, out);
    for (size_t i = 0; i < n; ++i) {
        const double one = scalar(f, {in[i], in[n + i]});
        CHECK(out[i] == one || (std::isnan(out[i]) && std::isnan(one)));
    }
    CHECK(std::isnan(out[0]) && !std::isnan(out[n - 1]));
    CHECK(throws<std::invalid_argument>([&] { eval_scalar_batch(f, 3, in, out); }));
}

} // namespace

int main() {
    test_opcodes_and_derivatives();
    test_nan_rule();
    test_derivative_edge_points();
    test_validation();
    test_large_and_batch();
    return finish("applicate tape VM");
}
