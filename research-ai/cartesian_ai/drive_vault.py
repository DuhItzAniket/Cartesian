"""Unified Google Drive <-> Local Vault Storage & Atomic Checkpointing Manager."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any, Dict


DEFAULT_COLAB_DRIVE_ROOT = Path("/content/drive/MyDrive/Cartesian")


class CartesianVault:
    def __init__(self, root: str | Path | None = None) -> None:
        if root is not None:
            self.root = Path(root)
        elif DEFAULT_COLAB_DRIVE_ROOT.exists():
            self.root = DEFAULT_COLAB_DRIVE_ROOT
        else:
            self.root = Path("./local_vault")

        for sub in ("datasets", "runs", "releases", "benchmarks", "notebooks"):
            (self.root / sub).mkdir(parents=True, exist_ok=True)

    def run_dir(self, run_name: str) -> Path:
        path = self.root / "runs" / run_name
        (path / "checkpoints").mkdir(parents=True, exist_ok=True)
        return path

    def write_json_atomic(self, target: Path, payload: Dict[str, Any]) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=target.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2, sort_keys=True)
            os.replace(tmp_name, target)
        finally:
            if os.path.exists(tmp_name):
                os.remove(tmp_name)
