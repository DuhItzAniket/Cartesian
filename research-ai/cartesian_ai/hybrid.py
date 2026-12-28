"""The hybrid method: a list of laws with a prior from the training corpora, and a slot for proposals of a network.

    problem = problem_of_record(rec)              # or measured_points(x, y, sigma)
    result = rank(problem, read_state(path), proposals=[(log_probability, expression), ...])
    result.ranked[0].expression, result.notice

This module is the reference. `engines/implicate-laws` does the same in C++ and is compared with it.

Candidates come from four places:

  training   the structures of the training corpora, with their shares
  terms      all combinations of at most 3 terms that occur in training
  library    combinations of a wider library of terms, most of which do not occur in training
  proposal   structures of a proposer, for example of the network, that are in none of the others

Every candidate is fitted to the data and gets

    J = D + kappa P - 2 lam ln(pi),       the smallest J is first.

  kind         fit                                              D                                    P
  trajectory   q(0), p(0) and the constants of V, by            64 ln v_q + 64 ln v_p                -2 ln(evidence / likelihood)
               integrating q' = p, p' = -V'(q)
  field        weak form, linear least squares                  81 ln(unexplained fraction)          k ln 81
  function     nonlinear least squares for y = f(x)             n ln v                               k ln n
  derivative   the same for y = c + integral of f'              n ln v                               k ln n
  curve        the same for F(x, y) / |grad F| = 0              n ln v                               k ln n
  measured     as function, for data in unknown units           n ln v, or chi^2 with uncertainties  k ln n

v is a mean squared residual, k the number of free constants. The prior of a structure backs off from the training
shares to combinations, so that a structure without a training record keeps a small probability:

    pi0 = (1 - e) share + 0.9 e / N1 [combination of training terms] + 0.1 e / N2 [other library structure]
    pi  = (1 - w) pi0 + w q                  q: sum of the probabilities that the proposer gives to the structure

(kappa, lam, e) are chosen per kind on development records by the rule of
`benchmarks/hybrid/selection_rule.json`, which was written before the choice; they are part of the state file. w = 1/2 as long as no hypotheses of a network exist to choose it.
Without proposals w is 0.

For functions, derivatives and curves of the corpora one more thing is known: most training constants have two decimals.
Where the data fix the constants, J contains -2 ln of the share of such constants at each place, as `closed_list_constants`.
Data in unknown units get neither this term nor a prior on the constants.

The state holds statistics of the training part only: shares, constants and starts. Nothing is read from a label of the record.
Needs NumPy; no PyTorch and no checkpoint.
"""

from __future__ import annotations

import copy
import math
import sys
from dataclasses import dataclass, field as dataclass_field
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, NamedTuple, Optional, Sequence, Tuple

try:
    import numpy as np
except ImportError:
    np = None  # type: ignore

_RESEARCH_AI_ROOT = Path(__file__).resolve().parent.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai import canonical  # noqa: E402
from cartesian_ai.canonical import canonical_form  # noqa: E402
from cartesian_ai.data_factory import Binary, Const, Expr, Unary, Var  # noqa: E402
from cartesian_ai.identification import equation_structure, reconstruct_field, split_potential  # noqa: E402
from cartesian_ai.pde_data import _YOSHIDA_C, _YOSHIDA_D  # noqa: E402
from cartesian_ai.scoring import build_equation, build_hamiltonian, record_kind  # noqa: E402

FORMAT = "cartesian-hybrid-state"
VERSION = 1
KINDS = ("trajectory", "field", "function", "derivative", "curve", "measured")
TREE_KINDS = ("function", "derivative", "curve", "measured")

ROUNDING = 1e-5 / math.sqrt(12.0)  # standard deviation of rounding to 5 decimals, as the points of the corpora
FLOOR_FACTOR = 2.0  # mean squared residuals below FLOOR_FACTOR * rounding^2 count as equal
OUTSIDE = 0.1  # probability that a constant of an unseen structure does not follow the training distribution of its term
SHARE_OF_TERMS = 0.9  # of the probability of unseen structures, for combinations of training terms
WEIGHT_OF_PROPOSALS = 0.5
MARGIN = 6.0  # laws whose J is closer to the best than this are reported as not separated by the data
PRUNE = 30.0  # structures that cannot come closer than this to the best J are not fitted
STARTS = 64
REFINED = 6
POLISHED = 10

SUBSTEPS = 8
STAGES = (0.25, 0.5, 1.0)
TRAJECTORY_ITERATIONS = 40
FIELD_FLOOR = 1e-9
MAX_COMBINED = 3

FEWEST_TIMES = 8  # points of a trajectory
SEARCHED = 500  # measured pairs: structures are compared on at most so many points; the last fit takes all
EXTREME = 1e60  # largest size of a measured number, and 1 / EXTREME for the largest |x| and |y|
NEGLIGIBLE = 1e-10  # unexplained share of a trajectory
POOR = 0.9  # a first law that explains less than this share is reported
ALARM = 3.3  # standard normal deviate above which deviations count as too large or as a pattern: one false alarm in 2,000
FEWEST_FOR_SUSPECT = 10
FEW_POINTS = 10  # measured pairs: up to this number, or with less than 3 points for each constant, a notice says that they are few
SUSPECTED = 40  # so many of the best and so many of the simplest laws are tried without their worst point

# ---------------------------------------------------------------------------
# Terms of potentials and of field equations
# ---------------------------------------------------------------------------

_Q = Var("q")
#: name -> term of V(q); value, first and second derivative are written out below
POTENTIAL_TERMS: Dict[str, Expr] = {
    "q": _Q, "q^2": Unary("sq", _Q), "q^3": Binary("^", _Q, Const(3.0)), "q^4": Binary("^", _Q, Const(4.0)),
    "cos(q)": Unary("cos", _Q), "sin(q)": Unary("sin", _Q),
    "1/q": Binary("/", Const(1.0), _Q), "1/q^2": Binary("/", Const(1.0), Unary("sq", _Q)),
}
SINGULAR_TERMS = ("1/q", "1/q^2")


def potential_term(name: str, q: Any) -> Tuple[Any, Any, Any]:
    """Value, first and second derivative of a term of V."""
    if name == "q":
        return q, np.ones_like(q), np.zeros_like(q)
    if name == "q^2":
        return q * q, 2.0 * q, np.full_like(q, 2.0)
    if name == "q^3":
        return q * q * q, 3.0 * q * q, 6.0 * q
    if name == "q^4":
        s = q * q
        return s * s, 4.0 * q * s, 12.0 * s
    if name == "cos(q)":
        s, c = np.sin(q), np.cos(q)
        return c, -s, -c
    if name == "sin(q)":
        s, c = np.sin(q), np.cos(q)
        return s, c, -s
    r = 1.0 / q
    if name == "1/q":
        return r, -r * r, 2.0 * r * r * r
    if name == "1/q^2":
        s = r * r
        return s, -2.0 * s * r, 6.0 * s * s
    raise KeyError(name)


Monomial = Tuple[Tuple[str, int], ...]
#: name -> (monomial of the project, factor, n, a, b): the term is factor * d^a/dx^a d^b/dt^b (y^n)
FIELD_TERMS: Dict[str, Tuple[Monomial, float, int, int, int]] = {
    "u": ((("y", 1),), 1.0, 1, 0, 0), "u^2": ((("y", 2),), 1.0, 2, 0, 0), "u^3": ((("y", 3),), 1.0, 3, 0, 0),
    "u_x": ((("y_x", 1),), 1.0, 1, 1, 0), "u_xx": ((("y_xx", 1),), 1.0, 1, 2, 0),
    "u_xxx": ((("y_xxx", 1),), 1.0, 1, 3, 0), "u_xxxx": ((("y_xxxx", 1),), 1.0, 1, 4, 0),
    "u*u_x": ((("y", 1), ("y_x", 1)), 1.0 / 2.0, 2, 1, 0), "u^2*u_x": ((("y", 2), ("y_x", 1)), 1.0 / 3.0, 3, 1, 0),
    "u_t": ((("y_t", 1),), 1.0, 1, 0, 1), "u_tt": ((("y_tt", 1),), 1.0, 1, 0, 2), "1": ((), 1.0, 0, 0, 0),
}
LEADS = ("u_t", "u_tt")

# ---------------------------------------------------------------------------
# Laws with constants inside functions, as trees
# ---------------------------------------------------------------------------
#
# sum    = ((index of the coefficient, or -1 for a fixed 1), factors), ...
# factor = (base, exponent), exponent a nonzero integer
# base   = ("x",) | ("y",) | ("sum", sum) | (function name, sum)
#
# The coefficients of the outermost sum come first (index 0, 1, ...), the constants inside follow. In a curve the first
# term has the coefficient 1, because F = 0 does not change when F is scaled. The first coefficient inside |...| is 1 as
# well, and the terms of the library keep each 1 with which they are written, as in ln(x^2 + a).

FUNCTIONS = ("sin", "cos", "exp", "ln", "sqrt", "abs")


@dataclass(frozen=True)
class Tree:
    terms: Tuple[Any, ...]
    outer: int  # number of free outermost coefficients
    count: int  # number of constants
    phases: Tuple[int, ...]  # constants that are added inside a sine or cosine
    name: str

    @property
    def free(self) -> int:
        """Constants that change the law: a sqrt(b x + c) has two, not three."""
        return self.count - _roots(self.terms)


def _roots(terms: Any) -> int:
    """Number of square roots whose first coefficient is a constant."""
    return sum((base[0] == "sqrt" and base[1][0][0] >= 0) + _roots(base[1]) for _, factors in terms for base, _ in factors if len(base) == 2)


def _fixed(i: int, coefficient: float, skip_lead: bool, units: bool) -> bool:
    return (skip_lead and i == 0) or (units and coefficient == 1.0)


def _convert(terms: Any, skip_lead: bool, counter: List[int], phases: List[int], phase: bool, units: bool) -> Tuple[Any, ...]:
    out = []
    for i, (coefficient, factors) in enumerate(terms):
        index = -1
        if not _fixed(i, coefficient, skip_lead, units):
            index = counter[0]
            counter[0] += 1
            if phase and not factors:
                phases.append(index)
        out.append((index, _convert_factors(factors, counter, phases, units)))
    return tuple(out)


def _convert_factors(factors: Any, counter: List[int], phases: List[int], units: bool) -> Tuple[Any, ...]:
    parts = []
    for base, exponent in factors:
        if int(exponent) != exponent or exponent == 0:
            raise ValueError(f"exponent {exponent}")
        if base[0] == "var" and base[1] in ("x", "y"):
            parts.append(((base[1],), int(exponent)))
        elif base[0] == "sum":
            parts.append((("sum", _convert(base[1], True, counter, phases, False, units)), int(exponent)))
        elif base[0] == "fn" and base[1] in FUNCTIONS and len(base) == 3:
            parts.append(((base[1], _convert(base[2], base[1] == "abs", counter, phases, base[1] in ("sin", "cos"), units)), int(exponent)))
        else:
            raise ValueError(f"no tree for {base!r}")
    return tuple(parts)


def _constants(terms: Any, skip_lead: bool, out: List[float], units: bool) -> None:
    """Constants in the order in which `_convert` numbers them."""
    for i, (coefficient, factors) in enumerate(terms):
        if not _fixed(i, coefficient, skip_lead, units):
            out.append(float(coefficient))
        for base, _ in factors:
            if base[0] == "sum":
                _constants(base[1], True, out, units)
            elif base[0] == "fn":
                _constants(base[2], base[1] == "abs", out, units)


def tree_of(expr: Expr, equation: bool, units: bool = False) -> Tuple[Tree, List[float]]:
    """The tree of a function f(x) or, with `equation`, of F(x, y) = 0, and the constants of `expr` in its order.

    With `units`, coefficients inside the terms that are exactly 1 stay 1.
    """
    terms = canonical._nf(expr)
    if not terms:
        raise ValueError("the zero function")
    if equation:
        terms = canonical._scale(terms, 1.0 / terms[0][0])
    outer = [float(c) for c, _ in terms][1 if equation else 0:]
    counter, phases = [len(outer)], []
    converted = tuple((i - int(equation), _convert_factors(factors, counter, phases, units)) for i, (_, factors) in enumerate(terms))
    inner: List[float] = []
    for _, factors in terms:
        _constants(((1.0, factors),), True, inner, units)
    name = canonical_form(expr, equation).skeleton
    return Tree(converted, len(outer), counter[0], tuple(phases), name), outer + inner


def _shift(terms: Any, move: Callable[[int], int]) -> Tuple[Any, ...]:
    def base(b: Any) -> Any:
        return b if len(b) == 1 else (b[0], _shift(b[1], move))

    return tuple((move(i) if i >= 0 else -1, tuple((base(b), n) for b, n in factors)) for i, factors in terms)


def combine(atoms: Sequence[Tree], equation: bool, name: str = "") -> Tree:
    """Sum of one-term trees. The constants inside stay in the order of the atoms. Without `name` the canonical skeleton is computed."""
    outer, offset = len(atoms) - int(equation), len(atoms) - int(equation)
    terms, phases = [], []
    for i, atom in enumerate(atoms):
        first = atom.outer
        move = lambda j, o=offset, f=first: j - f + o  # noqa: E731
        terms.append((i - int(equation), _shift(atom.terms, move)[0][1]))
        phases += [move(j) for j in atom.phases]
        offset += atom.count - first
    tree = Tree(tuple(terms), outer, offset, tuple(phases), name)
    if name:
        return tree
    probe = [0.37 + 0.71 * i for i in range(offset)]  # unequal, so that no two terms merge
    return Tree(tree.terms, outer, offset, tree.phases, canonical_form(expression_of(tree, probe), equation).skeleton)


def expression_of(tree: Tree, constants: Sequence[float]) -> Expr:
    """The law with every constant written out."""

    def total(terms: Any) -> Expr:
        out: Optional[Expr] = None
        for index, factors in terms:
            term: Optional[Expr] = None if index < 0 else Const(float(constants[index]))
            for base, n in factors:
                e: Expr = Var(base[0]) if len(base) == 1 else total(base[1])
                if len(base) == 2 and base[0] != "sum":
                    e = Unary(base[0], e)
                if abs(n) != 1:
                    e = Binary("^", e, Const(float(abs(n))))
                if n < 0:
                    term = Binary("/", term if term is not None else Const(1.0), e)
                else:
                    term = e if term is None else Binary("*", term, e)
            if term is None:
                term = Const(1.0)
            out = term if out is None else Binary("+", out, term)
        assert out is not None
        return out

    return total(tree.terms)


def rescaled(tree: Tree, constants: Sequence[float], sx: float) -> List[float]:
    """Constants inside the terms for f(x / sx) as a function of x; the outermost coefficients follow by linear least squares."""
    out = [float(c) for c in constants]

    def total(terms: Any) -> List[float]:
        """Rescale the constants inside; returns the factor that each term loses."""
        lost = []
        for _, factors in terms:
            factor = 1.0
            for base, n in factors:
                if len(base) == 1:
                    factor *= sx ** -n
                    continue
                inner = total(base[1])
                # A sum with a fixed first coefficient gives its factor to the term outside, where the function allows it.
                lead = inner[0] if base[1][0][0] < 0 else 1.0
                for (index, _), f in zip(base[1], inner):
                    if index >= 0:
                        out[index] *= f / lead
                factor *= {"sum": lead, "abs": lead, "sqrt": math.sqrt(lead)}.get(base[0], 1.0) ** n
            lost.append(factor)
        return lost

    total(tree.terms)
    return out


def _power(u: Any, n: int) -> Any:
    out = u
    for _ in range(abs(n) - 1):
        out = out * u
    return 1.0 / out if n < 0 else out


def _function(name: str, u: Any) -> Tuple[Any, Any]:
    if name == "sin":
        return np.sin(u), np.cos(u)
    if name == "cos":
        return np.cos(u), -np.sin(u)
    if name == "exp":
        v = np.where(u <= 30.0, np.exp(np.minimum(u, 30.0)), np.nan)  # the limit of Expr.eval_scalar
        return v, v
    if name == "ln":
        return np.log(u), 1.0 / u
    if name == "sqrt":
        v = np.sqrt(u)
        return v, 0.5 / v
    return np.abs(u), np.sign(u)


NEAR_POLE = 1e-3


def _values(terms: Any, c: Any, x: Any, y: Any, integral: bool) -> List[Any]:
    """Value of every term without its own coefficient; c (lanes, constants), x (points,). Arrays broadcast to (lanes, points).

    A divisor may not change its sign between the points or come close to zero: a pole beside one point fits any value there. The
    divisor x itself may, because its pole cannot move, but not if the terms are integrated.
    """
    out = []
    for _, factors in terms:
        value: Any = np.ones((1, len(x)))
        for base, n in factors:
            if len(base) == 1:
                u = (x if base[0] == "x" else y)[None]
            else:
                parts = _values(base[1], c, x, y, integral)
                u = _weighted(base[1], parts, c)
                if base[0] != "sum":
                    u = _function(base[0], u)[0]
            if n < 0 and (integral or len(base) == 2):
                low, high = u.min(1, keepdims=True), u.max(1, keepdims=True)
                far = NEAR_POLE * np.maximum(np.abs(low), np.abs(high)) if len(base) == 2 else 0.0
                u = np.where((low > far) | (high < -far), u, np.nan)
            value = value * (_power(u, n) if n != 1 else u)
        out.append(value)
    return out


def _weighted(terms: Any, parts: Sequence[Any], c: Any) -> Any:
    total: Any = 0.0
    for (index, _), v in zip(terms, parts):
        total = total + (v if index < 0 else c[:, index, None] * v)
    return total


def highest_frequency(terms: Any, c: Any) -> Any:
    """(lanes,): largest size of a coefficient of x inside a sine or cosine."""
    out = np.zeros(len(c))
    for _, factors in terms:
        for base, _ in factors:
            if len(base) == 2:
                out = np.maximum(out, highest_frequency(base[1], c))
                if base[0] in ("sin", "cos"):
                    for index, inside in base[1]:
                        if inside == ((("x",), 1),):
                            out = np.maximum(out, 1.0 if index < 0 else np.abs(c[:, index]))
    return out


def _with_slopes(terms: Any, c: Any, x: Any, y: Any) -> Tuple[Any, Any, Any]:
    """F and its derivatives by x and y."""
    f: Any = 0.0
    fx: Any = 0.0
    fy: Any = 0.0
    zero = np.zeros((1, len(x)))
    for index, factors in terms:
        v, vx, vy = zero + 1.0, zero, zero
        for base, n in factors:
            if len(base) == 1:
                u, ux, uy = (x if base[0] == "x" else y)[None], zero + float(base[0] == "x"), zero + float(base[0] == "y")
            else:
                u, ux, uy = _with_slopes(base[1], c, x, y)
                if base[0] != "sum":
                    u, slope = _function(base[0], u)
                    ux, uy = slope * ux, slope * uy
            if n != 1:
                outer = float(n) * _power(u, n - 1)
                ux, uy, u = outer * ux, outer * uy, _power(u, n)
            vx, vy, v = vx * u + v * ux, vy * u + v * uy, v * u
        k = 1.0 if index < 0 else c[:, index, None]
        f, fx, fy = f + k * v, fx + k * vx, fy + k * vy
    return f, fx, fy


# ---------------------------------------------------------------------------
# The trained state
# ---------------------------------------------------------------------------


class Rule(NamedTuple):
    kappa: float
    lam: float
    unseen: float  # e


class Density(NamedTuple):
    """Sum of equal Gaussians: the training values of the constants of one structure or term."""

    centres: Any  # (m, k)
    covariance: Any  # (k, k)


@dataclass
class LinearKind:
    """Trajectories and fields: a structure is a set of terms."""

    rule: Rule
    terms: List[str]  # training terms first
    trained: int  # number of training terms
    structures: List[Tuple[str, Tuple[int, ...], int, Optional[Density]]]  # lead ("" for a potential), terms, records, constants
    densities: List[Density] = dataclass_field(default_factory=list)  # per training term, then of all together


@dataclass
class TreeStructure:
    tree: Tree
    count: int  # training records; 0 for combinations
    origin: str
    starts: Any  # (rows, constants inside)
    round_shares: Any  # (constants,): share of multiples of 0.01 in training, 0 if unknown


@dataclass
class TreeKind:
    rule: Rule
    atoms: List[TreeStructure]  # one-term trees
    trained: List[TreeStructure]
    terms: List[Tuple[str, Tuple[int, ...]]]  # combinations of atoms that occur in training, with their skeletons
    library: List[Tuple[str, Tuple[int, ...]]]
    equation: bool = False

    def structures(self) -> List[TreeStructure]:
        out = list(self.trained)
        for origin, sets in (("terms", self.terms), ("library", self.library)):
            for name, atoms in sets:
                out.append(_combination(name, [self.atoms[i] for i in atoms], origin, self.equation))
        return out


def _combination(name: str, atoms: Sequence[TreeStructure], origin: str, equation: bool) -> TreeStructure:
    tree = combine([a.tree for a in atoms], equation, name)
    columns, slot = [], 0
    for a in atoms:
        if a.starts.shape[1]:
            # each further atom runs through its starts in another order, so that all pairs of ranges occur
            order = (np.arange(STARTS) * (1, 37, 23, 51)[slot] + 11 * slot) % STARTS
            columns.append(a.starts[order])
            slot += 1
    starts = np.concatenate(columns, axis=1) if columns else np.zeros((1, 0))
    outer = [0.0] * (len(atoms) - 1) if equation else [a.round_shares[0] for a in atoms]
    inner = [v for a in atoms for v in a.round_shares[a.tree.outer:]]
    return TreeStructure(tree, 0, origin, starts, np.array(outer + inner, dtype=float))


@dataclass
class State:
    source: str  # what the state was trained on
    kinds: Dict[str, Any]
    _expanded: Dict[str, Any] = dataclass_field(default_factory=dict, repr=False)

    def expanded(self, kind: str) -> List[TreeStructure]:
        if kind not in self._expanded:
            self._expanded[kind] = self.kinds[kind].structures()
        return self._expanded[kind]


def _write_tree(terms: Any) -> str:
    parts = [str(len(terms))]
    for index, factors in terms:
        parts += [str(index), str(len(factors))]
        for base, n in factors:
            parts += [base[0], str(n)]
            if len(base) == 2:
                parts.append(_write_tree(base[1]))
    return " ".join(parts)


def _numbers(values: Any) -> str:
    return " ".join(f"{v:.6g}" for v in np.asarray(values, dtype=float).ravel())


def write_state(state: State, path: Path) -> None:
    """A text file of words and numbers separated by white space; both programs read the same rounded numbers."""
    lines = [f"{FORMAT} {VERSION}", f"source {state.source}", f"kinds {len(state.kinds)}"]

    def density(d: Density) -> str:
        return f"{len(d.centres)} {_numbers(d.centres)} {_numbers(d.covariance)}"

    def tree_line(s: TreeStructure) -> str:
        t = s.tree
        return (f"{t.name} {s.count} {t.outer} {t.count} {len(t.phases)} {' '.join(map(str, t.phases))} {_write_tree(t.terms)} "
                f"{_numbers(s.round_shares)} {len(s.starts)} {_numbers(s.starts)}")

    for kind, data in state.kinds.items():
        lines.append(f"kind {kind} {data.rule.kappa:g} {data.rule.lam:g} {data.rule.unseen:g}")
        if isinstance(data, LinearKind):
            lines.append(f"terms {len(data.terms)} {data.trained} {' '.join(data.terms)}")
            lines.append(f"structures {len(data.structures)}")
            for lead, columns, count, d in data.structures:
                text = f"{lead or '-'} {len(columns)} {' '.join(map(str, columns))} {count}"
                lines.append(text + (f" {density(d)}" if d is not None else ""))
            lines.append(f"densities {len(data.densities)}")
            lines += [density(d) for d in data.densities]
        else:
            for label, items in (("atoms", data.atoms), ("structures", data.trained)):
                lines.append(f"{label} {len(items)}")
                lines += [tree_line(s) for s in items]
            for label, sets in (("terms", data.terms), ("library", data.library)):
                lines.append(f"{label} {len(sets)}")
                lines += [f"{name} {len(s)} {' '.join(map(str, s))}" for name, s in sets]
    lines.append("end")
    path.write_text("\n".join(" ".join(line.split()) for line in lines) + "\n", encoding="ascii")


def read_state(path: Path) -> State:
    words: Iterator[str] = iter(Path(path).read_text(encoding="ascii").split())

    def expect(word: str) -> None:
        found = next(words)
        if found != word:
            raise ValueError(f"{path}: expected {word}, found {found}")

    integer = lambda: int(next(words))  # noqa: E731

    def numbers(*shape: int) -> Any:
        return np.array([float(next(words)) for _ in range(math.prod(shape))]).reshape(shape)

    def density(k: int) -> Density:
        m = integer()
        return Density(numbers(m, k), numbers(k, k))

    def terms() -> Tuple[Any, ...]:
        out = []
        for _ in range(integer()):
            index, factors = integer(), []
            for _ in range(integer()):
                name, n = next(words), integer()
                factors.append(((name,) if name in ("x", "y") else (name, terms()), n))
            out.append((index, tuple(factors)))
        return tuple(out)

    def tree(origin: str) -> TreeStructure:
        name, count, outer, k = next(words), integer(), integer(), integer()
        phases = tuple(integer() for _ in range(integer()))
        t = Tree(terms(), outer, k, phases, name)
        shares = numbers(k)
        return TreeStructure(t, count, origin, numbers(integer(), k - outer), shares)

    expect(FORMAT)
    if integer() != VERSION:
        raise ValueError(f"{path}: another version of the format")
    expect("source")
    state = State(next(words), {})
    expect("kinds")
    for _ in range(integer()):
        expect("kind")
        kind = next(words)
        rule = Rule(float(next(words)), float(next(words)), float(next(words)))
        if kind not in TREE_KINDS:
            expect("terms")
            total, trained = integer(), integer()
            names = [next(words) for _ in range(total)]
            expect("structures")
            structures = []
            for _ in range(integer()):
                lead = next(words)
                columns = tuple(integer() for _ in range(integer()))
                count = integer()
                structures.append((lead.strip("-"), columns, count, density(len(columns)) if kind == "trajectory" else None))
            expect("densities")
            state.kinds[kind] = LinearKind(rule, names, trained, structures, [density(1) for _ in range(integer())])
            continue
        lists = {}
        for label in ("atoms", "structures"):
            expect(label)
            lists[label] = [tree("training") for _ in range(integer())]
        for label in ("terms", "library"):
            expect(label)
            lists[label] = [(next(words), tuple(integer() for _ in range(integer()))) for _ in range(integer())]
        state.kinds[kind] = TreeKind(rule, lists["atoms"], lists["structures"], lists["terms"], lists["library"], kind == "curve")
    expect("end")
    return state


# ---------------------------------------------------------------------------
# Problems and answers
# ---------------------------------------------------------------------------


@dataclass
class Problem:
    kind: str
    points: Any  # (n, 3) t, q, p or (n, 2) x, y; unused for fields
    field: Any = None  # (rows in t, columns in x)
    dx: float = 0.0
    dt: float = 0.0
    sigma: Any = None  # (n,): uncertainty of y, measured points only
    rounding: float = ROUNDING


def problem_of_record(rec: Dict[str, Any]) -> Problem:
    """The input of a record; its label, system and noise level are not read."""
    kind = record_kind(rec)
    if kind == "field":
        f = reconstruct_field(rec)
        return Problem(kind, None, np.array(f.values), f.dx, f.dt)
    if kind not in KINDS:
        raise ValueError(f"no hybrid method for a record of kind {kind}")
    return Problem(kind, np.array(rec["points"], dtype=float))


def measured_points(x: Sequence[float], y: Sequence[float], sigma: Optional[Sequence[float]] = None) -> Problem:
    """Pairs in any units and order, with any spacing; `sigma` holds the standard uncertainties of y."""
    pts = np.array([x, y], dtype=float).T
    if len(pts) < 5 or not np.isfinite(pts).all():
        raise ValueError("at least 5 points with finite coordinates are needed")
    s = None if sigma is None else np.array(sigma, dtype=float)
    if s is not None and (s.shape != (len(pts),) or not (np.isfinite(s) & (s > 0.0)).all()):
        raise ValueError("every uncertainty has to be a positive number")
    if not np.ptp(pts[:, 0]) > 0.0 or not np.abs(pts[:, 1]).max() > 0.0:
        raise ValueError("x has to vary and y must not be zero everywhere")
    if not all(1.0 / EXTREME <= v <= EXTREME for v in (np.ptp(pts[:, 0]), *np.abs(pts).max(0), *(() if s is None else (s.min(), s.max())))):
        raise ValueError("the numbers are too large or too small; choose other units")
    return Problem("measured", pts, sigma=s)


@dataclass
class Ranked:
    structure: str
    origin: str  # training | terms | library | proposal
    j: float
    misfit: float  # field: unexplained fraction; else the root mean square residual (trajectory: the larger of q and p)
    log_prior: float
    constants: List[float]
    expression: Expr
    proposed: bool = False
    explained: float = math.nan  # share of the variation that the law explains, at most 1; see METHODS.md, section 14.9
    chi_squared: float = math.nan  # per degree of freedom; only with uncertainties
    _start: Any = dataclass_field(default=None, repr=False)


class Suspect(NamedTuple):
    """A measured point without which another ranking, or a much better fit, would result."""

    index: int  # in the order of the input
    x: float
    y: float
    structure: str  # of the first law without the point
    expression: Expr


@dataclass
class Result:
    kind: str
    ranked: List[Ranked]
    fitted: int
    close: int  # number of laws whose J is within MARGIN of the best, the best included; can be larger than the list
    unused_proposals: int
    x_offset: float = 0.0  # measured points: the variable of the laws is x - x_offset
    more_close: bool = False  # further laws were as close before their last fit
    pattern: float = 0.0  # standard normal deviate of the correlation between neighbouring deviations from the first law
    excess: float = 0.0  # the same for the size of the deviations, given uncertainties
    beyond_rounding: bool = False  # points of the corpora: the deviations are larger than the rounding
    few_points: int = 0  # number of points if it is small for the constants of the first law
    suspect: Optional[Suspect] = None

    @property
    def described(self) -> bool:
        """False if no law was fitted or if the first one does not describe the data."""
        if not self.ranked or self.excess > ALARM or self.pattern > ALARM or self.beyond_rounding:
            return False
        return self.kind == "measured" or not self.ranked[0].explained < POOR

    @property
    def notice(self) -> str:
        """Sentences for the user, the gravest first; "" if there is nothing to say."""
        if not self.ranked:
            return "No law could be fitted."
        first, out = self.ranked[0], []
        if self.excess > ALARM:
            out.append(f"The first law does not describe the data: its deviations are {math.sqrt(first.chi_squared):.3g} times the given uncertainties. "
                       "Either the uncertainties are too small, or the list has no law for these data.")
        elif self.beyond_rounding:
            out.append("The list has no law for these data: the deviations from the first one are larger than the rounding of the points.")
        elif self.kind in ("trajectory", "field") and first.explained < POOR:
            out.append(f"No law of the list describes these data: the first one explains {_percent(first.explained)} % of the variation."
                       + (" The method expects p = dq/dt in the units of q and t, and no friction." if self.kind == "trajectory" else ""))
        elif self.pattern > ALARM:
            out.append("The deviations from the first law follow a pattern. The list may have no law for these data.")
        elif self.kind == "measured" and first.structure == "C":
            out.append("The data show no clear dependence on x.")
        if self.kind == "measured" and first.explained < POOR and first.structure != "C":
            out.append(f"The first law explains {_percent(first.explained)} % of the variation of y.")
        if self.suspect:
            what = "lies far from the first law" if self.suspect.structure == first.structure else "decides the choice: without it another law is first"
            out.append(f"Check the point ({self.suspect.x:.6g}, {self.suspect.y:.6g}). It {what}.")
        if self.few_points:
            out.append(f"{self.few_points} points are few. Another law can be the right one.")
        if self.close > 1:
            shown = "" if self.close <= len(self.ranked) else f" The list has {len(self.ranked)}."
            out.append(f"The data do not separate {'at least' if self.more_close else 'the first'} {self.close} laws.{shown}")
        return " ".join(out)


def _percent(share: float) -> str:
    return f"{math.floor(100.0 * max(share, 0.0)):d}"


def _deviate(r: Any) -> float:
    """Correlation of neighbouring deviations in units of its standard deviation for independent ones."""
    square = float((r * r).sum())
    return float((r[1:] * r[:-1]).sum()) / square * math.sqrt(len(r)) if square > 0.0 else 0.0


def _excess(chi_squared: float, degrees: int) -> float:
    """Standard normal deviate of a sum of squares by the approximation of Wilson and Hilferty."""
    spread = 2.0 / (9.0 * degrees)
    return ((chi_squared / degrees) ** (1.0 / 3.0) - (1.0 - spread)) / math.sqrt(spread)


Proposals = Sequence[Tuple[float, Expr]]


def _log_prior(prior: float, q: float, w: float) -> float:
    pi = (1.0 - w) * prior + w * q
    return math.log(pi) if pi > 0.0 else -math.inf


def _finish(kind: str, found: List[Ranked], fitted: int, unused: int, keep: int, offset: float = 0.0) -> Result:
    found = sorted((r for r in found if math.isfinite(r.j)), key=lambda r: (r.j, r.structure))
    close = sum(r.j - found[0].j < MARGIN for r in found) if found else 0
    return Result(kind, found[:keep], fitted, close, unused, offset)


def rank(problem: Problem, state: State, proposals: Proposals = (), weight: float = WEIGHT_OF_PROPOSALS, keep: int = 10,
         rule: Optional[Rule] = None, cache: Optional[Dict[Any, Any]] = None, check: bool = True) -> Result:
    """The ranked list of laws for one problem. Without proposals `weight` has no effect.

    Without `check` the list is the same, but its notice does not say whether the first law describes the points; for tuning.

    `cache` keeps the fits, which do not depend on the rule, between calls for the same problem and the same state.
    """
    if not 0.0 <= weight < 1.0:
        raise ValueError("the weight of the proposals must be in [0, 1)")
    w = weight if len(proposals) else 0.0
    data = state.kinds[problem.kind]
    if problem.kind == "trajectory":
        return _rank_trajectory(problem, data, proposals, w, keep, rule or data.rule, cache)
    if problem.kind == "field":
        return _rank_field(problem, data, proposals, w, keep, rule or data.rule, cache)
    return _rank_tree(problem, data, state.expanded(problem.kind), proposals, w, keep, rule or data.rule, {} if cache is None else cache, check)


# ---------------------------------------------------------------------------
# Trajectories and fields: sets of terms
# ---------------------------------------------------------------------------


class Entry(NamedTuple):
    lead: str
    columns: Tuple[int, ...]
    origin: str
    prior: float
    density: Optional[Density]
    q: float


def _combinations(n: int, most: int) -> List[Tuple[int, ...]]:
    from itertools import combinations

    return [c for k in range(1, most + 1) for c in combinations(range(n), k)]


def linear_entries(data: LinearKind, leads: Sequence[str], unseen: float, proposed: Dict[Tuple[str, Tuple[int, ...]], float]) -> List[Entry]:
    """Every structure with its prior: training shares, combinations of training terms, combinations of all terms."""
    names, seen = data.terms, {(lead, cols): (count, d) for lead, cols, count, d in data.structures}
    total = sum(c for c, _ in seen.values())
    allowed = lambda lead, cols: all(names[j] != lead and not (names[j] == "u_t" and lead == "u_t") for j in cols)  # noqa: E731
    near = [(lead, c) for lead in leads for c in _combinations(data.trained, MAX_COMBINED) if allowed(lead, c)]
    near_set = set(near)
    far = [(lead, c) for lead in leads for c in _combinations(len(names), MAX_COMBINED) if allowed(lead, c) and (lead, c) not in near_set]
    out = []
    for key in sorted(set(near) | set(far) | set(seen) | set(proposed)):
        count, d = seen.get(key, (0, None))
        prior = (1.0 - unseen) * count / total if total else 0.0
        origin = "training" if count else "terms" if key in near_set else "proposal"
        if key in near_set:
            prior += SHARE_OF_TERMS * unseen / len(near)
        elif not count and max(key[1]) >= data.trained and len(key[1]) <= MAX_COMBINED:
            prior += (1.0 - SHARE_OF_TERMS) * unseen / len(far)
            origin = "library"
        out.append(Entry(key[0], key[1], origin, prior, d, proposed.get(key, 0.0)))
    return out


def proposed_terms(kind: str, data: LinearKind, proposals: Proposals) -> Tuple[Dict[Tuple[str, Tuple[int, ...]], float], int]:
    """(structure -> sum of probabilities, number of proposals that are not a set of known terms)."""
    index = {n: j for j, n in enumerate(data.terms)}
    known = {POTENTIAL_TERMS[n]: j for n, j in index.items()} if kind == "trajectory" else {FIELD_TERMS[n][0]: j for n, j in index.items()}
    out: Dict[Tuple[str, Tuple[int, ...]], float] = {}
    unused = 0
    for log_prob, expr in proposals:
        parts: Any = None
        lead = ""
        if kind == "trajectory":
            split = split_potential(expr)
            parts = split[1] if split else None
        else:
            law = equation_structure(expr)
            if law:
                lead = {FIELD_TERMS[n][0]: n for n in LEADS}[law[0]]
                parts = law[1]
        if not parts or any(t not in known for t in parts):
            unused += 1
            continue
        key = (lead, tuple(sorted(known[t] for t in parts)))
        out[key] = out.get(key, 0.0) + math.exp(min(log_prob, 0.0))
    return out, unused


def orthogonalize(columns: Any, target: Any) -> Tuple[Any, Any, Any]:
    """Least squares by modified Gram-Schmidt for many lanes.

    columns (lanes, k, n), target (n,) or (lanes, n). Returns (coefficients (lanes, k), residual target - fit (lanes, n), usable (lanes,)).
    A lane whose columns are dependent to seven digits is not usable.
    """
    lanes, k, n = columns.shape
    q = np.array(columns, dtype=float)
    r = np.zeros((lanes, k, k))
    ok = np.isfinite(q).all((1, 2))
    q[~ok] = 0.0
    for j in range(k):
        before = np.sqrt((q[:, j] * q[:, j]).sum(1))
        for i in range(j):
            r[:, i, j] = (q[:, i] * q[:, j]).sum(1)
            q[:, j] -= r[:, i, j, None] * q[:, i]
        norm = np.sqrt((q[:, j] * q[:, j]).sum(1))
        fine = norm > 1e-7 * before
        ok &= fine
        r[:, j, j] = np.where(fine, norm, 1.0)
        q[:, j] = np.where(fine[:, None], q[:, j] / r[:, j, j, None], 0.0)
    residual = np.array(np.broadcast_to(target, (lanes, n)))
    z = np.zeros((lanes, k))
    for j in range(k):
        z[:, j] = (q[:, j] * residual).sum(1)
        residual -= z[:, j, None] * q[:, j]
    for j in range(k - 1, -1, -1):
        for i in range(j + 1, k):
            z[:, j] -= r[:, j, i] * z[:, i]
        z[:, j] /= r[:, j, j]
    return z, residual, ok


# Fields ---------------------------------------------------------------------


def _test_functions(count: int, step: float, order: int) -> Any:
    """(centres, points) samples of the derivative of (1 - s^2)^6; half-width 14 points, centres 4 points apart."""
    from cartesian_ai.identification import BUMP_HALF_WIDTH, BUMP_STRIDE, _bump

    m = BUMP_HALF_WIDTH
    centres = range(m, count - m, BUMP_STRIDE)
    out = np.zeros((len(centres), count))
    for row, c in enumerate(centres):
        out[row, c - m : c + m + 1] = _bump(order, m)
    return out * (-1.0) ** order / (m * step) ** order


def weak_columns(problem: Problem, names: Sequence[str]) -> Dict[str, Any]:
    u = problem.field
    nt, nx = u.shape
    if min(nt, nx) < 33:
        raise ValueError("a field needs at least 33 values in each direction")
    out = {}
    for name in names:
        _, factor, n, a, b = FIELD_TERMS[name]
        grid = np.ones_like(u) if n == 0 else _power(u, n) if n > 1 else u
        out[name] = factor * (_test_functions(nt, problem.dt, b) @ grid @ _test_functions(nx, problem.dx, a).T).ravel()
    return out


def _rank_field(problem: Problem, data: LinearKind, proposals: Proposals, w: float, keep: int, rule: Rule,
                cache: Optional[Dict[Any, Any]] = None) -> Result:
    proposed, unused = proposed_terms("field", data, proposals)
    fits = {} if cache is None else cache
    if "columns" not in fits:
        fits["columns"] = weak_columns(problem, list(data.terms) + [n for n in LEADS if n not in data.terms])
    columns = fits["columns"]
    found = []
    entries = linear_entries(data, LEADS, rule.unseen, proposed)
    for e in entries:
        y, names = columns[e.lead], [data.terms[j] for j in e.columns]
        n, key = len(y), (e.lead, e.columns)
        if key not in fits:
            c, r, ok = orthogonalize(np.stack([columns[t] for t in names])[None], y)
            total = float(((y - y.mean()) ** 2).sum())
            fits[key] = (c, float((r[0] * r[0]).sum()) / total) if ok[0] and total > 0.0 else None
        log_prior = _log_prior(e.prior, e.q, w)
        if fits[key] is None or log_prior == -math.inf:
            continue
        c, misfit = fits[key]
        j = n * math.log(max(misfit, FIELD_FLOOR)) + rule.kappa * math.log(n) * len(names) - 2.0 * rule.lam * log_prior
        constants = [float(v) for v in c[0]]
        law = build_equation(FIELD_TERMS[e.lead][0], [FIELD_TERMS[t][0] for t in names], constants)
        found.append(Ranked(f"{e.lead} = " + " + ".join(names), e.origin, j, misfit, log_prior, constants, law, e.q > 0.0, 1.0 - misfit))
    return _finish("field", found, len(entries), unused, keep)


# Trajectories ---------------------------------------------------------------


def time_steps(t: Any) -> Any:
    """Differences of the times; equal ones if the times are equidistant up to rounding."""
    n = len(t) - 1
    step = float(t[-1] - t[0]) / n
    if not step > 0.0 or not (np.diff(t) > 0.0).all():
        raise ValueError("the times have to increase")
    if np.abs(t - t[0] - step * np.arange(n + 1)).max() <= 1e-3 * step:
        return np.full(n, step)
    return np.diff(t)


def integrate(names: Sequence[str], theta: Any, steps: Any, count: int) -> Tuple[Any, Any, Any, Any]:
    """q and p at the first `count` times and their derivatives by q(0), p(0) and the constants, with the scheme of Yoshida."""
    lanes, size = theta.shape
    c = theta[:, 2:]
    q, p = theta[:, 0].copy(), theta[:, 1].copy()
    dq, dp = np.zeros((lanes, size)), np.zeros((lanes, size))
    dq[:, 0] = dp[:, 1] = 1.0
    out = np.empty((lanes, count)), np.empty((lanes, count)), np.empty((lanes, count, size)), np.empty((lanes, count, size))
    slopes, curvatures = np.empty((lanes, size - 2)), np.empty((lanes, size - 2))
    for i in range(count):
        if i:
            h = steps[i - 1] / SUBSTEPS
            for _ in range(SUBSTEPS):
                for a, b in zip(_YOSHIDA_C, _YOSHIDA_D):
                    q += a * h * p
                    dq += a * h * dp
                    if b != 0.0:
                        for j, name in enumerate(names):
                            _, slopes[:, j], curvatures[:, j] = potential_term(name, q)
                        p -= b * h * (c * slopes).sum(1)
                        dp -= b * h * (c * curvatures).sum(1)[:, None] * dq
                        dp[:, 2:] -= b * h * slopes
        out[0][:, i], out[1][:, i], out[2][:, i], out[3][:, i] = q, p, dq, dp
    return out


class _State(NamedTuple):
    deviance: Any
    normal: Any
    gradient: Any
    worst: Any  # larger mean squared residual of q and p


def _evaluate(names: Sequence[str], theta: Any, pts: Any, steps: Any, count: int, free: Any, rounding: float) -> _State:
    with np.errstate(all="ignore"):
        q, p, dq, dp = integrate(names, theta, steps, count)
        deviance, normal, gradient, worst = 0.0, 0.0, 0.0, 0.0
        for value, slope, column in ((q, dq, 1), (p, dp, 2)):
            r = value - pts[None, :count, column]
            square = (r * r).mean(1)
            variance = square + rounding ** 2
            j = slope * free[:, None, :]
            deviance = deviance + count * np.log(variance)
            normal = normal + j.transpose(0, 2, 1) @ j / variance[:, None, None]
            gradient = gradient + (j.transpose(0, 2, 1) @ r[:, :, None])[:, :, 0] / variance[:, None]
            worst = np.maximum(worst, square)
        ok = np.isfinite(deviance) & np.isfinite(normal).all((1, 2)) & np.isfinite(gradient).all(1)
    return _State(np.where(ok, deviance, np.inf), np.where(ok[:, None, None], normal, 0.0), np.where(ok[:, None], gradient, 0.0), worst)


class Fit(NamedTuple):
    start: Any  # q(0), p(0)
    constants: Any
    deviance: float
    covariance: Any
    log_volume: float
    misfit: float


def fit_trajectories(names: Sequence[str], columns: Sequence[Tuple[int, ...]], pts: Any, rounding: float) -> List[Optional[Fit]]:
    """Maximum likelihood fit of every potential, started from the regression p^2/2 = E - V(q)."""
    steps = time_steps(pts[:, 0])
    q, y = pts[:, 1], 0.5 * pts[:, 2] ** 2
    with np.errstate(all="ignore"):
        values = [potential_term(name, q)[0] for name in names]
    one_sign = (q > 0.0).all() or (q < 0.0).all()
    size = 2 + len(names)
    theta, free, used = [], [], []
    for i, cols in enumerate(columns):
        if not one_sign and any(names[j] in SINGULAR_TERMS for j in cols):
            continue
        start, _, ok = orthogonalize(np.stack([np.ones(len(q))] + [-values[j] for j in cols])[None], y)
        if not ok[0]:
            continue
        row, mask = np.zeros(size), np.zeros(size)
        row[:2], mask[:2] = pts[0, 1:], 1.0
        for j, c in zip(cols, start[0, 1:]):
            row[2 + j], mask[2 + j] = c, 1.0
        theta.append(row)
        free.append(mask)
        used.append(i)
    out: List[Optional[Fit]] = [None] * len(columns)
    if not used:
        return out
    theta, free = np.array(theta), np.array(free)
    fixed = np.eye(size)[None] * (1.0 - free)[:, None, :]
    state = None
    for share in STAGES:
        count = max(4, int(math.ceil(share * len(pts))))
        state = _State(*(np.array(a) for a in _evaluate(names, theta, pts, steps, count, free, rounding)))
        damping, stalled = np.full(len(theta), 1e-3), np.zeros(len(theta), dtype=int)
        active = np.isfinite(state.deviance)
        for _ in range(TRAJECTORY_ITERATIONS):
            i = np.flatnonzero(active)
            if not len(i):
                break
            diagonal = np.einsum("bjj->bj", state.normal[i])
            damped = state.normal[i] + fixed[i] + np.eye(size)[None] * (damping[i, None] * (diagonal + 1e-12))[:, None, :]
            step = np.linalg.solve(damped, -state.gradient[i][:, :, None])[:, :, 0]
            new = _evaluate(names, theta[i] + step, pts, steps, count, free[i], rounding)
            better = new.deviance < state.deviance[i]
            gain = np.where(better, state.deviance[i] - np.where(better, new.deviance, 0.0), 0.0)
            j = i[better]
            theta[j] += step[better]
            for old, fresh in zip(state, new):
                old[j] = fresh[better]
            damping[i] = np.where(better, np.maximum(damping[i] * 0.1, 1e-10), damping[i] * 10.0)
            stalled[i] = np.where(gain > 1e-4, 0, stalled[i] + 1)
            active[i] = (stalled[i] < 3) & (damping[i] < 1e8)
    assert state is not None
    for lane, i in enumerate(used):
        cols = columns[i]
        if not math.isfinite(state.deviance[lane]):
            continue
        inside = [0, 1] + [2 + j for j in cols]
        normal = state.normal[lane][np.ix_(inside, inside)]
        scale = np.sqrt(np.diag(normal))
        try:
            factor = np.linalg.cholesky(normal / np.outer(scale, scale))
        except np.linalg.LinAlgError:
            continue
        inverse = np.linalg.solve(factor, np.eye(len(inside)))
        cov = inverse.T @ inverse / np.outer(scale, scale)
        volume = -float(np.log(np.diag(factor)).sum()) - float(np.log(scale).sum())
        out[i] = Fit(theta[lane, :2].copy(), theta[lane, [2 + j for j in cols]].copy(), float(state.deviance[lane]), cov[2:, 2:], volume,
                     math.sqrt(float(state.worst[lane])))
    return out


def log_mixture(x: Any, centres: Any, covariance: Any) -> float:
    """ln of the mean over the centres of the normal density of x; -inf if the covariance is not positive."""
    try:
        factor = np.linalg.cholesky(covariance)
    except np.linalg.LinAlgError:
        return -math.inf
    z = np.linalg.solve(factor, (x - centres).T)
    e = -0.5 * (z * z).sum(0)
    top = float(e.max())
    return top + math.log(float(np.exp(e - top).mean())) - float(np.log(np.diag(factor)).sum()) - 0.5 * len(x) * math.log(2.0 * math.pi)


def _log_sum(a: float, b: float) -> float:
    top = max(a, b)
    return top if top == -math.inf else top + math.log(math.exp(a - top) + math.exp(b - top))


def _occam(data: LinearKind, e: Entry, fit: Fit) -> float:
    """-2 ln of the integral of likelihood / largest likelihood times the prior of the constants.

    A structure without training records takes the distribution of each of its terms. With the probability OUTSIDE a constant
    comes from the distribution of all terms together: in a new structure a term can have a sign or size that it never has in training.
    """
    if e.density is not None:
        density = log_mixture(fit.constants, e.density.centres, e.density.covariance + fit.covariance)
    else:
        density = 0.0
        for i, j in enumerate(e.columns):
            def of(d: Density, i: int = i) -> float:  # noqa: B023
                return log_mixture(fit.constants[i : i + 1], d.centres, d.covariance + fit.covariance[i : i + 1, i : i + 1])

            every = of(data.densities[-1])
            if j < data.trained:
                own = of(data.densities[j])
                density += _log_sum(math.log(1.0 - OUTSIDE) + own, math.log(OUTSIDE) + every)
            else:
                density += every
    return -2.0 * (density + fit.log_volume + 0.5 * len(e.columns) * math.log(2.0 * math.pi))


def _unexplained(points: Any, names: Sequence[str], fit: Fit, rounding: float) -> Tuple[float, float]:
    """(unexplained share, pattern) of a law: the worse one of q, compared with its variance, and p, compared with its mean square.

    p is compared with rest and not with its mean, because a constant p is a motion. Deviations at the level of rounding count as 0, and
    so do those below NEGLIGIBLE of the variation: in large units they are errors of the integration.
    """
    with np.errstate(all="ignore"):
        q, p, _, _ = integrate(names, np.concatenate([fit.start, fit.constants])[None], time_steps(points[:, 0]), len(points))
    share, pattern = 0.0, 0.0
    for value, column, centre in ((q, 1, points[:, 1].mean()), (p, 2, 0.0)):
        r = value[0] - points[:, column]
        square, total = float((r * r).mean()), float(((points[:, column] - centre) ** 2).mean())
        if not square <= max(10.0 * rounding ** 2, NEGLIGIBLE * total):
            share, pattern = max(share, square / total if total > 0.0 else math.inf), max(pattern, _deviate(r))
    return share, pattern


def _rank_trajectory(problem: Problem, data: LinearKind, proposals: Proposals, w: float, keep: int, rule: Rule,
                     cache: Optional[Dict[Any, Any]] = None) -> Result:
    if len(problem.points) < FEWEST_TIMES:
        raise ValueError(f"a trajectory needs at least {FEWEST_TIMES} points")
    proposed, unused = proposed_terms("trajectory", data, proposals)
    entries = linear_entries(data, ("",), rule.unseen, proposed)
    key = tuple(e.columns for e in entries)
    fits = cache.get(key) if cache is not None else None
    if fits is None:
        fits = fit_trajectories(data.terms, key, problem.points, problem.rounding)
        if cache is not None:
            cache[key] = fits
    found = []
    for e, fit in zip(entries, fits):
        log_prior = _log_prior(e.prior, e.q, w)
        if fit is None or log_prior == -math.inf:
            continue
        j = fit.deviance + rule.kappa * _occam(data, e, fit) - 2.0 * rule.lam * log_prior
        names = [data.terms[i] for i in e.columns]
        constants = [float(v) for v in fit.constants]
        law = build_hamiltonian(constants, [POTENTIAL_TERMS[n] for n in names])
        found.append(Ranked("V = " + " + ".join(names), e.origin, j, fit.misfit, log_prior, constants, law, e.q > 0.0, _start=(names, fit)))
    result = _finish("trajectory", found, len(entries), unused, keep)
    for i, r in enumerate(result.ranked):
        share, pattern = _unexplained(problem.points, *r._start, problem.rounding)
        r.explained, r._start = 1.0 - share, None
        if i == 0:
            result.pattern = pattern
    return result


# ---------------------------------------------------------------------------
# Functions, derivatives, curves and measured points: trees
# ---------------------------------------------------------------------------


def refine(fn: Callable[[Any], Any], starts: Any, scale: Any, enough: float, iterations: int, typical: float = 1.0) -> Tuple[Any, float]:
    """The best end point of `descend`, which stops as soon as one start reaches `enough`.

    Of end points within 0.1 % of the best, or below `enough`, the one with the smallest constants in units of `scale` is taken.
    """
    p, cost = descend(fn, starts, enough, iterations, typical, True)
    best = float(cost.min())
    if not math.isfinite(best):
        return p[0], math.inf
    size = np.where(cost <= max(enough, 1.001 * best), (np.abs(p) / scale).sum(1), np.inf)
    chosen = int(np.argmin(size))
    return p[chosen], float(cost[chosen])


def descend(fn: Callable[[Any], Any], starts: Any, enough: float, iterations: int, typical: float, first_only: bool) -> Tuple[Any, Any]:
    """Levenberg-Marquardt from all starts in step, with central differences. Returns all end points and their sums of squares.

    A start that has reached `enough` rests; with `first_only` the first one ends the search. `typical` is the size below which
    the step of a difference no longer shrinks with the constant.
    """
    p = np.array(starts, dtype=float)
    k = p.shape[1]
    r = np.array(fn(p))
    cost = _squares(r)
    lam, stalled, active = np.full(len(p), 1e-3), np.zeros(len(p), dtype=int), np.isfinite(cost)
    for _ in range(iterations if k else 0):
        i = np.flatnonzero(active & (cost > enough))
        if not len(i) or (first_only and cost.min() <= enough):
            break
        h = 1e-6 * np.maximum(typical, np.abs(p[i]))
        moves = np.eye(k)[None] * h[:, None, :]
        moved = np.concatenate([p[i, None] + moves, p[i, None] - moves], axis=1).reshape(-1, k)
        values = fn(moved).reshape(len(i), 2, k, -1)
        jac = (values[:, 0] - values[:, 1]) / (2.0 * h[:, :, None])
        usable = np.isfinite(jac).all((1, 2))
        jac = np.where(usable[:, None, None], jac, 0.0)
        normal = jac @ jac.transpose(0, 2, 1)
        gradient = (jac @ r[i][:, :, None])[:, :, 0]
        diagonal = np.einsum("bjj->bj", normal)
        damping = lam[i, None] * (diagonal + 1e-9 * diagonal.max(1, keepdims=True) + 1e-300)
        damping = np.where(usable[:, None], damping, 1.0)
        step = np.linalg.solve(normal + np.eye(k)[None] * damping[:, None, :], -gradient[:, :, None])[:, :, 0]
        candidate = p[i] + step
        fresh = fn(candidate)
        new = _squares(fresh)
        better = new < cost[i]
        gain = np.where(better, cost[i] - np.where(better, new, 0.0), 0.0)
        stalled[i] = np.where(gain > 1e-5 * cost[i], 0, stalled[i] + better)  # a refused step raises the damping and is no sign of the end
        j = i[better]
        p[j], r[j], cost[j] = candidate[better], fresh[better], new[better]
        lam[i] = np.where(better, np.maximum(lam[i] * 0.2, 1e-12), lam[i] * 6.0)
        active[i] = usable & (stalled[i] < 3) & (lam[i] < 1e4)
    return p, cost


def _squares(r: Any) -> Any:
    with np.errstate(all="ignore"):
        c = (r * r).sum(1)
    return np.where(np.isfinite(c), c, np.inf)


class _Fitter:
    """The residuals of one problem of a tree kind. `thin`: of measured pairs, SEARCHED of them, spread evenly over their order in x."""

    def __init__(self, problem: Problem, scaled: bool = True, thin: bool = False) -> None:
        self.kind, self.scaled = problem.kind, scaled
        pts, self.sx, self.sy, self.offset = problem.points, 1.0, 1.0, 0.0
        self.rounding, weights = problem.rounding, None
        if self.kind == "measured":
            x = pts[:, 0]
            largest = float(np.abs(x).max())
            if float(np.ptp(x)) < 0.25 * largest:  # for example years: the laws are written in x - x_offset
                self.offset = float(x.mean())
                largest = float(np.abs(x - self.offset).max())
            self.sx, self.sy = largest / 4.0, float(np.abs(pts[:, 1]).max()) / 2.0
            pts = np.stack([(x - self.offset) / (self.sx if scaled else 1.0), pts[:, 1] / self.sy], 1)
            if problem.sigma is not None:
                weights = self.sy / problem.sigma
        order = np.argsort(pts[:, 0], kind="stable") if self.kind != "curve" else np.arange(len(pts))
        if thin and self.kind == "measured" and len(pts) > SEARCHED:
            order = order[(2 * np.arange(SEARCHED) + 1) * len(pts) // (2 * SEARCHED)]
        self.order = order
        self.left_out: Optional[int] = None  # a point that does not count, for the search of a wrong one
        self.x, self.y = pts[order, 0], pts[order, 1]
        self.weights = None if weights is None else weights[order]
        self.n = len(order)  # points that count
        self.floor = FLOOR_FACTOR * self.rounding ** 2
        # Measured pairs: a wave with less than two points per period on average can pass through any few points.
        self.limit = math.pi * (self.n - 1) / float(np.ptp(self.x)) if self.kind == "measured" else math.inf
        if self.kind == "derivative":
            # Gauss-Legendre with 4 nodes between neighbours: the error is far below the rounding of the points.
            nodes, self.quadrature = np.polynomial.legendre.leggauss(4)
            self.half = 0.5 * np.diff(self.x)
            self.inner = (0.5 * (self.x[1:] + self.x[:-1])[:, None] + self.half[:, None] * nodes).ravel()
            self.target = self.y - self.y.mean()
        else:
            self.target = self.y if self.weights is None else self.y * self.weights

    def without(self, point: int) -> "_Fitter":
        """The same problem in the same units, but the point no longer counts."""
        out = copy.copy(self)
        out.left_out, out.n, out.target = point, self.n - 1, self.target.copy()
        out.target[point] = 0.0
        return out

    def columns(self, tree: Tree, c: Any) -> Any:
        """(lanes, terms, points) of the outermost terms."""
        lanes = len(c)
        with np.errstate(all="ignore"):
            if self.kind != "derivative":
                parts = _values(tree.terms, c, self.x, self.y, False)
                out = np.stack([np.broadcast_to(v, (lanes, len(self.x))) for v in parts], 1)
                return out if self.weights is None else out * self.weights
            parts = _values(tree.terms, c, self.inner, None, True)
            f = np.stack([np.broadcast_to(v, (lanes, len(self.inner))) for v in parts], 1)
            steps = (f.reshape(lanes, len(parts), -1, 4) * self.quadrature).sum(3) * self.half
            out = np.concatenate([np.zeros((lanes, len(parts), 1)), np.cumsum(steps, axis=2)], axis=2)
            return out - out.mean(2, keepdims=True)

    def full(self, tree: Tree, inner: Any) -> Any:
        """(lanes, all constants) with zeros for the outermost ones."""
        return np.concatenate([np.zeros((len(inner), tree.outer)), inner], axis=1)

    def solve(self, tree: Tree, inner: Any) -> Tuple[Any, Any]:
        """Best outermost coefficients for given constants inside, and the residuals; for curves of F itself."""
        every = self.full(tree, inner)
        columns = self.columns(tree, every)
        if self.kind == "measured":
            columns = np.where((highest_frequency(tree.terms, every) <= self.limit)[:, None, None], columns, np.nan)
            if self.left_out is not None:
                columns[:, :, self.left_out] = 0.0
        if self.kind == "curve":
            c, r, ok = orthogonalize(-columns[:, 1:], columns[:, 0])
        else:
            c, r, ok = orthogonalize(columns, self.target)
        return c, np.where(ok[:, None], r, np.nan)

    def distances(self, tree: Tree, c: Any) -> Any:
        """F / |grad F| at the points of a curve."""
        with np.errstate(all="ignore"):
            f, fx, fy = _with_slopes(tree.terms, c, self.x, self.y)
            g = np.sqrt(fx * fx + fy * fy)
            return np.broadcast_to(np.where(g > 1e-9, f / g, np.nan), (len(c), self.n))

    def errors(self, tree: Tree, c: Any, cost: float) -> Any:
        """Standard errors of all constants, from the residuals linearized at `c`; infinite if they are not determined."""
        k = len(c)
        h = 1e-6 * np.maximum(1.0, np.abs(c))
        moved = np.concatenate([c[None] + np.diag(h), c[None] - np.diag(h)])
        if self.kind == "curve":
            r = self.distances(tree, moved)
        else:
            r = (self.columns(tree, moved) * moved[:, : tree.outer, None]).sum(1)
        jac = (r[:k] - r[k:]) / (2.0 * h[:, None])
        out = np.full(k, np.inf)
        size = np.sqrt((jac * jac).sum(1))
        if np.isfinite(size).all() and (size > 0.0).all():
            normal = (jac / size[:, None]) @ (jac / size[:, None]).T + 1e-13 * np.eye(k)
            try:
                inverse = np.linalg.solve(np.linalg.cholesky(normal), np.eye(k))
            except np.linalg.LinAlgError:
                return out
            out = np.sqrt((inverse * inverse).sum(0) * max(cost / self.n, self.rounding ** 2)) / size
        return out

    def deviance(self, cost: float) -> float:
        return cost if self.weights is not None else self.n * math.log(max(cost / self.n, self.floor))

    def least_deviance(self) -> float:
        return self.deviance(0.0)

    def residuals(self, tree: Tree, c: Any) -> Any:
        """Deviations from a law with all constants given, in the order of `x`, divided by the uncertainties if there are any."""
        if self.kind == "curve":
            return self.distances(tree, c[None])[0]
        with np.errstate(all="ignore"):
            return self.target - (self.columns(tree, c[None])[0] * c[: tree.outer, None]).sum(0)

    def explained(self, cost: float) -> float:
        """Share of the variation of the points that a law with this sum of squares explains; 1 if it fits them to the rounding."""
        weights = np.ones(self.n) if self.weights is None else self.weights ** 2
        if cost / float(weights.sum()) <= self.floor:
            return 1.0
        total = sum(float((weights * (v - (weights * v).sum() / weights.sum()) ** 2).sum()) for v in ((self.x, self.y) if self.kind == "curve" else (self.y,)))
        return 1.0 - cost / total if total > 0.0 else 0.0

    def fit(self, tree: Tree, starts: Any, start: Any = None) -> Tuple[Any, float]:
        """(all constants, sum of squares). `start`: improve these constants instead of screening the starts."""
        enough = (0.0 if start is not None or self.weights is not None else 0.5 * self.floor * self.n)
        iterations = 60 if start is not None else 25
        if self.kind == "curve":
            fn = lambda c: self.distances(tree, c)  # noqa: E731
            if start is None:
                outer, _ = self.solve(tree, starts)
                every = np.concatenate([outer, starts], axis=1)
                every = self._screened(every, _squares(fn(every)))
                if every is None:
                    return None, math.inf
            else:
                every = start[None]
            return refine(fn, every, np.abs(every).max(0) + 1e-9, enough, iterations)
        projected = lambda inner: self.solve(tree, inner)[1]  # noqa: E731
        if start is None:
            inner = self._screened(starts, _squares(projected(starts)))
            if inner is None:
                return None, math.inf
        else:
            inner = start[None, tree.outer:]
        end, cost = refine(projected, inner, np.abs(starts).max(0, initial=0.0) + 1e-9, enough, iterations, 1.0 if self.scaled else 1e-30)
        if not math.isfinite(cost):
            return None, math.inf
        return np.concatenate([self.solve(tree, end[None])[0][0], end]), cost

    def basins(self, tree: Tree, starts: Any) -> List[Any]:
        """All constants of every refined start that ends at the level of rounding: laws of one structure that fit equally well."""
        enough = 0.5 * self.floor * self.n
        if self.kind == "curve":
            fn = lambda c: self.distances(tree, c)  # noqa: E731
            outer, _ = self.solve(tree, starts)
            rows = np.concatenate([outer, starts], axis=1)
        else:
            fn = lambda inner: self.solve(tree, inner)[1]  # noqa: E731
            rows = starts
        rows = self._screened(rows, _squares(fn(rows)))
        if rows is None:
            return []
        ends, cost = descend(fn, rows, enough, 25, 1.0, False)
        ends = ends[cost <= 2.0 * enough]
        if self.kind != "curve" and len(ends):
            ends = np.concatenate([self.solve(tree, ends)[0], ends], axis=1)
        return list(ends)

    @staticmethod
    def _screened(rows: Any, cost: Any) -> Any:
        order = [int(i) for i in np.argsort(cost, kind="stable")[:REFINED] if math.isfinite(cost[i])]
        return rows[order] if order else None


ROUND = 2e-4  # the points fix a constant to about 1e-5 to 1e-4


def _round_term(s: TreeStructure, constants: Any, errors: Any) -> float:
    """-2 ln of the probability of the last decimals of the constants under the training shares.

    With the share q, a constant is a multiple of 0.01, otherwise it is spread evenly. A constant that the data leave open
    by w has a multiple within its reach with the probability w / 0.005 by chance alone, so the term vanishes for w = 0.005.
    """
    out = 0.0
    for i, (c, q, error) in enumerate(zip(constants, s.round_shares, errors)):
        if q <= 0.0:
            continue
        width = min(max(ROUND, 3.0 * error), 0.005) if error == error else 0.005
        # a sin(b x + c) is -a sin(b x + c + pi)
        values = (c, c - math.pi, c + math.pi) if i in s.tree.phases else (c,)
        near = any(abs(v - math.floor(100.0 * v + 0.5) / 100.0) <= width for v in values)
        out -= 2.0 * math.log(1.0 - q + (q * 0.005 / width if near else 0.0))
    return out


def _least_round_term(s: TreeStructure) -> float:
    return -2.0 * sum(math.log(1.0 - q + q * 0.005 / ROUND) for q in s.round_shares if q > 0.0)


def proposed_trees(data: TreeKind, proposals: Proposals) -> Tuple[Dict[str, Tuple[float, Tree, List[float]]], int]:
    """(structure -> (sum of probabilities, tree, constants of its first proposal), number of proposals without a tree)."""
    out: Dict[str, Tuple[float, Tree, List[float]]] = {}
    unused = 0
    for log_prob, expr in proposals:
        try:
            tree, constants = tree_of(expr, data.equation)
            if not (data.equation or _only_x(tree.terms)) or not all(math.isfinite(c) for c in constants):
                raise ValueError("not a law of this kind")
        except (ValueError, OverflowError, ZeroDivisionError, TypeError):
            unused += 1
            continue
        probability, first, values = out.get(tree.name, (0.0, tree, constants))
        out[tree.name] = (probability + math.exp(min(log_prob, 0.0)), first, values)
    return out, unused


def proposal_lines(kind: str, data: Any, proposals: Proposals) -> List[str]:
    """The proposals for the C++ program: S for a set of terms, T for a tree with constants, U for one that cannot be used."""
    lines = []
    if isinstance(data, LinearKind):
        sets, unused = proposed_terms(kind, data, proposals)
        for (lead, columns), q in sets.items():
            lines.append(f"S {math.log(q)!r} {lead or '-'} {len(columns)} {' '.join(data.terms[j] for j in columns)}")
    else:
        trees, unused = proposed_trees(data, proposals)
        for name, (q, tree, constants) in trees.items():
            words = [name, tree.outer, tree.count, len(tree.phases), *tree.phases, _write_tree(tree.terms), *(repr(float(c)) for c in constants)]
            lines.append(f"T {math.log(q)!r} " + " ".join(map(str, words)))
    return lines + ["U"] * unused


def _factors(rows: int, columns: int) -> Any:
    """Fixed factors between 1/2 and 2 that move the constants of a proposal; the first row is 1."""
    i, j = np.arange(rows)[:, None], np.arange(columns)[None]
    return np.where(i == 0, 1.0, 2.0 ** (2.0 * np.mod(0.5 + i * np.mod((j + 1) * 0.6180339887498949, 1.0) + 0.13 * j, 1.0) - 1.0))


def _rank_tree(problem: Problem, data: TreeKind, structures: Sequence[TreeStructure], proposals: Proposals, w: float, keep: int,
               rule: Rule, cache: Dict[Any, Any], check: bool) -> Result:
    fitter = _Fitter(problem, thin=True)
    benchmark = problem.kind != "measured"
    known = {s.tree.name for s in structures}
    proposed, unused = proposed_trees(data, proposals)
    q = {name: p for name, (p, _, _) in proposed.items()}
    added = []
    for name, (_, tree, constants) in proposed.items():
        if name not in known:
            inner = np.array(constants[tree.outer:])[None]
            starts = inner * _factors(STARTS if inner.shape[1] else 1, inner.shape[1])
            added.append(TreeStructure(tree, 0, "proposal", starts, np.zeros(tree.count)))
    total = sum(s.count for s in data.trained)
    seen = {s.tree.name for s in data.trained}
    near = {s.tree.name for s in structures if s.origin == "terms"}
    far = sum(s.origin == "library" for s in structures)

    def penalty(s: TreeStructure, log_prior: float) -> float:
        return rule.kappa * math.log(fitter.n) * s.tree.free - 2.0 * rule.lam * log_prior

    todo = []
    for s in list(structures) + added:
        name = s.tree.name
        if s.origin == "terms" and name in seen:
            continue
        prior = (1.0 - rule.unseen) * s.count / total if s.count else 0.0
        if name in near:
            prior += SHARE_OF_TERMS * rule.unseen / len(near)
        elif s.origin == "library":
            prior += (1.0 - SHARE_OF_TERMS) * rule.unseen / far
        log_prior = _log_prior(prior, q.get(name, 0.0), w)
        if log_prior == -math.inf:
            continue
        bound = fitter.least_deviance() + penalty(s, log_prior) + (_least_round_term(s) if benchmark else 0.0)
        todo.append((bound, name, s, log_prior))
    todo.sort(key=lambda t: t[:2])

    def judged(s: TreeStructure, log_prior: float, c: Any, cost: float) -> Ranked:
        j = fitter.deviance(cost) + penalty(s, log_prior)
        if benchmark and cost / fitter.n <= 10.0 * fitter.rounding ** 2:
            j += _round_term(s, c, fitter.errors(s.tree, c, cost))
        misfit = math.sqrt(cost / fitter.n) if fitter.weights is None else math.sqrt(cost / float((fitter.weights ** 2).sum()))
        return Ranked(s.tree.name, s.origin, j, misfit * fitter.sy, log_prior, [], Const(0.0), s.tree.name in q, _start=(s, log_prior, c, cost))

    found: List[Ranked] = []
    best, fitted = math.inf, 0
    for bound, _, s, log_prior in todo:
        if bound > best + PRUNE:
            break
        if s.tree.count >= fitter.n - 1:
            continue
        fitted += 1
        if s.tree.name not in cache:
            cache[s.tree.name] = fitter.fit(s.tree, s.starts)
        c, cost = cache[s.tree.name]
        if c is None or not math.isfinite(cost):
            continue
        found.append(judged(s, log_prior, c, cost))
        best = min(best, found[-1].j)
    simple = found[:SUSPECTED]
    found.sort(key=lambda r: (r.j, r.structure))
    tried = found[:SUSPECTED] + [r for r in simple if all(r is not o for o in found[:SUSPECTED])]
    suspect = _suspect(fitter, tried) if check and not benchmark else None
    polished = max(POLISHED, keep)
    more = len(found) > polished and found[polished].j - found[0].j < MARGIN
    out = []
    if not benchmark:  # the last fit takes all points and is made in the units of the data
        scale, fitter = fitter.sx, _Fitter(problem, scaled=False)
    for r in found[:polished]:
        s, log_prior, c, _ = r._start
        if not benchmark:
            c = np.array(rescaled(s.tree, c, scale))
        last = ("last", s.tree.name)
        if last not in cache:
            cache[last] = [fitter.fit(s.tree, s.starts, start=v) for v in [c] + (fitter.basins(s.tree, s.starts) if benchmark and s.tree.count > s.tree.outer else [])]
        # Several sets of constants can fit to the level of rounding; the decimals of the constants decide between them.
        made = [(judged(s, log_prior, better, cost), better) for better, cost in cache[last] if better is not None and math.isfinite(cost)]
        if made:
            r, c = min(made, key=lambda m: m[0].j)
        elif not benchmark:
            continue
        r.constants, r.expression = _in_units(s.tree, c, fitter)
        out.append(r)
    out.sort(key=lambda r: (r.j, r.structure))
    if not benchmark:
        out = _different(out, fitter)
    result = _finish(problem.kind, out, fitted, unused, keep, fitter.offset)
    result.more_close = more
    if result.ranked and check:
        _describe(result, fitter)
        if suspect:
            result.suspect = _without_suspect(problem, suspect, scale, fitter)
    for r in out:
        r._start = None
    return result


def _in_units(tree: Tree, c: Any, fitter: _Fitter) -> Tuple[List[float], Expr]:
    constants = [float(v) * fitter.sy if i < tree.outer else float(v) for i, v in enumerate(c)]
    return constants, expression_of(tree, constants)


def _describe(result: Result, fitter: _Fitter) -> None:
    """How well the laws describe the points, for the notice."""
    for r in result.ranked:
        s, _, _, cost = r._start
        r.explained = fitter.explained(cost)
        if fitter.weights is not None:
            r.chi_squared = cost / (fitter.n - s.tree.free)
    s, _, c, cost = result.ranked[0]._start
    if fitter.kind != "measured":
        result.beyond_rounding = cost / fitter.n > 10.0 * fitter.rounding ** 2
        return
    if fitter.weights is not None:
        result.excess = _excess(cost, fitter.n - s.tree.free)
    if result.ranked[0].explained < 1.0:
        result.pattern = _deviate(fitter.residuals(s.tree, c))
    exact = result.ranked[0].explained == 1.0 and fitter.n >= 2 * s.tree.free + 2
    if (fitter.n <= FEW_POINTS or fitter.n < 3 * s.tree.free) and not exact:
        result.few_points = fitter.n


def _suspect(fitter: _Fitter, laws: Sequence[Ranked]) -> Any:
    """(position of a point in the fitter, tree, constants) if a law without its worst point is better than all laws with all points.

    The point is then drawn from an even distribution over the range of y, which costs 2 ln(range), and any of the n points
    could have been the one, which costs 2 ln n. The laws are fitted again from the constants that they have with the point. The right law
    can be far down in the list with the point, so the simplest laws are among `laws`, which begin with the best one.
    """
    n = fitter.n
    if n < FEWEST_FOR_SUSPECT or n == SEARCHED or not laws:
        return None
    price = 2.0 * math.log(float(np.ptp(fitter.y)) or 1.0) + 2.0 * math.log(n) - (1.0 + math.log(2.0 * math.pi))
    best, out = laws[0].j - MARGIN, None
    for r in laws:
        s, log_prior, c, _ = r._start
        if s.tree.count >= n - 2:
            continue
        point = int(np.argmax(np.abs(fitter.residuals(s.tree, c))))
        less = fitter.without(point)
        better, cost = less.fit(s.tree, s.starts, start=c)
        if better is None:
            continue
        # with uncertainties the density of the point under the law is known: ln(2 pi sigma^2) in the place of 1 + ln(2 pi)
        known = 0.0 if fitter.weights is None else 1.0 + 2.0 * math.log(float(fitter.weights[point]))
        j = r.j - fitter.deviance(r._start[3]) + less.deviance(cost) + price + known
        if j < best:
            best, out = j, (point, s, better)
    return out


def _without_suspect(problem: Problem, suspect: Any, scale: float, fitter: _Fitter) -> Optional[Suspect]:
    """The law without the point, fitted in the units of the data; None if it does not describe the other points either."""
    point, s, c = suspect
    less = fitter.without(point)
    better, cost = less.fit(s.tree, s.starts, start=np.array(rescaled(s.tree, c, scale)))
    if better is None or _deviate(np.delete(less.residuals(s.tree, better), point)) > ALARM:
        return None
    if less.weights is not None and _excess(cost, less.n - s.tree.free) > ALARM:
        return None
    index = int(fitter.order[point])
    return Suspect(index, float(problem.points[index, 0]), float(problem.points[index, 1]), s.tree.name, _in_units(s.tree, better, fitter)[1])


SAME = 1e-6  # of the largest |y|


def _different(laws: Sequence[Ranked], fitter: _Fitter) -> List[Ranked]:
    """Without laws that are an earlier one in another notation or with a term that does nothing.

    Two laws are the same here if they agree at the points and half-way between them, as |x| and x do for x > 0, or x and
    x + 1e-9 x^3; or if they have equally many constants and the same misfit to seven digits, as a sine and a shifted cosine have.
    """
    x = _Fitter(Problem("measured", np.stack([fitter.x, fitter.y], 1)), False, True).x if len(fitter.x) > SEARCHED else fitter.x
    grid = np.concatenate([x, 0.5 * (x[1:] + x[:-1])])
    exact = 2.0 * math.sqrt(fitter.floor) * fitter.sy
    out: List[Ranked] = []
    values: List[Any] = []
    for r in laws:
        s, _, c, _ = r._start
        with np.errstate(all="ignore"):
            parts = _values(s.tree.terms, c[None], grid, None, False)
            value = np.broadcast_to(_weighted(s.tree.terms, parts, c[None]), (1, len(grid)))[0]
            same = any(np.abs(value - v).max() <= 2.0 * SAME for v in values)
        same = same or any(r.misfit > exact and len(r.constants) == len(o.constants) and abs(r.misfit - o.misfit) <= 1e-7 * o.misfit for o in out)
        if not same:
            out.append(r)
            values.append(value)
    return out


def _only_x(terms: Any) -> bool:
    return all((base[0] != "y") if len(base) == 1 else _only_x(base[1]) for _, factors in terms for base, _ in factors)
