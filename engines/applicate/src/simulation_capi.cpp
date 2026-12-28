#include "cartesian/simulation_capi.hpp"

#include "cartesian/field_system.hpp"
#include "cartesian/ode_system.hpp"
#include "cartesian/simulation.hpp"

#include <algorithm>
#include <cstring>
#include <limits>
#include <memory>
#include <new>
#include <span>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

using namespace cartesian::applicate;

// The C interface hands the bits on as they are.
static_assert(uint32_t{CARTESIAN_WARNING_STIFF} == uint32_t{kStiff} && uint32_t{CARTESIAN_WARNING_ILL_POSED} == uint32_t{kIllPosed} &&
              uint32_t{CARTESIAN_WARNING_BOUNDARY} == uint32_t{kBoundary} &&
              uint32_t{CARTESIAN_WARNING_DEGENERATE} == uint32_t{kDegenerate} &&
              uint32_t{CARTESIAN_WARNING_FIXED_STEP} == uint32_t{kFixedStep} &&
              uint32_t{CARTESIAN_WARNING_SLOW} == uint32_t{kSlowProgress});

struct CartesianSim {
    CartesianSim(std::unique_ptr<Problem> problem, std::vector<double> y0, double t0, double t_end, SimulationOptions options)
        : run(std::move(problem), std::move(y0), t0, t_end, std::move(options)) {}
    Simulation run;
    std::string refusal; // why the last call was refused
};

namespace {

void write_error(CartesianSimError* out, int32_t status, size_t index, const char* message) noexcept {
    if (out == nullptr) {
        return;
    }
    out->status = status;
    out->index = static_cast<uint32_t>(std::min<size_t>(index, std::numeric_limits<uint32_t>::max()));
    std::strncpy(out->message, message, sizeof out->message - 1);
    out->message[sizeof out->message - 1] = '\0';
}

/// Run `body`, translate exceptions into a status and describe them in `error`.
template <class F>
int32_t guarded(CartesianSimError* error, F&& body) noexcept {
    write_error(error, CARTESIAN_OK, 0, "");
    try {
        body();
        return CARTESIAN_OK;
    } catch (const DefinitionError& e) {
        write_error(error, e.status(), e.index(), e.what());
        return e.status();
    } catch (const std::invalid_argument& e) {
        write_error(error, CARTESIAN_INVALID_ARGUMENT, 0, e.what());
        return CARTESIAN_INVALID_ARGUMENT;
    } catch (const std::bad_alloc&) {
        write_error(error, CARTESIAN_INTERNAL_ERROR, 0, "not enough memory");
    } catch (const std::length_error&) {
        write_error(error, CARTESIAN_INTERNAL_ERROR, 0, "not enough memory");
    } catch (...) {
        write_error(error, CARTESIAN_INTERNAL_ERROR, 0, "unexpected error");
    }
    return CARTESIAN_INTERNAL_ERROR;
}

/// The same for a call on an existing simulation, which keeps the message.
template <class F>
int32_t on(CartesianSim* sim, F&& body) noexcept {
    if (sim == nullptr) {
        return CARTESIAN_INVALID_ARGUMENT;
    }
    CartesianSimError error{};
    const int32_t status = guarded(&error, [&] { body(*sim); });
    guarded(nullptr, [&] { sim->refusal = error.message; });
    return status;
}

void need(bool ok, const char* what) {
    if (!ok) {
        throw std::invalid_argument(what);
    }
}

template <class T>
std::span<const T> list(const T* data, size_t count, const char* what) {
    need(data != nullptr || count == 0, what);
    return {data, count};
}

SimulationOptions convert(const CartesianSimOptions* in, size_t unknowns) {
    SimulationOptions o;
    if (in == nullptr) {
        return o;
    }
    o.method = static_cast<Method>(in->method);
    o.output = static_cast<OutputMode>(in->output_mode);
    o.rel_tol = in->rel_tol;
    o.abs_tol = in->abs_tol;
    if (in->abs_tol_each != nullptr) {
        o.abs_tol_each.assign(in->abs_tol_each, in->abs_tol_each + unknowns);
    }
    o.output_interval = in->output_interval;
    o.first_step = in->first_step;
    o.max_step = in->max_step;
    o.fixed_step = in->fixed_step;
    o.growth_limit = in->growth_limit;
    o.buffer_bytes = in->buffer_bytes;
    o.event_samples = in->event_samples;
    return o;
}

std::unique_ptr<FieldSystem> make_field(const CartesianFieldDefinition& d) {
    const auto equations = list(d.equations, d.num_fields, "the list of equations is missing");
    // A tape addresses at most 65536 registers, so more fields could not be used together; this bounds the products.
    need(d.num_fields <= 65536, "too many fields");
    const auto sides = list(d.boundaries, 6 * d.num_fields, "the list of boundaries is missing");
    const auto parameters = list(d.parameters, d.num_parameters, "the list of parameters is missing");
    FieldGrid grid;
    grid.dimension = d.dimension;
    std::vector<FieldBoundary> boundaries(d.num_fields);
    for (size_t a = 0; a < 3; ++a) {
        need(d.nodes[a] <= std::numeric_limits<size_t>::max(), "the grid is too large for this machine");
        grid.nodes[a] = static_cast<size_t>(d.nodes[a]);
        grid.origin[a] = d.origin[a];
        grid.length[a] = d.length[a];
        for (size_t f = 0; f < d.num_fields; ++f) {
            boundaries[f][a] = {static_cast<Boundary>(sides[6 * f + 2 * a]), static_cast<Boundary>(sides[6 * f + 2 * a + 1])};
        }
    }
    std::span<const CartesianTapeView> fluxes;
    if (d.fluxes != nullptr) {
        need(d.dimension <= 3, "the dimension of the grid must be 1, 2 or 3");
        fluxes = {d.fluxes, d.num_fields * d.dimension};
    }
    return std::make_unique<FieldSystem>(grid, equations, boundaries, parameters, fluxes);
}

void write_estimate(CartesianSimEstimate* out, const Estimate& e) noexcept {
    *out = {e.unknowns, e.memory_bytes, e.output_bytes, e.saved_bytes, e.row_bytes, e.rhs_per_step, e.instructions_per_rhs, e.jacobian_entries, e.bandwidth,
            e.factor_operations};
}

int32_t read(CartesianSim* sim, double* out, size_t max_rows, size_t* rows_read, bool events) noexcept {
    if (rows_read != nullptr) {
        *rows_read = 0;
    }
    return on(sim, [&](CartesianSim& s) {
        need(rows_read != nullptr && (out != nullptr || max_rows == 0), "a buffer and a place for the number of rows are needed");
        const size_t rows = std::min(max_rows, events ? s.run.events_available() : s.run.rows_available());
        const std::span<double> to(out, rows * (s.run.size() + (events ? 2 : 1)));
        *rows_read = events ? s.run.read_events(to) : s.run.read_rows(to);
    });
}

} // namespace

extern "C" {

void cartesian_sim_default_options(CartesianSimOptions* options) {
    if (options == nullptr) {
        return;
    }
    const SimulationOptions d;
    *options = {static_cast<int32_t>(d.method), static_cast<int32_t>(d.output), d.rel_tol, d.abs_tol, nullptr, d.output_interval,
                d.first_step, d.max_step, d.fixed_step, d.growth_limit, d.buffer_bytes, d.event_samples, 0};
}

int32_t cartesian_ode_create(const CartesianOdeDefinition* definition, const CartesianSimOptions* options, CartesianSim** out,
                             CartesianSimError* error) {
    return guarded(error, [&] {
        need(out != nullptr, "a place for the simulation is needed");
        *out = nullptr;
        need(definition != nullptr, "the definition is missing");
        const CartesianOdeDefinition& d = *definition;
        const auto equations = list(d.equations, d.num_equations, "the list of equations is missing");
        const auto parameters = list(d.parameters, d.num_parameters, "the list of parameters is missing");
        const auto events = list(d.events, d.num_events, "the list of events is missing");
        const auto rules = list(d.event_rules, d.num_events, "the list of event rules is missing");
        const auto y0 = list(d.initial_values, d.num_equations, "the initial values are missing");
        std::vector<EventRule> converted;
        for (const CartesianEventRule& r : rules) {
            converted.push_back({r.direction, r.stop != 0});
        }
        auto system = std::make_unique<TapeSystem>(equations, parameters, events, converted);
        *out = new CartesianSim(std::move(system), {y0.begin(), y0.end()}, d.t_start, d.t_end, convert(options, d.num_equations));
    });
}

int32_t cartesian_field_create(const CartesianFieldDefinition* definition, const CartesianSimOptions* options, CartesianSim** out,
                               CartesianSimError* error) {
    return guarded(error, [&] {
        need(out != nullptr, "a place for the simulation is needed");
        *out = nullptr;
        need(definition != nullptr, "the definition is missing");
        const CartesianFieldDefinition& d = *definition;
        auto system = make_field(d);
        need((d.initial_expressions == nullptr) != (d.initial_values == nullptr),
             "either initial expressions or initial values are needed");
        const size_t n = system->size();
        std::vector<double> y0 = (d.initial_values != nullptr)
                                     ? std::vector<double>(d.initial_values, d.initial_values + n)
                                     : system->sample({d.initial_expressions, d.num_fields}, d.t_start);
        if (const auto bad = std::find_if(y0.begin(), y0.end(), [](double v) { return !std::isfinite(v); }); bad != y0.end()) {
            throw std::invalid_argument("the initial value of " + system->describe(static_cast<size_t>(bad - y0.begin())) +
                                        " is not a finite number");
        }
        *out = new CartesianSim(std::move(system), std::move(y0), d.t_start, d.t_end, convert(options, n));
    });
}

void cartesian_sim_destroy(CartesianSim* sim) { delete sim; }

int32_t cartesian_field_estimate(const CartesianFieldDefinition* definition, const CartesianSimOptions* options,
                                 CartesianSimEstimate* out, CartesianSimError* error) {
    return guarded(error, [&] {
        need(definition != nullptr && out != nullptr, "definition and result are needed");
        write_estimate(out, Simulation::estimate(*make_field(*definition), convert(options, 0)));
    });
}

int32_t cartesian_sim_estimate(const CartesianSim* sim, CartesianSimEstimate* out) {
    if (sim == nullptr || out == nullptr) {
        return CARTESIAN_INVALID_ARGUMENT;
    }
    write_estimate(out, sim->run.estimate());
    return CARTESIAN_OK;
}

int32_t cartesian_sim_run(CartesianSim* sim, uint64_t max_steps, int32_t* run_state) {
    return on(sim, [&](CartesianSim& s) {
        need(run_state != nullptr, "a place for the run state is needed");
        *run_state = static_cast<int32_t>(s.run.run(max_steps));
    });
}

void cartesian_sim_cancel(CartesianSim* sim) {
    if (sim != nullptr) {
        sim->run.cancel();
    }
}

int32_t cartesian_sim_progress(const CartesianSim* sim, CartesianSimProgress* out) {
    if (sim == nullptr || out == nullptr) {
        return CARTESIAN_INVALID_ARGUMENT;
    }
    const Progress p = sim->run.progress();
    *out = {p.t, p.t_start, p.t_end, p.step, p.step_limit, p.counters.steps, p.counters.rejected, p.counters.rhs,
            p.counters.jacobians, p.counters.factorizations, p.counters.limited_steps};
    return CARTESIAN_OK;
}

uint32_t cartesian_sim_warnings(const CartesianSim* sim) {
    return (sim == nullptr) ? 0 : sim->run.progress().warnings;
}

const char* cartesian_sim_message(const CartesianSim* sim) {
    if (sim == nullptr) {
        return "no simulation";
    }
    return sim->refusal.empty() ? sim->run.message().c_str() : sim->refusal.c_str();
}

size_t cartesian_sim_size(const CartesianSim* sim) { return (sim == nullptr) ? 0 : sim->run.size(); }

double cartesian_sim_time(const CartesianSim* sim) {
    return (sim == nullptr) ? std::numeric_limits<double>::quiet_NaN() : sim->run.time();
}

int32_t cartesian_sim_state(const CartesianSim* sim, size_t first, size_t count, double* out) {
    if (sim == nullptr || (out == nullptr && count != 0) || first > sim->run.size() || count > sim->run.size() - first) {
        return CARTESIAN_INVALID_ARGUMENT;
    }
    std::copy_n(sim->run.state().data() + first, count, out);
    return CARTESIAN_OK;
}

size_t cartesian_sim_rows_available(const CartesianSim* sim) { return (sim == nullptr) ? 0 : sim->run.rows_available(); }

int32_t cartesian_sim_read_rows(CartesianSim* sim, double* out, size_t max_rows, size_t* rows_read) {
    return read(sim, out, max_rows, rows_read, false);
}

size_t cartesian_sim_events_available(const CartesianSim* sim) { return (sim == nullptr) ? 0 : sim->run.events_available(); }

int32_t cartesian_sim_read_events(CartesianSim* sim, double* out, size_t max_rows, size_t* rows_read) {
    return read(sim, out, max_rows, rows_read, true);
}

int32_t cartesian_sim_set_end(CartesianSim* sim, double t_end) {
    return on(sim, [&](CartesianSim& s) { s.run.set_end(t_end); });
}

int32_t cartesian_sim_set_state(CartesianSim* sim, double t, const double* values, size_t count) {
    return on(sim, [&](CartesianSim& s) { s.run.set_state(t, list(values, count, "the values are missing")); });
}

int32_t cartesian_sim_set_parameters(CartesianSim* sim, const double* values, size_t count) {
    return on(sim, [&](CartesianSim& s) { s.run.set_parameters(list(values, count, "the values are missing")); });
}

int32_t cartesian_sim_save(const CartesianSim* sim, uint8_t* out, size_t capacity, size_t* size) {
    if (sim == nullptr || size == nullptr) {
        return CARTESIAN_INVALID_ARGUMENT;
    }
    *size = 0;
    return guarded(nullptr, [&] {
        *size = sim->run.save_to(nullptr);
        if (out != nullptr) {
            need(capacity >= *size, "the buffer is too small");
            sim->run.save_to(out);
        }
    });
}

int32_t cartesian_sim_load(CartesianSim* sim, const uint8_t* data, size_t size) {
    return on(sim, [&](CartesianSim& s) { s.run.load(list(data, size, "the data are missing")); });
}

} // extern "C"
