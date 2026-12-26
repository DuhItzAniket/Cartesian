"""Guidance without a network: uniform, breadth first, action frequencies, goal size, and a linear model.

A policy returns, for each state, one log-prior per action and an estimate `h` of the remaining cost. All policies of
this file use the standard library only, and their parameters are plain JSON.
"""

from __future__ import annotations

import math
import random
from collections.abc import Iterable, Mapping, Sequence

from .engine import Action, Goal
from .search import State
from .terms import CONSTRUCTORS, Term, Theory, size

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
        return [
            ([-math.log(max(1, len(s.actions)))] * len(s.actions), self.alpha * goal_size(s.goal)) for s in states
        ]
