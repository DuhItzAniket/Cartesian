"""Final acceptance of proofs with stock Lean, independent of the search and of the proof server.

The statements come from the frozen theories alone. `check_proofs` writes them to `Challenge_<b>.lean`, compares these
files with the committed manifest, puts the proof scripts into `Solution_<n>.lean`, and requires that

0. every script is one theorem in the words of the renderer and of the automation (`render.check_script`);
1. stock `lean` compiles all modules without an error or a warning;
2. `leanchecker` replays every declaration of them in the kernel;
3. `engines/axioma/ProofAudit.lean` finds every claimed theorem with exactly the claimed statement, the three standard
   axioms at most, and nothing in the modules that was not claimed;
4. for a sample, the checkers of `lake check --paranoid` accept the exported theorems.

A script is untrusted text. Lean runs code while it compiles a file, and code that runs in the working directory can
forge what the later stages read: a module below `Init`, which they trust, or a compiled solution. Stage 0 therefore
comes before Lean sees a script. The files are compared again at the end as a second line of defence. If a solution module fails, it is split until the scripts at fault stand alone, so that one
bad script does not reject the others.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path

from .lean_server import AXIOMA_DIR, lean_environment, toolchain
from .render import PRELUDE, RenderError, check_script, proof_name, statement_name, theory_source
from .terms import Theorem, Theory
from .theories import theory_from_json, theory_to_json

DEFAULT_ROOT = Path(__file__).resolve().parents[3] / "benchmarks" / "prover_v1"
AUDIT = AXIOMA_DIR / "ProofAudit.lean"

THEORIES_PER_CHALLENGE = 10
SCRIPTS_PER_SOLUTION = 100
COMPILE_LIMIT_S = 900


class CheckError(RuntimeError):
    """The frozen files or the tools are not in order, so that no verdict can be given."""


@dataclass(frozen=True)
class Verdict:
    """`stage` names the stage that rejected the proof: text, compile, kernel, audit or external.

    `external` maps each checker of `lake check --paranoid` to "accepted", "rejected" or "not run". It is empty for
    proofs outside the sample.
    """

    accepted: bool
    stage: str = ""
    why: str = ""
    axioms: tuple[str, ...] = ()
    external: Mapping[str, str] = field(default_factory=dict)


# Frozen statements


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def challenge_files(theories: Sequence[Theory]) -> dict[str, str]:
    """Text of `Prelude.lean` and of the challenge files, ten theories each, in the given order."""
    ids = [theory.id for theory in theories]
    if len(set(ids)) != len(ids):
        raise CheckError("two theories have the same name")
    files = {"Prelude.lean": PRELUDE}
    for start in range(0, len(theories), THEORIES_PER_CHALLENGE):
        group = theories[start : start + THEORIES_PER_CHALLENGE]
        text = "\n".join(["import Prelude", "", *(theory_source(theory) for theory in group)])
        files[f"Challenge_{start // THEORIES_PER_CHALLENGE}.lean"] = text
    return files


def freeze(tiers: Mapping[str, Sequence[Theory]], root: Path = DEFAULT_ROOT) -> None:
    """Writes `frozen/<tier>.jsonl` and `MANIFEST.sha256`. Refuses to replace a manifest."""
    manifest = root / "MANIFEST.sha256"
    if manifest.exists():
        raise CheckError(f"{manifest} exists; frozen tiers do not change")
    data = {}
    for tier, theories in sorted(tiers.items()):
        if not re.fullmatch(r"[A-Za-z0-9_]+", tier):
            raise CheckError(f"illegal tier name {tier!r}")
        lines = [json.dumps(theory_to_json(theory), sort_keys=True) + "\n" for theory in theories]
        data[f"frozen/{tier}.jsonl"] = "".join(lines).encode()
    challenges = challenge_files([theory for _, theories in sorted(tiers.items()) for theory in theories])
    data |= {name: text.encode() for name, text in challenges.items()}
    (root / "frozen").mkdir(parents=True, exist_ok=True)
    for name, content in data.items():
        if name.startswith("frozen/"):
            (root / name).write_bytes(content)
    manifest.write_text("".join(f"{_sha256(content)}  {name}\n" for name, content in data.items()), encoding="utf-8")


def read_manifest(root: Path = DEFAULT_ROOT) -> dict[str, str]:
    lines = (root / "MANIFEST.sha256").read_text(encoding="utf-8").splitlines()
    return {name: digest for digest, name in (line.split("  ", 1) for line in lines)}


def load_frozen(root: Path = DEFAULT_ROOT) -> dict[str, tuple[Theory, ...]]:
    """The theories of each tier. Raises if a file differs from the manifest or is not listed in it."""
    manifest = read_manifest(root)
    listed = {name for name in manifest if name.startswith("frozen/")}
    present = {f"frozen/{path.name}" for path in (root / "frozen").iterdir()}
    if listed != present:
        raise CheckError(f"frozen files and manifest differ: {sorted(listed ^ present)}")
    tiers = {}
    for name in sorted(listed):
        content = (root / name).read_bytes()
        if _sha256(content) != manifest[name]:
            raise CheckError(f"{name} differs from the manifest")
        tiers[Path(name).stem] = tuple(theory_from_json(json.loads(line)) for line in content.decode().splitlines())
    return tiers


# Tools


def _run(command: Sequence[object], cwd: Path, limit_s: float = COMPILE_LIMIT_S) -> tuple[int, str]:
    """Exit status and output of a program of the toolchain, with the modules of `cwd` on the search path."""
    program = toolchain() / "bin" / str(command[0])
    try:
        run = subprocess.run(
            [str(program), *map(str, command[1:])],
            cwd=cwd,
            env=lean_environment(LEAN_PATH=str(cwd)),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=limit_s,
        )
    except subprocess.TimeoutExpired:
        return -1, f"{command[0]} exceeded {limit_s:.0f} s"
    return run.returncode, run.stdout.decode("utf-8", "replace")


def _compile(module: str, workdir: Path) -> str | None:
    """None if stock Lean compiles the module without an error or a warning, otherwise its output."""
    command = ["lean", "-j1", "-DwarningAsError=true", "-o", f"{module}.olean", f"{module}.lean"]
    status, output = _run(command, workdir)
    if status == 0 and (workdir / f"{module}.olean").is_file():
        return None
    return output.strip() or f"lean ended with status {status}"


def _replay(modules: Sequence[str], workdir: Path) -> str | None:
    """None if the kernel accepts every declaration of the modules again, otherwise the output of `leanchecker`."""
    status, output = _run(["leanchecker", "--verbose", *modules], workdir)
    replayed = set(re.findall(r"^replaying (\S+)$", output, re.M))
    if status == 0 and replayed == set(modules):
        return None
    rest = [line for line in output.splitlines() if not line.startswith("replaying ")]
    return "\n".join(rest).strip() or f"leanchecker ended with status {status} after {sorted(replayed)}"


@dataclass(frozen=True)
class _Claim:
    key: str
    theorem: Theorem
    script: str
    name: str


@dataclass(frozen=True)
class _Batch:
    challenge: str
    claims: tuple[_Claim, ...]


def _audit(batches: Mapping[str, _Batch], workdir: Path) -> dict[str, tuple[list[str], dict[str, list[str]]]]:
    """Faults of each solution module, and the axioms of its theorems."""
    request = {
        "prelude": "Prelude",
        "batches": [
            {
                "solution": module,
                "challenge": batch.challenge,
                "claims": [{"name": c.name, "stmt": statement_name(c.theorem)} for c in batch.claims],
            }
            for module, batch in batches.items()
        ],
    }
    path = workdir / "request.json"
    path.write_text(json.dumps(request), encoding="utf-8")
    status, output = _run(["lean", "--run", AUDIT, path], workdir)
    try:
        answers = {answer["solution"]: answer for answer in json.loads(output)} if status == 0 else {}
    except (ValueError, TypeError, KeyError):
        answers = {}
    if set(answers) == set(batches):
        return {module: (answer["faults"], answer["axioms"]) for module, answer in answers.items()}
    if len(batches) == 1:
        return {module: ([f"the audit failed: {output.strip()}"], {}) for module in batches}
    # A module that breaks the audit must not hide the results of the others.
    return {m: result for module, batch in batches.items() for m, result in _audit({module: batch}, workdir).items()}


def _exported_theorems(path: Path) -> set[str]:
    """Names of the theorems in an export file of `leanexport`."""
    names, theorems = {0: ""}, []
    with path.open(encoding="utf-8") as lines:
        for line in lines:
            entry = json.loads(line)
            for kind in ("str", "num"):
                if "in" in entry and kind in entry:
                    part = entry[kind]
                    prefix = names[part["pre"]]
                    names[entry["in"]] = f"{prefix}.{part[kind if kind == 'str' else 'i']}".lstrip(".")
            if "thm" in entry:
                theorems.append(entry["thm"]["name"])
    return {names[i] for i in theorems}


def _external(module: str, names: Sequence[str], workdir: Path) -> dict[str, str]:
    """Verdict of every checker that `lake check --paranoid` runs on the theorems and all their dependencies."""
    path = workdir / f"{module}.ndjson"
    with path.open("wb") as out:
        run = subprocess.run(
            [str(toolchain() / "bin" / "leanexport"), module, "--", *names],
            cwd=workdir,
            env=lean_environment(LEAN_PATH=str(workdir)),
            stdout=out,
            stderr=subprocess.PIPE,
        )
    # The checkers accept an export without declarations, so its content is compared with the request.
    if run.returncode != 0 or not set(names) <= _exported_theorems(path):
        return {"lake check": "not run"}
    command = ["lake", "check", f"--from-export={path}", "--paranoid", "--json"]
    if shutil.which("bwrap") is None:
        command.append("--inadvisably-no-sandbox")
    _, output = _run(command, workdir)
    try:
        report = json.loads(output)
        parts = {**report["report"]["kernel_reports"], "axioms": report["report"]["check_axioms"]}
        overall = report["judgement"]
    except (ValueError, KeyError, TypeError):
        return {"lake check": "not run"}
    words = {"success": "accepted", "skipped": "not run"}
    verdicts = {checker: words.get(part["judgement"], "rejected") for checker, part in parts.items()}
    return verdicts | {"lake check": "accepted" if overall == "accepted" else "rejected"}


# Acceptance


def proof_key(t: Theorem, script: str) -> str:
    """Key of a proof in the result of `check_proofs`. Equal scripts for the same theorem have equal keys."""
    return _sha256(f"{t.id}\n{script}".encode())


def _split(batch: _Batch) -> list[_Batch]:
    half = len(batch.claims) // 2
    return [replace(batch, claims=batch.claims[:half]), replace(batch, claims=batch.claims[half:])]


def _write_solution(module: str, batch: _Batch, workdir: Path) -> None:
    text = "\n".join([f"import {batch.challenge}", "", *(claim.script.rstrip("\n") + "\n" for claim in batch.claims)])
    (workdir / f"{module}.lean").write_text(text, encoding="utf-8")


def _claims(items: Sequence[tuple[Theorem, str]]) -> list[_Claim]:
    """One claim per distinct script. The n-th proof of the theorem `T12.s3` is renamed to `T12.s3_<n>`."""
    claims: dict[str, _Claim] = {}
    count: dict[str, int] = {}
    for theorem, script in items:
        key = proof_key(theorem, script)
        if key in claims:
            continue
        count[theorem.id] = count.get(theorem.id, 0) + 1
        name = proof_name(theorem, count[theorem.id])
        text = re.sub(rf"(?<![\w.]){re.escape(proof_name(theorem))}(?![\w.])", name, script)
        claims[key] = _Claim(key, theorem, text, name)
    return list(claims.values())


def check_proofs(
    items: Sequence[tuple[Theorem, str]],
    workdir: Path,
    paranoid_sample: int = 40,
    *,
    root: Path = DEFAULT_ROOT,
    jobs: int = 2,
) -> dict[str, Verdict]:
    """Verdict for each proof, keyed by `proof_key(theorem, script)`.

    `workdir` must not exist or be empty. `root` holds the frozen tiers and the manifest. Raises `CheckError` if a
    theorem is not one of the frozen ones, or if the challenge does not match the manifest or does not pass Lean.
    """
    workdir = Path(workdir).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    if any(workdir.iterdir()):
        raise CheckError(f"{workdir} is not empty")
    theories = [theory for tier in load_frozen(root).values() for theory in tier]
    files = challenge_files(theories)
    challenge_of = {
        theorem.id: (theorem, f"Challenge_{i // THEORIES_PER_CHALLENGE}")
        for i, theory in enumerate(theories)
        for theorem in theory.theorems
    }
    verdicts: dict[str, Verdict] = {}
    groups: dict[str, list[_Claim]] = {}
    scripts = {proof_key(theorem, script): script for theorem, script in items}
    for claim in _claims(items):
        known, challenge = challenge_of.get(claim.theorem.id, (None, ""))
        # The lemmas offered to the search are not part of the statement.
        if known is None or replace(known, lemmas=()) != replace(claim.theorem, lemmas=()):
            raise CheckError(f"{claim.theorem.id} is not a frozen theorem")
        group = groups.setdefault(challenge, [])
        why = _text_fault(claim.theorem, scripts[claim.key])
        if why:
            verdicts[claim.key] = Verdict(False, "text", why)
        else:
            group.append(claim)

    trusted = ["Prelude", *groups]
    for module in trusted:
        (workdir / f"{module}.lean").write_text(files[f"{module}.lean"], encoding="utf-8")
    _compare_with_manifest(trusted, workdir, root)
    with ThreadPoolExecutor(jobs) as pool:
        for module, why in zip(trusted[:1], map(lambda m: _compile(m, workdir), trusted[:1])):
            _require(module, why)
        for module, why in zip(trusted[1:], pool.map(lambda m: _compile(m, workdir), trusted[1:])):
            _require(module, why)
        _require("the challenge", _replay(trusted, workdir))
        compiled = {module: _sha256((workdir / f"{module}.olean").read_bytes()) for module in trusted}

        homes: dict[str, str] = {}
        names: dict[str, str] = {}
        pending = [
            _Batch(challenge, tuple(claims[i : i + SCRIPTS_PER_SOLUTION]))
            for challenge, claims in groups.items()
            for i in range(0, len(claims), SCRIPTS_PER_SOLUTION)
        ]
        number = 0
        while pending:
            batches = {f"Solution_{number + i}": batch for i, batch in enumerate(pending)}
            number += len(pending)
            pending = []
            for module, (stage, why, axioms) in _judge(batches, workdir, pool, compiled).items():
                batch = batches[module]
                if stage and len(batch.claims) > 1:
                    pending += _split(batch)
                    continue
                for claim in batch.claims:
                    used = tuple(sorted(axioms.get(claim.name, ())))
                    verdicts[claim.key] = Verdict(not stage, stage, why, used)
                    homes[claim.key], names[claim.key] = module, claim.name

    _compare_with_manifest(trusted, workdir, root)
    for module, digest in compiled.items():
        if _sha256((workdir / f"{module}.olean").read_bytes()) != digest:
            raise CheckError(f"{module}.olean changed after it was compiled")
    expected = {f"{module}.olean" for module in compiled} | {f"{module}.lean" for module in trusted}
    expected |= {f"Solution_{i}.lean" for i in range(number)} | {"request.json"}
    if unexpected := {path.name for path in workdir.iterdir()} - expected:
        raise CheckError(f"files that this program did not write: {', '.join(sorted(unexpected))}")

    sample = sorted(key for key, verdict in verdicts.items() if verdict.accepted)[:paranoid_sample]
    for module in dict.fromkeys(homes[key] for key in sample):
        keys = [key for key in sample if homes[key] == module]
        external = _external(module, [names[key] for key in keys], workdir)
        refused = [checker for checker, word in external.items() if word == "rejected"]
        for key in keys:
            verdict = replace(verdicts[key], external=external)
            if refused:
                verdict = replace(verdict, accepted=False, stage="external", why=f"rejected by {', '.join(refused)}")
            verdicts[key] = verdict
    return verdicts


def _require(module: str, why: str | None) -> None:
    if why is not None:
        raise CheckError(f"{module} does not pass Lean: {why}")


def _compare_with_manifest(modules: Sequence[str], workdir: Path, root: Path) -> None:
    manifest = read_manifest(root)
    for module in modules:
        name = f"{module}.lean"
        if _sha256((workdir / name).read_bytes()) != manifest.get(name):
            raise CheckError(f"{name} differs from the manifest")


def _text_fault(theorem: Theorem, script: str) -> str:
    """Why Lean must not see this script, or ""."""
    try:
        check_script(theorem, script)
    except RenderError as e:
        return str(e)
    return ""


def _judge(
    batches: Mapping[str, _Batch], workdir: Path, pool: ThreadPoolExecutor, digests: dict[str, str]
) -> dict[str, tuple[str, str, dict[str, list[str]]]]:
    """For each solution module the stage that rejects it, or "", the reason, and the axioms of its theorems.

    `digests` receives the hash of each compiled module.
    """
    results: dict[str, tuple[str, str, dict[str, list[str]]]] = {}
    for module, batch in batches.items():
        _write_solution(module, batch, workdir)
    for module, why in zip(batches, pool.map(lambda m: _compile(m, workdir), batches)):
        if why is not None:
            results[module] = ("compile", why, {})
        else:
            digests[module] = _sha256((workdir / f"{module}.olean").read_bytes())
    compiled = [module for module in batches if module not in results]
    if compiled and _replay(compiled, workdir) is not None:
        for module in compiled:
            why = _replay([module], workdir)
            if why is not None:
                results[module] = ("kernel", why, {})
    replayed = {module: batches[module] for module in compiled if module not in results}
    if replayed:
        for module, (faults, axioms) in _audit(replayed, workdir).items():
            results[module] = ("audit" if faults else "", "; ".join(faults), axioms)
    return results
