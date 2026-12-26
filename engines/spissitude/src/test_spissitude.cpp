#include "cartesian/chaos.hpp"
#include "cartesian/gr_geodesic.hpp"
#include "cartesian/kerr_geodesic.hpp"
#include "cartesian/polytope4d.hpp"
#include "cartesian/schwarzschild_exact.hpp"
#include "cartesian/spissitude.hpp"
#include "test_require.hpp"

#include <cmath>
#include <iostream>
#include <numbers>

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
                  << " rad, 1PN formula=" << weak.einstein_approx_rad
                  << " rad, gap_vs_1pn=" << rel_err
                  << ", norm_drift=" << weak.max_norm_drift
                  << ", E_drift=" << weak.max_energy_drift
                  << ", L_drift=" << weak.max_angular_momentum_drift << "\n";
        require(weak.completed_orbit, "Weak-field eccentric orbit did not complete radial period");
        require(weak.measured_precession_rad > 0.0, "Perihelion precession must be prograde (> 0)");
        require(rel_err < 0.025, "Weak-field perihelion precession deviated > 2.5% from Einstein formula");
        require(std::abs(weak.measured_precession_rad / exact_perihelion_precession(bh, 200.0, 300.0) - 1.0) < 1e-9,
                "Weak-field perihelion precession deviated > 1e-9 from the exact integral");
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
        require(std::abs(strong.measured_precession_rad / exact_perihelion_precession(bh, 14.0, 28.0) - 1.0) < 1e-9,
                "Strong-field perihelion precession deviated > 1e-9 from the exact integral");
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
        // Regular quasi-periodic KAM orbit at E = 1/12 (exponent 0; the finite-time value is an
        // oscillating residual, see lyapunov_convergence and test_spissitude_gr.cpp)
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
        require(std::abs(reg.max_lyapunov_exponent) < 0.01, "Regular E=1/12 orbit MLE should approach 0 (< 0.01)");
        require(ch.max_lyapunov_exponent > 0.02, "Chaotic E=1/6 orbit MLE should be strictly positive (> 0.02)");
        require(reg.poincare_crossings > 50 && ch.poincare_crossings > 50,
                "Expected > 50 Poincaré surface-of-section crossings");
    }

    // 8. Equatorial Kerr Rotating Black Hole Geodesics: Exact Radii, Frame Dragging & Lense-Thirring Shift
    {
        // (a) Exact Schwarzschild reduction as a -> 0
        const KerrMetric schw{.mass = 1.0, .spin = 0.0};
        const double b_crit_schw = 3.0 * std::sqrt(3.0);
        require(std::abs(schw.event_horizon_radius() - 2.0) < 1e-14, "Kerr(a=0) r_+ != 2M");
        require(std::abs(schw.prograde_photon_radius() - 3.0) < 1e-14, "Kerr(a=0) r_ph^+ != 3M");
        require(std::abs(schw.retrograde_photon_radius() - 3.0) < 1e-14, "Kerr(a=0) r_ph^- != 3M");
        require(std::abs(schw.isco_radius(true) - 6.0) < 1e-13, "Kerr(a=0) r_ISCO^+ != 6M");
        require(std::abs(schw.isco_radius(false) - 6.0) < 1e-13, "Kerr(a=0) r_ISCO^- != 6M");
        require(std::abs(schw.prograde_critical_impact_parameter() - b_crit_schw) < 1e-13,
                "Kerr(a=0) b_crit^+ != 3*sqrt(3)*M");
        require(std::abs(schw.retrograde_critical_impact_parameter() + b_crit_schw) < 1e-13,
                "Kerr(a=0) b_crit^- != -3*sqrt(3)*M");

        // (b) Near-extremal Thorne limit a = 0.998M
        const KerrMetric ext{.mass = 1.0, .spin = 0.998};
        const double ext_rp = ext.prograde_photon_radius();
        const double ext_rm = ext.retrograde_photon_radius();
        const double ext_isco_p = ext.isco_radius(true);
        const double ext_isco_m = ext.isco_radius(false);
        std::cout << "[Spissitude C++23] Kerr Extremal (a=0.998M): r_+=" << ext.event_horizon_radius()
                  << " r_ph^+=" << ext_rp << " r_ph^-=" << ext_rm
                  << " r_ISCO^+=" << ext_isco_p << " r_ISCO^-=" << ext_isco_m << "\n";
        require(ext_rp > 1.06 && ext_rp < 1.09, "Kerr(a=0.998M) r_ph^+ out of expected ~1.074M range");
        require(ext_rm > 3.99 && ext_rm < 4.00, "Kerr(a=0.998M) r_ph^- out of expected ~3.998M range");
        require(ext_isco_p > 1.20 && ext_isco_p < 1.26, "Kerr(a=0.998M) prograde ISCO out of expected ~1.237M");
        require(ext_isco_m > 8.98 && ext_isco_m < 9.00, "Kerr(a=0.998M) retrograde ISCO out of expected ~8.994M");

        // (c) Frame-dragging capture asymmetry at a = 0.9M: prograde b=+4M escapes, retrograde b=-4M captured
        const KerrMetric kerr{.mass = 1.0, .spin = 0.9};
        const double bp_crit = kerr.prograde_critical_impact_parameter();
        const double bm_crit = kerr.retrograde_critical_impact_parameter();
        require(bp_crit < 4.0 && std::abs(bm_crit) > 4.0, "Expected |b_crit^+| < 4M < |b_crit^-| for a=0.9M");

        const auto pro_4 = trace_kerr_null_geodesic(kerr, 40.0, +4.0, 0.005, 50000);
        const auto ret_4 = trace_kerr_null_geodesic(kerr, 40.0, -4.0, 0.005, 50000);
        std::cout << "[Spissitude C++23] Kerr Frame-Dragging Asymmetry (a=0.9M, b_crit^+=+" << bp_crit
                  << ", b_crit^-=" << bm_crit << "): b=+4M escaped=" << pro_4.escaped_to_r_start
                  << " (dphi=" << pro_4.measured_deflection_rad << " rad, norm_drift="
                  << pro_4.max_null_norm_drift << "), b=-4M captured=" << ret_4.captured_by_horizon << "\n";
        require(pro_4.escaped_to_r_start && !pro_4.captured_by_horizon,
                "Prograde photon at b=+4M (a=0.9M) should escape");
        require(ret_4.captured_by_horizon && !ret_4.escaped_to_r_start,
                "Retrograde photon at b=-4M (a=0.9M) should be captured");
        require(pro_4.max_null_norm_drift < 1e-12, "Kerr prograde null 4-velocity norm drift exceeded 1e-12");

        // (d) Weak-field Lense-Thirring frame-dragging shift:
        //     Leading order: Delta_phi_LT = 4*a*M/b^2; 3PN: 4*a*M/b^2 + 10*pi*a*M^2/b^3.
        const double b_wf = 200.0;
        const auto pro_wf = trace_kerr_null_geodesic(kerr, 10000.0, +b_wf, 0.25, 200000);
        const auto ret_wf = trace_kerr_null_geodesic(kerr, 10000.0, -b_wf, 0.25, 200000);
        const double lt_measured = 0.5 * (ret_wf.measured_deflection_rad - pro_wf.measured_deflection_rad);
        const double lt_leading = (4.0 * kerr.spin * kerr.mass) / (b_wf * b_wf);
        const double lt_3pn = lt_leading + (10.0 * std::numbers::pi * kerr.spin * kerr.mass * kerr.mass) /
                                               (b_wf * b_wf * b_wf);
        const double lt_rel_err = std::abs(lt_measured - lt_leading) / lt_leading;
        const double lt_3pn_err = std::abs(lt_measured - lt_3pn) / lt_3pn;
        std::cout << "[Spissitude C++23] Kerr Lense-Thirring Shift (a=0.9M, b=200M): measured="
                  << lt_measured << " rad, leading(4aM/b^2)=" << lt_leading
                  << " rad (rel_err=" << lt_rel_err << "), 3PN=" << lt_3pn
                  << " rad (rel_3pn_err=" << lt_3pn_err << "), norm_drift_pro="
                  << pro_wf.max_null_norm_drift << ", norm_drift_ret=" << ret_wf.max_null_norm_drift << "\n";
        require(pro_wf.escaped_to_r_start && ret_wf.escaped_to_r_start, "Weak-field Kerr photons must escape");
        require(ret_wf.measured_deflection_rad > pro_wf.measured_deflection_rad,
                "Retrograde photon must bend more strongly than prograde photon");
        require(lt_rel_err < 0.05, "Lense-Thirring shift deviated > 5% from leading 4aM/b^2");
        require(lt_3pn_err < 0.01, "Lense-Thirring shift deviated > 1% from 3PN formula");
        require(pro_wf.max_null_norm_drift < 1e-12 && ret_wf.max_null_norm_drift < 1e-12,
                "Weak-field Kerr null 4-velocity norm drift exceeded 1e-12");
    }

    // 9. 4D Ana-Kata Polytope Slicer (Tesseract & 16-Cell) + 6-Plane SO(4) Norm Preservation
    {
        const Polytope4D tess = make_tesseract(1.0);
        require(tess.vertices.size() == 16 && tess.edges.size() == 32 &&
                    tess.faces.size() == 24 && tess.cells.size() == 8,
                "Tesseract combinatorial f-vector must be (16, 32, 24, 8)");
        require(tess.euler_characteristic_4d() == 0, "Tesseract 4D Euler characteristic must be 0");

        const Polytope4D cell16 = make_16cell(1.0);
        require(cell16.vertices.size() == 8 && cell16.edges.size() == 24 &&
                    cell16.faces.size() == 32 && cell16.cells.size() == 16,
                "16-Cell combinatorial f-vector must be (8, 24, 32, 16)");
        require(cell16.euler_characteristic_4d() == 0, "16-Cell 4D Euler characteristic must be 0");

        // Norm preservation of a single 6-plane rotation applied to each vertex. The
        // 10,000-composition gate is in test_spissitude_geometry.cpp.
        const SO4Angles rotor{.xy = 0.43, .xz = -0.29, .xw = 0.7853981633974483, .yz = 0.31, .yw = -0.52, .zw = 0.67};
        const Polytope4D tess_rot = rotate_polytope4d(tess, rotor);
        double max_norm_drift = 0.0;
        for (size_t i = 0; i < tess.vertices.size(); ++i) {
            max_norm_drift = std::max(
                max_norm_drift,
                std::abs(euclidean_norm_sq_4d(tess_rot.vertices[i]) - euclidean_norm_sq_4d(tess.vertices[i])));
        }
        require(max_norm_drift < 1e-14, "Single 6-plane rotation changed the squared 4-norm by more than 1e-14");

        // Unrotated Tesseract sliced at w=0 -> Cube [-1,1]^3 (V=8, E=12, F=6, chi=2, area=24, vol=8)
        const PolyhedronSlice3D s_cube = slice_hyperplane_w(tess, 0.0);
        require(s_cube.watertight && s_cube.euler_chi == 2, "Tesseract w=0 slice must be watertight chi=2");
        require(s_cube.vertices.size() == 8 && s_cube.num_edges == 12 && s_cube.faces.size() == 6,
                "Tesseract w=0 slice must be a cube (8,12,6)");
        require(std::abs(s_cube.surface_area - 24.0) < 1e-12 && std::abs(s_cube.volume - 8.0) < 1e-12,
                "Tesseract w=0 cube area/volume mismatch");

        // 45-deg XW-rotated Tesseract sliced at w=0 -> Prism 2*sqrt(2) x 2 x 2 (vol = 8*sqrt(2))
        const Polytope4D tess_xw45 = rotate_polytope4d(tess, SO4Angles{.xw = std::numbers::pi / 4.0});
        const PolyhedronSlice3D s_prism = slice_hyperplane_w(tess_xw45, 0.0);
        require(s_prism.watertight && s_prism.euler_chi == 2, "XW-45 Tesseract slice must be watertight chi=2");
        require(std::abs(s_prism.volume - 8.0 * std::sqrt(2.0)) < 1e-11, "XW-45 Tesseract prism volume mismatch");

        // Generic 6-plane rotated Tesseract sliced at w=0.25 -> non-degenerate convex 3-polyhedron chi=2
        const PolyhedronSlice3D s_gen = slice_hyperplane_w(tess_rot, 0.25);
        require(s_gen.watertight && s_gen.euler_chi == 2 && s_gen.volume > 1.0,
                "Generic 6-plane SO(4) Tesseract slice must be watertight with chi=2");

        // Unrotated 16-Cell sliced at w=0 -> Regular Octahedron (V=6, E=12, F=8, chi=2, area=4*sqrt(3), vol=4/3)
        const PolyhedronSlice3D s_oct0 = slice_hyperplane_w(cell16, 0.0);
        require(s_oct0.watertight && s_oct0.euler_chi == 2, "16-Cell w=0 slice must be watertight chi=2");
        require(s_oct0.vertices.size() == 6 && s_oct0.num_edges == 12 && s_oct0.faces.size() == 8,
                "16-Cell w=0 slice must be an octahedron (6,12,8)");
        require(std::abs(s_oct0.surface_area - 4.0 * std::sqrt(3.0)) < 1e-12 &&
                    std::abs(s_oct0.volume - 4.0 / 3.0) < 1e-12,
                "16-Cell w=0 octahedron area/volume mismatch");

        // Unrotated 16-Cell sliced at w=0.5 -> Scaled Octahedron (scale=0.5, area=sqrt(3), vol=1/6)
        const PolyhedronSlice3D s_oct5 = slice_hyperplane_w(cell16, 0.5);
        require(s_oct5.watertight && s_oct5.euler_chi == 2, "16-Cell w=0.5 slice must be watertight chi=2");
        require(std::abs(s_oct5.surface_area - std::sqrt(3.0)) < 1e-12 &&
                    std::abs(s_oct5.volume - 1.0 / 6.0) < 1e-12,
                "16-Cell w=0.5 octahedron area/volume mismatch");

        // 6-plane rotated 16-Cell sliced at w=0 -> convex 3-polyhedron chi=2
        const Polytope4D cell16_rot = rotate_polytope4d(cell16, rotor);
        const PolyhedronSlice3D s_c16_rot = slice_hyperplane_w(cell16_rot, 0.1);
        require(s_c16_rot.watertight && s_c16_rot.euler_chi == 2 && s_c16_rot.volume > 0.1,
                "Rotated 16-Cell slice must be watertight with chi=2");

        std::cout << "[Spissitude C++23] 4D Ana-Kata Polytope Slicer OK: single_rotation_norm_error=" << max_norm_drift
                  << " | Tesseract(rot,w=0.25): V=" << s_gen.vertices.size()
                  << " E=" << s_gen.num_edges << " F=" << s_gen.faces.size()
                  << " chi=" << s_gen.euler_chi << " vol=" << s_gen.volume
                  << " | 16-Cell(rot,w=0.1): V=" << s_c16_rot.vertices.size()
                  << " E=" << s_c16_rot.num_edges << " F=" << s_c16_rot.faces.size()
                  << " chi=" << s_c16_rot.euler_chi << " vol=" << s_c16_rot.volume << "\n";
    }

    // 10. Multi-Orbit Schwarzschild Perihelion Precession (a=100M & a=250M, e=0.2) & Shapiro Time-Delay
    {
        const SchwarzschildMetric bh{.mass = 1.0};
        // Moderate field: a = 100M, e = 0.2 -> r_p = 80M, r_a = 120M
        const auto multi100 = measure_multi_orbit_precession(bh, 80.0, 120.0, 4, 0.25, 400000);
        // Weak field: a = 250M, e = 0.2 -> r_p = 200M, r_a = 300M (matches 1PN Einstein < 2%)
        const auto multi250 = measure_multi_orbit_precession(bh, 200.0, 300.0, 4, 0.5, 600000);
        std::cout << "[Spissitude C++23] Multi-Orbit Perihelion Precession (4 orbits, e=0.2): "
                  << "a=100M mean=" << multi100.mean_precession_rad << " rad (1PN=" << multi100.einstein_1pn_rad
                  << ", gap=" << multi100.gap_vs_1pn << ", spread=" << multi100.max_orbit_spread_rad
                  << ") | a=250M mean=" << multi250.mean_precession_rad << " rad (1PN=" << multi250.einstein_1pn_rad
                  << ", gap=" << multi250.gap_vs_1pn << ", norm_drift=" << multi250.max_norm_drift << ")\n";
        require(multi100.orbits_completed == 4 && multi250.orbits_completed == 4,
                "Multi-orbit precession failed to complete 4 orbits");
        require(multi100.gap_vs_1pn < 0.06, "a=100M precession deviated unexpectedly from 1PN");
        require(multi250.gap_vs_1pn < 0.02, "a=250M weak-field precession deviated > 2% from Einstein 1PN");
        require(multi100.max_orbit_spread_rad < 1e-6 && multi250.max_orbit_spread_rad < 1e-6,
                "Multi-orbit precession spread across orbits too large");
        require(multi100.max_norm_drift < 1e-11 && multi250.max_norm_drift < 1e-11,
                "Multi-orbit 4-velocity norm drift exceeded 1e-11");

        // Shapiro gravitational time-delay across b in {25M, 50M, 100M} with R = 500M
        constexpr double R = 500.0;
        constexpr double bs[3] = {25.0, 50.0, 100.0};
        double prev_delay = 1e9;
        for (double b : bs) {
            const auto sh = measure_shapiro_time_delay(bh, R, b, 0.05, 100000);
            const double sh_2pn = sh.analytic_shapiro_1pn + (7.5 * std::numbers::pi * bh.mass * bh.mass) / b;
            const double rel_2pn = std::abs(sh.measured_excess_delay - sh_2pn) / sh_2pn;
            std::cout << "[Spissitude C++23] Shapiro Time-Delay (R=500M, b=" << b << "M): "
                      << "measured=" << sh.measured_excess_delay << "M, 1PN=" << sh.analytic_shapiro_1pn
                      << "M (gap_1pn=" << sh.gap_vs_1pn << ", gap_2pn=" << rel_2pn
                      << "), null_norm_drift=" << sh.max_null_norm_drift << "\n";
            require(sh.escaped, "Shapiro null ray failed to escape to r_end");
            require(sh.measured_excess_delay < prev_delay, "Shapiro delay must decrease monotonically with b");
            prev_delay = sh.measured_excess_delay;
            require(sh.gap_vs_1pn < 0.07 && rel_2pn < 0.02,
                    "Shapiro time delay deviated from 1PN/2PN post-Newtonian predictions");
            require(sh.max_null_norm_drift < 1e-11, "Shapiro null norm drift exceeded 1e-11");
        }
    }

    return 0;
}
