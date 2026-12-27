#include "cartesian/mesh_export.hpp"
#include "cartesian/pde_maxwell2d.hpp"
#include "cartesian/pde_ns2d.hpp"
#include "cartesian/pde_quantum.hpp"
#include "cartesian/pde_rd2d.hpp"
#include "cartesian/pde_wave2d.hpp"
#include "cartesian/symplectic.hpp"

#include <cmath>
#include <cstdlib>
#include <iostream>
#include <numbers>
#include <stdexcept>
#include <string>
#include <unordered_map>

namespace {
void require(bool condition, const char* message) {
    if (!condition) {
        std::cerr << "[Applicate TEST FAILED] " << message << "\n";
        std::exit(1);
    }
}
} // namespace

// End-to-end checks of each engine at the settings used by the published benchmarks. The per-module suites
// (test_tape_vm, test_symplectic, test_quantum, test_pde, test_mesh) test correctness in depth.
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

    // 2. Split-step Fourier evolution in V(x) = 0.5 * x^2: norm only. Any unit-modulus phase passes this check;
    //    test_quantum compares the state with exact solutions and runs the 50,000-step norm gate.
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

    // 6. Test 3D Implicit Surface Marching Tetrahedra: Unit Sphere x^2 + y^2 + z^2 - 1 = 0
    {
        using namespace cartesian::applicate;
        const double s_consts[] = {1.0};
        const CartesianInstr s_instrs[] = {
            {OP_LOAD_INPUT, 0, 0, 0, 0, 0, 0}, // r0 = x
            {OP_LOAD_INPUT, 0, 1, 0, 0, 1, 0}, // r1 = y
            {OP_LOAD_INPUT, 0, 2, 0, 0, 2, 0}, // r2 = z
            {OP_SQUARE,     0, 3, 0, 0, 0, 0}, // r3 = x^2
            {OP_SQUARE,     0, 4, 1, 0, 0, 0}, // r4 = y^2
            {OP_SQUARE,     0, 5, 2, 0, 0, 0}, // r5 = z^2
            {OP_ADD,        0, 6, 3, 4, 0, 0}, // r6 = x^2 + y^2
            {OP_ADD,        0, 7, 6, 5, 0, 0}, // r7 = x^2 + y^2 + z^2
            {OP_LOAD_CONST, 0, 8, 0, 0, 0, 0}, // r8 = 1.0
            {OP_SUB,        0, 9, 7, 8, 0, 0}, // r9 = x^2 + y^2 + z^2 - 1
        };
        const CartesianTapeView sphere_tape{s_instrs, 10, s_consts, 1, 10, 9};

        const MeshExtractConfig cfg{
            .x_min = -1.5, .x_max = 1.5,
            .y_min = -1.5, .y_max = 1.5,
            .z_min = -1.5, .z_max = 1.5,
            .nx = 32, .ny = 32, .nz = 32,
            .isovalue = 0.0,
            .edge_refine_iters = 4,
        };
        const ImplicitMesh3D mesh = extract_marching_tetrahedra(sphere_tape, cfg);

        require(!mesh.vertices.empty() && mesh.triangles.size() > 1000, "Sphere mesh triangle count too small");
        require(mesh.normals.size() == mesh.vertices.size(), "Sphere mesh normal count mismatch");

        double max_res = 0.0;
        double min_norm_dot = 1.0;
        for (size_t i = 0; i < mesh.vertices.size(); ++i) {
            const auto& v = mesh.vertices[i];
            const auto& n = mesh.normals[i];
            const double in[3] = {v.x, v.y, v.z};
            max_res = std::max(max_res, std::abs(eval_scalar(sphere_tape, in)));
            const double r = std::sqrt(v.x * v.x + v.y * v.y + v.z * v.z);
            const double dot = (n.x * v.x + n.y * v.y + n.z * v.z) / r;
            min_norm_dot = std::min(min_norm_dot, dot);
        }

        // Verify watertight 2-manifold edge incidence & Euler characteristic V - E + F = 2
        std::unordered_map<uint64_t, int> edge_counts;
        for (const auto& t : mesh.triangles) {
            const uint32_t idx[3] = {t.i0, t.i1, t.i2};
            for (int e = 0; e < 3; ++e) {
                const uint32_t a = idx[e];
                const uint32_t b = idx[(e + 1) % 3];
                const uint64_t key = (static_cast<uint64_t>(std::min(a, b)) << 32) | std::max(a, b);
                ++edge_counts[key];
            }
        }
        bool watertight = true;
        for (const auto& [k, cnt] : edge_counts) {
            (void)k;
            if (cnt != 2) watertight = false;
        }
        const int64_t euler_chi = static_cast<int64_t>(mesh.vertices.size()) -
                                  static_cast<int64_t>(edge_counts.size()) +
                                  static_cast<int64_t>(mesh.triangles.size());

        const double area = mesh.surface_area();
        const double exact_area = 4.0 * std::numbers::pi;
        const double area_rel_err = std::abs(area - exact_area) / exact_area;
        const double vol = mesh.signed_volume();
        const double exact_vol = (4.0 / 3.0) * std::numbers::pi;
        const double vol_rel_err = std::abs(vol - exact_vol) / exact_vol;

        const std::string obj = mesh.to_obj("unit_sphere");
        const std::string stl = mesh.to_ascii_stl("unit_sphere");

        std::cout << "[Applicate C++23] 3D Marching Tetrahedra Unit Sphere (32^3): V="
                  << mesh.vertices.size() << " F=" << mesh.triangles.size()
                  << " chi=" << euler_chi << " watertight=" << watertight
                  << " max|F|=" << max_res << " min_n_dot=" << min_norm_dot
                  << " area=" << area << " (rel_err=" << area_rel_err
                  << ") vol=" << vol << " (rel_err=" << vol_rel_err << ")\n";

        require(watertight && euler_chi == 2, "Unit sphere mesh must be a watertight genus-0 manifold (chi=2)");
        require(max_res < 1e-2, "Unit sphere vertex implicit residual exceeded 1e-2");
        require(min_norm_dot > 0.999, "Unit sphere analytical outward normal alignment < 0.999");
        require(area_rel_err < 0.015, "Unit sphere surface area deviated > 1.5% from 4*pi");
        require(vol_rel_err < 0.015, "Unit sphere signed volume deviated > 1.5% from 4*pi/3");
        require(obj.find("o unit_sphere") != std::string::npos &&
                    obj.find("\nv ") != std::string::npos &&
                    obj.find("\nvn ") != std::string::npos &&
                    obj.find("\nf ") != std::string::npos,
                "OBJ export missing required sections");
        require(stl.find("solid unit_sphere") != std::string::npos &&
                    stl.find("facet normal") != std::string::npos &&
                    stl.find("endsolid unit_sphere") != std::string::npos,
                "ASCII STL export missing required sections");
    }

    // 7. Test 3D Implicit Surface Marching Tetrahedra: Torus (sqrt(x^2 + y^2) - 2)^2 + z^2 - 0.25 = 0
    {
        using namespace cartesian::applicate;
        const double t_consts[] = {2.0, 0.25};
        const CartesianInstr t_instrs[] = {
            {OP_LOAD_INPUT, 0,  0, 0, 0, 0, 0}, // r0 = x
            {OP_LOAD_INPUT, 0,  1, 0, 0, 1, 0}, // r1 = y
            {OP_LOAD_INPUT, 0,  2, 0, 0, 2, 0}, // r2 = z
            {OP_SQUARE,     0,  3, 0, 0, 0, 0}, // r3 = x^2
            {OP_SQUARE,     0,  4, 1, 0, 0, 0}, // r4 = y^2
            {OP_ADD,        0,  5, 3, 4, 0, 0}, // r5 = x^2 + y^2
            {OP_SQRT,       0,  6, 5, 0, 0, 0}, // r6 = sqrt(x^2 + y^2)
            {OP_LOAD_CONST, 0,  7, 0, 0, 0, 0}, // r7 = 2.0 (major radius R)
            {OP_SUB,        0,  8, 6, 7, 0, 0}, // r8 = rho - 2.0
            {OP_SQUARE,     0,  9, 8, 0, 0, 0}, // r9 = (rho - 2)^2
            {OP_SQUARE,     0, 10, 2, 0, 0, 0}, // r10 = z^2
            {OP_ADD,        0, 11, 9, 10, 0, 0}, // r11 = (rho - 2)^2 + z^2
            {OP_LOAD_CONST, 0, 12, 0, 0, 1, 0}, // r12 = 0.25 (minor radius r^2)
            {OP_SUB,        0, 13, 11, 12, 0, 0}, // r13 = (rho - 2)^2 + z^2 - 0.25
        };
        const CartesianTapeView torus_tape{t_instrs, 14, t_consts, 2, 14, 13};

        const MeshExtractConfig cfg{
            .x_min = -2.8, .x_max = 2.8,
            .y_min = -2.8, .y_max = 2.8,
            .z_min = -0.8, .z_max = 0.8,
            .nx = 40, .ny = 40, .nz = 16,
            .isovalue = 0.0,
            .edge_refine_iters = 4,
        };
        const ImplicitMesh3D mesh = extract_marching_tetrahedra(torus_tape, cfg);

        require(!mesh.vertices.empty() && mesh.triangles.size() > 1000, "Torus mesh triangle count too small");

        double max_res = 0.0;
        double min_norm_dot = 1.0;
        for (size_t i = 0; i < mesh.vertices.size(); ++i) {
            const auto& v = mesh.vertices[i];
            const auto& n = mesh.normals[i];
            const double in[3] = {v.x, v.y, v.z};
            max_res = std::max(max_res, std::abs(eval_scalar(torus_tape, in)));
            // Exact torus outward unit normal: ((rho - R) * x / rho, (rho - R) * y / rho, z) / r
            const double rho = std::sqrt(v.x * v.x + v.y * v.y);
            const double ex = (rho - 2.0) * (v.x / rho);
            const double ey = (rho - 2.0) * (v.y / rho);
            const double ez = v.z;
            const double elen = std::sqrt(ex * ex + ey * ey + ez * ez);
            const double dot = (n.x * ex + n.y * ey + n.z * ez) / elen;
            min_norm_dot = std::min(min_norm_dot, dot);
        }

        std::unordered_map<uint64_t, int> edge_counts;
        for (const auto& t : mesh.triangles) {
            const uint32_t idx[3] = {t.i0, t.i1, t.i2};
            for (int e = 0; e < 3; ++e) {
                const uint32_t a = idx[e];
                const uint32_t b = idx[(e + 1) % 3];
                const uint64_t key = (static_cast<uint64_t>(std::min(a, b)) << 32) | std::max(a, b);
                ++edge_counts[key];
            }
        }
        bool watertight = true;
        for (const auto& [k, cnt] : edge_counts) {
            (void)k;
            if (cnt != 2) watertight = false;
        }
        const int64_t euler_chi = static_cast<int64_t>(mesh.vertices.size()) -
                                  static_cast<int64_t>(edge_counts.size()) +
                                  static_cast<int64_t>(mesh.triangles.size());

        const double area = mesh.surface_area();
        const double exact_area = 4.0 * std::numbers::pi * std::numbers::pi * 2.0 * 0.5; // 4*pi^2*R*r
        const double area_rel_err = std::abs(area - exact_area) / exact_area;
        const double vol = mesh.signed_volume();
        const double exact_vol = 2.0 * std::numbers::pi * std::numbers::pi * 2.0 * 0.25; // 2*pi^2*R*r^2
        const double vol_rel_err = std::abs(vol - exact_vol) / exact_vol;

        const std::string obj = mesh.to_obj("torus");
        const std::string stl = mesh.to_ascii_stl("torus");

        std::cout << "[Applicate C++23] 3D Marching Tetrahedra Torus (40x40x16): V="
                  << mesh.vertices.size() << " F=" << mesh.triangles.size()
                  << " chi=" << euler_chi << " watertight=" << watertight
                  << " max|F|=" << max_res << " min_n_dot=" << min_norm_dot
                  << " area=" << area << " (rel_err=" << area_rel_err
                  << ") vol=" << vol << " (rel_err=" << vol_rel_err << ")\n";

        require(watertight && euler_chi == 0, "Torus mesh must be a watertight genus-1 manifold (chi=0)");
        require(max_res < 1e-2, "Torus vertex implicit residual exceeded 1e-2");
        require(min_norm_dot > 0.999, "Torus analytical outward normal alignment < 0.999");
        require(area_rel_err < 0.02, "Torus surface area deviated > 2% from 4*pi^2*R*r");
        require(vol_rel_err < 0.02, "Torus signed volume deviated > 2% from 2*pi^2*R*r^2");
        require(obj.find("o torus") != std::string::npos && stl.find("solid torus") != std::string::npos,
                "Torus OBJ/STL export header missing");
    }

    // 8. Test 2D TMz Maxwell Yee-FDTD: PEC Cavity TM_{11} Resonance, Periodic Energy & Courant Guard
    {
        using namespace cartesian::applicate;
        Maxwell2DConfig pec_cfg{
            .nx = 64,
            .ny = 64,
            .lx = 1.0,
            .ly = 1.0,
            .epsilon = 1.0,
            .mu = 1.0,
            .bc = MaxwellBC2D::PEC,
        };
        MaxwellYee2D cav(pec_cfg);
        cav.init_tm_mode(1, 1, 1.0);

        // Verify Courant guard rejects unstable timesteps
        const double bad_dt = 1.05 * cav.max_stable_dt();
        require(!cav.is_courant_stable(bad_dt), "MaxwellYee2D failed to flag unstable Courant dt");
        bool caught_cfl = false;
        try {
            cav.step(bad_dt);
        } catch (const std::invalid_argument&) {
            caught_cfl = true;
        }
        require(caught_cfl, "MaxwellYee2D::step did not throw on Courant violation");

        const double dt = 0.5 * cav.max_stable_dt();
        const auto res = cav.evolve(dt, 800);
        const double rel_shadow = res.max_shadow_energy_drift / res.initial_shadow_energy;
        const double rel_phys = res.max_energy_drift / res.initial_energy;

        // Verify PEC cavity walls remain identically zero
        for (size_t i = 0; i < cav.ez_nx(); ++i) {
            require(cav.ez(i, 0) == 0.0 && cav.ez(i, cav.ez_ny() - 1) == 0.0, "PEC y-wall violated");
        }
        for (size_t j = 0; j < cav.ez_ny(); ++j) {
            require(cav.ez(0, j) == 0.0 && cav.ez(cav.ez_nx() - 1, j) == 0.0, "PEC x-wall violated");
        }

        const double kx = std::numbers::pi / pec_cfg.lx;
        const double ky = std::numbers::pi / pec_cfg.ly;
        const double omega_num = MaxwellYee2D::discrete_yee_omega(kx, ky, cav.dx(), cav.dy(), dt, cav.wave_speed());
        const double omega_exact = MaxwellYee2D::continuum_omega(kx, ky, cav.wave_speed());
        const double rel_freq_err = std::abs(omega_num - omega_exact) / omega_exact;
        const double cos_wt = std::cos(omega_num * res.final_time);

        double max_mode_err = 0.0;
        for (size_t j = 0; j < cav.ez_ny(); ++j) {
            const double y = static_cast<double>(j) * cav.dy();
            for (size_t i = 0; i < cav.ez_nx(); ++i) {
                const double x = static_cast<double>(i) * cav.dx();
                const double expected = std::sin(kx * x) * std::sin(ky * y) * cos_wt;
                max_mode_err = std::max(max_mode_err, std::abs(cav.ez(i, j) - expected));
            }
        }

        std::cout << "[Applicate C++23] 2D Maxwell Yee-FDTD PEC Cavity TM11 (800 steps, S="
                  << res.courant_number << "): U0=" << res.initial_energy
                  << " rel_U_drift=" << rel_phys << " rel_shadow_drift=" << rel_shadow
                  << " omega_num=" << omega_num << " omega_exact=" << omega_exact
                  << " rel_freq_err=" << rel_freq_err << " max_mode_err=" << max_mode_err << "\n";

        require(res.courant_number > 0.0 && res.courant_number < 1.0, "Maxwell Courant number out of bounds");
        require(rel_shadow < 1e-13, "Maxwell PEC shadow electromagnetic energy drift exceeded 1e-13");
        require(rel_phys < 5e-3, "Maxwell PEC physical electromagnetic energy drift exceeded 5e-3");
        require(max_mode_err < 1e-12, "Maxwell PEC TM11 standing mode error exceeded 1e-12");
        require(rel_freq_err < 5e-3, "Maxwell PEC TM11 continuum resonance error exceeded 5e-3");

        // Periodic Gaussian pulse electromagnetic energy conservation
        Maxwell2DConfig per_cfg{
            .nx = 48,
            .ny = 48,
            .lx = 2.0,
            .ly = 2.0,
            .epsilon = 1.5,
            .mu = 0.8,
            .bc = MaxwellBC2D::Periodic,
        };
        MaxwellYee2D per(per_cfg);
        per.init_gaussian_ez(1.0, 1.0, 0.2, 1.0);
        const auto pres = per.evolve(0.45 * per.max_stable_dt(), 400);
        const double per_rel_shadow = pres.max_shadow_energy_drift / pres.initial_shadow_energy;
        std::cout << "[Applicate C++23] 2D Maxwell Yee-FDTD Periodic Pulse (400 steps): rel_shadow_drift="
                  << per_rel_shadow << "\n";
        require(per_rel_shadow < 1e-13, "Maxwell Periodic shadow electromagnetic energy drift exceeded 1e-13");
    }

    // 9. Test 2D Heat/Diffusion O(dx^2) Manufactured-Solution Convergence (N=16,32,64) & Gray-Scott RD
    {
        using namespace cartesian::applicate;
        constexpr double D = 0.05;
        constexpr double T_target = 0.25;
        constexpr size_t grids[3] = {16, 32, 64};
        double l2_errs[3]{};

        for (int g = 0; g < 3; ++g) {
            const size_t N = grids[g];
            Heat2DSolver heat(Heat2DConfig{.nx = N, .ny = N, .lx = 1.0, .ly = 1.0, .diffusivity = D});
            heat.init_fourier_mode(1, 1);

            if (g == 0) {
                bool caught_stab = false;
                try {
                    heat.step(1.1 * heat.max_stable_dt());
                } catch (const std::invalid_argument&) {
                    caught_stab = true;
                }
                require(caught_stab, "Heat2DSolver::step did not reject unstable timestep");
            }

            // Constant diffusive Courant number r = D*dt/dx^2 = 0.05 -> both spatial & temporal error scale as O(dx^2)
            const double dt_des = 0.05 * heat.dx() * heat.dx() / D;
            const uint64_t steps = static_cast<uint64_t>(std::llround(T_target / dt_des));
            const double dt = T_target / static_cast<double>(steps);
            heat.evolve(dt, steps);
            const auto [l2, linf] = heat.fourier_mode_error(1, 1);
            (void)linf;
            l2_errs[g] = l2;
        }

        const double p16_32 = std::log2(l2_errs[0] / l2_errs[1]);
        const double p32_64 = std::log2(l2_errs[1] / l2_errs[2]);
        std::cout << "[Applicate C++23] 2D Heat Manufactured Solution O(dx^2): "
                  << "L2(16)=" << l2_errs[0] << " L2(32)=" << l2_errs[1]
                  << " L2(64)=" << l2_errs[2] << " p16->32=" << p16_32
                  << " p32->64=" << p32_64 << "\n";
        require(p16_32 > 1.95 && p16_32 < 2.05, "2D Heat convergence order (16->32) deviated from 2.0");
        require(p32_64 > 1.95 && p32_64 < 2.05, "2D Heat convergence order (32->64) deviated from 2.0");

        // Gray-Scott 2D Reaction-Diffusion pattern formation
        GrayScott2DSolver gs(GrayScott2DConfig{.nx = 64, .ny = 64, .dx = 1.0, .du = 0.16, .dv = 0.08, .feed = 0.035, .kill = 0.060});
        gs.seed_central_square(5);
        const auto gs_res = gs.evolve(1.0, 1500);
        std::cout << "[Applicate C++23] 2D Gray-Scott RD (64x64, 1500 steps): U=["
                  << gs_res.u_min << ", " << gs_res.u_max << "] V=["
                  << gs_res.v_min << ", " << gs_res.v_max << "] v_std=" << gs_res.v_std << "\n";
        require(gs_res.u_min >= 0.0 && gs_res.u_max <= 1.0001, "Gray-Scott U escaped [0, 1]");
        require(gs_res.v_min >= 0.0 && gs_res.v_max <= 1.0001, "Gray-Scott V escaped [0, 1]");
        require(gs_res.v_std > 0.02, "Gray-Scott failed to sustain spatial pattern variance");
    }

    // 10. Test 2D Incompressible Navier-Stokes (Vorticity-Streamfunction): Taylor-Green O(dx^2) & Enstrophy Decay
    {
        using namespace cartesian::applicate;
        constexpr double nu = 0.05;
        constexpr double T_target = 1.0;
        constexpr size_t grids[3] = {16, 32, 64};
        double l2_errs[3]{};
        double enstrophy_rel_errs[3]{};

        for (int g = 0; g < 3; ++g) {
            const size_t N = grids[g];
            NavierStokes2DSolver ns(NavierStokes2DConfig{.n = N, .viscosity = nu});
            ns.init_taylor_green();

            // Small fixed dt = 0.01 (100 RK4 steps) -> O(dt^4) ~ 1e-10 isolates pure O(dx^2) spatial error
            const auto res = ns.evolve_rk4(0.01, 100);
            const auto [l2, linf] = ns.taylor_green_error();
            (void)linf;
            const double z_exact = ns.exact_taylor_green_enstrophy(T_target);
            const double z_rel = std::abs(res.final_enstrophy - z_exact) / z_exact;

            l2_errs[g] = l2;
            enstrophy_rel_errs[g] = z_rel;
            require(res.max_divergence < 1e-13, "Navier-Stokes velocity field must be discrete divergence-free");
            require(std::abs(res.mean_vorticity) < 1e-13, "Navier-Stokes periodic mean vorticity must remain 0");
        }

        const double p16_32 = std::log2(l2_errs[0] / l2_errs[1]);
        const double p32_64 = std::log2(l2_errs[1] / l2_errs[2]);
        std::cout << "[Applicate C++23] 2D Navier-Stokes Taylor-Green O(dx^2) (T=1, nu=0.05): "
                  << "L2(16)=" << l2_errs[0] << " L2(32)=" << l2_errs[1] << " L2(64)=" << l2_errs[2]
                  << " p16->32=" << p16_32 << " p32->64=" << p32_64
                  << " Z_rel(64)=" << enstrophy_rel_errs[2] << "\n";
        require(p16_32 > 1.95 && p16_32 < 2.05, "Navier-Stokes Taylor-Green order (16->32) deviated from 2.0");
        require(p32_64 > 1.95 && p32_64 < 2.05, "Navier-Stokes Taylor-Green order (32->64) deviated from 2.0");
        require(enstrophy_rel_errs[2] < 5e-4, "Taylor-Green enstrophy decay relative error @ 64^2 exceeded 5e-4");

        // The Taylor-Green advection term vanishes identically, so the orders above verify diffusion only, and
        // the discrete divergence is zero by construction. Active advection is tested in test_pde.
        // Vortex pair: sanity bounds for a viscous run with (u . grad) omega != 0.
        NavierStokes2DSolver vp(NavierStokes2DConfig{.n = 32, .viscosity = 0.02});
        vp.init_vortex_pair();
        const auto vpres = vp.evolve_rk4(0.01, 50);
        require(vpres.max_divergence < 1e-13, "Vortex-pair velocity divergence exceeded 1e-13");
        require(std::abs(vpres.mean_vorticity) < 1e-13, "Vortex-pair mean vorticity drift exceeded 1e-13");
        require(vpres.final_enstrophy < vpres.initial_enstrophy && vpres.final_enstrophy > 0.0,
                "Viscous vortex-pair enstrophy must decrease");
    }

    return 0;
}


