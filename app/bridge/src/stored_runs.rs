//! Runs with a stored end, which every platform must reproduce.
//!
//! Equal bits cannot be asked for: the control of the steps uses the function `pow` of the system, whose last
//! digit differs, also for systems without any function. The steps are then slightly different, and their number
//! can change by a few.

use cartesian_shapes::simulation::{Ended, Method};

use crate::Error;
use crate::run::{DEFAULT_MEMORY, Run, RunRequest};

/// `testdata/runs.txt`, also read by the tests of the page.
pub const STORED: &str = include_str!("../../testdata/runs.txt");

/// For every number of the last row, as a share of its size, or of 1 if it is smaller.
pub const TOLERANCE: f64 = 1e-9;
/// For the number of steps.
pub const STEPS: f64 = 0.01;

/// What a run has come to.
#[derive(Debug, Clone, PartialEq)]
pub struct Outcome {
    pub ended: Ended,
    pub measured: bool,
    pub steps: u64,
    /// Time, states and quantities.
    pub last: Vec<f64>,
}

const WORDS: [(&str, Ended); 7] = [
    ("finished", Ended::Finished),
    ("condition", Ended::Event),
    ("step-too-small", Ended::StepTooSmall),
    ("blow-up", Ended::BlowUp),
    ("undefined", Ended::Undefined),
    ("out-of-memory", Ended::OutOfMemory),
    ("overflow", Ended::Overflow),
];

impl std::fmt::Display for Outcome {
    fn fmt(&self, f: &mut std::fmt::Formatter) -> std::fmt::Result {
        let word = WORDS.iter().find(|(_, e)| *e == self.ended);
        let evidence = if self.measured { "measured" } else { "preview" };
        write!(
            f,
            "{} {evidence} {} |",
            word.map_or("?", |w| w.0),
            self.steps
        )?;
        // The shortest digits that give the same number again.
        self.last.iter().try_for_each(|v| write!(f, " {v:?}"))
    }
}

#[derive(Debug, Clone, PartialEq)]
pub struct Entry<'a> {
    /// The line without the expected values.
    pub text: &'a str,
    pub request: RunRequest<'a>,
    /// `None` if the line has none yet.
    pub expected: Option<Outcome>,
}

impl Entry<'_> {
    pub fn compute(&self) -> Result<Outcome, Error> {
        let mut run = Run::open(&self.request, &[])?;
        while !run.work(u64::MAX)? {}
        let last = run.rows().chunks_exact(run.width()).next_back();
        Ok(Outcome {
            ended: run.ended(),
            measured: run.is_measured(),
            steps: run.counts().steps,
            last: last.unwrap_or_default().to_vec(),
        })
    }

    pub fn matches(&self, found: &Outcome) -> bool {
        let Some(stored) = &self.expected else {
            return false;
        };
        let near = |(a, b): (&f64, &f64)| (a - b).abs() <= TOLERANCE * b.abs().max(1.0);
        let steps = found.steps.abs_diff(stored.steps) as f64;
        found.ended == stored.ended
            && found.measured == stored.measured
            && steps <= (STEPS * stored.steps as f64).max(2.0)
            && found.last.len() == stored.last.len()
            && found.last.iter().zip(&stored.last).all(near)
    }
}

/// Reads the lines described at the top of the file. Panics if one is wrong, because the file is part of the
/// program.
pub fn parse(text: &str) -> Vec<Entry<'_>> {
    let wrong = |line: &str| panic!("a wrong line in testdata/runs.txt: {line}");
    text.lines()
        .map(str::trim)
        .filter(|l| !l.is_empty() && !l.starts_with('#'))
        .map(|l| parse_line(l).unwrap_or_else(|| wrong(l)))
        .collect()
}

fn parse_line(line: &str) -> Option<Entry<'_>> {
    let parts: Vec<&str> = line.split('|').map(str::trim).collect();
    let [system, letters, control, result @ ..] = &parts[..] else {
        return None;
    };
    let number = |word: &str| word.trim().parse::<f64>().ok();
    let (mut names, mut values) = (Vec::new(), Vec::new());
    for letter in letters.split(',').filter(|l| *l != "-") {
        let (name, value) = letter.split_once('=')?;
        names.push(name.trim());
        values.push(number(value)?);
    }
    let words = |text: &'_ str| {
        text.split_whitespace()
            .map(str::to_string)
            .collect::<Vec<_>>()
    };
    let [end, rows, method, tolerance] = &words(control)[..] else {
        return None;
    };
    let relative = number(tolerance)?;
    let request = RunRequest {
        system,
        names,
        values,
        end: number(end)?,
        rows: rows.parse().ok()?,
        method: match method.as_str() {
            "explicit" => Method::Explicit,
            "implicit" => Method::Implicit,
            _ => return None,
        },
        relative,
        absolute: relative / 100.0,
        longest: 0.0,
        compare: true,
        always: false,
        rates: false,
        memory_limit: DEFAULT_MEMORY,
    };
    let expected = match result {
        [] => None,
        [facts, last] => {
            let [word, evidence, steps] = &words(facts)[..] else {
                return None;
            };
            Some(Outcome {
                ended: WORDS.iter().find(|w| w.0 == word)?.1,
                measured: evidence == "measured",
                steps: steps.parse().ok()?,
                last: words(last)
                    .iter()
                    .map(|v| number(v))
                    .collect::<Option<_>>()?,
            })
        }
        _ => return None,
    };
    let length = line.split('|').take(3).map(|p| p.len() + 1).sum::<usize>() - 1;
    Some(Entry {
        text: line[..length].trim(),
        request,
        expected,
    })
}
