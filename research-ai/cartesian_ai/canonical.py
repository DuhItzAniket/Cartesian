"""Normal form of symbolic targets: equivalence keys, skeletons and aligned constants.

Two token sequences can denote the same law (`a + b` and `b + a`, `x - (-2)` and `x + 2`,
`8*(x^2 - y^2)` and `8*x^2 - 8*y^2`). Splitting a corpus on raw token ids therefore leaks
targets between splits. `canonical_form` rewrites an `Expr` into a sum of monomials

    coefficient * base_1^k_1 * base_2^k_2 * ...

with commutative operands sorted, numeric factors folded and like terms collected. Products of
two sums are kept factored, so this is a sound but incomplete equivalence test: equal keys imply
equal expressions, different keys do not imply different expressions.

The result separates structure (`skeleton`, every coefficient printed as `C`) from the numbers
(`constants`, in skeleton order), so constants of two expressions with the same skeleton can be
compared one by one. For an implicit equation `F = 0` the overall scale of `F` is divided out.

Standard library only.
"""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, List, Sequence, Tuple

_RESEARCH_AI_ROOT = Path(__file__).resolve().parent.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai.data_factory import Binary, Const, Expr, Unary, Var, parse_prefix_ids  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

# A sum is a tuple of (coefficient, factors); factors is a sorted tuple of (base, exponent);
# a base is ("var", name), ("fn", name, sum...) or ("sum", sum).
Sum = Tuple[Tuple[float, Tuple[Any, ...]], ...]

_REL_EPS = 1e-12
KEY_DIGITS = 9


@dataclass(frozen=True)
class CanonicalForm:
    skeleton: str
    constants: Tuple[float, ...]
    # The monomial (or enclosing function) each constant multiplies, for reporting.
    labels: Tuple[str, ...]

    @property
    def key(self) -> str:
        nums = ",".join(f"{c:.{KEY_DIGITS}g}" for c in self.constants)
        return f"{self.skeleton}|{nums}"


def _base_str(base: Any, numbers: bool) -> str:
    kind = base[0]
    if kind == "var":
        return str(base[1])
    if kind == "sum":
        return f"({_sum_str(base[1], numbers)})"
    return f"{base[1]}({';'.join(_sum_str(a, numbers) for a in base[2:])})"


def _factors_str(factors: Sequence[Any], numbers: bool) -> str:
    parts = []
    for base, exp in factors:
        s = _base_str(base, numbers)
        parts.append(s if exp == 1 else f"{s}^{exp:g}")
    return "*".join(parts)


def _sum_str(s: Sum, numbers: bool) -> str:
    if not s:
        return "0"
    out = []
    for coef, factors in s:
        c = f"{coef:.{KEY_DIGITS}g}" if numbers else "C"
        fs = _factors_str(factors, numbers)
        out.append(f"{c}*{fs}" if fs else c)
    return "+".join(out)


def _term_order(term: Tuple[float, Tuple[Any, ...]]) -> Tuple[str, str]:
    # Structure decides the order; numbers only break ties between terms of equal structure.
    return (_factors_str(term[1], False), _factors_str(term[1], True))


def _normalize_terms(terms: Sequence[Tuple[float, Tuple[Any, ...]]]) -> Sum:
    merged: dict = {}
    scale: dict = {}
    rep: dict = {}
    for coef, factors in terms:
        k = _factors_str(factors, True)
        merged[k] = merged.get(k, 0.0) + coef
        scale[k] = max(scale.get(k, 0.0), abs(coef))
        rep[k] = factors
    kept = [(c, rep[k]) for k, c in merged.items() if abs(c) > _REL_EPS * max(scale[k], 1e-300)]
    # Pure constants last, so a leading coefficient belongs to a variable whenever there is one.
    kept.sort(key=lambda t: (not t[1], _term_order(t)))
    return tuple(kept)


def _scale(s: Sum, c: float) -> Sum:
    return _normalize_terms([(c * coef, f) for coef, f in s])


def _as_constant(s: Sum) -> Any:
    if not s:
        return 0.0
    if len(s) == 1 and not s[0][1]:
        return s[0][0]
    return None


def _merge_factors(a: Sequence[Any], b: Sequence[Any]) -> Tuple[Any, ...]:
    powers: dict = {}
    rep: dict = {}
    for base, exp in list(a) + list(b):
        k = _base_str(base, True)
        powers[k] = powers.get(k, 0) + exp
        rep[k] = base
    out = [(rep[k], e) for k, e in powers.items() if e != 0]
    out.sort(key=lambda be: (_base_str(be[0], False), be[1], _base_str(be[0], True)))
    return tuple(out)


def _to_term(s: Sum) -> Tuple[float, Tuple[Any, ...]]:
    """View a sum as one term; a true sum becomes a factor normalized to leading coefficient 1."""
    if len(s) == 1:
        return s[0]
    lead = s[0][0]
    return lead, ((("sum", _scale(s, 1.0 / lead)), 1),)


def _mul(a: Sum, b: Sum) -> Sum:
    ca, cb = _as_constant(a), _as_constant(b)
    if ca is not None:
        return _scale(b, ca)
    if cb is not None:
        return _scale(a, cb)
    ka, fa = _to_term(a)
    kb, fb = _to_term(b)
    return _normalize_terms([(ka * kb, _merge_factors(fa, fb))])


def _pow(a: Sum, n: float) -> Sum:
    c = _as_constant(a)
    if n == 0:
        return ((1.0, ()),)
    if n == 1:
        return a
    if c is not None:
        try:
            v = c ** n
            if isinstance(v, float) and math.isfinite(v):
                return _normalize_terms([(v, ())])
        except (OverflowError, ZeroDivisionError, ValueError):
            pass
        return ((1.0, ((("fn", "^", a, ((n, ()),)), 1),)),)
    k, f = _to_term(a)
    if float(n).is_integer():
        return _normalize_terms([(k ** n, tuple((b, e * int(n)) for b, e in f))])
    return ((1.0, ((("fn", "^", a, ((n, ()),)), 1),)),)


def _fn(name: str, *args: Sum) -> Sum:
    return ((1.0, ((("fn", name) + args, 1),)),)


def _derivative(factors: Tuple[Any, ...], var: str) -> Any:
    """Base for d(monomial)/d(var); derivatives of the field `y` become `y_xx`, `y_t`, ..."""
    if len(factors) == 1 and factors[0][1] == 1 and factors[0][0][0] == "var":
        name = factors[0][0][1]
        if name == "y":
            return ("var", f"y_{var}")
        if name.startswith("y_"):
            return ("var", "y_" + "".join(sorted(name[2:] + var)))
    return ("fn", f"diff_{var}", ((1.0, factors),))


def _nf(e: Expr) -> Sum:
    if isinstance(e, Const):
        return _normalize_terms([(float(e.value), ())])
    if isinstance(e, Var):
        return ((1.0, ((("var", e.name), 1),)),)
    if isinstance(e, Unary):
        a = _nf(e.arg)
        if e.op == "neg":
            return _scale(a, -1.0)
        if e.op == "sq":
            return _pow(a, 2)
        if e.op in ("diff_x", "diff_t"):
            # Linear operators: push through sums and pull constants out; constants differentiate to 0.
            return _normalize_terms([(c, ((_derivative(f, e.op[-1]), 1),)) for c, f in a if f])
        c = _as_constant(a)
        if c is not None:
            v = Unary(e.op, Const(c)).eval_scalar(0.0)
            if math.isfinite(v):
                return _normalize_terms([(v, ())])
        if e.op in ("sin", "cos", "abs") and a and a[0][0] < 0:
            flipped = _fn(e.op, _scale(a, -1.0))
            return _scale(flipped, -1.0) if e.op == "sin" else flipped
        return _fn(e.op, a)
    if isinstance(e, Binary):
        a, b = _nf(e.left), _nf(e.right)
        if e.op == "+":
            return _normalize_terms(list(a) + list(b))
        if e.op == "-":
            return _normalize_terms(list(a) + list(_scale(b, -1.0)))
        if e.op == "*":
            return _mul(a, b)
        if e.op == "/":
            if not b:
                return _fn("/", a, b)
            return _mul(a, _pow(b, -1))
        if e.op == "^":
            n = _as_constant(b)
            return _pow(a, n) if n is not None else _fn("^", a, b)
        # min / max are symmetric
        lo, hi = sorted((a, b), key=lambda s: (_sum_str(s, False), _sum_str(s, True)))
        return _fn(e.op, lo, hi)
    raise TypeError(f"unsupported expression node {type(e)}")


def _collect(s: Sum, context: str, consts: List[float], labels: List[str], skip_lead: bool = False) -> None:
    for i, (coef, factors) in enumerate(s):
        fs = _factors_str(factors, False) or "1"
        if not (skip_lead and i == 0):
            consts.append(coef)
            labels.append(f"{context}{fs}")
        for base, _ in factors:
            if base[0] == "sum":
                # The leading coefficient of a factored sum is 1 by normalization.
                _collect(base[1], f"{context}(...)>", consts, labels, skip_lead=True)
            elif base[0] == "fn":
                for arg in base[2:]:
                    _collect(arg, f"{context}{base[1]}>", consts, labels)


def canonical_form(expr: Expr, equation: bool = False, up_to_constant: bool = False) -> CanonicalForm:
    """Normal form of `expr`; with `equation=True`, of the solution set of `expr = 0`.

    `up_to_constant` drops the additive constant, which carries no information in a Hamiltonian.
    """
    s = _nf(expr)
    if up_to_constant:
        s = tuple(t for t in s if t[1])
    if equation and s:
        s = _scale(s, 1.0 / s[0][0])
    consts: List[float] = []
    labels: List[str] = []
    _collect(s, "", consts, labels, skip_lead=equation)
    return CanonicalForm(_sum_str(s, False), tuple(consts), tuple(labels))


def polynomial_terms(expr: Expr, equation: bool = False, max_terms: int = 64) -> Any:
    """Expand `expr` into {((atom, power), ...): coefficient}, or None if it is not a polynomial.

    Atoms are variables and field derivatives (`y`, `y_x`, `y_xx`, `y_t`, ...). This is the form a
    linear regression on candidate terms needs.
    """

    def expand(s: Sum) -> Any:
        out: dict = {}
        for coef, factors in s:
            acc = {(): coef}
            for base, exp in factors:
                # A network can write y^(4e6); expanding it would take minutes and mean nothing.
                if exp < 0 or exp > max_terms or not float(exp).is_integer():
                    return None
                if base[0] == "var":
                    poly = {((base[1], 1),): 1.0}
                elif base[0] == "sum":
                    poly = expand(base[1])
                    if poly is None:
                        return None
                else:
                    return None
                for _ in range(int(exp)):
                    nxt: dict = {}
                    for ma, va in acc.items():
                        for mb, vb in poly.items():
                            powers = dict(ma)
                            for atom, p in mb:
                                powers[atom] = powers.get(atom, 0) + p
                            key = tuple(sorted(powers.items()))
                            nxt[key] = nxt.get(key, 0.0) + va * vb
                    if len(nxt) > max_terms:
                        return None
                    acc = nxt
            for m, v in acc.items():
                out[m] = out.get(m, 0.0) + v
        return {m: v for m, v in out.items() if v != 0.0}

    s = _nf(expr)
    if equation and s:
        s = _scale(s, 1.0 / s[0][0])
    return expand(s)


def is_equation_record(rec: Any) -> bool:
    """True when the target denotes `F = 0`: implicit curves and full-equation PDE targets."""
    return rec.get("sample_type") == "implicit_2d" or bool(rec.get("target_is_equation"))


def record_canonical_form(rec: Any, tokenizer: CartesianMathTokenizer) -> CanonicalForm:
    return canonical_form(parse_prefix_ids(rec["token_ids"], tokenizer), equation=is_equation_record(rec))


def ast_skeleton(expr: Expr) -> str:
    """Structural skeleton of the literal tree: constants become `C`, nothing is reordered."""
    if isinstance(expr, Const):
        return "C"
    if isinstance(expr, Var):
        return f"V:{expr.name}"
    if isinstance(expr, Unary):
        return f"U:{expr.op}({ast_skeleton(expr.arg)})"
    if isinstance(expr, Binary):
        # Integer power exponents (x^3) are structure, not free constants
        if expr.op == "^" and isinstance(expr.right, Const):
            return f"B:^({ast_skeleton(expr.left)},{int(round(expr.right.value))})"
        return f"B:{expr.op}({ast_skeleton(expr.left)},{ast_skeleton(expr.right)})"
    return "?"
