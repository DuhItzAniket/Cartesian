"""Intervals, gates and the claim of the prover benchmark. Standard library only.

A rate gets a Wilson interval, computed with the number of independent theorems that would vary as much. A difference between two methods is paired by theorem, and its interval comes from a
bootstrap that resamples whole theories, because theorems about the same functions are not independent.

`gates` and `claim` read nothing but the report, so a published report can be judged again without running anything.
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping, Sequence
from typing import Any

from ..evaluate import wilson_interval

RESAMPLES = 10_000
PRIMARY_TIER = "C_defs"
PRIMARY_LEVEL = 0.975  # two primary budgets share an error rate of 5%
LEVEL = 0.95

# Methods that G3 requires the network to beat, each on its own.
G3_BASELINES = ("uniform", "bfs", "freq", "size", "freq_size")

# Condition of each gate and what follows if it fails. `prereg.json` holds a copy.
GATES = {
    "G0": (
        "every counted proof passes the final check; no item of F_false is solved; no step of the audit is rejected; "
        "mismatches between the engine and Lean are at most 1% of the closed searches",
        "the result is void",
    ),
    "G1": ("every count of the leakage audit is 0", "the result is void"),
    "G2": (
        "on validation at 256 calls uniform solves 5% to 60% and freq_size at most 80%",
        "the term sizes are adjusted before the freeze",
    ),
    "G3a": (
        "on C_defs at 64 calls the lower bound of neural - b is above 0 for each of uniform, bfs, freq, size, freq_size",
        "no claim about fewer steps",
    ),
    "G3b": (
        "on C_defs at 256 calls the lower bound of neural - b is above 0 for each of uniform, bfs, freq, size, freq_size",
        "no claim about more theorems",
    ),
    "G4": (
        "on C_defs at 256 calls the lower bound of neural - neural_goal_blind is above 0",
        "no claim that goal conditioning helps",
    ),
    "G5": ("on C_defs at 256 calls the lower bound of neural - linear is above 0", "a linear model is as good"),
    "G6": (
        "on the timed subset of C_defs at 4 s the lower bound of neural - freq_size is above 0",
        "helps per step, not per second",
    ),
}
STEPS_AUDITED = 500
MAX_MISMATCH = 0.01


# Statistics


def design_effect(values: Sequence[float], clusters: Sequence[str]) -> float:
    """How much larger the variance of the mean is than for independent values. At least 1.

    Theorems of one theory are often solved together, so 240 of them say less than 240 independent ones.
    """
    n, p = len(values), sum(values) / len(values)
    groups: dict[str, list[float]] = {}
    for v, c in zip(values, clusters, strict=True):
        groups.setdefault(c, []).append(v - p)
    if not 0 < p < 1 or len(groups) < 2:
        return 1.0
    variance = len(groups) / (len(groups) - 1) * sum(sum(g) ** 2 for g in groups.values()) / n**2
    return max(1.0, variance / (p * (1 - p) / n))


def rate(values: Sequence[float], clusters: Sequence[str]) -> dict[str, float]:
    """Mean of the values with its 95% interval. A value is the share of seeds that solve one theorem."""
    n, solved = len(values), sum(values)
    effect = design_effect(values, clusters)
    low, high = wilson_interval(solved / effect, n / effect)
    return {"solved": solved, "n": n, "rate": solved / n, "low": low, "high": high, "design_effect": effect}


def paired_difference(
    a: Sequence[float],
    b: Sequence[float],
    clusters: Sequence[str],
    level: float = LEVEL,
    resamples: int | None = None,
    seed: int = 0,
) -> dict[str, float]:
    """Mean of `a - b` over the theorems with a percentile interval from resampled clusters (theories)."""
    sums: dict[str, list[float]] = {}
    for x, y, c in zip(a, b, clusters, strict=True):
        entry = sums.setdefault(c, [0.0, 0])
        entry[0] += x - y
        entry[1] += 1
    if not sums:
        raise ValueError("no theorem to compare")
    groups = [(total, n) for total, n in sums.values()]
    totals = [g[0] for g in groups]
    counts = [g[1] for g in groups]
    resamples = RESAMPLES if resamples is None else resamples
    rng = random.Random(seed)
    indices = range(len(groups))
    means = []
    for _ in range(resamples):
        drawn = rng.choices(indices, k=len(groups))
        means.append(sum([totals[i] for i in drawn]) / sum([counts[i] for i in drawn]))
    means.sort()
    tail = (1 - level) / 2
    return {
        "difference": sum(totals) / sum(counts),
        "low": means[math.floor(tail * (resamples - 1))],
        "high": means[math.ceil((1 - tail) * (resamples - 1))],
        "level": level,
        "theorems": sum(counts),
        "theories": len(groups),
    }


def mcnemar(a: Sequence[bool], b: Sequence[bool]) -> dict[str, float]:
    """Exact two-sided test on the theorems that only one of the two methods solves."""
    only_a = sum(1 for x, y in zip(a, b, strict=True) if x and not y)
    only_b = sum(1 for x, y in zip(a, b, strict=True) if y and not x)
    n = only_a + only_b
    tail = sum(math.comb(n, k) for k in range(min(only_a, only_b) + 1))
    # Integers keep the quotient exact until the end; 2^n exceeds a float for large n.
    p = 1.0 if n == 0 else min(1.0, 2 * tail / 2**n)
    return {"only_first": only_a, "only_second": only_b, "p": p}


# Gates


def _lower_bounds(
    report: Mapping[str, Any], budget: str, baselines: Sequence[str], level: float
) -> dict[str, float | None]:
    """Lower bound of `neural - b` on the primary tier for each baseline.

    None where it was not measured, or not for the same theorems as the rate of the network, or with another level.
    """
    table = report.get("comparisons", {}).get(PRIMARY_TIER, {}).get(budget, {})
    n = report.get("rates", {}).get(PRIMARY_TIER, {}).get(budget, {}).get("neural", {}).get("n")
    whole = {b: e for b, e in table.items() if e["theorems"] == n and e["level"] == level}
    return {b: whole[b]["low"] if b in whole else None for b in baselines}


def gates(report: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Result of each gate. A gate whose numbers are missing has not passed."""
    s = report.get("soundness", {})
    leaks = report.get("leakage", {})
    head = report.get("headroom", {})
    measured: dict[str, Any] = {"G0": s, "G1": leaks, "G2": head}
    passed: dict[str, bool] = {}
    passed["G0"] = bool(s) and (
        s["accepted"] == s["counted"]
        and s["false_items"] > 0
        and s["false_solved"] == 0
        and s["steps_rejected"] == 0
        and s["steps_accepted"] >= min(STEPS_AUDITED, s["steps_executed"])
        and s["mismatches"] <= MAX_MISMATCH * s["closed"]
    )
    passed["G1"] = bool(leaks) and not any(leaks.values())
    passed["G2"] = bool(head) and 0.05 <= head["uniform"] <= 0.60 and head["freq_size"] <= 0.80
    for gate, budget, baselines, level in (
        ("G3a", "64", G3_BASELINES, PRIMARY_LEVEL),
        ("G3b", "256", G3_BASELINES, PRIMARY_LEVEL),
        ("G4", "256", ("neural_goal_blind",), LEVEL),
        ("G5", "256", ("linear",), LEVEL),
        ("G6", "4s", ("freq_size",), LEVEL),
    ):
        bounds = _lower_bounds(report, budget, baselines, level)
        measured[gate] = {"lower_bounds": bounds}
        passed[gate] = all(low is not None and low > 0 for low in bounds.values())
    return {
        gate: {
            "passed": passed[gate],
            "condition": GATES[gate][0],
            "if_failed": GATES[gate][1],
            "measured": measured[gate],
        }
        for gate in GATES
    }


def _percent(report: Mapping[str, Any], budget: str, method: str) -> str:
    entry = report["rates"][PRIMARY_TIER][budget].get(method)
    return "not measured" if entry is None else f"{100 * entry['rate']:.1f}%"


def claim(gate_results: Mapping[str, Mapping[str, Any]], report: Mapping[str, Any]) -> str:
    """The sentences that may be said about the result. Every failure stands in the first one, or alone."""
    if report["profile"] == "ci":
        return "none (ci profile)"
    if report["missing"]:
        return f"none (incomplete run: {'; '.join(report['missing'])})"
    ok = {gate: bool(r["passed"]) for gate, r in gate_results.items()}
    void = [gate for gate in ("G0", "G1", "G2") if not ok[gate]]
    if void:
        return f"The result is void: {' and '.join(f'gate {g} failed ({GATES[g][0]})' for g in void)}."

    rates = report["rates"][PRIMARY_TIER]
    n = rates["256"]["neural"]["n"]
    fewer = "needs fewer proof steps than the five simple search policies"
    more = "proves more theorems within 256 steps"
    failures = []
    if not ok["G4"]:
        failures.append("conditioning on the goal was not shown to help")
    if not ok["G5"]:
        failures.append("a linear model is as good")
    out = []
    if ok["G3a"] or ok["G3b"]:
        if ok["G3a"] and ok["G3b"]:
            gain = f"{fewer} and {more}"
        elif ok["G3a"]:
            gain = fewer
            failures.insert(0, f"it was not shown that it {more}")
        else:
            gain = f"{more} than the five simple search policies"
            failures.insert(0, "it was not shown that it needs fewer proof steps")
        if not ok["G6"]:
            failures.append("the network helps per step, not per second")
        text = f"On {n} theorems about recursive functions that do not occur in training, InductionNet {gain}"
        out.append(text + (f", but {_join(failures)}." if failures else "."))
    else:
        out.append("The network did not beat the five simple search policies.")
        if not ok["G6"]:
            failures.append("no gain at equal time was shown")
        if failures:
            out.append(f"{_join(failures)[0].upper()}{_join(failures)[1:]}.")

    auto = rates["4s"].get("ind_grind")
    if auto is not None and auto["rate"] > rates["256"]["neural"]["rate"]:
        out.append(
            f"Lean automation solves more: `ind_grind` {100 * auto['rate']:.1f}% in 4 s, "
            f"the network {_percent(report, '256', 'neural')} in 256 steps."
        )
    shown = ("neural", "linear", "freq_size", "uniform")
    out.append(
        f"Solved of these {n} theorems within 64 and 256 steps: "
        + ", ".join(f"{m} {_percent(report, '64', m)} and {_percent(report, '256', m)}" for m in shown)
        + "."
    )
    seeds = report["training_seeds"]
    out.append(
        "The network was trained once, so the intervals do not cover the randomness of training."
        if seeds == 1
        else f"The network was trained {seeds} times and its rates are means over these runs."
    )
    return " ".join(out)


def _join(parts: Sequence[str]) -> str:
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"
