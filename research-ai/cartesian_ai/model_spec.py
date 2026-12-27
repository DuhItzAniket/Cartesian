"""CartesiaNet-v0 — Tri-modal neuro-symbolic architecture specification.

Weights start from N(0, 0.02^2) (biases zero, LayerNorm at identity) and are
trained from scratch on the synthetic corpora written by `data_factory.py`,
`pde_data.py` and `physics_data.py`.
"""

from __future__ import annotations

from dataclasses import dataclass

try:
    import torch
    import torch.nn as nn
except ImportError:  # Allows CPU-only verification when PyTorch is not installed
    torch = None  # type: ignore
    nn = None  # type: ignore


@dataclass
class CartesiaNetConfig:
    vocab_size: int = 292
    d_model: int = 256
    n_heads: int = 8
    enc_layers: int = 4
    dec_layers: int = 6
    d_ff: int = 1024
    max_seq_len: int = 128
    num_numeric_dims: int = 2  # 2: (x, y); 3: (x, t, u) or (t, q, p), see `physics_data.py`
    num_fourier_bands: int = 8
    raster_size: int = 64
    patch_size: int = 8
    dropout: float = 0.05
    without_input: str = ""  # ablation: "raster" or "points" hides that input from the decoder

    def __post_init__(self) -> None:
        if self.without_input not in ("", "raster", "points"):
            raise ValueError(f"without_input must be '', 'raster' or 'points', got {self.without_input!r}")


if nn is not None:

    class SignLogFourierEmbed(nn.Module):
        """Maps raw numeric coordinates spanning 1e-6..1e+6 into bounded multi-scale features."""

        def __init__(self, in_dims: int, bands: int, d_model: int) -> None:
            super().__init__()
            self.register_buffer("freqs", 2.0 ** torch.arange(bands, dtype=torch.float32))
            feat_dim = in_dims * (1 + 2 * bands)
            self.proj = nn.Sequential(
                nn.Linear(feat_dim, d_model),
                nn.SiLU(),
                nn.Linear(d_model, d_model),
            )

        def forward(self, pts: torch.Tensor) -> torch.Tensor:
            # pts: [B, N, D]
            signed_log = torch.sign(pts) * torch.log1p(torch.abs(pts))
            angles = signed_log.unsqueeze(-1) * self.freqs  # [B, N, D, K]
            feats = torch.cat(
                [signed_log, torch.sin(angles).flatten(-2), torch.cos(angles).flatten(-2)],
                dim=-1,
            )
            return self.proj(feats)

    class CartesiaNetV0(nn.Module):
        """Tri-modal encoder with grammar-constrained symbolic AST decoder."""

        def __init__(self, cfg: CartesiaNetConfig) -> None:
            super().__init__()
            self.cfg = cfg
            # Modality 1: Permutation-Invariant Numeric Point-Set Encoder
            self.num_embed = SignLogFourierEmbed(cfg.num_numeric_dims, cfg.num_fourier_bands, cfg.d_model)
            enc_layer = nn.TransformerEncoderLayer(
                d_model=cfg.d_model,
                nhead=cfg.n_heads,
                dim_feedforward=cfg.d_ff,
                dropout=cfg.dropout,
                activation="gelu",
                batch_first=True,
                norm_first=True,
            )
            self.num_encoder = nn.TransformerEncoder(
                enc_layer, num_layers=cfg.enc_layers, enable_nested_tensor=False
            )

            # Modality 2: Lightweight Conv-Patch Visual/Field Stem (64x64 -> 8x8 = 64 tokens)
            self.vis_stem = nn.Conv2d(1, cfg.d_model, kernel_size=cfg.patch_size, stride=cfg.patch_size)
            num_patches = (cfg.raster_size // cfg.patch_size) ** 2
            self.vis_pos = nn.Parameter(torch.randn(1, num_patches, cfg.d_model) * 0.02)
            self.vis_encoder = nn.TransformerEncoder(
                enc_layer, num_layers=max(2, cfg.enc_layers // 2), enable_nested_tensor=False
            )

            # Modality 3: Symbolic AST Decoder
            self.tok_emb = nn.Embedding(cfg.vocab_size, cfg.d_model)
            self.pos_emb = nn.Embedding(cfg.max_seq_len, cfg.d_model)
            dec_layer = nn.TransformerDecoderLayer(
                d_model=cfg.d_model,
                nhead=cfg.n_heads,
                dim_feedforward=cfg.d_ff,
                dropout=cfg.dropout,
                activation="gelu",
                batch_first=True,
                norm_first=True,
            )
            self.decoder = nn.TransformerDecoder(dec_layer, num_layers=cfg.dec_layers)
            self.norm_f = nn.LayerNorm(cfg.d_model)
            self.lm_head = nn.Linear(cfg.d_model, cfg.vocab_size, bias=False)
            self.lm_head.weight = self.tok_emb.weight  # weight tying

            self.apply(self._init_weights)

        @staticmethod
        def _init_weights(module: nn.Module) -> None:
            if isinstance(module, (nn.Linear, nn.Conv2d)):
                nn.init.normal_(module.weight, mean=0.0, std=0.02)
                if module.bias is not None:
                    nn.init.zeros_(module.bias)
            elif isinstance(module, nn.Embedding):
                nn.init.normal_(module.weight, mean=0.0, std=0.02)
            elif isinstance(module, nn.MultiheadAttention):
                # `in_proj_weight` is a bare Parameter, not a Linear. nn.TransformerEncoder and
                # nn.TransformerDecoder deep-copy one template layer, so without this branch every
                # layer would start with the same query/key/value projections.
                if module.in_proj_weight is not None:
                    nn.init.normal_(module.in_proj_weight, mean=0.0, std=0.02)
                if module.in_proj_bias is not None:
                    nn.init.zeros_(module.in_proj_bias)

        def encode(self, points: torch.Tensor, raster: torch.Tensor) -> torch.Tensor:
            """Encode numeric observations and the curve/field raster into decoder memory."""
            if points.shape[-1] != self.cfg.num_numeric_dims:
                raise ValueError(
                    f"model expects {self.cfg.num_numeric_dims}-column points, got {points.shape[-1]} columns"
                )
            # The point encoder runs first: the order fixes which random numbers dropout draws, and changing it
            # would make a resumed or repeated run differ from the recorded ones.
            mem_num = None if self.cfg.without_input == "points" else self.num_encoder(self.num_embed(points))
            if self.cfg.without_input == "raster":
                return mem_num
            vis_tokens = self.vis_stem(raster).flatten(2).transpose(1, 2) + self.vis_pos
            mem_vis = self.vis_encoder(vis_tokens)
            return mem_vis if mem_num is None else torch.cat([mem_num, mem_vis], dim=1)

        def forward(
            self,
            points: torch.Tensor,
            raster: torch.Tensor,
            tgt_tokens: torch.Tensor,
        ) -> torch.Tensor:
            return self.decode(self.encode(points, raster), tgt_tokens)

        def decode(self, memory: torch.Tensor, tgt_tokens: torch.Tensor) -> torch.Tensor:
            """Next-token logits for every target position, given `encode` output."""
            b, t = tgt_tokens.shape
            pos = torch.arange(t, device=tgt_tokens.device).unsqueeze(0).expand(b, t)
            tgt = self.tok_emb(tgt_tokens) + self.pos_emb(pos)
            causal_mask = nn.Transformer.generate_square_subsequent_mask(t, device=tgt.device)
            hidden = self.norm_f(self.decoder(tgt, memory, tgt_mask=causal_mask))
            return self.lm_head(hidden)
