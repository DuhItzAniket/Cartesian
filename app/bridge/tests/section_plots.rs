//! Curves of sections: the plotter works in a plane of space.
use cartesian_bridge::{ErrorKind, Method, Plot, Request, Section, View, answer, plot, unpack};

const HALF: f64 = std::f64::consts::FRAC_1_SQRT_2;

fn ask(equation: &str, section: Option<Section>) -> Request<'_> {
    Request {
        equation,
        names: vec!["a"],
        values: vec![1.5],
        view: View {
            x_min: -2.0,
            x_max: 2.5,
            y_min: -2.25,
            y_max: 2.0,
        },
        depth: 8,
        method: Method::Interval,
        tiles: true,
        fingerprint: true,
        section,
    }
}

fn plane(origin: [f64; 3], u: [f64; 3], v: [f64; 3]) -> Option<Section> {
    Some(Section { origin, u, v })
}

#[test]
fn a_plane_along_two_axes_gives_the_plot_of_the_shorter_equation() {
    let equation = "x^4 + 2y^2 + z^3 - x y z = a";
    let flat = |text| plot(&ask(text, None)).unwrap();
    let cut = |section| plot(&ask(equation, section)).unwrap();
    let (x, y, z) = ([1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]);
    // Coordinates of the plane: x and y, then y and z, then x and z.
    let pairs = [
        (
            cut(plane([0.0, 0.0, 0.5], x, y)),
            flat("x^4 + 2y^2 + 0.5^3 - x y*0.5 = a"),
        ),
        (
            cut(plane([0.5, 0.0, 0.0], y, z)),
            flat("0.5^4 + 2x^2 + y^3 - 0.5*x y = a"),
        ),
        (
            cut(plane([0.0, 0.5, 0.0], x, z)),
            flat("x^4 + 2*0.5^2 + y^3 - x*0.5*y = a"),
        ),
    ];
    for (section, short) in pairs {
        assert!(section.marked.len() > 200);
        let cells = |p: &Plot| (p.marked.clone(), p.tiles.clone());
        assert_eq!(cells(&section), cells(&short));
    }
}

#[test]
fn a_slanted_section_encloses_the_true_curve() {
    // The unit sphere and the plane through (0.1, 0.2, 0.3) with the normal (1, 1, 0)/√2.
    let (origin, u, v) = ([0.1, 0.2, 0.3], [HALF, -HALF, 0.0], [0.0, 0.0, 1.0]);
    let request = ask("x^2 + y^2 + z^2 = 1", plane(origin, u, v));
    let p = plot(&request).unwrap();
    assert!(p.marked.len() > 100 && p.marked_share < 0.02);
    let n = f64::from(1 << p.depth);
    for k in 0..2000 {
        // A point of the section: from the centre of its circle at the angle t.
        let t = f64::from(k) * std::f64::consts::TAU / 2000.0;
        let distance = (origin[0] + origin[1]) * HALF;
        let radius = (1.0 - distance * distance).sqrt();
        let (cu, cv) = (-(origin[0] - origin[1]) * HALF, -origin[2]);
        let (s, r) = (cu + radius * t.cos(), cv + radius * t.sin());
        let view = request.view;
        let column = ((s - view.x_min) / (view.x_max - view.x_min) * n).floor();
        let row = ((r - view.y_min) / (view.y_max - view.y_min) * n).floor();
        assert!(p.marked.contains(&(column as u16, row as u16)), "{t}");
    }
}

#[test]
fn no_plane_and_no_equation_are_refused() {
    for (u, v) in [
        ([1.0, 0.0, 0.0], [2.0, 0.0, 0.0]),
        ([0.0; 3], [0.0, 1.0, 0.0]),
        ([f64::NAN, 0.0, 0.0], [0.0, 1.0, 0.0]),
        ([f64::MAX, 0.0, 0.0], [0.0, 1.0, 0.0]),
    ] {
        let e = plot(&ask("x + y + z = a", plane([0.0; 3], u, v))).unwrap_err();
        assert_eq!(e.kind, ErrorKind::View);
    }
    let e = plot(&ask(
        "x + y + z",
        plane([0.0; 3], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]),
    ));
    assert_eq!(e.unwrap_err().kind, ErrorKind::Expression);
}

#[test]
fn the_packed_form_holds_the_plane() {
    let mut bytes = Vec::new();
    for word in [8u32, 6, 4, 0, 0, 0, 0, 0] {
        bytes.extend(word.to_le_bytes());
    }
    let numbers = [
        -2.0f64, 2.0, -2.0, 2.0, 0.0, 0.0, 0.5, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0,
    ];
    for number in numbers {
        bytes.extend(number.to_le_bytes());
    }
    bytes.extend(b"x^2 + y^2 + z^2 = 1");
    assert!(unpack(&bytes).is_some());
    let answer_ = answer(&bytes);
    assert_eq!(answer_[4..8], [0; 4]);
    assert_eq!(answer_[8], 6);
    // Damaged requests end in an answer, never in a crash.
    for length in 0..bytes.len() {
        answer(&bytes[..length]);
    }
}
