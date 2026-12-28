#pragma once

#include "cartesian/simulation.hpp"
#include "cartesian/tape_vm.hpp"

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <span>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

/// Systems y' = f(t, y, p) of any size whose components are tapes.
namespace cartesian::applicate {

/// A definition that cannot be used. `status` is a CartesianStatus of the C interface, `index` the position of the
/// faulty tape in its list.
class DefinitionError : public std::invalid_argument {
public:
    DefinitionError(const std::string& what, int32_t status, size_t index)
        : std::invalid_argument(what), status_(status), index_(index) {}
    [[nodiscard]] int32_t status() const noexcept { return status_; }
    [[nodiscard]] size_t index() const noexcept { return index_; }

private:
    int32_t status_;
    size_t index_;
};

/// Copies of tapes, so that the originals may be released.
class TapeStore {
public:
    /// Throws DefinitionError naming `kind` and the index if a tape is malformed.
    void add(std::span<const CartesianTapeView> tapes, size_t num_inputs, const char* kind) {
        size_t instructions = instrs_.size();
        size_t constants = consts_.size();
        for (size_t i = 0; i < tapes.size(); ++i) {
            if (const TapeStatus s = validate_tape(tapes[i], num_inputs); s != TapeStatus::Ok) {
                throw DefinitionError(std::string(kind) + " " + std::to_string(i + 1) + ": " + tape_status_message(s),
                                      static_cast<int32_t>(s), i);
            }
            instructions += tapes[i].num_instrs;
            constants += tapes[i].num_consts;
        }
        instrs_.reserve(instructions);
        consts_.reserve(constants);
        for (const CartesianTapeView& t : tapes) {
            entries_.push_back({instrs_.size(), t.num_instrs, consts_.size(), t.num_consts, t.num_regs, t.output_reg});
            instrs_.insert(instrs_.end(), t.instrs, t.instrs + t.num_instrs);
            if (t.num_consts != 0) {
                consts_.insert(consts_.end(), t.consts, t.consts + t.num_consts);
            }
            registers_ = std::max<size_t>(registers_, t.num_regs);
        }
    }

    [[nodiscard]] size_t size() const noexcept { return entries_.size(); }
    [[nodiscard]] size_t registers() const noexcept { return registers_; }
    [[nodiscard]] size_t instructions() const noexcept { return instrs_.size(); }
    [[nodiscard]] CartesianTapeView view(size_t i) const noexcept {
        const Entry& e = entries_[i];
        return {instrs_.data() + e.instr, e.num_instrs, consts_.data() + e.constant, e.num_consts, e.regs, e.output};
    }
    /// Input indices that tape i loads, increasing and without repetition, limited to [from, to).
    void inputs(size_t i, size_t from, size_t to, std::vector<uint32_t>& out) const {
        out.clear();
        const CartesianTapeView t = view(i);
        for (size_t k = 0; k < t.num_instrs; ++k) {
            if (t.instrs[k].op == OP_LOAD_INPUT && t.instrs[k].imm_idx >= from && t.instrs[k].imm_idx < to) {
                out.push_back(t.instrs[k].imm_idx);
            }
        }
        std::sort(out.begin(), out.end());
        out.erase(std::unique(out.begin(), out.end()), out.end());
    }
    /// Whether any tape loads input `k`.
    [[nodiscard]] bool reads(uint32_t k) const noexcept {
        return std::any_of(instrs_.begin(), instrs_.end(),
                           [k](const CartesianInstr& i) { return i.op == OP_LOAD_INPUT && i.imm_idx == k; });
    }
    [[nodiscard]] double memory_bytes() const noexcept {
        return static_cast<double>(instrs_.size() * sizeof(CartesianInstr) + consts_.size() * sizeof(double) +
                                   entries_.size() * sizeof(Entry));
    }
    void hash(Fnv1a& h) const noexcept {
        h.add(static_cast<uint64_t>(entries_.size()));
        for (size_t i = 0; i < entries_.size(); ++i) {
            const CartesianTapeView t = view(i);
            h.add(static_cast<uint64_t>(t.num_instrs));
            for (size_t k = 0; k < t.num_instrs; ++k) {
                const CartesianInstr& ins = t.instrs[k];
                h.add((uint64_t{ins.op} << 48) | (uint64_t{ins.dst} << 32) | (uint64_t{ins.src_a} << 16) | ins.src_b);
                h.add(uint64_t{ins.imm_idx});
            }
            h.add(static_cast<uint64_t>(t.num_consts));
            for (size_t k = 0; k < t.num_consts; ++k) {
                h.add(t.consts[k]);
            }
            h.add(uint64_t{t.output_reg});
        }
    }

private:
    struct Entry {
        size_t instr;
        size_t num_instrs;
        size_t constant;
        size_t num_consts;
        uint32_t regs;
        uint32_t output;
    };
    std::vector<CartesianInstr> instrs_;
    std::vector<double> consts_;
    std::vector<Entry> entries_;
    size_t registers_ = 0;
};

/// Inputs of every tape: 0 is t, 1 ... n are y_0 ... y_{n-1}, n + 1 ... are the parameters. The Jacobian is
/// computed with forward-mode derivatives, eight partial derivatives per pass, and only where a tape reads a
/// component of y. Its sparsity follows from the tapes.
class TapeSystem final : public Problem {
public:
    TapeSystem(std::span<const CartesianTapeView> equations, std::span<const double> parameters,
               std::span<const CartesianTapeView> events = {}, std::span<const EventRule> rules = {})
        : n_(equations.size()), parameters_(parameters.begin(), parameters.end()), rules_(rules.begin(), rules.end()) {
        if (n_ == 0) {
            throw std::invalid_argument("the system has no equations");
        }
        if (n_ > std::numeric_limits<uint32_t>::max() - 1 - parameters_.size()) {
            throw std::invalid_argument("more equations than an input index can address");
        }
        if (events.size() != rules.size()) {
            throw std::invalid_argument("one rule per event is needed");
        }
        if (!std::isfinite(max_abs(parameters))) {
            throw std::invalid_argument("parameters must be finite");
        }
        const size_t inputs = 1 + n_ + parameters_.size();
        f_.add(equations, inputs, "equation");
        events_.add(events, inputs, "event");
        const size_t registers = std::max(f_.registers(), events_.registers());
        scalar_.resize(registers);
        dual_.resize(f_.registers());

        std::vector<uint32_t> in;
        pattern_.row_start.reserve(n_ + 1);
        pattern_.row_start.push_back(0);
        for (size_t i = 0; i < n_; ++i) {
            f_.inputs(i, 1, n_ + 1, in);
            for (const uint32_t k : in) {
                pattern_.column.push_back(k - 1);
            }
            pattern_.row_start.push_back(pattern_.column.size());
        }
        for (size_t i = 0; i < events_.size(); ++i) {
            events_.inputs(i, 1, n_ + 1, in);
            for (const uint32_t k : in) {
                event_inputs_.push_back(k - 1);
            }
        }
        std::sort(event_inputs_.begin(), event_inputs_.end());
        event_inputs_.erase(std::unique(event_inputs_.begin(), event_inputs_.end()), event_inputs_.end());
    }

    [[nodiscard]] size_t size() const noexcept override { return n_; }

    void rhs(double t, std::span<const double> y, std::span<double> f) override {
        for (size_t i = 0; i < n_; ++i) {
            f[i] = run(f_.view(i), t, y);
        }
    }

    [[nodiscard]] bool depends_on_time() const noexcept override { return f_.reads(0); }

    [[nodiscard]] const SparsePattern* jacobian_pattern() const noexcept override { return &pattern_; }

    void jacobian(double t, std::span<const double> y, std::span<double> values) override {
        for (size_t i = 0; i < n_; ++i) {
            const CartesianTapeView tape = f_.view(i);
            const size_t end = pattern_.row_start[i + 1];
            for (size_t from = pattern_.row_start[i]; from < end; from += kLanes) {
                const size_t count = std::min(kLanes, end - from);
                const uint32_t* column = pattern_.column.data() + from;
                detail::run_tape<Dual, kLanes>(tape, dual_.data(), [&](uint32_t k, size_t lane) noexcept {
                    return Dual{input(k, t, y), (lane < count && k == column[lane] + 1U) ? 1.0 : 0.0};
                });
                for (size_t lane = 0; lane < count; ++lane) {
                    values[from + lane] = dual_[tape.output_reg].get(lane).der;
                }
            }
        }
    }

    [[nodiscard]] std::span<const EventRule> events() const noexcept override { return rules_; }
    [[nodiscard]] std::span<const uint32_t> event_inputs() const noexcept override { return event_inputs_; }
    [[nodiscard]] double event(size_t k, double t, std::span<const double> y) override { return run(events_.view(k), t, y); }

    [[nodiscard]] std::span<double> parameters() noexcept override { return parameters_; }

    [[nodiscard]] uint64_t fingerprint() const override {
        Fnv1a h;
        h.add(uint64_t{1}); // kind of problem
        h.add(static_cast<uint64_t>(parameters_.size()));
        f_.hash(h);
        events_.hash(h);
        return h.value();
    }
    [[nodiscard]] double instructions_per_rhs() const noexcept override { return static_cast<double>(f_.instructions()); }
    [[nodiscard]] double memory_bytes() const noexcept override {
        return f_.memory_bytes() + events_.memory_bytes() +
               static_cast<double>(pattern_.entries() * sizeof(uint32_t) + (n_ + 1) * sizeof(size_t) +
                                   scalar_.size() * sizeof(scalar_[0]) + dual_.size() * sizeof(dual_[0]));
    }
    [[nodiscard]] std::string describe(size_t i) const override { return "equation " + std::to_string(i + 1); }

private:
    static constexpr size_t kLanes = 8;

    [[nodiscard]] double input(uint32_t k, double t, std::span<const double> y) const noexcept {
        return (k == 0) ? t : (k <= n_) ? y[k - 1] : parameters_[k - 1 - n_];
    }
    [[nodiscard]] double run(const CartesianTapeView& tape, double t, std::span<const double> y) noexcept {
        detail::run_tape<double, 1>(tape, scalar_.data(), [&](uint32_t k, size_t) noexcept { return input(k, t, y); });
        return scalar_[tape.output_reg].c[0][0];
    }

    size_t n_;
    std::vector<double> parameters_;
    std::vector<EventRule> rules_;
    TapeStore f_;
    TapeStore events_;
    SparsePattern pattern_;
    std::vector<uint32_t> event_inputs_;
    std::vector<detail::Lanes<double, 1>> scalar_;
    std::vector<detail::Lanes<Dual, kLanes>> dual_;
};

} // namespace cartesian::applicate
