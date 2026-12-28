//! Recursive-descent Pratt parser for mathematical and analytical-mechanics expressions.

use crate::ast::{BinOp, Expr, LATEX_GREEK, UnaryOp, is_identifier};
use crate::tape::is_short_decimal;

#[derive(Debug, Clone, PartialEq)]
enum Token {
    Num(f64),
    Ident(String),
    Plus,
    Minus,
    Star,
    Slash,
    Caret,
    LParen,
    RParen,
    Comma,
    Eq,
    Eof,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ParseError {
    pub message: String,
    pub position: usize,
}

impl std::fmt::Display for ParseError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "parse error at {}: {}", self.position, self.message)
    }
}

impl std::error::Error for ParseError {}

/// Significant digits of a decimal literal, without leading and trailing zeros, and the power of
/// ten of the last one.
fn decimal_digits(literal: &str) -> (String, i64) {
    let (mantissa, exponent) = literal.split_once(['e', 'E']).unwrap_or((literal, "0"));
    let (whole, fraction) = mantissa.split_once('.').unwrap_or((mantissa, ""));
    let all = format!("{}{}", whole, fraction);
    let kept = all.trim_end_matches('0');
    let digits = kept.trim_start_matches('0').to_string();
    if digits.is_empty() {
        return (digits, 0);
    }
    // An exponent beyond `i64` belongs to a literal that underflows, whose digits decide.
    let exponent: i64 = exponent.parse().unwrap_or(0);
    let last = exponent.saturating_sub(fraction.len() as i64).saturating_add((all.len() - kept.len()) as i64);
    (digits, last)
}

/// Value of an unsigned decimal literal.
///
/// The enclosures read a constant with a short decimal expansion as exactly that number, see
/// [`crate::tape::const_enclosure`]. A literal that differs from such a constant but rounds to it,
/// such as `1.00000000000000000001`, would silently denote another number, so it is refused.
pub(crate) fn literal_value(literal: &str, position: usize) -> Result<f64, ParseError> {
    let error = |message| ParseError { message, position };
    let value: f64 =
        literal.parse().map_err(|_| error(format!("invalid number literal '{}'", literal)))?;
    if !value.is_finite() {
        return Err(error(format!("number literal '{}' overflows f64", literal)));
    }
    // The shortest digits that identify a short decimal are its exact digits.
    if is_short_decimal(value) && decimal_digits(literal) != decimal_digits(&format!("{:e}", value)) {
        return Err(error(format!(
            "number literal '{}' is not representable: f64 rounds it to {:?}; write that number if it is meant",
            literal, value
        )));
    }
    Ok(value)
}

fn tokenize(input: &str) -> Result<Vec<(Token, usize)>, ParseError> {
    let bytes = input.as_bytes();
    let mut i = 0;
    let mut tokens = Vec::new();

    while i < bytes.len() {
        let ch = bytes[i] as char;
        if ch.is_ascii_whitespace() {
            i += 1;
            continue;
        }
        let start = i;
        match ch {
            '+' => {
                tokens.push((Token::Plus, start));
                i += 1;
            }
            '-' => {
                tokens.push((Token::Minus, start));
                i += 1;
            }
            '*' => {
                tokens.push((Token::Star, start));
                i += 1;
            }
            '/' => {
                tokens.push((Token::Slash, start));
                i += 1;
            }
            '^' => {
                tokens.push((Token::Caret, start));
                i += 1;
            }
            '(' => {
                tokens.push((Token::LParen, start));
                i += 1;
            }
            ')' => {
                tokens.push((Token::RParen, start));
                i += 1;
            }
            ',' => {
                tokens.push((Token::Comma, start));
                i += 1;
            }
            '=' => {
                tokens.push((Token::Eq, start));
                i += 1;
            }
            c if c.is_ascii_digit() || c == '.' => {
                let mut seen_dot = c == '.';
                i += 1;
                while i < bytes.len() {
                    let b = bytes[i] as char;
                    if b.is_ascii_digit() {
                        i += 1;
                    } else if b == '.' && !seen_dot {
                        seen_dot = true;
                        i += 1;
                    } else if (b == 'e' || b == 'E') && i + 1 < bytes.len() {
                        i += 1;
                        if bytes[i] == b'+' || bytes[i] == b'-' {
                            i += 1;
                        }
                    } else {
                        break;
                    }
                }
                tokens.push((Token::Num(literal_value(&input[start..i], start)?), start));
            }
            c if c.is_ascii_alphabetic() || c == '_' => {
                i += 1;
                while i < bytes.len() {
                    let b = bytes[i] as char;
                    if b.is_ascii_alphanumeric() || b == '_' {
                        i += 1;
                    } else {
                        break;
                    }
                }
                tokens.push((Token::Ident(input[start..i].to_string()), start));
            }
            _ => {
                return Err(ParseError {
                    message: format!("unexpected character '{}'", ch),
                    position: start,
                });
            }
        }
    }

    tokens.push((Token::Eof, bytes.len()));
    Ok(tokens)
}

struct Parser {
    tokens: Vec<(Token, usize)>,
    pos: usize,
}

impl Parser {
    fn peek(&self) -> &Token {
        &self.tokens[self.pos].0
    }

    fn peek_second(&self) -> Option<&Token> {
        self.tokens.get(self.pos + 1).map(|t| &t.0)
    }

    fn peek_pos(&self) -> usize {
        self.tokens[self.pos].1
    }

    fn bump(&mut self) -> Token {
        let tok = self.tokens[self.pos].0.clone();
        if self.pos + 1 < self.tokens.len() {
            self.pos += 1;
        }
        tok
    }

    fn expect(&mut self, expected: &Token) -> Result<(), ParseError> {
        if self.peek() == expected {
            self.bump();
            Ok(())
        } else {
            Err(ParseError {
                message: format!("expected {:?}, found {:?}", expected, self.peek()),
                position: self.peek_pos(),
            })
        }
    }

    fn parse_expr(&mut self, min_bp: u8) -> Result<Expr, ParseError> {
        let mut lhs = self.parse_prefix()?;

        loop {
            let (op, l_bp, r_bp) = match self.peek() {
                Token::Plus => (BinOp::Add, 10, 11),
                Token::Minus => (BinOp::Sub, 10, 11),
                Token::Star => (BinOp::Mul, 20, 21),
                Token::Slash => (BinOp::Div, 20, 21),
                Token::Caret => (BinOp::Pow, 31, 30), // right-associative
                _ => break,
            };

            if l_bp < min_bp {
                break;
            }
            self.bump();
            let rhs = self.parse_expr(r_bp)?;
            lhs = Expr::binary(op, lhs, rhs);
        }

        Ok(lhs)
    }

    fn parse_prefix(&mut self) -> Result<Expr, ParseError> {
        match self.bump() {
            Token::Num(v) => Ok(Expr::num(v)),
            Token::Plus => self.parse_expr(25),
            Token::Minus => {
                // A minus sign directly in front of a literal belongs to the literal, except when
                // the literal is the base of a power: `-3 ^ 2` is `-(3 ^ 2)`.
                if let Token::Num(v) = *self.peek() {
                    if self.peek_second() != Some(&Token::Caret) {
                        self.bump();
                        return Ok(Expr::num(-v));
                    }
                }
                let inner = self.parse_expr(25)?;
                Ok(Expr::neg(inner))
            }
            Token::LParen => {
                let inner = self.parse_expr(0)?;
                self.expect(&Token::RParen)?;
                Ok(inner)
            }
            Token::Ident(name) => {
                if self.peek() == &Token::LParen {
                    self.bump(); // consume '('
                    let mut args = Vec::new();
                    if self.peek() != &Token::RParen {
                        loop {
                            args.push(self.parse_expr(0)?);
                            if self.peek() == &Token::Comma {
                                self.bump();
                            } else {
                                break;
                            }
                        }
                    }
                    self.expect(&Token::RParen)?;
                    self.build_call(&name, args)
                } else {
                    match name.as_str() {
                        "pi" | "PI" => Ok(Expr::num(std::f64::consts::PI)),
                        _ => Ok(Expr::var(name)),
                    }
                }
            }
            other => Err(ParseError {
                message: format!("unexpected token {:?}", other),
                position: self.peek_pos(),
            }),
        }
    }

    fn build_call(&self, name: &str, mut args: Vec<Expr>) -> Result<Expr, ParseError> {
        match name {
            "sin" | "cos" | "exp" | "ln" | "log" | "sqrt" | "abs" | "sq" | "neg" => {
                if args.len() != 1 {
                    return Err(ParseError {
                        message: format!("function '{}' expects 1 argument, got {}", name, args.len()),
                        position: self.peek_pos(),
                    });
                }
                let arg = args.remove(0);
                let op = match name {
                    "sin" => UnaryOp::Sin,
                    "cos" => UnaryOp::Cos,
                    "exp" => UnaryOp::Exp,
                    "ln" | "log" => UnaryOp::Ln,
                    "sqrt" => UnaryOp::Sqrt,
                    "abs" => UnaryOp::Abs,
                    "sq" => UnaryOp::Square,
                    "neg" => UnaryOp::Neg,
                    _ => unreachable!(),
                };
                Ok(Expr::unary(op, arg))
            }
            "min" | "max" => {
                if args.len() != 2 {
                    return Err(ParseError {
                        message: format!("function '{}' expects 2 arguments, got {}", name, args.len()),
                        position: self.peek_pos(),
                    });
                }
                let rhs = args.pop().unwrap();
                let lhs = args.pop().unwrap();
                let op = if name == "min" { BinOp::Min } else { BinOp::Max };
                Ok(Expr::binary(op, lhs, rhs))
            }
            _ => Err(ParseError {
                message: format!("unknown function '{}'", name),
                position: self.peek_pos(),
            }),
        }
    }
}

/// Parse a standalone mathematical expression.
pub fn parse_expr(input: &str) -> Result<Expr, ParseError> {
    let tokens = tokenize(input)?;
    let mut parser = Parser { tokens, pos: 0 };
    let expr = parser.parse_expr(0)?;
    if parser.peek() != &Token::Eof {
        return Err(ParseError {
            message: format!("unexpected trailing token {:?}", parser.peek()),
            position: parser.peek_pos(),
        });
    }
    Ok(expr)
}

/// Parse an implicit equation `lhs = rhs` into its zero-level-set form `lhs - rhs` (or plain expr).
pub fn parse_implicit(input: &str) -> Result<Expr, ParseError> {
    let tokens = tokenize(input)?;
    let mut parser = Parser { tokens, pos: 0 };
    let lhs = parser.parse_expr(0)?;
    if parser.peek() == &Token::Eq {
        parser.bump();
        let rhs = parser.parse_expr(0)?;
        if parser.peek() != &Token::Eof {
            return Err(ParseError {
                message: format!("unexpected trailing token {:?}", parser.peek()),
                position: parser.peek_pos(),
            });
        }
        Ok(Expr::sub(lhs, rhs))
    } else if parser.peek() == &Token::Eof {
        Ok(lhs)
    } else {
        Err(ParseError {
            message: format!("unexpected trailing token {:?}", parser.peek()),
            position: parser.peek_pos(),
        })
    }
}

#[derive(Debug, Clone, PartialEq)]
enum LatexToken {
    Num(f64),
    Var(String),
    /// `\frac`, `\sqrt` and the named functions.
    Head(String),
    Plus,
    Minus,
    Dot,
    Caret,
    LBrace,
    RBrace,
    LParen,
    RParen,
    LAbs,
    RAbs,
    Comma,
    Eof,
}

fn latex_error<T>(message: impl Into<String>, position: usize) -> Result<T, ParseError> {
    Err(ParseError { message: message.into(), position })
}

fn tokenize_latex(input: &str) -> Result<Vec<(LatexToken, usize)>, ParseError> {
    let bytes = input.as_bytes();
    let mut tokens: Vec<(LatexToken, usize)> = Vec::new();
    let mut i = 0;
    // `\left` and `\right` only decide whether a following bar opens or closes.
    let mut side: Option<bool> = None;
    // Digits of the numeral just read. The mantissa of a scientific literal must not be rounded
    // to `f64` before its exponent is applied.
    let mut numeral = "";
    while i < bytes.len() {
        let start = i;
        let c = bytes[i];
        if c.is_ascii_whitespace() {
            i += 1;
            continue;
        }
        if c == b'\\' {
            i += 1;
            while i < bytes.len() && bytes[i].is_ascii_alphabetic() {
                i += 1;
            }
            let word = &input[start + 1..i];
            match word {
                "left" | "right" => {
                    side = Some(word == "left");
                    continue;
                }
                "cdot" => tokens.push((LatexToken::Dot, start)),
                "pi" => {
                    numeral = "";
                    tokens.push((LatexToken::Num(std::f64::consts::PI), start));
                }
                "mathrm" => {
                    let rest = &input[i..];
                    let body = rest.strip_prefix('{').and_then(|r| r.split_once('}')).map(|p| p.0);
                    let Some(body) = body else {
                        return latex_error("expected '{name}' after \\mathrm", i);
                    };
                    let name = body.replace("\\_", "_");
                    if !is_identifier(&name) {
                        return latex_error(format!("invalid variable name '{}'", name), i);
                    }
                    i += body.len() + 2;
                    tokens.push((LatexToken::Var(name), start));
                }
                "times" => {
                    // Scientific literal: `m \times 10^{e}`.
                    let rest = input[i..].trim_start();
                    let exponent = rest.strip_prefix("10^{").and_then(|r| r.split_once('}'));
                    let after_numeral = matches!(tokens.last(), Some((LatexToken::Num(_), _)));
                    let (Some((e, after)), true, false) =
                        (exponent, after_numeral, numeral.is_empty())
                    else {
                        return latex_error("\\times is only read in 'm \\times 10^{e}'", start);
                    };
                    let value = literal_value(&format!("{}e{}", numeral, e), start)?;
                    numeral = "";
                    tokens.pop();
                    tokens.push((LatexToken::Num(value), start));
                    i = input.len() - after.len();
                }
                w if LATEX_GREEK.contains(&w) => {
                    tokens.push((LatexToken::Var(w.to_string()), start));
                }
                "frac" | "sqrt" | "sin" | "cos" | "exp" | "ln" | "min" | "max" => {
                    tokens.push((LatexToken::Head(word.to_string()), start));
                }
                _ => return latex_error(format!("unsupported command '\\{}'", word), start),
            }
        } else if c.is_ascii_digit() || c == b'.' {
            while i < bytes.len() && (bytes[i].is_ascii_digit() || bytes[i] == b'.') {
                i += 1;
            }
            numeral = &input[start..i];
            // A mantissa is checked together with its exponent.
            let is_mantissa = input[i..].trim_start().starts_with("\\times");
            let v = if is_mantissa { f64::NAN } else { literal_value(numeral, start)? };
            tokens.push((LatexToken::Num(v), start));
        } else if c.is_ascii_alphabetic() {
            i += 1;
            tokens.push((LatexToken::Var((c as char).to_string()), start));
        } else {
            i += 1;
            let tok = match c {
                b'+' => LatexToken::Plus,
                b'-' => LatexToken::Minus,
                b'^' => LatexToken::Caret,
                b'{' => LatexToken::LBrace,
                b'}' => LatexToken::RBrace,
                b'(' => LatexToken::LParen,
                b')' => LatexToken::RParen,
                b',' => LatexToken::Comma,
                b'|' if side == Some(true) => LatexToken::LAbs,
                b'|' if side == Some(false) => LatexToken::RAbs,
                _ => return latex_error("unexpected character", start),
            };
            tokens.push((tok, start));
        }
        side = None;
    }
    tokens.push((LatexToken::Eof, bytes.len()));
    Ok(tokens)
}

struct LatexParser {
    tokens: Vec<(LatexToken, usize)>,
    pos: usize,
}

impl LatexParser {
    fn peek(&self) -> &LatexToken {
        &self.tokens[self.pos].0
    }

    fn bump(&mut self) -> LatexToken {
        let tok = self.tokens[self.pos].0.clone();
        if self.pos + 1 < self.tokens.len() {
            self.pos += 1;
        }
        tok
    }

    fn expect(&mut self, expected: LatexToken) -> Result<(), ParseError> {
        if *self.peek() == expected {
            self.bump();
            return Ok(());
        }
        latex_error(
            format!("expected {:?}, found {:?}", expected, self.peek()),
            self.tokens[self.pos].1,
        )
    }

    fn delimited(&mut self, open: LatexToken, close: LatexToken) -> Result<Expr, ParseError> {
        self.expect(open)?;
        let e = self.sum()?;
        self.expect(close)?;
        Ok(e)
    }

    fn sum(&mut self) -> Result<Expr, ParseError> {
        let mut lhs = self.product()?;
        loop {
            let op = match self.peek() {
                LatexToken::Plus => BinOp::Add,
                LatexToken::Minus => BinOp::Sub,
                _ => return Ok(lhs),
            };
            self.bump();
            lhs = Expr::binary(op, lhs, self.product()?);
        }
    }

    fn product(&mut self) -> Result<Expr, ParseError> {
        let mut lhs = self.signed()?;
        while *self.peek() == LatexToken::Dot {
            self.bump();
            lhs = Expr::mul(lhs, self.signed()?);
        }
        Ok(lhs)
    }

    fn signed(&mut self) -> Result<Expr, ParseError> {
        if *self.peek() != LatexToken::Minus {
            return self.power();
        }
        self.bump();
        if let LatexToken::Num(v) = *self.peek() {
            if self.tokens.get(self.pos + 1).map(|t| &t.0) != Some(&LatexToken::Caret) {
                self.bump();
                return Ok(Expr::num(-v));
            }
        }
        Ok(Expr::neg(self.signed()?))
    }

    fn power(&mut self) -> Result<Expr, ParseError> {
        let base = self.atom()?;
        if *self.peek() != LatexToken::Caret {
            return Ok(base);
        }
        self.bump();
        let exponent = self.delimited(LatexToken::LBrace, LatexToken::RBrace)?;
        Ok(if exponent == Expr::int(2) { Expr::sq(base) } else { Expr::pow(base, exponent) })
    }

    fn atom(&mut self) -> Result<Expr, ParseError> {
        use LatexToken::{Comma, LAbs, LBrace, LParen, RAbs, RBrace, RParen};
        let position = self.tokens[self.pos].1;
        match self.peek().clone() {
            LatexToken::Num(v) => {
                self.bump();
                Ok(Expr::num(v))
            }
            LatexToken::Var(s) => {
                self.bump();
                Ok(Expr::var(s))
            }
            LParen => self.delimited(LParen, RParen),
            LAbs => Ok(Expr::unary(UnaryOp::Abs, self.delimited(LAbs, RAbs)?)),
            LatexToken::Head(h) => {
                self.bump();
                let unary = match h.as_str() {
                    "frac" => {
                        let num = self.delimited(LBrace, RBrace)?;
                        return Ok(Expr::div(num, self.delimited(LBrace, RBrace)?));
                    }
                    "sqrt" => {
                        return Ok(Expr::unary(UnaryOp::Sqrt, self.delimited(LBrace, RBrace)?));
                    }
                    "min" | "max" => {
                        self.expect(LParen)?;
                        let a = self.sum()?;
                        self.expect(Comma)?;
                        let b = self.sum()?;
                        self.expect(RParen)?;
                        let op = if h == "min" { BinOp::Min } else { BinOp::Max };
                        return Ok(Expr::binary(op, a, b));
                    }
                    "sin" => UnaryOp::Sin,
                    "cos" => UnaryOp::Cos,
                    "exp" => UnaryOp::Exp,
                    _ => UnaryOp::Ln,
                };
                Ok(Expr::unary(unary, self.delimited(LParen, RParen)?))
            }
            other => latex_error(format!("unexpected token {:?}", other), position),
        }
    }
}

/// Parse the LaTeX produced by [`Expr::to_latex`].
///
/// The accepted language is the printer's: explicit `\cdot`, braces around exponents, and
/// parenthesised function arguments. Implicit multiplication is rejected, not guessed.
pub fn parse_latex(input: &str) -> Result<Expr, ParseError> {
    let mut parser = LatexParser { tokens: tokenize_latex(input)?, pos: 0 };
    let expr = parser.sum()?;
    parser.expect(LatexToken::Eof)?;
    Ok(expr)
}
