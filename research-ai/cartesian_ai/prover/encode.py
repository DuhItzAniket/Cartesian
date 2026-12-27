"""States of the search as sequences of tokens for the network.

    [DEF SRC_4 EQ FUN_7 Z PAT_0 PAT_0]  [LEM SRC_2 EQ ...]                                       definition block
    [CLS] [HYP SRC_9 EQ ..] [IH SRC_1 IMP EQ .. .. EQ .. ..] [GOAL EQ FUN_7 S VAR_3 VAR_5 ..]    goal block

The definition block depends only on the theorem, so its encoding can be computed once for a whole search. The goal
block ends with the target. Each token carries, beside its number, its depth in the term, its place among the arguments
of its parent, whether the parent is a function that recurses on this argument, and the type of the subterm that starts
there.

Names mean nothing to the network. Functions, variables and rules are numbered by their first occurrence, and a random
table then replaces these numbers. All that is said about a function are its type, the argument on which it recurses,
and its equations. Two theories that differ only in names have equal encodings under the same table.

This file needs only the standard library. `net.py` turns the rows into tensors.
"""

from __future__ import annotations

import random
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from .engine import ACTION_KINDS, Action, Goal
from .search import State
from .terms import CONSTRUCTORS, MAX_BOUND, MAX_FUNS, MAX_VARS, Rule, Term, Theorem, Theory, size, subterms
from .theories import theory_rules

MAX_SOURCES = 32
# Numbers kept free for hypotheses and induction hypotheses.
GOAL_SOURCES = 8

TOKENS = (
    *("PAD", "CLS", "MASK"),
    *("DEF", "LEM", "HYP", "IH", "GOAL"),
    *("EQ", "IMP"),
    *CONSTRUCTORS,
    "SEL",
    *(f"FUN_{i}" for i in range(MAX_FUNS)),
    *(f"VAR_{i}" for i in range(MAX_VARS)),
    *(f"PAT_{i}" for i in range(MAX_BOUND)),
    *(f"SRC_{i}" for i in range(MAX_SOURCES)),
)
VOCABULARY = {token: i for i, token in enumerate(TOKENS)}
PAD, CLS, MASK = 0, 1, 2
_EQ, _IMP = VOCABULARY["EQ"], VOCABULARY["IMP"]
_FUN, _VAR, _PAT, _SRC = (VOCABULARY[f"{name}_0"] for name in ("FUN", "VAR", "PAT", "SRC"))
_RANDOM = ((_FUN, MAX_FUNS), (_VAR, MAX_VARS), (_SRC, MAX_SOURCES))

MAX_TERM_DEPTH = 15
TYPES = {"N": 0, "B": 1, "L": 2, "T": 3, None: 4}
NO_TYPE = TYPES[None]
RECURSIVE = 4  # added to the argument index at the recursive argument of a function
ARGUMENTS = 2 * RECURSIVE
KINDS = {kind: i for i, kind in enumerate(ACTION_KINDS)}

Row = tuple[int, int, int, int, int]  # token, depth, argument index, type, token of the parent
EMPTY: Row = (PAD, 0, 0, NO_TYPE, PAD)
HIDDEN: Row = (MASK, 0, 0, NO_TYPE, PAD)


@dataclass(frozen=True)
class DefBlock:
    """The definition block of a theorem before renumbering, and the names it introduced."""

    rows: tuple[Row, ...]
    functions: Mapping[str, int]  # token of each function of the theory
    returns: Mapping[str, tuple[str, tuple[str, ...]]]  # result and argument types
    recursive: Mapping[str, int]  # index of the recursive argument of each function
    sources: Mapping[str, tuple[int, int]]  # rule name -> its SRC token, position of that token
    dropped: int  # rules that did not fit


@dataclass(frozen=True)
class EncodedState:
    """One state in numbers.

    An action is `(kind, reversed, generalises, in a hypothesis, p1, p2)`. A pointer `p >= 0` is a position in the goal
    block, and `p < 0` stands for position `-1 - p` in the definition block.
    """

    defs: tuple[Row, ...]
    goal: tuple[Row, ...]
    actions: tuple[tuple[int, int, int, int, int, int], ...]
    truncated: bool  # some rule, hypothesis or part of the target did not fit


def relabel_table(rng_seed: object) -> tuple[int, ...]:
    """A permutation of the vocabulary that moves only FUN, VAR and SRC tokens, each among themselves."""
    rng = random.Random(f"tokens {rng_seed}")
    table = list(range(len(TOKENS)))
    for first, count in _RANDOM:
        table[first : first + count] = rng.sample(range(first, first + count), count)
    return tuple(table)


def relabel(rows: Iterable[Row], table: Sequence[int]) -> tuple[Row, ...]:
    return tuple([(table[token], depth, arg, ty, table[parent]) for token, depth, arg, ty, parent in rows])


class _Writer:
    """Appends terms and equations to a block."""

    def __init__(
        self,
        tokens: Mapping[str, int],
        returns: Mapping[str, tuple[str, tuple[str, ...]]],
        recursive: Mapping[str, int],
    ) -> None:
        self.rows: list[Row] = []
        self.tokens = tokens
        self.returns = returns
        self.recursive = recursive

    def mark(self, token: int) -> None:
        self.rows.append((token, 0, 0, NO_TYPE, PAD))

    def term(self, t: Term, types: Mapping[str, str], ty: str | None, depth: int, arg: int, parent: int) -> None:
        head = t[0]
        token = self.tokens[head]
        self.rows.append((token, min(depth, MAX_TERM_DEPTH), arg, TYPES[ty], parent))
        if len(t) > 1:
            below = ("B", ty, ty) if head == "SEL" else self.returns[head][1]
            recursive = self.recursive.get(head)
            for i, a in enumerate(t[1:]):
                self.term(a, types, below[i], depth + 1, i + 1 + RECURSIVE * (i == recursive), token)

    def _type(self, t: Term, types: Mapping[str, str]) -> str | None:
        while t[0] == "SEL":
            t = t[2]
        known = self.returns.get(t[0])
        return known[0] if known else types.get(t[0])

    def equation(self, lhs: Term, rhs: Term, types: Mapping[str, str]) -> int:
        """Writes an equation and returns the position of its left side. The right side follows without a gap."""
        ty = self._type(lhs, types)
        self.mark(_EQ)
        start = len(self.rows)
        self.term(lhs, types, ty, 1, 1, _EQ)
        self.term(rhs, types, ty, 1, 2, _EQ)
        return start

    def rule(self, r: Rule, source: int, types: Mapping[str, str]) -> tuple[int, int]:
        """Writes a rule. Returns the position of its SRC token and of the left side of its conclusion."""
        self.mark(VOCABULARY[r.kind.upper()])
        place = len(self.rows)
        self.mark(_SRC + source)
        # The binder type of `sel_*` rules stands for every type and is shown as none.
        types = {**types, **{b[1]: b[2] if b[2] in TYPES else None for b in r.binders if b[0] == "var"}}
        for b in r.binders:
            if b[0] == "prem":
                self.mark(_IMP)
                self.equation(b[1], b[2], types)
        return place, self.equation(r.lhs, r.rhs, types)


_FIXED = {name: VOCABULARY[name] for name in (*CONSTRUCTORS, "SEL")}
_BOUND_TOKENS = {f"p{i}": _PAT + i for i in range(MAX_BOUND)}


def _rule_terms(r: Rule) -> list[Term]:
    return [r.lhs, r.rhs, *[side for b in r.binders if b[0] == "prem" for side in b[1:]]]


def _reachable(roots: Iterable[Term], theory: Theory) -> list[str]:
    """Functions and possibly `SEL` in the roots and in the definitions of functions found so far, nearest first."""
    equations = {fd.name: fd.eqs for fd in theory.funs}
    found: dict[str, None] = {}

    def visit(terms: Iterable[Term]) -> None:
        for t in terms:
            for s in subterms(t):
                if s[0] in equations or s[0] == "SEL":
                    found.setdefault(s[0])

    visit(roots)
    done = 0
    while done < len(found):
        name = list(found)[done]
        done += 1
        visit(side for eq in equations.get(name, ()) for side in eq)
    return list(found)


def encode_definitions(
    theorem: Theorem, theory: Theory, max_def: int, goal: Goal | None = None, rules: Sequence[Rule] | None = None
) -> DefBlock:
    """The definitions that matter for the theorem, and its lemmas.

    `goal` replaces the statement where the theorem carries none, as in training states from the proof of a lemma.
    """
    rules = theory_rules(theory, theorem.lemmas) if rules is None else rules
    lemmas = [r for r in rules if r.kind == "lem"]
    if theorem.lhs:
        roots = [theorem.lhs, theorem.rhs, *(theorem.hyp or ())]
    elif goal is not None:
        roots = [goal.lhs, goal.rhs, *[t for h in goal.hyps for t in (h.lhs, h.rhs)]]
    else:
        raise ValueError(f"{theorem.id} has no statement")
    order = _reachable([*roots, *[t for r in lemmas for t in _rule_terms(r)]], theory)
    by_head: dict[str, list[Rule]] = {}
    for r in rules:
        if r.kind == "def":
            by_head.setdefault(r.lhs[0], []).append(r)
    chosen = [r for name in order for r in by_head.get(name, ())]

    names = [name for name in order if name != "SEL"]
    names += [fd.name for fd in theory.funs if fd.name not in names]
    functions = {name: _FUN + i for i, name in enumerate(names)}
    returns = {**CONSTRUCTORS, **{fd.name: (fd.ret, fd.args) for fd in theory.funs}}

    recursive = {fd.name: fd.rec_arg for fd in theory.funs}

    def length(r: Rule) -> int:
        equations = 1 + sum(b[0] == "prem" for b in r.binders)
        return 1 + 2 * equations + sum(size(t) for t in _rule_terms(r))

    dropped = 0
    room = MAX_SOURCES - GOAL_SOURCES
    while sum(map(length, (*chosen, *lemmas))) > max_def or len(chosen) + len(lemmas) > room:
        if lemmas:
            lemmas.remove(max(lemmas, key=length))
        else:
            chosen.pop()  # the definition farthest from the statement
        dropped += 1

    w = _Writer({**_FIXED, **_BOUND_TOKENS, **functions}, returns, recursive)
    sources = {}
    for i, r in enumerate((*chosen, *lemmas)):
        place, _ = w.rule(r, i, {})
        sources[r.name] = (_SRC + i, place)
    if not w.rows:
        w.mark(VOCABULARY["DEF"])  # attention needs at least one token
    return DefBlock(tuple(w.rows), functions, returns, recursive, sources, dropped)


def _numbered_variables(g: Goal) -> dict[str, int]:
    known = {name for name, _ in g.vars}
    order: dict[str, int] = {}
    terms = [g.lhs, g.rhs, *[t for r in (*g.hyps, *g.ihs) for t in _rule_terms(r)]]
    for t in terms:
        for s in subterms(t):
            if s[0] in known:
                order.setdefault(s[0], _VAR + len(order))
    return order


def encode_goal(
    state: State, defs: DefBlock, max_goal: int, goal_blind: bool = False
) -> tuple[tuple[Row, ...], tuple[tuple[int, int, int, int, int, int], ...], bool]:
    """Goal block and actions before renumbering, and whether something was cut."""
    g = state.goal
    variables = _numbered_variables(g)
    types = dict(g.vars)
    hyps = [*g.hyps, *g.ihs]
    lengths = [
        1 + 2 * (1 + sum(b[0] == "prem" for b in r.binders)) + sum(size(t) for t in _rule_terms(r)) for r in hyps
    ]
    target = 3 + size(g.lhs) + size(g.rhs)  # CLS GOAL EQ
    cut = 0
    while cut < len(hyps) and target + sum(lengths[cut:]) > max_goal or len(hyps) - cut > GOAL_SOURCES:
        cut += 1
    kept = hyps[cut:]

    w = _Writer({**_FIXED, **_BOUND_TOKENS, **defs.functions, **variables}, defs.returns, defs.recursive)
    w.mark(CLS)
    sources = {}
    starts = {}
    for i, r in enumerate(kept):
        place, start = w.rule(r, len(defs.sources) + i, types)
        sources[r.name] = place
        starts[r.name] = start
    goal_token = len(w.rows)
    w.mark(VOCABULARY["GOAL"])
    starts["g"] = w.equation(g.lhs, g.rhs, types)
    rows = w.rows[:max_goal]

    def position(place: str, pos: int) -> int:
        at = starts.get(place)
        return goal_token if at is None or at + pos >= len(rows) else at + pos

    def occurrence(name: str) -> int:
        token = variables.get(name)
        for block in (range(goal_token, len(rows)), range(goal_token)):
            for i in block:
                if rows[i][0] == token:
                    return i
        return goal_token

    def source(name: str) -> int:
        if name in sources:
            return sources[name]
        return -1 - defs.sources[name][1] if name in defs.sources else 0

    actions = [_action(a, position, occurrence, source, goal_token) for a in state.actions]
    if goal_blind:
        rows = [rows[0], *[HIDDEN] * (len(rows) - 1)]
    return tuple(rows), tuple(actions), cut > 0 or len(w.rows) > max_goal


def _action(a: Action, position, occurrence, source, goal_token: int) -> tuple[int, int, int, int, int, int]:
    p1 = p2 = goal_token
    if a.kind == "rw":
        p1, p2 = source(a.src), position(a.place, a.pos)
    elif a.kind == "split":
        p1 = position("g", a.pos)
    elif a.kind in ("ind", "cas"):
        p1 = occurrence(a.src)
    return KINDS[a.kind], int(a.rev), int(bool(a.gen)), int(a.place != "g"), p1, p2


def encode_state(state: State, rng_seed: object, max_def: int, max_goal: int, goal_blind: bool = False) -> EncodedState:
    """Both blocks of a state with the random numbers that belong to `rng_seed`."""
    defs = encode_definitions(state.theorem, state.theory, max_def, state.goal, state.rules)
    goal, actions, cut = encode_goal(state, defs, max_goal, goal_blind)
    table = relabel_table(rng_seed)
    return EncodedState(relabel(defs.rows, table), relabel(goal, table), actions, cut or defs.dropped > 0)
