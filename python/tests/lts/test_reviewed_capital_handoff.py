from datetime import date
from decimal import Decimal
import json
import shutil

import pytest

from lfs.purpose_staging.staging import initialize_staging, run_turn, commit_staging
from lfs.reviewed_capital import target_capital
from lts.runner import run_lts_transition, persist_lts_artifacts

AS_OF = "2026-09-06"
D = Decimal


def fixture(tmp_path):
    data = tmp_path / "data"
    lfs = data / "lfs"
    lps = data / "lps"
    lfs.mkdir(parents=True)
    lps.mkdir()
    purposes = lfs / "purpose.csv"
    purposes.write_text("name,due,desired,monthly_plan\nA,NA,,\nB,NA,,\n")
    positions = lps / "positions.csv"
    positions.write_text(
        "investor,folio,isin,units,nav,market_value,purpose\n"
        "I,F1,X,10,10,100,A\nI,F2,Y,10,20,200,B\n"
    )
    summaries = lfs / "purpose_summaries.csv"
    summaries.write_text("as_of,purpose,primary_winner\n2026-09-06,A,X|X=1.0\n2026-09-06,B,Y|Y=1.0\n")
    args = dict(purposes_path=purposes, positions_path=positions,
                purpose_summaries_path=summaries, fund_scope_path=lps / "absent.csv",
                transactions_path=lps / "absent-transactions.csv", as_of=date.fromisoformat(AS_OF))
    return data, args


def commit_transfer(tmp_path, data, amount="80", acquire="100"):
    initialize_staging(AS_OF, data_dir=data)
    turn = tmp_path / "turn.csv"
    turn.write_text("purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct\n"
                    f"A,{amount},,,\nB,,,{acquire},\n")
    run_turn(AS_OF, turn, data_dir=data)
    commit_staging(AS_OF, data_dir=data)


def test_committed_transfer_reaches_cascade_and_survives_output_cleanup(tmp_path):
    data, args = fixture(tmp_path)
    before = args["positions_path"].read_bytes()
    commit_transfer(tmp_path, data)
    shutil.rmtree(tmp_path / "output")
    result = run_lts_transition(**args)
    assert {row.purpose: row.target_capital for row in result.formation.rows} == {"A": D("80"), "B": D("220")}
    totals = {name: sum((s.market_value for s in result.cascade.slices if s.purpose == name), D(0)) for name in ("A", "B")}
    assert totals == {"A": D("80"), "B": D("220")}
    assert args["positions_path"].read_bytes() == before
    assert result.reviewed_capital_sha256
    assert run_lts_transition(**args).formation == result.formation
    written = persist_lts_artifacts(result, as_of=AS_OF, lts_root=data / "lts")
    manifest = json.loads(written["manifest"].read_text())
    assert manifest["capital_source"] == "reviewed"
    assert manifest["reviewed_capital_sha256"] == result.reviewed_capital_sha256


def test_no_transfer_preserves_exact_capital_and_full_release_is_zero():
    current = {"A": D("100.004"), "B": D("200.003")}
    assert target_capital(current, {"A": D("100"), "B": D("200")}) == current
    assert target_capital(current, {"A": D("0"), "B": D("300")}) == {"A": D("0"), "B": D("300.007")}
    with pytest.raises(ValueError, match="conserve"):
        target_capital(current, {"A": D("99"), "B": D("200")})


def test_missing_publication_requires_explicit_legacy_mode(tmp_path):
    data, args = fixture(tmp_path)
    with pytest.raises(FileNotFoundError, match="reviewed capital missing"):
        run_lts_transition(**args)
    result = run_lts_transition(**args, allow_legacy_current_capital=True)
    assert {row.purpose: row.target_capital for row in result.formation.rows} == {"A": D("100"), "B": D("200")}
    assert result.reviewed_capital_sha256 is None


@pytest.mark.parametrize("source", ["positions_path", "purposes_path", "purpose_summaries_path"])
def test_changed_source_rejects_committed_allocation_even_in_legacy_mode(tmp_path, source):
    data, args = fixture(tmp_path)
    commit_transfer(tmp_path, data)
    path = args[source]
    path.write_text(path.read_text() + "\n")
    with pytest.raises(ValueError, match="provenance mismatch"):
        run_lts_transition(**args, allow_legacy_current_capital=True)


def test_uncommitted_or_incomplete_review_cannot_be_used(tmp_path):
    data, args = fixture(tmp_path)
    commit_transfer(tmp_path, data)
    initialize_staging(AS_OF, data_dir=data)
    with pytest.raises(ValueError, match="uncommitted review"):
        run_lts_transition(**args)
    shutil.rmtree(tmp_path / "output")
    path = data / "lfs" / "reviewed_capital.json"
    payload = json.loads(path.read_text())
    payload["status"] = "PREPARING"
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="publication is incomplete"):
        run_lts_transition(**args, allow_legacy_current_capital=True)


def test_changed_inputs_block_commit_without_mutating_intent(tmp_path):
    data, args = fixture(tmp_path)
    initialize_staging(AS_OF, data_dir=data)
    before = args["purposes_path"].read_bytes()
    path = args["positions_path"]
    path.write_text(path.read_text() + "\n")
    with pytest.raises(ValueError, match="Staging source changed"):
        commit_staging(AS_OF, data_dir=data)
    assert args["purposes_path"].read_bytes() == before
    assert not (data / "lfs" / "reviewed_capital.json").exists()


def test_large_capital_keeps_paise_and_fractional_acquisitions_conserve_pool(tmp_path):
    data, args = fixture(tmp_path)
    args["positions_path"].write_text(
        "investor,folio,isin,units,nav,market_value,purpose\n"
        "I,F1,X,1,2357153.42,2357153.42,A\nI,F2,Y,1,200,200,B\n"
    )
    initialize_staging(AS_OF, data_dir=data)
    turn = tmp_path / "turn.csv"
    turn.write_text("purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct\n"
                    "A,2357153.39,,50,\nB,,,50,\n")
    run_turn(AS_OF, turn, data_dir=data)
    commit_staging(AS_OF, data_dir=data)
    payload = json.loads((data / "lfs" / "reviewed_capital.json").read_text())
    assert {k: D(v) for k, v in payload["target_capital"].items()} == {"A": D("2357153.41"), "B": D("200.01")}


def test_corrupt_target_rejected(tmp_path):
    data, args = fixture(tmp_path)
    commit_transfer(tmp_path, data)
    path = data / "lfs" / "reviewed_capital.json"
    payload = json.loads(path.read_text())
    payload["target_capital"] = {"A": "90", "B": "210"}
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="does not match"):
        run_lts_transition(**args)



def test_manual_working_capital_edit_cannot_be_committed(tmp_path):
    data, args = fixture(tmp_path)
    directory = initialize_staging(AS_OF, data_dir=data)
    path = directory / "purposes_staged.csv"
    path.write_text(path.read_text().replace("100.00", "90.00").replace("200.00", "210.00"))
    with pytest.raises(ValueError, match="completed working revision"):
        commit_staging(AS_OF, data_dir=data)


def test_legacy_mode_cannot_bypass_uncommitted_new_review(tmp_path):
    data, args = fixture(tmp_path)
    initialize_staging(AS_OF, data_dir=data)
    with pytest.raises(ValueError, match="legacy mode is not applicable"):
        run_lts_transition(**args, allow_legacy_current_capital=True)


def test_multi_turn_capital_and_sip_review_repurposes_retained_holding(tmp_path):
    import csv
    from lts.models import TransitionDisposition

    data, args = fixture(tmp_path)
    args["purposes_path"].write_text(
        "name,due,desired,monthly_plan\n"
        "A,2036-01-01,1800,10\nB,2036-01-01,4000,20\n"
    )
    for name, isin in (("A", "X"), ("B", "Y")):
        checkpoint = tmp_path / "output" / "goals" / name / f"achievability_{name}.csv"
        checkpoint.parent.mkdir(parents=True)
        checkpoint.write_text(
            "composition,observed_upper_return\n"
            f"{isin}|{isin}=1.0,0.10\n"
        )

    original = args["positions_path"].read_bytes()
    original_intent = args["purposes_path"].read_bytes()
    original_final = args["purpose_summaries_path"].read_bytes()
    directory = initialize_staging(AS_OF, data_dir=data)

    def turn(index, rows):
        path = tmp_path / f"turn_{index}.csv"
        path.write_text(
            "purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct\n" + rows
        )
        run_turn(AS_OF, path, data_dir=data)
        state = json.loads((directory / "staging_state.json").read_text())
        assert state["working_revision"] == index
        assert args["positions_path"].read_bytes() == original
        assert args["purposes_path"].read_bytes() == original_intent
        assert args["purpose_summaries_path"].read_bytes() == original_final
        with (directory / "achievability_latest.csv").open(newline="") as handle:
            evidence = {row["purpose"]: row for row in csv.DictReader(handle)}
        return state, evidence

    first, evidence1 = turn(1, "A,80,5,,\n")
    assert first["pool_capital"] == 20
    assert first["pool_monthly_sip"] == 5
    with pytest.raises(ValueError, match="common-pool balances remain"):
        commit_staging(AS_OF, data_dir=data)

    second, evidence2 = turn(2, "B,,,50,40\n")
    assert second["pool_capital"] == 10
    assert second["pool_monthly_sip"] == 3
    assert D(evidence2["B"]["required_annual_return"]) < D(evidence1["B"]["required_annual_return"])

    third, evidence3 = turn(3, "B,,,100,100\n")
    assert third["pool_capital"] == 0
    assert third["pool_monthly_sip"] == 0
    assert D(evidence3["B"]["required_annual_return"]) < D(evidence2["B"]["required_annual_return"])
    assert evidence3["A"]["required_annual_return"] == evidence1["A"]["required_annual_return"]

    commit_staging(AS_OF, data_dir=data)
    publication = json.loads((data / "lfs" / "reviewed_capital.json").read_text())
    assert publication["working_revision"] == 3
    with args["purposes_path"].open(newline="") as handle:
        sip = {row["name"]: D(row["monthly_plan"]) for row in csv.DictReader(handle)}
    assert sip == {"A": D("5"), "B": D("25")}
    assert args["purpose_summaries_path"].read_bytes() == original_final

    result = run_lts_transition(**args)
    assert {row.purpose: row.target_capital for row in result.formation.rows} == {"A": D("80"), "B": D("220")}
    assert all(row.disposition is TransitionDisposition.RETAIN for row in result.cascade.slices)
    source_x = [row for row in result.cascade.slices if row.current_isin == "X"]
    assert {row.purpose: row.units for row in source_x} == {"A": D("8"), "B": D("2")}
    assert len({row.target_slice for row in source_x}) == 2
    assert all(row.target_folio == row.current_folio == "F1" for row in source_x)
    assert all(row.target_investor == row.current_investor == "I" for row in source_x)
    assert all(row.target_isin == row.current_isin == "X" for row in source_x)
    assert args["positions_path"].read_bytes() == original
