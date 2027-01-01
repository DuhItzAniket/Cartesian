//! Reads a typed equation with `abscissa::notation` and says what the plotter will draw.

use abscissa::ast::{BinOp, Expr, UnaryOp};
use abscissa::notation::{self, Notation, Reading, Statement, typeset};
use ordinate::bind_parameters;

use crate::{Error, ErrorKind, algebra, json, limits, proposals};

/// Where an equation is drawn. All other letters are parameters.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Coordinates {
    /// x and y
    #[default]
    Plane,
    /// x, y and z
    Space,
}

impl Coordinates {
    pub(crate) fn names(self) -> &'static [&'static str] {
        match self {
            Coordinates::Plane => &["x", "y"],
            Coordinates::Space => &["x", "y", "z"],
        }
    }
}

/// An equation of the plane or of space, ready to be drawn.
#[derive(Debug, Clone, PartialEq)]
pub struct Formula {
    pub reading: Reading,
    pub coordinates: Coordinates,
    /// Left side minus right side, in the coordinates and the parameters. Its zeros are the curve or the
    /// surface.
    pub difference: Expr,
    /// In space: the function f of x and y if the equation says z = f(x, y).
    pub height: Option<Expr>,
    /// All names except the coordinates, sorted.
    pub parameters: Vec<String>,
    /// Text for the page: places in UTF-16 units and messages.
    pub warnings: Vec<(u32, String)>,
}

/// Position in the text in UTF-16 units, as in JavaScript strings.
pub(crate) fn utf16(text: &str, characters: usize) -> u32 {
    text.chars()
        .take(characters)
        .map(|c| c.len_utf16() as u32)
        .sum()
}

/// Text with a backslash is read as LaTeX, because no plain formula contains one.
pub(crate) fn notation_of(text: &str) -> Notation {
    if text.contains('\\') {
        Notation::Latex
    } else {
        Notation::Text
    }
}

/// Reads an equation of the plane.
pub fn read(text: &str) -> Result<Formula, Error> {
    read_in(text, Coordinates::Plane)
}

pub fn read_in(text: &str, coordinates: Coordinates) -> Result<Formula, Error> {
    let formula = read_plain(text, coordinates);
    formula.map_err(|mut e| {
        if matches!(e.kind, ErrorKind::Syntax | ErrorKind::Expression) {
            proposals::explain(text, coordinates, &mut e);
        }
        e
    })
}

/// [`read_in`] without proposals for a correction.
pub(crate) fn read_plain(text: &str, coordinates: Coordinates) -> Result<Formula, Error> {
    limits::check_length(text)?;
    let reading = notation::read(text, notation_of(text)).map_err(|e| Error {
        kind: ErrorKind::Syntax,
        position: Some(utf16(text, e.position)),
        message: e.message,
        advice: e.suggestion,
        ..Error::default()
    })?;
    let mut warnings: Vec<(u32, String)> = reading
        .warnings
        .iter()
        .map(|w| (utf16(text, w.position), w.message.clone()))
        .collect();
    let difference = match &reading.statement {
        Statement::Expression => {
            return Err(Error {
                kind: ErrorKind::Expression,
                message: "This is an expression, not an equation.".into(),
                advice: "An equation has an equals sign.".into(),
                ..Error::default()
            });
        }
        Statement::Function { of, .. } if reading.swapped => {
            Expr::sub(reading.expr.substitute(of, &Expr::var("x")), Expr::var("y"))
        }
        Statement::Inequality(_) => {
            let message = match coordinates {
                Coordinates::Plane => {
                    "Only the boundary is drawn, where both sides are equal. The signs of the tiles show on which side the inequality holds."
                }
                Coordinates::Space => "Only the boundary is drawn, where both sides are equal.",
            };
            warnings.insert(0, (0, message.into()));
            reading.implicit()
        }
        _ => reading.implicit(),
    };
    let names = difference.free_vars();
    let is_coordinate = |n: &String| coordinates.names().contains(&n.as_str());
    if !names.iter().any(is_coordinate) {
        // The reader has a similar warning, but knows z and t as coordinates too.
        warnings.retain(|(_, m)| !m.contains("none of the coordinates"));
        let has = |name: &str| names.iter().any(|n| n == name);
        let message = if has("r") && (has("theta") || has("phi")) {
            "Polar coordinates are not supported, so these letters are read as parameters. Write sqrt(x^2 + y^2) for r, and x/sqrt(x^2 + y^2) for the cosine of the angle."
        } else if coordinates == Coordinates::Space {
            "The equation contains none of x, y and z. It holds everywhere or nowhere."
        } else {
            "The equation contains neither x nor y. It holds everywhere or nowhere."
        };
        warnings.push((0, message.into()));
    }
    let parameters = names.into_iter().filter(|n| !is_coordinate(n)).collect();
    let height = match coordinates {
        Coordinates::Plane => None,
        Coordinates::Space => height_of(&reading),
    };
    Ok(Formula {
        reading,
        coordinates,
        difference,
        height,
        parameters,
        warnings,
    })
}

/// f if the equation has z alone on one side and f without z on the other.
fn height_of(reading: &Reading) -> Option<Expr> {
    let (Statement::Equation, Expr::Binary(BinOp::Sub, left, right)) =
        (&reading.statement, &reading.expr)
    else {
        return None;
    };
    let z = Expr::var("z");
    let other = if **left == z {
        right
    } else if **right == z {
        left
    } else {
        return None;
    };
    (!other.free_vars().iter().any(|n| n == "z")).then(|| (**other).clone())
}

impl Formula {
    /// The difference with numbers in place of the parameters. `values` belongs to `names`; names that
    /// do not occur are ignored.
    pub fn bind(&self, names: &[&str], values: &[f64]) -> Result<Expr, Error> {
        self.bind_in(&self.difference, names, values)
    }

    /// The same for another expression of this formula.
    pub fn bind_in(&self, of: &Expr, names: &[&str], values: &[f64]) -> Result<Expr, Error> {
        let mut chosen = Vec::new();
        for name in &self.parameters {
            match names
                .iter()
                .position(|n| n == name)
                .and_then(|i| values.get(i))
            {
                Some(v) if v.is_finite() => chosen.push(*v),
                _ => {
                    let message = format!("The parameter {name} has no value.");
                    return Err(Error::new(ErrorKind::Parameter, message));
                }
            }
        }
        let names: Vec<&str> = self.parameters.iter().map(String::as_str).collect();
        Ok(bind_parameters(of, &names, &chosen))
    }

    /// Functions of the system library on which the enclosure rests, in the order of the list below.
    pub fn library_functions(&self) -> Vec<&'static str> {
        let mut found = Vec::new();
        collect(&self.difference, &mut found);
        let order = ["sin", "cos", "exp", "ln", "powers"];
        order.into_iter().filter(|n| found.contains(n)).collect()
    }

    pub fn to_json(&self) -> String {
        let r = &self.reading;
        let statement = match r.statement {
            Statement::Expression => "expression",
            Statement::Function { .. } => "function",
            Statement::Equation => "equation",
            Statement::Inequality(_) => "inequality",
        };
        let strings = |items: &[String]| json::list(items.iter().map(|s| json::string(s)));
        let form = match (self.coordinates, &self.height) {
            (Coordinates::Plane, _) => "curve",
            (Coordinates::Space, Some(_)) => "height",
            (Coordinates::Space, None) => "surface",
        };
        json::object(&[
            ("ok", "true".into()),
            ("statement", json::string(statement)),
            ("form", json::string(form)),
            ("text", json::string(&r.text)),
            ("latex", json::string(&r.latex)),
            ("tree", json::node(&typeset::statement(r))),
            (
                "difference",
                json::node(&typeset::expression(&self.difference)),
            ),
            ("parameters", strings(&self.parameters)),
            (
                "letters",
                json::list(
                    self.parameters
                        .iter()
                        .map(|n| json::node(&typeset::expression(&Expr::var(n.as_str())))),
                ),
            ),
            (
                "library",
                json::list(self.library_functions().iter().map(|s| json::string(s))),
            ),
            (
                "warnings",
                json::list(self.warnings.iter().map(|(at, message)| {
                    json::object(&[
                        ("position", at.to_string()),
                        ("message", json::string(message)),
                    ])
                })),
            ),
            ("slopes", strings(&algebra::slopes(self))),
            (
                "rewrites",
                json::list(r.rewrites.iter().map(|w| {
                    json::object(&[
                        ("function", json::string(w.function)),
                        ("formula", json::string(w.formula)),
                        ("domain", json::string(w.domain)),
                    ])
                })),
            ),
        ])
    }
}

pub(crate) fn uses_library_functions(expr: &Expr) -> bool {
    let mut found = Vec::new();
    collect(expr, &mut found);
    !found.is_empty()
}

pub(crate) fn collect(expr: &Expr, found: &mut Vec<&'static str>) {
    match expr {
        Expr::Num(_) | Expr::Var(_) => {}
        Expr::Unary(op, a) => {
            if let UnaryOp::Sin | UnaryOp::Cos | UnaryOp::Exp | UnaryOp::Ln = op {
                found.push(op.name());
            }
            collect(a, found);
        }
        Expr::Binary(op, a, b) => {
            // A power with an integer exponent is computed by multiplications.
            if *op == BinOp::Pow && b.as_exact_int().is_none() {
                found.push("powers");
            }
            collect(a, found);
            collect(b, found);
        }
    }
}
