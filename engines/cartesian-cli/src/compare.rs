//! `cartesian-cli compare-search`: e-graph saturation against the earlier breadth-first search.

use std::time::Instant;

use abscissa::{
    CostModel, DatasetGenConfig, DatasetGenerator, Expr, SaturationConfig, SplitMix64, StopReason,
    parse_expr, simplify_with_report,
};

use crate::bfs_baseline::simplify_breadth_first;

/// The expressions of Ablation 1 in `cartesian_bench`.
pub const ABLATION_1: [&str; 12] = [
    "x * y + x * z",
    "x * y + x * z + (a - a)",
    "(x * x + x * y) + x * z",
    "((x + 0) * 1 - x) + (y * z + y * w)",
    "(x + 0) * 1 + (y * 1 + 0)",
    "x * x - y",
    "x * x + y * y - 4",
    "x * y + x * 2 - 1",
    "x * x + y * y + (x - x) - 3",
    "(x * x + y * y - 4) * (x * x + y * y - 4)",
    "x * y + x * x - 1",
    "(x * x) * y + (x * x) * 2 - 1",
];

/// Correlated polynomials of the three shapes used by `ordinate`'s `bench_implicit1k`.
fn correlated_polynomials(count: usize) -> Vec<Expr> {
    let mut rng = SplitMix64::new(2026);
    (0..count)
        .map(|i| {
            let (a, b) = (rng.gen_nonzero_i64(3), rng.gen_nonzero_i64(3));
            let c = rng.gen_nonzero_i64(3);
            let src = match i % 3 {
                0 => format!("x * ({} - x) + y * ({} - y) - {}", a.abs(), b.abs(), 0.25),
                1 => format!("(sq(x) - {} * x) + (sq(y) - {} * y) + 0.125", a, b),
                _ => format!("x * y + x * {} + y * {} - {}", a, b, c),
            };
            parse_expr(&src).expect("built-in expression")
        })
        .collect()
}

/// Random polynomials with repeated subterms, most of which are too large to saturate.
fn random_polynomials(count: usize) -> Vec<Expr> {
    let mut rng = SplitMix64::new(4096);
    (0..count).map(|i| crate::fuzz::random_expr(&mut rng, 3 + i % 3, false)).collect()
}

fn generator_expressions(count: usize) -> Vec<Expr> {
    let config = DatasetGenConfig { seed: 77, num_points: 4, ..DatasetGenConfig::default() };
    DatasetGenerator::new(config).gen_batch(count).into_iter().map(|s| s.expr).collect()
}

/// Outcome of both searches on one expression set at one budget.
#[derive(Debug, Default)]
pub struct Comparison {
    pub expressions: usize,
    pub better: usize,
    pub equal: usize,
    pub worse: usize,
    pub cost_original: usize,
    pub cost_bfs: usize,
    pub cost_egraph: usize,
    /// Steps summed over the expressions where both searches reach the same cost.
    pub steps_bfs_when_equal: usize,
    pub steps_egraph_when_equal: usize,
    pub longest_egraph_certificate: usize,
    pub saturated: usize,
    /// Wall time on this machine, for orientation only.
    pub seconds_bfs: f64,
    pub seconds_egraph: f64,
    pub worse_examples: Vec<String>,
}

/// Run both searches. `budget` is a number of whole expressions for the breadth-first search and
/// a number of e-nodes for the e-graph.
pub fn compare(expressions: &[Expr], model: CostModel, budget: usize) -> Comparison {
    let mut c = Comparison { expressions: expressions.len(), ..Comparison::default() };
    let config = SaturationConfig { max_enodes: budget, ..SaturationConfig::default() };
    for e in expressions {
        let start = Instant::now();
        let bfs = simplify_breadth_first(e, model, budget);
        let middle = Instant::now();
        let (eg, report) = simplify_with_report(e, model, &config);
        c.seconds_bfs += (middle - start).as_secs_f64();
        c.seconds_egraph += middle.elapsed().as_secs_f64();
        assert!(bfs.verify_locally() && eg.verify_locally(), "invalid certificate for {}", e);
        let (cost_bfs, cost_eg) = (model.score(&bfs.optimized), model.score(&eg.optimized));
        c.cost_original += model.score(e);
        c.cost_bfs += cost_bfs;
        c.cost_egraph += cost_eg;
        c.saturated += usize::from(report.stop_reason == StopReason::Saturated);
        c.longest_egraph_certificate = c.longest_egraph_certificate.max(eg.steps.len());
        match cost_eg.cmp(&cost_bfs) {
            std::cmp::Ordering::Less => c.better += 1,
            std::cmp::Ordering::Greater => {
                c.worse += 1;
                if c.worse_examples.len() < 5 {
                    c.worse_examples.push(format!(
                        "{} : bfs {} | e-graph {}",
                        e, bfs.optimized, eg.optimized
                    ));
                }
            }
            std::cmp::Ordering::Equal => {
                c.equal += 1;
                c.steps_bfs_when_equal += bfs.steps.len();
                c.steps_egraph_when_equal += eg.steps.len();
            }
        }
    }
    c
}

pub fn run(args: &[String]) -> i32 {
    let count = match args {
        [] => 300,
        [flag, n] if flag == "--count" => match n.parse() {
            Ok(n) => n,
            Err(_) => return usage(),
        },
        _ => return usage(),
    };
    let ablation: Vec<Expr> =
        ABLATION_1.iter().map(|s| parse_expr(s).expect("built-in expression")).collect();
    let sets = [
        ("ablation_1", ablation),
        ("dataset_generator", generator_expressions(count)),
        ("correlated_polynomials", correlated_polynomials(count)),
        ("random_polynomials", random_polynomials(count)),
    ];
    println!("budget: whole expressions (breadth-first) or e-nodes (e-graph); cost: lower is better");
    for (name, exprs) in &sets {
        for model in [CostModel::IntervalTight, CostModel::AstSize] {
            for budget in [64, 256, 1024] {
                let c = compare(exprs, model, budget);
                println!(
                    "{:<23} {:<13} budget {:>4} | n {:>4} | e-graph better {:>3} equal {:>3} worse {:>3} | cost {} -> bfs {} , e-graph {} | steps where equal: bfs {} , e-graph {} | longest {} | saturated {} | seconds {:.2} , {:.2}",
                    name,
                    format!("{:?}", model),
                    budget,
                    c.expressions,
                    c.better,
                    c.equal,
                    c.worse,
                    c.cost_original,
                    c.cost_bfs,
                    c.cost_egraph,
                    c.steps_bfs_when_equal,
                    c.steps_egraph_when_equal,
                    c.longest_egraph_certificate,
                    c.saturated,
                    c.seconds_bfs,
                    c.seconds_egraph
                );
                for w in &c.worse_examples {
                    println!("    worse: {}", w);
                }
            }
        }
    }
    0
}

pub const USAGE: &str = "usage: cartesian-cli compare-search [--count N]

Simplifies three generated sets of N expressions (default 300) and the examples of the benchmark with
the e-graph and with the former breadth-first search, and prints the costs that both reach.";

fn usage() -> i32 {
    eprintln!("{USAGE}");
    2
}
