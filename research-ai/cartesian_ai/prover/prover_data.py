"""Corpus of the prover: theories, splits, teacher proofs, training states, and the leakage audit.

    python -m cartesian_ai.prover.prover_data build --out DIR --workers 2
    python -m cartesian_ai.prover.prover_data audit --out DIR

`build_corpus` works in this order. A step uses only the results of earlier ones, and every random choice is seeded by
the index of its theory, so the corpus does not depend on the number of workers.

1. Definitions are assigned to the training, validation or test side by the hash of their skeleton. Functions that
   occur in the external problems of `tip.py` are never used for training.
2. Training theories are sampled, and their conjectures assigned to training, tier A or tier B by their keys.
3. Validation and test theories are sampled. A function that behaves like a training function is refused, for
   validation also one of the external problems, and for test also one of validation.
4. The items of all tiers are fixed. Only now does proof search start.
5. The teacher proves training theorems and the given lemmas. Lean checks every proof.
6. The states of the searches are written to shards, without those that repeat an evaluation theorem.

`audit_leakage` reads only the written files and recomputes every key.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import math
import multiprocessing
import random
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path
from typing import Any

from . import keys, theories
from .engine import Action, Goal, apply, exact_key, is_usable
from .policy import BreadthFirst, GoalSize
from .render import RenderError, proof_name, render_body, render_proof, statement_name
from .search import Budget, Search, State, listed_actions, search_many
from .terms import FunDef, Lemma, Rule, Theorem, Theory, to_wire, variables
from .theories import GenConfig, Refuted, theory_rules

EVAL_TIERS = ("val_defs", "A_theorem", "B_shape", "C_defs")
FALSE_TIER = "F_false"
# Theory numbers of each part. `tip.py` numbers its theories above these ranges.
FIRST_ID = {
    "train": 0,
    "val_defs": 100_000,
    "C_defs": 200_000,
    "A_theorem": 300_000,
    "B_shape": 400_000,
    "F_false": 500_000,
}


class HeldOutLeakError(RuntimeError):
    """Training data that contains an evaluation item."""


@dataclass(frozen=True)
class CorpusConfig:
    """The defaults are the sizes of the CPU profile."""

    seed: int = 0
    salt: str = "cartesian-prover-v1"
    train_theories: int = 3000
    val_theories: int = 50
    test_theories: int = 120
    per_eval_theory: int = 2
    a_items: int = 60
    b_items: int = 60
    false_items: int = 50
    a_share: float = 0.03
    b_share: float = 0.10
    teacher_calls: int = 512
    teacher_alpha: float = 0.2
    states_per_theorem: int = 40
    easy_states: int = 4  # of these, goals that one `norm` proves
    exhaustive_calls: int = 4  # proofs up to this size are searched exhaustively for the labels
    unsolved_after: int = 32
    function_share: float = 0.05  # of the validation or test theories may contain the same function
    skip_one_step: bool = False  # no evaluation item that one induction or case split and `norm` prove
    shard_theories: int = 250
    gen: GenConfig = field(default_factory=GenConfig)

    @classmethod
    def from_mapping(cls, values: Mapping[str, Any]) -> CorpusConfig:
        """From parsed YAML or JSON. Unknown names are errors."""
        values = dict(values)
        gen = GenConfig(**{k: _tuples(v) for k, v in dict(values.pop("gen", {})).items()})
        return cls(**values, gen=gen)


def _tuples(value: Any) -> Any:
    return tuple(_tuples(v) for v in value) if isinstance(value, (list, tuple)) else value


# Withheld definitions


@dataclass(frozen=True)
class Withheld:
    """Skeletons and behaviours that a training function must not have."""

    skeletons: frozenset[str]
    behaviours: frozenset[str]

    def __or__(self, other: Withheld) -> Withheld:
        return Withheld(self.skeletons | other.skeletons, self.behaviours | other.behaviours)


@dataclass(frozen=True)
class HeldOut:
    """Keys of the evaluation items. `shapes` are those of tier B."""

    statements: frozenset[str]
    shapes: frozenset[str]
    skeletons: frozenset[str]
    behaviours: frozenset[str]
    # Items of tier A with canonical functions, by each function they contain.
    withheld_theorems: Mapping[str, Sequence[Theorem]] = field(default_factory=dict)


def tip_withheld() -> Withheld:
    """The functions of the external problems."""
    from . import tip

    skeletons: set[str] = set()
    outputs: set[str] = set()
    for theory in tip.theories():
        skeletons |= {k.skeleton for k in keys.skeletons(theory.funs).values()}
        outputs |= set(keys.behaviours(theory.funs).values())
    return Withheld(frozenset(skeletons), frozenset(outputs))


class _Allowed:
    """The rule for functions of one side of the split."""

    def __init__(self, side: str, salt: str, withheld: Withheld) -> None:
        self.side = side
        self.salt = salt
        self.withheld = withheld

    def __call__(self, fd: FunDef, earlier: Mapping[str, FunDef]) -> bool:
        before = tuple(earlier.values())
        key = keys.skeletons((*before, fd))[fd.name].skeleton
        if keys.side_of(key, self.salt) != self.side or key in self.withheld.skeletons:
            return False
        # The comparison of behaviour is the most expensive test and comes last.
        if not self.withheld.behaviours or theories.is_degenerate(fd, before):
            return not self.withheld.behaviours
        return keys.behaviour(fd, theories.compile_funs((*before, fd))) not in self.withheld.behaviours


# Workers


_shared: dict[str, Any] = {}


def _initialise(shared: dict[str, Any]) -> None:
    _shared.clear()
    _shared.update(shared)


def _ready(server: bool) -> None:
    """Runs once per worker before the first task. The pause leaves the other such calls to the other workers."""
    if server:
        _server()
    time.sleep(0.2)


def _call(task: Callable[[Any], Any], arg: Any) -> Any:
    return task(arg)


class _Workers:
    """Maps tasks over processes; results come in order. With one worker everything runs in this process.

    `start_seconds` is the time until the workers were ready. It does not grow with the corpus, and `calibrate` in
    `pipeline.py` must not scale it.
    """

    def __init__(self, count: int, shared: dict[str, Any], server: bool = False) -> None:
        start = time.perf_counter()
        self.pool = None
        if count > 1:
            self.pool = multiprocessing.get_context("spawn").Pool(count, _initialise, (shared,))
            self.pool.map(_ready, [server] * count, 1)
        else:
            _initialise(shared)
            if server:
                _server()
        self.start_seconds = time.perf_counter() - start

    def map(self, task: Callable[[Any], Any], args: Iterable[Any], chunk: int = 4) -> Iterator[Any]:
        if self.pool is None:
            return map(task, args)
        return self.pool.imap(partial(_call, task), args, chunk)

    def search(self, task: Callable[[Any], Any], args: Sequence[Any], block: int = 32) -> Iterator[Any]:
        """`map` for a caller that stops early. At most one block of tasks is computed in vain."""
        for i in range(0, len(args), block):
            yield from list(self.map(task, args[i : i + block], 1))

    def __enter__(self) -> _Workers:
        return self

    def __exit__(self, *_: object) -> None:
        if self.pool is not None:
            self.pool.close()
            self.pool.join()
        elif (server := _shared.pop("server", None)) is not None:
            server.close()


# Theories and conjectures


@dataclass(frozen=True)
class Explored:
    """A theory with its functions' keys and its conjectures by tier. Theorem numbers are not final.

    `skipped` holds the ids of conjectures that may serve as lemmas but not as evaluation items.
    """

    theory: Theory
    skeletons: tuple[str, ...]
    behaviours: tuple[str, ...]
    by_tier: dict[str, list[Theorem]]
    refuted: list[Refuted]
    skipped: frozenset[str]

    def items(self, tier: str) -> list[Theorem]:
        """The conjectures from which the evaluation items of a tier are drawn."""
        return [t for t in self.by_tier.get(tier, ()) if t.id not in self.skipped]


def statement_tier(t: Theorem, theory: Theory, canon: Mapping[str, keys.FunKey], cfg: CorpusConfig) -> str:
    """Tier of a conjecture about training functions. The shape is tested first."""
    if keys.fraction(cfg.salt + " shape", keys.shape(t, theory.funs)) < cfg.b_share:
        return "B_shape"
    if keys.fraction(cfg.salt + " statement", keys.statement_key(t, canon)) < cfg.a_share:
        return "A_theorem"
    return "train"


def _explore(job: tuple[str, int]) -> Explored | None:
    side, index = job
    cfg: CorpusConfig = _shared["cfg"]
    rng = random.Random(f"{cfg.seed} {side} {index}")
    gen = cfg.gen
    if side != "train":
        # Few candidates fall on the small sides, so more are needed.
        gen = replace(gen, attempts=gen.attempts * (5 if side == "test" else 12))
    allowed = _Allowed(side, cfg.salt, _shared["withheld"][side])
    theory = theories.sample_theory(rng, gen, allowed, f"T{index}")
    if theory is None:
        return None
    found, refuted = theories.explore(theory, rng, gen)
    canon = keys.skeletons(theory.funs)
    by_tier: dict[str, list[Theorem]] = {}
    for t in found:
        tier = statement_tier(t, theory, canon, cfg) if side == "train" else side
        by_tier.setdefault(tier, []).append(t)
    skipped: frozenset[str] = frozenset()
    if cfg.skip_one_step:
        rules = theory_rules(theory)
        skipped = frozenset(
            t.id for tier, ts in by_tier.items() if tier != "train" for t in ts if theories.is_one_step(t, rules)
        )
    behaviours = keys.behaviours(theory.funs)
    order = [fd.name for fd in theory.funs]
    return Explored(
        theory,
        tuple(canon[n].skeleton for n in order),
        tuple(behaviours[n] for n in order),
        by_tier,
        refuted,
        skipped,
    )


def _renumber(t: Theorem, theory_id: str, index: int) -> Theorem:
    return replace(t, id=f"{theory_id}.s{index}", theory=theory_id)


@dataclass(frozen=True)
class Plan:
    """A theory with its fixed items and the conjectures from which its lemmas are taken."""

    tier: str
    theory: Theory
    lemma_pool: tuple[Theorem, ...]
    wants_lemmas: bool


def _plan(
    tier: str, number: int, source: Theory, items: Sequence[Theorem], pool: Sequence[Theorem], lemmas: bool
) -> Plan:
    name = f"T{FIRST_ID[tier] + number}"
    chosen = tuple(_renumber(t, name, i) for i, t in enumerate(items, 1))
    # A lemma from which an item follows at once would make the item trivial.
    rest = [t for t in pool if t not in items and not any(theories.is_instance(x, t) for x in items)]
    return Plan(tier, Theory(name, source.funs, (), chosen), tuple(rest), lemmas)


# Teacher


@dataclass
class Taught:
    """`search` is the one that proved the theorem, or the first one if none did."""

    search: Search
    calls: int


def teach(t: Theorem, theory: Theory, calls: int = 512, alpha: float = 0.2) -> Taught:
    """Search by goal size, then breadth first if that fails."""
    first, _ = search_many([(t, theory)], GoalSize(alpha), Budget(calls), 0, 1)[0]
    if first.root.proved:
        return Taught(first, first.calls)
    second, _ = search_many([(t, theory)], BreadthFirst(), Budget(calls), 0, 1)[0]
    return Taught(second if second.root.proved else first, first.calls + second.calls)


def make_lemmas(plan: Plan, rng: random.Random, cfg: CorpusConfig) -> tuple[Theory, list[tuple[Theorem, Taught]]]:
    """The theory with one to four lemmas that the teacher proved, and the searches that proved them.

    Small conjectures are preferred; whether they help is not considered.
    """
    wanted = rng.randint(1, 4)
    pool = [t for t in plan.lemma_pool if is_usable(theories.lemma_rule(t, "lem0"))][:12]
    rng.shuffle(pool)
    lemmas: list[Lemma] = []
    taught = []
    for source in pool[:6]:
        if len(lemmas) == wanted:
            break
        t = _renumber(source, plan.theory.id, 900 + len(lemmas))
        result = teach(t, plan.theory, cfg.teacher_calls, cfg.teacher_alpha)
        if result.search.root.proved:
            proof = render_body(t, result.search.tree(), plan.theory)
            lemmas.append(Lemma(theories.lemma_rule(t, f"lem{len(lemmas)}"), proof))
            taught.append((t, result))
    names = tuple(lemma.rule.name for lemma in lemmas)
    items = tuple(theories.with_lemmas(t, names) for t in plan.theory.theorems)
    return replace(plan.theory, lemmas=tuple(lemmas), theorems=items), taught


# Labels


class ShortProofs:
    """Sizes of the shortest proofs of at most a few calls, found by trying every action of every goal.

    A search stops at its first proof. The actions that it never executed, and those that it executed and left, would
    otherwise count as wrong although many of them start a proof that is as short or shorter.
    """

    NONE = 1 << 30

    def __init__(self, rules: tuple[Rule, ...]) -> None:
        self.rules = rules
        self.known: dict[tuple[str, int], tuple[int, int]] = {}  # largest limit tried, size

    def of_goal(self, g: Goal, inductions: int, limit: int) -> int:
        """Size of the shortest proof with at most `limit` calls, or `NONE`."""
        if limit <= 0:
            return self.NONE
        key = (exact_key(g), inductions)
        tried, size = self.known.get(key, (0, self.NONE))
        if size > tried and tried < limit:
            size = self.NONE
            for a in listed_actions(g, self.rules, inductions)[0]:
                size = min(size, self.of_action(g, a, inductions, min(limit, size - 1)))
                if size == 1:
                    break
            self.known[key] = (limit, size)
        return size if size <= limit else self.NONE

    def of_action(self, g: Goal, a: Action, inductions: int, limit: int) -> int:
        """The same for proofs that start with the action `a`."""
        if limit <= 0:
            return self.NONE
        out = apply(g, a, self.rules)
        inductions += a.kind == "ind"
        size = 1
        kids = [k for k, closer in zip(out.kids, out.done) if closer is None]
        for n, kid in enumerate(kids, 1):
            # Each later kid needs one call at least.
            size += self.of_goal(kid, inductions, limit - size - (len(kids) - n))
            if size >= self.NONE:
                return self.NONE
        return size


def state_records(taught: Taught, t: Theorem, rng: random.Random, cfg: CorpusConfig) -> list[dict]:
    """Training examples from a search graph.

    `good` holds the indices of the actions that start a shortest known proof of the goal, and `size` the number of
    calls of that proof. For goals that the search has solved, proofs of up to `exhaustive_calls` calls are known
    completely; longer ones are those of the search. A goal that stayed open after `unsolved_after` calls has no good
    action and no size.

    Most solved goals of a search are closed by a single `norm`. They teach little and would crowd out the others, so
    only `easy_states` of them are kept.
    """
    search = taught.search
    sizes = search.proof_sizes()
    solved = [n for n in search.nodes if n.proved and n.actions is not None]
    failed = [n for n in search.nodes if not n.proved and n.actions and n.calls >= cfg.unsolved_after]
    short = ShortProofs(search.rules)
    # `norm` is listed first wherever it changes the goal.
    easy = [
        n
        for n in solved[1:]
        if n.actions[0].kind == "norm" and short.of_action(n.goal, n.actions[0], n.inductions, 1) == 1
    ]
    if len(easy) > cfg.easy_states:
        dropped = {n.index for n in easy}.difference(n.index for n in rng.sample(easy, cfg.easy_states))
        solved = [n for n in solved if n.index not in dropped]
    records = []
    for nodes in (solved, failed):
        if len(nodes) > cfg.states_per_theorem:
            nodes = [nodes[0], *rng.sample(nodes[1:], cfg.states_per_theorem - 1)]
        for n in nodes:
            size = sizes[n.index] if n.proved else None
            good = search.shortest_actions(n, sizes) if n.proved else []
            if size is not None:
                limit = min(size, cfg.exhaustive_calls)
                found = [short.of_action(n.goal, a, n.inductions, limit) for a in n.actions]
                if min(found) <= limit:
                    size = min(found)
                    good = [i for i, calls in enumerate(found) if calls == size]
            records.append(
                {
                    "theorem": t.id,
                    "goal": theories.goal_to_json(n.goal),
                    "inductions": n.inductions,
                    "actions": len(n.actions),
                    "good": sorted(good),
                    "size": size,
                    "calls": n.calls,
                }
            )
    return records


def load_state(record: Mapping[str, Any], theory: Theory, rules: tuple[Rule, ...], t: Theorem) -> State:
    """The state of a record. Its actions are listed again by the engine and compared with the stored number."""
    goal = theories.goal_from_json(record["goal"], theories.arities(theory.funs))
    actions, _ = listed_actions(goal, rules, record["inductions"])
    if len(actions) != record["actions"]:
        raise ValueError(
            f"{t.id}: the engine lists {len(actions)} actions, the shard was written with {record['actions']}"
        )
    return State(goal, actions, rules, t, theory)


# Proofs of one theory


@dataclass(frozen=True)
class Proved:
    """Result of the teacher on one theory."""

    plan: Plan
    theory: Theory | None  # None if Lean refused the theory or the lemmas are missing
    records: list[dict]
    counts: Counter


def _server() -> Any:
    """The proof server of this process, or None if the corpus is built without Lean."""
    if not _shared["lean"]:
        return None
    if "server" not in _shared:
        from .lean_server import LeanServer

        _shared["server"] = LeanServer()
    return _shared["server"]


def gives_away(g: Goal, funs: Sequence[FunDef], canon: Mapping[str, keys.FunKey], held: HeldOut) -> bool:
    """Whether a training goal is an evaluation statement, is more general than an item of tier A, or has the shape of
    an item of tier B."""
    return (
        bool(held.statements.intersection(keys.goal_keys(g, canon)))
        or keys.goal_shape(g, funs) in held.shapes
        or _generalises(g, canon, held.withheld_theorems)
    )


def _generalises(g: Goal, canon: Mapping[str, keys.FunKey], items: Mapping[str, Sequence[Theorem]]) -> bool:
    """Whether an item is an instance of a goal, which may have one hypothesis. Induction hypotheses are ignored."""
    if len(g.hyps) > 1:
        return False
    hyp = (g.hyps[0].lhs, g.hyps[0].rhs) if g.hyps else None
    present = {name for side in (g.lhs, g.rhs, *(hyp or ())) for name in variables(side)}
    known = tuple(v for v in g.vars if v[0] in present)
    t = keys.canonical_theorem(Theorem("", "", known, hyp, g.lhs, g.rhs, ()), canon)
    return any(theories.is_instance(x, t) for head in keys.function_tokens(t) for x in items.get(head, ()))


def _prove_plan(plan: Plan) -> Proved:
    """Finds the lemmas of a theory, proves its items if they are for training, and has Lean check the results."""
    from .lean_server import LeanError

    cfg: CorpusConfig = _shared["cfg"]
    held: HeldOut = _shared["held"]
    rng = random.Random(f"{cfg.seed} prove {plan.theory.id}")
    counts: Counter = Counter()
    theory, taught = plan.theory, []
    if plan.wants_lemmas:
        theory, taught = make_lemmas(plan, rng, cfg)
        counts["lemma theories"] += 1
        counts["lemmas"] += len(theory.lemmas)
    server = _server()
    if server is not None:
        try:
            # Loading checks the definitions, the statements and the proofs of the lemmas.
            server.load(theory)
        except LeanError as e:
            counts["refused theories"] += 1
            counts[f"refused: {str(e)[:160]}"] += 1
            return Proved(plan, None, [], counts)
    if plan.tier not in ("train", "val_defs"):
        return Proved(plan, theory, [], counts)

    canon = keys.skeletons(theory.funs)
    records: list[dict] = []
    for t, result in [*taught, *((t, None) for t in theory.theorems)]:
        item = result is None
        if item:
            result = teach(t, theory, cfg.teacher_calls, cfg.teacher_alpha)
            counts["theorems"] += 1
            counts["calls"] += result.calls
            if result.search.root.proved:
                counts["closed"] += 1
                if server is not None and not _accepted(server, t, result.search, theory, counts):
                    continue
                counts["proved"] += 1
        for r in state_records(result, t, rng, cfg):
            goal = theories.goal_from_json(r["goal"], theories.arities(theory.funs))
            if plan.tier == "train" and gives_away(goal, theory.funs, canon, held):
                counts["states dropped as evaluation goals"] += 1
                continue
            # A lemma was proved before the lemmas were given.
            records.append({"theory": theory.id, "lemmas": list(t.lemmas), **r})
    return Proved(plan, theory, records, counts)


def _accepted(server: Any, t: Theorem, search: Search, theory: Theory, counts: Counter) -> bool:
    try:
        script = render_proof(t, search.tree(), theory)
    except RenderError as e:
        counts["rejected"] += 1
        counts[f"rejected: {str(e)[:160]}"] += 1
        return False
    result = server.check(theory.id, proof_name(t), statement_name(t), script)
    if result.ok:
        return True
    counts["no answer" if result.failed else "rejected"] += 1
    counts[f"rejected: {result.why[:160]}"] += 1
    return False


# Building


def conditional_rate(found: Sequence[Sequence[Theorem]], share: float) -> float:
    """How often a theory that has conditional conjectures must give one, so that `share` of all items have a side
    condition. Many theories have none, because none of their functions returns a Bool."""
    offered = [ts for ts in found if ts]
    able = sum(any(t.hyp is not None for t in ts) for ts in offered)
    return min(1.0, share * len(offered) / able) if able else 0.0


def _canonical(plan: Plan) -> list[Theorem]:
    canon = keys.skeletons(plan.theory.funs)
    return [keys.canonical_theorem(t, canon) for t in plan.theory.theorems]


def _is_near(x: Theorem, training: Sequence[Theorem]) -> bool:
    """Whether `x` is an instance of a training theorem or the reverse."""
    return any(theories.is_instance(x, t) or theories.is_instance(t, x) for t in training)


def _by_functions(items: Iterable[Theorem]) -> dict[str, list[Theorem]]:
    """Theorems by each function they contain. Theorems without a common function are never instances of each other."""
    index: dict[str, list[Theorem]] = {}
    for t in items:
        for head in keys.function_tokens(t):
            index.setdefault(head, []).append(t)
    return index


def _near_any(x: Theorem, index: Mapping[str, list[Theorem]]) -> bool:
    return any(_is_near(x, index.get(head, ())) for head in keys.function_tokens(x))


def _statement_plans(
    tier: str, explored: Sequence[Explored], count: int, rng: random.Random, exclude: Callable[[Theorem], bool]
) -> list[Plan]:
    """Plans for the items of tier A or B, one theorem per theory, with a surplus for failed lemmas."""
    candidates = [e for e in explored if e.items(tier)]
    rng.shuffle(candidates)
    plans: list[Plan] = []
    known: set[str] = set()
    for e in candidates:
        if len(plans) == 2 * count:
            break
        t = rng.choice(e.items(tier))
        canon = keys.skeletons(e.theory.funs)
        key = keys.statement_key(t, canon)
        if key in known or exclude(keys.canonical_theorem(t, canon)):
            continue
        known.add(key)
        plans.append(_plan(tier, len(plans), e.theory, [t], e.by_tier.get("train", []), len(plans) % 2 == 0))
    return plans


def _sample_side(pool: _Workers, side: str, count: int, cfg: CorpusConfig) -> tuple[list[Explored], int]:
    """Theories for `count` evaluation theories and a reserve, and the number of tries.

    Simple functions are sampled again and again: without a limit, addition occurred in the statements of a third of the
    test theories. The tier would then measure few functions, and its theories would not be independent, as the
    resampling of theories assumes.
    """
    wanted = count + count // 2 + 2
    limit = max(2, math.ceil(cfg.function_share * count))
    uses: Counter = Counter()
    sampled: list[Explored] = []
    tries = 0
    for e in pool.search(_explore, [(side, i) for i in range(40 * count + 40)]):
        tries += 1
        # With enough unconditional conjectures the choice of items can fill the theory whatever is drawn.
        if e is None or sum(t.hyp is None for t in e.items(side)) < cfg.per_eval_theory:
            continue
        if any(uses[b] >= limit for b in e.behaviours):
            continue
        uses.update(set(e.behaviours))
        sampled.append(e)
        if len(sampled) == wanted:
            break
    return sampled, tries


def _new_items(
    e: Explored, side: str, rng: random.Random, count: int, conditional: float, known: set[str]
) -> list[Theorem]:
    """Items of a theory whose statements are not among `known`, to which they are added; none if none were found."""
    canon = keys.skeletons(e.theory.funs)
    for _ in range(20):
        items = theories.select(e.items(side), rng, count, conditional)
        own = {keys.statement_key(t, canon) for t in items}
        if len(own) == len(items) and not own & known:
            known |= own
            return items
    return []


def _take_balanced(proved: Iterable[Proved], count: int) -> tuple[list[Proved], bool]:
    """The first `count` theories, half of them with lemmas. The flag says whether there were enough."""
    kept: dict[bool, list[Proved]] = {True: [], False: []}
    quota = {True: count // 2, False: count - count // 2}
    for p in proved:
        flag = p.plan.wants_lemmas
        if p.theory is None or flag and not p.theory.lemmas or len(kept[flag]) == quota[flag]:
            continue
        kept[flag].append(p)
        if all(len(kept[f]) == quota[f] for f in quota):
            break
    chosen = sorted((*kept[True], *kept[False]), key=lambda p: int(p.plan.theory.id[1:]))
    return chosen, len(chosen) == count


def _write_lines(path: Path, rows: Iterable[Mapping[str, Any]]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, separators=(",", ":"), ensure_ascii=False) + "\n")
            count += 1
    return count


def _read_lines(path: Path) -> Iterator[dict]:
    with path.open(encoding="utf-8") as f:
        for line in f:
            yield json.loads(line)


def build_corpus(cfg: CorpusConfig, out: Path, workers: int = 1, lean: bool = True, log: Callable = print) -> dict:
    """Writes the corpus to `out` and returns its counts, which are also stored in `meta.json`.

    With `lean=False` no proof is checked; `meta.json` says so, and such a corpus is only for tests.
    """
    out = Path(out)
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"{out} is not empty")
    start = time.perf_counter()
    counts: Counter = Counter()
    seconds = {"start of the workers": 0.0}

    def stage(name: str) -> None:
        seconds[name] = round(time.perf_counter() - start - sum(seconds.values()), 1)
        log(f"{name}: {seconds[name]} s")

    def workers_for(server: bool = False) -> _Workers:
        pool = _Workers(workers, shared, server)
        seconds["start of the workers"] += pool.start_seconds
        return pool

    external = tip_withheld()
    shared: dict[str, Any] = {"cfg": cfg, "lean": lean}
    shared["withheld"] = {"train": external}
    rng = random.Random(f"{cfg.seed} choice")

    # Training theories and the conjectures of all statement tiers.
    with workers_for() as pool:
        explored = [e for e in pool.map(_explore, (("train", i) for i in range(cfg.train_theories))) if e is not None]
    stage("training theories")
    train_skeletons = {k for e in explored for k in e.skeletons}
    train_behaviours = frozenset(k for e in explored for k in e.behaviours)
    counts["training theories"] = len(explored)
    counts["training functions"] = sum(len(e.theory.funs) for e in explored)
    counts["training skeletons"] = len(train_skeletons)
    counts["training behaviours"] = len(train_behaviours)
    for tier in ("train", "A_theorem", "B_shape"):
        counts[f"conjectures {tier}"] = sum(len(e.by_tier.get(tier, ())) for e in explored)

    conditional = conditional_rate([e.by_tier.get("train", []) for e in explored], cfg.gen.conditional)
    train_plans = []
    for n, e in enumerate(explored):
        found = e.by_tier.get("train", [])
        items = theories.select(found, rng, cfg.gen.per_theory, conditional)
        if items:
            train_plans.append(_plan("train", n, e.theory, items, found, rng.random() < 0.5))
    counts["conditional training theorems"] = sum(t.hyp is not None for p in train_plans for t in p.theory.theorems)

    # Tiers A and B. The pool from which training lemmas are drawn counts as training data as well.
    statements = []
    for p in train_plans:
        canon = keys.skeletons(p.theory.funs)
        pool_items = p.lemma_pool if p.wants_lemmas else ()
        statements += [keys.canonical_theorem(t, canon) for t in (*p.theory.theorems, *pool_items)]
    near = _by_functions(statements)
    a_plans = _statement_plans("A_theorem", explored, cfg.a_items, rng, lambda t: _near_any(t, near))
    b_plans = _statement_plans("B_shape", explored, cfg.b_items, rng, lambda t: False)
    stage("statement tiers")

    # Validation and test theories.
    training = Withheld(frozenset(train_skeletons), train_behaviours)
    # The parameters are tuned on validation, so its functions must not be those of a test tier either.
    shared["withheld"] = {"val": training | external}
    eval_plans: dict[str, list[Plan]] = {"A_theorem": a_plans, "B_shape": b_plans}
    false_rows = []
    for side, tier, count in (("val", "val_defs", cfg.val_theories), ("test", "C_defs", cfg.test_theories)):
        with workers_for() as pool:
            sampled, tries = _sample_side(pool, side, count, cfg)
        counts[f"{tier} theories sampled"] = tries
        if side == "val":
            seen = Withheld(
                frozenset(k for e in sampled for k in e.skeletons), frozenset(k for e in sampled for k in e.behaviours)
            )
            shared["withheld"] = {"test": training | seen}
        # Bool functions are not equally frequent on the three sides, so each side has its own rate.
        rate = conditional_rate([e.items(side) for e in sampled], cfg.gen.conditional)
        plans: list[Plan] = []
        chosen_keys: set[str] = set()
        for e in sampled:
            items = _new_items(e, side, rng, cfg.per_eval_theory, rate, chosen_keys)
            if not items:
                continue
            plans.append(_plan(tier, len(plans), e.theory, items, e.by_tier[side], len(plans) % 2 == 0))
            if side == "test" and e.refuted and len(false_rows) < cfg.false_items:
                false_rows.append(_false_row(e, rng.choice(e.refuted), len(false_rows)))
        eval_plans[tier] = plans
        if len(plans) < count:
            raise RuntimeError(f"{tier}: only {len(plans)} of {count} theories were found")
    counts[FALSE_TIER] = len(false_rows)
    stage("validation and test theories")

    # Proof search. From here on the items do not change; a tier only skips theories whose lemmas failed.
    statements_held: set[str] = set()
    for plans in eval_plans.values():
        for p in plans:
            canon = keys.skeletons(p.theory.funs)
            statements_held |= {keys.statement_key(t, canon) for t in p.theory.theorems}
    shapes = frozenset(keys.shape(t, p.theory.funs) for p in b_plans for t in p.theory.theorems)
    withheld_theorems = _by_functions(t for p in a_plans for t in _canonical(p))
    shared["held"] = HeldOut(frozenset(statements_held), shapes, frozenset(), frozenset(), withheld_theorems)
    with workers_for(lean) as pool:
        for tier, count in zip(EVAL_TIERS, (cfg.val_theories, cfg.a_items, cfg.b_items, cfg.test_theories)):
            done = list(pool.map(_prove_plan, eval_plans[tier], 1))
            chosen, enough = _take_balanced(done, count)
            if not enough:
                raise RuntimeError(f"{tier}: only {len(chosen)} of {count} theories remain")
            for p in done:
                counts.update({f"{tier}: {k}": v for k, v in p.counts.items()})
            _write_lines(out / "theories" / f"{tier}.jsonl", (theories.theory_to_json(p.theory) for p in chosen))
            if tier == "val_defs":
                counts["validation states"] = _write_lines(
                    out / "states" / "val.jsonl", (r for p in chosen for r in p.records)
                )
        _write_lines(out / "theories" / f"{FALSE_TIER}.jsonl", false_rows)
        stage("lemmas of the evaluation tiers")

        shard: list[dict] = []
        shards = 0
        accepted: list[dict] = []
        for n, p in enumerate(pool.map(_prove_plan, train_plans, 4), 1):
            counts.update(p.counts)
            if p.theory is not None:
                accepted.append(theories.theory_to_json(p.theory))
                shard += p.records
            if n % cfg.shard_theories == 0 or n == len(train_plans):
                counts["training states"] += _write_lines(out / "states" / f"train-{shards:05d}.jsonl", shard)
                counts["solved training states"] += sum(r["size"] is not None for r in shard)
                shards += 1
                shard = []
                log(f"teacher: {n}/{len(train_plans)} theories, {counts['proved']}/{counts['theorems']} proved")
        _write_lines(out / "theories" / "train.jsonl", accepted)
    stage("teacher")

    meta = {
        "config": dataclasses.asdict(cfg),
        "lean_checked": lean,
        "counts": dict(sorted(counts.items())),
        "seconds": {name: round(value, 1) for name, value in seconds.items()},
        "sha256": {str(p.relative_to(out)): _sha256(p) for p in sorted(out.rglob("*.jsonl"))},
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
    return meta


def _false_row(e: Explored, wrong: Refuted, number: int) -> dict:
    name = f"T{FIRST_ID[FALSE_TIER] + number}"
    t = _renumber(wrong.theorem, name, 1)
    row = theories.theory_to_json(Theory(name, e.theory.funs, (), (t,)))
    return {**row, "counterexamples": {t.id: [[v, to_wire(value)] for v, value in wrong.env]}}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# Reading


def load_theories(root: Path, tier: str) -> list[Theory]:
    return [theories.theory_from_json(d) for d in _read_lines(Path(root) / "theories" / f"{tier}.jsonl")]


def state_files(root: Path, split: str) -> list[Path]:
    """Shards of `train` or `val`."""
    return sorted((Path(root) / "states").glob("train-*.jsonl" if split == "train" else "val.jsonl"))


def load_states(root: Path, split: str) -> Iterator[tuple[State, dict]]:
    """The states of a split with their records."""
    known = {theory.id: theory for theory in load_theories(root, "train" if split == "train" else "val_defs")}
    rules: dict[tuple, tuple[Rule, ...]] = {}
    for path in state_files(root, split):
        for record in _read_lines(path):
            theory = known[record["theory"]]
            given = tuple(record["lemmas"])
            if (theory.id, given) not in rules:
                rules[theory.id, given] = theory_rules(theory, given)
            # Lemmas are not among the theorems of the theory; their states carry a statement without a number.
            t = next((x for x in theory.theorems if x.id == record["theorem"]), None)
            if t is None:
                t = Theorem(record["theorem"], theory.id, (), None, (), (), given)
            yield load_state(record, theory, rules[theory.id, given], t), record


# Audit


def _given_statements(theory: Theory) -> list[Theorem]:
    """The items of a theory and its lemmas as theorems."""
    out = list(theory.theorems)
    for lemma in theory.lemmas:
        r = lemma.rule
        prem = next(((b[1], b[2]) for b in r.binders if b[0] == "prem"), None)
        back = theories.to_free
        vs = tuple(("v" + b[1][1:], b[2]) for b in r.binders if b[0] == "var")
        hyp = None if prem is None else (back(prem[0]), back(prem[1]))
        out.append(Theorem(f"{theory.id}.{r.name}", theory.id, vs, hyp, back(r.lhs), back(r.rhs), ()))
    return out


def held_out(root: Path) -> HeldOut:
    """Evaluation items of a corpus, together with the functions of the external problems."""
    external = tip_withheld()
    statements: set[str] = set()
    shapes: set[str] = set()
    skeletons = set(external.skeletons)
    outputs = set(external.behaviours)
    withheld: list[Theorem] = []
    for tier in EVAL_TIERS:
        for theory in load_theories(root, tier):
            canon = keys.skeletons(theory.funs)
            if tier == "A_theorem":
                withheld += [keys.canonical_theorem(t, canon) for t in theory.theorems]
            statements |= {keys.statement_key(t, canon) for t in theory.theorems}
            if tier == "B_shape":
                shapes |= {keys.shape(t, theory.funs) for t in theory.theorems}
            if tier in ("C_defs", "val_defs"):
                skeletons |= {k.skeleton for k in canon.values()}
                outputs |= set(keys.behaviours(theory.funs).values())
    return HeldOut(
        frozenset(statements), frozenset(shapes), frozenset(skeletons), frozenset(outputs), _by_functions(withheld)
    )


def audit_leakage(root: Path) -> dict[str, int]:
    """Counts of overlaps between the training files and the evaluation files. All must be 0."""
    root = Path(root)
    held = held_out(root)
    found = dict.fromkeys(
        (
            *("theorems", "states", "tier A instances", "skeletons", "behaviours", "tier B shapes"),
            *(
                "states above tier A",
                "tier B shapes of states",
                "unknown theories",
                "validation functions in a test tier",
                "repeated items",
            ),
        ),
        0,
    )
    canon: dict[str, dict[str, keys.FunKey]] = {}
    arity: dict[str, dict[str, int]] = {}
    functions: dict[str, tuple[FunDef, ...]] = {}
    training: list[Theorem] = []
    for theory in load_theories(root, "train"):
        canon[theory.id] = keys.skeletons(theory.funs)
        arity[theory.id] = theories.arities(theory.funs)
        functions[theory.id] = theory.funs
        found["skeletons"] += sum(k.skeleton in held.skeletons for k in canon[theory.id].values())
        found["behaviours"] += sum(b in held.behaviours for b in keys.behaviours(theory.funs).values())
        for t in _given_statements(theory):
            found["theorems"] += keys.statement_key(t, canon[theory.id]) in held.statements
            found["tier B shapes"] += keys.shape(t, theory.funs) in held.shapes
            training.append(keys.canonical_theorem(t, canon[theory.id]))
    index = _by_functions(training)
    for theory in load_theories(root, "A_theorem"):
        c = keys.skeletons(theory.funs)
        found["tier A instances"] += sum(_near_any(keys.canonical_theorem(t, c), index) for t in theory.theorems)
    for path in state_files(root, "train"):
        for r in _read_lines(path):
            if r["theory"] not in canon:
                found["unknown theories"] += 1
                continue
            goal = theories.goal_from_json(r["goal"], arity[r["theory"]])
            found["states"] += bool(held.statements.intersection(keys.goal_keys(goal, canon[r["theory"]])))
            found["states above tier A"] += _generalises(goal, canon[r["theory"]], held.withheld_theorems)
            found["tier B shapes of states"] += keys.goal_shape(goal, functions[r["theory"]]) in held.shapes
    # The parameters are tuned on validation. Its functions must not be those of the primary tier or the external one.
    external = tip_withheld()
    of_side = {
        tier: [
            (theory, keys.skeletons(theory.funs), set(keys.behaviours(theory.funs).values()))
            for theory in load_theories(root, tier)
        ]
        for tier in EVAL_TIERS
    }
    tested = external | Withheld(
        frozenset(k.skeleton for _, c, _ in of_side["C_defs"] for k in c.values()),
        frozenset(b for *_, outputs in of_side["C_defs"] for b in outputs),
    )
    for _, c, outputs in of_side["val_defs"]:
        found["validation functions in a test tier"] += len(
            {k.skeleton for k in c.values()} & tested.skeletons | outputs & tested.behaviours
        )
    for part in of_side.values():
        items = [keys.statement_key(t, c) for theory, c, _ in part for t in theory.theorems]
        found["repeated items"] += len(items) - len(set(items))
    return found


def require_clean(root: Path) -> dict[str, int]:
    """`audit_leakage`, raising `HeldOutLeakError` if any count is not 0."""
    found = audit_leakage(root)
    if any(found.values()):
        raise HeldOutLeakError(json.dumps(found))
    return found


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("command", choices=("build", "audit"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--config", type=Path, help="JSON file with the fields of CorpusConfig")
    parser.add_argument("--no-lean", action="store_true", help="do not check proofs; for tests only")
    args = parser.parse_args(argv)
    if args.command == "build":
        cfg = CorpusConfig.from_mapping(json.loads(args.config.read_text()) if args.config else {})
        log = partial(print, file=sys.stderr, flush=True)
        meta = build_corpus(cfg, args.out, args.workers, not args.no_lean, log)
        print(json.dumps(meta["counts"], indent=1))
    found = audit_leakage(args.out)
    print(json.dumps(found))
    return int(any(found.values()))


if __name__ == "__main__":
    sys.exit(main())
