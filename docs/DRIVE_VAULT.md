# Google Drive Storage Vault (`/Cartesian/`)

Project Cartesian separates code (GitHub) from heavy datasets, training checkpoints, and binary model releases (Google Drive, ~19.3 TB available).

## Vault Folder Hierarchy

- `MyDrive/Cartesian/` (Folder ID: `1ZOnzgUAOw-AEErVlasBLVEhR6a5zNPS-`)
  - `datasets/` — Versioned Parquet/Arrow synthetic symbolic math, physics PDE trajectories, and Lean 4 proof trees
  - `runs/` — Per-experiment configs, metrics (`metrics.jsonl`), and atomic 15-minute resumable checkpoints (`latest.pt`)
  - `releases/` — Exported native `.safetensors` weights + tokenizer manifests for `Implicate`
  - `benchmarks/` — Held-out evaluation sets (Feynman, SRBench, Implicit-1K, PDE families, MiniF2F-Cartesian)
  - `notebooks/` — Synced Colab notebooks for zero-setup GPU training

## Colab Mount Convention

```python
from google.colab import drive
drive.mount('/content/drive')
VAULT_ROOT = '/content/drive/MyDrive/Cartesian'
```
