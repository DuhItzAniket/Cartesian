#include "cartesian/pde_quantum.hpp"
#include "cartesian/symplectic.hpp"

#include <cassert>
#include <cmath>
#include <iostream>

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
    assert(summary.max_energy_drift < 1e-10);

    // 2. Test Unitary Quantum Split-Step Fourier Evolution in harmonic potential V(x) = 0.5 * x^2
    cartesian::applicate::QuantumSplitStep1D qm(256, -10.0, 10.0, T_tape);
    qm.init_gaussian_wavepacket(-1.5, 0.8, 2.0);
    for (int i = 0; i < 200; ++i) {
        qm.step(0.01);
    }
    const double norm = qm.probability_norm();
    std::cout << "[Applicate C++23] Quantum Split-Step (200 steps): ||psi||^2=" << norm << "\n";
    assert(std::abs(norm - 1.0) < 1e-12);

    return 0;
}
