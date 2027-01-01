//! Systems of differential equations as text: what is read, and every refusal with its place.

use abscissa::{Expr, parse_expr};
use cartesian_bridge::system::{
    MOST_PARAMETERS, MOST_QUANTITIES, MOST_TEXT, Role, System, read_system,
};
use cartesian_bridge::{ErrorKind, answer};

fn read(text: &str) -> System {
    read_system(text).unwrap_or_else(|e| panic!("{text}: {} {}", e.message, e.advice))
}

/// Names with primes are written with a q in the language of `parse_expr`: xq for x'.
fn expr(text: &str) -> Expr {
    fn prime(e: &Expr) -> Expr {
        match e {
            Expr::Var(n) => Expr::var(n.replace('q', "'")),
            Expr::Num(_) => e.clone(),
            Expr::Unary(op, a) => Expr::unary(*op, prime(a)),
            Expr::Binary(op, a, b) => Expr::binary(*op, prime(a), prime(b)),
        }
    }
    prime(&parse_expr(text).unwrap())
}

fn states(s: &System) -> Vec<&str> {
    s.states.iter().map(|s| s.name.as_str()).collect()
}

#[test]
fn an_oscillator_alone_is_complete() {
    let s = read("x'' = -x");
    assert_eq!((s.independent, s.from), ("t", 0.0));
    assert_eq!(states(&s), ["x", "x'"]);
    assert_eq!(s.states[0].rate, expr("xq"));
    assert_eq!(s.states[1].rate, expr("-x"));
    assert_eq!(s.parameters, ["x(0)", "x'(0)"]);
    assert!(s.to_json().contains(r#""proposals":[1,0]"#));
    assert!(s.states.iter().all(|s| s.start.is_none()));
}

#[test]
fn a_complete_system_is_read() {
    let text = "# A pendulum\n\nθ'' = -(g/l) sin θ; l = 2\nθ(0) = a/2\r\n  E = θ'^2/2 - (g/l) cos θ\nX = l sin θ, Y = -l cos θ\nθ <= 3";
    let s = read(text);
    assert_eq!(states(&s), ["theta", "theta'"]);
    // l is a number and no slider. Squares are products, because `pow` differs between systems.
    assert_eq!(s.states[1].rate, expr("-(g/2)*sin(theta)"));
    assert_eq!(s.states[0].start, Some(expr("a/2")));
    assert_eq!(s.states[1].letter.as_deref(), Some("theta'(0)"));
    assert_eq!(s.parameters, ["a", "g", "theta'(0)"]);
    let names: Vec<&str> = s.quantities.iter().map(|q| q.name.as_str()).collect();
    assert_eq!(names, ["E", "X", "Y"]);
    assert_eq!(
        s.quantities[0].value,
        expr("sq(thetaq)/2 - (g/2)*cos(theta)")
    );
    assert_eq!(s.conditions, [expr("3 - theta")]);
    assert_eq!(s.bodies(), [["X", "Y"]]);
    assert_eq!(s.library_functions(), ["sin", "cos"]);
    let lines: Vec<(u32, u32, &str, &str)> = s
        .statements
        .iter()
        .map(|l| (l.line, l.position, l.text.as_str(), l.latex.as_str()))
        .collect();
    assert_eq!(
        lines,
        [
            (
                2,
                14,
                "theta'' = -(g/l)*sin(theta)",
                r"\theta'' = -\frac{g}{l} \sin\left(\theta\right)"
            ),
            (2, 34, "l = 2", "l = 2"),
            (
                3,
                40,
                "theta(0) = a/2",
                r"\theta\left(0\right) = \frac{a}{2}"
            ),
            (
                4,
                54,
                "E = theta'^2/2 - (g/l)*cos(theta)",
                r"E = \frac{\theta'^{2}}{2} - \frac{g}{l} \cos\left(\theta\right)"
            ),
            (5, 79, "X = l*sin(theta)", r"X = l \sin\left(\theta\right)"),
            (
                5,
                92,
                "Y = -l*cos(theta)",
                r"Y = -l \cos\left(\theta\right)"
            ),
            (6, 105, "theta <= 3", r"\theta \le 3"),
        ]
    );
    assert_eq!(
        s.statements[2].role,
        Role::Start {
            name: "theta".into(),
            order: 0
        }
    );
    assert!(
        s.statements.iter().all(|l| l.warnings.is_empty()),
        "{:?}",
        s.statements
    );
    let json = s.to_json();
    for part in [
        r#"{"ok":true,"kind":"equations","independent":"t","from":0,"#,
        r#"{"role":"derivative","name":"theta","order":2,"line":2,"position":14,"tree":["row",["name","θ″",null],["sign","="],"#,
        r#"{"role":"start","name":"theta","order":0,"line":3,"position":40,"tree":["row",["name","θ",null],["brackets",["number","0"]],["sign","="],["fraction","#,
        r#""role":"condition","name":null,"order":0"#,
        r#"{"name":"theta'","of":"theta","order":1,"tree":["name","θ′",null],"letter":"theta'(0)"}"#,
        r#""conditions":1,"parameters":["a","g","theta'(0)"],"letters":[["name","a",null],["name","g",null],["row",["name","θ′",null],["brackets",["number","0"]]]],"proposals":[1,1,0],"bodies":[["X","Y"]],"library":["sin","cos"],"rewrites":[]}"#,
    ] {
        assert!(json.contains(part), "{part}\n{json}");
    }
}

/// Every way to write a derivative gives the same equation.
#[test]
fn derivatives_can_be_written_in_many_ways() {
    for (text, name, order) in [
        ("x' = x", "x", 1),
        ("x’ = x", "x", 1),
        ("x ′ = x", "x", 1),
        ("x\" = x", "x", 2),
        ("x″ = x", "x", 2),
        ("x'''' = x", "x", 4),
        ("x'(t) = x", "x", 1),
        ("x''(t) = x(t)", "x", 2),
        ("dx/dt = x", "x", 1),
        ("dx/dt = x(t)", "x", 1),
        ("d x / d t = x", "x", 1),
        ("dx(t)/dt = x", "x", 1),
        ("d^2x/dt^2 = x", "x", 2),
        ("d²x/dt² = x", "x", 2),
        ("(d^2 x)/(d t^2) = x", "x", 2),
        ("d/dt x = x", "x", 1),
        ("d^3/dt^3 x = x", "x", 3),
        ("d/dt (x) = x", "x", 1),
        ("ｘ'＝ｘ", "x", 1),
        (r"\dot{x} = x", "x", 1),
        (r"\dot x = x", "x", 1),
        (r"\ddot{x} = x", "x", 2),
        (r"\dddot{x}\left(t\right) = x\left(t\right)", "x", 3),
        (r"x^{\prime\prime} = x", "x", 2),
        (r"x^\prime = x", "x", 1),
        (r"\frac{dx}{dt} = x", "x", 1),
        (r"\frac{d x}{d t} = x", "x", 1),
        (r"\frac{\mathrm{d}^{2}x}{\mathrm{d}t^{2}} = x", "x", 2),
        (r"\dfrac{d^2 x}{d t^2} = x", "x", 2),
        (r"\frac{d}{dt} x = x", "x", 1),
        (r"\frac{d}{dt}\left(x\right) = x", "x", 1),
        ("θ' = θ", "theta", 1),
        ("theta' = θ(t)", "theta", 1),
        (r"\dot\theta = \theta", "theta", 1),
        ("dθ/dt = θ", "theta", 1),
        ("x_1' = x_1", "x_1", 1),
        ("x₁' = x₁", "x_1", 1),
        (r"\dot{x}_1 = x_{1}", "x_1", 1),
        (r"\dot{x_{1}} = x_1", "x_1", 1),
        ("vx' = vx", "vx", 1),
        (r"\mathrm{vx}' = \mathrm{vx}", "vx", 1),
        ("x2' = x2", "x2", 1),
    ] {
        let s = read(text);
        assert_eq!(s.states.len() as u32, order, "{text}");
        let last = s.states.last().unwrap();
        assert_eq!(
            (&last.rate, last.order + 1),
            (&Expr::var(name), order),
            "{text}"
        );
        assert_eq!(
            (s.independent, &s.states[0].name),
            ("t", &name.to_string()),
            "{text}"
        );
    }
}

#[test]
fn text_and_latex_give_the_same_system() {
    let text = "x'' = -x/r^3; y'' = -y/r^3; r = sqrt(x^2 + y^2); x(0) = 2/5; y'(0) = 2; L = x y' - y x'; r >= 0.01";
    let latex = r"\ddot{x} = \frac{-x}{r^{3}}
        \frac{d^2y}{dt^2} = \frac{-y}{r^{3}}
        r = \sqrt{x\left(t\right)^{2} + y^{2}}; x\left(0\right) = \frac{2}{5}; \dot{y}(0) = 2
        L = x \dot{y} - y \dot{x}, r \ge 0.01";
    let (a, b) = (read(text), read(latex));
    assert_eq!(
        (&a.states, &a.quantities, &a.conditions, &a.parameters),
        (&b.states, &b.quantities, &b.conditions, &b.parameters)
    );
    assert_eq!(states(&a), ["x", "x'", "y", "y'"]);
    assert_eq!(a.parameters, ["x'(0)", "y(0)"]);
    assert_eq!(a.bodies(), [["x", "y"]]);
}

#[test]
fn the_independent_variable_is_t_unless_x_is_meant() {
    for (text, name) in [
        ("y' = x - y", "x"),
        ("y' = -2 y(x)", "x"),
        ("y'(x) = y", "x"),
        ("dy/dx = y", "x"),
        (r"\frac{dy}{dx} = -y", "x"),
        // t is a letter here.
        ("dy/dx = t y", "x"),
        ("y' = x - y + t", "t"),
        ("y' = y", "t"),
        ("x' = x", "t"),
        ("y' = x y\nx' = -x", "t"),
        ("y' = x y\nx = 3", "t"),
        ("dy/dt = x - y", "t"),
        ("y' = a\ny(t) >= x", "t"),
    ] {
        assert_eq!(read(text).independent, name, "{text}");
    }
    let s = read("y' = x - y\ny(1) = 2");
    assert_eq!((s.from, &s.parameters[..]), (1.0, &[][..]));
    assert_eq!(s.states[0].rate, expr("x - y"));
    assert_eq!(read("dy/dx = t y").parameters, ["t", "y(0)"]);
}

#[test]
fn definitions_are_put_in_in_any_order() {
    let s = read(
        "E = T + V\nT = m v^2/2\nv = x'\nm = 2k\nx'' = F/m\nF = -k x + x''*0\nV = k x^2/2"
            .replace(" + x''*0", "")
            .as_str(),
    );
    assert_eq!(s.states[1].rate, expr("(-k*x)/(2*k)"));
    let names: Vec<&str> = s.quantities.iter().map(|q| q.name.as_str()).collect();
    assert_eq!(names, ["E", "T", "v", "F", "V"], "m is a number");
    assert_eq!(s.quantities[0].value, expr("2*k*sq(xq)/2 + k*sq(x)/2"));
    // The highest derivative stands for the right side of its equation.
    let s = read("x'' = -x\ny' = x''\na = x'' - x");
    assert_eq!(
        (&s.states[2].rate, &s.quantities[0].value),
        (&expr("-x"), &expr("-x - x"))
    );
    // A definition can have the name of a constant of the plotter's world, or several letters.
    let s = read("x' = -kin d; kin = 3 + d; d = 5");
    assert_eq!(
        (&s.states[0].rate, s.quantities.len()),
        (&expr("(-(3 + 5))*5"), 0)
    );
}

/// x(t) is x. Other times are not known, and a bracket without the time is a factor.
#[test]
fn brackets_behind_names() {
    let rate = |text: &str| read(text).states.last().unwrap().rate.clone();
    assert_eq!(
        rate("x'' = -k(x + 1) - x'(t) x( t ) + cos x(t)"),
        expr("-k*(x+1) - xq*x + cos(x)")
    );
    assert_eq!(rate("x' = x(y + 1)"), expr("x*(y+1)"));
    assert_eq!(rate("x' = 2 E(t)\nE(t) = x^2"), expr("2*sq(x)"));
    assert_eq!(rate("y' = y(x)"), expr("y"));
    // k is a number, so k(t) is a product.
    assert_eq!(rate("x' = k(t) - x\nk = 3"), expr("3*t - x"));
    let warned = |text: &str| read(text).statements[0].warnings.clone();
    assert_eq!(warned("x' = x(t) + k(x + 1)"), []);
    assert_eq!(warned("x' = F(t)")[0].0, 6);
    assert_eq!(warned("x' = x(y)")[0].0, 6);
    for (text, at) in [
        ("x' = x(t-1)", 6),
        ("x' = 1 + x(0)", 10),
        ("x' = -x\nE = x'(t + 1)", 14),
        ("x' = E(2); E = x", 6),
        (r"\dot{x} = x\left(t-1\right)", 16),
    ] {
        let e = read_system(text).unwrap_err();
        assert_eq!(
            (e.kind, e.position),
            (ErrorKind::System, Some(at)),
            "{text}: {}",
            e.message
        );
        assert_eq!(e.message, "Values at other times are not available.");
        assert!(e.advice.starts_with("For a product write "));
    }
}

#[test]
fn times_of_start_values_are_numbers() {
    for (text, from, letter) in [
        ("x'' = x; x(0) = 1", 0.0, "x'(0)"),
        ("x'' = x; x(-0.5) = 1", -0.5, "x'(-0.5)"),
        ("x'' = x; x(1e-7) = 1", 1e-7, "x'(1e-7)"),
        ("x'' = x; x(2/4) = 1", 0.5, "x'(0.5)"),
        (
            "x'' = x; x(π/2) = 1",
            std::f64::consts::FRAC_PI_2,
            "x'(1.5707963267948966)",
        ),
        ("x'' = x; dx/dt (3) = 1", 3.0, "x(3)"),
        (r"\ddot{x} = x; \dot{x}\left(3\right) = 1", 3.0, "x(3)"),
    ] {
        let s = read(text);
        assert_eq!(
            (s.from, &s.parameters[..]),
            (from, &[letter.to_string()][..]),
            "{text}"
        );
    }
}

#[test]
fn points_that_move_are_found() {
    for (text, bodies) in [
        ("x' = 1; y' = 1", vec![vec!["x", "y"]]),
        ("x' = 1; y' = 1; z' = 1", vec![vec!["x", "y", "z"]]),
        (
            "x' = 1; y = 2x; X = x; Y = 3x; Z = x",
            vec![vec!["x", "y"], vec!["X", "Y", "Z"]],
        ),
        (
            "x_1' = 1; y_1' = 1; x_2' = 1; y_2' = 1; x_3' = 1",
            vec![vec!["x_1", "y_1"], vec!["x_2", "y_2"]],
        ),
        ("x'' = -x", vec![]),
        ("y' = x - y", vec![]),
        ("x' = 1; y = 2", vec![]),
    ] {
        assert_eq!(read(text).bodies(), bodies, "{text}");
    }
}

/// Text, place of the error in the whole text, line, part of the message, part of the advice.
#[test]
fn faults_are_named_with_their_place() {
    use ErrorKind::{System as S, *};
    let long_line = format!("x' = {}x", "x+".repeat(498));
    let (fits, too_long) = (
        long_line.clone(),
        long_line
            .replace("x' = ", "x'  = ")
            .replacen("x+", "1+x+", 1),
    );
    assert_eq!((fits.len(), too_long.len()), (1002, 1005));
    for (text, kind, position, line, message, advice) in [
        (
            "E = 3",
            S,
            None,
            None,
            "no differential equation",
            "x'' = -x",
        ),
        ("x(0) = 1", S, None, None, "no differential equation", ""),
        (
            "x' = x\n2x' = 3",
            S,
            Some(7),
            Some(1),
            "The left side must be",
            "x' =",
        ),
        (
            "x' + v = 3",
            S,
            Some(0),
            Some(0),
            "The left side must be",
            "",
        ),
        (
            r"\frac{x}{2} = 3",
            S,
            Some(0),
            Some(0),
            "The left side must be",
            "",
        ),
        (
            "x' = x\n  x^2 + 1",
            S,
            Some(9),
            Some(1),
            "no equals sign",
            "",
        ),
        ("x' = x = 2", S, Some(7), Some(0), "two equals signs", ""),
        (
            "x' = x\nx'' = 3",
            S,
            Some(7),
            Some(1),
            "x is given twice",
            "",
        ),
        (
            "x' = x; a = 1; a = 2",
            S,
            Some(15),
            Some(0),
            "a is given twice",
            "",
        ),
        (
            "x' = x; x(0) = 1; x(0) = 2",
            S,
            Some(18),
            Some(0),
            "x(0) is given twice",
            "",
        ),
        (
            "x' = x\nx = 3",
            S,
            Some(7),
            Some(1),
            "x is an unknown",
            "x' = ... or x(0) = ...",
        ),
        (
            "x' = a\na = b\nb = a",
            S,
            Some(7),
            Some(1),
            "b and a are defined by each other",
            "",
        ),
        (
            "x' = a\na = a + 1",
            S,
            Some(7),
            Some(1),
            "a is defined by itself",
            "",
        ),
        (
            "x'' = x'' + 1",
            S,
            Some(0),
            Some(0),
            "x″ is defined by itself",
            "",
        ),
        (
            "x'' = y'; y' = x''",
            S,
            Some(0),
            Some(0),
            "y′ and x″ are defined by each other",
            "",
        ),
        (
            "x'' = x; x(0) = 1; x'(1) = 1",
            S,
            Some(19),
            Some(0),
            "different times",
            "",
        ),
        (
            "x'' = x; x(0) = x'",
            S,
            Some(9),
            Some(0),
            "parameters only",
            "",
        ),
        (
            "x' = x; x(0) = t",
            S,
            Some(8),
            Some(0),
            "parameters only",
            "",
        ),
        (
            "x' = x; x(0) = E; E = 2x",
            S,
            Some(8),
            Some(0),
            "parameters only",
            "",
        ),
        (
            "x' = x\nx'(0) = 1",
            S,
            Some(7),
            Some(1),
            "x′(0) follows from the equation",
            "Remove",
        ),
        (
            "x'' = x\nx''(0) = 1",
            S,
            Some(8),
            Some(1),
            "x″(0) follows from the equation",
            "Remove",
        ),
        (
            "x' = x\ny(0) = 1",
            S,
            Some(7),
            Some(1),
            "y has no equation",
            "y' =",
        ),
        (
            "x' = x\nx(a) = 1",
            S,
            Some(7),
            Some(1),
            "must be a number",
            "x(0) = 1",
        ),
        (
            "x' = x\nx(1/0) = 1",
            S,
            Some(7),
            Some(1),
            "must be a number",
            "",
        ),
        ("dx/ds = x", S, Some(0), Some(0), "Only t and x", ""),
        ("x'(s) = x", S, Some(0), Some(0), "Only t and x", ""),
        (
            "dy/dx = y\ndz/dt = z",
            S,
            Some(10),
            Some(1),
            "different variables",
            "",
        ),
        ("t' = 1", S, Some(0), Some(0), "t cannot be the name", ""),
        ("dx/dx = 1", S, Some(0), Some(0), "x cannot be the name", ""),
        (
            "x' = x; t = 3",
            S,
            Some(8),
            Some(0),
            "t cannot be the name",
            "",
        ),
        ("d' = 1", S, Some(0), Some(0), "d cannot be the name", ""),
        (
            "x' = x; e = 3",
            S,
            Some(8),
            Some(0),
            "e cannot be the name",
            "",
        ),
        (
            "sin' = 3",
            S,
            Some(0),
            Some(0),
            "sin cannot be the name",
            "",
        ),
        ("π = 3", S, Some(0), Some(0), "π cannot be the name", ""),
        ("x''''' = x", S, Some(0), Some(0), "More than 4 orders", ""),
        ("u_t = u_xx", S, Some(0), Some(0), "Fields", "another one"),
        ("x' = x; u_tt = 3", S, Some(8), Some(0), "Fields", ""),
        ("∂u/∂t = u", S, Some(0), Some(0), "Fields", ""),
        (
            r"\frac{\partial u}{\partial t} = 1",
            S,
            Some(0),
            Some(0),
            "Fields",
            "",
        ),
        ("flux u = 3", S, Some(0), Some(0), "Fields", ""),
        // What the reader of formulas says, at its place in the whole text.
        (
            "x' = x\n  y' = 2 +",
            Syntax,
            Some(17),
            Some(1),
            "The formula ends",
            "",
        ),
        (
            "x' = x\ny' = z'",
            Syntax,
            Some(13),
            Some(1),
            "z' is not an unknown",
            "equation",
        ),
        ("x' =", Syntax, Some(4), Some(0), "empty", ""),
        (
            "y = 2; x' = x +",
            Syntax,
            Some(15),
            Some(0),
            "The formula ends",
            "",
        ),
        (
            "x' = x; 0 < x < 1",
            Syntax,
            Some(14),
            Some(0),
            "more than one relation",
            "",
        ),
        (&too_long, TooLong, Some(0), Some(0), "longer than 1000", ""),
        (
            " \n# x' = x\n",
            Empty,
            None,
            None,
            "no differential equation",
            "",
        ),
    ] {
        let e = read_system(text).expect_err(text);
        assert_eq!(
            (e.kind, e.position, e.line),
            (kind, position, line),
            "{text}: {}",
            e.message
        );
        assert!(
            e.message.contains(message) && e.advice.contains(advice),
            "{text}: {} {}",
            e.message,
            e.advice
        );
    }
}

/// Places are counted as in JavaScript, where some signs count twice.
#[test]
fn places_are_utf16_units() {
    let e = read_system("# \u{1F680}\nx' = x +").unwrap_err();
    assert_eq!((e.position, e.line), (Some(13), Some(1)));
}

#[test]
fn every_limit_holds_exactly() {
    let refused = |text: &str, kind: ErrorKind, words: &str| {
        let e = read_system(text).expect_err(words);
        assert!(e.kind == kind && e.message.contains(words), "{}", e.message);
    };
    let many =
        |n: usize, line: &dyn Fn(usize) -> String| (0..n).map(line).collect::<Vec<_>>().join("\n");
    let equations = |n: usize| many(n, &|i| format!("x_{i}' = {i}"));
    assert_eq!(read(&equations(64)).states.len(), 64);
    refused(&equations(65), ErrorKind::System, "More than 64 lines");
    let fourth = |n: usize| many(n, &|i| format!("x_{i}'''' = {i}"));
    assert_eq!(read(&fourth(16)).states.len(), 64);
    refused(&fourth(17), ErrorKind::System, "More than 64 unknowns");
    let quantities = |n: usize| "x' = 1\n".to_string() + &many(n, &|i| format!("q_{i} = x + {i}"));
    assert_eq!(read(&quantities(MOST_QUANTITIES)).quantities.len(), 16);
    refused(
        &quantities(MOST_QUANTITIES + 1),
        ErrorKind::System,
        "More than 16 quantities",
    );
    let conditions = |n: usize| "x' = 1\n".to_string() + &many(n, &|i| format!("x < {i}"));
    assert_eq!(read(&conditions(4)).conditions.len(), 4);
    refused(&conditions(5), ErrorKind::System, "More than 4 conditions");
    // 199 letters and the start value.
    let letters = |n: usize| {
        "x' = 1\n".to_string()
            + &many(n.div_ceil(50), &|i| {
                let terms: Vec<String> = (50 * i..n.min(50 * i + 50))
                    .map(|k| format!("a_{k}"))
                    .collect();
                format!("q_{i} = x + {}", terms.join(" + "))
            })
    };
    assert_eq!(read(&letters(MOST_PARAMETERS - 1)).parameters.len(), 200);
    refused(
        &letters(MOST_PARAMETERS),
        ErrorKind::System,
        "More than 200 parameters",
    );
    let filled = |n: usize| {
        let start = "x' = x\n";
        start.to_string() + "#" + &"y".repeat(n - start.len() - 1)
    };
    read(&filled(MOST_TEXT));
    refused(
        &filled(MOST_TEXT + 1),
        ErrorKind::TooLong,
        "longer than 16000",
    );
}

/// Definitions that double at every line, and powers of powers, end in an error and not in a full memory.
#[test]
fn large_expressions_are_refused() {
    let doubling: String = (1..50)
        .map(|i| format!("a_{i} = a_{0} + a_{0}\n", i - 1))
        .collect();
    let e = read_system(&format!("x' = a_49\na_0 = x\n{doubling}")).unwrap_err();
    assert_eq!(e.kind, ErrorKind::TooLarge);
    assert!(e.message.contains("too long") && e.line.is_some());
    let powers = format!("x' = {}x{}", "(".repeat(40), "^1023)".repeat(40));
    assert_eq!(read_system(&powers).unwrap_err().kind, ErrorKind::TooLarge);
    // As deep as allowed, and deeper.
    let sum = "+1".repeat(440);
    let deep = |n: usize| {
        let chain: String = (1..n)
            .map(|i| format!("a_{i} = a_{}{sum}\n", i - 1))
            .collect();
        format!("x' = a_{}\na_0 = x{sum}\n{chain}", n - 1)
    };
    assert_eq!(read(&deep(2)).states.len(), 1);
    assert_eq!(read_system(&deep(3)).unwrap_err().kind, ErrorKind::TooLarge);
}

#[test]
fn random_text_never_panics() {
    let parts = [
        "x",
        "y",
        "t",
        "'",
        "''",
        "(",
        ")",
        "0",
        "1",
        " = ",
        "=",
        "\n",
        ";",
        ", ",
        "d",
        "/",
        "dt",
        "dx/dt",
        "^",
        "2",
        "{",
        "}",
        r"\dot",
        r"\frac",
        r"\left(",
        r"\right)",
        "θ",
        "E",
        "_t",
        "_1",
        "sin ",
        "+",
        "-",
        "<",
        ">=",
        "#",
        "∂",
        "\u{1F680}",
        "x(t)",
        "x' = -x\n",
    ];
    let mut seed = 0x9e37_79b9_7f4a_7c15u64;
    let mut next = |n: usize| {
        seed ^= seed << 13;
        seed ^= seed >> 7;
        seed ^= seed << 17;
        (seed % n as u64) as usize
    };
    let mut read = 0;
    for _ in 0..60_000 {
        let start = ["", "x' = ", "x' = y\n", "x'' = -x\nE = "][next(4)];
        let rest = (0..1 + next(8)).map(|_| parts[next(parts.len())]);
        let text: String = [start].into_iter().chain(rest).collect();
        match read_system(&text) {
            Ok(system) => {
                read += 1;
                system.to_json();
            }
            Err(e) => assert!(
                !e.message.is_empty()
                    && e.position
                        .is_none_or(|p| p as usize <= text.encode_utf16().count()),
                "{text:?}"
            ),
        }
    }
    assert!(read > 1000, "{read}");
}

/// Job 20: JSON alone, also for an error.
#[test]
fn a_packed_text_is_answered_in_json() {
    let ask = |text: &[u8]| {
        let mut request = vec![0; 32];
        request[0] = 20;
        request.extend(text);
        String::from_utf8(answer(&request)).unwrap()
    };
    assert_eq!(ask("x'' = -x".as_bytes()), read("x'' = -x").to_json());
    let error = ask("x' = x\nx = 3".as_bytes());
    assert!(
        error.starts_with(r#"{"ok":false,"kind":14,"position":7,"line":1,"#),
        "{error}"
    );
    assert!(ask(b"x' = \xff").starts_with(r#"{"ok":false,"kind":9,"#));
    assert!(ask(b"").starts_with(r#"{"ok":false,"kind":1,"#));
}
