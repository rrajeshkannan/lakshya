"""Resilient Formation orchestration.

Expensive Composition fingerprints and stage checkpoints are persisted,
validated and consumed in that order. Only the coordinator updates the run
manifest; per-Purpose workers receive the workspace and observation date.
"""

from __future__ import annotations

import json
import platform
import time
import uuid
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import date
from pathlib import Path
from typing import Collection

import pandas as pd

from lfs.layout import (
    fund_frontier_audit_path, global_survivors_path, lfs_manifest_path,
    pipeline_log_path, pipeline_summary_path, purpose_intent_path, team_survivors_path,
)
from lps.purpose_capital import observe_purpose_capital
from .analytical_inputs import ensure_analytical_workspace, load_analytical_scope
from .composition_evidence_stage import persist_evidence, write_candidates
from .durable_stage_output import is_valid_csv_checkpoint, load_csv_checkpoint
from .global_composition_stage import global_inputs, load_global_identities, load_pairs_for_frontier
from .mission_purpose_worker import run_mission_purpose
from .mission_stage import mission_checkpoint_valid
from .models import Purpose
from .pipeline_inputs import load_fund_histories
from .pipeline_workspace import FormationWorkspace, input_hash as _input_hash, log as _log, wall_timestamp as _wall_timestamp
from .purpose_loader import load_purposes
from .team_analysis.composition import composition_from_identity, composition_identity
from .team_analysis.composition_fingerprint_store import (
    evidence_path, fingerprint_path, materialize_fingerprint_evidence,
)
from .team_analysis.composition_frontier import global_composition_frontier
from .team_analysis.run_team_pipeline import run_team_pipeline
from .trajectory_jobs_stage import prepare_trajectory_jobs
from .trajectory_purpose_worker import observe_purpose


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = PROJECT_ROOT / "data"
NAV_DIR = DATA_DIR / "nav"
PURPOSES_PATH = purpose_intent_path(DATA_DIR)
TRANSACTIONS_PATH = DATA_DIR / "lps" / "transactions.csv"
CURRENT_POSITIONS_PATH = DATA_DIR / "lps" / "positions.csv"
FINGERPRINT_DIR = PROJECT_ROOT / "output" / "fingerprints" / "composition"
CHECKPOINT_INDEX_PATH = FINGERPRINT_DIR / ".checkpoint_index.json"
OUTPUT_DIR = PROJECT_ROOT / "output"
LOG_PATH = pipeline_log_path(OUTPUT_DIR)
MANIFEST_PATH = lfs_manifest_path(DATA_DIR)

_RUN_MANIFEST: dict | None = None


def _workspace() -> FormationWorkspace:
    return FormationWorkspace(
        project_root=PROJECT_ROOT,
        output_dir=OUTPUT_DIR,
        fingerprint_dir=FINGERPRINT_DIR,
        checkpoint_index_path=CHECKPOINT_INDEX_PATH,
        log_path=LOG_PATH,
        manifest_path=MANIFEST_PATH,
        purpose_intent_path=PURPOSES_PATH,
    )


def _detail(message: str) -> None:
    _workspace().detail(message)


def _event(message: str) -> None:
    """Write a forensic event without echoing it to the console."""
    _detail(message)


def _write_manifest() -> None:
    if _RUN_MANIFEST is None:
        return
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = MANIFEST_PATH.with_suffix(MANIFEST_PATH.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(_RUN_MANIFEST, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
    temporary.replace(MANIFEST_PATH)


def _manifest_update(stage: str, status: str, **metrics) -> None:
    if _RUN_MANIFEST is None:
        return
    entry = {"status": status, "updated_at": _wall_timestamp()}
    entry.update(metrics)
    _RUN_MANIFEST["stages"][stage] = entry
    _write_manifest()
    _detail(
        "MANIFEST_UPDATE "
        + " ".join(
            [f"stage={stage}", f"status={status}"]
            + [f"{key}={value}" for key, value in metrics.items()]
        )
    )


def _as_of_string() -> str:
    if _RUN_MANIFEST is None:
        raise RuntimeError("Pipeline manifest has not been initialized")
    return str(_RUN_MANIFEST["as_of"])


def _prepare_purpose_inputs(formation_as_of: date, *, scope_isins: Collection[str] | None = None) -> tuple[list[Purpose], dict]:
    """Consume the LPS projection in memory; freeze only run provenance."""
    intent_hash = _input_hash(PURPOSES_PATH)
    observation = observe_purpose_capital(
        formation_as_of, positions_path=CURRENT_POSITIONS_PATH,
        transactions_path=TRANSACTIONS_PATH, nav_dir=NAV_DIR, scope_isins=scope_isins,
    )
    purposes = load_purposes(
        formation_as_of, purposes_path=PURPOSES_PATH,
        observed_capital=observation.capital,
    )
    if _input_hash(PURPOSES_PATH) != intent_hash:
        raise ValueError("Purpose intent changed during input preparation.")
    provenance = {
        "contract_version": 3,
        "as_of": formation_as_of.isoformat(),
        "purpose_intent_sha256": intent_hash,
        "capital_by_purpose": {
            name: str(value) for name, value in sorted(observation.capital.items())
        },
        "source_hashes": dict(sorted(observation.source_hashes.items())),
    }
    return purposes, provenance


def _purpose_inputs_sha256(as_of: str) -> str:
    return _workspace().purpose_inputs_sha256(as_of)


def _load_global_identities() -> list[str]:
    return load_global_identities(_workspace(), _as_of_string())


def _mission_checkpoint_valid(purpose: Purpose) -> bool:
    return mission_checkpoint_valid(
        purpose, output_dir=OUTPUT_DIR, as_of=_as_of_string(),
        purpose_inputs_sha256=_purpose_inputs_sha256,
    )


def _prepare_trajectory_jobs(purposes):
    return prepare_trajectory_jobs(purposes, _workspace(), _as_of_string())


def _materialize_missing_mission_evidence(identities: list[str], funds_by_isin) -> int:
    """Create missing compact MISSION evidence before parallel Purpose work."""
    missing = 0
    for identity in identities:
        composition = composition_from_identity(identity, funds_by_isin)
        sidecar = evidence_path(FINGERPRINT_DIR, composition)
        if sidecar.is_file():
            continue
        materialize_fingerprint_evidence(
            fingerprint_path(FINGERPRINT_DIR, composition),
            composition,
        )
        missing += 1
    if missing:
        _detail(f"MISSION_EVIDENCE_MATERIALIZED missing={missing}")
    return missing


def _run_mission_from_global(purposes, funds_by_isin, *, max_workers, skip_existing: bool) -> None:
    # Every Purpose starts from the same global survivor set. Funding changes only
    # the Purpose-specific gate, not the upstream comparative analysis.
    identities = _load_global_identities()
    runnable = [
        purpose for purpose in purposes
        if not (skip_existing and _mission_checkpoint_valid(purpose))
    ]

    if not runnable:
        _log("No Purpose requires MISSION work")
        _detail("MISSION_SKIPPED reason=no_runnable_purposes")
        _manifest_update(
            "mission",
            "complete",
            purposes=0,
            global_survivors=len(identities),
        )
        return

    _log(
        f"[MISSION] running {len(runnable)} independent Purpose gates "
        f"from {len(identities)} persisted global survivors"
    )
    _detail(
        f"MISSION_STAGE_START purposes={len(runnable)} "
        f"identities={len(identities)} "
        f"workers={max_workers or 'auto'} "
        f"skip_existing={skip_existing}"
    )
    _manifest_update(
        "mission",
        "running",
        purposes=len(runnable),
        global_survivors=len(identities),
    )

    as_of = _as_of_string()
    workspace = _workspace()
    with ProcessPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(
                run_mission_purpose,
                purpose,
                identities,
                funds_by_isin,
                as_of,
                workspace,
            ): purpose.name
            for purpose in runnable
        }
        _detail(f"MISSION_WORKERS_READY submitted={len(futures)}")

        for future in as_completed(futures):
            purpose_name = futures[future]
            try:
                name, assessed, achievable, protected = future.result()
                _log(
                    f"  {name}: assessed={assessed} "
                    f"achievability={achievable} protection={protected}"
                )
                _detail(
                    f"MISSION_WORKER_COMPLETE purpose={name} "
                    f"assessed={assessed} "
                    f"achievability={achievable} "
                    f"protection={protected}"
                )
            except Exception as exc:
                _detail(
                    f"MISSION_FAILED purpose={purpose_name} error={exc!r}"
                )
                _manifest_update(
                    "mission",
                    "failed",
                    failed_purpose=purpose_name,
                    error=repr(exc),
                )
                raise

    _detail("MISSION_STAGE_COMPLETE")
    _manifest_update(
        "mission",
        "complete",
        purposes=len(runnable),
        global_survivors=len(identities),
    )


def _observe_persisted_mission_outputs(purposes, funds_by_isin, *, max_workers) -> None:
    jobs = _prepare_trajectory_jobs(purposes)
    if not jobs:
        _log("No persisted MISSION outputs require trajectory observation")
        _detail("TRAJECTORY_STAGE_SKIPPED reason=no_jobs")
        _manifest_update("trajectory", "complete", purposes=0)
        return
    _detail(f"TRAJECTORY_STAGE_START purposes={len(jobs)} workers={max_workers or 'auto'}")
    _manifest_update("trajectory", "running", purposes=len(jobs))
    as_of = _as_of_string()
    workspace = _workspace()
    with ProcessPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(observe_purpose, purpose, identities, funds_by_isin, as_of, workspace): purpose.name
            for purpose, identities in jobs
        }
        _detail(f"TRAJECTORY_WORKERS_READY submitted={len(futures)}")
        for future in as_completed(futures):
            purpose_name = futures[future]
            try:
                count, rows = future.result()
                _log(f"  {purpose_name}: trajectory complete survivors={count} rows={rows}")
                _detail(f"TRAJECTORY_WORKER_COMPLETE purpose={purpose_name} survivors={count} rows={rows}")
            except Exception as exc:
                _detail(f"TRAJECTORY_FAILED purpose={purpose_name} error={exc!r}")
                _manifest_update("trajectory", "failed", failed_purpose=purpose_name, error=repr(exc))
                raise
    _log("RESUME DONE")
    _detail("TRAJECTORY_STAGE_COMPLETE")
    _manifest_update("trajectory", "complete", purposes=len(jobs))


def _assert_histories_through_as_of(histories, as_of: str) -> None:
    """Fail closed if any historical LFS NAV input contains post-boundary data."""
    boundary = date.fromisoformat(as_of)
    for isin, history in histories.items():
        if "date" not in history.columns:
            raise AssertionError(f"Historical NAV input has no date column: {isin}")
        if history.empty:
            continue
        latest = history["date"].max()
        latest_date = latest.date() if hasattr(latest, "date") else date.fromisoformat(str(latest)[:10])
        if latest_date > boundary:
            raise AssertionError(
                f"Historical NAV cutoff violated for {isin}: "
                f"latest={latest_date} as_of={boundary}"
            )


def _run_full(*, funds, histories, purposes, funds_by_isin, workers) -> None:
    workspace = _workspace()
    output_dir = workspace.output_dir
    as_of = _as_of_string()
    _assert_histories_through_as_of(histories, as_of)
    _detail(
        f"HISTORICAL_NAV_ASSERTION as_of={as_of} histories={len(histories)} status=passed"
    )
    _log("[1/7] Loading admitted funds")
    _log(f"  admitted funds: {len(funds)}")
    _detail(f"STAGE_1_COMPLETE admitted_funds={len(funds)}")
    _manifest_update("admitted_funds", "complete", count=len(funds))
    _log("[2/7] Loading persisted NAV evidence")
    _log("[3/7] Loading Purpose inputs")
    _detail(f"STAGE_2_3_COMPLETE nav_funds={len(histories)} purposes={len(purposes)}")
    _manifest_update("inputs", "complete", nav_funds=len(histories), purposes=len(purposes))
    _log("[4/7] Running TEAM pipeline")
    stage_started = time.perf_counter()
    _detail("TEAM_STAGE_START")
    _manifest_update("team", "running")
    teams = run_team_pipeline(
        funds=funds,
        fund_histories=histories,
        detail=_detail,
        fund_audit_path=fund_frontier_audit_path(output_dir, as_of),
    )
    team_elapsed = time.perf_counter() - stage_started
    _log(f"  TEAM survivors: {len(teams)} | elapsed={team_elapsed:.1f}s")
    _detail(f"TEAM_STAGE_COMPLETE survivors={len(teams)} elapsed_seconds={team_elapsed:.3f}")
    _manifest_update("team", "complete", survivors=len(teams), elapsed_seconds=round(team_elapsed, 3))
    workspace.write_rows(team_survivors_path(output_dir), [{"team": "|".join(member.isin for member in team.members), "members": len(team.members)} for team in teams])

    _log("[5/7] Generating and persisting Composition fingerprints")
    expected_total = write_candidates(teams, workspace)
    persist_evidence(teams, histories, workspace, max_workers=workers, manifest_update=_manifest_update)

    _log("[6/7] Applying existing MISSION gates")
    stage_started = time.perf_counter()
    inputs = global_inputs(workspace)
    global_path = global_survivors_path(output_dir)
    if is_valid_csv_checkpoint(global_path, stage="global_frontier", as_of=as_of, inputs=inputs):
        global_df = load_csv_checkpoint(global_path, stage="global_frontier", as_of=as_of, inputs=inputs)
        global_survivors = [composition_from_identity(identity, funds_by_isin) for identity in global_df["composition"].tolist()]
        _log(f"  global Composition frontier: {len(global_survivors)} | valid checkpoint reused")
        _detail(f"GLOBAL_FRONTIER_REUSED survivors={len(global_survivors)}")
        _manifest_update("global_frontier", "complete", candidates=expected_total, survivors=len(global_survivors), reused=True)
    else:
        _detail("GLOBAL_FRONTIER_STAGE_START")
        _manifest_update("global_frontier", "running", candidates=expected_total)
        global_survivors = global_composition_frontier(load_pairs_for_frontier(teams, workspace))
        global_elapsed = time.perf_counter() - stage_started
        workspace.write_rows(global_path, [{"composition": composition_identity(composition)} for composition in global_survivors], stage="global_frontier", inputs=inputs, as_of=as_of)
        _log(f"  global Composition frontier: {len(global_survivors)} | elapsed={global_elapsed:.1f}s")
        _detail(f"GLOBAL_FRONTIER_STAGE_COMPLETE survivors={len(global_survivors)} elapsed_seconds={global_elapsed:.3f}")
        _manifest_update("global_frontier", "complete", candidates=expected_total, survivors=len(global_survivors), elapsed_seconds=round(global_elapsed, 3), reused=False)

    _run_mission_from_global(purposes, funds_by_isin, max_workers=workers, skip_existing=False)
    _log("[7/7] Observing Purpose trajectories")
    _observe_persisted_mission_outputs(purposes, funds_by_isin, max_workers=workers)
    workspace.write_rows(pipeline_summary_path(output_dir), [
        {"stage": "admissible_funds", "count": len(funds)},
        {"stage": "team_frontier", "count": len(teams)},
        {"stage": "composition_candidates", "count": expected_total},
        {"stage": "global_composition_frontier", "count": len(global_survivors)},
    ])
    _log("DONE")
    _detail("RUN_COMPLETE")


def _complete_run() -> None:
    _RUN_MANIFEST["completed_at"] = _wall_timestamp()
    _RUN_MANIFEST["status"] = "complete"
    _write_manifest()


def run(
    as_of: str,
    resume_from: str | None = None,
    workers: int | None = None,
    purpose_names: list[str] | None = None,
) -> list[Purpose]:
    global _RUN_MANIFEST
    valuation_date = pd.Timestamp(as_of)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    run_id = uuid.uuid4().hex[:12]
    _RUN_MANIFEST = {
        "run_id": run_id,
        "started_at": _wall_timestamp(),
        "as_of": str(valuation_date.date()),
        "mode": resume_from or "full",
        "workers": workers or "auto",
        "purpose_selection": purpose_names or "all",
        "python": platform.python_version(),
        "pipeline": "resilient_pipeline",
        "stages": {},
    }
    _log(f"START as-of {valuation_date.date()} mode={resume_from or 'full'} workers={workers or 'auto'}")
    _detail(f"RUN_START run_id={run_id} as_of={valuation_date.date()} mode={resume_from or 'full'} workers={workers or 'auto'} log={LOG_PATH} manifest={MANIFEST_PATH}")

    scope_rows, funds = load_analytical_scope(DATA_DIR / "lps" / "funds_in_scope.csv")
    # Check the entire scope against the observed holdings before expensive analysis.
    # All held capital remains part of the Purpose projection, even if ineligible.
    purposes, provenance = _prepare_purpose_inputs(
        valuation_date.date(), scope_isins={row["isin"] for row in scope_rows},
    )
    _log(f"Fund scope: {len(funds)} Formation-eligible; {len(scope_rows) - len(funds)} excluded; active holdings covered")
    histories = load_fund_histories(
        funds,
        nav_dir=NAV_DIR,
        as_of=valuation_date,
        log=_log,
        detail=_detail,
    )
    analytical = ensure_analytical_workspace(OUTPUT_DIR, FINGERPRINT_DIR, histories,
                                              as_of=valuation_date.date().isoformat(), resume=resume_from is not None,
                                              scope_rows=scope_rows)
    _RUN_MANIFEST["analytical_inputs"] = analytical
    _RUN_MANIFEST["purpose_inputs"] = provenance
    _write_manifest()
    if purpose_names is not None:
        requested = set(purpose_names)
        known = {purpose.name for purpose in purposes}
        unknown = requested - known
        if unknown:
            raise ValueError(f"Unknown Purpose(s): {sorted(unknown)}; available={sorted(known)}")
        purposes = [purpose for purpose in purposes if purpose.name in requested]
        _log("Selected purposes: " + ", ".join(purpose.name for purpose in purposes))
        _detail("PURPOSE_SELECTION " + " ".join(purpose.name for purpose in purposes))
    funds_by_isin = {fund.isin: fund for fund in funds}
    _detail(f"INPUTS_READY funds={len(funds)} purposes={len(purposes)}")

    if resume_from == "mission":
        if any(not _mission_checkpoint_valid(purpose) for purpose in purposes):
            raise ValueError("MISSION checkpoints are stale or absent; resume from global to recompute MISSION.")
        _log("[RESUME MISSION] Loading persisted Purpose checkpoints")
        _detail("RESUME_MISSION_START")
        _observe_persisted_mission_outputs(purposes, funds_by_isin, max_workers=workers)
        _log("RESUME MISSION DONE")
        _detail("RESUME_MISSION_COMPLETE")
    elif resume_from == "global":
        _log("[RESUME GLOBAL] Loading persisted global Composition evidence")
        _detail("RESUME_GLOBAL_START")
        _run_mission_from_global(purposes, funds_by_isin, max_workers=workers, skip_existing=True)
        _observe_persisted_mission_outputs(purposes, funds_by_isin, max_workers=workers)
        _log("RESUME GLOBAL DONE")
        _detail("RESUME_GLOBAL_COMPLETE")
    else:
        _run_full(funds=funds, histories=histories, purposes=purposes,
                  funds_by_isin=funds_by_isin, workers=workers)
    _complete_run()
    return purposes
