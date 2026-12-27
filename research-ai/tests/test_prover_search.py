"""Search and symbolic policies of the prover. Lean is replaced by a stub except in `LeanTest`."""

import contextlib
import json
import math
import random
import sys
import unittest
from dataclasses import dataclass, replace
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import prover_golden as golden  # noqa: E402
import prover_lean  # noqa: E402

from cartesian_ai.prover import engine, policy, search  # noqa: E402
from cartesian_ai.prover import theories as th  # noqa: E402
from cartesian_ai.prover.engine import exact_key  # noqa: E402
from cartesian_ai.prover.prover_data import teach  # noqa: E402
from cartesian_ai.prover.render import check_script  # noqa: E402
from cartesian_ai.prover.search import Budget, prove, prove_many, search_many  # noqa: E402
from cartesian_ai.prover.terms import Theorem, subterms  # noqa: E402


def sampled(count):
    """Theories with up to three theorems each."""
    out = []
    for i in range(count):
        rng = random.Random(f"search tests {i}")
        theory = th.sample_theory(rng, th.GenConfig(), lambda fd, earlier: True, f"T{i + 1}")
        if theory is None:
            continue
        found, refuted = th.explore(theory, rng, replace(th.GenConfig(), max_terms=800))
        theory = replace(theory, theorems=tuple(th.select(found, rng, 3, 0.3)))
        out.append((theory, refuted))
    return out


SAMPLED = sampled(14)
GOLDEN, _ = golden.golden_theory()
ITEMS = [(t, theory) for theory in [GOLDEN, *(theory for theory, _ in SAMPLED)] for t in theory.theorems]


def tree_nodes(tree):
    yield tree
    for kid in tree.kids:
        yield from tree_nodes(kid)


def frequencies():
    """A plausible table of frequencies; the values do not matter for these tests."""
    return {"norm": [90, 100], "ind rec": [20, 100], "ind gen rec": [30, 100], "rw ih ltr goal": [80, 100]}


def linear_params():
    return {
        "action_features": policy.ACTION_FEATURES,
        "goal_features": policy.GOAL_FEATURES,
        "counts": frequencies(),
        "weights": [1.0, *[0.1] * (len(policy.ACTION_FEATURES) - 1)],
        "value": [[0.1 * k, 0, 0.2 * k, 0, 0, 0, 0, 0] for k in range(7)],
    }


def policies():
    counts = frequencies()
    return [
        policy.Uniform(),
        policy.BreadthFirst(),
        policy.Frequency(counts),
        policy.GoalSize(0.2),
        policy.Frequency(counts, 0.1),
        policy.Linear(linear_params(), 0.1),
    ]


class Oracle:
    """Knows one proof. `sign` 1 ranks its actions first, `sign` -1 ranks them last."""

    forward_calls = 0

    def __init__(self, tree, sign):
        self.name = "oracle"
        self.right = {exact_key(n.goal): n.action for n in tree_nodes(tree) if n.action is not None}
        self.sign = sign

    def score(self, states):
        out = []
        for s in states:
            right = self.right.get(exact_key(s.goal))
            good, other = (0.0, -9.0) if self.sign > 0 else (-9.0, 0.0)
            out.append(([good if a == right else other for a in s.actions], 0.0))
        return out


class OracleTest(unittest.TestCase):
    def test_oracle_and_reverse(self):
        """The ranking of the policy decides how many calls a proof takes."""
        used = longer = 0
        for t, theory in ITEMS:
            taught = teach(t, theory, 256)
            if not taught.search.root.proved or taught.search.root.closer is not None:
                continue
            tree = taught.search.tree()
            steps = len({exact_key(n.goal) for n in tree_nodes(tree) if n.action is not None})
            forward = prove(t, theory, Oracle(tree, 1), Budget(256), 0)
            self.assertTrue(forward.closed)
            self.assertEqual(forward.calls, steps, t.id)
            backward = prove(t, theory, Oracle(tree, -1), Budget(256), 0)
            self.assertNotEqual(forward.trace_sha256, backward.trace_sha256)
            used += 1
            # Some theorems with at most three steps have a second proof of the same length.
            if steps > 3:
                self.assertTrue(not backward.closed or backward.calls > steps, t.id)
                longer += 1
        self.assertGreater(used, 30)
        self.assertGreater(longer, 10)


def exhaustive_cost(node, memo):
    """The definition of the cost, evaluated from scratch without the incremental state of the search."""
    if node.index >= 0 and node.index in memo:
        return memo[node.index]
    if node.closer is not None:
        return 0, True
    if node.actions is None:
        return 0, False
    costs, proved = [], False
    for i in range(len(node.actions)):
        if i not in node.executed:
            costs.append(node.base[i] + node.h)
        elif node.executed[i] is not None:
            kids = [exhaustive_cost(k, memo) for k in node.executed[i]]
            proved = proved or all(p for _, p in kids)
            costs.append(node.base[i] + sum(c for c, _ in kids))
    result = (0, True) if proved else (min([*costs, search.INFINITE]), False)
    memo[node.index] = result
    return result


@dataclass(frozen=True)
class Edge:
    kind: str
    kids: tuple
    src: str = ""
    rev: bool = False
    place: str = "g"
    pos: int = 0


class ToyEngine:
    """An AND/OR graph over numbers in place of goals. `0` is the root; closed goals are given."""

    def __init__(self, graph, closed):
        self.graph = graph
        self.closed = closed
        self.truncated = 0

    def initial_goal(self, t):
        return 0, "rfl" if 0 in self.closed else None

    def exact_key(self, g):
        return str(g)

    def legal_actions(self, g, rules, cap):
        return list(self.graph[g])[:cap]

    def apply(self, g, a, rules):
        return engine.Outcome(a.kids, tuple("rfl" if k in self.closed else None for k in a.kids))

    def provable(self):
        done = set(self.closed)
        while True:
            new = {g for g, edges in self.graph.items() if any(set(e.kids) <= done for e in edges)} - done
            if not new:
                return done
            done |= new


class RandomPolicy:
    """Reproducible priors and estimates that depend on the goal only."""

    name = "random"
    forward_calls = 0

    def score(self, states):
        out = []
        for s in states:
            rng = random.Random(repr(s.goal))
            out.append(([-3 * rng.random() for _ in s.actions], 2 * rng.random()))
        return out


def toy_graph(rng, size):
    graph = {
        g: tuple(
            Edge("rw", tuple(rng.randrange(size) for _ in range(rng.choice((1, 1, 2, 3)))), src=str(i))
            for i in range(rng.randrange(5))
        )
        for g in range(size)
    }
    return ToyEngine(graph, {g for g in range(1, size) if rng.random() < 0.15})


NOTHING = Theorem("T1.s1", "T1", (), None, ("Z",), ("Z",), ())


class CostTest(unittest.TestCase):
    def drive(self, found, policy_, check):
        """Runs a search and calls `check` before each decision."""
        run = found.run()
        try:
            state = next(run)
            while True:
                check(found)
                (answer,) = policy_.score([state])
                state = run.send(answer)
        except StopIteration:
            check(found)

    def check(self, found):
        memo = {}
        for n in found.nodes:
            self.assertEqual((n.cost, n.proved), exhaustive_cost(n, memo))
        # A topological order exists, so the graph has no cycle.
        waiting = {n.index: {p.index for p in n.parents} for n in found.nodes}
        while waiting:
            free = [i for i, above in waiting.items() if not above & waiting.keys()]
            self.assertTrue(free, "cycle")
            for i in free:
                del waiting[i]

    def test_costs_match_exhaustive_evaluation_on_toy_graphs(self):
        rng = random.Random(1)
        theory = th.Theory("T1", (), (), ())
        shared = proved = missed = copied = 0
        for _ in range(1500):
            toy = toy_graph(rng, rng.randrange(2, 14))
            with mock.patch.object(search, "engine", toy):
                found = search.Search(NOTHING, theory, Budget(400), 0)
                self.drive(found, RandomPolicy(), self.check)
            shared += any(len(n.parents) > 1 for n in found.nodes)
            copied += len({n.key for n in found.nodes}) < len(found.nodes)
            if found.root.proved:
                self.assertIn(0, toy.provable())
                proved += 1
            else:
                missed += 0 in toy.provable()
        self.assertGreater(shared, 50)
        self.assertGreater(proved, 250)
        # Without the copies that a search makes before it gives up, some provable roots would stay open.
        self.assertGreater(copied, 50)
        self.assertEqual(missed, 0)

    def test_costs_match_exhaustive_evaluation_on_theorems(self):
        for t, theory in ITEMS[::9]:
            for gd in policies():
                found = search.Search(t, theory, Budget(30), 3, getattr(gd, "c0", 0.5), hasattr(gd, "random_ties"))
                self.drive(found, gd, self.check)


class CycleTest(unittest.TestCase):
    def test_a_goal_first_met_below_another_can_still_use_it(self):
        """The root needs K and X. X is met below K first, and its only proof uses K, which has another proof."""
        root, k, x, closed = range(4)
        toy = ToyEngine(
            {
                root: (Edge("rw", (k, x)),),
                k: (Edge("rw", (x,), src="1"), Edge("rw", (closed,), src="2")),
                x: (Edge("rw", (k,), src="3"),),
            },
            {closed},
        )

        class KeepOrder(RandomPolicy):
            def score(self, states):
                return [([-0.1 * i for i in range(len(s.actions))], 0.0) for s in states]

        with mock.patch.object(search, "engine", toy):
            found = search.Search(NOTHING, th.Theory("T1", (), (), ()), Budget(50), 0)
            CostTest().drive(found, KeepOrder(), CostTest().check)
        self.assertTrue(found.root.proved)

    def test_a_goal_that_only_leads_to_itself_stays_open(self):
        toy = ToyEngine({0: (Edge("rw", (1,)),), 1: (Edge("rw", (0,)), Edge("rw", (1,), src="1"))}, set())
        with mock.patch.object(search, "engine", toy):
            found = search.Search(NOTHING, th.Theory("T1", (), (), ()), Budget(50), 0)
            CostTest().drive(found, RandomPolicy(), CostTest().check)
        self.assertEqual((found.root.proved, found.calls, len(found.nodes)), (False, 3, 2))


class SelectionTest(unittest.TestCase):
    """The order in which goals are scored and actions executed, against the rule of section 9 written out again."""

    @staticmethod
    def chosen(found):
        """The goal and action at which the path of cheapest actions from the root ends; no action if it has no score."""
        node = found.root
        while node.actions is not None:

            def cost(i, node=node):
                if i not in node.executed:
                    return node.base[i] + node.h
                kids = node.executed[i]
                return search.INFINITE if kids is None else node.base[i] + sum(k.cost for k in kids)

            i = min(range(len(node.actions)), key=lambda i: (cost(i), i))
            if i not in node.executed:
                return node.goal, node.actions[i]
            kids = [k for k in node.executed[i] if not k.proved]
            fresh = [k for k in kids if k.actions is None]
            node = fresh[0] if fresh else sorted(kids, key=lambda k: -k.cost)[0]
        return node.goal, None

    def test_order_of_steps(self):
        rng = random.Random(6)
        steps = by_cost = 0
        for _ in range(400):
            toy = toy_graph(rng, rng.randrange(4, 14))
            just_scored = []

            def on_step(g, a, out):
                nonlocal steps, by_cost
                steps += 1
                if just_scored:
                    self.assertEqual(g, just_scored.pop())
                else:
                    by_cost += 1
                    self.assertEqual((g, a), self.chosen(found))

            with mock.patch.object(search, "engine", toy):
                found = search.Search(NOTHING, th.Theory("T1", (), (), ()), Budget(60), 0, on_step=on_step)
                run = found.run()
                with contextlib.suppress(StopIteration):
                    state = next(run)
                    while True:
                        goal, action = self.chosen(found)
                        self.assertEqual((goal, action), (state.goal, None))
                        just_scored[:] = [goal] if state.actions else []
                        state = run.send(RandomPolicy().score([state])[0])
        self.assertGreater(by_cost, 300)
        self.assertGreater(steps, by_cost)

    def test_goals_below_different_numbers_of_inductions_are_not_shared(self):
        """Otherwise the limit on nested inductions would depend on the order of discovery."""
        toy = ToyEngine({0: (Edge("ind", (1,)), Edge("rw", (1,))), 1: (Edge("rw", (2,)),), 2: ()}, set())
        with mock.patch.object(search, "engine", toy):
            found = search.Search(NOTHING, th.Theory("T1", (), (), ()), Budget(50), 0)
            CostTest().drive(found, RandomPolicy(), CostTest().check)
        self.assertEqual({n.inductions for n in found.nodes if n.key == "1"}, {0, 1})

    def test_cut_lists_are_counted(self):
        for listed, cut in ((engine.MAX_ACTIONS, 0), (engine.MAX_ACTIONS + 1, 1)):
            toy = ToyEngine({0: tuple(Edge("rw", (1,), src=str(i)) for i in range(listed)), 1: ()}, set())
            with mock.patch.object(search, "engine", toy):
                r = prove(NOTHING, th.Theory("T1", (), (), ()), policy.BreadthFirst(), Budget(200), 0)
            self.assertEqual((r.truncated_states, r.calls), (cut, engine.MAX_ACTIONS))

    def test_costs_are_rounded_to_thousandths(self):
        class Fixed(RandomPolicy):
            def score(self, states):
                return [([-0.1234, -0.5], 0.0456) for _ in states]

        toy = ToyEngine({0: (Edge("rw", (1,)), Edge("rw", (1,), src="1")), 1: ()}, set())
        with mock.patch.object(search, "engine", toy):
            found = search.Search(NOTHING, th.Theory("T1", (), (), ()), Budget(0), 0)
            found._set_score(found.root, found._state(found.root), *Fixed().score([0])[0])
        self.assertEqual((found.root.base, found.root.h), ([623, 1000], 46))


class SizeTest(unittest.TestCase):
    def test_sizes_and_trees_are_the_shortest_known(self):
        """Goals that were proved in two ways: the size of a proof, and the tree that is rendered, take the shorter."""
        rng = random.Random(2)
        theory = th.Theory("T1", (), (), ())
        choices = 0
        for _ in range(1500):
            toy = toy_graph(rng, rng.randrange(4, 14))
            with mock.patch.object(search, "engine", toy):
                found = search.Search(NOTHING, theory, Budget(400), 0)
                CostTest().drive(found, RandomPolicy(), lambda _: None)
            memo = {}

            def size(n, memo=memo):
                if n.closer is not None:
                    return 0
                if n.index not in memo:
                    ways = [ks for ks in n.executed.values() if ks is not None and all(k.proved for k in ks)]
                    memo[n.index] = sorted(1 + sum(size(k) for k in ks) for ks in ways)
                return memo[n.index][0]

            sizes = found.proof_sizes()
            for n in found.nodes:
                if n.proved and n.closer is None:
                    self.assertEqual(sizes[n.index], size(n))
            choices += sum(len(set(ways)) > 1 for ways in memo.values())
            if found.root.proved and found.root.closer is None:
                self.assertEqual(sum(n.action is not None for n in tree_nodes(found.tree())), sizes[0])
        self.assertGreater(choices, 20)


class FairnessTest(unittest.TestCase):
    """Every policy gets the same budget, limits and order of ties."""

    def test_each_execution_costs_one_call(self):
        """Calls are counted outside the search. A policy that ran the engine itself would be noticed as well."""
        for gd in policies():
            for t, theory in ITEMS[::9]:
                with mock.patch.object(engine, "apply", side_effect=engine.apply) as apply:
                    steps = []
                    r = prove(t, theory, gd, Budget(60), 0, on_step=lambda *step: steps.append(step))
                self.assertEqual((apply.call_count, len(steps)), (r.calls, r.calls), gd.name)
                self.assertLessEqual(r.calls, 60)

    def test_an_open_search_spends_its_whole_budget(self):
        spent = [r.calls for gd in policies() for r in prove_many(ITEMS[::5], gd, Budget(20), 0) if not r.closed]
        self.assertGreater(spent.count(20), 10)
        self.assertLessEqual(max(spent), 20)

    def test_depth_limit(self):
        """A chain whose last goal is closed: the goals at depth 0 to 24 may be expanded, one below them may not."""
        for length, proved in ((engine.MAX_DEPTH + 1, True), (engine.MAX_DEPTH + 2, False)):
            toy = ToyEngine({i: (Edge("rw", (i + 1,)),) for i in range(length)}, {length})
            with mock.patch.object(search, "engine", toy):
                found = search.Search(NOTHING, th.Theory("T1", (), (), ()), Budget(50), 0)
                CostTest().drive(found, RandomPolicy(), CostTest().check)
            self.assertEqual((found.root.proved, found.calls), (proved, engine.MAX_DEPTH + 1))

    def test_ties_go_to_the_lower_index(self):
        """Only `uniform` breaks ties at random, as its specification says."""
        for gd in policies():
            random_order = 0
            for found, _ in search_many(ITEMS[::9], gd, Budget(20), 0):
                for n in found.nodes:
                    if n.actions:
                        random_order += n.order != sorted(range(len(n.actions)), key=lambda i: (n.base[i], i))
            self.assertEqual(random_order > 0, gd.name == "uniform", gd.name)

    def test_breadth_first_costs(self):
        """Every action costs 1 and nothing is estimated, so a goal costs the number of steps that it still needs."""
        ((found, _),) = search_many(ITEMS[:1], policy.BreadthFirst(), Budget(20), 0)
        self.assertEqual({b for n in found.nodes for b in n.base}, {1000})
        self.assertEqual({n.h for n in found.nodes}, {0})


class SearchTest(unittest.TestCase):
    def test_equal_runs_and_widths(self):
        items = ITEMS[::3]
        for gd in policies():
            one = prove_many(items, gd, Budget(40), 7, 1)
            many = prove_many(items, gd, Budget(40), 7, 8)
            for a, b in zip(one, many):
                self.assertEqual(replace(a, seconds=0), replace(b, seconds=0))
                self.assertEqual(a.forward_calls, 0)
                self.assertLessEqual(a.calls, 40)

    def test_seed_changes_only_the_uniform_policy(self):
        items = ITEMS[::3]
        for gd in policies():
            traces = [[r.trace_sha256 for r in prove_many(items, gd, Budget(30), seed)] for seed in (1, 2)]
            self.assertEqual(traces[0] != traces[1], gd.name == "uniform", gd.name)

    def test_policies_give_different_traces(self):
        traces = {gd.name: tuple(r.trace_sha256 for r in prove_many(ITEMS, gd, Budget(30), 0)) for gd in policies()}
        self.assertEqual(len(traces), 6)
        self.assertEqual(len(set(traces.values())), 6)

    def test_breadth_first_expands_in_order_of_depth(self):
        t, theory = next(x for x in ITEMS if not prove(*x, policy.BreadthFirst(), Budget(60), 0).closed)
        ((found, _),) = search_many([(t, theory)], policy.BreadthFirst(), Budget(200), 0)
        self.assertEqual(len(found.root.executed), len(found.root.actions))

    def test_limits_of_a_branch(self):
        depth = inductions = 0
        for gd in policies()[:4]:
            for found, _ in search_many(ITEMS[::4], gd, Budget(200), 0):
                for n in found.nodes:
                    depth = max(depth, n.depth)
                    inductions = max(inductions, n.inductions)
                    if n.inductions == engine.MAX_INDUCTIONS and n.actions is not None:
                        self.assertFalse(any(a.kind == "ind" for a in n.actions))
        self.assertLessEqual(depth, engine.MAX_DEPTH)
        self.assertLessEqual(inductions, engine.MAX_INDUCTIONS)

    def test_time_budget(self):
        t, theory = next(x for x in ITEMS if not prove(*x, policy.Uniform(), Budget(60), 0).closed)
        clock = mock.Mock(perf_counter=mock.Mock(side_effect=(0.01 * i for i in range(10**6))))
        for gd in policies():
            with mock.patch.object(search, "time", clock):
                r = prove(t, theory, gd, Budget(60, seconds=0.095), 0)
            self.assertEqual((r.closed, r.calls), (False, 9), gd.name)

    def test_false_conjectures_stay_open(self):
        count = 0
        for theory, refuted in SAMPLED:
            wrong = [r.theorem for r in refuted[:2]]
            for gd in policies():
                for r in prove_many([(t, theory) for t in wrong], gd, Budget(100), 0):
                    self.assertFalse(r.closed, r.theorem)
                    count += 1
        self.assertGreater(count, 60)

    def test_verdict_of_the_checker_decides(self):
        class Stub:
            def __init__(self, ok):
                self.ok = ok
                self.asked = []

            def check(self, theory, name, stmt, src):
                self.asked.append((theory, name, stmt))
                return self

        items = ITEMS[-24:]
        plain = prove_many(items, policy.GoalSize(), Budget(64), 0)
        self.assertFalse(any(r.solved for r in plain))
        yes, no = Stub(True), Stub(False)
        accepted = prove_many(items, policy.GoalSize(), Budget(64), 0, checker=yes)
        refused = prove_many(items, policy.GoalSize(), Budget(64), 0, checker=no)
        self.assertEqual([r.solved for r in accepted], [r.closed for r in plain])
        self.assertGreater(len(yes.asked), 5)
        theory, name, stmt = yes.asked[0]
        self.assertEqual((name.replace(".s", ".Stmt"), name.partition(".")[0]), (f"{stmt}_1", theory))
        self.assertFalse(any(r.solved for r in refused))
        self.assertEqual(sum(r.verdict == "rejected" for r in refused), len(no.asked))

    def test_policy_errors_are_not_hidden(self):
        class Short(policy.Uniform):
            def score(self, states):
                return [([0.0], 0.0) for _ in states]

        with self.assertRaises(ValueError):
            prove(*ITEMS[0], Short(), Budget(8), 0)


class PolicyTest(unittest.TestCase):
    def states(self):
        seen = []

        class Record(policy.Uniform):
            def score(self, states):
                seen.extend(states)
                return super().score(states)

        prove_many(ITEMS[::2], Record(), Budget(25), 0)
        return seen

    def test_priors_are_distributions(self):
        states = self.states()
        for gd in policies():
            if gd.name == "bfs":
                continue
            for s, (priors, h) in zip(states, gd.score(states)):
                self.assertEqual(len(priors), len(s.actions))
                self.assertGreaterEqual(h, 0)
                if priors:
                    self.assertAlmostEqual(sum(map(math.exp, priors)), 1.0, places=9)

    def test_formulas_of_the_baselines(self):
        """The table of section 9, computed again. A baseline that is weaker than stated would flatter the network."""

        def tokens(t):
            return 1 + sum(map(tokens, t[1:]))

        counts = frequencies()
        uniform, bfs, freq, size, freq_size, linear = policies()
        blank = policy.Linear({**linear_params(), "weights": [1.0, *[0.0] * (len(policy.ACTION_FEATURES) - 1)]}, 0.5)
        classes = set()
        for s in self.states():
            g, n = s.goal, len(s.actions)
            goal = sum(tokens(x) for x in (g.lhs, g.rhs, *(side for h in g.hyps for side in (h.lhs, h.rhs))))
            self.assertEqual(bfs.score([s]), [([0.0] * n, 0.0)])
            self.assertEqual(uniform.score([s]), [([-math.log(max(n, 1))] * n, 0.0)])
            self.assertEqual(size.score([s]), [([-math.log(max(n, 1))] * n, 0.2 * goal)])
            rec = {fd.name: fd.rec_arg for fd in s.theory.funs}
            below = [t for side in (g.lhs, g.rhs) for t in subterms(side) if t[0] in rec]
            recursive = {t[1 + rec[t[0]]][0] for t in below}
            weights = []
            for a in s.actions:
                name = a.kind
                if a.kind in ("ind", "cas"):
                    name += " gen" * bool(a.gen) + " rec" * (a.src in recursive)
                elif a.kind == "rw":
                    source = {"f": "def", "s": "def", "l": "lem", "h": "hyp", "i": "ih"}[a.src[0]]
                    name = f"rw {source} {'rtl' if a.rev else 'ltr'} {'goal' if a.place == 'g' else 'hyp'}"
                classes.add(name)
                good, listed = counts.get(name, (0, 0))
                weights.append((good + 1) / (listed + 2))
            expected = [math.log(w / sum(weights)) for w in weights]
            for gd, h in ((freq, 0.0), (freq_size, 0.1 * goal)):
                ((priors, estimate),) = gd.score([s])
                self.assertAlmostEqual(estimate, h)
                self.assertTrue(all(abs(x - y) < 1e-9 for x, y in zip(priors, expected, strict=True)))
            # With the weight of the frequency alone, the linear policy is `freq`.
            ((priors, estimate),) = blank.score([s])
            self.assertTrue(all(abs(x - y) < 1e-9 for x, y in zip(priors, expected, strict=True)))
            f = policy.goal_features(s)
            bins = [math.exp(sum(w * x for w, x in zip(row, f, strict=True))) for row in blank.value]
            self.assertAlmostEqual(estimate, 0.5 * sum(b * v for b, v in zip(bins, policy.BIN_VALUES)) / sum(bins))
        self.assertTrue({"norm", "ind rec", "ind gen rec", "rw ih ltr goal"} <= classes, classes)

    def test_value_bins(self):
        self.assertEqual([policy.value_bin(n) for n in (1, 2, 3, 4, 5, 8, 9, 16, 17, 400, None)],
                         [0, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6])  # fmt: skip

    def test_fitted_models_learn_which_class_is_good(self):
        """In this data `norm` is right wherever it is listed, and otherwise the first induction."""
        samples = []
        for s in self.states():
            good = [i for i, a in enumerate(s.actions) if a.kind == "norm"]
            good = good or [i for i, a in enumerate(s.actions) if a.kind == "ind"][:1]
            samples.append((s, good, 3 if good and s.goal.ihs else 9 if good else None))
        counts = policy.fit_frequency((s, g) for s, g, _ in samples if g)
        self.assertEqual(counts["norm"][0], counts["norm"][1])
        params = json.loads(json.dumps(policy.fit_linear(samples, counts, epochs=6)))
        losses = params["losses"]
        self.assertLess(losses[-1][0], losses[0][0])
        self.assertLess(losses[-1][1], losses[0][1])
        self.assertEqual(params, json.loads(json.dumps(policy.fit_linear(samples, counts, epochs=6))))
        for gd in (policy.Frequency(params["counts"]), policy.Linear(params)):
            right = total = 0
            for s, good, _ in samples:
                if good and s.actions[good[0]].kind == "norm":
                    ((priors, _),) = gd.score([s])
                    right += max(range(len(priors)), key=priors.__getitem__) == good[0]
                    total += 1
            self.assertGreater(right, 0.95 * total, gd.name)

    def test_linear_refuses_other_features(self):
        with self.assertRaises(ValueError):
            policy.Linear({"action_features": ["x"], "goal_features": [], "counts": {}, "weights": [], "value": []})

    def test_size_change_and_depth_of_a_rewrite(self):
        t, theory = GOLDEN.theorems[0], GOLDEN
        g = engine.initial_goal(t)[0]
        rules = th.theory_rules(theory)
        checked = 0
        for s in [s for s in self.states() if s.theory is GOLDEN][:200]:
            goal = policy.goal_features(s)
            rows = policy.action_features(s, [0.0] * len(s.actions), goal)
            for a, row in zip(s.actions, rows):
                if a.kind != "rw" or a.place != "g":
                    continue
                kid = engine.apply(s.goal, a, s.rules).kids[-1]
                change = sum(map(policy.size, (kid.lhs, kid.rhs))) - policy.size(s.goal.lhs) - policy.size(s.goal.rhs)
                found = dict(row).get(policy._F["size change"], 0.0)
                self.assertEqual(found, max(-2.0, min(2.0, change / 8)))
                whole = a.pos in (0, policy.size(s.goal.lhs))
                self.assertEqual(policy._F["whole side"] in dict(row), whole)
                checked += 1
        self.assertGreater(checked, 100)
        self.assertTrue(engine.legal_actions(g, rules))


class LeanTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        prover_lean.require_lean(server=True)

    def test_lean_accepts_what_the_search_closes(self):
        from cartesian_ai.prover.lean_server import LeanServer

        closed = 0
        with LeanServer() as server:
            for theory in [GOLDEN, *(theory for theory, _ in SAMPLED)]:
                server.load(theory)
                for gd in policies():
                    results = prove_many([(t, theory) for t in theory.theorems], gd, Budget(80), 0, checker=server)
                    for r in results:
                        self.assertEqual(r.solved, r.closed, (r.theorem, gd.name, r.script))
                        if r.closed:
                            check_script(next(t for t in theory.theorems if t.id == r.theorem), r.script)
                        closed += r.closed
        self.assertGreater(closed, 100)


if __name__ == "__main__":
    unittest.main()
