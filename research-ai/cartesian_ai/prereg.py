"""Preregistration of a training run: criteria written before training, judged once afterwards.

`register` stores the hypotheses, gates and analysis plan next to the run and refuses to change them or to
add them after a checkpoint exists. `judge` reads the per-record scores of `evaluate.py --rows-out` and
decides every gate from the stored file, not from the current code's defaults. A gate that is not met is a
negative result and is written out like any other.

Standard library only.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

ODE_TYPES = ("phys_harmonic", "phys_duffing", "phys_double_well", "phys_pendulum", "phys_pendulum_spring",
             "phys_kepler_radial", "phys_composite_potential")
MATH_TYPES = ("explicit_1d", "implicit_2d", "symbolic_diff")

# kind "rate":   share of records with `metric` true; met if the 95% Wilson lower bound (or, with
#                "use": "estimate", the estimate itself) is at least `threshold`.
# kind "paired": `method` against `versus` on the same records, exact two-sided McNemar test; met if
#                `method` is right more often and p < `alpha`.
DEFAULT_GATES: Tuple[Dict[str, Any], ...] = (
    {"id": "G1", "kind": "rate", "group": "test_unseen_constants", "records": "ode", "noise_level": 0.01,
     "method": "model_selected", "metric": "recovered", "threshold": 0.85, "use": "estimate",
     "claim": "At 1% noise at least 85% of the Hamiltonian laws are recovered (issue 14)."},
    {"id": "G2", "kind": "rate", "group": "test_unseen_constants", "records": "pde", "noise_level": 0.01,
     "method": "model_selected", "metric": "recovered", "threshold": 0.80, "use": "estimate",
     "claim": "At 1% noise at least 80% of the PDEs are recovered (issue 14)."},
    {"id": "G3", "kind": "paired", "group": "test_unseen_constants", "records": "all", "noise_level": None,
     "method": "model_selected", "versus": "nearest_neighbour", "metric": "recovered", "alpha": 0.05,
     "claim": "The network does better than copying the nearest training record."},
    {"id": "G4", "kind": "rate", "group": "test_unseen_skeleton", "records": "all", "noise_level": None,
     "method": "model_selected", "metric": "skeleton_match", "threshold": 0.05, "use": "lower_bound",
     "claim": "The network writes structures that never occurred in training."},
    {"id": "G5", "kind": "paired", "group": "test_unseen_constants", "records": "physics", "noise_level": None,
     "method": "model_recombined", "versus": "sparse_regression_ic", "metric": "recovered", "alpha": 0.05,
     "claim": "Terms proposed by the network give better laws than the same regression over the full library."},
    {"id": "G6", "kind": "paired", "group": "test_unseen_constants", "records": "physics", "noise_level": None,
     "method": "model_selected", "versus": "training_structures_ic", "metric": "recovered", "alpha": 0.05,
     "claim": "The network identifies known laws better than fitting every structure that occurs in training."},
    {"id": "G7", "kind": "paired", "group": "test_unseen_skeleton", "records": "physics", "noise_level": None,
     "method": "model_recombined", "versus": "training_terms_ic", "metric": "recovered", "alpha": 0.05,
     "claim": "On unseen structures, terms proposed by the network beat all combinations of the terms seen in training."},
)
NEGATIVE_RESULT = (
    "Every gate that is not met is a negative result and is reported with the same prominence as the others. "
    "If G4 is not met, the model is described as a classifier over known structures with constant regression. "
    "If G5 is not met, the network is described as adding nothing to sparse regression on this corpus. "
    "If G6 is not met, results on unseen constants are not cited as evidence for the network. "
    "If G7 is not met, results of model_recombined on unseen structures are credited to the regression. "
    "No gate, threshold, record selection or metric changes after training starts; further analyses are "
    "labelled exploratory."
)


def _digest(body: Dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()


def register(path: Path, plan: Dict[str, Any], checkpoints: Sequence[Path] = (),
             gates: Sequence[Dict[str, Any]] = DEFAULT_GATES) -> Dict[str, Any]:
    """Write the preregistration, or return the stored one if it says the same."""
    body = {"plan": plan, "gates": [dict(g) for g in gates], "negative_result": NEGATIVE_RESULT}
    digest = _digest(json.loads(json.dumps(body)))
    if path.exists():
        stored = load(path)
        if stored["sha256"] != digest:
            raise ValueError(f"{path} registers something else; use a new run name instead of changing it")
        return stored
    trained = [str(c) for c in checkpoints if c.exists()]
    if trained:
        raise ValueError(f"training has already started ({trained[0]}); criteria written now would not be a preregistration")
    out = {**body, "sha256": digest, "registered_at_utc": dt.datetime.now(dt.timezone.utc).isoformat()}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    return out


def load(path: Path) -> Dict[str, Any]:
    stored = json.loads(path.read_text(encoding="utf-8"))
    if _digest({k: stored[k] for k in ("plan", "gates", "negative_result")}) != stored["sha256"]:
        raise ValueError(f"{path} was edited after registration")
    return stored


def mcnemar_p(only_a: int, only_b: int) -> float:
    """Exact two-sided McNemar test: binomial with p = 1/2 on the discordant pairs."""
    n, k = only_a + only_b, min(only_a, only_b)
    if n == 0:
        return 1.0
    # Integers, so that large n neither overflows nor rounds to zero early.
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


def _record_filter(gate: Dict[str, Any]) -> Callable[[Dict[str, Any]], bool]:
    kinds: Dict[str, Callable[[str], bool]] = {
        "all": lambda st: True,
        "ode": lambda st: st in ODE_TYPES,
        "pde": lambda st: st not in ODE_TYPES and st not in MATH_TYPES,
        "physics": lambda st: st not in MATH_TYPES,
    }
    wanted, noise = kinds[gate["records"]], gate["noise_level"]
    return lambda r: (r["group"] == gate["group"] and wanted(r["sample_type"])
                      and (noise is None or r.get("noise_level") == noise))


def judge_gate(gate: Dict[str, Any], rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    from cartesian_ai.evaluate import wilson_interval

    keep = _record_filter(gate)

    def outcomes(method: str) -> Dict[str, bool]:
        return {r["id"]: bool(r[gate["metric"]]) for r in rows if r["method"] == method and keep(r)}

    a = outcomes(gate["method"])
    out: Dict[str, Any] = {"id": gate["id"], "claim": gate["claim"], "n": len(a), "met": None}
    if not a:
        out["note"] = "no records: the gate cannot be judged"
        return out
    k = sum(a.values())
    out.update(count=k, rate=round(k / len(a), 4), ci95=[round(v, 4) for v in wilson_interval(k, len(a))])
    if gate["kind"] == "rate":
        value = k / len(a) if gate["use"] == "estimate" else wilson_interval(k, len(a))[0]
        out.update(threshold=gate["threshold"], use=gate["use"], met=value >= gate["threshold"])
        return out
    b = outcomes(gate["versus"])
    common = sorted(set(a) & set(b))
    if len(common) != len(a) or len(b) != len(a):
        raise ValueError(f"{gate['id']}: {gate['method']} and {gate['versus']} were not scored on the same records")
    only_a, only_b = sum(a[i] and not b[i] for i in common), sum(b[i] and not a[i] for i in common)
    p = mcnemar_p(only_a, only_b)
    out.update(versus=gate["versus"], versus_count=sum(b.values()), only_method=only_a, only_versus=only_b,
               p_value=float(f"{p:.3g}"), met=only_a > only_b and p < gate["alpha"])
    return out


def judge(prereg_path: Path, rows_path: Path, out_path: Optional[Path] = None) -> Dict[str, Any]:
    stored = load(prereg_path)
    rows = [json.loads(line) for line in rows_path.read_text(encoding="utf-8").splitlines() if line]
    verdicts: List[Dict[str, Any]] = [judge_gate(g, rows) for g in stored["gates"]]
    report = {
        "preregistration_sha256": stored["sha256"],
        "registered_at_utc": stored["registered_at_utc"],
        "gates": verdicts,
        "met": [v["id"] for v in verdicts if v["met"]],
        "negative_results": [v["id"] for v in verdicts if v["met"] is False],
        "not_judged": [v["id"] for v in verdicts if v["met"] is None],
    }
    if out_path is not None:
        out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
