"""Observe one Purpose's trajectory from persisted MISSION evidence."""

from __future__ import annotations

from core.hashing import sha256_file
from lfs.layout import mission_survivors_path, trajectory_observations_dir
from .models import Purpose
from .pipeline_workspace import FormationWorkspace
from .team_analysis.composition import Composition, composition_from_identity, composition_identity
from .team_analysis.composition_fingerprint import CompositionFingerprint
from .team_analysis.composition_fingerprint_store import fingerprint_path, load_fingerprint
from .survivor_trajectory_experiment import TRAJECTORY_CONTRACT_VERSION, observe_survivors_for_purpose


def observe_purpose(purpose: Purpose, identities: list[str], funds_by_isin,
                    as_of: str, workspace: FormationWorkspace) -> tuple[int, int]:
    pairs: list[tuple[Composition, CompositionFingerprint]] = []
    workspace.detail(
        f"TRAJECTORY_PURPOSE_START purpose={purpose.name} survivors={len(identities)}"
    )

    for identity in identities:
        composition = composition_from_identity(identity, funds_by_isin)
        fingerprint = load_fingerprint(
            fingerprint_path(workspace.fingerprint_dir, composition),
            composition,
        )
        pairs.append((composition, fingerprint))

    observations = observe_survivors_for_purpose(
        pairs, purpose.trajectory_horizon_years
    )
    rows: list[dict] = []

    for composition, _ in pairs:
        observation = observations.get(composition_identity(composition))
        if observation is None:
            continue
        for point in observation.points:
            rows.append(
                {
                    "composition": composition_identity(composition),
                    "horizon_years": observation.horizon_years,
                    "date": point.date.strftime("%Y-%m-%d"),
                    "elapsed_days": point.elapsed_days,
                    "nav": point.nav,
                    "normalized_nav": point.normalized_nav,
                }
            )

    mission_path = mission_survivors_path(workspace.output_dir, purpose.name)
    trajectory_path = trajectory_observations_dir(workspace.output_dir) / f"{purpose.name}.csv"
    workspace.write_rows(
        trajectory_path,
        rows,
        stage="trajectory",
        inputs={
            "mission_sha256": sha256_file(mission_path),
            "trajectory_contract_version": str(
                TRAJECTORY_CONTRACT_VERSION
            ),
        },
        as_of=as_of,
    )
    workspace.detail(
        f"TRAJECTORY_PURPOSE_COMPLETE purpose={purpose.name} "
        f"survivors={len(pairs)} rows={len(rows)}"
    )
    return len(pairs), len(rows)
