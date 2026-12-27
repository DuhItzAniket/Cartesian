"""Numerical parity of the C++ Implicate runtime with the PyTorch model.

The model (`model_spec.CartesiaNetV0`) is exported by `export_native.py`, the same prompts are run through
PyTorch and through `test_implicate_rt`, and the logits of every prefix are compared. The gate of issue 16 is
max |dlogit| < 1e-3 over 1,000 prompts; it applies to the FP32 path. INT8 is an approximation that does not
meet the gate: its deviation from FP32 is reported, and the INT8 path is compared with an independent
implementation of the same quantisation (`functional_logits`).

Without PyTorch, NumPy or a C++ compiler the tests are skipped. In that case parity is still covered by the
C++ suite, which compares with the PyTorch logits stored in `engines/implicate-rt/src/reference_logits.inc`.

    python -m unittest discover -s research-ai/tests -p 'test_native_parity.py' -v
    python research-ai/tests/test_native_parity.py --measure --train-steps 600 --prompts 1000
    python research-ai/tests/test_native_parity.py --measure --checkpoint best.pt --prompts 1000 --out parity.json
    python research-ai/tests/test_native_parity.py --write-reference

With `--checkpoint` the weights of a training run are compared, and the exit status is 1 if the FP32 gate fails.

`CARTESIAN_IMPLICATE_RT_BIN` names an existing `test_implicate_rt`; otherwise it is compiled.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    import numpy as np
    import torch
except ImportError:
    np = None  # type: ignore
    torch = None  # type: ignore

_REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO_ROOT / "research-ai"))

_RT_DIR = _REPO_ROOT / "engines" / "implicate-rt"
_REFERENCE_PATH = _RT_DIR / "src" / "reference_logits.inc"
_CXX = shutil.which("g++") or shutil.which("clang++")
_PREBUILT = os.environ.get("CARTESIAN_IMPLICATE_RT_BIN")

if torch is None:
    _SKIP_REASON: Optional[str] = "PyTorch and NumPy are required to compare the C++ runtime with the PyTorch model"
elif _CXX is None and not _PREBUILT:
    _SKIP_REASON = "A C++23 compiler or CARTESIAN_IMPLICATE_RT_BIN is required"
else:
    _SKIP_REASON = None

if torch is not None:
    import torch.nn.functional as F

    from cartesian_ai import data_factory
    from cartesian_ai.export_native import export_from_pytorch_checkpoint
    from cartesian_ai.model_spec import CartesiaNetConfig, CartesiaNetV0
    from cartesian_ai.tokenizer import CartesianMathTokenizer, GrammarState
    from cartesian_ai.train import grammar_constrained_beam_decode, grammar_constrained_greedy_decode

LOGIT_GATE = 1e-3
NUM_GATE_PROMPTS = 1000


# ---------------------------------------------------------------------------
# Runtime binary, export and prompt files
# ---------------------------------------------------------------------------


def build_runtime(out_dir: Path) -> Path:
    if _PREBUILT:
        return Path(_PREBUILT)
    out = out_dir / "test_implicate_rt"
    cmd = [str(_CXX), "-std=c++23", "-O3", "-pthread", "-I", str(_RT_DIR / "include")]
    cmd += [str(_RT_DIR / "src" / name) for name in ("implicate_rt.cpp", "test_implicate_rt.cpp")]
    subprocess.run(cmd + ["-o", str(out)], check=True, capture_output=True, text=True)
    return out


def run_runtime(binary: Path, args: Sequence[str]) -> str:
    proc = subprocess.run([str(binary), *args], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"{binary.name} {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


def export_model(model: Any, work_dir: Path, name: str) -> Path:
    """Export through a checkpoint, as in production."""
    cfg = model.cfg
    keys = ("d_model", "n_heads", "enc_layers", "dec_layers", "d_ff", "max_seq_len")
    ckpt = work_dir / f"{name}.pt"
    torch.save(
        {
            "model_state_dict": model.state_dict(),
            "config": {"model": {k: getattr(cfg, k) for k in keys}},
            "vocab_size": cfg.vocab_size,
        },
        ckpt,
    )
    out = work_dir / f"{name}.ctsn"
    export_from_pytorch_checkpoint(ckpt, out)
    return out


Prompt = Tuple[Any, Any, List[int]]  # points [N, 2], raster [S, S], token IDs


def write_prompts(path: Path, prompts: Sequence[Prompt]) -> None:
    with path.open("wb") as f:
        f.write(b"CTSNPRM1" + struct.pack("<I", len(prompts)))
        for points, raster, tokens in prompts:
            f.write(struct.pack("<2I", *points.shape) + points.astype("<f4").tobytes())
            f.write(struct.pack("<I", raster.size) + raster.astype("<f4").tobytes())
            f.write(struct.pack("<I", len(tokens)) + np.asarray(tokens, dtype="<u4").tobytes())


# ---------------------------------------------------------------------------
# Data and models
# ---------------------------------------------------------------------------


def make_records(count: int, seed: int) -> List[Prompt]:
    """Samples of the three symbolic tasks of `data_factory`, in the form seen by the model."""
    tokenizer = CartesianMathTokenizer()
    rng = random.Random(seed)
    generators = (
        data_factory.generate_explicit_1d_sample,
        data_factory.generate_implicit_2d_sample,
        data_factory.generate_symbolic_diff_sample,
    )
    out: List[Prompt] = []
    for i in range(count):
        rec = generators[i % len(generators)](i, rng, tokenizer)
        points = np.asarray(rec["points"], dtype=np.float32)
        raster = data_factory.decode_raster_numpy(rec["raster_u8_b64"])
        out.append((points, raster, list(rec["token_ids"])))
    return out


def make_records_for(cfg: Any, count: int, seed: int) -> List[Prompt]:
    """Prompts for a trained checkpoint: half symbolic, half physics, with the number of columns it expects."""
    from cartesian_ai import physics_data
    from cartesian_ai.evaluate import fresh_legacy_records
    from cartesian_ai.train import adapt_points

    tokenizer, rng = CartesianMathTokenizer(), random.Random(seed)
    half = count // 2
    if cfg.num_numeric_dims == 3:
        systems = physics_data.PHYSICS_SYSTEMS_V1
        physics = [physics_data.generate_physics_sample(i, rng, tokenizer, systems[i % len(systems)], 0.01) for i in range(half)]
    else:
        legacy = [r for r in fresh_legacy_records("physics-45m", seed, math.ceil(half / 6)) if r["sample_type"] not in
                  ("explicit_1d", "implicit_2d", "symbolic_diff")]
        physics = rng.sample(legacy, half)
    out = make_records(count - half, seed)
    out += [(np.asarray(r["points"], dtype=np.float32), data_factory.decode_raster_numpy(r["raster_u8_b64"]),
             list(r["token_ids"])) for r in physics]
    out = [(np.asarray(adapt_points(p.tolist(), cfg.num_numeric_dims), dtype=np.float32), r, t[: cfg.max_seq_len])
           for p, r, t in out]
    rng.shuffle(out)
    return out


def collate(prompts: Sequence[Prompt], pad_id: int = 0) -> Tuple[Any, Any, Any]:
    longest = max(len(p[2]) for p in prompts)
    tokens = torch.full((len(prompts), longest), pad_id, dtype=torch.long)
    for i, p in enumerate(prompts):
        tokens[i, : len(p[2])] = torch.tensor(p[2])
    points = torch.from_numpy(np.stack([p[0] for p in prompts]))
    raster = torch.from_numpy(np.stack([p[1] for p in prompts])).unsqueeze(1)
    return points, raster, tokens


def make_model(train_steps: int, seed: int = 2026, train_records: int = 1500, **overrides: Any) -> Any:
    """Randomly initialised `CartesiaNetV0`, trained for `train_steps` steps on factory samples."""
    params: Dict[str, Any] = dict(d_model=64, n_heads=4, enc_layers=2, dec_layers=2, d_ff=192, max_seq_len=64)
    params.update(overrides)
    torch.manual_seed(seed)
    model = CartesiaNetV0(CartesiaNetConfig(**params))
    if train_steps > 0:
        records = make_records(train_records, seed + 1)
        opt = torch.optim.AdamW(model.parameters())
        pick = random.Random(seed + 2)
        model.train()
        for step in range(train_steps):
            for group in opt.param_groups:
                group["lr"] = 2e-3 * min(1.0, (step + 1) / 50.0)
            points, raster, tokens = collate(pick.sample(records, 32))
            target = tokens[:, 1:].clone()
            target[:, 0] = 0  # the task token is given, not predicted (as in train.py)
            logits = model(points, raster, tokens[:, :-1])
            loss = F.cross_entropy(logits.flatten(0, 1), target.flatten(), ignore_index=0)
            opt.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
    return model.eval()


def pytorch_logits(model: Any, prompts: Sequence[Prompt], batch: int = 50) -> List[Any]:
    """FP32 logits `[len(tokens), vocab]` of each prompt."""
    out: List[Any] = []
    with torch.no_grad():
        for i in range(0, len(prompts), batch):
            chunk = prompts[i : i + batch]
            logits = model(*collate(chunk)).numpy()
            out.extend(logits[j, : len(p[2])] for j, p in enumerate(chunk))
    return out


def native_logits(binary: Path, model_path: Path, prompts: Sequence[Prompt], work_dir: Path, *flags: str) -> List[Any]:
    prompt_path, out_path = work_dir / "prompts.bin", work_dir / "logits.bin"
    write_prompts(prompt_path, prompts)
    run_runtime(binary, ["--eval-logits", str(model_path), str(prompt_path), str(out_path), *flags])
    flat = np.fromfile(out_path, dtype="<f4").reshape(-1, 292)
    ends = np.cumsum([len(p[2]) for p in prompts])
    assert ends[-1] == len(flat)
    return np.split(flat, ends[:-1])


def native_decode(binary: Path, model_path: Path, prompts: Sequence[Prompt], work_dir: Path, *flags: str) -> List[List[int]]:
    prompt_path = work_dir / "prompts.bin"
    write_prompts(prompt_path, prompts)
    out = run_runtime(binary, ["--eval-decode", str(model_path), str(prompt_path), *flags])
    return [[int(t) for t in line.split()] for line in out.splitlines()]


def compare_logits(reference: Sequence[Any], other: Sequence[Any]) -> Dict[str, float]:
    per_prompt = [float(np.abs(a - b).max()) for a, b in zip(reference, other)]
    ref, oth = np.concatenate(reference), np.concatenate(other)
    return {
        "prompts": len(per_prompt),
        "positions": len(ref),
        "max_abs_logit": float(np.abs(ref).max()),
        "max_abs_dlogit": max(per_prompt),
        "median_over_prompts_of_max_abs_dlogit": float(np.median(per_prompt)),
        "argmax_agreement": float((ref.argmax(-1) == oth.argmax(-1)).mean()),
    }


def _strip(seq: Sequence[int]) -> List[int]:
    return [t for t in seq if t != 0]


def pytorch_greedy(model: Any, prompts: Sequence[Prompt], max_len: Optional[int] = None) -> List[List[int]]:
    tokenizer = CartesianMathTokenizer()
    out: List[List[int]] = []
    for i in range(0, len(prompts), 50):
        points, raster, tokens = collate(prompts[i : i + 50])
        tasks = tokens[:, 1].tolist()
        out += grammar_constrained_greedy_decode(model, tokenizer, points, raster, tasks, max_len or model.cfg.max_seq_len)
    return [_strip(s) for s in out]


def pytorch_beam(model: Any, prompt: Prompt, beam_size: int, max_len: Optional[int] = None) -> List[int]:
    points, raster, tokens = collate([prompt])
    return grammar_constrained_beam_decode(
        model, CartesianMathTokenizer(), points[0], raster[0], int(tokens[0, 1]), max_len or model.cfg.max_seq_len, beam_size
    )


def measure(model: Any, name: str, prompts: Sequence[Prompt], binary: Path, work_dir: Path, decode: int) -> Dict[str, Any]:
    """Logit and sequence agreement of the FP32 and INT8 runtime with PyTorch FP32."""
    path = export_model(model, work_dir, name)
    reference = pytorch_logits(model, prompts)
    fp32 = native_logits(binary, path, prompts, work_dir)
    int8 = native_logits(binary, path, prompts, work_dir, "--int8")
    blank = [(p, np.zeros_like(r), t) for p, r, t in prompts]
    subset = prompts[:decode]
    beam_subset = prompts[: math.ceil(decode / 3)]
    greedy_ref = pytorch_greedy(model, subset)
    beam_ref = [pytorch_beam(model, p, 3) for p in beam_subset]

    def agreement(got: List[List[int]], want: List[List[int]]) -> str:
        assert len(got) == len(want)
        return f"{sum(g == w for g, w in zip(got, want))}/{len(want)}"

    return {
        "parameters": sum(p.numel() for p in model.parameters()),
        "fp32": compare_logits(reference, fp32),
        "int8": compare_logits(reference, int8),
        "effect_of_blank_raster_in_pytorch": compare_logits(reference, pytorch_logits(model, blank))["max_abs_dlogit"],
        "greedy_equal_fp32": agreement(native_decode(binary, path, subset, work_dir), greedy_ref),
        "greedy_equal_int8": agreement(native_decode(binary, path, subset, work_dir, "--int8"), greedy_ref),
        "beam3_equal_fp32": agreement(native_decode(binary, path, beam_subset, work_dir, "--beam", "3"), beam_ref),
        "beam3_equal_int8": agreement(native_decode(binary, path, beam_subset, work_dir, "--beam", "3", "--int8"), beam_ref),
    }


# ---------------------------------------------------------------------------
# Reference file of the C++ suite
# ---------------------------------------------------------------------------

REFERENCE_MODEL = dict(
    d_model=16, n_heads=4, enc_layers=2, dec_layers=2, d_ff=32, max_seq_len=16, raster_size=64, patch_size=8
)
REFERENCE_PREFIX = [1, 3, 11, 28, 19]  # <BOS>, a task token (see reference_task), OP:+ VAR:x OP:sin
REFERENCE_LOGIT_INPUTS = 3
REFERENCE_DECODE_INPUTS = 12
REFERENCE_SHORT_LEN = 8  # a limit that the unrestricted decodes exceed, so that the length budget takes effect
_MASK = (1 << 64) - 1


def reference_tensor(name: str, numel: int) -> Any:
    """Weights as a function of the tensor name. Mirrors `reference_tensor` in test_implicate_rt.cpp."""
    if name == "num_embed.freqs":
        return np.asarray([2.0**k for k in range(numel)], dtype=np.float32)
    embedding = name in ("tok_emb.weight", "lm_head.weight")  # tied
    key = "tok_emb.weight.5" if embedding else name  # chosen so that the decoded sequences vary in length
    seed = 0xCBF29CE484222325
    for c in key.encode("ascii"):
        seed = ((seed ^ c) * 0x100000001B3) & _MASK
    norm, bias = "norm" in key, key.endswith("bias")
    scale = 1.0 if embedding else 0.25 if norm or bias else 0.5
    offset = 1.0 if norm and not bias else 0.0
    values = []
    for j in range(numel):
        x = (seed + j + 0x9E3779B97F4A7C15) & _MASK
        x = ((x ^ (x >> 30)) * 0xBF58476D1CE4E5B9) & _MASK
        x = ((x ^ (x >> 27)) * 0x94D049BB133111EB) & _MASK
        x ^= x >> 31
        values.append(offset + scale * ((x >> 40) / 8388608.0 - 1.0))
    return np.asarray(values, dtype=np.float64).astype(np.float32)


def reference_model() -> Any:
    model = CartesiaNetV0(CartesiaNetConfig(**REFERENCE_MODEL))
    state = {
        name: torch.from_numpy(reference_tensor(name, t.numel())).reshape(t.shape)
        for name, t in model.state_dict().items()
    }
    model.load_state_dict(state)
    return model.eval()


def reference_observation(index: int) -> Prompt:
    """Mirrors `reference_observation` in test_implicate_rt.cpp."""
    xs = [-2.25 + 0.5 * i for i in range(10)]
    points = np.asarray([[x, (x * x - index) * 0.5] for x in xs], dtype=np.float32)
    r, c = np.mgrid[0:64, 0:64]
    raster = ((r * r + 7 * c * (index + 1) + 31 * r) % 256).astype(np.float32) / np.float32(255.0)
    return points, raster, [REFERENCE_PREFIX[0], reference_task(index), *REFERENCE_PREFIX[2:]]


def reference_task(index: int) -> int:
    return 3 + index % 8


def beam_search(model: Any, prompt: Prompt, beam_size: int, normalise: bool) -> List[int]:
    """The search of `train.py`, with the length normalisation as an option."""
    tokenizer = CartesianMathTokenizer()
    points, raster, tokens = collate([prompt])
    budget = max(4, model.cfg.max_seq_len - 3)
    beams = [(0.0, tokens[0, :2].tolist(), GrammarState())]
    for step in range(budget + 1):
        candidates = [b for b in beams if b[2].done]
        for score, seq, state in beams:
            if state.done:
                continue
            with torch.no_grad():
                logits = model(points, raster, torch.tensor([seq]))[0, -1]
            mask = torch.tensor(tokenizer.valid_next_token_mask(state, max(0, budget - step)))
            log_probs = F.log_softmax(logits.masked_fill(~mask, float("-inf")), dim=-1)
            values, ids = torch.topk(log_probs, min(beam_size, int(mask.sum())))
            for lp, t in zip(values.tolist(), ids.tolist()):
                candidates.append((score + lp, seq + [t], tokenizer.step_grammar(state, t)))
        candidates.sort(key=lambda b: b[0] / (len(b[1]) - 1) if normalise else b[0], reverse=True)
        beams = candidates[:beam_size]
    return beams[0][1]


def functional_logits(model: Any, prompt: Prompt, int8: bool) -> Any:
    """Logits `[len(tokens), vocab]` from an independent, unbatched implementation of the forward pass.

    With `int8`, every weight with two or more axes and the input of every linear map are rounded to
    symmetric INT8 with one scale per row, which is the approximation that the INT8 path of the runtime is
    specified to compute. Without `int8` the result must equal that of the model itself.
    """
    w = {name: t.detach() for name, t in model.state_dict().items()}
    n_heads, d = model.cfg.n_heads, model.cfg.d_model

    def quantise(x: Any) -> Tuple[Any, Any]:
        largest = x.abs().amax(-1, keepdim=True)
        largest = torch.where(largest > 1e-12, largest, torch.full_like(largest, 127.0))  # blank patches
        # A rounded quotient: `127.0 / largest` is computed as 127 * (1 / largest), which rounds twice and
        # breaks the ties of raster values k / 255 differently.
        codes = torch.round(x * (torch.full_like(largest, 127.0) / largest))
        return codes.double(), (largest / 127.0).double()

    def table(name: str) -> Any:
        t = w[name].reshape(-1, d)
        if not int8:
            return t
        codes, scale = quantise(t)
        return (codes * scale).float()

    def linear(x: Any, weight: Any, bias: Any) -> Any:
        if not int8:
            return x @ weight.T + bias
        (xq, xs), (wq, ws) = quantise(x), quantise(weight)
        return ((xq @ wq.T) * (xs * ws.T) + bias).float()

    def layer(x: Any, name: str) -> Any:
        return linear(x, w[name + ".weight"].flatten(1), w[name + ".bias"])

    def norm(x: Any, name: str) -> Any:
        centred = x - x.mean(-1, keepdim=True)
        return centred / (centred.square().mean(-1, keepdim=True) + 1e-5).sqrt() * w[name + ".weight"] + w[name + ".bias"]

    def attention(x: Any, kv: Any, name: str, causal: bool) -> Any:
        weights, biases = w[name + ".in_proj_weight"].split(d), w[name + ".in_proj_bias"].split(d)
        q, k, v = (
            linear(inp, wt, b).reshape(len(inp), n_heads, d // n_heads).transpose(0, 1)
            for inp, wt, b in zip((x, kv, kv), weights, biases)
        )
        scores = q @ k.transpose(1, 2) / math.sqrt(d // n_heads)
        if causal:
            scores = scores.masked_fill(torch.ones(len(x), len(kv), dtype=torch.bool).triu(1), float("-inf"))
        return layer((scores.softmax(-1) @ v).transpose(0, 1).reshape(len(x), d), name + ".out_proj")

    def feed_forward(x: Any, p: str) -> Any:
        return layer(F.gelu(layer(x, p + ".linear1")), p + ".linear2")

    def encoder(x: Any, stack: str, layers: int) -> Any:
        for i in range(layers):
            p = f"{stack}.layers.{i}"
            h = norm(x, p + ".norm1")
            x = x + attention(h, h, p + ".self_attn", causal=False)
            x = x + feed_forward(norm(x, p + ".norm2"), p)
        return x

    points, raster, tokens = prompt
    signed_log = torch.from_numpy(np.sign(points) * np.log1p(np.abs(points)))
    angles = (signed_log.unsqueeze(-1) * w["num_embed.freqs"]).flatten(1)
    features = torch.cat([signed_log, angles.sin(), angles.cos()], dim=-1)
    mem_num = encoder(layer(F.silu(layer(features, "num_embed.proj.0")), "num_embed.proj.2"), "num_encoder", model.cfg.enc_layers)

    size = model.cfg.patch_size
    grid = model.cfg.raster_size // size
    patches = np.stack([raster[r * size : (r + 1) * size, c * size : (c + 1) * size].ravel() for r in range(grid) for c in range(grid)])
    mem_vis = encoder(layer(torch.from_numpy(patches), "vis_stem") + table("vis_pos"), "vis_encoder", max(2, model.cfg.enc_layers // 2))
    memory = torch.cat([mem_num, mem_vis])

    x = table("tok_emb.weight")[tokens] + table("pos_emb.weight")[: len(tokens)]
    for i in range(model.cfg.dec_layers):
        p = f"decoder.layers.{i}"
        h = norm(x, p + ".norm1")
        x = x + attention(h, h, p + ".self_attn", causal=True)
        x = x + attention(norm(x, p + ".norm2"), memory, p + ".multihead_attn", causal=False)
        x = x + feed_forward(norm(x, p + ".norm3"), p)
    return linear(norm(x, "norm_f"), w["lm_head.weight"], torch.zeros(())).numpy()


def compute_reference() -> Dict[str, Any]:
    model = reference_model()
    inputs = [reference_observation(i) for i in range(REFERENCE_DECODE_INPUTS)]
    return {
        "logits": [a[-1] for a in pytorch_logits(model, inputs[:REFERENCE_LOGIT_INPUTS], batch=1)],
        "int8_logits": [functional_logits(model, p, int8=True)[-1] for p in inputs[:REFERENCE_LOGIT_INPUTS]],
        "greedy": pytorch_greedy(model, inputs),
        "greedy_short": pytorch_greedy(model, inputs, REFERENCE_SHORT_LEN),
        "beam3_short": [pytorch_beam(model, p, 3, REFERENCE_SHORT_LEN) for p in inputs],
        "beam3": [pytorch_beam(model, p, 3) for p in inputs],
        "beam3_unnormalised": [beam_search(model, p, 3, normalise=False) for p in inputs],
    }


def render_reference(ref: Dict[str, Any]) -> str:
    lines = [
        "// Reference logits and sequences of the PyTorch model CartesiaNetV0 (FP32, CPU).",
        "// Generated by: python research-ai/tests/test_native_parity.py --write-reference",
        "",
    ]
    names = dict(kRefDModel="d_model", kRefNHeads="n_heads", kRefEncLayers="enc_layers", kRefDecLayers="dec_layers",
                 kRefDff="d_ff", kRefMaxSeqLen="max_seq_len", kRefRasterSize="raster_size", kRefPatchSize="patch_size")
    lines += [f"constexpr uint32_t {cpp} = {REFERENCE_MODEL[py]};" for cpp, py in names.items()]
    prefix = ", ".join(map(str, REFERENCE_PREFIX))
    lines += ["", f"constexpr std::array<uint32_t, {len(REFERENCE_PREFIX)}> kRefPrefix = {{{prefix}}};"]
    lines += ["", "/// Sequence length limit of the kRef...Short sequences", f"constexpr uint32_t kRefShortLen = {REFERENCE_SHORT_LEN};"]
    for cpp, key, doc in (
        ("kRefLogits", "logits", "Logits after kRefPrefix with the task token reference_task(i)"),
        ("kRefInt8Logits", "int8_logits", "The same with per-row symmetric INT8 weights and activations (functional_logits)"),
    ):
        lines += ["", f"/// {doc}, for the inputs i = 0, 1, ...",
                  f"constexpr std::array<std::array<float, 292>, {len(ref[key])}> {cpp} = {{{{"]
        for row in ref[key]:
            lines.append("    {")
            texts = [f"{float(v):.9g}" for v in row]
            texts = [t if any(ch in t for ch in ".e") else t + ".0" for t in texts]
            for i in range(0, len(texts), 8):
                lines.append("        " + " ".join(t + "f," for t in texts[i : i + 8]))
            lines.append("    },")
        lines.append("}};")
    for cpp, key, doc in (
        ("kRefGreedy", "greedy", "Greedy decoding (train.py, grammar_constrained_greedy_decode)"),
        ("kRefGreedyShort", "greedy_short", "Greedy decoding with at most kRefShortLen tokens"),
        ("kRefBeam3Short", "beam3_short", "Beam search with 3 beams and at most kRefShortLen tokens"),
        ("kRefBeam3", "beam3", "Beam search with 3 beams (train.py, grammar_constrained_beam_decode)"),
        ("kRefBeam3Unnormalised", "beam3_unnormalised", "The same search ranked by the log-probability without length normalisation"),
    ):
        lines += ["", f"/// {doc}, for the inputs i = 0, 1, ...",
                  f"const std::vector<std::vector<uint32_t>> {cpp} = {{"]
        lines += ["    {" + ", ".join(map(str, seq)) + "}," for seq in ref[key]]
        lines.append("};")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@unittest.skipIf(_SKIP_REASON is not None, _SKIP_REASON or "")
class NativeParityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="cartesian_native_parity_")
        cls.addClassCleanup(cls._tmp.cleanup)
        # The models are small: threads would cost time on a busy machine and make training depend on it.
        cls.addClassCleanup(torch.set_num_threads, torch.get_num_threads())
        torch.set_num_threads(1)
        cls.work_dir = Path(cls._tmp.name)
        cls.binary = build_runtime(cls.work_dir)
        cls.prompts = make_records(NUM_GATE_PROMPTS, seed=7)

    def _check(self, name: str, model: Any) -> Dict[str, Any]:
        result = measure(model, name, self.prompts, self.binary, self.work_dir, decode=30)
        print(f"\n[{name}] " + json.dumps(result))
        self.assertEqual(result["fp32"]["prompts"], NUM_GATE_PROMPTS)
        self.assertLess(result["fp32"]["max_abs_dlogit"], LOGIT_GATE)
        self.assertGreater(result["effect_of_blank_raster_in_pytorch"], 10 * LOGIT_GATE, "the raster has no effect")
        self.assertEqual(result["greedy_equal_fp32"], "30/30")
        self.assertEqual(result["beam3_equal_fp32"], "10/10")
        return result

    def test_random_model(self) -> None:
        self._check("random", make_model(train_steps=0))

    def test_trained_model(self) -> None:
        result = self._check("trained", make_model(train_steps=150, train_records=600))
        # Not the gate: INT8 weights and activations deviate by design. This only detects a broken path.
        self.assertGreater(result["int8"]["argmax_agreement"], 0.95)

    def test_uncached_threaded_and_odd_geometry(self) -> None:
        """Other code paths, three coordinates, and widths that are not a multiple of the SIMD width."""
        model = make_model(train_steps=0, d_model=30, n_heads=3, enc_layers=5, dec_layers=1, d_ff=50, num_numeric_dims=3)
        path = export_model(model, self.work_dir, "odd")
        prompts = [(np.insert(p, 1, 0.75, axis=1), r, t) for p, r, t in self.prompts[:20]]
        reference = pytorch_logits(model, prompts)
        for flags in ((), ("--uncached",), ("--threads", "4")):
            got = native_logits(self.binary, path, prompts, self.work_dir, *flags)
            self.assertLess(compare_logits(reference, got)["max_abs_dlogit"], LOGIT_GATE, flags)

    def test_int8_is_the_specified_approximation(self) -> None:
        """INT8 logits equal those of an independent implementation of the same quantisation.

        Not for every prompt: rounding to INT8 codes is discontinuous, so a difference of one ulp in an
        activation can change a code, and the change propagates. The comparison is of medians over prompts.
        """
        for name, params in (
            ("int8_even", {}),
            ("int8_odd", dict(d_model=30, n_heads=3, enc_layers=5, dec_layers=1, d_ff=50)),
        ):
            model = make_model(train_steps=0, **params)
            path = export_model(model, self.work_dir, name)
            prompts = self.prompts[:12]
            reference = pytorch_logits(model, prompts, batch=1)
            unquantised = [functional_logits(model, p, int8=False) for p in prompts]
            self.assertLess(compare_logits(reference, unquantised)["max_abs_dlogit"], 1e-5)
            quantised = [functional_logits(model, p, int8=True) for p in prompts]
            native = native_logits(self.binary, path, prompts, self.work_dir, "--int8")
            error = [float(np.abs(a - b).max()) for a, b in zip(reference, quantised)]
            distance = [float(np.abs(a - b).max()) for a, b in zip(quantised, native)]
            print(f"\n[{name}] INT8 against FP32: " + " ".join(f"{e:.1e}" for e in error))
            print(f"[{name}] runtime against the INT8 definition: " + " ".join(f"{e:.1e}" for e in distance))
            self.assertLess(np.median(distance), 0.1 * np.median(error))

    def test_missing_raster_is_refused(self) -> None:
        path = export_model(make_model(train_steps=0), self.work_dir, "refuse")
        points, _, tokens = self.prompts[0]
        no_raster = [(points, np.zeros(0, dtype=np.float32), tokens)]
        with self.assertRaisesRegex(RuntimeError, "requires a 64x64 raster"):
            native_logits(self.binary, path, no_raster, self.work_dir)
        with self.assertRaisesRegex(RuntimeError, "requires a 64x64 raster"):
            native_decode(self.binary, path, no_raster, self.work_dir, "--beam", "3")

    def test_reference_file_is_current(self) -> None:
        """The logits that the C++ suite compares with are those of the present PyTorch model."""
        text = _REFERENCE_PATH.read_text(encoding="utf-8")
        ref = compute_reference()
        number = re.compile(r"-?\d+\.?\d*(?:e[-+]?\d+)?")
        for cpp, key, tolerance in (("kRefLogits", "logits", 5e-5), ("kRefInt8Logits", "int8_logits", 1e-4)):
            body = text.split(cpp + " = {{", 1)[1].split("}};", 1)[0].replace("f,", ",")
            stored = [float(v) for v in number.findall(body)]
            self.assertEqual(len(stored), REFERENCE_LOGIT_INPUTS * 292)
            worst = np.abs(np.reshape(stored, (-1, 292)) - np.stack(ref[key])).max(axis=1)
            # INT8: see test_int8_is_the_specified_approximation for the outliers.
            self.assertLess(worst.max() if key == "logits" else worst.min(), tolerance, cpp)
        rendered = render_reference(ref)
        self.assertEqual(text.split("kRefGreedy")[1], rendered.split("kRefGreedy")[1])
        model = reference_model()
        for i in range(3):
            prompt = reference_observation(i)
            self.assertEqual(beam_search(model, prompt, 3, normalise=True), ref["beam3"][i])


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Parity of the C++ Implicate runtime with PyTorch.")
    parser.add_argument("--write-reference", action="store_true", help=f"Rewrite {_REFERENCE_PATH.name}.")
    parser.add_argument("--measure", action="store_true", help="Print logit and sequence agreement as JSON.")
    parser.add_argument("--train-steps", type=int, default=300)
    parser.add_argument("--train-records", type=int, default=1500)
    parser.add_argument("--prompts", type=int, default=NUM_GATE_PROMPTS)
    parser.add_argument("--decode", type=int, default=60, help="Prompts for greedy decoding; a third of them for beam search.")
    parser.add_argument("--checkpoint", type=Path, default=None, help="Measure this train.py checkpoint instead of a new model.")
    parser.add_argument("--threads", type=int, default=1, help="PyTorch threads.")
    parser.add_argument("--out", type=Path, default=None, help="Also write the JSON here.")
    parser.add_argument("--save", type=Path, default=None, help="Keep the exported .ctsn file here.")
    for flag, default in (("d-model", 64), ("n-heads", 4), ("enc-layers", 2), ("dec-layers", 2), ("d-ff", 192),
                          ("max-seq-len", 64)):
        parser.add_argument(f"--{flag}", type=int, default=default)
    args, rest = parser.parse_known_args(argv)
    if not args.write_reference and not args.measure:
        unittest.main(argv=[sys.argv[0], *rest])
    if rest:
        parser.error(f"unknown arguments: {rest}")
    if _SKIP_REASON is not None and not (args.write_reference and torch is not None):
        parser.exit(1, _SKIP_REASON + "\n")
    torch.set_num_threads(args.threads)
    if args.write_reference:
        _REFERENCE_PATH.write_text(render_reference(compute_reference()), encoding="utf-8")
        print(f"Wrote {_REFERENCE_PATH}")
    if args.measure:
        with tempfile.TemporaryDirectory(prefix="cartesian_native_parity_") as tmp:
            work_dir = Path(tmp)
            if args.checkpoint is not None:
                from cartesian_ai.evaluate import load_model

                model, model_cfg, _ = load_model(args.checkpoint, torch.device("cpu"))
                prompts = make_records_for(model_cfg, args.prompts, 7)
            else:
                model = make_model(
                    args.train_steps, train_records=args.train_records, d_model=args.d_model, n_heads=args.n_heads,
                    enc_layers=args.enc_layers, dec_layers=args.dec_layers, d_ff=args.d_ff,
                    max_seq_len=args.max_seq_len,
                )
                prompts = make_records(args.prompts, 7)
            binary = build_runtime(work_dir)
            result = measure(model, "model", prompts, binary, work_dir, args.decode)
            result["fp32_gate"] = {"max_abs_dlogit_below": LOGIT_GATE, "met": result["fp32"]["max_abs_dlogit"] < LOGIT_GATE}
            if args.checkpoint is not None:
                result["checkpoint"] = {"file": args.checkpoint.name, "sha256": data_factory.sha256_file(args.checkpoint)}
            print(json.dumps(result, indent=2))
            if args.out is not None:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
            if args.save is not None:
                args.save.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(work_dir / "model.ctsn", args.save)
            if args.checkpoint is not None and not result["fp32_gate"]["met"]:
                return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
