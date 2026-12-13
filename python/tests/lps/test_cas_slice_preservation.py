from datetime import date
from decimal import Decimal as D

import pytest

from lps.cas_import.runner import persist_investor_observation
from lps.position_persistence import read_positions, write_positions
from lps.positions import Position, PositionId
from lps.transaction_persistence import read_transactions, write_transactions
from lps.transactions import Transaction


def tx(units, *, folio="F1", investor="Amma", isin="X", day="2026-09-01"):
    return Transaction(date.fromisoformat(day), "Purchase" if D(units) > 0 else "Redemption",
                       investor, folio, isin, D(units), None, None, "test")


def position(folio, isin, units, purpose, slice_name="slice-1", investor="Amma"):
    return Position(PositionId(investor, folio, isin, slice_name), D(units),
                    D(10), D(units) * 10, purpose)


def fixture(tmp_path):
    ledger, positions = tmp_path/"transactions.csv", tmp_path/"positions.csv"
    transactions = [tx("100"), tx("20", folio="F2"), tx("50", investor="Appanna")]
    write_transactions(ledger, transactions)
    write_positions(positions, [
        position("F1", "X", "40", "A"),
        position("F1", "X", "60", "B", "slice-2"),
        position("F2", "X", "20", "A"),
        position("F1", "X", "50", "B", investor="Appanna"),
    ])
    return ledger, positions, transactions


def observe(ledger, positions, incoming):
    return persist_investor_observation("Amma", incoming, transactions_path=ledger, positions_path=positions)


def test_repeat_import_preserves_shared_slices_and_updates_dedicated_holding(tmp_path):
    ledger, positions, transactions = fixture(tmp_path)
    other = next(p for p in read_positions(positions) if p.id.investor == "Appanna")
    incoming = transactions[:2] + [tx("5", folio="F2", day="2026-10-01")]
    count, unassigned = observe(ledger, positions, incoming)
    assert count == 3 and unassigned == []
    rows = read_positions(positions)
    assert [(p.id.slice, p.purpose, p.units) for p in rows if p.id.investor == "Amma" and p.id.folio == "F1"] == [
        ("slice-1", "A", D(40)), ("slice-2", "B", D(60))]
    assert next(p for p in rows if p.id.folio == "F2").units == D(25)
    assert other in rows
    assert all(p.nav is None and p.market_value is None for p in rows if p.id.investor == "Amma")
    before = (ledger.read_bytes(), positions.read_bytes())
    observe(ledger, positions, list(reversed(incoming)))
    assert (ledger.read_bytes(), positions.read_bytes()) == before


@pytest.mark.parametrize("movements", [["5"], ["-5"], ["5", "-5"]])
def test_changed_shared_holding_stops_before_both_file_replacements(tmp_path, movements):
    ledger, positions, transactions = fixture(tmp_path)
    before = (ledger.read_bytes(), positions.read_bytes())
    with pytest.raises(ValueError, match="Human reconciliation required"):
        observe(ledger, positions, transactions[:2] + [tx(n, day="2026-10-01") for n in movements])
    assert (ledger.read_bytes(), positions.read_bytes()) == before


def test_fully_liquidated_shared_holding_preserves_zero_unit_attribution_history(tmp_path):
    ledger, positions, transactions = fixture(tmp_path)
    observe(ledger, positions, transactions[:2] + [tx("-100", day="2026-10-01")])
    assert {(p.id.slice, p.purpose, p.units) for p in read_positions(positions)
            if p.id.investor == "Amma" and p.id.folio == "F1"} == {
        ("slice-1", "A", D(0)), ("slice-2", "B", D(0))}


def test_new_actual_folio_observed_without_guessed_purpose(tmp_path):
    ledger, positions, transactions = fixture(tmp_path)
    count, unassigned = observe(ledger, positions, transactions[:2] + [tx("7", folio="F3", isin="Y")])
    assert count == 4 and unassigned == [("Amma", "F3", "Y")]
    row = next(p for p in read_positions(positions) if p.id.folio == "F3")
    assert row.id.slice == "slice-1" and row.units == 7 and row.purpose is None


def test_missing_prior_unit_event_blocks_full_history_replacement(tmp_path):
    ledger, positions, transactions = fixture(tmp_path)
    before = (ledger.read_bytes(), positions.read_bytes())
    with pytest.raises(ValueError, match="omits or revises"):
        observe(ledger, positions, transactions[1:2])
    assert (ledger.read_bytes(), positions.read_bytes()) == before


def test_disagreement_with_prior_ledger_is_not_silently_corrected(tmp_path):
    ledger, positions, transactions = fixture(tmp_path)
    rows = read_positions(positions)
    write_positions(positions, rows + [position("F4", "X", "1", "A")])
    before = (ledger.read_bytes(), positions.read_bytes())
    with pytest.raises(ValueError, match="prior Transaction ledger"):
        observe(ledger, positions, transactions[:2])
    assert (ledger.read_bytes(), positions.read_bytes()) == before


def test_first_import_establishes_physical_evidence_not_attribution(tmp_path):
    ledger, positions = tmp_path/"transactions.csv", tmp_path/"positions.csv"
    assert observe(ledger, positions, [tx("100")]) == (1, [("Amma", "F1", "X")])
    assert read_positions(positions) == [Position(PositionId("Amma", "F1", "X"), D(100))]
    assert read_transactions(ledger) == [tx("100")]


def test_shared_exception_review_roundtrip(tmp_path):
    from lps.cas_import.slice_preservation import SharedAttributionRequired
    ledger, positions, transactions = fixture(tmp_path)
    incoming = transactions[:2] + [tx("-5", day="2026-10-01")]
    before = (ledger.read_bytes(), positions.read_bytes())
    with pytest.raises(SharedAttributionRequired) as exc:
        observe(ledger, positions, incoming)
    holding = ("Amma","F1","X")
    rows, total = exc.value.reviews[holding]
    assert total == 95
    assert (ledger.read_bytes(), positions.read_bytes()) == before
    rows[0]["units"] = "35"
    persist_investor_observation("Amma", incoming, transactions_path=ledger,
                                 positions_path=positions, allocations={holding: rows}, purposes={"A","B"})
    assert {(p.purpose,p.units) for p in read_positions(positions)
            if p.id.investor=="Amma" and p.id.folio=="F1"} == {("A",D(35)),("B",D(60))}
    # A stale review cannot authorize another physical change.
    with pytest.raises(ValueError, match="stale"):
        persist_investor_observation("Amma", incoming+[tx("-1",day="2026-10-02")],
            transactions_path=ledger,positions_path=positions,allocations={holding:rows},purposes={"A","B"})


def test_shared_review_rejects_nonconserving_allocation(tmp_path):
    from lps.cas_import.slice_preservation import SharedAttributionRequired
    ledger, positions, transactions = fixture(tmp_path)
    incoming = transactions[:2]+[tx("5",day="2026-10-01")]
    with pytest.raises(SharedAttributionRequired) as exc:
        observe(ledger,positions,incoming)
    holding=("Amma","F1","X")
    rows,_=exc.value.reviews[holding]
    before=(ledger.read_bytes(),positions.read_bytes())
    with pytest.raises(ValueError,match="conserve observed"):
        persist_investor_observation("Amma",incoming,transactions_path=ledger,positions_path=positions,
                                     allocations={holding:rows},purposes={"A","B"})
    assert (ledger.read_bytes(),positions.read_bytes())==before
