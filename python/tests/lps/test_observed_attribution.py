from datetime import date
from decimal import Decimal

import pytest

from lps.attribution_review import read_allocations, review_rows, write_review
from lps.observed_attribution import reconcile_attribution
from lps.position_persistence import read_positions
from lps.reconciliation import reconcile
from lps.transaction_persistence import read_transactions
from test_lps_reconciliation import book, mapping, OPENING, REDEMPTION, PURCHASE, SOURCE, TARGET

AS_OF = date(2026, 9, 10)


def fixture(tmp_path):
    data = tmp_path/"data"
    lps, lfs = data/"lps", data/"lfs"
    lps.mkdir(parents=True)
    lfs.mkdir()
    (lfs/"purpose.csv").write_text("name,due,desired,monthly_plan\nA,,,\nB,,,\n")
    paths = book(lps, transactions=OPENING+REDEMPTION+PURCHASE, positions=SOURCE+TARGET)
    reconcile(**paths, settlement_mapping_path=mapping(lps))
    return data, paths


def test_order_linked_purchase_promotes_only_actual_units_and_preserves_transactions(tmp_path):
    data, paths = fixture(tmp_path)
    before = paths["transactions_path"].read_bytes()
    result = reconcile_attribution(data_root=data, as_of=AS_OF)
    assert result["promoted"] == [["Appanna", "ACTUAL", "TGT"]]
    rows = read_positions(paths["positions_path"])
    assert {(p.id.folio, p.units, p.purpose) for p in rows} == {
        ("F1", Decimal("75"), "A"), ("ACTUAL", Decimal("62.4"), "B")}
    assert paths["transactions_path"].read_bytes() == before
    assert reconcile_attribution(data_root=data, as_of=AS_OF)["promoted"] == []
    assert list((data/"lps"/"attribution_acceptances"/"observed").glob("*/acceptance.json"))


def test_human_can_reallocate_residual_without_recreating_wealth(tmp_path):
    data, paths = fixture(tmp_path)
    review = tmp_path/"review.csv"
    reconcile_attribution(data_root=data, as_of=AS_OF, review_path=review)
    groups = read_allocations(review)
    assert set(groups) == {("Amma","F1","SRC")}
    row = groups[("Amma","F1","SRC")][0]
    row["purpose"] = "B"
    accepted = tmp_path/"accepted.csv"
    write_review(accepted, [row])
    before = paths["transactions_path"].read_bytes()
    result = reconcile_attribution(data_root=data, as_of=AS_OF, allocation_path=accepted)
    assert result["promoted"] == [["Amma","F1","SRC"]]
    assert {p.purpose for p in read_positions(paths["positions_path"])} == {"B"}
    assert paths["transactions_path"].read_bytes() == before
    assert not reconcile_attribution(data_root=data, as_of=AS_OF)["exceptions"]
    # Human closure now possible: no active allocation to A.
    (data/"lfs"/"purpose.csv").write_text("name,due,desired,monthly_plan\nB,,,\n")
    assert not reconcile_attribution(data_root=data, as_of=AS_OF)["exceptions"]


def test_manual_review_requires_exact_total_and_declared_purpose(tmp_path):
    data, paths = fixture(tmp_path)
    review = tmp_path/"review.csv"
    reconcile_attribution(data_root=data, as_of=AS_OF, review_path=review)
    row = next(iter(read_allocations(review).values()))[0]
    before = paths["positions_path"].read_bytes()
    for i, change in enumerate([{"units":"74"}, {"purpose":"UNKNOWN"}, {"observation_sha256":"stale"}]):
        candidate = tmp_path/f"bad{i}.csv"
        write_review(candidate, [{**row, **change}])
        with pytest.raises(ValueError):
            reconcile_attribution(data_root=data, as_of=AS_OF, allocation_path=candidate)
        assert paths["positions_path"].read_bytes() == before


def test_unlinked_purchase_on_same_folio_requires_review(tmp_path):
    data, paths = fixture(tmp_path)
    paths["transactions_path"].write_text(paths["transactions_path"].read_text()+
        "2026-09-09,Systematic Investment,Appanna,ACTUAL,TGT,1,200,200,sip\n")
    paths["positions_path"].write_text(paths["positions_path"].read_text().replace("62.4,200,12480","63.4,200,12680"))
    result = reconcile_attribution(data_root=data, as_of=AS_OF)
    assert not result["promoted"]
    assert any(e["holding"] == ["Appanna","ACTUAL","TGT"] for e in result["exceptions"])
