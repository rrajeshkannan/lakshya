import json
import shutil
from pathlib import Path

import pandas as pd
import pytest

from lfs.mission.analytical_inputs import analytical_inputs
from lfs.mission.pipeline_inputs import load_fund_histories
from lps.funds_in_scope import load_fund_scope_rows, load_funds_in_scope
from lps.nav_evidence import NavEvidenceStore
from lfs.purpose_staging.staging import initialize_staging, commit_staging
from lfs.reviewed_capital import load_reviewed_capital
from lts.runner import run_lts_transition

from core.hashing import sha256_file
from lfs.final.publication import publish_final_review, validate_final_review
from lfs.final.archival import archive_final_summaries
from lfs.layout import achievability_path, final_checkpoint_path, final_summary_path
from lps.purpose_capital import observe_purpose_capital
from test_purpose_capital_observation import fixture, T


def setup(tmp_path):
    data=tmp_path/"data"
    lps=data/"lps"
    lps.mkdir(parents=True)
    args,_,_=fixture(lps)
    args["nav_dir"].rename(data/"nav")
    args["nav_dir"]=data/"nav"
    lfs=data/"lfs"
    lfs.mkdir()
    intent=lfs/"purpose.csv"
    intent.write_text("name,due,desired,monthly_plan\nA,NA,,\nB,NA,,\n")
    scope=lps/"funds_in_scope.csv"
    scope.write_text("isin,asset_class,is_elss,formation_eligible\nX,equity,no,yes\nY,debt,no,yes\n")
    NavEvidenceStore(data/"nav"/"Y.json").create(
        isin="Y",scheme_code=2,source="synthetic",retrieved_at="2026-09-16T00:00:00+05:30",
        nav=pd.DataFrame({"date":["2026-09-01","2026-09-10","2026-09-15"],"nav":[20.0,21.0,22.0]}))
    histories=load_fund_histories(load_funds_in_scope(scope),nav_dir=data/"nav",as_of=pd.Timestamp(T))
    obs=observe_purpose_capital(T,**args)
    manifest={"as_of":T.isoformat(),"purpose_inputs":{
        "contract_version":3,"as_of":T.isoformat(),"purpose_intent_sha256":sha256_file(intent),
        "capital_by_purpose":{k:str(v) for k,v in sorted(obs.capital.items())},
        "source_hashes":dict(sorted(obs.source_hashes.items()))}}
    manifest["analytical_inputs"]=analytical_inputs(histories,as_of=T.isoformat(),scope_rows=load_fund_scope_rows(scope))
    (lfs/"manifest.json").write_text(json.dumps(manifest))
    (lfs/"purpose_summaries.csv").write_text("as_of,purpose,primary_winner\n2026-09-10,A,X|X=1.0\n2026-09-10,B,X|X=1.0\n")
    output=tmp_path/"output"
    for name in ("A","B"):
        for path,content in [(achievability_path(output,name),"composition,observed_upper_return\nX|X=1.0,0.1\n"),
                             (final_checkpoint_path(output,name),json.dumps({"purpose":name,"contract_version":"3"}))]:
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(content)
    return data,output,args


def test_whole_family_publication_rejects_changed_positions_and_achievability(tmp_path):
    data,output,args=setup(tmp_path)
    publish_final_review(data_dir=data,output_dir=output,as_of=T.isoformat(),selected_purposes=["A","B"])
    assert validate_final_review(data_dir=data,as_of=T.isoformat())
    p=achievability_path(output,"A")
    old=p.read_bytes()
    p.write_text("altered")
    with pytest.raises(ValueError,match="review evidence changed"):
        validate_final_review(data_dir=data,as_of=T.isoformat())
    p.write_bytes(old)
    book=args["positions_path"]
    text=book.read_text().replace(",A\n",",B\n")
    book.write_text(text)
    with pytest.raises(ValueError,match="changed since MISSION"):
        validate_final_review(data_dir=data,as_of=T.isoformat())


def test_partial_final_cannot_authorize_staging(tmp_path):
    data,output,_=setup(tmp_path)
    publish_final_review(data_dir=data,output_dir=output,as_of=T.isoformat(),selected_purposes=["A"])
    with pytest.raises(ValueError,match="publication missing"):
        validate_final_review(data_dir=data,as_of=T.isoformat())


def test_whole_family_archive_drops_closed_purpose(tmp_path):
    data,output,_=setup(tmp_path)
    archive=data/"lfs"/"purpose_summaries.csv"
    archive.write_text(archive.read_text()+"2025-09-10,Closed,X|X=1.0\n")
    for name in ("A","B"):
        path=final_summary_path(output,name)
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(f"purpose,primary_winner\n{name},X|X=1.0\n")
    archive_final_summaries(T.isoformat(),["A","B"],output_dir=output,archive_root=archive.parent,
                            final_contract_version="3",replace_existing=True)
    assert "Closed" not in archive.read_text()


def alter_analytical_sources(data, change):
    scope = data / "lps" / "funds_in_scope.csv"
    if change == "remove":
        scope.write_text("isin,asset_class,is_elss,formation_eligible\nX,equity,no,yes\n")
    elif change == "classification":
        scope.write_text(scope.read_text().replace("Y,debt,no", "Y,equity,no"))
    else:
        nav = data / "nav" / "Y.json"
        payload = json.loads(nav.read_text())
        day = "2026-09-01" if change == "historical_nav" else "2026-09-15"
        observation = next(row for row in payload["observations"] if row["date"] == day)
        observation["nav"] = 25.0
        nav.write_text(json.dumps(payload))


@pytest.mark.parametrize("change", ["remove", "classification", "historical_nav"])
def test_changed_analytical_inputs_block_publication_review_and_committed_transition(tmp_path, change):
    data,output,args=setup(tmp_path)
    publish_final_review(data_dir=data,output_dir=output,as_of=T.isoformat(),selected_purposes=["A","B"])
    initialize_staging(T.isoformat(),data_dir=data)
    commit_staging(T.isoformat(),data_dir=data)
    # A valid committed handoff needs neither transient evidence nor the
    # pre-commit Purpose intent file. Its durable evidence must suffice.
    kwargs=dict(as_of=T.isoformat(),purposes_path=data/"lfs"/"purpose.csv",
                positions_path=args["positions_path"],summary_path=data/"lfs"/"purpose_summaries.csv",
                current=observe_purpose_capital(T,**args).capital)
    reviewed=data/"lfs"/"reviewed_capital.json"
    assert load_reviewed_capital(reviewed,**kwargs)
    shutil.rmtree(output)
    assert load_reviewed_capital(reviewed,**kwargs)
    alter_analytical_sources(data, change)
    with pytest.raises(ValueError,match="Analytical inputs changed"):
        load_reviewed_capital(reviewed,**kwargs)
    with pytest.raises(ValueError,match="Analytical inputs changed"):
        run_lts_transition(as_of=T,purposes_path=kwargs["purposes_path"],
            positions_path=args["positions_path"],transactions_path=args["transactions_path"],
            purpose_summaries_path=kwargs["summary_path"],fund_scope_path=data/"lps"/"funds_in_scope.csv")


@pytest.mark.parametrize("change", ["remove", "classification", "historical_nav"])
def test_changed_unheld_analytical_inputs_block_uncommitted_review(tmp_path, change):
    data,output,_=setup(tmp_path)
    publish_final_review(data_dir=data,output_dir=output,as_of=T.isoformat(),selected_purposes=["A","B"])
    alter_analytical_sources(data, change)
    with pytest.raises(ValueError,match="Analytical inputs changed"):
        validate_final_review(data_dir=data,as_of=T.isoformat())


def test_only_post_boundary_unheld_nav_changes_do_not_invalidate_final(tmp_path):
    data,output,_=setup(tmp_path)
    publish_final_review(data_dir=data,output_dir=output,as_of=T.isoformat(),selected_purposes=["A","B"])
    original=validate_final_review(data_dir=data,as_of=T.isoformat())
    alter_analytical_sources(data,"future_nav")
    assert validate_final_review(data_dir=data,as_of=T.isoformat()) == original


def test_changed_analytical_sources_prevent_final_publication(tmp_path):
    data,output,_=setup(tmp_path)
    alter_analytical_sources(data,"historical_nav")
    with pytest.raises(ValueError, match="Analytical inputs changed"):
        publish_final_review(data_dir=data,output_dir=output,as_of=T.isoformat(),selected_purposes=["A","B"])
    assert "final_publication" not in json.loads((data/"lfs"/"manifest.json").read_text())


def test_changed_unheld_nav_blocks_commit_without_mutating_intent(tmp_path):
    data,output,_=setup(tmp_path)
    publish_final_review(data_dir=data,output_dir=output,as_of=T.isoformat(),selected_purposes=["A","B"])
    initialize_staging(T.isoformat(),data_dir=data)
    intent = data/"lfs"/"purpose.csv"
    before = intent.read_bytes()
    alter_analytical_sources(data,"historical_nav")
    with pytest.raises(ValueError, match="Analytical inputs changed"):
        commit_staging(T.isoformat(),data_dir=data)
    assert intent.read_bytes() == before
    assert not (data/"lfs"/"reviewed_capital.json").exists()


def test_annual_review_cannot_downgrade_to_legacy_provenance(tmp_path):
    data,output,args=setup(tmp_path)
    publish_final_review(data_dir=data,output_dir=output,as_of=T.isoformat(),selected_purposes=["A","B"])
    initialize_staging(T.isoformat(),data_dir=data)
    commit_staging(T.isoformat(),data_dir=data)
    path = data/"lfs"/"reviewed_capital.json"
    committed = json.loads(path.read_text())
    committed["schema_version"] = 2
    del committed["formation_evidence"]
    path.write_text(json.dumps(committed))
    kwargs = dict(as_of=T,purposes_path=data/"lfs"/"purpose.csv",
        positions_path=args["positions_path"],transactions_path=args["transactions_path"],
        purpose_summaries_path=data/"lfs"/"purpose_summaries.csv",
        fund_scope_path=data/"lps"/"funds_in_scope.csv",allow_legacy_current_capital=True)
    with pytest.raises(ValueError,match="lacks complete Formation evidence"):
        run_lts_transition(**kwargs)
    path.unlink()
    shutil.rmtree(output)
    with pytest.raises(ValueError,match="legacy mode is not applicable"):
        run_lts_transition(**kwargs)


def test_normalized_fund_scope_order_and_case_are_not_evidence_changes(tmp_path):
    data,output,_=setup(tmp_path)
    publish_final_review(data_dir=data,output_dir=output,as_of=T.isoformat(),selected_purposes=["A","B"])
    original=validate_final_review(data_dir=data,as_of=T.isoformat())
    (data/"lps"/"funds_in_scope.csv").write_text("isin,asset_class,is_elss,formation_eligible\nY,DEBT,NO,YES\nX,EQUITY,NO,YES\n")
    assert validate_final_review(data_dir=data,as_of=T.isoformat()) == original
