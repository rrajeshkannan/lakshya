"""Bind reusable analytical artifacts to their historical input boundary.

One local analytical workspace supports one exact as-of and NAV universe.
No destructive cleanup: a changed input requires the operator to archive
the old derived workspace. Same-input interrupted runs retain their work.
"""
from __future__ import annotations

import json
import os
from hashlib import sha256
from pathlib import Path

from lfs.layout import composition_candidates_path, global_survivors_path, runtime_dir


def analytical_inputs(histories, *, as_of: str) -> dict:
    # The loaded histories already satisfy the canonical date/NAV contract.
    # Hash only observations consumed through T, not later source rows.
    nav = {}
    for isin, frame in sorted(histories.items()):
        material = frame[["date", "nav"]].to_csv(index=False, lineterminator="\n",
                                                 date_format="%Y-%m-%dT%H:%M:%S.%f",
                                                 float_format="%.17g")
        nav[isin] = sha256(material.encode("utf-8")).hexdigest()
    return {"contract_version": 1, "as_of": as_of, "nav_sha256_by_isin": nav}


def ensure_analytical_workspace(output_dir: Path, fingerprint_dir: Path, histories,
                                *, as_of: str, resume: bool = False) -> dict:
    expected = analytical_inputs(histories, as_of=as_of)
    marker = runtime_dir(output_dir) / "analytical_inputs.json"
    if marker.is_file():
        try:
            existing = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError("Invalid analytical workspace provenance; archive old analytical output.") from exc
        if existing != expected:
            raise ValueError("Analytical inputs changed; privately archive the old analytical output and start a full run. Do not reuse fingerprints across input boundaries.")
        return expected
    if (resume or any(fingerprint_dir.glob("*.json"))
            or composition_candidates_path(output_dir).exists()
            or global_survivors_path(output_dir).exists()):
        raise ValueError("Analytical workspace has no matching input provenance; privately archive old analytical output and start a full run.")
    marker.parent.mkdir(parents=True, exist_ok=True)
    tmp = marker.with_suffix(".json.tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        json.dump(expected, handle, sort_keys=True, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    tmp.replace(marker)
    return expected
