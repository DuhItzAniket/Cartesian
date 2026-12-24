//! Recursive-descent Pratt parser for mathematical and analytical-mechanics expressions.

use crate::ast::{BinOp, Expr, UnaryOp};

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
                let slice = &input[start..i];
                let val: f64 = slice.parse().map_err(|_| ParseError {
                    message: format!("invalid number literal '{}'", slice),
                    position: start,
                })?;
                tokens.push((Token::Num(val), start));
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
