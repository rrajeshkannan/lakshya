from datetime import date
from decimal import Decimal as D

import pandas as pd
import pytest

from lps.nav_evidence import NavEvidenceStore
from lps.position_persistence import write_positions
from lps.positions import Position, PositionId
from lps.transaction_persistence import write_transactions
from lps.transactions import Transaction
from lps.purpose_capital import observe_purpose_capital

T = date(2026, 9, 10)


def fixture(tmp_path, *, empty=False):
    nav = tmp_path / "nav"
    nav.mkdir()
    store = NavEvidenceStore(nav / "X.json")
    store.create(isin="X", scheme_code=1, source="test",
                 nav=pd.DataFrame({"date": ["2026-09-01", "2026-09-10", "2026-09-15"],
                                   "nav": [100.0, 110.0, 120.0]}),
                 retrieved_at="2026-09-16T00:00:00+05:30")
    book, ledger = tmp_path / "positions.csv", tmp_path / "transactions.csv"
    rows = [] if empty else [
        Position(PositionId("Amma", "F1", "X", "slice-1"), D(4), D(110), D(440), "A"),
        Position(PositionId("Amma", "F1", "X", "slice-2"), D(6), D(110), D(660), "B"),
    ]
    transactions = [] if empty else [
        Transaction(date(2026, 9, 5), "Purchase", "Amma", "F1", "X", D(10), None, None, "test")
    ]
    write_positions(book, rows)
    write_transactions(ledger, transactions)
    return dict(positions_path=book, transactions_path=ledger, nav_dir=nav), rows, transactions


def test_latest_attribution_projected_without_reconstruction_or_history(tmp_path):
    args, _, _ = fixture(tmp_path)
    before = args["positions_path"].read_bytes()
    # A later acceptance is irrelevant: latest attribution is the contract.
    receipt = tmp_path / "attribution_acceptances" / "test" / "acceptance.json"
    receipt.parent.mkdir(parents=True)
    receipt.write_text('{"as_of": "2026-09-15"}')
    assert observe_purpose_capital(T, **args).capital == {"A": D(440), "B": D(660)}
    assert args["positions_path"].read_bytes() == before


def test_stale_valuation_rejected_instead_of_second_book(tmp_path):
    args, _, _ = fixture(tmp_path)
    before = args["positions_path"].read_bytes()
    with pytest.raises(ValueError, match="run LPS valuation first"):
        observe_purpose_capital(date(2026, 9, 15), **args)
    assert args["positions_path"].read_bytes() == before


def test_later_transactions_require_common_current_boundary(tmp_path):
    args, rows, transactions = fixture(tmp_path)
    write_transactions(args["transactions_path"], transactions + [
        Transaction(date(2026, 9, 15), "Purchase", "Amma", "F1", "X", D(1), None, None, "later")
    ])
    with pytest.raises(ValueError, match="later unit-bearing Transactions"):
        observe_purpose_capital(T, **args)


def test_unresolved_attribution_and_inconsistent_book_fail_closed(tmp_path):
    args, rows, _ = fixture(tmp_path)
    p = rows[0]
    write_positions(args["positions_path"], [Position(p.id, p.units, p.nav, p.market_value), rows[1]])
    with pytest.raises(ValueError, match="no accepted Purpose"):
        observe_purpose_capital(T, **args)
    write_positions(args["positions_path"], rows[:1])
    with pytest.raises(ValueError, match="disagree with the Transaction ledger"):
        observe_purpose_capital(T, **args)


@pytest.mark.parametrize("empty", [False, True])
def test_in_memory_projection_needs_no_intermediate_csv(tmp_path, monkeypatch, empty):
    import lfs.mission.resilient_pipeline as pipeline
    args, _, _ = fixture(tmp_path, empty=empty)
    monkeypatch.setattr(pipeline, "OUTPUT_DIR", tmp_path / "output")
    monkeypatch.setattr(pipeline, "CURRENT_POSITIONS_PATH", args["positions_path"])
    monkeypatch.setattr(pipeline, "TRANSACTIONS_PATH", args["transactions_path"])
    monkeypatch.setattr(pipeline, "NAV_DIR", args["nav_dir"])
    intent = tmp_path / "purpose.csv"
    intent.write_text("name,due,desired,monthly_plan\nA,2036-09-10,5000,10\nB,2036-09-10,6000,20\n")
    monkeypatch.setattr(pipeline, "PURPOSES_PATH", intent)
    purposes, provenance = pipeline._prepare_purpose_inputs(T)
    assert {p.name: p.capital for p in purposes} == ({"A": 0, "B": 0} if empty else {"A": 440, "B": 660})
    assert provenance["capital_by_purpose"] == ({} if empty else {"A": "440", "B": "660"})
    assert pipeline._prepare_purpose_inputs(T)[1] == provenance
    assert not list((tmp_path / "output").rglob("*_as_of_*.csv"))
