//! Runs against known solutions, and how they behave: pieces, saving, limits, packed requests. The numbers in
//! the comments were measured with the engine on x86-64 Windows on 1 January 2027; the limits leave room for
//! other systems.

use std::f64::consts::TAU;
use std::sync::{Mutex, MutexGuard, PoisonError};

use cartesian_bridge::run::*;
use cartesian_bridge::*;
use cartesian_shapes::simulation::{Ended, Method};

fn ask<'a>(system: &'a str, letters: &[(&'a str, f64)], end: f64) -> RunRequest<'a> {
    RunRequest {
        system,
        names: letters.iter().map(|l| l.0).collect(),
        values: letters.iter().map(|l| l.1).collect(),
        end,
        rows: 2000,
        method: Method::Explicit,
        relative: 1e-8,
        absolute: 1e-10,
        longest: 0.0,
        compare: true,
        always: false,
        rates: false,
        memory_limit: run::DEFAULT_MEMORY,
    }
}

fn done(request: &RunRequest) -> Run {
    let mut run =
        Run::open(request, &[]).unwrap_or_else(|e| panic!("{}: {}", request.system, e.message));
    while !run.work(100_000).unwrap() {}
    run
}

fn rows(run: &Run) -> impl Iterator<Item = &[f64]> {
    run.rows().chunks_exact(run.width())
}

fn last(run: &Run) -> &[f64] {
    rows(run).last().unwrap()
}

/// Largest distance of the leading columns from a known solution, over all rows.
fn error<const N: usize>(run: &Run, known: impl Fn(f64) -> [f64; N]) -> f64 {
    let distance = |r: &[f64]| {
        (r[1..].iter().zip(known(r[0])))
            .map(|(a, b)| (a - b).abs())
            .fold(0.0, f64::max)
    };
    rows(run).map(distance).fold(0.0, f64::max)
}

fn near(a: f64, b: f64, most: f64) {
    assert!(
        (a - b).abs() <= most,
        "{a} and {b} differ by {:e}, allowed {most:e}",
        (a - b).abs()
    );
}

/// Everything that a run says, with the bits of all numbers.
fn everything(run: &Run) -> String {
    let bits: Vec<u64> = run.rows().iter().map(|v| v.to_bits()).collect();
    let facts = (
        run.facts(),
        run.counts(),
        run.finer_counts(),
        run.agrees_until(),
        run.largest_share(),
        run.gap(),
    );
    format!(
        "{:?} {:?} {} {facts:?} {bits:?}",
        run.phase(),
        run.ended(),
        run.is_measured()
    )
}

const OSCILLATOR: &str = "x'' = -x; x(0) = 1; x'(0) = 0";
const PENDULUM: &str =
    "θ'' = -(g/l) sin θ; θ(0) = 2; θ'(0) = 0; E = θ'^2/2 - (g/l) cos θ; X = l sin θ; Y = -l cos θ";
const KEPLER: &str = "x'' = -x/r^3; y'' = -y/r^3; r = sqrt(x^2 + y^2); x(0) = 0.4; y(0) = 0; x'(0) = 0; y'(0) = 2; E = (x'^2 + y'^2)/2 - 1/r; L = x y' - y x'";
const THROW: &str =
    "x'' = -k x' v; y'' = -g - k y' v; v = sqrt(x'^2 + y'^2); y >= 0; x(0) = 0; y(0) = 0";
const LORENZ: &str =
    "x' = σ(y - x); y' = x(ρ - z) - y; z' = x y - β z; x(0) = 1; y(0) = 1; z(0) = 1";
/// The condition has no value behind t = 1.
const DOMAIN: &str = "x'' = -x/4; x(0) = 0; x'(0) = 1; h = ln(1 + 1e-9 - t); h >= -30";
const CHAOS: [(&str, f64); 3] = [("sigma", 10.0), ("rho", 28.0), ("beta", 8.0 / 3.0)];

// Known solutions ----------------------------------------------------------------------------------------

/// Error 1.37e-8. The difference to the finer run is the error, because that one is at 1e-14.
#[test]
fn a_harmonic_oscillator_is_measured() {
    let run = done(&ask(OSCILLATOR, &[], 20.0));
    let error = error(&run, |t| [t.cos(), -t.sin()]);
    assert!(error < 5e-8, "{error:e}");
    let difference = run.facts().iter().map(|f| f.difference).fold(0.0, f64::max);
    near(difference, error, 1e-10);
    assert_eq!(
        (rows(&run).count(), run.width(), run.ended()),
        (2001, 3, Ended::Finished)
    );
    assert!(
        rows(&run)
            .enumerate()
            .all(|(i, r)| (r[0] - i as f64 / 100.0).abs() < 1e-13)
    );
    assert!(run.is_measured() && run.counts().warnings == 0 && run.agrees_until() == 20.0);
    near(run.largest_share(), difference / 2.0, 1e-9);
    assert!(
        (250..320).contains(&run.counts().steps),
        "{:?}",
        run.counts()
    );
    assert!(run.finer_counts().steps >= 5000);
    let facts = run.facts()[0];
    near(facts.low, -1.0, 1e-5);
    // At one of the three places where the distance from the first value is 2.
    near(facts.change_at % TAU, std::f64::consts::PI, 0.01);
    assert_eq!(
        (facts.high, facts.first, facts.last),
        (1.0, 1.0, last(&run)[1])
    );
}

/// Errors 5.8e-4, 4.9e-6, 4.6e-8 and 4.6e-10.
#[test]
fn a_smaller_tolerance_gives_a_smaller_error() {
    let mut before = f64::INFINITY;
    for tolerance in [1e-4, 1e-6, 1e-8, 1e-10] {
        let run = done(&RunRequest {
            relative: tolerance,
            absolute: tolerance,
            ..ask(OSCILLATOR, &[], 20.0)
        });
        let error = error(&run, |t| [t.cos(), -t.sin()]);
        assert!(
            error < 20.0 * tolerance && error < before / 50.0,
            "{tolerance:e}: {error:e}"
        );
        assert!(run.is_measured());
        before = error;
    }
}

/// Error 1.1e-8 in the velocity.
#[test]
fn a_damped_oscillator() {
    let run = done(&ask("x'' = -0.2x' - 4x; x(0) = 1; x'(0) = 0", &[], 30.0));
    let w = 3.99f64.sqrt();
    let error = error(&run, |t| {
        let (s, c) = (w * t).sin_cos();
        let fall = (-0.1 * t).exp();
        [fall * (c + 0.1 / w * s), -fall * (w + 0.01 / w) * s]
    });
    assert!(error < 5e-8 && run.is_measured(), "{error:e}");
}

/// The time in the equation limits the step to a thousandth of the run.
#[test]
fn a_resonance_with_a_force_over_time() {
    let run = done(&ask("x'' = -x + sin t; x(0) = 0; x'(0) = 0", &[], 20.0));
    let error = error(&run, |t| [(t.sin() - t * t.cos()) / 2.0, t * t.sin() / 2.0]);
    assert!(error < 1e-9 && run.counts().steps >= 1000, "{error:e}");
    let short = done(&RunRequest {
        longest: 0.005,
        ..ask("x'' = -x + sin t; x(0) = 0; x'(0) = 0", &[], 20.0)
    });
    assert!(short.counts().steps >= 4000);
}

#[test]
fn other_variables_and_backwards() {
    let run = done(&ask("y' = x - y; y(1) = 2", &[], 5.0));
    let error_of_slopes = error(&run, |x| [x - 1.0 + 2.0 * (1.0 - x).exp()]);
    assert!(
        error_of_slopes < 1e-10 && run.is_measured(),
        "{error_of_slopes:e}"
    );
    // Error 1.1e-6 at a value of 148.
    let run = done(&ask("x' = -x; x(0) = 1", &[], -5.0));
    let error = error(&run, |t| [(-t).exp()]);
    assert!(
        error < 1e-5 && run.is_measured() && last(&run)[0] == -5.0,
        "{error:e}"
    );
}

/// The period is 4 √(l/g) K(sin 1) with the complete elliptic integral K, here from its arithmetic-geometric
/// mean. The energy drifts by 9.8e-7.
#[test]
fn a_pendulum_keeps_period_and_energy() {
    let (mut a, mut b) = (1.0f64, 1f64.cos());
    while (a - b).abs() > 1e-15 {
        (a, b) = ((a + b) / 2.0, (a * b).sqrt());
    }
    let period = TAU / a * (1.0f64 / 9.81).sqrt();
    near(period, 2.665870942834926, 1e-14);
    let letters = [("g", 9.81), ("l", 1.0)];
    let run = done(&ask(PENDULUM, &letters, period));
    near(last(&run)[1], 2.0, 1e-6);
    near(last(&run)[2], 0.0, 1e-6);

    let run = done(&ask(PENDULUM, &letters, 20.0));
    let [theta, _, energy, ..] = run.facts() else {
        panic!()
    };
    near(energy.first, -9.81 * 2f64.cos(), 1e-12);
    assert!(energy.change > 0.0 && energy.change < 1e-5, "{energy:?}");
    assert!(theta.difference < 1e-5 && run.is_measured());
    // Zeros of the angle lie half a period apart.
    let all: Vec<&[f64]> = rows(&run).collect();
    let zeros: Vec<f64> = all
        .windows(2)
        .filter(|w| w[0][1] * w[1][1] < 0.0)
        .map(|w| w[0][0] + 0.01 * w[0][1] / (w[0][1] - w[1][1]))
        .collect();
    assert_eq!(zeros.len(), 15);
    near((zeros[14] - zeros[0]) / 7.0, period, 1e-4);
    // The place of the weight lies on a circle.
    assert!(all.iter().all(|r| (r[4].hypot(r[5]) - 1.0).abs() < 1e-14));
}

/// Back after 2π up to 8.4e-7; the energy changes by 1.6e-8 and the angular momentum by 1.5e-8.
#[test]
fn an_orbit_closes_and_keeps_energy_and_angular_momentum() {
    let run = done(&ask(KEPLER, &[], TAU));
    for (column, value) in [(1, 0.4), (2, 0.0), (3, 0.0), (4, 2.0)] {
        near(last(&run)[column], value, 1e-5);
    }
    let run = done(&ask(KEPLER, &[], 20.0));
    let [.., energy, momentum] = run.facts() else {
        panic!()
    };
    near(energy.first, -0.5, 1e-14);
    near(momentum.first, 0.8, 1e-14);
    assert!(
        energy.change < 1e-6 && momentum.change < 1e-6,
        "{energy:?} {momentum:?}"
    );
    // Largest distance a (1 + e) for a = 1 and e = 0.6.
    near(run.facts()[4].high, 1.6, 1e-5);
    assert!(run.is_measured());
}

#[test]
fn a_conserved_quantity_of_predator_and_prey() {
    let run = done(&ask(
        "x' = x - x y; y' = -y + x y; x(0) = 2; y(0) = 1; V = x - ln x + y - ln y",
        &[],
        20.0,
    ));
    let v = run.facts()[2];
    near(v.first, 3.0 - 2f64.ln(), 1e-15);
    assert!(
        v.change < 1e-6 && run.is_measured() && run.uses_library_functions(),
        "{v:?}"
    );
}

/// Without drag it lands at t = 1 and x = 3. The rows are spread over the flight, not over all 10 seconds.
#[test]
fn a_throw_ends_on_the_ground() {
    let letters = |k: f64| [("g", 10.0), ("k", k), ("x'(0)", 3.0), ("y'(0)", 5.0)];
    let run = done(&ask(THROW, &letters(0.0), 10.0));
    let end = last(&run);
    near(end[0], 1.0, 1e-9);
    near(end[1], 3.0, 1e-9);
    near(end[3], 0.0, 1e-9);
    assert_eq!((run.ended(), rows(&run).count()), (Ended::Event, 2001));
    near(rows(&run).nth(1000).unwrap()[3], 1.25, 1e-9);
    assert!(run.is_measured());
    // Computed beforehand with another program (SciPy): t = 0.93091894100, x = 2.35926836744.
    let run = done(&ask(THROW, &letters(0.1), 10.0));
    near(last(&run)[0], 0.930918941, 1e-7);
    near(last(&run)[1], 2.359268367, 1e-7);
    // It reaches the end before it lands.
    let run = done(&ask(THROW, &letters(0.1), 0.5));
    assert_eq!((run.ended(), last(&run)[0]), (Ended::Finished, 0.5));
}

/// Both runs agree to t = 21.4 here. Beyond, neither is a solution any more, and the word is Preview.
#[test]
fn the_lorenz_system_is_a_preview_with_a_time_of_agreement() {
    let run = done(&RunRequest {
        rows: 8000,
        ..ask(LORENZ, &CHAOS, 40.0)
    });
    assert_eq!((run.ended(), run.counts().warnings), (Ended::Finished, 0));
    assert!(!run.is_measured() && run.largest_share() > 0.5);
    assert!(
        (15.0..30.0).contains(&run.agrees_until()),
        "{}",
        run.agrees_until()
    );
    // A run that ends before is Measured.
    assert!(done(&ask(LORENZ, &CHAOS, 10.0)).is_measured());
}

#[test]
fn failures_are_found_and_never_measured() {
    // y = 1/(1 - t). It ends at 1.0000000005.
    let run = done(&ask("y' = y^2; y(0) = 1", &[], 2.0));
    assert_eq!(
        (run.ended(), run.failed(), run.is_measured()),
        (Ended::BlowUp, Some(0), false)
    );
    near(run.counts().time, 1.0, 1e-6);
    near(rows(&run).nth(900).unwrap()[1], 10.0, 1e-6);
    assert_eq!(run.finer_counts().steps, 0, "a failed run is not compared");
    assert!(run.agrees_until().is_nan() && run.facts()[0].difference.is_nan());
    // e^t is finite at all times. It is the numbers that end, at 1.8e308, and not the solution.
    for (text, end) in [
        ("x' = x; x(0) = 1", 800.0),
        ("x' = 1000x; x(0) = 1", 1.0),
        ("x' = x ln x; x(0) = 2", 20.0),
    ] {
        let run = done(&ask(text, &[], end));
        assert_eq!(
            (run.ended(), run.failed(), run.is_measured()),
            (Ended::Overflow, Some(0), false),
            "{text}"
        );
    }
    // A large state that only grows evenly has nothing to do with the end, which is that of x = √(1 - 2t).
    let run = done(&ask("z' = 10^9; x' = -1/x; z(0) = 0; x(0) = 1", &[], 2.0));
    assert_eq!((run.ended(), run.failed()), (Ended::StepTooSmall, None));
    near(run.counts().time, 0.5, 1e-5);
    // x = (1 - t/10)^(-10) and x = 1/(1 - t) do end.
    for (text, end) in [
        ("x' = x^1.1; x(0) = 1", 10.0),
        ("x' = 1/(t - 1)^2; x(0) = 0", 1.0),
    ] {
        let run = done(&ask(text, &[], 20.0));
        assert_eq!(run.ended(), Ended::BlowUp, "{text}");
        near(run.counts().time, end, 1e-6);
    }
    // x = √(1 - 2t), whose slope is infinite at 1/2.
    let run = done(&ask("x' = -1/x; x(0) = 1", &[], 2.0));
    assert_eq!(
        (run.ended(), run.failed(), run.is_measured()),
        (Ended::StepTooSmall, None, false)
    );
    near(run.counts().time, 0.5, 1e-5);
    near(last(&run)[0], 0.5, 1e-5);
    // No value at the start, and none in the second equation. The start is the only row.
    let run = done(&ask("x' = 1; y' = ln(-x); x(0) = 1; y(0) = 0", &[], 2.0));
    assert_eq!(
        (run.ended(), run.failed(), run.rows()),
        (Ended::Undefined, Some(1), &[0.0, 1.0, 0.0][..])
    );
}

/// The explicit method needs 86,698 steps and warns; the implicit one needs 74 and does not.
#[test]
fn a_stiff_system_needs_the_implicit_method() {
    let van_der_pol = ask(
        "x'' = 1000(1 - x^2) x' - x; x(0) = 2; x'(0) = 0",
        &[],
        100.0,
    );
    let explicit = done(&van_der_pol);
    assert_eq!(
        (
            explicit.counts().warnings,
            explicit.is_measured(),
            explicit.ended()
        ),
        (1, false, Ended::Finished)
    );
    let implicit = done(&RunRequest {
        method: Method::Implicit,
        ..van_der_pol
    });
    assert!(
        implicit.counts().warnings == 0 && implicit.is_measured() && implicit.counts().steps < 150,
        "{:?}",
        implicit.counts()
    );
    // SciPy, method Radau: 1.9313613205.
    near(last(&implicit)[1], 1.9313613205, 1e-8);
    near(last(&explicit)[1], last(&implicit)[1], 1e-8);
}

/// The reaction of Robertson with rates that both methods manage. Nothing is lost: a + b + c = 1.
#[test]
fn both_methods_agree_on_a_reaction() {
    let text = "a' = -0.04a + 10b c; b' = 0.04a - 10b c - 3000b^2; c' = 3000b^2; S = a + b + c; a(0) = 1; b(0) = 0; c(0) = 0";
    let request = ask(text, &[], 10.0);
    for method in [Method::Explicit, Method::Implicit] {
        let run = done(&RunRequest {
            method,
            ..request.clone()
        });
        near(last(&run)[3], 0.286843027, 1e-8);
        assert!(run.facts()[3].change < 1e-9 && run.is_measured());
    }
}

#[test]
fn one_equation_of_second_order_is_two_of_first_order() {
    let (a, b) = (
        done(&ask(OSCILLATOR, &[], 20.0)),
        done(&ask("x' = v, v' = -x, x(0) = 1, v(0) = 0", &[], 20.0)),
    );
    assert_eq!(a.rows(), b.rows());
    let free = done(&ask(
        "x'' = -x",
        &[("x(0)", 1.0), ("x'(0)", 0.0), ("superfluous", 7.0)],
        20.0,
    ));
    assert_eq!(a.rows(), free.rows());
}

#[test]
fn stored_runs_are_reproduced() {
    let entries = stored_runs::parse(stored_runs::STORED);
    assert_eq!(entries.len(), 11);
    for entry in &entries {
        let found = entry.compute().unwrap();
        assert!(entry.matches(&found), "{}\n{found}", entry.text);
    }
}

// Conditions -----------------------------------------------------------------------------------------------

/// The engine only sees a value that falls from above 0, so the start is looked at before.
#[test]
fn a_condition_is_checked_at_the_start() {
    let fall = |y: f64, v: f64| {
        let letters = [("y(0)", y), ("y'(0)", v)];
        Run::open(&ask("y'' = -10; y >= 0", &letters, 10.0), &[])
    };
    let ends = |mut run: Run| {
        while !run.work(1000).unwrap() {}
        (run.ended(), last(&run)[0], rows(&run).count())
    };
    let (how, time, count) = ends(fall(0.0, 5.0).unwrap());
    near(time, 1.0, 1e-9);
    assert_eq!((how, count), (Ended::Event, 2001));
    for v in [0.0, -5.0] {
        let run = fall(0.0, v).unwrap();
        assert!(!run.is_measured());
        assert_eq!(ends(run), (Ended::Event, 0.0, 1), "{v}");
    }
    let e = fall(-1.0, 0.0).unwrap_err();
    assert_eq!(
        (e.kind, e.line, e.position),
        (ErrorKind::Start, Some(0), Some(11))
    );
    assert_eq!(e.message, "The condition does not hold at the start.");
    let e = Run::open(&ask("x' = 1; x(0) = -1\nln x < 3", &[], 1.0), &[]).unwrap_err();
    assert_eq!(
        (e.kind, e.line, e.message.as_str()),
        (
            ErrorKind::Start,
            Some(1),
            "The condition has no value at the start."
        )
    );
    // Backwards in time, a ball that falls now came from above.
    let request = ask("y'' = -10; y >= 0; y(0) = 0; y'(0) = -5", &[], -10.0);
    near(last(&done(&request))[0], -1.0, 1e-9);
}

/// The engine takes neither a pole nor the border of the domain for a crossing. The run does not go on behind
/// them: it ends at the last row in which the condition holds, and no second run confirms that place.
#[test]
fn a_condition_that_loses_its_value_ends_the_run() {
    for (condition, end) in [
        ("sqrt(1 - x) >= 0", 1.0),
        ("sqrt(1 - x^2) > 0", 1.0),
        ("1/(1.2345 - x) > 0", 1.2345),
        ("ln(1.5 - x) > -50", 1.5),
        ("x <= 2.5; 1/(1.2345 - x) > 0", 1.2345),
    ] {
        let run = done(&ask(&format!("x' = 1; x(0) = 0; {condition}"), &[], 3.0));
        let time = last(&run)[0];
        assert!(
            time < end && time > end - 0.002 && rows(&run).count() > 1900,
            "{condition}: {time}"
        );
        assert_eq!(
            (run.ended(), run.is_measured(), run.counts().time),
            (Ended::Event, false, time)
        );
    }
    // Where the values do cross 0 the end is exact and confirmed, as before.
    let run = done(&ask("x' = 1; x(0) = 0; 1/(1.2345 - x) < 2", &[], 3.0));
    near(last(&run)[0], 0.7345, 1e-12);
    assert!(run.is_measured());
}

/// The end of a run that a condition ends lies between two rows of the finer one. It is compared as well: it is
/// what is asked for, such as the place where a body lands.
#[test]
fn the_ends_of_both_runs_are_compared() {
    let text = "x' = x^2; x(0) = 1; x < 1000";
    let run = done(&ask(text, &[], 3.0));
    let (end, other) = (last(&run)[0], run.finer_counts().time);
    near(end, 0.999, 1e-9);
    assert!(end != other && run.is_measured());
    assert_eq!(run.agrees_until(), end);
}

/// Near t = 1 numbers have a distance of 2.2e-16. 2,000 rows do not fit before this end, and some had the same time.
#[test]
fn rows_have_different_times_however_early_a_run_ends() {
    for limit in ["1e-15", "1e-12", "1e-9", "1e-6"] {
        let run = done(&ask(&format!("x' = 1; x(1) = 0; x <= {limit}"), &[], 5.0));
        let times: Vec<f64> = rows(&run).map(|r| r[0]).collect();
        assert!(times.windows(2).all(|w| w[0] < w[1]), "{limit}: {times:?}");
        assert!(times.len() >= 2 && run.ended() == Ended::Event);
        // Up to the first end there are only 5 numbers, too few for shorter steps.
        let steps = (run.counts().steps, run.finer_counts().steps);
        assert_eq!(run.is_measured(), limit != "1e-15", "{limit}: {steps:?}");
        near(
            times[times.len() - 1],
            1.0 + limit.parse::<f64>().unwrap(),
            1e-15,
        );
    }
}

/// A rocket on the ground has height 0 and speed 0, and rises. It ended where it started.
#[test]
fn a_condition_at_rest_is_decided_by_the_acceleration() {
    let end = |text: &str| {
        let run = done(&ask(text, &[], 3.0));
        (run.ended(), last(&run)[0], run.is_measured())
    };
    let finished = (Ended::Finished, 3.0, true);
    assert_eq!(end("y'' = 2; y(0) = 0; y'(0) = 0; y >= 0"), finished);
    assert_eq!(
        end("y''' = 2; y(0) = 0; y'(0) = 0; y''(0) = 0; y >= 0"),
        finished
    );
    for at_once in ["y'' = -2", "y'' = 0", "y'' = 6t - 2"] {
        let text = format!("{at_once}; y(0) = 0; y'(0) = 0; y >= 0");
        assert_eq!(end(&text), (Ended::Event, 0.0, false), "{at_once}");
    }
    // It rises and comes back: y = t^2 - t^3/2.
    let (how, time, measured) = end("y'' = 2 - 3t; y(0) = 0; y'(0) = 0; y >= 0");
    assert!(how == Ended::Event && measured);
    near(time, 2.0, 1e-9);
}

#[test]
fn the_first_of_several_conditions_ends_the_run() {
    let run = done(&ask("x' = 1; x(0) = 0; x <= 3; t < 2; x^2 < 20", &[], 10.0));
    near(last(&run)[0], 2.0, 1e-12);
    assert!(run.is_measured());
}

/// The run steps over a gap of a thousandth, and only the finer one sees it. They end at different places.
#[test]
fn runs_that_end_at_different_places_are_not_measured() {
    let gap = "x' = 1; x(0) = 0; e^(-((x - 3.3343)/0.0003)^2) < 0.5";
    let run = done(&ask(gap, &[], 10.0));
    assert_eq!((run.ended(), run.is_measured()), (Ended::Finished, false));
    near(run.finer_counts().time, 3.3343, 1e-3);
    near(run.agrees_until(), 3.3343, 0.01);
}

/// Both runs miss an impulse that is shorter than their steps, and agree. The word Measured does not exclude
/// this; a longest step does.
#[test]
fn both_runs_can_miss_the_same_impulse() {
    let impulse = ask("x' = e^(-((t - 50.011)/0.0002)^2); x(0) = 0", &[], 100.0);
    let missed = done(&impulse);
    assert!(missed.is_measured() && last(&missed)[1] < 1e-9);
    let seen = done(&RunRequest {
        longest: 0.0002,
        ..impulse
    });
    near(last(&seen)[1], 0.0002 * std::f64::consts::PI.sqrt(), 1e-8);
}

/// Where a longest step and not the tolerance sets the steps, both runs had the same ones, and a difference of
/// 2.8e-5 stood beside an error of 1.7e-3. Now the finer run has 2.5 times as many, and the difference shows the error.
#[test]
fn the_finer_run_is_finer_however_short_the_longest_step_is() {
    let text = "x'' = -10000 x; x(0) = 1; x'(0) = 0";
    for (method, longest) in [
        (Method::Explicit, 0.004),
        (Method::Explicit, 0.0041),
        (Method::Explicit, 0.002),
        (Method::Implicit, 0.002),
    ] {
        let run = done(&RunRequest {
            rows: 40,
            relative: 1e-2,
            absolute: 1e-4,
            method,
            longest,
            ..ask(text, &[], 20.0)
        });
        let (steps, finer) = (run.counts().steps, run.finer_counts().steps);
        assert!(finer > 2 * steps, "{longest}: {steps} and {finer}");
        let error = error(&run, |t| [(100.0 * t).cos(), -100.0 * (100.0 * t).sin()]);
        let difference = run.facts().iter().map(|f| f.difference).fold(0.0, f64::max);
        assert!(
            run.agrees_until() == 20.0 && error < 1.1 * difference,
            "{longest}: {error:e} and {difference:e}"
        );
        // 40 rows for 318 periods: the rows are right, and the line between them is not the solution.
        assert!(!run.is_followed() && !run.is_measured(), "{longest}");
    }
}

/// The rows of a motion that is faster than they are look like a slow one. Both runs agree at every row, and the line
/// between the rows is another curve.
#[test]
fn a_run_that_is_faster_than_its_rows_is_not_measured() {
    let fast = |f: f64| format!("x'' = -({:?})^2 x; x(0) = 1; x'(0) = 0", TAU * f);
    let filter = "v' = (cos(2π f t) - v)/(r c); v(0) = 0";
    let filtered = [("f", 100.0), ("r", 1000.0), ("c", 1e-5)];
    let ellipse = "x' = y; y' = -x; x(0) = 1; y(0) = 0";
    let pole = "x'' = -x; x(0) = 1; x'(0) = 0; q = 1/x";
    let orbit = "x'' = -x/r^3; y'' = -y/r^3; r = sqrt(x^2 + y^2); x(0) = 0.01; y(0) = 0; x'(0) = 0; y'(0) = 14.106735979665885";
    let with = |rows: u32, request: RunRequest<'static>| RunRequest { rows, ..request };
    let (a, b, c) = (fast(101.0), fast(99.9), fast(35.0));
    let request = |text: &str| -> Run { done(&ask(text, &[], 20.0)) };
    let runs = [
        ("101 Hz", request(&a), 0.9),
        ("99.9 Hz", request(&b), 0.9),
        ("35 Hz", request(&c), 0.05),
        ("filter", done(&ask(filter, &filtered, 20.0)), 0.4),
        ("10 rows", done(&with(10, ask(ellipse, &[], 20.0))), 0.1),
        (
            "4 rows",
            done(&with(4, ask("x' = -x; x(0) = 1", &[], 20.0))),
            0.1,
        ),
        ("pole", request(pole), 0.01),
        ("orbit", done(&with(3, ask(orbit, &[], 20.0))), 0.1),
    ];
    for (name, run, least) in &runs {
        let (gap, at) = (run.gap().share, run.gap().at);
        println!("{name}: {gap:?} at {at}, {:?}", run.facts()[0]);
        assert!(!run.is_followed() && !run.is_measured(), "{name}");
        assert!(gap > *least && (0.0..=20.0).contains(&at), "{name}: {gap}");
        assert_eq!(run.ended(), Ended::Finished);
    }
    // Lowest and highest value are those of the solution: cos(ω t), and sin of the filter with its amplitude 0.157.
    for (_, run, _) in &runs[..3] {
        let x = run.facts()[0];
        near(x.low, -1.0, 0.01);
        near(x.high, 1.0, 0.01);
    }
    near(runs[3].1.facts()[0].low, -0.157, 0.02);
    // With enough rows for its periods the same motion is measured.
    for (f, end) in [(101.0, 1.0), (35.0, 2.0)] {
        let run = done(&ask(&fast(f), &[], end));
        assert!(run.is_measured(), "{f}: {:?}", run.gap());
    }
}

/// A motion that is at its two ends in rows that follow each other stays between them, and goes there and back
/// several times. What stands beside a slow state has to be seen as well, and so has a run without a finer one.
#[test]
fn a_motion_from_end_to_end_is_not_followed_by_its_rows() {
    let first = |f: f64| format!("x' = -{:?} sin({:?} t); x(0) = 1", TAU * f, TAU * f);
    let mains = |f: f64| format!("x' = -x/10; x(0) = 1; u = 325 cos({:?} t)", TAU * f);
    let fading = "v' = -v/10; v(0) = 1; u = v cos(2π 50 t)";
    let mut cases = vec![(first(12.5), 20.0, 100), (first(350.0), 20.0, 2000)];
    for end in [60.0, 100.0, 140.0, 180.0, 300.0, 420.0, 1620.0] {
        cases.push((mains(50.0), end, 2000));
    }
    // The steps of the finer run are as long as two of these rows.
    cases.push((mains(150.0), 300.0, 10_000));
    cases.push((mains(60.0), 50.0, 2000));
    for f in [150.0, 250.0, 350.0] {
        cases.push((mains(f), 20.0, 2000));
    }
    cases.push((fading.into(), 60.0, 2000));
    for (text, end, rows) in &cases {
        for (method, compare) in [
            (Method::Explicit, true),
            (Method::Implicit, true),
            (Method::Explicit, false),
        ] {
            // Without a finer run only the steps see a motion, and those of a slow state do not see a fast quantity.
            let beside = text.contains("u =");
            if beside && !compare {
                continue;
            }
            let run = done(&RunRequest {
                rows: *rows,
                method,
                compare,
                ..ask(text, &[], *end)
            });
            let gap = run.gap();
            assert!(!run.is_measured(), "{text}, {end}, {rows}: {gap:?}");
            assert!(gap.share > 0.05, "{text}, {end}, {rows}: {gap:?}");
            assert_eq!(gap.column, Some(usize::from(beside)));
        }
    }
    // A jump and a fast decay go one way, and so does a motion with rows enough.
    for (text, end) in [
        ("x' = -1000 x; x(0) = 1".to_string(), 2.0),
        ("x' = 1000(1 - x^2); x(0) = -0.5".into(), 2.0),
        ("x' = 1; x(0) = 0; u = tanh(1000(x - 7.003))".into(), 20.0),
        (first(12.5), 1.0),
        (mains(50.0), 0.5),
    ] {
        let run = done(&ask(&text, &[], end));
        // The engine calls the fast ones stiff, which is another reason.
        let stiff = run.counts().warnings > 0;
        assert!(run.is_followed(), "{text}: {:?}", run.gap());
        assert!(run.is_measured() != stiff, "{text}");
    }
}

/// Rows that all stand at the same place of a fast motion have the range of rounding. What is beside them is large
/// against that, and no pole.
#[test]
fn a_motion_that_looks_the_same_in_all_rows_is_no_pole() {
    for (quantity, end, rows) in [
        ("sin(2π 70 t)", 50.0, 1000),
        ("325 cos(2π 50 t)", 40.0, 2000),
        ("325 sin(2π 50 t)", 40.0, 2000),
        ("-cos(2π 100 t)", 20.0, 2000),
        ("2 + cos(2π 200 t)", 20.0, 2000),
        ("exp(sin(2π 300 t))", 20.0, 2000),
    ] {
        for (rate, compare) in [("-x/10", true), ("-x/10", false), ("0", true), ("1", true)] {
            let text = format!("x' = {rate}; x(0) = 1; u = {quantity}");
            let run = done(&RunRequest {
                rows,
                compare,
                ..ask(&text, &[], end)
            });
            let gap = run.gap();
            assert!(!run.is_measured() && !run.is_followed(), "{text}: {gap:?}");
            assert!(gap.share.is_finite(), "{text}: {gap:?}");
            assert_eq!(gap.column, Some(1), "{text}");
        }
    }
}

/// A row beside a pole gives a lowest or highest value of any size, and everything else is small against it.
#[test]
fn a_row_beside_a_pole_is_no_measured_range() {
    let pole = |k: u32, power: u32| format!("x' = 1; x(0) = 0; q = 1/(x - {k})^{power}");
    let mut cases: Vec<(String, f64)> = Vec::new();
    for k in 1..20 {
        cases.extend([(pole(k, 1), f64::from(k)), (pole(k, 2), f64::from(k))]);
    }
    cases.push(("x' = -x; x(0) = 1; q = 1/(t - 3.00003)".into(), 3.0));
    cases.push(("x' = -x; x(0) = 1; q = ln(abs(t - 5.0000001))".into(), 5.0));
    for (text, at) in &cases {
        let run = done(&ask(text, &[], 20.0));
        let (gap, missing) = (run.gap(), run.facts()[1].missing_at);
        println!("{text}: {gap:?} {missing} {:?}", run.facts()[1]);
        assert!(!run.is_measured(), "{text}: {:?}", run.facts()[1]);
        // In some rows the quantity has no number at all, in one of the runs or in both.
        assert!(gap.share > 0.01 || missing.is_finite(), "{text}: {gap:?}");
        if missing.is_finite() || gap.share.is_infinite() {
            let time = if missing.is_finite() { missing } else { gap.at };
            near(time, *at, 1e-4);
        }
        let differs = run.facts()[1].difference;
        assert!(differs.is_finite(), "{text}: {differs}");
    }
    // Corners, a smooth end and a fast decay have their lowest and highest values in rows as well.
    for text in [
        "x' = 1; x(0) = 0; q = abs(x - 11)",
        "x' = 1; x(0) = 0; q = sqrt(abs(x - 11))",
        "x' = 1; x(0) = 0; q = 1/(x + 0.01)",
        "x' = 1; x(0) = 0; q = exp(-1000 x)",
        "x'' = -x; x(0) = 1; x'(0) = 0; q = x^2",
        "x' = 1; x(0) = 0; q = 1/(1 + (x - 11)^2/0.01)",
    ] {
        let run = done(&ask(text, &[], 20.0));
        assert!(
            run.is_measured(),
            "{text}: {:?} {:?}",
            run.gap(),
            run.facts()
        );
    }
}

/// Without a comparison the run itself tells it, however its end is reached.
#[test]
fn a_run_without_a_finer_one_knows_its_rows_too() {
    let text = "x'' = -400000 x; x(0) = 1; x'(0) = 0";
    for system in [text.to_string(), format!("{text}; t <= 4")] {
        let run = done(&RunRequest {
            compare: false,
            ..ask(&system, &[], 5.0)
        });
        assert!(
            !run.is_followed() && run.gap().share > 0.05,
            "{:?}",
            run.gap()
        );
    }
    // A solution that leaves every scale and one that jumps within a row follow their lines.
    for text in ["y' = y^2; y(0) = 1", "x' = 1000(1 - x^2); x(0) = -0.5"] {
        let run = done(&ask(text, &[], 2.0));
        assert!(run.is_followed(), "{text}: {:?}", run.gap());
    }
}

/// The part that is run counts, and not how far it could have gone. Both runs had 4 steps.
#[test]
fn the_finer_run_is_made_for_the_part_that_is_run() {
    let fall = "y'' = -10; y(0) = 5; y'(0) = 0; y >= 0";
    let run = done(&ask(fall, &[], 1e5));
    near(last(&run)[0], 1.0, 1e-12);
    assert!(
        run.is_measured() && run.finer_counts().steps >= 5000,
        "{:?}",
        run.finer_counts()
    );
}

/// If the finer run never reaches the condition, it ends shortly behind the place where the run ended.
#[test]
fn a_condition_that_the_finer_run_does_not_meet_costs_no_endless_comparison() {
    // The steps of the run are so wide that the error carries x over the limit.
    let text = "x'' = -x; x(0) = 1; x'(0) = 0; x < 1.001";
    let run = done(&RunRequest {
        relative: 1e-2,
        absolute: 1e-2,
        rows: 20,
        ..ask(text, &[], 1e5)
    });
    assert!(
        run.ended() == Ended::Event && !run.is_measured(),
        "{:?}",
        run.counts()
    );
    let (end, finer) = (last(&run)[0], run.finer_counts());
    assert!(
        finer.time < 1.03 * end && finer.steps < 20_000,
        "{end} and {finer:?}"
    );
}

/// A run that ends up to some rows earlier or later than the finer one is compared at its end as well. x is the
/// time here, so its difference is at least the one of the two ends.
#[test]
fn ends_that_lie_rows_apart_are_compared() {
    let mut apart = 0;
    for speed in ["20", "31", "44", "57", "60", "73", "85", "91"] {
        let text =
            format!("x' = 1; x(0) = 0; y'' = -{speed}^2 y; y(0) = 1; y'(0) = 0; y >= 2x/3 - 1");
        let run = done(&RunRequest {
            relative: 1e-2,
            absolute: 1e-2,
            ..ask(&text, &[], 40.0)
        });
        let (end, other) = (last(&run)[0], run.finer_counts().time);
        if run.ended() != Ended::Event || (end - other).abs() > 0.01 * end {
            assert!(!run.is_measured());
            continue;
        }
        apart += ((end - other).abs() > run.facts()[0].high / 2000.0) as u32;
        let difference = run.facts()[0].difference;
        assert!(
            difference > 0.999 * (end - other).abs(),
            "{speed}: {end} and {other}, {difference:e}"
        );
    }
    assert!(apart >= 2, "{apart}");
}

/// A run that stands still agrees only with one that stands still. It missed an impulse that moves the finer one by
/// 0.0035, and called that one percent of 1000, or of 1.
#[test]
fn a_run_that_shows_no_change_agrees_with_no_other() {
    for start in ["1000", "0"] {
        let text = format!("x' = e^(-((t - 50.05)/0.002)^2); x(0) = {start}");
        let run = done(&ask(&text, &[], 100.0));
        let x = run.facts()[0];
        assert!(x.high - x.low < 1e-6 && x.difference > 0.003, "{x:?}");
        assert!(!run.is_measured() && run.agrees_until() < 51.0, "{start}");
    }
    // Nothing moves in both of them.
    let still = done(&ask("x' = 0; x(0) = 1000; y' = -y; y(0) = 0", &[], 100.0));
    assert!(still.is_measured() && still.largest_share() == 0.0);
}

/// The states agree within a few thousandths, and yet a quantity does not, near a pole or where only one of the runs
/// has a value. A conserved one has no range apart from its error and agrees.
#[test]
fn quantities_have_to_agree_too() {
    let quantity = |q: &str| {
        done(&RunRequest {
            relative: 1e-3,
            absolute: 1e-5,
            rows: 200,
            ..ask(&format!("{OSCILLATOR}; {q}"), &[], 20.0)
        })
    };
    for q in [
        "E = x'^2 + x^2",
        "E = x'^2 + x^2 - 1",
        "E = 1000 + x",
        "E = t",
        "E = x^3 - 3x",
    ] {
        let run = quantity(q);
        assert!(
            run.is_measured() && run.agrees_until() == 20.0,
            "{q}: {:?}",
            run.facts()[2]
        );
    }
    for q in [
        "E = 1/(x - 1.0003)",
        "E = ln(1.00001 - x)",
        "E = sqrt(0.9999 + x)",
    ] {
        let run = quantity(q);
        assert!(run.facts()[0].difference < 0.005, "{q}");
        assert!(
            !run.is_measured() && run.agrees_until() < 20.0,
            "{q}: {:?}",
            run.facts()[2]
        );
    }
}

// Rates, quantities and facts --------------------------------------------------------------------------------

#[test]
fn rates_are_the_derivatives_of_all_columns() {
    let text = "x'' = -x; x(0) = 1; x'(0) = 0; E = x'^2/2 + x^2/2; u = t x; w = 3t";
    let plain = done(&ask(text, &[], 20.0));
    let run = done(&RunRequest {
        rates: true,
        ..ask(text, &[], 20.0)
    });
    assert_eq!((plain.width(), run.width()), (6, 11));
    for (a, b) in rows(&plain).zip(rows(&run)) {
        assert_eq!(a, &b[..6]);
        let (t, x, v) = (b[0], b[1], b[2]);
        assert_eq!(b[6..8], [v, -x]);
        near(b[8], 0.0, 1e-15);
        near(b[9], x + t * v, 1e-14);
        assert_eq!(b[10], 3.0);
    }
    assert_eq!(format!("{:?}", plain.facts()), format!("{:?}", run.facts()));
}

/// A quantity without a value in one row keeps its facts from the others, and the run is a Preview.
#[test]
fn a_quantity_without_a_value_is_no_measured_result() {
    // No row lies at x = 1, where rounding decides whether s has a value.
    let run = done(&RunRequest {
        rows: 1999,
        ..ask("x' = 1; x(0) = 0; q = 1/x; s = sqrt(x - 1)", &[], 2.0)
    });
    let [x, q, s] = run.facts() else { panic!() };
    assert!(x.difference < 1e-9 && !run.is_measured() && run.agrees_until() == 2.0);
    assert!(q.first == f64::INFINITY && (q.low - 0.5).abs() < 1e-9 && q.change.is_nan());
    assert!(s.first.is_nan() && s.low < 0.05 && (s.high - 1.0).abs() < 1e-9 && s.change.is_nan());
    assert!(x.missing_at.is_nan() && q.missing_at == 0.0 && s.missing_at == 0.0);
    // The first time without a value is known, also if it lies between two rows.
    let run = done(&ask("x' = -1; x(0) = 1; l = ln x", &[], 3.0));
    near(run.facts()[1].missing_at, 1.0, 0.002);
    assert!(!run.is_measured() && run.agrees_until() == 3.0);
}

// Behaviour --------------------------------------------------------------------------------------------------

/// Small and large pieces of work give the same bits.
#[test]
fn the_division_of_the_work_changes_nothing() {
    let throw = [("g", 10.0), ("k", 0.1), ("x'(0)", 3.0), ("y'(0)", 5.0)];
    for request in [
        RunRequest {
            rates: true,
            ..ask(THROW, &throw, 10.0)
        },
        ask(LORENZ, &CHAOS, 30.0),
        RunRequest {
            method: Method::Implicit,
            ..ask(PENDULUM, &[("g", 9.81), ("l", 1.0)], 5.0)
        },
        ask("y' = y^2; y(0) = 1", &[], 2.0),
        ask(DOMAIN, &[], 3.0),
    ] {
        let by = |evaluations: u64| {
            let mut run = Run::open(&request, &[]).unwrap();
            let (mut pieces, mut share) = (1, 0.0);
            while !run.work(evaluations).unwrap() {
                assert!(
                    run.share() >= share && run.share() <= 1.0,
                    "{} after {share}",
                    run.share()
                );
                (pieces, share) = (pieces + 1, run.share());
            }
            (everything(&run), pieces)
        };
        let (whole, one) = by(u64::MAX);
        let (small, many) = by(1);
        let (middle, _) = by(7000);
        assert!(one < 3 && many > 1000, "{one} {many}");
        assert!(whole == small && whole == middle, "{}", request.system);
    }
}

/// A run with its numbers in a packed request.
fn packed(request: &RunRequest) -> Vec<u8> {
    let flags = request.compare as u32
        | (request.rates as u32) << 1
        | ((request.method == Method::Implicit) as u32) << 2
        | (request.always as u32) << 3;
    let names: String = request.names.iter().map(|n| format!("{n}\n")).collect();
    let mut out = Vec::new();
    for word in [
        21,
        request.rows,
        flags,
        request.names.len() as u32,
        0,
        0,
        (request.memory_limit >> 20) as u32,
        names.len() as u32,
        1000,
        0,
    ] {
        out.extend(word.to_le_bytes());
    }
    for number in [
        request.end,
        request.relative,
        request.absolute,
        request.longest,
        0.0,
        0.0,
    ]
    .iter()
    .chain(&request.values)
    {
        out.extend(number.to_le_bytes());
    }
    out.extend(names.as_bytes());
    out.extend(request.system.as_bytes());
    out
}

/// Saved in the middle and continued, every run ends with the bits of the one that was not interrupted.
#[test]
fn a_saved_run_goes_on_with_the_same_bits() {
    let throw = [("g", 10.0), ("k", 0.1), ("x'(0)", 3.0), ("y'(0)", 5.0)];
    for request in [
        RunRequest {
            rates: true,
            ..ask(THROW, &throw, 10.0)
        },
        ask(LORENZ, &CHAOS, 20.0),
        RunRequest {
            method: Method::Implicit,
            rows: 300,
            ..ask(PENDULUM, &[("g", 9.81), ("l", 1.0)], 5.0)
        },
        ask("y' = y^2; y(0) = 1", &[], 2.0),
        ask("y'' = -10; y >= 0; y(0) = 0; y'(0) = -1", &[], 2.0),
        ask(DOMAIN, &[], 3.0),
        ask("x' = x; x(0) = 1", &[], 800.0),
    ] {
        let bytes = packed(&request);
        let whole = everything(&done(&request));
        let mut phases = Vec::new();
        for pieces in [0, 1, 2, 3, 5, 8, 13, 21, 50, 2000] {
            let mut run = Run::open(&request, &bytes).unwrap();
            for _ in 0..pieces {
                run.work(3000).unwrap();
            }
            phases.push(run.phase());
            let before = run.is_measured();
            let saved = run.save().unwrap();
            let mut again = Run::restore(&saved).unwrap();
            // Nobody can make a run Measured by editing a file: the comparison is done anew.
            assert!(
                !again.is_measured()
                    && (before
                        || again.phase() <= Phase::Comparing
                        || again.ended() != Ended::Finished)
            );
            assert!(again.rows().len() <= run.rows().len());
            for run in [&mut run, &mut again] {
                while !run.work(100_000).unwrap() {}
                assert!(
                    everything(run) == whole,
                    "{} after {pieces} pieces",
                    request.system
                );
            }
        }
        assert!(phases.contains(&Phase::Done), "{phases:?}");
    }
}

/// 2,000 rows of four states take about 80 kB.
#[test]
fn damaged_and_foreign_runs_are_refused() {
    let throw = [("g", 10.0), ("k", 0.1), ("x'(0)", 3.0), ("y'(0)", 5.0)];
    let request = ask(THROW, &throw, 10.0);
    let mut run = Run::open(&request, &packed(&request)).unwrap();
    while !run.work(100_000).unwrap() {}
    let saved = run.save().unwrap();
    assert!((80_000..90_000).contains(&saved.len()), "{}", saved.len());
    let refused = |bytes: &[u8], words: &str| {
        let e = Run::restore(bytes).unwrap_err();
        assert!(
            e.kind == ErrorKind::Saved && e.message.contains(words),
            "{}",
            e.message
        );
    };
    for i in (0..saved.len()).step_by(997) {
        let mut harmed = saved.clone();
        harmed[i] ^= 4;
        refused(&harmed, "damaged");
    }
    for length in (0..40).chain([saved.len() / 2, saved.len() - 1]) {
        refused(&saved[..length], "damaged");
    }
    // With a good checksum, too: another version, and changes inside.
    let signed = |change: &dyn Fn(&mut Vec<u8>)| {
        let mut body = saved[..saved.len() - 8].to_vec();
        change(&mut body);
        let sum = body.iter().fold(0xcbf2_9ce4_8422_2325u64, |s, b| {
            (s ^ u64::from(*b)).wrapping_mul(0x0000_0100_0000_01b3)
        });
        body.extend(sum.to_le_bytes());
        body
    };
    Run::restore(&signed(&|_| {})).unwrap();
    refused(&signed(&|b| b[12] = b'9'), "another version or system");
    refused(&signed(&|b| b.truncate(b.len() - 3)), "damaged");
    refused(&signed(&|b| b.extend([1, 2, 3])), "damaged");
    // The distance of the rows, at the end: none, negative, and far too small.
    let interval = |v: f64| {
        move |b: &mut Vec<u8>| {
            let at = b.len() - 16;
            b[at..at + 8].copy_from_slice(&v.to_le_bytes());
        }
    };
    for v in [0.0, -1.0, f64::NAN, 1e9] {
        refused(&signed(&interval(v)), "damaged");
    }
    let mut seed = 1u64;
    for _ in 0..2000 {
        seed = seed
            .wrapping_mul(6364136223846793005)
            .wrapping_add(1442695040888963407);
        // Whatever is changed: an error or a run, and no panic.
        let harmed = signed(&|b| {
            let at = (seed >> 20) as usize % b.len();
            b[at] = (seed >> 50) as u8;
        });
        if let Ok(mut run) = Run::restore(&harmed) {
            let _ = run.work(50_000);
        }
    }
}

/// A file can be edited. Rows of one system must not be shown beside the formulas of another one.
#[test]
fn a_saved_run_belongs_to_its_request() {
    let letters = [("k", 4.0), ("x'(0)", 0.0)];
    let text = "x'' = -k x\nx(0) = 1\nE = x'^2/2 + k x^2/2";
    let request = ask(text, &letters, 20.0);
    let mut run = Run::open(&request, &packed(&request)).unwrap();
    while !run.work(100_000).unwrap() {}
    let saved = run.save().unwrap();
    let restore = |wanted: &RunRequest| Run::restore_for(&saved, Some(&packed(wanted)));
    // Spaces, empty lines, the order of the letters and superfluous ones change no row.
    let same = RunRequest {
        names: vec!["x'(0)", "old", "k"],
        values: vec![0.0, 7.0, 4.0],
        ..ask("x''  = -k x\n\n x(0)=1\nE = x'^2/2 + k x^2/2\n", &[], 20.0)
    };
    let mut again = restore(&same).unwrap();
    while !again.work(100_000).unwrap() {}
    assert!(everything(&again) == everything(&run) && again.is_measured());
    // What is compared is said by the request.
    let mut alone = restore(&RunRequest {
        compare: false,
        ..request.clone()
    })
    .unwrap();
    assert!(alone.work(1).unwrap() && !alone.is_measured());
    for other in [
        ask(&text.replace("-k", "-2k"), &letters, 20.0),
        ask(&text.replace("= 1", "= 2"), &letters, 20.0),
        ask(&text.replace("E =", "F ="), &letters, 20.0),
        ask(&format!("{text}\nx < 9"), &letters, 20.0),
        ask(text, &[("k", 4.5), ("x'(0)", 0.0)], 20.0),
        ask(text, &letters, 21.0),
        RunRequest {
            rows: 1999,
            ..request.clone()
        },
        RunRequest {
            relative: 1e-7,
            ..request.clone()
        },
        RunRequest {
            method: Method::Implicit,
            ..request.clone()
        },
        RunRequest {
            rates: true,
            ..request.clone()
        },
    ] {
        let e = restore(&other).unwrap_err();
        assert_eq!(
            (e.kind, e.message.as_str()),
            (
                ErrorKind::Saved,
                "The saved run belongs to another system or to other values."
            ),
            "{other:?}"
        );
    }
    let mut packed_both = [words(&[26, saved.len() as u32]), saved.clone()].concat();
    packed_both.extend(packed(&request));
    let _alone = crate::alone();
    let bytes = answer(&packed_both);
    assert_eq!((word(&bytes, 1), bytes.len()), (0, 96));
    answer(&words(&[23, word(&bytes, 2)]));
    packed_both.truncate(packed_both.len() - 1);
    assert_eq!(word(&answer(&packed_both), 1), ErrorKind::Saved as u32);
}

#[test]
fn a_run_that_is_too_large_is_not_saved() {
    let many: String = (0..20)
        .map(|i| format!("x_{i}' = -x_{i}; x_{i}(0) = 1\n"))
        .collect();
    let request = RunRequest {
        rows: 20_000,
        ..ask(&many, &[], 1.0)
    };
    let mut run = done(&request);
    let e = run.save().unwrap_err();
    assert_eq!(
        (e.kind, e.message.as_str()),
        (ErrorKind::Memory, "This run is too large to be saved.")
    );
}

#[test]
fn every_limit_of_a_request_holds_exactly() {
    let base = ask("x' = a x", &[("a", -1.0), ("x(0)", 1.0)], 1.0);
    let kind = |request: RunRequest| Run::open(&request, &[]).err().map(|e| e.kind);
    for (change, expected) in [
        (
            RunRequest {
                rows: 2,
                ..base.clone()
            },
            None,
        ),
        (
            RunRequest {
                rows: 1,
                ..base.clone()
            },
            Some(ErrorKind::Depth),
        ),
        (
            RunRequest {
                rows: 20_000,
                ..base.clone()
            },
            None,
        ),
        (
            RunRequest {
                rows: 20_001,
                ..base.clone()
            },
            Some(ErrorKind::Depth),
        ),
        (
            RunRequest {
                relative: 1e-11,
                ..base.clone()
            },
            None,
        ),
        (
            RunRequest {
                relative: 9.9e-12,
                ..base.clone()
            },
            Some(ErrorKind::Depth),
        ),
        (
            RunRequest {
                relative: 1e-2,
                ..base.clone()
            },
            None,
        ),
        (
            RunRequest {
                relative: 0.011,
                ..base.clone()
            },
            Some(ErrorKind::Depth),
        ),
        (
            RunRequest {
                relative: f64::NAN,
                ..base.clone()
            },
            Some(ErrorKind::Depth),
        ),
        (
            RunRequest {
                absolute: 5e-324,
                ..base.clone()
            },
            None,
        ),
        (
            RunRequest {
                absolute: 0.0,
                ..base.clone()
            },
            Some(ErrorKind::Depth),
        ),
        (
            RunRequest {
                longest: -1.0,
                ..base.clone()
            },
            Some(ErrorKind::Depth),
        ),
        (
            RunRequest {
                longest: f64::INFINITY,
                ..base.clone()
            },
            Some(ErrorKind::Depth),
        ),
        (
            RunRequest {
                end: 0.0,
                ..base.clone()
            },
            Some(ErrorKind::View),
        ),
        // The distance of the rows would be 0, which means no rows.
        (
            RunRequest {
                end: 5e-324,
                ..base.clone()
            },
            Some(ErrorKind::View),
        ),
        (
            RunRequest {
                end: 1e-300,
                ..base.clone()
            },
            None,
        ),
        (
            RunRequest {
                end: f64::NAN,
                ..base.clone()
            },
            Some(ErrorKind::View),
        ),
        (
            RunRequest {
                end: f64::INFINITY,
                ..base.clone()
            },
            Some(ErrorKind::View),
        ),
        (
            RunRequest {
                values: vec![-1.0],
                ..base.clone()
            },
            Some(ErrorKind::Parameter),
        ),
        (
            RunRequest {
                values: vec![f64::NAN, 1.0],
                ..base.clone()
            },
            Some(ErrorKind::Parameter),
        ),
        (
            RunRequest {
                system: "x' = a x; x(0) = 1/(a + 1)",
                ..base.clone()
            },
            Some(ErrorKind::Start),
        ),
        (
            RunRequest {
                system: "x' = x; x(1000000) = 1",
                end: 1_000_000.1,
                ..base.clone()
            },
            Some(ErrorKind::View),
        ),
        (
            RunRequest {
                system: "x' = x; x(1000000) = 1",
                end: 1_000_100.0,
                ..base.clone()
            },
            None,
        ),
        (
            RunRequest {
                system: "x = 3",
                ..base.clone()
            },
            Some(ErrorKind::System),
        ),
    ] {
        assert_eq!(kind(change.clone()), expected, "{change:?}");
    }
    let e = Run::open(
        &RunRequest {
            memory_limit: 1 << 20,
            ..base.clone()
        },
        &[],
    )
    .unwrap_err();
    let needed = u64::from(e.megabytes.unwrap());
    assert_eq!(e.kind, ErrorKind::Memory);
    assert_eq!(
        kind(RunRequest {
            memory_limit: (needed - 1) << 20,
            ..base.clone()
        }),
        Some(ErrorKind::Memory)
    );
    assert_eq!(
        kind(RunRequest {
            memory_limit: needed << 20,
            ..base.clone()
        }),
        None
    );
    let e = Run::open(
        &RunRequest {
            system: "x' = a x\nx(0) = 1/(a + 1)",
            ..base
        },
        &[],
    )
    .unwrap_err();
    assert_eq!(
        (e.message.as_str(), e.line, e.position),
        ("The start value of x is not a number.", Some(1), Some(9))
    );
}

/// Far from 0 the times of the rows are rounded, and still no row is doubled or lost.
#[test]
fn rows_far_from_zero_are_complete() {
    for (from, length, rows_wanted) in [(1e6, 50.0, 20_000), (-3e5, 11.0, 19_997), (0.1, 0.7, 7)] {
        let text = format!("x' = 1; x({from}) = 0");
        let run = done(&RunRequest {
            rows: rows_wanted,
            ..ask(&text, &[], from + length)
        });
        assert_eq!(rows(&run).count(), rows_wanted as usize + 1);
        assert!(run.is_measured() && last(&run)[0] == from + length);
        let stopped = format!("{text}; x <= {}", length / 3.0);
        let run = done(&RunRequest {
            rows: rows_wanted,
            ..ask(&stopped, &[], from + length)
        });
        assert_eq!(
            (rows(&run).count(), run.ended()),
            (rows_wanted as usize + 1, Ended::Event)
        );
    }
}

// Packed requests ----------------------------------------------------------------------------------------------

/// Only a few runs can be open, for all tests of this file together.
fn alone() -> MutexGuard<'static, ()> {
    static ONE: Mutex<()> = Mutex::new(());
    ONE.lock().unwrap_or_else(PoisonError::into_inner)
}

fn word(bytes: &[u8], i: usize) -> u32 {
    u32::from_le_bytes(bytes[4 * i..4 * i + 4].try_into().unwrap())
}

fn number(bytes: &[u8], at: usize) -> f64 {
    f64::from_le_bytes(bytes[at..at + 8].try_into().unwrap())
}

fn words(list: &[u32]) -> Vec<u8> {
    list.iter().flat_map(|w| w.to_le_bytes()).collect()
}

fn more(run: u32, first: u32, most: u32, thousands: u32) -> Vec<u8> {
    words(&[22, run, first, most, thousands, 0, 0, 0])
}

fn open(request: &RunRequest) -> u32 {
    let bytes = answer(&packed(request));
    assert_eq!(
        (word(&bytes, 0), word(&bytes, 1)),
        (LAYOUT, 0),
        "{}",
        String::from_utf8_lossy(&bytes[8..])
    );
    word(&bytes, 2)
}

#[test]
fn a_run_through_packed_requests() {
    let _alone = alone();
    let request = RunRequest {
        rates: true,
        ..ask(KEPLER, &[], 20.0)
    };
    let opened = answer(&packed(&request));
    assert_eq!(opened.len(), 96);
    assert_eq!(
        [3, 4, 5, 6, 7, 8, 9].map(|i| word(&opened, i)),
        [0, 4, 3, 7, 0, 0, 0]
    );
    assert_eq!(
        [
            number(&opened, 40),
            number(&opened, 48),
            number(&opened, 56),
            number(&opened, 88)
        ],
        [0.0, 20.0, 0.01, 6.0]
    );
    assert!(number(&opened, 64).is_nan() && number(&opened, 72) > 1e5 && number(&opened, 80) > 1e5);
    let run = word(&opened, 2);

    // Nothing happens before the page asks for it.
    let part = answer(&more(run, 0, 0, 0));
    assert_eq!(
        [2, 3, 6, 7, 8, 9, 10, 11, 12].map(|i| word(&part, i)),
        [0, 1, 0, 0, 0, 15, 7, 0, 0]
    );
    let (mut table, mut parts) = (Vec::new(), 0);
    let end = loop {
        let part = answer(&more(run, (table.len() / 15) as u32, 700, 20));
        assert_eq!(part.len(), 224 + 72 * 7 + 8 * 15 * word(&part, 8) as usize);
        assert!(word(&part, 8) <= 700);
        assert_eq!(word(&part, 7) as usize, table.len() / 15);
        table
            .extend((0..15 * word(&part, 8) as usize).map(|i| number(&part, 224 + 72 * 7 + 8 * i)));
        parts += 1;
        if word(&part, 11) & 1 != 0 && word(&part, 6) as usize == table.len() / 15 {
            break part;
        }
    };
    let direct = done(&request);
    assert!(table == direct.rows() && parts > 5, "{parts}");
    assert_eq!(
        [2, 3, 4, 5, 6, 11, 12].map(|i| word(&end, i)),
        [1, 3, 0, 0, 2001, 1 | 2, 0]
    );
    let numbers = [0, 1, 3, 4, 5, 6, 7, 9].map(|i| number(&end, 64 + 8 * i));
    assert_eq!(
        numbers,
        [1.0, 20.0, f64::INFINITY, 20.0, 20.0, 20.0, 20.0, 0.01]
    );
    assert_eq!(number(&end, 64 + 64), direct.largest_share());
    let counts = |at: usize| u64::from_le_bytes(end[at..at + 8].try_into().unwrap());
    assert_eq!(
        [counts(160), counts(176), counts(192)],
        [
            direct.counts().steps,
            direct.counts().evaluations,
            direct.finer_counts().steps
        ]
    );
    let energy = direct.facts()[5];
    assert_eq!(
        (
            number(&end, 224 + 72 * 5 + 32),
            number(&end, 224 + 72 * 5 + 48)
        ),
        (energy.change, energy.difference)
    );
    // Rows can be read again, and beyond the end there are none.
    assert_eq!(word(&answer(&more(run, 5000, 0, 0)), 8), 0);
    assert_eq!(number(&answer(&more(run, 100, 1, 0)), 224 + 72 * 7), 1.0);

    let saved = answer(&words(&[25, run]));
    assert_eq!(word(&saved, 2) as usize, saved.len() - 16);
    let restored = answer(&[&words(&[26, word(&saved, 2)]), &saved[16..]].concat());
    assert_eq!(restored.len(), 96);
    let again = word(&restored, 2);
    assert_ne!(again, run);
    assert_eq!(
        answer(&more(again, 0, 0, 1_000_000)),
        answer(&more(run, 0, 0, 1_000_000))
    );
    for number in [run, run, again] {
        assert_eq!(answer(&words(&[23, number])), words(&[LAYOUT, 0]));
    }
    assert_eq!(word(&answer(&more(run, 0, 0, 1)), 1), ErrorKind::Run as u32);
}

/// Giving up a request loses nothing that was computed, and the next one goes on.
#[test]
fn a_withdrawn_request_loses_nothing() {
    let _alone = alone();
    let request = RunRequest {
        longest: 0.0002,
        ..ask(LORENZ, &CHAOS, 20.0)
    };
    let run = open(&request);
    for most in 1..8 {
        let asked = std::cell::Cell::new(0);
        let stopped = || {
            asked.set(asked.get() + 1);
            asked.get() > most
        };
        assert_eq!(
            answer_unless(&more(run, 0, 0, 1_000_000), &stopped, &|_| {}),
            None,
            "{most}"
        );
    }
    let reported = std::cell::RefCell::new(vec![0.0]);
    let whole = answer_unless(&more(run, 0, 0, 1_000_000), &|| false, &|share| {
        reported.borrow_mut().push(share)
    })
    .unwrap();
    assert!(reported.borrow().is_sorted());
    let rows: Vec<f64> = (0..word(&whole, 8) as usize * 4)
        .map(|i| number(&whole, 224 + 72 * 3 + 8 * i))
        .collect();
    assert!(rows == done(&request).rows());
    answer(&words(&[23, run]));
}

/// The fifth run closes the one that was not used for the longest time.
#[test]
fn four_runs_are_open_at_most() {
    let _alone = alone();
    let request = ask(OSCILLATOR, &[], 20.0);
    let runs: Vec<u32> = (0..4).map(|_| open(&request)).collect();
    let is_open = |run: u32| word(&answer(&more(run, 0, 1, 0)), 1) == 0;
    assert!(runs.iter().all(|r| is_open(*r)));
    assert!(is_open(runs[0]));
    let fifth = open(&request);
    assert_eq!(
        runs.iter().map(|r| is_open(*r)).collect::<Vec<_>>(),
        [true, false, true, true]
    );
    for run in runs.into_iter().chain([fifth]) {
        answer(&words(&[23, run]));
    }
    assert!(!is_open(fifth));
}

/// x' = y, y' = -x turns clockwise.
#[test]
fn arrows_are_the_rates_in_the_middle_of_cells() {
    let text = "x' = y; y' = -x; x(0) = 1";
    let request = ArrowsRequest {
        system: text,
        names: vec![],
        values: vec![],
        time: 0.0,
        across: Some(0),
        upwards: 1,
        state: vec![0.0, 0.0],
        view: View {
            x_min: -1.0,
            x_max: 1.0,
            y_min: -1.0,
            y_max: 1.0,
        },
        columns: 2,
        rows: 2,
    };
    let found = arrows(&request).unwrap();
    assert_eq!(found.rates, [-0.5, 0.5, -0.5, -0.5, 0.5, 0.5, 0.5, -0.5]);
    assert_eq!((found.undefined, found.uses_library), (0, false));
    // Slopes over x, and a place without a value.
    let slopes = ArrowsRequest {
        system: "y' = x + ln y",
        across: None,
        upwards: 0,
        state: vec![0.0],
        ..request.clone()
    };
    let found = arrows(&slopes).unwrap();
    assert!(
        found.rates[..4].iter().all(|v| v.is_nan()) && found.undefined == 2 && found.uses_library
    );
    assert_eq!(
        found.rates[4..],
        [
            1.0,
            (-0.5 + 0.5f64.ln()) as f32,
            1.0,
            (0.5 + 0.5f64.ln()) as f32
        ]
    );
    let kind = |r: ArrowsRequest| arrows(&r).unwrap_err().kind;
    assert_eq!(
        kind(ArrowsRequest {
            columns: 101,
            ..request.clone()
        }),
        ErrorKind::Depth
    );
    assert_eq!(
        kind(ArrowsRequest {
            rows: 1,
            ..request.clone()
        }),
        ErrorKind::Depth
    );
    assert_eq!(
        kind(ArrowsRequest {
            across: Some(1),
            ..request.clone()
        }),
        ErrorKind::Internal
    );
    assert_eq!(
        kind(ArrowsRequest {
            upwards: 2,
            ..request.clone()
        }),
        ErrorKind::Internal
    );
    assert_eq!(
        kind(ArrowsRequest {
            state: vec![0.0],
            ..request.clone()
        }),
        ErrorKind::Internal
    );
    assert_eq!(
        kind(ArrowsRequest {
            system: "x' = y; y' = -a x",
            ..request.clone()
        }),
        ErrorKind::Parameter
    );
    assert_eq!(
        kind(ArrowsRequest {
            view: View {
                x_min: 1.0,
                ..request.view
            },
            ..request.clone()
        }),
        ErrorKind::View
    );

    let mut packed = words(&[24, 2, 2, 1, 0, 1, 2, 2]);
    for v in [0.0, -1.0, 1.0, -1.0, 1.0, 0.0, 0.0, 1.0] {
        packed.extend(f64::to_le_bytes(v));
    }
    packed.extend(b"a\nx' = a y; y' = -x");
    let bytes = answer(&packed);
    assert_eq!(
        (0..6).map(|i| word(&bytes, i)).collect::<Vec<_>>(),
        [LAYOUT, 0, 2, 2, 0, 0]
    );
    let rates: Vec<f32> = bytes[24..]
        .as_chunks::<4>()
        .0
        .iter()
        .map(|b| f32::from_le_bytes(*b))
        .collect();
    assert_eq!(rates, [-0.5, 0.5, -0.5, -0.5, 0.5, 0.5, 0.5, -0.5]);
}

/// Requests that are cut anywhere or have random words in the head end in an error, or in a run.
#[test]
fn damaged_requests_never_panic() {
    let _alone = alone();
    let open = packed(&ask(
        THROW,
        &[("g", 10.0), ("k", 0.1), ("x'(0)", 3.0), ("y'(0)", 5.0)],
        1.0,
    ));
    let mut field = [words(&[24, 5, 5, 0, 0, 1, 2, 0]), vec![0; 56]].concat();
    field.extend(b"x' = y; y' = -x");
    let mut read = words(&[20, 0, 0, 0, 0, 0, 0, 0]);
    read.extend(b"x' = -x");
    let saved = [words(&[26, 3]), vec![1, 2, 3]].concat();
    let all = [
        open,
        field,
        read,
        saved,
        more(1, 0, 0, 1),
        words(&[23, 1]),
        words(&[25, 1]),
    ];
    for request in &all {
        for length in 0..=request.len() {
            assert!(answer(&request[..length]).len() >= 8);
        }
    }
    let mut seed = 7u64;
    let mut next = || {
        seed ^= seed << 13;
        seed ^= seed >> 7;
        seed ^= seed << 17;
        seed
    };
    for i in 0..10_000 {
        let mut request = all[i % all.len()].clone();
        for _ in 0..1 + next() % 3 {
            let places = request.len().min(88) / 4;
            let at = 4 * (1 + next() as usize % (places - 1));
            let value = match next() % 4 {
                0 => next() as u32,
                1 => (next() % 9) as u32,
                2 => u32::MAX,
                _ => 1 << (next() % 32),
            };
            // A budget of hours is allowed, but not for a test.
            if !(request[0] == 22 && at == 16) {
                request[at..at + 4].copy_from_slice(&value.to_le_bytes());
            }
        }
        assert!(answer(&request).len() >= 8);
    }
    // Words that are kept free for fields.
    for i in [4, 5, 9] {
        let mut request = all[0].clone();
        request[4 * i] = 1;
        assert_eq!(word(&answer(&request), 1), ErrorKind::Internal as u32);
    }
}
