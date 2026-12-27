"""Native `.ctsn` v1 Binary Weight Exporter & Roundtrip Verifier for `implicate-rt` (C++23).

Exports `CartesiaNetV0` weights (either from a PyTorch `.pt` checkpoint or a deterministic
seeded pure-Python test generator requiring ZERO PyTorch) into the compact little-endian
`.ctsn` v1 binary format consumed directly by `engines/implicate-rt/`.

Binary Format Specification (`CTSNv001`):
  Header:
    - 8 bytes ASCII magic: b"CTSNv001"
    - 9 x uint32 (little-endian):
        (version=1, vocab_size, d_model, n_heads, enc_layers, dec_layers,
         d_ff, max_seq_len, num_tensors)
  For each tensor (0 .. num_tensors - 1):
    - uint32 name_len
    - UTF-8 name bytes (`name_len` bytes)
    - uint32 ndim
    - `ndim` x uint32 shape dimensions
    - uint32 dtype (0 = IEEE-754 float32)
    - uint64 num_bytes (= 4 * product(shape))
    - raw little-endian float32 payload (`num_bytes` bytes)
"""

from __future__ import annotations

import argparse
import array
import math
import os
import random
import struct
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

try:
    import torch
except ImportError:
    torch = None  # type: ignore

_THIS_DIR = Path(__file__).resolve().parent
_RESEARCH_AI_ROOT = _THIS_DIR.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai.checkpoint_io import load_checkpoint  # noqa: E402
from cartesian_ai.model_spec import CartesiaNetConfig  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402


CTSN_MAGIC = b"CTSNv001"
CTSN_VERSION = 1
DTYPE_F32 = 0
HEADER_STRUCT = struct.Struct("<9I")


@dataclass
class CtsnHeader:
    version: int
    vocab_size: int
    d_model: int
    n_heads: int
    enc_layers: int
    dec_layers: int
    d_ff: int
    max_seq_len: int
    num_tensors: int


@dataclass
class CtsnTensor:
    name: str
    shape: Tuple[int, ...]
    dtype: int
    data: array.array  # float32 array ('f')

    @property
    def numel(self) -> int:
        n = 1
        for dim in self.shape:
            n *= dim
        return n


def _prod(shape: Sequence[int]) -> int:
    n = 1
    for d in shape:
        n *= int(d)
    return n


def _to_le_f32_bytes(values: Sequence[float] | array.array) -> bytes:
    arr = values if (isinstance(values, array.array) and values.typecode == "f") else array.array("f", values)
    if sys.byteorder != "little":
        arr = array.array("f", arr)
        arr.byteswap()
    return arr.tobytes()


def _from_le_f32_bytes(raw: bytes) -> array.array:
    arr = array.array("f")
    arr.frombytes(raw)
    if sys.byteorder != "little":
        arr.byteswap()
    return arr


# ---------------------------------------------------------------------------
# Core `.ctsn` Writer & Reader
# ---------------------------------------------------------------------------


def write_ctsn(
    out_path: Path,
    cfg: CartesiaNetConfig,
    tensors: Sequence[Tuple[str, Sequence[int], Sequence[float] | array.array]],
) -> int:
    """Atomically write a `.ctsn` v1 binary weight file and return total bytes written."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=out_path.parent, suffix=".ctsn.tmp")
    os.close(fd)
    try:
        with open(tmp_name, "wb") as f:
            f.write(CTSN_MAGIC)
            f.write(
                HEADER_STRUCT.pack(
                    CTSN_VERSION,
                    int(cfg.vocab_size),
                    int(cfg.d_model),
                    int(cfg.n_heads),
                    int(cfg.enc_layers),
                    int(cfg.dec_layers),
                    int(cfg.d_ff),
                    int(cfg.max_seq_len),
                    len(tensors),
                )
            )
            for name, shape, data in tensors:
                name_bytes = name.encode("utf-8")
                shape_tuple = tuple(int(d) for d in shape)
                expected_numel = _prod(shape_tuple)
                raw_payload = _to_le_f32_bytes(data)
                if len(raw_payload) != expected_numel * 4:
                    raise ValueError(
                        f"Tensor {name!r} shape {shape_tuple} expects {expected_numel * 4} bytes, "
                        f"got {len(raw_payload)}"
                    )
                f.write(struct.pack("<I", len(name_bytes)))
                f.write(name_bytes)
                f.write(struct.pack("<I", len(shape_tuple)))
                if shape_tuple:
                    f.write(struct.pack(f"<{len(shape_tuple)}I", *shape_tuple))
                f.write(struct.pack("<I", DTYPE_F32))
                f.write(struct.pack("<Q", len(raw_payload)))
                f.write(raw_payload)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, out_path)
    finally:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)

    return out_path.stat().st_size


def read_ctsn(path: Path) -> Tuple[CtsnHeader, Dict[str, CtsnTensor]]:
    """Read and strictly validate a `.ctsn` v1 binary weight file."""
    with path.open("rb") as f:
        magic = f.read(8)
        if magic != CTSN_MAGIC:
            raise ValueError(f"Invalid .ctsn magic {magic!r}, expected {CTSN_MAGIC!r}")
        hdr_raw = f.read(HEADER_STRUCT.size)
        if len(hdr_raw) != HEADER_STRUCT.size:
            raise ValueError("Truncated .ctsn header")
        vals = HEADER_STRUCT.unpack(hdr_raw)
        header = CtsnHeader(*vals)
        if header.version != CTSN_VERSION:
            raise ValueError(f"Unsupported .ctsn version {header.version}")

        tensors: Dict[str, CtsnTensor] = {}
        for _ in range(header.num_tensors):
            (name_len,) = struct.unpack("<I", f.read(4))
            name = f.read(name_len).decode("utf-8")
            (ndim,) = struct.unpack("<I", f.read(4))
            shape = struct.unpack(f"<{ndim}I", f.read(4 * ndim)) if ndim > 0 else ()
            (dtype,) = struct.unpack("<I", f.read(4))
            if dtype != DTYPE_F32:
                raise ValueError(f"Unsupported tensor dtype {dtype} on {name!r}")
            (num_bytes,) = struct.unpack("<Q", f.read(8))
            expected_bytes = _prod(shape) * 4
            if num_bytes != expected_bytes:
                raise ValueError(
                    f"Byte count mismatch on {name!r}: header says {num_bytes}, shape implies {expected_bytes}"
                )
            raw = f.read(num_bytes)
            if len(raw) != num_bytes:
                raise ValueError(f"Truncated payload for tensor {name!r}")
            arr = _from_le_f32_bytes(raw)
            tensors[name] = CtsnTensor(name=name, shape=shape, dtype=dtype, data=arr)

        trailing = f.read(1)
        if trailing:
            raise ValueError("Unexpected trailing bytes at end of .ctsn file")
    return header, tensors


# ---------------------------------------------------------------------------
# PyTorch Checkpoint Export & Pure-Python Seeded Test Weight Generator
# ---------------------------------------------------------------------------


def _rand_normal_array(rng: random.Random, n: int, std: float = 0.02) -> array.array:
    return array.array("f", (rng.gauss(0.0, std) for _ in range(n)))


def _zeros_array(n: int) -> array.array:
    return array.array("f", [0.0]) * n


def _ones_array(n: int) -> array.array:
    return array.array("f", [1.0]) * n


def generate_synthetic_cartesianet_tensors(
    cfg: CartesiaNetConfig,
    seed: int = 2026,
    include_visual: bool = True,
) -> List[Tuple[str, Tuple[int, ...], array.array]]:
    """Build deterministic seeded `CartesiaNetV0.state_dict()` tensors in pure Python."""
    rng = random.Random(seed)
    d = cfg.d_model
    ff = cfg.d_ff
    feat_dim = cfg.num_numeric_dims * (1 + 2 * cfg.num_fourier_bands)

    tensors: List[Tuple[str, Tuple[int, ...], array.array]] = []

    # 1. SignLogFourierEmbed
    freqs = array.array("f", (float(2.0 ** i) for i in range(cfg.num_fourier_bands)))
    tensors.append(("num_embed.freqs", (cfg.num_fourier_bands,), freqs))
    tensors.append(("num_embed.proj.0.weight", (d, feat_dim), _rand_normal_array(rng, d * feat_dim)))
    tensors.append(("num_embed.proj.0.bias", (d,), _zeros_array(d)))
    tensors.append(("num_embed.proj.2.weight", (d, d), _rand_normal_array(rng, d * d)))
    tensors.append(("num_embed.proj.2.bias", (d,), _zeros_array(d)))

    # 2. Numeric Point-Set Transformer Encoder
    for i in range(cfg.enc_layers):
        p = f"num_encoder.layers.{i}"
        tensors.append((f"{p}.self_attn.in_proj_weight", (3 * d, d), _rand_normal_array(rng, 3 * d * d)))
        tensors.append((f"{p}.self_attn.in_proj_bias", (3 * d,), _zeros_array(3 * d)))
        tensors.append((f"{p}.self_attn.out_proj.weight", (d, d), _rand_normal_array(rng, d * d)))
        tensors.append((f"{p}.self_attn.out_proj.bias", (d,), _zeros_array(d)))
        tensors.append((f"{p}.linear1.weight", (ff, d), _rand_normal_array(rng, ff * d)))
        tensors.append((f"{p}.linear1.bias", (ff,), _zeros_array(ff)))
        tensors.append((f"{p}.linear2.weight", (d, ff), _rand_normal_array(rng, d * ff)))
        tensors.append((f"{p}.linear2.bias", (d,), _zeros_array(d)))
        tensors.append((f"{p}.norm1.weight", (d,), _ones_array(d)))
        tensors.append((f"{p}.norm1.bias", (d,), _zeros_array(d)))
        tensors.append((f"{p}.norm2.weight", (d,), _ones_array(d)))
        tensors.append((f"{p}.norm2.bias", (d,), _zeros_array(d)))

    # 3. Optional Visual/Field Patch Encoder
    if include_visual:
        num_patches = (cfg.raster_size // cfg.patch_size) ** 2
        tensors.append(
            (
                "vis_stem.weight",
                (d, 1, cfg.patch_size, cfg.patch_size),
                _rand_normal_array(rng, d * cfg.patch_size * cfg.patch_size),
            )
        )
        tensors.append(("vis_stem.bias", (d,), _zeros_array(d)))
        tensors.append(("vis_pos", (1, num_patches, d), _rand_normal_array(rng, num_patches * d)))
        vis_layers = max(2, cfg.enc_layers // 2)
        for i in range(vis_layers):
            p = f"vis_encoder.layers.{i}"
            tensors.append((f"{p}.self_attn.in_proj_weight", (3 * d, d), _rand_normal_array(rng, 3 * d * d)))
            tensors.append((f"{p}.self_attn.in_proj_bias", (3 * d,), _zeros_array(3 * d)))
            tensors.append((f"{p}.self_attn.out_proj.weight", (d, d), _rand_normal_array(rng, d * d)))
            tensors.append((f"{p}.self_attn.out_proj.bias", (d,), _zeros_array(d)))
            tensors.append((f"{p}.linear1.weight", (ff, d), _rand_normal_array(rng, ff * d)))
            tensors.append((f"{p}.linear1.bias", (ff,), _zeros_array(ff)))
            tensors.append((f"{p}.linear2.weight", (d, ff), _rand_normal_array(rng, d * ff)))
            tensors.append((f"{p}.linear2.bias", (d,), _zeros_array(d)))
            tensors.append((f"{p}.norm1.weight", (d,), _ones_array(d)))
            tensors.append((f"{p}.norm1.bias", (d,), _zeros_array(d)))
            tensors.append((f"{p}.norm2.weight", (d,), _ones_array(d)))
            tensors.append((f"{p}.norm2.bias", (d,), _zeros_array(d)))

    # 4. Symbolic AST Decoder + Weight-Tied LM Head
    tok_w = _rand_normal_array(rng, cfg.vocab_size * d)
    tensors.append(("tok_emb.weight", (cfg.vocab_size, d), tok_w))
    tensors.append(("pos_emb.weight", (cfg.max_seq_len, d), _rand_normal_array(rng, cfg.max_seq_len * d)))

    for i in range(cfg.dec_layers):
        p = f"decoder.layers.{i}"
        tensors.append((f"{p}.self_attn.in_proj_weight", (3 * d, d), _rand_normal_array(rng, 3 * d * d)))
        tensors.append((f"{p}.self_attn.in_proj_bias", (3 * d,), _zeros_array(3 * d)))
        tensors.append((f"{p}.self_attn.out_proj.weight", (d, d), _rand_normal_array(rng, d * d)))
        tensors.append((f"{p}.self_attn.out_proj.bias", (d,), _zeros_array(d)))
        tensors.append((f"{p}.multihead_attn.in_proj_weight", (3 * d, d), _rand_normal_array(rng, 3 * d * d)))
        tensors.append((f"{p}.multihead_attn.in_proj_bias", (3 * d,), _zeros_array(3 * d)))
        tensors.append((f"{p}.multihead_attn.out_proj.weight", (d, d), _rand_normal_array(rng, d * d)))
        tensors.append((f"{p}.multihead_attn.out_proj.bias", (d,), _zeros_array(d)))
        tensors.append((f"{p}.linear1.weight", (ff, d), _rand_normal_array(rng, ff * d)))
        tensors.append((f"{p}.linear1.bias", (ff,), _zeros_array(ff)))
        tensors.append((f"{p}.linear2.weight", (d, ff), _rand_normal_array(rng, d * ff)))
        tensors.append((f"{p}.linear2.bias", (d,), _zeros_array(d)))
        tensors.append((f"{p}.norm1.weight", (d,), _ones_array(d)))
        tensors.append((f"{p}.norm1.bias", (d,), _zeros_array(d)))
        tensors.append((f"{p}.norm2.weight", (d,), _ones_array(d)))
        tensors.append((f"{p}.norm2.bias", (d,), _zeros_array(d)))
        tensors.append((f"{p}.norm3.weight", (d,), _ones_array(d)))
        tensors.append((f"{p}.norm3.bias", (d,), _zeros_array(d)))

    tensors.append(("norm_f.weight", (d,), _ones_array(d)))
    tensors.append(("norm_f.bias", (d,), _zeros_array(d)))
    tensors.append(("lm_head.weight", (cfg.vocab_size, d), array.array("f", tok_w)))

    return tensors


def export_from_pytorch_checkpoint(ckpt_path: Path, out_path: Path) -> Tuple[CtsnHeader, int]:
    """Load a `train.py` PyTorch checkpoint and export its `state_dict` to `.ctsn` v1."""
    if torch is None:
        raise RuntimeError("PyTorch is required to export a `.pt` checkpoint; use `--generate-test` in pure Python.")
    ckpt = load_checkpoint(ckpt_path)
    state_dict: Mapping[str, Any] = ckpt["model_state_dict"] if "model_state_dict" in ckpt else ckpt
    raw_cfg = ckpt.get("config", {})
    m = raw_cfg.get("model", {})
    if m.get("without_input"):
        raise ValueError(f"ablation checkpoint without {m['without_input']}: the native runtime always uses both inputs")
    tok = CartesianMathTokenizer()
    cfg = CartesiaNetConfig(
        vocab_size=int(ckpt.get("vocab_size", tok.vocab_size)),
        d_model=int(m.get("d_model", 256)),
        n_heads=int(m.get("n_heads", 8)),
        enc_layers=int(m.get("enc_layers", 4)),
        dec_layers=int(m.get("dec_layers", 6)),
        d_ff=int(m.get("d_ff", 1024)),
        max_seq_len=int(m.get("max_seq_len", 128)),
    )

    tensors: List[Tuple[str, Tuple[int, ...], array.array]] = []
    for name, tensor in state_dict.items():
        t_cpu = tensor.detach().to(dtype=torch.float32, device="cpu").contiguous()
        shape = tuple(int(s) for s in t_cpu.shape)
        arr = array.array("f")
        arr.frombytes(t_cpu.numpy().astype("<f4", copy=False).tobytes())
        if sys.byteorder != "little":
            arr.byteswap()
        tensors.append((name, shape, arr))

    nbytes = write_ctsn(out_path, cfg, tensors)
    hdr, _ = read_ctsn(out_path)
    return hdr, nbytes


# ---------------------------------------------------------------------------
# Self-Test & CLI
# ---------------------------------------------------------------------------


def run_self_test() -> None:
    tok = CartesianMathTokenizer()
    cfg = CartesiaNetConfig(
        vocab_size=tok.vocab_size,
        d_model=32,
        n_heads=4,
        enc_layers=2,
        dec_layers=2,
        d_ff=64,
        max_seq_len=64,
    )
    tensors = generate_synthetic_cartesianet_tensors(cfg, seed=2026, include_visual=True)
    with tempfile.TemporaryDirectory(prefix="cartesian_ctsn_test_") as tmpdir:
        out_path = Path(tmpdir) / "cartesianet_test.ctsn"
        nbytes = write_ctsn(out_path, cfg, tensors)
        hdr, loaded = read_ctsn(out_path)

        assert hdr.version == CTSN_VERSION
        assert hdr.vocab_size == tok.vocab_size
        assert hdr.d_model == cfg.d_model
        assert hdr.n_heads == cfg.n_heads
        assert hdr.enc_layers == cfg.enc_layers
        assert hdr.dec_layers == cfg.dec_layers
        assert hdr.d_ff == cfg.d_ff
        assert hdr.max_seq_len == cfg.max_seq_len
        assert hdr.num_tensors == len(tensors)

        # Verify exact float32 bit-for-bit equality for every tensor
        total_params = 0
        for name, shape, data in tensors:
            assert name in loaded, f"Missing tensor {name!r}"
            lt = loaded[name]
            assert lt.shape == shape, f"Shape mismatch on {name!r}: {lt.shape} != {shape}"
            assert len(lt.data) == len(data)
            for a, b in zip(lt.data, data):
                assert math.isfinite(a) and a == b, f"Value mismatch on {name!r}"
            total_params += lt.numel

        # Verify weight-tying parity between tok_emb.weight and lm_head.weight
        assert loaded["tok_emb.weight"].data == loaded["lm_head.weight"].data

        print(
            f"[Implicate Native Exporter] SELF-TEST OK — "
            f"format=CTSNv001, tensors={hdr.num_tensors}, params={total_params:,}, "
            f"bytes={nbytes:,}, bit_exact_roundtrip=PASS"
        )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Project Cartesian Native `.ctsn` v1 Weight Exporter for C++23 `implicate-rt`."
    )
    parser.add_argument("--self-test", action="store_true", help="Run bit-exact `.ctsn` roundtrip self-test.")
    parser.add_argument("--checkpoint", type=Path, default=None, help="Path to PyTorch `latest.pt` checkpoint.")
    parser.add_argument("--generate-test", action="store_true", help="Generate deterministic pure-Python `.ctsn` weights.")
    parser.add_argument("--out", type=Path, default=None, help="Output `.ctsn` binary path.")
    parser.add_argument("--d-model", type=int, default=32)
    parser.add_argument("--n-heads", type=int, default=4)
    parser.add_argument("--enc-layers", type=int, default=2)
    parser.add_argument("--dec-layers", type=int, default=2)
    parser.add_argument("--d-ff", type=int, default=64)
    parser.add_argument("--max-seq-len", type=int, default=64)
    parser.add_argument("--seed", type=int, default=2026)
    args = parser.parse_args(argv)

    if args.self_test:
        run_self_test()
        return 0

    if args.checkpoint is not None:
        if args.out is None:
            raise SystemExit("--out is required with --checkpoint")
        hdr, nbytes = export_from_pytorch_checkpoint(args.checkpoint, args.out)
        print(
            f"[Implicate Native Exporter] Exported {args.checkpoint} -> {args.out} "
            f"(tensors={hdr.num_tensors}, bytes={nbytes:,})."
        )
        return 0

    if args.generate_test:
        if args.out is None:
            raise SystemExit("--out is required with --generate-test")
        tok = CartesianMathTokenizer()
        cfg = CartesiaNetConfig(
            vocab_size=tok.vocab_size,
            d_model=args.d_model,
            n_heads=args.n_heads,
            enc_layers=args.enc_layers,
            dec_layers=args.dec_layers,
            d_ff=args.d_ff,
            max_seq_len=args.max_seq_len,
        )
        tensors = generate_synthetic_cartesianet_tensors(cfg, seed=args.seed, include_visual=True)
        nbytes = write_ctsn(args.out, cfg, tensors)
        print(
            f"[Implicate Native Exporter] Generated test weights -> {args.out} "
            f"(tensors={len(tensors)}, bytes={nbytes:,}, d_model={cfg.d_model})."
        )
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
