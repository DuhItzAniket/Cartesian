#pragma once

#include "cartesian/applicate_capi.hpp"

/// C interface for simulations defined at run time: systems of differential equations and field equations given as
/// tapes. See docs/SIMULATION.md for the order of calls and cartesian/simulation.hpp for the methods.
///
/// All arrays and tapes of a definition are copied; they may be released after the call. No function throws. Every
/// function accepts null pointers and then returns CARTESIAN_INVALID_ARGUMENT, NaN or 0. Functions returning
/// int32_t return a CartesianStatus. A simulation may be used by one thread at a time; only `cartesian_sim_cancel`,
/// `cartesian_sim_progress` and `cartesian_sim_warnings` may be called while another thread is in `cartesian_sim_run`.
extern "C" {

struct CartesianSim; // opaque

enum CartesianRunState : int32_t {
    CARTESIAN_RUN_READY = 0,          // not finished; call run again
    CARTESIAN_RUN_FINISHED = 1,       // end time reached
    CARTESIAN_RUN_EVENT = 2,          // stopped at an event; run again to continue behind it
    CARTESIAN_RUN_OUTPUT_FULL = 3,    // read rows or events, then run again
    CARTESIAN_RUN_CANCELLED = 4,      // run again to continue
    // Failures. The state is the last valid one; `cartesian_sim_message` explains the reason.
    CARTESIAN_RUN_STEP_TOO_SMALL = 5, // the tolerance cannot be met beyond the current time
    CARTESIAN_RUN_BLOW_UP = 6,        // the solution grows without bound, or beyond the given limit
    CARTESIAN_RUN_UNDEFINED = 7,      // the right-hand side is not a finite number
    CARTESIAN_RUN_UNSTABLE_STEP = 8,  // the fixed step exceeds the stability limit
    CARTESIAN_RUN_OUT_OF_MEMORY = 9
};

enum CartesianSimMethod : int32_t {
    CARTESIAN_METHOD_EXPLICIT_54 = 0,    // Dormand-Prince, order 5
    CARTESIAN_METHOD_IMPLICIT_RADAU5 = 1 // Radau IIA, order 5, for stiff systems; not for field equations
};

enum CartesianOutputMode : int32_t {
    CARTESIAN_OUTPUT_NONE = 0,
    CARTESIAN_OUTPUT_EVERY_STEP = 1,
    CARTESIAN_OUTPUT_INTERVAL = 2 // rows at start + k * output_interval
};

enum CartesianBoundary : int32_t {
    CARTESIAN_BOUNDARY_PERIODIC = 0,
    CARTESIAN_BOUNDARY_FIXED = 1,     // keeps the initial value
    CARTESIAN_BOUNDARY_ZERO_FLUX = 2, // zero derivative across the boundary; with fluxes, zero flux through it
    CARTESIAN_BOUNDARY_OUTFLOW = 3    // for transport that leaves the grid
};

/// Bits of `cartesian_sim_warnings`. A run without warnings can still be wrong. All but the last stay set.
enum CartesianSimWarning : uint32_t {
    CARTESIAN_WARNING_STIFF = 1,       // system of equations: the implicit method will need fewer steps
    CARTESIAN_WARNING_ILL_POSED = 2,   // field: the shortest waves grow fastest, so the result depends on the grid
    CARTESIAN_WARNING_BOUNDARY = 4,    // field: transport is reflected at an end or enters through an outflow end
    CARTESIAN_WARNING_DEGENERATE = 8,  // field: diffusion vanishes where the solution does; use a flux
    CARTESIAN_WARNING_FIXED_STEP = 16, // the fixed step is too long: unstable or very inaccurate
    CARTESIAN_WARNING_SLOW = 32        // more than ten million further steps at the present pace
};

struct CartesianSimOptions {
    int32_t method;
    int32_t output_mode;
    double rel_tol;
    double abs_tol;
    const double* abs_tol_each; // one value per unknown, or null
    double output_interval;
    double first_step;     // 0: automatic
    double max_step;       // 0: a thousandth of the run if the equations contain t or there are events, otherwise none
    double fixed_step;     // 0: adaptive
    double growth_limit;   // 0: none
    uint64_t buffer_bytes; // run pauses when unread output exceeds this
    uint32_t event_samples;
    uint32_t reserved; // 0
};

/// direction along the run: +1 upward, -1 downward, 0 both. stop: 0 record only, 1 end the run at the crossing.
struct CartesianEventRule {
    int32_t direction;
    int32_t stop;
};

/// y' = f(t, y, p). Inputs of every tape: t, y_0 ... y_{n-1}, p_0 ... p_{m-1}.
struct CartesianOdeDefinition {
    const CartesianTapeView* equations;
    size_t num_equations;
    const double* initial_values; // one per equation
    const double* parameters;
    size_t num_parameters;
    const CartesianTapeView* events;
    const CartesianEventRule* event_rules;
    size_t num_events;
    double t_start;
    double t_end;
};

/// u_t = F + G1_x + G2_y + G3_z for one or several fields, with optional fluxes G. Inputs of every tape: t, x, y, z; for every field u, u_x, u_y, u_z, u_xx, u_yy,
/// u_zz, u_xy, u_xz, u_yz; then the parameters. A flux must not read second derivatives. The unknowns are ordered field by field with x fastest.
struct CartesianFieldDefinition {
    const CartesianTapeView* equations;
    const CartesianTapeView* fluxes; // null, or for every field one per axis: num_fields * dimension
    size_t num_fields;
    const int32_t* boundaries; // six CartesianBoundary per field: x low, x high, y low, y high, z low, z high
    const double* parameters;
    size_t num_parameters;
    /// One of the two is null: tapes with the same inputs that read no field, or one value per unknown.
    const CartesianTapeView* initial_expressions;
    const double* initial_values;
    uint64_t nodes[3]; // 1 for axes beyond the dimension
    double origin[3];
    double length[3];
    double t_start;
    double t_end;
    uint32_t dimension; // 1, 2 or 3
    uint32_t reserved;  // 0
};

/// Why a definition was refused. `index` is the position of the faulty tape in its list, or 0.
struct CartesianSimError {
    int32_t status;
    uint32_t index;
    char message[248]; // UTF-8, ends with 0
};

struct CartesianSimEstimate {
    uint64_t unknowns;
    double memory_bytes;         // equations and method
    double output_bytes;         // in addition, at most, for unread rows
    double saved_bytes;          // a saved state without unread rows and events
    double row_bytes;            // one output row
    double evaluations_per_step; // of the right-hand side
    double instructions_per_evaluation;
    uint64_t jacobian_entries; // implicit method, otherwise 0; likewise the next two
    uint64_t bandwidth;
    double factor_operations; // multiplications per step for the factorizations
};

struct CartesianSimProgress {
    double t;
    double t_start;
    double t_end;
    double step;       // size of the last accepted step
    double step_limit; // stability limit of a field equation, otherwise infinity
    uint64_t steps;
    uint64_t rejected;
    uint64_t evaluations;
    uint64_t jacobians;
    uint64_t factorizations;
    uint64_t limited_steps; // steps whose size was set by the stability limit
};

/// Explicit method, tolerances 1e-6 and 1e-9, a row for every step, 64 MiB of output buffer.
void cartesian_sim_default_options(CartesianSimOptions* options);

/// Check a definition and create the simulation. `options` null means the default; `error` may be null. No memory of
/// the size of the matrices is allocated before the first run, so the estimate can be read first.
int32_t cartesian_ode_create(
    const CartesianOdeDefinition* definition, const CartesianSimOptions* options, CartesianSim** out, CartesianSimError* error);
int32_t cartesian_field_create(
    const CartesianFieldDefinition* definition, const CartesianSimOptions* options, CartesianSim** out, CartesianSimError* error);
void cartesian_sim_destroy(CartesianSim* sim);

/// Estimate for a field equation without creating it; initial values and `abs_tol_each` are not read.
int32_t cartesian_field_estimate(const CartesianFieldDefinition* definition, const CartesianSimOptions* options,
                                 CartesianSimEstimate* out, CartesianSimError* error);
int32_t cartesian_sim_estimate(const CartesianSim* sim, CartesianSimEstimate* out);

/// Advance by at most `max_steps` steps (0: no limit) and write the CartesianRunState. The result does not depend on
/// how a run is divided into calls. Returns CARTESIAN_OK also if the run ends with a failure state.
int32_t cartesian_sim_run(CartesianSim* sim, uint64_t max_steps, int32_t* run_state);
/// Make the active or, if none is active, the next call of run return soon.
void cartesian_sim_cancel(CartesianSim* sim);
int32_t cartesian_sim_progress(const CartesianSim* sim, CartesianSimProgress* out);
uint32_t cartesian_sim_warnings(const CartesianSim* sim);
/// Explanation of the last failure or refused call; never null, valid until the next call.
const char* cartesian_sim_message(const CartesianSim* sim);

size_t cartesian_sim_size(const CartesianSim* sim); // number of unknowns
double cartesian_sim_time(const CartesianSim* sim);
/// Copy `count` unknowns of the current state starting at `first`.
int32_t cartesian_sim_state(const CartesianSim* sim, size_t first, size_t count, double* out);
/// Unread rows (t and all unknowns: size + 1 numbers) and events (t, index of the event, all unknowns: size + 2). `read`
/// copies at most `max_rows` rows, removes them, and writes their number.
size_t cartesian_sim_rows_available(const CartesianSim* sim);
int32_t cartesian_sim_read_rows(CartesianSim* sim, double* out, size_t max_rows, size_t* rows_read);
size_t cartesian_sim_events_available(const CartesianSim* sim);
int32_t cartesian_sim_read_events(CartesianSim* sim, double* out, size_t max_rows, size_t* rows_read);

int32_t cartesian_sim_set_end(CartesianSim* sim, double t_end);
/// Replace the state at a time between the current one and the end; `count` must be the number of unknowns.
int32_t cartesian_sim_set_state(CartesianSim* sim, double t, const double* values, size_t count);
int32_t cartesian_sim_set_parameters(CartesianSim* sim, const double* values, size_t count);

/// Write the state of the run into `out` and its length into `size`. With `out` null only the length is written; if
/// `capacity` is too small the call fails. Neither needs further memory. A simulation created with the same equations and options continues from
/// `load` with identical results on the same build of the program.
int32_t cartesian_sim_save(const CartesianSim* sim, uint8_t* out, size_t capacity, size_t* size);
int32_t cartesian_sim_load(CartesianSim* sim, const uint8_t* data, size_t size);

} // extern "C"
