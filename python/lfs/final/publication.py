"""Bind the whole-family FINAL review handoff to its original LPS evidence.

A partial FINAL run is useful research, not authority for a family staging
session. The existing LFS manifest stores the publication, not another file.
"""
from __future__ import annotations

import csv
import json
import os
from datetime import date
from hashlib import sha256
from pathlib import Path

from core.hashing import sha256_file
from lfs.layout import achievability_path, final_checkpoint_path, lfs_manifest_path, purpose_intent_path
from lfs.mission.analytical_inputs import validate_analytical_inputs
from lps.purpose_capital import observe_purpose_capital


def declared_names(path: Path, column: str) -> set[str]:
    with path.open(newline="", encoding="utf-8") as handle:
        names = [row[column].strip() for row in csv.DictReader(handle)]
    if not names or not all(names) or len(names) != len(set(names)):
        raise ValueError("Invalid or duplicate Purpose coverage.")
    return set(names)


def _digest(payload):
    return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def has_formation_provenance(data_dir: Path) -> bool:
    """Distinguish an annual Formation from an archive with no publication contract."""
    path = lfs_manifest_path(data_dir)
    if not path.is_file():
        return False
    manifest = json.loads(path.read_text())
    return "purpose_inputs" in manifest or "final_publication" in manifest


def _sources(data_dir, as_of, manifest):
    intent = purpose_intent_path(data_dir)
    projection = observe_purpose_capital(date.fromisoformat(as_of),
        positions_path=data_dir/"lps"/"positions.csv",
        transactions_path=data_dir/"lps"/"transactions.csv", nav_dir=data_dir/"nav")
    expected = {"contract_version": 3, "as_of": as_of,
                "purpose_intent_sha256": sha256_file(intent),
                "capital_by_purpose": {k: str(v) for k, v in sorted(projection.capital.items())},
                "source_hashes": dict(sorted(projection.source_hashes.items()))}
    if manifest.get("as_of") != as_of or manifest.get("purpose_inputs") != expected:
        raise ValueError("LPS/intent changed since MISSION; rerun LFS before review.")
    validate_analytical_inputs(manifest.get("analytical_inputs"), as_of=as_of,
        scope_path=data_dir/"lps"/"funds_in_scope.csv", nav_dir=data_dir/"nav")
    return expected


def _summary_matches(summary, as_of, purposes):
    with summary.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    if {row["as_of"] for row in rows} != {as_of} or declared_names(summary, "purpose") != purposes:
        raise ValueError("FINAL archive must cover exactly the current family and date.")


def publish_final_review(*, data_dir: Path, output_dir: Path, as_of: str, selected_purposes):
    manifest_path = lfs_manifest_path(data_dir)
    manifest = json.loads(manifest_path.read_text())
    expected = _sources(data_dir, as_of, manifest)
    purposes = declared_names(purpose_intent_path(data_dir), "name")
    manifest.pop("final_publication", None)
    if set(selected_purposes) == purposes:
        summary = data_dir/"lfs"/"purpose_summaries.csv"
        _summary_matches(summary, as_of, purposes)
        manifest["final_publication"] = {
            "as_of": as_of, "purpose_inputs_sha256": _digest(expected),
            "analytical_inputs_sha256": _digest(manifest["analytical_inputs"]),
            "summary_sha256": sha256_file(summary),
            "achievability_sha256": {n: sha256_file(achievability_path(output_dir, n)) for n in sorted(purposes)},
            "final_checkpoint_sha256": {n: sha256_file(final_checkpoint_path(output_dir, n)) for n in sorted(purposes)},
        }
    temporary = manifest_path.with_suffix(".json.tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(manifest, handle, sort_keys=True, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(manifest_path)


def validate_final_review(*, data_dir: Path, as_of: str) -> str:
    path = lfs_manifest_path(data_dir)
    if not path.is_file():
        raise ValueError("Whole-family FINAL publication missing; run LFS before review.")
    manifest = json.loads(path.read_text())
    publication = manifest.get("final_publication")
    if not isinstance(publication, dict) or publication.get("as_of") != as_of:
        raise ValueError("Whole-family FINAL publication missing or stale; run LFS before review.")
    expected = _sources(data_dir, as_of, manifest)
    purposes = declared_names(purpose_intent_path(data_dir), "name")
    summary = data_dir/"lfs"/"purpose_summaries.csv"
    _summary_matches(summary, as_of, purposes)
    output_dir = data_dir.parent/"output"
    if (publication.get("purpose_inputs_sha256") != _digest(expected)
            or publication.get("analytical_inputs_sha256") != _digest(manifest["analytical_inputs"])
            or publication.get("summary_sha256") != sha256_file(summary)
            or publication.get("achievability_sha256") != {
                n: sha256_file(achievability_path(output_dir, n)) for n in sorted(purposes)}
            or publication.get("final_checkpoint_sha256") != {
                n: sha256_file(final_checkpoint_path(output_dir, n)) for n in sorted(purposes)}):
        raise ValueError("FINAL review evidence changed; rerun LFS before review.")
    return _digest(publication)
