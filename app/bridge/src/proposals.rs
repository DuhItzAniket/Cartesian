//! Corrections for an equation that cannot be read.
//!
//! The reader names the place of an error and what to write instead. This module makes at most two
//! complete equations from that, which the page offers for a click. Each one was read successfully;
//! nothing is changed without the click.

use abscissa::notation::typeset;

use crate::formula::{read_plain, utf16};
use crate::{Coordinates, Error, ErrorKind, Proposal};

const MOST: usize = 2;

/// Adds proposals to the error, and a clearer message for a bracket that is not closed.
pub(crate) fn explain(text: &str, coordinates: Coordinates, error: &mut Error) {
    let chars: Vec<char> = text.chars().collect();
    let place = error
        .position
        .map_or(chars.len(), |p| characters(&chars, p));
    let mut found = Collector {
        coordinates,
        chosen: Vec::new(),
        trees: Vec::new(),
    };
    if error.kind == ErrorKind::Expression {
        let plain = text.trim();
        let zero = format!("{plain} = 0");
        let (last, note) = match coordinates {
            Coordinates::Plane => ("y", "as a function of x"),
            Coordinates::Space => ("z", "as a height over x and y"),
        };
        let contains_last = |f: crate::Formula| f.difference.free_vars().iter().any(|n| n == last);
        if !read_plain(&zero, coordinates).is_ok_and(contains_last) {
            found.offer(format!("{last} = {plain}"), note);
        }
        found.offer(zero, "where it is zero");
        error.proposals = found.chosen;
        return;
    }
    let brackets = Brackets::of(&chars);
    // \ge and the like are no signs, but the reader names their place.
    let inside = error.message == "A relation stands inside a bracket.";
    let around = match brackets.unclosed {
        None if inside => Brackets::of(&chars[..place]).unclosed,
        open => open,
    };
    if let Some((open, close)) = around.and_then(|o| Some((o, closing(&chars, o)?))) {
        related(&chars, text, open, close, error, &mut found);
        error.proposals = found.chosen;
        return;
    }
    if let Some(open) = brackets.unclosed {
        let end = relation_after(&chars, open).unwrap_or(chars.len());
        error.opening = Some(utf16(text, open));
        error.position = (end < chars.len()).then(|| utf16(text, end));
        let first = chars.iter().position(|c| !c.is_whitespace()) == Some(open);
        let at_start = if first {
            "The bracket at the start is not closed."
        } else {
            "A bracket is not closed."
        };
        error.message = at_start.into();
        let one = brackets.open_at(&chars, open, end);
        let count = if one == 1 {
            "one bracket".into()
        } else {
            format!("{one} brackets")
        };
        error.advice = if end < chars.len() {
            format!(
                "The side ends at the {} sign with {count} open.",
                chars[end]
            )
        } else {
            format!("The formula ends with {count} open.")
        };
        close(&chars, open, end, &mut found);
    } else if let Some(at) = brackets.unopened {
        found.offer(without(&chars, at, at + 1), "without the bracket");
        let start = side_start(&chars, at);
        found.offer(with(&chars, start, "("), "open at the start of the side");
    }
    others(&chars, text, place, error, &mut found);
    error.proposals = found.chosen;
}

struct Collector {
    coordinates: Coordinates,
    chosen: Vec<Proposal>,
    trees: Vec<typeset::Node>,
}

impl Collector {
    fn offer(&mut self, text: String, note: &str) {
        if self.chosen.len() == MOST {
            return;
        }
        let text = text.trim().to_string();
        let Ok(formula) = read_plain(&text, self.coordinates) else {
            return;
        };
        let tree = typeset::statement(&formula.reading);
        if !self.trees.contains(&tree) {
            self.chosen.push(Proposal {
                text,
                note: note.into(),
                tree: tree.clone(),
            });
            self.trees.push(tree);
        }
    }
}

/// The bracket that closes the one at `open`, on whatever side of a relation it stands.
fn closing(chars: &[char], open: usize) -> Option<usize> {
    let mut expected = Vec::new();
    for (i, c) in chars.iter().enumerate().skip(open) {
        match c {
            '(' => expected.push(')'),
            '[' => expected.push(']'),
            '{' => expected.push('}'),
            ')' | ']' | '}' if expected.pop() != Some(*c) => return None,
            _ => {}
        }
        if expected.is_empty() {
            return Some(i);
        }
    }
    None
}

/// The relation stands inside a closed bracket, as in `y = x^2 {x > 0}` or `(y = x)`.
fn related(
    chars: &[char],
    text: &str,
    open: usize,
    close: usize,
    error: &mut Error,
    found: &mut Collector,
) {
    let is_equation = relation_after(chars, open).is_some_and(|i| i < close && chars[i] == '=');
    error.position = Some(utf16(text, open));
    (error.message, error.advice) = if is_equation {
        (
            "An equation inside brackets cannot be read.".into(),
            "Write it without brackets around it.".into(),
        )
    } else {
        (
            "A condition inside brackets cannot be read.".into(),
            "Write the formula alone.".into(),
        )
    };
    // In LaTeX the sign of a bracket can be \{ or \left\{, and the one at the end \right\}.
    let before = |end: usize| {
        let head: String = chars[..end].iter().collect();
        let head = head.strip_suffix('\\').unwrap_or(&head);
        let word = ["\\left", "\\right"].into_iter();
        let head = word.fold(head, |h, w| h.trim_end().strip_suffix(w).unwrap_or(h));
        head.chars().count()
    };
    let (head, tail) = (&chars[..before(open)], &chars[close + 1..]);
    if is_equation {
        let parts = [head, &chars[open + 1..before(close)], tail];
        found.offer(parts.concat().iter().collect(), "without the brackets");
    } else {
        found.offer(
            [head, tail].concat().iter().collect(),
            "without the condition",
        );
    }
}

struct Brackets {
    /// Innermost opening bracket without a partner in its side of the equation.
    unclosed: Option<usize>,
    unopened: Option<usize>,
}

impl Brackets {
    fn of(chars: &[char]) -> Self {
        let mut open: Vec<usize> = Vec::new();
        let mut unopened = None;
        for (i, c) in chars.iter().enumerate() {
            match c {
                '(' | '[' | '{' => open.push(i),
                ')' | ']' | '}' => {
                    if open.pop().is_none() && unopened.is_none() {
                        unopened = Some(i);
                    }
                }
                _ if is_relation(*c) && !open.is_empty() => break,
                _ => {}
            }
        }
        Brackets {
            unclosed: open.last().copied(),
            unopened,
        }
    }

    fn open_at(&self, chars: &[char], from: usize, end: usize) -> usize {
        let start = side_start(chars, from);
        let count = |set: [char; 3]| chars[start..end].iter().filter(|c| set.contains(c)).count();
        count(['(', '[', '{'])
            .saturating_sub(count([')', ']', '}']))
            .max(1)
    }
}

fn close(chars: &[char], open: usize, end: usize, found: &mut Collector) {
    let mut depth = 0;
    let (mut last_power, mut first_sum) = (None, None);
    let mut has_sum = false;
    for i in open + 1..end {
        match chars[i] {
            '(' | '[' | '{' => depth += 1,
            ')' | ']' | '}' => depth -= 1,
            '^' if depth == 0 && has_sum => last_power = Some(i),
            '+' | '-' | '−'
                if depth == 0
                    && i > open + 1
                    && !previous(chars, i).is_some_and(|c| "^*/(+-".contains(c)) =>
            {
                has_sum = true;
                first_sum.get_or_insert(i);
            }
            _ => {}
        }
    }
    let sign = match chars[open] {
        '[' => "]",
        '{' => "}",
        _ => ")",
    };
    let mut at = |place: usize, note: Option<&str>| {
        let place = trimmed(chars, place);
        let note = note.map_or_else(
            || format!("close after {}", word_before(chars, place)),
            str::to_string,
        );
        found.offer(with(chars, place, sign), &note);
    };
    if let Some(place) = last_power {
        at(place, None);
    }
    match chars.get(end) {
        Some(relation) => at(end, Some(&format!("close before {relation}"))),
        None => at(end, Some("close at the end")),
    }
    if let Some(place) = first_sum {
        at(place, None);
    }
}

fn others(chars: &[char], text: &str, place: usize, error: &Error, found: &mut Collector) {
    let at = chars.get(place).copied();
    // Signs without a right side, and an empty right side.
    let end = trimmed(chars, chars.len());
    if at.is_none() || place >= end {
        if chars[..end].last().copied().is_some_and(is_relation) {
            found.offer(format!("{} 0", text.trim_end()), "with 0 on the right");
        }
        let mut short = end;
        while short > 0 && "+-−*/^·×÷".contains(chars[short - 1]) {
            short = trimmed(chars, short - 1);
        }
        if short < end {
            found.offer(chars[..short].iter().collect(), "without the last sign");
        }
    }
    if error.message.starts_with("Two equals signs") {
        found.offer(text.replace("==", "="), "one equals sign");
    }
    if error.message.contains("more than one relation") {
        let relations: Vec<usize> = (0..chars.len())
            .filter(|&i| is_relation(chars[i]) && !(i > 0 && is_relation(chars[i - 1])))
            .collect();
        if let [first, second, ..] = relations[..] {
            let after = (first..chars.len())
                .find(|&i| !is_relation(chars[i]))
                .unwrap_or(first);
            found.offer(chars[..second].iter().collect(), "the first part");
            found.offer(chars[after..].iter().collect(), "the second part");
        }
    }
    let digit = |i: usize| chars.get(i).is_some_and(char::is_ascii_digit);
    if at == Some(',') && place > 0 && digit(place - 1) && digit(place + 1) {
        found.offer(replaced(chars, place, place + 1, "."), "decimal point");
    }
    if error.message.contains("mixed number") || error.message.starts_with("Two numbers") {
        found.offer(with(chars, place, " + "), "the sum");
        found.offer(with(chars, place, "*"), "the product");
    }
    if error.message.contains("^-1 can mean") {
        for (i, _) in text.match_indices("^") {
            let rest = &text[i..];
            let Some(exponent) = ["^-1", "^(-1)", "^{-1}"]
                .into_iter()
                .find(|e| rest.starts_with(e))
            else {
                continue;
            };
            let name = text[..i].trim_end_matches(|c: char| !c.is_ascii_alphabetic());
            let start = name
                .trim_end_matches(|c: char| c.is_ascii_alphabetic())
                .len();
            let function = &text[start..i];
            found.offer(
                format!("{}1/{function}{}", &text[..start], &rest[exponent.len()..]),
                "the reciprocal",
            );
        }
    }
    if error.message.starts_with("The inverse function") {
        inverse(text, found);
    }
    if error.message.contains("missing before this sign") {
        found.offer(without(chars, place, place + 1), "without this sign");
        let before = trimmed(chars, place);
        if before > 0 {
            found.offer(
                without(chars, before - 1, before),
                "without the sign before it",
            );
        }
    }
    if (error.message.contains("cannot be read") || error.message.contains("no meaning"))
        && at.is_some()
    {
        found.offer(without(chars, place, place + 1), "without this character");
    }
}

/// `y = arcsin(u)` is a part of `u = sin(y)`.
fn inverse(text: &str, found: &mut Collector) {
    let Some((left, right)) = text.split_once('=') else {
        return;
    };
    let (left, right) = (left.trim(), right.trim());
    let word: String = right
        .chars()
        .take_while(char::is_ascii_alphabetic)
        .collect();
    let name = ["arc", "ar", "a"]
        .iter()
        .find_map(|p| word.strip_prefix(p))
        .unwrap_or(&word);
    let argument = right[word.len()..].trim();
    let whole = argument.starts_with('(') && {
        let mut depth = 0;
        let end = argument.char_indices().find(|(_, c)| {
            depth += (*c == '(') as i32 - (*c == ')') as i32;
            depth == 0
        });
        end.is_some_and(|(i, _)| i + 1 == argument.len())
    };
    if whole && !left.is_empty() {
        let inner = &argument[1..argument.len() - 1];
        found.offer(format!("{inner} = {name}({left})"), "with all branches");
    }
}

fn is_relation(c: char) -> bool {
    matches!(c, '=' | '<' | '>' | '≤' | '≥')
}

fn relation_after(chars: &[char], from: usize) -> Option<usize> {
    (from..chars.len()).find(|&i| is_relation(chars[i]))
}

/// First character of the side of the equation in which `place` lies.
fn side_start(chars: &[char], place: usize) -> usize {
    let after = (0..place)
        .rev()
        .find(|&i| is_relation(chars[i]))
        .map_or(0, |i| i + 1);
    (after..place)
        .find(|&i| !chars[i].is_whitespace())
        .unwrap_or(after)
}

/// End of the text before `end` without the spaces there.
fn trimmed(chars: &[char], end: usize) -> usize {
    chars[..end]
        .iter()
        .rposition(|c| !c.is_whitespace())
        .map_or(0, |i| i + 1)
}

fn previous(chars: &[char], i: usize) -> Option<char> {
    chars[..i]
        .iter()
        .rev()
        .find(|c| !c.is_whitespace())
        .copied()
}

/// The number, name or bracket that ends at `end`, for a short remark.
fn word_before(chars: &[char], end: usize) -> String {
    let part = |c: &char| c.is_alphanumeric() || *c == '.' || *c == '_';
    let start = chars[..end]
        .iter()
        .rposition(|c| !part(c))
        .map_or(0, |i| i + 1);
    let word: String = chars[start.min(end.saturating_sub(1))..end]
        .iter()
        .collect();
    if word.chars().count() > 8 {
        "this part".into()
    } else {
        word
    }
}

fn characters(chars: &[char], units: u32) -> usize {
    let mut seen = 0;
    chars
        .iter()
        .position(|c| {
            let here = seen >= units;
            seen += c.len_utf16() as u32;
            here
        })
        .unwrap_or(chars.len())
}

fn replaced(chars: &[char], from: usize, to: usize, by: &str) -> String {
    let (head, tail): (String, String) =
        (chars[..from].iter().collect(), chars[to..].iter().collect());
    format!("{head}{by}{tail}")
}

fn with(chars: &[char], at: usize, inserted: &str) -> String {
    replaced(chars, at, at, inserted)
}

fn without(chars: &[char], from: usize, to: usize) -> String {
    replaced(chars, from, to, "")
}
