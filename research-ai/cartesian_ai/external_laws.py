"""Translation of the answers of external symbolic-regression tools into the project's expressions.

An external tool answers with its own object: a coefficient vector over a term library (PySINDy) or an expression tree
with a weight on every variable (Operon). This module turns both into `data_factory.Expr`, the only form the scoring
accepts. Standard library only; the tools are imported in `external_baselines.py`.

Trees go through a normal form, a sum of products {factors: coefficient}. The rules are identities of real functions:

  products and powers of sums are expanded; equal products are collected
  sin u sin v, sin u cos v, cos u cos v     become sums of sines and cosines (sin^2 u = (1 - cos 2u) / 2)
  sin(u + b), cos(u + b)                    one sine with |b| <= pi/2
  exp(u + b) = e^b exp(u), exp(u) exp(v) = exp(u + v), sqrt(exp(u)) = exp(u/2), ln(exp(u)) = u, |exp(u)| = exp(u)
  sqrt(a u) = sqrt(a) sqrt(u), ln(a u) = ln a + ln u, 1/(a u) = (1/a) (1/u), with the leading coefficient of u made 1
  |a x| = |a| |x|, |x|^2 = x^2

They are needed because the scoring compares structures: (a + b q^2)^2 is the potential q^2 + q^4 written differently, and
2 sin^2(q/2) is 1 - cos q. Two rules are not identities but roundings, both far below the resolution of the data:

  a phase within PHASE_TOLERANCE of a multiple of pi/2 is that multiple (Operon computes in single precision);
  a term whose contribution over the observed points is below NEGLIGIBLE standard deviations of the target is left out.

Constants inside functions are rounded to the four digits of the tokenizer before products are collected; the answer is
encoded with those digits in any case. No structure is changed because it looks like a law of the corpus.

`same_up_to_phase` compares two written functions after both went through the normal form. The corpus writes a cos(b x + c)
or a sin(b x + c), which are the same functions with another c, so a method that did not learn from the corpus cannot know
which one to write. The mark is meant for every method alike.
"""

from __future__ import annotations

import ast
import math
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple

_RESEARCH_AI_ROOT = Path(__file__).resolve().parent.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai.canonical import canonical_form  # noqa: E402
from cartesian_ai.data_factory import Binary, Const, Expr, Unary, Var  # noqa: E402

PHASE_TOLERANCE = 1e-3
NEGLIGIBLE = 1e-4
MAX_TERMS = 64

#: base -> ("var", name) or ("fn", name, argument); the argument is a frozen sum
Base = Tuple[Any, ...]
Factors = Tuple[Tuple[Base, int], ...]
Sum = Dict[Factors, float]
FUNCTIONS = ("sin", "cos", "exp", "ln", "sqrt", "abs", "inv")


class Untranslatable(ValueError):
    """The tool's answer has no counterpart in the project's grammar, or is too long to expand."""


class Node(NamedTuple):
    """One node of a tool's tree. A variable carries a weight, as in Operon."""

    op: str  # variable, constant, add, sub, mul, div, square, sin, cos, exp, log, sqrt, abs
    value: float = 1.0
    args: Tuple["Node", ...] = ()


# ---------------------------------------------------------------------------
# Normal form
# ---------------------------------------------------------------------------


def _round(v: float) -> float:
    return float(f"{v:.4g}")


def _freeze(s: Sum) -> Tuple[Tuple[Factors, float], ...]:
    return tuple(sorted(((f, _round(c)) for f, c in s.items()), key=repr))


def _thaw(frozen: Sequence[Tuple[Factors, float]]) -> Sum:
    return dict(frozen)


def _clean(s: Sum) -> Sum:
    if not all(math.isfinite(c) for c in s.values()):
        raise Untranslatable("a constant is not finite")
    if len(s) > MAX_TERMS:
        raise Untranslatable(f"more than {MAX_TERMS} terms")
    return {f: c for f, c in s.items() if c != 0.0}


def _add(a: Sum, b: Sum, scale: float = 1.0) -> Sum:
    out = dict(a)
    for f, c in b.items():
        out[f] = out.get(f, 0.0) + scale * c
    return _clean(out)


def _scaled(s: Sum, c: float) -> Sum:
    return _clean({f: c * v for f, v in s.items()})


def _constant(s: Sum) -> Optional[float]:
    if not s:
        return 0.0
    return s[()] if set(s) == {()} else None


def _split_constant(s: Sum) -> Tuple[Sum, float]:
    return {f: c for f, c in s.items() if f}, s.get((), 0.0)


def _lead(s: Sum) -> Factors:
    """The term of highest degree; the constant only if there is nothing else."""
    return max(s, key=lambda f: (sum(e for _, e in f) if f else -math.inf, repr(f)))


def _single(name: str, arg: Sum, coefficient: float = 1.0) -> Sum:
    return _clean({((("fn", name, _freeze(arg)), 1),): coefficient})


def _wave(name: str, arg: Sum) -> Sum:
    """sin or cos of a sum: positive leading coefficient, phase taken to |b| <= pi/2 of one sine."""
    u, b = _split_constant(arg)
    if not u:
        return _clean({(): math.sin(b) if name == "sin" else math.cos(b)})
    sign = 1.0
    if u[_lead(u)] < 0.0:
        u, b = _scaled(u, -1.0), -b
        sign = -1.0 if name == "sin" else 1.0
    quarter = round(b / (math.pi / 2))
    rest = b - quarter * math.pi / 2
    if abs(rest) <= PHASE_TOLERANCE:
        # sin(u + k pi/2) and cos(u + k pi/2) are +-sin u or +-cos u.
        k = (quarter + (1 if name == "cos" else 0)) % 4
        return _single("sin" if k % 2 == 0 else "cos", u, sign * (1.0 if k < 2 else -1.0))
    phase = b + (math.pi / 2 if name == "cos" else 0.0)
    turns = round(phase / math.pi)
    phase -= turns * math.pi
    return _single("sin", _add(u, {(): phase}), sign * (-1.0 if turns % 2 else 1.0))


def _is_exp(base: Base) -> bool:
    return base[:2] == ("fn", "exp")


def _function(name: str, arg: Sum) -> Sum:
    if name in ("sin", "cos"):
        return _wave(name, arg)
    c = _constant(arg)
    if c is not None:
        try:
            value = {"exp": math.exp, "ln": math.log, "sqrt": math.sqrt, "abs": abs, "inv": lambda v: 1.0 / v}[name](c)
        except (ValueError, OverflowError, ZeroDivisionError) as exc:
            raise Untranslatable(f"{name}({c:g})") from exc
        return _clean({(): value})
    if name == "exp":
        u, b = _split_constant(arg)
        if abs(b) > 700.0:
            raise Untranslatable(f"exp({b:g})")
        return _single("exp", u, math.exp(b))
    if name == "abs":
        if len(arg) > 1:
            return _single("abs", arg)
        (factors, c), = arg.items()
        return _scaled(_power_product([(("fn", "abs", (((((base, 1),), 1.0)),)), e) if e % 2 and not _is_exp(base) else (base, e) for base, e in factors]), abs(c))
    lead = abs(arg[_lead(arg)])
    unit = _scaled(arg, 1.0 / lead)
    if name == "inv":
        if len(arg) == 1:
            (factors, c), = arg.items()
            return _scaled(_power_product([(base, -e) for base, e in factors]), 1.0 / c)
        return _single("inv", unit, 1.0 / lead)
    if len(unit) == 1 and unit[_lead(unit)] > 0.0 and name in ("sqrt", "ln") and any(_is_exp(base) for base, _ in _lead(unit)):
        # A product holds at most one exponential: sqrt(e^u r) = e^(u/2) sqrt(r) and ln(e^u r) = u + ln r.
        (base, e), = [f for f in _lead(unit) if _is_exp(f[0])]
        u, rest = _scaled(_thaw(base[2]), float(e)), {tuple(f for f in _lead(unit) if f[0] != base): lead}
        if name == "ln":
            return _add(u, _function("ln", rest))
        return _multiply(_function("exp", _scaled(u, 0.5)), _function("sqrt", rest))
    if name == "sqrt":
        if len(unit) == 1 and all(e % 2 == 0 for _, e in _lead(unit)) and unit[_lead(unit)] > 0.0:
            return _scaled(_function("abs", {tuple((b, e // 2) for b, e in _lead(unit)): 1.0}), math.sqrt(lead))
        return _single("sqrt", unit, math.sqrt(lead))
    if name == "ln":
        return _add(_single("ln", unit), {(): math.log(lead)})
    raise Untranslatable(f"no rule for {name}")


def _power_product(factors: Sequence[Tuple[Base, int]]) -> Sum:
    """Product of base^exponent with the rules for exponentials, square roots, absolute values and waves."""
    powers: Dict[Base, int] = {}
    for base, e in factors:
        powers[base] = powers.get(base, 0) + e
    exponent: Sum = {}
    waves: List[Base] = []
    extra: List[Sum] = []
    plain: Dict[Base, int] = {}
    for base, e in powers.items():
        name = base[1] if base[0] == "fn" else ""
        if e == 0:
            continue
        if name == "exp":
            exponent = _add(exponent, _scaled(_thaw(base[2]), float(e)))
        elif name in ("sin", "cos") and e > 0:
            waves += [base] * e
        elif name in ("abs", "sqrt") and abs(e) >= 2:
            inner = _thaw(base[2])
            whole, odd = divmod(abs(e), 2)
            for _ in range(whole):
                square = _multiply(inner, inner) if name == "abs" else inner
                extra.append(square if e > 0 else _function("inv", square))
            if odd:
                plain[base] = 1 if e > 0 else -1
        else:
            plain[base] = e
    if exponent:
        (key, coefficient), = _function("exp", exponent).items()
        plain[key[0][0]] = 1
        extra.append({(): coefficient})
    out: Sum = {tuple(sorted(plain.items(), key=repr)): 1.0}
    if waves:
        linear: Sum = {((waves[0], 1),): 1.0}
        for base in waves[1:]:
            linear = _wave_product(linear, base)
        # The other factors hold no wave, so this distributes without new products of waves.
        combined: Sum = {}
        for f, c in linear.items():
            for g, d in out.items():
                key = tuple(sorted(f + g, key=repr))
                combined[key] = combined.get(key, 0.0) + c * d
        out = _clean(combined)
    for s in extra:
        out = _multiply(out, s)
    return out


def _wave_product(s: Sum, base: Base) -> Sum:
    """A sum of waves and constants times one more wave, as a sum of waves."""
    out: Sum = {}
    v = _thaw(base[2])
    for f, c in s.items():
        if not f:
            out = _add(out, {((base, 1),): c})
            continue
        (first, _), = f
        u = _thaw(first[2])
        plus, minus = _add(u, v), _add(u, v, -1.0)
        pair = (first[1], base[1])
        if pair == ("sin", "sin"):
            part = _add(_wave("cos", minus), _wave("cos", plus), -1.0)
        elif pair == ("cos", "cos"):
            part = _add(_wave("cos", minus), _wave("cos", plus))
        elif pair == ("sin", "cos"):
            part = _add(_wave("sin", plus), _wave("sin", minus))
        else:
            part = _add(_wave("sin", plus), _wave("sin", minus), -1.0)
        out = _add(out, part, 0.5 * c)
    return out


def _multiply(a: Sum, b: Sum) -> Sum:
    out: Sum = {}
    if len(a) * len(b) > MAX_TERMS ** 2:
        raise Untranslatable("too many products")
    for f, c in a.items():
        for g, d in b.items():
            out = _add(out, _power_product(f + g), c * d) if f and g else _add(out, {f or g: c * d})
    return _clean(out)


def normal_form(node: Node, name: str) -> Sum:
    """The tree as a sum of products of the variable `name` and functions of such sums."""
    if node.op == "variable":
        return _clean({((("var", name), 1),): float(node.value)})
    if node.op == "constant":
        return _clean({(): float(node.value)})
    args = [normal_form(a, name) for a in node.args]
    if node.op == "add":
        out = args[0]
        for a in args[1:]:
            out = _add(out, a)
        return out
    if node.op == "sub":
        if len(args) == 1:
            return _scaled(args[0], -1.0)
        out = args[0]
        for a in args[1:]:
            out = _add(out, a, -1.0)
        return out
    if node.op == "mul":
        out = args[0]
        for a in args[1:]:
            out = _multiply(out, a)
        return out
    if node.op == "div":
        if len(args) == 1:
            return _function("inv", args[0])
        out = args[0]
        for a in args[1:]:
            out = _multiply(out, _function("inv", a))
        return out
    if node.op == "square":
        return _multiply(args[0], args[0])
    if node.op in ("sin", "cos", "exp", "log", "sqrt", "abs"):
        return _function("ln" if node.op == "log" else node.op, args[0])
    raise Untranslatable(f"no rule for {node.op}")


# ---------------------------------------------------------------------------
# From the normal form to expressions
# ---------------------------------------------------------------------------


def _power(e: Expr, n: int) -> Expr:
    return e if n == 1 else Unary("sq", e) if n == 2 else Binary("^", e, Const(float(n)))


def factors_expr(factors: Factors) -> Expr:
    """Product of the factors, written as numerator / denominator."""
    top: Optional[Expr] = None
    bottom: Optional[Expr] = None
    for base, e in factors:
        if base[0] == "var":
            inner: Expr = Var(base[1])
        elif base[1] == "inv":
            inner, e = sum_expr(_thaw(base[2])), -e
        else:
            inner = Unary(base[1], sum_expr(_thaw(base[2])))
        part = _power(inner, abs(e))
        if e > 0:
            top = part if top is None else Binary("*", top, part)
        else:
            bottom = part if bottom is None else Binary("*", bottom, part)
    if bottom is None:
        assert top is not None
        return top
    return Binary("/", top if top is not None else Const(1.0), bottom)


def sum_expr(s: Sum) -> Expr:
    """The sum as an expression, constant last."""
    out: Optional[Expr] = None
    for f in sorted(s, key=lambda f: (not f, repr(f))):
        term: Expr = Const(s[f]) if not f else factors_expr(f) if s[f] == 1.0 else Binary("*", Const(s[f]), factors_expr(f))
        out = term if out is None else Binary("+", out, term)
    return out if out is not None else Const(0.0)


def without_negligible(s: Sum, values: Callable[[Expr], Sequence[float]], spread: float) -> Sum:
    """Leave out terms whose variation over the observed points is below NEGLIGIBLE times `spread`.

    The additive constant counts with its size: Operon adds an offset to every model, also where it is zero up to rounding.
    """
    out: Sum = {}
    for f, c in s.items():
        if not f and abs(c) < NEGLIGIBLE * spread:
            continue
        if f:
            v = values(factors_expr(f))
            mean = sum(v) / len(v)
            size = abs(c) * math.sqrt(sum((x - mean) ** 2 for x in v) / len(v))
            if size < NEGLIGIBLE * spread:
                continue
        out[f] = c
    return out


def count_constants(s: Sum) -> int:
    """Constants a fit has to determine: coefficients and constants in functions, without the additive constant.

    A constant in a function that is 1 to four digits is not counted, so cos(q) has one constant less than cos(1.2 q).
    """

    def inside(factors: Factors) -> int:
        total = 0
        for base, _ in factors:
            if base[0] == "fn":
                for f, c in base[2]:
                    # The leading coefficient of these functions was moved outside, so it is 1 by construction.
                    unit = base[1] in ("sqrt", "ln", "inv", "abs") and f == _lead(_thaw(base[2]))
                    total += (0 if unit or c == 1.0 else 1) + inside(f)
        return total

    return sum(1 + inside(f) for f in s if f)


# ---------------------------------------------------------------------------
# Two notations of one function
# ---------------------------------------------------------------------------


def infix_node(text: str, name: str = "x") -> Node:
    """The text of `Expr.to_infix`, as stored in the rows of a run, as a tree."""
    binary = {ast.Add: "add", ast.Sub: "sub", ast.Mult: "mul", ast.Div: "div"}

    def build(e: ast.expr) -> Node:
        if isinstance(e, ast.Constant) and isinstance(e.value, (int, float)):
            return Node("constant", float(e.value))
        if isinstance(e, ast.Name) and e.id == name:
            return Node("variable")
        if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.USub):
            return Node("sub", 1.0, (build(e.operand),))
        if isinstance(e, ast.BinOp) and type(e.op) in binary:
            return Node(binary[type(e.op)], 1.0, (build(e.left), build(e.right)))
        if isinstance(e, ast.BinOp) and isinstance(e.op, ast.Pow):
            power = build(e.right)
            if power.op == "constant" and power.value in range(1, 9):
                return Node("mul", 1.0, (build(e.left),) * int(power.value))
        if isinstance(e, ast.Call) and isinstance(e.func, ast.Name) and len(e.args) == 1:
            return Node({"ln": "log"}.get(e.func.id, e.func.id), 1.0, (build(e.args[0]),))
        raise Untranslatable(f"no rule for {ast.dump(e)}")

    try:
        return build(ast.parse(text.replace("^", "**"), mode="eval").body)
    except (SyntaxError, RecursionError) as exc:
        raise Untranslatable(text) from exc


def same_up_to_phase(a: str, b: str, name: str = "x") -> bool:
    """Whether two functions have the same structure once sines and cosines with a phase are written alike."""
    try:
        forms = [canonical_form(sum_expr(normal_form(infix_node(t, name), name))).skeleton for t in (a, b)]
    except (Untranslatable, ValueError, OverflowError, ZeroDivisionError, RecursionError):
        return False
    return forms[0] == forms[1]
