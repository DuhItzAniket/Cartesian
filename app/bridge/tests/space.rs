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
                notes.contains("can be missing") || notes.contains("can have been missed"),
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
