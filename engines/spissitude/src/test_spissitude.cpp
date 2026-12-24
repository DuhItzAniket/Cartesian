#include "cartesian/chaos.hpp"
#include "cartesian/gr_geodesic.hpp"
#include "cartesian/spissitude.hpp"

#include <cmath>
#include <cstdlib>
#include <iostream>
#include <numbers>

namespace {
void require(bool condition, const char* message) {
    if (!condition) {
        std::cerr << "[Spissitude TEST FAILED] " << message << "\n";
        std::exit(1);
    }
}
} // namespace

int main() {
    using namespace cartesian::spissitude;

    // 1. Verify SO(4) Euclidean norm invariance & Lorentz boost Minkowski interval invariance
    {
        const CartesianVec4 v{1.5, -2.25, 0.75, 3.0};
        const double euclid_sq_0 = v.x * v.x + v.y * v.y + v.z * v.z + v.w * v.w;
        const CartesianVec4 vr = rotate_so4(v, 0.7, -1.1, 2.3);
        const double euclid_sq_1 = vr.x * vr.x + vr.y * vr.y + vr.z * vr.z + vr.w * vr.w;
        require(std::abs(euclid_sq_1 - euclid_sq_0) < 1e-12, "SO(4) Euclidean norm drift exceeded 1e-12");

        const double ds2_0 = minkowski_interval_sq(v);
        const CartesianVec4 vb = lorentz_boost_x(v, 0.8);
        const double ds2_1 = minkowski_interval_sq(vb);
        require(std::abs(ds2_1 - ds2_0) < 1e-12, "Lorentz boost Minkowski interval drift exceeded 1e-12");
        std::cout << "[Spissitude C++23] SO(4) & Lorentz Boost Invariance OK (|d(ds^2)|="
                  << std::abs(ds2_1 - ds2_0) << ")\n";
    }

    const SchwarzschildMetric bh{.mass = 1.0}; // r_s = 2M = 2, r_ph = 3, r_isco = 6

    // 2. Exact Circular Timelike Orbit at r0 = 10M (stable, above ISCO = 6M)
    {
        const GeodesicState s0 = make_circular_timelike(bh, 10.0);
        const auto res = integrate_geodesic_rk4(bh, s0, GeodesicKind::Timelike, 0.05, 4000);
        const double r_drift = std::max(std::abs(res.min_r - 10.0), std::abs(res.max_r - 10.0));
        std::cout << "[Spissitude C++23] Circular Timelike Orbit (r=10M, 4000 RK4 steps): dphi="
                  << res.total_dphi << " max_r_drift=" << r_drift
                  << " norm_drift=" << res.max_norm_drift
                  << " E_drift=" << res.max_energy_drift
                  << " L_drift=" << res.max_angular_momentum_drift << "\n";
        require(!res.captured_by_horizon, "Circular orbit unexpectedly captured");
        require(res.total_dphi > 2.0 * std::numbers::pi, "Circular orbit did not complete full revolution");
        require(r_drift < 1e-10, "Circular orbit radius drift exceeded 1e-10");
        require(res.max_norm_drift < 1e-11, "Circular orbit 4-velocity norm drift exceeded 1e-11");
        require(res.max_energy_drift < 1e-11, "Circular orbit Killing energy drift exceeded 1e-11");
        require(res.max_angular_momentum_drift < 1e-11, "Circular orbit Killing L drift exceeded 1e-11");
    }

    // 3. Relativistic Perihelion Precession (Weak-Field + Strong-Field Timelike Orbits)
    {
        // Weak-field orbit: r_p = 200M, r_a = 300M -> matches Einstein's 6*pi*M / (a(1-e^2)) within ~2%
        const auto weak = measure_perihelion_precession(bh, 200.0, 300.0, 0.5, 100000);
        const double rel_err = std::abs(weak.measured_precession_rad - weak.einstein_approx_rad) /
                               weak.einstein_approx_rad;
        std::cout << "[Spissitude C++23] Weak-Field Perihelion Precession (r_p=200M, r_a=300M): "
                  << "measured=" << weak.measured_precession_rad
                  << " rad, Einstein=" << weak.einstein_approx_rad
                  << " rad, rel_diff=" << rel_err
                  << ", norm_drift=" << weak.max_norm_drift
                  << ", E_drift=" << weak.max_energy_drift
                  << ", L_drift=" << weak.max_angular_momentum_drift << "\n";
        require(weak.completed_orbit, "Weak-field eccentric orbit did not complete radial period");
        require(weak.measured_precession_rad > 0.0, "Perihelion precession must be prograde (> 0)");
        require(rel_err < 0.025, "Weak-field perihelion precession deviated > 2.5% from Einstein formula");
        require(std::abs(weak.measured_aphelion_r - 300.0) < 1e-3, "Aphelion radius mismatch");
        require(std::abs(weak.measured_return_perihelion_r - 200.0) < 1e-3, "Return perihelion radius mismatch");
        require(weak.max_norm_drift < 1e-10, "Weak-field orbit 4-velocity norm drift exceeded 1e-10");
        require(weak.max_energy_drift < 1e-10, "Weak-field orbit Killing E drift exceeded 1e-10");
        require(weak.max_angular_momentum_drift < 1e-10, "Weak-field orbit Killing L drift exceeded 1e-10");

        // Strong-field orbit: r_p = 14M, r_a = 28M -> large relativistic precession!
        const auto strong = measure_perihelion_precession(bh, 14.0, 28.0, 0.02, 50000);
        std::cout << "[Spissitude C++23] Strong-Field Perihelion Precession (r_p=14M, r_a=28M): "
                  << "measured=" << strong.measured_precession_rad
                  << " rad (weak approx=" << strong.einstein_approx_rad
                  << " rad), norm_drift=" << strong.max_norm_drift << "\n";
        require(strong.completed_orbit, "Strong-field eccentric orbit did not complete radial period");
        require(strong.measured_precession_rad > strong.einstein_approx_rad,
                "Strong-field precession should exceed weak-field approximation");
        require(strong.max_norm_drift < 1e-10, "Strong-field orbit 4-velocity norm drift exceeded 1e-10");
        require(strong.max_energy_drift < 1e-10, "Strong-field orbit Killing E drift exceeded 1e-10");
        require(strong.max_angular_momentum_drift < 1e-10, "Strong-field orbit Killing L drift exceeded 1e-10");
    }

    // 4. Null Geodesic on the Schwarzschild Photon Sphere (r = 1.5 r_s = 3M)
    {
        const GeodesicState ph0 = make_photon_sphere_null(bh, 1.0);
        const GeodesicInvariants inv0 = compute_invariants(bh, ph0);
        require(std::abs(ph0.r - 1.5 * bh.r_s()) < 1e-14, "Photon sphere radius mismatch");
        require(std::abs(inv0.norm) < 1e-14, "Photon sphere initial null norm != 0");
        require(std::abs(inv0.angular_momentum / inv0.energy - bh.critical_impact_parameter()) < 1e-13,
                "Photon sphere L/E != b_crit");

        const auto res = integrate_geodesic_rk4(bh, ph0, GeodesicKind::Null, 0.005, 1000);
        const double r_drift = std::max(std::abs(res.min_r - 1.5 * bh.r_s()), std::abs(res.max_r - 1.5 * bh.r_s()));
        std::cout << "[Spissitude C++23] Photon Sphere Null Orbit (r=1.5 r_s=3M): dphi="
                  << res.total_dphi << " max_r_drift=" << r_drift
                  << " null_norm_drift=" << res.max_norm_drift
                  << " E_drift=" << res.max_energy_drift
                  << " L_drift=" << res.max_angular_momentum_drift << "\n";
        require(!res.captured_by_horizon, "Photon sphere orbit unexpectedly captured");
        require(res.total_dphi > 2.5, "Photon sphere orbit did not advance significantly");
        require(r_drift < 1e-10, "Photon sphere radius drift exceeded 1e-10");
        require(res.max_norm_drift < 1e-11, "Photon sphere null norm drift exceeded 1e-11");
        require(res.max_energy_drift < 1e-11, "Photon sphere Killing E drift exceeded 1e-11");
        require(res.max_angular_momentum_drift < 1e-11, "Photon sphere Killing L drift exceeded 1e-11");
    }

    // 5. Gravitational Light Bending (Null Scattering) vs Einstein 4M/b & 2nd-Order PN
    {
        const double r_start = 4000.0;
        const double b = 80.0; // b >> b_crit ~ 5.196M
        const auto bend = measure_light_deflection(bh, r_start, b, 0.1, 200000);
        const double rel_err_einstein =
            std::abs(bend.measured_deflection_rad - bend.einstein_approx_rad) / bend.einstein_approx_rad;
        const double rel_err_pn =
            std::abs(bend.measured_deflection_rad - bend.post_newtonian_rad) / bend.post_newtonian_rad;
        std::cout << "[Spissitude C++23] Gravitational Light Bending (b=80M): measured="
                  << bend.measured_deflection_rad << " rad, Einstein(4M/b)="
                  << bend.einstein_approx_rad << " rad, 2PN="
                  << bend.post_newtonian_rad << " rad, rel_pn_err=" << rel_err_pn
                  << ", r_min=" << bend.closest_approach_r
                  << ", null_norm_drift=" << bend.max_norm_drift
                  << ", E_drift=" << bend.max_energy_drift
                  << ", L_drift=" << bend.max_angular_momentum_drift << "\n";
        require(bend.escaped_to_r_start && !bend.captured_by_horizon, "Scattering photon failed to escape");
        require(bend.closest_approach_r < b && bend.closest_approach_r > bh.photon_sphere_radius(),
                "Closest approach out of physical bounds");
        require(rel_err_einstein < 0.05, "Light bending deviated > 5% from Einstein 4M/b");
        require(rel_err_pn < 0.005, "Light bending deviated > 0.5% from 2PN formula");
        require(bend.max_norm_drift < 1e-10, "Scattering null norm drift exceeded 1e-10");
        require(bend.max_energy_drift < 1e-10, "Scattering Killing E drift exceeded 1e-10");
        require(bend.max_angular_momentum_drift / b < 1e-11, "Scattering relative Killing L drift exceeded 1e-11");
    }

    // 6. Photon Capture vs Escape across the Critical Impact Parameter b_crit = 3*sqrt(3)*M
    {
        const double b_crit = bh.critical_impact_parameter();
        const auto plunge = measure_light_deflection(bh, 40.0, 0.95 * b_crit, 0.02, 20000);
        const auto escape = measure_light_deflection(bh, 40.0, 1.05 * b_crit, 0.02, 20000);
        std::cout << "[Spissitude C++23] Photon Sphere Capture Boundary (b_crit=" << b_crit
                  << "): b=0.95*b_crit captured=" << plunge.captured_by_horizon
                  << ", b=1.05*b_crit escaped=" << escape.escaped_to_r_start
                  << " (strong deflection=" << escape.measured_deflection_rad << " rad)\n";
        require(plunge.captured_by_horizon && !plunge.escaped_to_r_start, "Sub-critical photon failed to plunge");
        require(escape.escaped_to_r_start && !escape.captured_by_horizon, "Super-critical photon failed to escape");
        require(escape.closest_approach_r > bh.photon_sphere_radius(), "Escaping photon dipped inside photon sphere");
        require(escape.measured_deflection_rad > 2.0, "Strong-lensing deflection smaller than expected");
        require(escape.max_norm_drift < 1e-8, "Strong-lensing null norm drift exceeded 1e-8");
    }

    // 7. Coupled Chaotic Dynamics: Hénon-Heiles Symplectic Tangent-Map & Benettin MLE
    {
        // Regular quasi-periodic KAM orbit at E = 1/12 (MLE -> 0 as O(log(T)/T))
        const auto s_reg = make_henon_heiles_state(1.0 / 12.0, 0.1, 0.0);
        const auto reg = estimate_henon_heiles_lyapunov(s_reg, 0.01, 100000, 100);

        // Chaotic orbit at critical energy E = 1/6 (strongly positive MLE > 0.02)
        const auto s_ch = make_henon_heiles_state(1.0 / 6.0, -0.1, 0.1);
        const auto ch = estimate_henon_heiles_lyapunov(s_ch, 0.01, 100000, 100);

        std::cout << "[Spissitude C++23] Hénon-Heiles Regular (E=1/12, T=" << reg.total_time
                  << "): MLE=" << reg.max_lyapunov_exponent
                  << " max_E_drift=" << reg.max_energy_drift
                  << " poincare=" << reg.poincare_crossings << "\n";
        std::cout << "[Spissitude C++23] Hénon-Heiles Chaotic (E=1/6, T=" << ch.total_time
                  << "): MLE=" << ch.max_lyapunov_exponent
                  << " max_E_drift=" << ch.max_energy_drift
                  << " poincare=" << ch.poincare_crossings << "\n";

        require(reg.max_energy_drift < 1e-9, "Hénon-Heiles regular symplectic energy drift exceeded 1e-9");
        require(ch.max_energy_drift < 1e-9, "Hénon-Heiles chaotic symplectic energy drift exceeded 1e-9");
        require(reg.max_lyapunov_exponent < 0.01, "Regular E=1/12 orbit MLE should approach 0 (< 0.01)");
        require(ch.max_lyapunov_exponent > 0.02, "Chaotic E=1/6 orbit MLE should be strictly positive (> 0.02)");
        require(reg.poincare_crossings > 50 && ch.poincare_crossings > 50,
                "Expected > 50 Poincaré surface-of-section crossings");
    }

    return 0;
}
