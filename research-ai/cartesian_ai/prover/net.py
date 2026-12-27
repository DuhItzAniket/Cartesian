"""InductionNet: a transformer that reads definitions and a goal and scores the listed actions.

Definition tokens see only definition tokens, and goal tokens see everything. The definitions therefore pass through the
layers once per theorem, and `DefCache` keeps their keys and values for all goals of the search.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import torch
import torch.nn.functional as F
from torch import Tensor, nn

from .encode import ARGUMENTS, EMPTY, HIDDEN, KINDS, MASK, MAX_TERM_DEPTH, TOKENS, TYPES, EncodedState, Row
from .engine import ACTION_KINDS
from .policy import BIN_VALUES

GOOD = 6  # column of an action row that marks a good action; the six before it are those of `EncodedState`


@dataclass(frozen=True)
class NetConfig:
    d_model: int = 128
    n_layers: int = 5
    n_heads: int = 4
    d_ff: int = 512
    dropout: float = 0.05
    max_def: int = 192
    max_goal: int = 128

    @classmethod
    def from_mapping(cls, values: Mapping[str, Any]) -> NetConfig:
        """From the `model` section of a configuration. Weights are always drawn at random."""
        values = dict(values)
        if values.pop("pretrained_weights", None) is not None:
            raise ValueError("pretrained_weights must be null: the network starts from random weights")
        return cls(**values)


@dataclass
class Batch:
    """B states padded to the longest blocks. The last axis of `defs` and `goal` is a `Row`."""

    defs: Tensor | None  # [B, D, 5]; None where a `DefCache` takes its place
    def_mask: Tensor | None  # [B, D], true at tokens
    goal: Tensor  # [B, G, 5]
    goal_mask: Tensor  # [B, G]
    actions: Tensor  # [sum actions, 7]
    owner: Tensor  # [sum actions], index of the state
    slot: Tensor  # [sum actions], index within the state

    def to(self, device: torch.device) -> Batch:
        return Batch(**{k: None if v is None else v.to(device, non_blocking=True) for k, v in vars(self).items()})


@dataclass
class DefCache:
    """Encoded definition blocks: keys and values of each layer, and the final vectors."""

    layers: list[tuple[Tensor, Tensor]]  # [B, heads, D, d / heads] each
    out: Tensor  # [B, D, d]
    mask: Tensor  # [B, D]

    def split(self) -> list[DefCache]:
        """One cache per state, without padding."""
        parts = []
        for i, n in enumerate(self.mask.sum(1).tolist()):
            layers = [(k[i : i + 1, :, :n], v[i : i + 1, :, :n]) for k, v in self.layers]
            parts.append(DefCache(layers, self.out[i : i + 1, :n], self.mask[i : i + 1, :n]))
        return parts

    @staticmethod
    def join(parts: Sequence[DefCache]) -> DefCache:
        if len(parts) == 1:
            return parts[0]
        width = max(p.mask.shape[1] for p in parts)

        def stack(tensors: Iterable[Tensor]) -> Tensor:
            return torch.cat([F.pad(t, (0, 0, 0, width - t.shape[-2])) for t in tensors])

        layers = [
            (stack(p.layers[n][0] for p in parts), stack(p.layers[n][1] for p in parts))
            for n in range(len(parts[0].layers))
        ]
        mask = torch.cat([F.pad(p.mask, (0, width - p.mask.shape[1])) for p in parts])
        return DefCache(layers, stack(p.out for p in parts), mask)


def pad_rows(blocks: Sequence[Sequence[Row]]) -> tuple[Tensor, Tensor]:
    """Blocks as `[B, longest, 5]` with the mask of their tokens."""
    width = max(map(len, blocks))
    lengths = torch.tensor([len(b) for b in blocks])
    rows = torch.tensor([[*b, *[EMPTY] * (width - len(b))] for b in blocks])
    return rows, torch.arange(width)[None] < lengths[:, None]


def collate(
    goals: Sequence[Sequence[Row]], actions: Sequence[Sequence[tuple]], defs: Sequence[Sequence[Row]] | None = None
) -> Batch:
    goal, goal_mask = pad_rows(goals)
    def_rows, def_mask = pad_rows(defs) if defs is not None else (None, None)
    flat = [(*a, 0) for state in actions for a in state]
    counts = [len(state) for state in actions]
    return Batch(
        def_rows,
        def_mask,
        goal,
        goal_mask,
        torch.tensor(flat, dtype=torch.long).reshape(-1, 7),
        torch.repeat_interleave(torch.arange(len(counts)), torch.tensor(counts)),
        torch.tensor([i for n in counts for i in range(n)], dtype=torch.long),
    )


def collate_states(states: Sequence[EncodedState]) -> Batch:
    return collate([s.goal for s in states], [s.actions for s in states], [s.defs for s in states])


class Layer(nn.Module):
    """Pre-norm transformer layer whose keys and values can be extended by those of another block."""

    def __init__(self, cfg: NetConfig) -> None:
        super().__init__()
        self.heads = cfg.n_heads
        self.norm1 = nn.LayerNorm(cfg.d_model)
        self.qkv = nn.Linear(cfg.d_model, 3 * cfg.d_model)
        self.proj = nn.Linear(cfg.d_model, cfg.d_model)
        self.norm2 = nn.LayerNorm(cfg.d_model)
        self.up = nn.Linear(cfg.d_model, cfg.d_ff)
        self.down = nn.Linear(cfg.d_ff, cfg.d_model)
        self.drop = nn.Dropout(cfg.dropout)

    def forward(
        self, x: Tensor, visible: Tensor, before: tuple[Tensor, Tensor] | None = None
    ) -> tuple[Tensor, tuple[Tensor, Tensor]]:
        """`visible` marks the keys that may be read: those of `before`, then those of `x`."""
        b, n, d = x.shape
        q, k, v = self.qkv(self.norm1(x)).view(b, n, 3, self.heads, d // self.heads).permute(2, 0, 3, 1, 4)
        own = (k, v)
        if before is not None:
            k, v = torch.cat([before[0], k], 2), torch.cat([before[1], v], 2)
        y = F.scaled_dot_product_attention(q, k, v, attn_mask=visible[:, None, None])
        x = x + self.drop(self.proj(y.transpose(1, 2).reshape(b, n, d)))
        return x + self.drop(self.down(F.gelu(self.up(self.norm2(x))))), own


class InductionNet(nn.Module):
    def __init__(self, cfg: NetConfig) -> None:
        super().__init__()
        d = cfg.d_model
        if d % cfg.n_heads:
            raise ValueError(f"d_model {d} is not divisible by n_heads {cfg.n_heads}")
        self.cfg = cfg
        self.token_emb = nn.Embedding(len(TOKENS), d)
        self.depth_emb = nn.Embedding(MAX_TERM_DEPTH + 1, d)
        self.argument_emb = nn.Embedding(ARGUMENTS, d)
        self.type_emb = nn.Embedding(len(TYPES), d)
        self.parent_emb = nn.Embedding(len(TOKENS), d)
        self.def_pos_emb = nn.Embedding(cfg.max_def, d)
        self.goal_pos_emb = nn.Embedding(cfg.max_goal, d)
        self.layers = nn.ModuleList(Layer(cfg) for _ in range(cfg.n_layers))
        self.norm = nn.LayerNorm(d)
        self.drop = nn.Dropout(cfg.dropout)
        self.kind_emb = nn.Embedding(len(ACTION_KINDS), d)
        self.reversed_emb = nn.Embedding(2, d)
        self.generalises_emb = nn.Embedding(2, d)
        self.place_emb = nn.Embedding(2, d)
        self.policy = nn.Sequential(nn.Linear(4 * d, d), nn.GELU(), nn.Linear(d, 1))
        self.value = nn.Sequential(nn.Linear(d, d), nn.GELU(), nn.Linear(d, len(BIN_VALUES)))
        self.apply(self._initialise)

    @staticmethod
    def _initialise(module: nn.Module) -> None:
        """Embeddings from N(0, 0.02^2), linear maps from N(0, 1 / inputs).

        With 0.02 everywhere, a linear map of 128 inputs shrinks its input by a factor of four, and the network did not
        learn to use the goal within the number of steps that a CPU allows.
        """
        if isinstance(module, nn.Embedding):
            nn.init.normal_(module.weight, std=0.02)
        if isinstance(module, nn.Linear):
            nn.init.normal_(module.weight, std=module.in_features**-0.5)
            nn.init.zeros_(module.bias)

    def _embed(self, rows: Tensor, positions: nn.Embedding) -> Tensor:
        token, depth, argument, ty, parent = rows.unbind(-1)
        x = self.token_emb(token) + self.depth_emb(depth) + self.argument_emb(argument) + self.type_emb(ty)
        x = x + self.parent_emb(parent)
        return self.drop(x + positions.weight[: rows.shape[1]])

    def encode_defs(self, rows: Tensor, mask: Tensor) -> DefCache:
        """`rows` and `mask` are `Batch.defs` and `Batch.def_mask`."""
        x = self._embed(rows, self.def_pos_emb)
        kept = []
        for layer in self.layers:
            x, own = layer(x, mask)
            kept.append(own)
        return DefCache(kept, self.norm(x), mask)

    def forward(self, batch: Batch, cache: DefCache | None = None) -> tuple[Tensor, Tensor]:
        """Unnormalised scores of all actions, `[sum actions]`, and logits of the value bins, `[B, 7]`."""
        if cache is None:
            cache = self.encode_defs(batch.defs, batch.def_mask)
        x = self._embed(batch.goal, self.goal_pos_emb)
        visible = torch.cat([cache.mask, batch.goal_mask], 1)
        for layer, before in zip(self.layers, cache.layers, strict=True):
            x, _ = layer(x, visible, before)
        x = self.norm(x)
        state = x[:, 0]
        both = torch.cat([cache.out, x], 1)
        kind, rev, gen, place, p1, p2 = batch.actions[:, :GOOD].unbind(1)
        shift = cache.out.shape[1]
        first, second = (both[batch.owner, torch.where(p < 0, -1 - p, shift + p)] for p in (p1, p2))
        chosen = ((kind == KINDS["ind"]) | (kind == KINDS["cas"])).nonzero().squeeze(1)
        first = first.index_copy(0, chosen, self._of_variable(x, batch, chosen, p1[chosen], first[chosen]))
        what = self.kind_emb(kind) + self.reversed_emb(rev) + self.generalises_emb(gen) + self.place_emb(place)
        scores = self.policy(torch.cat([state[batch.owner], first, second, what], -1)).squeeze(-1)
        return scores, self.value(state)

    @staticmethod
    def _of_variable(x: Tensor, batch: Batch, chosen: Tensor, places: Tensor, first: Tensor) -> Tensor:
        """For actions on a variable, the mean vector of all its occurrences in the goal block, instead of `first`, the
        vector of the occurrence that the action points to.

        Which induction is right depends on where else the variable stands. A hidden goal keeps the pointer, so that the
        goal-blind ablation sees as much as before.
        """
        owner = batch.owner[chosen]
        tokens = batch.goal[owner, :, 0]
        own = tokens.gather(1, places[:, None])
        same = ((tokens == own) & batch.goal_mask[owner]).to(x.dtype)
        mean = torch.bmm(same[:, None], x[owner]).squeeze(1) / same.sum(1, keepdim=True)
        return torch.where(own == MASK, first, mean)


def by_state(scores: Tensor, batch: Batch) -> Tensor:
    """Scores as `[B, most actions]`, with minus infinity where a state has no further action."""
    width = int(batch.slot.max()) + 1 if batch.slot.numel() else 0
    dense = scores.new_full((batch.goal.shape[0], width), float("-inf"))
    return dense.index_put((batch.owner, batch.slot), scores)


def policy_loss(scores: Tensor, batch: Batch) -> tuple[Tensor, Tensor]:
    """For each state with a good action: minus the log of the probability of its good actions together, and whether the
    action ranked first is good. Equal scores rank by index, as in the search."""
    good = by_state((batch.actions[:, GOOD] > 0).float(), batch) > 0
    rows = good.any(1)
    good = good[rows]
    logp = F.log_softmax(by_state(scores.float(), batch)[rows], -1)
    loss = -torch.logsumexp(logp.masked_fill(~good, float("-inf")), -1)
    return loss, good.gather(1, logp.detach().argmax(-1, keepdim=True)).squeeze(1)


def mask_goal(batch: Batch, chosen: Tensor) -> None:
    """Hides the goal block of the chosen states, `[B]`, behind MASK tokens. Only CLS remains."""
    hidden = chosen[:, None] & batch.goal_mask
    hidden[:, 0] = False
    batch.goal[hidden] = batch.goal.new_tensor(HIDDEN)


def count_parameters(net: nn.Module) -> int:
    return sum(p.numel() for p in net.parameters())
