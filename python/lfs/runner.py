"""Production Lakshya runner: MISSION followed by FINAL."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from hashlib import sha256

import pandas as pd

from lfs.final.archival import archive_final_summaries
from lfs.final.compromise_programming import (
    DEFAULT_BOOTSTRAP_RESAMPLES,
    DEFAULT_BOOTSTRAP_SEED,
    FINAL_CONTRACT_VERSION,
    FINGERPRINT_DIR,
    analyze_purpose,
    write_analysis,
)
from core.operator_output import display_path, outcome, run_cli
from core.hashing import sha256_file
from lps.reconciliation import require_no_open_orders
from lfs.layout import (
    final_checkpoint_path,
    final_evidence_prefix,
    purpose_intent_path,
    lfs_manifest_path,
    mission_survivors_path,
)
from lfs.mission.resilient_pipeline import run as run_mission, _prepare_purpose_inputs, _purpose_inputs_sha256
from lfs.mission.mission_stage import mission_checkpoint_valid
from lfs.mission.models import Purpose
from lfs.final.publication import declared_names, publish_final_review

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


def _final_output_paths(purpose_name: str) -> dict[str, Path]:
    prefix = final_evidence_prefix(OUTPUT_DIR, purpose_name)
    return {name: prefix.with_name(prefix.name + suffix) for name, suffix in (
        ("axes", "_axes.csv"), ("signatures", "_signatures.csv"), ("results", "_results.csv"),
        ("frontier", "_joint_l2_linf_frontier.csv"), ("summary", "_summary.csv"),
    )}


def _fingerprint_digest(identities: list[str]) -> str:
    material = [(identity, sha256_file(FINGERPRINT_DIR / f"{identity}.json"))
                for identity in sorted(set(identities))]
    return sha256(json.dumps(material, separators=(",", ":")).encode()).hexdigest()


def _final_checkpoint_valid(purpose_name: str, mission_path: Path, *,
                            as_of: str, purpose_horizon_years: int,
                            fingerprint_sha256: str, bootstrap_resamples: int,
                            bootstrap_seed: int) -> bool:
    try:
        # Reuse a FINAL only when its MISSION evidence, settings and artifacts all agree.
        payload = json.loads(_checkpoint_path(purpose_name).read_text(encoding="utf-8"))
        return (
            isinstance(payload, dict)
            and payload.get("contract_version") == FINAL_CONTRACT_VERSION
            and payload.get("purpose") == purpose_name
            and payload.get("as_of") == as_of
            and payload.get("purpose_horizon_years") == purpose_horizon_years
            and payload.get("mission_sha256") == sha256_file(mission_path)
            and payload.get("fingerprint_sha256") == fingerprint_sha256
            and payload.get("bootstrap_resamples") == bootstrap_resamples
            and payload.get("bootstrap_seed") == bootstrap_seed
            and payload.get("artifact_hashes") == {
                name: sha256_file(path) for name, path in _final_output_paths(purpose_name).items()
            }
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

    for purpose in purposes:
        if not mission_checkpoint_valid(
            purpose, output_dir=OUTPUT_DIR, as_of=as_of,
            purpose_inputs_sha256=_purpose_inputs_sha256,
        ):
            raise ValueError(f"Invalid MISSION checkpoint for {purpose.name}; rerun MISSION before FINAL.")
        mission_path = mission_survivors_path(OUTPUT_DIR, purpose.name)
        if not mission_path.is_file():
            raise FileNotFoundError(
                f"Required MISSION checkpoint is missing for {purpose.name}: {mission_path}"
            )
        identities = pd.read_csv(mission_path)["composition"].astype(str).tolist()
        if not identities:
            raise ValueError(f"MISSION checkpoint is empty for {purpose.name}")
        fingerprint_sha = _fingerprint_digest(identities)
        mission_sha = sha256_file(mission_path)
        if reuse_valid and _final_checkpoint_valid(
            purpose.name,
            mission_path,
            as_of=as_of,
            purpose_horizon_years=purpose.analytical_horizon_years,
            fingerprint_sha256=fingerprint_sha,
            bootstrap_resamples=bootstrap_resamples,
            bootstrap_seed=bootstrap_seed,
        ):
            print(f"FINAL {purpose.name}: valid checkpoint reused")
            continue

        analysis = analyze_purpose(
            purpose.name,
            identities,
            purpose.analytical_horizon_years,
            fingerprint_root=FINGERPRINT_DIR,
            bootstrap_resamples=bootstrap_resamples,
            bootstrap_seed=bootstrap_seed,
        )
        paths = write_analysis(analysis, OUTPUT_DIR)
        if _fingerprint_digest(identities) != fingerprint_sha or sha256_file(mission_path) != mission_sha:
            raise ValueError("FINAL input evidence changed during analysis.")
        _write_checkpoint(
            _checkpoint_path(purpose.name),
            {
                "contract_version": FINAL_CONTRACT_VERSION,
                "purpose": purpose.name,
                "purpose_horizon_years": purpose.analytical_horizon_years,
                "as_of": as_of,
                "mission_sha256": mission_sha,
                "fingerprint_sha256": fingerprint_sha,
                "artifact_hashes": {name: sha256_file(path) for name, path in paths.items()},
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

    # Check the prior order book before starting or resuming expensive Formation.
    require_no_open_orders(LFS_DATA_DIR.parent / "lps" / "transition_manifest.json")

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
        replace_existing=set(selected_purposes) == declared_names(purpose_intent_path(LFS_DATA_DIR.parent), "name"),
    )
    publish_final_review(data_dir=LFS_DATA_DIR.parent, output_dir=OUTPUT_DIR,
                         as_of=args.as_of, selected_purposes=selected_purposes)
    whole_family = set(selected_purposes) == declared_names(purpose_intent_path(LFS_DATA_DIR.parent), "name")
    inspect = [display_path(path, PROJECT_ROOT) for path in archived]
    inspect.extend([display_path(lfs_manifest_path(LFS_DATA_DIR.parent), PROJECT_ROOT),
                    "output/goals/ — detailed evidence per Purpose",
                    "output/.runtime/formation_run.json — stage progress",
                    "output/.runtime/formation_pipeline.log — detailed progress"])
    if whole_family:
        outcome(f"Whole-family FINAL published for {len(selected_purposes)} Purposes at {args.as_of}.",
                attention=["Review frozen FINAL compositions; funding is not yet approved."],
                inspect=inspect,
                next_step=f"python -m lfs.review_runner init --as-of {args.as_of}")
    else:
        outcome(f"FINAL analysis completed for {len(selected_purposes)} selected Purposes at {args.as_of}.",
                attention=["Partial analysis only; no whole-family FINAL publication or staging approval."],
                inspect=inspect,
                next_step=f"Run python -m lfs.runner --as-of {args.as_of} for the complete family before staging.")


if __name__ == "__main__":
    run_cli(main, root=PROJECT_ROOT, runner="lfs",
            next_step="Resolve prior-order issues in Step 2, or Formation issues in Step 3; retry before staging.")
