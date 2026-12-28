//! The reader `abscissa::notation`: expected trees, round trips, agreement with `parse_expr`, messages,
//! limits, random input, and numerical agreement of the rewritten functions with the standard library.
//! Their enclosures are tested in `engines/ordinate/tests/notation_enclosure.rs`.

use abscissa::notation::{MAX_CHARS, MAX_DEPTH, Notation, Reading, Relation, Statement, read, read_with_names};
use abscissa::{BinOp, Expr, SplitMix64, Tape, UnaryOp, differentiate, parse_expr, parse_implicit, parse_latex};
use Notation::{Latex, Text};

/// Random cases: `n` in an optimised build, a tenth without optimisation, times `CARTESIAN_TEST_SCALE`.
fn cases(n: usize) -> usize {
    let scale = std::env::var("CARTESIAN_TEST_SCALE").ok().and_then(|s| s.parse().ok()).unwrap_or(1);
    scale * if cfg!(debug_assertions) { n / 10 } else { n }
}

/// Input, and the expression in the language of `parse_implicit`. `E` stands for Euler's number.
const TEXT: &[(&str, &str)] = &[
    // Products without a sign
    ("2x", "2*x"),
    ("2 x", "2*x"),
    ("2(x+1)", "2*(x+1)"),
    ("(x+1)(x-1)", "(x+1)*(x-1)"),
    ("(x+1)x", "(x+1)*x"),
    ("x(x+1)", "x*(x+1)"),
    ("xy", "x*y"),
    ("xyz", "x*y*z"),
    ("2xy^2", "2*x*y^2"),
    ("x^2y", "x^2*y"),
    ("a b c", "a*b*c"),
    ("2ab", "2*a*b"),
    ("a(b+c)d", "a*(b+c)*d"),
    ("3x+2y-1", "3*x+2*y-1"),
    ("-2x", "-2*x"),
    ("-xy", "(-x)*y"),
    ("-3x^2", "-3*x^2"),
    ("1/2x", "1/2*x"),
    ("x/2y", "x/2*y"),
    ("1/(2x)", "1/(2*x)"),
    ("(1/2)x", "1/2*x"),
    ("x 2", "x*2"),
    ("(x+1)2", "(x+1)*2"),
    ("2.5x", "2.5*x"),
    (".5x", "0.5*x"),
    ("2.x", "2*x"),
    ("2e^x", "2*exp(x)"),
    ("2e3", "2000"),
    ("2E-3x", "0.002*x"),
    ("2ex", "2*E*x"),
    ("[x+1]{x-1}", "(x+1)*(x-1)"),
    ("2(x)(y)", "2*x*y"),
    // Signs and powers
    ("-x^2", "-(x^2)"),
    ("-3^2", "-(3^2)"),
    ("(-3)^2", "(-3)^2"),
    ("--x", "--x"),
    ("+x", "x"),
    ("x - -3", "x - -3"),
    ("x*-y", "x*-y"),
    ("2^-x", "2^(-x)"),
    ("2^-3", "2^(-3)"),
    ("x^2^3", "x^(2^3)"),
    ("x**2", "x^2"),
    ("(x^2)^3", "(x^2)^3"),
    ("2^3x", "2^3*x"),
    ("x^{10}", "x^10"),
    ("x^(1/2)", "x^(1/2)"),
    ("a-(b-c)", "a-(b-c)"),
    ("a/(b/c)", "a/(b/c)"),
    ("a/b/c", "a/b/c"),
    // Functions
    ("sin x", "sin(x)"),
    ("sin2x", "sin(2*x)"),
    ("sin 2x", "sin(2*x)"),
    ("sin(2x)", "sin(2*x)"),
    ("sinx", "sin(x)"),
    ("Sin(x)", "sin(x)"),
    ("SIN x", "sin(x)"),
    ("sin 2x + 1", "sin(2*x) + 1"),
    ("sin 2πx", "sin(2*pi*x)"),
    ("sin x y", "sin(x*y)"),
    ("sin(x)y", "sin(x)*y"),
    ("sin(x)(y)", "sin(x)*y"),
    ("sin x * y", "sin(x)*y"),
    ("sin x/2", "sin(x)/2"),
    ("sin(x)/2", "sin(x)/2"),
    ("sin x^2", "sin(x^2)"),
    ("sin(x)^2", "sin(x)^2"),
    ("sin^2 x", "sin(x)^2"),
    ("sin^2(x)", "sin(x)^2"),
    ("sin^2x", "sin(x)^2"),
    ("sin^2 2x", "sin(2*x)^2"),
    ("sin^(n)(x)", "sin(x)^n"),
    ("cos^3 x sin x", "cos(x)^3*sin(x)"),
    ("sin x cos x", "sin(x)*cos(x)"),
    ("x sin x cos x", "x*sin(x)*cos(x)"),
    ("xsinx", "x*sin(x)"),
    ("2 sin x", "2*sin(x)"),
    ("sin cos x", "sin(cos(x))"),
    ("sin 2 cos x", "sin(2)*cos(x)"),
    ("sin -x", "sin(-x)"),
    ("sin -3x", "sin(-3*x)"),
    ("sin 2(x+1)", "sin(2*(x+1))"),
    ("sin (x+1)(x-1)", "sin(x+1)*(x-1)"),
    ("sin|x|", "sin(abs(x))"),
    ("ln|x|y", "ln(abs(x))*y"),
    ("sin√x", "sin(sqrt(x))"),
    ("exp x", "exp(x)"),
    ("exp(-x^2)", "exp(-(x^2))"),
    ("ln 2x", "ln(2*x)"),
    ("log x", "ln(x)"),
    ("log(x)", "ln(x)"),
    ("log_2 x", "ln(x)/ln(2)"),
    ("log_2(x)", "ln(x)/ln(2)"),
    ("log_2x", "ln(x)/ln(2)"),
    ("log_10(x)", "ln(x)/ln(10)"),
    ("log_ax", "ln(x)/ln(a)"),
    ("log_(a+1)(x)", "ln(x)/ln(a+1)"),
    ("log₂x", "ln(x)/ln(2)"),
    ("log2(x)", "ln(x)/ln(2)"),
    ("log10(x)", "ln(x)/ln(10)"),
    ("lg x", "ln(x)/ln(10)"),
    ("log_2^3(x)", "(ln(x)/ln(2))^3"),
    ("tan x", "sin(x)/cos(x)"),
    ("tan 2x", "sin(2*x)/cos(2*x)"),
    ("tan^2 x", "(sin(x)/cos(x))^2"),
    ("x tan x", "x*(sin(x)/cos(x))"),
    ("cot x", "cos(x)/sin(x)"),
    ("sec x", "1/cos(x)"),
    ("csc x", "1/sin(x)"),
    ("cosec x", "1/sin(x)"),
    ("sinh x", "(exp(x)-exp(-x))/2"),
    ("cosh x", "(exp(x)+exp(-x))/2"),
    ("tanh x", "1-2/(exp(2*x)+1)"),
    ("coth x", "1+2/(exp(2*x)-1)"),
    ("sech x", "2/(exp(x)+exp(-x))"),
    ("csch x", "2/(exp(x)-exp(-x))"),
    ("tanh^2 x", "(1-2/(exp(2*x)+1))^2"),
    ("min(x, y)", "min(x, y)"),
    ("max(x,y,2)", "max(max(x,y),2)"),
    ("sq(x)", "sq(x)"),
    ("neg(x)", "neg(x)"),
    ("sq x", "s*q*x"),
    ("abs x", "abs(x)"),
    // Roots
    ("sqrt x", "sqrt(x)"),
    ("sqrt(x+1)", "sqrt(x+1)"),
    ("sqrt 2x", "sqrt(2)*x"),
    ("√x", "sqrt(x)"),
    ("√(x+1)", "sqrt(x+1)"),
    ("√2 x", "sqrt(2)*x"),
    ("√x^2", "sqrt(x^2)"),
    ("√(x)^2", "sqrt(x)^2"),
    ("∛x", "max(x,0)^(1/3)-max(-x,0)^(1/3)"),
    ("cbrt(x)", "max(x,0)^(1/3)-max(-x,0)^(1/3)"),
    ("root_5(x)", "max(x,0)^(1/5)-max(-x,0)^(1/5)"),
    ("∜x", "sqrt(sqrt(x))"),
    ("root_6(x)", "x^(1/6)"),
    // Absolute value
    ("|x|", "abs(x)"),
    ("2|x|", "2*abs(x)"),
    ("|x||y|", "abs(x)*abs(y)"),
    ("||x|-1|", "abs(abs(x)-1)"),
    ("|x|y|z|", "abs(x)*y*abs(z)"),
    ("|x|^2", "abs(x)^2"),
    ("|(x+|y|)|", "abs(x+abs(y))"),
    ("|sin|x||", "abs(sin(abs(x)))"),
    // Names and constants
    ("alpha x", "alpha*x"),
    ("αx", "alpha*x"),
    ("betagamma", "beta*gamma"),
    ("ωt", "omega*t"),
    ("omegat", "omega*t"),
    ("Δx", "Delta*x"),
    ("ϕ + φ", "phi + phi"),
    ("x_1", "x_1"),
    ("x_1y", "x_1*y"),
    ("x_{12}y", "x_12*y"),
    ("x₁²", "x_1^2"),
    ("v_max t", "v_max*t"),
    ("α_0", "alpha_0"),
    ("x1", "x1"),
    ("xy1", "x*y1"),
    ("e", "E"),
    ("e^x", "exp(x)"),
    ("e^2x", "exp(2)*x"),
    ("e^(2x)", "exp(2*x)"),
    ("e^-x^2", "exp(-(x^2))"),
    ("xe^x", "x*exp(x)"),
    ("e_1", "e_1"),
    ("pi x", "pi*x"),
    ("2π", "2*pi"),
    ("pix", "pi*x"),
    ("speed", "s*p*E*E*d"),
    // Unicode signs
    ("x − 1", "x - 1"),
    ("x × y · z ⋅ 2", "x*y*z*2"),
    ("x ÷ 2", "x/2"),
    ("x²", "x^2"),
    ("x³+x²", "x^3+x^2"),
    ("x¹²", "x^12"),
    ("x⁻²", "x^(-2)"),
    ("sin²x", "sin(x)^2"),
    ("(x+1)²(x−1)", "(x+1)^2*(x-1)"),
    ("２ｘ＋１", "2*x+1"),
    ("2\u{a0}x", "2*x"),
];

const LATEX: &[(&str, &str)] = &[
    (r"x^2", "x^2"),
    (r"x^{10}", "x^10"),
    (r"2x\left(x+1\right)", "2*x*(x+1)"),
    (r"\frac{1}{2}x", "1/2*x"),
    (r"\frac12x", "1/2*x"),
    (r"\frac x2", "x/2"),
    (r"\dfrac{x+1}{x-1}", "(x+1)/(x-1)"),
    (r"x^\frac12", "x^(1/2)"),
    (r"\sin x", "sin(x)"),
    (r"\sin\left(2x\right)", "sin(2*x)"),
    (r"\sin 2x", "sin(2*x)"),
    (r"\sin{2x}y", "sin(2*x)*y"),
    (r"\sin^{2}x", "sin(x)^2"),
    (r"\sin^2\left(x\right)", "sin(x)^2"),
    (r"\sin\frac{x}{2}", "sin(x/2)"),
    (r"\tan x", "sin(x)/cos(x)"),
    (r"\operatorname{sech}\left(x\right)", "2/(exp(x)+exp(-x))"),
    (r"\ln\left|x\right|", "ln(abs(x))"),
    (r"\log_{10}\left(x\right)", "ln(x)/ln(10)"),
    (r"\log_2 x", "ln(x)/ln(2)"),
    (r"\exponentialE^{-x^{2}}", "exp(-(x^2))"),
    (r"\mathrm{e}^{x}", "exp(x)"),
    (r"e^{i}", "exp(i)"),
    (r"\sqrt{x^2+1}", "sqrt(x^2+1)"),
    (r"\sqrt2x", "sqrt(2)*x"),
    (r"\sqrt x^2", "sqrt(x)^2"),
    (r"\sqrt[3]{x}", "max(x,0)^(1/3)-max(-x,0)^(1/3)"),
    (r"\sqrt[10]{x}", "x^(1/10)"),
    (r"\left|x\right|", "abs(x)"),
    (r"|x|", "abs(x)"),
    (r"\lvert x\rvert", "abs(x)"),
    (r"\left\vert x\right\vert", "abs(x)"),
    (r"2\cdot3", "2*3"),
    (r"x\times y\div2", "x*y/2"),
    (r"3\times 10^{-7}x", "3e-7*x"),
    (r"3{,}5x", "3.5*x"),
    (r"\alpha_{1}x_{12}", "alpha_1*x_12"),
    (r"\varphi", "phi"),
    (r"x_{\mathrm{max}}", "x_max"),
    (r"\mathrm{dq}^2", "dq^2"),
    (r"\pi r^2", "pi*r^2"),
    (r"xi", "x*i"),
    (r"\xi", "xi"),
    (r"x\,y\;z\quad t", "x*y*z*t"),
    (r"\min\left(x,y\right)", "min(x,y)"),
    (r"\max\left\{x,y\right\}", "max(x,y)"),
    (r"-\frac{x}{2}", "-(x/2)"),
    (r"$x+1$", "x+1"),
    (r"x²", "x^2"),
];

fn expected(source: &str) -> Expr {
    let source = source.replace('E', "2.718281828459045");
    parse_implicit(&source).unwrap_or_else(|e| panic!("{source}: {e}"))
}

/// `sq(a)` and `a^2` are written alike.
fn without_sq(e: &Expr) -> Expr {
    match e {
        Expr::Unary(UnaryOp::Square, a) => Expr::pow(without_sq(a), Expr::int(2)),
        Expr::Unary(op, a) => Expr::unary(*op, without_sq(a)),
        Expr::Binary(op, l, r) => Expr::binary(*op, without_sq(l), without_sq(r)),
        _ => e.clone(),
    }
}

/// Text and LaTeX of a reading give the same reading. False if the rendering exceeds a limit.
fn check_round_trip(input: &str, r: &Reading) -> bool {
    let names: Vec<&str> = r.parameters.iter().map(String::as_str).collect();
    let mut complete = true;
    for (text, notation) in [(&r.text, Text), (&r.latex, Latex)] {
        match read_with_names(text, notation, &names) {
            Ok(again) => {
                assert_eq!(without_sq(&again.expr), without_sq(&r.expr), "{input:?} was written {text:?}");
                assert_eq!(again.statement, r.statement, "{input:?} was written {text:?}");
                assert_eq!((&again.text, &again.latex), (&r.text, &r.latex), "{input:?}");
            }
            Err(e) => {
                assert!(e.message.contains("longer than") || e.message.contains("nested"), "{input:?} was written {text:?}: {e}");
                complete = false;
            }
        }
    }
    complete
}

#[test]
fn formulas_have_the_expected_tree_and_are_written_back() {
    let table = TEXT.iter().map(|c| (c, Text)).chain(LATEX.iter().map(|c| (c, Latex)));
    let mut count = 0;
    for ((input, tree), notation) in table {
        let r = read(input, notation).unwrap_or_else(|e| panic!("{input}: {e}"));
        assert_eq!(r.expr, expected(tree), "{input} was read as {}", r.text);
        assert_eq!(r.statement, Statement::Expression, "{input}");
        assert!(check_round_trip(input, &r));
        count += 1;
    }
    assert!(count >= 200, "{count} cases");
}

#[test]
fn statements_are_recognised() {
    let function = |name: &str, of: &str| Statement::Function { name: name.into(), of: of.into() };
    let inequality = Statement::Inequality;
    let cases = [
        ("y = 2x", Text, function("y", "x"), "2*x"),
        ("x^2 = y", Text, function("y", "x"), "x^2"),
        ("y = 3", Text, function("y", "x"), "3"),
        ("y = a sin(bt)", Text, function("y", "t"), "a*sin(b*t)"),
        ("y = sin(x - t)", Text, function("y", "x"), "sin(x-t)"),
        ("f(x) = x^2", Text, function("f", "x"), "x^2"),
        ("g(t) = 2t", Text, function("g", "t"), "2*t"),
        ("y(x) = x", Text, function("y", "x"), "x"),
        ("f_1(x) = x", Text, function("f_1", "x"), "x"),
        (r"y=\frac{1}{x}", Latex, function("y", "x"), "1/x"),
        (r"f\left(x\right)=\sqrt{x}", Latex, function("f", "x"), "sqrt(x)"),
        ("y = xy", Text, Statement::Equation, "y - x*y"),
        ("y = z", Text, Statement::Equation, "y - z"),
        ("x = y^2", Text, Statement::Equation, "x - y^2"),
        ("x² + y² = 9", Text, Statement::Equation, "x^2 + y^2 = 9"),
        ("(x^2+y^2-9)^2 = 0", Text, Statement::Equation, "(x^2+y^2-9)^2 = 0"),
        ("sin(xy) = cos x", Text, Statement::Equation, "sin(x*y) = cos(x)"),
        ("a(x) = 3", Text, Statement::Equation, "a*x - 3"),
        (r"x^{2}+y^{2}=9", Latex, Statement::Equation, "x^2 + y^2 = 9"),
        ("y < x^2", Text, inequality(Relation::Less), "y - x^2"),
        ("y ≤ x", Text, inequality(Relation::LessEqual), "y - x"),
        ("x^2+y^2 >= 1", Text, inequality(Relation::GreaterEqual), "x^2+y^2-1"),
        (r"y\gt x", Latex, inequality(Relation::Greater), "y - x"),
        (r"y\leq x", Latex, inequality(Relation::LessEqual), "y - x"),
        (r"\left|x\right|<1", Latex, inequality(Relation::Less), "abs(x)-1"),
    ];
    for (input, notation, statement, tree) in cases {
        let r = read(input, notation).unwrap_or_else(|e| panic!("{input}: {e}"));
        assert_eq!((&r.statement, &r.expr), (&statement, &expected(tree)), "{input}");
        assert!(check_round_trip(input, &r));
    }
    assert_eq!(read("f(x) = 2x", Text).unwrap().implicit(), expected("y = 2*x"));
    assert_eq!(read("x = 2y", Text).unwrap().implicit(), expected("x = 2*y"));
    assert_eq!(read("x < 2", Text).unwrap().implicit(), expected("x - 2"));
}

#[test]
fn readings_report_names_rewrites_and_renderings() {
    let r = read("y = a sin(omega t + φ) + tan x", Text).unwrap();
    assert_eq!(r.variables, ["x", "t"]);
    assert_eq!(r.parameters, ["a", "omega", "phi"]);
    assert_eq!(r.rewrites.len(), 1);
    assert_eq!((r.rewrites[0].function, r.rewrites[0].domain), ("tan(u)", "cos(u) not 0"));
    assert_eq!(r.text, "y = a*sin(omega*t + phi) + sin(x)/cos(x)");
    assert_eq!(
        r.latex,
        r"y = a \sin\left(\omega t + \phi\right) + \frac{\sin\left(x\right)}{\cos\left(x\right)}"
    );
    for (input, text, latex) in [
        ("1/2x", "(1/2)*x", r"\frac{1}{2} x"),
        ("2*1/2", "2*1/2", r"\frac{2 \cdot 1}{2}"),
        ("2(1/2)", "2*(1/2)", r"2 \cdot \frac{1}{2}"),
        ("f*(x+1)", "f*(x + 1)", r"f \cdot \left(x + 1\right)"),
        ("tanh^2 x", "tanh(x)^2", r"\tanh^{2}\left(x\right)"),
        ("cbrt x", "cbrt(x)", r"\sqrt[3]{x}"),
        ("root_5(x+1)", "root_5(x + 1)", r"\sqrt[5]{x + 1}"),
        ("-(3)", "-(3)", r"-\left(3\right)"),
        ("x - -3", "x - (-3)", r"x - \left(-3\right)"),
        ("1e-9x", "1e-9*x", r"1 \times 10^{-9} x"),
        ("v_max", "v_max", r"v_{\mathrm{max}}"),
        ("||x|-1|", "abs(abs(x) - 1)", r"\left|\left|x\right| - 1\right|"),
    ] {
        let r = read(input, Text).unwrap();
        assert_eq!((r.text.as_str(), r.latex.as_str()), (text, latex), "{input}");
        assert!(check_round_trip(input, &r));
    }
}

#[test]
fn ambiguous_input_gives_a_warning() {
    // Input, position of the only warning, part of its message.
    for (input, notation, position, message) in [
        ("1/2x", Text, 3, "denominator"),
        ("x/2y", Text, 3, "denominator"),
        ("1/2 sin x", Text, 4, "denominator"),
        ("sin x y", Text, 0, "whole product"),
        ("2 + sin x(x+1)", Text, 4, "whole product"),
        ("sin x/2", Text, 0, "division"),
        ("log x", Text, 0, "natural"),
        ("e^2x", Text, 1, "exponent"),
        ("x^2^3", Text, 1, "from the right"),
        ("x^(1/3)", Text, 1, "real root"),
        ("√2x", Text, 0, "one factor"),
        ("√x^2", Text, 0, "covering the power"),
        ("α + x2", Text, 4, "one name"),
        ("x 2", Text, 2, "For a power"),
        ("speed", Text, 0, "single letters"),
        ("f(x)", Text, 1, "times the bracket"),
        ("X^2", Text, 0, "parameter"),
        ("r = 2", Text, 0, "none of the coordinates"),
        (r"\frac{dy}{dx}", Latex, 0, "derivative"),
        (r"{x+1}y", Latex, 0, "not printed"),
        (r"1{,}000", Latex, 0, "decimal comma"),
    ] {
        let r = read(input, notation).unwrap();
        assert_eq!(r.warnings.len(), 1, "{input}: {:?}", r.warnings);
        assert_eq!(r.warnings[0].position, position, "{input}");
        assert!(r.warnings[0].message.contains(message), "{input}: {}", r.warnings[0].message);
    }
    for input in [
        "2x", "sin 2x", "sin(x) y", "sin(x)/2", "sin 2πx", "e^(2x)", "e^-x^2", "xyz", "x_1", "ln x", "(1/2)x", "1/(2x)",
        "x^2y", "2sin x cos x", "√(2)x", "8^(1/3)", "x^(1/2)", "ab", "a(x+1)", "y = 2e^x",
    ] {
        assert_eq!(read(input, Text).unwrap().warnings, [], "{input}");
    }
    assert_eq!(read(r"\frac{1}{2}x+e^2x+\log_2x", Latex).unwrap().warnings, []);
}

#[test]
fn errors_name_the_place_and_a_remedy() {
    // Input, position in characters, part of the message, part of the suggestion.
    for (input, notation, position, message, suggestion) in [
        ("", Text, 0, "empty", "y = x^2"),
        ("  ", Text, 0, "empty", "y = x^2"),
        ("x +", Text, 3, "ends", "last sign"),
        ("π² + * x", Text, 5, "missing before this sign", "one sign"),
        ("(x+1", Text, 0, "not closed", "Add"),
        ("2 + |x", Text, 4, "not closed", "Add"),
        ("x+1)", Text, 3, "no opening", "Remove"),
        ("(x+1]", Text, 4, "does not match", "same kind"),
        ("x()", Text, 1, "empty", "between"),
        ("sin", Text, 0, "sin has no argument", "sin(x)"),
        ("sin + x", Text, 0, "sin has no argument", "sin(x)"),
        ("√", Text, 0, "no argument", "sqrt(x+1)"),
        ("sin^-1 x", Text, 4, "inverse function or 1/sin(x)", "1/sin(x)"),
        ("sin⁻¹x", Text, 3, "inverse function or 1/sin(x)", "1/sin(x)"),
        ("arctan(x)", Text, 0, "arctan is not available", "x = tan(y)"),
        ("atan x", Text, 0, "atan is not available", "a*tan(x)"),
        ("floor(x)", Text, 0, "floor is not known", "Known are"),
        ("min x", Text, 0, "brackets", "min(a, b)"),
        ("max(x)", Text, 0, "two arguments", "max(a, b)"),
        ("2 3", Text, 2, "Two numbers", "2*3"),
        ("1.2.3", Text, 3, "Two numbers", "2*3"),
        ("3,5", Text, 1, "comma", "3.5"),
        ("sin(x, y)", Text, 5, "comma", "point"),
        ("0 < x < 1", Text, 6, "more than one relation", "one relation"),
        ("x = y = z", Text, 6, "more than one relation", "one relation"),
        ("x == 2", Text, 2, "Two equals signs", "one equals sign"),
        ("= 2", Text, 0, "One side", "both sides"),
        ("x <", Text, 3, "ends", "Complete"),
        ("(x = 2)", Text, 3, "inside a bracket", "Close"),
        ("x!", Text, 1, "Factorials", "product"),
        ("f'(x)", Text, 1, "Derivatives", "resulting"),
        ("x ≠ 1", Text, 2, "relation", "<="),
        ("30°", Text, 2, "degree", "pi/180"),
        ("αβ\u{1F600}", Text, 2, "U+1F600", "Use"),
        (r"\sin x", Text, 0, "backslash", "sin(x)"),
        ("^2", Text, 0, "exponent", "x^2"),
        ("_1", Text, 0, "index", "x_1"),
        ("x_", Text, 0, "index", "x_1"),
        ("x_1_2", Text, 3, "two indices", "a_12"),
        ("1e999", Text, 0, "too large", "1.7e308"),
        ("1.00000000000000000001", Text, 0, "more digits", "Write 1.0"),
        ("log_1(x)", Text, 0, "base of a logarithm", "log_2(x)"),
        ("root_1(x)", Text, 0, "index of a root", "x^(1/a)"),
        (r"x^10", Latex, 3, "Two numbers", "x^{10}"),
        (r"x^{2}^{3}", Latex, 5, "Two exponents", "(x^2)^3"),
        (r"\arcsin x", Latex, 0, "arcsin is not available", "x = sin(y)"),
        (r"\foo x", Latex, 0, r"\foo is not known", r"\frac"),
        (r"\frac{x}", Latex, 8, "ends", "Complete"),
        (r"\frac{\placeholder{}}{2}", Latex, 6, "empty box", "Fill"),
        (r"\int x", Latex, 0, "integrals", "resulting"),
        (r"\operatorname{erf}(x)", Latex, 0, "erf is not a known function", "Known are"),
        (r"x^2_1", Latex, 3, "index", "x_1^2"),
        (r"x\\y", Latex, 1, "command", "without line breaks"),
    ] {
        let e = read(input, notation).expect_err(input);
        assert_eq!(e.position, position, "{input}: {e}");
        assert!(e.message.contains(message) && e.suggestion.contains(suggestion), "{input}: {e}");
    }
}

#[test]
fn declared_names_are_not_split() {
    assert_eq!(read("dq", Text).unwrap().expr, expected("d*q"));
    let names = ["dq", "e", "omega0", "not valid", ""];
    let r = read_with_names("2dq e^x + dqx + omega0", Text, &names).unwrap();
    assert_eq!(r.expr, parse_expr("2*dq*e^x + d*q*x + omega0").unwrap());
    let r = read_with_names(r"\operatorname{dq}+dq", Latex, &names).unwrap();
    assert_eq!(r.expr, parse_expr("dq + dq").unwrap());
}

fn random_tree(rng: &mut SplitMix64, depth: usize) -> Expr {
    const NAMES: [&str; 8] = ["x", "y", "dq", "c_1", "theta", "_", "v_max", "a_1_2"];
    const UNARY: [UnaryOp; 8] = [
        UnaryOp::Neg, UnaryOp::Sin, UnaryOp::Cos, UnaryOp::Exp, UnaryOp::Ln, UnaryOp::Sqrt, UnaryOp::Abs, UnaryOp::Square,
    ];
    const BINARY: [BinOp; 7] = [BinOp::Add, BinOp::Sub, BinOp::Mul, BinOp::Div, BinOp::Pow, BinOp::Min, BinOp::Max];
    if depth == 0 || rng.gen_range_usize(8) == 0 {
        return match rng.gen_range_usize(5) {
            0 => Expr::int(rng.gen_range_i64(-5, 5)),
            1 => Expr::num((rng.next_f64() - 0.5) * 10f64.powi(rng.gen_range_i64(-25, 25) as i32)),
            2 => Expr::num([std::f64::consts::PI, -std::f64::consts::PI][rng.gen_range_usize(2)]),
            _ => Expr::var(NAMES[rng.gen_range_usize(8)]),
        };
    }
    if rng.gen_range_usize(3) == 0 {
        Expr::unary(UNARY[rng.gen_range_usize(8)], random_tree(rng, depth - 1))
    } else {
        Expr::binary(BINARY[rng.gen_range_usize(7)], random_tree(rng, depth - 1), random_tree(rng, depth - 1))
    }
}

/// A random sentence of the language of `parse_expr`, with superfluous brackets, signs and spaces.
fn random_source(rng: &mut SplitMix64, depth: usize, out: &mut String) {
    const LEAVES: [&str; 18] = [
        "x", "y", "dq", "c_1", "theta", "a1", "_u", "pi", "PI", "2", "0.5", ".5", "2.", "1e3", "1E-2", "1.e2", "xy", "x_1y",
    ];
    const CALLS: [&str; 9] = ["sin", "cos", "exp", "ln", "log", "sqrt", "abs", "sq", "neg"];
    let space = |rng: &mut SplitMix64, out: &mut String| out.push_str(["", "", " ", "\t"][rng.gen_range_usize(4)]);
    space(rng, out);
    if depth == 0 {
        out.push_str(LEAVES[rng.gen_range_usize(18)]);
    } else {
        match rng.gen_range_usize(8) {
            0 => {
                out.push(['-', '+'][rng.gen_range_usize(2)]);
                random_source(rng, depth - 1, out);
            }
            1 => {
                out.push('(');
                random_source(rng, depth - 1, out);
                out.push(')');
            }
            2 => {
                out.push_str(CALLS[rng.gen_range_usize(9)]);
                space(rng, out);
                out.push('(');
                random_source(rng, depth - 1, out);
                out.push(')');
            }
            3 => {
                out.push_str(["min(", "max("][rng.gen_range_usize(2)]);
                random_source(rng, depth - 1, out);
                out.push(',');
                random_source(rng, depth - 1, out);
                out.push(')');
            }
            _ => {
                random_source(rng, depth - 1, out);
                out.push(['+', '-', '*', '/', '^'][rng.gen_range_usize(5)]);
                random_source(rng, depth - 1, out);
            }
        }
    }
    space(rng, out);
}

#[test]
fn everything_that_parse_expr_accepts_is_read_alike() {
    let mut rng = SplitMix64::new(0x4E07);
    for case in 0..cases(60_000) {
        let mut source = String::new();
        if case % 2 == 0 {
            source = random_tree(&mut rng, 1 + case % 5).to_string();
        } else {
            random_source(&mut rng, 1 + case % 5, &mut source);
            if case % 3 == 0 {
                source.push('=');
                random_source(&mut rng, 2, &mut source);
            }
        }
        let tree = parse_implicit(&source).unwrap_or_else(|e| panic!("{source}: {e}"));
        let names = tree.free_vars();
        let names: Vec<&str> = names.iter().map(String::as_str).collect();
        let r = read_with_names(&source, Text, &names).unwrap_or_else(|e| panic!("{source}: {e}"));
        let same = if source.contains('=') && r.statement != Statement::Equation {
            // `y = f` and `f = y` give f.
            tree == r.implicit() || tree == Expr::sub(r.expr.clone(), Expr::var("y"))
        } else {
            tree == r.expr
        };
        assert!(same, "{source} was read as {}", r.text);
        check_round_trip(&source, &r);
    }
    // The LaTeX of the engine, which `parse_latex` reads.
    for case in 0..cases(20_000) {
        let latex = random_tree(&mut rng, 1 + case % 5).to_latex().unwrap();
        let r = read(&latex, Latex).unwrap_or_else(|e| panic!("{latex}: {e}"));
        assert_eq!(without_sq(&r.expr), without_sq(&parse_latex(&latex).unwrap()), "{latex}");
    }
}

/// All known differences. They are explained in `docs/METHODS.md`.
#[test]
fn differences_to_parse_expr() {
    for (input, tree) in [
        ("dq", "d*q"),
        ("x_1y", "x_1*y"),
        ("e^x", "exp(x)"),
        ("e", "E"),
        ("2.718281828459045^x", "exp(x)"),
        ("tanx", "sin(x)/cos(x)"),
        ("sq", "s*q"),
    ] {
        let r = read(input, Text).unwrap();
        assert_eq!(r.expr, expected(tree), "{input}");
        assert_ne!(Ok(&r.expr), parse_expr(input).as_ref(), "{input}");
    }
    for input in ["sin", "sin + 1", "arctan", "_", "x_", "a_1_2", "x_a_b"] {
        assert!(parse_expr(input).is_ok() && read(input, Text).is_err(), "{input}");
    }
    for name in ["_", "x_", "a_1_2", "e", "sin", "arctan"] {
        assert_eq!(read_with_names(name, Text, &[name]).unwrap().expr, Expr::var(name));
    }
}

#[test]
fn long_and_deep_input_is_refused() {
    let nest = |open: &str, n: usize, close: &str| format!("{}x{}", open.repeat(n), close.repeat(n));
    // Half of the 1 MiB that a WebAssembly module gets by default.
    let thread = std::thread::Builder::new().stack_size(if cfg!(debug_assertions) { 4 << 20 } else { 512 << 10 });
    let work = move || {
        for (open, close) in [("(", ")"), ("sin(", ")"), ("-", ""), ("√", ""), ("|", "|"), ("2^", ""), ("sin ", ""), ("{", "}")] {
            let deepest = nest(open, MAX_DEPTH - 1, close);
            let r = read(&deepest, Text).unwrap_or_else(|e| panic!("{open}: {e}"));
            check_round_trip(&deepest, &r);
            let e = read(&nest(open, MAX_DEPTH + 1, close), Text).unwrap_err();
            assert!(e.message.contains("nested more than 100 levels"), "{e}");
        }
        assert!(read(&nest("\\frac{1}{", 99, "}"), Latex).is_ok());
        for open in ["\\sqrt{", "\\sqrt ", "\\frac1", "\\log_", "\\sin^"] {
            let close = if open.ends_with('{') { "}" } else { "" };
            assert!(read(&nest(open, 250, close), Latex).unwrap_err().message.contains("nested"), "{open}");
        }
        for broken in ["(".repeat(MAX_CHARS), "|".repeat(MAX_CHARS), "{".repeat(MAX_CHARS), "x^".repeat(1000)] {
            assert!(read(&broken, Text).is_err() && read(&broken, Latex).is_err());
        }
        // Long chains are not deep input, but their tree is.
        let sum = vec!["x"; 1000].join("+");
        let r = read(&sum, Text).unwrap();
        assert_eq!(r.expr.node_count(), 1999);
        for (chain, nodes) in [("xy".repeat(1000), 3999), (vec!["x"; 1000].join("/"), 1999), ("x".repeat(2000), 3999)] {
            let r = read(&chain, Text).unwrap();
            assert_eq!(r.expr.node_count(), nodes);
            assert!(!check_round_trip(&chain, &r));
        }
        let e = read(&"é".repeat(MAX_CHARS + 1), Text).unwrap_err();
        assert!(e.position == MAX_CHARS && e.message.contains("longer than 2000 characters"), "{e}");
        // Every level doubles the tree.
        for (open, levels) in [("tan(", 20), ("sinh(", 20), ("cbrt(", 20), ("sech(", 90)] {
            let e = read(&nest(open, levels, ")"), Text).unwrap_err();
            assert!(e.message.contains("10000 parts"), "{e}");
        }
        assert!(read(&nest("tanh(", 90, ")"), Text).is_ok());
    };
    thread.spawn(work).unwrap().join().unwrap();
}

#[test]
fn random_input_never_panics_and_is_written_back() {
    const PIECES: [&str; 97] = [
        "x", "y", "z", "t", "a", "e", "f", "xy", "sin", "cos", "tan", "sinh", "tanh", "ln", "log", "log_", "exp", "sqrt",
        "cbrt", "root_", "abs", "min(", "max(", "alpha", "pi", "0", "1", "2", "3", "10", ".5", "1.", "1e", "e3", "(", ")", "(", ")",
        "[", "]", "{", "}", "|", "|", "+", "-", "*", "/", "^", "^", "_", "=", "<", ">", "<=", ",", " ", " ", "²", "³", "⁻", "¹", "₁",
        "√", "∛", "π", "α", "−", "×", "÷", "≤", "\\", "\\frac", "\\sqrt", "\\sqrt[3]", "\\sin", "\\left(", "\\right)", "\\left|",
        "\\right|", "\\cdot", "\\times 10^{", "\\mathrm{", "\\operatorname{", "\\log_", "\\alpha", "\\pi", "\\le", "\\,", "\\{",
        "\\}", "{,}", "\u{301}", "\0", "É", "𝑥", "\u{202e}",
    ];
    let mut rng = SplitMix64::new(0xF022);
    let (mut read_ok, mut complete) = (0, 0);
    for case in 0..cases(400_000) {
        let length = 1 + rng.gen_range_usize(14);
        let mut input = String::new();
        for _ in 0..length {
            match case % 4 {
                0 => input.push(char::from_u32(rng.gen_range_usize(0x11_0000) as u32).unwrap_or('\u{fffd}')),
                1 => input.push(char::from(rng.gen_range_usize(128) as u8)),
                _ => input.push_str(PIECES[rng.gen_range_usize(PIECES.len())]),
            }
        }
        for notation in [Text, Latex] {
            match read(&input, notation) {
                Ok(r) => {
                    read_ok += 1;
                    complete += check_round_trip(&input, &r) as usize;
                    let end = input.chars().count();
                    assert!(r.warnings.iter().all(|w| w.position < end && w.message.ends_with('.')), "{input:?}");
                }
                Err(e) => {
                    assert!(e.position <= input.chars().count(), "{input:?}: {e}");
                    assert!(e.message.ends_with('.') && e.suggestion.ends_with('.'), "{input:?}: {e}");
                }
            }
        }
    }
    assert!(read_ok > cases(20_000) && complete == read_ok, "{read_ok} formulas read, {complete} written back");
}

#[test]
fn rewritten_functions_agree_with_the_standard_library() {
    type Reference = fn(f64) -> f64;
    // The third entry bounds the error in units of 2^-52 times max(|f|, 1), or for sinh and csch what
    // cancellation of the exponentials costs.
    let table: [(&str, Reference, f64); 15] = [
        ("tan x", f64::tan, 4.0),
        ("cot x", |x| 1.0 / x.tan(), 4.0),
        ("sec x", |x| 1.0 / x.cos(), 4.0),
        ("csc x", |x| 1.0 / x.sin(), 4.0),
        ("sinh x", f64::sinh, 4.0),
        ("cosh x", f64::cosh, 4.0),
        ("tanh x", f64::tanh, 4.0),
        ("coth x", |x| 1.0 / x.tanh(), 400.0),
        ("sech x", |x| 1.0 / x.cosh(), 4.0),
        ("csch x", |x| 1.0 / x.sinh(), 400.0),
        ("log_2|x|", |x| x.abs().log2(), 4.0),
        ("lg|x|", |x| x.abs().log10(), 4.0),
        ("cbrt x", f64::cbrt, 8.0),
        ("root_4(|x|)", |x| x.abs().powf(0.25), 4.0),
        ("root_5(x)", |x| x.abs().powf(0.2).copysign(x), 8.0),
    ];
    let mut rng = SplitMix64::new(0x7A9);
    for (source, f, ulps) in table {
        let tape = Tape::compile(&read(source, Text).unwrap().expr, &["x"]);
        for _ in 0..cases(20_000) {
            let x = (rng.next_f64() - 0.5) * [1.0, 10.0, 40.0][rng.gen_range_usize(3)];
            if x.abs() < 0.01 {
                continue;
            }
            let (value, reference) = (tape.eval_scalar(&[x]), f(x));
            let bound = ulps * f64::EPSILON * reference.abs().max(1.0);
            assert!((value - reference).abs() <= bound, "{source} at {x:e}: {value:e} and {reference:e}");
        }
    }
    let at = |source: &str, x: f64| Tape::compile(&read(source, Text).unwrap().expr, &["x"]).eval_scalar(&[x]);
    assert_eq!([at("cbrt x", 0.0), at("tanh x", 800.0), at("tanh x", -800.0), at("sech x", 800.0)], [0.0, 1.0, -1.0, 0.0]);
    assert!(at("log_2 x", -1.0).is_nan() && at("x^(1/3)", -8.0).is_nan() && !at("cot x", 0.0).is_finite());
    // What docs/LIMITATIONS.md says about the derivatives of odd roots.
    let cbrt = read("cbrt x", Text).unwrap().expr;
    let slope = Tape::compile(&differentiate(&cbrt, "x"), &["x"]);
    for x in [-8.0, 8.0] {
        assert!((Tape::compile(&cbrt, &["x"]).eval_dual(&[x], 0).der - 1.0 / 12.0).abs() < 1e-16);
        assert!(slope.eval_scalar(&[x]).is_nan());
    }
}
