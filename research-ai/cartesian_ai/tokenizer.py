"""Compact 292-token grammar-constrained mathematical and scientific-float tokenizer.

Designed for `Implicate` / `CartesiaNet`:
- Compact vocabulary (292 tokens) keeps embedding parameters under 200K.
- Scientific floating-point numbers decompose into 4 micro-tokens:
    [FLOAT_SIGN, MANTISSA_HI (00..99), MANTISSA_LO (00..99), EXP (E-6..E+6)]
- Provides a mask of allowed next tokens, so that every completed sequence is a syntactically valid
  prefix expression. This holds for untrained models too and says nothing about correctness.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Sequence, Tuple


BINARY_OPS = ["+", "-", "*", "/", "^", "min", "max"]
UNARY_OPS = ["neg", "sin", "cos", "exp", "ln", "sqrt", "abs", "sq", "diff_x", "diff_t"]
VARIABLES = ["x", "y", "z", "w", "t", "q", "dq", "p", "m", "k", "c0", "c1", "c2", "c3", "pi", "e"]
TASK_TOKENS = [
    "<PAD>",
    "<BOS>",
    "<EOS>",
    "<TASK:SKETCH_2D>",
    "<TASK:DATA_REG>",
    "<TASK:IMPLICIT_2D>",
    "<TASK:SDF_3D>",
    "<TASK:PDE_DISCOVER>",
    "<TASK:LAGRANGIAN>",
    "<TASK:INTEGRATE>",
    "<TASK:LEAN_TACTIC>",
]
FLOAT_SIGNS = ["F:+", "F:-"]
MANTISSA_HI = [f"MH:{i:02d}" for i in range(100)]
MANTISSA_LO = [f"ML:{i:02d}" for i in range(100)]
EXPONENTS = [f"E:{e:+d}" for e in range(-6, 7)]
SMALL_INTS = [f"INT:{i}" for i in range(-16, 17)]

FLOAT_EXP_MIN = -6
FLOAT_EXP_MAX = 6
# Largest and smallest nonzero magnitudes the 4-token float code can hold.
MAX_FLOAT_MAGNITUDE = 9.999e6
MIN_FLOAT_MAGNITUDE = 1.0e-9


@dataclass
class GrammarState:
    """Tracks remaining open AST slots and current floating-point micro-token phase."""

    open_slots: int = 1
    float_phase: int = 0  # 0=normal AST node, 1=expect MH, 2=expect ML, 3=expect EXP
    done: bool = False


class CartesianMathTokenizer:
    def __init__(self) -> None:
        self.vocab: List[str] = (
            TASK_TOKENS
            + [f"OP:{op}" for op in BINARY_OPS]
            + [f"OP:{op}" for op in UNARY_OPS]
            + [f"VAR:{v}" for v in VARIABLES]
            + SMALL_INTS
            + FLOAT_SIGNS
            + MANTISSA_HI
            + MANTISSA_LO
            + EXPONENTS
        )
        self.tok_to_id = {tok: idx for idx, tok in enumerate(self.vocab)}
        self.id_to_tok = {idx: tok for idx, tok in enumerate(self.vocab)}
        # Disambiguated calculus task alias sharing slot 9 (<TASK:INTEGRATE>) to keep vocab_size=292,
        # so that existing v0/v1 .ctsn weights still load.
        self.tok_to_id["<TASK:SYMBOLIC_DIFF>"] = self.tok_to_id["<TASK:INTEGRATE>"]

        self.pad_id = self.tok_to_id["<PAD>"]
        self.bos_id = self.tok_to_id["<BOS>"]
        self.eos_id = self.tok_to_id["<EOS>"]

        self.binary_ids = {self.tok_to_id[f"OP:{op}"] for op in BINARY_OPS}
        self.unary_ids = {self.tok_to_id[f"OP:{op}"] for op in UNARY_OPS}
        self.leaf_ids = (
            {self.tok_to_id[f"VAR:{v}"] for v in VARIABLES}
            | {self.tok_to_id[t] for t in SMALL_INTS}
        )
        self.float_sign_ids = {self.tok_to_id[t] for t in FLOAT_SIGNS}
        self.mh_ids = {self.tok_to_id[t] for t in MANTISSA_HI}
        self.ml_ids = {self.tok_to_id[t] for t in MANTISSA_LO}
        self.exp_ids = {self.tok_to_id[t] for t in EXPONENTS}

    @property
    def vocab_size(self) -> int:
        return len(self.vocab)

    def encode_float(self, val: float) -> List[str]:
        """Encode `val` with a 4-digit decimal mantissa, rounding to nearest.

        The relative rounding error is at most 5e-4 for 1e-6 <= |val| <= 9.999e6
        (approached just above a power of ten). Between 1e-9 and 1e-6 the
        exponent is pinned at E-6 and leading digits are lost gradually. A carry
        out of the mantissa (9.9996 -> 10.00) moves into the exponent.

        Raises ValueError for NaN, infinities, magnitudes that round above
        9.999e6 and nonzero magnitudes that round to zero; none of these can be
        represented, and silently saturating them would corrupt a label.
        """
        val = float(val)
        if not math.isfinite(val):
            raise ValueError(f"cannot encode non-finite value {val!r}")
        if val == 0.0:
            return ["INT:0"]
        if val.is_integer() and -16 <= int(val) <= 16:
            return [f"INT:{int(val)}"]
        sign = "F:+" if val >= 0 else "F:-"
        aval = abs(val)
        exp = max(FLOAT_EXP_MIN, int(math.floor(math.log10(aval))))
        digits = int(round(aval / (10.0 ** exp) * 1000.0)) if exp <= FLOAT_EXP_MAX else 10000
        if digits >= 10000:
            exp += 1
            digits = 1000
        if exp > FLOAT_EXP_MAX:
            raise ValueError(f"|{val!r}| exceeds the largest encodable magnitude {MAX_FLOAT_MAGNITUDE}")
        if digits == 0:
            raise ValueError(f"nonzero {val!r} is below the smallest encodable magnitude {MIN_FLOAT_MAGNITUDE}")
        mh = digits // 100
        ml = digits % 100
        return [sign, f"MH:{mh:02d}", f"ML:{ml:02d}", f"E:{exp:+d}"]

    def decode_float(self, sign_tok: str, mh_tok: str, ml_tok: str, exp_tok: str) -> float:
        sign = 1.0 if sign_tok == "F:+" else -1.0
        mh = int(mh_tok.split(":")[1])
        ml = int(ml_tok.split(":")[1])
        exp = int(exp_tok.split(":")[1])
        mantissa = (mh * 100 + ml) / 1000.0
        return sign * mantissa * (10.0 ** exp)

    def encode_prefix(self, tokens: Sequence[str], task: str = "<TASK:DATA_REG>") -> List[int]:
        ids = [self.bos_id, self.tok_to_id[task]]
        for tok in tokens:
            if tok.startswith("NUM:"):
                val = float(tok.split(":", 1)[1])
                for ft in self.encode_float(val):
                    ids.append(self.tok_to_id[ft])
            else:
                ids.append(self.tok_to_id[tok])
        ids.append(self.eos_id)
        return ids

    def valid_next_token_mask(self, state: GrammarState, remaining_budget: int) -> List[bool]:
        """Tokens that can still be completed to a valid prefix expression within `remaining_budget`."""
        mask = [False] * self.vocab_size
        if state.done:
            mask[self.pad_id] = True
            return mask
        if state.float_phase == 1:
            for i in self.mh_ids:
                mask[i] = True
            return mask
        if state.float_phase == 2:
            for i in self.ml_ids:
                mask[i] = True
            return mask
        if state.float_phase == 3:
            for i in self.exp_ids:
                mask[i] = True
            return mask

        if state.open_slots == 0:
            mask[self.eos_id] = True
            return mask

        # Leaf variables & small ints are always valid when open_slots >= 1
        for i in self.leaf_ids:
            mask[i] = True
        # 4-token scientific float requires room for 3 extra micro-tokens + remaining slots
        if remaining_budget >= state.open_slots + 3:
            for i in self.float_sign_ids:
                mask[i] = True
        # Unary ops preserve open_slots but consume 1 token
        if remaining_budget >= state.open_slots + 1:
            for i in self.unary_ids:
                mask[i] = True
        # Binary ops increase open_slots by 1 (need +2 total future tokens)
        if remaining_budget >= state.open_slots + 2:
            for i in self.binary_ids:
                mask[i] = True
        return mask

    def step_grammar(self, state: GrammarState, token_id: int) -> GrammarState:
        if token_id == self.eos_id:
            return GrammarState(open_slots=0, float_phase=0, done=True)
        if state.float_phase == 1:
            return GrammarState(open_slots=state.open_slots, float_phase=2)
        if state.float_phase == 2:
            return GrammarState(open_slots=state.open_slots, float_phase=3)
        if state.float_phase == 3:
            return GrammarState(open_slots=state.open_slots - 1, float_phase=0)
        if token_id in self.float_sign_ids:
            return GrammarState(open_slots=state.open_slots, float_phase=1)
        if token_id in self.binary_ids:
            return GrammarState(open_slots=state.open_slots + 1, float_phase=0)
        if token_id in self.unary_ids:
            return GrammarState(open_slots=state.open_slots, float_phase=0)
        if token_id in self.leaf_ids:
            return GrammarState(open_slots=state.open_slots - 1, float_phase=0)
        return state


def _self_test() -> None:
    tok = CartesianMathTokenizer()
    assert 250 <= tok.vocab_size <= 384, f"unexpected vocab_size={tok.vocab_size}"
    # Roundtrip scientific float
    enc_f = tok.encode_float(-3.142)
    val = tok.decode_float(*enc_f)
    assert abs(val - (-3.142)) < 1e-3, f"got {val}"
    # A mantissa carry must reach the exponent (9.9996 -> 10.00, not 9.999)
    assert tok.encode_float(9.9996) == ["F:+", "MH:10", "ML:00", "E:+1"]

    # Verify grammar mask over prefix expression: + (* x x) (sin 2.5)
    seq = ["OP:+", "OP:*", "VAR:x", "VAR:x", "OP:sin", "NUM:2.5"]
    ids = tok.encode_prefix(seq)
    state = GrammarState()
    body = ids[2:]  # skip <BOS>, <TASK>
    for idx, tid in enumerate(body):
        remaining = len(body) - idx
        mask = tok.valid_next_token_mask(state, remaining_budget=remaining)
        assert mask[tid], f"grammar rejected valid token {tok.id_to_tok[tid]} at step {idx}"
        state = tok.step_grammar(state, tid)
    assert state.done and state.open_slots == 0
    print(f"[Implicate Tokenizer] OK — vocab_size={tok.vocab_size}, grammar masking verified.")


if __name__ == "__main__":
    _self_test()
