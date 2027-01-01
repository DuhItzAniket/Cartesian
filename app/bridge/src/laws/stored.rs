//! Measured pairs with the answers of the reference in Python, `research-ai/cartesian_ai/hybrid.py`. The head of
//! the file says how it is written.

use std::collections::HashMap;

use cartesian_shapes::laws::Pairs;

use super::{HEAD, engine};
use crate::packed::{put_numbers, put_words};

pub const STORED: &str = include_str!("../../../testdata/laws.txt");

pub struct Case<'a> {
    pub name: &'a str,
    /// x, y and perhaps uncertainties.
    pub columns: Vec<Vec<f64>>,
    expected: HashMap<&'a str, &'a str>,
}

pub fn parse(text: &str) -> Vec<Case<'_>> {
    let mut lines = text
        .lines()
        .filter(|l| !l.is_empty() && !l.starts_with('#'));
    let mut cases = Vec::new();
    while let Some(head) = lines.next() {
        let name = head.strip_prefix("case ").expect("the head of a case");
        let mut next = || lines.next().expect("a case ends too early");
        let mut columns = Vec::new();
        let expected = loop {
            let line = next();
            if let Some(expected) = line.strip_prefix("expect ") {
                break expected;
            }
            let numbers = line.split(' ').map(|v| v.parse().expect("a number"));
            columns.push(numbers.collect());
        };
        cases.push(Case {
            name,
            columns,
            expected: expected
                .split(' ')
                .map(|word| word.split_once('=').expect("KEY=VALUE"))
                .collect(),
        });
    }
    cases
}

impl Case<'_> {
    pub fn pairs(&self) -> Pairs<'_> {
        Pairs {
            x: &self.columns[0],
            y: &self.columns[1],
            sigma: self.columns.get(2).map(Vec::as_slice),
        }
    }

    pub fn request(&self) -> Vec<u8> {
        pack(&self.columns, 0)
    }

    /// What differs from the stored answer, or nothing.
    pub fn compare(&self, found: &engine::Found) -> Vec<String> {
        let mut different = Vec::new();
        let first = found.laws.first();
        let of_law = |get: fn(&engine::Law) -> f64| first.map_or(f64::NAN, get);
        for (key, value) in &self.expected {
            let number = || value.parse::<f64>().expect("a number");
            let near = |mine: f64, error: f64| (mine - number()).abs() <= error;
            let share =
                |mine: f64| near(mine, 1e-3 * number().abs()) || mine.is_nan() && number().is_nan();
            let allowed = self
                .expected
                .get("J-error")
                .map_or(1e-3, |v| v.parse().expect("a number"));
            let equal = match *key {
                "described" => found.described == (*value == "1"),
                "signs" => near(f64::from(found.signs), 0.0),
                "close" => near(f64::from(found.close), 0.0),
                "fitted" => near(f64::from(found.fitted), 0.0),
                "offset" => near(found.offset, 1e-9),
                "structure" => first.is_some_and(|l| l.structure == *value),
                "J" => near(of_law(|l| l.score), allowed),
                "J-error" => true,
                "misfit" => share(of_law(|l| l.misfit)),
                "explained" => near(of_law(|l| l.explained), 1e-6),
                "chi2" => share(of_law(|l| l.chi_squared)),
                "constants" => first.is_some_and(|l| {
                    let stored: Vec<f64> = value
                        .split(',')
                        .map(|v| v.parse().expect("a number"))
                        .collect();
                    stored.len() == l.constants.len()
                        && stored
                            .iter()
                            .zip(&l.constants)
                            .all(|(a, b)| (a - b).abs() <= 1e-3 * a.abs())
                }),
                "suspect" => found
                    .suspect
                    .as_ref()
                    .is_some_and(|s| s.index.to_string() == *value),
                "without" => found
                    .suspect
                    .as_ref()
                    .is_some_and(|s| s.structure == *value),
                _ => panic!("{}: the word {key} is not known", self.name),
            };
            if !equal {
                different.push(format!("{key} is not {value}"));
            }
        }
        if found.suspect.is_some() && !self.expected.contains_key("suspect") {
            different.push("a point is suspected".into());
        }
        different.sort();
        different
    }
}

/// A request for job 9 with at most `keep` laws in the answer, 0 for the usual number.
pub fn pack(columns: &[Vec<f64>], keep: u32) -> Vec<u8> {
    let rows = columns[0].len();
    let mut out = Vec::with_capacity(HEAD + 8 * rows * columns.len());
    let third = u32::from(columns.len() == 3);
    put_words(&mut out, &[9, 0, third, keep, rows as u32, 0, 0, 0]);
    columns.iter().for_each(|c| put_numbers(&mut out, c));
    out
}
