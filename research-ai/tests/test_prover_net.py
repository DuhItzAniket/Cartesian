"""The network, its training and its use in the search. Needs PyTorch, but not Lean."""

import contextlib
import importlib.util
import io
import json
import math
import random
import shutil
import sys
import tempfile
import unittest
from collections import Counter
from dataclasses import replace
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

HAVE_TORCH = importlib.util.find_spec("torch") is not None

from cartesian_ai.prover import encode as en  # noqa: E402
from cartesian_ai.prover import policy, prover_data, search  # noqa: E402
from cartesian_ai.prover import theories as th  # noqa: E402
from cartesian_ai.prover.engine import Action, Goal  # noqa: E402
from cartesian_ai.train import load_config  # noqa: E402
from test_prover_encode import STATES, fun, renamed, state_of, term, theorem  # noqa: E402

if HAVE_TORCH:
    import torch
    import torch.nn.functional as F
    from cartesian_ai.prover import net as nets
    from cartesian_ai.prover import train_prover as tp

    SMALL = nets.NetConfig(d_model=32, n_layers=2, n_heads=2, d_ff=64)

CONFIGS = Path(__file__).resolve().parent.parent / "configs"
CORPUS = prover_data.CorpusConfig(
    train_theories=24, val_theories=2, test_theories=2, a_items=2, b_items=2, false_items=2, a_share=0.1, b_share=0.15,
    teacher_calls=48, shard_theories=10, gen=replace(th.GenConfig(), max_terms=500),
)  # fmt: skip


def small_net(seed, cfg=None):
    torch.manual_seed(seed)
    return nets.InductionNet(cfg or SMALL)


def theorems(count, seed="net"):
    """Generated theorems with their theories."""
    cfg = CORPUS.gen
    rng = random.Random(seed)
    out = []
    i = 0
    while len(out) < count:
        theory = th.sample_theory(random.Random(f"{seed} {i}"), cfg, lambda fd, earlier: True, f"T{i}")
        i += 1
        found = th.conjectures(theory, rng, cfg) if theory else []
        out += [(t, theory) for t in th.select(found, rng, 2, 0.0)]
    return out[:count]


@unittest.skipUnless(HAVE_TORCH, "needs PyTorch")
class NetTest(unittest.TestCase):
    def test_parameters(self):
        """The sizes that the documentation may quote."""
        for name, size, count in (
            ("prover_cpu_1m", None, 1_146_376),
            ("prover_l4", "small", 1_187_336),
            ("prover_l4", "medium", 17_049_608),
            ("prover_l4", "large", 66_624_008),
        ):
            cfg = tp.model_config(load_config(CONFIGS / f"{name}.yaml"), size)
            with torch.device("meta"):
                self.assertEqual(nets.count_parameters(nets.InductionNet(cfg)), count, (name, size))

    def test_configurations(self):
        for name in ("prover_ci", "prover_cpu_1m", "prover_l4"):
            cfg = load_config(CONFIGS / f"{name}.yaml")
            tp.TrainConfig.from_mapping(cfg["training"])
            prover_data.CorpusConfig.from_mapping(cfg["data"])
        with self.assertRaises(ValueError):
            nets.NetConfig.from_mapping({"pretrained_weights": "some/model"})
        with self.assertRaises(ValueError):
            tp.TrainConfig.from_mapping({"precision": "int4"})

    def test_batches_do_not_change_scores(self):
        net = small_net(0).eval()
        states = [en.encode_state(s, i, 192, 128) for i, s in enumerate(STATES[:40])]
        with torch.no_grad():
            batch = nets.collate_states(states)
            scores, value = net(batch)
            for i, s in enumerate(states):
                one, v = net(nets.collate_states([s]))
                torch.testing.assert_close(scores[batch.owner == i], one, atol=1e-5, rtol=0)
                torch.testing.assert_close(value[i : i + 1], v, atol=1e-5, rtol=0)

    def test_cached_definitions_agree(self):
        net = small_net(1).eval()
        states = [en.encode_state(s, i, 192, 128) for i, s in enumerate(STATES[:40])]
        with torch.no_grad():
            full = net(nets.collate_states(states))
            parts = []
            for s in states:
                parts += net.encode_defs(*nets.pad_rows([s.defs])).split()
            batch = nets.collate([s.goal for s in states], [s.actions for s in states])
            cached = net(batch, nets.DefCache.join(parts))
        for a, b in zip(full, cached, strict=True):
            torch.testing.assert_close(a, b, atol=1e-5, rtol=0)

    def test_gradient_reaches_goal_definitions_and_actions(self):
        net = small_net(2)
        # The goal contains no bound variable and the definitions no goal variable, so that their tokens tell the two
        # blocks apart.
        states = [s for s in STATES if not s.goal.ihs and s.goal.vars and len(s.actions) > 1][:8]
        batch = nets.collate_states([en.encode_state(s, 0, 192, 128) for s in states])
        scores, _ = net(batch)
        F.log_softmax(nets.by_state(scores, batch), -1)[:, 0].sum().backward()
        reached = net.token_emb.weight.grad.abs().sum(1) > 0
        for block, prefix in ((batch.defs, "PAT"), (batch.goal, "VAR")):
            used = {en.TOKENS[i] for i in block[..., 0].flatten().tolist() if en.TOKENS[i].startswith(prefix)}
            self.assertTrue(used)
            for token in used:
                self.assertTrue(reached[en.VOCABULARY[token]], token)
        for emb in (
            net.def_pos_emb,
            net.goal_pos_emb,
            net.depth_emb,
            net.argument_emb,
            net.type_emb,
            net.parent_emb,
            net.kind_emb,
        ):
            self.assertGreater(float(emb.weight.grad.abs().sum()), 0)

    def test_renaming_leaves_the_distribution_unchanged(self):
        """The random numbers follow the id of the theorem, which stays the same."""
        gd = policy.Neural(small_net(3))
        states = STATES[:40]
        other = policy.Neural(small_net(3)).score([renamed(s) for s in states])
        self.assertEqual(gd.score(states), other)

    def test_changed_inputs(self):
        """The two changes of `inputs_used`: hidden goals as in the ablation, and definitions of another state."""
        states = STATES[:40]
        shown, blind = (
            nets.collate_states([en.encode_state(s, 0, 192, 128, goal_blind=hidden) for s in states])
            for hidden in (False, True)
        )
        before = shown.defs.clone()
        lengths = shown.def_mask.sum(1)
        tp.exchange_definitions(shown)
        for i in range(40):
            other = (i - 20) % 40
            self.assertTrue(torch.equal(shown.defs[i], before[other]))
            self.assertEqual(int(shown.def_mask[i].sum()), int(lengths[other]))
            pointers = shown.actions[shown.owner == i, 4:6]
            self.assertGreaterEqual(int(pointers.min()), -int(lengths[other]))
        torch.testing.assert_close(shown.actions[:, 5], blind.actions[:, 5])
        with torch.no_grad():
            self.assertTrue(torch.isfinite(small_net(0)(shown)[0]).all())
        tp.hide_goals(shown)
        self.assertTrue(torch.equal(shown.goal, blind.goal))

    def test_variable_of_an_action(self):
        """An induction or case split is scored with all occurrences of its variable, but a hidden goal has only the
        place to which the action points."""
        states = [en.encode_state(s, 0, 192, 128) for s in STATES[:40]]
        batch = nets.collate_states(states)
        x = torch.randn(*batch.goal.shape[:2], 8)
        kinds = [en.KINDS["ind"], en.KINDS["cas"]]
        chosen = torch.tensor([i for i, a in enumerate(batch.actions.tolist()) if a[0] in kinds])
        places = batch.actions[chosen, 4]
        first = x[batch.owner[chosen], places]
        found = nets.InductionNet._of_variable(x, batch, chosen, places, first)
        several = 0
        for i, place, vector in zip(batch.owner[chosen].tolist(), places.tolist(), found, strict=True):
            goal = states[i].goal
            same = [n for n, row in enumerate(goal) if row[0] == goal[place][0]]
            self.assertTrue(en.TOKENS[goal[place][0]].startswith("VAR"))
            torch.testing.assert_close(vector, x[i, same].mean(0))
            several += len(same) > 1
        self.assertGreater(several, 20)
        tp.hide_goals(batch)
        self.assertTrue(torch.equal(nets.InductionNet._of_variable(x, batch, chosen, places, first), first))

    def test_loss(self):
        actions = [[(0, 0, 0, 0, 1, 1)] * 3, [(0, 0, 0, 0, 1, 1)] * 2]
        batch = nets.collate([[en.EMPTY] * 2] * 2, actions)
        batch.actions[torch.tensor([0, 2]), nets.GOOD] = 1
        scores = torch.tensor([1.0, 2.0, 0.5, 9.0, 9.0], requires_grad=True)
        loss, hit = nets.policy_loss(scores, batch)
        weights = [math.exp(x) for x in (1.0, 2.0, 0.5)]
        self.assertAlmostEqual(loss.item(), -math.log((weights[0] + weights[2]) / sum(weights)), places=5)
        self.assertEqual(hit.tolist(), [False])
        loss.sum().backward()
        self.assertTrue(torch.isfinite(scores.grad).all())
        self.assertEqual(scores.grad[3:].tolist(), [0, 0])


ADD = fun("f0", "NN", "N", 0, ("f0 Z p0", "p0"), ("f0 S p0 p1", "S f0 p0 p1"))
ADD_RIGHT = fun("f1", "NN", "N", 1, ("f1 p0 Z", "p0"), ("f1 p0 S p1", "S f1 p0 p1"))


@unittest.skipUnless(HAVE_TORCH, "needs PyTorch")
class GoalTest(unittest.TestCase):
    """Pairs of states with the same definitions and the same two inductions. The function in the goal decides which one
    is right: the induction on the variable where that function recurses."""

    @staticmethod
    def pairs():
        theory = th.Theory("T0", (ADD, ADD_RIGHT), (), ())
        actions = (Action("ind", "v0"), Action("ind", "v1"))
        out = []
        for first, second in ("f0", "f1"), ("f1", "f0"):
            t = theorem(f"{first} v0 v1", f"{second} v0 v1")
            for right in ("v0", "v1", "Z", "S v0", "S v1"):
                for good, name in enumerate(("f0", "f1")):
                    s = state_of(t, theory, Goal(t.vars, (), (), term(f"{name} v0 v1"), term(right)))
                    out.append((replace(s, actions=actions), good))
        return out

    def batch(self, numbers, blind):
        rows = [
            (en.encode_state(s, f"{number} {i // 2}", 192, 128, goal_blind=blind), good)
            for number in numbers
            for i, (s, good) in enumerate(self.pairs())
        ]
        batch = nets.collate_states([e for e, _ in rows])
        good = torch.tensor([g for _, g in rows])
        batch.actions[batch.slot == good[batch.owner], nets.GOOD] = 1
        return batch

    def accuracy(self, blind, steps):
        """Share of right choices under random numbers that did not occur in training."""
        net = small_net(5, nets.NetConfig(d_model=64, n_layers=2, n_heads=4, d_ff=128, dropout=0.0))
        optimizer = tp.build_optimizer(net, 2e-3, 0.01)
        unseen = self.batch(range(1000, 1020), blind)
        found = 0.0
        for step in range(steps):
            batch = self.batch(range(4 * step, 4 * step + 4), blind)
            loss, _ = nets.policy_loss(net(batch)[0], batch)
            for group in optimizer.param_groups:
                group["lr"] = 2e-3 * min(1.0, (step + 1) / 50)
            optimizer.zero_grad()
            loss.mean().backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            optimizer.step()
            if step % 25 == 24:
                with torch.no_grad():
                    found = float(nets.policy_loss(net(unseen)[0], unseen)[1].float().mean())
                if found == 1.0:
                    break
        return found

    def test_goal_decides(self):
        self.assertEqual(self.accuracy(blind=False, steps=1000), 1.0)

    def test_nothing_is_learned_without_the_goal(self):
        self.assertEqual(self.accuracy(blind=True, steps=100), 0.5)


@unittest.skipUnless(HAVE_TORCH, "needs PyTorch")
class SearchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items = theorems(20)

    def run_with(self, gd, items=None, width=8, calls=32):
        return search.prove_many(items or self.items, gd, search.Budget(calls), 0, width)

    def test_checkpoints_change_traces(self):
        items = self.items[:10]
        a, again, b = (
            [r.trace_sha256 for r in self.run_with(policy.Neural(small_net(seed)), items)] for seed in (5, 5, 6)
        )
        self.assertEqual(a, again)
        self.assertGreaterEqual(sum(x != y for x, y in zip(a, b)), 8)

    def test_width_does_not_change_the_solved_set(self):
        gd = policy.Neural(small_net(7))
        one, eight = ([r.closed for r in self.run_with(gd, width=w, calls=64)] for w in (1, 8))
        self.assertGreaterEqual(sum(a == b for a, b in zip(one, eight)), 19)
        self.assertTrue(any(one) and not all(one))

    def test_forward_calls(self):
        gd = policy.Neural(small_net(8))
        results = self.run_with(gd)
        self.assertTrue(all(r.forward_calls > 0 for r in results))
        self.assertEqual(sum(r.forward_calls for r in results), gd.forward_calls)
        for other in (policy.Uniform(), policy.BreadthFirst(), policy.GoalSize(), policy.Frequency({}, 0.2)):
            self.assertEqual({r.forward_calls for r in self.run_with(other)}, {0})

    def test_a_failing_network_stops_the_search(self):
        gd = policy.Neural(small_net(9))
        with mock.patch.object(nets.InductionNet, "forward", side_effect=RuntimeError("no network")):
            with self.assertRaisesRegex(RuntimeError, "no network"):
                self.run_with(gd)

    def test_variants(self):
        net = small_net(10)
        states = [state_of(t, theory) for t, theory in self.items]
        full = policy.Neural(net, 0.2).score(states)
        self.assertTrue(all(h > 0 for _, h in full))
        only = policy.Neural(net, 0.0).score(states)
        self.assertEqual([p for p, _ in full], [p for p, _ in only])
        self.assertEqual({h for _, h in only}, {0.0})
        self.assertNotEqual(full, policy.Neural(net, 0.2, goal_blind=True).score(states))
        for (priors, _), s in zip(full, states):
            self.assertEqual(len(priors), len(s.actions))
            self.assertAlmostEqual(sum(map(math.exp, priors)), 1.0)

    def test_state_without_actions(self):
        s = replace(state_of(*self.items[0]), actions=())
        gd = policy.Neural(small_net(11))
        self.assertEqual(gd.score([s])[0][0], [])
        self.assertEqual(gd.score([s, state_of(*self.items[1])])[0][0], [])


@unittest.skipUnless(HAVE_TORCH, "needs PyTorch")
class TrainingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.directory.cleanup)
        cls.base = Path(cls.directory.name)
        cls.corpus = cls.base / "corpus"
        prover_data.build_corpus(CORPUS, cls.corpus, workers=1, lean=False, log=lambda *_: None)
        cls.cfg = {
            "seed": 3,
            "model": {
                "pretrained_weights": None,
                "d_model": 32,
                "n_layers": 2,
                "n_heads": 2,
                "d_ff": 64,
                "dropout": 0.2,
            },
            "training": {"batch_size": 16, "steps": 12, "checkpoint_steps": 4},
        }

    def train(self, name, cfg=None, corpus=None, **kwargs):
        return tp.train(cfg or self.cfg, corpus or self.corpus, self.base / name, log=lambda *_: None, **kwargs)

    def test_interrupted_training_reaches_the_same_weights(self):
        whole = self.train("whole")
        # The stops lie between two checkpoints and on one.
        for stop in (3, 8, None):
            parts = self.train("parts", stop_after=stop)
        a, b = (torch.load(self.base / name / "latest.pt", weights_only=False) for name in ("whole", "parts"))
        self.assertEqual((whole["step"], parts["step"]), (12, 12))
        for key, value in a["model"].items():
            self.assertTrue(torch.equal(value, b["model"][key]), key)
        self.assertEqual(whole["best"], parts["best"])
        self.assertFalse(torch.equal(a["model"]["token_emb.weight"], small_net(3).token_emb.weight))

    def test_best_checkpoint(self):
        result = self.train("best")
        self.assertEqual([h["step"] for h in result["history"]], [4, 8, 12])
        self.assertEqual(result["best"]["loss"], min(h["loss"] for h in result["history"]))
        net, saved = tp.load_net(self.base / "best" / "best.pt")
        self.assertEqual(saved["step"], result["best"]["step"])
        data = tp.prepare(self.corpus, net.cfg, self.base / "best" / "examples.pt", self.fail)
        self.assertAlmostEqual(tp.validate(net, data["val"], 16, 0.5)["loss"], result["best"]["loss"], places=5)
        tp.require_unseen(saved["keys"], prover_data.held_out(self.corpus))
        written = json.loads((self.base / "best" / "train_log.json").read_text())
        self.assertEqual(written["step"], 12)
        inputs = written["inputs"]
        self.assertAlmostEqual(inputs["all inputs"]["loss"], result["best"]["loss"], places=5)
        for change in ("goals hidden", "definitions exchanged"):
            self.assertNotEqual(inputs[change]["loss"], inputs["all inputs"]["loss"])

    def test_bf16(self):
        """The precision of the L4 profile. It is not the same training, but it has to run and to learn finite weights."""
        cfg = {**self.cfg, "training": {**self.cfg["training"], "precision": "bf16", "steps": 2}}
        self.train("bf16", cfg)
        net, _ = tp.load_net(self.base / "bf16" / "best.pt")
        self.assertTrue(all(torch.isfinite(p).all() and p.dtype == torch.float32 for p in net.parameters()))

    def test_another_run_is_not_continued(self):
        self.train("other", stop_after=1)
        changed = {**self.cfg, "training": {**self.cfg["training"], "lr": 5e-4}}
        with self.assertRaisesRegex(ValueError, "training changed"):
            self.train("other", changed)

    def test_number_of_steps_is_measured_once(self):
        cfg = {**self.cfg, "training": {"batch_size": 8, "seconds": 0.001, "min_steps": 2, "max_steps": 5}}
        first = self.train("measured", cfg, stop_after=1)
        self.assertEqual(first["schedule"]["steps"], 2)
        self.assertGreater(first["schedule"]["measured steps per second"], 0)
        with mock.patch.object(tp, "measured_steps", side_effect=AssertionError("measured again")):
            self.assertEqual(self.train("measured", cfg)["step"], 2)
            # Repeating the run from its stored schedule, or after an interruption before the first checkpoint.
            (self.base / "repeated").mkdir()
            shutil.copy(self.base / "measured" / "schedule.json", self.base / "repeated")
            self.train("repeated", cfg)
        a, b = (torch.load(self.base / name / "latest.pt", weights_only=False) for name in ("measured", "repeated"))
        for key, value in a["model"].items():
            self.assertTrue(torch.equal(value, b["model"][key]), key)

    def leaking(self, name):
        root = self.base / name
        shutil.copytree(self.corpus, root)
        return root

    def test_training_on_an_evaluation_theorem_is_refused(self):
        """The theorem is hidden as a search state of a training theory with the same functions."""
        root = self.leaking("leak")
        target = prover_data.load_theories(root, "A_theorem")[0]
        theory = replace(target, id="T9999", lemmas=(), theorems=())
        t = target.theorems[0]
        with (root / "theories" / "train.jsonl").open("a") as f:
            f.write(json.dumps(th.theory_to_json(theory)) + "\n")
        goal = search.engine.initial_goal(t)[0]
        row = {"theory": "T9999", "lemmas": [], "theorem": "T9999.s1", "goal": th.goal_to_json(goal), "inductions": 0,
               "actions": 0, "good": [], "size": None, "calls": 32}  # fmt: skip
        with prover_data.state_files(root, "train")[0].open("a") as f:
            f.write(json.dumps(row) + "\n")
        with self.assertRaises(prover_data.HeldOutLeakError):
            self.train("leaked", corpus=root)
        self.assertFalse((self.base / "leaked" / "examples.pt").exists())

    def test_encoded_corpus_follows_the_files(self):
        """A run whose corpus was changed afterwards must not use what it had encoded before."""
        root = self.leaking("edited")
        net = tp.model_config(self.cfg)
        cache = self.base / "edited.pt"
        before = tp.prepare(root, net, cache, lambda _: None)
        path = prover_data.state_files(root, "train")[0]
        lines = path.read_text().splitlines(keepends=True)
        path.write_text("".join(lines[:-1]))
        after = tp.prepare(root, net, cache, lambda _: None)
        self.assertEqual(len(after["train"]), len(before["train"]) - 1)

    def test_checkpoint_keys_reveal_a_later_evaluation_item(self):
        known = tp.training_keys(self.corpus)
        held = prover_data.held_out(self.corpus)
        tp.require_unseen(known, held)
        theory = prover_data.load_theories(self.corpus, "train")[0]
        canon = prover_data.keys.skeletons(theory.funs)
        key = prover_data.keys.statement_key(theory.theorems[0], canon)
        with self.assertRaises(prover_data.HeldOutLeakError):
            tp.require_unseen(known, replace(held, statements=held.statements | {key}))

    def test_encoded_corpus_equals_the_encoding_of_its_states(self):
        net = tp.model_config(self.cfg)
        data = tp.prepare(self.corpus, net, self.base / "same.pt", lambda _: None)
        loaded = list(prover_data.load_states(self.corpus, "train"))
        chosen = random.Random(0).sample(range(len(loaded)), 24)
        batch, bins = data["train"].batch(chosen, [en.relabel_table(i) for i in chosen])
        want = nets.collate_states([en.encode_state(loaded[i][0], i, net.max_def, net.max_goal) for i in chosen])
        for name in ("defs", "def_mask", "goal", "goal_mask", "owner", "slot"):
            self.assertTrue(torch.equal(getattr(batch, name), getattr(want, name)), name)
        self.assertTrue(torch.equal(batch.actions[:, : nets.GOOD], want.actions[:, : nets.GOOD]))
        good = [[j for j in range(len(loaded[i][0].actions)) if j in loaded[i][1]["good"]] for i in chosen]
        rows = batch.actions[:, nets.GOOD] > 0
        self.assertEqual([batch.slot[rows & (batch.owner == n)].tolist() for n in range(len(chosen))], good)
        self.assertEqual(bins.tolist(), [policy.value_bin(loaded[i][1]["size"]) for i in chosen])

    def test_batches(self):
        examples = tp.prepare(self.corpus, tp.model_config(self.cfg), self.base / "batches.pt", lambda _: None)["train"]
        a, b = (tp.Batches(examples, 16, seed=1) for _ in range(2))
        epoch = [a[i] for i in range(a.count)]
        self.assertEqual(b[a.count - 1], epoch[-1])
        self.assertNotEqual(a[a.count], epoch[0])
        self.assertEqual({len(x) for x in epoch}, {16})
        seen = Counter(i for x in epoch for i in x)
        solved = sum(n for i, n in seen.items() if examples.solved[i])
        self.assertLessEqual(abs(solved - (sum(seen.values()) - solved)), 16)
        self.assertEqual(max(n for i, n in seen.items() if examples.solved[i]), 1)

    def test_command_line(self):
        path = self.base / "cli.yaml"
        path.write_text("model:\n  d_model: 32\n  n_layers: 1\ntraining:\n  batch_size: 8\n  steps: 2\n")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = tp.main(["--config", str(path), "--corpus", str(self.corpus), "--out", str(self.base / "cli")])
        self.assertEqual(code, 0)
        self.assertIn('"step": 2', out.getvalue())


if __name__ == "__main__":
    unittest.main()
