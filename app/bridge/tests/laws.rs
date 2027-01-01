use std::cell::Cell;

use abscissa::Tape;
use cartesian_bridge::laws::{MOST_LAWS, MOST_PAIRS, search, stored};
use cartesian_bridge::*;
use cartesian_shapes::laws::{self as engine, Law, Pairs};

fn case(name: &str) -> stored::Case<'static> {
    let mut cases = stored::parse(stored::STORED).into_iter();
    cases.find(|c| c.name == name).expect("a stored case")
}

/// The JSON of an answer that is no error.
fn json(answer: &[u8]) -> &str {
    assert_eq!(answer[..4], LAYOUT.to_le_bytes());
    assert_eq!(
        answer[4..8],
        [0; 4],
        "{}",
        String::from_utf8_lossy(&answer[8..])
    );
    std::str::from_utf8(&answer[8..]).unwrap()
}

/// Kind, row and message of the error in an answer.
fn refusal(answer: &[u8]) -> (u32, Option<u32>, String) {
    assert_eq!(answer[..4], LAYOUT.to_le_bytes());
    let text = std::str::from_utf8(&answer[8..]).unwrap();
    let after = |key: &str| text.split_once(key).unwrap().1;
    (
        u32::from_le_bytes(answer[4..8].try_into().unwrap()),
        after("\"position\":")
            .split(',')
            .next()
            .unwrap()
            .parse()
            .ok(),
        after("\"message\":\"").split('"').next().unwrap().into(),
    )
}

/// What the reference in Python says about the same pairs with the same statistics.
#[test]
fn stored_searches_give_the_laws_of_the_reference() {
    let cases = stored::parse(stored::STORED);
    assert_eq!(cases.len(), 11);
    for case in &cases {
        let found = search(&case.request(), &|| false, &|_| {})
            .unwrap()
            .unwrap();
        let different = case.compare(&found.found);
        assert!(different.is_empty(), "{}: {different:?}", case.name);
        let outcome = match case.name {
            "sigma-too-small" | "not-in-list-sigma" | "peak-not-in-list" => "undescribed",
            "constant" | "vague" => "constant",
            _ => "law",
        };
        assert_eq!(found.outcome(), outcome, "{}", case.name);
        assert_eq!(found.weighted, case.columns.len() == 3);
        for law in &found.found.laws {
            assert_eq!(law.residuals.len(), case.columns[0].len());
        }
    }
}

#[test]
fn an_answer_holds_what_the_page_shows() {
    let packed = answer(&case("boyle").request());
    let text = json(&packed);
    let start = "{\"outcome\":\"law\",\"weighted\":false,\"signs\":0,\"close\":1,\"fitted\":866,\"offset\":0.0,";
    assert!(text.starts_with(start), "{text}");
    for part in [
        "\"structure\":\"C*x^-1\",\"origin\":\"library\",\"tree\":[\"row\",",
        "[\"fraction\",[\"number\",\"1406.9\"],[\"name\",\"x\",null]]",
        "\"text\":\"y = 1406.9/x\",\"equation\":\"y = 1406.90",
        "\"letters\":\"y = {0}/x\",\"constants\":[1406.90",
        "\"chiSquared\":null,",
        "\"close\":true}",
        "\"close\":false}",
        "\"suspect\":null}",
    ] {
        assert!(text.contains(part), "{part} is missing in {text}");
    }
    // One of the best ten is another one in another notation and was left out by the engine.
    assert_eq!(text.matches("\"structure\"").count(), 9);
    let few = json(&answer(&stored::pack(&case("boyle").columns, 2))).to_string();
    assert_eq!(few.matches("\"structure\"").count(), 2);

    let packed = answer(&case("one-wrong-point").request());
    let text = json(&packed);
    let suspect = "\"suspect\":{\"index\":12,\"x\":3.08,\"y\":22.147,\"tree\":[\"row\",";
    assert!(
        text.contains(suspect) && text.contains("\"equation\":\"y = 2.00457"),
        "{text}"
    );
    // The offset is exact in all texts, also where six digits would name another function.
    let x: Vec<f64> = (0..40).map(|i| 1.7e9 + 10.0 * f64::from(i)).collect();
    let y = (0..40).map(|i| 5.0 + 0.3 * f64::from(i)).collect();
    let packed = answer(&stored::pack(&[x, y], 1));
    let text = json(&packed);
    assert_eq!(text.matches("(x - 1700000195)").count(), 3, "{text}");
}

/// Root mean square of y - f(x) for an equation as the page would draw it, and the largest |y|.
fn drawn(equation: &str, pairs: &Pairs) -> (f64, f64) {
    let formula = read(equation).unwrap_or_else(|e| panic!("{equation}: {}", e.message));
    assert!(
        formula.warnings.is_empty(),
        "{equation}: {:?}",
        formula.warnings
    );
    assert!(formula.parameters.is_empty(), "{equation}");
    let tape = Tape::compile(&formula.difference, &["x", "y"]);
    let rest = pairs.x.iter().zip(pairs.y);
    let squares: f64 = rest.map(|(x, y)| tape.eval_scalar(&[*x, *y]).powi(2)).sum();
    let largest = pairs.y.iter().fold(0.0, |m: f64, y| m.max(y.abs()));
    ((squares / pairs.x.len() as f64).sqrt(), largest)
}

/// A law with its constants in the places of the letters.
fn filled(law: &Law) -> String {
    let places = law.constants.iter().enumerate();
    places.fold(law.letters.clone(), |text, (i, c)| {
        let place = format!("{{{i}}}");
        assert!(text.contains(&place), "{} has no {place}", law.letters);
        text.replace(&place, &format!("({c:?})"))
    })
}

/// The reader of the application understands every law of the list, and the curve that it draws is the one that was
/// fitted, whether the numbers or the letters are used. Nearly all structures of the list come back here.
#[test]
fn what_is_drawn_is_what_was_fitted() {
    let mut structures = std::collections::BTreeSet::new();
    for name in ["boyle", "one-wrong-point", "peak-not-in-list", "years"] {
        let case = case(name);
        let pairs = case.pairs();
        let found = engine::search(&pairs, 1000, &|| false, &|_| {})
            .unwrap()
            .unwrap();
        assert!(found.laws.len() > 400, "{name}: {}", found.laws.len());
        for law in &found.laws {
            structures.insert(law.structure.clone());
            for text in [&law.precise, &filled(law)] {
                let equation = format!("y = {text}");
                let (rms, largest) = drawn(&equation, &pairs);
                assert!(
                    (rms - law.misfit).abs() <= 1e-9 * largest,
                    "{name}: {equation} gives {rms:e}, fitted was {:e}",
                    law.misfit
                );
            }
            // What is printed has six digits and must be readable too.
            read(&format!("y = {}", law.shown)).unwrap();
        }
        if let Some(suspect) = &found.suspect {
            drawn(&format!("y = {}", suspect.precise), &pairs);
        }
    }
    assert!(structures.len() > 800, "{} structures", structures.len());
}

#[test]
fn pairs_that_cannot_be_used_are_refused_with_their_row() {
    let good = case("line-sigma").columns;
    let refused = |change: &dyn Fn(&mut Vec<Vec<f64>>)| {
        let mut columns = good.clone();
        change(&mut columns);
        let (kind, row, message) = refusal(&answer(&stored::pack(&columns, 0)));
        assert_eq!(kind, ErrorKind::Data as u32, "{message}");
        (row, message)
    };
    let expected = |row, message: &str| (row, message.to_string());
    assert_eq!(
        refused(&|c| c.iter_mut().for_each(|c| c.truncate(4))),
        expected(None, "At least 5 points are needed.")
    );
    assert_eq!(
        refused(&|c| c.iter_mut().for_each(|c| c.clear())),
        expected(None, "At least 5 points are needed.")
    );
    let missing = "A number is missing or not finite.";
    assert_eq!(refused(&|c| c[0][7] = f64::NAN), expected(Some(7), missing));
    assert_eq!(
        refused(&|c| (c[2][3], c[0][4]) = (f64::INFINITY, f64::NAN)),
        expected(Some(3), missing)
    );
    for bad in [0.0, -0.05] {
        assert_eq!(
            refused(&|c| c[2][24] = bad),
            expected(Some(24), "An uncertainty has to be positive.")
        );
    }
    assert_eq!(
        refused(&|c| c[0].fill(3.0)),
        expected(None, "All x are equal.")
    );
    assert_eq!(
        refused(&|c| c[1].fill(0.0)),
        expected(None, "All y are zero.")
    );
    assert_eq!(
        refused(&|c| c[0].iter_mut().for_each(|v| *v *= 1e100)),
        expected(
            None,
            "The numbers are too large or too small; choose other units."
        )
    );
    // Two columns of so many rows are shorter than the longest request.
    let many: Vec<f64> = (0..=MOST_PAIRS).map(|i| i as f64).collect();
    let (kind, _, message) = refusal(&answer(&stored::pack(&[many.clone(), many], 0)));
    assert_eq!(
        (kind, message.as_str()),
        (ErrorKind::Data as u32, "At most 10,000 points fit.")
    );
}

/// A clock of 10 MHz whose frequency swings by 2 Hz. The engine calls it a constant that explains everything, because it
/// takes deviations below 2e-6 of y for rounding. Without the constant it finds the sine.
#[test]
fn a_small_change_of_a_large_y_is_no_constant() {
    let x: Vec<f64> = (0..25).map(|i| f64::from(i) * 0.4).collect();
    let swing = |level: f64| -> Vec<f64> {
        let noise = [0.01, -0.02, 0.015, -0.005];
        (0..25)
            .map(|i| level + 2.0 * x[i].sin() + noise[i % 4])
            .collect()
    };
    let words =
        "The values of y differ too little for their size. Subtract a constant from all of them.";
    // Above and just below the limit of the engine.
    for level in [1e7, -1e7, 1e9, 4e5, 1e5] {
        let (kind, row, message) = refusal(&answer(&stored::pack(&[x.clone(), swing(level)], 0)));
        assert_eq!((kind, row), (ErrorKind::Data as u32, None), "{level}");
        assert_eq!(message, words);
    }
    for level in [0.0, 1e3] {
        let packed = answer(&stored::pack(&[x.clone(), swing(level)], 1));
        let text = json(&packed);
        assert!(text.starts_with("{\"outcome\":\"law\""), "{text}");
        assert!(text.contains("\"structure\":\"C*sin(C*x)"), "{text}");
    }
    // The uncertainties separate the laws at every level, and the printed law has digits enough for its curve.
    let columns = [x.clone(), swing(10_000_123.4), vec![0.015; 25]];
    let found = search(&stored::pack(&columns, 1), &|| false, &|_| {});
    let found = found.unwrap().unwrap().found;
    let law = &found.laws[0];
    assert!(law.explained > 0.9998 && law.explained < 1.0);
    let pairs = Pairs {
        x: &columns[0],
        y: &columns[1],
        sigma: None,
    };
    let (rms, _) = drawn(&format!("y = {}", law.shown), &pairs);
    assert!((rms - law.misfit).abs() < 0.1 * law.misfit, "{}", law.shown);
    // With uncertainties that hide the swing, a constant that explains everything is no answer either.
    let columns = [x.clone(), swing(1e7), vec![3.0; 25]];
    let (kind, _, message) = refusal(&answer(&stored::pack(&columns, 1)));
    assert_eq!((kind, message.as_str()), (ErrorKind::Data as u32, words));
    // A constant that is measured with noise, and one that never changes, stay constants.
    for columns in [case("constant").columns, vec![x.clone(), vec![3.0; 25]]] {
        let packed = answer(&stored::pack(&columns, 1));
        assert!(json(&packed).starts_with("{\"outcome\":\"constant\""));
    }
}

#[test]
fn a_damaged_request_is_refused() {
    let whole = case("line-sigma").request();
    let unreadable = |bytes: &[u8]| {
        let (kind, row, message) = refusal(&answer(bytes));
        assert_eq!((kind, row), (ErrorKind::Internal as u32, None));
        assert_eq!(message, "The request cannot be read.");
    };
    for length in (4..64).chain([whole.len() - 1]) {
        unreadable(&whole[..length]);
    }
    // Word and value: another kind of data, another flag, no uncertainties, too long a list, other rows, the rest.
    for (word, value) in [
        (1, 1),
        (2, 2),
        (2, 0),
        (3, MOST_LAWS + 1),
        (4, 24),
        (4, 26),
        (5, 1),
        (7, 1),
    ] {
        let mut wrong = whole.clone();
        wrong[4 * word..4 * word + 4].copy_from_slice(&value.to_le_bytes());
        unreadable(&wrong);
    }
    unreadable(&vec![9; longest(9) + 1]);
}

/// The columns may start anywhere, as in the answer of a foreign program.
#[test]
fn a_request_may_start_at_an_odd_address() {
    let whole = case("line-sigma").request();
    let moved: Vec<u8> = std::iter::once(0).chain(whole.iter().copied()).collect();
    assert_eq!(answer(&moved[1..]), answer(&whole));
}

#[test]
fn a_search_reports_its_progress_and_can_be_stopped() {
    let request = case("boyle").request();
    let (asked, last, ordered) = (Cell::new(0), Cell::new(0.0), Cell::new(true));
    let report = |share: f64| {
        ordered.set(ordered.get() && share >= last.get());
        last.set(share);
        asked.set(asked.get() + 1);
    };
    assert!(answer_unless(&request, &|| false, &report).is_some());
    assert!(asked.get() > 200 && ordered.get() && last.get() == 1.0);
    asked.set(0);
    last.set(0.0);
    assert_eq!(answer_unless(&request, &|| asked.get() == 3, &report), None);
    assert_eq!(asked.get(), 3);
}

/// The most that is allowed: 10,000 pairs with uncertainties and 50 laws.
#[test]
fn the_largest_request_is_answered() {
    let x: Vec<f64> = (0..MOST_PAIRS).map(|i| 0.1 + i as f64 * 1e-3).collect();
    let y = x
        .iter()
        .enumerate()
        .map(|(i, x)| 4.0 * (-0.6 * x).exp() + 1.0 + 0.05 * (1e3 * i as f64).sin())
        .collect();
    let request = stored::pack(&[x, y, vec![0.05; MOST_PAIRS]], MOST_LAWS);
    assert_eq!(request.len(), longest(9));
    let packed = answer(&request);
    let text = json(&packed);
    assert!(text.contains("\"structure\":\"C*exp(C*x)+C\""));
}
