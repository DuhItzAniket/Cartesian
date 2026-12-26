//! `cartesian-cli eval --expr <infix> --x <f64> --interval <lo> <hi>`: value, derivative and interval
//! enclosure of an expression in `x`, printed as one JSON object (schema `cartesian.eval.v1`).
//!
//! Non-finite numbers are printed as `null`. The exit status is 0 on success and 2 otherwise.

use abscissa::{Interval, Tape, differentiate, parse_expr};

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
    let tape = Tape::compile(&f, &["x"]);
    let (bound, _) = tape.eval_interval(&[Interval::new(lo, hi)]);
    Ok(format!(
        "{{\"schema\":\"cartesian.eval.v1\",\"expression\":\"{f}\",\"derivative\":\"{df}\",\"x\":{},\"value\":{},\
         \"derivative_value\":{},\"interval_domain\":[{},{}],\"interval_bound\":[{},{}],\
         \"interval_method\":\"Abscissa interval arithmetic\"}}",
        json(x),
        json(tape.eval_scalar(&[x])),
        json(Tape::compile(&df, &["x"]).eval_scalar(&[x])),
        json(lo),
        json(hi),
        json(bound.lo),
        json(bound.hi),
    ))
}

pub fn run(args: &[String]) -> i32 {
    match evaluate(args) {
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
