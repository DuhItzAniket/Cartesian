"""Tests of benchmarks/generate_figures.py.  Run: python3 scripts/test_generate_figures.py"""

import contextlib
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "benchmarks"))

import generate_figures as gf  # noqa: E402

RESULTS = REPO_ROOT / "benchmarks" / "results"
SVG = "{http://www.w3.org/2000/svg}"


def draw(results: Path, out: Path) -> dict:
    with contextlib.redirect_stdout(io.StringIO()):
        gf.main(["--results", str(results), "--out", str(out)])
    return json.loads((out / "captions.json").read_text(encoding="utf-8"))


class Figures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.dir = Path(tmp.name)
        cls.captions = draw(RESULTS, cls.dir / "a")

    def test_committed_figures_are_up_to_date(self):
        committed = REPO_ROOT / "paper" / "figures"
        names = {p.name for p in (self.dir / "a").iterdir()}
        self.assertEqual(names, {p.name for p in committed.iterdir()})
        for name in names:
            self.assertEqual((committed / name).read_bytes(), (self.dir / "a" / name).read_bytes(), name)

    def test_every_figure_has_a_caption_and_existing_sources(self):
        self.assertEqual(len(self.captions), 10)
        for name, info in self.captions.items():
            for key in ("title", "caption", "alt"):
                self.assertTrue(info[key].strip(), (name, key))
            self.assertTrue(info["sources"], name)
            for source in info["sources"]:
                self.assertTrue((REPO_ROOT / source).is_file(), source)

    def test_all_marks_and_labels_lie_inside_the_canvas(self):
        for info in self.captions.values():
            root = ET.parse(self.dir / "a" / info["file"]).getroot()
            _, _, width, height = map(float, root.get("viewBox").split())
            for e in root.iter():
                for kx, ky in (("x", "y"), ("cx", "cy"), ("x1", "y1"), ("x2", "y2")):
                    if e.get(kx) is not None:
                        self.assertTrue(0 <= float(e.get(kx)) <= width and 0 <= float(e.get(ky)) <= height, (info["file"], e.attrib))
                if e.tag == SVG + "text" and not e.get("transform"):
                    text, size = "".join(e.itertext()), float(e.get("font-size"))
                    w, x = gf.text_width(text, size), float(e.get("x"))
                    left = x - {"middle": w / 2, "end": w}.get(e.get("text-anchor"), 0)
                    self.assertGreaterEqual(left, -2, (info["file"], text))
                    self.assertLessEqual(left + w, width + 6, (info["file"], text))

    def test_no_two_texts_overlap(self):
        for info in self.captions.values():
            boxes = []
            for e in ET.parse(self.dir / "a" / info["file"]).getroot().iter(SVG + "text"):
                text, size, x, y = "".join(e.itertext()), float(e.get("font-size")), float(e.get("x")), float(e.get("y"))
                w = gf.text_width(text, size)
                a = -{"middle": w / 2, "end": w}.get(e.get("text-anchor"), 0)
                # Height of the letters without the space above and below, so that close lines do not count.
                box = (x - 0.7 * size, y - a - w, x, y - a) if e.get("transform") else (x + a, y - 0.7 * size, x + a + w, y)
                for other, name in boxes:
                    apart = box[2] <= other[0] + 1 or other[2] <= box[0] + 1 or box[3] <= other[1] or other[3] <= box[1]
                    self.assertTrue(apart, (info["file"], name, text))
                boxes.append((box, text))
            self.assertGreater(len(boxes), 10)

    def test_no_withdrawn_claim_and_no_measured_speed(self):
        text = " ".join(info["caption"] + " " + info["title"] + " " + info["alt"] for info in self.captions.values())
        for info in self.captions.values():
            root = ET.parse(self.dir / "a" / info["file"]).getroot()
            text += " " + " ".join("".join(e.itertext()) for e in root.iter(SVG + "text"))
        text = text.replace("no structure is discovered", "")
        for pattern in (r"43\.6", r"3,?033", r"speed-?up", r"tok(ens)?/s", r"out-of-distribution", r"\bOOD\b", r"[Dd]iscover"):
            self.assertIsNone(re.search(pattern, text), pattern)

    def test_a_changed_result_changes_the_figure(self):
        changed = self.dir / "results"
        shutil.copytree(RESULTS, changed)
        path = changed / "l4_physics_45m_eval_report.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["physics_and_math_beam_eval"]["by_system"]["pde_heat"]["exact_match_rate"] = 0.5
        path.write_text(json.dumps(data), encoding="utf-8")
        captions = draw(changed, self.dir / "b")
        self.assertIn("and 4 of the 48 physical laws", captions["fig5_l4_training_and_em_kerr"]["caption"])

    def test_additional_affine_evaluations_are_counted(self):
        changed = self.dir / "results_affine"
        shutil.copytree(RESULTS, changed)
        path = changed / "wave13_community_benchmarks.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        bench = data["implicit_1k_benchmark"]
        for c in [*bench["families"], bench["totals"]]:
            c.update(naive_ia_evals=100, affine_evals=90, affine_form_evals=40, naive_ia_boundary_cells=10, affine_boundary_cells=10)
        path.write_text(json.dumps(data), encoding="utf-8")
        caption = draw(changed, self.dir / "d")["fig7_affine_ns2d_and_prover"]["caption"]
        self.assertIn("100 evaluations with intervals and 130 with affine forms", caption)
        svg = ET.parse(self.dir / "d" / "fig7_affine_ns2d_and_prover.svg").getroot()
        self.assertEqual(sum("".join(e.itertext()) == "+30" for e in svg.iter(SVG + "text")), 6)

    def test_the_physics_model_and_the_baselines_are_compared_on_the_same_records(self):
        changed = self.dir / "results_baselines"
        shutil.copytree(RESULTS, changed)
        methods = {m: {"num_samples": 8, "exact_match_count": n, "token_overlap_accuracy": v}
                   for m, n, v in (("constant_guess_per_system", 0, 0.8), ("nearest_neighbour", 2, 0.7))}
        whole = {m: {**v, "token_overlap_accuracy": v["token_overlap_accuracy"] - 0.3} for m, v in methods.items()}
        base = {"records": {"num_samples": 66, "in_training_split": 5, "target_occurs_in_training": 6}, "baseline_training_records": 1000,
                "overall_66": whole, "by_system": {key: methods for key, _ in gf.SYSTEMS}}
        (changed / "l4_physics_45m_baselines.json").write_text(json.dumps(base), encoding="utf-8")
        caption = draw(changed, self.dir / "e")["fig5_l4_training_and_em_kerr"]["caption"]
        self.assertIn("reaches 50.0 % on the same records and the target of the closest of 1,000 training records 40.0 %, with 0 and 2 exact", caption)
        self.assertIn("80.0 % for the constant answer and 70.0 % for the closest record", caption)
        self.assertIn("does not exceed the constant answer for: heat", caption)

    def test_the_released_models_are_shown_beside_the_closed_list(self):
        name = "fig6_neural_lm_and_kvcache"
        self.assertIn("benchmarks/results/released_models_heldout.json", self.captions[name]["sources"])
        self.assertIn("v0: 465, 514, 532 and 427 of 543", self.captions[name]["caption"])
        self.assertIn("The structure of every record occurs in training.", self.captions[name]["caption"])
        texts = ["".join(e.itertext()) for e in ET.parse(self.dir / "a" / f"{name}.svg").getroot().iter(SVG + "text")]
        for label in ("closed list", "network, selected", "share of records / %, axis from 70"):
            self.assertIn(label, texts)
        changed = self.dir / "results_released"
        shutil.copytree(RESULTS, changed)
        path = changed / "released_models_heldout.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["models"]["v0"]["results"]["target_not_in_training"]["closed_list"]["overall"]["recovered"].update(count=500)
        data["models"]["v1"]["skeleton_in_training"]["target_not_in_training"]["overall"]["count"] -= 3
        path.write_text(json.dumps(data), encoding="utf-8")
        caption = draw(changed, self.dir / "g")[name]["caption"]
        self.assertIn("v0: 465, 514, 500 and 427 of 543", caption)
        self.assertIn("The structure of 3 records does not occur in training.", caption)

    def test_the_prover_figure_shows_failed_gates_and_every_policy(self):
        caption = self.captions["fig9_inductive_prover"]["caption"]
        self.assertIn("Gates passed: G0, G1, G2, G3a, G3b; failed: G4, G5, G6.", caption)
        self.assertIn("a secondary tier without a gate", caption)
        self.assertIn("a different resource", caption)
        svg = ET.parse(self.dir / "a" / "fig9_inductive_prover.svg").getroot()
        texts = ["".join(e.itertext()) for e in svg.iter(SVG + "text")]
        self.assertEqual([t for t in texts if t.endswith("failed")], ["G4 failed", "G5 failed", "G6 failed"])
        self.assertEqual(texts.count("G3b passed"), 5)
        for name in ("network", "linear model", "frequency and size", "frequency", "goal size", "breadth first", "uniform"):
            self.assertGreaterEqual(texts.count(name), 2, name)
        self.assertEqual(len(list(svg.iter(SVG + "polyline"))), 8)

    def test_the_prover_figure_follows_the_result_file(self):
        changed = self.dir / "results_prover"
        shutil.copytree(RESULTS, changed)
        path = changed / "prover_cpu_1m.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["gates"]["G3b"]["passed"] = False
        data["rates"]["C_defs"]["256"]["neural"]["rate"] = 0.1
        data["comparisons"]["C_defs"]["256"]["freq_size"].update(difference=-0.02, low=-0.05, high=0.01)
        path.write_text(json.dumps(data), encoding="utf-8")
        caption = draw(changed, self.dir / "f")["fig9_inductive_prover"]["caption"]
        self.assertIn("network 56.2 % and 10.0 %", caption)
        self.assertIn("Frequency and size at 256 steps: −2.0 points, 97.5 % interval −5.0 to +1.0", caption)
        self.assertIn("failed: G3b, G4, G5, G6.", caption)

    def test_the_registered_run_is_shown_with_both_gates_and_the_post_hoc_list(self):
        name = "fig10_identifiable_v3"
        caption = self.captions[name]["caption"]
        for part in ("gate G6, met: 2,297 against 2,166 of 2,440", "gate G7, not met: 427 against 626 of 800", "13 are recovered only by the network and 16 only by this list",
                     "at 1 %: 194, 138, 194 and 209 of 212", "is exploratory", "The network itself recovers 3 of 800."):
            self.assertIn(part, caption)
        texts = ["".join(e.itertext()) for e in ET.parse(self.dir / "a" / f"{name}.svg").getroot().iter(SVG + "text")]
        for label in ("closed list, registered", "list with frequencies (post hoc)", "all training terms, registered", "the same, trajectory fit (post hoc)", "laws recovered / %, axis from 20"):
            self.assertIn(label, texts)
        changed = self.dir / "results_v3"
        shutil.copytree(RESULTS, changed)
        path = changed / "implicate_v3_physics.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["verdict"]["gates"][5].update(met=False, count=2000)
        data["results"]["test_unseen_constants"]["training_structures_ic"]["trajectories_by_noise"]["0.01"]["recovered"].update(count=111)
        path.write_text(json.dumps(data), encoding="utf-8")
        caption = draw(changed, self.dir / "h")[name]["caption"]
        self.assertIn("gate G6, not met: 2,000 against 2,166", caption)
        self.assertIn("at 1 %: 194, 111, 194 and 209 of 212", caption)

    def test_labels_of_close_curves_are_moved_apart(self):
        ys = gf.spread([10.0, 11.0, 30.0], 9.5)
        self.assertTrue(all(b - a >= 9.5 - 1e-6 for a, b in zip(ys, ys[1:])))
        self.assertAlmostEqual(ys[2], 30.0)

    def test_a_missing_result_file_is_an_error(self):
        empty = self.dir / "empty"
        empty.mkdir()
        with self.assertRaises(FileNotFoundError):
            draw(empty, self.dir / "c")


if __name__ == "__main__":
    unittest.main()
