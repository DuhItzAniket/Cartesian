//! Systems of ordinary differential equations, solved by the engine Applicate. Field equations have their
//! declarations in `ffi/simulation.rs` and no safe interface yet.

use std::ffi::{CStr, c_char};
use std::ptr::NonNull;

use abscissa::Tape;

use crate::ffi::simulation as ffi;
pub use crate::ffi::simulation::{SimEstimate as Estimate, SimProgress as Progress};
use crate::{Refusal, room};

/// Unread rows beyond this many bytes make the engine pause.
const BUFFER: u64 = 8 << 20;
/// Places within a step at which the sign of a condition is looked at.
const SAMPLES: u32 = 8;

const OK: i32 = 0;
const INVALID_ARGUMENT: i32 = 100;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Method {
    /// Dormand and Prince, order 5.
    #[default]
    Explicit,
    /// Radau IIA, order 5, for stiff systems.
    Implicit,
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Control {
    pub method: Method,
    /// Tolerances for the estimated error of a step in every unknown.
    pub relative: f64,
    pub absolute: f64,
    /// Longest step. 0: a thousandth of the run if the equations contain the time or there are conditions,
    /// otherwise as long as the tolerance allows.
    pub longest: f64,
    /// Rows at start + k times this. 0: no rows.
    pub interval: f64,
}

/// y' = f(t, y, p). The inputs of every tape are the time, the unknowns and the parameters, in this order.
#[derive(Debug, Clone, Copy)]
pub struct Ode<'a> {
    pub rates: &'a [Tape],
    /// One number per unknown.
    pub start: &'a [f64],
    pub parameters: &'a [f64],
    /// The run ends where one of them falls from a positive value to 0 or below.
    pub conditions: &'a [Tape],
    pub from: f64,
    /// It may lie before `from`.
    pub to: f64,
}

/// What a run has come to. Everything from `StepTooSmall` on is a failure, and the state is the last valid one.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Ended {
    Not,
    Finished,
    /// At a condition.
    Event,
    /// The tolerance cannot be met any further.
    StepTooSmall,
    /// The solution grows without bound.
    BlowUp,
    /// A right side has no value.
    Undefined,
    OutOfMemory,
    /// The numbers of the computer end here, as for e^t at t = 709. The engine says `BlowUp`; the caller, who
    /// knows the rates, can tell both apart.
    Overflow,
}

/// A run in work.
#[derive(Debug)]
pub struct Simulation {
    handle: NonNull<ffi::Sim>,
    /// Number of unknowns.
    size: usize,
}

// SAFETY: the C++ object has no tie to a thread. It is not `Sync`: one thread at a time may use it.
unsafe impl Send for Simulation {}

impl Drop for Simulation {
    fn drop(&mut self) {
        // SAFETY: the handle came from `create` and is not used again.
        unsafe { ffi::cartesian_sim_destroy(self.handle.as_ptr()) }
    }
}

fn refusal(status: i32, message: String) -> Refusal {
    match status {
        INVALID_ARGUMENT => Refusal::Invalid(message),
        _ if message == "not enough memory" => Refusal::OutOfMemory,
        _ => Refusal::Internal(message),
    }
}

/// # Safety
/// `from` is a string of C that ends with 0.
unsafe fn text(from: *const c_char) -> String {
    unsafe { CStr::from_ptr(from) }
        .to_string_lossy()
        .into_owned()
}

impl Simulation {
    pub fn ode(system: &Ode, control: &Control) -> Result<Self, Refusal> {
        let size = system.rates.len();
        if system.start.len() != size {
            let message = "one start value per equation is needed";
            return Err(Refusal::Invalid(message.into()));
        }
        let views = |tapes: &[Tape]| tapes.iter().map(Tape::as_ffi_view).collect::<Vec<_>>();
        let (rates, events) = (views(system.rates), views(system.conditions));
        let falls_and_stops = ffi::EventRule {
            direction: -1,
            stop: 1,
        };
        let rules = vec![falls_and_stops; events.len()];
        let definition = ffi::OdeDefinition {
            equations: rates.as_ptr(),
            num_equations: size,
            initial_values: system.start.as_ptr(),
            parameters: system.parameters.as_ptr(),
            num_parameters: system.parameters.len(),
            events: events.as_ptr(),
            event_rules: rules.as_ptr(),
            num_events: events.len(),
            t_start: system.from,
            t_end: system.to,
        };
        // SAFETY: both structures hold numbers and a pointer that may be null.
        let (mut options, mut error): (ffi::SimOptions, ffi::SimError) =
            unsafe { (std::mem::zeroed(), std::mem::zeroed()) };
        // SAFETY: the pointer is valid during the call.
        unsafe { ffi::cartesian_sim_default_options(&mut options) };
        options.method = match control.method {
            Method::Explicit => ffi::EXPLICIT,
            Method::Implicit => ffi::IMPLICIT,
        };
        options.rel_tol = control.relative;
        options.abs_tol = control.absolute;
        options.max_step = control.longest;
        options.output_mode = ffi::NO_OUTPUT;
        if control.interval != 0.0 {
            options.output_mode = ffi::ROWS_AT_INTERVAL;
            options.output_interval = control.interval;
        }
        options.buffer_bytes = BUFFER;
        options.event_samples = SAMPLES;
        let mut out = std::ptr::null_mut();
        // SAFETY: all pointers are valid during the call, and the lengths belong to them. The C++ side copies
        // the definition with its tapes.
        let status =
            unsafe { ffi::cartesian_ode_create(&definition, &options, &mut out, &mut error) };
        if status != OK {
            // SAFETY: the interface ends every message with 0.
            return Err(refusal(status, unsafe { text(error.message.as_ptr()) }));
        }
        let handle =
            NonNull::new(out).ok_or_else(|| Refusal::Internal("no simulation was made".into()))?;
        Ok(Simulation { handle, size })
    }

    /// Why the last call was refused.
    fn check(&self, status: i32) -> Result<(), Refusal> {
        if status == OK {
            return Ok(());
        }
        // SAFETY: the handle is valid, and the message is copied before the next call.
        Err(refusal(status, unsafe {
            text(ffi::cartesian_sim_message(self.handle.as_ptr()))
        }))
    }

    /// Memory and work, before anything is computed.
    pub fn estimate(&self) -> Result<Estimate, Refusal> {
        // SAFETY: the structure holds numbers only.
        let mut out: Estimate = unsafe { std::mem::zeroed() };
        // SAFETY: both pointers are valid during the call.
        let status = unsafe { ffi::cartesian_sim_estimate(self.handle.as_ptr(), &mut out) };
        self.check(status).map(|()| out)
    }

    /// Makes at most `steps` steps, or one, and appends the rows that are due: the time and all unknowns. It also
    /// returns when many rows have come together. The numbers do not depend on how a run is divided. A run that
    /// stopped at a condition would go on behind it.
    pub fn run(&mut self, steps: u64, rows: &mut Vec<f64>) -> Result<Ended, Refusal> {
        let mut state = ffi::READY;
        // SAFETY: both pointers are valid during the call, and `&mut self` keeps others away.
        let status =
            unsafe { ffi::cartesian_sim_run(self.handle.as_ptr(), steps.max(1), &mut state) };
        self.check(status)?;
        self.read_rows(rows)?;
        Ok(match state {
            ffi::READY | ffi::OUTPUT_FULL => Ended::Not,
            ffi::FINISHED => Ended::Finished,
            ffi::EVENT => Ended::Event,
            ffi::STEP_TOO_SMALL => Ended::StepTooSmall,
            ffi::BLOW_UP => Ended::BlowUp,
            ffi::UNDEFINED => Ended::Undefined,
            ffi::OUT_OF_MEMORY => Ended::OutOfMemory,
            // Nobody cancels a run, and no step is fixed.
            other => return Err(Refusal::Internal(format!("unexpected state {other}"))),
        })
    }

    fn read_rows(&mut self, rows: &mut Vec<f64>) -> Result<(), Refusal> {
        // SAFETY: the handle is valid. The buffer holds `waiting` rows of the width that the interface names, and
        // the second call writes at most so many.
        unsafe {
            let waiting = ffi::cartesian_sim_rows_available(self.handle.as_ptr());
            if waiting > 0 {
                let mut new = room::<f64>(waiting * (self.size + 1))?;
                let mut read = 0;
                let (to, sim) = (new.as_mut_ptr(), self.handle.as_ptr());
                self.check(ffi::cartesian_sim_read_rows(sim, to, waiting, &mut read))?;
                new.truncate(read * (self.size + 1));
                rows.try_reserve(new.len())
                    .map_err(|_| Refusal::OutOfMemory)?;
                rows.append(&mut new);
            }
            // The state says where the run stopped; the events would only need memory.
            let waiting = ffi::cartesian_sim_events_available(self.handle.as_ptr());
            if waiting > 0 {
                let mut events = room::<f64>(waiting * (self.size + 2))?;
                let (to, sim, mut read) = (events.as_mut_ptr(), self.handle.as_ptr(), 0);
                self.check(ffi::cartesian_sim_read_events(sim, to, waiting, &mut read))?;
            }
        }
        Ok(())
    }

    pub fn progress(&self) -> Progress {
        // SAFETY: the structure holds numbers only, and the call fills it: both pointers are valid.
        unsafe {
            let mut out: Progress = std::mem::zeroed();
            ffi::cartesian_sim_progress(self.handle.as_ptr(), &mut out);
            out
        }
    }

    /// The bits of `CartesianSimWarning` in `cartesian/simulation_capi.hpp`.
    pub fn warnings(&self) -> u32 {
        // SAFETY: the handle is valid.
        unsafe { ffi::cartesian_sim_warnings(self.handle.as_ptr()) }
    }

    pub fn time(&self) -> f64 {
        // SAFETY: the handle is valid.
        unsafe { ffi::cartesian_sim_time(self.handle.as_ptr()) }
    }

    /// All unknowns at [`Simulation::time`].
    pub fn state(&self) -> Result<Vec<f64>, Refusal> {
        let mut out = room::<f64>(self.size)?;
        // SAFETY: the buffer holds as many numbers as are asked for.
        let status = unsafe {
            ffi::cartesian_sim_state(self.handle.as_ptr(), 0, self.size, out.as_mut_ptr())
        };
        self.check(status).map(|()| out)
    }

    /// The complete state. A simulation of the same system with the same control goes on from it with the same
    /// bits, on the same build of the program.
    pub fn save(&self) -> Result<Vec<u8>, Refusal> {
        let (sim, mut size) = (self.handle.as_ptr(), 0);
        // SAFETY: without a buffer only the length is written.
        self.check(unsafe { ffi::cartesian_sim_save(sim, std::ptr::null_mut(), 0, &mut size) })?;
        let mut out = room::<u8>(size)?;
        // SAFETY: the buffer has the length that is named.
        self.check(unsafe {
            ffi::cartesian_sim_save(sim, out.as_mut_ptr(), out.len(), &mut size)
        })?;
        Ok(out)
    }

    /// Refuses damaged bytes and those of another system or control; the simulation is unchanged then.
    pub fn load(&mut self, bytes: &[u8]) -> Result<(), Refusal> {
        // SAFETY: pointer and length belong together, and `&mut self` keeps others away.
        let status =
            unsafe { ffi::cartesian_sim_load(self.handle.as_ptr(), bytes.as_ptr(), bytes.len()) };
        self.check(status)
    }
}
