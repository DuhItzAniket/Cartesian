#![cfg(feature = "simulation")]

/// The build of the application carries the simulation engine as well, on this system.
#[test]
fn the_simulation_engine_runs() {
    let error = cartesian_shapes::simulation_check::largest_error();
    assert!(error < 1e-8, "{error:e}");
}
