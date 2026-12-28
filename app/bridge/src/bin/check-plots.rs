//! Compares the plots of this platform with the stored set. It needs no files, so it can be copied
//! to a phone or started in a simulator.
//!
//! `check-plots`             compares; exit code 1 if a plot differs
//! `check-plots --print`     prints the set with the values of this platform
//! `check-plots --dump DIR`  writes the packed answers to `DIR/0.bin`, `DIR/1.bin`, ...

use std::time::Instant;

use cartesian_bridge::{encode_error, encode_plot, reference};

fn main() {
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
    std::process::exit((different > 0) as i32);
}
