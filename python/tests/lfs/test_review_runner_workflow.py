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



def test_additional_funding_review_and_commit_without_creating_positions(tmp_path):
    from decimal import Decimal as D
    from datetime import date
    from lts.runner import run_lts_transition
    data, directory = _fixture(tmp_path)
    positions = data / "lps" / "positions.csv"
    final = data / "lfs" / "purpose_summaries.csv"
    original, winners = positions.read_bytes(), final.read_bytes()
    _run(data, "init")
    template = directory / "simulation_input_latest.csv"
    header = "purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct\n"
    template.write_text(header + "A,,,50,50\n")
    _run(data, "turn", "--input", str(template), "--additional-capital", "50", "--additional-monthly-sip", "10")
    state = json.loads((directory / "staging_state.json").read_text())
    assert state["pool_capital"] == 25 and state["pool_monthly_sip"] == 5
    assert _rows(directory / "purpose_review_delta_latest.csv")["A"]["change_in_required_return"] == "decreased"
    template.write_text(header + "B,,,100,100\n")
    _run(data, "turn", "--input", str(template))
    state = json.loads((directory / "staging_state.json").read_text())
    assert state["pool_capital"] == state["pool_monthly_sip"] == 0
    _run(data, "commit")
    publication = json.loads((data / "lfs" / "reviewed_capital.json").read_text())
    assert publication["schema_version"] == 2
    assert {k: D(v) for k, v in publication["target_capital"].items()} == {"A": D(125), "B": D(225)}
    assert publication["initial_monthly_sip"] == "20.00"
    assert publication["additional_monthly_sip"] == "10.00"
    assert positions.read_bytes() == original and final.read_bytes() == winners
    result = run_lts_transition(purposes_path=data/"lfs"/"purpose.csv", positions_path=positions,
        purpose_summaries_path=final, transactions_path=data/"lps"/"absent-transactions.csv",
        fund_scope_path=data/"lps"/"absent-scope.csv", as_of=date.fromisoformat(AS_OF))
    assert sum((row.market_value for row in result.cascade.slices), D(0)) == D(300)
    assert sum((row.amount for row in result.cascade.additional_investments), D(0)) == D(50)
    assert {row.purpose: row.target_capital for row in result.formation.rows} == {"A": D(125), "B": D(225)}
    assert positions.read_bytes() == original
    from lts.runner import persist_lts_artifacts, write_transition_manifest
    artifacts = persist_lts_artifacts(result, as_of=AS_OF, lts_root=data/"lts")
    with artifacts["additional_investment_plan"].open(newline="") as handle:
        investments = list(csv.DictReader(handle))
    assert sum((D(row["investment_amount"]) for row in investments), D(0)) == D(50)
    assert set(investments[0]) == {"investor", "folio", "isin", "slice", "purpose",
                                   "pre_rounding_amount", "investment_amount", "rounding_delta"}
    manifest = json.loads(artifacts["manifest"].read_text())
    assert D(manifest["portfolio_market_value"]) == D(300)
    assert D(manifest["additional_capital"]) == D(50)
    assert D(manifest["target_capital"]) == D(350)
    assert D(manifest["monthly_sip_total"]) == D(30)
    with artifacts["monthly_sip_plan"].open(newline="") as handle:
        monthly = list(csv.DictReader(handle))
    assert sum((D(row["monthly_sip_amount"]) for row in monthly), D(0)) == D(30)
    assert {row["investor"]: sum((D(item["monthly_sip_amount"]) for item in monthly if item["investor"] == row["investor"]), D(0)) for row in monthly} == {"Amma": D(15), "Appanna": D(15)}
    assert {(row["investor"], row["purpose"], row["isin"]): (row["folio"], row["slice"]) for row in monthly} == {(row["investor"], row["purpose"], row["isin"]): (row["folio"], row["slice"]) for row in investments}
    pending = write_transition_manifest(lts_manifest_path=artifacts["manifest"],
        playbook_path=artifacts["execution_playbook"], destination=data/"lps"/"transition_manifest.json")
    assert json.loads(pending.read_text())["orders"] == []
    assert positions.read_bytes() == original


def test_revoke_extra_funding_requires_release(tmp_path):
    data, directory = _fixture(tmp_path)
    _run(data, "init")
    template = directory / "simulation_input_latest.csv"
    header = "purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct\n"
    template.write_text(header + "A,,,100,100\n")
    _run(data, "turn", "--input", str(template), "--additional-capital", "20", "--additional-monthly-sip", "5")
    before = (directory / "staging_state.json").read_bytes()
    template.write_text(header + "A,,,,\n")
    with pytest.raises(ValueError, match="release resources first"):
        _run(data, "turn", "--input", str(template), "--additional-capital", "0")
    assert (directory / "staging_state.json").read_bytes() == before
    template.write_text(header + "A,100,10,,\n")
    _run(data, "turn", "--input", str(template), "--additional-capital", "0", "--additional-monthly-sip", "0")
    state = json.loads((directory / "staging_state.json").read_text())
    assert state["pool_capital"] == state["pool_monthly_sip"] == 0
    assert state["additional_capital"] == state["additional_monthly_sip"] == "0.00"
    assert (directory / "simulations" / "turn_001" / "staging_state.json").read_bytes() == before
    _run(data, "commit")


@pytest.mark.parametrize("bad", ["-1", "NaN", "Infinity", "0.001"])
def test_invalid_additional_funding_does_not_advance_turn(tmp_path, bad):
    data, directory = _fixture(tmp_path)
    _run(data, "init")
    before = (directory / "staging_state.json").read_bytes()
    with pytest.raises(ValueError):
        _run(data, "turn", "--input", str(directory / "simulation_input_latest.csv"), "--additional-monthly-sip", bad)
    assert (directory / "staging_state.json").read_bytes() == before


def test_monthly_only_addition_preserves_existing_transition_and_paise(tmp_path):
    from datetime import date
    from decimal import Decimal as D
    from lts.runner import run_lts_transition
    data, directory = _fixture(tmp_path)
    _run(data, "init")
    template = directory / "simulation_input_latest.csv"
    template.write_text("purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct\nA,,,,50\nB,,,,50\n")
    _run(data, "turn", "--input", str(template), "--additional-monthly-sip", "0.03")
    _run(data, "commit")
    with (data / "lfs" / "purpose.csv").open(newline="") as f:
        assert {row["name"]: D(row["monthly_plan"]) for row in csv.DictReader(f)} == {"A": D("10.02"), "B": D("10.01")}
    result = run_lts_transition(purposes_path=data/"lfs"/"purpose.csv",
        positions_path=data/"lps"/"positions.csv", purpose_summaries_path=data/"lfs"/"purpose_summaries.csv",
        transactions_path=data/"lps"/"absent-transactions.csv", fund_scope_path=data/"lps"/"absent-scope.csv",
        as_of=date.fromisoformat(AS_OF))
    assert {row.purpose: row.target_capital for row in result.formation.rows} == {"A": D(100), "B": D(200)}


def test_previous_reviewed_capital_schema_remains_readable(tmp_path):
    from datetime import date
    from decimal import Decimal as D
    from lts.runner import run_lts_transition
    data, directory = _fixture(tmp_path)
    _run(data, "init")
    _run(data, "commit")
    path = data / "lfs" / "reviewed_capital.json"
    payload = json.loads(path.read_text())
    payload["schema_version"] = 1
    for key in ("additional_capital", "initial_monthly_sip", "additional_monthly_sip"):
        del payload[key]
    path.write_text(json.dumps(payload))
    result = run_lts_transition(purposes_path=data/"lfs"/"purpose.csv",
        positions_path=data/"lps"/"positions.csv", purpose_summaries_path=data/"lfs"/"purpose_summaries.csv",
        transactions_path=data/"lps"/"absent-transactions.csv", fund_scope_path=data/"lps"/"absent-scope.csv",
        as_of=date.fromisoformat(AS_OF))
    assert {row.purpose: row.target_capital for row in result.formation.rows} == {"A": D(100), "B": D(200)}
