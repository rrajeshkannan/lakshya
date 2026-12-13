"""Synthetic regression for unique and ambiguous redemption matching."""
import pytest

from lps.reconciliation import reconcile
from test_lps_reconciliation import book, order, saved, mapping, OPENING, SOURCE, HEADER, POSITION_HEADER


def make(tmp_path, quantities, redemptions):
    orders = [order(order_id=f"ORD-{i:03d}", units_to_redeem=str(q))
              for i, q in enumerate(quantities, 1)]
    txs = "".join(f"2026-09-{day},Redemption,Amma,F1,SRC,-{q},,,{label}\n"
                  for day, q, label in redemptions)
    units = 100-sum(q for _, q, _ in redemptions)
    return book(tmp_path, orders=orders, transactions=OPENING+txs,
                positions=f"Amma,F1,SRC,slice-1,{units},500,{units*500},A\n")


@pytest.mark.parametrize("quantities,redemptions,count", [
    ([10,20,30], [("07",10,"one")], 0),
    ([10,20,30], [("07",60,"all")], 3),
    ([10,20,40], [("07",30,"possible subset")], 0),
    ([10,10], [("07",10,"equal orders")], 0),
    ([10,20,30], [("07",30,"exact or subset")], 0),
    ([10,20], [("07",10,"first"),("08",10,"second")], 0),
    ([10,20], [("07",10,"duplicate"),("07",10,"duplicate")], 0),
])
def test_matching_only_when_unique(tmp_path, quantities, redemptions, count):
    paths = make(tmp_path, quantities, redemptions)
    before = paths["positions_path"].read_bytes()
    result = reconcile(**paths)
    assert result.fulfilled == count
    assert paths["positions_path"].read_bytes() == before
    assert reconcile(**paths).fulfilled_this_run == 0
    if not count:
        assert result.unresolved


def test_explicit_mapping_resolves_shared_source_and_staggered_execution(tmp_path):
    paths = make(tmp_path, [10,20,40], [("07",10,"first"),("08",20,"second")])
    assert reconcile(**paths).fulfilled == 0
    rows = "ORD-001,F1,10,,2026-09-07,REDEEM\nORD-002,F1,20,,2026-09-08,REDEEM\n"
    assert reconcile(**paths, settlement_mapping_path=mapping(tmp_path, rows)).fulfilled == 2
    old = saved(paths)
    ledger = paths["transactions_path"]
    ledger.write_text(ledger.read_text()+"2026-09-09,Redemption,Amma,F1,SRC,-40,,,third\n")
    paths["positions_path"].write_text(POSITION_HEADER+"Amma,F1,SRC,slice-1,30,500,15000,A\n")
    assert reconcile(**paths, settlement_mapping_path=mapping(tmp_path, rows)).fulfilled_this_run == 1
    result = saved(paths)
    assert result[:2] == old[:2]
    assert result[2]["redemption_evidence"][0]["transaction"]["date"] == "2026-09-09"
    assert reconcile(**paths).fulfilled_this_run == 0
