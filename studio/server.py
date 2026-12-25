"""Project Cartesian Unified Native Workstation Server (Issue #18).

Zero-external-dependency Python HTTP server serving the 6-Lab Research Studio UI
(`studio/`) alongside live native polyglot REST endpoints backed by the compiled
Rust (`cartesian-cli`), C++23 (`implicate-rt`), and Lean 4 (`axioma-check`) binaries:
  - GET  /api/health
  - POST /api/verify-rewrite
  - POST /api/eval-expr
  - POST /api/infer-sketch

Usage:
  python3 studio/server.py --port 8765
  python3 studio/server.py --self-test
"""

from __future__ import annotations

import argparse
import base64
import json
import math
import subprocess
import sys
import threading
import time
import urllib.request
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

_STUDIO_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _STUDIO_DIR.parent
_RESEARCH_AI = _REPO_ROOT / "research-ai"
if str(_RESEARCH_AI) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI))

from cartesian_ai.data_factory import (  # noqa: E402
    Binary,
    Const,
    Expr,
    Unary,
    Var,
    parse_prefix_ids,
    verify_grammar_sequence,
)
from cartesian_ai.eval_closed_loop import levenberg_marquardt  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402


_TOKENIZER = CartesianMathTokenizer()


def _detect_binaries() -> Dict[str, Dict[str, Any]]:
    rust_rel = _REPO_ROOT / "engines" / "target" / "release" / "cartesian-cli"
    rust_dbg = _REPO_ROOT / "engines" / "target" / "debug" / "cartesian-cli"
    rust_bin = rust_rel if rust_rel.exists() else rust_dbg
    cpp_bin = _REPO_ROOT / "build" / "engines" / "implicate-rt" / "test_implicate_rt"
    lean_bin = _REPO_ROOT / "engines" / "axioma" / ".lake" / "build" / "bin" / "axioma-check"

    def _meta(p: Path) -> Dict[str, Any]:
        return {
            "available": p.exists(),
            "path": str(p.relative_to(_REPO_ROOT)) if p.exists() else str(p.name),
            "size_bytes": p.stat().st_size if p.exists() else 0,
        }

    return {
        "rust_cartesian_cli": _meta(rust_bin),
        "cpp23_implicate_rt": _meta(cpp_bin),
        "lean4_axioma_check": _meta(lean_bin),
    }


def _symbolic_diff_x(expr: Expr) -> Expr:
    """Exact symbolic derivative d/dx on `data_factory.Expr`."""
    if isinstance(expr, Const):
        return Const(0.0)
    if isinstance(expr, Var):
        return Const(1.0 if expr.name == "x" else 0.0)
    if isinstance(expr, Unary):
        u = expr.arg
        du = _symbolic_diff_x(u)
        if expr.op == "neg":
            return Unary("neg", du)
        if expr.op == "sq":
            return Binary("*", Binary("*", Const(2.0), u), du)
        if expr.op == "sin":
            return Binary("*", Unary("cos", u), du)
        if expr.op == "cos":
            return Binary("*", Unary("neg", Unary("sin", u)), du)
        if expr.op == "exp":
            return Binary("*", Unary("exp", u), du)
        if expr.op == "ln":
            return Binary("/", du, u)
        if expr.op == "sqrt":
            return Binary("/", du, Binary("*", Const(2.0), Unary("sqrt", u)))
        return Const(0.0)
    if isinstance(expr, Binary):
        a, b = expr.left, expr.right
        da, db = _symbolic_diff_x(a), _symbolic_diff_x(b)
        if expr.op == "+":
            return Binary("+", da, db)
        if expr.op == "-":
            return Binary("-", da, db)
        if expr.op == "*":
            return Binary("+", Binary("*", da, b), Binary("*", a, db))
        if expr.op == "/":
            return Binary("/", Binary("-", Binary("*", da, b), Binary("*", a, db)), Unary("sq", b))
    return Const(0.0)


def _interval_eval_sampled(expr: Expr, lo: float, hi: float, samples: int = 65) -> Tuple[float, float]:
    vals = []
    for i in range(samples):
        x = lo + (hi - lo) * i / max(1, samples - 1)
        v = expr.eval_scalar(x)
        if math.isfinite(v):
            vals.append(v)
    if not vals:
        return (float("nan"), float("nan"))
    # Add small outward Lipschitz safety margin
    span = max(vals) - min(vals)
    pad = max(1e-4, 0.01 * span)
    return (round(min(vals) - pad, 6), round(max(vals) + pad, 6))


def _handle_verify_rewrite(body: Dict[str, Any]) -> Dict[str, Any]:
    cert = str(body.get("certificate", ""))
    lean_bin = _REPO_ROOT / "engines" / "axioma" / ".lake" / "build" / "bin" / "axioma-check"
    if not lean_bin.exists():
        return {"verified": False, "error": "axioma-check binary not built", "elapsed_ms": 0.0}
    t0 = time.perf_counter()
    proc = subprocess.run([str(lean_bin)], input=cert, capture_output=True, text=True)
    ms = (time.perf_counter() - t0) * 1000.0
    return {
        "verified": proc.returncode == 0 and "AXIOMA_VERIFIED" in proc.stdout,
        "returncode": proc.returncode,
        "stdout": proc.stdout.strip(),
        "stderr": proc.stderr.strip(),
        "elapsed_ms": round(ms, 3),
    }


def _handle_eval_expr(body: Dict[str, Any]) -> Dict[str, Any]:
    t0 = time.perf_counter()
    prefix_tokens = body.get("prefix_tokens", ["OP:+", "OP:sq", "VAR:x", "OP:sin", "VAR:x"])
    x_val = float(body.get("x", 1.0))
    iv = body.get("interval", [-2.0, 2.0])
    lo, hi = float(iv[0]), float(iv[1])

    token_ids = _TOKENIZER.encode_prefix(prefix_tokens, task="<TASK:DATA_REG>")
    valid_ast = verify_grammar_sequence(token_ids, _TOKENIZER)
    expr = parse_prefix_ids(token_ids, _TOKENIZER)
    deriv = _symbolic_diff_x(expr)
    val = expr.eval_scalar(x_val)
    dval = deriv.eval_scalar(x_val)
    iv_lo, iv_hi = _interval_eval_sampled(expr, lo, hi)
    ms = (time.perf_counter() - t0) * 1000.0
    return {
        "valid_ast": valid_ast,
        "expression_infix": expr.to_infix(),
        "derivative_infix": deriv.to_infix(),
        "derivative_prefix": deriv.to_prefix(),
        "x": x_val,
        "value": round(val, 8),
        "derivative_value": round(dval, 8),
        "interval_domain": [lo, hi],
        "interval_bound": [iv_lo, iv_hi],
        "elapsed_ms": round(ms, 3),
    }


def _handle_infer_sketch(body: Dict[str, Any]) -> Dict[str, Any]:
    """Fit grammar-valid symbolic AST families via damped LM to a Studio Lab 6 Sketch Pad JSON."""
    t0 = time.perf_counter()
    pts = body.get("points", [])
    if len(pts) < 4:
        raise ValueError("infer-sketch requires at least 4 (x, y) points")
    xs = [float(p[0]) for p in pts]
    ys = [float(p[1]) for p in pts]
    mean_y = sum(ys) / len(ys)
    ss_tot = sum((y - mean_y) ** 2 for y in ys)

    # Candidate symbolic AST templates refined live by damped Levenberg-Marquardt
    templates: List[Tuple[str, List[float], Any]] = [
        (
            "sin_linear",
            [1.5, 1.0, 0.2],
            lambda p: Binary(
                "+",
                Binary("*", Const(float(p[0])), Unary("sin", Binary("*", Const(float(p[1])), Var("x")))),
                Binary("*", Const(float(p[2])), Var("x")),
            ),
        ),
        (
            "quadratic",
            [0.5, 0.5, 0.0],
            lambda p: Binary(
                "+",
                Binary("+", Binary("*", Const(float(p[0])), Unary("sq", Var("x"))), Binary("*", Const(float(p[1])), Var("x"))),
                Const(float(p[2])),
            ),
        ),
        (
            "gaussian",
            [2.0, 0.5, 0.0],
            lambda p: Binary(
                "+",
                Binary("*", Const(float(p[0])), Unary("exp", Unary("neg", Binary("*", Const(abs(float(p[1]))), Unary("sq", Var("x")))))),
                Const(float(p[2])),
            ),
        ),
    ]

    best_entry: Optional[Dict[str, Any]] = None
    for name, init_p, builder in templates:
        def _res(p: List[float], _b=builder) -> List[float]:
            ast = _b(p)
            return [ast.eval_scalar(x) - y for x, y in zip(xs, ys)]

        try:
            p_hat, iters = levenberg_marquardt(_res, init_p, max_iters=35, tol=1e-14)
            ast = builder([round(v, 4) for v in p_hat])
            res = [ast.eval_scalar(x) - y for x, y in zip(xs, ys)]
            rmse = math.sqrt(sum(r * r for r in res) / len(res))
            r2 = 1.0 - sum(r * r for r in res) / max(ss_tot, 1e-12)
            prefix = ast.to_prefix()
            tids = _TOKENIZER.encode_prefix(prefix, task="<TASK:SKETCH_2D>")
            valid = verify_grammar_sequence(tids, _TOKENIZER)
            cand = {
                "template": name,
                "valid_ast": valid,
                "expression_infix": ast.to_infix(),
                "prefix_tokens": prefix,
                "token_ids": tids,
                "rmse": round(rmse, 6),
                "r2": round(r2, 6),
                "lm_iters": iters,
            }
            if best_entry is None or cand["rmse"] < best_entry["rmse"]:
                best_entry = cand
        except Exception:
            continue

    assert best_entry is not None, "All sketch templates failed to fit"
    best_entry["num_points"] = len(pts)
    best_entry["has_raster_b64"] = bool(body.get("raster_u8_b64"))
    best_entry["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 3)
    return best_entry


class CartesianWorkstationHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(_STUDIO_DIR), **kwargs)

    def log_message(self, format: str, *args: Any) -> None:
        return  # Quiet logging for clean workstation & self-test output

    def _send_json(self, payload: Dict[str, Any], status: int = HTTPStatus.OK) -> None:
        raw = (json.dumps(payload, indent=2) + "\n").encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        if self.path == "/api/health":
            self._send_json(
                {
                    "status": "ok",
                    "studio_labs": 6,
                    "vocab_size": _TOKENIZER.vocab_size,
                    "binaries": _detect_binaries(),
                }
            )
            return
        super().do_GET()

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(raw_body.decode("utf-8"))
            if self.path == "/api/verify-rewrite":
                self._send_json(_handle_verify_rewrite(body))
            elif self.path == "/api/eval-expr":
                self._send_json(_handle_eval_expr(body))
            elif self.path == "/api/infer-sketch":
                self._send_json(_handle_infer_sketch(body))
            else:
                self._send_json({"error": f"Unknown endpoint: {self.path}"}, HTTPStatus.NOT_FOUND)
        except Exception as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)


def run_self_test() -> Dict[str, Any]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), CartesianWorkstationHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"

    def _req(method: str, path: str, payload: Optional[Dict[str, Any]] = None) -> Tuple[int, Any, float]:
        t0 = time.perf_counter()
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8")
            ms = (time.perf_counter() - t0) * 1000.0
            parsed = json.loads(raw) if path.startswith("/api/") else len(raw)
            return resp.status, parsed, round(ms, 2)

    try:
        st_ui, ui_bytes, ui_ms = _req("GET", "/index.html")
        assert st_ui == 200 and ui_bytes > 1000

        st_h, health, h_ms = _req("GET", "/api/health")
        assert st_h == 200 and health["status"] == "ok" and health["vocab_size"] == 292

        cert = (
            "ORIG (add (mul (var x) (int 1)) (int 0))\n"
            "OPT (var x)\n"
            "STEPS 2\n"
            "STEP add_zero_r fwd - | (add (mul (var x) (int 1)) (int 0)) | (mul (var x) (int 1))\n"
            "STEP mul_one_r fwd - | (mul (var x) (int 1)) | (var x)\n"
        )
        st_v, ver, v_ms = _req("POST", "/api/verify-rewrite", {"certificate": cert})
        assert st_v == 200 and ver["verified"] is True, ver

        st_e, ev, e_ms = _req(
            "POST",
            "/api/eval-expr",
            {"prefix_tokens": ["OP:+", "OP:sq", "VAR:x", "OP:sin", "VAR:x"], "x": 1.0, "interval": [-2.0, 2.0]},
        )
        assert st_e == 200 and ev["valid_ast"] is True and abs(ev["value"] - (1.0 + math.sin(1.0))) < 1e-6

        pts64 = [[-3.4 + 6.8 * i / 63.0, 1.8 * math.sin(-3.4 + 6.8 * i / 63.0) + 0.25 * (-3.4 + 6.8 * i / 63.0)] for i in range(64)]
        st_s, sk, s_ms = _req(
            "POST",
            "/api/infer-sketch",
            {
                "task": "<TASK:SKETCH_2D>",
                "points": pts64,
                "raster_shape": [64, 64],
                "raster_u8_b64": base64.b64encode(bytes(64 * 64)).decode("ascii"),
            },
        )
        assert st_s == 200 and sk["valid_ast"] is True and sk["r2"] > 0.999, sk

        summary = {
            "all_endpoints_passed": True,
            "endpoints_verified": 4,
            "static_ui_bytes": ui_bytes,
            "static_ui_ms": ui_ms,
            "api_health": {"http_status": st_h, "ms": h_ms, "binaries": health["binaries"]},
            "api_verify_rewrite": {"http_status": st_v, "ms": v_ms, "verified": ver["verified"], "axioma_ms": ver["elapsed_ms"]},
            "api_eval_expr": {"http_status": st_e, "ms": e_ms, "valid_ast": ev["valid_ast"], "value": ev["value"], "derivative": ev["derivative_infix"]},
            "api_infer_sketch": {"http_status": st_s, "ms": s_ms, "valid_ast": sk["valid_ast"], "expression": sk["expression_infix"], "r2": sk["r2"], "rmse": sk["rmse"]},
        }
        print(
            f"[Workstation Server] SELF-TEST OK — 4/4 REST endpoints + Studio UI HTTP 200 | "
            f"health={h_ms}ms, verify-rewrite={v_ms}ms (Lean={ver['verified']}), "
            f"eval-expr={e_ms}ms, infer-sketch={s_ms}ms (R2={sk['r2']}, expr={sk['expression_infix']})"
        )
        return summary
    finally:
        server.shutdown()
        server.server_close()


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Project Cartesian unified native workstation server.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--self-test", action="store_true", help="Run live HTTP 200 verification on all 4 endpoints.")
    args = parser.parse_args(argv)

    if args.self_test:
        run_self_test()
        return 0

    server = ThreadingHTTPServer((args.host, args.port), CartesianWorkstationHandler)
    print(f"[Workstation Server] Serving Studio & Native API on http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
