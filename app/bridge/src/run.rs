//! Runs of a system, which the page opens and then asks for more of (jobs 21 to 26).
//!
//! A run goes through phases. If there is a condition, its end is looked for first, so that the rows can be
//! spread over the part that is run. Then the run itself writes its rows. At the end a second run with a
//! hundredth of the tolerance and with shorter steps is compared with it row by row: of at most a 5000th of the
//! length, and always shorter than the longest step of the run itself. Only a run that agrees with this one is
//! "Measured". The difference is no bound of the error: both can miss something that is shorter than their steps.
//!
//! The page joins the rows by straight lines. Whether the solution follows them is looked at in every step of both
//! runs and in the middle between two rows. If it does not, the run is a Preview however well its rows
//! agree: an oscillation that is faster than the rows would be drawn as a slow one.

use std::sync::{Arc, Mutex, MutexGuard, PoisonError};

use abscissa::{Expr, Tape};
use cartesian_shapes::Refusal;
use cartesian_shapes::simulation::{Control, Ended, Method, Ode, Simulation};

use crate::formula::uses_library_functions;
use crate::packed_run::open_request;
use crate::system::{Role, System, read_system};
use crate::{ENGINE_VERSION, Error, ErrorKind, View};

/// Most bytes of a saved run.
pub const MOST_SAVED: usize = 3_000_000;
/// Runs that are open at the same time. One more closes the one that was not used for the longest time.
pub const MOST_RUNS: usize = 4;
pub const MOST_ROWS: u32 = 20_000;
/// Memory that a run may take if the request names no limit.
pub const DEFAULT_MEMORY: u64 = 256 << 20;
/// Largest difference of the two runs for which they agree, as a share of the range of a state or quantity.
pub const AGREEMENT: f64 = 0.01;
/// Evaluations of a formula beyond which the finer run is not started unless it is asked for.
pub const MOST_COMPARISON: f64 = 2e9;
/// A solution that grows without bound near a time doubles again and again in ever shorter times. If the time in
/// which it grows by its own size is longer than this share of the run so far, it does not do that.
const SUDDEN: f64 = 1e-6;
/// A run whose largest state is beyond this ended because the numbers do, at 1.8e308: its rates are larger still.
const LAST_NUMBERS: f64 = 1e290;
/// Two times closer than this share of the distance of the rows are the same row. Far from 0 the times of
/// rows are rounded by up to 1e-7 of it.
const SAME_TIME: f64 = 1e-6;
/// The finer run has at least so many steps for one of the run. Steps that are shorter by this factor leave about
/// an eighth of the error, so the difference shows the rest. With nearly the same steps it would show nothing.
const FINER: f64 = 1.5;
/// A state that changes by less than this share of its size does not move, up to rounding.
const STILL: f64 = 1e-9;
/// Largest distance of the solution from the line that joins the rows for which it follows the line, as a share of
/// the ranges and of the length.
pub const FOLLOWED: f64 = 0.01;
/// The engine writes so many times more rows than the run keeps. Between its steps it knows the solution without
/// more work, and a power of 2 leaves the times of the rows as they are.
const BETWEEN: u32 = 2;
/// Rows at which the size of a quantity is looked at, for [`Run::scales`].
const SAMPLES: usize = 200;
/// How far beside a row a quantity is looked at again, as a share of the distance of the rows. In so short a time a
/// motion that the rows follow changes by a small part of the range.
const BESIDE: f64 = 1.0 / 1024.0;

#[derive(Debug, Clone, PartialEq)]
pub struct RunRequest<'a> {
    pub system: &'a str,
    /// Values of the letters. Superfluous ones are ignored.
    pub names: Vec<&'a str>,
    pub values: Vec<f64>,
    /// The start stands in the system. The end may lie before it.
    pub end: f64,
    /// The result has one row more, for the start.
    pub rows: u32,
    pub method: Method,
    pub relative: f64,
    pub absolute: f64,
    /// Longest step, or 0 for the choice of the engine.
    pub longest: f64,
    pub compare: bool,
    /// Compare also if the finer run will take long.
    pub always: bool,
    /// Also the derivatives of all states and quantities.
    pub rates: bool,
    /// In bytes.
    pub memory_limit: u64,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub enum Phase {
    Locating,
    Running,
    Comparing,
    Done,
}

/// What is known about a state or a quantity: the differences over all rows, everything else also between them. NaN
/// where nothing is known.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Facts {
    pub low: f64,
    pub high: f64,
    pub first: f64,
    pub last: f64,
    /// Largest distance from the first value, and when.
    pub change: f64,
    pub change_at: f64,
    /// Largest distance from the finer run, and when.
    pub difference: f64,
    pub difference_at: f64,
    /// The first time without a value.
    pub missing_at: f64,
}

const NOTHING: Facts = Facts {
    low: f64::NAN,
    high: f64::NAN,
    first: f64::NAN,
    last: f64::NAN,
    change: f64::NAN,
    change_at: f64::NAN,
    difference: f64::NAN,
    difference_at: f64::NAN,
    missing_at: f64::NAN,
};

impl Facts {
    /// Takes a value of the run itself into account.
    fn see(&mut self, v: f64, time: f64) {
        // The smaller and the larger of a number and NaN is the number.
        (self.low, self.high) = (self.low.min(v), self.high.max(v));
        let change = (v - self.first).abs();
        if change > self.change {
            (self.change, self.change_at) = (change, time);
        }
        self.miss(v, time);
    }

    fn miss(&mut self, v: f64, time: f64) {
        if !v.is_finite() && self.missing_at.is_nan() {
            self.missing_at = time;
        }
    }
}

/// How far a column leaves the line between its values in two rows. Steps are not kept, and a run that is not
/// compared has nothing else to tell that it is faster than its rows.
#[derive(Debug, Clone, Copy, PartialEq)]
struct Excursion {
    /// Value in the last row, lowest and highest one since then, and the largest way down and up.
    from: f64,
    low: f64,
    high: f64,
    fall: f64,
    rise: f64,
    /// When one of these was last seen to grow.
    time: f64,
    /// Over the whole run.
    most: f64,
    at: f64,
}

/// The largest distance of the solution from the line that joins the rows.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Gap {
    /// As a share of the range of a column or of the length. Infinite if the lowest or highest value of a quantity
    /// is that of a pole beside a row. NaN before the end of the run.
    pub share: f64,
    pub at: f64,
    /// The state or quantity that is so far away, or None if it is the time.
    pub column: Option<usize>,
}

const NO_EXCURSION: Excursion = Excursion {
    from: f64::NAN,
    low: f64::INFINITY,
    high: f64::NEG_INFINITY,
    fall: 0.0,
    rise: 0.0,
    time: f64::NAN,
    most: 0.0,
    at: f64::NAN,
};

impl Excursion {
    fn see(&mut self, v: f64, time: f64) {
        let before = (self.low, self.high, self.fall, self.rise);
        (self.low, self.high) = (self.low.min(v), self.high.max(v));
        (self.fall, self.rise) = (self.fall.max(self.high - v), self.rise.max(v - self.low));
        if before != (self.low, self.high, self.fall, self.rise) {
            self.time = time;
        }
    }

    /// Called at a row. Without a value at one end there is no line. The line goes one way: a column that goes back
    /// by some length is away from it by half of that at least, also if it stays between both values, such as an
    /// oscillation that is at its two ends in both rows.
    fn close(&mut self, now: f64, time: f64) {
        self.see(now, time);
        let before = self.from;
        let beyond = (before.min(now) - self.low).max(self.high - before.max(now));
        let back = if now < before { self.rise } else { self.fall };
        let most = beyond.max(back / 2.0);
        if before.is_finite() && now.is_finite() && most > self.most && most.is_finite() {
            (self.most, self.at) = (most, self.time);
        }
        self.start(now, time);
    }

    /// The next line begins at this value.
    fn start(&mut self, v: f64, time: f64) {
        let (most, at) = (self.most, self.at);
        *self = Excursion {
            from: v,
            most,
            at,
            ..NO_EXCURSION
        };
        self.see(v, time);
    }
}

/// A function of the time and the states.
#[derive(Debug, Clone)]
struct Function {
    tape: Tape,
    /// Which of them it reads.
    reads: Vec<usize>,
}

impl Function {
    fn new(expr: &Expr, system: &System) -> Result<Self, Error> {
        let tape = compile(expr, system)?;
        let states = system.states.len();
        let mut reads: Vec<usize> = (tape.instrs.iter())
            .filter(|i| i.op == 0 && i.imm_idx as usize <= states)
            .map(|i| i.imm_idx as usize)
            .collect();
        reads.sort_unstable();
        Ok(Function { tape, reads })
    }

    /// Its derivative along the run, where `rates` are those of the states.
    fn rate(&self, inputs: &[f64], rates: &[f64]) -> f64 {
        let part = |i: &usize| {
            let slope = self.tape.eval_dual(inputs, *i).der;
            if *i == 0 {
                slope
            } else {
                slope * rates[*i - 1]
            }
        };
        self.reads.iter().map(part).sum()
    }
}

fn compile(expr: &Expr, system: &System) -> Result<Tape, Error> {
    use abscissa::tape::TapeError;
    Tape::try_compile(expr, &system.inputs()).map_err(|e| match e {
        TapeError::UnboundVariable(name) => {
            let message = format!("The parameter {name} has no value.");
            Error::new(ErrorKind::Parameter, message)
        }
        TapeError::TooManyRegisters { .. } => Error::new(
            ErrorKind::TooLarge,
            "The system has too many different terms.",
        ),
    })
}

/// Everything that defines a run.
#[derive(Debug, Clone)]
struct Plan {
    rates: Vec<Tape>,
    conditions: Vec<Tape>,
    quantities: Vec<Function>,
    start: Vec<f64>,
    parameters: Vec<f64>,
    from: f64,
    end: f64,
    rows: u32,
    /// Without an interval.
    control: Control,
    compare: bool,
    always: bool,
    with_rates: bool,
}

impl Plan {
    /// Inputs of the tapes at a time.
    fn inputs(&self, row: &[f64]) -> Vec<f64> {
        [row, &self.parameters].concat()
    }

    fn rates_at(&self, inputs: &[f64]) -> Vec<f64> {
        self.rates.iter().map(|t| t.eval_scalar(inputs)).collect()
    }

    fn simulation(&self, control: Control, to: f64) -> Result<Simulation, Error> {
        let system = Ode {
            rates: &self.rates,
            start: &self.start,
            parameters: &self.parameters,
            conditions: &self.conditions,
            from: self.from,
            to,
        };
        Simulation::ode(&system, &control).map_err(refusal)
    }

    /// Distance of the rows of a run that ends here. A run that a condition ends at once has fewer rows than
    /// were asked for, because their times must be different numbers.
    fn interval(&self, to: f64) -> f64 {
        let least = f64::EPSILON / SAME_TIME * self.from.abs().max(to.abs());
        ((to - self.from).abs() / f64::from(self.rows)).max(least)
    }

    /// A step that is still far longer than the distance of two numbers at this time.
    fn shortest(&self, to: f64) -> f64 {
        64.0 * f64::EPSILON * self.from.abs().max(to.abs())
    }

    /// The control of the run for the comparison with one that has come this far.
    fn finer(&self, reached: f64) -> Control {
        let most = ((reached - self.from).abs() / 5000.0).max(self.shortest(reached));
        Control {
            relative: (self.control.relative / 100.0).max(1e-13),
            absolute: (self.control.absolute / 100.0).max(f64::MIN_POSITIVE),
            longest: match self.control.longest {
                0.0 => most,
                // Where this limit and not the tolerance sets the steps, both runs had the same ones.
                given => (given / growth(self.control.method)).min(most),
            },
            ..self.control
        }
    }

    /// Numbers of a row: the time, states and quantities, and perhaps the rates of these.
    fn width(&self) -> usize {
        1 + self.columns() * if self.with_rates { 2 } else { 1 }
    }

    fn columns(&self) -> usize {
        self.rates.len() + self.quantities.len()
    }
}

fn refusal(r: Refusal) -> Error {
    match r {
        Refusal::OutOfMemory => Error {
            advice: "Take fewer rows, or close other programs.".into(),
            ..Error::new(ErrorKind::Memory, "The device has not enough free memory.")
        },
        Refusal::Invalid(reason) | Refusal::Internal(reason) => {
            Error::new(ErrorKind::Internal, reason)
        }
        other => Error::new(ErrorKind::Internal, format!("{other:?}")),
    }
}

/// Counts of a simulation, and what the page shows of it.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Counts {
    pub steps: u64,
    pub rejected: u64,
    pub evaluations: u64,
    pub limited: u64,
    pub warnings: u32,
    pub time: f64,
    /// Size of the last step.
    pub step: f64,
}

#[derive(Debug)]
pub struct Run {
    /// The request as it came, for saving.
    packed: Vec<u8>,
    plan: Plan,
    uses_library: bool,
    pub(crate) bytes: f64,
    pub(crate) finer_bytes: f64,
    pub(crate) evaluations_per_step: f64,

    phase: Phase,
    /// Of the present phase. None for a run that ends where it starts.
    main: Option<Simulation>,
    finer: Option<Simulation>,
    /// How the simulation of this phase has ended; its last rows may still wait.
    stopped: Ended,
    /// Rows of the engine, time and states, that were not taken yet.
    waiting: Vec<f64>,
    taken: usize,
    /// Where the last step has ended, if that was not looked at yet. It lies behind the rows that wait.
    step: Option<Vec<f64>>,

    /// How the run itself has ended.
    ended: Ended,
    pub(crate) interval: f64,
    /// Where the run is expected to end.
    target: f64,
    table: Vec<f64>,
    facts: Vec<Facts>,
    /// Of every state and quantity, in the run and in the finer one.
    excursions: Vec<Excursion>,
    finer_excursions: Vec<Excursion>,
    gap: Gap,
    /// All quantities have a value in all rows, and between them wherever that was looked at.
    finite: bool,
    /// The last row is not at from + k intervals.
    pub(crate) off_raster: bool,
    /// Where the engine stops at the latest: the end, or the row at which a condition no longer held.
    to: f64,
    /// A condition does not hold in some row although the engine saw no crossing. The run ends at the row before.
    lost: bool,
    /// The first row in which a condition does not hold, until it is known whether the engine ends the run there.
    failing: f64,

    pub(crate) finer_ended: Ended,
    /// The finer run was not started because it would take too long.
    left_out: bool,
    /// See [`MOST_COMPARISON`]; smaller in tests.
    most_comparison: f64,
    /// What a difference of each state and quantity is compared with.
    scales: Vec<f64>,
    /// Rows that were compared, and whether no time was different so far.
    compared: usize,
    comparable: bool,
    disagreed: bool,
    agrees_until: f64,
    largest_share: f64,
}

/// How many evaluations the finer run needs for one of the main run. With an error of a step of order
/// h^5, or h^4 for the estimate of the implicit method, steps for a hundredth of it are shorter by this factor.
fn growth(method: Method) -> f64 {
    match method {
        Method::Explicit => 100f64.powf(0.2),
        Method::Implicit => 100f64.powf(0.25),
    }
}

fn check_times(from: f64, end: f64) -> Result<(), Error> {
    let refuse = |message: &str| Err(Error::new(ErrorKind::View, message));
    let length = (end - from).abs();
    if !from.is_finite() || !end.is_finite() || !length.is_finite() {
        return refuse("The end of the run must be a number.");
    }
    if length == 0.0 {
        return refuse("The run ends where it starts.");
    }
    if length / f64::from(MOST_ROWS) < f64::MIN_POSITIVE {
        return refuse("The run is too short for the numbers of a computer.");
    }
    if 16.0 * f64::EPSILON * from.abs().max(end.abs()) > 1e-10 * length {
        return refuse("The run is too short for a time so far from 0.");
    }
    Ok(())
}

fn check_control(request: &RunRequest) -> Result<(), Error> {
    let refuse = |message: String| Err(Error::new(ErrorKind::Depth, message));
    if !(2..=MOST_ROWS).contains(&request.rows) {
        return refuse(format!("A run has 2 to {MOST_ROWS} rows."));
    }
    if !(1e-11..=1e-2).contains(&request.relative) {
        return refuse("The tolerance must lie between 1e-11 and 0.01.".into());
    }
    if !(request.absolute > 0.0 && request.absolute.is_finite()) {
        return refuse("The absolute tolerance must be a positive number.".into());
    }
    if !(request.longest >= 0.0 && request.longest.is_finite()) {
        return refuse("The longest step must be a positive number.".into());
    }
    Ok(())
}

impl Run {
    /// Checks the request and prepares the run. Nothing is computed yet. `packed` is the request for
    /// [`Run::save`].
    pub fn open(request: &RunRequest, packed: &[u8]) -> Result<Run, Error> {
        let system = read_system(request.system)?;
        check_times(system.from, request.end)?;
        check_control(request)?;
        let parameters = system.values(&request.names, &request.values, true)?;
        let start = start_values(&system, &parameters)?;
        let tapes = |exprs: &mut dyn Iterator<Item = &Expr>| {
            exprs
                .map(|e| compile(e, &system))
                .collect::<Result<Vec<_>, _>>()
        };
        let quantities = system
            .quantities
            .iter()
            .map(|q| Function::new(&q.value, &system));
        let plan = Plan {
            rates: tapes(&mut system.states.iter().map(|s| &s.rate))?,
            conditions: tapes(&mut system.conditions.iter())?,
            quantities: quantities.collect::<Result<_, _>>()?,
            start,
            parameters,
            from: system.from,
            end: request.end,
            rows: request.rows,
            control: Control {
                method: request.method,
                relative: request.relative,
                absolute: request.absolute,
                longest: request.longest,
                interval: 0.0,
            },
            compare: request.compare || request.always,
            always: request.always,
            with_rates: request.rates,
        };

        let interval = plan.interval(plan.end);
        let estimate = |control: Control| {
            let control = Control {
                interval,
                ..control
            };
            let simulation = plan.simulation(control, plan.end)?;
            simulation.estimate().map_err(refusal)
        };
        let (main, finer) = (estimate(plan.control)?, estimate(plan.finer(plan.end))?);
        let table = 8.0 * (f64::from(plan.rows) + 2.0) * plan.width() as f64;
        let bytes = main.memory_bytes + main.output_bytes + table;
        let finer_bytes = match plan.compare {
            true => finer.memory_bytes + finer.output_bytes,
            false => 0.0,
        };
        let needed = ((bytes + finer_bytes) / 1048576.0).ceil();
        if bytes + finer_bytes > request.memory_limit as f64 {
            let allowed = request.memory_limit >> 20;
            let message =
                format!("This run needs {needed} MB of memory; {allowed} MB are allowed.");
            return Err(Error {
                megabytes: Some(needed as u32),
                advice: "Take fewer rows, or allow more memory.".into(),
                ..Error::new(ErrorKind::Memory, message)
            });
        }

        let uses_library = (system.states.iter().map(|s| &s.rate))
            .chain(system.states.iter().filter_map(|s| s.start.as_ref()))
            .chain(system.quantities.iter().map(|q| &q.value))
            .chain(&system.conditions)
            .any(uses_library_functions);
        let at_once = ends_at_once(&system, &plan)?;
        let mut run = Run {
            packed: packed.to_vec(),
            uses_library,
            bytes,
            finer_bytes,
            evaluations_per_step: main.evaluations_per_step,
            phase: Phase::Locating,
            main: None,
            finer: None,
            stopped: Ended::Not,
            waiting: Vec::new(),
            taken: 0,
            step: None,
            ended: Ended::Not,
            interval: f64::NAN,
            target: plan.end,
            table: Vec::new(),
            facts: vec![NOTHING; plan.columns()],
            excursions: vec![NO_EXCURSION; plan.columns()],
            finer_excursions: vec![NO_EXCURSION; plan.columns()],
            gap: Gap {
                share: f64::NAN,
                at: f64::NAN,
                column: None,
            },
            finite: true,
            off_raster: false,
            to: plan.end,
            lost: false,
            failing: f64::NAN,
            finer_ended: Ended::Not,
            left_out: false,
            most_comparison: MOST_COMPARISON,
            scales: Vec::new(),
            compared: 0,
            comparable: true,
            disagreed: false,
            agrees_until: f64::NAN,
            largest_share: f64::NAN,
            plan,
        };
        if at_once {
            run.store_start()?;
            (run.ended, run.target, run.phase) = (Ended::Event, run.plan.from, Phase::Done);
        } else if run.plan.conditions.is_empty() {
            run.begin(interval)?;
        } else {
            // The rows are not kept; the conditions are looked at in them. They do not change the steps.
            let control = Control {
                interval,
                ..run.plan.control
            };
            run.main = Some(run.plan.simulation(control, run.to)?);
        }
        Ok(run)
    }

    /// Starts the run that writes rows.
    fn begin(&mut self, interval: f64) -> Result<(), Error> {
        let control = Control {
            interval: interval / f64::from(BETWEEN),
            ..self.plan.control
        };
        self.main = Some(self.plan.simulation(control, self.to)?);
        (self.interval, self.phase, self.stopped) = (interval, Phase::Running, Ended::Not);
        (self.failing, self.taken, self.step) = (f64::NAN, 0, None);
        self.waiting.clear();
        Ok(())
    }

    /// Works for about so many evaluations of a formula, at least for one step. True if nothing is left to
    /// do. The numbers do not depend on how the work is divided.
    pub fn work(&mut self, evaluations: u64) -> Result<bool, Error> {
        let mut left = evaluations.max(1);
        let size = self.plan.rates.len() as u64;
        while self.phase != Phase::Done && left > 0 {
            if self.take_waiting()? {
                left = left.saturating_sub(self.plan.width() as u64);
                continue;
            }
            if self.stopped != Ended::Not {
                self.next_phase()?;
                continue;
            }
            let per_step = self.evaluations_per_step.max(1.0) as u64 * size;
            let simulation = match self.phase {
                Phase::Comparing => self.finer.as_mut(),
                _ => self.main.as_mut(),
            };
            // Every step is looked at, apart from the search for the end, which shows nothing.
            let steps = match self.phase {
                Phase::Locating => left / per_step,
                _ => 1,
            };
            let simulation = simulation.ok_or_else(|| internal("There is no simulation."))?;
            let before = simulation.progress().evaluations;
            self.stopped = simulation.run(steps, &mut self.waiting).map_err(refusal)?;
            let progress = simulation.progress();
            let done = progress.evaluations - before;
            // Also after a long step, which has rows of the engine in it: those stand at the same places in every row.
            if self.phase != Phase::Locating {
                let state = simulation.state().map_err(refusal)?;
                self.step = Some([&[progress.t], &state[..]].concat());
            }
            left = left.saturating_sub(done.max(1) * size);
        }
        Ok(self.phase == Phase::Done)
    }

    /// Whether the run keeps the row of this time. The engine writes others between them.
    fn is_row(&self, time: f64) -> bool {
        let place = (time - self.plan.from).abs() / (self.interval / f64::from(BETWEEN));
        self.phase == Phase::Locating || (place.round() as u64).is_multiple_of(BETWEEN.into())
    }

    /// Takes the next row that waits, or the end of a step. False if there is none.
    fn take_waiting(&mut self) -> Result<bool, Error> {
        let width = self.plan.rates.len() + 1;
        let start = self.taken * width;
        if start >= self.waiting.len() {
            self.waiting.clear();
            self.taken = 0;
            let Some(step) = self.step.take() else {
                return Ok(false);
            };
            self.look_between(&step);
            return Ok(true);
        }
        let row = self.waiting[start..start + width].to_vec();
        self.taken += 1;
        if !self.is_row(row[0]) {
            self.look_between(&row);
            return Ok(true);
        }
        match self.phase {
            Phase::Comparing => self.compare(&row),
            _ if self.lost => {}
            // The run has gone on behind it.
            _ if !self.failing.is_nan() => self.lose()?,
            _ if !self.holds(&row) => self.failing = row[0],
            Phase::Locating => {}
            _ => self.store(&row)?,
        }
        Ok(true)
    }

    /// Looks at the solution between two rows. What lies behind a condition that does not hold is not drawn.
    fn look_between(&mut self, row: &[f64]) {
        if self.lost || !self.failing.is_nan() {
            return;
        }
        let whole = self.with_quantities(row);
        self.finite &= whole.iter().all(|v| v.is_finite());
        if self.phase == Phase::Comparing {
            return self.follow(&whole);
        }
        let columns = self.facts.iter_mut().zip(&mut self.excursions);
        for ((facts, excursion), v) in columns.zip(&whole[1..]) {
            facts.see(*v, row[0]);
            excursion.see(*v, row[0]);
        }
    }

    /// Distance of a place of the finer run from the line between the rows of the run on both sides of it. The time
    /// counts as a share of the length and every column as a share of its scale, so the distance is not smaller in
    /// any picture of two of them.
    fn follow(&mut self, place: &[f64]) {
        let width = self.plan.width();
        let count = self.table.len() / width;
        // Where both runs disagree nothing can be said about the line.
        if self.disagreed || count < 2 || self.compared == 0 {
            return;
        }
        let right = self.compared.min(count - 1);
        let row = |i: usize| &self.table[i * width..][..place.len()];
        let (a, b) = (row(right - 1), row(right));
        let length = (self.last_time() - self.plan.from).abs();
        let scale = |i: usize| if i == 0 { length } else { self.scales[i - 1] };
        let parts: Vec<(usize, (f64, f64))> = (0..place.len())
            .map(|i| (i, ((b[i] - a[i]) / scale(i), (place[i] - a[i]) / scale(i))))
            .filter(|(_, (along, off))| along.is_finite() && off.is_finite())
            .collect();
        let sum = |f: &dyn Fn(&(f64, f64)) -> f64| parts.iter().map(|(_, p)| f(p)).sum::<f64>();
        let share =
            (sum(&|(along, off)| along * off) / sum(&|(along, _)| along * along)).clamp(0.0, 1.0);
        for (i, (along, off)) in parts {
            self.widen((off - share * along).abs(), place[0], i.checked_sub(1));
        }
        for (excursion, v) in self.finer_excursions.iter_mut().zip(&place[1..]) {
            excursion.see(*v, place[0]);
        }
        for (facts, v) in self.facts.iter_mut().zip(&place[1..]) {
            facts.miss(*v, place[0]);
        }
    }

    fn widen(&mut self, share: f64, at: f64, column: Option<usize>) {
        if share > self.gap.share {
            self.gap = Gap { share, at, column };
        }
    }

    /// A row of the engine with the values of the quantities.
    fn with_quantities(&self, row: &[f64]) -> Vec<f64> {
        let (inputs, mut whole) = (self.plan.inputs(row), row.to_vec());
        let quantities = self.plan.quantities.iter();
        whole.extend(quantities.map(|q| q.tape.eval_scalar(&inputs)));
        whole
    }

    /// Whether all conditions hold in this row. The engine ends a run where a condition falls through 0, but it
    /// goes on over a pole, over the border of the domain, and over a gap between two of its samples.
    fn holds(&self, row: &[f64]) -> bool {
        // At the start they were looked at before.
        if self.plan.conditions.is_empty() || row[0] == self.plan.from {
            return true;
        }
        let inputs = self.plan.inputs(row);
        (self.plan.conditions.iter()).all(|c| c.eval_scalar(&inputs) >= 0.0)
    }

    /// Called when a condition does not hold in the row at `failing` and the engine did not end the run there.
    fn lose(&mut self) -> Result<(), Error> {
        if self.phase != Phase::Locating {
            self.lost = true;
            return Ok(());
        }
        // The rows are spread over the part up to there.
        (self.to, self.target) = (self.failing, self.failing);
        self.begin(self.plan.interval(self.to))
    }

    fn store_start(&mut self) -> Result<(), Error> {
        let row = [&[self.plan.from], &self.plan.start[..]].concat();
        self.store(&row)
    }

    /// Adds a row: time and states come from the engine, everything else is computed here.
    fn store(&mut self, row: &[f64]) -> Result<(), Error> {
        let plan = &self.plan;
        let (width, first) = (plan.width(), self.table.is_empty());
        if self.table.len() / width >= plan.rows as usize + 2 {
            return Err(internal("The run has more rows than it was asked for."));
        }
        let mut whole = self.with_quantities(row);
        for (i, (facts, v)) in self.facts.iter_mut().zip(&whole[1..]).enumerate() {
            if first {
                let change = if v.is_finite() { 0.0 } else { f64::NAN };
                (facts.first, facts.change, facts.change_at) = (*v, change, row[0]);
                self.excursions[i].start(*v, row[0]);
            } else {
                self.excursions[i].close(*v, row[0]);
            }
            facts.last = *v;
            facts.see(*v, row[0]);
        }
        self.finite &= whole.iter().all(|v| v.is_finite());
        if plan.with_rates {
            let inputs = plan.inputs(row);
            let rates = plan.rates_at(&inputs);
            whole.extend(&rates);
            whole.extend(plan.quantities.iter().map(|q| q.rate(&inputs, &rates)));
        }
        self.table
            .try_reserve(width)
            .map_err(|_| refusal(Refusal::OutOfMemory))?;
        self.table.append(&mut whole);
        Ok(())
    }

    /// Compares a row of the finer run with the one of the same time.
    fn compare(&mut self, row: &[f64]) {
        let count = self.table.len() / self.plan.width();
        if self.compared == count {
            return;
        }
        let time = self.table[self.compared * self.plan.width()];
        if (time - row[0]).abs() <= SAME_TIME * self.interval {
            self.compare_with(self.compared, row);
            self.compared += 1;
        } else if !(self.off_raster && self.compared + 1 == count) {
            // Only the end of a run that a condition ends lies between two rows.
            self.comparable = false;
        }
    }

    /// Compares a row of the finer run with the row of this number.
    fn compare_with(&mut self, number: usize, row: &[f64]) {
        let width = self.plan.width();
        let own = &self.table[number * width..(number + 1) * width];
        let inputs = self.plan.inputs(row);
        let quantities = (self.plan.quantities.iter()).map(|q| q.tape.eval_scalar(&inputs));
        let values: Vec<f64> = row[1..].iter().copied().chain(quantities).collect();
        let mut largest: f64 = 0.0;
        for (i, (v, facts)) in values.iter().zip(&mut self.facts).enumerate() {
            let own = own[1 + i];
            if !v.is_finite() && !own.is_finite() {
                continue;
            }
            facts.miss(*v, row[0]);
            // A value in one of the runs only is no agreement, and no difference either.
            if !v.is_finite() || !own.is_finite() {
                largest = f64::INFINITY;
                continue;
            }
            let difference = (v - own).abs();
            if difference > facts.difference {
                (facts.difference, facts.difference_at) = (difference, row[0]);
            }
            let share = difference / self.scales[i];
            largest = largest.max(if share.is_nan() { f64::INFINITY } else { share });
        }
        self.largest_share = self.largest_share.max(largest);
        self.disagreed |= largest > AGREEMENT;
        if self.disagreed {
            return;
        }
        self.agrees_until = self.table[number * width];
        for (i, v) in values.iter().enumerate() {
            let excursion = &mut self.finer_excursions[i];
            match number {
                0 => excursion.start(*v, row[0]),
                _ => excursion.close(*v, row[0]),
            }
            let (most, at) = (excursion.most / self.scales[i], excursion.at);
            self.widen(most, at, Some(i));
        }
    }

    /// Called when the simulation of a phase has ended and all of its rows were taken.
    fn next_phase(&mut self) -> Result<(), Error> {
        let how = std::mem::replace(&mut self.stopped, Ended::Not);
        let main = self
            .main
            .as_ref()
            .ok_or_else(|| internal("There is no simulation."))?;
        if !self.failing.is_nan() && self.phase <= Phase::Running {
            let interval = match self.phase {
                Phase::Locating => self.plan.interval(self.plan.end),
                _ => self.interval,
            };
            // Where a condition ends the run its value is 0 up to rounding.
            let is_end =
                how == Ended::Event && (main.time() - self.failing).abs() <= SAME_TIME * interval;
            if !is_end && self.phase == Phase::Locating {
                return self.lose();
            }
            self.lost |= !is_end;
            self.failing = f64::NAN;
        }
        match self.phase {
            Phase::Locating => {
                let end = main.time();
                if how == Ended::Event && end != self.plan.from {
                    self.target = end;
                }
                self.begin(self.plan.interval(self.target))
            }
            Phase::Running => {
                let (time, state) = (main.time(), main.state().map_err(refusal)?);
                self.ended = match how {
                    Ended::BlowUp => self.growth_of(time, &state),
                    _ => how,
                };
                self.lost |= how == Ended::Finished && self.to != self.plan.end;
                if self.lost {
                    (self.ended, self.phase) = (Ended::Event, Phase::Done);
                    self.measure_line();
                    return Ok(());
                }
                // The engine writes no row if it fails at the start.
                if self.table.is_empty() {
                    self.store_start()?;
                }
                if (time - self.last_time()).abs() > SAME_TIME * self.interval {
                    self.store(&[&[time], &state[..]].concat())?;
                }
                self.after_running()
            }
            _ => {
                self.finer_ended = how;
                self.phase = Phase::Done;
                // A condition mostly ends both runs between two rows, and not at the same time.
                let finer =
                    (self.finer.as_ref()).ok_or_else(|| internal("There is no simulation."))?;
                if how == self.ended {
                    let end = [&[finer.time()], &finer.state().map_err(refusal)?[..]].concat();
                    self.compare_with(self.table.len() / self.plan.width() - 1, &end);
                }
                Ok(())
            }
        }
    }

    /// What to say where the engine can go no further and some state is large. It says "grows without bound" for
    /// all of these.
    fn growth_of(&self, time: f64, state: &[f64]) -> Ended {
        let rates = self
            .plan
            .rates_at(&self.plan.inputs(&[&[time], state].concat()));
        let Some(i) = largest(state) else {
            return Ended::StepTooSmall;
        };
        let doubling = state[i].abs() / rates[i].abs();
        if doubling <= SUDDEN * (time - self.plan.from).abs() {
            Ended::BlowUp
        } else if state[i].abs() > LAST_NUMBERS {
            Ended::Overflow
        } else {
            Ended::StepTooSmall
        }
    }

    /// Starts the comparison, if there is one.
    fn after_running(&mut self) -> Result<(), Error> {
        let place = (self.last_time() - self.plan.from).abs() / self.interval;
        self.off_raster = (place - place.round()).abs() > SAME_TIME;
        self.phase = Phase::Done;
        self.measure_line();
        if !self.plan.compare || !matches!(self.ended, Ended::Finished | Ended::Event) {
            return Ok(());
        }
        let size = self.plan.rates.len() as f64;
        let used = self.main.as_ref().map_or(0, |m| m.progress().evaluations) as f64;
        let least = 5000.0 * self.evaluations_per_step;
        let expected = size * least.max(used * growth(self.plan.control.method));
        if expected > self.most_comparison && !self.plan.always {
            self.left_out = true;
            return Ok(());
        }
        let reached = self.last_time();
        let control = Control {
            interval: self.interval / f64::from(BETWEEN),
            ..self.plan.finer(reached)
        };
        // A run that ends much later does not agree, and its steps are made for the part that is run.
        let length = reached - self.plan.from;
        let more = (2.0 * AGREEMENT * length.abs()).max(self.plan.shortest(reached));
        let beyond = reached + more.copysign(length);
        let is_before = (beyond - self.to) * (self.to - self.plan.from) < 0.0;
        let to = match self.ended {
            Ended::Event if is_before => beyond,
            _ => self.to,
        };
        self.finer = Some(self.plan.simulation(control, to)?);
        for facts in &mut self.facts {
            (facts.difference, facts.difference_at) = (0.0, self.plan.from);
        }
        (self.largest_share, self.agrees_until) = (0.0, self.plan.from);
        self.phase = Phase::Comparing;
        Ok(())
    }

    /// What the run itself knows about the line that joins its rows, as soon as all ranges are known.
    fn measure_line(&mut self) {
        self.scales = self.scales();
        self.gap = Gap {
            share: 0.0,
            at: self.plan.from,
            column: None,
        };
        for i in 0..self.scales.len() {
            let Excursion { most, at, .. } = self.excursions[i];
            self.widen(most / self.scales[i], at, Some(i));
        }
        for i in self.plan.rates.len()..self.scales.len() {
            if let Some(time) = self.pole(i) {
                self.widen(f64::INFINITY, time, Some(i));
            }
        }
    }

    /// The time of the row with the lowest or highest value of a quantity, if that is the value beside a pole. So
    /// large a range hides everything else. Very close to the row, on the line on which the states move there, the
    /// quantity falls back on both sides or goes on growing.
    fn pole(&self, column: usize) -> Option<f64> {
        let (states, width) = (self.plan.rates.len(), self.plan.width());
        let quantity = &self.plan.quantities[column - states];
        let limit = AGREEMENT * self.scales[column];
        [1.0, -1.0].into_iter().find_map(|sign| {
            let value = |row: &[f64]| sign * row[1 + column];
            let rows = self.table.chunks_exact(width);
            let (number, row) = (rows.enumerate())
                .filter(|(_, row)| value(row).is_finite())
                .max_by(|a, b| value(a.1).total_cmp(&value(b.1)))?;
            // A larger value between the rows is away from the line, and the row is not the end of the range.
            let seen = (sign * self.facts[column].high).max(sign * self.facts[column].low);
            if seen > value(row) + 2.0 * limit {
                return None;
            }
            let inputs = self.plan.inputs(&row[..=states]);
            let rates = self.plan.rates_at(&inputs);
            let beside = |side: f64| {
                let by = side * BESIDE * self.interval;
                let mut inputs = inputs.clone();
                inputs[0] += by;
                let moved = inputs[1..].iter_mut().zip(&rates);
                moved.for_each(|(state, rate)| *state += by * rate);
                sign * quantity.tape.eval_scalar(&inputs) - value(row)
            };
            let (before, after) = (beside(-1.0), beside(1.0));
            let is_inside = number > 0 && number + 1 < self.table.len() / width;
            let falls = before < -limit && after < -limit;
            let grows = is_inside && (before > limit || after > limit);
            (falls || grows).then_some(row[0])
        })
    }

    /// For a state its range. For a quantity also the change that it makes at least if the states change by their
    /// range: a conserved energy has no range apart from its error.
    fn scales(&self) -> Vec<f64> {
        let (states, width) = (self.plan.rates.len(), self.plan.width());
        let (of_states, of_quantities) = self.facts.split_at(states);
        let mut scales: Vec<f64> = of_states.iter().map(scale_of).collect();
        let step = (self.table.len() / width).div_ceil(SAMPLES).max(1);
        for (facts, quantity) in of_quantities.iter().zip(&self.plan.quantities) {
            let mut least = f64::INFINITY;
            for row in self.table.chunks_exact(width).step_by(step) {
                let inputs = self.plan.inputs(&row[..=states]);
                let change = |i: &usize| match *i {
                    0 => 0.0,
                    i => (quantity.tape.eval_dual(&inputs, i).der * scales[i - 1]).abs(),
                };
                least = least.min(quantity.reads.iter().map(change).sum());
            }
            let range = facts.high - facts.low;
            scales.push(if least.is_finite() {
                range.max(least)
            } else {
                range
            });
        }
        // Zero throughout has no size. What lies below the absolute tolerance is not controlled anyway.
        let least = (self.plan.control.absolute / AGREEMENT).min(f64::MAX);
        for scale in scales.iter_mut().filter(|s| **s == 0.0) {
            *scale = least;
        }
        scales
    }

    /// The word for the kind of evidence: two runs agree, or nothing is known about the error.
    pub fn is_measured(&self) -> bool {
        let (Some(main), Some(finer)) = (&self.main, &self.finer) else {
            return false;
        };
        let length = (main.time() - self.plan.from).abs();
        self.phase == Phase::Done
            && matches!(self.ended, Ended::Finished | Ended::Event)
            && self.finer_ended == self.ended
            && main.warnings() == 0
            && finer.warnings() == 0
            && finer.progress().steps as f64 >= FINER * main.progress().steps as f64
            && self.finite
            && self.comparable
            && !self.disagreed
            && self.is_followed()
            && (main.time() - finer.time()).abs() <= AGREEMENT * length
    }

    /// Whether the solution follows the line that joins the rows, as far as anybody has looked. Both runs may differ
    /// by [`Run::largest_share`] at the rows, and that is no fault of the line.
    pub fn is_followed(&self) -> bool {
        let differs = self.largest_share.max(0.0).min(AGREEMENT);
        self.gap.share.is_nan() || self.gap.share <= FOLLOWED + differs
    }

    pub fn gap(&self) -> Gap {
        self.gap
    }

    pub fn phase(&self) -> Phase {
        self.phase
    }

    pub fn ended(&self) -> Ended {
        self.ended
    }

    /// What is known about every state and every quantity.
    pub fn facts(&self) -> &[Facts] {
        &self.facts
    }

    /// Up to this time no state and no quantity of the two runs differs by more than [`AGREEMENT`] of its scale. NaN
    /// before the comparison.
    pub fn agrees_until(&self) -> f64 {
        self.agrees_until
    }

    /// Largest difference of the two runs as a share of its scale. NaN before the comparison.
    pub fn largest_share(&self) -> f64 {
        self.largest_share
    }

    pub fn uses_library_functions(&self) -> bool {
        self.uses_library
    }

    /// The finer run was left out because it would take too long.
    pub fn is_left_out(&self) -> bool {
        self.left_out
    }

    /// Time, states and quantities, and perhaps their rates, one row after the other.
    pub fn rows(&self) -> &[f64] {
        &self.table
    }

    pub fn width(&self) -> usize {
        self.plan.width()
    }

    /// Leading columns after the time: states, then quantities.
    pub(crate) fn columns(&self) -> usize {
        self.plan.columns()
    }

    pub(crate) fn states(&self) -> usize {
        self.plan.rates.len()
    }

    pub(crate) fn method(&self) -> Method {
        self.plan.control.method
    }

    pub(crate) fn has_rates(&self) -> bool {
        self.plan.with_rates
    }

    pub(crate) fn from(&self) -> f64 {
        self.plan.from
    }

    pub(crate) fn end(&self) -> f64 {
        self.plan.end
    }

    fn last_time(&self) -> f64 {
        let last = self.table.chunks_exact(self.width()).next_back();
        last.map_or(self.plan.from, |row| row[0])
    }

    pub fn counts(&self) -> Counts {
        let mut counts = self.counts_of(self.main.as_ref(), self.plan.from);
        if self.lost {
            counts.time = self.last_time();
        }
        counts
    }

    /// The same of the finer run; its time is NaN if there is none.
    pub fn finer_counts(&self) -> Counts {
        self.counts_of(self.finer.as_ref(), f64::NAN)
    }

    fn counts_of(&self, simulation: Option<&Simulation>, time: f64) -> Counts {
        match simulation.map(|s| (s.progress(), s.warnings())) {
            None => Counts {
                steps: 0,
                rejected: 0,
                evaluations: 0,
                limited: 0,
                warnings: 0,
                time,
                step: f64::NAN,
            },
            Some((p, warnings)) => Counts {
                steps: p.steps,
                rejected: p.rejected,
                evaluations: p.evaluations,
                limited: p.limited_steps,
                warnings,
                time: p.t,
                step: if p.steps > 0 { p.step } else { f64::NAN },
            },
        }
    }

    /// Between 0 and 1.
    pub fn share(&self) -> f64 {
        let reached = |time: f64| {
            let share = (time - self.plan.from) / (self.target - self.plan.from);
            share.clamp(0.0, 1.0)
        };
        let first = if self.plan.compare { 0.3 } else { 1.0 };
        match self.phase {
            Phase::Locating => 0.0,
            Phase::Running => first * reached(self.counts().time),
            Phase::Comparing => first + (1.0 - first) * reached(self.finer_counts().time),
            Phase::Done => 1.0,
        }
    }

    /// The state at which the run failed: the largest one if it grows without bound, the first one whose
    /// right side has no value.
    pub fn failed(&self) -> Option<usize> {
        let state = self.main.as_ref()?.state().ok()?;
        match self.ended {
            Ended::BlowUp | Ended::Overflow => largest(&state),
            Ended::Undefined => {
                let time = self.main.as_ref()?.time();
                let inputs = self.plan.inputs(&[&[time], &state[..]].concat());
                let rates = self.plan.rates_at(&inputs);
                rates.iter().position(|r| !r.is_finite())
            }
            _ => None,
        }
    }

    /// Everything that is needed to go on with the run later. A comparison is not part of it: it starts again
    /// after [`Run::restore`], so that the word "Measured" never comes from a file.
    pub fn save(&mut self) -> Result<Vec<u8>, Error> {
        while self.phase <= Phase::Running && self.take_waiting()? {}
        let mut out = Vec::new();
        out.extend(MAGIC);
        let mut put = |bytes: &[u8]| {
            out.extend((bytes.len() as u32).to_le_bytes());
            out.extend(bytes);
        };
        put(version().as_bytes());
        put(&self.packed);
        // A search for the end begins again, and so does a run that ended at its start or at a lost condition.
        let lost = self.lost || !self.failing.is_nan() || self.to != self.plan.end;
        let begun = self.phase > Phase::Locating && !lost;
        if let Some(main) = self.main.as_ref().filter(|_| begun) {
            let width = self.plan.rates.len() + 1;
            let rows = self
                .table
                .chunks_exact(self.width())
                .flat_map(|r| &r[..width]);
            put(&rows.flat_map(|v| v.to_le_bytes()).collect::<Vec<u8>>());
            put(&main.save().map_err(refusal)?);
            let ended = match self.phase {
                Phase::Running => self.stopped,
                _ => self.ended,
            };
            let taken = (self.phase > Phase::Running) as u8;
            let seen = self.facts.iter().zip(&self.excursions).flat_map(|(f, e)| {
                let facts = [f.low, f.high, f.change, f.change_at, f.missing_at];
                let between = [e.from, e.low, e.high, e.fall, e.rise, e.time, e.most, e.at];
                facts.into_iter().chain(between)
            });
            put(&seen.flat_map(f64::to_le_bytes).collect::<Vec<u8>>());
            put(&[ended as u8, taken]);
            put(&[self.interval.to_le_bytes(), self.target.to_le_bytes()].concat());
        }
        out.extend(checksum(&out).to_le_bytes());
        if out.len() > MOST_SAVED {
            return Err(Error {
                advice: "Take fewer rows.".into(),
                ..Error::new(ErrorKind::Memory, "This run is too large to be saved.")
            });
        }
        Ok(out)
    }

    /// A run that [`Run::save`] has written, of the same version on the same system.
    pub fn restore(bytes: &[u8]) -> Result<Run, Error> {
        Run::restore_for(bytes, None)
    }

    /// The same, but only if it is a run of this request (job 21), which then also says what is compared. A file
    /// can be edited: the rows of one system must not stand beside the formulas of another one.
    pub fn restore_for(bytes: &[u8], wanted: Option<&[u8]>) -> Result<Run, Error> {
        let damaged = || Error::new(ErrorKind::Saved, "The saved run is damaged.");
        let body = bytes.len().checked_sub(8).ok_or_else(damaged)?;
        let (body, sum) = bytes.split_at(body);
        if checksum(body).to_le_bytes() != sum {
            return Err(damaged());
        }
        let foreign = || {
            let message = "This run was saved by another version or system.";
            Error::new(ErrorKind::Saved, message)
        };
        let Some(mut rest) = body.strip_prefix(MAGIC) else {
            let earlier = EARLIER.iter().any(|magic| body.starts_with(magic));
            return Err(if earlier { foreign() } else { damaged() });
        };
        let mut parts = Vec::new();
        while !rest.is_empty() {
            let (length, after) = rest.split_first_chunk::<4>().ok_or_else(damaged)?;
            let length = u32::from_le_bytes(*length) as usize;
            let (part, after) = after.split_at_checked(length).ok_or_else(damaged)?;
            parts.push(part);
            rest = after;
        }
        if parts.first() != Some(&version().as_bytes()) {
            return Err(foreign());
        }
        let (packed, begun) = match parts[..] {
            [_, packed] => (packed, None),
            [_, packed, rows, state, seen, &[ended, taken], times] => {
                (packed, Some((rows, state, seen, ended, taken == 1, times)))
            }
            _ => return Err(damaged()),
        };
        let mut request = open_request(packed).ok_or_else(damaged)?;
        let mut packed = packed;
        if let Some(wanted) = wanted {
            let asked =
                open_request(wanted).ok_or_else(|| internal("The request cannot be read."))?;
            if !is_same_run(&request, &asked) {
                let message = "The saved run belongs to another system or to other values.";
                return Err(Error::new(ErrorKind::Saved, message));
            }
            (request, packed) = (asked, wanted);
        }
        let mut run = Run::open(&request, packed).map_err(|_| damaged())?;
        let Some((rows, state, seen, ended, taken, times)) = begun else {
            return Ok(run);
        };
        let numbers = |bytes: &[u8]| -> Vec<f64> {
            let (numbers, _) = bytes.as_chunks::<8>();
            numbers.iter().map(|b| f64::from_le_bytes(*b)).collect()
        };
        let ended = ENDS
            .into_iter()
            .find(|e| *e as u8 == ended)
            .ok_or_else(damaged)?;
        let (rows, width) = (numbers(rows), run.plan.rates.len() + 1);
        let [interval, target] = numbers(times)[..] else {
            return Err(damaged());
        };
        let whole = run.plan.interval(run.plan.end);
        let good = run.phase != Phase::Done
            && rows.len().is_multiple_of(width)
            && target.is_finite()
            && target != run.plan.from
            && if run.plan.conditions.is_empty() {
                interval == whole
            } else {
                interval > 0.0 && interval <= whole
            };
        if !good {
            return Err(damaged());
        }
        run.begin(interval)?;
        run.target = target;
        for row in rows.chunks_exact(width) {
            run.store(row).map_err(|_| damaged())?;
        }
        // What was seen between the rows. That the line is followed is looked at again by the finer run.
        let seen = numbers(seen);
        if seen.len() != 13 * run.facts.len() {
            return Err(damaged());
        }
        let columns = run.facts.iter_mut().zip(&mut run.excursions);
        for ((f, e), seen) in columns.zip(seen.chunks_exact(13)) {
            (f.low, f.high, f.change) = (seen[0], seen[1], seen[2]);
            (f.change_at, f.missing_at) = (seen[3], seen[4]);
            (e.from, e.low, e.high) = (seen[5], seen[6], seen[7]);
            (e.fall, e.rise, e.time) = (seen[8], seen[9], seen[10]);
            (e.most, e.at) = (seen[11], seen[12]);
            run.finite &= f.missing_at.is_nan();
        }
        let main = run.main.as_mut().ok_or_else(damaged)?;
        main.load(state).map_err(|_| damaged())?;
        let progress = main.progress();
        if progress.t_start != run.plan.from || progress.t_end != run.plan.end {
            return Err(damaged());
        }
        if taken {
            let time = progress.t;
            if ended == Ended::Not || (time - run.last_time()).abs() > SAME_TIME * interval {
                return Err(damaged());
            }
            run.ended = ended;
            run.after_running()?;
        } else {
            run.stopped = ended;
        }
        Ok(run)
    }
}

/// Whether two requests give the same rows, whatever they say about the comparison and about spaces in the text.
fn is_same_run(a: &RunRequest, b: &RunRequest) -> bool {
    let (Ok(one), Ok(other)) = (read_system(a.system), read_system(b.system)) else {
        return false;
    };
    let values = |r: &RunRequest, s: &System| s.values(&r.names, &r.values, true).ok();
    let control = |r: &RunRequest| (r.end, r.rows, r.method, r.relative, r.absolute, r.longest);
    (one.from, &one.independent, &one.parameters)
        == (other.from, &other.independent, &other.parameters)
        && one.states == other.states
        && one.quantities == other.quantities
        && one.conditions == other.conditions
        && values(a, &one) == values(b, &other)
        && (control(a), a.rates) == (control(b), b.rates)
}

const MAGIC: &[u8] = b"CRTRUN03";
/// Had nothing about the places between the rows, and then not whether a column goes back there.
const EARLIER: [&[u8]; 2] = [b"CRTRUN01", b"CRTRUN02"];
const ENDS: [Ended; 8] = [
    Ended::Not,
    Ended::Finished,
    Ended::Event,
    Ended::StepTooSmall,
    Ended::BlowUp,
    Ended::Undefined,
    Ended::OutOfMemory,
    Ended::Overflow,
];

/// The state of the engine belongs to one build of it.
fn version() -> String {
    use std::env::consts::{ARCH, OS};
    format!("{} {ENGINE_VERSION} {OS} {ARCH}", env!("CARGO_PKG_VERSION"))
}

/// 64-bit FNV-1a. It finds accidental damage.
pub(crate) fn checksum(bytes: &[u8]) -> u64 {
    bytes.iter().fold(0xcbf2_9ce4_8422_2325, |sum, byte| {
        (sum ^ u64::from(*byte)).wrapping_mul(0x0000_0100_0000_01b3)
    })
}

/// Index of the state with the largest absolute value.
fn largest(state: &[f64]) -> Option<usize> {
    let larger = |a: usize, b: usize| {
        if state[b].abs() > state[a].abs() {
            b
        } else {
            a
        }
    };
    (0..state.len()).reduce(larger)
}

/// The range of a state. If that is only rounding, a hundred times of it, so that rounding agrees and nothing else.
fn scale_of(facts: &Facts) -> f64 {
    let range = facts.high - facts.low;
    let still = STILL * facts.high.abs().max(facts.low.abs());
    if range >= still {
        range
    } else {
        still / AGREEMENT
    }
}

fn start_values(system: &System, parameters: &[f64]) -> Result<Vec<f64>, Error> {
    let mut inputs = vec![f64::NAN; 1 + system.states.len()];
    inputs.extend(parameters);
    let names = system.inputs();
    let mut out = Vec::new();
    for s in &system.states {
        let value = match (&s.start, &s.letter) {
            (Some(start), _) => compile(start, system)?.eval_scalar(&inputs),
            (None, Some(letter)) => {
                (names.iter().position(|n| n == letter)).map_or(f64::NAN, |i| inputs[i])
            }
            (None, None) => f64::NAN,
        };
        if !value.is_finite() {
            let own = |r: &Role| matches!(r, Role::Start { name, order } if *name == s.of && *order == s.order);
            let line = system.statements.iter().find(|l| own(&l.role));
            return Err(Error {
                line: line.map(|l| l.line),
                position: line.map(|l| l.position),
                ..Error::new(
                    ErrorKind::Start,
                    format!("The start value of {} is not a number.", s.name),
                )
            });
        }
        out.push(value);
    }
    Ok(out)
}

/// Looks at the conditions before the run: one that does not hold is an error, and one that is just fulfilled
/// and does not get better ends the run where it starts. The engine only sees values that fall from above 0.
fn ends_at_once(system: &System, plan: &Plan) -> Result<bool, Error> {
    let inputs = plan.inputs(&[&[plan.from], &plan.start[..]].concat());
    let rates = plan.rates_at(&inputs);
    let lines = system
        .statements
        .iter()
        .filter(|s| s.role == Role::Condition);
    let mut ends = false;
    for (condition, line) in system.conditions.iter().zip(lines) {
        let function = Function::new(condition, system)?;
        let value = function.tape.eval_scalar(&inputs);
        if value.is_nan() || value < 0.0 {
            let what = if value.is_nan() {
                "has no value"
            } else {
                "does not hold"
            };
            return Err(Error {
                line: Some(line.line),
                position: Some(line.position),
                ..Error::new(
                    ErrorKind::Start,
                    format!("The condition {what} at the start."),
                )
            });
        }
        if value == 0.0 && rates.iter().all(|r| r.is_finite()) {
            let forward = (plan.end - plan.from).signum();
            let rise = function.rate(&inputs, &rates) * forward;
            ends |=
                rise < 0.0 || rise.is_nan() || rise == 0.0 && !rises_from_rest(&function, plan)?;
        }
    }
    // Without a rate the run ends for that reason.
    Ok(ends)
}

/// Whether a condition that is 0 at the start, with slope 0, is positive soon after: a rocket that leaves the
/// ground does so, and a ball that lies on it does not.
fn rises_from_rest(condition: &Function, plan: &Plan) -> Result<bool, Error> {
    let soon = plan.from + (plan.end - plan.from) * 1e-4;
    let free = Plan {
        conditions: Vec::new(),
        ..plan.clone()
    };
    let mut simulation = free.simulation(free.control, soon)?;
    for _ in 0..100 {
        match simulation.run(100, &mut Vec::new()).map_err(refusal)? {
            Ended::Not => {}
            Ended::Finished => {
                let row = [
                    &[simulation.time()],
                    &simulation.state().map_err(refusal)?[..],
                ]
                .concat();
                return Ok(condition.tape.eval_scalar(&plan.inputs(&row)) > 0.0);
            }
            _ => break,
        }
    }
    Ok(false)
}

fn internal(message: &str) -> Error {
    Error::new(ErrorKind::Internal, message)
}

// Open runs ----------------------------------------------------------------------------------------------

struct Runs {
    /// 0 before the first run.
    last: u32,
    /// The one that was used last stands at the end.
    open: Vec<(u32, Arc<Mutex<Run>>)>,
}

static RUNS: Mutex<Runs> = Mutex::new(Runs {
    last: 0,
    open: Vec::new(),
});

fn runs() -> MutexGuard<'static, Runs> {
    RUNS.lock().unwrap_or_else(PoisonError::into_inner)
}

/// Keeps a run and returns its number. The first number comes from `seed`: after a crash the page starts a new
/// module, and a number of the old one must not name a run of the new one.
pub(crate) fn keep(run: Run, seed: u32) -> u32 {
    let mut runs = runs();
    if runs.last == 0 {
        runs.last = seed;
    }
    loop {
        runs.last = runs.last.wrapping_add(1);
        if runs.last != 0 && runs.open.iter().all(|(n, _)| *n != runs.last) {
            break;
        }
    }
    let number = runs.last;
    runs.open.push((number, Arc::new(Mutex::new(run))));
    if runs.open.len() > MOST_RUNS {
        runs.open.remove(0);
    }
    number
}

/// Hands an open run to `work`. Others that want the same run wait.
pub(crate) fn with_run<T>(
    number: u32,
    work: impl FnOnce(&mut Run) -> Result<T, Error>,
) -> Result<T, Error> {
    let closed = || Error::new(ErrorKind::Run, "This run is closed.");
    let run = {
        let mut runs = runs();
        let at = runs
            .open
            .iter()
            .position(|(n, _)| *n == number)
            .ok_or_else(closed)?;
        let entry = runs.open.remove(at);
        let run = Arc::clone(&entry.1);
        runs.open.push(entry);
        run
    };
    match run.lock() {
        Ok(mut run) => work(&mut run),
        // The engine stopped in the middle of a step.
        Err(_) => {
            close(number);
            Err(closed())
        }
    }
}

/// The run ends with the request that still uses it.
pub(crate) fn close(number: u32) {
    runs().open.retain(|(n, _)| *n != number);
}

// Arrows ---------------------------------------------------------------------------------------------------

/// Most arrows along each axis.
pub const MOST_ARROWS: u32 = 100;

#[derive(Debug, Clone, PartialEq)]
pub struct ArrowsRequest<'a> {
    pub system: &'a str,
    pub names: Vec<&'a str>,
    pub values: Vec<f64>,
    pub time: f64,
    /// Numbers of states; `None` for the independent variable.
    pub across: Option<u32>,
    pub upwards: u32,
    /// Values of all states, for those that are on no axis.
    pub state: Vec<f64>,
    pub view: View,
    pub columns: u32,
    pub rows: u32,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Arrows {
    /// Two rates per cell, row by row from below, NaN without a value.
    pub rates: Vec<f32>,
    pub undefined: u32,
    pub uses_library: bool,
}

/// The rates of two states in the middle of every cell.
pub fn arrows(request: &ArrowsRequest) -> Result<Arrows, Error> {
    let system = read_system(request.system)?;
    let parameters = system.values(&request.names, &request.values, false)?;
    let View {
        x_min,
        x_max,
        y_min,
        y_max,
    } = request.view;
    let is_range = |low: f64, high: f64| {
        low.is_finite() && high.is_finite() && low < high && (high - low).is_finite()
    };
    if !is_range(x_min, x_max) || !is_range(y_min, y_max) {
        return Err(Error::new(ErrorKind::View, "The view is not a rectangle."));
    }
    let sizes = 2..=MOST_ARROWS;
    if !sizes.contains(&request.columns) || !sizes.contains(&request.rows) {
        let message = format!("There can be 2 to {MOST_ARROWS} arrows along each axis.");
        return Err(Error::new(ErrorKind::Depth, message));
    }
    let count = system.states.len();
    let (across, upwards) = (request.across.map(|i| i as usize), request.upwards as usize);
    if request.state.len() != count
        || upwards >= count
        || across.is_some_and(|a| a >= count || a == upwards)
    {
        return Err(internal("The system has no such unknowns."));
    }
    let rate = |i: usize| &system.states[i].rate;
    let mut tapes = Vec::new();
    for axis in [across, Some(upwards)] {
        tapes.push(axis.map(|i| compile(rate(i), &system)).transpose()?);
    }
    let mut inputs = [&[request.time], &request.state[..], &parameters].concat();
    let middle = |low: f64, high: f64, i: u32, n: u32| {
        low + (high - low) * ((f64::from(i) + 0.5) / f64::from(n))
    };
    let mut out = Arrows {
        rates: Vec::with_capacity(2 * (request.columns * request.rows) as usize),
        undefined: 0,
        uses_library: across
            .into_iter()
            .chain([upwards])
            .any(|i| uses_library_functions(rate(i))),
    };
    for row in 0..request.rows {
        for column in 0..request.columns {
            inputs[across.map_or(0, |a| a + 1)] = middle(x_min, x_max, column, request.columns);
            inputs[upwards + 1] = middle(y_min, y_max, row, request.rows);
            let arrow: Vec<f64> = tapes
                .iter()
                .map(|t| t.as_ref().map_or(1.0, |t| t.eval_scalar(&inputs)))
                .collect();
            if arrow.iter().all(|v| (*v as f32).is_finite()) {
                out.rates.extend(arrow.iter().map(|v| *v as f32));
            } else {
                out.undefined += 1;
                out.rates.extend([f32::NAN; 2]);
            }
        }
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A comparison that would take minutes is left out, and the run stays a Preview, unless it is asked for.
    #[test]
    fn a_long_comparison_waits_until_it_is_asked_for() {
        let mut request = RunRequest {
            system: "x'' = -x; x(0) = 1; x'(0) = 0",
            names: vec![],
            values: vec![],
            end: 20.0,
            rows: 100,
            method: Method::Explicit,
            relative: 1e-8,
            absolute: 1e-10,
            longest: 0.0,
            compare: true,
            always: false,
            rates: false,
            memory_limit: DEFAULT_MEMORY,
        };
        // 5,000 steps with 6 evaluations of 2 formulas.
        for (most, always, compared) in [
            (60_000.0, false, true),
            (59_999.0, false, false),
            (1.0, true, true),
        ] {
            request.always = always;
            let mut run = Run::open(&request, &[]).unwrap();
            run.most_comparison = most;
            while !run.work(1000).unwrap() {}
            assert_eq!(
                (run.is_measured(), run.is_left_out()),
                (compared, !compared),
                "{most}"
            );
            assert_eq!(run.finer_counts().steps > 0, compared);
            assert_eq!(run.ended(), Ended::Finished);
        }
    }
}
