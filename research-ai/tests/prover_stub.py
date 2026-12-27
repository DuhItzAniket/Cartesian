"""Stands in for the code of the network in tests of the benchmark, which must not need PyTorch.

A checkpoint is a JSON file. The policy counts its evaluations like a network. `variant` and the seed of the checkpoint
change its scores, so that rows of different variants can be told apart.
"""

import json
import random
from pathlib import Path

from cartesian_ai.prover.policy import goal_size
from cartesian_ai.prover.prover_bench import held_out
from cartesian_ai.prover.prover_data import HeldOutLeakError


class StubGuidance:
    name = "neural"

    def __init__(self, checkpoint, lam, variant):
        self.checkpoint = checkpoint
        self.lam = lam
        self.variant = variant
        self.forward_calls = 0

    def forward(self, state):
        if self.checkpoint.get("raises"):
            raise RuntimeError("forward was called")
        self.forward_calls += 1
        rng = random.Random(f"{self.checkpoint['seed']} {self.variant} {state.goal}")
        return [-3 * rng.random() for _ in state.actions]

    def score(self, states):
        return [(self.forward(s), self.lam * goal_size(s.goal)) for s in states]


def best_device():
    return "cpu"


def load_guidance(checkpoint, lam, variant="full", device="cpu"):
    return StubGuidance(json.loads(Path(checkpoint).read_text()), lam, variant)


def require_unseen(checkpoint, tiers):
    leaked = held_out(tiers).statements.intersection(json.loads(Path(checkpoint).read_text())["keys"])
    if leaked:
        raise HeldOutLeakError(f"{len(leaked)} statements")


class StubTrainer:
    """Takes the place of `pipeline.Trainer`."""

    network = __name__

    def __init__(self, config, corpus):
        self.config = config
        self._corpus = corpus
        self.trained = []

    def corpus(self):
        return self._corpus

    def steps(self):
        return 50

    def trial(self, corpus, out, size):
        return self.train(corpus, out, 0, 1, size), 2.0

    def train(self, corpus, out, seed, steps, size):
        self.trained.append((corpus.name, seed, steps, size))
        out.mkdir(parents=True, exist_ok=True)
        path = out / "best.json"
        path.write_text(json.dumps({"seed": f"{seed}{size}", "keys": [], "steps": steps}))
        return path
