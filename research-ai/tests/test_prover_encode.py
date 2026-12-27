"""Token sequences of the prover network. Nothing here needs Lean or PyTorch."""

import random
import sys
import unittest
from collections import Counter
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartesian_ai.prover import encode as en  # noqa: E402
from cartesian_ai.prover import policy  # noqa: E402
from cartesian_ai.prover import theories as th  # noqa: E402
from cartesian_ai.prover.engine import Action, Goal, apply, initial_goal  # noqa: E402
from cartesian_ai.prover.search import State, listed_actions  # noqa: E402
from cartesian_ai.prover.terms import FunDef, Lemma, Rule, Theorem, Theory, parse, subterms  # noqa: E402

GEN = replace(th.GenConfig(), max_terms=500)
ARITY = {"f0": 2, "f1": 2, "f2": 1}


def term(text):
    return parse(text, ARITY)


def fun(name, args, ret, rec_arg, *eqs):
    return FunDef(name, tuple(args), ret, rec_arg, tuple((term(a), term(b)) for a, b in eqs))


ADD = fun("f0", "NN", "N", 0, ("f0 Z p0", "p0"), ("f0 S p0 p1", "S f0 p0 p1"))
MUL = fun("f1", "NN", "N", 0, ("f1 Z p0", "Z"), ("f1 S p0 p1", "f0 p1 f1 p0 p1"))
LENGTH = fun("f2", "L", "N", 0, ("f2 NIL", "Z"), ("f2 CONS p0 p1", "S f2 p1"))
TWO_VARIABLES = (("var", "p0", "N"), ("var", "p1", "N"))
COMMUTES = Lemma(Rule("lem0", "lem", TWO_VARIABLES, term("f0 p0 p1"), term("f0 p1 p0")), "")
SMALL = Lemma(Rule("lem1", "lem", TWO_VARIABLES[:1], term("f0 p0 Z"), term("p0")), "")
THEORY = Theory("T0", (ADD, MUL, LENGTH), (COMMUTES, SMALL), ())


def theorem(lhs, rhs, variables="NN", hyp=None, lemmas=()):
    named = tuple((f"v{i}", ty) for i, ty in enumerate(variables))
    return Theorem("T0.s1", "T0", named, hyp and tuple(map(term, hyp)), term(lhs), term(rhs), lemmas)


def state_of(t, theory, goal=None):
    rules = th.theory_rules(theory, t.lemmas)
    goal = goal or initial_goal(t)[0]
    return State(goal, listed_actions(goal, rules, 0)[0], rules, t, theory)


def walk_states(count, seed="encode"):
    """States met on random walks through generated theorems, with hypotheses and induction hypotheses."""
    rng = random.Random(seed)
    out = []
    i = 0
    while len(out) < count:
        theory = th.sample_theory(random.Random(f"{seed} {i}"), GEN, lambda fd, earlier: True, f"T{i}")
        i += 1
        for t in th.conjectures(theory, rng, GEN) if theory else ():
            s = state_of(t, theory)
            for _ in range(4):
                out.append(s)
                if not s.actions:
                    break
                result = apply(s.goal, rng.choice(s.actions), s.rules)
                left = [g for g, closer in zip(result.kids, result.done) if closer is None]
                if not left:
                    break
                s = state_of(t, theory, rng.choice(left))
    return out[:count]


STATES = walk_states(300)


def read(tokens, i):
    """The term whose prefix starts at position i, as nested tuples of tokens."""
    name = en.TOKENS[tokens[i][0]]
    arity = {"S": 1, "CONS": 2, "NODE": 3, "SEL": 3}.get(name, 0)
    if name.startswith("FUN"):
        depth = tokens[i][1]
        arity = 0
        j = i + 1
        while j < len(tokens) and tokens[j][1] > depth:
            arity += tokens[j][1] == depth + 1
            j += 1
    i += 1
    args = []
    for _ in range(arity):
        arg, i = read(tokens, i)
        args.append(arg)
    return (name, *args), i


def heads(t):
    return [s[0] for s in subterms(t)]


class VocabularyTest(unittest.TestCase):
    def test_tokens(self):
        self.assertEqual(len(en.TOKENS), 99)
        self.assertEqual(len(set(en.TOKENS)), 99)

    def test_parents_are_renumbered_like_their_tokens(self):
        e = en.encode_state(STATES[0], 3, 192, 128)
        for block in (e.defs, e.goal):
            for _, depth, _, _, parent in block:
                if depth > 1:
                    self.assertIn(parent, {row[0] for row in block if row[1] == depth - 1})

    def test_random_numbers(self):
        """A table moves functions, variables and sources among themselves and nothing else."""
        table = en.relabel_table("a")
        self.assertEqual(table, en.relabel_table("a"))
        self.assertNotEqual(table, en.relabel_table("b"))
        self.assertEqual(sorted(table), list(range(99)))
        for i, j in enumerate(table):
            old, new = en.TOKENS[i].split("_"), en.TOKENS[j].split("_")
            self.assertEqual(old[0], new[0])
            if old[0] not in ("FUN", "VAR", "SRC"):
                self.assertEqual(i, j)


class BlockTest(unittest.TestCase):
    def text(self, rows):
        return " ".join(en.TOKENS[token] for token, *_ in rows)

    def test_example(self):
        t = theorem("f0 v0 v1", "f0 v1 v0", hyp=("f0 v0 v0", "Z"), lemmas=("lem1",))
        s = state_of(t, THEORY)
        defs = en.encode_definitions(t, THEORY, 192)
        self.assertEqual(
            self.text(defs.rows),
            "DEF SRC_0 EQ FUN_0 Z PAT_0 PAT_0 "
            "DEF SRC_1 EQ FUN_0 S PAT_0 PAT_1 S FUN_0 PAT_0 PAT_1 "
            "LEM SRC_2 EQ FUN_0 PAT_0 Z PAT_0",
        )
        goal, _, cut = en.encode_goal(s, defs, 128)
        self.assertFalse(cut)
        self.assertEqual(
            self.text(goal), "CLS HYP SRC_3 EQ FUN_0 VAR_0 VAR_0 Z GOAL EQ FUN_0 VAR_0 VAR_1 FUN_0 VAR_1 VAR_0"
        )
        number = en.TYPES["N"]
        # The function recurses on its first argument.
        self.assertEqual(
            [row[1:4] for row in goal[-3:]], [(1, 2, number), (2, 1 + en.RECURSIVE, number), (2, 2, number)]
        )
        self.assertEqual([en.TOKENS[row[4]] for row in goal[-3:]], ["EQ", "FUN_0", "FUN_0"])

    def test_premise_of_an_induction_hypothesis(self):
        rule = Rule("ih0", "ih", (("var", "p0", "L"), ("prem", term("f2 p0"), term("Z"))), term("p0"), term("v0"))
        g = Goal((("v0", "L"),), (), (rule,), term("f2 v0"), term("Z"))
        t = theorem("f2 v0", "Z", "L")
        rows, _, _ = en.encode_goal(state_of(t, THEORY, g), en.encode_definitions(t, THEORY, 192), 128)
        self.assertEqual(self.text(rows), "CLS IH SRC_2 IMP EQ FUN_0 PAT_0 Z EQ PAT_0 VAR_0 GOAL EQ FUN_0 VAR_0 Z")

    def test_only_reachable_functions_are_defined(self):
        for lhs, functions in (("f0 v0 v1", {"f0"}), ("f1 v0 v1", {"f0", "f1"})):
            defs = en.encode_definitions(theorem(lhs, "v0"), THEORY, 192)
            self.assertEqual({name.split("_")[0] for name in defs.sources}, functions)
            self.assertEqual(set(defs.functions), {"f0", "f1", "f2"})
        # A lemma brings the functions that it mentions.
        defs = en.encode_definitions(theorem("f2 v0", "Z", "L", lemmas=("lem0",)), THEORY, 192)
        self.assertEqual({name.split("_")[0] for name in defs.sources}, {"f0", "f2", "lem0"})

    def test_goal_can_be_read_back(self):
        for s in STATES:
            e = en.encode_state(s, "x", 192, 128)
            self.assertFalse(e.truncated)
            at = next(i for i, row in enumerate(e.goal) if en.TOKENS[row[0]] == "GOAL") + 2
            left, at = read(e.goal, at)
            right, at = read(e.goal, at)
            self.assertEqual(at, len(e.goal))
            for want, found in ((s.goal.lhs, left), (s.goal.rhs, right)):
                kinds = {"f": "FUN", "v": "VAR"}
                self.assertEqual([kinds.get(h[0], h) for h in heads(want)], [h.split("_")[0] for h in heads(found)])

    def test_goal_blind(self):
        for s in STATES[:50]:
            seen, blind = (en.encode_state(s, 0, 192, 128, goal_blind=b) for b in (False, True))
            self.assertEqual((seen.defs, seen.actions, len(seen.goal)), (blind.defs, blind.actions, len(blind.goal)))
            self.assertEqual(set(blind.goal[1:]), {en.HIDDEN})


class PointerTest(unittest.TestCase):
    def test_pointers_name_the_rule_and_the_place(self):
        kinds = set()
        for s in STATES:
            defs = en.encode_definitions(s.theorem, s.theory, 192)
            goal, actions, _ = en.encode_goal(s, defs, 128)
            variables = en._numbered_variables(s.goal)
            equation = {"g": (s.goal.lhs, s.goal.rhs), **{h.name: (h.lhs, h.rhs) for h in s.goal.hyps}}
            for a, (kind, rev, gen, place, p1, p2) in zip(s.actions, actions, strict=True):
                kinds.add(a.kind)
                self.assertEqual((en.KINDS[a.kind], a.rev, bool(a.gen), a.place != "g"), (kind, rev, gen, place))
                if a.kind == "rw":
                    if p1 < 0:
                        self.assertEqual(defs.rows[-1 - p1][0], defs.sources[a.src][0])
                    elif p1 == 0:  # the definition of a function that the theorem does not mention
                        self.assertNotIn(a.src, defs.sources)
                    else:
                        self.assertEqual(en.TOKENS[goal[p1 - 1][0]], "HYP" if a.src[0] == "h" else "IH")
                    both = heads(equation[a.place][0]) + heads(equation[a.place][1])
                    names = {**en._FIXED, **defs.functions, **variables}
                    self.assertEqual(goal[p2][0], names[both[a.pos]])
                elif a.kind in ("ind", "cas"):
                    self.assertEqual(goal[p1][0], variables[a.src])
                    self.assertEqual(en.TOKENS[goal[p2][0]], "GOAL")
                elif a.kind == "split":
                    self.assertEqual(goal[p1][3], en.TYPES["B"])
                else:
                    self.assertEqual((p1, en.TOKENS[goal[p1][0]]), (p2, "GOAL"))
        self.assertEqual(kinds, set(en.KINDS))


class ArgumentTest(unittest.TestCase):
    def test_recursive_arguments_are_marked(self):
        """The mark tells what `recursive_places` tells the symbolic policies: a variable stands at such an argument."""
        marked = 0
        for s in STATES:
            defs = en.encode_definitions(s.theorem, s.theory, 192, s.goal, s.rules)
            goal, _, _ = en.encode_goal(s, defs, 256)
            names = {token: name for name, token in en._numbered_variables(s.goal).items()}
            start = [en.TOKENS[row[0]] for row in goal].index("GOAL")
            found = {names[token] for token, _, arg, *_ in goal[start:] if arg > en.RECURSIVE and token in names}
            places = policy.rec_args(s.theory)
            self.assertEqual(
                found, policy.recursive_places(s.goal.lhs, places) | policy.recursive_places(s.goal.rhs, places)
            )
            self.assertLess(max(row[2] for row in (*goal, *defs.rows)), en.ARGUMENTS)
            marked += len(found)
        self.assertGreater(marked, 100)


class LimitTest(unittest.TestCase):
    def test_the_largest_lemma_goes_first(self):
        t = theorem("f0 v0 v1", "v0", lemmas=("lem0", "lem1"))
        full = en.encode_definitions(t, THEORY, 192)
        less = en.encode_definitions(t, THEORY, len(full.rows) - 1)
        self.assertEqual(set(full.sources) - set(less.sources), {"lem0"})
        self.assertEqual((full.dropped, less.dropped), (0, 1))
        s = state_of(t, THEORY)
        _, actions, _ = en.encode_goal(s, less, 128)
        self.assertEqual({row[4] for a, row in zip(s.actions, actions) if a.src == "lem0"}, {0})
        self.assertTrue(en.encode_state(s, 0, len(full.rows) - 1, 128).truncated)

    def test_the_oldest_hypothesis_goes_first(self):
        t = theorem("f0 v0 v1", "v0")
        hyps = tuple(Rule(f"h{i}", "hyp", (), term("f0 v0 v1"), term("v1")) for i in range(2))
        s = state_of(t, THEORY, Goal(t.vars, hyps, (), t.lhs, t.rhs))
        defs = en.encode_definitions(t, THEORY, 192)
        full, _, _ = en.encode_goal(s, defs, 128)
        less, actions, cut = en.encode_goal(s, defs, len(full) - 1)
        self.assertTrue(cut)
        self.assertEqual(sum(en.TOKENS[row[0]] == "HYP" for row in less), 1)
        sources = {a.src: row[4] for a, row in zip(s.actions, actions) if a.kind == "rw"}
        self.assertEqual(sources["h0"], 0)
        self.assertEqual(en.TOKENS[less[sources["h1"] - 1][0]], "HYP")

    def test_pointers_stay_inside_a_short_block(self):
        for s in STATES:
            for limit in (8, 16, 24):
                e = en.encode_state(s, 0, 40, limit)
                self.assertLessEqual(len(e.goal), limit)
                self.assertLessEqual(len(e.defs), 40)
                for *_, p1, p2 in e.actions:
                    self.assertTrue(-len(e.defs) <= p1 < len(e.goal) and 0 <= p2 < len(e.goal))


class TruncationTest(unittest.TestCase):
    def test_pointers_that_remain_name_the_same_things(self):
        """Under tight limits a pointer either still stands at its rule, variable or place, or at the token that stands
        for a missing one: CLS for a rule and GOAL for the rest. Every pointer is read back into names."""
        kinds = Counter()
        for limits in ((192, 128), (60, 40), (40, 20)):
            for s in STATES:
                defs = en.encode_definitions(s.theorem, s.theory, limits[0], s.goal, s.rules)
                goal, actions, cut = en.encode_goal(s, defs, limits[1])
                cut = cut or defs.dropped > 0
                names = {
                    token: name for name, token in (*defs.functions.items(), *en._numbered_variables(s.goal).items())
                }
                names |= {en.VOCABULARY[f"PAT_{i}"]: f"p{i}" for i in range(8)}

                def at(p, count=1):
                    block, p = (goal, p) if p >= 0 else (defs.rows, -1 - p)
                    return [names.get(row[0], en.TOKENS[row[0]]) for row in block[p : p + count]]

                rules = {r.name: r for r in (*s.rules, *s.goal.hyps, *s.goal.ihs)}
                for a, (*_, p1, p2) in zip(s.actions, actions, strict=True):
                    place = p2
                    if a.kind == "rw":
                        r = rules[a.src]
                        text = [
                            x for b in r.binders if b[0] == "prem" for x in ("IMP", "EQ", *heads(b[1]), *heads(b[2]))
                        ]
                        text += ["EQ", *heads(r.lhs), *heads(r.rhs)]
                        found = at(p1, 1 + len(text))
                        if p1 == 0:
                            kinds["no rule"] += 1
                            unreachable = r.kind == "def" and r.lhs[0] not in en._reachable(
                                [s.theorem.lhs, s.theorem.rhs, *(s.theorem.hyp or ())], s.theory
                            )
                            self.assertTrue(cut or unreachable, a)
                        else:
                            kinds["rule"] += 1
                            self.assertRegex(found[0], "^SRC")
                            self.assertEqual(found[1:], text)
                    elif a.kind == "split":
                        place = p1
                    elif a.kind in ("ind", "cas"):
                        self.assertIn(at(p1), [[a.src], ["GOAL"]] if cut else [[a.src]])
                        continue
                    if a.kind in ("rw", "split"):
                        equation = s.goal if a.place == "g" else rules[a.place]
                        head = [*heads(equation.lhs), *heads(equation.rhs)][a.pos]
                        kinds["missing place"] += at(place) == ["GOAL"]
                        self.assertIn(at(place), [[head], ["GOAL"]] if cut else [[head]])
        self.assertGreater(min(kinds[k] for k in ("rule", "no rule", "missing place")), 20)


def renamed(s):
    """The same state with other names for functions and variables."""
    functions = {f"f{i}": f"f{(5 * i + 3) % 16}" for i in range(16)}
    names = {**functions, **{f"v{i}": f"v{(7 * i + 2) % 24}" for i in range(24)}}

    def of(t):
        return (names.get(t[0], t[0]), *map(of, t[1:]))

    def pairs(vs):
        return tuple((names[v], ty) for v, ty in vs)

    def rule(r):
        binders = tuple(b if b[0] == "var" else ("prem", of(b[1]), of(b[2])) for b in r.binders)
        return Rule(r.name, r.kind, binders, of(r.lhs), of(r.rhs))

    funs = tuple(
        FunDef(functions[fd.name], fd.args, fd.ret, fd.rec_arg, tuple((of(a), of(b)) for a, b in fd.eqs))
        for fd in s.theory.funs
    )
    t = s.theorem
    hyp = t.hyp and tuple(map(of, t.hyp))
    theory = Theory(s.theory.id, funs, tuple(Lemma(rule(x.rule), x.proof) for x in s.theory.lemmas), ())
    g = s.goal
    goal = Goal(pairs(g.vars), tuple(map(rule, g.hyps)), tuple(map(rule, g.ihs)), of(g.lhs), of(g.rhs))
    return state_of(replace(t, vars=pairs(t.vars), hyp=hyp, lhs=of(t.lhs), rhs=of(t.rhs)), theory, goal)


class RenamingTest(unittest.TestCase):
    def test_names_do_not_matter(self):
        for s in STATES:
            other = renamed(s)
            self.assertNotEqual(s.goal, other.goal)
            self.assertEqual(en.encode_state(s, 7, 192, 128), en.encode_state(other, 7, 192, 128))

    def test_definitions_do(self):
        t = theorem("f0 v0 v1", "v0")
        other = fun("f0", "NN", "N", 0, ("f0 Z p0", "p0"), ("f0 S p0 p1", "S S f0 p0 p1"))
        a, b = (state_of(t, Theory("T0", (fd,), (), ())) for fd in (ADD, other))
        self.assertNotEqual(en.encode_state(a, 7, 192, 128).defs, en.encode_state(b, 7, 192, 128).defs)

    def test_actions_keep_their_fields(self):
        t = theorem("f0 v0 v1", "v0")
        s = replace(state_of(t, THEORY), actions=(Action("ind", "v0", gen=("v1",)), Action("ind", "v1")))
        rows = en.encode_state(s, 0, 192, 128).actions
        self.assertEqual([row[2] for row in rows], [1, 0])
        self.assertNotEqual(rows[0][4], rows[1][4])


if __name__ == "__main__":
    unittest.main()
