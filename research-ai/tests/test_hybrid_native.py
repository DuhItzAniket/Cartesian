"""The C++ engine against hybrid.py, with the state file of the repository.

Needs NumPy and the program; set CARTESIAN_LAWS_BIN, or build it first: cmake --build build --target implicate_laws. The records are new
draws of the generators, not validation or test records. The comparison on all validation records is in benchmarks/hybrid/gates.json.
"""

import math
import os
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "research-ai"))

try:
    import numpy  # noqa: F401
except ImportError:
    numpy = None

from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

STATE = REPO / "engines" / "implicate-laws" / "data" / "hybrid_state.txt"
PROGRAM = Path(os.environ.get("CARTESIAN_LAWS_BIN", REPO / "build" / "engines" / "implicate-laws" / "implicate_laws"))
TOK = CartesianMathTokenizer()


@unittest.skipIf(numpy is None or not PROGRAM.exists(), "needs NumPy and the program implicate_laws")
class NativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from cartesian_ai.hybrid import read_state

        cls.state = read_state(STATE)

    def same(self, name, mine, other):
        from cartesian_ai.hybrid_native import compare

        row = compare(name, mine, other)
        self.assertTrue(row["first_equal"], row)
        self.assertLess(row["score_difference"], 1e-3, row)
        self.assertLess(row["constant_difference"], 1e-3, row)
        found = other["result"]
        self.assertEqual((mine.close, mine.described, mine.notice, mine.unused_proposals),
                         (found["close"], found["described"], found["notice"], found["unused_proposals"]), name)
        self.assertAlmostEqual(mine.ranked[0].explained, found["laws"][0]["explained"], places=6, msg=name)
        self.assertEqual(mine.suspect and (mine.suspect.index, mine.suspect.structure),
                         (found["suspect"]["index"], found["suspect"]["structure"]) if "suspect" in found else None, name)

    def test_records_of_every_kind(self):
        from cartesian_ai.hybrid import problem_of_record, rank
        from cartesian_ai.hybrid_eval import draw_record
        from cartesian_ai.hybrid_native import record_text, run_program

        types = ("phys_duffing", "phys_composite_potential", "phys_kepler_radial", "phys_kdv", "phys_composite_field", "explicit_1d", "symbolic_diff", "implicit_2d")
        recs = [draw_record(st, 99, i, TOK) for st in types for i in range(2)]
        native = run_program(PROGRAM, STATE, "".join(record_text(r) for r in recs))
        for rec, other in zip(recs, native):
            self.assertEqual(rec["id"], other["id"])
            self.same(rec["id"], rank(problem_of_record(rec), self.state), other)

    def test_proposals(self):
        from cartesian_ai.data_factory import Binary, Const, Unary, Var, parse_prefix_ids
        from cartesian_ai.hybrid import problem_of_record, rank
        from cartesian_ai.hybrid_eval import draw_record
        from cartesian_ai.hybrid_native import record_text, run_program

        x = Var("x")
        odd = Binary("*", Const(1.2), Unary("exp", Binary("*", Const(0.5), Unary("cos", Binary("*", Const(1.1), x)))))
        for sample_type in ("explicit_1d", "phys_double_well", "phys_allen_cahn"):
            rec, wrong = draw_record(sample_type, 98, 0, TOK), draw_record(sample_type, 98, 1, TOK)
            proposals = [(-0.7, parse_prefix_ids(rec["token_ids"], TOK)), (-1.1, parse_prefix_ids(wrong["token_ids"], TOK)), (-2.0, odd)]
            other = run_program(PROGRAM, STATE, record_text(rec, self.state, proposals), 0.4)[0]
            self.same(rec["id"], rank(problem_of_record(rec), self.state, proposals, 0.4), other)

    def test_measured_points(self):
        from cartesian_ai.hybrid import measured_points, rank
        from cartesian_ai.hybrid_native import problem_text, run_program

        rng = random.Random(12)
        problems = {}
        for name, law, scale, sigma in (("saturation", lambda v: 3.0 * v / (v + 1.4), 1e3, None), ("decay", lambda v: 2.0 * math.exp(-v) + 0.3, 1e-4, 0.01),
                                        ("years", lambda v: 5.0 + 0.4 * v, 1.0, None)):
            x = [rng.uniform(0.1, 5.0) for _ in range(20)]
            y = [law(v) + 0.01 * rng.gauss(0.0, 1.0) for v in x]
            shift = 1950.0 if name == "years" else 0.0
            problems[name] = measured_points([scale * v + shift for v in x], y, None if sigma is None else [sigma] * 20)
        x = [0.3 * (i + 1) for i in range(24)]
        noise = [0.02 * rng.gauss(0.0, 1.0) for _ in x]
        line = [2.0 * v + 1.0 + e for v, e in zip(x, noise)]
        problems["wrong point"] = measured_points(x, [v + 9.0 * (i == 9) for i, v in enumerate(line)])
        problems["wrong point, uncertainties"] = measured_points(x, [v + 9.0 * (i == 9) for i, v in enumerate(line)], [0.02] * 24)
        problems["constant"] = measured_points(x, [9.81 + e for e in noise])
        problems["no law"] = measured_points(x, [math.sin(0.4 * v * v) for v in x], [0.01] * 24)
        problems["exact"] = measured_points(x, [v * v - 3.0 * v for v in x])
        problems["few"] = measured_points(x[:7], [math.exp(-v) + 0.3 for v in x[:7]])
        problems["many"] = measured_points([0.01 * i for i in range(1, 801)], [math.sqrt(0.01 * i) + 0.02 * rng.gauss(0.0, 1.0) for i in range(1, 801)])
        problems = {name.replace(" ", "_"): p for name, p in problems.items()}
        native = run_program(PROGRAM, STATE, "".join(problem_text(k, p) for k, p in problems.items()))
        for (name, problem), other in zip(problems.items(), native):
            self.same(name, rank(problem, self.state), other)

    def test_command_line_reads_a_table(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "gas.csv"
            path.write_text("V;P\n" + "".join(f"{v / 10:.1f};{140 / v:.4f}\n".replace(".", ",") for v in range(10, 40, 2)))
            done = subprocess.run([str(PROGRAM), str(STATE), "--points", str(path), "--keep", "2"], capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertRegex(done.stdout, r"1  J .* y = 14(\.0\d*)?/x\n")
            path.write_text("problem function a 99999999999 2\n1 2 3\n")
            done = subprocess.run([str(PROGRAM), str(STATE), "--problems", str(path)], capture_output=True, text=True, check=False)
            self.assertEqual((done.returncode, "bad_alloc" in done.stderr, "too large" in done.stderr), (2, False, True))
            path.write_text("1 2\n3 4 5\n")
            done = subprocess.run([str(PROGRAM), str(STATE), "--points", str(path)], capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, 2)
            self.assertIn("line 2", done.stderr)


if __name__ == "__main__":
    unittest.main()
