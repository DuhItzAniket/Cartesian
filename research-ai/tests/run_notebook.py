"""Run the code cells of a notebook in one process, without Jupyter.

    CARTESIAN_DRY_RUN=1 python research-ai/tests/run_notebook.py research-ai/notebooks/10_l4_physics_identifiable_v3.ipynb

Only for notebooks written in plain Python (00, 09 and 10): `!` and `%` lines are refused.
"""

import json
import sys
import time
from pathlib import Path


def run_notebook(path: Path) -> int:
    cells = [c for c in json.loads(path.read_text(encoding="utf-8"))["cells"] if c["cell_type"] == "code"]
    namespace = {"__name__": "__main__"}
    for i, cell in enumerate(cells, start=1):
        source = "".join(cell["source"])
        if any(line.lstrip().startswith(("!", "%")) for line in source.splitlines()):
            raise ValueError(f"{path.name}, code cell {i}: shell or magic lines cannot be run here")
        start = time.time()
        print(f"\n===== {path.name}: code cell {i} of {len(cells)} =====", flush=True)
        exec(compile(source, f"{path.name}[cell {i}]", "exec"), namespace)
        print(f"===== cell {i} finished in {time.time() - start:.1f} s =====", flush=True)
    return len(cells)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: run_notebook.py NOTEBOOK")
    print(f"{run_notebook(Path(sys.argv[1]))} code cells ran without an error")
