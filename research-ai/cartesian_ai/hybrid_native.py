"""The hybrid method in C++ (engines/implicate-laws): input files for its command line, and the comparison with hybrid.py.

    hybrid_native.py --program implicate_laws --state hybrid_state.txt --records validation.jsonl --out comparison.json

Both programs get the same state file. For every record the first law has to have the same structure and constants, and the
following laws the same structures; differences are listed with the margin in J that decided, so that a choice between laws of
equal J can be told from a fault.
"""

from __future__ import annotations

import argparse
import base64
import json
import math
import multiprocessing
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

_RESEARCH_AI_ROOT = Path(__file__).resolve().parent.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai.hybrid import Problem, Proposals, Result, State, problem_of_record, proposal_lines, rank, read_state  # noqa: E402
from cartesian_ai.scoring import record_kind  # noqa: E402


def _column(values: Any) -> str:
    return " ".join(repr(float(v)) for v in values)


def problem_text(name: str, problem: Problem) -> str:
    """One problem of points for the command line."""
    columns = [problem.points[:, i] for i in range(problem.points.shape[1])]
    if problem.sigma is not None:
        columns.append(problem.sigma)
    return f"problem {problem.kind} {name} {len(problem.points)} {len(columns)}\n" + "\n".join(map(_column, columns)) + "\n"


def record_text(rec: Dict[str, Any], state: Optional[State] = None, proposals: Proposals = ()) -> str:
    """The input of a record, without its label. Fields are passed as the raster and points of the record."""
    kind = record_kind(rec)
    if kind == "field":
        nt, nx = rec["raster_shape"]
        text = (f"problem field {rec['id']} {nt} {nx} {len(rec['points'])}\n" + " ".join(map(str, base64.b64decode(rec["raster_u8_b64"]))) + "\n"
                + "\n".join(_column(p) for p in rec["points"]) + "\n")
    else:
        text = problem_text(rec["id"], problem_of_record(rec))
    if len(proposals):
        assert state is not None
        lines = proposal_lines(kind, state.kinds[kind], proposals)
        text = f"proposals {len(lines)}\n" + "".join(line + "\n" for line in lines) + text
    return text


def run_program(program: Path, state: Path, text: str, weight: float = 0.5, keep: int = 10) -> List[Dict[str, Any]]:
    with tempfile.TemporaryDirectory(prefix="cartesian_laws_") as folder:
        path = Path(folder) / "problems.txt"
        path.write_text(text, encoding="ascii")
        done = subprocess.run([str(program.resolve()), str(state), "--problems", str(path), "--weight", repr(weight), "--keep", str(keep)],
                              capture_output=True, text=True, check=False)
    if done.returncode not in (0, 1):
        raise RuntimeError(done.stderr.strip())
    return [json.loads(line) for line in done.stdout.splitlines()]


def compare(name: str, mine: Result, other: Dict[str, Any]) -> Dict[str, Any]:
    """Differences between a result of hybrid.py and one line of the C++ program."""
    laws = (other["result"] or {}).get("laws", [])
    row: Dict[str, Any] = {"id": name, "seconds": other["seconds"], "first_equal": False, "list_equal": False}
    if not mine.ranked or not laws:
        row["first_equal"] = row["list_equal"] = not mine.ranked and not laws
        return row
    a, b = mine.ranked[0], laws[0]
    row["first_equal"] = a.structure == b["structure"]
    row["list_equal"] = [r.structure for r in mine.ranked] == [law["structure"] for law in laws]
    row["score_difference"] = abs(a.j - b["score"])
    if row["first_equal"]:
        row["constant_difference"] = max((abs(x - y) / max(abs(x), 1e-3) for x, y in zip(a.constants, b["constants"])), default=0.0)
    else:
        row["python"], row["native"] = a.structure, b["structure"]
        row["margin"] = min(r.j for r in mine.ranked if r.structure == b["structure"]) - a.j if any(
            r.structure == b["structure"] for r in mine.ranked) else math.inf
    return row


_CONTEXT: List[Any] = []


def _compare_one(index: int) -> Dict[str, Any]:
    records, native, state = _CONTEXT
    rec = records[index]
    return {"kind": record_kind(rec), **compare(rec["id"], rank(problem_of_record(rec), state), native[index])}


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Compare the hybrid method in C++ with the reference in Python.")
    p.add_argument("--program", type=Path, required=True)
    p.add_argument("--state", type=Path, required=True)
    p.add_argument("--records", type=Path, required=True)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    records = [json.loads(line) for line in args.records.read_text(encoding="utf-8").splitlines() if line]
    state = read_state(args.state)
    native = run_program(args.program, args.state, "".join(record_text(r) for r in records))
    if [r["id"] for r in records] != [r["id"] for r in native]:
        raise RuntimeError("the program did not answer every record")
    _CONTEXT[:] = [records, native, state]
    pool = multiprocessing.get_context("fork").Pool(args.workers) if args.workers > 1 else None
    rows = []
    for i, row in enumerate(pool.imap(_compare_one, range(len(records)), chunksize=4) if pool else map(_compare_one, range(len(records)))):
        rows.append(row)
        if (i + 1) % 100 == 0:
            print(f"[Native] {i + 1}/{len(records)}", flush=True)
    kinds: Dict[str, Any] = {}
    for kind in dict.fromkeys(r["kind"] for r in rows):
        group = [r for r in rows if r["kind"] == kind]
        seconds = sorted(r["seconds"] for r in group)
        kinds[kind] = {
            "records": len(group), "first_equal": sum(r["first_equal"] for r in group), "list_equal": sum(r["list_equal"] for r in group),
            "largest_constant_difference": max((r.get("constant_difference", 0.0) for r in group), default=0.0),
            "median_seconds": seconds[len(seconds) // 2], "largest_seconds": seconds[-1]}
        print(f"  {kind:10} {kinds[kind]}")
    report = {"records": len(rows), "kinds": kinds, "different": [r for r in rows if not r["first_equal"]]}
    args.out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
