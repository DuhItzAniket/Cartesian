//! `cartesian-cli eval --expr <infix> --x <f64> --interval <lo> <hi>`: value, derivative and interval
//! enclosure of an expression in `x`, printed as one JSON object (schema `cartesian.eval.v1`).
//!
//! `--formula <text>` or `--latex <text>` in place of `--expr` uses the reader of `abscissa::notation` and adds
//! the field `reading`, which says how the formula was read. Without `--x` and `--interval` only this object
//! is printed (schema `cartesian.reading.v1`).
//!
//! Non-finite numbers are printed as `null`: an undefined value, or an enclosure that is unbounded on
//! that side. The exit status is 0 on success. For invalid arguments it is 2, with a message on
//! standard error and nothing on standard output.

use abscissa::notation::{Notation, Reading, Statement, read};
use abscissa::{Interval, Tape, differentiate, parse_expr};

pub const USAGE: &str = "usage: cartesian-cli eval --expr EXPRESSION --x NUMBER --interval LO HI
       cartesian-cli eval (--formula TEXT | --latex TEXT) [--x NUMBER --interval LO HI]

Prints the value and the derivative of an expression in x at one point and an interval that contains
its values on [LO, HI], as one JSON object. Numbers that are not finite are printed as null.
NUMBER, LO and HI are rounded to the nearest double first; interval_domain shows the interval that was used.

EXPRESSION needs every multiplication sign and bracket, as in 2*sin(x). TEXT is a formula as people write it,
as in \"y = 2 sin x\"; the output then also says how it was read, with warnings for ambiguous parts. Without
--x and --interval the formula is only read, and it may be an equation or an inequality.";

/// Longest accepted expression in bytes, which bounds the depth of the tree and so the stack. It does
/// not bound the time: the derivative of a product of n factors takes time of order n^3.
const MAX_EXPR_BYTES: usize = 4096;
/// Enough for the recursive parser, printer and compiler on the deepest expression of that length.
const STACK_BYTES: usize = 256 << 20;

const ONE_FORMULA: &str = "give one of --expr, --formula and --latex";

fn finite(text: &str) -> Result<f64, String> {
    match text.parse::<f64>() {
        Ok(v) if v.is_finite() => Ok(v),
        _ => Err(format!("not a finite number: {text}")),
    }
}

fn json(v: f64) -> String {
    if v.is_finite() { format!("{v:?}") } else { "null".to_string() }
}

/// JSON string literal.
fn quoted(text: &str) -> String {
    let mut out = String::from("\"");
    for c in text.chars() {
        match c {
            '"' | '\\' => out.extend(['\\', c]),
            c if c.is_control() => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out + "\""
}

fn list(items: impl Iterator<Item = String>) -> String {
    format!("[{}]", items.collect::<Vec<_>>().join(","))
}

fn reading_json(r: &Reading) -> String {
    let (kind, details) = match &r.statement {
        Statement::Expression => ("expression", String::new()),
        Statement::Function { name, of } => ("function", format!(",\"name\":{},\"argument\":{}", quoted(name), quoted(of))),
        Statement::Equation => ("equation", String::new()),
        Statement::Inequality(relation) => ("inequality", format!(",\"relation\":{}", quoted(relation.symbol()))),
    };
    format!(
        "{{\"schema\":\"cartesian.reading.v1\",\"statement\":\"{kind}\"{details},\"text\":{},\"latex\":{},\"expression\":{},\
         \"variables\":{},\"parameters\":{},\"warnings\":{},\"rewrites\":{}}}",
        quoted(&r.text),
        quoted(&r.latex),
        quoted(&r.expr.to_string()),
        list(r.variables.iter().map(|v| quoted(v))),
        list(r.parameters.iter().map(|v| quoted(v))),
        list(r.warnings.iter().map(|w| format!("{{\"position\":{},\"message\":{}}}", w.position, quoted(&w.message)))),
        list(r.rewrites.iter().map(|w| {
            format!("{{\"function\":{},\"formula\":{},\"domain\":{}}}", quoted(w.function), quoted(w.formula), quoted(w.domain))
        })),
    )
}

fn evaluate(args: &[String]) -> Result<String, String> {
    let (mut expr, mut reading, mut x, mut interval) = (None, None, None, None);
    let mut rest = args;
    loop {
        rest = match rest {
            [] => break,
            [flag, value, tail @ ..] if flag == "--expr" => {
                if value.len() > MAX_EXPR_BYTES {
                    return Err(format!("the expression is longer than {MAX_EXPR_BYTES} bytes"));
                }
                expr = Some(parse_expr(value).map_err(|e| e.to_string())?);
                tail
            }
            [flag, value, tail @ ..] if flag == "--formula" || flag == "--latex" => {
                let notation = if flag == "--latex" { Notation::Latex } else { Notation::Text };
                if reading.replace(read(value, notation).map_err(|e| e.to_string())?).is_some() {
                    return Err(ONE_FORMULA.into());
                }
                tail
            }
            [flag, value, tail @ ..] if flag == "--x" => {
                x = Some(finite(value)?);
                tail
            }
            [flag, lo, hi, tail @ ..] if flag == "--interval" => {
                interval = Some((finite(lo)?, finite(hi)?));
                tail
            }
            [other, ..] => return Err(format!("unknown or incomplete argument: {other}")),
        };
    }
    if expr.is_some() && reading.is_some() {
        return Err(ONE_FORMULA.into());
    }
    let read_as = reading.as_ref().map(reading_json);
    let f = match (expr, reading, read_as.as_ref()) {
        (Some(e), ..) => e,
        (None, Some(_), Some(json)) if x.is_none() && interval.is_none() => return Ok(json.clone()),
        (None, Some(r), _) => {
            if matches!(r.statement, Statement::Equation | Statement::Inequality(_)) {
                return Err(format!("{} has no value; only an expression or y = f(x) can be evaluated", r.text));
            }
            if let Some(name) = r.expr.free_vars().iter().find(|n| *n != "x") {
                return Err(format!("the formula contains {name}; only formulas in x can be evaluated"));
            }
            r.expr
        }
        (None, None, _) => return Err("--expr is required".into()),
    };
    let x = x.ok_or("--x is required")?;
    let (lo, hi) = interval.ok_or("--interval <lo> <hi> is required")?;
    if lo > hi {
        return Err("--interval needs lo <= hi".into());
    }
    let df = differentiate(&f, "x");
    let compile = |e| Tape::try_compile(e, &["x"]).map_err(|e| e.to_string());
    let tape = compile(&f)?;
    let df_tape = compile(&df)?;
    let (bound, _) = tape.eval_interval(&[Interval::new(lo, hi)]);
    Ok(format!(
        "{{\"schema\":\"cartesian.eval.v1\",\"expression\":\"{f}\",\"derivative\":\"{df}\",\"x\":{},\"value\":{},\
         \"derivative_value\":{},\"interval_domain\":[{},{}],\"interval_bound\":[{},{}],\
         \"interval_method\":\"Abscissa interval arithmetic\"{}}}",
        json(x),
        json(tape.eval_scalar(&[x])),
        json(df_tape.eval_scalar(&[x])),
        json(lo),
        json(hi),
        json(bound.lo),
        json(bound.hi),
        read_as.map_or(String::new(), |r| format!(",\"reading\":{r}")),
    ))
}

pub fn run(args: &[String]) -> i32 {
    let result = std::thread::scope(|scope| {
        let worker = std::thread::Builder::new().stack_size(STACK_BYTES).spawn_scoped(scope, || evaluate(args));
        worker.expect("cannot start the evaluation thread").join()
    });
    match result.unwrap_or_else(|panic| std::panic::resume_unwind(panic)) {
        Ok(line) => {
            println!("{line}");
            0
        }
        Err(message) => {
            eprintln!("cartesian-cli eval: {message}");
            2
        }
    }
}
