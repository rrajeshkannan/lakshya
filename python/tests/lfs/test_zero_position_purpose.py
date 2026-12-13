"""Zero-position Purpose is a valid intent, not missing valuation evidence."""
from datetime import date
from decimal import Decimal as D
import csv
import json

import pytest

from lfs.mission.purpose_loader import load_purposes
from lfs.mission.achievability import required_annual_return
from lfs.purpose_staging.staging import initialize_staging, run_turn, commit_staging
from lts.runner import run_lts_transition
from lps.purpose_capital import exact_purpose_capital_from_positions

AS_OF = "2026-09-06"
HEADER = "investor,folio,isin,units,nav,market_value,purpose\n"


def fixture(tmp_path, *, empty=False):
    data = tmp_path / "data"
    lfs, lps = data / "lfs", data / "lps"
    lfs.mkdir(parents=True)
    lps.mkdir()
    intent = lfs / "purpose.csv"
    intent.write_text("name,due,desired,monthly_plan\nA,NA,,\nB,2036-01-01,2400,20\n")
    positions = lps / "positions.csv"
    positions.write_text(HEADER + ("" if empty else "Amma,F1,X,1,100,100,A\n"))
    summary = lfs / "purpose_summaries.csv"
    summary.write_text("as_of,purpose,primary_winner\n2026-09-06,A,X|X=1.0\n2026-09-06,B,Y|Y=1.0\n")
    checkpoint = tmp_path / "output" / "goals" / "B" / "achievability_B.csv"
    checkpoint.parent.mkdir(parents=True)
    checkpoint.write_text("composition,observed_upper_return\nY|Y=1.0,0.10\n")
    return data, dict(purposes_path=intent, positions_path=positions,
                      purpose_summaries_path=summary, as_of=date.fromisoformat(AS_OF),
                      fund_scope_path=lps/"absent.csv", transactions_path=lps/"absent-transactions.csv")


@pytest.mark.parametrize("funding", ["none", "transfer", "new"])
def test_zero_position_purpose_through_review_and_transition(tmp_path, funding):
    data, args = fixture(tmp_path)
    before = args["positions_path"].read_bytes()
    loaded = load_purposes(args["as_of"], purposes_path=args["purposes_path"], positions_path=args["positions_path"])
    new = next(p for p in loaded if p.name == "B")
    assert new.capital == 0 and new.monthly_contribution == 20
    assert required_annual_return(new) is not None
    directory = initialize_staging(AS_OF, data_dir=data)
    with (directory/"purposes_staged.csv").open(newline="") as handle:
        assert {r["name"]: D(r["value"]) for r in csv.DictReader(handle)} == {"A": D(100), "B": D(0)}
    turn = tmp_path/"turn.csv"
    turn.write_text("purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct\n" +
                    ("A,80,,,\nB,,,100,\n" if funding == "transfer" else "B,,,100,\n" if funding == "new" else "B,,,,\n"))
    run_turn(AS_OF, turn, data_dir=data, additional_capital="20" if funding == "new" else None)
    commit_staging(AS_OF, data_dir=data)
    plan = run_lts_transition(**args)
    expected = {"A": D(80 if funding == "transfer" else 100), "B": D(0 if funding == "none" else 20)}
    assert {r.purpose: r.target_capital for r in plan.formation.rows} == expected
    assert sum((r.market_value for r in plan.cascade.slices), D(0)) == 100
    assert sum((r.amount for r in plan.cascade.additional_investments), D(0)) == (20 if funding == "new" else 0)
    assert args["positions_path"].read_bytes() == before


@pytest.mark.parametrize("extra", ["0", "20"])
def test_empty_observed_book_is_not_a_missing_file(tmp_path, extra):
    data, args = fixture(tmp_path, empty=True)
    initialize_staging(AS_OF, data_dir=data)
    turn = tmp_path/"turn.csv"
    turn.write_text("purpose,value,monthly_plan,capital_acquire_pct,sip_acquire_pct\nB,,,100,\n")
    run_turn(AS_OF, turn, data_dir=data, additional_capital=extra)
    commit_staging(AS_OF, data_dir=data)
    result = run_lts_transition(**args)
    assert not result.cascade.slices
    assert sum((row.amount for row in result.monthly_investments), D(0)) == D(20)
    assert all(row.purpose == "B" and row.folio.startswith("NEW_FOLIO_") and row.slice == "slice-1" for row in result.monthly_investments)
    assert sum((row.amount for row in result.cascade.additional_investments), D(0)) == D(extra)
    assert args["positions_path"].read_text() == HEADER


@pytest.mark.parametrize("value", ["", "NaN", "-1"])
def test_invalid_active_valuation_does_not_become_zero(tmp_path, value):
    data, args = fixture(tmp_path)
    args["positions_path"].write_text(HEADER + f"Amma,F1,X,1,100,{value},B\n")
    with pytest.raises(ValueError, match="market value"):
        load_purposes(args["as_of"], purposes_path=args["purposes_path"], positions_path=args["positions_path"])
    with pytest.raises(ValueError, match="market value"):
        initialize_staging(AS_OF, data_dir=data)


def test_inactive_unvalued_record_does_not_require_a_live_valuation(tmp_path):
    data, args = fixture(tmp_path)
    with args["positions_path"].open("a") as handle:
        handle.write("Amma,F2,Y,0,,,B\n")
    assert exact_purpose_capital_from_positions(args["positions_path"]) == {"A": D(100)}
    assert next(p for p in load_purposes(args["as_of"], purposes_path=args["purposes_path"],
                                       positions_path=args["positions_path"]) if p.name == "B").capital == 0


def test_orphaned_capital_is_not_discarded_on_purpose_removal(tmp_path):
    data, args = fixture(tmp_path)
    args["positions_path"].write_text(HEADER + "Amma,F1,X,1,100,100,Closed\n")
    with pytest.raises(ValueError, match="undeclared Purposes"):
        initialize_staging(AS_OF, data_dir=data)
    with pytest.raises(ValueError, match="undeclared Purposes"):
        load_purposes(args["as_of"], purposes_path=args["purposes_path"], positions_path=args["positions_path"])


def test_positive_target_without_any_funding_has_no_finite_return(tmp_path):
    data, args = fixture(tmp_path)
    args["purposes_path"].write_text("name,due,desired,monthly_plan\nA,NA,,\nB,2036-01-01,2400,0\n")
    new = next(p for p in load_purposes(args["as_of"], purposes_path=args["purposes_path"],
                                      positions_path=args["positions_path"]) if p.name == "B")
    assert new.capital == 0
    with pytest.raises(ValueError, match="no initial capital or monthly funding"):
        required_annual_return(new)
