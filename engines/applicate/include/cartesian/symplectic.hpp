#pragma once

#include "cartesian/numerics.hpp"
#include "cartesian/tape_vm.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <span>
#include <stdexcept>
#include <type_traits>
#include <vector>

namespace cartesian::applicate {

/// Explicit symplectic integrators for separable Hamiltonians H(q, p) = T(p) + V(q) with N degrees of
/// freedom, where T and V are tapes of N inputs each. All methods are symmetric compositions of
/// drift-kick-drift leapfrog steps. In exact arithmetic each step is a symplectic map, so for step sizes
/// well below the shortest period the energy error stays bounded, of size O(dt^order), over very long
/// times. Rounding adds a slow random walk on top.
///
/// These methods do not apply when T depends on q (the double pendulum, for example); use
/// symplectic_implicit.hpp for such systems.
enum class SymplecticMethod : int32_t {
    StormerVerlet = 2, // order 2, 1 force evaluation per step
    Yoshida4 = 4,      // order 4, 3 force evaluations (Yoshida 1990, triple jump)
    Yoshida6 = 6       // order 6, 7 force evaluations (Yoshida 1990, solution A)
};

/// Coefficients of drift(c0) kick(d0) drift(c1) ... kick(d_{s-1}) drift(c_s).
struct SymplecticStages {
    std::array<double, 8> drift{};
    std::array<double, 7> kick{};
    size_t stages = 0;
};

namespace detail {
template <size_t S>
[[nodiscard]] constexpr SymplecticStages compose_leapfrog(const std::array<double, S>& w) noexcept {
    static_assert(S >= 1 && S <= 7);
    SymplecticStages out;
    out.stages = S;
    out.drift[0] = 0.5 * w[0];
    for (size_t i = 0; i < S; ++i) {
        out.kick[i] = w[i];
        out.drift[i + 1] = (i + 1 < S) ? 0.5 * (w[i] + w[i + 1]) : 0.5 * w[i];
    }
    return out;
}

inline constexpr double kCbrt2 = 1.2599210498948731647672106072782;
inline constexpr double kY4Outer = 1.0 / (2.0 - kCbrt2);
inline constexpr double kY4Inner = -kCbrt2 / (2.0 - kCbrt2);

// Yoshida (1990) solution A; digits as in Hairer, Lubich & Wanner, Geometric Numerical Integration, V.3.2.
inline constexpr double kY6a = 0.78451361047755726381949763;
inline constexpr double kY6b = 0.23557321335935813368479318;
inline constexpr double kY6c = -1.17767998417887100694641568;
inline constexpr double kY6d = 1.31518632068391121888424973;

inline constexpr SymplecticStages kVerletStages = compose_leapfrog(std::array{1.0});
inline constexpr SymplecticStages kYoshida4Stages = compose_leapfrog(std::array{kY4Outer, kY4Inner, kY4Outer});
inline constexpr SymplecticStages kYoshida6Stages =
    compose_leapfrog(std::array{kY6a, kY6b, kY6c, kY6d, kY6c, kY6b, kY6a});
} // namespace detail

[[nodiscard]] inline const SymplecticStages& symplectic_stages(SymplecticMethod method) {
    switch (method) {
        case SymplecticMethod::StormerVerlet: return detail::kVerletStages;
        case SymplecticMethod::Yoshida4: return detail::kYoshida4Stages;
        case SymplecticMethod::Yoshida6: return detail::kYoshida6Stages;
    }
    throw std::invalid_argument("unknown symplectic method (expected order 2, 4 or 6)");
}

/// Advances W independent trajectories at once. Coordinate d of lane l is q[d * stride + l], likewise p.
template <size_t W>
class SeparableStepper {
public:
    SeparableStepper(const CartesianTapeView& kinetic_p, const CartesianTapeView& potential_q, size_t dof)
        : dof_(dof),
          kinetic_(kinetic_p, checked_dof(dof)),
          potential_(potential_q, dof),
          kinetic_grad_(kinetic_p, dof),
          potential_grad_(potential_q, dof) {}

    [[nodiscard]] size_t dof() const noexcept { return dof_; }

    /// out += scale * grad f(at), one forward-mode pass per degree of freedom.
    static void add_gradient(TapeEvaluator<Dual, W>& f, size_t dof, const double* at, double* out, size_t stride,
                             double scale) noexcept {
        for (size_t d = 0; d < dof; ++d) {
            const auto& r = f([&](uint32_t k, size_t l) noexcept {
                return Dual{at[k * stride + l], (k == d) ? 1.0 : 0.0};
            });
            double* row = out + d * stride;
            for (size_t l = 0; l < W; ++l) {
                row[l] += scale * r.c[1][l];
            }
        }
    }

    void step(double* q, double* p, size_t stride, double dt, const SymplecticStages& s) noexcept {
        for (size_t i = 0; i < s.stages; ++i) {
            add_gradient(kinetic_grad_, dof_, p, q, stride, s.drift[i] * dt);
            add_gradient(potential_grad_, dof_, q, p, stride, -(s.kick[i] * dt));
        }
        add_gradient(kinetic_grad_, dof_, p, q, stride, s.drift[s.stages] * dt);
    }

    [[nodiscard]] std::array<double, W> energy(const double* q, const double* p, size_t stride) noexcept {
        const auto& t = kinetic_([&](uint32_t k, size_t l) noexcept { return p[k * stride + l]; });
        const auto& v = potential_([&](uint32_t k, size_t l) noexcept { return q[k * stride + l]; });
        std::array<double, W> e;
        for (size_t l = 0; l < W; ++l) {
            e[l] = t.c[0][l] + v.c[0][l];
        }
        return e;
    }

private:
    static size_t checked_dof(size_t dof) {
        if (dof == 0) {
            throw std::invalid_argument("symplectic integrator requires at least one degree of freedom");
        }
        return dof;
    }

    size_t dof_;
    TapeEvaluator<double, W> kinetic_;
    TapeEvaluator<double, W> potential_;
    TapeEvaluator<Dual, W> kinetic_grad_;
    TapeEvaluator<Dual, W> potential_grad_;
};

struct NdofSummary {
    double initial_energy = 0.0;
    double final_energy = 0.0;
    double max_energy_drift = 0.0;     // max |H - H0| over the monitored steps; NaN if any was not finite
    double max_rel_energy_drift = 0.0; // the same divided by |H0| (infinite or NaN when H0 = 0)
    uint64_t steps_executed = 0;
};

/// Integrate one N-DOF trajectory in place. The energy is monitored every `monitor_stride` steps and at the
/// end. Throws std::invalid_argument on invalid tapes, sizes or dt.
inline NdofSummary integrate_separable(
    const CartesianTapeView& kinetic_p,
    const CartesianTapeView& potential_q,
    SymplecticMethod method,
    std::span<double> q,
    std::span<double> p,
    double dt,
    uint64_t steps,
    uint64_t monitor_stride = 64) {
    if (q.size() != p.size()) {
        throw std::invalid_argument("integrate_separable: q and p must have the same length");
    }
    if (!std::isfinite(dt) || monitor_stride == 0) {
        throw std::invalid_argument("integrate_separable: dt must be finite and monitor_stride positive");
    }
    const SymplecticStages& stages = symplectic_stages(method);
    SeparableStepper<1> stepper(kinetic_p, potential_q, q.size());

    NdofSummary out;
    out.initial_energy = stepper.energy(q.data(), p.data(), 1)[0];
    out.final_energy = out.initial_energy;
    for (uint64_t s = 0; s < steps; ++s) {
        stepper.step(q.data(), p.data(), 1, dt, stages);
        if (s % monitor_stride == 0 || s + 1 == steps) {
            out.final_energy = stepper.energy(q.data(), p.data(), 1)[0];
            out.max_energy_drift = nan_max(out.max_energy_drift, std::abs(out.final_energy - out.initial_energy));
        }
    }
    out.max_rel_energy_drift = out.max_energy_drift / std::abs(out.initial_energy);
    out.steps_executed = steps;
    return out;
}

/// One-degree-of-freedom Yoshida-4 behind `cartesian_applicate_yoshida4`. Invalid tapes or a non-finite dt
/// give a summary whose fields are NaN and whose `steps_executed` is 0.
inline SymplecticSummary integrate_yoshida4(
    const CartesianTapeView& kinetic_p_tape,
    const CartesianTapeView& potential_q_tape,
    double q0,
    double p0,
    double dt,
    uint64_t steps) {
    if (validate_tape(kinetic_p_tape, 1) != TapeStatus::Ok || validate_tape(potential_q_tape, 1) != TapeStatus::Ok ||
        !std::isfinite(dt)) {
        constexpr double nan = std::numeric_limits<double>::quiet_NaN();
        return SymplecticSummary{nan, nan, nan, nan, nan, 0};
    }
    double q = q0;
    double p = p0;
    const NdofSummary s = integrate_separable(
        kinetic_p_tape, potential_q_tape, SymplecticMethod::Yoshida4, {&q, 1}, {&p, 1}, dt, steps);
    return SymplecticSummary{
        .final_q = q,
        .final_p = p,
        .initial_energy = s.initial_energy,
        .final_energy = s.final_energy,
        .max_energy_drift = s.max_energy_drift,
        .steps_executed = steps,
    };
}

/// Ensemble of trajectories of one separable system in structure-of-arrays layout: coordinate d of
/// trajectory i is q()[d * count + i]. Trajectories are advanced in blocks of 8 lanes; the tape opcode is
/// dispatched once per block and arithmetic opcodes run as fixed-width loops the compiler vectorizes
/// (transcendental opcodes still call the scalar math library per lane).
class TrajectoryEnsemble {
public:
    static constexpr size_t kLanes = 8;

    TrajectoryEnsemble(const CartesianTapeView& kinetic_p, const CartesianTapeView& potential_q, size_t dof, size_t count)
        : dof_(dof),
          count_(count),
          block_(kinetic_p, potential_q, dof),
          single_(kinetic_p, potential_q, dof),
          q_(dof * count, 0.0),
          p_(dof * count, 0.0) {}

    [[nodiscard]] size_t dof() const noexcept { return dof_; }
    [[nodiscard]] size_t count() const noexcept { return count_; }
    [[nodiscard]] std::span<double> q() noexcept { return q_; }
    [[nodiscard]] std::span<double> p() noexcept { return p_; }
    [[nodiscard]] std::span<const double> q() const noexcept { return q_; }
    [[nodiscard]] std::span<const double> p() const noexcept { return p_; }

    /// Energy of every trajectory.
    [[nodiscard]] std::vector<double> energies() {
        std::vector<double> e(count_);
        for_each_block([&](auto& stepper, size_t first, auto width) {
            const auto h = stepper.energy(q_.data() + first, p_.data() + first, count_);
            std::copy_n(h.begin(), width(), e.begin() + static_cast<std::ptrdiff_t>(first));
        });
        return e;
    }

    /// Advance every trajectory by `steps` steps. Returns the largest |H - H0| of each trajectory,
    /// monitored every `monitor_stride` steps and at the end.
    std::vector<double> integrate(SymplecticMethod method, double dt, uint64_t steps, uint64_t monitor_stride = 64) {
        if (!std::isfinite(dt) || monitor_stride == 0) {
            throw std::invalid_argument("TrajectoryEnsemble: dt must be finite and monitor_stride positive");
        }
        const SymplecticStages& stages = symplectic_stages(method);
        std::vector<double> drift(count_, 0.0);
        for_each_block([&](auto& stepper, size_t first, auto width) {
            double* q = q_.data() + first;
            double* p = p_.data() + first;
            const auto h0 = stepper.energy(q, p, count_);
            for (uint64_t s = 0; s < steps; ++s) {
                stepper.step(q, p, count_, dt, stages);
                if (s % monitor_stride == 0 || s + 1 == steps) {
                    const auto h = stepper.energy(q, p, count_);
                    for (size_t l = 0; l < width(); ++l) {
                        drift[first + l] = nan_max(drift[first + l], std::abs(h[l] - h0[l]));
                    }
                }
            }
        });
        return drift;
    }

private:
    template <class F>
    void for_each_block(F&& f) {
        size_t i = 0;
        for (; i + kLanes <= count_; i += kLanes) {
            f(block_, i, std::integral_constant<size_t, kLanes>{});
        }
        for (; i < count_; ++i) {
            f(single_, i, std::integral_constant<size_t, 1>{});
        }
    }

    size_t dof_;
    size_t count_;
    SeparableStepper<kLanes> block_;
    SeparableStepper<1> single_;
    std::vector<double> q_;
    std::vector<double> p_;
};

} // namespace cartesian::applicate
