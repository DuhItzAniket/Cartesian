#include "cartesian/symplectic.hpp"

extern "C" {

double cartesian_applicate_eval_scalar(const CartesianTapeView* tape, const double* inputs, size_t num_inputs) {
    return cartesian::applicate::eval_scalar(*tape, std::span<const double>(inputs, num_inputs));
}

void cartesian_applicate_eval_dual(
    const CartesianTapeView* tape,
    const double* inputs,
    size_t num_inputs,
    size_t deriv_idx,
    double* out_val,
    double* out_der) {
    const auto d = cartesian::applicate::eval_dual(*tape, std::span<const double>(inputs, num_inputs), deriv_idx);
    *out_val = d.val;
    *out_der = d.der;
}

SymplecticSummary cartesian_applicate_yoshida4(
    const CartesianTapeView* kinetic_p_tape,
    const CartesianTapeView* potential_q_tape,
    double q0,
    double p0,
    double dt,
    uint64_t steps) {
    return cartesian::applicate::integrate_yoshida4(*kinetic_p_tape, *potential_q_tape, q0, p0, dt, steps);
}

} // extern "C"
