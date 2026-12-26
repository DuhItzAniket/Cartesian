"""Proofs written by hand, for the tests of the renderer.

The proofs are trees of steps. `build` executes them with a small engine of its own, which follows the conventions
stated in `cartesian_ai/prover/engine.py` and shares no code with that module, so that a common mistake of engine and
renderer about names or orders is noticed by Lean.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartesian_ai.prover.engine import Action, Goal, Outcome  # noqa: E402
from cartesian_ai.prover.render import ProofTree, render_body  # noqa: E402
from cartesian_ai.prover.terms import (  # noqa: E402
    CONSTRUCTORS,
    CONSTRUCTORS_OF,
    SEL_RULES,
    FunDef,
    Lemma,
    Rule,
    Theorem,
    Theory,
    def_rules,
    is_constructor,
    parse,
    replace_at,
    size,
    substitute,
    subterm_at,
    subterms,
    variables,
)

ARITY = {"f0": 2, "f1": 1, "f2": 2, "f3": 2, "f4": 1, "f5": 2, "f6": 2, "f7": 1, "f8": 2, "f9": 1}


def term(s):
    return parse(s, ARITY)


def fun(name, args, ret, rec_arg, *eqs):
    return FunDef(name, tuple(args), ret, rec_arg, tuple((term(a), term(b)) for a, b in eqs))


FUNS = (
    # addition, length, reverse onto an accumulator, append
    fun("f0", "NN", "N", 0, ("f0 Z p0", "p0"), ("f0 S p0 p1", "S f0 p0 p1")),
    fun("f1", "L", "N", 0, ("f1 NIL", "Z"), ("f1 CONS p0 p1", "S f1 p1")),
    fun("f2", "LL", "L", 0, ("f2 NIL p0", "p0"), ("f2 CONS p0 p1 p2", "f2 p1 CONS p0 p2")),
    fun("f3", "LL", "L", 0, ("f3 NIL p0", "p0"), ("f3 CONS p0 p1 p2", "CONS p0 f3 p1 p2")),
    # mirror image, less or equal, insertion into a sorted list
    fun("f4", "T", "T", 0, ("f4 LEAF", "LEAF"), ("f4 NODE p0 p1 p2", "NODE f4 p2 p1 f4 p0")),
    fun("f5", "NN", "B", 0, ("f5 Z p0", "TRUE"), ("f5 S p0 Z", "FALSE"), ("f5 S p0 S p1", "f5 p0 p1")),
    fun(
        "f6", "NL", "L", 1,
        ("f6 p0 NIL", "CONS p0 NIL"),
        ("f6 p0 CONS p1 p2", "SEL f5 p0 p1 CONS p0 CONS p1 p2 CONS p1 f6 p0 p2"),
    ),
    # number of inner nodes, exclusive or, negation
    fun("f7", "T", "N", 0, ("f7 LEAF", "Z"), ("f7 NODE p0 p1 p2", "S f0 f7 p0 f7 p2")),
    fun("f8", "BB", "B", 0, ("f8 TRUE p0", "f9 p0"), ("f8 FALSE p0", "p0")),
    fun("f9", "B", "B", 0, ("f9 TRUE", "FALSE"), ("f9 FALSE", "TRUE")),
)  # fmt: skip
# `f8` calls `f9`, so `f9` comes first in the theory.
FUNS = (*FUNS[:8], FUNS[9], FUNS[8])


# A second, minimal engine


def match(pattern, t, sub):
    if pattern[0].startswith("p"):
        return sub.setdefault(pattern[0], t) == t
    return pattern[0] == t[0] and len(pattern) == len(t) and all(match(p, a, sub) for p, a in zip(pattern[1:], t[1:]))


def clash(a, b):
    if not (is_constructor(a) and is_constructor(b)):
        return False
    return a[0] != b[0] or any(clash(x, y) for x, y in zip(a[1:], b[1:]))


def closer(g):
    facts = [(r.lhs, r.rhs) for r in (*g.hyps, *g.ihs) if not r.binders]
    if g.lhs == g.rhs:
        return "rfl"
    if (g.lhs, g.rhs) in facts or (g.rhs, g.lhs) in facts:
        return "hyp"
    return "absurd" if any(clash(a, b) for a, b in facts) else None


def fresh(prefix, used, count):
    names = (f"{prefix}{i}" for i in range(100))
    return [name for name in names if name not in used][:count]


def on_rule(r, f):
    binders = tuple(b if b[0] == "var" else ("prem", f(b[1]), f(b[2])) for b in r.binders)
    return Rule(r.name, r.kind, binders, f(r.lhs), f(r.rhs))


def mentions(r, names):
    sides = [r.lhs, r.rhs] + [s for b in r.binders if b[0] == "prem" for s in b[1:]]
    return any(x in names for s in sides for x in variables(s))


def constructor_kids(g, kind, var, gen=(), clear=()):
    types = dict(g.vars)
    kids = []
    for head in CONSTRUCTORS_OF[types[var]]:
        arg_types = CONSTRUCTORS[head][1]
        names = fresh("v", types, len(arg_types))
        new = (head, *((x,) for x in names))

        def put(t, value=new):
            return substitute(t, {var: value})

        ihs = [on_rule(r, put) for r in g.ihs if r.name not in clear]
        if kind == "ind":
            free = fresh("ih", {r.name for r in ihs}, len(names))
            bound = {x: (f"p{i}",) for i, x in enumerate(gen)}
            for x, ty in zip(names, arg_types):
                if ty != types[var]:
                    continue

                def instance(t, value=(x,)):
                    return substitute(t, {**bound, var: value})

                binders = [("var", bound[y][0], types[y]) for y in gen]
                binders += [("prem", instance(r.lhs), instance(r.rhs)) for r in g.hyps if mentions(r, {var, *gen})]
                ihs.append(Rule(free.pop(0), "ih", tuple(binders), instance(g.lhs), instance(g.rhs)))
        rest = tuple(v for v in g.vars if v[0] != var)
        kids.append(
            Goal(
                rest + tuple(zip(names, arg_types)),
                tuple(on_rule(r, put) for r in g.hyps),
                tuple(ihs),
                put(g.lhs),
                put(g.rhs),
            )
        )
    return kids


def rewrite(g, rules, src, place="g", pos=None, rev=False):
    """Action, premise goals and main goal of a rewrite at `pos`, or at the first position that matches."""
    by_name = {r.name: r for r in (*rules, *g.hyps, *g.ihs)}
    rule = by_name[src]
    old, new = (rule.rhs, rule.lhs) if rev else (rule.lhs, rule.rhs)
    lhs, rhs = (g.lhs, g.rhs) if place == "g" else (by_name[place].lhs, by_name[place].rhs)
    width = size(lhs)
    for i in range(width + size(rhs)) if pos is None else [pos]:
        sub = {}
        if match(old, subterm_at(lhs, i) if i < width else subterm_at(rhs, i - width), sub):
            break
    else:
        return None
    new = substitute(new, sub)
    lhs, rhs = (replace_at(lhs, i, new), rhs) if i < width else (lhs, replace_at(rhs, i - width, new))
    args = tuple(sub[b[1]] for b in rule.binders if b[0] == "var")
    premises = [
        Goal(g.vars, g.hyps, g.ihs, substitute(b[1], sub), substitute(b[2], sub))
        for b in rule.binders
        if b[0] == "prem"
    ]
    if place == "g":
        main = Goal(g.vars, g.hyps, g.ihs, lhs, rhs)
    else:
        hyps = tuple(Rule(r.name, r.kind, r.binders, lhs, rhs) if r.name == place else r for r in g.hyps)
        main = Goal(g.vars, hyps, g.ihs, g.lhs, g.rhs)
    return Action("rw", src=src, rev=rev, place=place, pos=i, args=args), [*premises, main]


# Steps. Each returns a function from a goal and the rules to a proof tree.


def qed(g, rules):
    name = closer(g)
    assert name is not None, (g.lhs, g.rhs, g.hyps)
    return ProofTree(g, name, None, ())


def _node(g, action, goals, kids, rules):
    assert len(goals) == len(kids), (action, len(goals), len(kids))
    return ProofTree(g, None, action, tuple(k(goal, rules) for k, goal in zip(kids, goals)))


def ind(var, *kids, gen="", clear=""):
    def run(g, rules):
        a = Action("ind", src=var, gen=tuple(gen.split()), clear=tuple(clear.split()))
        return _node(g, a, constructor_kids(g, "ind", var, a.gen, a.clear), kids, rules)

    return run


def cas(var, *kids):
    return lambda g, rules: _node(g, Action("cas", src=var), constructor_kids(g, "cas", var), kids, rules)


def split(test, *kids):
    def run(g, rules):
        t = term(test)
        pos = [*subterms(g.lhs), *subterms(g.rhs)].index(t)
        name = fresh("h", {r.name for r in g.hyps}, 1)[0]

        def put(u, value):
            return value if u == t else (u[0], *(put(a, value) for a in u[1:]))

        goals = [
            Goal(g.vars, (*g.hyps, Rule(name, "hyp", (), t, v)), g.ihs, put(g.lhs, v), put(g.rhs, v))
            for v in (("TRUE",), ("FALSE",))
        ]
        return _node(g, Action("split", pos=pos), goals, kids, rules)

    return run


def rw(src, *kids, **where):
    def run(g, rules):
        action, goals = rewrite(g, rules, src, **where)
        return _node(g, action, goals, kids, rules)

    return run


def norm(kid):
    def run(g, rules):
        start, steps = g, []
        definitions = [r for r in rules if r.kind == "def"]
        places = ("g", *(r.name for r in g.hyps))
        while True:
            for place, rule in ((p, r) for p in places for r in definitions):
                found = rewrite(g, definitions, rule.name, place=place)
                if found:
                    steps.append(found[0])
                    g = found[1][0]
                    break
            else:
                return ProofTree(start, None, Action("norm", steps=tuple(steps)), (kid(g, rules),))

    return run


def cong(*kids):
    def run(g, rules):
        goals = [Goal(g.vars, g.hyps, g.ihs, a, b) for a, b in zip(g.lhs[1:], g.rhs[1:]) if a != b]
        return _node(g, Action("cong"), goals, kids, rules)

    return run


auto = norm(qed)


# Proofs: types of the variables, side condition, left side, right side, steps

LE_STEP = ind(
    "v0",
    auto,
    norm(cas("v1", auto, norm(rw("ih0", qed, qed)))),
    gen="v1",
)

LEMMAS = (
    ("lem0", "N N", "f5 v0 v1|TRUE", "f5 v0 S v1", "TRUE", LE_STEP),
    ("lem1", "N", None, "f0 v0 Z", "v0", ind("v0", auto, norm(cong(qed)))),
    ("lem2", "N N", None, "f0 v0 S v1", "S f0 v0 v1", ind("v0", auto, norm(cong(qed)))),
    ("lem3", "L L L", None, "f2 v0 f3 v1 v2", "f3 f2 v0 v1 v2",
     ind("v0", auto, norm(rw("ih0", auto, rev=True)), gen="v1 v2")),
    ("lem4", "N N N", None, "f0 f0 v0 v1 v2", "f0 v0 f0 v1 v2", ind("v0", auto, norm(cong(qed)))),
)  # fmt: skip

# f0 (v + 1) (f0 a b) = f0 (f0 (v + 1) a) b, unfolded only at the outer calls so that the induction hypothesis applies.
def _outer_calls(second, outer):
    return rw("f0_2", rw("f0_2", rw("f0_2", cong(qed), pos=outer), pos=second), pos=0)


PROOFS = (
    # induction with generalised variables, rewriting with a hypothesis that binds them
    ("L L L", None, "f3 f2 v0 v1 v2", "f2 v0 f3 v1 v2", ind("v0", auto, norm(rw("ih0", auto)), gen="v1 v2")),
    # side condition, premise of an induction hypothesis, clash
    ("N N", "f5 v0 v1|TRUE", "f5 v0 S v1", "TRUE", LE_STEP),
    # case split on a Boolean term
    ("N L", None, "f1 f6 v0 v1", "S f1 v1",
     ind("v1", auto, norm(split("f5 v0 v2", auto, norm(cong(qed)))))),
    # normalisation of target and side condition together
    ("N N", "f5 S S v0 S S v1|TRUE", "f5 v0 f0 S Z v1", "f5 v0 S v1", auto),
    # contradictory side condition on lists
    ("L N L", "f3 v0 CONS v1 v2|NIL", "f0 v1 v1", "v1", cas("v0", auto, auto)),
    # two induction hypotheses, congruence with two differing arguments
    ("T", None, "f4 f4 v0", "v0", ind("v0", auto, norm(cong(qed, qed)))),
    # after a case analysis the order of the variables differs from the order of the context
    ("N N N", "f5 v1 v1|TRUE", "f0 f0 v1 v0 v2", "f0 v1 f0 v0 v2",
     cas("v0",
         ind("v1", auto, norm(cong(rw("ih0", qed, auto))), gen="v2"),
         ind("v1", auto, norm(cong(rw("ih0", qed, auto))), gen="v3 v2"))),
    # lemma whose premise is proved with the same lemma
    ("N N", "f5 v0 v1|TRUE", "f5 v0 S S v1", "TRUE", rw("lem0", rw("lem0", qed, qed), qed)),
    # rewriting of the right side of the target with a lemma
    ("N N", None, "f0 v0 v1", "f0 v1 v0", ind("v0", norm(rw("lem1", qed)), norm(rw("lem2", cong(qed))))),
    # lemma right to left at the root and at an inner position
    ("N N", None, "S f0 v0 v1", "f0 v0 S v1", rw("lem2", qed, rev=True)),
    ("L L L", None, "f1 f3 f2 v0 v1 v2", "f1 f2 v0 f3 v1 v2", rw("lem3", qed, rev=True)),
    ("N N", None, "f0 v0 f0 v1 Z", "f0 v0 v1", rw("lem1", qed)),
    # induction after a rewrite: equations of earlier steps must not enter the induction hypothesis
    ("N N", None, "f0 f0 v0 Z v1", "f0 v0 f0 v1 Z",
     rw("lem1", ind("v0", norm(rw("lem1", qed)), norm(cong(qed))), pos=1)),
    ("N N", "f5 v0 v1|TRUE", "f5 f0 v0 Z S v1", "TRUE", rw("lem1", LE_STEP)),
    # the same after a rewrite with a premise
    ("N N", "f5 v0 v1|TRUE", "SEL f5 v0 S v1 f0 v0 Z v1", "v0",
     rw("lem0", qed, ind("v0", auto, norm(cong(rw("lem1", qed)))))),
    # rewriting of target and hypothesis inside the proof of a premise
    ("N N", "f5 f0 v0 Z v1|TRUE", "f5 v0 S f0 v1 Z", "TRUE",
     rw("lem0", rw("lem1", rw("lem1", qed, place="h0")), qed)),
    # nested induction that drops the outer hypothesis after use
    ("N N", None, "f0 v0 v1", "f0 v1 v0",
     ind("v0",
         norm(ind("v1", auto, norm(cong(qed)))),
         norm(rw("ih0", ind("v1", auto, norm(cong(qed)), clear="ih0"))))),
    # three nested inductions
    ("N N N", None, "f0 v0 f0 v1 v2", "f0 f0 v0 v1 v2",
     ind("v2",
         ind("v1",
             ind("v0", auto, _outer_calls(7, 6)),
             ind("v0", auto, _outer_calls(8, 7), clear="ih0")),
         ind("v0", auto, norm(cong(qed)), clear="ih0"))),
    # Boolean variables: case analysis and induction
    ("B B", None, "f8 v0 v1", "f8 v1 v0", cas("v0", cas("v1", auto, auto), cas("v1", auto, auto))),
    ("B", None, "f9 f9 v0", "v0", ind("v0", auto, auto)),
    # trees: case analysis, congruence below a successor and in the middle argument
    ("T", "f7 v0|Z", "f4 v0", "LEAF", cas("v0", auto, auto)),
    ("T N", None, "f7 NODE v0 v1 LEAF", "S f7 v0", norm(cong(rw("lem1", qed)))),
    ("N N T", None, "NODE v2 f0 v0 v1 LEAF", "NODE v2 f0 v1 v0 LEAF",
     cong(ind("v0", norm(rw("lem1", qed)), norm(rw("lem2", cong(qed)))))),
    # congruence with three differing arguments
    ("T N", None, "NODE f4 f4 v0 f0 v1 Z f4 f4 v0", "NODE v0 v1 v0",
     cong(ind("v0", auto, norm(cong(qed, qed))), rw("lem1", qed), ind("v0", auto, norm(cong(qed, qed))))),
    # two hypotheses about the same term contradict each other
    ("N N", "f5 v0 v1|TRUE", "SEL f5 v0 v1 v0 v1", "v0", split("f5 v0 v1", auto, rw("h0", qed, place="h1"))),
    # split with occurrences on both sides
    ("N N L", None, "SEL f5 v0 v1 f1 v2 Z", "f1 SEL f5 v0 v1 v2 NIL", split("f5 v0 v1", auto, auto)),
    # closers at the root: mirror image of the hypothesis, clash below equal constructors
    ("L L", "f3 v0 v1|v0", "v0", "f3 v0 v1", qed),
    ("N", "S S v0|S Z", "v0", "S v0", qed),
    # rewriting of the right side of a hypothesis, hypotheses as rules in both directions
    ("N N", "v0|f0 v1 Z", "f0 v0 v0", "f0 v1 v1", rw("lem1", rw("h0", rw("h0", qed)), place="h0")),
    ("L L", "f3 v0 v1|NIL", "f1 f3 f3 v0 v1 v1", "f1 v1", rw("h0", auto)),
    ("N N", "f0 v0 v1|v1", "f5 v1 v1", "f5 f0 v0 v1 v1", rw("h0", qed, rev=True, pos=1)),
    # induction on a tree with a generalised variable and two hypotheses that bind it
    ("T N", None, "f0 f7 v0 S v1", "S f0 f7 v0 v1",
     ind("v0", auto, norm(cong(rw("lem4", rw("ih1", rw("ih0", rw("lem4", qed)))))), gen="v1")),
)  # fmt: skip


def goal_of(t):
    hyps = (Rule("h0", "hyp", (), *t.hyp),) if t.hyp else ()
    return Goal(t.vars, hyps, (), t.lhs, t.rhs)


def statement(name, types, hyp, lhs, rhs):
    variables_ = tuple((f"v{i}", ty) for i, ty in enumerate(types.split()))
    hyp = tuple(map(term, hyp.split("|"))) if hyp else None
    return Theorem(name, "T0", variables_, hyp, term(lhs), term(rhs), ())


def lemma_rule(name, t):
    to_bound = {x: (f"p{i}",) for i, (x, _) in enumerate(t.vars)}
    binders = tuple(("var", to_bound[x][0], ty) for x, ty in t.vars)
    if t.hyp:
        binders += (("prem", *(substitute(s, to_bound) for s in t.hyp)),)
    return Rule(name, "lem", binders, substitute(t.lhs, to_bound), substitute(t.rhs, to_bound))


def golden_theory():
    """The theory with its lemmas and theorems, and the proof trees of the theorems."""
    rules = [r for fd in FUNS for r in def_rules(fd)] + list(SEL_RULES)
    bare = Theory("T0", FUNS, (), ())
    lemmas = []
    for name, types, hyp, lhs, rhs, steps in LEMMAS:
        t = statement("T0.s0", types, hyp, lhs, rhs)
        proof = render_body(t, steps(goal_of(t), rules), bare)
        lemmas.append(Lemma(lemma_rule(name, t), proof))
    rules += [lemma.rule for lemma in lemmas]
    theorems = tuple(statement(f"T0.s{i}", *p[:4]) for i, p in enumerate(PROOFS, 1))
    trees = [p[4](goal_of(t), rules) for t, p in zip(theorems, PROOFS)]
    return Theory("T0", FUNS, tuple(lemmas), theorems), trees


def outcome(tree):
    """The outcome of the root action of a tree."""
    kids = tuple(k.goal for k in tree.kids)
    return Outcome(kids, tuple(closer(g) for g in kids))
