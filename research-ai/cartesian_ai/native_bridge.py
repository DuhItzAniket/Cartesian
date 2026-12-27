"""Zero-dependency Python `ctypes` bridge to the C++23 `Applicate` and `Spissitude` C-ABI.

Compiles (or loads a cached copy of) a shared library from the C++23 C-API sources
(`engines/applicate/src/applicate_capi.cpp`, `engines/spissitude/src/spissitude_capi.cpp`,
and `engines/implicate-rt/src/implicate_rt.cpp`) and exposes:
  - `eval_scalar` / `eval_dual` over tapes of 16-byte `CartesianInstr` records, built here in ctypes arrays
  - `yoshida4_symplectic` (4th-order symplectic integration over separable Hamiltonians)
  - `rotate_so4`, `lorentz_boost_x`, and `minkowski_interval_sq` (4D Euclidean / Minkowski)
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import math
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence, Tuple


_THIS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _THIS_DIR.parent.parent


# ---------------------------------------------------------------------------
# C-ABI Definitions (mirroring engines/applicate/include/cartesian/abi.hpp)
# ---------------------------------------------------------------------------


class OpCode:
    LOAD_INPUT = 0
    LOAD_CONST = 1
    ADD = 2
    SUB = 3
    MUL = 4
    DIV = 5
    POW = 6
    MIN = 7
    MAX = 8
    NEG = 9
    SIN = 10
    COS = 11
    EXP = 12
    LN = 13
    SQRT = 14
    ABS = 15
    SQUARE = 16


class CartesianInstr(ctypes.Structure):
    _fields_ = [
        ("op", ctypes.c_uint8),
        ("_pad0", ctypes.c_uint8),
        ("dst", ctypes.c_uint16),
        ("src_a", ctypes.c_uint16),
        ("src_b", ctypes.c_uint16),
        ("imm_idx", ctypes.c_uint32),
        ("_reserved", ctypes.c_uint32),
    ]


if ctypes.sizeof(CartesianInstr) != 16:
    raise RuntimeError(f"CartesianInstr ABI size mismatch: expected 16, got {ctypes.sizeof(CartesianInstr)}")


class CartesianTapeView(ctypes.Structure):
    _fields_ = [
        ("instrs", ctypes.POINTER(CartesianInstr)),
        ("num_instrs", ctypes.c_size_t),
        ("consts", ctypes.POINTER(ctypes.c_double)),
        ("num_consts", ctypes.c_size_t),
        ("num_regs", ctypes.c_uint32),
        ("output_reg", ctypes.c_uint32),
    ]


class SymplecticSummary(ctypes.Structure):
    _fields_ = [
        ("final_q", ctypes.c_double),
        ("final_p", ctypes.c_double),
        ("initial_energy", ctypes.c_double),
        ("final_energy", ctypes.c_double),
        ("max_energy_drift", ctypes.c_double),
        ("steps_executed", ctypes.c_uint64),
    ]


class CartesianVec4(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_double),
        ("y", ctypes.c_double),
        ("z", ctypes.c_double),
        ("w", ctypes.c_double),
    ]


# ---------------------------------------------------------------------------
# Minimal tape builder; the C++ code reads the ctypes arrays in place
# ---------------------------------------------------------------------------


@dataclass
class CompiledTape:
    """Owns contiguous `ctypes` backing arrays for a `CartesianTapeView`."""

    instr_buf: ctypes.Array
    const_buf: ctypes.Array
    view: CartesianTapeView


class TapeBuilder:
    """Builds a 16-byte-aligned SSA instruction tape compatible with `Applicate`."""

    def __init__(self) -> None:
        self._instrs: List[CartesianInstr] = []
        self._consts: List[float] = []
        self._next_reg = 0

    def _emit(self, op: int, src_a: int = 0, src_b: int = 0, imm_idx: int = 0) -> int:
        dst = self._next_reg
        self._next_reg += 1
        self._instrs.append(CartesianInstr(op, 0, dst, src_a, src_b, imm_idx, 0))
        return dst

    def load_input(self, input_idx: int = 0) -> int:
        return self._emit(OpCode.LOAD_INPUT, imm_idx=input_idx)

    def load_const(self, value: float) -> int:
        c_idx = len(self._consts)
        self._consts.append(float(value))
        return self._emit(OpCode.LOAD_CONST, imm_idx=c_idx)

    def unary(self, op: int, src: int) -> int:
        return self._emit(op, src_a=src)

    def binary(self, op: int, lhs: int, rhs: int) -> int:
        return self._emit(op, src_a=lhs, src_b=rhs)

    def build(self, output_reg: int) -> CompiledTape:
        instr_arr_t = CartesianInstr * len(self._instrs)
        instr_buf = instr_arr_t(*self._instrs)
        const_count = max(1, len(self._consts))
        const_arr_t = ctypes.c_double * const_count
        const_buf = const_arr_t(*(self._consts if self._consts else [0.0]))
        view = CartesianTapeView(
            instrs=instr_buf,
            num_instrs=len(self._instrs),
            consts=const_buf,
            num_consts=len(self._consts),
            num_regs=self._next_reg,
            output_reg=output_reg,
        )
        return CompiledTape(instr_buf=instr_buf, const_buf=const_buf, view=view)


# ---------------------------------------------------------------------------
# Shared Library Compilation & `ctypes` Wrapper
# ---------------------------------------------------------------------------


def _source_files(repo_root: Path) -> List[Path]:
    return [
        repo_root / "engines" / "applicate" / "src" / "applicate_capi.cpp",
        repo_root / "engines" / "spissitude" / "src" / "spissitude_capi.cpp",
        repo_root / "engines" / "implicate-rt" / "src" / "implicate_rt.cpp",
    ]


def _include_dirs(repo_root: Path) -> List[Path]:
    return [
        repo_root / "engines" / "applicate" / "include",
        repo_root / "engines" / "spissitude" / "include",
        repo_root / "engines" / "implicate-rt" / "include",
    ]


def build_shared_library(
    out_path: Path,
    repo_root: Path = _REPO_ROOT,
    compiler: Optional[str] = None,
) -> Path:
    """Compile `libcartesian_native.so` directly from the C++23 engine sources."""
    cxx = compiler or shutil.which("g++") or shutil.which("clang++")
    if cxx is None:
        raise RuntimeError("No C++23 compiler (`g++` or `clang++`) found on PATH.")

    srcs = _source_files(repo_root)
    for src in srcs:
        if not src.exists():
            raise FileNotFoundError(f"Missing C++23 source file: {src}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        cxx,
        "-std=c++23",
        "-O3",
        "-fPIC",
        "-shared",
        "-Wall",
        "-Wextra",
    ]
    for inc in _include_dirs(repo_root):
        cmd.extend(["-I", str(inc)])
    cmd.extend(str(s) for s in srcs)
    cmd.extend(["-o", str(out_path)])

    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"Failed to compile native bridge ({proc.returncode}):\n{proc.stderr}"
        )
    return out_path


def _default_cached_lib_path(repo_root: Path) -> Path:
    h = hashlib.sha256()
    for p in _source_files(repo_root):
        h.update(p.read_bytes())
    # Public headers, and everything the sources include from their own directory (private headers
    # such as implicate-rt/src/row_thread_pool.hpp).
    dirs = [*_include_dirs(repo_root), *sorted({p.parent for p in _source_files(repo_root)})]
    for d in dirs:
        for hdr in sorted(p for p in d.rglob("*") if p.suffix in (".h", ".hpp", ".inc") and p.is_file()):
            name = hdr.relative_to(repo_root).as_posix()
            h.update(f"{name}\0{hdr.stat().st_size}\0".encode())
            h.update(hdr.read_bytes())
    return Path(tempfile.gettempdir()) / f"libcartesian_native_{h.hexdigest()[:12]}.so"


class CartesianNativeBridge:
    """Python interface to compiled C++23 `Applicate` and `Spissitude` C-ABI symbols."""

    def __init__(self, lib_path: Optional[Path] = None, repo_root: Path = _REPO_ROOT) -> None:
        if lib_path is None:
            lib_path = _default_cached_lib_path(repo_root)
        if not lib_path.exists():
            # Another process must never load a half-written library.
            partial = lib_path.with_name(f"{lib_path.stem}.{os.getpid()}.tmp.so")
            try:
                build_shared_library(partial, repo_root=repo_root)
                os.replace(partial, lib_path)
            finally:
                partial.unlink(missing_ok=True)
        self.lib_path = lib_path
        self._lib = ctypes.CDLL(str(lib_path))

        # Bind Applicate entrypoints
        self._lib.cartesian_applicate_eval_scalar.argtypes = [
            ctypes.POINTER(CartesianTapeView),
            ctypes.POINTER(ctypes.c_double),
            ctypes.c_size_t,
        ]
        self._lib.cartesian_applicate_eval_scalar.restype = ctypes.c_double

        self._lib.cartesian_applicate_eval_dual.argtypes = [
            ctypes.POINTER(CartesianTapeView),
            ctypes.POINTER(ctypes.c_double),
            ctypes.c_size_t,
            ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_double),
            ctypes.POINTER(ctypes.c_double),
        ]
        self._lib.cartesian_applicate_eval_dual.restype = None

        self._lib.cartesian_applicate_yoshida4.argtypes = [
            ctypes.POINTER(CartesianTapeView),
            ctypes.POINTER(CartesianTapeView),
            ctypes.c_double,
            ctypes.c_double,
            ctypes.c_double,
            ctypes.c_uint64,
        ]
        self._lib.cartesian_applicate_yoshida4.restype = SymplecticSummary

        # Bind Spissitude entrypoints
        self._lib.cartesian_spissitude_rotate_so4.argtypes = [
            CartesianVec4,
            ctypes.c_double,
            ctypes.c_double,
            ctypes.c_double,
        ]
        self._lib.cartesian_spissitude_rotate_so4.restype = CartesianVec4

        self._lib.cartesian_spissitude_lorentz_boost_x.argtypes = [
            CartesianVec4,
            ctypes.c_double,
        ]
        self._lib.cartesian_spissitude_lorentz_boost_x.restype = CartesianVec4

        self._lib.cartesian_spissitude_minkowski_interval_sq.argtypes = [CartesianVec4]
        self._lib.cartesian_spissitude_minkowski_interval_sq.restype = ctypes.c_double

    def eval_scalar(self, tape: CompiledTape, inputs: Sequence[float]) -> float:
        arr = (ctypes.c_double * len(inputs))(*inputs)
        return float(
            self._lib.cartesian_applicate_eval_scalar(
                ctypes.byref(tape.view), arr, len(inputs)
            )
        )

    def eval_dual(
        self, tape: CompiledTape, inputs: Sequence[float], deriv_idx: int = 0
    ) -> Tuple[float, float]:
        arr = (ctypes.c_double * len(inputs))(*inputs)
        val = ctypes.c_double(0.0)
        der = ctypes.c_double(0.0)
        self._lib.cartesian_applicate_eval_dual(
            ctypes.byref(tape.view),
            arr,
            len(inputs),
            deriv_idx,
            ctypes.byref(val),
            ctypes.byref(der),
        )
        return float(val.value), float(der.value)

    def yoshida4_symplectic(
        self,
        kinetic_p_tape: CompiledTape,
        potential_q_tape: CompiledTape,
        q0: float,
        p0: float,
        dt: float,
        steps: int,
    ) -> SymplecticSummary:
        return self._lib.cartesian_applicate_yoshida4(
            ctypes.byref(kinetic_p_tape.view),
            ctypes.byref(potential_q_tape.view),
            float(q0),
            float(p0),
            float(dt),
            int(steps),
        )

    def rotate_so4(
        self,
        v: Tuple[float, float, float, float],
        angle_xy: float,
        angle_xw: float,
        angle_zw: float,
    ) -> Tuple[float, float, float, float]:
        res = self._lib.cartesian_spissitude_rotate_so4(
            CartesianVec4(*v), float(angle_xy), float(angle_xw), float(angle_zw)
        )
        return (float(res.x), float(res.y), float(res.z), float(res.w))

    def lorentz_boost_x(
        self, spacetime_ct_xyz: Tuple[float, float, float, float], beta: float
    ) -> Tuple[float, float, float, float]:
        res = self._lib.cartesian_spissitude_lorentz_boost_x(
            CartesianVec4(*spacetime_ct_xyz), float(beta)
        )
        return (float(res.x), float(res.y), float(res.z), float(res.w))

    def minkowski_interval_sq(
        self, spacetime_ct_xyz: Tuple[float, float, float, float]
    ) -> float:
        return float(
            self._lib.cartesian_spissitude_minkowski_interval_sq(
                CartesianVec4(*spacetime_ct_xyz)
            )
        )


# ---------------------------------------------------------------------------
# Self-Test (Python <-> C++23 Parity Verification)
# ---------------------------------------------------------------------------


def _py_yoshida4_pendulum(
    q0: float, p0: float, g: float, dt: float, steps: int
) -> Tuple[float, float, float]:
    cbrt2 = 2.0 ** (1.0 / 3.0)
    w1 = 1.0 / (2.0 - cbrt2)
    w0 = -cbrt2 / (2.0 - cbrt2)
    cs = (0.5 * w1, 0.5 * (w0 + w1), 0.5 * (w0 + w1), 0.5 * w1)
    ds = (w1, w0, w1, 0.0)

    q, p = q0, p0
    e0 = 0.5 * p * p + g * (1.0 - math.cos(q))
    max_drift = 0.0
    for s in range(steps):
        for c, d in zip(cs, ds):
            q += c * dt * p
            if d != 0.0:
                p -= d * dt * g * math.sin(q)
        if (s & 63) == 0 or s + 1 == steps:
            e = 0.5 * p * p + g * (1.0 - math.cos(q))
            drift = abs(e - e0)
            if drift > max_drift:
                max_drift = drift
    return q, p, max_drift


def run_self_test() -> None:
    with tempfile.TemporaryDirectory(prefix="cartesian_native_bridge_") as tmpdir:
        so_path = Path(tmpdir) / "libcartesian_native.so"
        build_shared_library(so_path)
        bridge = CartesianNativeBridge(lib_path=so_path)

        # 1. Build SSA tapes for T(p) = 0.5 * p^2 and V(q) = 9.81 * (1 - cos(q))
        g = 9.81
        tb_k = TapeBuilder()
        p_reg = tb_k.load_input(0)
        p2_reg = tb_k.unary(OpCode.SQUARE, p_reg)
        half_reg = tb_k.load_const(0.5)
        k_out = tb_k.binary(OpCode.MUL, half_reg, p2_reg)
        kinetic_tape = tb_k.build(k_out)

        tb_v = TapeBuilder()
        q_reg = tb_v.load_input(0)
        cos_q = tb_v.unary(OpCode.COS, q_reg)
        one_reg = tb_v.load_const(1.0)
        one_minus_cos = tb_v.binary(OpCode.SUB, one_reg, cos_q)
        g_reg = tb_v.load_const(g)
        v_out = tb_v.binary(OpCode.MUL, g_reg, one_minus_cos)
        potential_tape = tb_v.build(v_out)

        # Verify eval_scalar and eval_dual parity
        v_val, v_der = bridge.eval_dual(potential_tape, [1.2], deriv_idx=0)
        assert abs(v_val - g * (1.0 - math.cos(1.2))) < 1e-14
        assert abs(v_der - g * math.sin(1.2)) < 1e-14

        # 2. Yoshida-4 10,000-step nonlinear pendulum Python vs C++23 parity
        q0, p0, dt, steps = 1.5, 0.25, 0.01, 10_000
        cpp_res = bridge.yoshida4_symplectic(kinetic_tape, potential_tape, q0, p0, dt, steps)
        py_q, py_p, py_drift = _py_yoshida4_pendulum(q0, p0, g, dt, steps)

        q_diff = abs(cpp_res.final_q - py_q)
        p_diff = abs(cpp_res.final_p - py_p)
        assert cpp_res.steps_executed == steps
        assert q_diff < 1e-12, f"Yoshida-4 q parity failed: {q_diff}"
        assert p_diff < 1e-12, f"Yoshida-4 p parity failed: {p_diff}"
        assert abs(cpp_res.max_energy_drift - py_drift) < 1e-12
        assert cpp_res.max_energy_drift < 1e-5

        # 3. Spissitude SO(4) norm preservation & Lorentz boost Minkowski invariance
        vec = (1.2, -0.7, 0.4, 2.5)
        rot = bridge.rotate_so4(vec, 0.45, -0.8, 1.1)
        norm_before = sum(c * c for c in vec)
        norm_after = sum(c * c for c in rot)
        assert abs(norm_after - norm_before) < 1e-13

        event = (1.5, -0.4, 0.8, 3.2)  # (x, y, z, w=ct)
        s2_before = bridge.minkowski_interval_sq(event)
        boosted = bridge.lorentz_boost_x(event, 0.6)
        s2_after = bridge.minkowski_interval_sq(boosted)
        mink_diff = abs(s2_after - s2_before)
        assert mink_diff < 1e-12, f"Minkowski invariance error: {mink_diff}"

        print(
            f"[Native Bridge] SELF-TEST OK — sizeof(CartesianInstr)=16, "
            f"Yoshida4(10k) parity=(dq={q_diff:.2e}, dp={p_diff:.2e}, "
            f"cpp_drift={cpp_res.max_energy_drift:.2e}, py_drift={py_drift:.2e}), "
            f"SO4_norm_err={abs(norm_after - norm_before):.2e}, "
            f"Minkowski_boost_err={mink_diff:.2e}"
        )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Python ctypes bridge to C++23 Applicate and Spissitude engines."
    )
    parser.add_argument("--self-test", action="store_true", help="Compile and run C++23 parity self-test.")
    args = parser.parse_args(argv)

    if args.self_test:
        run_self_test()
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
