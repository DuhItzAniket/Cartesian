"""Lean text of theories, proofs and single steps.

This file fixes the interface; the functions are not implemented yet. The templates are those of the specification with
the changes recorded in DEVIATIONS.md.
"""

from __future__ import annotations

from dataclasses import dataclass

from .engine import Action, Goal, Outcome
from .terms import Theorem, Theory


@dataclass(frozen=True)
class ProofTree:
    """A closed goal. Either `closer` proves it, or `action` leads to `kids`, which are closed."""

    goal: Goal
    closer: str | None
    action: Action | None
    kids: tuple[ProofTree, ...]


def theory_source(theory: Theory) -> str:
    """Namespace with the definitions, their equations, the given lemmas with proofs, and one `Stmt` per theorem."""
    raise NotImplementedError


def render_proof(t: Theorem, tree: ProofTree) -> str:
    """Complete Lean theorem whose type is the `Stmt` constant of `t`."""
    raise NotImplementedError


def render_step(g: Goal, a: Action, out: Outcome) -> str:
    """Lean theorem that states `g` with the open goals of `out` as extra hypotheses, proved by the single step `a`."""
    raise NotImplementedError
