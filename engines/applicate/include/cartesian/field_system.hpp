#pragma once

#include "cartesian/cfl.hpp"
#include "cartesian/ode_system.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <numbers>
#include <span>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

/// Field equations u_t = F + G1_x + G2_y + G3_z for one or several fields on a uniform grid in one, two or three
/// dimensions. F is a tape in t, x, y, z, the fields, their first and second derivatives and parameters. The fluxes
/// G are optional tapes in the same quantities without the second derivatives; they are evaluated half way between
/// the nodes, so that what leaves one node enters the next. Space is discretized with centred differences of second
/// order; `Simulation` advances the values at the nodes with the explicit method. An equation of second order in
/// time is written as two fields: u_t = v, v_t = F.
namespace cartesian::applicate {

/// What a tape can read of each field, in this order. A flux reads U to Z only.
enum class FieldSlot : uint32_t { U = 0, X, Y, Z, XX, YY, ZZ, XY, XZ, YZ };
inline constexpr size_t kFieldSlots = 10;

/// Inputs of a field tape: 0 is t, 1 to 3 are x, y, z, then ten slots per field, then the parameters.
[[nodiscard]] constexpr uint32_t field_input(size_t field, FieldSlot slot) noexcept {
    return static_cast<uint32_t>(4 + kFieldSlots * field) + static_cast<uint32_t>(slot);
}
[[nodiscard]] constexpr uint32_t field_parameter(size_t num_fields, size_t parameter) noexcept {
    return static_cast<uint32_t>(4 + kFieldSlots * num_fields + parameter);
}

enum class Boundary : int32_t {
    Periodic = 0,
    Fixed = 1,    // the value at the boundary node keeps its initial value
    ZeroFlux = 2, // the derivative across the boundary is zero (values are mirrored at the boundary node); for an
                  // equation with fluxes the whole flux through the end is zero
    Outflow = 3   // the field continues as a straight line, so that differences look only inwards: for transport that
                  // leaves the grid
};

/// Periodic axes have nodes origin + i * length / nodes; other axes include both ends, so the spacing is
/// length / (nodes - 1). Axes beyond the dimension have one node at their origin.
struct FieldGrid {
    size_t dimension = 1;
    std::array<size_t, 3> nodes{1, 1, 1};
    std::array<double, 3> origin{0.0, 0.0, 0.0};
    std::array<double, 3> length{1.0, 1.0, 1.0};
};

/// Boundary of one field: [axis][0] at the lower end, [axis][1] at the upper end.
using FieldBoundary = std::array<std::array<Boundary, 2>, 3>;

/// The limit of log ||B^k|| / k, which is the logarithm of the spectral radius, from k = 2^40; -infinity if a power
/// vanishes. The value is an upper bound apart from rounding, and close unless the matrix is extremely unbalanced.
[[nodiscard]] inline double log_spectral_radius(std::vector<double> b, size_t m) {
    constexpr int kSquarings = 40;
    double result = 0.0; // the power is b * exp(k * result)
    double weight = 1.0; // 1 / k
    std::vector<double> next(m * m);
    const auto row_norm = [&] {
        double worst = 0.0;
        for (size_t i = 0; i < m; ++i) {
            double sum = 0.0;
            for (size_t j = 0; j < m; ++j) {
                sum += std::abs(b[i * m + j]);
            }
            worst = nan_max(worst, sum);
        }
        return worst;
    };
    for (int s = 0; s <= kSquarings; ++s) {
        const double norm = row_norm();
        if (norm == 0.0) {
            return -std::numeric_limits<double>::infinity();
        }
        for (double& v : b) {
            v /= norm;
        }
        result += weight * std::log(norm);
        if (s == kSquarings) {
            break;
        }
        for (size_t i = 0; i < m; ++i) {
            for (size_t j = 0; j < m; ++j) {
                double sum = 0.0;
                for (size_t k = 0; k < m; ++k) {
                    sum += b[i * m + k] * b[k * m + j];
                }
                next[i * m + j] = sum;
            }
        }
        b.swap(next);
        weight *= 0.5;
    }
    return result;
}

/// Upper bound of the spectral radius of a matrix with non-negative entries.
[[nodiscard]] inline double spectral_radius_bound(std::vector<double> b, size_t m) {
    return std::exp(log_spectral_radius(std::move(b), m));
}

/// Largest row sum of |a_ij|.
[[nodiscard]] inline double row_sum_norm(std::span<const double> a, size_t m) noexcept {
    double worst = 0.0;
    for (size_t i = 0; i < m; ++i) {
        double sum = 0.0;
        for (size_t j = 0; j < m; ++j) {
            sum += std::abs(a[i * m + j]);
        }
        worst = nan_max(worst, sum);
    }
    return worst;
}

/// Largest real part of the eigenvalues of A, the rate at which solutions of y' = A y can grow, to a relative accuracy
/// near rounding with respect to the norm of A. It is the logarithm of the spectral radius of exp(A).
[[nodiscard]] inline double growth_rate(std::vector<double> a, size_t m) {
    const double size = row_sum_norm(a, m);
    if (!(size > 0.0) || !std::isfinite(size)) {
        return size;
    }
    std::vector<double> power(m * m, 0.0); // terms of the exponential series of A / size
    std::vector<double> sum(m * m, 0.0);
    for (size_t i = 0; i < m; ++i) {
        power[i * m + i] = sum[i * m + i] = 1.0;
    }
    std::vector<double> next(m * m);
    for (int k = 1; k <= 20; ++k) {
        for (size_t i = 0; i < m; ++i) {
            for (size_t j = 0; j < m; ++j) {
                double v = 0.0;
                for (size_t l = 0; l < m; ++l) {
                    v += power[i * m + l] * (a[l * m + j] / size);
                }
                next[i * m + j] = v / k;
                sum[i * m + j] += next[i * m + j];
            }
        }
        power.swap(next);
    }
    return size * log_spectral_radius(std::move(sum), m);
}

class FieldSystem final : public Problem {
public:
    /// One tape and one boundary per field; fluxes either none or one per field and axis, field by field.
    FieldSystem(const FieldGrid& grid, std::span<const CartesianTapeView> equations, std::span<const FieldBoundary> boundaries,
                std::span<const double> parameters = {}, std::span<const CartesianTapeView> fluxes = {})
        : grid_(grid), m_(equations.size()), boundary_(boundaries.begin(), boundaries.end()),
          parameters_(parameters.begin(), parameters.end()) {
        check_grid();
        inputs_ = 4 + kFieldSlots * m_ + parameters_.size();
        if (!fluxes.empty() && fluxes.size() != m_ * grid_.dimension) {
            throw std::invalid_argument("either no fluxes or one per field and axis are needed");
        }
        f_.add(equations, inputs_, "field equation");
        g_.add(fluxes, inputs_, "flux");
        find_slots();
        for (size_t a = 0; a < 3; ++a) {
            const bool active = a < grid_.dimension;
            const bool periodic = active && boundary_[0][a][0] == Boundary::Periodic;
            const double cells = static_cast<double>(periodic ? grid_.nodes[a] : grid_.nodes[a] - 1);
            spacing_[a] = active ? grid_.length[a] / cells : 1.0;
            ghost_[a] = active ? 1 : 0;
            padded_[a] = grid_.nodes[a] + 2 * ghost_[a];
        }
        stride_ = {1, padded_[0], padded_[0] * padded_[1]};
        scalar_.resize(std::max(f_.registers(), g_.registers()));
        dual_.resize(scalar_.size());
        constant_limit_ = coefficients_are_constant(f_) && coefficients_are_constant(g_);
        find_field_dependent_diffusion();
    }

    [[nodiscard]] size_t size() const noexcept override { return m_ * points_; }
    [[nodiscard]] size_t fields() const noexcept { return m_; }
    [[nodiscard]] size_t points() const noexcept { return points_; }
    [[nodiscard]] const FieldGrid& grid() const noexcept { return grid_; }
    [[nodiscard]] double spacing(size_t axis) const noexcept { return spacing_[axis]; }
    [[nodiscard]] double coordinate(size_t axis, size_t i) const noexcept {
        return grid_.origin[axis] + static_cast<double>(i) * spacing_[axis];
    }
    /// Position of a node in the state: field by field, x fastest.
    [[nodiscard]] size_t index(size_t field, size_t i, size_t j = 0, size_t k = 0) const noexcept {
        return ((field * grid_.nodes[2] + k) * grid_.nodes[1] + j) * grid_.nodes[0] + i;
    }

    /// Values of initial fields given by tapes with the same inputs, which must not read any field.
    [[nodiscard]] std::vector<double> sample(std::span<const CartesianTapeView> initial, double t) const {
        if (initial.size() != m_) {
            throw std::invalid_argument("one initial expression per field is needed");
        }
        TapeStore store;
        store.add(initial, inputs_, "initial expression");
        std::vector<uint32_t> in;
        for (size_t f = 0; f < m_; ++f) {
            store.inputs(f, 4, 4 + kFieldSlots * m_, in);
            if (!in.empty()) {
                throw DefinitionError("initial expression " + std::to_string(f + 1) + " must not depend on a field", 100, f);
            }
        }
        std::vector<double> out(size());
        std::vector<detail::Lanes<double, 1>> regs(store.registers());
        for (size_t f = 0; f < m_; ++f) {
            const CartesianTapeView tape = store.view(f);
            for_each_node([&](size_t i, size_t j, size_t k) {
                const std::array<double, 4> at = {t, coordinate(0, i), coordinate(1, j), coordinate(2, k)};
                detail::run_tape<double, 1>(tape, regs.data(), [&](uint32_t s, size_t) noexcept {
                    return (s < 4) ? at[s] : parameters_[s - 4 - kFieldSlots * m_];
                });
                out[index(f, i, j, k)] = regs[tape.output_reg].c[0][0];
            });
        }
        return out;
    }

    void rhs(double t, std::span<const double> y, std::span<double> f) override {
        load_fields(y);
        for_each_block([&](size_t i, size_t j, size_t k, size_t count) {
            gather(i, j, k, count);
            for (size_t field = 0; field < m_; ++field) {
                const CartesianTapeView tape = f_.view(field);
                detail::run_tape<double, kLanes>(tape, scalar_.data(),
                                                 [&](uint32_t s, size_t lane) noexcept { return input(s, lane, t); });
                const double* const value = scalar_[tape.output_reg].c[0];
                double* const out = f.data() + index(field, i, j, k);
                for (size_t lane = 0; lane < count; ++lane) {
                    out[lane] = is_fixed(field, i + lane, j, k) ? 0.0 : value[lane];
                }
            }
        });
        for (size_t axis = 0; g_.size() != 0 && axis < grid_.dimension; ++axis) {
            add_flux_differences(axis, t, f);
        }
    }

    [[nodiscard]] bool depends_on_time() const noexcept override { return f_.reads(0) || g_.reads(0); }

    /// The equation is linearized about the current field, separately at every node, and every flux half way between
    /// two nodes. For a periodic problem with constant coefficients and a wave exp(i theta), the matrix of the
    /// linearized scheme is S(theta) + O(theta): S diagonal with real part in [-R, 0] and imaginary part in [-I, I],
    /// and |O| <= B entry by entry. All eigenvalues then lie within the distance rho(B) of the values of S
    /// (Gershgorin's theorem after scaling with the Perron vector of B). R, I and B are maxima over the nodes, plus
    /// for every axis the maxima over the fluxes. A step h is stable if h (R / kReal + (I + rho(B)) / kDisc) <= 1,
    /// because the region spanned by these lengths is convex and stable. Eigenvalues with positive real part, that is,
    /// growing solutions, are outside this argument; a factor 0.9 is left for the variation of the coefficients.
    ///
    /// The same derivatives show negative diffusion, diffusion that vanishes, and transport that does not fit the end.
    [[nodiscard]] double step_limit(double t, std::span<const double> y, double direction, uint32_t& warnings) override {
        if (constant_limit_ && cached_limit_ > 0.0) {
            warnings |= cached_warnings_;
            return cached_limit_;
        }
        load_fields(y);
        uint32_t found = 0;
        Bounds total(m_);
        std::vector<std::array<double, 3>> largest(m_, {0.0, 0.0, 0.0});
        std::vector<std::array<double, 3>> smallest(m_);
        for (auto& v : smallest) {
            v.fill(std::numeric_limits<double>::infinity());
        }
        Speeds speeds(m_);
        SignCheck diffusion;
        for_each_block([&](size_t i, size_t j, size_t k, size_t count) {
            gather(i, j, k, count);
            for (size_t row = 0; row < m_; ++row) {
                Transport own{};
                const auto evolves = [&](size_t lane) { return !is_fixed(row, i + lane, j, k); };
                bound_derivatives(f_, row, slots_.of(row), row, kNoAxis, t, count, evolves, total, own);
                for (size_t a = 0; a < grid_.dimension; ++a) {
                    for (size_t lane = 0; lane < count; ++lane) {
                        const std::array<size_t, 3> at = {i + lane, j, k};
                        const double c = direction * own.first[a][lane];
                        const double d = direction * own.second[a][lane];
                        note_speed(speeds[row][a], row, a, at[a] == 0, at[a] + 1 == grid_.nodes[a], c, d != 0.0);
                        if (evolves(lane)) {
                            if (mixed_diffusion_[row] == 0) {
                                diffusion.note(d);
                            }
                            if (nonlinear_diffusion_[row][a]) {
                                largest[row][a] = std::max(largest[row][a], std::abs(d));
                                smallest[row][a] = std::min(smallest[row][a], std::abs(d));
                            }
                        }
                    }
                }
            }
        });
        for (size_t row = 0; row < m_; ++row) {
            for (size_t a = 0; a < 3; ++a) {
                found |= (smallest[row][a] < 1e-6 * largest[row][a]) ? uint32_t{kDegenerate} : 0U;
            }
        }
        for (size_t a = 0; g_.size() != 0 && a < grid_.dimension; ++a) {
            Bounds bounds(m_);
            for_each_face_block(a, [&](const std::array<size_t, 3>& at, size_t count) {
                gather_face(a, at, count);
                for (size_t row = 0; row < m_; ++row) {
                    const size_t tape = row * grid_.dimension + a;
                    const auto position = [&](size_t lane) { return at[a] + (a == 0 ? lane : 0); };
                    Transport own{};
                    const auto open = [&](size_t lane) { return !is_closed(row, a, position(lane)); };
                    bound_derivatives(g_, tape, flux_slots_.of(tape), row, a, t, count, open, bounds, own);
                    for (size_t lane = 0; lane < count; ++lane) {
                        const double c = direction * own.first[a][lane];
                        const double d = direction * own.second[a][lane];
                        note_speed(speeds[row][a], row, a, position(lane) == 1, position(lane) + 1 == grid_.nodes[a], c, d != 0.0);
                        if (mixed_diffusion_[row] == 0 && open(lane)) {
                            diffusion.note(d);
                        }
                    }
                }
            });
            total.real += bounds.real;
            total.imaginary += bounds.imaginary;
            for (size_t n = 0; n < m_ * m_; ++n) {
                total.coupling[n] += bounds.coupling[n];
            }
        }
        found |= diffusion.negative() ? uint32_t{kIllPosed} : 0U;
        for (const auto& field : speeds) {
            for (const Speed& s : field) {
                found |= (s.conflicting > 1e-6 * s.largest) ? uint32_t{kBoundary} : 0U;
            }
        }
        const double rho = (m_ > 1) ? spectral_radius_bound(std::move(total.coupling), m_) : 0.0;
        const double inverse = total.real / rk54::kReal + (total.imaginary + rho) / rk54::kDisc;
        const double limit = (inverse > 0.0) ? 0.9 / inverse : std::numeric_limits<double>::infinity();
        cached_limit_ = limit;
        cached_warnings_ = found;
        warnings |= found;
        return limit;
    }
    [[nodiscard]] double step_limit(double t, std::span<const double> y) {
        uint32_t ignored = 0;
        return step_limit(t, y, 1.0, ignored);
    }

    /// Whether the linearized equation is ill-posed: at some of the nodes, the growth rate of waves keeps rising when
    /// the wave becomes shorter, up to the shortest that the grid can hold. Then no solution depends continuously on
    /// the data, and results depend on the grid. This covers coupled fields, such as a wave equation with the wrong
    /// sign, and mixed derivatives. Also whether, for the fields with an outflow end, information enters there.
    /// Checked are at most about 500 nodes and waves along the axes and diagonals.
    [[nodiscard]] uint32_t examine(double t, std::span<const double> y, double direction) override {
        constexpr size_t kMostFields = 40; // the work grows with the third power
        if (m_ > kMostFields) {
            return 0;
        }
        load_fields(y);
        const size_t dim = grid_.dimension;
        double finest = std::numeric_limits<double>::infinity();
        for (size_t a = 0; a < dim; ++a) {
            finest = std::min(finest, spacing_[a]);
        }
        std::vector<std::array<double, 3>> waves; // unit vectors, one of each pair of opposite ones
        for (int n = 14; n < 27; ++n) {
            const std::array<double, 3> v = {n % 3 - 1.0, n / 3 % 3 - 1.0, n / 9 - 1.0};
            const double length = std::sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]);
            if ((dim < 3 && v[2] != 0.0) || (dim < 2 && v[1] != 0.0)) {
                continue;
            }
            waves.push_back({v[0] / length, v[1] / length, v[2] / length});
        }
        const double work = 400.0 * std::pow(static_cast<double>(m_), 3) * static_cast<double>(3 * waves.size());
        const size_t wanted = static_cast<size_t>(std::clamp(4e7 / work, 1.0, 512.0) / kLanes) + 1;
        const size_t blocks = (grid_.nodes[0] + kLanes - 1) / kLanes * grid_.nodes[1] * grid_.nodes[2];
        const size_t stride = std::max<size_t>(1, blocks / wanted);
        size_t block = 0;
        size_t end_block = 0;
        bool enters = false;
        double fastest = 0.0; // among the nodes, the largest rate of any change of the waves
        double rising = 0.0;  // the largest growth rate that rises with the wave number
        std::vector<double> coefficient(m_ * m_ * kFieldSlots * kLanes);
        for_each_block([&](size_t i, size_t j, size_t k, size_t count) {
            const bool sampled = block++ % stride == 0;
            const bool at_end = touches_outflow(i, j, k, count) && end_block++ % stride == 0;
            if (!sampled && !at_end) {
                return;
            }
            linearize(i, j, k, count, t, direction, coefficient);
            for (size_t lane = 0; lane < count; ++lane) {
                const auto c = [&](size_t row, size_t column, size_t slot) {
                    return coefficient[((row * m_ + column) * kFieldSlots + slot) * kLanes + lane];
                };
                for (size_t w = 0; sampled && w < waves.size(); ++w) {
                    rising = std::max(rising, rising_growth(c, waves[w], std::numbers::pi / finest, fastest));
                }
                enters = enters || (at_end && information_enters(c, {i + lane, j, k}));
            }
        });
        return (rising > 1e-4 * fastest ? uint32_t{kIllPosed} : 0U) | (enters ? uint32_t{kBoundary} : 0U);
    }

    [[nodiscard]] std::span<double> parameters() noexcept override { return parameters_; }
    void parameters_changed() override { cached_limit_ = 0.0; }

    [[nodiscard]] uint64_t fingerprint() const override {
        Fnv1a h;
        h.add(uint64_t{2}); // kind of problem
        h.add(static_cast<uint64_t>(grid_.dimension));
        for (size_t a = 0; a < 3; ++a) {
            h.add(static_cast<uint64_t>(grid_.nodes[a]));
            h.add(grid_.origin[a]);
            h.add(grid_.length[a]);
            for (const FieldBoundary& b : boundary_) {
                h.add(static_cast<uint64_t>(b[a][0]));
                h.add(static_cast<uint64_t>(b[a][1]));
            }
        }
        h.add(static_cast<uint64_t>(parameters_.size()));
        f_.hash(h);
        g_.hash(h);
        return h.value();
    }
    [[nodiscard]] double instructions_per_rhs() const noexcept override {
        return static_cast<double>(f_.instructions() + g_.instructions()) * static_cast<double>(points_);
    }
    [[nodiscard]] double memory_bytes() const noexcept override {
        return f_.memory_bytes() + g_.memory_bytes() + 8.0 * static_cast<double>(m_) * static_cast<double>(padded_points()) +
               static_cast<double>(scalar_.size() * sizeof(scalar_[0]) + dual_.size() * sizeof(dual_[0]));
    }
    [[nodiscard]] std::string describe(size_t n) const override {
        std::string out = "field " + std::to_string(n / points_ + 1) + " at";
        size_t rest = n % points_;
        for (size_t a = 0; a < grid_.dimension; ++a) {
            const double at = coordinate(a, rest % grid_.nodes[a]);
            rest /= grid_.nodes[a];
            std::array<char, 40> buffer{};
            std::snprintf(buffer.data(), buffer.size(), "%s %c = %.6g", (a == 0) ? "" : ",", "xyz"[a], at);
            out += buffer.data();
        }
        return out;
    }

private:
    static constexpr size_t kLanes = 8;

    void check_grid() {
        const auto need = [](bool ok, const char* what) {
            if (!ok) {
                throw std::invalid_argument(what);
            }
        };
        need(grid_.dimension >= 1 && grid_.dimension <= 3, "the dimension of the grid must be 1, 2 or 3");
        need(m_ > 0, "at least one field equation is needed");
        need(boundary_.size() == m_, "one boundary description per field is needed");
        need(std::isfinite(max_abs(parameters_)), "parameters must be finite");
        double total = static_cast<double>(m_);
        for (size_t a = 0; a < 3; ++a) {
            if (a >= grid_.dimension) {
                need(grid_.nodes[a] == 1, "axes beyond the dimension must have one node");
                need(std::isfinite(grid_.origin[a]), "the origin must be finite");
                continue;
            }
            need(std::isfinite(grid_.origin[a]) && cfl::positive(grid_.length[a]), "origin and length must be finite, length positive");
            const bool periodic = boundary_[0][a][0] == Boundary::Periodic;
            for (const FieldBoundary& b : boundary_) {
                for (const Boundary side : b[a]) {
                    need(side == Boundary::Periodic || side == Boundary::Fixed || side == Boundary::ZeroFlux || side == Boundary::Outflow,
                         "unknown boundary");
                    need((side == Boundary::Periodic) == periodic, "a periodic axis must be periodic at both ends and for all fields");
                }
            }
            need(grid_.nodes[a] >= (periodic ? 3U : 4U), "at least 3 nodes on a periodic axis and 4 on others are needed");
            total *= static_cast<double>(grid_.nodes[a]) + 2.0;
        }
        need(total < 0.5 * static_cast<double>(std::numeric_limits<size_t>::max()) / 8.0, "the grid is too large for this machine");
        points_ = grid_.nodes[0] * grid_.nodes[1] * grid_.nodes[2];
    }

    /// Slots that tapes read: tape i reads slot[start[i]] ... slot[start[i + 1] - 1], increasing.
    struct SlotList {
        std::vector<uint32_t> slot;
        std::vector<size_t> start{0};
        [[nodiscard]] std::span<const uint32_t> of(size_t tape) const noexcept {
            return std::span(slot).subspan(start[tape], start[tape + 1] - start[tape]);
        }
        [[nodiscard]] std::vector<uint32_t> all() const {
            auto out = slot;
            std::sort(out.begin(), out.end());
            out.erase(std::unique(out.begin(), out.end()), out.end());
            return out;
        }
    };

    /// Those of missing axes, and second derivatives in a flux, are an error in the definition.
    void find_slots() {
        used_.assign(m_, 0);
        const auto collect = [&](const TapeStore& store, SlotList& list, const char* kind, bool flux) {
            std::vector<uint32_t> in;
            for (size_t tape = 0; tape < store.size(); ++tape) {
                store.inputs(tape, 4, 4 + kFieldSlots * m_, in);
                for (const uint32_t s : in) {
                    static constexpr std::array<uint8_t, kFieldSlots> kDimension = {1, 1, 2, 3, 1, 2, 3, 2, 3, 3};
                    const size_t slot = (s - 4) % kFieldSlots;
                    const char* const problem = (kDimension[slot] > grid_.dimension) ? " uses a derivative along an axis that the grid does not have"
                                                : (flux && slot > 3)                 ? " uses a second derivative"
                                                                                     : nullptr;
                    if (problem != nullptr) {
                        throw DefinitionError(kind + std::to_string(tape + 1) + problem, 100, tape);
                    }
                    used_[(s - 4) / kFieldSlots] = 1;
                }
                list.slot.insert(list.slot.end(), in.begin(), in.end());
                list.start.push_back(list.slot.size());
            }
        };
        collect(f_, slots_, "field equation ", false);
        collect(g_, flux_slots_, "flux ", true);
        node_slots_ = slots_.all();
        face_slots_ = flux_slots_.all();
    }

    /// For every field and axis, whether the coefficient of its own second derivative along the axis depends on a field.
    /// Only then can diffusion vanish because of the solution. Tapes are followed register by register; an operation
    /// that is not understood counts as dependent.
    void find_field_dependent_diffusion() {
        enum : uint8_t { HasSlot = 1, HasField = 2, Dependent = 4 };
        nonlinear_diffusion_.assign(m_, {});
        mixed_diffusion_.assign(m_, 0);
        std::vector<uint8_t> kind(f_.registers());
        for (size_t row = 0; row < m_; ++row) {
            for (const uint32_t s : slots_.of(row)) {
                const size_t slot = (s - 4) % kFieldSlots;
                if (slot >= 4 && ((s - 4) / kFieldSlots != row || g_.size() != 0)) {
                    mixed_diffusion_[row] = 1;
                }
                if (slot < 4 || slot > 6 || (s - 4) / kFieldSlots != row) {
                    continue;
                }
                const CartesianTapeView tape = f_.view(row);
                for (size_t n = 0; n < tape.num_instrs; ++n) {
                    const CartesianInstr& ins = tape.instrs[n];
                    if (is_load_op(ins.op)) {
                        const bool field = ins.op == OP_LOAD_INPUT && ins.imm_idx >= 4 && ins.imm_idx < 4 + kFieldSlots * m_;
                        kind[ins.dst] = !field ? uint8_t{0} : (ins.imm_idx == s) ? uint8_t{HasSlot} : uint8_t{HasField};
                        continue;
                    }
                    const uint8_t a = kind[ins.src_a];
                    const uint8_t b = is_binary_op(ins.op) ? kind[ins.src_b] : uint8_t{0};
                    uint8_t out = a | b;
                    if ((out & HasSlot) != 0 && ins.op != OP_ADD && ins.op != OP_SUB && ins.op != OP_NEG) {
                        const bool plain_a = ins.op == OP_MUL && a == 0;
                        const bool plain_b = (ins.op == OP_MUL || ins.op == OP_DIV) && b == 0;
                        out |= (plain_a || plain_b) ? uint8_t{0} : uint8_t{Dependent};
                    }
                    kind[ins.dst] = out;
                }
                nonlinear_diffusion_[row][slot - 4] = (kind[tape.output_reg] & Dependent) != 0;
            }
            for (size_t a = 0; g_.size() != 0 && a < grid_.dimension; ++a) {
                for (const uint32_t s : flux_slots_.of(row * grid_.dimension + a)) {
                    if ((s - 4) % kFieldSlots != 0 && (s - 4) / kFieldSlots != row) {
                        mixed_diffusion_[row] = 1;
                    }
                }
            }
        }
    }

    /// Whether dF/d(slot) depends on neither t nor the fields, so that the step limit holds for the whole run. The
    /// analysis knows sums, products with and quotients by terms free of t and fields; everything else counts as no.
    [[nodiscard]] bool coefficients_are_constant(const TapeStore& store) const {
        enum : uint8_t { Still, Linear, Other }; // free of t and fields, linear in the fields, anything else
        std::vector<uint8_t> kind(store.registers(), Still);
        for (size_t i = 0; i < store.size(); ++i) {
            const CartesianTapeView tape = store.view(i);
            for (size_t n = 0; n < tape.num_instrs; ++n) {
                const CartesianInstr& ins = tape.instrs[n];
                const uint8_t a = is_load_op(ins.op) ? uint8_t{Still} : kind[ins.src_a];
                const uint8_t b = is_binary_op(ins.op) ? kind[ins.src_b] : uint8_t{Still};
                uint8_t out = (a == Still && b == Still) ? Still : Other;
                switch (static_cast<CartesianOpCode>(ins.op)) {
                    case OP_LOAD_CONST: out = Still; break;
                    case OP_LOAD_INPUT:
                        out = (ins.imm_idx == 0) ? Other : (ins.imm_idx >= 4 && ins.imm_idx < 4 + kFieldSlots * m_) ? Linear : Still;
                        break;
                    case OP_ADD:
                    case OP_SUB: out = std::max(a, b); break;
                    case OP_NEG: out = a; break;
                    case OP_MUL: out = (a == Still) ? b : (b == Still) ? a : uint8_t{Other}; break;
                    case OP_DIV: out = (b == Still) ? a : uint8_t{Other}; break;
                    default: break;
                }
                kind[ins.dst] = out;
            }
            if (kind[tape.output_reg] == Other) {
                return false;
            }
        }
        return true;
    }

    [[nodiscard]] size_t padded_points() const noexcept { return padded_[0] * padded_[1] * padded_[2]; }

    /// Largest modulus of the symbol of a difference quotient.
    [[nodiscard]] double symbol_size(size_t slot) const noexcept {
        const auto& h = spacing_;
        switch (static_cast<FieldSlot>(slot)) {
            case FieldSlot::U: return 1.0;
            case FieldSlot::X: return 1.0 / h[0];
            case FieldSlot::Y: return 1.0 / h[1];
            case FieldSlot::Z: return 1.0 / h[2];
            case FieldSlot::XX: return 4.0 / (h[0] * h[0]);
            case FieldSlot::YY: return 4.0 / (h[1] * h[1]);
            case FieldSlot::ZZ: return 4.0 / (h[2] * h[2]);
            case FieldSlot::XY: return 1.0 / (h[0] * h[1]);
            case FieldSlot::XZ: return 1.0 / (h[0] * h[2]);
            case FieldSlot::YZ: return 1.0 / (h[1] * h[2]);
        }
        return 0.0;
    }

    [[nodiscard]] bool is_fixed(size_t field, size_t i, size_t j, size_t k) const noexcept {
        const std::array<size_t, 3> at = {i, j, k};
        for (size_t a = 0; a < grid_.dimension; ++a) {
            if ((at[a] == 0 && boundary_[field][a][0] == Boundary::Fixed) ||
                (at[a] + 1 == grid_.nodes[a] && boundary_[field][a][1] == Boundary::Fixed)) {
                return true;
            }
        }
        return false;
    }

    template <class F>
    void for_each_node(F&& f) const {
        for (size_t k = 0; k < grid_.nodes[2]; ++k) {
            for (size_t j = 0; j < grid_.nodes[1]; ++j) {
                for (size_t i = 0; i < grid_.nodes[0]; ++i) {
                    f(i, j, k);
                }
            }
        }
    }
    template <class F>
    void for_each_block(F&& f) const {
        for (size_t k = 0; k < grid_.nodes[2]; ++k) {
            for (size_t j = 0; j < grid_.nodes[1]; ++j) {
                for (size_t i = 0; i < grid_.nodes[0]; i += kLanes) {
                    f(i, j, k, std::min(kLanes, grid_.nodes[0] - i));
                }
            }
        }
    }

    /// Copy the fields into arrays with one layer of outer nodes on every side and fill these layers axis by axis, so
    /// that the corners needed by mixed derivatives are right as well.
    void load_fields(std::span<const double> y) {
        if (padded_values_.empty()) {
            padded_values_.assign(m_ * padded_points(), 0.0);
        }
        for (size_t f = 0; f < m_; ++f) {
            if (used_[f] == 0) {
                continue;
            }
            double* const u = padded_values_.data() + f * padded_points();
            for (size_t k = 0; k < grid_.nodes[2]; ++k) {
                for (size_t j = 0; j < grid_.nodes[1]; ++j) {
                    std::copy_n(y.data() + index(f, 0, j, k), grid_.nodes[0], u + padded_index(0, j, k));
                }
            }
            for (size_t a = 0; a < grid_.dimension; ++a) {
                fill_outer_nodes(u, a, boundary_[f][a]);
            }
        }
    }

    [[nodiscard]] size_t padded_index(size_t i, size_t j, size_t k) const noexcept {
        return ((k + ghost_[2]) * padded_[1] + j + ghost_[1]) * padded_[0] + i + ghost_[0];
    }

    void fill_outer_nodes(double* u, size_t axis, const std::array<Boundary, 2>& type) const noexcept {
        const size_t p = (axis + 1) % 3;
        const size_t q = (axis + 2) % 3;
        const size_t s = stride_[axis];
        const size_t n = grid_.nodes[axis];
        const auto outside = [n](Boundary b, const double* edge, std::ptrdiff_t inward) {
            switch (b) {
                case Boundary::Periodic: return edge[inward * static_cast<std::ptrdiff_t>(n - 1)];
                case Boundary::ZeroFlux: return edge[inward];
                case Boundary::Outflow: return 2.0 * edge[0] - edge[inward];
                case Boundary::Fixed: break;
            }
            // Needed only if another field evolves at this node: continue the cubic polynomial through four nodes.
            return 4.0 * (edge[0] + edge[2 * inward]) - 6.0 * edge[inward] - edge[3 * inward];
        };
        for (size_t b = 0; b < padded_[q]; ++b) {
            for (size_t a = 0; a < padded_[p]; ++a) {
                double* const line = u + a * stride_[p] + b * stride_[q];
                double* const first = line + s;
                double* const last = line + n * s;
                line[0] = outside(type[0], first, static_cast<std::ptrdiff_t>(s));
                last[s] = outside(type[1], last, -static_cast<std::ptrdiff_t>(s));
            }
        }
    }

    /// Coordinates, values and difference quotients at up to eight neighbouring nodes along x.
    void gather(size_t i, size_t j, size_t k, size_t count) noexcept {
        for (size_t lane = 0; lane < kLanes; ++lane) {
            at_[1][lane] = coordinate(0, i + std::min(lane, count - 1));
        }
        at_[2].fill(coordinate(1, j));
        at_[3].fill(coordinate(2, k));
        const auto sx = static_cast<std::ptrdiff_t>(stride_[0]);
        const auto sy = static_cast<std::ptrdiff_t>(stride_[1]);
        const auto sz = static_cast<std::ptrdiff_t>(stride_[2]);
        for (const uint32_t s : node_slots_) {
            const size_t field = (s - 4) / kFieldSlots;
            const double* const u = padded_values_.data() + field * padded_points() + padded_index(i, j, k);
            auto& out = at_[s];
            const auto each = [&](auto f) {
                for (size_t lane = 0; lane < count; ++lane) {
                    out[lane] = f(u + lane);
                }
                for (size_t lane = count; lane < kLanes; ++lane) {
                    out[lane] = out[count - 1];
                }
            };
            const auto first = [&](std::ptrdiff_t d, double h) {
                each([d, w = 0.5 / h](const double* c) { return w * (c[d] - c[-d]); });
            };
            const auto second = [&](std::ptrdiff_t d, double h) {
                each([d, w = 1.0 / (h * h)](const double* c) { return w * ((c[d] - c[0]) - (c[0] - c[-d])); });
            };
            const auto mixed = [&](std::ptrdiff_t d, std::ptrdiff_t e, double h, double g) {
                each([d, e, w = 0.25 / (h * g)](const double* c) {
                    return w * ((c[d + e] - c[e - d]) - (c[d - e] - c[-d - e]));
                });
            };
            const auto& h = spacing_;
            switch (static_cast<FieldSlot>((s - 4) % kFieldSlots)) {
                case FieldSlot::U: each([](const double* c) { return c[0]; }); break;
                case FieldSlot::X: first(sx, h[0]); break;
                case FieldSlot::Y: first(sy, h[1]); break;
                case FieldSlot::Z: first(sz, h[2]); break;
                case FieldSlot::XX: second(sx, h[0]); break;
                case FieldSlot::YY: second(sy, h[1]); break;
                case FieldSlot::ZZ: second(sz, h[2]); break;
                case FieldSlot::XY: mixed(sx, sy, h[0], h[1]); break;
                case FieldSlot::XZ: mixed(sx, sz, h[0], h[2]); break;
                case FieldSlot::YZ: mixed(sy, sz, h[1], h[2]); break;
            }
        }
    }

    // --- fluxes -------------------------------------------------------------------
    // Along the axis of a flux, position p = 0 ... n stands for the place between the nodes p - 1 and p.

    template <class F>
    void for_each_face_block(size_t axis, F&& f) const {
        std::array<size_t, 3> end = grid_.nodes;
        end[axis] += 1;
        for (size_t k = 0; k < end[2]; ++k) {
            for (size_t j = 0; j < end[1]; ++j) {
                for (size_t i = 0; i < end[0]; i += kLanes) {
                    f(std::array<size_t, 3>{i, j, k}, std::min(kLanes, end[0] - i));
                }
            }
        }
    }
    /// Nothing passes beyond a zero-flux end, and what passes beyond a fixed one does not matter.
    [[nodiscard]] bool is_closed(size_t field, size_t axis, size_t position) const noexcept {
        const auto closed = [](Boundary b) { return b == Boundary::Fixed || b == Boundary::ZeroFlux; };
        return (position == 0 && closed(boundary_[field][axis][0])) ||
               (position == grid_.nodes[axis] && closed(boundary_[field][axis][1]));
    }

    /// Mean values, and difference quotients across and along, at the places between nodes.
    void gather_face(size_t axis, const std::array<size_t, 3>& at, size_t count) noexcept {
        for (size_t a = 0; a < 3; ++a) {
            for (size_t lane = 0; lane < kLanes; ++lane) {
                const size_t n = at[a] + (a == 0 ? std::min(lane, count - 1) : 0);
                // The place beyond the last node of a periodic axis is the one before the first.
                const bool wraps = a == axis && n == 0 && boundary_[0][a][0] == Boundary::Periodic;
                at_[1 + a][lane] = (a == axis) ? grid_.origin[a] + (static_cast<double>(wraps ? grid_.nodes[a] : n) - 0.5) * spacing_[a]
                                               : coordinate(a, n);
            }
        }
        // The node behind: position p has the index p in the padded array, because one outer node precedes.
        const size_t offset = (at[2] + (axis == 2 ? 0 : ghost_[2])) * stride_[2] + (at[1] + (axis == 1 ? 0 : ghost_[1])) * stride_[1] +
                              at[0] + (axis == 0 ? 0 : ghost_[0]);
        const auto s = static_cast<std::ptrdiff_t>(stride_[axis]);
        for (const uint32_t input : face_slots_) {
            const double* const u = padded_values_.data() + (input - 4) / kFieldSlots * padded_points() + offset;
            const size_t slot = (input - 4) % kFieldSlots;
            auto& out = at_[input];
            for (size_t lane = 0; lane < count; ++lane) {
                const double* const c = u + lane;
                if (slot == 0) {
                    out[lane] = 0.5 * (c[0] + c[s]);
                } else if (slot == axis + 1) {
                    out[lane] = (c[s] - c[0]) / spacing_[axis];
                } else {
                    const auto d = static_cast<std::ptrdiff_t>(stride_[slot - 1]);
                    out[lane] = 0.25 / spacing_[slot - 1] * ((c[d] - c[-d]) + (c[s + d] - c[s - d]));
                }
            }
            std::fill(out.begin() + static_cast<std::ptrdiff_t>(count), out.end(), out[count - 1]);
        }
    }

    /// Every flux is subtracted at one node and added at the other, so that the sum over the nodes, with half the
    /// weight at zero-flux ends, changes only by what passes through open ends.
    void add_flux_differences(size_t axis, double t, std::span<double> f) {
        const size_t n = grid_.nodes[axis];
        for_each_face_block(axis, [&](const std::array<size_t, 3>& at, size_t count) {
            gather_face(axis, at, count);
            for (size_t field = 0; field < m_; ++field) {
                const CartesianTapeView tape = g_.view(field * grid_.dimension + axis);
                detail::run_tape<double, kLanes>(tape, scalar_.data(),
                                                 [&](uint32_t s, size_t lane) noexcept { return input(s, lane, t); });
                const auto& side = boundary_[field][axis];
                for (size_t lane = 0; lane < count; ++lane) {
                    std::array<size_t, 3> node = at;
                    node[0] += lane;
                    const size_t p = node[axis];
                    if (is_closed(field, axis, p)) {
                        continue;
                    }
                    const double v = scalar_[tape.output_reg].c[0][lane] / spacing_[axis];
                    if (p < n && !is_fixed(field, node[0], node[1], node[2])) {
                        f[index(field, node[0], node[1], node[2])] -= (p + 1 == n && side[1] == Boundary::ZeroFlux) ? 2.0 * v : v;
                    }
                    if (p > 0) {
                        node[axis] = p - 1;
                        if (!is_fixed(field, node[0], node[1], node[2])) {
                            f[index(field, node[0], node[1], node[2])] += (p == 1 && side[0] == Boundary::ZeroFlux) ? 2.0 * v : v;
                        }
                    }
                }
            }
        });
    }

    // --- linearization ------------------------------------------------------------

    static constexpr size_t kNoAxis = 3;

    /// R, I and B of `step_limit`.
    struct Bounds {
        explicit Bounds(size_t m) : coupling(m * m, 0.0) {}
        double real = 0.0;
        double imaginary = 0.0;
        std::vector<double> coupling;
    };
    /// Coefficients of the first and second derivatives of the equation's own field along the axes, per lane.
    struct Transport {
        std::array<std::array<double, kLanes>, 3> first;
        std::array<std::array<double, kLanes>, 3> second;
    };

    /// The slot that the derivative along `axis` of a flux makes of what the flux reads.
    [[nodiscard]] static size_t differentiated(size_t slot, size_t axis) noexcept {
        if (slot == 0) {
            return 1 + axis;
        }
        const size_t b = slot - 1;
        return (b == axis) ? 4 + axis : 6 + axis + b; // XY = 7, XZ = 8, YZ = 9
    }

    /// Derivatives of a tape with respect to the slots it reads, at the gathered places. For a flux along `axis`, the
    /// slots are those of its derivative. `visit` gets the column, the slot and one value per lane.
    template <class Visit>
    void each_derivative(const TapeStore& store, size_t tape_index, std::span<const uint32_t> slots, size_t axis, double t,
                         Visit&& visit) {
        const CartesianTapeView tape = store.view(tape_index);
        std::array<double, kLanes> value{};
        for (const uint32_t seed : slots) {
            detail::run_tape<Dual, kLanes>(tape, dual_.data(), [&](uint32_t s, size_t lane) noexcept {
                return Dual{input(s, lane, t), (s == seed) ? 1.0 : 0.0};
            });
            for (size_t lane = 0; lane < kLanes; ++lane) {
                value[lane] = dual_[tape.output_reg].get(lane).der;
            }
            const size_t slot = (seed - 4) % kFieldSlots;
            visit((seed - 4) / kFieldSlots, axis == kNoAxis ? slot : differentiated(slot, axis), value);
        }
    }

    template <class Counts>
    void bound_derivatives(const TapeStore& store, size_t tape, std::span<const uint32_t> slots, size_t row, size_t axis, double t,
                           size_t count, const Counts& counts, Bounds& bounds, Transport& own) {
        size_t current = m_;
        std::array<double, kLanes> re{};
        std::array<double, kLanes> im{};
        const auto close = [&] {
            for (size_t lane = 0; current < m_ && lane < count; ++lane) {
                if (!counts(lane)) {
                    continue;
                }
                if (current == row) {
                    bounds.real = std::max(bounds.real, re[lane]);
                    bounds.imaginary = std::max(bounds.imaginary, im[lane]);
                } else {
                    double& b = bounds.coupling[row * m_ + current];
                    b = std::max(b, re[lane] + im[lane]);
                }
            }
            re.fill(0.0);
            im.fill(0.0);
        };
        each_derivative(store, tape, slots, axis, t, [&](size_t column, size_t slot, const std::array<double, kLanes>& value) {
            if (column != current) {
                close();
                current = column;
            }
            const bool odd = slot >= 1 && slot <= 3;
            const double symbol = symbol_size(slot);
            for (size_t lane = 0; lane < count; ++lane) {
                const double a = std::abs(value[lane]) * symbol;
                if (std::isfinite(a)) { // infinite slopes are left to the error control
                    (odd ? im : re)[lane] += a;
                }
            }
            if (column == row && slot >= 1 && slot <= 6) {
                (odd ? own.first[slot - 1] : own.second[slot - 4]) = value;
            }
        });
        close();
    }

    /// Coefficients of diffusion. Values far below the largest do not count: they arise where a coefficient such as u^3
    /// vanishes and u has a small error of either sign, and they act too slowly to matter.
    struct SignCheck {
        double largest = 0.0;
        double lowest = 0.0;
        void note(double d) noexcept {
            if (std::isfinite(d)) {
                largest = std::max(largest, std::abs(d));
                lowest = std::min(lowest, d);
            }
        }
        [[nodiscard]] bool negative() const noexcept { return lowest < -1e-4 * largest; }
    };

    /// Of a field along an axis: the largest speed of transport on the grid, and the largest that does not fit an end.
    struct Speed {
        double largest = 0.0;
        double conflicting = 0.0;
    };
    using Speeds = std::vector<std::array<Speed, 3>>;

    /// Transport u_t = c u_x that leaves without diffusion through an end which prescribes something, or any transport
    /// that enters through an outflow end. `c` includes the direction of time.
    void note_speed(Speed& speed, size_t row, size_t axis, bool at_low, bool at_high, double c, bool diffusion) const noexcept {
        const double size = std::abs(c);
        if (!(size > 0.0) || !std::isfinite(size)) {
            return;
        }
        speed.largest = std::max(speed.largest, size);
        const auto conflict = [&](Boundary b, bool leaves) {
            return (b == Boundary::Outflow) ? !leaves : (b != Boundary::Periodic && leaves && !diffusion);
        };
        if ((at_low && conflict(boundary_[row][axis][0], c > 0.0)) || (at_high && conflict(boundary_[row][axis][1], c < 0.0))) {
            speed.conflicting = std::max(speed.conflicting, size);
        }
    }

    [[nodiscard]] bool touches_outflow(size_t i, size_t j, size_t k, size_t count) const noexcept {
        const std::array<size_t, 3> first = {i, j, k};
        const std::array<size_t, 3> last = {i + count - 1, j, k};
        for (size_t a = 0; a < grid_.dimension; ++a) {
            for (const FieldBoundary& b : boundary_) {
                if ((first[a] == 0 && b[a][0] == Boundary::Outflow) || (last[a] + 1 == grid_.nodes[a] && b[a][1] == Boundary::Outflow)) {
                    return true;
                }
            }
        }
        return false;
    }

    /// Coefficients of all slots at a block of nodes, those of a flux taken from the place behind the node.
    void linearize(size_t i, size_t j, size_t k, size_t count, double t, double direction, std::vector<double>& out) {
        std::fill(out.begin(), out.end(), 0.0);
        const auto add = [&](size_t row) {
            return [&, row](size_t column, size_t slot, const std::array<double, kLanes>& value) {
                for (size_t lane = 0; lane < kLanes; ++lane) {
                    out[((row * m_ + column) * kFieldSlots + slot) * kLanes + lane] += direction * value[lane];
                }
            };
        };
        gather(i, j, k, count);
        for (size_t row = 0; row < m_; ++row) {
            each_derivative(f_, row, slots_.of(row), kNoAxis, t, add(row));
        }
        for (size_t a = 0; g_.size() != 0 && a < grid_.dimension; ++a) {
            std::array<size_t, 3> at = {i, j, k};
            at[a] += 1;
            gather_face(a, at, count);
            for (size_t row = 0; row < m_; ++row) {
                const size_t tape = row * grid_.dimension + a;
                each_derivative(g_, tape, flux_slots_.of(tape), a, t, add(row));
            }
        }
    }

    /// Growth rate of the wave with direction `w` and wave number k, if the rates for k / 4, k / 2 and k rise, otherwise
    /// 0. A complex matrix P + iQ is written as the real one [P, -Q; Q, P], whose eigenvalues have the same real parts.
    /// `fastest` is raised to the spectral radius of the absolute values, which bounds the rate of any change.
    template <class C>
    [[nodiscard]] double rising_growth(const C& c, const std::array<double, 3>& w, double k, double& fastest) const {
        std::array<double, 3> growth{};
        double rate = 0.0;
        for (size_t level = 0; level < 3; ++level) {
            const double q = k * std::array<double, 3>{0.25, 0.5, 1.0}[level];
            const std::array<double, 3> v = {q * w[0], q * w[1], q * w[2]};
            std::vector<double> a(4 * m_ * m_);
            for (size_t row = 0; row < m_; ++row) {
                for (size_t column = 0; column < m_; ++column) {
                    const auto e = [&](size_t slot) { return c(row, column, slot); };
                    const double re = e(0) - e(4) * v[0] * v[0] - e(5) * v[1] * v[1] - e(6) * v[2] * v[2] - e(7) * v[0] * v[1] -
                                      e(8) * v[0] * v[2] - e(9) * v[1] * v[2];
                    const double im = e(1) * v[0] + e(2) * v[1] + e(3) * v[2];
                    a[2 * m_ * row + column] = a[2 * m_ * (row + m_) + column + m_] = re;
                    a[2 * m_ * row + column + m_] = -im;
                    a[2 * m_ * (row + m_) + column] = im;
                }
            }
            if (!std::isfinite(row_sum_norm(a, 2 * m_))) {
                return 0.0; // the right-hand side has an infinite slope here
            }
            if (level == 2) {
                auto sizes = a;
                for (double& v : sizes) {
                    v = std::abs(v);
                }
                rate = spectral_radius_bound(std::move(sizes), 2 * m_);
                fastest = std::max(fastest, rate);
            }
            growth[level] = growth_rate(std::move(a), 2 * m_);
        }
        const bool rises = growth[2] > 1e-6 * rate && growth[2] > 1.2 * std::max(growth[1], 0.0) && growth[1] > growth[0];
        return rises ? growth[2] : 0.0;
    }

    /// Whether a part of the fields with an outflow end at this node travels inwards.
    template <class C>
    [[nodiscard]] bool information_enters(const C& c, const std::array<size_t, 3>& at) const {
        for (size_t a = 0; a < grid_.dimension; ++a) {
            for (size_t side = 0; side < 2; ++side) {
                if (at[a] != (side == 0 ? 0 : grid_.nodes[a] - 1)) {
                    continue;
                }
                std::vector<size_t> open;
                for (size_t f = 0; f < m_; ++f) {
                    if (boundary_[f][a][side] == Boundary::Outflow) {
                        open.push_back(f);
                    }
                }
                const size_t m = open.size();
                std::vector<double> inwards(m * m);
                for (size_t row = 0; row < m; ++row) {
                    for (size_t column = 0; column < m; ++column) {
                        inwards[row * m + column] = (side == 0 ? -1.0 : 1.0) * c(open[row], open[column], 1 + a);
                    }
                }
                const double size = row_sum_norm(inwards, m);
                if (m > 0 && std::isfinite(size) && size > 0.0 && growth_rate(std::move(inwards), m) > 1e-6 * size) {
                    return true;
                }
            }
        }
        return false;
    }
    [[nodiscard]] double input(uint32_t s, size_t lane, double t) const noexcept {
        const size_t slots_end = 4 + kFieldSlots * m_;
        return (s == 0) ? t : (s < slots_end) ? at_[s][lane] : parameters_[s - slots_end];
    }

    FieldGrid grid_;
    size_t m_;
    std::vector<FieldBoundary> boundary_;
    std::vector<double> parameters_;
    size_t points_ = 0;
    size_t inputs_ = 0;
    TapeStore f_;
    TapeStore g_; // fluxes, field by field; empty if there are none
    std::array<double, 3> spacing_{};
    std::array<size_t, 3> ghost_{};
    std::array<size_t, 3> padded_{};
    std::array<size_t, 3> stride_{};
    SlotList slots_;      // of the equations
    SlotList flux_slots_; // of the fluxes
    std::vector<uint32_t> node_slots_;
    std::vector<uint32_t> face_slots_;
    std::vector<std::array<bool, 3>> nonlinear_diffusion_;
    /// Second derivatives of other fields, or both in the equation and in fluxes: the sign of one coefficient says
    /// nothing then, and only `examine` looks for ill-posed equations.
    std::vector<uint8_t> mixed_diffusion_;
    std::vector<uint8_t> used_;
    std::vector<double> padded_values_;
    std::vector<std::array<double, kLanes>> at_ = std::vector<std::array<double, kLanes>>(4 + kFieldSlots * m_);
    std::vector<detail::Lanes<double, kLanes>> scalar_;
    std::vector<detail::Lanes<Dual, kLanes>> dual_;
    bool constant_limit_ = false;
    double cached_limit_ = 0.0;
    uint32_t cached_warnings_ = 0;
};

} // namespace cartesian::applicate
