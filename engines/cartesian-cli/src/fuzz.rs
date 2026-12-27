//! `cartesian-cli fuzz-certificates`: differential test of the certificate emitter and the Lean
//! checker `axioma-check`.
//!
//! Every generated certificate must be accepted and every mutated one refused. Whether a
//! certificate is valid is decided without the Lean checker: valid ones come from the emitter and
//! must relate expressions with equal [`fingerprint`]s; mutations either make the claimed equation
//! false (different fingerprints), fail the Rust replay, or violate the file format.

use std::collections::BTreeMap;
use std::sync::Mutex;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::Instant;

use abscissa::{
    AxiomaChecker, AxiomaError, BinOp, CostModel, DatasetGenConfig, DatasetGenerator, Expr,
    RewriteCertificate, RewriteDir, RewriteStep, RuleId, SplitMix64, UnaryOp, apply_rule_root,
    fingerprint, simplify_certified,
};

/// Expressions the certificates are drawn from.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Fragment {
    /// Integer polynomials, which every version of the checker reads.
    IntegerPolynomials,
    /// Additionally fractions, uninterpreted heads and expressions of `DatasetGenerator`.
    Full,
}

#[derive(Debug, Clone, Copy)]
pub struct FuzzConfig {
    pub count: usize,
    pub seed: u64,
    pub jobs: usize,
    pub fragment: Fragment,
    /// Include mutations of the line structure (step count, repeated or missing lines), which
    /// checkers before the strict format ignored.
    pub structural: bool,
    /// Send many certificates to one checker process instead of starting one for each.
    pub batch: bool,
}

/// Random polynomial, or random expression over all heads if `heads` is set.
pub fn random_expr(rng: &mut SplitMix64, depth: usize, heads: bool) -> Expr {
    const NAMES: [&str; 4] = ["x", "y", "z", "w"];
    /// Constants at the limits of the format: around 2^53, the largest and the smallest numbers.
    const EXTREME: [f64; 8] = [
        9_007_199_254_740_991.0,
        -9_007_199_254_740_992.0,
        9_007_199_254_740_994.0,
        1e23,
        f64::MAX,
        -f64::MIN_POSITIVE,
        5e-324,
        0.1,
    ];
    if depth == 0 || rng.gen_range_usize(8) == 0 {
        return match rng.gen_range_usize(if heads { 5 } else { 4 }) {
            0 => Expr::int(rng.gen_range_i64(-3, 3)),
            4 if rng.gen_range_usize(4) == 0 => Expr::num(EXTREME[rng.gen_range_usize(8)]),
            4 => Expr::num(rng.gen_range_i64(-40, 40) as f64 / 10.0),
            _ => Expr::var(NAMES[rng.gen_range_usize(4)]),
        };
    }
    let a = random_expr(rng, depth - 1, heads);
    match rng.gen_range_usize(if heads { 20 } else { 10 }) {
        0 => Expr::neg(a),
        1 => Expr::sq(a),
        2 => Expr::pow(a, Expr::int(rng.gen_range_i64(1, 3))),
        n @ 3..=9 => {
            let b = random_expr(rng, depth - 1, heads);
            let op = [BinOp::Add, BinOp::Add, BinOp::Add, BinOp::Sub, BinOp::Sub, BinOp::Mul, BinOp::Mul];
            Expr::binary(op[n - 3], a, b)
        }
        n @ 10..=15 => {
            const HEADS: [UnaryOp; 6] = [
                UnaryOp::Sin,
                UnaryOp::Cos,
                UnaryOp::Exp,
                UnaryOp::Ln,
                UnaryOp::Sqrt,
                UnaryOp::Abs,
            ];
            Expr::unary(HEADS[n - 10], a)
        }
        n => {
            const HEADS: [BinOp; 4] = [BinOp::Div, BinOp::Min, BinOp::Max, BinOp::Pow];
            Expr::binary(HEADS[n - 16], a, random_expr(rng, depth - 1, heads))
        }
    }
}

fn paths(e: &Expr, prefix: &mut Vec<u8>, out: &mut Vec<Vec<u8>>) {
    out.push(prefix.clone());
    let children: Vec<&Expr> = match e {
        Expr::Num(_) | Expr::Var(_) => vec![],
        Expr::Unary(_, a) => vec![a],
        Expr::Binary(_, l, _) if e.is_natural_pow() => vec![l],
        Expr::Binary(_, l, r) => vec![l, r],
    };
    for (i, c) in children.into_iter().enumerate() {
        prefix.push(i as u8);
        paths(c, prefix, out);
        prefix.pop();
    }
}

fn subterm<'a>(mut e: &'a Expr, path: &[u8]) -> &'a Expr {
    for side in path {
        e = match e {
            Expr::Unary(_, a) => a,
            Expr::Binary(_, l, r) => if *side == 0 { l } else { r },
            leaf => leaf,
        };
    }
    e
}

/// Chain of random rule applications in both directions. Unlike simplifier output this exercises
/// rules in directions the search never uses.
fn random_walk(rng: &mut SplitMix64, length: usize) -> RewriteCertificate {
    // Instances of `diff_squares` almost never arise by chance, so some walks begin with one.
    let square_start = rng.gen_range_usize(8);
    let start = match square_start {
        0 | 1 => {
            let (a, b) = (random_expr(rng, 1, false), random_expr(rng, 1, false));
            if square_start == 0 {
                Expr::sub(Expr::sq(a), Expr::sq(b))
            } else {
                Expr::mul(Expr::sub(a.clone(), b.clone()), Expr::add(a, b))
            }
        }
        _ => random_expr(rng, 3, false),
    };
    let mut cert = RewriteCertificate::identity(&start);
    while cert.steps.len() < length {
        let mut positions = Vec::new();
        paths(&cert.optimized, &mut Vec::new(), &mut positions);
        // Draw the rule first so that rare rules are not crowded out by commutativity.
        let rule = if cert.steps.is_empty() && square_start < 2 {
            RuleId::DiffSquares
        } else {
            RuleId::ALL[rng.gen_range_usize(RuleId::ALL.len())]
        };
        let dir = [RewriteDir::Forward, RewriteDir::Backward][rng.gen_range_usize(2)];
        let fill = random_expr(rng, 1, false);
        let start = rng.gen_range_usize(positions.len());
        for k in 0..positions.len() {
            let path = &positions[(start + k) % positions.len()];
            let Some(new) = apply_rule_root(subterm(&cert.optimized, path), rule, dir, &fill) else {
                continue;
            };
            let step = RewriteStep {
                rule,
                dir,
                path: path.clone(),
                before: cert.optimized.clone(),
                after: abscissa::replace_at_path(&cert.optimized, path, new),
            };
            if step.after.node_count() <= 60 && step.after != step.before && step.is_valid() {
                cert.optimized = step.after.clone();
                cert.steps.push(step);
                break;
            }
        }
    }
    cert
}

const SOURCES: [&str; 4] =
    ["simplified_polynomial", "random_rule_walk", "simplified_all_heads", "simplified_generator"];

/// Certificate `index` with at least one step, and the name of its source.
fn valid_certificate(config: &FuzzConfig, index: usize) -> (&'static str, RewriteCertificate) {
    let mut rng = SplitMix64::new(config.seed ^ (index as u64).wrapping_mul(0xA24B_AED4_963E_E407));
    let mut rng = SplitMix64::new(rng.next_u64());
    let source = match config.fragment {
        Fragment::IntegerPolynomials => index % 2,
        Fragment::Full => index % 4,
    };
    loop {
        let expr = match source {
            1 => {
                let length = 1 + rng.gen_range_usize(12);
                return (SOURCES[1], random_walk(&mut rng, length));
            }
            3 => {
                let generator_config = DatasetGenConfig {
                    seed: rng.next_u64(),
                    num_points: 4,
                    ..DatasetGenConfig::default()
                };
                let mut generator = DatasetGenerator::new(generator_config);
                match rng.gen_range_usize(3) {
                    0 => generator.gen_explicit_1d().expr,
                    1 => generator.gen_implicit_2d().expr,
                    _ => generator.gen_derivative_pair().expr,
                }
            }
            _ => random_expr(&mut rng, 4, source == 2),
        };
        let model = [CostModel::AstSize, CostModel::IntervalTight][rng.gen_range_usize(2)];
        let cert = simplify_certified(&expr, model, 128);
        if !cert.steps.is_empty() {
            return (SOURCES[source], cert);
        }
    }
}

fn leaves(e: &Expr) -> usize {
    match e {
        Expr::Num(_) | Expr::Var(_) => 1,
        Expr::Unary(_, a) => leaves(a),
        Expr::Binary(_, l, r) => leaves(l) + leaves(r),
    }
}

/// Change leaf `k` of `e`, counted from the left: a constant to its neighbour (`f64` neighbour if
/// it is not a small integer), a variable to another one.
fn change_leaf(e: &Expr, k: usize) -> Expr {
    match e {
        Expr::Num(v) if v.fract() == 0.0 && v.abs() < 1e6 => Expr::num(v + 1.0),
        Expr::Num(v) => Expr::num(f64::from_bits(v.to_bits() - 1)),
        Expr::Var(s) => Expr::var(if s == "x" { "y" } else { "x" }),
        Expr::Unary(op, a) => Expr::unary(*op, change_leaf(a, k)),
        Expr::Binary(op, l, r) => match k.checked_sub(leaves(l)) {
            None => Expr::binary(*op, change_leaf(l, k), (**r).clone()),
            Some(k) => Expr::binary(*op, (**l).clone(), change_leaf(r, k)),
        },
    }
}

const SEMANTIC_MUTATIONS: [&str; 10] = [
    "result_off_by_one",
    "last_step_and_result_off_by_one",
    "leaf_changed_by_last_step",
    "broken_chain",
    "wrong_rule",
    "wrong_path",
    "flipped_direction",
    "dropped_step",
    "duplicated_step",
    "swapped_original_and_result",
];
const STRUCTURAL_MUTATIONS: [&str; 7] = [
    "step_count_too_large",
    "step_count_too_small",
    "trailing_line",
    "duplicate_orig",
    "missing_opt",
    "unknown_rule_name",
    "unbalanced_parenthesis",
];

/// Refutable by evaluation: the two ends have different fingerprints.
fn claims_false_equation(cert: &RewriteCertificate) -> bool {
    (0..2).any(|seed| fingerprint(&cert.original, seed) != fingerprint(&cert.optimized, seed))
}

/// Mutate a valid certificate so that it must be refused. Returns the class of the mutation, the
/// certificate text, and whether its claimed equation is false. A class that does not yield an
/// invalid certificate here is passed over for the next one.
fn mutate(config: &FuzzConfig, index: usize, cert: &RewriteCertificate) -> (&'static str, String, bool) {
    let mut rng = SplitMix64::new(config.seed.rotate_left(13) ^ index as u64);
    let classes = SEMANTIC_MUTATIONS.len()
        + if config.structural { STRUCTURAL_MUTATIONS.len() } else { 0 };
    let text = |c: &RewriteCertificate| c.to_axioma_format().expect("finite constants");
    let last = cert.steps.len() - 1;
    let k = rng.gen_range_usize(cert.steps.len());
    // Sources repeat with period 4 (or 2), so the class is taken from the quotient.
    for class in (index / 4..).map(|c| c % classes) {
        let mut c = cert.clone();
        if class < SEMANTIC_MUTATIONS.len() {
            match SEMANTIC_MUTATIONS[class] {
                "result_off_by_one" => c.optimized = Expr::add(c.optimized, Expr::int(1)),
                "last_step_and_result_off_by_one" => {
                    c.optimized = Expr::add(c.optimized, Expr::int(1));
                    c.steps[last].after = c.optimized.clone();
                }
                // The chain stays connected and ends in OPT, so only the rule check can refuse it.
                "leaf_changed_by_last_step" => {
                    let leaf = rng.gen_range_usize(leaves(&c.optimized));
                    c.optimized = change_leaf(&c.optimized, leaf);
                    c.steps[last].after = c.optimized.clone();
                }
                "broken_chain" => {
                    let b = &c.steps[k].before;
                    c.steps[k].before = Expr::add(b.clone(), Expr::int(1));
                }
                "wrong_rule" => {
                    c.steps[k].rule = RuleId::ALL[rng.gen_range_usize(RuleId::ALL.len())];
                }
                "wrong_path" => {
                    let path = &mut c.steps[k].path;
                    match path.pop() {
                        Some(side) if rng.gen_range_usize(2) == 0 => path.push(1 - side),
                        Some(_) => {}
                        None => path.push(rng.gen_range_usize(2) as u8),
                    }
                }
                "flipped_direction" => c.steps[k].dir = c.steps[k].dir.flip(),
                "dropped_step" => {
                    c.steps.remove(k);
                }
                "duplicated_step" => c.steps.insert(k, c.steps[k].clone()),
                "swapped_original_and_result" => std::mem::swap(&mut c.original, &mut c.optimized),
                other => unreachable!("mutation {} has no implementation", other),
            }
            if !c.verify_locally() {
                return (SEMANTIC_MUTATIONS[class], text(&c), claims_false_equation(&c));
            }
        } else {
            let name = STRUCTURAL_MUTATIONS[class - SEMANTIC_MUTATIONS.len()];
            let valid = text(cert);
            let header = format!("STEPS {}\n", cert.steps.len());
            let orig = valid.lines().next().unwrap_or_default().to_string();
            let mutated = match name {
                "step_count_too_large" => {
                    valid.replacen(&header, &format!("STEPS {}\n", cert.steps.len() + 1), 1)
                }
                "step_count_too_small" => valid.replacen(&header, &format!("STEPS {}\n", last), 1),
                "trailing_line" => valid + "QED\n",
                "duplicate_orig" => format!("{}\n{}", orig, valid),
                "missing_opt" => {
                    valid.lines().filter(|l| !l.starts_with("OPT ")).fold(String::new(), |t, l| t + l + "\n")
                }
                "unknown_rule_name" => {
                    let rule = cert.steps[0].rule.lean_name();
                    valid.replacen(&format!("STEP {} ", rule), "STEP trust_me ", 1)
                }
                "unbalanced_parenthesis" => valid.replacen(")\nOPT", "\nOPT", 1),
                other => unreachable!("mutation {} has no implementation", other),
            };
            return (name, mutated, false);
        }
    }
    unreachable!("the class iterator is infinite and result_off_by_one is always invalid")
}

#[derive(Debug, Default)]
struct Tally {
    accepted: usize,
    refused: usize,
}

#[derive(Debug, Default)]
pub struct FuzzReport {
    valid: BTreeMap<&'static str, Tally>,
    mutated: BTreeMap<&'static str, Tally>,
    /// Mutants whose claimed equation is false, and how many of those were accepted.
    false_equations: Tally,
    rules: BTreeMap<&'static str, usize>,
    steps: usize,
    longest: usize,
    /// Valid certificates rejected by the Rust replay or refuted by a fingerprint.
    emitter_errors: Vec<String>,
    replay_ms: Vec<f64>,
    failures: Vec<String>,
}

impl FuzzReport {
    pub fn valid_total(&self) -> usize {
        self.valid.values().map(|t| t.accepted + t.refused).sum()
    }
    pub fn valid_accepted(&self) -> usize {
        self.valid.values().map(|t| t.accepted).sum()
    }
    pub fn mutated_total(&self) -> usize {
        self.mutated.values().map(|t| t.accepted + t.refused).sum()
    }
    pub fn mutated_accepted(&self) -> usize {
        self.mutated.values().map(|t| t.accepted).sum()
    }
    pub fn passed(&self) -> bool {
        self.valid_total() > 0
            && self.valid_accepted() == self.valid_total()
            && self.mutated_accepted() == 0
            && self.emitter_errors.is_empty()
    }

    fn to_json(&self, config: &FuzzConfig, checker: &AxiomaChecker) -> String {
        let table = |t: &BTreeMap<&'static str, Tally>| {
            let rows: Vec<String> = t
                .iter()
                .map(|(k, v)| {
                    format!("    \"{}\": {{\"accepted\": {}, \"refused\": {}}}", k, v.accepted, v.refused)
                })
                .collect();
            format!("{{\n{}\n  }}", rows.join(",\n"))
        };
        let rules: Vec<String> =
            self.rules.iter().map(|(k, v)| format!("\"{}\": {}", k, v)).collect();
        let mut ms = self.replay_ms.clone();
        ms.sort_by(f64::total_cmp);
        let median = ms.get(ms.len() / 2).map_or("null".to_string(), |m| format!("{:.3}", m));
        format!(
            "{{\n  \"count\": {},\n  \"seed\": {},\n  \"fragment\": \"{:?}\",\n  \"structural_mutations\": {},\n  \"one_process_each\": {},\n  \"checker\": {:?},\n  \"valid_total\": {},\n  \"valid_accepted\": {},\n  \"mutated_total\": {},\n  \"mutated_accepted\": {},\n  \"mutants_claiming_a_false_equation\": {},\n  \"false_equations_accepted\": {},\n  \"emitter_errors\": {},\n  \"valid_by_source\": {},\n  \"mutated_by_class\": {},\n  \"steps_total\": {},\n  \"longest_certificate\": {},\n  \"rules_used\": {},\n  \"steps_by_rule\": {{{}}},\n  \"median_process_ms_on_this_machine\": {},\n  \"passed\": {}\n}}",
            config.count,
            config.seed,
            config.fragment,
            config.structural,
            !config.batch,
            checker.path().display().to_string(),
            self.valid_total(),
            self.valid_accepted(),
            self.mutated_total(),
            self.mutated_accepted(),
            self.false_equations.accepted + self.false_equations.refused,
            self.false_equations.accepted,
            self.emitter_errors.len(),
            table(&self.valid),
            table(&self.mutated),
            self.steps,
            self.longest,
            self.rules.len(),
            rules.join(", "),
            median,
            self.passed()
        )
    }
}

/// `Ok(true)` if accepted, `Ok(false)` if refused with one of the checker's own exit codes. A
/// crash or a missing executable is an error, not a refusal.
fn verdict(checker: &AxiomaChecker, text: &str) -> Result<bool, AxiomaError> {
    match checker.check_text(text) {
        Ok(_) => Ok(true),
        Err(AxiomaError::Rejected { exit_code: Some(1 | 2), message })
            if message.starts_with("AXIOMA_") =>
        {
            Ok(false)
        }
        Err(e) => Err(e),
    }
}

/// Certificates checked by one `--batch` process.
const BATCH: usize = 250;

/// Verdicts for `texts` in order, and the wall time of each process in one-process mode.
fn verdicts(
    checker: &AxiomaChecker,
    texts: &[String],
    batch: bool,
) -> Result<(Vec<bool>, Vec<f64>), AxiomaError> {
    if batch {
        let answers = checker.check_batch(texts)?;
        return Ok((answers.iter().map(|a| a.is_ok()).collect(), Vec::new()));
    }
    let mut accepted = Vec::new();
    let mut ms = Vec::new();
    for t in texts {
        let start = Instant::now();
        accepted.push(verdict(checker, t)?);
        ms.push(start.elapsed().as_secs_f64() * 1e3);
    }
    Ok((accepted, ms))
}

/// Check `config.count` valid certificates and one mutation of each. The counts depend only on
/// the configuration and the checker.
pub fn fuzz(config: &FuzzConfig, checker: &AxiomaChecker) -> Result<FuzzReport, AxiomaError> {
    let next = AtomicUsize::new(0);
    let report = Mutex::new(FuzzReport::default());
    let failure: Mutex<Option<AxiomaError>> = Mutex::new(None);
    std::thread::scope(|scope| {
        for _ in 0..config.jobs.max(1) {
            scope.spawn(|| {
                loop {
                    let start = next.fetch_add(BATCH, Ordering::Relaxed);
                    if start >= config.count {
                        return;
                    }
                    let range = start..(start + BATCH).min(config.count);
                    let certs: Vec<_> =
                        range.clone().map(|i| valid_certificate(config, i)).collect();
                    let mutants: Vec<_> =
                        range.zip(&certs).map(|(i, (_, c))| mutate(config, i, c)).collect();
                    let texts: Vec<String> = certs
                        .iter()
                        .zip(&mutants)
                        .flat_map(|((_, c), (_, m, _))| {
                            [c.to_axioma_format().expect("finite constants"), m.clone()]
                        })
                        .collect();
                    let (accepted, ms) = match verdicts(checker, &texts, config.batch) {
                        Ok(v) => v,
                        Err(e) => {
                            *failure.lock().expect("no panics while locked") = Some(e);
                            next.store(config.count, Ordering::Relaxed);
                            return;
                        }
                    };
                    let mut r = report.lock().expect("no panics while locked");
                    r.replay_ms.extend(ms.iter().step_by(2));
                    for (k, ((source, cert), (class, mutant, false_equation))) in
                        certs.iter().zip(&mutants).enumerate()
                    {
                        let index = start + k;
                        let (ok, mutant_ok) = (accepted[2 * k], accepted[2 * k + 1]);
                        let count = |t: &mut Tally, accepted: bool| {
                            if accepted { t.accepted += 1 } else { t.refused += 1 }
                        };
                        count(r.valid.entry(source).or_default(), ok);
                        count(r.mutated.entry(class).or_default(), mutant_ok);
                        if *false_equation {
                            count(&mut r.false_equations, mutant_ok);
                        }
                        for s in &cert.steps {
                            *r.rules.entry(s.rule.lean_name()).or_default() += 1;
                        }
                        r.steps += cert.steps.len();
                        r.longest = r.longest.max(cert.steps.len());
                        if !cert.verify_locally() || claims_false_equation(cert) {
                            r.emitter_errors.push(texts[2 * k].clone());
                        }
                        if !ok {
                            r.failures.push(format!(
                                "valid certificate {} refused:\n{}",
                                index,
                                texts[2 * k]
                            ));
                        }
                        if mutant_ok {
                            r.failures
                                .push(format!("mutant {} ({}) accepted:\n{}", index, class, mutant));
                        }
                    }
                }
            });
        }
    });
    match failure.into_inner().expect("no panics while locked") {
        Some(e) => Err(e),
        None => {
            let mut r = report.into_inner().expect("no panics while locked");
            r.failures.sort();
            Ok(r)
        }
    }
}

pub const USAGE: &str = "usage: cartesian-cli fuzz-certificates [--count N] [--seed S] [--jobs J] [--json FILE]
    [--one-process-each] [--integer-polynomials-only] [--no-structural-mutations]

Defaults: 10000 certificates and as many mutants, all heads and constants, all mutations.
Certificates are sent to `axioma-check --batch` in groups; --one-process-each starts one process
per certificate and reports the median process time. For checkers that predate the strict format
use --one-process-each --integer-polynomials-only --no-structural-mutations.
Exit code 0 only if every valid certificate is accepted and every mutant refused.";

pub fn run(args: &[String]) -> i32 {
    let mut config = FuzzConfig {
        count: 10_000,
        seed: 2026,
        jobs: std::thread::available_parallelism().map_or(1, |n| n.get()),
        fragment: Fragment::Full,
        structural: true,
        batch: true,
    };
    let mut json = None;
    let mut it = args.iter();
    while let Some(arg) = it.next() {
        let mut number = || it.next().and_then(|v| v.parse::<u64>().ok());
        let ok = match arg.as_str() {
            "--count" => number().map(|n| config.count = n as usize).is_some(),
            "--seed" => number().map(|n| config.seed = n).is_some(),
            "--jobs" => number().map(|n| config.jobs = n as usize).is_some(),
            "--json" => {
                json = it.next().cloned();
                json.is_some()
            }
            "--integer-polynomials-only" => {
                config.fragment = Fragment::IntegerPolynomials;
                true
            }
            "--one-process-each" => {
                config.batch = false;
                true
            }
            "--no-structural-mutations" => {
                config.structural = false;
                true
            }
            _ => false,
        };
        if !ok {
            eprintln!("invalid argument {}\n{}", arg, USAGE);
            return 2;
        }
    }
    let result = AxiomaChecker::locate().and_then(|c| fuzz(&config, &c).map(|r| (c, r)));
    let (checker, report) = match result {
        Ok(pair) => pair,
        Err(e) => {
            eprintln!("fuzzing could not run: {}", e);
            return 2;
        }
    };
    let text = report.to_json(&config, &checker);
    println!("{}", text);
    for f in report.failures.iter().take(3) {
        eprintln!("{}", f);
    }
    if let Some(path) = json {
        if let Err(e) = std::fs::write(&path, text + "\n") {
            eprintln!("cannot write {}: {}", path, e);
            return 2;
        }
    }
    if report.passed() { 0 } else { 1 }
}

#[cfg(test)]
mod tests {
    use super::*;

    const CONFIG: FuzzConfig =
        FuzzConfig { count: 400, seed: 1, jobs: 1, fragment: Fragment::Full, structural: true, batch: false };

    #[test]
    fn generated_certificates_are_valid_and_use_every_rule() {
        let mut rules = BTreeMap::new();
        let mut both_directions = 0;
        for i in 0..CONFIG.count {
            let (_, cert) = valid_certificate(&CONFIG, i);
            assert_eq!(cert.check_locally(), Ok(()));
            assert!(!claims_false_equation(&cert), "{} = {}", cert.original, cert.optimized);
            for s in &cert.steps {
                *rules.entry(s.rule.lean_name()).or_insert(0) += 1;
                both_directions |= 1 << (s.dir == RewriteDir::Backward) as u32;
            }
        }
        assert_eq!(rules.len(), 28, "{:?}", rules);
        assert_eq!(both_directions, 3);
    }

    #[test]
    fn mutants_cover_every_class_and_are_invalid() {
        let mut seen = BTreeMap::new();
        for i in 0..CONFIG.count {
            let (_, cert) = valid_certificate(&CONFIG, i);
            let (class, text, _) = mutate(&CONFIG, i, &cert);
            assert_ne!(text, cert.to_axioma_format().unwrap());
            *seen.entry(class).or_insert(0) += 1;
        }
        assert_eq!(seen.len(), SEMANTIC_MUTATIONS.len() + STRUCTURAL_MUTATIONS.len(), "{:?}", seen);
    }

    #[test]
    fn a_missing_checker_is_an_error_and_not_a_refusal() {
        let checker = AxiomaChecker::at("/nonexistent/axioma-check");
        assert!(fuzz(&FuzzConfig { count: 2, ..CONFIG }, &checker).is_err());
    }
}
