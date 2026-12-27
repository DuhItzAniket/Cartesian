#pragma once

#include "cartesian/abi.hpp"

extern "C" {

/// Christoffel symbols of a metric given by SSA tapes of the coordinates (see `TapeMetric`).
/// `components` points to 10 tapes in the order (00, 01, 02, 03, 11, 12, 13, 22, 23, 33); a tape
/// with num_instrs == 0 is an identically vanishing component. `out_gamma` receives 64 doubles,
/// Gamma^mu_{alpha beta} at index 16 mu + 4 alpha + beta.
/// Returns 0 on success, 1 for null or malformed arguments, 2 if the metric is singular at x.
int cartesian_spissitude_christoffel_tape(
    const CartesianTapeView* components,
    const double* x,
    double* out_gamma);

} // extern "C"
