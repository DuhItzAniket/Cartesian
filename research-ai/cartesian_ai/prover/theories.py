"""Random theories: recursive functions and conjectures about them.

Every random choice comes from the `random.Random` that is passed in, so a theory is reproduced from its seed.

Values are those of `terms.evaluate`. `compile_funs` translates the functions of a theory to Python with one memo table
per function; the tests compare it with `evaluate`.
"""

from __future__ import annotations

import random
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import lru_cache

from .engine import Goal, apply, close, initial_goal, instantiate, legal_actions, match, normalise
from .terms import (
    BOUND_NAMES,
    CONSTRUCTORS,
    SEL_RULES,
    FunDef,
    Lemma,
    Rule,
    Term,
    Theorem,
    Theory,
    Value,
    check_fun,
    def_rules,
    is_variable,
    parse,
    quote,
    size,
    subterms,
    to_wire,
    value_size,
    variables,
)

MAX_VALUE = 200  # tokens of a value


@dataclass(frozen=True)
class GenConfig:
    """Sizes and probabilities of the generator.

    The defaults are those of the specification except `term_size` and `max_terms`, which it sets to 7 and 3,000. With
    those the validation theorems were too easy for gate G2 (DEVIATIONS.md, D9).
    """

    min_funs: int = 2
    max_funs: int = 5
    ret_weights: tuple = (("N", 45), ("L", 30), ("B", 20), ("T", 5))
    rec_weights: tuple = (("N", 45), ("L", 45), ("T", 10))
    arg_weights: tuple = (("N", 50), ("L", 40), ("B", 5), ("T", 5))
    arity_weights: tuple = ((1, 30), (2, 50), (3, 20))
    scheme_weights: tuple = (("single", 50), ("accumulator", 25), ("simultaneous", 25))
    body_nodes: int = 6
    term_size: int = 9
    max_terms: int = 6000
    max_vars: int = 3
    enum_envs: int = 24
    test_envs: int = 200
    conditional: float = 0.15
    min_condition: float = 0.25  # share of environments in which a side condition must hold
    per_theory: int = 3
    attempts: int = 150  # tries per function


class ValueLimit(Exception):
    """A function returned a value above the size limit, or a theory needed too many calls."""


# Compiled evaluation


def _pattern_code(pattern: Term, ty: str, access: str, tests: list[str], binds: list[str]) -> None:
    head = pattern[0]
    if is_variable(pattern):
        binds.append(f"{head} = {access}")
    elif head == "Z":
        tests.append(f"{access} == 0")
    elif head == "S":
        tests.append(f"{access} > 0")
        _pattern_code(pattern[1], ty, f"({access} - 1)", tests, binds)
    elif head in ("NIL", "FALSE"):
        tests.append(f"not {access}")
    elif head == "TRUE":
        tests.append(access)
    elif head == "CONS":
        tests.append(access)
        _pattern_code(pattern[1], "N", f"{access}[0]", tests, binds)
        _pattern_code(pattern[2], "L", f"{access}[1:]", tests, binds)
    elif head == "LEAF":
        tests.append(f"{access} is None")
    elif head == "NODE":
        tests.append(f"{access} is not None")
        for i, arg_type in enumerate("TNT"):
            _pattern_code(pattern[i + 1], arg_type, f"{access}[{i}]", tests, binds)
    else:
        raise ValueError(f"{head!r} is not allowed in a pattern")


_CODE = {"Z": "0", "NIL": "()", "TRUE": "True", "FALSE": "False", "LEAF": "None"}


def _term_code(t: Term) -> str:
    head = t[0]
    if is_variable(t):
        return head
    if head in _CODE:
        return _CODE[head]
    args = [_term_code(a) for a in t[1:]]
    if head == "S":
        return f"({args[0]} + 1)"
    if head == "CONS":
        return f"(({args[0]},) + {args[1]})"
    if head == "NODE":
        return f"({args[0]}, {args[1]}, {args[2]})"
    if head == "SEL":
        return f"({args[1]} if {args[0]} else {args[2]})"
    return f"{head}({', '.join(args)})"


def _function_code(fd: FunDef) -> str:
    params = ", ".join(f"a{i}" for i in range(len(fd.args)))
    lines = [
        f"def {fd.name}({params}):",
        f"    key = ({params},)",
        f"    r = memo_{fd.name}.get(key, absent)",
        "    if r is not absent:",
        "        return r",
        "    tick()",
    ]
    for lhs, rhs in fd.eqs:
        tests: list[str] = []
        binds: list[str] = []
        for i, (pattern, ty) in enumerate(zip(lhs[1:], fd.args)):
            _pattern_code(pattern, ty, f"a{i}", tests, binds)
        lines.append(f"    if {' and '.join(tests) or 'True'}:")
        lines += [f"        {b}" for b in binds]
        lines += [
            f"        r = memo_{fd.name}[key] = check({_term_code(rhs)}, {fd.ret!r})",
            "        return r",
        ]
    lines.append(f"    raise ValueError('no equation of {fd.name} applies')")
    return "\n".join(lines)


def compile_funs(
    funs: Iterable[FunDef], max_value: int = MAX_VALUE, max_calls: int = 500_000
) -> dict[str, Callable[..., Value]]:
    """The functions as Python callables on values. They raise `ValueLimit` when a value or the work is too large."""
    # The depth of recursion is bounded by the value limit times the number of functions, which exceeds the default.
    if sys.getrecursionlimit() < 20_000:
        sys.setrecursionlimit(20_000)
    calls = 0

    def tick() -> None:
        nonlocal calls
        calls += 1
        if calls > max_calls:
            raise ValueLimit("calls")

    def check(value: Value, ty: str) -> Value:
        if ty != "B" and value_size(value, ty, max_value) > max_value:
            raise ValueLimit("size")
        return value

    scope: dict = {"tick": tick, "check": check, "absent": object(), "__builtins__": {"ValueError": ValueError}}
    compiled = {}
    for fd in funs:
        scope[f"memo_{fd.name}"] = {}
        # The source contains only names from the fixed vocabulary: `check_fun` has accepted the definition.
        exec(_function_code(fd), scope)
        compiled[fd.name] = scope[fd.name]
    return compiled


def eval_compiled(t: Term, env: Mapping[str, Value], funs: Mapping[str, Callable[..., Value]]) -> Value:
    """Value of a term whose functions are compiled."""
    head = t[0]
    if len(t) == 1:
        if head == "Z":
            return 0
        if head == "NIL":
            return ()
        if head in ("TRUE", "FALSE"):
            return head == "TRUE"
        return None if head == "LEAF" else env[head]
    if head == "SEL":
        return eval_compiled(t[2] if eval_compiled(t[1], env, funs) else t[3], env, funs)
    return _apply_head(head, [eval_compiled(a, env, funs) for a in t[1:]], funs)


def _apply_head(head: str, args: Sequence[Value], funs: Mapping[str, Callable[..., Value]]) -> Value:
    if head == "S":
        return args[0] + 1
    if head == "CONS":
        return (args[0], *args[1])
    if head == "NODE":
        return tuple(args)
    return funs[head](*args)


# Values


def random_value(rng: random.Random, ty: str, limit: int) -> Value:
    """A number up to `limit`, a list of at most `limit` numbers, or a tree of at most `limit` inner nodes."""
    if ty == "N":
        return rng.randint(0, limit)
    if ty == "B":
        return rng.random() < 0.5
    if ty == "L":
        return tuple([rng.randint(0, limit) for _ in range(rng.randint(0, limit))])

    def tree(nodes: int) -> Value:
        if nodes == 0:
            return None
        left = rng.randint(0, nodes - 1)
        return (tree(left), rng.randint(0, limit), tree(nodes - 1 - left))

    return tree(rng.randint(0, limit))


@lru_cache(maxsize=1024)
def fixed_inputs(types: tuple[str, ...], count: int = 64, limit: int = 5) -> tuple[tuple, ...]:
    """The same inputs in every run for the same argument types. Used to compare functions by behaviour."""
    rng = random.Random("inputs " + " ".join(types))
    # The first inputs are small, so that base cases are always covered.
    return tuple(tuple(random_value(rng, ty, min(limit, 1 + i // 8)) for ty in types) for i in range(count))


@lru_cache(maxsize=1024)
def environments(types: tuple[tuple[str, str], ...], count: int, limit: int, seed: str) -> tuple[dict[str, Value], ...]:
    """`count` assignments for the variables `(name, type)`, small ones first. Callers must not change them."""
    rng = random.Random(f"environments {seed} " + " ".join(ty for _, ty in types))
    return tuple({name: random_value(rng, ty, min(limit, 1 + i // 4)) for name, ty in types} for i in range(count))


# Functions


def _choose(rng: random.Random, weights: Sequence[tuple]) -> object:
    return rng.choices([x for x, _ in weights], [w for _, w in weights])[0]


def _positions_to_nodes(t: Term, recursive: str) -> int:
    """Number of nodes, where a recursive call counts as one."""
    return 1 if t[0] == recursive else 1 + sum(_positions_to_nodes(a, recursive) for a in t[1:])


class _BodySampler:
    def __init__(self, rng: random.Random, funs: Sequence[FunDef], scope: Mapping[str, str]) -> None:
        self.rng = rng
        self.funs = funs
        self.scope = scope
        self.calls: list[Term] = []  # recursive calls that may be used
        self.ret = ""

    def sample(self, ty: str, nodes: int) -> Term | None:
        """A random term of type `ty` with at most `nodes` nodes, or None if none was found."""
        options: list[tuple[object, float]] = [((name,), 4.0) for name, t in self.scope.items() if t == ty]
        if ty == self.ret:
            options += [(call, 5.0) for call in self.calls]
        for head, (ret, args) in CONSTRUCTORS.items():
            if ret == ty and len(args) < nodes:
                options.append(((head, *args), 2.0 if len(args) > 1 else 1.0))
        for fd in self.funs:
            if fd.ret == ty and len(fd.args) < nodes:
                options.append(((fd.name, *fd.args), 3.0))
        has_test = "B" in self.scope.values() or any(fd.ret == "B" for fd in self.funs)
        if nodes >= 4 and (has_test or self.calls and self.ret == "B"):
            options.append((("SEL", "B", ty, ty), 2.0))
        if not options:
            return None
        chosen = self.rng.choices([o for o, _ in options], [w for _, w in options])[0]
        if chosen in self.calls or len(chosen) == 1:
            return chosen
        left = nodes - 1
        args: list[Term] = []
        for i, arg_type in enumerate(chosen[1:]):
            rest = len(chosen) - 2 - i  # each later argument needs one node
            t = self.sample(arg_type, left - rest)
            if t is None:
                return None
            left -= _positions_to_nodes(t, self.calls[0][0] if self.calls else "")
            args.append(t)
        if chosen[0] == "SEL" and (args[0][0] in CONSTRUCTORS or args[1] == args[2]):
            return None
        return (chosen[0], *args)


def _binders(patterns: Sequence[Term]) -> dict[str, Term]:
    """Renaming of the pattern variables to p0, p1, ... in order of occurrence."""
    names = dict.fromkeys(s[0] for p in patterns for s in subterms(p) if s[0] not in CONSTRUCTORS)
    return {old: (new,) for old, new in zip(names, BOUND_NAMES)}


def _constructor_patterns(ty: str, first: int) -> list[tuple[Term, dict[str, str]]]:
    """For each constructor of a recursive type, the pattern and the types of its variables."""
    found = []
    for head, (ret, args) in CONSTRUCTORS.items():
        if ret == ty:
            names = [f"x{first + i}" for i in range(len(args))]
            found.append(((head, *[(n,) for n in names]), dict(zip(names, args))))
    return found


def _sample_fun(
    rng: random.Random, name: str, ret: str, scheme: str, funs: Sequence[FunDef], cfg: GenConfig
) -> FunDef | None:
    """A random definition whose step uses the recursion. Trivial functions are not yet excluded."""
    arity = _choose(rng, cfg.arity_weights)
    if scheme != "single":
        arity = max(arity, 2)
    args = [_choose(rng, cfg.arg_weights) for _ in range(arity)]
    places = rng.sample(range(arity), 2 if scheme == "simultaneous" else 1)
    for i in places:
        args[i] = _choose(rng, cfg.rec_weights)
    if scheme == "simultaneous" and "T" in (args[places[0]], args[places[1]]):
        args[places[0]] = args[places[1]] = "T" if args[places[0]] == args[places[1]] else "L"
    rec = places[0]
    plain = {f"y{i}": ty for i, ty in enumerate(args) if i not in places}

    # The patterns of each equation: constructor patterns at `places`, variables elsewhere. In simultaneous recursion
    # the second argument is only inspected below the successor case of the first.
    cases: list[tuple[dict[int, Term], dict[str, str]]] = []
    for pattern, bound in _constructor_patterns(args[rec], 0):
        if scheme != "simultaneous":
            cases.append(({rec: pattern}, bound))
        elif not bound:
            other = places[1]
            cases.append(({rec: pattern, other: (f"y{other}",)}, {f"y{other}": args[other]}))
        else:
            for second, more in _constructor_patterns(args[places[1]], 10):
                cases.append(({rec: pattern, places[1]: second}, {**bound, **more}))

    eqs = []
    for patterns, bound in cases:
        lhs_args = [patterns.get(i, (f"y{i}",)) for i in range(arity)]
        scope = {**bound, **plain}
        sampler = _BodySampler(rng, funs, scope)
        sampler.ret = ret
        recursive = all(len(patterns[i]) > 1 for i in places)
        if recursive:
            smaller = [
                [(v,) for s in subterms(patterns[i]) for v in [s[0]] if bound.get(v) == args[i]]
                if i in places
                else [(f"y{i}",)]
                for i in range(arity)
            ]
            if scheme == "accumulator":
                changed = rng.choice([i for i in range(arity) if i != rec])
                t = sampler.sample(args[changed], 3)
                if t is None or t == (f"y{changed}",):
                    return None
                smaller[changed] = [t]
            count = max(len(s) for s in smaller)
            sampler.calls = [(name, *[s[k % len(s)] for s in smaller]) for k in range(count)]
        body = sampler.sample(ret, cfg.body_nodes)
        if body is None or recursive and not any(s in sampler.calls for s in subterms(body)):
            return None
        names = _binders(lhs_args)
        eqs.append(((name, *[instantiate(p, names) for p in lhs_args]), instantiate(body, names)))
    return FunDef(name, tuple(args), ret, rec, tuple(eqs))


def is_degenerate(fd: FunDef, funs: Sequence[FunDef]) -> bool:
    """Whether the function ignores an argument, is a projection, equals an earlier function, or returns large values.

    Ignoring every argument is being constant. All tests use the fixed inputs.
    """
    inputs = fixed_inputs(fd.args)
    compiled = compile_funs((*funs, fd))
    try:
        values = [compiled[fd.name](*x) for x in inputs]
    except ValueLimit:
        return True
    try:
        for i in range(len(fd.args)):
            changed = [(*x[:i], y[i], *x[i + 1 :]) for x, y in zip(inputs, inputs[1:] + inputs[:1])]
            if values == [compiled[fd.name](*x) for x in changed]:
                return True
    except ValueLimit:
        return True
    if any(ty == fd.ret and all(v == x[i] for v, x in zip(values, inputs)) for i, ty in enumerate(fd.args)):
        return True
    return any(
        old.args == fd.args and old.ret == fd.ret and values == [compiled[old.name](*x) for x in inputs] for old in funs
    )


def sample_theory(
    rng: random.Random, cfg: GenConfig, allowed: Callable[[FunDef, dict], bool], theory_id: str = "T0"
) -> Theory | None:
    """A theory without theorems, or None if too many attempts failed.

    `allowed(fd, earlier)` decides whether a function may be used, for example because of the split it belongs to;
    `earlier` maps the names of the earlier functions to their definitions.
    """
    funs: list[FunDef] = []
    for _ in range(rng.randint(cfg.min_funs, cfg.max_funs)):
        # The type and the scheme stay fixed while candidates are rejected. Otherwise the accepted functions would not
        # have the intended proportions, because some schemes are rejected more often than others.
        ret = _choose(rng, cfg.ret_weights)
        scheme = _choose(rng, cfg.scheme_weights)
        for _ in range(cfg.attempts):
            fd = _sample_fun(rng, f"f{len(funs)}", ret, scheme, funs, cfg)
            if fd is None or not allowed(fd, {f.name: f for f in funs}) or is_degenerate(fd, funs):
                continue
            check_fun(fd, {f.name: f for f in funs})
            funs.append(fd)
            break
    if len(funs) < cfg.min_funs:
        return None
    return Theory(theory_id, tuple(funs), (), ())


def theory_rules(theory: Theory, lemmas: Sequence[str] = ()) -> tuple[Rule, ...]:
    """The rules that a proof may use: definitions, `sel_1`, `sel_2` and the named lemmas."""
    given = {lemma.rule.name: lemma.rule for lemma in theory.lemmas}
    return (*[r for fd in theory.funs for r in def_rules(fd)], *SEL_RULES, *[given[name] for name in lemmas])


# Conjectures


@dataclass(frozen=True)
class Refuted:
    """An equation that is false in `env`, a tuple of `(variable, value term)`."""

    theorem: Theorem
    env: tuple


def _compositions(total: int, parts: int) -> Iterable[tuple[int, ...]]:
    if parts == 1:
        if total >= 1:
            yield (total,)
        return
    for first in range(1, total - parts + 2):
        for rest in _compositions(total - first, parts - 1):
            yield (first, *rest)


class _Enumeration:
    """Terms over a few variables with their vectors of values. A term with a known vector is not extended further."""

    def __init__(self, theory: Theory, names: Sequence[tuple[str, str]], cfg: GenConfig) -> None:
        self.envs = environments(tuple(names), cfg.enum_envs, 4, "enumeration")
        self.rules = theory_rules(theory)
        self.unfold = {fd.name: [lhs for lhs, _ in fd.eqs] for fd in theory.funs}
        self.funs = compile_funs(theory.funs)
        self.cache: dict[str, dict] = {name: {} for name in (*self.funs, *CONSTRUCTORS)}
        self.first: dict[str, dict[tuple, Term]] = {"N": {}, "L": {}, "B": {}, "T": {}}  # smallest term of each vector
        self.pairs: list[tuple[Term, Term]] = []
        self._run(theory, names, cfg)

    def _run(self, theory: Theory, names: Sequence[tuple[str, str]], cfg: GenConfig) -> None:
        heads = [(h, ret, args) for h, (ret, args) in CONSTRUCTORS.items()]
        heads += [(fd.name, fd.ret, fd.args) for fd in theory.funs]
        layers: list[dict[str, list[tuple[Term, tuple]]]] = [{ty: [] for ty in "NLBT"}]
        layers.append({ty: [] for ty in "NLBT"})
        for name, ty in names:
            self._add((name,), ty, tuple([env[name] for env in self.envs]), layers[1])
        for head, ret, args in heads:
            if not args:
                value = eval_compiled((head,), {}, {})
                self._add((head,), ret, (value,) * len(self.envs), layers[1])
        count = 0
        for total in range(2, cfg.term_size + 1):
            layer: dict[str, list[tuple[Term, tuple]]] = {ty: [] for ty in "NLBT"}
            layers.append(layer)
            for head, ret, args in heads:
                if not args:
                    continue
                for sizes in _compositions(total - 1, len(args)):
                    for chosen in _product([layers[n][ty] for n, ty in zip(sizes, args)]):
                        t = (head, *[c[0] for c in chosen])
                        # A term that a definition unfolds at once is equal to its normal form, and an equation about it
                        # is one about the normal form.
                        if any(match(p, t, {}) for p in self.unfold.get(head, ())):
                            continue
                        count += 1
                        if count > cfg.max_terms:
                            return
                        vector = self._vector(head, [c[1] for c in chosen])
                        if vector is not None:
                            self._add(t, ret, vector, layer)

    def _vector(self, head: str, columns: Sequence[tuple]) -> tuple | None:
        cache = self.cache[head]
        out = []
        for args in zip(*columns):
            if args in cache:
                out.append(cache[args])
                continue
            try:
                value = cache[args] = _apply_head(head, args, self.funs)
            except ValueLimit:
                return None
            out.append(value)
        return tuple(out)

    def _add(self, t: Term, ty: str, vector: tuple, layer: dict[str, list[tuple[Term, tuple]]]) -> None:
        known = self.first[ty].get(vector)
        if known is None:
            self.first[ty][vector] = t
            layer[ty].append((t, vector))
        elif any(s[0] in self.unfold for s in subterms(t)):
            self.pairs.append((t, known))


def _product(pools: Sequence[list]) -> Iterable[tuple]:
    if len(pools) == 1:
        for x in pools[0]:
            yield (x,)
        return
    for x in pools[0]:
        for rest in _product(pools[1:]):
            yield (x, *rest)


def _conditional_pairs(
    enum: _Enumeration, rng: random.Random, cfg: GenConfig, limit: int
) -> list[tuple[tuple, Term, Term]]:
    """Equations that hold where a Bool term has a fixed value and fail elsewhere, as `(condition, lhs, rhs)`."""
    found = []
    tests = [(t, vector) for vector, t in enum.first["B"].items() if t[0] in enum.unfold and size(t) <= 5]
    rng.shuffle(tests)
    for test, vector in tests[:8]:
        for value in (True, False):
            rows = [i for i, v in enumerate(vector) if v is value]
            if not cfg.min_condition * len(vector) <= len(rows) < len(vector):
                continue
            condition = (test, ("TRUE",) if value else ("FALSE",))
            for table in enum.first.values():
                seen: dict[tuple, Term] = {}
                for full, t in table.items():
                    if t == test:
                        continue
                    part = tuple([full[i] for i in rows])
                    old = seen.setdefault(part, t)
                    if old is not t and size(t) <= 6 and any(s[0] in enum.unfold for s in subterms(t)):
                        found.append((condition, t, old))
    rng.shuffle(found)
    # Smaller statements first, because most of the larger ones follow from them or are accidents of 24 environments.
    found.sort(key=lambda c: size(c[1]) + size(c[2]))
    return found[:limit]


def make_theorem(
    theory_id: str, index: int, hyp: tuple | None, lhs: Term, rhs: Term, types: Mapping[str, str]
) -> Theorem:
    """A theorem whose variables are v0, v1, ... in order of occurrence. Index 0 is reserved for `render_step`."""
    order = dict.fromkeys((*variables(lhs), *variables(rhs), *(() if hyp is None else variables(hyp[0]))))
    names = {old: (f"v{i}",) for i, old in enumerate(order)}
    return Theorem(
        f"{theory_id}.s{index}",
        theory_id,
        tuple((names[old][0], types[old]) for old in order),
        None if hyp is None else (instantiate(hyp[0], names), hyp[1]),
        instantiate(lhs, names),
        instantiate(rhs, names),
        (),
    )


def refute(t: Theorem, funs: Mapping[str, Callable[..., Value]], count: int = 200) -> tuple[tuple | None, int]:
    """Looks for a counterexample among `count` environments with values up to 7.

    Returns the environment as value terms, or None, and the number of environments that tested the equation, that is
    where all values stayed within the limit and the side condition held.
    """
    tested = 0
    for env in environments(t.vars, count, 7, "retest"):
        try:
            if t.hyp is not None and eval_compiled(t.hyp[0], env, funs) != eval_compiled(t.hyp[1], env, funs):
                continue
            same = eval_compiled(t.lhs, env, funs) == eval_compiled(t.rhs, env, funs)
        except ValueLimit:
            continue
        tested += 1
        if not same:
            return tuple((name, quote(env[name], ty)) for name, ty in t.vars), tested
    return None, tested


def to_bound(t: Term) -> Term:
    """Goal variables v<i> become bound variables p<i>."""
    return _rename(t, "v", "p")


def to_free(t: Term) -> Term:
    """Inverse of `to_bound`."""
    return _rename(t, "p", "v")


def _rename(t: Term, old: str, new: str) -> Term:
    return (new + t[0][1:],) if t[0][0] == old else (t[0], *[_rename(a, old, new) for a in t[1:]])


def is_instance(t: Theorem, general: Theorem) -> bool:
    """Whether `t` follows from `general` by substitution and symmetry. Both belong to the same theory."""
    if general.hyp is not None and t.hyp is None or len(general.vars) > len(BOUND_NAMES):
        return False
    a, b = to_bound(general.lhs), to_bound(general.rhs)
    for lhs, rhs in ((t.lhs, t.rhs), (t.rhs, t.lhs)):
        sub: dict[str, Term] = {}
        if match(a, lhs, sub) and match(b, rhs, sub):
            if general.hyp is None:
                return True
            if match(to_bound(general.hyp[0]), t.hyp[0], sub) and general.hyp[1] == t.hyp[1]:
                return True
    return False


def _side_heads(t: Theorem) -> tuple[str, str]:
    """Heads of both sides in sorted order, "" for a variable."""
    a, b = ("" if is_variable(side) else side[0] for side in (t.lhs, t.rhs))
    return (a, b) if a <= b else (b, a)


def is_trivial(t: Theorem, rules: Sequence[Rule]) -> bool:
    """Whether the closers prove the theorem at once or after `norm`. Instances of lemmas are tested separately."""
    goal, closer = initial_goal(t)
    if closer is not None:
        return True
    return close(normalise(goal, rules)[0]) is not None


def is_one_step(t: Theorem, rules: Sequence[Rule]) -> bool:
    """Whether one induction or case split leaves only goals that are trivial. No policy takes part in this test."""
    goal, _ = initial_goal(t)
    # Inductions and case splits stand before all actions of which there can be many.
    outcomes = (apply(goal, a, rules) for a in legal_actions(goal, rules) if a.kind in ("ind", "cas"))
    return any(
        all(closer or close(normalise(kid, rules)[0]) for kid, closer in zip(out.kids, out.done)) for out in outcomes
    )


def explore(theory: Theory, rng: random.Random, cfg: GenConfig) -> tuple[list[Theorem], list[Refuted]]:
    """Conjectures that passed all tests, smallest first, and equations that held at first but were then refuted."""
    pool = [ty for fd in theory.funs for ty in fd.args]
    names = [(f"v{i}", rng.choice(pool)) for i in range(cfg.max_vars)]
    types = dict(names)
    enum = _Enumeration(theory, names, cfg)
    plain = [(None, a, b) for a, b in enum.pairs]
    plain.sort(key=lambda c: size(c[1]) + size(c[2]))
    conditional = _conditional_pairs(enum, rng, cfg, 200)

    funs = compile_funs(theory.funs)
    kept: list[Theorem] = []
    # Matching keeps the head of a side unless the side is a variable, so few earlier conjectures can be more general.
    by_heads: dict[tuple[str, str], list[Theorem]] = {}
    refuted: list[Refuted] = []
    for hyp, a, b in (*plain, *conditional):
        t = make_theorem(theory.id, len(kept) + 1, hyp, a, b, types)
        if not t.vars or is_trivial(t, enum.rules):
            continue
        heads = _side_heads(t)
        general = (old for key in {heads, ("", heads[0]), ("", heads[1])} for old in by_heads.get(key, ()))
        if any(is_instance(t, old) for old in general):
            continue
        env, tested = refute(t, funs, cfg.test_envs)
        if env is not None:
            refuted.append(Refuted(t, env))
        elif tested >= (cfg.test_envs // 2 if hyp is None else cfg.test_envs // 8):
            kept.append(t)
            by_heads.setdefault(heads, []).append(t)
    return kept, refuted


def conjectures(theory: Theory, rng: random.Random, cfg: GenConfig) -> list[Theorem]:
    """At most `cfg.per_theory` conjectures of a theory, spread evenly over term size."""
    return select(explore(theory, rng, cfg)[0], rng, cfg.per_theory, cfg.conditional)


def select(found: Sequence[Theorem], rng: random.Random, count: int, conditional: float) -> list[Theorem]:
    """Up to `count` theorems, spread evenly over term size; each is conditional with probability `conditional`."""
    groups = {
        flag: sorted((t for t in found if (t.hyp is not None) is flag), key=lambda t: size(t.lhs) + size(t.rhs))
        for flag in (False, True)
    }
    wanted = sum(rng.random() < conditional for _ in range(count))
    take = {True: min(wanted, len(groups[True]))}
    take[False] = min(count - take[True], len(groups[False]))
    chosen = []
    for flag, n in take.items():
        group = groups[flag]
        for i in range(n):
            chosen.append(group[rng.randrange(i * len(group) // n, (i + 1) * len(group) // n)])
    return sorted(chosen, key=lambda t: size(t.lhs) + size(t.rhs))


def lemma_rule(t: Theorem, name: str) -> Rule:
    """The theorem as a rule that binds p0, p1, ... in the order of its variables, then its side condition."""
    binders = [("var", "p" + v[1:], ty) for v, ty in t.vars]
    if t.hyp is not None:
        binders.append(("prem", to_bound(t.hyp[0]), to_bound(t.hyp[1])))
    return Rule(name, "lem", tuple(binders), to_bound(t.lhs), to_bound(t.rhs))


# JSON


def fun_to_json(fd: FunDef) -> dict:
    return {
        "name": fd.name,
        "args": "".join(fd.args),
        "ret": fd.ret,
        "rec": fd.rec_arg,
        "eqs": [[to_wire(a), to_wire(b)] for a, b in fd.eqs],
    }


def rule_to_json(r: Rule) -> dict:
    return {
        "name": r.name,
        "kind": r.kind,
        "binders": [list(b) if b[0] == "var" else ["prem", to_wire(b[1]), to_wire(b[2])] for b in r.binders],
        "lhs": to_wire(r.lhs),
        "rhs": to_wire(r.rhs),
    }


def theorem_to_json(t: Theorem) -> dict:
    return {
        "id": t.id,
        "vars": [list(v) for v in t.vars],
        "hyp": None if t.hyp is None else [to_wire(t.hyp[0]), to_wire(t.hyp[1])],
        "lhs": to_wire(t.lhs),
        "rhs": to_wire(t.rhs),
        "lemmas": list(t.lemmas),
    }


def theory_to_json(theory: Theory) -> dict:
    return {
        "id": theory.id,
        "funs": [fun_to_json(fd) for fd in theory.funs],
        "lemmas": [{"rule": rule_to_json(lemma.rule), "proof": lemma.proof} for lemma in theory.lemmas],
        "theorems": [theorem_to_json(t) for t in theory.theorems],
    }


def arities(funs: Iterable[FunDef]) -> dict[str, int]:
    return {fd.name: len(fd.args) for fd in funs}


def rule_from_json(d: Mapping, arity: Mapping[str, int]) -> Rule:
    binders = tuple(
        tuple(b) if b[0] == "var" else ("prem", parse(b[1], arity), parse(b[2], arity)) for b in d["binders"]
    )
    return Rule(d["name"], d["kind"], binders, parse(d["lhs"], arity), parse(d["rhs"], arity))


def theorem_from_json(d: Mapping, theory: str, arity: Mapping[str, int]) -> Theorem:
    hyp = None if d["hyp"] is None else (parse(d["hyp"][0], arity), parse(d["hyp"][1], arity))
    return Theorem(
        d["id"],
        theory,
        tuple((name, ty) for name, ty in d["vars"]),
        hyp,
        parse(d["lhs"], arity),
        parse(d["rhs"], arity),
        tuple(d["lemmas"]),
    )


def theory_from_json(d: Mapping) -> Theory:
    """Inverse of `theory_to_json`. The definitions are checked again."""
    arity = {f["name"]: len(f["args"]) for f in d["funs"]}
    funs: dict[str, FunDef] = {}
    for f in d["funs"]:
        fd = FunDef(
            f["name"],
            tuple(f["args"]),
            f["ret"],
            f["rec"],
            tuple((parse(a, arity), parse(b, arity)) for a, b in f["eqs"]),
        )
        check_fun(fd, funs)
        funs[fd.name] = fd
    return Theory(
        d["id"],
        tuple(funs.values()),
        tuple(Lemma(rule_from_json(x["rule"], arity), x["proof"]) for x in d["lemmas"]),
        tuple(theorem_from_json(t, d["id"], arity) for t in d["theorems"]),
    )


def goal_to_json(g: Goal) -> dict:
    return {
        "vars": [list(v) for v in g.vars],
        "hyps": [rule_to_json(r) for r in g.hyps],
        "ihs": [rule_to_json(r) for r in g.ihs],
        "lhs": to_wire(g.lhs),
        "rhs": to_wire(g.rhs),
    }


def goal_from_json(d: Mapping, arity: Mapping[str, int]) -> Goal:
    return Goal(
        tuple((name, ty) for name, ty in d["vars"]),
        tuple(rule_from_json(r, arity) for r in d["hyps"]),
        tuple(rule_from_json(r, arity) for r in d["ihs"]),
        parse(d["lhs"], arity),
        parse(d["rhs"], arity),
    )


def with_lemmas(t: Theorem, names: Sequence[str]) -> Theorem:
    return replace(t, lemmas=tuple(names))
