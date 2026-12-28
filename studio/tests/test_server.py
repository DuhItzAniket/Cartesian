"""HTTP tests of the Studio server.

Set CARTESIAN_REQUIRE_NATIVE=1 (as CI does) to make missing native binaries a failure instead of a skip.
"""

import base64
import dataclasses
import contextlib
import http.client
import json
import math
import os
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

STUDIO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STUDIO))

import server as studio  # noqa: E402

REQUIRE_NATIVE = os.environ.get("CARTESIAN_REQUIRE_NATIVE") == "1"


def need_native(test, name):
    if studio.find_binary(name) is None:
        if REQUIRE_NATIVE:
            test.fail(f"{name} is not built")
        test.skipTest(f"{name} is not built")


class ServerCase(unittest.TestCase):
    model = None

    def setUp(self):
        self.server = studio.StudioServer("127.0.0.1", 0, self.model)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, body=None, headers=None, host=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        self.addCleanup(conn.close)
        conn.putrequest(method, path, skip_host=True)
        conn.putheader("Host", host or f"127.0.0.1:{self.port}")
        headers = dict(headers or {})
        raw = None
        if body is not None:
            raw = body if isinstance(body, bytes) else json.dumps(body).encode()
            headers.setdefault("Content-Type", "application/json")
            headers.setdefault("Content-Length", str(len(raw)))
        for k, v in headers.items():
            if v is not None:
                conn.putheader(k, v)
        conn.endheaders(raw)
        resp = conn.getresponse()
        data = resp.read()

        def refuse(token):
            raise AssertionError(f"invalid JSON constant {token}")

        if resp.headers.get_content_type() == "application/json":
            data = json.loads(data, parse_constant=refuse)
        return resp.status, data

    def post(self, path, body, **kw):
        return self.request("POST", path, body, **kw)

    def eval(self, **body):
        status, out = self.post("/api/eval-expr", body)
        self.assertEqual(status, 200, out)
        return out


class RequestGuards(ServerCase):
    def test_foreign_host_is_refused(self):
        for host in ("evil.example", f"evil.example:{self.port}", "127.0.0.1:1", f"127.0.0.1.evil.example:{self.port}"):
            self.assertEqual(self.request("GET", "/api/health", host=host)[0], 421, host)
            self.assertEqual(self.request("GET", "/", host=host)[0], 421, host)
        self.assertEqual(self.request("GET", "/api/health", host=f"localhost:{self.port}")[0], 200)

    def test_repeated_host_header_is_refused(self):
        with socket.create_connection(("127.0.0.1", self.port), timeout=10) as s:
            s.sendall(f"GET /api/health HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nHost: evil.example\r\n\r\n".encode())
            self.assertIn(b" 421 ", s.recv(100))

    def test_foreign_origin_is_refused(self):
        body = {"expression": "x"}
        for origin in ("https://evil.example", "null", "http://127.0.0.1:1", f"https://127.0.0.1:{self.port}"):
            self.assertEqual(self.post("/api/eval-expr", body, headers={"Origin": origin})[0], 403, origin)
        self.assertEqual(self.post("/api/eval-expr", body, headers={"Origin": f"http://127.0.0.1:{self.port}"})[0], 200)
        self.assertEqual(self.post("/api/eval-expr", body, headers={"Sec-Fetch-Site": "cross-site"})[0], 403)

    def test_content_type_and_length_are_required(self):
        body = {"expression": "x"}
        self.assertEqual(self.post("/api/eval-expr", body, headers={"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.request("POST", "/api/eval-expr", headers={"Content-Type": "application/json"})[0], 411)
        status, _ = self.request("POST", "/api/eval-expr", headers={"Content-Type": "application/json", "Content-Length": str(10**9)})
        self.assertEqual(status, 413)
        self.assertEqual(self.post("/api/eval-expr", b"{", )[0], 400)
        self.assertEqual(self.post("/api/eval-expr", b"[]")[0], 400)
        self.assertEqual(self.post("/api/eval-expr", b"[" * 100000)[0], 400)

    def test_only_the_page_files_are_served(self):
        for path in ("/", "/index.html", "/app.js", "/styles.css"):
            self.assertEqual(self.request("GET", path)[0], 200, path)
        for path in ("/server.py", "/expr_engine.py", "/tests/test_server.py", "/../README.md", "/%2e%2e/README.md", "/native/"):
            self.assertEqual(self.request("GET", path)[0], 404, path)

    def test_slow_client_is_disconnected(self):
        with mock.patch.object(studio.StudioHandler, "timeout", 0.3):
            with socket.create_connection(("127.0.0.1", self.port), timeout=10) as s:
                s.sendall(f"POST /api/eval-expr HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nContent-Type: application/json\r\nContent-Length: 50\r\n\r\n{{".encode())
                self.assertEqual(s.recv(100), b"")

    def test_client_that_trickles_bytes_is_disconnected(self):
        # Every byte restarts the socket timeout, so only the limit on the whole request ends this one.
        with mock.patch.object(studio, "REQUEST_TIMEOUT_S", 0.5):
            with socket.create_connection(("127.0.0.1", self.port), timeout=10) as s:
                s.sendall(f"POST /api/eval-expr HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nContent-Type: application/json\r\nContent-Length: 5000\r\n\r\n".encode())
                deadline = time.monotonic() + 8
                answer = b""
                while not answer and time.monotonic() < deadline:
                    with contextlib.suppress(OSError):
                        s.sendall(b" ")
                    s.settimeout(0.05)
                    with contextlib.suppress(TimeoutError, ConnectionResetError):
                        answer = s.recv(100)
                self.assertIn(b" 400 ", answer)

    def test_refusal_of_a_large_body_reaches_the_client(self):
        for _ in range(5):
            status, out = self.post("/api/eval-expr", b" " * (3 << 20))
            self.assertEqual(status, 413, out)

    def test_number_of_running_jobs_is_limited(self):
        for _ in range(studio.MAX_CONCURRENT_JOBS):
            self.server.jobs.acquire()
        self.assertEqual(self.post("/api/eval-expr", {"expression": "x"})[0], 503)
        for _ in range(studio.MAX_CONCURRENT_JOBS):
            self.server.jobs.release()
        self.assertEqual(self.post("/api/eval-expr", {"expression": "x"})[0], 200)

    def test_only_loopback_binding(self):
        for host in ("0.0.0.0", "192.168.1.5", "example.com", "::"):
            with self.assertRaises(SystemExit), mock.patch("sys.stderr"):
                studio.main(["--host", host, "--self-test"])


class EvalExpr(ServerCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(studio, "rust_eval_available", return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_oscillation_between_sample_points_is_enclosed(self):
        # The former 65-point sampling returned [-0.0001, 0.0001].
        out = self.eval(prefix_tokens=["OP:sin", "OP:*", "INT:16", "OP:*", "INT:4", "VAR:x"], interval=[0, 2 * math.pi])
        self.assertEqual(out["interval_bound"], [-1.0, 1.0])
        self.assertTrue(out["valid_ast"])
        self.assertEqual(out["engine"], "python-fallback")

    def test_unbounded_and_undefined_results_are_null(self):
        out = self.eval(expression="1/x", x=0, interval=[-1, 1])
        self.assertEqual((out["value"], out["derivative_value"], out["interval_bound"]), (None, None, [None, None]))
        self.assertFalse(out["defined_on_interval"])
        out = self.eval(expression="ln(x)", x=-1, interval=[-2, -1])
        self.assertIsNone(out["value"])
        self.assertIsNone(out["derivative_value"])  # the formula 1/x has a value at -1, but ln(x) does not exist there
        self.assertTrue(out["interval_empty"])

    def test_derivatives_that_used_to_be_zero(self):
        for text, want in (("x^3", 12.0), ("abs(x)", 1.0), ("max(x, 0)", 1.0)):
            self.assertEqual(self.eval(expression=text, x=2)["derivative_value"], want)
        self.assertIsNone(self.eval(expression="abs(x)", x=0)["derivative_value"])

    def test_bad_requests(self):
        for body in ({}, {"expression": "x", "prefix_tokens": ["VAR:x"]}, {"expression": "y"}, {"expression": 3},
                     {"expression": "x", "x": "1"}, {"expression": "x", "x": True}, {"expression": "x", "interval": [2, 1]},
                     {"expression": "x", "interval": [0]}, {"prefix_tokens": ["OP:diff_x", "VAR:x"]}):
            self.assertEqual(self.post("/api/eval-expr", body)[0], 400, body)
        self.assertEqual(self.post("/api/eval-expr", b'{"expression": "x", "x": NaN}')[0], 400)
        huge = b"1" * 400  # valid JSON integer above the range of double
        self.assertEqual(self.post("/api/eval-expr", b'{"expression": "x", "x": %s}' % huge)[0], 400)
        self.assertEqual(self.post("/api/eval-expr", b'{"expression": "x", "interval": [0, %s]}' % huge)[0], 400)


FAKE_CLI = """#!{python}
import json, sys
sys.path.insert(0, {studio!r})
import expr_engine as ee
fault, a = {fault!r}, sys.argv[1:]
if fault == "legacy":  # before the eval interface existed, any argument started the full driver
    print("Cartesian polyglot verification driver"); sys.exit(0)
assert a[0] == "eval" and a[1] == "--expr" and a[3] == "--x" and a[5] == "--interval" and len(a) == 8, a
x, lo, hi = float(a[4]), float(a[6]), float(a[7])
f = ee.parse_infix(a[2])
df = ee.differentiate(f)
box = ee.enclose(f, lo, hi)
if fault == "no-rounding" and lo == hi:
    box = ee.Enclosure(ee.evaluate(f, lo), ee.evaluate(f, lo))
j = lambda v: v if v is not None and abs(v) < 1e300 else None
print(json.dumps({{"schema": "cartesian.eval.v1", "derivative": ee.to_infix(df), "value": j(ee.evaluate(f, x)),
                  "derivative_value": 0.0 if fault == "zero-max" and a[2].startswith("max") else j(ee.evaluate(df, x)),
                  "interval_bound": [j(box.lo), j(box.hi)]}}))
"""


class RustEvalAdapter(ServerCase):
    """The adapter against a stand-in for ``cartesian-cli``; the real binary is covered by ``--self-test``."""

    def use_cli(self, fault=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        exe = Path(tmp.name) / "cartesian-cli"
        exe.write_text(FAKE_CLI.format(python=sys.executable, studio=str(STUDIO), fault=fault))
        exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
        patcher = mock.patch.object(studio, "find_binary", side_effect=lambda n: exe if n == "cartesian-cli" else None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_rust_result_is_used_and_labelled(self):
        self.use_cli()
        out = self.eval(expression="x^2+1", x=3, interval=[0, 2])
        self.assertEqual((out["engine"], out["value"], out["derivative_value"]), ("rust-abscissa", 10.0, 6.0))
        self.assertTrue(out["interval_bound"][0] <= 1 and out["interval_bound"][1] >= 5)
        self.assertTrue(out["defined_on_interval"])
        out = self.eval(expression="1/x", x=0, interval=[-1, 1])
        self.assertEqual((out["engine"], out["value"], out["interval_bound"]), ("rust-abscissa", None, [None, None]))
        self.assertFalse(out["defined_on_interval"])
        out = self.eval(expression="ln(x)", x=-1)
        self.assertEqual((out["engine"], out["value"], out["derivative_value"]), ("rust-abscissa", None, None))
        self.assertIn("nearest double", self.eval(expression="pi*x")["interval_method"])

    def test_unusable_cli_falls_back_with_label(self):
        for fault in ("legacy", "no-rounding", "zero-max"):
            with self.subTest(fault):
                self.use_cli(fault)
                self.assertEqual(self.eval(expression="x^2+1", x=3)["engine"], "python-fallback")


def curve(f, lo=-3.4, hi=3.4, n=64):
    return [[x, f(x)] for x in (lo + (hi - lo) * i / (n - 1) for i in range(n))]


class TemplateFit(ServerCase):
    def infer(self, points):
        status, out = self.post("/api/infer-sketch", {"points": points})
        self.assertEqual(status, 200, out)
        self.assertEqual(out["engine"], "python-template-fit")
        self.assertIn("no neural network", out["engine_label"])
        return out

    def test_curves_inside_the_template_family_are_fitted(self):
        for f in (lambda x: 1.8 * math.sin(x) + 0.25 * x, lambda x: 0.4 * x * x - x + 1, lambda x: 2 * math.exp(-0.5 * x * x) - 1,
                  lambda x: 1.2 * math.sin(3 * x), lambda x: 0.75):
            out = self.infer(curve(f))
            self.assertEqual(out["status"], "fit", out.get("reason"))
            self.assertTrue(out["valid_ast"])
            self.assertEqual(len(out["curve"]), 161)

    def test_other_curves_are_reported_as_no_fit(self):
        circle = [[2 * math.cos(t / 10), 2 * math.sin(t / 10)] for t in range(63)]
        for points in (circle, curve(lambda x: math.cos(2 * x)), curve(lambda x: abs(x) - math.sin(5 * x))):
            out = self.infer(points)
            self.assertEqual(out["status"], "no_fit")
            self.assertNotIn("expression_infix", out)
            self.assertIn("reason", out)

    def test_time_limit(self):
        with mock.patch.object(studio, "FIT_TIMEOUT_S", 0.0):
            out = self.infer(curve(math.sin))
        self.assertEqual((out["status"], out["timed_out"]), ("no_fit", True))

    def test_bad_requests(self):
        ok = curve(math.sin)
        for body, want in (({}, 400), ({"points": ok[:3]}, 400), ({"points": ok[:5] + [[1]]}, 400), ({"points": ok[:5] + [[1, "a"]]}, 400),
                           ({"points": ok * 64}, 413), ({"points": ok, "raster_u8_b64": "@@"}, 400),
                           ({"points": ok, "raster_u8_b64": base64.b64encode(b"x").decode()}, 400)):
            self.assertEqual(self.post("/api/infer-sketch", body)[0], want)


class VerifyRewrite(ServerCase):
    def test_certificates(self):
        need_native(self, "axioma-check")
        good = studio._EXAMPLE_CERTIFICATE
        self.assertTrue(self.post("/api/verify-rewrite", {"certificate": good})[1]["verified"])
        self.assertFalse(self.post("/api/verify-rewrite", {"certificate": good.replace("OPT (var x)", "OPT (int 7)")})[1]["verified"])
        self.assertFalse(self.post("/api/verify-rewrite", {"certificate": "AXIOMA_VERIFIED"})[1]["verified"])
        self.assertEqual(self.post("/api/verify-rewrite", {"certificate": " "})[0], 400)
        self.assertEqual(self.post("/api/verify-rewrite", b'{"certificate": "\\ud800"}')[0], 400)

    def test_verdict_needs_both_the_exit_status_and_the_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "axioma-check"
            for text, code, want in (("AXIOMA_VERIFIED", 0, True), ("AXIOMA_VERIFIED", 1, False), ("usage", 0, False)):
                exe.write_text(f"#!/bin/sh\ncat >/dev/null\necho {text}\nexit {code}\n")
                exe.chmod(0o755)
                with mock.patch.object(studio, "find_binary", return_value=exe):
                    self.assertIs(self.post("/api/verify-rewrite", {"certificate": "x"})[1]["verified"], want, (text, code))

    def test_missing_checker_is_an_error_not_a_verdict(self):
        with mock.patch.object(studio, "find_binary", return_value=None):
            status, out = self.post("/api/verify-rewrite", {"certificate": "x"})
        self.assertEqual(status, 503)
        self.assertNotIn("verified", out)

    def test_time_limit(self):
        need_native(self, "axioma-check")
        with mock.patch.object(studio.subprocess, "run", side_effect=subprocess.TimeoutExpired("x", 1)):
            self.assertEqual(self.post("/api/verify-rewrite", {"certificate": "x"})[0], 504)


class NativeInference(ServerCase):
    """Runs the C++ decoder on untrained weights: this checks the data path, not model quality."""

    @classmethod
    def setUpClass(cls):
        if studio.find_binary("implicate_infer") is None:
            if REQUIRE_NATIVE:
                raise AssertionError("implicate_infer is not built")
            raise unittest.SkipTest("implicate_infer is not built")
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        path = Path(tmp.name) / "untrained.ctsn"
        exporter = STUDIO.parent / "research-ai" / "cartesian_ai" / "export_native.py"
        subprocess.run([sys.executable, str(exporter), "--generate-test", "--out", str(path)], check=True, capture_output=True)
        cls.model = studio.load_native_model(path, max_new_tokens=24)

    def test_native_binary_answers(self):
        body = {"points": curve(math.sin), "raster_u8_b64": base64.b64encode(bytes(range(256)) * 16).decode()}
        status, out = self.post("/api/infer-sketch", body)
        self.assertEqual(status, 200, out)
        self.assertEqual(out["engine"], "cpp-implicate-rt")
        self.assertEqual(out["model"]["file"], "untrained.ctsn")
        self.assertEqual(out["model"]["sha256"], self.model.sha256)
        self.assertEqual((out["task"], out["decoded_tokens"][:2]), ("DATA_REG", ["<BOS>", "<TASK:DATA_REG>"]))
        status, sketch = self.post("/api/infer-sketch", {**body, "model_task": "SKETCH_2D"})
        self.assertEqual((status, sketch["task"], sketch["decoded_tokens"][1]), (200, "SKETCH_2D", "<TASK:SKETCH_2D>"))
        self.assertEqual(self.post("/api/infer-sketch", {**body, "model_task": "IMPLICIT_2D"})[0], 400)
        self.assertEqual((out["search"], out["beam_size"], len(out["hypotheses"])), ("structure", 3, 3))
        self.assertEqual(out["decoded_tokens"], out["hypotheses"][out["hypothesis"]]["decoded_tokens"])
        self.assertEqual(self.request("GET", "/api/health")[1]["engines"]["infer_sketch"], "cpp-implicate-rt")

    def test_both_searches_of_the_decoder(self):
        def run(*options):
            cmd = [str(self.model.exe), "--ctsn", str(self.model.ctsn), "--max-new-tokens", "12", *options]
            text = "points 3\n0 1\n1 2\n2 5\nraster 64\n" + "0 " * 4096
            return subprocess.run(cmd, input=text, capture_output=True, text=True)

        for options, search, count in (((), "structure", 3), (("--search", "structure", "--beam", "5"), "structure", 5),
                                       (("--search", "token", "--beam", "5"), "token", 1), (("--int8",), "structure", 3)):
            proc = run(*options)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual((out["schema"], out["search"]), (studio.INFER_SCHEMA, search))
            hyps = out["hypotheses"]
            self.assertEqual(len(hyps), count)
            for key in ("valid_ast", "log_prob", "token_ids", "tokens"):
                self.assertEqual(out[key], hyps[0][key])
            self.assertTrue(all(h["valid_ast"] and len(h["tokens"]) == len(h["token_ids"]) <= 14 for h in hyps))
            self.assertEqual([h["log_prob"] for h in hyps], sorted((h["log_prob"] for h in hyps), reverse=True))
            self.assertEqual(len({tuple(h["token_ids"]) for h in hyps}), count)
        self.assertEqual(run("--search", "greedy").returncode, 2)
        self.server.model = dataclasses.replace(self.model, search="token")
        status, out = self.post("/api/infer-sketch", {"points": curve(math.sin), "raster_u8_b64": base64.b64encode(bytes(4096)).decode()})
        self.assertEqual((status, out["search"], len(out["hypotheses"])), (200, "token", 1), out)

    def answer(self, *decoded, points=None):
        """The reply to a sketch, by default of sin x, if the decoder returns these (tokens, valid) pairs."""
        hyps = [{"valid_ast": valid, "log_prob": -1.0 - i, "token_ids": [], "tokens": ["<BOS>", "<TASK:SKETCH_2D>", *tokens, "<EOS>"]}
                for i, (tokens, valid) in enumerate(decoded)]
        out = {"schema": studio.INFER_SCHEMA, "search": "structure", "hypotheses": hyps, "beam_size": 3, "raster_used": True, "d_model": 8}
        done = subprocess.CompletedProcess([], 0, json.dumps(out), "")
        with mock.patch.object(studio.subprocess, "run", return_value=done):
            status, reply = self.post("/api/infer-sketch", {"points": points or curve(math.sin)})
        self.assertEqual(status, 200, reply)
        return reply

    def test_the_hypothesis_that_fits_the_sketch_is_the_answer(self):
        x, sin, y = (["VAR:x"], True), (["OP:sin", "VAR:x"], True), (["VAR:y"], True)
        out = self.answer(x, sin, y)
        self.assertEqual((out["status"], out["hypothesis"], out["expression_infix"], out["log_prob"]), ("fit", 1, "sin(x)", -2.0))
        self.assertEqual([h["r2"] is None for h in out["hypotheses"]], [False, False, True])
        self.assertIn("not a function of x", out["hypotheses"][2]["reason"])
        self.assertNotIn("reason", out)
        # Equal fits: the more probable one
        self.assertEqual(self.answer(x, sin, sin)["hypothesis"], 1)

    def test_without_a_usable_hypothesis_the_first_one_is_reported(self):
        out = self.answer((["VAR:y"], True), (["OP:sin"], False))
        self.assertEqual((out["status"], out["hypothesis"]), ("no_fit", 0))
        self.assertIn("not a function of x", out["reason"])
        # exp(512) is a finite double, its square is not.
        big = ["OP:exp", "OP:+", "OP:*", "INT:16", "INT:16", "OP:*", "INT:16", "INT:16"]
        self.assertEqual(self.answer((big, True))["r2"], None)
        self.assertEqual(self.answer((big, True), (["OP:sin", "VAR:x"], True))["hypothesis"], 1)
        # The squares of exp(352) have a finite sum, but its ratio to the variance of a nearly flat sketch is not finite.
        large = ["OP:exp", "OP:*", "OP:*", "INT:16", "INT:11", "INT:2"]
        out = self.answer((large, True), (["INT:0"], True), points=[[0, 0], [1, 1e-4], [2, 0], [3, 1e-4]])
        self.assertEqual((out["hypothesis"], out["hypotheses"][0]["r2"]), (1, None))

    def test_decoder_failure_is_reported(self):
        broken = self.model.ctsn.with_name("broken.ctsn")
        broken.write_bytes(b"not a model")
        self.server.model = studio.load_native_model(broken)
        status, out = self.post("/api/infer-sketch", {"points": curve(math.sin)})
        self.assertEqual(status, 502, out)

    def test_decoder_rejects_malformed_observations(self):
        # 1e300 is finite as a double but infinite as a float; it used to reach the model and crash it.
        for text in ("points 1\n1e300 0\n", "points 1\nnan 0\n", "points 2\n0 0\n", "points 1\n0 0\nraster 1\n0 0\n", "points 9999\n", ""):
            proc = subprocess.run([str(self.model.exe), "--ctsn", str(self.model.ctsn)], input=text, capture_output=True, text=True)
            self.assertEqual((proc.returncode, proc.stdout), (2, ""), (text, proc.stderr))

    def test_dependent_variable_goes_into_the_last_column(self):
        # Models with three numeric columns are trained on (x, 0, y).  Here every weight that reads another
        # column than the last one is zero, so the answer depends on y only if y is placed there.
        from cartesian_ai import export_native as en

        cfg = en.CartesiaNetConfig(vocab_size=292, d_model=32, n_heads=4, enc_layers=1, dec_layers=1, d_ff=64, num_numeric_dims=3)
        bands = cfg.num_fourier_bands
        tensors = en.generate_synthetic_cartesianet_tensors(cfg, include_visual=False)
        for name, shape, data in tensors:
            if name == "num_embed.proj.0.weight":
                for i in range(len(data)):
                    col = i % shape[1]
                    dim = col if col < 3 else (col - 3) % (3 * bands) // bands
                    data[i] = 50.0 * data[i] if dim == 2 else 0.0
        path = self.model.ctsn.with_name("three_columns.ctsn")
        en.write_ctsn(path, cfg, tensors)

        def log_prob(text):
            proc = subprocess.run([str(self.model.exe), "--ctsn", str(path)], input=text, capture_output=True, text=True, check=True)
            return json.loads(proc.stdout)["log_prob"]

        base = log_prob("points 2\n0 1\n1 2\n")
        self.assertEqual(log_prob("points 2\n5 1\n-3 2\n"), base)
        self.assertNotEqual(log_prob("points 2\n0 3\n1 -1\n"), base)

    def test_missing_model_file(self):
        with self.assertRaises(SystemExit):
            studio.load_native_model(Path("/nonexistent.ctsn"))


class Binaries(unittest.TestCase):
    def test_cargo_workspace_target_directory_is_searched(self):
        # Cargo builds to <repo>/target, not to engines/target.
        with mock.patch.dict(os.environ, {"CARGO_TARGET_DIR": "/some/target"}):
            paths = studio._candidates("cartesian-cli")
        self.assertIn(studio._REPO_ROOT / "target" / "release" / "cartesian-cli", paths)
        self.assertIn(Path("/some/target/release/cartesian-cli"), paths)

    def test_self_test_fails_without_binaries(self):
        with mock.patch.object(studio, "find_binary", return_value=None), self.assertRaises(studio.SelfTestFailure):
            studio.run_self_test()


if __name__ == "__main__":
    unittest.main()
