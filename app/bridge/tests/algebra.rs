//! Simplified and derived equations. The texts and the numbers of steps were written down before the program
//! ran, from a port of the search in Python and by hand, and then compared with it.

use abscissa::notation::typeset::Node;
use abscissa::notation::{Statement, written};
use abscissa::{BinOp, Domain, Expr, Interval, SplitMix64, StopReason, Tape, UnaryOp};
use abscissa::{DatasetGenConfig, DatasetGenerator};
use cartesian_bridge::algebra::*;
use cartesian_bridge::*;

fn request(job: u32, space: u32, variable: u32, equation: &str) -> Vec<u8> {
    let words = [job, space, 0, 0, variable, 0, 0, 0];
    let mut out: Vec<u8> = words.iter().flat_map(|w| w.to_le_bytes()).collect();
    out.resize(64, 0);
    out.extend(equation.bytes());
    out
}

fn of(equation: &str, coordinates: Coordinates) -> AlgebraRequest<'_> {
    AlgebraRequest {
        equation,
        coordinates,
    }
}

/// Equations with z belong to space.
fn place(equation: &str) -> Coordinates {
    match equation.contains('z') {
        true => Coordinates::Space,
        false => Coordinates::Plane,
    }
}

fn simplified(equation: &str) -> Simplified {
    let found = simplify(&of(equation, place(equation)), &|| false);
    found
        .unwrap_or_else(|e| panic!("{equation}: {}", e.message))
        .unwrap()
}

fn derived(equation: &str, variable: u32) -> Derivative {
    let found = derivative(&of(equation, place(equation)), variable, &|| false);
    found
        .unwrap_or_else(|e| panic!("{equation}: {}", e.message))
        .unwrap()
}

fn refused<T: std::fmt::Debug>(result: Result<Option<T>, Error>) -> (ErrorKind, String) {
    let e = result.unwrap_err();
    (e.kind, e.message)
}

fn conditions(all: &[Condition]) -> String {
    let words = all.iter().map(|c| {
        let sign = match c.must {
            Must::NotZero => "≠",
            Must::Positive => ">",
            Must::NotNegative => "≥",
        };
        format!("{} {sign} 0", written(&c.of).text)
    });
    words.collect::<Vec<_>>().join(", ")
}

#[test]
fn requests_name_the_equation_the_picture_and_the_variable() {
    assert_eq!(
        unpack(&request(10, 0, 0, "y = x + x")),
        Some(Job::Simplify(of("y = x + x", Coordinates::Plane)))
    );
    assert_eq!(
        unpack(&request(11, 1, 1, "z = x*y")),
        Some(Job::Derivative(of("z = x*y", Coordinates::Space), 1))
    );
}

#[test]
fn equations_get_shorter_with_steps_and_conditions() {
    // Steps in the certificate, and those that change the printed formula.
    for (equation, text, steps, lost) in [
        ("y = x + 0", "y = x", (1, 1), ""),
        ("y = x*x", "y = x^2", (1, 1), ""),
        ("y = 2x + 3x", "y = 5*x", (2, 2), ""),
        ("y = (x+1)^2 - x^2 - 2x - 1", "y = 0", (23, 21), ""),
        ("x^2 + 2x = 2x + 9", "x^2 - 9 = 0", (8, 7), ""),
        ("x = y + y", "x = 2*y", (1, 1), ""),
        ("y = 1/x - 1/x", "y = 0", (1, 1), "x ≠ 0"),
        ("y = 1/x + 1/x - 1/x", "y = 1/x", (4, 4), ""),
        ("y = 0 ln x + x", "y = x", (2, 2), "x > 0"),
        ("y = sqrt(x) - sqrt(x) + x", "y = x", (2, 2), "x ≥ 0"),
        ("y = x^3 - 3x^3", "y = -2*x^3", (8, 8), ""),
        // Not in the specification from here on.
        ("y = 1/sqrt(x) - 1/sqrt(x)", "y = 0", (1, 1), "x > 0"),
        ("y = ln(x^2 + 1) 0 + x", "y = x", (2, 2), ""),
        ("y = x^a - x^a", "y = 0", (1, 1), "x > 0"),
        ("y = 1/(x (x-1)) 0", "y = 0", (1, 1), "x ≠ 0, x - 1 ≠ 0"),
        ("y = 3(x+2) - 4(x+1)", "y = 2 - x", (25, 25), ""),
        ("y = x + (a + (x - 2))", "y = a + 2*x - 2", (8, 8), ""),
        ("x + x = y", "y = 2*x", (1, 1), ""),
        ("z = x y + x y", "z = 2*x*y", (4, 4), ""),
        ("g(t) = t + t", "g(t) = 2*t", (1, 1), ""),
        ("x^2 + x^2 < y + y", "2*(x^2 - y) < 0", (7, 6), ""),
        ("y = e^x + e^x", "y = 2*e^x", (1, 1), ""),
        // y = t would be a curve over t.
        ("y = t + x - x", "y(x) = t", (4, 4), ""),
        // Exact sums of decimal numbers are added, others stay: 1.1 - 1 is no number with few digits.
        ("y = 0.1x + 0.1x", "y = 0.2*x", (2, 2), ""),
        ("y = 1.1x - x + 0", "y = 1.1*x - x", (1, 1), ""),
        // For a = 2 the rest has a value at every x, so it does not say what the logarithm or x/x needed.
        ("y = x^a + 0 ln x", "y = x^a", (2, 2), "x > 0"),
        ("y = x^x + (x/x - x/x)", "y = x^x", (2, 2), "x ≠ 0"),
        ("y = x^a - x^a + x^(2a)", "y = x^(2*a)", (2, 2), "x > 0"),
        ("y = x^a - x^a + x^a", "y = x^a", (2, 2), ""),
        // e^2 is read as a value of the exponential function.
        ("y = e*e*x + 0", "y = e^2*x", (2, 2), ""),
    ] {
        let s = simplified(equation);
        assert_eq!(s.text.as_deref(), Some(text), "{equation}");
        assert!(s.changed, "{equation}");
        assert_eq!(
            (s.certificate.steps.len(), s.steps().len()),
            steps,
            "{equation}"
        );
        assert_eq!(conditions(&s.conditions), lost, "{equation}");
        assert_eq!(s.report.stop_reason, StopReason::Saturated, "{equation}");
        assert_eq!(s.difference, text.ends_with(" 0") && !text.starts_with('y'));
        check(&s.certificate).unwrap();
    }
}

#[test]
fn what_cannot_get_shorter_stays_as_it_was_typed() {
    for (equation, stop) in [
        ("y = x^2", StopReason::Saturated),
        ("x^2 + y^2 = 9", StopReason::Saturated),
        ("x^2 = y", StopReason::Saturated),
        ("9 = x", StopReason::Saturated),
        ("y = sin(2 pi x)", StopReason::Saturated),
        ("y = x/x", StopReason::Saturated),
        ("y = sin^2 x + cos^2 x", StopReason::Saturated),
        ("y = 1.1x - x", StopReason::Saturated),
        ("y = (x^2+1)^2 - (x^2-1)^2", StopReason::NodeLimit),
    ] {
        let s = simplified(equation);
        let reading = read(equation).unwrap().reading;
        assert!(!s.changed, "{equation} became {}", s.written.text);
        assert_eq!(s.report.stop_reason, stop, "{equation}");
        assert_eq!(s.text.as_ref(), Some(&reading.text), "{equation}");
        assert_eq!(
            s.written.tree,
            abscissa::notation::typeset::statement(&reading)
        );
        assert!(s.conditions.is_empty() && s.steps().is_empty());
        let stop = if stop == StopReason::Saturated {
            "saturated"
        } else {
            "limit"
        };
        let end = format!(
            "\"changed\":false,\"difference\":{},\"stop\":\"{stop}\",\"certificateSteps\":0,\"steps\":[],\"certificate\":\"\"}}",
            s.difference
        );
        assert!(s.to_json().ends_with(&end), "{}", s.to_json());
    }
}

/// The first step cannot be left out: no single rule leads from `2x + 3x` to `5x`.
const FIVE_X: &str = "ORIG (add (mul (int 2) (var x)) (mul (int 3) (var x)))
OPT (mul (int 5) (var x))
STEPS 2
STEP distrib_r bwd - | (add (mul (int 2) (var x)) (mul (int 3) (var x))) | (mul (add (int 2) (int 3)) (var x))
STEP const_fold fwd L | (mul (add (int 2) (int 3)) (var x)) | (mul (int 5) (var x))
";

#[test]
fn a_certificate_says_exactly_what_was_done() {
    let s = simplified("y = 2x + 3x");
    assert_eq!(s.certificate_text(), FIVE_X);
    let steps = s.steps();
    assert_eq!((steps[0].rule, steps[1].rule), ("distrib_r", "const_fold"));
    let row = |e: &str| {
        let e = abscissa::notation::read(e, abscissa::notation::Notation::Text).unwrap();
        abscissa::notation::typeset::statement(&e)
    };
    assert_eq!(steps[0].identity, Some(row("a c + b c = (a + b) c")));
    assert_eq!(steps[1].identity, None);
    assert_eq!(steps[1].tree, row("5x"));
    // π is a name there, so that the certificate does not speak of the nearest double.
    let s = simplified("y = sin(2 pi x) + 0");
    let text = s.certificate_text();
    assert!(text.contains("(var _pi)") && !text.contains("(rat"));
    assert_eq!(s.text.as_deref(), Some("y = sin(2*pi*x)"));
}

#[test]
fn altered_steps_are_refused() {
    let good = simplified("y = (x+1)^2 - x^2 - 2x - 1").certificate;
    check(&good).unwrap();
    let mut altered = [good.clone(), good.clone(), good.clone(), good.clone()];
    altered[0].optimized = Expr::int(1);
    altered[1].steps.remove(3);
    altered[2].steps[0].path.push(0);
    // Both ends are equal, but a step is none.
    let after = Expr::add(altered[3].steps[2].after.clone(), Expr::int(0));
    altered[3].steps[2].after = after.clone();
    altered[3].steps[3].before = after;
    for c in altered {
        assert_eq!(check(&c).unwrap_err().kind, ErrorKind::Internal);
    }
}

const CERTIFIED: [&str; 12] = [
    "y = x + 0",
    "y = x*x",
    "y = 2x + 3x",
    "y = 3(x+2) - 4(x+1)",
    "y = (x+1)^2 - x^2 - 2x - 1",
    "y = 1/x - 1/x",
    "y = ln(x)*0 + x",
    "y = sqrt(x) - sqrt(x) + x",
    "x^2 + 2x = 2x + 9",
    "y = sin(2 pi x) + 0",
    "y = x^3 - 3x^3",
    "y = 0.1x + 0.2x",
];

/// The workflow gives this file to the Lean program `axioma-check`. To write it again after a change of the
/// search: `CARTESIAN_WRITE_CERTIFICATES=1 cargo test -p cartesian-bridge --test algebra`.
#[test]
fn the_certificates_for_lean_are_those_of_this_program() {
    let file = concat!(env!("CARGO_MANIFEST_DIR"), "/../testdata/certificates.txt");
    let text: String = CERTIFIED
        .iter()
        .map(|e| simplified(e).certificate_text() + "END\n")
        .collect();
    if std::env::var_os("CARTESIAN_WRITE_CERTIFICATES").is_some() {
        std::fs::write(file, &text).unwrap();
    }
    // A copy of the repository on Windows can have other line ends.
    let stored = std::fs::read_to_string(file).unwrap().replace("\r\n", "\n");
    assert!(stored == text, "{file} is out of date");
}

#[test]
fn derivatives_are_written_as_people_write_them() {
    for (equation, variable, text, lost) in [
        ("y = x^2", 0, "y = 2*x", ""),
        ("y = x^3", 0, "y = 3*x^2", ""),
        ("y = sin x", 0, "y = cos(x)", ""),
        ("y = ln x", 0, "y = 1/x", "x > 0"),
        ("y = sqrt x", 0, "y = 1/(2*sqrt(x))", ""),
        ("y = 1/x", 0, "y = -1/x^2", ""),
        ("y = x/3", 0, "y = 1/3", ""),
        ("y = x sin 2", 0, "y = sin(2)", ""),
        ("y = sin(2 pi x)", 0, "y = 2*pi*cos(2*pi*x)", ""),
        ("y = a x^2 + b x + c", 0, "y = 2*a*x + b", ""),
        ("y = 2x sin 3x", 0, "y = 2*sin(3*x) + 6*x*cos(3*x)", ""),
        ("y = x/(x+1)", 0, "y = 1/(x + 1)^2", ""),
        // The specification has 6*(x^2 + 1)^2*x: names now come before brackets.
        ("y = (x^2+1)^3", 0, "y = 6*x*(x^2 + 1)^2", ""),
        ("x = y^2", 0, "x = 2*y", ""),
        ("z = sin x cos y", 0, "z = cos(x)*cos(y)", ""),
        // The specification has sin(x)*(-sin(y)): the sign now comes first.
        ("z = sin x cos y", 1, "z = -sin(x)*sin(y)", ""),
        ("y = 5", 0, "y = 0", ""),
        // Not in the specification, or there without a text.
        ("y = tan x", 0, "y = 1/cos(x)^2", ""),
        ("y = cot x", 0, "y = -1/sin(x)^2", ""),
        ("y = x^2/2", 0, "y = x", ""),
        ("y = x ln x", 0, "y = ln(x) + 1", ""),
        ("y = e^(-x^2)", 0, "y = -2*x*e^(-x^2)", ""),
        ("y = cos(x/2)", 0, "y = -sin(x/2)/2", ""),
        ("y = x cos x", 0, "y = cos(x) - x*sin(x)", ""),
        ("y = x^(1/3)", 0, "y = x^(-2/3)/3", ""),
        ("y = x^1.1", 0, "y = 1.1*x^0.1", ""),
        ("y = 0.1 x^3", 0, "y = 0.3*x^2", ""),
        ("y = ln|x|", 0, "y = 1/x", ""),
        ("y = x |x|", 0, "y = 2*abs(x)", ""),
        ("y = ln(a x)", 0, "y = 1/x", "a*x > 0"),
        ("y = sinh x", 0, "y = cosh(x)", ""),
        ("y = x^x", 0, "y = x^x*(ln(x) + 1)", ""),
        ("y = 2^x", 0, "y = ln(2)*2^x", ""),
        ("y = t x", 0, "y(x) = t", ""),
        ("y = a sin(w t)", 0, "y(t) = a*w*cos(w*t)", ""),
        ("P(V) = c/V", 0, "P(V) = -c/V^2", ""),
        ("x^2 = y", 0, "y = 2*x", ""),
        ("y = (e x)^2", 0, "y = 2*e^2*x", ""),
        ("y = x^a", 0, "y = a*x^(a - 1)", ""),
        ("y = x^(a + a)", 0, "y = 2*a*x^(2*a - 1)", ""),
        ("y = x^a - ln x", 0, "y = a*x^(a - 1) - 1/x", "x > 0"),
        ("z = (1/y)/(1/x^y)", 0, "z = x^(y - 1)", "y ≠ 0, x ≠ 0"),
        ("z = x^y + x/x", 1, "z = x^y*ln(x)", ""),
        ("z = x^y + x/x", 0, "z = y*x^(y - 1)", "x ≠ 0"),
    ] {
        let d = derived(equation, variable);
        assert_eq!(d.text.as_deref(), Some(text), "{equation}");
        assert_eq!(conditions(&d.conditions), lost, "{equation}");
        // At many points x^y is far below the rounding of 1, and its slope is not compared there.
        let fewest = if equation.contains("x^y + x/x") {
            8
        } else {
            24
        };
        assert!(
            d.compared >= fewest && d.without_value == 0,
            "{equation}: {d:?}"
        );
        // The largest was 1.6e-13 of the slope, for x/(x + 1), where the second method subtracts two large parts. As a
        // share of 1 it was 7.8e-16. A library of another system may round differently.
        assert!(d.largest.unwrap() <= 1e-12, "{equation}: {:?}", d.largest);
    }
}

/// The steps and the certificate know only sine and cosine; the printed formulas keep the tangent.
#[test]
fn functions_that_were_typed_by_name_keep_it() {
    for (equation, text) in [
        ("y = tan x + tan x", "y = 2*tan(x)"),
        ("y = log_2(x) + 0", "y = log_2(x)"),
        ("y = sin x/cos x + 0", "y = sin(x)/cos(x)"),
        ("tan(x) = 2 y + tan(x) + 0", "-2*y = 0"),
    ] {
        let found = simplified(equation);
        assert_eq!(found.text.as_deref(), Some(text), "{equation}");
        assert!(check(&found.certificate).is_ok());
        assert!(!found.certificate_text().contains("tan"), "{equation}");
    }
    let found = derived("y = x tan x", 0);
    assert_eq!(found.written.text, "dy/dx = tan(x) + x/cos(x)^2");
    assert_eq!(found.text.as_deref(), Some("y = tan(x) + x/cos(x)^2"));
}

#[test]
fn a_derivative_is_printed_as_a_quotient() {
    let d = derived("z = x y", 1);
    assert_eq!(d.written.latex, "\\frac{\\partial z}{\\partial y} = x");
    let name = |s: &str| Node::Name {
        base: s.into(),
        index: None,
    };
    let quotient = Node::Fraction(Box::new(name("∂z")), Box::new(name("∂y")));
    let row = Node::Row(vec![quotient, Node::Sign("="), name("x")]);
    assert_eq!(d.written.tree, row);
    let json = d.to_json();
    assert!(json.contains("\"text\":\"z = x\"") && json.contains("[\"name\",\"∂z\",null]"));
    let end = ",\"points\":64,\"compared\":64,\"withoutValue\":0,\"largest\":0.0}";
    assert!(json.ends_with(end), "{json}");
    let d = derived("omega_1(theta) = theta^2", 0);
    let latex = "\\frac{d\\omega_{1}}{d\\theta} = 2 \\theta";
    assert_eq!(d.written.latex, latex);
}

#[test]
fn the_reading_says_by_which_letters_an_equation_can_be_derived() {
    for (equation, coordinates, letters) in [
        ("y = x^2", Coordinates::Plane, "x"),
        ("x^2 = y", Coordinates::Plane, "x"),
        ("x = y^2", Coordinates::Plane, "y"),
        ("g(t) = t^2", Coordinates::Plane, "t"),
        ("P(V) = c/V", Coordinates::Plane, "V"),
        ("x^2 + y^2 = 9", Coordinates::Plane, ""),
        ("y < x", Coordinates::Plane, ""),
        ("a = x", Coordinates::Plane, ""),
        ("a = x^2", Coordinates::Plane, ""),
        ("z = x y", Coordinates::Space, "x y"),
        ("x = y z", Coordinates::Space, "y z"),
        ("x y = z", Coordinates::Space, "x y"),
        ("x^2 + y^2 + z^2 = 9", Coordinates::Space, ""),
    ] {
        let formula = read_in(equation, coordinates).unwrap();
        assert_eq!(slopes(&formula).join(" "), letters, "{equation}");
        let listed = letters.split_whitespace().map(|l| format!("\"{l}\""));
        let listed = listed.collect::<Vec<_>>().join(",");
        assert!(
            formula
                .to_json()
                .contains(&format!("\"slopes\":[{listed}]"))
        );
        for variable in 0..3 {
            let known = variable < letters.split_whitespace().count();
            let found = derivative(&of(equation, coordinates), variable as u32, &|| false);
            assert_eq!(found.is_ok(), known, "{equation}, {variable}");
        }
    }
    let circle = of("x^2 + y^2 = 9", Coordinates::Plane);
    let (kind, message) = refused(derivative(&circle, 0, &|| false));
    assert_eq!(kind, ErrorKind::Expression);
    assert!(message.starts_with("There is a derivative for y = f(x)"));
}

#[test]
fn places_without_a_formula_are_counted_or_refused() {
    let d = derived("y = max(x, |x|)", 0);
    assert!(d.without_value > 0 && d.compared >= 8, "{d:?}");
    assert!(d.largest.is_some());
    let cbrt = of("y = cbrt x", Coordinates::Plane);
    let (kind, message) = refused(derivative(&cbrt, 0, &|| false));
    assert_eq!(kind, ErrorKind::Expression);
    assert_eq!(message, "No usable formula for this derivative.");
    // A formula without any value has no slope, whatever could be written down for it.
    for equation in ["y = sqrt(-1 - x^2)", "y = x/0", "y = ln(-1) x"] {
        let of = of(equation, Coordinates::Plane);
        let expected = (ErrorKind::Expression, "The formula has no value.".into());
        assert_eq!(refused(derivative(&of, 0, &|| false)), expected);
        assert_eq!(refused(simplify(&of, &|| false)), expected);
    }
    // Here only the shorter form tells it, which would be 1/0.
    for equation in [
        "y = 1/(x - x)",
        "y = sqrt(abs(x) - abs(x) - 1)",
        "y = ln(x) + log_2(x - x)",
    ] {
        let (kind, message) = refused(simplify(&of(equation, Coordinates::Plane), &|| false));
        assert_eq!(kind, ErrorKind::Expression, "{equation}");
        assert_eq!(message, "The formula has no value.", "{equation}");
    }
    // At a whole exponent this one has values.
    assert!(simplify(&of("y = (-1)^a x", Coordinates::Plane), &|| false).is_ok());
    // Too few points say nothing.
    // Values below the smallest number are 0 in both methods, whatever the formula says.
    for equation in ["y = e^(-10^9 - x^2)", "y = e^(-e^(x^2 + 100))"] {
        let d = derived(equation, 0);
        assert_eq!((d.compared, d.largest), (0, None), "{equation}");
        assert!(d.to_json().ends_with("\"largest\":null}"));
    }
    // A slope of 0 is compared with 0, and says something.
    let d = derived("y = 5", 0);
    assert_eq!((d.compared, d.largest), (64, Some(0.0)));
    // Where rounding decides, nothing is compared: the sine of 1e300 has no correct digit.
    let d = derived("y = sin(e^(x + x))", 0);
    assert!(d.compared < 50 && d.largest.unwrap() < 1e-9, "{d:?}");
}

#[test]
fn refusals_have_a_kind_and_a_reason() {
    let plane = |equation| of(equation, Coordinates::Plane);
    let long = format!("y = {}", ["x"; 201].join("+"));
    let (kind, message) = refused(simplify(&plane(&long), &|| false));
    assert_eq!(kind, ErrorKind::TooLarge);
    assert_eq!(message, "The equation has 401 parts. This works up to 400.");
    assert_eq!(refused(derivative(&plane(&long), 0, &|| false)).1, message);
    let nested = format!("y = {}x{}", "max(1,".repeat(96), ")".repeat(96));
    let (kind, message) = refused(derivative(&plane(&nested), 0, &|| false));
    assert_eq!(kind, ErrorKind::TooLarge);
    assert!(
        message.starts_with("The derivative has ") && message.ends_with("The limit is 2000."),
        "{message}"
    );
    // This program uses names of this kind itself.
    for equation in ["y = \\mathrm{_pi} x", "y = \\mathrm{_a} x"] {
        assert!(read(equation).is_ok(), "{equation}");
        let message = "This equation cannot be written into a certificate.";
        let expected = (ErrorKind::Expression, message.to_string());
        assert_eq!(refused(simplify(&plane(equation), &|| false)), expected);
        assert_eq!(
            refused(derivative(&plane(equation), 0, &|| false)),
            expected
        );
    }
    for (equation, kind) in [
        ("", ErrorKind::Empty),
        ("x +", ErrorKind::Syntax),
        ("x + 1", ErrorKind::Expression),
    ] {
        assert_eq!(refused(simplify(&plane(equation), &|| false)).0, kind);
        assert_eq!(refused(derivative(&plane(equation), 0, &|| false)).0, kind);
        let as_read = encode_error(&read(equation).unwrap_err());
        assert_eq!(answer(&request(10, 0, 0, equation)), as_read);
    }
}

#[test]
fn a_request_that_nobody_wants_any_more_ends() {
    let equation = "y = (x^2+1)^2 - (x^2-1)^2";
    assert_eq!(
        simplify(&of(equation, Coordinates::Plane), &|| true),
        Ok(None)
    );
    assert_eq!(
        derivative(&of(equation, Coordinates::Plane), 0, &|| true),
        Ok(None)
    );
    for limit in [2, 50, 200] {
        let asked = std::cell::Cell::new(0);
        let stopped = || {
            asked.set(asked.get() + 1);
            asked.get() >= limit
        };
        assert_eq!(
            simplify(&of(equation, Coordinates::Plane), &stopped),
            Ok(None)
        );
        assert_eq!(asked.get(), limit, "it goes on after the answer");
        let bytes = request(10, 0, 0, equation);
        assert_eq!(answer_unless(&bytes, &|| true, &|_| {}), None);
    }
}

#[test]
fn answers_are_json_behind_two_words() {
    let bytes = answer(&request(10, 0, 0, "y = 1/x - 1/x"));
    assert_eq!(bytes[..8], [LAYOUT.to_le_bytes(), [0; 4]].concat());
    let text = std::str::from_utf8(&bytes[8..]).unwrap();
    assert_eq!(text, simplified("y = 1/x - 1/x").to_json());
    let condition = r#""conditions":[["row",["name","x",null],["sign","≠"],["number","0"]]]"#;
    assert!(text.contains(condition), "{text}");
    let bytes = answer(&request(11, 1, 1, "z = x y^2"));
    let text = std::str::from_utf8(&bytes[8..]).unwrap();
    assert_eq!(text, derived("z = x y^2", 1).to_json());
}

/// The longest requests that the limits allow. In a release build the slowest, the last one, took 2 s on a laptop.
#[test]
fn the_limits_end_every_search_in_seconds() {
    let join = |n: usize, sign: &str, part: &dyn Fn(usize) -> String| {
        let parts: Vec<String> = (0..n).map(part).collect();
        format!("y = {}", parts.join(sign))
    };
    let nest = |n: usize, f: &str| format!("y = {}x{}", f.repeat(n), ")".repeat(n));
    let letters = ["a", "b", "c", "d", "f", "g", "h"];
    for equation in [
        join(200, " ", &|_| "x".into()),
        join(57, "+", &|i| format!("{}x{}", i % 7 + 1, letters[i % 7])),
        join(40, "+", &|i| format!("{}x^{}", i % 7 + 1, i % 5)),
        join(24, "", &|i| format!("(x+{i})")),
        join(90, "+", &|_| "0x".into()),
        nest(5, "tan("),
        nest(5, "cosh("),
        nest(96, "max(1,"),
        nest(60, "sin("),
        format!("y = {}x{}", "min(".repeat(98), ",x)/x".repeat(98)),
    ] {
        let start = std::time::Instant::now();
        let s = simplified(&equation);
        check(&s.certificate).unwrap();
        let json = s.to_json().len();
        let _ = derivative(&of(&equation, Coordinates::Plane), 0, &|| false);
        let took = start.elapsed().as_secs_f64();
        assert!(json < 5_000_000, "{json} bytes for {equation}");
        // Ten times what it takes without optimisation here, for a slow computer that does other work.
        let most = if cfg!(debug_assertions) { 60.0 } else { 6.0 };
        assert!(took < most, "{took} s for {equation}");
    }
}

#[test]
fn expressions_of_the_data_sets_never_fail() {
    let mut generator = DatasetGenerator::new(DatasetGenConfig {
        seed: 20_270_101,
        num_points: 4,
        ..DatasetGenConfig::default()
    });
    let mut changed = 0;
    for sample in generator.gen_batch(300) {
        let equation = format!("{} = 0", written(&sample.expr).text);
        let s = simplified(&equation);
        assert!(s.text.is_some(), "{equation} -> {}", s.written.text);
        let (before, after) = (&s.certificate.original, &s.certificate.optimized);
        assert!(after.node_count() <= before.node_count(), "{equation}");
        changed += s.changed as u32;
    }
    assert!(changed > 30, "{changed}");
}

const NAMES: [&str; 5] = ["x", "y", "z", "a", "t"];

/// Points at which a formula that is said to have no value is looked at again.
const EXTRA_POINTS: usize = 300;

fn random(rng: &mut SplitMix64, letters: &[&str], depth: usize) -> Expr {
    if depth == 0 || rng.gen_range_usize(7) == 0 {
        return match rng.gen_range_usize(8) {
            0 | 1 => Expr::int(rng.gen_range_i64(-4, 9)),
            2 => Expr::num(rng.gen_range_i64(-30, 30) as f64 / 10.0),
            3 => {
                let third = Expr::div(Expr::int(1), Expr::int(3));
                let all = [Expr::num(std::f64::consts::PI), Expr::num(0.375), third];
                all[rng.gen_range_usize(3)].clone()
            }
            _ => Expr::var(letters[rng.gen_range_usize(letters.len())]),
        };
    }
    let a = random(rng, letters, depth - 1);
    use BinOp::{Add, Div, Max, Min, Mul, Pow, Sub};
    const OPS: [BinOp; 15] = [
        Add, Add, Add, Sub, Sub, Sub, Mul, Mul, Mul, Mul, Div, Div, Pow, Min, Max,
    ];
    match rng.gen_range_usize(25) {
        0 => Expr::neg(a),
        1 => Expr::unary(UnaryOp::Sin, a),
        2 => Expr::unary(UnaryOp::Cos, a),
        3 => Expr::unary(UnaryOp::Exp, a),
        4 => Expr::unary(UnaryOp::Ln, a),
        5 => Expr::unary(UnaryOp::Sqrt, a),
        6 => Expr::unary(UnaryOp::Abs, a),
        7 => Expr::pow(a, Expr::int(rng.gen_range_i64(-3, 4))),
        // Parts that disappear.
        8 => Expr::sub(a.clone(), a),
        9 => Expr::mul(a, Expr::int(0)),
        n => Expr::binary(OPS[n - 10], a, random(rng, letters, depth - 1)),
    }
}

/// The function of an equation with a letter alone on one side.
fn function(f: &Formula) -> Expr {
    let e = &f.reading.expr;
    match (&f.reading.statement, e) {
        (Statement::Function { .. }, _) => e.clone(),
        (_, Expr::Binary(BinOp::Sub, l, r)) => match &**l {
            Expr::Var(v) if !r.free_vars().contains(v) => (**r).clone(),
            _ => (**l).clone(),
        },
        _ => unreachable!(),
    }
}

fn all_hold(all: &[Condition], point: &[f64]) -> bool {
    all.iter().all(|c| {
        let v = Tape::compile(&c.of, &NAMES).eval_scalar(point);
        match c.must {
            Must::NotZero => v != 0.0 && !v.is_nan(),
            Must::Positive => v > 0.0,
            Must::NotNegative => v >= 0.0,
        }
    })
}

/// Every part has a value, which the value of the whole does not say: min(1/0, 1) is computed as 1.
fn defined(e: &Expr, point: &[f64]) -> bool {
    let whole = Tape::compile(e, &NAMES).eval_scalar(point).is_finite();
    whole
        && match e {
            Expr::Num(_) | Expr::Var(_) => true,
            Expr::Unary(_, a) => defined(a, point),
            Expr::Binary(_, a, b) => defined(a, point) && defined(b, point),
        }
}

/// The second function has a value where the first certainly has none. The enclosure of a power such as x^a says
/// nothing at x = -2, a = 2; there the computed values decide.
fn gained([first, second]: [&Expr; 2], known: Domain, point: &[f64]) -> bool {
    known == Domain::Everywhere
        || known == Domain::Unknown && defined(second, point) && !defined(first, point)
}

/// Random equations at random points. The original, its simplified form and its derivative are read from their
/// texts, as the page would do. The two first are compared by enclosures that contain the exact values, so a
/// difference is no question of rounding; the third with a difference quotient. Where the original has no value
/// and the result has one, a condition must say so.
#[test]
fn random_equations_keep_their_values_and_have_the_slopes_of_a_difference_quotient() {
    let scale = std::env::var("CARTESIAN_TEST_SCALE");
    let scale: usize = scale.ok().and_then(|s| s.parse().ok()).unwrap_or(1);
    let cases = scale * if cfg!(debug_assertions) { 300 } else { 3000 };
    let mut rng = SplitMix64::new(0x0051_07E5);
    let (mut same, mut gaps, mut slope_points, mut refused, mut untyped) = (0, 0, 0, 0, 0);
    let mut valueless = 0;
    for i in 0..cases {
        let (coordinates, letters): (_, &[&str]) = match i % 3 {
            0 => (Coordinates::Space, &["x", "y", "a"]),
            _ => (Coordinates::Plane, &["x", "a", "x", "t", "x"]),
        };
        let e = written(&random(&mut rng, letters, 2 + i % 4)).text;
        let equation = match i % 3 {
            0 => format!("z = {e}"),
            1 => format!("y = {e}"),
            _ => {
                let other = random(&mut rng, &["x", "y", "a"], 2);
                format!("{e} = {}", written(&other).text)
            }
        };
        let Ok(before) = read_in(&equation, coordinates) else {
            continue;
        };
        let request = of(&equation, coordinates);
        // Half of them have whole coordinates: only there something is exactly 0, and a letter in an exponent whole.
        let points: Vec<Vec<f64>> = (0..16)
            .map(|k| {
                let mut coordinate = || match k % 2 {
                    0 => (rng.next_f64() - 0.5) * 6.0,
                    _ => rng.gen_range_i64(-3, 3) as f64,
                };
                (0..5).map(|_| coordinate()).collect()
            })
            .collect();
        let enclosure = |tape: &Tape, point: &[f64]| {
            let at: Vec<Interval> = point.iter().map(|v| Interval::point(*v)).collect();
            let (range, _, domain) = tape.eval_interval_decorated(&at);
            (range, domain)
        };
        let s = match simplify(&request, &|| false) {
            Ok(s) => s.unwrap(),
            // Said only of a formula that has a value at none of the points.
            Err(e) => {
                assert_eq!(e.message, "The formula has no value.", "{equation}");
                let tape = Tape::compile(&before.difference, &NAMES);
                for point in &points {
                    let (_, domain) = enclosure(&tape, point);
                    assert_ne!(domain, Domain::Everywhere, "{equation} at {point:?}");
                }
                // More points, near and far, each with a value of its own for every part of both sides.
                let mut more = SplitMix64::new(i as u64 + 1);
                for k in 0..EXTRA_POINTS {
                    let size = [0.1, 5.0, 100.0][k % 3];
                    let point: Vec<f64> = (0..NAMES.len())
                        .map(|_| match k % 2 {
                            0 => more.gen_range_i64(-5, 5) as f64,
                            _ => (more.next_f64() - 0.5) * 2.0 * size,
                        })
                        .collect();
                    let all = defined(&before.reading.expr, &point);
                    assert!(!all, "{equation} at {point:?}");
                }
                valueless += 1;
                continue;
            }
        };
        check(&s.certificate).unwrap();
        if let Some(text) = &s.text {
            let after = read_in(text, coordinates).unwrap();
            let is_function =
                |f: &Formula| matches!(f.reading.statement, Statement::Function { .. });
            let functions = is_function(&before) && is_function(&after);
            // The difference has x in place of the argument of a function.
            let sides = [&before, &after].map(|f| match functions {
                true => &f.reading.expr,
                false => &f.difference,
            });
            let pair = sides.map(|e| Tape::compile(e, &NAMES));
            // `f = x` becomes `x = f`, which turns the sign.
            let left = |text: &str| text.split(" = ").next().unwrap().to_string();
            let equation_of_letter =
                before.reading.statement == Statement::Equation && !s.difference;
            let turned = equation_of_letter && left(text) != left(&before.reading.text);
            for point in &points {
                let [(a, in_a), (b, in_b)] = [0, 1].map(|k| enclosure(&pair[k], point));
                let a = if turned { a.neg() } else { a };
                match (in_a, in_b) {
                    (Domain::Everywhere, Domain::Everywhere) => {
                        let meet = a.lo <= b.hi && b.lo <= a.hi;
                        assert!(meet, "{equation} -> {text} at {point:?}");
                        same += 1;
                    }
                    (Domain::Nowhere, known) if gained(sides, known, point) => {
                        let hold = all_hold(&s.conditions, point);
                        assert!(!hold, "{equation} -> {text} at {point:?}: no condition");
                        gaps += 1;
                    }
                    (Domain::Everywhere, Domain::Nowhere) => {
                        panic!("{equation} -> {text} has no value at {point:?}")
                    }
                    _ => {}
                }
            }
        } else {
            untyped += 1;
        }
        for (variable, letter) in slopes(&before).iter().enumerate() {
            let d = match derivative(&request, variable as u32, &|| false) {
                Ok(d) => d.unwrap(),
                Err(e) => {
                    assert!(
                        matches!(e.kind, ErrorKind::Expression | ErrorKind::TooLarge),
                        "{equation}: {}",
                        e.message
                    );
                    refused += 1;
                    continue;
                }
            };
            assert!(d.largest.is_none_or(|l| l < 1e-8), "{equation}: {d:?}");
            let Some(text) = &d.text else {
                untyped += 1;
                continue;
            };
            let after = read_in(text, coordinates).unwrap();
            let sides = [&before, &after].map(function);
            let pair = [&sides[0], &sides[1]].map(|e| Tape::compile(e, &NAMES));
            let by = NAMES.iter().position(|n| n == letter).unwrap();
            for point in &points {
                let (range, in_f) = enclosure(&pair[0], point);
                let slope = pair[1].eval_scalar(point);
                let in_slope = enclosure(&pair[1], point).1;
                if in_f == Domain::Nowhere && gained([&sides[0], &sides[1]], in_slope, point) {
                    let hold = all_hold(&d.conditions, point);
                    assert!(!hold, "{equation} -> {text} at {point:?}: no condition");
                }
                let value = |step: f64| {
                    let mut at = point.clone();
                    at[by] += step;
                    pair[0].eval_scalar(&at)
                };
                let quotient = |h: f64| (value(h) - value(-h)) / (2.0 * h);
                let (wide, narrow) = (quotient(1e-4), quotient(1e-5));
                let size = 1.0 + wide.abs() + value(0.0).abs();
                // A difference of two numbers that are mostly rounding can be 0 for every step.
                let sharp = range.width() <= 1e-9 * size;
                // At a kink, as whole numbers meet, both sides have slopes of their own.
                let bend = (value(1e-5) + value(-1e-5) - 2.0 * value(0.0)) / 1e-5;
                let steady = sharp
                    && (wide - narrow).abs() <= 1e-5 * size
                    && bend.abs() <= 1e-4 * size
                    && size < 1e4;
                if in_f == Domain::Everywhere && steady && slope.is_finite() {
                    let error = (slope - wide).abs();
                    assert!(
                        error < 1e-4 * size,
                        "{equation} -> {text} at {point:?}: {slope} and {wide}"
                    );
                    slope_points += 1;
                }
            }
        }
    }
    let counts = (same, gaps, slope_points, refused, untyped);
    println!("compared, without a value before, slopes, refused, cannot be typed: {counts:?}");
    assert!(
        same > 5 * cases && gaps > cases / 20 && slope_points > 5 * cases,
        "{counts:?}"
    );
    assert!(refused < cases / 20 && untyped <= cases / 50, "{counts:?}");
    // About one in nine of such formulas has no value anywhere: 33 of 300, give or take 6, or 333 of 3000.
    println!("without a value anywhere: {valueless} of {cases}");
    assert!(valueless > 0 && valueless < cases / 6, "{valueless}");
}
