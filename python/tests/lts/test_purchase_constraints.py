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
from test_lts_runner import PURPOSES, POSITIONS, SUMMARIES

T = date(2026,9,6)


def rules(tmp_path, rows):
    p = tmp_path/"purchase_constraints.csv"
    p.write_text(",".join(FIELDS)+"\n"+rows)
    return p


def check(rules, amount, kind="INITIAL", isin="X", as_of=T):
    return assess_amount(rules, isin=isin, kind=kind, amount=D(amount), as_of=as_of)


def test_minimum_multiples_and_residuals(tmp_path):
    source = rules(tmp_path, "X,INITIAL,500,100,ZERO,2026-09-01,,AMC terms\n"
                             "X,ADDITIONAL,250,100,MINIMUM,2026-09-01,,AMC terms\n")
    loaded = load_purchase_rules(source)
    result = check(loaded,"475")
    assert result["status"]=="BELOW_MINIMUM"
    assert D(result["permitted_at_or_below"])==0
    assert D(result["extra_if_rounded_up"])==25
    result = check(loaded,"675")
    assert result["status"]=="INVALID_MULTIPLE"
    assert D(result["residual_if_rounded_down"])==75
    assert D(result["extra_if_rounded_up"])==25
    assert check(loaded,"700")["status"]=="COMPLIANT"
    assert check(loaded,"350","ADDITIONAL")["status"]=="COMPLIANT"
    assert check(loaded,"300","ADDITIONAL")["status"]=="INVALID_MULTIPLE"
    assert check(loaded,"0")["status"]=="NO_PURCHASE"


def test_missing_future_and_expired_rules_are_not_approval(tmp_path):
    p = rules(tmp_path, "X,INITIAL,500,1,ZERO,2026-09-07,,future\n"
                        "X,ADDITIONAL,500,1,ZERO,2026-09-01,2026-09-05,expired\n")
    loaded = load_purchase_rules(p)
    assert check(loaded,"500")["status"]=="RULE_DATE_REVIEW"
    assert check(loaded,"500","ADDITIONAL")["status"]=="RULE_DATE_REVIEW"
    assert check(loaded,"500","MONTHLY_SIP")["status"]=="UNKNOWN_RULE"
    assert not load_purchase_rules(tmp_path/"missing.csv")


@pytest.mark.parametrize("row",[
    "X,INITIAL,500,0,ZERO,2026-09-01,,source",
    "X,INITIAL,500,0.001,ZERO,2026-09-01,,source",
    "X,INITIAL,NaN,1,ZERO,2026-09-01,,source",
    "X,INITIAL,500,1,ZERO,2026-09-01,,",
    "X,INITIAL,500,1,ZERO,2026-09-01,2026-08-01,source",
    "X,INITIAL,500,1,UNKNOWN,2026-09-01,,source",
])
def test_bad_rules_fail_closed(tmp_path,row):
    with pytest.raises(ValueError):
        load_purchase_rules(rules(tmp_path,row+"\n"))


def test_duplicate_isin_kind_rejected(tmp_path):
    row="X,INITIAL,500,1,ZERO,2026-09-01,,source\n"
    with pytest.raises(ValueError,match="duplicate"):
        load_purchase_rules(rules(tmp_path,row+row))


def test_all_purchase_paths_and_prospective_folio_sequence(tmp_path):
    loaded=load_purchase_rules(rules(tmp_path,
        "Y,INITIAL,500,100,ZERO,2026-09-01,,source\n"
        "Y,ADDITIONAL,100,1,ZERO,2026-09-01,,source\n"
        "Y,MONTHLY_SIP,500,100,ZERO,2026-09-01,,source\n"))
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
        ("REINVESTMENT","INITIAL"),("REINVESTMENT","ADDITIONAL"),
        ("ADDITIONAL_CAPITAL","ADDITIONAL"),("MONTHLY_SIP","MONTHLY_SIP")}
    assert all(r["reference"]=="ORD-001" and r["amount_basis"]=="PLANNING_ESTIMATE"
               and r["execution_recheck_required"] for r in rows if r["path"]=="REINVESTMENT")
    assert result["status"]=="REVIEW_REQUIRED" and result["issue_count"]==1
    assert lump.amount==sip.amount==450 and result["amounts_modified"] is False


def test_runner_manifest_retains_economic_plan_and_hashes_rule_source(tmp_path):
    from core.hashing import sha256_file
    intent,positions,summary=(tmp_path/n for n in ("purpose.csv","positions.csv","purpose_summaries.csv"))
    intent.write_text(PURPOSES)
    positions.write_text(POSITIONS.replace("Amma,F3,CCC,20,100,2000,Edu_A","Amma,F3,CCC,20,100,2000,Retirement"))
    summary.write_text(SUMMARIES)
    rule_path=rules(tmp_path,"")
    # Zero-position Purpose is valid; make the entire fund allocation move
    # to one selected fund so the fixture exercises an actual redemption.
    summary.write_text("purpose,primary_winner\nRetirement,AAA|AAA=1.0000\nEdu_A,CCC|CCC=1.0000\n")
    args=dict(purposes_path=intent,positions_path=positions,purpose_summaries_path=summary,
              fund_scope_path=tmp_path/"absent-scope.csv",transactions_path=tmp_path/"absent-transactions.csv",
              allow_legacy_current_capital=True,as_of=T)
    baseline=run_lts_transition(**args)
    checked=run_lts_transition(**args,purchase_constraints_path=rule_path)
    assert checked.cascade==baseline.cascade and checked.formation==baseline.formation
    assert checked.purchase_preflight["issue_count"]>0
    written=persist_lts_artifacts(checked,as_of=T.isoformat(),lts_root=tmp_path/"lts")
    manifest=json.loads(written["manifest"].read_text())
    assert manifest["purchase_preflight"]==checked.purchase_preflight
    assert manifest["source_hashes"]["purchase_constraints"]==sha256_file(rule_path)
    assert manifest["purchase_preflight"]["status"]=="REVIEW_REQUIRED"
