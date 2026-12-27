"""Tests of check_claims.py and provenance.py.  Run: python3 scripts/test_check_claims.py"""

import contextlib
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_claims as cc  # noqa: E402
import compare_results  # noqa: E402
import provenance  # noqa: E402

RESULTS = cc.REPO_ROOT / "benchmarks" / "results"


class Paths(unittest.TestCase):
    data = {"a": {"rows": [{"name": "x", "dt": 0.04, "v": 1.5, "ok": True}, {"name": "y", "dt": 0.005, "v": 2.5, "ok": False}], "k_1e-5": 3},
            "by": {"heat": {"v": 0.25}, "wave": {"v": 0.75}, "other": {"v": 9}}, "noise": {"0": 5, "0.01": 6}}

    def test_forms(self):
        for path, reduce, want in (
            ("a.rows[1].v", None, 2.5),
            ("a.rows[name=x].v", None, 1.5),
            ("a.rows[name=y,dt=0.005].v", None, 2.5),
            ("a.rows[*].v", "max", 2.5),
            ("a.rows[*].v", "sum", 4.0),
            ("a.rows[*].ok", "count", 1),
            ("a.rows[*].v", "mean", 2.0),
            ("by.{heat,wave}.v", "mean", 0.5),
            ("a.k_1e-5", None, 3),
            ('noise."0.01"', None, 6),
            (["a.gone", "a.k_1e-5"], None, 3),
        ):
            self.assertEqual(cc.resolve(self.data, path, reduce), want, path)

    def test_failures(self):
        for path, error in (("a.gone", KeyError), ("a.rows[5].v", KeyError), ("a.rows[5]", KeyError), ("a.rows[name=z].v", KeyError), ("by.{heat,gone}.v", KeyError), ("by.{heat,wave}.v", ValueError), ("a.rows", ValueError), ("a.rows[*].v", ValueError)):
            with self.assertRaises(error, msg=path):
                cc.resolve(self.data, path, None)

    def test_wilson(self):
        lo, hi = cc.wilson(449, 600)
        self.assertAlmostEqual(lo, 0.7121, places=4)
        self.assertAlmostEqual(hi, 0.7814, places=4)
        self.assertEqual(cc.wilson(0, 10)[0], 0.0)


class Quotes(unittest.TestCase):
    def ok(self, text, claim, end=""):
        self.assertIsNone(cc.check_quote(text, claim, end), (text, claim))

    def bad(self, text, claim, end=""):
        self.assertIsNotNone(cc.check_quote(text, claim, end), (text, claim))

    def test_rounding(self):
        c = {"value": 3.99999451724}
        for t in ("4", "4.00", "3.99999", "$4.000$"):
            self.ok(t, c)
        for t in ("3.99", "4.1", "3.99998", "3"):
            self.bad(t, c)

    def test_powers_of_ten(self):
        c = {"value": 1.93094429335e-11}
        for t in ("1.93e-11", "1.9 × 10⁻¹¹", "$1.93\\times 10^{-11}$", "$\\mathbf{1.93\\times 10^{-11}}$", "2 × 10^-11"):
            self.ok(t, c)
        for t in ("1.94e-11", "1.93e-12", "1.93", "1.94 × 10⁻¹¹"):
            self.bad(t, c)

    def test_thousands_signs_and_percent(self):
        self.ok("620,924", {"value": 620924})
        self.ok("$11{,}216$", {"value": 11216})
        self.bad("620,923", {"value": 620924})
        self.ok("−7.63 %", {"value": -7.6306, "unit": "%"})
        self.bad("7.63 %", {"value": -7.6306, "unit": "%"})
        self.ok("86.9 %", {"value": 0.8693, "unit": ""})
        self.ok("86.93\\%", {"value": 0.8693})
        self.bad("87.9 %", {"value": 0.8693})

    def test_counts(self):
        c = {"value": 449, "total": 600, "ci95": cc.wilson(449, 600)}
        for t in ("449/600", "449 of 600", "449 out of 600", "449", "74.8 %"):
            self.ok(t, c)
        for t in ("450/600", "449/601", "75.8 %"):
            self.bad(t, c)
        self.ok("0.71", c, "low")
        self.ok("78.1 %", c, "high")
        self.bad("0.78", c, "low")

    def test_bounds(self):
        c = {"value": 7.4e-12}
        for t in ("< 1e-11", "$\\le 10^{-11}$", "at most 8 × 10⁻¹²", "≤ 7.4e-12"):
            self.ok(t, c)
        for t in ("< 1e-12", "> 1e-11", "at most 7e-12"):
            self.bad(t, c)

    def test_unavailable_or_unclear(self):
        self.bad("12", {"value": None})
        self.bad("several", {"value": 12})
        self.bad("7328 to 4740", {"value": 7328})


class Ledger(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.results = self.dir / "results"
        shutil.copytree(RESULTS, self.results)
        (self.results / "PROVENANCE.json").unlink(missing_ok=True)  # the tests change files that it describes
        self.ledger = self.dir / "claims.json"
        shutil.copyfile(cc.LEDGER, self.ledger)

    def run_check(self, *extra, text=None):
        files = ["--text", str(text or self.empty())]
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = cc.main(["--results", str(self.results), "--ledger", str(self.ledger), *files, *extra])
        return code, out.getvalue()

    def empty(self):
        path = self.dir / "empty.md"
        path.write_text("")
        return path

    def edit(self, ident="pendulum.yoshida4.order", **changes):
        data = json.loads(self.ledger.read_text(encoding="utf-8"))
        entry = next(c for c in data["claims"] if c["id"] == ident)
        entry.update(changes)
        self.ledger.write_text(json.dumps(data), encoding="utf-8")

    def test_committed_ledger_agrees_with_results(self):
        # The quoted numbers are checked by `check_claims.py --strict-text`, which verify_all.sh and CI run after
        # this file. During an update they may differ from the published values until the text is changed.
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            self.assertEqual(cc.main(["--text", str(self.empty())]), 0, out.getvalue())

    def test_generators_are_those_of_the_reproduction_script(self):
        data = json.loads(cc.LEDGER.read_text(encoding="utf-8"))
        for s in compare_results.SOURCES:
            self.assertEqual(data["generators"][s.id]["files"], [s.published], s.id)
            self.assertEqual("pytorch" in data["generators"][s.id]["needs"], s.group == "models", s.id)
        script = (cc.REPO_ROOT / "scripts" / "reproduce_paper.sh").read_text(encoding="utf-8")
        for s in compare_results.SOURCES:
            self.assertIn(f'"${{GEN}}/{s.generated}"', script, s.id)

    def test_scores_of_expressions_name_the_metric_they_quote(self):
        metric = {"Laws recovered": "recovered", "Exact expressions": "exact_canonical", "Correct structures": "skeleton_match"}
        for c in json.loads(cc.LEDGER.read_text(encoding="utf-8"))["claims"]:
            for words, field in metric.items():
                if c["statement"].startswith(words):
                    self.assertTrue(field in c["path"] and not any(f in c["path"] for f in metric.values() if f != field), c["id"])

    def test_counts_in_the_caveats_of_the_reference_runs_are_those_of_the_file(self):
        """A p value does not say which method is ahead, so its caveat holds the two counts of discordant records."""
        data = json.loads((RESULTS / "implicate_cpu_reference.json").read_text(encoding="utf-8"))
        claims = {c["id"]: c for c in json.loads(cc.LEDGER.read_text(encoding="utf-8"))["claims"] if c["id"].startswith("cpu_ref.")}
        for c in claims.values():
            if c["id"].endswith(".p"):
                first, second = (cc.resolve(data, c["path"][: -len("p")] + k, None) for k in ("only_first", "only_second"))
                self.assertIn(f"Recovered by the first method only: {first} records; by the second only: {second}.", c["caveat"], c["id"])
            elif "closed list" in c["caveat"] and ".constants." in c["id"] and ".noise_" not in c["id"]:
                run = c["id"].split(".")[1]
                for scope in ("physics", "composite_laws", "all_physics") if run.startswith("composite") else ("physics",):
                    self.assertRegex(c["caveat"], rf"\b{claims[f'cpu_ref.{run}.constants.closed_list.{scope}']['value']} of", c["id"])

    def test_a_changed_result_is_noticed_and_update_repairs_it(self):
        path = self.results / "cpp_physics_benchmarks.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        next(m for m in data["symplectic_ablation"]["methods"] if m["name"] == "yoshida4")["empirical_convergence_order"] = 3.5
        path.write_text(json.dumps(data), encoding="utf-8")
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("pendulum.yoshida4.order", out)
        self.assertEqual(self.run_check("--update")[0], 0)
        self.assertEqual(self.run_check()[0], 0)

    def test_a_wrong_entry_fails(self):
        for change, message in (
            ({"value": 4.5}, "ledger"),
            ({"value": 3.99999451}, "ledger"),  # not rounded in the ledger, only in the text
            ({"reduce": "max"}, "belong together"),
            ({"ident": "replay.false_accepted", "total": 7}, "ledger"),
            ({"ident": "replay.false_accepted", "ci95": [0.0, 0.1]}, "ledger"),
            ({"ident": "cpu_model.parameters", "needs": []}, "its generator needs ['pytorch']"),
            ({"generator": "nobody"}, "unknown generator"),
            ({"caveat": ""}, "no caveat"),
            ({"file": "wave10_physics_geometry_bench.json"}, "does not write"),
            ({"path": "symplectic_ablation.methods[name=yoshida4].runs[dt=0.04].steps_per_sec"}, "idle_machine"),
            ({"needs": ["luck"]}, "unknown needs"),
            ({"id": "pendulum.rk4.order"}, "repeated id"),
            ({"comment": "x"}, "unknown field"),
        ):
            shutil.copyfile(cc.LEDGER, self.ledger)
            self.edit(**change)
            code, out = self.run_check()
            self.assertEqual(code, 1, change)
            self.assertIn(message, out)
        before = self.ledger.read_bytes()
        self.assertEqual(self.run_check("--update")[0], 1)
        self.assertEqual(self.ledger.read_bytes(), before)  # a defective ledger is not written

    def test_a_count_written_as_text_is_a_count(self):
        (self.results / "new.json").write_text('{"score": {"heat": "39/40"}, "name": "a/b"}')
        self.assertEqual(cc.measure({"file": "new.json", "path": "score.heat"}, self.results), {"value": 39, "total": 40, "ci95": cc.wilson(39, 40)})
        self.assertEqual(cc.measure({"file": "new.json", "path": "name"}, self.results), {"value": "a/b"})

    def test_all_maintained_texts_are_checked(self):
        checked = {p for pattern in cc.TEXTS for p in cc.REPO_ROOT.glob(pattern)}
        tracked = subprocess.run(["git", "ls-files", "-z", "*.md", "*.tex"], capture_output=True, text=True, cwd=cc.REPO_ROOT, check=True).stdout
        for name in tracked.split("\0"):
            if name and not name.startswith((".github/", "benchmarks/")):
                self.assertIn(cc.REPO_ROOT / name, checked)

    def test_a_message_says_which_of_two_files_of_the_same_name(self):
        out = io.StringIO()
        with mock.patch.object(cc, "REPO_ROOT", self.results.parent.resolve()), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            for folder in (self.results.parent, self.results.parent / "research-ai"):
                folder.mkdir(exist_ok=True)
                (folder / "README.md").write_text("The tape uses\nregister allocation. <!--claim no.such-->1<!--/claim-->\n")
            self.assertEqual(cc.main(["--results", str(self.results), "--ledger", str(self.ledger), "--strict-text"]), 1)
        for name in ("README.md", "research-ai/README.md"):
            self.assertIn(f"FAIL: {name}:2: unknown claim 'no.such'", out.getvalue())
            self.assertIn(f"FAIL: {name}:2: the tape does not allocate registers", out.getvalue())

    def test_an_unlisted_result_file_fails(self):
        (self.results / "new.json").write_text("{}")
        self.assertIn("no claim refers to it", self.run_check()[1])

    def test_a_missing_result_file_fails(self):
        (self.results / "wave10_physics_geometry_bench.json").unlink()
        self.assertEqual(self.run_check()[0], 1)

    def test_markers(self):
        md, tex = self.dir / "t.md", self.dir / "t.tex"
        for path, text, code in (
            (md, "order <!--claim pendulum.yoshida4.order-->4.000<!--/claim-->.", 0),
            (md, "order <!--claim pendulum.yoshida4.order-->3.9<!--/claim-->.", 1),
            (md, "order <!--claim no.such-->4.000<!--/claim-->.", 1),
            (md, "order <!--claim pendulum.yoshida4.order-->4.000.", 1),
            (tex, "order \\claim{pendulum.yoshida4.order}{$\\mathbf{4.000}$}.", 0),
            (tex, "error \\claim{pendulum.yoshida4.dt0005.max}{$1.93\\times 10^{-11}$}", 0),
            (tex, "order \\claim{pendulum.yoshida4.order}{$3.9$}.", 1),
            (tex, "order \\claim{pendulum.yoshida4.order}.", 1),
            (tex, "% \\claim{no.such}{1}\n\\newcommand{\\claim}[2]{#2}", 0),
        ):
            path.write_text(text, encoding="utf-8")
            got, out = self.run_check(text=path)
            self.assertEqual(got, code, (text, out))

    def test_withdrawn_statements_fail_only_when_asked(self):
        path = self.dir / "t.md"
        path.write_text("a 43.6x speedup")
        self.assertEqual(self.run_check(text=path)[0], 0)
        self.assertEqual(self.run_check("--strict-text", text=path)[0], 1)

    def test_withdrawn_statements_are_found_across_line_breaks(self):
        path = self.dir / "t.md"
        path.write_text("one\n\nthree  spaces, then spectral\n    vorticity and\n0/1,000 missed", encoding="utf-8")
        patterns = json.loads(cc.LEDGER.read_text(encoding="utf-8"))["withdrawn"]
        found = cc.withdrawn_statements(path.name, path.read_text(encoding="utf-8"), patterns)
        self.assertEqual([f.split(": ")[0] for f in found], ["t.md:3", "t.md:5"])

    def test_every_withdrawn_pattern_matches_its_statement_and_not_other_numbers(self):
        patterns = json.loads(cc.LEDGER.read_text(encoding="utf-8"))["withdrawn"]
        statements = ["43.6x", "$40.1\\times$", "3,033", "3{,}033", "19,636", "8.49 min", "PDEBench-OOD", "OOD regimes", "spectral vorticity", "0/1,000",
                      "12,669", "1{,}927", "$3.93\\times$", "38/38", "29/29", "30/30 Rust", "31/31", "17/17", "24-problem held-out",
                      "register-allocated", "native REST"]
        for s in statements:
            self.assertTrue(cc.withdrawn_statements("t", s, patterns), s)
        for w in patterns:
            self.assertTrue(any(cc.withdrawn_statements("t", s, [w]) for s in statements), w)
        for s in ("143.6 times", "a width of 43.6", "13,033", "3,0331", "10/1,000", "22,693,000", "438/3800"):
            self.assertEqual(cc.withdrawn_statements("t", s, patterns), [], s)

    def test_complete_requires_a_value_for_every_entry_that_was_run(self):
        path = self.results / "cpp_physics_benchmarks.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        method = next(m for m in data["symplectic_ablation"]["methods"] if m["name"] == "yoshida4")
        method["renamed"] = method.pop("empirical_convergence_order")
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.run_check("--sources-only")[0], 0)
        for mode in ("--sources-only", "--update"):
            code, out = self.run_check(mode, "--complete", "pytorch")
            self.assertEqual(code, 1)
            self.assertIn("pendulum.yoshida4.order: cpp_physics_benchmarks.json has no value", out)
            self.assertNotIn("cpu_model.parameters", out)
        self.assertIn("cpp_physics", self.run_check("--sources-only", "--complete")[1])

    def test_an_update_is_not_blocked_by_text_that_quotes_the_old_value(self):
        self.edit(value=3.5)
        path = self.dir / "t.md"
        path.write_text("order <!--claim pendulum.yoshida4.order-->3.5<!--/claim-->.")
        self.assertEqual(self.run_check(text=path)[0], 1)  # the ledger is wrong
        code, out = self.run_check("--update", text=path)
        self.assertEqual(code, 0, out)
        self.assertIn("text to change: t.md:1: pendulum.yoshida4.order", out)
        self.assertEqual(self.run_check(text=path)[0], 1)  # now the text is wrong

    def publish(self, ident):
        """Pretend that a run wrote the published file of one source."""
        source = next(s for s in compare_results.SOURCES if s.id == ident)
        generated = self.dir / f"generated_{ident}"
        generated.mkdir()
        shutil.copyfile(self.results / source.published, generated / source.generated)
        start, record = self.dir / "start.json", generated / "PROVENANCE.json"
        self.assertEqual(provenance.main(["start", "--out", str(start), "--seconds", "0.05"]), 0)
        self.assertEqual(provenance.main(["finish", "--start", str(start), "--generated", str(generated), "--out", str(record)]), 0)
        self.assertEqual(provenance.main(["publish", "--generated", str(generated), "--published", str(self.results)]), 0)
        return source, json.loads(record.read_text()), json.loads((self.results / "PROVENANCE.json").read_text())

    def test_provenance_is_checked(self):
        source, record, published = self.publish("wave10")
        for section, key in (("git", "commit"), ("git", "dirty"), ("toolchains", "c++"), ("machine", "cpu_model"), ("load", "average_1_5_15_min_at_end")):
            self.assertIn(key, record[section])
        path = self.results / source.published
        self.assertEqual(record["sha256"][source.generated], hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(list(published["files"]), [source.published])
        self.assertIn("l4_eval_report.json", published["files_without_provenance"])
        self.assertEqual(self.run_check()[0], 0)
        path.write_text(path.read_text() + "\n")
        self.assertIn("not the file recorded", self.run_check()[1])
        (self.results / "new.json").write_text("{}")
        self.assertIn("new.json is not mentioned in PROVENANCE.json", self.run_check()[1])

    def test_sections_that_a_run_did_not_write_are_named(self):
        self.assertEqual(self.publish("wave10")[2]["files"]["wave10_physics_geometry_bench.json"]["sections_not_from_this_run"], [])
        data = json.loads((self.results / "wave12_implicate_rt_prover_bench.json").read_text())
        generated = self.dir / "generated_prover"
        generated.mkdir()
        (generated / "prover.json").write_text(json.dumps({"minif2f_cartesian_lean4": data["minif2f_cartesian_lean4"]}))
        shutil.copyfile(self.dir / "generated_wave10" / "PROVENANCE.json", generated / "PROVENANCE.json")
        self.assertEqual(provenance.main(["publish", "--generated", str(generated), "--published", str(self.results)]), 0)
        entry = json.loads((self.results / "PROVENANCE.json").read_text())["files"]["wave12_implicate_rt_prover_bench.json"]
        self.assertIn("implicate_rt_v2_35m", entry["sections_not_from_this_run"])
        self.assertNotIn("minif2f_cartesian_lean4", entry["sections_not_from_this_run"])

    def test_uncommitted_changes_are_recorded_and_unfit_for_publication(self):
        repo = self.dir / "repo"
        (repo / "engines" / "axioma").mkdir(parents=True)
        (repo / "benchmarks" / "results").mkdir(parents=True)
        (repo / "engines" / "axioma" / "lean-toolchain").write_text("lean")
        (repo / "benchmarks" / "results" / "a.json").write_text("{}")
        git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        subprocess.run([*git, "add", "."], check=True)
        subprocess.run([*git, "commit", "-qm", "x"], check=True)
        start = self.dir / "start.json"

        def run():
            with mock.patch.object(provenance, "REPO_ROOT", repo), contextlib.redirect_stderr(io.StringIO()):
                code = provenance.main(["start", "--out", str(start), "--seconds", "0.05", "--max-busy", "2"])
            return code, json.loads(start.read_text())["git"]

        (repo / "benchmarks" / "results" / "a.json").write_text("[]")  # an output, not a source
        self.assertEqual(run()[0], 0)
        self.assertFalse(run()[1]["dirty"])
        (repo / "engines" / "new.rs").write_text("")
        code, state = run()
        self.assertEqual((code, state["dirty"], state["changed_files"]), (3, True, ["engines/new.rs"]))

    def test_a_file_that_was_not_replaced_is_not_attributed_to_the_run(self):
        _, _, _ = self.publish("wave10")
        before = (self.results / "PROVENANCE.json").read_bytes()
        generated = self.dir / "generated_wave10"
        path = generated / "wave10.json"
        data = json.loads(path.read_text())
        data["polytope4d_ana_kata"]["five_slices_total_us"] = 1.0
        path.write_text(json.dumps(data))
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(provenance.main(["publish", "--generated", str(generated), "--published", str(self.results)]), 1)
        self.assertIn("does not hold the values", err.getvalue())
        self.assertEqual((self.results / "PROVENANCE.json").read_bytes(), before)

    def test_an_earlier_run_is_remembered(self):
        first, _, _ = self.publish("wave10")
        second, _, published = self.publish("ablation")
        self.assertEqual(list(published["files"]), [second.published])
        self.assertIn("commit", published["files_from_earlier_runs"][first.published]["run"])
        self.assertNotIn(first.published, published["files_without_provenance"])
        shutil.rmtree(self.dir / f"generated_{first.id}")
        again = self.publish(first.id)[2]
        self.assertNotIn(first.published, again["files_from_earlier_runs"])
        self.assertIn(second.published, again["files_from_earlier_runs"])
        self.assertEqual(self.run_check()[0], 0)
        (self.results / first.published).unlink()
        self.assertIn("not the file recorded", self.run_check()[1])

    def test_a_busy_machine_is_not_fit_for_publication(self):
        start = self.dir / "start.json"
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = provenance.main(["start", "--out", str(start), "--seconds", "0.05", "--max-busy", "-1"])
        self.assertEqual(code, 3)
        self.assertIn("busy", err.getvalue())
        self.assertFalse(json.loads(start.read_text())["fit_for_publication"])


if __name__ == "__main__":
    unittest.main()
