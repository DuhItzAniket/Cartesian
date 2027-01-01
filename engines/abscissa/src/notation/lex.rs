//! Characters to tokens for [`super::read`], for plain text and for LaTeX.

use super::{NotationError, Relation, Warning, error, shorten};
use crate::ast::{LATEX_GREEK, is_identifier};
use crate::parser::literal_value;
use std::f64::consts::{E, PI};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(super) enum Bracket {
    Round,
    Square,
    Curly,
    /// Braces of LaTeX and raised digits, which show no bracket.
    Group,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(super) enum Func {
    Sin,
    Cos,
    Tan,
    Cot,
    Sec,
    Csc,
    Sinh,
    Cosh,
    Tanh,
    Coth,
    Sech,
    Csch,
    Exp,
    Ln,
    /// `log`, with or without a base.
    Log,
    Log2,
    Log10,
    Abs,
    Square,
    Neg,
    Min,
    Max,
    /// `root_n`
    Root,
}

impl Func {
    pub(super) fn name(self) -> &'static str {
        FUNCTIONS.iter().find(|(_, f)| *f == self).map_or("", |(n, _)| n)
    }
}

/// The first name of a function is the one used in messages.
const FUNCTIONS: [(&str, Func); 28] = [
    ("sin", Func::Sin),
    ("cos", Func::Cos),
    ("tan", Func::Tan),
    ("cot", Func::Cot),
    ("cotg", Func::Cot),
    ("ctg", Func::Cot),
    ("sec", Func::Sec),
    ("csc", Func::Csc),
    ("cosec", Func::Csc),
    ("sinh", Func::Sinh),
    ("cosh", Func::Cosh),
    ("tanh", Func::Tanh),
    ("coth", Func::Coth),
    ("sech", Func::Sech),
    ("csch", Func::Csch),
    ("cosech", Func::Csch),
    ("exp", Func::Exp),
    ("ln", Func::Ln),
    ("log", Func::Log),
    ("log2", Func::Log2),
    ("log10", Func::Log10),
    ("lg", Func::Log10),
    ("abs", Func::Abs),
    ("sq", Func::Square),
    ("neg", Func::Neg),
    ("min", Func::Min),
    ("max", Func::Max),
    ("root", Func::Root),
];

/// Names of two letters that are used in some countries. They count only where a function can stand, and
/// with a warning, because they can also be a product.
const SHORT: [(&str, Func); 5] =
    [("tg", Func::Tan), ("sh", Func::Sinh), ("ch", Func::Cosh), ("th", Func::Tanh), ("ld", Func::Log2)];

/// Words with an argument that are refused, so that they do not become a product of letters, and what to
/// write instead.
const UNKNOWN: [(&str, &str); 33] = [
    ("sine", "Write sin(x)."),
    ("sen", "Write sin(x)."),
    ("cosine", "Write cos(x)."),
    ("tangent", "Write tan(x)."),
    ("cotan", "Write cot(x)."),
    ("loge", "Write ln(x)."),
    ("sinc", "Write sin(x)/x."),
    ("sgn", "Write x/abs(x), which is undefined at 0."),
    ("sign", "Write x/abs(x), which is undefined at 0."),
    ("signum", "Write x/abs(x), which is undefined at 0."),
    ("floor", KNOWN),
    ("ceil", KNOWN),
    ("ceiling", KNOWN),
    ("round", KNOWN),
    ("mod", KNOWN),
    ("erf", KNOWN),
    ("erfc", KNOWN),
    ("cis", KNOWN),
    ("det", KNOWN),
    ("lim", KNOWN),
    ("Re", KNOWN),
    ("Im", KNOWN),
    ("Si", KNOWN),
    ("Ci", KNOWN),
    ("Ei", KNOWN),
    ("Ai", KNOWN),
    ("Bi", KNOWN),
    ("if", CONDITION),
    ("for", CONDITION),
    ("where", CONDITION),
    ("when", CONDITION),
    ("and", CONDITION),
    ("otherwise", CONDITION),
];

const KNOWN: &str = "Known are sin, cos, tan, cot, sec, csc, sinh, cosh, tanh, exp, ln, log, sqrt, abs, min and max. \
                     Put * between letters that are to be multiplied.";
const CONDITION: &str = "Conditions cannot be read. Write the formula alone, and * between letters that are to be multiplied.";

fn unknown_word<T>(word: &str, at: usize) -> Result<T, NotationError> {
    let suggestion = UNKNOWN.iter().find(|(w, _)| *w == word).map_or(KNOWN, |(_, s)| *s);
    let kind = if suggestion == CONDITION { "word" } else { "function" };
    error(at, format!("The {kind} {} is not known.", shorten(word)), suggestion)
}

/// Inverse functions, which the expression type cannot represent.
const INVERSE: [&str; 21] = [
    "arcsin", "arccos", "arctan", "arccot", "arcsec", "arccsc", "arsinh", "arcosh", "artanh", "arcsinh", "arccosh",
    "arctanh", "asin", "acos", "atan", "acot", "asinh", "acosh", "atanh", "arctg", "atan2",
];

/// Capital Greek letters that do not look like Latin ones. The capital pi is the product sign and is left out.
const CAPITAL_GREEK: [(char, &str); 9] = [
    ('Γ', "Gamma"),
    ('Δ', "Delta"),
    ('Θ', "Theta"),
    ('Λ', "Lambda"),
    ('Ξ', "Xi"),
    ('Σ', "Sigma"),
    ('Φ', "Phi"),
    ('Ψ', "Psi"),
    ('Ω', "Omega"),
];

/// Letters that LaTeX writes as a command: Greek ones, and those for the reduced Planck constant and for
/// a length.
pub(super) fn is_greek(name: &str) -> bool {
    LATEX_GREEK.contains(&name) || matches!(name, "hbar" | "ell") || CAPITAL_GREEK.iter().any(|(_, n)| *n == name)
}

/// `Some(true)` for the variant of a Greek letter that has two forms, `Some(false)` for the other one.
/// Both forms give one name.
fn form(letter: char) -> Option<bool> {
    match letter {
        'φ' | 'ε' | 'ϑ' | 'ϱ' | 'ς' => Some(true),
        'ϕ' | 'ϵ' | 'θ' | 'ρ' | 'σ' => Some(false),
        _ => None,
    }
}

fn greek_letter(c: char) -> Option<&'static str> {
    // The order of LATEX_GREEK is that of the alphabet, without omicron, pi and the final sigma.
    let small = "αβγδεζηθικλμνξρστυφχψω";
    let index = match c {
        'υ' => return None,
        'ϕ' => return Some("phi"),
        'ϑ' => return Some("theta"),
        'ϵ' => return Some("epsilon"),
        'ϱ' => return Some("rho"),
        'ς' => return Some("sigma"),
        'µ' => return Some("mu"),
        'ℏ' | 'ħ' => return Some("hbar"),
        'ℓ' => return Some("ell"),
        _ => small.chars().filter(|&g| g != 'υ').position(|g| g == c),
    };
    match index {
        Some(i) => LATEX_GREEK.get(i).copied(),
        None => CAPITAL_GREEK.iter().find(|(g, _)| *g == c).map(|(_, n)| *n),
    }
}

/// Names of a system of differential equations, in which a name with a prime is an unknown of its own.
pub(super) fn has_primes(names: &[&str]) -> bool {
    names.iter().any(|n| n.ends_with('\''))
}

/// The plain character for full-width forms, which some keyboards for East Asian scripts produce, and for
/// the italic letters of formulas in documents. Other styles, such as bold, can mean another quantity.
fn plain(c: char) -> char {
    const GREEK: &str = "ΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΘΣΤΥΦΧΨΩ∇αβγδεζηθικλμνξοπρςστυφχψω∂ϵϑϰϕϱϖ";
    let from = |start: char, n: u32| char::from_u32(start as u32 + n).unwrap_or(c);
    match c as u32 {
        n @ 0xff01..=0xff5e => from('!', n - 0xff01),
        n @ 0x1d434..=0x1d44d => from('A', n - 0x1d434),
        n @ 0x1d44e..=0x1d467 => from('a', n - 0x1d44e),
        n @ 0x1d6e2..=0x1d71b => GREEK.chars().nth((n - 0x1d6e2) as usize).unwrap_or(c),
        n @ 0x1d7ce..=0x1d7ff => from('0', (n - 0x1d7ce) % 10),
        0x210e => 'h',
        // Increment and ohm sign.
        0x2206 => 'Δ',
        0x2126 => 'Ω',
        _ => c,
    }
}

/// Numerator and denominator of a fraction sign.
fn fraction(c: char) -> Option<(f64, f64)> {
    let (n, d) = match c {
        '½' => (1, 2),
        '⅓' => (1, 3),
        '⅔' => (2, 3),
        '¼' => (1, 4),
        '¾' => (3, 4),
        '⅕' => (1, 5),
        '⅖' => (2, 5),
        '⅗' => (3, 5),
        '⅘' => (4, 5),
        '⅙' => (1, 6),
        '⅚' => (5, 6),
        '⅐' => (1, 7),
        '⅛' => (1, 8),
        '⅜' => (3, 8),
        '⅝' => (5, 8),
        '⅞' => (7, 8),
        '⅑' => (1, 9),
        '⅒' => (1, 10),
        _ => return None,
    };
    Some((f64::from(n), f64::from(d)))
}

fn raised(c: char) -> Option<char> {
    "⁰¹²³⁴⁵⁶⁷⁸⁹".chars().position(|s| s == c).and_then(|d| char::from_digit(d as u32, 10))
}

/// Signs and letters that can stand in a raised exponent beside digits.
fn raised_sign(c: char) -> bool {
    matches!(c, '⁺' | '⁻' | 'ⁿ' | 'ⁱ')
}

fn lowered(c: char) -> Option<char> {
    "₀₁₂₃₄₅₆₇₈₉".chars().position(|s| s == c).and_then(|d| char::from_digit(d as u32, 10))
}

#[derive(Debug, Clone, PartialEq)]
pub(super) enum Tok {
    /// A decimal literal.
    Num(f64),
    /// π or e.
    Const(f64),
    Name(String),
    Func(Func),
    Plus,
    Minus,
    Times,
    Over,
    Caret,
    /// Introduces the base of a logarithm or the index of a root.
    Sub,
    Comma,
    Open(Bracket),
    Close(Bracket),
    /// A bar that can open or close. [`super::bars`] decides.
    Bar,
    OpenBar,
    CloseBar,
    /// `None` is the equals sign.
    Rel(Option<Relation>),
    Frac,
    /// Square root and cube root.
    Root(i64),
    End,
}

#[derive(Debug, Clone)]
pub(super) struct Item {
    pub(super) tok: Tok,
    pub(super) at: usize,
    /// No space before this token.
    pub(super) glued: bool,
    /// A new line starts between the token before and this one.
    pub(super) new_line: bool,
}

#[derive(Debug, Clone, PartialEq)]
enum Word {
    Known(Tok),
    Inverse,
}

/// Names of constants, functions and Greek letters. `greek` is false inside a run of letters in LaTeX,
/// where the letter ξ is written `\xi`, and `xi` shows a product.
fn known_word(word: &str, greek: bool) -> Option<Word> {
    if INVERSE.contains(&word) {
        return Some(Word::Inverse);
    }
    let tok = match word {
        "sqrt" => Tok::Root(2),
        "cbrt" => Tok::Root(3),
        "pi" | "Pi" | "PI" if greek => Tok::Const(PI),
        _ if greek && is_greek(word) => Tok::Name(word.to_string()),
        _ => Tok::Func(FUNCTIONS.iter().find(|(n, _)| *n == word)?.1),
    };
    Some(Word::Known(tok))
}

fn inverse_error<T>(word: &str, at: usize) -> Result<T, NotationError> {
    let name = ["arc", "ar", "a"].iter().find_map(|p| word.strip_prefix(p)).unwrap_or(word);
    let name = match name {
        "tg" | "tan2" => "tan",
        _ => name,
    };
    let product = if word == format!("a{name}") { format!(" For a times {name}(x) write a*{name}(x).") } else { String::new() };
    error(
        at,
        format!("The inverse function {word} is not available."),
        format!("The curve y = {word}(x) is a part of x = {name}(y).{product}"),
    )
}

pub(super) struct Lexer<'a> {
    chars: Vec<char>,
    i: usize,
    latex: bool,
    names: &'a [&'a str],
    /// A declared name ends in a prime. Otherwise primes and dots are refused like before.
    primed: bool,
    /// Dots above the name that is read next.
    dots: usize,
    items: Vec<Item>,
    space: bool,
    new_line: bool,
    /// Greek letters with two forms, and the form that was used first.
    forms: Vec<(&'static str, bool)>,
    /// Arguments that LaTeX still has to read. Without braces an argument is one character.
    pending: usize,
    stack: Vec<usize>,
    /// `\left` (true) or `\right` was just read.
    side: Option<bool>,
    pub(super) warnings: Vec<Warning>,
}

impl<'a> Lexer<'a> {
    pub(super) fn new(input: &str, latex: bool, names: &'a [&'a str]) -> Self {
        Lexer {
            chars: input.chars().map(plain).collect(),
            i: 0,
            latex,
            names,
            primed: has_primes(names),
            dots: 0,
            items: Vec::new(),
            space: false,
            new_line: false,
            forms: Vec::new(),
            pending: 0,
            stack: Vec::new(),
            side: None,
            warnings: Vec::new(),
        }
    }

    /// Counts the primes at the present place and skips them. In LaTeX they can also be written as an exponent.
    fn primes(&mut self) -> usize {
        let mut count = 0;
        while let Some(c) = self.peek(0) {
            count += match c {
                '\'' | '‘' | '’' | '′' => 1,
                '"' | '“' | '”' | '″' => 2,
                '‴' => 3,
                '⁗' => 4,
                _ => match self.raised_primes() {
                    Some((n, end)) => {
                        self.i = end;
                        count += n;
                        continue;
                    }
                    None => break,
                },
            };
            self.i += 1;
        }
        count
    }

    /// The number of primes in `^\prime` or `^{\prime\prime}`, and the end of this exponent.
    fn raised_primes(&self) -> Option<(usize, usize)> {
        let skip = |i| self.end_of(i, char::is_whitespace);
        let prime = |i: usize| {
            let end = i + "\\prime".len();
            let whole = self.chars[i..].iter().take(6).copied().eq("\\prime".chars()) && !self.chars.get(end).is_some_and(|c| c.is_ascii_alphabetic());
            whole.then_some(end)
        };
        if !self.latex || self.peek(0) != Some('^') {
            return None;
        }
        let start = skip(self.i + 1);
        if self.chars.get(start) != Some(&'{') {
            return prime(start).map(|end| (1, end));
        }
        let (mut count, mut i) = (0, skip(start + 1));
        while let Some(end) = prime(i) {
            count += 1;
            i = skip(end);
        }
        (count > 0 && self.chars.get(i) == Some(&'}')).then_some((count, i + 1))
    }

    /// Pushes a name together with the primes that follow it and the dots above it.
    fn push_name(&mut self, mut name: String, at: usize) -> Result<(), NotationError> {
        let dots = std::mem::take(&mut self.dots);
        let (start, primes) = (self.i, if self.primed { self.primes() } else { 0 });
        if dots + primes > 0 {
            name.extend(std::iter::repeat_n('\'', dots + primes));
            if !self.names.contains(&name.as_str()) {
                let place = if dots > 0 { at } else { start };
                return error(place, format!("{} is not an unknown of this system.", shorten(&name)), "Write an equation for it.");
            }
        }
        self.push(Tok::Name(name), at);
        Ok(())
    }

    pub(super) fn run(mut self) -> Result<(Vec<Item>, Vec<Warning>), NotationError> {
        while let Some(&c) = self.chars.get(self.i) {
            self.next(c)?;
        }
        let end = self.chars.len();
        self.push(Tok::End, end);
        Ok((self.items, self.warnings))
    }

    fn peek(&self, ahead: usize) -> Option<char> {
        self.chars.get(self.i + ahead).copied()
    }

    fn push(&mut self, tok: Tok, at: usize) {
        self.items.push(Item { tok, at, glued: !self.space, new_line: self.new_line });
        self.space = false;
        self.new_line = false;
        self.side = None;
    }

    fn warn(&mut self, position: usize, message: String) {
        self.warnings.push(Warning { position, message });
    }

    fn text(&self, from: usize, to: usize) -> String {
        self.chars[from..to].iter().collect()
    }

    /// End of the run of characters from `from` on that satisfy `keep`.
    fn end_of(&self, from: usize, keep: impl Fn(char) -> bool) -> usize {
        self.chars[from..].iter().position(|&c| !keep(c)).map_or(self.chars.len(), |n| from + n)
    }

    fn skip_spaces(&mut self) {
        self.i = self.end_of(self.i, char::is_whitespace);
    }

    fn take_pending(&mut self) -> bool {
        let was = self.pending > 0;
        self.pending = self.pending.saturating_sub(1);
        was
    }

    fn single(&mut self, tok: Tok) {
        self.push(tok, self.i);
        self.i += 1;
    }

    fn next(&mut self, c: char) -> Result<(), NotationError> {
        let at = self.i;
        // U+2061 marks the application of a function, the others have no width and come with copied text.
        let invisible = matches!(
            c,
            '\u{ad}' | '\u{200b}'..='\u{200f}' | '\u{2060}' | '\u{2061}' | '\u{feff}' | '\u{fe00}'..='\u{fe0f}'
        );
        if c.is_whitespace() || invisible || (self.latex && matches!(c, '$' | '~')) {
            self.space = true;
            self.new_line |= matches!(c, '\n' | '\r' | '\u{b}' | '\u{c}' | '\u{85}' | '\u{2028}' | '\u{2029}');
            self.i += 1;
            return Ok(());
        }
        match c {
            '0'..='9' | '.' => return self.number(c),
            '+' => self.single(Tok::Plus),
            '-' | '−' | '–' | '—' | '\u{2010}' | '\u{2011}' => self.single(Tok::Minus),
            '*' if self.peek(1) == Some('*') => {
                self.push(Tok::Caret, at);
                self.i += 2;
            }
            '*' | '×' | '·' | '⋅' | '∙' | '∗' | '•' | '\u{2062}' => self.single(Tok::Times),
            '/' | '÷' | '∕' | '⁄' => self.single(Tok::Over),
            '^' => {
                self.single(Tok::Caret);
                self.pending += self.latex as usize;
            }
            ',' => self.single(Tok::Comma),
            '=' if self.peek(1) == Some('=') => {
                return error(at, "Two equals signs follow each other.", "Write one equals sign, as in x^2 + y^2 = 9.");
            }
            '=' => self.single(Tok::Rel(None)),
            '<' | '>' => {
                let or_equal = self.peek(1) == Some('=');
                self.push(Tok::Rel(Some(Relation::new(c == '<', or_equal))), at);
                self.i += 1 + or_equal as usize;
            }
            '≤' | '⩽' | '≦' => self.single(Tok::Rel(Some(Relation::LessEqual))),
            '≥' | '⩾' | '≧' => self.single(Tok::Rel(Some(Relation::GreaterEqual))),
            '(' => self.open(Bracket::Round),
            ')' => self.close(Bracket::Round),
            '[' if self.latex && matches!(self.items.last(), Some(Item { tok: Tok::Root(_), .. })) => {
                // The index of a root, for example \sqrt[3]{x}. The radicand is still pending afterwards.
                self.stack.push(self.pending);
                self.pending = 0;
                self.single(Tok::Sub);
            }
            '[' => self.open(Bracket::Square),
            ']' => self.close(Bracket::Square),
            '{' => self.open(if self.latex { Bracket::Group } else { Bracket::Curly }),
            '}' => self.close(if self.latex { Bracket::Group } else { Bracket::Curly }),
            '|' | '∣' => {
                let tok = match self.side {
                    Some(true) => Tok::OpenBar,
                    Some(false) => Tok::CloseBar,
                    None => Tok::Bar,
                };
                self.single(tok);
            }
            '√' => self.single(Tok::Root(2)),
            '∛' => self.single(Tok::Root(3)),
            '∜' => self.single(Tok::Root(4)),
            'π' => {
                self.take_pending();
                self.i += 1;
                self.push(Tok::Const(PI), at);
                self.refuse_index("π", at)?;
            }
            '\\' if self.latex => return self.command(),
            '\\' => {
                return error(
                    at,
                    "A backslash belongs to LaTeX, but this field reads plain text.",
                    "Write sin(x) instead of \\sin(x), or switch the field to LaTeX.",
                );
            }
            'a'..='z' | 'A'..='Z' | '_' => return self.word(),
            _ if raised(c).is_some() || raised_sign(c) => return self.raised_exponent(),
            _ => {
                if let Some((n, d)) = fraction(c) {
                    self.take_pending();
                    for tok in [Tok::Frac, Tok::Num(n), Tok::Num(d)] {
                        self.push(tok, at);
                    }
                    self.i += 1;
                    return Ok(());
                }
                if let Some(name) = greek_letter(c) {
                    if let Some(form) = form(c) {
                        self.check_form(name, form, at);
                    }
                    let alone = self.take_pending();
                    self.i += 1;
                    return self.name(name.to_string(), at, !alone);
                }
                return unknown_character(c, at);
            }
        }
        Ok(())
    }

    /// Warn if both forms of a Greek letter occur, which give one name.
    fn check_form(&mut self, name: &'static str, form: bool, at: usize) {
        match self.forms.iter().find(|(n, _)| *n == name) {
            Some((_, first)) if *first != form => {
                self.warn(at, format!("The two forms of the letter {name} are read as one name. Use an index to tell them apart, as in {name}_1."));
            }
            Some(_) => {}
            None => self.forms.push((name, form)),
        }
    }

    fn open(&mut self, bracket: Bracket) {
        self.take_pending();
        self.stack.push(self.pending);
        self.pending = 0;
        self.single(Tok::Open(bracket));
    }

    /// Also closes the index of a root in LaTeX.
    fn close(&mut self, bracket: Bracket) {
        self.pending = self.stack.pop().unwrap_or(0);
        self.single(Tok::Close(bracket));
    }

    fn number(&mut self, first: char) -> Result<(), NotationError> {
        let at = self.i;
        if self.take_pending() && self.latex && first != '.' {
            self.i += 1;
            self.push(Tok::Num(f64::from(first as u32 - '0' as u32)), at);
            return Ok(());
        }
        let digit = |c: char| c.is_ascii_digit();
        self.i = self.end_of(at, digit);
        let mut literal = self.text(at, self.i);
        let comma = self.latex && self.chars[self.i..].starts_with(&['{', ',', '}']);
        if comma || self.peek(0) == Some('.') {
            let fraction = self.i + if comma { 3 } else { 1 };
            self.i = self.end_of(fraction, digit);
            literal = format!("{}.{}", literal, self.text(fraction, self.i));
            if comma && self.i - fraction == 3 {
                self.warn(at, format!("The comma is read as a decimal comma, so the number is {}.", shorten(&literal)));
            }
        }
        if literal == "." {
            return error(at, "A decimal point stands without digits.", "Write a number such as 0.5, or * for a product.");
        }
        if matches!(self.peek(0), Some('e' | 'E')) {
            let signed = matches!(self.peek(1), Some('+' | '-'));
            let digits = self.i + 1 + signed as usize;
            let end = self.end_of(digits.min(self.chars.len()), digit);
            if end > digits {
                // 2e-3 could be 2*e - 3, but not 1e-9 or 1.6e-19.
                let factor = self.chars.get(end).is_some_and(|&c| c.is_alphabetic() || matches!(c, '(' | '\\' | '√'));
                let exponent = matches!(self.items.last(), Some(Item { tok: Tok::Caret, .. }));
                let short = signed && end - digits == 1 && literal != "1" && !literal.contains('.');
                if self.peek(0) == Some('e') && (factor || exponent || short) {
                    let rest = self.text(self.i + 1, end);
                    let (text, sign) = (self.text(at, end), if signed { "" } else { "*" });
                    self.warn(at, format!(
                        "{} is read as a number in scientific notation. For Euler's number write {}*e{sign}{}.",
                        shorten(&text), shorten(&literal), shorten(&rest)
                    ));
                }
                literal.push_str(&self.text(self.i, end));
                self.i = end;
            }
        } else if self.latex
            && let Some((exponent, end)) = self.power_of_ten()
        {
            literal = format!("{literal}e{exponent}");
            self.i = end;
        }
        let value = literal_value(&literal, at).map_err(|_| match literal.parse::<f64>() {
            Ok(v) if v.is_finite() => NotationError {
                position: at,
                message: format!("The number {} has more digits than can be stored and would become {:?}.", shorten(&literal), v),
                suggestion: format!("Write {v:?} if that number is meant."),
            },
            _ => NotationError {
                position: at,
                message: format!("The number {} is too large.", shorten(&literal)),
                suggestion: "Use numbers below 1.7e308.".to_string(),
            },
        })?;
        self.push(Tok::Num(value), at);
        Ok(())
    }

    /// The exponent in `\times 10^{-7}` after a numeral, and the end of this group.
    fn power_of_ten(&self) -> Option<(String, usize)> {
        let skip = |i| self.end_of(i, char::is_whitespace);
        let after = |i: usize, word: &str| {
            let word: Vec<char> = word.chars().collect();
            self.chars[i..].starts_with(&word).then_some(i + word.len())
        };
        let start = skip(after(skip(after(skip(self.i), "\\times")?), "10^{")?);
        let digits = start + (self.chars.get(start) == Some(&'-')) as usize;
        let end = self.end_of(digits, |c| c.is_ascii_digit());
        let close = skip(end);
        (end > digits && self.chars.get(close) == Some(&'}')).then(|| (self.text(start, end), close + 1))
    }

    /// Raised digits, signs and the letters n and i, or the index in front of a root sign.
    fn raised_exponent(&mut self) -> Result<(), NotationError> {
        let at = self.i;
        let end = self.end_of(at, |c| raised(c).is_some() || raised_sign(c));
        if self.chars.get(end) == Some(&'√') && self.chars[at..end].iter().all(|&c| raised(c).is_some()) {
            let index: String = self.chars[at..end].iter().filter_map(|&c| raised(c)).collect();
            let factor = matches!(
                self.items.last(),
                Some(Item { tok: Tok::Num(_) | Tok::Const(_) | Tok::Name(_) | Tok::Close(_) | Tok::Bar | Tok::CloseBar, .. })
            );
            if !factor || self.space {
                self.i = end + 1;
                self.push(Tok::Root(index.parse().unwrap_or(0)), at);
                return Ok(());
            }
            if index != "2" {
                return error(
                    at,
                    "The raised number can be an exponent or the index of the root.",
                    format!("Write root_{index}(x) for the root, or * between the power and √."),
                );
            }
        }
        if self.chars[at..end].last().is_some_and(|c| matches!(c, '⁺' | '⁻')) {
            return error(at, "A raised sign stands without a number.", "Write the exponent with ^, for example x^(-1).");
        }
        self.push(Tok::Caret, at);
        self.push(Tok::Open(Bracket::Group), at);
        while self.i < end {
            let start = self.i;
            self.i += 1;
            let tok = match self.chars[start] {
                '⁺' => Tok::Plus,
                '⁻' => Tok::Minus,
                'ⁿ' => Tok::Name("n".to_string()),
                'ⁱ' => Tok::Name("i".to_string()),
                _ => {
                    self.i = self.end_of(start, |c| raised(c).is_some());
                    let literal: String = self.chars[start..self.i].iter().filter_map(|&c| raised(c)).collect();
                    let Ok(value) = literal_value(&literal, start) else {
                        return error(at, "The raised number is too long.", "Write the exponent with ^, for example x^20.");
                    };
                    Tok::Num(value)
                }
            };
            self.push(tok, start);
        }
        self.push(Tok::Close(Bracket::Group), end);
        Ok(())
    }

    /// A run of letters. See the module documentation for the rule.
    fn word(&mut self) -> Result<(), NotationError> {
        let at = self.i;
        let raw_end = self.end_of(at, |c| c.is_ascii_alphanumeric() || c == '_');
        let raw = self.text(at, raw_end);
        if self.pending == 0 && self.names.contains(&raw.as_str()) && is_identifier(&raw) {
            self.i = raw_end;
            return self.push_name(raw, at);
        }
        if self.chars[at] == '_' {
            return error(
                at,
                "An index stands without a name in front of it.",
                "Write the index directly after a letter, as in x_1, and before an exponent, as in x_1^2.",
            );
        }
        if self.take_pending() {
            self.i += 1;
            return self.piece(at, None, false);
        }
        let end = self.end_of(at, |c| c.is_ascii_alphabetic());
        let run = self.text(at, end);
        // A phone writes the first letter as a capital.
        let small = run.to_lowercase();
        if run.len() > 1
            && (run[1..] == small[1..] || run == run.to_uppercase())
            && self.usable(&small, end)
            && let Some(word) = known_word(&small, false)
        {
            self.i = end;
            return self.piece(at, Some((small, word)), true);
        }
        if UNKNOWN.iter().any(|(w, _)| *w == run) {
            // Two letters such as Si are more likely a product, unless a bracket follows.
            let product = matches!(run.as_str(), "Si" | "Ci" | "Ei" | "Ai" | "Bi") && self.chars.get(end) != Some(&'(');
            if self.has_argument(end) && !product {
                return unknown_word(&run, at);
            }
        }
        if self.latex && matches!(run.as_str(), "pi" | "mu" | "nu" | "xi") {
            self.warn(at, format!("In LaTeX {run} is a product of two letters. Write \\{run} for the Greek letter."));
        }
        self.short_function(&run, at, end)?;
        // Single letters, and the start of the last function.
        let (mut unknown, mut function) = (String::new(), None);
        while self.i < end {
            let start = self.i;
            let known = (2..=(end - start).min(8)).rev().find_map(|n| {
                let word = self.text(start, start + n);
                known_word(&word, !self.latex).filter(|_| self.usable(&word, start + n)).map(|w| (word, w))
            });
            self.i += known.as_ref().map_or(1, |(w, _)| w.len());
            match &known {
                None => {
                    let letter = self.chars[start];
                    unknown.push(letter);
                    // sinc(x) is not sin(c*x).
                    function = function.filter(|_| !"xyzt".contains(letter));
                }
                Some((_, Word::Known(Tok::Func(_) | Tok::Root(_)))) => function = Some((start, self.i)),
                Some((word, _)) => {
                    function = None;
                    let inside = start > at && self.chars[start - 1].is_ascii_alphabetic() && !unknown.is_empty();
                    if matches!(word.as_str(), "mu" | "nu" | "xi") && word.len() < run.len() || word == "pi" && inside {
                        self.warn(start, format!(
                            "The letters {word} in {} are read as the Greek letter. Put * between letters that are to be multiplied.",
                            shorten(&run)
                        ));
                    }
                }
            }
            self.piece(start, known, self.i == end)?;
        }
        if let (Some((start, stop)), Some('(')) = (function, self.peek(0))
            && stop < end
        {
            return unknown_word(&self.text(start, end), start);
        }
        let foreign = unknown.chars().filter(|&c| !"xyzt".contains(c)).count();
        if unknown.len() >= 3 && foreign > 0 {
            if self.peek(0) == Some('(') {
                return unknown_word(&run, at);
            }
            // Not every run looks like a word: GMm, nRT and axy are products.
            if foreign < 2 || foreign < 5 && !unknown.contains(['a', 'e', 'i', 'o', 'u', 'A', 'E', 'I', 'O', 'U']) {
                return Ok(());
            }
            self.warn(at, format!("{} is read as a product of single letters. A longer name needs an index, as in v_max.", shorten(&run)));
        }
        Ok(())
    }

    /// An argument without a sign follows: a bracket, a number, or a letter after a space.
    fn has_argument(&self, end: usize) -> bool {
        let next = self.end_of(end, |c| c == ' ' || c == '\u{a0}');
        self.chars.get(next).is_some_and(|&c| {
            raised(c).is_none() && lowered(c).is_none() && (c.is_alphanumeric() || matches!(c, '(' | '[' | '{' | '|' | '√' | '\\'))
        })
    }

    /// Read `tg x`, `sh(x)` and `thx` at the start of a run of letters as a function, with a warning.
    fn short_function(&mut self, run: &str, at: usize, end: usize) -> Result<(), NotationError> {
        let Some((word, f)) = SHORT.iter().find(|(w, _)| run.starts_with(w)) else { return Ok(()) };
        let rest = &run[word.len()..];
        let (a, b) = word.split_at(1);
        let raised = self.chars.get(end).is_some_and(|&c| c == '^' || raised(c).is_some());
        let argument = if rest.is_empty() { self.has_argument(end) } else { *word != "ld" && rest.chars().all(|c| "xyzt".contains(c)) };
        if rest.is_empty() && raised && *word != "ld" {
            self.warn(at, format!("{word} is read as a product of letters. For the function write {}.", f.name()));
        } else if argument {
            self.warn(at, format!("{word} is read as the function {}. For a product write {a}*{b}.", f.name()));
            self.i += word.len();
            self.push(Tok::Func(*f), at);
        }
        Ok(())
    }

    /// Words that are also likely products of letters count as functions only in their own syntax.
    fn usable(&self, word: &str, end: usize) -> bool {
        match word {
            "sq" | "neg" => self.chars.get(self.end_of(end, char::is_whitespace)) == Some(&'('),
            "root" => self.chars.get(end) == Some(&'_'),
            "ell" => {
                let alone = |c: Option<&char>| !c.is_some_and(|c| c.is_ascii_alphabetic());
                alone(self.chars.get(end)) && alone(end.checked_sub(4).and_then(|i| self.chars.get(i)))
            }
            _ => true,
        }
    }

    /// One factor of a run of letters that ends at `self.i`.
    fn piece(&mut self, at: usize, known: Option<(String, Word)>, last: bool) -> Result<(), NotationError> {
        match known {
            None => self.name(self.text(at, at + 1), at, last),
            Some((word, Word::Inverse)) => inverse_error(&word, at),
            Some((_, Word::Known(Tok::Name(greek)))) => self.name(greek, at, last),
            Some((word, Word::Known(tok))) => self.function(&word, tok, at),
        }
    }

    fn function(&mut self, word: &str, tok: Tok, at: usize) -> Result<(), NotationError> {
        let mut tok = tok;
        if tok == Tok::Func(Func::Log) {
            let end = self.end_of(self.i, |c| c.is_ascii_digit());
            let digits = self.text(self.i, end);
            if digits == "2" || digits == "10" {
                tok = Tok::Func(if digits == "2" { Func::Log2 } else { Func::Log10 });
                self.i = end;
            }
        }
        let has_base = matches!(tok, Tok::Func(Func::Log | Func::Root));
        self.push(tok, at);
        if has_base && self.peek(0) == Some('_') {
            self.single(Tok::Sub);
            self.pending += 1;
            return Ok(());
        }
        if has_base && self.peek(0).and_then(lowered).is_some() {
            let start = self.i;
            self.i = self.end_of(start, |c| lowered(c).is_some());
            let digits: String = self.chars[start..self.i].iter().filter_map(|&c| lowered(c)).collect();
            self.push(Tok::Sub, start);
            self.push(Tok::Num(digits.parse().unwrap_or(f64::INFINITY)), start);
            return Ok(());
        }
        self.refuse_index(word, at)
    }

    fn refuse_index(&self, word: &str, at: usize) -> Result<(), NotationError> {
        if self.peek(0) == Some('_') || self.peek(0).and_then(lowered).is_some() {
            return error(at, format!("{word} cannot have an index."), "Only names and log have an index, as in x_1 or log_2(x).");
        }
        Ok(())
    }

    /// A name that starts with `base`, with the index that follows it.
    fn name(&mut self, base: String, at: usize, digits: bool) -> Result<(), NotationError> {
        let mut name = base;
        if name.contains('_') && self.peek(0) == Some('_') {
            return error(self.i, "A name has two indices.", "Write one index, for example a_12.");
        }
        if self.latex && !digits && self.peek(0) == Some('_') && !self.chars[..self.i].ends_with(&['}']) {
            return error(
                self.i,
                "An index follows an exponent or a part of a fraction.",
                "Write x_1^{2} with the index first, and braces as in x^{y_1} and \\frac{x_1}{2}.",
            );
        }
        if self.peek(0).and_then(lowered).is_some() {
            let start = self.i;
            self.i = self.end_of(start, |c| lowered(c).is_some());
            name.push('_');
            name.extend(self.chars[start..self.i].iter().filter_map(|&c| lowered(c)));
        } else if self.peek(0) == Some('_') {
            self.i += 1;
            let bare = !self.latex && self.peek(0).is_some_and(|c| c.is_ascii_alphabetic());
            let index = self.index(at)?;
            // k_BT, v_xt, m_ec: letters that probably follow the index.
            let short = index.len() == 2 && (index.ends_with(['x', 'y', 'z', 't']) || name == "m" && index.ends_with('c'));
            if bare && (short || index.chars().skip(1).any(|c| c.is_ascii_uppercase())) {
                self.warn(at, format!(
                    "{name}_{} is read as one name. Put a space after the index if it ends earlier, as in k_B T.",
                    shorten(&index)
                ));
            }
            name = format!("{name}_{index}");
        } else if digits && self.peek(0).is_some_and(|c| c.is_ascii_digit()) {
            let start = self.i;
            self.i = self.end_of(start, |c| c.is_ascii_digit());
            let index = self.text(start, self.i);
            self.warn(at, format!(
                "{0}{1} is read as one name. Write {0}^{1} for a power and {1}{0} for a product.",
                name, shorten(&index)
            ));
            name.push_str(&index);
        }
        if self.peek(0) == Some('_') || self.peek(0).and_then(lowered).is_some() {
            return error(self.i, "A name has two indices.", "Write one index, for example a_12.");
        }
        if name == "e" && self.dots == 0 {
            self.push(Tok::Const(E), at);
            return Ok(());
        }
        let single = self.latex && !digits && !self.chars[..self.i].ends_with(&['}']);
        if single && self.primed && (self.peek(0) == Some('\'') || self.raised_primes().is_some()) {
            return error(
                self.i,
                "A prime follows an exponent or a part of a fraction.",
                "Write braces around the name and its prime, as in e^{x'} and \\frac{x'}{2}.",
            );
        }
        self.push_name(name, at)
    }

    /// The place of the brace that closes the one at `start`.
    fn closing_brace(&self, start: usize) -> Option<usize> {
        let mut depth = 0usize;
        let length = self.chars[start..].iter().position(|&c| {
            match c {
                '{' => depth += 1,
                '}' => depth -= 1,
                _ => {}
            }
            depth == 0
        });
        length.map(|n| start + n)
    }

    fn index(&mut self, at: usize) -> Result<String, NotationError> {
        self.skip_spaces();
        let alphanumeric = |c: char| c.is_ascii_alphanumeric();
        let start = self.i;
        let text = match self.peek(0) {
            Some('{') => {
                let Some(close) = self.closing_brace(start) else {
                    return error(start, "The brace of this index is not closed.", "Write the index as in x_{12}.");
                };
                self.i = close + 1;
                self.text(start + 1, close)
            }
            Some('\\') if self.latex => {
                let brace = self.end_of(start + 1, |c| c.is_ascii_alphabetic());
                self.i = if is_greek(&self.text(start + 1, brace)) {
                    brace
                } else {
                    (self.end_of(brace, |c| c != '}') + 1).min(self.chars.len())
                };
                self.text(start, self.i)
            }
            Some(c) if greek_letter(c).is_some() => {
                self.i = start + 1;
                c.to_string()
            }
            Some(c) if alphanumeric(c) => {
                if self.latex && c.is_ascii_digit() && self.peek(1).is_some_and(|c| c.is_ascii_digit()) {
                    return error(
                        start,
                        "Without braces only the first digit belongs to the index.",
                        "Write the whole index in braces, as in x_{10}.",
                    );
                }
                self.i = if self.latex {
                    start + 1
                } else if c.is_ascii_digit() {
                    self.end_of(start, |c| c.is_ascii_digit())
                } else {
                    self.end_of(start, alphanumeric)
                };
                self.text(start, self.i)
            }
            _ => String::new(),
        };
        let mut plain = text.trim();
        if self.latex {
            for command in ["\\mathrm", "\\text", "\\operatorname"] {
                if let Some(body) = plain.strip_prefix(command) {
                    plain = body.trim().trim_start_matches('{').trim_end_matches('}');
                }
            }
        }
        let index: String = plain.chars().filter(|c| !c.is_whitespace()).collect();
        let mut letters = index.chars();
        let greek = match (letters.next(), letters.next()) {
            (Some('\\'), _) if self.latex => is_greek(&index[1..]).then(|| index[1..].to_string()),
            (Some(c), None) => greek_letter(c).map(str::to_string),
            _ => None,
        };
        if let Some(greek) = greek {
            return Ok(greek);
        }
        if index.is_empty() || !index.chars().all(alphanumeric) {
            return error(at, "The index of this name cannot be read.", "Use letters and digits, for example x_1 or v_max.");
        }
        Ok(index)
    }

    fn command(&mut self) -> Result<(), NotationError> {
        let at = self.i;
        self.i = self.end_of(at + 1, |c| c.is_ascii_alphabetic());
        if self.i == at + 1 {
            let symbol = self.peek(0);
            self.i = (self.i + 1).min(self.chars.len());
            match symbol {
                Some(',' | ';' | ':' | '!' | '>' | ' ' | '(' | ')' | '[' | ']') => self.space = true,
                Some('{') => {
                    self.i -= 1;
                    self.open(Bracket::Curly);
                }
                Some('}') => {
                    self.i -= 1;
                    self.close(Bracket::Curly);
                }
                _ => return error(at, "This LaTeX command is not known here.", "Write one formula without line breaks and tables."),
            }
            return Ok(());
        }
        let word = self.text(at + 1, self.i);
        if word == "begin" || word == "end" {
            let close = self.end_of(self.i, |c| c != '}');
            let name = self.text(self.i, close);
            if !matches!(name.trim_start_matches('{').trim_end_matches('*'), "equation" | "displaymath" | "math") {
                return error(at, "This LaTeX environment cannot be read.", "Write one formula without line breaks and tables.");
            }
            self.i = (close + 1).min(self.chars.len());
            self.space = true;
            return Ok(());
        }
        if let "quad" | "qquad" | "displaystyle" | "textstyle" | "limits" | "bigl" | "bigr" | "Bigl" | "Bigr" | "biggl" | "biggr"
        | "big" | "Big" | "bigg" | "Bigg" = word.as_str()
        {
            self.space = true;
            return Ok(());
        }
        match word.as_str() {
            "left" | "mleft" | "right" | "mright" => {
                self.skip_spaces();
                if self.peek(0) == Some('.') {
                    return error(at, "A bracket has no partner.", "Write \\left( together with \\right).");
                }
                self.side = Some(word.ends_with("left"));
                self.space = true;
            }
            "lvert" => self.push(Tok::OpenBar, at),
            "rvert" => self.push(Tok::CloseBar, at),
            "vert" | "mid" => {
                let tok = match self.side {
                    Some(true) => Tok::OpenBar,
                    Some(false) => Tok::CloseBar,
                    None => Tok::Bar,
                };
                self.push(tok, at);
            }
            "lbrace" | "lbrack" => {
                self.i -= 1;
                self.open(if word == "lbrace" { Bracket::Curly } else { Bracket::Square });
            }
            "rbrace" | "rbrack" => {
                self.i -= 1;
                self.close(if word == "rbrace" { Bracket::Curly } else { Bracket::Square });
            }
            "cdot" | "times" | "ast" => self.push(Tok::Times, at),
            "div" => self.push(Tok::Over, at),
            "le" | "leq" | "leqslant" => self.push(Tok::Rel(Some(Relation::LessEqual)), at),
            "ge" | "geq" | "geqslant" => self.push(Tok::Rel(Some(Relation::GreaterEqual)), at),
            "lt" => self.push(Tok::Rel(Some(Relation::Less)), at),
            "gt" => self.push(Tok::Rel(Some(Relation::Greater)), at),
            _ => {
                let alone = self.take_pending();
                return self.symbol(&word, at, alone);
            }
        }
        Ok(())
    }

    /// Commands that can be the argument of another command.
    fn symbol(&mut self, word: &str, at: usize, alone: bool) -> Result<(), NotationError> {
        match word {
            "frac" | "dfrac" | "tfrac" | "cfrac" => {
                self.push(Tok::Frac, at);
                self.pending += 2;
            }
            "sqrt" => {
                self.push(Tok::Root(2), at);
                self.pending += 1;
            }
            "pi" => {
                self.push(Tok::Const(PI), at);
                self.refuse_index("π", at)?;
            }
            "dot" | "ddot" | "dddot" if self.primed => return self.dotted(word.len() - 2, at, alone),
            "exponentialE" => self.push(Tok::Const(E), at),
            "differentialD" => self.push(Tok::Name("d".to_string()), at),
            "phi" | "epsilon" | "theta" | "rho" | "sigma" | "varphi" | "varepsilon" | "vartheta" | "varrho" | "varsigma" => {
                let (letter, variant) = word.strip_prefix("var").map_or((word, false), |w| (w, true));
                if let Some(name) = LATEX_GREEK.iter().find(|n| **n == letter) {
                    self.check_form(name, variant, at);
                }
                return self.name(letter.to_string(), at, !alone);
            }
            "mathrm" | "operatorname" | "text" | "textrm" | "mathit" => return self.upright(word, at),
            "mathbf" | "boldsymbol" | "bm" => {
                self.warn(at, "Bold letters are read like plain ones.".to_string());
                return self.upright(word, at);
            }
            "circ" | "degree" => return unknown_character('°', at),
            "placeholder" => return error(at, "The formula has an empty box.", "Fill in the box or delete it."),
            "infty" => return unknown_character('∞', at),
            "pm" | "mp" => return unknown_character('±', at),
            "ne" | "neq" => return unknown_character('≠', at),
            "approx" | "sim" => return unknown_character('≈', at),
            "int" | "iint" | "oint" | "sum" | "prod" | "lim" | "partial" | "nabla" => return unknown_character('∫', at),
            "prime" => return unknown_character('\'', at),
            _ if is_greek(word) => return self.name(word.to_string(), at, !alone),
            _ => match SHORT.iter().find(|(w, _)| *w == word).map_or_else(|| known_word(word, false), |(_, f)| Some(Word::Known(Tok::Func(*f)))) {
                Some(Word::Known(tok)) => return self.function(word, tok, at),
                Some(Word::Inverse) => return inverse_error(word, at),
                None => {
                    return error(
                        at,
                        format!("The LaTeX command \\{} is not known here.", shorten(word)),
                        "Use \\frac, \\sqrt, ^, \\cdot, \\left|, Greek letters and functions such as \\sin and \\ln.",
                    );
                }
            },
        }
        Ok(())
    }

    /// A name with dots above it, which mean the same as primes: `\dot{x}`, `\ddot\theta`, `\dot{x}_1`.
    fn dotted(&mut self, count: usize, at: usize, alone: bool) -> Result<(), NotationError> {
        self.skip_spaces();
        let start = self.i;
        let inner = match self.peek(0) {
            Some('{') => {
                let close = self.closing_brace(start).unwrap_or(start);
                self.i = close + 1;
                self.text((start + 1).min(close), close)
            }
            Some('\\') => {
                self.i = self.end_of(start + 1, |c| c.is_ascii_alphabetic());
                self.text(start, self.i)
            }
            _ => {
                self.i = (start + 1).min(self.chars.len());
                self.text(start, self.i)
            }
        };
        let items = if inner.contains("dot") { None } else { Lexer::new(&inner, true, self.names).run().ok() };
        match items.as_ref().map(|(items, _)| &items[..]) {
            Some([Item { tok: Tok::Name(name), .. }, Item { tok: Tok::End, .. }]) if !name.ends_with('\'') => {
                self.dots = count;
                self.name(name.clone(), at, !alone)
            }
            _ => error(at, "The dots have no name below them.", "Write \\dot{x}, with one name in the braces."),
        }
    }

    /// `\mathrm{name}` and its relatives.
    fn upright(&mut self, command: &str, at: usize) -> Result<(), NotationError> {
        self.skip_spaces();
        let end = self.end_of(self.i, |c| c != '}');
        if self.peek(0) != Some('{') || end == self.chars.len() {
            return error(at, format!("The command \\{command} has no name in braces."), "Write \\mathrm{name}.");
        }
        let body = self.text(self.i + 1, end).replace("\\_", "_");
        let name = body.trim();
        self.i = end + 1;
        if self.names.contains(&name) && is_identifier(name) && self.peek(0) != Some('_') {
            return self.push_name(name.to_string(), at);
        }
        if UNKNOWN.iter().any(|(w, s)| *w == name && *s == CONDITION) {
            return unknown_word(name, at);
        }
        if let Some((_, f)) = SHORT.iter().find(|(w, _)| *w == name && command == "operatorname") {
            self.push(Tok::Func(*f), at);
            return Ok(());
        }
        match known_word(name, true) {
            Some(Word::Inverse) => inverse_error(name, at),
            Some(Word::Known(tok @ (Tok::Func(_) | Tok::Root(_)))) => {
                self.pending += matches!(tok, Tok::Root(_)) as usize;
                self.function(name, tok, at)
            }
            Some(Word::Known(Tok::Const(v))) => {
                self.push(Tok::Const(v), at);
                Ok(())
            }
            _ if is_identifier(name) && (command != "operatorname" || name.len() == 1 || self.names.contains(&name)) => {
                self.name(name.to_string(), at, false)
            }
            _ => error(
                at,
                format!("{} is not a known function or name.", if name.is_empty() { "An empty name".to_string() } else { shorten(name) }),
                "Known are functions such as sin and ln; a name has letters, digits and one index.",
            ),
        }
    }
}

fn unknown_character<T>(c: char, at: usize) -> Result<T, NotationError> {
    let (message, suggestion) = match c {
        '!' => ("Factorials are not available.", "Write the product or the number."),
        '\'' | '′' | '’' | '∂' | '∫' | '∑' | '∏' | '∇' => (
            "Derivatives, integrals, sums, products and limits cannot be read as part of a formula.",
            "Write the resulting expression.",
        ),
        '∞' => ("Infinity is not a number that can be used in a formula.", "Write a large number if it serves the purpose."),
        '±' | '∓' => ("A formula with ± stands for two formulas.", "Write one formula with + and one with -."),
        '≠' | '≈' | '~' | '∼' => ("This relation cannot be read.", "Use =, <, >, <= or >=."),
        '°' => ("The degree sign cannot be read, angles are in radians.", "Multiply by pi/180, for example sin(30*pi/180)."),
        '%' => ("The percent sign cannot be read.", "Divide by 100."),
        ';' => ("Only one formula can be read at a time.", "Remove the semicolon and enter the formulas one by one."),
        ':' => ("A colon cannot be read.", "Write / for a division and = for a definition."),
        '&' | '#' | '"' | '@' | '?' | '`' | '$' => ("This character has no meaning in a formula.", "Remove it."),
        _ => {
            let shown = if c.is_control() || !c.is_alphanumeric() { format!("U+{:04X}", c as u32) } else { c.to_string() };
            return error(
                at,
                format!("The character {shown} cannot be read."),
                "Use Latin and Greek letters, digits, + - * / ^, brackets, |x| and = < >.",
            );
        }
    };
    error(at, message, suggestion)
}
