use cartesian_bridge::*;

fn request(job: u32, space: u32, variable: u32, equation: &str) -> Vec<u8> {
    let words = [job, space, 0, 0, variable, 0, 0, 0];
    let mut out: Vec<u8> = words.iter().flat_map(|w| w.to_le_bytes()).collect();
    out.resize(64, 0);
    out.extend(equation.bytes());
    out
}

#[test]
fn requests_name_the_equation_the_picture_and_the_variable() {
    let of = |equation, coordinates| algebra::AlgebraRequest {
        equation,
        coordinates,
    };
    assert_eq!(
        unpack(&request(10, 0, 0, "y = x + x")),
        Some(Job::Simplify(of("y = x + x", Coordinates::Plane)))
    );
    assert_eq!(
        unpack(&request(11, 1, 1, "z = x*y")),
        Some(Job::Derivative(of("z = x*y", Coordinates::Space), 1))
    );
}

/// Until there is a result, the page gets a reason.
#[test]
fn what_is_missing_is_said() {
    for (job, words) in [(10, "cannot simplify"), (11, "cannot compute derivatives")] {
        let bytes = answer(&request(job, 0, 0, "y = x + x"));
        assert_eq!(bytes[..4], LAYOUT.to_le_bytes());
        assert_eq!(bytes[4..8], (ErrorKind::Internal as u32).to_le_bytes());
        assert!(std::str::from_utf8(&bytes[8..]).unwrap().contains(words));
    }
    assert!(read("y = x").unwrap().to_json().contains("\"slopes\":[]"));
}
