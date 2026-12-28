#!/usr/bin/env python3
"""Draws the badges of the README, docs/assets/badges/*.svg, in the colours of the architecture picture.

    python3 docs/assets/source/badges.py

They have the size of the CI badge of GitHub. Standard library only.
"""
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "badges"
RUST, CPP, LEAN, PYTHON, INK, AMBER = "#a3420f", "#23489c", "#0b6b53", "#7a3b86", "#4a5a55", "#7d5a10"
BADGES = [
    ("licence", "licence", "MIT", INK),
    ("status", "status", "research prototype", AMBER),
    ("rust", "Rust", "edition 2024", RUST),
    ("cpp", "C++", "23", CPP),
    ("lean", "Lean", "4.37.1", LEAN),
    ("python", "Python", "3.10 or later", PYTHON),
]
NARROW, WIDE = set("iljtfrI.,1 "), set("mwMWC+")


def width(text):
    return sum(4.2 if c in NARROW else 9.4 if c in WIDE else 6.9 for c in text)


def badge(name, value, colour):
    a, b = width(name), width(value)
    left, right = round(a + 14), round(b + 14)
    total = left + right
    word = lambda x, w, s: f'<text x="{x:.1f}" y="14" textLength="{w:.1f}" lengthAdjust="spacingAndGlyphs">{s}</text>'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{total}" height="20" viewBox="0 0 {total} 20" role="img" aria-label="{name}: {value}">'
            f'<title>{name}: {value}</title><clipPath id="r"><rect width="{total}" height="20" rx="3"/></clipPath>'
            f'<g clip-path="url(#r)"><path fill="#24292f" d="M0 0h{left}v20H0z"/><path fill="{colour}" d="M{left} 0h{right}v20H{left}z"/></g>'
            f'<g fill="#fff" font-family="Verdana, \'DejaVu Sans\', Geneva, sans-serif" font-size="11">'
            f'{word(7, a, name)}{word(left + 7, b, value)}</g></svg>\n')


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for file, name, value, colour in BADGES:
        (OUT / f"{file}.svg").write_text(badge(name, value, colour), encoding="utf-8")
