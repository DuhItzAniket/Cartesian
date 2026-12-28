"""Local HTTP server for the Cartesian Studio (Issues #7 and #18).

Serves the Studio page and four JSON endpoints.  What computes each answer:

  GET  /api/health          file checks and a one-time probe of ``cartesian-cli eval``
  POST /api/verify-rewrite  the compiled Lean 4 checker ``axioma-check``
  POST /api/eval-expr       ``cartesian-cli eval`` (Rust, Abscissa) when the binary offers it and
                            passes three soundness probes, otherwise the outward-rounded Python engine in ``expr_engine.py``
  POST /api/infer-sketch    with ``--ctsn <model>``: the native C++ decoder ``implicate_infer``; of its
                            hypotheses the one with the largest R^2 on the sketch;
                            without it: a least-squares fit of three fixed curve templates in
                            Python, with no neural network

Every response names its engine in the ``engine`` field.  Only the Python 3 standard library is
needed.  The server binds to a loopback address, accepts requests only for a loopback ``Host``,
refuses cross-origin requests, and limits body size, socket time and computing time.

Usage:
  python3 studio/server.py --port 8765 [--ctsn model.ctsn]
  python3 studio/server.py --self-test [--self-test-json out.json] [--require-rust-eval]
"""

from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import ipaddress
import json
import math
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from fractions import Fraction
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

_STUDIO_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _STUDIO_DIR.parent
_RESEARCH_AI = _REPO_ROOT / "research-ai"
for _p in (str(_RESEARCH_AI), str(_STUDIO_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import expr_engine  # noqa: E402
from cartesian_ai.data_factory import verify_grammar_sequence  # noqa: E402
from cartesian_ai.eval_closed_loop import levenberg_marquardt  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

_TOKENIZER = CartesianMathTokenizer()

MAX_BODY_BYTES = 1 << 20
MAX_SKETCH_POINTS = 2048
MAX_CERTIFICATE_CHARS = 512 * 1024
SOCKET_TIMEOUT_S = 15.0
REQUEST_TIMEOUT_S = 15.0
LEAN_TIMEOUT_S = 10.0
RUST_TIMEOUT_S = 10.0
FIT_TIMEOUT_S = 10.0
INFER_TIMEOUT_S = 120.0
MAX_CONCURRENT_JOBS = 4
FIT_MIN_R2 = 0.98

EVAL_SCHEMA = "cartesian.eval.v1"
INFER_SCHEMA = "cartesian.implicate_infer.v1"

#: The only files served as static content.
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
}


class ApiError(Exception):
    """A request that cannot be answered, with the HTTP status that says why."""

    def __init__(self, status: HTTPStatus, message: str) -> None:
        super().__init__(message)
        self.status = status


class _DeadlineExceeded(Exception):
    pass


# ---------------------------------------------------------------------------
# Native binaries
# ---------------------------------------------------------------------------


def _candidates(name: str) -> List[Path]:
    """Where a binary may be: the release bundle first, then the build trees of a checkout."""
    paths = [_REPO_ROOT / "bin" / name]
    if name == "cartesian-cli":
        targets = [Path(os.environ["CARGO_TARGET_DIR"])] if os.environ.get("CARGO_TARGET_DIR") else []
        targets.append(_REPO_ROOT / "target")
        paths += [t / profile / name for t in targets for profile in ("release", "debug")]
    elif name == "implicate_infer":
        builds = [Path(os.environ["CARTESIAN_BUILD_DIR"])] if os.environ.get("CARTESIAN_BUILD_DIR") else []
        builds.append(_REPO_ROOT / "build")
        paths += [b / "studio" / "native" / name for b in builds]
    elif name == "axioma-check":
        paths.append(_REPO_ROOT / "engines" / "axioma" / ".lake" / "build" / "bin" / name)
    return paths


def find_binary(name: str) -> Optional[Path]:
    for path in _candidates(name):
        if path.is_file() and os.access(path, os.X_OK):
            return path
    return None


def _describe_binary(name: str) -> Dict[str, Any]:
    path = find_binary(name)
    if path is None:
        return {"available": False, "path": name, "size_bytes": 0}
    path = path.resolve()
    try:
        shown = str(path.relative_to(_REPO_ROOT))
    except ValueError:
        shown = path.name  # a build tree outside the checkout; its absolute path is not published
    return {"available": True, "path": shown, "size_bytes": path.stat().st_size}


def detect_binaries() -> Dict[str, Dict[str, Any]]:
    return {
        "rust_cartesian_cli": _describe_binary("cartesian-cli"),
        "cpp23_implicate_infer": _describe_binary("implicate_infer"),
        "lean4_axioma_check": _describe_binary("axioma-check"),
    }


# ---------------------------------------------------------------------------
# Expression evaluation
# ---------------------------------------------------------------------------

_rust_probe_lock = threading.Lock()
_rust_probe: Dict[Tuple[str, int, int], bool] = {}


def _run_rust_eval(exe: Path, node: expr_engine.Node, x: float, lo: float, hi: float) -> Optional[Dict[str, Any]]:
    """Run ``cartesian-cli eval``; ``None`` if the binary does not implement the interface."""
    cmd = [
        str(exe), "eval",
        "--expr", expr_engine.to_infix(node, engine=True),
        "--x", repr(x), "--interval", repr(lo), repr(hi),
    ]
    proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=RUST_TIMEOUT_S)
    try:
        out = json.loads(proc.stdout)
    except ValueError:
        return None
    if proc.returncode != 0 or not isinstance(out, dict) or out.get("schema") != EVAL_SCHEMA:
        return None
    return out


def _json_number(value: Any) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except OverflowError:  # an integer above the range of double
        return None
    return number if math.isfinite(number) else None


#: ``(expression, x, lo, hi, value, derivative, numbers the enclosure must contain)``.  The second probe
#: detects a derivative that treats ``max`` as constant.  In the third, 0.1 * 3 rounds up in double
#: precision, so an engine without outward rounding returns a box that excludes the true product.
_RUST_PROBES: List[Tuple[str, float, float, float, float, float, List[Fraction]]] = [
    ("x^2 + 1", 2.0, -1.0, 1.0, 5.0, 4.0, [Fraction(1), Fraction(2)]),
    ("max(x, 0)", 2.0, -1.0, 2.0, 2.0, 1.0, [Fraction(0), Fraction(2)]),
    ("0.1 * x", 3.0, 3.0, 3.0, 0.1 * 3.0, 0.1, [Fraction(0.1) * 3]),
]


def _rust_probes_pass(exe: Path) -> bool:
    for text, x, lo, hi, value, derivative, members in _RUST_PROBES:
        out = _run_rust_eval(exe, expr_engine.parse_infix(text), x, lo, hi)
        if out is None or out.get("value") != value or out.get("derivative_value") != derivative:
            return False
        bound = out.get("interval_bound")
        if not isinstance(bound, list) or len(bound) != 2 or any(_json_number(b) is None for b in bound):
            return False
        if not all(Fraction(bound[0]) <= m <= Fraction(bound[1]) for m in members):
            return False
    return True


def rust_eval_available() -> bool:
    """Whether the installed ``cartesian-cli`` offers ``eval`` and passes the probes (run once per build)."""
    exe = find_binary("cartesian-cli")
    if exe is None:
        return False
    stat = exe.stat()
    key = (str(exe), stat.st_mtime_ns, stat.st_size)
    with _rust_probe_lock:
        if key not in _rust_probe:
            try:
                _rust_probe[key] = _rust_probes_pass(exe)
            except (OSError, subprocess.TimeoutExpired):
                _rust_probe[key] = False
        return _rust_probe[key]


def _tokenize(prefix: Sequence[str], task: str) -> Tuple[Optional[List[int]], bool]:
    """Implicate token ids and whether they satisfy the grammar; ``(None, False)`` if not representable."""
    try:
        ids = _TOKENIZER.encode_prefix(prefix, task=task)
        return ids, verify_grammar_sequence(ids, _TOKENIZER)
    except (ValueError, KeyError, OverflowError):
        return None, False


def _number_field(body: Dict[str, Any], key: str, default: float) -> float:
    value = _json_number(body.get(key, default))
    if value is None:
        raise ApiError(HTTPStatus.BAD_REQUEST, f"{key} must be a finite number")
    return value


def handle_eval_expr(body: Dict[str, Any]) -> Dict[str, Any]:
    if ("expression" in body) == ("prefix_tokens" in body):
        raise ApiError(HTTPStatus.BAD_REQUEST, "give either expression (infix text) or prefix_tokens")
    x = _number_field(body, "x", 1.0)
    interval = body.get("interval", [-2.0, 2.0])
    if not isinstance(interval, list) or len(interval) != 2:
        raise ApiError(HTTPStatus.BAD_REQUEST, "interval must be [lo, hi]")
    lo, hi = _json_number(interval[0]), _json_number(interval[1])
    if lo is None or hi is None or lo > hi:
        raise ApiError(HTTPStatus.BAD_REQUEST, "interval must be two finite numbers [lo, hi] with lo <= hi")

    t0 = time.perf_counter()
    if "expression" in body:
        node = expr_engine.parse_infix(body["expression"])
    else:
        node = expr_engine.parse_prefix(body["prefix_tokens"])
    prefix = expr_engine.to_prefix(node)
    derivative = expr_engine.differentiate(node)
    result: Dict[str, Any] = {
        "valid_ast": _tokenize(prefix, "<TASK:DATA_REG>")[1],
        "expression_infix": expr_engine.to_infix(node),
        "prefix_tokens": prefix,
        "x": x,
        "interval_domain": [lo, hi],
    }

    # The domain analysis is done here in both cases; the Rust interface need not report it.
    box = expr_engine.enclose(node, lo, hi)
    result["defined_on_interval"] = box is not None and box.total
    if box is None:
        result["interval_empty"] = True

    rust: Optional[Dict[str, Any]] = None
    if rust_eval_available():
        exe = find_binary("cartesian-cli")
        assert exe is not None
        try:
            rust = _run_rust_eval(exe, node, x, lo, hi)
        except subprocess.TimeoutExpired:
            raise ApiError(HTTPStatus.GATEWAY_TIMEOUT, "cartesian-cli eval did not finish in time") from None
        if rust is None:
            raise ApiError(HTTPStatus.BAD_GATEWAY, "cartesian-cli eval did not return a valid result")
    if rust is not None:
        bound = rust.get("interval_bound")
        if not isinstance(bound, list) or len(bound) != 2:
            raise ApiError(HTTPStatus.BAD_GATEWAY, "cartesian-cli eval returned no interval_bound")
        value = _json_number(rust.get("value"))
        method = str(rust.get("interval_method", "Abscissa interval arithmetic"))
        if "VAR:pi" in prefix:
            method += "; the Abscissa parser reads pi as the nearest double"
        result.update(
            {
                "engine": "rust-abscissa",
                "engine_label": "Rust (Abscissa), cartesian-cli eval",
                "derivative_infix": str(rust.get("derivative", "")),
                "value": value,
                "derivative_value": None if value is None else _json_number(rust.get("derivative_value")),
                "interval_bound": [_json_number(bound[0]), _json_number(bound[1])],
                "interval_method": method,
            }
        )
    else:
        value = expr_engine.evaluate(node, x)
        result.update(
            {
                "engine": "python-fallback",
                "engine_label": "Python fallback (no usable cartesian-cli eval)",
                "derivative_infix": expr_engine.to_infix(derivative),
                "value": value,
                "derivative_value": None if value is None else expr_engine.evaluate(derivative, x),
                "interval_bound": [None, None] if box is None else [_json_number(box.lo), _json_number(box.hi)],
                "interval_method": "outward-rounded interval arithmetic in Python; "
                f"assumes libm errors of at most {expr_engine.LIBM_ULPS} ulp",
            }
        )
    result["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 3)
    return result


# ---------------------------------------------------------------------------
# Certificate checking
# ---------------------------------------------------------------------------


def handle_verify_rewrite(body: Dict[str, Any]) -> Dict[str, Any]:
    cert = body.get("certificate")
    if not isinstance(cert, str) or not cert.strip():
        raise ApiError(HTTPStatus.BAD_REQUEST, "certificate must be a non-empty string")
    if len(cert) > MAX_CERTIFICATE_CHARS:
        raise ApiError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"certificate exceeds {MAX_CERTIFICATE_CHARS} characters")
    try:
        raw = cert.encode("utf-8")
    except UnicodeEncodeError:  # JSON can spell a lone surrogate, which no text file can contain
        raise ApiError(HTTPStatus.BAD_REQUEST, "certificate is not valid Unicode text") from None
    exe = find_binary("axioma-check")
    if exe is None:
        raise ApiError(HTTPStatus.SERVICE_UNAVAILABLE, "axioma-check is not built; run `lake build` in engines/axioma")
    t0 = time.perf_counter()
    try:
        proc = subprocess.run([str(exe)], input=raw, capture_output=True, timeout=LEAN_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        raise ApiError(HTTPStatus.GATEWAY_TIMEOUT, "axioma-check did not finish in time") from None
    stdout, stderr = (stream.decode("utf-8", "replace") for stream in (proc.stdout, proc.stderr))
    return {
        "engine": "lean-axioma-check",
        "engine_label": "Lean 4 (Axioma), axioma-check",
        "verified": proc.returncode == 0 and stdout.startswith("AXIOMA_VERIFIED"),
        "returncode": proc.returncode,
        "stdout": stdout.strip()[:4000],
        "stderr": stderr.strip()[:4000],
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 3),
    }


# ---------------------------------------------------------------------------
# Sketch to expression
# ---------------------------------------------------------------------------


MODEL_TASKS = ("DATA_REG", "SKETCH_2D")


@dataclass(frozen=True)
class NativeModel:
    ctsn: Path
    exe: Path
    size_bytes: int
    sha256: str
    task: str = "DATA_REG"  # the only token under which every model was trained on functions
    search: str = "structure"
    beam: int = 3
    max_new_tokens: int = 32
    threads: int = 1
    int8: bool = False


def load_native_model(ctsn: Path, **options: Any) -> NativeModel:
    """Check that a model file and the native decoder exist, and record the file's hash."""
    ctsn = ctsn.expanduser().resolve()
    if not ctsn.is_file():
        raise SystemExit(f"--ctsn: no such file: {ctsn}")
    exe = find_binary("implicate_infer")
    if exe is None:
        raise SystemExit("--ctsn needs the native decoder: build the CMake target implicate_infer")
    digest = hashlib.sha256()
    with ctsn.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return NativeModel(ctsn=ctsn, exe=exe, size_bytes=ctsn.stat().st_size, sha256=digest.hexdigest(), **options)


def _read_points(body: Dict[str, Any]) -> Tuple[List[float], List[float]]:
    pts = body.get("points")
    if not isinstance(pts, list) or len(pts) < 4:
        raise ApiError(HTTPStatus.BAD_REQUEST, "points must be a list of at least 4 [x, y] pairs")
    if len(pts) > MAX_SKETCH_POINTS:
        raise ApiError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"more than {MAX_SKETCH_POINTS} points")
    xs: List[float] = []
    ys: List[float] = []
    for p in pts:
        x, y = (_json_number(p[0]), _json_number(p[1])) if isinstance(p, list) and len(p) == 2 else (None, None)
        if x is None or y is None or abs(x) > 1e6 or abs(y) > 1e6:
            raise ApiError(HTTPStatus.BAD_REQUEST, "every point must be [x, y] with finite coordinates below 1e6")
        xs.append(x)
        ys.append(y)
    return xs, ys


def _fit_quality(node: expr_engine.Node, xs: Sequence[float], ys: Sequence[float]) -> Tuple[Optional[float], Optional[float]]:
    """``(rmse, r2)`` against the sketch; both ``None`` if the expression is undefined at a point."""
    vals = [expr_engine.evaluate(node, x) for x in xs]
    if any(v is None for v in vals):
        return None, None
    try:
        sse = sum((v - y) ** 2 for v, y in zip(vals, ys))  # type: ignore[operator]
    except OverflowError:
        return None, None
    if not math.isfinite(sse):  # finite values whose squares have no finite sum
        return None, None
    mean = sum(ys) / len(ys)
    sst = sum((y - mean) ** 2 for y in ys)
    rmse = math.sqrt(sse / len(ys))
    if sst <= 1e-9 * len(ys) * max(1.0, mean * mean):  # constant sketch: R^2 is meaningless
        return rmse, 1.0 if rmse <= 1e-3 * max(1.0, abs(mean)) else 0.0
    r2 = 1.0 - sse / sst
    return (rmse, r2) if math.isfinite(r2) else (None, None)


def _num(v: float) -> expr_engine.Node:
    return ("num", v)


_X: expr_engine.Node = ("var", "x")

#: name, starting points, builder.  These three shapes are all the fallback can recognise.
_TEMPLATES: List[Tuple[str, List[List[float]], Callable[[Sequence[float]], expr_engine.Node]]] = [
    (
        "a*sin(b*x) + c*x",
        [[1.5, w, 0.2] for w in (1.0, 0.5, 2.0, 3.0)],
        lambda p: ("+", ("*", _num(p[0]), ("sin", ("*", _num(p[1]), _X))), ("*", _num(p[2]), _X)),
    ),
    (
        "a*x^2 + b*x + c",
        [[0.5, 0.5, 0.0]],
        lambda p: ("+", ("+", ("*", _num(p[0]), ("sq", _X)), ("*", _num(p[1]), _X)), _num(p[2])),
    ),
    (
        "a*exp(-b*x^2) + c",
        [[2.0, 0.5, 0.0]],
        lambda p: ("+", ("*", _num(p[0]), ("exp", ("neg", ("*", _num(abs(p[1])), ("sq", _X))))), _num(p[2])),
    ),
]


def _template_fit(xs: Sequence[float], ys: Sequence[float]) -> Dict[str, Any]:
    deadline = time.monotonic() + FIT_TIMEOUT_S
    step = max(1, math.ceil(len(xs) / 256))
    fx, fy = xs[::step], ys[::step]
    best: Optional[Dict[str, Any]] = None
    timed_out = False
    for name, starts, build in _TEMPLATES:
        for start in starts:

            def residual(p: Sequence[float], _build: Any = build) -> List[float]:
                if time.monotonic() > deadline:
                    raise _DeadlineExceeded
                node = _build(p)
                out = []
                for x, y in zip(fx, fy):
                    v = expr_engine.evaluate(node, x)
                    if v is None:
                        raise ValueError("template undefined at these parameters")
                    out.append(v - y)
                return out

            try:
                params, iters = levenberg_marquardt(residual, start, max_iters=35, tol=1e-14)
            except (ValueError, OverflowError, ZeroDivisionError):
                continue
            except _DeadlineExceeded:
                timed_out = True
                break
            node = build([round(v, 4) for v in params])
            rmse, r2 = _fit_quality(node, xs, ys)
            if rmse is not None and (best is None or rmse < best["rmse"]):
                best = {"template": name, "node": node, "rmse": rmse, "r2": r2, "lm_iters": iters}
    result: Dict[str, Any] = {
        "engine": "python-template-fit",
        "engine_label": "Template least-squares fit in Python (no neural network)",
        "templates": [t[0] for t in _TEMPLATES],
        "raster_used": False,
        "timed_out": timed_out,
    }
    if best is not None:
        node = best.pop("node")
        result.update(best)
        result["_node"] = node
    return result


def _decode_raster(body: Dict[str, Any]) -> Optional[bytes]:
    text = body.get("raster_u8_b64")
    if text is None:
        return None
    if body.get("raster_shape", [64, 64]) != [64, 64] or not isinstance(text, str):
        raise ApiError(HTTPStatus.BAD_REQUEST, "raster_u8_b64 must be a base64 string of 64x64 bytes")
    try:
        raw = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        raise ApiError(HTTPStatus.BAD_REQUEST, "raster_u8_b64 is not valid base64") from None
    if len(raw) != 64 * 64:
        raise ApiError(HTTPStatus.BAD_REQUEST, "raster_u8_b64 must decode to 4096 bytes")
    return raw


def _native_infer(model: NativeModel, xs: Sequence[float], ys: Sequence[float], raster: Optional[bytes], task: str) -> Dict[str, Any]:
    lines = [f"points {len(xs)}"] + [f"{x!r} {y!r}" for x, y in zip(xs, ys)]
    if raster is not None:
        lines += ["raster 64", " ".join(map(str, raster))]
    cmd = [
        str(model.exe), "--ctsn", str(model.ctsn), "--task", task, "--search", model.search, "--beam", str(model.beam),
        "--max-new-tokens", str(model.max_new_tokens), "--threads", str(model.threads),
    ] + (["--int8"] if model.int8 else [])
    try:
        proc = subprocess.run(cmd, input="\n".join(lines) + "\n", capture_output=True, text=True, timeout=INFER_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        raise ApiError(HTTPStatus.GATEWAY_TIMEOUT, "implicate_infer did not finish in time") from None
    if proc.returncode != 0:
        detail = (proc.stderr.strip().splitlines() or ["no message"])[-1]
        # Status 2 means that the observations do not suit the model, for example a missing raster.
        status = HTTPStatus.BAD_REQUEST if proc.returncode == 2 else HTTPStatus.BAD_GATEWAY
        raise ApiError(status, f"implicate_infer failed ({proc.returncode}): {detail[:400]}")
    out = json.loads(proc.stdout)
    if out.get("schema") != INFER_SCHEMA:
        raise ApiError(HTTPStatus.BAD_GATEWAY, "implicate_infer returned an unknown format")
    hypotheses = [_judge_hypothesis(h, xs, ys) for h in out["hypotheses"]]
    nodes = [h.pop("_node", None) for h in hypotheses]
    # Constants are not refitted. Without an R^2 the first hypothesis, the most probable one, stays.
    best = max(range(len(hypotheses)), key=lambda i: -math.inf if hypotheses[i]["r2"] is None else hypotheses[i]["r2"])
    return {
        "engine": "cpp-implicate-rt",
        "engine_label": f"CartesiaNet decoded by the C++ runtime ({model.ctsn.name})",
        "model": {"file": model.ctsn.name, "sha256": model.sha256, "size_bytes": model.size_bytes, "d_model": out["d_model"]},
        "task": task,
        "search": out["search"],
        "beam_size": out["beam_size"],
        "raster_used": out["raster_used"],
        "hypotheses": hypotheses,
        "hypothesis": best,  # its position in the list; the fields below are those of this hypothesis
        **{k: v for k, v in hypotheses[best].items() if k != "expression_infix"},
        "_node": nodes[best],
    }


def _judge_hypothesis(out: Dict[str, Any], xs: Sequence[float], ys: Sequence[float]) -> Dict[str, Any]:
    """One decoded sequence with its fit to the sketch; ``reason`` says why it is not a function of x."""
    result: Dict[str, Any] = {"decoded_tokens": out["tokens"], "log_prob": out["log_prob"], "r2": None, "rmse": None}
    if not out["valid_ast"]:
        result["reason"] = "the decoded token sequence is not a complete expression"
        return result
    try:
        node = expr_engine.parse_prefix([t for t in out["tokens"] if not t.startswith("<")])
    except expr_engine.ExpressionError as exc:  # e.g. a sequence that uses y or diff_t
        result["reason"] = f"the decoded sequence is not a function of x: {exc}"
        return result
    rmse, r2 = _fit_quality(node, xs, ys)
    result.update({"expression_infix": expr_engine.to_infix(node), "rmse": rmse, "r2": r2, "_node": node})
    return result


def handle_infer_sketch(body: Dict[str, Any], model: Optional[NativeModel]) -> Dict[str, Any]:
    """Propose y = f(x) for a sketch.  ``status`` is ``fit`` only if R^2 on the sketch is at least 0.98."""
    t0 = time.perf_counter()
    xs, ys = _read_points(body)
    raster = _decode_raster(body)
    if model is not None:
        task = body.get("model_task", model.task)
        if task not in MODEL_TASKS:
            raise ApiError(HTTPStatus.BAD_REQUEST, "model_task must be DATA_REG or SKETCH_2D")
        result = _native_infer(model, xs, ys, raster, task)
    else:
        result = _template_fit(xs, ys)

    node = result.pop("_node", None)
    r2 = result.get("r2")
    fits = node is not None and r2 is not None and r2 >= FIT_MIN_R2
    result["status"] = "fit" if fits else "no_fit"
    result["min_r2"] = FIT_MIN_R2
    if node is not None:
        prefix = expr_engine.to_prefix(node)
        ids, valid = _tokenize(prefix, f"<TASK:{result.get('task', 'SKETCH_2D')}>")
        entry = {
            "expression_infix": expr_engine.to_infix(node),
            "prefix_tokens": prefix,
            "token_ids": ids,
            "valid_ast": valid,
            "curve": [[x, expr_engine.evaluate(node, x)] for x in _grid(min(xs), max(xs), 161)],
        }
        if fits:
            result.update(entry)
        else:
            result["rejected_candidate"] = entry
    if not fits and "reason" not in result:
        if result.get("timed_out"):
            result["reason"] = "the fit did not finish in time"
        else:
            result["reason"] = (
                "no candidate was found" if r2 is None else f"best candidate has R^2 = {r2:.4f}, below {FIT_MIN_R2}"
            )
    for key in ("r2", "rmse"):
        if result.get(key) is not None:
            result[key] = round(result[key], 6)
    result["num_points"] = len(xs)
    result["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 3)
    return result


def _grid(lo: float, hi: float, n: int) -> List[float]:
    return [lo + (hi - lo) * i / (n - 1) for i in range(n)]


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------


def health(model: Optional[NativeModel]) -> Dict[str, Any]:
    rust = rust_eval_available()
    return {
        "status": "ok",
        "studio_labs": 6,
        "vocab_size": _TOKENIZER.vocab_size,
        "binaries": detect_binaries(),
        "engines": {
            "eval_expr": "rust-abscissa" if rust else "python-fallback",
            "verify_rewrite": "lean-axioma-check" if find_binary("axioma-check") else "unavailable",
            "infer_sketch": "cpp-implicate-rt" if model else "python-template-fit",
        },
        "model": None if model is None else {"file": model.ctsn.name, "sha256": model.sha256, "size_bytes": model.size_bytes},
    }


class StudioServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, host: str, port: int, model: Optional[NativeModel] = None) -> None:
        super().__init__((host, port), StudioHandler)
        self.model = model
        self.jobs = threading.BoundedSemaphore(MAX_CONCURRENT_JOBS)
        bound_port = self.server_address[1]
        names = {"127.0.0.1", "localhost", host}
        self.allowed_hosts = {f"{n}:{bound_port}" for n in names}
        if bound_port == 80:
            self.allowed_hosts |= names
        self.allowed_origins = {f"http://{h}" for h in self.allowed_hosts}


class StudioHandler(BaseHTTPRequestHandler):
    server: StudioServer
    server_version = "CartesianStudio"
    sys_version = ""
    timeout = SOCKET_TIMEOUT_S

    def setup(self) -> None:
        super().setup()
        # The socket timeout restarts with every byte received, so a client that sends one byte at a time
        # needs a limit on the whole request as well.
        self._read_limit = threading.Timer(REQUEST_TIMEOUT_S, self._stop_reading)
        self._read_limit.daemon = True
        self._read_limit.start()

    def finish(self) -> None:
        self._read_limit.cancel()
        super().finish()

    def _stop_reading(self) -> None:
        try:
            self.connection.shutdown(socket.SHUT_RD)
        except OSError:
            pass

    def _discard_input(self) -> None:
        """Read what a refused client still sends; closing with unread input would destroy the answer."""
        try:
            self.wfile.flush()
            self.connection.shutdown(socket.SHUT_WR)
            self.connection.settimeout(1.0)
            for _ in range(256):
                if not self.connection.recv(1 << 16):
                    break
        except OSError:
            pass

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send(self, status: int, content_type: str, raw: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        )
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)

    def _send_json(self, payload: Dict[str, Any], status: int = HTTPStatus.OK) -> None:
        # allow_nan=False: a non-finite number would be invalid JSON, so it must never get this far.
        self._send(status, "application/json; charset=utf-8", (json.dumps(payload, indent=2, allow_nan=False) + "\n").encode())

    def _check_caller(self) -> None:
        """Refuse DNS rebinding (foreign Host) and requests issued by other web pages (foreign Origin)."""
        hosts = self.headers.get_all("Host") or []
        if len(hosts) != 1 or hosts[0].lower() not in self.server.allowed_hosts:
            raise ApiError(HTTPStatus.MISDIRECTED_REQUEST, "Host is not a loopback name of this server")
        for origin in self.headers.get_all("Origin") or []:
            if origin.lower() not in self.server.allowed_origins:
                raise ApiError(HTTPStatus.FORBIDDEN, "cross-origin requests are not accepted")
        if self.headers.get("Sec-Fetch-Site", "none") not in ("none", "same-origin"):
            # A top-level navigation from another site may load the page, but not the API.
            if self.path.startswith("/api/") or self.headers.get("Sec-Fetch-Mode") != "navigate":
                raise ApiError(HTTPStatus.FORBIDDEN, "cross-site requests are not accepted")

    def _dispatch(self, action: Callable[[], None]) -> None:
        try:
            self._check_caller()
            action()
        except ApiError as exc:
            self.close_connection = True
            self._send_json({"error": str(exc)}, exc.status)
            self._discard_input()
        except expr_engine.ExpressionError as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except (TimeoutError, ConnectionError):
            self.close_connection = True
        except Exception as exc:  # a defect in this server, not in the request
            print(f"[studio] internal error: {type(exc).__name__}: {exc}", file=sys.stderr)
            self._send_json({"error": f"internal error ({type(exc).__name__})"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def _get(self) -> None:
        path = self.path.partition("?")[0]
        if path == "/api/health":
            self._send_json(health(self.server.model))
        elif path in STATIC_FILES:
            name, content_type = STATIC_FILES[path]
            self._send(HTTPStatus.OK, content_type, (_STUDIO_DIR / name).read_bytes())
        else:
            raise ApiError(HTTPStatus.NOT_FOUND, "not found")

    def do_GET(self) -> None:
        self._dispatch(self._get)

    do_HEAD = do_GET

    def _read_json(self) -> Dict[str, Any]:
        if self.headers.get_content_type() != "application/json":
            raise ApiError(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Content-Type must be application/json")
        text = self.headers.get("Content-Length")
        if text is None or self.headers.get("Transfer-Encoding"):
            raise ApiError(HTTPStatus.LENGTH_REQUIRED, "Content-Length is required")
        if not (text.isascii() and text.isdigit()):
            raise ApiError(HTTPStatus.BAD_REQUEST, "invalid Content-Length")
        if len(text) > 12 or int(text) > MAX_BODY_BYTES:
            raise ApiError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"request body exceeds {MAX_BODY_BYTES} bytes")
        raw = self.rfile.read(int(text))
        self._read_limit.cancel()
        if len(raw) != int(text):
            raise ApiError(HTTPStatus.BAD_REQUEST, "the request body ended early")
        try:
            body = json.loads(raw)
        except (ValueError, RecursionError):
            raise ApiError(HTTPStatus.BAD_REQUEST, "request body is not valid JSON") from None
        if not isinstance(body, dict):
            raise ApiError(HTTPStatus.BAD_REQUEST, "request body must be a JSON object")
        return body

    def _post(self) -> None:
        routes: Dict[str, Callable[[Dict[str, Any]], Dict[str, Any]]] = {
            "/api/verify-rewrite": handle_verify_rewrite,
            "/api/eval-expr": handle_eval_expr,
            "/api/infer-sketch": lambda body: handle_infer_sketch(body, self.server.model),
        }
        route = routes.get(self.path)
        if route is None:
            raise ApiError(HTTPStatus.NOT_FOUND, "unknown endpoint")
        body = self._read_json()
        if not self.server.jobs.acquire(blocking=False):
            raise ApiError(HTTPStatus.SERVICE_UNAVAILABLE, "too many requests are being computed; try again")
        try:
            result = route(body)
        finally:
            self.server.jobs.release()
        self._send_json(result)

    def do_POST(self) -> None:
        self._dispatch(self._post)


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------

_EXAMPLE_CERTIFICATE = (
    "ORIG (add (mul (var x) (int 1)) (int 0))\n"
    "OPT (var x)\n"
    "STEPS 2\n"
    "STEP add_zero_r fwd - | (add (mul (var x) (int 1)) (int 0)) | (mul (var x) (int 1))\n"
    "STEP mul_one_r fwd - | (mul (var x) (int 1)) | (var x)\n"
)


class SelfTestFailure(Exception):
    pass


def _expect(condition: bool, what: str, detail: Any = "") -> None:
    if not condition:
        raise SelfTestFailure(f"{what}: {detail}" if detail != "" else what)


def run_self_test(model: Optional[NativeModel] = None, require_rust_eval: bool = False) -> Dict[str, Any]:
    """Exercise the running server over HTTP.  Fails if any native binary is missing."""
    server = StudioServer("127.0.0.1", 0, model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def req(method: str, path: str, payload: Any = None, headers: Optional[Dict[str, str]] = None) -> Tuple[int, Any, float]:
        t0 = time.perf_counter()
        data = json.dumps(payload).encode() if payload is not None else None
        hdrs = {"Content-Type": "application/json"} if data is not None else {}
        request = urllib.request.Request(base + path, data=data, headers={**hdrs, **(headers or {})}, method=method)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(request, timeout=INFER_TIMEOUT_S + 10) as resp:
                status, raw = resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            status, raw = exc.code, exc.read()
        ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return status, json.loads(raw) if path.startswith("/api/") else len(raw), ms

    try:
        st_ui, ui_bytes, ui_ms = req("GET", "/index.html")
        _expect(st_ui == 200 and ui_bytes > 1000, "Studio page")
        _expect(req("GET", "/server.py")[0] == 404, "server source must not be served")

        st_h, info, h_ms = req("GET", "/api/health")
        _expect(st_h == 200 and info["vocab_size"] == 292, "health", info)
        missing = [k for k, v in info["binaries"].items() if not v["available"]]
        _expect(not missing, "native binaries missing", missing)
        _expect(info["engines"]["eval_expr"] == "rust-abscissa" or not require_rust_eval, "cartesian-cli eval is missing or fails the probes")

        st_v, ver, v_ms = req("POST", "/api/verify-rewrite", {"certificate": _EXAMPLE_CERTIFICATE})
        _expect(st_v == 200 and ver["verified"] is True, "valid certificate rejected", ver)
        forged = _EXAMPLE_CERTIFICATE.replace("OPT (var x)", "OPT (int 7)")
        st_f, bad, _ = req("POST", "/api/verify-rewrite", {"certificate": forged})
        _expect(st_f == 200 and bad["verified"] is False, "false certificate accepted", bad)

        st_e, ev, e_ms = req(
            "POST", "/api/eval-expr",
            {"prefix_tokens": ["OP:+", "OP:sq", "VAR:x", "OP:sin", "VAR:x"], "x": 1.0, "interval": [-2.0, 2.0]},
        )
        _expect(st_e == 200 and ev["valid_ast"] is True and abs(ev["value"] - (1.0 + math.sin(1.0))) < 1e-12, "eval-expr value", ev)
        _expect(abs(ev["derivative_value"] - (2.0 + math.cos(1.0))) < 1e-12, "eval-expr derivative", ev)
        _, osc, _ = req("POST", "/api/eval-expr", {"expression": "sin(16*(4*x))", "x": 0.0, "interval": [0.0, 6.283185307179586]})
        _expect(osc["interval_bound"][0] <= -1.0 and osc["interval_bound"][1] >= 1.0, "enclosure of sin(64x) misses values", osc)
        _, cube, _ = req("POST", "/api/eval-expr", {"expression": "x^3", "x": 2.0, "interval": [1.0, 2.0]})
        _expect(cube["derivative_value"] == 12.0, "derivative of x^3", cube)

        pts = [[x, 1.8 * math.sin(x) + 0.25 * x] for x in _grid(-3.4, 3.4, 64)]
        sketch = {"points": pts, "raster_shape": [64, 64], "raster_u8_b64": base64.b64encode(bytes(4096)).decode()}
        st_s, sk, s_ms = req("POST", "/api/infer-sketch", sketch)
        _expect(st_s == 200, "infer-sketch", sk)
        if model is None:
            _expect(sk["engine"] == "python-template-fit" and sk["status"] == "fit" and sk["r2"] > 0.999, "template fit", sk)
            circle = [[2 * math.cos(t), 2 * math.sin(t)] for t in _grid(0.0, 6.2, 64)]
            _, circ, _ = req("POST", "/api/infer-sketch", {"points": circle})
            _expect(circ["status"] == "no_fit" and "expression_infix" not in circ, "circle must be refused", circ)
        else:
            _expect(sk["engine"] == "cpp-implicate-rt" and sk["model"]["sha256"] == model.sha256, "native decode", sk)

        _expect(req("POST", "/api/eval-expr", {"expression": "x"}, {"Origin": "https://evil.example"})[0] == 403, "foreign Origin accepted")
        _expect(req("GET", "/api/health", None, {"Host": "evil.example"})[0] == 421, "foreign Host accepted")

        candidate = sk if sk["status"] == "fit" else sk.get("rejected_candidate", {})
        summary = {
            "all_endpoints_passed": True,
            "endpoints_verified": 4,
            "engines": info["engines"],
            "static_ui_bytes": ui_bytes,
            "static_ui_ms": ui_ms,
            "api_health": {"http_status": st_h, "ms": h_ms, "binaries": info["binaries"]},
            "api_verify_rewrite": {"http_status": st_v, "ms": v_ms, "verified": ver["verified"], "axioma_ms": ver["elapsed_ms"], "forged_certificate_rejected": True},
            "api_eval_expr": {
                "http_status": st_e, "ms": e_ms, "engine": ev["engine"], "valid_ast": ev["valid_ast"], "value": ev["value"],
                "derivative": ev["derivative_infix"], "interval_bound": ev["interval_bound"],
            },
            "api_infer_sketch": {
                "http_status": st_s, "ms": s_ms, "engine": sk["engine"], "status": sk["status"],
                "valid_ast": candidate.get("valid_ast"), "expression": candidate.get("expression_infix"), "r2": sk.get("r2"), "rmse": sk.get("rmse"),
            },
        }
        print(
            f"[studio] SELF-TEST OK: page and 4 endpoints; eval-expr={ev['engine']}, "
            f"verify-rewrite={ver['engine']}, infer-sketch={sk['engine']} ({sk['status']})"
        )
        return summary
    finally:
        server.shutdown()
        server.server_close()


def _loopback(host: str) -> str:
    if host == "localhost":
        return "127.0.0.1"
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is None or address.version != 4 or not address.is_loopback:
        raise argparse.ArgumentTypeError("the Studio server binds only to an IPv4 loopback address")
    return host


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Local server for the Cartesian Studio.")
    parser.add_argument("--host", type=_loopback, default="127.0.0.1", help="loopback address (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--ctsn", type=Path, default=None, help="CartesiaNet weights; without it sketches get a template fit")
    parser.add_argument("--model-task", choices=MODEL_TASKS, default=MODEL_TASKS[0],
                        help="task token for --ctsn. DATA_REG (default) is in the training data of every model; SKETCH_2D only in "
                             "that of v0 and v1, where it marks functions alone and DATA_REG also marks derivatives")
    parser.add_argument("--search", choices=("structure", "token"), default="structure",
                        help="beam search for --ctsn: over structures (default) or over all tokens, digits included")
    parser.add_argument("--beam", type=int, default=3, help="beam size for --ctsn")
    parser.add_argument("--max-new-tokens", type=int, default=32, help="decoder budget for --ctsn")
    parser.add_argument("--threads", type=int, default=1, help="native decoder threads for --ctsn")
    parser.add_argument("--int8", action="store_true", help="use INT8 weights for --ctsn")
    parser.add_argument("--self-test", action="store_true", help="test all endpoints over HTTP and exit")
    parser.add_argument("--self-test-json", type=Path, default=None, help="also write the self-test summary")
    parser.add_argument("--require-rust-eval", action="store_true", help="self-test fails if eval-expr is not served by Rust")
    args = parser.parse_args(argv)

    model = None
    if args.ctsn is not None:
        model = load_native_model(args.ctsn, task=args.model_task, search=args.search, beam=args.beam, max_new_tokens=args.max_new_tokens,
                                  threads=args.threads, int8=args.int8)

    if args.self_test or args.self_test_json:
        try:
            summary = run_self_test(model, args.require_rust_eval)
        except SelfTestFailure as exc:
            print(f"[studio] SELF-TEST FAILED: {exc}", file=sys.stderr)
            return 1
        if args.self_test_json:
            args.self_test_json.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        return 0

    server = StudioServer(args.host, args.port, model)
    engines = health(model)["engines"]
    print(f"[studio] http://{args.host}:{server.server_address[1]}", flush=True)
    for endpoint, engine in engines.items():
        print(f"[studio]   {endpoint}: {engine}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
