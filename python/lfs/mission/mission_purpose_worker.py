"""Evaluate one Purpose against persisted GLOBAL Composition evidence."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from core.hashing import sha256_file
from lfs.layout import achievability_path, global_survivors_path, mission_survivors_path
from .achievability_interpretation import AchievabilityStatus, assess_achievability
from .models import Purpose
from .observation_horizon import nearest_supported_horizon
from .pipeline_workspace import FormationWorkspace
from .team_analysis.composition import composition_from_identity, composition_identity
from .team_analysis.composition_fingerprint_store import fingerprint_path, load_fingerprint_evidence
from .team_analysis.protection_frontier import protection_frontier


def run_mission_purpose(purpose: Purpose, identities: list[str], funds_by_isin,
                        as_of: str, workspace: FormationWorkspace) -> tuple[str, int, int, int]:
    if purpose.analytical_horizon_years is None:
        return purpose.name, 0, 0, 0

    qualified: list[tuple[Any, Any]] = []
    assessments: list[dict] = []
    workspace.detail(
        f"MISSION_PURPOSE_START purpose={purpose.name} "
        f"identities={len(identities)} achievability={purpose.has_achievability}"
    )

    for identity in identities:
        composition = composition_from_identity(identity, funds_by_isin)
        elevation, protection = load_fingerprint_evidence(
            fingerprint_path(workspace.fingerprint_dir, composition),
            composition,
        )
        evidence = SimpleNamespace(
            composition=composition,
            elevation=elevation,
            protection=protection,
        )
        assessment = assess_achievability(purpose, evidence)
        comparison_horizon = (
            assessment.comparison_horizon_years
            if purpose.has_achievability
            else nearest_supported_horizon(
                purpose.analytical_horizon_years
            )
        )
        assessments.append(
            {
                "composition": identity,
                "status": assessment.status.value,
                "required_annual_return": assessment.required_annual_return,
                "comparison_horizon_years": comparison_horizon,
                "observed_upper_return": assessment.observed_upper_return,
            }
        )
        # Only finite-target Purposes must meet a return requirement to reach Protection.
        if (
            not purpose.has_achievability
            or assessment.status == AchievabilityStatus.WITHIN_OBSERVED_TERRAIN
        ):
            qualified.append((composition, evidence))

    global_path = global_survivors_path(workspace.output_dir)
    global_inputs = {
        "global_survivors_sha256": sha256_file(global_path),
        "global_checkpoint_stage": "global_frontier",
        "purpose_inputs_sha256": workspace.purpose_inputs_sha256(as_of),
    }
    achievability = achievability_path(workspace.output_dir, purpose.name)
    workspace.write_rows(
        achievability,
        assessments,
        stage="mission_achievability",
        inputs=global_inputs,
        as_of=as_of,
    )

    # Compare downside only among qualified candidates; Protection cannot rescue an unqualified one.
    protected = protection_frontier(qualified)
    mission_path = mission_survivors_path(workspace.output_dir, purpose.name)
    workspace.write_rows(
        mission_path,
        [
            {"composition": composition_identity(composition)}
            for composition in protected
        ],
        stage="mission",
        inputs={
            "achievability_sha256": sha256_file(achievability),
            "purpose_inputs_sha256": workspace.purpose_inputs_sha256(as_of),
        },
        as_of=as_of,
    )
    workspace.detail(
        f"MISSION_PURPOSE_COMPLETE purpose={purpose.name} "
        f"assessed={len(identities)} "
        f"achievability={len(qualified) if purpose.has_achievability else 'not_applicable'} "
        f"protection={len(protected)}"
    )
    return purpose.name, len(identities), len(qualified), len(protected)
