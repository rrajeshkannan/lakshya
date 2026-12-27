"""System acceptance of actual factual persistence and lot restrictions.

Normalized external CAS observations only. No real data, network or PDF
parser is needed. Failure injection touches temporary synthetic files.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path
import shutil

import pytest

from lps.attribution_review import FIELDS, read_allocations, write_review
from lps.cas_import.slice_preservation import SharedAttributionRequired
from lps.position_persistence import read_positions
from lps.positions import physical_position_totals, physical_transaction_totals
from lps.transaction_persistence import read_transactions, write_transactions
from test_annual_lifecycle import AS_OF, T, book, cli, formation, observe, payload, rows, seed, tx, write_rows


def factual_paths(root):
    directory = root / "data" / "lps"
    return directory / "transactions.csv", directory / "positions.csv"


def file_bytes(paths):
    return tuple(path.read_bytes() for path in paths)


def investor_history(root, investor):
    return [t for t in read_transactions(factual_paths(root)[0]) if t.investor == investor]


def allocations(root, holding, units_by_purpose, review, destination):
    records = read_allocations(review)[holding]
    token = records[0]["observation_sha256"]
    result = [
        dict(zip(FIELDS, (*holding, f"slice-{index}", units, purpose, token)))
        for index, (purpose, units) in enumerate(sorted(units_by_purpose.items()), 1)
    ]
    write_review(destination, result)
    return read_allocations(destination)


@pytest.mark.parametrize("elss, acquired", [
    (False, T - timedelta(days=365)),
    (True, date(2024, 9, 6)),
], ids=["equity-365-day-policy", "elss-before-third-anniversary"])
def test_locked_units_survive_annual_transition(tmp_path, elss, acquired):
    root = tmp_path / "locked"
    seed(root)
    data = root / "data"
    # An old 100-unit lot, FIFO sale of 60, then a restricted 60-unit lot.
    # Only 40 units of the unwanted fund may be redeemed at T.
    incoming = investor_history(root, "Appanna") + [
        tx(date(2023, 1, 1), "Redemption", "Appanna", "Y1", "Y", -60, -4800, 80, "old FIFO sale"),
        tx(acquired, "Purchase", "Appanna", "Y1", "Y", 60, 6000, 100, "restricted acquisition"),
    ]
    observe(root, "Appanna", incoming)
    (data / "lps" / "funds_in_scope.csv").write_text(
        f"isin,asset_class,is_elss,formation_eligible\nX,equity,no,yes\nY,equity,{'yes' if elss else 'no'},yes\n")
    cli(root, "lps.runner", "--as-of", AS_OF)
    book(root)
    before = file_bytes(factual_paths(root))
    formation(root)
    assert all(r["primary_winner"] in ("X|X=1.0", "X|X=1.0000")
               for r in rows(data / "lfs" / "purpose_summaries.csv"))
    cli(root, "lfs.review_runner", "init", "--as-of", AS_OF)
    cli(root, "lfs.review_runner", "commit", "--as-of", AS_OF)
    cli(root, "lts.runner", "--as-of", AS_OF)
    slices = rows(data / "lts" / "materialized_transition_slices.csv")
    y = [r for r in slices if r["current_isin"] == "Y"]
    assert sum((D(r["units"]) for r in y), D(0)) == D(100)
    assert sum((D(r["units"]) for r in y if r["locked"] == "true"), D(0)) == D(60)
    assert all(r["disposition"] == "RETAIN" for r in y if r["locked"] == "true")
    assert sum((D(r["units"]) for r in y if r["disposition"] == "REDEEM"), D(0)) == D(40)
    assert all(r["disposition"] == "RETAIN" for r in slices if r["current_isin"] == "X")
    orders = payload(data / "lps" / "transition_manifest.json")["orders"]
    assert orders and all(o["source_isin"] == "Y" and o["source_folio"] == "Y1" for o in orders)
    assert sum((D(o["units_to_redeem"]) for o in orders), D(0)) == D(40)
    assert payload(data / "lts" / "manifest.json")["lot_locks_applied"]
    assert (data / "lts" / "tax_preflight_report.txt").is_file()
    assert file_bytes(factual_paths(root)) == before


def test_shared_holding_requires_current_unit_evidence(tmp_path):
    root = tmp_path / "shared"
    seed(root)
    holding = ("Amma", "X1", "X")
    names = {"Education", "Retirement"}
    review = root / "split.csv"
    cli(root, "lps.runner", "--as-of", AS_OF, "--review-holding", "|".join(holding),
        "--review-output", review)
    split = root / "split_accepted.csv"
    allocations(root, holding, {"Education": D(70), "Retirement": D(30)}, review, split)
    cli(root, "lps.runner", "--as-of", AS_OF, "--attribution", split)
    old_history = investor_history(root, "Amma")
    # Routine observation of unchanged history preserves accepted slices.
    observe(root, "Amma", old_history)
    cli(root, "lps.runner", "--as-of", AS_OF)
    ps, _ = book(root)
    assert {p.purpose: p.units for p in ps if p.id.investor == "Amma" and p.units} == {
        "Education": D(70), "Retirement": D(30)}
    other = [p for p in ps if p.id.investor == "Appanna"]
    before = file_bytes(factual_paths(root))
    day = T + timedelta(days=1)
    incoming = old_history + [tx(day, "Purchase", *holding, 10, 1000, 100, "shared purchase")]
    with pytest.raises(SharedAttributionRequired) as problem:
        observe(root, "Amma", incoming)
    assert file_bytes(factual_paths(root)) == before
    review_rows, total = problem.value.reviews[holding]
    assert total == D(110)
    new_review = root / "shared_review.csv"
    write_review(new_review, review_rows)
    invalid = allocations(root, holding, {"Education": D(70), "Retirement": D(39)},
                          new_review, root / "invalid.csv")
    with pytest.raises(ValueError, match="conserve observed holding units"):
        observe(root, "Amma", incoming, allocations=invalid, purposes=names)
    assert file_bytes(factual_paths(root)) == before
    accepted = allocations(root, holding, {"Education": D(70), "Retirement": D(40)},
                           new_review, root / "accepted.csv")
    changed = incoming + [tx(day, "Purchase", *holding, 5, 500, 100, "additional new evidence")]
    with pytest.raises(ValueError, match="review is stale"):
        observe(root, "Amma", changed, allocations=accepted, purposes=names)
    assert file_bytes(factual_paths(root)) == before
    observe(root, "Amma", incoming, allocations=accepted, purposes=names)
    cli(root, "lps.runner", "--as-of", day)
    ps, ts = book(root)
    assert {p.purpose: p.units for p in ps if p.id.investor == "Amma" and p.units} == {
        "Education": D(70), "Retirement": D(40)}
    assert [p for p in ps if p.id.investor == "Appanna"] == other
    assert [t for t in ts if t.investor == "Amma"] == incoming


def interrupt_cas_pair(root, monkeypatch):
    ledger, positions = factual_paths(root)
    history = investor_history(root, "Amma") + [
        tx(T, "Purchase", "Amma", "X1", "X", 10, 1000, 100, "observed new units")]
    original_replace = Path.replace

    def fail_second(self, target):
        if Path(target) == positions and self.parent.name.startswith(".cas-"):
            raise OSError("SYSTEM_ACCEPTANCE_SECOND_REPLACE_FAILURE")
        return original_replace(self, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", fail_second)
        with pytest.raises(OSError, match="SYSTEM_ACCEPTANCE_SECOND_REPLACE_FAILURE"):
            observe(root, "Amma", history)
    return history


def test_interrupted_cas_pair_requires_private_backup_recovery(tmp_path, monkeypatch):
    root = tmp_path / "interrupted"
    seed(root)
    paths = factual_paths(root)
    backup = root / "private_backup"
    backup.mkdir()
    for path in paths:
        shutil.copyfile(path, backup / path.name)
    before = file_bytes(paths)
    incoming = interrupt_cas_pair(root, monkeypatch)
    assert paths[0].read_bytes() != before[0]
    assert paths[1].read_bytes() == before[1]
    assert physical_transaction_totals(read_transactions(paths[0])) != physical_position_totals(read_positions(paths[1]))
    cli(root, "lps.runner", "--as-of", AS_OF, error="Position units disagree")
    cli(root, "lfs.runner", "--as-of", AS_OF, "--workers", 1,
        "--bootstrap-resamples", 20, error="Position units disagree")
    assert not (root / "data" / "lfs" / "purpose_summaries.csv").exists()
    with pytest.raises(ValueError, match="prior Transaction ledger"):
        observe(root, "Amma", incoming)
    # Existing operational contract: recover BOTH files from the known
    # coherent private backup and replay the actual full-history observation.
    for path in paths:
        shutil.copyfile(backup / path.name, path)
    assert file_bytes(paths) == before
    observe(root, "Amma", incoming)
    cli(root, "lps.runner", "--as-of", AS_OF)
    ps, _ = book(root)
    assert sum((p.market_value for p in ps if p.units), D(0)) == D(21000)


def test_lts_rejects_interrupted_cas_after_committed_review(tmp_path, monkeypatch):
    root = tmp_path / "stale_transition"
    seed(root)
    formation(root)
    cli(root, "lfs.review_runner", "init", "--as-of", AS_OF)
    cli(root, "lfs.review_runner", "commit", "--as-of", AS_OF)
    interrupt_cas_pair(root, monkeypatch)
    # Regression: stable but inconsistent source files must not authorize
    # transition planning, even with a valid committed capital review.
    cli(root, "lts.runner", "--as-of", AS_OF, error="Position units disagree")
    assert not (root / "data" / "lts" / "manifest.json").exists()
    assert not (root / "data" / "lps" / "transition_manifest.json").exists()


def test_lts_rejects_later_unit_events_even_when_net_units_match(tmp_path):
    root = tmp_path / "later_events"
    seed(root)
    formation(root)
    cli(root, "lfs.review_runner", "init", "--as-of", AS_OF)
    cli(root, "lfs.review_runner", "commit", "--as-of", AS_OF)
    ledger, positions = factual_paths(root)
    history = read_transactions(ledger) + [
        tx(T + timedelta(days=1), "Purchase", "Amma", "X1", "X", 10, 1000, 100, "later purchase"),
        tx(T + timedelta(days=2), "Redemption", "Amma", "X1", "X", -10, -1000, 100, "later sale"),
    ]
    write_transactions(ledger, history)
    # Matching net balances cannot authorize historical lot reconstruction
    # from an established book containing later physical movements.
    book(root)
    before = file_bytes((ledger, positions))
    cli(root, "lts.runner", "--as-of", AS_OF, error="Transaction evidence extends beyond the transition boundary")
    assert not (root / "data" / "lts" / "manifest.json").exists()
    assert not (root / "data" / "lps" / "transition_manifest.json").exists()
    assert file_bytes((ledger, positions)) == before
