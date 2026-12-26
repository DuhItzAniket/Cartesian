#pragma once

#include "cartesian/cfl.hpp"
#include "cartesian/fft.hpp"
#include "cartesian/numerics.hpp"
#include "cartesian/tape_vm.hpp"

#include <array>
#include <cmath>
#include <complex>
#include <cstddef>
#include <numbers>
#include <span>
#include <stdexcept>
#include <vector>

namespace cartesian::applicate {

/// Split-step Fourier (SSFM) solvers for the Schroedinger / Gross-Pitaevskii equation in units
/// hbar = m = 1 on a periodic box:
///
///     i psi_t = [ -1/2 laplacian + V(x) + g |psi|^2 ] psi.
///
/// g = 0 gives the linear TDSE. `step` is the Strang splitting (order 2), `step_yoshida4` its fourth-order
/// triple-jump composition. Every sub-step is a unitary map; the norm error is rounding only, and because
/// the phase factors and FFT twiddles are applied with compensated products of exactly corrected modulus
/// (fft.hpp) it does not grow secularly. The time error of the trajectory is separate: O(dt^2) or O(dt^4).
struct QuantumObservables {
    double norm = 0.0;               // integral |psi|^2
    double kinetic = 0.0;            // integral 1/2 |grad psi|^2, evaluated spectrally
    double potential = 0.0;          // integral V |psi|^2
    double interaction = 0.0;        // integral g/2 |psi|^4
    double energy = 0.0;             // kinetic + potential + interaction; <H> when g = 0 and norm = 1
    double chemical_potential = 0.0; // (kinetic + potential + 2 interaction) / norm
    std::array<double, 2> position{}; // <x>, <y>, normalized by `norm`
    std::array<double, 2> momentum{}; // <p_x>, <p_y>, normalized by `norm`
};

namespace detail {

struct SpectralAxis {
    size_t n;
    double min;
    double dx;

    SpectralAxis(size_t n_pow2, double lo, double hi)
        : n(n_pow2), min(lo), dx((hi - lo) / static_cast<double>(n_pow2)) {
        if (n < 2 || (n & (n - 1)) != 0) {
            throw std::invalid_argument("split-step grid size must be a power of 2 and at least 2");
        }
        if (!(hi > lo) || !std::isfinite(lo) || !std::isfinite(hi)) {
            throw std::invalid_argument("split-step domain must satisfy min < max with finite bounds");
        }
    }
    [[nodiscard]] double coordinate(size_t i) const noexcept { return min + static_cast<double>(i) * dx; }
    [[nodiscard]] double wavenumber(size_t i) const noexcept {
        const double idx = (i < n / 2) ? static_cast<double>(i) : static_cast<double>(i) - static_cast<double>(n);
        return idx * (2.0 * std::numbers::pi / (static_cast<double>(n) * dx));
    }
    /// Wavenumber for first derivatives: the unpaired Nyquist mode has no sign and contributes 0.
    [[nodiscard]] double derivative_wavenumber(size_t i) const noexcept { return (i == n / 2) ? 0.0 : wavenumber(i); }
    [[nodiscard]] double max_wavenumber() const noexcept { return std::numbers::pi / dx; }
};

/// Dimension-independent part of the solver. `Transform` provides forward<A>/inverse<A> on the flat array.
template <class Transform>
class SplitStepCore {
public:
    SplitStepCore(Transform fft, size_t size, double cell, double coupling, double k_max_squared)
        : fft_(std::move(fft)),
          cell_(cell),
          coupling_(coupling),
          k_max_squared_(k_max_squared),
          psi_(size),
          potential_(size),
          half_k2_(size),
          scratch_(size) {
        if (!std::isfinite(coupling)) {
            throw std::invalid_argument("split-step coupling g must be finite");
        }
    }

    [[nodiscard]] double max_stable_dt() const noexcept {
        return (coupling_ == 0.0) ? std::numeric_limits<double>::infinity() : cfl::gross_pitaevskii(k_max_squared_);
    }

    void strang(double dt) {
        const Phases& ph = phases_for(dt);
        potential_half_step(dt, ph);
        fft_.template forward<FftArithmetic::Compensated>(psi_.data());
        for (size_t i = 0; i < psi_.size(); ++i) {
            psi_[i] = rotate(psi_[i], ph.kinetic[i]);
        }
        fft_.template inverse<FftArithmetic::Compensated>(psi_.data());
        potential_half_step(dt, ph);
    }

    void check_dt(double dt, double largest_substep_ratio) const {
        if (!std::isfinite(dt) || dt == 0.0) {
            throw std::invalid_argument("split-step dt must be finite and non-zero");
        }
        if (coupling_ != 0.0 && !(std::abs(dt) * largest_substep_ratio < max_stable_dt())) {
            throw std::invalid_argument("Gross-Pitaevskii split-step violates the k_max^2 |dt| / 2 < pi limit");
        }
    }

    /// psi <- normalized exp(-dtau H[|psi|^2]) psi by Strang splitting with the density frozen at its value at
    /// the start of the step. At the fixed point the density is self-consistent, so the converged state is
    /// the ground state up to O(dtau^2) and its energy up to O(dtau^4).
    void imaginary(double dtau) {
        if (!(dtau > 0.0) || !std::isfinite(dtau)) {
            throw std::invalid_argument("imaginary-time step must be finite and positive");
        }
        for (size_t i = 0; i < psi_.size(); ++i) {
            scratch_[i] = std::exp(-0.5 * dtau * (potential_[i] + coupling_ * std::norm(psi_[i])));
        }
        const auto damp = [&] {
            for (size_t i = 0; i < psi_.size(); ++i) {
                psi_[i] *= scratch_[i].real();
            }
        };
        damp();
        fft_.forward(psi_.data());
        for (size_t i = 0; i < psi_.size(); ++i) {
            psi_[i] *= std::exp(-dtau * half_k2_[i]);
        }
        fft_.inverse(psi_.data());
        damp();
        normalize();
    }

    void normalize() {
        const double n = norm();
        if (!(n > 0.0) || !std::isfinite(n)) {
            throw std::runtime_error("split-step state cannot be normalized: its norm is zero or not finite");
        }
        const double inv = 1.0 / std::sqrt(n);
        for (auto& c : psi_) {
            c *= inv;
        }
    }

    [[nodiscard]] double norm() const noexcept {
        CompensatedSum sum;
        for (const auto& c : psi_) {
            const ExactProduct re = two_product(c.real(), c.real());
            const ExactProduct im = two_product(c.imag(), c.imag());
            sum.add(re.product);
            sum.add(im.product);
            sum.add(re.error + im.error);
        }
        return sum.value() * cell_;
    }

    /// `coordinate(i, axis)` and `wavenumber(i, axis)` map a flat index to the axis values.
    template <class Coordinate, class Wavenumber>
    [[nodiscard]] QuantumObservables observe(size_t dims, const Coordinate& coordinate, const Wavenumber& wavenumber) {
        CompensatedSum v_sum;
        CompensatedSum quartic;
        std::array<CompensatedSum, 2> x_sum;
        for (size_t i = 0; i < psi_.size(); ++i) {
            const double rho = std::norm(psi_[i]);
            v_sum.add(potential_[i] * rho);
            quartic.add(rho * rho);
            for (size_t d = 0; d < dims; ++d) {
                x_sum[d].add(coordinate(i, d) * rho);
            }
            scratch_[i] = psi_[i];
        }
        fft_.forward(scratch_.data());
        CompensatedSum spectral;
        CompensatedSum t_sum;
        std::array<CompensatedSum, 2> p_sum;
        for (size_t i = 0; i < psi_.size(); ++i) {
            const double w = std::norm(scratch_[i]);
            spectral.add(w);
            t_sum.add(half_k2_[i] * w);
            for (size_t d = 0; d < dims; ++d) {
                p_sum[d].add(wavenumber(i, d) * w);
            }
        }
        QuantumObservables o;
        o.norm = norm();
        // Parseval: sum |psi_hat|^2 = N sum |psi|^2.
        o.kinetic = t_sum.value() * cell_ / static_cast<double>(psi_.size());
        o.potential = v_sum.value() * cell_;
        o.interaction = 0.5 * coupling_ * quartic.value() * cell_;
        o.energy = o.kinetic + o.potential + o.interaction;
        o.chemical_potential = (o.kinetic + o.potential + 2.0 * o.interaction) / o.norm;
        for (size_t d = 0; d < dims; ++d) {
            o.position[d] = x_sum[d].value() * cell_ / o.norm;
            o.momentum[d] = p_sum[d].value() / spectral.value();
        }
        return o;
    }

    std::vector<std::complex<double>>& psi() noexcept { return psi_; }
    [[nodiscard]] const std::vector<std::complex<double>>& psi() const noexcept { return psi_; }
    std::vector<double>& potential() noexcept { return potential_; }
    std::vector<double>& half_k2() noexcept { return half_k2_; }

private:
    struct Phases {
        double dt = 0.0; // 0 marks an empty slot; dt = 0 is rejected by check_dt
        std::vector<UnitPhase> potential_half;
        std::vector<UnitPhase> kinetic;
    };

    const Phases& phases_for(double dt) {
        for (const Phases& p : cache_) {
            if (p.dt == dt) {
                return p;
            }
        }
        Phases& p = cache_[next_slot_];
        next_slot_ = (next_slot_ + 1) % cache_.size();
        p.dt = 0.0;
        p.kinetic.resize(psi_.size());
        for (size_t i = 0; i < psi_.size(); ++i) {
            p.kinetic[i] = make_unit_phase(-half_k2_[i] * dt);
        }
        if (coupling_ == 0.0) {
            p.potential_half.resize(psi_.size());
            for (size_t i = 0; i < psi_.size(); ++i) {
                p.potential_half[i] = make_unit_phase(-0.5 * potential_[i] * dt);
            }
        }
        p.dt = dt;
        return p;
    }

    void potential_half_step(double dt, const Phases& ph) noexcept {
        if (coupling_ == 0.0) {
            for (size_t i = 0; i < psi_.size(); ++i) {
                psi_[i] = rotate(psi_[i], ph.potential_half[i]);
            }
        } else {
            // |psi| is constant during this sub-step, so the nonlinear flow is this phase exactly.
            for (size_t i = 0; i < psi_.size(); ++i) {
                const double v = potential_[i] + coupling_ * std::norm(psi_[i]);
                psi_[i] = rotate(psi_[i], make_unit_phase(-0.5 * v * dt));
            }
        }
    }

    Transform fft_;
    double cell_;
    double coupling_;
    double k_max_squared_;
    std::vector<std::complex<double>> psi_;
    std::vector<double> potential_;
    std::vector<double> half_k2_;
    std::vector<std::complex<double>> scratch_;
    std::array<Phases, 2> cache_; // Yoshida-4 alternates between two sub-step sizes
    size_t next_slot_ = 0;
};

// Triple-jump weights of the fourth-order composition.
inline constexpr double kTripleJumpOuter = 1.3512071919596576340476878089715;  // 1 / (2 - 2^(1/3))
inline constexpr double kTripleJumpInner = -1.7024143839193152680953756179429; // 1 - 2 * outer

/// Interface shared by the 1D and 2D solvers.
template <class Transform>
class SplitStepSolver {
public:
    /// One Strang step, global error O(dt^2). Negative dt integrates backwards.
    void step(double dt) {
        core_.check_dt(dt, 1.0);
        core_.strang(dt);
    }

    /// One fourth-order step (three Strang sub-steps), global error O(dt^4).
    void step_yoshida4(double dt) {
        core_.check_dt(dt, -kTripleJumpInner);
        core_.strang(kTripleJumpOuter * dt);
        core_.strang(kTripleJumpInner * dt);
        core_.strang(kTripleJumpOuter * dt);
    }

    /// One step of normalized imaginary-time evolution towards the ground state.
    void imaginary_time_step(double dtau) { core_.imaginary(dtau); }

    /// Step limit for g != 0 (see cfl::gross_pitaevskii); infinite for the linear equation.
    [[nodiscard]] double max_stable_dt() const noexcept { return core_.max_stable_dt(); }

    [[nodiscard]] double probability_norm() const noexcept { return core_.norm(); }
    void normalize() { core_.normalize(); }

    [[nodiscard]] std::span<const std::complex<double>> psi() const noexcept { return core_.psi(); }

    /// |psi|^2 at every grid point.
    [[nodiscard]] std::vector<double> density() const {
        std::vector<double> rho;
        rho.reserve(core_.psi().size());
        for (const auto& c : core_.psi()) {
            rho.push_back(std::norm(c));
        }
        return rho;
    }

protected:
    explicit SplitStepSolver(SplitStepCore<Transform> core) : core_(std::move(core)) {}
    static double checked_potential(double v) {
        if (!std::isfinite(v)) {
            throw std::invalid_argument("split-step potential is not finite on the grid");
        }
        return v;
    }
    SplitStepCore<Transform> core_;
};

} // namespace detail

/// 1D solver on [x_min, x_max) with a tape potential V(x) (input 0 = x) and optional coupling g.
class QuantumSplitStep1D : public detail::SplitStepSolver<FftPlan> {
public:
    QuantumSplitStep1D(
        size_t n_pow2, double x_min, double x_max, const CartesianTapeView& potential_tape, double coupling = 0.0)
        : QuantumSplitStep1D(detail::SpectralAxis(n_pow2, x_min, x_max), potential_tape, coupling) {}

    [[nodiscard]] size_t n() const noexcept { return ax_.n; }
    [[nodiscard]] double dx() const noexcept { return ax_.dx; }
    [[nodiscard]] double x(size_t i) const noexcept { return ax_.coordinate(i); }

    /// Set psi_i = f(x_i) for any callable returning std::complex<double>. Does not normalize.
    template <class F>
    void set_wavefunction(F&& f) {
        for (size_t i = 0; i < ax_.n; ++i) {
            core_.psi()[i] = f(ax_.coordinate(i));
        }
    }

    /// psi ~ exp(-(x - x0)^2 / (2 sigma^2) + i k0 x), normalized on the grid.
    void init_gaussian_wavepacket(double x0, double sigma, double k0) {
        set_wavefunction([&](double x) {
            const double r = (x - x0) / sigma;
            return std::polar(std::exp(-0.5 * r * r), k0 * x);
        });
        core_.normalize();
    }

    [[nodiscard]] QuantumObservables observables() {
        return core_.observe(
            1, [&](size_t i, size_t) { return ax_.coordinate(i); },
            [&](size_t i, size_t) { return ax_.derivative_wavenumber(i); });
    }

private:
    QuantumSplitStep1D(const detail::SpectralAxis& ax, const CartesianTapeView& potential_tape, double coupling)
        : SplitStepSolver(detail::SplitStepCore<FftPlan>(
              FftPlan(ax.n), ax.n, ax.dx, coupling, ax.max_wavenumber() * ax.max_wavenumber())),
          ax_(ax) {
        TapeEvaluator<double, 1> v(potential_tape, 1);
        for (size_t i = 0; i < ax_.n; ++i) {
            const double x = ax_.coordinate(i);
            const double k = ax_.wavenumber(i);
            core_.potential()[i] = checked_potential(v([&](uint32_t, size_t) noexcept { return x; }).c[0][0]);
            core_.half_k2()[i] = 0.5 * k * k;
        }
    }

    detail::SpectralAxis ax_;
};

/// 2D solver on [x_min, x_max) x [y_min, y_max) with a tape potential V(x, y) (inputs 0, 1) and optional g.
/// Storage is row-major with x contiguous: psi()[j * nx + i] is psi(x_i, y_j).
class QuantumSplitStep2D : public detail::SplitStepSolver<Fft2DPlan> {
public:
    QuantumSplitStep2D(size_t nx, size_t ny, double x_min, double x_max, double y_min, double y_max,
                       const CartesianTapeView& potential_tape, double coupling = 0.0)
        : QuantumSplitStep2D(detail::SpectralAxis(nx, x_min, x_max), detail::SpectralAxis(ny, y_min, y_max),
                             potential_tape, coupling) {}

    [[nodiscard]] size_t nx() const noexcept { return ax_.n; }
    [[nodiscard]] size_t ny() const noexcept { return ay_.n; }
    [[nodiscard]] double dx() const noexcept { return ax_.dx; }
    [[nodiscard]] double dy() const noexcept { return ay_.dx; }
    [[nodiscard]] double x(size_t i) const noexcept { return ax_.coordinate(i); }
    [[nodiscard]] double y(size_t j) const noexcept { return ay_.coordinate(j); }

    template <class F>
    void set_wavefunction(F&& f) {
        for (size_t j = 0; j < ay_.n; ++j) {
            for (size_t i = 0; i < ax_.n; ++i) {
                core_.psi()[j * ax_.n + i] = f(ax_.coordinate(i), ay_.coordinate(j));
            }
        }
    }

    void init_gaussian_wavepacket(double x0, double y0, double sigma_x, double sigma_y, double kx, double ky) {
        set_wavefunction([&](double x, double y) {
            const double rx = (x - x0) / sigma_x;
            const double ry = (y - y0) / sigma_y;
            return std::polar(std::exp(-0.5 * (rx * rx + ry * ry)), kx * x + ky * y);
        });
        core_.normalize();
    }

    [[nodiscard]] QuantumObservables observables() {
        return core_.observe(
            2, [&](size_t i, size_t d) { return d == 0 ? ax_.coordinate(i % ax_.n) : ay_.coordinate(i / ax_.n); },
            [&](size_t i, size_t d) {
                return d == 0 ? ax_.derivative_wavenumber(i % ax_.n) : ay_.derivative_wavenumber(i / ax_.n);
            });
    }

private:
    QuantumSplitStep2D(const detail::SpectralAxis& ax, const detail::SpectralAxis& ay,
                       const CartesianTapeView& potential_tape, double coupling)
        : SplitStepSolver(detail::SplitStepCore<Fft2DPlan>(
              Fft2DPlan(ax.n, ay.n), ax.n * ay.n, ax.dx * ay.dx, coupling,
              ax.max_wavenumber() * ax.max_wavenumber() + ay.max_wavenumber() * ay.max_wavenumber())),
          ax_(ax),
          ay_(ay) {
        TapeEvaluator<double, 1> v(potential_tape, 2);
        for (size_t j = 0; j < ay_.n; ++j) {
            for (size_t i = 0; i < ax_.n; ++i) {
                const std::array<double, 2> r = {ax_.coordinate(i), ay_.coordinate(j)};
                const double kx = ax_.wavenumber(i);
                const double ky = ay_.wavenumber(j);
                const size_t idx = j * ax_.n + i;
                core_.potential()[idx] =
                    checked_potential(v([&](uint32_t k, size_t) noexcept { return r[k]; }).c[0][0]);
                core_.half_k2()[idx] = 0.5 * (kx * kx + ky * ky);
            }
        }
    }

    detail::SpectralAxis ax_;
    detail::SpectralAxis ay_;
};

} // namespace cartesian::applicate
