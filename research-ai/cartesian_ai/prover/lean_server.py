"""Client of `axioma-prover`, the Lean process that checks scripts during a run.

One `LeanServer` owns one process and is used by one thread. A reply that is later than the limit of its request by
more than `grace_s` counts as a failure: the process is killed, a new one is started, and its theories are loaded again
when they are needed. The server is a filter for the search; `prover_check.py` decides what is accepted in the end.
"""

from __future__ import annotations

import functools
import json
import os
import select
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .render import PRELUDE, theory_source
from .terms import Theory

AXIOMA_DIR = Path(__file__).resolve().parents[3] / "engines" / "axioma"
DEFAULT_BINARY = AXIOMA_DIR / ".lake" / "build" / "bin" / "axioma-prover"

AUTO_METHODS = ("simp", "simp_all", "grind", "omega", "decide", "ind_grind")

# Number of theories that the server keeps (`Prover.maxTheories`).
MAX_THEORIES = 16


class LeanError(RuntimeError):
    """Lean is missing, or it refused something that the caller relies on."""


@functools.lru_cache(maxsize=1)
def toolchain() -> Path:
    """Directory of the Lean toolchain that `engines/axioma/lean-toolchain` pins."""
    path = os.pathsep.join([os.environ.get("PATH", ""), str(Path.home() / ".elan" / "bin")])
    lean = shutil.which("lean", path=path)
    if lean is None:
        raise LeanError("lean is not installed")
    run = subprocess.run([lean, "--print-prefix"], cwd=AXIOMA_DIR, capture_output=True, text=True)
    if run.returncode != 0:
        raise LeanError(f"lean --print-prefix failed: {run.stderr.strip()}")
    return Path(run.stdout.strip())


def lean_environment(**extra: str) -> dict[str, str]:
    """Environment in which `lean` and the other programs of the pinned toolchain are found first."""
    env = {k: v for k, v in os.environ.items() if k not in ("LEAN_PATH", "LEAN_SRC_PATH")}
    env["LEAN_SYSROOT"] = str(toolchain())
    env["PATH"] = f"{toolchain() / 'bin'}{os.pathsep}{env.get('PATH', '')}"
    return env | extra


@dataclass(frozen=True)
class CheckResult:
    """`failed` says that the server gave no answer in time, so that the script was neither accepted nor refused."""

    ok: bool
    axioms: tuple[str, ...] = ()
    why: str = ""
    ms: int = 0
    failed: bool = False


@dataclass(frozen=True)
class AutoResult:
    """`script` is a complete theorem. It has to be passed to `check` like any other proof."""

    closed: bool
    script: str = ""
    ms: int = 0
    tried: int = 0
    why: str = ""
    failed: bool = False


class _Late(Exception):
    """No reply within the limit, or the process ended."""


class LeanServer:
    """
    `failures` lists one line for each kill or crash. `check_s` limits `load` and `check`, which have no limit of
    their own in the protocol.
    """

    def __init__(self, binary: Path = DEFAULT_BINARY, grace_s: float = 1.5, check_s: float = 30.0) -> None:
        self.binary = Path(binary)
        self.grace_s = grace_s
        self.check_s = check_s
        self.failures: list[str] = []
        self.lean = ""
        self._sources: dict[str, str] = {}  # every theory given to `load`
        self._loaded: list[str] = []  # theories in the memory of the process, the oldest first
        self._process: subprocess.Popen | None = None
        self._buffer = b""
        self._id = 0
        if not self.binary.is_file():
            raise LeanError(f"{self.binary} is missing; run `lake build axioma-prover` in {AXIOMA_DIR}")
        self._start()

    # Process

    def _start(self) -> None:
        self._process = subprocess.Popen(
            [str(self.binary)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=lean_environment(),
        )
        self._buffer = b""
        self._loaded = []
        try:
            reply = self._request({"cmd": "hello", "prelude": PRELUDE}, self.check_s)
        except _Late as late:
            self._kill()
            raise LeanError(f"axioma-prover does not start: {late}") from None
        if not reply["ok"]:
            self._kill()
            raise LeanError(f"axioma-prover refused the prelude: {reply['why']}")
        self.lean = reply["lean"]

    def _kill(self) -> None:
        process, self._process = self._process, None
        if process is not None:
            process.kill()
            process.wait()
            for stream in (process.stdin, process.stdout):
                try:
                    stream.close()
                except OSError:  # unsent input
                    pass

    def close(self) -> None:
        self._kill()

    def __enter__(self) -> LeanServer:
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    # Requests

    def _request(self, fields: dict[str, Any], limit_s: float) -> dict[str, Any]:
        """The reply to one request. Raises `_Late` after `limit_s + grace_s`."""
        self._id += 1
        process = self._process
        deadline = time.monotonic() + limit_s + self.grace_s
        try:
            process.stdin.write(json.dumps({"id": self._id, **fields}).encode() + b"\n")
            process.stdin.flush()
        except OSError:
            raise _Late(f"the process ended before {fields['cmd']}") from None
        while True:
            line, newline, rest = self._buffer.partition(b"\n")
            if newline:
                self._buffer = rest
                reply = json.loads(line)
                if reply.get("id") == self._id:
                    return reply
                continue
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([process.stdout], [], [], left)[0]:
                raise _Late(f"no reply to {fields['cmd']} after {limit_s + self.grace_s:.1f} s")
            data = os.read(process.stdout.fileno(), 1 << 16)
            if not data:
                raise _Late(f"the process ended during {fields['cmd']}")
            self._buffer += data

    def _ask(self, theory: str, fields: dict[str, Any], limit_s: float) -> dict[str, Any] | None:
        """The reply to a request about a loaded theory, or None if the server had to be restarted."""
        if theory not in self._sources:
            raise LeanError(f"theory {theory} was not loaded")
        try:
            self._require(theory)
            return self._request({"thy": theory, **fields}, limit_s)
        except _Late as late:
            self.failures.append(f"{theory}: {late}")
            self._kill()
            self._start()
            return None

    def _require(self, theory: str) -> None:
        if theory in self._loaded:
            return
        reply = self._request({"cmd": "load", "thy": theory, "src": self._sources[theory]}, self.check_s)
        if not reply["ok"]:
            raise LeanError(f"Lean refuses theory {theory}: {reply['why']}")
        self._loaded = [*self._loaded, theory][-MAX_THEORIES:]

    # Interface

    def load(self, theory: Theory) -> None:
        """Elaborates a theory. Raises `LeanError` if Lean reports an error or a warning in it."""
        source = theory_source(theory)
        if self._sources.get(theory.id) != source:
            self._sources[theory.id] = source
            self._loaded = [name for name in self._loaded if name != theory.id]
        try:
            self._require(theory.id)
        except _Late as late:
            self.failures.append(f"{theory.id}: {late}")
            self._kill()
            self._start()
            raise LeanError(f"theory {theory.id} could not be loaded: {late}") from None
        except LeanError:
            del self._sources[theory.id]
            raise

    def check(self, theory: str, name: str, stmt: str, src: str) -> CheckResult:
        """Whether `src` proves the constant `stmt` under the name `name`, without a warning and with standard axioms.

        An empty `stmt` skips the comparison of the statement.
        """
        reply = self._ask(theory, {"cmd": "check", "name": name, "stmt": stmt, "src": src}, self.check_s)
        if reply is None:
            return CheckResult(False, why=self.failures[-1], failed=True)
        if not reply["ok"]:
            return CheckResult(False, why=reply["why"])
        return CheckResult(True, tuple(reply["axioms"]), ms=reply["ms"])

    def auto(self, theory: str, stmt: str, method: str, ms: int) -> AutoResult:
        """Runs one of `AUTO_METHODS` on a statement for at most `ms` milliseconds."""
        if method not in AUTO_METHODS:
            raise ValueError(f"unknown method {method!r}")
        reply = self._ask(theory, {"cmd": "auto", "stmt": stmt, "method": method, "ms": ms}, ms / 1000)
        if reply is None:
            return AutoResult(False, why=self.failures[-1], failed=True)
        if not reply["ok"]:
            raise LeanError(f"{method} on {stmt}: {reply['why']}")
        return AutoResult(reply["closed"], reply["script"], reply["ms"], reply["tried"])
