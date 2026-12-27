"""Parsimony-aware selection, term recombination, composite laws and input ablations."""

import dataclasses
import json
import math
import random
import sys
import tempfile
import time
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartesian_ai import physics_data, reranking  # noqa: E402
from cartesian_ai.canonical import record_canonical_form  # noqa: E402
from cartesian_ai.data_factory import generate_explicit_1d_sample, parse_prefix_ids  # noqa: E402
from cartesian_ai.identification import equation_structure  # noqa: E402
from cartesian_ai.reranking import SelectionRule, SelectionRules, choose, criterion, describe, recombine  # noqa: E402
from cartesian_ai.scoring import encode_expression, score_prediction  # noqa: E402
from cartesian_ai.splits import TEST_SKELETON, SplitConfig, place_record  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

try:
    import numpy  # noqa: F401
    import torch
except ImportError:
    torch = None

TOK = CartesianMathTokenizer()


def law(system, **coefs):
    return encode_expression(physics_data.FIELD_SYSTEMS[system].target(coefs), "<TASK:PDE_DISCOVER>", TOK)


class SelectionTests(unittest.TestCase):
    def test_true_law_beats_a_larger_one_that_fits_as_well(self):
        rule = SelectionRule()
        for system, bigger in (("heat", law("heat_decay", D=0.7, g=0.5)), ("heat", law("advection_diffusion", D=0.7, v=0.5)),
                               ("wave", law("damped_wave", c2=2.0, g=0.5))):
            for noise in (0.0, 0.03):
                rec = physics_data.generate_physics_sample(0, random.Random(5), TOK, system, noise)
                # The network prefers the larger law slightly, as the CPU reference model does.
                hyps = describe(rec, [(-0.5, bigger), (-0.9, rec["token_ids"])], TOK)
                self.assertLess(hyps[0].misfit, hyps[1].misfit + 1e-12)
                self.assertIs(choose(rec, hyps, rule), hyps[1], (system, noise))
                self.assertIs(choose(rec, hyps, SelectionRule(kappa=0.0, lam=0.0)), hyps[0], (system, noise))

    def test_a_needed_term_is_kept(self):
        for system, smaller in (("heat_decay", law("heat", D=0.7)), ("damped_wave", law("wave", c2=2.0))):
            rec = physics_data.generate_physics_sample(0, random.Random(6), TOK, system, 0.01)
            hyps = describe(rec, [(-0.1, smaller), (-3.0, rec["token_ids"])], TOK)
            self.assertIs(choose(rec, hyps, SelectionRule()), hyps[1], system)

    def test_unusable_hypotheses_never_win(self):
        rec = physics_data.generate_physics_sample(0, random.Random(6), TOK, "heat")
        hyps = describe(rec, [(-0.1, [1, 2, 3]), (-9.0, rec["token_ids"])], TOK)
        self.assertEqual(hyps[0].misfit, math.inf)
        self.assertIs(choose(rec, hyps, SelectionRule()), hyps[1])
        only_bad = hyps[:1]
        self.assertIs(choose(rec, only_bad, SelectionRule()), only_bad[0])

    def test_only_the_first_beam_size_hypotheses_compete(self):
        rec = physics_data.generate_physics_sample(0, random.Random(6), TOK, "heat")
        hyps = describe(rec, [(-0.1, law("wave", c2=1.0)), (-0.2, rec["token_ids"])], TOK)
        self.assertIs(choose(rec, hyps, SelectionRule(beam_size=1)), hyps[0])
        self.assertIs(choose(rec, hyps, SelectionRule(beam_size=2)), hyps[1])

    def test_misfits_below_the_rounding_of_the_input_are_equal(self):
        rule = SelectionRule(kappa=0.0, lam=0.0)
        self.assertEqual(criterion(1e-12, 2, 0.0, 64, rule), criterion(1e-15, 2, 0.0, 64, rule))
        self.assertLess(criterion(1e-9, 2, 0.0, 64, rule), criterion(1e-8, 2, 0.0, 64, rule))

    def test_criterion_is_bic_for_kappa_one_without_a_prior(self):
        rule = SelectionRule(kappa=1.0, lam=0.0)
        self.assertAlmostEqual(criterion(0.01, 3, -7.0, 64, rule), 64 * math.log(0.01) + 3 * math.log(64))

    def test_rule_is_validated_and_round_trips(self):
        for bad in ({"beam_size": 0}, {"kappa": -1.0}, {"floor": 0.0}):
            with self.assertRaises(ValueError):
                SelectionRule(**bad)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rule.json"
            rules = SelectionRules(SelectionRule(3, 1.0, 0.5), SelectionRule(3, 2.0), SelectionRule(3, 5.0, 0.0),
                                   SelectionRule(3, 8.0, 0.0), SelectionRule(3, 12.0, 0.0))
            path.write_text(json.dumps({"rules": dataclasses.asdict(rules)}))
            self.assertEqual(reranking.load_rules(path), rules)
            incomplete = dataclasses.asdict(rules)
            del incomplete["known"]
            path.write_text(json.dumps({"rules": incomplete}))
            with self.assertRaisesRegex(ValueError, "run reranking.py again"):
                reranking.load_rules(path)

    def test_select_rule_breaks_ties_towards_the_cheapest(self):
        rule, grid = reranking.select_rule(lambda r: 1)
        self.assertEqual((rule.beam_size, rule.kappa, rule.lam), (min(reranking.GRID_BEAM), 1.0, 1.0))
        self.assertEqual(len(grid), len(reranking.GRID_BEAM) * len(reranking.GRID_KAPPA) * len(reranking.GRID_LAMBDA))
        rule, _ = reranking.select_rule(lambda r: 2 if (r.beam_size, r.kappa, r.lam) == (8, 5.0, 0.0) else 1)
        self.assertEqual((rule.beam_size, rule.kappa, rule.lam), (8, 5.0, 0.0))


class RobustnessTests(unittest.TestCase):
    def test_a_huge_power_is_rejected_at_once(self):
        from cartesian_ai.canonical import polynomial_terms
        from cartesian_ai.data_factory import Binary, Const

        y = physics_data._Y
        self.assertIsNone(polynomial_terms(Binary("^", y, Const(9.0e6))))
        self.assertEqual(polynomial_terms(Binary("^", y, Const(3.0))), {(("y", 3),): 1.0})
        rec = physics_data.generate_physics_sample(0, random.Random(6), TOK, "heat")
        ids = encode_expression(physics_data._eq(physics_data._YT, Binary("^", y, Const(9.0e6))), rec["task"], TOK)
        start = time.process_time()
        self.assertEqual(describe(rec, [(-1.0, ids)], TOK)[0].misfit, math.inf)
        self.assertLess(time.process_time() - start, 5.0)


class RecombinationTests(unittest.TestCase):
    def test_terms_of_two_wrong_hypotheses_give_an_unwritten_law(self):
        rec = physics_data.generate_physics_sample(0, random.Random(9), TOK, "klein_gordon")
        wave = law("wave", c2=1.0)
        y, ytt = physics_data._Y, physics_data._YTT
        oscillator = encode_expression(physics_data._eq(ytt, physics_data._c(-1.0, y)), rec["task"], TOK)
        hyps = describe(rec, [(-0.1, wave), (-6.0, oscillator)], TOK)
        self.assertFalse(any(score_prediction(rec, h.ids, TOK)["skeleton_match"] for h in hyps))
        s = score_prediction(rec, recombine(rec, hyps, TOK, SelectionRules()), TOK)
        self.assertTrue(s["skeleton_match"] and s["recovered"], s)

    def test_a_spurious_term_is_removed(self):
        rec = physics_data.generate_physics_sample(0, random.Random(5), TOK, "heat", 0.01)
        hyps = describe(rec, [(-0.1, law("heat_decay", D=0.7, g=0.5))], TOK)
        self.assertTrue(score_prediction(rec, recombine(rec, hyps, TOK, SelectionRules()), TOK)["recovered"])

    def test_a_written_combination_keeps_its_own_probability(self):
        rec = physics_data.generate_physics_sample(0, random.Random(9), TOK, "klein_gordon")
        hyps = describe(rec, [(-0.1, law("wave", c2=1.0)), (-6.0, law("klein_gordon", c2=1.0, m2=1.0)),
                              (-2.0, encode_expression(physics_data._eq(
                                  physics_data._YTT, physics_data._c(-1.0, physics_data._Y)), rec["task"], TOK))], TOK)
        laws = {frozenset(c.terms): c.log_prob for c in reranking.proposed_laws(rec, hyps, TOK)}
        y, yxx = (("y", 1),), (("y_xx", 1),)
        # y alone occurs with -2; the pair was written with -6, although each part is more probable.
        self.assertEqual(laws, {frozenset([yxx]): -0.1, frozenset([y]): -2.0, frozenset([y, yxx]): -6.0})

    def test_each_baseline_uses_its_own_rule(self):
        rec = physics_data.generate_physics_sample(0, random.Random(3), TOK, "burgers", 0.01)
        structures = reranking.TrainingStructures(TOK)
        structures.add(rec)
        for call, name in ((lambda r: reranking.sparse_regression_ic(rec, TOK, r), "library"),
                           (lambda r: reranking.training_structures_ic(rec, structures, TOK, r), "known"),
                           (lambda r: reranking.training_terms_ic(rec, structures, TOK, r), "terms")):
            with mock.patch.object(reranking, "_best_law", return_value=None) as best:
                rules = SelectionRules(*(SelectionRule(kappa=float(k)) for k in range(5)))
                self.assertIsNone(call(rules))
            self.assertIs(best.call_args.args[2], getattr(rules, name))

    def test_other_kinds_fall_back_to_the_choice(self):
        rec = generate_explicit_1d_sample(0, random.Random(8), TOK)
        hyps = describe(rec, [(-0.1, rec["token_ids"])], TOK)
        self.assertEqual(recombine(rec, hyps, TOK, SelectionRules()), rec["token_ids"])

    def test_library_search_uses_the_input_only(self):
        rec = physics_data.generate_physics_sample(0, random.Random(3), TOK, "burgers")
        ids = reranking.sparse_regression_ic(rec, TOK, SelectionRules())
        blind = {**rec, "token_ids": law("heat", D=1.0), "coefficients": {}, "noise_level": 9.0}
        self.assertEqual(ids, reranking.sparse_regression_ic(blind, TOK, SelectionRules()))
        self.assertTrue(score_prediction(rec, ids, TOK)["skeleton_match"])


class TrainingStructuresTests(unittest.TestCase):
    def setUp(self):
        self.structures = reranking.TrainingStructures(TOK)
        for system in ("heat", "heat_decay", "wave", "harmonic", "duffing"):
            for i in range(3):  # several records of one structure count once
                self.structures.add(physics_data.generate_physics_sample(i, random.Random(i), TOK, system))
        self.structures.add(generate_explicit_1d_sample(0, random.Random(8), TOK))

    def test_chooses_from_the_training_structures_only(self):
        self.assertEqual(self.structures.counts(), {"field": 3, "trajectory": 2})
        rules = SelectionRules()
        for system, found in (("heat", True), ("wave", True), ("duffing", True), ("klein_gordon", False), ("pendulum", False)):
            rec = physics_data.generate_physics_sample(0, random.Random(12), TOK, system)
            blind = {**rec, "token_ids": law("heat", D=1.0), "coefficients": {}}
            ids = reranking.training_structures_ic(blind, self.structures, TOK, rules)
            self.assertEqual(score_prediction(rec, ids, TOK)["recovered"], found, system)
            laws = {(c.lead, frozenset(c.terms)) for c in self.structures.laws(rec)}
            self.assertEqual(len(laws), 3 if rec["task"] == "<TASK:PDE_DISCOVER>" else 2)

    def test_combines_the_training_terms(self):
        # Klein-Gordon is not in the list, but u_tt, u_xx and u are; cos q occurs in no training structure.
        for system, found in (("klein_gordon", True), ("wave", True), ("pendulum", False), ("burgers", False)):
            rec = physics_data.generate_physics_sample(0, random.Random(12), TOK, system)
            blind = {**rec, "token_ids": law("heat", D=1.0), "coefficients": {}}
            ids = reranking.training_terms_ic(blind, self.structures, TOK, SelectionRules())
            self.assertEqual(score_prediction(rec, ids, TOK)["recovered"], found, system)

    def test_a_withheld_special_case_of_a_training_structure_is_no_leak(self):
        """p^2 + b q^4 is withheld, p^2 + a q^3 + b q^4 is not; a fitted |a| below 1e-6 is written as 0 and drops out."""
        larger, special = (physics_data.generate_physics_sample(s, random.Random(s), TOK, "composite_potential") for s in (16, 23))
        self.assertEqual((set(larger["coefficients"]), set(special["coefficients"])), ({"q^3", "q^4"}, {"q^4"}))
        self.assertEqual([place_record(r, SplitConfig(), TOK).tier == TEST_SKELETON for r in (larger, special)], [False, True])
        structures = reranking.TrainingStructures(TOK)
        structures.add(larger)
        (fitted,) = structures.laws(special)
        self.assertEqual(len(fitted.terms), 2)
        self.assertLess(min(map(abs, fitted.coefficients)), 1e-6)
        ids = reranking.training_structures_ic(special, structures, TOK, SelectionRules())
        self.assertTrue(score_prediction(special, ids, TOK)["recovered"])


class CompositeLawTests(unittest.TestCase):
    def test_records_are_identified_and_diverse(self):
        for system, least in (("composite_field", 14), ("composite_potential", 8)):
            forms = Counter()
            for i in range(60):
                rec = physics_data.generate_physics_sample(i, random.Random(f"t{i}"), TOK, system)
                self.assertLessEqual(rec["clean_least_squares_error"], physics_data.IDENTIFIABILITY_TOLERANCE)
                self.assertTrue(score_prediction(rec, rec["token_ids"], TOK)["recovered"], rec["expression_infix"])
                forms[record_canonical_form(rec, TOK).skeleton] += 1
            self.assertGreaterEqual(len(forms), least, (system, forms))

    def test_forces_are_minus_the_slope_of_the_potential_terms(self):
        from cartesian_ai.identification import evaluate_scalar

        for name, (expr, force, _, _) in physics_data._POTENTIAL_TERMS.items():
            for q in (-1.7, 0.4, 2.1):
                slope = (evaluate_scalar(expr, {"q": q + 1e-5}) - evaluate_scalar(expr, {"q": q - 1e-5})) / 2e-5
                self.assertAlmostEqual(force(q), -slope, places=5, msg=name)

    def test_solver_agrees_with_the_exact_solution_of_heat_decay(self):
        n, d, g = 64, 0.6, 0.9
        xs, ts = [2 * math.pi * i / n for i in range(n)], [i / 63 for i in range(64)]
        out = physics_data._composite_solution([math.cos(2 * x) for x in xs], None, xs[1], ts, [("u_xx", d), ("u", -g)])
        worst = max(abs(out[j][i] - math.cos(2 * xs[i]) * math.exp(-(4 * d + g) * ts[j])) for j in range(64) for i in range(n))
        self.assertLess(worst, 1e-5)

    def test_solver_agrees_with_the_exact_damped_travelling_wave(self):
        n, c2, g = 64, 2.0, 0.6
        xs, ts = [2 * math.pi * i / n for i in range(n)], [1.5 * i / 63 for i in range(64)]
        w = math.sqrt(c2 * 9 - g * g / 4)
        u0, v0 = [math.cos(3 * x) for x in xs], [-0.5 * g * math.cos(3 * x) for x in xs]
        out = physics_data._composite_solution(u0, v0, xs[1], ts, [("u_xx", c2), ("u_t", -g)])
        worst = max(abs(out[j][i] - math.cos(3 * xs[i]) * math.exp(-0.5 * g * ts[j]) * math.cos(w * ts[j]))
                    for j in range(64) for i in range(n))
        self.assertLess(worst, 1e-4)

    def test_held_out_structures_stay_held_out(self):
        """A composite record that equals a held-out law must not become a training record."""
        cfg, wanted = SplitConfig(), {"C*y+C*y_tt+C*y_xx": 0, "C*cos(C*q)+C*p^2+C*q^2+C": 0}
        for system in physics_data.COMPOSITE_SYSTEMS:
            for i in range(250):
                rng = random.Random(f"h{i}")
                spec = getattr(physics_data, f"_{system}")(rng, TOK)
                task = "<TASK:PDE_DISCOVER>" if system == "composite_field" else "<TASK:LAGRANGIAN>"
                rec = {"id": i, "sample_type": f"phys_{system}", "family": spec.family, "task": task,
                       "target_is_equation": system == "composite_field",
                       "token_ids": encode_expression(spec.target({}), task, TOK)}
                skeleton = record_canonical_form(rec, TOK).skeleton
                bare = skeleton[:-2] if skeleton.endswith("+C") else skeleton
                self.assertFalse(bare == "C*cos(C*q)+C*p^2+C*q^2" and bare == skeleton, "constant missing")
                if skeleton in wanted:
                    wanted[skeleton] += 1
                    self.assertEqual(place_record(rec, cfg, TOK).tier, TEST_SKELETON)
        self.assertTrue(all(wanted.values()), wanted)


@unittest.skipIf(torch is None, "needs PyTorch")
class ModelTests(unittest.TestCase):
    def setUp(self):
        from cartesian_ai.model_spec import CartesiaNetConfig, CartesiaNetV0

        torch.manual_seed(0)
        self.build = lambda **kw: CartesiaNetV0(CartesiaNetConfig(
            d_model=16, n_heads=2, enc_layers=1, dec_layers=1, d_ff=32, max_seq_len=48, num_numeric_dims=3, dropout=0.0, **kw))

    def test_structure_beam_is_valid_sorted_and_consistent_with_the_model(self):
        from cartesian_ai.data_factory import verify_grammar_sequence
        from cartesian_ai.tokenizer import GrammarState

        model = self.build().eval()
        pts, raster, task = torch.randn(64, 3), torch.rand(1, 64, 64), TOK.tok_to_id["<TASK:PDE_DISCOVER>"]
        out = reranking.structure_beam(model, TOK, pts, raster, task, 48, 4)
        self.assertEqual(len(out), 4)
        self.assertEqual([lp for lp, _ in out], sorted((lp for lp, _ in out), reverse=True))
        self.assertEqual(len({tuple(s) for _, s in out}), 4)
        for lp, seq in out:
            self.assertTrue(verify_grammar_sequence(seq, TOK))
            with torch.no_grad():
                logits = model(pts[None], raster[None], torch.tensor([seq[:-1]]))[0]
            state, total = GrammarState(), 0.0
            for i, tok_id in enumerate(seq[2:], start=1):
                mask = torch.tensor(TOK.valid_next_token_mask(state, remaining_budget=45 - (i - 1)))
                logp = torch.log_softmax(logits[i].masked_fill(~mask, float("-inf")), -1)
                if state.float_phase:
                    self.assertEqual(int(logp.argmax()), tok_id)  # digits are greedy and do not count
                else:
                    total += float(logp[tok_id])
                state = TOK.step_grammar(state, tok_id)
            self.assertAlmostEqual(total, lp, places=3)

    def test_uncertain_digits_do_not_push_a_law_out_of_the_beam(self):
        """The cause of the spurious terms: a likely one-term law whose digits the network is unsure about."""
        t = TOK.tok_to_id
        task, pde = t["<TASK:PDE_DISCOVER>"], law("heat", D=0.7)
        longer = law("heat_decay", D=0.7, g=0.5)
        fork = next(i for i, (a, b) in enumerate(zip(pde, longer)) if a != b)
        digits = {t[x] for x in t if x.startswith(("MH:", "ML:"))}

        class TwoLaws(torch.nn.Module):
            """Prefers `pde` to `longer` at the fork; every digit is a near tie of many values."""

            def encode(self, points, raster):
                return torch.zeros(1, 1, 1)

            def decode(self, memory, tokens):
                logits = torch.full((*tokens.shape, TOK.vocab_size), -9.0)
                for row, seq in zip(logits, tokens.tolist()):
                    for i in range(len(seq)):
                        for target, bonus in ((pde, 1.0), (longer, 0.0)):
                            same = len(target) > i + 1 and [x in digits or x == y for x, y in zip(target, seq[: i + 1])]
                            if same and all(same):
                                row[i, list(digits)] = 9.0 if target[i + 1] in digits else -9.0
                                row[i, target[i + 1]] = 9.5 + bonus
                return logits

        out = reranking.structure_beam(TwoLaws(), TOK, torch.zeros(64, 3), torch.zeros(1, 64, 64), task, 64, 2)
        self.assertGreater(fork, 1)
        self.assertEqual(out[0][1], pde)
        self.assertGreater(out[0][0], -1.0)  # the digits alone would cost about log 100 each
        self.assertEqual(out[1][1], longer)

    def test_dropout_draws_in_the_recorded_order(self):
        """Encoding the raster first would change every training run that starts from a recorded seed."""
        from cartesian_ai.model_spec import CartesiaNetConfig, CartesiaNetV0

        model = CartesiaNetV0(CartesiaNetConfig(d_model=16, n_heads=2, enc_layers=1, dec_layers=1, d_ff=32,
                                                num_numeric_dims=3, dropout=0.5)).train()
        pts, raster = torch.randn(2, 64, 3), torch.rand(2, 1, 64, 64)
        torch.manual_seed(1)
        memory = model.encode(pts, raster)
        torch.manual_seed(1)
        self.assertTrue(torch.equal(memory[:, :64], model.num_encoder(model.num_embed(pts))))

    def test_ablated_input_has_no_influence(self):
        from cartesian_ai.export_native import export_from_pytorch_checkpoint

        pts, raster = torch.randn(2, 64, 3), torch.rand(2, 1, 64, 64)
        tokens = torch.randint(0, 200, (2, 7))
        for name, other_pts, other_raster in (("raster", pts, torch.rand_like(raster)), ("points", torch.randn_like(pts), raster)):
            model = self.build(without_input=name).eval()
            with torch.no_grad():
                a, b = model(pts, raster, tokens), model(other_pts, other_raster, tokens)
                self.assertTrue(torch.equal(a, b), name)
                full = self.build().eval()
                full.load_state_dict(model.state_dict())
                self.assertFalse(torch.equal(full(pts, raster, tokens), full(other_pts, other_raster, tokens)))
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "a.pt"
                torch.save({"model_state_dict": model.state_dict(), "config": {"model": {"without_input": name}}}, path)
                with self.assertRaises(ValueError):
                    export_from_pytorch_checkpoint(path, Path(tmp) / "a.ctsn")
        with self.assertRaises(ValueError):
            self.build(without_input="both")


if __name__ == "__main__":
    unittest.main()
