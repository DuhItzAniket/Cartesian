//! Packed requests and answers for systems and their runs, jobs 20 to 26. The page has the other side in
//! `src/engine/packed-run.ts`. Numbers are little-endian `f64`, words are `u32`, as in `packed.rs`.
//!
//! **20, read a system:** eight words, 20 and zeros, then the text in UTF-8. The answer is JSON alone, as for a
//! formula.
//!
//! **21, open a run:** ten words: 21, rows, flags (1 compare with a finer run, 2 rates, 4 implicit method, 8
//! compare however long it takes), number of parameters, 0, 0 (for fields: nodes and ends), allowed memory in
//! MiB (0: [`DEFAULT_MEMORY`]), length of the names in bytes, any number for the first number of a run, 0. Then
//! end, relative and absolute tolerance, longest step (0: automatic), 0, 0 (for fields: low and high x); then
//! values and names of the parameters and the text, as in `packed.rs`.
//! Answer: `LAYOUT`, 0, number of the run, kind (0 equations), states, quantities, rates, 0, 0, 0 (for fields:
//! their number and the nodes); then start, end, distance of the rows (NaN while it is not known), NaN (for
//! fields: spacing), bytes of the run and of the finer run, evaluations per step.
//!
//! **22, more of a run:** eight words: 22, run, first row, most rows (0: as many as fit into 4 MiB), budget in
//! thousands of evaluations (0: only read), 0, 0, 0. Answer:
//! - 16 words: `LAYOUT`, 0, end (0 not ended, 1 finished, 2 condition, 3 step too small, 4 grows without
//!   bound, 5 no value, 6 out of memory, 7 beyond the largest number), phase (0 looks for the end, 1 runs, 2 compares, 3 done), warnings of
//!   the run and of the finer one (bits of `CartesianSimWarning`), rows computed, first row here, rows here,
//!   numbers per row, number of facts, flags (1 done, 2 measured, 4 library functions, 8 the last row lies off
//!   the raster, 16 the finer run was left out because it would take too long, 32 implicit method, 64 the line between the rows is not the
//!   solution), failed state plus 1 or 0, state or quantity that is farthest from that line plus 1 or 0, and two zeros.
//! - 12 numbers, NaN while unknown: share, time, last step, limit of the step (infinity for equations), time
//!   of the finer run, time of the end, the same of the finer run, time up to which both agree, largest
//!   difference as a share of the range of its state, distance of the rows, largest distance of the solution from
//!   the line that joins them as a share of a range or of the length (infinity beside a pole), and its time.
//! - 8 words of 64 bits: steps, rejected steps, evaluations, steps at the limit; the same of the finer run.
//! - For every state and quantity 9 numbers: lowest, highest, first and last value, largest change from the
//!   first and its time, largest difference to the finer run and its time, first time without a value.
//! - The rows: time, states, quantities, and perhaps the rates of these.
//!
//! **23, close:** 23 and the run. The answer has no content, also for a run that is closed already.
//!
//! **24, arrows:** eight words: 24, columns, rows, number of parameters, state across (2^32 - 1: the
//! independent variable), state upwards, number of states, length of the names; then time, low and high
//! across, low and high upwards, a value per state; then parameters, names and text. Answer: `LAYOUT`, 0,
//! columns, rows, cells without a value, flags (4 library functions), and two `f32` per cell.
//!
//! **25, save:** 25 and the run. Answer: `LAYOUT`, 0, length, 0, and the bytes.
//! **26, restore:** 26, length, and the bytes, then the request of job 21 that the run must belong to. Without it
//! every saved run is taken. The answer is that of job 21.

use cartesian_shapes::simulation::{Ended, Method};

use crate::packed::{LAYOUT, Packed, buffer, encode_error, error_json, put_numbers, put_words};
use crate::run::{
    Arrows, ArrowsRequest, Counts, DEFAULT_MEMORY, Phase, Run, RunRequest, arrows, checksum, close,
    keep, with_run,
};
use crate::system::{MOST_STATES, read_system};
use crate::{Error, ErrorKind, View};

/// Words before the text of a system (job 20).
const HEAD: usize = 32;
const OPEN_HEAD: usize = 88;
const ARROWS_HEAD: usize = 72;
/// Most bytes of rows in one answer.
const MOST_ROW_BYTES: usize = 4 << 20;

/// One of these requests while it is answered. It works in steps, so that a long one can be given up; what a
/// run has computed by then stays in the run.
pub(crate) enum RunTask {
    /// Everything that is answered at once: the whole request.
    Other(Vec<u8>),
    More {
        run: u32,
        first: u32,
        most: u32,
        /// Evaluations that are left, and all of them.
        left: u64,
        budget: u64,
    },
}

impl RunTask {
    /// `request` is the whole request. Its first word is one of 20 to 26; nothing else was checked.
    pub(crate) fn new(request: &[u8]) -> Self {
        let packed = Packed(request);
        match [0, 1, 2, 3, 4].map(|i| packed.word(i)) {
            [
                Some(22),
                Some(run),
                Some(first),
                Some(most),
                Some(thousands),
            ] => {
                let budget = u64::from(thousands) * 1000;
                RunTask::More {
                    run,
                    first,
                    most,
                    left: budget,
                    budget,
                }
            }
            _ => RunTask::Other(request.to_vec()),
        }
    }

    /// Works for about so many evaluations of a formula. Returns the answer at the end.
    pub(crate) fn advance(&mut self, evaluations: u64) -> Option<Vec<u8>> {
        let answer = match self {
            RunTask::Other(request) => answer(request),
            RunTask::More {
                run,
                first,
                most,
                left,
                ..
            } => with_run(*run, |run| {
                if *left > 0 {
                    let piece = evaluations.clamp(1, *left);
                    *left = if run.work(piece)? { 0 } else { *left - piece };
                }
                match *left {
                    0 => encode_part(run, *first, *most).map(Some),
                    _ => Ok(None),
                }
            })
            .transpose()?,
        };
        Some(answer.unwrap_or_else(|e| encode_error(&e)))
    }

    /// Between 0 and 1.
    pub(crate) fn progress(&self) -> f64 {
        match self {
            RunTask::More { left, budget, .. } if *budget > 0 => {
                1.0 - *left as f64 / *budget as f64
            }
            _ => 0.0,
        }
    }
}

fn answer(request: &[u8]) -> Result<Vec<u8>, Error> {
    let packed = Packed(request);
    let unreadable = || Error::new(ErrorKind::Internal, "The request cannot be read.");
    let word = |i| packed.word(i).ok_or_else(unreadable);
    match word(0)? {
        20 => {
            let text = std::str::from_utf8(request.get(HEAD..).unwrap_or_default());
            let read = text.map_err(|_| unreadable()).and_then(read_system);
            let json = read.map_or_else(|e| error_json(&e), |system| system.to_json());
            Ok(json.into_bytes())
        }
        21 => {
            let open = open_request(request).ok_or_else(unreadable)?;
            opened(Run::open(&open, request)?, word(8)?)
        }
        23 => {
            close(word(1)?);
            let mut out = Vec::new();
            put_words(&mut out, &[LAYOUT, 0]);
            Ok(out)
        }
        24 => {
            let (columns, rows) = (word(1)?, word(2)?);
            let request = arrows_request(&packed).ok_or_else(unreadable)?;
            encode_arrows(columns, rows, &arrows(&request)?)
        }
        25 => {
            let saved = with_run(word(1)?, Run::save)?;
            let mut out = buffer(16 + saved.len())?;
            put_words(&mut out, &[LAYOUT, 0, saved.len() as u32, 0]);
            out.extend(saved);
            Ok(out)
        }
        26 => {
            let rest = request.get(8..).ok_or_else(unreadable)?;
            let (saved, wanted) =
                (rest.split_at_checked(word(1)? as usize)).ok_or_else(unreadable)?;
            let wanted = Some(wanted).filter(|w| !w.is_empty());
            opened(Run::restore_for(saved, wanted)?, checksum(saved) as u32)
        }
        _ => Err(unreadable()),
    }
}

/// A request of job 21.
pub(crate) fn open_request(bytes: &[u8]) -> Option<RunRequest<'_>> {
    let packed = Packed(bytes);
    let (values, names, system) = packed.formula(OPEN_HEAD)?;
    let flags = packed.word(2)?;
    let known = packed.word(0)? == 21 && flags < 16;
    // For fields, which this version does not know.
    let fields = [4, 5, 9].iter().any(|i| packed.word(*i) != Some(0));
    if !known || fields {
        return None;
    }
    Some(RunRequest {
        system,
        names,
        values,
        end: packed.number(40)?,
        rows: packed.word(1)?,
        method: if flags & 4 == 0 {
            Method::Explicit
        } else {
            Method::Implicit
        },
        relative: packed.number(48)?,
        absolute: packed.number(56)?,
        longest: packed.number(64)?,
        compare: flags & 1 != 0,
        always: flags & 8 != 0,
        rates: flags & 2 != 0,
        memory_limit: match packed.word(6)? {
            0 => DEFAULT_MEMORY,
            megabytes => u64::from(megabytes) << 20,
        },
    })
}

fn arrows_request<'a>(packed: &Packed<'a>) -> Option<ArrowsRequest<'a>> {
    let states = packed.word(6)? as usize;
    if states > MOST_STATES {
        return None;
    }
    let (values, names, system) = packed.formula(ARROWS_HEAD + 8 * states)?;
    Some(ArrowsRequest {
        system,
        names,
        values,
        time: packed.number(32)?,
        across: Some(packed.word(4)?).filter(|i| *i != u32::MAX),
        upwards: packed.word(5)?,
        state: packed.numbers(ARROWS_HEAD, states)?,
        view: View {
            x_min: packed.number(40)?,
            x_max: packed.number(48)?,
            y_min: packed.number(56)?,
            y_max: packed.number(64)?,
        },
        columns: packed.word(1)?,
        rows: packed.word(2)?,
    })
}

/// Keeps the run and tells its number and its size.
fn opened(run: Run, seed: u32) -> Result<Vec<u8>, Error> {
    let (states, columns) = (run.states() as u32, run.columns() as u32);
    let numbers = [
        run.from(),
        run.end(),
        run.interval,
        f64::NAN,
        run.bytes,
        run.finer_bytes,
        run.evaluations_per_step,
    ];
    let rates = if run.has_rates() { columns } else { 0 };
    let number = keep(run, seed);
    let mut out = Vec::new();
    put_words(&mut out, &[LAYOUT, 0, number, 0, states]);
    put_words(&mut out, &[columns - states, rates, 0, 0, 0]);
    put_numbers(&mut out, &numbers);
    Ok(out)
}

fn encode_part(run: &Run, first: u32, most: u32) -> Result<Vec<u8>, Error> {
    let (width, facts) = (run.width(), run.facts());
    let computed = run.rows().len() / width;
    let first = (first as usize).min(computed);
    let fit = (MOST_ROW_BYTES / (8 * width)).max(1);
    let most = if most == 0 {
        fit
    } else {
        fit.min(most as usize)
    };
    let rows = &run.rows()[first * width..(first + most).min(computed) * width];
    let (own, finer) = (run.counts(), run.finer_counts());
    let (ended, done) = (run.ended(), run.phase() == Phase::Done);
    let flags = done as u32
        | (run.is_measured() as u32) << 1
        | (run.uses_library_functions() as u32) << 2
        | (run.off_raster as u32) << 3
        | (run.is_left_out() as u32) << 4
        | ((run.method() == Method::Implicit) as u32) << 5
        | (!run.is_followed() as u32) << 6;

    let mut out = buffer(224 + 72 * facts.len() + 8 * rows.len())?;
    put_words(&mut out, &[LAYOUT, 0, ended as u32, run.phase() as u32]);
    put_words(&mut out, &[own.warnings, finer.warnings]);
    let counts = [computed, first, rows.len() / width, width, facts.len()];
    put_words(&mut out, &counts.map(|n| n as u32));
    let failed = run.failed().map_or(0, |i| i as u32 + 1);
    let farthest = run.gap().column.map_or(0, |i| i as u32 + 1);
    put_words(&mut out, &[flags, failed, farthest, 0, 0]);
    let at_end = |ended: Ended, time: f64| if ended == Ended::Not { f64::NAN } else { time };
    put_numbers(
        &mut out,
        &[
            run.share(),
            own.time,
            own.step,
            f64::INFINITY,
            finer.time,
            at_end(ended, own.time),
            at_end(run.finer_ended, finer.time),
            run.agrees_until(),
            run.largest_share(),
            run.interval,
            run.gap().share,
            run.gap().at,
        ],
    );
    for Counts {
        steps,
        rejected,
        evaluations,
        limited,
        ..
    } in [own, finer]
    {
        for n in [steps, rejected, evaluations, limited] {
            out.extend(n.to_le_bytes());
        }
    }
    for f in facts {
        put_numbers(&mut out, &[f.low, f.high, f.first, f.last]);
        put_numbers(&mut out, &[f.change, f.change_at]);
        put_numbers(&mut out, &[f.difference, f.difference_at, f.missing_at]);
    }
    put_numbers(&mut out, rows);
    Ok(out)
}

fn encode_arrows(columns: u32, rows: u32, arrows: &Arrows) -> Result<Vec<u8>, Error> {
    let mut out = buffer(24 + 4 * arrows.rates.len())?;
    put_words(&mut out, &[LAYOUT, 0, columns, rows, arrows.undefined]);
    put_words(&mut out, &[(arrows.uses_library as u32) << 2]);
    arrows
        .rates
        .iter()
        .for_each(|v| out.extend(v.to_le_bytes()));
    Ok(out)
}
