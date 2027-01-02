use std::cell::Cell;

use cartesian_shapes::Refusal;
use cartesian_shapes::laws::{Found, Pairs, search, signs, source};

/// Volume and pressure of Boyle (1662).
fn boyle() -> (Vec<f64>, Vec<f64>) {
    let volume = (0..13)
        .map(|i| f64::from(48 - 2 * i))
        .chain((12..24).rev().map(f64::from));
    let pressure = vec![
        29.125, 30.5625, 31.9375, 33.5, 35.3125, 37.0, 39.3125, 41.625, 44.1875, 47.0625, 50.3125,
        54.3125, 58.8125, 61.3125, 64.0625, 67.0625, 70.6875, 74.125, 77.875, 82.75, 87.875,
        93.0625, 100.4375, 107.8125, 117.5625,
    ];
    (volume.collect(), pressure)
}

fn find(x: &[f64], y: &[f64], sigma: Option<&[f64]>) -> Result<Found, Refusal> {
    let pairs = Pairs { x, y, sigma };
    search(&pairs, 3, &|| false, &|_| {}).map(|found| found.expect("nobody stops it"))
}

/// The build of the application carries the engine for laws with its statistics, on this system.
#[test]
fn the_engine_for_laws_finds_the_law_of_boyle() {
    let (x, y) = boyle();
    let found = find(&x, &y, None).unwrap();
    assert!(found.described && found.signs == 0 && found.suspect.is_none());
    assert_eq!(
        (found.laws.len(), found.close, found.offset),
        (3, 1, 0.0),
        "{}",
        found.notice
    );
    let first = &found.laws[0];
    assert_eq!(
        (first.structure.as_str(), first.letters.as_str()),
        ("C*x^-1", "{0}/x")
    );
    let constant: f64 = first.shown.strip_suffix("/x").unwrap().parse().unwrap();
    assert!((constant - 1407.0).abs() < 2.0, "{}", first.shown);
    let precise: f64 = first.precise.strip_suffix("/x").unwrap().parse().unwrap();
    assert_eq!(vec![precise], first.constants);
    for ((x, y), rest) in x.iter().zip(&y).zip(&first.residuals) {
        assert!((y - precise / x - rest).abs() < 1e-12);
    }
    assert!(first.chi_squared.is_nan() && first.score < found.laws[1].score);
    assert!(
        source().len() == 12 && source().chars().all(|c| c.is_ascii_hexdigit()),
        "{}",
        source()
    );
}

/// The reason crosses the C interface as text.
#[test]
fn too_few_pairs_are_refused() {
    let (x, y) = boyle();
    let refused = |reason: &str| Err(Refusal::Invalid(reason.into()));
    assert_eq!(
        find(&x[..4], &y[..4], None),
        refused("at least 5 points are needed")
    );
    assert_eq!(
        find(&x, &y[..24], None),
        refused("the columns differ in length")
    );
    assert_eq!(
        find(&x, &y, Some(&y[..24])),
        refused("the columns differ in length")
    );
}

/// The point that decides, with the law that follows without it.
#[test]
fn a_wrong_point_is_named() {
    let (x, mut y) = boyle();
    y[6] = 90.0;
    let found = find(&x, &y, None).unwrap();
    let suspect = found.suspect.unwrap();
    assert_eq!((suspect.index, suspect.x, suspect.y), (6, 36.0, 90.0));
    assert_ne!(found.signs & signs::SUSPECT, 0);
    assert_eq!(suspect.structure, "C*x^-1");
    assert!(suspect.precise.len() > suspect.shown.len());
}

/// The engine says 1 for deviations below 2e-6 of the largest |y|, also where they are half of its variation.
#[test]
fn the_explained_share_is_that_of_the_variation() {
    let x: Vec<f64> = (0..25).map(|i| f64::from(i) * 0.4).collect();
    let y: Vec<f64> = (0..25)
        .map(|i| 1e5 + 2.0 * x[i].sin() + [0.01, -0.02, 0.015, -0.005][i % 4])
        .collect();
    let sigma = [0.015; 25];
    for sigma in [None, Some(&sigma[..])] {
        let found = find(&x, &y, sigma).unwrap();
        for law in &found.laws {
            let mean = y.iter().map(|y| y - 1e5).sum::<f64>() / 25.0;
            let all: f64 = y.iter().map(|y| (y - 1e5 - mean).powi(2)).sum();
            let unit = sigma.map_or(1.0, |s| s[0]);
            let left: f64 = law.residuals.iter().map(|r| (r * unit).powi(2)).sum();
            let share = 1.0 - left / all;
            assert!((law.explained - share).abs() < 1e-9 && law.explained < 1.0);
        }
        assert!(found.laws[0].explained > 0.9998);
    }
    // All y are equal: nothing is left to explain.
    assert_eq!(find(&x, &[3.0; 25], None).unwrap().laws[0].explained, 1.0);
}

/// The engine asks between two fits, on another thread too.
#[test]
fn a_search_reports_its_progress_and_can_be_stopped() {
    let run = |most: usize| {
        let (x, y) = boyle();
        let (calls, last, ordered) = (Cell::new(0), Cell::new(0.0), Cell::new(true));
        let pairs = Pairs {
            x: &x,
            y: &y,
            sigma: None,
        };
        let progress = |share: f64| {
            ordered.set(ordered.get() && share >= last.get() && share <= 1.0);
            last.set(share);
            calls.set(calls.get() + 1);
        };
        let found = search(&pairs, 3, &|| calls.get() == most, &progress).unwrap();
        (found.is_some(), calls.get(), last.get(), ordered.get())
    };
    let other = std::thread::spawn(move || run(7));
    let (found, calls, last, ordered) = run(usize::MAX);
    assert!(found && calls > 200 && last == 1.0 && ordered, "{calls}");
    let (found, calls, last, _) = other.join().unwrap();
    assert!(!found && calls == 7 && last < 0.1);
}
