use cartesian_bridge::*;

const VIEW: View = View {
    x_min: -5.0,
    x_max: 5.0,
    y_min: -4.0,
    y_max: 4.0,
};

fn request(equation: &str) -> Request<'_> {
    Request {
        equation,
        view: VIEW,
        depth: 6,
        fingerprint: false,
    }
}

fn error(equation: &str) -> Error {
    plot(&request(equation)).expect_err(equation)
}

#[test]
fn stored_plots_are_reproduced() {
    let references = reference::parse(reference::STORED);
    assert!(references.len() >= 30);
    let different: Vec<_> = references
        .iter()
        .filter(|r| !r.compute().is_ok_and(|p| r.matches(&p)))
        .map(|r| (r.request.equation, r.request.depth))
        .collect();
    assert!(
        different.is_empty(),
        "plots differ from testdata/plots.txt: {different:?}"
    );
}

#[test]
fn stored_set_contains_both_kinds_of_function() {
    let kinds: Vec<bool> = reference::parse(reference::STORED)
        .iter()
        .map(|r| r.compute().unwrap().uses_library_functions)
        .collect();
    assert!(
        kinds.iter().filter(|k| **k).count() >= 10 && kinds.iter().filter(|k| !**k).count() >= 10
    );
}

/// The packed cells are the undecided cells of the plotter, and nothing else.
#[test]
fn packed_cells_are_the_cells_of_the_plotter() {
    for r in reference::parse(reference::STORED) {
        let View {
            x_min,
            x_max,
            y_min,
            y_max,
        } = r.request.view;
        let expr = abscissa::parser::parse_implicit(r.request.equation).unwrap();
        let tape = abscissa::Tape::try_compile(&expr, &["x", "y"]).unwrap();
        let direct =
            ordinate::certified_plot_2d(&tape, (x_min, x_max), (y_min, y_max), r.request.depth);
        let packed = r.compute().unwrap();
        let undecided = direct
            .cells
            .iter()
            .filter(|c| c.class == ordinate::CellClass::ActiveBoundary);
        let n = (1u32 << r.request.depth) as f64;
        let (width, height) = ((x_max - x_min) / n, (y_max - y_min) / n);
        let mut count = 0;
        for (cell, (column, row)) in undecided.zip(&packed.marked) {
            assert!((cell.x0 - (x_min + *column as f64 * width)).abs() < 0.01 * width);
            assert!((cell.y0 - (y_min + *row as f64 * height)).abs() < 0.01 * height);
            count += 1;
        }
        assert_eq!(count, direct.active_boundary_cells);
        assert_eq!(count, packed.marked.len());
    }
}

#[test]
fn marked_share_is_the_share_of_the_area() {
    let all = plot(&request("0*x = 0")).unwrap();
    assert_eq!((all.marked.len(), all.marked_share), (4096, 1.0));
    let none = plot(&request("x^2 + y^2 = -1")).unwrap();
    assert_eq!(
        (none.marked.len(), none.marked_share, none.excluded_tiles),
        (0, 0.0, 1)
    );
}

#[test]
fn unsuitable_requests_are_refused_with_a_reason() {
    assert_eq!(error("  ").kind, ErrorKind::Empty);
    assert_eq!(error(&"x+".repeat(501)).kind, ErrorKind::TooLong);
    assert_eq!(error("x + ").kind, ErrorKind::Syntax);
    assert_eq!(error("x = 1 = y").kind, ErrorKind::Syntax);
    let name = error("x*y + sin(ab) = y");
    assert_eq!(
        (name.kind, name.position),
        (ErrorKind::UnknownName, Some(10))
    );
    let sign = error("y = x²");
    assert_eq!((sign.kind, sign.position), (ErrorKind::Syntax, Some(5)));
    for depth in [0, 11, u32::MAX] {
        assert_eq!(
            plot(&Request {
                depth,
                ..request("x = y")
            })
            .unwrap_err()
            .kind,
            ErrorKind::Depth
        );
    }
    let views = [
        View {
            x_min: 1.0,
            x_max: 1.0,
            ..VIEW
        },
        View {
            x_min: 2.0,
            x_max: 1.0,
            ..VIEW
        },
        View {
            y_max: f64::NAN,
            ..VIEW
        },
        View {
            x_min: f64::MIN,
            x_max: f64::MAX,
            ..VIEW
        },
        View {
            x_min: 1e9,
            x_max: 1e9 + 1e-6,
            ..VIEW
        },
    ];
    for view in views {
        assert_eq!(
            plot(&Request {
                view,
                ..request("x = y")
            })
            .unwrap_err()
            .kind,
            ErrorKind::View
        );
    }
}

/// The limit counts characters, as its message says, and not bytes.
#[test]
fn length_is_counted_in_characters() {
    let accented = |n: usize| "é".repeat(n);
    assert_eq!(error(&accented(1001)).kind, ErrorKind::TooLong);
    let other = error(&accented(1000));
    assert_eq!((other.kind, other.position), (ErrorKind::Syntax, Some(0)));
}

#[test]
fn errors_are_explained_in_plain_words_at_the_right_place() {
    for (equation, position, words) in [
        ("x+", 2, "is not complete"),
        ("x = ", 4, "is not complete"),
        ("(x = y", 3, "closing bracket is missing"),
        ("sin(x", 5, "closing bracket is missing"),
        ("2x = y", 1, "sign is missing"),
        ("(2x) = y", 2, "sign is missing"),
        ("2 (y) z", 2, "sign is missing"),
        ("x + * y", 4, "Before \"*\""),
        ("x +  *  y", 5, "Before \"*\""),
        ("= y", 0, "Before \"=\""),
        ("y = ()", 5, "Before \")\""),
        ("x) = y", 1, "no opening bracket"),
        ("x = y = 1", 6, "only one equals sign"),
        ("x, y", 1, "comma"),
        ("foo(x) = y", 0, "\"foo\" is unknown"),
        ("y = 2 + foo (x*(y)) * sin(x)", 8, "\"foo\" is unknown"),
        ("y = x(3)", 4, "\"x\" is not a function"),
        ("sin(x) + sin(x, y) = 1", 9, "exactly one value"),
        ("sin() = y", 0, "exactly one value"),
        ("y = max((x))", 4, "two values"),
        ("y = x & 1", 6, "\"&\" is not supported"),
        ("y = 1e999", 4, "too large"),
        ("y = 1.5e*x", 4, "not a number"),
        ("y = 1.00000000000000000001", 4, "more digits"),
    ] {
        let e = error(equation);
        assert!(e.message.contains(words), "{equation}: {}", e.message);
        assert_eq!(e.position, Some(position), "{equation}: {}", e.message);
    }
}

/// All short rows of tokens: no internal name reaches the page, and no error is left unexplained.
#[test]
fn no_error_shows_the_inside_of_the_reader() {
    let parts = [
        "x", "2", "+", "-", "*", "^", "(", ")", ",", "=", "sin", "foo", "min(", "#",
    ];
    let mut messages = std::collections::BTreeSet::new();
    for code in 0..parts.len().pow(5) {
        let mut rest = code;
        let row: Vec<&str> = (0..5)
            .map(|_| {
                let part = parts[rest % parts.len()];
                rest /= parts.len();
                part
            })
            .collect();
        let equation = row.join(" ");
        if let Err(e) = plot(&Request {
            depth: 1,
            ..request(&equation)
        }) {
            assert!(
                e.position.is_some_and(|p| p as usize <= equation.len()),
                "{equation}"
            );
            messages.insert(e.message);
        }
    }
    assert!(messages.len() > 8);
    for message in messages {
        for word in [
            "Eof",
            "Paren",
            "Ident",
            "Num",
            "Eq",
            "token",
            "literal",
            "f64",
            "cannot be read",
        ] {
            assert!(!message.contains(word), "{message}");
        }
    }
}

#[test]
fn nesting_counts_brackets_signs_and_powers() {
    for (equation, expected) in [
        ("x = y", 0),
        ("(x)", 1),
        ("((x) + (y))", 2),
        ("x^2 + y^2 + x^3", 1),
        ("x^y^x", 2),
        ("2^1e-3^1e-3", 2),
        ("--x", 2),
        ("-x*-y", 1),
        ("x - -y", 1),
        ("sin(-(x^2))", 4),
        (")))x", 0),
    ] {
        assert_eq!(nesting(equation), expected, "{equation}");
    }
}

/// The deepest admitted equations, on a stack of the size that WebAssembly has. One step more is
/// refused before the reader sees it.
#[test]
fn admitted_equations_fit_on_a_small_stack() {
    let nested = |open: &str, close: &str, n: usize| open.repeat(n) + "x" + &close.repeat(n);
    let n = MAX_NESTING;
    let mut deep = Vec::new();
    for (open, close) in [("(", ")"), ("sin(", ")"), ("-", ""), ("2^", "")] {
        deep.push(nested(open, close, n));
        assert_eq!(
            error(&nested(open, close, n + 1)).kind,
            ErrorKind::TooDeeplyNested
        );
        for m in [400, 499] {
            let refused = error(
                &nested(open, close, m)
                    .chars()
                    .take(MAX_EQUATION_LENGTH)
                    .collect::<String>(),
            );
            assert!(matches!(
                refused.kind,
                ErrorKind::TooDeeplyNested | ErrorKind::Syntax
            ));
        }
    }
    deep.push("x".to_string() + &"+y".repeat(499));
    deep.push("x".to_string() + &"/y".repeat(499));
    std::thread::Builder::new()
        .stack_size(1 << 20)
        .spawn(move || {
            for equation in deep {
                plot(&Request {
                    depth: 3,
                    ..request(&equation)
                })
                .expect(&equation);
            }
        })
        .unwrap()
        .join()
        .unwrap();
}

#[test]
fn answers_are_packed_as_documented() {
    let bytes = encode(&plot(&Request {
        depth: 1,
        ..request("x = 9 + y")
    }));
    let word = |i: usize| u32::from_le_bytes(bytes[4 * i..4 * i + 4].try_into().unwrap());
    let number = |i: usize| f64::from_le_bytes(bytes[32 + 8 * i..40 + 8 * i].try_into().unwrap());
    assert_eq!([word(0), word(1), word(2), word(3)], [LAYOUT, 0, 1, 1]);
    assert_eq!([0, 1, 2, 3, 4].map(number), [-5.0, 5.0, -4.0, 4.0, 0.25]);
    assert_eq!(bytes[80..], [1, 0, 0, 0]); // right column, lower row
    let bytes = encode(&Err(error("q")));
    assert_eq!(bytes[4], ErrorKind::UnknownName as u8);
    assert!(
        std::str::from_utf8(&bytes[16..])
            .unwrap()
            .starts_with("The name \"q\"")
    );
}

#[test]
fn engine_version_is_the_one_of_the_engine_workspace() {
    let manifest = include_str!("../../../Cargo.toml");
    assert!(manifest.contains(&format!("version = \"{ENGINE_VERSION}\"")));
}
