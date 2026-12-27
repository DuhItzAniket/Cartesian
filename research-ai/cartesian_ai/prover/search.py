"""Best-first AND/OR search and the interface of its guidance.

The cost of a goal is 0 if it is proved, the heuristic value `h` if it has not been scored, and otherwise the least cost
over its actions. An action costs `c0 - log prior + h` before it is executed and `c0 - log prior + sum of the costs of
its kids` afterwards. The search repeatedly follows the cheapest action from the root, enters the unproved kid of
largest cost at each executed action, and executes one action where that path ends.

A policy is asked only about goals that the search reaches. Until then nothing is known about a goal, and it counts with
the lower bound 0. A path that arrives at a goal without a score scores it and executes its first action at once, without
comparing it with the rest of the graph. Goals without a score are entered before their scored siblings, so that the cost
of a branch becomes exact early.

Costs are integers in units of 1/1000. Sums are therefore exact, and equal inputs give equal traces on every machine.

Goals are shared inside one search: a kid that is already known is linked instead of copied. A link that would close a
cycle makes its action dead, so the graph stays acyclic and costs can be updated from the bottom up. Taken alone, this
would lose proofs: if a goal needs both K and X, and X was first linked below K, then X could no longer use K. When the
root has no action left, such actions are therefore opened again with a copy of K, unless every way to X leads through K.
"""

from __future__ import annotations

import hashlib
import random
import time
from collections.abc import Callable, Generator, Sequence
from dataclasses import dataclass
from typing import Protocol

from . import engine
from .engine import MAX_ACTIONS, MAX_DEPTH, MAX_INDUCTIONS, Action, Goal, Outcome
from .render import ProofTree, proof_name, render_proof, statement_name
from .terms import Rule, Theorem, Theory
from .theories import theory_rules

INFINITE = 1 << 60


@dataclass(frozen=True)
class State:
    """What a policy may see of one open goal. `rules` are the definitions and given lemmas passed to the engine."""

    goal: Goal
    actions: tuple[Action, ...]
    rules: tuple[Rule, ...]
    theorem: Theorem
    theory: Theory


class Guidance(Protocol):
    """Two optional attributes change the search: `c0`, the cost of every action before its prior (default 0.5), and
    `random_ties`, which breaks ties between actions at random instead of by index."""

    name: str
    forward_calls: int  # network evaluations so far; stays 0 for a policy without a network

    def score(self, states: Sequence[State]) -> list[tuple[list[float], float]]:
        """For each state, one log-prior per action and the estimated remaining cost of the goal."""
        ...


class Checked(Protocol):
    ok: bool


class Checker(Protocol):
    """The part of `LeanServer` that the search uses."""

    def check(self, theory: str, name: str, stmt: str, src: str) -> Checked: ...


@dataclass
class Budget:
    calls: int = 256
    seconds: float | None = None


@dataclass(frozen=True)
class SearchResult:
    """Outcome of one search.

    `closed` says that the search closed the root. `verdict` is what Lean said about the script: "accepted", "rejected",
    or "unchecked" if the root stayed open or no checker was given. A rejected script is a mismatch between the engine
    and Lean.
    """

    theorem: str
    method: str
    closed: bool
    calls: int  # calls of `engine.apply` until the root closed or the search stopped
    seconds: float
    forward_calls: int
    trace_sha256: str
    truncated_states: int = 0  # states whose action list was cut
    tree: ProofTree | None = None
    script: str | None = None
    verdict: str = "unchecked"

    @property
    def solved(self) -> bool:
        return self.closed and self.verdict == "accepted"


def listed_actions(g: Goal, rules: Sequence[Rule], inductions: int) -> tuple[tuple[Action, ...], bool]:
    """The actions that the search considers below `inductions` inductions, and whether the list was cut."""
    actions = engine.legal_actions(g, rules, MAX_ACTIONS + 1)
    cut = len(actions) > MAX_ACTIONS
    if cut:
        actions.pop()
    if inductions >= MAX_INDUCTIONS:
        actions = [a for a in actions if a.kind != "ind"]
    return tuple(actions), cut


class Node:
    """One goal of the search graph. The cost `INFINITE` means that no action is left."""

    __slots__ = (
        "goal", "key", "closer", "inductions", "depth", "index", "parents", "actions", "base", "rank", "order", "next",
        "h", "executed", "cost", "choice", "proved", "calls",
    )  # fmt: skip

    def __init__(self, goal: Goal, key: str, closer: str | None, inductions: int, depth: int, index: int) -> None:
        self.goal = goal
        self.key = key
        self.closer = closer
        self.inductions = inductions  # number of inductions above this goal
        self.depth = depth
        self.index = index  # order of discovery
        self.parents: list[Node] = []
        self.actions: tuple[Action, ...] | None = None  # None until the goal is scored
        self.base: list[int] = []  # cost of each action without its kids
        self.rank: Sequence[int] = ()  # order among actions of equal cost
        self.order: list[int] = []  # action indices, cheapest first
        self.next = 0  # place in `order` of the first action that was not executed
        self.h = 0
        self.executed: dict[int, tuple[Node, ...] | None] = {}  # kids by action index; None marks a dead action
        self.cost = 0
        self.choice = -1  # the cheapest action, or the proving one
        self.proved = closer is not None
        self.calls = 0  # calls spent on this goal and below it


class Search:
    """The search for one theorem. `run` is a generator that yields each state it needs scored and is sent the score."""

    def __init__(
        self,
        t: Theorem,
        theory: Theory,
        b: Budget,
        seed: int,
        c0: float = 0.5,
        random_ties: bool = False,
        on_step: Callable[[Goal, Action, Outcome], None] | None = None,
    ) -> None:
        self.theorem = t
        self.theory = theory
        self.rules = theory_rules(theory, t.lemmas)
        self.budget = b
        self.c0 = round(1000 * c0)
        self.rng = random.Random(f"{seed} {t.id}") if random_ties else None
        self.on_step = on_step
        goal, closer = engine.initial_goal(t)
        self.root = Node(goal, engine.exact_key(goal), closer, 0, 0, 0)
        self.nodes = [self.root]  # without goals that a closer proved at once
        self.known = {(0, self.root.key): self.root}
        self.with_key = {self.root.key: [self.root]}
        self.blocked: list[tuple[Node, int, Outcome]] = []  # actions that are dead because of a cycle
        self.calls = 0
        self.scored = 0
        self.truncated = 0
        self.seconds = 0.0
        self.trace = hashlib.sha256()

    # Costs

    def _refresh(self, node: Node) -> bool:
        """Recomputes the cost of a scored node. Returns whether its parents are affected."""
        best = (INFINITE, 0, -1)
        if node.next < len(node.order):
            i = node.order[node.next]
            best = (node.base[i] + node.h, node.rank[i], i)
        for i, kids in node.executed.items():
            if kids is None:
                continue
            cost = node.base[i]
            proved = True
            for k in kids:
                if not k.proved:
                    proved = False
                    cost += k.cost
            if proved:
                node.proved, node.choice, node.cost = True, i, 0
                return True
            if cost < best[0] or cost == best[0] and node.rank[i] < best[1]:
                best = (cost, node.rank[i], i)
        cost = min(best[0], INFINITE)
        node.choice = best[2] if cost < INFINITE else -1
        changed = cost != node.cost
        node.cost = cost
        return changed

    def _update(self, node: Node) -> None:
        todo = [node]
        while todo:
            n = todo.pop()
            if not n.proved and self._refresh(n):
                todo.extend(n.parents)

    # Graph

    def _above(self, node: Node) -> set[int]:
        """Indices of the node and all goals from which it can be reached."""
        seen = {node.index}
        todo = [node]
        while todo:
            for p in todo.pop().parents:
                if p.index not in seen:
                    seen.add(p.index)
                    todo.append(p)
        return seen

    def _inevitable(self, node: Node, key: str) -> bool:
        """Whether every path from the root to the node contains a goal with this key."""
        seen = {node.index}
        todo = [node]
        while todo:
            n = todo.pop()
            if n.key == key:
                continue
            if n is self.root:
                return False
            for p in n.parents:
                if p.index not in seen:
                    seen.add(p.index)
                    todo.append(p)
        return True

    def _link(self, node: Node, i: int, out: Outcome, copy: bool = False) -> tuple[Node, ...] | None:
        """Nodes for the new goals of action `i`, or None if the action is dead.

        With `copy`, a goal whose link would close a cycle gets a node of its own if some path avoids it.
        """
        inductions = node.inductions + (node.actions[i].kind == "ind")
        above: set[int] | None = None
        kids: list[Node] = []
        new: list[Node] = []
        for goal, closer in zip(out.kids, out.done):
            if closer is not None:
                kids.append(Node(goal, "", closer, inductions, node.depth + 1, -1))
                continue
            if node.depth >= MAX_DEPTH:
                return None
            key = engine.exact_key(goal)
            kid = self.known.get((inductions, key))
            if key in self.with_key:
                if above is None:
                    above = self._above(node)
                if any(old.index in above for old in self.with_key[key]):
                    if not copy or self._inevitable(node, key):
                        self.blocked.append((node, i, out))
                        return None
                    kid = None
            kid = kid or next((k for k in new if k.key == key), None)
            if kid is None:
                kid = Node(goal, key, None, inductions, node.depth + 1, len(self.nodes) + len(new))
                new.append(kid)
            kids.append(kid)
        for kid in new:
            self.nodes.append(kid)
            self.known.setdefault((inductions, kid.key), kid)
            self.with_key.setdefault(kid.key, []).append(kid)
        for kid in kids:
            if kid.index >= 0:
                kid.parents.append(node)
        return tuple(kids)

    def _reopen(self) -> bool:
        """Links actions that a cycle has blocked, until the root has an action again. Returns whether it has one."""
        progress = True
        while progress and self.root.cost >= INFINITE:
            progress = False
            waiting, self.blocked = self.blocked, []
            for n, (node, i, out) in enumerate(waiting):
                if self.root.cost < INFINITE:
                    self.blocked += waiting[n:]
                    break
                kids = self._link(node, i, out, copy=True)
                if kids is not None:
                    node.executed[i] = kids
                    self._update(node)
                    progress = True
        return self.root.cost < INFINITE

    def _execute(self, node: Node) -> None:
        i = node.order[node.next]
        node.next += 1
        a = node.actions[i]
        out = engine.apply(node.goal, a, self.rules)
        self.calls += 1
        self.trace.update(f"{node.index} {i} {a.kind} {a.src} {a.rev:d} {a.place} {a.pos}\n".encode())
        if self.on_step is not None:
            self.on_step(node.goal, a, out)
        node.executed[i] = self._link(node, i, out)
        self._update(node)

    def _state(self, node: Node) -> State:
        actions, cut = listed_actions(node.goal, self.rules, node.inductions)
        self.truncated += cut
        return State(node.goal, actions, self.rules, self.theorem, self.theory)

    def _set_score(self, node: Node, state: State, priors: Sequence[float], h: float) -> None:
        if len(priors) != len(state.actions):
            raise ValueError(f"{len(priors)} priors for {len(state.actions)} actions")
        node.actions = state.actions
        node.base = [self.c0 - round(1000 * p) for p in priors]
        node.h = round(1000 * h)
        if node.h < 0 or any(b < 0 for b in node.base):
            raise ValueError("a policy returned a negative cost")
        node.rank = range(len(priors))
        if self.rng is not None:
            node.rank = list(node.rank)
            self.rng.shuffle(node.rank)
        node.order = sorted(range(len(priors)), key=lambda i: (node.base[i], node.rank[i]))
        self.scored += 1
        self._update(node)

    def run(self) -> Generator[State, tuple[Sequence[float], float], None]:
        start = time.perf_counter()
        limit = self.budget.seconds
        while not self.root.proved and self.calls < self.budget.calls:
            if self.root.cost >= INFINITE and not self._reopen():
                break
            if limit is not None and time.perf_counter() - start >= limit:
                break
            node = self.root
            path = [node]
            while True:
                if node.actions is None:
                    state = self._state(node)
                    priors, h = yield state
                    self._set_score(node, state, priors, h)
                    if node.choice < 0:
                        break  # no action is legal; the costs above have changed, so the path is chosen again
                if node.choice not in node.executed:
                    for n in path:
                        n.calls += 1
                    self._execute(node)
                    break
                kids = [k for k in node.executed[node.choice] if not k.proved]
                node = next((k for k in kids if k.actions is None), None) or max(kids, key=lambda k: k.cost)
                path.append(node)
        self.seconds = time.perf_counter() - start

    # Results

    def proof_sizes(self) -> dict[int, int]:
        """For each proved goal, by index, the calls in its shortest known proof."""
        sizes: dict[int, int] = {}
        # A kid of an acyclic graph can have a smaller index than its parent, so the order is found by visiting.
        for start in self.nodes:
            todo = [start] if start.proved else []
            while todo:
                n = todo[-1]
                if n.index in sizes:
                    todo.pop()
                    continue
                if n.closer is not None:
                    sizes[n.index] = 0
                    continue
                options = [kids for kids in n.executed.values() if kids is not None and all(k.proved for k in kids)]
                missing = [k for kids in options for k in kids if k.closer is None and k.index not in sizes]
                if missing:
                    todo.extend(missing)
                else:
                    sizes[n.index] = min(
                        1 + sum(sizes[k.index] if k.closer is None else 0 for k in ks) for ks in options
                    )
        return sizes

    def shortest_actions(self, node: Node, sizes: dict[int, int]) -> list[int]:
        """The executed actions that start a shortest known proof of a proved goal."""
        return [
            i
            for i, kids in node.executed.items()
            if kids is not None
            and all(k.proved for k in kids)
            and 1 + sum(sizes[k.index] if k.closer is None else 0 for k in kids) == sizes[node.index]
        ]

    def tree(self) -> ProofTree:
        """A shortest known proof."""
        sizes = self.proof_sizes()

        def build(node: Node) -> ProofTree:
            if node.closer is not None:
                return ProofTree(node.goal, node.closer, None, ())
            i = min(self.shortest_actions(node, sizes))
            return ProofTree(node.goal, None, node.actions[i], tuple(build(k) for k in node.executed[i]))

        return build(self.root)

    def result(self, method: str, forward_calls: int, checker: Checker | None = None) -> SearchResult:
        tree = script = None
        verdict = "unchecked"
        if self.root.proved:
            tree = self.tree()
            script = render_proof(self.theorem, tree, self.theory)
            if checker is not None:
                t = self.theorem
                ok = checker.check(t.theory, proof_name(t), statement_name(t), script).ok
                verdict = "accepted" if ok else "rejected"
        return SearchResult(
            theorem=self.theorem.id,
            method=method,
            closed=self.root.proved,
            calls=self.calls,
            seconds=self.seconds,
            forward_calls=forward_calls,
            trace_sha256=self.trace.hexdigest(),
            truncated_states=self.truncated,
            tree=tree,
            script=script,
            verdict=verdict,
        )


OnStep = Callable[[Theorem, Goal, Action, Outcome], None]


def search_many(
    items: Sequence[tuple[Theorem, Theory]],
    gd: Guidance,
    b: Budget,
    seed: int,
    width: int = 8,
    on_step: OnStep | None = None,
) -> list[tuple[Search, int]]:
    """Runs up to `width` searches side by side. Returns each search with its number of network evaluations.

    The searches do not influence each other as long as the policy scores each state independently of its batch.
    """
    if width < 1:
        raise ValueError("width must be positive")
    done: list[tuple[Search, int] | None] = [None] * len(items)
    waiting = iter(range(len(items)))
    active: list[tuple[int, Search, Generator, State]] = []
    counts: dict[int, int] = {}

    def advance(n: int, search: Search, gen: Generator, answer: tuple | None) -> None:
        try:
            active.append((n, search, gen, next(gen) if answer is None else gen.send(answer)))
        except StopIteration:
            done[n] = (search, counts.pop(n))

    exhausted = False
    while True:
        while not exhausted and len(active) < width:
            n = next(waiting, None)
            if n is None:
                exhausted = True
                break
            t, theory = items[n]
            hook = None if on_step is None else lambda g, a, out, t=t: on_step(t, g, a, out)
            search = Search(t, theory, b, seed, getattr(gd, "c0", 0.5), getattr(gd, "random_ties", False), hook)
            counts[n] = 0
            advance(n, search, search.run(), None)
        if not active:
            return done  # type: ignore[return-value]
        batch, active = active, []
        before = gd.forward_calls
        scores = gd.score([state for *_, state in batch])
        used = gd.forward_calls != before
        for (n, search, gen, _), answer in zip(batch, scores, strict=True):
            counts[n] += used
            advance(n, search, gen, answer)


def prove(
    t: Theorem,
    theory: Theory,
    gd: Guidance,
    b: Budget,
    seed: int,
    *,
    checker: Checker | None = None,
    on_step: OnStep | None = None,
) -> SearchResult:
    """Searches for a proof of `t`. With a checker, a closed root is rendered and sent to Lean.

    `on_step` is called after each executed step, for the step audit.
    """
    return prove_many([(t, theory)], gd, b, seed, 1, checker=checker, on_step=on_step)[0]


def prove_many(
    items: Sequence[tuple[Theorem, Theory]],
    gd: Guidance,
    b: Budget,
    seed: int,
    width: int = 8,
    *,
    checker: Checker | None = None,
    on_step: OnStep | None = None,
) -> list[SearchResult]:
    """`prove` for several theorems, with the scores of up to `width` searches computed in one batch.

    `forward_calls` of a result counts the evaluated states of its search. `seconds` includes the time spent on
    the other searches of the batch, so a comparison by time needs `width=1`.
    """
    return [s.result(gd.name, n, checker) for s, n in search_many(items, gd, b, seed, width, on_step)]
