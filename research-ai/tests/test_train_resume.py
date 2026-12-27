"""Trainer: exact resume, split bookkeeping and point-column handling."""

import contextlib
import copy
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartesian_ai import train  # noqa: E402
from cartesian_ai.checkpoint_io import load_checkpoint  # noqa: E402
from cartesian_ai.data_factory import generate_dataset  # noqa: E402
from cartesian_ai.drive_vault import CartesianVault  # noqa: E402
from cartesian_ai.metrics_log import append_event, read_metrics  # noqa: E402
from cartesian_ai.physics_data import generate_physics_dataset  # noqa: E402
from cartesian_ai.splits import (  # noqa: E402
    SCHEME_HASH,
    SCHEME_LEGACY,
    TEST_TIERS,
    TRAIN,
    VAL,
    HeldOutLeakError,
    SplitConfig,
    assert_trainable,
    split_records,
    target_hash,
    unpack_hashes,
)

HAVE_TORCH = train.torch is not None

TINY = {
    "seed": 7,
    "model": {
        "pretrained_weights": None, "d_model": 32, "n_heads": 2, "enc_layers": 1, "dec_layers": 1, "d_ff": 32,
        "dropout": 0.2, "max_seq_len": 64,
    },
    "data": {"split": {"scheme": SCHEME_HASH, "val_ratio": 0.15}},
    "training": {"lr": 1e-3, "warmup_steps": 3, "total_steps": 12, "batch_size": 8, "precision": "fp32"},
}


class DataOrderTests(unittest.TestCase):
    def test_batches_depend_only_on_step_and_cover_each_epoch_once(self):
        n, bs = 23, 5
        first = [train.batch_indices(s, n, bs, seed=1) for s in range(10)]
        self.assertEqual(first[7], train.batch_indices(7, n, bs, seed=1))
        for epoch in (0, 1):
            seen = [i for b in first[5 * epoch : 5 * epoch + 5] for i in b]
            self.assertEqual(sorted(seen), list(range(n)))
        self.assertNotEqual(first[:5], first[5:])

    def test_points_with_a_time_column_are_never_truncated(self):
        self.assertEqual(train.adapt_points([[1.0, 2.0]], 2), [[1.0, 2.0]])
        self.assertEqual(train.adapt_points([[1.0, 2.0]], 3), [[1.0, 0.0, 2.0]])
        with self.assertRaises(ValueError):
            train.adapt_points([[1.0, 0.5, 2.0]], 2)

    def test_legacy_indices_reproduce_load_records_split(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = CartesianVault(root=tmp)
            generate_dataset(vault, "d", num_samples=33, shard_size=20, seed=5)
            path = vault.root / "datasets" / "d"
            tr, va = train.load_records_split(path, 0.1, 2026)
            val_idx, train_idx = train.legacy_split_indices(33, 0.1, 2026)
            ids = [r["id"] for r in train.iter_dataset_records(path)]
            self.assertEqual([r["id"] for r in tr], [ids[i] for i in train_idx])
            self.assertEqual([r["id"] for r in va], [ids[i] for i in val_idx])


class ConfigTests(unittest.TestCase):
    CONFIGS = Path(train.__file__).resolve().parent.parent / "configs"

    def test_saved_config_reads_back_unchanged_with_and_without_pyyaml(self):
        cfg = {"experiment_name": "x", "seed": 3, "model": {"pretrained_weights": None, "without_input": "raster"},
               "data": {"disambiguate_tasks": True, "split": {"val_ratio": 0.05}, "tasks": ["A", "B"]},
               "training": {"lr": 1e-05, "weight_decay": 0.01, "steps": 3000}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "run" / "config.yaml"
            for parser in (train.yaml, None):
                with mock.patch.object(train, "yaml", parser):
                    train.save_config(cfg, path)
                    loaded = train.load_config(path)
                    self.assertEqual(loaded, cfg)
                    self.assertIsInstance(loaded["training"]["lr"], float)
            with self.assertRaises(ValueError):
                train.save_config({**cfg, "experiment_name": "3"}, path)  # would come back as a number

    def test_released_runs_keep_their_random_split_and_new_runs_use_the_hash_split(self):
        for name in ("implicate_v0_l4", "implicate_v1_l4_regularized", "implicate_v2_l4_disambiguated", "implicate_v1_physics_45m"):
            spec = train.resolve_split_spec(train.load_config(self.CONFIGS / f"{name}.yaml"))
            self.assertEqual((spec["scheme"], spec["config"]), (SCHEME_LEGACY, {"val_ratio": 0.1, "seed": 2026}), name)
        for path in sorted(self.CONFIGS.glob("implicate_v3_*.yaml")):
            self.assertEqual(train.resolve_split_spec(train.load_config(path))["scheme"], SCHEME_HASH, path.name)


class SplitGuardTests(unittest.TestCase):
    def test_loader_returns_only_training_tier_and_guard_rejects_the_rest(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = CartesianVault(root=tmp)
            generate_dataset(vault, "math", num_samples=150, shard_size=80, seed=5)
            generate_physics_dataset(vault, "phys", 48, shard_size=48, seed=5)
            dirs = [vault.root / "datasets" / d for d in ("math", "phys")]
            spec = train.resolve_split_spec({})
            self.assertEqual(spec["scheme"], SCHEME_HASH)
            tr, va, info = train.load_training_split(dirs, spec)
            self.assertEqual(info["counts"][TRAIN], len(tr))
            self.assertEqual(info["counts"][VAL], len(va))
            hashes = unpack_hashes(info["train_target_hashes"])
            self.assertEqual(hashlib.sha256(info["train_target_hashes"]).hexdigest(), info["train_targets_sha256"])

            everything = [r for d in dirs for r in train.iter_dataset_records(d)]
            cfg, tok = SplitConfig(), train.CartesianMathTokenizer()
            res = split_records(everything, cfg, tok)
            for tier in (VAL,) + TEST_TIERS:
                self.assertTrue(res.records[tier], f"no {tier} records")
                with self.assertRaises(HeldOutLeakError):
                    assert_trainable(res.records[TRAIN][:3] + res.records[tier][:1], cfg, tok)
                self.assertFalse(hashes & {target_hash(r, tok) for r in res.records[tier]})

    def test_split_options_are_validated(self):
        with self.assertRaises(ValueError):
            train.resolve_split_spec({"data": {"split": {"scheme": "random"}}})
        with self.assertRaises(ValueError):
            train.resolve_split_spec({"data": {"split": {"val_rate": 0.1}}})


class MetricsLogTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "metrics.jsonl"

    def evaluations(self, *steps, loss=1.0):
        for s in steps:
            append_event(self.path, "evaluation", step=s, last_metrics={"val_loss": loss})

    def losses(self):
        return [(r["step"], r["last_metrics"]["val_loss"]) for r in read_metrics(self.path)]

    def test_a_session_cancels_the_steps_it_repeats_and_changes_no_line(self):
        append_event(self.path, "session", from_step=0)
        self.evaluations(5, 10, 15)
        before = self.path.read_bytes()
        append_event(self.path, "session", from_step=7)
        self.assertEqual(self.losses(), [(5, 1.0)])
        self.evaluations(10, loss=2.0)
        self.assertEqual(self.losses(), [(5, 1.0), (10, 2.0)])
        self.assertTrue(self.path.read_bytes().startswith(before))
        append_event(self.path, "session", from_step=0)
        self.assertEqual(self.losses(), [])

    def test_a_line_cut_off_at_the_end_of_a_session_is_ignored_and_other_damage_is_an_error(self):
        self.evaluations(5, 10)
        self.path.write_bytes(self.path.read_bytes()[:-20])
        self.assertEqual(self.losses(), [(5, 1.0)])
        append_event(self.path, "session", from_step=5)
        self.evaluations(10, loss=3.0)
        self.assertEqual(self.losses(), [(5, 1.0), (10, 3.0)])
        self.path.write_bytes(self.path.read_bytes().replace(b'"step": 5', b'"step": '))
        with self.assertRaisesRegex(ValueError, "metrics.jsonl:1"):
            read_metrics(self.path)

    def test_summaries_of_the_old_notebooks_are_read(self):
        self.path.write_text(json.dumps({"run_name": "x", "step": 20000, "last_metrics": {"val_loss": 1.8}}) + "\n")
        self.assertEqual(self.losses(), [(20000, 1.8)])


@unittest.skipUnless(HAVE_TORCH, "requires torch")
class ResumeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.vault = CartesianVault(root=cls.tmp.name)
        generate_dataset(cls.vault, "math", num_samples=90, shard_size=45, seed=3)
        generate_dataset(cls.vault, "math2", num_samples=60, shard_size=45, seed=4)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def _run(self, name, cfg=TINY, dataset="math", **kw):
        kw = {"checkpoint_steps": 0, "checkpoint_minutes": 0, "eval_every": 5, **kw}
        return train.run_training(copy.deepcopy(cfg), self.vault, dataset, name, **kw)

    def _ckpt(self, name):
        path = self.vault.run_dir(name) / "checkpoints" / "latest.pt"
        return load_checkpoint(path)

    def assert_same_state(self, a, b):
        for k, v in a["model_state_dict"].items():
            self.assertTrue(train.torch.equal(v, b["model_state_dict"][k]), f"weights differ: {k}")
        for sa, sb in zip(a["optimizer_state_dict"]["state"].values(), b["optimizer_state_dict"]["state"].values()):
            for k in sa:
                self.assertTrue(train.torch.equal(sa[k], sb[k]), f"optimizer state differs: {k}")
        self.assertTrue(train.torch.equal(a["rng_state"]["torch"], b["rng_state"]["torch"]))

    def test_interrupted_run_equals_uninterrupted_run(self):
        """12 steps in one session and in sessions ending at 2, 6 and 7 give identical bits.

        The dataset has under 10 batches per epoch, so the interruptions fall in both epochs, and
        dropout is on, so the RNG state matters as well as the data order.
        """
        self._run("whole")
        for stop in (2, 6, 7, None):
            train.torch.manual_seed(12345)  # a new process would not inherit the RNG state
            train.random.seed(999)
            self._run("pieces", stop_after_step=stop)
        whole, pieces = self._ckpt("whole"), self._ckpt("pieces")
        self.assertEqual((whole["step"], pieces["step"]), (12, 12))
        self.assertEqual(whole["best_val_loss"], pieces["best_val_loss"])
        self.assert_same_state(whole, pieces)

    def _curve(self, name):
        return [(r["step"], r["best_val_loss"], r["last_metrics"]) for r in read_metrics(self.vault.run_dir(name) / "metrics.jsonl")]

    def test_log_holds_every_evaluation_once(self):
        """In one session, in several, after a crash before the checkpoint and after going back to an old one."""
        self._run("log_whole", eval_every=2)
        whole = self._curve("log_whole")
        self.assertEqual([s for s, _, _ in whole], [2, 4, 6, 8, 10, 12])
        self.assertEqual(whole[-1][2], self._ckpt("log_whole")["metrics"])

        run_dir = self.vault.run_dir("log_pieces")
        latest = run_dir / "checkpoints" / "latest.pt"
        for stop in (3, 6):
            self._run("log_pieces", eval_every=2, stop_after_step=stop)
        old = latest.read_bytes()
        save = train.save_checkpoint_atomic
        with mock.patch.object(train, "save_checkpoint_atomic", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self._run("log_pieces", eval_every=2)  # step 8 is logged, its checkpoint is lost
        self.assertIs(train.save_checkpoint_atomic, save)
        self._run("log_pieces", eval_every=2)
        self.assertEqual(self._curve("log_pieces"), whole)

        latest.write_bytes(old)
        other = copy.deepcopy(TINY)
        other["training"]["lr"] = 5e-4
        lines = (run_dir / "metrics.jsonl").read_bytes()
        self._run("log_pieces", cfg=other, eval_every=2)
        branch = self._curve("log_pieces")
        self.assertEqual([s for s, _, _ in branch], [2, 4, 6, 8, 10, 12])
        self.assertEqual(branch[:3], whole[:3])
        self.assertNotEqual(branch[3:], whole[3:])
        self.assertEqual(branch[-1][2], self._ckpt("log_pieces")["metrics"])
        self.assertTrue((run_dir / "metrics.jsonl").read_bytes().startswith(lines))

        self._run("log_pieces", eval_every=2, resume=False)
        self.assertEqual(self._curve("log_pieces"), whole)

    def test_a_crash_between_the_two_checkpoints_does_not_leave_an_old_best(self):
        self._run("two_files", eval_every=2, stop_after_step=2)
        path = self.vault.run_dir("two_files") / "checkpoints" / "best.pt"
        save, calls = train.save_checkpoint_atomic, []

        def dies_after_one(*args):
            if calls:
                raise OSError("session ended")
            calls.append(save(*args))

        with mock.patch.object(train, "save_checkpoint_atomic", side_effect=dies_after_one):
            with self.assertRaises(OSError):
                self._run("two_files", eval_every=2, stop_after_step=4)
        self.assertEqual(len(calls), 1)
        self._run("two_files", eval_every=2, stop_after_step=4)
        best = min(self._curve("two_files"), key=lambda r: r[2]["val_loss"])
        self.assertEqual(best[0], 4, "the test needs an improvement at step 4")
        self.assertEqual(load_checkpoint(path)["step"], 4)

    def test_stop_signal_saves_a_whole_step_and_resumes_exactly(self):
        self._run("whole_sig")
        original, calls = train.F.cross_entropy, [0]

        def interrupting(*args, **kwargs):
            calls[0] += 1
            if calls[0] == 4:  # in the middle of a training step
                train.signal.raise_signal(train.signal.SIGINT)
            return original(*args, **kwargs)

        train.F.cross_entropy = interrupting
        try:
            res = self._run("sig")
        finally:
            train.F.cross_entropy = original
        self.assertEqual(res["step"], 4)
        self._run("sig")
        self.assert_same_state(self._ckpt("whole_sig"), self._ckpt("sig"))

    def test_checkpoint_records_split_and_resume_refuses_another_one(self):
        self._run("guard", stop_after_step=1)
        ckpt = self._ckpt("guard")
        self.assertEqual(ckpt["split"]["scheme"], SCHEME_HASH)
        self.assertEqual(ckpt["split"]["counts"][TRAIN] + ckpt["split"]["duplicates_dropped"][TRAIN]
                         + sum(ckpt["split"]["counts"][t] + ckpt["split"]["duplicates_dropped"][t]
                               for t in (VAL,) + TEST_TIERS), 90)
        with self.assertRaisesRegex(ValueError, "different split"):
            self._run("guard", dataset="math2")
        other = copy.deepcopy(TINY)
        other["data"]["split"]["val_ratio"] = 0.3
        with self.assertRaisesRegex(ValueError, "different split"):
            self._run("guard", cfg=other)

    def test_changed_hyperparameters_are_reported_on_resume(self):
        def resume(cfg, stop):
            text = io.StringIO()
            with contextlib.redirect_stdout(text):
                self._run("hyper", cfg=cfg, stop_after_step=stop)
            return text.getvalue()

        resume(TINY, 1)
        self.assertNotIn("not an exact continuation", resume(TINY, 2))
        other = copy.deepcopy(TINY)
        other["training"].update(lr=5e-4, weight_decay=0.5)
        text = resume(other, 3)
        self.assertIn("lr 0.001 -> 0.0005", text)
        self.assertIn("not an exact continuation", text)
        decays = [g["weight_decay"] for g in self._ckpt("hyper")["optimizer_state_dict"]["param_groups"]]
        self.assertEqual(decays, [0.5, 0.0])

    def test_checkpoint_without_split_continues_on_the_random_split(self):
        legacy = copy.deepcopy(TINY)
        legacy["data"] = {"split": {"scheme": SCHEME_LEGACY}}
        self._run("old", cfg=legacy, stop_after_step=2)
        path = self.vault.run_dir("old") / "checkpoints" / "latest.pt"
        ckpt = self._ckpt("old")
        for key in ("split", "rng_state", "data_state", "data_warnings"):
            del ckpt[key]  # the format written before this change
        train.torch.save(ckpt, path)
        plain = copy.deepcopy(TINY)
        plain["data"] = {}
        self._run("old", cfg=plain, stop_after_step=3)
        self.assertEqual(self._ckpt("old")["split"]["scheme"], SCHEME_LEGACY)
        train.torch.save(ckpt, path)
        with self.assertRaisesRegex(ValueError, "new --run-name"):
            self._run("old", cfg=TINY)

    def test_attention_projections_differ_between_layers_at_init(self):
        cfg = train.CartesiaNetConfig(d_model=32, n_heads=2, enc_layers=3, dec_layers=3, d_ff=32)
        m = train.CartesiaNetV0(cfg)
        groups = {
            "numeric encoder": [layer.self_attn for layer in m.num_encoder.layers],
            "visual encoder": [layer.self_attn for layer in m.vis_encoder.layers],
            "decoder self": [layer.self_attn for layer in m.decoder.layers],
            "decoder cross": [layer.multihead_attn for layer in m.decoder.layers],
        }
        for name, attns in groups.items():
            for i in range(1, len(attns)):
                self.assertFalse(train.torch.equal(attns[0].in_proj_weight, attns[i].in_proj_weight), name)
            for a in attns:
                self.assertAlmostEqual(float(a.in_proj_weight.detach().std()), 0.02, delta=0.002)
                self.assertEqual(float(a.in_proj_bias.detach().abs().max()), 0.0)

    def test_two_and_three_column_models(self):
        tok = train.CartesianMathTokenizer()
        for dims in (2, 3):
            cfg = train.build_model_config({"model": {**TINY["model"], "num_numeric_dims": dims}}, tok)
            model = train.CartesiaNetV0(cfg)
            raster, ids = train.torch.zeros(1, 1, 64, 64), train.torch.tensor([[1, 4]])
            self.assertEqual(model(train.torch.zeros(1, 9, dims), raster, ids).shape, (1, 2, tok.vocab_size))
            with self.assertRaises(ValueError):
                model(train.torch.zeros(1, 9, 5 - dims), raster, ids)
        self.assertEqual(train.build_model_config({"model": {}}, tok).num_numeric_dims, 2)


if __name__ == "__main__":
    unittest.main()
