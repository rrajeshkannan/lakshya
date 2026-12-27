"""Select trajectory jobs from valid persisted MISSION checkpoints."""

from __future__ import annotations

from core.hashing import sha256_file
from lfs.layout import achievability_path, mission_survivors_path
from .durable_stage_output import load_csv_checkpoint
from .mission_stage import mission_checkpoint_valid
from .models import Purpose
from .pipeline_workspace import FormationWorkspace, log
from .trajectory_stage import trajectory_checkpoint_valid


def prepare_trajectory_jobs(purposes, workspace: FormationWorkspace, as_of: str) -> list[tuple[Purpose, list[str]]]:
    jobs: list[tuple[Purpose, list[str]]] = []
    for purpose in purposes:
        # Every Purpose has an analytical trajectory horizon. Finite
        # Purposes use their business horizon; open-ended Purposes use the
        # model's fixed seven-year analytical horizon.
        if purpose.trajectory_horizon_years is None:
            log(f"  {purpose.name}: no analytical horizon; skipping trajectory")
            workspace.detail(
                f"TRAJECTORY_SKIPPED purpose={purpose.name} reason=no_analytical_horizon"
            )
            continue
        mission_path = mission_survivors_path(workspace.output_dir, purpose.name)
        if not mission_checkpoint_valid(
            purpose, output_dir=workspace.output_dir, as_of=as_of,
            purpose_inputs_sha256=workspace.purpose_inputs_sha256,
        ):
            log(
                f"  {purpose.name}: no valid persisted MISSION checkpoint; skipping"
            )
            workspace.detail(
                f"TRAJECTORY_SKIPPED purpose={purpose.name} reason=invalid_mission_checkpoint"
            )
            continue
        if trajectory_checkpoint_valid(purpose, output_dir=workspace.output_dir, as_of=as_of):
            log(f"  {purpose.name}: valid trajectory checkpoint; reusing")
            workspace.detail(f"TRAJECTORY_REUSED purpose={purpose.name}")
            continue
        purpose_inputs = workspace.purpose_inputs_sha256(as_of)
        df = load_csv_checkpoint(
            mission_path,
            stage="mission",
            as_of=as_of,
            inputs={
                "achievability_sha256": sha256_file(
                    achievability_path(workspace.output_dir, purpose.name)
                ),
                "purpose_inputs_sha256": purpose_inputs,
            },
        )
        identities = df["composition"].tolist()
        jobs.append((purpose, identities))
        workspace.detail(
            f"TRAJECTORY_JOB_READY purpose={purpose.name} "
            f"survivors={len(identities)} path={mission_path}"
        )
    return jobs
