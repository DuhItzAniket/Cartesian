#!/usr/bin/env python3
"""Record how a set of result files was made.  Standard library only.

    python3 scripts/provenance.py start  --out START.json [--max-busy F]
    python3 scripts/provenance.py finish --start START.json --generated DIR --out PROVENANCE.json
    python3 scripts/provenance.py publish --generated DIR --published DIR

`start` is called after the build and before the first benchmark.  It records the commit, whether the tree
differs from it, compilers and flags, the processor and the load, and measures for some seconds how busy the
processors are with other work.  With --max-busy it exits with status 3 if that fraction is exceeded or if
the tree has uncommitted changes: such a run may be used for testing, but not for publication.

`finish` adds the load at the end and the SHA-256 of every generated file.

`publish` is called after compare_results.py --update.  It writes PROVENANCE.json next to the published files:
the same record, with the SHA-256 of every published file that the run replaced, the sections of these files
that it did not write, and the list of files that come from elsewhere.  It fails if a published section is
not exactly what the run wrote, because the record would then be false.  Files written by an earlier recorded
run, for instance one with --with-models, keep a short record of that run under "files_from_earlier_runs".
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare_results  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
#: Generated files: they change while results are being published.
OUTPUTS = (":!benchmarks/results", ":!benchmarks/claims.json", ":!paper/figures")
NAME = "PROVENANCE.json"


def output(*cmd: str) -> Optional[str]:
    """First non-empty line printed by a program, or None if it is missing or fails."""
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, cwd=REPO_ROOT, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    lines = [line.strip() for line in done.stdout.splitlines() if line.strip()]
    return lines[0] if done.returncode == 0 and lines else None


def git_state() -> Dict[str, Any]:
    commit = output("git", "rev-parse", "HEAD")
    status = subprocess.run(["git", "status", "--porcelain", "--", ".", *OUTPUTS], capture_output=True, text=True, cwd=REPO_ROOT)
    changed = [line[3:] for line in status.stdout.splitlines()]
    return {
        "commit": commit,
        "commit_date": output("git", "show", "-s", "--format=%cI", "HEAD"),
        "dirty": bool(changed) or status.returncode != 0 or commit is None,
        "changed_files": changed[:50],
    }


def cmake_settings(build_dir: Path) -> Dict[str, str]:
    cache = build_dir / "CMakeCache.txt"
    if not cache.is_file():
        return {}
    wanted = {"CMAKE_BUILD_TYPE", "CMAKE_CXX_COMPILER", "CMAKE_CXX_FLAGS", "CMAKE_CXX_FLAGS_RELEASE", "CARTESIAN_SANITIZE"}
    found = re.findall(r"^(\w+):\w+=(.*)$", cache.read_text(encoding="utf-8"), re.M)
    return {k: v for k, v in found if k in wanted and v}


def toolchains(torch_python: str) -> Dict[str, Any]:
    build = Path(os.environ.get("CARTESIAN_BUILD_DIR", REPO_ROOT / "build"))
    settings = cmake_settings(build)
    versions = "import json, numpy, torch; print(json.dumps({'numpy': numpy.__version__, 'torch': torch.__version__, 'threads': torch.get_num_threads()}))"
    models = output(torch_python, "-c", versions)
    return {
        "c++": output(settings.get("CMAKE_CXX_COMPILER", "c++"), "--version"),
        "cmake": output("cmake", "--version"),
        "cmake_settings": settings,
        "rustc": output("rustc", "--version"),
        "cargo": output("cargo", "--version"),
        "rustflags": os.environ.get("RUSTFLAGS", ""),
        "lean": (REPO_ROOT / "engines" / "axioma" / "lean-toolchain").read_text(encoding="utf-8").strip(),
        "python": platform.python_version(),
        "python_models": json.loads(models) if models else None,
        "node": output("node", "--version"),
        "libc": " ".join(platform.libc_ver()),
    }


def machine() -> Dict[str, Any]:
    try:
        cpuinfo = Path("/proc/cpuinfo").read_text(encoding="utf-8")
        memory = re.search(r"MemTotal:\s+(\d+) kB", Path("/proc/meminfo").read_text(encoding="utf-8"))
    except OSError:
        cpuinfo, memory = "", None
    model = re.search(r"model name\s*:\s*(.+)", cpuinfo)
    return {
        "cpu_model": model.group(1).strip() if model else platform.processor() or None,
        "architecture": platform.machine(),
        "logical_cpus": os.cpu_count(),
        "memory_gib": round(int(memory.group(1)) / 2**20, 1) if memory else None,
        "virtual_machine": "hypervisor" in cpuinfo,
        "kernel": platform.release(),
        "omp_num_threads": os.environ.get("OMP_NUM_THREADS"),
    }


def busy_fraction(seconds: float) -> Optional[float]:
    """Share of processor time not idle, including time taken by other guests of the host (steal)."""

    def sample() -> List[int]:
        return [int(v) for v in Path("/proc/stat").read_text(encoding="utf-8").splitlines()[0].split()[1:9]]

    try:
        a = sample()
        time.sleep(seconds)
        d = [y - x for x, y in zip(a, sample())]
    except (OSError, ValueError):
        return None
    return round(1 - (d[3] + d[4]) / sum(d), 4) if sum(d) else None  # idle, iowait


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def start(args: argparse.Namespace) -> int:
    record = {
        "schema": "cartesian.provenance.v1",
        "started_utc": now(),
        "git": git_state(),
        "toolchains": toolchains(args.torch_python),
        "machine": machine(),
        "load": {"average_1_5_15_min_at_start": list(os.getloadavg()), "busy_fraction_before_benchmarks": busy_fraction(args.seconds)},
    }
    problems = []
    if args.max_busy is not None:
        busy = record["load"]["busy_fraction_before_benchmarks"]
        if busy is None or busy > args.max_busy:
            problems.append(f"the processors are {'in an unknown state' if busy is None else f'{100 * busy:.0f} % busy'} (limit {100 * args.max_busy:.0f} %)")
        if record["git"]["dirty"]:
            problems.append(f"uncommitted changes: {', '.join(record['git']['changed_files'][:5]) or 'no commit'}")
    record["fit_for_publication"] = None if args.max_busy is None else not problems
    args.out.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    for p in problems:
        print(f"not fit for publication: {p}", file=sys.stderr)
    return 3 if problems else 0


def finish(args: argparse.Namespace) -> int:
    record = json.loads(args.start.read_text(encoding="utf-8"))
    record["finished_utc"] = now()
    record["load"]["average_1_5_15_min_at_end"] = list(os.getloadavg())
    record["sha256"] = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(args.generated.glob("*.json")) if p.name != NAME
    }
    args.out.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return 0


def publish(args: argparse.Namespace) -> int:
    record = json.loads((args.generated / NAME).read_text(encoding="utf-8"))
    del record["sha256"]
    files: Dict[str, Any] = {}
    for source in compare_results.SOURCES:
        if (args.generated / source.generated).is_file():
            path = args.published / source.published
            if not compare_results.is_published(source, args.generated, args.published):
                print(f"FAIL: {source.published} does not hold the values of {source.generated}; nothing recorded", file=sys.stderr)
                return 1
            entry = files.setdefault(source.published, {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "written_by": []})
            entry["written_by"].append(source.id)
            entry.setdefault("sections_not_from_this_run", [])
    for name, entry in files.items():
        data = json.loads((args.published / name).read_text(encoding="utf-8"))
        sources = [s for s in compare_results.SOURCES if s.id in entry["written_by"]]
        for key in data:
            whole = any(not s.published_path and key not in s.not_generated for s in sources)
            part = [s for s in sources if s.published_path[:1] == (key,)]
            if not whole and not part:
                entry["sections_not_from_this_run"].append(key)
            for s in part:
                entry["sections_not_from_this_run"] += [f"{key}.{k}" for k in s.not_generated if k in data[key]]
    earlier: Dict[str, Any] = {}
    if (args.published / NAME).is_file():
        old = json.loads((args.published / NAME).read_text(encoding="utf-8"))
        run = {
            "commit": old["git"]["commit"],
            "dirty": old["git"]["dirty"],
            "finished_utc": old["finished_utc"],
            "cpu_model": old["machine"]["cpu_model"],
            "toolchains": old["toolchains"],
            "fit_for_publication": old["fit_for_publication"],
        }
        earlier = {**old.get("files_from_earlier_runs", {}), **{k: {"sha256": v["sha256"], "written_by": v["written_by"], "run": run} for k, v in old["files"].items()}}
    record["files"] = files
    record["files_from_earlier_runs"] = {k: v for k, v in earlier.items() if k not in files}
    known = {*files, *record["files_from_earlier_runs"], NAME}
    record["files_without_provenance"] = sorted(p.name for p in args.published.glob("*.json") if p.name not in known)
    (args.published / NAME).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return 0


def main(argv: Any = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("start")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--max-busy", type=float, default=None, help="largest accepted busy fraction, for example 0.1")
    p.add_argument("--seconds", type=float, default=5.0, help="length of the load measurement")
    p.add_argument("--torch-python", default=sys.executable, help="Python that runs the programs with PyTorch")
    p.set_defaults(run=start)
    p = sub.add_parser("finish")
    p.add_argument("--start", type=Path, required=True)
    p.add_argument("--generated", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.set_defaults(run=finish)
    p = sub.add_parser("publish")
    p.add_argument("--generated", type=Path, required=True)
    p.add_argument("--published", type=Path, required=True)
    p.set_defaults(run=publish)
    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    raise SystemExit(main())
