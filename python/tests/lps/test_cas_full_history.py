"""Exercise the CAS runner against synthetic parsed statements, not private PDFs."""
from dataclasses import replace
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from lps.cas_import import runner
from lps.position_persistence import read_positions, write_positions
from lps.positions import Position, PositionId
from lps.transaction_persistence import read_transactions, write_transactions
from lps.transactions import Transaction


def scheme(isin="X", *, opening="0", closing="20", movements=("20",)):
    transactions = [
        SimpleNamespace(
            date=date(2026, 9, 1), description="test", amount=None,
            units=D(units), nav=None, type="PURCHASE" if D(units) > 0 else "REDEMPTION",
        )
        for units in movements
    ]
    return SimpleNamespace(
        scheme="Test Fund", isin=isin, open=D(opening), close=D(closing),
        transactions=transactions,
    )


@pytest.fixture
def import_cas(tmp_path, monkeypatch):
    ledger, positions = tmp_path / "transactions.csv", tmp_path / "positions.csv"
    monkeypatch.setattr(runner, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(runner, "TRANSACTIONS_PATH", ledger)
    monkeypatch.setattr(runner, "POSITIONS_PATH", positions)

    def observe(*schemes):
        data = SimpleNamespace(
            investor_info=SimpleNamespace(name="Printed Name"),
            folios=[SimpleNamespace(folio="F1", schemes=schemes)],
        )
        monkeypatch.setattr(runner, "_load_casparser", lambda: SimpleNamespace(
            read_cas_pdf=lambda *_: data,
        ))
        runner.run(tmp_path / "test.pdf", "test", investor="Amma")

    return observe, ledger, positions


@pytest.mark.parametrize("existing", [False, True])
def test_nonzero_opening_rejected_before_factual_writes(import_cas, existing):
    observe, ledger, positions = import_cas
    if existing:
        # A different investor has already established a valid book.
        write_transactions(ledger, [Transaction(
            date(2026, 9, 1), "Purchase", "Appanna", "F1", "X", D(50), None, None, "test",
        )])
        write_positions(positions, [Position(PositionId("Appanna", "F1", "X"), D(50))])
    before = (ledger.read_bytes(), positions.read_bytes()) if existing else None

    # The printed arithmetic is valid (100 + 20 = 120), but full history is absent.
    with pytest.raises(ValueError, match="Non-zero CAS opening"):
        observe(scheme(opening="100", closing="120"))

    if existing:
        assert (ledger.read_bytes(), positions.read_bytes()) == before
    else:
        assert not ledger.exists() and not positions.exists()


def test_reconstructed_closing_mismatch_leaves_both_files_unchanged(import_cas, monkeypatch):
    observe, ledger, positions = import_cas
    observe(scheme())
    before = ledger.read_bytes(), positions.read_bytes()
    adapt = runner.adapt_cas

    def incorrect_adapter(*args, **kwargs):
        rows = adapt(*args, **kwargs)
        return [replace(rows[0], units=D(19)), *rows[1:]]

    monkeypatch.setattr(runner, "adapt_cas", incorrect_adapter)
    # A newly observed fund, no previously observed events to protect it.
    with pytest.raises(ValueError, match="CAS closing balance mismatch.*F1.*Y"):
        observe(scheme("Y"), scheme())
    assert (ledger.read_bytes(), positions.read_bytes()) == before


def test_rebuilt_slice_mismatch_is_blocked_before_publication(import_cas, monkeypatch):
    observe, ledger, positions = import_cas
    observe(scheme())
    before = ledger.read_bytes(), positions.read_bytes()
    preserve = runner.preserve_investor_slices

    def incorrect_preservation(*args, **kwargs):
        rows, unassigned = preserve(*args, **kwargs)
        return [replace(rows[0], units=D(19)), *rows[1:]], unassigned

    monkeypatch.setattr(runner, "preserve_investor_slices", incorrect_preservation)
    with pytest.raises(ValueError, match="CAS closing balance mismatch.*F1.*X"):
        observe(scheme())
    assert (ledger.read_bytes(), positions.read_bytes()) == before


def test_full_history_accepts_live_and_zero_balances_exactly(import_cas):
    observe, ledger, positions = import_cas
    observe(scheme(closing="10.1234", movements=("20.1234", "-10")),
            scheme("Y", closing="0", movements=("5", "-5")),
            scheme("Z", closing="0", movements=()))

    assert {(p.id.isin, p.units) for p in read_positions(positions)} == {
        ("X", D("10.1234")), ("Y", D(0)),
    }
    assert len(read_transactions(ledger)) == 4


def test_full_history_preserves_shared_slices_and_other_investor(import_cas):
    observe, ledger, positions = import_cas
    # Two genuinely identical Transactions must both be carried through.
    statement = scheme(closing="20", movements=("10", "10"))
    observe(statement)
    other = Transaction(
        date(2026, 9, 1), "Purchase", "Appanna", "F1", "X", D(50), None, None, "test",
    )
    write_transactions(ledger, read_transactions(ledger) + [other])
    other_position = Position(PositionId("Appanna", "F1", "X"), D(50))
    accepted = [
        Position(PositionId("Amma", "F1", "X"), D(7), purpose="A"),
        Position(PositionId("Amma", "F1", "X", "slice-2"), D(13), purpose="B"),
        other_position,
    ]
    write_positions(positions, accepted)

    observe(statement)

    assert set(read_positions(positions)) == set(accepted)
    assert read_transactions(ledger).count(other) == 1
    assert len([t for t in read_transactions(ledger) if t.investor == "Amma"]) == 2


def test_parser_arithmetic_mismatch_is_still_rejected(import_cas):
    observe, ledger, positions = import_cas
    with pytest.raises(ValueError, match="Unit-balance reconciliation failed"):
        observe(scheme(closing="21"))
    assert not ledger.exists() and not positions.exists()


def test_duplicate_scheme_blocks_cannot_double_count_a_holding(import_cas):
    observe, ledger, positions = import_cas
    with pytest.raises(ValueError, match="Duplicate CAS scheme block"):
        observe(scheme(), scheme())
    assert not ledger.exists() and not positions.exists()


def test_import_reports_factual_success_separately_from_attribution(import_cas, capsys):
    observe, ledger, positions = import_cas
    observe(scheme())
    output = capsys.readouterr().out
    for marker in ("Accomplished:", "Attention:", "Inspect:", "Next:", "CAS import PASS",
                   "Human attribution required", "transactions.csv", "positions.csv",
                   "After both pass"):
        assert marker in output
