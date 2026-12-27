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

import pandas as pd

from core.models import Fund
from lfs.layout import composition_candidates_path, global_survivors_path, runtime_dir
from lps.funds_in_scope import formation_eligible_funds, load_fund_scope_rows
from .pipeline_inputs import load_fund_histories


def load_analytical_scope(path: Path) -> tuple[list[dict[str, str]], list[Fund]]:
    """Read the complete scope once; load histories only for admitted identities."""
    rows = load_fund_scope_rows(path)
    return rows, formation_eligible_funds(rows)


def analytical_inputs(histories, *, as_of: str, scope_rows: list[dict[str, str]]) -> dict:
    # The loaded histories already satisfy the canonical date/NAV contract.
    # Hash only observations consumed through T, not later source rows.
    nav = {}
    for isin, frame in sorted(histories.items()):
        material = frame[["date", "nav"]].to_csv(index=False, lineterminator="\n",
                                                 date_format="%Y-%m-%dT%H:%M:%S.%f",
                                                 float_format="%.17g")
        nav[isin] = sha256(material.encode("utf-8")).hexdigest()
    if {fund.isin for fund in formation_eligible_funds(scope_rows)} != set(nav):
        raise ValueError("Formation-eligible fund scope and analytical NAV coverage differ.")
    # Bind every classification and eligibility decision, even for excluded funds.
    # Only eligible funds contribute historical NAV evidence.
    scope_material = json.dumps(sorted(scope_rows, key=lambda row: row["isin"]),
                                sort_keys=True, separators=(",", ":"))
    return {"contract_version": 3, "as_of": as_of, "nav_sha256_by_isin": nav,
            "fund_scope_sha256": sha256(scope_material.encode()).hexdigest()}


def validate_analytical_inputs(expected, *, as_of: str, scope_path: Path, nav_dir: Path) -> None:
    """Revalidate all admitted NAVs through T and the normalized Fund scope."""
    if not isinstance(expected, dict) or expected.get("contract_version") != 3:
        raise ValueError("Missing complete analytical input provenance; rerun Formation.")
    try:
        rows, funds = load_analytical_scope(scope_path)
        histories = load_fund_histories(funds, nav_dir=nav_dir, as_of=pd.Timestamp(as_of))
        actual = analytical_inputs(histories, as_of=as_of, scope_rows=rows)
    except (OSError, ValueError) as exc:
        raise ValueError("Analytical inputs changed or unavailable; rerun Formation.") from exc
    if actual != expected:
        raise ValueError("Analytical inputs changed; rerun Formation with a fresh analytical workspace.")


def ensure_analytical_workspace(output_dir: Path, fingerprint_dir: Path, histories,
                                *, as_of: str, scope_rows: list[dict[str, str]],
                                resume: bool = False) -> dict:
    expected = analytical_inputs(histories, as_of=as_of, scope_rows=scope_rows)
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
