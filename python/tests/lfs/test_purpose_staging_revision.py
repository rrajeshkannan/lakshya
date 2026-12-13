from __future__ import annotations

import csv
import json
from pathlib import Path

from lfs.purpose_staging.staging import commit_staging, initialize_staging, run_turn

TURN_HEADER = "purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct\n"
POSITIONS_HEADER = "investor,folio,isin,units,nav,market_value,purpose\n"


def _fixture(tmp_path: Path) -> Path:
    data = tmp_path / "data"
    purpose = data / "lfs" / "purpose.csv"
    purpose.parent.mkdir(parents=True)
    purpose.write_text(
        "name,due,desired,monthly_plan\n"
        "A,2036-01-01,2000,10\n"
        "B,2036-01-01,1000,10\n"
        "C,2036-01-01,1000,10\n",
        encoding="utf-8",
    )
    positions = data / "lps" / "positions.csv"
    positions.parent.mkdir(parents=True)
    positions.write_text(
        POSITIONS_HEADER
        + "Amma,F1,PA,1,100,100,A\n"
        + "Amma,F2,PB,1,200,200,B\n"
        + "Amma,F3,PC,1,300,300,C\n",
        encoding="utf-8",
    )
    review = data / "lfs"
    review.mkdir(parents=True, exist_ok=True)
    for name in ("A", "B", "C"):
        (review / f"{name}_summary.csv").write_text(
            "purpose,purpose_horizon_years,primary_winner,contract_version\n"
            f'{name},10,"X|X=1.0000",1\n',
            encoding="utf-8",
        )
    (review / "purpose_summaries.csv").write_text(
        "as_of,purpose,primary_winner\n"
        + "".join(f"2026-09-06,{name},X|X=1.0000\n" for name in ["A","B","C"]),
        encoding="utf-8",
    )
    output = tmp_path / "output"
    output.mkdir()
    for name in ("A", "B", "C"):
        achievability = output / "goals" / name / f"achievability_{name}.csv"
        achievability.parent.mkdir(parents=True, exist_ok=True)
        achievability.write_text(
            "composition,status,required_annual_return,comparison_horizon_years,observed_upper_return\n"
            "X|X=1.0000,within_observed_terrain,0.05,10,0.10\n",
            encoding="utf-8",
        )
    return data


def _turn(tmp_path: Path, rows: str, suffix: str) -> Path:
    path = tmp_path / f"turn_{suffix}.csv"
    path.write_text(TURN_HEADER + rows, encoding="utf-8")
    return path


def _read(path: Path):
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _state(data: Path) -> dict:
    path = data.parent / "output" / "purpose_staging" / "2026-09-06" / "staging_state.json"
    return json.loads(path.read_text(encoding="utf-8"))


def test_working_revision_tracks_turns_without_resetting_cumulative_pool(tmp_path: Path):
    data = _fixture(tmp_path)
    initialize_staging("2026-09-06", data_dir=data)
    assert _state(data)["working_revision"] == 0

    run_turn("2026-09-06", _turn(tmp_path, "A,0,10,,\n", "one"), data_dir=data)
    assert _state(data)["working_revision"] == 1
    assert _state(data)["pool_capital"] == 100.0

    run_turn("2026-09-06", _turn(tmp_path, "B,,,60,\n", "two"), data_dir=data)
    assert _state(data)["working_revision"] == 2
    assert _state(data)["pool_capital"] == 40.0

    run_turn("2026-09-06", _turn(tmp_path, "C,,,100,\n", "three"), data_dir=data)
    assert _state(data)["working_revision"] == 3
    assert _state(data)["pool_capital"] == 0.0

    staging = data.parent / "output" / "purpose_staging" / "2026-09-06"
    ledger = _read(staging / "reconciliation_ledger.csv")
    assert [row["turn"] for row in ledger] == ["1", "2", "3"]
    assert [row["kind"] for row in ledger] == ["RELEASE_CAPITAL", "ACQUIRE_CAPITAL", "ACQUIRE_CAPITAL"]
    assert [float(row["pool_after"]) for row in ledger] == [100.0, 40.0, 0.0]


def test_commit_records_final_working_revision(tmp_path: Path):
    data = _fixture(tmp_path)
    initialize_staging("2026-09-06", data_dir=data)
    run_turn("2026-09-06", _turn(tmp_path, "A,0,10,,\n", "one"), data_dir=data)
    run_turn("2026-09-06", _turn(tmp_path, "B,,,100,\n", "two"), data_dir=data)

    commit_staging("2026-09-06", data_dir=data)
    state = _state(data)
    assert state["status"] == "COMMITTED"
    assert state["working_revision"] == 2
    assert state["committed_working_revision"] == 2
