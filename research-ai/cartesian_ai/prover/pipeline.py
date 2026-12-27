"""The whole experiment in stages, each of which can be continued after an interruption.

    python -m cartesian_ai.prover.pipeline --profile cpu --out RUN_DIR

    build      compile the proof server
    calibrate  measure all rates on a small corpus, print a projection, fix the sizes
    data       corpus, leakage audit, symbolic policies, gate G2; writes the tiers and `prereg.json` if there are none
    train      train the network, once per seed and size, with rounds of expert iteration if the profile has them
    tune       choose the value of the network's parameter, and its size, on validation
    freeze     record the hashes of everything that is measured
    test       one run on the test tiers
    check      final check of all proofs, audit of single steps
    report     tables, gates and the claim

The protocol has to be in the history of the repository before the network is trained. If `data` has written a new
`prereg.json`, the pipeline therefore stops with status 3 until the directory is committed. Later runs, on any machine,
rebuild the corpus from its seed and compare the tiers with the registered ones.

`--profile ci` runs all stages at a tiny scale. It shows that the parts fit together and makes no claim.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import random
import shutil
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import partial
from itertools import pairwise
from pathlib import Path
from typing import Any

from ..train import load_config
from . import keys, prover_bench, prover_check, prover_data, stats
from .engine import initial_goal
from .lean_server import AXIOMA_DIR, lean_environment
from .policy import fit_frequency, fit_linear
from .prover_bench import LockError, Setup, call_jobs, rows_of, run_jobs, seeds_of, sha256, tune, write_json
from .prover_data import CorpusConfig, load_theories
from .search import State
from .terms import Theorem, Theory, evaluate, parse
from .theories import arities, goal_from_json, goal_to_json, theory_to_json

REPO = Path(__file__).resolve().parents[3]
CONFIGS = REPO / "research-ai" / "configs"
RESULTS = REPO / "benchmarks" / "results"

STAGES = ("build", "calibrate", "data", "train", "tune", "freeze", "test", "check", "report")
FROZEN_TIERS = ("A_theorem", "B_shape", "C_defs", "F_false")  # tiers that come from the corpus; `D_tip` is added

TRAIN_SECONDS = 1080.0
MIN_STEPS, MAX_STEPS = 600, 3000
MIN_THEORIES = 1000
LINEAR_STATES = 20_000  # of each kind: solved and not solved


class Pause(RuntimeError):
    """The pipeline cannot go on until the user has done something."""


@dataclass(frozen=True)
class Profile:
    """`root` holds the registered protocol and the tiers; None places them in the run directory."""

    name: str
    config: str
    root: Path | None
    corpus: Mapping[str, Any] = field(default_factory=dict)  # changes of the section `data` of the configuration
    sizes: tuple[str, ...] = ("",)  # sizes of the network, if the configuration has several
    minutes: float | None = None  # limit of the projection
    expert_rounds: int = 0
    calibrate: bool = True
    external: bool = True  # False: other theories stand in for the external problems
    result: str = ""


PROFILES = {
    # Nothing of the real test is used here: the seed is another one, and tier D holds validation theorems.
    "ci": Profile("ci", "prover_ci.yaml", None, {"seed": 9000}, calibrate=False, external=False),
    "cpu": Profile(
        "cpu", "prover_cpu_1m.yaml", prover_check.DEFAULT_ROOT, {"seed": 2026}, minutes=300, result="prover_cpu_1m.json"
    ),
    "l4": Profile(
        "l4",
        "prover_l4.yaml",
        REPO / "benchmarks" / "prover_l4",
        {"seed": 2027},
        sizes=("small", "medium", "large"),
        expert_rounds=3,
        result="prover_l4.json",
    ),
}


class Trainer:
    """The calls that the pipeline makes to the code that trains the network. Tests replace it."""

    network = prover_bench.NETWORK

    def __init__(self, config: Path) -> None:
        self.config = config
        self.settings = load_config(config)

    def corpus(self) -> dict[str, Any]:
        """Fields of `CorpusConfig` given in the configuration."""
        return dict(self.settings.get("data", {}))

    def steps(self) -> int | None:
        """The number of steps, or None if it follows from the measured rate."""
        return self.settings.get("training", {}).get("steps")

    def _train(self, corpus: Path, out: Path, size: str, stop_after: int | None = None, **changes: Any) -> dict:
        from . import train_prover

        settings = {**self.settings, "seed": changes.pop("seed", 0)}
        settings["training"] = {**self.settings.get("training", {}), **changes}
        return train_prover.train(settings, corpus, out, size or None, stop_after, partial(print, flush=True))

    def trial(self, corpus: Path, out: Path, size: str) -> tuple[Path, float]:
        """A checkpoint after one step, and the measured number of steps per second."""
        summary = self._train(corpus, out, size, 1, checkpoint_steps=1, steps=None)
        return out / "best.pt", summary["schedule"]["measured steps per second"]

    def train(self, corpus: Path, out: Path, seed: int, steps: int, size: str) -> Path:
        """Trains or continues in `out` and returns the checkpoint with the least validation loss."""
        summary = self._train(corpus, out, size, seed=seed, steps=steps)
        if summary["step"] < steps:
            raise Pause(f"training stopped at step {summary['step']} of {steps}; the same command continues it")
        return out / "best.pt"


@dataclass
class Run:
    """One run directory."""

    profile: Profile
    out: Path
    trainer: Trainer
    workers: int
    seeds: int = 1
    allow_uncommitted: bool = False
    log: Callable[[str], Any] = print
    repeat_test: bool = False

    @property
    def root(self) -> Path:
        return self.profile.root or self.out / "prover_v1"

    @property
    def require_commit(self) -> bool:
        return self.profile.root is not None and not self.allow_uncommitted

    @property
    def corpus(self) -> Path:
        return self.out / "corpus"

    def read(self, name: str) -> Any:
        return json.loads((self.out / name).read_text(encoding="utf-8"))

    def state(self) -> dict[str, Any]:
        return self.read("state.json") if (self.out / "state.json").exists() else {}


# Build and calibration


def stage_build(run: Run) -> dict[str, Any]:
    result = subprocess.run(
        ["lake", "build", "Prover", "axioma-prover"],
        cwd=AXIOMA_DIR,
        env=lean_environment(),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"lake build failed:\n{result.stdout[-2000:]}{result.stderr[-2000:]}")
    return {}


def corpus_config(run: Run, theories: int | None = None) -> CorpusConfig:
    """The registered configuration if there is one, otherwise that of the profile."""
    prereg = run.root / "prereg.json"
    if prereg.exists():
        return CorpusConfig.from_mapping(json.loads(prereg.read_text(encoding="utf-8"))["corpus_config"])
    cfg = CorpusConfig.from_mapping({**run.trainer.corpus(), **run.profile.corpus})
    return cfg if theories is None else replace(cfg, train_theories=theories)


def clamp_steps(rate: float) -> int:
    """Number of training steps for a rate in batches per second."""
    return round(min(max(rate * TRAIN_SECONDS, MIN_STEPS), MAX_STEPS))


def data_seconds(took: Mapping[str, float], small: CorpusConfig, cfg: CorpusConfig) -> float:
    """Time to build `cfg`, from the times that `prover_data.build_corpus` reports for `small`.

    The number of theories that are sampled or searched for lemmas includes the reserves of that function. The start of
    the workers takes the same time for every size.
    """

    def sampled(c: CorpusConfig) -> int:
        return sum(n + n // 2 + 2 for n in (c.val_theories, c.test_theories))

    def searched(c: CorpusConfig) -> int:
        return sampled(c) + 2 * (c.a_items + c.b_items)

    training = took["training theories"] + took["statement tiers"] + took["teacher"]
    return (
        took["start of the workers"]
        + training * cfg.train_theories / small.train_theories
        + took["validation and test theories"] * sampled(cfg) / sampled(small)
        + took["lemmas of the evaluation tiers"] * searched(cfg) / searched(small)
    )


def fit_projection(
    seconds: Callable[[int, int], float], theories: int, steps: int, limit: float, fixed_theories: bool
) -> tuple[int, int]:
    """Smaller sizes until the projection is within the limit: first fewer training theories, then fewer steps."""
    while seconds(theories, steps) > limit and not fixed_theories and theories > MIN_THEORIES:
        theories = max(MIN_THEORIES, theories - 250)
    while seconds(theories, steps) > limit and steps > MIN_STEPS:
        steps = max(MIN_STEPS, steps - 100)
    return theories, steps


def stage_calibrate(run: Run) -> dict[str, Any]:
    """Runs every part once on a small corpus with another seed and scales the times to the sizes of the profile."""
    cfg = corpus_config(run)
    if not run.profile.calibrate:
        write_json(run.out / "calibration.json", {"train_theories": cfg.train_theories, "steps": run.trainer.steps()})
        return {}
    place = run.out / "calibration"
    shutil.rmtree(place, ignore_errors=True)
    small = replace(
        cfg, seed=cfg.seed + 1000, train_theories=40 * run.workers, val_theories=12, test_theories=6,
        a_items=0, b_items=0, false_items=2,
    )  # fmt: skip
    meta = prover_data.build_corpus(small, place / "corpus", run.workers, log=lambda _: None)
    start = time.monotonic()
    symbolic = fit_symbolic(place / "corpus", cfg.seed)
    fit = (time.monotonic() - start) / small.train_theories
    # Fitting reads at most a fixed number of states, but the shards are read completely.
    size = run.profile.sizes[0]
    checkpoint, rate = run.trainer.trial(place / "corpus", place / "net", size)
    given = run.trainer.steps()
    steps = clamp_steps(rate) if given is None else given

    # Only validation theorems are searched: test functions are simple and recur under every seed.
    tiers = {t: load_theories(place / "corpus", t) for t in ("val_defs", "F_false")} | {"C_defs": (), "D_tip": ()}
    setup = Setup(symbolic["counts"], symbolic["linear"], dict.fromkeys(prover_bench.TUNING, 0.1), (str(checkpoint),), run.trainer.network)  # fmt: skip
    per_call: dict[str, float] = {}
    results = []
    ids = [t.id for theory in tiers["val_defs"] for t in theory.theorems]

    def per_theorem(setting: str, methods: tuple[str, ...], chosen: Sequence[str]) -> float:
        """Seconds for one more theorem: the start of the workers is measured on one theorem each and subtracted."""
        n = run.workers
        jobs = [prover_bench.Job(setting, "val_defs", methods, tuple(chosen[i::n])) for i in range(n)]
        if setting == "4s":  # one theorem at a time
            jobs = [prover_bench.Job(setting, "val_defs", methods, (t,)) for t in chosen]
        few = [prover_bench.Job(setting, "val_defs", methods, (t,)) for t in chosen[:n]]
        name = f"{setting}-{methods[0]}"
        _, start = _timed(run, few, setup, tiers, place / f"{name}-start.jsonl")
        done, seconds = _timed(run, jobs, setup, tiers, place / f"{name}.jsonl")
        results.extend(done)
        # On a busy machine the first run can take longer than the second.
        return max(seconds - start, 0.1 * seconds) / (len(chosen) - n)

    for method in ("size", "linear", "neural"):
        per_call[method] = per_theorem("calls", (method,), ids)
    per_auto = per_theorem("4s", prover_bench.AUTO_METHODS, ids[: 4 * run.workers])

    prover_check.freeze(tiers, place / "root")
    theorems = {t.id: t for part in tiers.values() for theory in part for t in theory.theorems}
    proofs = {key: value for r in results for key, value in r["proofs"].items()}
    start = time.monotonic()
    prover_check.check_proofs(
        [(theorems[t], script) for t, script in proofs.values()],
        place / "check",
        0,
        root=place / "root",
        jobs=run.workers,
    )
    per_proof = (time.monotonic() - start) / max(1, len(proofs))

    n_eval = cfg.per_eval_theory * cfg.test_theories + 70 + cfg.false_items
    n_calls = n_eval + cfg.a_items + cfg.b_items
    n_val = cfg.per_eval_theory * cfg.val_theories
    symbolic_runs = len(prover_bench.UNIFORM_SEEDS) + 4
    part = {
        "tune": n_val * (12 * per_call["size"] + 5 * per_call["linear"] + 5 * run.seeds * per_call["neural"]),
        "test, calls": n_calls
        * (symbolic_runs * per_call["size"] + per_call["linear"] + run.seeds * per_call["neural"])
        + 3 * n_eval * per_call["neural"],
        # Searches that stay open use the whole limit, so this is an upper bound for the searches.
        "test, 4 s": prover_bench.TIMED_THEOREMS * 3 * prover_bench.TIME_LIMIT_S / run.workers + n_eval * per_auto,
        # Without identical scripts, about 60% of all searches end with a proof.
        "check": 0.6 * n_calls * 12 * per_proof / 2 + 120,
    }

    def parts(theories: int, count: int) -> dict[str, float]:
        data = data_seconds(meta["seconds"], small, replace(cfg, train_theories=theories)) + theories * fit
        training = len(run.profile.sizes) * run.seeds * count / rate
        return {"data": data, "train": training, **part}

    fixed = (run.root / "prereg.json").exists()
    theories = cfg.train_theories
    limit = 60 * run.profile.minutes if run.profile.minutes else float("inf")
    if given is None:
        theories, steps = fit_projection(lambda t, s: sum(parts(t, s).values()), theories, steps, limit, fixed)
    projection = {k: round(v / 60, 1) for k, v in parts(theories, steps).items()}
    total = round(sum(projection.values()), 1)
    result = {
        "train_theories": theories,
        "steps": steps,
        "batches_per_second": rate,
        "seconds_per_theorem": {**per_call, "automation": per_auto},
        "seconds_of_small_corpus": meta["seconds"],
        "projection_minutes": projection,
        "projection_total_minutes": total,
        "load_average": list(os.getloadavg()),
    }
    write_json(run.out / "calibration.json", result)
    run.log(f"projection in minutes: {projection}, total {total}")
    run.log(f"training theories {theories}, training steps {result['steps']}, load average {os.getloadavg()[0]:.1f}")
    if total * 60 > limit:
        run.log(f"the projection exceeds {run.profile.minutes} minutes; tiers, baselines and checks are not reduced")
    return {"projection_total_minutes": total}


def _timed(run: Run, jobs: Sequence[Any], setup: Setup, tiers: Any, path: Path) -> tuple[list[dict[str, Any]], float]:
    start = time.monotonic()
    done = run_jobs(jobs, setup, tiers, path, "calibration", run.workers)
    return done, time.monotonic() - start


# Data


def fit_symbolic(corpus: Path, seed: int = 0) -> dict[str, Any]:
    """Frequencies from all solved training states; the linear model from equal numbers of solved and open ones."""
    solved: list[tuple[State, Sequence[int], int | None]] = []
    failed: list[tuple[State, Sequence[int], int | None]] = []
    for state, record in prover_data.load_states(corpus, "train"):
        (failed if record["size"] is None else solved).append((state, record["good"], record["size"]))
    counts = fit_frequency((state, good) for state, good, _ in solved)
    rng = random.Random(f"linear {seed}")
    rng.shuffle(solved)
    rng.shuffle(failed)
    n = min(LINEAR_STATES, len(solved))
    linear = fit_linear(solved[:n] + failed[:n], counts, seed=seed)
    return {"counts": counts, "linear": linear}


def tune_methods(
    run: Run, setup: Setup, tiers: Mapping[str, Sequence[Theory]], methods: Sequence[str], path: Path, fingerprint: str
) -> dict[str, Any]:
    """Validation results of every tuned value, summed over the seeds of the network."""
    jobs = [
        job
        for method in methods
        for value in prover_bench.TUNING[method]
        for seed in seeds_of(method, setup)
        for job in call_jobs(tiers, "val_defs", method, seed, value)
    ]
    results = run_jobs(jobs, setup, tiers, path, fingerprint, run.workers, log=run.log)
    return {method: tune(results, method) for method in methods}


def stage_data(run: Run) -> dict[str, Any]:
    cfg = corpus_config(run, run.read("calibration.json")["train_theories"])
    if not run.corpus.exists():
        unfinished = run.out / "corpus.part"
        shutil.rmtree(unfinished, ignore_errors=True)
        prover_data.build_corpus(cfg, unfinished, run.workers, log=run.log)
        unfinished.rename(run.corpus)
    leaks = prover_data.require_clean(run.corpus)
    run.log(f"leakage audit: {leaks}")

    if not (run.out / "symbolic.json").exists():
        write_json(run.out / "symbolic.json", fit_symbolic(run.corpus, cfg.seed))
    symbolic = run.read("symbolic.json")
    setup = Setup(symbolic["counts"], symbolic["linear"])
    validation = {"val_defs": load_theories(run.corpus, "val_defs")}
    fingerprint = sha256(run.out / "symbolic.json")
    tuned = tune_methods(
        run, setup, validation, ("size", "freq_size", "linear"), run.out / "validation" / "symbolic.jsonl", fingerprint
    )
    jobs = [j for m in ("uniform", "bfs", "freq") for s in seeds_of(m, setup) for j in call_jobs(validation, "val_defs", m, s)]  # fmt: skip
    rows = rows_of(
        run_jobs(jobs, setup, validation, run.out / "validation" / "baselines.jsonl", fingerprint, run.workers)
    )
    rates = {
        m: sum(r["solved"] for r in rows if r["method"] == m) / sum(r["method"] == m for r in rows)
        for m in ("uniform", "bfs", "freq")
    }
    rates |= {m: tuned[m]["solved_256"][str(tuned[m]["value"])] / tuned[m]["n"] for m in tuned}
    n = sum(len(theory.theorems) for theory in validation["val_defs"])
    write_json(run.out / "headroom.json", {"n": n, **rates, "tuned": tuned})
    run.log("validation, 256 calls: " + ", ".join(f"{m} {r:.2f}" for m, r in rates.items()))

    headroom = stats.gates({"headroom": rates})["G2"]
    if not headroom["passed"] and run.profile.name != "ci":
        raise Pause(f"gate G2 failed: {headroom['condition']}. Adjust the generator and start a new run.")
    register(run, cfg)
    return {"leakage": leaks, "headroom": headroom["passed"]}


def corpus_tiers(run: Run) -> dict[str, list[Theory]]:
    from . import tip

    external = tip.theories() if run.profile.external else load_theories(run.corpus, "val_defs")
    return {t: load_theories(run.corpus, t) for t in FROZEN_TIERS} | {"D_tip": external}


def counterexamples(corpus: Path) -> dict[str, list[list[str]]]:
    lines = (Path(corpus) / "theories" / "F_false.jsonl").read_text(encoding="utf-8").splitlines()
    return {t: env for line in lines for t, env in json.loads(line)["counterexamples"].items()}


def is_refuted(t: Theorem, theory: Theory, env: Sequence[Sequence[str]]) -> bool:
    """Whether the stored values make the side condition true and the equation false."""
    values = {name: evaluate(parse(text, {}), {}, {}) for name, text in env}
    funs = {fd.name: fd for fd in theory.funs}
    if t.hyp is not None and evaluate(t.hyp[0], values, funs) != evaluate(t.hyp[1], values, funs):
        return False
    return evaluate(t.lhs, values, funs) != evaluate(t.rhs, values, funs)


def register(run: Run, cfg: CorpusConfig) -> None:
    """Writes the tiers and the protocol, or compares the corpus with those that are registered."""
    tiers = corpus_tiers(run)
    false = counterexamples(run.corpus)
    for theory in tiers["F_false"]:
        for t in theory.theorems:
            if not is_refuted(t, theory, false[t.id]):
                raise RuntimeError(f"the counterexample of {t.id} does not refute it")
    if (run.root / "prereg.json").exists():
        prereg, frozen = prover_bench.read_prereg(run.root)
        for name, theories in tiers.items():
            if [theory_to_json(x) for x in theories] != [theory_to_json(x) for x in frozen[name]]:
                raise LockError(f"the corpus does not reproduce the registered tier {name}")
        if prereg["counterexamples_sha256"] != sha256(run.root / "counterexamples.json"):
            raise LockError("counterexamples.json differs from the registered one")
        run.log(f"the tiers equal the registered ones in {run.root}")
        return
    # A manifest without a protocol is left over from an interrupted registration.
    (run.root / "MANIFEST.sha256").unlink(missing_ok=True)
    prover_check.freeze(tiers, run.root)
    write_json(run.root / "counterexamples.json", false)
    extra = {
        "profile": run.profile.name,
        "written": prover_bench.now_utc(),
        "corpus_config": dataclasses.asdict(cfg),
        "corpus_sha256": run.read("corpus/meta.json")["sha256"],
        "counterexamples_sha256": sha256(run.root / "counterexamples.json"),
        "network_config_sha256": sha256(run.trainer.config),
        "training_seeds": run.seeds,
        "validation_before_training": run.read("headroom.json"),
    }
    prover_bench.write_prereg(run.root, tiers, extra)
    run.log(f"the protocol and the tiers were written to {run.root}")


# Network


def stage_train(run: Run) -> dict[str, Any]:
    prover_bench.read_prereg(run.root)
    if run.require_commit and prover_bench.commit_of(run.root) is None:
        raise Pause(f"Commit {run.root} and start the pipeline again. The protocol must precede the training.")
    steps = run.read("calibration.json")["steps"]
    checkpoints: dict[str, list[str]] = {}
    for size in run.profile.sizes:
        for seed in range(run.seeds):
            place = run.out / "net" / (size or "default") / f"seed{seed}"
            corpus = run.corpus
            path = run.trainer.train(corpus, place / "round0", seed, steps, size)
            for number in range(1, run.profile.expert_rounds + 1):
                corpus = expert_round(run, corpus, path, place, number)
                path = run.trainer.train(corpus, place / f"round{number}", seed, steps, size)
            checkpoints.setdefault(size, []).append(str(Path(path).resolve().relative_to(run.out.resolve())))
    write_json(
        run.out / "checkpoints.json", {"started": prover_bench.now_utc(), "steps": steps, "by_size": checkpoints}
    )
    return {"steps": steps}


def expert_round(run: Run, corpus: Path, checkpoint: Path, place: Path, number: int) -> Path:
    """Training data extended by the searches of the network on training theorems that are still open.

    Everything else is as for the teacher: Lean checks the proofs, states that repeat an evaluation theorem are
    dropped, and the audit is repeated on the written files.
    """
    out = place / f"corpus{number}"
    if out.exists():
        return out
    theories = load_theories(corpus, "train")
    open_theorems = [t.id for t in _open_theorems(corpus, theories)]
    setup = Setup(tuned={"neural": 0.1}, checkpoints=(str(checkpoint),), network=run.trainer.network)
    width = prover_bench.JOB_THEOREMS
    jobs = [
        prover_bench.Job("expert", "train", ("neural",), tuple(open_theorems[i : i + width]))
        for i in range(0, len(open_theorems), width)
    ]
    path = place / f"expert{number}.jsonl"
    results = run_jobs(jobs, setup, {"train": theories}, path, sha256(checkpoint), run.workers, log=run.log)

    held = prover_data.held_out(corpus)
    functions = {theory.id: theory.funs for theory in theories}
    canon = {theory.id: keys.skeletons(theory.funs) for theory in theories}
    arity = {theory.id: arities(theory.funs) for theory in theories}
    records, dropped = [], 0
    for record in (r for result in results for r in result["states"]):
        goal = goal_from_json(record["goal"], arity[record["theory"]])
        if prover_data.gives_away(goal, functions[record["theory"]], canon[record["theory"]], held):
            dropped += 1
        else:
            records.append(json.dumps(record, separators=(",", ":")) + "\n")

    unfinished = place / f"corpus{number}.part"
    shutil.rmtree(unfinished, ignore_errors=True)
    shutil.copytree(corpus, unfinished, copy_function=_link)
    shard = unfinished / "states" / f"train-expert{number}.jsonl"
    shard.write_text("".join(records), encoding="utf-8")
    meta = json.loads((corpus / "meta.json").read_text(encoding="utf-8"))
    meta["sha256"][str(shard.relative_to(unfinished))] = sha256(shard)
    solved = sum(row["solved"] for row in rows_of(results))
    meta[f"expert round {number}"] = {"open": len(open_theorems), "proved": solved, "states": len(records), "dropped": dropped}  # fmt: skip
    write_json(unfinished / "meta.json", meta)
    prover_data.require_clean(unfinished)
    unfinished.rename(out)
    run.log(f"expert round {number}: {solved} of {len(open_theorems)} open training theorems proved")
    return out


def _link(source: str, target: str) -> None:
    """A hard link, or a copy on file systems without them, such as a mounted Google Drive."""
    try:
        os.link(source, target)
    except OSError:
        shutil.copy2(source, target)


def _open_theorems(corpus: Path, theories: Sequence[Theory]) -> list[Theorem]:
    """Training theorems for which no shard has a solved record of the initial goal."""
    goals = {t.id: goal_to_json(initial_goal(t)[0]) for theory in theories for t in theory.theorems}
    proved = set()
    for path in prover_data.state_files(corpus, "train"):
        with path.open(encoding="utf-8") as f:
            for record in map(json.loads, f):
                if record["size"] is not None and record["goal"] == goals.get(record["theorem"]):
                    proved.add(record["theorem"])
    return [t for theory in theories for t in theory.theorems if t.id not in proved]


def stage_tune(run: Run) -> dict[str, Any]:
    """Chooses the parameter of the network for each size, then the size, by the rule of the protocol."""
    by_size = run.read("checkpoints.json")["by_size"]
    validation = {"val_defs": load_theories(run.corpus, "val_defs")}
    found = {}
    for size, paths in by_size.items():
        setup = Setup(checkpoints=tuple(str((run.out / p).resolve()) for p in paths), network=run.trainer.network)
        fingerprint = " ".join(sha256(run.out / p) for p in paths)
        path = run.out / "validation" / f"neural{'-' + size if size else ''}.jsonl"
        found[size] = tune_methods(run, setup, validation, ("neural",), path, fingerprint)["neural"]

    def quality(size: str) -> tuple[int, int]:
        value = str(found[size]["value"])
        return found[size]["solved_256"][value], found[size]["solved_64"][value]

    best = max(by_size, key=quality)  # the first of equals, and sizes are given in ascending order
    methods = {**run.read("headroom.json")["tuned"], "neural": found[best]}
    write_json(run.out / "tuning.json", {"methods": methods, "size": best, "neural_by_size": found})
    chosen = ", ".join(f"{m} {v['value']} ({v['solved_256'][str(v['value'])]}/{v['n']})" for m, v in methods.items())
    run.log(f"tuned on validation: {chosen}" + (f"; size {best}" if best else ""))
    return {"size": best}


# Test


def stage_freeze(run: Run) -> dict[str, Any]:
    (run.out / "frozen.json").unlink(missing_ok=True)
    size = run.read("tuning.json")["size"]
    checkpoints = [run.out / p for p in run.read("checkpoints.json")["by_size"][size]]
    prover_bench.write_frozen(
        run.out,
        run.root,
        checkpoints,
        run.trainer.config,
        network=run.trainer.network,
        size=size,
        profile=run.profile.name,
    )
    return {"sha256": sha256(run.out / "frozen.json")}


def stage_test(run: Run) -> dict[str, Any]:
    prover_bench.run_test(run.out, run.root, run.workers, run.require_commit, run.log, run.repeat_test)
    return {}


def stage_check(run: Run) -> dict[str, Any]:
    """Every counted proof with stock Lean and leanchecker, and 500 single steps with the proof server."""
    _, _, _, tiers = prover_bench.unlock(run.out, run.root, run.require_commit)
    results = prover_bench.read_results(run.out / "test" / "jobs.jsonl")
    theorems = {t.id: t for part in tiers.values() for theory in part for t in theory.theorems}
    counted = {row["script"] for row in rows_of(results) if row["solved"]}
    proofs = {key: value for r in results for key, value in r["proofs"].items() if key in counted}
    workdir = run.out / "check" / "lean"
    shutil.rmtree(workdir, ignore_errors=True)
    items = [(theorems[t], script) for t, script in proofs.values()]
    verdicts = prover_check.check_proofs(items, workdir, root=run.root, jobs=run.workers)
    write_json(
        run.out / "check" / "verdicts.json",
        {
            "jobs_sha256": sha256(run.out / "test" / "jobs.jsonl"),
            "verdicts": {key: dataclasses.asdict(v) for key, v in sorted(verdicts.items())},
        },
    )
    steps, executed = prover_bench.audited_steps(results)
    write_json(run.out / "check" / "steps.json", {"steps_executed": executed, **prover_bench.check_steps(steps, tiers)})
    refused = [v for v in verdicts.values() if not v.accepted]
    run.log(f"final check: {len(verdicts) - len(refused)} of {len(verdicts)} distinct proofs accepted")
    return {"proofs": len(verdicts), "refused": len(refused)}


def similarity(corpus: Path, tiers: prover_bench.Tiers) -> dict[str, tuple[bool, float]]:
    """For each theorem of the primary tier whether its shape occurs in training, and the largest overlap with a
    training statement: the Dice coefficient of the pairs of neighbouring tokens of the two shapes."""

    def pairs(shape: str) -> frozenset[str]:
        tokens = shape.split()
        return frozenset(" ".join(p) for p in pairwise(tokens))

    shapes = {keys.shape_text(t, theory.funs) for theory in load_theories(corpus, "train") for t in theory.theorems}
    training = [pairs(s) for s in shapes]
    found = {}
    for theory in tiers[stats.PRIMARY_TIER]:
        for t in theory.theorems:
            shape = keys.shape_text(t, theory.funs)
            own = pairs(shape)
            best = max((2 * len(own & other) / max(1, len(own) + len(other)) for other in training), default=0.0)
            found[t.id] = (shape in shapes, best)
    return found


def by_similarity(outcomes: Mapping[str, Any], near: Mapping[str, tuple[bool, float]]) -> dict[str, Any]:
    """Rates at 256 calls for shapes that occur in training, and for the others above and below their median overlap."""
    others = sorted(near[t][1] for t in outcomes["theorems"] if not near[t][0])
    median = others[len(others) // 2] if others else 0.0
    groups: dict[str, list[int]] = {"shape occurs in training": [], "closer half": [], "farther half": []}
    for i, t in enumerate(outcomes["theorems"]):
        same, overlap = near[t]
        name = "shape occurs in training" if same else "closer half" if overlap >= median else "farther half"
        groups[name].append(i)
    return {
        name: {
            "n": len(places),
            "rates": {
                m: sum(done[i] is not None for i in places) / len(places) for m, done in outcomes["calls"].items()
            },
        }
        for name, places in groups.items()
        if places
    }


def stage_report(run: Run) -> dict[str, Any]:
    """Computes everything from the written rows. A run that is not complete gets a report without a claim."""
    prereg, tiers = prover_bench.read_prereg(run.root)
    missing = [f"stage {s}" for s in STAGES[: STAGES.index("report")] if not run.state().get(s, {}).get("done")]
    jobs = run.out / "test" / "jobs.jsonl"
    results = prover_bench.read_results(jobs) if jobs.exists() else []
    frozen = run.read("frozen.json") if (run.out / "frozen.json").exists() else None
    if frozen is not None:
        expected = {j.id for j in prover_bench.test_jobs(tiers, prover_bench.load_setup(run.out, frozen), prereg["timed_subset"])}  # fmt: skip
        absent = expected.difference(r["job"] for r in results)
        if absent:
            missing.append(f"{len(absent)} of {len(expected)} test jobs")
    verdicts, steps = {}, {}
    if (run.out / "check" / "verdicts.json").exists() and (run.out / "check" / "steps.json").exists():
        checked = run.read("check/verdicts.json")
        if checked["jobs_sha256"] != sha256(jobs):
            missing.append("final check of the present rows")
        verdicts, steps = checked["verdicts"], run.read("check/steps.json")

    def accepted(key: str) -> bool:
        return verdicts.get(key, {}).get("accepted", False)

    rows = rows_of(results)
    runs = run.root / "test_runs.jsonl"
    history = [json.loads(line) for line in runs.read_text().splitlines()] if runs.exists() else []
    report: dict[str, Any] = {
        "benchmark": "cartesian_prover_v1",
        "profile": run.profile.name,
        "claim": "",
        "missing": missing,
        "test_runs": len(history),
        "training_seeds": len(frozen["checkpoints"]) if frozen else 0,
        "gates": {},
        "soundness": {},
        "leakage": prover_data.audit_leakage(run.corpus),
        "headroom": run.read("headroom.json"),
        "checkers": _external(verdicts),
    }
    if rows and steps:
        false_items = sum(len(theory.theorems) for theory in tiers["F_false"])
        report["soundness"] = prover_bench.soundness(rows, accepted, steps, false_items)
    if rows:
        report |= prover_bench.tables(rows, accepted, tiers)
        outcomes = report["outcomes"][stats.PRIMARY_TIER]
        report["by_similarity"] = by_similarity(outcomes, similarity(run.corpus, tiers))
        report["outcomes"] = {tier: prover_bench.compact(o) for tier, o in report["outcomes"].items()}
        external = report["rates"].get("D_tip", {}).get("256", {})
        report["tip"] = {
            m: {"solved": r["solved"], "ported": r["n"], "source_problems": 86} for m, r in external.items()
        }
    report["gates"] = stats.gates(report)
    report["claim"] = stats.claim(report["gates"], report)
    report["notes"] = [
        "4s excludes the check of the proof by Lean; it uses the first training seed.",
        "omega and decide have no procedure for functions that are defined in the theory, so rates near zero are "
        "expected and are not a merit of the other methods.",
        "Theorems that no method proves stay in the denominator. Some of them may be false.",
        "outcomes: for each search and theorem the calls or seconds after which the proof was complete, - for no proof, "
        "x for a theorem on which the method was not run.",
        "network_inputs: losses of each checkpoint on validation states with all inputs, without the goal, and with the "
        "definitions of another theorem. Equal losses mean that the network does not use that input.",
        "D_tip is a port of 70 of the 86 problems of the source with its own limits. Results are not comparable with "
        "published ones.",
    ]
    report["network_inputs"] = network_inputs(run, frozen["checkpoints"]) if frozen else []
    report["frozen"] = frozen
    report["prereg_sha256"] = sha256(run.root / "prereg.json")
    report["prereg_commit"] = prover_bench.commit_of(run.root)
    report["rows_sha256"] = sha256(jobs) if results else None
    report["stages"] = run.state()
    report["provenance"] = prover_bench.provenance()
    write_json(run.out / "report.json", report)
    if run.profile.result and not missing:
        write_json(RESULTS / run.profile.result, report)
    for gate, r in report["gates"].items():
        run.log(f"{gate}: {'passed' if r['passed'] else 'failed'}")
    if rows:
        run.log(prover_bench.format_table(report))
    run.log(f"test runs recorded: {len(history)}")
    run.log(f"claim: {report['claim']}")
    return {"claim": report["claim"]}


def network_inputs(run: Run, checkpoints: Sequence[str]) -> list[dict[str, Any] | None]:
    """What the training found out about the inputs that each checkpoint uses."""
    logs = [(run.out / path).with_name("train_log.json") for path in checkpoints]
    return [json.loads(log.read_text(encoding="utf-8")).get("inputs") if log.exists() else None for log in logs]


def _external(verdicts: Mapping[str, Any]) -> dict[str, dict[str, int]]:
    """How many sampled proofs each external checker accepted, rejected or did not run on."""
    counts: dict[str, Counter] = {}
    for verdict in verdicts.values():
        for checker, word in verdict["external"].items():
            counts.setdefault(checker, Counter())[word] += 1
    return {checker: dict(c) for checker, c in sorted(counts.items())}


FUNCTIONS: dict[str, Callable[[Run], dict[str, Any]]] = {
    "build": stage_build,
    "calibrate": stage_calibrate,
    "data": stage_data,
    "train": stage_train,
    "tune": stage_tune,
    "freeze": stage_freeze,
    "test": stage_test,
    "check": stage_check,
    "report": stage_report,
}


def execute(run: Run, last: str = "report") -> None:
    """Runs the stages that are not finished, up to `last`."""
    run.out.mkdir(parents=True, exist_ok=True)
    state = run.state()
    settings = {"profile": run.profile.name, "seeds": run.seeds, "config_sha256": sha256(run.trainer.config)}
    if state.setdefault("settings", settings) != settings:
        raise LockError(f"{run.out} was started with other settings: {state['settings']}")
    for stage in STAGES[: STAGES.index(last) + 1]:
        if state.get(stage, {}).get("done"):
            continue
        run.log(f"== {stage}")
        start, load = time.monotonic(), os.getloadavg()[0]
        info = FUNCTIONS[stage](run)
        state[stage] = {
            "done": True,
            "seconds": round(time.monotonic() - start, 1),
            "load_average": [round(load, 2), round(os.getloadavg()[0], 2)],
            **info,
            "provenance": prover_bench.provenance(),
        }
        write_json(run.out / "state.json", state)
        run.log(f"== {stage} finished in {state[stage]['seconds']} s, load average {state[stage]['load_average']}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--profile", choices=sorted(PROFILES), required=True)
    parser.add_argument("--out", type=Path, required=True, help="run directory; an interrupted run is continued")
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--seeds", type=int, default=3, help="independent trainings of the network")
    parser.add_argument("--until", choices=STAGES, default="report", help="last stage to run")
    parser.add_argument("--root", type=Path, help="directory of prereg.json and the tiers, instead of the profile's")
    parser.add_argument(
        "--allow-uncommitted", action="store_true", help="train without a committed protocol; the report says so"
    )
    parser.add_argument(
        "--repeat-test",
        action="store_true",
        help="search the test tiers although a run on them is recorded; this replaces the published result file",
    )
    parser.add_argument(
        "--report-only", action="store_true", help="write a report of an unfinished run; it makes no claim"
    )
    args = parser.parse_args(argv)
    profile = PROFILES[args.profile]
    if args.root is not None:
        profile = replace(profile, root=args.root)
    trainer = Trainer(CONFIGS / profile.config)
    log = partial(print, flush=True)
    run = Run(profile, args.out, trainer, args.workers, args.seeds, args.allow_uncommitted, log, args.repeat_test)
    try:
        if args.report_only:
            stage_report(run)
        else:
            execute(run, args.until)
    except Pause as pause:
        print(f"paused: {pause}", file=sys.stderr)
        return 3
    except LockError as e:
        print(f"locked: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
