#pragma once

#include "cartesian/cfl.hpp"
#include "cartesian/ode_system.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <span>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

/// Field equations u_t = F(t, x, y, z, u, first and second derivatives, p) for one or several fields on a uniform
/// grid in one, two or three dimensions, with the right-hand sides given as tapes. Space is discretized with centred
/// differences of second order; `Simulation` advances the values at the nodes with the explicit method. An
/// equation of second order in time is written as two fields: u_t = v, v_t = F.
namespace cartesian::applicate {

/// What a tape can read of each field, in this order.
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
    Fixed = 1,   // the value at the boundary node keeps its initial value
    ZeroFlux = 2 // the derivative across the boundary is zero (values are mirrored at the boundary node)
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

/// Upper bound of the spectral radius of a matrix with non-negative entries, from ||B^k||^(1/k) with k = 2^40; it
/// exceeds the radius by a relative amount of rounding size unless the matrix is extremely unbalanced.
[[nodiscard]] inline double spectral_radius_bound(std::vector<double> b, size_t m) {
    constexpr int kSquarings = 40;
    double log_scale = 0.0; // the power is b * exp(log_scale)
    double weight = 1.0;    // 1 / k
    std::vector<double> next(m * m);
    const auto row_norm = [&] {
        double worst = 0.0;
        for (size_t i = 0; i < m; ++i) {
            double sum = 0.0;
            for (size_t j = 0; j < m; ++j) {
                sum += b[i * m + j];
            }
            worst = nan_max(worst, sum);
        }
        return worst;
    };
    for (int s = 0; s <= kSquarings; ++s) {
        const double norm = row_norm();
        if (norm == 0.0) {
            return 0.0;
        }
        for (double& v : b) {
            v /= norm;
        }
        log_scale += weight * std::log(norm); // log of the norm of the power, divided by k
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
    return std::exp(log_scale);
}

class FieldSystem final : public Problem {
public:
    /// One tape and one boundary per field.
    FieldSystem(const FieldGrid& grid, std::span<const CartesianTapeView> equations, std::span<const FieldBoundary> boundaries,
                std::span<const double> parameters = {})
        : grid_(grid), m_(equations.size()), boundary_(boundaries.begin(), boundaries.end()),
          parameters_(parameters.begin(), parameters.end()) {
        check_grid();
        inputs_ = 4 + kFieldSlots * m_ + parameters_.size();
        f_.add(equations, inputs_, "field equation");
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
        scalar_.resize(f_.registers());
        dual_.resize(f_.registers());
        constant_limit_ = coefficients_are_constant();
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
    }

    /// The equation is linearized about the current field, separately at every node. For a periodic problem with
    /// constant coefficients and a wave exp(i theta), the matrix of the linearized scheme is S(theta) + O(theta):
    /// S diagonal with real part in [-R, 0] and imaginary part in [-I, I], and |O| <= B entry by entry. All
    /// eigenvalues then lie within the distance rho(B) of the values of S (Gershgorin's theorem after scaling with
    /// the Perron vector of B). R, I and B are maxima over the nodes. A step h is stable if
    /// h (R / kReal + (I + rho(B)) / kDisc) <= 1, because the region spanned by these lengths is convex and stable.
    /// Eigenvalues with positive real part, that is, growing solutions, are outside this argument; a factor 0.9 is
    /// left for the variation of the coefficients.
    [[nodiscard]] double step_limit(double t, std::span<const double> y) override {
        if (constant_limit_ && cached_limit_ > 0.0) {
            return cached_limit_;
        }
        load_fields(y);
        double real = 0.0;
        double imaginary = 0.0;
        std::vector<double> coupling(m_ * m_, 0.0);
        for_each_block([&](size_t i, size_t j, size_t k, size_t count) {
            gather(i, j, k, count);
            for (size_t row = 0; row < m_; ++row) {
                const CartesianTapeView tape = f_.view(row);
                // Per node and field: size of the real and of the imaginary part.
                std::array<double, kLanes> re{};
                std::array<double, kLanes> im{};
                for (size_t from = slots_start_[row], end = slots_start_[row + 1]; from < end; ++from) {
                    const uint32_t seed = slots_[from];
                    const size_t column = (seed - 4) / kFieldSlots;
                    const size_t slot = (seed - 4) % kFieldSlots;
                    detail::run_tape<Dual, kLanes>(tape, dual_.data(), [&](uint32_t s, size_t lane) noexcept {
                        return Dual{input(s, lane, t), (s == seed) ? 1.0 : 0.0};
                    });
                    const bool odd = slot >= 1 && slot <= 3;
                    const double symbol = symbol_size(slot);
                    for (size_t lane = 0; lane < count; ++lane) {
                        const double a = std::abs(dual_[tape.output_reg].get(lane).der) * symbol;
                        if (std::isfinite(a)) { // infinite slopes are left to the error control
                            (odd ? im : re)[lane] += a;
                        }
                    }
                    const bool field_ends = from + 1 == end || (slots_[from + 1] - 4) / kFieldSlots != column;
                    if (field_ends) {
                        for (size_t lane = 0; lane < count; ++lane) {
                            if (is_fixed(row, i + lane, j, k)) {
                                continue;
                            }
                            if (column == row) {
                                real = std::max(real, re[lane]);
                                imaginary = std::max(imaginary, im[lane]);
                            } else {
                                coupling[row * m_ + column] = std::max(coupling[row * m_ + column], re[lane] + im[lane]);
                            }
                        }
                        re.fill(0.0);
                        im.fill(0.0);
                    }
                }
            }
        });
        const double rho = (m_ > 1) ? spectral_radius_bound(std::move(coupling), m_) : 0.0;
        const double inverse = real / rk54::kReal + (imaginary + rho) / rk54::kDisc;
        const double limit = (inverse > 0.0) ? 0.9 / inverse : std::numeric_limits<double>::infinity();
        cached_limit_ = limit;
        return limit;
    }

    /// True if some equation contains second derivatives of its own field only and a coefficient of u_xx, u_yy or
    /// u_zz that is negative at a node that is not fixed. Such an equation amplifies the shortest waves without
    /// bound: it has no solution that depends continuously on the data, and results depend on the grid.
    [[nodiscard]] bool has_negative_diffusion(double t, std::span<const double> y) {
        load_fields(y);
        bool found = false;
        for_each_block([&](size_t i, size_t j, size_t k, size_t count) {
            if (found) {
                return;
            }
            gather(i, j, k, count);
            for (size_t row = 0; row < m_; ++row) {
                const auto* const first = slots_.data() + slots_start_[row];
                const auto* const last = slots_.data() + slots_start_[row + 1];
                const auto second = [](uint32_t s) { return (s - 4) % kFieldSlots >= static_cast<uint32_t>(FieldSlot::XX); };
                if (std::any_of(first, last, [&](uint32_t s) { return second(s) && (s - 4) / kFieldSlots != row; })) {
                    continue;
                }
                for (const uint32_t* s = first; s != last; ++s) {
                    if (!second(*s) || (*s - 4) % kFieldSlots > static_cast<uint32_t>(FieldSlot::ZZ)) {
                        continue;
                    }
                    const CartesianTapeView tape = f_.view(row);
                    detail::run_tape<Dual, kLanes>(tape, dual_.data(), [&](uint32_t in, size_t lane) noexcept {
                        return Dual{input(in, lane, t), (in == *s) ? 1.0 : 0.0};
                    });
                    for (size_t lane = 0; lane < count; ++lane) {
                        found = found || (dual_[tape.output_reg].get(lane).der < 0.0 && !is_fixed(row, i + lane, j, k));
                    }
                }
            }
        });
        return found;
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
        return h.value();
    }
    [[nodiscard]] double instructions_per_rhs() const noexcept override {
        return static_cast<double>(f_.instructions()) * static_cast<double>(points_);
    }
    [[nodiscard]] double memory_bytes() const noexcept override {
        return f_.memory_bytes() + 8.0 * static_cast<double>(m_) * static_cast<double>(padded_points()) +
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
                    need(side == Boundary::Periodic || side == Boundary::Fixed || side == Boundary::ZeroFlux, "unknown boundary");
                    need((side == Boundary::Periodic) == periodic, "a periodic axis must be periodic at both ends and for all fields");
                }
            }
            need(grid_.nodes[a] >= (periodic ? 3U : 4U), "at least 3 nodes on a periodic axis and 4 on others are needed");
            total *= static_cast<double>(grid_.nodes[a]) + 2.0;
        }
        need(total < 0.5 * static_cast<double>(std::numeric_limits<size_t>::max()) / 8.0, "the grid is too large for this machine");
        points_ = grid_.nodes[0] * grid_.nodes[1] * grid_.nodes[2];
    }

    /// Slots that each tape reads; those of missing axes are an error in the definition.
    void find_slots() {
        std::vector<uint32_t> in;
        std::vector<uint8_t> used(m_, 0);
        slots_start_.push_back(0);
        for (size_t row = 0; row < m_; ++row) {
            f_.inputs(row, 4, 4 + kFieldSlots * m_, in);
            for (const uint32_t s : in) {
                static constexpr std::array<uint8_t, kFieldSlots> kDimension = {1, 1, 2, 3, 1, 2, 3, 2, 3, 3};
                if (kDimension[(s - 4) % kFieldSlots] > grid_.dimension) {
                    throw DefinitionError("field equation " + std::to_string(row + 1) + " uses a derivative along an axis that the grid does not have",
                                          100, row);
                }
                used[(s - 4) / kFieldSlots] = 1;
            }
            slots_.insert(slots_.end(), in.begin(), in.end());
            slots_start_.push_back(slots_.size());
        }
        all_slots_ = slots_;
        std::sort(all_slots_.begin(), all_slots_.end());
        all_slots_.erase(std::unique(all_slots_.begin(), all_slots_.end()), all_slots_.end());
        used_ = std::move(used);
    }

    /// Whether dF/d(slot) depends on neither t nor the fields, so that the step limit holds for the whole run. The
    /// analysis knows sums, products with and quotients by terms free of t and fields; everything else counts as no.
    [[nodiscard]] bool coefficients_are_constant() const {
        enum : uint8_t { Still, Linear, Other }; // free of t and fields, linear in the fields, anything else
        std::vector<uint8_t> kind(f_.registers(), Still);
        for (size_t row = 0; row < m_; ++row) {
            const CartesianTapeView tape = f_.view(row);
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
        for (const uint32_t s : all_slots_) {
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
    std::array<double, 3> spacing_{};
    std::array<size_t, 3> ghost_{};
    std::array<size_t, 3> padded_{};
    std::array<size_t, 3> stride_{};
    std::vector<uint32_t> slots_; // per equation, increasing: slots_start_[row] ... slots_start_[row + 1]
    std::vector<size_t> slots_start_;
    std::vector<uint32_t> all_slots_;
    std::vector<uint8_t> used_;
    std::vector<double> padded_values_;
    std::vector<std::array<double, kLanes>> at_ = std::vector<std::array<double, kLanes>>(4 + kFieldSlots * m_);
    std::vector<detail::Lanes<double, kLanes>> scalar_;
    std::vector<detail::Lanes<Dual, kLanes>> dual_;
    bool constant_limit_ = false;
    double cached_limit_ = 0.0;
};

} // namespace cartesian::applicate
