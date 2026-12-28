#!/usr/bin/env python3
"""Collect the validation counts of the hybrid method.  Standard library only.

    python3 scripts/hybrid_validation.py --folder DIR --selection RUN/selection.json --commit COMMIT --out benchmarks/results/hybrid_validation.json

DIR holds the reports of research-ai/cartesian_ai: tuning.json (hybrid_eval.py tune), known.json and withheld.json (hybrid_eval.py score,
without and with --withheld), closed.json (hybrid_eval.py closed) and native.json (hybrid_native.py). selection.json of the registered run
holds the counts of the network and of the registered list on the same records; its checksum has to be the published one.

These are validation records, not a test. The rules were chosen on development records, but an earlier study had tried similar rules
on the validation trajectories, and the gates were set with its counts in view.

  gates.GATE                 count, n, at_least, met
  results.{known,own_structure_withheld}.KIND_OR_TYPE    n, structure, recovered (common refit), recovered_own (constants of the method),
                             law_agrees_own (R^2 >= 0.999 whatever the structure), close_over_1 (records whose best laws are not separated)
  earlier_methods.METHOD.KIND    stored counts on the same records: network (model_selected), training_structures_ic, PySINDy,
                             Operon, closed lists. The rules of the first four had been chosen on these records
  development.KIND           rule and counts on the development records on which it was chosen
  native                     comparison of the C++ engine with the reference in Python
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
INPUTS = ("tuning.json", "known.json", "withheld.json", "closed.json", "native.json")


def without_times(value: Any) -> Any:
    """The comparison was run beside other work, so its times are not published."""
    if isinstance(value, dict):
        return {k: without_times(v) for k, v in value.items() if "seconds" not in k}
    return [without_times(v) for v in value] if isinstance(value, list) else value


KIND = {"explicit_1d": "function", "symbolic_diff": "derivative", "implicit_2d": "curve"}
TRAJECTORIES = ("phys_composite_potential", "phys_double_well", "phys_duffing", "phys_harmonic", "phys_pendulum")


def by_kind(results: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for sample_type, cell in results["by_sample_type"].items():
        kind = KIND.get(sample_type) or ("trajectory" if sample_type in TRAJECTORIES else "field")
        c = out.setdefault(kind, {"recovered": 0, "n": 0})
        c["recovered"] += cell["recovered"]["count"]
        c["n"] += cell["recovered"]["n"]
    return out


def build(folder: Path, selection: Path, commit: str) -> Dict[str, Any]:
    data = {name: json.loads((folder / name).read_text(encoding="utf-8")) for name in INPUTS}
    rule = json.loads((ROOT / "benchmarks" / "hybrid" / "selection_rule.json").read_text(encoding="utf-8"))
    external = json.loads((ROOT / "benchmarks" / "results" / "external_baselines.json").read_text(encoding="utf-8"))
    known, withheld = data["known.json"], data["withheld.json"]
    if known["withheld"] or not withheld["withheld"] or known["ids_sha256"] != withheld["ids_sha256"]:
        raise ValueError("known.json and withheld.json do not belong together")
    if known["weight"] or withheld["weight"]:
        raise ValueError("these counts are those of the method without a network")
    chosen = {kind: v["rule"] for kind, v in data["tuning.json"]["kinds"].items()}
    if any(report["rules"][k] != r for report in (known, withheld) for k, r in chosen.items() if k in report["results"]):
        raise ValueError("the records were not scored with the rules of tuning.json")
    if data["native.json"]["records"] != known["records"]:
        raise ValueError("the engines were compared on other records")
    gates: Dict[str, Any] = {}
    for name, gate in rule["gates_on_validation_records"].items():
        if name == "mark":
            continue
        source, kind = (withheld, "trajectory") if name.endswith("withheld") else (known, name.split("_")[0])
        cell = source["results"][kind]
        if cell["n"] != gate["of"]:
            raise ValueError(f"{name}: {cell['n']} records instead of {gate['of']}")
        gates[name] = {"count": cell["recovered"], "n": cell["n"], "at_least": gate["at_least"], "met": cell["recovered"] >= gate["at_least"]}
    published = json.loads((ROOT / "benchmarks" / "results" / "implicate_v3_physics.json").read_text(encoding="utf-8"))["sha256"]["selection.json"]
    if hashlib.sha256(selection.read_bytes()).hexdigest() != published:
        raise ValueError("this is not the selection.json of the registered run")
    stored = json.loads(selection.read_text(encoding="utf-8"))["results"]
    earlier: Dict[str, Any] = {"network": by_kind(stored["model_selected"]), "training_structures_ic": by_kind(stored["training_structures_ic"])}
    for tool, kinds in external["protocol"]["settings"].items():
        for kind, methods in kinds.items():
            c = methods["chosen"]["recovered_on_validation"]
            earlier.setdefault(tool, {})[{"trajectories": "trajectory"}.get(kind, kind[:-1])] = {"recovered": c["count"], "n": c["n"]}
    earlier.update(data["closed.json"]["results"])
    return {
        "schema": "cartesian.hybrid_validation.v1",
        "description": "Counts of the hybrid method without a network on the validation records of the run implicate_v3. Fields: scripts/hybrid_validation.py",
        "status": "validation, not a test; the gates check the program, not the quality of the method",
        "repository_commit": commit,
        "validation_ids_sha256": known["ids_sha256"], "validation_records": known["records"],
        "gates": gates,
        "results": {"known": known["results"], "own_structure_withheld": withheld["results"]},
        "earlier_methods": earlier,
        "development": {k: {x: y for x, y in v.items() if x != "grid"} for k, v in data["tuning.json"]["kinds"].items()},
        "native": without_times(data["native.json"]),
        "sha256": {name: hashlib.sha256((folder / name).read_bytes()).hexdigest() for name in INPUTS},
    }


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--folder", type=Path, required=True)
    p.add_argument("--selection", type=Path, required=True)
    p.add_argument("--commit", required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    try:
        report = build(args.folder, args.selection, args.commit)
    except (ValueError, KeyError) as exc:
        print(f"hybrid_validation.py: {exc!r}", file=sys.stderr)
        return 1
    args.out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    for name, g in report["gates"].items():
        print(f"{name:34} {g['count']}/{g['n']}, at least {g['at_least']}: {'met' if g['met'] else 'NOT met'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
