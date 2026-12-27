//! Breadth-first rewriting over whole expressions, kept as the baseline for `compare-search`.
//!
//! This is the search that `simplify_certified` used before the e-graph engine: a FIFO queue of
//! complete expression trees, 22 rules in a fixed order, and a cap on the number of trees. Its
//! certificates are shortest in the number of steps among the trees it visits. The only change is
//! that constants are folded only when the result is exact.

use std::collections::{HashMap, VecDeque};

use abscissa::{
    CostModel, Expr, RewriteCertificate, RewriteDir, RewriteStep, RuleId, apply_rule_root,
    replace_at_path,
};

use RewriteDir::{Backward, Forward};

const NEIGHBOURS: [(RuleId, RewriteDir); 27] = [
    (RuleId::ConstFold, Forward),
    (RuleId::NegNeg, Forward),
    (RuleId::SqDef, Forward),
    (RuleId::AddZeroR, Forward),
    (RuleId::AddZeroL, Forward),
    (RuleId::AddSame, Forward),
    (RuleId::AddNegSelf, Forward),
    (RuleId::AddComm, Forward),
    (RuleId::AddAssoc, Forward),
    (RuleId::AddAssoc, Backward),
    (RuleId::DistribL, Backward),
    (RuleId::DistribR, Backward),
    (RuleId::SubZeroR, Forward),
    (RuleId::SubSelf, Forward),
    (RuleId::SubDef, Forward),
    (RuleId::MulOneR, Forward),
    (RuleId::MulOneL, Forward),
    (RuleId::MulZeroR, Forward),
    (RuleId::MulZeroL, Forward),
    (RuleId::SqDef, Backward),
    (RuleId::MulComm, Forward),
    (RuleId::MulAssoc, Forward),
    (RuleId::MulAssoc, Backward),
    (RuleId::DistribL, Forward),
    (RuleId::DistribR, Forward),
    (RuleId::PowOne, Forward),
    (RuleId::PowTwoSq, Forward),
];

type Origin = Option<(Expr, RuleId, RewriteDir, Vec<u8>)>;

fn neighbours(
    root: &Expr,
    sub: &Expr,
    path: &mut Vec<u8>,
    out: &mut Vec<(Expr, RuleId, RewriteDir, Vec<u8>)>,
) {
    let fill = Expr::int(0);
    for (rule, dir) in NEIGHBOURS {
        if let Some(new) = apply_rule_root(sub, rule, dir, &fill) {
            let full = replace_at_path(root, path, new);
            if &full != root {
                out.push((full, rule, dir, path.clone()));
            }
        }
    }
    let children: Vec<&Expr> = match sub {
        Expr::Num(_) | Expr::Var(_) => vec![],
        Expr::Unary(_, a) => vec![a],
        // Exponents are syntax for natural powers and are left alone here.
        Expr::Binary(abscissa::BinOp::Pow, l, _) => vec![l],
        Expr::Binary(_, l, r) => vec![l, r],
    };
    for (i, child) in children.into_iter().enumerate() {
        path.push(i as u8);
        neighbours(root, child, path, out);
        path.pop();
    }
}

/// Explore at most `max_states` whole expressions and return the cheapest with its derivation.
pub fn simplify_breadth_first(
    expr: &Expr,
    cost_model: CostModel,
    max_states: usize,
) -> RewriteCertificate {
    let mut visited: HashMap<Expr, Origin> = HashMap::from([(expr.clone(), None)]);
    let mut queue = VecDeque::from([expr.clone()]);
    let mut best = expr.clone();
    let mut best_cost = cost_model.score(expr);
    let max_nodes = expr.node_count() + 8;
    'search: while let Some(cur) = queue.pop_front() {
        if visited.len() >= max_states {
            break;
        }
        let mut found = Vec::new();
        neighbours(&cur, &cur, &mut Vec::new(), &mut found);
        for (next, rule, dir, path) in found {
            if next.node_count() > max_nodes || visited.contains_key(&next) {
                continue;
            }
            visited.insert(next.clone(), Some((cur.clone(), rule, dir, path)));
            let cost = cost_model.score(&next);
            if cost < best_cost {
                (best, best_cost) = (next.clone(), cost);
            }
            queue.push_back(next);
            if visited.len() >= max_states {
                break 'search;
            }
        }
    }
    let mut steps = Vec::new();
    let mut cursor = best.clone();
    while let Some(Some((before, rule, dir, path))) = visited.get(&cursor) {
        steps.push(RewriteStep {
            rule: *rule,
            dir: *dir,
            path: path.clone(),
            before: before.clone(),
            after: cursor,
        });
        cursor = before.clone();
    }
    steps.reverse();
    RewriteCertificate { original: expr.clone(), optimized: best, steps }
}

#[cfg(test)]
mod tests {
    use super::*;
    use abscissa::parse_expr;

    #[test]
    fn baseline_reproduces_known_results_with_valid_certificates() {
        for (src, want) in [("x * y + x * z", "x * (y + z)"), ("(x + 0) * 1 - x", "0")] {
            let cert = simplify_breadth_first(
                &parse_expr(src).unwrap(),
                CostModel::IntervalTight,
                512,
            );
            assert_eq!(cert.optimized, parse_expr(want).unwrap());
            assert!(cert.verify_locally());
        }
    }
}
