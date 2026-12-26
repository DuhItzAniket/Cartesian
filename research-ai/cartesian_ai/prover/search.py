"""Best-first AND/OR search and the interface of its guidance.

This file fixes the interface; `prove` and `prove_many` are not implemented yet.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from .engine import Action, Goal
from .render import ProofTree
from .terms import Rule, Theorem, Theory


@dataclass(frozen=True)
class State:
    """What a policy may see of one open goal. `rules` are the definitions and given lemmas passed to the engine."""

    goal: Goal
    actions: tuple[Action, ...]
    rules: tuple[Rule, ...]
    theorem: Theorem
    theory: Theory


class Guidance(Protocol):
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


def prove(
    t: Theorem, theory: Theory, gd: Guidance, b: Budget, seed: int, *, checker: Checker | None = None
) -> SearchResult:
    """Searches for a proof of `t`. With a checker, a closed root is rendered and sent to Lean."""
    raise NotImplementedError


def prove_many(
    items: Sequence[tuple[Theorem, Theory]],
    gd: Guidance,
    b: Budget,
    seed: int,
    width: int = 8,
    *,
    checker: Checker | None = None,
) -> list[SearchResult]:
    """`prove` for several theorems, with the scores of up to `width` searches computed in one batch."""
    raise NotImplementedError
