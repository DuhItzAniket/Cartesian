"""Terms of the prover: types, evaluator, wire format and Lean text.

The comparison with Lean needs the toolchain of `engines/axioma` and is skipped where `lean` is not installed.
"""

import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import prover_lean  # noqa: E402
from cartesian_ai.prover import engine, render, search  # noqa: E402,F401
from cartesian_ai.prover import terms as tm  # noqa: E402
from cartesian_ai.prover.lean_server import lean_environment, toolchain  # noqa: E402
from cartesian_ai.prover.terms import (  # noqa: E402
    FunDef,
    OutOfFuel,
    TermError,
    evaluate,
    parse,
    quote,
    to_lean,
    to_wire,
)

ARITY = {"f0": 2, "f1": 1, "f2": 2, "f3": 2, "f4": 1, "f5": 2, "f6": 2, "f7": 3}


def term(s):
    return parse(s, ARITY)


def fun(name, args, ret, rec_arg, *eqs):
    return FunDef(name, tuple(args), ret, rec_arg, tuple((term(a), term(b)) for a, b in eqs))


FUNS = {
    fd.name: fd
    for fd in (
        # addition, length, reverse onto an accumulator, append
        fun("f0", "NN", "N", 0, ("f0 Z p0", "p0"), ("f0 S p0 p1", "S f0 p0 p1")),
        fun("f1", "L", "N", 0, ("f1 NIL", "Z"), ("f1 CONS p0 p1", "S f1 p1")),
        fun("f2", "LL", "L", 0, ("f2 NIL p0", "p0"), ("f2 CONS p0 p1 p2", "f2 p1 CONS p0 p2")),
        fun("f3", "LL", "L", 0, ("f3 NIL p0", "p0"), ("f3 CONS p0 p1 p2", "CONS p0 f3 p1 p2")),
        # mirror image, less or equal, insertion into a sorted list
        fun("f4", "T", "T", 0, ("f4 LEAF", "LEAF"), ("f4 NODE p0 p1 p2", "NODE f4 p2 p1 f4 p0")),
        fun("f5", "NN", "B", 0, ("f5 Z p0", "TRUE"), ("f5 S p0 Z", "FALSE"), ("f5 S p0 S p1", "f5 p0 p1")),
        fun(
            "f6", "NL", "L", 1,
            ("f6 p0 NIL", "CONS p0 NIL"),
            ("f6 p0 CONS p1 p2", "SEL f5 p0 p1 CONS p0 CONS p1 p2 CONS p1 f6 p0 p2"),
        ),
        # tree insertion with the recursive argument in the middle
        fun(
            "f7", "NTN", "T", 1,
            ("f7 p0 LEAF p1", "NODE LEAF f0 p0 p1 LEAF"),
            ("f7 p0 NODE p1 p2 p3 p4", "SEL f5 p0 p2 NODE f7 p0 p1 p4 p2 p3 NODE p1 p2 f7 p0 p3 p4"),
        ),
    )
}  # fmt: skip


def random_term(rng, ty, depth, var_types=None):
    """A well-typed term over `FUNS` and the given variables."""
    names = [v for v, t in (var_types or {}).items() if t == ty]
    if names and rng.random() < 0.3:
        return (rng.choice(names),)
    heads = [h for h, (ret, _) in tm.CONSTRUCTORS.items() if ret == ty]
    if depth <= 0:
        return (next(h for h in heads if not tm.CONSTRUCTORS[h][1]),)
    heads += ["SEL"] + [name for name, fd in FUNS.items() if fd.ret == ty] * 2
    head = rng.choice(heads)
    if head == "SEL":
        args = ("B", ty, ty)
    else:
        args = tm.CONSTRUCTORS[head][1] if head in tm.CONSTRUCTORS else FUNS[head].args
    return (head, *(random_term(rng, a, depth - 1, var_types) for a in args))


def add(a, b):
    return a + b


def insert(x, xs):
    return (x, *xs) if not xs or x <= xs[0] else (xs[0], *insert(x, xs[1:]))


def mirror(t):
    return None if t is None else (mirror(t[2]), t[1], mirror(t[0]))


def tree_insert(x, t, y):
    if t is None:
        return (None, x + y, None)
    left, label, right = t
    return (tree_insert(x, left, y), label, right) if x <= label else (left, label, tree_insert(x, right, y))


REFERENCE = {
    "f0": add,
    "f1": len,
    "f2": lambda xs, ys: xs[::-1] + ys,
    "f3": add,
    "f4": mirror,
    "f5": lambda x, y: x <= y,
    "f6": insert,
    "f7": tree_insert,
}


def random_value(rng, ty, size=4):
    if ty == "N":
        return rng.randrange(size + 1)
    if ty == "B":
        return rng.random() < 0.5
    if ty == "L":
        return tuple(rng.randrange(size + 1) for _ in range(rng.randrange(size + 1)))
    if size <= 0 or rng.random() < 0.25:
        return None
    return (random_value(rng, "T", size - 1), rng.randrange(4), random_value(rng, "T", size - 2))


class Definitions(unittest.TestCase):
    def test_reference_functions_are_well_formed(self):
        earlier = {}
        for fd in FUNS.values():
            tm.check_fun(fd, earlier)
            earlier[fd.name] = fd

    def test_malformed_definitions_are_rejected(self):
        good = FUNS["f0"]
        cases = {
            "name": FunDef("g", good.args, "N", 0, ()),
            "newline in name": FunDef("f0\n", good.args, "N", 0, ()),
            "arity": FunDef("f0", (), "N", 0, ()),
            "recursive argument": FunDef("f0", ("N",), "N", 1, ()),
            "type": FunDef("f0", ("Q",), "N", 0, ()),
            "other function on the left": FunDef("f1", ("N", "N"), "N", 0, good.eqs),
            "repeated variable": fun("f0", "NN", "N", 0, ("f0 p0 p0", "p0")),
            "function in a pattern": fun("f0", "NN", "N", 0, ("f0 f1 NIL p0", "p0")),
            "pattern type": fun("f0", "NN", "N", 0, ("f0 NIL p0", "p0")),
            "goal variable": fun("f0", "NN", "N", 0, ("f0 v0 p0", "p0")),
            "free variable": fun("f0", "NN", "N", 0, ("f0 Z p0", "p1")),
            "result type": fun("f0", "NN", "N", 0, ("f0 Z p0", "NIL")),
            "later function": fun("f0", "NN", "N", 0, ("f0 Z p0", "f1 NIL")),
        }
        for label, fd in cases.items():
            with self.subTest(label), self.assertRaises(TermError):
                tm.check_fun(fd, {})

    def test_definition_rules(self):
        rules = tm.def_rules(FUNS["f7"])
        self.assertEqual([r.name for r in rules], ["f7_1", "f7_2"])
        self.assertEqual(
            rules[1].binders,
            (("var", "p0", "N"), ("var", "p1", "T"), ("var", "p2", "N"), ("var", "p3", "T"), ("var", "p4", "N")),
        )
        self.assertEqual((rules[1].kind, rules[1].lhs, rules[1].rhs), ("def", *FUNS["f7"].eqs[1]))


class Structure(unittest.TestCase):
    def test_positions_are_token_indices(self):
        rng = random.Random(1)
        for _ in range(200):
            t = random_term(rng, rng.choice("NBLT"), 4, {"v0": "N", "v1": "L"})
            tokens = to_wire(t).split(" ")
            self.assertEqual(tm.size(t), len(tokens))
            i = rng.randrange(len(tokens))
            sub = tm.subterm_at(t, i)
            self.assertEqual(sub[0], tokens[i])
            self.assertEqual(tm.replace_at(t, i, sub), t)
            replaced = to_wire(tm.replace_at(t, i, ("v23",))).split(" ")
            self.assertEqual(replaced, tokens[:i] + ["v23"] + tokens[i + tm.size(sub) :])
        for index in (-1, 3):
            with self.assertRaises(IndexError):
                tm.subterm_at(term("f0 Z v0"), index)
            with self.assertRaises(IndexError):
                tm.replace_at(term("f0 Z v0"), index, ("Z",))

    def test_substitution_is_simultaneous(self):
        t = term("f0 v0 f0 v1 v0")
        self.assertEqual(to_wire(tm.substitute(t, {"v0": ("v1",), "v1": ("v0",)})), "f0 v1 f0 v0 v1")
        self.assertIs(tm.substitute(t, {"v5": ("Z",)}), t)
        self.assertEqual(tm.variables(term("f0 v3 f0 v1 v3")), ("v3", "v1"))

    def test_type_of(self):
        rng = random.Random(2)
        var_types = {"v0": "N", "v1": "L", "v2": "T", "v3": "B"}
        for _ in range(300):
            ty = rng.choice("NBLT")
            self.assertEqual(tm.type_of(random_term(rng, ty, 4, var_types), var_types, FUNS), ty)
        bad = (("S",), ("S", ("NIL",)), ("v9",), ("v0", ("Z",)), ("f9", ("Z",)), ("SEL", ("Z",), ("Z",), ("Z",)),
               ("SEL", ("TRUE",), ("Z",), ("NIL",)), ("f0", ("Z",)))  # fmt: skip
        for t in bad:
            with self.subTest(t), self.assertRaises(TermError):
                tm.type_of(t, var_types, FUNS)


class WireFormat(unittest.TestCase):
    def test_round_trip(self):
        rng = random.Random(3)
        for _ in range(500):
            t = random_term(rng, rng.choice("NBLT"), 5, {"v0": "N", "v23": "L", "p7": "T"})
            self.assertEqual(term(to_wire(t)), t)

    def test_every_head_round_trips(self):
        heads = [*tm.VAR_NAMES, *tm.BOUND_NAMES, "Z", "NIL", "TRUE", "FALSE", "LEAF"]
        texts = heads + ["S Z", "CONS Z NIL", "NODE LEAF Z LEAF", "SEL TRUE Z Z", "f15 Z"]
        for s in texts:
            self.assertEqual(to_wire(parse(s, {"f15": 1})), s)

    def test_malformed_strings_are_rejected(self):
        bad = ("", " ", "S", "Z Z", "f0 Z", " Z", "Z ", "S  Z", "S\nZ", "Z\n", "v24", "p8", "v00", "f16 Z", "f9 Z",
               "PAD", "s Z", "f0 Z Z Z")  # fmt: skip
        for s in bad:
            with self.subTest(s), self.assertRaises(TermError):
                term(s)


class Evaluation(unittest.TestCase):
    def test_functions_agree_with_reference(self):
        rng = random.Random(4)
        for name, reference in REFERENCE.items():
            for _ in range(200):
                values = [random_value(rng, ty) for ty in FUNS[name].args]
                call = (name, *((f"v{i}",) for i in range(len(values))))
                env = {f"v{i}": v for i, v in enumerate(values)}
                found = evaluate(call, env, FUNS)
                self.assertEqual(found, reference(*values), (name, values))
                self.assertIs(type(found), type(reference(*values)))

    def test_quoted_values_evaluate_to_themselves(self):
        rng = random.Random(5)
        for _ in range(200):
            ty = rng.choice("NBLT")
            value = random_value(rng, ty)
            t = quote(value, ty)
            self.assertEqual(tm.type_of(t, {}, {}), ty)
            self.assertEqual(evaluate(t, {}, {}), value)
            self.assertEqual(tm.value_size(value, ty), tm.size(t))
            self.assertEqual(tm.value_size(value, ty, 5), min(tm.size(t), 6))

    def test_substituting_quoted_values_does_not_change_the_result(self):
        rng = random.Random(6)
        var_types = {"v0": "N", "v1": "L", "v2": "T"}
        for _ in range(200):
            t = random_term(rng, rng.choice("NBLT"), 3, var_types)
            env = {v: random_value(rng, ty) for v, ty in var_types.items()}
            closed = tm.substitute(t, {v: quote(env[v], ty) for v, ty in var_types.items()})
            self.assertEqual(evaluate(t, env, FUNS), evaluate(closed, {}, FUNS))

    def test_fuel_counts_calls(self):
        t, env = term("f0 v0 v1"), {"v0": 9, "v1": 1}
        self.assertEqual(evaluate(t, env, FUNS, fuel=10), 10)
        with self.assertRaises(OutOfFuel):
            evaluate(t, env, FUNS, fuel=9)

    def test_deep_recursion_does_not_use_the_python_stack(self):
        self.assertEqual(evaluate(term("f0 v0 v1"), {"v0": 15000, "v1": 1}, FUNS), 15001)

    def test_non_terminating_definition_runs_out_of_fuel(self):
        loop = fun("f0", "NN", "N", 0, ("f0 p0 p1", "f0 p0 S p1"))
        with self.assertRaises(OutOfFuel):
            evaluate(term("f0 Z Z"), {}, {"f0": loop})

    def test_only_the_chosen_branch_of_sel_is_evaluated(self):
        t = term("SEL TRUE v0 f0 v0 v0")
        self.assertEqual(evaluate(t, {"v0": 3}, FUNS, fuel=0), 3)

    def test_missing_variable_function_or_equation(self):
        partial = fun("f0", "NN", "N", 0, ("f0 Z p0", "p0"))
        for t, funs in ((term("v0"), FUNS), (term("f0 Z Z"), {}), (term("f0 S Z Z"), {"f0": partial})):
            with self.subTest(t), self.assertRaises(TermError):
                evaluate(t, {}, funs)

    def test_size_limit_stops_on_shared_trees(self):
        tree = None
        for _ in range(200):
            tree = (tree, 0, tree)
        self.assertEqual(tm.value_size(tree, "T", 200), 201)


class LeanText(unittest.TestCase):
    def test_templates(self):
        cases = {
            "Z": "(0 : Nat)",
            "S v0": "(v0 + 1)",
            "NIL": "([] : List Nat)",
            "CONS v0 v1": "(v0 :: v1)",
            "TRUE": "true",
            "FALSE": "false",
            "LEAF": "Tree.leaf",
            "NODE v0 Z p1": "(Tree.node v0 (0 : Nat) p1)",
            "SEL f5 v0 v1 CONS v0 NIL v2": "(cond (f5 v0 v1) (v0 :: ([] : List Nat)) v2)",
            "f7 S S v0 LEAF Z": "(f7 ((v0 + 1) + 1) Tree.leaf (0 : Nat))",
        }
        for wire, lean in cases.items():
            self.assertEqual(to_lean(term(wire)), lean)

    def test_foreign_heads_are_rejected(self):
        bad = ("sorry", "v0\n", "v24", "f0 := by", "set_option", "p8", "f16", "v01", "")
        for head in bad:
            for t in ((head,), (head, ("Z",)), ("S", (head,))):
                with self.subTest(t), self.assertRaises(TermError):
                    to_lean(t)
        for t in (("S",), ("v0", ("Z",)), ("f0",), ("NODE", ("LEAF",)), ("f0", *[("Z",)] * 4)):
            with self.subTest(t), self.assertRaises(TermError):
                to_lean(t)

    def test_evaluator_agrees_with_lean(self):
        prover_lean.require_lean()
        rng = random.Random(7)
        lines = [
            "set_option linter.unusedVariables false",
            "inductive Tree where | leaf : Tree | node : Tree → Nat → Tree → Tree",
        ]
        for fd in FUNS.values():
            lines.append(f"def {fd.name} : {' → '.join(tm.LEAN_TYPE[ty] for ty in (*fd.args, fd.ret))}")
            lines += (f"  | {', '.join(map(to_lean, lhs[1:]))} => {to_lean(rhs)}" for lhs, rhs in fd.eqs)
        count = 0
        while count < 500:
            ty = rng.choice("NBLT")
            t = random_term(rng, ty, 5)
            value = evaluate(t, {}, FUNS)
            if not any(map(tm.is_function, tm.subterms(t))) or tm.value_size(value, ty, 60) > 60:
                continue
            count += 1
            lines.append(f"example : {to_lean(t)} = {to_lean(quote(value, ty))} := rfl")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Terms.lean"
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            command = [str(toolchain() / "bin" / "lean"), "-j1", str(path)]
            run = subprocess.run(
                command, capture_output=True, text=True, env=lean_environment(), timeout=300, check=False
            )
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, "", ""))


if __name__ == "__main__":
    unittest.main()
