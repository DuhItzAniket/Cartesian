//! `cartesian-cli eval --expr <infix> --x <f64> --interval <lo> <hi>`: value, derivative and interval
//! enclosure of an expression in `x`, printed as one JSON object (schema `cartesian.eval.v1`).
//!
//! Non-finite numbers are printed as `null`: an undefined value, or an enclosure that is unbounded on
//! that side. The exit status is 0 on success. For invalid arguments it is 2, with a message on
//! standard error and nothing on standard output.

use abscissa::{Interval, Tape, differentiate, parse_expr};

pub const USAGE: &str = "usage: cartesian-cli eval --expr EXPRESSION --x NUMBER --interval LO HI

Prints the value and the derivative of an expression in x at one point and an interval that contains
its values on [LO, HI], as one JSON object. Numbers that are not finite are printed as null.
NUMBER, LO and HI are rounded to the nearest double first; interval_domain shows the interval that was used.";

/// Longest accepted expression in bytes, which bounds the depth of the tree and so the stack. It does
/// not bound the time: the derivative of a product of n factors takes time of order n^3.
const MAX_EXPR_BYTES: usize = 4096;
/// Enough for the recursive parser, printer and compiler on the deepest expression of that length.
const STACK_BYTES: usize = 256 << 20;

fn finite(text: &str) -> Result<f64, String> {
    match text.parse::<f64>() {
        Ok(v) if v.is_finite() => Ok(v),
        _ => Err(format!("not a finite number: {text}")),
    }
}

fn json(v: f64) -> String {
    if v.is_finite() { format!("{v:?}") } else { "null".to_string() }
}

fn evaluate(args: &[String]) -> Result<String, String> {
    let (mut expr, mut x, mut interval) = (None, None, None);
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
    let f = expr.ok_or("--expr is required")?;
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
         \"interval_method\":\"Abscissa interval arithmetic\"}}",
        json(x),
        json(tape.eval_scalar(&[x])),
        json(df_tape.eval_scalar(&[x])),
        json(lo),
        json(hi),
        json(bound.lo),
        json(bound.hi),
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
