from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from lfs.purpose_staging.staging import initialize_staging, run_turn
from lfs.purpose_staging.review_surface import refresh_review_surface, write_review_delta
from lfs.purpose_staging.staging_history import TABLE_FILES, load_snapshot, snapshot_current_staging

TURN_HEADER = "purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct\n"
POSITIONS_HEADER = "investor,folio,isin,units,nav,market_value,purpose\n"


def _fixture(tmp_path: Path) -> Path:
    data = tmp_path / "data"
    purpose = data / "lfs" / "purpose.csv"
    purpose.parent.mkdir(parents=True)
    purpose.write_text(
        "name,due,desired,monthly_plan\n"
        "A,2036-01-01,1800,10\n"
        "B,2036-01-01,2000,10\n",
        encoding="utf-8",
    )
    positions = data / "lps" / "positions.csv"
    positions.parent.mkdir(parents=True)
    positions.write_text(
        POSITIONS_HEADER
        + "Amma,F1,PA,1,100,100,A\n"
        + "Amma,F2,PB,1,200,200,B\n",
        encoding="utf-8",
    )
    review = data / "lfs"
    review.mkdir(parents=True, exist_ok=True)
    for name in ("A", "B"):
        (review / f"{name}_summary.csv").write_text(
            "purpose,purpose_horizon_years,primary_winner,contract_version\n"
            f'{name},10,"X|X=1.0000",1\n',
            encoding="utf-8",
        )
    output = tmp_path / "output"
    output.mkdir()
    for name in ("A", "B"):
        achievability = output / "goals" / name / f"achievability_{name}.csv"
        achievability.parent.mkdir(parents=True, exist_ok=True)
        achievability.write_text(
            "composition,status,required_annual_return,comparison_horizon_years,observed_upper_return\n"
            "X|X=1.0000,within_observed_terrain,0.05,10,0.10\n",
            encoding="utf-8",
        )
    return data


def _turn(tmp_path: Path, rows: str) -> Path:
    path = tmp_path / "turn.csv"
    path.write_text(TURN_HEADER + rows, encoding="utf-8")
    return path


def _read(path: Path):
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _complete_review(data, directory, *, turn_input=None):
    state = json.loads((directory / "staging_state.json").read_text())
    previous = None
    if state["turn"]:
        previous = load_snapshot(directory, state["turn"] - 1)["tables"]["purpose_review"]["rows"]
    latest = refresh_review_surface(state["as_of"], data_dir=data, normalize_staged=False)
    write_review_delta(latest, directory / "purpose_review_delta_latest.csv", previous=previous)
    return snapshot_current_staging(directory, turn_input=turn_input)


def test_snapshot_preserves_turn_zero_and_refuses_overwrite(tmp_path: Path):
    from core.hashing import sha256_file
    data = _fixture(tmp_path)
    directory = initialize_staging("2026-09-06", data_dir=data)
    snapshot = _complete_review(data, directory)
    assert snapshot.name == "turn_000.json"
    payload = load_snapshot(directory, 0)
    assert payload["state"] == json.loads((directory / "staging_state.json").read_text())
    assert payload["simulation_input"] is None
    assert set(payload["tables"]) == set(TABLE_FILES)
    for key, filename in TABLE_FILES.items():
        assert payload["tables"][key]["rows"] == _read(directory / filename)
        assert payload["tables"][key]["sha256"] == sha256_file(directory / filename)
    assert list((directory / "simulations").iterdir()) == [snapshot]
    before = snapshot.read_bytes()
    with pytest.raises(FileExistsError):
        snapshot_current_staging(directory)
    assert snapshot.read_bytes() == before


def test_snapshot_preserves_each_completed_turn_as_immutable_state(tmp_path: Path):
    data = _fixture(tmp_path)
    directory = initialize_staging("2026-09-06", data_dir=data)
    _complete_review(data, directory)

    turn_input = _turn(tmp_path, "A,80,5,,\n")
    run_turn("2026-09-06", turn_input, data_dir=data)
    snapshot_one = _complete_review(data, directory, turn_input=turn_input)
    assert snapshot_one.name == "turn_001.json"
    one_rows = load_snapshot(directory, 1)["tables"]["purposes_staged"]["rows"]
    first_bytes = snapshot_one.read_bytes()
    assert float(next(r for r in one_rows if r["name"] == "A")["value"]) == pytest.approx(80.0)

    turn_input = _turn(tmp_path, "A,70,5,,\n")
    run_turn("2026-09-06", turn_input, data_dir=data)
    snapshot_two = _complete_review(data, directory, turn_input=turn_input)
    assert snapshot_two.name == "turn_002.json"
    two_rows = load_snapshot(directory, 2)["tables"]["purposes_staged"]["rows"]
    assert float(next(r for r in two_rows if r["name"] == "A")["value"]) == pytest.approx(70.0)

    # Earlier history remains unchanged after later turns.
    one_rows_after = load_snapshot(directory, 1)["tables"]["purposes_staged"]["rows"]
    assert float(next(r for r in one_rows_after if r["name"] == "A")["value"]) == pytest.approx(80.0)
    assert snapshot_one.read_bytes() == first_bytes

    state = load_snapshot(directory, 2)["state"]
    assert state["turn"] == 2


def test_achievability_money_fields_are_fixed_point(tmp_path: Path):
    data = _fixture(tmp_path)
    directory = initialize_staging("2026-09-06", data_dir=data)
    run_turn("2026-09-06", _turn(tmp_path, "A,80,5,,\n"), data_dir=data)
    rows = _read(directory / "achievability_latest.csv")
    row = next(r for r in rows if r["purpose"] == "A")
    assert row["value"] == "80.00"
    assert row["monthly_plan"] == "5.00"
    assert row["desired"] == "1800.00"
    assert "e" not in row["value"].lower()
    assert "e" not in row["desired"].lower()


def test_snapshot_captures_review_surface_when_present(tmp_path: Path):
    data = _fixture(tmp_path)
    directory = initialize_staging("2026-09-06", data_dir=data)
    review = refresh_review_surface("2026-09-06", data_dir=data, normalize_staged=False)
    delta = directory / "purpose_review_delta_latest.csv"
    write_review_delta(review, delta, previous=None)
    snapshot_current_staging(directory)
    payload = load_snapshot(directory, 0)
    assert payload["tables"]["purpose_review"]["rows"] == _read(review)
    assert payload["tables"]["purpose_review_delta"]["rows"] == _read(delta)
