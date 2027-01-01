import json
from datetime import date

import pytest

from lps.reconciliation import reconcile, require_no_open_orders

HEADER = "transaction_date,event_type,investor,folio,isin,units,amount,price,source_description\n"
POSITION_HEADER = "investor,folio,isin,slice,units,nav,market_value,purpose\n"
OPENING = "2026-01-01,Purchase,Amma,F1,SRC,100,50000,500,opening\n"
REDEMPTION = "2026-09-07,Redemption,Amma,F1,SRC,-25,-12500,500,sale\n"
PURCHASE = "2026-09-08,Purchase,Appanna,ACTUAL,TGT,62.4,12480,200,allotment\n"
SOURCE = "Amma,F1,SRC,slice-1,75,500,37500,A\n"
TARGET = "Appanna,ACTUAL,TGT,slice-1,62.4,200,12480,\n"


def order(**overrides):
    return {
        "order_id": "ORD-001", "source_investor": "Amma", "source_folio": "F1",
        "source_isin": "SRC", "units_to_redeem": "25", "target_investor": "Appanna",
        "target_folio": "NEW_FOLIO_Appanna_B_TGT", "target_isin": "TGT",
        "target_slice": "slice-1", "purpose": "B", "status": "PENDING", "settled_at": None,
        **overrides,
    }


def book(tmp_path, *, orders=None, transactions=OPENING+REDEMPTION, positions=SOURCE):
    manifest, ledger, positions_path = (tmp_path/n for n in
        ("transition_manifest.json", "transactions.csv", "positions.csv"))
    manifest.write_text(json.dumps({"as_of": "2026-09-06", "manifest_id": "MAN-test",
                                   "contract_version": 10, "orders": [order()] if orders is None else orders}))
    ledger.write_text(HEADER + transactions)
    positions_path.write_text(POSITION_HEADER + positions)
    return dict(manifest_path=manifest, transactions_path=ledger, positions_path=positions_path)


def saved(paths):
    return json.loads(paths["manifest_path"].read_text())["orders"]


def mapping(tmp_path, rows="ORD-001,ACTUAL,62.4,12480,2026-09-08,PURCHASE\nORD-001,,,,,CLOSE\n"):
    p = tmp_path/"settlement_mapping.csv"
    p.write_text("order_id,actual_folio,actual_units,actual_amount,settled_date,leg\n"+rows)
    return p


def test_missing_manifest(tmp_path):
    assert not reconcile(manifest_path=tmp_path/"missing").manifest_present


@pytest.mark.parametrize("status", ["PENDING", "PARTIAL", "FULFILLED"])
def test_formation_guard_blocks_open_orders_without_writing(tmp_path, status):
    paths = book(tmp_path, orders=[order(status=status)])
    before = {p: p.read_bytes() for p in paths.values()}
    with pytest.raises(ValueError, match=rf"Formation blocked: open transition orders \(1\): ORD-001 \({status}\)"):
        require_no_open_orders(paths["manifest_path"])
    assert {p: p.read_bytes() for p in paths.values()} == before


def test_formation_guard_allows_missing_empty_and_verified_settled_orders(tmp_path):
    manifest = tmp_path / "transition_manifest.json"
    require_no_open_orders(manifest)
    paths = book(tmp_path, orders=[])
    require_no_open_orders(manifest)
    paths = book(tmp_path, transactions=OPENING+REDEMPTION+PURCHASE, positions=SOURCE+TARGET)
    result = reconcile(**paths, settlement_mapping_path=mapping(tmp_path))
    assert result.settled == 1
    before = manifest.read_bytes()
    require_no_open_orders(manifest)
    assert manifest.read_bytes() == before


@pytest.mark.parametrize("malformed", [
    "{",
    json.dumps({"orders": []}),
    json.dumps({"as_of": "2026-09-06", "manifest_id": "test", "contract_version": 10,
                "orders": [order(status="UNKNOWN")]}),
    json.dumps({"as_of": "2026-09-06", "manifest_id": "test", "contract_version": 10,
                "orders": [order(), order()]}),
    json.dumps({"as_of": "2026-09-06", "manifest_id": "test", "contract_version": 10,
                "orders": [order(units_to_redeem="not-a-number")]}),
])
def test_formation_guard_refuses_invalid_manifest(tmp_path, malformed):
    path = tmp_path / "transition_manifest.json"
    path.write_text(malformed)
    with pytest.raises(ValueError, match="Invalid active transition manifest"):
        require_no_open_orders(path)
    assert path.read_text() == malformed


def test_redemption_observed_without_second_debit_or_fabricated_purchase(tmp_path):
    paths = book(tmp_path)
    before = [paths[k].read_bytes() for k in ("positions_path", "transactions_path")]
    result = reconcile(**paths)
    assert result.fulfilled == result.fulfilled_this_run == 1
    assert result.settled == 0 and not result.positions_changed
    assert saved(paths)[0]["redemption_evidence"][0]["transaction"]["units"] == "-25"
    assert "purchase_evidence" not in saved(paths)[0]
    assert before == [paths[k].read_bytes() for k in ("positions_path", "transactions_path")]
    manifest = paths["manifest_path"].read_bytes()
    assert reconcile(**paths).fulfilled_this_run == 0
    assert paths["manifest_path"].read_bytes() == manifest


def test_actual_purchase_units_and_real_folio_from_cas_not_source_units(tmp_path):
    paths = book(tmp_path)
    reconcile(**paths)
    paths["transactions_path"].write_text(HEADER+OPENING+REDEMPTION+PURCHASE)
    paths["positions_path"].write_text(POSITION_HEADER+SOURCE+TARGET)
    before = paths["positions_path"].read_bytes()
    # Merely observing a purchase does not assign it to a redemption order.
    assert reconcile(**paths).fulfilled == 1
    result = reconcile(**paths, settlement_mapping_path=mapping(tmp_path))
    row = saved(paths)[0]
    assert result.settled == result.settled_this_run == 1 and not result.positions_changed
    assert row["execution_progress"]["purchased_units"] == "62.4"
    assert row["execution_progress"]["recorded_purchase_amount"] == "12480"
    assert row["execution_progress"]["recorded_amount_difference"] == "20"
    assert row["purchase_evidence"][0]["folio"] == "ACTUAL" and row["target_folio"].startswith("NEW_FOLIO_")
    assert row["purchase_evidence"][0]["units"] == "62.4"
    assert paths["positions_path"].read_bytes() == before
    manifest = paths["manifest_path"].read_bytes()
    assert reconcile(**paths, settlement_mapping_path=mapping(tmp_path)).settled_this_run == 0
    assert paths["manifest_path"].read_bytes() == manifest


def test_mapping_alone_does_not_establish_purchase(tmp_path):
    paths = book(tmp_path)
    result = reconcile(**paths, settlement_mapping_path=mapping(tmp_path))
    assert result.fulfilled == 1 and result.settled == 0
    assert any("purchase evidence missing" in i for i in result.unresolved)


def test_wrong_investor_fund_amount_or_sip_is_not_purchase_evidence(tmp_path):
    for i, purchase in enumerate([
        PURCHASE.replace("Appanna", "Amma"), PURCHASE.replace("TGT", "OTHER"),
        PURCHASE.replace("12480", "12479"), PURCHASE.replace("Purchase", "Systematic Investment"),
    ]):
        sub = tmp_path/str(i)
        sub.mkdir()
        investor, isin = purchase.split(",")[2], purchase.split(",")[4]
        target = TARGET.replace("Appanna", investor).replace("TGT", isin)
        paths = book(sub, transactions=OPENING+REDEMPTION+purchase, positions=SOURCE+target)
        result = reconcile(**paths, settlement_mapping_path=mapping(sub))
        assert result.settled == 0


def test_one_purchase_cannot_settle_two_orders(tmp_path):
    orders = [order(units_to_redeem="10"), order(order_id="ORD-002", units_to_redeem="15")]
    paths = book(tmp_path, orders=orders, transactions=OPENING+REDEMPTION+PURCHASE, positions=SOURCE+TARGET)
    before = paths["manifest_path"].read_bytes()
    with pytest.raises(ValueError, match="already linked"):
        reconcile(**paths, settlement_mapping_path=mapping(tmp_path, "ORD-001,ACTUAL,62.4,12480,2026-09-08,PURCHASE\nORD-002,ACTUAL,62.4,12480,2026-09-08,PURCHASE\n"))
    assert paths["manifest_path"].read_bytes() == before


def test_previously_linked_evidence_cannot_disappear(tmp_path):
    paths = book(tmp_path)
    reconcile(**paths)
    paths["transactions_path"].write_text(HEADER+OPENING+REDEMPTION.replace("sale", "changed"))
    before = paths["manifest_path"].read_bytes()
    with pytest.raises(ValueError, match="Previously linked redemption evidence"):
        reconcile(**paths)
    assert paths["manifest_path"].read_bytes() == before


def test_inconsistent_physical_ledger_rejected(tmp_path):
    paths = book(tmp_path, positions=SOURCE.replace(",75,", ",100,"))
    before = paths["manifest_path"].read_bytes()
    with pytest.raises(ValueError, match="disagree with the CAS"):
        reconcile(**paths)
    assert paths["manifest_path"].read_bytes() == before


def test_legacy_settlement_requires_review(tmp_path):
    paths = book(tmp_path, orders=[order(status="FULFILLED", settled_at="2026-09-07")])
    with pytest.raises(ValueError, match="Legacy settlement"):
        reconcile(**paths)


def test_observation_cutoff_enforced(tmp_path):
    paths = book(tmp_path)
    with pytest.raises(ValueError, match="extends beyond"):
        reconcile(**paths, observation_as_of=date(2026,9,6))


def test_settled_mapping_immutable(tmp_path):
    paths = book(tmp_path, transactions=OPENING+REDEMPTION+PURCHASE, positions=SOURCE+TARGET)
    reconcile(**paths, settlement_mapping_path=mapping(tmp_path))
    before = paths["manifest_path"].read_bytes()
    with pytest.raises(ValueError, match="Cannot change"):
        reconcile(**paths, settlement_mapping_path=mapping(tmp_path, "ORD-001,ACTUAL,62.5,12480,2026-09-08,PURCHASE\n"))
    assert paths["manifest_path"].read_bytes() == before


def test_cas_import_then_reconcile_preserves_observed_units(tmp_path):
    from lps.cas_import.runner import persist_investor_observation
    from lps.transaction_persistence import read_transactions
    from lps.position_persistence import read_positions
    paths = book(tmp_path, transactions=OPENING,
                 positions="Amma,F1,SRC,slice-1,100,500,50000,A\n")
    incoming = tmp_path/"incoming.csv"
    incoming.write_text(HEADER+OPENING+REDEMPTION+PURCHASE)
    transactions = read_transactions(incoming)
    for investor in ("Amma", "Appanna"):
        persist_investor_observation(investor, [t for t in transactions if t.investor == investor],
                                     transactions_path=paths["transactions_path"], positions_path=paths["positions_path"])
    before = paths["positions_path"].read_bytes()
    result = reconcile(**paths, settlement_mapping_path=mapping(tmp_path))
    assert result.settled == 1
    assert paths["positions_path"].read_bytes() == before
    rows = read_positions(paths["positions_path"])
    assert {(p.id.folio, str(p.units), p.purpose) for p in rows} == {
        ("F1", "75", "A"), ("ACTUAL", "62.4", None)}



def test_staggered_both_legs_interleave_and_close_explicitly(tmp_path):
    first_sale = "2026-09-07,Redemption,Amma,F1,SRC,-10,-5000,500,first sale\n"
    first_buy = "2026-09-08,Purchase,Appanna,ACTUAL,TGT,20,4000,200,first buy\n"
    paths = book(tmp_path, transactions=OPENING+first_sale+first_buy,
                 positions="Amma,F1,SRC,slice-1,90,500,45000,A\nAppanna,ACTUAL,TGT,slice-1,20,200,4000,\n")
    first_mapping = "ORD-001,ACTUAL,20,4000,2026-09-08,PURCHASE\n"
    result = reconcile(**paths, settlement_mapping_path=mapping(tmp_path, first_mapping))
    assert result.partial == 1
    assert result.progress[0]["remaining_units"] == "15"
    assert result.progress[0]["recorded_amount_difference"] == "1000"
    second_sale = "2026-09-09,Redemption,Amma,F1,SRC,-15,-7650,510,second sale\n"
    second_buy = "2026-09-10,Purchase,Appanna,ACTUAL,TGT,42,8400,200,second buy\n"
    paths["transactions_path"].write_text(HEADER+OPENING+first_sale+first_buy+second_sale+second_buy)
    paths["positions_path"].write_text(POSITION_HEADER+SOURCE+"Appanna,ACTUAL,TGT,slice-1,62,200,12400,\n")
    rows = first_mapping+"ORD-001,ACTUAL,42,8400,2026-09-10,PURCHASE\n"
    result = reconcile(**paths, settlement_mapping_path=mapping(tmp_path, rows))
    assert result.fulfilled == 1 and result.settled == 0
    assert result.progress[0]["recorded_amount_difference"] == "250"
    assert result.progress[0]["purchased_units"] == "62"
    result = reconcile(**paths, settlement_mapping_path=mapping(tmp_path, rows+"ORD-001,,,,,CLOSE\n"))
    assert result.settled == 1
    assert len(saved(paths)[0]["redemption_evidence"]) == 2
    assert len(saved(paths)[0]["purchase_evidence"]) == 2
    assert any("difference" in issue for issue in result.unresolved)
    before = paths["manifest_path"].read_bytes()
    assert reconcile(**paths, settlement_mapping_path=mapping(tmp_path, rows+"ORD-001,,,,,CLOSE\n")).settled_this_run == 0
    assert paths["manifest_path"].read_bytes() == before


def test_duplicate_mapping_row_rejected_even_with_decimal_spelling_difference(tmp_path):
    paths = book(tmp_path, transactions=OPENING+REDEMPTION+PURCHASE, positions=SOURCE+TARGET)
    rows = "ORD-001,ACTUAL,62.4,12480,2026-09-08,PURCHASE\nORD-001,ACTUAL,62.40,12480.00,2026-09-08,PURCHASE\n"
    with pytest.raises(ValueError, match="Duplicate settlement mapping"):
        reconcile(**paths, settlement_mapping_path=mapping(tmp_path, rows))



def test_legacy_purchase_header_does_not_implicitly_close(tmp_path):
    paths = book(tmp_path, transactions=OPENING+REDEMPTION+PURCHASE, positions=SOURCE+TARGET)
    p = tmp_path/"settlement_mapping.csv"
    p.write_text("order_id,actual_folio,actual_units,actual_amount,settled_date\nORD-001,ACTUAL,62.4,12480,2026-09-08\n")
    result = reconcile(**paths, settlement_mapping_path=p)
    assert result.fulfilled == 1 and result.settled == 0
    assert result.progress[0]["purchased_units"] == "62.4"


def test_close_with_missing_purchase_tranche_defers(tmp_path):
    paths = book(tmp_path, transactions=OPENING+REDEMPTION+PURCHASE, positions=SOURCE+TARGET)
    rows = "ORD-001,ACTUAL,62.4,12480,2026-09-08,PURCHASE\nORD-001,ACTUAL,1,200,2026-09-10,PURCHASE\nORD-001,,,,,CLOSE\n"
    result = reconcile(**paths, settlement_mapping_path=mapping(tmp_path, rows))
    assert result.fulfilled == 1 and result.settled == 0
    assert any("CLOSE deferred" in issue for issue in result.unresolved)
