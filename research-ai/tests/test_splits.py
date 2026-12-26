"""Canonical targets and the hash split built on them."""

import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartesian_ai.canonical import canonical_form, polynomial_terms  # noqa: E402
from cartesian_ai.data_factory import (  # noqa: E402
    Binary,
    Const,
    Unary,
    Var,
    generate_explicit_1d_sample,
    generate_implicit_2d_sample,
    generate_symbolic_diff_sample,
)
from cartesian_ai.physics_data import PHYSICS_SYSTEMS_V1, generate_physics_sample  # noqa: E402
from cartesian_ai.splits import (  # noqa: E402
    ALL_TIERS,
    TEST_CONSTANTS,
    TEST_FAMILY,
    TEST_SKELETON,
    TEST_TIERS,
    TRAIN,
    VAL,
    HeldOutLeakError,
    SplitConfig,
    pack_hashes,
    place_record,
    split_records,
    unpack_hashes,
)
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

TOK = CartesianMathTokenizer()
X, Y = Var("x"), Var("y")


def B(op, a, b):
    return Binary(op, a, b)


def U(op, a):
    return Unary(op, a)


C = Const


def math_records(n, seed=0):
    rng = random.Random(seed)
    gens = (generate_explicit_1d_sample, generate_implicit_2d_sample, generate_symbolic_diff_sample)
    return [gens[i % 3](i, rng, TOK, num_points=16, raster_size=32) for i in range(n)]


def random_expr(rng, depth):
    if depth == 0 or rng.random() < 0.2:
        return rng.choice([X, Y, C(rng.choice([1.0, 2.0, -0.5, 1.7]))])
    if rng.random() < 0.35:
        return U(rng.choice(["neg", "sin", "cos", "sq", "abs"]), random_expr(rng, depth - 1))
    return B(rng.choice(["+", "-", "*"]), random_expr(rng, depth - 1), random_expr(rng, depth - 1))


class CanonicalFormTests(unittest.TestCase):
    def assert_equivalent(self, a, b, equation=False):
        self.assertEqual(canonical_form(a, equation).key, canonical_form(b, equation).key)

    def test_equivalent_spellings_share_a_key(self):
        self.assert_equivalent(B("+", X, C(2.0)), B("-", C(2.0), U("neg", X)))
        self.assert_equivalent(U("sq", B("-", X, C(1.5))), U("sq", B("-", C(1.5), X)))
        self.assert_equivalent(U("sin", B("-", C(1.0), X)), U("neg", U("sin", B("-", X, C(1.0)))))
        self.assert_equivalent(B("*", C(8.0), B("-", U("sq", X), U("sq", Y))),
                               B("-", B("*", C(8.0), U("sq", X)), B("*", U("sq", Y), C(8.0))))
        self.assert_equivalent(B("/", B("*", C(2.0), X), C(4.0)), B("*", C(0.5), X))
        curve = B("-", B("+", U("sq", X), B("*", C(3.0), U("sq", Y))), C(2.0))
        self.assert_equivalent(curve, B("*", C(-2.5), curve), equation=True)

    def test_different_expressions_differ(self):
        base = B("*", C(2.0), U("sin", X))
        for other in (B("*", C(2.001), U("sin", X)), B("*", C(2.0), U("cos", X)), B("*", C(-2.0), U("sin", X))):
            self.assertNotEqual(canonical_form(base).key, canonical_form(other).key)
        curve = B("-", U("sq", X), C(2.0))
        self.assertNotEqual(canonical_form(curve).key, canonical_form(B("*", C(2.0), curve)).key)

    def test_equal_keys_imply_equal_values(self):
        """Random trees: whenever two keys collide, the expressions agree numerically."""
        rng = random.Random(4)
        groups = {}
        for _ in range(6000):
            e = random_expr(rng, 3)
            groups.setdefault(canonical_form(e).key, []).append(e)
        pairs = 0
        for members in groups.values():
            for other in members[1:4]:
                pairs += 1
                for x, y in ((0.3, -1.1), (1.9, 0.7), (-2.2, 2.4)):
                    self.assertAlmostEqual(members[0].eval_scalar(x, y), other.eval_scalar(x, y), places=8)
        self.assertGreater(pairs, 500)

    def test_polynomial_terms(self):
        uxx = U("diff_x", U("diff_x", Y))
        eq = B("-", U("diff_t", Y), B("+", B("*", C(0.3), uxx), B("*", B("*", Y, C(2.0)), B("-", C(1.0), Y))))
        self.assertEqual(polynomial_terms(eq), {
            (("y_t", 1),): 1.0, (("y_xx", 1),): -0.3, (("y", 1),): -2.0, (("y", 2),): 2.0,
        })
        self.assertIsNone(polynomial_terms(U("sin", Y)))


class SplitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = math_records(900) + [
            generate_physics_sample(i, random.Random(i), TOK, s)
            for i, s in enumerate(PHYSICS_SYSTEMS_V1 * 6)
        ]
        cls.cfg = SplitConfig()
        cls.res = split_records(cls.records, cls.cfg, TOK)

    def test_every_tier_is_populated_and_disjoint_in_target(self):
        seen = {}
        for tier in ALL_TIERS:
            self.assertTrue(self.res.records[tier], tier)
            for p in self.res.placements[tier]:
                self.assertIn(seen.setdefault(p.target_hash, tier), (tier,), "one target in two tiers")

    def test_tier_meaning(self):
        train_skeletons = {p.skeleton for p in self.res.placements[TRAIN]}
        train_families = {r["family"] for r in self.res.records[TRAIN]}
        self.assertFalse(train_skeletons & {p.skeleton for p in self.res.placements[TEST_SKELETON]})
        self.assertFalse(train_skeletons & {p.skeleton for p in self.res.placements[TEST_FAMILY]})
        self.assertFalse(train_families & {r["family"] for r in self.res.records[TEST_FAMILY]})
        physics = {r["sample_type"] for r in self.res.records[TEST_SKELETON]}
        self.assertLessEqual({"phys_klein_gordon", "phys_pendulum_spring"}, physics)
        self.assertLessEqual({"phys_kdv", "phys_kepler_radial"}, {r["sample_type"] for r in self.res.records[TEST_FAMILY]})
        constants = [p.skeleton for p in self.res.placements[TEST_CONSTANTS]]
        self.assertGreater(sum(s in train_skeletons for s in constants) / len(constants), 0.95)

    def test_placement_ignores_order_and_company(self):
        shuffled = list(self.records)
        random.Random(1).shuffle(shuffled)
        again = split_records(shuffled[: len(shuffled) // 2], self.cfg, TOK)
        tier_of = {p.target_hash: t for t in ALL_TIERS for p in self.res.placements[t]}
        for tier in ALL_TIERS:
            for p in again.placements[tier]:
                self.assertEqual(tier_of[p.target_hash], tier)

    def test_duplicates(self):
        doubled = split_records(self.records + self.records, self.cfg, TOK)
        for tier in ALL_TIERS:
            self.assertEqual(len(doubled.records[tier]), len(self.res.records[tier]))
        for tier in (VAL,) + TEST_TIERS:
            hashes = [p.target_hash for p in self.res.placements[tier]]
            self.assertEqual(len(hashes), len(set(hashes)))

    def test_equivalent_targets_share_a_tier_even_when_written_differently(self):
        a, b = dict(self.records[0]), dict(self.records[0])
        a["token_ids"] = TOK.encode_prefix(["OP:+", "VAR:x", "NUM:0.7312"])
        b["token_ids"] = TOK.encode_prefix(["OP:-", "NUM:0.7312", "OP:neg", "VAR:x"])
        pa, pb = place_record(a, self.cfg, TOK), place_record(b, self.cfg, TOK)
        self.assertEqual((pa.tier, pa.target_hash), (pb.tier, pb.target_hash))

    def test_withheld_family_sharing_a_training_skeleton_is_an_error(self):
        cfg = SplitConfig(heldout_families=("trig_diff",), skeleton_ratio=0.0)
        with self.assertRaisesRegex(HeldOutLeakError, "withheld families"):
            split_records(self.records, cfg, TOK)

    def test_config_and_hash_round_trip(self):
        self.assertEqual(SplitConfig.from_dict(self.cfg.to_dict()), self.cfg)
        values = {0, 5, 2 ** 64 - 1}
        self.assertEqual(unpack_hashes(pack_hashes(list(values) + [5])), values)


if __name__ == "__main__":
    unittest.main()
