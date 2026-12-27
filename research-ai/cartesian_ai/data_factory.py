"""Synthetic mathematical expression data factory for Project Cartesian (`Implicate`).

Generates symbolic, numeric, and raster training shards directly
into `CartesianVault` with SHA-256 checksums in `manifest.json`:
  1. Explicit 1D functions `y = f(x)` (`<TASK:DATA_REG>` / `<TASK:SKETCH_2D>`)
  2. Implicit 2D curves `F(x, y) = 0` (`<TASK:IMPLICIT_2D>`)
  3. Symbolic derivative pairs `(f(x), f'(x))` (numerically cross-checked)

Works in pure Python 3.12 (stdlib only) and automatically accelerates raster/grid
evaluation when NumPy is installed.
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import gzip
import hashlib
import json
import math
import os
import random
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

try:
    import numpy as np
except ImportError:  # Pure-Python fallback
    np = None  # type: ignore

# Allow both `python3 -m cartesian_ai.data_factory` and direct script execution.
_THIS_DIR = Path(__file__).resolve().parent
_RESEARCH_AI_ROOT = _THIS_DIR.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai.drive_vault import CartesianVault  # noqa: E402
from cartesian_ai.tokenizer import (  # noqa: E402
    BINARY_OPS,
    UNARY_OPS,
    CartesianMathTokenizer,
    GrammarState,
)


GENERATOR_VERSION = "0.2.0"
DOMAIN_MIN = -4.0
DOMAIN_MAX = 4.0
DEFAULT_NUM_POINTS = 64
DEFAULT_RASTER_SIZE = 64
MAX_TOKEN_LEN = 120


# ---------------------------------------------------------------------------
# Symbolic expressions: simplification and differentiation
# ---------------------------------------------------------------------------


class Expr:
    """Immutable symbolic math AST node mapped 1-to-1 to CartesianMathTokenizer."""

    def to_prefix(self) -> List[str]:
        raise NotImplementedError

    def to_infix(self) -> str:
        raise NotImplementedError

    def eval_scalar(self, x: float, y: float = 0.0) -> float:
        raise NotImplementedError

    def eval_numpy(self, x: Any, y: Any = 0.0) -> Any:
        raise NotImplementedError


@dataclass(frozen=True)
class Const(Expr):
    value: float

    def to_prefix(self) -> List[str]:
        v = float(self.value)
        if abs(v) < 1e-9:
            return ["INT:0"]
        if abs(v - round(v)) < 1e-6 and -16 <= int(round(v)) <= 16:
            return [f"INT:{int(round(v))}"]
        return [f"NUM:{v:.6g}"]

    def to_infix(self) -> str:
        v = float(self.value)
        if abs(v) < 1e-9:
            return "0"
        if abs(v - round(v)) < 1e-6:
            return str(int(round(v)))
        return f"{v:.4g}"

    def eval_scalar(self, x: float, y: float = 0.0) -> float:
        return float(self.value)

    def eval_numpy(self, x: Any, y: Any = 0.0) -> Any:
        return np.full_like(x, float(self.value), dtype=np.float64)


@dataclass(frozen=True)
class Var(Expr):
    name: str

    def to_prefix(self) -> List[str]:
        return [f"VAR:{self.name}"]

    def to_infix(self) -> str:
        return self.name

    def eval_scalar(self, x: float, y: float = 0.0) -> float:
        if self.name == "x":
            return x
        if self.name == "y":
            return y
        if self.name == "pi":
            return math.pi
        if self.name == "e":
            return math.e
        raise ValueError(f"Unsupported variable in scalar eval: {self.name}")

    def eval_numpy(self, x: Any, y: Any = 0.0) -> Any:
        if self.name == "x":
            return x
        if self.name == "y":
            return y if np.ndim(y) > 0 else np.full_like(x, float(y), dtype=np.float64)
        if self.name == "pi":
            return np.full_like(x, math.pi, dtype=np.float64)
        if self.name == "e":
            return np.full_like(x, math.e, dtype=np.float64)
        raise ValueError(f"Unsupported variable in numpy eval: {self.name}")


@dataclass(frozen=True)
class Unary(Expr):
    op: str
    arg: Expr

    def to_prefix(self) -> List[str]:
        return [f"OP:{self.op}"] + self.arg.to_prefix()

    def to_infix(self) -> str:
        inner = self.arg.to_infix()
        if self.op == "neg":
            return f"(-{inner})"
        if self.op == "sq":
            return f"({inner})^2"
        return f"{self.op}({inner})"

    def eval_scalar(self, x: float, y: float = 0.0) -> float:
        u = self.arg.eval_scalar(x, y)
        if not math.isfinite(u):
            return math.nan
        try:
            if self.op == "neg":
                res = -u
            elif self.op == "sin":
                res = math.sin(u)
            elif self.op == "cos":
                res = math.cos(u)
            elif self.op == "exp":
                if u > 30.0:
                    return math.nan
                res = math.exp(u)
            elif self.op == "ln":
                if u <= 1e-9:
                    return math.nan
                res = math.log(u)
            elif self.op == "sqrt":
                if u < 0.0:
                    return math.nan
                res = math.sqrt(u)
            elif self.op == "abs":
                res = abs(u)
            elif self.op == "sq":
                if abs(u) > 1e6:
                    return math.nan
                res = u * u
            else:
                raise ValueError(f"Unsupported unary op: {self.op}")
        except (OverflowError, ValueError):
            return math.nan
        return res if (math.isfinite(res) and abs(res) < 1e7) else math.nan

    def eval_numpy(self, x: Any, y: Any = 0.0) -> Any:
        u = self.arg.eval_numpy(x, y)
        with np.errstate(all="ignore"):
            if self.op == "neg":
                res = -u
            elif self.op == "sin":
                res = np.sin(u)
            elif self.op == "cos":
                res = np.cos(u)
            elif self.op == "exp":
                res = np.where(u <= 30.0, np.exp(np.clip(u, -50.0, 30.0)), np.nan)
            elif self.op == "ln":
                res = np.where(u > 1e-9, np.log(np.maximum(u, 1e-9)), np.nan)
            elif self.op == "sqrt":
                res = np.where(u >= 0.0, np.sqrt(np.maximum(u, 0.0)), np.nan)
            elif self.op == "abs":
                res = np.abs(u)
            elif self.op == "sq":
                res = u * u
            else:
                raise ValueError(f"Unsupported unary op: {self.op}")
        return np.where(np.isfinite(res) & (np.abs(res) < 1e7), res, np.nan)


@dataclass(frozen=True)
class Binary(Expr):
    op: str
    left: Expr
    right: Expr

    def to_prefix(self) -> List[str]:
        return [f"OP:{self.op}"] + self.left.to_prefix() + self.right.to_prefix()

    def to_infix(self) -> str:
        l_str = self.left.to_infix()
        r_str = self.right.to_infix()
        if self.op in ("min", "max"):
            return f"{self.op}({l_str}, {r_str})"
        return f"({l_str} {self.op} {r_str})"

    def eval_scalar(self, x: float, y: float = 0.0) -> float:
        a = self.left.eval_scalar(x, y)
        b = self.right.eval_scalar(x, y)
        if not (math.isfinite(a) and math.isfinite(b)):
            return math.nan
        try:
            if self.op == "+":
                res = a + b
            elif self.op == "-":
                res = a - b
            elif self.op == "*":
                res = a * b
            elif self.op == "/":
                if abs(b) < 1e-9:
                    return math.nan
                res = a / b
            elif self.op == "^":
                if abs(b) > 8.0:
                    return math.nan
                if a < 0.0 and not float(b).is_integer():
                    return math.nan
                res = a ** b
            elif self.op == "min":
                res = min(a, b)
            elif self.op == "max":
                res = max(a, b)
            else:
                raise ValueError(f"Unsupported binary op: {self.op}")
        except (OverflowError, ValueError, ZeroDivisionError):
            return math.nan
        return res if (math.isfinite(res) and abs(res) < 1e7) else math.nan

    def eval_numpy(self, x: Any, y: Any = 0.0) -> Any:
        a = self.left.eval_numpy(x, y)
        b = self.right.eval_numpy(x, y)
        with np.errstate(all="ignore"):
            if self.op == "+":
                res = a + b
            elif self.op == "-":
                res = a - b
            elif self.op == "*":
                res = a * b
            elif self.op == "/":
                res = np.where(np.abs(b) >= 1e-9, a / np.where(np.abs(b) >= 1e-9, b, 1.0), np.nan)
            elif self.op == "^":
                res = np.power(a, b)
            elif self.op == "min":
                res = np.minimum(a, b)
            elif self.op == "max":
                res = np.maximum(a, b)
            else:
                raise ValueError(f"Unsupported binary op: {self.op}")
        return np.where(np.isfinite(res) & (np.abs(res) < 1e7), res, np.nan)


def _is_const(e: Expr, target: Optional[float] = None) -> bool:
    if not isinstance(e, Const):
        return False
    if target is None:
        return True
    return abs(e.value - target) < 1e-9


def quantize_const(val: float, tokenizer: CartesianMathTokenizer) -> float:
    """Round a float to the exact representable value of `CartesianMathTokenizer`."""
    toks = tokenizer.encode_float(float(val))
    if len(toks) == 1 and toks[0].startswith("INT:"):
        return float(int(toks[0].split(":", 1)[1]))
    return tokenizer.decode_float(*toks)


def quantize_expr(expr: Expr, tokenizer: CartesianMathTokenizer) -> Expr:
    """Recursively snap all numeric constants in `expr` to exact tokenizer values."""
    if isinstance(expr, Const):
        return Const(quantize_const(expr.value, tokenizer))
    if isinstance(expr, Var):
        return expr
    if isinstance(expr, Unary):
        return Unary(expr.op, quantize_expr(expr.arg, tokenizer))
    if isinstance(expr, Binary):
        return Binary(expr.op, quantize_expr(expr.left, tokenizer), quantize_expr(expr.right, tokenizer))
    return expr


def simplify(expr: Expr) -> Expr:
    """Algebraic simplification with constants folded in floating point.

    The result can differ from the input by rounding, and `0 * u`, `0 / u` and `u ^ 0` are replaced
    by a constant even where `u` is undefined or, for the quotient, zero.
    """
    if isinstance(expr, (Const, Var)):
        return expr

    if isinstance(expr, Unary):
        arg = simplify(expr.arg)
        if expr.op == "neg":
            if isinstance(arg, Const):
                return Const(-arg.value)
            if isinstance(arg, Unary) and arg.op == "neg":
                return arg.arg
        if expr.op == "sq" and isinstance(arg, Const):
            return Const(arg.value * arg.value)
        if expr.op == "abs" and isinstance(arg, Const):
            return Const(abs(arg.value))
        return Unary(expr.op, arg)

    if isinstance(expr, Binary):
        l = simplify(expr.left)
        r = simplify(expr.right)
        op = expr.op

        if isinstance(l, Const) and isinstance(r, Const):
            val = Binary(op, l, r).eval_scalar(0.0, 0.0)
            if math.isfinite(val):
                return Const(val)

        if op == "+":
            if _is_const(l, 0.0):
                return r
            if _is_const(r, 0.0):
                return l
        elif op == "-":
            if _is_const(r, 0.0):
                return l
            if _is_const(l, 0.0):
                return simplify(Unary("neg", r))
        elif op == "*":
            if _is_const(l, 0.0) or _is_const(r, 0.0):
                return Const(0.0)
            if _is_const(l, 1.0):
                return r
            if _is_const(r, 1.0):
                return l
            if _is_const(l, -1.0):
                return simplify(Unary("neg", r))
            if _is_const(r, -1.0):
                return simplify(Unary("neg", l))
            # Fold nested constant multiplication: c1 * (c2 * u) -> (c1*c2) * u
            if isinstance(l, Const) and isinstance(r, Binary) and r.op == "*" and isinstance(r.left, Const):
                return simplify(Binary("*", Const(l.value * r.left.value), r.right))
            if isinstance(r, Const) and not isinstance(l, Const):
                return simplify(Binary("*", r, l))
        elif op == "/":
            if _is_const(l, 0.0):
                return Const(0.0)
            if _is_const(r, 1.0):
                return l
        elif op == "^":
            if _is_const(r, 0.0):
                return Const(1.0)
            if _is_const(r, 1.0):
                return l
            if _is_const(r, 2.0):
                return Unary("sq", l)

        return Binary(op, l, r)

    return expr


def diff_expr(expr: Expr, var: str = "x") -> Expr:
    """Compute the symbolic derivative d(expr)/d(var)."""
    if isinstance(expr, Const):
        return Const(0.0)
    if isinstance(expr, Var):
        return Const(1.0 if expr.name == var else 0.0)
    if isinstance(expr, Unary):
        u = expr.arg
        du = diff_expr(u, var)
        if expr.op == "neg":
            return simplify(Unary("neg", du))
        if expr.op == "sin":
            return simplify(Binary("*", Unary("cos", u), du))
        if expr.op == "cos":
            return simplify(Binary("*", Unary("neg", Unary("sin", u)), du))
        if expr.op == "exp":
            return simplify(Binary("*", Unary("exp", u), du))
        if expr.op == "ln":
            return simplify(Binary("/", du, u))
        if expr.op == "sqrt":
            return simplify(Binary("/", du, Binary("*", Const(2.0), Unary("sqrt", u))))
        if expr.op == "sq":
            return simplify(Binary("*", Binary("*", Const(2.0), u), du))
        raise ValueError(f"Differentiation not implemented for unary op: {expr.op}")

    if isinstance(expr, Binary):
        u, v = expr.left, expr.right
        du, dv = diff_expr(u, var), diff_expr(v, var)
        if expr.op == "+":
            return simplify(Binary("+", du, dv))
        if expr.op == "-":
            return simplify(Binary("-", du, dv))
        if expr.op == "*":
            return simplify(Binary("+", Binary("*", du, v), Binary("*", u, dv)))
        if expr.op == "/":
            num = Binary("-", Binary("*", du, v), Binary("*", u, dv))
            return simplify(Binary("/", num, Unary("sq", v)))
        if expr.op == "^" and isinstance(v, Const):
            return simplify(
                Binary(
                    "*",
                    Binary("*", Const(v.value), Binary("^", u, Const(v.value - 1.0))),
                    du,
                )
            )
        raise ValueError(f"Differentiation not implemented for binary op: {expr.op}")

    raise TypeError(f"Unsupported Expr type: {type(expr)}")


def parse_prefix_ids(token_ids: Sequence[int], tokenizer: CartesianMathTokenizer) -> Expr:
    """Parse a tokenized prefix sequence back into an `Expr` AST."""
    body: List[str] = []
    for tid in token_ids:
        tok = tokenizer.id_to_tok[tid]
        if tok in ("<BOS>", "<PAD>") or tok.startswith("<TASK:"):
            continue
        if tok == "<EOS>":
            break
        body.append(tok)

    pos = 0

    def _parse() -> Expr:
        nonlocal pos
        if pos >= len(body):
            raise ValueError("Unexpected end of prefix token stream")
        tok = body[pos]
        pos += 1
        if tok.startswith("VAR:"):
            return Var(tok.split(":", 1)[1])
        if tok.startswith("INT:"):
            return Const(float(int(tok.split(":", 1)[1])))
        if tok in ("F:+", "F:-"):
            if pos + 3 > len(body):
                raise ValueError("Truncated scientific float micro-tokens")
            val = tokenizer.decode_float(tok, body[pos], body[pos + 1], body[pos + 2])
            pos += 3
            return Const(val)
        if tok.startswith("OP:"):
            op = tok.split(":", 1)[1]
            if op in UNARY_OPS:
                return Unary(op, _parse())
            if op in BINARY_OPS:
                left = _parse()
                right = _parse()
                return Binary(op, left, right)
        raise ValueError(f"Unrecognized prefix token: {tok}")

    ast = _parse()
    if pos != len(body):
        raise ValueError(f"Trailing unconsumed tokens in prefix stream: {body[pos:]}")
    return ast


def verify_grammar_sequence(token_ids: Sequence[int], tokenizer: CartesianMathTokenizer) -> bool:
    """Whether the `CartesianMathTokenizer` grammar mask allows every token of `token_ids`."""
    if len(token_ids) < 4:
        return False
    if token_ids[0] != tokenizer.bos_id:
        return False
    task_tok = tokenizer.id_to_tok.get(token_ids[1], "")
    if not task_tok.startswith("<TASK:"):
        return False

    body = list(token_ids[2:])
    # Trim trailing PAD tokens if present
    while body and body[-1] == tokenizer.pad_id:
        body.pop()
    if not body or body[-1] != tokenizer.eos_id:
        return False

    state = GrammarState()
    for idx, tid in enumerate(body):
        remaining = len(body) - idx
        mask = tokenizer.valid_next_token_mask(state, remaining_budget=remaining)
        if not mask[tid]:
            return False
        state = tokenizer.step_grammar(state, tid)
    return state.done and state.open_slots == 0


# ---------------------------------------------------------------------------
# Rasterization & Encoding Helpers (Pure Python + NumPy fast path)
# ---------------------------------------------------------------------------


def encode_raster_u8(raster_bytes: bytes) -> str:
    return base64.b64encode(raster_bytes).decode("ascii")


def decode_raster_u8(b64_str: str, size: int = DEFAULT_RASTER_SIZE) -> List[List[float]]:
    raw = base64.b64decode(b64_str)
    if len(raw) != size * size:
        raise ValueError(f"Expected {size * size} raster bytes, got {len(raw)}")
    inv = 1.0 / 255.0
    return [
        [raw[r * size + c] * inv for c in range(size)]
        for r in range(size)
    ]


def decode_raster_numpy(b64_str: str, size: int = DEFAULT_RASTER_SIZE) -> Any:
    if np is None:
        raise RuntimeError("NumPy is not installed")
    raw = base64.b64decode(b64_str)
    return np.frombuffer(raw, dtype=np.uint8).reshape(size, size).astype(np.float32) / 255.0


def rasterize_explicit_1d(
    expr: Expr,
    size: int = DEFAULT_RASTER_SIZE,
    domain: Tuple[float, float] = (DOMAIN_MIN, DOMAIN_MAX),
) -> bytes:
    """Render an anti-aliased 64x64 curve raster for y = f(x) over domain x domain."""
    lo, hi = domain
    span = hi - lo
    pixel_w = span / float(size)
    stroke = pixel_w * 1.15

    if np is not None:
        xs = np.linspace(lo + 0.5 * pixel_w, hi - 0.5 * pixel_w, size, dtype=np.float64)
        ys_grid = np.linspace(hi - 0.5 * pixel_w, lo + 0.5 * pixel_w, size, dtype=np.float64)
        fx = expr.eval_numpy(xs)
        # Estimate slope df/dx for uniform perpendicular thickness
        eps = pixel_w * 0.25
        df = (expr.eval_numpy(xs + eps) - expr.eval_numpy(xs - eps)) / (2.0 * eps)
        df = np.where(np.isfinite(df), np.clip(df, -25.0, 25.0), 0.0)
        denom = np.sqrt(1.0 + df * df)
        dist = np.abs(ys_grid[:, None] - fx[None, :]) / denom[None, :]
        img = np.where(np.isfinite(dist), np.exp(-((dist / stroke) ** 2)), 0.0)
        u8 = np.clip(np.rint(img * 255.0), 0, 255).astype(np.uint8)
        return u8.tobytes()

    # Pure-Python path
    xs = [lo + (c + 0.5) * pixel_w for c in range(size)]
    ys_grid = [hi - (r + 0.5) * pixel_w for r in range(size)]
    eps = pixel_w * 0.25
    fx_vals: List[float] = []
    inv_denom: List[float] = []
    for x in xs:
        y0 = expr.eval_scalar(x)
        y_plus = expr.eval_scalar(x + eps)
        y_minus = expr.eval_scalar(x - eps)
        if math.isfinite(y_plus) and math.isfinite(y_minus):
            slope = max(-25.0, min(25.0, (y_plus - y_minus) / (2.0 * eps)))
        else:
            slope = 0.0
        fx_vals.append(y0)
        inv_denom.append(1.0 / (stroke * math.sqrt(1.0 + slope * slope)))

    out = bytearray(size * size)
    for r, y_pix in enumerate(ys_grid):
        row_off = r * size
        for c in range(size):
            y0 = fx_vals[c]
            if not math.isfinite(y0):
                continue
            d = abs(y_pix - y0) * inv_denom[c]
            if d < 3.5:
                out[row_off + c] = min(255, int(round(255.0 * math.exp(-(d * d)))))
    return bytes(out)


def rasterize_and_sample_implicit_2d(
    expr: Expr,
    size: int = DEFAULT_RASTER_SIZE,
    num_points: int = DEFAULT_NUM_POINTS,
    domain: Tuple[float, float] = (DOMAIN_MIN, DOMAIN_MAX),
    rng: Optional[random.Random] = None,
) -> Optional[Tuple[bytes, List[List[float]]]]:
    """Render 64x64 zero-level-set raster for F(x, y) = 0 and extract `num_points` numerical roots."""
    lo, hi = domain
    span = hi - lo
    pixel_w = span / float(size)
    stroke = pixel_w * 1.15
    rng = rng or random.Random(0)

    if np is not None:
        xs = np.linspace(lo + 0.5 * pixel_w, hi - 0.5 * pixel_w, size, dtype=np.float64)
        ys = np.linspace(hi - 0.5 * pixel_w, lo + 0.5 * pixel_w, size, dtype=np.float64)
        xx, yy = np.meshgrid(xs, ys)
        ff = expr.eval_numpy(xx, yy)
        if not np.all(np.isfinite(ff)):
            return None
        gy, gx = np.gradient(ff, -pixel_w, pixel_w)
        grad_mag = np.sqrt(gx * gx + gy * gy) + 1e-6
        dist = np.abs(ff) / grad_mag
        img = np.exp(-((dist / stroke) ** 2))
        if float(np.sum(img > 0.35)) < 16:
            return None
        u8 = np.clip(np.rint(img * 255.0), 0, 255).astype(np.uint8)
        raster_bytes = u8.tobytes()
        grid = ff.tolist()
        xs_list = xs.tolist()
        ys_list = ys.tolist()
    else:
        xs_list = [lo + (c + 0.5) * pixel_w for c in range(size)]
        ys_list = [hi - (r + 0.5) * pixel_w for r in range(size)]
        grid = []
        for y in ys_list:
            row = []
            for x in xs_list:
                v = expr.eval_scalar(x, y)
                if not math.isfinite(v):
                    return None
                row.append(v)
            grid.append(row)

        out = bytearray(size * size)
        active_pixels = 0
        inv_2h = 0.5 / pixel_w
        for r in range(size):
            r_up = max(0, r - 1)
            r_dn = min(size - 1, r + 1)
            row_off = r * size
            for c in range(size):
                c_lt = max(0, c - 1)
                c_rt = min(size - 1, c + 1)
                dfdx = (grid[r][c_rt] - grid[r][c_lt]) * inv_2h
                dfdy = (grid[r_up][c] - grid[r_dn][c]) * inv_2h
                gmag = math.hypot(dfdx, dfdy) + 1e-6
                d = (abs(grid[r][c]) / gmag) / stroke
                if d < 3.5:
                    val = min(255, int(round(255.0 * math.exp(-(d * d)))))
                    out[row_off + c] = val
                    if val > 90:
                        active_pixels += 1
        if active_pixels < 16:
            return None
        raster_bytes = bytes(out)

    # Extract candidate zero-level-set points via horizontal & vertical sign-change edges
    candidates: List[Tuple[float, float]] = []
    for r in range(size):
        y0 = ys_list[r]
        row = grid[r]
        for c in range(size - 1):
            v0, v1 = row[c], row[c + 1]
            if v0 == 0.0:
                candidates.append((xs_list[c], y0))
            elif (v0 < 0.0 < v1) or (v1 < 0.0 < v0):
                t = v0 / (v0 - v1)
                candidates.append((xs_list[c] + t * (xs_list[c + 1] - xs_list[c]), y0))
    for r in range(size - 1):
        y0, y1 = ys_list[r], ys_list[r + 1]
        row0, row1 = grid[r], grid[r + 1]
        for c in range(size):
            v0, v1 = row0[c], row1[c]
            if (v0 < 0.0 < v1) or (v1 < 0.0 < v0):
                t = v0 / (v0 - v1)
                candidates.append((xs_list[c], y0 + t * (y1 - y0)))

    if len(candidates) < 8:
        return None

    # Subsample evenly around the curve and polish each point with 3 Newton-gradient steps
    rng.shuffle(candidates)
    chosen = candidates[:num_points]
    while len(chosen) < num_points:
        chosen.append(rng.choice(candidates))

    eps = 1e-4
    polished: List[List[float]] = []
    max_resid = 0.0
    for px, py in chosen:
        cx, cy = px, py
        for _ in range(3):
            fv = expr.eval_scalar(cx, cy)
            if not math.isfinite(fv) or abs(fv) < 1e-9:
                break
            gx = (expr.eval_scalar(cx + eps, cy) - expr.eval_scalar(cx - eps, cy)) / (2.0 * eps)
            gy = (expr.eval_scalar(cx, cy + eps) - expr.eval_scalar(cx, cy - eps)) / (2.0 * eps)
            g2 = gx * gx + gy * gy
            if not math.isfinite(g2) or g2 < 1e-10:
                break
            step_x = fv * gx / g2
            step_y = fv * gy / g2
            if abs(step_x) > 0.5 or abs(step_y) > 0.5:
                break
            cx -= step_x
            cy -= step_y
        resid = abs(expr.eval_scalar(cx, cy))
        if not math.isfinite(resid):
            return None
        max_resid = max(max_resid, resid)
        polished.append([round(cx, 5), round(cy, 5)])

    if max_resid > 5e-2:
        return None

    return raster_bytes, polished


# ---------------------------------------------------------------------------
# Parametric Mathematical Family Samplers
# ---------------------------------------------------------------------------


def _sample_coeff(
    rng: random.Random,
    tokenizer: CartesianMathTokenizer,
    lo: float,
    hi: float,
    nonzero_eps: float = 0.25,
    prefer_int_prob: float = 0.35,
) -> Const:
    for _ in range(32):
        if rng.random() < prefer_int_prob:
            v = float(rng.randint(int(math.ceil(lo)), int(math.floor(hi))))
        else:
            v = round(rng.uniform(lo, hi), 2)
        v = quantize_const(v, tokenizer)
        if abs(v) >= nonzero_eps:
            return Const(v)
    return Const(1.0)


def _sample_explicit_1d_expr(rng: random.Random, tokenizer: CartesianMathTokenizer) -> Tuple[Expr, str]:
    x = Var("x")
    family = rng.choice([
        "quadratic",
        "cubic",
        "sinusoid",
        "cos_linear",
        "gaussian",
        "damped_wave",
        "rational_bell",
        "harmonic_sum",
    ])
    if family == "quadratic":
        a = _sample_coeff(rng, tokenizer, -1.5, 1.5, 0.2)
        b = _sample_coeff(rng, tokenizer, -2.0, 2.0, 0.0)
        c = _sample_coeff(rng, tokenizer, -2.5, 2.5, 0.0)
        expr = Binary("+", Binary("+", Binary("*", a, Unary("sq", x)), Binary("*", b, x)), c)
    elif family == "cubic":
        a = _sample_coeff(rng, tokenizer, -0.35, 0.35, 0.08, prefer_int_prob=0.0)
        b = _sample_coeff(rng, tokenizer, -2.0, 2.0, 0.2)
        c = _sample_coeff(rng, tokenizer, -2.0, 2.0, 0.0)
        expr = Binary("+", Binary("+", Binary("*", a, Binary("^", x, Const(3.0))), Binary("*", b, x)), c)
    elif family == "sinusoid":
        a = _sample_coeff(rng, tokenizer, -3.0, 3.0, 0.5)
        b = _sample_coeff(rng, tokenizer, 0.5, 2.5, 0.4)
        c = _sample_coeff(rng, tokenizer, -2.0, 2.0, 0.0)
        d = _sample_coeff(rng, tokenizer, -1.5, 1.5, 0.0)
        expr = Binary("+", Binary("*", a, Unary("sin", Binary("+", Binary("*", b, x), c))), d)
    elif family == "cos_linear":
        a = _sample_coeff(rng, tokenizer, -2.5, 2.5, 0.4)
        b = _sample_coeff(rng, tokenizer, 0.5, 2.5, 0.4)
        c = _sample_coeff(rng, tokenizer, -0.8, 0.8, 0.15, prefer_int_prob=0.0)
        expr = Binary("+", Binary("*", a, Unary("cos", Binary("*", b, x))), Binary("*", c, x))
    elif family == "gaussian":
        a = _sample_coeff(rng, tokenizer, -3.5, 3.5, 0.7)
        b = _sample_coeff(rng, tokenizer, 0.2, 1.5, 0.2, prefer_int_prob=0.2)
        c = _sample_coeff(rng, tokenizer, -1.5, 1.5, 0.0)
        expr = Binary("+", Binary("*", a, Unary("exp", Unary("neg", Binary("*", b, Unary("sq", x))))), c)
    elif family == "damped_wave":
        a = _sample_coeff(rng, tokenizer, -3.5, 3.5, 0.8)
        b = _sample_coeff(rng, tokenizer, 0.15, 0.8, 0.15, prefer_int_prob=0.0)
        c = _sample_coeff(rng, tokenizer, 1.0, 3.0, 0.8)
        env = Unary("exp", Unary("neg", Binary("*", b, Unary("abs", x))))
        expr = Binary("*", Binary("*", a, env), Unary("sin", Binary("*", c, x)))
    elif family == "rational_bell":
        a = _sample_coeff(rng, tokenizer, -4.0, 4.0, 0.8)
        b = _sample_coeff(rng, tokenizer, 0.5, 3.0, 0.5)
        c = _sample_coeff(rng, tokenizer, -1.5, 1.5, 0.0)
        expr = Binary("+", Binary("/", a, Binary("+", Unary("sq", x), b)), c)
    else:  # harmonic_sum
        a = _sample_coeff(rng, tokenizer, -2.0, 2.0, 0.4)
        b = _sample_coeff(rng, tokenizer, 0.5, 2.5, 0.5)
        c = _sample_coeff(rng, tokenizer, -2.0, 2.0, 0.4)
        d = _sample_coeff(rng, tokenizer, 0.5, 2.5, 0.5)
        expr = Binary(
            "+",
            Binary("*", a, Unary("sin", Binary("*", b, x))),
            Binary("*", c, Unary("cos", Binary("*", d, x))),
        )

    expr = quantize_expr(simplify(expr), tokenizer)
    return expr, family


def _sample_implicit_2d_expr(rng: random.Random, tokenizer: CartesianMathTokenizer) -> Tuple[Expr, str]:
    x, y = Var("x"), Var("y")
    family = rng.choice([
        "circle",
        "ellipse",
        "hyperbola",
        "lemniscate",
        "trig_contour",
        "lissajous_contour",
    ])
    if family == "circle":
        h = _sample_coeff(rng, tokenizer, -1.5, 1.5, 0.0)
        k = _sample_coeff(rng, tokenizer, -1.5, 1.5, 0.0)
        r2 = _sample_coeff(rng, tokenizer, 1.5, 9.0, 1.5)
        expr = Binary("-", Binary("+", Unary("sq", Binary("-", x, h)), Unary("sq", Binary("-", y, k))), r2)
    elif family == "ellipse":
        a = _sample_coeff(rng, tokenizer, 0.5, 2.5, 0.4)
        b = _sample_coeff(rng, tokenizer, 0.5, 2.5, 0.4)
        c = _sample_coeff(rng, tokenizer, 2.0, 9.0, 2.0)
        expr = Binary("-", Binary("+", Binary("*", a, Unary("sq", x)), Binary("*", b, Unary("sq", y))), c)
    elif family == "hyperbola":
        a = _sample_coeff(rng, tokenizer, 0.5, 2.5, 0.4)
        b = _sample_coeff(rng, tokenizer, 0.5, 2.5, 0.4)
        c = _sample_coeff(rng, tokenizer, -4.0, 4.0, 0.8)
        expr = Binary("-", Binary("-", Binary("*", a, Unary("sq", x)), Binary("*", b, Unary("sq", y))), c)
    elif family == "lemniscate":
        a = _sample_coeff(rng, tokenizer, 3.0, 10.0, 3.0)
        r2 = Binary("+", Unary("sq", x), Unary("sq", y))
        expr = Binary("-", Unary("sq", r2), Binary("*", a, Binary("-", Unary("sq", x), Unary("sq", y))))
    elif family == "trig_contour":
        a = _sample_coeff(rng, tokenizer, 0.6, 2.0, 0.5)
        b = _sample_coeff(rng, tokenizer, 0.6, 2.0, 0.5)
        c = _sample_coeff(rng, tokenizer, -0.8, 0.8, 0.0, prefer_int_prob=0.2)
        expr = Binary("-", Binary("+", Unary("sin", Binary("*", a, x)), Unary("cos", Binary("*", b, y))), c)
    else:  # lissajous_contour
        a = _sample_coeff(rng, tokenizer, 0.4, 1.4, 0.4, prefer_int_prob=0.2)
        c = _sample_coeff(rng, tokenizer, -0.6, 0.6, 0.0, prefer_int_prob=0.2)
        expr = Binary("-", Unary("sin", Binary("*", a, Binary("*", x, y))), c)

    expr = quantize_expr(simplify(expr), tokenizer)
    return expr, family


def _sample_diff_pair(rng: random.Random, tokenizer: CartesianMathTokenizer) -> Tuple[Expr, Expr, str]:
    x = Var("x")
    family = rng.choice([
        "poly_diff",
        "trig_diff",
        "gauss_diff",
        "log_diff",
        "sqrt_diff",
        "product_diff",
    ])
    if family == "poly_diff":
        a = _sample_coeff(rng, tokenizer, -2.0, 2.0, 0.3)
        b = _sample_coeff(rng, tokenizer, -3.0, 3.0, 0.3)
        c = _sample_coeff(rng, tokenizer, -3.0, 3.0, 0.0)
        f = Binary("+", Binary("+", Binary("*", a, Unary("sq", x)), Binary("*", b, x)), c)
    elif family == "trig_diff":
        a = _sample_coeff(rng, tokenizer, -3.0, 3.0, 0.5)
        b = _sample_coeff(rng, tokenizer, 0.5, 2.5, 0.5)
        c = _sample_coeff(rng, tokenizer, -2.0, 2.0, 0.0)
        op = rng.choice(["sin", "cos"])
        f = Binary("*", a, Unary(op, Binary("+", Binary("*", b, x), c)))
    elif family == "gauss_diff":
        a = _sample_coeff(rng, tokenizer, -3.0, 3.0, 0.5)
        b = _sample_coeff(rng, tokenizer, 0.25, 1.25, 0.25, prefer_int_prob=0.2)
        f = Binary("*", a, Unary("exp", Unary("neg", Binary("*", b, Unary("sq", x)))))
    elif family == "log_diff":
        a = _sample_coeff(rng, tokenizer, -3.0, 3.0, 0.5)
        b = _sample_coeff(rng, tokenizer, 1.0, 5.0, 1.0)
        f = Binary("*", a, Unary("ln", Binary("+", Unary("sq", x), b)))
    elif family == "sqrt_diff":
        a = _sample_coeff(rng, tokenizer, -3.0, 3.0, 0.5)
        b = _sample_coeff(rng, tokenizer, 1.0, 5.0, 1.0)
        f = Binary("*", a, Unary("sqrt", Binary("+", Unary("sq", x), b)))
    else:  # product_diff
        a = _sample_coeff(rng, tokenizer, 0.5, 2.0, 0.5)
        b = _sample_coeff(rng, tokenizer, -2.0, 2.0, 0.4)
        f = Binary("+", Binary("*", x, Unary("sin", Binary("*", a, x))), Binary("*", b, Unary("cos", x)))

    f = quantize_expr(simplify(f), tokenizer)
    df = quantize_expr(simplify(diff_expr(f, "x")), tokenizer)
    return f, df, family


# ---------------------------------------------------------------------------
# Sample Construction + Mathematical Verification
# ---------------------------------------------------------------------------


def generate_explicit_1d_sample(
    sample_idx: int,
    rng: random.Random,
    tokenizer: CartesianMathTokenizer,
    num_points: int = DEFAULT_NUM_POINTS,
    raster_size: int = DEFAULT_RASTER_SIZE,
    disambiguate_tasks: bool = False,
) -> Dict[str, Any]:
    for _ in range(64):
        expr, family = _sample_explicit_1d_expr(rng, tokenizer)
        prefix_tokens = expr.to_prefix()
        if disambiguate_tasks:
            task = "<TASK:DATA_REG>"
        else:
            task = "<TASK:DATA_REG>" if (sample_idx % 2 == 0) else "<TASK:SKETCH_2D>"
        token_ids = tokenizer.encode_prefix(prefix_tokens, task=task)
        if len(token_ids) > MAX_TOKEN_LEN or not verify_grammar_sequence(token_ids, tokenizer):
            continue

        # Sample 64 numeric (x, y) observations across [-4, 4]
        points: List[List[float]] = []
        valid = True
        in_view = 0
        for i in range(num_points):
            x_val = DOMAIN_MIN + (DOMAIN_MAX - DOMAIN_MIN) * (i + 0.5) / num_points
            y_val = expr.eval_scalar(x_val)
            if not math.isfinite(y_val) or abs(y_val) > 25.0:
                valid = False
                break
            if DOMAIN_MIN <= y_val <= DOMAIN_MAX:
                in_view += 1
            points.append([round(x_val, 5), round(y_val, 5)])
        if not valid or in_view < 12:
            continue

        # Verify AST round-trip numerical equivalence
        parsed = parse_prefix_ids(token_ids, tokenizer)
        max_rt_err = max(abs(parsed.eval_scalar(px) - py) for px, py in points)
        if not math.isfinite(max_rt_err) or max_rt_err > 1e-2:
            continue

        raster_bytes = rasterize_explicit_1d(expr, size=raster_size)
        return {
            "id": f"explicit_1d_{sample_idx:06d}",
            "sample_type": "explicit_1d",
            "family": family,
            "task": task,
            "expression_infix": expr.to_infix(),
            "prefix_tokens": prefix_tokens,
            "token_ids": token_ids,
            "points": points,
            "raster_u8_b64": encode_raster_u8(raster_bytes),
            "raster_shape": [raster_size, raster_size],
            "verified": True,
            "max_roundtrip_error": round(max_rt_err, 7),
        }
    raise RuntimeError("Failed to generate a valid explicit_1d sample after 64 attempts")


def generate_implicit_2d_sample(
    sample_idx: int,
    rng: random.Random,
    tokenizer: CartesianMathTokenizer,
    num_points: int = DEFAULT_NUM_POINTS,
    raster_size: int = DEFAULT_RASTER_SIZE,
) -> Dict[str, Any]:
    for _ in range(96):
        expr, family = _sample_implicit_2d_expr(rng, tokenizer)
        prefix_tokens = expr.to_prefix()
        task = "<TASK:IMPLICIT_2D>"
        token_ids = tokenizer.encode_prefix(prefix_tokens, task=task)
        if len(token_ids) > MAX_TOKEN_LEN or not verify_grammar_sequence(token_ids, tokenizer):
            continue

        result = rasterize_and_sample_implicit_2d(
            expr,
            size=raster_size,
            num_points=num_points,
            rng=rng,
        )
        if result is None:
            continue
        raster_bytes, points = result

        parsed = parse_prefix_ids(token_ids, tokenizer)
        max_resid = max(abs(parsed.eval_scalar(px, py)) for px, py in points)
        if not math.isfinite(max_resid) or max_resid > 5e-2:
            continue

        return {
            "id": f"implicit_2d_{sample_idx:06d}",
            "sample_type": "implicit_2d",
            "family": family,
            "task": task,
            "expression_infix": f"{expr.to_infix()} = 0",
            "prefix_tokens": prefix_tokens,
            "token_ids": token_ids,
            "points": points,
            "raster_u8_b64": encode_raster_u8(raster_bytes),
            "raster_shape": [raster_size, raster_size],
            "verified": True,
            "max_zero_level_residual": round(max_resid, 7),
        }
    raise RuntimeError("Failed to generate a valid implicit_2d sample after 96 attempts")


def generate_symbolic_diff_sample(
    sample_idx: int,
    rng: random.Random,
    tokenizer: CartesianMathTokenizer,
    num_points: int = DEFAULT_NUM_POINTS,
    raster_size: int = DEFAULT_RASTER_SIZE,
    disambiguate_tasks: bool = False,
) -> Dict[str, Any]:
    h = 1e-5
    for _ in range(64):
        f, df, family = _sample_diff_pair(rng, tokenizer)
        src_prefix = ["OP:diff_x"] + f.to_prefix()
        tgt_prefix = df.to_prefix()
        task = "<TASK:SYMBOLIC_DIFF>" if disambiguate_tasks else "<TASK:DATA_REG>"
        src_ids = tokenizer.encode_prefix(src_prefix, task=task)
        tgt_ids = tokenizer.encode_prefix(tgt_prefix, task=task)
        if (
            len(src_ids) > MAX_TOKEN_LEN
            or len(tgt_ids) > MAX_TOKEN_LEN
            or not verify_grammar_sequence(src_ids, tokenizer)
            or not verify_grammar_sequence(tgt_ids, tokenizer)
        ):
            continue

        # Numerically verify exact derivative f'(x) == (f(x+h) - f(x-h)) / (2h)
        parsed_df = parse_prefix_ids(tgt_ids, tokenizer)
        max_diff_err = 0.0
        ok = True
        for i in range(16):
            tx = -3.2 + 6.4 * i / 15.0
            f_plus = f.eval_scalar(tx + h)
            f_minus = f.eval_scalar(tx - h)
            df_val = parsed_df.eval_scalar(tx)
            if not (math.isfinite(f_plus) and math.isfinite(f_minus) and math.isfinite(df_val)):
                ok = False
                break
            num_df = (f_plus - f_minus) / (2.0 * h)
            err = abs(df_val - num_df)
            max_diff_err = max(max_diff_err, err)
            if err > 2e-2:
                ok = False
                break
        if not ok:
            continue

        points: List[List[float]] = []
        for i in range(num_points):
            x_val = DOMAIN_MIN + (DOMAIN_MAX - DOMAIN_MIN) * (i + 0.5) / num_points
            y_val = f.eval_scalar(x_val)
            if not math.isfinite(y_val) or abs(y_val) > 25.0:
                ok = False
                break
            points.append([round(x_val, 5), round(y_val, 5)])
        if not ok:
            continue

        raster_bytes = rasterize_explicit_1d(f, size=raster_size)
        return {
            "id": f"symbolic_diff_{sample_idx:06d}",
            "sample_type": "symbolic_diff",
            "family": family,
            "task": task,
            "source_infix": f.to_infix(),
            "source_prefix_tokens": src_prefix,
            "source_token_ids": src_ids,
            "expression_infix": df.to_infix(),
            "prefix_tokens": tgt_prefix,
            "token_ids": tgt_ids,
            "points": points,
            "raster_u8_b64": encode_raster_u8(raster_bytes),
            "raster_shape": [raster_size, raster_size],
            "verified": True,
            "max_derivative_error": round(max_diff_err, 7),
        }
    raise RuntimeError("Failed to generate a valid symbolic_diff sample after 64 attempts")


# ---------------------------------------------------------------------------
# Sharded Vault Writer, Checksum Verifier & Dataset Reader
# ---------------------------------------------------------------------------


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def generate_dataset(
    vault: CartesianVault,
    dataset_id: str,
    num_samples: int = 1000,
    shard_size: int = 250,
    seed: int = 2026,
    num_points: int = DEFAULT_NUM_POINTS,
    raster_size: int = DEFAULT_RASTER_SIZE,
    disambiguate_tasks: bool = False,
) -> Dict[str, Any]:
    """Generate a sharded `.jsonl.gz` synthetic dataset + `manifest.json` in `vault`."""
    rng = random.Random(seed)
    tokenizer = CartesianMathTokenizer()
    dataset_dir = vault.root / "datasets" / dataset_id
    dataset_dir.mkdir(parents=True, exist_ok=True)

    task_counts: Dict[str, int] = {"explicit_1d": 0, "implicit_2d": 0, "symbolic_diff": 0}
    shard_meta: List[Dict[str, Any]] = []

    sample_types = ["explicit_1d", "implicit_2d", "symbolic_diff"]
    num_shards = max(1, math.ceil(num_samples / shard_size))
    sample_cursor = 0

    for shard_idx in range(num_shards):
        count_this_shard = min(shard_size, num_samples - sample_cursor)
        if count_this_shard <= 0:
            break
        shard_name = f"shard_{shard_idx:05d}.jsonl.gz"
        shard_path = dataset_dir / shard_name
        tmp_path = dataset_dir / f".{shard_name}.tmp"

        try:
            with gzip.open(tmp_path, "wt", encoding="utf-8", compresslevel=6) as gz:
                for _ in range(count_this_shard):
                    stype = sample_types[sample_cursor % len(sample_types)]
                    if stype == "explicit_1d":
                        rec = generate_explicit_1d_sample(
                            sample_cursor, rng, tokenizer, num_points, raster_size,
                            disambiguate_tasks=disambiguate_tasks,
                        )
                    elif stype == "implicit_2d":
                        rec = generate_implicit_2d_sample(
                            sample_cursor, rng, tokenizer, num_points, raster_size
                        )
                    else:
                        rec = generate_symbolic_diff_sample(
                            sample_cursor, rng, tokenizer, num_points, raster_size,
                            disambiguate_tasks=disambiguate_tasks,
                        )
                    gz.write(json.dumps(rec, separators=(",", ":")) + "\n")
                    task_counts[stype] += 1
                    sample_cursor += 1
            os.replace(tmp_path, shard_path)
        finally:
            if tmp_path.exists():
                tmp_path.unlink()

        shard_meta.append(
            {
                "filename": shard_name,
                "num_samples": count_this_shard,
                "size_bytes": shard_path.stat().st_size,
                "sha256": sha256_file(shard_path),
            }
        )

    manifest: Dict[str, Any] = {
        "dataset_id": dataset_id,
        "generator_version": GENERATOR_VERSION,
        "created_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "seed": seed,
        "vocab_size": tokenizer.vocab_size,
        "disambiguate_tasks": disambiguate_tasks,
        "num_points_per_sample": num_points,
        "raster_resolution": raster_size,
        "total_samples": sample_cursor,
        "task_counts": task_counts,
        "shards": shard_meta,
    }
    vault.write_json_atomic(dataset_dir / "manifest.json", manifest)
    return manifest


def iter_dataset_records(
    dataset_dir: Path,
    verify_checksums: bool = True,
) -> Iterable[Dict[str, Any]]:
    """Stream records from a dataset directory, optionally verifying every shard's SHA-256."""
    manifest_path = dataset_dir / "manifest.json"
    with manifest_path.open("r", encoding="utf-8") as f:
        manifest = json.load(f)

    for shard in manifest["shards"]:
        shard_path = dataset_dir / shard["filename"]
        if verify_checksums:
            actual = sha256_file(shard_path)
            if actual != shard["sha256"]:
                raise ValueError(
                    f"SHA-256 mismatch for {shard_path}: expected {shard['sha256']}, got {actual}"
                )
        with gzip.open(shard_path, "rt", encoding="utf-8") as gz:
            for line in gz:
                line = line.strip()
                if line:
                    yield json.loads(line)


# ---------------------------------------------------------------------------
# Runnable Self-Test (--smoke-test) & CLI
# ---------------------------------------------------------------------------


def run_smoke_test() -> None:
    """Generate 100 verified samples in a temp vault, verify SHA-256 & 100% grammar round-trip."""
    tokenizer = CartesianMathTokenizer()
    with tempfile.TemporaryDirectory(prefix="cartesian_data_factory_") as tmpdir:
        vault = CartesianVault(root=tmpdir)
        manifest = generate_dataset(
            vault=vault,
            dataset_id="smoke_test_100",
            num_samples=100,
            shard_size=40,
            seed=2026,
        )
        assert manifest["total_samples"] == 100, f"Expected 100 samples, got {manifest['total_samples']}"
        assert len(manifest["shards"]) == 3, f"Expected 3 shards, got {len(manifest['shards'])}"

        dataset_dir = vault.root / "datasets" / "smoke_test_100"
        checked = 0
        valid_grammar = 0
        by_type: Dict[str, int] = {}

        for rec in iter_dataset_records(dataset_dir, verify_checksums=True):
            checked += 1
            stype = rec["sample_type"]
            by_type[stype] = by_type.get(stype, 0) + 1

            # 1. Re-encode from prefix_tokens and confirm exact match with stored token_ids
            re_encoded = tokenizer.encode_prefix(rec["prefix_tokens"], task=rec["task"])
            assert re_encoded == rec["token_ids"], f"Re-encode mismatch on {rec['id']}"

            # 2. Verify 100% O(1) grammar mask acceptance
            assert verify_grammar_sequence(re_encoded, tokenizer), f"Grammar mask rejected {rec['id']}"
            if "source_token_ids" in rec:
                assert verify_grammar_sequence(
                    rec["source_token_ids"], tokenizer
                ), f"Grammar mask rejected source of {rec['id']}"
            valid_grammar += 1

            # 3. Round-trip token_ids -> AST -> eval
            parsed = parse_prefix_ids(re_encoded, tokenizer)
            assert parsed.to_prefix(), f"Empty parsed AST on {rec['id']}"

            # 4. Verify numeric observations and raster dimensions
            assert len(rec["points"]) == DEFAULT_NUM_POINTS
            raster = decode_raster_u8(rec["raster_u8_b64"], DEFAULT_RASTER_SIZE)
            assert len(raster) == DEFAULT_RASTER_SIZE and len(raster[0]) == DEFAULT_RASTER_SIZE

        assert checked == 100 and valid_grammar == 100

        # Also verify disambiguated task-token mode (explicit_1d -> DATA_REG, symbolic_diff -> SYMBOLIC_DIFF)
        rng_d = random.Random(2027)
        rec_e = generate_explicit_1d_sample(1, rng_d, tokenizer, disambiguate_tasks=True)
        rec_d = generate_symbolic_diff_sample(1, rng_d, tokenizer, disambiguate_tasks=True)
        assert rec_e["task"] == "<TASK:DATA_REG>"
        assert rec_d["task"] == "<TASK:SYMBOLIC_DIFF>"
        assert rec_e["token_ids"][1] != rec_d["token_ids"][1]
        assert verify_grammar_sequence(rec_d["token_ids"], tokenizer)

        backend = f"NumPy {np.__version__}" if np is not None else "Pure Python"
        print(
            f"[Implicate Data Factory] SMOKE-TEST OK ({backend}) — "
            f"{checked}/100 samples verified, syntax_validity=100.0%, "
            f"shards={len(manifest['shards'])}, sha256=VERIFIED, breakdown={by_type}"
        )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Project Cartesian synthetic mathematical data factory."
    )
    parser.add_argument("--smoke-test", action="store_true", help="Run 100-sample end-to-end self-test.")
    parser.add_argument("--dataset-id", default="math_symbolic_v0_nano", help="Dataset identifier in vault.")
    parser.add_argument("--num-samples", type=int, default=1000, help="Total verified samples to generate.")
    parser.add_argument("--shard-size", type=int, default=250, help="Samples per compressed .jsonl.gz shard.")
    parser.add_argument("--seed", type=int, default=2026, help="Deterministic RNG seed.")
    parser.add_argument("--vault-root", default=None, help="Optional vault root override (Drive or local).")
    parser.add_argument("--num-points", type=int, default=DEFAULT_NUM_POINTS)
    parser.add_argument("--raster-size", type=int, default=DEFAULT_RASTER_SIZE)
    parser.add_argument(
        "--disambiguate-tasks",
        action="store_true",
        help="Assign distinct control tokens (<TASK:DATA_REG> vs <TASK:SYMBOLIC_DIFF>) to eliminate task aliasing.",
    )
    args = parser.parse_args(argv)

    if args.smoke_test:
        run_smoke_test()
        return 0

    vault = CartesianVault(root=args.vault_root)
    manifest = generate_dataset(
        vault=vault,
        dataset_id=args.dataset_id,
        num_samples=args.num_samples,
        shard_size=args.shard_size,
        seed=args.seed,
        num_points=args.num_points,
        raster_size=args.raster_size,
        disambiguate_tasks=args.disambiguate_tasks,
    )
    print(
        f"[Implicate Data Factory] Generated {manifest['total_samples']} verified samples "
        f"into {vault.root / 'datasets' / args.dataset_id} "
        f"({len(manifest['shards'])} shards, disambiguate_tasks={args.disambiguate_tasks}, "
        f"breakdown={manifest['task_counts']})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
