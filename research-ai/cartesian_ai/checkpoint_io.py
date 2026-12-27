"""Loading of `train.py` checkpoints without executing code from the file.

`torch.load(weights_only=False)` unpickles arbitrary objects, so a prepared file can run any program. Everything
in this repository that reads a `.pt` file goes through `load_checkpoint`, which accepts tensors, numbers,
strings, bytes and plain containers only. That covers the checkpoints of the released models and those that
`train.py` writes now. The CPU reference runs also hold the state of NumPy's random generator as an array, so the
types needed for such an array are allowed as well.

PyTorch before 2.6 is refused: there a prepared file could run code in spite of `weights_only=True`
(CVE-2025-32434).
"""

from __future__ import annotations

import pickle
import re
from pathlib import Path
from typing import Any, Dict, List

try:
    import torch
except ImportError:
    torch = None  # type: ignore

try:
    import numpy as np
except ImportError:
    np = None  # type: ignore


def _array_types() -> List[Any]:
    """The classes and the one function in the pickle of a uint32 array, under the names of NumPy 1 and 2."""
    if np is None:
        return []
    rebuild = np.array([0], dtype=np.uint32).__reduce__()[0]
    return [np.ndarray, np.dtype, type(np.dtype(np.uint32)),
            (rebuild, "numpy.core.multiarray._reconstruct"), (rebuild, "numpy._core.multiarray._reconstruct")]


def load_checkpoint(path: Path, device: Any = "cpu") -> Dict[str, Any]:
    """The dictionary stored in a checkpoint. Raises ValueError if the file holds anything else than plain data."""
    if torch is None:
        raise RuntimeError("PyTorch is required to read a checkpoint")
    if tuple(map(int, re.findall(r"\d+", str(torch.__version__))[:2])) < (2, 6):
        raise RuntimeError(f"PyTorch {torch.__version__} can execute code from a checkpoint; 2.6 or later is required")
    try:
        with torch.serialization.safe_globals(_array_types()):
            checkpoint = torch.load(path, map_location=device, weights_only=True)
    except pickle.UnpicklingError as exc:
        raise ValueError(f"{path} is damaged, or contains objects that could execute code; it was not loaded") from exc
    if not isinstance(checkpoint, dict):
        raise ValueError(f"{path} does not hold a dictionary")
    return checkpoint
