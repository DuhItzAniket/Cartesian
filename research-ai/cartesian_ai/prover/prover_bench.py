"""Benchmark of the prover: the same actions, search and budgets for every policy, and Lean automation beside them.

    python -m cartesian_ai.prover.prover_bench --run RUN_DIR --tier val      tuned policies on validation
    python -m cartesian_ai.prover.prover_bench --run RUN_DIR --tier test     the locked tiers, once

The test tiers are locked. `prereg.json` fixes the protocol and the hashes of the tiers before the network is trained,
and `frozen.json` the hashes of everything that is measured. `--tier test` recomputes all of them and refuses to run if
one is missing or differs. Every run on the test tiers is recorded in `test_runs.jsonl` next to the tiers.

Work is split into jobs whose results are appended to one file, so an interrupted run continues with the missing jobs.
An exception in a policy ends the benchmark. It is never counted as an unsolved theorem.

Two settings are measured:

calls  256 calls of the engine. A search does not know its budget, so the results for 16 to 128 calls are read off the
       number of calls at which the proof was complete.
4s     4 seconds of wall time for one theorem at a time on one thread, in random order of the methods. The check of the
       proof by Lean is not included, neither for the searches nor for the automation.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import math
import multiprocessing
import os
import platform
import random
import subprocess
import sys
import time
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import keys, stats
from .lean_server import AUTO_METHODS, CheckResult, LeanServer
from .policy import BreadthFirst, Frequency, GoalSize, Linear, Uniform
from .prover_check import DEFAULT_ROOT, CheckError, load_frozen, proof_key, read_manifest
from .prover_data import CorpusConfig, HeldOut, HeldOutLeakError, Taught, load_theories, state_records
from .render import render_step, statement_name
from .search import Budget, Guidance, prove_many, search_many
from .terms import Theorem, Theory

CALLS = (16, 32, 64, 128, 256)
TIME_LIMIT_S = 4.0
TIME_SLACK_S = 0.05  # neither a search nor Lean stops exactly at the limit
TIMED_THEOREMS = 100
UNIFORM_SEEDS = (0, 1, 2)
WIDTH = 8
JOB_THEOREMS = 16

SYMBOLIC = ("uniform", "bfs", "freq", "size", "freq_size", "linear")
ABLATIONS = ("neural_policy_only", "neural_goal_blind", "neural_untrained")
TIMED = ("neural", "linear", "freq_size")
TEST_TIERS = ("A_theorem", "B_shape", "C_defs", "D_tip", "F_false")
FULL_TIERS = ("C_defs", "D_tip", "F_false")  # with ablations and Lean automation
TUNING = {
    "size": (0.05, 0.1, 0.2, 0.4, 0.8),
    "freq_size": (0.05, 0.1, 0.2, 0.4, 0.8),
    "linear": (0.0, 0.05, 0.1, 0.2, 0.4),
    "neural": (0.0, 0.05, 0.1, 0.2, 0.4),
}

# Module with `load_guidance` and `require_unseen` as below. Tests name another one, which needs no PyTorch.
NETWORK = "cartesian_ai.prover.prover_bench"
UNTRAINED_SEED = 0


class LockError(RuntimeError):
    """The test tiers may not be used: something is missing, uncommitted or changed."""


def protocol() -> dict[str, Any]:
    """Everything that is decided before the test. `prereg.json` stores a copy, and the test compares the two."""
    return {
        "primary_tier": stats.PRIMARY_TIER,
        "calls": list(CALLS),
        "primary_calls": [64, 256],
        "seconds": TIME_LIMIT_S,
        "seconds_slack": TIME_SLACK_S,
        "timed_theorems": TIMED_THEOREMS,
        "timed_methods": list(TIMED),
        "methods": ["neural", *SYMBOLIC],
        "ablations": list(ABLATIONS),
        "automation": list(AUTO_METHODS),
        "tiers_with_ablations_and_automation": list(FULL_TIERS),
        "uniform_seeds": list(UNIFORM_SEEDS),
        "tuning": {
            "values": {method: list(values) for method, values in TUNING.items()},
            "rule": "most validation theorems solved at 256 calls, then at 64 calls, then the smaller value",
            "ablations": "the value of neural; 0 for neural_policy_only",
        },
        "statistics": {
            "rates": "Wilson 95%, with the number of theorems divided by the design effect of the theories",
            "differences": "percentile bootstrap over theories, paired by theorem, mean over seeds",
            "resamples": stats.RESAMPLES,
            "level_primary": stats.PRIMARY_LEVEL,
            "level_other": stats.LEVEL,
        },
        "steps_audited": stats.STEPS_AUDITED,
        "gates": {gate: {"condition": c, "if_failed": f} for gate, (c, f) in stats.GATES.items()},
    }


Tiers = Mapping[str, Sequence[Theory]]


# Policies


@dataclass(frozen=True)
class Setup:
    """Parameters of all policies. It is sent to every worker, so it holds plain data and paths only."""

    counts: Mapping[str, Sequence[int]] = field(default_factory=dict)
    linear: Mapping[str, Any] | None = None
    tuned: Mapping[str, float] = field(default_factory=dict)
    checkpoints: tuple[str, ...] = ()  # one per training seed
    network: str = NETWORK


def load_guidance(checkpoint: Path, lam: float, variant: str = "full", device: str = "cpu") -> Guidance:
    """The network of a checkpoint. `untrained` has its shape and random weights, `goal_blind` does not see the goal."""
    import torch

    from .net import InductionNet
    from .policy import Neural
    from .train_prover import load_net

    if variant not in ("full", "goal_blind", "untrained"):
        raise ValueError(f"unknown variant {variant!r}")
    net, _ = load_net(checkpoint, device)
    if variant == "untrained":
        with torch.random.fork_rng():
            torch.manual_seed(UNTRAINED_SEED)
            net = InductionNet(net.cfg).to(device)
    return Neural(net, lam, goal_blind=variant == "goal_blind")


def require_unseen(checkpoint: Path, tiers: Tiers) -> None:
    """Raises `HeldOutLeakError` if the training data of a checkpoint contains an item or a function of the tiers."""
    from . import train_prover

    _, saved = train_prover.load_net(checkpoint)
    train_prover.require_unseen(saved["keys"], held_out(tiers))


def best_device() -> str:
    import torch

    return "cuda" if torch.cuda.is_available() else "cpu"


def make_policy(setup: Setup, method: str, seed: int = 0, value: float | None = None, fast: bool = False) -> Guidance:
    """`value` replaces the tuned parameter. `seed` selects the checkpoint of a network. `fast` allows a GPU."""
    if method == "uniform":
        return Uniform()
    if method == "bfs":
        return BreadthFirst()
    if method == "freq":
        return Frequency(setup.counts)
    if method not in ("size", "freq_size", "linear", "neural", *ABLATIONS):
        raise ValueError(f"unknown method {method!r}")
    if method == "neural_policy_only":
        value = 0.0
    elif value is None:
        value = setup.tuned["neural" if method in ABLATIONS else method]
    if method == "size":
        return GoalSize(value)
    if method == "freq_size":
        return Frequency(setup.counts, value)
    if method == "linear":
        return Linear(setup.linear, value)
    variant = {"neural_goal_blind": "goal_blind", "neural_untrained": "untrained"}.get(method, "full")
    network = importlib.import_module(setup.network)
    device = network.best_device() if fast else "cpu"
    return network.load_guidance(Path(setup.checkpoints[seed]), value, variant, device)


def uses_network(method: str) -> bool:
    return method.startswith("neural")


# Jobs


@dataclass(frozen=True)
class Job:
    """`calls`: one method on several theorems. `4s`: several methods on one theorem, one after another.

    `expert` is not a measurement: it is `calls` on training theorems and also returns the states for training.
    """

    setting: str
    tier: str
    methods: tuple[str, ...]
    theorems: tuple[str, ...]
    seed: int = 0
    value: float | None = None  # a value to be tried in tuning

    @property
    def id(self) -> str:
        value = "" if self.value is None else f" {self.value}"
        return f"{self.setting} {self.tier} {'+'.join(self.methods)}{value} {self.seed} {self.theorems[0]}"


def _ids(tiers: Tiers, tier: str) -> list[str]:
    return [t.id for theory in tiers[tier] for t in theory.theorems]


def call_jobs(tiers: Tiers, tier: str, method: str, seed: int = 0, value: float | None = None) -> list[Job]:
    ids = _ids(tiers, tier)
    return [
        Job("calls", tier, (method,), tuple(ids[i : i + JOB_THEOREMS]), seed, value)
        for i in range(0, len(ids), JOB_THEOREMS)
    ]


def timed_subset(tiers: Tiers, count: int = TIMED_THEOREMS) -> list[str]:
    """Theorems of the primary tier for the comparison by time: whole theories in the order of a hash."""
    chosen: list[str] = []
    for theory in sorted(tiers[stats.PRIMARY_TIER], key=lambda x: hashlib.sha256(f"timed {x.id}".encode()).digest()):
        if len(chosen) >= count:
            break
        chosen += [t.id for t in theory.theorems]
    return sorted(chosen[:count])


def seeds_of(method: str, setup: Setup) -> Sequence[int]:
    """Three seeds for random ties; one search per checkpoint for the network; ablations use the first checkpoint."""
    if method == "uniform":
        return UNIFORM_SEEDS
    return range(len(setup.checkpoints)) if method == "neural" else (0,)


def test_jobs(tiers: Tiers, setup: Setup, timed: Sequence[str]) -> list[Job]:
    jobs = []
    for tier in TEST_TIERS:
        for method in ("neural", *SYMBOLIC, *(ABLATIONS if tier in FULL_TIERS else ())):
            for seed in seeds_of(method, setup):
                jobs += call_jobs(tiers, tier, method, seed)
    chosen = set(timed)
    for tier in FULL_TIERS:
        for t in _ids(tiers, tier):
            jobs.append(Job("4s", tier, (*(TIMED if t in chosen else ()), *AUTO_METHODS), (t,)))
    return jobs


# Workers


class _Checker:
    """Loads theories into the proof server when they are needed and remembers the answers.

    A server that gives no answer is asked once more. If it stays silent, the proof counts as neither accepted nor
    rejected, which `SearchResult` cannot express.
    """

    def __init__(self, server: LeanServer, theories: Mapping[str, Theory]) -> None:
        self.server = server
        self.theories = theories
        self.loaded: set[str] = set()
        self.answers: dict[str, CheckResult] = {}

    def load(self, theory: str) -> None:
        if theory not in self.loaded:
            self.server.load(self.theories[theory])
            self.loaded.add(theory)

    def check(self, theory: str, name: str, stmt: str, src: str) -> CheckResult:
        self.load(theory)
        result = self.server.check(theory, name, stmt, src)
        if result.failed:
            result = self.server.check(theory, name, stmt, src)
        self.answers[name] = result
        return result

    def verdict(self, name: str) -> str:
        result = self.answers.pop(name)
        return "accepted" if result.ok else "no answer" if result.failed else "rejected"


class _Worker:
    """State of one process: the theories, the policies in use, and one proof server."""

    def __init__(self, setup: Setup, tiers: Tiers, audit_share: float) -> None:
        self.setup = setup
        self.audit_share = audit_share
        self.items = {t.id: (t, theory) for part in tiers.values() for theory in part for t in theory.theorems}
        self.checker = _Checker(LeanServer(), {theory.id: theory for part in tiers.values() for theory in part})
        self.policies: dict[tuple, Guidance] = {}

    def policy(self, method: str, job: Job) -> Guidance:
        """Runs by time have policies of their own, because a policy may remember work done for a theorem before. They
        compute on the CPU, like the methods that they are compared with."""
        key = (method, job.seed if uses_network(method) else 0, job.value, job.setting == "4s")
        if key not in self.policies:
            self.policies[key] = make_policy(self.setup, method, *key[1:3], fast=not key[3])
            if uses_network(method) and (torch := sys.modules.get("torch")) is not None:
                torch.set_num_threads(1)
        return self.policies[key]

    def run(self, job: Job) -> dict[str, Any]:
        out: dict[str, Any] = {"job": job.id, "rows": [], "proofs": {}, "steps": [], "executed": 0}
        if job.setting == "calls":
            self._search(job, job.methods[0], Budget(CALLS[-1]), out)
        elif job.setting == "expert":
            self._expert(job, job.methods[0], out)
        else:
            methods = list(job.methods)
            random.Random(f"order {job.theorems[0]}").shuffle(methods)
            for method in methods:
                if method in AUTO_METHODS:
                    self._automation(job, method, out)
                else:
                    self._search(job, method, Budget(1 << 40, TIME_LIMIT_S), out)
        return out

    def _search(self, job: Job, method: str, budget: Budget, out: dict[str, Any]) -> None:
        policy = self.policy(method, job)
        items = [self.items[t] for t in job.theorems]
        rngs = {t.id: random.Random(f"audit {method} {job.seed} {t.id}") for t, _ in items}

        def on_step(t: Theorem, g: Any, a: Any, result: Any) -> None:
            out["executed"] += 1
            order = rngs[t.id].random()
            if order < self.audit_share:
                theory = self.items[t.id][1]
                out["steps"].append([order, method, t.id, a.kind, render_step(g, a, result, theory)])

        hook = on_step if job.setting == "calls" and self.audit_share else None
        width = WIDTH if budget.seconds is None else 1
        results = prove_many(items, policy, budget, job.seed, width, checker=self.checker, on_step=hook)
        for (t, _), r in zip(items, results, strict=True):
            # A theorem that a closer proves at once needs no guidance.
            if (uses_network(method) and r.calls > 0) != (r.forward_calls > 0):
                raise RuntimeError(f"{method} on {t.id}: {r.forward_calls} evaluations of the network")
            in_time = budget.seconds is None or r.seconds <= budget.seconds + TIME_SLACK_S
            row = self._row(job, method, t, r.closed and in_time, r.script, out)
            row |= {"calls": r.calls, "seconds": round(r.seconds, 4), "forward_calls": r.forward_calls}
            row |= {"trace": r.trace_sha256[:16], "truncated": r.truncated_states}

    def _expert(self, job: Job, method: str, out: dict[str, Any]) -> None:
        policy = self.policy(method, job)
        items = [self.items[t] for t in job.theorems]
        out["states"] = []
        for (t, theory), (search, calls) in zip(items, search_many(items, policy, Budget(CALLS[-1]), job.seed, WIDTH)):
            result = search.result(method, calls, self.checker)
            self._row(job, method, t, result.closed, result.script, out)
            if result.closed and not result.solved:
                continue
            rng = random.Random(f"states {t.id}")
            for record in state_records(Taught(search, search.calls), t, rng, CorpusConfig()):
                out["states"].append({"theory": theory.id, "lemmas": list(t.lemmas), **record})

    def _automation(self, job: Job, method: str, out: dict[str, Any]) -> None:
        t, theory = self.items[job.theorems[0]]
        self.checker.load(theory.id)
        limit = round(1000 * TIME_LIMIT_S)
        r = self.checker.server.auto(theory.id, statement_name(t), method, limit)
        closed = r.closed and r.ms <= limit + 1000 * TIME_SLACK_S
        if closed:
            self.checker.check(theory.id, f"{t.id}_1", statement_name(t), r.script)
        row = self._row(job, method, t, closed, r.script, out)
        row |= {"calls": None, "seconds": r.ms / 1000, "forward_calls": 0, "trace": "", "truncated": 0}
        if r.failed:
            row["verdict"] = "no answer"

    def _row(self, job: Job, method: str, t: Theorem, closed: bool, script: str | None, out: dict) -> dict[str, Any]:
        """Appends the row. A script is stored once, under the key that the final check uses."""
        name = f"{t.id}_1"
        verdict = self.checker.verdict(name) if name in self.checker.answers else "unchecked"
        key = ""
        if closed:
            key = proof_key(t, script)
            out["proofs"][key] = [t.id, script]
        row = {
            "tier": job.tier,
            "theorem": t.id,
            "method": method,
            "seed": job.seed,
            "setting": job.setting,
            "value": job.value,
            "closed": closed,
            "solved": closed and verdict == "accepted",
            "verdict": verdict if closed else "unchecked",
            "script": key,
        }
        out["rows"].append(row)
        return row


_worker: _Worker | None = None


def _start_worker(*args: Any) -> None:
    global _worker
    _worker = _Worker(*args)


def _run_job(job: Job) -> dict[str, Any]:
    return _worker.run(job)


def run_jobs(
    jobs: Sequence[Job],
    setup: Setup,
    tiers: Tiers,
    path: Path,
    fingerprint: str,
    workers: int = 1,
    audit: bool = False,
    log: Callable[[str], Any] = lambda _: None,
) -> list[dict[str, Any]]:
    """Results of all jobs. Those already in `path` are not run again.

    `fingerprint` names the inputs. A file written for other inputs is an error, not something to continue.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    known: dict[str, dict[str, Any]] = {}
    if path.exists():
        text = path.read_bytes()
        whole = text[: text.rfind(b"\n") + 1]
        lines = whole.decode().splitlines()
        if lines and json.loads(lines[0]) != {"fingerprint": fingerprint}:
            raise LockError(f"{path} belongs to a run with other inputs")
        known = {r["job"]: r for r in map(json.loads, lines[1:])}
        if len(whole) < len(text):  # the last write was cut off
            path.write_bytes(whole)
    if not path.exists() or not path.stat().st_size:
        path.write_text(json.dumps({"fingerprint": fingerprint}) + "\n", encoding="utf-8")
    if len({job.id for job in jobs}) != len(jobs):
        raise ValueError("two jobs have the same id")
    missing = [job for job in jobs if job.id not in known]
    # Long jobs of one kind would otherwise end up together at the end, on fewer workers.
    random.Random(0).shuffle(missing)
    # About eight times as many steps as the audit needs, because most searches stop before the budget is spent.
    steps = sum(CALLS[-1] * len(job.theorems) for job in jobs if job.setting == "calls")
    share = min(1.0, 8 * stats.STEPS_AUDITED / steps) if audit and steps else 0.0
    start = time.monotonic()
    with path.open("a", encoding="utf-8") as f:

        def collect(results: Iterable[dict[str, Any]]) -> None:
            for n, result in enumerate(results, 1):
                f.write(json.dumps(result, separators=(",", ":")) + "\n")
                f.flush()
                known[result["job"]] = result
                if n % 50 == 0 or n == len(missing):
                    log(f"{path.name}: {n}/{len(missing)} jobs in {time.monotonic() - start:.0f} s")

        if missing and workers > 1:
            # Inherited by the workers, so that no numerical library starts threads of its own.
            before = {name: os.environ.get(name) for name in ("OMP_NUM_THREADS", "MKL_NUM_THREADS")}
            os.environ.update(dict.fromkeys(before, "1"))
            try:
                context = multiprocessing.get_context("spawn")
                with context.Pool(workers, _start_worker, (setup, dict(tiers), share)) as pool:
                    collect(pool.imap_unordered(_run_job, missing))
            finally:
                for name, value in before.items():
                    os.environ.pop(name) if value is None else os.environ.update({name: value})
        elif missing:
            worker = _Worker(setup, tiers, share)
            torch = sys.modules.get("torch")
            threads = torch.get_num_threads() if torch else 0
            try:
                collect(map(worker.run, missing))
            finally:
                worker.checker.server.close()
                if torch:
                    torch.set_num_threads(threads)
    return [known[job.id] for job in jobs]


def rows_of(results: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [row for result in results for row in result["rows"]]


# Tuning


def tune(results: Iterable[Mapping[str, Any]], method: str) -> dict[str, Any]:
    """Applies the rule of the protocol to the validation rows of one method."""
    scores: dict[float, list[int]] = {}
    for row in rows_of(results):
        if row["method"] == method:
            entry = scores.setdefault(row["value"], [0, 0, 0])
            entry[0] += row["solved"]
            entry[1] += row["solved"] and row["calls"] <= 64
            entry[2] += 1
    best = max(sorted(scores), key=lambda v: scores[v][:2])
    return {
        "value": best,
        "solved_256": {str(v): s[0] for v, s in sorted(scores.items())},
        "solved_64": {str(v): s[1] for v, s in sorted(scores.items())},
        "n": scores[best][2],
    }


# Lock of the test tiers


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path: Path, value: Any) -> None:
    """Replaces the file in one step, so that an interruption leaves the old or the new content."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=1) + "\n", encoding="utf-8")
    temporary.replace(path)


def _git(*args: str, cwd: Path = Path(__file__).parent) -> str | None:
    run = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)
    return run.stdout.strip() if run.returncode == 0 else None


def commit_of(root: Path) -> dict[str, Any] | None:
    """Commit and time at which `prereg.json` was last changed, or None if the directory has uncommitted changes."""
    root = Path(root).resolve()
    state = _git("status", "--porcelain", "--ignored", "--", str(root), cwd=root)
    if state is None:
        return None
    # The record of test runs grows after the commit by design.
    if any(Path(line[3:]).name != "test_runs.jsonl" for line in state.splitlines()):
        return None
    last = _git("log", "-1", "--format=%H %cI", "--", str(root / "prereg.json"), cwd=root)
    if not last:
        return None
    commit, when = last.split(" ", 1)
    return {"commit": commit, "time": when}


def write_prereg(root: Path, tiers: Tiers, extra: Mapping[str, Any]) -> dict[str, Any]:
    """Writes `prereg.json` for tiers that `prover_check.freeze` has written. Refuses to replace one."""
    path = Path(root) / "prereg.json"
    if path.exists():
        raise LockError(f"{path} exists; a registered protocol does not change")
    manifest = read_manifest(root)
    prereg = {
        "format": 1,
        "protocol": protocol(),
        "tiers": {
            name: {
                "theories": len(part),
                "theorems": len(_ids(tiers, name)),
                "sha256": manifest[f"frozen/{name}.jsonl"],
            }
            for name, part in sorted(tiers.items())
        },
        "manifest_sha256": sha256(Path(root) / "MANIFEST.sha256"),
        "timed_subset": timed_subset(tiers),
        **extra,
    }
    write_json(path, prereg)
    return prereg


def read_prereg(root: Path) -> tuple[dict[str, Any], dict[str, tuple[Theory, ...]]]:
    """The registered protocol and the tiers, after comparing both with the code and the files."""
    path = Path(root) / "prereg.json"
    if not path.exists():
        raise LockError(f"{path} is missing")
    prereg = json.loads(path.read_text(encoding="utf-8"))
    # Through JSON, so that tuples and lists compare equal.
    now = json.loads(json.dumps(protocol()))
    if prereg["protocol"] != now:
        changed = sorted(k for k in {*now, *prereg["protocol"]} if now.get(k) != prereg["protocol"].get(k))
        raise LockError(f"the code differs from the registered protocol in {', '.join(changed)}")
    if prereg["manifest_sha256"] != sha256(Path(root) / "MANIFEST.sha256"):
        raise LockError("MANIFEST.sha256 differs from the registered one")
    try:
        tiers = load_frozen(root)
    except CheckError as e:
        raise LockError(str(e)) from None
    manifest = read_manifest(root)
    if {name: entry["sha256"] for name, entry in prereg["tiers"].items()} != {
        name: manifest[f"frozen/{name}.jsonl"] for name in tiers
    }:
        raise LockError("the tiers differ from the registered ones")
    if prereg["timed_subset"] != timed_subset(tiers):
        raise LockError("the timed subset differs from the registered one")
    return prereg, tiers


FROZEN_FILES = ("corpus/meta.json", "symbolic.json", "checkpoints.json", "tuning.json")


def write_frozen(run: Path, root: Path, checkpoints: Sequence[Path], config: Path, **extra: Any) -> dict[str, Any]:
    """Records the hashes of all inputs of the test. Paths are relative to the run directory."""
    run = Path(run).resolve()
    if (run / "frozen.json").exists():
        raise LockError(f"{run / 'frozen.json'} exists")
    files = [run / name for name in FROZEN_FILES] + [Path(p).resolve() for p in checkpoints]
    frozen = {
        "format": 1,
        "prereg_sha256": sha256(Path(root) / "prereg.json"),
        "config_sha256": sha256(config),
        "files": {str(p.relative_to(run)): sha256(p) for p in files},
        "checkpoints": [str(Path(p).resolve().relative_to(run)) for p in checkpoints],
        "tuned": {m: v["value"] for m, v in json.loads((run / "tuning.json").read_text())["methods"].items()},
        **extra,
    }
    write_json(run / "frozen.json", frozen)
    return frozen


def held_out(tiers: Tiers) -> HeldOut:
    """What the training data must not contain: the statements of all tiers, the shapes of tier B, and the functions of
    the tiers that withhold definitions."""
    statements, shapes, skeletons, behaviours = set(), set(), set(), set()
    for tier, part in tiers.items():
        for theory in part:
            canon = keys.skeletons(theory.funs)
            statements |= {keys.statement_key(t, canon) for t in theory.theorems}
            if tier == "B_shape":
                shapes |= {keys.shape(t, theory.funs) for t in theory.theorems}
            elif tier != "A_theorem":
                skeletons |= {k.skeleton for k in canon.values()}
                behaviours |= set(keys.behaviours(theory.funs).values())
    return HeldOut(frozenset(statements), frozenset(shapes), frozenset(skeletons), frozenset(behaviours))


def load_setup(run: Path, frozen: Mapping[str, Any]) -> Setup:
    symbolic = json.loads((Path(run) / "symbolic.json").read_text(encoding="utf-8"))
    return Setup(
        counts=symbolic["counts"],
        linear=symbolic["linear"],
        tuned=frozen["tuned"],
        checkpoints=tuple(str((Path(run) / p).resolve()) for p in frozen["checkpoints"]),
        network=frozen["network"],
    )


def unlock(run: Path, root: Path = DEFAULT_ROOT, require_commit: bool = True) -> tuple[Setup, dict, dict, Tiers]:
    """Compares every hash. Returns the policies, `prereg.json`, `frozen.json` and the tiers, or raises `LockError`."""
    run = Path(run)
    prereg, tiers = read_prereg(root)
    if require_commit and commit_of(root) is None:
        raise LockError(f"{root} is not committed; the protocol has to be in the history before the test")
    if not (run / "frozen.json").exists():
        raise LockError(f"{run / 'frozen.json'} is missing")
    frozen = json.loads((run / "frozen.json").read_text(encoding="utf-8"))
    if frozen["prereg_sha256"] != sha256(Path(root) / "prereg.json"):
        raise LockError("frozen.json belongs to another prereg.json")
    if not frozen["checkpoints"]:
        raise LockError("no checkpoint is frozen")
    for name, digest in frozen["files"].items():
        if not (run / name).exists() or sha256(run / name) != digest:
            raise LockError(f"{name} is missing or differs from frozen.json")
    if set(frozen["files"]) != {*FROZEN_FILES, *frozen["checkpoints"]}:
        raise LockError("frozen.json does not cover all inputs")
    network = importlib.import_module(frozen["network"])
    for path in frozen["checkpoints"]:
        try:
            network.require_unseen(run / path, tiers)
        except HeldOutLeakError as e:
            raise LockError(f"{path}: {e}") from None
    return load_setup(run, frozen), prereg, frozen, tiers


def run_test(
    run: Path,
    root: Path = DEFAULT_ROOT,
    workers: int = 1,
    require_commit: bool = True,
    log: Callable[[str], Any] = print,
    repeat: bool = False,
) -> Path:
    """One run on the test tiers. An interrupted run with the same inputs is continued and counted once.

    A second run on the same tiers is refused without `repeat`: it can check a result, but it is not a new test.
    """
    setup, prereg, _, tiers = unlock(run, root, require_commit)
    fingerprint = sha256(Path(run) / "frozen.json")
    path = Path(run) / "test" / "jobs.jsonl"
    if not path.exists():
        runs = Path(root) / "test_runs.jsonl"
        if not repeat and runs.exists() and runs.read_text(encoding="utf-8").strip():
            raise LockError(f"{runs} records an earlier run on these tiers; a repetition needs --repeat-test")
        entry = {"started": now_utc(), "frozen_sha256": fingerprint, "commit": _git("rev-parse", "HEAD")}
        with runs.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    run_jobs(test_jobs(tiers, setup, prereg["timed_subset"]), setup, tiers, path, fingerprint, workers, True, log)
    return path


def read_results(path: Path) -> list[dict[str, Any]]:
    with Path(path).open(encoding="utf-8") as f:
        next(f)
        return [json.loads(line) for line in f]


def audited_steps(results: Iterable[Mapping[str, Any]]) -> tuple[list[list[Any]], int]:
    """The 500 steps with the smallest random numbers, and the number of steps that all searches executed."""
    steps, executed = [], 0
    for result in results:
        steps += result["steps"]
        executed += result["executed"]
    return sorted(steps)[: stats.STEPS_AUDITED], executed


def check_steps(steps: Iterable[Sequence[Any]], tiers: Tiers) -> dict[str, Any]:
    """Sends the audited steps to the proof server."""
    theories = {theory.id: theory for part in tiers.values() for theory in part}
    counts = {"steps_accepted": 0, "steps_rejected": 0, "steps_unanswered": 0}
    kinds: dict[str, int] = defaultdict(int)
    rejected = []
    with LeanServer() as server:
        checker = _Checker(server, theories)
        for _, method, theorem, kind, source in steps:
            theory = theorem.split(".")[0]
            result = checker.check(theory, f"{theory}.s0_1", "", source)
            kinds[kind] += 1
            counts["steps_accepted" if result.ok else "steps_unanswered" if result.failed else "steps_rejected"] += 1
            if not result.ok:
                rejected.append({"theorem": theorem, "method": method, "why": result.why[:400], "source": source})
    return {**counts, "steps_by_kind": dict(sorted(kinds.items())), "steps_not_accepted": rejected}


# Provenance


def now_utc() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _version(command: Sequence[str]) -> str | None:
    try:
        return subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip().splitlines()[0]
    except (OSError, subprocess.CalledProcessError, IndexError):
        return None


def provenance() -> dict[str, Any]:
    """Commit, versions, processor and load of the machine."""
    from .lean_server import LeanError, toolchain

    try:
        lean = _version([str(toolchain() / "bin" / "lean"), "--version"])
    except LeanError:
        lean = None
    cpu = platform.processor()
    info = Path("/proc/cpuinfo")
    if info.exists():
        names = [
            line.split(":", 1)[1].strip() for line in info.read_text().splitlines() if line.startswith("model name")
        ]
        cpu = names[0] if names else cpu
    torch = sys.modules.get("torch")
    changes = _git("status", "--porcelain", "--untracked-files=no")
    return {
        "time": now_utc(),
        "commit": _git("rev-parse", "HEAD"),
        "uncommitted_changes": None if changes is None else bool(changes),
        "python": platform.python_version(),
        "torch": torch.__version__ if torch else None,
        "lean": lean,
        "platform": platform.platform(),
        "cpu": cpu,
        "cores": os.cpu_count(),
        "load_average": [round(x, 2) for x in os.getloadavg()],
    }


# Report


class Table:
    """Solved theorems by tier, setting and method, as means over seeds.

    A proof counts only if the proof server and the final check accepted it.
    """

    def __init__(self, rows: Iterable[Mapping[str, Any]], accepted: Callable[[str], bool]) -> None:
        self.order: dict[str, list[str]] = {}
        self._solved: dict[tuple[str, str, str], dict[str, dict[int, float]]] = {}
        for row in rows:
            tier, t = row["tier"], row["theorem"]
            self.order.setdefault(tier, [])
            ok = row["solved"] and accepted(row["script"])
            # The place in the sequence of calls or seconds at which the proof was complete.
            at = (row["calls"] if row["setting"] == "calls" else row["seconds"]) if ok else math.inf
            per_seed = self._solved.setdefault((tier, row["setting"], row["method"]), {}).setdefault(t, {})
            per_seed[row["seed"]] = at
        self.order = {tier: [] for tier in sorted(self.order)}
        for tier in self.order:
            seen = {t for (place, _, _), found in self._solved.items() if place == tier for t in found}
            self.order[tier] = sorted(seen, key=lambda t: tuple(int(x) for x in t[1:].split(".s")))

    def methods(self, tier: str, budget: str) -> list[str]:
        setting = "4s" if budget == "4s" else "calls"
        return sorted(m for (place, s, m) in self._solved if place == tier and s == setting)

    def places(self, tier: str, setting: str, method: str) -> dict[str, dict[int, float]]:
        return self._solved[tier, setting, method]

    def solved(self, tier: str, budget: str, method: str) -> dict[str, float]:
        """Share of seeds that solve each theorem within a budget: "4s" or a number of calls."""
        limit = math.inf if budget == "4s" else int(budget) + 0.5
        found = self._solved[tier, "4s" if budget == "4s" else "calls", method]
        return {t: sum(at < limit for at in seeds.values()) / len(seeds) for t, seeds in found.items()}


BUDGETS = (*map(str, CALLS), "4s")
STRATA = ("with_lemmas", "without_lemmas")


def _rate(solved: Mapping[str, float]) -> dict[str, float]:
    return stats.rate(list(solved.values()), [t.split(".")[0] for t in solved])


def _compare(table: Table, tier: str, first: tuple[str, str], second: tuple[str, str]) -> dict[str, Any] | None:
    """`first - second`, each given as (budget, method), on the theorems that both were run on."""
    a, b = table.solved(tier, *first), table.solved(tier, *second)
    common = [t for t in table.order[tier] if t in a and t in b]
    if not common:
        return None
    primary = tier == stats.PRIMARY_TIER and first[0] in ("64", "256") and second[1] in stats.G3_BASELINES
    x, y = [a[t] for t in common], [b[t] for t in common]
    level = stats.PRIMARY_LEVEL if primary else stats.LEVEL
    entry = stats.paired_difference(x, y, [t.split(".")[0] for t in common], level)
    # The test needs one outcome per theorem. A mean over seeds counts as solved from one half on.
    entry["mcnemar"] = stats.mcnemar([v >= 0.5 for v in x], [v >= 0.5 for v in y])
    return entry


def tables(rows: Sequence[Mapping[str, Any]], accepted: Callable[[str], bool], tiers: Tiers) -> dict[str, Any]:
    """Rates with intervals, differences, and the outcome of every search, all computed from the rows."""
    table = Table(rows, accepted)
    lemmas = {t.id: bool(t.lemmas) for part in tiers.values() for theory in part for t in theory.theorems}
    rates: dict[str, Any] = {}
    strata: dict[str, Any] = {}
    comparisons: dict[str, Any] = {}
    outcomes: dict[str, Any] = {}
    exclusive: dict[str, Any] = {}
    for tier in table.order:
        rates[tier], strata[tier], comparisons[tier] = {}, {}, {}
        for budget in BUDGETS:
            found = {m: table.solved(tier, budget, m) for m in table.methods(tier, budget)}
            if not found:
                continue
            rates[tier][budget] = {m: _rate(s) for m, s in found.items()}
            strata[tier][budget] = {}
            for name, wanted in zip(STRATA, (True, False)):
                part = {m: {t: v for t, v in s.items() if lemmas[t] == wanted} for m, s in found.items()}
                strata[tier][budget][name] = {m: _rate(v) for m, v in part.items() if v}
            if budget in ("64", "256", "4s") and "neural" in found:
                others = {m: _compare(table, tier, (budget, "neural"), (budget, m)) for m in found if m != "neural"}
                comparisons[tier][budget] = {m: entry for m, entry in others.items() if entry is not None}
        if "ind_grind" in rates[tier].get("4s", {}) and "neural" in rates[tier].get("256", {}):
            # Different resources: 256 steps against 4 seconds.
            comparisons[tier]["256 calls against 4s"] = {
                "ind_grind": _compare(table, tier, ("256", "neural"), ("4s", "ind_grind"))
            }
        outcomes[tier] = _outcomes(table, tier)
        exclusive[tier] = _exclusive(table, tier)
    return {
        "rates": rates,
        "by_lemmas": strata,
        "comparisons": comparisons,
        "exclusive": exclusive,
        "outcomes": outcomes,
    }


def _outcomes(table: Table, tier: str) -> dict[str, Any]:
    """For each search the calls or seconds after which it had a proof, None if it had none, in theorem order."""
    out: dict[str, Any] = {"theorems": table.order[tier], "calls": {}, "4s": {}}
    for setting in ("calls", "4s"):
        for method in table.methods(tier, "256" if setting == "calls" else "4s"):
            found = table.places(tier, setting, method)
            for seed in sorted({s for seeds in found.values() for s in seeds}):
                name = method if seed == 0 else f"{method} #{seed}"
                places = [found.get(t, {}).get(seed, "not run") for t in table.order[tier]]
                out[setting][name] = [None if p == math.inf else p for p in places]
    return out


def compact(outcomes: Mapping[str, Any]) -> dict[str, Any]:
    """The same outcomes with each list as one line of text, "-" for no proof. A report stays readable that way."""
    out: dict[str, Any] = {"theorems": " ".join(outcomes["theorems"])}
    for setting in ("calls", "4s"):
        out[setting] = {
            name: " ".join("-" if p is None else "x" if p == "not run" else str(p) for p in places)
            for name, places in outcomes[setting].items()
        }
    return out


def _exclusive(table: Table, tier: str) -> dict[str, Any]:
    """Theorems that only one side proves: network and symbolic policies at 256 calls, automation at 4 s."""
    groups: dict[str, set[str]] = {}
    for method in table.methods(tier, "256"):
        if method not in ABLATIONS:
            groups[method] = {t for t, v in table.solved(tier, "256", method).items() if v > 0}
    for method in table.methods(tier, "4s"):
        if method in AUTO_METHODS:
            groups[method] = {t for t, v in table.solved(tier, "4s", method).items() if v > 0}
    union = set().union(*groups.values())
    only = {
        m: sorted(groups[m] - set().union(*(g for other, g in groups.items() if other != m)))
        for m in ("neural", "ind_grind")
        if m in groups
    }
    return {"n": len(table.order[tier]), "solved_by_any": len(union), "only": only}


def soundness(
    rows: Sequence[Mapping[str, Any]], accepted: Callable[[str], bool], steps: Mapping[str, Any], false_items: int
) -> dict[str, Any]:
    """Numbers of gate G0. A mismatch is a closed search or automation script that Lean refused."""
    closed = [r for r in rows if r["closed"]]
    counted = [r for r in closed if r["solved"]]
    return {
        "closed": len(closed),
        "mismatches": sum(r["verdict"] == "rejected" for r in closed),
        "unanswered": sum(r["verdict"] == "no answer" for r in rows),
        "counted": len(counted),
        "accepted": sum(accepted(r["script"]) for r in counted),
        "distinct_proofs": len({r["script"] for r in counted}),
        "false_items": false_items,
        "false_closed": sum(r["tier"] == "F_false" for r in closed),
        "false_solved": sum(r["tier"] == "F_false" for r in counted),
        "truncated_states": sum(r["truncated"] for r in rows),
        **steps,
    }


def format_table(report: Mapping[str, Any]) -> str:
    """The rates as text: tier, budget, then one line per method."""
    lines = []
    for tier, budgets in report["rates"].items():
        for budget, methods in budgets.items():
            if budget not in ("64", "256", "4s"):
                continue
            lines.append(f"{tier}, {budget if budget == '4s' else budget + ' calls'}")
            for method, r in sorted(methods.items(), key=lambda x: (-x[1]["rate"], x[0])):
                span = f"[{100 * r['low']:.1f}, {100 * r['high']:.1f}]"
                lines.append(f"  {method:20s} {100 * r['rate']:5.1f}%  {span:14s} n={r['n']}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--run", type=Path, required=True, help="directory of a pipeline run")
    parser.add_argument("--tier", choices=("val", "test"), default="val")
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="directory with prereg.json and the tiers")
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args(argv)
    if args.tier == "test":
        try:
            path = run_test(args.run, args.root, args.workers)
        except LockError as e:
            print(f"locked: {e}", file=sys.stderr)
            return 2
        print(f"rows written to {path}; `pipeline` checks the proofs and writes the report")
        return 0

    frozen = json.loads((args.run / "frozen.json").read_text(encoding="utf-8"))
    setup = load_setup(args.run, frozen)
    tiers = {"val_defs": load_theories(args.run / "corpus", "val_defs")}
    jobs = [j for m in ("neural", *SYMBOLIC) for s in seeds_of(m, setup) for j in call_jobs(tiers, "val_defs", m, s)]
    path = args.run / "validation" / "tuned.jsonl"
    results = run_jobs(jobs, setup, tiers, path, sha256(args.run / "frozen.json"), args.workers)
    print(format_table(tables(rows_of(results), bool, tiers)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
