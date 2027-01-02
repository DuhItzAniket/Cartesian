//! The engine behind the safe interface. What the application makes of it is tested in `bridge/tests/run.rs`.

use abscissa::{Tape, parse_expr};
use cartesian_shapes::Refusal;
use cartesian_shapes::simulation::{Control, Ended, Method, Ode, Simulation};

const CONTROL: Control = Control {
    method: Method::Explicit,
    relative: 1e-10,
    absolute: 1e-10,
    longest: 0.0,
    interval: 0.0,
};

fn tapes(texts: &[&str], names: &[&str]) -> Vec<Tape> {
    let compile = |text: &&str| Tape::compile(&parse_expr(text).unwrap(), names);
    texts.iter().map(compile).collect()
}

/// x' = v, v' = -k x from (1, 0).
fn oscillator<'a>(rates: &'a [Tape], conditions: &'a [Tape], to: f64) -> Ode<'a> {
    Ode {
        rates,
        start: &[1.0, 0.0],
        parameters: &[1.0],
        conditions,
        from: 0.0,
        to,
    }
}

const NAMES: [&str; 4] = ["t", "x", "v", "k"];

#[test]
fn both_methods_reproduce_an_oscillation() {
    let rates = tapes(&["v", "-k*x"], &NAMES);
    for method in [Method::Explicit, Method::Implicit] {
        let control = Control { method, ..CONTROL };
        let mut sim = Simulation::ode(&oscillator(&rates, &[], 10.0), &control).unwrap();
        let mut rows = Vec::new();
        assert_eq!(sim.run(u64::MAX, &mut rows), Ok(Ended::Finished));
        let (end, progress) = (sim.state().unwrap(), sim.progress());
        let error = (end[0] - 10f64.cos()).hypot(end[1] + 10f64.sin());
        assert!(error < 1e-8, "{method:?}: {error:e}");
        assert!(rows.is_empty() && sim.time() == 10.0 && sim.warnings() == 0);
        assert!(progress.steps > 10 && progress.evaluations > progress.steps);
    }
}

/// Small pieces, a full buffer, and saving in the middle change no bit.
#[test]
fn a_run_can_be_divided_and_continued() {
    let rates = tapes(&["v", "-k*x"], &NAMES);
    // 400,001 rows of 24 bytes do not fit into the buffer of the engine.
    let control = Control {
        interval: 20.0 / 400_000.0,
        ..CONTROL
    };
    let system = oscillator(&rates, &[], 20.0);
    let mut whole = Vec::new();
    let mut sim = Simulation::ode(&system, &control).unwrap();
    assert_eq!(sim.run(u64::MAX, &mut whole), Ok(Ended::Not));
    assert!(
        whole.len() < 3 * 400_001,
        "the buffer was full before the end"
    );
    while sim.run(u64::MAX, &mut whole).unwrap() == Ended::Not {}
    assert_eq!(whole.len(), 3 * 400_001);

    let (mut rows, mut pieces) = (Vec::new(), 0);
    let mut sim = Simulation::ode(&system, &control).unwrap();
    while sim.run(7, &mut rows).unwrap() == Ended::Not {
        pieces += 1;
        let saved = sim.save().unwrap();
        sim = Simulation::ode(&system, &control).unwrap();
        sim.load(&saved).unwrap();
    }
    assert!(pieces > 10 && rows == whole);

    // Another tolerance, and a damaged byte.
    let mut saved = sim.save().unwrap();
    let other = Control {
        relative: 1e-9,
        ..control
    };
    let mut foreign = Simulation::ode(&system, &other).unwrap();
    assert!(matches!(foreign.load(&saved), Err(Refusal::Invalid(_))));
    saved[200] ^= 1;
    assert!(matches!(sim.load(&saved), Err(Refusal::Invalid(_))));
    assert_eq!(sim.time(), 20.0, "a refused state changes nothing");
}

#[test]
fn a_condition_ends_the_run() {
    let rates = tapes(&["v", "-k*x"], &NAMES);
    let conditions = tapes(&["x"], &NAMES);
    let mut sim = Simulation::ode(&oscillator(&rates, &conditions, 10.0), &CONTROL).unwrap();
    assert_eq!(sim.run(u64::MAX, &mut Vec::new()), Ok(Ended::Event));
    assert!((sim.time() - std::f64::consts::FRAC_PI_2).abs() < 1e-8);
}

#[test]
fn faults_are_refused_with_a_reason() {
    let rates = tapes(&["v", "-k*x"], &NAMES);
    let refused = |system: &Ode, control: &Control| match Simulation::ode(system, control) {
        Err(Refusal::Invalid(reason)) => reason,
        other => panic!("{other:?}"),
    };
    let system = oscillator(&rates, &[], 10.0);
    // These need an exception inside the engine.
    let control = Control {
        relative: -1.0,
        ..CONTROL
    };
    assert!(refused(&system, &control).contains("relative tolerance"));
    let endless = Ode {
        to: f64::INFINITY,
        ..system
    };
    assert!(refused(&endless, &CONTROL).contains("finite"));
    let short = Ode {
        start: &[1.0],
        ..system
    };
    assert!(refused(&short, &CONTROL).contains("one start value"));
}

#[test]
fn failures_are_told_apart() {
    let ends = |rate: &str, start: f64| {
        let rates = tapes(&[rate], &["t", "x"]);
        let system = Ode {
            rates: &rates,
            start: &[start],
            parameters: &[],
            conditions: &[],
            from: 0.0,
            to: 2.0,
        };
        let mut sim = Simulation::ode(&system, &CONTROL).unwrap();
        (sim.run(u64::MAX, &mut Vec::new()).unwrap(), sim.time())
    };
    let (end, time) = ends("x*x", 1.0);
    assert!(end == Ended::BlowUp && (time - 1.0).abs() < 1e-6, "{time}");
    let (end, time) = ends("-1/x", 1.0);
    assert!(
        end == Ended::StepTooSmall && (time - 0.5).abs() < 1e-5,
        "{time}"
    );
    assert_eq!(ends("ln(-x)", 1.0), (Ended::Undefined, 0.0));
}
