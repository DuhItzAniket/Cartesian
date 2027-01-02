//! The reader `abscissa::notation`: expected trees, round trips, agreement with `parse_expr`, messages,
//! limits, random input, and numerical agreement of the rewritten functions with the standard library.
//! Their enclosures are tested in `engines/ordinate/tests/notation_enclosure.rs`.

use abscissa::notation::typeset::{self, Node};
use abscissa::notation::{MAX_CHARS, MAX_DEPTH, Notation, Reading, Relation, Statement, read, read_with_names, restate, written};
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

/// A typeset formula in one line, as a person would copy it: products without a sign where the tree says that
/// the sign may be left out.
fn linear(node: &Node) -> String {
    match node {
        Node::Number(digits) => digits.clone(),
        Node::Scientific { digits, exponent } => format!("{digits}e{exponent}"),
        Node::Name { base, index: None } => base.clone(),
        Node::Name { base, index: Some(index) } => format!("{base}_{index}"),
        Node::Sign(sign) => format!(" {sign} "),
        Node::Times { needed } => if *needed { "·" } else { " " }.to_string(),
        Node::Row(parts) => parts.iter().map(linear).collect(),
        Node::Fraction(n, d) => format!("(({})/({}))", linear(n), linear(d)),
        Node::Power(b, e) => format!("{}^({})", linear(b), linear(e)),
        Node::Root { index: None, of } => format!("sqrt({})", linear(of)),
        Node::Root { index: Some(n), of } => format!("root_{}({})", linear(n), linear(of)),
        Node::Brackets(of) => format!("({})", linear(of)),
        Node::Bars(of) => format!("abs({})", linear(of)),
        Node::Call { name, power: None, of } => format!("{name}({})", linear(of)),
        Node::Call { name, power: Some(n), of } => format!("{name}^({})({})", linear(n), linear(of)),
    }
}

#[test]
fn formulas_are_typeset_with_the_brackets_they_need() {
    let text = |input: &str| linear(&typeset::statement(&read(input, Text).unwrap()));
    for (input, printed) in [
        ("y = 2x sin 3x", "y = 2 x sin(3 x)"),
        ("(x^2 + y^2 - 9)^2 = 0", "(x^(2) + y^(2) − 9)^(2) = 0"),
        ("x ln x = y", "x ln(x) = y"),
        ("f(r) = 1/r", "f(r) = ((1)/(r))"),
        ("x < 2*3", "x < 2·3"),
        ("alpha_1 (x+1) = e^-x", "α_1 (x + 1) = e^( − x)"),
        ("y = cbrt(x) + |x|", "y = root_3(x) + abs(x)"),
        ("sin^2 x = tanh(y)/10^20", "sin^(2)(x) = ((tanh(y))/(10^(20)))"),
    ] {
        assert_eq!(text(input), printed, "{input}");
    }
}

/// Text and LaTeX of a reading give the same reading. False if the rendering exceeds a limit.
fn check_round_trip(input: &str, r: &Reading) -> bool {
    let mut names: Vec<&str> = r.parameters.iter().chain(&r.variables).map(String::as_str).collect();
    if let Statement::Function { name, of } = &r.statement {
        names.extend([name.as_str(), of.as_str()]);
    }
    let mut complete = true;
    let printed = linear(&typeset::statement(r));
    // A name `e` or `pi` is printed like the constant.
    if !names.iter().any(|n| matches!(*n, "e" | "pi" | "PI")) {
        match read_with_names(&printed, Text, &names) {
            Ok(again) => assert_eq!(without_sq(&again.expr), without_sq(&r.expr), "{input:?} was printed {printed:?}"),
            Err(e) => assert!(e.message.contains("longer than") || e.message.contains("nested"), "{input:?} was printed {printed:?}: {e}"),
        }
    }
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
        ("2a(x) = 3", Text, Statement::Equation, "2*a*x - 3"),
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
    assert_eq!(r.text, "y = a*sin(omega*t + phi) + tan(x)");
    assert_eq!(
        r.latex,
        r"y = a \sin\left(\omega t + \phi\right) + \tan\left(x\right)"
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

/// The tree, and all warnings with their position and a part of the message.
fn check(input: &str, notation: Notation, tree: &str, warnings: &[(usize, &str)]) {
    let r = read(input, notation).unwrap_or_else(|e| panic!("{input}: {e}"));
    assert_eq!(r.expr, expected(tree), "{input} was read as {}", r.text);
    let matches = r.warnings.len() == warnings.len()
        && r.warnings.iter().zip(warnings).all(|(w, (at, part))| w.position == *at && w.message.contains(part));
    assert!(matches, "{input}: {:?}", r.warnings);
    assert!(check_round_trip(input, &r));
}

/// Input, notation, tree and warnings.
type Case<'a> = (&'a str, Notation, &'a str, &'a [(usize, &'a str)]);

fn check_all(cases: &[Case]) {
    for (input, notation, tree, warnings) in cases {
        check(input, *notation, tree, warnings);
    }
}

fn check_error(input: &str, notation: Notation, position: usize, message: &str, suggestion: &str) {
    let e = read(input, notation).expect_err(input);
    assert_eq!(e.position, position, "{input}: {e}");
    assert!(e.message.contains(message) && e.suggestion.contains(suggestion), "{input}: {e}");
}

#[test]
fn an_argument_goes_on_after_a_multiplication_sign_until_it_has_a_coordinate() {
    let (on, ends) = ("goes on after", "ends at");
    check_all(&[
        ("sin 2*x", Text, "sin(2*x)", &[(0, on)]),
        ("cos ω·t", Text, "cos(omega*t)", &[(0, on)]),
        ("sin 2*pi*f*t", Text, "sin(2*pi*f*t)", &[(0, on)]),
        ("exp -k*t", Text, "exp((-k)*t)", &[(0, on)]),
        ("1 + tan 3×x", Text, "1 + sin(3*x)/cos(3*x)", &[(4, on)]),
        ("sin^2 a*x", Text, "sin(a*x)^2", &[(0, on)]),
        (r"\cos 2\pi\cdot f\cdot t", Latex, "cos(2*pi*f*t)", &[(0, on)]),
        ("sin 2*pi*x/L", Text, "sin(2*pi*x)/L", &[(0, on), (0, "division")]),
        ("sin x*y", Text, "sin(x)*y", &[(0, ends)]),
        ("sin 2x*3", Text, "sin(2*x)*3", &[(0, ends)]),
        ("sin 2*x*y", Text, "sin(2*x)*y", &[(0, ends), (0, on)]),
        // ln 2 is a constant that occurs as a factor, as in half-lives.
        ("ln 2*x", Text, "ln(2)*x", &[(0, ends)]),
        ("cos θ*x - sin 2θ*y", Text, "cos(theta)*x - sin(2*theta)*y", &[(0, ends), (10, ends)]),
        ("ln a*x", Text, "ln(a*x)", &[(0, on)]),
        ("sin 2*cos x", Text, "sin(2)*cos(x)", &[]),
        ("sin x·cos x", Text, "sin(x)*cos(x)", &[]),
        ("sin(2)*x", Text, "sin(2)*x", &[]),
    ]);
}

#[test]
fn the_end_of_an_exponent_without_brackets_gives_a_warning() {
    let (product, division) = ("belongs to the exponent", "not part of the exponent");
    check_all(&[
        ("e^-kt", Text, "exp(-k)*t", &[(1, product)]),
        ("N_0e^-λt", Text, "N_0*exp(-lambda)*t", &[(4, product)]),
        ("e^-k t", Text, "exp(-k)*t", &[(1, product)]),
        ("e^+2x", Text, "exp(2)*x", &[(1, product)]),
        ("e^-x^2y", Text, "exp(-(x^2))*y", &[(1, product)]),
        ("10^-3x", Text, "10^(-3)*x", &[(2, product)]),
        ("2^2x", Text, "2^2*x", &[(1, product)]),
        ("a^bx", Text, "a^b*x", &[(1, product)]),
        ("x^2n", Text, "x^2*n", &[(1, product)]),
        (r"e^-2x", Latex, "exp(-2)*x", &[(1, "only the sign")]),
        ("x^1/2", Text, "x^1/2", &[(1, division)]),
        ("e^-x²/2", Text, "exp(-(x^2))/2", &[(1, division)]),
        // Usual input stays without a warning.
        ("x^2y", Text, "x^2*y", &[]),
        ("π^2x", Text, "pi^2*x", &[]),
        ("10^-3 x", Text, "10^(-3)*x", &[]),
        ("x^2/2", Text, "x^2/2", &[]),
        ("e^x/2", Text, "exp(x)/2", &[]),
        ("e^-x / 2", Text, "exp(-x)/2", &[]),
        ("e^-t sin t", Text, "exp(-t)*sin(t)", &[]),
        ("e⁻²x", Text, "exp(-2)*x", &[]),
        ("e^(-k)t", Text, "exp(-k)*t", &[]),
        (r"e^{-kt}x", Latex, "exp((-k)*t)*x", &[]),
        (r"e^2x", Latex, "exp(2)*x", &[]),
    ]);
    let r = read("E^x", Text).unwrap();
    assert!(r.parameters == ["E"] && r.warnings[0].message.contains("Euler's number is e"));
}

#[test]
fn any_name_with_one_argument_can_be_defined() {
    for (input, notation, name, of, tree, warnings) in [
        ("P(x) = x^2", Text, "P", "x", "x^2", 0),
        ("s(t) = t^2", Text, "s", "t", "t^2", 0),
        ("x(t) = cos t", Text, "x", "t", "cos(t)", 0),
        ("v(t) = v_0 + at", Text, "v", "t", "v_0 + a*t", 0),
        ("φ(x) = x^2", Text, "phi", "x", "x^2", 0),
        ("f[x] = x", Text, "f", "x", "x", 0),
        (r"P\left(x\right)=x", Latex, "P", "x", "x", 0),
        (r"\mathrm{dq}(x)=x", Latex, "dq", "x", "x", 0),
        ("u(x) = sin(x - t)", Text, "u", "x", "sin(x - t)", 0),
        ("V(r) = k/r", Text, "V", "r", "k/r", 1),
        ("r(θ) = 1 + cos θ", Text, "r", "theta", "1 + cos(theta)", 1),
    ] {
        let r = read(input, notation).unwrap_or_else(|e| panic!("{input}: {e}"));
        assert_eq!(r.statement, Statement::Function { name: name.into(), of: of.into() }, "{input}");
        assert_eq!((&r.expr, r.warnings.len()), (&expected(tree), warnings), "{input}: {:?}", r.warnings);
        assert_eq!(r.variables[0], of, "{input}");
        assert!(!r.parameters.iter().any(|p| p == of), "{input}");
        assert!(check_round_trip(input, &r));
    }
    assert!(read("r(θ) = 1 + cos θ", Text).unwrap().warnings[0].message.contains("not in polar coordinates"));
    // A function of x cannot contain another coordinate of the plane.
    check_error("f(x) = x + y", Text, 11, "contains y", "Use x only");
    check_error("y(x) = xy", Text, 8, "contains y", "Use x only");
    check_error("g(t) = xt", Text, 7, "contains x", "Use t only");
}

#[test]
fn the_curve_of_a_function_uses_its_argument() {
    for (input, curve) in [
        ("f(x) = x^2", "y - x^2"),
        ("f(y) = y^2", "x - y^2"),
        ("g(z) = z", "y - x"),
        ("x(t) = cos t", "y - cos(x)"),
        ("y = sin(at)", "y - sin(a*x)"),
        ("V(r) = k/r", "y - k/x"),
        ("u(x) = sin(x - t)", "y - sin(x - t)"),
    ] {
        assert_eq!(read(input, Text).unwrap().implicit(), expected(curve), "{input}");
    }
}

#[test]
fn a_name_in_front_of_a_bracket_gives_a_warning_if_it_looks_like_a_call() {
    let times = "times the bracket";
    check_all(&[
        ("u(x)", Text, "u*x", &[(1, times)]),
        ("1 + J_0(x)", Text, "1 + J_0*x", &[(7, times)]),
        ("gamma(x)", Text, "gamma*x", &[(5, times)]),
        ("Γ(x+1)", Text, "Gamma*(x+1)", &[(1, times)]),
        ("f^2(x)", Text, "f^2*x", &[(1, times)]),
        ("f⁻¹(x)", Text, "f^(-1)*x", &[(1, times)]),
        ("a(x+1)", Text, "a*(x+1)", &[]),
        ("2(x)", Text, "2*x", &[]),
    ]);
    let r = read("y(0) = 1", Text).unwrap();
    assert!(r.statement == Statement::Equation && r.warnings[0].message.contains(times));
}

#[test]
fn powers_after_bars_and_braces_belong_to_the_argument() {
    let hidden = "not printed";
    check_all(&[
        ("ln|x|^2", Text, "ln(abs(x)^2)", &[]),
        ("sin|x|²", Text, "sin(abs(x)^2)", &[]),
        ("log_2|x|^2", Text, "ln(abs(x)^2)/ln(2)", &[]),
        (r"\ln\left|x\right|^{2}", Latex, "ln(abs(x)^2)", &[]),
        (r"\sin{x}^2", Latex, "sin(x^2)", &[]),
        (r"\cos{\theta}^2", Latex, "cos(theta^2)", &[]),
        (r"\log_2{x}^2", Latex, "ln(x^2)/ln(2)", &[]),
        (r"\sin{2x}^2", Latex, "sin((2*x)^2)", &[(4, hidden)]),
        (r"\sin{x}y", Latex, "sin(x)*y", &[(0, hidden)]),
        (r"\sin{x}\cos{x}", Latex, "sin(x)*cos(x)", &[]),
        // Printed brackets end the argument.
        (r"\sin\left(x\right)^2", Latex, "sin(x)^2", &[]),
        ("Sin[x]^2", Text, "sin(x)^2", &[]),
        (r"\sin{\left(x\right)}^2", Latex, "sin(x)^2", &[]),
        (r"\sin{(x)(y)}^2", Latex, "sin((x*y)^2)", &[(4, "act as a bracket")]),
        ("ln|x|y", Text, "ln(abs(x))*y", &[]),
    ]);
}

#[test]
fn braces_in_front_of_a_power_give_a_warning() {
    let hidden = "act as a bracket";
    check_all(&[
        (r"{2x}^2", Latex, "(2*x)^2", &[(0, hidden)]),
        (r"{-x}^2", Latex, "(-x)^2", &[(0, hidden)]),
        (r"{x^2}^3", Latex, "(x^2)^3", &[(0, hidden)]),
        (r"y+{\alpha x}^2", Latex, "y + (alpha*x)^2", &[(2, hidden)]),
        (r"{\sin x}^2", Latex, "sin(x)^2", &[(0, hidden)]),
        (r"{x}^2", Latex, "x^2", &[]),
        (r"{\left(x+1\right)}^2", Latex, "(x+1)^2", &[]),
        (r"{\sqrt{2x}}^2", Latex, "sqrt(2*x)^2", &[]),
        (r"{\frac{x}{2}}^2", Latex, "(x/2)^2", &[]),
        (r"{\sin(x)}^2", Latex, "sin(x)^2", &[]),
        (r"{2x}y", Latex, "2*x*y", &[]),
    ]);
}

#[test]
fn mixed_numbers_are_refused() {
    for (input, notation, position) in [
        (r"2\frac{1}{2}", Latex, 1),
        (r"1\frac12", Latex, 1),
        (r"x+3\frac{1}{4}x", Latex, 3),
        (r"-2\frac12", Latex, 2),
        (r"\sin 2\frac12x", Latex, 6),
        ("2½", Text, 1),
        ("2 ½", Text, 2),
    ] {
        check_error(input, notation, position, "mixed number", "5/2");
    }
    check_all(&[
        (r"2\frac{x}{2}", Latex, "2*(x/2)", &[]),
        (r"x^2\frac12", Latex, "x^2*(1/2)", &[]),
        (r"\frac12\frac12", Latex, "1/2*(1/2)", &[]),
        (r"2\cdot\frac12", Latex, "2*(1/2)", &[]),
        ("x*2*(1/2)", Text, "x*2*(1/2)", &[]),
        ("½at²", Text, "1/2*a*t^2", &[]),
    ]);
}

#[test]
fn bars_pair_up_and_give_a_warning_if_there_are_two_ways() {
    let two = "more than one way";
    check_all(&[
        ("|2|x|-3|", Text, "abs(2*abs(x)-3)", &[(2, two)]),
        (r"|2|x|-3|", Latex, "abs(2*abs(x)-3)", &[(2, two)]),
        ("|3|x-1|+2|", Text, "abs(3*abs(x-1)+2)", &[(2, two)]),
        ("|x|y||", Text, "abs(x*abs(y))", &[]),
        ("|x+1|x+2||", Text, "abs(x+1*abs(x+2))", &[]),
        ("|y - 2|x||", Text, "abs(y - 2*abs(x))", &[]),
        ("|x|y|z|", Text, "abs(x)*y*abs(z)", &[(2, two)]),
        ("(|x|)|2|x|-3|", Text, "abs(x)*abs(2*abs(x)-3)", &[(7, two)]),
        ("|x|-3|y|", Text, "abs(x)-3*abs(y)", &[]),
        ("|x||y|", Text, "abs(x)*abs(y)", &[]),
        ("||x|-|y||", Text, "abs(abs(x)-abs(y))", &[]),
        ("2|-x|+1", Text, "2*abs(-x)+1", &[]),
        ("max(|x|,|y|)", Text, "max(abs(x),abs(y))", &[]),
        (r"\sqrt[3]{|x|}|y|", Latex, "(max(abs(x),0)^(1/3)-max(-abs(x),0)^(1/3))*abs(y)", &[]),
        (r"\left|2|x|-3\right|", Latex, "abs(2*abs(x)-3)", &[]),
    ]);
    for (input, position) in [("|x|x|", 4), ("|x||", 3), ("|", 0), ("(1+|x)", 3), ("|x = 2|", 0)] {
        check_error(input, Text, position, "bars do not form pairs", "Add the missing bar");
    }
}

/// All sequences of up to nine parts with at most eight bars, against a search over all pairings.
#[test]
fn bars_are_paired_whenever_that_is_possible() {
    const PARTS: [&str; 4] = ["|", "x", "+", "2"];
    /// Whether opening and closing the bars in some way gives a formula.
    fn possible(parts: &mut Vec<&'static str>, from: usize) -> bool {
        match parts[from..].iter().position(|p| *p == "|") {
            None => read(&parts.join(" ").replace("[ ", r"\left|").replace(" ]", r"\right|"), Latex).is_ok(),
            Some(i) => ["[", "]"].iter().any(|role| {
                parts[from + i] = role;
                let found = possible(parts, from + i + 1);
                parts[from + i] = "|";
                found
            }),
        }
    }
    let mut accepted = 0;
    for length in 1..=if cfg!(debug_assertions) { 6 } else { 8 } {
        for code in 0..PARTS.len().pow(length) {
            let mut parts: Vec<&str> = (0..length).map(|i| PARTS[code / PARTS.len().pow(i) % PARTS.len()]).collect();
            let plain = read(&parts.join(" "), Latex);
            let sentence = parts.join(" ");
            assert_eq!(plain.is_ok(), possible(&mut parts, 0), "{sentence}");
            accepted += plain.is_ok() as usize;
        }
    }
    assert!(accepted > 100, "{accepted}");
}

#[test]
fn scientific_notation_gives_a_warning_where_eulers_number_is_possible() {
    let number = "scientific notation";
    check_all(&[
        ("2e-3x", Text, "0.002*x", &[(0, number)]),
        ("1 + 2e+3", Text, "1 + 2000", &[(4, number)]),
        ("2e3x", Text, "2000*x", &[(0, number)]),
        ("x^2e3", Text, "x^2000", &[(2, number)]),
        (r"2e-3x", Latex, "0.002*x", &[(0, number)]),
        ("1.6e-19", Text, "1.6e-19", &[]),
        ("1e-9", Text, "1e-9", &[]),
        ("2E-3x", Text, "0.002*x", &[]),
        ("2e3", Text, "2000", &[]),
        ("2e-x", Text, "2*E - x", &[]),
    ]);
    assert!(read("2e-3", Text).unwrap().warnings[0].message.contains("write 2*e-3."));
}

#[test]
fn letters_after_an_index_give_a_warning() {
    let name = "read as one name";
    check_all(&[
        ("k_BT", Text, "k_BT", &[(0, name)]),
        ("2v_xt", Text, "2*v_xt", &[(1, name)]),
        ("m_ec^2", Text, "m_ec^2", &[(0, name)]),
        ("k_B T", Text, "k_B*T", &[]),
        ("v_max t", Text, "v_max*t", &[]),
        ("a_ij", Text, "a_ij", &[]),
        ("k_{BT}", Text, "k_BT", &[]),
        (r"k_BT", Latex, "k_B*T", &[]),
    ]);
}

#[test]
fn other_names_of_functions_are_read_or_refused() {
    let short = "read as the function";
    check_all(&[
        ("tg x", Text, "sin(x)/cos(x)", &[(0, short)]),
        ("2 tgx", Text, "2*(sin(x)/cos(x))", &[(2, short)]),
        ("sh(x)", Text, "(exp(x)-exp(-x))/2", &[(0, short)]),
        ("ch 2x", Text, "(exp(2*x)+exp(-(2*x)))/2", &[(0, short)]),
        ("th x", Text, "1-2/(exp(2*x)+1)", &[(0, short)]),
        ("ld x", Text, "ln(x)/ln(2)", &[(0, short)]),
        ("ctg x", Text, "cos(x)/sin(x)", &[]),
        ("cotg x", Text, "cos(x)/sin(x)", &[]),
        ("cosech x", Text, "2/(exp(x)-exp(-x))", &[]),
        (r"\operatorname{tg}x", Latex, "sin(x)/cos(x)", &[]),
        ("tg^2 x", Text, "t*g^2*x", &[(0, "product of letters")]),
        ("ch/λ", Text, "c*h/lambda", &[]),
        ("mgh", Text, "m*g*h", &[]),
        ("theta", Text, "theta", &[]),
    ]);
    for (input, notation, position, word, suggestion) in [
        ("sine(x)", Text, 0, "sine", "sin(x)"),
        ("1 + sinc x", Text, 4, "sinc", "sin(x)/x"),
        ("cotan(x)", Text, 0, "cotan", "cot(x)"),
        ("loge x", Text, 0, "loge", "ln(x)"),
        ("sgn x", Text, 0, "sgn", "x/abs(x)"),
        ("floor x", Text, 0, "floor", "Known are"),
        ("lim x", Text, 0, "lim", "Known are"),
        ("Re(z)", Text, 0, "Re", "Known are"),
        ("Im z", Text, 0, "Im", "Known are"),
        ("Si(x)", Text, 0, "Si", "Known are"),
        ("x mod 2", Text, 2, "mod", "Known are"),
        ("2sinq(x)", Text, 1, "sinq", "Known are"),
        ("y = x if x > 0", Text, 6, "if", "Conditions"),
        (r"\text{if }x", Latex, 0, "if", "Conditions"),
    ] {
        check_error(input, notation, position, &format!(" {word} is not known"), suggestion);
    }
    check("sinx(x+1)", Text, "sin(x*(x+1))", &[(0, "whole product")]);
}

#[test]
fn a_lost_raised_digit_gives_a_warning() {
    let square = "For the square";
    check_all(&[
        ("sin2(x)", Text, "sin(2*x)", &[(3, square)]),
        ("1 + cos2 x", Text, "1 + cos(2*x)", &[(7, square)]),
        (r"\sin2(x)", Latex, "sin(2*x)", &[(4, square)]),
        ("sin2x", Text, "sin(2*x)", &[]),
        ("sin 2(x+1)", Text, "sin(2*(x+1))", &[]),
        ("log2(x)", Text, "ln(x)/ln(2)", &[]),
    ]);
}

#[test]
fn a_raised_number_in_front_of_a_root_sign_is_its_index() {
    let cbrt = "max(x,0)^(1/3)-max(-x,0)^(1/3)";
    check("³√x", Text, cbrt, &[]);
    check("2 ³√x", Text, &format!("2*({cbrt})"), &[]);
    check("²√x", Text, "sqrt(x)", &[]);
    check("1+⁴√(x)", Text, "1+sqrt(sqrt(x))", &[]);
    check("x²√x", Text, "x^2*sqrt(x)", &[]);
    check_error("2³√x", Text, 1, "index of the root", "root_3(x)");
}

#[test]
fn an_index_of_two_digits_needs_braces_in_latex() {
    check_error("x_10", Latex, 2, "only the first digit", "x_{10}");
    check_error("2x_12+1", Latex, 3, "only the first digit", "x_{10}");
    check_error(r"\log_10 x", Latex, 0, "base of a logarithm", r"\log_{10}(x)");
    check("x_{10}", Latex, "x_10", &[]);
    check(r"\log_28", Latex, "ln(8)/ln(2)", &[]);
}

#[test]
fn a_line_break_does_not_multiply() {
    for (input, position) in [("x+1\nx+2", 4), ("x\r\ny", 3), ("(x+1)\n(x+2)", 6), ("y = sin x\nz", 10), ("x\n 2", 3)] {
        check_error(input, Text, position, "second formula", "one by one");
    }
    check("x +\n1\n", Text, "x + 1", &[]);
    check("x\n+1", Text, "x + 1", &[]);
    check("x\ny", Latex, "x*y", &[(2, "line break")]);
}

#[test]
fn text_copied_from_documents_is_read() {
    check_all(&[
        ("𝑥²+𝜃", Text, "x^2+theta", &[]),
        ("ℎ𝑡", Text, "h*t", &[]),
        ("½x+¾", Text, "1/2*x+3/4", &[]),
        ("xⁿ", Text, "x^n", &[]),
        ("x²ⁿ⁻¹", Text, "x^(2*n-1)", &[]),
        ("∆x", Text, "Delta*x", &[]),
        ("ℏω", Text, "hbar*omega", &[]),
        ("ħ", Text, "hbar", &[]),
        ("x—1", Text, "x-1", &[]),
        ("x\u{200d}+\u{2060}1\u{200e}\u{ad}", Text, "x+1", &[]),
        (r"x~+1", Latex, "x+1", &[]),
        (r"\hbar\omega", Latex, "hbar*omega", &[]),
        (r"\ell^2", Latex, "ell^2", &[]),
        ("ell x", Text, "ell*x", &[]),
        ("cell", Text, "c*E*l*l", &[(0, "single letters")]),
        (r"x_{\alpha}+x_\beta y", Latex, "x_alpha+x_beta*y", &[]),
        ("x_α y", Text, "x_alpha*y", &[]),
        (r"\mathbf{x}+1", Latex, "x+1", &[(0, "Bold")]),
        (r"\begin{equation}x+1\end{equation}", Latex, "x+1", &[]),
    ]);
    assert_eq!(read("𝑦=𝑥²", Text).unwrap().text, "y = x^2");
    assert_eq!(read(r"x_{\alpha}", Latex).unwrap().latex, r"x_{\alpha}");
    check_error(r"30^\circ", Latex, 3, "degree", "pi/180");
    // A bold letter can be another quantity.
    check_error("𝐱", Text, 0, "cannot be read", "Latin");
    check_error("x⁻", Text, 1, "raised sign", "x^(-1)");
}

#[test]
fn further_slips_give_a_warning() {
    let (greek, forms, last) = ("read as the Greek letter", "two forms", "number in brackets");
    check_all(&[
        (r"pi x", Latex, "p*i*x", &[(0, r"Write \pi")]),
        ("mux", Text, "mu*x", &[(0, greek)]),
        ("xin", Text, "xi*n", &[(0, greek)]),
        ("spin", Text, "s*pi*n", &[(1, greek)]),
        ("pix", Text, "pi*x", &[]),
        ("φ-ϕ", Text, "phi-phi", &[(2, forms)]),
        (r"\phi-\varphi", Latex, "phi-phi", &[(5, forms)]),
        ("φ+φ", Text, "phi+phi", &[]),
        ("d^2y/dx^2", Text, "d^2*y/d*x^2", &[(6, "denominator"), (6, "derivative")]),
        (r"\frac{d^2y}{dx^2}", Latex, "d^2*y/(d*x^2)", &[(0, "derivative")]),
        ("x^2 (3)", Text, "x^2*3", &[(4, last)]),
        ("Δx^2", Text, "Delta*x^2", &[(1, "alone")]),
        ("(Δx)^2", Text, "(Delta*x)^2", &[]),
    ]);
}

#[test]
fn usual_products_give_no_warning() {
    for input in ["A cos ωt", "sin kx", "sin nπx", "cos kx - ωt", "x sin 2πft", "GMm/r^2 + x", "nRTx"] {
        assert_eq!(read(input, Text).unwrap().warnings, [], "{input}");
    }
    assert_eq!(read(r"\cos\omega t", Latex).unwrap().warnings, []);
    for (input, notation) in [("sin x y", Text), ("sin xe^x", Text), (r"\sin x e^x", Latex), (r"\sin x\left(x+1\right)", Latex)] {
        assert!(read(input, notation).unwrap().warnings[0].message.contains("whole product"), "{input}");
    }
}

#[test]
fn accepted_formulas_have_a_text_that_can_be_read() {
    check("root_10(e)", Text, "exp(1/10)", &[]);
    check("root_12 e", Text, "exp(1/12)", &[]);
    // Names that cannot be typed undeclared are accepted, as in `parse_latex`, and must be declared then.
    for input in [r"\mathrm{_}", r"\mathrm{a\_1\_2}", r"\mathrm{kg}"] {
        assert!(check_round_trip(input, &read(input, Latex).unwrap()), "{input}");
    }
    check_error(r"\mathrm{v\_1}_2", Latex, 13, "two indices", "a_12");
    let declared = |name: &str, input: &str| read_with_names(input, Latex, &[name]).unwrap().expr;
    assert_eq!(declared("sin", r"\mathrm{sin}"), Expr::var("sin"));
    assert_eq!(declared("a_1_2", r"\mathrm{a\_1\_2}"), Expr::var("a_1_2"));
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

/// Names of a system of differential equations end in primes.
#[test]
fn declared_names_with_primes_are_read() {
    let v = Expr::var;
    let x = ["x", "x'", "x''"];
    let tree = Expr::sub(Expr::mul(Expr::neg(v("k")), v("x'")), v("x"));
    assert_eq!(read_with_names("-k x' - x", Text, &x).unwrap().expr, tree);
    let theta = ["theta", "theta'"];
    let cases: &[(&str, Notation, &[&str], &str)] = &[
        ("x'", Text, &x, "x'"),
        ("x’", Text, &x, "x'"),
        ("x′", Text, &x, "x'"),
        ("x''", Text, &x, "x''"),
        ("x\"", Text, &x, "x''"),
        ("x″", Text, &x, "x''"),
        ("x”", Text, &x, "x''"),
        ("x'''", Text, &["x'''"], "x'''"),
        ("x‴", Text, &["x'''"], "x'''"),
        ("x⁗", Text, &["x''''"], "x''''"),
        ("x''", Latex, &x, "x''"),
        (r"x^{\prime\prime}", Latex, &x, "x''"),
        (r"x^\prime", Latex, &x, "x'"),
        (r"\dot{x}'", Latex, &x, "x''"),
        (r"\dot x", Latex, &x, "x'"),
        (r"\ddot{x}", Latex, &x, "x''"),
        (r"\dddot{x}", Latex, &["x'''"], "x'''"),
        ("θ'", Text, &theta, "theta'"),
        ("theta'", Text, &theta, "theta'"),
        (r"\theta'", Latex, &theta, "theta'"),
        (r"\dot{\theta}", Latex, &theta, "theta'"),
        (r"\dot\theta", Latex, &theta, "theta'"),
        (r"\theta^{\prime}", Latex, &theta, "theta'"),
        ("x_1'", Text, &["x_1'"], "x_1'"),
        ("x₁'", Text, &["x_1'"], "x_1'"),
        (r"x_{1}'", Latex, &["x_1'"], "x_1'"),
        (r"\dot{x}_1", Latex, &["x_1'"], "x_1'"),
        (r"\dot{x_{1}}", Latex, &["x_1'"], "x_1'"),
        ("vx'", Text, &["vx", "vx'"], "vx'"),
        (r"\mathrm{vx}'", Latex, &["vx", "vx'"], "vx'"),
        (r"\dot{\mathrm{vx}}", Latex, &["vx", "vx'"], "vx'"),
    ];
    for (input, notation, names, name) in cases {
        let r = read_with_names(input, *notation, names).unwrap_or_else(|e| panic!("{input}: {e}"));
        assert_eq!((&r.expr, r.text.as_str(), &r.warnings[..]), (&v(*name), *name, &[][..]), "{input}");
        // Text and LaTeX read back.
        for (again, notation) in [(&r.text, Text), (&r.latex, Latex)] {
            assert_eq!(read_with_names(again, notation, names).unwrap().expr, r.expr, "{input} was written {again}");
        }
    }
    for (input, text, latex) in [
        ("kx'", "k*x'", "k x'"),
        ("2x'x", "2*x'*x", "2 x' x"),
        ("x'^2/2 - cos x", "x'^2/2 - cos(x)", r"\frac{x'^{2}}{2} - \cos\left(x\right)"),
        ("x'² + |x''|", "x'^2 + abs(x'')", r"x'^{2} + \left|x''\right|"),
        ("e^-x'", "e^(-x')", "e^{-x'}"),
        ("sin x'*x", "sin(x')*x", r"\sin\left(x'\right) x"),
    ] {
        let r = read_with_names(input, Text, &x).unwrap();
        assert_eq!((r.text.as_str(), r.latex.as_str()), (text, latex), "{input}");
        assert_eq!(read_with_names(&r.latex, Latex, &x).unwrap().expr, r.expr, "{input}");
        assert_eq!(read_with_names(&r.text, Text, &x).unwrap().expr, r.expr, "{input}");
    }
    let name = |base: &str, index: Option<&str>| Node::Name { base: base.into(), index: index.map(str::to_string) };
    assert_eq!(typeset::expression(&v("theta'")), name("θ′", None));
    assert_eq!(typeset::expression(&v("x_1''")), name("x″", Some("1")));
    assert_eq!(read_with_names("x_1'", Text, &["x_1'"]).unwrap().latex, "x_{1}'");
}

#[test]
fn primes_are_refused_where_no_unknown_has_them() {
    let refused = |input: &str, notation, names: &[&str], position: usize, message: &str| {
        let e = read_with_names(input, notation, names).expect_err(input);
        assert!(e.position == position && e.message.contains(message), "{input}: {e}");
    };
    let x = ["x", "x'"];
    refused("x''", Text, &x, 1, "x'' is not an unknown of this system.");
    refused("2y' + 1", Text, &x, 2, "y' is not an unknown");
    refused("x '", Text, &x, 2, "Derivatives");
    refused("e'", Text, &x, 1, "Derivatives");
    refused(r"1 + \ddot{x}", Latex, &x, 4, "x'' is not an unknown");
    refused(r"\dot{x+1}", Latex, &x, 0, "no name below");
    refused(r"\dot", Latex, &x, 0, "no name below");
    refused(r"\dot{", Latex, &x, 0, "no name below");
    refused(r"\dot{\dot{x}}", Latex, &x, 0, "no name below");
    refused(r"2^x'", Latex, &x, 3, "A prime follows an exponent");
    // Names without primes change nothing, whatever else is declared.
    for names in [&[][..], &["x", "vx"]] {
        for (input, notation, position, message) in [
            ("f'(x)", Text, 1, "Derivatives"),
            ("x''", Text, 1, "Derivatives"),
            ("vx'", Text, 2, "Derivatives"),
            ("x\"", Text, 1, "no meaning"),
            (r"x^{\prime}", Latex, 3, "Derivatives"),
            (r"\dot{x}", Latex, 0, r"\dot is not known"),
        ] {
            refused(input, notation, names, position, message);
        }
        assert_eq!(read_with_names("a(x+1)", Text, names).unwrap().warnings, []);
    }
}

/// So the caller finds x(t) and x(t-1), which are no products in a system.
#[test]
fn names_in_front_of_brackets_give_a_warning_beside_primes() {
    let places = |input: &str, notation| {
        let r = read_with_names(input, notation, &["x", "x'"]).unwrap();
        r.warnings.iter().filter(|w| w.message.contains("times the bracket")).map(|w| w.position).collect::<Vec<_>>()
    };
    assert_eq!(places("2x(t) - sin x'(t-1) + a(x+1)", Text), [2, 14, 23]);
    assert_eq!(places(r"\dot{x}\left(t\right)", Latex), [12]);
    assert_eq!(places("exp(t) + 2(t)", Text), []);
}

/// A prime or a dot somewhere in random input never causes a panic, and what is read is written back.
#[test]
fn random_input_with_primes_never_panics() {
    let parts = ["x", "'", "''", "\"", "^", "{", "}", r"\prime", r"\dot", r"\ddot ", r"\theta", "_1", "(", ")", "t", "2", " ", "+", "vx", "e", "sin "];
    let mut rng = SplitMix64::new(77);
    let names = ["x", "x'", "x''", "vx", "vx'", "theta", "theta'", "x_1", "x_1'"];
    let mut accepted = 0;
    for _ in 0..cases(200_000) {
        let input: String = (0..1 + rng.next_u64() % 8).map(|_| parts[(rng.next_u64() % parts.len() as u64) as usize]).collect();
        for notation in [Text, Latex] {
            let Ok(r) = read_with_names(&input, notation, &names) else { continue };
            accepted += 1;
            for (again, notation) in [(&r.text, Text), (&r.latex, Latex)] {
                let back = read_with_names(again, notation, &names).unwrap_or_else(|e| panic!("{input:?} was written {again:?}: {e}"));
                assert_eq!(without_sq(&back.expr), without_sq(&r.expr), "{input:?} was written {again:?}");
            }
        }
    }
    assert!(accepted > cases(2_000), "{accepted}");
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
    const PIECES: [&str; 121] = [
        "x", "y", "z", "t", "a", "e", "f", "xy", "sin", "cos", "tan", "sinh", "tanh", "ln", "log", "log_", "exp", "sqrt",
        "cbrt", "root_", "abs", "min(", "max(", "alpha", "pi", "0", "1", "2", "3", "10", ".5", "1.", "1e", "e3", "(", ")", "(", ")",
        "[", "]", "{", "}", "|", "|", "+", "-", "*", "/", "^", "^", "_", "=", "<", ">", "<=", ",", " ", " ", "²", "³", "⁻", "¹", "₁",
        "√", "∛", "π", "α", "−", "×", "÷", "≤", "\\", "\\frac", "\\sqrt", "\\sqrt[3]", "\\sin", "\\left(", "\\right)", "\\left|",
        "\\right|", "\\cdot", "\\times 10^{", "\\mathrm{", "\\operatorname{", "\\log_", "\\alpha", "\\pi", "\\le", "\\,", "\\{",
        "\\}", "{,}", "\u{301}", "\0", "É", "𝑥", "\u{202e}",
        "ⁿ", "½", "³√", "\n", "tg", "sh ", "ctg", "sine", "sinc", "hbar", "ℓ", "φ", "ϕ", "\\varphi", "\\phi", "\\mathbf{", "2e-3",
        "k_B", "_{\\alpha}", "P(x)=", "f(r)=", "\\frac{1}{2}", "\\begin{equation}", "Γ",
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

/// The expression has no tangent, and the printed formula says what was typed. Both are checked by reading it back.
#[test]
fn functions_are_printed_under_the_names_that_were_typed() {
    for (input, text, latex, printed) in [
        ("y = tan(x)/4", "y = tan(x)/4", r"y = \frac{\tan\left(x\right)}{4}", "y = ((tan(x))/(4))"),
        ("cot^2 x", "cot(x)^2", r"\cot^{2}\left(x\right)", "cot^(2)(x)"),
        ("2 sec x csc x", "2*sec(x)*csc(x)", r"2 \sec\left(x\right) \csc\left(x\right)", "2 sec(x) csc(x)"),
        ("log_2 x", "log_2(x)", r"\log_{2}\left(x\right)", "log₂(x)"),
        ("log_2^3(x)", "log_2(x)^3", r"\log_{2}\left(x\right)^{3}", "log₂(x)^(3)"),
        ("-lg(x+1)", "-log_10(x + 1)", r"-\log_{10}\left(x + 1\right)", " − log₁₀(x + 1)"),
        ("log_a x", "log_a(x)", r"\log_{a}\left(x\right)", "log_a(x)"),
        ("log_a(x)^2", "log_a(x)^2", r"\log_{a}\left(x\right)^{2}", "(log_a(x))^(2)"),
        ("log_(v_1)(x)", "log_(v_1)(x)", r"\log_{v_{1}}\left(x\right)", "((ln(x))/(ln(v_1)))"),
        ("log_(a+1)(x)", "log_(a + 1)(x)", r"\log_{a + 1}\left(x\right)", "((ln(x))/(ln(a + 1)))"),
        ("root_4(x) + root_6 x", "root_4(x) + root_6(x)", r"\sqrt[4]{x} + \sqrt[6]{x}", "root_4(x) + root_6(x)"),
        ("sinh(tan x)", "sinh(tan(x))", r"\sinh\left(\tan\left(x\right)\right)", "sinh(tan(x))"),
        ("tan(tan(log_2 x))", "tan(tan(log_2(x)))", r"\tan\left(\tan\left(\log_{2}\left(x\right)\right)\right)", "tan(tan(log₂(x)))"),
        // Both forms in one formula stay apart, and what was typed by hand gets no name.
        ("tan x = sin x/cos x", "tan(x) = sin(x)/cos(x)", r"\tan\left(x\right) = \frac{\sin\left(x\right)}{\cos\left(x\right)}", "tan(x) = ((sin(x))/(cos(x)))"),
        ("1/cos x", "1/cos(x)", r"\frac{1}{\cos\left(x\right)}", "((1)/(cos(x)))"),
        ("ln(x)/ln(2)", "ln(x)/ln(2)", r"\frac{\ln\left(x\right)}{\ln\left(2\right)}", "((ln(x))/(ln(2)))"),
        ("sqrt(sqrt(x))", "sqrt(sqrt(x))", r"\sqrt{\sqrt{x}}", "sqrt(sqrt(x))"),
    ] {
        let r = read(input, Text).unwrap();
        assert_eq!((r.text.as_str(), r.latex.as_str()), (text, latex), "{input}");
        assert_eq!(linear(&typeset::statement(&r)), printed, "{input}");
        assert!(check_round_trip(input, &r));
        // No name in the expression that is computed.
        assert!(r.expr.free_vars().iter().all(|n| ["x", "a", "v_1"].contains(&n.as_str())), "{input}");
    }
    assert_eq!(read("tan x", Text).unwrap().expr, expected("sin(x)/cos(x)"));
    // `f` and `f = y` as well.
    assert_eq!(linear(&typeset::statement(&read("tan x = y", Text).unwrap())), "tan(x) = y");
}

/// Other expressions about a formula have the names that were typed in it, and no others.
#[test]
fn names_are_kept_in_other_expressions() {
    let expr = |source: &str| read(source, Text).unwrap().expr;
    let typed = read("y = tan(x) + log_2(x) + root_6(x)", Text).unwrap();
    for (other, text) in [
        ("2 tan(3x)", "2*tan(3*x)"),
        ("1/cos(x) + log_3(x)", "1/cos(x) + ln(x)/ln(3)"),
        ("log_2(tan x)^2", "log_2(tan(x))^2"),
        ("sin(x)/cos(2x)", "sin(x)/cos(2*x)"),
        ("root_6(x + 1) + root_4(x)", "root_6(x + 1) + sqrt(sqrt(x))"),
    ] {
        assert_eq!(typed.names().written(&expr(other)).text, text, "{other}");
        let new = restate(&typed, &expr(other), None);
        assert_eq!(new.text, format!("y = {text}"));
        assert_eq!(read(&new.text, Text).unwrap().expr, expr(other));
    }
    let plain = read("y = sin(x)/cos(x)", Text).unwrap();
    assert!(plain.printed.is_none());
    assert_eq!(restate(&plain, &expr("tan x"), None).text, "y = sin(x)/cos(x)");
}

#[test]
fn a_statement_can_be_written_about_other_sides() {
    let expr = |source: &str| read(source, Text).unwrap().expr;
    let of = |source: &str, left: &str, right: Option<&str>| {
        restate(&read(source, Text).unwrap(), &expr(left), right.map(expr).as_ref())
    };
    for (source, left, right, text, latex) in [
        ("y = 2x", "5x", None, "y = 5*x", "y = 5 x"),
        ("x + x = y", "2x", None, "y = 2*x", "y = 2 x"),
        ("g(t) = t t", "t^2", None, "g(t) = t^2", "g\\left(t\\right) = t^{2}"),
        ("x^2 = 4", "x^2 - 4", Some("0"), "x^2 - 4 = 0", "x^{2} - 4 = 0"),
        ("x < 4", "x - 4", Some("0"), "x - 4 < 0", "x - 4 < 0"),
    ] {
        let new = of(source, left, right);
        assert_eq!((new.text.as_str(), new.latex.as_str()), (text, latex), "{source}");
        // The printed parts are those of the same text.
        assert_eq!(new.tree, typeset::statement(&read(text, Text).unwrap()), "{source}");
    }
    let alone = written(&expr("x/3"));
    assert_eq!((alone.text.as_str(), alone.latex.as_str()), ("x/3", "\\frac{x}{3}"));
    assert_eq!(alone.tree, typeset::expression(&expr("x/3")));
}
