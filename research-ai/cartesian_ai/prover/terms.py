"""Types, terms, rules and theories of the prover, with their evaluator, wire format and Lean text.

A term is a nested tuple `(head, *args)`. The heads are

    Z S            0 and successor on Nat
    NIL CONS       lists of Nat
    TRUE FALSE     Bool
    LEAF NODE      binary trees with a Nat at each inner node
    SEL            `cond b x y`
    f0..f15        functions of the theory, one to three arguments
    v0..v23        variables of the goal
    p0..p7         variables bound by an equation, a lemma or an induction hypothesis

`evaluate` works on Python values instead of terms: Nat is `int`, Bool is `bool`, List Nat is a tuple of `int`, and
a tree is `None` or `(left, label, right)`. Python has `True == 1`, so a table keyed by values must be kept separately
for each type.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

Term = tuple
Value = Any

MAX_FUNS = 16
MAX_VARS = 24
MAX_BOUND = 8
MAX_FUN_ARITY = 3

LEAN_TYPE = {"N": "Nat", "B": "Bool", "L": "List Nat", "T": "Tree"}

# Result type and argument types of each constructor.
CONSTRUCTORS: dict[str, tuple[str, tuple[str, ...]]] = {
    "Z": ("N", ()),
    "S": ("N", ("N",)),
    "NIL": ("L", ()),
    "CONS": ("L", ("N", "L")),
    "TRUE": ("B", ()),
    "FALSE": ("B", ()),
    "LEAF": ("T", ()),
    "NODE": ("T", ("T", "N", "T")),
}

# Constructors of each type in the order of the Lean declaration. Induction and case analysis produce their goals in
# this order.
CONSTRUCTORS_OF: dict[str, tuple[str, ...]] = {
    "N": ("Z", "S"),
    "B": ("FALSE", "TRUE"),
    "L": ("NIL", "CONS"),
    "T": ("LEAF", "NODE"),
}

FUN_NAMES = tuple(f"f{i}" for i in range(MAX_FUNS))
VAR_NAMES = tuple(f"v{i}" for i in range(MAX_VARS))
BOUND_NAMES = tuple(f"p{i}" for i in range(MAX_BOUND))

_FUNS = frozenset(FUN_NAMES)
_VARIABLES = frozenset(VAR_NAMES + BOUND_NAMES)
_FIXED_ARITY = {head: len(args) for head, (_, args) in CONSTRUCTORS.items()} | {"SEL": 3} | dict.fromkeys(_VARIABLES, 0)

# Binder type of a rule that holds at every type. Only the `sel_*` rules use it.
ANY_TYPE = "*"

DEFAULT_FUEL = 20000


class TermError(ValueError):
    """A term, wire string or definition that is not well formed."""


class OutOfFuel(Exception):
    """The evaluator reached its limit of function calls."""


@dataclass(frozen=True)
class FunDef:
    """A recursive function.

    The equations are tried from the first to the last. Their left sides are `(name, *patterns)`, where a pattern
    contains only constructors and distinct bound variables, and the patterns do not overlap, so that each equation
    holds in Lean without a side condition. `rec_arg` is the index of the argument on which the recursion is structural.
    """

    name: str
    args: tuple[str, ...]
    ret: str
    rec_arg: int
    eqs: tuple[tuple[Term, Term], ...]


@dataclass(frozen=True)
class Rule:
    """An equation that may be used for rewriting: definition, lemma, hypothesis or induction hypothesis.

    `binders` lists the explicit arguments of the Lean proof term `name` in order. An entry is `("var", "p0", "N")` or
    `("prem", lhs, rhs)`.
    """

    name: str
    kind: str  # "def" | "lem" | "hyp" | "ih"
    binders: tuple
    lhs: Term
    rhs: Term


@dataclass(frozen=True)
class Lemma:
    """A lemma that is given with the theory.

    `rule.name` is `lem<i>`. `proof` is the Lean tactic text after `:= by`, for the statement that quantifies over
    `rule.binders` in order.
    """

    rule: Rule
    proof: str


@dataclass(frozen=True)
class Theorem:
    """`vars` holds pairs `(name, type)`; `hyp` is the side condition `(lhs, rhs)`; `lemmas` names the given lemmas."""

    id: str
    theory: str
    vars: tuple
    hyp: tuple | None
    lhs: Term
    rhs: Term
    lemmas: tuple[str, ...]


@dataclass(frozen=True)
class Theory:
    id: str
    funs: tuple[FunDef, ...]
    lemmas: tuple  # of Lemma
    theorems: tuple[Theorem, ...]


_SEL_BINDERS = (("var", "p0", ANY_TYPE), ("var", "p1", ANY_TYPE))
SEL_RULES = (
    Rule("sel_1", "def", _SEL_BINDERS, ("SEL", ("TRUE",), ("p0",), ("p1",)), ("p0",)),
    Rule("sel_2", "def", _SEL_BINDERS, ("SEL", ("FALSE",), ("p0",), ("p1",)), ("p1",)),
)


# Structure


def is_variable(t: Term) -> bool:
    return t[0] in _VARIABLES


def is_constructor(t: Term) -> bool:
    return t[0] in CONSTRUCTORS


def is_function(t: Term) -> bool:
    return t[0] in _FUNS


def subterms(t: Term) -> Iterator[Term]:
    """All subterms in prefix order. The index of a subterm in this order is its token index on the wire."""
    stack = [t]
    while stack:
        term = stack.pop()
        yield term
        stack.extend(reversed(term[1:]))


def size(t: Term) -> int:
    """Number of tokens."""
    count = 0
    stack = [t]
    while stack:
        term = stack.pop()
        count += 1
        stack.extend(term[1:])
    return count


def subterm_at(t: Term, index: int) -> Term:
    if index >= 0:
        for i, term in enumerate(subterms(t)):
            if i == index:
                return term
    raise IndexError(index)


def replace_at(t: Term, index: int, new: Term) -> Term:
    """`t` with the subterm at the token `index` replaced."""
    if index < 0:
        raise IndexError(index)
    path = []
    while index:
        index -= 1
        for i in range(1, len(t)):
            width = size(t[i])
            if index < width:
                path.append((t, i))
                t = t[i]
                break
            index -= width
        else:
            raise IndexError("no such position")
    for parent, i in reversed(path):
        new = parent[:i] + (new,) + parent[i + 1 :]
    return new


def variables(t: Term) -> tuple[str, ...]:
    """Names of the variables in order of first occurrence."""
    return tuple(dict.fromkeys(term[0] for term in subterms(t) if term[0] in _VARIABLES))


def substitute(t: Term, sub: Mapping[str, Term]) -> Term:
    """Simultaneous replacement of variables. Unchanged subterms are shared with `t`."""
    if len(t) == 1:
        return sub.get(t[0], t)
    args = tuple(substitute(a, sub) for a in t[1:])
    return t if all(a is b for a, b in zip(args, t[1:])) else (t[0], *args)


# Types


def type_of(t: Term, var_types: Mapping[str, str], funs: Mapping[str, FunDef]) -> str:
    """Type of `t`. Raises `TermError` if a head is unknown, an argument is missing or a type does not fit."""
    head, args = t[0], t[1:]
    if head in _VARIABLES:
        if args:
            raise TermError(f"{head} takes no arguments")
        if head not in var_types:
            raise TermError(f"variable {head} is not bound")
        return var_types[head]
    if head == "SEL":
        if len(args) != 3:
            raise TermError("SEL takes 3 arguments")
        test, left, right = (type_of(a, var_types, funs) for a in args)
        if test != "B" or left != right:
            raise TermError(f"SEL applied to {test}, {left}, {right}")
        return left
    if head in CONSTRUCTORS:
        ret, expected = CONSTRUCTORS[head]
    elif head in funs:
        ret, expected = funs[head].ret, funs[head].args
    else:
        raise TermError(f"unknown head {head!r}")
    found = tuple(type_of(a, var_types, funs) for a in args)
    if found != tuple(expected):
        raise TermError(f"{head} expects {expected}, found {found}")
    return ret


def pattern_types(patterns: Sequence[Term], types: Sequence[str]) -> dict[str, str]:
    """Types of the variables of constructor patterns, in order of first occurrence."""
    if len(patterns) != len(types):
        raise TermError(f"{len(patterns)} patterns for {len(types)} arguments")
    found: dict[str, str] = {}
    stack = list(zip(patterns, types))[::-1]
    while stack:
        pattern, ty = stack.pop()
        head = pattern[0]
        if head in _VARIABLES:
            if len(pattern) != 1 or head in found:
                raise TermError(f"variable {head} occurs twice in a pattern or has arguments")
            found[head] = ty
            continue
        ret, args = CONSTRUCTORS.get(head, (None, ()))
        if ret != ty or len(args) != len(pattern) - 1:
            raise TermError(f"{head} is not a pattern of type {ty}")
        stack.extend(reversed(list(zip(pattern[1:], args))))
    return found


def check_fun(fd: FunDef, funs: Mapping[str, FunDef]) -> None:
    """Names, arities, patterns and types of a definition. `funs` holds the earlier functions.

    Coverage, overlap and termination are not checked here; Lean checks coverage and termination.
    """
    if fd.name not in _FUNS:
        raise TermError(f"illegal function name {fd.name!r}")
    if not 1 <= len(fd.args) <= MAX_FUN_ARITY or not 0 <= fd.rec_arg < len(fd.args):
        raise TermError(f"{fd.name}: illegal arity or recursive argument")
    if any(ty not in LEAN_TYPE for ty in (*fd.args, fd.ret)):
        raise TermError(f"{fd.name}: unknown type")
    scope = {**funs, fd.name: fd}
    for lhs, rhs in fd.eqs:
        if lhs[0] != fd.name:
            raise TermError(f"{fd.name}: equation for {lhs[0]!r}")
        bound = pattern_types(lhs[1:], fd.args)
        if any(name not in BOUND_NAMES for name in bound):
            raise TermError(f"{fd.name}: patterns bind only {BOUND_NAMES[0]}..{BOUND_NAMES[-1]}")
        if type_of(rhs, bound, scope) != fd.ret:
            raise TermError(f"{fd.name}: right side is not of type {fd.ret}")


def def_rules(fd: FunDef) -> tuple[Rule, ...]:
    """One rule per equation, named `f0_1`, `f0_2`, ..., with binders in order of occurrence on the left side."""
    return tuple(
        Rule(
            f"{fd.name}_{i}",
            "def",
            tuple(("var", name, ty) for name, ty in pattern_types(lhs[1:], fd.args).items()),
            lhs,
            rhs,
        )
        for i, (lhs, rhs) in enumerate(fd.eqs, 1)
    )


# Evaluation


def _match(pattern: Term, value: Value, scope: dict[str, Value]) -> bool:
    head = pattern[0]
    if head in _VARIABLES:
        scope[head] = value
        return True
    if head == "Z":
        return value == 0
    if head == "S":
        return value > 0 and _match(pattern[1], value - 1, scope)
    if head == "NIL":
        return not value
    if head == "CONS":
        return bool(value) and _match(pattern[1], value[0], scope) and _match(pattern[2], value[1:], scope)
    if head == "TRUE":
        return value
    if head == "FALSE":
        return not value
    if head == "LEAF":
        return value is None
    if head == "NODE":
        return value is not None and all(_match(p, v, scope) for p, v in zip(pattern[1:], value))
    raise TermError(f"{head!r} is not allowed in a pattern")


_CONSTANT: dict[str, Value] = {"Z": 0, "NIL": (), "TRUE": True, "FALSE": False, "LEAF": None}


def evaluate(t: Term, env: Mapping[str, Value], funs: Mapping[str, FunDef], fuel: int = DEFAULT_FUEL) -> Value:
    """Value of a well-typed term, where `env` maps its variables to values.

    `fuel` is the number of function calls allowed; `OutOfFuel` is raised at the next one. The evaluation keeps its own
    stack, so the outcome does not depend on Python's recursion limit. Only the chosen branch of `SEL` is evaluated.
    """
    todo: list[tuple[Term, Mapping[str, Value], bool]] = [(t, env, False)]
    done: list[Value] = []
    while todo:
        term, scope, ready = todo.pop()
        head = term[0]
        if not ready:
            if head in _VARIABLES:
                if head not in scope:
                    raise TermError(f"variable {head} is not bound")
                done.append(scope[head])
            elif head in _CONSTANT:
                done.append(_CONSTANT[head])
            else:
                todo.append((term, scope, True))
                if head == "SEL":
                    todo.append((term[1], scope, False))
                else:
                    for i in range(len(term) - 1, 0, -1):
                        todo.append((term[i], scope, False))
        elif head == "S":
            done[-1] += 1
        elif head == "CONS":
            tail = done.pop()
            done[-1] = (done[-1], *tail)
        elif head == "SEL":
            todo.append((term[2] if done.pop() else term[3], scope, False))
        elif head == "NODE":
            right, label = done.pop(), done.pop()
            done[-1] = (done[-1], label, right)
        elif head in funs:
            if fuel <= 0:
                raise OutOfFuel(head)
            fuel -= 1
            first = len(done) - len(term) + 1
            values = done[first:]
            del done[first:]
            for lhs, rhs in funs[head].eqs:
                local: dict[str, Value] = {}
                if all(_match(p, v, local) for p, v in zip(lhs[1:], values)):
                    todo.append((rhs, local, False))
                    break
            else:
                raise TermError(f"no equation of {head} applies")
        else:
            raise TermError(f"unknown head {head!r}")
    return done[0]


def value_size(value: Value, ty: str, limit: int | None = None) -> int:
    """Number of tokens of the term for `value`. With `limit`, counting stops above it and returns `limit + 1`.

    Trees can share subtrees, so their size can be exponential in the work that built them. Apply a limit before
    hashing or converting a tree from an untested function.
    """
    if ty == "N":
        count = value + 1
    elif ty == "B":
        count = 1
    elif ty == "L":
        count = 1 + sum(x + 2 for x in value)
    elif ty == "T":
        count = 0
        stack = [value]
        while stack and (limit is None or count <= limit):
            node = stack.pop()
            count += 1
            if node is not None:
                count += node[1] + 1
                stack += (node[0], node[2])
    else:
        raise TermError(f"unknown type {ty!r}")
    return count if limit is None else min(count, limit + 1)


def quote(value: Value, ty: str) -> Term:
    """The constructor term of a value of type `ty`."""
    if ty == "N":
        term: Term = ("Z",)
        for _ in range(value):
            term = ("S", term)
        return term
    if ty == "B":
        return ("TRUE",) if value else ("FALSE",)
    if ty == "L":
        term = ("NIL",)
        for x in reversed(value):
            term = ("CONS", quote(x, "N"), term)
        return term
    if ty == "T":
        if value is None:
            return ("LEAF",)
        return ("NODE", quote(value[0], "T"), quote(value[1], "N"), quote(value[2], "T"))
    raise TermError(f"unknown type {ty!r}")


# Wire format


def to_wire(t: Term) -> str:
    """Prefix tokens joined by single spaces."""
    return " ".join(term[0] for term in subterms(t))


def parse(s: str, arity: Mapping[str, int]) -> Term:
    """Inverse of `to_wire`. `arity` gives the number of arguments of each function that may occur.

    Only the exact output of `to_wire` is accepted, so equal terms have equal strings.
    """
    stack: list[Term] = []
    for token in reversed(s.split(" ")):
        if token in _FIXED_ARITY:
            count = _FIXED_ARITY[token]
        elif token in _FUNS and token in arity:
            count = arity[token]
        else:
            raise TermError(f"unknown token {token!r}")
        if len(stack) < count:
            raise TermError(f"{token} lacks arguments")
        args = [stack.pop() for _ in range(count)]
        stack.append((token, *args))
    if len(stack) != 1:
        raise TermError(f"{len(stack)} terms where one was expected")
    return stack[0]


# Lean text


_LEAN_CONSTANT = {
    "Z": "(0 : Nat)",
    "NIL": "([] : List Nat)",
    "TRUE": "true",
    "FALSE": "false",
    "LEAF": "Tree.leaf",
}


def to_lean(t: Term) -> str:
    """Lean text of `t`. Compound terms are parenthesised, and only the heads of this module are accepted."""
    out: list[str] = []
    stack: list[Term | str] = [t]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            out.append(item)
            continue
        head, args = item[0], item[1:]
        if head in _FUNS:
            if not 1 <= len(args) <= MAX_FUN_ARITY:
                raise TermError(f"{head} applied to {len(args)} arguments")
        elif head not in _FIXED_ARITY:
            raise TermError(f"unknown head {head!r}")
        elif len(args) != _FIXED_ARITY[head]:
            raise TermError(f"{head} applied to {len(args)} arguments")
        if head in _VARIABLES:
            out.append(head)
        elif head in _LEAN_CONSTANT:
            out.append(_LEAN_CONSTANT[head])
        elif head == "S":
            stack += (" + 1)", args[0], "(")
        elif head == "CONS":
            stack += (")", args[1], " :: ", args[0], "(")
        else:
            stack.append(")")
            for a in reversed(args):
                stack += (a, " ")
            stack.append("(" + {"NODE": "Tree.node", "SEL": "cond"}.get(head, head))
    return "".join(out)
