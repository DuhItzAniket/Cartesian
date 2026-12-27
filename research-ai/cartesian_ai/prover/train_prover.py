"""Training of `InductionNet` from random weights on the states of a corpus.

    python -m cartesian_ai.prover.train_prover --config research-ai/configs/prover_cpu_1m.yaml --corpus DIR --out RUN

The run writes `examples.pt` (the encoded corpus), `schedule.json` (the number of steps), `latest.pt`, `best.pt` (least
validation loss) and `train_log.json`. The same command continues an interrupted run and reaches the same weights as a
run without interruption: the batch of a step depends only on the seed and the number of the step.

Training is refused with `HeldOutLeakError` if the corpus contains an evaluation item. The keys are recomputed from the
files for this purpose. A checkpoint carries the keys of its training data, so that `require_unseen` can compare them
with the items of any later evaluation.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import os
import random
import sys
import time
from array import array
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import torch
import torch.nn.functional as F
from torch import Tensor

from ..train import (
    _StopRequest,
    build_optimizer,
    capture_rng_state,
    compute_cosine_warmup_lr,
    load_config,
    restore_rng_state,
    save_checkpoint_atomic,
)
from . import keys, prover_data, theories
from .encode import EMPTY, encode_definitions, encode_goal, relabel_table
from .net import Batch, InductionNet, NetConfig, count_parameters, mask_goal, policy_loss
from .policy import Frequency, fit_frequency, value_bin
from .prover_data import HeldOutLeakError
from .search import State

FORMAT = 1  # of `examples.pt`


@dataclass(frozen=True)
class TrainConfig:
    batch_size: int = 64
    lr: float = 3e-4
    weight_decay: float = 0.01
    warmup_share: float = 0.05
    min_lr_ratio: float = 0.1
    grad_clip: float = 1.0
    value_weight: float = 0.5
    goal_mask_share: float = 0.1
    checkpoint_steps: int = 200
    precision: str = "fp32"
    steps: int | None = None  # None: as many as fit into `seconds`, within the two limits below
    seconds: float = 1080.0
    min_steps: int = 600
    max_steps: int = 3000

    @classmethod
    def from_mapping(cls, values: Mapping[str, Any]) -> TrainConfig:
        """From parsed YAML, where numbers such as 1e-3 may arrive as text."""
        kinds = {"precision": str, **dict.fromkeys(("batch_size", "checkpoint_steps", "min_steps", "max_steps"), int)}
        out = {k: v if k == "steps" else kinds.get(k, float)(v) for k, v in values.items()}
        made = cls(**out)
        if made.precision not in ("fp32", "bf16"):
            raise ValueError(f"unknown precision {made.precision!r}")
        return made


def model_config(cfg: Mapping[str, Any], size: str | None = None) -> NetConfig:
    """The network of a configuration. `size` names an entry of its `sizes` section, which changes the `model` one."""
    values = dict(cfg.get("model", {}))
    if size is not None:
        values.update(cfg["sizes"][size])
    return NetConfig.from_mapping(values)


# Encoded states


class Examples:
    """States as flat arrays: definition blocks, goal blocks and actions before renumbering, and the bins of the value.

    States of one theorem share their definition block.
    """

    PARTS = ("defs", "goals", "actions")

    def __init__(self, data: Mapping[str, Tensor]) -> None:
        self.data = dict(data)
        self.solved = self.data["bins"] != value_bin(None)

    def __len__(self) -> int:
        return len(self.data["bins"])

    def lengths(self) -> list[int]:
        """Tokens of each state."""
        return (self.data["defs_length"][self.data["block"]] + self.data["goals_length"]).tolist()

    @staticmethod
    def _padded(rows: Tensor, start: Tensor, length: Tensor) -> tuple[Tensor, Tensor]:
        offset = torch.arange(int(length.max()))
        mask = offset < length[:, None]
        out = rows[(start[:, None] + offset).clamp(max=len(rows) - 1)].long()
        out[~mask] = torch.tensor(EMPTY)
        return out, mask

    def batch(self, chosen: Sequence[int], tables: Sequence[Sequence[int]]) -> tuple[Batch, Tensor]:
        """The chosen states with a table of random numbers for each, and their value bins."""
        d = self.data
        index = torch.tensor(chosen)
        block = d["block"][index]
        defs, def_mask = self._padded(d["defs"], d["defs_start"][block], d["defs_length"][block])
        goal, goal_mask = self._padded(d["goals"], d["goals_start"][index], d["goals_length"][index])
        table = torch.tensor(tables)
        for rows in (defs, goal):
            for column in (0, 4):  # the token and that of its parent
                rows[..., column] = table.gather(1, rows[..., column])
        counts = d["actions_length"][index]
        owner = torch.repeat_interleave(torch.arange(len(index)), counts)
        slot = torch.arange(len(owner)) - (counts.cumsum(0) - counts)[owner]
        actions = d["actions"][d["actions_start"][index][owner] + slot].long()
        return Batch(defs, def_mask, goal, goal_mask, actions, owner, slot), d["bins"][index]


class _Collector:
    """Encodes states one by one into the arrays of `Examples`."""

    def __init__(self, net: NetConfig) -> None:
        self.net = net
        self.rows = {"defs": array("B"), "goals": array("B"), "actions": array("h")}
        self.lengths: dict[str, list[int]] = {part: [] for part in Examples.PARTS}
        self.block: list[int] = []
        self.bins: list[int] = []
        self.truncated = 0
        self._last: tuple[tuple, Any] | None = None

    def _add(self, part: str, rows: Sequence[Sequence[int]]) -> None:
        self.lengths[part].append(len(rows))
        for row in rows:
            self.rows[part].extend(row)

    def add(self, state: State, record: Mapping[str, Any]) -> None:
        # The states of a theorem follow each other. A theorem without a statement is described by each goal alone.
        t = state.theorem
        key = (t, state.theory.id, None if t.lhs else state.goal)
        if self._last is None or self._last[0] != key:
            self._last = (key, encode_definitions(t, state.theory, self.net.max_def, state.goal, state.rules))
            self._add("defs", self._last[1].rows)
        defs = self._last[1]
        goal, actions, cut = encode_goal(state, defs, self.net.max_goal)
        good = set(record["good"])
        self._add("goals", goal)
        self._add("actions", [(*a, int(i in good)) for i, a in enumerate(actions)])
        self.block.append(len(self.lengths["defs"]) - 1)
        self.bins.append(value_bin(record["size"]))
        self.truncated += cut or defs.dropped > 0

    def result(self) -> Examples:
        out = {"block": torch.tensor(self.block), "bins": torch.tensor(self.bins)}
        for part, width, kind in (("defs", 5, torch.uint8), ("goals", 5, torch.uint8), ("actions", 7, torch.int16)):
            length = torch.tensor(self.lengths[part])
            out[part] = torch.frombuffer(self.rows[part], dtype=kind).clone().reshape(-1, width)
            out[f"{part}_length"] = length
            out[f"{part}_start"] = length.cumsum(0) - length
        return Examples(out)


def corpus_digest(root: Path) -> str:
    """Hash of the training and evaluation files themselves, not of what `meta.json` says about them."""
    h = hashlib.sha256()
    for path in sorted(Path(root).rglob("*.jsonl")):
        h.update(f"{path.relative_to(root)} {prover_data._sha256(path)}\n".encode())
    return h.hexdigest()


# Keys of the training data


def training_keys(root: Path) -> dict[str, frozenset[str]]:
    """Keys of all training statements, search states, shapes and functions, recomputed from the files."""
    out: dict[str, set[str]] = {name: set() for name in ("statements", "shapes", "skeletons", "behaviours")}
    canon, arity, functions = {}, {}, {}
    for theory in prover_data.load_theories(root, "train"):
        canon[theory.id] = keys.skeletons(theory.funs)
        arity[theory.id] = theories.arities(theory.funs)
        functions[theory.id] = theory.funs
        out["skeletons"] |= {k.skeleton for k in canon[theory.id].values()}
        out["behaviours"] |= set(keys.behaviours(theory.funs).values())
        for t in prover_data._given_statements(theory):
            out["statements"].add(keys.statement_key(t, canon[theory.id]))
            out["shapes"].add(keys.shape(t, theory.funs))
    for path in prover_data.state_files(root, "train"):
        for r in prover_data._read_lines(path):
            goal = theories.goal_from_json(r["goal"], arity[r["theory"]])
            out["statements"].update(keys.goal_keys(goal, canon[r["theory"]]))
            out["shapes"].add(keys.goal_shape(goal, functions[r["theory"]]))
    return {name: frozenset(found) for name, found in out.items()}


def require_unseen(training: Mapping[str, Sequence[str]], held: prover_data.HeldOut) -> None:
    """Raises `HeldOutLeakError` if a key of the training data belongs to an evaluation item."""
    found = {name: len(getattr(held, name).intersection(known)) for name, known in training.items()}
    if any(found.values()):
        raise HeldOutLeakError(f"evaluation items among the training data: {json.dumps(found)}")


# Preparation


def _policy_metrics(priors: Sequence[float], good: Sequence[int]) -> tuple[float, bool]:
    """Loss of a policy on one state, and whether its first choice is good."""
    first = max(range(len(priors)), key=lambda i: (priors[i], -i))
    return -math.log(sum(math.exp(priors[i]) for i in good)), first in good


def prepare(corpus: Path, net: NetConfig, cache: Path, log: Callable[[str], None]) -> dict[str, Any]:
    """Audits and encodes a corpus, or reads the result of an earlier call for the same files."""
    digest = corpus_digest(corpus)
    wanted = {"format": FORMAT, "corpus": digest, "max_def": net.max_def, "max_goal": net.max_goal}
    if cache.exists():
        saved = torch.load(cache, weights_only=True)
        if saved["made for"] == wanted:
            return {**saved, "train": Examples(saved["train"]), "val": Examples(saved["val"])}
        log(f"{cache} belongs to other data and is replaced")
    start = time.perf_counter()
    prover_data.require_clean(corpus)
    known = training_keys(corpus)
    require_unseen(known, prover_data.held_out(corpus))
    audited = time.perf_counter()

    train = _Collector(net)

    def encoded(split: str, into: _Collector) -> Iterator[tuple[State, Sequence[int]]]:
        """Encodes every state of a split on the way and passes on those with a good action."""
        for state, record in prover_data.load_states(corpus, split):
            into.add(state, record)
            if record["good"]:
                yield state, record["good"]

    counts = fit_frequency(encoded("train", train))
    val = _Collector(net)
    frequency = Frequency(counts)
    baseline = [_policy_metrics(frequency.log_priors(s), good) for s, good in encoded("val", val)]
    if not baseline or not any(b != value_bin(None) for b in train.bins):
        raise ValueError(f"{corpus} has no solved states for training or validation")
    out = {
        "made for": wanted,
        "train": train.result().data,
        "val": val.result().data,
        "truncated": {"train": train.truncated, "val": val.truncated},
        "keys": {name: sorted(found) for name, found in known.items()},
        "counts": counts,
        "freq": {
            "policy_loss": sum(x for x, _ in baseline) / len(baseline),
            "top1": sum(hit for _, hit in baseline) / len(baseline),
        },
    }
    save_checkpoint_atomic(cache, out)
    log(
        f"audit {audited - start:.0f} s, encoding {time.perf_counter() - audited:.0f} s: {len(train.bins)} training "
        f"and {len(val.bins)} validation states, truncated {out['truncated']}"
    )
    return {**out, "train": Examples(out["train"]), "val": Examples(out["val"])}


# Batches


class Batches:
    """The states of each step. Solved and unsolved states are drawn 1:1, and a batch holds states of similar length."""

    chunk = 16  # batches that are sorted by length together

    def __init__(self, examples: Examples, size: int, seed: int) -> None:
        self.solved = examples.solved.nonzero().flatten().tolist()
        self.unsolved = (~examples.solved).nonzero().flatten().tolist()
        self.length = examples.lengths()
        self.seed = seed
        self.per_epoch = (2 if self.unsolved else 1) * len(self.solved)
        self.size = min(size, self.per_epoch)
        self.count = self.per_epoch // self.size
        self._epoch = -1
        self._order: list[list[int]] = []

    def _shuffled(self, epoch: int) -> list[list[int]]:
        rng = random.Random(f"batches {self.seed} {epoch}")
        items = list(self.solved)
        if self.unsolved:
            whole, rest = divmod(len(self.solved), len(self.unsolved))
            items += self.unsolved * whole + rng.sample(self.unsolved, rest)
        rng.shuffle(items)
        out = []
        width = self.size * self.chunk
        for first in range(0, len(items), width):
            part = sorted(items[first : first + width], key=lambda i: self.length[i])
            out += [part[i : i + self.size] for i in range(0, len(part) - self.size + 1, self.size)]
        rng.shuffle(out)
        return out

    def __getitem__(self, step: int) -> list[int]:
        epoch, place = divmod(step, self.count)
        if epoch != self._epoch:
            self._epoch, self._order = epoch, self._shuffled(epoch)
        return self._order[place]


def _training_batch(examples: Examples, chosen: Sequence[int], seed: int, step: int, mask_share: float) -> tuple:
    """New random numbers for each state of each step, and a hidden goal for a share of the states."""
    batch, bins = examples.batch(chosen, [relabel_table(f"{seed} {step} {i}") for i in range(len(chosen))])
    rng = random.Random(f"mask {seed} {step}")
    mask_goal(batch, torch.tensor([rng.random() < mask_share for _ in chosen]))
    return batch, bins


@torch.no_grad()
def validate(
    net: InductionNet,
    examples: Examples,
    batch_size: int,
    value_weight: float,
    change: Callable[[Batch], None] | None = None,
) -> dict[str, float]:
    """Losses and accuracies on all solved states and equally many unsolved ones, with fixed random numbers.

    `change` may alter each batch first.

    `policy_loss` and `top1` refer to the solved states only and can be compared with `freq` of `prepare`.
    """
    solved = examples.solved.nonzero().flatten().tolist()
    unsolved = (~examples.solved).nonzero().flatten().tolist()
    chosen = solved + random.Random("validation").sample(unsolved, min(len(solved), len(unsolved)))
    length = examples.lengths()
    chosen.sort(key=lambda i: length[i])
    device = next(net.parameters()).device
    net.eval()
    policy = hits = value = right = 0.0
    for first in range(0, len(chosen), batch_size):
        part = chosen[first : first + batch_size]
        batch, bins = examples.batch(part, [relabel_table(f"validation {i}") for i in part])
        if change is not None:
            change(batch)
        batch, bins = batch.to(device), bins.to(device)
        scores, logits = net(batch)
        loss, hit = policy_loss(scores, batch)
        policy += float(loss.sum())
        hits += int(hit.sum())
        value += float(F.cross_entropy(logits.float(), bins, reduction="sum"))
        right += int((logits.argmax(-1) == bins).sum())
    out = {
        "policy_loss": policy / len(solved),
        "top1": hits / len(solved),
        "value_loss": value / len(chosen),
        "value_accuracy": right / len(chosen),
    }
    return {"loss": out["policy_loss"] + value_weight * out["value_loss"], **out}


def hide_goals(batch: Batch) -> None:
    mask_goal(batch, torch.ones(len(batch.goal), dtype=torch.bool))


def exchange_definitions(batch: Batch) -> None:
    """Gives every state the definitions of another one, whose functions have other equations under other numbers."""
    shift = max(1, len(batch.defs) // 2)
    batch.defs, batch.def_mask = batch.defs.roll(shift, 0), batch.def_mask.roll(shift, 0)
    # Pointers to rules must stay inside the new block.
    pointers = batch.actions[:, 4:6]
    first = -batch.def_mask.sum(1)[batch.owner]
    pointers[:] = torch.maximum(pointers, first[:, None])


def inputs_used(net: InductionNet, examples: Examples, batch_size: int, value_weight: float) -> dict[str, dict]:
    """Validation losses with all inputs, without the goals, and with wrong definitions.

    A network that ignores an input has the same losses without it. No gate covers the use of the definitions, so the
    report has to show it.
    """
    changes = {"all inputs": None, "goals hidden": hide_goals, "definitions exchanged": exchange_definitions}
    return {name: validate(net, examples, batch_size, value_weight, change) for name, change in changes.items()}


# Training


class _Trainer:
    def __init__(self, net: InductionNet, cfg: TrainConfig, examples: Examples, seed: int, steps: int) -> None:
        self.net, self.cfg, self.examples, self.seed, self.steps = net, cfg, examples, seed, steps
        self.device = next(net.parameters()).device
        self.batches = Batches(examples, cfg.batch_size, seed)
        self.optimizer = build_optimizer(net, cfg.lr, cfg.weight_decay)

    def step(self, n: int) -> float:
        cfg = self.cfg
        lr = compute_cosine_warmup_lr(n, cfg.lr, round(cfg.warmup_share * self.steps), self.steps, cfg.min_lr_ratio)
        for group in self.optimizer.param_groups:
            group["lr"] = lr
        batch, bins = _training_batch(self.examples, self.batches[n], self.seed, n, cfg.goal_mask_share)
        batch, bins = batch.to(self.device), bins.to(self.device)
        self.net.train()
        with torch.autocast(self.device.type, torch.bfloat16, enabled=cfg.precision == "bf16"):
            scores, logits = self.net(batch)
        loss = cfg.value_weight * F.cross_entropy(logits.float(), bins)
        policy, _ = policy_loss(scores, batch)
        if policy.numel():
            loss = loss + policy.mean()
        self.optimizer.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(self.net.parameters(), cfg.grad_clip)
        self.optimizer.step()
        return float(loss.detach())


def measured_steps(net: InductionNet, cfg: TrainConfig, examples: Examples, seed: int) -> dict[str, float]:
    """Times training steps on a copy of the network and returns the number of steps for the time that is allowed."""
    trial = _Trainer(copy.deepcopy(net), cfg, examples, seed, cfg.max_steps)
    trial.step(0)
    start = time.perf_counter()
    count = 0
    while count < 40 and (count < 5 or time.perf_counter() - start < 20):
        count += 1
        trial.step(count)
    rate = count / (time.perf_counter() - start)
    steps = min(max(int(rate * cfg.seconds), cfg.min_steps), cfg.max_steps)
    return {"steps": steps, "measured steps per second": rate, "load average": os.getloadavg()[0]}


def _write_json(path: Path, value: Any) -> None:
    part = path.with_suffix(".part")
    part.write_text(json.dumps(value, indent=1) + "\n", encoding="utf-8")
    os.replace(part, path)


def train(
    cfg: Mapping[str, Any],
    corpus: Path,
    out: Path,
    size: str | None = None,
    stop_after: int | None = None,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Trains or continues a run and returns the summary that is also written to `train_log.json`.

    `stop_after` ends this session after that step with a checkpoint and leaves the schedule unchanged.
    """
    corpus, out = Path(corpus), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    net_cfg = model_config(cfg, size)
    train_cfg = TrainConfig.from_mapping(cfg.get("training", {}))
    seed = int(cfg.get("seed", 0))
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    data = prepare(corpus, net_cfg, out / "examples.pt", log)

    torch.manual_seed(seed)
    net = InductionNet(net_cfg).to(device)
    schedule_file = out / "schedule.json"
    if schedule_file.exists():
        schedule = json.loads(schedule_file.read_text())
    elif train_cfg.steps is not None:
        schedule = {"steps": int(train_cfg.steps)}
    else:
        schedule = measured_steps(net, train_cfg, data["train"], seed)
    # Dropout must depend neither on how long the measurement took nor on whether it was made in this session.
    torch.manual_seed(seed + 1)
    _write_json(schedule_file, schedule)
    steps = schedule["steps"]
    # What must agree for a checkpoint to be continued.
    identity = {
        "net": asdict(net_cfg),
        "training": asdict(train_cfg),
        "seed": seed,
        "steps": steps,
        "corpus": data["made for"]["corpus"],
    }
    trainer = _Trainer(net, train_cfg, data["train"], seed, steps)
    history: list[dict[str, float]] = []
    best: dict[str, float] | None = None
    inputs: dict[str, dict] | None = None  # `inputs_used` of the best checkpoint, once the training is complete
    done = 0
    latest = out / "latest.pt"
    if latest.exists():
        # The file is written by this module; it holds the states of the random generators as Python objects.
        saved = torch.load(latest, map_location=device, weights_only=False)
        differs = [k for k in identity if saved["identity"].get(k) != identity[k]]
        if differs:
            raise ValueError(f"{latest} belongs to another run: {', '.join(differs)} changed")
        net.load_state_dict(saved["model"])
        trainer.optimizer.load_state_dict(saved["optimizer"])
        restore_rng_state(saved["rng"])
        done, best, history = saved["step"], saved["best"], saved["history"]
        log(f"continuing at step {done} of {steps}")
    else:
        log(f"{count_parameters(net)} parameters, {steps} steps of {trainer.batches.size} states on {device}")

    def summary() -> dict[str, Any]:
        return {
            "identity": identity,
            "parameters": count_parameters(net),
            "schedule": schedule,
            "states": {k: {"all": len(data[k]), "solved": int(data[k].solved.sum())} for k in ("train", "val")},
            "truncated": data["truncated"],
            "freq": data["freq"],
            "step": done,
            "best": best,
            "history": history,
            "inputs": inputs,
        }

    def save(improved: bool) -> None:
        payload = {
            "identity": identity,
            "step": done,
            "best": best,
            "history": history,
            "model": net.state_dict(),
            "keys": data["keys"],
        }
        if improved:
            save_checkpoint_atomic(out / "best.pt", payload)
        payload.update(optimizer=trainer.optimizer.state_dict(), rng=capture_rng_state())
        save_checkpoint_atomic(latest, payload)
        _write_json(out / "train_log.json", summary())

    end = steps if stop_after is None else min(steps, stop_after)
    total = count = 0.0
    start = time.perf_counter()
    saved_step = done
    with _StopRequest() as stop:
        while done < end and not stop.requested:
            total += trainer.step(done)
            count += 1
            done += 1
            if done % train_cfg.checkpoint_steps == 0 or done == steps:
                seconds = time.perf_counter() - start
                found = validate(net, data["val"], train_cfg.batch_size, train_cfg.value_weight)
                history.append(
                    {
                        "step": done,
                        "train_loss": total / count,
                        **found,
                        "seconds per step": seconds / count,
                        "load average": os.getloadavg()[0],
                    }
                )
                improved = best is None or found["loss"] < best["loss"]
                if improved:
                    best = {"step": done, **found}
                save(improved)
                saved_step = done
                log(
                    f"step {done}/{steps}: train {total / count:.3f}, validation {found['loss']:.3f} "
                    f"(policy {found['policy_loss']:.3f}, top-1 {found['top1']:.3f}, value {found['value_loss']:.3f}); "
                    f"freq: policy {data['freq']['policy_loss']:.3f}, top-1 {data['freq']['top1']:.3f}; "
                    f"{seconds / count:.2f} s per step, load {os.getloadavg()[0]:.1f}"
                )
                total = count = 0.0
                start = time.perf_counter()
        if done > saved_step:
            save(False)
    if done == steps:
        chosen, _ = load_net(out / "best.pt", str(device))
        inputs = inputs_used(chosen, data["val"], train_cfg.batch_size, train_cfg.value_weight)
        _write_json(out / "train_log.json", summary())
        for name, found in inputs.items():
            log(f"best checkpoint, {name}: policy {found['policy_loss']:.3f}, value {found['value_loss']:.3f}")
    return summary()


def load_net(checkpoint: Path, device: str = "cpu") -> tuple[InductionNet, dict[str, Any]]:
    """The network of `best.pt`, and the file's other entries, among them `keys` for `require_unseen`."""
    saved = torch.load(checkpoint, map_location=device, weights_only=True)
    net = InductionNet(NetConfig(**saved["identity"]["net"])).to(device)
    net.load_state_dict(saved.pop("model"))
    return net.eval(), saved


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--size", help="entry of the `sizes` section of the configuration")
    parser.add_argument("--stop-after", type=int, help="end this session after that step")
    parser.add_argument("--threads", type=int)
    args = parser.parse_args(argv)
    if args.threads:
        torch.set_num_threads(args.threads)
    result = train(load_config(args.config), args.corpus, args.out, args.size, args.stop_after)
    print(json.dumps({k: result[k] for k in ("step", "best", "freq")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
