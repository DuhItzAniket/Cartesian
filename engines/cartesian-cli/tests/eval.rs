//! Output and exit codes of `cartesian-cli eval`, which `studio/server.py` depends on.

use std::process::Command;

/// Exit code, standard output and standard error.
fn eval(args: &[&str]) -> (Option<i32>, String, String) {
    let out = Command::new(env!("CARGO_BIN_EXE_cartesian-cli")).arg("eval").args(args).output().unwrap();
    (out.status.code(), String::from_utf8(out.stdout).unwrap(), String::from_utf8(out.stderr).unwrap())
}

fn line(expr: &str, x: &str, lo: &str, hi: &str) -> String {
    let (code, stdout, stderr) = eval(&["--expr", expr, "--x", x, "--interval", lo, hi]);
    assert_eq!((code, stderr.as_str()), (Some(0), ""), "{}", expr);
    stdout
}

/// Whole lines, for operations that IEEE 754 rounds correctly and that need no mathematical library.
#[test]
fn output_is_one_json_object() {
    // (expression, x, lo, hi), then the fields after "schema" and before "interval_method".
    let cases = [
        (
            ["max(x, 0) + 1", "2", "-1", "2"],
            r#""expression":"(max(x, 0) + 1)","derivative":"((1 + (x / abs(x))) / 2)","x":2.0,"value":3.0,"derivative_value":1.0,"interval_domain":[-1.0,2.0],"interval_bound":[1.0,3.0]"#,
        ),
        // Undefined value; the enclosure covers the points where the expression is defined.
        (
            ["sqrt(x)", "-1", "0", "4"],
            r#""expression":"sqrt(x)","derivative":"(1 / (2 * sqrt(x)))","x":-1.0,"value":null,"derivative_value":null,"interval_domain":[0.0,4.0],"interval_bound":[0.0,2.0000000000000004]"#,
        ),
        // Unbounded on both sides.
        (
            ["1 / x", "-0.5", "-1", "1"],
            r#""expression":"(1 / x)","derivative":"((-1) / sq(x))","x":-0.5,"value":-2.0,"derivative_value":-4.0,"interval_domain":[-1.0,1.0],"interval_bound":[null,null]"#,
        ),
        // Numbers in exponent notation.
        (
            ["x - x", "1e300", "-1e-300", "5e-324"],
            r#""expression":"(x - x)","derivative":"0","x":1e300,"value":0.0,"derivative_value":0.0,"interval_domain":[-1e-300,5e-324],"interval_bound":[-1.0000000000000002e-300,1.0000000000000002e-300]"#,
        ),
    ];
    for ([expr, x, lo, hi], fields) in cases {
        let expected = format!(r#"{{"schema":"cartesian.eval.v1",{fields},"interval_method":"Abscissa interval arithmetic"}}"#);
        assert_eq!(line(expr, x, lo, hi), expected + "\n");
    }
}

#[test]
fn invalid_arguments_exit_with_status_2_and_print_no_json() {
    let long = format!("x{}", " + x".repeat(1024));
    let cases: [(&[&str], &str); 13] = [
        (&[], "--expr is required"),
        (&["--expr", "x", "--interval", "0", "1"], "--x is required"),
        (&["--expr", "x", "--x", "1"], "--interval <lo> <hi> is required"),
        (&["--expr", "x", "--x", "1", "--interval", "0"], "incomplete argument: --interval"),
        (&["--expr", "x", "--x"], "incomplete argument: --x"),
        (&["--verbose"], "unknown or incomplete argument: --verbose"),
        (&["--expr", "x", "--x", "1", "--interval", "1", "0"], "lo <= hi"),
        (&["--expr", "x", "--x", "nan", "--interval", "0", "1"], "not a finite number: nan"),
        (&["--expr", "x", "--x", "1", "--interval", "0", "inf"], "not a finite number: inf"),
        (&["--expr", "x +", "--x", "1", "--interval", "0", "1"], "parse error"),
        (&["--expr", "1e999", "--x", "1", "--interval", "0", "1"], "overflows"),
        (&["--expr", "x + y", "--x", "1", "--interval", "0", "1"], "variable 'y'"),
        (&["--expr", &long, "--x", "1", "--interval", "0", "1"], "longer than 4096 bytes"),
    ];
    for (args, message) in cases {
        let (code, stdout, stderr) = eval(args);
        assert_eq!((code, stdout.as_str()), (Some(2), ""), "{:?}: {}", args, stderr);
        assert!(stderr.starts_with("cartesian-cli eval: ") && stderr.contains(message), "{:?}: {}", args, stderr);
    }
}

/// `--formula` and `--latex` read formulas as people write them and say how they were read.
#[test]
fn formulas_are_read_and_evaluated() {
    let reading = r#"{"schema":"cartesian.reading.v1","statement":"function","name":"y","argument":"x","text":"y = (1/2)*x","latex":"y = \\frac{1}{2} x","expression":"((1 / 2) * x)","variables":["x"],"parameters":[],"warnings":[{"position":7,"message":"Only one factor belongs to the denominator: a/b c is read as (a/b)*c. For the other meaning write a/(b c)."}],"rewrites":[]}"#;
    assert_eq!(eval(&["--formula", "y = 1/2x"]), (Some(0), format!("{reading}\n"), String::new()));
    let evaluated = eval(&["--formula", "y = 1/2x", "--x", "3", "--interval", "1", "1"]).1;
    let fields = r#"{"schema":"cartesian.eval.v1","expression":"((1 / 2) * x)","derivative":"0.5","x":3.0,"value":1.5,"#;
    assert!(evaluated.starts_with(fields) && evaluated.ends_with(&format!(",\"reading\":{reading}}}\n")), "{evaluated}");

    let (code, stdout, _) = eval(&["--latex", r"\tan x\le y"]);
    assert_eq!(code, Some(0));
    for part in [
        r#""statement":"inequality","relation":"<=""#,
        r#""variables":["x","y"]"#,
        r#""rewrites":[{"function":"tan(u)","formula":"sin(u)/cos(u)","domain":"cos(u) not 0"}]"#,
    ] {
        assert!(stdout.contains(part), "{stdout}");
    }

    let at = ["--x", "1", "--interval", "0", "1"];
    let cases: [(&[&str], &str); 7] = [
        (&["--formula", "x + * 2"], "at character 5: A number, a name or a bracket is missing before this sign."),
        (&["--latex", r"\foo"], "at character 1: The LaTeX command"),
        (&["--formula", "x^2 + y^2 = 1", "--x", "1", "--interval", "0", "1"], "x^2 + y^2 = 1 has no value"),
        (&["--formula", "a x", "--x", "1", "--interval", "0", "1"], "the formula contains a"),
        (&["--formula", "x", "--x", "1"], "--interval <lo> <hi> is required"),
        (&["--formula", "x", "--expr", "x"], "give one of"),
        (&["--formula", "x", "--latex", "x"], "give one of"),
    ];
    for (args, message) in cases {
        let (code, stdout, stderr) = eval(args);
        assert_eq!((code, stdout.as_str()), (Some(2), ""), "{args:?}");
        assert!(stderr.contains(message), "{args:?}: {stderr}");
    }
    let both: Vec<&str> = ["--expr", "2*sin(x)"].into_iter().chain(at).collect();
    let formula: Vec<&str> = ["--formula", "2sin x"].into_iter().chain(at).collect();
    let (old, new) = (eval(&both).1, eval(&formula).1);
    assert!(new.starts_with(old.trim_end().trim_end_matches('}')), "{old}{new}");
}

/// Nesting up to the length limit does not exhaust the stack.
#[test]
fn deeply_nested_expressions_are_evaluated() {
    let nested = |open: &str, n: usize, close: &str| format!("{}x{}", open.repeat(n), close.repeat(n));
    let cases = [
        nested("(", 2047, ")"),
        nested("-", 4095, ""),
        nested("x+", 2047, ""),
        nested("sin(", 300, ")"),
        nested("x*", 100, ""),
    ];
    for expr in cases {
        assert!(line(&expr, "1", "1", "1").starts_with(r#"{"schema":"cartesian.eval.v1","#));
    }
}

#[cfg(unix)]
#[test]
fn an_argument_that_is_not_utf_8_exits_with_status_2() {
    use std::os::unix::ffi::OsStrExt;
    let expr = std::ffi::OsStr::from_bytes(b"x + \xff");
    let out = Command::new(env!("CARGO_BIN_EXE_cartesian-cli")).args(["eval", "--expr"]).arg(expr).output().unwrap();
    assert_eq!((out.status.code(), out.stdout.len()), (Some(2), 0));
    assert!(String::from_utf8_lossy(&out.stderr).contains("not valid UTF-8"));
}
