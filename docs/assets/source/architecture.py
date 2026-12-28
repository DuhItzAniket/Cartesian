#!/usr/bin/env python3
"""Draws docs/assets/architecture-light.svg and architecture-dark.svg. Standard library only.

    python3 docs/assets/source/architecture.py

Every engine is shown by a small example of its own subject, computed here: tiles of an implicit curve found by
interval arithmetic, energy levels of a pendulum, light rays in the Schwarzschild metric, a chain of rewrite
steps, points with a fitted curve. They are illustrations and not output of the engines.
"""
import math
from html import escape
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent
W, H = 1200, 840
THEMES = {
    "light": dict(ink="#17201d", dim="#51605a", line="#c3cec9", soft="#eef2f0", face="#ffffff",
                  rust="#a3420f", cpp="#23489c", lean="#0b6b53", python="#7a3b86"),
    "dark": dict(ink="#eef2f0", dim="#a9b7b1", line="#46534e", soft="#1b2320", face="#131918",
                 rust="#ec9362", cpp="#7fabf5", lean="#5cc2a2", python="#cf9bdc"),
}
CENTRE = (600, 372)


def path(points, close=False):
    return "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in points) + ("Z" if close else "")


def tiles(cx, cy, half):
    """Quadtree of the lemniscate (x^2+y^2)^2 = 2(x^2-y^2) with natural interval bounds."""
    def sq(a, b):
        lo, hi = sorted((a * a, b * b))
        return (0.0 if a <= 0 <= b else lo), hi
    empty, marked = [], []

    def go(x, y, s, depth):
        x2, y2 = sq(x, x + s), sq(y, y + s)
        r = (x2[0] + y2[0], x2[1] + y2[1])
        low, high = r[0] ** 2 - 2 * (x2[1] - y2[0]), r[1] ** 2 - 2 * (x2[0] - y2[1])
        if low > 0 or high < 0:
            empty.append((x, y, s))
        elif depth == 0:
            marked.append((x, y, s))
        else:
            for i in (0, 1):
                for j in (0, 1):
                    go(x + i * s / 2, y + j * s / 2, s / 2, depth - 1)
    go(-1.7, -1.7, 3.4, 7)
    k = half / 1.7
    rows, joined = {}, []
    for x, y, s in marked:
        rows.setdefault(round(y / s), []).append((x, y, s))
    for row in rows.values():
        row.sort()
        for x, y, s in row:
            if joined and joined[-1][1] == y and abs(joined[-1][0] + joined[-1][2] - x) < s / 9:
                joined[-1][2] += s
            else:
                joined.append([x, y, s, s])
    box = lambda x, y, w, h: f"M{cx + x * k:.2f} {cy - (y + h) * k:.2f}h{w * k:.2f}v{h * k:.2f}h{-w * k:.2f}z"
    lines = "".join(box(x, y, s, s) for x, y, s in empty if s > 0.05)
    return lines, "".join(box(*q) for q in joined)


def pendulum(cx, cy, r):
    """Levels of p^2/2 - cos(q), clipped to a disc."""
    kx, ky = r / 3.6, r / 2.9
    out = []
    for energy in (-0.75, -0.2, 0.45):
        top = math.acos(-energy)
        turn = [(top * math.sin(i * math.pi / 90), 1 if math.cos(i * math.pi / 90) >= 0 else -1) for i in range(181)]
        out.append((energy, [(cx + q * kx, cy - s * math.sqrt(max(0.0, 2 * (energy + math.cos(q)))) * ky) for q, s in turn]))
    for energy in (1.0, 1.9, 3.0):
        for sign in (1, -1):
            run = []
            for i in range(-720, 721):
                q = i / 200
                v = 2 * (energy + math.cos(q))
                p = (cx + q * kx, cy - sign * math.sqrt(v) * ky) if v >= 0 else None
                if p and math.hypot(p[0] - cx, p[1] - cy) < r - 1:
                    run.append(p)
                elif run:
                    out.append((energy, run))
                    run = []
            if run:
                out.append((energy, run))
    return out


def rays(cx, cy, r, hole):
    """Null geodesics u'' = 3u^2 - u (M = 1), from the right, clipped to a disc. The horizon has radius `hole`."""
    k = hole / 2.0
    out = []
    for b in [s * (2.0 + 1.05 * n) for n in range(0, 9) for s in (1, -1)]:
        x0 = 60.0
        phi, u = math.atan2(b, x0), 1 / math.hypot(b, x0)
        du = -math.copysign(math.sqrt(max(0.0, 1 / b ** 2 - u * u * (1 - 2 * u))), b) * -1
        h, run = 0.004 * math.copysign(1, b), []
        for _ in range(9000):
            f = lambda q: 3 * q * q - q
            k1, l1 = du, f(u)
            k2, l2 = du + h * l1 / 2, f(u + h * k1 / 2)
            k3, l3 = du + h * l2 / 2, f(u + h * k2 / 2)
            k4, l4 = du + h * l3, f(u + h * k3)
            u, du, phi = u + h * (k1 + 2 * k2 + 2 * k3 + k4) / 6, du + h * (l1 + 2 * l2 + 2 * l3 + l4) / 6, phi + h
            if u <= 0.002 or u >= 0.5:
                break
            x, y = cx + k * math.cos(phi) / u, cy - k * math.sin(phi) / u
            if math.hypot(x - cx, y - cy) < r - 1:
                run.append((x, y))
        out.append((u >= 0.5, run))
    return out


def draw(theme):
    t = THEMES[theme]
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-labelledby="t d" '
         'font-family="\'Segoe UI\', \'Helvetica Neue\', Helvetica, Arial, sans-serif">',
         '<title id="t">Architecture of Project Cartesian</title>',
         '<desc id="d">Abscissa in the centre reads a formula and turns it into tapes, certificates and training data. Around it: '
         'Ordinate draws curves, Applicate simulates mechanics and fields, Spissitude computes relativity and shapes in four and more '
         'dimensions, Axioma checks simplifications in Lean, Implicate finds formulas from data.</desc>',
         f'<defs><marker id="m" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">'
         f'<path d="M0 .8L10 5L0 9.2z" fill="{t["dim"]}"/></marker></defs>']
    a = o.append
    cx, cy = CENTRE

    def text(x, y, s, size=16, weight=400, fill="dim", anchor="middle"):
        a(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{t[fill]}" text-anchor="{anchor}">{escape(s)}</text>')

    def label(x, y, name, language, colour, lines):
        text(x, y, name, 24, 600, "ink")
        w = 9.2 * len(language) + 20
        a(f'<rect x="{x - w / 2:.1f}" y="{y + 10}" width="{w:.1f}" height="24" rx="12" fill="{t[colour]}"/>')
        a(f'<text x="{x}" y="{y + 27}" font-size="14.5" font-weight="600" fill="{t["face"]}" text-anchor="middle">{escape(language)}</text>')
        for i, s in enumerate(lines):
            text(x, y + 57 + 22 * i, s, 17)

    def link(x0, y0, x1, y1, bend, words, lx, ly, both=False):
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        dx, dy = x1 - x0, y1 - y0
        n = math.hypot(dx, dy)
        qx, qy = mx - dy / n * bend, my + dx / n * bend
        start = ' marker-start="url(#m)"' if both else ""
        a(f'<path d="M{x0} {y0}Q{qx:.1f} {qy:.1f} {x1} {y1}" fill="none" stroke="{t["dim"]}" stroke-width="2"{start} marker-end="url(#m)"/>')
        text(lx, ly, words, 15.5)

    # centre: the formula as a tree inside a toothed ring
    teeth = []
    for i in range(24):
        for d, r in ((0, 131), (0.42, 131), (0.5, 121), (0.92, 121)):
            w = 2 * math.pi * (i + d) / 24
            teeth.append((cx + r * math.cos(w), cy + r * math.sin(w)))
    a(f'<path d="{path(teeth, True)}" fill="{t["rust"]}"/><circle cx="{cx}" cy="{cy}" r="110" fill="{t["face"]}"/>')
    nodes = {"+": (600, 306), "·": (560, 338), "sin": (642, 338), "x": (536, 372), "y": (584, 372), "x ": (642, 372)}
    for p, q in (("+", "·"), ("+", "sin"), ("·", "x"), ("·", "y"), ("sin", "x ")):
        (x0, y0), (x1, y1) = nodes[p], nodes[q]
        a(f'<path d="M{x0} {y0}L{x1} {y1}" stroke="{t["rust"]}" stroke-width="2"/>')
    for s, (x, y) in nodes.items():
        a(f'<circle cx="{x}" cy="{y}" r="{17 if s == "sin" else 14}" fill="{t["face"]}" stroke="{t["rust"]}" stroke-width="2"/>')
        text(x, y + 5, s.strip(), 14 if s == "sin" else 16, 600, "ink")
    text(cx, 423, "Abscissa", 25, 600, "ink")
    a(f'<rect x="571" y="433" width="58" height="24" rx="12" fill="{t["rust"]}"/><text x="600" y="450" font-size="14.5" font-weight="600" fill="{t["face"]}" text-anchor="middle">Rust</text>')

    # input
    text(cx, 40, "a formula, as people write it", 16)
    a(f'<text x="{cx}" y="72" font-size="25" fill="{t["ink"]}" text-anchor="middle" font-family="\'STIX Two Text\', \'Cambria\', Georgia, serif" font-style="italic">x y + sin x</text>')
    link(cx, 88, cx, 232, 0, "reads, differentiates, simplifies", cx + 122, 160)

    # Ordinate: a square plane divided into tiles
    ox, oy, half = 200, 150, 96
    empty, marked = tiles(ox, oy, half)
    a(f'<clipPath id="c"><rect x="{ox - half}" y="{oy - half}" width="{2 * half}" height="{2 * half}" rx="7"/></clipPath><g clip-path="url(#c)">')
    a(f'<path d="{empty}" fill="{t["soft"]}" stroke="{t["line"]}" stroke-width="1"/><path d="{marked}" fill="{t["rust"]}"/></g>')
    a(f'<rect x="{ox - half}" y="{oy - half}" width="{2 * half}" height="{2 * half}" rx="7" fill="none" stroke="{t["rust"]}" stroke-width="2.6"/>')
    label(ox, 280, "Ordinate", "Rust", "rust", ["plots that rule out", "where no curve can be"])
    link(487, 300, 308, 196, -22, "tape", 404, 226)

    # Applicate: the phase disc of a pendulum
    ax, ay, r = 1000, 150, 99
    a(f'<circle cx="{ax}" cy="{ay}" r="{r}" fill="{t["face"]}"/>')
    for energy, run in pendulum(ax, ay, r):
        a(f'<path d="{path(run)}" fill="none" stroke="{t["cpp"]}" stroke-width="{3 if energy == 1.0 else 1.6}" opacity="{1 if energy == 1.0 else .75}"/>')
    a(f'<circle cx="{ax}" cy="{ay}" r="{r}" fill="none" stroke="{t["cpp"]}" stroke-width="2.6"/>')
    label(ax, 280, "Applicate", "C++23", "cpp", ["mechanics, heat, waves,", "and equations of your own"])
    link(713, 300, 890, 196, 22, "tape", 796, 226)

    # Spissitude: light near a black hole
    sx, sy = 1000, 540
    a(f'<circle cx="{sx}" cy="{sy}" r="{r}" fill="{t["face"]}"/>')
    for caught, run in rays(sx, sy, r, 19):
        if len(run) > 1:
            a(f'<path d="{path(run)}" fill="none" stroke="{t["cpp"]}" stroke-width="1.7" opacity="{.5 if caught else 1}"/>')
    a(f'<circle cx="{sx}" cy="{sy}" r="19" fill="#0b0f0e" stroke="{t["ink"]}" stroke-width="1.6"/><circle cx="{sx}" cy="{sy}" r="28.5" fill="none" stroke="{t["dim"]}" stroke-width="1.2" stroke-dasharray="3 3"/>')
    a(f'<circle cx="{sx}" cy="{sy}" r="{r}" fill="none" stroke="{t["cpp"]}" stroke-width="2.6"/>')
    label(sx, 672, "Spissitude", "C++23", "cpp", ["relativity, chaos, shapes in", "four and more dimensions"])
    link(718, 430, 897, 508, -20, "tape", 838, 440)

    # Axioma: a hexagon, each step closed by a check
    hx, hy = 200, 540
    hexagon = [(hx + 106 * math.cos(math.pi / 3 * i), hy + 106 * math.sin(math.pi / 3 * i)) for i in range(6)]
    a(f'<path d="{path(hexagon, True)}" fill="{t["face"]}" stroke="{t["lean"]}" stroke-width="2.6" stroke-linejoin="round"/>')
    for i, s in enumerate(("xy + xz", "x (y + z)", "x (z + y)")):
        y = hy - 46 + 46 * i
        a(f'<text x="{hx - 14}" y="{y + 6}" font-size="18.5" fill="{t["ink"]}" text-anchor="middle" font-family="\'STIX Two Text\', \'Cambria\', Georgia, serif">{s}</text>')
        if i:
            a(f'<path d="M{hx - 14} {y - 33}v14" stroke="{t["dim"]}" stroke-width="1.8" marker-end="url(#m)"/>')
            a(f'<path d="M{hx + 46} {y - 1}l6 7l12 -14" fill="none" stroke="{t["lean"]}" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"/>')
    label(hx, 672, "Axioma", "Lean 4", "lean", ["proves the rules and", "checks every step"])
    link(482, 430, 306, 508, 20, "certificate", 356, 440)

    # Implicate: points go in, a formula comes out
    ix, iy = 600, 652
    a(f'<rect x="{ix - 190}" y="{iy - 54}" width="380" height="108" rx="54" fill="{t["face"]}" stroke="{t["python"]}" stroke-width="2.6"/>')
    for i in range(13):
        x = i / 12
        n = 5.5 * math.sin(12.9898 * (i + 1) * 78.233 % 6.28)
        a(f'<circle cx="{ix - 152 + 92 * x:.1f}" cy="{iy + 4 - 27 * math.sin(6.0 * x) + n:.1f}" r="3.4" fill="{t["python"]}"/>')
    layers = [(ix - 28, 3), (ix + 4, 4), (ix + 36, 3)]
    spot = lambda x, k, m: (x, iy + (k - (m - 1) / 2) * 23)
    for (x0, m0), (x1, m1) in zip(layers, layers[1:]):
        for i in range(m0):
            for j in range(m1):
                p, q = spot(x0, i, m0), spot(x1, j, m1)
                a(f'<path d="M{p[0]} {p[1]}L{q[0]} {q[1]}" stroke="{t["python"]}" stroke-width=".9" opacity=".6"/>')
    for x, m in layers:
        for i in range(m):
            p = spot(x, i, m)
            a(f'<circle cx="{p[0]}" cy="{p[1]}" r="5" fill="{t["face"]}" stroke="{t["python"]}" stroke-width="2"/>')
    a(f'<path d="M{ix + 54} {iy}h20" stroke="{t["dim"]}" stroke-width="2" marker-end="url(#m)"/>')
    a(f'<text x="{ix + 125}" y="{iy + 7}" font-size="21" fill="{t["ink"]}" text-anchor="middle" font-family="\'STIX Two Text\', \'Cambria\', Georgia, serif" font-style="italic">a sin b x</text>')
    label(ix, 740, "Implicate", "Python, C++23", "python", ["finds formulas from measured points;", "a prover searches for proofs and hands them to Lean"])
    link(cx, 506, cx, 592, 0, "training data", cx + 62, 552)
    a(f'<path d="M418 700Q336 716 280 628" fill="none" stroke="{t["dim"]}" stroke-width="2" marker-end="url(#m)"/>')
    text(372, 736, "proofs", 15.5)

    a("</svg>")
    return "\n".join(o) + "\n"


if __name__ == "__main__":
    for name in THEMES:
        (OUT / f"architecture-{name}.svg").write_text(draw(name), encoding="utf-8")
