//! Cost and convergence of the bounded Levenberg-Marquardt solver with 16 parameters.
//!
//! Fits a cubic spline with 12 interior knots to 16 handles and a sum of five sinusoids to 48
//! handles, both inside a box, and prints iterations, residual and mean time per iteration.
//!
//! Usage: `bench_direct_manipulation [repetitions]`.

use std::time::Instant;

use abscissa::{Tape, parse_implicit};
use ordinate::{SolverOptions, solve_constrained};

struct Case {
    name: &'static str,
    source: String,
    params: Vec<String>,
    handles: Vec<(f64, f64)>,
    start: Vec<f64>,
    options: SolverOptions,
}

fn spline() -> Case {
    let mut source = "y = c0 + c1 * x + c2 * x^2 + c3 * x^3".to_string();
    let mut params: Vec<String> = (0..4).map(|i| format!("c{i}")).collect();
    for i in 1..=12 {
        source.push_str(&format!(" + k{i} * max(x - {}, 0)^3", 0.5 * i as f64));
        params.push(format!("k{i}"));
    }
    let handles = (0..16).map(|i| 6.5 * i as f64 / 15.0).map(|x| (x, x.sin())).collect();
    let options = SolverOptions { lower: vec![-500.0; 16], upper: vec![500.0; 16], ..Default::default() };
    Case { name: "cubic_spline_16", source, params, handles, start: vec![0.0; 16], options }
}

fn sinusoids() -> Case {
    let mut source = "y = c".to_string();
    let mut params = vec!["c".to_string()];
    let (mut start, mut lower, mut upper) = (vec![0.0], vec![-2.0], vec![2.0]);
    for i in 1..=5 {
        let n = i as f64;
        source.push_str(&format!(" + a{i} * sin(w{i} * x + p{i})"));
        params.extend([format!("a{i}"), format!("w{i}"), format!("p{i}")]);
        start.extend([0.8 / n, n, 0.2 * n - 0.4]);
        lower.extend([0.0, n - 0.4, -3.0]);
        upper.extend([2.0, n + 0.4, 3.0]);
    }
    let curve = |x: f64| {
        0.3 + (1..=5).map(|i| i as f64).map(|n| ((n + 0.05) * x + 0.2 * n - 0.5).sin() / n).sum::<f64>()
    };
    let handles = (0..48).map(|i| 6.0 * i as f64 / 47.0).map(|x| (x, curve(x))).collect();
    let options = SolverOptions { lower, upper, ..Default::default() };
    Case { name: "sinusoids_16", source, params, handles, start, options }
}

fn main() {
    let repetitions: u32 = std::env::args().nth(1).map_or(50, |s| s.parse().expect("repetitions"));
    for case in [spline(), sinusoids()] {
        let vars: Vec<&str> = ["x", "y"].into_iter().chain(case.params.iter().map(String::as_str)).collect();
        let tape = Tape::compile(&parse_implicit(&case.source).expect("source"), &vars);
        let solve = || solve_constrained(&tape, &case.handles, &case.start, &case.options).expect("valid problem");
        let report = solve();
        let t = Instant::now();
        for _ in 0..repetitions {
            std::hint::black_box(solve());
        }
        let per_iteration = t.elapsed().as_secs_f64() * 1e3 / (repetitions as f64 * report.iterations as f64);
        println!(
            "{{\"name\": \"{}\", \"parameters\": {}, \"handles\": {}, \"iterations\": {}, \"residual_norm_sq\": {:e}, \"termination\": \"{:?}\", \"ms_per_iteration\": {:.6}}}",
            case.name, case.params.len(), case.handles.len(), report.iterations,
            report.residual_norm_sq, report.termination, per_iteration
        );
    }
}
