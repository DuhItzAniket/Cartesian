"""How often the notice of the hybrid method warns when it has to, and how often it warns for nothing: synthetic measured pairs.

    hybrid_notice.py --program implicate_laws --state hybrid_state.txt --out benchmarks/results/hybrid_notices.json

The sets come from the 12 laws of `hybrid_eval.MEASURED_LAWS`, all of which are in the library, with normal noise and random spacing.
SEED was used for nothing else; the limits of the notice had been set while looking at sets with other seeds. For every situation
the C++ program answers SETS sets of pairs, and the file has the counts

  right           the true structure is first
  wrong_silent    another structure is first and there is no notice at all: the failure that matters
  right_noted     the true structure is first and there is a notice
  described       the program says that the first law describes the data
  point           the notice names a point; point_right: the right one; law_right: and without it the true structure is first

A structure counts as right by its name, as everywhere in the project. With noise and few points another law often fits as well.
These are rates for these sets, not for real data.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

_RESEARCH_AI_ROOT = Path(__file__).resolve().parent.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai.data_factory import sha256_file  # noqa: E402
from cartesian_ai.hybrid import measured_points, tree_of  # noqa: E402
from cartesian_ai.hybrid_eval import MEASURED_LAWS, _prefix  # noqa: E402
from cartesian_ai.hybrid_native import problem_text, run_program  # noqa: E402

SEED = 31415
SETS = 120
Set = Dict[str, Any]


def of_library(label: str, i: int, n: int, noise: float, known_sigma: bool = False) -> Set:
    """Pairs of the i-th law; `noise` in standard deviations of y."""
    rng = random.Random(f"hybrid-notice:{SEED}:{label}:{i}")
    name = list(MEASURED_LAWS)[i % len(MEASURED_LAWS)]
    ranges, text = MEASURED_LAWS[name]
    while True:
        c = [rng.uniform(lo, hi) for lo, hi in ranges]
        if min(abs(v) for v in c) > 0.15:
            break
    law = _prefix(text, c)
    x = sorted(rng.uniform(-4.0 if name == "bell" else 0.1, 4.0) for _ in range(n))
    clean = [law.eval_scalar(v) for v in x]
    mean = sum(clean) / n
    spread = math.sqrt(sum((v - mean) ** 2 for v in clean) / n)
    y = [v + rng.gauss(0.0, noise * spread) for v in clean]
    return {"structure": tree_of(law, False)[0].name, "x": x, "y": y, "sigma": [noise * spread] * n if known_sigma else None, "spread": spread, "rng": rng}


def with_wrong_point(label: str, i: int, n: int, size: float, known_sigma: bool) -> Set:
    s = of_library(label, i, n, 0.02, known_sigma)
    s["bad"] = s["rng"].randrange(n)
    s["y"][s["bad"]] += s["rng"].choice((-1.0, 1.0)) * size * s["spread"]
    return s


def with_wrong_sigma(label: str, i: int, factor: float) -> Set:
    s = of_library(label, i, 30, 0.03, True)
    return {**s, "sigma": [v / factor for v in s["sigma"]]}


def of_function(label: str, i: int, n: int, f: Callable[[float], float], noise: float, known_sigma: bool, structure: str) -> Set:
    rng = random.Random(f"hybrid-notice:{SEED}:{label}:{i}")
    x = sorted(rng.uniform(-3.0, 3.0) for _ in range(n))
    return {"structure": structure, "x": x, "y": [f(v) + rng.gauss(0.0, noise) for v in x], "sigma": [noise] * n if known_sigma else None}


def situations() -> Iterator[Tuple[str, Callable[[str, int], Set]]]:
    for n in (6, 8, 10, 12, 20, 35):
        for noise in (0.01, 0.05):
            yield f"noise {noise:g}, {n} points", lambda label, i, n=n, noise=noise: of_library(label, i, n, noise)
    for n in (12, 25, 50):
        for size in (0.5, 2.0):
            for known in (False, True):
                yield (f"one wrong point of {n}, {size:g} standard deviations{', uncertainties' if known else ''}",
                       lambda label, i, n=n, size=size, known=known: with_wrong_point(label, i, n, size, known))
    for n in (10, 20, 40):
        for known in (False, True):
            yield (f"constant, {n} points{', uncertainties' if known else ''}",
                   lambda label, i, n=n, known=known: of_function(label, i, n, lambda v: 9.81, 0.02, known, "C"))
    for name, f in (("sin(x^2) tanh(x)", lambda v: math.sin(v * v) * math.tanh(v)), ("1/(1 + 9 (x - 0.7)^2)", lambda v: 1.0 / (1.0 + 9.0 * (v - 0.7) ** 2)),
                    ("||x| - 1|", lambda v: abs(abs(v) - 1.0))):
        for known in (False, True):
            yield (f"no law of the list, {name}{', uncertainties' if known else ''}",
                   lambda label, i, f=f, known=known: of_function(label, i, 40, f, 0.02, known, "-"))
    for factor in (0.5, 1.0, 1.5, 2.0):
        yield f"uncertainties given {factor:g} times too small", lambda label, i, factor=factor: with_wrong_sigma(label, i, factor)


def count(sets: Sequence[Set], answers: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    out = dict.fromkeys(("n", "right", "wrong_silent", "right_noted", "described", "point", "point_right", "law_right"), 0)
    for s, a in zip(sets, answers):
        r = a["result"]
        first = r["laws"][0]["structure"]
        if min(s["x"]) > 0.0:
            first = first.replace("C*abs(C*x)", "C*x")  # the same function there
        right, suspect = first == s["structure"], r.get("suspect")
        out["n"] += 1
        out["right"] += right
        out["wrong_silent"] += not right and not r["notice"]
        out["right_noted"] += right and bool(r["notice"])
        out["described"] += r["described"]
        out["point"] += suspect is not None
        out["point_right"] += suspect is not None and suspect["index"] == s.get("bad")
        out["law_right"] += suspect is not None and suspect["index"] == s.get("bad") and suspect["structure"] == s["structure"]
    return out


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Counts of right and missing warnings on synthetic measured pairs.")
    p.add_argument("--program", type=Path, required=True)
    p.add_argument("--state", type=Path, required=True)
    p.add_argument("--sets", type=int, default=SETS)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    table: List[Dict[str, Any]] = []
    for label, make in situations():
        sets = [make(label, i) for i in range(args.sets)]
        text = "".join(problem_text(str(i), measured_points(s["x"], s["y"], s["sigma"])) for i, s in enumerate(sets))
        table.append({"situation": label, **count(sets, run_program(args.program, args.state, text))})
        print(table[-1], flush=True)
    report = {"schema": "cartesian.hybrid_notices.v1", "description": "Warnings of the hybrid method on synthetic measured pairs. Fields: research-ai/cartesian_ai/hybrid_notice.py",
              "status": "synthetic sets of laws in the library; no rates for real data", "seed": SEED, "state_sha256": sha256_file(args.state), "situations": table}
    args.out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
