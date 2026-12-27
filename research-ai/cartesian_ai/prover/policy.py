"""Guidance of the search: uniform, breadth first, action frequencies, goal size, a linear model, and the network.

A policy returns, for each state, one log-prior per action and an estimate `h` of the remaining cost. Only `Neural`
needs PyTorch, which it imports when it is created. The parameters of the other policies are plain JSON.
"""

from __future__ import annotations

import math
import random
from collections.abc import Iterable, Mapping, Sequence
from functools import lru_cache
from typing import TYPE_CHECKING

from .engine import ACTION_KINDS, Action, Goal
from .search import State
from .terms import CONSTRUCTORS, Rule, Term, Theory, size

if TYPE_CHECKING:
    from .net import InductionNet

Score = tuple[list[float], float]

# Upper ends of the value bins over the size of the shortest known proof, and the representative of each bin. The last
# bin means "not solved within the budget".
BIN_ENDS = (1, 2, 4, 8, 16)
BIN_VALUES = (1.0, 2.0, 3.5, 6.5, 12.5, 24.0, 40.0)
UNSOLVED_BIN = len(BIN_VALUES) - 1


def value_bin(proof_size: int | None) -> int:
    """Bin of a proof size; None stands for a goal that was not solved."""
    if proof_size is None:
        return UNSOLVED_BIN
    return next((i for i, end in enumerate(BIN_ENDS) if proof_size <= end), len(BIN_ENDS))


def expected_size(weights: Sequence[float]) -> float:
    """Expected proof size of a distribution over the value bins."""
    return sum(w * v for w, v in zip(weights, BIN_VALUES, strict=True))


def goal_size(g: Goal) -> int:
    """Tokens of the target and the hypotheses. Induction hypotheses are not counted: they are a resource, not work."""
    return size(g.lhs) + size(g.rhs) + sum(size(h.lhs) + size(h.rhs) for h in g.hyps)


class Uniform:
    """Equal priors; ties between actions are broken at random from the seed of the search."""

    name = "uniform"
    random_ties = True

    def __init__(self) -> None:
        self.forward_calls = 0

    def score(self, states: Sequence[State]) -> list[Score]:
        return [([-math.log(max(1, len(s.actions)))] * len(s.actions), 0.0) for s in states]


class BreadthFirst:
    """Every action costs 1 and nothing is estimated, so goals are expanded in the order of their proof cost."""

    name = "bfs"
    c0 = 1.0

    def __init__(self) -> None:
        self.forward_calls = 0

    def score(self, states: Sequence[State]) -> list[Score]:
        return [([0.0] * len(s.actions), 0.0) for s in states]


# Action classes


def recursive_places(t: Term, rec_arg: Mapping[str, int]) -> set[str]:
    """Variables that stand at the recursive argument of a function in `t`."""
    found: set[str] = set()
    stack = [t]
    while stack:
        s = stack.pop()
        if s[0] in rec_arg:
            a = s[1 + rec_arg[s[0]]]
            if a[0][0] == "v":
                found.add(a[0])
        stack.extend(s[1:])
    return found


def rec_args(theory: Theory) -> dict[str, int]:
    return {fd.name: fd.rec_arg for fd in theory.funs}


_SOURCE = {"f": "def", "s": "def", "l": "lem", "h": "hyp", "i": "ih"}


def source_kind(a: Action) -> str:
    """Kind of the rule of a rewrite, read off its name; empty for other actions."""
    return _SOURCE[a.src[0]] if a.kind == "rw" else ""


def action_class(a: Action, recursive: set[str]) -> str:
    """Kind, direction, source kind, place, generalisation, and whether the variable is at a recursive argument."""
    if a.kind == "rw":
        return f"rw {source_kind(a)} {'rtl' if a.rev else 'ltr'} {'goal' if a.place == 'g' else 'hyp'}"
    if a.kind in ("ind", "cas"):
        return f"{a.kind}{' gen' if a.gen else ''}{' rec' if a.src in recursive else ''}"
    return a.kind


class Frequency:
    """Prior proportional to the share of listed actions of the same class that started a shortest proof in training."""

    def __init__(self, counts: Mapping[str, Sequence[int]], alpha: float = 0.0) -> None:
        self.name = "freq_size" if alpha else "freq"
        self.alpha = alpha
        self.forward_calls = 0
        self.counts = {k: (int(good), int(listed)) for k, (good, listed) in counts.items()}

    def log_priors(self, state: State) -> list[float]:
        g = state.goal
        places = rec_args(state.theory)
        recursive = recursive_places(g.lhs, places) | recursive_places(g.rhs, places)
        weights = []
        for a in state.actions:
            good, listed = self.counts.get(action_class(a, recursive), (0, 0))
            weights.append((good + 1) / (listed + 2))
        total = math.log(sum(weights)) if weights else 0.0
        # Rounding can lift the only action of a goal above probability 1.
        return [min(0.0, math.log(w) - total) for w in weights]

    def score(self, states: Sequence[State]) -> list[Score]:
        return [(self.log_priors(s), self.alpha * goal_size(s.goal) if self.alpha else 0.0) for s in states]


def fit_frequency(samples: Iterable[tuple[State, Sequence[int]]]) -> dict[str, list[int]]:
    """Counts `[good, listed]` per action class from states with the indices of their good actions."""
    counts: dict[str, list[int]] = {}
    for state, good in samples:
        places = rec_args(state.theory)
        recursive = recursive_places(state.goal.lhs, places) | recursive_places(state.goal.rhs, places)
        chosen = set(good)
        for i, a in enumerate(state.actions):
            entry = counts.setdefault(action_class(a, recursive), [0, 0])
            entry[0] += i in chosen
            entry[1] += 1
    return counts


class GoalSize:
    """Equal priors and an estimate proportional to the size of the goal."""

    name = "size"

    def __init__(self, alpha: float = 0.2) -> None:
        self.alpha = alpha
        self.forward_calls = 0

    def score(self, states: Sequence[State]) -> list[Score]:
        return [([-math.log(max(1, len(s.actions)))] * len(s.actions), self.alpha * goal_size(s.goal)) for s in states]


# Linear model

_KINDS = {kind: i for i, kind in enumerate(ACTION_KINDS)}
_SOURCES = {name: i for i, name in enumerate(("def", "lem", "hyp", "ih"))}
_TYPES = {ty: i for i, ty in enumerate("NBLT")}
_CROSSED = ("ih exists", "goal size", "constructors", "equal heads")

ACTION_FEATURES = (
    "log frequency",
    *(f"kind {k}" for k in ACTION_KINDS),
    *(f"source {k}" for k in _SOURCES),
    "right to left",
    "in a hypothesis",
    "generalises",
    "recursive on the left",
    "recursive on the right",
    "occurrences",
    *(f"type {ty}" for ty in _TYPES),
    "depth of the position",
    "whole side",
    "size change",
    # A property of the goal is the same for all its actions and would cancel in the softmax, so it enters the policy
    # once for each kind of action.
    *(f"{name} and {kind}" for name in _CROSSED for kind in ACTION_KINDS),
)
_F = {name: i for i, name in enumerate(ACTION_FEATURES)}
GOAL_FEATURES = ("bias", *_CROSSED, "hypotheses", "variables", "functions")

Sparse = list[tuple[int, float]]


def _count(t: Term, name: str) -> int:
    return (t[0] == name) + sum(_count(a, name) for a in t[1:])


def _heads(t: Term) -> tuple[int, int]:
    """Numbers of constructors and of functions."""
    constructors, functions = t[0] in CONSTRUCTORS, t[0][0] == "f"
    for a in t[1:]:
        c, f = _heads(a)
        constructors += c
        functions += f
    return int(constructors), int(functions)


def _depth(lhs: Term, rhs: Term, pos: int) -> int:
    """Number of function and constructor symbols above a position."""
    width = size(lhs)
    t = lhs if pos < width else rhs
    pos -= 0 if pos < width else width
    depth = 0
    while pos:
        pos -= 1
        depth += 1
        for a in t[1:]:
            width = size(a)
            if pos < width:
                t = a
                break
            pos -= width
    return depth


@lru_cache(maxsize=65536)
def _growth(rule: Rule, rev: bool) -> tuple[int, tuple[int, ...]]:
    """Change of size of a rewrite: a constant, and the change of the number of occurrences of each bound variable."""
    old, new = (rule.rhs, rule.lhs) if rev else (rule.lhs, rule.rhs)
    names = [b[1] for b in rule.binders if b[0] == "var"]
    changes = tuple(_count(new, n) - _count(old, n) for n in names)
    return size(new) - size(old) - sum(changes), changes


def goal_features(state: State) -> list[float]:
    g = state.goal
    (c1, f1), (c2, f2) = _heads(g.lhs), _heads(g.rhs)
    return [
        1.0,
        float(bool(g.ihs)),
        min(goal_size(g), 64) / 32,
        min(c1 + c2, 32) / 16,
        float(g.lhs[0] == g.rhs[0]),
        float(len(g.hyps)),
        len(g.vars) / 4,
        (f1 + f2) / 4,
    ]


def action_features(state: State, log_frequency: Sequence[float], goal: Sequence[float]) -> list[Sparse]:
    """Sparse feature vectors, one per action, as pairs of index and value."""
    g = state.goal
    places = rec_args(state.theory)
    left, right = recursive_places(g.lhs, places), recursive_places(g.rhs, places)
    types = dict(g.vars)
    rules = {r.name: r for r in (*state.rules, *g.ihs, *g.hyps)}
    hyps = {h.name: h for h in g.hyps}
    counts: dict[str, float] = {}
    depths: dict[tuple[str, int], int] = {}
    crossed = [(_F[f"{name} and {ACTION_KINDS[0]}"], goal[1 + i]) for i, name in enumerate(_CROSSED) if goal[1 + i]]
    rows = []
    for a, log_f in zip(state.actions, log_frequency, strict=True):
        kind = _KINDS[a.kind]
        row: Sparse = [(0, log_f), (1 + kind, 1.0)]
        row += [(first + kind, value) for first, value in crossed]
        if a.kind == "rw":
            row.append((_F["source def"] + _SOURCES[source_kind(a)], 1.0))
            if a.rev:
                row.append((_F["right to left"], 1.0))
            if a.place != "g":
                row.append((_F["in a hypothesis"], 1.0))
            constant, changes = _growth(rules[a.src], a.rev)
            change = constant + sum(n * size(t) for n, t in zip(changes, a.args, strict=True) if n)
            if change:
                row.append((_F["size change"], max(-2.0, min(2.0, change / 8))))
        elif a.kind in ("ind", "cas"):
            if a.gen:
                row.append((_F["generalises"], 1.0))
            if a.src in left:
                row.append((_F["recursive on the left"], 1.0))
            if a.src in right:
                row.append((_F["recursive on the right"], 1.0))
            if a.src not in counts:
                counts[a.src] = min(_count(g.lhs, a.src) + _count(g.rhs, a.src), 8) / 4
            row.append((_F["occurrences"], counts[a.src]))
            row.append((_F["type N"] + _TYPES[types[a.src]], 1.0))
        if a.kind in ("rw", "split"):
            spot = (a.place, a.pos)
            if spot not in depths:
                e = g if a.place == "g" else hyps[a.place]
                depths[spot] = _depth(e.lhs, e.rhs, a.pos)
            if depths[spot]:
                row.append((_F["depth of the position"], min(depths[spot], 8) / 4))
            else:
                row.append((_F["whole side"], 1.0))
        rows.append(row)
    return rows


def _log_softmax(logits: Sequence[float]) -> list[float]:
    top = max(logits)
    total = top + math.log(sum(math.exp(x - top) for x in logits))
    return [x - total for x in logits]


class Linear:
    """Softmax over linear scores of the actions, and a linear classifier of the goal into the value bins."""

    name = "linear"

    def __init__(self, params: Mapping[str, object], lam: float = 0.1) -> None:
        """`params` is the result of `fit_linear`. `lam` scales the expected proof size to the estimate `h`."""
        if tuple(params["action_features"]) != ACTION_FEATURES or tuple(params["goal_features"]) != GOAL_FEATURES:
            raise ValueError("the linear model was fitted with other features")
        self.frequency = Frequency(params["counts"])
        self.weights = [float(w) for w in params["weights"]]
        self.value = [[float(w) for w in row] for row in params["value"]]
        self.lam = lam
        self.forward_calls = 0

    def score(self, states: Sequence[State]) -> list[Score]:
        out = []
        for s in states:
            goal = goal_features(s)
            rows = action_features(s, self.frequency.log_priors(s), goal)
            logits = [sum(self.weights[i] * x for i, x in row) for row in rows]
            priors = [min(0.0, p) for p in _log_softmax(logits)] if logits else []
            h = 0.0
            if self.lam:
                bins = _log_softmax([sum(w * x for w, x in zip(row, goal, strict=True)) for row in self.value])
                h = self.lam * expected_size([math.exp(p) for p in bins])
            out.append((priors, h))
        return out


class _AdaGrad:
    def __init__(self, weights: list[float], rate: float) -> None:
        self.weights = weights
        self.rate = rate
        self.squares = [1e-6] * len(weights)

    def step(self, gradient: Mapping[int, float]) -> None:
        for i, d in gradient.items():
            self.squares[i] += d * d
            self.weights[i] -= self.rate * d / math.sqrt(self.squares[i])


def fit_linear(
    samples: Sequence[tuple[State, Sequence[int], int | None]],
    counts: Mapping[str, Sequence[int]],
    epochs: int = 4,
    rate: float = 0.1,
    seed: int = 0,
) -> dict[str, object]:
    """Fits the linear model to states with the indices of their good actions and the size of their shortest proof.

    The policy loss is that of the network: minus the log of the probability of all good actions together. A state
    without a good action trains only the value. The result holds the mean losses of each epoch.
    """
    frequency = Frequency(counts)
    rows = []
    for state, good, proof_size in samples:
        goal = goal_features(state)
        actions = action_features(state, frequency.log_priors(state), goal) if good else []
        rows.append((actions, tuple(good), goal, value_bin(proof_size)))
    # Starting from the frequencies means that the other features only have to learn corrections.
    policy = _AdaGrad([1.0, *[0.0] * (len(ACTION_FEATURES) - 1)], rate)
    value = [_AdaGrad([0.0] * len(GOAL_FEATURES), rate) for _ in BIN_VALUES]
    rng = random.Random(seed)
    losses = []
    for _ in range(epochs):
        rng.shuffle(rows)
        policy_loss = value_loss = 0.0
        with_policy = 0
        for actions, good, goal, target in rows:
            if good:
                logp = _log_softmax([sum(policy.weights[i] * x for i, x in row) for row in actions])
                top = max(logp[i] for i in good)
                hit = top + math.log(sum(math.exp(logp[i] - top) for i in good))
                policy_loss -= hit
                with_policy += 1
                pull = [math.exp(p) for p in logp]
                for i in good:
                    pull[i] -= math.exp(logp[i] - hit)
                gradient: dict[int, float] = {}
                for d, row in zip(pull, actions, strict=True):
                    for i, x in row:
                        gradient[i] = gradient.get(i, 0.0) + d * x
                policy.step(gradient)
            bins = _log_softmax([sum(w * x for w, x in zip(v.weights, goal, strict=True)) for v in value])
            value_loss -= bins[target]
            for k, v in enumerate(value):
                d = math.exp(bins[k]) - (k == target)
                v.step({i: d * x for i, x in enumerate(goal) if x})
        losses.append([policy_loss / max(1, with_policy), value_loss / max(1, len(rows))])
    return {
        "action_features": list(ACTION_FEATURES),
        "goal_features": list(GOAL_FEATURES),
        "counts": {k: list(v) for k, v in counts.items()},
        "weights": policy.weights,
        "value": [v.weights for v in value],
        "losses": losses,
        "states": len(rows),
    }


class Neural:
    """The network. Definitions are encoded once per theorem, and their random numbers depend on the theorem alone.

    `lam` scales the expected proof size to the estimate `h`; with 0 only the policy is used. `goal_blind` hides the
    goal and its hypotheses from the network, which still sees the definitions and the kind and place of each action.
    """

    kept_theorems = 64

    def __init__(
        self, net: InductionNet, lam: float = 0.1, *, name: str = "neural", goal_blind: bool = False, seed: int = 0
    ) -> None:
        import torch

        from . import encode
        from . import net as network

        self._torch, self._encode, self._network = torch, encode, network
        self.net = net.eval()
        self.device = next(net.parameters()).device
        self.lam = lam
        self.name = name
        self.goal_blind = goal_blind
        self.seed = seed
        self.forward_calls = 0
        self._known: dict[tuple, tuple] = {}

    def _definitions(self, states: Sequence[State]) -> list[tuple]:
        """For each state: its theory, definition block, table of random numbers, and encoded definitions."""
        ids = [(s.theory.id, s.theorem) for s in states]
        new = {}
        for key, s in zip(ids, states, strict=True):
            hit = self._known.get(key)
            if hit is None or hit[0] is not s.theory:
                new[key] = s
        if new:
            cfg = self.net.cfg
            blocks = [self._encode.encode_definitions(s.theorem, s.theory, cfg.max_def, s.goal) for s in new.values()]
            tables = [self._encode.relabel_table(f"{self.seed} {self.name} {s.theorem.id}") for s in new.values()]
            rows = [self._encode.relabel(b.rows, table) for b, table in zip(blocks, tables, strict=True)]
            for part, (key, s), block, table in zip(self._encoded(rows), new.items(), blocks, tables, strict=True):
                self._known[key] = (s.theory, block, table, part)
        found = [self._known[key] for key in ids]
        while len(self._known) > max(self.kept_theorems, len(states)):
            del self._known[next(iter(self._known))]
        return found

    def _encoded(self, rows: Sequence[Sequence[tuple]]) -> list:
        defs, mask = self._network.pad_rows(rows)
        return self.net.encode_defs(defs.to(self.device), mask.to(self.device)).split()

    def score(self, states: Sequence[State]) -> list[Score]:
        torch, encode, network = self._torch, self._encode, self._network
        with torch.inference_mode():
            known = self._definitions(states)
            goals, actions = [], []
            for s, (_, block, table, _) in zip(states, known, strict=True):
                rows, listed, _ = encode.encode_goal(s, block, self.net.cfg.max_goal, self.goal_blind)
                goals.append(encode.relabel(rows, table))
                actions.append(listed)
            batch = network.collate(goals, actions).to(self.device)
            scores, bins = self.net(batch, network.DefCache.join([part for *_, part in known]))
            self.forward_calls += len(states)
            priors = torch.log_softmax(network.by_state(scores.double(), batch), -1).tolist()
            sizes = torch.softmax(bins.double(), -1).tolist()
        return [
            ([min(0.0, p) for p in row[: len(s.actions)]], self.lam * expected_size(weights) if self.lam else 0.0)
            for s, row, weights in zip(states, priors, sizes, strict=True)
        ]
