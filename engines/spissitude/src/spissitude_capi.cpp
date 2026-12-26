#include "cartesian/spissitude_capi.hpp"

#include "cartesian/spissitude.hpp"
#include "cartesian/tape_geometry.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <exception>

extern "C" {

CartesianVec4 cartesian_spissitude_rotate_so4(CartesianVec4 v, double angle_xy, double angle_xw, double angle_zw) {
    return cartesian::spissitude::rotate_so4(v, angle_xy, angle_xw, angle_zw);
}

CartesianVec4 cartesian_spissitude_lorentz_boost_x(CartesianVec4 spacetime_ct_xyz, double beta) {
    return cartesian::spissitude::lorentz_boost_x(spacetime_ct_xyz, beta);
}

double cartesian_spissitude_minkowski_interval_sq(CartesianVec4 spacetime_ct_xyz) {
    return cartesian::spissitude::minkowski_interval_sq(spacetime_ct_xyz);
}

int cartesian_spissitude_christoffel_tape(
    const CartesianTapeView* components,
    const double* x,
    double* out_gamma) {
    using namespace cartesian::spissitude;
    if (components == nullptr || x == nullptr || out_gamma == nullptr) {
        return 1;
    }
    try {
        std::array<CartesianTapeView, 10> tapes{};
        std::copy_n(components, tapes.size(), tapes.begin());
        const Christoffel4 gamma = christoffel(TapeMetric(tapes), Vector4<double>{x[0], x[1], x[2], x[3]});
        int status = 0;
        for (size_t m = 0; m < 4; ++m) {
            for (size_t a = 0; a < 4; ++a) {
                for (size_t b = 0; b < 4; ++b) {
                    out_gamma[16 * m + 4 * a + b] = gamma[m][a][b];
                    if (!std::isfinite(gamma[m][a][b])) {
                        status = 2;
                    }
                }
            }
        }
        return status;
    } catch (const std::exception&) {
        return 1;
    }
}

} // extern "C"
