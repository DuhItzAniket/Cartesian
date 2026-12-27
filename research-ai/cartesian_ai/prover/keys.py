"""Keys of definitions and statements, for the split into tiers and for the leakage audit.

- `skeletons`: a definition without names, successors and constants, up to the order of its arguments
- `behaviour`: the outputs of a function on fixed inputs, up to the order of its arguments
- `shape`: a statement without the identity of its functions, with their arguments in the order of the skeleton
- `statement_keys`: a statement up to renaming, orientation, and the names and argument orders of its functions
- `goal_keys`: the same for a goal of a search

Functions are identified by skeleton in statements. Two functions that differ in a constant therefore count as equal,
which makes the audit stricter than a comparison of definitions.
"""

from __future__ import annotations

import hashlib
import itertools
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import lru_cache

from .engine import Goal, alpha_key, initial_goal, mirrored
from .terms import CONSTRUCTORS, FunDef, Rule, Term, Theorem, is_variable, subterms, value_size
from .theories import MAX_VALUE, ValueLimit, compile_funs, fixed_inputs

_CONSTANTS = frozenset(head for head, (_, args) in CONSTRUCTORS.items() if not args)


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:20]


@dataclass(frozen=True)
class FunKey:
    """`order` lists the original argument indices in the canonical order."""

    skeleton: str
    order: tuple[int, ...]


def _erase(t: Term, canon: Mapping[str, FunKey], own: str, order: Sequence[int], names: dict[str, str]) -> str:
    """Wire text without successors and constants; functions are replaced by their keys."""
    while t[0] == "S":
        t = t[1]
    head = t[0]
    if head in _CONSTANTS:
        return "K"
    if is_variable(t):
        return names.setdefault(head, f"x{len(names)}")
    args = t[1:]
    if head == own:
        head, args = "REC", [args[i] for i in order]
    elif head in canon:
        key = canon[head]
        head, args = key.skeleton, [args[i] for i in key.order]
    return " ".join([head, *[_erase(a, canon, own, order, names) for a in args]])


def _pattern(t: Term, names: dict[str, str]) -> str:
    if is_variable(t):
        return names.setdefault(t[0], f"x{len(names)}")
    return " ".join([t[0], *[_pattern(a, names) for a in t[1:]]])


def skeleton(fd: FunDef, canon: Mapping[str, FunKey]) -> FunKey:
    """Key of a definition whose earlier functions have the keys `canon`: the least text over all argument orders."""
    best: tuple[str, tuple[int, ...]] | None = None
    for order in itertools.permutations(range(len(fd.args))):
        eqs = []
        for lhs, rhs in fd.eqs:
            names: dict[str, str] = {}
            left = ", ".join(_pattern(lhs[1 + i], names) for i in order)
            eqs.append(f"{left} => {_erase(rhs, canon, fd.name, order, names)}")
        text = f"{' '.join(fd.args[i] for i in order)} > {fd.ret} | " + " | ".join(sorted(eqs))
        if best is None or (text, order) < best:
            best = (text, order)
    assert best is not None
    return FunKey(digest(best[0]), best[1])


def skeletons(funs: Sequence[FunDef]) -> dict[str, FunKey]:
    """Keys of the functions of a theory, in which each function may call the earlier ones."""
    canon: dict[str, FunKey] = {}
    for fd in funs:
        canon[fd.name] = skeleton(fd, canon)
    return canon


def behaviour(fd: FunDef, compiled: Mapping[str, Callable]) -> str:
    """Key of the outputs on 64 fixed inputs: the least over all argument orders.

    Two definitions of the same function have the same key, for example addition by recursion on either argument.
    """
    best = None
    for order in itertools.permutations(range(len(fd.args))):
        types = tuple(fd.args[i] for i in order)
        outputs = []
        for x in fixed_inputs(types):
            args = [None] * len(order)
            for value, i in zip(x, order):
                args[i] = value
            try:
                y = compiled[fd.name](*args)
                outputs.append(repr(y) if value_size(y, fd.ret, MAX_VALUE) <= MAX_VALUE else "large")
            except ValueLimit:
                outputs.append("large")
        text = f"{' '.join(types)} > {fd.ret} | {' '.join(outputs)}"
        if best is None or text < best:
            best = text
    return digest(best or "")


def behaviours(funs: Sequence[FunDef]) -> dict[str, str]:
    compiled = compile_funs(funs)
    return {fd.name: behaviour(fd, compiled) for fd in funs}


# Statements


def _canonical(t: Term, canon: Mapping[str, FunKey]) -> Term:
    """Functions replaced by their skeleton, with their arguments in the canonical order."""
    args = [_canonical(a, canon) for a in t[1:]]
    key = canon.get(t[0])
    return (t[0], *args) if key is None else (key.skeleton, *[args[i] for i in key.order])


def _least_text(g: Goal) -> str:
    return min(alpha_key(g), alpha_key(mirrored(g)))


def _least(g: Goal) -> str:
    return digest(_least_text(g))


def _canonical_goal(g: Goal, canon: Mapping[str, FunKey]) -> Goal:
    hyps = tuple(Rule(h.name, h.kind, (), _canonical(h.lhs, canon), _canonical(h.rhs, canon)) for h in g.hyps)
    return Goal(g.vars, hyps, (), _canonical(g.lhs, canon), _canonical(g.rhs, canon))


def goal_keys(g: Goal, canon: Mapping[str, FunKey]) -> tuple[str, ...]:
    """Keys under which a goal of a search counts as a statement.

    They stand for the goal with all its hypotheses, with none, and with each one alone, because a statement is given
    away also where unrelated hypotheses were added on the way. Induction hypotheses are ignored, so that a statement is
    found even where it occurs below an induction.
    """
    c = _canonical_goal(g, canon)
    if not c.hyps:
        return (_least(c),)
    alone = [replace(c, hyps=(h,)) for h in c.hyps] if len(c.hyps) > 1 else []
    return tuple(_least(x) for x in (c, replace(c, hyps=()), *alone))


def statement_key(t: Theorem, canon: Mapping[str, FunKey]) -> str:
    """Key of a theorem, equal to the first of `goal_keys` of its initial goal."""
    return goal_keys(initial_goal(t)[0], canon)[0]


@lru_cache(maxsize=256)
def _holes(funs: tuple[FunDef, ...]) -> dict[str, tuple[str, tuple[int, ...]]]:
    """The type of each function and the order of its arguments, both as in its skeleton.

    With the order of the definition, one statement would have several shapes: it can be written with a function whose
    arguments are exchanged, and `statement_key` treats the two as equal. Equal statements must have equal shapes.
    """
    canon = skeletons(funs)
    return {
        fd.name: (f"?{''.join(fd.args[i] for i in canon[fd.name].order)}>{fd.ret}", canon[fd.name].order) for fd in funs
    }


def _goal_shape(g: Goal, funs: Sequence[FunDef]) -> Goal:
    holes = _holes(tuple(funs))

    def erase(s: Term) -> Term:
        while s[0] == "S":
            s = s[1]
        if s[0] in _CONSTANTS:
            return ("K",)
        if s[0] not in holes:
            return (s[0], *[erase(a) for a in s[1:]])
        hole, order = holes[s[0]]
        return (hole, *[erase(s[1 + i]) for i in order])

    hyps = tuple(Rule(h.name, h.kind, (), erase(h.lhs), erase(h.rhs)) for h in g.hyps)
    return Goal(g.vars, hyps, (), erase(g.lhs), erase(g.rhs))


def shape_text(t: Theorem, funs: Sequence[FunDef]) -> str:
    """The statement with each function replaced by a hole that has its type, and without constants."""
    return _least_text(_goal_shape(initial_goal(t)[0], funs))


def shape(t: Theorem, funs: Sequence[FunDef]) -> str:
    """Key of `shape_text`."""
    return digest(shape_text(t, funs))


def goal_shape(g: Goal, funs: Sequence[FunDef]) -> str:
    """The same key for a goal of a search. Its induction hypotheses are ignored."""
    return _least(_goal_shape(g, funs))


def canonical_theorem(t: Theorem, canon: Mapping[str, FunKey]) -> Theorem:
    """The theorem with canonical functions, so that theorems of different theories can be compared."""
    hyp = None if t.hyp is None else (_canonical(t.hyp[0], canon), t.hyp[1])
    return replace(t, hyp=hyp, lhs=_canonical(t.lhs, canon), rhs=_canonical(t.rhs, canon))


def function_tokens(t: Theorem) -> set[str]:
    """Heads of a canonical theorem that are functions."""
    return {
        s[0]
        for side in (t.lhs, t.rhs)
        for s in subterms(side)
        if s[0] not in CONSTRUCTORS and s[0] != "SEL" and not is_variable(s)
    }


def side_of(skeleton_key: str, salt: str, test: float = 0.15, validation: float = 0.05) -> str:
    """The side of a definition: `test`, `val` or `train`."""
    x = fraction(salt, skeleton_key)
    return "test" if x < test else "val" if x < test + validation else "train"


def fraction(salt: str, key: str) -> float:
    """A number in [0, 1) that depends only on the salt and the key."""
    return int(hashlib.sha256(f"{salt} {key}".encode()).hexdigest()[:13], 16) / 16**13
