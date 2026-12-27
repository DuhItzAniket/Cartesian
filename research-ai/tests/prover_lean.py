"""Helpers of the prover tests that need Lean.

The tests are skipped where Lean is missing. `CARTESIAN_REQUIRE_LEAN=1` turns the skip into a failure, so that the CI
job with Lean cannot pass without running them.
"""

import os
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartesian_ai.prover import lean_server  # noqa: E402
from cartesian_ai.prover.render import PRELUDE  # noqa: E402


def _missing(server):
    try:
        lean_server.toolchain()
    except lean_server.LeanError as error:
        return str(error)
    if server and not lean_server.DEFAULT_BINARY.is_file():
        return "axioma-prover is not built (lake build axioma-prover in engines/axioma)"
    return ""


def require_lean(server=False):
    """For `setUpModule` and `setUpClass`."""
    reason = _missing(server)
    if reason and os.environ.get("CARTESIAN_REQUIRE_LEAN") == "1":
        raise AssertionError(reason)
    if reason:
        raise unittest.SkipTest(reason)


def compile_modules(directory, modules):
    """Compiles `(name, text)` pairs with stock Lean, warnings as errors, after the prelude. Returns {name: output}.

    The first module may be imported by the others, which are compiled two at a time.
    """
    directory = Path(directory)
    env = lean_server.lean_environment(LEAN_PATH=str(directory))

    def start(name, text):
        (directory / f"{name}.lean").write_text(text, encoding="utf-8")
        command = ["lean", "-j1", "-DwarningAsError=true", "-o", f"{name}.olean", f"{name}.lean"]
        return subprocess.Popen(
            [str(lean_server.toolchain() / "bin" / command[0]), *command[1:]],
            cwd=directory, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )  # fmt: skip

    def finish(process):
        output = process.communicate(timeout=600)[0]
        return "" if process.returncode == 0 else output or f"status {process.returncode}"

    results = {"Prelude": finish(start("Prelude", PRELUDE))}
    results[modules[0][0]] = finish(start(*modules[0]))
    rest = modules[1:]
    for i in range(0, len(rest), 2):
        running = [(name, start(name, text)) for name, text in rest[i : i + 2]]
        results |= {name: finish(process) for name, process in running}
    return results
