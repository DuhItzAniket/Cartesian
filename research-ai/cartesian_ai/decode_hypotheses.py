"""The network's part of the hybrid method: hypotheses for a file of inputs, as JSON lines.

    decode_hypotheses.py export --records validation.jsonl --out validation_inputs.jsonl
    decode_hypotheses.py decode --inputs validation_inputs.jsonl --checkpoint best.pt --out validation_hypotheses.jsonl

`export` runs where the records are. It writes what the network receives (points, raster, task token) under an identifier that is
a hash of this input, sorted by identifier. Laws, systems, noise levels and names of records are left out, and `decode` refuses
a file that contains one of them. So the machine with the graphics card never holds an answer.

`decode` runs `reranking.structure_beam` for every input with the settings of the registered run implicate_v3: beam 5, 32-bit
floats, the length limit of the checkpoint. The first line of the output describes the run: checksum of the weights and of the
inputs, settings, versions. Then follows one line per input: its identifier and the hypotheses, best first, each with the
log-probability of its structure tokens and its token ids.

Interrupted runs continue: the same command reads the output, drops a line that was not finished, and decodes the inputs that are
missing. If weights, inputs or settings differ from the first line, it stops and changes nothing.

Runs under Windows and Linux, on a CUDA card with 6 GB or on the processor. One input at a time, so results do not depend on a
batch size. Needs PyTorch 2.6 or later and NumPy.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

_RESEARCH_AI_ROOT = Path(__file__).resolve().parent.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

FORMAT = "cartesian-hypotheses-1"
INPUT_KEYS = ("id", "points", "raster_u8_b64", "raster_shape", "task")
REGISTERED_BEAM = 5
#: weights of the registered run implicate_v3_main, docs/DRIVE_VAULT.md
REGISTERED_SHA256 = "c90a99b0f40aeb7b5f53df30af0286fa2729a5cd8555b8e3cc5e32e299cd012d"


def input_id(rec: Dict[str, Any]) -> str:
    """Identifier of an input: the hash of points, raster and task token."""
    text = json.dumps([rec["points"], rec["raster_u8_b64"], list(rec["raster_shape"]), rec["task"]], separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]


def export_inputs(records: Sequence[Dict[str, Any]], out: Path) -> int:
    rows = {}
    for rec in records:
        rows[input_id(rec)] = {"id": input_id(rec), **{k: rec[k] for k in INPUT_KEYS if k != "id"}}
    with out.open("w", encoding="utf-8", newline="\n") as f:
        for key in sorted(rows):
            f.write(json.dumps(rows[key], separators=(",", ":")) + "\n")
    return len(rows)


def read_inputs(path: Path) -> List[Dict[str, Any]]:
    """The inputs; ValueError if a line holds anything beside an input, or if its identifier is wrong."""
    out = []
    with path.open("r", encoding="utf-8") as f:
        for number, line in enumerate(f, 1):
            if not line.strip():
                continue
            rec = json.loads(line)
            if sorted(rec) != sorted(INPUT_KEYS):
                raise ValueError(f"{path}, line {number}: expected exactly the fields {', '.join(INPUT_KEYS)}. A file with answers is not read.")
            if rec["id"] != input_id(rec):
                raise ValueError(f"{path}, line {number}: the identifier does not belong to this input")
            out.append(rec)
    if len({r["id"] for r in out}) != len(out):
        raise ValueError(f"{path}: an input occurs twice")
    if not out:
        raise ValueError(f"{path} holds no input")
    return out


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


#: entries of the first line that have to agree when a run is continued
BOUND = ("format", "checkpoint_sha256", "inputs_sha256", "inputs", "beam_size", "max_seq_len", "precision")


def read_hypotheses(path: Path) -> Tuple[Dict[str, Any], Dict[str, List[Tuple[float, List[int]]]]]:
    """(first line, identifier -> [(log-probability, token ids)]) of a finished or unfinished output."""
    header: Dict[str, Any] = {}
    found: Dict[str, List[Tuple[float, List[int]]]] = {}
    with path.open("r", encoding="utf-8") as f:
        for number, line in enumerate(f):
            if not line.endswith("\n"):  # not finished when the program ended
                break
            row = json.loads(line)
            if number == 0:
                header = row
                if header.get("format") != FORMAT:
                    raise ValueError(f"{path} was not written by decode_hypotheses.py")
                continue
            found[row["id"]] = [(float(h["log_prob"]), [int(t) for t in h["token_ids"]]) for h in row["hypotheses"]]
    return header, found


def check_run(path: Path, header: Dict[str, Any], other_weights: bool = False) -> None:
    """ValueError unless the hypotheses come from the weights and settings of the registered run."""
    wanted: Dict[str, Any] = {"beam_size": REGISTERED_BEAM, "precision": "float32"}
    if not other_weights:
        wanted["checkpoint_sha256"] = REGISTERED_SHA256
    for key, value in wanted.items():
        if header.get(key) != value:
            raise ValueError(f"{path}: {key} is {header.get(key)}, the registered run has {value}")


def _prepare(path: Path, header: Dict[str, Any]) -> set:
    """Identifiers that are done. Writes the first line of a new output, or removes an unfinished last line."""
    if path.exists() and path.stat().st_size:
        text = path.read_bytes()
        complete = text[: text.rfind(b"\n") + 1]
        if complete:
            old = json.loads(complete.split(b"\n", 1)[0])
            different = [k for k in BOUND if old.get(k) != header[k]]
            if different:
                raise ValueError(f"{path} belongs to another run ({', '.join(different)} differ). Choose another output file.")
            if len(complete) != len(text):
                with path.open("r+b") as f:
                    f.truncate(len(complete))
            return set(read_hypotheses(path)[1])
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(header) + "\n")
    return set()


def _duration(seconds: float) -> str:
    minutes, rest = divmod(int(round(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{rest:02d}"


def decode(inputs: Path, checkpoint: Path, out: Path, device_name: Optional[str] = None, beam_size: int = REGISTERED_BEAM,
           other_weights: bool = False, limit: Optional[int] = None) -> Dict[str, Any]:
    """Decode every input that `out` does not hold yet. Returns counts and the time."""
    import torch

    from cartesian_ai.evaluate import load_model
    from cartesian_ai.reranking import structure_beam
    from cartesian_ai.tokenizer import CartesianMathTokenizer
    from cartesian_ai.train import CartesianSymbolicDataset

    records = read_inputs(inputs)
    print(f"[Decode] {len(records)} inputs. Computing the checksum of the weights ...", flush=True)
    digest = _sha256(checkpoint)
    if digest != REGISTERED_SHA256 and not other_weights:
        raise ValueError(f"{checkpoint} does not hold the weights of the registered run (SHA-256 {digest}, expected {REGISTERED_SHA256}). "
                         "The file is damaged or another one. --other-weights accepts it for a trial.")
    if device_name is None:
        device_name = "cuda" if torch.cuda.is_available() else "cpu"
    if device_name.startswith("cuda") and not torch.cuda.is_available():
        raise RuntimeError("PyTorch finds no CUDA card. Install the CUDA version of PyTorch, or use --device cpu.")
    device = torch.device(device_name)
    tok = CartesianMathTokenizer()
    model, cfg, _ = load_model(checkpoint, torch.device("cpu"))  # the file also holds the state of the optimizer, which need not fit on the card
    model = model.float().to(device)
    header = {
        "format": FORMAT, "checkpoint_sha256": digest, "inputs_sha256": _sha256(inputs), "inputs": len(records), "beam_size": beam_size,
        "max_seq_len": cfg.max_seq_len, "precision": "float32", "device": torch.cuda.get_device_name(device) if device.type == "cuda" else "cpu",
        "torch": torch.__version__, "python": platform.python_version(), "system": platform.system(),
    }
    done = _prepare(out, header)
    missing = [r for r in records if r["id"] not in done]
    if limit is not None:
        missing = missing[:limit]
    print(f"[Decode] {header['device']}, PyTorch {torch.__version__}. {len(done)} inputs are done, {len(missing)} to go.", flush=True)
    started = shown = time.monotonic()
    with out.open("a", encoding="utf-8", newline="\n") as f:
        for i, rec in enumerate(missing, 1):
            task_id = tok.encode_prefix(["VAR:x"], task=rec["task"])[1]
            item = CartesianSymbolicDataset([{**rec, "token_ids": [tok.bos_id, task_id]}], cfg.max_seq_len, cfg.raster_size, cfg.num_numeric_dims)[0]
            pairs = structure_beam(model, tok, item["points"].to(device), item["raster"].to(device), task_id, cfg.max_seq_len, beam_size)
            if not all(math.isfinite(p) for p, _ in pairs):
                raise RuntimeError(f"{rec['id']}: a log-probability is not finite")
            row = {"id": rec["id"], "hypotheses": [{"log_prob": p, "token_ids": [int(t) for t in ids]} for p, ids in pairs]}
            f.write(json.dumps(row, separators=(",", ":")) + "\n")
            f.flush()
            now = time.monotonic()
            if i == len(missing) or i == 1 or now - shown >= 10.0:
                os.fsync(f.fileno())
                shown = now
                spent = now - started
                print(f"[Decode] {len(done) + i}/{len(records)}  {spent / i:.2f} s per input, {_duration(spent)} so far, "
                      f"about {_duration(spent / i * (len(missing) - i))} left", flush=True)
    complete = len(done) + len(missing) == len(records)
    print(f"[Decode] {'Finished' if complete else 'Stopped before the end'}: {out}" + (f", SHA-256 {_sha256(out)}" if complete else ""), flush=True)
    return {"inputs": len(records), "decoded": len(missing), "complete": complete, "seconds": time.monotonic() - started}


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Hypotheses of the network for a file of inputs without answers.")
    sub = p.add_subparsers(dest="command", required=True)
    e = sub.add_parser("export", help="Write the inputs of records, without their answers.")
    e.add_argument("--records", type=Path, required=True)
    e.add_argument("--out", type=Path, required=True)
    d = sub.add_parser("decode", help="Run the network; an interrupted run continues.")
    d.add_argument("--inputs", type=Path, required=True)
    d.add_argument("--checkpoint", type=Path, required=True)
    d.add_argument("--out", type=Path, required=True)
    d.add_argument("--device", default=None, help="cuda or cpu; default: cuda if there is a card.")
    d.add_argument("--beam-size", type=int, default=REGISTERED_BEAM, help="The registered run used 5.")
    d.add_argument("--limit", type=int, default=None, help="Stop after this many inputs, for a trial. The next run continues.")
    d.add_argument("--other-weights", action="store_true", help="Accept weights that are not those of the registered run.")
    args = p.parse_args(argv)
    if args.command == "export":
        records = [json.loads(line) for line in args.records.read_text(encoding="utf-8").splitlines() if line]
        print(f"[Export] {export_inputs(records, args.out)} inputs -> {args.out}, SHA-256 {_sha256(args.out)}")
        return 0
    if args.beam_size < 1 or (args.limit is not None and args.limit < 1):
        p.error("--beam-size and --limit must be positive")
    try:
        decode(args.inputs, args.checkpoint, args.out, args.device, args.beam_size, args.other_weights, args.limit)
    except (ValueError, RuntimeError, FileNotFoundError) as exc:
        print(f"decode_hypotheses.py: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\n[Decode] Interrupted. The same command continues.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
