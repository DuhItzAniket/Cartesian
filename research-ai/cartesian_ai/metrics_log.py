"""Append-only log of a training run: `metrics.jsonl` in the run directory. Standard library only.

One JSON object per line, never changed after it was written:

  {"event": "session", "from_step": 1500, ...}    training started or continued behind this step
  {"event": "evaluation", "step": 2000, "last_metrics": {...}, ...}

A session that goes back to an earlier checkpoint, or starts again from step 0, repeats steps. The lines of
the abandoned steps stay in the file; `read_metrics` leaves them out, because a session line cancels every
evaluation before it with a step above `from_step`. Read the file with this function and not line by line.
"""

from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path
from typing import Any, Dict, List

FILE_NAME = "metrics.jsonl"


def append_event(path: Path, event: str, **fields: Any) -> None:
    line = json.dumps({"event": event, "utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), **fields})
    with open(path, "ab+") as f:
        # A session that was killed while it wrote can leave half a line. Keep it, but do not continue it.
        if f.seek(0, os.SEEK_END):
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":
                f.write(b"\n")
        f.write(line.encode("utf-8") + b"\n")
        f.flush()
        os.fsync(f.fileno())


def read_metrics(path: Path) -> List[Dict[str, Any]]:
    """The evaluations that belong to the run as it stands: one per step, in the order of the steps.

    The summaries that notebooks 03 to 06 appended (`step` and `last_metrics`, no `event`) are read, too.
    """
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    by_step: Dict[int, Dict[str, Any]] = {}
    broken = None
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            record = None
        starts_session = record is not None and record.get("event") == "session"
        if broken is not None and not starts_session:
            # Only the last line of a session can be cut off. Anything else is a damaged file.
            raise ValueError(f"{path}:{broken}: not a JSON object")
        broken = number if record is None else None
        if starts_session:
            by_step = {s: r for s, r in by_step.items() if s <= record["from_step"]}
        elif record is not None and "step" in record:
            by_step[int(record["step"])] = record
    return [by_step[s] for s in sorted(by_step)]
