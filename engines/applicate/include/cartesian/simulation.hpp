#pragma once

#include "cartesian/band_lu.hpp"
#include "cartesian/numerics.hpp"

#include <algorithm>
#include <array>
#include <atomic>
#include <bit>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <deque>
#include <limits>
#include <memory>
#include <new>
#include <span>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

/// Initial value problems y' = f(t, y) defined at run time. `Problem` is what is solved: a system of equations
/// (ode_system.hpp) or a field equation on a grid (field_system.hpp). `Simulation` advances it in time and is
/// the same for both. Everything runs on the calling thread in a fixed order, so equal input gives equal bits.
namespace cartesian::applicate {

/// 64-bit FNV-1a hash, for the identity of a problem and the checksum of a saved state. Not cryptographic.
class Fnv1a {
public:
    void bytes(const void* data, size_t count) noexcept {
        const auto* p = static_cast<const unsigned char*>(data);
        for (size_t i = 0; i < count; ++i) {
            hash_ = (hash_ ^ p[i]) * 0x100000001b3ULL;
        }
    }
    void add(uint64_t v) noexcept { bytes(&v, sizeof v); }
    void add(double v) noexcept { add(std::bit_cast<uint64_t>(v)); }
    [[nodiscard]] uint64_t value() const noexcept { return hash_; }

private:
    uint64_t hash_ = 0xcbf29ce484222325ULL;
};

// ============================================================================
// Problem
// ============================================================================

struct EventRule {
    int32_t direction = 0; // +1: only crossings of zero from below, -1: only from above, 0: both; along the run, also
                           // if it goes backwards in time
    bool stop = false;     // end the run at the crossing; otherwise the crossing is recorded only
};

/// What a run or its equations give reason to doubt. Values are part of the C interface. A warning is a diagnosis from
/// numbers: a run without one can still be wrong.
enum Warning : uint32_t {
    kStiff = 1,        // stability sets the step of the explicit method: the implicit one will need fewer steps
    kIllPosed = 2,     // the shortest waves of a field equation grow fastest: results depend on the grid
    kBoundary = 4,     // transport does not fit the end of a field: it leaves through a fixed or zero-flux end, where it
                       // is reflected or piles up, or it enters through an outflow end
    kDegenerate = 8,   // a diffusion coefficient depends on the field and vanishes in places: fronts can stand still
                       // unless the equation is given with a flux
    kFixedStep = 16,   // the error of a fixed step exceeded a tenth of the solution, as beyond the stability limit
    kSlowProgress = 32 // at the present pace the run needs more than ten million further steps
};
inline constexpr uint32_t kAllWarnings = 63;

/// Right-hand side f(t, y) of a system of first order. Implementations may keep scratch memory, so one object
/// must not be used by two threads.
class Problem {
public:
    virtual ~Problem() = default;
    [[nodiscard]] virtual size_t size() const noexcept = 0;
    virtual void rhs(double t, std::span<const double> y, std::span<double> f) = 0;

    /// Whether f contains t. If so, something short can happen that the values computed so far do not announce.
    [[nodiscard]] virtual bool depends_on_time() const noexcept { return true; }

    /// Largest step for which the explicit method is stable on the equation linearized about y; infinity if the
    /// problem has no estimate. `direction` is +1 or -1 for a run forwards or backwards in time. Adds bits of
    /// `Warning` to `warnings`.
    [[nodiscard]] virtual double step_limit(double, std::span<const double>, double /*direction*/, uint32_t& /*warnings*/) {
        return std::numeric_limits<double>::infinity();
    }

    /// Closer look at the equations at the start of a run and after every change; returns bits of `Warning`.
    [[nodiscard]] virtual uint32_t examine(double, std::span<const double>, double /*direction*/) { return 0; }

    /// Structure of df/dy, or null if the problem gives no derivatives. `jacobian` writes the entries in its order.
    [[nodiscard]] virtual const SparsePattern* jacobian_pattern() const noexcept { return nullptr; }
    virtual void jacobian(double, std::span<const double>, std::span<double>) {}

    [[nodiscard]] virtual std::span<const EventRule> events() const noexcept { return {}; }
    /// Components of y that the event functions read. Only these are up to date in the y passed to `event`.
    [[nodiscard]] virtual std::span<const uint32_t> event_inputs() const noexcept { return {}; }
    [[nodiscard]] virtual double event(size_t, double, std::span<const double>) { return 0.0; }

    [[nodiscard]] virtual std::span<double> parameters() noexcept { return {}; }
    /// Called after `parameters()` has been written.
    virtual void parameters_changed() {}

    /// Equal for equal equations; does not include the values of the parameters.
    [[nodiscard]] virtual uint64_t fingerprint() const = 0;
    /// Tape instructions of one evaluation of f, and bytes that the problem itself occupies when it runs.
    [[nodiscard]] virtual double instructions_per_rhs() const noexcept = 0;
    [[nodiscard]] virtual double memory_bytes() const noexcept = 0;
    /// Name of component i for messages, such as "equation 3".
    [[nodiscard]] virtual std::string describe(size_t i) const { return "component " + std::to_string(i); }
};

// ============================================================================
// Options, results
// ============================================================================

enum class Method : int32_t {
    Explicit54 = 0, // Dormand and Prince, order 5 with an error estimate of order 4
    ImplicitRadau5 = 1 // Radau IIA with three stages, order 5, for stiff systems; needs the Jacobian
};

enum class OutputMode : int32_t {
    None = 0,      // only the current state can be read
    EveryStep = 1, // one row for the start and for every accepted step
    Interval = 2   // rows at start + k * output_interval, interpolated within the steps
};

struct SimulationOptions {
    Method method = Method::Explicit54;
    double rel_tol = 1e-6;
    double abs_tol = 1e-9;
    std::vector<double> abs_tol_each; // one value per component; empty: abs_tol for all
    double first_step = 0.0;          // 0: chosen from the equation
    /// 0: a thousandth of the run if the equations contain t or the run has events, otherwise no limit. Anything
    /// shorter than the steps can be missed without a trace, such as a brief impulse in f(t).
    double max_step = 0.0;
    double fixed_step = 0.0;          // > 0: constant step without error control
    double growth_limit = 0.0;        // > 0: stop as blow-up once some |y_i| exceeds this value
    OutputMode output = OutputMode::EveryStep;
    double output_interval = 0.0;
    uint64_t buffer_bytes = uint64_t{64} << 20; // the run pauses when unread rows or events exceed this
    uint32_t event_samples = 8;                 // points per step at which event functions are compared with 0
};

/// Values are part of the C interface.
enum class RunState : int32_t {
    Ready = 0,        // not finished; call run again
    Finished = 1,     // t_end reached
    EventStop = 2,    // stopped at an event; run again to continue behind it
    OutputFull = 3,   // read rows or events, then run again
    Cancelled = 4,    // cancel() was called; run again to continue
    StepTooSmall = 5, // the required step fell below the resolution of the time
    BlowUp = 6,       // the same or growth_limit reached, with a solution that has grown strongly
    Undefined = 7,    // the right-hand side is not finite at the current state
    UnstableStep = 8, // fixed_step exceeds the stability limit
    OutOfMemory = 9   // memory could not be allocated
};

[[nodiscard]] constexpr bool is_failure(RunState s) noexcept { return s >= RunState::StepTooSmall; }

struct Counters {
    uint64_t steps = 0;
    uint64_t rejected = 0;
    uint64_t rhs = 0;
    uint64_t jacobians = 0;
    uint64_t factorizations = 0;
    uint64_t limited_steps = 0; // accepted steps whose size was set by the stability limit
};

struct Progress {
    double t = 0.0;
    double t_start = 0.0;
    double t_end = 0.0;
    double step = 0.0;       // size of the last accepted step
    double step_limit = 0.0; // largest stable step of a field equation; infinity if none is known
    Counters counters;
    uint32_t warnings = 0; // bits of Warning
};

/// What a run will need, known before it starts. The number of steps is not: it depends on the solution.
struct Estimate {
    uint64_t unknowns = 0;
    double memory_bytes = 0.0;       // problem and integrator
    double output_bytes = 0.0;       // most that unread rows occupy
    double saved_bytes = 0.0;        // a saved state without unread rows and events; loading needs the vectors twice
    double row_bytes = 0.0;          // one output row
    double rhs_per_step = 0.0;       // evaluations of f per step (implicit: per three Newton iterations)
    double instructions_per_rhs = 0.0;
    uint64_t jacobian_entries = 0;   // implicit method only, likewise the next two
    uint64_t bandwidth = 0;          // entries of a row between the outermost ones, after reordering
    double factor_operations = 0.0;  // multiplications of the two factorizations of a step
};

// ============================================================================
// Coefficients
// ============================================================================

namespace rk54 {

inline constexpr size_t kStages = 7;
inline constexpr std::array<double, 7> c = {0.0, 1.0 / 5.0, 3.0 / 10.0, 4.0 / 5.0, 8.0 / 9.0, 1.0, 1.0};
/// Row s gives the argument of stage s; the last row is the solution of order 5.
inline constexpr double a[7][6] = {
    {0.0, 0.0, 0.0, 0.0, 0.0, 0.0},
    {1.0 / 5.0, 0.0, 0.0, 0.0, 0.0, 0.0},
    {3.0 / 40.0, 9.0 / 40.0, 0.0, 0.0, 0.0, 0.0},
    {44.0 / 45.0, -56.0 / 15.0, 32.0 / 9.0, 0.0, 0.0, 0.0},
    {19372.0 / 6561.0, -25360.0 / 2187.0, 64448.0 / 6561.0, -212.0 / 729.0, 0.0, 0.0},
    {9017.0 / 3168.0, -355.0 / 33.0, 46732.0 / 5247.0, 49.0 / 176.0, -5103.0 / 18656.0, 0.0},
    {35.0 / 384.0, 0.0, 500.0 / 1113.0, 125.0 / 192.0, -2187.0 / 6784.0, 11.0 / 84.0}};
/// Difference to the embedded solution of order 4.
inline constexpr std::array<double, 7> e = {71.0 / 57600.0,      0.0,          -71.0 / 16695.0, 71.0 / 1920.0,
                                            -17253.0 / 339200.0, 22.0 / 525.0, -1.0 / 40.0};
/// Coefficients of the interpolant of order 4 (Hairer, Norsett and Wanner, section II.6).
inline constexpr std::array<double, 7> d = {
    -12715105075.0 / 11282082432.0,  0.0, 87487479700.0 / 32700410799.0, -10690763975.0 / 1880347072.0,
    701980252875.0 / 199316789632.0, -1453857185.0 / 822651844.0, 69997945.0 / 29380423.0};

/// Weights b_i(theta) of y(t + theta h) = y + h sum b_i(theta) k_i.
[[nodiscard]] inline std::array<double, 7> interpolation_weights(double theta) noexcept {
    std::array<double, 7> w{};
    const double r = 1.0 - theta;
    for (size_t i = 0; i < 7; ++i) {
        const double b = (i < 6) ? a[6][i] : 0.0;
        const double first = (i == 0) ? 1.0 : 0.0;
        const double last = (i == 6) ? 1.0 : 0.0;
        const double p = first - b;
        w[i] = theta * (b + r * (p + theta * ((b - last - p) + r * d[i])));
    }
    return w;
}

/// The convex hull of -kReal and the half disc |z| <= kDisc, Re z <= 0, lies in the stability region |R(z)| <= 1
/// of the method (test_field_system). The region itself reaches to -3.306 and to +-0.997i.
inline constexpr double kReal = 3.3;
inline constexpr double kDisc = 0.95;

} // namespace rk54

/// Three-stage Radau IIA (Hairer and Wanner, Solving Ordinary Differential Equations II, section IV.8). T
/// transforms the inverse of the coefficient matrix to one real and one complex eigenvalue. It affects only
/// the solution of the stage equations, not the solution they define.
namespace radau5 {

inline constexpr double kSqrt6 = 2.449489742783178;
inline constexpr std::array<double, 3> c = {(4.0 - kSqrt6) / 10.0, (4.0 + kSqrt6) / 10.0, 1.0};
inline constexpr double kRealEigenvalue = 3.637834252744496;
inline constexpr Complex kComplexEigenvalue = {2.6810828736277523, -3.0504301992474105};
inline constexpr double T[3][3] = {{0.09443876248897524, -0.14125529502095421, 0.03002919410514742},
                                   {0.25021312296533332, 0.20412935229379994, -0.38294211275726192},
                                   {1.0, 1.0, 0.0}};
inline constexpr double TI[3][3] = {{4.17871859155190428, 0.32768282076106237, 0.52337644549944951},
                                    {-4.17871859155190428, -0.32768282076106237, 0.47662355450055044},
                                    {0.50287263494578682, -2.57192694985560522, 0.59603920482822492}};
/// Error estimate of order 3 from the stage increments.
inline constexpr std::array<double, 3> e = {(-13.0 - 7.0 * kSqrt6) / 3.0, (-13.0 + 7.0 * kSqrt6) / 3.0, -1.0 / 3.0};

/// Weights p_i(theta) of y(t + theta h) = y + sum p_i(theta) z_i: the polynomial through the start and the stages.
[[nodiscard]] inline std::array<double, 3> interpolation_weights(double theta) noexcept {
    constexpr double p[3][3] = {
        {13.0 / 3.0 + 7.0 * kSqrt6 / 3.0, -23.0 / 3.0 - 22.0 * kSqrt6 / 3.0, 10.0 / 3.0 + 5.0 * kSqrt6},
        {13.0 / 3.0 - 7.0 * kSqrt6 / 3.0, -23.0 / 3.0 + 22.0 * kSqrt6 / 3.0, 10.0 / 3.0 - 5.0 * kSqrt6},
        {1.0 / 3.0, -8.0 / 3.0, 10.0 / 3.0}};
    std::array<double, 3> w{};
    for (size_t i = 0; i < 3; ++i) {
        w[i] = theta * (p[i][0] + theta * (p[i][1] + theta * p[i][2]));
    }
    return w;
}

inline constexpr int kMaxIterations = 6;

} // namespace radau5

// ============================================================================
// Saved state: a flat sequence of 64-bit words with a checksum at the end
// ============================================================================

namespace detail {

class StateWriter {
public:
    /// With `out` null the state is only measured.
    explicit StateWriter(uint8_t* out) noexcept : out_(out) {}
    void word(uint64_t v) noexcept { copy(&v, sizeof v); }
    void number(double v) noexcept { copy(&v, sizeof v); }
    void items(std::span<const double> v) noexcept { copy(v.data(), v.size_bytes()); }
    void numbers(std::span<const double> v) noexcept {
        word(v.size());
        items(v);
    }
    /// Append the checksum and return the size in bytes.
    size_t finish() noexcept {
        Fnv1a h;
        if (out_ != nullptr) {
            h.bytes(out_, size_);
        }
        word(h.value());
        return size_;
    }

private:
    void copy(const void* data, size_t bytes) noexcept {
        if (out_ != nullptr && bytes != 0) {
            std::memcpy(out_ + size_, data, bytes);
        }
        size_ += bytes;
    }
    uint8_t* out_;
    size_t size_ = 0;
};

class StateReader {
public:
    explicit StateReader(std::span<const uint8_t> in) : in_(in) {
        if (in.size() < 16 || in.size() % 8 != 0) {
            throw std::invalid_argument("saved state: truncated");
        }
        in_ = in.first(in.size() - 8);
        Fnv1a h;
        h.bytes(in_.data(), in_.size());
        uint64_t stored = 0;
        std::memcpy(&stored, in.data() + in_.size(), 8);
        if (h.value() != stored) {
            throw std::invalid_argument("saved state: checksum does not match, the data are damaged");
        }
    }
    uint64_t word() {
        if (in_.size() - at_ < 8) {
            throw std::invalid_argument("saved state: truncated");
        }
        uint64_t v = 0;
        std::memcpy(&v, in_.data() + at_, 8);
        at_ += 8;
        return v;
    }
    double number() { return std::bit_cast<double>(word()); }
    bool flag() {
        const uint64_t v = word();
        if (v > 1) {
            throw std::invalid_argument("saved state: invalid flag");
        }
        return v == 1;
    }
    /// A list whose length must be `size`.
    void numbers(std::span<double> out) {
        if (word() != out.size() || (in_.size() - at_) / 8 < out.size()) {
            throw std::invalid_argument("saved state: list of unexpected length");
        }
        copy(out);
    }
    /// A list whose length must be a multiple of `unit`.
    std::vector<double> list(size_t unit) {
        const uint64_t count = word();
        if (count > (in_.size() - at_) / 8 || count % unit != 0) {
            throw std::invalid_argument("saved state: list of unexpected length");
        }
        std::vector<double> out(static_cast<size_t>(count));
        copy(out);
        return out;
    }
    void finish() const {
        if (at_ != in_.size()) {
            throw std::invalid_argument("saved state: unexpected data at the end");
        }
    }

private:
    void copy(std::span<double> out) {
        if (!out.empty()) {
            std::memcpy(out.data(), in_.data() + at_, out.size_bytes());
        }
        at_ += out.size_bytes();
    }
    std::span<const uint8_t> in_;
    size_t at_ = 0;
};

/// Rows of equal length that are appended at the back and read from the front. They lie in blocks of whole rows, so
/// that a growing buffer is never copied and holds little more than the rows.
class RowBuffer {
public:
    void set_width(size_t width) noexcept { width_ = width; }
    [[nodiscard]] size_t rows() const noexcept { return size_ / width_; }
    [[nodiscard]] double bytes() const noexcept { return 8.0 * static_cast<double>(size_); }
    /// Unread numbers in order, as one or more pieces.
    template <class F>
    void for_each_piece(F&& f) const {
        size_t skip = head_;
        for (const auto& b : blocks_) {
            f(std::span<const double>(b).subspan(skip));
            skip = 0;
        }
    }
    /// A new row at the back, to be filled by the caller.
    std::span<double> append() {
        constexpr size_t kBlock = 4096;
        if (blocks_.empty() || blocks_.back().capacity() - blocks_.back().size() < width_) {
            std::vector<double> block;
            block.reserve(std::max(width_, kBlock / width_ * width_));
            blocks_.push_back(std::move(block));
        }
        auto& back = blocks_.back();
        back.resize(back.size() + width_);
        size_ += width_;
        return std::span(back).last(width_);
    }
    size_t read(std::span<double> out) {
        const size_t count = std::min(rows(), out.size() / width_);
        for (size_t row = 0; row < count; ++row) {
            const auto& front = blocks_.front();
            std::copy_n(front.begin() + static_cast<std::ptrdiff_t>(head_), width_,
                        out.begin() + static_cast<std::ptrdiff_t>(row * width_));
            head_ += width_;
            size_ -= width_;
            if (head_ == front.size()) {
                blocks_.pop_front();
                head_ = 0;
            }
        }
        return count;
    }
    void replace(std::vector<double> data) {
        blocks_.clear();
        head_ = 0;
        size_ = data.size();
        if (!data.empty()) {
            blocks_.push_back(std::move(data));
        }
    }
    [[nodiscard]] size_t size() const noexcept { return size_; }

private:
    size_t width_ = 1;
    size_t head_ = 0; // numbers of the first block that have been read
    size_t size_ = 0; // unread numbers
    std::deque<std::vector<double>> blocks_;
};

} // namespace detail

// ============================================================================
// Simulation
// ============================================================================

/// One run of an initial value problem. All members except `cancel` and `progress` must be called from one
/// thread at a time; those two may be called from another thread while `run` is active.
class Simulation {
public:
    Simulation(std::unique_ptr<Problem> problem, std::vector<double> y0, double t0, double t_end,
               SimulationOptions options = {})
        : problem_(std::move(problem)), opt_(std::move(options)), t_(t0), t_start_(t0), t_end_(t_end), y_(std::move(y0)) {
        check_definition();
        n_ = y_.size();
        dir_ = (t_end_ >= t_) ? 1.0 : -1.0;
        rows_.set_width(n_ + 1);
        events_.set_width(n_ + 2);
        event_value_.assign(problem_->events().size(), 0.0);
        first_row_due_ = opt_.output != OutputMode::None;
        watch_time_ = problem_->depends_on_time() || !problem_->events().empty();
        if (implicit()) {
            order_ = order_for_small_band(*problem_->jacobian_pattern());
        }
        publish();
    }

    [[nodiscard]] size_t size() const noexcept { return n_; }
    [[nodiscard]] double time() const noexcept { return t_; }
    [[nodiscard]] double end_time() const noexcept { return t_end_; }
    [[nodiscard]] std::span<const double> state() const noexcept { return y_; }
    [[nodiscard]] RunState run_state() const noexcept { return state_; }
    /// Explanation of the last failure; empty if there was none.
    [[nodiscard]] const std::string& message() const noexcept { return message_; }
    [[nodiscard]] Problem& problem() noexcept { return *problem_; }

    [[nodiscard]] Estimate estimate() const { return estimate(*problem_, opt_, implicit() ? &order_ : nullptr); }

    /// The same without initial values, for a problem that may turn out to be too large. `order` is the ordering of
    /// the Jacobian for the implicit method and null for the explicit one.
    [[nodiscard]] static Estimate estimate(const Problem& problem, const SimulationOptions& options,
                                           const BandOrdering* order = nullptr) {
        const double n = static_cast<double>(problem.size());
        Estimate e;
        e.unknowns = problem.size();
        e.row_bytes = 8.0 * (n + 1.0);
        e.instructions_per_rhs = problem.instructions_per_rhs();
        e.memory_bytes = problem.memory_bytes();
        e.output_bytes = (options.output == OutputMode::None) ? 0.0 : std::max(e.row_bytes, static_cast<double>(options.buffer_bytes));
        // The state, f, the previous state, and the stages of the interpolant.
        e.saved_bytes = 8.0 * (n * (order != nullptr ? 6.0 : 9.0) + 50.0);
        if (order != nullptr) {
            const double lower = static_cast<double>(order->lower);
            const double upper = static_cast<double>(order->upper);
            const double width = std::min(n, 2.0 * lower + upper + 1.0);
            e.rhs_per_step = 10.0;
            e.jacobian_entries = problem.jacobian_pattern()->entries();
            e.bandwidth = std::min<uint64_t>(e.unknowns, order->lower + order->upper + 1);
            e.memory_bytes += 8.0 * (kImplicitVectors * n + static_cast<double>(e.jacobian_entries) + 3.0 * n * width);
            // One real and one complex elimination; a complex multiplication is counted as four. In a full
            // matrix the average length of rows and columns is reduced by the elimination.
            e.factor_operations = 5.0 * ((width < n) ? n * lower * (lower + upper) : n * n * n / 3.0);
        } else {
            e.rhs_per_step = 6.0;
            e.memory_bytes += 8.0 * kExplicitVectors * n;
        }
        return e;
    }

    /// Advance by at most `max_steps` accepted steps (0: no limit). Returns early at the end, at an event that
    /// stops, when the output buffer is full, after `cancel()`, or on failure. The sequence of steps does not
    /// depend on how it is divided into calls. After a failure the state is the last valid one.
    RunState run(uint64_t max_steps = 0) {
        if (is_failure(state_)) {
            return state_;
        }
        try {
            state_ = advance(max_steps);
        } catch (const std::bad_alloc&) {
            fail(RunState::OutOfMemory, "not enough memory for this simulation");
        } catch (const std::length_error&) {
            fail(RunState::OutOfMemory, "not enough memory for this simulation");
        }
        publish();
        return state_;
    }

    /// Ask a running `run` to return soon, at the latest after one evaluation of f or of its Jacobian or one
    /// elimination step. If nothing is running, the next `run` returns at once.
    void cancel() noexcept { cancel_.store(true, std::memory_order_relaxed); }

    [[nodiscard]] Progress progress() const noexcept {
        constexpr auto relaxed = std::memory_order_relaxed;
        Progress p;
        p.t = shared_.t.load(relaxed);
        p.t_start = shared_.t_start.load(relaxed);
        p.t_end = shared_.t_end.load(relaxed);
        p.step = shared_.step.load(relaxed);
        p.step_limit = shared_.limit.load(relaxed);
        p.counters = {shared_.steps.load(relaxed),     shared_.rejected.load(relaxed),
                      shared_.rhs.load(relaxed),       shared_.jacobians.load(relaxed),
                      shared_.factorizations.load(relaxed), shared_.limited.load(relaxed)};
        p.warnings = shared_.warnings.load(relaxed);
        return p;
    }

    /// Unread output rows (t, y_0, ..., y_{n-1}); `read_rows` copies as many whole rows as fit and removes them.
    [[nodiscard]] size_t rows_available() const noexcept { return rows_.rows(); }
    size_t read_rows(std::span<double> out) { return rows_.read(out); }
    /// Unread events (t, index of the event, y_0, ..., y_{n-1}).
    [[nodiscard]] size_t events_available() const noexcept { return events_.rows(); }
    size_t read_events(std::span<double> out) { return events_.read(out); }

    /// Move the end of the run. The direction of time cannot change.
    void set_end(double t_end) {
        if (!std::isfinite(t_end) || (t_end - t_) * dir_ < 0.0) {
            throw std::invalid_argument("the new end lies before the current time");
        }
        t_end_ = t_end;
        if (state_ == RunState::Finished) {
            state_ = RunState::Ready;
        }
        publish();
    }

    /// Replace the state, for instance after a collision found by an event. The time must not go back.
    void set_state(double t, std::span<const double> y) {
        require_no_pending_rows();
        if (y.size() != n_ || !std::isfinite(max_abs(y))) {
            throw std::invalid_argument("the new state needs one finite value per component");
        }
        if (!std::isfinite(t) || (t - t_) * dir_ < 0.0 || (t_end_ - t) * dir_ < 0.0) {
            throw std::invalid_argument("the new time must lie between the current time and the end");
        }
        std::copy(y.begin(), y.end(), y_.begin());
        t_ = t;
        if (!started_) {
            t_start_ = t;
        }
        restart();
    }

    void set_parameters(std::span<const double> values) {
        require_no_pending_rows();
        const auto p = problem_->parameters();
        if (values.size() != p.size() || !std::isfinite(max_abs(values))) {
            throw std::invalid_argument("one finite value per parameter is needed");
        }
        std::copy(values.begin(), values.end(), p.begin());
        problem_->parameters_changed();
        restart();
    }

    /// The complete state as bytes. A simulation created with the same equations and options that loads them
    /// continues with the same bits as this one, on the same build of the program.
    [[nodiscard]] std::vector<uint8_t> save() const {
        std::vector<uint8_t> out(save_to(nullptr));
        save_to(out.data());
        return out;
    }
    /// The same into memory of the caller; returns the number of bytes. With `out` null they are only counted.
    size_t save_to(uint8_t* out) const {
        detail::StateWriter w(out);
        w.word(kMagic);
        w.word(kFormatVersion);
        w.word(fingerprint());
        w.numbers(problem_->parameters());
        w.word(static_cast<uint64_t>(state_));
        w.number(t_);
        w.number(t_start_);
        w.number(t_end_);
        w.number(dir_);
        w.number(t_old_);
        w.number(h_old_);
        w.number(h_next_);
        w.number(h_control_);
        w.number(err_old_);
        w.number(limit_);
        w.number(start_scale_);
        w.number(pace_start_);
        w.word(next_row_);
        w.word(warnings_);
        for (const uint64_t v : {counters_.steps, counters_.rejected, counters_.rhs, counters_.jacobians,
                                 counters_.factorizations, counters_.limited_steps, stiff_hits_, stiff_misses_}) {
            w.word(v);
        }
        for (const bool v : {started_, needs_start_, first_row_due_, dense_valid_, fsal_, predictor_, last_rejected_,
                             event_stop_}) {
            w.word(v ? 1 : 0);
        }
        w.numbers(event_value_);
        w.numbers(y_);
        if (started_) {
            for_each_saved_vector(*this, [&](const std::vector<double>& v) { w.numbers(v); });
        }
        for (const detail::RowBuffer* buffer : {&rows_, &events_}) {
            w.word(buffer->size());
            buffer->for_each_piece([&](std::span<const double> piece) { w.items(piece); });
        }
        return w.finish();
    }

    /// Throws std::invalid_argument and leaves the simulation unchanged if the bytes are damaged or belong to other
    /// equations or options. A failed run stays failed.
    void load(std::span<const uint8_t> bytes) {
        detail::StateReader r(bytes);
        if (r.word() != kMagic) {
            throw std::invalid_argument("saved state: not a simulation state, or written on another kind of machine");
        }
        if (r.word() != kFormatVersion) {
            throw std::invalid_argument("saved state: written by an incompatible version");
        }
        if (r.word() != fingerprint()) {
            throw std::invalid_argument("saved state: belongs to other equations or options");
        }
        // Read everything into a copy of the members first.
        const auto p = problem_->parameters();
        std::vector<double> parameters(p.size());
        r.numbers(parameters);
        Simulation s(*this, Blank{});
        const uint64_t state = r.word();
        if (state > static_cast<uint64_t>(RunState::OutOfMemory)) {
            throw std::invalid_argument("saved state: invalid run state");
        }
        s.state_ = static_cast<RunState>(state);
        for (double* v : {&s.t_, &s.t_start_, &s.t_end_, &s.dir_, &s.t_old_, &s.h_old_, &s.h_next_, &s.h_control_,
                          &s.err_old_, &s.limit_, &s.start_scale_, &s.pace_start_}) {
            *v = r.number();
        }
        s.next_row_ = r.word();
        const uint64_t warnings = r.word();
        if (warnings > kAllWarnings) {
            throw std::invalid_argument("saved state: invalid warnings");
        }
        s.warnings_ = static_cast<uint32_t>(warnings);
        for (uint64_t* v : {&s.counters_.steps, &s.counters_.rejected, &s.counters_.rhs, &s.counters_.jacobians,
                            &s.counters_.factorizations, &s.counters_.limited_steps, &s.stiff_hits_, &s.stiff_misses_}) {
            *v = r.word();
        }
        for (bool* v : {&s.started_, &s.needs_start_, &s.first_row_due_, &s.dense_valid_, &s.fsal_, &s.predictor_,
                        &s.last_rejected_, &s.event_stop_}) {
            *v = r.flag();
        }
        if (!std::isfinite(s.t_) || !std::isfinite(s.t_start_) || !std::isfinite(s.t_end_) || s.dir_ != dir_ ||
            (s.t_end_ - s.t_) * dir_ < 0.0 || !(s.h_next_ >= 0.0) || (s.dense_valid_ && !(std::abs(s.h_old_) > 0.0))) {
            throw std::invalid_argument("saved state: invalid time or step");
        }
        r.numbers(s.event_value_);
        r.numbers(s.y_);
        if (s.started_) {
            s.allocate();
            for_each_saved_vector(s, [&](std::vector<double>& v) { r.numbers(v); });
        }
        s.rows_.replace(r.list(n_ + 1));
        s.events_.replace(r.list(n_ + 2));
        r.finish();

        std::copy(parameters.begin(), parameters.end(), p.begin());
        problem_->parameters_changed();
        take_state(std::move(s));
        publish();
    }

private:
    static constexpr uint64_t kMagic = 0x3153'4d49'5354'5243ULL; // "CRTSIMS1" on a little-endian machine
    static constexpr uint64_t kFormatVersion = 2;
    static constexpr double kExplicitVectors = 12.0; // state, previous, new, argument, sixth argument, 7 stages
    static constexpr double kImplicitVectors = 19.0;
    static constexpr double kEps = std::numeric_limits<double>::epsilon();

    static constexpr uint64_t kPaceSteps = 1000;

    enum class Attempt { Accepted, Rejected, Cancelled };
    struct Blank {};

    /// Members of `other` that define the run, without its state and without the problem.
    Simulation(const Simulation& other, Blank)
        : opt_(other.opt_), n_(other.n_), dir_(other.dir_), y_(other.n_), event_value_(other.event_value_.size()),
          order_(other.order_), pattern_entries_(other.implicit() ? other.problem_->jacobian_pattern()->entries() : 0) {
        rows_.set_width(n_ + 1);
        events_.set_width(n_ + 2);
    }

    void take_state(Simulation&& s) noexcept {
        state_ = s.state_;
        message_ = is_failure(state_) ? "the saved run had already failed" : "";
        t_ = s.t_;
        t_start_ = s.t_start_;
        t_end_ = s.t_end_;
        t_old_ = s.t_old_;
        h_old_ = s.h_old_;
        h_next_ = s.h_next_;
        h_control_ = s.h_control_;
        err_old_ = s.err_old_;
        limit_ = s.limit_;
        start_scale_ = s.start_scale_;
        next_row_ = s.next_row_;
        counters_ = s.counters_;
        stiff_hits_ = s.stiff_hits_;
        stiff_misses_ = s.stiff_misses_;
        started_ = s.started_;
        needs_start_ = s.needs_start_;
        first_row_due_ = s.first_row_due_;
        dense_valid_ = s.dense_valid_;
        fsal_ = s.fsal_;
        predictor_ = s.predictor_;
        last_rejected_ = s.last_rejected_;
        event_stop_ = s.event_stop_;
        pace_start_ = s.pace_start_;
        warnings_ = s.warnings_;
        event_value_ = std::move(s.event_value_);
        y_ = std::move(s.y_);
        y_old_ = std::move(s.y_old_);
        y_new_ = std::move(s.y_new_);
        stage_ = std::move(s.stage_);
        stage6_ = std::move(s.stage6_);
        k_ = std::move(s.k_);
        z_ = std::move(s.z_);
        z_new_ = std::move(s.z_new_);
        w_ = std::move(s.w_);
        g_ = std::move(s.g_);
        r_ = std::move(s.r_);
        c_ = std::move(s.c_);
        jac_ = std::move(s.jac_);
        jac_current_ = false;
        real_ = std::move(s.real_);
        complex_ = std::move(s.complex_);
        rows_ = std::move(s.rows_);
        events_ = std::move(s.events_);
        event_y_ = std::move(s.event_y_);
    }

    [[nodiscard]] bool implicit() const noexcept { return opt_.method == Method::ImplicitRadau5; }

    void check_definition() const {
        const auto need = [](bool ok, const char* what) {
            if (!ok) {
                throw std::invalid_argument(what);
            }
        };
        need(problem_ != nullptr && problem_->size() > 0, "the problem has no equations");
        need(y_.size() == problem_->size(), "one initial value per equation is needed");
        need(std::isfinite(max_abs(y_)), "initial values must be finite");
        need(std::isfinite(t_) && std::isfinite(t_end_) && std::isfinite(t_end_ - t_), "start and end must be finite");
        need(opt_.method == Method::Explicit54 || opt_.method == Method::ImplicitRadau5, "unknown method");
        need(!implicit() || problem_->jacobian_pattern() != nullptr, "the implicit method is not available for this problem");
        const auto non_negative = [](double x) { return x >= 0.0 && std::isfinite(x); };
        need(opt_.rel_tol >= 1e-13 && opt_.rel_tol < 1.0, "the relative tolerance must lie between 1e-13 and 1");
        need(opt_.abs_tol > 0.0 && std::isfinite(opt_.abs_tol), "the absolute tolerance must be positive");
        need(opt_.abs_tol_each.empty() || opt_.abs_tol_each.size() == y_.size(), "one absolute tolerance per equation is needed");
        need(std::all_of(opt_.abs_tol_each.begin(), opt_.abs_tol_each.end(),
                         [](double x) { return x > 0.0 && std::isfinite(x); }),
             "the absolute tolerances must be positive");
        need(non_negative(opt_.first_step) && non_negative(opt_.max_step) && non_negative(opt_.fixed_step) &&
                 non_negative(opt_.growth_limit),
             "steps and the growth limit must be finite and not negative");
        need(opt_.output == OutputMode::None || opt_.output == OutputMode::EveryStep || opt_.output == OutputMode::Interval,
             "unknown output mode");
        need(opt_.output != OutputMode::Interval || (opt_.output_interval > 0.0 && std::isfinite(opt_.output_interval)),
             "the output interval must be positive");
        need(opt_.event_samples >= 1 && opt_.event_samples <= 100000, "event samples must lie between 1 and 100000");
        for (const EventRule& e : problem_->events()) {
            need(e.direction >= -1 && e.direction <= 1, "the direction of an event is -1, 0 or 1");
        }
    }

    /// Identity of equations and of all options that affect the numbers.
    [[nodiscard]] uint64_t fingerprint() const {
        Fnv1a h;
        h.add(problem_->fingerprint());
        h.add(static_cast<uint64_t>(n_));
        h.add(static_cast<uint64_t>(opt_.method));
        for (const double v : {opt_.rel_tol, opt_.abs_tol, opt_.first_step, opt_.max_step, opt_.fixed_step, opt_.growth_limit,
                               opt_.output_interval}) {
            h.add(v);
        }
        for (const double v : opt_.abs_tol_each) {
            h.add(v);
        }
        h.add(static_cast<uint64_t>(opt_.output));
        h.add(static_cast<uint64_t>(opt_.event_samples));
        for (const EventRule& e : problem_->events()) {
            h.add(static_cast<uint64_t>(static_cast<int64_t>(e.direction)));
            h.add(static_cast<uint64_t>(e.stop ? 1 : 0));
        }
        return h.value();
    }

    /// Vectors beside y that the continuation needs: k_0 = f(t, y), and those of the interpolant while it is in use.
    template <class Self, class F>
    static void for_each_saved_vector(Self& s, const F& f) {
        f(s.k_[0]);
        if (s.implicit() ? s.predictor_ : s.dense_valid_) {
            f(s.y_old_);
            for (size_t i = 0; i < (s.implicit() ? 3 : 6); ++i) {
                f(s.implicit() ? s.z_[i] : s.k_[i + 1]);
            }
        }
    }

    void allocate() {
        const size_t n = n_;
        if (implicit()) {
            const double width = static_cast<double>(BandLU<double>::row_width(n, order_.lower, order_.upper));
            if (16.0 * static_cast<double>(n) * width > 0.5 * static_cast<double>(std::numeric_limits<size_t>::max())) {
                throw std::bad_alloc();
            }
            for (auto* v : {&y_old_, &y_new_, &k_[0], &r_}) {
                v->assign(n, 0.0);
            }
            for (size_t i = 0; i < 3; ++i) {
                for (auto* v : {&z_[i], &z_new_[i], &w_[i], &g_[i]}) {
                    v->assign(n, 0.0);
                }
            }
            c_.assign(n, Complex{});
            jac_.assign(problem_ ? problem_->jacobian_pattern()->entries() : pattern_entries_, 0.0);
            real_.resize(n, order_.lower, order_.upper);
            complex_.resize(n, order_.lower, order_.upper);
        } else {
            for (auto* v : {&y_old_, &y_new_, &stage_, &stage6_}) {
                v->assign(n, 0.0);
            }
            for (auto& k : k_) {
                k.assign(n, 0.0);
            }
        }
        event_y_.assign(event_value_.empty() ? 0 : n, 0.0);
    }

    [[nodiscard]] bool stop_requested() const noexcept { return cancel_.load(std::memory_order_relaxed); }

    void require_no_pending_rows() const {
        if (dense_valid_) {
            throw std::invalid_argument("output of the last step is pending: read the rows and run again first");
        }
    }

    void restart() noexcept {
        needs_start_ = true;
        predictor_ = false;
        jac_current_ = false;
        event_stop_ = false;
        state_ = RunState::Ready;
        warnings_ &= ~uint32_t{kSlowProgress};
        message_.clear();
        if (opt_.output == OutputMode::Interval && !first_row_due_) {
            const double k = std::floor((t_ - t_start_) * dir_ / opt_.output_interval);
            next_row_ = std::max(next_row_, static_cast<uint64_t>(std::max(0.0, std::min(k, 9e18))));
            while ((row_time(next_row_) - t_) * dir_ <= 0.0 && next_row_ < uint64_t{1} << 62) {
                ++next_row_;
            }
        }
    }

    RunState fail(RunState s, std::string why) {
        message_ = std::move(why);
        return state_ = s;
    }
    [[nodiscard]] static std::string text(double v) {
        std::array<char, 40> buffer{};
        std::snprintf(buffer.data(), buffer.size(), "%.10g", v);
        return buffer.data();
    }

    void evaluate(double t, std::span<const double> y, std::span<double> f) {
        ++counters_.rhs;
        problem_->rhs(t, y, f);
    }
    [[nodiscard]] double tolerance(size_t i, double size) const noexcept {
        return (opt_.abs_tol_each.empty() ? opt_.abs_tol : opt_.abs_tol_each[i]) + opt_.rel_tol * size;
    }
    /// Largest |v_i| / tolerance_i at the current state. The largest and not the usual root mean square: with the latter,
    /// an error in a few of many unknowns could exceed the tolerance by the root of their number.
    [[nodiscard]] double norm(std::span<const double> v) const noexcept {
        double largest = 0.0;
        for (size_t i = 0; i < n_; ++i) {
            largest = nan_max(largest, std::abs(v[i]) / tolerance(i, std::abs(y_[i])));
        }
        return largest;
    }
    /// Size of steps that the variable t still resolves well, in any case more than `step` requires.
    [[nodiscard]] double resolution() const noexcept { return 64.0 * kEps * std::abs(t_); }
    /// Upper limit of the step from the options; see SimulationOptions::max_step.
    [[nodiscard]] double longest_step() const noexcept {
        if (opt_.max_step > 0.0) {
            return opt_.max_step;
        }
        if (opt_.fixed_step > 0.0 || !watch_time_) {
            return std::numeric_limits<double>::infinity();
        }
        return std::max(1e-3 * std::abs(t_end_ - t_start_), resolution());
    }

    // --- main loop ----------------------------------------------------------

    RunState advance(uint64_t max_steps) {
        if (!started_) {
            allocate();
            started_ = true;
            start_scale_ = max_abs(y_);
            pace_start_ = t_;
        }
        for (uint64_t done = 0;;) {
            if (needs_start_ && !start()) {
                return state_;
            }
            if (!flush_rows() || events_.bytes() > static_cast<double>(opt_.buffer_bytes)) {
                return RunState::OutputFull;
            }
            if (!settle()) {
                return state_;
            }
            if (opt_.growth_limit > 0.0 && max_abs(y_) > opt_.growth_limit) {
                return fail(RunState::BlowUp, "the solution exceeded the growth limit at t = " + text(t_) + " (" +
                                                  problem_->describe(largest_component()) + ")");
            }
            if (event_stop_) {
                event_stop_ = false;
                return RunState::EventStop;
            }
            if (t_ == t_end_) {
                warnings_ &= ~uint32_t{kSlowProgress};
                return RunState::Finished;
            }
            if (max_steps != 0 && done == max_steps) {
                return RunState::Ready;
            }
            const RunState s = step();
            if (s != RunState::Ready) {
                return s;
            }
            ++done;
            publish();
        }
    }

    /// Prepare the first step from a given state.
    bool start() {
        evaluate(t_, y_, k_[0]);
        if (!derivative_is_finite()) {
            return false;
        }
        update_limit();
        warnings_ |= problem_->examine(t_, y_, dir_);
        err_old_ = 0.0;
        h_control_ = 0.0;
        last_rejected_ = false;
        fsal_ = true;
        refresh_event_inputs(y_);
        for (size_t k = 0; k < event_value_.size(); ++k) {
            event_value_[k] = problem_->event(k, t_, event_y_);
        }
        h_next_ = (opt_.fixed_step > 0.0) ? opt_.fixed_step : (opt_.first_step > 0.0) ? opt_.first_step : guess_first_step();
        needs_start_ = false;
        return true;
    }

    void update_limit() { limit_ = implicit() ? std::numeric_limits<double>::infinity() : problem_->step_limit(t_, y_, dir_, warnings_); }

    bool derivative_is_finite() {
        if (std::isfinite(max_abs(k_[0]))) {
            return true;
        }
        const size_t i = static_cast<size_t>(std::find_if(k_[0].begin(), k_[0].end(), [](double v) { return !std::isfinite(v); }) -
                                             k_[0].begin());
        fail(RunState::Undefined, "the right-hand side of " + problem_->describe(i) + " is not defined at t = " + text(t_));
        return false;
    }

    /// Hairer, Norsett and Wanner, section II.4: compares the sizes of y, f and an estimate of y''.
    double guess_first_step() {
        const double d0 = norm(y_);
        const double d1 = norm(k_[0]);
        double h0 = (d0 < 1e-5 || d1 < 1e-5) ? 1e-6 : 0.01 * d0 / d1;
        h0 = std::max(std::min(h0, limit_), resolution());
        // Not beyond the end, where f may be undefined. The result does not depend on the length of the run in any
        // other way, because the end can be moved later; `step` itself does not go beyond it.
        const double trial = std::min(h0, std::abs(t_end_ - t_));
        if (!(trial > 0.0) || trial < resolution()) {
            return (h0 > 0.0) ? h0 : 1e-6;
        }
        for (size_t i = 0; i < n_; ++i) {
            y_new_[i] = y_[i] + dir_ * trial * k_[0][i];
        }
        auto& f1 = implicit() ? g_[0] : k_[1];
        evaluate(t_ + dir_ * trial, y_new_, f1);
        for (size_t i = 0; i < n_; ++i) {
            y_new_[i] = f1[i] - k_[0][i];
        }
        const double d2 = norm(y_new_) / trial;
        const double largest = std::max(d1, d2);
        double h1 = (largest <= 1e-15) ? std::max(1e-6, h0 * 1e-3) : std::pow(0.01 / largest, 0.2);
        if (!std::isfinite(h1) || !(h1 > 0.0) || !std::isfinite(d2)) {
            h1 = h0;
        }
        return std::max(std::min(100.0 * h0, h1), resolution());
    }

    RunState step() {
        for (;;) {
            if (stop_requested()) {
                cancel_.store(false, std::memory_order_relaxed);
                return RunState::Cancelled;
            }
            double h = std::min(h_next_, longest_step());
            bool limited = false;
            if (h > limit_) {
                if (opt_.fixed_step > 0.0) {
                    return fail(RunState::UnstableStep, "the fixed step " + text(h) + " exceeds the stability limit " +
                                                            text(limit_) + " at t = " + text(t_));
                }
                h = limit_;
                limited = true;
            }
            const double span = std::abs(t_end_ - t_);
            const bool last = span <= h * (1.0 + 1e-10);
            if (last) {
                h = span;
            } else if (span < 2.0 * h && opt_.fixed_step == 0.0) {
                h = 0.5 * span; // two equal steps instead of a tiny last one
            }
            const double t_new = last ? t_end_ : t_ + dir_ * h;
            if (!(h > 16.0 * kEps * std::abs(t_)) || t_new == t_ || !std::isfinite(h)) {
                if (last) { // the rest of the interval is not resolved by the time variable
                    t_ = t_end_;
                    return RunState::Ready;
                }
                return stuck();
            }
            // The step that t really makes after rounding, so that y does not run ahead of a t far from 0.
            h = std::abs(t_new - t_);
            const Attempt a = implicit() ? try_implicit(dir_ * h, t_new) : try_explicit(dir_ * h, t_new);
            if (a == Attempt::Cancelled) {
                cancel_.store(false, std::memory_order_relaxed);
                return RunState::Cancelled;
            }
            if (a == Attempt::Rejected) {
                ++counters_.rejected;
                last_rejected_ = true;
                if (opt_.fixed_step > 0.0) {
                    return stuck();
                }
                continue;
            }
            counters_.limited_steps += limited ? 1 : 0;
            return accept(dir_ * h, t_new);
        }
    }

    [[nodiscard]] double grown_beyond() const noexcept { return 1e6 * (1.0 + start_scale_); }

    RunState stuck() {
        const double size = max_abs(y_);
        const std::string at = "t = " + text(t_);
        if (size > grown_beyond()) {
            return fail(RunState::BlowUp, "the solution grows without bound near " + at + " (largest value " + text(size) +
                                              ", " + problem_->describe(largest_component()) + ")");
        }
        if (opt_.fixed_step > 0.0) {
            return fail(RunState::StepTooSmall, "the fixed step gives no result at " + at);
        }
        if (16.0 * kEps * std::abs(t_) > 1e-10 * std::abs(t_end_ - t_start_)) {
            return fail(RunState::StepTooSmall, "the time " + text(t_) + " is so large that the steps needed cannot be " +
                                                    "resolved: count the time from the start of the run");
        }
        return fail(RunState::StepTooSmall,
                    "the tolerance cannot be met beyond " + at +
                        ": the solution may end or jump there, or the system may be stiff");
    }
    [[nodiscard]] size_t largest_component() const noexcept {
        size_t best = 0;
        for (size_t i = 1; i < n_; ++i) {
            best = (std::abs(y_[i]) > std::abs(y_[best])) ? i : best;
        }
        return best;
    }

    RunState accept(double h, double t_new) {
        y_old_.swap(y_);
        y_.swap(y_new_);
        t_old_ = t_;
        h_old_ = h;
        t_ = t_new;
        fsal_ = true;
        dense_valid_ = true;
        jac_current_ = false;
        last_rejected_ = false;
        ++counters_.steps;
        find_events();
        update_limit();
        if (counters_.steps % kPaceSteps == 0) {
            const bool slow = std::abs(t_end_ - t_) * static_cast<double>(kPaceSteps) > 1e7 * std::abs(t_ - pace_start_);
            warnings_ = slow ? (warnings_ | kSlowProgress) : (warnings_ & ~uint32_t{kSlowProgress});
            pace_start_ = t_;
        }
        return RunState::Ready;
    }

    /// After the output of a step has been written: make k_0 = f(t, y) and release the interpolant.
    bool settle() {
        if (!dense_valid_) {
            return true;
        }
        if (!implicit() && fsal_) {
            k_[0].swap(k_[6]);
        } else {
            evaluate(t_, y_, k_[0]);
        }
        dense_valid_ = false;
        return derivative_is_finite();
    }

    // --- output -------------------------------------------------------------

    [[nodiscard]] double row_time(uint64_t k) const noexcept {
        const double t = t_start_ + dir_ * (static_cast<double>(k) * opt_.output_interval);
        return (std::abs(t - t_end_) <= 1e-9 * opt_.output_interval) ? t_end_ : t;
    }
    [[nodiscard]] bool rows_full() const noexcept {
        return rows_.rows() > 0 && rows_.bytes() + 8.0 * static_cast<double>(n_ + 1) > static_cast<double>(opt_.buffer_bytes);
    }

    /// Write the rows that are due up to the current time. Returns false if the buffer is full.
    bool flush_rows() {
        if (first_row_due_) {
            const auto row = rows_.append();
            row[0] = t_;
            std::copy(y_.begin(), y_.end(), row.begin() + 1);
            first_row_due_ = false;
            next_row_ = 1;
        }
        if (!dense_valid_ || opt_.output == OutputMode::None) {
            return true;
        }
        if (opt_.output == OutputMode::EveryStep) {
            if (next_row_ <= counters_.steps) {
                if (rows_full()) {
                    return false;
                }
                write_row(t_);
                next_row_ = counters_.steps + 1;
            }
            return true;
        }
        for (double t = row_time(next_row_); (t - t_) * dir_ <= 0.0; t = row_time(next_row_)) {
            if (rows_full()) {
                return false;
            }
            write_row(t);
            ++next_row_;
        }
        return true;
    }

    void write_row(double t) {
        const auto row = rows_.append();
        row[0] = t;
        if (t == t_) {
            std::copy(y_.begin(), y_.end(), row.begin() + 1);
        } else {
            interpolate((t - t_old_) / h_old_, row.subspan(1));
        }
    }

    // --- interpolation within the last step ------------------------------------

    struct Interpolant {
        std::array<const double*, 7> v{};
        std::array<double, 7> w{};
        size_t terms = 0;
        const double* base = nullptr;
        [[nodiscard]] double operator()(size_t i) const noexcept {
            double sum = 0.0;
            for (size_t s = 0; s < terms; ++s) {
                sum += w[s] * v[s][i];
            }
            return base[i] + sum;
        }
    };
    [[nodiscard]] Interpolant interpolant(double theta) const noexcept {
        Interpolant p;
        p.base = y_old_.data();
        if (implicit()) {
            const auto w = radau5::interpolation_weights(theta);
            p.terms = 3;
            for (size_t s = 0; s < 3; ++s) {
                p.w[s] = w[s];
                p.v[s] = z_[s].data();
            }
        } else {
            const auto w = rk54::interpolation_weights(theta);
            p.terms = 7;
            for (size_t s = 0; s < 7; ++s) {
                p.w[s] = h_old_ * w[s];
                p.v[s] = k_[s].data();
            }
        }
        return p;
    }
    void interpolate(double theta, std::span<double> out) const noexcept {
        const Interpolant p = interpolant(theta);
        for (size_t i = 0; i < n_; ++i) {
            out[i] = p(i);
        }
    }

    // --- events ---------------------------------------------------------------

    void refresh_event_inputs(std::span<const double> y) {
        for (const uint32_t i : problem_->event_inputs()) {
            event_y_[i] = y[i];
        }
    }
    [[nodiscard]] double event_at(size_t k, double theta) {
        if (theta == 1.0) {
            refresh_event_inputs(y_);
            return problem_->event(k, t_, event_y_);
        }
        const Interpolant p = interpolant(theta);
        for (const uint32_t i : problem_->event_inputs()) {
            event_y_[i] = p(i);
        }
        return problem_->event(k, t_old_ + theta * h_old_, event_y_);
    }
    /// From strictly one side to zero or the other side. A value of 0 at the start of a step has already been counted.
    [[nodiscard]] static bool crosses(double before, double after, int32_t direction) noexcept {
        return (direction >= 0 && before < 0.0 && after >= 0.0) || (direction <= 0 && before > 0.0 && after <= 0.0);
    }

    /// Find the crossings in the step that was just accepted, record them in the order of time, and move the state
    /// to the first one that stops the run.
    void find_events() {
        const auto rules = problem_->events();
        if (rules.empty()) {
            return;
        }
        struct Found {
            double theta;
            size_t event;
        };
        std::vector<Found> found;
        const double samples = static_cast<double>(opt_.event_samples);
        for (size_t k = 0; k < rules.size(); ++k) {
            double left = 0.0;
            double before = event_value_[k];
            for (uint32_t j = 1; j <= opt_.event_samples; ++j) {
                const double right = (j == opt_.event_samples) ? 1.0 : static_cast<double>(j) / samples;
                const double after = event_at(k, right);
                if (crosses(before, after, rules[k].direction)) {
                    // Bisection. `hi` stays on the far side, so the run can continue from there without
                    // meeting the same crossing again.
                    double lo = left;
                    double hi = right;
                    const double resolution = 2.0 * kEps * std::max(std::abs(t_old_), std::abs(t_)) / std::abs(h_old_);
                    while (hi - lo > resolution) {
                        const double mid = 0.5 * (lo + hi);
                        if (!(mid > lo && mid < hi)) {
                            break;
                        }
                        (crosses(before, event_at(k, mid), rules[k].direction) ? hi : lo) = mid;
                    }
                    // At a pole the values grow on both sides instead of becoming small, and the sign may also change
                    // across a gap where the function is undefined; neither is a crossing. A finite jump is one.
                    double below = (lo == left) ? before : event_at(k, lo);
                    if (std::isnan(below)) { // only at the place of a jump, as for |y| / y, or before it as well?
                        below = event_at(k, std::max(left, lo - 4.0 * resolution));
                    }
                    below = std::abs(below);
                    const double above = std::abs(event_at(k, hi));
                    if (std::isfinite(below) && !(std::min(below, above) > 2.0 * std::max(std::abs(before), std::abs(after)))) {
                        found.push_back({hi, k});
                    }
                }
                left = right;
                before = after;
            }
            event_value_[k] = before;
        }
        std::stable_sort(found.begin(), found.end(), [](const Found& a, const Found& b) { return a.theta < b.theta; });
        double end = 1.0;
        for (const Found& f : found) {
            if (rules[f.event].stop) {
                end = f.theta;
                event_stop_ = true;
                break;
            }
        }
        for (const Found& f : found) {
            if (f.theta > end) {
                break;
            }
            const auto row = events_.append();
            row[0] = (f.theta == 1.0) ? t_ : t_old_ + f.theta * h_old_;
            row[1] = static_cast<double>(f.event);
            if (f.theta == 1.0) {
                std::copy(y_.begin(), y_.end(), row.begin() + 2);
            } else {
                interpolate(f.theta, row.subspan(2));
            }
        }
        if (event_stop_ && end < 1.0) {
            interpolate(end, y_new_);
            y_.swap(y_new_);
            t_ = t_old_ + end * h_old_;
            fsal_ = false;
            refresh_event_inputs(y_);
            for (size_t k = 0; k < rules.size(); ++k) {
                event_value_[k] = problem_->event(k, t_, event_y_);
            }
        }
    }

    // --- Dormand-Prince 5(4) ---------------------------------------------------------

    Attempt try_explicit(double h, double t_new) {
        for (size_t s = 1; s < rk54::kStages; ++s) {
            if (stop_requested()) {
                return Attempt::Cancelled;
            }
            // Blocks that fit into the cache; the result does not depend on the block length.
            constexpr size_t kBlock = 1024;
            for (size_t from = 0; from < n_; from += kBlock) {
                const size_t to = std::min(n_, from + kBlock);
                std::array<double, kBlock> sum{};
                for (size_t j = 0; j < s; ++j) {
                    const double a = rk54::a[s][j];
                    if (a == 0.0) {
                        continue;
                    }
                    const double* k = k_[j].data() + from;
                    for (size_t i = 0; i < to - from; ++i) {
                        sum[i] += a * k[i];
                    }
                }
                for (size_t i = from; i < to; ++i) {
                    stage_[i] = y_[i] + h * sum[i - from];
                }
            }
            evaluate((rk54::c[s] == 1.0) ? t_new : t_ + rk54::c[s] * h, stage_, k_[s]);
            if (s == 5) {
                stage6_.swap(stage_);
            }
        }
        y_new_.swap(stage_);

        const bool fixed = opt_.fixed_step > 0.0;
        // Fixed steps are judged by the size of the solution, for the warning only.
        const double floor = fixed ? 1e-3 * std::max(max_abs(y_), max_abs(y_new_)) : 0.0;
        double err = 0.0;
        double slope = 0.0;
        double distance = 0.0;
        for (size_t i = 0; i < n_; ++i) {
            double e = 0.0;
            for (size_t s = 0; s < rk54::kStages; ++s) {
                e += rk54::e[s] * k_[s][i];
            }
            const double size = std::max(std::abs(y_[i]), std::abs(y_new_[i]));
            const double scale = fixed ? 0.1 * std::max(size, floor) : tolerance(i, size);
            err = nan_max(err, (e == 0.0) ? 0.0 : std::abs(h * e) / scale);
            const double df = k_[6][i] - k_[5][i];
            const double dy = y_new_[i] - stage6_[i];
            slope += df * df;
            distance += dy * dy;
        }
        if (fixed) {
            if (!std::isfinite(max_abs(y_new_)) || !std::isfinite(max_abs(k_[6]))) {
                return Attempt::Rejected;
            }
            warnings_ |= (err <= 1.0) ? 0U : uint32_t{kFixedStep};
            return Attempt::Accepted;
        }
        // Controller with a memory of the previous error (Hairer, Norsett and Wanner, section IV.2).
        constexpr double kBeta = 0.04;
        constexpr double kSafety = 0.9;
        const double size = std::abs(h);
        if (!std::isfinite(err)) {
            h_next_ = 0.2 * size;
            return Attempt::Rejected;
        }
        const double raw = std::pow(err, 0.2 - 0.75 * kBeta);
        if (err > 1.0) {
            h_next_ = size * std::max(0.2, kSafety / raw);
            return Attempt::Rejected;
        }
        const double memory = std::pow(err_old_ > 0.0 ? err_old_ : 1e-4, kBeta);
        double factor = (raw > 0.0) ? std::min(10.0, kSafety * memory / raw) : 10.0;
        factor = std::max(factor, 0.2);
        if (last_rejected_) {
            factor = std::min(factor, 1.0);
        }
        h_next_ = size * factor;
        err_old_ = std::max(err, 1e-4);
        watch_stiffness(size, slope, distance);
        return Attempt::Accepted;
    }

    /// |h| times an estimate of the dominant eigenvalue close to the end of the stability interval (3.3) in 15 steps
    /// that are not interrupted by 6 others means that stability sets the step. With this controller the step
    /// settles near 3.07, so the bound is lower than the 3.25 of the original program.
    void watch_stiffness(double h, double slope, double distance) noexcept {
        if (distance > 0.0 && h * std::sqrt(slope / distance) > 2.5) {
            stiff_misses_ = 0;
            // The advice is of use only where the implicit method is available.
            if (++stiff_hits_ >= 15 && problem_->jacobian_pattern() != nullptr) {
                warnings_ |= kStiff;
            }
        } else if (stiff_hits_ > 0 && ++stiff_misses_ >= 6) {
            stiff_hits_ = 0;
        }
    }

    // --- Radau IIA of order 5 -------------------------------------------------------

    /// Form and factorize (mu / h) I - J for the real and the complex eigenvalue.
    [[nodiscard]] bool factorize(double h) {
        const SparsePattern& a = *problem_->jacobian_pattern();
        const double real = radau5::kRealEigenvalue / h;
        const Complex complex = {radau5::kComplexEigenvalue.re / h, radau5::kComplexEigenvalue.im / h};
        real_.clear();
        complex_.clear();
        for (size_t r = 0; r < n_; ++r) {
            const size_t i = order_.position[r];
            for (size_t e = a.row_start[r]; e < a.row_start[r + 1]; ++e) {
                const size_t j = order_.position[a.column[e]];
                real_.at(i, j) = -jac_[e];
                complex_.at(i, j).re = -jac_[e];
            }
            real_.at(i, i) += real;
            complex_.at(i, i).re += complex.re;
            complex_.at(i, i).im += complex.im;
        }
        ++counters_.factorizations;
        const auto stop = [this] { return stop_requested(); };
        return real_.factor(stop) && complex_.factor(stop);
    }

    /// Solve with the real matrix; `v` is in the order of the problem.
    void solve_real(std::span<double> v) {
        for (size_t i = 0; i < n_; ++i) {
            r_[i] = v[order_.order[i]];
        }
        real_.solve(r_);
        for (size_t i = 0; i < n_; ++i) {
            v[order_.order[i]] = r_[i];
        }
    }

    Attempt try_implicit(double h, double t_new) {
        const double size = std::abs(h);
        if (!jac_current_) {
            problem_->jacobian(t_, y_, jac_);
            // A derivative that is infinite, as for sqrt at 0, only slows the iteration down if it is left out.
            for (double& v : jac_) {
                v = std::isfinite(v) ? v : 0.0;
            }
            ++counters_.jacobians;
            jac_current_ = true;
        }
        const auto shrink = [&](double factor) {
            h_next_ = size * factor;
            return Attempt::Rejected;
        };
        if (!factorize(h)) {
            return stop_requested() ? Attempt::Cancelled : shrink(0.5);
        }

        // Starting values: the interpolant of the previous step, continued.
        for (size_t s = 0; s < 3; ++s) {
            if (predictor_) {
                const Interpolant p = interpolant((t_ + radau5::c[s] * h - t_old_) / h_old_);
                for (size_t i = 0; i < n_; ++i) {
                    z_new_[s][i] = p(i) - y_[i];
                }
            } else {
                std::fill(z_new_[s].begin(), z_new_[s].end(), 0.0);
            }
        }
        for (size_t i = 0; i < n_; ++i) {
            for (size_t s = 0; s < 3; ++s) {
                w_[s][i] = radau5::TI[s][0] * z_new_[0][i] + radau5::TI[s][1] * z_new_[1][i] + radau5::TI[s][2] * z_new_[2][i];
            }
        }

        // With a fixed step the stage equations are solved almost to rounding, whatever the tolerances: changes are
        // measured by the size of the component, or by 1e-5 of the largest one if that is more.
        const bool fixed = opt_.fixed_step > 0.0;
        const double extent = fixed ? max_abs(y_) : 0.0;
        const double largest = std::max((extent > 0.0) ? extent : size * max_abs(k_[0]), std::numeric_limits<double>::min());
        const double floor = 1e-5 * largest;
        const auto scale = [&](size_t i) {
            const double y = std::abs(y_[i]);
            return fixed ? std::max({y, std::min(size * std::abs(k_[0][i]), largest), floor}) : tolerance(i, y);
        };
        const double goal = fixed ? 1e-14 : std::max(10.0 * kEps / opt_.rel_tol, std::min(0.03, std::sqrt(opt_.rel_tol)));
        const int max_iterations = fixed ? 50 : radau5::kMaxIterations;
        const double mu = radau5::kRealEigenvalue / h;
        const Complex nu = {radau5::kComplexEigenvalue.re / h, radau5::kComplexEigenvalue.im / h};
        double previous = 0.0;
        bool converged = false;
        int iterations = 0;
        while (!converged && iterations < max_iterations) {
            for (size_t s = 0; s < 3; ++s) {
                if (stop_requested()) {
                    return Attempt::Cancelled;
                }
                for (size_t i = 0; i < n_; ++i) {
                    y_new_[i] = y_[i] + z_new_[s][i];
                }
                evaluate((s == 2) ? t_new : t_ + radau5::c[s] * h, y_new_, g_[s]);
            }
            for (size_t i = 0; i < n_; ++i) {
                const size_t o = order_.order[i];
                std::array<double, 3> f{};
                for (size_t s = 0; s < 3; ++s) {
                    f[s] = radau5::TI[s][0] * g_[0][o] + radau5::TI[s][1] * g_[1][o] + radau5::TI[s][2] * g_[2][o];
                }
                r_[i] = f[0] - mu * w_[0][o];
                const Complex wc = nu * Complex{w_[1][o], w_[2][o]};
                c_[i] = {f[1] - wc.re, f[2] - wc.im};
            }
            real_.solve(r_);
            complex_.solve(c_);
            double change = 0.0;
            for (size_t i = 0; i < n_; ++i) {
                const double moved = nan_max(std::abs(r_[i]), nan_max(std::abs(c_[i].re), std::abs(c_[i].im)));
                change = nan_max(change, moved / scale(order_.order[i]));
            }
            ++iterations;
            if (!std::isfinite(change)) {
                break;
            }
            const double rate = (iterations > 1 && previous > 0.0) ? change / previous : 0.0;
            // At the rounding level of the iteration the changes stop decreasing; that is convergence, too.
            const bool stalled = rate >= 1.0;
            if (iterations > 1 && stalled && !(fixed && change < 1e-9)) {
                break;
            }
            if (iterations > 1 && !fixed &&
                std::pow(rate, max_iterations - iterations) / (1.0 - rate) * change > goal && change > goal) {
                break;
            }
            for (size_t i = 0; i < n_; ++i) {
                const size_t o = order_.order[i];
                w_[0][o] += r_[i];
                w_[1][o] += c_[i].re;
                w_[2][o] += c_[i].im;
            }
            for (size_t i = 0; i < n_; ++i) {
                for (size_t s = 0; s < 3; ++s) {
                    z_new_[s][i] = radau5::T[s][0] * w_[0][i] + radau5::T[s][1] * w_[1][i] + radau5::T[s][2] * w_[2][i];
                }
            }
            converged = change == 0.0 || stalled || (iterations > 1 && rate / (1.0 - rate) * change < goal);
            previous = change;
        }
        if (!converged) {
            return shrink(0.5);
        }
        for (size_t i = 0; i < n_; ++i) {
            y_new_[i] = y_[i] + z_new_[2][i];
        }
        if (fixed) {
            z_.swap(z_new_);
            predictor_ = true;
            return std::isfinite(max_abs(y_new_)) ? Attempt::Accepted : Attempt::Rejected;
        }

        // Error estimate, filtered by the real matrix so that it stays bounded for stiff components.
        auto& ze = w_[0];
        auto& error = w_[1];
        for (size_t i = 0; i < n_; ++i) {
            ze[i] = (radau5::e[0] * z_new_[0][i] + radau5::e[1] * z_new_[1][i] + radau5::e[2] * z_new_[2][i]) / h;
            error[i] = k_[0][i] + ze[i];
        }
        solve_real(error);
        double err = error_norm(error);
        if (err > 1.0 && (last_rejected_ || h_control_ == 0.0)) {
            for (size_t i = 0; i < n_; ++i) {
                w_[2][i] = y_[i] + error[i];
            }
            evaluate(t_, w_[2], g_[0]);
            for (size_t i = 0; i < n_; ++i) {
                error[i] = g_[0][i] + ze[i];
            }
            solve_real(error);
            err = error_norm(error);
        }
        if (!std::isfinite(err)) {
            return shrink(0.2);
        }
        const double work = radau5::kMaxIterations;
        const double safety = 0.9 * (2.0 * work + 1.0) / (2.0 * work + iterations);
        double factor = (err > 0.0) ? std::pow(err, -0.25) : 10.0;
        if (h_control_ > 0.0 && err_old_ > 0.0 && err > 0.0) { // Gustafsson's predictive controller
            factor *= std::min(1.0, size / h_control_ * std::pow(err_old_ / err, 0.25));
        }
        if (err > 1.0) {
            return shrink(std::max(0.2, safety * factor));
        }
        factor = std::clamp(safety * factor, 0.2, 8.0);
        if (last_rejected_) {
            factor = std::min(factor, 1.0);
        }
        h_next_ = size * factor;
        h_control_ = size;
        err_old_ = std::max(err, 1e-10);
        z_.swap(z_new_);
        predictor_ = true;
        return Attempt::Accepted;
    }

    [[nodiscard]] double error_norm(std::span<const double> v) const noexcept {
        double largest = 0.0;
        for (size_t i = 0; i < n_; ++i) {
            largest = nan_max(largest, std::abs(v[i]) / tolerance(i, std::max(std::abs(y_[i]), std::abs(y_new_[i]))));
        }
        return largest;
    }

    void publish() noexcept {
        constexpr auto relaxed = std::memory_order_relaxed;
        shared_.t.store(t_, relaxed);
        shared_.t_start.store(t_start_, relaxed);
        shared_.t_end.store(t_end_, relaxed);
        shared_.step.store(std::abs(h_old_), relaxed);
        shared_.limit.store(limit_, relaxed);
        shared_.steps.store(counters_.steps, relaxed);
        shared_.rejected.store(counters_.rejected, relaxed);
        shared_.rhs.store(counters_.rhs, relaxed);
        shared_.jacobians.store(counters_.jacobians, relaxed);
        shared_.factorizations.store(counters_.factorizations, relaxed);
        shared_.limited.store(counters_.limited_steps, relaxed);
        shared_.warnings.store(warnings_, relaxed);
    }

    struct Shared {
        std::atomic<double> t{0.0}, t_start{0.0}, t_end{0.0}, step{0.0}, limit{0.0};
        std::atomic<uint64_t> steps{0}, rejected{0}, rhs{0}, jacobians{0}, factorizations{0}, limited{0};
        std::atomic<uint32_t> warnings{0};
    };

    std::unique_ptr<Problem> problem_;
    SimulationOptions opt_;
    size_t n_ = 0;

    // The state of the run. h_next_, h_control_ and limit_ are positive; h_old_ has the sign of the direction.
    RunState state_ = RunState::Ready;
    std::string message_;
    double t_ = 0.0;
    double t_start_ = 0.0;
    double t_end_ = 0.0;
    double dir_ = 1.0;
    double t_old_ = 0.0;
    double h_old_ = 0.0;
    double h_next_ = 0.0;
    double h_control_ = 0.0; // implicit method: size and error of the previous accepted step
    double err_old_ = 0.0;
    double limit_ = std::numeric_limits<double>::infinity();
    double start_scale_ = 0.0;
    double pace_start_ = 0.0; // time at the last multiple of kPaceSteps steps
    uint32_t warnings_ = 0;
    uint64_t next_row_ = 0;
    Counters counters_;
    uint64_t stiff_hits_ = 0;
    uint64_t stiff_misses_ = 0;
    bool watch_time_ = true; // see longest_step
    bool started_ = false;
    bool needs_start_ = true;
    bool first_row_due_ = false;
    bool dense_valid_ = false; // the interpolant of the last step is still needed for output
    bool fsal_ = false;        // the last stage of the explicit method is f(t, y)
    bool predictor_ = false;   // z_, y_old_, t_old_ and h_old_ describe the previous step
    bool last_rejected_ = false;
    bool event_stop_ = false;
    std::vector<double> y_, y_old_, y_new_, stage_, stage6_;
    std::array<std::vector<double>, 7> k_;
    std::vector<double> event_value_; // event functions at the current state
    std::vector<double> event_y_;
    detail::RowBuffer rows_;
    detail::RowBuffer events_;

    // Implicit method.
    BandOrdering order_;
    size_t pattern_entries_ = 0;
    std::array<std::vector<double>, 3> z_, z_new_, w_, g_;
    std::vector<double> r_;
    std::vector<Complex> c_;
    std::vector<double> jac_;
    bool jac_current_ = false;
    BandLU<double> real_;
    BandLU<Complex> complex_;

    std::atomic<bool> cancel_{false};
    Shared shared_;
};

} // namespace cartesian::applicate
