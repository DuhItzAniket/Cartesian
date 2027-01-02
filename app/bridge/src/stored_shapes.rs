//! The stored surfaces, sections and polytopes that every platform must reproduce.
//!
//! Results that rest on `+ - * /`, square root, absolute value, minimum and maximum are fixed by IEEE 754
//! and compared bit by bit. Those with sin, cos, exp, ln or a general power depend on the last digits of
//! the mathematical library, which differ between systems. For them the numbers of vertices, edges and
//! triangles must agree, and lengths, areas and volumes up to [`TOLERANCE`].

use cartesian_shapes::Grid;

use crate::Error;
use crate::space::{Drawn, Plane, PolytopeRequest, SurfaceRequest, polytope, surface};

/// `testdata/shapes.txt`, also read by the tests of the page and by its device check.
pub const STORED: &str = include_str!("../../testdata/shapes.txt");

/// The libraries err by one or two units in the last place, a share of about 4e-16 of the value of the
/// formula. The search for a vertex may in addition end one step earlier or later, at 1e-12 of the largest
/// corner value of its edge. A vertex therefore moves by about 1e-12 of an edge, and so do sizes. Ten times
/// this is allowed.
pub const TOLERANCE: f64 = 1e-11;

const MEMORY: u64 = 1 << 28;

#[derive(Debug, Clone, PartialEq)]
pub enum Shape<'a> {
    Surface(SurfaceRequest<'a>),
    Cut(SurfaceRequest<'a>, Plane),
    Polytope(PolytopeRequest),
}

/// The values of one line.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct Values {
    pub counts: Vec<i64>,
    /// NaN if there is none, for example the volume of an open surface.
    pub sizes: Vec<f64>,
    /// 0 for a cut.
    pub fingerprint: u64,
    /// sin, cos, exp, ln or a general power were used.
    pub uses_library: bool,
}

impl Values {
    pub fn agrees_with(&self, stored: &Values) -> bool {
        if self.counts != stored.counts || self.sizes.len() != stored.sizes.len() {
            return false;
        }
        let exact = !self.uses_library;
        let same = |(a, b): (&f64, &f64)| {
            (a.is_nan() && b.is_nan())
                || a == b
                || !exact && (a - b).abs() <= TOLERANCE * a.abs().max(b.abs()).max(1.0)
        };
        self.sizes.iter().zip(&stored.sizes).all(same)
            && (!exact || self.fingerprint == stored.fingerprint)
    }
}

impl std::fmt::Display for Values {
    fn fmt(&self, f: &mut std::fmt::Formatter) -> std::fmt::Result {
        self.counts.iter().try_for_each(|c| write!(f, "{c} "))?;
        // The shortest digits that give the same number again.
        self.sizes.iter().try_for_each(|s| write!(f, "{s:?} "))?;
        write!(f, "{:016x}", self.fingerprint)
    }
}

#[derive(Debug, Clone, PartialEq)]
pub struct Entry<'a> {
    /// The line without the expected values.
    pub text: &'a str,
    pub shape: Shape<'a>,
    /// `None` if the line has none yet.
    pub expected: Option<Values>,
}

impl Entry<'_> {
    pub fn matches(&self, values: &Values) -> bool {
        self.expected
            .as_ref()
            .is_some_and(|e| values.agrees_with(e))
    }

    pub fn compute(&self) -> Result<Values, Error> {
        match &self.shape {
            Shape::Surface(request) => {
                let s = surface(request)?;
                let f = &s.facts;
                let counts = [
                    f.vertices as i64,
                    f.triangles as i64,
                    f.components as i64,
                    f.euler_characteristic,
                    f.boundary_edges as i64,
                    f.jump_triangles as i64,
                ];
                Ok(Values {
                    counts: counts.to_vec(),
                    sizes: vec![f.area, f.volume, f.largest_deviation],
                    fingerprint: f.fingerprint,
                    uses_library: s.uses_library_functions,
                })
            }
            Shape::Cut(request, plane) => {
                let s = surface(request)?;
                let c = s.cut(plane)?;
                Ok(Values {
                    counts: vec![c.facts.segments as i64],
                    sizes: vec![c.facts.length, c.facts.area],
                    fingerprint: 0,
                    uses_library: s.uses_library_functions,
                })
            }
            Shape::Polytope(request) => {
                let p = polytope(request)?;
                let none = Drawn::default();
                let slice = p.slice.as_ref().unwrap_or(&none);
                let (area, volume) = p.size.unwrap_or((f64::NAN, f64::NAN));
                let mut print = 0xcbf2_9ce4_8422_2325u64;
                for value in p.body.points.iter().chain(&slice.points) {
                    for byte in value.to_bits().to_le_bytes() {
                        print = (print ^ byte as u64).wrapping_mul(0x0000_0100_0000_01b3);
                    }
                }
                Ok(Values {
                    counts: vec![
                        slice.points.len() as i64 / 3,
                        slice.edges.len() as i64 / 2,
                        slice.lengths.len() as i64,
                    ],
                    sizes: vec![area, volume],
                    fingerprint: print,
                    uses_library: !request.rotations.is_empty(),
                })
            }
        }
    }
}

/// Reads the lines described at the top of the file. Panics if one is wrong, because the file is part of
/// the program.
pub fn parse(text: &str) -> Vec<Entry<'_>> {
    text.lines()
        .map(str::trim)
        .filter(|l| !l.is_empty() && !l.starts_with('#'))
        .map(parse_line)
        .collect()
}

/// A single minus sign stands for no numbers.
fn numbers(text: &str) -> Vec<f64> {
    text.split_whitespace()
        .filter(|v| *v != "-")
        .map(|v| v.parse().expect("a number"))
        .collect()
}

fn parse_line(line: &str) -> Entry<'_> {
    // The equation may contain bars, but none with a space on both sides.
    let line = line.strip_suffix('|').unwrap_or(line).trim_end();
    let cut_at = line.rfind(" | ");
    let fields: Vec<&str> = line.split(" | ").map(str::trim).collect();
    let wanted = match fields[0] {
        "surface" => 4,
        "cut" | "polytope" => 5,
        other => panic!("unknown kind of line: {other}"),
    };
    let expected = fields.get(wanted).filter(|f| !f.is_empty());
    let text = match (cut_at, fields.len() > wanted) {
        (Some(at), true) => line[..at].trim_end(),
        _ => line.trim_end(),
    };
    let surface = |equation, bounds: &str, cells: &str| {
        let [x0, x1, y0, y1, z0, z1] = numbers(bounds)[..] else {
            panic!("six bounds expected: {line}")
        };
        let [nx, ny, nz] = numbers(cells)[..] else {
            panic!("three numbers of cells expected: {line}")
        };
        SurfaceRequest {
            equation,
            names: Vec::new(),
            values: Vec::new(),
            grid: Grid {
                low: [x0, y0, z0],
                high: [x1, y1, z1],
                cells: [nx as u32, ny as u32, nz as u32],
            },
            measure: true,
            memory_limit: MEMORY,
        }
    };
    let (shape, counts) = match fields[0] {
        "surface" => (Shape::Surface(surface(fields[1], fields[2], fields[3])), 6),
        "cut" => {
            let [a, b, c, offset] = numbers(fields[4])[..] else {
                panic!("normal and offset expected: {line}")
            };
            let plane = Plane {
                normal: [a, b, c],
                offset,
            };
            (
                Shape::Cut(surface(fields[1], fields[2], fields[3]), plane),
                1,
            )
        }
        _ => {
            let [kind, dimension, circumradius] = numbers(fields[1])[..] else {
                panic!("kind, dimension and radius expected: {line}")
            };
            let turns = fields[2].split(',').filter(|t| t.trim() != "-");
            let request = PolytopeRequest {
                kind: kind as u32,
                dimension: dimension as u32,
                circumradius,
                rotations: turns
                    .map(|t| {
                        let turn = numbers(t);
                        (turn[0] as u32, turn[1] as u32, turn[2])
                    })
                    .collect(),
                eye: numbers(fields[3])[0],
                slices: numbers(fields[4]),
                polygons: true,
                memory_limit: MEMORY,
            };
            (Shape::Polytope(request), 3)
        }
    };
    let expected = expected.map(|text| {
        let mut values: Vec<&str> = text.split_whitespace().collect();
        let print = values.pop().expect("a fingerprint");
        Values {
            counts: values[..counts]
                .iter()
                .map(|v| v.parse().expect("a count"))
                .collect(),
            sizes: values[counts..]
                .iter()
                .map(|v| v.parse().expect("a size"))
                .collect(),
            fingerprint: u64::from_str_radix(print, 16).expect("a fingerprint"),
            uses_library: false,
        }
    });
    Entry {
        text,
        shape,
        expected,
    }
}
