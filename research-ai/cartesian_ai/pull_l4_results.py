"""Copy training logs of the NVIDIA L4 runs from Google Drive and check that a `.ctsn` file loads.

Reads `/Cartesian/runs/l4_implicate_v1/` and `/Cartesian/releases/` using the
`gdrive readonly` CLI, merges any `run_state.json`, `metrics.jsonl`, and
`l4_eval_report.json` snapshots into `benchmarks/results/l4_training_snapshot.json`,
and (when `cartesia_v0_l4.ctsn` is present) downloads it to a temporary directory,
runs native C++23 `test_implicate_rt --load` verification, and removes the temp file.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional


_THIS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _THIS_DIR.parent.parent

DEFAULT_GDRIVE_BIN = "/opt/antigravity/bin/gdrive"
DEFAULT_RUN_FOLDER_ID = "1ZCQdqn2bGqU5CZr9WVslrOiVmJGJzbfx"
DEFAULT_RELEASES_FOLDER_ID = "1ZkDWq2ZYL0apGK1PSgVfjs89u3yy-xjG"
DEFAULT_OUT_PATH = _REPO_ROOT / "benchmarks" / "results" / "l4_training_snapshot.json"


def _run_gdrive_json(gdrive_bin: str, args: List[str]) -> Any:
    proc = subprocess.run(
        [gdrive_bin, *args, "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout)


def _download_file(gdrive_bin: str, file_id: str, dest: Path) -> Path:
    subprocess.run(
        [gdrive_bin, "readonly", "download", file_id, "--out", str(dest)],
        capture_output=True,
        text=True,
        check=True,
    )
    return dest


def _extract_history_point(state: Dict[str, Any]) -> Dict[str, Any]:
    m = state.get("last_metrics", {})
    return {
        "step": int(state.get("step", 0)),
        "train_loss": float(m.get("train_loss", 0.0)),
        "val_loss": float(m.get("val_loss", state.get("best_val_loss", 0.0))),
        "best_val_loss": float(state.get("best_val_loss", 0.0)),
        "token_accuracy": float(m.get("token_accuracy", 0.0)),
        "syntax_validity_rate": float(m.get("syntax_validity_rate", 0.0)),
        "exact_match_rate": float(m.get("exact_match_rate", 0.0)),
        "lr": float(m.get("lr", 0.0)),
        "grad_norm": float(m.get("grad_norm", 0.0)),
        "updated_at_utc": state.get("updated_at_utc"),
    }


def _verify_native_ctsn(ctsn_path: Path, repo_root: Path) -> Dict[str, Any]:
    """Run C++23 `test_implicate_rt --load <ctsn_path>` and parse measured latency & AST status."""
    candidate_bin = repo_root / "build" / "engines" / "implicate-rt" / "test_implicate_rt"
    tmp_bin: Optional[Path] = None
    try:
        if candidate_bin.exists():
            bin_path = candidate_bin
        else:
            cxx = shutil.which("g++") or shutil.which("clang++")
            if cxx is None:
                return {"verified": False, "error": "No C++23 compiler found to build test_implicate_rt"}
            tmp_bin = Path(tempfile.gettempdir()) / "test_implicate_rt_l4_verify"
            subprocess.run(
                [
                    cxx,
                    "-std=c++23",
                    "-O3",
                    "-I",
                    str(repo_root / "engines" / "implicate-rt" / "include"),
                    str(repo_root / "engines" / "implicate-rt" / "src" / "implicate_rt.cpp"),
                    str(repo_root / "engines" / "implicate-rt" / "src" / "test_implicate_rt.cpp"),
                    "-o",
                    str(tmp_bin),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            bin_path = tmp_bin

        proc = subprocess.run(
            [str(bin_path), "--load", str(ctsn_path)],
            capture_output=True,
            text=True,
            check=True,
        )
        stdout = proc.stdout.strip()
        m_el = re.search(r"elapsed_ms=([0-9.eE+-]+)", stdout)
        m_ten = re.search(r"tensors=(\d+)", stdout)
        m_val = re.search(r"valid_ast=(\d+)", stdout)
        m_dm = re.search(r"d_model=(\d+)", stdout)
        return {
            "verified": True,
            "ctsn_size_bytes": ctsn_path.stat().st_size,
            "d_model": int(m_dm.group(1)) if m_dm else None,
            "num_tensors": int(m_ten.group(1)) if m_ten else None,
            "valid_ast": bool(int(m_val.group(1))) if m_val else None,
            "elapsed_ms": float(m_el.group(1)) if m_el else None,
            "stdout": stdout,
        }
    finally:
        if tmp_bin is not None and tmp_bin.exists():
            tmp_bin.unlink()


def pull_l4_snapshot(
    out_path: Path = DEFAULT_OUT_PATH,
    run_folder_id: str = DEFAULT_RUN_FOLDER_ID,
    releases_folder_id: str = DEFAULT_RELEASES_FOLDER_ID,
    gdrive_bin: str = DEFAULT_GDRIVE_BIN,
) -> Dict[str, Any]:
    run_items = _run_gdrive_json(gdrive_bin, ["readonly", "ls", run_folder_id, "--max", "50"])
    if isinstance(run_items, dict):
        run_files = run_items.get("files", [])
    else:
        run_files = run_items
    by_name = {item["name"]: item for item in run_files}

    # Inspect checkpoints folder metadata without downloading 400 MB checkpoints
    checkpoints_meta: List[Dict[str, Any]] = []
    if "checkpoints" in by_name:
        ckpt_raw = _run_gdrive_json(
            gdrive_bin, ["readonly", "ls", by_name["checkpoints"]["id"], "--max", "20"]
        )
        ckpt_files = ckpt_raw.get("files", []) if isinstance(ckpt_raw, dict) else ckpt_raw
        for cf in ckpt_files:
            checkpoints_meta.append(
                {
                    "name": cf["name"],
                    "drive_id": cf["id"],
                    "size_bytes": int(cf.get("size", 0)) if str(cf.get("size", "")).isdigit() else None,
                }
            )

    # Load any existing history points from prior snapshot on disk
    history_by_step: Dict[int, Dict[str, Any]] = {}
    if out_path.exists():
        try:
            prev = json.loads(out_path.read_text(encoding="utf-8"))
            for pt in prev.get("history", []):
                history_by_step[int(pt["step"])] = pt
        except Exception:
            pass

    latest_state: Optional[Dict[str, Any]] = None
    eval_report: Optional[Dict[str, Any]] = None
    revisions_count: Optional[int] = None
    revision_timestamps: List[str] = []

    with tempfile.TemporaryDirectory(prefix="cartesian_l4_pull_") as tmpdir:
        tmp = Path(tmpdir)

        if "run_state.json" in by_name:
            rs_id = by_name["run_state.json"]["id"]
            rs_path = _download_file(gdrive_bin, rs_id, tmp / "run_state.json")
            latest_state = json.loads(rs_path.read_text(encoding="utf-8"))
            pt = _extract_history_point(latest_state)
            history_by_step[pt["step"]] = pt

            try:
                revs = _run_gdrive_json(gdrive_bin, ["readonly", "revisions", rs_id])
                if isinstance(revs, list):
                    revisions_count = len(revs)
                    revision_timestamps = [
                        r.get("modifiedTime", "") for r in revs if r.get("modifiedTime")
                    ]
            except Exception:
                pass

        if "metrics.jsonl" in by_name:
            mj_path = _download_file(gdrive_bin, by_name["metrics.jsonl"]["id"], tmp / "metrics.jsonl")
            for line in mj_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                pt = _extract_history_point(rec)
                history_by_step[pt["step"]] = pt

        if "l4_eval_report.json" in by_name:
            er_path = _download_file(
                gdrive_bin, by_name["l4_eval_report.json"]["id"], tmp / "l4_eval_report.json"
            )
            eval_report = json.loads(er_path.read_text(encoding="utf-8"))

        # Check `/Cartesian/releases/implicate_v0_l4/cartesia_v0_l4.ctsn`
        native_ctsn_verification: Optional[Dict[str, Any]] = None
        rel_raw = _run_gdrive_json(gdrive_bin, ["readonly", "ls", releases_folder_id, "--max", "20"])
        rel_files = rel_raw.get("files", []) if isinstance(rel_raw, dict) else rel_raw
        rel_by_name = {f["name"]: f for f in rel_files}
        if "implicate_v0_l4" in rel_by_name:
            sub_raw = _run_gdrive_json(
                gdrive_bin, ["readonly", "ls", rel_by_name["implicate_v0_l4"]["id"], "--max", "20"]
            )
            sub_files = sub_raw.get("files", []) if isinstance(sub_raw, dict) else sub_raw
            sub_by_name = {f["name"]: f for f in sub_files}
            if "cartesia_v0_l4.ctsn" in sub_by_name:
                ctsn_tmp = Path("/tmp/cartesia_v0_l4.ctsn")
                try:
                    _download_file(gdrive_bin, sub_by_name["cartesia_v0_l4.ctsn"]["id"], ctsn_tmp)
                    native_ctsn_verification = _verify_native_ctsn(ctsn_tmp, _REPO_ROOT)
                    native_ctsn_verification["drive_file_id"] = sub_by_name["cartesia_v0_l4.ctsn"]["id"]
                finally:
                    if ctsn_tmp.exists():
                        ctsn_tmp.unlink()

    sorted_history = [history_by_step[s] for s in sorted(history_by_step.keys())]
    step_now = int(latest_state.get("step", 0)) if latest_state else 0
    total_steps = int(latest_state.get("total_steps", 20000)) if latest_state else 20000
    status = (
        "completed"
        if (eval_report is not None or (total_steps > 0 and step_now >= total_steps))
        else ("in_progress" if latest_state is not None else "not_started")
    )

    # Estimate throughput from revision timestamps when available
    sec_per_500_steps: Optional[float] = None
    if len(revision_timestamps) >= 2:
        try:
            t_first = dt.datetime.fromisoformat(revision_timestamps[0].replace("Z", "+00:00"))
            t_last = dt.datetime.fromisoformat(revision_timestamps[-1].replace("Z", "+00:00"))
            span = (t_last - t_first).total_seconds()
            intervals = len(revision_timestamps) - 1
            if span > 0 and intervals > 0:
                sec_per_500_steps = round(span / intervals, 2)
        except Exception:
            pass

    snapshot: Dict[str, Any] = {
        "run_name": latest_state.get("run_name", "l4_implicate_v1") if latest_state else "l4_implicate_v1",
        "dataset_id": latest_state.get("dataset_id", "l4_multitask_v1") if latest_state else "l4_multitask_v1",
        "hardware": "NVIDIA L4 (24 GB VRAM, bf16)",
        "model_architecture": "CartesiaNet-v0 (d_model=384, n_heads=8, enc=6, dec=8, d_ff=1536, ~35M params)",
        "drive_run_folder_id": run_folder_id,
        "drive_releases_folder_id": releases_folder_id,
        "snapshot_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "status": status,
        "progress_pct": round(100.0 * step_now / max(1, total_steps), 2),
        "checkpoint_revisions_observed": revisions_count,
        "mean_sec_per_500_steps": sec_per_500_steps,
        "latest_run_state": latest_state,
        "checkpoints": checkpoints_meta,
        "history": sorted_history,
        "l4_eval_report": eval_report,
        "native_ctsn_verification": native_ctsn_verification,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
    return snapshot


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Copy the training logs of an NVIDIA L4 run from Google Drive.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT_PATH, help="Output JSON snapshot path.")
    parser.add_argument("--run-folder-id", default=DEFAULT_RUN_FOLDER_ID)
    parser.add_argument("--releases-folder-id", default=DEFAULT_RELEASES_FOLDER_ID)
    parser.add_argument("--gdrive-bin", default=DEFAULT_GDRIVE_BIN)
    args = parser.parse_args(argv)

    snap = pull_l4_snapshot(
        out_path=args.out,
        run_folder_id=args.run_folder_id,
        releases_folder_id=args.releases_folder_id,
        gdrive_bin=args.gdrive_bin,
    )
    st = snap.get("latest_run_state") or {}
    lm = st.get("last_metrics") or {}
    print(
        f"[L4 Telemetry Pull] status={snap['status']} | "
        f"step={st.get('step', 0)}/{st.get('total_steps', 20000)} ({snap['progress_pct']}%) | "
        f"train_loss={lm.get('train_loss', 0.0):.4f} | val_loss={lm.get('val_loss', 0.0):.4f} | "
        f"tok_acc={lm.get('token_accuracy', 0.0)*100:.2f}% | "
        f"syntax_valid={lm.get('syntax_validity_rate', 0.0)*100:.1f}% | "
        f"exact_match={lm.get('exact_match_rate', 0.0)*100:.1f}% | "
        f"history_pts={len(snap['history'])} -> {args.out}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
