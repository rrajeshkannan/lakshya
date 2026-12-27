"""Immutable, self-contained JSON history of completed Purpose Staging turns."""
from __future__ import annotations

import csv
import json
from hashlib import sha256
from io import StringIO
from pathlib import Path

from core.hashing import sha256_file
from core.persistence import write_json_atomic
from .staging import (
    PURPOSE_FIELDS, SCHEMA_VERSION, TURN_FIELDS, _atomic_write, _csv_text, _read_csv, _state, _write_csv,
)

SNAPSHOT_SCHEMA_VERSION = 1

# The first three tables are working state; the last two are reviewer projections.
WORKING_TABLES = {
    "purposes_staged": "purposes_staged.csv",
    "achievability": "achievability_latest.csv",
    "reconciliation_ledger": "reconciliation_ledger.csv",
}
REVIEW_TABLES = {
    "purpose_review": "purpose_review_latest.csv",
    "purpose_review_delta": "purpose_review_delta_latest.csv",
}
TABLE_FILES = {**WORKING_TABLES, **REVIEW_TABLES}
PENDING_INPUT = ".pending_turn_input.csv"


def snapshot_path(directory: Path, turn: int) -> Path:
    base = directory / "simulations" / f"turn_{turn:03d}"
    if base.exists():
        raise ValueError(
            f"Legacy staging snapshot found: {base}. Finish with the previous version "
            "or archive the workspace and initialize a new review. No automatic migration."
        )
    return base.with_suffix(".json")


def write_turn_template(directory: Path) -> Path:
    """Create the full-family editable input for the next simulation turn."""
    if _state(directory).get("status") != "STAGING":
        raise ValueError("Staging workspace is already committed")
    staged_path = directory / "purposes_staged.csv"
    rows = _read_csv(staged_path)
    if not rows or set(rows[0]) != set(PURPOSE_FIELDS):
        raise ValueError(f"Staged Purpose file has an unexpected column layout: {staged_path}")
    template = directory / "simulation_input_latest.csv"
    _write_csv(template, TURN_FIELDS, [
        {
            "purpose": row["name"],
            "value": row["value"],
            "monthly_plan": row["monthly_plan"],
            "capital_acquire_pct": "",
            "sip_acquire_pct": "",
        }
        for row in rows
    ])
    return template


def _table_text(table: dict) -> str:
    """Render an embedded table and verify that its original CSV bytes match."""
    if not isinstance(table, dict):
        raise ValueError("Invalid snapshot table.")
    columns = table.get("columns")
    rows = table.get("rows")
    if (not isinstance(columns, list) or not columns
            or not all(isinstance(name, str) and name for name in columns)
            or len(set(columns)) != len(columns)
            or not isinstance(rows, list)
            or not all(isinstance(row, dict) and set(row) == set(columns)
                       and all(isinstance(value, str) for value in row.values())
                       for row in rows)):
        raise ValueError("Invalid snapshot table columns or rows.")
    text = _csv_text(columns, rows)
    if sha256(text.encode("utf-8")).hexdigest() != table.get("sha256"):
        raise ValueError("Snapshot table content differs from its recorded hash.")
    return text


def _capture_table(path: Path) -> dict:
    raw = path.read_bytes()
    reader = csv.DictReader(StringIO(raw.decode("utf-8"), newline=""))
    table = {"columns": reader.fieldnames, "rows": list(reader),
             "sha256": sha256(raw).hexdigest()}
    # All generated CSVs use the same serializer, so recovery is byte-exact.
    _table_text(table)
    return table


def _validate_snapshot(payload: dict, directory: Path, turn: int) -> None:
    if (not isinstance(payload, dict) or payload.get("schema_version") != SNAPSHOT_SCHEMA_VERSION
            or payload.get("as_of") != directory.name or payload.get("turn") != turn):
        raise ValueError("Invalid staging snapshot schema, date or turn.")
    state = payload.get("state")
    if (not isinstance(state, dict) or state.get("schema_version") != SCHEMA_VERSION
            or state.get("status") != "STAGING"
            or state.get("as_of") != directory.name or state.get("turn") != turn
            or state.get("working_revision") != turn):
        raise ValueError("Invalid snapshot working revision.")
    simulation_input = payload.get("simulation_input")
    if turn == 0:
        if simulation_input is not None:
            raise ValueError("Initial snapshot cannot contain a simulation input.")
    elif (not isinstance(simulation_input, dict)
          or not isinstance(simulation_input.get("csv_text"), str)
          or sha256(simulation_input["csv_text"].encode("utf-8")).hexdigest()
             != simulation_input.get("sha256")
          or simulation_input.get("sha256") != state.get("last_turn_input_sha256")):
        raise ValueError("Snapshot simulation input differs from its recorded hash.")
    tables = payload.get("tables")
    if not isinstance(tables, dict) or set(tables) != set(TABLE_FILES):
        raise ValueError("Snapshot is missing required tables.")
    for table in tables.values():
        _table_text(table)


def load_snapshot(directory: Path, turn: int) -> dict:
    """Read one completed turn; reject corrupt or mismatched history."""
    path = snapshot_path(directory, turn)
    payload = json.loads(path.read_text(encoding="utf-8"))
    _validate_snapshot(payload, directory, turn)
    return payload


def validate_working_snapshot(directory: Path, snapshot: dict, state: dict) -> None:
    """Before another turn or commit, require working state to match history."""
    if snapshot["state"] != state:
        raise ValueError("Working staging state differs from the completed snapshot.")
    for key, filename in WORKING_TABLES.items():
        path = directory / filename
        if not path.is_file() or sha256_file(path) != snapshot["tables"][key]["sha256"]:
            raise ValueError(f"Working staging artifact differs from the completed snapshot: {filename}.")


def restore_missing_review_files(directory: Path, snapshot: dict) -> None:
    """Restore presentation files only, never the financial working state."""
    for key, filename in REVIEW_TABLES.items():
        destination = directory / filename
        if not destination.is_file():
            _atomic_write(destination, _table_text(snapshot["tables"][key]))


def snapshot_current_staging(directory: Path, *, turn_input: Path | None = None) -> Path:
    """Atomically publish one immutable JSON record of the completed revision."""
    state = _state(directory)
    turn = int(state["turn"])
    path = snapshot_path(directory, turn)
    if path.exists():
        raise FileExistsError(f"Simulation snapshot already exists: {path}")
    simulation_input = None
    if turn_input is not None:
        raw = turn_input.read_bytes()
        simulation_input = {"sha256": sha256(raw).hexdigest(), "csv_text": raw.decode("utf-8")}
    payload = {
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        "as_of": state["as_of"],
        "turn": turn,
        "state": state,
        "simulation_input": simulation_input,
        "tables": {key: _capture_table(directory / filename) for key, filename in TABLE_FILES.items()},
    }
    _validate_snapshot(payload, directory, turn)
    # Single-operator staging: never replace a completed turn. The entire JSON
    # must be written successfully before it is visible as a completed snapshot.
    return write_json_atomic(path, payload, indent=2, ensure_ascii=False, allow_nan=False)
