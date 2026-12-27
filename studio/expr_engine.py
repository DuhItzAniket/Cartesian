"""Expression evaluation, exact differentiation and interval enclosure for the Studio server.

This module is the Python fallback used by ``studio/server.py`` when the Rust engine does not
offer the ``cartesian-cli eval`` interface.  It uses only the standard library.

Interval enclosures
-------------------
``enclose`` evaluates an expression in interval arithmetic with outward rounding:

* ``+ - * /`` and ``sqrt`` are correctly rounded by IEEE-754, so moving each endpoint one
  representable number outward (``math.nextafter``) gives a rigorous bound.
* ``exp``, ``ln``, ``sin`` and ``cos`` come from the platform libm, which is not guaranteed to be
  correctly rounded.  Each endpoint is moved ``LIBM_ULPS`` representable numbers outward.  The
  enclosure is therefore rigorous under the stated assumption that the libm error is at most
  ``LIBM_ULPS`` units in the last place (glibc documents errors of about 1 ulp for these
  functions).
* Extrema of ``sin`` and ``cos`` are located with an enclosure of pi, not with ``math.pi``.

Numeric literals denote the nearest double.  ``pi`` and ``e`` denote the real constants and are
enclosed by adjacent doubles.  The result is not checked by the Lean kernel.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, List, Optional, Sequence, Tuple

LIBM_ULPS = 4
MAX_NODES = 200
MAX_DEPTH = 64
MAX_SOURCE_CHARS = 2000

UNARY = ("neg", "sin", "cos", "exp", "ln", "sqrt", "abs", "sq")
BINARY = ("+", "-", "*", "/", "^", "min", "max")
CONSTANTS = ("pi", "e")

#: ``("num", v)``, ``("var", name)``, ``(unary, a)`` or ``(binary, a, b)``.
Node = Tuple[Any, ...]


class ExpressionError(ValueError):
    """The request does not describe an expression this module can process."""


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def _check_size(node: Node) -> Node:
    stack = [(node, 1)]
    count = 0
    while stack:
        cur, depth = stack.pop()
        count += 1
        if count > MAX_NODES:
            raise ExpressionError(f"expression has more than {MAX_NODES} nodes")
        if depth > MAX_DEPTH:
            raise ExpressionError(f"expression is nested deeper than {MAX_DEPTH} levels")
        if cur[0] not in ("num", "var"):
            stack.extend((child, depth + 1) for child in cur[1:])
    return node


def _finite_number(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise ExpressionError(f"invalid number {text!r}") from None
    if not math.isfinite(value):
        raise ExpressionError(f"number out of range: {text!r}")
    return value


def parse_prefix(tokens: Sequence[Any]) -> Node:
    """Parse Implicate prefix tokens (``OP:``, ``VAR:``, ``INT:``, ``NUM:``, ``F:/MH:/ML:/E:``).

    ``NUM:<decimal>`` keeps full double precision; only the four-token scientific form is
    quantised, because that is the value those tokens denote.
    """
    if not isinstance(tokens, (list, tuple)) or not tokens:
        raise ExpressionError("prefix_tokens must be a non-empty list of strings")
    if len(tokens) > 4 * MAX_NODES:
        raise ExpressionError(f"more than {4 * MAX_NODES} prefix tokens")
    if not all(isinstance(t, str) for t in tokens):
        raise ExpressionError("prefix_tokens must contain only strings")

    pos = 0

    def micro(kind: str, text: str) -> int:
        head, _, body = text.partition(":")
        if head != kind or not re.fullmatch(r"[+-]?[0-9]" if kind == "E" else r"[0-9]{2}", body):
            raise ExpressionError(f"expected {kind}: token, found {text!r}")
        return int(body)

    def parse(depth: int) -> Node:
        nonlocal pos
        if depth > MAX_DEPTH:
            raise ExpressionError(f"expression is nested deeper than {MAX_DEPTH} levels")
        if pos >= len(tokens):
            raise ExpressionError("prefix token stream ends before the expression is complete")
        tok = tokens[pos]
        pos += 1
        kind, _, body = tok.partition(":")
        if kind == "VAR":
            if body not in ("x",) + CONSTANTS:
                raise ExpressionError(f"variable {body!r} is not bound; only x, pi and e are available")
            return ("var", body)
        if kind == "INT":
            if not re.fullmatch(r"[+-]?\d+", body):
                raise ExpressionError(f"invalid integer token {tok!r}")
            return ("num", _finite_number(body))
        if kind == "NUM":
            return ("num", _finite_number(body))
        if tok in ("F:+", "F:-"):
            if pos + 3 > len(tokens):
                raise ExpressionError("truncated scientific constant")
            mh, ml, ex = micro("MH", tokens[pos]), micro("ML", tokens[pos + 1]), micro("E", tokens[pos + 2])
            pos += 3
            # Parse as a decimal string so the constant is the correctly rounded double.
            return ("num", _finite_number(f"{tok[2]}{mh * 100 + ml}e{ex - 3}"))
        if kind == "OP":
            if body in UNARY:
                return (body, parse(depth + 1))
            if body in BINARY:
                left = parse(depth + 1)
                return (body, left, parse(depth + 1))
            raise ExpressionError(f"operator {body!r} is not supported by this endpoint")
        raise ExpressionError(f"unrecognised prefix token {tok!r}")

    node = parse(1)
    if pos != len(tokens):
        raise ExpressionError(f"{len(tokens) - pos} unused prefix token(s) after the expression")
    return _check_size(node)


_TOKEN_RE = re.compile(r"\s*(?:(\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?)|([A-Za-z_]\w*)|(\S))")


def parse_infix(source: str) -> Node:
    """Parse infix text.  Precedence follows Abscissa: ``^`` binds tighter than unary minus."""
    if not isinstance(source, str) or not source.strip():
        raise ExpressionError("expression must be a non-empty string")
    if len(source) > MAX_SOURCE_CHARS:
        raise ExpressionError(f"expression is longer than {MAX_SOURCE_CHARS} characters")
    toks: List[Tuple[str, str]] = []
    i = 0
    text = source.rstrip()
    while i < len(text):
        m = _TOKEN_RE.match(text, i)
        assert m is not None  # the last alternative matches any non-space character
        num, ident, sym = m.groups()
        if num is not None:
            toks.append(("num", num))
        elif ident is not None:
            toks.append(("id", ident))
        elif sym in "+-*/^(),":
            toks.append(("sym", sym))
        else:
            raise ExpressionError(f"unexpected character {sym!r}")
        i = m.end()
    toks.append(("end", ""))
    pos = 0

    def peek() -> Tuple[str, str]:
        return toks[pos]

    def expect(sym: str) -> None:
        nonlocal pos
        if toks[pos] != ("sym", sym):
            raise ExpressionError(f"expected {sym!r}, found {toks[pos][1] or 'end of input'!r}")
        pos += 1

    levels = {"+": (10, 11), "-": (10, 11), "*": (20, 21), "/": (20, 21), "^": (31, 30)}

    def expr(min_bp: int, depth: int) -> Node:
        nonlocal pos
        if depth > 4 * MAX_DEPTH:
            raise ExpressionError(f"expression is nested deeper than {MAX_DEPTH} levels")
        lhs = prefix(depth)
        while peek()[0] == "sym" and peek()[1] in levels:
            op = peek()[1]
            left_bp, right_bp = levels[op]
            if left_bp < min_bp:
                break
            pos += 1
            lhs = (op, lhs, expr(right_bp, depth + 1))
        return lhs

    def prefix(depth: int) -> Node:
        nonlocal pos
        kind, val = toks[pos]
        pos += 1
        if kind == "num":
            return ("num", _finite_number(val))
        if (kind, val) == ("sym", "+"):
            return expr(25, depth + 1)
        if (kind, val) == ("sym", "-"):
            inner = expr(25, depth + 1)
            return ("num", -inner[1]) if inner[0] == "num" else ("neg", inner)
        if (kind, val) == ("sym", "("):
            inner = expr(0, depth + 1)
            expect(")")
            return inner
        if kind == "id":
            if peek() != ("sym", "("):
                name = {"PI": "pi"}.get(val, val)
                if name not in ("x",) + CONSTANTS:
                    raise ExpressionError(f"variable {val!r} is not bound; only x, pi and e are available")
                return ("var", name)
            pos += 1
            args = [expr(0, depth + 1)]
            while peek() == ("sym", ","):
                pos += 1
                args.append(expr(0, depth + 1))
            expect(")")
            name = {"log": "ln"}.get(val, val)
            if name in UNARY and len(args) == 1:
                return (name, args[0])
            if name in ("min", "max") and len(args) == 2:
                return (name, args[0], args[1])
            raise ExpressionError(f"unknown function {val}/{len(args)}")
        raise ExpressionError(f"unexpected {val or 'end of input'!r}")

    node = expr(0, 1)
    if peek()[0] != "end":
        raise ExpressionError(f"unexpected {peek()[1]!r} after the expression")
    return _check_size(node)


# ---------------------------------------------------------------------------
# Printing
# ---------------------------------------------------------------------------


def _num_text(value: float) -> str:
    if value.is_integer() and abs(value) < 1e15:
        text = str(int(value))
    else:
        text = repr(value)
    return f"({text})" if text.startswith("-") else text


def to_infix(node: Node, *, engine: bool = False) -> str:
    """Fully parenthesised infix text that parses back to the same expression.

    With ``engine=True`` the constant ``e`` is written ``exp(1)``, because the Abscissa parser
    reads a bare ``e`` as a variable.
    """
    kind = node[0]
    if kind == "num":
        return _num_text(node[1])
    if kind == "var":
        return "exp(1)" if engine and node[1] == "e" else node[1]
    args = [to_infix(a, engine=engine) for a in node[1:]]
    if kind == "neg":
        return f"(-{args[0]})"
    if kind == "sq":
        return f"(({args[0]})^2)"
    if len(args) == 1:
        return f"{kind}({args[0]})"
    if kind in ("min", "max"):
        return f"{kind}({args[0]}, {args[1]})"
    return f"({args[0]} {kind} {args[1]})"


def to_prefix(node: Node) -> List[str]:
    kind = node[0]
    if kind == "num":
        v = node[1]
        return [f"INT:{int(v)}"] if v.is_integer() and -16 <= v <= 16 else [f"NUM:{v!r}"]
    if kind == "var":
        return [f"VAR:{node[1]}"]
    out = [f"OP:{kind}"]
    for child in node[1:]:
        out.extend(to_prefix(child))
    return out


# ---------------------------------------------------------------------------
# Point evaluation and differentiation
# ---------------------------------------------------------------------------


def evaluate(node: Node, x: float) -> Optional[float]:
    """Evaluate in double precision; ``None`` where the result is undefined or not finite."""
    kind = node[0]
    if kind == "num":
        return node[1]
    if kind == "var":
        return {"x": x, "pi": math.pi, "e": math.e}[node[1]]
    a = evaluate(node[1], x)
    if a is None:
        return None
    b = None
    if len(node) == 3:
        b = evaluate(node[2], x)
        if b is None:
            return None
    try:
        if kind == "neg":
            r = -a
        elif kind == "sin":
            r = math.sin(a)
        elif kind == "cos":
            r = math.cos(a)
        elif kind == "exp":
            r = math.exp(a)
        elif kind == "ln":
            r = math.log(a)
        elif kind == "sqrt":
            r = math.sqrt(a)
        elif kind == "abs":
            r = abs(a)
        elif kind == "sq":
            r = a * a
        elif kind == "+":
            r = a + b
        elif kind == "-":
            r = a - b
        elif kind == "*":
            r = a * b
        elif kind == "/":
            r = a / b
        elif kind == "^":
            r = math.pow(a, b)
        elif kind == "min":
            r = min(a, b)
        elif kind == "max":
            r = max(a, b)
        else:
            raise ExpressionError(f"unsupported operator {kind!r}")
    except (ValueError, OverflowError, ZeroDivisionError):
        return None
    return r if math.isfinite(r) else None


_ZERO: Node = ("num", 0.0)
_ONE: Node = ("num", 1.0)


def _add(a: Node, b: Node) -> Node:
    return b if a == _ZERO else a if b == _ZERO else ("+", a, b)


def _sub(a: Node, b: Node) -> Node:
    return a if b == _ZERO else _neg(b) if a == _ZERO else ("-", a, b)


def _neg(a: Node) -> Node:
    if a[0] == "num":
        return ("num", -a[1] + 0.0)
    return ("neg", a)


def _mul(a: Node, b: Node) -> Node:
    if a == _ZERO or b == _ZERO:
        return _ZERO
    return b if a == _ONE else a if b == _ONE else ("*", a, b)


def _div(a: Node, b: Node) -> Node:
    return _ZERO if a == _ZERO else a if b == _ONE else ("/", a, b)


def differentiate(node: Node) -> Node:
    """Exact symbolic derivative with respect to ``x``.

    ``abs``, ``min`` and ``max`` use the quotient ``u/|u|``, which is undefined exactly at the
    kinks, so evaluating the derivative there gives no value rather than a wrong one.  The
    derivative is meaningful only where the original expression is defined.
    """
    kind = node[0]
    if kind == "num":
        return _ZERO
    if kind == "var":
        return _ONE if node[1] == "x" else _ZERO
    u = node[1]
    du = differentiate(u)
    if kind == "neg":
        return _neg(du)
    if kind == "sin":
        return _mul(("cos", u), du)
    if kind == "cos":
        return _mul(_neg(("sin", u)), du)
    if kind == "exp":
        return _mul(node, du)
    if kind == "ln":
        return _div(du, u)
    if kind == "sqrt":
        return _div(du, _mul(("num", 2.0), node))
    if kind == "abs":
        return _mul(("/", u, node), du)
    if kind == "sq":
        return _mul(_mul(("num", 2.0), u), du)
    v = node[2]
    dv = differentiate(v)
    if kind == "+":
        return _add(du, dv)
    if kind == "-":
        return _sub(du, dv)
    if kind == "*":
        return _add(_mul(du, v), _mul(u, dv))
    if kind == "/":
        if dv == _ZERO:
            return _div(du, v)
        return ("/", _sub(_mul(du, v), _mul(u, dv)), ("sq", v))
    if kind == "^":
        if v[0] == "num":
            n = v[1]
            if n == 0.0:
                return _ZERO
            reduced = u if n == 2.0 else _ONE if n == 1.0 else ("^", u, ("num", n - 1.0))
            return _mul(_mul(v, reduced), du)
        return _mul(node, _add(_mul(dv, ("ln", u)), _div(_mul(v, du), u)))
    if kind in ("min", "max"):
        if du == dv:
            return du
        # sign = +-1 exactly, so the two weights are exactly 0 and 1 and the unselected branch leaves no
        # rounding error.  du and dv occur once each: writing them twice would double the derivative at
        # every nesting level.
        diff: Node = ("-", u, v)
        sign: Node = ("/", diff, ("abs", diff))
        first, second = ("+", "-") if kind == "max" else ("-", "+")

        def weight(op: str) -> Node:
            return ("/", (op, _ONE, sign), ("num", 2.0))

        return _add(_mul(weight(first), du), _mul(weight(second), dv))
    raise ExpressionError(f"the derivative of {kind!r} is not implemented")


# ---------------------------------------------------------------------------
# Interval enclosure
# ---------------------------------------------------------------------------

_INF = math.inf
_PI_LO, _PI_HI = math.pi, math.nextafter(math.pi, _INF)  # math.pi < pi


@dataclass(frozen=True)
class Enclosure:
    """``[lo, hi]`` contains every defined value; ``total`` is False if some points may be undefined."""

    lo: float
    hi: float
    total: bool = True


def _dn(v: float, ulps: int = 1) -> float:
    for _ in range(ulps):
        v = math.nextafter(v, -_INF)
    return v


def _up(v: float, ulps: int = 1) -> float:
    for _ in range(ulps):
        v = math.nextafter(v, _INF)
    return v


def _p(a: float, b: float) -> Tuple[float, float]:
    """Enclosure of the product of two (possibly infinite) endpoints."""
    if a == 0.0 or b == 0.0:
        return 0.0, 0.0
    v = a * b
    return _dn(v), _up(v)


def _i_mul(a: Enclosure, b: Enclosure) -> Enclosure:
    ps = [_p(s, t) for s in (a.lo, a.hi) for t in (b.lo, b.hi)]
    return Enclosure(min(p[0] for p in ps), max(p[1] for p in ps), a.total and b.total)


def _i_div(a: Enclosure, b: Enclosure) -> Optional[Enclosure]:
    if b.lo == 0.0 == b.hi:
        return None
    if b.lo < 0.0 < b.hi:
        return Enclosure(-_INF, _INF, False)
    total = a.total and b.total and not (b.lo <= 0.0 <= b.hi)

    def recip(v: float, up: bool) -> float:
        if v == 0.0:  # one-sided limit at an endpoint of the denominator
            return _INF if b.hi > 0.0 else -_INF
        return (_up if up else _dn)(1.0 / v)

    return _i_mul(a, Enclosure(recip(b.hi, False), recip(b.lo, True), total))


def _i_exp(a: Enclosure) -> Enclosure:
    def f(v: float) -> float:
        try:
            return math.exp(v)
        except OverflowError:
            return _INF

    return Enclosure(max(0.0, _dn(f(a.lo), LIBM_ULPS)), _up(f(a.hi), LIBM_ULPS), a.total)


def _i_ln(a: Enclosure) -> Optional[Enclosure]:
    if a.hi <= 0.0:
        return None
    hi = _INF if a.hi == _INF else _up(math.log(a.hi), LIBM_ULPS)
    if a.lo <= 0.0:
        return Enclosure(-_INF, hi, False)
    return Enclosure(_dn(math.log(a.lo), LIBM_ULPS), hi, a.total)


def _hits_extremum(a: Enclosure, quarter: int) -> bool:
    """Whether ``[a.lo, a.hi]`` may contain ``(quarter + 4k) * pi/2`` for some integer k."""
    k = math.floor((a.lo / (0.5 * math.pi) - quarter) / 4.0) - 1
    while True:
        m = 0.5 * (quarter + 4 * k)  # exact: |m| < 2**30
        ends = sorted((m * _PI_LO, m * _PI_HI))
        lo, hi = _dn(ends[0]), _up(ends[1])
        if lo > a.hi:
            return False
        if hi >= a.lo:
            return True
        k += 1


def _i_trig(a: Enclosure, fn: Any, max_quarter: int) -> Enclosure:
    if not (abs(a.lo) < 1e8 and abs(a.hi) < 1e8) or a.hi - a.lo >= 6.3:
        return Enclosure(-1.0, 1.0, a.total)
    ends = (fn(a.lo), fn(a.hi))
    lo, hi = max(-1.0, _dn(min(ends), LIBM_ULPS)), min(1.0, _up(max(ends), LIBM_ULPS))
    if _hits_extremum(a, max_quarter):
        hi = 1.0
    if _hits_extremum(a, max_quarter + 2):
        lo = -1.0
    return Enclosure(lo, hi, a.total)


def _i_abs(a: Enclosure) -> Enclosure:
    if a.lo >= 0.0:
        return a
    if a.hi <= 0.0:
        return Enclosure(-a.hi, -a.lo, a.total)
    return Enclosure(0.0, max(-a.lo, a.hi), a.total)


def _i_powi(a: Enclosure, n: int) -> Optional[Enclosure]:
    """Integer power by monotone endpoint evaluation with directed rounding."""
    if n == 0:
        return Enclosure(1.0, 1.0, a.total)
    if n < 0:
        den = _i_powi(a, -n)
        return None if den is None else _i_div(Enclosure(1.0, 1.0), den)

    def mag(v: float) -> Enclosure:  # enclosure of v**n for v >= 0
        acc, base, k = Enclosure(1.0, 1.0), Enclosure(v, v), n
        while k:
            if k & 1:
                acc = base if acc == Enclosure(1.0, 1.0) else _i_mul(acc, base)
            k >>= 1
            if k:
                base = _i_mul(base, base)
        return acc

    def signed(v: float) -> Enclosure:
        r = mag(abs(v))
        return Enclosure(-r.hi, -r.lo) if v < 0.0 else r

    if n % 2 == 0:
        m = _i_abs(a)
        return Enclosure(max(0.0, mag(m.lo).lo), mag(m.hi).hi, a.total)
    return Enclosure(signed(a.lo).lo, signed(a.hi).hi, a.total)


def _i_pow(a: Enclosure, b: Enclosure) -> Optional[Enclosure]:
    if b.lo == b.hi and b.lo.is_integer() and abs(b.lo) <= 1024:
        r = _i_powi(a, int(b.lo))
        return None if r is None else Enclosure(r.lo, r.hi, r.total and b.total)
    log = _i_ln(_i_abs(a))
    if log is None:  # base is exactly zero
        return Enclosure(0.0, 1.0, False)
    r = _i_exp(_i_mul(b, log))
    if a.lo < 0.0:  # negative bases are defined only at integer exponents
        return Enclosure(-r.hi, r.hi, False)
    return Enclosure(r.lo, r.hi, a.total and b.total and a.lo > 0.0)


def _enclose(node: Node, x: Enclosure) -> Optional[Enclosure]:
    kind = node[0]
    if kind == "num":
        return Enclosure(node[1], node[1])
    if kind == "var":
        if node[1] == "x":
            return x
        if node[1] == "pi":
            return Enclosure(_PI_LO, _PI_HI)
        return Enclosure(math.e, _up(math.e))  # math.e < e
    a = _enclose(node[1], x)
    if a is None:
        return None
    if kind == "neg":
        return Enclosure(-a.hi, -a.lo, a.total)
    if kind == "sin":
        return _i_trig(a, math.sin, 1)
    if kind == "cos":
        return _i_trig(a, math.cos, 0)
    if kind == "exp":
        return _i_exp(a)
    if kind == "ln":
        return _i_ln(a)
    if kind == "sqrt":
        if a.hi < 0.0:
            return None
        lo = 0.0 if a.lo <= 0.0 else _dn(math.sqrt(a.lo))
        hi = 0.0 if a.hi == 0.0 else _up(math.sqrt(a.hi))
        return Enclosure(lo, hi, a.total and a.lo >= 0.0)
    if kind == "abs":
        return _i_abs(a)
    if kind == "sq":
        return _i_powi(a, 2)
    b = _enclose(node[2], x)
    if b is None:
        return None
    total = a.total and b.total
    if kind == "+":
        return Enclosure(_dn(a.lo + b.lo), _up(a.hi + b.hi), total)
    if kind == "-":
        return Enclosure(_dn(a.lo - b.hi), _up(a.hi - b.lo), total)
    if kind == "*":
        return _i_mul(a, b)
    if kind == "/":
        return _i_div(a, b)
    if kind == "^":
        return _i_pow(a, b)
    if kind == "min":
        return Enclosure(min(a.lo, b.lo), min(a.hi, b.hi), total)
    if kind == "max":
        return Enclosure(max(a.lo, b.lo), max(a.hi, b.hi), total)
    raise ExpressionError(f"unsupported operator {kind!r}")


def enclose(node: Node, lo: float, hi: float) -> Optional[Enclosure]:
    """Enclose the range of ``node`` over ``x in [lo, hi]``; ``None`` if it is defined nowhere."""
    if not (math.isfinite(lo) and math.isfinite(hi)) or lo > hi:
        raise ExpressionError("interval must be two finite numbers [lo, hi] with lo <= hi")
    return _enclose(node, Enclosure(lo, hi))
