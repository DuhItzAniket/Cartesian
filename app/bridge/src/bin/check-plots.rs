//! Compares the plots, shapes and runs of this platform with the stored sets. It needs no files, so it can be
//! copied to a phone or started in a simulator.
//!
//! `check-plots`             compares; exit code 1 if something differs
//! `check-plots --print`     prints all sets with the values of this platform
//! `check-plots --dump DIR`  writes the packed answers to `DIR/0.bin`, `DIR/1.bin`, ...
//! `check-plots --answer`    answers one packed request from the standard input on the standard output
//!
//! Without a word it also runs the engine for laws once.

use std::io::{Read, Write};
use std::time::Instant;

use cartesian_bridge::{answer, encode_error, encode_plot, reference, stored_runs, stored_shapes};

fn main() {
    if std::env::args().nth(1).as_deref() == Some("--answer") {
        let mut request = Vec::new();
        std::io::stdin()
            .read_to_end(&mut request)
            .expect("a request");
        std::io::stdout()
            .write_all(&answer(&request))
            .expect("the answer could not be written");
        return;
    }
    let different = plots() + shapes() + simulation() + laws();
    std::process::exit((different > 0) as i32);
}

fn simulation() -> usize {
    let mode = std::env::args().nth(1);
    let entries = stored_runs::parse(stored_runs::STORED);
    if mode.as_deref() == Some("--dump") {
        return 0;
    }
    let mut different = 0;
    for entry in &entries {
        let start = Instant::now();
        let found = entry.compute();
        let milliseconds = start.elapsed().as_secs_f64() * 1e3;
        match found {
            Ok(v) if mode.is_some() => println!("{} | {v}", entry.text),
            Ok(v) if entry.matches(&v) => {
                println!("within     {milliseconds:8.2} ms  {}", entry.text)
            }
            Ok(v) => {
                different += 1;
                let stored = entry.expected.as_ref().map(ToString::to_string);
                println!(
                    "DIFFERENT  {}\n  stored   {}\n  computed {v}",
                    entry.text,
                    stored.unwrap_or_default()
                );
            }
            Err(e) => {
                different += 1;
                println!("FAILED     {}: {}", entry.text, e.message);
            }
        }
    }
    if mode.is_none() {
        println!(
            "{} {}: {} of {} runs within {:e}",
            std::env::consts::OS,
            std::env::consts::ARCH,
            entries.len() - different,
            entries.len(),
            stored_runs::TOLERANCE
        );
    }
    different
}

/// The searches of `testdata/laws.txt`, with their times.
fn laws() -> usize {
    if std::env::args().nth(1).is_some() {
        return 0;
    }
    use cartesian_bridge::laws::{search, stored};
    let cases = stored::parse(stored::STORED);
    let mut different = 0;
    for case in &cases {
        let start = Instant::now();
        let answer = search(&case.request(), &|| false, &|_| {});
        let milliseconds = start.elapsed().as_secs_f64() * 1e3;
        let wrong = match answer {
            Ok(Some(answer)) => case.compare(&answer.found),
            Ok(None) => vec!["it was stopped".into()],
            Err(e) => vec![e.message],
        };
        different += !wrong.is_empty() as usize;
        let word = if wrong.is_empty() {
            "within    "
        } else {
            "DIFFERENT "
        };
        let (name, rows) = (case.name, case.columns[0].len());
        println!(
            "{word} {milliseconds:8.2} ms  laws for {name}, {rows} pairs {}",
            wrong.join(", ")
        );
    }
    println!(
        "{} of {} searches for laws as stored",
        cases.len() - different,
        cases.len()
    );
    different
}

fn shapes() -> usize {
    let mode = std::env::args().nth(1);
    let entries = stored_shapes::parse(stored_shapes::STORED);
    if mode.as_deref() == Some("--dump") {
        return 0;
    }
    let mut different = 0;
    for entry in &entries {
        let start = Instant::now();
        let values = entry.compute();
        let milliseconds = start.elapsed().as_secs_f64() * 1e3;
        match values {
            Ok(v) if mode.is_some() => println!("{} | {v}", entry.text),
            Ok(v) if entry.matches(&v) => {
                let equal = if v.uses_library { "within" } else { "equal " };
                println!("{equal}     {milliseconds:8.2} ms  {}", entry.text);
            }
            Ok(v) => {
                different += 1;
                let stored = entry.expected.as_ref().map(ToString::to_string);
                println!(
                    "DIFFERENT  {}\n  stored   {}\n  computed {v}",
                    entry.text,
                    stored.unwrap_or_default()
                );
            }
            Err(e) => {
                different += 1;
                println!("FAILED     {}: {}", entry.text, e.message);
            }
        }
    }
    if mode.is_none() {
        println!(
            "{} {}: {} of {} shapes equal, or within {:e} if they use sin, cos, exp, ln or powers",
            std::env::consts::OS,
            std::env::consts::ARCH,
            entries.len() - different,
            entries.len(),
            stored_shapes::TOLERANCE
        );
    }
    different
}

/// Returns the number of plots that differ.
fn plots() -> usize {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mode = args.first().map(String::as_str);
    let references = reference::parse(reference::STORED);
    let mut different = 0;
    for (i, entry) in references.iter().enumerate() {
        let start = Instant::now();
        let answer = entry.compute();
        let milliseconds = start.elapsed().as_secs_f64() * 1e3;
        if let (Some("--dump"), Some(dir)) = (mode, args.get(1)) {
            let packed = answer.map_or_else(|e| encode_error(&e), |p| encode_plot(&p));
            std::fs::write(format!("{dir}/{i}.bin"), packed).expect("the folder must exist");
            continue;
        }
        let r = &entry.request;
        match answer {
            Ok(p) if mode == Some("--print") => println!(
                "{} | {} {} {} {} | {} | {} {} {} {:016x}",
                r.equation,
                r.view.x_min,
                r.view.x_max,
                r.view.y_min,
                r.view.y_max,
                r.depth,
                p.marked.len(),
                p.excluded_tiles,
                p.evaluations,
                p.fingerprint
            ),
            Ok(p) if entry.matches(&p) => {
                println!(
                    "equal      {milliseconds:8.2} ms  depth {:2}  {}",
                    r.depth, r.equation
                )
            }
            Ok(p) => {
                different += 1;
                println!(
                    "DIFFERENT  depth {}  {}\n  stored   {} {} {} {:016x}\n  computed {} {} {} {:016x}",
                    r.depth,
                    r.equation,
                    entry.marked,
                    entry.excluded_tiles,
                    entry.evaluations,
                    entry.fingerprint,
                    p.marked.len(),
                    p.excluded_tiles,
                    p.evaluations,
                    p.fingerprint
                );
            }
            Err(e) => {
                different += 1;
                println!("FAILED     {}: {}", r.equation, e.message);
            }
        }
    }
    if mode.is_none() {
        let system = format!("{} {}", std::env::consts::OS, std::env::consts::ARCH);
        println!(
            "{system}: {} of {} plots equal",
            references.len() - different,
            references.len()
        );
    }
    different
}
