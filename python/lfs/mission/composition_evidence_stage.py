"""Generate Composition candidates and persist reusable fingerprint evidence."""

from __future__ import annotations

import csv
import time
from typing import Callable

from lfs.layout import composition_candidates_path
from .composition_checkpoint_index import (
    checkpoint_metadata, load_checkpoint_index, publish_checkpoint_index,
)
from .pipeline_workspace import FormationWorkspace, input_hash, log
from .team_analysis.composition import composition_identity
from .team_analysis.composition_fingerprint_store import (
    fingerprint_path, has_fingerprint, persist_fingerprint,
)
from .team_analysis.composition_pipeline import analyze_compositions_parallel_resilient
from .team_analysis.generate_compositions import generate_compositions


def write_candidates(teams, workspace: FormationWorkspace) -> int:
    path = composition_candidates_path(workspace.output_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    count = 0
    with temporary.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=("composition", "team"))
        writer.writeheader()
        for composition in candidate_compositions(teams):
            writer.writerow(
                {
                    "composition": composition_identity(composition),
                    "team": "|".join(member.isin for member in composition.team.members),
                }
            )
            count += 1
    temporary.replace(path)
    log(f"  wrote {path.relative_to(workspace.project_root)} ({count} rows)")
    workspace.detail(f"COMPOSITION_CANDIDATES_WRITTEN path={path.relative_to(workspace.project_root)} rows={count}")
    return count


def candidate_compositions(teams):
    for team in teams:
        yield from generate_compositions(team)


def scan_checkpoints(teams, workspace: FormationWorkspace) -> tuple[int, int, list, dict[str, dict[str, int]], str]:
    """Scan Composition checkpoints using the durable index as a narrow cache.

    The index can accelerate only metadata matches. Every miss, stale entry,
    malformed entry, or changed file falls back to authoritative validation via
    has_fingerprint(). The returned entries are published only after all missing
    Composition work has successfully persisted.
    """
    candidates_sha256 = input_hash(composition_candidates_path(workspace.output_dir))
    indexed_entries = load_checkpoint_index(workspace.checkpoint_index_path, candidates_sha256)
    index_reusable = bool(indexed_entries)
    total = existing = 0
    missing_compositions: list = []
    valid_entries: dict[str, dict[str, int]] = {}
    indexed_hits = authoritative_checks = 0

    for composition in candidate_compositions(teams):
        total += 1
        identity = composition_identity(composition)
        path = fingerprint_path(workspace.fingerprint_dir, composition)
        metadata = checkpoint_metadata(path)
        indexed_metadata = indexed_entries.get(identity) if index_reusable else None
        if metadata is not None and indexed_metadata == metadata:
            existing += 1
            indexed_hits += 1
            valid_entries[identity] = metadata
            continue
        authoritative_checks += 1
        if has_fingerprint(workspace.fingerprint_dir, composition):
            existing += 1
            refreshed = checkpoint_metadata(path)
            if refreshed is not None:
                valid_entries[identity] = refreshed
        else:
            missing_compositions.append(composition)

    workspace.detail(
        f"FINGERPRINT_CHECKPOINT_SCAN total={total} existing={existing} missing={len(missing_compositions)} "
        f"indexed_hits={indexed_hits} authoritative_checks={authoritative_checks} index_reusable={index_reusable}"
    )
    return total, existing, missing_compositions, valid_entries, candidates_sha256


def persist_evidence(teams, fund_histories, workspace: FormationWorkspace, *,
                     max_workers: int | None, manifest_update: Callable[..., None]) -> int:
    """Compute only missing fingerprints and persist each result immediately."""
    total, existing, missing_compositions, checkpoint_entries, candidates_sha256 = scan_checkpoints(teams, workspace)
    missing = len(missing_compositions)
    log(f"  fingerprint checkpoint scan: total={total} existing={existing} missing={missing}")
    manifest_update("composition_evidence", "running", total=total, existing=existing, missing=missing)
    if missing == 0:
        log("  all Composition fingerprints already persisted; no recomputation required")
        publish_checkpoint_index(workspace.checkpoint_index_path, candidates_sha256, checkpoint_entries)
        workspace.detail(f"FINGERPRINT_STAGE_SKIPPED reason=all_checkpoints_present index_entries={len(checkpoint_entries)}")
        manifest_update("composition_evidence", "complete", total=total, newly_computed=0, reused=existing)
        return total

    started = time.perf_counter()
    completed = failed = 0
    for composition, fingerprint, error in analyze_compositions_parallel_resilient(
        missing_compositions, fund_histories, max_workers=max_workers
    ):
        identity = composition_identity(composition)
        if error is not None:
            failed += 1
            workspace.detail(f"FINGERPRINT_FAILED composition={identity} error={error!r}")
            continue
        destination = persist_fingerprint(fingerprint, workspace.fingerprint_dir)
        metadata = checkpoint_metadata(destination)
        if metadata is None:
            failed += 1
            workspace.detail(f"FINGERPRINT_FAILED composition={identity} error=checkpoint_missing_after_persist")
            continue
        checkpoint_entries[identity] = metadata
        completed += 1
        workspace.detail(f"FINGERPRINT_PERSISTED index={completed}/{missing} composition={identity} path={destination.relative_to(workspace.project_root)}")
        processed = completed + failed
        if processed % 1000 == 0 or processed == missing:
            elapsed = time.perf_counter() - started
            rate = processed / elapsed if elapsed else 0.0
            eta = (missing - processed) / rate if rate else 0.0
            log(f"  Composition evidence: {processed}/{missing} missing work units | persisted={completed} failed={failed} | rate={rate:.1f}/s | ETA~{eta:.0f}s")
            workspace.detail(f"FINGERPRINT_PROGRESS processed={processed} total_missing={missing} persisted={completed} failed={failed} rate={rate:.3f} eta_seconds={eta:.1f}")
            manifest_update("composition_evidence", "running", total=total, existing=existing, missing=missing, processed=processed, persisted=completed, failed=failed)
    if failed:
        workspace.detail(f"FINGERPRINT_STAGE_FAILED failed={failed} total_missing={missing}")
        manifest_update("composition_evidence", "failed", total=total, newly_computed=completed, failed=failed)
        raise RuntimeError(f"Composition evidence stage completed with {failed} failed work units")
    elapsed = time.perf_counter() - started
    publish_checkpoint_index(workspace.checkpoint_index_path, candidates_sha256, checkpoint_entries)
    log(f"  Composition evidence complete: {total} persisted | newly computed={completed} | elapsed={elapsed:.1f}s")
    workspace.detail(f"FINGERPRINT_STAGE_COMPLETE total={total} newly_computed={completed} elapsed_seconds={elapsed:.3f} index_entries={len(checkpoint_entries)}")
    manifest_update("composition_evidence", "complete", total=total, reused=existing, newly_computed=completed, elapsed_seconds=round(elapsed, 3))
    return total
