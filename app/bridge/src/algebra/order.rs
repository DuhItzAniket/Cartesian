//! The usual order of a product and of a difference, reached by steps that belong to the certificate.

use abscissa::{BinOp, Expr, RewriteCertificate, RewriteDir, RewriteStep, RuleId, UnaryOp};
use abscissa::{apply_rule_root, replace_at_path};

use super::{at, is_constant};

const MOST_CHANGES: usize = 100;

/// Rule, direction and place below the part that is changed.
type Move = (RuleId, RewriteDir, Vec<u8>);

/// Goes on from the result of the certificate: numbers first in a product, no sum with a
/// negative part, and no brackets that change nothing.
pub(super) fn put_in_order(mut cert: RewriteCertificate) -> RewriteCertificate {
    for _ in 0..MOST_CHANGES {
        let Some((path, moves)) = find(&cert.optimized, &mut Vec::new()) else {
            break;
        };
        for (rule, dir, below) in moves {
            let path = [&path[..], &below].concat();
            let Some(after) = at(&cert.optimized, &path).and_then(|e| apply(e, rule, dir)) else {
                return cert;
            };
            let after = replace_at_path(&cert.optimized, &path, after);
            let before = std::mem::replace(&mut cert.optimized, after.clone());
            cert.steps.push(RewriteStep {
                rule,
                dir,
                path,
                before,
                after,
            });
        }
    }
    cert
}

fn apply(e: &Expr, rule: RuleId, dir: RewriteDir) -> Option<Expr> {
    match (rule, e) {
        // Of all sums and products with this value, the negation.
        (RuleId::ConstFold, Expr::Num(v)) => Some(Expr::neg(Expr::num(-v))),
        _ => apply_rule_root(e, rule, dir, e),
    }
}

/// The first part that is out of order, from the root and from the left. Exponents stay as they are.
fn find(e: &Expr, path: &mut Vec<u8>) -> Option<(Vec<u8>, Vec<Move>)> {
    if let Some(moves) = moves(e) {
        return Some((path.clone(), moves));
    }
    let parts: &[(u8, &Expr)] = match e {
        Expr::Num(_) | Expr::Var(_) => &[],
        Expr::Unary(_, a) | Expr::Binary(BinOp::Pow, a, _) => &[(0, a)],
        Expr::Binary(_, a, b) => &[(0, a), (1, b)],
    };
    for (side, part) in parts {
        path.push(*side);
        let found = find(part, path);
        path.pop();
        if found.is_some() {
            return found;
        }
    }
    None
}

fn moves(e: &Expr) -> Option<Vec<Move>> {
    use RewriteDir::{Backward, Forward};
    let Expr::Binary(op, a, b) = e else {
        return None;
    };
    let product = |e: &Expr| matches!(e, Expr::Binary(BinOp::Mul, ..));
    let comm = |rule| vec![(rule, Forward, vec![])];
    Some(match (op, &**b) {
        // Numbers first: x 2, 2 (3 x) and x (2 y).
        (BinOp::Mul, c) if is_constant(c) && !is_constant(a) => comm(RuleId::MulComm),
        (BinOp::Mul, Expr::Binary(BinOp::Mul, ..)) if is_constant(a) => {
            vec![(RuleId::MulAssoc, Backward, vec![])]
        }
        (BinOp::Mul, Expr::Binary(BinOp::Mul, c, _)) if is_constant(c) && !product(a) => vec![
            (RuleId::MulAssoc, Backward, vec![]),
            (RuleId::MulComm, Forward, vec![0]),
        ],
        // (-1) x is -x.
        (BinOp::Mul, _) if **a == Expr::int(-1) => vec![
            (RuleId::ConstFold, Backward, vec![0]),
            (RuleId::MulNegL, Forward, vec![]),
            (RuleId::MulOneL, Forward, vec![0]),
        ],
        // -a + b is b - a.
        (BinOp::Add, b) if sign_at(a).is_some() && sign_at(b).is_none() => comm(RuleId::AddComm),
        // a + (-2 b) is a - 2 b.
        (BinOp::Add, b) if sign_at(b).is_some() => {
            let (depth, number) = sign_at(b)?;
            let place = |factors: usize| [&[1][..], &vec![0; factors]].concat();
            let mut all = Vec::new();
            if number.is_some() {
                all.push((RuleId::ConstFold, Backward, place(depth)));
            }
            for d in (0..depth).rev() {
                all.push((RuleId::MulNegL, Forward, place(d)));
                if number == Some(-1.0) && d + 1 == depth {
                    all.push((RuleId::MulOneL, Forward, place(d + 1)));
                }
            }
            all.push((RuleId::SubDef, Backward, vec![]));
            all
        }
        // a + (b + c) and a + (b - c) need no brackets.
        (BinOp::Add, Expr::Binary(BinOp::Add, ..)) => vec![(RuleId::AddAssoc, Backward, vec![])],
        (BinOp::Add, Expr::Binary(BinOp::Sub, ..)) => vec![
            (RuleId::SubDef, Forward, vec![1]),
            (RuleId::AddAssoc, Backward, vec![]),
            (RuleId::SubDef, Backward, vec![]),
        ],
        _ => return None,
    })
}

/// If the first factor of a product has a minus sign: the number of factors behind it, and its value if
/// it is a number.
fn sign_at(e: &Expr) -> Option<(usize, Option<f64>)> {
    match e {
        Expr::Num(v) if *v < 0.0 => Some((0, Some(*v))),
        Expr::Unary(UnaryOp::Neg, _) => Some((0, None)),
        Expr::Binary(BinOp::Mul, a, _) => sign_at(a).map(|(n, number)| (n + 1, number)),
        _ => None,
    }
}
