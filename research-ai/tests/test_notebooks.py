"""Historical notebooks refuse to run; current ones compile, and run in dry mode on request.

CARTESIAN_RUN_NOTEBOOKS=1 executes 00, 09 and 10 with CARTESIAN_DRY_RUN=1 (several minutes, needs PyTorch).
"""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

NOTEBOOKS = Path(__file__).resolve().parent.parent / "notebooks"
LEGACY = ("02", "03", "04", "05", "06")
CURRENT = ("00", "09", "10")


def code_cells(number):
    (path,) = NOTEBOOKS.glob(f"{number}_*.ipynb")
    cells = json.loads(path.read_text(encoding="utf-8"))["cells"]
    return path, cells, ["".join(c["source"]) for c in cells if c["cell_type"] == "code"]


class NotebookTests(unittest.TestCase):
    def test_historical_notebooks_refuse_to_run(self):
        for number in LEGACY:
            _, cells, code = code_cells(number)
            first = "".join(cells[0]["source"])
            self.assertIn("What is wrong", first, number)
            self.assertIn("10_l4_physics_identifiable_v3.ipynb", first, number)
            with self.assertRaisesRegex(RuntimeError, "historical record"):
                exec(code[0], {})
            exec(code[0].replace("LEGACY = False", "LEGACY = True"), {})
            for source in code[1:]:
                guard = source.splitlines()[0]
                with self.assertRaises(AssertionError):
                    exec(guard, {"LEGACY": False})
            self.assertFalse(any("run_closed_loop_eval" in s or "eval_neural_plus_lm" in s for s in code), number)

    def test_current_notebooks_are_plain_python_and_name_existing_files(self):
        repo = NOTEBOOKS.parent.parent
        for number in CURRENT:
            path, cells, code = code_cells(number)
            self.assertFalse(any(c.get("outputs") for c in cells), f"{path.name} contains outputs")
            for i, source in enumerate(code):
                compile(source, f"{path.name}[{i}]", "exec")
            text = "\n".join(code)
            for relative in ("research-ai/configs/implicate_v3_physics_identifiable.yaml", "benchmarks/cartesian_sr_bench.json",
                             "research-ai/tests/test_native_parity.py"):
                if relative in text:
                    self.assertTrue((repo / relative).is_file(), relative)

    @unittest.skipUnless(os.environ.get("CARTESIAN_RUN_NOTEBOOKS") == "1", "set CARTESIAN_RUN_NOTEBOOKS=1")
    def test_dry_runs(self):
        env = {**os.environ, "CARTESIAN_DRY_RUN": "1"}
        for number in CURRENT:
            path, _, _ = code_cells(number)
            proc = subprocess.run([sys.executable, str(Path(__file__).with_name("run_notebook.py")), str(path)],
                                  env=env, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, f"{path.name}\n{proc.stdout[-3000:]}\n{proc.stderr[-3000:]}")


if __name__ == "__main__":
    unittest.main()
