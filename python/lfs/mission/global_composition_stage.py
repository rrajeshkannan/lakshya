"""Load persisted Composition evidence and validate the GLOBAL checkpoint."""

from __future__ import annotations

from lfs.layout import composition_candidates_path, global_survivors_path
from .composition_evidence_stage import candidate_compositions
from .durable_stage_output import load_csv_checkpoint
from .pipeline_workspace import FormationWorkspace, input_hash
from .team_analysis.composition import composition_identity
from .team_analysis.composition_fingerprint_store import (
    FINGERPRINT_SCHEMA_VERSION, fingerprint_path, load_fingerprint,
)


def load_pairs_for_frontier(teams, workspace: FormationWorkspace):
    for composition in candidate_compositions(teams):
        path = fingerprint_path(workspace.fingerprint_dir, composition)
        if not path.is_file():
            identity = composition_identity(composition)
            workspace.detail(f"GLOBAL_FINGERPRINT_MISSING composition={identity} path={path}")
            raise FileNotFoundError(f"Missing Composition fingerprint checkpoint: {path}")
        identity = composition_identity(composition)
        workspace.detail(f"GLOBAL_FINGERPRINT_LOADED composition={identity} path={path}")
        yield composition, load_fingerprint(path, composition)


def global_inputs(workspace: FormationWorkspace) -> dict[str, str]:
    return {
        "composition_candidates_sha256": input_hash(composition_candidates_path(workspace.output_dir)),
        "fingerprint_schema_version": str(FINGERPRINT_SCHEMA_VERSION),
    }


def load_global_identities(workspace: FormationWorkspace, as_of: str) -> list[str]:
    path = global_survivors_path(workspace.output_dir)
    df = load_csv_checkpoint(
        path,
        stage="global_frontier",
        as_of=as_of,
        inputs=global_inputs(workspace),
    )
    if "composition" not in df.columns:
        raise ValueError(f"Invalid global frontier checkpoint: {path}")
    identities = df["composition"].tolist()
    workspace.detail(f"GLOBAL_CHECKPOINT_READY path={path} survivors={len(identities)}")
    return identities
