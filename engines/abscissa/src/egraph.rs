//! Proof-Carrying Equality Saturation E-Graph for Axis 1 (`Abscissa`).
//!
//! Performs non-destructive algebraic saturation AND emits a step-by-step
//! `RewriteCertificate` whose rule IDs correspond 1-to-1 with formally proven
//! theorems in Lean 4 (`engines/axioma/Axioma/RewriteRules.lean`).

use std::collections::{HashMap, HashSet, VecDeque};

use crate::ast::{BinOp, Expr, UnaryOp, canonical_f64_bits};

/// Formal rule identifiers matching `Axioma/RewriteRules.lean` 1-to-1.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum RuleId {
    AddZeroR,
    AddZeroL,
    SubZeroR,
    SubSelf,
    MulOneR,
    MulOneL,
    MulZeroR,
    MulZeroL,
    AddComm,
    MulComm,
    AddAssoc,
    MulAssoc,
    DistribL,
    DistribR,
    NegNeg,
    SubDef,
    AddNegSelf,
    PowOne,
    PowTwoSq,
    SqDef,
    AddSame,
    ConstFold,
}

impl RuleId {
    pub fn lean_name(self) -> &'static str {
        match self {
            RuleId::AddZeroR => "add_zero_r",
            RuleId::AddZeroL => "add_zero_l",
            RuleId::SubZeroR => "sub_zero_r",
            RuleId::SubSelf => "sub_self",
            RuleId::MulOneR => "mul_one_r",
            RuleId::MulOneL => "mul_one_l",
            RuleId::MulZeroR => "mul_zero_r",
            RuleId::MulZeroL => "mul_zero_l",
            RuleId::AddComm => "add_comm",
            RuleId::MulComm => "mul_comm",
            RuleId::AddAssoc => "add_assoc",
            RuleId::MulAssoc => "mul_assoc",
            RuleId::DistribL => "distrib_l",
            RuleId::DistribR => "distrib_r",
            RuleId::NegNeg => "neg_neg",
            RuleId::SubDef => "sub_def",
            RuleId::AddNegSelf => "add_neg_self",
            RuleId::PowOne => "pow_one",
            RuleId::PowTwoSq => "pow_two_sq",
            RuleId::SqDef => "sq_def",
            RuleId::AddSame => "add_same",
            RuleId::ConstFold => "const_fold",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RewriteDir {
    Forward,
    Backward,
}

impl RewriteDir {
    pub fn as_str(self) -> &'static str {
        match self {
            RewriteDir::Forward => "fwd",
            RewriteDir::Backward => "bwd",
        }
    }
}

/// One atomic verified rewrite step at a concrete subterm path.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RewriteStep {
    pub rule: RuleId,
    pub dir: RewriteDir,
    /// Path from root: 0 = unary arg or binary LHS, 1 = binary RHS.
    pub path: Vec<u8>,
    pub before: Expr,
    pub after: Expr,
}

/// Machine-checkable certificate exported to Lean 4 `Axioma`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RewriteCertificate {
    pub original: Expr,
    pub optimized: Expr,
    pub steps: Vec<RewriteStep>,
}

impl RewriteCertificate {
    /// Emit line-oriented S-expression certificate parsed by `axioma-check` (Lean 4).
    pub fn to_axioma_format(&self) -> String {
        let mut out = String::new();
        out.push_str(&format!("ORIG {}\n", self.original.to_sexpr()));
        out.push_str(&format!("OPT {}\n", self.optimized.to_sexpr()));
        out.push_str(&format!("STEPS {}\n", self.steps.len()));
        for step in &self.steps {
            let path_str = if step.path.is_empty() {
                "-".to_string()
            } else {
                step.path
                    .iter()
                    .map(|b| if *b == 0 { 'L' } else { 'R' })
                    .collect()
            };
            out.push_str(&format!(
                "STEP {} {} {} | {} | {}\n",
                step.rule.lean_name(),
                step.dir.as_str(),
                path_str,
                step.before.to_sexpr(),
                step.after.to_sexpr()
            ));
        }
        out
    }

    /// Independent local soundness check mirroring Lean 4's `CertChecker.lean`.
    pub fn verify_locally(&self) -> bool {
        let mut current = self.original.clone();
        for step in &self.steps {
            if current != step.before {
                return false;
            }
            if !verify_step_at_path(&step.before, &step.after, &step.path, step.rule, step.dir) {
                return false;
            }
            current = step.after.clone();
        }
        current == self.optimized
    }
}

fn verify_step_at_path(
    before: &Expr,
    after: &Expr,
    path: &[u8],
    rule: RuleId,
    dir: RewriteDir,
) -> bool {
    if path.is_empty() {
        return match dir {
            RewriteDir::Forward => matches_rule_root(before, after, rule),
            RewriteDir::Backward => matches_rule_root(after, before, rule),
        };
    }
    match (path[0], before, after) {
        (0, Expr::Unary(op1, a1), Expr::Unary(op2, a2)) if op1 == op2 => {
            verify_step_at_path(a1, a2, &path[1..], rule, dir)
        }
        (0, Expr::Binary(op1, l1, r1), Expr::Binary(op2, l2, r2)) if op1 == op2 && r1 == r2 => {
            verify_step_at_path(l1, l2, &path[1..], rule, dir)
        }
        (1, Expr::Binary(op1, l1, r1), Expr::Binary(op2, l2, r2)) if op1 == op2 && l1 == l2 => {
            verify_step_at_path(r1, r2, &path[1..], rule, dir)
        }
        _ => false,
    }
}

/// Checks whether `lhs -> rhs` is a valid instance of `rule` at the root.
pub fn matches_rule_root(lhs: &Expr, rhs: &Expr, rule: RuleId) -> bool {
    match rule {
        RuleId::AddZeroR => matches!(lhs, Expr::Binary(BinOp::Add, a, z) if z.is_zero() && a.as_ref() == rhs),
        RuleId::AddZeroL => matches!(lhs, Expr::Binary(BinOp::Add, z, a) if z.is_zero() && a.as_ref() == rhs),
        RuleId::SubZeroR => matches!(lhs, Expr::Binary(BinOp::Sub, a, z) if z.is_zero() && a.as_ref() == rhs),
        RuleId::SubSelf => matches!(lhs, Expr::Binary(BinOp::Sub, a, b) if a == b && rhs.is_zero()),
        RuleId::MulOneR => matches!(lhs, Expr::Binary(BinOp::Mul, a, o) if o.is_one() && a.as_ref() == rhs),
        RuleId::MulOneL => matches!(lhs, Expr::Binary(BinOp::Mul, o, a) if o.is_one() && a.as_ref() == rhs),
        RuleId::MulZeroR => matches!(lhs, Expr::Binary(BinOp::Mul, _, z) if z.is_zero() && rhs.is_zero()),
        RuleId::MulZeroL => matches!(lhs, Expr::Binary(BinOp::Mul, z, _) if z.is_zero() && rhs.is_zero()),
        RuleId::AddComm => matches!(
            (lhs, rhs),
            (Expr::Binary(BinOp::Add, a1, b1), Expr::Binary(BinOp::Add, b2, a2)) if a1 == a2 && b1 == b2
        ),
        RuleId::MulComm => matches!(
            (lhs, rhs),
            (Expr::Binary(BinOp::Mul, a1, b1), Expr::Binary(BinOp::Mul, b2, a2)) if a1 == a2 && b1 == b2
        ),
        RuleId::AddAssoc => match (lhs, rhs) {
            (
                Expr::Binary(BinOp::Add, ab, c1),
                Expr::Binary(BinOp::Add, a2, bc),
            ) => match (ab.as_ref(), bc.as_ref()) {
                (Expr::Binary(BinOp::Add, a1, b1), Expr::Binary(BinOp::Add, b2, c2)) => {
                    a1 == a2 && b1 == b2 && c1 == c2
                }
                _ => false,
            },
            _ => false,
        },
        RuleId::MulAssoc => match (lhs, rhs) {
            (
                Expr::Binary(BinOp::Mul, ab, c1),
                Expr::Binary(BinOp::Mul, a2, bc),
            ) => match (ab.as_ref(), bc.as_ref()) {
                (Expr::Binary(BinOp::Mul, a1, b1), Expr::Binary(BinOp::Mul, b2, c2)) => {
                    a1 == a2 && b1 == b2 && c1 == c2
                }
                _ => false,
            },
            _ => false,
        },
        RuleId::DistribL => match (lhs, rhs) {
            (
                Expr::Binary(BinOp::Mul, a1, bc),
                Expr::Binary(BinOp::Add, ab, ac),
            ) => match (bc.as_ref(), ab.as_ref(), ac.as_ref()) {
                (
                    Expr::Binary(BinOp::Add, b1, c1),
                    Expr::Binary(BinOp::Mul, a2, b2),
                    Expr::Binary(BinOp::Mul, a3, c2),
                ) => a1 == a2 && a1 == a3 && b1 == b2 && c1 == c2,
                _ => false,
            },
            _ => false,
        },
        RuleId::DistribR => match (lhs, rhs) {
            (
                Expr::Binary(BinOp::Mul, ab, c1),
                Expr::Binary(BinOp::Add, ac, bc),
            ) => match (ab.as_ref(), ac.as_ref(), bc.as_ref()) {
                (
                    Expr::Binary(BinOp::Add, a1, b1),
                    Expr::Binary(BinOp::Mul, a2, c2),
                    Expr::Binary(BinOp::Mul, b2, c3),
                ) => a1 == a2 && b1 == b2 && c1 == c2 && c1 == c3,
                _ => false,
            },
            _ => false,
        },
        RuleId::NegNeg => match lhs {
            Expr::Unary(UnaryOp::Neg, inner) => {
                matches!(inner.as_ref(), Expr::Unary(UnaryOp::Neg, a) if a.as_ref() == rhs)
            }
            _ => false,
        },
        RuleId::SubDef => match (lhs, rhs) {
            (Expr::Binary(BinOp::Sub, a1, b1), Expr::Binary(BinOp::Add, a2, neg_b)) => {
                matches!(neg_b.as_ref(), Expr::Unary(UnaryOp::Neg, b2) if a1 == a2 && b1 == b2)
            }
            _ => false,
        },
        RuleId::AddNegSelf => match lhs {
            Expr::Binary(BinOp::Add, a1, neg_a) => {
                matches!(neg_a.as_ref(), Expr::Unary(UnaryOp::Neg, a2) if a1 == a2 && rhs.is_zero())
            }
            _ => false,
        },
        RuleId::PowOne => matches!(lhs, Expr::Binary(BinOp::Pow, a, o) if o.is_one() && a.as_ref() == rhs),
        RuleId::PowTwoSq => match (lhs, rhs) {
            (Expr::Binary(BinOp::Pow, a1, two), Expr::Unary(UnaryOp::Square, a2)) => {
                two.as_exact_int() == Some(2) && a1 == a2
            }
            _ => false,
        },
        RuleId::SqDef => match (lhs, rhs) {
            (Expr::Unary(UnaryOp::Square, a1), Expr::Binary(BinOp::Mul, a2, a3)) => {
                a1 == a2 && a1 == a3
            }
            _ => false,
        },
        RuleId::AddSame => match (lhs, rhs) {
            (Expr::Binary(BinOp::Add, a1, a2), Expr::Binary(BinOp::Mul, two, a3)) => {
                a1 == a2 && a1 == a3 && two.as_exact_int() == Some(2)
            }
            _ => false,
        },
        RuleId::ConstFold => eval_exact_const_fold(lhs)
            .map(|folded| &folded == rhs)
            .unwrap_or(false),
    }
}

fn eval_exact_const_fold(expr: &Expr) -> Option<Expr> {
    match expr {
        Expr::Unary(UnaryOp::Neg, a) => Some(Expr::int(-a.as_exact_int()?)),
        Expr::Unary(UnaryOp::Square, a) => {
            let v = a.as_exact_int()?;
            Some(Expr::int(v.checked_mul(v)?))
        }
        Expr::Binary(op, l, r) => {
            let a = l.as_exact_int()?;
            let b = r.as_exact_int()?;
            let res = match op {
                BinOp::Add => a.checked_add(b)?,
                BinOp::Sub => a.checked_sub(b)?,
                BinOp::Mul => a.checked_mul(b)?,
                _ => return None,
            };
            Some(Expr::int(res))
        }
        _ => None,
    }
}

/// Cost objective for extracting expressions from an equality-saturated E-Graph.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CostModel {
    /// Minimal AST node count (cleanest human-readable formula).
    AstSize,
    /// Minimizes repeated variable occurrences to tighten Generalized Interval Arithmetic!
    IntervalTight,
}

impl CostModel {
    pub fn score(self, expr: &Expr) -> usize {
        match self {
            CostModel::AstSize => expr.node_count() * 10 + expr.var_occurrences(),
            CostModel::IntervalTight => expr.var_occurrences() * 50 + expr.node_count() * 5,
        }
    }
}

/// E-Graph node referencing canonical E-Class IDs.
pub type EClassId = usize;

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
enum ENode {
    Num(u64),
    Var(String),
    Unary(UnaryOp, EClassId),
    Binary(BinOp, EClassId, EClassId),
}

/// Compact E-Graph with union-find congruence closure for algebraic equivalence saturation.
#[derive(Debug, Default)]
pub struct EGraph {
    parents: Vec<EClassId>,
    classes: Vec<Vec<ENode>>,
    hashcons: HashMap<ENode, EClassId>,
}

impl EGraph {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn find(&mut self, mut id: EClassId) -> EClassId {
        while self.parents[id] != id {
            let gp = self.parents[self.parents[id]];
            self.parents[id] = gp;
            id = gp;
        }
        id
    }

    fn canonicalize(&mut self, node: ENode) -> ENode {
        match node {
            ENode::Num(b) => ENode::Num(b),
            ENode::Var(s) => ENode::Var(s),
            ENode::Unary(op, a) => ENode::Unary(op, self.find(a)),
            ENode::Binary(op, l, r) => ENode::Binary(op, self.find(l), self.find(r)),
        }
    }

    fn add_node(&mut self, node: ENode) -> EClassId {
        let node = self.canonicalize(node);
        if let Some(&id) = self.hashcons.get(&node) {
            return self.find(id);
        }
        let id = self.parents.len();
        self.parents.push(id);
        self.classes.push(vec![node.clone()]);
        self.hashcons.insert(node, id);
        id
    }

    pub fn add_expr(&mut self, expr: &Expr) -> EClassId {
        match expr {
            Expr::Num(v) => self.add_node(ENode::Num(canonical_f64_bits(*v))),
            Expr::Var(s) => self.add_node(ENode::Var(s.clone())),
            Expr::Unary(op, a) => {
                let a_id = self.add_expr(a);
                self.add_node(ENode::Unary(*op, a_id))
            }
            Expr::Binary(op, l, r) => {
                let l_id = self.add_expr(l);
                let r_id = self.add_expr(r);
                self.add_node(ENode::Binary(*op, l_id, r_id))
            }
        }
    }

    pub fn union(&mut self, a: EClassId, b: EClassId) -> EClassId {
        let ra = self.find(a);
        let rb = self.find(b);
        if ra == rb {
            return ra;
        }
        self.parents[rb] = ra;
        let moved = std::mem::take(&mut self.classes[rb]);
        self.classes[ra].extend(moved);
        ra
    }

    pub fn rebuild(&mut self) {
        loop {
            let mut merges = Vec::new();
            let mut new_hc: HashMap<ENode, EClassId> = HashMap::new();
            for class_id in 0..self.classes.len() {
                if self.parents[class_id] != class_id {
                    continue;
                }
                let nodes = std::mem::take(&mut self.classes[class_id]);
                let mut deduped = Vec::new();
                let mut seen = HashSet::new();
                for n in nodes {
                    let cn = self.canonicalize(n);
                    if seen.insert(cn.clone()) {
                        if let Some(&existing) = new_hc.get(&cn) {
                            let r1 = self.find(existing);
                            let r2 = self.find(class_id);
                            if r1 != r2 {
                                merges.push((r1, r2));
                            }
                        } else {
                            new_hc.insert(cn.clone(), class_id);
                        }
                        deduped.push(cn);
                    }
                }
                self.classes[class_id] = deduped;
            }
            self.hashcons = new_hc;
            if merges.is_empty() {
                break;
            }
            for (a, b) in merges {
                self.union(a, b);
            }
        }
    }

    pub fn class_count(&self) -> usize {
        self.parents
            .iter()
            .enumerate()
            .filter(|(i, p)| *i == **p)
            .count()
    }
}

/// Enumerate all single-step verified neighbors of an expression under the proven Lean 4 rule set.
fn single_step_neighbors(expr: &Expr) -> Vec<(Expr, RuleId, RewriteDir, Vec<u8>)> {
    let mut out = Vec::new();
    collect_neighbors(expr, &mut Vec::new(), expr, &mut out);
    out
}

fn replace_at_path(root: &Expr, path: &[u8], replacement: Expr) -> Expr {
    if path.is_empty() {
        return replacement;
    }
    match (path[0], root) {
        (0, Expr::Unary(op, a)) => Expr::unary(*op, replace_at_path(a, &path[1..], replacement)),
        (0, Expr::Binary(op, l, r)) => {
            Expr::binary(*op, replace_at_path(l, &path[1..], replacement), (**r).clone())
        }
        (1, Expr::Binary(op, l, r)) => {
            Expr::binary(*op, (**l).clone(), replace_at_path(r, &path[1..], replacement))
        }
        _ => root.clone(),
    }
}

fn collect_neighbors(
    root: &Expr,
    path: &mut Vec<u8>,
    sub: &Expr,
    out: &mut Vec<(Expr, RuleId, RewriteDir, Vec<u8>)>,
) {
    let mut push_local = |new_sub: Expr, rule: RuleId, dir: RewriteDir| {
        let full = replace_at_path(root, path, new_sub);
        if &full != root {
            out.push((full, rule, dir, path.clone()));
        }
    };

    // Constant folding (exact integers)
    if let Some(folded) = eval_exact_const_fold(sub) {
        push_local(folded, RuleId::ConstFold, RewriteDir::Forward);
    }

    match sub {
        Expr::Unary(UnaryOp::Neg, inner) => {
            if let Expr::Unary(UnaryOp::Neg, a) = inner.as_ref() {
                push_local((**a).clone(), RuleId::NegNeg, RewriteDir::Forward);
            }
        }
        Expr::Unary(UnaryOp::Square, a) => {
            push_local(Expr::mul((**a).clone(), (**a).clone()), RuleId::SqDef, RewriteDir::Forward);
        }
        Expr::Binary(BinOp::Add, l, r) => {
            if r.is_zero() {
                push_local((**l).clone(), RuleId::AddZeroR, RewriteDir::Forward);
            }
            if l.is_zero() {
                push_local((**r).clone(), RuleId::AddZeroL, RewriteDir::Forward);
            }
            if l == r {
                push_local(Expr::mul(Expr::int(2), (**l).clone()), RuleId::AddSame, RewriteDir::Forward);
            }
            if let Expr::Unary(UnaryOp::Neg, a) = r.as_ref() {
                if a == l {
                    push_local(Expr::int(0), RuleId::AddNegSelf, RewriteDir::Forward);
                }
            }
            // Commutativity
            push_local(Expr::add((**r).clone(), (**l).clone()), RuleId::AddComm, RewriteDir::Forward);
            // Associativity both ways
            if let Expr::Binary(BinOp::Add, a, b) = l.as_ref() {
                push_local(
                    Expr::add((**a).clone(), Expr::add((**b).clone(), (**r).clone())),
                    RuleId::AddAssoc,
                    RewriteDir::Forward,
                );
            }
            if let Expr::Binary(BinOp::Add, b, c) = r.as_ref() {
                push_local(
                    Expr::add(Expr::add((**l).clone(), (**b).clone()), (**c).clone()),
                    RuleId::AddAssoc,
                    RewriteDir::Backward,
                );
            }
            // Factoring (reverse distributivity: a*b + a*c -> a*(b+c) and a*c + b*c -> (a+b)*c)
            if let (Expr::Binary(BinOp::Mul, a1, b), Expr::Binary(BinOp::Mul, a2, c)) =
                (l.as_ref(), r.as_ref())
            {
                if a1 == a2 {
                    push_local(
                        Expr::mul((**a1).clone(), Expr::add((**b).clone(), (**c).clone())),
                        RuleId::DistribL,
                        RewriteDir::Backward,
                    );
                }
                if b == c {
                    push_local(
                        Expr::mul(Expr::add((**a1).clone(), (**a2).clone()), (**b).clone()),
                        RuleId::DistribR,
                        RewriteDir::Backward,
                    );
                }
            }
        }
        Expr::Binary(BinOp::Sub, l, r) => {
            if r.is_zero() {
                push_local((**l).clone(), RuleId::SubZeroR, RewriteDir::Forward);
            }
            if l == r {
                push_local(Expr::int(0), RuleId::SubSelf, RewriteDir::Forward);
            }
            push_local(
                Expr::add((**l).clone(), Expr::neg((**r).clone())),
                RuleId::SubDef,
                RewriteDir::Forward,
            );
        }
        Expr::Binary(BinOp::Mul, l, r) => {
            if r.is_one() {
                push_local((**l).clone(), RuleId::MulOneR, RewriteDir::Forward);
            }
            if l.is_one() {
                push_local((**r).clone(), RuleId::MulOneL, RewriteDir::Forward);
            }
            if r.is_zero() {
                push_local(Expr::int(0), RuleId::MulZeroR, RewriteDir::Forward);
            }
            if l.is_zero() {
                push_local(Expr::int(0), RuleId::MulZeroL, RewriteDir::Forward);
            }
            if l == r {
                push_local(Expr::sq((**l).clone()), RuleId::SqDef, RewriteDir::Backward);
            }
            // Commutativity
            push_local(Expr::mul((**r).clone(), (**l).clone()), RuleId::MulComm, RewriteDir::Forward);
            // Associativity both ways
            if let Expr::Binary(BinOp::Mul, a, b) = l.as_ref() {
                push_local(
                    Expr::mul((**a).clone(), Expr::mul((**b).clone(), (**r).clone())),
                    RuleId::MulAssoc,
                    RewriteDir::Forward,
                );
            }
            if let Expr::Binary(BinOp::Mul, b, c) = r.as_ref() {
                push_local(
                    Expr::mul(Expr::mul((**l).clone(), (**b).clone()), (**c).clone()),
                    RuleId::MulAssoc,
                    RewriteDir::Backward,
                );
            }
            // Forward distributivity
            if let Expr::Binary(BinOp::Add, b, c) = r.as_ref() {
                push_local(
                    Expr::add(
                        Expr::mul((**l).clone(), (**b).clone()),
                        Expr::mul((**l).clone(), (**c).clone()),
                    ),
                    RuleId::DistribL,
                    RewriteDir::Forward,
                );
            }
            if let Expr::Binary(BinOp::Add, a, b) = l.as_ref() {
                push_local(
                    Expr::add(
                        Expr::mul((**a).clone(), (**r).clone()),
                        Expr::mul((**b).clone(), (**r).clone()),
                    ),
                    RuleId::DistribR,
                    RewriteDir::Forward,
                );
            }
        }
        Expr::Binary(BinOp::Pow, l, r) => {
            if r.is_one() {
                push_local((**l).clone(), RuleId::PowOne, RewriteDir::Forward);
            }
            if r.as_exact_int() == Some(2) {
                push_local(Expr::sq((**l).clone()), RuleId::PowTwoSq, RewriteDir::Forward);
            }
        }
        _ => {}
    }

    // Recurse into children
    match sub {
        Expr::Unary(_, a) => {
            path.push(0);
            collect_neighbors(root, path, a, out);
            path.pop();
        }
        Expr::Binary(_, l, r) => {
            path.push(0);
            collect_neighbors(root, path, l, out);
            path.pop();
            path.push(1);
            collect_neighbors(root, path, r, out);
            path.pop();
        }
        _ => {}
    }
}

/// Saturate algebraic equivalences with E-Graph class tracking and extract the lowest-cost
/// equivalent expression together with a step-by-step `RewriteCertificate` checkable by Lean 4.
pub fn simplify_certified(
    expr: &Expr,
    cost_model: CostModel,
    max_states: usize,
) -> RewriteCertificate {
    let mut egraph = EGraph::new();
    let root_class = egraph.add_expr(expr);

    // Map concrete Expr -> Option<(prev_expr, rule, dir, path)> for exact shortest proof trace.
    let mut visited: HashMap<Expr, Option<(Expr, RuleId, RewriteDir, Vec<u8>)>> = HashMap::new();
    let mut queue: VecDeque<Expr> = VecDeque::new();

    visited.insert(expr.clone(), None);
    queue.push_back(expr.clone());

    let mut best = expr.clone();
    let mut best_cost = cost_model.score(expr);
    let max_nodes = expr.node_count() + 8;

    while let Some(cur) = queue.pop_front() {
        let cur_cost = cost_model.score(&cur);
        if cur_cost < best_cost {
            best = cur.clone();
            best_cost = cur_cost;
        }
        if visited.len() >= max_states {
            break;
        }
        for (next, rule, dir, path) in single_step_neighbors(&cur) {
            if next.node_count() > max_nodes {
                continue;
            }
            if !visited.contains_key(&next) {
                let id = egraph.add_expr(&next);
                egraph.union(root_class, id);
                visited.insert(next.clone(), Some((cur.clone(), rule, dir, path)));
                if cost_model.score(&next) < best_cost {
                    best = next.clone();
                    best_cost = cost_model.score(&next);
                }
                queue.push_back(next);
                if visited.len() >= max_states {
                    break;
                }
            }
        }
    }

    egraph.rebuild();

    // Reconstruct shortest verified proof trace from `expr` to `best`.
    let mut rev_steps = Vec::new();
    let mut cursor = best.clone();
    while let Some(Some((prev, rule, dir, path))) = visited.get(&cursor) {
        rev_steps.push(RewriteStep {
            rule: *rule,
            dir: *dir,
            path: path.clone(),
            before: prev.clone(),
            after: cursor.clone(),
        });
        cursor = prev.clone();
    }
    rev_steps.reverse();

    RewriteCertificate {
        original: expr.clone(),
        optimized: best,
        steps: rev_steps,
    }
}

/// Fast non-certified numeric cleanup pass (handles floating-point identities like `0.5 * 2 = 1`).
pub fn simplify_numeric(expr: &Expr) -> Expr {
    match expr {
        Expr::Num(v) => Expr::num(*v),
        Expr::Var(s) => Expr::Var(s.clone()),
        Expr::Unary(op, a) => {
            let a = simplify_numeric(a);
            if let Expr::Num(v) = a {
                let res = match op {
                    UnaryOp::Neg => -v,
                    UnaryOp::Sin => v.sin(),
                    UnaryOp::Cos => v.cos(),
                    UnaryOp::Exp => v.exp(),
                    UnaryOp::Ln => v.ln(),
                    UnaryOp::Sqrt => v.sqrt(),
                    UnaryOp::Abs => v.abs(),
                    UnaryOp::Square => v * v,
                };
                if res.is_finite() {
                    return Expr::num(res);
                }
            }
            if *op == UnaryOp::Neg {
                if let Expr::Unary(UnaryOp::Neg, inner) = a {
                    return *inner;
                }
            }
            Expr::unary(*op, a)
        }
        Expr::Binary(op, l, r) => {
            let l = simplify_numeric(l);
            let r = simplify_numeric(r);
            if let (Expr::Num(a), Expr::Num(b)) = (&l, &r) {
                let res = match op {
                    BinOp::Add => a + b,
                    BinOp::Sub => a - b,
                    BinOp::Mul => a * b,
                    BinOp::Div => a / b,
                    BinOp::Pow => a.powf(*b),
                    BinOp::Min => a.min(*b),
                    BinOp::Max => a.max(*b),
                };
                if res.is_finite() {
                    return Expr::num(res);
                }
            }
            match op {
                BinOp::Add => {
                    if l.is_zero() {
                        return r;
                    }
                    if r.is_zero() {
                        return l;
                    }
                }
                BinOp::Sub => {
                    if r.is_zero() {
                        return l;
                    }
                    if l.is_zero() {
                        return simplify_numeric(&Expr::neg(r));
                    }
                    if l == r {
                        return Expr::num(0.0);
                    }
                }
                BinOp::Mul => {
                    if l.is_zero() || r.is_zero() {
                        return Expr::num(0.0);
                    }
                    if l.is_one() {
                        return r;
                    }
                    if r.is_one() {
                        return l;
                    }
                    // Combine nested scalar factors: (c1 * e) * c2 -> (c1*c2) * e
                    if let (Expr::Binary(BinOp::Mul, c1, inner), Expr::Num(c2)) = (&l, &r) {
                        if let Expr::Num(v1) = c1.as_ref() {
                            return simplify_numeric(&Expr::mul(Expr::num(v1 * c2), (**inner).clone()));
                        }
                    }
                    if let (Expr::Num(c1), Expr::Binary(BinOp::Mul, c2, inner)) = (&l, &r) {
                        if let Expr::Num(v2) = c2.as_ref() {
                            return simplify_numeric(&Expr::mul(Expr::num(c1 * v2), (**inner).clone()));
                        }
                    }
                }
                BinOp::Div => {
                    if l.is_zero() {
                        return Expr::num(0.0);
                    }
                    if r.is_one() {
                        return l;
                    }
                }
                BinOp::Pow => {
                    if r.is_zero() {
                        return Expr::num(1.0);
                    }
                    if r.is_one() {
                        return l;
                    }
                }
                _ => {}
            }
            Expr::binary(*op, l, r)
        }
    }
}
