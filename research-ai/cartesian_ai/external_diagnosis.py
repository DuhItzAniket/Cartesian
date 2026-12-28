"""Why PySINDy misses laws in the comparison of external_baselines.py. POST HOC: written after its test counts were known.

    external_diagnosis.py --protocol PROTOCOL --records validation.jsonl --out validation_rows.jsonl
    external_diagnosis.py --protocol PROTOCOL --vault-root VAULT --split heldout_eval.json --rows heldout_rows.jsonl --scored SCORED --out test_rows.jsonl

It uses the true structure and replaces no answer, setting or count of the protocol. One row per field and trajectory with the
chosen setting of the protocol:

  cause    of an answer that is not `recovered`
             no_answer       nothing was proposed that can be written as a law
             not_proposed    the optimizer of the tool did not propose the true structure
             other_smaller, other_same_size, other_larger    the true structure was proposed, but J, the criterion of the adapter,
                             prefers another one with fewer, as many or more constants
             refit           the right structure was chosen; its law does not agree after the refit common to all methods
  finer    fields only: `recovered` if the tool gets the field on a grid with half the spacing, from a bicubic spline through the
           same reconstructed values. The weak form of PySINDy integrates piecewise linear functions, so its error depends on the
           grid. The adapter interpolates trajectories for this reason (`resampled`), but gives fields as they are.

For test records only those that the scored rows count as not recovered get a cause; for validation records all are judged.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

_RESEARCH_AI_ROOT = Path(__file__).resolve().parent.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai import external_baselines as eb  # noqa: E402
from cartesian_ai.identification import ObservedField  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

_WORK: Tuple[Any, ...] = ()


def finer_field(field: ObservedField, factor: int = 2) -> ObservedField:
    """The bicubic spline through the grid values, on a grid with the spacing divided by `factor`."""
    import numpy as np
    from scipy.interpolate import RectBivariateSpline

    values = np.array(field.values)
    rows, columns = (np.arange(n, dtype=float) for n in values.shape)
    fine = [np.linspace(0.0, n - 1.0, factor * (n - 1) + 1) for n in values.shape]
    return ObservedField(RectBivariateSpline(rows, columns, values, kx=3, ky=3, s=0)(*fine), field.dx / factor, field.dt / factor)


def field_proposals(rec: Dict[str, Any], setting: str, field: ObservedField) -> Tuple[int, List[eb.Law]]:
    """(rows of the regression, proposed laws) of one `path` setting on a given field, as `external_baselines.pysindy_answers` forms them."""
    weak, library, name = setting.split(" | ")
    window = next(w for w in eb.FIELD_WEAK if "K{} H{:g} p{}".format(*w) == weak)
    regressions = eb.field_regressions(rec, window, field)
    laws = [eb.field_law(regressions[(library, lead)], lead, c) for lead in eb.LEADS for c in eb.path_fits(regressions[(library, lead)], name)[name]]
    return window[0], [law for law in laws if law is not None]


def is_right(judge: eb.Judge, law: eb.Law) -> bool:
    """Whether the law has the true structure, whatever its constants."""
    index = judge(law)
    name = next(k for k, i in judge.structures.items() if i == index)
    return name == judge.gold or name.startswith(judge.gold + " ")


def cause(judge: eb.Judge, rows: int, laws: Sequence[eb.Law], kappa: float) -> Optional[str]:
    """None if the answer is recovered."""
    best = eb.choose_law(rows, laws, kappa)
    if best is None:
        return "no_answer"
    if judge.recovered[judge(best)]:
        return None
    if is_right(judge, best):
        return "refit"
    right = [law for law in laws if is_right(judge, law)]
    if not right:
        return "not_proposed"
    more = best.constants - min(right, key=lambda law: eb.criterion(law.misfit, law.constants, rows, kappa)).constants
    return "other_same_size" if more == 0 else "other_larger" if more > 0 else "other_smaller"


def diagnose(rec: Dict[str, Any]) -> Dict[str, Any]:
    settings, scored = _WORK
    kind, group = eb.record_kind(rec), rec["group"]
    judge = eb.Judge(rec, CartesianMathTokenizer())
    choice = settings[kind]["chosen"]
    out = {"group": group, "id": rec["id"], "kind": kind, "sample_type": rec["sample_type"], "noise_level": rec["noise_level"]}
    if scored is not None and scored[(group, rec["id"])]:
        out.update(recovered=True, cause=None)
    else:
        if kind == "field":
            pool = field_proposals(rec, choice["setting"], judge.field)
        else:
            pool = eb.pysindy_answers(rec, choice["setting"])[1][choice["setting"]]
        why = cause(judge, *pool, choice["kappa"])
        if scored is not None and why is None:
            raise RuntimeError(f"{group} {rec['id']}: recovered here, but not in the scored rows")
        out.update(recovered=why is None, cause=why)
    if kind == "field":
        out["finer"] = cause(judge, *field_proposals(rec, choice["setting"], finer_field(judge.field)), choice["kappa"]) is None
    return out


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Causes of the misses of PySINDy (post hoc).")
    p.add_argument("--protocol", type=Path, required=True)
    p.add_argument("--records", type=Path, help="Validation records; otherwise the test records of the run.")
    p.add_argument("--vault-root", default=None)
    p.add_argument("--split", type=Path)
    p.add_argument("--rows", type=Path)
    p.add_argument("--scored", type=Path, help="Rows of `external_baselines.py score`, for test records.")
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    protocol = eb.load_protocol(args.protocol)
    eb.require("pysindy")
    if args.records is not None:
        records, scored = [{**r, "group": "val"} for r in eb.read_rows(args.records)], None
    else:
        records = eb.test_records(args, protocol)
        scored = {(r["group"], r["id"]): r["recovered"] for line in eb.read_rows(args.scored) for r in line["rows"] if r["method"] == "pysindy"}
    records = [r for r in records if eb.record_kind(r) in eb.KINDS["pysindy"]]
    global _WORK
    _WORK = (protocol["settings"]["pysindy"], scored)  # the workers are forked in `resume`
    print(f"[External] {eb.resume(diagnose, records, args.out, args.workers, ())} records diagnosed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
