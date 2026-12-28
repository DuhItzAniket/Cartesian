// Tests of the C interface for simulations: the order of calls an application uses, null and malformed arguments,
// and cancelling from another thread.

#include "cartesian/field_system.hpp"
#include "cartesian/simulation_capi.hpp"
#include "tape_builder.hpp"
#include "test_support.hpp"

#include <array>
#include <atomic>
#include <cmath>
#include <cstring>
#include <iostream>
#include <limits>
#include <numbers>
#include <string>
#include <vector>
#ifndef __EMSCRIPTEN__
#include <thread>
#endif

using namespace cartesian::applicate;
using namespace cartesian::applicate::testing;

namespace {

/// Harmonic oscillator with frequency p: y0' = y1, y1' = -p^2 y0. Event: y0 = 0.
struct Oscillator {
    TapeList f, g;
    std::array<double, 2> y0 = {1.0, 0.0};
    double frequency = 2.0;
    CartesianEventRule rule = {-1, 0};
    CartesianOdeDefinition d{};
    CartesianSimOptions o{};
    Oscillator() {
        f.add([](TapeBuilder& b) { return b.input(2); });
        f.add([](TapeBuilder& b) { return -(sq(b.input(3)) * b.input(1)); });
        g.add([](TapeBuilder& b) { return b.input(1); });
        d = {f.views().data(), 2, y0.data(), &frequency, 1, g.views().data(), &rule, 1, 0.0, 10.0};
        cartesian_sim_default_options(&o);
        o.rel_tol = 1e-10;
        o.abs_tol = 1e-10;
        o.output_mode = CARTESIAN_OUTPUT_INTERVAL;
        o.output_interval = 0.1;
    }
    [[nodiscard]] CartesianSim* create() const {
        CartesianSim* s = nullptr;
        CartesianSimError e;
        const int32_t status = cartesian_ode_create(&d, &o, &s, &e);
        CHECK(status == CARTESIAN_OK && e.status == CARTESIAN_OK && e.message[0] == '\0');
        return s;
    }
};

void test_ode() {
    Oscillator osc;
    CartesianSim* s = osc.create();
    CartesianSimEstimate e;
    CHECK(cartesian_sim_estimate(s, &e) == CARTESIAN_OK && e.unknowns == 2 && e.row_bytes == 24.0 && e.memory_bytes > 0.0);
    CHECK(cartesian_sim_size(s) == 2 && cartesian_sim_time(s) == 0.0);

    // Slices with a saved state in the middle, continued by a second object.
    int32_t state = -1;
    CHECK(cartesian_sim_run(s, 10, &state) == CARTESIAN_OK && state == CARTESIAN_RUN_READY);
    CartesianSimProgress p;
    CHECK(cartesian_sim_progress(s, &p) == CARTESIAN_OK && p.steps == 10 && p.t > 0.0 && p.t_end == 10.0 && p.step > 0.0);
    CHECK(std::isinf(p.step_limit));
    size_t size = 0;
    CHECK(cartesian_sim_save(s, nullptr, 0, &size) == CARTESIAN_OK && size > 0);
    std::vector<uint8_t> bytes(size);
    CHECK(cartesian_sim_save(s, bytes.data(), size - 1, &size) == CARTESIAN_INVALID_ARGUMENT && size == bytes.size());
    CHECK(cartesian_sim_save(s, bytes.data(), bytes.size(), &size) == CARTESIAN_OK);
    CartesianSim* t = osc.create();
    CHECK(cartesian_sim_load(t, bytes.data(), size) == CARTESIAN_OK);
    CHECK(cartesian_sim_load(t, bytes.data(), size - 8) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(std::string(cartesian_sim_message(t)).find("saved state") != std::string::npos);
    for (CartesianSim* sim : {s, t}) {
        CHECK(cartesian_sim_run(sim, 0, &state) == CARTESIAN_OK && state == CARTESIAN_RUN_FINISHED);
        CHECK(std::strlen(cartesian_sim_message(sim)) == 0);
        CHECK(cartesian_sim_rows_available(sim) == 101);
    }
    std::vector<double> a(3 * 101), b(3 * 101);
    size_t rows = 0;
    CHECK(cartesian_sim_read_rows(s, a.data(), 40, &rows) == CARTESIAN_OK && rows == 40);
    CHECK(cartesian_sim_read_rows(s, a.data() + 120, 1000 - 939, &rows) == CARTESIAN_OK && rows == 61);
    CHECK(cartesian_sim_read_rows(t, b.data(), 101, &rows) == CARTESIAN_OK && rows == 101);
    CHECK(std::memcmp(a.data(), b.data(), a.size() * sizeof(double)) == 0);
    for (size_t i = 0; i < 101; ++i) {
        CHECK_NEAR(a[3 * i + 1], std::cos(2.0 * a[3 * i]), 1e-8);
    }
    CHECK(cartesian_sim_events_available(s) == 3); // cos(2 t) falls through zero at pi/4 + k pi
    std::array<double, 12> events{};
    CHECK(cartesian_sim_read_events(s, events.data(), 3, &rows) == CARTESIAN_OK && rows == 3);
    CHECK_NEAR(events[4], 1.25 * std::numbers::pi, 1e-8);
    CHECK(cartesian_sim_events_available(s) == 0);

    // Change parameter, state and end.
    const double slow = 1.0;
    const std::array<double, 2> restart = {0.0, 1.0};
    CHECK(cartesian_sim_set_end(s, 11.0) == CARTESIAN_OK);
    CHECK(cartesian_sim_set_parameters(s, &slow, 1) == CARTESIAN_OK);
    CHECK(cartesian_sim_set_state(s, 10.0, restart.data(), 2) == CARTESIAN_OK);
    CHECK(cartesian_sim_run(s, 0, &state) == CARTESIAN_OK && state == CARTESIAN_RUN_FINISHED);
    double y = 0.0;
    CHECK(cartesian_sim_state(s, 0, 1, &y) == CARTESIAN_OK);
    CHECK_NEAR(y, std::sin(1.0), 1e-9);
    CHECK(cartesian_sim_state(s, 1, 2, &y) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_sim_state(s, 3, 0, &y) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_sim_set_end(s, 5.0) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(std::strlen(cartesian_sim_message(s)) > 0);
    cartesian_sim_cancel(s);
    CHECK(cartesian_sim_set_end(s, 12.0) == CARTESIAN_OK);
    CHECK(cartesian_sim_run(s, 0, &state) == CARTESIAN_OK && state == CARTESIAN_RUN_CANCELLED);
    cartesian_sim_destroy(s);
    cartesian_sim_destroy(t);
}

void test_field() {
    TapeList f, start;
    f.add([](TapeBuilder& b) { return b.input(field_parameter(1, 0)) * b.input(field_input(0, FieldSlot::XX)); });
    start.add([](TapeBuilder& b) { return sin(b.input(1)); });
    const std::array<int32_t, 6> sides{};
    double diffusivity = 0.5;
    CartesianFieldDefinition d{};
    d.equations = f.views().data();
    d.num_fields = 1;
    d.boundaries = sides.data();
    d.parameters = &diffusivity;
    d.num_parameters = 1;
    d.initial_expressions = start.views().data();
    d.nodes[0] = 64;
    d.nodes[1] = d.nodes[2] = 1;
    d.length[0] = 2.0 * std::numbers::pi;
    d.length[1] = d.length[2] = 1.0;
    d.t_end = 1.0;
    d.dimension = 1;
    CartesianSimError error;
    CartesianSim* s = nullptr;
    CHECK(cartesian_field_create(&d, nullptr, &s, &error) == CARTESIAN_OK);
    int32_t state = -1;
    CHECK(cartesian_sim_run(s, 0, &state) == CARTESIAN_OK && state == CARTESIAN_RUN_FINISHED);
    std::vector<double> u(64);
    CHECK(cartesian_sim_state(s, 0, 64, u.data()) == CARTESIAN_OK);
    CHECK_NEAR(u[16], std::exp(-0.5), 1e-3);
    CHECK(cartesian_sim_warnings(s) == 0);
    CartesianSimProgress p;
    CHECK(cartesian_sim_progress(s, &p) == CARTESIAN_OK && p.step_limit > 0.0 && p.step_limit < 0.1);
    cartesian_sim_destroy(s);

    diffusivity = -0.5; // a warning, not an error
    CHECK(cartesian_field_create(&d, nullptr, &s, &error) == CARTESIAN_OK);
    CHECK(cartesian_sim_run(s, 1, &state) == CARTESIAN_OK);
    CHECK(cartesian_sim_warnings(s) == CARTESIAN_WARNING_ILL_POSED);
    cartesian_sim_destroy(s);
    diffusivity = 0.5;

    // The size of a grid that no machine holds can be asked for without allocating it.
    CartesianFieldDefinition huge = d;
    huge.dimension = 3;
    huge.nodes[0] = huge.nodes[1] = huge.nodes[2] = (sizeof(size_t) == 8) ? 10000 : 400;
    CartesianSimEstimate e;
    CHECK(cartesian_field_estimate(&huge, nullptr, &e, &error) == CARTESIAN_OK);
    CHECK(e.memory_bytes > 13.0 * 8.0 * static_cast<double>(e.unknowns));

    // Refusals with their reasons.
    const auto refused = [&](auto change, const char* reason) {
        CartesianFieldDefinition bad = d;
        change(bad);
        CartesianSim* none = reinterpret_cast<CartesianSim*>(&d);
        const int32_t status = cartesian_field_create(&bad, nullptr, &none, &error);
        CHECK(status != CARTESIAN_OK && none == nullptr && error.status == status);
        CHECK(std::string(error.message).find(reason) != std::string::npos);
    };
    const std::vector<double> nan(64, std::numeric_limits<double>::quiet_NaN());
    refused([](auto& b) { b.initial_expressions = nullptr; }, "initial");
    refused([&](auto& b) { b.initial_values = nan.data(); }, "initial");
    refused([&](auto& b) { b.initial_values = nan.data(); b.initial_expressions = nullptr; }, "field 1 at x = 0 is not a finite");
    refused([&](auto& b) { b.initial_expressions = f.views().data(); }, "must not depend on a field");
    refused([](auto& b) { b.boundaries = nullptr; }, "boundaries");
    refused([](auto& b) { b.num_fields = 0; }, "field");
    refused([](auto& b) { b.num_fields = std::numeric_limits<size_t>::max(); }, "too many fields");
    refused([&](auto& b) { b.fluxes = f.views().data(); }, "flux 1 uses a second derivative");
    refused([](auto& b) { b.nodes[0] = std::numeric_limits<uint64_t>::max(); }, "too large");
    refused([](auto& b) { b.num_parameters = 0; }, "field equation 1: input index out of range");
    refused([](auto& b) { b.t_end = std::numeric_limits<double>::infinity(); }, "finite");
}

void test_null_and_malformed() {
    const Oscillator osc;
    CartesianSim* s = nullptr;
    CartesianSimError e;
    CHECK(cartesian_ode_create(nullptr, nullptr, &s, &e) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_ode_create(&osc.d, nullptr, nullptr, nullptr) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_field_create(nullptr, nullptr, &s, nullptr) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_field_estimate(nullptr, nullptr, nullptr, nullptr) == CARTESIAN_INVALID_ARGUMENT);
    const auto refused = [&](auto change, int32_t status, uint32_t index) {
        CartesianOdeDefinition d = osc.d;
        CartesianSimOptions o = osc.o;
        change(d, o);
        CHECK(cartesian_ode_create(&d, &o, &s, &e) == status && s == nullptr && e.index == index && e.message[0] != '\0');
    };
    refused([](auto& d, auto&) { d.equations = nullptr; }, CARTESIAN_INVALID_ARGUMENT, 0);
    refused([](auto& d, auto&) { d.initial_values = nullptr; }, CARTESIAN_INVALID_ARGUMENT, 0);
    refused([](auto& d, auto&) { d.parameters = nullptr; }, CARTESIAN_INVALID_ARGUMENT, 0);
    refused([](auto& d, auto&) { d.events = nullptr; }, CARTESIAN_INVALID_ARGUMENT, 0);
    refused([](auto& d, auto&) { d.event_rules = nullptr; }, CARTESIAN_INVALID_ARGUMENT, 0);
    refused([](auto& d, auto&) { d.num_equations = 0; }, CARTESIAN_INVALID_ARGUMENT, 0);
    refused([](auto& d, auto&) { d.num_parameters = 0; }, CARTESIAN_TAPE_INPUT_OUT_OF_RANGE, 1);
    refused([](auto&, auto& o) { o.method = 5; }, CARTESIAN_INVALID_ARGUMENT, 0);
    refused([](auto&, auto& o) { o.rel_tol = -1.0; }, CARTESIAN_INVALID_ARGUMENT, 0);
    refused([](auto&, auto& o) { o.output_interval = 0.0; }, CARTESIAN_INVALID_ARGUMENT, 0);
    const CartesianEventRule sideways = {3, 0};
    refused([&](auto& d, auto&) { d.event_rules = &sideways; }, CARTESIAN_INVALID_ARGUMENT, 0);

    int32_t state = 0;
    size_t n = 0;
    double x = 0.0;
    CartesianSimEstimate estimate;
    CartesianSimProgress progress;
    cartesian_sim_default_options(nullptr);
    cartesian_sim_destroy(nullptr);
    cartesian_sim_cancel(nullptr);
    CHECK(cartesian_sim_run(nullptr, 0, &state) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_sim_estimate(nullptr, &estimate) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_sim_progress(nullptr, &progress) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_sim_state(nullptr, 0, 0, &x) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_sim_read_rows(nullptr, &x, 1, &n) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_sim_read_events(nullptr, &x, 1, &n) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_sim_set_end(nullptr, 1.0) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_sim_set_state(nullptr, 0.0, &x, 1) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_sim_set_parameters(nullptr, &x, 1) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_sim_save(nullptr, nullptr, 0, &n) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_sim_load(nullptr, nullptr, 0) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_sim_size(nullptr) == 0 && cartesian_sim_rows_available(nullptr) == 0 && cartesian_sim_events_available(nullptr) == 0);
    CHECK(std::isnan(cartesian_sim_time(nullptr)) && cartesian_sim_warnings(nullptr) == 0);
    CHECK(cartesian_sim_message(nullptr) != nullptr);
    s = osc.create();
    CHECK(cartesian_sim_run(s, 0, nullptr) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_sim_read_rows(s, nullptr, 1, &n) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_sim_read_rows(s, &x, 1, nullptr) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_sim_read_rows(s, nullptr, 0, &n) == CARTESIAN_OK && n == 0);
    CHECK(cartesian_sim_save(s, nullptr, 0, nullptr) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_sim_load(s, nullptr, 8) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_sim_set_state(s, 0.0, nullptr, 2) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_sim_estimate(s, nullptr) == CARTESIAN_INVALID_ARGUMENT);
    CHECK(cartesian_sim_progress(s, nullptr) == CARTESIAN_INVALID_ARGUMENT);
    cartesian_sim_destroy(s);
}

/// Heat equation on 200 nodes with the diffusivity as a parameter.
struct Field {
    TapeList f, start;
    std::array<int32_t, 6> sides{};
    double diffusivity = 0.5;
    CartesianFieldDefinition d{};
    Field() {
        f.add([](TapeBuilder& b) { return b.input(field_parameter(1, 0)) * b.input(field_input(0, FieldSlot::XX)); });
        start.add([](TapeBuilder& b) { return sin(b.input(1)); });
        d.equations = f.views().data();
        d.num_fields = 1;
        d.num_parameters = 1;
        d.initial_expressions = start.views().data();
        d.nodes[0] = 200;
        d.nodes[1] = d.nodes[2] = 1;
        d.length[0] = 2.0 * std::numbers::pi;
        d.length[1] = d.length[2] = 1.0;
        d.t_end = 1.0;
        d.dimension = 1;
    }
    [[nodiscard]] CartesianSim* create(const CartesianSimOptions* o) {
        d.boundaries = sides.data();
        d.parameters = &diffusivity;
        CartesianSim* s = nullptr;
        CHECK(cartesian_field_create(&d, o, &s, nullptr) == CARTESIAN_OK);
        return s;
    }
};

/// What unread output and a saved state occupy is known in advance.
void test_output_and_saved_size() {
    Field field;
    CartesianSimOptions o;
    cartesian_sim_default_options(&o);
    CartesianSimEstimate e;
    CHECK(cartesian_field_estimate(&field.d, &o, &e, nullptr) == CARTESIAN_INVALID_ARGUMENT); // no boundaries yet
    CartesianSim* s = field.create(&o);
    CHECK(cartesian_field_estimate(&field.d, nullptr, &e, nullptr) == CARTESIAN_OK && e.output_bytes == 64.0 * 1024 * 1024);
    o.buffer_bytes = 10000; // six rows of 201 numbers
    cartesian_sim_destroy(s);
    s = field.create(&o);
    CHECK(cartesian_field_estimate(&field.d, &o, &e, nullptr) == CARTESIAN_OK && e.output_bytes == 10000.0);
    int32_t state = 0;
    CHECK(cartesian_sim_run(s, 0, &state) == CARTESIAN_OK && state == CARTESIAN_RUN_OUTPUT_FULL);
    CHECK(cartesian_sim_rows_available(s) == 6);
    size_t with_rows = 0;
    size_t without = 0;
    CHECK(cartesian_sim_save(s, nullptr, 0, &with_rows) == CARTESIAN_OK);
    std::vector<uint8_t> bytes(with_rows, 7);
    CHECK(cartesian_sim_save(s, bytes.data(), bytes.size(), &with_rows) == CARTESIAN_OK && with_rows == bytes.size());
    std::vector<double> rows(6 * 201);
    size_t read = 0;
    CHECK(cartesian_sim_read_rows(s, rows.data(), 6, &read) == CARTESIAN_OK && read == 6);
    CHECK(cartesian_sim_save(s, nullptr, 0, &without) == CARTESIAN_OK);
    CHECK(with_rows - without == rows.size() * 8);
    CHECK(static_cast<double>(without) <= e.saved_bytes && static_cast<double>(without) > 0.95 * e.saved_bytes);
    CartesianSim* t = field.create(&o);
    CHECK(cartesian_sim_load(t, bytes.data(), bytes.size()) == CARTESIAN_OK && cartesian_sim_rows_available(t) == 6);
    std::vector<double> again(rows.size());
    CHECK(cartesian_sim_read_rows(t, again.data(), 6, &read) == CARTESIAN_OK && again == rows);
    cartesian_sim_destroy(s);
    cartesian_sim_destroy(t);
}

/// A run without end, watched and stopped by the main thread.
void test_other_thread() {
#ifndef __EMSCRIPTEN__
    Oscillator osc;
    osc.d.t_end = 1e12;
    osc.d.num_events = 0;
    osc.o.output_mode = CARTESIAN_OUTPUT_NONE;
    CartesianSim* s = osc.create();
    int32_t state = -1;
    std::thread worker([&] { cartesian_sim_run(s, 0, &state); });
    CartesianSimProgress p{};
    double last = 0.0;
    while (p.steps < 2000) {
        cartesian_sim_progress(s, &p);
        CHECK((cartesian_sim_warnings(s) & ~uint32_t{CARTESIAN_WARNING_SLOW}) == 0);
        CHECK(p.t >= last);
        last = p.t;
        std::this_thread::yield();
    }
    cartesian_sim_cancel(s);
    worker.join();
    CHECK(state == CARTESIAN_RUN_CANCELLED);
    CHECK(cartesian_sim_run(s, 5, &state) == CARTESIAN_OK && state == CARTESIAN_RUN_READY);
    cartesian_sim_destroy(s);

    // A field that gives a warning at the start of the run; the thread sanitizer checks the access.
    Field field;
    field.d.t_end = 0.01;
    field.sides = {2, 2, 2, 2, 2, 2};
    field.diffusivity = -0.5;
    s = field.create(nullptr);
    std::atomic<bool> done{false};
    std::thread second([&] {
        cartesian_sim_run(s, 300, &state);
        done = true;
    });
    while (!done) {
        const uint32_t w = cartesian_sim_warnings(s);
        CHECK(w == 0 || w == CARTESIAN_WARNING_ILL_POSED);
    }
    second.join();
    CHECK(cartesian_sim_warnings(s) == CARTESIAN_WARNING_ILL_POSED);
    cartesian_sim_destroy(s);
#endif
}

} // namespace

int main() {
    test_ode();
    test_field();
    test_null_and_malformed();
    test_output_and_saved_size();
    test_other_thread();
    return finish("applicate_simulation_capi");
}
