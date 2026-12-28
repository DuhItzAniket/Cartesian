#!/usr/bin/env python3
"""Check the ledger of published quantities, benchmarks/claims.json.  Standard library only.

    python3 scripts/check_claims.py [--results DIR] [--sources-only | --update] [--complete [NEED ...]] [--strict-text] [--list]

Every published quantity has one entry: an id, a statement, the result file and the path of the value in it,
the value, the generator that writes the file, what that generator needs, and a caveat that has to go with the
number.  The check fails if

  * a path does not lead to a number (or text or truth value), or the ledger holds another value;
  * a generator is unknown, or a measured time is not marked as needing an idle machine;
  * a published result file has no entry, or differs from the SHA-256 in benchmarks/results/PROVENANCE.json;
  * a number quoted in the text with a marker does not round to the value in the ledger.

An entry whose value is null describes a result that the present files do not contain.  It must not be quoted.
--complete makes such an entry an error, except if it needs one of the things named: a path that a program
has renamed would otherwise go unnoticed.
--update copies the values from the files, after scripts/reproduce_paper.sh --update for instance.  Numbers in
the text that no longer agree are then listed, but are no error, because the text can only be changed later.
--sources-only checks another set of result files without comparing the values.

Paths: `a.b[2].c`, `a."0.01".c` for a key with a dot, `a.rows[name=yoshida4,dt=0.005].x`, and `a.rows[*].x` or `a.{heat,wave}.x`, which need a
"reduce": min, max, sum, mean or count (of true values).  A list of paths means the first one that exists.  "divide_by" is a second path.
"of" is the path of a total: the value is then a count and gets a 95 % Wilson interval.  A text "39/40" in a
file is read as count and total.

Markers.  Markdown: <!--claim ID-->4.00<!--/claim-->.  LaTeX: \\claim{ID}{4.00}, with \\newcommand{\\claim}[2]{#2}.
The quoted number must equal the value rounded to the digits shown.  "449/600" and "449 of 600" are compared
with value and total, "< 1e-10" and "at most ..." as bounds, and a percentage with 100 times a fraction.
ID:low and ID:high quote the ends of the interval.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare_results  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
LEDGER = REPO_ROOT / "benchmarks" / "claims.json"
# All maintained texts. The issue templates in .github hold no results.
TEXTS = ("*.md", "docs/**/*.md", "app/*.md", "engines/**/README.md", "research-ai/**/*.md", "paper/*.md", "paper/*.tex")
NEEDS = {"gpu", "weights", "pytorch", "idle_machine"}
REDUCE = {"min": min, "max": max, "sum": sum, "mean": lambda v: sum(v) / len(v), "count": lambda v: sum(1 for x in v if x is True)}
FIELDS = {"id", "statement", "file", "path", "reduce", "divide_by", "of", "value", "total", "ci95", "unit", "generator", "needs", "caveat"}


# --------------------------------------------------------------------------------------------------------
# Values
# --------------------------------------------------------------------------------------------------------


def lookup(data: Any, path: str) -> List[Any]:
    """All values that a path leads to; KeyError if there is none."""
    nodes = [data]
    # A dot inside brackets or quotes, as in [dt=0.005] and "0.01", does not separate.
    for part in re.findall(r'(?:"[^"]*"|[^.\[\]]|\[[^\]]*\])+', path):
        name, *selectors = re.split(r"\[", part)
        name = name.strip('"')
        if name.startswith("{"):
            keys = name.strip("{}").split(",")
            if not all(isinstance(n, dict) and k in n for n in nodes for k in keys):
                raise KeyError(path)
            nodes = [n[k] for n in nodes for k in keys]
        elif name:
            nodes = [n[name] for n in nodes if isinstance(n, dict) and name in n]
        for sel in (s.rstrip("]") for s in selectors):
            found: List[Any] = []
            for n in nodes:
                if not isinstance(n, list):
                    continue
                if sel == "*":
                    found += n
                elif re.fullmatch(r"-?\d+", sel):
                    found += n[int(sel):][:1]
                else:
                    want = [p.split("=", 1) for p in sel.split(",")]
                    found += [x for x in n if isinstance(x, dict) and all(k in x and same_text(x[k], v) for k, v in want)]
            nodes = found
    if not nodes:
        raise KeyError(path)
    return nodes


def same_text(value: Any, text: str) -> bool:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return float(text) == value
        except ValueError:
            return False
    return str(value) == text


def resolve(data: Any, paths: Any, reduce: Optional[str]) -> Any:
    for path in [paths] if isinstance(paths, str) else paths:
        try:
            values = lookup(data, path)
        except KeyError:
            continue
        if reduce:
            return REDUCE[reduce](values)
        if len(values) != 1 or isinstance(values[0], (dict, list)):
            raise ValueError(f"{path} does not lead to a single value")
        return values[0]
    raise KeyError(paths)


def wilson(k: float, n: float, z: float = 1.959964) -> List[float]:
    p, d = k / n, 1 + z * z / n
    centre, half = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, centre - half), 6), round(min(1.0, centre + half), 6)]


@lru_cache(maxsize=None)
def parsed(path: Path, mtime_ns: int, size: int) -> Any:
    """A result file, read once per version: hundreds of entries can point to one file."""
    return json.loads(path.read_text(encoding="utf-8"))


def measure(claim: Dict[str, Any], results: Path) -> Dict[str, Any]:
    """The fields value, total and ci95 according to the result files; value None if they do not contain it."""
    out: Dict[str, Any] = {"value": None}
    path = results / claim["file"]
    if not path.is_file():
        return out
    info = path.stat()
    data = parsed(path, info.st_mtime_ns, info.st_size)
    try:
        value = resolve(data, claim["path"], claim.get("reduce"))
        if "divide_by" in claim:
            value = value / resolve(data, claim["divide_by"], claim.get("reduce"))
        if "of" in claim:
            total = resolve(data, claim["of"], None)
            if not isinstance(value, int):
                raise ValueError("a value with a total must be a count")
            return {"value": value, "total": total, "ci95": wilson(value, total)}
    except KeyError:
        return out
    counts = re.fullmatch(r"(\d+)/(\d+)", value) if isinstance(value, str) else None
    if counts:
        k, n = int(counts[1]), int(counts[2])
        return {"value": k, "total": n, "ci95": wilson(k, n)}
    return {"value": value}


def equal(a: Any, b: Any) -> bool:
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(equal, a, b))
    if isinstance(a, float) and isinstance(b, (int, float)) and not isinstance(b, bool):
        return math.isclose(a, b, rel_tol=1e-12, abs_tol=0.0)
    return type(a) is type(b) and a == b


# --------------------------------------------------------------------------------------------------------
# Numbers in the text
# --------------------------------------------------------------------------------------------------------

MARKDOWN = re.compile(r"<!--\s*claim\s+([\w.\-]+(?::low|:high)?)\s*-->(.*?)<!--\s*/claim\s*-->", re.S)
ANY_MARKDOWN = re.compile(r"<!--\s*/?claim\b[^>]*-->")
ANY_LATEX = re.compile(r"\\claim\b(?!\})")
NUMBER = re.compile(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[-+]?\d+)?")
SUPERSCRIPT = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")


def plain(text: str) -> str:
    """1.9 \\times 10^{-11}, 1.9 × 10⁻¹¹ and 11{,}216 as 1.9e-11 and 11216."""
    text = re.sub(r"10([⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+)", lambda m: "10^" + m.group(1).translate(SUPERSCRIPT), text)
    text = re.sub(r"\\(?:mathbf|textbf|text|mathrm)\b", "", text).replace("{,}", "").replace("−", "-").replace("$-$", "-")
    text = text.replace("\\times", "×").replace("\\cdot", "×").replace("\\%", "%").replace("\\,", " ").replace("$", "").replace("~", " ")
    text = text.replace("{", "").replace("}", "").replace("**", "").replace("`", "").replace("\\leq", "<=").replace("\\le", "<=").replace("≤", "<=")
    text = text.replace("\\geq", ">=").replace("\\ge", ">=").replace("≥", ">=")
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    text = re.sub(r"\s*(?:×|x|\*)\s*10\^\s*([-+]?\d+)", r"e\1", text)
    return re.sub(r"(?<![\d.])10\^\s*([-+]?\d+)", r"1e\1", text).strip()


def agrees(quoted: str, value: float) -> bool:
    """Does the value round to the quoted number, at the digits quoted?"""
    mantissa, _, exponent = quoted.partition("e")
    unit = 10.0 ** (int(exponent or 0) - len(mantissa.partition(".")[2]))
    return abs(float(quoted) - value) <= 0.5 * unit * (1 + 1e-9) + 1e-12 * abs(value)


def check_quote(text: str, claim: Dict[str, Any], end: str = "") -> Optional[str]:
    """None if the quoted text agrees with the ledger, otherwise the reason."""
    value = claim.get("value")
    if value is None:
        return "the ledger has no value for it (not in the present result files)"
    if end:
        if "ci95" not in claim:
            return "it has no interval"
        value = claim["ci95"][end == "high"]
    s = plain(text)
    if isinstance(value, bool) or isinstance(value, str):
        return None if s.lower() == str(value).lower() else f"quoted {text!r}, ledger {value!r}"
    numbers = NUMBER.findall(s)
    if not numbers:
        return f"no number in {text!r}"
    counts = re.search(r"(\d+)\s*(?:/|of|out of)\s*(\d+)", s)
    if counts and "total" in claim and not end:
        ok = (int(counts[1]), int(counts[2])) == (value, claim["total"])
        return None if ok else f"quoted {text!r}, ledger {value}/{claim['total']}"
    if len(numbers) != 1:
        return f"{len(numbers)} numbers in {text!r}; mark them one by one"
    if "%" in s and claim.get("unit") != "%":
        if "total" in claim and not end:
            value = value / claim["total"]
        value = 100 * value
    quoted = float(numbers[0])
    if re.match(r"\s*(<=?|at most|below|less than|up to)", s):
        return None if value <= quoted else f"quoted {text!r}, ledger {value!r}"
    if re.match(r"\s*(>=?|at least|above|more than)", s):
        return None if value >= quoted else f"quoted {text!r}, ledger {value!r}"
    return None if agrees(numbers[0], float(value)) else f"quoted {text!r}, ledger {value!r}"


def latex_markers(text: str) -> List[Tuple[int, str, str]]:
    """Arguments of \\claim{id}{text}; the second may contain braces.  A malformed one has an empty id."""
    found = []
    for m in ANY_LATEX.finditer(text):
        args, pos = [], m.end()
        for _ in range(2):
            if text[pos : pos + 1] != "{":
                break
            depth, start = 0, pos
            while pos < len(text):
                depth += {"{": 1, "}": -1}.get(text[pos], 0) if text[pos - 1] != "\\" else 0
                pos += 1
                if depth == 0:
                    break
            args.append(text[start + 1 : pos - 1])
        found.append((m.start(), *(args if len(args) == 2 else ("", ""))))
    return found


def shown(path: Path) -> str:
    """The path in the repository. Two maintained texts are called README.md, so the name alone is not enough."""
    path = path.resolve()
    return path.relative_to(REPO_ROOT).as_posix() if path.is_relative_to(REPO_ROOT) else path.name


def check_text(path: Path, claims: Dict[str, Dict[str, Any]]) -> Tuple[int, List[str]]:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".tex":
        text = re.sub(r"(?<!\\)%.*", "", text)
        markers = latex_markers(text)
    else:
        markers = [(m.start(), m[1], m[2]) for m in MARKDOWN.finditer(text)]
        for m in ANY_MARKDOWN.finditer(MARKDOWN.sub(lambda k: re.sub(r"[^\n]", " ", k[0]), text)):
            markers.append((m.start(), "", ""))
    errors = []
    for pos, ident, quoted in markers:
        where = f"{shown(path)}:{text.count(chr(10), 0, pos) + 1}"
        name, _, end = ident.partition(":")
        if not ident:
            errors.append(f"{where}: malformed claim marker")
        elif name not in claims:
            errors.append(f"{where}: unknown claim {ident!r}")
        else:
            reason = check_quote(quoted, claims[name], end)
            if reason:
                errors.append(f"{where}: {ident}: {reason}")
    return len(markers), errors


# --------------------------------------------------------------------------------------------------------
# Ledger
# --------------------------------------------------------------------------------------------------------


def last_key(path: Any) -> str:
    return re.sub(r"\[.*?\]", "", path if isinstance(path, str) else path[0]).split(".")[-1]


def check_entry(claim: Dict[str, Any], generators: Dict[str, Any]) -> List[str]:
    errors = [f"unknown field {k!r}" for k in sorted(set(claim) - FIELDS)]
    errors += [f"no {k}" for k in ("statement", "file", "path", "generator", "caveat") if not claim.get(k)]
    generator = generators.get(claim.get("generator", ""))
    if generator is None:
        return errors + [f"unknown generator {claim.get('generator')!r}"]
    needs = set(claim.get("needs", []))
    if needs - NEEDS:
        errors.append(f"unknown needs: {sorted(needs - NEEDS)}")
    missing = set(generator.get("needs", [])) - needs
    if missing:
        errors.append(f"its generator needs {sorted(missing)}")
    if claim.get("file") not in generator["files"]:
        errors.append(f"generator {claim['generator']!r} does not write {claim.get('file')}")
    if claim.get("path") and compare_results.ignored(last_key(claim["path"]), 0.0) and "idle_machine" not in needs:
        errors.append("a measured time or rate needs idle_machine")
    if any(s in str(claim.get("path")) for s in ("[*]", "{")) != ("reduce" in claim):
        errors.append("[*] or {...} and reduce belong together")
    return errors


def check_provenance(results: Path) -> List[str]:
    path = results / "PROVENANCE.json"
    if not path.is_file():
        return []
    record = json.loads(path.read_text(encoding="utf-8"))
    errors = []
    recorded = {**record["files_from_earlier_runs"], **record["files"]}
    for name, entry in recorded.items():
        file = results / name
        if not file.is_file() or hashlib.sha256(file.read_bytes()).hexdigest() != entry["sha256"]:
            errors.append(f"{name} is not the file recorded in PROVENANCE.json")
    known = {*recorded, *record["files_without_provenance"], path.name}
    return errors + [f"{p.name} is not mentioned in PROVENANCE.json" for p in sorted(results.glob("*.json")) if p.name not in known]


def withdrawn_statements(name: str, text: str, patterns: List[Dict[str, str]]) -> List[str]:
    """Withdrawn statements in a text, also where a line break falls inside one."""
    flat = re.sub(r"[^\S ]", " ", text)
    flat = re.sub(r" {2,}", lambda m: " " + "\0" * (len(m[0]) - 1), flat)
    keep = [i for i, c in enumerate(flat) if c != "\0"]  # position in the file of every character left
    flat = flat.replace("\0", "")
    found = {(text.count("\n", 0, keep[m.start()]) + 1, w["reason"]) for w in patterns for m in re.finditer(w["pattern"], flat)}
    return [f"{name}:{line}: {reason}" for line, reason in sorted(found)]


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--results", type=Path, default=REPO_ROOT / "benchmarks" / "results")
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--text", type=Path, nargs="+", help=f"files to search for markers (default: {', '.join(TEXTS)})")
    parser.add_argument("--strict-text", action="store_true", help="fail if the text contains a withdrawn statement")
    parser.add_argument("--list", action="store_true", help="print the ledger as a table")
    parser.add_argument("--complete", nargs="*", metavar="NEED", choices=sorted(NEEDS), help="fail if an entry has no value, except those with one of these needs")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--update", action="store_true", help="replace the values in the ledger by those of the files")
    mode.add_argument("--sources-only", action="store_true", help="check structure and paths, not values, and no text")
    args = parser.parse_args(argv)

    ledger = json.loads(args.ledger.read_text(encoding="utf-8"))
    errors: List[str] = []
    claims: Dict[str, Dict[str, Any]] = {}
    unavailable = changed = 0
    for claim in ledger["claims"]:
        ident = claim.get("id", "")
        if not re.fullmatch(r"[a-z0-9_\-]+(\.[a-z0-9_\-]+)+", ident) or ident in claims:
            errors.append(f"{ident!r}: missing, malformed or repeated id")
            continue
        claims[ident] = claim
        errors += [f"{ident}: {e}" for e in check_entry(claim, ledger["generators"])]
        try:
            found = measure(claim, args.results)
        except (ValueError, TypeError, ZeroDivisionError) as exc:
            errors.append(f"{ident}: {exc}")
            continue
        unavailable += found["value"] is None
        if found["value"] is None and args.complete is not None and not set(args.complete) & set(claim.get("needs", [])):
            errors.append(f"{ident}: {claim['file']} has no value at {claim['path']}")
        if args.sources_only:
            continue
        stored = {k: claim.get(k) for k in ("value", "total", "ci95")}
        wanted = {k: found.get(k) for k in stored}
        if not all(equal(stored[k], wanted[k]) for k in stored):
            changed += 1
            if args.update:
                print(f"        {ident}: {stored['value']!r} -> {wanted['value']!r}")
                for k in stored:
                    claim.pop(k, None)
                claim.update(found)
            else:
                errors.append(f"{ident}: ledger {stored}, {claim['file']} {wanted}")

    published = {p.name for p in args.results.glob("*.json")} - {"PROVENANCE.json"}
    errors += [f"{name}: published, but no claim refers to it" for name in sorted(published - {c["file"] for c in claims.values()})]
    errors += [] if args.sources_only else check_provenance(args.results)
    if args.update and not errors:
        args.ledger.write_text(json.dumps(ledger, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    markers = 0
    if not args.sources_only:
        files = args.text or [p for pattern in TEXTS for p in sorted(REPO_ROOT.glob(pattern))]
        withdrawn: List[str] = []
        for path in files:
            n, bad = check_text(path, claims)
            markers += n
            for e in bad if args.update else []:
                print(f"text to change: {e}")
            errors += [] if args.update else bad
            withdrawn += withdrawn_statements(shown(path), path.read_text(encoding="utf-8"), ledger["withdrawn"])
        if withdrawn:
            print(f"{'FAIL' if args.strict_text else 'note'}: {len(withdrawn)} withdrawn statements in the text" + ("" if args.strict_text else " (--strict-text lists them and fails)"))
            errors += withdrawn if args.strict_text else []

    if args.list:
        for c in claims.values():
            print(f"{c['id']:58} {c.get('value')!s:>24}{('/' + str(c['total'])) if 'total' in c else '':6} {c.get('unit', ''):12} {','.join(c.get('needs', []))}")
    for e in errors:
        print(f"FAIL: {e}", file=sys.stderr)
    print(f"{len(claims)} claims, {unavailable} without a value in {args.results}, {changed} {'updated' if args.update else 'differ'}, {markers} marked numbers in the text")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
