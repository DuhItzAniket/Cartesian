# Axis 6: `Implicate` — 100% From-Scratch Neuro-Symbolic Math & Physics AI

Zero pretrained models. Zero pretrained weights.

`Implicate` (`CartesiaNet`) is trained strictly from scratch on synthetically generated mathematical expressions (`Abscissa`), symplectic/PDE simulation trajectories (`Applicate` / `Spissitude`), and verified Lean 4 proof trees (`Axioma`) stored in your Google Drive vault (`/MyDrive/Cartesian/`).

## Key Architectural Innovations
- **~384-Token Domain-Native Vocabulary (`cartesian_ai/tokenizer.py`)**: Operators, coordinate variables, physics symbols, task control tokens, and Kamienny/Charton-style scientific floating-point micro-tokens (`SIGN`, `M_HI`, `M_LO`, `EXP`).
- **$O(1)$ Arity-Constrained Grammar Masking**: Prevents syntax errors by construction at every decoding step.
- **Tri-Modal / Quad-Modal Backbone (`cartesian_ai/model_spec.py`)**: Aligns Symbolic ASTs + Permutation-Invariant Numeric Sets + 2D/Spectral Field Patches in a shared latent space, then decodes verified symbolic formulas, PDEs, Lagrangians, and Lean 4 tactic steps.
- **Resumable Google Drive Checkpointing (`cartesian_ai/drive_vault.py`)**: Seamless switching between Colab GPUs (T4/L4/A100) and your local GPU.
