#!/usr/bin/env python3
"""Draw the figures of the paper from the JSON files in benchmarks/results.  Standard library only.

    python3 benchmarks/generate_figures.py [--results DIR] [--out DIR]

Writes paper/figures/fig1_*.svg to fig10_*.svg and captions.json, which holds the title, the caption, an
alternative text and the source files of every figure.  The numbers in the captions are computed from the same
JSON files, so text that quotes them should be copied from there.

The output depends only on the JSON files.  Two generations of them are accepted: the files published with
v0.7.0 and those written by the present programs (scripts/reproduce_paper.sh), some of whose keys were renamed.
A panel whose data exist only in the newer files says so instead of being drawn from something else.

Conventions: every figure is drawn at 7 inches width with 7 to 8 point type; series differ in marker shape,
fill or dash as well as in colour, so that they can be told apart in greyscale; error bars are 95 % Wilson
intervals for proportions unless the caption says otherwise; no measured time or rate is plotted.  Figure 9 shows
shares of theorems proved within a limit of 4 seconds beside shares within a number of steps, and labels them.
"""

from __future__ import annotations

import argparse
import json
import math
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple
from xml.sax.saxutils import escape

REPO_ROOT = Path(__file__).resolve().parents[1]

WIDTH = 504.0  # points, 7 inches
INK, MUTED, RULE, GRID = "#1a1a1a", "#555555", "#8c8c8c", "#e3e3e3"
# Checked for colour-vision deficiency with every pair on screen together (smallest CIE difference in OKLab:
# 9 for blue, orange and green; 7 with purple, which is always given its own marker and dash as well).
BLUE, ORANGE, GREEN, PURPLE = "#1c5cb8", "#e6860a", "#0a8f6a", "#a0337a"
GREY = "#8a8a8a"
FONT = "Helvetica, Arial, 'Liberation Sans', 'DejaVu Sans', sans-serif"
TICK, LABEL, TITLE = 7.0, 7.5, 8.0


# --------------------------------------------------------------------------------------------------------
# Numbers and text
# --------------------------------------------------------------------------------------------------------


def wilson(k: int, n: int, z: float = 1.959964) -> Tuple[float, float]:
    p, d = k / n, 1 + z * z / n
    centre, half = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, centre - half), min(1.0, centre + half)


SUPERSCRIPT = str.maketrans("0123456789-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻")


def sci(v: float, digits: int = 2) -> str:
    """Plain text such as 1.9 × 10⁻¹¹, for captions."""
    if v == 0:
        return "0"
    mant, exp = f"{v:.{digits - 1}e}".split("e")
    if -3 <= int(exp) <= 3:
        return f"{v:.{max(0, digits - 1 - int(exp))}f}"
    return f"{mant} × 10{str(int(exp)).translate(SUPERSCRIPT)}"


def sci_markup(v: float, digits: int = 2) -> str:
    """The same for drawing, with ^{} markup."""
    mant, exp = f"{v:.{digits - 1}e}".split("e")
    return f"{v:.{digits}g}" if -3 <= int(exp) <= 3 else f"{mant}×10^{{{int(exp)}}}"


def text_width(s: str, size: float) -> float:
    """Approximate width of Helvetica text; ^{} and _{} count at reduced size."""
    narrow, wide, total, scale, i = set("iljtfrI.,:;'|()[]/ -"), set("mwMW%"), 0.0, 1.0, 0
    while i < len(s):
        if s[i] in "^_" and s[i + 1 : i + 2] == "{":
            scale, i = 0.72, i + 2
            continue
        if s[i] == "}":
            scale, i = 1.0, i + 1
            continue
        total += scale * (0.30 if s[i] in narrow else 0.86 if s[i] in wide else 0.70 if s[i].isupper() else 0.55)
        i += 1
    return total * size


# --------------------------------------------------------------------------------------------------------
# Drawing
# --------------------------------------------------------------------------------------------------------


class Figure:
    def __init__(self, height: float) -> None:
        self.height = height
        self.items: List[str] = []

    def add(self, item: str) -> None:
        self.items.append(item)

    def text(self, x: float, y: float, s: str, size: float = LABEL, anchor: str = "start", weight: str = "",
             fill: str = INK, rotate: bool = False, italic: bool = False) -> None:
        """`^{}` and `_{}` raise and lower text.  dy is used because not every viewer knows baseline-shift."""
        out, i, shift = "", 0, 0.0
        while i < len(s):
            if s[i] in "^_" and s[i + 1 : i + 2] == "{":
                end = s.index("}", i)
                dy = -0.36 * size if s[i] == "^" else 0.18 * size
                out += f'<tspan dy="{dy - shift:.2f}" font-size="{0.72 * size:.2f}">{escape(s[i + 2 : end])}</tspan>'
                shift, i = dy, end + 1
                continue
            j = i
            while j < len(s) and not (s[j] in "^_" and s[j + 1 : j + 2] == "{"):
                j += 1
            part = escape(s[i:j])
            out += f'<tspan dy="{-shift:.2f}">{part}</tspan>' if shift else part
            shift, i = 0.0, j
        attrs = f'x="{x:.2f}" y="{y:.2f}" font-size="{size:g}" fill="{fill}"'
        if anchor != "start":
            attrs += f' text-anchor="{anchor}"'
        if weight:
            attrs += f' font-weight="{weight}"'
        if italic:
            attrs += ' font-style="italic"'
        if rotate:
            attrs += f' transform="rotate(-90 {x:.2f} {y:.2f})"'
        self.add(f"<text {attrs}>{out}</text>")

    def line(self, x1: float, y1: float, x2: float, y2: float, color: str = INK, width: float = 0.6, dash: str = "") -> None:
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" stroke="{color}" stroke-width="{width:g}"{d}/>')

    def polyline(self, pts: Sequence[Tuple[float, float]], color: str, width: float = 1.3, dash: str = "") -> None:
        d = f' stroke-dasharray="{dash}"' if dash else ""
        p = " ".join(f"{x:.2f},{y:.2f}" for x, y in pts)
        self.add(f'<polyline points="{p}" fill="none" stroke="{color}" stroke-width="{width:g}" stroke-linejoin="round"{d}/>')

    def rect(self, x: float, y: float, w: float, h: float, fill: str, stroke: str = "none", width: float = 0.8) -> None:
        self.add(f'<rect x="{x:.2f}" y="{y:.2f}" width="{max(w, 0):.2f}" height="{h:.2f}" fill="{fill}" stroke="{stroke}" stroke-width="{width:g}"/>')

    def marker(self, x: float, y: float, kind: str, color: str, filled: bool = True, r: float = 2.7) -> None:
        paint = f'fill="{color if filled else "#ffffff"}" stroke="{color}" stroke-width="1.1"'
        if kind == "circle":
            self.add(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{r:g}" {paint}/>')
            return
        shapes = {
            "square": [(-0.9, -0.9), (0.9, -0.9), (0.9, 0.9), (-0.9, 0.9)],
            "diamond": [(0, -1.3), (1.3, 0), (0, 1.3), (-1.3, 0)],
            "up": [(0, -1.2), (1.15, 0.9), (-1.15, 0.9)],
            "down": [(0, 1.2), (1.15, -0.9), (-1.15, -0.9)],
        }
        if kind == "cross":
            for sx in (-1, 1):
                self.line(x - r * 0.9, y - sx * r * 0.9, x + r * 0.9, y + sx * r * 0.9, color, 1.3)
            return
        p = " ".join(f"{x + r * a:.2f},{y + r * b:.2f}" for a, b in shapes[kind])
        self.add(f'<polygon points="{p}" {paint}/>')

    def title(self, x: float, y: float, letter: str, s: str) -> None:
        self.text(x, y, letter, TITLE + 1, weight="bold")
        self.text(x + 11, y, s, TITLE)

    def legend(self, x: float, y: float, entries: Sequence[Dict[str, Any]], gap: float = 12.0, column: bool = False) -> None:
        """Entries: label, color and any of kind, filled, dash, line, bar."""
        for e in entries:
            if e.get("bar"):
                self.rect(x + 2, y - 5.2, 9, 5.4, e["color"] if e.get("filled", True) else "#ffffff", e["color"])
            if e.get("line"):
                self.line(x, y - 2.6, x + 14, y - 2.6, e["color"], 1.3, e.get("dash", ""))
            if e.get("kind"):
                self.marker(x + 7, y - 2.6, e["kind"], e["color"], e.get("filled", True))
            self.text(x + 17, y, e["label"], TICK)
            if column:
                y += 9.5
            else:
                x += 17 + text_width(e["label"], TICK) + gap

    def write(self, path: Path, title: str, desc: str) -> None:
        body = "\n".join(self.items)
        path.write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH / 72:g}in" height="{self.height / 72:.4f}in" '
            f'viewBox="0 0 {WIDTH:g} {self.height:g}" role="img" aria-labelledby="t d" font-family="{FONT}">\n'
            f'<title id="t">{escape(title)}</title>\n<desc id="d">{escape(desc)}</desc>\n'
            f'<rect width="{WIDTH:g}" height="{self.height:g}" fill="#ffffff"/>\n{body}\n</svg>\n',
            encoding="utf-8",
        )


class Axes:
    def __init__(self, fig: Figure, x: float, y: float, w: float, h: float, xlim: Tuple[float, float],
                 ylim: Tuple[float, float], xlog: bool = False, ylog: bool = False) -> None:
        self.f, self.x, self.y, self.w, self.h, self.xlog, self.ylog = fig, x, y, w, h, xlog, ylog
        self.xl = tuple(map(math.log10, xlim)) if xlog else xlim
        self.yl = tuple(map(math.log10, ylim)) if ylog else ylim

    def px(self, v: float) -> float:
        v = math.log10(v) if self.xlog else v
        return self.x + (v - self.xl[0]) / (self.xl[1] - self.xl[0]) * self.w

    def py(self, v: float) -> float:
        v = math.log10(v) if self.ylog else v
        return self.y + self.h - (v - self.yl[0]) / (self.yl[1] - self.yl[0]) * self.h

    def at(self, x: float, y: float) -> Tuple[float, float]:
        return self.px(x), self.py(y)

    def frame(self, left: bool = True) -> None:
        self.f.line(self.x, self.y + self.h, self.x + self.w, self.y + self.h, RULE, 0.7)
        if left:
            self.f.line(self.x, self.y, self.x, self.y + self.h, RULE, 0.7)

    def xticks(self, ticks: Iterable[Tuple[float, str]], label: str = "", grid: bool = True) -> None:
        for v, s in ticks:
            p = self.px(v)
            if grid:
                self.f.line(p, self.y, p, self.y + self.h, GRID, 0.5)
            self.f.line(p, self.y + self.h, p, self.y + self.h + 2.5, RULE, 0.7)
            self.f.text(p, self.y + self.h + 10, s, TICK, "middle", fill=MUTED)
        if label:
            self.f.text(self.x + self.w / 2, self.y + self.h + 21, label, LABEL, "middle")

    def yticks(self, ticks: Iterable[Tuple[float, str]], label: str = "", offset: float = 28, grid: bool = True) -> None:
        for v, s in ticks:
            p = self.py(v)
            if grid:
                self.f.line(self.x, p, self.x + self.w, p, GRID, 0.5)
            self.f.text(self.x - 4, p + 2.4, s, TICK, "end", fill=MUTED)
        if label:
            self.f.text(self.x - offset, self.y + self.h / 2, label, LABEL, "middle", rotate=True)

    def rows(self, labels: Sequence[str], size: float = TICK, fill: str = INK) -> List[float]:
        """Label horizontal rows and return their centres."""
        step = self.h / len(labels)
        ys = [self.y + step * (i + 0.5) for i in range(len(labels))]
        for y, s in zip(ys, labels):
            self.f.text(self.x - 5, y + 2.4, s, size, "end", fill=fill)
            self.f.line(self.x, y, self.x + self.w, y, GRID, 0.5)
        return ys

    def series(self, pts: Sequence[Tuple[float, float]], color: str, kind: str = "", dash: str = "", filled: bool = True,
               width: float = 1.3) -> None:
        p = [self.at(*q) for q in pts]
        self.f.polyline(p, color, width, dash)
        if kind:
            for x, y in p:
                self.f.marker(x, y, kind, color, filled)

    def xerr(self, lo: float, hi: float, y: float, color: str) -> None:
        a, b = self.px(lo), self.px(hi)
        self.f.line(a, y, b, y, color, 0.9)
        for p in (a, b):
            self.f.line(p, y - 2, p, y + 2, color, 0.9)

    def yerr(self, x: float, lo: float, hi: float, color: str) -> None:
        a, b = self.py(lo), self.py(hi)
        self.f.line(x, a, x, b, color, 0.9)
        for p in (a, b):
            self.f.line(x - 2, p, x + 2, p, color, 0.9)


def decades(lo: int, hi: int, step: int = 1) -> List[Tuple[float, str]]:
    return [(10.0 ** e, f"10^{{{e}}}") for e in range(lo, hi + 1, step)]


def percents(step: int = 25) -> List[Tuple[float, str]]:
    return [(v / 100, str(v)) for v in range(0, 101, step)]


def not_available(ax: Axes, what: str, command: str = "scripts/reproduce_paper.sh") -> None:
    ax.f.rect(ax.x, ax.y, ax.w, ax.h, "#f6f6f6", GRID)
    for i, s in enumerate((what, "not in this set of result files;", f"written by {command}")):
        ax.f.text(ax.x + ax.w / 2, ax.y + ax.h / 2 + 10 * (i - 1), s, TICK, "middle", fill=MUTED, italic=i > 0)


# --------------------------------------------------------------------------------------------------------
# Data access
# --------------------------------------------------------------------------------------------------------


class Results:
    """Reads result files and remembers which ones a figure used."""

    def __init__(self, directory: Path) -> None:
        self.directory, self.used = directory, []  # type: Path, List[str]

    def __call__(self, name: str) -> Any:
        data = self.optional(name)
        if data is None:
            raise FileNotFoundError(self.directory / name)
        return data

    def optional(self, name: str) -> Any:
        path = self.directory / name
        if not path.is_file():
            return None
        if name not in self.used:
            self.used.append(name)
        return json.loads(path.read_text(encoding="utf-8"))


def schwarzschild_precession(r_min: float, r_max: float) -> float:
    """Exact periapsis advance per orbit in radians, for turning points in units of M.

    With 1/r = (1 + e cos chi)/p, the angle is an integral of a smooth periodic function of chi, for which the
    trapezoidal rule converges exponentially.
    """
    e, p, n = (r_max - r_min) / (r_max + r_min), 2 * r_max * r_min / (r_max + r_min), 256
    total = math.fsum((1 - (6 + 2 * e * math.cos(2 * math.pi * k / n)) / p) ** -0.5 - 1 for k in range(n))
    return 2 * math.pi * total / n


Caption = Dict[str, str]


# --------------------------------------------------------------------------------------------------------
# Figures
# --------------------------------------------------------------------------------------------------------


def fig1(r: Results, f: Figure) -> Caption:
    data = r("cpp_physics_benchmarks.json")["symplectic_ablation"]
    methods = {m["name"]: m for m in data["methods"]}
    style = [
        ("explicit_euler", "explicit Euler", PURPLE, "up", "1.5 2"),
        ("stormer_verlet", "Störmer–Verlet", ORANGE, "square", ""),
        ("rk4", "classical RK4", GREEN, "diamond", "5 2.5"),
        ("yoshida4", "Yoshida, 4th order", BLUE, "circle", ""),
    ]
    f.title(6, 14, "a", "Largest energy error during the run")
    ax = Axes(f, 50, 24, 262, 182, (0.0042, 0.075), (1e-12, 1e3), True, True)
    ax.yticks(decades(-12, 3, 3), "max |H(t) − H(0)|", 32)
    ax.xticks([(v, f"{v:g}") for v in (0.005, 0.01, 0.02, 0.04)], "step size Δt")
    ax.frame()
    for name, label, color, kind, dash in style:
        runs = sorted(methods[name]["runs"], key=lambda q: q["dt"])
        ax.series([(q["dt"], q["max_energy_drift"]) for q in runs], color, kind, dash)
        x, y = ax.at(runs[-1]["dt"], runs[-1]["max_energy_drift"])
        f.text(x + 6, y - 1, label, TICK)
        f.text(x + 6, y + 7, f"slope {methods[name]['empirical_convergence_order']:.2f}", TICK, fill=MUTED)

    f.title(330, 14, "b", "Largest and final error at Δt = 0.005")
    runs = {n: min(methods[n]["runs"], key=lambda q: q["dt"]) for n in methods}
    ax = Axes(f, 384, 40, 112, 166, (1e-13, 1e2), (0, 1), True)
    f.legend(384, 30, [{"label": "largest", "color": INK, "kind": "circle"},
                       {"label": "final", "color": INK, "kind": "circle", "filled": False}])
    ys = ax.rows([s[1].replace("Yoshida, 4th order", "Yoshida 4").replace("classical ", "").replace("explicit ", "") for s in style])
    ax.xticks(decades(-12, 0, 4), "|H(t) − H(0)|")
    ax.frame()
    for y, (name, _, color, kind, _) in zip(ys, style):
        a, b = runs[name]["final_energy_drift"], runs[name]["max_energy_drift"]
        f.line(ax.px(a), y, ax.px(b), y, color, 1.0)
        f.marker(ax.px(a), y, kind, color, False)
        f.marker(ax.px(b), y, kind, color)
    y4, rk = methods["yoshida4"], methods["rk4"]
    hi = {n: max(methods[n]["runs"], key=lambda q: q["dt"]) for n in methods}
    return {
        "title": "Energy error of four time integrators on the nonlinear pendulum",
        "caption": (
            f"Nonlinear pendulum H = p²/2 + 1 − cos q from q = {data['q0']}, p = {data['p0']}, {data['steps']:,} steps for every "
            "step size, so the simulated time is proportional to Δt. (a) Largest energy error, with least-squares slopes. "
            f"Störmer–Verlet and the Yoshida composition show their design orders ({methods['stormer_verlet']['empirical_convergence_order']:.3f} "
            f"and {y4['empirical_convergence_order']:.3f}). RK4 loses energy at a rate of order Δt⁶ per step, which gives a slope near 6 "
            f"at a fixed number of steps ({rk['empirical_convergence_order']:.2f}). (b) Largest and final error at the smallest step. The error of "
            "RK4 accumulates, so its final and largest errors nearly coincide, whereas that of the symplectic methods oscillates. "
            f"At Δt = 0.04 the largest error of the Yoshida method is {hi['rk4']['max_energy_drift'] / hi['yoshida4']['max_energy_drift']:.0f} times "
            f"smaller than that of RK4; at Δt = 0.005 it is {runs['yoshida4']['max_energy_drift'] / runs['rk4']['max_energy_drift']:.1f} times "
            f"larger ({sci(runs['yoshida4']['max_energy_drift'], 3)} against {sci(runs['rk4']['max_energy_drift'], 3)}). One deterministic run per point."
        ),
        "alt": "Log-log plot of energy error against step size for Euler, Verlet, RK4 and Yoshida, and a dot plot of largest and final error.",
    }


EXPRESSIONS = {
    "distributive_factor_3var": "xy + xz", "cancel_and_factor_4var": "xy + xz + (a − a)",
    "nested_factor_3var": "xx + xy + xz", "identity_cancel_factor_4var": "(x+0)·1 − x + yz + yw",
    "implicit_2d_identity_line": "(x+0)·1 + (y·1+0)", "implicit_2d_parabola_sq": "xx − y",
    "implicit_2d_circle_sq": "xx + yy − 4", "implicit_2d_hyperbola_factor": "xy + 2x − 1",
    "implicit_2d_circle_cancel_sq": "xx + yy + (x−x) − 3", "implicit_2d_tangent_quartic": "(xx+yy−4)(xx+yy−4)",
    "implicit_2d_bilinear_saddle": "xy + xx − 1", "implicit_2d_factored_cubic": "xxy + 2xx − 1",
}


def fig2(r: Results, f: Figure) -> Caption:
    data = r("rust_and_lean_benchmarks.json")
    ab, scenes = data["ablation_1_egraph_interval_tightening"], data["ablation_2_fidget_spatial_specialization"]["scenes"]
    cases = ab["cases"]
    before, after = {"label": "as written", "color": ORANGE, "kind": "circle", "filled": False}, {"label": "simplified", "color": BLUE, "kind": "circle"}

    def dumbbell(ax: Axes, y: float, a: float, b: float) -> None:
        f.line(ax.px(a), y, ax.px(b), y, GREY, 1.0)
        f.marker(ax.px(a), y, "circle", ORANGE, False, 3.4 if a == b else 2.7)
        f.marker(ax.px(b), y, "circle", BLUE, True, 2.0 if a == b else 2.7)

    f.title(6, 14, "a", "Interval width on a box")
    f.legend(80, 26, [before, after], 8)
    ax = Axes(f, 92, 32, 96, 172, (6, 400), (0, 1), True)
    ys = ax.rows([EXPRESSIONS.get(c["name"], c["name"]) for c in cases], 6.5)
    ax.xticks([(10, "10"), (30, "30"), (100, "100"), (300, "300")], "width of the enclosure")
    ax.frame()
    for y, c in zip(ys, cases):
        dumbbell(ax, y, c["orig_box_width"], c["opt_box_width"])

    curves = [c for c in cases if c["is_implicit_2d"]]
    f.title(200, 14, "b", "Quadtree tiles evaluated")
    ax = Axes(f, 286, 32, 88, 172, (0, 2700), (0, 1))
    ys = ax.rows([EXPRESSIONS.get(c["name"], c["name"]) for c in curves], 6.5)
    ax.xticks([(0, "0"), (1000, "1000"), (2000, "2000")], "interval evaluations")
    ax.frame()
    for y, c in zip(ys, curves):
        dumbbell(ax, y, c["orig_interval_evals"], c["opt_interval_evals"])

    f.title(386, 14, "c", "Tape length in a scene")
    ax = Axes(f, 414, 32, 82, 172, (3.2, 40), (0, 140), True)
    ax.yticks([(v, str(v)) for v in range(0, 141, 20)], "instructions", 20)
    ax.xticks([(s["num_primitives"], str(s["num_primitives"])) for s in scenes], "circles in the union")
    ax.frame()
    ax.series([(s["num_primitives"], s["full_tape_len"]) for s in scenes], ORANGE, "circle", "", False)
    ax.series([(s["num_primitives"], s["avg_leaf_tape_len"]) for s in scenes], BLUE, "circle")
    f.text(ax.px(16) - 5, ax.py(scenes[2]["full_tape_len"]) - 3, "whole scene", TICK, "end")
    f.text(ax.px(11.5), ax.py(20), "mean per leaf", TICK, "middle")
    s, last = ab["summary"], scenes[-1]
    sample = s.get("random_sample")
    extra = (
        f" Of {sample['expressions']} expressions drawn from the dataset generator, {sample['certificates_with_steps']} were rewritten and "
        f"{sample['lean_accepted']} of those certificates were accepted." if sample else ""
    )
    return {
        "title": "Effect of e-graph simplification on interval bounds, and of tape specialization on program length",
        "caption": (
            f"(a) Width of the interval enclosure on a fixed box for {s['total_expressions']} hand-picked expressions, before and after simplification, and "
            f"(b) number of interval evaluations of the quadtree plotter for the {len(curves)} of them that define plane curves (depth {s['quadtree_max_depth']}): "
            f"{s['implicit_2d_total_orig_interval_evals']:,} in total before and {s['implicit_2d_total_opt_interval_evals']:,} after "
            f"(−{s['implicit_2d_interval_eval_reduction_pct']:.1f} %). Coincident markers mean no change. The Lean checker accepted the certificates of "
            f"{s['lean_verified_count']} of {s['total_expressions']} rewrites.{extra} A certificate states equality in exact arithmetic; simplification does not always "
            f"narrow an enclosure. (c) Instructions of the compiled union of circles and mean number left after dropping inactive min/max branches in a quadtree leaf: "
            f"{last['full_tape_len']} and {last['avg_leaf_tape_len']:.1f} for {last['num_primitives']} circles (−{last['tape_len_reduction_pct']:.1f} %)."
        ),
        "alt": "Dot plots of enclosure width and tile count before and after simplification for each expression, and tape length against number of circles.",
    }


def fig3(r: Results, f: Figure) -> Caption:
    physics, wave = r("cpp_physics_benchmarks.json"), r("wave15_formal_gr_sharding_bench.json")
    orbits = [(o["r_perihelion_M"], o["r_aphelion_M"], o["mean_precession_rad"], o["einstein_1pn_rad"])
              for o in wave["schwarzschild_multi_orbit_precession"].values()]
    strong = physics["schwarzschild_gr_geodesics"]["perihelion_strong_field"]
    pn = strong["einstein_1pn_rad"] if "einstein_1pn_rad" in strong else strong["einstein_weak_approx_rad"]  # name up to v0.7.0
    orbits.append((strong["r_perihelion_M"], strong["r_aphelion_M"], strong["measured_precession_rad"], pn))
    orbits.sort(key=lambda o: -o[0])

    f.title(6, 14, "a", "Periapsis advance, relative to the exact integral")
    f.legend(68, 27, [{"label": "numerical integration", "color": BLUE, "kind": "circle"},
                      {"label": "1PN formula", "color": ORANGE, "kind": "diamond", "filled": False}])
    ax = Axes(f, 68, 34, 172, 84, (1e-13, 1e1), (0, 1), True)
    ys = ax.rows([f"{a:g}–{b:g} M" for a, b, *_ in orbits])
    ax.xticks(decades(-12, 0, 3), "relative deviation")
    ax.frame()
    gaps, errors = [], []
    for y, (a, b, measured, pn) in zip(ys, orbits):
        exact = schwarzschild_precession(a, b)
        # The result files hold 12 significant digits, so a smaller deviation is not resolved.
        errors.append(max(abs(measured / exact - 1), 5e-13))
        gaps.append(1 - pn / exact)
        f.marker(ax.px(errors[-1]), y, "circle", BLUE)
        f.marker(ax.px(gaps[-1]), y, "diamond", ORANGE, False)
        f.text(ax.px(gaps[-1]) - 6, y - 3, f"{100 * gaps[-1]:.1f} %", TICK, "end")

    f.title(262, 14, "b", "Shapiro delay")
    shapiro = wave["shapiro_gravitational_time_delay"]
    rays = shapiro["rays"]
    pn_key = "analytic_shapiro_1pn_finite_R_M" if "analytic_shapiro_1pn_finite_R_M" in rays[0] else "analytic_shapiro_1pn_M"
    f.legend(296, 27, [{"label": "numerical integration", "color": BLUE, "kind": "circle", "line": True},
                       {"label": "1PN formula", "color": ORANGE, "kind": "diamond", "filled": False, "line": True, "dash": "5 2.5"}])
    ax = Axes(f, 296, 34, 200, 84, (21, 120), (10, 19), True)
    ax.yticks([(v, str(v)) for v in (10, 12, 14, 16, 18)], "excess time / M", 22)
    ax.xticks([(q["impact_parameter_M"], f"{q['impact_parameter_M']:g}") for q in rays], "impact parameter b / M")
    ax.frame()
    ax.series([(q["impact_parameter_M"], q[pn_key]) for q in rays], ORANGE, "diamond", "5 2.5", False)
    ax.series([(q["impact_parameter_M"], q["measured_excess_delay_M"]) for q in rays], BLUE, "circle")

    hh = wave.get("henon_heiles_finite_time_lyapunov")
    f.title(6, 166, "c", "Hénon–Heiles: finite-time Lyapunov exponent")
    f.title(330, 166, "d", "Block averages, E = 1/6")
    ax = Axes(f, 50, 176, 250, 112, (80, 4.5e4), (1e-4, 1), True, True)
    bx = Axes(f, 366, 176, 130, 112, (0.10, 0.15), (0, 1))
    if hh is None:
        not_available(ax, "Exponents at increasing times")
        not_available(bx, "Block averages")
        text_c = "(c, d) The finite-time Lyapunov exponents of the Hénon–Heiles system are not part of this set of result files."
    else:
        regular, chaotic = hh["orbits"][0], hh["orbits"][1:]
        ax.yticks(decades(-4, 0), "ln ‖M_{T}‖ / T", 28)
        ax.xticks([(1e2, "10^{2}"), (1e3, "10^{3}"), (1e4, "10^{4}")], "integration time T")
        ax.frame()
        scale = regular["lambda_T"][0] * regular["T"][0] / math.log(regular["T"][0])
        ax.series([(t, scale * math.log(t) / t) for t in (100, 200, 500, 1000, 3000, 10000, 30000)], RULE, "", "2 2", width=0.9)
        for o in chaotic:
            ax.series(list(zip(o["T"], o["lambda_T"])), ORANGE, "square", "", False, 0.9)
        ax.series(list(zip(regular["T"], regular["lambda_T"])), BLUE, "circle")
        f.text(ax.px(1200), ax.py(0.32), "five orbits at E = 1/6", TICK, "middle")
        f.text(ax.px(1500), ax.py(0.0075), "one orbit at E = 1/12", TICK)
        f.text(ax.px(650), ax.py(0.0011), "∝ ln T / T", TICK, fill=MUTED)
        ys = bx.rows([f"orbit {o['name'].split('_')[-1]}" for o in chaotic])
        bx.xticks([(v, f"{v:.2f}") for v in (0.10, 0.12, 0.14)], "exponent (mean ± standard error)")
        bx.frame()
        for y, o in zip(ys, chaotic):
            m, s = o["block_mean"], o["block_standard_error"]
            bx.xerr(m - s, m + s, y, ORANGE)
            f.marker(bx.px(m), y, "square", ORANGE, False)
        means = [o["block_mean"] for o in chaotic]
        text_c = (
            f"(c) Logarithmic growth rate of the tangent map M_T of the Hénon–Heiles system. For the regular orbit it falls roughly like ln T / T, as expected for a "
            f"zero exponent ({regular['lambda_T'][-1]:.2g} at T = {regular['T'][-1]:,}), so a ratio between the two energies at one time has no meaning. "
            f"(d) Mean and standard error over {chaotic[0]['blocks']} blocks for the five orbits at E = 1/6: {min(means):.3f} to {max(means):.3f}."
        )
    exact_note = ""
    if "abs_error_vs_exact_M" in rays[0]:
        exact_note = f" The integration agrees with the exact integral to {sci(max(q['abs_error_vs_exact_M'] for q in rays))} M."
    return {
        "title": "Schwarzschild orbits and light rays compared with exact integrals, and Hénon–Heiles dynamics",
        "caption": (
            "(a) Periapsis advance per orbit for bound orbits with the given turning points: deviation of the numerical integration and of the first post-Newtonian (1PN) "
            f"formula from the exact integral. The integrator agrees to {sci(max(errors), 1)} or better; {', '.join(f'{100 * g:.1f} %' for g in gaps)} are the truncation errors of "
            "the 1PN formula and say nothing about the integrator. The result files hold 12 digits, which limits the smallest resolvable deviation. "
            f"(b) Coordinate time of a light ray between areal radii √(R² + b²) with R = {shapiro['half_baseline_R_M']:g} M, minus 2R.{exact_note} {text_c}"
        ),
        "alt": "Dot plot of precession deviations, Shapiro delay against impact parameter, Lyapunov exponent against time, and block averages with error bars.",
    }


def fig4(r: Results, f: Figure) -> Caption:
    data = r("implicate_ablation.json")
    g, t = data["grammar_masking_ablation"], data["tokenizer_ablation"]
    f.title(6, 14, "a", "Sequences drawn from random logits")
    ax = Axes(f, 40, 38, 140, 126, (0, len(g["by_temperature"])), (0, 1.0))
    f.legend(30, 27, [{"label": "with mask", "color": BLUE, "kind": "circle"},
                      {"label": "without mask", "color": ORANGE, "kind": "square", "filled": False}], 8)
    ax.yticks(percents(), "grammatically valid / %", 24)
    ax.frame()
    for i, row in enumerate(g["by_temperature"]):
        n = row["num_sequences"]
        f.text(ax.px(i + 0.5), ax.y + ax.h + 10, f"{row['temperature']:g}", TICK, "middle", fill=MUTED)
        for dx, key, color, kind, filled in ((-5, "masked", BLUE, "circle", True), (5, "unmasked", ORANGE, "square", False)):
            k = round(row[f"{key}_syntax_validity_pct"] * n / 100)
            x = ax.px(i + 0.5) + dx
            ax.yerr(x, *wilson(k, n), color)
            f.marker(x, ax.py(k / n), kind, color, filled)
    f.text(ax.x + ax.w / 2, ax.y + ax.h + 21, "sampling temperature", LABEL, "middle")

    f.title(196, 14, "b", "Depth of the masked samples")
    hist = {int(k): v for k, v in g["masked_ast_depth_summary"]["histogram"].items()}
    total = sum(hist.values())
    ax = Axes(f, 230, 38, 100, 126, (0.4, max(hist) + 0.6), (0, 1.0))
    ax.yticks(percents(), "share of samples / %", 24)
    for d in sorted(hist):
        y = ax.py(hist[d] / total)
        f.rect(ax.px(d) - 5.5, y, 11, ax.y + ax.h - y, BLUE)
        f.text(ax.px(d), y - 3, f"{100 * hist[d] / total:.0f}" if hist[d] / total >= 0.01 else "<1", TICK, "middle")
    ax.xticks([(d, str(d)) for d in sorted(hist)], "expression depth", grid=False)
    ax.frame()

    f.title(346, 14, "c", "Length of an expression")
    ax = Axes(f, 400, 38, 96, 126, (0, 80), (0, 1))
    rows = [("prefix tokens", t["cartesian_body_tokens"], BLUE, True), ("characters", t["char_level_tokens"], ORANGE, False)]
    ys = ax.rows([q[0] for q in rows])
    ax.xticks([(v, str(v)) for v in (0, 20, 40, 60, 80)], "tokens per expression")
    ax.frame()
    for y, (_, s, color, filled) in zip(ys, rows):
        f.line(ax.px(s["median"]), y, ax.px(s["max"]), y, color, 0.9)
        f.rect(ax.px(s["median"]), y - 4, ax.px(s["p95"]) - ax.px(s["median"]), 8, color if filled else "#ffffff", color)
        f.line(ax.px(s["max"]), y - 3, ax.px(s["max"]), y + 3, color, 0.9)
        f.marker(ax.px(s["mean"]), y - 11, "down", color, filled, 2.4)
    s = g["masked_ast_depth_summary"]
    p = t["scientific_float_precision_1e-5_to_1e5"]
    return {
        "title": "Grammar mask and tokenizer, without a trained model",
        "caption": (
            f"(a) Share of grammatically valid sequences when tokens are drawn from random logits, with and without the grammar mask "
            f"({g['by_temperature'][0]['num_sequences']} sequences per point, 95 % Wilson intervals): {g['overall_masked_syntax_validity_pct']:g} % against "
            f"{g['overall_unmasked_syntax_validity_pct']:g} % overall. Validity is a property of the mask and says nothing about a model. (b) The valid samples are "
            f"mostly trivial: mean depth {s['mean']:.2f}, median {s['median']:g}, largest {s['max']}. (c) Tokens per expression for {t['num_expressions']} generated "
            f"expressions with the {t['vocab_size']}-token vocabulary and with one token per character: the bar runs from the median to the 95th percentile, the line to the maximum, "
            f"and the triangle marks the mean ({t['cartesian_body_tokens']['mean']:.1f} against {t['char_level_tokens']['mean']:.1f}; ratio of totals "
            f"{t['compression_ratio_char_over_cartesian']['overall_total_ratio']:.2f}). Constants are stored with three significant digits "
            f"(largest relative error {sci(p['max_rel_error'])})."
        ),
        "alt": "Validity with and without the mask by temperature, histogram of expression depth, and token counts per expression.",
    }


SYSTEMS = [
    ("harmonic_oscillator", "harmonic oscillator"), ("nonlinear_pendulum", "pendulum"), ("anharmonic_oscillator", "anharmonic oscillator"),
    ("pde_burgers", "Burgers"), ("pde_wave", "wave"), ("pde_heat", "heat"),
    ("implicit_2d", "plane curves"), ("symbolic_diff", "derivatives"), ("explicit_1d", "functions"),
]


def fig5(r: Results, f: Figure) -> Caption:
    runs = [
        ("l4_training_snapshot.json", "20k records, 35M", PURPLE, "1.5 2", "circle"),
        ("l4_v1_200k_snapshot.json", "200k, 35M", ORANGE, "5 2.5", "square"),
        ("l4_v2_300k_snapshot.json", "300k, 35M", GREEN, "8 2 2 2", "diamond"),
        ("l4_physics_45m_snapshot.json", "200k mostly physics, 46M", BLUE, "", "up"),
    ]
    f.title(6, 14, "a", "Loss on the random validation split")
    ax = Axes(f, 42, 64, 176, 138, (0, 31000), (0.2, 2.0), False, True)
    ax.yticks([(v, f"{v:g}") for v in (0.2, 0.3, 0.5, 1.0, 2.0)], "cross-entropy per token", 26)
    ax.xticks([(v, f"{v // 1000}") for v in (0, 10000, 20000, 30000)], "training steps / 1000")
    ax.frame()
    best = []
    for i, (name, label, color, dash, marker) in enumerate(runs):
        snap = r(name)
        # Some runs were not logged throughout.  Only consecutive evaluations are joined.
        logged = [(h["step"], h["val_loss"]) for h in snap["history"]]
        part, alone, joined = logged[:1], False, False
        for a, b in zip(logged, logged[1:] + [(math.inf, 0.0)]):
            if b[0] - a[0] <= 1000:
                part.append(b)
                continue
            if len(part) > 1:
                ax.series(part, color, "", dash)
                joined = True
            else:
                f.marker(*ax.at(*part[0]), marker, color, False)
                alone = True
            part = [b]
        best.append((label, snap["latest_run_state"]["best_val_loss"], snap["latest_run_state"]["last_metrics"]["val_loss"]))
        f.legend(42, 26 + 9.5 * i, [{"label": label + " parameters", "color": color, "line": joined, "dash": dash,
                                        "kind": marker if alone else "", "filled": False}])

    report = r("l4_physics_45m_eval_report.json")["physics_and_math_beam_eval"]
    base = r.optional("l4_physics_45m_baselines.json")
    f.title(232, 14, "b", "46M physics model: token overlap and exact matches")
    entries = [{"label": "model", "color": BLUE, "kind": "circle"}]
    if base:
        entries += [{"label": "one constant answer per system", "color": ORANGE, "kind": "diamond", "filled": False},
                    {"label": "nearest record", "color": GREEN, "kind": "up", "filled": False}]
    f.legend(236, 27, entries, 6)
    ax = Axes(f, 312, 58, 104, 144, (0, 1), (0, 1))
    ys = ax.rows([label for _, label in SYSTEMS])
    ax.xticks(percents(), "token overlap / %")
    ax.frame()
    heads = [(433, "model"), (461, "constant"), (490, "nearest")] if base else [(446, "model")]
    f.text(461 if base else 446, 43, "exact matches", TICK, "middle")
    for x, s in heads:
        f.text(x, 53, s, TICK, "middle", fill=MUTED)
    totals = [0, 0, 0]
    for y, (key, _) in zip(ys, SYSTEMS):
        m = report["by_system"][key]
        n = m["num_samples"]
        counts = [round(m["exact_match_rate"] * n)]
        if base:
            c, nn = (base["by_system"][key][k] for k in ("constant_guess_per_system", "nearest_neighbour"))
            counts += [c["exact_match_count"], nn["exact_match_count"]]
            f.marker(ax.px(nn["token_overlap_accuracy"]), y, "up", GREEN, False)
            f.marker(ax.px(c["token_overlap_accuracy"]), y, "diamond", ORANGE, False, 3.4)
        f.marker(ax.px(m["token_overlap_accuracy"]), y, "circle", BLUE, True, 2.2)
        for i, (k, (x, _)) in enumerate(zip(counts, heads)):
            f.text(x, y + 2.4, f"{k}/{n}", TICK, "middle")
            totals[i] += k
    physics = [k for k, _ in SYSTEMS[:6]]
    exact48 = sum(round(report["by_system"][k]["exact_match_rate"] * report["by_system"][k]["num_samples"]) for k in physics)
    lo, hi = wilson(totals[0], report["num_samples"])
    text = (
        f"(b) Published beam-search evaluation of the 46M-parameter model on {report['num_samples']} records. Token overlap counts equal tokens at equal positions, including the start and task tokens, which are given; "
        f"it is {100 * report['token_overlap_accuracy']:.1f} % overall although only {totals[0]} of {report['num_samples']} expressions are exact "
        f"(95 % interval {100 * lo:.1f} to {100 * hi:.1f} %), and {exact48 or 'none'} of the 48 physical laws. "
    )
    if base:
        rec, whole = base["records"], base["overall_66"]

        def on_all(method: str) -> str:
            return f"{100 * whole[method]['token_overlap_accuracy']:.1f} %"

        def on_physics(values: Callable[[str], Dict[str, Any]]) -> str:
            return f"{100 * sum(values(k)['token_overlap_accuracy'] for k in physics) / len(physics):.1f} %"

        beaten = [label for k, label in SYSTEMS if report["by_system"][k]["token_overlap_accuracy"] <= base["by_system"][k]["constant_guess_per_system"]["token_overlap_accuracy"]]
        text += (
            f"Without any network, one constant answer per system reaches {on_all('constant_guess_per_system')} on the same records and the target of the closest of "
            f"{base['baseline_training_records']:,} training records {on_all('nearest_neighbour')}, with {whole['constant_guess_per_system']['exact_match_count']} and {whole['nearest_neighbour']['exact_match_count']} exact matches. "
            f"The difference lies mainly in the functions, curves and derivatives: averaged over the six physical systems the overlap is {on_physics(lambda k: report['by_system'][k])} for the model, "
            f"{on_physics(lambda k: base['by_system'][k]['constant_guess_per_system'])} for the constant answer and {on_physics(lambda k: base['by_system'][k]['nearest_neighbour'])} for the closest record"
            + (f", and the model does not exceed the constant answer for: {', '.join(beaten)}. " if beaten else ". ")
        )
        text += (
            f"The evaluation was not held out: {rec['in_training_split']} of the {rec['num_samples']} records belong to the training split, where the model and the nearest-record baseline may both have met them, "
            f"and the targets of {rec['target_occurs_in_training']} occur there. "
        )
    else:
        text += "The baselines without a network are not part of this set of result files (scripts/reproduce_paper.sh --with-models writes them). "
    text += "For every wave record and for heat with a diffusivity of at least 0.25, records with different coefficients have identical inputs, so the coefficient cannot be inferred from the input."
    return {
        "title": "Training of four models and the published evaluation of the physics model",
        "caption": (
            "(a) Validation loss of four training runs on an NVIDIA L4 GPU; one run each, so no spread is shown. The validation records are a random 10 % of each corpus, and many share their "
            "target with a training record, so the curves compare fits to four different corpora and not generalization. "
            "Only consecutive logged evaluations are joined; single markers are isolated evaluations (the 200k run was not logged between steps 13,500 and 25,000, and of the 300k run only the last evaluation is recorded). Lowest and last values: "
            + "; ".join(f"{label}: {b:.3f} and {last:.3f}" for label, b, last in best) + ". " + text
        ),
        "alt": "Validation loss against training steps for four runs, and token overlap with exact-match counts by system for the model and two baselines without a network.",
    }


def fig6(r: Results, f: Figure) -> Caption:
    models = [("v0", "v0"), ("v1", "v1"), ("v2", "v2"), ("physics-45m", "physics")]
    f.title(6, 14, "a", "Released models on held-out records: law recovered")
    kinds = [("model", "network", BLUE, "circle", True), ("model_selected", "network, selected", BLUE, "circle", False),
             ("closed_list", "closed list", INK, "diamond", True), ("nearest_of_all", "nearest record", GREEN, "up", False)]
    f.legend(8, 27, [{"label": m[1], "color": m[2], "kind": m[3], "filled": m[4]} for m in kinds[:2]], 10)
    f.legend(8, 36.5, [{"label": m[1], "color": m[2], "kind": m[3], "filled": m[4]} for m in kinds[2:]], 10)
    ax = Axes(f, 40, 56, 172, 138, (0.7, 1), (0, 1))
    ys = ax.rows([label for _, label in models])
    ax.xticks([(v / 100, str(v)) for v in range(70, 101, 10)], "share of records / %, axis from 70")
    ax.frame()
    parts, unknown = [], 0
    for y, (name, _) in zip(ys, models):
        m = r("released_models_heldout.json")["models"][name]
        known = m["skeleton_in_training"]["target_not_in_training"]["overall"]
        unknown += known["n"] - known["count"]
        scores = [m["results"]["target_not_in_training"][key]["overall"]["recovered"] for key, *_rest in kinds]
        for j, (q, (_, _, color, kind, filled)) in enumerate(zip(scores, kinds)):
            yy = y + (j - 1.5) * 7
            ax.xerr(max(q["ci95"][0], ax.xl[0]), q["ci95"][1], yy, color)
            f.marker(ax.px(q["count"] / q["n"]), yy, kind, color, filled)
        p = m["pairs"]["target_not_in_training"]["model_selected"]["closed_list"]["overall"]
        parts.append(f"{name}: {scores[0]['count']}, {scores[1]['count']}, {scores[2]['count']} and {scores[3]['count']} of {scores[0]['n']} "
                     f"(selected against list: {p['only_method']} records only by the network, {p['only_other']} only by the list)")

    f.title(226, 14, "b", "Small CPU-trained model on held-out records: law recovered")
    rep = r.optional("implicate_cpu_small_eval.json")
    ax = Axes(f, 330, 56, 166, 138, (0, 1), (0, 1))
    if rep is None:
        not_available(ax, "Held-out evaluation", "scripts/reproduce_paper.sh --with-models")
        text = "(b) The held-out evaluation is not part of this set of result files."
    else:
        methods = [("model", "network", BLUE, "circle", True), ("nearest_neighbour", "nearest record", GREEN, "up", False),
                   ("constant_guess", "constant answer", ORANGE, "diamond", False), ("sparse_regression", "sparse regression", PURPLE, "square", False)]
        f.legend(232, 27, [{"label": m[1], "color": m[2], "kind": m[3], "filled": m[4]} for m in methods[:2]], 10)
        f.legend(232, 36.5, [{"label": m[1], "color": m[2], "kind": m[3], "filled": m[4]} for m in methods[2:]], 10)
        tiers = [("test_unseen_constants", "new constants,", "known structure"), ("test_unseen_skeleton", "new structure", ""), ("test_unseen_family", "new family", "")]
        ys = ax.rows(["" for _ in tiers])
        for y, (tier, l1, l2) in zip(ys, tiers):
            f.text(ax.x - 9, y + (-2 if l2 else 2.4), l1, TICK, "end")
            if l2:
                f.text(ax.x - 9, y + 7, l2, TICK, "end")
        ax.xticks(percents(), "share of records / %")
        ax.frame()
        for y, (tier, *_rest) in zip(ys, tiers):
            for j, (m, _, color, kind, filled) in enumerate(methods):
                q = rep["results"][tier][m]["overall"]["recovered"]
                yy = y + (j - 1.5) * 8.5
                ax.xerr(*q["ci95"], yy, color)
                f.marker(ax.px(q["rate"]), yy, kind, color, filled)
        q = {t: {m[0]: rep["results"][t][m[0]]["overall"] for m in methods} for t, *_rest in tiers}
        a, b, c = (q[t[0]] for t in tiers)
        exact, counts = a["model"]["exact_canonical"], (a["model"]["recovered"], a["nearest_neighbour"]["recovered"], a["sparse_regression"]["recovered"])
        structural = sum(q["model"]["recovered"]["count"] for q in (b, c))
        text = (
            f"(b) A {rep['checkpoint']['num_parameters']:,}-parameter model trained on a CPU for {rep['checkpoint']['step']:,} steps, scored on records whose targets do not occur in training. A law counts as recovered if its structure "
            f"is correct and it fits after its constants are refitted. With new constants in known structures: network {counts[0]['count']}/{counts[0]['n']}, nearest training record {counts[1]['count']}/{counts[1]['n']}, and sparse regression over a "
            f"library that contains every generating term {counts[2]['count']}/{counts[2]['n']} (fields and trajectories only). Before refitting, {exact['count']} of {exact['n']} predictions are exact. On new structures the network recovers "
            f"{b['model']['recovered']['count']}/{b['model']['recovered']['n']} and on new families {c['model']['recovered']['count']}/{c['model']['recovered']['n']}{'' if structural else ': no structural generalization was observed'}. "
            "Bars are 95 % Wilson intervals and describe the synthetic generator only."
        )
    return {
        "title": "Held-out evaluation of the released models and of a small model, with baselines",
        "caption": (
            "(a) The four released models on records whose targets do not occur in their training data: functions, plane curves, derivatives, oscillators and pendulum. A law counts as recovered as in (b). First hypothesis of the "
            "network, the structure that an information criterion selects among five hypotheses, a closed list of all training structures fitted without a network, and the target of the nearest of all training records. "
            "An equal function with another structure, such as a sine for a shifted cosine, counts as missed. Heat, wave and Burgers records have no such score. "
            + "; ".join(parts) + ". " + ("The structure of every record occurs in training. " if not unknown else f"The structure of {unknown} records does not occur in training. ")
            + "Each model has its own corpus and records, so the rows are not a ranking. " + text
        ),
        "alt": "Dot plots with confidence intervals: recovery rates of four released models beside a closed list and the nearest training record, and recovery rates of a small model and three baselines on three held-out groups.",
    }


FAMILIES = {
    "zero_sign_change_squared": "squares (no sign change)", "cusps_and_self_intersections": "cusps, self-intersections",
    "correlated_polynomials": "correlated polynomials", "trig_and_transcendental": "trigonometric",
    "csg_min_max_composites": "min/max composites",
}


def pretty(expr: str) -> str:
    return expr.replace("^2", "²").replace("^3", "³").replace(" * ", "·").replace(" - ", " − ").replace("(x + 2) / (x + 3) − x / (x + 3)", "(x+2)/(x+3) − x/(x+3)")


def fig7(r: Results, f: Figure) -> Caption:
    wave = r("wave12_affine_ns2d_bench.json")
    ab = wave["affine_arithmetic_ablation"]
    i1k = r("wave13_community_benchmarks.json")["implicit_1k_benchmark"]
    combined = "affine_form_evals" in i1k["totals"]
    affine_label = "with affine forms"

    f.title(6, 14, "a", "Enclosure width of six expressions")
    f.legend(100, 27, [{"label": "intervals", "color": ORANGE, "kind": "circle", "filled": False}, {"label": "affine forms", "color": BLUE, "kind": "circle"}])
    boxes = ab["box_width_ablation"]
    ax = Axes(f, 100, 33, 140, 116, (0.2, 40), (0, 1), True)
    ys = ax.rows([pretty(c["expr"]) if len(c["expr"]) < 30 else {"wilkinson_correlated_cubic": "x(x−1)(x−2) − (x³−3x²)", "correlated_rational": "(x+2)/(x+3) − x/(x+3)"}.get(c["name"], c["name"]) for c in boxes], 6.5)
    ax.xticks([(v, f"{v:g}") for v in (0.3, 1, 3, 10, 30)], "width of the enclosure")
    ax.frame()
    for y, c in zip(ys, boxes):
        a, b = c["naive_ia_width"], c["affine_width"]
        f.line(ax.px(a), y, ax.px(b), y, GREY, 1.0)
        f.marker(ax.px(a), y, "circle", ORANGE, False)
        f.marker(ax.px(b), y, "circle", BLUE)

    f.title(256, 14, "b", "1,000 plane curves: change against intervals")
    f.legend(262, 27, [{"label": "enclosure evaluations", "color": ORANGE, "bar": True, "filled": False}, {"label": "undecided cells", "color": BLUE, "bar": True}])
    rows = [(FAMILIES[c["name"]], c) for c in i1k["families"]] + [("all", i1k["totals"])]
    change = [(100 * ((c["affine_evals"] + c.get("affine_form_evals", 0)) / c["naive_ia_evals"] - 1),
               100 * (c["affine_boundary_cells"] / c["naive_ia_boundary_cells"] - 1)) for _, c in rows]
    limit = 150 if max(max(p) for p in change) > 100 else 75
    ax = Axes(f, 352, 33, 142, 116, (-limit, limit), (0, 1))
    ys = ax.rows([s for s, _ in rows])
    ax.xticks([(v, f"{v:+g}".replace("-", "−") if v else "0") for v in ((-100, 0, 100) if limit == 150 else (-50, -25, 0, 25, 50))], "change / %  (positive: worse)")
    ax.frame(False)
    f.line(ax.px(0), ax.y, ax.px(0), ax.y + ax.h, RULE, 0.9)
    for y, (ev, cells) in zip(ys, change):
        for dy, v, color, filled in ((-3.9, ev, ORANGE, False), (3.9, cells, BLUE, True)):
            a, b = sorted((ax.px(0), ax.px(v)))
            f.rect(a, y + dy - 3, b - a, 6, color if filled else "#ffffff", color)
            f.text((b if v >= 0 else a) + (3 if v >= 0 else -3), y + dy + 2.3, f"{v:+.0f}".replace("-", "−") if abs(v) >= 0.5 else "0", 6.5, "start" if v >= 0 else "end")

    f.title(6, 200, "c", "Navier–Stokes solver: error against grid")
    ax = Axes(f, 50, 212, 172, 124, (13, 160), (3e-5, 3), True, True)
    ax.yticks(decades(-4, 0), "L² error of the vorticity", 28)
    ax.xticks([(n, str(n)) for n in (16, 32, 64, 128)], "grid points per side N")
    ax.frame()
    tg = wave["navier_stokes_2d_taylor_green"]
    ax.series([(g["N"], g["l2_error"]) for g in tg["grids"]], ORANGE, "square", "", False)
    f.text(ax.px(14), ax.py(1.0e-4), "Taylor–Green", TICK)
    f.text(ax.px(14), ax.py(1.0e-4) + 8, "(diffusion only)", TICK, fill=MUTED)
    adv = wave.get("navier_stokes_2d_manufactured_active_advection")
    if adv:
        ax.series(list(zip(adv["N"], adv["l2_error"])), BLUE, "circle")
        ax.series(list(zip(adv["N"], adv["l2_error_with_advection_deleted"])), GREY, "cross", "2 2")
        f.text(ax.px(70), ax.py(2.0e-2), "active advection", TICK)
        f.text(ax.px(136), ax.py(1.1), "advection deleted (control)", TICK, "end", fill=MUTED)
        text_c = (
            f"With active advection (manufactured solution) the observed orders are {adv['empirical_order'][0]:.3f} and {adv['empirical_order'][1]:.3f}; "
            "with the advection term deleted from the solver the error does not decrease, so this test does exercise it."
        )
    else:
        text_c = "No test with active advection is part of this set of result files."

    prover = r("wave12_implicate_rt_prover_bench.json")["minif2f_cartesian_lean4"]
    f.title(256, 200, "d", "Hand-written proof candidates checked by Lean")
    f.legend(262, 213, [{"label": "first candidate", "color": ORANGE, "bar": True, "filled": False}, {"label": "any of up to eight", "color": BLUE, "bar": True}])
    names = {"algebraic_egraph": "algebraic rewriting", "interval_exclusion": "interval exclusion", "symbolic_diff_ad": "differentiation", "relativity_symplectic": "relativity, symplectic"}
    ax = Axes(f, 352, 220, 142, 116, (0, 6.6), (0, 1))
    ys = ax.rows([names[k] for k in prover["by_domain"]])
    ax.xticks([(v, str(v)) for v in range(0, 7, 2)], "statements proved, of 6 each")
    ax.frame()
    for y, d in zip(ys, prover["by_domain"].values()):
        for dy, key, color, filled in ((-4.3, "pass_at_1_count", ORANGE, False), (4.3, "pass_at_8_count", BLUE, True)):
            f.rect(ax.x, y + dy - 3.2, ax.px(d[key]) - ax.x, 6.4, color if filled else "#ffffff", color)
            f.text(ax.px(d[key]) + 3, y + dy + 2.3, str(d[key]), 6.5)
    o, t, w = prover["overall"], i1k["totals"], ab["box_width_totals"]
    worse = [s for (s, _), (ev, _) in zip(rows[:-1], change) if ev > 0]
    plotter = (
        "The combined plotter evaluates intervals first and an affine form only where they do not decide, so it never visits more tiles; its additional affine evaluations are counted here"
        if combined else "These results come from the v0.7.0 plotter, which used affine forms alone"
    )
    zeros = (
        f" Of {t['verified_zeros']:,} zeros located by exactly verified sign changes, {t['verified_zeros_missed_ia'] + t['verified_zeros_missed_affine']} lay in a tile declared free of zeros."
        if "verified_zeros" in t else ""
    )
    return {
        "title": "Affine arithmetic, Navier–Stokes convergence, and replay of hand-written proofs",
        "caption": (
            f"(a) Width of interval and affine enclosures on a box for six expressions with repeated variables: {w['naive_ia_total_width']:.2f} and {w['affine_total_width']:.2f} in total. Affine forms are wider for "
            f"{', '.join(pretty(c['expr']) for c in boxes if c['affine_width'] > c['naive_ia_width'])}. (b) Change of the number of enclosure evaluations and of undecided cells when affine forms are used, for five "
            f"families of 200 curves at depth {i1k['max_depth']}. {plotter}: {t['naive_ia_evals']:,} evaluations with intervals and {t['affine_evals'] + t.get('affine_form_evals', 0):,} with affine forms. "
            f"The number of evaluations rises for: {', '.join(worse)}.{zeros} (c) L² error at t = {tg['final_time']:g}. The Taylor–Green vortex has no net advection, so it verifies diffusion only (order "
            f"{tg['empirical_order_l2_mean']:.3f}). {text_c} (d) Replay of a fixed list of hand-written candidates for {o['num_obligations']} statements: the first candidate is accepted for {o['pass_at_1_count']} and one of up to eight for "
            f"{o['pass_at_8_count']}. No model is involved, and the figure describes the list and the checker, not a prover. All {o['adversarial_probes_tested']} deliberately false inputs were refused."
        ),
        "alt": "Enclosure widths with and without affine forms, percentage change in work for five curve families, error against grid size, and accepted hand-written proofs by topic.",
    }


def fig8(r: Results, f: Figure) -> Caption:
    community = r("wave13_community_benchmarks.json")
    sweep = community.get("solver_sweep_24_settings") or community["pdebench_ood_24_regimes"]

    def rows_of(name: str) -> List[Dict[str, Any]]:
        return sweep.get(f"{name}_settings") or sweep[f"{name}_regimes"]

    f.title(6, 14, "a", "Solver error over 24 parameter settings")
    solvers = [
        ("heat equation", "L² error", rows_of("heat2d"), "rel_l2_error"), ("Klein–Gordon", "dispersion error", rows_of("klein_gordon"), "rel_disp_error"),
        ("Maxwell", "frequency error", rows_of("maxwell_yee"), "rel_freq_error"), ("Taylor–Green", "L² error", rows_of("navier_stokes_2d"), "rel_l2_error"),
    ]
    ax = Axes(f, 74, 38, 146, 140, (1e-7, 1e-2), (0, 1), True)
    ys = ax.rows(["" for _ in solvers])
    for y, (a, b, *_rest) in zip(ys, solvers):
        f.text(ax.x - 5, y - 1, a, TICK, "end")
        f.text(ax.x - 5, y + 7, b, 6.5, "end", fill=MUTED)
    ax.xticks(decades(-7, -2), "relative error")
    ax.frame()
    worst = []
    for y, (name, _, items, key) in zip(ys, solvers):
        for q in items:
            f.marker(ax.px(q[key]), y, "circle", BLUE, False)
        worst.append(f"{name} {sci(max(q[key] for q in items))}")

    feynman = r("wave13_feynman_prover_workstation.json")["ai_feynman_30"]
    sr = r("closed_loop_eval.json")
    f.title(236, 14, "b", "Constant refinement, true structure given")
    ax = Axes(f, 290, 38, 206, 60, (1e-17, 10), (0, 1), True)
    f.legend(290, 27, [{"label": "start", "color": ORANGE, "kind": "circle", "filled": False}, {"label": "refined", "color": BLUE, "kind": "circle"}])
    clean = [q["max_rel_param_err"] for q in feynman["clean_0pct"]["equations"]]
    noisy = [q["max_rel_param_err"] for q in feynman["noisy_1pct"]["equations"]]
    start = [q["max_param_err_before"] for q in sr["problems"]]
    after = [q["max_param_err_after"] for q in sr["problems"]]
    ys = ax.rows(["SR set, 24", "Feynman, 30", "1 % noise"])
    ax.xticks(decades(-16, 0, 4), "largest error of a constant (zero drawn at 10^{−17})")
    ax.frame()
    for y, values, color, filled in ((ys[0], start, ORANGE, False), (ys[0], after, BLUE, True), (ys[1], clean, BLUE, True), (ys[2], noisy, BLUE, True)):
        for v in values:
            f.marker(ax.px(max(v, 1e-17)), y, "circle", color, filled, 2.0)

    f.title(236, 144, "c", "Feynman formulas found without the structure")
    search = r.optional("feynman_structure_search.json")
    ax = Axes(f, 290, 154, 206, 24, (0, 30), (0, 1))
    if search is None:
        ax.h = 40
        not_available(ax, "Structure search")
        text = "(c) The structure search is not part of this set of result files."
    else:
        ys = ax.rows(["no noise", "1 % noise"])
        ax.xticks([(v, str(v)) for v in (0, 10, 20, 30)], "formulas, of 30")
        ax.frame()
        found = []
        for y, key in zip(ys, ("clean_0pct", "noisy_1pct")):
            k, n = search[key]["found_count"], search[key]["num_equations"]
            lo, hi = wilson(k, n)
            f.rect(ax.x, y - 3.2, ax.px(k) - ax.x, 6.4, "#ffffff", BLUE)
            ax.xerr(lo * n, hi * n, y, INK)
            found.append(f"{k} of {n}")
        text = (
            f"(c) Formulas found by an enumerative search over expressions, without a network and without the structure: {found[0]} from noise-free data and {found[1]} at 1 % noise "
            "(95 % Wilson intervals). The searched family was designed with these formulas in view."
        )
    o, c, n = sr["overall"], feynman["clean_0pct"], feynman["noisy_1pct"]
    return {
        "title": "Solver parameter sweep, constant refinement from the true structure, and structure search",
        "caption": (
            "(a) Error of the in-house solvers against analytic eigenmodes, six settings each; no external data, baseline or learned model is involved. Largest values: "
            f"{'; '.join(worst)}. The advection term of the Taylor–Green vortex is zero, so those settings verify diffusion only. (b) Constant refinement starting from the true structure with "
            f"every constant moved by {100 * feynman['perturbation_scale']:.0f} %: {o['exact_recovery_count']} of {o['num_problems']} problems of the SR set and {c['recovered_count']} of {c['num_equations']} Feynman formulas "
            f"({n['recovered_count']} of {n['num_equations']} with 1 % noise) converge back. Errors are absolute for the SR set and relative for the Feynman formulas. This tests the least-squares solver; no structure is "
            f"discovered and no network is used. {text}"
        ),
        "alt": "Dot plots of solver errors, of errors of constants before and after refinement, and bars counting formulas found by search.",
    }


# Name in the result file, label, colour, marker, filled, dash.
PROVERS = [
    ("linear", "linear model", ORANGE, "diamond", False, "5 2.5"),
    ("neural", "network", BLUE, "circle", True, ""),
    ("freq_size", "frequency and size", GREEN, "square", False, ""),
    ("freq", "frequency", GREY, "up", False, ""),
    ("size", "goal size", GREY, "down", False, "4 2"),
    ("bfs", "breadth first", GREY, "square", True, "1.5 2"),
    ("uniform", "uniform", GREY, "cross", True, ""),
    ("neural_untrained", "untrained network", PURPLE, "up", True, "1.5 2"),
]


def spread(ys: Sequence[float], gap: float) -> List[float]:
    """Move sorted positions apart until neighbours are at least `gap` from each other."""
    out = list(ys)
    for _ in range(200):
        for i in range(len(out) - 1):
            short = gap - (out[i + 1] - out[i])
            if short > 1e-9:
                out[i], out[i + 1] = out[i] - short / 2, out[i + 1] + short / 2
    return out


def fig9(r: Results, f: Figure) -> Caption:
    data = r("prover_cpu_1m.json")
    rates, compared, gates = data["rates"], data["comparisons"], data["gates"]
    primary, external, budgets = rates["C_defs"], rates["D_tip"], ("16", "32", "64", "128", "256")

    def points(v: float) -> str:
        return "0.0" if abs(v) < 5e-4 else f"{100 * v:+.1f}".replace("-", "−")

    n = primary["256"]["neural"]["n"]
    f.title(6, 14, "a", f"{n} theorems about new functions")
    ax = Axes(f, 38, 24, 140, 296, (14.5, 270), (0, 0.72), True)
    ax.yticks([(v / 100, str(v)) for v in range(0, 71, 10)], "theorems proved / %", 24)
    ax.xticks([(int(b), b) for b in budgets], "proof steps allowed")
    ax.frame()
    for b in ("64", "256"):
        q = primary[b]["neural"]
        ax.yerr(ax.px(int(b)), q["low"], q["high"], BLUE)
    for name, _, color, kind, filled, dash in reversed(PROVERS):
        ax.series([(int(b), primary[b][name]["rate"]) for b in budgets], color, kind, dash, filled, 1.0 if color == GREY else 1.3)
    order = sorted(PROVERS, key=lambda m: -primary["256"][m[0]]["rate"])
    ends = [ax.py(primary["256"][m[0]]["rate"]) for m in order]
    for (_, label, *_rest), y, yy in zip(order, ends, spread(ends, 9.5)):
        f.line(ax.px(256) + 5, y, ax.px(256) + 13, yy, GREY, 0.5)
        f.text(ax.px(256) + 15, yy + 2.4, label, TICK)

    f.title(272, 14, "b", "Network minus comparison, same theorems")
    at256, at4s = compared["C_defs"]["256"], compared["C_defs"]["4s"]
    rows = [(label, at256[name], gate) for name, label, gate in (
        ("uniform", "uniform", "G3b"), ("bfs", "breadth first", "G3b"), ("size", "goal size", "G3b"), ("freq", "frequency", "G3b"),
        ("freq_size", "frequency and size", "G3b"), ("neural_goal_blind", "network, goal hidden", "G4"), ("linear", "linear model", "G5"),
    )] + [("frequency and size, 4 s", at4s["freq_size"], "G6")]
    ax = Axes(f, 354, 34, 98, 124, (-0.11, 0.31), (0, 1))
    f.text(478, 28, "gate", TICK, "middle", fill=MUTED)
    ys = ax.rows([label for label, *_ in rows])
    ax.xticks([(v / 100, f"{v:+d}".replace("-", "−") if v else "0") for v in (-10, 0, 10, 20, 30)], "difference / percentage points")
    ax.frame(False)
    f.line(ax.px(0), ax.y, ax.px(0), ax.y + ax.h, INK, 0.8)
    for y, (_, c, gate) in zip(ys, rows):
        passed = gates[gate]["passed"]
        ax.xerr(c["low"], c["high"], y, BLUE)
        f.marker(ax.px(c["difference"]), y, "circle", BLUE, passed)
        f.text(478, y + 2.4, f"{gate} {'passed' if passed else 'failed'}", TICK, "middle", weight="" if passed else "bold")

    m = external["256"]["neural"]["n"]
    f.title(272, 204, "c", f"{m} external problems (TIP)")
    ax = Axes(f, 354, 214, 142, 106, (0, 1), (0, 1))
    shown = [("neural", "network", "256"), ("neural_goal_blind", "network, goal hidden", "256"), ("linear", "linear model", "256"), ("freq_size", "frequency and size", "256"),
             ("freq", "frequency", "256"), ("size", "goal size", "256"), ("bfs", "breadth first", "256"), ("uniform", "uniform", "256"), ("ind_grind", "ind_grind (Lean), 4 s", "4s")]
    style = {name: (color, kind, filled) for name, _, color, kind, filled, _ in PROVERS} | {"neural_goal_blind": (BLUE, "circle", False), "ind_grind": (INK, "diamond", True)}
    ys = ax.rows([label for _, label, _ in shown])
    ax.xticks(percents(), "problems proved / %, 256 steps or 4 s")
    ax.frame()
    for y, (name, _, budget) in zip(ys, shown):
        q = external[budget][name]
        color, kind, filled = style[name]
        ax.xerr(q["low"], q["high"], y, color)
        f.marker(ax.px(q["rate"]), y, kind, color, filled)

    def share(tier: Dict[str, Any], budget: str, name: str) -> str:
        return f"{100 * tier[budget][name]['rate']:.1f} %"

    def interval(c: Dict[str, Any]) -> str:
        return f"{points(c['difference'])} points, {100 * c['level']:g} % interval {points(c['low'])} to {points(c['high'])}"

    def names(passed: bool) -> str:
        return ", ".join(g for g, v in gates.items() if v["passed"] is passed)

    return {
        "title": "Inductive prover: theorems proved, paired differences with the gates, and external problems",
        "caption": (
            f"(a) Share of the {n} primary theorems, about functions that do not occur in training, proved within a number of proof steps. The network is the mean of {data['training_seeds']} trainings; its bars are 95 % Wilson "
            f"intervals that allow for the two theorems of each theory, and those of the other methods are about as wide. At 64 and 256 steps: network {share(primary, '64', 'neural')} and {share(primary, '256', 'neural')}, linear model "
            f"{share(primary, '64', 'linear')} and {share(primary, '256', 'linear')}, frequency and size {share(primary, '64', 'freq_size')} and {share(primary, '256', 'freq_size')}. "
            f"(b) Difference between the network and each comparison on the same theorems, at 256 steps and in the last row at 4 s on {at4s['freq_size']['theorems']} theorems (one training), with intervals from resampling theories "
            f"({100 * at256['freq_size']['level']:g} % for the gate G3b, 95 % otherwise). A gate is passed if the whole interval lies above zero (filled markers), G3b if this holds for all five policies. The version with the goal hidden is the first training alone. Frequency and size at 256 steps: {interval(at256['freq_size'])}; goal hidden: "
            f"{interval(at256['neural_goal_blind'])}; linear model: {interval(at256['linear'])}; frequency and size at 4 s: {interval(at4s['freq_size'])}. Gates passed: {names(True)}; failed: {names(False)}. "
            f"(c) {m} problems ported from TIP, a secondary tier without a gate: network {share(external, '256', 'neural')}, goal hidden {share(external, '256', 'neural_goal_blind')}, linear model {share(external, '256', 'linear')}, "
            f"frequency and size {share(external, '256', 'freq_size')} at 256 steps, and the Lean script ind_grind {share(external, '4s', 'ind_grind')} at 4 s, which is a different resource. "
            "These comparisons are not corrected for their number."
        ),
        "alt": "Share of theorems proved against the number of steps for eight methods, differences between the network and eight comparisons with intervals and gate results, and shares of external problems proved by nine methods.",
    }


def fig10(r: Results, f: Figure) -> Caption:
    data = r("implicate_v3_physics.json")
    known, new = (({**data["results"][t], **data["post_hoc"]["results"][t]}) for t in ("test_unseen_constants", "test_unseen_skeleton"))
    gates = {g["id"]: g for g in data["verdict"]["gates"]}

    def panel(ax: Axes, rows: Sequence[Sequence[Dict[str, Any]]], ys: Sequence[float], methods: Sequence[Tuple[Any, ...]]) -> None:
        for y, scores in zip(ys, rows):
            for j, (q, (_, _, color, kind, filled)) in enumerate(zip(scores, methods)):
                yy = y + (j - (len(methods) - 1) / 2) * 7
                ax.xerr(*q["ci95"], yy, color)
                f.marker(ax.px(q["count"] / q["n"]), yy, kind, color, filled)

    f.title(6, 14, "a", "Known structures, new constants")
    methods = [("model_selected", "network, selected", BLUE, "circle", True), ("training_structures_ic", "closed list, registered", INK, "diamond", True),
               ("list_prior", "list with frequencies (post hoc)", INK, "diamond", False), ("true_structure_fit", "true structure given", GREY, "square", False)]
    f.legend(8, 27, [{"label": m[1], "color": m[2], "kind": m[3], "filled": m[4]} for m in methods[:2]], 8)
    f.legend(8, 36.5, [{"label": m[1], "color": m[2], "kind": m[3], "filled": m[4]} for m in methods[2:]], 8)
    levels = ("0", "0.005", "0.01", "0.03")
    a = [[known[m[0]]["trajectories_by_noise"][v]["recovered"] for m in methods] for v in levels] + [[known[m[0]]["fields"]["recovered"] for m in methods]]
    ax = Axes(f, 76, 44, 150, 160, (0.2, 1), (0, 1))
    ys = ax.rows(["" for _ in a])
    for y, (l1, l2) in zip(ys, [("trajectories,", "no noise"), *(("trajectories,", f"{100 * float(v):g} % noise") for v in levels[1:]), ("field equations,", "all noise levels")]):
        f.text(ax.x - 5, y - 2, l1, TICK, "end")
        f.text(ax.x - 5, y + 7, l2, TICK, "end")
    ax.xticks([(v / 100, str(v)) for v in range(20, 101, 20)], "laws recovered / %, axis from 20")
    ax.frame()
    panel(ax, a, ys, methods)

    f.title(250, 14, "b", "Structures that do not occur in training")
    combined = [("model_selected", "network, selected", BLUE, "circle", True), ("model_recombined", "terms of the network", BLUE, "circle", False),
                ("training_terms_ic", "all training terms, registered", INK, "diamond", True), ("terms_trajectory_prior", "the same, trajectory fit (post hoc)", INK, "diamond", False)]
    f.legend(252, 27, [{"label": m[1], "color": m[2], "kind": m[3], "filled": m[4]} for m in combined[:2]], 8)
    f.legend(252, 36.5, [{"label": m[1], "color": m[2], "kind": m[3], "filled": m[4]} for m in combined[2:]], 4)
    types = [("composite_field", "random field", "equations"), ("klein_gordon", "Klein-Gordon", "equation"), ("composite_potential", "random", "potentials"),
             ("pendulum_spring", "pendulum with", "spring")]
    b = [[new[m[0]]["by_type"][f"phys_{t}"]["recovered"] for m in combined] for t, *_ in types]
    ax = Axes(f, 316, 44, 180, 160, (0, 1), (0, 1))
    ys = ax.rows(["" for _ in b])
    for y, (_, l1, l2) in zip(ys, types):
        f.text(ax.x - 5, y - 2, l1, TICK, "end")
        f.text(ax.x - 5, y + 7, l2, TICK, "end")
    ax.xticks(percents(), "laws recovered / %")
    ax.frame()
    panel(ax, b, ys, combined)

    def counts(scores: Sequence[Dict[str, Any]]) -> str:
        return ", ".join(f"{q['count']:,}" for q in scores[:-1]) + f" and {scores[-1]['count']:,} of {scores[0]['n']:,}"

    def state(gate: str) -> str:
        g = gates[gate]
        return f"gate {gate}, {'met' if g['met'] else 'not met'}: {g['count']:,} against {g['versus_count']:,} of {g['n']:,}"

    pair = data["post_hoc"]["pairs"]["test_unseen_constants"]["model_selected"]["list_prior"]["recovered"]["physics"]
    own, own_n = (sum(row[0][k] for row in b) for k in ("count", "n"))
    return {
        "title": "Registered run of the 46-million-parameter model on identifiable data: laws recovered beside lists without a network",
        "caption": (
            f"Model with {data['training']['num_parameters']:,} parameters, one training run, scored on records at four noise levels whose targets do not occur in training. A law counts as recovered if its structure is right and it agrees with the true law after "
            "its constants are refitted. "
            f"(a) Known structures ({state('G6')}). Network with selection, closed list of the training structures as registered, the same list with the frequencies of structures and constants in the training data, and the fit of the true structure, in this order. Trajectories "
            + "; ".join(f"{name}: {counts(q)}" for name, q in zip(("without noise", *(f"at {100 * float(v):g} %" for v in levels[1:]), "field equations"), a))
            + f". The list with frequencies was written after the test scores had been seen and is exploratory. Over all {pair['n']:,} records {pair['only_method']} are recovered only by the network and {pair['only_other']} only by this list. "
            f"(b) Structures that do not occur in training ({state('G7')}). The structure that the network itself writes, the best combination of the terms it proposes, the best combination of all training terms as registered, and the same "
            "with a fit of the trajectory and a prior on the constants (exploratory; for field equations it keeps the registered answers), in this order. "
            + "; ".join(f"{l1} {l2}: {counts(q)}" for (_, l1, l2), q in zip(types, b)).replace("random field", "Random field", 1)
            + f". The network itself recovers {own} of {own_n}. Bars are 95 % Wilson intervals and describe the synthetic generators only."
        ),
        "alt": "Two dot plots with confidence intervals. Left: laws with known structure by noise level for the network, two closed lists and the fit of the true structure. Right: laws with unseen structure for the network, its recombined terms and two combinations of training terms.",
    }


FIGURES: List[Tuple[str, float, Callable[[Results, Figure], Caption]]] = [
    ("fig1_symplectic_convergence", 236, fig1),
    ("fig2_egraph_fidget_ablation", 232, fig2),
    ("fig3_gr_and_chaos", 318, fig3),
    ("fig4_implicate_grammar_ablation", 194, fig4),
    ("fig5_l4_training_and_em_kerr", 232, fig5),
    ("fig6_neural_lm_and_kvcache", 224, fig6),
    ("fig7_affine_ns2d_and_prover", 366, fig7),
    ("fig8_community_benchmarks_and_workstation", 208, fig8),
    ("fig9_inductive_prover", 350, fig9),
    ("fig10_identifiable_v3", 230, fig10),
]


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--results", type=Path, default=REPO_ROOT / "benchmarks" / "results")
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "paper" / "figures")
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    captions = {}
    for number, (name, height, draw) in enumerate(FIGURES, 1):
        results, figure = Results(args.results), Figure(height)
        info = draw(results, figure)
        path = args.out / f"{name}.svg"
        figure.write(path, info["title"], info["alt"])
        ET.parse(path)
        captions[name] = {"number": number, "file": path.name, **info, "sources": [f"benchmarks/results/{s}" for s in results.used]}
        print(f"[OK] {path.name}")
    (args.out / "captions.json").write_text(json.dumps(captions, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
