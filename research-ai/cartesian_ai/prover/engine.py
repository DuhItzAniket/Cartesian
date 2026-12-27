"""Goals, actions and their effect. The engine is the same for every search policy.

Conventions shared with `render.py`:

- `Goal.vars` holds pairs `(name, type)`. The variables of a new constructor take the place of the variable that was
  split. A fresh name has the smallest index that is unused in the goal before the step, so the split variable still
  counts as used.
- A position is a token index in the left side followed by the right side of the equation that is rewritten.
- An induction hypothesis binds the generalised variables first, in the order of `Action.gen`, then one premise for each
  hypothesis that mentions the induction variable or a generalised variable, in the order of `Goal.hyps`. The renderer
  reverts them explicitly, because the order that Lean chooses for `induction ... generalizing` depends on the history
  of the context.
- `norm` performs its recorded steps in order, each as an action of kind `rw`.
- `rw` has one kid per premise of the rule, in binder order, then the main goal.
- `split` adds the hypothesis `t = true` in the first kid and `t = false` in the second.

The limits `MAX_INDUCTIONS` and `MAX_DEPTH` belong to a branch of the search, not to a goal, so `search.py` applies
them.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import NamedTuple

from .terms import (
    ANY_TYPE,
    BOUND_NAMES,
    CONSTRUCTORS,
    CONSTRUCTORS_OF,
    FUN_NAMES,
    VAR_NAMES,
    Rule,
    Term,
    Theorem,
    replace_at,
    size,
    subterm_at,
    subterms,
    variables,
)

ACTION_KINDS = ("ind", "cas", "split", "rw", "norm", "cong")
CLOSERS = ("rfl", "hyp", "absurd")  # tried in this order

MAX_ACTIONS = 96
MAX_NORM_STEPS = 64
MAX_INDUCTIONS = 3
MAX_DEPTH = 24

_FUNS = frozenset(FUN_NAMES)
_BOUND = frozenset(BOUND_NAMES)
_GOAL_VARS = frozenset(VAR_NAMES)
_TRUE: Term = ("TRUE",)
_FALSE: Term = ("FALSE",)


class EngineError(ValueError):
    """An action that does not fit the goal."""


@dataclass(frozen=True)
class Goal:
    vars: tuple
    hyps: tuple[Rule, ...]
    ihs: tuple[Rule, ...]
    lhs: Term
    rhs: Term


@dataclass(frozen=True)
class Action:
    """One proof step. Fields that a kind does not use keep their defaults.

    ind    `src` variable, `gen` generalised variables, `clear` induction hypotheses that are dropped
    cas    `src` variable
    split  `pos` first occurrence of the Bool subterm in the target
    rw     `src` rule, `rev` right to left, `place` "g" or the name of a hypothesis, `pos` position,
           `args` terms for the "var" binders of the rule in order
    norm   `steps` the rewrites performed
    cong   no fields
    """

    kind: str
    src: str = ""
    rev: bool = False
    place: str = "g"
    pos: int = 0
    gen: tuple[str, ...] = ()
    clear: tuple[str, ...] = ()
    args: tuple = ()
    steps: tuple = ()


@dataclass(frozen=True)
class Outcome:
    kids: tuple[Goal, ...]
    done: tuple[str | None, ...]  # for each kid, the closer that proves it, or None


# Matching


def match(pattern: Term, term: Term, sub: dict[str, Term]) -> bool:
    """Extends `sub` so that the pattern becomes `term`. Only p0..p7 are bound. After a failure `sub` is incomplete."""
    head = pattern[0]
    if head in _BOUND:
        seen = sub.get(head)
        if seen is None:
            sub[head] = term
            return True
        return seen == term
    if head != term[0]:
        return False
    for i in range(1, len(pattern)):
        if not match(pattern[i], term[i], sub):
            return False
    return True


def instantiate(t: Term, sub: Mapping[str, Term]) -> Term:
    """`t` with variables replaced. The same as `terms.substitute`, without its test for unchanged arguments."""
    n = len(t)
    if n == 1:
        return sub.get(t[0], t)
    if n == 2:
        return (t[0], instantiate(t[1], sub))
    if n == 3:
        return (t[0], instantiate(t[1], sub), instantiate(t[2], sub))
    return (t[0], *[instantiate(a, sub) for a in t[1:]])


class _Side(NamedTuple):
    """A rule read in one direction."""

    name: str
    kind: str
    rev: bool
    pattern: Term
    template: Term
    names: tuple[str, ...]  # bound variables in binder order
    types: tuple[str, ...]  # their types if a match does not guarantee them, else empty


def _has(t: Term, heads: frozenset) -> bool:
    return t[0] in heads or any(_has(a, heads) for a in t[1:])


def _needs_types(pattern: Term) -> bool:
    # A match below a function or constructor fixes the types of the bound variables. A bare variable and `cond` do not.
    return pattern[0] in _BOUND or any(s[0] == "SEL" for s in subterms(pattern))


@lru_cache(maxsize=65536)
def _sides(rule: Rule) -> tuple[_Side | None, _Side | None]:
    """The directions in which `rule` may be used: left to right, right to left."""
    bound = [(b[1], b[2]) for b in rule.binders if b[0] == "var"]
    names = tuple(name for name, _ in bound)
    types = tuple(ty for _, ty in bound)
    found: list[_Side | None] = []
    for rev, pattern, template in ((False, rule.lhs, rule.rhs), (True, rule.rhs, rule.lhs)):
        usable = set(names) <= set(variables(pattern))
        if rev and usable:
            if rule.kind == "hyp":
                usable = _has(pattern, _FUNS | _GOAL_VARS)
            else:
                usable = pattern[0] not in _BOUND and _has(pattern, _FUNS)
        needed = types if ANY_TYPE not in types and _needs_types(pattern) else ()
        found.append(_Side(rule.name, rule.kind, rev, pattern, template, names, needed) if usable else None)
    return found[0], found[1]


def is_usable(rule: Rule) -> bool:
    """Whether some direction of the rule can be listed at all: matching must bind all its variables."""
    return any(side is not None for side in _sides(rule))


def _usable(rules: Sequence[Rule], rev: bool) -> list[_Side]:
    return [side for r in rules if (side := _sides(r)[rev]) is not None]


class _Rules:
    """Definitions and lemmas in the form that the engine uses."""

    def __init__(self, rules: Sequence[Rule]) -> None:
        self.by_name = {r.name: r for r in rules}
        if len(self.by_name) != len(rules):
            raise EngineError("two rules have the same name")
        self.unfold: dict[str, list[_Side]] = {}  # defining equations by function
        defs, lemmas = [], []
        for r in rules:
            if r.kind == "def":
                side = _sides(r)[0]
                if side is None:
                    raise EngineError(f"{r.name} does not bind all variables on its left side")
                self.unfold.setdefault(r.lhs[0], []).append(side)
                defs.append(r)
            else:
                lemmas.append(r)
        self.ret = _return_types(defs)
        self.sides = {rev: (_usable(lemmas, rev), _usable(defs, rev)) for rev in (False, True)}


def _return_types(defs: Sequence[Rule]) -> dict[str, str]:
    """Result types of the functions, read off their equations."""
    ret: dict[str, str] = {}

    def of(t: Term, binders: Mapping[str, str]) -> str | None:
        head = t[0]
        if head in CONSTRUCTORS:
            return CONSTRUCTORS[head][0]
        if head == "SEL":
            return of(t[2], binders) or of(t[3], binders)
        return binders.get(head) or ret.get(head)

    changed = True
    while changed:
        changed = False
        for r in defs:
            head = r.lhs[0]
            if head in _FUNS and head not in ret:
                ty = of(r.rhs, {b[1]: b[2] for b in r.binders})
                if ty is not None and ty != ANY_TYPE:
                    ret[head] = ty
                    changed = True
    return ret


_compiled: dict[int, tuple[tuple, _Rules]] = {}


def _compile(rules: Sequence[Rule]) -> _Rules:
    # A search passes the same tuple in every call. Hashing the rules each time would cost more than the step itself,
    # so the cache is keyed by identity; the stored reference keeps the identity valid.
    if type(rules) is not tuple:
        return _Rules(rules)
    hit = _compiled.get(id(rules))
    if hit is not None:
        return hit[1]
    if len(_compiled) >= 256:
        _compiled.clear()
    made = _Rules(rules)
    _compiled[id(rules)] = (rules, made)
    return made


def _type(t: Term, var_types: Mapping[str, str], ret: Mapping[str, str]) -> str | None:
    """Type of a term that is known to be well typed."""
    head = t[0]
    while head == "SEL":
        t = t[2]
        head = t[0]
    if head in CONSTRUCTORS:
        return CONSTRUCTORS[head][0]
    return ret.get(head) or var_types.get(head)


# Closers


def _clash(a: Term, b: Term) -> bool:
    """Whether `a = b` is impossible because two constructors differ."""
    if a[0] not in CONSTRUCTORS or b[0] not in CONSTRUCTORS:
        return False
    return a[0] != b[0] or any(_clash(x, y) for x, y in zip(a[1:], b[1:]))


def close(g: Goal) -> str | None:
    """The first closer that proves the goal. An induction hypothesis without binders is a hypothesis like any other."""
    if g.lhs == g.rhs:
        return "rfl"
    facts = [*g.hyps, *[r for r in g.ihs if not r.binders]] if g.ihs else g.hyps
    for h in facts:
        if (h.lhs == g.lhs and h.rhs == g.rhs) or (h.lhs == g.rhs and h.rhs == g.lhs):
            return "hyp"
    for h in facts:
        if _clash(h.lhs, h.rhs):
            return "absurd"
    return None


def _outcome(kids: Sequence[Goal]) -> Outcome:
    return Outcome(tuple(kids), tuple(close(k) for k in kids))


def initial_goal(t: Theorem) -> tuple[Goal, str | None]:
    """The goal of a theorem and the closer that proves it at once, if any."""
    hyps = () if t.hyp is None else (Rule("h0", "hyp", (), t.hyp[0], t.hyp[1]),)
    g = Goal(tuple(t.vars), hyps, (), t.lhs, t.rhs)
    return g, close(g)


# Fresh names and induction


def _fresh(prefix: str, used: set[str], count: int) -> list[str]:
    names = []
    i = 0
    while len(names) < count:
        name = f"{prefix}{i}"
        if name not in used:
            names.append(name)
        i += 1
    return names


def _split_variable(g: Goal, name: str) -> list[tuple[Term, tuple]] | None:
    """One pair (constructor term, new variables) per constructor, or None if the names v0..v23 do not suffice."""
    ty = dict(g.vars).get(name)
    if ty is None:
        raise EngineError(f"{name} is not a variable of the goal")
    used = {v for v, _ in g.vars}
    cases = []
    for head in CONSTRUCTORS_OF[ty]:
        types = CONSTRUCTORS[head][1]
        fresh = _fresh("v", used, len(types))
        if any(v not in _GOAL_VARS for v in fresh):
            return None
        cases.append(((head, *[(v,) for v in fresh]), tuple(zip(fresh, types))))
    return cases


def _mentions(t: Term, names: set[str]) -> bool:
    return t[0] in names or any(_mentions(a, names) for a in t[1:])


def _rule_mentions(r: Rule, names: set[str]) -> bool:
    if _mentions(r.lhs, names) or _mentions(r.rhs, names):
        return True
    return any(b[0] == "prem" and (_mentions(b[1], names) or _mentions(b[2], names)) for b in r.binders)


def _map_rule(r: Rule, sub: Mapping[str, Term]) -> Rule:
    if not _rule_mentions(r, set(sub)):
        return r
    binders = tuple(b if b[0] == "var" else ("prem", instantiate(b[1], sub), instantiate(b[2], sub)) for b in r.binders)
    return Rule(r.name, r.kind, binders, instantiate(r.lhs, sub), instantiate(r.rhs, sub))


def _new_vars(g: Goal, name: str, new: tuple) -> tuple:
    out: list = []
    for v in g.vars:
        if v[0] == name:
            out.extend(new)
        else:
            out.append(v)
    return tuple(out)


def _cleared(g: Goal, moved: set[str]) -> tuple[str, ...]:
    return tuple(r.name for r in g.ihs if _rule_mentions(r, moved))


def _induction(g: Goal, a: Action) -> Outcome:
    moved = {a.src, *a.gen}
    types = dict(g.vars)
    if a.src in a.gen or len(moved) != 1 + len(a.gen) or not moved <= types.keys() or len(a.gen) > len(BOUND_NAMES):
        raise EngineError("illegal generalisation")
    if types[a.src] == "B":
        raise EngineError("induction on a Bool is a case split")
    if a.clear != _cleared(g, moved):
        raise EngineError("`clear` does not name the induction hypotheses that depend on the variables")
    cases = _split_variable(g, a.src)
    if cases is None:
        raise EngineError("out of variable names")
    kept = tuple(r for r in g.ihs if r.name not in a.clear)
    bound = {v: (p,) for v, p in zip(a.gen, BOUND_NAMES)}
    binders = tuple(("var", p, types[v]) for v, p in zip(a.gen, BOUND_NAMES))
    premises = [h for h in g.hyps if _rule_mentions(h, moved)]
    kids = []
    for term, new in cases:
        recursive = [v for v, ty in new if ty == types[a.src]]
        ihs = list(kept)
        for v, name in zip(recursive, _fresh("ih", {r.name for r in kept}, len(recursive))):
            sub = {a.src: (v,), **bound}
            prems = tuple(("prem", instantiate(h.lhs, sub), instantiate(h.rhs, sub)) for h in premises)
            ihs.append(Rule(name, "ih", binders + prems, instantiate(g.lhs, sub), instantiate(g.rhs, sub)))
        sub = {a.src: term}
        kids.append(
            Goal(
                _new_vars(g, a.src, new),
                tuple(_map_rule(h, sub) for h in g.hyps),
                tuple(ihs),
                instantiate(g.lhs, sub),
                instantiate(g.rhs, sub),
            )
        )
    return _outcome(kids)


def _cases(g: Goal, a: Action) -> Outcome:
    cases = _split_variable(g, a.src)
    if cases is None:
        raise EngineError("out of variable names")
    kids = []
    for term, new in cases:
        sub = {a.src: term}
        kids.append(
            Goal(
                _new_vars(g, a.src, new),
                tuple(_map_rule(h, sub) for h in g.hyps),
                tuple(_map_rule(r, sub) for r in g.ihs),
                instantiate(g.lhs, sub),
                instantiate(g.rhs, sub),
            )
        )
    return _outcome(kids)


# Splits on Bool subterms


def _replace_all(t: Term, old: Term, new: Term) -> Term:
    if t == old:
        return new
    if len(t) == 1:
        return t
    return (t[0], *[_replace_all(a, old, new) for a in t[1:]])


def _side_at(lhs: Term, rhs: Term, pos: int) -> tuple[bool, int]:
    """Whether the position lies on the left side, and the token index within its side."""
    width = size(lhs)
    return (True, pos) if pos < width else (False, pos - width)


def _split(g: Goal, a: Action, rules: _Rules) -> Outcome:
    left, index = _side_at(g.lhs, g.rhs, a.pos)
    try:
        t = subterm_at(g.lhs if left else g.rhs, index)
    except IndexError:
        raise EngineError(f"no position {a.pos}") from None
    if t[0] not in _FUNS and t[0] != "SEL" or _type(t, dict(g.vars), rules.ret) != "B":
        raise EngineError("not a Bool application")
    name = _fresh("h", {h.name for h in g.hyps}, 1)[0]
    return _outcome(
        [
            Goal(
                g.vars,
                (*g.hyps, Rule(name, "hyp", (), t, value)),
                g.ihs,
                _replace_all(g.lhs, t, value),
                _replace_all(g.rhs, t, value),
            )
            for value in (_TRUE, _FALSE)
        ]
    )


# Rewriting


def _find_rule(g: Goal, name: str, rules: _Rules) -> Rule | None:
    rule = rules.by_name.get(name)
    if rule is not None:
        return rule
    for r in (*g.ihs, *g.hyps):
        if r.name == name:
            return r
    return None


def _equation(g: Goal, place: str) -> tuple[Term, Term]:
    if place == "g":
        return g.lhs, g.rhs
    for h in g.hyps:
        if h.name == place:
            return h.lhs, h.rhs
    raise EngineError(f"no hypothesis {place!r}")


def _with_equation(g: Goal, place: str, lhs: Term, rhs: Term) -> Goal:
    if place == "g":
        return Goal(g.vars, g.hyps, g.ihs, lhs, rhs)
    hyps = tuple(Rule(h.name, "hyp", (), lhs, rhs) if h.name == place else h for h in g.hyps)
    return Goal(g.vars, hyps, g.ihs, g.lhs, g.rhs)


def _rewrite(g: Goal, a: Action, rules: _Rules) -> Outcome:
    rule = _find_rule(g, a.src, rules)
    if rule is None or a.src == a.place:
        raise EngineError(f"no usable rule {a.src!r}")
    side = _sides(rule)[a.rev]
    if side is None:
        raise EngineError(f"{a.src} is not used in this direction")
    if len(a.args) != len(side.names):
        raise EngineError(f"{a.src} takes {len(side.names)} arguments")
    lhs, rhs = _equation(g, a.place)
    left, index = _side_at(lhs, rhs, a.pos)
    sub = dict(zip(side.names, a.args))
    try:
        found = subterm_at(lhs if left else rhs, index)
    except IndexError:
        raise EngineError(f"no position {a.pos}") from None
    if instantiate(side.pattern, sub) != found:
        raise EngineError(f"{a.src} does not match at {a.pos}")
    new = instantiate(side.template, sub)
    if left:
        lhs = replace_at(lhs, index, new)
    else:
        rhs = replace_at(rhs, index, new)
    kids = [
        Goal(g.vars, g.hyps, g.ihs, instantiate(b[1], sub), instantiate(b[2], sub))
        for b in rule.binders
        if b[0] == "prem"
    ]
    kids.append(_with_equation(g, a.place, lhs, rhs))
    return _outcome(kids)


class _Normaliser:
    """Leftmost innermost rewriting with the defining equations, left to right."""

    def __init__(self, unfold: Mapping[str, list[_Side]], limit: int) -> None:
        self.unfold = unfold
        self.left = limit
        self.place = "g"
        self.steps: list[tuple] = []  # (rule, place, position, arguments)

    def term(self, t: Term, offset: int) -> tuple[Term, int]:
        """Normal form and its number of tokens. `offset` is the position of `t` in its equation."""
        while True:
            head = t[0]
            if len(t) == 1:
                return t, 1
            width = 1
            args = [head]
            changed = False
            for i in range(1, len(t)):
                a = t[i]
                if len(a) == 1:
                    args.append(a)
                    width += 1
                    continue
                b, w = self.term(a, offset + width)
                changed = changed or b is not a
                args.append(b)
                width += w
            if changed:
                t = tuple(args)
            for side in self.unfold.get(head, ()):
                sub: dict[str, Term] = {}
                if match(side.pattern, t, sub):
                    break
            else:
                return t, width
            if not self.left:
                return t, width
            self.left -= 1
            self.steps.append((side.name, self.place, offset, tuple([sub[p] for p in side.names])))
            t = instantiate(side.template, sub)

    def goal(self, g: Goal) -> Goal:
        lhs, width = self.term(g.lhs, 0)
        rhs, _ = self.term(g.rhs, width)
        hyps = []
        for h in g.hyps:
            self.place = h.name
            a, width = self.term(h.lhs, 0)
            b, _ = self.term(h.rhs, width)
            hyps.append(h if a is h.lhs and b is h.rhs else Rule(h.name, "hyp", (), a, b))
        return Goal(g.vars, tuple(hyps), g.ihs, lhs, rhs)


def _step(name: str, place: str, pos: int, args: tuple) -> Action:
    return Action("rw", src=name, place=place, pos=pos, args=args)


def _norm(g: Goal, a: Action, rules: _Rules) -> Outcome:
    work = _Normaliser(rules.unfold, MAX_NORM_STEPS)
    kid = work.goal(g)
    if not a.steps or tuple([(s.src, s.place, s.pos, s.args) for s in a.steps]) != tuple(work.steps):
        raise EngineError("`steps` is not the normalisation of this goal")
    return _outcome([kid])


def _normalise(g: Goal, rules: _Rules) -> tuple[Goal, Action | None]:
    work = _Normaliser(rules.unfold, MAX_NORM_STEPS)
    kid = work.goal(g)
    return (kid, Action("norm", steps=tuple([_step(*s) for s in work.steps]))) if work.steps else (g, None)


def normalise(g: Goal, rules: Sequence[Rule]) -> tuple[Goal, Action | None]:
    """The goal after `norm` and the action, or the goal itself and None if nothing can be unfolded."""
    return _normalise(g, _compile(rules))


# Congruence


def _congruence(g: Goal) -> Outcome:
    if g.lhs[0] != g.rhs[0] or g.lhs[0] not in CONSTRUCTORS or g.lhs == g.rhs:
        raise EngineError("the sides do not start with the same constructor")
    return _outcome([Goal(g.vars, g.hyps, g.ihs, a, b) for a, b in zip(g.lhs[1:], g.rhs[1:]) if a != b])


# Listing and execution


def _rewrites(
    sides: Sequence[_Side],
    place: str,
    by_head: Mapping[str, list[tuple[int, Term]]],
    var_types: Mapping[str, str],
    ret: Mapping[str, str],
) -> Iterator[Action]:
    for name, kind, rev, pattern, template, names, types in sides:
        head = pattern[0]
        if head in _BOUND:
            # A bare variable matches at every position of its type.
            spots = sorted(spot for group in by_head.values() for spot in group)
        else:
            spots = by_head.get(head, ())
        if not spots or name == place:
            continue
        for pos, found in spots:
            sub: dict[str, Term] = {}
            if not match(pattern, found, sub):
                continue
            args = tuple([sub[p] for p in names])
            if types and any(_type(t, var_types, ret) != ty for t, ty in zip(args, types)):
                continue
            # A rewrite that changes nothing would only lead back to the same goal. Definitions never do that.
            if kind != "def" and instantiate(template, sub) == found:
                continue
            yield Action("rw", name, rev, place, pos, (), (), args)


def _positions(lhs: Term, rhs: Term) -> dict[str, list[tuple[int, Term]]]:
    by_head: dict[str, list[tuple[int, Term]]] = {}
    pos = 0
    stack = [rhs, lhs]
    while stack:
        t = stack.pop()
        spots = by_head.get(t[0])
        if spots is None:
            by_head[t[0]] = [(pos, t)]
        else:
            spots.append((pos, t))
        pos += 1
        if len(t) > 1:
            stack.extend(t[:0:-1])
    return by_head


def _listed(g: Goal, compiled: _Rules) -> Iterator[Action]:
    _, norm = _normalise(g, compiled)
    if norm is not None:
        yield norm
    if g.lhs[0] == g.rhs[0] and g.lhs[0] in CONSTRUCTORS and g.lhs != g.rhs:
        yield Action("cong")

    target = _positions(g.lhs, g.rhs)
    places = [(h.name, _positions(h.lhs, h.rhs)) for h in g.hyps]
    types = dict(g.vars)
    in_target = [v for v, _ in g.vars if v in target]
    present = [v for v, _ in g.vars if v in target or any(v in spots for _, spots in places)]
    # No constructor has more than three arguments, so names can only run out in goals with many variables.
    roomy = len(g.vars) + 3 <= len(VAR_NAMES)
    splittable = present if roomy else [v for v in present if _split_variable(g, v) is not None]
    for v in splittable:
        if types[v] == "B":
            continue
        # Only variables of the target are generalised. A bound variable that occurs in a premise alone could never be
        # found by matching, which would make the induction hypothesis useless.
        gen = tuple(w for w in in_target if w != v)
        if gen and len(gen) <= len(BOUND_NAMES):
            yield Action("ind", v, gen=gen, clear=_cleared(g, {v, *gen}))
        yield Action("ind", v, clear=_cleared(g, {v}))
    for v in splittable:
        yield Action("cas", v)

    bools: dict[Term, int] = {}
    for head, spots in target.items():
        if head == "SEL" or compiled.ret.get(head) == "B":
            for pos, t in spots:
                if head != "SEL" or _type(t, types, compiled.ret) == "B":
                    bools.setdefault(t, pos)
    for pos in sorted(bools.values()):
        yield Action("split", pos=pos)

    sides = {rev: (_usable(g.ihs, rev), _usable(g.hyps, rev), *compiled.sides[rev]) for rev in (False, True)}
    for place_spots in ([("g", target)], places):
        for rev in (False, True):
            for group in sides[rev]:
                for place, spots in place_spots:
                    yield from _rewrites(group, place, spots, types, compiled.ret)


def legal_actions(g: Goal, rules: Sequence[Rule], cap: int = MAX_ACTIONS) -> list[Action]:
    """The actions of a goal in a fixed order, cut after `cap`. `apply` accepts each of them.

    `rules` holds the definitions and given lemmas; hypotheses and induction hypotheses are taken from the goal.

    The order is norm, cong, ind (with generalisation first), cas, split, then rw: the target before the hypotheses,
    left to right before right to left, and induction hypotheses, hypotheses, lemmas, definitions. Rewrites of a
    hypothesis from right to left are therefore the first to be cut.
    """
    found: list[Action] = []
    if cap <= 0:
        return found
    for a in _listed(g, _compile(rules)):
        found.append(a)
        if len(found) >= cap:
            break
    return found


def apply(g: Goal, a: Action, rules: Sequence[Rule]) -> Outcome:
    """Executes one action and runs the closers on each new goal. One call is one unit of the search budget.

    Raises `EngineError` if the action does not fit the goal.
    """
    kind = a.kind
    if kind == "rw":
        return _rewrite(g, a, _compile(rules))
    if kind == "norm":
        return _norm(g, a, _compile(rules))
    if kind == "ind":
        return _induction(g, a)
    if kind == "cas":
        return _cases(g, a)
    if kind == "split":
        return _split(g, a, _compile(rules))
    if kind == "cong":
        return _congruence(g)
    raise EngineError(f"unknown action {kind!r}")


# Keys


def exact_key(g: Goal) -> str:
    """Key with names, used for sharing within one search."""
    # `repr` of nested tuples runs in C and is injective on them.
    return repr(
        (
            g.lhs,
            g.rhs,
            g.vars,
            tuple([(h.name, h.lhs, h.rhs) for h in g.hyps]),
            tuple([(r.name, r.binders, r.lhs, r.rhs) for r in g.ihs]),
        )
    )


def mirrored(g: Goal) -> Goal:
    return replace(g, lhs=g.rhs, rhs=g.lhs)


def alpha_key(g: Goal) -> str:
    """Key up to renaming of variables and hypotheses, used for splits and audits.

    Variables are numbered by first occurrence and carry their type; variables that do not occur are ignored. Function
    names are kept, because a goal does not say what they mean: `keys.py` replaces them by a key of their definition
    before it calls this function. The two orientations of an equation have different keys.
    """
    types = dict(g.vars)
    names: dict[str, str] = {}

    def wire(t: Term, bound: dict[str, str]) -> str:
        out = []
        for s in subterms(t):
            head = s[0]
            if head in types:
                if head not in names:
                    names[head] = f"v{len(names)}{types[head]}"
                head = names[head]
            elif head in _BOUND:
                head = bound.setdefault(head, f"p{len(bound)}")
            out.append(head)
        return " ".join(out)

    parts = [f"{wire(g.lhs, {})} = {wire(g.rhs, {})}"]
    for r in (*g.hyps, *g.ihs):
        bound: dict[str, str] = {}
        text = f"{r.kind} {wire(r.lhs, bound)} = {wire(r.rhs, bound)}"
        for b in r.binders:
            if b[0] == "prem":
                text += f" if {wire(b[1], bound)} = {wire(b[2], bound)}"
        parts.append(text)
    return " | ".join(parts)
