"""The keys of `keys.py` and the counts of the leakage audit against a second implementation.

This file reads the JSON lines of a corpus and computes everything again in another way: called functions are written out
in full instead of being replaced by a hash, functions are evaluated by an interpreter of its own on inputs of its own,
and terms are nested tuples of its own. Only the partition into equal and different keys can be compared, not the keys.
"""

import itertools
import json
import random
import sys
import tempfile
import unittest
from functools import lru_cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from cartesian_ai.prover import keys, pipeline  # noqa: E402
from cartesian_ai.prover import prover_data as pd  # noqa: E402
from test_prover_data import TINY  # noqa: E402

ARITY = {"Z": 0, "S": 1, "NIL": 0, "CONS": 2, "TRUE": 0, "FALSE": 0, "LEAF": 0, "NODE": 3, "SEL": 3}
CONSTANTS = {"Z", "NIL", "TRUE", "FALSE", "LEAF"}


class TooLarge(Exception):
    pass


def weight(v):
    return 1 if v is None or isinstance(v, bool) else v if isinstance(v, int) else 1 + sum(map(weight, v))


def value(rng, ty, n):
    if ty == "N":
        return rng.randint(0, n)
    if ty == "B":
        return rng.random() < 0.5
    if ty == "L":
        return tuple(rng.randint(0, n) for _ in range(rng.randint(0, n)))

    def tree(k):
        if k == 0:
            return None
        left = rng.randint(0, k - 1)
        return (tree(left), rng.randint(0, n), tree(k - 1 - left))

    return tree(rng.randint(0, n))


@lru_cache(None)
def inputs(types):
    rng = random.Random("second " + types)
    return [tuple(value(rng, ty, 1 + i // 10) for ty in types) for i in range(60)]


def fits(pattern, v, env):
    head = pattern[0]
    if head == "S":
        return v > 0 and fits(pattern[1], v - 1, env)
    if head == "CONS":
        return v != () and fits(pattern[1], v[0], env) and fits(pattern[2], v[1:], env)
    if head == "NODE":
        return v is not None and all(fits(p, x, env) for p, x in zip(pattern[1:], v))
    if head in CONSTANTS:
        return v is {"TRUE": True, "FALSE": False, "LEAF": None}.get(head, v) and (head not in ("Z", "NIL") or not v)
    env[head] = v
    return True


class Read:
    """One line of a tier."""

    def __init__(self, row):
        self.arity = {f["name"]: len(f["args"]) for f in row["funs"]}
        self.types = {f["name"]: (f["args"], f["ret"]) for f in row["funs"]}
        self.equations = {f["name"]: [tuple(map(self.parse, eq)) for eq in f["eqs"]] for f in row["funs"]}
        self.statements = {}
        for t in row["theorems"]:
            hyp = () if t["hyp"] is None else tuple(map(self.parse, t["hyp"]))
            self.statements[t["id"]] = dict(t["vars"]), [hyp] if hyp else [], self.parse(t["lhs"]), self.parse(t["rhs"])
        for lemma in row["lemmas"]:
            r = lemma["rule"]
            types = {b[1]: b[2] for b in r["binders"] if b[0] == "var"}
            premises = [tuple(map(self.parse, b[1:])) for b in r["binders"] if b[0] == "prem"]
            self.statements[f"{row['id']}.{r['name']}"] = types, premises, self.parse(r["lhs"]), self.parse(r["rhs"])
        self.definitions = {}
        for f in self.arity:
            self.definitions[f] = min(self.written(f, order) for order in itertools.permutations(range(self.arity[f])))
        self.outputs = {f: self.behaviour(f) for f in self.arity}

    def parse(self, text):
        words = iter(text.split())

        def term():
            head = next(words)
            return (head, *[term() for _ in range(ARITY.get(head, self.arity.get(head, 0)))])

        return term()

    def written(self, f, order):
        """The definition under an order of its arguments, with the definitions of called functions inside."""
        equations = []
        for lhs, rhs in self.equations[f]:
            names = {}

            def pattern(t):
                if t[0] not in ARITY:
                    return names.setdefault(t[0], f"#{len(names)}")
                return f"({' '.join([t[0], *map(pattern, t[1:])])})"

            def body(t):
                while t[0] == "S":
                    t = t[1]
                if t[0] in CONSTANTS:
                    return "constant"
                if t[0] in names:
                    return names[t[0]]
                head, places = t[0], range(len(t) - 1)
                if head == f:
                    head, places = "itself", order
                elif head in self.definitions:
                    head, places = self.definitions[head]
                return f"([{head}] {' '.join(body(t[1 + i]) for i in places)})"

            left = " ".join(pattern(lhs[1 + i]) for i in order)
            equations.append(f"{left} -> {body(rhs)}")
        args, ret = self.types[f]
        return f"{''.join(args[i] for i in order)}>{ret} {'; '.join(sorted(equations))}", order

    def run(self, t, env, room):
        if t[0] in env:
            return env[t[0]]
        if t[0] == "SEL":
            return self.run(t[2] if self.run(t[1], env, room) else t[3], env, room)
        a = tuple(self.run(x, env, room) for x in t[1:])
        if t[0] in CONSTANTS:
            return {"Z": 0, "NIL": (), "TRUE": True, "FALSE": False, "LEAF": None}[t[0]]
        if t[0] in ("S", "CONS", "NODE"):
            return a[0] + 1 if t[0] == "S" else (a[0], *a[1]) if t[0] == "CONS" else a
        return self.call(t[0], a, room)

    def call(self, f, args, known):
        if (f, args) not in known:
            if len(known) > 20_000:
                raise TooLarge
            for lhs, rhs in self.equations[f]:
                env = {}
                if all(fits(p, v, env) for p, v in zip(lhs[1:], args)):
                    result = self.run(rhs, env, known)
                    if weight(result) > 400:
                        raise TooLarge
                    known[f, args] = result
                    break
        return known[f, args]

    def behaviour(self, f):
        args, ret = self.types[f]
        found = []
        for order in itertools.permutations(range(len(args))):
            if "".join(args[i] for i in order) != "".join(sorted(args)):
                continue
            outputs = []
            for x in inputs("".join(sorted(args))):
                try:
                    outputs.append(repr(self.call(f, tuple(x[order.index(i)] for i in range(len(args))), {})))
                except TooLarge:
                    outputs.append("large")
            found.append(f"{''.join(sorted(args))}>{ret} {outputs}")
        return min(found)

    def canonical(self, t, holes):
        """Functions by definition, or as holes and without constants."""
        while holes and t[0] == "S":
            t = t[1]
        if holes and t[0] in CONSTANTS:
            return ("constant",)
        if t[0] not in self.arity:
            return (t[0], *[self.canonical(a, holes) for a in t[1:]])
        head, order = self.definitions[t[0]]
        if holes:
            args, ret = self.types[t[0]]
            head = "".join(args[i] for i in order), ret
        return (head, *[self.canonical(t[1 + i], holes) for i in order])

    def key(self, statement, holes=False):
        types, premises, lhs, rhs = statement

        def text(*terms):
            names = {}

            def write(t):
                if t[0] in types:
                    return names.setdefault(t[0], f"{types[t[0]]}{len(names)}")
                return f"({' '.join([str(t[0]), *map(write, t[1:])])})"

            return " | ".join(write(self.canonical(t, holes)) for t in terms)

        rest = [side for premise in premises for side in premise]
        return min(text(lhs, rhs, *rest), text(rhs, lhs, *rest))


def is_instance(x, general):
    """Whether one canonical statement `(types, premises, lhs, rhs)` follows from another by substitution."""

    def match(p, t, found):
        if p[0] in general[0]:
            return found.setdefault(p[0], t) == t
        return p[0] == t[0] and len(p) == len(t) and all(match(a, b, found) for a, b in zip(p[1:], t[1:]))

    if len(general[1]) > len(x[1]):
        return False
    pairs = [side for premise in general[1] for side in premise], [side for premise in x[1] for side in premise]
    for lhs, rhs in ((x[2], x[3]), (x[3], x[2])):
        found = {}
        if all(match(p, t, found) for p, t in zip((*general[2:], *pairs[0]), (lhs, rhs, *pairs[1]))):
            return True
    return False


class IndependentAuditTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.root = Path(directory.name) / "corpus"
        pd.build_corpus(TINY, cls.root, lean=False, log=lambda *_: None)
        cls.read = {}
        for path in (cls.root / "theories").glob("*.jsonl"):
            cls.read[path.stem] = [Read(json.loads(line)) for line in path.read_text(encoding="utf-8").splitlines()]

    def assert_same_partition(self, pairs):
        self.assertGreater(len(pairs), 50)
        self.assertEqual(len({a for a, _ in pairs}), len(set(pairs)))
        self.assertEqual(len({b for _, b in pairs}), len(set(pairs)))
        self.assertLess(len(set(pairs)), len(pairs))

    def test_keys(self):
        definitions, outputs, statements, shapes = [], [], [], []
        for tier, part in self.read.items():
            for theory, read in zip(pd.load_theories(self.root, tier), part, strict=True):
                canon, behaviours = keys.skeletons(theory.funs), keys.behaviours(theory.funs)
                for f in read.arity:
                    definitions.append((read.definitions[f][0], canon[f].skeleton))
                    outputs.append((read.outputs[f], behaviours[f]))
                for t in pd._given_statements(theory):
                    statement = read.statements[t.id]
                    statements.append((read.key(statement), keys.statement_key(t, canon)))
                    shapes.append((read.key(statement, holes=True), keys.shape(t, theory.funs)))
        for pairs in (definitions, outputs, shapes, statements):
            self.assert_same_partition(pairs)

    def test_nothing_is_shared(self):
        """The conditions of the audit, computed without its code."""
        train = self.read["train"]
        definitions = {d for r in train for d, _ in r.definitions.values()}
        outputs = {b for r in train for b in r.outputs.values()}
        statements = {r.key(s) for r in train for s in r.statements.values()}
        shapes = {r.key(s, holes=True) for r in train for s in r.statements.values()}
        by_id = {line["id"]: r for line, r in zip(self.lines("theories/train.jsonl"), train, strict=True)}
        goals = shapes_of_goals = 0
        for path in sorted((self.root / "states").glob("train-*.jsonl")):
            for record in self.lines(path.relative_to(self.root)):
                r, g = by_id[record["theory"]], record["goal"]
                hyps = [(r.parse(h["lhs"]), r.parse(h["rhs"])) for h in g["hyps"]]
                sides = r.parse(g["lhs"]), r.parse(g["rhs"])
                for given in (hyps, [], *[[h] for h in hyps]):
                    statements.add(r.key((dict(g["vars"]), given, *sides)))
                    goals += 1
                shapes.add(r.key((dict(g["vars"]), hyps, *sides), holes=True))
                shapes_of_goals += 1
        self.assertGreater(min(goals, shapes_of_goals), 50)

        def canonical(r, s):
            whole = [tuple(r.canonical(t, False) for t in premise) for premise in s[1]]
            return s[0], whole, r.canonical(s[2], False), r.canonical(s[3], False)

        training = [canonical(r, s) for r in train for s in r.statements.values()]
        self.assertTrue(all(is_instance(s, s) for s in training))
        for tier in pd.EVAL_TIERS:
            items = [(r, s) for r in self.read[tier] for t, s in r.statements.items() if ".lem" not in t]
            self.assertTrue(items)
            for r, s in items:
                self.assertNotIn(r.key(s), statements)
                if tier == "B_shape":
                    self.assertNotIn(r.key(s, holes=True), shapes)
                if tier == "A_theorem":
                    own = canonical(r, s)
                    self.assertFalse(any(is_instance(own, t) or is_instance(t, own) for t in training))
            if tier in ("C_defs", "val_defs"):
                for r in self.read[tier]:
                    self.assertTrue(definitions.isdisjoint(d for d, _ in r.definitions.values()))
                    self.assertTrue(outputs.isdisjoint(r.outputs.values()))

    def test_similarity_to_training(self):
        """The overlap compares the texts of the shapes. Hashes of shapes would have no overlap at all."""
        tested = pd.load_theories(self.root, "C_defs")
        training = pd.load_theories(self.root, "train")
        near = pipeline.similarity(self.root, {"C_defs": [*tested, training[0]]})
        for t in training[0].theorems:
            self.assertEqual(near[t.id], (True, 1.0))
        overlaps = [near[t.id][1] for theory in tested for t in theory.theorems]
        self.assertTrue(all(0 < x <= 1 for x in overlaps), overlaps)
        self.assertGreater(len(set(overlaps)), 1)

    def lines(self, name):
        return [json.loads(line) for line in (self.root / name).read_text(encoding="utf-8").splitlines()]


if __name__ == "__main__":
    unittest.main()
