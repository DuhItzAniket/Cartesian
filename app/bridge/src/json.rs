//! Writes answers that contain text as JSON. The page reads them with the parser of the browser.

use abscissa::notation::typeset::Node;

pub(crate) fn string(text: &str) -> String {
    let mut out = String::with_capacity(text.len() + 2);
    out.push('"');
    for c in text.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            c if (c as u32) < 0x20 || c == '\u{2028}' || c == '\u{2029}' => {
                out.push_str(&format!("\\u{:04x}", c as u32))
            }
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

pub(crate) fn list(items: impl IntoIterator<Item = String>) -> String {
    format!("[{}]", items.into_iter().collect::<Vec<_>>().join(","))
}

pub(crate) fn object(members: &[(&str, String)]) -> String {
    let members: Vec<String> = members
        .iter()
        .map(|(name, value)| format!("{}:{value}", string(name)))
        .collect();
    format!("{{{}}}", members.join(","))
}

pub(crate) fn optional(value: Option<String>) -> String {
    value.unwrap_or_else(|| "null".into())
}

/// A printed formula as nested lists whose first item names the part. `src/formula/tree.ts` has the
/// same names.
pub(crate) fn node(n: &Node) -> String {
    let part = |name: &str, rest: Vec<String>| list(std::iter::once(string(name)).chain(rest));
    match n {
        Node::Number(digits) => part("number", vec![string(digits)]),
        Node::Scientific { digits, exponent } => {
            part("scientific", vec![string(digits), string(exponent)])
        }
        Node::Name { base, index } => part(
            "name",
            vec![string(base), optional(index.as_deref().map(string))],
        ),
        Node::Sign(sign) => part("sign", vec![string(sign)]),
        Node::Times { needed } => part("times", vec![needed.to_string()]),
        Node::Row(parts) => part("row", parts.iter().map(node).collect()),
        Node::Fraction(n, d) => part("fraction", vec![node(n), node(d)]),
        Node::Power(b, e) => part("power", vec![node(b), node(e)]),
        Node::Root { index, of } => {
            part("root", vec![optional(index.as_deref().map(node)), node(of)])
        }
        Node::Brackets(of) => part("brackets", vec![node(of)]),
        Node::Bars(of) => part("bars", vec![node(of)]),
        Node::Call { name, power, of } => part(
            "call",
            vec![string(name), optional(power.as_deref().map(node)), node(of)],
        ),
    }
}
