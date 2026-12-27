"""Checkpoints are read as data: old and new ones load, and a prepared file cannot run code."""

import contextlib
import copy
import io
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartesian_ai import checkpoint_io, eval_neural_plus_lm, evaluate, export_native, reranking, train  # noqa: E402
from cartesian_ai.data_factory import generate_dataset  # noqa: E402
from cartesian_ai.drive_vault import CartesianVault  # noqa: E402

torch = checkpoint_io.torch

CONFIG = {
    "seed": 7,
    "model": {"pretrained_weights": None, "d_model": 32, "n_heads": 2, "enc_layers": 1, "dec_layers": 1, "d_ff": 32, "max_seq_len": 64},
    "data": {"split": {"scheme": "legacy_random_v0"}},
    "training": {"lr": 1e-3, "warmup_steps": 1, "total_steps": 2, "batch_size": 8, "precision": "fp32"},
}


class SourceTests(unittest.TestCase):
    def test_no_other_module_reads_a_checkpoint(self):
        package = Path(checkpoint_io.__file__).parent
        for path in sorted([*package.glob("*.py"), *(package.parent / "notebooks").glob("*.ipynb")]):
            if path.name != "checkpoint_io.py":
                self.assertIsNone(re.search(r"\btorch\.load\(|weights_only\s*=\s*False", path.read_text(encoding="utf-8")), path.name)


class Payload:
    """Unpickling this object creates a file."""

    def __init__(self, target):
        self.target = target

    def __reduce__(self):
        return (open, (str(self.target), "w"))


@unittest.skipIf(torch is None, "needs PyTorch")
class LoadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.dir = Path(tmp.name)
        cls.vault = CartesianVault(root=cls.dir / "vault")
        generate_dataset(cls.vault, "math", num_samples=40, shard_size=40, seed=3)
        with contextlib.redirect_stdout(io.StringIO()):
            train.run_training(copy.deepcopy(CONFIG), cls.vault, "math", "run", eval_every=2, checkpoint_steps=0)
        cls.path = cls.vault.run_dir("run") / "checkpoints" / "best.pt"
        cls.new = checkpoint_io.load_checkpoint(cls.path)

    def save(self, name, payload):
        path = self.dir / name
        torch.save(payload, path)
        return path

    def readers(self, path):
        """Every program that opens a checkpoint, as a function without arguments."""
        config = train.save_config(CONFIG, self.dir / "config.yaml") or self.dir / "config.yaml"
        shards = sorted((self.vault.root / "datasets" / "math").glob("*.jsonl*"))
        run = self.vault.run_dir("reader") / "checkpoints" / "latest.pt"
        run.write_bytes(path.read_bytes())
        return {
            "evaluate": lambda: evaluate.load_model(path, torch.device("cpu")),
            "export": lambda: export_native.export_from_pytorch_checkpoint(path, self.dir / "model.ctsn"),
            "resume": lambda: train.run_training(copy.deepcopy(CONFIG), self.vault, "math", "reader", max_steps_override=3, checkpoint_steps=0),
            "refine": lambda: eval_neural_plus_lm.run_ablation(
                path, config, shards, self.dir / "refine.json", beam_size=1, n_explicit=1, n_implicit=0, n_symdiff=0),
        }

    def assert_all_read(self, path):
        for name, read in self.readers(path).items():
            with self.subTest(name), contextlib.redirect_stdout(io.StringIO()):
                read()

    def test_checkpoint_of_the_released_models_loads_everywhere(self):
        # The dictionary written by the trainer of v0.7.0 (commit 20a6c0b).
        keys = ("step", "best_val_loss", "vocab_size", "config", "model_state_dict", "optimizer_state_dict", "scaler_state_dict", "metrics", "saved_at_utc")
        self.assert_all_read(self.save("old.pt", {k: self.new[k] for k in keys}))

    def test_present_checkpoint_loads_without_numpy_types(self):
        torch.load(self.path, weights_only=True)
        self.assert_all_read(self.path)

    def test_generator_state_as_numpy_array_loads_and_is_restored(self):
        np = train.np
        np.random.seed(5)
        state = np.random.get_state()
        self.assertIsInstance(state[1], np.ndarray)
        path = self.save("array.pt", {**self.new, "rng_state": {**self.new["rng_state"], "numpy": state}})
        expected = np.random.random(4).tolist()
        train.restore_rng_state(checkpoint_io.load_checkpoint(path)["rng_state"])
        self.assertEqual(np.random.random(4).tolist(), expected)
        np.random.set_state(state)
        train.restore_rng_state(train.capture_rng_state())
        self.assertEqual(np.random.random(4).tolist(), expected)

    def test_a_prepared_file_is_refused_and_runs_nothing(self):
        marker = self.dir / "executed"
        for place in ("metrics", "config", "extra"):
            path = self.save("evil.pt", {**self.new, place: Payload(marker)})
            for name, read in self.readers(path).items():
                with self.subTest(f"{place}, {name}"), contextlib.redirect_stdout(io.StringIO()):
                    with self.assertRaisesRegex(ValueError, "could execute code"):
                        read()
                    self.assertFalse(marker.exists())
        torch.load(path, weights_only=False)["extra"].close()  # the payload works, so the test above means something
        self.assertTrue(marker.exists())

        with self.assertRaisesRegex(ValueError, "could execute code"):
            reranking.tune(path, str(self.vault.root), 1)  # needs a hash split, so it is not among the readers above

    def test_pytorch_with_the_known_hole_is_refused(self):
        with mock.patch.object(torch, "__version__", "2.5.1+cu124"):
            with self.assertRaisesRegex(RuntimeError, "2.6 or later"):
                checkpoint_io.load_checkpoint(self.path)
        for version in ("2.6.0", "2.10.0a0+git1", "3.0"):
            with mock.patch.object(torch, "__version__", version):
                self.assertEqual(checkpoint_io.load_checkpoint(self.path)["step"], 2)

    def test_other_contents_are_refused(self):
        with self.assertRaisesRegex(ValueError, "dictionary"):
            checkpoint_io.load_checkpoint(self.save("list.pt", [1, 2]))
        with self.assertRaises(FileNotFoundError):
            checkpoint_io.load_checkpoint(self.dir / "missing.pt")


if __name__ == "__main__":
    unittest.main()
