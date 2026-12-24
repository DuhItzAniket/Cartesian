#include "cartesian/spissitude.hpp"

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

} // extern "C"
