"""Goals, actions and their effect. The engine is the same for every search policy.

This file fixes the interface; the functions are not implemented yet.

Conventions shared with `render.py`:

- `Goal.vars` holds pairs `(name, type)`.
- A position is a token index in the left side followed by the right side of the equation that is rewritten.
- An induction hypothesis binds the generalised variables first, in the order of `Action.gen`, then one premise for each
  hypothesis that mentions the induction variable or a generalised variable, in the order of `Goal.hyps`. The renderer
  reverts them explicitly, because the order that Lean chooses for `induction ... generalizing` depends on the history
  of the context.
- `norm` performs its recorded steps in order, each as an action of kind `rw`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from .terms import Rule, Term, Theorem

ACTION_KINDS = ("ind", "cas", "split", "rw", "norm", "cong")
CLOSERS = ("rfl", "hyp", "absurd")  # tried in this order

MAX_ACTIONS = 96
MAX_NORM_STEPS = 64
MAX_INDUCTIONS = 3
MAX_DEPTH = 24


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


def initial_goal(t: Theorem) -> tuple[Goal, str | None]:
    """The goal of a theorem and the closer that proves it at once, if any."""
    raise NotImplementedError


def legal_actions(g: Goal, rules: Sequence[Rule], cap: int = MAX_ACTIONS) -> list[Action]:
    """The actions of a goal in a fixed order, cut after `cap`. `apply` accepts each of them.

    `rules` holds the definitions and given lemmas; hypotheses and induction hypotheses are taken from the goal.
    """
    raise NotImplementedError


def apply(g: Goal, a: Action, rules: Sequence[Rule]) -> Outcome:
    """Executes one action and runs the closers on each new goal. One call is one unit of the search budget."""
    raise NotImplementedError


def exact_key(g: Goal) -> str:
    """Key with names, used for sharing within one search."""
    raise NotImplementedError


def alpha_key(g: Goal) -> str:
    """Key up to renaming, used for splits and audits."""
    raise NotImplementedError
