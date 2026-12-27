"""Resumable PyTorch trainer for `CartesiaNetV0` (`Implicate`).

Parameters are randomly initialized (tabula rasa; `pretrained_weights: null`).
Features:
  - AdamW (decoupled weight decay) + linear warmup + cosine annealing LR schedule
  - Gradient clipping + AMP (`bf16`/`fp16` on CUDA, `fp32` on CPU)
  - Atomic 15-minute / N-step resumable checkpointing to Google Drive or local vault
    (`/content/drive/MyDrive/Cartesian/runs/<run>/checkpoints/latest.pt` or `./local_vault`)
  - Exact resume: the batch order is a function of (seed, step), and the RNG states that drive
    dropout are in the checkpoint, so an interrupted run follows the same weights as an
    uninterrupted one on the same hardware, software and number of CPU threads
  - Every evaluation is appended to `metrics.jsonl` in the run directory (`metrics_log.read_metrics`)
  - Train/held-out split by canonical target (`splits.py`). Every record passed to the optimizer is
    re-checked against the split, and the split and the hashes of all training targets are stored in
    the checkpoint for `evaluate.py`. `data.split.scheme: legacy_random_v0` reproduces the old
    random split of the v0/v1/v2/physics-45m runs, which leaks targets into validation
  - Grammar-constrained greedy & beam-search evaluation callback reporting
    syntax-validity rate, teacher-forced token accuracy, and exact match rate
  - Safe `--dry-run` mode that verifies config, dataset loading, grammar decoding,
    and (when PyTorch is installed) 2 live training steps + checkpoint round-trip.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import random
import signal
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    import yaml  # type: ignore
except ImportError:
    yaml = None

try:
    import numpy as np
except ImportError:
    np = None  # type: ignore

try:
    import torch
    import torch.nn as nn
    import torch.nn.functional as F
    from torch.utils.data import DataLoader, Dataset
except ImportError:
    torch = None  # type: ignore
    nn = None  # type: ignore
    F = None  # type: ignore
    DataLoader = None  # type: ignore
    Dataset = object  # type: ignore

# Allow both module execution and direct script invocation.
_THIS_DIR = Path(__file__).resolve().parent
_RESEARCH_AI_ROOT = _THIS_DIR.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai.checkpoint_io import load_checkpoint  # noqa: E402
from cartesian_ai.data_factory import (  # noqa: E402
    DEFAULT_RASTER_SIZE,
    decode_raster_numpy,
    decode_raster_u8,
    generate_dataset,
    iter_dataset_records,
    verify_grammar_sequence,
)
from cartesian_ai.drive_vault import CartesianVault  # noqa: E402
from cartesian_ai.metrics_log import FILE_NAME as METRICS_FILE, append_event  # noqa: E402
from cartesian_ai.model_spec import CartesiaNetConfig  # noqa: E402
from cartesian_ai.splits import (  # noqa: E402
    SCHEME_HASH,
    SCHEME_LEGACY,
    TRAIN,
    VAL,
    SplitConfig,
    assert_trainable,
    pack_hashes,
    split_records,
    target_hash,
)
from cartesian_ai.tokenizer import CartesianMathTokenizer, GrammarState  # noqa: E402

if torch is not None:
    from cartesian_ai.model_spec import CartesiaNetV0  # noqa: E402
else:
    CartesiaNetV0 = None  # type: ignore


DEFAULT_CONFIG_PATH = _RESEARCH_AI_ROOT / "configs" / "implicate_v0_nano.yaml"


# ---------------------------------------------------------------------------
# Pure-Python YAML Config Loader (with PyYAML preference)
# ---------------------------------------------------------------------------


def _parse_yaml_scalar(raw: str) -> Any:
    val = raw.strip()
    if val in ("null", "Null", "NULL", "~", ""):
        return None
    if val in ("true", "True", "TRUE"):
        return True
    if val in ("false", "False", "FALSE"):
        return False
    if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
        return val[1:-1]
    try:
        return int(val)
    except ValueError:
        pass
    try:
        return float(val)
    except ValueError:
        return val


def _minimal_yaml_load(text: str) -> Dict[str, Any]:
    """Minimal indentation-based YAML parser for configs when PyYAML is unavailable."""
    root: Dict[str, Any] = {}
    stack: List[Tuple[int, Any]] = [(-1, root)]

    lines = text.splitlines()
    for idx, raw_line in enumerate(lines):
        # Strip inline comments (outside quotes)
        stripped_comment = raw_line.split("#", 1)[0].rstrip()
        if not stripped_comment.strip():
            continue
        indent = len(stripped_comment) - len(stripped_comment.lstrip(" "))
        content = stripped_comment.strip()

        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]

        if content.startswith("- "):
            item = _parse_yaml_scalar(content[2:])
            if not isinstance(parent, list):
                raise ValueError(f"YAML list item without parent list at line {idx + 1}")
            parent.append(item)
            continue

        if ":" not in content:
            raise ValueError(f"Invalid YAML line {idx + 1}: {raw_line}")
        key, rest = content.split(":", 1)
        key = key.strip()
        rest = rest.strip()
        if rest == "":
            # Peek next non-empty line to determine dict vs list
            container: Any = {}
            for nxt in lines[idx + 1 :]:
                nxt_clean = nxt.split("#", 1)[0].strip()
                if not nxt_clean:
                    continue
                if nxt_clean.startswith("- "):
                    container = []
                break
            parent[key] = container
            stack.append((indent, container))
        else:
            parent[key] = _parse_yaml_scalar(rest)
    return root


def load_config(path: Path) -> Dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if yaml is not None:
        cfg = yaml.safe_load(text)
    else:
        cfg = _minimal_yaml_load(text)

    if not isinstance(cfg, dict):
        raise ValueError(f"Config at {path} did not parse to a mapping")

    # Enforce tabula rasa initialization
    pretrained = cfg.get("model", {}).get("pretrained_weights", None)
    if pretrained is not None:
        raise ValueError(
            f"Unsupported configuration: pretrained_weights={pretrained!r}. "
            "CartesiaNet requires random initialization (pretrained_weights: null)."
        )
    return cfg


def save_config(cfg: Dict[str, Any], path: Path) -> None:
    """Write a config that `load_config` reads back unchanged, with or without PyYAML."""

    def scalar(v: Any) -> str:
        if v is None:
            return "null"
        if isinstance(v, float) and "e" in repr(v) and "." not in repr(v):
            return repr(v).replace("e", ".0e")  # PyYAML reads 1e-05 as text and 1.0e-05 as a number
        return str(v).lower() if isinstance(v, bool) else str(v)

    def lines(node: Dict[str, Any], indent: str) -> List[str]:
        out: List[str] = []
        for key, v in node.items():
            if isinstance(v, dict):
                out += [f"{indent}{key}:"] + lines(v, indent + "  ")
            elif isinstance(v, (list, tuple)):
                out += [f"{indent}{key}:"] + [f"{indent}  - {scalar(x)}" for x in v]
            else:
                out.append(f"{indent}{key}: {scalar(v)}")
        return out

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines(cfg, "")) + "\n", encoding="utf-8")
    if load_config(path) != cfg:
        raise ValueError(f"{path} does not read back as the configuration that was written")


def build_model_config(cfg: Dict[str, Any], tokenizer: CartesianMathTokenizer) -> CartesiaNetConfig:
    m = cfg.get("model", {})
    d = cfg.get("data", {})
    return CartesiaNetConfig(
        vocab_size=tokenizer.vocab_size,
        d_model=int(m.get("d_model", 256)),
        n_heads=int(m.get("n_heads", 8)),
        enc_layers=int(m.get("enc_layers", 4)),
        dec_layers=int(m.get("dec_layers", 6)),
        d_ff=int(m.get("d_ff", 1024)),
        max_seq_len=int(m.get("max_seq_len", 128)),
        num_numeric_dims=int(m.get("num_numeric_dims", 2)),
        num_fourier_bands=int(m.get("num_fourier_bands", 8)),
        raster_size=int(d.get("raster_resolution", DEFAULT_RASTER_SIZE)),
        patch_size=int(m.get("patch_size", 8)),
        dropout=float(m.get("dropout", 0.05)),
        without_input=str(m.get("without_input") or ""),
    )


# ---------------------------------------------------------------------------
# Cosine Warmup LR Schedule
# ---------------------------------------------------------------------------


def compute_cosine_warmup_lr(
    step: int,
    base_lr: float,
    warmup_steps: int,
    total_steps: int,
    min_lr_ratio: float = 0.1,
) -> float:
    if warmup_steps > 0 and step < warmup_steps:
        return base_lr * float(step + 1) / float(warmup_steps)
    denom = max(1, total_steps - warmup_steps)
    progress = min(1.0, max(0.0, float(step - warmup_steps) / float(denom)))
    cosine = 0.5 * (1.0 + math.cos(math.pi * progress))
    return base_lr * (min_lr_ratio + (1.0 - min_lr_ratio) * cosine)


# ---------------------------------------------------------------------------
# Dataset & Collation
# ---------------------------------------------------------------------------


def load_records_split(
    dataset_dir: Path,
    val_ratio: float = 0.1,
    seed: int = 2026,
    verify_checksums: bool = True,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    records = list(iter_dataset_records(dataset_dir, verify_checksums=verify_checksums))
    if len(records) < 2:
        raise ValueError(f"Dataset at {dataset_dir} has fewer than 2 records ({len(records)})")
    val_idx, train_idx = legacy_split_indices(len(records), val_ratio, seed)
    return [records[i] for i in train_idx], [records[i] for i in val_idx]


def legacy_split_indices(num_records: int, val_ratio: float = 0.1, seed: int = 2026) -> Tuple[List[int], List[int]]:
    """(validation, training) record positions of the random split used by the released checkpoints.

    Depends only on the number of records, so held-out records of a large corpus can be found without
    loading it. Targets are not deduplicated: most validation targets of the physics corpora also
    occur in training. New runs use `splits.py` instead.
    """
    order = list(range(num_records))
    random.Random(seed).shuffle(order)
    val_count = max(1, int(round(num_records * val_ratio)))
    if num_records >= 10:
        val_count = max(2, val_count)
    return order[:val_count], order[val_count:] or order


_TRAINING_FIELDS = (
    "id", "sample_type", "family", "task", "points", "raster_u8_b64", "raster_shape", "token_ids", "target_is_equation",
)
# Generator 0.2 scaled the time window of these systems with the coefficient (see `physics_data.py`).
UNIDENTIFIABLE_SAMPLE_TYPES = ("pde_heat", "pde_wave")


def corpus_digest(dataset_dirs: Sequence[Path]) -> str:
    """SHA-256 over the shard checksums listed in the manifests."""
    h = hashlib.sha256()
    for d in dataset_dirs:
        manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
        for shard in manifest["shards"]:
            h.update(shard["sha256"].encode("ascii"))
    return h.hexdigest()


def resolve_split_spec(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Read `data.split` of a config: {"scheme": ..., "explicit": bool, "config": options}."""
    raw = cfg.get("data", {}).get("split")
    if raw is None:
        return {"scheme": SCHEME_HASH, "explicit": False, "config": SplitConfig().to_dict()}
    opts = dict(raw)
    scheme = opts.pop("scheme", SCHEME_HASH)
    if scheme == SCHEME_HASH:
        return {"scheme": scheme, "explicit": True, "config": SplitConfig.from_dict(opts).to_dict()}
    if scheme == SCHEME_LEGACY:
        config = {"val_ratio": float(opts.pop("val_ratio", 0.1)), "seed": int(opts.pop("seed", cfg.get("seed", 2026)))}
        if opts:
            raise ValueError(f"unknown split options: {sorted(opts)}")
        return {"scheme": scheme, "explicit": True, "config": config}
    raise ValueError(f"unknown split scheme {scheme!r}")


def load_training_split(
    dataset_dirs: Sequence[Path],
    spec: Dict[str, Any],
    verify_checksums: bool = True,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    """Load (train, val) records and the description of the split that goes into the checkpoint."""
    tok = CartesianMathTokenizer()

    def stream():
        for d in dataset_dirs:
            for rec in iter_dataset_records(d, verify_checksums=verify_checksums):
                yield {k: rec[k] for k in _TRAINING_FIELDS if k in rec}

    if spec["scheme"] == SCHEME_HASH:
        split_cfg = SplitConfig.from_dict(spec["config"])
        res = split_records(stream(), split_cfg, tok)
        train_records, val_records = res.records[TRAIN], res.records[VAL]
        if not train_records or not val_records:
            raise ValueError(
                f"split leaves {len(train_records)} training and {len(val_records)} validation records; "
                "use a larger dataset or a larger data.split.val_ratio"
            )
        train_hashes = assert_trainable(train_records, split_cfg, tok)
        counts = {tier: len(v) for tier, v in res.records.items()}
        dropped = res.duplicates_dropped
    else:
        records = list(stream())
        if len(records) < 2:
            raise ValueError(f"dataset has fewer than 2 records ({len(records)})")
        val_idx, train_idx = legacy_split_indices(len(records), spec["config"]["val_ratio"], spec["config"]["seed"])
        train_records, val_records = [records[i] for i in train_idx], [records[i] for i in val_idx]
        train_hashes = [target_hash(r, tok) for r in train_records]
        counts = {TRAIN: len(train_records), VAL: len(val_records)}
        dropped = {}
    packed = pack_hashes(train_hashes)
    info = {
        "scheme": spec["scheme"],
        "config": spec["config"],
        "corpus_sha256": corpus_digest(dataset_dirs),
        "dataset_ids": [d.name for d in dataset_dirs],
        "counts": counts,
        "duplicates_dropped": dropped,
        "num_train_targets": len(packed) // 8,
        "train_targets_sha256": hashlib.sha256(packed).hexdigest(),
        "train_target_hashes": packed,
    }
    return train_records, val_records, info


def split_mismatch(saved: Dict[str, Any], current: Dict[str, Any]) -> Optional[str]:
    """Name the first respect in which two split descriptions differ, or None."""
    for key in ("scheme", "config", "corpus_sha256", "train_targets_sha256"):
        if saved.get(key) != current.get(key):
            return key
    return None


def adapt_points(points: Sequence[Sequence[float]], num_dims: int) -> List[List[float]]:
    """Fit point columns to the model input width.

    (x, y) becomes (x, 0, y) for a 3-column model: the last column stays the dependent variable and
    the time column is zero. Dropping the time column of a (x, t, u) record would make its
    coefficients unidentifiable, so that direction is an error.
    """
    width = len(points[0])
    if width == num_dims:
        return [list(p) for p in points]
    if width == 2 and num_dims == 3:
        return [[a, 0.0, b] for a, b in points]
    raise ValueError(
        f"records with {width}-column points cannot be used by a model with num_numeric_dims={num_dims}; "
        "set model.num_numeric_dims to match the dataset"
    )


def epoch_order(num_records: int, seed: int, epoch: int) -> List[int]:
    """Shuffled record positions for one epoch; a pure function of its arguments."""
    order = list(range(num_records))
    random.Random(f"epoch-order:{seed}:{epoch}").shuffle(order)
    return order


def batch_indices(step: int, num_records: int, batch_size: int, seed: int,
                  _cache: Dict[Tuple[int, int, int], List[int]] = {}) -> List[int]:
    """Record positions of the batch consumed by optimizer step `step` (0-based)."""
    per_epoch = max(1, math.ceil(num_records / batch_size))
    epoch, pos = divmod(step, per_epoch)
    key = (num_records, seed, epoch)
    if key not in _cache:
        _cache.clear()
        _cache[key] = epoch_order(num_records, seed, epoch)
    return _cache[key][pos * batch_size : (pos + 1) * batch_size]


if torch is not None:

    class CartesianSymbolicDataset(Dataset):
        """In-memory PyTorch Dataset over verified `data_factory` records."""

        def __init__(
            self,
            records: Sequence[Dict[str, Any]],
            max_seq_len: int = 128,
            raster_size: int = DEFAULT_RASTER_SIZE,
            num_numeric_dims: int = 2,
        ) -> None:
            self.records = list(records)
            self.num_numeric_dims = num_numeric_dims
            self.max_seq_len = max_seq_len
            self.raster_size = raster_size

        def __len__(self) -> int:
            return len(self.records)

        def __getitem__(self, idx: int) -> Dict[str, Any]:
            rec = self.records[idx]
            points = torch.tensor(adapt_points(rec["points"], self.num_numeric_dims), dtype=torch.float32)
            if np is not None:
                raster_arr = decode_raster_numpy(rec["raster_u8_b64"], self.raster_size)
                raster = torch.from_numpy(raster_arr).unsqueeze(0)
            else:
                raster_list = decode_raster_u8(rec["raster_u8_b64"], self.raster_size)
                raster = torch.tensor(raster_list, dtype=torch.float32).unsqueeze(0)
            token_ids = rec["token_ids"][: self.max_seq_len]
            return {
                "points": points,
                "raster": raster,
                "token_ids": torch.tensor(token_ids, dtype=torch.long),
            }

    def make_collate_fn(pad_id: int):
        def _collate(batch: List[Dict[str, Any]]) -> Dict[str, torch.Tensor]:
            points = torch.stack([b["points"] for b in batch], dim=0)
            raster = torch.stack([b["raster"] for b in batch], dim=0)
            max_len = max(b["token_ids"].numel() for b in batch)
            bsz = len(batch)
            tokens = torch.full((bsz, max_len), pad_id, dtype=torch.long)
            for i, b in enumerate(batch):
                seq = b["token_ids"]
                tokens[i, : seq.numel()] = seq
            return {"points": points, "raster": raster, "tokens": tokens}

        return _collate


# ---------------------------------------------------------------------------
# Grammar-Constrained Greedy & Beam Decoding + Evaluation Callback
# ---------------------------------------------------------------------------


def _apply_mask_to_scores(scores: List[float], mask: List[bool]) -> List[float]:
    return [s if ok else -1e30 for s, ok in zip(scores, mask)]


def _log_softmax_py(vals: List[float]) -> List[float]:
    m = max(vals)
    exps = [math.exp(v - m) if v > -1e20 else 0.0 for v in vals]
    s = sum(exps)
    log_s = math.log(max(s, 1e-30))
    return [(v - m - log_s) if v > -1e20 else -1e30 for v in vals]


def dry_run_grammar_decode_check(
    tokenizer: CartesianMathTokenizer,
    records: Sequence[Dict[str, Any]],
    max_seq_len: int = 128,
    beam_size: int = 3,
) -> Dict[str, float]:
    """Pure-Python verification of grammar-constrained greedy & beam decoding logic."""
    rng = random.Random(42)
    max_body_tokens = max(4, max_seq_len - 3)
    greedy_valid = 0
    beam_valid = 0
    total = min(len(records), 8)

    for rec in records[:total]:
        task_id = tokenizer.tok_to_id[rec["task"]]

        # Greedy decode with random logits under exact grammar mask
        seq = [tokenizer.bos_id, task_id]
        state = GrammarState()
        for step in range(max_body_tokens + 1):
            remaining = max(0, max_body_tokens - step)
            mask = tokenizer.valid_next_token_mask(state, remaining_budget=remaining)
            logits = [rng.gauss(0.0, 1.0) for _ in range(tokenizer.vocab_size)]
            masked = _apply_mask_to_scores(logits, mask)
            next_id = max(range(tokenizer.vocab_size), key=lambda i: masked[i])
            seq.append(next_id)
            state = tokenizer.step_grammar(state, next_id)
            if state.done:
                break
        if verify_grammar_sequence(seq, tokenizer):
            greedy_valid += 1

        # Beam decode with beam_size under exact grammar mask
        beams: List[Tuple[float, List[int], GrammarState]] = [(0.0, [tokenizer.bos_id, task_id], GrammarState())]
        for step in range(max_body_tokens + 1):
            remaining = max(0, max_body_tokens - step)
            if all(st.done for _, _, st in beams):
                break
            candidates: List[Tuple[float, List[int], GrammarState]] = []
            for score, bseq, st in beams:
                if st.done:
                    candidates.append((score, bseq, st))
                    continue
                mask = tokenizer.valid_next_token_mask(st, remaining_budget=remaining)
                logits = [rng.gauss(0.0, 1.0) for _ in range(tokenizer.vocab_size)]
                log_probs = _log_softmax_py(_apply_mask_to_scores(logits, mask))
                valid_indices = [i for i, ok in enumerate(mask) if ok]
                valid_indices.sort(key=lambda i: log_probs[i], reverse=True)
                for tid in valid_indices[:beam_size]:
                    candidates.append((score + log_probs[tid], bseq + [tid], tokenizer.step_grammar(st, tid)))
            candidates.sort(key=lambda x: x[0], reverse=True)
            beams = candidates[:beam_size]
        best_seq = beams[0][1]
        if verify_grammar_sequence(best_seq, tokenizer):
            beam_valid += 1

    return {
        "greedy_syntax_validity": greedy_valid / max(1, total),
        "beam_syntax_validity": beam_valid / max(1, total),
        "evaluated_samples": float(total),
    }


if torch is not None:

    @torch.no_grad()
    def grammar_constrained_greedy_decode(
        model: nn.Module,
        tokenizer: CartesianMathTokenizer,
        points: torch.Tensor,
        raster: torch.Tensor,
        task_ids: Sequence[int],
        max_seq_len: int = 128,
    ) -> List[List[int]]:
        """Autoregressive greedy decode strictly masked by `CartesianMathTokenizer`."""
        model.eval()
        device = points.device
        bsz = points.shape[0]
        max_body_tokens = max(4, max_seq_len - 3)
        generated = [[tokenizer.bos_id, int(tid)] for tid in task_ids]
        states = [GrammarState() for _ in range(bsz)]
        memory = model.encode(points, raster)

        for step in range(max_body_tokens + 1):
            if all(st.done for st in states):
                break
            cur_tokens = torch.tensor(generated, dtype=torch.long, device=device)
            logits = model.decode(memory, cur_tokens)[:, -1, :]  # [B, V]
            remaining = max(0, max_body_tokens - step)

            for i in range(bsz):
                mask = tokenizer.valid_next_token_mask(states[i], remaining_budget=remaining)
                mask_t = torch.tensor(mask, dtype=torch.bool, device=device)
                masked_logits = logits[i].masked_fill(~mask_t, float("-inf"))
                next_id = int(torch.argmax(masked_logits).item())
                generated[i].append(next_id)
                states[i] = tokenizer.step_grammar(states[i], next_id)

        return generated

    @torch.no_grad()
    def grammar_constrained_beam_decode(
        model: nn.Module,
        tokenizer: CartesianMathTokenizer,
        point_single: torch.Tensor,
        raster_single: torch.Tensor,
        task_id: int,
        max_seq_len: int = 128,
        beam_size: int = 3,
    ) -> List[int]:
        """Best sequence found by `beam_hypotheses`."""
        return beam_hypotheses(
            model, tokenizer, point_single, raster_single, task_id, max_seq_len=max_seq_len, beam_size=beam_size
        )[0]

    @torch.no_grad()
    def beam_hypotheses(
        model: nn.Module,
        tokenizer: CartesianMathTokenizer,
        point_single: torch.Tensor,
        raster_single: torch.Tensor,
        task_id: int,
        max_seq_len: int = 128,
        beam_size: int = 3,
    ) -> List[List[int]]:
        """Grammar-constrained beam search for one example: up to `beam_size` sequences, best first."""
        model.eval()
        device = point_single.device
        max_body_tokens = max(4, max_seq_len - 3)
        beams: List[Tuple[float, List[int], GrammarState]] = [
            (0.0, [tokenizer.bos_id, int(task_id)], GrammarState())
        ]
        memory = model.encode(point_single.unsqueeze(0), raster_single.unsqueeze(0))

        for step in range(max_body_tokens + 1):
            if all(st.done for _, _, st in beams):
                break
            remaining = max(0, max_body_tokens - step)
            active = [(idx, b) for idx, b in enumerate(beams) if not b[2].done]
            finished = [b for b in beams if b[2].done]

            batch_tokens = torch.tensor([b[1] for _, b in active], dtype=torch.long, device=device)
            logits = model.decode(memory.expand(len(active), -1, -1), batch_tokens)[:, -1, :]  # [K, V]

            candidates: List[Tuple[float, List[int], GrammarState]] = list(finished)
            for row_i, (_, (score, seq, st)) in enumerate(active):
                mask = tokenizer.valid_next_token_mask(st, remaining_budget=remaining)
                mask_t = torch.tensor(mask, dtype=torch.bool, device=device)
                log_probs = F.log_softmax(logits[row_i].masked_fill(~mask_t, float("-inf")), dim=-1)
                k_eff = min(beam_size, int(mask_t.sum().item()))
                top_vals, top_ids = torch.topk(log_probs, k=k_eff)
                for lp, tid_t in zip(top_vals.tolist(), top_ids.tolist()):
                    next_seq = seq + [int(tid_t)]
                    next_st = tokenizer.step_grammar(st, int(tid_t))
                    candidates.append((score + lp, next_seq, next_st))

            # Normalize by length for fair beam ranking
            candidates.sort(key=lambda c: c[0] / max(1, len(c[1]) - 1), reverse=True)
            beams = candidates[:beam_size]

        return [seq for _, seq, _ in beams]

    @torch.no_grad()
    def evaluate_model(
        model: nn.Module,
        val_loader: DataLoader,
        tokenizer: CartesianMathTokenizer,
        device: torch.device,
        max_seq_len: int = 128,
        decode_samples: int = 8,
        beam_size: int = 1,
    ) -> Dict[str, float]:
        """Compute val loss, teacher-forced token accuracy, and grammar-constrained decode validity."""
        model.eval()
        total_loss = 0.0
        total_tokens = 0
        correct_tokens = 0
        decoded_total = 0
        decoded_valid = 0
        decoded_exact = 0

        for batch in val_loader:
            points = batch["points"].to(device)
            raster = batch["raster"].to(device)
            tokens = batch["tokens"].to(device)
            tgt_in = tokens[:, :-1]
            tgt_out = tokens[:, 1:].clone()
            # Ignore <TASK:...> prediction at position 0; supervise AST body + <EOS>
            tgt_out[:, 0] = tokenizer.pad_id

            logits = model(points, raster, tgt_in)
            loss = F.cross_entropy(
                logits.reshape(-1, logits.size(-1)),
                tgt_out.reshape(-1),
                ignore_index=tokenizer.pad_id,
                reduction="sum",
            )
            non_pad = tgt_out != tokenizer.pad_id
            n_tok = int(non_pad.sum().item())
            preds = logits.argmax(dim=-1)
            correct_tokens += int(((preds == tgt_out) & non_pad).sum().item())
            total_tokens += n_tok
            total_loss += float(loss.item())

            if decoded_total < decode_samples:
                take = min(decode_samples - decoded_total, points.size(0))
                sub_pts = points[:take]
                sub_rst = raster[:take]
                sub_tasks = [int(tokens[i, 1].item()) for i in range(take)]

                if beam_size > 1:
                    decoded_seqs = [
                        grammar_constrained_beam_decode(
                            model,
                            tokenizer,
                            sub_pts[i],
                            sub_rst[i],
                            sub_tasks[i],
                            max_seq_len=max_seq_len,
                            beam_size=beam_size,
                        )
                        for i in range(take)
                    ]
                else:
                    decoded_seqs = grammar_constrained_greedy_decode(
                        model,
                        tokenizer,
                        sub_pts,
                        sub_rst,
                        sub_tasks,
                        max_seq_len=max_seq_len,
                    )

                for i, pred_seq in enumerate(decoded_seqs):
                    decoded_total += 1
                    if verify_grammar_sequence(pred_seq, tokenizer):
                        decoded_valid += 1
                    gold = [int(t) for t in tokens[i].tolist() if int(t) != tokenizer.pad_id]
                    pred_clean = [int(t) for t in pred_seq if int(t) != tokenizer.pad_id]
                    if pred_clean == gold:
                        decoded_exact += 1

        model.train()
        return {
            "val_loss": total_loss / max(1, total_tokens),
            "token_accuracy": correct_tokens / max(1, total_tokens),
            "syntax_validity_rate": decoded_valid / max(1, decoded_total),
            "exact_match_rate": decoded_exact / max(1, decoded_total),
            "decoded_samples": float(decoded_total),
        }


# ---------------------------------------------------------------------------
# Atomic Resumable Checkpointing
# ---------------------------------------------------------------------------


def save_checkpoint_atomic(
    ckpt_path: Path,
    payload: Dict[str, Any],
) -> None:
    """Write PyTorch checkpoint atomically via temporary file + POSIX os.replace."""
    if torch is None:
        raise RuntimeError("PyTorch is required to save model checkpoints")
    ckpt_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=ckpt_path.parent, suffix=".pt.tmp")
    os.close(fd)
    try:
        torch.save(payload, tmp_name)
        with open(tmp_name, "rb") as f:
            os.fsync(f.fileno())
        os.replace(tmp_name, ckpt_path)
    finally:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)


def capture_rng_state() -> Dict[str, Any]:
    """States of every generator the training loop can draw from, as plain numbers and tensors (see checkpoint_io)."""
    numpy_state = None
    if np is not None:
        name, keys, *rest = np.random.get_state()
        numpy_state = (name, keys.tolist(), *rest)
    return {
        "python": random.getstate(),
        "numpy": numpy_state,
        "torch": torch.get_rng_state(),
        "cuda": torch.cuda.get_rng_state_all() if torch.cuda.is_available() else None,
    }


def restore_rng_state(state: Dict[str, Any]) -> None:
    random.setstate(state["python"])
    if np is not None and state.get("numpy") is not None:
        name, keys, *rest = state["numpy"]
        np.random.set_state((name, np.asarray(keys, dtype=np.uint32), *rest))
    # `map_location` may have moved these byte tensors to the GPU
    torch.set_rng_state(state["torch"].cpu())
    if state.get("cuda") is not None and torch.cuda.is_available():
        torch.cuda.set_rng_state_all([t.cpu() for t in state["cuda"]])


class _StopRequest:
    """Turn SIGINT/SIGTERM into a flag checked between steps, so checkpoints never hold half a step."""

    def __init__(self) -> None:
        self.requested = False
        self._previous: Dict[int, Any] = {}

    def __enter__(self) -> "_StopRequest":
        if threading.current_thread() is threading.main_thread():
            for sig in (signal.SIGINT, signal.SIGTERM):
                self._previous[sig] = signal.signal(sig, self._handle)
        return self

    def _handle(self, signum: int, _frame: Any) -> None:
        if self.requested and signum == signal.SIGINT:
            raise KeyboardInterrupt  # second Ctrl-C: stop now, without saving
        self.requested = True

    def __exit__(self, *_exc: Any) -> None:
        for sig, handler in self._previous.items():
            signal.signal(sig, handler)


def build_optimizer(model: Any, lr: float, weight_decay: float) -> Any:
    decay_params = []
    no_decay_params = []
    for name, param in model.named_parameters():
        if not param.requires_grad:
            continue
        if param.ndim < 2 or "norm" in name.lower() or "emb" in name.lower() or "pos" in name.lower():
            no_decay_params.append(param)
        else:
            decay_params.append(param)
    return torch.optim.AdamW(
        [
            {"params": decay_params, "weight_decay": weight_decay},
            {"params": no_decay_params, "weight_decay": 0.0},
        ],
        lr=lr,
        betas=(0.9, 0.95),
    )


# ---------------------------------------------------------------------------
# Main Training Loop & Dry-Run Verification
# ---------------------------------------------------------------------------


def run_training(
    cfg: Dict[str, Any],
    vault: CartesianVault,
    dataset_id: str,
    run_name: str,
    max_steps_override: Optional[int] = None,
    batch_size_override: Optional[int] = None,
    checkpoint_minutes: float = 15.0,
    checkpoint_steps: int = 500,
    eval_every: int = 250,
    beam_size: int = 1,
    resume: bool = True,
    stop_after_step: Optional[int] = None,
) -> Dict[str, Any]:
    """Train on `dataset_id` (or several, comma-separated).

    `stop_after_step` ends the session after that step with a checkpoint and leaves the learning-rate
    schedule unchanged; running the same command again continues the same trajectory.
    """
    if torch is None:
        raise RuntimeError(
            "PyTorch is not installed in this environment. Install `torch` (or run on Colab GPU) "
            "or invoke with `--dry-run` to validate config, vault, and grammar pipeline."
        )

    seed = int(cfg.get("seed", 2026))
    random.seed(seed)
    if np is not None:
        np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)

    tokenizer = CartesianMathTokenizer()
    model_cfg = build_model_config(cfg, tokenizer)
    train_cfg = cfg.get("training", {})

    base_lr = float(train_cfg.get("lr", 6.0e-4))
    weight_decay = float(train_cfg.get("weight_decay", 0.01))
    warmup_steps = int(train_cfg.get("warmup_steps", 2000))
    total_steps = int(max_steps_override if max_steps_override is not None else train_cfg.get("total_steps", 100000))
    batch_size = int(batch_size_override if batch_size_override is not None else train_cfg.get("batch_size", 64))
    grad_clip = float(train_cfg.get("grad_clip", 1.0))
    requested_precision = str(train_cfg.get("precision", "bf16")).lower()

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    use_amp = device.type == "cuda" and requested_precision in ("bf16", "fp16")
    if use_amp:
        if requested_precision == "bf16" and torch.cuda.is_bf16_supported():
            amp_dtype = torch.bfloat16
            use_scaler = False
        else:
            amp_dtype = torch.float16
            use_scaler = True
    else:
        amp_dtype = torch.float32
        use_scaler = False

    run_dir = vault.run_dir(run_name)
    ckpt_dir = run_dir / "checkpoints"
    latest_ckpt = ckpt_dir / "latest.pt"
    best_ckpt = ckpt_dir / "best.pt"
    state_json = run_dir / "run_state.json"
    metrics_log = run_dir / METRICS_FILE

    ckpt: Optional[Dict[str, Any]] = None
    if resume and latest_ckpt.exists():
        ckpt = load_checkpoint(latest_ckpt, device)

    split_spec = resolve_split_spec(cfg)
    if ckpt is not None and "split" not in ckpt:
        # Written before splits were recorded: it was trained on the random split with the run seed.
        if split_spec["explicit"] and split_spec["scheme"] != SCHEME_LEGACY:
            raise ValueError(
                f"{latest_ckpt} was trained on the {SCHEME_LEGACY} split; continuing it on {split_spec['scheme']} "
                "would leave its earlier training targets in the held-out tiers. Use a new --run-name."
            )
        split_spec = {"scheme": SCHEME_LEGACY, "explicit": False, "config": {"val_ratio": 0.1, "seed": seed}}
        print(f"[Implicate Trainer] {latest_ckpt} records no split; continuing on {SCHEME_LEGACY}.")
    dataset_dirs = [vault.root / "datasets" / d.strip() for d in dataset_id.split(",") if d.strip()]
    train_records, val_records, split_info = load_training_split(dataset_dirs, split_spec)
    if ckpt is not None and "split" in ckpt:
        differs = split_mismatch(ckpt["split"], split_info)
        if differs is not None:
            raise ValueError(
                f"{latest_ckpt} was trained on a different split ({differs} changed). Resuming could train on "
                "records it reports as held out. Use the original dataset and split, or a new --run-name."
            )
    print(f"[Implicate Trainer] Split {split_info['scheme']}: {split_info['counts']}")

    data_warnings: List[str] = []
    affected = sum(1 for r in train_records if r.get("sample_type") in UNIDENTIFIABLE_SAMPLE_TYPES)
    if affected:
        data_warnings.append(
            f"{affected} of {len(train_records)} training records come from the pde_data.py 0.2 heat/wave generators, "
            "whose inputs do not determine the coefficient in the label; use physics_data.py for new runs"
        )
        print(f"[Implicate Trainer] WARNING: {data_warnings[-1]}", file=sys.stderr)

    collate_fn = make_collate_fn(tokenizer.pad_id)
    ds_args = (model_cfg.max_seq_len, model_cfg.raster_size, model_cfg.num_numeric_dims)
    train_ds = CartesianSymbolicDataset(train_records, *ds_args)
    val_ds = CartesianSymbolicDataset(val_records, *ds_args)
    batch_size = min(batch_size, len(train_ds))
    # Private generator: creating a DataLoader iterator draws a seed, which must not advance the global RNG.
    val_loader = DataLoader(
        val_ds,
        batch_size=min(batch_size, len(val_ds)),
        shuffle=False,
        drop_last=False,
        collate_fn=collate_fn,
        generator=torch.Generator(),
    )

    model = CartesiaNetV0(model_cfg).to(device)
    optimizer = build_optimizer(model, lr=base_lr, weight_decay=weight_decay)
    scaler = torch.amp.GradScaler("cuda", enabled=use_scaler)

    start_step = 0
    best_val_loss = float("inf")
    data_state = {"seed": seed, "batch_size": batch_size, "num_records": len(train_ds)}
    hyperparameters = {
        "lr": base_lr, "weight_decay": weight_decay, "warmup_steps": warmup_steps, "total_steps": total_steps,
        "grad_clip": grad_clip, "precision": requested_precision, "dropout": model_cfg.dropout,
    }
    if ckpt is not None:
        model.load_state_dict(ckpt["model_state_dict"])
        optimizer.load_state_dict(ckpt["optimizer_state_dict"])
        if use_scaler and ckpt.get("scaler_state_dict") is not None:
            scaler.load_state_dict(ckpt["scaler_state_dict"])
        start_step = int(ckpt.get("step", 0))
        best_val_loss = float(ckpt.get("best_val_loss", float("inf")))
        if ckpt.get("rng_state") is None:
            print("[Implicate Trainer] Checkpoint has no RNG state: this resume is not an exact continuation.")
        else:
            restore_rng_state(ckpt["rng_state"])
        if ckpt.get("data_state") not in (None, data_state):
            print(
                f"[Implicate Trainer] Data order changed ({ckpt['data_state']} -> {data_state}): "
                "this resume is not an exact continuation."
            )
        saved = ckpt.get("hyperparameters") or hyperparameters
        changed = sorted(k for k in hyperparameters if saved.get(k) != hyperparameters[k])
        if changed:
            print(
                "[Implicate Trainer] Changed since the checkpoint: "
                + ", ".join(f"{k} {saved.get(k)} -> {hyperparameters[k]}" for k in changed)
                + ". This resume is not an exact continuation."
            )
        # A weight decay stored in the optimizer state would silently override the configured one.
        for group, decay in zip(optimizer.param_groups, (weight_decay, 0.0)):
            group["weight_decay"] = decay
        print(f"[Implicate Trainer] Resumed `{run_name}` from {latest_ckpt} at step {start_step}.")
    else:
        num_params = sum(p.numel() for p in model.parameters())
        print(
            f"[Implicate Trainer] Initialized CartesiaNetV0 "
            f"({num_params / 1e6:.2f}M params) on {device} (precision={amp_dtype})."
        )

    def _save_state(step_num: int, metrics: Dict[str, float], is_best: bool = False) -> None:
        payload = {
            "step": step_num,
            "best_val_loss": best_val_loss,
            "vocab_size": tokenizer.vocab_size,
            "config": cfg,
            "model_state_dict": model.state_dict(),
            "optimizer_state_dict": optimizer.state_dict(),
            "scaler_state_dict": scaler.state_dict() if use_scaler else None,
            "metrics": metrics,
            "rng_state": capture_rng_state(),
            "data_state": data_state,
            "hyperparameters": hyperparameters,
            "split": split_info,
            "data_warnings": data_warnings,
            "saved_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        }
        # best.pt first: a session that dies in between repeats the step and writes both. In the other order
        # latest.pt would already hold the new lowest loss, and best.pt would stay behind for good.
        if is_best:
            save_checkpoint_atomic(best_ckpt, payload)
        save_checkpoint_atomic(latest_ckpt, payload)
        vault.write_json_atomic(
            state_json,
            {
                "run_name": run_name,
                "dataset_id": dataset_id,
                "step": step_num,
                "total_steps": total_steps,
                "best_val_loss": best_val_loss,
                "last_metrics": metrics,
                "split": {k: v for k, v in split_info.items() if k != "train_target_hashes"},
                "latest_checkpoint": str(latest_ckpt),
                "updated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            },
        )

    model.train()
    last_ckpt_wall = time.monotonic()
    step = start_step
    last_metrics: Dict[str, float] = {}
    end_step = total_steps if stop_after_step is None else min(total_steps, stop_after_step)
    saved_step = start_step
    if start_step < end_step:
        append_event(
            metrics_log, "session", from_step=start_step, total_steps=total_steps, dataset_id=dataset_id,
            hyperparameters=hyperparameters, batch_size=batch_size, seed=seed, device=str(device), torch=str(torch.__version__),
        )

    with _StopRequest() as stop:
        while step < end_step and not stop.requested:
            batch = collate_fn([train_ds[i] for i in batch_indices(step, len(train_ds), batch_size, seed)])

            lr_now = compute_cosine_warmup_lr(step, base_lr, warmup_steps, total_steps)
            for pg in optimizer.param_groups:
                pg["lr"] = lr_now

            points = batch["points"].to(device)
            raster = batch["raster"].to(device)
            tokens = batch["tokens"].to(device)
            tgt_in = tokens[:, :-1]
            tgt_out = tokens[:, 1:].clone()
            tgt_out[:, 0] = tokenizer.pad_id

            optimizer.zero_grad(set_to_none=True)
            with torch.amp.autocast(device_type=device.type, dtype=amp_dtype, enabled=use_amp):
                logits = model(points, raster, tgt_in)
                loss = F.cross_entropy(
                    logits.reshape(-1, logits.size(-1)),
                    tgt_out.reshape(-1),
                    ignore_index=tokenizer.pad_id,
                )

            if use_scaler:
                scaler.scale(loss).backward()
                scaler.unscale_(optimizer)
                grad_norm = float(torch.nn.utils.clip_grad_norm_(model.parameters(), grad_clip).item())
                scaler.step(optimizer)
                scaler.update()
            else:
                loss.backward()
                grad_norm = float(torch.nn.utils.clip_grad_norm_(model.parameters(), grad_clip).item())
                optimizer.step()

            step += 1
            last_metrics = {
                "train_loss": float(loss.item()),
                "lr": lr_now,
                "grad_norm": grad_norm,
            }

            if step % max(1, eval_every) == 0 or step == total_steps:
                eval_metrics = evaluate_model(
                    model,
                    val_loader,
                    tokenizer,
                    device=device,
                    max_seq_len=model_cfg.max_seq_len,
                    beam_size=beam_size,
                )
                last_metrics.update(eval_metrics)
                is_best = eval_metrics["val_loss"] < best_val_loss
                if is_best:
                    best_val_loss = eval_metrics["val_loss"]
                print(
                    f"[step {step:>6d}/{total_steps}] "
                    f"train_loss={last_metrics['train_loss']:.4f} "
                    f"val_loss={eval_metrics['val_loss']:.4f} "
                    f"tok_acc={eval_metrics['token_accuracy']*100:.1f}% "
                    f"syntax_valid={eval_metrics['syntax_validity_rate']*100:.1f}% "
                    f"lr={lr_now:.2e}"
                )
                # Before the checkpoint: if the session dies in between, the step is repeated and the line cancelled.
                append_event(metrics_log, "evaluation", step=step, best_val_loss=best_val_loss, last_metrics=last_metrics)
                _save_state(step, last_metrics, is_best=is_best)
                saved_step = step
                last_ckpt_wall = time.monotonic()
            elif (
                (checkpoint_steps > 0 and step % checkpoint_steps == 0)
                or (checkpoint_minutes > 0 and (time.monotonic() - last_ckpt_wall) >= checkpoint_minutes * 60.0)
            ):
                _save_state(step, last_metrics, is_best=False)
                saved_step = step
                last_ckpt_wall = time.monotonic()
                print(f"[Implicate Trainer] Atomic checkpoint saved at step {step} -> {latest_ckpt}")
        if step > saved_step:
            _save_state(step, last_metrics, is_best=False)
        if step < total_steps:
            print(f"[Implicate Trainer] Stopped at step {step}/{total_steps}; checkpoint -> {latest_ckpt}")

    return {"step": step, "best_val_loss": best_val_loss, "metrics": last_metrics, "run_dir": str(run_dir)}


def run_dry_run(config_path: Path) -> None:
    """Safe end-to-end verification of config, vault dataset, grammar decoding, and optional 2 torch steps."""
    cfg = load_config(config_path)
    tokenizer = CartesianMathTokenizer()
    model_cfg = build_model_config(cfg, tokenizer)
    assert model_cfg.vocab_size == tokenizer.vocab_size

    # Verify LR schedule monotonicity during warmup and decay afterwards
    lr_start = compute_cosine_warmup_lr(0, 6e-4, 2000, 100000)
    lr_peak = compute_cosine_warmup_lr(1999, 6e-4, 2000, 100000)
    lr_end = compute_cosine_warmup_lr(100000, 6e-4, 2000, 100000)
    assert lr_start < lr_peak and lr_end < lr_peak

    with tempfile.TemporaryDirectory(prefix="cartesian_train_dryrun_") as tmpdir:
        vault = CartesianVault(root=tmpdir)
        dataset_id = "dryrun_synth_64"
        generate_dataset(vault, dataset_id=dataset_id, num_samples=64, shard_size=32, seed=2026)
        dataset_dir = vault.root / "datasets" / dataset_id
        train_recs, val_recs = load_records_split(dataset_dir, val_ratio=0.15, seed=2026)

        decode_stats = dry_run_grammar_decode_check(
            tokenizer, val_recs, max_seq_len=model_cfg.max_seq_len, beam_size=3
        )
        assert decode_stats["greedy_syntax_validity"] == 1.0
        assert decode_stats["beam_syntax_validity"] == 1.0
        dry_split = {"scheme": SCHEME_HASH, "val_ratio": 0.2}
        _, _, dry_info = load_training_split([dataset_dir], resolve_split_spec({"data": {"split": dry_split}}))
        assert dry_info["counts"][TRAIN] > 0 and dry_info["counts"][VAL] > 0

        if torch is not None:
            # Run 2 real training steps + atomic checkpoint + reload + grammar decode!
            dry_cfg = dict(cfg)
            dry_cfg["model"] = dict(cfg.get("model", {}))
            dry_cfg["data"] = {**cfg.get("data", {}), "split": dry_split}
            dry_cfg["model"].update({"d_model": 64, "n_heads": 4, "enc_layers": 2, "dec_layers": 2, "d_ff": 128})
            res = run_training(
                cfg=dry_cfg,
                vault=vault,
                dataset_id=dataset_id,
                run_name="dryrun_check",
                max_steps_override=2,
                batch_size_override=8,
                checkpoint_minutes=15.0,
                checkpoint_steps=1,
                eval_every=2,
                beam_size=2,
                resume=False,
            )
            assert res["step"] == 2
            assert res["metrics"]["syntax_validity_rate"] == 1.0
            print(
                f"[Implicate Trainer] DRY-RUN OK (PyTorch {torch.__version__}) — "
                f"2 training steps + atomic checkpoint + grammar beam decode verified "
                f"(syntax_validity=100.0%, train_loss={res['metrics']['train_loss']:.4f})."
            )
        else:
            print(
                f"[Implicate Trainer] DRY-RUN OK (Pure Python, torch not installed) — "
                f"config={config_path.name}, pretrained_weights=None, "
                f"train/val={len(train_recs)}/{len(val_recs)}, "
                f"greedy_syntax_validity={decode_stats['greedy_syntax_validity']*100:.1f}%, "
                f"beam_syntax_validity={decode_stats['beam_syntax_validity']*100:.1f}%."
            )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Project Cartesian resumable PyTorch trainer for CartesiaNetV0."
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH, help="YAML training config path.")
    parser.add_argument(
        "--dataset-id", default=None, help="Dataset ID inside CartesianVault/datasets/; several may be comma-separated."
    )
    parser.add_argument("--run-name", default=None, help="Run name inside CartesianVault/runs/.")
    parser.add_argument("--vault-root", default=None, help="Optional vault root override (Drive or local).")
    parser.add_argument("--max-steps", type=int, default=None, help="Override total training steps.")
    parser.add_argument("--batch-size", type=int, default=None, help="Override batch size.")
    parser.add_argument("--checkpoint-minutes", type=float, default=15.0, help="Wall-clock checkpoint interval.")
    parser.add_argument("--checkpoint-steps", type=int, default=500, help="Step-based checkpoint interval.")
    parser.add_argument("--eval-every", type=int, default=250, help="Evaluation cadence in steps.")
    parser.add_argument("--beam-size", type=int, default=1, help="Beam width for grammar-constrained eval.")
    parser.add_argument(
        "--stop-after-step", type=int, default=None,
        help="Checkpoint and exit after this step without changing the LR schedule; rerun to continue exactly.",
    )
    parser.add_argument("--no-resume", action="store_true", help="Ignore existing latest.pt checkpoint.")
    parser.add_argument("--dry-run", action="store_true", help="Verify config, dataset, and 2 steps (if torch present).")
    args = parser.parse_args(argv)

    if args.dry_run:
        run_dry_run(args.config)
        return 0

    cfg = load_config(args.config)
    vault = CartesianVault(root=args.vault_root)
    dataset_id = args.dataset_id or str(cfg.get("data", {}).get("dataset_id", "math_symbolic_v0_nano"))
    run_name = args.run_name or str(cfg.get("experiment_name", "implicate_v0_nano"))

    run_training(
        cfg=cfg,
        vault=vault,
        dataset_id=dataset_id,
        run_name=run_name,
        max_steps_override=args.max_steps,
        batch_size_override=args.batch_size,
        checkpoint_minutes=args.checkpoint_minutes,
        checkpoint_steps=args.checkpoint_steps,
        eval_every=args.eval_every,
        beam_size=args.beam_size,
        resume=not args.no_resume,
        stop_after_step=args.stop_after_step,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
