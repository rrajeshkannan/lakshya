"""Validate persisted MISSION evidence against its upstream provenance."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from core.hashing import sha256_file
from lfs.layout import achievability_path, global_survivors_path, mission_survivors_path
from .durable_stage_output import is_valid_csv_checkpoint
from .models import Purpose


def mission_checkpoint_valid(purpose: Purpose, *, output_dir: Path, as_of: str,
                             purpose_inputs_sha256: Callable[[str], str]) -> bool:
    mission_path = mission_survivors_path(output_dir, purpose.name)
    achievability = achievability_path(output_dir, purpose.name)
    if not mission_path.is_file() or not achievability.is_file():
        return False
    try:
        purpose_inputs = purpose_inputs_sha256(as_of)
        achievability_valid = is_valid_csv_checkpoint(
            achievability,
            stage="mission_achievability",
            as_of=as_of,
            inputs={
                "global_survivors_sha256": sha256_file(global_survivors_path(output_dir)),
                "global_checkpoint_stage": "global_frontier",
                "purpose_inputs_sha256": purpose_inputs,
            },
        )
        if not achievability_valid:
            return False
        return is_valid_csv_checkpoint(
            mission_path,
            stage="mission",
            as_of=as_of,
            inputs={
                "achievability_sha256": sha256_file(achievability),
                "purpose_inputs_sha256": purpose_inputs,
            },
        )
    except (FileNotFoundError, OSError):
        return False
