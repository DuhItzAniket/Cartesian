use cartesian_bridge::space::*;
use cartesian_bridge::stored_shapes::{self, Shape};
use cartesian_bridge::*;
use cartesian_shapes::{Form, Grid};

fn request(equation: &str) -> SurfaceRequest<'_> {
    SurfaceRequest {
        equation,
        names: Vec::new(),
        values: Vec::new(),
        grid: Grid {
            low: [-1.3; 3],
            high: [1.3; 3],
            cells: [20; 3],
        },
        measure: false,
        memory_limit: DEFAULT_MEMORY,
    }
}

#[test]
fn stored_shapes_are_reproduced() {
    let entries = stored_shapes::parse(stored_shapes::STORED);
    assert!(entries.len() >= 30);
    for entry in &entries {
        let values = entry.compute().unwrap();
        assert!(entry.matches(&values), "{}\n{values}", entry.text);
    }
    let exact = |e: &&stored_shapes::Entry| !e.compute().unwrap().uses_library;
    let exact = entries.iter().filter(exact).count();
    assert!(exact >= 15 && entries.len() - exact >= 8);
}

/// The numbers of vertices and triangles of the second part must not hang on the last digit of a library:
/// moving the surface by far more than that changes none of them.
#[test]
fn counts_of_the_stored_shapes_are_stable() {
    for entry in stored_shapes::parse(stored_shapes::STORED) {
        let Shape::Surface(request) = &entry.shape else {
            continue;
        };
        if !surface(request).unwrap().uses_library_functions {
            continue;
        }
        let expected = entry.compute().unwrap();
        for shift in ["+ 1e-13", "- 1e-13"] {
            let equation = format!("{} {shift}", request.equation);
            let moved = SurfaceRequest {
                equation: &equation,
                ..request.clone()
            };
            let s = surface(&moved).unwrap();
            let counts = [s.facts.vertices as i64, s.facts.triangles as i64];
            assert_eq!(counts, expected.counts[..2], "{equation}");
            assert!(
                (s.facts.area - expected.sizes[0]).abs()
                    < stored_shapes::TOLERANCE * expected.sizes[0]
            );
        }
    }
}

/// z = f(x, y) by heights and F(x, y, z) = 0 by tetrahedra are two programs for one surface.
#[test]
fn both_ways_agree_on_a_height() {
    let mut height = request("z = sin(2x) cos(y)/2");
    height.grid.cells = [90; 3];
    let mut implicit = height.clone();
    implicit.equation = "z - sin(2x) cos(y)/2 = 0";
    let (a, b) = (surface(&height).unwrap(), surface(&implicit).unwrap());
    assert_eq!((a.form, b.form), (Form::Height, Form::Implicit));
    assert!((a.facts.area / b.facts.area - 1.0).abs() < 1e-3);
    assert_eq!(a.facts.euler_characteristic, 1);
    assert_eq!(b.facts.euler_characteristic, 1);
}

/// Every order of the two sides, and LaTeX, is recognised; everything else is a surface.
#[test]
fn heights_are_recognised() {
    let form = |text: &str| surface(&request(text)).unwrap().form;
    for text in ["z = x y", "x y = z", "z = 1", r"z = \frac{x}{2}"] {
        assert_eq!(form(text), Form::Height, "{text}");
    }
    for text in [
        "z = x y z",
        "z^2 = x",
        "x = y",
        "y = x^2",
        "z - x = 0",
        "2z = x",
    ] {
        assert_eq!(form(text), Form::Implicit, "{text}");
    }
    let vertices = surface(&request("y = x^2")).unwrap().vertices().unwrap();
    assert!(vertices.len() > 300);
    for v in vertices.chunks_exact(3) {
        // Vertices keep away from the nodes of the grid by 1e-4 of an edge.
        assert!((v[1] - v[0] * v[0]).abs() < 3e-5);
    }
}

#[test]
fn surfaces_are_never_called_enclosed_or_proved() {
    for equation in ["x^2 + y^2 + z^2 = 1", "z = 1/x", "z = sqrt(x)", "x^2 = -1"] {
        for measure in [false, true] {
            let s = surface(&SurfaceRequest {
                measure,
                ..request(equation)
            })
            .unwrap();
            let notes = s.notes().join(" ");
            assert!(
                notes.contains("can be missing") || notes.contains("holds no part of the surface"),
                "{notes}"
            );
            let lower = notes.to_lowercase();
            assert!(
                !["enclosed", "proved", "proof", "exact"]
                    .iter()
                    .any(|w| lower.contains(w))
            );
            assert!(measure || !s.is_measured());
        }
    }
    // Triangles over a hole between the points of the grid are not called measured.
    let edge = surface(&SurfaceRequest {
        measure: true,
        ..request("z = sqrt((x - 0.065)^2 + (y - 0.065)^2 - 0.003)")
    })
    .unwrap();
    assert_eq!(edge.facts.undefined_samples, 0);
    assert!(!edge.is_measured(), "{:?}", edge.notes());
    assert!(edge.notes().iter().any(|n| n.contains("has no value")));
}

/// A height that exists on a line or in a point only is drawn with triangles that stand beyond it. None or nearly
/// none of their points could be compared, and the word was Measured, once without any largest distance.
#[test]
fn triangles_beside_the_domain_are_not_called_measured() {
    for equation in [
        "z = ln(10^-12 - x^2 - y^2) + 30",
        "z = sqrt(-x^2)",
        "z = (x - y)^0.5 + (y - x)^0.5",
    ] {
        let s = surface(&SurfaceRequest {
            measure: true,
            grid: Grid {
                low: [-5.0; 3],
                high: [5.0; 3],
                cells: [20; 3],
            },
            ..request(equation)
        })
        .unwrap();
        let f = &s.facts;
        assert!(f.triangles > 0 && !s.is_measured(), "{equation}: {f:?}");
        assert!(2 * f.unresolved_points > f.test_points, "{equation}: {f:?}");
        let words = format!(
            "At {} test points on the triangles, the formula has no value",
            f.unresolved_points
        );
        assert!(
            s.notes().iter().any(|n| n.starts_with(&words)),
            "{:?}",
            s.notes()
        );
    }
    // Triangles at the edge of a real surface reach a little beyond it, and that is no fault.
    let cap = surface(&SurfaceRequest {
        measure: true,
        ..request("z = sqrt(1 - x^2 - y^2)")
    })
    .unwrap();
    assert!(cap.is_measured() && cap.facts.unresolved_points == 0);
}

/// Surfaces far larger than a cell of which the mesh shows nothing or only a part. The notes must not speak
/// of small parts only, and the search with intervals must find them.
#[test]
fn large_missed_parts_are_announced() {
    let ask = |equation| {
        let mut r = request(equation);
        r.grid = Grid {
            low: [-5.0; 3],
            high: [5.0; 3],
            cells: [72; 3],
        };
        r.measure = true;
        surface(&r).unwrap()
    };
    // Equation, whether triangles are found, and the least number of cells without triangles: the sphere of
    // radius 3 meets more than 4 pi 9 / cell^2 of them, the plane 72^2.
    for (equation, found, least) in [
        ("(x^2+y^2+z^2-9)^2 (x^2+y^2+z^2-1) = 0", true, 5800),
        ("(x^2+y^2+z^2-9)^2 = 0", false, 5800),
        ("(z-0.3)^2 = 0.0001", false, 5184),
        ("|x + y + z| = 0", false, 3000),
    ] {
        let s = ask(equation);
        assert_eq!(s.facts.triangles > 0, found, "{equation}");
        let missed = s.missed.unwrap();
        assert!(missed.cells >= least, "{equation}: {missed:?}");
        let notes = s.notes().join(" ");
        assert!(
            notes.contains("Parts of any size can be missing"),
            "{notes}"
        );
        assert!(!notes.contains("smaller than a cell"), "{notes}");
    }
    // The example lies on the part that is missing.
    let [x, y, z] = ask("(x^2+y^2+z^2-9)^2 (x^2+y^2+z^2-1) = 0")
        .missed
        .unwrap()
        .example
        .unwrap();
    assert!(((x * x + y * y + z * z).sqrt() - 3.0).abs() < 0.13);
    // Ordinary surfaces: nothing can hide away from the triangles.
    for equation in [
        "x^2 + y^2 + z^2 = 9",
        "x^4 + y^4 + z^4 - 5(x^2 + y^2 + z^2) + 11.8 = 0",
        "sin(x) cos(y) + sin(y) cos(z) + sin(z) cos(x) = 0.1",
        "z - (x^2 + 3y^2) e^(1 - x^2 - y^2) = 0",
        "x y z = 1",
    ] {
        let s = ask(equation);
        assert_eq!(s.missed.unwrap().cells, 0, "{equation}: {:?}", s.missed);
        let notes = s.notes().join(" ");
        assert!(notes.contains("only in the cells that remain"), "{notes}");
    }
    // An empty box is recognised, and a quick picture says that it does not know.
    assert!(
        ask("x^2 + y^2 + z^2 = -1").notes()[1].contains("the box holds no part of the surface")
    );
    let quick = surface(&request("(x^2+y^2+z^2-1)^2 = 0")).unwrap();
    assert!(quick.missed.is_none() && quick.notes()[1].contains("parts of any size"));
}

/// The search says nothing about cells beside triangles, but every other zero must lie in a counted cell.
/// Two spheres that touch the grid in every possible way, one of them without a change of sign.
#[test]
fn no_missed_part_is_overlooked() {
    for (radius, shift) in [(0.31, 0.0), (0.7, 0.013), (0.93, -0.21)] {
        let equation = format!("((x - {shift})^2 + y^2 + z^2 - {radius}^2)^2 (x + 1.1) = 0");
        let s = surface(&SurfaceRequest {
            measure: true,
            ..request(&equation)
        })
        .unwrap();
        // Cells of the grid that the sphere meets, by points on it, but not those beside the plane x = -1.1.
        let mut met = std::collections::HashSet::new();
        for i in 0..400 {
            for k in 0..200 {
                let (a, b) = (i as f64 * 0.0157, k as f64 * 0.0157);
                let p = [
                    shift + radius * a.cos() * b.sin(),
                    radius * a.sin() * b.sin(),
                    radius * b.cos(),
                ];
                let cell = p.map(|v| ((v + 1.3) / 2.6 * 20.0) as i32);
                if cell[0] > 2 {
                    met.insert(cell);
                }
            }
        }
        assert!(s.missed.unwrap().cells >= met.len() as u64, "{equation}");
    }
}

/// The edge of a height with a limited domain is a line and no fringe.
#[test]
fn a_hemisphere_ends_in_a_circle() {
    let mut r = request("z = sqrt(9 - x^2 - y^2)");
    r.grid = Grid {
        low: [-5.0, -5.0, 0.0],
        high: [5.0, 5.0, 3.0],
        cells: [120, 120, 2],
    };
    r.measure = true;
    let s = surface(&r).unwrap();
    assert!(s.is_measured());
    assert!((s.facts.low[0] + 3.0).abs() < 1e-4 && s.facts.low[2] < 1e-3);
    assert!((s.facts.area / (18.0 * std::f64::consts::PI) - 1.0).abs() < 2e-3);
    let notes = s.notes().join(" ");
    assert!(!notes.contains("goes on outside"), "{notes}");
    assert!(
        notes.contains("the last places with a value")
            || notes.contains("The last places with a value")
    );
}

fn cube(degrees: &[f64], slices: &[f64]) -> PolytopeRequest {
    let turn = |(i, a): (usize, &f64)| (i as u32, 3, a.to_radians());
    PolytopeRequest {
        kind: 1,
        dimension: 4,
        circumradius: 2.0,
        rotations: degrees.iter().enumerate().map(turn).collect(),
        eye: 5.0,
        slices: slices.to_vec(),
        polygons: false,
        memory_limit: DEFAULT_MEMORY,
    }
}

/// The page gives angles with six decimals. At every mark of its slider the slice is the exact one.
#[test]
fn slices_at_the_marks_have_the_right_corners() {
    let (r2, r3) = (2f64.sqrt(), 3f64.sqrt());
    let edge = 35.26439;
    type Case<'a> = (&'a [f64], f64, [usize; 3]);
    let cases: &[Case] = &[
        (&[], -1.0, [8, 12, 6]),
        (&[], 1.0, [8, 12, 6]),
        (&[45.0], 0.0, [8, 12, 6]),
        (&[45.0], r2, [4, 4, 1]),
        (&[45.0, edge], -r3, [2, 1, 0]),
        (&[45.0, edge], 1.0 / r3, [6, 9, 5]),
        (&[45.0, edge, 30.0], 0.0, [6, 12, 8]),
        (&[45.0, edge, 30.0], 1.0, [4, 6, 4]),
        (&[45.0, edge, 30.0], -1.0, [4, 6, 4]),
        (&[45.0, edge, 30.0], 2.0, [1, 0, 0]),
        // Between the marks nothing changes.
        (&[45.0, edge, 30.0], 0.001, [12, 18, 8]),
        (&[45.0, edge, 30.0], 0.4, [12, 18, 8]),
    ];
    for (degrees, s, expected) in cases {
        let p = polytope(&cube(degrees, &[*s])).unwrap();
        let slice = p.slice.unwrap();
        let found = [
            slice.points.len() / 3,
            slice.edges.len() / 2,
            slice.lengths.len(),
        ];
        assert_eq!(&found, expected, "{degrees:?} at {s}");
    }
}

/// A plane that contains a cell gives this cell, for every shape and in more dimensions.
#[test]
fn a_slice_can_be_a_cell() {
    let p = polytope(&cube(&[], &[1.0])).unwrap();
    assert_eq!(
        (p.slice.unwrap().dimension, p.slice_refused),
        (Some(3), None)
    );
    assert!((p.size.unwrap().1 - 8.0).abs() < 1e-12);
    let p = polytope(&cube(&[90.0], &[-1.0])).unwrap();
    assert_eq!(p.slice.unwrap().counts, [8.0, 12.0, 6.0]);
    // Five dimensions: the first plane touches the cube in a cube of four, the second cuts that one.
    let five = PolytopeRequest {
        dimension: 5,
        circumradius: 5f64.sqrt(),
        slices: vec![1.0, 0.3],
        ..cube(&[], &[])
    };
    let p = polytope(&five).unwrap();
    assert_eq!(
        (p.slice.unwrap().counts, p.slice_refused),
        (vec![8.0, 12.0, 6.0], None)
    );
}

/// A refused slice does not take the projection away, and the reason is in the answer.
#[test]
fn a_refused_slice_leaves_the_body() {
    let p = polytope(&cube(&[], &[f64::NAN])).unwrap();
    assert_eq!((p.body.edges.len(), &p.slice), (64, &None));
    assert!(p.slice_refused.unwrap().message.contains("finite position"));
}

/// Too much memory is refused with the number that is needed, and allowed with it.
#[test]
fn more_memory_can_be_allowed() {
    let mut r = request("x^2 + y^2 + z^2 = 1");
    r.grid.cells = [150; 3];
    r.memory_limit = 20 << 20;
    let first = surface(&r).err().unwrap();
    assert_eq!(first.kind, ErrorKind::Memory);
    r.memory_limit = u64::from(first.megabytes.unwrap()) << 20;
    let second = surface(&r).err().unwrap();
    // The grid alone first, then the mesh as well.
    assert!(second.megabytes > first.megabytes);
    r.memory_limit = u64::from(second.megabytes.unwrap()) << 20;
    assert!(surface(&r).unwrap().facts.triangles > 100_000);
}

/// Requests of any content are answered, and never with a crash.
#[test]
fn damaged_requests_are_refused() {
    let mut good = Vec::new();
    for word in [5u32, 9, 1, 1, 9, 9, 0, 2] {
        good.extend(word.to_le_bytes());
    }
    for number in [-1.0f64, 1.0, -1.0, 1.0, -1.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.5] {
        good.extend(number.to_le_bytes());
    }
    good.extend(b"a\nz = a x");
    let kind = |bytes: &[u8]| {
        let packed = answer(bytes);
        assert_eq!(packed[..4], LAYOUT.to_le_bytes());
        u32::from_le_bytes(packed[4..8].try_into().unwrap())
    };
    assert_eq!(kind(&good), 0);
    for length in 0..good.len() {
        kind_or_text(&good[..length]);
    }
    let mut state = 0x9e37_79b9_7f4a_7c15u64;
    let mut random = move || {
        state ^= state << 13;
        state ^= state >> 7;
        state ^= state << 17;
        state
    };
    for job in [5u8, 6, 7] {
        for _ in 0..3000 {
            let mut bytes = good.clone();
            bytes[0] = job;
            // Not the numbers of cells or dimensions, which would only make the test slow, and a small limit.
            bytes[24] = 1;
            for _ in 0..1 + random() % 4 {
                let at = random() as usize % bytes.len();
                if !(4..8).contains(&at) && !(16..28).contains(&at) && at > 3 {
                    bytes[at] = random() as u8;
                }
            }
            kind(&bytes);
        }
    }
    // Polytopes with every kind, dimension and number of steps.
    for _ in 0..3000 {
        let (turns, slices) = (random() % 4, random() % 5);
        let kinds = [0, 1, 2, 3, 24, 120, 600, u64::MAX];
        let mut bytes = Vec::new();
        for word in [
            7,
            kinds[random() as usize % 8],
            1,
            0,
            random() % 9,
            turns,
            1,
            slices,
        ] {
            bytes.extend((word as u32).to_le_bytes());
        }
        let numbers = [
            0.0,
            1.0,
            -1.0,
            3.0,
            0.1,
            f64::NAN,
            f64::INFINITY,
            1e300,
            1e-300,
        ];
        let mut number = || numbers[random() as usize % 9].to_le_bytes();
        bytes.extend(number());
        bytes.extend(number());
        for i in 0..turns {
            bytes.extend((i as u32).to_le_bytes());
            bytes.extend((i as u32 + 1).to_le_bytes());
            bytes.extend(number());
        }
        for _ in 0..slices {
            bytes.extend(number());
        }
        kind(&bytes);
    }

    fn kind_or_text(bytes: &[u8]) {
        assert!(!answer(bytes).is_empty());
    }
}

#[test]
fn a_surface_can_be_stopped_and_reports_its_progress() {
    use std::cell::{Cell, RefCell};
    let mut bytes = Vec::new();
    for word in [5u32, 200, 0, 0, 200, 200, 0, 0] {
        bytes.extend(word.to_le_bytes());
    }
    for number in [-2.0f64, 2.0, -2.0, 2.0, -2.0, 2.0, 0.0, 0.0, 0.0, 0.0] {
        bytes.extend(number.to_le_bytes());
    }
    bytes.extend(b"sin(9x) sin(9y) sin(9z) = 0.1");
    let shares = RefCell::new(Vec::new());
    let asked = Cell::new(0);
    let stopped = || {
        asked.set(asked.get() + 1);
        asked.get() > 20
    };
    assert!(answer_unless(&bytes, &stopped, &|s| shares.borrow_mut().push(s)).is_none());
    let shares = shares.into_inner();
    assert_eq!((asked.get(), shares.len()), (21, 20));
    assert!(shares.is_sorted() && shares[19] > 0.0 && shares[19] < 0.5);
}
