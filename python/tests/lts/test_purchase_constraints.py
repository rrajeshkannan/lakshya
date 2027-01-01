from datetime import date
from decimal import Decimal as D
import json

import pytest

from lps.positions import Position, PositionId
from lts.additional_investment import AdditionalInvestment
from lts.allocation_cascade import TransitionSlice
from lts.models import TransitionDisposition
from lts.purchase_constraints import FIELDS, assess_amount, load_purchase_rules, purchase_preflight
from lts.runner import persist_lts_artifacts, run_lts_transition
from test_lts_runner import POSITIONS, prepare_reviewed_book

T = date(2026,9,6)


def rules(tmp_path, rows):
    p = tmp_path/"purchase_constraints.csv"
    p.write_text(",".join(FIELDS)+"\n"+rows)
    return p


def check(rules, amount, kind="LUMPSUM", isin="X"):
    return assess_amount(rules, isin=isin, kind=kind, amount=D(amount))


@pytest.mark.parametrize("kind,minimum", [("LUMPSUM", "500"), ("SIP", "100"), ("ADDITIONAL", "250")])
def test_minimum_for_each_kind(tmp_path, kind, minimum):
    loaded = load_purchase_rules(rules(tmp_path, "X,500,100,250\n"))
    threshold = D(minimum)
    result = check(loaded, str(threshold - D("0.01")), kind)
    assert result["status"] == "BELOW_MINIMUM"
    assert D(result["shortfall"]) == D("0.01")
    assert D(result["minimum"]) == threshold
    assert check(loaded, minimum, kind)["status"] == "COMPLIANT"
    # No invented increment restrictions; only the minimum is assessed.
    assert check(loaded, str(threshold + D("0.01")), kind)["status"] == "COMPLIANT"
    assert check(loaded, "0", kind)["status"] == "NO_PURCHASE"


def test_missing_rules_are_not_approval(tmp_path):
    assert not load_purchase_rules(tmp_path / "missing.csv")
    assert check(load_purchase_rules(rules(tmp_path, "")), "500")["status"] == "UNKNOWN_RULE"
    loaded = load_purchase_rules(rules(tmp_path, "Y,500,100,250\n"))
    assert check(loaded, "500")["status"] == "UNKNOWN_RULE"


@pytest.mark.parametrize("row", [
    "X,0,100,250", "X,500,-100,250", "X,500,100,0.001",
    "X,NaN,100,250", "X,500,,250", "X,500,100,abc",
    ",500,100,250", "X,500,100", "X,500,100,250,extra",
])
def test_bad_rules_fail_closed(tmp_path, row):
    with pytest.raises(ValueError):
        load_purchase_rules(rules(tmp_path, row + "\n"))


def test_duplicate_isin_rejected(tmp_path):
    row = "X,500,100,250\n"
    with pytest.raises(ValueError, match="duplicate"):
        load_purchase_rules(rules(tmp_path, row + row))


def test_old_layout_requires_explicit_migration(tmp_path):
    path = tmp_path / "old.csv"
    path.write_text("isin,kind,minimum,increment,increment_basis,verified_on,valid_until,source\n")
    with pytest.raises(ValueError, match="column layout"):
        load_purchase_rules(path)


def test_final_coverage_even_without_purchases(tmp_path):
    loaded = load_purchase_rules(rules(tmp_path, "X,500,100,250\n"))
    result = purchase_preflight(rules=loaded, as_of=T, slices=[], additional=[],
                                monthly=[], selected_isins=["Y", "X", "Y"])
    assert result["missing_isins"] == ["Y"]
    assert result["status"] == "REVIEW_REQUIRED"
    assert result["check_count"] == 0
    complete = purchase_preflight(rules=loaded, as_of=T, slices=[], additional=[],
                                  monthly=[], selected_isins=["X"])
    assert complete["status"] == "NO_PURCHASES"
    assert complete["missing_isins"] == []


def test_all_purchase_paths_and_prospective_folio_sequence(tmp_path):
    loaded=load_purchase_rules(rules(tmp_path,
        "Y,500,500,100\n"))
    sale=TransitionSlice("Amma","F1","X","Appanna","NEW_FOLIO_B","Y","slice-1","B",
                         TransitionDisposition.REDEEM,False,D(100),D(10),D(60),D(600))
    retained=TransitionSlice("Amma","F2","Y","Amma","F2","Y","slice-1","B",
                             TransitionDisposition.RETAIN,False,D(100),D(10),D(60),D(600))
    existing=[Position(PositionId("Amma","F2","Y"),D(10))]
    lump=AdditionalInvestment("Amma","F2","Y","slice-1","B",D(450),D(450))
    sip=AdditionalInvestment("Appanna","NEW_FOLIO_B","Y","slice-1","B",D(450),D(450))
    result=purchase_preflight(rules=loaded,as_of=T,slices=[sale,retained],
                              additional=[lump],monthly=[sip],existing_positions=existing)
    rows=result["checks"]
    assert {(r["path"],r["kind"]) for r in rows}=={
        ("REINVESTMENT","LUMPSUM"),("REINVESTMENT","ADDITIONAL"),
        ("ADDITIONAL_CAPITAL","ADDITIONAL"),("MONTHLY_SIP","SIP")}
    assert all(r["reference"]=="ORD-001" and r["amount_basis"]=="PLANNING_ESTIMATE"
               and r["execution_recheck_required"] for r in rows if r["path"]=="REINVESTMENT")
    assert result["status"]=="REVIEW_REQUIRED" and result["issue_count"]==1
    assert lump.amount==sip.amount==450 and result["amounts_modified"] is False


def test_runner_manifest_retains_economic_plan_and_hashes_rule_source(tmp_path):
    from core.hashing import sha256_file
    rule_path=rules(tmp_path,"")
    # Zero-position Purpose is valid; the reviewed target moves unselected
    # holdings to a selected fund so the fixture exercises actual redemption.
    args=prepare_reviewed_book(
        tmp_path,
        position_text=POSITIONS.replace("Amma,F3,CCC,20,100,2000,Edu_A",
                                        "Amma,F3,CCC,20,100,2000,Retirement"),
        summary_text="as_of,purpose,primary_winner\n2026-09-06,Retirement,AAA|AAA=1.0000\n2026-09-06,Edu_A,CCC|CCC=1.0000\n",
    )
    baseline=run_lts_transition(**args)
    checked=run_lts_transition(**args,purchase_constraints_path=rule_path)
    assert checked.cascade==baseline.cascade and checked.formation==baseline.formation
    assert checked.purchase_preflight["issue_count"]>0
    assert checked.purchase_preflight["missing_isins"] == ["AAA", "CCC"]
    written=persist_lts_artifacts(checked,as_of=T.isoformat(),lts_root=tmp_path/"lts")
    manifest=json.loads(written["manifest"].read_text())
    assert manifest["purchase_preflight"]==checked.purchase_preflight
    assert manifest["source_hashes"]["purchase_constraints"]==sha256_file(rule_path)
    assert manifest["purchase_preflight"]["status"]=="REVIEW_REQUIRED"
