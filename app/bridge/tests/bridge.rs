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
        names: Vec::new(),
        values: Vec::new(),
        view: VIEW,
        depth: 6,
        method: Method::Interval,
        tiles: false,
        fingerprint: false,
        section: None,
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
        // Cells in which the formula may have no value come last.
        let mut undecided: Vec<_> = direct
            .cells
            .iter()
            .filter(|c| c.class == ordinate::CellClass::ActiveBoundary)
            .collect();
        undecided.sort_by_key(|c| !c.defined);
        let uncertain = undecided.iter().filter(|c| !c.defined).count();
        assert_eq!(uncertain, packed.uncertain_cells as usize);
        let n = (1u32 << r.request.depth) as f64;
        let (width, height) = ((x_max - x_min) / n, (y_max - y_min) / n);
        let mut count = 0;
        for (cell, (column, row)) in undecided.iter().zip(&packed.marked) {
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

/// Functions that a student types first. Half of their picture lies outside the domain.
#[test]
fn functions_with_a_limited_domain_are_thin_curves() {
    for equation in [
        "y = ln x",
        "y = sqrt(x)",
        "y = x^0.5",
        "y = x^x",
        "y = log(x - 1)",
    ] {
        for method in [Method::Interval, Method::Affine] {
            let p = plot(&Request {
                depth: 10,
                method,
                ..request(equation)
            })
            .unwrap();
            assert!(p.undefined_tiles > 0, "{equation}");
            assert!(p.marked_share < 0.01, "{equation}: {}", p.marked_share);
        }
    }
    let share = |equation| {
        let p = plot(&Request {
            depth: 10,
            ..request(equation)
        })
        .unwrap();
        p.uncertain_cells as f64 / p.marked.len() as f64
    };
    assert!(share("y = tan x") > 0.3 && share("y = 1/x") > 0.1);
    assert_eq!(share("y = sin x"), 0.0);
}

#[test]
fn a_plot_that_is_stopped_ends_at_once() {
    let slow = (0..99).map(|i| format!("(x+{i})^y")).collect::<Vec<_>>();
    let equation = format!("0*({}) = 0", slow.join("+"));
    let asked = std::cell::Cell::new(0);
    let stopped = || {
        asked.set(asked.get() + 1);
        asked.get() > 50
    };
    let r = Request {
        depth: 11,
        ..request(&equation)
    };
    assert_eq!(plot_unless(&r, &stopped), Ok(None));
    assert_eq!(asked.get(), 51);
}

#[test]
fn unsuitable_requests_are_refused_with_a_reason() {
    assert_eq!(error("  ").kind, ErrorKind::Empty);
    assert_eq!(error(&"x+".repeat(501)).kind, ErrorKind::TooLong);
    assert_eq!(error("x + ").kind, ErrorKind::Syntax);
    assert_eq!(error("x = 1 = y").kind, ErrorKind::Syntax);
    assert_eq!(error("x^2 + y^2").kind, ErrorKind::Expression);
    let name = error("x*y + sin(ab) = y");
    assert_eq!(name.kind, ErrorKind::Parameter);
    assert_eq!(name.message, "The parameter a has no value.");
    for depth in [0, 13, u32::MAX] {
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
    let long = |n: usize| format!("y = {}", "α".repeat(n - 4));
    assert_eq!(error(&long(1001)).kind, ErrorKind::TooLong);
    assert!(read(&long(1000)).is_ok());
}

#[test]
fn places_are_counted_in_units_of_javascript() {
    let e = read("y = 𝑥 + ?").unwrap_err();
    assert_eq!(e.position, Some(9));
}

#[test]
fn free_notation_is_read_with_parameters() {
    let f = read("y = 2x sin 3x").unwrap();
    assert_eq!(f.reading.text, "y = 2*x*sin(3*x)");
    assert!(f.parameters.is_empty() && f.warnings.is_empty());
    assert_eq!(f.library_functions(), ["sin"]);
    let f = read("y^2 = x^3 + ax + b").unwrap();
    assert_eq!(f.parameters, ["a", "b"]);
    assert!(f.library_functions().is_empty());
    // The letters z and t are coordinates of the reader, but not of the plane.
    assert_eq!(read("y = z sin(x - t)").unwrap().parameters, ["t", "z"]);
    // The argument of a function is drawn along the horizontal axis.
    assert!(read("y = sin t").unwrap().parameters.is_empty());
    assert!(read("f(r) = 1/r").unwrap().parameters.is_empty());
    assert_eq!(read(r"y = \frac{x}{2}").unwrap().reading.text, "y = x/2");
    assert!(read("x < y").unwrap().warnings[0].1.contains("boundary"));
    for (equation, words) in [
        ("r = 1 + cos(theta)", "Polar coordinates are not supported"),
        ("a = 2", "neither x nor y"),
        ("z = 2", "neither x nor y"),
    ] {
        let f = read(equation).unwrap();
        assert_eq!(f.warnings.len(), 1, "{equation}: {:?}", f.warnings);
        assert!(f.warnings[0].1.contains(words), "{:?}", f.warnings);
    }
}

/// The sign of a tile is that of left minus right side, also where the reader exchanges the sides.
#[test]
fn signs_belong_to_left_minus_right() {
    for (equation, above) in [
        ("y = x^2 - 90", true),
        ("x^2 - 90 = y", false),
        ("t^2 - 90 = y", false),
        ("y - x^2 = -90", true),
    ] {
        let p = plot(&Request {
            tiles: true,
            ..request(equation)
        })
        .unwrap();
        assert_eq!(p.tiles.len(), 1);
        assert_eq!(p.tiles[0].sign == Sign::Positive, above, "{equation}");
    }
}

/// With numbers in place of the letters the plot is the one of the equation with these numbers.
#[test]
fn parameters_are_put_in_as_numbers() {
    let with = Request {
        names: vec!["b", "unused", "a"],
        values: vec![1.0, 7.0, -4.0],
        tiles: true,
        ..request("y^2 = x^3 + a x + b")
    };
    let direct = Request {
        tiles: true,
        ..request("y^2 = x^3 + (-4) x + 1")
    };
    assert_eq!(plot(&with), plot(&direct));
    for value in [f64::NAN, f64::INFINITY] {
        let bad = Request {
            names: vec!["a"],
            values: vec![value],
            ..request("y = a x")
        };
        assert_eq!(plot(&bad).unwrap_err().kind, ErrorKind::Parameter);
    }
}

#[test]
fn cells_and_tiles_cover_the_view_once() {
    for r in reference::parse(reference::STORED) {
        for method in [Method::Interval, Method::Affine] {
            let p = plot(&Request {
                tiles: true,
                method,
                ..r.request.clone()
            })
            .unwrap();
            assert_eq!(p.tiles.len(), p.excluded_tiles as usize);
            let n = 1usize << p.depth;
            let mut seen = vec![false; n * n];
            let mut cover = |level: u32, column: u16, row: u16| {
                let size = 1usize << (p.depth - level);
                for y in 0..size {
                    for x in 0..size {
                        let i = (row as usize * size + y) * n + column as usize * size + x;
                        assert!(
                            !std::mem::replace(&mut seen[i], true),
                            "{}",
                            r.request.equation
                        );
                    }
                }
            };
            p.marked.iter().for_each(|&(c, row)| cover(p.depth, c, row));
            p.tiles
                .iter()
                .for_each(|t| cover(t.level as u32, t.column, t.row));
            assert!(seen.iter().all(|s| *s));
        }
    }
}

/// The affine method excludes at least what the interval method excludes.
#[test]
fn affine_method_marks_no_more_cells() {
    let mut fewer = 0;
    for r in reference::parse(reference::STORED) {
        let interval = plot(&r.request).unwrap();
        let affine = plot(&Request {
            method: Method::Affine,
            ..r.request
        })
        .unwrap();
        let all: std::collections::HashSet<_> = interval.marked.iter().collect();
        assert!(affine.marked.iter().all(|c| all.contains(c)));
        assert!(affine.affine_evaluations > 0 && interval.affine_evaluations == 0);
        fewer += (affine.marked.len() < interval.marked.len()) as u32;
    }
    assert!(fewer > 5);
}

#[test]
fn bounds_of_a_tile_have_its_sign() {
    for method in [Method::Interval, Method::Affine] {
        for equation in [
            "y^2 = x^3 - 4x + 1",
            "max(|x|, |y|) = min(x^2, 3)",
            "sin(xy) = 1/2",
            "y = ln x + sqrt(3 - x)",
        ] {
            let r = Request {
                tiles: true,
                method,
                ..request(equation)
            };
            let p = plot(&r).unwrap();
            for t in &p.tiles {
                let b = tile_bounds(&r, t.level as u32, t.column as u32, t.row as u32).unwrap();
                let right = match (t.sign, b.range) {
                    (Sign::Positive, Some((low, _))) => low > 0.0,
                    (Sign::Negative, Some((_, high))) => high < 0.0,
                    (Sign::Undefined, None) => true,
                    _ => false,
                };
                assert!(right, "{equation} {t:?} {b:?}");
                let width = 10.0 / (1u32 << t.level) as f64;
                assert!((b.x.0 - (-5.0 + t.column as f64 * width)).abs() < 1e-9);
            }
            let (column, row) = p.marked[0];
            assert!(tile_bounds(&r, 6, column as u32, row as u32).is_err());
            assert!(tile_bounds(&r, 7, 0, 0).is_err() && tile_bounds(&r, 1, 2, 0).is_err());
        }
    }
}

/// The comparison of the first page: a sign test never sees the circle that the plotter encloses.
#[test]
fn a_sign_test_misses_a_curve_that_is_only_touched() {
    let view = View {
        x_min: -4.5,
        x_max: 4.5,
        y_min: -4.5,
        y_max: 4.5,
    };
    let r = Request {
        view,
        ..request("(x^2 + y^2 - 9)^2 = 0")
    };
    let s = sign_test(&r, 1024).unwrap();
    assert_eq!(
        (s.points, s.changes.len(), s.undefined),
        (1025 * 1025, 0, 0)
    );
    assert!(plot(&r).unwrap().marked.len() > 100);
    // The simple equation of the same circle is found.
    assert!(
        sign_test(
            &Request {
                equation: "x^2 + y^2 = 9",
                ..r.clone()
            },
            256
        )
        .unwrap()
        .changes
        .len()
            > 100
    );
    assert!(sign_test(&r, 1025).is_err());
}

#[test]
fn errors_name_the_place() {
    for (equation, position, words) in [
        ("x+", 2, "ends where"),
        ("2½ x = y", 1, "mixed number"),
        ("x + * y = 1", 4, "missing before this sign"),
        ("= y", 0, "side of the relation is missing"),
        ("y = ()", 4, "brackets are empty"),
        ("x) = y", 1, "no opening bracket"),
        ("x = y = 1", 6, "more than one relation"),
        ("y = arcsin(x)", 4, "inverse function"),
        ("y = x & 1", 6, "no meaning"),
        (
            "(x^2 + y^2 - 9^2 = 0",
            17,
            "bracket at the start is not closed",
        ),
    ] {
        let e = read(equation).unwrap_err();
        assert!(e.message.contains(words), "{equation}: {}", e.message);
        assert_eq!(e.position, Some(position), "{equation}: {}", e.message);
    }
    let open = read("2(x^2 + y = 0").unwrap_err();
    assert_eq!((open.opening, open.position), (Some(1), Some(10)));
    assert_eq!(
        open.advice,
        "The side ends at the = sign with one bracket open."
    );
    let open = read("y = sin(x").unwrap_err();
    assert_eq!((open.opening, open.position), (Some(7), None));
}

/// `y = x^2 {x > 0}` was answered with "A bracket is not closed.", although it is.
#[test]
fn a_relation_in_closed_brackets_is_named() {
    let condition = "A condition inside brackets cannot be read.";
    let equation = "An equation inside brackets cannot be read.";
    for (text, position, message, proposal) in [
        ("y = x^2 {x > 0}", 8, condition, "y = x^2"),
        ("y = x^2 (0 < x < 5)", 8, condition, "y = x^2"),
        (
            "y = x^{2} \\left\\{x \\ge 0\\right\\}",
            16,
            condition,
            "y = x^{2}",
        ),
        (
            "y = \\frac{x}{2} \\{x>0\\}",
            17,
            condition,
            "y = \\frac{x}{2}",
        ),
        ("x^2 + y^2 < 4 {y > 0}", 14, condition, "x^2 + y^2 < 4"),
        ("y = {x > 0: x^2, x < 0: 0}", 4, condition, ""),
        ("y = max(x, 1 > 2)", 7, condition, ""),
        ("(y = x + (1))", 0, equation, "y = x + (1)"),
        ("y = (x = 2)", 4, equation, ""),
    ] {
        let e = read(text).unwrap_err();
        assert_eq!(
            (e.message.as_str(), e.position),
            (message, Some(position)),
            "{text}"
        );
        assert_eq!(e.opening, None, "{text}");
        let proposals: Vec<&str> = e.proposals.iter().map(|p| p.text.as_str()).collect();
        let expected: Vec<&str> = [proposal].into_iter().filter(|p| !p.is_empty()).collect();
        assert_eq!(proposals, expected, "{text}");
    }
}

/// `y = tan(x)/4` came back as (sin(x)/cos(x))/4, and nobody knew it again. What is computed is the same.
#[test]
fn functions_keep_the_names_that_were_typed() {
    let formula = read("y = tan(x)/4 + log_2 x").unwrap();
    assert_eq!(formula.reading.text, "y = tan(x)/4 + log_2(x)");
    let latex = "y = \\frac{\\tan\\left(x\\right)}{4} + \\log_{2}\\left(x\\right)";
    assert_eq!(formula.reading.latex, latex);
    let json = formula.to_json();
    let tree = r#"["row",["name","y",null],["sign","="],["row",["fraction",["call","tan",null,["name","x",null]],["number","4"]],["sign","+"],["call","log₂",null,["name","x",null]]]]"#;
    assert!(json.contains(&format!("\"tree\":{tree}")), "{json}");
    let typed = Request {
        equation: "y = tan(x)/4 + log_2 x",
        names: vec![],
        values: vec![],
        view: View {
            x_min: -5.0,
            x_max: 5.0,
            y_min: -4.0,
            y_max: 4.0,
        },
        depth: 7,
        method: Method::Interval,
        tiles: true,
        fingerprint: true,
        section: None,
    };
    let by_hand = Request {
        equation: "y = (sin(x)/cos(x))/4 + ln(x)/ln(2)",
        ..typed.clone()
    };
    assert_eq!(plot(&typed).unwrap(), plot(&by_hand).unwrap());
    assert!(
        read(by_hand.equation)
            .unwrap()
            .to_json()
            .contains("[\"call\",\"sin\"")
    );
    // A correction is shown with them as well.
    let proposals = read("y = tan(x").unwrap_err().proposals;
    assert!(format!("{:?}", proposals[0].tree).contains("\"tan\""));
}

/// What a message says about brackets is so, for all short rows of these tokens.
#[test]
fn messages_about_brackets_are_true() {
    let parts = ["x", "(", ")", "{", "}", "[", "=", ">", "+"];
    let mut seen = [0; 4];
    for code in 0..parts.len().pow(6) {
        let row: Vec<&str> = (0..6)
            .map(|i| parts[code / parts.len().pow(i) % parts.len()])
            .collect();
        let text = row.join(" ");
        let Err(e) = read(&text) else { continue };
        // The pairs of the whole text, whatever stands between them.
        let (mut open, mut unopened, mut crossed) = (Vec::new(), false, false);
        for part in &row {
            match *part {
                "(" | "[" | "{" => open.push(*part),
                ")" | "}" => match open.pop() {
                    None => unopened = true,
                    Some(o) => crossed |= (o == "(") != (*part == ")") || o == "[",
                },
                _ => {}
            }
        }
        for (i, (words, is_true)) in [
            ("is not closed", !open.is_empty() || crossed),
            ("no opening bracket", unopened || crossed),
            ("does not match", crossed),
            ("inside brackets", text.contains(['=', '>'])),
        ]
        .into_iter()
        .enumerate()
        {
            if e.message.contains(words) {
                seen[i] += 1;
                assert!(is_true, "{text}: {}", e.message);
            }
        }
    }
    assert!(seen.iter().all(|n| *n > 100), "{seen:?}");
}

#[test]
fn proposals_are_complete_equations() {
    for (equation, expected) in [
        (
            "(x^2 + y^2 - 9^2 = 0",
            vec![
                ("(x^2 + y^2 - 9)^2 = 0", "close after 9"),
                ("(x^2 + y^2 - 9^2) = 0", "close before ="),
            ],
        ),
        (
            "y = sin(x + 1",
            vec![
                ("y = sin(x + 1)", "close at the end"),
                ("y = sin(x) + 1", "close after x"),
            ],
        ),
        ("y = x^2 +", vec![("y = x^2", "without the last sign")]),
        (
            "x^2 + y^2 =",
            vec![("x^2 + y^2 = 0", "with 0 on the right")],
        ),
        (
            "sin 2x",
            vec![
                ("y = sin 2x", "as a function of x"),
                ("sin 2x = 0", "where it is zero"),
            ],
        ),
        (
            "x^2 + y^2 - 9",
            vec![("x^2 + y^2 - 9 = 0", "where it is zero")],
        ),
        ("y = 3,5x", vec![("y = 3.5x", "decimal point")]),
        (
            "0 < x < 1",
            vec![("0 < x", "the first part"), ("x < 1", "the second part")],
        ),
        ("y == x", vec![("y = x", "one equals sign")]),
        ("y = sin^-1(x)", vec![("y = 1/sin(x)", "the reciprocal")]),
        (
            "y = arcsin(x/2)",
            vec![("x/2 = sin(y)", "with all branches")],
        ),
        (
            "x) = y",
            vec![
                ("x = y", "without the bracket"),
                ("(x) = y", "open at the start of the side"),
            ],
        ),
        (
            "x + * y = 1",
            vec![
                ("x +  y = 1", "without this sign"),
                ("x  * y = 1", "without the sign before it"),
            ],
        ),
    ] {
        let found = read(equation).unwrap_err().proposals;
        let found: Vec<(&str, &str)> = found
            .iter()
            .map(|p| (p.text.as_str(), p.note.as_str()))
            .collect();
        // Proposals that are read alike are shown once, so the second one may be missing.
        assert_eq!(
            found,
            expected[..found.len().max(1).min(expected.len())],
            "{equation}"
        );
    }
}

/// All short rows of tokens: every error has a place in the text, and every proposal can be read.
#[test]
fn every_error_is_explained() {
    let parts = [
        "x", "2", "+", "-", "*", "^", "(", ")", ",", "=", "sin", "foo", "min(", "#", "|",
    ];
    let (mut errors, mut proposals) = (0, 0);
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
        if let Err(e) = read(&equation) {
            errors += 1;
            let length = equation.len() as u32;
            assert!(
                e.position.is_none_or(|p| p <= length) && e.opening.is_none_or(|p| p < length),
                "{equation}"
            );
            assert!(
                e.message.ends_with('.') && e.proposals.len() <= 2,
                "{equation}: {}",
                e.message
            );
            for p in e.proposals {
                proposals += 1;
                assert!(
                    read(&p.text).is_ok() && !p.note.is_empty(),
                    "{equation}: {}",
                    p.text
                );
            }
        }
    }
    assert!(
        errors > 100_000 && proposals > 10_000,
        "{errors} errors, {proposals} proposals"
    );
}

/// The deepest admitted equations, on a stack of the size that WebAssembly has. Without optimisation the
/// reader needs up to four times as much; such builds are not shipped.
#[test]
fn admitted_equations_fit_on_a_small_stack() {
    let nested =
        |open: &str, close: &str, n: usize| format!("{}x{} = y", open.repeat(n), close.repeat(n));
    let mut deep = Vec::new();
    for (open, close) in [
        ("(", ")"),
        ("sin(", ")"),
        ("-", ""),
        ("2^", ""),
        ("sqrt(", ")"),
        ("(x+1)/(", ")"),
    ] {
        let most = (1..=101)
            .take_while(|&n| read(&nested(open, close, n)).is_ok())
            .last()
            .unwrap();
        deep.push(nested(open, close, most));
        for n in [most + 1, 160, 240] {
            let refused = read(&nested(open, close, n)).unwrap_err();
            assert!(
                matches!(refused.kind, ErrorKind::Syntax | ErrorKind::TooLong),
                "{open} {n}"
            );
        }
    }
    deep.push(format!("x{} = 1", "+y".repeat(497)));
    deep.push(format!("x{} = 1", "/y".repeat(497)));
    deep.push(format!("{} = 1", "x".repeat(990)));
    std::thread::Builder::new()
        .stack_size(if cfg!(debug_assertions) {
            4 << 20
        } else {
            1 << 20
        })
        .spawn(move || {
            for equation in deep {
                plot(&Request {
                    depth: 3,
                    ..request(&equation)
                })
                .expect(&equation);
                assert!(!read(&equation).unwrap().to_json().is_empty());
            }
        })
        .unwrap()
        .join()
        .unwrap();
}

/// The page writes requests of this form.
fn pack(
    job: u32,
    depth: u32,
    flags: u32,
    tile: [u32; 3],
    parameters: &[(&str, f64)],
    equation: &str,
) -> Vec<u8> {
    let names: String = parameters.iter().map(|(n, _)| format!("{n}\n")).collect();
    let mut out = Vec::new();
    for w in [
        job,
        depth,
        flags,
        parameters.len() as u32,
        tile[0],
        tile[1],
        tile[2],
        names.len() as u32,
    ] {
        out.extend(w.to_le_bytes());
    }
    for v in [-5.0, 5.0, -4.0, 4.0]
        .into_iter()
        .chain(parameters.iter().map(|p| p.1))
    {
        out.extend(f64::to_le_bytes(v));
    }
    out.extend(names.bytes().chain(equation.bytes()));
    out
}

#[test]
fn requests_and_answers_are_packed_as_documented() {
    let bytes = answer(&pack(
        2,
        1,
        4,
        [0; 3],
        &[("b", 1.0), ("a", 9.0)],
        "x = a + y",
    ));
    let word =
        |bytes: &[u8], i: usize| u32::from_le_bytes(bytes[4 * i..4 * i + 4].try_into().unwrap());
    let number =
        |bytes: &[u8], at: usize| f64::from_le_bytes(bytes[at..at + 8].try_into().unwrap());
    let head: Vec<u32> = (0..12).map(|i| word(&bytes, i)).collect();
    assert_eq!(head, [LAYOUT, 0, 1, 1, 3, 5, 0, 3, 0, 0, 0, 0]);
    assert_eq!(
        [0, 1, 2, 3, 4].map(|i| number(&bytes, 48 + 8 * i)),
        [-5.0, 5.0, -4.0, 4.0, 0.25]
    );
    assert_eq!(bytes[96..100], [1, 0, 0, 0]); // right column, lower row
    assert_eq!(bytes[100..106], [0, 0, 0, 0, 1, 0]); // lower left tile, level 1, negative
    assert_eq!(bytes.len(), 96 + 4 + 3 * 6);

    let bytes = answer(&pack(3, 1, 0, [1, 0, 0], &[("a", 9.0)], "x = a + y"));
    let bounds: Vec<f64> = (0..6).map(|i| number(&bytes, 8 + 8 * i)).collect();
    assert_eq!(bounds, [-5.0, 0.0, -4.0, 0.0, -14.0, -5.0]);

    // x from -5 to 0 has no logarithm; x = 0 lies on the border of the tiles on the right.
    let bytes = answer(&pack(2, 1, 4, [0; 3], &[], "y = ln x"));
    assert_eq!([3, 4, 7, 9, 10].map(|i| word(&bytes, i)), [2, 2, 2, 2, 2]);
    assert_eq!(bytes[104..110], [0, 0, 0, 0, 1, 2]); // lower left tile, level 1, no value
    let bytes = answer(&pack(3, 1, 0, [1, 0, 0], &[], "y = ln x"));
    assert!(number(&bytes, 40).is_nan() && number(&bytes, 48).is_nan());

    let bytes = answer(&pack(4, 8, 0, [0; 3], &[], "x = 0.1"));
    assert_eq!([2, 3, 4, 5].map(|i| word(&bytes, i)), [8, 81, 0, 8]);
    assert_eq!(bytes.len(), 24 + 4 * 8);

    let text = String::from_utf8(answer(&pack(1, 0, 0, [0; 3], &[], "y = \"")));
    assert!(
        text.unwrap()
            .starts_with("{\"ok\":false,\"kind\":3,\"position\":4,")
    );
    let bytes = answer(&pack(2, 6, 0, [0; 3], &[], "y = a"));
    assert_eq!(word(&bytes, 1), ErrorKind::Parameter as u32);
    assert!(bytes[8..].starts_with(b"{\"ok\":false"));
}

/// No request may stop the application, whatever it contains.
#[test]
fn damaged_requests_are_refused() {
    let good = pack(2, 3, 5, [0; 3], &[("a", 9.0)], "x = a + y");
    let internal = |bytes: &[u8]| answer(bytes)[4..8] == (ErrorKind::Internal as u32).to_le_bytes();
    for length in 0..73 {
        assert!(internal(&good[..length]), "{length}");
    }
    for word in 0..8 {
        for value in [u32::MAX, 1 << 31, 1 << 16] {
            let mut bytes = good.clone();
            bytes[4 * word..4 * word + 4].copy_from_slice(&value.to_le_bytes());
            answer(&bytes);
        }
    }
    let mut latin = good.clone();
    *latin.last_mut().unwrap() = 0xff;
    assert!(internal(&latin) && internal(&vec![0; MAX_REQUEST_LENGTH + 1]));
}

#[test]
fn engine_version_is_the_one_of_the_engine_workspace() {
    let manifest = include_str!("../../../Cargo.toml");
    assert!(manifest.contains(&format!("version = \"{ENGINE_VERSION}\"")));
}

/// The limit of a long request does not hold for the others.
#[test]
fn every_job_has_a_limit_of_its_own() {
    let plot = longest(2);
    assert_eq!(plot, 12_136);
    assert_eq!([1, 3, 4, 5, 6, 7, 8, 10, 11].map(longest), [plot; 9]);
    assert_eq!(
        [9, 20, 21, 24].map(longest),
        [240_032, 72_584, 72_584, 72_584]
    );
    assert_eq!(
        [22, 23, 25, 26].map(longest),
        [32, 32, 32, 3_000_008 + longest(21)]
    );
    assert!((0..100).all(|job| longest(job) <= MAX_REQUEST_LENGTH));
    for job in (1..=11).chain(20..=26) {
        let mut bytes = vec![0; longest(job)];
        bytes[..4].copy_from_slice(&job.to_le_bytes());
        // A polytope without turns and slices is shorter. All others can have this length.
        assert_eq!(unpack(&bytes).is_some(), job != 7, "{job}");
        bytes.push(0);
        assert_eq!(unpack(&bytes), None, "{job}");
    }
}

#[test]
fn unknown_jobs_are_refused() {
    for job in [0, 12, 19, 27, u32::MAX] {
        let mut bytes = pack(2, 3, 5, [0; 3], &[("a", 9.0)], "x = a + y");
        bytes[..4].copy_from_slice(&job.to_le_bytes());
        assert_eq!(unpack(&bytes), None, "{job}");
    }
}

/// `errorKinds` in the page is read by these numbers.
#[test]
fn new_kinds_of_errors_follow_the_old_ones() {
    use ErrorKind::*;
    assert_eq!(
        [Position, Data, System, Start, Run, Saved].map(|k| k as u32),
        [12, 13, 14, 15, 16, 17]
    );
    let error = Error {
        line: Some(3),
        ..Error::new(System, "x is given twice.")
    };
    let bytes = encode_error(&error);
    let text = std::str::from_utf8(&bytes[8..]).unwrap();
    assert!(
        text.contains("\"kind\":14,") && text.contains("\"line\":3,"),
        "{text}"
    );
}
