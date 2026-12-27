"""Validate persisted trajectory evidence against its MISSION checkpoint."""

from __future__ import annotations

from pathlib import Path

from core.hashing import sha256_file
from lfs.layout import mission_survivors_path, trajectory_observations_dir
from .durable_stage_output import is_valid_csv_checkpoint
from .models import Purpose
from .survivor_trajectory_experiment import TRAJECTORY_CONTRACT_VERSION


def trajectory_checkpoint_valid(purpose: Purpose, *, output_dir: Path, as_of: str) -> bool:
    trajectory_path = trajectory_observations_dir(output_dir) / f"{purpose.name}.csv"
    mission_path = mission_survivors_path(output_dir, purpose.name)
    if not mission_path.is_file() or not trajectory_path.is_file():
        return False
    try:
        return is_valid_csv_checkpoint(
            trajectory_path,
            stage="trajectory",
            as_of=as_of,
            inputs={
                "mission_sha256": sha256_file(mission_path),
                "trajectory_contract_version": str(TRAJECTORY_CONTRACT_VERSION),
            },
        )
    except (FileNotFoundError, OSError):
        return False
