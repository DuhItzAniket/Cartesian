"""Test of the order of steps in reproduce_paper.sh and verify_all.sh.  Run: python3 scripts/test_reproduce_paper.py

Both scripts run in a small copy of the repository in which compilers, engines and benchmark programs are
replaced by stubs that write prepared results.  compare_results.py, provenance.py and check_claims.py are real.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import compare_results as cr  # noqa: E402

ROOT = cr.REPO_ROOT
VALUE = "gray_scott_rd2d.v_mean"  # a value of wave10, neither a time nor a bound

# Every program: write the prepared file for each argument that names one, or print it for exports.
STUB = """#!{python}
import os, pathlib, shutil, sys
prepared, args = pathlib.Path({prepared!r}), sys.argv[1:]
for a in args:
    if (prepared / os.path.basename(a)).is_file():
        shutil.copyfile(prepared / os.path.basename(a), a)
if "export-dataset" in args:
    print((prepared / ("sharded_exporter.json" if "--shards" in args else "exporter.json")).read_text())
if "lean_proofs_smoke_100" in args:
    out = pathlib.Path(args[args.index("--vault-root") + 1]) / "datasets" / "lean_proofs_smoke_100"
    out.mkdir(parents=True)
    shutil.copyfile(prepared / "proof_factory.json", out / "manifest.json")
"""


class Update(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.repo, self.prepared, self.bin = (self.dir / n for n in ("repo", "prepared", "bin"))
        for d in (self.prepared, self.bin, self.repo / "benchmarks", self.repo / "paper" / "figures", self.repo / "engines" / "axioma",
                  self.repo / "research-ai" / "tests", self.repo / "studio" / "tests"):
            d.mkdir(parents=True)
        shutil.copytree(ROOT / "scripts", self.repo / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(ROOT / "benchmarks" / "results", self.repo / "benchmarks" / "results")
        (self.repo / "benchmarks" / "results" / "PROVENANCE.json").unlink(missing_ok=True)
        shutil.copytree(ROOT / "benchmarks" / "hybrid", self.repo / "benchmarks" / "hybrid")  # read by test_hybrid_validation.py
        (self.repo / "engines" / "axioma" / "lean-toolchain").write_text("lean")
        (self.repo / "benchmarks" / "cartesian_sr_bench.json").write_text("{}")
        for d in ("research-ai", "studio"):
            (self.repo / d / "tests" / "__init__.py").write_text("")
            (self.repo / d / "tests" / "test_nothing.py").write_text("import unittest\nclass T(unittest.TestCase):\n    def test(self): pass\n")

        build, target = self.dir / "build" / "engines", self.dir / "target" / "release"
        script = (ROOT / "scripts" / "reproduce_paper.sh").read_text() + (ROOT / "scripts" / "verify_all.sh").read_text()
        stubs = [self.bin / n for n in ("cmake", "ctest", "cargo", "lake", "node")]
        stubs += [build / m for m in re.findall(r'"\$\{CPP\}/([\w/-]+)"', script)] + [build / "implicate-rt" / "test_implicate_rt"]
        stubs += [target / m for m in re.findall(r'"\$\{RUST\}/([\w-]+)"', script)]
        stubs += [self.repo / "research-ai" / "cartesian_ai" / m for m in re.findall(r'"\$\{AI\}/([\w]+\.py)"', script)]
        stubs += [self.repo / p for p in ("studio/server.py", "benchmarks/generate_figures.py", "scripts/verify_lean.sh", "scripts/check_export.py",
                                          "scripts/test_check_export.py", "scripts/test_reproduce_paper.py", "scripts/test_compare_results.py", "scripts/test_check_claims.py", "scripts/test_generate_figures.py",
                                          "scripts/test_implicate_v3_heldout.py", "scripts/test_external_baselines_heldout.py")]
        for path in stubs:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(STUB.format(python=sys.executable, prepared=str(self.prepared)))
            path.chmod(0o755)
        # NumPy is needed by the structure search only, which is a stub here.
        (self.dir / "modules").mkdir()
        (self.dir / "modules" / "numpy.py").write_text('__version__ = "stub"\n')
        # The figures are not the subject; the stub must create its output directory.
        (self.repo / "benchmarks" / "generate_figures.py").write_text(
            "import pathlib, sys\npathlib.Path(sys.argv[sys.argv.index('--out') + 1]).mkdir(parents=True, exist_ok=True)\n")

        ledger = json.loads((ROOT / "benchmarks" / "claims.json").read_text(encoding="utf-8"))
        template = next(c for c in ledger["claims"] if c["file"] == "wave10_physics_geometry_bench.json" and not c.get("needs"))
        claims, results = [], self.repo / "benchmarks" / "results"
        for s in cr.SOURCES:
            if not (results / s.published).is_file():
                (results / s.published).write_text('{"placeholder_count": 7}\n')
                needs = ledger["generators"][s.id]["needs"]
                claims.append({**template, "id": f"new.{s.id}", "file": s.published, "path": "placeholder_count", "generator": s.id, "needs": needs, "value": 7})
        claims += [c for c in ledger["claims"] if c.get("value") is not None and c["file"] in {p.name for p in results.glob("*.json")}]
        self.old = cr.descend(json.loads((results / "wave10_physics_geometry_bench.json").read_text()), VALUE.split("."))
        claims.append({k: v for k, v in template.items() if k in ("statement", "file", "generator", "caveat")} | {"id": "test.value", "path": VALUE, "value": self.old})
        (self.repo / "benchmarks" / "claims.json").write_text(json.dumps({**ledger, "claims": claims}))

        for s in cr.SOURCES:
            section = cr.descend(json.loads((results / s.published).read_text()), s.published_path)
            section = {k: v for k, v in section.items() if k not in s.not_generated}
            for key in reversed(s.generated_path):
                section = {key: section}
            if s.id == "wave10":
                section["gray_scott_rd2d"]["v_mean"] = self.new = 2 * self.old
            (self.prepared / s.generated).write_text(json.dumps(section))

    def run_script(self, quoted, *args):
        (self.repo / "README.md").write_text(f"mean <!--claim test.value-->{quoted:.4f}<!--/claim-->\n", encoding="utf-8")
        env = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}", "HOME": str(self.dir), "CARTESIAN_BUILD_DIR": str(self.dir / "build"),
               "CARGO_TARGET_DIR": str(self.dir / "target"), "TMPDIR": str(self.dir), "PYTHONPATH": str(self.dir / "modules")}
        done = subprocess.run(["bash", str(self.repo / "scripts" / "reproduce_paper.sh"), *args], capture_output=True, text=True, env=env, timeout=300)
        ledger = json.loads((self.repo / "benchmarks" / "claims.json").read_text())
        value = next(c["value"] for c in ledger["claims"] if c["id"] == "test.value")
        self.assertEqual(sorted(p.name for p in self.dir.glob("cartesian_*")), [])  # temporary files are removed
        return done.returncode, done.stdout + done.stderr, value

    def test_an_update_succeeds_when_the_texts_quote_the_new_values(self):
        code, out, value = self.run_script(2 * self.old, "--update", "--force")
        self.assertEqual((code, value), (0, self.new), out[-3000:])
        self.assertIn("PASS: published results replaced; ledger, figures and texts agree", out)
        # Now the published values, the ledger and the text agree: a run that changes nothing passes completely.
        code, out, _ = self.run_script(self.new)
        self.assertEqual(code, 0, out[-3000:])

    def test_an_update_lists_texts_that_quote_the_old_values(self):
        code, out, value = self.run_script(self.old, "--update", "--force")
        self.assertEqual((code, value), (0, self.new), out[-3000:])
        self.assertIn("FAIL: README.md:1: test.value: quoted", out)
        self.assertIn("The texts do not agree with them yet", out)
        self.assertNotIn("PASS: published", out)

    def test_without_an_update_a_text_that_disagrees_fails_at_once(self):
        code, out, value = self.run_script(2 * self.old)
        self.assertEqual((code, value), (1, self.old), out[-3000:])
        self.assertIn("FAIL: README.md:1: test.value: quoted", out)
        self.assertNotIn("[2/4]", out)


if __name__ == "__main__":
    unittest.main()
