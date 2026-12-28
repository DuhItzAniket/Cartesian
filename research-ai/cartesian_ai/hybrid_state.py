"""Train the state of the hybrid method: statistics of the training part of the corpora, in one small text file.

    hybrid_state.py --vault-root VAULT --split heldout_eval.json --table table.pkl --out hybrid_state.txt

The scan of the corpora takes a few minutes. It keeps the constants of every training record, by structure, in `--table`,
from which states can be built again in seconds, also with one structure left out (`build_state(table, without=...)`).
`trajectory_list.read_corpus` makes the check that this is the corpus of the registered run; here the training targets are
hashed again and compared with the split. Withheld tiers are counted and otherwise not read.

What the state contains, per kind of record:

  trajectory   terms of the potentials; per structure the number of records and at most CENTRES of its constants with the
               covariance of a kernel density (Scott's rule on all records); the same per term, and for all terms together
  field        terms and, per structure, the number of records
  others       per skeleton the number of records, STARTS constants for the fit, and the share of constants with two decimals;
               the same per term; the combinations of terms

The wider library is written by hand (LIBRARY_*). It was written with the generators of the corpora in view and contains the terms
of the families that the registered run withheld: 1/q and 1/q^2, u_xxx, ln(x^2 + c), the squared sum of a lemniscate. A record of
these families that is solved shows that the search works, not that the library is complete.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import multiprocessing
import pickle
import random
import sys
from itertools import combinations
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

_RESEARCH_AI_ROOT = Path(__file__).resolve().parent.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

import numpy as np  # noqa: E402

from cartesian_ai.canonical import is_equation_record  # noqa: E402
from cartesian_ai.data_factory import Binary, Const, Expr, Unary, Var, parse_prefix_ids  # noqa: E402
from cartesian_ai.hybrid import (  # noqa: E402
    FIELD_TERMS,
    KINDS,
    POTENTIAL_TERMS,
    STARTS,
    Density,
    LinearKind,
    Rule,
    State,
    Tree,
    TreeKind,
    TreeStructure,
    _combination,
    combine,
    tree_of,
    write_state,
)
from cartesian_ai.identification import equation_structure, split_potential  # noqa: E402
from cartesian_ai.scoring import record_kind  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

CENTRES = 256
SEED = "hybrid-state-1"
MAX_ATOMS = 3
MAX_INNER = 3  # constants inside functions, in a combination

#: Rules before tuning; `hybrid_eval.py tune` replaces them.
RULES: Dict[str, Rule] = {k: Rule(1.0 if k == "trajectory" else 3.0, 0.5, 0.3) for k in KINDS}

#: kind -> structure -> (example, constants (records, k)); a structure is a name that `structure_key` gives
Table = Dict[str, Dict[str, Tuple[Any, Any]]]

# ---------------------------------------------------------------------------
# The wider library
# ---------------------------------------------------------------------------

LIBRARY_POTENTIAL = ("q", "q^2", "q^3", "q^4", "cos(q)", "sin(q)", "1/q", "1/q^2")
LIBRARY_FIELD = ("u", "u^2", "u^3", "u_x", "u_xx", "u_xxx", "u*u_x", "u^2*u_x", "u_xxxx", "u_t", "1")

#: name -> range of each constant inside, for x and y in [-4, 4]; "log" draws the size uniformly in its logarithm and the sign at random
_FREQUENCY, _PHASE, _RATE, _SHAPE = ("lin", 0.2, 4.0), ("lin", -math.pi, math.pi), ("log", 0.05, 3.0), ("lin", 0.1, 8.0)
_PLACE = ("lin", -6.0, 6.0)
LIBRARY_FUNCTION: Tuple[Tuple[str, Tuple[Any, ...]], ...] = (
    ("1", ()), ("x", ()), ("x^2", ()), ("x^3", ()), ("x^4", ()), ("|x|", ()), ("1/x", ()), ("1/x^2", ()), ("sqrt(x)", ()), ("ln(x)", ()),
    ("sin(a*x)", (_FREQUENCY,)), ("cos(a*x)", (_FREQUENCY,)), ("sin(a*x+b)", (_FREQUENCY, _PHASE)), ("x*sin(a*x)", (_FREQUENCY,)),
    ("exp(a*x)", (_RATE,)), ("exp(a*x^2)", (("lin", -2.0, -0.05),)), ("x*exp(a*x)", (_RATE,)),
    ("exp(a*|x|)*sin(b*x)", (("lin", -1.5, -0.05), _FREQUENCY)), ("exp(a*x)*sin(b*x)", (_RATE, _FREQUENCY)),
    ("1/(x^2+a)", (_SHAPE,)), ("1/(x+a)", (_PLACE,)), ("ln(x^2+a)", (_SHAPE,)), ("ln(x+a)", (("lin", -4.0, 8.0),)),
    ("sqrt(x^2+a)", (_SHAPE,)), ("sqrt(x+a)", (("lin", -4.0, 8.0),)), ("exp(a*ln(x))", (("lin", -3.0, 3.0),)),
    ("1/(1+exp(a*x+b))", (("log", 0.3, 4.0), _PLACE)),
)
#: Measured pairs: two more, saturation and the exponential of an inverse, as of a temperature, and waves with more periods.
_WAVE = ("lin", 0.2, 16.0)
LIBRARY_MEASURED = tuple((name, tuple(_WAVE if r is _FREQUENCY else r for r in ranges)) for name, ranges in LIBRARY_FUNCTION) + (
    ("x/(x+a)", (("lin", 0.05, 8.0),)), ("exp(a/x)", (("lin", -8.0, 4.0),)))
#: the derivatives of these functions
LIBRARY_DERIVATIVE: Tuple[Tuple[str, Tuple[Any, ...]], ...] = (
    ("1", ()), ("x", ()), ("x^2", ()), ("x^3", ()), ("1/x", ()), ("1/x^2", ()),
    ("sin(a*x)", (_FREQUENCY,)), ("cos(a*x)", (_FREQUENCY,)), ("cos(a*x+b)", (_FREQUENCY, _PHASE)), ("x*cos(a*x)", (_FREQUENCY,)),
    ("exp(a*x)", (_RATE,)), ("x*exp(a*x)", (_RATE,)), ("x*exp(a*x^2)", (("lin", -2.0, -0.05),)),
    ("x/(x^2+a)", (_SHAPE,)), ("x/(x^2+a)^2", (_SHAPE,)), ("1/(x+a)", (_PLACE,)), ("1/(x+a)^2", (_PLACE,)),
    ("x/sqrt(x^2+a)", (_SHAPE,)), ("1/sqrt(x+a)", (("lin", -4.0, 8.0),)), ("exp(a*ln(x))", (("lin", -3.0, 2.0),)),
)
LIBRARY_CURVE: Tuple[Tuple[str, Tuple[Any, ...]], ...] = (
    ("1", ()), ("x", ()), ("y", ()), ("x^2", ()), ("y^2", ()), ("x*y", ()), ("x^3", ()), ("(x^2+a*y^2)^2", (("lin", 0.3, 3.0),)),
    ("x^4", ()), ("y^4", ()), ("x^2*y^2", ()), ("sin(a*x)", (_FREQUENCY,)), ("cos(a*x)", (_FREQUENCY,)), ("sin(a*y)", (_FREQUENCY,)),
    ("cos(a*y)", (_FREQUENCY,)), ("exp(a*x)", (_RATE,)),
)
_POLYNOMIAL_CURVE = 8  # the first terms of the list; up to 3 of them are combined, of all terms up to 2

_X, _Y = Var("x"), Var("y")


def _library_term(name: str, c: Sequence[float]) -> Expr:
    """Expression of a library term with the given constants."""
    k = [Const(float(v)) for v in c]
    v = _Y if "y" in name and "x" not in name.replace("exp", "") else _X
    mul, add, div = (lambda a, b: Binary("*", a, b)), (lambda a, b: Binary("+", a, b)), (lambda a, b: Binary("/", a, b))
    power = lambda e, n: Binary("^", e, Const(float(n)))  # noqa: E731
    one, square = Const(1.0), Unary("sq", _X)
    simple = {
        "1": one, "x": _X, "y": _Y, "x^2": square, "y^2": Unary("sq", _Y), "x^3": power(_X, 3), "x^4": power(_X, 4), "y^4": power(_Y, 4),
        "|x|": Unary("abs", _X), "1/x": div(one, _X), "1/x^2": div(one, square), "sqrt(x)": Unary("sqrt", _X), "ln(x)": Unary("ln", _X),
        "x*y": mul(_X, _Y), "x^2*y^2": mul(square, Unary("sq", _Y)),
    }
    if name in simple:
        return simple[name]
    a = k[0]
    shifted, bell = add(_X, a), add(square, a)
    made = {
        "sin(a*x)": lambda: Unary("sin", mul(a, v)), "cos(a*x)": lambda: Unary("cos", mul(a, v)),
        "sin(a*y)": lambda: Unary("sin", mul(a, _Y)), "cos(a*y)": lambda: Unary("cos", mul(a, _Y)),
        "sin(a*x+b)": lambda: Unary("sin", add(mul(a, _X), k[1])), "cos(a*x+b)": lambda: Unary("cos", add(mul(a, _X), k[1])),
        "x*sin(a*x)": lambda: mul(_X, Unary("sin", mul(a, _X))), "x*cos(a*x)": lambda: mul(_X, Unary("cos", mul(a, _X))),
        "exp(a*x)": lambda: Unary("exp", mul(a, _X)), "exp(a*x^2)": lambda: Unary("exp", mul(a, square)),
        "x*exp(a*x)": lambda: mul(_X, Unary("exp", mul(a, _X))), "x*exp(a*x^2)": lambda: mul(_X, Unary("exp", mul(a, square))),
        "exp(a*|x|)*sin(b*x)": lambda: mul(Unary("exp", mul(a, Unary("abs", _X))), Unary("sin", mul(k[1], _X))),
        "exp(a*x)*sin(b*x)": lambda: mul(Unary("exp", mul(a, _X)), Unary("sin", mul(k[1], _X))),
        "1/(x^2+a)": lambda: div(one, bell), "1/(x+a)": lambda: div(one, shifted), "1/(x+a)^2": lambda: div(one, power(shifted, 2)),
        "x/(x+a)": lambda: div(_X, shifted), "exp(a/x)": lambda: Unary("exp", div(a, _X)),
        "x/(x^2+a)": lambda: div(_X, bell), "x/(x^2+a)^2": lambda: div(_X, power(bell, 2)),
        "ln(x^2+a)": lambda: Unary("ln", bell), "ln(x+a)": lambda: Unary("ln", shifted),
        "sqrt(x^2+a)": lambda: Unary("sqrt", bell), "sqrt(x+a)": lambda: Unary("sqrt", shifted),
        "x/sqrt(x^2+a)": lambda: div(_X, Unary("sqrt", bell)), "1/sqrt(x+a)": lambda: div(one, Unary("sqrt", shifted)),
        "exp(a*ln(x))": lambda: Unary("exp", mul(a, Unary("ln", _X))),
        "1/(1+exp(a*x+b))": lambda: div(one, add(one, Unary("exp", add(mul(a, _X), k[1])))),
        "(x^2+a*y^2)^2": lambda: power(add(square, mul(a, Unary("sq", _Y))), 2),
    }
    return made[name]()


def _draw(ranges: Sequence[Any], rng: random.Random) -> List[float]:
    out = []
    for how, lo, hi in ranges:
        if how == "lin":
            out.append(rng.uniform(lo, hi))
        else:
            out.append(math.exp(rng.uniform(math.log(lo), math.log(hi))) * rng.choice((-1.0, 1.0)))
    return out


def _even_draws(ranges: Sequence[Any], rng: random.Random) -> List[List[float]]:
    """STARTS draws of which each constant has one in each of STARTS equal parts of its range."""
    columns = []
    for how, lo, hi in ranges:
        order = [(i + rng.random()) / STARTS for i in range(STARTS)]
        rng.shuffle(order)
        columns.append([lo + (hi - lo) * u if how == "lin" else math.exp(math.log(lo) + math.log(hi / lo) * u) * rng.choice((-1.0, 1.0)) for u in order])
    return [list(row) for row in zip(*columns)]


def library_atom(name: str, ranges: Sequence[Any], equation: bool, even: bool = False) -> TreeStructure:
    rng = random.Random(f"{SEED}:{name}")
    rows, tree = [], None
    even_draws = _even_draws(ranges, rng) if even and ranges else None
    for i in range(STARTS if ranges else 1):
        tree, constants = tree_of(_library_term(name, even_draws[i] if even_draws else _draw(ranges, rng)), equation, units=True)
        rows.append(constants[tree.outer:])
    assert tree is not None
    return TreeStructure(tree, 0, "library", np.array(rows).reshape(len(rows), -1), np.zeros(tree.count))


# ---------------------------------------------------------------------------
# From records to the table
# ---------------------------------------------------------------------------


def structure_key(kind: str, expr: Expr) -> Tuple[str, Any, List[float]]:
    """(name of the structure, example that rebuilds it, constants)."""
    if kind == "trajectory":
        split = split_potential(expr)
        names = {e: n for n, e in POTENTIAL_TERMS.items()}
        if split is None or any(t not in names for t in split[1]):
            raise ValueError("the potential has a term that the engine does not know")
        order = list(POTENTIAL_TERMS)
        pairs = sorted((order.index(names[t]), c) for c, t in zip(*split))
        terms = tuple(order[j] for j, _ in pairs)
        return "+".join(terms), ("", terms), [c for _, c in pairs]
    if kind == "field":
        law = equation_structure(expr)
        names = {m: n for n, (m, *_) in FIELD_TERMS.items()}
        if law is None or any(m not in names for m in law[1]):
            raise ValueError("the equation has a term that the engine does not know")
        order = list(FIELD_TERMS)
        pairs = sorted((order.index(names[m]), c) for m, c in zip(law[1], law[2]))
        terms = tuple(order[j] for j, _ in pairs)
        lead = names[law[0]]
        return lead + "=" + "+".join(terms), (lead, terms), [c for _, c in pairs]
    tree, constants = tree_of(expr, kind == "curve")
    return tree.name, tree, constants


def table_of_records(records: Iterable[Dict[str, Any]], tok: CartesianMathTokenizer) -> Table:
    """The table of a few records, all of them taken as training records; for tests and for own corpora."""
    collected: Dict[str, Dict[str, Tuple[Any, List[List[float]]]]] = {}
    for rec in records:
        kind = record_kind(rec)
        key, example, constants = structure_key(kind, parse_prefix_ids(rec["token_ids"], tok))
        collected.setdefault(kind, {}).setdefault(key, (example, []))[1].append(constants)
    return _arrays(collected)


def _arrays(collected: Dict[str, Dict[str, Tuple[Any, List[List[float]]]]]) -> Table:
    return {kind: {key: (example, np.array(rows).reshape(len(rows), -1)) for key, (example, rows) in sorted(d.items())} for kind, d in collected.items()}


def _scan(job: Tuple[Path, Dict[str, Any]]) -> List[Tuple[str, int, bytes, Any]]:
    from cartesian_ai.splits import TRAIN, SplitConfig, _input_hash, place_record

    path, config = job
    cfg, tok, out = SplitConfig.from_dict(config), CartesianMathTokenizer(), []
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            rec = json.loads(line)
            place = place_record(rec, cfg, tok)
            law = None
            if place.tier == TRAIN:
                kind = record_kind(rec)
                law = (kind, *structure_key(kind, parse_prefix_ids(rec["token_ids"], tok)))
                assert (kind == "curve") == (is_equation_record(rec) and kind != "field")
            out.append((place.tier, place.target_hash, _input_hash(rec) if law else b"", law))
    return out


def read_table(vault_root: Optional[str], split: Dict[str, Any], workers: int = 1) -> Tuple[Table, str, List[int]]:
    """(constants of the training records, hash of the training targets, target hashes of all records of the corpora)."""
    from cartesian_ai.drive_vault import CartesianVault
    from cartesian_ai.splits import pack_hashes

    collected: Dict[str, Dict[str, Tuple[Any, List[List[float]]]]] = {}
    seen, targets, trained = set(), set(), set()
    jobs = []
    for name in split["dataset_ids"]:
        d = CartesianVault(root=vault_root).root / "datasets" / name
        jobs += [(d / s["filename"], split["config"]) for s in json.loads((d / "manifest.json").read_text(encoding="utf-8"))["shards"]]
    with multiprocessing.get_context("spawn").Pool(workers) as pool:
        for part in pool.imap(_scan, jobs):
            for _, target, content, law in part:
                targets.add(target)
                if law is None:
                    continue
                trained.add(target)
                if (target, content) in seen:  # as in splits.split_records
                    continue
                seen.add((target, content))
                kind, key, example, constants = law
                collected.setdefault(kind, {}).setdefault(key, (example, []))[1].append(constants)
    digest = hashlib.sha256(pack_hashes(trained)).hexdigest()
    if digest != split["train_targets_sha256"]:
        raise RuntimeError("this is not the corpus of the run: the training targets differ")
    return _arrays(collected), digest, sorted(targets)


# ---------------------------------------------------------------------------
# From the table to the state
# ---------------------------------------------------------------------------


def _sample(values: Any, most: int, name: str) -> Any:
    if len(values) <= most:
        return values
    return values[sorted(random.Random(f"{SEED}:{name}").sample(range(len(values)), most))]


def _density(values: Any, name: str) -> Density:
    """Kernel density with the bandwidth of Scott's rule for all records and at most CENTRES of them as centres."""
    m, k = values.shape
    centred = values - values.mean(0)
    covariance = m ** (-2.0 / (k + 4)) * (centred.T @ centred / max(m - 1, 1)) + 1e-12 * np.eye(k)
    if k == 1 and m > CENTRES:
        return Density(np.quantile(values[:, 0], (np.arange(CENTRES) + 0.5) / CENTRES)[:, None], covariance)
    return Density(_sample(values, CENTRES, name), covariance)


def _linear_kind(kind: str, rows: Dict[str, Tuple[Any, Any]], rule: Rule) -> LinearKind:
    catalogue = list(POTENTIAL_TERMS if kind == "trajectory" else FIELD_TERMS)
    library = LIBRARY_POTENTIAL if kind == "trajectory" else LIBRARY_FIELD
    used = {t for (_, terms), _ in rows.values() for t in terms}
    trained = [t for t in catalogue if t in used]
    terms = trained + [t for t in library if t not in used]
    structures, by_term = [], {t: [] for t in trained}
    for key, ((lead, names), constants) in rows.items():
        order = sorted(range(len(names)), key=lambda i: terms.index(names[i]))
        columns = tuple(terms.index(names[i]) for i in order)
        for i, name in enumerate(names):
            by_term[name].append(constants[:, i])
        structures.append((lead, columns, len(constants), _density(constants[:, order], key) if kind == "trajectory" else None))
    densities = []
    if kind == "trajectory":
        densities = [_density(np.concatenate(by_term[t])[:, None], t) for t in trained]
        densities.append(_density(np.concatenate([c for t in trained for c in by_term[t]])[:, None], "all"))
    return LinearKind(rule, terms, len(trained), sorted(structures, key=lambda s: (s[0], s[1])), densities)


def _round_share(values: Any) -> Any:
    """Share of multiples of 0.01; never 0 or 1."""
    return ((np.abs(values - np.round(values, 2)) < 1e-8).sum(0) + 0.5) / (len(values) + 1.0)


def _one_term(tree: Tree, i: int, equation: bool) -> Tuple[Tree, List[int]]:
    """The i-th outermost term as a tree of its own, and the places of its constants in the whole tree."""
    index, factors = tree.terms[i]
    places: List[int] = []

    def visit(parts: Any) -> None:
        for base, _ in parts:
            if len(base) == 2:
                for j, inner in base[1]:
                    if j >= 0:
                        places.append(j)
                    visit(inner)

    visit(factors)
    lead = 0 if equation else 1
    new = {j: lead + n for n, j in enumerate(places)}

    def moved(parts: Any) -> Any:
        return tuple(((b if len(b) == 1 else (b[0], tuple((new.get(j, -1), moved(inner)) for j, inner in b[1]))), n) for b, n in parts)

    part = Tree(((0 if not equation else -1, moved(factors)),), lead, lead + len(places), tuple(new[p] for p in tree.phases if p in new), "")
    return Tree(part.terms, part.outer, part.count, part.phases, combine([part], equation).name), ([] if equation else [index]) + places


def _tree_kind(kind: str, rows: Dict[str, Tuple[Any, Any]], rule: Rule) -> TreeKind:
    equation = kind == "curve"
    trained, parts, made_of = [], {}, {}
    for key, (tree, constants) in rows.items():
        trained.append(TreeStructure(tree, len(constants), "training", _sample(constants, STARTS, key)[:, tree.outer:] if tree.count > tree.outer
                                     else np.zeros((1, 0)), _round_share(constants)))
        for i in range(len(tree.terms)):
            atom, places = _one_term(tree, i, equation)
            parts.setdefault(atom.name, (atom, []))[1].append(constants[:, places])
            made_of.setdefault(key, []).append(atom.name)
    atoms, index = [], {}
    for name in sorted(parts):
        atom, tables = parts[name]
        values = np.concatenate(tables)
        starts = np.zeros((1, 0))
        if atom.count > atom.outer:
            starts = values[random.Random(f"{SEED}:{name}").choices(range(len(values)), k=STARTS)][:, atom.outer:]
        index[name] = len(atoms)
        atoms.append(TreeStructure(atom, len(values), "training", starts, _round_share(values)))
    names = {s.tree.name for s in trained}
    constant = index.get("C")

    def add(sets: Iterable[Tuple[int, ...]], known: set) -> List[Tuple[str, Tuple[int, ...]]]:
        out = []
        for s in sets:
            s = tuple(sorted(s, key=lambda j: (j == constant, atoms[j].tree.name)))
            # measured data can be constant; the functions, derivatives and curves of the corpora never are
            if (all(j == constant for j in s) and kind != "measured") or sum(atoms[j].tree.count - atoms[j].tree.outer for j in s) > MAX_INNER:
                continue
            name = combine([atoms[j].tree for j in s], equation).name
            if name not in known:
                known.add(name)
                out.append((name, s))
        return out

    # The structures of training stay among the combinations of terms, so that each combination has the same share.
    near_names: set = set()
    near = add((s for k in range(1, MAX_ATOMS + 1) for s in combinations(range(len(atoms)), k)), near_names)
    wide = []
    for name, ranges in {"function": LIBRARY_FUNCTION, "measured": LIBRARY_MEASURED, "derivative": LIBRARY_DERIVATIVE, "curve": LIBRARY_CURVE}[kind]:
        atom = library_atom(name, ranges, equation, even=kind == "measured")
        if kind == "measured" and atom.tree.name in index and atom.starts.shape[1]:
            # the training constants belong to the window of the corpora; measured waves can have more periods
            old = atoms[index[atom.tree.name]]
            if atom.starts.shape[1] == old.starts.shape[1]:
                old.starts = atom.starts
        if atom.tree.name not in index:
            index[atom.tree.name] = len(atoms)
            atoms.append(atom)
        wide.append(index[atom.tree.name])
    if kind == "measured":
        for s in trained:
            s.starts = _combination(s.tree.name, [atoms[index[a]] for a in made_of[s.tree.name]], "training", equation).starts
    constant = index["C"]
    pairs = [s for k in (1, 2) for s in combinations(wide[1:], k)]
    if equation:
        pairs += list(combinations(wide[1:_POLYNOMIAL_CURVE], 3))
    far = add((t for s in pairs for t in (s, s + (constant,))), names | near_names)
    return TreeKind(rule, atoms, sorted(trained, key=lambda s: s.tree.name), near, far, equation)


def build_state(table: Table, source: str, rules: Optional[Dict[str, Rule]] = None, without: Optional[Tuple[str, str]] = None,
                kinds: Sequence[str] = KINDS) -> State:
    """The state for a table; `without` = (kind, structure) leaves the records of one structure out, as if it had not been seen."""
    out = State(source, {})
    for kind in kinds:
        base = "function" if kind == "measured" else kind
        rows = {k: v for k, v in table[base].items() if (base, k) != without}
        rule = {**RULES, **(rules or {})}[kind]
        out.kinds[kind] = _linear_kind(kind, rows, rule) if kind in ("trajectory", "field") else _tree_kind(kind, rows, rule)
    return out


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Train the state of the hybrid method on the training part of the corpora.")
    p.add_argument("--vault-root", default=None, help="Holds the datasets of the registered run.")
    p.add_argument("--split", type=Path, default=None, help="heldout_eval.json of the run: corpus and split.")
    p.add_argument("--table", type=Path, required=True, help="Constants of the training records; written by the scan, read if it exists.")
    p.add_argument("--rules", type=Path, default=None, help="Result of `hybrid_eval.py tune`; default: the rules before tuning.")
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--out", type=Path, default=None)
    args = p.parse_args(argv)
    if args.table.exists():
        stored = pickle.loads(args.table.read_bytes())
    else:
        if args.split is None:
            p.error("the scan needs --split")
        table, digest, targets = read_table(args.vault_root, json.loads(args.split.read_text(encoding="utf-8"))["split"], args.workers)
        stored = {"table": table, "source": digest, "targets": targets}
        args.table.write_bytes(pickle.dumps(stored, protocol=5))
    if args.out:
        rules = None
        if args.rules:
            rules = {k: Rule(**v["rule"]) for k, v in json.loads(args.rules.read_text(encoding="utf-8"))["kinds"].items()}
        write_state(build_state(stored["table"], stored["source"], rules), args.out)
        print(f"[Hybrid] {args.out}: {args.out.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
