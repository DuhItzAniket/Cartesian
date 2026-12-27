#pragma once

#include "cartesian/symplectic.hpp"

#include <algorithm>
#include <cmath>
#include <vector>

namespace cartesian::applicate {

// ============================================================================
// Poincare sections
// ============================================================================

/// Section {z : z[coordinate] = value} in phase space z = (q_0..q_{N-1}, p_0..p_{N-1}).
struct PoincareSection {
    size_t coordinate = 0;
    double value = 0.0;
    int direction = +1; // +1: crossings with z[coordinate] increasing, -1: decreasing, 0: both
};

struct SectionCrossing {
    double time = 0.0;
    std::vector<double> q;
    std::vector<double> p;
};

/// Integrate from (q, p) and collect up to `max_crossings` section crossings within `max_steps` steps.
/// A crossing is detected by a sign change across a step and located by solving for the partial step size
/// tau in (0, dt] of the integrator itself, so the points inherit the order of `method`. Two crossings inside
/// one step are not seen; choose dt well below the crossing interval. A trajectory that starts exactly on
/// the section does not count its starting point.
[[nodiscard]] inline std::vector<SectionCrossing> poincare_section(
    const CartesianTapeView& kinetic_p,
    const CartesianTapeView& potential_q,
    std::span<const double> q0,
    std::span<const double> p0,
    const PoincareSection& section,
    SymplecticMethod method,
    double dt,
    uint64_t max_steps,
    size_t max_crossings) {
    const size_t dof = q0.size();
    if (p0.size() != dof || section.coordinate >= 2 * dof || !std::isfinite(section.value)) {
        throw std::invalid_argument("poincare_section: inconsistent sizes or section definition");
    }
    if (!(dt > 0.0) || !std::isfinite(dt)) {
        throw std::invalid_argument("poincare_section: dt must be finite and positive");
    }
    const SymplecticStages& stages = symplectic_stages(method);
    SeparableStepper<1> stepper(kinetic_p, potential_q, dof);
    std::vector<double> q(q0.begin(), q0.end());
    std::vector<double> p(p0.begin(), p0.end());
    std::vector<double> qa(dof);
    std::vector<double> pa(dof);
    std::vector<double> qt(dof);
    std::vector<double> pt(dof);
    const auto offset = [&](const std::vector<double>& qq, const std::vector<double>& pp) noexcept {
        return (section.coordinate < dof ? qq[section.coordinate] : pp[section.coordinate - dof]) - section.value;
    };

    std::vector<SectionCrossing> out;
    double before = offset(q, p);
    for (uint64_t s = 0; s < max_steps && out.size() < max_crossings; ++s) {
        qa = q;
        pa = p;
        stepper.step(q.data(), p.data(), 1, dt, stages);
        const double after = offset(q, p);
        if (after != after) {
            throw std::runtime_error("poincare_section: trajectory is no longer finite");
        }
        const bool up = before < 0.0 && after >= 0.0;
        const bool down = before > 0.0 && after <= 0.0;
        if ((up && section.direction >= 0) || (down && section.direction <= 0)) {
            const auto trial = [&](double tau) noexcept {
                qt = qa;
                pt = pa;
                stepper.step(qt.data(), pt.data(), 1, tau, stages);
                return offset(qt, pt);
            };
            // Illinois (safeguarded false position) on [lo, hi] with a sign change.
            double lo = 0.0;
            double hi = dt;
            double flo = before;
            double fhi = after;
            double tau = dt;
            double f = trial(tau);
            int last_side = 0;
            for (int it = 0; it < 100 && f != 0.0 && hi - lo > 1e-16 * dt; ++it) {
                const double guess = hi - fhi * (hi - lo) / (fhi - flo);
                const double next = (guess > lo && guess < hi) ? guess : 0.5 * (lo + hi);
                if (next == tau) {
                    break;
                }
                tau = next;
                f = trial(tau);
                if ((f < 0.0) == (before < 0.0)) {
                    lo = tau;
                    flo = f;
                    if (last_side == -1) fhi *= 0.5;
                    last_side = -1;
                } else {
                    hi = tau;
                    fhi = f;
                    if (last_side == 1) flo *= 0.5;
                    last_side = 1;
                }
            }
            out.push_back({static_cast<double>(s) * dt + tau, qt, pt});
        }
        before = after;
    }
    return out;
}

// ============================================================================
// Tangent map and Lyapunov spectrum
// ============================================================================

/// Integrates a trajectory together with M tangent vectors. Each drift and kick is linearized exactly
/// (Hessian-vector products by nested dual numbers), so the tangent map is the derivative of the numerical
/// integrator, and is itself symplectic up to rounding.
class TangentFlow {
public:
    TangentFlow(const CartesianTapeView& kinetic_p, const CartesianTapeView& potential_q, SymplecticMethod method,
                std::span<const double> q0, std::span<const double> p0)
        : dof_(q0.size()),
          stages_(symplectic_stages(method)),
          kinetic_(kinetic_p, q0.size()),
          potential_(potential_q, q0.size()),
          q_(q0.begin(), q0.end()),
          p_(p0.begin(), p0.end()) {
        if (dof_ == 0 || p0.size() != dof_) {
            throw std::invalid_argument("TangentFlow: q and p must have equal, non-zero length");
        }
        // Start from the identity: tangent vector k is the k-th unit vector of (dq, dp).
        const size_t m = 2 * dof_;
        tangent_.assign(m * m, 0.0);
        for (size_t k = 0; k < m; ++k) {
            tangent_[k * m + k] = 1.0;
        }
    }

    [[nodiscard]] std::span<const double> q() const noexcept { return q_; }
    [[nodiscard]] std::span<const double> p() const noexcept { return p_; }
    /// Tangent vector k (length 2N, dq then dp).
    [[nodiscard]] std::span<double> tangent(size_t k) noexcept { return {tangent_.data() + k * 2 * dof_, 2 * dof_}; }

    void step(double dt) noexcept {
        for (size_t i = 0; i < stages_.stages; ++i) {
            shear(kinetic_, p_, q_, dof_, 0, stages_.drift[i] * dt);
            shear(potential_, q_, p_, 0, dof_, -(stages_.kick[i] * dt));
        }
        shear(kinetic_, p_, q_, dof_, 0, stages_.drift[stages_.stages] * dt);
    }

private:
    /// target += h grad f(at) and, for every tangent vector, target part += h Hess f(at) * (source part).
    void shear(TapeEvaluator<HyperDual, 1>& f, const std::vector<double>& at, std::vector<double>& target,
               size_t source_offset, size_t target_offset, double h) noexcept {
        const size_t m = 2 * dof_;
        for (size_t d = 0; d < dof_; ++d) {
            for (size_t k = 0; k < m; ++k) {
                double* w = tangent_.data() + k * m;
                const HyperDual r = f([&](uint32_t j, size_t) noexcept {
                                         return HyperDual{{at[j], w[source_offset + j]}, {(j == d) ? 1.0 : 0.0, 0.0}};
                                     }).get(0);
                w[target_offset + d] += h * r.der.der;
                if (k == 0) {
                    target[d] += h * r.der.val; // `at` is the other half of the state, so it is unaffected
                }
            }
        }
    }

    size_t dof_;
    SymplecticStages stages_;
    TapeEvaluator<HyperDual, 1> kinetic_;
    TapeEvaluator<HyperDual, 1> potential_;
    std::vector<double> q_;
    std::vector<double> p_;
    std::vector<double> tangent_;
};

/// Finite-time Lyapunov spectrum (all 2N exponents, in the order produced by the QR method, which is
/// descending for long runs) by Benettin's algorithm: evolve a full set of tangent vectors and
/// re-orthonormalize every `renorm_interval` steps. The first `transient_steps` steps align the vectors and
/// are not counted. Finite-time values are estimates: they converge no faster than log(t)/t for regular motion.
[[nodiscard]] inline std::vector<double> lyapunov_spectrum(
    const CartesianTapeView& kinetic_p,
    const CartesianTapeView& potential_q,
    std::span<const double> q0,
    std::span<const double> p0,
    SymplecticMethod method,
    double dt,
    uint64_t steps,
    uint64_t transient_steps = 0,
    uint64_t renorm_interval = 10) {
    if (!(dt > 0.0) || !std::isfinite(dt) || steps == 0 || renorm_interval == 0) {
        throw std::invalid_argument("lyapunov_spectrum: dt, steps and renorm_interval must be positive");
    }
    TangentFlow flow(kinetic_p, potential_q, method, q0, p0);
    const size_t m = 2 * q0.size();
    std::vector<double> log_growth(m, 0.0);

    // A fixed pseudo-random start. Unit vectors would be special: for uncoupled subsystems they can stay in
    // invariant subspaces and never align with the fastest-growing direction.
    uint64_t seed = 0x9E3779B97F4A7C15ULL;
    for (size_t k = 0; k < m; ++k) {
        for (double& x : flow.tangent(k)) {
            seed ^= seed << 13;
            seed ^= seed >> 7;
            seed ^= seed << 17;
            x = static_cast<double>(seed >> 11) * 0x1.0p-53 - 0.5;
        }
    }

    const auto orthonormalize = [&](bool record) {
        for (size_t k = 0; k < m; ++k) {
            auto v = flow.tangent(k);
            for (int pass = 0; pass < 2; ++pass) { // the second pass restores orthogonality lost to cancellation
                for (size_t j = 0; j < k; ++j) {
                    const auto u = flow.tangent(j);
                    double dot = 0.0;
                    for (size_t i = 0; i < m; ++i) dot += u[i] * v[i];
                    for (size_t i = 0; i < m; ++i) v[i] -= dot * u[i];
                }
            }
            double norm = 0.0;
            for (const double x : v) norm += x * x;
            norm = std::sqrt(norm);
            if (!(norm > 0.0) || !std::isfinite(norm)) {
                throw std::runtime_error("lyapunov_spectrum: tangent vectors degenerated; reduce dt or renorm_interval");
            }
            for (double& x : v) x /= norm;
            if (record) {
                log_growth[k] += std::log(norm);
            }
        }
    };

    orthonormalize(false);
    for (uint64_t s = 1; s <= transient_steps; ++s) {
        flow.step(dt);
        if (s % renorm_interval == 0 || s == transient_steps) {
            orthonormalize(false);
        }
    }
    for (uint64_t s = 1; s <= steps; ++s) {
        flow.step(dt);
        if (s % renorm_interval == 0 || s == steps) {
            orthonormalize(true);
        }
    }
    for (double& x : log_growth) {
        x /= static_cast<double>(steps) * dt;
    }
    return log_growth;
}

} // namespace cartesian::applicate
