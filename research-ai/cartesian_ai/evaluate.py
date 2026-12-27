"""Held-out evaluation of a CartesiaNet checkpoint, with trivial and classical baselines.

    evaluate.py --checkpoint runs/X/checkpoints/best.pt --vault-root VAULT --dataset-id A,B --out r.json

Only records the checkpoint was not trained on are scored:

  * Checkpoints that carry a `split` (written by the current train.py): records are placed with that
    split and only the three test tiers are used. The validation tier selected `best.pt`, so it is
    not reported. As a second check, no scored target may be among the stored training targets.
  * Released v0/v1/v2/physics-45m checkpoints carry none. `--legacy-preset` (default: inferred from
    the dataset id in the checkpoint) regenerates their training corpus from the original seeds,
    checks it against predictions published with the model, and reproduces the random 10% split.
    Scored records were never trained on, but their target often was, so results are reported
    separately for targets that do and do not occur in training. This needs NumPy, because the
    original corpora were generated with it. `--legacy-fresh-seed` instead draws new records from the
    old generators; those carry no information about target overlap.

  * New checkpoints trained with `data.split.scheme: legacy_random_v0` are scored on that random split
    with its recorded ratio and seed, and only if the datasets reproduce the recorded training targets.

Methods:

  model               the first beam hypothesis
  model_reranked      the beam hypothesis whose refitted form explains the input best (ties go to the
                      beam order). It uses the input only, never the truth. There is no penalty for
                      extra terms, so a law that contains the true one is preferred to it.
  model_selected      structure-level beam search, then the hypothesis with the smallest information
                      criterion (misfit, number of constants, network prior); see `reranking.py`. The
                      rules are fixed beforehand on validation records: `--selection`
  model_recombined    the best subset, under the same criterion, of the terms in those hypotheses
                      (fields and trajectories; elsewhere equal to model_selected)

Baselines, given the same input as the model:

  constant_guess      the most frequent training skeleton of the task with typical constants
  nearest_neighbour   the target of the training record with the closest points and raster
  sparse_regression   best-subset least squares over a fixed library of candidate terms (fields and
                      trajectories only). The library contains every term the generators use.
  sparse_regression_ic  the same library with an information criterion tuned on validation records
  training_structures_ic  the same criterion over the list of structures that occur in the training records
                      given to the baselines; no network. It shows whether the network does more than
                      choose from a closed list.
  training_terms_ic   the same criterion over all combinations of the terms in those structures; no network
  true_structure_fit  constants refitted by least squares with the TRUE structure given; an upper
                      reference for constant accuracy, not a competitor

See `scoring.py` for the metrics. Intervals are 95%: Wilson for rates, percentile bootstrap over
records for medians. Records are drawn from one generator, so the intervals describe that generator
and not other data.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import random
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

try:
    import numpy as np
except ImportError:
    np = None  # type: ignore

try:
    import torch
except ImportError:
    torch = None  # type: ignore

_RESEARCH_AI_ROOT = Path(__file__).resolve().parent.parent
_REPO_ROOT = _RESEARCH_AI_ROOT.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai import data_factory, pde_data, physics_data  # noqa: E402
from cartesian_ai.checkpoint_io import load_checkpoint  # noqa: E402
from cartesian_ai.data_factory import (  # noqa: E402
    iter_dataset_records,
    parse_prefix_ids,
    sha256_file,
    verify_grammar_sequence,
)
from cartesian_ai.drive_vault import CartesianVault  # noqa: E402
from cartesian_ai.identification import reconstruct_field, sparse_regression  # noqa: E402
from cartesian_ai.reranking import (  # noqa: E402
    DEFAULT_RULES,
    Hypothesis,
    SelectionRules,
    TrainingStructures,
    choose,
    describe,
    load_rules,
    recombine,
    sparse_regression_ic,
    structure_beam,
    training_structures_ic,
    training_terms_ic,
)
from cartesian_ai.scoring import (  # noqa: E402
    CURVE_THRESHOLD,
    R2_THRESHOLD,
    build_equation,
    build_hamiltonian,
    data_misfit,
    encode_expression,
    record_kind,
    refine,
    score_prediction,
)
from cartesian_ai.splits import (  # noqa: E402
    SCHEME_HASH,
    SCHEME_LEGACY,
    TEST_TIERS,
    TRAIN,
    HeldOutLeakError,
    SplitConfig,
    pack_hashes,
    place_record,
    target_hash,
    unpack_hashes,
)
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402
from cartesian_ai.train import (  # noqa: E402
    adapt_points,
    build_model_config,
    corpus_digest,
    legacy_split_indices,
)

SEEN = "val_target_seen_in_training"
UNSEEN = "val_target_not_seen_in_training"
FRESH = "fresh_records_overlap_unknown"

# Generation parameters of the released runs, from notebooks 03 to 07. `known` lists records whose
# true expression was published with the model's predictions (benchmarks/results/).
LEGACY_PRESETS: Dict[str, Dict[str, Any]] = {
    "v0": {
        "dataset_id": "l4_multitask_v1", "disambiguate": False,
        "math": (15000, 2026), "physics": (5000, 2027),
        "known": {"symbolic_diff_000500": "(3 * (exp((-(0.73 * (x)^2))) * (-(1.46 * x))))",
                  "explicit_1d_003000": "(exp((-(0.39 * abs(x)))) * sin((3 * x)))"},
    },
    "v1": {
        "dataset_id": "l4_multitask_v1_200k", "disambiguate": False,
        "math": (150000, 202601), "physics": (50000, 202602),
        "known": {"symbolic_diff_002000": "(-2.51 * ((2 * x) / ((x)^2 + 1.65)))",
                  "explicit_1d_146088": "((0.87 * exp((-(1.35 * (x)^2)))) + -0.78)"},
    },
    "v2": {
        "dataset_id": "l4_multitask_v2_disambiguated_300k", "disambiguate": True,
        "math": (225000, 202611), "physics": (75000, 202612),
        "known": {"explicit_1d_220170": "(((-0.32 * (x ^ 3)) + (1.82 * x)) + -1.31)",
                  "symbolic_diff_220697": "(-2.13 * (-sin(((0.71 * x) + 0.73))))"},
    },
    "physics-45m": {
        "dataset_id": "l4_physics_v1_200k", "disambiguate": True,
        "math": (80000, 202621), "physics": (120000, 202622),
        "known": {"pde_heat_115116": "u_t = (0.569 * diff_x(diff_x(y)))",
                  "pde_wave_115609": "u_tt = (3.172 * diff_x(diff_x(y)))",
                  "explicit_1d_075000": "(((0.08 * (x ^ 3)) + (-1.07 * x)) + -1.11)"},
    },
    "prover-65m": {
        "dataset_id": "l4_prover_multitask_v2_200k", "disambiguate": True,
        "math": (140000, 202631), "physics": (60000, 202632), "known": {},
    },
}


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------


def wilson_interval(successes: int, n: int, z: float = 1.959964) -> Tuple[float, float]:
    """95% score interval for a proportion; informative at 0/n and n/n, unlike the bootstrap."""
    if n == 0:
        return (0.0, 1.0)
    p = successes / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (max(0.0, centre - half), min(1.0, centre + half))


def median(values: Sequence[float]) -> float:
    s = sorted(values)
    mid = len(s) // 2
    if len(s) % 2:
        return s[mid]
    if math.isinf(s[mid - 1]) or math.isinf(s[mid]):
        return s[mid - 1]
    return 0.5 * (s[mid - 1] + s[mid])


def bootstrap_median_interval(values: Sequence[float], resamples: int, seed: int) -> Tuple[float, float]:
    """95% percentile bootstrap interval of the median."""
    rng = random.Random(seed)
    n = len(values)
    stats = sorted(median(rng.choices(values, k=n)) for _ in range(resamples))
    return (stats[int(0.025 * (resamples - 1))], stats[int(math.ceil(0.975 * (resamples - 1)))])


def _json_number(v: float) -> Any:
    if math.isinf(v):
        return "inf" if v > 0 else "-inf"
    return float(f"{v:.6g}")


def _rate(flags: Sequence[bool]) -> Dict[str, Any]:
    k, n = sum(flags), len(flags)
    lo, hi = wilson_interval(k, n)
    return {"count": k, "n": n, "rate": round(k / n, 4), "ci95": [round(lo, 4), round(hi, 4)]}


def _median(values: Sequence[float], resamples: int) -> Dict[str, Any]:
    lo, hi = bootstrap_median_interval(values, resamples, seed=20260)
    return {"n": len(values), "median": _json_number(median(values)), "ci95": [_json_number(lo), _json_number(hi)]}


def summarize(rows: Sequence[Dict[str, Any]], resamples: int) -> Dict[str, Any]:
    """Aggregate score rows. Failed predictions count as failures in every rate and as r2 = -inf."""
    out: Dict[str, Any] = {"num_records": len(rows)}
    for key in ("valid", "exact_tokens", "exact_canonical", "skeleton_match"):
        out[key] = _rate([bool(r[key]) for r in rows])
    recovered = [r["recovered"] for r in rows if r["recovered"] is not None]
    if recovered:
        out["recovered"] = _rate(recovered)
    for key in ("r2_raw", "r2_refined"):
        vals = [r[key] for r in rows if r[key] is not None]
        if vals:
            out[key] = _median(vals, resamples)
            out[f"{key}_at_least_{R2_THRESHOLD}"] = _rate([v >= R2_THRESHOLD for v in vals])
    for key in ("coefficient_error_raw", "coefficient_error_refined"):
        vals = [r[key] for r in rows if r[key] is not None]
        if vals:  # defined only where the skeleton is right; n says how often
            out[key] = _median(vals, resamples)
    dist = [r["curve_distance_refined"] for r in rows if r["curve_distance_refined"] is not None]
    if dist:
        out["curve_distance_refined"] = _median(dist, resamples)
    return out


def summarize_groups(rows: Sequence[Dict[str, Any]], resamples: int) -> Dict[str, Any]:
    out = {"overall": summarize(rows, resamples), "by_sample_type": {}}
    for st in sorted({r["sample_type"] for r in rows}):
        out["by_sample_type"][st] = summarize([r for r in rows if r["sample_type"] == st], resamples)
    levels = sorted({r["noise_level"] for r in rows if r["noise_level"] is not None})
    if len(levels) > 1:
        out["by_noise_level"] = {
            f"{v:g}": summarize([r for r in rows if r["noise_level"] == v], resamples) for v in levels
        }
    return out


# ---------------------------------------------------------------------------
# Choosing held-out records
# ---------------------------------------------------------------------------


class RecordPool:
    """Keep the `limit` records with the smallest key per group: a fixed pseudo-random sample."""

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self.items: Dict[Any, List[Tuple[int, Dict[str, Any]]]] = {}
        self.seen: Dict[Any, set] = {}

    def add(self, group: Any, key: int, rec: Dict[str, Any], unique: bool) -> None:
        if unique:
            known = self.seen.setdefault(group, set())
            if key in known:
                return
            known.add(key)
        bucket = self.items.setdefault(group, [])
        bucket.append((key, rec))
        if len(bucket) >= 2 * self.limit + 16:
            self._shrink(group)

    def _shrink(self, group: Any) -> None:
        self.items[group] = sorted(self.items[group], key=lambda kr: (kr[0], str(kr[1]["id"])))[: self.limit]

    def records(self, group: Any) -> List[Dict[str, Any]]:
        self._shrink(group)
        return [r for _, r in self.items[group]]


def _id_key(rec: Dict[str, Any]) -> int:
    return int.from_bytes(hashlib.sha256(str(rec["id"]).encode()).digest()[:8], "big")


def select_hash_split(
    dataset_dirs: Sequence[Path], split: Dict[str, Any], per_type: int, train_limit: int, tok: CartesianMathTokenizer
) -> Tuple[Dict[str, List[Dict[str, Any]]], List[Dict[str, Any]], Dict[str, Any]]:
    cfg = SplitConfig.from_dict(split["config"])
    trained = unpack_hashes(split["train_target_hashes"])
    test, train = RecordPool(per_type), RecordPool(max(1, train_limit))
    available = {t: set() for t in TEST_TIERS}
    for d in dataset_dirs:
        for rec in iter_dataset_records(d):
            p = place_record(rec, cfg, tok)
            if p.tier in TEST_TIERS:
                if p.target_hash in trained:
                    raise HeldOutLeakError(f"{rec['id']}: held-out target is among the checkpoint's training targets")
                available[p.tier].add(p.target_hash)
                test.add((p.tier, rec["sample_type"]), p.target_hash, rec, unique=True)
            elif p.tier == TRAIN and p.target_hash in trained:
                train.add("train", _id_key(rec), rec, unique=False)
    groups = {t: [r for key in sorted(test.items) if key[0] == t for r in test.records(key)]
              for t in TEST_TIERS}
    info = {"distinct_heldout_targets_available": {t: len(v) for t, v in available.items()}}
    return {t: g for t, g in groups.items() if g}, train.records("train") if "train" in train.items else [], info


def preset_directories(vault: CartesianVault, preset: str) -> List[Path]:
    """The merged corpus if the vault has it, otherwise its two parts, generated if missing."""
    spec = LEGACY_PRESETS[preset]
    merged = vault.root / "datasets" / spec["dataset_id"]
    if (merged / "manifest.json").exists():
        return [merged]
    if np is None:
        raise RuntimeError("regenerating a released corpus needs NumPy: the original was generated with it")
    parts = []
    for part, generate in (("math", data_factory.generate_dataset), ("physics", pde_data.generate_pde_dataset)):
        name = f"{spec['dataset_id']}__{part}"
        path = vault.root / "datasets" / name
        n, seed = spec[part]
        if not (path / "manifest.json").exists():
            print(f"[Evaluate] Regenerating {n} {part} records (seed {seed}) -> {path}", flush=True)
            extra = {"disambiguate_tasks": spec["disambiguate"]} if part == "math" else {}
            generate(vault, name, num_samples=n, shard_size=5000, seed=seed, **extra)
        parts.append(path)
    return parts


def select_legacy_split(
    dataset_dirs: Sequence[Path], known: Dict[str, str], per_type: int, train_limit: int, tok: CartesianMathTokenizer,
    val_ratio: float = 0.1, seed: int = 2026, recorded_train_targets: Optional[bytes] = None,
) -> Tuple[Dict[str, List[Dict[str, Any]]], List[Dict[str, Any]], Dict[str, Any]]:
    """Reproduce the random split of train.load_records_split without loading the corpus."""
    total = sum(json.loads((d / "manifest.json").read_text(encoding="utf-8"))["total_samples"] for d in dataset_dirs)
    val = set(legacy_split_indices(total, val_ratio, seed)[0])
    trained: set = set()
    held: List[Tuple[int, Dict[str, Any]]] = []
    train = RecordPool(max(1, train_limit))
    confirmed = 0
    pos = 0
    for d in dataset_dirs:
        for rec in iter_dataset_records(d):
            if rec["id"] in known:
                if known[rec["id"]] != rec["expression_infix"]:
                    raise RuntimeError(
                        f"{rec['id']}: regenerated {rec['expression_infix']!r}, published {known[rec['id']]!r}; "
                        "this is not the corpus the checkpoint was trained on"
                    )
                confirmed += 1
            h = target_hash(rec, tok)
            if pos in val:
                held.append((h, rec))
            else:
                trained.add(h)
                train.add("train", _id_key(rec), rec, unique=False)
            pos += 1
    if confirmed != len(known):
        raise RuntimeError(f"only {confirmed} of {len(known)} published records found in the corpus")
    if recorded_train_targets is not None and pack_hashes(trained) != recorded_train_targets:
        raise HeldOutLeakError(
            f"the random split of {[d.name for d in dataset_dirs]} does not give the training targets recorded in the "
            "checkpoint; pass --dataset-id with the original datasets in the original order"
        )
    test = RecordPool(per_type)
    counts: Dict[str, Dict[str, int]] = {}
    for h, rec in held:
        group = SEEN if h in trained else UNSEEN
        c = counts.setdefault(rec["sample_type"], {SEEN: 0, UNSEEN: 0})
        c[group] += 1
        test.add((group, rec["sample_type"]), _id_key(rec), rec, unique=False)
    groups = {g: [r for key in sorted(test.items) if key[0] == g for r in test.records(key)] for g in (UNSEEN, SEEN)}
    info = {
        "validation_records": len(held),
        "validation_records_by_target_overlap": counts,
        "published_records_confirmed": confirmed,
    }
    return {g: r for g, r in groups.items() if r}, train.records("train"), info


def fresh_legacy_records(preset: str, seed: int, per_type: int) -> List[Dict[str, Any]]:
    used = {s for spec in LEGACY_PRESETS.values() for s in (spec["math"][1], spec["physics"][1])}
    if seed in used:
        raise ValueError(f"seed {seed} generated a released training corpus; choose another")
    tok, rng = CartesianMathTokenizer(), random.Random(seed)
    disamb = LEGACY_PRESETS[preset]["disambiguate"]
    makers: Dict[str, Callable[[int], Dict[str, Any]]] = {
        "explicit_1d": lambda i: data_factory.generate_explicit_1d_sample(i, rng, tok, disambiguate_tasks=disamb),
        "implicit_2d": lambda i: data_factory.generate_implicit_2d_sample(i, rng, tok),
        "symbolic_diff": lambda i: data_factory.generate_symbolic_diff_sample(i, rng, tok, disambiguate_tasks=disamb),
        "pde_heat": lambda i: pde_data.generate_heat_pde_sample(i, rng, tok),
        "pde_wave": lambda i: pde_data.generate_wave_pde_sample(i, rng, tok),
        "pde_burgers": lambda i: pde_data.generate_burgers_pde_sample(i, rng, tok),
    }
    for system in ("nonlinear_pendulum", "harmonic_oscillator", "anharmonic_oscillator"):
        makers[system] = lambda i, s=system: pde_data.generate_hamiltonian_ode_sample(i, rng, tok, s)
    out = []
    for name, make in makers.items():
        for i in range(per_type):
            for _ in range(64):  # the old generators reject some draws by assertion
                try:
                    rec = make(i)
                    break
                except (AssertionError, ValueError, ZeroDivisionError, OverflowError):
                    continue
            else:
                raise RuntimeError(f"could not generate a {name} record")
            rec["id"] = f"fresh_{rec['id']}"
            out.append(rec)
    return out


# ---------------------------------------------------------------------------
# Baselines
# ---------------------------------------------------------------------------


class ConstantGuess:
    """Per task: the most frequent training skeleton, and the record of it closest to the median constants."""

    def __init__(self, train: Sequence[Dict[str, Any]], tok: CartesianMathTokenizer) -> None:
        from cartesian_ai.canonical import record_canonical_form

        by_task: Dict[int, Dict[str, List[Tuple[Tuple[float, ...], List[int]]]]] = {}
        for rec in train:
            f = record_canonical_form(rec, tok)
            by_task.setdefault(rec["token_ids"][1], {}).setdefault(f.skeleton, []).append((f.constants, rec["token_ids"]))
        self.guess: Dict[int, List[int]] = {}
        for task, skeletons in by_task.items():
            members = max(sorted(skeletons.items()), key=lambda kv: len(kv[1]))[1]
            centre = [median(col) for col in zip(*(c for c, _ in members))]
            spread = [max(median([abs(v - m) for v in col]), 1e-9) for col, m in zip(zip(*(c for c, _ in members)), centre)]
            self.guess[task] = min(
                members, key=lambda cm: sum(abs(v - m) / s for v, m, s in zip(cm[0], centre, spread))
            )[1]

    def __call__(self, rec: Dict[str, Any]) -> Optional[List[int]]:
        return self.guess.get(rec["token_ids"][1])


class NearestNeighbour:
    """Euclidean distance on standardized points and an 8x8 block-averaged raster, within the same task."""

    def __init__(self, train: Sequence[Dict[str, Any]]) -> None:
        self.tables: Dict[int, Any] = {}
        groups: Dict[int, List[Dict[str, Any]]] = {}
        for rec in train:
            groups.setdefault(rec["token_ids"][1], []).append(rec)
        for task, recs in groups.items():
            x = np.stack([self._features(r) for r in recs])
            mean, std = x.mean(0), x.std(0) + 1e-6
            self.tables[task] = ((x - mean) / std, mean, std, recs)

    @staticmethod
    def _features(rec: Dict[str, Any]) -> Any:
        raster = data_factory.decode_raster_numpy(rec["raster_u8_b64"], rec.get("raster_shape", [64])[0])
        n = raster.shape[0] // 8
        pts = np.asarray(sorted(adapt_points(rec["points"], 3)), dtype=np.float64)
        pts = np.sign(pts) * np.log1p(np.abs(pts))
        return np.concatenate([pts.ravel(), raster.reshape(8, n, 8, n).mean((1, 3)).ravel()]).astype(np.float32)

    def __call__(self, rec: Dict[str, Any]) -> Optional[List[int]]:
        table = self.tables.get(rec["token_ids"][1])
        if table is None:
            return None
        x, mean, std, recs = table
        d = ((x - (self._features(rec) - mean) / std) ** 2).sum(1)
        return recs[int(d.argmin())]["token_ids"]


def sparse_regression_ids(rec: Dict[str, Any], tok: CartesianMathTokenizer, field: Any) -> Optional[List[int]]:
    law = sparse_regression(rec, field=field)
    if law is None:
        return None
    expr = (
        build_equation(law.lead, law.terms, law.coefficients)
        if law.lead is not None
        else build_hamiltonian(law.coefficients, law.terms)
    )
    try:
        return encode_expression(expr, rec["task"], tok)
    except ValueError:  # a coefficient outside the tokenizer's range
        return None


def true_structure_ids(rec: Dict[str, Any], tok: CartesianMathTokenizer, field: Any) -> Optional[List[int]]:
    expr = refine(rec, parse_prefix_ids(rec["token_ids"], tok), field)
    try:
        return encode_expression(expr, rec["task"], tok) if expr is not None else None
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------


def load_model(checkpoint_path: Path, device: Any) -> Tuple[Any, Any, Dict[str, Any]]:
    """Build the network from the configuration stored in the checkpoint."""
    from cartesian_ai.model_spec import CartesiaNetV0

    tok = CartesianMathTokenizer()
    ckpt = load_checkpoint(checkpoint_path, device)
    if "config" not in ckpt or "model_state_dict" not in ckpt:
        raise ValueError(f"{checkpoint_path} is not a train.py checkpoint")
    model_cfg = build_model_config(ckpt["config"], tok)
    model = CartesiaNetV0(model_cfg).to(device)
    model.load_state_dict(ckpt["model_state_dict"])
    model.eval()
    return model, model_cfg, ckpt


class ModelPredictor:
    """Beam search with the network; hypotheses of the latest record are kept for reranking."""

    def __init__(self, model: Any, model_cfg: Any, tok: CartesianMathTokenizer, device: Any, beam_size: int) -> None:
        self.model, self.cfg, self.tok, self.device, self.beam_size = model, model_cfg, tok, device, beam_size
        self._last: Tuple[Any, List[List[int]]] = (None, [])
        self._structures: Tuple[Any, List[Hypothesis]] = (None, [])

    def tensors(self, rec: Dict[str, Any]) -> Tuple[Any, Any]:
        from cartesian_ai.train import CartesianSymbolicDataset

        item = CartesianSymbolicDataset([rec], self.cfg.max_seq_len, self.cfg.raster_size, self.cfg.num_numeric_dims)[0]
        return item["points"].to(self.device), item["raster"].to(self.device)

    def structure_hypotheses(self, rec: Dict[str, Any], beam_size: int) -> List[Tuple[float, List[int]]]:
        points, raster = self.tensors(rec)
        return structure_beam(self.model, self.tok, points, raster, rec["token_ids"][1], self.cfg.max_seq_len, beam_size)

    def _described(self, rec: Dict[str, Any], field: Any, beam_size: int) -> List[Hypothesis]:
        if self._structures[0] != rec["id"]:
            self._structures = (rec["id"], describe(rec, self.structure_hypotheses(rec, beam_size), self.tok, field))
        return self._structures[1]

    def selected(self, rec: Dict[str, Any], field: Any, rules: SelectionRules) -> List[int]:
        return choose(rec, self._described(rec, field, rules.select.beam_size), rules.select).ids

    def recombined(self, rec: Dict[str, Any], field: Any, rules: SelectionRules) -> List[int]:
        return recombine(rec, self._described(rec, field, rules.select.beam_size), self.tok, rules, field)

    def hypotheses(self, rec: Dict[str, Any]) -> List[List[int]]:
        from cartesian_ai.train import beam_hypotheses

        if self._last[0] != rec["id"]:
            points, raster = self.tensors(rec)
            seqs = beam_hypotheses(
                self.model, self.tok, points, raster, rec["token_ids"][1],
                max_seq_len=self.cfg.max_seq_len, beam_size=self.beam_size,
            )
            self._last = (rec["id"], seqs)
        return self._last[1]

    def first(self, rec: Dict[str, Any], _field: Any = None) -> List[int]:
        return self.hypotheses(rec)[0]

    def reranked(self, rec: Dict[str, Any], field: Any = None) -> List[int]:
        seqs = [s for s in self.hypotheses(rec) if verify_grammar_sequence(s, self.tok)] or self.hypotheses(rec)[:1]
        if len(seqs) == 1:
            return seqs[0]
        return min(seqs, key=lambda s: data_misfit(rec, parse_prefix_ids(s, self.tok), field))


# ---------------------------------------------------------------------------
# Cartesian-SR-Bench with the network in the loop
# ---------------------------------------------------------------------------


def sr_bench_records(bench_path: Path, num_dims: int) -> Tuple[List[Dict[str, Any]], List[Dict[str, str]]]:
    """Turn the benchmark problems into model inputs. Returns (records, problems left out with reason).

    The network receives observations only. Track 3 needs a time axis, so 2-column models skip it.
    """
    from cartesian_ai.eval_closed_loop import _sample_implicit_roots

    tok = CartesianMathTokenizer()
    laws = {
        "heat_pde": ("heat", ("D",)), "wave_pde": ("wave", ("c2",)), "burgers_pde": ("burgers", ("nu", "lam")),
        "klein_gordon_pde": ("klein_gordon", ("c2", "m2")), "pendulum_hamiltonian": ("pendulum", ("w2",)),
        "harmonic_hamiltonian": ("harmonic", ("a",)), "duffing_hamiltonian": ("duffing", ("a", "b")),
        "kepler_potential": ("kepler_radial", ("b", "a")),
    }
    records, skipped = [], []
    for prob in json.loads(bench_path.read_text(encoding="utf-8"))["problems"]:
        rng = random.Random(f"sr-bench:{prob['id']}")
        if prob["track"] == "differential_physics":
            if num_dims != 3:
                skipped.append({"id": prob["id"], "reason": "the model has no time input"})
                continue
            system, names = laws[prob["law_kind"]]
            rec = physics_data.generate_physics_sample(0, rng, tok, system, 0.0, dict(zip(names, prob["true_params"])))
        else:
            ids = tok.encode_prefix(prob["ground_truth_prefix"], task=prob["task"])
            expr = parse_prefix_ids(ids, tok)
            rec = {"task": prob["task"], "token_ids": ids, "raster_shape": [64, 64], "noise_level": 0.0}
            if prob["track"] == "classical_physics":
                lo, hi = prob["domain"]
                xs = [lo + (hi - lo) * (i + 0.5) / 64.0 for i in range(64)]
                rec["sample_type"] = "explicit_1d"
                rec["points"] = [[round(x, 5), round(expr.eval_scalar(x), 5)] for x in xs]
                raster = data_factory.rasterize_explicit_1d(expr)
            else:
                # (g)^2 = 0 and g = 0 are the same curve; g changes sign, which the rasterizer needs.
                simple = expr.arg if isinstance(expr, data_factory.Unary) and expr.op == "sq" else expr
                drawn = data_factory.rasterize_and_sample_implicit_2d(simple, rng=rng)
                if drawn is None:
                    skipped.append({"id": prob["id"], "reason": "the curve could not be rasterized"})
                    continue
                raster = drawn[0]
                roots = _sample_implicit_roots(prob, rng, n_pts=64)
                roots += [rng.choice(roots) for _ in range(64 - len(roots))]
                rec["sample_type"] = "implicit_2d"
                rec["points"] = [[round(x, 5), round(y, 5)] for x, y in roots]
            rec["raster_u8_b64"] = data_factory.encode_raster_u8(raster)
        rec.update(id=prob["id"], family=prob["track"], expression_infix=prob["infix"])
        records.append(rec)
    return records, skipped


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------


def applies(name: str, rec: Dict[str, Any]) -> bool:
    kind = record_kind(rec)
    if name in ("sparse_regression", "sparse_regression_ic", "training_structures_ic", "training_terms_ic"):
        return kind in ("field", "trajectory")
    if name in ("true_structure_fit", "model_reranked", "model_selected", "model_recombined"):
        return kind != "field_without_time"
    return True


def score_all(
    records: Sequence[Dict[str, Any]],
    predictors: Dict[str, Callable[[Dict[str, Any], Any], Optional[List[int]]]],
    tok: CartesianMathTokenizer,
    label: str,
) -> Iterator[Tuple[str, Dict[str, Any]]]:
    """Yield (method, score row) for every record and every method that applies to it."""
    for i, rec in enumerate(records):
        field = reconstruct_field(rec) if record_kind(rec) == "field" else None
        for name, predict in predictors.items():
            if not applies(name, rec):
                continue
            ids = predict(rec, field)
            row = score_prediction(rec, ids if ids is not None else [], tok, field)
            row.update(id=rec["id"], sample_type=rec["sample_type"], noise_level=rec.get("noise_level"),
                       truth=rec["expression_infix"])
            yield name, row
        if (i + 1) % 100 == 0:
            print(f"[Evaluate] {label}: {i + 1}/{len(records)}", flush=True)


def run_evaluation(args: argparse.Namespace) -> Dict[str, Any]:
    if torch is None or np is None:
        raise RuntimeError("evaluate.py needs PyTorch and NumPy")
    device = torch.device(args.device or ("cuda" if torch.cuda.is_available() else "cpu"))
    tok = CartesianMathTokenizer()
    model, model_cfg, ckpt = load_model(args.checkpoint, device)
    vault = CartesianVault(root=args.vault_root)
    split = ckpt.get("split")
    # The configuration holds the default dataset; --dataset-id may have replaced it for the run.
    trained_on = (
        ",".join(split["dataset_ids"]) if split is not None else str(ckpt["config"].get("data", {}).get("dataset_id", ""))
    )
    report: Dict[str, Any] = {
        "report": "CartesiaNet held-out evaluation",
        "evaluated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "checkpoint": {
            "file": args.checkpoint.name,
            "sha256": sha256_file(args.checkpoint),
            "step": int(ckpt.get("step", 0)),
            "num_parameters": sum(p.numel() for p in model.parameters()),
            "num_numeric_dims": model_cfg.num_numeric_dims,
            "experiment_name": ckpt["config"].get("experiment_name"),
            "data_warnings": ckpt.get("data_warnings", []),
        },
        "decoding": {"method": "grammar-constrained beam search", "beam_size": args.beam_size},
        "thresholds": {"r2": R2_THRESHOLD, "curve_distance": CURVE_THRESHOLD},
        "intervals": f"95%: Wilson for rates, percentile bootstrap ({args.bootstrap} resamples) for medians",
    }

    use_baselines = not args.no_baselines
    train_limit = args.baseline_train_limit if use_baselines else 0
    preset = args.legacy_preset
    trained_preset = next((k for k, v in LEGACY_PRESETS.items() if v["dataset_id"] == trained_on), None)
    if preset is not None and trained_preset not in (None, preset):
        raise ValueError(f"the checkpoint was trained on the {trained_preset} corpus, not on {preset}")
    if preset is None and (split is None or split["scheme"] == SCHEME_LEGACY):
        preset = trained_preset
    if split is not None and split["scheme"] == SCHEME_HASH:
        if args.legacy_preset or args.legacy_fresh_seed is not None:
            raise ValueError("this checkpoint records a hash split; legacy options do not apply")
        ids = args.dataset_id or ",".join(split["dataset_ids"])
        dirs = [vault.root / "datasets" / d.strip() for d in ids.split(",") if d.strip()]
        groups, train_records, info = select_hash_split(dirs, split, args.per_type, train_limit, tok)
        info["same_corpus_as_training"] = corpus_digest(dirs) == split["corpus_sha256"]
        report["split"] = {k: v for k, v in split.items() if k != "train_target_hashes"}
    elif args.legacy_fresh_seed is not None:
        if preset is None:
            raise ValueError("--legacy-fresh-seed needs --legacy-preset for this checkpoint")
        groups = {FRESH: fresh_legacy_records(preset, args.legacy_fresh_seed, args.per_type)}
        train_records, info = [], {"generator_seed": args.legacy_fresh_seed}
        report["split"] = {"scheme": "fresh_records", "preset": preset}
    else:
        # A random split is a list of record positions, so it means nothing on any other corpus.
        known: Dict[str, str] = LEGACY_PRESETS[preset]["known"] if preset is not None else {}
        recorded = split["config"] if split is not None else {"val_ratio": 0.1, "seed": int(ckpt["config"].get("seed", 2026))}
        ids = args.dataset_id or (",".join(split["dataset_ids"]) if split is not None and preset is None else None)
        if ids:
            dirs = [vault.root / "datasets" / d.strip() for d in ids.split(",") if d.strip()]
        elif preset is not None:
            dirs = preset_directories(vault, preset)
        else:
            raise ValueError(
                f"the checkpoint records no split and its dataset {trained_on!r} is not a released preset; pass "
                f"--legacy-preset {{{','.join(LEGACY_PRESETS)}}} or --dataset-id with the original corpus"
            )
        groups, train_records, info = select_legacy_split(
            dirs, known, args.per_type, train_limit, tok, recorded["val_ratio"], recorded["seed"],
            split["train_target_hashes"] if split is not None else None,
        )
        info["corpus_confirmed"] = split is not None or bool(known)
        report["split"] = {"scheme": SCHEME_LEGACY, "preset": preset, **recorded}
    report["selection"] = {"max_records_per_group_and_sample_type": args.per_type, **info}
    if not groups:
        raise RuntimeError("no held-out records found in the given datasets")

    network = ModelPredictor(model, model_cfg, tok, device, args.beam_size)
    predictors: Dict[str, Callable[[Dict[str, Any], Any], Optional[List[int]]]] = {"model": network.first}
    if args.beam_size > 1:
        predictors["model_reranked"] = network.reranked
    rules = load_rules(args.selection) if args.selection else DEFAULT_RULES
    report["selection_rules"] = {**asdict(rules), "source": args.selection.name if args.selection else "reranking.DEFAULT_RULES"}
    predictors["model_selected"] = lambda r, f: network.selected(r, f, rules)
    predictors["model_recombined"] = lambda r, f: network.recombined(r, f, rules)
    if use_baselines:
        if train_records:
            constant, nearest = ConstantGuess(train_records, tok), NearestNeighbour(train_records)
            predictors["constant_guess"] = lambda r, f: constant(r)
            predictors["nearest_neighbour"] = lambda r, f: nearest(r)
            structures = TrainingStructures(tok)
            for rec in train_records:
                structures.add(rec)
            predictors["training_structures_ic"] = lambda r, f: training_structures_ic(r, structures, tok, rules, f)
            predictors["training_terms_ic"] = lambda r, f: training_terms_ic(r, structures, tok, rules, f)
            report["selection"]["baseline_training_records"] = len(train_records)
            report["selection"]["baseline_training_structures"] = structures.counts()
        predictors["sparse_regression"] = lambda r, f: sparse_regression_ids(r, tok, f)
        predictors["sparse_regression_ic"] = lambda r, f: sparse_regression_ic(r, tok, rules, f)
        predictors["true_structure_fit"] = lambda r, f: true_structure_ids(r, tok, f)

    report["results"] = {}
    all_rows = []
    for group, records in groups.items():
        by_method: Dict[str, List[Dict[str, Any]]] = {}
        for name, row in score_all(records, predictors, tok, group):
            by_method.setdefault(name, []).append(row)
            all_rows.append({"group": group, "method": name, **row})
        report["results"][group] = {name: summarize_groups(rows, args.bootstrap) for name, rows in by_method.items()}
    if args.sr_bench:
        report["sr_bench"] = _run_sr_bench(args.sr_bench, model_cfg.num_numeric_dims,
            {k: v for k, v in predictors.items() if k in ("model", "model_selected", "model_recombined")}, tok, split, args.bootstrap)
    if args.rows_out:
        args.rows_out.parent.mkdir(parents=True, exist_ok=True)
        with args.rows_out.open("w", encoding="utf-8") as f:
            for row in all_rows:
                f.write(json.dumps({k: _json_number(v) if isinstance(v, float) else v for k, v in row.items()}) + "\n")
    return report


def _run_sr_bench(path: Path, num_dims: int, predictors: Dict[str, Callable[..., Any]], tok: CartesianMathTokenizer,
                  split: Optional[Dict[str, Any]], resamples: int) -> Dict[str, Any]:
    records, skipped = sr_bench_records(path, num_dims)
    trained = unpack_hashes(split["train_target_hashes"]) if split else None
    by_method: Dict[str, List[Dict[str, Any]]] = {}
    for name, row in score_all(records, predictors, tok, "sr-bench"):
        by_method.setdefault(name, []).append(row)
    return {
        "description": "Network predictions from observations only; the true structure is not given.",
        "num_problems": len(records) + len(skipped),
        "not_run": skipped,
        "targets_in_training": None if trained is None else sum(target_hash(r, tok) in trained for r in records),
        "summary": summarize(by_method["model"], resamples),
        "problems": [
            {k: _json_number(v) if isinstance(v, float) else v for k, v in row.items()} for row in by_method["model"]
        ],
        "other_methods": {
            name: {"summary": summarize(rows, resamples), "recovered_ids": [r["id"] for r in rows if r["recovered"]]}
            for name, rows in by_method.items() if name != "model"
        },
    }


def _gate_value(report: Dict[str, Any], path: str) -> float:
    node: Any = report["results"]
    for part in path.split("/"):
        if not isinstance(node, dict) or part not in node:
            raise ValueError(f"--require: no value {path!r} in the report (failed at {part!r})")
        node = node[part]
    if isinstance(node, dict):
        node = node["rate"] if "rate" in node else node["median"]
    return float(node)


def print_table(report: Dict[str, Any]) -> None:
    """Counts, and median relative coefficient errors before and after refinement where the skeleton is right."""

    def rate(s: Dict[str, Any], key: str) -> str:
        return f"{s[key]['count']}/{s[key]['n']}" if key in s else "-"

    def error(s: Dict[str, Any], key: str) -> str:
        return f"{s[key]['median']:.2g}" if key in s else "-"

    for group, methods in report["results"].items():
        print(f"\n{group}")
        print(f"  {'method':<20}{'n':>5}{'exact':>10}{'skeleton':>11}{'recovered':>11}{'raw err':>10}{'refined err':>13}")
        for name, res in methods.items():
            s = res["overall"]
            print(f"  {name:<20}{s['num_records']:>5}{rate(s, 'exact_canonical'):>10}{rate(s, 'skeleton_match'):>11}"
                  f"{rate(s, 'recovered'):>11}{error(s, 'coefficient_error_raw'):>10}"
                  f"{error(s, 'coefficient_error_refined'):>13}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Held-out evaluation of a CartesiaNet checkpoint.")
    p.add_argument("--checkpoint", type=Path, required=True)
    p.add_argument("--vault-root", default=None, help="Vault holding datasets/ (Drive or local).")
    p.add_argument("--dataset-id", default=None, help="Comma-separated datasets; default: those used in training.")
    p.add_argument("--legacy-preset", choices=sorted(LEGACY_PRESETS), default=None,
                   help="Released run whose corpus and random split to regenerate.")
    p.add_argument("--legacy-fresh-seed", type=int, default=None,
                   help="Score new records from the old generators instead of regenerating the corpus.")
    p.add_argument("--per-type", type=int, default=40, help="Largest number of records per tier and sample type.")
    p.add_argument("--beam-size", type=int, default=3)
    p.add_argument("--selection", type=Path, default=None,
                   help="Rules written by reranking.py from the validation tier; default: reranking.DEFAULT_RULES.")
    p.add_argument("--bootstrap", type=int, default=2000, help="Bootstrap resamples.")
    p.add_argument("--baseline-train-limit", type=int, default=20000, help="Training records given to the baselines.")
    p.add_argument("--no-baselines", action="store_true")
    p.add_argument("--sr-bench", type=Path, default=None, help="Also run the network on this cartesian_sr_bench.json.")
    p.add_argument("--device", default=None)
    p.add_argument("--out", type=Path, default=None, help="Report JSON.")
    p.add_argument("--rows-out", type=Path, default=None, help="Per-record scores, one JSON object per line.")
    p.add_argument("--require", action="append", default=[], metavar="PATH>=VALUE",
                   help="Exit with status 1 unless this holds, e.g. "
                        "'test_unseen_constants/model/overall/skeleton_match>=0.9'. Repeatable.")
    args = p.parse_args(argv)
    if args.per_type < 1 or args.bootstrap < 100 or args.beam_size < 1:
        p.error("--per-type and --beam-size must be positive and --bootstrap at least 100")
    gates = []
    for g in args.require:
        path, sep, value = g.partition(">=")
        try:
            gates.append((path.strip(), float(value)))
        except ValueError:
            sep = ""
        if not sep:
            p.error(f"--require expects PATH>=VALUE, got {g!r}")

    report = run_evaluation(args)
    failed = []
    report["gates"] = []
    for path, bound in gates:
        value = _gate_value(report, path)
        report["gates"].append({"metric": path, "required": bound, "value": _json_number(value), "met": value >= bound})
        if not value >= bound:
            failed.append(f"{path} = {value:.4g} < {bound:g}")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print_table(report)
    if "sr_bench" in report:
        s = report["sr_bench"]
        r = s["summary"]["recovered"]
        print(f"\nCartesian-SR-Bench from observations: {r['count']}/{s['num_problems']} recovered "
              f"({len(s['not_run'])} not run)")
    for f in failed:
        print(f"[Evaluate] GATE FAILED: {f}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
