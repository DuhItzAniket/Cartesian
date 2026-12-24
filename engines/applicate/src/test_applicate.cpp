#include "cartesian/pde_quantum.hpp"
#include "cartesian/pde_wave2d.hpp"
#include "cartesian/symplectic.hpp"

#include <cmath>
#include <cstdlib>
#include <iostream>
#include <numbers>
#include <stdexcept>

namespace {
void require(bool condition, const char* message) {
    if (!condition) {
        std::cerr << "[Applicate TEST FAILED] " << message << "\n";
        std::exit(1);
    }
}
} // namespace

int main() {
    // 1. Test Yoshida-4 Symplectic integration of nonlinear pendulum:
    //    T(p) = 0.5 * p^2,  V(q) = 1.0 - cos(q)
    const double t_consts[] = {0.5};
    const CartesianInstr t_instrs[] = {
        {OP_LOAD_INPUT, 0, 0, 0, 0, 0, 0}, // r0 = p
        {OP_SQUARE,     0, 1, 0, 0, 0, 0}, // r1 = p^2
        {OP_LOAD_CONST, 0, 2, 0, 0, 0, 0}, // r2 = 0.5
        {OP_MUL,        0, 3, 2, 1, 0, 0}, // r3 = 0.5 * p^2
    };
    const CartesianTapeView T_tape{t_instrs, 4, t_consts, 1, 4, 3};

    const double v_consts[] = {1.0};
    const CartesianInstr v_instrs[] = {
        {OP_LOAD_INPUT, 0, 0, 0, 0, 0, 0}, // r0 = q
        {OP_COS,        0, 1, 0, 0, 0, 0}, // r1 = cos(q)
        {OP_LOAD_CONST, 0, 2, 0, 0, 0, 0}, // r2 = 1.0
        {OP_SUB,        0, 3, 2, 1, 0, 0}, // r3 = 1.0 - cos(q)
    };
    const CartesianTapeView V_tape{v_instrs, 4, v_consts, 1, 4, 3};

    const auto summary = cartesian::applicate::integrate_yoshida4(T_tape, V_tape, 1.2, 0.0, 0.005, 50000);
    std::cout << "[Applicate C++23] Nonlinear Pendulum (50,000 Yoshida-4 steps): E0="
              << summary.initial_energy << " Ef=" << summary.final_energy
              << " max_drift=" << summary.max_energy_drift << "\n";
    require(summary.max_energy_drift < 1e-10, "Yoshida-4 pendulum energy drift exceeded 1e-10");

    // 2. Test Unitary Quantum Split-Step Fourier Evolution in harmonic potential V(x) = 0.5 * x^2
    cartesian::applicate::QuantumSplitStep1D qm(256, -10.0, 10.0, T_tape);
    qm.init_gaussian_wavepacket(-1.5, 0.8, 2.0);
    for (int i = 0; i < 200; ++i) {
        qm.step(0.01);
    }
    const double norm = qm.probability_norm();
    std::cout << "[Applicate C++23] Quantum Split-Step (200 steps): ||psi||^2=" << norm << "\n";
    require(std::abs(norm - 1.0) < 1e-12, "Quantum Split-Step probability norm drift exceeded 1e-12");

    // 3. Test 2D Klein-Gordon Periodic Standing Mode: exact discrete shadow Hamiltonian & dispersion
    {
        using namespace cartesian::applicate;
        Wave2DConfig cfg{
            .nx = 64,
            .ny = 64,
            .lx = 2.0 * std::numbers::pi,
            .ly = 2.0 * std::numbers::pi,
            .wave_speed = 1.25,
            .mass = 0.75,
            .nonlinearity = 0.0,
            .bc = BoundaryCondition2D::Periodic,
        };
        Wave2DSolver kg(cfg);
        kg.init_standing_mode(2, 1, 1.0);

        const double dt = 0.4 * kg.max_stable_dt();
        const uint64_t steps = 800;
        const auto res = kg.evolve(dt, steps);

        const double rel_shadow = res.max_shadow_energy_drift / res.initial_shadow_energy;
        const double rel_phys = res.max_energy_drift / res.initial_energy;
        std::cout << "[Applicate C++23] 2D Klein-Gordon Periodic (800 Leapfrog steps, CFL="
                  << res.cfl_number << "): E0=" << res.initial_energy
                  << " rel_E_drift=" << rel_phys
                  << " rel_shadow_drift=" << rel_shadow << "\n";
        require(res.cfl_number > 0.0 && res.cfl_number < 1.0, "2D KG CFL number out of bounds");
        require(rel_shadow < 1e-12, "2D KG Periodic shadow Hamiltonian drift exceeded 1e-12");
        require(rel_phys < 5e-3, "2D KG Periodic physical Hamiltonian drift exceeded 5e-3");

        // Verify exact discrete dispersion relation vs simulated field & continuum dispersion accuracy
        const double kx = 2.0 * std::numbers::pi * 2.0 / cfg.lx;
        const double ky = 2.0 * std::numbers::pi * 1.0 / cfg.ly;
        const double omega_num = Wave2DSolver::discrete_dispersion_omega(
            kx, ky, kg.dx(), kg.dy(), dt, cfg.wave_speed, cfg.mass);
        const double omega_exact = Wave2DSolver::continuum_dispersion_omega(kx, ky, cfg.wave_speed, cfg.mass);
        const double rel_disp_err = std::abs(omega_num - omega_exact) / omega_exact;

        double max_mode_err = 0.0;
        const double cos_wt = std::cos(omega_num * res.final_time);
        for (size_t j = 0; j < kg.ny(); ++j) {
            const double y = static_cast<double>(j) * kg.dy();
            for (size_t i = 0; i < kg.nx(); ++i) {
                const double x = static_cast<double>(i) * kg.dx();
                const double expected = std::cos(kx * x) * std::cos(ky * y) * cos_wt;
                max_mode_err = std::max(max_mode_err, std::abs(kg.u(i, j) - expected));
            }
        }
        std::cout << "[Applicate C++23] 2D Klein-Gordon Dispersion: omega_num=" << omega_num
                  << " omega_exact=" << omega_exact
                  << " rel_disp_err=" << rel_disp_err
                  << " max_mode_err=" << max_mode_err << "\n";
        require(max_mode_err < 1e-11, "2D KG Periodic standing mode error exceeded 1e-11");
        require(rel_disp_err < 5e-3, "2D KG continuum dispersion relative error exceeded 5e-3");
    }

    // 4. Test 2D Pure Wave Equation with Dirichlet BCs (drumhead standing mode)
    {
        using namespace cartesian::applicate;
        Wave2DConfig cfg{
            .nx = 65,
            .ny = 65,
            .lx = 1.0,
            .ly = 1.0,
            .wave_speed = 1.0,
            .mass = 0.0,
            .nonlinearity = 0.0,
            .bc = BoundaryCondition2D::Dirichlet,
        };
        Wave2DSolver wave(cfg);
        wave.init_standing_mode(2, 3, 1.0);

        const double dt = 0.45 * wave.max_stable_dt();
        const auto res = wave.evolve(dt, 600);
        const double rel_shadow = res.max_shadow_energy_drift / res.initial_shadow_energy;

        // Verify Dirichlet boundary remains identically zero
        for (size_t i = 0; i < wave.nx(); ++i) {
            require(wave.u(i, 0) == 0.0 && wave.u(i, wave.ny() - 1) == 0.0, "Dirichlet y-boundary violated");
        }
        for (size_t j = 0; j < wave.ny(); ++j) {
            require(wave.u(0, j) == 0.0 && wave.u(wave.nx() - 1, j) == 0.0, "Dirichlet x-boundary violated");
        }

        const double kx = std::numbers::pi * 2.0 / cfg.lx;
        const double ky = std::numbers::pi * 3.0 / cfg.ly;
        const double omega_num = Wave2DSolver::discrete_dispersion_omega(
            kx, ky, wave.dx(), wave.dy(), dt, cfg.wave_speed, 0.0);
        const double cos_wt = std::cos(omega_num * res.final_time);
        double max_mode_err = 0.0;
        for (size_t j = 0; j < wave.ny(); ++j) {
            const double y = static_cast<double>(j) * wave.dy();
            for (size_t i = 0; i < wave.nx(); ++i) {
                const double x = static_cast<double>(i) * wave.dx();
                const double expected = std::sin(kx * x) * std::sin(ky * y) * cos_wt;
                max_mode_err = std::max(max_mode_err, std::abs(wave.u(i, j) - expected));
            }
        }
        std::cout << "[Applicate C++23] 2D Wave Dirichlet (600 steps): rel_shadow_drift="
                  << rel_shadow << " max_mode_err=" << max_mode_err << "\n";
        require(rel_shadow < 1e-12, "2D Wave Dirichlet shadow energy drift exceeded 1e-12");
        require(max_mode_err < 1e-11, "2D Wave Dirichlet standing mode error exceeded 1e-11");
    }

    // 5. Test Nonlinear Klein-Gordon (phi^4) Symplectic Energy Conservation + CFL Rejection
    {
        using namespace cartesian::applicate;
        Wave2DConfig cfg{
            .nx = 48,
            .ny = 48,
            .lx = 4.0,
            .ly = 4.0,
            .wave_speed = 1.0,
            .mass = 1.2,
            .nonlinearity = 2.0,
            .bc = BoundaryCondition2D::Periodic,
        };
        Wave2DSolver nlkg(cfg);
        nlkg.init_gaussian_pulse(2.0, 2.0, 0.45, 0.8);

        // Verify CFL guard rejects unstable timesteps
        const double unstable_dt = 1.05 * nlkg.max_stable_dt();
        require(!nlkg.is_cfl_stable(unstable_dt), "CFL check failed to flag unstable dt");
        bool caught_cfl = false;
        try {
            nlkg.step(unstable_dt);
        } catch (const std::invalid_argument&) {
            caught_cfl = true;
        }
        require(caught_cfl, "Wave2DSolver::step did not throw on CFL violation");

        const double dt = 0.25 * nlkg.max_stable_dt();
        const auto res = nlkg.evolve(dt, 500);
        const double rel_phys = res.max_energy_drift / res.initial_energy;
        std::cout << "[Applicate C++23] 2D Nonlinear Klein-Gordon phi^4 (500 steps): E0="
                  << res.initial_energy << " Ef=" << res.final_energy
                  << " rel_E_drift=" << rel_phys << "\n";
        require(rel_phys < 5e-3, "Nonlinear Klein-Gordon phi^4 energy drift exceeded 5e-3");
    }

    return 0;
}


