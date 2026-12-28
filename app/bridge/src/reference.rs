//! The stored set of equations whose plots every platform must reproduce.

use crate::{Error, Method, Plot, Request, View, plot};

/// `testdata/plots.txt`, also read by the tests of the page and by its device check.
pub const STORED: &str = include_str!("../../testdata/plots.txt");

#[derive(Debug, Clone, PartialEq)]
pub struct Reference<'a> {
    pub request: Request<'a>,
    pub marked: usize,
    pub excluded_tiles: u32,
    pub evaluations: u32,
    pub fingerprint: u64,
}

impl Reference<'_> {
    pub fn matches(&self, plot: &Plot) -> bool {
        (
            self.marked,
            self.excluded_tiles,
            self.evaluations,
            self.fingerprint,
        ) == (
            plot.marked.len(),
            plot.excluded_tiles,
            plot.evaluations,
            plot.fingerprint,
        )
    }

    /// Runs the plotter for this entry.
    pub fn compute(&self) -> Result<Plot, Error> {
        plot(&self.request)
    }
}

/// Reads lines of the form `equation | x_min x_max y_min y_max | depth | marked excluded
/// evaluations fingerprint`. Empty lines and lines that start with `#` are skipped. In a new line
/// the last field may be missing; it then reads as zeros.
pub fn parse(text: &str) -> Vec<Reference<'_>> {
    text.lines()
        .map(str::trim)
        .filter(|l| !l.is_empty() && !l.starts_with('#'))
        .map(parse_line)
        .collect()
}

fn parse_line(line: &str) -> Reference<'_> {
    let mut fields = line.split('|').map(str::trim);
    let mut next = || fields.next().unwrap_or("");
    let (equation, view, depth, expected) = (next(), next(), next(), next());
    let bounds: Vec<f64> = view
        .split_whitespace()
        .map(|v| v.parse().expect("a bound of the view"))
        .collect();
    let [x_min, x_max, y_min, y_max] = bounds[..] else {
        panic!("four bounds expected: {line}")
    };
    let mut counts = expected.split_whitespace();
    let mut count = || counts.next().map_or(0, |v| v.parse().expect("a count"));
    let (marked, excluded_tiles, evaluations) = (count() as usize, count(), count());
    Reference {
        request: Request {
            equation,
            names: Vec::new(),
            values: Vec::new(),
            method: Method::Interval,
            tiles: false,
            view: View {
                x_min,
                x_max,
                y_min,
                y_max,
            },
            depth: depth.parse().expect("a depth"),
            fingerprint: true,
            section: None,
        },
        marked,
        excluded_tiles,
        evaluations,
        fingerprint: counts
            .next()
            .map_or(0, |v| u64::from_str_radix(v, 16).expect("a fingerprint")),
    }
}
