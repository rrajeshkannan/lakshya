"""Production Lakshya runner: MISSION followed by FINAL."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import pandas as pd

from lfs.final.archival import archive_final_summaries
from lfs.final.compromise_programming import (
    DEFAULT_BOOTSTRAP_RESAMPLES,
    DEFAULT_BOOTSTRAP_SEED,
    FINAL_CONTRACT_VERSION,
    analyze_purpose,
    write_analysis,
)
from core.hashing import sha256_file
from lfs.layout import (
    final_checkpoint_path,
    final_summary_path,
    lfs_manifest_path,
    mission_survivors_path,
)
from lfs.mission.resilient_pipeline import run as run_mission, _prepare_purpose_inputs, _purpose_inputs_sha256
from lfs.mission.mission_stage import MissionCheckpointDeps, MissionStage
from lfs.mission.durable_stage_output import is_valid_csv_checkpoint
from lfs.mission.models import Purpose

PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_DIR = PROJECT_ROOT / "output"
LFS_DATA_DIR = PROJECT_ROOT / "data" / "lfs"


def _checkpoint_path(purpose_name: str) -> Path:
    return final_checkpoint_path(OUTPUT_DIR, purpose_name)


def _write_checkpoint(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


def _final_checkpoint_valid(
    purpose_name: str,
    mission_path: Path,
    *,
    bootstrap_resamples: int,
    bootstrap_seed: int,
) -> bool:
    checkpoint = _checkpoint_path(purpose_name)
    summary = final_summary_path(OUTPUT_DIR, purpose_name)
    if not checkpoint.is_file() or not summary.is_file():
        return False
    try:
        payload = json.loads(checkpoint.read_text(encoding="utf-8"))
        return (
            payload.get("contract_version") == FINAL_CONTRACT_VERSION
            and payload.get("purpose") == purpose_name
            and payload.get("mission_sha256") == sha256_file(mission_path)
            and payload.get("bootstrap_resamples") == bootstrap_resamples
            and payload.get("bootstrap_seed") == bootstrap_seed
        )
    except (OSError, ValueError, TypeError):
        return False


def run_final_stage(
    as_of: str,
    purpose_names: list[str] | None = None,
    *,
    bootstrap_resamples: int = DEFAULT_BOOTSTRAP_RESAMPLES,
    bootstrap_seed: int = DEFAULT_BOOTSTRAP_SEED,
    reuse_valid: bool = True,
    configured_purposes: list[Purpose] | None = None,
) -> None:
    """Consume persisted MISSION survivors and execute/reuse FINAL outputs."""
    if configured_purposes is None:
        purposes, provenance = _prepare_purpose_inputs(pd.Timestamp(as_of).date())
        manifest = json.loads(lfs_manifest_path(LFS_DATA_DIR.parent).read_text(encoding="utf-8"))
        if manifest.get("purpose_inputs") != provenance:
            raise ValueError("Prepared Purpose inputs changed; rerun MISSION before FINAL.")
    else:
        purposes = configured_purposes
    if purpose_names is not None:
        requested = set(purpose_names)
        unknown = requested - {purpose.name for purpose in purposes}
        if unknown:
            raise ValueError(f"Unknown Purpose(s): {sorted(unknown)}")
        purposes = [purpose for purpose in purposes if purpose.name in requested]

    mission_stage = MissionStage(MissionCheckpointDeps(
        output_dir=OUTPUT_DIR, as_of_string=lambda: as_of, sha256=sha256_file,
        purpose_inputs_sha256=_purpose_inputs_sha256, is_valid_csv_checkpoint=is_valid_csv_checkpoint,
    ))
    for purpose in purposes:
        if not mission_stage.checkpoint_valid(purpose):
            raise ValueError(f"Invalid MISSION checkpoint for {purpose.name}; rerun MISSION before FINAL.")
        mission_path = mission_survivors_path(OUTPUT_DIR, purpose.name)
        if not mission_path.is_file():
            raise FileNotFoundError(
                f"Required MISSION checkpoint is missing for {purpose.name}: {mission_path}"
            )
        if reuse_valid and _final_checkpoint_valid(
            purpose.name,
            mission_path,
            bootstrap_resamples=bootstrap_resamples,
            bootstrap_seed=bootstrap_seed,
        ):
            print(f"FINAL {purpose.name}: valid checkpoint reused")
            continue

        identities = pd.read_csv(mission_path)["composition"].astype(str).tolist()
        if not identities:
            raise ValueError(f"MISSION checkpoint is empty for {purpose.name}")

        analysis = analyze_purpose(
            purpose.name,
            identities,
            purpose.trajectory_horizon_years,
            bootstrap_resamples=bootstrap_resamples,
            bootstrap_seed=bootstrap_seed,
        )
        paths = write_analysis(analysis, OUTPUT_DIR)
        _write_checkpoint(
            _checkpoint_path(purpose.name),
            {
                "contract_version": FINAL_CONTRACT_VERSION,
                "purpose": purpose.name,
                "purpose_horizon_years": purpose.trajectory_horizon_years,
                "mission_sha256": sha256_file(mission_path),
                "bootstrap_resamples": bootstrap_resamples,
                "bootstrap_seed": bootstrap_seed,
                "informative_spoke_count": len(analysis.axes),
                "primary_winner": analysis.results.iloc[0]["composition"],
            },
        )
        print(
            f"FINAL {purpose.name}: winner={analysis.results.iloc[0]['composition']} "
            f"spokes={len(analysis.axes)} bootstrap={bootstrap_resamples}"
        )
        for path in paths.values():
            print(path.relative_to(PROJECT_ROOT))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", required=True)
    parser.add_argument(
        "--resume-from",
        choices=("mission", "global"),
        help="Resume the upstream resilient pipeline from its persisted checkpoints.",
    )
    parser.add_argument("--workers", type=int, default=None)
    parser.add_argument("--purposes", nargs="+")
    parser.add_argument("--bootstrap-resamples", type=int, default=DEFAULT_BOOTSTRAP_RESAMPLES)
    parser.add_argument("--bootstrap-seed", type=int, default=DEFAULT_BOOTSTRAP_SEED)
    parser.add_argument(
        "--no-final-reuse",
        action="store_true",
        help="Force FINAL recomputation even when its checkpoint is valid.",
    )
    args = parser.parse_args()

    configured = run_mission(
        args.as_of,
        resume_from=args.resume_from,
        workers=args.workers,
        purpose_names=args.purposes,
    )
    selected_purposes = [purpose.name for purpose in configured]
    run_final_stage(
        args.as_of,
        args.purposes,
        bootstrap_resamples=args.bootstrap_resamples,
        bootstrap_seed=args.bootstrap_seed,
        reuse_valid=not args.no_final_reuse,
        configured_purposes=configured,
    )
    archived = archive_final_summaries(
        args.as_of,
        selected_purposes,
        output_dir=OUTPUT_DIR,
        archive_root=LFS_DATA_DIR,
        final_contract_version=FINAL_CONTRACT_VERSION,
    )
    for path in archived:
        print(path.relative_to(PROJECT_ROOT))
    print(f"lfs_manifest: {lfs_manifest_path(LFS_DATA_DIR.parent).relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()
