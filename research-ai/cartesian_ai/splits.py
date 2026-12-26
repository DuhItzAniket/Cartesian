"""Deterministic train / validation / test split by hash of the canonical target.

`train.load_records_split` (the split behind the released v0/v1/v2/physics-45m checkpoints) shuffles
records and cuts 10% off. Records with the same target, or the same target written differently, then
land on both sides. Here the tier of a record is a pure function of its target:

  test_unseen_family     the generating family is withheld from training
  test_unseen_skeleton   the canonical skeleton is withheld; its family may be in training
  test_unseen_constants  the skeleton is in training, this exact set of constants is not
  val                    same rule as test_unseen_constants, disjoint hash range; for model selection
  train                  everything else

Because the tier depends on nothing else, two datasets from different seeds never leak into each
other. `test_unseen_constants` measures interpolation: a held-out constant 0.731 may have a training
neighbour 0.730. Only the other two test tiers ask for structures the model has not been trained on.

Skeletons ignore the sign and value of coefficients (see `canonical.py`), so `a q^2 + b q^4` and
`-a q^2 + b q^4` are one skeleton. Standard library only.
"""

from __future__ import annotations

import hashlib
import json
import sys
from array import array
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Sequence, Set, Tuple

_RESEARCH_AI_ROOT = Path(__file__).resolve().parent.parent
if str(_RESEARCH_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(_RESEARCH_AI_ROOT))

from cartesian_ai.canonical import record_canonical_form  # noqa: E402
from cartesian_ai.tokenizer import CartesianMathTokenizer  # noqa: E402

SCHEME_HASH = "canonical_target_hash_v1"
SCHEME_LEGACY = "legacy_random_v0"

TRAIN = "train"
VAL = "val"
TEST_CONSTANTS = "test_unseen_constants"
TEST_SKELETON = "test_unseen_skeleton"
TEST_FAMILY = "test_unseen_family"
TEST_TIERS = (TEST_CONSTANTS, TEST_SKELETON, TEST_FAMILY)
ALL_TIERS = (TRAIN, VAL) + TEST_TIERS


class HeldOutLeakError(RuntimeError):
    """Raised when training data contains a record the split reserves for evaluation."""


@dataclass(frozen=True)
class SplitConfig:
    val_ratio: float = 0.05
    test_ratio: float = 0.05
    # Fraction of skeletons (by hash) withheld in addition to `heldout_skeletons`.
    skeleton_ratio: float = 0.08
    heldout_families: Tuple[str, ...] = ("kdv_1d", "kepler_radial", "lemniscate", "log_diff")
    heldout_skeletons: Tuple[str, ...] = (
        "C*y+C*y_tt+C*y_xx",  # Klein-Gordon; its parts occur in wave and heat_decay
        "C*cos(C*q)+C*p^2+C*q^2+C",  # pendulum + spring; its parts occur in pendulum and harmonic
    )
    salt: str = "cartesian-split-v1"

    def __post_init__(self) -> None:
        if not (0.0 < self.val_ratio < 1.0 and 0.0 < self.test_ratio < 1.0 and self.val_ratio + self.test_ratio < 1.0):
            raise ValueError("val_ratio and test_ratio must be positive and sum to less than 1")
        if not 0.0 <= self.skeleton_ratio < 1.0:
            raise ValueError("skeleton_ratio must be in [0, 1)")

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["heldout_families"] = list(self.heldout_families)
        d["heldout_skeletons"] = list(self.heldout_skeletons)
        return d

    @staticmethod
    def from_dict(d: Dict[str, Any]) -> "SplitConfig":
        known = {k: v for k, v in d.items() if k in SplitConfig.__dataclass_fields__}
        unknown = set(d) - set(known)
        if unknown:
            raise ValueError(f"unknown split options: {sorted(unknown)}")
        for k in ("heldout_families", "heldout_skeletons"):
            if k in known:
                known[k] = tuple(known[k] or ())
        return SplitConfig(**known)


class Placement(NamedTuple):
    tier: str
    target_hash: int  # unsigned 64-bit hash of the canonical target
    skeleton: str


def _hash64(*parts: str) -> int:
    return int.from_bytes(hashlib.sha256("\x1f".join(parts).encode("utf-8")).digest()[:8], "big")


def place_record(rec: Dict[str, Any], cfg: SplitConfig, tokenizer: CartesianMathTokenizer) -> Placement:
    form = record_canonical_form(rec, tokenizer)
    target = _hash64("target", form.key)
    if rec.get("family") in cfg.heldout_families:
        tier = TEST_FAMILY
    elif (
        form.skeleton in cfg.heldout_skeletons
        or _hash64(cfg.salt, "skeleton", form.skeleton) / 2.0 ** 64 < cfg.skeleton_ratio
    ):
        tier = TEST_SKELETON
    else:
        u = _hash64(cfg.salt, "target", form.key) / 2.0 ** 64
        if u < cfg.test_ratio:
            tier = TEST_CONSTANTS
        elif u < cfg.test_ratio + cfg.val_ratio:
            tier = VAL
        else:
            tier = TRAIN
    return Placement(tier, target, form.skeleton)


def _input_hash(rec: Dict[str, Any]) -> bytes:
    return hashlib.sha256((json.dumps(rec["points"]) + rec["raster_u8_b64"] + rec["task"]).encode("utf-8")).digest()


class SplitResult(NamedTuple):
    records: Dict[str, List[Dict[str, Any]]]
    placements: Dict[str, List[Placement]]
    duplicates_dropped: Dict[str, int]


def split_records(
    records: Iterable[Dict[str, Any]],
    cfg: SplitConfig,
    tokenizer: Optional[CartesianMathTokenizer] = None,
    tiers: Sequence[str] = ALL_TIERS,
) -> SplitResult:
    """Partition records into tiers and drop duplicates.

    Held-out tiers keep one record per canonical target, so their size counts distinct laws. The
    training tier drops records with identical input and target and keeps different observations of
    one law. A withheld family whose skeleton also occurs in training would make the family tier
    meaningless, so that is an error.
    """
    tok = tokenizer or CartesianMathTokenizer()
    out: Dict[str, List[Dict[str, Any]]] = {t: [] for t in ALL_TIERS}
    places: Dict[str, List[Placement]] = {t: [] for t in ALL_TIERS}
    dropped = {t: 0 for t in ALL_TIERS}
    seen: Dict[str, Set[Any]] = {t: set() for t in ALL_TIERS}
    skeletons: Dict[str, Set[str]] = {t: set() for t in ALL_TIERS}
    for rec in records:
        p = place_record(rec, cfg, tok)
        skeletons[p.tier].add(p.skeleton)
        if p.tier not in tiers:
            continue
        key: Any = (p.target_hash, _input_hash(rec)) if p.tier == TRAIN else p.target_hash
        if key in seen[p.tier]:
            dropped[p.tier] += 1
            continue
        seen[p.tier].add(key)
        out[p.tier].append(rec)
        places[p.tier].append(p)
    visible = skeletons[TRAIN] | skeletons[VAL] | skeletons[TEST_CONSTANTS]
    leaked = visible & skeletons[TEST_FAMILY]
    if leaked:
        raise HeldOutLeakError(f"skeletons of withheld families also occur in training families: {sorted(leaked)}")
    return SplitResult(out, places, dropped)


def assert_trainable(records: Iterable[Dict[str, Any]], cfg: SplitConfig,
                     tokenizer: Optional[CartesianMathTokenizer] = None) -> List[int]:
    """Re-derive the tier of every record; raise unless all are `train`. Returns the target hashes."""
    tok = tokenizer or CartesianMathTokenizer()
    hashes = []
    for rec in records:
        p = place_record(rec, cfg, tok)
        if p.tier != TRAIN:
            raise HeldOutLeakError(f"record {rec.get('id')} belongs to {p.tier}; refusing to train on it")
        hashes.append(p.target_hash)
    return hashes


def pack_hashes(hashes: Iterable[int]) -> bytes:
    """Sorted distinct 64-bit hashes, little endian; stored in checkpoints for leak checks."""
    arr = array("Q", sorted(set(hashes)))
    if sys.byteorder != "little":
        arr.byteswap()
    return arr.tobytes()


def unpack_hashes(blob: bytes) -> Set[int]:
    arr = array("Q")
    arr.frombytes(blob)
    if sys.byteorder != "little":
        arr.byteswap()
    return set(arr)


def target_hash(rec: Dict[str, Any], tokenizer: CartesianMathTokenizer) -> int:
    return _hash64("target", record_canonical_form(rec, tokenizer).key)
