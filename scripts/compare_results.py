#!/usr/bin/env python3
"""Compare regenerated benchmark output with the published JSON files.

    python3 scripts/compare_results.py --generated DIR [--only ID ...] [--with-models] [--update]

DIR holds the files named in SOURCES below, as written by scripts/reproduce_paper.sh.  The exit status is
0 only if every compared file was regenerated and every compared field agrees:

  * counts, strings, booleans and nulls must be identical;
  * floating-point fields must agree within 0.5 % (--rtol);
  * fields whose published magnitude is below 1e-9, and error fields matching BOUND_FIELDS below 1e-5,
    measure rounding error or solver tolerance.  Their digits are not reproducible, so they are checked
    as upper bounds: at most 100 times the published magnitude;
  * times, rates and descriptions of the machine are not compared.

A field that is missing on either side is an error, so that a published number cannot outlive the code
that produced it.  NOT_REPRODUCED lists the published values that are not regenerated, with the reason.
Files that need PyTorch (group "models") are compared if they were generated, and required with --with-models.

--update replaces the published values by the regenerated ones after listing the differences.  This includes
times and other fields that are not compared, so that a published file never mixes two runs.  Use it when a
change of the code is meant to change a result, and update the text that quotes the numbers as well.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, List, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Source:
    id: str
    generated: str  # file name in --generated
    published: str  # file name in benchmarks/results
    published_path: Tuple[str, ...] = ()
    generated_path: Tuple[str, ...] = ()
    #: Published keys, relative to published_path, that this program does not write.
    not_generated: Tuple[str, ...] = ()
    #: Keys on both sides whose values depend on measured times, such as hashes of records that contain them.
    not_compared: Tuple[str, ...] = ()
    #: Regular expression for the paths of fields that differ between machines, with the reason in a comment.
    skip: str = ""
    #: "models" needs NumPy and PyTorch: scripts/reproduce_paper.sh --with-models.
    group: str = ""


SOURCES = [
    Source("physics", "physics.json", "cpp_physics_benchmarks.json"),
    Source("rust", "rust_and_lean.json", "rust_and_lean_benchmarks.json"),
    Source("ablation", "implicate_ablation.json", "implicate_ablation.json"),
    Source("sr-bench", "closed_loop_eval.json", "closed_loop_eval.json"),
    Source("wave10", "wave10.json", "wave10_physics_geometry_bench.json"),
    Source("wave12", "wave12.json", "wave12_affine_ns2d_bench.json"),
    Source("applicate-gates", "applicate_gates.json", "applicate_gates.json"),
    Source("certificate-fuzz", "certificate_fuzz.json", "certificate_fuzz.json", not_compared=("checker",)),
    Source(
        "prover", "prover.json", "wave12_implicate_rt_prover_bench.json",
        ("minif2f_cartesian_lean4",), ("minif2f_cartesian_lean4",),
    ),
    Source("wave13", "wave13_pde.json", "wave13_community_benchmarks.json", not_generated=("rust_fast_dataset_exporter_50k",)),
    Source("exporter", "exporter.json", "wave13_community_benchmarks.json", ("rust_fast_dataset_exporter_50k",)),
    Source("feynman", "feynman.json", "wave13_feynman_prover_workstation.json", ("ai_feynman_30",)),
    Source("feynman-search", "feynman_structure_search.json", "feynman_structure_search.json"),
    Source(
        "studio", "studio_self_test.json", "wave13_feynman_prover_workstation.json", ("workstation_server_self_test",),
        skip=r"\.binaries\.|^static_ui_bytes$",  # sizes of compiled programs and of the page
    ),
    Source(
        "proof-factory", "proof_factory.json", "wave13_feynman_prover_workstation.json", ("lean4_proof_tree_factory_100",),
        not_compared=("shards",),
    ),
    Source("wave15-gr", "wave15_gr.json", "wave15_formal_gr_sharding_bench.json", not_generated=("rust_sharded_dataset_100k",)),
    Source("sharded-exporter", "sharded_exporter.json", "wave15_formal_gr_sharding_bench.json", ("rust_sharded_dataset_100k",)),
    Source("physics-45m-baselines", "l4_physics_45m_baselines.json", "l4_physics_45m_baselines.json", group="models"),
    Source(
        "cpu-model", "implicate_cpu_small_eval.json", "implicate_cpu_small_eval.json", not_compared=("checkpoint", "sr_bench", "gates"), group="models",
        # Training is bit-identical only on the same processor, PyTorch build and thread count, so the scores of
        # the network are held by the gates in reproduce_paper.sh.  Splits, records and baselines are compared.
        # The digest of the corpus covers the creation time in its manifests; the training targets have their own.
        skip=r"^results\.\w+\.model(_[a-z]+)?(\.|$)|^split\.corpus_sha256$",
    ),
    Source(
        "rt-parity", "implicate_rt_parity.json", "implicate_rt_parity.json", group="models",
        skip=r"^(fp32|int8)\.(max_abs_logit|\w*dlogit|argmax_agreement)$|_equal_|^effect_of",  # depends on the trained weights, see above
    ),
]

#: ``(file pattern, section or None for the whole file, reason)``.
NOT_REPRODUCED = [
    ("l4_*.json", None, "training runs and trained models on an NVIDIA L4 GPU (l4_physics_45m_baselines.json excepted)"),
    ("implicate_cpu_reference.json", None, "four trainings of the small CPU model with tuned decoding rules; --with-models repeats one of them, without the rules"),
    ("released_models_heldout.json", None, "held-out scores of the released weights, which are not in git; its closed list and tables can be rebuilt from the rows (scripts/released_models_heldout.py)"),
    ("implicate_v3_physics.json", None, "registered training run on an NVIDIA L4 GPU, scored once; tables and post hoc lists can be rebuilt from its files (scripts/implicate_v3_heldout.py)"),
    ("external_baselines.json", None, "exploratory comparison with PySINDy and Operon on the test records of that run; needs its rows, which are not in git (scripts/external_baselines_heldout.py)"),
    ("hybrid_validation.json", None, "validation counts of the hybrid method; need the corpora of the registered run, which are not in git (scripts/hybrid_validation.py)"),
    ("hybrid_notices.json", None, "warnings of the hybrid method on synthetic measured pairs; takes several minutes and needs the program implicate_laws (research-ai/cartesian_ai/hybrid_notice.py)"),
    ("prover_cpu_1m.json", None, "registered experiment of the inductive prover; its test is run once (research-ai/cartesian_ai/prover/pipeline.py)"),
    ("wave12_implicate_rt_prover_bench.json", "implicate_rt_v2_35m", "needs trained weights"),
    ("wave15_mt_int8_workstation_bench.json", None, "needs trained weights; describes a published bundle"),
]

TIMING = re.compile(
    r"(^|_)(ms|us|ns|sec|secs|seconds)(_|$)|elapsed|per_sec|_per_s$|throughput|speedup|latency|"
    r"(^|_)utc(_|$)|timestamp|fps|megapixels|mpx|projected"
)
MACHINE = re.compile(r"^(environment|python_version|platform|backend|compiler|numpy_available|hardware)$")
BOUND_FIELDS = re.compile(r"rmse_after|param_err|residual")
BOUND_BELOW = 1e-9
BOUND_FIELDS_BELOW = 1e-5
BOUND_FACTOR = 100.0


def ignored(key: str, value: Any) -> bool:
    """Times are ignored field by field: a group such as "throughput_benchmarks" also holds counts."""
    if MACHINE.search(key):
        return True
    return bool(TIMING.search(key)) and not isinstance(value, dict) and not (isinstance(value, list) and any(isinstance(v, dict) for v in value))


def is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def differences(pub: Any, gen: Any, rtol: float, path: str = "", key: str = "") -> Iterator[Tuple[str, str]]:
    """Yield ``(path, message)`` for every disagreement, and ``(path, "")`` for every field that agrees."""
    if isinstance(pub, dict) and isinstance(gen, dict):
        for k in sorted(set(pub) | set(gen)):
            where = f"{path}.{k}" if path else k
            if ignored(k, pub.get(k, gen.get(k))):
                continue
            if k not in gen:
                yield where, "published, but not regenerated"
            elif k not in pub:
                yield where, "regenerated, but not published"
            else:
                yield from differences(pub[k], gen[k], rtol, where, k)
        return
    if isinstance(pub, list) and isinstance(gen, list):
        if len(pub) != len(gen):
            yield path, f"{len(pub)} published entries, {len(gen)} regenerated"
            return
        for i, (a, b) in enumerate(zip(pub, gen)):
            yield from differences(a, b, rtol, f"{path}[{i}]", key)
        return
    if is_number(pub) and is_number(gen) and (isinstance(pub, float) or isinstance(gen, float)):
        if not (math.isfinite(pub) and math.isfinite(gen)):
            yield path, "" if pub == gen or (pub != pub and gen != gen) else f"published {pub!r}, regenerated {gen!r}"
        elif pub == gen:
            yield path, ""
        elif abs(pub) < (BOUND_FIELDS_BELOW if BOUND_FIELDS.search(key) else BOUND_BELOW):
            # 1e-15 allows for quantities published as exactly zero.
            limit = BOUND_FACTOR * abs(pub) + 1e-15
            yield path, "" if abs(gen) <= limit else f"published {pub!r}, regenerated {gen!r}, bound {limit:.3g}"
        else:
            rel = abs(gen - pub) / abs(pub)
            yield path, "" if rel <= rtol else f"published {pub!r}, regenerated {gen!r} ({100 * rel:.3g} % apart)"
        return
    yield path, "" if type(pub) is type(gen) and pub == gen else f"published {pub!r}, regenerated {gen!r}"


def descend(data: Any, path: Sequence[str]) -> Any:
    for key in path:
        data = data[key]
    return data


def compare(source: Source, generated_dir: Path, published_dir: Path, rtol: float) -> Tuple[int, List[str]]:
    gen_file = generated_dir / source.generated
    if not gen_file.is_file():
        return 0, [f"{gen_file} was not generated"]
    if not (published_dir / source.published).is_file():
        return 0, ["regenerated, but the file is not published"]
    published = descend(json.loads((published_dir / source.published).read_text(encoding="utf-8")), source.published_path)
    generated = descend(json.loads(gen_file.read_text(encoding="utf-8")), source.generated_path)
    published = {k: v for k, v in published.items() if k not in source.not_generated + source.not_compared}
    generated = {k: v for k, v in generated.items() if k not in source.not_compared}
    agreed, failures = 0, []
    for path, message in differences(published, generated, rtol):
        if source.skip and re.search(source.skip, path):
            continue
        if message:
            failures.append(f"{path}: {message}")
        else:
            agreed += 1
    if agreed == 0 and not failures:
        failures.append("no comparable field found")
    return agreed, failures


def is_published(source: Source, generated_dir: Path, published_dir: Path) -> bool:
    """Whether the published section holds exactly the regenerated values, including those not compared."""
    if not (published_dir / source.published).is_file():
        return False
    published = descend(json.loads((published_dir / source.published).read_text(encoding="utf-8")), source.published_path)
    generated = descend(json.loads((generated_dir / source.generated).read_text(encoding="utf-8")), source.generated_path)
    # As text, because a value of nan is not equal to itself.
    return json.dumps({k: v for k, v in published.items() if k not in source.not_generated}, sort_keys=True) == json.dumps(generated, sort_keys=True)


def update(source: Source, generated_dir: Path, published_dir: Path) -> bool:
    """Write the regenerated section into the published file, keeping sections this program does not write.

    Returns whether the file was changed.
    """
    if is_published(source, generated_dir, published_dir):
        return False
    target = published_dir / source.published
    raw = (generated_dir / source.generated).read_text(encoding="utf-8")
    generated = descend(json.loads(raw), source.generated_path)
    if not source.published_path and not source.generated_path and not source.not_generated:
        # Files written on one line are laid out so that a later difference can be read.
        target.write_text(raw if raw.count("\n") > 5 else json.dumps(generated, indent=1) + "\n", encoding="utf-8")
        return True
    whole = json.loads(target.read_text(encoding="utf-8"))
    section = descend(whole, source.published_path)
    kept = {k: section[k] for k in source.not_generated if k in section}
    section.clear()
    section.update(generated)
    section.update(kept)
    target.write_text(json.dumps(whole, indent=2) + "\n", encoding="utf-8")
    return True


def main(argv: Any = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--generated", type=Path, required=True)
    parser.add_argument("--published", type=Path, default=REPO_ROOT / "benchmarks" / "results")
    parser.add_argument("--rtol", type=float, default=0.005)
    parser.add_argument("--only", nargs="+", choices=[s.id for s in SOURCES], help="compare only these files")
    parser.add_argument("--max-lines", type=int, default=25, help="differences printed per file")
    parser.add_argument("--with-models", action="store_true", help="require the files that need PyTorch")
    parser.add_argument("--update", action="store_true", help="replace the published values by the regenerated ones")
    args = parser.parse_args(argv)

    failed = []
    for source in SOURCES:
        if args.only and source.id not in args.only:
            continue
        if source.group == "models" and not (args.with_models or args.only or (args.generated / source.generated).is_file()):
            print(f"skip  {source.id:22} {source.published}: needs PyTorch (--with-models)")
            continue
        agreed, failures = compare(source, args.generated, args.published, args.rtol)
        print(f"{'FAIL' if failures else 'ok':4}  {source.id:22} {source.published}: {agreed} fields agree, {len(failures)} differ")
        for line in failures[: args.max_lines]:
            print(f"        {line}")
        if len(failures) > args.max_lines:
            print(f"        ... and {len(failures) - args.max_lines} more")
        if failures:
            failed.append(source.id)
        if args.update and (args.generated / source.generated).is_file():
            if update(source, args.generated, args.published):
                print(f"        updated {args.published / source.published}")
            failed = [f for f in failed if f != source.id]
    if not args.only:
        print("Not reproduced here:")
        for name, section, why in NOT_REPRODUCED:
            print(f"        {name}{': ' + section if section else ''} ({why})")
    if failed:
        print(f"FAIL: regenerated values differ from the published ones: {', '.join(failed)}", file=sys.stderr)
        return 1
    print("Published values updated" if args.update else "PASS: regenerated values match the published ones")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
