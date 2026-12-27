"""Statistics, gates, test lock and pipeline of the prover benchmark. Nothing here needs PyTorch."""

import contextlib
import copy
import dataclasses
import importlib.util
import io
import json
import math
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import prover_stub  # noqa: E402
from cartesian_ai.evaluate import wilson_interval  # noqa: E402
from cartesian_ai.prover import pipeline, policy, prover_bench, prover_check, prover_data, stats  # noqa: E402
from cartesian_ai.prover import theories as gen  # noqa: E402
from cartesian_ai.prover.lean_server import AutoResult, CheckResult  # noqa: E402
from cartesian_ai.prover.prover_bench import LockError, Setup, call_jobs, rows_of, run_jobs  # noqa: E402
from cartesian_ai.prover.search import SearchResult  # noqa: E402
from cartesian_ai.prover.terms import Theory  # noqa: E402
from prover_lean import require_lean  # noqa: E402

QUIET = {"log": lambda _: None}


class StatisticsTest(unittest.TestCase):
    def test_bootstrap_coverage(self):
        """Theories share a random effect, so an interval that ignores them would be too narrow."""
        truth, spread = 0.1, 0.25
        rng = random.Random(1)
        hits = {True: 0, False: 0}
        trials = 300
        for trial in range(trials):
            a, b, theory = [], [], []
            for i in range(120):
                shift = truth + rng.choice((-spread, spread))
                for _ in range(2):
                    # The outcomes differ by 1 with probability |shift|, so the mean difference is `shift`.
                    d = math.copysign(1, shift) if rng.random() < abs(shift) else 0
                    a.append(float(d > 0))
                    b.append(float(d < 0))
                    theory.append(str(i))
            for grouped in hits:
                clusters = theory if grouped else [str(i) for i in range(len(a))]
                r = stats.paired_difference(a, b, clusters, resamples=400, seed=trial)
                hits[grouped] += r["low"] <= truth <= r["high"]
        self.assertGreaterEqual(hits[True] / trials, 0.91)
        self.assertLessEqual(hits[True] / trials, 0.985)
        self.assertLess(hits[False], hits[True])

    def test_equal_methods_give_no_difference(self):
        a = [float(i % 3 == 0) for i in range(60)]
        r = stats.paired_difference(a, a, [str(i // 2) for i in range(60)])
        self.assertEqual((r["difference"], r["low"], r["high"]), (0, 0, 0))

    def test_wider_level_gives_wider_interval(self):
        rng = random.Random(3)
        a, b = [[float(rng.random() < p) for _ in range(240)] for p in (0.6, 0.5)]
        clusters = [str(i // 2) for i in range(240)]
        narrow, wide = (stats.paired_difference(a, b, clusters, level) for level in (0.95, 0.975))
        self.assertLessEqual(wide["low"], narrow["low"])
        self.assertGreaterEqual(wide["high"], narrow["high"])
        self.assertLess(wide["low"], narrow["difference"])

    def test_width_of_the_interval(self):
        """Close to the normal interval where that one is right: many theories, a difference that is not rare."""
        rng = random.Random(5)
        a, b = [[float(rng.random() < p) for _ in range(800)] for p in (0.6, 0.5)]
        d = [x - y for x, y in zip(a, b)]
        mean = sum(d) / len(d)
        error = math.sqrt(sum((x - mean) ** 2 for x in d)) / len(d)
        for level, z in ((0.95, 1.960), (0.975, 2.241)):
            r = stats.paired_difference(a, b, [str(i) for i in range(800)], level)
            self.assertAlmostEqual((mean - r["low"]) / error, z, delta=0.08)
            self.assertAlmostEqual((r["high"] - mean) / error, z, delta=0.08)

    def test_mcnemar(self):
        self.assertEqual(stats.mcnemar([1, 0], [1, 0])["p"], 1.0)
        # 5 against 0: 2 / 2^5. 7 against 1: 2 (1 + 8) / 2^8.
        self.assertAlmostEqual(stats.mcnemar([1] * 5, [0] * 5)["p"], 2 / 32)
        self.assertAlmostEqual(stats.mcnemar([1] * 7 + [0], [0] * 7 + [1])["p"], 18 / 256)
        self.assertEqual(stats.mcnemar([1, 0], [0, 1])["p"], 1.0)
        self.assertEqual(stats.mcnemar([1] * 3000, [0] * 3000)["p"], 0.0)

    def test_coverage_of_rates(self):
        """Two theorems of a theory agree more often than chance (correlation 0.36, as measured on validation)."""
        rng = random.Random(4)
        truth, together, trials = 0.6, 0.36, 2000
        clusters = [str(i // 2) for i in range(240)]
        hits = plain = 0
        for _ in range(trials):
            values = []
            for _ in range(120):
                first = rng.random() < truth
                values += [first, first if rng.random() < together else rng.random() < truth]
            r = stats.rate(values, clusters)
            hits += r["low"] <= truth <= r["high"]
            low, high = wilson_interval(sum(values), len(values))
            plain += low <= truth <= high
        self.assertGreaterEqual(hits / trials, 0.935)
        self.assertLessEqual(hits / trials, 0.965)
        self.assertLess(plain / trials, 0.92)

    def test_rate_of_independent_theorems(self):
        values = [i % 4 == 0 for i in range(240)]
        r = stats.rate(values, list(map(str, range(240))))
        self.assertAlmostEqual(r["design_effect"], 240 / 239)
        self.assertAlmostEqual(r["low"], wilson_interval(60, 240)[0], places=3)
        # Pairs that are always solved together are worth half their number.
        r = stats.rate([i % 4 < 2 for i in range(240)], [str(i // 2) for i in range(240)])
        self.assertAlmostEqual(r["low"], wilson_interval(60, 120)[0], places=2)
        for value in (0.0, 1.0):
            r = stats.rate([value] * 240, clusters := [str(i // 2) for i in range(240)])
            self.assertEqual((r["low"], r["high"]), wilson_interval(240 * value, len(clusters)))

    def test_wilson_at_the_ends(self):
        low, high = wilson_interval(0, 240)
        self.assertEqual(low, 0)
        self.assertAlmostEqual(high, 0.0158, places=4)
        low, high = wilson_interval(240, 240)
        self.assertAlmostEqual(low, 1 - 0.0158, places=4)
        self.assertEqual(high, 1)


# Synthetic rows

THEORIES = 120
COPY = "copy of uniform"
SOLVED_AT = {  # share of theorems solved within 64 and 256 calls
    "uniform": (0.35, 0.50),
    "bfs": (0.45, 0.55),
    "freq": (0.50, 0.60),
    "size": (0.48, 0.58),
    "freq_size": (0.52, 0.62),
    "linear": (0.55, 0.65),
    "neural": (0.75, 0.85),
    "neural_policy_only": (0.70, 0.80),
    "neural_goal_blind": (0.40, 0.55),
    "neural_untrained": (0.30, 0.45),
}
TIMED = {"neural": 0.9, "linear": 0.7, "freq_size": 0.65}
AUTOMATION = {"simp": 0.0, "simp_all": 0.0, "grind": 0.02, "omega": 0.0, "decide": 0.0, "ind_grind": 0.55}


def tiers():
    """Tier C without functions: the tables read only the names and the lemmas."""
    from cartesian_ai.prover.terms import Theorem

    part = []
    for i in range(THEORIES):
        name = f"T{200_000 + i}"
        lemmas = ("lem0",) if i % 2 else ()
        items = tuple(Theorem(f"{name}.s{j}", name, (), None, ("Z",), ("Z",), lemmas) for j in (1, 2))
        part.append(Theory(name, (), (), items))
    return {"C_defs": part}


def rows(changes=(), timed=(), automation=()):
    """One row per theorem, method and seed. The solved theorems of a method depend on its name alone."""
    calls = {**SOLVED_AT, **dict(changes)}
    seconds = {**TIMED, **dict(timed)}
    auto = {**AUTOMATION, **dict(automation)}
    ids = [t.id for theory in tiers()["C_defs"] for t in theory.theorems]
    out = []

    def add(method, seed, setting, t, at):
        row = {"tier": "C_defs", "theorem": t, "method": method, "seed": seed, "setting": setting, "value": None}
        row |= {"closed": at is not None, "solved": at is not None, "script": f"{method} {t}" if at else ""}
        row |= {"verdict": "accepted" if at else "unchecked", "calls": at or 256, "seconds": at or 4.0}
        out.append({**row, "forward_calls": 0, "trace": "", "truncated": 0})

    for method, shares in calls.items():
        for seed in prover_bench.UNIFORM_SEEDS if method == "uniform" else (0,):
            copied = shares == COPY
            early, late = SOLVED_AT["uniform"] if copied else shares
            rng = random.Random(f"{'uniform' if copied else method} {seed}")
            for t in ids:
                x = rng.random()
                add(method, seed, "calls", t, 40 if x < early else 200 if x < late else None)
    for method, share in seconds.items():
        rng = random.Random(f"4s {method}")
        for t in ids[:100]:
            add(method, 0, "4s", t, 1.0 if rng.random() < share else None)
    for method, share in auto.items():
        rng = random.Random(f"auto {method}")
        for t in ids:
            add(method, 0, "4s", t, 1.0 if rng.random() < share else None)
    return out


def report(synthetic, accepted=lambda key: bool(key)):
    steps = {"steps_executed": 90_000, "steps_accepted": 500, "steps_rejected": 0, "steps_unanswered": 0}
    out = {
        "profile": "cpu",
        "missing": [],
        "training_seeds": 1,
        "leakage": {"theorems": 0, "states": 0},
        "headroom": {"uniform": 0.51, "freq_size": 0.70},
        "soundness": prover_bench.soundness(synthetic, accepted, steps, 50),
    }
    with mock.patch.object(stats, "RESAMPLES", 400):
        out |= prover_bench.tables(synthetic, accepted, tiers())
    return out


def passed(r):
    return {gate: result["passed"] for gate, result in stats.gates(r).items()}


def claim(r):
    return stats.claim(stats.gates(r), r)


class GateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.good = report(rows())

    def test_all_gates_can_pass(self):
        self.assertEqual(set(passed(self.good).values()), {True})
        text = claim(self.good)
        self.assertIn("needs fewer proof steps than the five simple search policies and proves more theorems", text)
        self.assertNotIn(", but", text)
        self.assertIn("trained once", text)

    def test_a_network_that_copies_uniform_fails(self):
        copied = report(rows({"neural": COPY, "neural_goal_blind": COPY}))
        result = passed(copied)
        for gate in ("G3a", "G3b", "G4", "G5"):
            self.assertFalse(result[gate], gate)
        self.assertTrue(claim(copied).startswith("The network did not beat the five simple search policies."))

    def test_every_baseline_counts(self):
        """One baseline as good as the network is enough to fail G3."""
        for method in stats.G3_BASELINES:
            result = passed(report(rows({method: SOLVED_AT["neural"]})))
            self.assertEqual((result["G3a"], result["G3b"]), (False, False), method)

    def test_each_gate_depends_on_its_numbers(self):
        def changed(section, **values):
            r = copy.deepcopy(self.good)
            r[section].update(values)
            return r

        s = self.good["soundness"]
        cases = [
            ("G0", changed("soundness", accepted=s["counted"] - 1)),
            ("G0", changed("soundness", false_solved=1)),
            ("G0", changed("soundness", false_items=0)),
            ("G0", changed("soundness", steps_rejected=1)),
            ("G0", changed("soundness", steps_accepted=499)),
            ("G0", changed("soundness", mismatches=math.ceil(0.011 * s["closed"]))),
            ("G0", {**self.good, "soundness": {}}),
            ("G1", changed("leakage", states=1)),
            ("G1", {**self.good, "leakage": {}}),
            ("G2", changed("headroom", uniform=0.61)),
            ("G2", changed("headroom", uniform=0.04)),
            ("G2", changed("headroom", freq_size=0.81)),
        ]
        for gate, r in cases:
            result = passed(r)
            self.assertEqual([g for g, ok in result.items() if not ok], [gate])
            self.assertTrue(claim(r).startswith("The result is void: gate " + gate))

    def test_limits_of_the_gates(self):
        """The registered limits themselves pass, and the next possible value fails."""
        for section, passing, failing in (
            ("soundness", {"closed": 300, "mismatches": 3}, {"closed": 300, "mismatches": 4}),
            ("soundness", {"closed": 99, "mismatches": 0}, {"closed": 99, "mismatches": 1}),
            ("soundness", {"steps_executed": 90, "steps_accepted": 90}, {"steps_executed": 90, "steps_accepted": 89}),
            ("headroom", {"uniform": 0.60, "freq_size": 0.80}, {"uniform": 0.605, "freq_size": 0.80}),
            ("headroom", {"uniform": 0.05, "freq_size": 0.80}, {"uniform": 0.05, "freq_size": 0.805}),
        ):
            for values, ok in ((passing, True), (failing, False)):
                r = {**self.good, section: {**self.good[section], **values}}
                self.assertEqual(all(passed(r).values()), ok, values)

    def test_an_interval_of_another_level_fails_its_gate(self):
        r = copy.deepcopy(self.good)
        r["comparisons"]["C_defs"]["64"]["bfs"]["level"] = 0.95
        self.assertEqual([g for g, ok in passed(r).items() if not ok], ["G3a"])

    def test_a_missing_method_fails_its_gate(self):
        for method, gates in (
            ("bfs", {"G3a", "G3b"}),
            ("neural_goal_blind", {"G4"}),
            ("linear", {"G5"}),
            ("freq_size", {"G3a", "G3b", "G6"}),
        ):
            without = report([r for r in rows() if r["method"] != method])
            self.assertEqual({g for g, ok in passed(without).items() if not ok}, gates)

    def test_a_method_that_was_run_on_part_of_the_tier_fails_its_gate(self):
        """A difference on the easy half would otherwise pass for the whole tier."""
        half = {t.id for theory in tiers()["C_defs"][: THEORIES // 2] for t in theory.theorems}
        for method, gates in (("bfs", {"G3a", "G3b"}), ("linear", {"G5"})):
            part = report([r for r in rows() if r["method"] != method or r["setting"] == "4s" or r["theorem"] in half])
            self.assertGreater(part["comparisons"]["C_defs"]["256"][method]["low"], 0)
            self.assertEqual({g for g, ok in passed(part).items() if not ok}, gates)

    def test_partial_results_name_the_failure_first(self):
        early = {m: (0.3, SOLVED_AT["neural"][1]) for m in stats.G3_BASELINES}
        text = claim(report(rows({**early, "linear": SOLVED_AT["neural"]}, {"freq_size": 0.9})))
        first = text.split(". ")[0]
        self.assertIn("needs fewer proof steps", first)
        self.assertIn("not shown that it proves more theorems", first)
        self.assertIn("a linear model is as good", first)
        self.assertIn("helps per step, not per second", first)

    def test_automation_that_solves_more_is_named(self):
        self.assertNotIn("ind_grind", claim(self.good))
        text = claim(report(rows(automation={"ind_grind": 0.95})))
        self.assertIn("Lean automation solves more", text.split(". ")[1])

    def test_no_claim_without_a_complete_run(self):
        self.assertEqual(claim({**self.good, "profile": "ci"}), "none (ci profile)")
        self.assertTrue(claim({**self.good, "missing": ["stage check"]}).startswith("none (incomplete run"))

    def test_a_budget_includes_its_last_call(self):
        synthetic = [r for r in rows() if (r["method"], r["setting"]) == ("bfs", "calls")]
        for i, r in enumerate(synthetic):
            r |= {"calls": (0, 64, 65, 256)[i % 4], "solved": True, "closed": True, "script": "x"}
        rates = prover_bench.tables(synthetic, bool, tiers())["rates"]["C_defs"]
        self.assertEqual([rates[b]["bfs"]["rate"] for b in ("16", "64", "128", "256")], [0.25, 0.5, 0.75, 1.0])

    def test_rejected_proofs_do_not_count(self):
        """A proof that the final check refuses is removed from the rates and voids the result."""
        synthetic = rows()
        victim = next(r["script"] for r in synthetic if r["method"] == "neural" and r["solved"])
        r = report(synthetic, lambda key: bool(key) and key != victim)
        before, after = (x["rates"]["C_defs"]["256"]["neural"]["solved"] for x in (self.good, r))
        self.assertEqual(after, before - 1)
        self.assertFalse(passed(r)["G0"])

    def test_tables(self):
        rates = self.good["rates"]["C_defs"]
        self.assertEqual(rates["256"]["neural"]["n"], 240)
        self.assertEqual(rates["4s"]["neural"]["n"], 100)
        self.assertLess(rates["64"]["neural"]["rate"], rates["256"]["neural"]["rate"])
        # Three seeds of `uniform` enter as a mean.
        per_seed = [sum(r["solved"] for r in rows() if r["method"] == "uniform" and r["seed"] == s) for s in range(3)]
        self.assertAlmostEqual(rates["256"]["uniform"]["solved"], sum(per_seed) / 3)
        levels = self.good["comparisons"]["C_defs"]["256"]
        self.assertEqual((levels["bfs"]["level"], levels["linear"]["level"]), (0.975, 0.95))
        # Whole theories are resampled, for the intervals of differences and of rates.
        self.assertEqual({(d["theorems"], d["theories"]) for d in levels.values()}, {(240, THEORIES)})
        pairs = [{**r, "solved": r["theorem"][-4] in "02468"} for r in rows() if r["method"] == "bfs"]
        paired = prover_bench.tables(pairs, lambda _: True, tiers())["rates"]["C_defs"]["256"]["bfs"]
        self.assertAlmostEqual(paired["design_effect"], 2, delta=0.05)
        self.assertEqual(self.good["comparisons"]["C_defs"]["4s"]["freq_size"]["theorems"], 100)
        lemmas = self.good["by_lemmas"]["C_defs"]["256"]
        self.assertEqual({k: v["neural"]["n"] for k, v in lemmas.items()}, dict.fromkeys(prover_bench.STRATA, 120))
        # The published outcomes are enough to compute a rate again.
        outcomes = self.good["outcomes"]["C_defs"]
        text = prover_bench.compact(outcomes)["calls"]["neural"].split()
        self.assertEqual(len(text), len(outcomes["theorems"]))
        again = sum(c != "-" and int(c) <= 64 for c in text)
        self.assertEqual(again, rates["64"]["neural"]["solved"])


def small_tiers(count=3, first=1):
    """Generated theories with two conjectures each."""
    rng, found = random.Random(9100 + first), []
    cfg = gen.GenConfig(max_terms=300)
    while len(found) < count:
        theory = gen.sample_theory(rng, cfg, lambda *_: True, f"T{first + len(found)}")
        items = gen.conjectures(theory, rng, cfg)[:2] if theory else ()
        if len(items) == 2:
            found.append(Theory(theory.id, theory.funs, (), tuple(items)))
    return found


class Directory(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.dir = Path(temporary.name)


class LockTest(Directory):
    """Every change after the registration keeps the test locked."""

    @classmethod
    def setUpClass(cls):
        cls.tiers = {t: small_tiers(2, 10 * i + 1) for i, t in enumerate(prover_bench.TEST_TIERS)}

    def setUp(self):
        super().setUp()
        self.root, self.run_dir = self.dir / "root", self.dir / "run"
        prover_check.freeze(self.tiers, self.root)
        prover_bench.write_prereg(self.root, self.tiers, {})
        self.config = self.dir / "net.yaml"
        self.config.write_text("model:\n")
        self.checkpoint = self.run_dir / "net" / "best.json"
        for name, value in (
            ("corpus/meta.json", {}),
            ("symbolic.json", {"counts": {}, "linear": None}),
            ("checkpoints.json", {}),
            ("tuning.json", {"methods": {"neural": {"value": 0.1}}}),
            ("net/best.json", {"seed": 0, "keys": []}),
        ):
            prover_bench.write_json(self.run_dir / name, value)
        self.freeze()

    def freeze(self):
        (self.run_dir / "frozen.json").unlink(missing_ok=True)
        prover_bench.write_frozen(self.run_dir, self.root, [self.checkpoint], self.config, network="prover_stub")

    def unlock(self, commit=False):
        return prover_bench.unlock(self.run_dir, self.root, commit)

    def assert_locked(self, pattern):
        with self.assertRaisesRegex(LockError, pattern):
            self.unlock()

    def test_unchanged_files_unlock(self):
        setup, prereg, _, _ = self.unlock()
        self.assertEqual(setup.tuned, {"neural": 0.1})
        self.assertEqual(prereg["protocol"]["statistics"]["resamples"], stats.RESAMPLES)

    def test_missing_files(self):
        for path, pattern in ((self.run_dir / "frozen.json", "frozen.json"), (self.root / "prereg.json", "prereg")):
            path.unlink()
            self.assert_locked(pattern)

    def test_changed_inputs(self):
        for name in ("net/best.json", "tuning.json", "symbolic.json", "corpus/meta.json", "checkpoints.json"):
            with self.subTest(name):
                path = self.run_dir / name
                before = path.read_bytes()
                path.write_bytes(before + b" ")
                self.assert_locked(name)
                path.write_bytes(before)
        self.unlock()

    def test_changed_tier(self):
        path = self.root / "frozen" / "C_defs.jsonl"
        lines = path.read_text().splitlines(keepends=True)
        path.write_text("".join(lines[:-1]))
        self.assert_locked("C_defs")

    def test_changed_protocol(self):
        with mock.patch.object(stats, "PRIMARY_LEVEL", 0.9):
            self.assert_locked("statistics")
        with mock.patch.dict(stats.GATES, {"G3b": ("another condition", "")}):
            self.assert_locked("gates")

    def test_changed_registration(self):
        """A registration that is adapted to the code after the freeze is noticed as well."""
        path = self.root / "prereg.json"
        prover_bench.write_json(path, {**json.loads(path.read_text()), "written": "later"})
        self.assert_locked("another prereg.json")
        path.unlink()
        (self.root / "test_runs.jsonl").touch()
        with self.assertRaises(LockError):
            prover_bench.write_prereg(self.root, self.tiers, {})
            prover_bench.write_prereg(self.root, self.tiers, {})

    def test_checkpoint_trained_on_an_evaluation_theorem(self):
        key = sorted(prover_bench.held_out(self.tiers).statements)[0]
        prover_bench.write_json(self.checkpoint, {"seed": 0, "keys": [key]})
        self.freeze()
        self.assert_locked("1 statements")

    def test_uncommitted_protocol(self):
        with self.assertRaisesRegex(LockError, "not committed"):
            self.unlock(commit=True)

    def test_committed_protocol(self):
        """The history has to hold the current files. Only the record of test runs may change afterwards."""

        def git(*args):
            identity = ("-c", "user.name=test", "-c", "user.email=test@example.org", "-c", "commit.gpgsign=false")
            subprocess.run(["git", *identity, *args], cwd=self.root, check=True, capture_output=True)

        git("init")
        with self.assertRaisesRegex(LockError, "not committed"):
            self.unlock(commit=True)
        git("add", ".")
        git("commit", "-m", "register")
        (self.root / "test_runs.jsonl").touch()
        self.unlock(commit=True)
        self.assertEqual(set(prover_bench.commit_of(self.root)), {"commit", "time"})
        (self.root / "counterexamples.json").touch()
        self.assertIsNone(prover_bench.commit_of(self.root))

    def test_second_run_needs_an_option(self):
        with mock.patch.object(prover_bench, "run_jobs") as search:
            prover_bench.run_test(self.run_dir, self.root, 1, False)
            with self.assertRaisesRegex(LockError, "--repeat-test"):
                prover_bench.run_test(self.run_dir, self.root, 1, False)
            self.assertEqual(search.call_count, 1)
            prover_bench.run_test(self.run_dir, self.root, 1, False, repeat=True)
            # An interrupted run has its file of results. It is continued without the option and not counted again.
            (self.run_dir / "test").mkdir(exist_ok=True)
            (self.run_dir / "test" / "jobs.jsonl").touch()
            prover_bench.run_test(self.run_dir, self.root, 1, False)
        self.assertEqual(search.call_count, 3)
        self.assertEqual(len((self.root / "test_runs.jsonl").read_text().splitlines()), 2)

    def test_command_line_refuses(self):
        (self.run_dir / "frozen.json").unlink()
        arguments = ["--run", str(self.run_dir), "--root", str(self.root), "--tier", "test"]
        with contextlib.redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(prover_bench.main(arguments), 2)
        self.assertIn("locked", errors.getvalue())
        self.assertFalse((self.root / "test_runs.jsonl").exists())


class PlanTest(unittest.TestCase):
    def test_projection_reduces_theories_before_steps(self):
        def seconds(theories, steps):
            return theories + steps

        self.assertEqual(pipeline.fit_projection(seconds, 3000, 3000, 9000, False), (3000, 3000))
        self.assertEqual(pipeline.fit_projection(seconds, 3000, 3000, 5000, False), (2000, 3000))
        self.assertEqual(pipeline.fit_projection(seconds, 3000, 3000, 3000, False), (1000, 2000))
        self.assertEqual(pipeline.fit_projection(seconds, 3000, 3000, 0, False), (1000, 600))
        # Registered tiers fix the corpus.
        self.assertEqual(pipeline.fit_projection(seconds, 3000, 3000, 5000, True), (3000, 2000))

    def test_projection_of_the_corpus(self):
        names = ("training theories", "statement tiers", "teacher", "validation and test theories")
        took = {**dict.fromkeys(names, 1.0), "lemmas of the evaluation tiers": 2.0, "start of the workers": 0.0}
        small = prover_data.CorpusConfig(train_theories=10, val_theories=4, test_theories=4, a_items=0, b_items=0)
        self.assertAlmostEqual(pipeline.data_seconds(took, small, small), 6.0)
        self.assertAlmostEqual(pipeline.data_seconds(took, small, replace(small, train_theories=30)), 12.0)
        # 16 theories are sampled; 2 * 8 more are searched for lemmas, which doubles the last part.
        self.assertAlmostEqual(pipeline.data_seconds(took, small, replace(small, a_items=8)), 8.0)
        # The start of the workers is not scaled.
        took["start of the workers"] = 5.0
        self.assertAlmostEqual(pipeline.data_seconds(took, small, replace(small, train_theories=30)), 17.0)

    def test_steps_from_the_rate(self):
        self.assertEqual([pipeline.clamp_steps(r) for r in (0.1, 1.0, 50.0)], [600, 1080, 3000])

    def test_tuning_rule(self):
        def row(value, calls):
            return {"method": "size", "value": value, "solved": calls is not None, "calls": calls or 256}

        # 0.2 and 0.4 solve two each at 256 calls; 0.4 solves more of them early.
        found = [row(0.1, 10), row(0.1, None), row(0.4, 60), row(0.4, 90), row(0.2, 70), row(0.2, 90)]
        self.assertEqual(prover_bench.tune([{"rows": found}], "size")["value"], 0.4)
        self.assertEqual(prover_bench.tune([{"rows": found[:2] + [row(0.05, 10), row(0.05, None)]}], "size")["value"], 0.05)  # fmt: skip

    def test_job_list(self):
        parts = {t: small_tiers(1, 10 * i + 1) for i, t in enumerate(prover_bench.TEST_TIERS)}
        setup = Setup(checkpoints=("a", "b"))
        timed = prover_bench.timed_subset(parts, 1)
        jobs = prover_bench.test_jobs(parts, setup, timed)
        done = {(j.tier, j.setting, m, j.seed) for j in jobs for m in j.methods}
        for tier in prover_bench.TEST_TIERS:
            for method in ("neural", *prover_bench.SYMBOLIC):
                self.assertIn((tier, "calls", method, 0), done)
        self.assertIn(("A_theorem", "calls", "neural", 1), done)
        self.assertIn(("C_defs", "calls", "uniform", 2), done)
        self.assertIn(("D_tip", "calls", "neural_untrained", 0), done)
        self.assertNotIn(("A_theorem", "calls", "neural_untrained", 0), done)
        self.assertIn(("F_false", "4s", "ind_grind", 0), done)
        self.assertEqual([j.theorems[0] for j in jobs if "neural" in j.methods and j.setting == "4s"], timed)


class FakeServer:
    """Answers as told: `checks` are the results of successive calls of `check`, and `ms` the time of `auto`."""

    def __init__(self):
        self.checks, self.ms, self.limits = [], 10, []

    def load(self, theory):
        pass

    def check(self, *_):
        return self.checks.pop(0) if self.checks else CheckResult(True)

    def auto(self, theory, stmt, method, ms):
        self.limits.append(ms)
        return AutoResult(True, "script", self.ms, 1)


class WorkerTest(unittest.TestCase):
    """What a row says, with a server and a search that answer as told."""

    def setUp(self):
        self.tiers = {"C_defs": small_tiers(2)}
        self.ids = [t.id for theory in self.tiers["C_defs"] for t in theory.theorems]
        self.server = FakeServer()
        with mock.patch.object(prover_bench, "LeanServer", lambda: self.server):
            setup = Setup(tuned={m: 0.1 for m in prover_bench.TUNING}, checkpoints=("a",), network="prover_stub")
            self.worker = prover_bench._Worker(setup, self.tiers, 0.0)
        self.searches = []

    def run_job(self, setting, *methods, **result):
        """The rows of a job on the first theorem, if every search ends with a proof and the changes in `result`."""

        def prove_many(items, policy, budget, seed, width, checker, on_step):
            self.searches.append((policy.name, budget.calls, budget.seconds, width))
            out = []
            for t, theory in items:
                fields = {"closed": True, "calls": 5, "seconds": 0.1, "forward_calls": 5 * (policy.name == "neural")}
                fields |= {"trace_sha256": "", "script": "script", **result}
                if fields["closed"]:
                    checker.check(theory.id, f"{t.id}_1", "", "script")
                out.append(SearchResult(t.id, policy.name, **fields))
            return out

        def load(checkpoint, *_):
            return SimpleNamespace(name="neural")

        with mock.patch.object(prover_bench, "prove_many", prove_many), mock.patch.object(prover_stub, "load_guidance", load):  # fmt: skip
            return self.worker.run(prover_bench.Job(setting, "C_defs", methods, (self.ids[0],)))["rows"]

    def test_every_method_gets_the_same_budget(self):
        methods = ("neural", *prover_bench.SYMBOLIC, *prover_bench.ABLATIONS)
        with mock.patch.object(prover_bench, "Linear", lambda *_: SimpleNamespace(name="linear")):
            for method in methods:
                self.run_job("calls", method)
            self.assertEqual({s[1:] for s in self.searches}, {(256, None, prover_bench.WIDTH)})
            self.searches.clear()
            self.run_job("4s", *prover_bench.TIMED, *prover_bench.AUTO_METHODS)
        self.assertEqual({s[2:] for s in self.searches}, {(4.0, 1)})
        self.assertEqual(self.server.limits, [4000] * len(prover_bench.AUTO_METHODS))

    def test_order_of_timed_methods(self):
        """No method is always the first, which would give the others warm caches."""
        firsts = set()
        for i in range(40):
            job = prover_bench.Job("4s", "C_defs", prover_bench.AUTO_METHODS, (f"T1.s{i}",))
            order = []
            with mock.patch.object(
                self.worker, "_automation", lambda job, method, out, order=order: order.append(method)
            ):
                self.worker.run(job)
            self.assertEqual(sorted(order), sorted(prover_bench.AUTO_METHODS))
            firsts.add(order[0])
        self.assertEqual(firsts, set(prover_bench.AUTO_METHODS))

    def test_a_late_proof_does_not_count(self):
        limit = prover_bench.TIME_LIMIT_S + prover_bench.TIME_SLACK_S
        for late in (False, True):
            self.server.ms = 1000 * limit + late
            (search_row,) = self.run_job("4s", "size", seconds=limit + 0.001 * late)
            (auto_row,) = self.run_job("4s", "ind_grind")
            for row in (search_row, auto_row):
                self.assertEqual((row["closed"], row["solved"], bool(row["script"])), (not late,) * 3, row["method"])
        (row,) = self.run_job("calls", "size", seconds=100.0)
        self.assertTrue(row["solved"])

    def test_the_answer_of_the_server_decides(self):
        yes, no, silent = CheckResult(True), CheckResult(False), CheckResult(False, failed=True)
        for answers, verdict in (
            ([yes], "accepted"),
            ([no], "rejected"),
            ([silent, yes], "accepted"),
            ([silent, no], "rejected"),
            ([silent, silent], "no answer"),
        ):
            for setting, method in (("calls", "bfs"), ("4s", "grind")):
                self.server.checks = list(answers)
                (row,) = self.run_job(setting, method)
                self.assertEqual((row["verdict"], row["solved"]), (verdict, verdict == "accepted"))
        self.assertEqual(self.run_job("calls", "bfs", closed=False, script=None)[0]["verdict"], "unchecked")

    def test_sample_of_audited_steps(self):
        """Every step of every kind can be drawn, on the path to a proof or not, and the smallest numbers are taken."""
        self.worker.audit_share = 1.0
        jobs = [prover_bench.Job("calls", "C_defs", (m,), tuple(self.ids)) for m in ("bfs", "uniform")]
        results = [self.worker.run(job) for job in jobs]
        steps, executed = [s for r in results for s in r["steps"]], sum(r["executed"] for r in results)
        self.assertEqual((len(steps), executed), (sum(row["calls"] for row in rows_of(results)),) * 2)
        kinds = {kind for _, _, _, kind, _ in steps}
        self.assertTrue({"rw", "norm", "ind", "cas"} <= kinds, kinds)
        with mock.patch.object(stats, "STEPS_AUDITED", 40):
            drawn, total = prover_bench.audited_steps(results)
            self.assertEqual((drawn, total), (sorted(steps)[:40], executed))
            self.assertEqual({method for _, method, *_ in drawn}, {"bfs", "uniform"})
            # The order in which workers deliver their results does not matter.
            self.assertEqual(prover_bench.audited_steps(results[::-1])[0], drawn)

    def test_evaluations_of_the_network(self):
        with self.assertRaisesRegex(RuntimeError, "evaluations of the network"):
            self.run_job("calls", "size", forward_calls=1)
        with self.assertRaisesRegex(RuntimeError, "evaluations of the network"):
            self.run_job("calls", "neural", forward_calls=0)
        self.run_job("calls", "neural", forward_calls=0, calls=0)

    def test_policies(self):
        tuned = {"size": 0.1, "freq_size": 0.2, "linear": 0.3, "neural": 0.4}
        setup = Setup(tuned=tuned, checkpoints=("a", "b"), network="prover_stub")
        with mock.patch.object(prover_stub, "load_guidance", lambda *args: args):
            for method, value, variant in (
                ("neural", 0.4, "full"),
                ("neural_policy_only", 0.0, "full"),
                ("neural_goal_blind", 0.4, "goal_blind"),
                ("neural_untrained", 0.4, "untrained"),
            ):
                self.assertEqual(prover_bench.make_policy(setup, method), (Path("a"), value, variant, "cpu"))
            self.assertEqual(prover_bench.make_policy(setup, "neural", 1, 0.05)[:2], (Path("b"), 0.05))
        kinds = {"uniform": policy.Uniform, "bfs": policy.BreadthFirst, "freq": policy.Frequency}
        kinds |= {"size": policy.GoalSize, "freq_size": policy.Frequency}
        for method, kind in kinds.items():
            made = prover_bench.make_policy(setup, method)
            self.assertIs(type(made), kind)
            self.assertEqual((made.name, getattr(made, "alpha", 0)), (method, tuned.get(method, 0)))
        with self.assertRaises(ValueError):
            prover_bench.make_policy(setup, "other")

    def test_soundness(self):
        def row(tier, verdict, script="x"):
            return {"tier": tier, "closed": True, "solved": verdict == "accepted", "verdict": verdict, "script": script, "truncated": 1}  # fmt: skip

        rows = [row("C_defs", "accepted"), row("C_defs", "accepted", "y"), row("C_defs", "rejected"), row("C_defs", "no answer")]  # fmt: skip
        rows += [row("F_false", "accepted"), row("F_false", "rejected")]
        s = prover_bench.soundness(rows, lambda key: key == "x", {}, 50)
        names = ("closed", "mismatches", "unanswered", "counted", "accepted", "false_closed", "false_solved")
        self.assertEqual([s[n] for n in names], [6, 2, 1, 3, 2, 2, 1])


class RunTest(Directory):
    """Jobs with a proof server and the stub policy."""

    @classmethod
    def setUpClass(cls):
        require_lean(server=True)
        cls.tiers = {"val_defs": small_tiers(3)}

    def setup_with(self, **checkpoint):
        path = self.dir / "best.json"
        path.write_text(json.dumps({"seed": 0, "keys": [], **checkpoint}))
        return Setup(tuned={"neural": 0.1, "size": 0.2}, checkpoints=(str(path),), network="prover_stub")

    def test_a_forward_that_raises_ends_the_benchmark(self):
        """Neither scores nor rows may come out of a network that does not work, whatever the number of workers."""
        for method in ("neural", *prover_bench.ABLATIONS):
            path = self.dir / f"{method}.jsonl"
            jobs = call_jobs(self.tiers, "val_defs", method)
            with self.assertRaisesRegex(RuntimeError, "forward was called"):
                run_jobs(jobs, self.setup_with(raises=True), self.tiers, path, "x")
            self.assertEqual(prover_bench.read_results(path), [])
        jobs = call_jobs(self.tiers, "val_defs", "size") + call_jobs(self.tiers, "val_defs", "neural")
        with self.assertRaisesRegex(RuntimeError, "forward was called"):
            run_jobs(jobs, self.setup_with(raises=True), self.tiers, self.dir / "two.jsonl", "x", workers=2)

    @unittest.skipUnless(importlib.util.find_spec("torch"), "needs PyTorch")
    def test_the_real_network(self):
        """The policies of the benchmark compute with the weights of the checkpoint, and an error in it ends the run."""
        import torch
        from cartesian_ai.prover import net as nets

        cfg = nets.NetConfig(d_model=16, n_layers=1, n_heads=2, d_ff=32)
        torch.manual_seed(5)
        path = self.dir / "best.pt"
        model = nets.InductionNet(cfg).state_dict()
        torch.save({"identity": {"net": dataclasses.asdict(cfg)}, "model": model, "keys": {"statements": ["x"]}}, path)
        setup = Setup(tuned={"neural": 0.1}, checkpoints=(str(path),))
        jobs = [j for m in ("neural", *prover_bench.ABLATIONS) for j in call_jobs(self.tiers, "val_defs", m)]
        jobs.append(prover_bench.Job("4s", "val_defs", ("neural",), jobs[0].theorems[:1]))
        rows = rows_of(run_jobs(jobs, setup, self.tiers, self.dir / "real.jsonl", "x"))
        self.assertTrue(all(r["forward_calls"] > 0 for r in rows))
        traces = {
            m: [r["trace"] for r in rows if r["method"] == m and r["setting"] == "calls"]
            for m in ("neural", *prover_bench.ABLATIONS)
        }
        self.assertEqual(len(set(map(tuple, traces.values()))), 4)
        with (
            mock.patch.object(nets.InductionNet, "forward", side_effect=RuntimeError("forward was called")),
            self.assertRaisesRegex(RuntimeError, "forward was called"),
        ):
            run_jobs(jobs, setup, self.tiers, self.dir / "broken.jsonl", "x")
        self.assertEqual(prover_bench.read_results(self.dir / "broken.jsonl"), [])
        prover_bench.require_unseen(path, self.tiers)
        key = sorted(prover_bench.held_out(self.tiers).statements)[0]
        torch.save({**torch.load(path, weights_only=True), "keys": {"statements": [key]}}, path)
        with self.assertRaises(prover_data.HeldOutLeakError):
            prover_bench.require_unseen(path, self.tiers)

    def test_a_policy_that_does_not_use_the_network_is_noticed(self):
        jobs = call_jobs(self.tiers, "val_defs", "neural")
        with (
            mock.patch.object(prover_stub.StubGuidance, "forward", lambda self, s: [0.0] * len(s.actions)),
            self.assertRaisesRegex(RuntimeError, "0 evaluations of the network"),
        ):
            run_jobs(jobs, self.setup_with(), self.tiers, self.dir / "x.jsonl", "x")

    def test_rows_resume_and_workers(self):
        setup = self.setup_with()
        first = [t.id for t in self.tiers["val_defs"][0].theorems][0]
        jobs = [j for m in ("neural", "size", "uniform") for j in call_jobs(self.tiers, "val_defs", m)]
        jobs.append(prover_bench.Job("4s", "val_defs", ("neural", "size", "simp", "ind_grind"), (first,)))
        path = self.dir / "rows.jsonl"
        results = run_jobs(jobs, setup, self.tiers, path, "x", audit=True)
        rows = rows_of(results)
        self.assertEqual(len(rows), 3 * 6 + 4)
        for r in rows:
            self.assertEqual(r["forward_calls"] > 0, r["method"] == "neural", r)
            self.assertEqual(r["solved"], r["closed"] and r["verdict"] == "accepted")
            self.assertEqual(bool(r["script"]), r["closed"])
        self.assertGreater(sum(r["solved"] for r in rows), 0)

        def comparable(results):
            out = copy.deepcopy(list(results))
            for r in rows_of(out):
                r["seconds"] = 0
            return [r for r in out if not r["job"].startswith("4s")]

        # An interrupted file: the last line is cut, one job is missing.
        lines = path.read_text().splitlines(keepends=True)
        path.write_text("".join(lines[:-2]) + lines[-2][:50])
        resumed = run_jobs(jobs, setup, self.tiers, path, "x", audit=True)
        self.assertEqual(comparable(resumed), comparable(results))
        parallel = run_jobs(jobs, setup, self.tiers, self.dir / "two.jsonl", "x", workers=2, audit=True)
        self.assertEqual(comparable(parallel), comparable(results))
        with self.assertRaises(LockError):
            run_jobs(jobs, setup, self.tiers, path, "other inputs")

        steps, executed = prover_bench.audited_steps(results)
        self.assertGreaterEqual(executed, len(steps))
        self.assertGreater(len(steps), 50)
        checked = prover_bench.check_steps(steps[:50], self.tiers)
        self.assertEqual((checked["steps_accepted"], checked["steps_rejected"]), (50, 0))
        wrong = [
            [*steps[0][:4], steps[0][4].replace("exact rfl", "exact Nat.zero").replace("show ", "show 0 = 1 → ", 1)]
        ]
        self.assertEqual(prover_bench.check_steps(wrong, self.tiers)["steps_rejected"], 1)


class PipelineTest(Directory):
    """All stages at a tiny scale, with a policy that is not a network."""

    CORPUS = {
        "seed": 9000, "train_theories": 24, "val_theories": 2, "test_theories": 2, "a_items": 2, "b_items": 2,
        "false_items": 2, "a_share": 0.1, "b_share": 0.15, "teacher_calls": 64, "gen": {"max_terms": 1000},
    }  # fmt: skip

    @classmethod
    def setUpClass(cls):
        require_lean(server=True)

    def run_with(self, out, log, **changes):
        config = self.dir / "net.yaml"
        config.write_text("model:\n")
        profile = replace(pipeline.PROFILES["ci"], **changes)
        return pipeline.Run(profile, out, prover_stub.StubTrainer(config, self.CORPUS), 1, log=log.append)

    def test_pipeline(self):
        log = []
        run = self.run_with(self.dir / "run", log)
        pipeline.execute(run, "train")
        # The registration precedes the training, and a report of the unfinished run makes no claim.
        self.assertTrue((run.root / "prereg.json").exists())
        pipeline.stage_report(replace(run, profile=replace(run.profile, name="cpu")))
        self.assertTrue(run.read("report.json")["claim"].startswith("none (incomplete run"))
        pipeline.execute(run)
        found = run.read("report.json")
        self.assertEqual(found["claim"], "none (ci profile)")
        self.assertEqual(found["missing"], [])
        self.assertEqual(found["test_runs"], 1)
        self.assertEqual(set(found["rates"]), set(prover_bench.TEST_TIERS))
        self.assertTrue(found["gates"]["G0"]["passed"], found["soundness"])
        self.assertTrue(found["gates"]["G1"]["passed"], found["leakage"])
        self.assertEqual(run.trainer.trained, [("corpus", 0, 50, "")])

        # A finished run does nothing more.
        log.clear()
        pipeline.execute(run)
        self.assertEqual(log, [])

        # Another run finds the registered tiers and reproduces them; a registration outside the history stops it.
        again = self.run_with(self.dir / "again", log, root=run.root)
        with self.assertRaises(pipeline.Pause):
            pipeline.execute(again)
        self.assertTrue(any("equal the registered ones" in line for line in log), log)
        self.assertEqual(again.trainer.trained, [])

        # The tiers of another corpus are refused.
        path = again.corpus / "theories" / "F_false.jsonl"
        path.write_text("".join(path.read_text().splitlines(keepends=True)[:-1]))
        with self.assertRaisesRegex(LockError, "F_false"):
            pipeline.register(again, pipeline.corpus_config(again))

    def test_expert_round(self):
        """New states come from training theorems only and are added to a copy of the corpus."""
        out = self.dir / "run"
        run = self.run_with(out, [])
        cfg = pipeline.corpus_config(run)
        # A weak teacher leaves theorems open. One theory per tier needs no lemmas, which it might not prove.
        one = dict.fromkeys(("val_theories", "test_theories", "a_items", "b_items"), 1)
        prover_data.build_corpus(replace(cfg, teacher_calls=2, **one), run.corpus, 1, **QUIET)
        before = sorted(p.name for p in run.corpus.rglob("*"))
        checkpoint = run.trainer.train(run.corpus, out / "net", 0, 1, "")
        extended = pipeline.expert_round(run, run.corpus, checkpoint, out / "net", 1)
        self.assertEqual(sorted(p.name for p in run.corpus.rglob("*")), before)
        info = json.loads((extended / "meta.json").read_text())["expert round 1"]
        self.assertGreater(info["proved"], 0)
        self.assertGreater(info["states"], info["proved"])
        old, new = (sum(1 for _ in prover_data.load_states(c, "train")) for c in (run.corpus, extended))
        self.assertEqual(new - old, info["states"])
        # What is proved now is not searched again.
        theories = prover_data.load_theories(extended, "train")
        left = pipeline._open_theorems(extended, theories)
        self.assertEqual(len(left), info["open"] - info["proved"])
        shutil.rmtree(extended)


if __name__ == "__main__":
    unittest.main()
