//! Plain words for the errors of the reader in `abscissa::parser`.
//!
//! That reader names its internal tokens ("expected RParen, found Eq") and reports some errors one
//! token too late. This module belongs to it alone: it goes when the bridge calls another reader.

use abscissa::parser::ParseError;

const MISSING_SIGN: &str =
    "A sign is missing before this place. Products need a star, for example 2*x or x*(y + 1).";

/// The message for the page and the byte of the equation that it is about.
pub(crate) fn explain(equation: &str, error: &ParseError) -> (String, usize) {
    let at = error.position.min(equation.len());
    let text = error.message.as_str();
    // Tokens that the reader has already passed when it complains are single characters.
    let before = equation[..at].trim_end().len().saturating_sub(1);
    let quoted = text.split('\'').nth(1).unwrap_or_default();

    if let Some(token) = text.strip_prefix("unexpected trailing token ") {
        let message = match token {
            "RParen" => "This closing bracket has no opening bracket.",
            "Comma" => "A comma can only stand between the two values of min and max.",
            "Eq" => "An equation has only one equals sign.",
            _ => MISSING_SIGN,
        };
        (message.into(), at)
    } else if let Some(token) = text.strip_prefix("expected RParen, found ") {
        let message = match token {
            "Eof" | "Eq" | "Comma" => "A closing bracket is missing before this place.",
            _ => MISSING_SIGN,
        };
        (message.into(), at)
    } else if text == "unexpected token Eof" {
        (
            "The equation is not complete. A number, x, y or a bracket is missing at the end."
                .into(),
            at,
        )
    } else if text.starts_with("unexpected token ") {
        let sign = &equation[before..=before];
        (
            format!("Before \"{sign}\" a number, x, y or a bracket is missing."),
            before,
        )
    } else if text.starts_with("unexpected character ") {
        (format!("The character \"{quoted}\" is not supported."), at)
    } else if text.starts_with("unknown function ") {
        let message = if matches!(quoted, "x" | "y" | "pi" | "PI") {
            format!(
                "\"{quoted}\" is not a function. Products need a star, for example {quoted}*(y + 1)."
            )
        } else {
            format!(
                "The function \"{quoted}\" is unknown. Known are sin, cos, exp, ln, log, sqrt, abs, sq, neg, min and max."
            )
        };
        (message, start_of_call(equation, at))
    } else if text.starts_with("function ") {
        let message = match quoted {
            "min" | "max" => {
                format!("The function \"{quoted}\" needs two values, separated by a comma.")
            }
            _ => format!("The function \"{quoted}\" needs exactly one value."),
        };
        (message, start_of_call(equation, at))
    } else if text.starts_with("invalid number literal ") {
        (format!("\"{quoted}\" is not a number."), at)
    } else if text.ends_with(" overflows f64") {
        (format!("The number {quoted} is too large."), at)
    } else if text.starts_with("number literal ") {
        let message =
            format!("The number {quoted} has more digits than double precision can hold.");
        (message, at)
    } else {
        ("The equation cannot be read at this place.".into(), at)
    }
}

/// Start of the name of the call whose closing bracket is the last one before `at`. The reader
/// refuses a call after its closing bracket and reports what follows.
fn start_of_call(equation: &str, at: usize) -> usize {
    let bytes = equation.as_bytes();
    let mut open = 0;
    let Some(bracket) = bytes[..at]
        .iter()
        .rposition(|b| *b == b')')
        .and_then(|end| {
            bytes[..=end].iter().rposition(|b| {
                match b {
                    b')' => open += 1,
                    b'(' => open -= 1,
                    _ => {}
                }
                open == 0
            })
        })
    else {
        return at;
    };
    let name = equation[..bracket].trim_end();
    name.trim_end_matches(|c: char| c.is_ascii_alphanumeric() || c == '_')
        .len()
}
