import csv
import json

import pytest

from lfs.review_runner import main

AS_OF = "2026-09-06"


def _fixture(tmp_path):
    data = tmp_path / "data"
    lfs = data / "lfs"
    lps = data / "lps"
    lfs.mkdir(parents=True)
    lps.mkdir()
    (lfs / "purpose.csv").write_text(
        "name,due,desired,monthly_plan\nA,2036-01-01,1800,10\nB,2036-01-01,2000,10\n"
    )
    (lps / "positions.csv").write_text(
        "investor,folio,isin,units,nav,market_value,purpose\n"
        "I,F1,X,1,100,100,A\nI,F2,Y,1,200,200,B\n"
    )
    (lfs / "purpose_summaries.csv").write_text(
        "as_of,purpose,primary_winner\n2026-09-06,A,X|X=1.0\n2026-09-06,B,Y|Y=1.0\n"
    )
    for name, fund in (("A", "X"), ("B", "Y")):
        path = tmp_path / "output" / "goals" / name / f"achievability_{name}.csv"
        path.parent.mkdir(parents=True)
        path.write_text("composition,observed_upper_return\n" + f"{fund}|{fund}=1.0,0.10\n")
    return data, tmp_path / "output" / "purpose_staging" / AS_OF


def _rows(path):
    with path.open(newline="") as f:
        return {row["purpose"]: row for row in csv.DictReader(f)}


def _run(data, command, *args):
    main([command, "--as-of", AS_OF, *args], data_dir=data)


def test_runner_preserves_multiple_turns_and_explains_changes(tmp_path):
    data, directory = _fixture(tmp_path)
    _run(data, "init")
    initial = directory / "simulations" / "turn_000"
    assert (initial / "purpose_review.csv").is_file()
    template = directory / "simulation_input_latest.csv"
    template.write_text("purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct\nA,80,5,,\n")
    first_input = template.read_bytes()
    _run(data, "turn", "--input", str(template))
    first = directory / "simulations" / "turn_001"
    assert (first / "simulation_input.csv").read_bytes() == first_input
    delta = _rows(first / "purpose_review_delta.csv")
    assert delta["A"]["change_in_required_return"] == "increased"
    assert delta["B"]["change_in_required_return"] == "unchanged"
    assert delta["A"]["previous_capital"] == "100.00"
    assert delta["A"]["capital"] == "80.00"
    previous = (first / "purpose_review.csv").read_bytes()
    template.write_text("purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct\nB,,,100,100\n")
    _run(data, "turn", "--input", str(template))
    second = directory / "simulations" / "turn_002"
    assert _rows(second / "purpose_review_delta.csv")["B"]["change_in_required_return"] == "decreased"
    assert (first / "purpose_review.csv").read_bytes() == previous
    state = json.loads((directory / "staging_state.json").read_text())
    assert state["turn"] == 2 and state["pool_capital"] == 0 and state["pool_monthly_sip"] == 0
    assert (data / "lfs" / "purpose.csv").read_text().endswith("B,2036-01-01,2000,10\n")
    _run(data, "commit")
    assert json.loads((directory / "staging_state.json").read_text())["status"] == "COMMITTED"


def test_repeated_init_and_review_do_not_reset_or_overwrite_edits(tmp_path):
    data, directory = _fixture(tmp_path)
    _run(data, "init")
    template = directory / "simulation_input_latest.csv"
    template.write_text("reviewer edits")
    state = (directory / "staging_state.json").read_bytes()
    with pytest.raises(FileExistsError, match="already exists"):
        _run(data, "init")
    _run(data, "review")
    assert template.read_text() == "reviewer edits"
    assert (directory / "staging_state.json").read_bytes() == state


def test_presentation_failure_recovers_without_replaying_financial_turn(tmp_path, monkeypatch):
    data, directory = _fixture(tmp_path)
    _run(data, "init")
    template = directory / "simulation_input_latest.csv"
    template.write_text("purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct\nA,80,5,,\n")
    from lfs import review_runner
    original = review_runner.refresh_review_surface
    def fail(*args, **kwargs):
        raise OSError("presentation failed")
    monkeypatch.setattr(review_runner, "refresh_review_surface", fail)
    with pytest.raises(OSError, match="presentation failed"):
        _run(data, "turn", "--input", str(template))
    before = (directory / "staging_state.json").read_bytes()
    assert json.loads(before)["turn"] == 1
    with pytest.raises(ValueError, match="previous review"):
        _run(data, "turn", "--input", str(template))
    monkeypatch.setattr(review_runner, "refresh_review_surface", original)
    _run(data, "review")
    assert (directory / "staging_state.json").read_bytes() == before
    assert (directory / "simulations" / "turn_001" / "simulation_input.csv").is_file()



def test_compensating_turn_restores_earlier_allocation_without_erasing_history(tmp_path):
    data, directory = _fixture(tmp_path)
    _run(data, "init")
    template = directory / "simulation_input_latest.csv"
    header = "purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct\n"
    template.write_text(header + "A,80,5,,\nB,,,100,100\n")
    _run(data, "turn", "--input", str(template))
    first = directory / "simulations" / "turn_001"
    first_review = _rows(first / "purpose_review.csv")
    template.write_text(header + "A,70,3,,\nB,,,100,100\n")
    _run(data, "turn", "--input", str(template))
    second = directory / "simulations" / "turn_002"
    preserved = (second / "purpose_review.csv").read_bytes()
    template.write_text(header + "B,220,15,,\nA,,,100,100\n")
    _run(data, "turn", "--input", str(template))
    third = directory / "simulations" / "turn_003"
    assert _rows(third / "purpose_review.csv") == first_review
    assert (second / "purpose_review.csv").read_bytes() == preserved
    state = json.loads((directory / "staging_state.json").read_text())
    assert state["working_revision"] == 3
    assert state["pool_capital"] == state["pool_monthly_sip"] == 0
    with (directory / "reconciliation_ledger.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    assert {row["turn"] for row in rows} == {"1", "2", "3"}


def test_cli_review_then_lts_consumes_approved_capital(tmp_path):
    from datetime import date
    from decimal import Decimal
    from lts.runner import run_lts_transition

    data, directory = _fixture(tmp_path)
    positions = data / "lps" / "positions.csv"
    original = positions.read_bytes()
    _run(data, "init")
    template = directory / "simulation_input_latest.csv"
    header = "purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct\n"
    template.write_text(header + "A,80,5,,\n")
    _run(data, "turn", "--input", str(template))
    template.write_text(header + "B,,,100,100\n")
    _run(data, "turn", "--input", str(template))
    _run(data, "commit")
    publication = json.loads((data / "lfs" / "reviewed_capital.json").read_text())
    assert publication["working_revision"] == 2
    result = run_lts_transition(
        purposes_path=data / "lfs" / "purpose.csv",
        positions_path=positions,
        purpose_summaries_path=data / "lfs" / "purpose_summaries.csv",
        transactions_path=data / "lps" / "absent-transactions.csv",
        fund_scope_path=data / "lps" / "absent-scope.csv",
        as_of=date.fromisoformat(AS_OF),
    )
    assert {row.purpose: row.target_capital for row in result.formation.rows} == {
        "A": Decimal("80"), "B": Decimal("220")
    }
    assert positions.read_bytes() == original
    assert result.reviewed_capital_sha256
