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
        self.assertEqual(len(self.captions), 8)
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

    def test_a_missing_result_file_is_an_error(self):
        empty = self.dir / "empty"
        empty.mkdir()
        with self.assertRaises(FileNotFoundError):
            draw(empty, self.dir / "c")


if __name__ == "__main__":
    unittest.main()
