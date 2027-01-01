use cartesian_shapes::laws::boyle;

/// The build of the application carries the engine for laws with its statistics, on this system.
#[test]
fn the_engine_for_laws_finds_the_law_of_boyle() {
    let (structure, formula) = boyle(25).unwrap();
    assert_eq!(structure, "C*x^-1");
    let constant: f64 = formula.strip_suffix("/x").unwrap().parse().unwrap();
    assert!((constant - 1407.0).abs() < 2.0, "{formula}");
}

/// The reason crosses the C interface as text.
#[test]
fn too_few_pairs_are_refused() {
    assert_eq!(boyle(4).unwrap_err(), "at least 5 points are needed");
}
